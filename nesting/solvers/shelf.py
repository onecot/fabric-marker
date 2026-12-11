"""First-fit decreasing height on axis-aligned bounding boxes."""

import math
from time import monotonic

from nesting.model import Pose, rotate

GAP = 1.001
DEFAULT_ANGLE = 0.0
PARAMETERS = {"gap_mm": GAP, "default_angle_deg": DEFAULT_ANGLE, "ordering": "decreasing AABB height"}


def ordered_boxes(instance, angles):
    boxes = []
    for piece in instance.pieces.values():
        angle = angles.get(piece.id, DEFAULT_ANGLE)
        if piece.radius is None:
            xs, ys = zip(*rotate(piece.vertices, angle))
            left, bottom = min(xs), min(ys)
            width, height = max(xs) - left, max(ys) - bottom
        else:
            left = bottom = -piece.radius
            width = height = 2 * piece.radius
        boxes.append((height, width, piece.id, left, bottom, angle))
    boxes.sort(reverse=True)
    return boxes


def solve(instance, *, seed, deadline, angles):
    """Return the best complete trial. This deterministic strategy does not use seed."""
    boxes = ordered_boxes(instance, angles)
    box_area = math.fsum(h * w * instance.pieces[name].quantity for h, w, name, *_ in boxes)
    upper = math.floor(instance.fabric_area / box_area)

    def trial(n):
        shelves = []  # (bottom y, first unused x), from tallest to shortest shelf
        next_y = 0.0
        poses = []
        for height, width, name, left, bottom, angle in boxes:
            if width > instance.length:
                return None
            for kit in range(1, n + 1):
                for _ in range(instance.pieces[name].quantity):
                    if monotonic() >= deadline:
                        return None
                    for index, (y, x) in enumerate(shelves):
                        if x + width <= instance.length:
                            break
                    else:
                        y, x = next_y, 0.0
                        if y + height > instance.width:
                            return None
                        index = len(shelves)
                        shelves.append((y, x))
                        next_y = y + height + GAP
                    shelves[index] = (y, x + width + GAP)
                    poses.append(Pose(kit, name, x - left, y - bottom, angle))
        return poses

    # Grow from one kit so the deadline always leaves a completed fallback.
    best = []
    lower, target = 0, min(1, upper)
    growing = True
    while lower < upper and monotonic() < deadline:
        candidate = trial(target)
        if candidate is None:
            upper = target - 1
            growing = False
        else:
            lower, best = target, candidate
        if lower < upper:
            target = min(upper, 2 * lower) if growing else (lower + upper + 1) // 2
    return best
