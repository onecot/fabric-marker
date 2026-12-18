"""Validate a complete set of shards, then atomically publish a portable run."""

import csv
import math
import shutil
import tempfile
from pathlib import Path

from experiments import bench
from experiments.run_state import load_cases, run_lock
from nesting.checker import validate
from nesting.model import parse_instance, read_json, write_json

# Hosts, timestamps and input subsets may differ. Scoring and search settings may not.
COMMON = ("checkpoint_version", "split", "batch_id", "solver", "seed", "angles", "timeout_s",
          "solver_budget_s", "jobs", "requested_jobs", "solver_parameters", "python", "libraries",
          "machine", "uv_lock_sha256", "code_sha256", "dataset_commit")
SOURCE = ("run_id", "shard", "started_at_utc", "jobs", "platform", "processor", "project_commit",
          "project_dirty")


def check_row(run, row):
    name = row["input"]
    instance = parse_instance(read_json(bench.ROOT / name))
    n = row["n"]
    if row["status"] == "ok":
        path = run / "placements" / Path(name).name
        checked = validate(instance, read_json(path))
        if not checked["valid"] or n != checked["n"]:
            raise ValueError(f"Placement does not match checkpoint: {name}")
    elif n != 0:
        raise ValueError(f"Expected a zero-score penalty for {name}")
    used = n * instance.kit_area
    ratio = n / instance.upper_bound if instance.upper_bound else 0
    if (type(n) is not int or n < 0 or row["upper_bound"] != instance.upper_bound
            or not math.isclose(row["n_over_bound"], ratio) or not math.isclose(row["util"], used / instance.fabric_area)
            or not math.isclose(row["WA"], instance.fabric_area - used, rel_tol=0, abs_tol=0.001)
            or row["seconds"] is None
            or any(not math.isfinite(t) or t < 0 for t in (row["seconds"], row["checker_seconds"]) if t is not None)):
        raise ValueError(f"Invalid score or timing for {name}")


def copy_shard(run, dest, meta, names, hashes):
    if (meta["inputs"] != names or meta["input_sha256"] != {s: hashes[s] for s in names}
            or meta["settings_sha256"] != bench.settings_hash(meta)):
        raise ValueError(f"Changed shard inputs, hashes or settings: {run}")
    rows = load_cases(run, names, hashes, bench.FIELDS)
    markers = {p.name for p in (run / "cases").glob("*.json")}
    if len(rows) != len(names) or markers != {Path(n).name for n in names}:
        raise ValueError(f"Missing or extra checkpoints in {run}")
    summary = read_json(run / "summary.json")
    if summary["cases"] != len(rows) or not math.isclose(
            math.fsum(r["WA"] for r in rows), summary["total_WA"], rel_tol=0, abs_tol=0.01):
        raise ValueError(f"Invalid summary in {run}")
    with (run / "results.csv").open(encoding="utf-8", newline="") as stream:
        if list(csv.DictReader(stream)) != [{k: "" if v is None else str(v) for k, v in r.items()} for r in rows]:
            raise ValueError(f"CSV and checkpoints differ in {run}")
    for row in rows:
        check_row(run, row)
        file = Path(row["input"]).name
        for relative in (Path("cases", file), Path("attempts", file), Path("placements", file),
                         Path("placements", file).with_suffix(".errors.json")):
            if (run / relative).is_file():
                shutil.copyfile(run / relative, dest / relative)
    return rows


def merge_runs(runs, output, previous=None, *, batch_id=None, regions=None):
    """Accept shards in any order. Never execute a solver or overwrite a run."""
    if output.exists():
        raise ValueError(f"Output already exists: {output}")
    if not runs:
        raise ValueError("Expected at least one shard")
    first = read_json(runs[0] / "run.json")
    if first.get("checkpoint_version") != 1 or not first.get("shard"):
        raise ValueError("Expected a checkpointed shard")
    if not isinstance(first.get("split"), str) or not first["split"].replace("-", "").isalnum():
        raise ValueError("Invalid split name")
    if batch_id is not None and first["batch_id"] != batch_id:
        raise ValueError("Wrong batch ID")
    inputs = bench.split_inputs(first["split"])
    hashes = bench.input_digests(inputs)
    sources, results = {}, {}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "run"
        for folder in ("cases", "placements", "attempts"):
            (stage / folder).mkdir(parents=True)
        for run in runs:
            with run_lock(run):
                meta = read_json(run / "run.json")
                if not meta.get("shard") or any(meta[k] != first[k] for k in COMMON):
                    raise ValueError(f"Incompatible shard configuration: {run}")
                names = bench.partition(inputs, meta["shard"])
                index, count = map(int, meta["shard"].split("/"))
                if count != len(runs) or index in sources:
                    raise ValueError(f"Missing or duplicate shard: {meta['shard']} in {len(runs)} runs")
                sources[index] = {key: meta[key] for key in SOURCE}
                for key in ("size", "vm", "solver_order"):
                    if key in meta:
                        sources[index][key] = meta[key]
                if regions:
                    sources[index]["region"] = regions[index - 1]
                for row in copy_shard(run, stage, meta, names, hashes):
                    results[row["input"]] = row
        if results.keys() != hashes.keys():
            raise ValueError("Incomplete split coverage")
        merged = dict(first)
        del merged["shard"]
        merged.pop("vm", None)
        merged.pop("solver_order", None)
        if any(source.get("size") != first.get("size") for source in sources.values()):
            merged.pop("size", None)
        merged.update(run_id=output.name, inputs=inputs, input_sha256=hashes,
                      started_at_utc=min(r["started_at_utc"] for r in sources.values()),
                      jobs=first["jobs"] * len(runs), requested_jobs=first["requested_jobs"] * len(runs),
                      shard_runs=[sources[i] for i in sorted(sources)],
                      compare_run=previous.resolve().as_posix() if previous else None)
        for key in ("platform", "processor", "project_commit", "project_dirty"):
            if any(source[key] != first[key] for source in sources.values()):
                merged[key] = None
        merged["settings_sha256"] = bench.settings_hash(merged)
        write_json(stage / "run.json", merged)
        failed = bench.finish_run(stage, [results[name] for name in inputs], merged)
        stage.rename(output)
    print(f"Merged {len(runs)} shards: {output}")
    return failed
