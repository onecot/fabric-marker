import math
import unittest

import shapely as sh

from experiments.failures import compact, diagnose, first_pass, free_disk, required_disk
from nesting.model import parse_instance


def trace(a, b, n, outcome="finished", attempts=()):
    return dict(initial_steps=[dict(stage="1A", n=a), dict(stage="1B", n=b)],
                initial_n=b, best_n=n, outcome=outcome, attempts=attempts)


class FailureTests(unittest.TestCase):
    def setUp(self):
        self.instance = parse_instance(dict(
            L=100, W=80, pieces=[dict(id="A", quantity=1, vertices=[[1, 1], [41, 1], [41, 41], [1, 41]])]
        ))

    def test_known_empty_disk_and_required_core(self):
        radius, upper, x, y = free_disk(100, 80, [sh.box(0, 0, 70, 80)])
        self.assertLessEqual(radius, 15)
        self.assertGreaterEqual(upper, 15)
        self.assertLessEqual(upper - radius, 1)
        self.assertGreaterEqual(min(x - 70, 100 - x, y, 80 - y), radius)
        radius, name = required_disk(self.instance)
        self.assertEqual(name, "A")
        self.assertAlmostEqual(radius, 20)
        lower, upper, *_ = free_disk(100, 80, [])
        self.assertEqual(lower, 40)
        self.assertLessEqual(upper, 41)

    def test_first_pass_uses_final_score_and_all_rivals(self):
        traces = [trace(2, 3, 4), trace(2, 3, 3), trace(2, 4, 5)]
        self.assertEqual(first_pass(traces, 3), ("1B", "hybrid-v3-ee"))
        self.assertEqual(first_pass(traces, 4), ("Sparrow", "hybrid-v3-ee"))
        with self.assertRaises(ValueError):
            first_pass(traces, 5)

    def test_no_previous_target_or_short_attempt_misreported_as_final_span(self):
        tries = [
            dict(target=1, seconds=3, result="accepted"),
            dict(target=2, seconds=4, occupied_length_mm=101, result="strip_too_long"),
            dict(target=2, seconds=80, result="worker_timeout"),
        ]
        logs = [trace(0, 0, 1, "worker_timeout", tries), trace(1, 2, 2), trace(1, 1, 1)]
        loss = diagnose(logs, 0, self.instance, [sh.box(0, 0, 70, 80)], (20, "A"))
        self.assertEqual((loss["native_tries"], loss["native_seconds"]), (2, 84))
        self.assertIsNone(loss["span_x_mm"])
        self.assertTrue(loss["must_move"])

    def test_filter_does_not_prove_span_or_insertion(self):
        attempt = dict(target=2, seconds=80, strip_length_mm=140, exit_phase="wall_limit")
        logs = [trace(1, 1, 2), trace(1, 1, 1), trace(1, 1, 1, "strip_too_long", [attempt])]
        loss = diagnose(logs, 2, self.instance, [sh.box(0, 0, 20, 80)], (20, "A"))
        self.assertEqual(loss["stop"], "strip_filter")
        self.assertIsNone(loss["span_x_mm"])
        self.assertFalse(loss["must_move"])
        attempt.update(actual_span_x_mm=101)
        self.assertEqual(diagnose(logs, 2, self.instance, [], (20, "A"))["stop"], "span")

    def test_compact_preview_restores_rotated_outline(self):
        row = dict(piece_id="A", vertices=[[60, 15], [60, 55], [20, 55], [20, 15]])
        shapes, poses = compact(self.instance, [[row]])
        index, x, y, angle = poses[0][0]
        for (u, v), (tx, ty) in zip(shapes[index][1], row["vertices"], strict=True):
            self.assertAlmostEqual(x + u * math.cos(angle) - v * math.sin(angle), tx, places=4)
            self.assertAlmostEqual(y + u * math.sin(angle) + v * math.cos(angle), ty, places=4)
