"""vngthin's hybrid-v3-ee. The original sparrow-hybrid remains in sparrow.py."""

from __future__ import annotations

import json
import subprocess
from importlib.util import find_spec
from time import monotonic

from nesting.model import Pose, export, rotate

from ._strip_config import V3_PARAMETERS
from .sparrow import GAP, RESERVE, run_native, solution_poses

WARM_START_CAP_S = 29.0
WARM_START_P1B_CAP_S = 24.0
WARM_START_FRACTION = 0.55
WARM_START_MAX_BLUEPRINTS = 2
WARM_START_GRACE_FRAC = 0.65
HYBRID_SHORT_ATTEMPTS = ()
BORDER_SLACK_MM = 25.0

PARAMETERS = {
    "fallback": "py-strip-v3",
    "warm_start_parameters": {
        **V3_PARAMETERS,
        "stage_1ab_limit_s": WARM_START_P1B_CAP_S,
        "grace_frac": WARM_START_GRACE_FRAC,
    },
    "warm_start_cap_s": WARM_START_CAP_S,
    "warm_start_p1b_cap_s": WARM_START_P1B_CAP_S,
    "warm_start_fraction": WARM_START_FRACTION,
    "warm_start_max_blueprints": WARM_START_MAX_BLUEPRINTS,
    "warm_start_generous_top_cap": True,
    "warm_start_grace_frac": WARM_START_GRACE_FRAC,
    "target_extra_kits": "increment by one after each validated improvement",
    "rotation": "free unless pinned by piece ID",
    "min_items_separation_mm": GAP,
    "num_workers": 1,
    "short_attempts_s": HYBRID_SHORT_ATTEMPTS,
    "last_attempt": "remaining budget",
    "export_reserve_s": RESERVE,
    "early_exit": True,
    "border_slack_mm": BORDER_SLACK_MM,
    "border_filter": "occupied spans <= L and W with uniform centering shift",
    "circle_policy": "return py-strip-v3",
    "circle_parameters": V3_PARAMETERS,
}


def _solution_bounds(instance, poses):
    min_x = float("inf")
    max_x = float("-inf")
    min_y = float("inf")
    max_y = float("-inf")
    for pose in poses:
        piece = instance.pieces[pose.piece_id]
        if piece.radius is not None:
            r = float(piece.radius)
            min_x = min(min_x, pose.x - r)
            max_x = max(max_x, pose.x + r)
            min_y = min(min_y, pose.y - r)
            max_y = max(max_y, pose.y + r)
        else:
            for vx, vy in rotate(piece.vertices, pose.angle):
                px = vx + pose.x
                py = vy + pose.y
                if px < min_x:
                    min_x = px
                if px > max_x:
                    max_x = px
                if py < min_y:
                    min_y = py
                if py > max_y:
                    max_y = py
    return min_x, max_x, min_y, max_y


def shift_and_check_solution(instance, target, solution, attempt=None, border_slack=BORDER_SLACK_MM):
    """Check actual placed bounds, recenter uniformly into [0, L] x [0, W] if needed, then validate."""
    from nesting.checker import EPS, timed_validate

    if border_slack is not None and solution["width"] > instance.length + border_slack:
        return None, "strip_too_long"
    poses = solution_poses(instance, solution)
    if not poses:
        return None, "incomplete_target"

    min_x, max_x, min_y, max_y = _solution_bounds(instance, poses)
    span_x = max_x - min_x
    span_y = max_y - min_y
    if attempt is not None:
        attempt["actual_span_x_mm"] = span_x
        attempt["actual_span_y_mm"] = span_y
    # V4 inspects the actual footprint even when the reported strip is long.
    tolerance = EPS if border_slack is None else 0.0
    if span_x > instance.length + tolerance or span_y > instance.width + tolerance:
        return None, "strip_too_long"

    shift_x = (0.5 * (instance.length - span_x) - min_x) if (min_x < 0.0 or max_x > instance.length) else 0.0
    shift_y = (0.5 * (instance.width - span_y) - min_y) if (min_y < 0.0 or max_y > instance.width) else 0.0
    if shift_x != 0.0 or shift_y != 0.0:
        poses = [Pose(p.set_id, p.piece_id, p.x + shift_x, p.y + shift_y, p.angle) for p in poses]
        if attempt is not None:
            attempt["shift_x_mm"] = shift_x
            attempt["shift_y_mm"] = shift_y

    report, seconds = timed_validate(instance, export(instance, poses))
    if attempt is not None:
        attempt["checker_calls"] = attempt.get("checker_calls", 0) + 1
        attempt["checker_seconds"] = (attempt.get("checker_seconds") or 0.0) + seconds
    if not report["valid"]:
        return None, report["errors"][0]["message"]
    if report["n"] != target:
        return None, "incomplete_target"
    return poses, "accepted"


