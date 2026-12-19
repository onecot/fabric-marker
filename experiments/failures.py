"""Review score losses in a completed, all-valid, polygon-only Azure train batch."""

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np
import shapely as sh

from experiments import bench
from experiments.azure_plan import SOLVERS
from experiments.comparison import comparison, run_paths, suite_at
from nesting.checker import validate
from nesting.model import parse_instance, read_json

# Deliberately ignore the required 1 mm gap. Allow additional room for roundoff
# at fabric edges and differences between submitted and fitted polygons.
MARGIN = 0.01


def required_disk(instance):
    """A disk contained in one mandatory piece, independent of its rotation."""
    candidates = []
    for name, piece in instance.pieces.items():
        poly = sh.Polygon(piece.vertices)
        center = sh.get_point(sh.maximum_inscribed_circle(poly, tolerance=0.1), 0)
        if not poly.contains(center):
            raise ValueError(f"Invalid interior point for {name}")
        candidates.append((center.distance(poly.boundary), name))
    return max(candidates)


def free_disk(length, width, polygons):
    """Bound the largest disk in the saved layout, keeping every existing part fixed."""
    tree = sh.STRtree(polygons)
    x, y = np.array([length / 2]), np.array([width / 2])
    dx, dy = length / 2, width / 2
    radius = cx = cy = 0.0
    while True:
        # Clearance is 1-Lipschitz. Even at a corner it cannot improve over
        # the cell center by more than the half diagonal.
        clearance = np.minimum.reduce([x, length - x, y, width - y])
        indices, distances = tree.query_nearest(sh.points(x, y), return_distance=True, all_matches=False)
        clearance[indices[0]] = np.minimum(clearance[indices[0]], distances)
        i = clearance.argmax()
        if clearance[i] > radius:
            radius, cx, cy = float(clearance[i]), float(x[i]), float(y[i])
        bounds = clearance + math.hypot(dx, dy)
        upper = max(radius, float(bounds.max()))
        if upper - radius <= 1:
            return radius, upper, cx, cy
        # Only cells whose upper bound could beat the current disk need splitting.
        x, y = x[bounds > radius], y[bounds > radius]
        if dx >= dy:
            dx /= 2
            x, y = np.r_[x - dx, x + dx], np.tile(y, 2)
        else:
            dy /= 2
            x, y = np.tile(x, 2), np.r_[y - dy, y + dy]


def stage(trace, name):
    return next((s["n"] for s in trace["initial_steps"] if s["stage"] == name), 0)


def first_pass(traces, n, solvers=SOLVERS):
    """Earliest stage at which any rival exceeded this solver's final kit count."""
    for phase, counts in (
        ("1A", [stage(t, "1A") for t in traces]),
        ("1B", [t["initial_n"] for t in traces]),
        ("Xếp lại", [stage(t, "local") for t in traces]),
        ("Sparrow", [t["best_n"] if not any(
            a["target"] == n + 1 and a.get("repair", {}).get("result") == "accepted"
            for a in t["attempts"]) else n for t in traces]),
        ("Sửa cục bộ", [t["best_n"] for t in traces]),
    ):
        rivals = [s for s, count in zip(solvers, counts, strict=True) if count > n]
        if rivals:
            return phase, " + ".join(rivals)
    raise ValueError("Expected a losing score")


def diagnose(traces, index, instance, polygons, disk, solvers=SOLVERS):
    trace = traces[index]
    n = trace["best_n"]
    maximum = max(t["best_n"] for t in traces)
    phase, rivals = first_pass(traces, n, solvers)
    attempts = [a for a in trace["attempts"] if a["target"] == n + 1]
    last = attempts[-1] if attempts else {}
    reason = trace["outcome"]
    if reason == "strip_too_long":
        reason = "span" if "actual_span_x_mm" in last or "occupied_length_mm" in last else "strip_filter"
    radius, upper, x, y = free_disk(instance.length, instance.width, polygons)
    required, piece = disk
    return dict(
        missing=maximum - n, extra_wa_m2=round((maximum - n) * instance.kit_area / 1e6, 8),
        first_pass=phase, passed_by=rivals, stop=reason, exit_phase=last.get("exit_phase", ""),
        next_target=n + 1, native_tries=len(attempts),
        native_seconds=round(sum(a["seconds"] for a in attempts), 3),
        repair=last.get("repair", {}).get("result", ""), repair_seconds=last.get("repair", {}).get("seconds"),
        strip_mm=last.get("strip_length_mm"), span_x_mm=last.get("actual_span_x_mm", last.get("occupied_length_mm")),
        span_y_mm=last.get("actual_span_y_mm"), piece=piece, required_r_mm=round(required, 4),
        free_r_mm=round(radius, 4), free_upper_mm=round(upper, 4),
        disk_x_mm=round(x, 4), disk_y_mm=round(y, 4), must_move=upper + MARGIN < required,
    )


