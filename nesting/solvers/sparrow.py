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


def solve(instance, *, seed, deadline, angles, diagnostic=None, num_workers=1, progress=None):
    return _search(instance, seed, deadline, angles, diagnostic, num_workers, progress, strategy="single")


def solve_auto(instance, *, seed, deadline, angles, diagnostic=None, num_workers=1, progress=None):
    return _search(instance, seed, deadline, angles, diagnostic, num_workers, progress, strategy="sequential")


def solve_binary(instance, *, seed, deadline, angles, diagnostic=None, num_workers=1, progress=None):
    return _search(instance, seed, deadline, angles, diagnostic, num_workers, progress, strategy="binary")


def _search(instance, seed, deadline, angles, diagnostic, num_workers, progress, strategy):
    started = monotonic()
    if progress:
        progress.update("BLF")
    best = blf.solve(instance, seed=seed, deadline=deadline, angles=angles)
    blf_seconds = monotonic() - started
    n = len({pose.set_id for pose in best})
    if progress:
        progress.update(f"BLF finished ({blf_seconds:.2f}s)", n)
    log = diagnostic if diagnostic is not None else {}
    log.update(num_workers=num_workers, blf_n=n, blf_seconds=blf_seconds, target=n + 1, attempts=[], best_n=n,
               best_elapsed_s=blf_seconds)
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
        poses = _try_target(instance, target, seed, attempt_deadline, angles, log, caps, num_workers, progress)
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
        log.update(best_n=n, best_elapsed_s=monotonic() - started)
        log["attempts"][-1]["accepted_elapsed_s"] = log["best_elapsed_s"]
        if progress:
            progress.update(f"accepted target={n} checker={log['attempts'][-1]['checker_seconds']:.3f}s", n)
        if strategy == "single":
            return best
    log["outcome"] = "area_bound"
    return best


def run_native(request, timeout, progress):
    with subprocess.Popen(
        [sys.executable, "-m", "nesting.solvers.sparrow_worker"], cwd=Path(__file__).resolve().parents[2],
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


def _try_target(instance, target, seed, deadline, angles, log, caps, num_workers, progress):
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
            proc = run_native({"height": instance.width, "items": items, "config": config}, remaining, progress)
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
            if progress and solution["width"] <= instance.length:
                progress.update(f"Checker target={target}")
            poses, reason = checked_candidate(instance, target, solution, attempt)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            attempt["detail"] = str(exc)
            attempt["result"] = log["outcome"] = "invalid_worker_output"
            break
        attempt["result"] = log["outcome"] = reason
        if poses is not None:
            return poses
    return None
