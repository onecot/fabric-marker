"""Pure-Python Sparrow-v3 solver: multi-blueprint dual-axis strips + multi-round compaction + fast sized-pocket/raster BLF."""

from __future__ import annotations

import math
import random
from collections import Counter
from time import monotonic

import numpy as np
from shapely import box

from nesting.model import Instance, Pose

from ._cde import LayoutCDE, OrientedShape, PieceTemplate
from ._strip_config import (
    SAFE_GAP,
    V3_EDGE_EPS,
    V3_GRACE_FRAC,
    V3_STAGE_1A_SECONDS,
    V3_STAGE_1AB_SECONDS,
)
from .sparrow_v2 import (
    _StripPattern,
    _build_strip_patterns,
    _build_templates,
    _check_stage_layout,
    _compact_strips_rigid,
    _compress_cde,
    _eval_strip_score,
    _pack_strips,
    _slide_down_and_left,
    _strip_limits,
)

_SizedPocket = tuple[float, float, float, float]  # (px, py, area, radius)


def _collect_stage1a_blueprints(
    instance: Instance,
    templates: dict[str, PieceTemplate],
    deadline: float,
    *, stats, started,
) -> tuple[int, list[Pose], list[tuple[int, float, str, list[_StripPattern]]]]:
    """Run dual-axis orientation hill-climbing and return (best_n, best_poses, ranked_blueprints)."""
    upper = instance.upper_bound
    best_n = 0
    best_poses: list[Pose] = []
    by_axis: dict[str, list[tuple[int, float, str, list[_StripPattern]]]] = {"row": [], "col": []}
    seen: set[tuple[str, tuple[tuple[str, float], ...]]] = set()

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
            # High-area pieces prefer compact cross thickness while keeping tight pitch
            lambda ps: min(ps, key=lambda p: (p.thick, p.tpl.area * p.tpl.quantity * -1.0, p.avg_pitch)),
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

            sig = (axis, tuple((p.tpl.id, round(p.s0.angle, 2)) for p in best_cur))
            if sig not in seen:
                seen.add(sig)
                _, smooth_next = _eval_strip_score(instance, best_cur, min(upper, lo + 1), axis)
                by_axis[axis].append((lo, -smooth_next, axis, list(best_cur)))

            if lo > best_n or not best_poses:
                placed, overflow, _ = _pack_strips(instance, best_cur, lo, axis, allow_overflow=False)
                if not overflow and lo > 0:
                    cand_poses = [Pose(k, sh.piece_id, tx, ty, sh.angle) for k, sh, tx, ty, _ in placed]
                    if lo > best_n and _check_stage_layout(instance, cand_poses, lo, stats, started):
                        best_n = lo
                        best_poses = cand_poses

    for ax in ("row", "col"):
        by_axis[ax].sort(key=lambda x: (x[0], x[1]), reverse=True)

    # Interleave top 3 blueprints from each axis by rank then quality score
    interleaved: list[tuple[int, float, str, list[_StripPattern]]] = []
    for idx in range(3):
        tier = []
        if idx < len(by_axis["row"]):
            tier.append(by_axis["row"][idx])
        if idx < len(by_axis["col"]):
            tier.append(by_axis["col"][idx])
        tier.sort(key=lambda x: (x[0], x[1]), reverse=True)
        interleaved.extend(tier)
    return best_n, best_poses, interleaved


def _sized_pockets_for_shape(
    shape: OrientedShape,
    cache: dict[tuple[str, float], tuple[_SizedPocket, ...]],
) -> tuple[_SizedPocket, ...]:
    """Return local-coordinate (px, py, area, radius) for interior pockets of an OrientedShape."""
    key = (shape.piece_id, shape.angle)
    cached = cache.get(key)
    if cached is not None:
        return cached
    if shape.is_circle or shape.buf_poly is None or not shape.pocket_anchors:
        cache[key] = ()
        return ()

    diff = box(shape.minx, shape.miny, shape.maxx, shape.maxy).difference(shape.buf_poly)
    if diff.is_empty:
        cache[key] = ()
        return ()
    geoms = list(diff.geoms) if hasattr(diff, "geoms") else [diff]
    geoms = [g for g in geoms if g.area >= 100.0]
    geoms.sort(key=lambda g: g.area, reverse=True)
    res: list[_SizedPocket] = []
    for g in geoms[:4]:
        pt = g.representative_point()
        gx0, gy0, gx1, gy1 = g.bounds
        rad = min(math.sqrt(g.area / math.pi), 0.5 * min(gx1 - gx0, gy1 - gy0))
        res.append((pt.x, pt.y, float(g.area), float(rad)))
    out = tuple(res)
    cache[key] = out
    return out


