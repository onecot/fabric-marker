"""Strip experiments with a shared, checker-gated native refinement loop."""

import multiprocessing
import random
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from functools import partial
from importlib.util import find_spec
from time import monotonic

from . import sparrow_hybrid as hybrid
from ._strip_config import V3_PARAMETERS, V3_STAGE_1AB_SECONDS
from .sparrow import GAP, RESERVE
from .v4_repair import repair_strip

FOCUS = dict(max_blueprints=hybrid.WARM_START_MAX_BLUEPRINTS, generous_top_cap=True,
             grace_frac=hybrid.WARM_START_GRACE_FRAC)
LIMITS = {"full": V3_STAGE_1AB_SECONDS, "focused": hybrid.WARM_START_P1B_CAP_S}
MAX_EVALUATIONS = 150_000_000
REPAIR_SECONDS = 6.0
OVERHANG_MM = 50.0

STRIPS = dict(num_workers=2, shared_1a=True, full=V3_PARAMETERS,
              focused=dict(**FOCUS, stage_1ab_limit_s=LIMITS["focused"]),
              tie_break="full", circle_policy="strip portfolio")
NATIVE = dict(**STRIPS, target_extra_kits="one at a time", early_exit=True, max_evaluations=MAX_EVALUATIONS,
              min_items_separation_mm=GAP, export_reserve_s=RESERVE, border_filter="actual occupied spans")
ORDERED = {k: v for k, v in NATIVE.items() if k not in ("full", "focused")}
ORDERED.update(stage_1ab_limit_s=V3_STAGE_1AB_SECONDS, fill_order="area + copy rank", rank_weight=0.30,
               grace_frac=0.65, grace_seconds=4.0, top_seconds=8.0, later_seconds=5.0,
               scheduling="disjoint ranks per target", compression="one pass", tie_break="lowest rank")
PARAMETERS = {
    "v4.1": STRIPS,
    "v4.2": NATIVE,
    "v4.3": dict(**NATIVE, repair_seconds=REPAIR_SECONDS, max_overhang_mm=OVERHANG_MM),
    "v4.4": ORDERED,
    "v5.0": dict(**ORDERED, rescue="convex NFP scanline", scan_step_factor=0.5,
                 rescue_angles=4, rescue_max_checks=64, rescue_min_fraction=0.6, rescue_tail=12),
}
PARAMETERS["v5.1"] = dict(PARAMETERS["v5.0"], adaptive=True, top_seconds=13.,
                           later_seconds=7., grace_frac=0.30, grace_seconds=4.,
                           pieces_per_s=85, vertices_per_s=6000, slow_fill_margin=1.15)
PARAMETERS["v5.2"] = dict(PARAMETERS["v5.1"], rescue="decomposed NFP scanline",
                           circle_policy="strip and scan", nfp_pair_limit=128,
                           nfp_interval_limit=600_000)
PARAMETERS["v5.3"] = dict(PARAMETERS["v5.2"], local_seconds=4., local_rounds=6,
                           local_max_ejected=8, circle_policy="strip, scan and local insertion")


def _branch(name, instance, n, poses, patterns, seed, deadline, started):
    from .sparrow_v3 import _run_stage1b_v3

    start = monotonic()
    stats = dict(name=name, checker_calls=0, checker_seconds=0.0, improvements=[], trials=[])
    n, poses = _run_stage1b_v3(
        instance, n, poses, patterns, random.Random(seed), deadline,
        stats=stats, started=started, progress=None, **(FOCUS if name == "focused" else {}),
    )
    stop = monotonic()
    stats.update(n=n, seconds=stop - start, started_s=start - started, budget_s=max(0, deadline - start),
                 stop="area_bound" if n >= instance.upper_bound else "deadline" if stop >= deadline else "exhausted")
    return poses, stats


def _branches(instance, n, poses, patterns, seed, workers, started, stop):
    # Only the focused branch needs another CPU. Both results must be collected
    # or the child stopped before any native worker can start.
    args = (instance, n, poses, patterns, seed)

    def run(name, end):
        return _branch(name, *args, end, started)

    if workers < 2 or stop - monotonic() < 1:
        results = []
        for name in LIMITS:
            remaining = stop - monotonic()
            share = remaining * LIMITS[name] / sum(LIMITS.values()) if name == "full" else remaining
            results.append(run(name, monotonic() + min(share, LIMITS[name])))
        return results

    stop = min(stop, started + LIMITS["full"] + 1)
    pool = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))
    try:
        future = pool.submit(_branch, "focused", *args, min(stop, started + LIMITS["focused"]), started)
        full = run("full", min(stop, started + LIMITS["full"]))
        try:
            focused = future.result(timeout=max(0, stop - monotonic()))
        except (TimeoutError, BrokenProcessPool) as exc:
            pool.terminate_workers()
            focused = (poses, dict(name="focused", n=n, stop=type(exc).__name__, trials=[],
                                     checker_calls=0, checker_seconds=0.0, improvements=[]))
        return [full, focused]
    finally:
        pool.shutdown(cancel_futures=True)


