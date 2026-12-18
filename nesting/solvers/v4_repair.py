"""Repair complete near-miss native strips without discarding any pieces."""

from dataclasses import replace
from time import monotonic

from nesting.model import export, rotate

from .sparrow import solution_poses


def _polygon(instance, pose):
    from shapely import Polygon

    return Polygon([(x + pose.x, y + pose.y)
                    for x, y in rotate(instance.pieces[pose.piece_id].vertices, pose.angle)])


def _moves(instance, pose, shape, direction, excess, fixed, deadline):
    """Try the smallest inward shifts first, then pivot about the bounding box centre."""
    x0, y0, x1, y1 = shape.bounds
    deltas = (0,) if fixed else (0, 1, -1, 3, -3, 8, -8, 15, -15, 90, -90)
    for delta in deltas:
        if monotonic() >= deadline:
            return
        turned = replace(pose, angle=pose.angle + delta)
        a, b, c, d = _polygon(instance, turned).bounds if delta else (x0, y0, x1, y1)
        if c - a > instance.length or d - b > instance.width:
            continue
        centre_x, centre_y = (x0 + x1 - a - c) / 2, (y0 + y1 - b - d) / 2
        seen = set()
        for step in (0, excess, 1, 4, 12, 25, 50):
            for dx, dy in ((step, 0), (0, step), (0, -step), (step, step), (step, -step)):
                tx = max(-a, min(instance.length - c, centre_x + direction * dx))
                ty = max(-b, min(instance.width - d, centre_y + dy))
                if (tx, ty) in seen:
                    continue
                if monotonic() >= deadline:
                    return
                seen.add((tx, ty))
                candidate = replace(turned, x=pose.x + tx, y=pose.y + ty)
                yield candidate, _polygon(instance, candidate)


def _push(instance, poses, angles, direction, excess, limit, deadline, stats):
    """Lock each relocated piece. Only displace neighbours in the new conflict set."""
    from shapely import STRtree

    shapes = [_polygon(instance, p) for p in poses]
    tree = STRtree(shapes)
    pending = {i for i, s in enumerate(shapes)
               if s.bounds[0] < 0 or s.bounds[1] < 0 or s.bounds[2] > instance.length or s.bounds[3] > instance.width}
    moved = {}
    result = list(poses)
    while pending and len(moved) < limit and monotonic() < deadline:
        i = min(pending)
        pending.remove(i)
        best = None
        for pose, shape in _moves(instance, poses[i], shapes[i], direction, excess,
                                  poses[i].piece_id in angles, deadline):
            stats["candidates"] += 1
            if any(shape.distance(other) < 1.00001 for other in moved.values()):
                continue
            # The tree still indexes the originals. Ignore already relocated items.
            conflicts = set(tree.query(shape, predicate="dwithin", distance=1.00001).tolist())
            conflicts.difference_update(moved)
            conflicts.discard(i)
            extra = conflicts - pending
            if best is None or len(extra) < best[0]:
                best = (len(extra), pose, shape, extra)
            if not extra:
                break
        if best is None:
            return None
        _, result[i], moved[i], extra = best
        pending.update(extra)
        stats["max_cluster"] = max(stats["max_cluster"], len(moved))
    if not pending:
        return result
    return None


def repair_strip(instance, target, solution, attempt, angles, progress, *, deadline, seconds, max_overhang):
    from nesting.checker import timed_validate

    start = monotonic()
    stop = min(deadline, start + seconds)
    excess = attempt["actual_span_x_mm"] - instance.length
    stats = dict(result="outside_window", overhang_mm=excess, candidates=0, max_cluster=0, rounds=0)
    attempt["repair"] = stats
    try:
        if not 0 < excess <= max_overhang or attempt["actual_span_y_mm"] > instance.width:
            return None
        if progress:
            progress.update(f"v4: repair target={target} overhang={excess:.2f}mm")
        poses = solution_poses(instance, solution)
        bounds = [_polygon(instance, p).bounds for p in poses]
        left, right = min(b[0] for b in bounds), max(b[2] for b in bounds)
        dy = -min(b[1] for b in bounds)
        stats["result"] = "no_fit"
        for limit in (4, 12, 32, 64):
            for direction, shift in ((-1, -left), (1, instance.length - right)):
                if monotonic() >= stop:
                    stats["result"] = "deadline"
                    return None
                stats["rounds"] += 1
                aligned = [replace(p, x=p.x + shift, y=p.y + dy) for p in poses]
                result = _push(instance, aligned, angles, direction, excess, limit, stop, stats)
                if result is None:
                    continue
                report, elapsed = timed_validate(instance, export(instance, result))
                attempt["checker_calls"] = attempt.get("checker_calls", 0) + 1
                attempt["checker_seconds"] = (attempt.get("checker_seconds") or 0) + elapsed
                if report["valid"] and report["n"] == target:
                    stats["result"] = "accepted"
                    return result
                stats["result"] = "checker"
        return None
    finally:
        stats["seconds"] = monotonic() - start
