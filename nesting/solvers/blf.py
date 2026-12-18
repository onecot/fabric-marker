"""Try one extra kit using bottom-left placement at sampled outline contacts."""

from dataclasses import dataclass
from time import monotonic
from typing import TYPE_CHECKING

from nesting.model import Pose, rotate

from . import shelf

if TYPE_CHECKING:
    from numpy.typing import NDArray

GAP = shelf.GAP
MIN_GAP = 1.0005
LANDMARKS = 8
BATCH_SIZE = 64
MAX_CANDIDATES = 500_000
PARAMETERS = {
    **shelf.PARAMETERS,
    "target_extra_kits": 1,
    "outline_landmarks": LANDMARKS,
    "predicate_batch_size": BATCH_SIZE,
    "checked_gap_mm": MIN_GAP,
    "max_candidate_points": MAX_CANDIDATES,
    "placement_order": "lowest y, then lowest x",
    "identical_copies": "nondecreasing position",
    "fallback": "shelf",
}


@dataclass
class Template:
    name: str
    angle: float
    width: float
    height: float
    left: float
    bottom: float
    radius: int
    vertices: "NDArray | None"
    landmarks: "NDArray"
    probes: "NDArray"


def template_for(piece, bounds):
    import numpy as np
    from shapely import Polygon, contains_xy

    height, width, name, left, bottom, orientation = bounds
    if piece.radius is not None:
        center = piece.radius
        landmarks = np.array([(center, 0), (0, center), (width, center), (center, height)])
        return Template(
            name, orientation, width, height, left, bottom, center,
            None, landmarks, np.array([(center, center)]),
        )

    vertices = np.asarray(rotate(piece.vertices, orientation)) - (left, bottom)
    geometry = Polygon(vertices)
    # Prefer pronounced corners, but keep each axis extremum for wall/edge alignment.
    outline = np.asarray(geometry.simplify(1.0, preserve_topology=True).exterior.coords[:-1])
    indices = np.linspace(0, len(outline), min(LANDMARKS, len(outline)), endpoint=False, dtype=int)
    x, y = vertices.T
    extrema = vertices[[x.argmin(), y.argmin(), x.argmax(), y.argmax()]]
    landmarks = np.unique(np.vstack((outline[indices], extrema)), axis=0)
    representative = geometry.representative_point()
    probes = np.array([
        (representative.x, representative.y), (width / 2, height / 2),
        (width / 4, height / 2), (3 * width / 4, height / 2),
    ])
    probes = probes[contains_xy(geometry, probes[:, 0], probes[:, 1])]
    return Template(name, orientation, width, height, left, bottom, 0, vertices, landmarks, probes)


def contact_offsets(fixed, moving):
    import numpy as np

    # Sample vertex contacts and move a safety gap along either axis or the
    # inward corner diagonal. Actual collision checks decide which survive.
    contacts = fixed.landmarks[:, None, :] - moving.landmarks[None, :, :]
    shifts = [(GAP, 0), (-GAP, 0), (0, GAP), (0, -GAP), (GAP, GAP)]
    offsets = (contacts[:, :, None, :] + shifts).reshape(-1, 2)
    right, top = fixed.width + GAP, fixed.height + GAP
    return np.unique(np.vstack((offsets, (right, 0), (0, top), (right, top))), axis=0)


