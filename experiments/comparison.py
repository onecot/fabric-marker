"""Compare a verified Azure suite, optionally with one earlier solver on the same inputs."""

import argparse
import json
import math
import tempfile
from itertools import combinations
from pathlib import Path
from statistics import median

from experiments import bench
from experiments.azure_plan import (
    NATIVE_WORKERS,
    PARTS,
    SOLVERS,
    SUITES,
    machines,
    order,
    shard,
    split_for,
)
from experiments.checkpoints import kits_at, search_effort
from experiments.report import best_timing, checked_image, instance_for, load_run
from nesting.model import parse_instance, read_json, write_json

TICKS = (5, 15, 30, 60)
MATCH = ("batch_id", "split", "seed", "angles", "timeout_s", "solver_budget_s", "dataset_commit",
         "code_sha256", "uv_lock_sha256", "libraries", "python", "input_sha256", "jobs", "archive_sha256")


def suite_at(root):
    names = {path.name for path in root.iterdir() if (path / "run.json").is_file()}
    for solvers in SUITES.values():
        if names == set(solvers):
            return solvers
    raise ValueError("Expected one complete Azure solver suite")


def inputs_for(root):
    solvers = suite_at(root)
    runs = []
    split = split_for(solvers)
    names = bench.split_inputs(split)
    expected = {shard(p): (w["name"], w["region"], w["size"], list(order(p, solvers)))
                for w in machines(solvers) for p in w["parts"]}
    for solver in solvers:
        rows, meta, summary = load_run(root / solver)
        if (meta["solver"] != solver or meta["split"] != split or not meta["batch_id"]
                or [row["input"] for row in rows] != names
                or any(meta["input_sha256"].get(row["input"]) != row["sha256"] for row in rows)):
            raise ValueError(f"Unexpected {split} manifest or input hashes for {solver}")
        layout = {s["shard"]: (s["vm"], s["region"], s["size"], s["solver_order"]) for s in meta["shard_runs"]}
        if (len(meta["shard_runs"]) != PARTS or layout != expected
                or meta["solver_parameters"].get("num_workers") != (None if solver == "py-strip-v3" else NATIVE_WORKERS)
                or runs and any(meta[key] != runs[0][1][key] for key in MATCH)):
            raise ValueError(f"Different run conditions for {solver}")
        runs.append((rows, meta, summary))
    return runs


def v4_stats(traces):
    logs = [row["solver_log"] for row in traces if row["status"] == "ok" and row["solver_log"]]
    pairs = [{b["name"]: b["n"] for b in log["branches"]} for log in logs if log.get("branches")]
    attempts = [a for log in logs for a in log["attempts"]]
    repairs = [a["repair"] for a in attempts if a.get("repair", {}).get("rounds")]
    steps = [s for log in logs for s in log.get("initial_steps", []) if s["stage"] == "1B"]
    local = [s for log in logs for s in log.get("initial_steps", []) if s["stage"] == "local"]
    trials = [a for s in steps for a in s.get("trials", [])]
    return dict(local_cases=len(local), local_kits=sum(len(s["improvements"]) for s in local),
                local_seconds=math.fsum(s["seconds"] for s in local),
                extensions=sum("extended_at" in t for t in trials),
                scan_calls=sum(t.get("scan_calls", 0) for t in trials),
                scan_hits=sum(t.get("scan_hits", 0) for t in trials),
                scan_kits=sum(e.get("scan_hits", 0) > 0 for step in steps for e in step["improvements"]),
                ordered_failures=sum(s.get("worker_failures", 0) for s in steps),
                full=sum(p["full"] > p["focused"] for p in pairs),
                focused=sum(p["focused"] > p["full"] for p in pairs),
                tied=sum(p["focused"] == p["full"] for p in pairs),
                native=sum(a["result"] == "accepted" and "repair" not in a for a in attempts),
                repair_tries=len(repairs), repaired=sum(r["result"] == "accepted" for r in repairs),
                repair_seconds=math.fsum(r["seconds"] for r in repairs),
                worker_failures=sum(a["result"] in ("worker_error", "worker_timeout", "invalid_worker_output")
                                    for a in attempts),
                branch_failures=sum(b["stop"] in ("TimeoutError", "BrokenProcessPool")
                                    for log in logs for b in log.get("branches", [])))


def summarize(rows, meta, summary, area, traces):
    checker = [r["checker_seconds"] for r in rows if r["checker_seconds"] is not None]
    return dict(solver=meta["solver"], n=sum(r["n"] for r in rows), pct=100 * summary["wa"] / area,
                **summary, median=median(r["seconds"] for r in rows),
                checker_count=len(checker), checker_seconds=math.fsum(checker),
                checker_median=median(checker) if checker else None,
                best=best_timing(traces), effort=search_effort(traces),
                parameters=meta["solver_parameters"],
                v4=v4_stats(traces) if meta["solver"] not in SOLVERS else None)


