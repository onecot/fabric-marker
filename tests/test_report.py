import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from experiments.bench import ROOT, input_bytes, run_case
from experiments.report import assign_groups, build_report, timing_steps, timing_summary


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
            status="timeout", detail="Time limit exceeded", checker_seconds=None,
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
        self.assertEqual(data["summary"]["final_checker"][0]["count"], 1)
        valid, timeout = data["cases"]
        self.assertEqual(valid["checker_source"], "benchmark")
        self.assertGreater(valid["checker_seconds"], 0)
        self.assertIsNone(timeout["checker_seconds"])
        self.assertEqual(valid["image"]["origin"], "recreated")
        self.assertIsNone(timeout["image"])
        self.assertEqual(data["notes"]["cases"]["official"], note)
        self.assertIsNone(data["metadata"].get("solver_parameters"))

        self.solution.write_text('{"placements":[]}', encoding="utf-8")
        build_report(self.run, self.output, recreated=self.solution.parent)
        self.assertIn("khác kết quả", self.payload()["cases"][0]["image"]["issue"])

    def test_remeasure_legacy_checker_uses_matching_saved_solution(self):
        rows = [{key: value for key, value in r.items() if key != "checker_seconds"} for r in self.rows]
        self.write_run(self.run, rows)
        folder = self.run / "placements"
        folder.mkdir()
        saved = folder / "official.json"
        saved.write_bytes(self.solution.read_bytes())
        build_report(self.run, self.output, remeasure_checker=True)
        stats, = self.payload()["summary"]["final_checker"]
        self.assertEqual((stats["source"], stats["count"]), ("replay", 1))
        self.assertGreater(stats["median"], 0)
        saved.write_text('{"placements":[]}')
        build_report(self.run, self.output, remeasure_checker=True)
        self.assertEqual(self.payload()["summary"]["final_checker"], [])

    def test_wa_groups_follow_distribution_and_keep_real_extremes(self):
        def group(values):
            cases = [dict(pct=v, ratio=0.5, status="ok", input=str(i), id=str(i))
                     for i, v in enumerate(values)]
            counts, samples, _, cuts = assign_groups(cases)
            self.assertEqual(sum(counts), len(cases))
            self.assertTrue(all(counts))
            self.assertLessEqual(len(counts), 6)
            self.assertEqual(len(counts), len(cuts) + 1)
            for c in cases:
                self.assertEqual(c["group"], sum(c["pct"] >= edge for edge in cuts))
            for i, names in enumerate(samples):
                members = sorted((c for c in cases if c["group"] == i), key=lambda c: (c["pct"], c["id"]))
                picked = [members[j]["input"] for j in (0, (len(members)-1)//2, -1)]
                self.assertEqual(names, list(dict.fromkeys(picked)))
            return counts, cuts

        easy = list(range(18, 31)) * 8
        counts, cuts = group([*easy, 100])
        harder, shifted = group([v + 60 for v in easy] + [100])
        self.assertGreaterEqual(len(cuts), 3)
        self.assertGreater(min(shifted), max(cuts))
        self.assertEqual(counts, harder)
        self.assertEqual(group([100]), ([1], []))
        self.assertEqual(group([15] * 99 + [100])[0], [99, 1])
        self.assertEqual(group([0, 0, 0]), ([3], []))

    def test_step_timings_include_retries_and_preserve_missing_measurements(self):
        legacy = timing_steps({"blf_n": 2, "target": 3, "attempts": [
            {"result": "accepted", "seconds": 4},
        ]})
        current = timing_steps({"blf_n": 6, "blf_seconds": 0.25, "target": 8, "attempts": [
            {"target": 7, "seconds": 2, "result": "strip_too_long", "checker_seconds": None},
            {"target": 7, "seconds": 6, "result": "accepted", "checker_seconds": 0.04, "accepted_elapsed_s": 8.5},
            {"target": 8, "seconds": 3, "result": "worker_timeout", "checker_seconds": None},
        ]})
        self.assertIsNone(legacy[1]["checker_seconds"])
        self.assertEqual((current[1]["checker_calls"], current[1]["checker_seconds"]), (1, 0.04))
        self.assertEqual(current[2]["checker_calls"], 0)
        self.assertIsNone(legacy[0]["seconds"])
        self.assertIsNone(legacy[1]["elapsed"])
        self.assertEqual((current[0]["seconds"], current[0]["elapsed"]), (0.25, 0.25))
        self.assertEqual((current[1]["tries"], current[1]["seconds"], current[1]["elapsed"]), (2, 8, 8.5))
        self.assertIsNone(current[2]["elapsed"])
        summary = timing_summary([{"timing_steps": legacy}, {"timing_steps": current}, {}])
        self.assertEqual([s["seconds"] for s in summary], [0.25, 6, 3])
        self.assertEqual([s["measured"] for s in summary], [1, 2, 1])
        self.assertEqual([s["checker_seconds"] for s in summary], [None, 0.04, None])
        self.assertEqual([s["checker_cases"] for s in summary], [0, 1, 0])
        self.assertEqual([s["reached"] for s in summary], [2, 2, 0])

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
