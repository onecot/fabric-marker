"""Selective, semi-discrete translation search after raster BLF misses a pocket.

For an oriented pair, the obstacle in translation space is A + (-B).
Using the convex hulls of the buffered polygons overestimates this obstacle
for concave parts. Only the extra proposals use hulls. The ordinary pocket
search, collision checks and final checker retain the original shapes.
"""

from collections import defaultdict
from time import monotonic

import numpy as np
import shapely


def _hull(shape):
    hull = shapely.orient_polygons(shape.buf_poly.convex_hull)
    return np.asarray(hull.exterior.coords)[:-1]


def _chains(a, b):
    """Lower and upper x-monotone chains of the convex Minkowski difference."""
    edges = np.concatenate([np.roll(p, -1, axis=0) - p for p in (a, -b)])
    angles = np.arctan2(edges[:, 1], edges[:, 0]) % (2*np.pi)
    origin = sum(p[np.lexsort((p[:, 0], p[:, 1]))[0]] for p in (a, -b))
    ring = np.vstack([origin, origin + np.cumsum(edges[np.argsort(angles)], axis=0)[:-1]])
    # The ring starts at the bottom. Traverse CCW from the leftmost point.
    ring = np.roll(ring, -np.argmin(ring[:, 0]), axis=0)
    right = np.argmax(ring[:, 0])
    lower = ring[:right+1]
    upper = np.vstack((ring[0], ring[:right-1:-1]))
    return lower, upper


def _gaps(lines, bottom, top, blocks):
    """First free offset on each scanline, then each later gap in scan order."""
    pad = 1e-4
    # Encode disjoint columns in one sorted array to merge blocked intervals at once.
    stride = top - bottom + 2
    base = stride * np.arange(len(lines))
    starts, ends = [base], [base]
    for columns, low, high in blocks:
        visible = (low <= top + pad) & (high >= bottom - pad)
        offset = base[columns[visible]]
        starts.append(offset + np.maximum(0., low[visible] - bottom - pad))
        ends.append(offset + np.minimum(stride - 1, high[visible] - bottom + pad))
    left, right = np.concatenate(starts), np.concatenate(ends)
    ix = np.argsort(left)
    merged = np.maximum.accumulate(right[ix])
    free = merged[merged < np.r_[left[ix[1:]], base[-1] + stride]]
    column = (free // stride).astype(int)
    y = free - base[column]
    valid = y <= top - bottom
    return lines[column[valid]], bottom + y[valid]


class Scanline:
    def __init__(self, policy):
        self.cfg = policy
        self.hulls = {}
        self.nfp = {}

    def eligible(self, index, total):
        return total - index <= self.cfg["rescue_tail"] or index >= self.cfg["rescue_min_fraction"] * total

    def chains(self, fixed, moving, swap):
        key = (fixed.piece_id, fixed.angle, moving.piece_id, moving.angle, swap)
        if key not in self.nfp:
            hulls = []
            for shape in (fixed, moving):
                k = (shape.piece_id, shape.angle)
                if k not in self.hulls:
                    self.hulls[k] = _hull(shape)
                p = self.hulls[k]
                # Swapping coordinates reverses winding.
                hulls.append(p[::-1, ::-1] if swap else p)
            self.nfp[key] = _chains(*hulls)
        return self.nfp[key]

    def candidates(self, cde, shape, swap, deadline):
        x0, x1, y0, y1 = shape.tx_min, shape.tx_max, shape.ty_min, shape.ty_max
        if swap:
            x0, x1, y0, y1 = y0, y1, x0, x1
        if x1 < x0 or y1 < y0:
            return
        step = self.cfg["scan_step_factor"] * cde.res
        lines = np.linspace(x0, x1, int(np.ceil((x1-x0)/step)) + 1)
        groups = defaultdict(list)
        for it in cde.items:
            groups[(it.shape.piece_id, it.shape.angle)].append(it)
        blocks = []
        for group in groups.values():
            if monotonic() >= deadline:
                return
            lo, hi = self.chains(group[0].shape, shape, swap)
            pos = np.array([(it.tx, it.ty) for it in group])
            dx, dy = pos.T[::-1] if swap else pos.T
            first = np.searchsorted(lines, lo[0, 0] + dx)
            end = np.searchsorted(lines, lo[-1, 0] + dx, side="right")
            lengths = end - first
            owners = np.repeat(np.arange(len(group)), lengths)
            columns = np.arange(len(owners)) + (first - np.cumsum(lengths) + lengths)[owners]
            x = lines[columns] - dx[owners]
            blocks.append((columns, dy[owners] + np.interp(x, *lo.T),
                           dy[owners] + np.interp(x, *hi.T)))
        xs, ys = _gaps(lines, y0, y1, blocks)
        for x, y in zip(xs, ys):
            yield (float(y), float(x)) if swap else (float(x), float(y))

    def __call__(self, cde, tpl, axis, deadline, trial):
        trial["scan_calls"] = trial.get("scan_calls", 0) + 1
        for angle in tpl.valid_angles[:self.cfg["rescue_angles"]]:
            if monotonic() >= deadline:
                return None
            shape = tpl.orient(angle)
            for i, (tx, ty) in enumerate(self.candidates(cde, shape, axis == "bottom", deadline)):
                if i >= self.cfg["rescue_max_checks"] or monotonic() >= deadline:
                    break
                trial["scan_checks"] = trial.get("scan_checks", 0) + 1
                if not cde.collides_any(shape, tx, ty):
                    trial["scan_hits"] = trial.get("scan_hits", 0) + 1
                    return shape, tx, ty
        return None