def _collect_sized_pockets(
    cde: LayoutCDE,
    cache: dict[tuple[str, float], tuple[_SizedPocket, ...]],
) -> list[_SizedPocket]:
    """Collect world-space sized concave pockets across all placed items."""
    pts: list[_SizedPocket] = []
    for it in cde.items:
        if not it.shape.pocket_anchors:
            continue
        for px, py, area, rad in _sized_pockets_for_shape(it.shape, cache):
            pts.append((it.tx + px, it.ty + py, area, rad))
    return pts


def _pack_multi_round_strips(
    instance: Instance,
    head_pats: list[_StripPattern],
    n_try: int,
    axis: str,
    deadline: float,
) -> tuple[LayoutCDE, list[tuple[int, PieceTemplate]]]:
    """Pack head patterns in interlocked strips, compact rigidly, and pack overflow into freed cross space."""
    along_lim, cross_lim, margin = _strip_limits(instance, head_pats, axis)
    ordered = sorted(head_pats, key=lambda p: (p.thick, p.avg_pitch), reverse=True)

    cde = LayoutCDE(instance)
    if not ordered:
        return cde, []

    placed, overflow, _ = _pack_strips(instance, ordered, n_try, axis, allow_overflow=True)
    gmap: dict[int, list[int]] = {}
    for k, sh, tx, ty, s_idx in placed:
        gmap.setdefault(s_idx, []).append(cde.add(k, sh, tx, ty))
    groups = [gmap[k] for k in sorted(gmap)]
    _compact_strips_rigid(cde, groups, axis, deadline)

    pat_by_id = {p.tpl.id: p for p in ordered}
    for _round in range(3):
        if not overflow or monotonic() >= deadline or not cde.items:
            break
        max_cross = max((it.by1 if axis == "row" else it.bx1) for it in cde.items)
        next_cross = max_cross + SAFE_GAP
        if next_cross >= cross_lim:
            break

        by_pid: dict[str, list[int]] = {}
        for k, tpl in overflow:
            by_pid.setdefault(tpl.id, []).append(k)
        ovf_pids = sorted(
            by_pid.keys(),
            key=lambda pid: (pat_by_id[pid].thick, pat_by_id[pid].avg_pitch),
            reverse=True,
        )

        new_strips: list[list[float]] = []
        new_groups: list[list[int]] = []
        rem_ovf: list[tuple[int, PieceTemplate]] = []

        for pid in ovf_pids:
            pat = pat_by_id[pid]
            s0 = pat.s0
            kids = by_pid[pid]
            pos = 0
            tot = len(kids)
            while pos < tot:
                placed_s = False
                for s_i, st in enumerate(new_strips):
                    cb, _, ca = st
                    need = pat.pair_span if (pat.use_interlock and tot - pos >= 2) else pat.span
                    if ca + need <= along_lim:
                        rm = ca
                        if pat.use_interlock and pat.s1 is not None:
                            s1 = pat.s1
                            while tot - pos >= 2 and ca + pat.pair_span <= along_lim:
                                tx0, ty0 = (
                                    (ca - s0.minx, cb - s0.miny)
                                    if axis == "row"
                                    else (cb - s0.minx, ca - s0.miny)
                                )
                                tx1, ty1 = (
                                    (ca + pat.d1 - s1.minx, cb - s1.miny)
                                    if axis == "row"
                                    else (cb - s1.minx, ca + pat.d1 - s1.miny)
                                )
                                new_groups[s_i].append(cde.add(kids[pos], s0, tx0, ty0))
                                new_groups[s_i].append(cde.add(kids[pos + 1], s1, tx1, ty1))
                                rm = max(rm, ca + pat.pair_span)
                                ca += pat.d2
                                pos += 2
                            if tot - pos == 1 and ca + pat.span <= along_lim:
                                tx0, ty0 = (
                                    (ca - s0.minx, cb - s0.miny)
                                    if axis == "row"
                                    else (cb - s0.minx, ca - s0.miny)
                                )
                                new_groups[s_i].append(cde.add(kids[pos], s0, tx0, ty0))
                                rm = max(rm, ca + pat.span)
                                pos += 1
                        else:
                            while pos < tot and ca + pat.span <= along_lim:
                                tx0, ty0 = (
                                    (ca - s0.minx, cb - s0.miny)
                                    if axis == "row"
                                    else (cb - s0.minx, ca - s0.miny)
                                )
                                new_groups[s_i].append(cde.add(kids[pos], s0, tx0, ty0))
                                rm = ca + pat.span
                                ca += pat.pitch_same
                                pos += 1
                        st[2] = rm + SAFE_GAP
                        placed_s = True
                        break
                if not placed_s:
                    if next_cross + pat.thick > cross_lim:
                        rem_ovf.extend((k, pat.tpl) for k in kids[pos:])
                        break
                    new_strips.append([next_cross, pat.thick, margin])
                    new_groups.append([])
                    next_cross += pat.thick + SAFE_GAP

        if not new_groups:
            break
        old_all = [i for g in groups for i in g]
        _compact_strips_rigid(cde, [old_all] + new_groups, axis, deadline)
        groups.extend(new_groups)
        overflow = rem_ovf
    return cde, overflow


