"""Isolated native strip-packing worker with Early Exit and border-span filtering."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from time import monotonic

import spyrrow

from nesting.model import parse_instance

from .sparrow_hybrid import BORDER_SLACK_MM, shift_and_check_solution


def serialize_solution(sol, *, early_exit: bool, phase: str | None = None) -> dict:
    placements = []
    for item in sol.placed_items:
        if item.reflected:
            raise ValueError("unexpected reflected item")
        placements.append([item.id, *item.translation, item.rotation])
    return {
        "width": sol.width,
        "placements": placements,
        "early_exit": early_exit,
        "phase": phase,
    }


def _emit_and_exit(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, allow_nan=False))
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


def main() -> None:
    t0 = monotonic()
    request = json.load(sys.stdin)
    instance = parse_instance(request["instance"])
    target = int(request["target"])
    border_slack = request.get("border_slack_mm", BORDER_SLACK_MM)
    wall_limit_s = float(request.get("wall_limit_s", 120.0))

    items = []
    for item in request["items"]:
        item["shape"] = list(map(tuple, item["shape"]))
        items.append(spyrrow.Item(**item))
    strip = spyrrow.StripPackingInstance("next-kit", request["height"], items)
    config = spyrrow.StripPackingConfig(**request["config"])
    queue = spyrrow.ProgressQueue(detailed=False)

    done = threading.Event()
    result: dict = {}
    checks = {"checker_calls": 0, "checker_seconds": None}

    def run_solve() -> None:
        try:
            result["sol"] = strip.solve(config, progress=queue)
        except BaseException as exc:
            result["error"] = exc
        finally:
            done.set()

    def try_early_exit(sol, phase: str) -> dict | None:
        if border_slack is not None and sol.width > instance.length + border_slack:
            return None
        payload = serialize_solution(sol, early_exit=True, phase=phase)
        poses, _ = shift_and_check_solution(instance, target, payload, checks, border_slack=border_slack)
        return payload if poses is not None else None

    def with_timings(payload):
        return dict(payload, checker_calls=checks["checker_calls"], checker_seconds=checks["checker_seconds"])

    thread = threading.Thread(target=run_solve, daemon=True)
    thread.start()

    best_sol = None
    feasible_types = (
        spyrrow.ReportType.ExplFeas,
        spyrrow.ReportType.CmprFeas,
        spyrrow.ReportType.Final,
    )

    while not done.is_set():
        for rtype, sol in queue.drain():
            if rtype in feasible_types:
                if best_sol is None or sol.width < best_sol.width:
                    best_sol = sol
                accepted = try_early_exit(sol, rtype.phase_name())
                if accepted is not None:
                    _emit_and_exit(with_timings(accepted))
        if monotonic() - t0 >= wall_limit_s:
            if best_sol is not None:
                _emit_and_exit(with_timings(serialize_solution(best_sol, early_exit=False, phase="wall_limit")))
            break
        time.sleep(0.05)

    if "error" in result:
        raise result["error"]

    for rtype, sol in queue.drain():
        if rtype in feasible_types:
            if best_sol is None or sol.width < best_sol.width:
                best_sol = sol

            if border_slack is None:
                accepted = try_early_exit(sol, rtype.phase_name())
                if accepted is not None:
                    _emit_and_exit(with_timings(accepted))

    final_sol = result.get("sol")
    if final_sol is None:
        final_sol = best_sol
    elif best_sol is not None and best_sol.width < final_sol.width:
        final_sol = best_sol

    if final_sol is None:
        raise RuntimeError("spyrrow worker terminated without a solution")

    json.dump(with_timings(serialize_solution(final_sol, early_exit=False, phase="final")), sys.stdout, allow_nan=False)
    sys.stdout.flush()


if __name__ == "__main__":
    main()
