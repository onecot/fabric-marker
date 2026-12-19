"""Run independent single-job shards on disjoint CPU pairs inside one Azure VM."""

import os
import subprocess
import sys
import tarfile
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import asdict
from pathlib import Path

import psutil

from experiments.azure_plan import (
    NATIVE_WORKERS,
    PARTS,
    SEED,
    SOLVERS,
    SUITES,
    TIMEOUT,
    input_count,
    split_for,
    check_run,
    machines,
    order,
    shard,
)
from experiments.telemetry import Sample
from nesting.model import read_json, write_json
from nesting.solvers import WORKER_SOLVERS

ROOT = Path("runs")
# Initial ETA priors only. Replace each cost with observed seconds/case as results arrive.
ESTIMATES = {"sparrow-hybrid": 106, "py-strip-v3": 26, "hybrid-v3-ee": 106,
             "v4.1": 26, "v4.2": 106, "v4.3": 106, "v4.4": 106, "v5.0": 106,
             "v5.1": 106, "v5.2": 106, "v5.3": 106}


def run_dir(part, solver):
    return ROOT / f"part-{part}" / solver


def existing(batch, part, solver, split="train"):
    found = list(run_dir(part, solver).glob("*/run.json"))
    if not found:
        return None
    if len(found) != 1:
        raise ValueError(f"Ambiguous checkpoint for {part} {solver}")
    meta = read_json(found[0])
    check_run(meta, batch, part, solver, split)
    return found[0].parent


def command(batch, part, solver, cpus, run, split="train"):
    args = ["taskset", "--cpu-list", ",".join(map(str, cpus)), sys.executable, "-u", "main.py", "bench"]
    if run:
        return [*args, "--resume", str(run)]
    args += ["--split", split, "--solver", solver, "--seed", str(SEED), "--timeout", str(TIMEOUT),
             "--jobs", "1", "--shard", shard(part), "--batch-id", batch,
             "--runs-dir", str(run_dir(part, solver))]
    if solver in WORKER_SOLVERS:
        args.extend(["--num-workers", str(NATIVE_WORKERS)])
    return args


def run_part(batch, part, cpus, solvers=SOLVERS):
    for solver in order(part, solvers):
        run = existing(batch, part, solver, split_for(solvers))
        if not run or not (run / "summary.json").exists():
            print(f"Part {shard(part)} {solver} CPUs {cpus} {'resume' if run else 'start'}", flush=True)
            result = subprocess.run(command(batch, part, solver, cpus, run, split_for(solvers)), check=False)
            # Code 1 means a completed export with scored errors or timeouts.
            if result.returncode not in (0, 1):
                raise RuntimeError(f"Part {part} {solver} failed ({result.returncode})")
            run = existing(batch, part, solver, split_for(solvers))
        if not run or read_json(run / "summary.json")["cases"] != len(range(part - 1, input_count(solvers), PARTS)):
            raise ValueError(f"Incomplete part {part} {solver}")


def snapshot(batch, worker, finished=False, *, solvers=SOLVERS):
    total = Sample(worker["count"], len(worker["parts"]), worker["shard"], batch, updated=time.time(),
                   status="complete" if finished else "running")
    total.cpu = psutil.cpu_percent()
    total.ram = psutil.virtual_memory().percent
    eta = []
    for part in worker["parts"]:
        remaining = 0
        for solver in order(part, solvers):
            count = len(range(part - 1, input_count(solvers), PARTS))
            sample = Sample(count)
            for path in run_dir(part, solver).glob("*/.live.json"):
                sample = Sample(**read_json(path))
                if sample.batch_id != batch or sample.shard != shard(part) or sample.total != count:
                    raise ValueError("Unexpected live snapshot")
            total.include(solver, sample)
            cost = sample.seconds / sample.done if sample.done else ESTIMATES[solver]
            remaining += (sample.total - sample.done) * cost
            if sample.status == "running":
                for case, item in sample.active.items():
                    total.active[case] = dict(item, solver=solver, part=part)
            total.events.extend((t, f"{solver} · {event}") for t, event in sample.events)
        eta.append(remaining)
    total.events = sorted(total.events)[-6:]
    total.remaining_s = max(eta)
    write_json(ROOT / "live.json", asdict(total))


def package(batch, worker, destination, solvers=SOLVERS):
    # Stable names make it impossible to confuse two solvers or shards on resume.
    with tarfile.open(destination, "w:gz") as archive:
        for part in worker["parts"]:
            for solver in solvers:
                run = existing(batch, part, solver, split_for(solvers))
                if not run:
                    raise ValueError(f"Missing {part} {solver}")
                prefix = f"part-{part}/{solver}"
                for name in ("run.json", "summary.json", "results.csv"):
                    archive.add(run / name, arcname=f"{prefix}/{name}")
                # A hard stop may leave a half-written temporary file next to a checkpoint.
                for folder in ("cases", "attempts", "placements"):
                    for path in sorted((run / folder).glob("*.json")):
                        archive.add(path, arcname=f"{prefix}/{folder}/{path.name}", recursive=False)


def run(batch, index, suite="classic"):
    solvers = SUITES[suite]
    worker = next(w for w in machines(solvers) if w["index"] == index)
    cpus = sorted(os.sched_getaffinity(0))
    if len(cpus) != worker["cpus"]:
        raise RuntimeError(f"Expected {worker['cpus']} available CPUs, got {cpus}")
    ROOT.mkdir(exist_ok=True)
    with ThreadPoolExecutor(max_workers=len(worker["parts"])) as pool:
        pairs = [cpus[i:i+NATIVE_WORKERS] for i in range(0, len(cpus), NATIVE_WORKERS)]
        tasks = [pool.submit(run_part, batch, part, pair, solvers)
                 for part, pair in zip(worker["parts"], pairs, strict=True)]
        while True:
            done, pending = wait(tasks, timeout=5)
            try:
                snapshot(batch, worker, solvers=solvers, finished=not pending and not any(t.exception() for t in done))
            except (OSError, ValueError, TypeError, psutil.Error) as exc:
                print("Snapshot unavailable:", exc, file=sys.stderr)
            if not pending:
                for task in tasks:
                    task.result()
                break
    package(batch, worker, Path("result.tgz"), solvers)


if __name__ == "__main__":
    run(sys.argv[1], int(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "classic")
