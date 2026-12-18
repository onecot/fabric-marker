"""One isolated native strip-packing attempt. Exchange JSON over stdin/stdout."""

from concurrent.futures import ThreadPoolExecutor, wait
import json
import os
import sys
from time import monotonic

import spyrrow

from .sparrow import horizontal_fit


def placements(solution):
    result = []
    for item in solution.placed_items:
        if item.reflected:
            raise ValueError("unexpected reflected item")
        result.append([item.id, *item.translation, item.rotation])
    return result


def write_solution(solution, **details):
    details.update(width=solution.width, placements=placements(solution))
    json.dump(details, sys.stdout, allow_nan=False)
    sys.stdout.flush()


def first_fit(reports, shapes, limit, tolerance):
    for report, solution in reports:
        if report not in (spyrrow.ReportType.ExplFeas, spyrrow.ReportType.CmprFeas):
            continue
        rows = placements(solution)
        if rows and horizontal_fit(rows, shapes, limit, tolerance)[1] is not None:
            return report, solution
    return None


def solve_until_fit(strip, config, request):
    shapes = {item["id"]: item["shape"] for item in request["items"]}
    queue = spyrrow.ProgressQueue()
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(strip.solve, config, progress=queue)
        while True:
            done, _ = wait([future], timeout=request["poll_seconds"])
            match = first_fit(queue.drain(), shapes, request["stop_at_width"], request["edge_tolerance"])
            if match:
                report, solution = match
                write_solution(solution, exit_phase=report.phase_name())
                # The native solve cannot be cancelled through Future.cancel().
                # Only this disposable worker exits. The parent validates the flushed JSON.
                os._exit(0)
            if done:
                return future.result()


def solve_with_snapshots(strip, config):
    queue = spyrrow.ProgressQueue()
    snapshots = []
    observed = {}
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(strip.solve, config, progress=queue)
        while True:
            done, _ = wait([future], timeout=0.1)
            for report, solution in queue.drain():
                phase = report.phase_name()
                now = monotonic()
                count, last = observed.get(phase, (0, 0))
                if phase == "final" or count >= 2 or (count and now - last < 0.5):
                    continue
                snapshots.append(dict(stage=phase, time=now, width=solution.width,
                                      placements=placements(solution)))
                observed[phase] = count + 1, now
            if done:
                return future.result(), snapshots


def main():
    request = json.load(sys.stdin)
    items = []
    for item in request["items"]:
        item["shape"] = list(map(tuple, item["shape"]))
        items.append(spyrrow.Item(**item))
    strip = spyrrow.StripPackingInstance("next-kit", request["height"], items)
    config = spyrrow.StripPackingConfig(**request["config"])
    result = {}
    if "stop_at_width" in request:
        solution = solve_until_fit(strip, config, request)
    elif request.get("snapshots"):
        solution, result["snapshots"] = solve_with_snapshots(strip, config)
    else:
        solution = strip.solve(config)
    write_solution(solution, **result)


if __name__ == "__main__":
    main()
