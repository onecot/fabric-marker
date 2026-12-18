import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from experiments.bench import ROOT, input_bytes, run_case
from experiments.checkpoints import compare_checkpoints, kits_at, search_effort
from nesting.model import parse_instance
from experiments.report import assign_groups, build_report, matched_timing, timing_steps, timing_summary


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

    def test_compare_two_worker_counts_of_same_solver(self):
        self.write_run(self.reference, self.rows)
        for directory, workers in [(self.run, 2), (self.reference, 1)]:
            (directory / "run.json").write_text(json.dumps({
                "solver": "sparrow-auto", "timeout_s": 120, "solver_parameters": {"num_workers": workers},
            }))
            (directory / "attempts").mkdir()
            (directory / "attempts/official.json").write_text(json.dumps({
                "blf_n": self.rows[0]["n"], "blf_seconds": 0.1, "attempts": [],
            }))
        build_report(self.run, self.output, self.reference)
        data = self.payload()
        self.assertEqual([r["cases"] for r in data["summary"]["checkpoints"]], [1, 1, 1, 2])
        self.assertEqual(data["metadata"]["solver_parameters"]["num_workers"], 2)
        self.assertEqual(data["reference"]["metadata"]["solver_parameters"]["num_workers"], 1)

    def test_early_exit_comparison_times_only_accepted_improvements(self):
        self.write_run(self.reference, self.rows)
        n = self.rows[0]["n"]
        for directory, solver, elapsed in [(self.run, "sparrow-auto-early-exit", 2),
                                            (self.reference, "sparrow-auto", 17)]:
            (directory / "run.json").write_text(json.dumps({"solver": solver, "timeout_s": 120}))
            (directory / "attempts").mkdir()
            accepted = dict(target=n, result="accepted", seconds=elapsed - 1, accepted_elapsed_s=elapsed)
            if directory == self.run:
                accepted["exit_phase"] = "compressing"
            (directory / "attempts/official.json").write_text(json.dumps({
                "target": n, "blf_n": n - 1, "blf_seconds": 0.1, "best_elapsed_s": elapsed,
                "attempts": [dict(target=n, result="incomplete_target", exit_phase="exploring", seconds=0.5),
                             accepted],
            }))
        build_report(self.run, self.output, self.reference)
        data = self.payload()
        self.assertEqual(data["summary"]["checkpoints"][0]["wins"], 1)
        self.assertEqual(data["summary"]["best_timing"],
                         {"count": 1, "median": 2, "p95": 2, "phases": {"compressing": 1}})
        self.assertEqual(data["reference"]["summary"]["best_timing"]["median"], 17)
        self.assertEqual(data["summary"]["matched_timing"]["faster"], 1)
        self.assertEqual(data["cases"][0]["timing_steps"][-1]["exit_phase"], "compressing")

    def test_matched_timing_uses_common_target_and_skips_missing_blf_times(self):
        current = dict(n=4, status="ok", solver_log=dict(blf_n=2, attempts=[
            dict(result="accepted", target=3, accepted_elapsed_s=5),
            dict(result="accepted", target=4, accepted_elapsed_s=50),
        ]))
        ref = dict(n=3, status="ok", solver_log=dict(blf_n=3, blf_seconds=6, attempts=[]))
        legacy = dict(ref, solver_log=dict(blf_n=3, attempts=[]))
        stats = matched_timing([dict(current, reference=r) for r in (ref, legacy)])
        self.assertEqual(stats, dict(count=1, faster=1, median=5, reference_median=6, median_saved=1))

    def test_checkpoints_use_only_available_kits_and_proven_legacy_blf(self):
        trace = {"blf_n": 8, "attempts": [
            {"target": 14, "result": "strip_too_long", "seconds": 4},
            {"target": 11, "result": "accepted", "seconds": 4, "accepted_elapsed_s": 18},
            {"target": 13, "result": "accepted", "seconds": 3, "accepted_elapsed_s": 24},
        ]}
        self.assertIsNone(kits_at(trace, 9))
        self.assertEqual([kits_at(trace, t) for t in (15, 18, 20, 30)], [8, 11, 11, 13])
        trace["blf_seconds"] = 6
        self.assertEqual([kits_at(trace, t) for t in (5, 6)], [0, 8])

    def test_hybrid_times_stage_improvements_before_native_search(self):
        trace = dict(initial_n=5, initial_steps=[
            dict(stage="1A", n=4, seconds=1, checker_calls=2, checker_seconds=0.05,
                 improvements=[dict(target=3, accepted_elapsed_s=0.2), dict(target=4, accepted_elapsed_s=0.7)]),
            dict(stage="1B", n=5, seconds=2, checker_calls=1, checker_seconds=0.02,
                 improvements=[dict(target=5, accepted_elapsed_s=2)]),
        ], target=6, attempts=[dict(target=6, seconds=3, result="accepted", accepted_elapsed_s=6)])
        self.assertEqual([kits_at(trace, t) for t in (0.1, 0.2, 1, 2, 6)], [0, 3, 4, 5, 6])
        steps = timing_steps(trace)
        self.assertEqual([(s["offset"], s["target"]) for s in steps], [(-1, 4), (0, 5), (1, 6)])
        case = dict(status="ok", n=6, solver_log=trace,
                    reference=dict(status="ok", n=4, solver_log=dict(blf_n=4, blf_seconds=2, attempts=[])))
        self.assertEqual(matched_timing([case])["median"], 0.7)
        self.assertEqual(search_effort([case])["stage_checks"], 3)
        self.assertEqual(timing_summary([dict(timing_steps=steps)])[1]["stage"], "1B")

    def test_checkpoint_comparison_scores_confirmed_layouts_and_final_penalties(self):
        instance = parse_instance({"L": 10, "W": 10, "pieces": [
            {"id": "square", "quantity": 1, "vertices": [[0, 0], [0, 2], [2, 2], [2, 0]]}]})
        attempt = {"target": 4, "result": "accepted", "seconds": 3, "accepted_elapsed_s": 20}
        trace = {"blf_n": 2, "blf_seconds": 1, "attempts": [attempt]}
        current = dict(input="one", status="ok", n=4, wa=84, solver_log=trace,
                       reference=dict(status="ok", n=2, wa=92, solver_log={**trace, "attempts": []}))
        failed = dict(input="two", status="timeout", n=0, wa=100, reference=current["reference"])
        ticks = compare_checkpoints([current, failed], {"one": instance, "two": instance}, 120)
        self.assertEqual([t["cases"] for t in ticks], [1, 1, 1, 2])
        self.assertEqual([t["wa"] for t in ticks], [92, 84, 84, 184])
        self.assertEqual((ticks[-1]["wins"], ticks[-1]["losses"]), (1, 1))
        effort = search_effort([current, failed])
        self.assertEqual((effort["targets"], effort["workers"], effort["checker_calls"]), (1, 1, 1))
        self.assertIsNone(effort["checker_seconds"])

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
