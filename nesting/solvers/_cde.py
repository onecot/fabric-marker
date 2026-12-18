"""Decoupled Collision Detection Engine (CDE) for 2D irregular nesting.

Maintains exact unbuffered geometry for circle/boundary/final verification,
conservatively buffered polygons for polygon-polygon clearance (>= 1 mm),
multi-circle pole surrogates for fast vectorized batch evaluation, a 2D
uniform spatial grid, and an incremental NumPy raster occupancy map for
sub-millisecond global placement scanning.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import numpy as np
import shapely
from shapely import Point, Polygon, box, maximum_inscribed_circle

from nesting.checker import validate
from nesting.model import Instance, Piece, Pose, export, rotate

from ._strip_config import PAD, SAFE_GAP

QUAD_SEGS = 4
MIN_SURR_RADIUS = 1.5
MAX_SURROGATES = 8


def _mrr_angles(poly: Polygon) -> list[float]:
    """Return candidate angles aligning the minimum rotated rectangle with axes."""
    mrr = poly.minimum_rotated_rectangle
    coords = list(mrr.exterior.coords)
    if len(coords) < 5:
        return [0.0, 90.0, 180.0, 270.0]
    edges = [(coords[i + 1][0] - coords[i][0], coords[i + 1][1] - coords[i][1]) for i in range(4)]
    dx, dy = max(edges, key=lambda e: e[0] * e[0] + e[1] * e[1])
    base = (-math.degrees(math.atan2(dy, dx))) % 360.0
    return [base, (base + 180.0) % 360.0, (base + 90.0) % 360.0, (base + 270.0) % 360.0, 0.0]


def _dedupe_angles(angles: list[float], tol: float = 2.0) -> list[float]:
    kept: list[float] = []
    for raw in angles:
        ang = raw % 360.0
        if all(min(abs(ang - k), 360.0 - abs(ang - k)) >= tol for k in kept):
            kept.append(ang)
    return kept


def _compute_surrogates(poly: Polygon, max_circles: int = MAX_SURROGATES) -> np.ndarray:
    """Peel maximum inscribed circles inside a polygon for surrogate overlap scoring."""
    work = poly
    circles: list[tuple[float, float, float]] = []
    tol = max(0.5, min(poly.bounds[2] - poly.bounds[0], poly.bounds[3] - poly.bounds[1]) * 0.02)
    for _ in range(max_circles):
        if work.is_empty or work.area <= 1.0:
            break
        target = max(work.geoms, key=lambda g: g.area) if hasattr(work, "geoms") else work
        if target.area <= 1.0:
            break
        try:
            seg = maximum_inscribed_circle(target, tolerance=tol)
        except Exception:
            break
        if seg.is_empty or seg.length < MIN_SURR_RADIUS:
            break
        coords = list(seg.coords)
        cx, cy = coords[0]
        r = seg.length
        circles.append((cx, cy, r + SAFE_GAP * 0.5))
        work = work.difference(Point(cx, cy).buffer(r * 0.95, quad_segs=6))
    if not circles:
        c = poly.representative_point()
        minx, miny, maxx, maxy = poly.bounds
        r = max(MIN_SURR_RADIUS, min(maxx - minx, maxy - miny) * 0.35) + SAFE_GAP * 0.5
        circles.append((c.x, c.y, r))
    return np.asarray(circles, dtype=np.float64)


def _compute_pocket_anchors(exact: Polygon, buf_poly: Polygon) -> tuple[tuple[float, float], ...]:
    """Find representative points inside concave pockets of a polygon."""
    minx, miny, maxx, maxy = exact.bounds
    bbox_area = (maxx - minx) * (maxy - miny)
    if bbox_area <= 0 or exact.area / bbox_area >= 0.88:
        return ()
    diff = box(minx, miny, maxx, maxy).difference(buf_poly)
    if diff.is_empty:
        return ()
    geoms = list(diff.geoms) if hasattr(diff, "geoms") else [diff]
    geoms = [g for g in geoms if g.area >= 100.0]
    geoms.sort(key=lambda g: g.area, reverse=True)
    anchors: list[tuple[float, float]] = []
    for g in geoms[:3]:
        pt = g.representative_point()
        anchors.append((pt.x, pt.y))
    return tuple(anchors)


def _make_conservative_buffer(exact: Polygon) -> Polygon:
    """Build a conservative buffered polygon guaranteeing >= 1.004 mm separation."""
    buf = exact.buffer(PAD, join_style="round", quad_segs=QUAD_SEGS)
    if len(buf.exterior.coords) > 72:
        strict_inner = exact.buffer(0.503, join_style="round", quad_segs=QUAD_SEGS)
        for eps in (0.12, 0.06, 0.03):
            cand = exact.buffer(PAD + eps, join_style="round", quad_segs=QUAD_SEGS).simplify(
                eps * 0.85, preserve_topology=True
            )
            if cand.is_valid and not cand.is_empty and cand.contains(strict_inner):
                return cand
    return buf


def _rasterize_shape(
    geom: Polygon,
    probe_geom: Polygon,
    minx: float,
    miny: float,
    maxx: float,
    maxy: float,
    surr_xy: np.ndarray,
    res: float,
    grid_w: int,
    grid_h: int,
) -> tuple[int, int, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Precompute raster occupancy stamp and interior probe offsets for fast scanning."""
    gw = min(grid_w, max(1, int(math.ceil((maxx - minx) / res))))
    gh = min(grid_h, max(1, int(math.ceil((maxy - miny) / res))))
    xs = minx + (np.arange(gw, dtype=np.float64) + 0.5) * res
    ys = miny + (np.arange(gh, dtype=np.float64) + 0.5) * res
    gx_grid, gy_grid = np.meshgrid(xs, ys)

    occ_mask = shapely.contains_xy(geom, gx_grid, gy_grid)
    mask_dy, mask_dx = np.nonzero(occ_mask)
    if len(mask_dy) == 0:
        mask_dy = np.asarray([gh // 2], dtype=np.int32)
        mask_dx = np.asarray([gw // 2], dtype=np.int32)
    else:
        mask_dy = mask_dy.astype(np.int32)
        mask_dx = mask_dx.astype(np.int32)

    if not probe_geom.is_empty:
        p_mask = shapely.contains_xy(probe_geom, gx_grid, gy_grid)
        p_dy, p_dx = np.nonzero(p_mask)
    else:
        p_dy, p_dx = np.empty(0, dtype=np.int32), np.empty(0, dtype=np.int32)

    if len(p_dy) == 0:
        p_dy, p_dx = mask_dy, mask_dx

    # Include pole surrogate centers so thin/curved corners are always probed
    s_dx = np.clip(((surr_xy[:, 0] - minx) / res).astype(np.int32), 0, gw - 1)
    s_dy = np.clip(((surr_xy[:, 1] - miny) / res).astype(np.int32), 0, gh - 1)

    if len(p_dy) > 20:
        step = max(1, len(p_dy) // 18)
        p_dy = p_dy[::step][:18]
        p_dx = p_dx[::step][:18]

    probe_dy = np.concatenate([p_dy.astype(np.int32), s_dy])
    probe_dx = np.concatenate([p_dx.astype(np.int32), s_dx])
    # Deduplicate (dy, dx) pairs
    pairs = np.unique(np.stack([probe_dy, probe_dx], axis=1), axis=0)[:24]
    return gw, gh, mask_dy, mask_dx, pairs[:, 0], pairs[:, 1]


@dataclass(frozen=True)
class OrientedShape:
    piece_id: str
    angle: float
    is_circle: bool
    radius: float
    exact_poly: Polygon | None
    buf_poly: Polygon | None
    exact_coords: np.ndarray | None
    buf_coords: np.ndarray | None
    minx: float
    miny: float
    maxx: float
    maxy: float
    width: float
    height: float
    tx_min: float
    tx_max: float
    ty_min: float
    ty_max: float
    surr_xy: np.ndarray  # (K, 2) local offsets relative to pose (tx, ty)
    surr_r: np.ndarray   # (K,)
    pocket_anchors: tuple[tuple[float, float], ...]
    gw: int
    gh: int
    mask_dy: np.ndarray
    mask_dx: np.ndarray
    probe_dy: np.ndarray
    probe_dx: np.ndarray


class PieceTemplate:
    """Precomputed geometry and angle cache for a single Piece type."""

    def __init__(self, piece: Piece, length: int, width: int, forced_angle: float | None,
                 *, edge_margin: float = 0.0):
        self.piece = piece
        self.id = piece.id
        self.quantity = piece.quantity
        self.area = piece.area
        self.length = float(length)
        self.width = float(width)
        self.edge_margin = edge_margin
        self.res = max(1.0, min(self.length, self.width) / 300.0)
        self.grid_w = max(1, int(math.ceil(self.length / self.res)))
        self.grid_h = max(1, int(math.ceil(self.width / self.res)))
        self.is_circle = piece.radius is not None
        self.radius = float(piece.radius) if piece.radius is not None else 0.0
        self.forced_angle = forced_angle % 360.0 if forced_angle is not None else None
        self._cache: dict[float, OrientedShape] = {}

        if self.is_circle:
            self.base_exact = None
            self.base_buf = None
            self.base_surr = np.asarray([[0.0, 0.0, self.radius + SAFE_GAP * 0.5]], dtype=np.float64)
            self.base_pockets = ()
            shape = self.orient(0.0)
            self.valid_angles = (0.0,) if shape.tx_min <= shape.tx_max and shape.ty_min <= shape.ty_max else ()
        else:
            self.base_exact = Polygon(piece.vertices)
            self.base_buf = _make_conservative_buffer(self.base_exact)
            self.base_surr = _compute_surrogates(self.base_exact)
            self.base_pockets = _compute_pocket_anchors(self.base_exact, self.base_buf)

            if self.forced_angle is not None:
                cands = [self.forced_angle]
            else:
                cands = _dedupe_angles(_mrr_angles(self.base_exact) + [0.0, 90.0])
            valid = [a for a in cands if self._fits_sheet(self.orient(a))]
            if not valid and self.forced_angle is None:
                for step_a in range(0, 360, 10):
                    if self._fits_sheet(self.orient(float(step_a))):
                        valid.append(float(step_a))
                valid = _dedupe_angles(valid, tol=5.0)
            self.valid_angles = tuple(valid)

    def _fits_sheet(self, shape: OrientedShape) -> bool:
        return shape.tx_min <= shape.tx_max and shape.ty_min <= shape.ty_max

    def orient(self, angle: float) -> OrientedShape:
        if self.is_circle:
            key = 0.0
        else:
            key = round(angle % 360.0, 4)
            if key >= 360.0:
                key = 0.0
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        if self.is_circle:
            r = self.radius
            surr_xy = self.base_surr[:, :2]
            circ_geom = Point(0.0, 0.0).buffer(r + PAD, quad_segs=8)
            probe_geom = Point(0.0, 0.0).buffer(max(0.5, r - self.res * 0.25), quad_segs=8)
            gw, gh, m_dy, m_dx, p_dy, p_dx = _rasterize_shape(
                circ_geom,
                probe_geom,
                -r,
                -r,
                r,
                r,
                surr_xy,
                self.res,
                self.grid_w,
                self.grid_h,
            )
            shape = OrientedShape(
                piece_id=self.id,
                angle=0.0,
                is_circle=True,
                radius=r,
                exact_poly=None,
                buf_poly=None,
                exact_coords=None,
                buf_coords=None,
                minx=-r,
                miny=-r,
                maxx=r,
                maxy=r,
                width=2.0 * r,
                height=2.0 * r,
                tx_min=r + self.edge_margin,
                tx_max=self.length - r - self.edge_margin,
                ty_min=r + self.edge_margin,
                ty_max=self.width - r - self.edge_margin,
                surr_xy=surr_xy,
                surr_r=self.base_surr[:, 2],
                pocket_anchors=(),
                gw=gw,
                gh=gh,
                mask_dy=m_dy,
                mask_dx=m_dx,
                probe_dy=p_dy,
                probe_dx=p_dx,
            )
            self._cache[key] = shape
            return shape

        rad = math.radians(key)
        c, s = math.cos(rad), math.sin(rad)
        exact_coords = np.asarray(rotate(self.piece.vertices, key), dtype=np.float64)
        buf_raw = np.asarray(self.base_buf.exterior.coords, dtype=np.float64)
        rot_mat = np.asarray([[c, s], [-s, c]], dtype=np.float64)
        buf_coords = buf_raw @ rot_mat

        exact = Polygon(exact_coords)
        buf = Polygon(buf_coords)
        minx, miny, maxx, maxy = exact.bounds
        sxy = self.base_surr[:, :2]
        rot_xy = sxy @ rot_mat
        pockets = tuple((c * px - s * py, s * px + c * py) for px, py in self.base_pockets)

        probe_geom = exact.buffer(-self.res * 0.35, join_style="mitre")
        if probe_geom.is_empty:
            probe_geom = exact
        gw, gh, m_dy, m_dx, p_dy, p_dx = _rasterize_shape(
            buf,
            probe_geom,
            minx,
            miny,
            maxx,
            maxy,
            rot_xy,
            self.res,
            self.grid_w,
            self.grid_h,
        )

        shape = OrientedShape(
            piece_id=self.id,
            angle=key,
            is_circle=False,
            radius=0.0,
            exact_poly=exact,
            buf_poly=buf,
            exact_coords=exact_coords,
            buf_coords=buf_coords,
            minx=minx,
            miny=miny,
            maxx=maxx,
            maxy=maxy,
            width=maxx - minx,
            height=maxy - miny,
            tx_min=self.edge_margin - minx,
            tx_max=self.length - maxx - self.edge_margin,
            ty_min=self.edge_margin - miny,
            ty_max=self.width - maxy - self.edge_margin,
            surr_xy=rot_xy,
            surr_r=self.base_surr[:, 2],
            pocket_anchors=pockets,
            gw=gw,
            gh=gh,
            mask_dy=m_dy,
            mask_dx=m_dx,
            probe_dy=p_dy,
            probe_dx=p_dx,
        )
        self._cache[key] = shape
        return shape


def make_world_buf(shape: OrientedShape, tx: float, ty: float) -> Polygon | None:
    if shape.is_circle or shape.buf_coords is None:
        return None
    return shapely.polygons(shape.buf_coords + (tx, ty))


def make_world_exact(shape: OrientedShape, tx: float, ty: float) -> Polygon | None:
    if shape.is_circle or shape.exact_coords is None:
        return None
    return shapely.polygons(shape.exact_coords + (tx, ty))


def compute_pair_pocket_anchors(
    s0: OrientedShape,
    tx0: float,
    ty0: float,
    s1: OrientedShape,
    tx1: float,
    ty1: float,
) -> tuple[tuple[float, float], ...]:
    """Find interior points inside concave holes formed by an interlocked pair."""
    b0 = make_world_buf(s0, tx0, ty0)
    b1 = make_world_buf(s1, tx1, ty1)
    if b0 is None or b1 is None:
        return ()
    u = shapely.unary_union([b0, b1])
    ux0, uy0, ux1, uy1 = u.bounds
    diff = box(ux0, uy0, ux1, uy1).difference(u)
    if diff.is_empty:
        return ()
    geoms = list(diff.geoms) if hasattr(diff, "geoms") else [diff]
    geoms = [g for g in geoms if g.area >= 100.0]
    geoms.sort(key=lambda g: g.area, reverse=True)
    ox = min(s0.minx + tx0, s1.minx + tx1)
    oy = min(s0.miny + ty0, s1.miny + ty1)
    anchors: list[tuple[float, float]] = []
    for g in geoms[:4]:
        pt = g.representative_point()
        anchors.append((pt.x - ox, pt.y - oy))
    return tuple(anchors)


def shapes_collide(
    a: OrientedShape,
    tx_a: float,
    ty_a: float,
    b: OrientedShape,
    tx_b: float,
    ty_b: float,
    exact_a: Polygon | None = None,
    buf_a: Polygon | None = None,
    exact_b: Polygon | None = None,
    buf_b: Polygon | None = None,
) -> bool:
    """Return True if two placed shapes violate the SAFE_GAP clearance."""
    if a.is_circle and b.is_circle:
        limit = a.radius + b.radius + SAFE_GAP
        dx = tx_a - tx_b
        dy = ty_a - ty_b
        return dx * dx + dy * dy < limit * limit
    if a.is_circle:
        poly_b = exact_b if exact_b is not None else make_world_exact(b, tx_b, ty_b)
        return float(shapely.distance(poly_b, Point(tx_a, ty_a))) < a.radius + SAFE_GAP
    if b.is_circle:
        poly_a = exact_a if exact_a is not None else make_world_exact(a, tx_a, ty_a)
        return float(shapely.distance(poly_a, Point(tx_b, ty_b))) < b.radius + SAFE_GAP
    ba = buf_a if buf_a is not None else make_world_buf(a, tx_a, ty_a)
    bb = buf_b if buf_b is not None else make_world_buf(b, tx_b, ty_b)
    return bool(shapely.intersects(ba, bb))


def pair_overlap_loss(
    a: OrientedShape,
    tx_a: float,
    ty_a: float,
    b: OrientedShape,
    tx_b: float,
    ty_b: float,
    exact_a: Polygon | None = None,
    buf_a: Polygon | None = None,
    exact_b: Polygon | None = None,
    buf_b: Polygon | None = None,
) -> float:
    """Compute smooth positive overlap area/penalty; 0.0 iff SAFE_GAP holds."""
    if a.is_circle and b.is_circle:
        limit = a.radius + b.radius + SAFE_GAP
        dx = tx_a - tx_b
        dy = ty_a - ty_b
        d2 = dx * dx + dy * dy
        if d2 >= limit * limit:
            return 0.0
        pen = limit - math.sqrt(d2)
        return math.pi * pen * pen
    if a.is_circle or b.is_circle:
        if a.is_circle:
            cx, cy, r = tx_a, ty_a, a.radius
            poly = exact_b if exact_b is not None else make_world_exact(b, tx_b, ty_b)
        else:
            cx, cy, r = tx_b, ty_b, b.radius
            poly = exact_a if exact_a is not None else make_world_exact(a, tx_a, ty_a)
        pt = Point(cx, cy)
        d = float(shapely.distance(poly, pt))
        limit = r + SAFE_GAP
        if d >= limit:
            return 0.0
        if d > 0.0:
            pen = limit - d
        else:
            pen = limit + float(shapely.distance(poly.exterior, pt))
        return math.pi * pen * pen
    ba = buf_a if buf_a is not None else make_world_buf(a, tx_a, ty_a)
    bb = buf_b if buf_b is not None else make_world_buf(b, tx_b, ty_b)
    if not shapely.intersects(ba, bb):
        return 0.0
    area = float(shapely.intersection(ba, bb).area)
    return area if area > 0.0 else 1e-3


class PlacedItem:
    __slots__ = (
        "idx",
        "set_id",
        "shape",
        "tx",
        "ty",
        "bx0",
        "by0",
        "bx1",
        "by1",
        "world_exact",
        "world_buf",
        "world_surr_xy",
        "cells",
        "occ_gy",
        "occ_gx",
    )

    def __init__(
        self,
        idx: int,
        set_id: int,
        shape: OrientedShape,
        tx: float,
        ty: float,
        need_exact: bool,
        res: float,
        grid_w: int,
        grid_h: int,
    ):
        self.idx = idx
        self.set_id = set_id
        self.shape = shape
        self.tx = tx
        self.ty = ty
        self.bx0 = shape.minx + tx
        self.by0 = shape.miny + ty
        self.bx1 = shape.maxx + tx
        self.by1 = shape.maxy + ty
        self.world_exact = make_world_exact(shape, tx, ty) if (need_exact and not shape.is_circle) else None
        self.world_buf = make_world_buf(shape, tx, ty)
        self.world_surr_xy = shape.surr_xy + np.array([tx, ty], dtype=np.float64)
        self.cells: list[tuple[int, int]] = []
        gx0 = int(math.floor(self.bx0 / res))
        gy0 = int(math.floor(self.by0 / res))
        self.occ_gx = np.clip(gx0 + shape.mask_dx, 0, grid_w - 1)
        self.occ_gy = np.clip(gy0 + shape.mask_dy, 0, grid_h - 1)


class LayoutCDE:
    """Incremental spatial-grid + raster collision & overlap engine."""

    def __init__(self, instance: Instance):
        self.instance = instance
        self.length = float(instance.length)
        self.width = float(instance.width)
        self.has_circles = any(p.radius is not None for p in instance.pieces.values())
        self.cell_size = max(60.0, min(self.length, self.width) / 12.0)
        self.res = max(1.0, min(self.length, self.width) / 300.0)
        self.grid_w = max(1, int(math.ceil(self.length / self.res)))
        self.grid_h = max(1, int(math.ceil(self.width / self.res)))
        self.occ = np.zeros((self.grid_h, self.grid_w), dtype=np.int16)
        self.grid: dict[tuple[int, int], list[int]] = {}
        self.items: list[PlacedItem] = []

    def _cell_range(self, x0: float, y0: float, x1: float, y1: float) -> tuple[int, int, int, int]:
        inv = 1.0 / self.cell_size
        pad = SAFE_GAP + 0.5
        return (
            int(math.floor((x0 - pad) * inv)),
            int(math.floor((y0 - pad) * inv)),
            int(math.floor((x1 + pad) * inv)),
            int(math.floor((y1 + pad) * inv)),
        )

    def _register_cells(self, item: PlacedItem) -> None:
        cx0, cy0, cx1, cy1 = self._cell_range(item.bx0, item.by0, item.bx1, item.by1)
        cells: list[tuple[int, int]] = []
        for cx in range(cx0, cx1 + 1):
            for cy in range(cy0, cy1 + 1):
                key = (cx, cy)
                bucket = self.grid.get(key)
                if bucket is None:
                    self.grid[key] = [item.idx]
                else:
                    bucket.append(item.idx)
                cells.append(key)
        item.cells = cells
        self.occ[item.occ_gy, item.occ_gx] += 1

    def _unregister_cells(self, item: PlacedItem) -> None:
        for key in item.cells:
            bucket = self.grid.get(key)
            if bucket is not None:
                bucket.remove(item.idx)
                if not bucket:
                    del self.grid[key]
        item.cells = []
        self.occ[item.occ_gy, item.occ_gx] -= 1

    def add(self, set_id: int, shape: OrientedShape, tx: float, ty: float) -> int:
        idx = len(self.items)
        item = PlacedItem(
            idx, set_id, shape, tx, ty, self.has_circles, self.res, self.grid_w, self.grid_h
        )
        self.items.append(item)
        self._register_cells(item)
        return idx

    def update(self, idx: int, shape: OrientedShape, tx: float, ty: float) -> None:
        item = self.items[idx]
        self._unregister_cells(item)
        item.shape = shape
        item.tx = tx
        item.ty = ty
        item.bx0 = shape.minx + tx
        item.by0 = shape.miny + ty
        item.bx1 = shape.maxx + tx
        item.by1 = shape.maxy + ty
        item.world_exact = make_world_exact(shape, tx, ty) if (self.has_circles and not shape.is_circle) else None
        item.world_buf = make_world_buf(shape, tx, ty)
        item.world_surr_xy = shape.surr_xy + np.array([tx, ty], dtype=np.float64)
        gx0 = int(math.floor(item.bx0 / self.res))
        gy0 = int(math.floor(item.by0 / self.res))
        item.occ_gx = np.clip(gx0 + shape.mask_dx, 0, self.grid_w - 1)
        item.occ_gy = np.clip(gy0 + shape.mask_dy, 0, self.grid_h - 1)
        self._register_cells(item)

    def remove_many(self, indices: set[int]) -> list[tuple[int, OrientedShape, float, float]]:
        """Remove selected indices and compact remaining items, returning removed tuples."""
        removed = [
            (self.items[i].set_id, self.items[i].shape, self.items[i].tx, self.items[i].ty)
            for i in sorted(indices)
        ]
        kept = [it for it in self.items if it.idx not in indices]
        self.grid.clear()
        self.occ.fill(0)
        self.items = []
        for it in kept:
            self.add(it.set_id, it.shape, it.tx, it.ty)
        return removed

    def query_bbox(
        self, x0: float, y0: float, x1: float, y1: float, exclude: int = -1
    ) -> list[int]:
        cx0, cy0, cx1, cy1 = self._cell_range(x0, y0, x1, y1)
        pad = SAFE_GAP + 0.05
        qx0, qy0, qx1, qy1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
        seen: set[int] = set()
        hits: list[int] = []
        for cx in range(cx0, cx1 + 1):
            for cy in range(cy0, cy1 + 1):
                bucket = self.grid.get((cx, cy))
                if not bucket:
                    continue
                for idx in bucket:
                    if idx == exclude or idx in seen:
                        continue
                    seen.add(idx)
                    it = self.items[idx]
                    if it.bx1 >= qx0 and it.bx0 <= qx1 and it.by1 >= qy0 and it.by0 <= qy1:
                        hits.append(idx)
        return hits

    def iter_raster_candidates(
        self, shape: OrientedShape, x_max_tx: float, strip_cols: int = 96, max_per_strip: int = 16
    ):
        """Yield lists of leftmost-then-lowest (tx, ty) candidates strip by strip."""
        res = self.res
        gx_max = min(self.grid_w - shape.gw, int(math.floor((x_max_tx + shape.minx) / res)))
        gy_max = self.grid_h - shape.gh
        if gx_max < 0 or gy_max < 0:
            return
        gy_s = np.arange(0, gy_max + 1, dtype=np.int32)
        pdy = shape.probe_dy[None, None, :]
        pdx = shape.probe_dx[None, None, :]
        occ = self.occ

        for gx_start in range(0, gx_max + 1, strip_cols):
            gx_end = min(gx_max + 1, gx_start + strip_cols)
            gx_s = np.arange(gx_start, gx_end, dtype=np.int32)
            # free shape: (len(gy_s), len(gx_s))
            free = ~np.any(occ[gy_s[:, None, None] + pdy, gx_s[None, :, None] + pdx] > 0, axis=-1)
            coords = np.argwhere(free.T)
            if len(coords) == 0:
                continue
            # Keep leftmost-then-lowest hits while preserving distinct narrow pocket rows
            batch: list[tuple[float, float]] = []
            seen_rows: dict[int, int] = {}
            for c, r in coords:
                rb = int(r) // 2
                cnt = seen_rows.get(rb, 0)
                if cnt >= 2:
                    continue
                seen_rows[rb] = cnt + 1
                tx = min(shape.tx_max, max(shape.tx_min, float(gx_s[c]) * res - shape.minx))
                ty = min(shape.ty_max, max(shape.ty_min, float(gy_s[r]) * res - shape.miny))
                batch.append((tx, ty))
                if len(batch) >= max_per_strip:
                    break
            if batch:
                yield batch

    def sample_free_world_points(self, rng: random.Random, k: int) -> list[tuple[float, float]]:
        """Sample up to k unoccupied raster cell centers in world coordinates."""
        fy, fx = np.nonzero(self.occ == 0)
        n_free = len(fy)
        if n_free == 0:
            return []
        res = self.res
        count = min(k, n_free)
        pts: list[tuple[float, float]] = []
        for _ in range(count):
            idx = rng.randrange(n_free)
            pts.append(((float(fx[idx]) + 0.5) * res, (float(fy[idx]) + 0.5) * res))
        return pts

    def collides_any(
        self,
        shape: OrientedShape,
        tx: float,
        ty: float,
        exclude: int = -1,
        cand_buf: Polygon | None = None,
        cand_exact: Polygon | None = None,
    ) -> bool:
        if tx < shape.tx_min or tx > shape.tx_max or ty < shape.ty_min or ty > shape.ty_max:
            return True
        x0, y0, x1, y1 = shape.minx + tx, shape.miny + ty, shape.maxx + tx, shape.maxy + ty
        cands = self.query_bbox(x0, y0, x1, y1, exclude=exclude)
        if not cands:
            return False
        if not shape.is_circle:
            if cand_buf is None:
                cand_buf = make_world_buf(shape, tx, ty)
            if self.has_circles and cand_exact is None:
                cand_exact = make_world_exact(shape, tx, ty)
        for j in cands:
            other = self.items[j]
            if shapes_collide(
                shape,
                tx,
                ty,
                other.shape,
                other.tx,
                other.ty,
                exact_a=cand_exact,
                buf_a=cand_buf,
                exact_b=other.world_exact,
                buf_b=other.world_buf,
            ):
                return True
        return False

    def exact_overlap_for_pose(
        self,
        shape: OrientedShape,
        tx: float,
        ty: float,
        exclude: int,
        weights: dict[tuple[int, int], float] | None = None,
    ) -> tuple[float, float]:
        """Return (weighted_overlap, unweighted_overlap) for a candidate pose."""
        if tx < shape.tx_min or tx > shape.tx_max or ty < shape.ty_min or ty > shape.ty_max:
            return (1e12, 1e12)
        x0, y0, x1, y1 = shape.minx + tx, shape.miny + ty, shape.maxx + tx, shape.maxy + ty
        cands = self.query_bbox(x0, y0, x1, y1, exclude=exclude)
        if not cands:
            return (0.0, 0.0)
        cand_buf = None if shape.is_circle else make_world_buf(shape, tx, ty)
        cand_exact = make_world_exact(shape, tx, ty) if (self.has_circles and not shape.is_circle) else None
        w_sum = 0.0
        u_sum = 0.0
        for j in cands:
            other = self.items[j]
            ov = pair_overlap_loss(
                shape,
                tx,
                ty,
                other.shape,
                other.tx,
                other.ty,
                exact_a=cand_exact,
                buf_a=cand_buf,
                exact_b=other.world_exact,
                buf_b=other.world_buf,
            )
            if ov > 0.0:
                u_sum += ov
                w = 1.0
                if weights is not None and exclude >= 0:
                    key = (exclude, j) if exclude < j else (j, exclude)
                    w = weights.get(key, 1.0)
                w_sum += w * ov
        return (w_sum, u_sum)

    def batch_surrogate_cost(
        self,
        shape: OrientedShape,
        cand_tx: np.ndarray,
        cand_ty: np.ndarray,
        exclude: int = -1,
        weights: dict[tuple[int, int], float] | None = None,
    ) -> np.ndarray:
        """Vectorized weighted surrogate overlap score for M candidate (tx, ty) pairs."""
        m = len(cand_tx)
        if m == 0:
            return np.empty(0, dtype=np.float64)
        bx0 = float(np.min(cand_tx)) + shape.minx
        by0 = float(np.min(cand_ty)) + shape.miny
        bx1 = float(np.max(cand_tx)) + shape.maxx
        by1 = float(np.max(cand_ty)) + shape.maxy
        nearby = self.query_bbox(bx0, by0, bx1, by1, exclude=exclude)
        if not nearby:
            return np.zeros(m, dtype=np.float64)

        env_xy = np.vstack([self.items[j].world_surr_xy for j in nearby])
        env_r = np.concatenate([self.items[j].shape.surr_r for j in nearby])
        if weights is not None and exclude >= 0:
            env_w = np.concatenate(
                [
                    np.full(
                        len(self.items[j].shape.surr_r),
                        weights.get((exclude, j) if exclude < j else (j, exclude), 1.0),
                        dtype=np.float64,
                    )
                    for j in nearby
                ]
            )
        else:
            env_w = None

        cand_xy = np.stack([cand_tx, cand_ty], axis=1)[:, None, :] + shape.surr_xy[None, :, :]
        diff = cand_xy[:, :, None, :] - env_xy[None, None, :, :]
        d2 = (diff * diff).sum(axis=-1)
        rsum = shape.surr_r[None, :, None] + env_r[None, None, :]
        ov = np.maximum(0.0, rsum - np.sqrt(np.maximum(d2, 1e-12)))
        pen = ov * ov
        if env_w is not None:
            pen = pen * env_w[None, None, :]
        return pen.sum(axis=(1, 2))

    def to_poses(self) -> list[Pose]:
        return [Pose(it.set_id, it.shape.piece_id, it.tx, it.ty, it.shape.angle) for it in self.items]

    def verify_exact(self, instance: Instance) -> tuple[bool, int]:
        """Run the project's independent checker on exported placements."""
        poses = self.to_poses()
        report = validate(instance, export(instance, poses))
        return bool(report["valid"]), int(report["n"])
