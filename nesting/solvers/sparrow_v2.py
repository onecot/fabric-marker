"""Sparrow-inspired 2D irregular nesting solver (tuned 3-stage pipeline).

Stage 1A: Dual-axis (horizontal rows + vertical columns) exact 180-degree
          interlocking strip packer with per-piece-type orientation hill-climbing.
Stage 1B: Rigid strip compaction + exact interior-pocket & raster BLF hybrid fill.
Stage 2 : Sparrow Exploration & Compression Guided Local Search (GLS) with
          free-space-guided SampleSearch, adaptive continuous Coordinate Descent,
          dynamic conflict weights, and alternating local/strip Ruin-and-Recreate.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from time import monotonic

import numpy as np
import shapely
from shapely import Point

from nesting.checker import timed_validate, validate
from nesting.model import Instance, Pose, export

from ._cde import (
    PAD,
    SAFE_GAP,
    LayoutCDE,
    OrientedShape,
    PieceTemplate,
    compute_pair_pocket_anchors,
    pair_overlap_loss,
    shapes_collide,
)


def _build_templates(instance: Instance, angles: dict[str, float], *,
                     edge_margin: float = 0.0) -> dict[str, PieceTemplate]:
    return {
        pid: PieceTemplate(piece, instance.length, instance.width, angles.get(pid), edge_margin=edge_margin)
        for pid, piece in instance.pieces.items()
    }


# ---------------------------------------------------------------------------
# Stage 1A: Dual-Axis Interlocking Strip Packer + Orientation Hill-Climbing
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _StripPattern:
    tpl: PieceTemplate
    axis: str  # "row" or "col"
    s0: OrientedShape
    s1: OrientedShape | None
    pitch_same: float
    d1: float
    d2: float
    pair_span: float
    avg_pitch: float
    thick: float  # height for "row", width for "col"
    span: float   # width for "row", height for "col"
    use_interlock: bool
    pair_pockets: tuple[tuple[float, float], ...]


def _binary_min_step(
    a: OrientedShape,
    b: OrientedShape,
    axis: str,
    lo: float,
    hi: float,
) -> float:
    for _ in range(14):
        mid = 0.5 * (lo + hi)
        if axis == "row":
            hit = shapes_collide(a, -a.minx, -a.miny, b, mid - b.minx, -b.miny)
        else:
            hit = shapes_collide(a, -a.minx, -a.miny, b, -b.minx, mid - b.miny)
        if hit:
            lo = mid
        else:
            hi = mid
    return hi + 1e-3


def _build_strip_patterns(tpl: PieceTemplate, axis: str) -> list[_StripPattern]:
    patterns: list[_StripPattern] = []
    cand_angles: list[float] = []
    raw_angles = list(tpl.valid_angles)
    if tpl.forced_angle is None and not tpl.is_circle:
        raw_angles.extend([0.0, 90.0])
    for a in raw_angles:
        am = a % 360.0
        s = tpl.orient(am)
        if s.tx_min > s.tx_max or s.ty_min > s.ty_max:
            continue
        mod180 = am % 180.0
        if all(min(abs(mod180 - (k % 180.0)), 180.0 - abs(mod180 - (k % 180.0))) >= 12.0 for k in cand_angles):
            cand_angles.append(am)
        if len(cand_angles) >= 4:
            break

    for ang in cand_angles:
        s0 = tpl.orient(ang)
        thick = s0.height if axis == "row" else s0.width
        span = s0.width if axis == "row" else s0.height
        pitch_same = _binary_min_step(s0, s0, axis, 0.0, span + SAFE_GAP + 0.02)

        use_interlock = False
        s1: OrientedShape | None = None
        d1 = pitch_same
        d2 = 2.0 * pitch_same
        pair_span = pitch_same + span
        pair_pockets: tuple[tuple[float, float], ...] = tuple(
            (px - s0.minx, py - s0.miny) for px, py in s0.pocket_anchors
        )

        if not tpl.is_circle and tpl.forced_angle is None:
            s1c = tpl.orient((ang + 180.0) % 360.0)
            if s1c.tx_min <= s1c.tx_max and s1c.ty_min <= s1c.ty_max:
                cand_d1 = _binary_min_step(s0, s1c, axis, 0.0, 2.0 * span + SAFE_GAP + 0.02)
                lo2, hi2 = max(0.0, cand_d1 * 0.5), cand_d1 + span + SAFE_GAP + 0.02
                for _ in range(14):
                    mid = 0.5 * (lo2 + hi2)
                    if axis == "row":
                        hit = (
                            shapes_collide(s0, -s0.minx, -s0.miny, s0, mid - s0.minx, -s0.miny)
                            or shapes_collide(s1c, cand_d1 - s1c.minx, -s1c.miny, s0, mid - s0.minx, -s0.miny)
                            or shapes_collide(
                                s1c, cand_d1 - s1c.minx, -s1c.miny, s1c, mid + cand_d1 - s1c.minx, -s1c.miny
                            )
                            or shapes_collide(s0, -s0.minx, -s0.miny, s1c, mid + cand_d1 - s1c.minx, -s1c.miny)
                        )
                    else:
                        hit = (
                            shapes_collide(s0, -s0.minx, -s0.miny, s0, -s0.minx, mid - s0.miny)
                            or shapes_collide(s1c, -s1c.minx, cand_d1 - s1c.miny, s0, -s0.minx, mid - s0.miny)
                            or shapes_collide(
                                s1c, -s1c.minx, cand_d1 - s1c.miny, s1c, -s1c.minx, mid + cand_d1 - s1c.miny
                            )
                            or shapes_collide(s0, -s0.minx, -s0.miny, s1c, -s1c.minx, mid + cand_d1 - s1c.miny)
                        )
                    if hit:
                        lo2 = mid
                    else:
                        hi2 = mid
                cand_d2 = hi2 + 1e-3
                # A fresh strip must be able to take at least one copy.
                # If only a single fits, use the single-copy pattern on this axis.
                along_limit = tpl.length if axis == "row" else tpl.width
                if (tpl.edge_margin + (cand_d1 + span) <= along_limit - tpl.edge_margin
                        and cand_d2 < 2.0 * pitch_same - 1.0):
                    use_interlock = True
                    s1 = s1c
                    d1 = cand_d1
                    d2 = cand_d2
                    pair_span = max(span, cand_d1 + span)
                    if axis == "row":
                        pair_pockets = compute_pair_pocket_anchors(
                            s0, -s0.minx, -s0.miny, s1c, cand_d1 - s1c.minx, -s1c.miny
                        )
                    else:
                        pair_pockets = compute_pair_pocket_anchors(
                            s0, -s0.minx, -s0.miny, s1c, -s1c.minx, cand_d1 - s1c.miny
                        )

        avg_pitch = 0.5 * d2 if use_interlock else pitch_same
        patterns.append(
            _StripPattern(
                tpl=tpl,
                axis=axis,
                s0=s0,
                s1=s1,
                pitch_same=pitch_same,
                d1=d1,
                d2=d2,
                pair_span=pair_span,
                avg_pitch=avg_pitch,
                thick=thick,
                span=span,
                use_interlock=use_interlock,
                pair_pockets=pair_pockets,
            )
        )
    return patterns


def _strip_limits(instance, chosen, axis):
    # Templates for a layout share one margin. V2 allows exact fits at the sheet edge.
    margin = chosen[0].tpl.edge_margin if chosen else 0.0
    along, cross = ((instance.length, instance.width) if axis == "row"
                    else (instance.width, instance.length))
    return along - margin, cross - margin, margin


def _eval_strip_score(
    instance: Instance,
    chosen: list[_StripPattern],
    n_kits: int,
    axis: str,
) -> tuple[bool, float]:
    """Fast analytic strip capacity evaluation returning (fits, smooth_used_cross)."""
    if n_kits <= 0:
        return True, 0.0
    along_lim, cross_lim, margin = _strip_limits(instance, chosen, axis)
    ordered = sorted(chosen, key=lambda p: (p.thick, p.avg_pitch), reverse=True)
    strips: list[list[float]] = []  # [cross_base, thick, cur_along]
    next_cross = margin

    for pat in ordered:
        rem = n_kits * pat.tpl.quantity
        while rem > 0:
            placed = False
            for strip in strips:
                cur_a = strip[2]
                need = pat.pair_span if (pat.use_interlock and rem >= 2) else pat.span
                if cur_a + need <= along_lim:
                    rightmost = cur_a
                    if pat.use_interlock and pat.s1 is not None:
                        while rem >= 2 and cur_a + pat.pair_span <= along_lim:
                            rightmost = max(rightmost, cur_a + pat.pair_span)
                            cur_a += pat.d2
                            rem -= 2
                        if rem == 1 and cur_a + pat.span <= along_lim:
                            rightmost = max(rightmost, cur_a + pat.span)
                            rem -= 1
                    else:
                        k = min(rem, int((along_lim - cur_a - pat.span) // pat.pitch_same) + 1)
                        rightmost = cur_a + (k - 1) * pat.pitch_same + pat.span
                        rem -= k
                    strip[2] = rightmost + SAFE_GAP
                    placed = True
                    break
            if not placed:
                strips.append([next_cross, pat.thick, margin])
                next_cross += pat.thick + SAFE_GAP
    used_cross = next_cross - SAFE_GAP
    last_frac = (strips[-1][2] / max(1.0, along_lim)) * strips[-1][1] if strips else 0.0
    smooth = used_cross - (strips[-1][1] - last_frac if strips else 0.0)
    return used_cross <= cross_lim, smooth


def _pack_strips(
    instance: Instance,
    chosen: list[_StripPattern],
    n_kits: int,
    axis: str,
    allow_overflow: bool = False,
) -> tuple[list[tuple[int, OrientedShape, float, float, int]], list[tuple[int, PieceTemplate]], list[tuple[float, float]]]:
    """Pack n_kits on strips; returns (placed_with_strip_idx, overflow, pair_pockets)."""
    if n_kits <= 0:
        return [], [], []
    along_lim, cross_lim, margin = _strip_limits(instance, chosen, axis)
    ordered = sorted(chosen, key=lambda p: (p.thick, p.avg_pitch), reverse=True)
    strips: list[list[float]] = []
    next_cross = margin
    placed: list[tuple[int, OrientedShape, float, float, int]] = []
    overflow: list[tuple[int, PieceTemplate]] = []
    pockets: list[tuple[float, float]] = []

    def add_item(kit_id: int, sh: OrientedShape, along: float, cross: float, s_idx: int) -> None:
        if axis == "row":
            placed.append((kit_id, sh, along - sh.minx, cross - sh.miny, s_idx))
        else:
            placed.append((kit_id, sh, cross - sh.minx, along - sh.miny, s_idx))

    for pat in ordered:
        s0 = pat.s0
        kit_ids = [kit for kit in range(1, n_kits + 1) for _ in range(pat.tpl.quantity)]
        pos = 0
        total = len(kit_ids)
        while pos < total:
            placed_on_strip = False
            for s_idx, strip in enumerate(strips):
                cross_base, _, cur_a = strip
                need = pat.pair_span if (pat.use_interlock and total - pos >= 2) else pat.span
                if cur_a + need <= along_lim:
                    rightmost = cur_a
                    if pat.use_interlock and pat.s1 is not None:
                        s1 = pat.s1
                        while total - pos >= 2 and cur_a + pat.pair_span <= along_lim:
                            add_item(kit_ids[pos], s0, cur_a, cross_base, s_idx)
                            add_item(kit_ids[pos + 1], s1, cur_a + pat.d1, cross_base, s_idx)
                            for px, py in pat.pair_pockets:
                                if axis == "row":
                                    pockets.append((cur_a + px, cross_base + py))
                                else:
                                    pockets.append((cross_base + px, cur_a + py))
                            rightmost = max(rightmost, cur_a + pat.pair_span)
                            cur_a += pat.d2
                            pos += 2
                        if total - pos == 1 and cur_a + pat.span <= along_lim:
                            add_item(kit_ids[pos], s0, cur_a, cross_base, s_idx)
                            for px, py in s0.pocket_anchors:
                                if axis == "row":
                                    pockets.append((cur_a - s0.minx + px, cross_base - s0.miny + py))
                                else:
                                    pockets.append((cross_base - s0.minx + px, cur_a - s0.miny + py))
                            rightmost = max(rightmost, cur_a + pat.span)
                            pos += 1
                    else:
                        while pos < total and cur_a + pat.span <= along_lim:
                            add_item(kit_ids[pos], s0, cur_a, cross_base, s_idx)
                            for px, py in s0.pocket_anchors:
                                if axis == "row":
                                    pockets.append((cur_a - s0.minx + px, cross_base - s0.miny + py))
                                else:
                                    pockets.append((cross_base - s0.minx + px, cur_a - s0.miny + py))
                            rightmost = cur_a + pat.span
                            cur_a += pat.pitch_same
                            pos += 1
                    strip[2] = rightmost + SAFE_GAP
                    placed_on_strip = True
                    break
            if not placed_on_strip:
                if next_cross + pat.thick > cross_lim:
                    if not allow_overflow:
                        return [], [(kid, pat.tpl) for kid in kit_ids[pos:]], []
                    overflow.extend((kid, pat.tpl) for kid in kit_ids[pos:])
                    break
                strips.append([next_cross, pat.thick, margin])
                next_cross += pat.thick + SAFE_GAP
    return placed, overflow, pockets


def _check_stage_layout(instance, poses, target, stats, started):
    report, seconds = timed_validate(instance, export(instance, poses))
    accepted = report["valid"] and report["n"] == target
    if stats is not None:
        stats["checker_calls"] += 1
        stats["checker_seconds"] += seconds
        if accepted:
            stats["improvements"].append(dict(target=target, accepted_elapsed_s=monotonic() - started))
    return accepted


def _run_stage_1a(
    instance: Instance, templates: dict[str, PieceTemplate], deadline: float, on_layout=None,
    *, stats=None, started=None,
) -> tuple[int, list[Pose], str, list[_StripPattern]]:
    """Dual-axis orientation hill-climbing strip packer."""
    upper = instance.upper_bound
    best_n = 0
    best_poses: list[Pose] = []
    best_axis = "row"
    best_chosen: list[_StripPattern] = []

    for axis in ("row", "col"):
        if monotonic() >= deadline:
            break
        all_pats = {pid: _build_strip_patterns(tpl, axis) for pid, tpl in templates.items()}
        if any(not v for v in all_pats.values()):
            continue
        pids = list(all_pats.keys())
        along_lim = float(instance.length) if axis == "row" else float(instance.width)
        cross_lim = float(instance.width) if axis == "row" else float(instance.length)
        inits = (
            lambda ps: min(ps, key=lambda p: (p.thick, p.avg_pitch)),
            lambda ps: min(ps, key=lambda p: (p.thick * p.avg_pitch, p.thick)),
            lambda ps: min(ps, key=lambda p: (p.avg_pitch, p.thick)),
            lambda ps: min(ps, key=lambda p: min(p.s0.angle, 360.0 - p.s0.angle)),
            lambda ps: max(
                ps,
                key=lambda p: int(cross_lim // (p.thick + SAFE_GAP))
                * int(along_lim // max(1.0, p.avg_pitch)),
            ),
        )
        for init_fn in inits:
            if monotonic() >= deadline:
                break
            cur = [init_fn(all_pats[pid]) for pid in pids]
            lo, hi = 0, upper
            while lo < hi and monotonic() < deadline:
                mid = (lo + hi + 1) // 2
                if _eval_strip_score(instance, cur, mid, axis)[0]:
                    lo = mid
                else:
                    hi = mid - 1
            best_cur = list(cur)

            while lo < upper and monotonic() < deadline:
                target = lo + 1
                fits, score = _eval_strip_score(instance, cur, target, axis)
                improved = True
                while improved and not fits and monotonic() < deadline:
                    improved = False
                    for i, pid in enumerate(pids):
                        orig = cur[i]
                        best_p = orig
                        for cand_p in all_pats[pid]:
                            if cand_p is orig:
                                continue
                            cur[i] = cand_p
                            f2, s2 = _eval_strip_score(instance, cur, target, axis)
                            if f2 or s2 < score - 1e-3:
                                fits, score, best_p = f2, s2, cand_p
                                improved = True
                                if fits:
                                    break
                        cur[i] = best_p
                        if fits:
                            break
                if fits:
                    lo = target
                    best_cur = list(cur)
                else:
                    cur = list(best_cur)
                    break

            if lo > best_n or not best_chosen:
                placed, overflow, _ = _pack_strips(instance, best_cur, lo, axis, allow_overflow=False)
                if not overflow and lo > 0:
                    cand_poses = [Pose(k, sh.piece_id, tx, ty, sh.angle) for k, sh, tx, ty, _ in placed]
                    if _check_stage_layout(instance, cand_poses, lo, stats, started):
                        best_n = lo
                        best_poses = cand_poses
                        if on_layout:
                            on_layout(f"strips_{axis}", lo, best_poses)
                        best_axis = axis
                        best_chosen = list(best_cur)
                elif not best_chosen:
                    best_axis = axis
                    best_chosen = list(best_cur)
    return best_n, best_poses, best_axis, best_chosen


# ---------------------------------------------------------------------------
# Stage 1B: Rigid Strip Compaction + Exact Pocket & Raster Hybrid Fill
# ---------------------------------------------------------------------------

def _slide_down_and_left(
    cde: LayoutCDE,
    shape: OrientedShape,
    tx: float,
    ty: float,
    exclude: int = -1,
    steps: int = 5,
) -> tuple[float, float]:
    if ty > shape.ty_min + 0.25:
        if not cde.collides_any(shape, tx, shape.ty_min, exclude=exclude):
            ty = shape.ty_min
        else:
            lo, hi = shape.ty_min, ty
            for _ in range(steps):
                mid = 0.5 * (lo + hi)
                if cde.collides_any(shape, tx, mid, exclude=exclude):
                    lo = mid
                else:
                    hi = mid
            ty = hi

    if tx > shape.tx_min + 0.25:
        if not cde.collides_any(shape, shape.tx_min, ty, exclude=exclude):
            tx = shape.tx_min
        else:
            lo, hi = shape.tx_min, tx
            for _ in range(steps):
                mid = 0.5 * (lo + hi)
                if cde.collides_any(shape, mid, ty, exclude=exclude):
                    lo = mid
                else:
                    hi = mid
            tx = hi

    if ty > shape.ty_min + 0.25:
        lo, hi = shape.ty_min, ty
        for _ in range(3):
            mid = 0.5 * (lo + hi)
            if cde.collides_any(shape, tx, mid, exclude=exclude):
                lo = mid
            else:
                hi = mid
        ty = hi
    return tx, ty


def _find_raster_blf_pose(
    cde: LayoutCDE,
    tpl: PieceTemplate,
    angles_to_try: tuple[float, ...],
    deadline: float,
    best_right_limit: float | None = None,
) -> tuple[OrientedShape, float, float] | None:
    best_right = best_right_limit if best_right_limit is not None else float("inf")
    best_score = float("inf")
    best_pose: tuple[OrientedShape, float, float] | None = None
    res = cde.res
    nudges = (
        (0.0, 0.0),
        (res * 0.5, 0.0),
        (-res * 0.5, 0.0),
        (0.0, res * 0.5),
        (0.0, -res * 0.5),
    )

    for ang in angles_to_try:
        if monotonic() >= deadline:
            return best_pose
        shape = tpl.orient(ang)
        if shape.tx_min > shape.tx_max or shape.ty_min > shape.ty_max:
            continue
        x_limit = min(shape.tx_max, best_right - shape.maxx)
        if x_limit < shape.tx_min:
            continue

        found_for_angle = False
        for batch in cde.iter_raster_candidates(shape, x_limit):
            if monotonic() >= deadline:
                return best_pose
            for cand_tx, cand_ty in batch:
                for dx, dy in nudges:
                    tx = min(shape.tx_max, max(shape.tx_min, cand_tx + dx))
                    ty = min(shape.ty_max, max(shape.ty_min, cand_ty + dy))
                    if tx > x_limit:
                        continue
                    if not cde.collides_any(shape, tx, ty):
                        tx_s, ty_s = _slide_down_and_left(cde, shape, tx, ty, steps=5)
                        right_edge = tx_s + shape.maxx
                        score = right_edge + 0.02 * (ty_s + shape.miny)
                        if score < best_score:
                            best_score = score
                            best_right = min(best_right, right_edge)
                            best_pose = (shape, tx_s, ty_s)
                        found_for_angle = True
                        break
                if found_for_angle:
                    break
            if found_for_angle:
                break
    return best_pose


def _try_pocket_and_raster_pose(
    cde: LayoutCDE,
    tpl: PieceTemplate,
    angles_to_try: tuple[float, ...],
    pocket_pts: list[tuple[float, float]],
    deadline: float,
) -> tuple[OrientedShape, float, float] | None:
    """Check explicit interior concave pocket centers first, then raster BLF."""
    for px, py in pocket_pts:
        if monotonic() >= deadline:
            return None
        for ang in angles_to_try:
            shape = tpl.orient(ang)
            if shape.tx_min > shape.tx_max or shape.ty_min > shape.ty_max:
                continue
            cx_local = 0.5 * (shape.minx + shape.maxx)
            cy_local = 0.5 * (shape.miny + shape.maxy)
            bx = px - cx_local
            by = py - cy_local
            for dx, dy in ((0.0, 0.0), (-2.0, 0.0), (2.0, 0.0), (0.0, -2.0), (0.0, 2.0)):
                tx = bx + dx
                ty = by + dy
                if shape.tx_min <= tx <= shape.tx_max and shape.ty_min <= ty <= shape.ty_max:
                    if not cde.collides_any(shape, tx, ty):
                        tx_s, ty_s = _slide_down_and_left(cde, shape, tx, ty, steps=4)
                        return shape, tx_s, ty_s
    return _find_raster_blf_pose(cde, tpl, angles_to_try, deadline)


def _compact_strips_rigid(
    cde: LayoutCDE,
    strip_groups: list[list[int]],
    axis: str,
    deadline: float,
) -> None:
    """Rigidly slide each strip downward (row) or leftward (col) against earlier strips."""
    if len(strip_groups) <= 1:
        return

    def item_geom(it):
        if it.world_buf is not None:
            return it.world_buf
        r_safe = it.shape.radius + PAD + max(0.05, it.shape.radius * 0.006)
        return Point(it.tx, it.ty).buffer(r_safe, quad_segs=8)

    fixed_union = shapely.unary_union([item_geom(cde.items[i]) for i in strip_groups[0]])
    for group in strip_groups[1:]:
        if monotonic() >= deadline or not group:
            break
        if axis == "row":
            max_shift = min(cde.items[i].ty - cde.items[i].shape.ty_min for i in group)
        else:
            max_shift = min(cde.items[i].tx - cde.items[i].shape.tx_min for i in group)
        g_union = shapely.unary_union([item_geom(cde.items[i]) for i in group])

        if max_shift > 0.2:
            lo, hi = 0.0, max_shift
            for _ in range(10):
                mid = 0.5 * (lo + hi)
                if axis == "row":
                    shifted = shapely.transform(g_union, lambda pts, d=mid: pts - (0.0, d))
                else:
                    shifted = shapely.transform(g_union, lambda pts, d=mid: pts - (d, 0.0))
                if shapely.intersects(shifted, fixed_union):
                    hi = mid
                else:
                    lo = mid
            shift = max(0.0, lo - 1e-3)
        else:
            shift = 0.0

        if shift > 0.05:
            for idx in group:
                it = cde.items[idx]
                if axis == "row":
                    cde.update(idx, it.shape, it.tx, it.ty - shift)
                else:
                    cde.update(idx, it.shape, it.tx - shift, it.ty)
            if axis == "row":
                g_union = shapely.transform(g_union, lambda pts, d=shift: pts - (0.0, d))
            else:
                g_union = shapely.transform(g_union, lambda pts, d=shift: pts - (d, 0.0))
        fixed_union = shapely.unary_union([fixed_union, g_union])


def _run_stage_1b(
    instance: Instance,
    templates: dict[str, PieceTemplate],
    best_n: int,
    best_poses: list[Pose],
    best_axis: str,
    best_chosen: list[_StripPattern],
    deadline: float,
    on_layout=None,
    *, stats=None, started=None,
) -> tuple[int, list[Pose]]:
    """Rigid strip compaction + exact pocket-first hybrid fill strictly above best_n."""
    upper = instance.upper_bound
    if best_n >= upper or not best_chosen or monotonic() >= deadline:
        return best_n, best_poses

    ordered_pats = sorted(best_chosen, key=lambda p: (p.thick, p.avg_pitch), reverse=True)
    cut_candidates = [len(ordered_pats), max(1, len(ordered_pats) // 2)]
    concave_cut = sum(1 for p in ordered_pats if p.tpl.base_pockets)
    if 0 < concave_cut < len(ordered_pats) and concave_cut not in cut_candidates:
        cut_candidates.append(concave_cut)

    for cut in cut_candidates:
        while best_n < upper and monotonic() < deadline:
            n_try = best_n + 1
            head_pats = ordered_pats[:cut]
            tail_pats = ordered_pats[cut:]
            placed, overflow, pockets = _pack_strips(
                instance, head_pats, n_try, best_axis, allow_overflow=True
            )
            cde = LayoutCDE(instance)
            groups_map: dict[int, list[int]] = {}
            for kit_id, sh, tx, ty, s_idx in placed:
                idx = cde.add(kit_id, sh, tx, ty)
                groups_map.setdefault(s_idx, []).append(idx)
            strip_groups = [groups_map[k] for k in sorted(groups_map)]
            _compact_strips_rigid(cde, strip_groups, best_axis, deadline)
            if on_layout:
                on_layout("compacted", n_try, cde.to_poses())

            # Collect post-compaction pocket centers from CDE directly
            all_pockets: list[tuple[float, float]] = []
            for it in cde.items:
                for px, py in it.shape.pocket_anchors:
                    all_pockets.append((it.tx + px, it.ty + py))
            if not all_pockets and pockets:
                all_pockets = pockets

            rem_pieces: list[tuple[int, PieceTemplate]] = list(overflow)
            for pat in tail_pats:
                for kit_id in range(1, n_try + 1):
                    for _ in range(pat.tpl.quantity):
                        rem_pieces.append((kit_id, pat.tpl))
            rem_pieces.sort(key=lambda x: x[1].area, reverse=True)

            ok_fill = True
            for kit_id, tpl in rem_pieces:
                if monotonic() >= deadline:
                    ok_fill = False
                    break
                found = _try_pocket_and_raster_pose(
                    cde, tpl, tpl.valid_angles[:4], all_pockets, deadline
                )
                if found is None:
                    ok_fill = False
                    break
                cde.add(kit_id, *found)

            if ok_fill:
                candidate = cde.to_poses()
                if _check_stage_layout(instance, candidate, n_try, stats, started):
                    best_n = n_try
                    best_poses = candidate
                    if on_layout:
                        on_layout("pockets", n_try, best_poses)
                    continue
            break
    return best_n, best_poses


# ---------------------------------------------------------------------------
# Stage 2: Upgraded Sparrow Exploration & Compression Guided Local Search
# ---------------------------------------------------------------------------

def _compress_cde(cde: LayoutCDE, deadline: float) -> None:
    order = sorted(range(len(cde.items)), key=lambda i: (cde.items[i].bx0, cde.items[i].by0))
    for i in order:
        if monotonic() >= deadline:
            break
        it = cde.items[i]
        tx, ty = _slide_down_and_left(cde, it.shape, it.tx, it.ty, exclude=i, steps=5)
        if tx != it.tx or ty != it.ty:
            cde.update(i, it.shape, tx, ty)


def _sample_search_pose(
    cde: LayoutCDE,
    tpl: PieceTemplate,
    cur_shape: OrientedShape | None,
    cur_tx: float | None,
    cur_ty: float | None,
    exclude: int,
    weights: dict[tuple[int, int], float] | None,
    rng: random.Random,
    pocket_pts: list[tuple[float, float]],
) -> tuple[OrientedShape, float, float]:
    best_pair: tuple[float, float] | None = None
    best_pose: tuple[OrientedShape, float, float] | None = None

    if cur_shape is not None and cur_tx is not None and cur_ty is not None:
        best_pair = cde.exact_overlap_for_pose(cur_shape, cur_tx, cur_ty, exclude, weights)
        best_pose = (cur_shape, cur_tx, cur_ty)
        if best_pair[1] == 0.0:
            return best_pose

    angles: list[float] = list(tpl.valid_angles[:4])
    if cur_shape is not None:
        if cur_shape.angle not in angles:
            angles.insert(0, cur_shape.angle)
        if not tpl.is_circle and tpl.forced_angle is None:
            angles.extend([(cur_shape.angle + d) % 360.0 for d in (90.0, 180.0, -10.0, 10.0, -3.5, 3.5)])

    uniq_angles: list[float] = []
    for a in angles:
        am = round(a % 360.0, 3)
        if all(min(abs(am - u), 360.0 - abs(am - u)) >= 1.5 for u in uniq_angles):
            uniq_angles.append(am)

    large_layout = len(cde.items) > 450
    max_ang = 3 if large_layout else 5
    free_pts = cde.sample_free_world_points(rng, 10 if large_layout else 14)
    exact_candidates: list[tuple[OrientedShape, float, float]] = []

    for idx_a, ang in enumerate(uniq_angles[:max_ang]):
        shape = tpl.orient(ang)
        if shape.tx_min > shape.tx_max or shape.ty_min > shape.ty_max:
            continue
        txs: list[float] = []
        tys: list[float] = []

        if cur_tx is not None and cur_ty is not None:
            for radius_xy in (20.0, 75.0, 240.0):
                for _ in range(3):
                    txs.append(min(shape.tx_max, max(shape.tx_min, cur_tx + rng.uniform(-radius_xy, radius_xy))))
                    tys.append(min(shape.ty_max, max(shape.ty_min, cur_ty + rng.uniform(-radius_xy, radius_xy))))

        for px, py in pocket_pts[:4]:
            tx = px - 0.5 * (shape.minx + shape.maxx)
            ty = py - 0.5 * (shape.miny + shape.maxy)
            if shape.tx_min <= tx <= shape.tx_max and shape.ty_min <= ty <= shape.ty_max:
                txs.append(tx)
                tys.append(ty)

        # Free-space-guided samples directly targeting occ == 0 regions
        cx_loc = 0.5 * (shape.minx + shape.maxx)
        cy_loc = 0.5 * (shape.miny + shape.maxy)
        for wx, wy in free_pts:
            txs.append(min(shape.tx_max, max(shape.tx_min, wx - cx_loc)))
            tys.append(min(shape.ty_max, max(shape.ty_min, wy - cy_loc)))

        n_glob = 6 if large_layout else (12 if idx_a < 3 else 6)
        for _ in range(n_glob):
            if large_layout and cur_tx is not None:
                txs.append(min(shape.tx_max, max(shape.tx_min, cur_tx + rng.uniform(-600.0, 600.0))))
                tys.append(rng.uniform(shape.ty_min, shape.ty_max))
            else:
                txs.append(rng.uniform(shape.tx_min, shape.tx_max))
                tys.append(rng.uniform(shape.ty_min, shape.ty_max))

        if not txs:
            continue
        arr_x = np.asarray(txs, dtype=np.float64)
        arr_y = np.asarray(tys, dtype=np.float64)
        costs = cde.batch_surrogate_cost(shape, arr_x, arr_y, exclude=exclude, weights=weights)
        for k in np.argsort(costs)[:2]:
            exact_candidates.append((shape, float(arr_x[k]), float(arr_y[k])))

    for shape, tx, ty in exact_candidates:
        pair = cde.exact_overlap_for_pose(shape, tx, ty, exclude, weights)
        if best_pair is None or pair < best_pair:
            best_pair = pair
            best_pose = (shape, tx, ty)
            if pair[1] == 0.0:
                return best_pose

    if best_pose is None:
        shape = tpl.orient(tpl.valid_angles[0])
        return shape, shape.tx_min, shape.ty_min
    return best_pose


def _coordinate_descent(
    cde: LayoutCDE,
    tpl: PieceTemplate,
    shape: OrientedShape,
    tx: float,
    ty: float,
    exclude: int,
    weights: dict[tuple[int, int], float] | None,
    deadline: float,
) -> tuple[OrientedShape, float, float, float, float]:
    best_w, best_u = cde.exact_overlap_for_pose(shape, tx, ty, exclude, weights)
    if best_u == 0.0:
        return shape, tx, ty, best_w, best_u

    can_rotate = not tpl.is_circle and tpl.forced_angle is None
    for dxy, dang in ((24.0, 10.0), (8.0, 3.5), (2.2, 1.2), (0.5, 0.4)):
        if dxy < 1.0 and best_u > 300.0:
            break
        if monotonic() >= deadline or best_u == 0.0:
            break
        improved = True
        iters = 0
        while improved and iters < 3 and monotonic() < deadline and best_u > 0.0:
            improved = False
            iters += 1
            for dx, dy in ((dxy, 0.0), (-dxy, 0.0), (0.0, dxy), (0.0, -dxy)):
                nx = min(shape.tx_max, max(shape.tx_min, tx + dx))
                ny = min(shape.ty_max, max(shape.ty_min, ty + dy))
                if nx == tx and ny == ty:
                    continue
                w, u = cde.exact_overlap_for_pose(shape, nx, ny, exclude, weights)
                if (w, u) < (best_w, best_u):
                    tx, ty, best_w, best_u = nx, ny, w, u
                    improved = True
                    if best_u == 0.0:
                        return shape, tx, ty, best_w, best_u
            if can_rotate:
                for da in (dang, -dang):
                    nshape = tpl.orient(shape.angle + da)
                    if nshape.tx_min > nshape.tx_max or nshape.ty_min > nshape.ty_max:
                        continue
                    nx = min(nshape.tx_max, max(nshape.tx_min, tx))
                    ny = min(nshape.ty_max, max(nshape.ty_min, ty))
                    w, u = cde.exact_overlap_for_pose(nshape, nx, ny, exclude, weights)
                    if (w, u) < (best_w, best_u):
                        shape, tx, ty, best_w, best_u = nshape, nx, ny, w, u
                        improved = True
                        if best_u == 0.0:
                            return shape, tx, ty, best_w, best_u
    return shape, tx, ty, best_w, best_u


def _compute_all_overlaps(
    cde: LayoutCDE,
) -> tuple[dict[tuple[int, int], float], list[float], float]:
    n = len(cde.items)
    pair_ov: dict[tuple[int, int], float] = {}
    item_ov = [0.0] * n
    total = 0.0
    for i, a in enumerate(cde.items):
        for j in cde.query_bbox(a.bx0, a.by0, a.bx1, a.by1, exclude=i):
            if j <= i:
                continue
            b = cde.items[j]
            ov = pair_overlap_loss(
                a.shape,
                a.tx,
                a.ty,
                b.shape,
                b.tx,
                b.ty,
                exact_a=a.world_exact,
                buf_a=a.world_buf,
                exact_b=b.world_exact,
                buf_b=b.world_buf,
            )
            if ov > 0.0:
                pair_ov[(i, j)] = ov
                item_ov[i] += ov
                item_ov[j] += ov
                total += ov
    return pair_ov, item_ov, total


def _update_item_overlaps(
    cde: LayoutCDE,
    idx: int,
    pair_ov: dict[tuple[int, int], float],
    item_ov: list[float],
    total: float,
) -> float:
    for k in [k for k in pair_ov if k[0] == idx or k[1] == idx]:
        ov = pair_ov.pop(k)
        item_ov[k[0]] = max(0.0, item_ov[k[0]] - ov)
        item_ov[k[1]] = max(0.0, item_ov[k[1]] - ov)
        total = max(0.0, total - ov)

    a = cde.items[idx]
    for j in cde.query_bbox(a.bx0, a.by0, a.bx1, a.by1, exclude=idx):
        b = cde.items[j]
        ov = pair_overlap_loss(
            a.shape,
            a.tx,
            a.ty,
            b.shape,
            b.tx,
            b.ty,
            exact_a=a.world_exact,
            buf_a=a.world_buf,
            exact_b=b.world_exact,
            buf_b=b.world_buf,
        )
        if ov > 0.0:
            key = (idx, j) if idx < j else (j, idx)
            pair_ov[key] = ov
            item_ov[idx] += ov
            item_ov[j] += ov
            total += ov
    return total


def _collect_pockets(cde: LayoutCDE) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for it in cde.items:
        for px, py in it.shape.pocket_anchors:
            pts.append((it.tx + px, it.ty + py))
    return pts


def _ruin_and_recreate(
    cde: LayoutCDE,
    templates: dict[str, PieceTemplate],
    weights: dict[tuple[int, int], float],
    rng: random.Random,
    deadline: float,
    pivot_idx: int,
    strip_mode: bool,
) -> None:
    if len(cde.items) <= 4 or pivot_idx >= len(cde.items):
        return
    piv = cde.items[pivot_idx]
    if strip_mode:
        # Vertical strip-window ruin around pivot
        window = [
            it.idx
            for it in cde.items
            if piv.tx - 450.0 <= it.bx0 <= piv.tx + 450.0
        ]
        if len(window) < 6:
            dists = sorted((abs(it.tx - piv.tx), it.idx) for it in cde.items)
            victim_ids = {idx for _, idx in dists[: min(16, max(6, len(cde.items) // 5))]}
        else:
            rng.shuffle(window)
            victim_ids = set(window[:18])
            victim_ids.add(pivot_idx)
    else:
        dists = sorted((math.hypot(it.tx - piv.tx, it.ty - piv.ty), it.idx) for it in cde.items)
        k_remove = min(len(cde.items), max(6, min(14, len(cde.items) // 5)))
        victim_ids = {idx for _, idx in dists[:k_remove]}

    removed = cde.remove_many(victim_ids)
    weights.clear()
    removed.sort(key=lambda r: templates[r[1].piece_id].area, reverse=True)
    pockets = _collect_pockets(cde)
    for set_id, old_shape, old_tx, old_ty in removed:
        tpl = templates[old_shape.piece_id]
        if monotonic() >= deadline:
            cde.add(set_id, old_shape, old_tx, old_ty)
            continue
        found = _try_pocket_and_raster_pose(cde, tpl, tpl.valid_angles[:4], pockets, deadline)
        if found is not None:
            shape, tx, ty = found
        else:
            shape, tx, ty = _sample_search_pose(cde, tpl, None, None, None, -1, None, rng, pockets)
            shape, tx, ty, _, _ = _coordinate_descent(cde, tpl, shape, tx, ty, -1, None, deadline)
        cde.add(set_id, shape, tx, ty)


def _gls_try_separate(
    templates: dict[str, PieceTemplate],
    cde: LayoutCDE,
    target: int,
    rng: random.Random,
    deadline: float,
    on_layout=None,
) -> bool:
    # Buffered shapes guide the search. They can still touch when the real
    # pieces already have the required 1 mm gap, so check each completed sweep.
    def complete() -> bool:
        return cde.verify_exact(cde.instance) == (True, target)

    if complete():
        return True
    weights: dict[tuple[int, int], float] = {}
    pair_ov, item_ov, total_ov = _compute_all_overlaps(cde)

    best_total = total_ov
    no_improve = 0
    strikes = 0
    pockets = _collect_pockets(cde)

    for _sweep in range(36):
        if monotonic() >= deadline:
            return False
        active = [i for i, ov in enumerate(item_ov) if ov > 0.0]
        if not active:
            return False
        rng.shuffle(active)
        active.sort(key=lambda i: item_ov[i] * rng.uniform(0.5, 1.5), reverse=True)

        for idx in active:
            if monotonic() >= deadline:
                return complete()
            if item_ov[idx] <= 0.0:
                continue
            it = cde.items[idx]
            tpl = templates[it.shape.piece_id]
            cur_w, cur_u = cde.exact_overlap_for_pose(it.shape, it.tx, it.ty, idx, weights)
            if cur_u == 0.0:
                continue

            cand_shape, cand_tx, cand_ty = _sample_search_pose(
                cde, tpl, it.shape, it.tx, it.ty, idx, weights, rng, pockets
            )
            cand_shape, cand_tx, cand_ty, new_w, new_u = _coordinate_descent(
                cde, tpl, cand_shape, cand_tx, cand_ty, idx, weights, deadline
            )
            if (new_w, new_u) < (cur_w, cur_u):
                cde.update(idx, cand_shape, cand_tx, cand_ty)
                total_ov = _update_item_overlaps(cde, idx, pair_ov, item_ov, total_ov)
                if not pair_ov:
                    break

        if on_layout and _sweep < 4:
            on_layout("gls", target, cde.to_poses())
        if complete():
            return True
        if total_ov < best_total - 1e-3:
            best_total = total_ov
            no_improve = 0
        else:
            no_improve += 1

        if no_improve >= 4:
            strikes += 1
            if strikes >= 3:
                return False
            worst_idx = max(range(len(item_ov)), key=lambda i: item_ov[i])
            _ruin_and_recreate(
                cde, templates, weights, rng, deadline, worst_idx, strip_mode=(strikes % 2 == 0)
            )
            if complete():
                return True
            pair_ov, item_ov, total_ov = _compute_all_overlaps(cde)
            best_total = min(best_total, total_ov)
            no_improve = 0
            continue

        if pair_ov:
            scale = max(1.0, max(pair_ov.values()))
            for key, ov in pair_ov.items():
                weights[key] = min(40.0, weights.get(key, 1.0) + 1.0 + ov / scale)
            for key in list(weights):
                if key not in pair_ov:
                    nw = 1.0 + 0.85 * (weights[key] - 1.0)
                    if nw <= 1.02:
                        del weights[key]
                    else:
                        weights[key] = nw
    return False


def _try_expand_and_separate(
    instance: Instance,
    templates: dict[str, PieceTemplate],
    base_poses: list[Pose],
    n_try: int,
    rng: random.Random,
    deadline: float,
    on_layout=None,
) -> list[Pose] | None:
    type_list = sorted(templates.values(), key=lambda t: t.area, reverse=True)

    # Attempt 0: Fast compression + pocket/raster insert + GLS
    if monotonic() < deadline:
        cde = LayoutCDE(instance)
        for p in base_poses:
            cde.add(p.set_id, templates[p.piece_id].orient(p.angle), p.x, p.y)
        if on_layout:
            on_layout("warm", n_try, base_poses)
        if base_poses and len(cde.items) <= 450:
            _compress_cde(cde, min(deadline, monotonic() + 0.5))
        pockets = _collect_pockets(cde)
        for tpl in type_list:
            for _ in range(tpl.quantity):
                if monotonic() >= deadline:
                    return None
                found = _try_pocket_and_raster_pose(
                    cde, tpl, tpl.valid_angles[:4], pockets, deadline
                )
                if found is not None:
                    shape, tx, ty = found
                else:
                    shape, tx, ty = _sample_search_pose(
                        cde, tpl, None, None, None, -1, None, rng, pockets
                    )
                    shape, tx, ty, _, _ = _coordinate_descent(
                        cde, tpl, shape, tx, ty, -1, None, deadline
                    )
                cde.add(n_try, shape, tx, ty)
        if on_layout:
            on_layout("inserted", n_try, cde.to_poses())
        if _gls_try_separate(templates, cde, n_try, rng, deadline, on_layout):
            return cde.to_poses()

    # Attempt 1: Randomized fresh raster BLF + GLS
    if sum(t.quantity for t in type_list) * n_try <= 500 and monotonic() < deadline:
        cde = LayoutCDE(instance)
        order = list(type_list)
        rng.shuffle(order)
        if on_layout:
            on_layout("restart", n_try, [])
        pockets = []
        for tpl in order:
            for kit in range(1, n_try + 1):
                for _ in range(tpl.quantity):
                    if monotonic() >= deadline:
                        return None
                    found = _find_raster_blf_pose(cde, tpl, tpl.valid_angles[:4], deadline)
                    if found is not None:
                        shape, tx, ty = found
                    else:
                        shape, tx, ty = _sample_search_pose(
                            cde, tpl, None, None, None, -1, None, rng, pockets
                        )
                    cde.add(kit, shape, tx, ty)
        if on_layout:
            on_layout("rebuilt", n_try, cde.to_poses())
        if _gls_try_separate(templates, cde, n_try, rng, deadline, on_layout):
            return cde.to_poses()
    return None


def stage_one(instance, *, angles, deadline, started, progress=None, on_layout=None, steps=None):
    """Build a checked lower bound shared by V2 and native Sparrow hybrid."""
    now = started
    budget = max(0.05, deadline - now)
    hard_stop = deadline - min(1.5, max(0.25, 0.08 * budget))

    def new_step(name):
        if steps is not None:
            steps.append(dict(stage=name, checker_calls=0, checker_seconds=0.0, improvements=[]))
            return steps[-1]

    first = new_step("1A")
    upper = instance.upper_bound
    templates = _build_templates(instance, angles) if upper > 0 else {}
    if not templates or any(not t.valid_angles for t in templates.values()):
        if first is not None:
            first.update(n=0, seconds=monotonic() - now)
        return 0, [], {}, hard_stop

    # Stage 1A: Dual-axis exact interlocking strip packer with orientation hill-climbing
    p1a_deadline = min(hard_stop, now + min(1.5, max(0.25, budget * 0.12)))
    if progress:
        progress.update("v2: trying rows and columns")
    best_n, best_poses, best_axis, best_chosen = _run_stage_1a(
        instance, templates, p1a_deadline, on_layout, stats=first, started=now
    )
    after_a = monotonic()
    if first is not None:
        first.update(n=best_n, seconds=after_a - now)

    # Stage 1B: Rigid strip compaction + exact pocket-first hybrid fill
    p1b_deadline = min(hard_stop, now + min(3.5, max(0.5, budget * 0.25)))
    if best_n < upper and best_chosen and after_a < p1b_deadline:
        second = new_step("1B")
        if progress:
            progress.update("v2: compacting strips and filling pockets", best_n)
        best_n, best_poses = _run_stage_1b(
            instance, templates, best_n, best_poses, best_axis, best_chosen, p1b_deadline, on_layout,
            stats=second, started=now
        )
        if second is not None:
            second.update(n=best_n, seconds=monotonic() - after_a)
    return best_n, best_poses, templates, hard_stop


def solve(instance: Instance, *, seed: int, deadline: float, angles: dict[str, float],
          progress=None, on_layout=None) -> list[Pose]:
    """Pack as many complete sets as possible using dual-axis interlocking + compaction + Sparrow GLS."""
    rng = random.Random(seed)
    best_n, best_poses, templates, hard_stop = stage_one(
        instance, angles=angles, deadline=deadline, started=monotonic(), progress=progress, on_layout=on_layout
    )
    if not templates:
        return []
    upper = instance.upper_bound

    # Stage 2: Sparrow Exploration & Compression GLS (~75-85% of budget)
    failures = 0
    while best_n < upper and monotonic() < hard_stop:
        rem = hard_stop - monotonic()
        if rem < 0.35:
            break
        step_budget = min(rem, max(2.5, rem * 0.7))
        if progress:
            progress.update(f"v2: insert and separate target={best_n + 1}", best_n)
        improved = _try_expand_and_separate(
            instance,
            templates,
            best_poses,
            best_n + 1,
            rng,
            monotonic() + step_budget,
            on_layout,
        )
        if improved is not None:
            best_n += 1
            best_poses = improved
            if on_layout:
                on_layout("accepted", best_n, best_poses)
            failures = 0
        else:
            failures += 1
            if failures >= 2:
                break

    if best_poses:
        report = validate(instance, export(instance, best_poses))
        if not report["valid"]:
            return []
    return best_poses