def compact(instance, placements):
    """Store one outline per piece and rigid poses for a small offline preview."""
    outlines = []
    anchors = {}
    for name, piece in instance.pieces.items():
        x, y = piece.vertices[0]
        points = [(u - x, v - y) for u, v in piece.vertices]
        far = max(range(len(points)), key=lambda i: math.hypot(*points[i]))
        a, b = points[far]
        anchors[name] = len(outlines), far, math.atan2(b, a)
        outlines.append([name, points])

    def pose(row):
        index, far, angle = anchors[row["piece_id"]]
        x, y = row["vertices"][0]
        u, v = row["vertices"][far]
        return [index, round(x, 4), round(y, 4), round(math.atan2(v - y, u - x) - angle, 8)]

    return outlines, [[pose(p) for p in layout] for layout in placements]


def analyze(batch, reference=None):
    # Recompute from CSVs, manifests and traces.
    root = batch / "merged"
    data = comparison(root, reference)
    solvers = [row["solver"] for row in data["solvers"]]
    paths = run_paths(root, solvers, reference)
    if any(s["ok"] != data["count"] for s in data["solvers"]):
        raise ValueError("Review invalid results and timeouts before comparing layouts")
    summary, losses, views = [], [], []
    for case in data["cases"]:
        source = Path(case["input"])
        traces = [read_json(path / "attempts" / source.name) for path in paths]
        scores = case["scores"]
        maximum = max(r["n"] for r in scores)
        result = dict(id=case["id"], upper=case["upper"])
        for solver, score, trace in zip(solvers, scores, traces, strict=True):
            for key, value in dict(n=score["n"], wa_mm2=score["wa"], seconds=round(score["seconds"], 4),
                                   best_s=round(score["best"], 4), n_1a=stage(trace, "1A"),
                                   n_1b=trace["initial_n"], outcome=trace["outcome"]).items():
                result[f"{solver}_{key}"] = value
        summary.append(result)
        if all(r["n"] == maximum for r in scores):
            continue

        instance = parse_instance(read_json(bench.ROOT / source))
        if any(p.radius is not None for p in instance.pieces.values()):
            raise ValueError(f"Expected polygon-only train input: {source}")
        disk = required_disk(instance)
        layouts, details = [], []
        for i, (solver, score, trace) in enumerate(zip(solvers, scores, traces, strict=True)):
            output = read_json(paths[i] / "placements" / source.name)
            checked = validate(instance, output)
            if not checked["valid"] or checked["n"] != score["n"]:
                raise ValueError(f"Placement mismatch: {solver} {source}")
            placements = output["placements"]
            layouts.append(placements)
            detail = dict(n=score["n"], pct=score["pct"], seconds=score["seconds"], best=score["best"],
                          a=stage(trace, "1A"), b=trace["initial_n"], local=stage(trace, "local"))
            if score["n"] < maximum:
                polygons = [sh.Polygon(p["vertices"]) for p in placements]
                loss = diagnose(traces, i, instance, polygons, disk, solvers)
                losses.append(dict(id=case["id"], solver=solver, n=score["n"], best_n=maximum, **loss))
                detail["loss"] = loss
            details.append(detail)
        outlines, poses = compact(instance, layouts)
        views.append(dict(id=case["id"], upper=case["upper"], length=instance.length, width=instance.width,
                          scores=details, shapes=outlines, layouts=poses))
    return summary, sorted(losses, key=lambda x: -x["extra_wa_m2"]), views


def build(batch, reference=None):
    summary, losses, views = analyze(batch, reference)
    if not losses:
        raise ValueError("All solvers tie on every input")
    prefix = "reference-" if reference else ""
    for name, rows in [(prefix+"train.csv", summary), (prefix+"losses.csv", losses)]:
        with (batch / name).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    template = Path(__file__).with_name("failures.html").read_text(encoding="utf-8")
    solvers = list(suite_at(batch / "merged"))
    if reference:
        solvers.append(read_json(reference / "run.json")["solver"])
    payload = json.dumps(dict(solvers=solvers, cases=views), ensure_ascii=False, separators=(",", ":"),
                         allow_nan=False).replace("<", "\\u003c")
    (batch / (prefix+"failures.html")).write_text(template.replace("CASE_DATA", payload, 1), encoding="utf-8")
    print(f"{len(summary)} inputs, {len(views)} different scores, {len(losses)} losses")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("batch", type=Path)
    cli.add_argument("--reference", type=Path, help="include the saved control from the same split")
    args = cli.parse_args()
    build(args.batch, args.reference)
