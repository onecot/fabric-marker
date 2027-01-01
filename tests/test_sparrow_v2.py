import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from time import monotonic

from experiments.bench import ROOT
from nesting.checker import validate
from nesting.model import export, parse_instance, read_json, write_json
from nesting.solvers import SOLVERS
from nesting.solvers._cde import LayoutCDE
from nesting.solvers.sparrow_v2 import _build_templates, _compute_all_overlaps, _gls_try_separate

SYNTHETIC = ROOT / "experiments/cases"
SAMPLE = ROOT / "dataset/train/set_000000.json"
HAS_DATASET = SAMPLE.is_file()


class SparrowV2Test(unittest.TestCase):
    def solve_and_check(self, path, budget=6.0, seed=0, angles=None):
        instance = parse_instance(read_json(path))
        poses = SOLVERS["sparrow-v2"](
            instance,
            seed=seed,
            deadline=monotonic() + budget,
            angles=angles or {},
        )
        output = export(instance, poses)
        report = validate(instance, output)
        self.assertTrue(report["valid"], msg=f"{path.name}: {report['errors']}")
        return report, poses

    def test_official_circles_and_rectangles(self):
        report, _ = self.solve_and_check(SYNTHETIC / "official.json", budget=8.0)
        self.assertGreaterEqual(report["n"], 400)

    def test_concave_beats_shelf(self):
        report, _ = self.solve_and_check(SYNTHETIC / "concave.json", budget=6.0)
        self.assertGreaterEqual(report["n"], 20)

    def test_search_accepts_legal_gap_even_when_buffers_overlap(self):
        instance = parse_instance({"L": 22, "W": 10, "pieces": [
            {"id": "p", "quantity": 1, "vertices": [[0, 0], [10, 0], [10, 10], [0, 10]]},
        ]})
        templates = _build_templates(instance, {})
        shape = templates["p"].orient(0)
        layout = LayoutCDE(instance)
        layout.add(1, shape, 0, 0)
        layout.add(2, shape, 11.002, 0)
        self.assertGreater(_compute_all_overlaps(layout)[2], 0)
        self.assertTrue(_gls_try_separate(templates, layout, 2, random.Random(0), monotonic()))
        layout.update(1, shape, 10.99, 0)
        self.assertFalse(_gls_try_separate(templates, layout, 2, random.Random(0), monotonic()))

    def test_many_vertices_256(self):
        report, _ = self.solve_and_check(SYNTHETIC / "many_vertices.json", budget=6.0)
        self.assertGreaterEqual(report["n"], 6)

    def test_oversize_collinear_returns_empty(self):
        report, poses = self.solve_and_check(SYNTHETIC / "oversize_collinear.json", budget=2.0)
        self.assertEqual(poses, [])
        self.assertEqual(report["n"], 0)

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_set_000000_beats_shelf(self):
        report, _ = self.solve_and_check(SAMPLE, budget=10.0)
        self.assertGreaterEqual(report["n"], 28)

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_set_000750_no_regression(self):
        report, _ = self.solve_and_check(ROOT / "dataset/train/set_000750.json", budget=10.0)
        self.assertGreaterEqual(report["n"], 7)

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_forced_rotate_and_determinism(self):
        inst = parse_instance(read_json(SAMPLE))
        p1 = SOLVERS["sparrow-v2"](inst, seed=0, deadline=monotonic() + 3.0, angles={"piece4": 85.0})
        p2 = SOLVERS["sparrow-v2"](inst, seed=0, deadline=monotonic() + 3.0, angles={"piece4": 85.0})
        self.assertEqual(p1, p2)
        for pose in p1:
            if pose.piece_id == "piece4":
                self.assertAlmostEqual(pose.angle, 85.0, places=4)
        self.assertTrue(validate(inst, export(inst, p1))["valid"])

    def test_exact_sheet_and_interlock_wider_than_strip(self):
        for vertices, copies in [
            ([[0, 0], [6000, 0], [6000, 1500], [0, 1500]], 1),
            ([[0, 0], [5400, 0], [5400, 120], [1440, 120], [1440, 400], [0, 400]], 2),
        ]:
            raw = {"L": 6000, "W": 1500, "pieces": [{"id": "p", "quantity": copies, "vertices": vertices}]}
            with self.subTest(copies=copies), tempfile.TemporaryDirectory() as directory:
                source, output = (Path(directory) / f for f in ("input.json", "output.json"))
                write_json(source, raw)
                subprocess.run([sys.executable, str(ROOT / "main.py"), "solve", str(source),
                                "--solver", "sparrow-v2", "--budget", "3", "--no-progress",
                                "-o", str(output)], timeout=7, check=True)
                report = validate(parse_instance(raw), read_json(output))
                self.assertTrue(report["valid"])
                self.assertGreaterEqual(report["n"], 1)

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_tight_deadline_compliance(self):
        inst = parse_instance(read_json(SAMPLE))
        t0 = monotonic()
        poses = SOLVERS["sparrow-v2"](inst, seed=0, deadline=t0 + 1.5, angles={})
        elapsed = monotonic() - t0
        self.assertLess(elapsed, 3.0)
        self.assertTrue(validate(inst, export(inst, poses))["valid"])
