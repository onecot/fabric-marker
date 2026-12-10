import copy
import math
import unittest

from nesting.checker import validate
from nesting.model import parse_instance

EXAMPLE = {
    "L": 6000,
    "W": 1500,
    "pieces": [
        {"id": "R1", "quantity": 2, "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
        {"id": "C1", "quantity": 1, "radius": 50},
    ],
}
ONE = [
    {"set_id": 1, "piece_id": "R1", "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
    {"set_id": 1, "piece_id": "R1", "vertices": [[180, 0], [180, 60], [100, 60], [100, 0]]},
    {"set_id": 1, "piece_id": "C1", "center": [260, 50]},
]


class CheckerTest(unittest.TestCase):
    def check(self, rows, data=EXAMPLE):
        return validate(parse_instance(data), {"placements": rows})

    def test_official_examples(self):
        second = copy.deepcopy(ONE)
        for row in second:
            row["set_id"] = 2
            for p in row.get("vertices", [row.get("center")]):
                p[0] += 400
        for n, rows in enumerate([[], ONE, ONE + second]):
            result = self.check(rows)
            self.assertEqual(result["errors"], [])
            self.assertEqual(result["n"], n)
            self.assertAlmostEqual(result["WA"], 9000000 - n * (9600 + 2500 * math.pi))

    def test_invalid_solutions(self):
        cases = []
        for center in ([25, 50], [6049, 50], [30, 40]):
            rows = copy.deepcopy(ONE)
            rows[-1]["center"] = center
            cases.append(rows)
        reversed_order = copy.deepcopy(ONE)
        reversed_order[0]["vertices"].reverse()
        cases.extend([reversed_order, ONE[:-1]])
        for rows in cases:
            with self.subTest(rows=rows):
                result = self.check(rows)
                self.assertFalse(result["valid"])
                self.assertEqual((result["n"], result["WA"]), (0, 9000000))
                self.assertTrue(result["errors"][0]["placements"])

    def test_gap_threshold(self):
        for delta, valid in [(0, True), (-0.9e-6, True), (-1.1e-6, False)]:
            rows = copy.deepcopy(ONE)
            rows[-1]["center"] = [231 + delta, 50]
            self.assertEqual(self.check(rows)["valid"], valid)

    def test_asymmetric_reflection_and_containment(self):
        triangle = [[0, 0], [40, 0], [2, 20]]
        data = {"L": 100, "W": 100, "pieces": [{"id": "a", "quantity": 1, "vertices": triangle}]}
        row = {"set_id": 1, "piece_id": "a", "vertices": [[50 - x, y] for x, y in triangle]}
        self.assertFalse(self.check([row], data)["valid"])
        data["pieces"].append({"id": "b", "quantity": 1, "vertices": [[0, 0], [1, 0], [0, 1]]})
        row["vertices"] = triangle
        small = {"set_id": 1, "piece_id": "b", "vertices": [[3, 3], [4, 3], [3, 4]]}
        self.assertFalse(self.check([row, small], data)["valid"])

    def test_circle_circle(self):
        data = {"L": 20, "W": 20, "pieces": [{"id": "c", "quantity": 2, "radius": 2}]}
        rows = [{"set_id": 0, "piece_id": "c", "center": p} for p in [[2, 2], [7, 2]]]
        self.assertTrue(self.check(rows, data)["valid"])
        rows[1]["center"][0] = 6.99
        self.assertFalse(self.check(rows, data)["valid"])
