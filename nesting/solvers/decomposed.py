"""Scan the union of convex no-fit regions, retaining space inside notches."""

import math
from collections import defaultdict
from time import monotonic

import numpy as np
import shapely

from ._strip_config import PAD, SAFE_GAP
from .scanline import Scanline, _chains, _gaps


def convex_parts(poly):
    """Merge adjacent triangles when their union is still convex."""
    if poly.equals(poly.convex_hull):
        return [poly]
    triangles = list(shapely.constrained_delaunay_triangles(poly).geoms)
    if not triangles:
        return [poly.convex_hull]
    edges, neighbours = {}, []
    for i, tri in enumerate(triangles):
        coords = list(tri.exterior.coords)
        for a, b in zip(coords, coords[1:]):
            key = tuple(sorted((a, b)))
            if key in edges:
                neighbours.append((-math.dist(a, b), edges[key], i))
            edges[key] = i
    owner = list(range(len(triangles)))
    parts = dict(enumerate(triangles))
    for _, i, j in sorted(neighbours):
        a, b = owner[i], owner[j]
        if a == b:
            continue
        hull = shapely.GeometryCollection([parts[a], parts[b]]).convex_hull
        if math.isclose(hull.area, parts[a].area + parts[b].area, rel_tol=1e-12):
            parts[a] = hull
            del parts[b]
            owner = [a if k == b else k for k in owner]
    return list(parts.values())


def ring(poly, swap):
    pts = np.asarray(shapely.orient_polygons(poly).exterior.coords)[:-1]
    return pts[::-1, ::-1] if swap else pts


class DecomposedScan(Scanline):
    def __init__(self, policy):
        super().__init__(policy)
        self.parts = {}
        self.outlines = {}

    def components(self, shape):
        key = shape.piece_id, shape.angle
        if key not in self.parts:
            self.parts[key] = convex_parts(shape.exact_poly)
        return self.parts[key]

    def outlines_for(self, shape, swap, coarse):
        key = shape.piece_id, shape.angle, swap, coarse
        if key not in self.outlines:
            parts = [shape.exact_poly.convex_hull] if coarse else self.components(shape)
            self.outlines[key] = [ring(p.buffer(PAD, quad_segs=4), swap) for p in parts]
        return self.outlines[key]

    def regions(self, a, b, swap):
        key = a.piece_id, a.angle, b.piece_id, b.angle, swap
        if key in self.nfp:
            return self.nfp[key]
        if a.is_circle and b.is_circle:
            # Translation space is a disk. Its section is computed analytically.
            regions = [a.radius + b.radius + SAFE_GAP]
        elif a.is_circle or b.is_circle:
            circle, poly = (a, b) if a.is_circle else (b, a)
            r = circle.radius + SAFE_GAP
            # Circumscribe the circular offset. Verify each placement with true radii.
            q = min(128, max(16, math.ceil(math.pi / 4 / math.acos(r / (r + 0.01)))))
            regions = []
            for part in self.components(poly):
                points = ring(part.buffer(r / math.cos(math.pi/(4*q)), quad_segs=q), swap)
                region = -points if a.is_circle else points
                regions.append(_chains(region, np.zeros((1, 2))))
        else:
            coarse = len(self.components(a))*len(self.components(b)) > self.cfg["nfp_pair_limit"]
            left, right = self.outlines_for(a, swap, coarse), self.outlines_for(b, swap, coarse)
            regions = [_chains(x, y) for x in left for y in right]
        self.nfp[key] = regions
        return regions

    def candidates(self, cde, shape, swap, deadline):
        x0, x1, y0, y1 = shape.tx_min, shape.tx_max, shape.ty_min, shape.ty_max
        if swap:
            x0, x1, y0, y1 = y0, y1, x0, x1
        if x1 < x0 or y1 < y0:
            return
        step = self.cfg["scan_step_factor"] * cde.res
        count = min(8192, int(math.ceil((x1 - x0) / step)) + 1)
        lines = np.linspace(x0, x1, count)
        groups = defaultdict(list)
        for item in cde.items:
            groups[item.shape.piece_id, item.shape.angle].append(item)
        blocks = []
        remaining = self.cfg["nfp_interval_limit"]
        for group in groups.values():
            if monotonic() >= deadline:
                return
            pos = np.array([(it.tx, it.ty) for it in group])
            dx, dy = pos.T[::-1] if swap else pos.T
            for region in self.regions(group[0].shape, shape, swap):
                if monotonic() >= deadline:
                    return
                if isinstance(region, float):
                    low, high = -region, region
                else:
                    lo, hi = region
                    low, high = lo[0, 0], lo[-1, 0]
                first = np.searchsorted(lines, low + dx)
                lengths = np.searchsorted(lines, high + dx, side="right") - first
                remaining -= int(lengths.sum())
                if remaining < 0:
                    # Never search an incomplete union of forbidden regions.
                    return
                owner = np.repeat(np.arange(len(group)), lengths)
                columns = np.arange(len(owner)) + (first - np.cumsum(lengths) + lengths)[owner]
                x = lines[columns] - dx[owner]
                if isinstance(region, float):
                    upper = np.sqrt(np.maximum(0., region**2 - x*x))
                    lower = -upper
                else:
                    lower, upper = np.interp(x, *lo.T), np.interp(x, *hi.T)
                blocks.append((columns, dy[owner] + lower, dy[owner] + upper))
        xs, ys = _gaps(lines, y0, y1, blocks)
        for x, y in zip(xs, ys):
            yield (float(y), float(x)) if swap else (float(x), float(y))
