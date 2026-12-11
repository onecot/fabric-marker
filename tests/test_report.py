import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from experiments.bench import ROOT, input_bytes, run_case
from experiments.report import build_report


class ReportTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.run = self.scratch / "current"
        self.reference = self.scratch / "reference"
        self.output = self.scratch / "report.html"
        self.solution = self.scratch / "recreated" / "official.json"
        official = "experiments/cases/official.json"
        oversize = "experiments/cases/oversize_collinear.json"
        valid = run_case(ROOT / official, self.solution, "shelf", 0, {}, 10)
        self.assertEqual(valid["status"], "ok")
        self.rows = [dict(valid, input=official), dict(
            valid, input=oversize, n=0, util=0, WA=9_000_000, upper_bound=1, seconds=120,
            status="timeout", detail="Time limit exceeded",
            sha256=hashlib.sha256(input_bytes(ROOT / oversize)).hexdigest(),
        )]
        self.write_run(self.run, self.rows)

    def write_run(self, directory, rows):
        directory.mkdir(exist_ok=True)
        (directory / "run.json").write_text('{"split":"smoke","solver":"shelf"}', encoding="utf-8")
        (directory / "summary.json").write_text(json.dumps({
            "cases": len(rows), "total_WA": sum(row["WA"] for row in rows),
        }), encoding="utf-8")
        with (directory / "results.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)

    def payload(self):
        html = self.output.read_text(encoding="utf-8")
        raw = html.split('id="report-data">', 1)[1].split('</script>', 1)[0]
        return json.loads(raw)

    def test_report_keeps_timeout_and_checks_recreated_layout(self):
        note = "Quan sát </script> theo ghi chú"
        (self.run / "notes.json").write_text(json.dumps({"cases": {"official": note}}), encoding="utf-8")
        build_report(self.run, self.output, recreated=self.solution.parent)
        data = self.payload()
        self.assertEqual((data["summary"]["ok"], data["summary"]["timeouts"], data["summary"]["p95"]), (1, 1, 120))
        self.assertEqual(data["featured"][0]["input"], self.rows[1]["input"])
        valid, timeout = data["cases"]
        self.assertEqual(valid["image"]["origin"], "recreated")
        self.assertIsNone(timeout["image"])
        self.assertEqual(data["notes"]["cases"]["official"], note)
        self.assertIsNone(data["metadata"].get("solver_parameters"))

        self.solution.write_text('{"placements":[]}', encoding="utf-8")
        build_report(self.run, self.output, recreated=self.solution.parent)
        self.assertIn("khác kết quả", self.payload()["cases"][0]["image"]["issue"])

    def test_compare_accepts_archived_line_endings_and_rejects_changed_input(self):
        rows = [dict(row, sha256=hashlib.sha256(
            input_bytes(ROOT / row["input"]).replace(b"\n", b"\r\n")
        ).hexdigest()) for row in self.rows]
        self.write_run(self.reference, rows)
        build_report(self.reference, self.output, self.run)
        comparison = self.payload()["comparison"]
        self.assertEqual((comparison["ties"], comparison["delta_WA"]), (2, 0))
        self.assertIsNone(self.payload()["cases"][0]["image"])

        rows[0]["sha256"] = "changed"
        self.write_run(self.reference, rows)
        with self.assertRaisesRegex(ValueError, "same inputs and content hashes"):
            build_report(self.run, self.output, self.reference)
