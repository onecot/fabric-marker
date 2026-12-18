import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from time import monotonic
from unittest.mock import patch

from experiments.bench import ROOT
from experiments.checkpoints import kits_at, search_effort
from experiments.report import timing_steps
from main import main
from nesting.checker import validate
from nesting.model import Pose, export, parse_instance, read_json, write_json
from nesting.solvers import SOLVERS, SOLVER_PARAMETERS, SPARROW_SOLVERS, sparrow, sparrow_hybrid, sparrow_v3

SYNTHETIC = ROOT / "experiments/cases"


class SparrowHybridTest(unittest.TestCase):
    def test_cli_stage_logs_and_independent_edge_margins(self):
        raw = {"L": 11, "W": 11, "pieces": [
            {"id": "panel", "quantity": 1, "vertices": [[0, 0], [10, 0], [10, 10], [0, 10]]},
        ]}
        with tempfile.TemporaryDirectory() as folder:
            source, output, trace = (Path(folder) / f for f in ("input.json", "out.json", "log.json"))
            write_json(source, raw)
            for solver in ("py-strip-v3", "hybrid-v3-ee", "sparrow-hybrid"):
                with self.subTest(solver=solver):
                    args = ["solve", str(source), "--solver", solver, "-o", str(output), "--budget", "2",
                            "--rotate", "panel=0", "--solver-log", str(trace), "--no-progress"]
                    if solver in SPARROW_SOLVERS:
                        args.extend(["--num-workers", "2"])
                    self.assertEqual(main(args), 0)
                    result, log = read_json(output), read_json(trace)
                    report = validate(parse_instance(raw), result)
                    self.assertTrue(report["valid"])
                    self.assertEqual(report["n"], 1)
                    edge = 0 if solver == "sparrow-hybrid" else 1e-4
                    self.assertAlmostEqual(result["placements"][0]["vertices"][0][0], edge)
                    self.assertEqual(log["initial_n"], 1)
                    self.assertEqual(log["attempts"], [])
                    self.assertEqual(kits_at(log, log["best_elapsed_s"]), 1)
                    self.assertEqual(timing_steps(log)[0]["stage"], "1A")
                    self.assertEqual("num_workers" in log, solver != "py-strip-v3")

    def test_registered_as_sparrow_solver(self):
        self.assertIs(SOLVERS["sparrow-hybrid"], sparrow.solve_hybrid)
        self.assertIs(SOLVERS["hybrid-v3-ee"], sparrow_hybrid.solve)
        self.assertIn("hybrid-v3-ee", SPARROW_SOLVERS)
        self.assertNotIn("py-strip-v3", SPARROW_SOLVERS)
        self.assertEqual(SOLVER_PARAMETERS["sparrow-hybrid"]["short_attempts_s"], (3, 12))
        self.assertEqual(SOLVER_PARAMETERS["hybrid-v3-ee"]["short_attempts_s"], ())

    def test_circle_fallback_returns_sparrow_v3_without_native_worker(self):
        instance = parse_instance(read_json(SYNTHETIC / "official.json"))
        log = {}
        with patch.object(sparrow_hybrid, "_try_target") as try_target:
            poses = sparrow_hybrid.solve(
                instance, seed=0, deadline=monotonic() + 8.0, angles={}, diagnostic=log
            )
        try_target.assert_not_called()
        report = validate(instance, export(instance, poses))
        self.assertTrue(report["valid"], report["errors"])
        self.assertGreaterEqual(report["n"], 430)
        self.assertEqual(log["outcome"], "circle_fallback")
        self.assertEqual(log["initial_n"], report["n"])
        self.assertEqual(log["warm_start"], "py-strip-v3")
        self.assertLessEqual(log["best_elapsed_s"], log["initial_seconds"])
        self.assertEqual(log["best_n"], report["n"])

    def test_starts_above_v3_keeps_best_and_matches_report_timing_steps(self):
        instance = parse_instance(
            {
                "L": 60,
                "W": 20,
                "pieces": [
                    {"id": "rect", "quantity": 1, "vertices": [[0, 0], [10, 0], [10, 5], [0, 5]]},
                ],
            }
        )
        warm_poses = [Pose(1, "rect", 0.0, 0.0, 0.0)]
        cand2 = [Pose(1, "rect", 0.0, 0.0, 0.0), Pose(2, "rect", 12.0, 0.0, 0.0)]
        cand3 = [*cand2, Pose(3, "rect", 24.0, 0.0, 0.0)]
        seen_targets = []

        def fake_v3(inst, *, diagnostic, **options):
            self.assertEqual(options["max_blueprints"], 2)
            self.assertEqual(options["p1b_cap_s"], 24)
            step = dict(stage="1A", n=1, seconds=0.2, checker_calls=1, checker_seconds=0.01,
                        improvements=[dict(target=1, accepted_elapsed_s=0.1)])
            diagnostic.update(initial_steps=[step], initial_n=1, initial_seconds=0.2, attempts=[])
            return warm_poses

        def fake_try(inst, target, seed, deadline, angles, log, caps, num_workers, progress):
            self.assertEqual(caps, (None,))
            self.assertEqual(num_workers, 2)
            seen_targets.append(target)
            if target == 2:
                log["attempts"].append(
                    {"target": 2, "budget_s": 3, "seconds": 0.4, "checker_seconds": 0.01, "result": "accepted"}
                )
                return cand2
            if target == 3:
                log["attempts"].append(
                    {"target": 3, "budget_s": 3, "seconds": 0.6, "checker_seconds": 0.01, "result": "accepted"}
                )
                return cand3
            log["attempts"].append(
                {"target": target, "budget_s": 3, "seconds": 1.0, "checker_seconds": None, "result": "worker_timeout"}
            )
            log["outcome"] = "worker_timeout"
            return None

        log = {}
        with patch.object(sparrow_hybrid, "find_spec", return_value=True), patch.object(
            sparrow_v3, "solve", side_effect=fake_v3
        ), patch.object(sparrow_hybrid, "_try_target", side_effect=fake_try):
            poses = sparrow_hybrid.solve(
                instance, seed=0, deadline=monotonic() + 30.0, angles={}, diagnostic=log, num_workers=2
            )

        self.assertEqual(seen_targets, [2, 3, 4])
        self.assertEqual(poses, cand3)
        self.assertEqual(log["initial_n"], 1)
        self.assertEqual(log["best_n"], 3)
        self.assertEqual(log["num_workers"], 2)
        steps = timing_steps(log)
        self.assertEqual([s["target"] for s in steps], [1, 2, 3, 4])
        self.assertEqual(steps[0]["stage"], "1A")
        self.assertEqual([s["result"] for s in steps], ["accepted", "accepted", "accepted", "worker_timeout"])

    @unittest.skipUnless(find_spec("spyrrow"), "requires the sparrow extra")
    def test_native_spyrrow_integration_concave_and_rotated_tall_rect(self):
        concave = parse_instance(read_json(SYNTHETIC / "concave.json"))
        log_c = {}
        poses_c = SOLVERS["hybrid-v3-ee"](
            concave, seed=0, deadline=monotonic() + 10.0, angles={}, diagnostic=log_c
        )
        rep_c = validate(concave, export(concave, poses_c))
        self.assertTrue(rep_c["valid"], rep_c["errors"])
        self.assertGreaterEqual(rep_c["n"], 21)

        tall = parse_instance(
            {
                "L": 30,
                "W": 8,
                "pieces": [
                    {"id": "tall", "quantity": 1, "vertices": [[2, 1], [5, 1], [5, 13], [2, 13]]},
                ],
            }
        )
        log_t = {}
        poses_t = SOLVERS["hybrid-v3-ee"](
            tall, seed=0, deadline=monotonic() + 10.0, angles={"tall": 90.0}, diagnostic=log_t
        )
        rep_t = validate(tall, export(tall, poses_t))
        self.assertTrue(rep_t["valid"], rep_t["errors"])
        self.assertGreaterEqual(rep_t["n"], 1)
        for pose in poses_t:
            self.assertAlmostEqual(pose.angle, 90.0, places=4)

    def test_checked_candidate_shifted_rescues_border_margin(self):
        instance = parse_instance(
            {
                "L": 60,
                "W": 20,
                "pieces": [
                    {"id": "rect", "quantity": 1, "vertices": [[0, 0], [28, 0], [28, 10], [0, 10]]},
                ],
            }
        )
        # Total span = 59.0 <= 60, even though width=60.5 and max_x=60.5 > 60
        shifted_sol = {
            "width": 60.5,
            "placements": [
                ["rect", 1.5, 0.0, 0.0],
                ["rect", 32.5, 0.0, 0.0],
            ],
        }
        attempt = {}
        poses, reason = sparrow_hybrid.shift_and_check_solution(instance, 2, shifted_sol, attempt)
        self.assertEqual(reason, "accepted")
        self.assertIsNotNone(poses)
        self.assertIn("shift_x_mm", attempt)
        rep = validate(instance, export(instance, poses))
        self.assertTrue(rep["valid"], rep["errors"])
        self.assertEqual(rep["n"], 2)

        # Oversized span = 61.0 > 60 must still be rejected
        oversized_sol = {
            "width": 61.0,
            "placements": [
                ["rect", 0.0, 0.0, 0.0],
                ["rect", 33.0, 0.0, 0.0],
            ],
        }
        poses2, reason2 = sparrow_hybrid.shift_and_check_solution(instance, 2, oversized_sol)
        self.assertIsNone(poses2)
        self.assertEqual(reason2, "strip_too_long")

    @unittest.skipUnless(find_spec("spyrrow"), "requires the sparrow extra")
    def test_early_exit_worker_stops_well_before_budget(self):
        instance = parse_instance(
            {
                "L": 250,
                "W": 120,
                "pieces": [
                    {"id": "rect", "quantity": 1, "vertices": [[0, 0], [100, 0], [100, 50], [0, 50]]},
                ],
            }
        )
        log = {"attempts": [], "outcome": None}
        poses = sparrow_hybrid._try_target(
            instance,
            target=4,
            seed=0,
            deadline=monotonic() + 15.0,
            angles={},
            log=log,
            caps=(10,),
            num_workers=1,
            progress=None,
        )
        self.assertIsNotNone(poses)
        rep = validate(instance, export(instance, poses))
        self.assertTrue(rep["valid"], rep["errors"])
        self.assertEqual(rep["n"], 4)
        self.assertTrue(log["attempts"][-1]["early_exit"])
        attempt = log["attempts"][-1]
        self.assertGreaterEqual(attempt["checker_calls"], 2)
        self.assertIn(attempt["exit_phase"], ("exploring", "compressing", "final"))
        self.assertEqual(timing_steps(dict(log, initial_steps=[], initial_n=3, target=4))[0]["checker_calls"],
                         attempt["checker_calls"])
        effort = search_effort([dict(solver_log=log)])
        self.assertEqual(effort["checker_calls"], attempt["checker_calls"])
        self.assertEqual(effort["checker_seconds"], attempt["checker_seconds"])
        self.assertLess(log["attempts"][-1]["seconds"], 4.0)
