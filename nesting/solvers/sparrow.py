"""Use Sparrow to fit complete kits, keeping the best validated layout."""

import json
import math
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
    "length_check": "occupied x span, translate all pieces together only if needed",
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

EARLY_EXIT_PARAMETERS = {
    **AUTO_PARAMETERS,
    "early_exit": "first feasible layout whose pieces fit the fabric length during exploration or compression",
    "poll_seconds": 0.01,
}

HYBRID_PARAMETERS = {
    **{k: v for k, v in EARLY_EXIT_PARAMETERS.items() if k != "blf_parameters"},
    "fallback": "sparrow-v2 stages 1A and 1B",
    "stage_1a_limit_s": 1.5,
    "stage_1ab_limit_s": 3.5,
    "circle_policy": "return V2 stage 1",
}


PROBE_SECONDS = SHORT_ATTEMPTS[0]
PROBE_WALL_SECONDS = PROBE_SECONDS + 3
NEXT_KIT_RESERVE = 16
BINARY_PARAMETERS = {
    **PARAMETERS,
    "target_extra_kits": "upper midpoint, then refine best + 1",
    "probe_worker_s": PROBE_SECONDS,
    "probe_wall_s": PROBE_WALL_SECONDS,
    "reserve_next_kit_s": NEXT_KIT_RESERVE,
}


def edge_tolerance(instance):
    # Keep the Shapely checker out of the short-lived native worker.
    from nesting.checker import EPS

    return EPS + 8 * math.ulp(float(max(instance.length, instance.width)))


def horizontal_fit(placements, shapes, length, tolerance):
    """Return occupied length and a common x shift, or None for a shift if too long."""
    left, right = math.inf, -math.inf
    for name, tx, _, angle in placements:
        theta = math.radians(angle)
        c, s = math.cos(theta), math.sin(theta)
        for x, y in shapes[name]:
            world_x = c * x - s * y + tx
            if world_x < left:
                left = world_x
            if world_x > right:
                right = world_x

    span = right - left
    if span > length + 2 * tolerance:
        return span, None
    if left >= -tolerance and right <= length + tolerance:
        return span, 0.0
    return span, (length - span) / 2 - left


def solution_poses(instance, solution, *, dx=0.0):
    counts = Counter()
    poses = []
    for name, x, y, angle in solution["placements"]:
        piece = instance.pieces[name]
        kit = counts[name] // piece.quantity + 1
        poses.append(Pose(kit, name, x + dx, y, angle))
        counts[name] += 1
    return poses


def checked_candidate(instance, target, solution, attempt=None, *, progress=None):
    from nesting.checker import timed_validate

    if not solution["placements"]:
        return None, "incomplete_target"
    shapes = {name: p.vertices for name, p in instance.pieces.items()}
    span, dx = horizontal_fit(solution["placements"], shapes, instance.length, edge_tolerance(instance))
    if attempt is not None:
        attempt.update(occupied_length_mm=span, x_shift_mm=dx)
    if dx is None:
        return None, "strip_too_long"
    if progress:
        progress.update(f"Checker target={target}")
    poses = solution_poses(instance, solution, dx=dx)
    report, seconds = timed_validate(instance, export(instance, poses))
    if attempt is not None:
        attempt["checker_seconds"] = seconds
    if not report["valid"]:
        return None, report["errors"][0]["message"]
    if report["n"] != target:
        return None, "incomplete_target"
    return poses, "accepted"


def solve(instance, *, seed, deadline, angles, diagnostic=None, num_workers=1, progress=None):
    return _search(instance, seed, deadline, angles, diagnostic, num_workers, progress, strategy="single")


def solve_auto(instance, *, seed, deadline, angles, diagnostic=None, num_workers=1, progress=None, on_layout=None):
    return _search(instance, seed, deadline, angles, diagnostic, num_workers, progress,
                   strategy="sequential", on_layout=on_layout)


def solve_auto_early_exit(instance, *, seed, deadline, angles, diagnostic=None, num_workers=1, progress=None):
    return _search(instance, seed, deadline, angles, diagnostic, num_workers, progress, strategy="early_exit")


def solve_hybrid(instance, *, seed, deadline, angles, diagnostic=None, num_workers=1, progress=None):
    return _search(instance, seed, deadline, angles, diagnostic, num_workers, progress, strategy="hybrid")


def solve_binary(instance, *, seed, deadline, angles, diagnostic=None, num_workers=1, progress=None):
    return _search(instance, seed, deadline, angles, diagnostic, num_workers, progress, strategy="binary")


