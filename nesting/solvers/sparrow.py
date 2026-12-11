"""Use Sparrow to fit complete kits, keeping the best validated layout."""

import json
import subprocess
import sys
from collections import Counter
from importlib.util import find_spec
from pathlib import Path
from time import monotonic

from nesting.model import Pose, export

from . import blf

GAP = 1.1  # Margin for native single-precision geometry before the exact output check.
SHORT_ATTEMPTS = (3, 12)
RESERVE = 2
PARAMETERS = {
    "fallback": "blf",
    "blf_parameters": blf.PARAMETERS,
    "target_extra_kits": 1,
    "rotation": "free unless pinned by piece ID",
    "min_items_separation_mm": GAP,
    "num_workers": 1,
    "short_attempts_s": SHORT_ATTEMPTS,
    "last_attempt": "remaining budget",
    "export_reserve_s": RESERVE,
    "circle_policy": "return BLF",
}

AUTO_PARAMETERS = {
    **PARAMETERS,
    "target_extra_kits": "increment by one after each validated improvement",
}


def checked_candidate(instance, target, solution, attempt=None):
    from nesting.checker import timed_validate

    if solution["width"] > instance.length:
        return None, "strip_too_long"
    counts = Counter()
    poses = []
    for name, x, y, angle in solution["placements"]:
        piece = instance.pieces[name]
        kit = counts[name] // piece.quantity + 1
        poses.append(Pose(kit, name, x, y, angle))
        counts[name] += 1
    report, seconds = timed_validate(instance, export(instance, poses))
    if attempt is not None:
        attempt["checker_seconds"] = seconds
    if not report["valid"]:
        return None, report["errors"][0]["message"]
    if report["n"] != target:
        return None, "incomplete_target"
    return poses, "accepted"


def solve(instance, *, seed, deadline, angles, diagnostic=None):
    return _search(instance, seed, deadline, angles, diagnostic, repeat=False)


def solve_auto(instance, *, seed, deadline, angles, diagnostic=None):
    return _search(instance, seed, deadline, angles, diagnostic, repeat=True)


def _search(instance, seed, deadline, angles, diagnostic, repeat):
    started = monotonic()
    best = blf.solve(instance, seed=seed, deadline=deadline, angles=angles)
    blf_seconds = monotonic() - started
    n = len({pose.set_id for pose in best})
    log = diagnostic if diagnostic is not None else {}
    log.update(blf_n=n, blf_seconds=blf_seconds, target=n + 1, attempts=[], best_n=n,
               best_elapsed_s=blf_seconds)
    if any(p.radius is not None for p in instance.pieces.values()):
        log["outcome"] = "circle_fallback"
        return best

    upper = instance.upper_bound
    while n < upper:
        if find_spec("spyrrow") is None:
            raise ValueError("Sparrow requires the optional dependency: uv sync --locked --extra sparrow")
        log["target"] = n + 1
        poses = _try_target(instance, n + 1, seed, deadline, angles, log)
        if poses is None:
            return best
        n += 1
        best = poses
        log.update(best_n=n, best_elapsed_s=monotonic() - started)
        log["attempts"][-1]["accepted_elapsed_s"] = log["best_elapsed_s"]
        if not repeat:
            return best
    log["outcome"] = "area_bound"
    return best


def _try_target(instance, target, seed, deadline, angles, log):
    items = [
        {"id": p.id, "shape": p.vertices, "demand": target * p.quantity,
         "allowed_orientations": [angles[p.id]] if p.id in angles else None}
        for p in instance.pieces.values()
    ]
    log["outcome"] = "budget_exhausted"
    for cap in (*SHORT_ATTEMPTS, None):
        remaining = deadline - monotonic() - RESERVE
        # Leave headroom for native initialization and shutdown on the final attempt.
        budget = int(remaining - 1)
        if budget < 1:
            break
        budget = min(budget, cap) if cap is not None else budget
        config = {"num_workers": 1, "seed": seed % (1 << 64), "min_items_separation": GAP,
                  "total_computation_time": budget}
        attempt = {"target": target, "budget_s": budget, "checker_seconds": None}
        log["attempts"].append(attempt)
        start = monotonic()
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "nesting.solvers.sparrow_worker"],
                cwd=Path(__file__).resolve().parents[2],
                input=json.dumps({"height": instance.width, "items": items, "config": config}),
                timeout=remaining, capture_output=True, text=True,
            )
        except subprocess.TimeoutExpired:
            attempt["result"] = "worker_timeout"
            log["outcome"] = "worker_timeout"
            break
        finally:
            attempt["seconds"] = monotonic() - start
        if proc.returncode:
            attempt["detail"] = proc.stderr.strip()[-2000:]
            attempt["result"] = log["outcome"] = "worker_error"
            break
        try:
            solution = json.loads(proc.stdout)
            attempt["strip_length_mm"] = solution["width"]
            poses, reason = checked_candidate(instance, target, solution, attempt)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            attempt["detail"] = str(exc)
            attempt["result"] = log["outcome"] = "invalid_worker_output"
            break
        attempt["result"] = log["outcome"] = reason
        if poses is not None:
            return poses
    return None
