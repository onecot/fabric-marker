import unittest
from time import monotonic

from nesting.checker import validate
from nesting.model import export, parse_instance
from nesting.solvers import SOLVERS


class BottomLeftFillTest(unittest.TestCase):
    def test_fills_notch_with_polygon_or_circle(self):
        outline = {
            "id": "L", "quantity": 1,
            "vertices": [[0, 0], [6, 0], [6, 2], [2, 2], [2, 6], [0, 6]],
        }
        for small in (
            {"id": "square", "quantity": 1, "vertices": [[0, 0], [2, 0], [2, 2], [0, 2]]},
            {"id": "disk", "quantity": 1, "radius": 1},
        ):
            with self.subTest(piece=small["id"]):
                instance = parse_instance({"L": 6, "W": 6, "pieces": [outline, small]})
                fallback = SOLVERS["shelf"](instance, seed=0, deadline=monotonic() + 10, angles={})
                self.assertEqual(fallback, [])
                poses = SOLVERS["blf"](instance, seed=0, deadline=monotonic() + 10, angles={})
                checked = validate(instance, export(instance, poses))
                self.assertTrue(checked["valid"], checked["errors"])
                self.assertEqual(checked["n"], 1)

    def test_keeps_shelf_when_extra_kit_does_not_fit(self):
        instance = parse_instance({"L": 5, "W": 6, "pieces": [{"id": "disk", "quantity": 1, "radius": 2}]})
        self.assertEqual(instance.upper_bound, 2)
        fallback = SOLVERS["shelf"](instance, seed=0, deadline=monotonic() + 10, angles={})
        poses = SOLVERS["blf"](instance, seed=0, deadline=monotonic() + 10, angles={})
        self.assertEqual(len(fallback), 1)
        self.assertEqual(poses, fallback)