def _portfolio(instance, seed, angles, deadline, started, workers, log, progress):
    if deadline <= started:
        log.update(initial_steps=[], initial_n=0, initial_seconds=0.0, best_n=0, best_elapsed_s=0.0, branches=[])
        return []
    from .sparrow_v3 import initial_blueprints

    budget = max(0, deadline - started)
    stop = deadline - min(1.5, 0.08 * budget)
    n, best, patterns, first = initial_blueprints(instance, angles, started, budget, stop, progress)
    after_a = monotonic()
    first.update(n=n, seconds=after_a - started)
    steps = [first]
    log.update(branches=[], selected_branch="1A")
    if patterns and n < instance.upper_bound and after_a < stop:
        if progress:
            progress.update("v4: 1B full + focused", n)
        # The short-budget path keeps time for native startup on small local trials.
        end = min(stop, started + max(0.6, budget * 0.85))
        results = _branches(instance, n, best, patterns, seed, workers, started, end)
        branches = [stats for _, stats in results]
        best, winner = max(results, key=lambda item: item[1]["n"])
        log.update(branches=branches, selected_branch=winner["name"])
        # A slow branch can re-discover the same target. Count the first confirmation once.
        events = sorted((event for b in branches for event in b["improvements"]),
                        key=lambda e: e["accepted_elapsed_s"])
        improvements = []
        for event in events:
            if event["target"] > n:
                improvements.append(event)
                n = event["target"]
        steps.append(dict(stage="1B", n=n, seconds=monotonic() - after_a, improvements=improvements,
                          checker_calls=sum(b["checker_calls"] for b in branches),
                          checker_seconds=sum(b["checker_seconds"] for b in branches)))
    elapsed = monotonic() - started
    log.update(initial_steps=steps, initial_n=n, initial_seconds=elapsed, best_n=n,
               best_elapsed_s=max((e["accepted_elapsed_s"] for s in steps for e in s["improvements"]), default=elapsed))
    if progress:
        progress.update(f"v4: {log['selected_branch']} selected", n)
    return best


def solve(instance, *, version, seed, deadline, angles, diagnostic=None, num_workers=2, progress=None):
    started = monotonic()
    log = diagnostic if diagnostic is not None else {}
    log.update(version=version, num_workers=num_workers, attempts=[], outcome="finished")
    policy = PARAMETERS[version]
    if "scheduling" in policy:
        from .ordered import warm_start
        best = warm_start(instance, angles, started, deadline, num_workers, version, log, progress)
    else:
        best = _portfolio(instance, seed, angles, deadline, started, num_workers, log, progress)
    n = log["initial_n"]
    if best and "local_seconds" in policy and n < instance.upper_bound and monotonic() < deadline - RESERVE:
        from .local_insert import improve
        best = improve(instance, best, angles, started, deadline - RESERVE, policy, log, progress)
        n = log["best_n"]
    if n >= instance.upper_bound:
        log["outcome"] = "area_bound"
    elif monotonic() >= deadline:
        log["outcome"] = "budget_exhausted"
    elif any(p.radius is not None for p in instance.pieces.values()):
        log["outcome"] = "circle_fallback"
    elif version != "v4.1":
        if find_spec("spyrrow") is None:
            raise ValueError("This solver requires uv sync --locked --extra sparrow")
        while n < instance.upper_bound:
            target = n + 1
            log["target"] = target
            reserve = min(REPAIR_SECONDS, max(0, deadline - monotonic() - RESERVE) * 0.10) if version == "v4.3" else 0
            candidate = hybrid._try_target(
                instance, target, seed, deadline - reserve, angles, log, (None,), num_workers, progress,
                max_evaluations=MAX_EVALUATIONS, border_slack=None,
                repair=partial(repair_strip, deadline=deadline - RESERVE, seconds=reserve,
                               max_overhang=OVERHANG_MM) if reserve else None,
            )
            if candidate is None:
                break
            best, n = candidate, target
            elapsed = monotonic() - started
            log.update(best_n=n, best_elapsed_s=elapsed)
            log["attempts"][-1]["accepted_elapsed_s"] = elapsed
            if progress:
                progress.update(f"v4: accepted target={n}", n)
        else:
            log["outcome"] = "area_bound"
    return best


SOLVERS = {name: partial(solve, version=name) for name in PARAMETERS}
