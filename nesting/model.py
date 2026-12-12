"""JSON input and the rigid poses produced by solvers (millimetres, degrees)."""

import json
import math
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

Point = tuple[float, float]


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def point(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2 or not all(map(number, value)):
        raise ValueError("expected a pair of finite coordinates")
    return tuple(value)


@dataclass(frozen=True)
class Piece:
    id: str
    quantity: int
    vertices: tuple[Point, ...]
    radius: int | None

    @property
    def area(self):
        if self.radius is not None:
            return math.pi * self.radius**2
        ox, oy = self.vertices[0]
        return (
            abs(
                math.fsum(
                    (x - ox) * (v - oy) - (u - ox) * (y - oy)
                    for (x, y), (u, v) in zip(self.vertices, self.vertices[1:] + self.vertices[:1])
                )
            )
            / 2
        )


@dataclass(frozen=True)
class Instance:
    length: int
    width: int
    pieces: dict[str, Piece]

    @property
    def fabric_area(self):
        return self.length * self.width

    @property
    def kit_area(self):
        return math.fsum(p.area * p.quantity for p in self.pieces.values())

    @property
    def upper_bound(self):
        return math.floor(self.fabric_area / self.kit_area)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parse_instance(data):
    length, width = data["L"], data["W"]
    if not all(type(v) is int and v > 0 for v in (length, width)):
        raise ValueError("L and W must be positive integers")
    pieces = {}
    for raw in data["pieces"]:
        name, quantity = raw["id"], raw["quantity"]
        if (
            not isinstance(name, str)
            or name in pieces
            or type(quantity) is not int
            or quantity <= 0
        ):
            raise ValueError(f"Invalid or repeated piece definition: {name!r}")
        if ("vertices" in raw) == ("radius" in raw):
            raise ValueError(f"{name}: expected exactly one of vertices and radius")
        radius = raw.get("radius")
        if "radius" in raw and (type(radius) is not int or radius < 1):
            raise ValueError(f"{name}: invalid radius")
        vertices = tuple(map(point, raw.get("vertices", ())))
        piece = Piece(name, quantity, vertices, radius)
        if radius is None and (not 3 <= len(vertices) <= 256 or piece.area <= 0):
            raise ValueError(f"{name}: invalid polygon")
        pieces[name] = piece
    if not pieces:
        raise ValueError("Instance must contain at least one piece type")
    return Instance(length, width, pieces)


def sync_directory(path):
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def write_json(path, value, *, durable=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, filename = tempfile.mkstemp(dir=path.parent)
    temp = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            f.write("\n")
            if durable:
                f.flush()
                os.fsync(f.fileno())
        os.replace(temp, path)
        if durable:
            sync_directory(path.parent)
    finally:
        temp.unlink(missing_ok=True)


@dataclass(frozen=True)
class Pose:
    set_id: int
    piece_id: str
    x: float
    y: float
    angle: float = 0.0


def rotate(vertices, angle):
    theta = math.radians(angle)
    c, s = math.cos(theta), math.sin(theta)
    return [(c * x - s * y, s * x + c * y) for x, y in vertices]


def export(instance, poses):
    placed = []
    for pose in poses:
        shape = instance.pieces[pose.piece_id]
        row = {"set_id": pose.set_id, "piece_id": pose.piece_id}
        if shape.radius is not None:
            row["center"] = [pose.x, pose.y]
        else:
            row["vertices"] = [
                [round(x + pose.x, 12), round(y + pose.y, 12)]
                for x, y in rotate(shape.vertices, pose.angle)
            ]
        placed.append(row)
    return {"placements": placed}
