"""Compare validated incumbents at fixed times within a recorded solver run."""

import math


def improvements(trace):
    """Confirmed increases in chronological order, including strip stages."""
    for step in trace.get("initial_steps", ()):
        yield from step["improvements"]
    for attempt in trace["attempts"]:
        if attempt["result"] == "accepted":
            yield attempt


def kits_at(trace, cutoff):
    """Kits available at cutoff, or None when an older log cannot establish it."""
    accepted = list(improvements(trace))
    if any(a.get("accepted_elapsed_s") is None for a in accepted):
        return None
    reached = [a["target"] for a in accepted if a["accepted_elapsed_s"] <= cutoff]
    if reached:
        return max(reached)
    if "initial_steps" in trace:
        return 0
    if trace.get("blf_seconds") is not None:
        return trace["blf_n"] if trace["blf_seconds"] <= cutoff else 0

    # Older auto traces omit the BLF timestamp. The first acceptance time
    # minus all preceding worker durations is an upper bound on that timestamp.
    worker_seconds = 0
    for attempt in trace["attempts"]:
        worker_seconds += attempt["seconds"]
        if attempt["result"] == "accepted":
            if attempt["accepted_elapsed_s"] - worker_seconds <= cutoff:
                return trace["blf_n"]
            break
    return None


def compare_checkpoints(cases, instances, limit):
    ticks = [s for s in (15, 30, 60) if s < limit] + [limit]
    rows = []
    for tick in ticks:
        current_wa, reference_wa = [], []
        wins = ties = losses = kits = reference_kits = 0
        for case in cases:
            instance = instances[case["input"]]
            reference = case["reference"]
            if tick == limit:
                n, prev = case["n"], reference["n"]
                wa, old_wa = case["wa"], reference["wa"]
            else:
                if not instance or any(r["status"] != "ok" or not r.get("solver_log")
                                       for r in (case, reference)):
                    continue
                n, prev = (kits_at(r["solver_log"], tick) for r in (case, reference))
                if n is None or prev is None:
                    continue
                wa = instance.fabric_area - n * instance.kit_area
                old_wa = instance.fabric_area - prev * instance.kit_area
            current_wa.append(wa)
            reference_wa.append(old_wa)
            kits += n
            reference_kits += prev
            wins += n > prev
            ties += n == prev
            losses += n < prev
        rows.append(dict(seconds=tick, final=tick == limit, cases=len(current_wa),
                         kits=kits, reference_kits=reference_kits, wa=math.fsum(current_wa),
                         reference_wa=math.fsum(reference_wa), wins=wins, ties=ties, losses=losses))
    return rows


def search_effort(cases):
    traces = [c["solver_log"] for c in cases if c.get("solver_log")]
    attempts = [a for trace in traces for a in trace["attempts"]]
    checked = 0
    timed = 0
    unknown = 0
    timings = []
    stages = [s for trace in traces for s in trace.get("initial_steps", ())]
    for attempt in attempts:
        if "checker_seconds" in attempt:
            if attempt["checker_seconds"] is not None:
                timings.append(attempt["checker_seconds"])
                calls = attempt.get("checker_calls", 1)
                checked += calls
                timed += calls
        elif attempt["result"] == "accepted":
            checked += 1
        elif attempt["result"] not in ("strip_too_long", "worker_timeout", "worker_error"):
            unknown += 1
    return dict(cases=len(traces), targets=sum(len({a["target"] for a in t["attempts"]}) for t in traces),
                workers=len(attempts), worker_seconds=math.fsum(a["seconds"] for a in attempts),
                stage_checks=sum(s["checker_calls"] for s in stages),
                stage_checker_seconds=math.fsum(s["checker_seconds"] for s in stages),
                checker_calls=None if unknown else checked,
                checker_seconds=math.fsum(timings) if timed == checked and not unknown else None)
