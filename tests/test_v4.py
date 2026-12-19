import json
import subprocess
import unittest
from time import monotonic
from unittest.mock import patch

from experiments.checkpoints import kits_at
from experiments.comparison import v4_stats
from experiments.failures import first_pass
from nesting.checker import validate
from nesting.model import Pose, export, parse_instance
from nesting.solvers import SOLVERS, SOLVER_PARAMETERS, sparrow_hybrid, v4
from nesting.solvers.v4_repair import repair_strip


def rectangle(length=93, width=50):
    return parse_instance(dict(L=length, W=width, pieces=[dict(
        id="part", quantity=1, vertices=[[0, 0], [50, 0], [50, 25], [0, 25]])]))


class V4Test(unittest.TestCase):
    def setUp(self):
        self.strip = dict(width=150, placements=[["part", 0, 0, 0], ["part", 51.2, 0, 0]])

    def test_branch_order_and_first_confirmation(self):
        inst = rectangle(200, 55)
        first = dict(stage="1A", checker_calls=1, checker_seconds=0.01,
                     improvements=[dict(target=1, accepted_elapsed_s=0.1)])

        def branch(name, times):
            return [Pose(1, "part", 0, 0)], dict(
                name=name, n=len(times)+1, checker_calls=len(times), checker_seconds=.01,
                improvements=[dict(target=i, accepted_elapsed_s=t) for i, t in enumerate(times, 2)])
        for focused, winner in [([0.5], "full"), ([0.5, 1.5], "full"), ([0.5, 1.5, 3.5], "focused")]:
            log = {}
            with patch("nesting.solvers.sparrow_v3.initial_blueprints", return_value=(1, [], [1], first)), \
                    patch.object(v4, "_branches", return_value=[branch("full", [1, 2]), branch("focused", focused)]):
                SOLVERS["v4.1"](inst, seed=0, angles={}, deadline=monotonic()+4, diagnostic=log)
            self.assertEqual(log["selected_branch"], winner)
            self.assertEqual(kits_at(log, 0.6), 2)
            self.assertEqual(kits_at(log, 4), log["best_n"])
            self.assertEqual(len(log["initial_steps"][1]["improvements"]), log["best_n"] - 1)
            self.assertFalse(log["attempts"])

    def test_strip_filter_uses_actual_bounds(self):
        inst = rectangle(110)
        self.assertEqual(sparrow_hybrid.shift_and_check_solution(inst, 2, self.strip)[1], "strip_too_long")
        poses, reason = sparrow_hybrid.shift_and_check_solution(inst, 2, self.strip, border_slack=None)
        self.assertEqual(reason, "accepted")
        self.assertTrue(validate(inst, export(inst, poses))["valid"])

    def test_repair_rotation_and_pins(self):
        inst = rectangle()
        for angles, works in [({}, True), ({"part": 0}, False)]:
            trace = dict(actual_span_x_mm=101.2, actual_span_y_mm=25)
            result = repair_strip(inst, 2, self.strip, trace, angles, None,
                                  deadline=monotonic()+1, seconds=1, max_overhang=50)
            self.assertEqual(result is not None, works)
            if works:
                self.assertTrue(any(p.angle for p in result))
                report = validate(inst, export(inst, result))
                self.assertTrue(report["valid"])
                self.assertEqual(report["n"], 2)
                self.assertEqual(trace["repair"]["result"], "accepted")
        self.assertEqual(self.strip["placements"][1], ["part", 51.2, 0, 0])

    def test_native_and_repair_keep_incumbent(self):
        inst = rectangle()
        traces = []
        for name in ("v4.1", "v4.2", "v4.3"):
            log = {}
            traces.append(log)

            def start(*args):
                args[-2].update(initial_steps=[dict(stage="1A", n=1, improvements=[])],
                                initial_n=1, best_n=1, best_elapsed_s=0)
                return [Pose(1, "part", 0, 0)]

            def native(request, *args, **kwargs):
                self.assertEqual(request["config"]["max_evaluations"], SOLVER_PARAMETERS[name]["max_evaluations"])
                self.assertEqual(request["config"]["num_workers"], 2)
                if request["target"] == 2:
                    return subprocess.CompletedProcess([], 0, json.dumps(self.strip), "")
                return subprocess.CompletedProcess([], 1, "", "intentional failure")

            with patch.object(v4, "_portfolio", side_effect=start), patch.object(v4, "find_spec", return_value=True), \
                    patch.object(sparrow_hybrid, "run_native", side_effect=native):
                poses = SOLVERS[name](inst, seed=0, angles={}, deadline=monotonic()+108, diagnostic=log)
            score = validate(inst, export(inst, poses))
            self.assertTrue(score["valid"])
            self.assertEqual(score["n"], 2 if name == "v4.3" else 1)
            self.assertEqual(log["best_n"], score["n"])
        self.assertEqual(traces[2]["outcome"], "worker_error")
        self.assertEqual(first_pass(traces, 1, ["v4.1", "v4.2", "v4.3"]), ("Sửa cục bộ", "v4.3"))
        stats = v4_stats([dict(status="ok", solver_log=traces[2])])
        self.assertEqual((stats["native"], stats["repair_tries"], stats["repaired"]), (0, 1, 1))

    def test_fallback_and_deadline(self):
        circle = parse_instance(dict(L=100, W=50, pieces=[dict(id="c", radius=24, quantity=1)]))
        for inst, budget in [(circle, 2), (rectangle(), -1), (rectangle(10, 10), 1)]:
            for name in v4.SOLVERS:
                log = {}
                with patch.object(sparrow_hybrid, "run_native", side_effect=AssertionError):
                    poses = SOLVERS[name](inst, seed=0, angles={}, deadline=monotonic()+budget,
                                          diagnostic=log, num_workers=1)
                score = validate(inst, export(inst, poses))
                self.assertTrue(score["valid"])
                self.assertEqual(log["best_n"], score["n"])
                if inst is circle:
                    self.assertGreater(score["n"], 0)
