"""One ordered set of fill attempts per target. Both lanes advance together."""

import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from time import monotonic

from .sparrow_v3 import _run_attempt, _trial_specs, initial_blueprints
from .v4 import PARAMETERS


def trial_cap(cfg, rank, pieces, vertices):
    if not cfg.get("adaptive"):
        return (min(cfg["top_seconds"], max(4., pieces / 90)) if rank < 8
                else min(cfg["later_seconds"], max(2.5, pieces / 140)))
    # Budget for constructing the layout plus geometry probes during fill.
    cost = pieces / cfg["pieces_per_s"] + vertices / cfg["vertices_per_s"]
    if rank < 2:
        return min(cfg["top_seconds"], max(4., cost))
    if rank < 8:
        return min(9., max(4., cost * 0.75))
    return min(cfg["later_seconds"], max(2.5, cost * 0.5))


class Lane:
    """Cache templates and pockets in the process that uses them."""

    def __init__(self, instance, patterns, started, end, version, cutoff):
        self.instance = instance
        self.specs = _trial_specs(patterns, instance.kit_area)
        self.quantity = sum(p.quantity for p in instance.pieces.values())
        self.vertices = sum(p.quantity * len(p.vertices) for p in instance.pieces.values())
        self.pockets = {}
        self.started, self.end = started, end
        self.policy = PARAMETERS[version]
        self.cutoff = cutoff
        self.rescue = None
        if "nfp_pair_limit" in self.policy:
            from .decomposed import DecomposedScan
            self.rescue = DecomposedScan(self.policy)
        elif "rescue" in self.policy and not any(p.radius is not None for p in instance.pieces.values()):
            from .scanline import Scanline
            self.rescue = Scanline(self.policy)

    def search(self, target, offset, stride):
        stats = dict(trials=[], checker_calls=0, checker_seconds=0., improvements=[])
        cfg = self.policy
        pieces = target * self.quantity
        for rank in range(offset, len(self.specs), stride):
            now = monotonic()
            if now >= self.end or (self.cutoff is not None and rank >= self.cutoff.value):
                break
            cap = trial_cap(cfg, rank, pieces, target * self.vertices)
            stop = min(self.end, now + cap)
            grace = min(self.end, stop + cfg["grace_seconds"])
            axis, chosen, head, scan, compress, interleave = self.specs[rank]
            poses = _run_attempt(
                self.instance, target, axis, chosen, head, scan, compress, interleave,
                None, self.pockets, stop, grace_deadline=grace, grace_frac=cfg["grace_frac"],
                stats=stats, started=self.started, rank_weight=cfg["rank_weight"], rescue=self.rescue,
                rate_margin=cfg.get("slow_fill_margin"),
            )
            stats["trials"][-1].update(rank=rank, seconds=monotonic()-now,
                                        budget_s=stop-now, grace_s=grace-stop)
            if poses is not None:
                if self.cutoff is not None:
                    with self.cutoff.get_lock():
                        self.cutoff.value = min(rank, self.cutoff.value)
                return rank, poses, stats
        return len(self.specs), None, stats


# The spawned process gets all geometry once. Only the target crosses the queue per round.
def _init_lane(*args):
    global _child
    _child = Lane(*args)


def _other(target):
    return _child.search(target, 1, 2)


def _fill(instance, patterns, started, end, workers, version, step, best, progress):
    ctx = multiprocessing.get_context("spawn")
    parallel = workers > 1 and end - monotonic() > 1
    cutoff = ctx.Value("i", 0) if parallel else None
    args = (instance, patterns, started, end, version, cutoff)
    lane = Lane(*args)
    pool = ProcessPoolExecutor(1, mp_context=ctx, initializer=_init_lane, initargs=args) if parallel else None
    step.update(lanes=2 if parallel else 1, specs=len(lane.specs), trials=[], worker_failures=0)
    try:
        while step["n"] < instance.upper_bound and monotonic() < end:
            target = step["n"] + 1
            if progress:
                progress.update(f"{version}: 1B target={target}", step["n"])
            if pool:
                cutoff.value = len(lane.specs)
                future = pool.submit(_other, target)
            results = [lane.search(target, 0, 2 if pool else 1)]
            if pool:
                try:
                    results.append(future.result(timeout=max(0., end + 0.5 - monotonic())))
                except (TimeoutError, BrokenProcessPool):
                    step["worker_failures"] += 1
                    pool.terminate_workers()
                    pool = None
                    lane.cutoff = None
            for _, _, stats in results:
                step["checker_calls"] += stats["checker_calls"]
                step["checker_seconds"] += stats["checker_seconds"]
                step["trials"].extend(stats["trials"])
            rank, poses, chosen = min(results, key=lambda r: r[0])
            if poses is None:
                break
            best = poses
            first = min(e["accepted_elapsed_s"] for _, _, s in results for e in s["improvements"])
            step["improvements"].append(dict(target=target, rank=rank, accepted_elapsed_s=first,
                                             scan_hits=chosen["trials"][-1].get("scan_hits", 0)))
            step["n"] = target
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
    step["trials"].sort(key=lambda t: (t["target"], t["rank"]))
    return best


def warm_start(instance, angles, started, deadline, workers, version, log, progress):
    log.update(initial_steps=[], initial_n=0, best_n=0, best_elapsed_s=0., initial_seconds=0., branches=[])
    budget = deadline - started
    if budget <= 0:
        return []
    stop = deadline - min(1.5, 0.08 * budget)
    n, best, patterns, first = initial_blueprints(instance, angles, started, budget, stop, progress)
    after_a = monotonic()
    first.update(n=n, seconds=after_a-started)
    steps = [first]
    end = min(stop, started + min(PARAMETERS[version]["stage_1ab_limit_s"], max(0.6, budget * 0.85)))
    if patterns and n < instance.upper_bound and after_a < end:
        step = dict(stage="1B", n=n, improvements=[], checker_calls=0, checker_seconds=0.)
        best = _fill(instance, patterns, started, end, workers, version, step, best, progress)
        step["seconds"] = monotonic() - after_a
        steps.append(step)
        n = step["n"]
    elapsed = monotonic() - started
    log.update(initial_steps=steps, initial_n=n, initial_seconds=elapsed, best_n=n,
               best_elapsed_s=max((e["accepted_elapsed_s"] for s in steps for e in s["improvements"]),
                                  default=elapsed))
    if progress:
        progress.update(f"{version}: fill complete", n)
    return best
