"""Regression tests for disjoint 1B work, NFP proposals and the small Azure manifest."""

import json
import math
import tarfile
import tempfile
import unittest
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from shapely import MultiPoint

from experiments import azure, azure_runner, bench
from experiments.comparison import v4_stats
from nesting.checker import validate
from nesting.model import export, parse_instance
from nesting.solvers import SOLVERS, SOLVER_PARAMETERS
from nesting.solvers._cde import LayoutCDE
from nesting.solvers.scanline import Scanline, _chains, _gaps
from nesting.solvers.sparrow_v2 import _build_templates
from nesting.solvers.sparrow_v3 import _interleave_copies


class PilotTest(unittest.TestCase):
    def test_actual_split_and_guest_commands(self):
        solvers = azure.SUITES["pilot"]
        workers = azure.plan(solvers)
        self.assertEqual(sum(w["count"] for w in workers), 537)
        dev, hard, both = map(bench.split_inputs, ("dev", "hard", "dev-hard"))
        self.assertEqual(len(set(dev) & set(hard)), 3)
        self.assertEqual(both, list(dict.fromkeys(dev + hard)))
        for solver in solvers:
            args = azure_runner.command("test", 1, solver, [0, 1], None, azure.split_for(solvers))
            self.assertEqual(args[args.index("--split")+1], "dev-hard")
            self.assertEqual(args[-2:], ["--num-workers", "2"])
        if (bench.ROOT / "dataset/train").is_dir():
            with tempfile.TemporaryDirectory() as folder:
                filename = Path(folder) / "project.tgz"
                azure.bundle(filename, "dev-hard")
                with tarfile.open(filename) as tar:
                    names = tar.getnames()
                    self.assertEqual([x for x in names if x.startswith("dataset/")], both)
                    self.assertIn("experiments/splits/dev-hard.txt", names)
                    self.assertNotIn("experiments/splits/train.txt", names)
                    self.assertIn("nesting/solvers/scanline.py", names)

    def test_interleaving_is_stable_and_keeps_multiplicity(self):
        p, q = (SimpleNamespace(id=i, area=a) for i, a in [("P", 10), ("Q", 9)])
        rem = [(1, p), (2, p), (1, q), (2, q)]
        self.assertEqual(_interleave_copies(rem, 0.30), [(1, p), (1, q), (2, p), (2, q)])

    def test_chains_match_pairwise_minkowski_hull(self):
        a = np.array([[0., 0.], [5., 1.], [1., 8.]])
        b = np.array([[0., 0.], [4., 0.], [4., 4.], [0., 4.]])
        for x, y in [(a, b), (b, b), (b, a)]:
            lo, hi = _chains(x, y)
            expected = MultiPoint((x[:, None] - y).reshape(-1, 2)).convex_hull
            actual = MultiPoint(np.concatenate([lo, hi])).convex_hull
            self.assertAlmostEqual(actual.symmetric_difference(expected).area, 0.)
            self.assertTrue(all((np.diff(edge[:, 0]) >= -1e-9).all() for edge in (lo, hi)))

    def test_merge_intervals_per_line(self):
        blocks = [(np.array([0, 0, 0, 1]), np.array([-8., 2., 8., -20.]), np.array([4., 6., 20., 20.]))]
        x, y = _gaps(np.array([1., 2., 3.]), -1., 10., blocks)
        np.testing.assert_equal(x, [1., 3.])
        np.testing.assert_allclose(y, [6.0001, -1.])

    def test_scan_both_axes_and_pinned_angle(self):
        inst = parse_instance(dict(L=23, W=11, pieces=[dict(id="p", quantity=1,
            vertices=[[0, 0], [10, 0], [10, 10], [0, 10]])]))
        tpl = _build_templates(inst, {"p": 0})["p"]
        scan = Scanline(SOLVER_PARAMETERS["v5.0"])
        for axis in ("bottom", "left"):
            cde = LayoutCDE(inst)
            cde.add(1, tpl.orient(0), 0, 0)
            trial = {}
            hit = scan(cde, tpl, axis, monotonic()+2, trial)
            self.assertIsNotNone(hit)
            cde.add(2, *hit)
            self.assertEqual(hit[0].angle, 0)
            self.assertTrue(validate(inst, export(inst, cde.to_poses()))["valid"])
            self.assertEqual(trial["scan_hits"], 1)
            self.assertIsNone(scan(cde, tpl, axis, monotonic()+2, {}))

    def test_256_vertices_and_no_rng(self):
        inst = parse_instance(dict(L=105, W=45, pieces=[dict(id="disk", quantity=1, vertices=[
            [round(10+10*math.cos(i*math.tau/256), 6), round(10+10*math.sin(i*math.tau/256), 6)]
            for i in range(256)])]))
        for solver in ("v4.4", "v5.0"):
            log = {}
            with patch("nesting.solvers.sparrow_hybrid._try_target", return_value=None), \
                 patch("nesting.solvers.sparrow_v3.random.Random.uniform", side_effect=AssertionError):
                poses = SOLVERS[solver](inst, seed=0, angles={}, diagnostic=log, num_workers=1,
                                        deadline=monotonic()+5)
            result = export(inst, poses)
            self.assertTrue(validate(inst, result)["valid"])
            self.assertGreater(log["best_n"], 0)
            self.assertTrue(all(len(p["vertices"]) == 256 for p in result["placements"]))
            trials = log["initial_steps"][1]["trials"]
            self.assertEqual(len(trials), len({(t["target"], t["rank"]) for t in trials}))
            self.assertTrue(all(not t["shuffle"] for t in trials))
            json.dumps(log, allow_nan=False)

    def test_count_scan_saves_only_on_winning_route(self):
        step = dict(stage="1B", trials=[dict(scan_calls=4, scan_hits=2), dict(scan_calls=2, scan_hits=1)],
                    improvements=[dict(target=2, scan_hits=1)])
        s = v4_stats([dict(status="ok", solver_log=dict(initial_steps=[step], attempts=[]))])
        self.assertEqual((s["scan_calls"], s["scan_hits"], s["scan_kits"]), (6, 3, 1))
