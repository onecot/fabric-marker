import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments.bench import ROOT, checksum_input, resume_benchmark
from experiments.run_state import run_lock
from main import main
from nesting.model import read_json


HAS_DATASET = (ROOT / "dataset/train/set_000000.json").is_file()


class ResumeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.out))
        self.enterContext(contextlib.redirect_stderr(self.out))

    def start(self, *args):
        return main(["bench", "--split", "smoke", "--runs-dir", str(self.root), "--no-progress", *args])

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_penalties_are_final_and_exports_recover_from_partial_csv(self):
        def penalty(path, *args, **kwargs):
            status = "timeout" if path.stem == "official" else "invalid"
            return dict(sha256=checksum_input(path), status=status, n=0, upper_bound=1,
                        n_over_bound=0, WA=9000000, util=0, seconds=1.5, checker_seconds=None, detail=status)
        with patch("experiments.bench.run_case", side_effect=penalty):
            self.assertEqual(self.start("--jobs", "2", "--compare", str(ROOT / "experiments/baselines/shelf/smoke")), 1)
        run, = self.root.iterdir()
        summary = read_json(run / "summary.json")
        self.assertEqual((summary["timeouts"], summary["errors"]), (1, 9))
        (run / "results.csv").write_text("truncated row")
        (run / "summary.json").unlink()
        with patch("experiments.bench.run_case") as solve:
            self.assertEqual(main(["bench", "--resume", str(run), "--no-progress"]), 1)
            solve.assert_not_called()
        self.assertEqual(read_json(run / "summary.json"), summary)
        with (run / "results.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len({r["input"] for r in rows}), 10)
        self.assertTrue(all(float(r["seconds"]) == 1.5 for r in rows))

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_resume_validates_before_running_and_ignores_orphan_placement(self):
        self.assertEqual(self.start(), 0)
        run, = self.root.iterdir()
        marker = run / "cases/official.json"
        marker.unlink()  # simulate a crash between publishing placement and checkpoint
        old = {p.name: p.read_bytes() for p in (run / "cases").glob("*.json")}
        with run_lock(run):
            with self.assertRaisesRegex(ValueError, "lock"):
                resume_benchmark(run)
        self.assertEqual(main(["bench", "--resume", str(run), "--seed", "3"]), 2)
        with patch("experiments.bench.input_digests", return_value={}), self.assertRaisesRegex(ValueError, "contents"):
            resume_benchmark(run)
        with patch("experiments.bench.code_hashes", return_value={}), self.assertRaisesRegex(ValueError, "code changed"):
            resume_benchmark(run)
        metadata_path = run / "run.json"
        original = metadata_path.read_bytes()
        meta = read_json(metadata_path)
        meta["seed"] += 1
        metadata_path.write_text(json.dumps(meta))
        with self.assertRaisesRegex(ValueError, "settings changed"):
            resume_benchmark(run)
        metadata_path.write_bytes(original)
        self.assertFalse(marker.exists())
        self.assertEqual(main(["bench", "--resume", str(run), "--no-progress"]), 0)
        self.assertTrue(marker.exists())
        self.assertTrue(all((run/"cases"/key).read_bytes() == data for key, data in old.items()))
        self.assertIn("9/10 saved | 1 pending", self.out.getvalue())

    def test_resume_rejects_legacy_without_touching_csv(self):
        (self.root / "run.json").write_text(json.dumps({"solver": "shelf"}))
        path = self.root / "results.csv"
        path.write_text("legacy")
        with self.assertRaisesRegex(ValueError, "predates"):
            resume_benchmark(self.root)
        self.assertEqual(path.read_text(), "legacy")