class Layout:
    def __init__(self, instance):
        self.length = instance.length
        self.width = instance.width
        self.poses = []
        self.positions = {}
        self.geometries = []
        self.bounds = []
        self.radii = []
        self.polygons = []

    def candidates(self, moving, contacts, lower_bound):
        import numpy as np

        right, top = self.length - moving.width, self.width - moving.height
        count = 4 + sum(
            len(positions) * (len(contacts[name]) + 1) for name, positions in self.positions.items()
        )
        if min(right, top) < 0 or count > MAX_CANDIDATES:
            return np.empty((0, 2))
        batches = [np.array([(0, 0), (right, 0), (0, top), (right, top)])]
        for name, positions in self.positions.items():
            origins = np.asarray(positions)
            offsets = contacts[name]
            candidates = (origins[:, None, :] + offsets[None, :, :]).reshape(-1, 2)
            batches.append(candidates)
            # Include alignments against the axes along the fabric boundary.
            batches.append(np.column_stack((np.zeros(len(origins)), origins[:, 1] + offsets[:, 1].max())))

        points = np.vstack(batches)
        x, y = points.T
        mask = (x >= 0) & (y >= 0) & (x <= right) & (y <= top)
        if lower_bound is not None:
            px, py = lower_bound
            mask &= (y > py) | ((y == py) & (x > px))
        points = points[mask]
        ordered = points[np.lexsort((points[:, 0], points[:, 1]))]
        if not len(ordered):
            return ordered
        return ordered[np.r_[True, np.any(np.diff(ordered, axis=0) != 0, axis=1)]]

    def place(self, moving, contacts, lower_bound, deadline):
        import numpy as np
        from shapely import MultiPolygon, STRtree, box, dwithin, intersects_xy, points, polygons, prepare

        candidates = self.candidates(moving, contacts, lower_bound)
        if not len(candidates):
            return None
        tree = STRtree(self.bounds)
        geometries = np.asarray(self.geometries, dtype=object)
        radii = np.asarray(self.radii)
        # A probe inside an already placed polygon proves overlap. Unrejected
        # candidates still undergo the full polygon/circle distance predicate.
        occupied = MultiPolygon(self.polygons)
        if self.polygons:
            prepare(occupied)
        for start in range(0, len(candidates), BATCH_SIZE):
            if monotonic() >= deadline:
                return None
            chunk = candidates[start:start + BATCH_SIZE]
            for probe in moving.probes:
                x, y = (chunk + probe).T
                chunk = chunk[~intersects_xy(occupied, x, y)]
            if not len(chunk):
                continue
            x, y = chunk.T
            expanded = box(x - GAP, y - GAP, x + moving.width + GAP, y + moving.height + GAP)
            near, fixed = tree.query(expanded)
            shapes = (
                points(chunk + moving.radius) if moving.radius
                else polygons(moving.vertices + chunk[:, None, :])
            )
            bad = np.zeros(len(chunk), dtype=bool)
            min_distances = MIN_GAP + moving.radius + radii[fixed]
            collides = dwithin(shapes[near], geometries[fixed], min_distances)
            bad[near[collides]] = True
            free = np.flatnonzero(~bad)
            if len(free):
                choice = free[0]
                return chunk[choice], shapes[choice]
        return None

    def add(self, moving, kit, position, geometry):
        from shapely import box

        x, y = map(float, position)
        self.positions.setdefault(moving.name, []).append((x, y))
        self.geometries.append(geometry)
        self.radii.append(moving.radius)
        self.bounds.append(box(x, y, x + moving.width, y + moving.height))
        if not moving.radius:
            self.polygons.append(geometry)
        self.poses.append(Pose(kit, moving.name, x - moving.left, y - moving.bottom, moving.angle))


def solve(instance, *, seed, deadline, angles, on_layout=None):
    fallback = shelf.solve(instance, seed=seed, deadline=deadline, angles=angles)
    target = len({pose.set_id for pose in fallback}) + 1
    if on_layout:
        on_layout("shelf", target - 1, fallback)
    if target > instance.upper_bound or monotonic() >= deadline:
        return fallback

    preview_counts = set()
    if on_layout:
        count = target * sum(piece.quantity for piece in instance.pieces.values())
        preview_counts = {max(1, count // 3), max(1, 2 * count // 3)}
    layout = Layout(instance)
    earlier = []
    for bounds in shelf.ordered_boxes(instance, angles):
        name = bounds[2]
        piece = instance.pieces[name]
        moving = template_for(piece, bounds)
        earlier.append(moving)
        offsets = {shape.name: contact_offsets(shape, moving) for shape in earlier}
        previous = None
        for kit in range(1, target + 1):
            for _ in range(piece.quantity):
                if monotonic() >= deadline:
                    return fallback
                found = layout.place(moving, offsets, previous, deadline)
                if found is None:
                    return fallback
                previous, geometry = found
                layout.add(moving, kit, previous, geometry)
                if on_layout and len(layout.poses) in preview_counts:
                    on_layout("blf_trial", target, layout.poses.copy())
    return layout.poses if monotonic() < deadline else fallback