def representatives(cases, solvers=SOLVERS):
    if len(solvers) == 1:
        return {}  # Single-run reports select layouts by WA and geometry.
    chosen = {}

    def pick(pool, reason):
        if pool:
            chosen.setdefault(pool[0]["id"], reason)

    ranked = sorted(cases, key=lambda c: (-c["spread"], c["id"]))
    valid = [c for c in ranked if all(r["status"] == "ok" for r in c["scores"])]
    pick([c for c in ranked if any(r["status"] != "ok" for r in c["scores"])], "Lỗi hoặc timeout")
    pick(valid, "Chênh lệch WA lớn nhất" if valid and valid[0]["spread"] else "Cùng điểm")
    for i, solver in enumerate(solvers):
        pick([c for c in valid if c["scores"][i]["wa"] < min(
            s["wa"] for j, s in enumerate(c["scores"]) if i != j)], f"{solver} thắng tất cả các bản khác")
    pick(sorted(valid, key=lambda c: -min(s["wa"] for s in c["scores"])), "Tất cả đều còn nhiều vải thừa")
    for case in valid:
        if len(chosen) >= 6 or case["spread"] == 0:
            break
        chosen.setdefault(case["id"], "Chênh lệch WA lớn")
    return chosen


def group_scores(cases, group, members):
    subset = [c for c in cases if c["input"] in members]
    if len(subset) != len(members):
        raise ValueError(f"Missing inputs from {group}")
    scores = list(zip(*(c["scores"] for c in subset)))
    totals = [dict(wa=math.fsum(s["wa"] for s in col),
                   ok=sum(s["status"] == "ok" for s in col)) for col in scores]
    pairs = []
    for i, j in combinations(range(len(scores)), 2):
        delta = [x["wa"] - y["wa"] for x, y in zip(scores[i], scores[j])]
        pairs.append(dict(a=i, b=j, wins=sum(d < 0 for d in delta), losses=sum(d > 0 for d in delta),
                          ties=delta.count(0), delta_WA=math.fsum(delta)))
    return dict(group=group, count=len(subset), totals=totals, pairs=pairs)


def historical_run(reference, runs):
    """A saved control may have different code, but must cover the same benchmark."""
    rows, meta, summary = load_run(reference)
    current = runs[0][1]
    if meta["solver"] in {m["solver"] for _, m, _ in runs}:
        raise ValueError("Choose a distinct reference solver")
    for key in ("split", "seed", "angles", "timeout_s", "solver_budget_s", "jobs"):
        if meta[key] != current[key]:
            raise ValueError(f"Reference differs in {key}")
    def assignments(m):
        return sorted((s["shard"], s["vm"], s["region"], s["size"]) for s in m["shard_runs"])
    if (assignments(meta) != assignments(current)
            or meta["solver_parameters"].get("num_workers") != NATIVE_WORKERS):
        raise ValueError("Different CPU allocation in reference")
    if ([r["input"] for r in rows] != [r["input"] for r in runs[0][0]]
            or any(meta["input_sha256"].get(r["input"]) != r["sha256"] for r in rows)):
        raise ValueError("Unexpected reference manifest or input hashes")
    bench.compare(runs[0][0], reference)
    return rows, meta, summary


def run_paths(root, solvers, reference):
    paths = [root / s for s in solvers]
    if reference:
        paths[-1] = reference
    return paths