def _search(instance, seed, deadline, angles, diagnostic, num_workers, progress, strategy, on_layout=None):
    started = monotonic()
    log = diagnostic if diagnostic is not None else {}
    if strategy == "hybrid":
        from .sparrow_v2 import stage_one

        steps = []
        n, best, _, _ = stage_one(instance, angles=angles, deadline=deadline, started=started,
                                  progress=progress, steps=steps)
        elapsed = monotonic() - started
        log.update(initial_steps=steps, initial_n=n, initial_seconds=elapsed)
        best_time = max((a["accepted_elapsed_s"] for step in steps for a in step["improvements"]),
                        default=elapsed)
        initial = "V2 stage 1"
    else:
        if progress:
            progress.update("BLF")
        best = blf.solve(instance, seed=seed, deadline=deadline, angles=angles, on_layout=on_layout)
        elapsed = best_time = monotonic() - started
        n = len({pose.set_id for pose in best})
        log.update(blf_n=n, blf_seconds=elapsed)
        if on_layout:
            on_layout("blf", n, best)
        initial = "BLF"
    if progress:
        progress.update(f"{initial} finished ({elapsed:.2f}s)", n)
    log.update(num_workers=num_workers, target=n + 1, attempts=[], best_n=n, best_elapsed_s=best_time)
    if any(p.radius is not None for p in instance.pieces.values()):
        log["outcome"] = "circle_fallback"
        return best

    upper = instance.upper_bound
    probe_high = upper
    probing = strategy == "binary"
    short_failures = set()
    while n < upper:
        if find_spec("spyrrow") is None:
            raise ValueError("Sparrow requires the optional dependency: uv sync --locked --extra sparrow")
        now = monotonic()
        if probe_high <= n + 1 or deadline - now < NEXT_KIT_RESERVE + RESERVE + PROBE_WALL_SECONDS:
            probing = False

        if probing:
            target = (n + probe_high + 1) // 2
            attempt_deadline = now + PROBE_WALL_SECONDS + RESERVE
            caps = (PROBE_SECONDS,)
        else:
            target = n + 1
            attempt_deadline = deadline
            caps = (*SHORT_ATTEMPTS, None)
            if target in short_failures:
                caps = caps[1:]

        log["target"] = target
        poses = _try_target(instance, target, seed, attempt_deadline, angles, log, caps,
                            num_workers, progress, on_layout, early_exit=strategy in ("early_exit", "hybrid"))
        if poses is None:
            if progress:
                progress.update(f"Sparrow target={target} {log['outcome']}")
            if probing and log["outcome"] not in ("worker_error", "invalid_worker_output"):
                # A short miss guides the next probe. The area bound stays intact.
                short_failures.add(target)
                probe_high = target - 1
                continue
            return best
        n = target
        best = poses
        if on_layout:
            on_layout("accepted", n, best)
        log.update(best_n=n, best_elapsed_s=monotonic() - started)
        log["attempts"][-1]["accepted_elapsed_s"] = log["best_elapsed_s"]
        if progress:
            progress.update(f"accepted target={n} checker={log['attempts'][-1]['checker_seconds']:.3f}s", n)
        if strategy == "single":
            return best
    log["outcome"] = "area_bound"
    return best


def run_native(request, timeout, progress, *, module="nesting.solvers.sparrow_worker"):
    with subprocess.Popen(
        [sys.executable, "-m", module], cwd=Path(__file__).resolve().parents[2],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as proc:
        try:
            if progress:
                progress.worker(proc.pid)
            stdout, stderr = proc.communicate(json.dumps(request), timeout=timeout)
        except BaseException:
            proc.kill()
            proc.communicate()
            raise
        finally:
            if progress:
                progress.worker(None)
        return subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)


def _try_target(instance, target, seed, deadline, angles, log, caps, num_workers, progress, on_layout, *, early_exit):
    items = [
        {"id": p.id, "shape": p.vertices, "demand": target * p.quantity,
         "allowed_orientations": [angles[p.id]] if p.id in angles else None}
        for p in instance.pieces.values()
    ]
    log["outcome"] = "budget_exhausted"
    for attempt_number, cap in enumerate(caps, 1):
        remaining = deadline - monotonic() - RESERVE
        # Leave headroom for native initialization and shutdown on the final attempt.
        budget = int(remaining - 1)
        if budget < 1:
            break
        budget = min(budget, cap) if cap is not None else budget
        config = {"num_workers": num_workers, "seed": seed % (1 << 64), "min_items_separation": GAP,
                  "total_computation_time": budget}
        attempt = {"target": target, "budget_s": budget, "checker_seconds": None}
        log["attempts"].append(attempt)
        start = monotonic()
        try:
            if progress:
                progress.update(f"Sparrow target={target} attempt={attempt_number} budget={budget}s")
            request = {"height": instance.width, "items": items, "config": config}
            if early_exit:
                request["stop_at_width"] = instance.length
                request["edge_tolerance"] = edge_tolerance(instance)
                request["poll_seconds"] = EARLY_EXIT_PARAMETERS["poll_seconds"]
            if on_layout:
                request["snapshots"] = True
                on_layout("fresh", target, [])
            proc = run_native(request, remaining, progress)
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
            if early_exit:
                attempt["exit_phase"] = solution.get("exit_phase", "final")
            if on_layout:
                for snap in solution.get("snapshots", ()):
                    on_layout(snap["stage"], target, solution_poses(instance, snap),
                              observed_at=snap["time"], strip_length=snap["width"])
            attempt["strip_length_mm"] = solution["width"]
            poses, reason = checked_candidate(instance, target, solution, attempt, progress=progress)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            attempt["detail"] = str(exc)
            attempt["result"] = log["outcome"] = "invalid_worker_output"
            break
        attempt["result"] = log["outcome"] = reason
        if poses is not None:
            return poses
    return None
