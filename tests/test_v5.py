import json
import unittest
from time import monotonic
from unittest.mock import patch

import shapely

from experiments.azure_plan import SUITES, plan
from experiments.checkpoints import kits_at
from nesting.checker import validate
from nesting.model import Pose, export, parse_instance
from nesting.solvers import SOLVER_PARAMETERS, SOLVERS
from nesting.solvers._cde import LayoutCDE
from nesting.solvers.decomposed import DecomposedScan, convex_parts
from nesting.solvers.local_insert import improve
from nesting.solvers.ordered import trial_cap
from nesting.solvers.scanline import Scanline
from nesting.solvers.sparrow_v2 import _build_templates


def square(name, size):
    return dict(id=name, quantity=1, vertices=[[0, 0], [size, 0], [size, size], [0, size]])


def layout(*pieces, length=30, width=30):
    return parse_instance(dict(L=length, W=width, pieces=list(pieces)))


class V5Tests(unittest.TestCase):
    def test_budget_scales_with_geometry(self):
        a, b = (SOLVER_PARAMETERS[k] for k in ("v5.0", "v5.1"))
        self.assertEqual(trial_cap(a, 0, 1190, 32655), 8.)
        self.assertGreater(trial_cap(b, 0, 1190, 32655), 10.7)
        self.assertLess(trial_cap(b, 0, 500, 2500), trial_cap(b, 0, 500, 15000))
        self.assertLess(trial_cap(b, 12, 500, 15000), trial_cap(b, 0, 500, 15000))
        self.assertEqual(sum(w['count'] for w in plan(SUITES['v5'])), 537)

    def test_concave_gap_and_pinned_angle(self):
        notch = dict(id="u", quantity=1, vertices=[
            [0, 0], [30, 0], [30, 30], [22, 30], [22, 8], [8, 8], [8, 30], [0, 30]])
        for inner in [square("p", 10), dict(id="p", radius=5, quantity=1)]:
            inst = layout(notch, inner)
            ts = _build_templates(inst, {"u": 0, "p": 0})
            outer = ts["u"].orient(0)
            pieces = convex_parts(outer.exact_poly)
            self.assertGreater(len(pieces), 1)
            self.assertTrue(shapely.union_all(pieces).equals(outer.exact_poly))
            scan = DecomposedScan(SOLVER_PARAMETERS["v5.2"])
            for axis in ("left", "bottom"):
                cde = LayoutCDE(inst)
                cde.add(1, outer, 0, 0)
                if "vertices" in inner:
                    old = Scanline(SOLVER_PARAMETERS["v5.0"])
                    self.assertIsNone(old(cde, ts["p"], axis, monotonic()+1, {}))
                found = scan(cde, ts["p"], axis, monotonic()+1, {})
                self.assertIsNotNone(found)
                self.assertEqual(found[0].angle, 0)
                cde.add(1, *found)
                self.assertTrue(validate(inst, export(inst, cde.to_poses()))["valid"])

    def test_disk_and_polygon_order(self):
        for piece in [square("p", 10), dict(id="p", radius=5, quantity=1)]:
            inst = layout(dict(id="c", radius=5, quantity=1), piece, length=22, width=10)
            ts = _build_templates(inst, {"p": 0})
            cde = LayoutCDE(inst)
            cde.add(1, ts["c"].orient(0), 5, 5)
            scan = DecomposedScan(SOLVER_PARAMETERS['v5.2'])
            cde.add(1, *scan(cde, ts["p"], "left", monotonic()+1, {}))
            self.assertTrue(validate(inst, export(inst, cde.to_poses()))["valid"])

    def test_warm_insert_keeps_existing_poses_and_timing(self):
        inst = layout(square("s", 10), length=22, width=10)
        old = [Pose(1, "s", 0, 0)]
        log = dict(initial_steps=[], initial_n=1, best_n=1, attempts=[])
        now = monotonic()
        new = improve(inst, old, {"s": 0}, now, now+2, SOLVER_PARAMETERS["v5.3"], log, None)
        self.assertEqual(old, new[:1])
        self.assertEqual(kits_at(log, 2), 2)
        self.assertEqual(validate(inst, export(inst, new))["n"], 2)
        self.assertEqual(log["initial_steps"][0]["checker_calls"], 1)
        self.assertEqual(log["initial_n"], 1)
        self.assertEqual(log["best_n"], 2)

    def test_move_a_blocker_and_rollback_on_failed_check(self):
        inst = layout(square("s", 10), length=22, width=10)
        old = [Pose(1, "s", 6, 0)]
        for reject in (False, True):
            log = dict(initial_steps=[], best_n=1)
            now = monotonic()
            with patch("nesting.solvers.local_insert._check_stage_layout", return_value=False) if reject else self.subTest():
                result = improve(inst, old, {"s": 0}, now, now+1, SOLVER_PARAMETERS["v5.3"], log, None)
            self.assertEqual(old, [Pose(1, "s", 6, 0)])
            self.assertEqual(log['initial_steps'][0]['trials'][0]['ejected'], 1)
            self.assertEqual(len(result), 1 if reject else 2)
            self.assertTrue(validate(inst, export(inst, result))["valid"])

    def test_mixed_shapes_skip_native_and_export(self):
        inst = layout(square("s", 8), dict(id="c", quantity=1, radius=4))
        for version in SUITES['v5']:
            log = {}
            with patch("nesting.solvers.sparrow_hybrid._try_target", side_effect=AssertionError):
                poses = SOLVERS[version](inst, angles={}, seed=0, num_workers=1,
                                         deadline=monotonic()+2, diagnostic=log)
            report = validate(inst, export(inst, poses))
            self.assertTrue(report["valid"])
            self.assertGreater(report["n"], 0)
            self.assertEqual(report["n"], log["best_n"])
            json.dumps(log, allow_nan=False)
