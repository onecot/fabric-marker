import json
import subprocess
import unittest
from importlib.util import find_spec
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch

from experiments.animate import record
from nesting.checker import validate
from nesting.model import Pose, export, parse_instance
from nesting.solvers import sparrow


class SparrowTest(unittest.TestCase):
    def setUp(self):
        self.instance = parse_instance({
            "L": 30, "W": 8, "pieces": [
                {"id": "tall", "quantity": 1, "vertices": [[2, 1], [5, 1], [5, 13], [2, 13]]},
            ],
        })

    def test_candidate_requires_complete_valid_target(self):
        for placements, reason in [
            ([], "incomplete_target"),
            ([["tall", 0, 0, 0]], "outside fabric"),
            ([["tall", 0, 5, -90]] * 2, "gap"),
        ]:
            with self.subTest(reason=reason):
                poses, detail = sparrow.checked_candidate(
                    self.instance, 2, {"placements": placements, "width": 30})
                self.assertIsNone(poses)
                self.assertIn(reason, detail)

    def test_spare_strip_space_does_not_reject_or_move_a_valid_layout(self):
        # As in set_000166, the strip extends beyond the fabric by 0.058 mm.
        # The rotated polygons occupy x = 1..29, well inside the 30 mm sheet.
        solution = {"width": 30.058, "placements": [["tall", 0, 5, -90], ["tall", 16, 5, -90]]}
        attempt = {}
        poses, reason = sparrow.checked_candidate(self.instance, 2, solution, attempt)
        self.assertEqual(reason, "accepted")
        self.assertEqual(poses, sparrow.solution_poses(self.instance, solution))
        self.assertAlmostEqual(attempt["occupied_length_mm"], 28)
        self.assertEqual(attempt["x_shift_mm"], 0)
        self.assertIsNotNone(attempt["checker_seconds"])

    def test_shift_all_pieces_only_when_needed_and_respect_edge_tolerance(self):
        for tx in (-2, 0):
            with self.subTest(tx=tx):
                rows = [["tall", tx, 5, -90], ["tall", tx + 18, 5, -90]]
                poses, reason = sparrow.checked_candidate(self.instance, 2, {"width": 32, "placements": rows})
                self.assertEqual(reason, "accepted")
                self.assertAlmostEqual(poses[0].x, -1)
                self.assertAlmostEqual(poses[1].x, 17)
                self.assertTrue(validate(self.instance, export(self.instance, poses))["valid"])

        for overhang, expected in [(1.5e-6, "accepted"), (2.5e-6, "strip_too_long")]:
            rows = [["tall", 0, 5, -90], ["tall", 18 + overhang, 5, -90]]
            _, result = sparrow.checked_candidate(self.instance, 2, {"width": 32, "placements": rows})
            self.assertEqual(result, expected)

    def test_shift_preserves_collisions_and_does_not_bypass_checker(self):
        solution = {"width": 40, "placements": [["tall", 20, 5, -90]] * 2}
        poses, reason = sparrow.checked_candidate(self.instance, 2, solution)
        self.assertIsNone(poses)
        self.assertIn("gap", reason)

    @unittest.skipUnless(find_spec("spyrrow"), "requires the sparrow extra")
    def test_rotated_native_output_roundtrips(self):
        log = {}
        poses = sparrow.solve(self.instance, seed=0, deadline=monotonic() + 10,
                              angles={}, diagnostic=log)
        self.assertEqual(log["outcome"], "accepted", log)
        self.assertGreater(log["attempts"][-1]["checker_seconds"], 0)
        self.assertEqual(log["blf_n"], 0)
        self.assertEqual(validate(self.instance, export(self.instance, poses))["n"], 1)

    def test_worker_timeout_preserves_blf(self):
        log = {}
        with patch.object(sparrow, "find_spec", return_value=True), patch.object(
            sparrow, "run_native", side_effect=subprocess.TimeoutExpired("worker", 1)
        ):
            poses = sparrow.solve(self.instance, seed=0, deadline=monotonic() + 10,
                                  angles={"tall": 90}, diagnostic=log)
        self.assertIsNone(log["attempts"][-1]["checker_seconds"])
        self.assertEqual(log["outcome"], "worker_timeout")
        self.assertGreater(log["blf_n"], 0)
        self.assertEqual(validate(self.instance, export(self.instance, poses))["n"], log["blf_n"])

    def test_auto_keeps_last_checked_target_when_next_worker_fails(self):
        placements = [["tall", 0, 5, -90], ["tall", 13, 5, -90]]
        accepted = [subprocess.CompletedProcess([], 0, json.dumps({
            "width": 26, "placements": placements[:count],
        }), "") for count in (1, 2)]
        for failure in (subprocess.TimeoutExpired("worker", 1),
                        subprocess.CompletedProcess([], 0, "{", "")):
            with self.subTest(failure=failure):
                log = {}
                with patch.object(sparrow, "find_spec", return_value=True), patch.object(
                    sparrow, "run_native", side_effect=[*accepted, failure]
                ) as worker, patch.object(sparrow.blf, "solve", return_value=[]) as initial:
                    poses = sparrow.solve_auto(self.instance, seed=0, deadline=monotonic() + 30,
                                               angles={}, diagnostic=log, num_workers=2)
                initial.assert_called_once()
                self.assertEqual(log["num_workers"], 2)
                self.assertEqual([c.args[0]["config"]["num_workers"]
                                  for c in worker.call_args_list], [2, 2, 2])
                demands = [call.args[0]["items"][0]["demand"]
                           for call in worker.call_args_list]
                self.assertEqual(demands, [1, 2, 3])
                checked = validate(self.instance, export(self.instance, poses))
                self.assertEqual((checked["valid"], checked["n"], log["best_n"]), (True, 2, 2))
                self.assertGreaterEqual(log["blf_seconds"], 0)
                self.assertLessEqual(log["blf_seconds"], log["attempts"][0]["accepted_elapsed_s"])
                self.assertEqual(log["best_elapsed_s"], log["attempts"][1]["accepted_elapsed_s"])
                self.assertGreaterEqual(log["best_elapsed_s"], log["attempts"][0]["accepted_elapsed_s"])

    def test_binary_revisits_a_failed_midpoint_and_keeps_the_last_valid_kit(self):
        instance = parse_instance({"L": 20, "W": 4, "pieces": [
            {"id": "P", "quantity": 1, "vertices": [[0, 0], [2, 0], [2, 4], [0, 4]]}
        ]})
        calls = []

        def worker(request, timeout, progress):
            target = request["items"][0]["demand"]
            budget = request["config"]["total_computation_time"]
            calls.append((target, budget))
            if target == 5 and budget == 3:
                solution = {"width": 21, "placements": []}
            elif target <= 5:
                solution = {"width": 20, "placements": [["P", 3.1*i, 0, 0] for i in range(target)]}
            else:
                return subprocess.CompletedProcess([], 1, "", "native worker stopped")
            return subprocess.CompletedProcess([], 0, json.dumps(solution), "")

        log = {}
        with patch.object(sparrow, "find_spec", return_value=True), patch.object(
            sparrow.blf, "solve", return_value=[]
        ) as blf, patch.object(sparrow, "run_native", side_effect=worker):
            poses = sparrow.solve_binary(instance, seed=0, deadline=monotonic() + 108,
                                         angles={}, diagnostic=log)
        blf.assert_called_once()
        self.assertEqual(calls, [(5, 3), (2, 3), (3, 3), (4, 3), (5, 12), (6, 3)])
        self.assertEqual(validate(instance, export(instance, poses))["n"], 5)
        self.assertEqual(log["outcome"], "worker_error")

    def test_auto_stops_at_area_bound(self):
        instance = parse_instance({"L": 12, "W": 3, "pieces": [{
            "id": "tall", "quantity": 1, "vertices": [[0, 0], [3, 0], [3, 12], [0, 12]]
        }]})
        solution = {"width": 12, "placements": [["tall", 0, 3, -90]]}
        log = {}
        with patch.object(sparrow, "find_spec", return_value=True), patch.object(
            sparrow, "run_native", return_value=subprocess.CompletedProcess([], 0, json.dumps(solution))
        ) as worker:
            poses = sparrow.solve_auto(instance, seed=0, deadline=monotonic() + 30,
                                       angles={}, diagnostic=log)
        worker.assert_called_once()
        self.assertNotIn("stop_at_width", worker.call_args.args[0])
        self.assertEqual((log["outcome"], log["best_n"], len(poses)), ("area_bound", 1, 1))

    @unittest.skipUnless(find_spec("spyrrow"), "requires the sparrow extra")
    def test_early_exit_uses_first_feasible_fit_only(self):
        from spyrrow import ReportType
        from nesting.solvers.sparrow_worker import first_fit

        def candidate(width, angle):
            item = SimpleNamespace(id="tall", translation=(0, 5), rotation=angle, reflected=False)
            return SimpleNamespace(width=width, placed_items=[item])

        shapes = {"tall": self.instance.pieces["tall"].vertices}
        fits = candidate(12.058, -90)
        ignored = [(ReportType.ExplInfeas, fits), (ReportType.ExplImproving, fits),
                   (ReportType.ExplFeas, SimpleNamespace(width=15, placed_items=[]))]
        too_long = candidate(12, -90)
        too_long.placed_items.append(SimpleNamespace(id="tall", translation=(13, 5),
                                                     rotation=-90, reflected=False))
        ignored.append((ReportType.ExplFeas, too_long))
        self.assertIsNone(first_fit(ignored, shapes, 12, 1e-6))
        for phase in (ReportType.ExplFeas, ReportType.CmprFeas):
            reports = [*ignored, (phase, fits), (ReportType.CmprFeas, candidate(12, -90))]
            self.assertEqual(first_fit(reports, shapes, 12, 1e-6), (phase, fits))

    def test_early_exit_retries_rejected_candidate_before_advancing(self):
        instance = parse_instance({"L": 12, "W": 3, "pieces": [{
            "id": "tall", "quantity": 1, "vertices": [[0, 0], [3, 0], [3, 12], [0, 12]]
        }]})
        outputs = [subprocess.CompletedProcess([], 0, json.dumps({
            "width": 12, "placements": [["tall", 0, y, angle]], "exit_phase": phase
        })) for phase, y, angle in [("exploring", 0, 0), ("compressing", 3, -90)]]
        log = {}
        with patch.object(sparrow, "find_spec", return_value=True), patch.object(
            sparrow, "run_native", side_effect=outputs
        ) as worker, patch.object(sparrow, "checked_candidate", wraps=sparrow.checked_candidate) as check:
            poses = sparrow.solve_auto_early_exit(instance, seed=0, deadline=monotonic() + 30,
                                                  angles={}, diagnostic=log)
        self.assertEqual(check.call_count, 2)
        self.assertEqual([c.args[0]["stop_at_width"] for c in worker.call_args_list], [12, 12])
        self.assertEqual([(a["target"], a["budget_s"], a["exit_phase"]) for a in log["attempts"]],
                         [(1, 3, "exploring"), (1, 12, "compressing")])
        self.assertIn("outside fabric", log["attempts"][0]["result"])
        self.assertEqual(log["attempts"][1]["result"], "accepted")
        self.assertEqual(validate(instance, export(instance, poses))["n"], 1)

    def test_hybrid_skips_blf_and_uses_v2_bound_for_fresh_targets(self):
        def initial(instance, *, steps, **kwargs):
            steps.extend([dict(stage="1A", improvements=[]),
                          dict(stage="1B", improvements=[dict(target=1, accepted_elapsed_s=0.001)])])
            return 1, [Pose(1, "tall", 0, 5, -90)], {}, 0

        solution = dict(width=26, exit_phase="exploring",
                        placements=[["tall", 0, 5, -90], ["tall", 13, 5, -90]])
        log = {}
        with patch("nesting.solvers.sparrow_v2.stage_one", side_effect=initial), patch.object(
            sparrow.blf, "solve", side_effect=AssertionError("unexpected BLF")
        ), patch.object(sparrow, "find_spec", return_value=True), patch.object(
            sparrow, "run_native", side_effect=[subprocess.CompletedProcess([], 0, json.dumps(solution)),
                                                 subprocess.TimeoutExpired("worker", 3)]
        ) as worker:
            poses = sparrow.solve_hybrid(self.instance, seed=0, deadline=monotonic() + 30,
                                         angles={}, num_workers=2, diagnostic=log)
        requests = [c.args[0] for c in worker.call_args_list]
        self.assertEqual([r["items"][0]["demand"] for r in requests], [2, 3])
        self.assertTrue(all(r["stop_at_width"] == 30 and r["config"]["num_workers"] == 2 for r in requests))
        self.assertNotIn("blf_n", log)
        self.assertEqual((log["initial_n"], log["best_n"], log["outcome"]), (1, 2, "worker_timeout"))
        self.assertEqual(validate(self.instance, export(self.instance, poses))["n"], 2)

    def test_hybrid_keeps_checked_v2_layout_for_circles_and_exact_fit(self):
        for piece, expected in [
            (dict(id="p", quantity=1, vertices=[[0, 0], [8, 0], [8, 8], [0, 8]]), "area_bound"),
            (dict(id="disk", quantity=1, radius=2), "circle_fallback"),
        ]:
            instance = parse_instance({"L": 8, "W": 8, "pieces": [piece]})
            log = {}
            with self.subTest(piece=piece), patch.object(sparrow, "run_native") as worker:
                poses = sparrow.solve_hybrid(instance, seed=0, deadline=monotonic() + 5,
                                             angles={}, diagnostic=log)
                worker.assert_not_called()
                self.assertEqual(log["outcome"], expected)
                self.assertGreater(log["initial_n"], 0)
                self.assertEqual(log["initial_steps"][0]["stage"], "1A")
                self.assertLessEqual(log["best_elapsed_s"], log["initial_seconds"])
                self.assertEqual(validate(instance, export(instance, poses))["n"], log["initial_n"])

    def test_animation_distinguishes_trial_from_accepted_layout(self):
        def worker(request, timeout, progress):
            self.assertTrue(request["snapshots"])
            if request["items"][0]["demand"] > 1:
                raise subprocess.TimeoutExpired("worker", 1)
            solution = {
                "width": 13,
                "placements": [["tall", 0, 5, -90]],
                "snapshots": [{"stage": "exploring", "time": monotonic(), "width": 35,
                               "placements": [["tall", 22, 5, -90]]}],
            }
            return subprocess.CompletedProcess([], 0, json.dumps(solution))

        with patch.object(sparrow, "find_spec", return_value=True), patch.object(
            sparrow, "run_native", side_effect=worker
        ):
            trace = record(self.instance, "sparrow-auto", budget=10, seed=0, workers=2)
        trial = next(e for e in trace if e["stage"] == "exploring")
        self.assertEqual((trial["target"], trial["best"], trial["conflicts"]), (1, 0, [0]))
        self.assertEqual((trace[-1]["stage"], trace[-1]["checked_n"], trace[-1]["best"]), ("final", 1, 1))

    def test_circle_fallback_keeps_exact_circle(self):
        instance = parse_instance({"L": 8, "W": 8, "pieces": [
            {"id": "disk", "quantity": 2, "radius": 1}]})
        log = {}
        poses = sparrow.solve(instance, seed=0, deadline=monotonic() + 10, angles={}, diagnostic=log)
        self.assertEqual(log["outcome"], "circle_fallback")
        self.assertTrue(validate(instance, export(instance, poses))["valid"])
        self.assertGreater(log["blf_n"], 0)