def _rescue_find_blf(
    cde: LayoutCDE,
    tpl: PieceTemplate,
    ordered_angles: list[float],
    deadline: float,
    cursor_map: dict[tuple, float | int],
    scan_axis: str,
) -> tuple[OrientedShape, float, float] | None:
    """Deterministic full-grid two-pass rescue scan when fast cursor/chunked BLF misses a spot."""
    occ_free = cde.occ == 0
    res = cde.res
    gw_tot = cde.grid_w
    gh_tot = cde.grid_h

    for ang in ordered_angles:
        if monotonic() >= deadline:
            return None
        shape = tpl.orient(ang)
        if shape.tx_min > shape.tx_max or shape.ty_min > shape.ty_max:
            continue
        if cursor_map.get(("rescue_dead", tpl.id, shape.angle)):
            continue
        pdy = shape.probe_dy
        pdx = shape.probe_dx
        h = gh_tot - shape.gh + 1
        w = gw_tot - shape.gw + 1
        if h <= 0 or w <= 0:
            continue

        free = occ_free[pdy[0] : pdy[0] + h, pdx[0] : pdx[0] + w].copy()
        for k in range(1, len(pdy)):
            free &= occ_free[pdy[k] : pdy[k] + h, pdx[k] : pdx[k] + w]
            if not free.any():
                break
        if not free.any():
            cursor_map[(tpl.id, shape.angle)] = gw_tot if scan_axis == "left" else gh_tot
            cursor_map[("rescue_dead", tpl.id, shape.angle)] = 1
            continue

        if scan_axis == "left":
            cols, rows = np.nonzero(free.T)
        else:
            rows, cols = np.nonzero(free)

        # Pass R1: Wide 2D spatial tile sweep (1 cell per 4x4 grid tile)
        seen_tiles: set[tuple[int, int]] = set()
        tested_idx: set[int] = set()
        checks = 0
        exhausted = True
        for cell_i, (c, r) in enumerate(zip(cols, rows)):
            tile = (int(c) >> 2, int(r) >> 2)
            if tile in seen_tiles:
                continue
            seen_tiles.add(tile)
            tested_idx.add(cell_i)
            if (checks & 31) == 0 and monotonic() >= deadline:
                return None
            tx = min(shape.tx_max, max(shape.tx_min, float(int(c)) * res - shape.minx))
            ty = min(shape.ty_max, max(shape.ty_min, float(int(r)) * res - shape.miny))
            checks += 1
            if not cde.collides_any(shape, tx, ty):
                tx_s, ty_s = _slide_down_and_left(cde, shape, tx, ty, steps=4)
                cursor_map[("last_a", tpl.id)] = shape.angle
                return shape, tx_s, ty_s
            if checks >= 1200:
                exhausted = False
                break

        # Pass R2: Fine sweep of remaining cells
        use_nudges = len(cols) <= 600
        rescue_nudges = (
            ((0.0, 0.0), (-res * 0.45, 0.0), (0.0, -res * 0.45)) if use_nudges else ((0.0, 0.0),)
        )
        r2_checks = 0
        for cell_i, (c, r) in enumerate(zip(cols, rows)):
            if cell_i in tested_idx:
                continue
            if (r2_checks & 31) == 0 and monotonic() >= deadline:
                return None
            btx = min(shape.tx_max, max(shape.tx_min, float(int(c)) * res - shape.minx))
            bty = min(shape.ty_max, max(shape.ty_min, float(int(r)) * res - shape.miny))
            for dx, dy in rescue_nudges:
                tx = min(shape.tx_max, max(shape.tx_min, btx + dx))
                ty = min(shape.ty_max, max(shape.ty_min, bty + dy))
                r2_checks += 1
                if not cde.collides_any(shape, tx, ty):
                    tx_s, ty_s = _slide_down_and_left(cde, shape, tx, ty, steps=4)
                    cursor_map[("last_a", tpl.id)] = shape.angle
                    return shape, tx_s, ty_s
            if r2_checks >= 1200:
                exhausted = False
                break

        if exhausted and monotonic() < deadline:
            cursor_map[(tpl.id, shape.angle)] = gw_tot if scan_axis == "left" else gh_tot
            cursor_map[("rescue_dead", tpl.id, shape.angle)] = 1
    return None


