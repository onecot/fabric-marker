"""Try n+1 from the checked layout, moving only blockers of new pieces."""

from time import monotonic

import numpy as np

from ._cde import LayoutCDE, shapes_collide
from .decomposed import DecomposedScan
from .sparrow_v2 import _build_templates, _check_stage_layout
from .sparrow_v3 import _fast_find_blf


def _sites(cde, shape, variant):
    """Use summed raster occupancy to rank spatially distinct, nearly free boxes."""
    if shape.tx_max < shape.tx_min or shape.ty_max < shape.ty_min:
        return
    occ = (cde.occ > 0).astype(np.int32)
    sums = np.pad(occ.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    h, w = shape.gh, shape.gw
    score = sums[h:, w:] + sums[:-h, :-w] - sums[h:, :-w] - sums[:-h, w:]
    # Vary which end of a row or column wins a tie.
    v = score[::-1] if variant & 1 else score
    v = v[:, ::-1] if variant & 2 else v
    for _ in range(10):
        y, x = np.unravel_index(v.argmin(), v.shape)
        if v[y, x] > h*w:
            break
        v[max(0, y-h//2):y+h//2+1, max(0, x-w//2):x+w//2+1] = h*w+1
        gy = int(score.shape[0]-1-y if variant & 1 else y)
        gx = int(score.shape[1]-1-x if variant & 2 else x)
        tx = min(shape.tx_max, max(shape.tx_min, gx*cde.res - shape.minx))
        ty = min(shape.ty_max, max(shape.ty_min, gy*cde.res - shape.miny))
        yield tx, ty


def _make_room(cde, tpl, variant, left, locked, deadline):
    """Prefer moving a few small original pieces. Never eject the same piece twice."""
    best = None
    for angle in tpl.valid_angles[:4]:
        shape = tpl.orient(angle)
        for x, y in _sites(cde, shape, variant):
            if monotonic() >= deadline:
                return best
            blocked = set()
            for j in cde.query_bbox(shape.minx+x, shape.miny+y, shape.maxx+x, shape.maxy+y):
                it = cde.items[j]
                if shapes_collide(shape, x, y, it.shape, it.tx, it.ty,
                                  exact_b=it.world_exact, buf_b=it.world_buf):
                    if j in locked or len(blocked) == left:
                        break
                    blocked.add(j)
            else:
                area = sum(cde.instance.pieces[cde.items[j].shape.piece_id].area for j in blocked)
                cost = area + 0.1*tpl.area*len(blocked)
                if best is None or cost < best[0]:
                    best = cost, blocked, (shape, x, y)
    return best


def _attempt(instance, best, templates, scan, target, variant, deadline, trial, limit):
    cde = LayoutCDE(instance)
    for p in best:
        if monotonic() >= deadline:
            return
        cde.add(p.set_id, templates[p.piece_id].orient(p.angle), p.x, p.y)
    movable = len(best)
    pending = [(target, t) for t in templates.values() for _ in range(t.quantity)]
    axis = "left" if variant % 2 == 0 else "bottom"
    while pending and monotonic() < deadline:
        pending.sort(key=lambda x: (-x[1].area, x[1].id, x[0]))
        kit, tpl = pending.pop(0)
        where = _fast_find_blf(cde, tpl, tpl.valid_angles[:4], deadline, {}, axis, True, [], 0.)
        if where is None and monotonic() < deadline:
            where = scan(cde, tpl, axis, deadline, trial)
        if where is None:
            left = limit - trial["ejected"]
            if not left or monotonic() >= deadline:
                return
            choice = _make_room(cde, tpl, variant, left, range(movable, len(cde.items)), deadline)
            if choice is None:
                return
            _, blocked, where = choice
            if blocked:
                # remove_many retains the order of the other items. The movable
                # prefix shrinks while all newly inserted pieces stay locked.
                for old_kit, old_shape, _, _ in cde.remove_many(blocked):
                    pending.append((old_kit, templates[old_shape.piece_id]))
                movable -= len(blocked)
                trial["ejected"] += len(blocked)
            if cde.collides_any(*where):
                return
        cde.add(kit, *where)
        trial["placed"] += 1
    if not pending:
        return cde.to_poses()


def improve(instance, best, angles, started, deadline, policy, log, progress):
    begin = monotonic()
    stop = min(deadline, begin + policy["local_seconds"])
    step = dict(stage="local", n=log["best_n"], improvements=[], checker_seconds=0.,
                checker_calls=0, trials=[])
    log["initial_steps"].append(step)
    templates = _build_templates(instance, angles)
    scan = DecomposedScan(policy)
    for variant in range(policy["local_rounds"]):
        now = monotonic()
        if now >= stop or step["n"] >= instance.upper_bound:
            break
        target = step["n"] + 1
        if progress:
            progress.update(f"local insert target={target}", step["n"])
        trial = dict(target=target, variant=variant, ejected=0, placed=0)
        step["trials"].append(trial)
        poses = _attempt(instance, best, templates, scan, target, variant, stop,
                         trial, policy["local_max_ejected"])
        accepted = poses is not None and _check_stage_layout(instance, poses, target, step, started)
        trial.update(seconds=monotonic()-now, accepted=accepted)
        if accepted:
            best = poses
            step["n"] = log["best_n"] = target
            log["best_elapsed_s"] = step["improvements"][-1]["accepted_elapsed_s"]
    step["seconds"] = monotonic() - begin
    return best