def comparison(root, reference=None):
    runs = inputs_for(root)
    if reference:
        runs.append(historical_run(reference, runs))
    solvers = [r[1]["solver"] for r in runs]
    dirs = run_paths(root, solvers, reference)
    first = runs[0][1]
    cases, traces = [], [[] for _ in solvers]
    area = 0
    ticks = {tick: [] for tick in TICKS}
    for index, rows in enumerate(zip(*(run[0] for run in runs), strict=True)):
        name = rows[0]["input"]
        instance, issue = instance_for(rows[0])
        if issue:
            raise ValueError(f"{name}: {issue}")
        area += instance.fabric_area
        scores = []
        logs = []
        for i, (row, solver) in enumerate(zip(rows, solvers, strict=True)):
            log_file = dirs[i] / "attempts" / Path(name).name
            log = read_json(log_file) if log_file.is_file() else None
            if row["status"] == "ok" and log and log.get("best_n") != row["n"]:
                raise ValueError(f"Solver log does not match score: {solver} {name}")
            traces[i].append(dict(status=row["status"], solver_log=log))
            logs.append(log)
            scores.append(dict(n=row["n"], wa=row["WA"], pct=100 * row["WA"] / instance.fabric_area,
                               seconds=row["seconds"], checker=row["checker_seconds"],
                               best=log.get("best_elapsed_s") if log and row["status"] == "ok" else None,
                               status=row["status"], detail=row.get("detail", "")[:400]))
        for tick in TICKS:
            # Apply the same full-sheet penalty as the final table. Omit an input
            # from all columns if a successful run lacks timing evidence.
            numbers = [0 if r["status"] != "ok" else kits_at(log, tick) if log else None
                       for r, log in zip(rows, logs, strict=True)]
            if None not in numbers:
                ticks[tick].append([instance.fabric_area - n * instance.kit_area for n in numbers])
        values = [s["wa"] for s in scores]
        cases.append(dict(id=Path(name).stem, input=name, upper=instance.upper_bound, scores=scores,
                          spread=max(values)-min(values), part=index % PARTS + 1))
    summaries = [summarize(*run, area, logs) for run, logs in zip(runs, traces, strict=True)]
    pairs = []
    for i, j in combinations(range(len(solvers)), 2):
        score = bench.compare(runs[i][0], dirs[j])
        score.pop("previous")
        pairs.append(dict(a=i, b=j, **score))
    series = [dict(seconds=t, count=len(rows), wa=[math.fsum(col) for col in zip(*rows)] or [None]*len(solvers))
              for t, rows in ticks.items()]
    series.append(dict(seconds=None, count=len(cases), wa=[r["wa"] for r in summaries]))
    oracle = math.fsum(min(s["wa"] for s in c["scores"]) for c in cases)
    fields = ("batch_id", "split", "seed", "timeout_s", "solver_budget_s", "dataset_commit", "project_commit",
              "project_dirty", "python", "libraries", "uv_lock_sha256", "archive_sha256", "jobs", "shard_runs")
    config = {k: first.get(k) for k in fields}
    if reference:
        config["reference"] = {k: runs[-1][1].get(k) for k in (*fields, "solver")}
    config.update(vms=len({s["vm"] for s in first["shard_runs"]}), cpus_per_job=NATIVE_WORKERS)
    groups = []
    if first["split"] == "dev-hard":
        dev, hard = (set(bench.split_inputs(s)) for s in ("dev", "hard"))
        if dev | hard != {c["input"] for c in cases}:
            raise ValueError("Group manifests do not match dev-hard")
        groups = [group_scores(cases, "dev", dev), group_scores(cases, "hard", hard)]
        for case in cases:
            case["groups"] = [n for n, items in (("dev", dev), ("hard", hard)) if case["input"] in items]
    return dict(config=config, count=len(cases), area=area, solvers=summaries, groups=groups,
                pairs=pairs, series=series, oracle=oracle, potential=min(s["wa"] for s in summaries)-oracle,
                examples=representatives(cases, solvers), cases=cases)


def build_comparison(root, output, reference=None, *, single_baseline=None):
    if reference and output.stem in ("comparison", "report"):
        raise ValueError("Use a distinct filename for a historical comparison")
    data = comparison(root, reference)
    solvers = [s["solver"] for s in data["solvers"]]
    dirs = run_paths(root, solvers, reference)
    if output.suffix.lower() != ".html":
        raise ValueError("Expected an HTML output path")
    output.parent.mkdir(parents=True, exist_ok=True)
    if len(suite_at(root)) == 1:
        from experiments.report import build_report

        build_report(dirs[0], output, reference or single_baseline)
        write_json(output.with_suffix(".json") if reference else output.with_name("comparison.json"), data)
        return
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        scratch = Path(temp) / "layout.svg"
        images = {}
        for case in data["cases"]:
            if case["id"] not in data["examples"]:
                continue
            instance = parse_instance(read_json(bench.ROOT / case["input"]))
            images[case["id"]] = [
                checked_image(dict(score, id=case["id"]), instance, directory / "placements", None, scratch)
                for directory, score in zip(dirs, case["scores"], strict=True)
            ]
        template = Path(__file__).with_name("comparison.html").read_text(encoding="utf-8")
        payload = json.dumps(dict(data, images=images), ensure_ascii=False, separators=(",", ":"),
                             allow_nan=False).replace("<", "\\u003c")
        page = Path(temp) / "comparison.html"
        page.write_text(template.replace("COMPARISON_DATA", payload, 1), encoding="utf-8")
        write_json(output.with_suffix(".json") if reference else output.with_name("comparison.json"), data)
        page.replace(output)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("merged", type=Path)
    cli.add_argument("--reference", type=Path, help="historical Azure run for the same split")
    cli.add_argument("-o", "--output", type=Path, required=True)
    args = cli.parse_args()
    build_comparison(args.merged, args.output, args.reference)