def _fast_find_blf(
    cde: LayoutCDE,
    tpl: PieceTemplate,
    angles: tuple[float, ...],
    deadline: float,
    cursor_map: dict[tuple, float | int],
    scan_axis: str,
    is_big: bool,
    sized_pockets: list[_SizedPocket],
    max_pocket_area: float,
) -> tuple[OrientedShape, float, float] | None:
    """Fast size-filtered best-fit pocket fill followed by iterative boolean raster BLF with cursor reuse."""
    # Step D1: Size-filtered best-fit concave pockets
    if sized_pockets and (not is_big or tpl.area <= max_pocket_area * 1.18):
        ref_shape = tpl.orient(angles[0])
        min_dim = min(ref_shape.width, ref_shape.height)
        min_area = tpl.area * 0.85
        min_rad = min_dim * 0.35
        matching = [p for p in sized_pockets if p[2] >= min_area and p[3] >= min_rad]
        if matching:
            matching.sort(key=lambda p: p[2])  # smallest fitting pocket first (best-fit)
            for px, py, _, _ in matching[:12]:
                if monotonic() >= deadline:
                    return None
                for ang in angles[:4]:
                    shape = tpl.orient(ang)
                    if shape.tx_min > shape.tx_max or shape.ty_min > shape.ty_max:
                        continue
                    bx = px - 0.5 * (shape.minx + shape.maxx)
                    by = py - 0.5 * (shape.miny + shape.maxy)
                    for dx, dy in ((0.0, 0.0), (-1.5, 0.0), (0.0, -1.5)):
                        tx = bx + dx
                        ty = by + dy
                        if shape.tx_min <= tx <= shape.tx_max and shape.ty_min <= ty <= shape.ty_max:
                            if not cde.collides_any(shape, tx, ty):
                                tx_s, ty_s = _slide_down_and_left(cde, shape, tx, ty, steps=4)
                                return shape, tx_s, ty_s

    # Step D2: Iterative boolean raster scan
    occ_free = cde.occ == 0
    res = cde.res
    gw_tot = cde.grid_w
    gh_tot = cde.grid_h
    best_score = float("inf")
    best_limit = float("inf")
    best_pose: tuple[OrientedShape, float, float] | None = None
    best_ang_used = 0.0
    best_cursor_used = 0
    nudges = (
        (0.0, 0.0),
        (-res * 0.45, 0.0),
        (0.0, -res * 0.45),
        (res * 0.45, 0.0),
        (0.0, res * 0.45),
    )

    ordered_angles = list(angles[:4])
    if not is_big:
        last_a = cursor_map.get(("last_a", tpl.id))
        if last_a in ordered_angles:
            ordered_angles.remove(last_a)
            ordered_angles.insert(0, last_a)

    for ang in ordered_angles:
        if monotonic() >= deadline:
            break
        shape = tpl.orient(ang)
        if shape.tx_min > shape.tx_max or shape.ty_min > shape.ty_max:
            continue
        pdy = shape.probe_dy
        pdx = shape.probe_dx
        n_probes = len(pdy)
        found_ang = False

        if scan_axis == "left":
            x_limit = min(shape.tx_max, best_limit - shape.maxx)
            if x_limit < shape.tx_min:
                continue
            gx_min = int(cursor_map.get((tpl.id, shape.angle), 0))
            gx_max = min(gw_tot - shape.gw, int((x_limit + shape.minx) // res))
            gy_max = gh_tot - shape.gh
            if gx_min > gx_max or gy_max < 0:
                continue
            for gx0 in range(gx_min, gx_max + 1, 128):
                if monotonic() >= deadline:
                    break
                gx1 = min(gx_max + 1, gx0 + 128)
                w, h = gx1 - gx0, gy_max + 1
                free = occ_free[pdy[0] : pdy[0] + h, gx0 + pdx[0] : gx0 + pdx[0] + w].copy()
                if not free.any():
                    continue
                for k in range(1, n_probes):
                    free &= occ_free[pdy[k] : pdy[k] + h, gx0 + pdx[k] : gx0 + pdx[k] + w]
                    if not free.any():
                        break
                if not free.any():
                    continue
                cols, rows = np.nonzero(free.T)
                seen_y: dict[int, int] = {}
                checks = 0
                for c, r in zip(cols, rows):
                    rb = int(r) >> 1
                    if seen_y.get(rb, 0) >= 2:
                        continue
                    seen_y[rb] = seen_y.get(rb, 0) + 1
                    btx = min(shape.tx_max, max(shape.tx_min, float(gx0 + int(c)) * res - shape.minx))
                    bty = min(shape.ty_max, max(shape.ty_min, float(int(r)) * res - shape.miny))
                    if btx > x_limit:
                        break
                    for dx, dy in nudges:
                        tx = min(shape.tx_max, max(shape.tx_min, btx + dx))
                        ty = min(shape.ty_max, max(shape.ty_min, bty + dy))
                        if tx > x_limit:
                            continue
                        checks += 1
                        if not cde.collides_any(shape, tx, ty):
                            tx_s, ty_s = _slide_down_and_left(cde, shape, tx, ty, steps=4)
                            right_edge = tx_s + shape.maxx
                            score = right_edge + 0.02 * (ty_s + shape.miny)
                            if score < best_score:
                                best_score = score
                                best_limit = min(best_limit, right_edge)
                                best_pose = (shape, tx_s, ty_s)
                                best_ang_used = shape.angle
                                best_cursor_used = max(0, int((tx_s + shape.minx) // res) - 1)
                            found_ang = True
                            break
                    if found_ang or checks >= 32:
                        break
                if found_ang:
                    break
            if not found_ang:
                cursor_map[(tpl.id, shape.angle)] = gx_max + 1
            elif not is_big and best_pose is not None and best_limit < 0.88 * cde.length:
                break
        else:
            y_limit = min(shape.ty_max, best_limit - shape.maxy)
            if y_limit < shape.ty_min:
                continue
            gy_min = int(cursor_map.get((tpl.id, shape.angle), 0))
            gy_max = min(gh_tot - shape.gh, int((y_limit + shape.miny) // res))
            gx_max = gw_tot - shape.gw
            if gy_min > gy_max or gx_max < 0:
                continue
            for gy0 in range(gy_min, gy_max + 1, 64):
                if monotonic() >= deadline:
                    break
                gy1 = min(gy_max + 1, gy0 + 64)
                h, w = gy1 - gy0, gx_max + 1
                free = occ_free[gy0 + pdy[0] : gy0 + pdy[0] + h, pdx[0] : pdx[0] + w].copy()
                if not free.any():
                    continue
                for k in range(1, n_probes):
                    free &= occ_free[gy0 + pdy[k] : gy0 + pdy[k] + h, pdx[k] : pdx[k] + w]
                    if not free.any():
                        break
                if not free.any():
                    continue
                rows, cols = np.nonzero(free)
                seen_x: dict[int, int] = {}
                checks = 0
                for r, c in zip(rows, cols):
                    cb = int(c) >> 2
                    if seen_x.get(cb, 0) >= 2:
                        continue
                    seen_x[cb] = seen_x.get(cb, 0) + 1
                    btx = min(shape.tx_max, max(shape.tx_min, float(int(c)) * res - shape.minx))
                    bty = min(shape.ty_max, max(shape.ty_min, float(gy0 + int(r)) * res - shape.miny))
                    if bty > y_limit:
                        break
                    for dx, dy in nudges:
                        tx = min(shape.tx_max, max(shape.tx_min, btx + dx))
                        ty = min(shape.ty_max, max(shape.ty_min, bty + dy))
                        if ty > y_limit:
                            continue
                        checks += 1
                        if not cde.collides_any(shape, tx, ty):
                            tx_s, ty_s = _slide_down_and_left(cde, shape, tx, ty, steps=4)
                            top_edge = ty_s + shape.maxy
                            score = top_edge + 0.02 * (tx_s + shape.minx)
                            if score < best_score:
                                best_score = score
                                best_limit = min(best_limit, top_edge)
                                best_pose = (shape, tx_s, ty_s)
                                best_ang_used = shape.angle
                                best_cursor_used = max(0, int((ty_s + shape.miny) // res) - 1)
                            found_ang = True
                            break
                    if found_ang or checks >= 32:
                        break
                if found_ang:
                    break
            if not found_ang:
                cursor_map[(tpl.id, shape.angle)] = gy_max + 1
            elif not is_big and best_pose is not None and best_limit < 0.88 * cde.width:
                break

    if best_pose is not None:
        if not is_big:
            cursor_map[("last_a", tpl.id)] = best_ang_used
        prev = int(cursor_map.get((tpl.id, best_ang_used), 0))
        if best_cursor_used > prev:
            cursor_map[(tpl.id, best_ang_used)] = best_cursor_used
        return best_pose
    if monotonic() < deadline:
        return _rescue_find_blf(cde, tpl, ordered_angles, deadline, cursor_map, scan_axis)
    return None


def _head_ids_for_pct(by_area: list[_StripPattern], kit_area: float, pct: float) -> frozenset[str]:
    if pct <= 0.0:
        return frozenset()
    chosen: set[str] = set()
    cum = 0.0
    for pat in by_area:
        if cum < pct * kit_area or not chosen:
            chosen.add(pat.tpl.id)
            cum += pat.tpl.area * pat.tpl.quantity
    return frozenset(chosen)


def _interleave_copies(remaining, factor):
    """Gradually lower the priority of later copies of a type, preserving tie order."""
    counts = Counter(tpl.id for _, tpl in remaining)
    seen = Counter()
    ranked = []
    for k, tpl in remaining:
        rank = (seen[tpl.id] + 0.5) / counts[tpl.id]
        seen[tpl.id] += 1
        weight = tpl.area * (1 + factor * (1 - 2 * rank))
        ranked.append((-weight, tpl.id, k, tpl))
    ranked.sort(key=lambda p: p[:3])
    return [(k, tpl) for _, _, k, tpl in ranked]


def _run_attempt(
    instance: Instance,
    n_try: int,
    axis: str,
    chosen: list[_StripPattern],
    head_ids: frozenset[str],
    scan_axis: str,
    use_compress: bool,
    shuffle_tail: bool,
    rng: random.Random | None,
    pocket_cache: dict[tuple[str, float], tuple[_SizedPocket, ...]],
    deadline: float,
    grace_deadline: float | None = None,
    grace_frac: float = V3_GRACE_FRAC,
    *, stats, started, rank_weight=None, rescue=None, rate_margin=None,
) -> list[Pose] | None:
    trace = stats.get("trials") if stats is not None else None
    if trace is not None:
        trial = dict(target=n_try, axis=axis, scan=scan_axis, head=sorted(head_ids),
                     patterns=[(p.tpl.id, p.s0.angle) for p in chosen], compress=use_compress,
                     shuffle=shuffle_tail, result="deadline", examined=0)
        if rank_weight is not None:
            trial.update(shuffle=False, interleave=shuffle_tail)
        trace.append(trial)
    head_pats = [p for p in chosen if p.tpl.id in head_ids]
    tail_pats = [p for p in chosen if p.tpl.id not in head_ids]
    cde, overflow = _pack_multi_round_strips(instance, head_pats, n_try, axis, deadline)
    if monotonic() >= deadline:
        return None
    if use_compress and cde.items:
        _compress_cde(cde, deadline if rank_weight is not None else min(deadline, monotonic() + 0.35))

    sized_pockets = _collect_sized_pockets(cde, pocket_cache)
    max_pocket_area = max((p[2] for p in sized_pockets), default=0.0)

    rem: list[tuple[int, PieceTemplate]] = list(overflow)
    for pat in tail_pats:
        for k in range(1, n_try + 1):
            for _ in range(pat.tpl.quantity):
                rem.append((k, pat.tpl))
    rem.sort(key=lambda x: (-x[1].area, x[1].id, x[0]))
    if trace is not None and rank_weight is not None:
        trial["fill_count"] = len(rem)
    if rank_weight is not None and shuffle_tail:
        rem = _interleave_copies(rem, rank_weight)
    elif shuffle_tail and len(rem) > 2:
        # Jitter order slightly among comparable pieces while keeping larger ones broadly early
        scored = [(rng.uniform(0.65, 1.35) * tpl.area, tpl.id, k, tpl) for k, tpl in rem]
        scored.sort(key=lambda x: (-x[0], x[1], x[2]))
        rem = [(k, tpl) for _, _, k, tpl in scored]

    cursor_map: dict[tuple, float | int] = {}
    big_thresh = 0.04 * instance.kit_area
    eff_grace = deadline if grace_deadline is None else max(deadline, grace_deadline)
    grace_idx = int(grace_frac * len(rem))
    fill_start = monotonic()
    extended = False
    for idx_rem, (k, tpl) in enumerate(rem):
        if trace is not None:
            trial.update(piece=tpl.id, set_id=k, examined=idx_rem + 1)
        eligible = len(rem) >= 40 and idx_rem >= grace_idx
        if rate_margin and eligible and not extended:
            # Use observed throughput after strip construction, not time spent on 1A.
            now = monotonic()
            needed = (now - fill_start) * (len(rem) - idx_rem) / max(1, idx_rem)
            if now >= deadline - 0.5 and now + needed * rate_margin <= eff_grace:
                extended = True
                if trace is not None:
                    trial.update(extended_at=idx_rem, projected_remaining_s=needed)
        piece_dl = eff_grace if (extended if rate_margin else eligible) else deadline
        if monotonic() >= piece_dl:
            return None
        found = _fast_find_blf(
            cde,
            tpl,
            tpl.valid_angles[:4],
            piece_dl,
            cursor_map,
            scan_axis=scan_axis,
            is_big=(tpl.area >= big_thresh),
            sized_pockets=sized_pockets,
            max_pocket_area=max_pocket_area,
        )
        if (found is None and rescue is not None and monotonic() < piece_dl
                and rescue.eligible(idx_rem, len(rem))):
            found = rescue(cde, tpl, scan_axis, piece_dl, trial)
        if found is None:
            if trace is not None and monotonic() < piece_dl:
                trial["result"] = "no_position"
            return None
        cde.add(k, *found)

    poses = cde.to_poses()
    accepted = _check_stage_layout(instance, poses, n_try, stats, started)
    if trace is not None:
        trial.update(result="accepted" if accepted else "checker", piece=None, set_id=None)
    return poses if accepted else None


def _trial_specs(blueprints, kit_area, max_blueprints=None):
    """Ordered placements shared by the original and partitioned searches."""
    active_blueprints = blueprints[:max_blueprints] if max_blueprints is not None else blueprints
    specs: list[tuple[str, list[_StripPattern], frozenset[str], str, bool, bool]] = []
    seen_specs: set[tuple[str, tuple[tuple[str, float], ...], frozenset[str], str, bool, bool]] = set()

    def add_spec(ax, ch, hids, sc, comp, shuf):
        key = (ax, tuple((p.tpl.id, round(p.s0.angle, 2)) for p in ch), hids, sc, comp, shuf)
        if key not in seen_specs:
            seen_specs.add(key)
            specs.append((ax, ch, hids, sc, comp, shuf))

    bp_by_area = [(ax, ch, sorted(ch, key=lambda p: p.tpl.area, reverse=True)) for _, _, ax, ch in active_blueprints]

    # Priority pass: active blueprints x cumulative area cuts (1.0, 0.90, 0.80) + concave cut
    for ax, ch, by_area in bp_by_area:
        concave_ids = frozenset(p.tpl.id for p in by_area if p.tpl.base_pockets)
        for pct in (1.0, 0.90, 0.80):
            add_spec(ax, ch, _head_ids_for_pct(by_area, kit_area, pct), "left", True, False)
        if 0 < len(concave_ids) < len(by_area):
            add_spec(ax, ch, concave_ids, "left", True, False)
        if max_blueprints is not None:
            add_spec(ax, ch, _head_ids_for_pct(by_area, kit_area, 0.85), "bottom", True, False)

    if max_blueprints is None:
        # Secondary pass: top 2 blueprints with deeper cuts, bottom scan, and uncompressed strips
        for ax, ch, by_area in bp_by_area[:2]:
            for pct in (0.70, 0.60):
                add_spec(ax, ch, _head_ids_for_pct(by_area, kit_area, pct), "left", True, False)
            for pct in (1.0, 0.85):
                add_spec(ax, ch, _head_ids_for_pct(by_area, kit_area, pct), "bottom", True, False)
            add_spec(ax, ch, _head_ids_for_pct(by_area, kit_area, 1.0), "left", False, False)

        # Tertiary pass: seeded randomized tail shuffles on top blueprint
        if bp_by_area:
            ax0, ch0, by_area0 = bp_by_area[0]
            for pct in (0.85, 1.0):
                add_spec(ax0, ch0, _head_ids_for_pct(by_area0, kit_area, pct), "left", True, True)

    return specs


def _run_stage1b_v3(
    instance: Instance,
    best_n: int,
    best_poses: list[Pose],
    blueprints: list[tuple[int, float, str, list[_StripPattern]]],
    rng: random.Random,
    deadline: float,
    max_blueprints: int | None = None,
    generous_top_cap: bool = False,
    grace_frac: float = V3_GRACE_FRAC,
    *, stats, started, progress,
) -> tuple[int, list[Pose]]:
    """Multi-blueprint, multi-round compacted strip + fast sized-pocket/raster BLF expansion."""
    upper = instance.upper_bound
    if not blueprints or best_n >= upper or monotonic() >= deadline:
        return best_n, best_poses

    pocket_cache: dict[tuple[str, float], tuple[_SizedPocket, ...]] = {}
    kit_area = instance.kit_area
    kit_piece_count = sum(p.quantity for p in instance.pieces.values())
    specs = _trial_specs(blueprints, kit_area, max_blueprints)

    while best_n < upper and monotonic() < deadline:
        n_try = best_n + 1
        improved = False
        total_specs = len(specs)
        for idx, (ax, ch, hids, sc, comp, shuf) in enumerate(specs):
            now = monotonic()
            if now >= deadline:
                break
            rem_time = deadline - now
            left_cnt = max(1, total_specs - idx)
            n_pieces = n_try * kit_piece_count
            if generous_top_cap:
                cap = min(8.0, max(4.0, n_pieces / 90.0)) if idx < 8 else min(5.0, max(2.5, n_pieces / 140.0))
                attempt_dl = min(deadline, now + min(cap, max(0.35, rem_time)))
                grace_dl = min(deadline, attempt_dl + 2.5)
            else:
                base_cap = min(5.5, max(2.5, n_pieces / 160.0))
                cap = max(base_cap, 4.0) if (rem_time > 15.0 and left_cnt <= 4) else base_cap
                attempt_dl = min(deadline, now + min(cap, max(0.35, rem_time)))
                grace_dl = min(deadline, attempt_dl + 2.0)
            cand_poses = _run_attempt(
                instance,
                n_try,
                ax,
                ch,
                hids,
                sc,
                comp,
                shuf,
                rng,
                pocket_cache,
                attempt_dl,
                grace_deadline=grace_dl,
                grace_frac=grace_frac,
                stats=stats,
                started=started,
            )
            if stats is not None and "trials" in stats:
                stats["trials"][-1].update(seconds=monotonic() - now, budget_s=attempt_dl - now)
            if cand_poses is not None:
                best_n = n_try
                if progress:
                    progress.update("v3: filled pockets", best_n)
                best_poses = cand_poses
                improved = True
                break

        if not improved:
            break

    return best_n, best_poses


def initial_blueprints(instance, angles, now, budget, hard_stop, progress):
    """Collect one checked starting layout and the same ranked patterns for both V3 policies."""
    first = dict(stage="1A", checker_calls=0, checker_seconds=0.0, improvements=[])
    upper = instance.upper_bound
    if progress:
        progress.update("v3: trying row and column patterns")
    templates = _build_templates(instance, angles, edge_margin=V3_EDGE_EPS) if upper > 0 else {}
    best_n, best_poses, blueprints = 0, [], []
    if templates and all(t.valid_angles for t in templates.values()):
        p1a_deadline = min(hard_stop, now + min(V3_STAGE_1A_SECONDS, max(0.30, budget * 0.18)))
        best_n, best_poses, blueprints = _collect_stage1a_blueprints(
            instance, templates, p1a_deadline, stats=first, started=now
        )
    return best_n, best_poses, blueprints, first


def solve(
    instance: Instance,
    *,
    seed: int,
    deadline: float,
    angles: dict[str, float],
    p1b_cap_s: float = V3_STAGE_1AB_SECONDS,
    max_blueprints: int | None = None,
    generous_top_cap: bool = False,
    grace_frac: float = V3_GRACE_FRAC,
    diagnostic=None,
    progress=None,
    started=None,
) -> list[Pose]:
    """Pack complete sets using dual-axis multi-blueprint strips + compacted multi-round pocket/raster BLF."""
    rng = random.Random(seed)
    now = monotonic() if started is None else started
    budget = max(0.05, deadline - now)
    hard_stop = deadline - min(1.5, max(0.25, 0.08 * budget))

    best_n, best_poses, blueprints, first = initial_blueprints(instance, angles, now, budget, hard_stop, progress)
    steps = [first]
    upper = instance.upper_bound
    after_a = monotonic()
    first.update(n=best_n, seconds=after_a - now)

    p1b_deadline = min(hard_stop, now + min(p1b_cap_s, max(0.60, budget * 0.85)))
    if blueprints and best_n < upper and after_a < p1b_deadline:
        second = dict(stage="1B", checker_calls=0, checker_seconds=0.0, improvements=[])
        steps.append(second)
        if progress:
            progress.update("v3: compacting strips and filling pockets", best_n)
        best_n, best_poses = _run_stage1b_v3(
            instance,
            best_n,
            best_poses,
            blueprints,
            rng,
            p1b_deadline,
            max_blueprints=max_blueprints,
            generous_top_cap=generous_top_cap,
            grace_frac=grace_frac,
            stats=second,
            started=now,
            progress=progress,
        )
        second.update(n=best_n, seconds=monotonic() - after_a)

    # Every incumbent has already passed the checker on its exported coordinates.
    if diagnostic is not None:
        elapsed = monotonic() - now
        best_time = max((a["accepted_elapsed_s"] for s in steps for a in s["improvements"]), default=elapsed)
        diagnostic.update(initial_steps=steps, initial_n=best_n, initial_seconds=elapsed,
                          best_n=best_n, best_elapsed_s=best_time, attempts=[],
                          outcome="area_bound" if best_n >= upper else "finished")
    return best_poses