def _try_target(instance, target, seed, deadline, angles, log, caps, num_workers, progress,
                *, max_evaluations=None, border_slack=BORDER_SLACK_MM, repair=None):
    items = [
        {
            "id": p.id,
            "shape": p.vertices,
            "demand": target * p.quantity,
            "allowed_orientations": [angles[p.id]] if p.id in angles else None,
        }
        for p in instance.pieces.values()
    ]
    instance_spec = {
        "L": instance.length,
        "W": instance.width,
        "pieces": [
            (
                {"id": p.id, "quantity": p.quantity, "radius": p.radius}
                if p.radius is not None
                else {"id": p.id, "quantity": p.quantity, "vertices": [list(v) for v in p.vertices]}
            )
            for p in instance.pieces.values()
        ],
    }
    log["outcome"] = "budget_exhausted"
    for attempt_number, cap in enumerate(caps, 1):
        remaining = deadline - monotonic() - RESERVE
        headroom = 3.5 if remaining > 7.0 else 2.0
        budget = int(remaining - headroom)
        if budget < 1:
            break
        if cap is not None and attempt_number < len(caps) and budget <= cap + 5:
            continue
        budget = min(budget, cap) if cap is not None else budget
        request = {
            "instance": instance_spec,
            "target": target,
            "height": instance.width,
            "items": items,
            "config": {
                "num_workers": num_workers,
                "seed": seed % (1 << 64),
                "min_items_separation": GAP,
                "total_computation_time": budget,
            },
            "border_slack_mm": border_slack,
            "wall_limit_s": max(1.0, remaining - 1.5),
        }
        attempt = {"target": target, "budget_s": budget, "checker_seconds": None}
        if max_evaluations is not None:
            request["config"]["max_evaluations"] = attempt["max_evaluations"] = max_evaluations
        log["attempts"].append(attempt)
        start = monotonic()
        try:
            if progress:
                progress.update(f"Sparrow target={target} attempt={attempt_number} budget={budget}s")
            proc = run_native(request, remaining, progress, module="nesting.solvers.sparrow_hybrid_worker")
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
            attempt["early_exit"] = bool(solution.get("early_exit", False))
            attempt["exit_phase"] = solution.get("phase")
            # The native worker checks candidates before exiting. The parent
            # independently verifies the payload before keeping the new layout.
            attempt["checker_calls"] = solution.get("checker_calls", 0)
            attempt["checker_seconds"] = solution.get("checker_seconds")
            if progress and (border_slack is None or solution["width"] <= instance.length + border_slack):
                progress.update(f"Checker target={target}")
            poses, reason = shift_and_check_solution(instance, target, solution, attempt, border_slack)
            if repair and reason == "strip_too_long":
                poses = repair(instance, target, solution, attempt, angles, progress)
                if poses is not None:
                    reason = "accepted"
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            attempt["detail"] = str(exc)
            attempt["result"] = log["outcome"] = "invalid_worker_output"
            break
        attempt["result"] = log["outcome"] = reason
        if poses is not None:
            return poses
    return None


def solve(instance, *, seed, deadline, angles, diagnostic=None, num_workers=1, progress=None):
    """Run py-strip-v3 first, then try one native search per higher kit count."""
    from . import sparrow_v3

    started = monotonic()
    total_budget = max(0.05, deadline - started)
    has_circles = any(p.radius is not None for p in instance.pieces.values())
    if has_circles or total_budget <= RESERVE + 3.0:
        warm_deadline = deadline
    else:
        warm_deadline = min(
            deadline - RESERVE - 1.0,
            started + min(WARM_START_CAP_S, total_budget * WARM_START_FRACTION),
        )

    log = diagnostic if diagnostic is not None else {}
    focused = {} if has_circles else dict(
        p1b_cap_s=WARM_START_P1B_CAP_S,
        max_blueprints=WARM_START_MAX_BLUEPRINTS,
        generous_top_cap=True,
        grace_frac=WARM_START_GRACE_FRAC,
    )
    best = sparrow_v3.solve(
        instance, seed=seed, deadline=warm_deadline, angles=angles, diagnostic=log,
        progress=progress, started=started, **focused,
    )
    n = log["initial_n"]
    if progress:
        progress.update(f"py-strip-v3 finished ({log['initial_seconds']:.2f}s)", n)

    log.update(num_workers=num_workers, warm_start="py-strip-v3", target=n + 1)
    if has_circles:
        log["outcome"] = "circle_fallback"
        return best

    upper = instance.upper_bound
    while n < upper:
        if find_spec("spyrrow") is None:
            raise ValueError("Sparrow requires the optional dependency: uv sync --locked --extra sparrow")
        if deadline - monotonic() - RESERVE - 1 < 1:
            log["outcome"] = "budget_exhausted"
            return best
        target = n + 1
        log["target"] = target
        caps = (*HYBRID_SHORT_ATTEMPTS, None)
        poses = _try_target(instance, target, seed, deadline, angles, log, caps, num_workers, progress)
        if poses is None:
            if progress:
                progress.update(f"Sparrow target={target} {log['outcome']}")
            return best
        n = target
        best = poses
        elapsed = monotonic() - started
        log.update(best_n=n, best_elapsed_s=elapsed)
        if log["attempts"]:
            log["attempts"][-1]["accepted_elapsed_s"] = elapsed
            chk = log["attempts"][-1].get("checker_seconds")
            if progress and chk is not None:
                progress.update(f"accepted target={n} checker={chk:.3f}s", n)
    log["outcome"] = "area_bound"
    return best
