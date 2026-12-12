import json
import subprocess
import unittest
from importlib.util import find_spec
from time import monotonic
from unittest.mock import patch

from nesting.checker import validate
from nesting.model import export, parse_instance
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
        self.assertEqual((log["outcome"], log["best_n"], len(poses)), ("area_bound", 1, 1))

    def test_circle_fallback_keeps_exact_circle(self):
        instance = parse_instance({"L": 8, "W": 8, "pieces": [
            {"id": "disk", "quantity": 2, "radius": 1}]})
        log = {}
        poses = sparrow.solve(instance, seed=0, deadline=monotonic() + 10, angles={}, diagnostic=log)
        self.assertEqual(log["outcome"], "circle_fallback")
        self.assertTrue(validate(instance, export(instance, poses))["valid"])
        self.assertGreater(log["blf_n"], 0)
