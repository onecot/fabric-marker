import unittest
from time import monotonic

from experiments.bench import ROOT
from nesting.checker import validate
from nesting.model import export, parse_instance, read_json
from nesting.solvers import SOLVERS

SYNTHETIC = ROOT / "experiments/cases"
SAMPLE = ROOT / "dataset/train/set_000000.json"
HAS_DATASET = SAMPLE.is_file()


class SparrowV3SolverTest(unittest.TestCase):
    def solve_and_check(self, path, budget=6.0, seed=0, angles=None):
        instance = parse_instance(read_json(path))
        poses = SOLVERS["py-strip-v3"](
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
        self.assertGreaterEqual(report["n"], 430)

    def test_concave_beats_shelf(self):
        report, _ = self.solve_and_check(SYNTHETIC / "concave.json", budget=6.0)
        self.assertGreaterEqual(report["n"], 21)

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
    def test_dev_loss_recovery_set_000493(self):
        report, _ = self.solve_and_check(ROOT / "dataset/train/set_000493.json", budget=10.0)
        self.assertGreaterEqual(report["n"], 6)

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_dev_loss_recovery_set_000951(self):
        report, _ = self.solve_and_check(ROOT / "dataset/train/set_000951.json", budget=10.0)
        self.assertGreaterEqual(report["n"], 7)

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_dev_loss_recovery_set_000185(self):
        report, _ = self.solve_and_check(ROOT / "dataset/train/set_000185.json", budget=15.0)
        self.assertGreaterEqual(report["n"], 9)

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_dev_loss_recovery_set_000114(self):
        report, _ = self.solve_and_check(ROOT / "dataset/train/set_000114.json", budget=20.0)
        self.assertGreaterEqual(report["n"], 33)

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_forced_rotate_and_determinism(self):
        inst = parse_instance(read_json(SAMPLE))
        p1 = SOLVERS["py-strip-v3"](inst, seed=0, deadline=monotonic() + 15.0, angles={"piece4": 85.0})
        p2 = SOLVERS["py-strip-v3"](inst, seed=0, deadline=monotonic() + 15.0, angles={"piece4": 85.0})
        self.assertEqual(p1, p2)
        for pose in p1:
            if pose.piece_id == "piece4":
                self.assertAlmostEqual(pose.angle, 85.0, places=4)
        self.assertTrue(validate(inst, export(inst, p1))["valid"])

    @unittest.skipUnless(HAS_DATASET, "requires external dataset/ checkout")
    def test_tight_deadline_compliance(self):
        inst = parse_instance(read_json(SAMPLE))
        t0 = monotonic()
        poses = SOLVERS["py-strip-v3"](inst, seed=0, deadline=t0 + 1.5, angles={})
        elapsed = monotonic() - t0
        self.assertLess(elapsed, 3.0)
        self.assertTrue(validate(inst, export(inst, poses))["valid"])
