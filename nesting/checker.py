"""Validate submitted JSON against original geometry, separately from all solvers."""

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from time import perf_counter

from shapely import Point, Polygon, STRtree, box

from .model import point

EPS = 1e-6


def fit_polygon(source, submitted):
    if not isinstance(submitted, list) or len(submitted) != len(source):
        raise ValueError("vertex count differs from original")
    target = list(map(point, submitted))

    # Least-squares orientation-preserving fit to corresponding vertices.
    def centered(points):
        cx, cy = (math.fsum(axis) / len(points) for axis in zip(*points))
        return [(x - cx, y - cy) for x, y in points], cx, cy

    a, _, _ = centered(source)
    b, tx, ty = centered(target)
    pairs = list(zip(a, b))
    dot = math.fsum(x * u + y * v for (x, y), (u, v) in pairs)
    cross = math.fsum(x * v - y * u for (x, y), (u, v) in pairs)
    theta = math.atan2(cross, dot)
    c, s = math.cos(theta), math.sin(theta)
    fitted = [(tx + c * x - s * y, ty + s * x + c * y) for x, y in a]
    if any(math.dist(p, q) > EPS for p, q in zip(fitted, target)):
        raise ValueError("vertices do not match a rigid rotation and translation in original order")
    return Polygon(fitted)


@dataclass
class Placed:
    index: int
    geometry: Point | Polygon
    radius: float

    @property
    def bounds(self):
        x, y, u, v = self.geometry.bounds
        return x - self.radius, y - self.radius, u + self.radius, v + self.radius


def validate(instance, output):
    errors = []
    rows = output.get("placements") if isinstance(output, dict) else None
    if not isinstance(rows, list):
        rows = []
        errors.append({"message": "expected a placements array", "placements": []})

    def error(message, indices):
        errors.append(
            {
                "message": message,
                "placements": list(indices),
                "pieces": [
                    {"set_id": rows[i].get("set_id"), "piece_id": rows[i].get("piece_id")}
                    for i in indices
                    if isinstance(rows[i], dict)
                ],
            }
        )

    counts = defaultdict(Counter)
    members = defaultdict(list)
    shapes = []
    # A few ulps cover cancellation at the exact threshold in fitted coordinates.
    roundoff = 8 * math.ulp(float(max(instance.length, instance.width)))
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            error("expected a placement object", [i])
            continue
        kit, name = row.get("set_id"), row.get("piece_id")
        if (
            type(kit) is not int
            or kit < 0
            or not isinstance(name, str)
            or name not in instance.pieces
        ):
            error("invalid set_id or unknown piece_id", [i])
            continue
        counts[kit][name] += 1
        members[kit].append(i)
        piece = instance.pieces[name]
        try:
            if piece.radius is None:
                if "center" in row:
                    raise ValueError("polygon requires vertices only")
                geometry = fit_polygon(piece.vertices, row.get("vertices"))
            else:
                if "vertices" in row:
                    raise ValueError("circle requires center only")
                geometry = Point(point(row.get("center")))
        except (ValueError, OverflowError) as exc:
            error(str(exc), [i])
            continue
        shape = Placed(i, geometry, piece.radius or 0)
        x, y, u, v = shape.bounds
        if (
            x < -EPS - roundoff
            or y < -EPS - roundoff
            or u > instance.length + EPS + roundoff
            or v > instance.width + EPS + roundoff
        ):
            error("outside fabric", [i])
        shapes.append(shape)

    for kit, count in counts.items():
        for name, piece in instance.pieces.items():
            if count[name] != piece.quantity:
                error(
                    f"set {kit}: {name} count {count[name]}, expected {piece.quantity}",
                    members[kit],
                )

    # Index full bounding boxes, including circle extents. Exact predicate below
    # uses filled polygons or exact centers and radii (also detects containment).
    tree = STRtree([box(*p.bounds) for p in shapes])
    for i, a in enumerate(shapes):
        x, y, u, v = a.bounds
        for j in tree.query(box(x - 1, y - 1, u + 1, v + 1)):
            if j <= i:
                continue
            b = shapes[j]
            gap = a.geometry.distance(b.geometry) - a.radius - b.radius
            if gap < 1 - EPS - roundoff:
                error(f"gap {gap:.12g} mm below minimum", [a.index, b.index])

    n = 0 if errors else len(counts)
    used = n * instance.kit_area
    return {
        "valid": not errors,
        "n": n,
        "WA": instance.fabric_area - used,
        "util": used / instance.fabric_area,
        "errors": errors,
    }


def timed_validate(instance, output):
    """Measure only validation of the already decoded solution."""
    start = perf_counter()
    report = validate(instance, output)
    return report, perf_counter() - start
