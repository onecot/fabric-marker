import contextlib
import csv
import hashlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from experiments.bench import ROOT, compare, run_case
from main import main
from nesting.checker import validate
from nesting.model import parse_instance, read_json

SAMPLE = ROOT / "dataset/train/set_000000.json"
SYNTHETIC = ROOT / "experiments/cases"
HAS_DATASET = SAMPLE.is_file()


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.output = Path(self.tmp.name) / "placements.json"

    def cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            code = main(list(map(str, args)))
        return code, stream.getvalue()

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_shelf_regressions(self):
        for n, options in [(24, []), (25, ["--rotate", "piece4=85"])]:
            self.assertEqual(self.cli("solve", SAMPLE, "-o", self.output, *options)[0], 0)
            code, result = self.cli("check", SAMPLE, self.output)
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(result)["n"], n)
            first_run = self.output.read_bytes()
            self.cli("solve", SAMPLE, "-o", self.output, *options)
            self.assertEqual(first_run, self.output.read_bytes())

    def test_no_kit_fits(self):
        self.assertEqual(
            self.cli("solve", SYNTHETIC / "oversize_collinear.json", "-o", self.output)[0], 0
        )
        self.assertEqual(read_json(self.output), {"placements": []})

    def test_svg_and_errors(self):
        data = SYNTHETIC / "official.json"
        self.output.write_text(
            json.dumps({"placements": [{"piece_id": "C1", "set_id": 1, "center": [50, 50]}]})
        )
        svg = self.output.with_suffix(".svg")
        code, result = self.cli("render", data, self.output, "-o", svg)
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(result)["valid"])
        doc = ET.parse(svg)
        self.assertEqual(doc.find("{*}g").get("transform"), "translate(0 1500) scale(1 -1)")
        self.assertEqual(doc.find(".//{*}circle").get("r"), "50")
        self.assertEqual(doc.find(".//{*}circle").get("stroke"), "#be1622")
        self.output.write_text("{")
        code, result = self.cli("check", data, self.output)
        self.assertEqual((code, json.loads(result)["WA"]), (1, 9000000))

    def test_benchmark_penalizes_timeout_and_solver_failure(self):
        path = SYNTHETIC / "official.json"
        fail = run_case(path, self.output, "shelf", 0, {"missing": 90}, 10)
        self.assertEqual(fail["status"], "error")
        with patch(
            "experiments.bench.subprocess.run", side_effect=subprocess.TimeoutExpired("solve", 0.01)
        ):
            late = run_case(path, self.output, "shelf", 0, {}, 0.01)
        self.assertEqual(late["status"], "timeout")
        for row in [fail, late]:
            self.assertEqual((row["n"], row["WA"]), (0, 9000000))

    def test_fixed_splits(self):
        smoke, dev = [
            (ROOT / "experiments/splits" / f"{name}.txt").read_text().splitlines()
            for name in ("smoke", "dev")
        ]
        self.assertEqual((len(set(smoke)), len(set(dev))), (10, 100))
        self.assertEqual(sum(s.startswith("dataset/train/") for s in smoke), 6)
        self.assertTrue(set(smoke).isdisjoint(dev))
        for name in smoke + dev:
            if HAS_DATASET or not name.startswith("dataset/"):
                self.assertTrue((ROOT / name).is_file())

    def test_train_split(self):
        train = (ROOT / "experiments/splits/train.txt").read_text().splitlines()
        self.assertEqual(len(set(train)), 1000)
        self.assertTrue(all(s.startswith("dataset/train/") for s in train))
        if HAS_DATASET:
            for name in train:
                self.assertTrue((ROOT / name).is_file())

    def test_compare_normalizes_input_line_endings(self):
        previous = Path(self.tmp.name)
        path = previous / "input.json"
        lf = (SYNTHETIC / "official.json").read_bytes().replace(b"\r\n", b"\n")
        crlf = lf.replace(b"\n", b"\r\n")
        for content in (lf, crlf):
            path.write_bytes(content)
            row = run_case(path, self.output, "shelf", 0, {}, 10)
            self.assertEqual(row["sha256"], hashlib.sha256(lf).hexdigest())

        row["input"] = str(path)
        with (previous / "results.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["input", "sha256", "WA"])
            writer.writerow([str(path), hashlib.sha256(crlf).hexdigest(), row["WA"]])
        path.write_bytes(lf)
        self.assertEqual(compare([row], previous)["ties"], 1)

        modified = json.loads(lf)
        modified["L"] += 1
        path.write_text(json.dumps(modified), encoding="utf-8")
        changed_row = run_case(path, self.output, "shelf", 0, {}, 10)
        with self.assertRaises(ValueError):
            compare([dict(changed_row, input=str(path))], previous)

    def test_concave_nesting_and_collinear_vertices(self):
        raw = read_json(SYNTHETIC / "concave.json")
        for p in raw["pieces"]:
            p["quantity"] = 1
        raw["pieces"][0]["vertices"].insert(1, [100, 0])
        hole = [[200, 140], [350, 140], [350, 290], [200, 290]]
        rows = [
            {"piece_id": "L", "set_id": 1, "vertices": raw["pieces"][0]["vertices"]},
            {"piece_id": "square", "set_id": 1, "vertices": hole},
        ]
        obj = parse_instance(raw)
        self.assertTrue(validate(obj, {"placements": rows})["valid"])
        rows[0]["vertices"] = rows[0]["vertices"][1:]
        self.assertFalse(validate(obj, {"placements": rows})["valid"])
