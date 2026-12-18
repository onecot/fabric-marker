"""Run the actual CLI in fresh processes and check its serialized output independently."""

import csv
import shutil
import hashlib
import json
import math
import os
import signal
from collections import deque
from threading import Thread
import platform
import subprocess
import sys
import tempfile
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import monotonic

from tqdm import tqdm

from experiments.run_state import Pause, load_cases, publish_case, restore_csv, run_lock
from experiments.telemetry import RunMonitor
from nesting.checker import timed_validate
from nesting.model import parse_instance, read_json, write_json
from nesting.solvers import LOGGED_SOLVERS, SOLVER_PARAMETERS, WORKER_SOLVERS
from nesting.workers import resolve_workers

ROOT = Path(__file__).resolve().parents[1]
FIELDS = (
    "input",
    "sha256",
    "status",
    "n",
    "upper_bound",
    "n_over_bound",
    "WA",
    "util",
    "seconds",
    "checker_seconds",
    "detail",
)


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def input_bytes(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def input_hashes(content):
    return {
        hashlib.sha256(content).hexdigest(),
        hashlib.sha256(content.replace(b"\n", b"\r\n")).hexdigest(),
    }


def commit(directory):
    if not (directory / ".git").exists():
        return None
    run = subprocess.run(
        ["git", "-C", directory, "rev-parse", "--verify", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return run.stdout.strip() if run.returncode == 0 else None


def project_dirty():
    if not (ROOT / ".git").exists():
        return None
    run = subprocess.run(
        ["git", "-C", ROOT, "status", "--porcelain"], capture_output=True, text=True, check=False
    )
    return bool(run.stdout) if run.returncode == 0 else None


def library_versions():
    versions = {}
    for name in ("numpy", "pandas", "shapely", "spyrrow", "tqdm", "psutil"):
        try:
            versions[name] = version(name)
        except PackageNotFoundError:
            versions[name] = None
    return versions


class InterruptedCase(Exception):
    """An unfinished case must never be scored as a solver failure."""


def kill_solver(proc):
    if os.name == "nt":
        import psutil

        try:
            children = psutil.Process(proc.pid).children(recursive=True)
        except psutil.NoSuchProcess:
            children = []
        proc.kill()
        for child in reversed(children):
            try:
                child.kill()
            except psutil.NoSuchProcess:
                pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.wait()


def run_with_progress(cmd, timeout, emit, pause=None):
    # Keep the solver and its native subprocess outside the terminal's Ctrl+C group.
    group = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
             else {"start_new_session": True})
    with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                          errors="replace", **group) as proc:
        tail = deque(maxlen=8)

        def relay():
            for line in proc.stderr:
                line = line.rstrip()
                tail.append(line)
                if emit:
                    emit(line)

        reader = Thread(target=relay, daemon=True)
        reader.start()
        try:
            deadline = monotonic() + timeout
            while proc.poll() is None:
                if pause and pause.abort:
                    raise InterruptedCase()
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(cmd, timeout)
                try:
                    proc.wait(timeout=min(remaining, 0.2))
                except subprocess.TimeoutExpired:
                    pass
        except BaseException:
            kill_solver(proc)
            raise
        finally:
            reader.join()
        return subprocess.CompletedProcess(cmd, proc.returncode, "", "\n".join(tail))


def run_case(input_path, output_path, solver, seed, angles, timeout, num_workers=None, emit=None, pause=None):
    content = input_bytes(input_path)
    instance = parse_instance(json.loads(content))
    row = {
        "status": "error",
        "checker_seconds": None,
        "n": 0,
        "upper_bound": instance.upper_bound,
        "n_over_bound": 0.0,
        "WA": instance.fabric_area,
        "util": 0.0,
        "sha256": hashlib.sha256(content).hexdigest(),
        "detail": "",
    }
    # Leave time for serialization and process startup inside the hard wall-clock cap.
    cmd = [
        sys.executable,
        str(ROOT / "main.py"),
        "solve",
        str(input_path),
        "-o",
        str(output_path),
        "--solver",
        solver,
        "--seed",
        str(seed),
        "--budget",
        str(timeout * 0.9),
    ]
    if solver in WORKER_SOLVERS and num_workers is not None:
        cmd.extend(["--num-workers", str(num_workers)])
    if solver in LOGGED_SOLVERS:
        cmd.extend(["--solver-log", str(output_path.parent.parent / "attempts" / output_path.name)])
    for name, angle in sorted(angles.items()):
        cmd.extend(["--rotate", f"{name}={angle}"])
    if emit is None:
        cmd.append("--no-progress")
    start = monotonic()
    try:
        if emit is None and pause is None:
            proc = subprocess.run(cmd, timeout=timeout, capture_output=True, text=True, check=False)
        else:
            proc = run_with_progress(cmd, timeout, emit, pause)
    except subprocess.TimeoutExpired:
        row.update(
            status="timeout", seconds=monotonic() - start, detail="solver exceeded wall-clock limit"
        )
        return row
    row["seconds"] = monotonic() - start
    if proc.returncode:
        row["detail"] = proc.stderr.strip() or f"exit {proc.returncode}"
        return row
    if emit:
        emit(f"[{input_path.stem}] final checker")
    try:
        report, row["checker_seconds"] = timed_validate(instance, read_json(output_path))
    except (ValueError, OSError) as exc:
        row["detail"] = str(exc)
        return row
    row.update(
        status="ok" if report["valid"] else "invalid",
        n=report["n"],
        WA=report["WA"],
        util=report["util"],
        n_over_bound=report["n"] / instance.upper_bound if instance.upper_bound else 0,
    )
    if report["errors"]:
        row["detail"] = report["errors"][0]["message"]
        write_json(output_path.with_suffix(".errors.json"), report)
    return row


def matches_input_hash(row, previous_hash):
    if row["sha256"] == previous_hash:
        return True
    # Older runs hashed the on-disk bytes, including Windows line endings.
    try:
        content = input_bytes(ROOT / row["input"])
    except OSError:
        return False
    return {row["sha256"], previous_hash} <= input_hashes(content)


def compare(rows, previous):
    with (previous / "results.csv").open(encoding="utf-8", newline="") as stream:
        old = {r["input"]: r for r in csv.DictReader(stream)}
    if old.keys() != {r["input"] for r in rows} or any(
        not matches_input_hash(r, old[r["input"]]["sha256"]) for r in rows
    ):
        raise ValueError("Comparison requires the same inputs and content hashes")
    wins = ties = losses = 0
    for r in rows:
        delta = r["WA"] - float(old[r["input"]]["WA"])
        if abs(delta) < 0.01:
            ties += 1
        elif delta < 0:
            wins += 1
        else:
            losses += 1
    return {
        "previous": str(previous),
        "wins": wins,
        "ties": ties,
        "losses": losses,
        "delta_WA": math.fsum(r["WA"] - float(old[r["input"]]["WA"]) for r in rows),
    }


def code_hashes():
    code = [
        ROOT / "main.py",
        *sorted((ROOT / "nesting").rglob("*.py")),
        *sorted((ROOT / "experiments").glob("*.py")),
        *sorted((ROOT / "experiments/monitor").rglob("*.py")),
    ]
    return {p.relative_to(ROOT).as_posix(): checksum(p) for p in code}


def split_inputs(split):
    manifest = ROOT / "experiments" / "splits" / f"{split}.txt"
    inputs = manifest.read_text(encoding="utf-8").splitlines()
    if not inputs or len({Path(name).stem for name in inputs}) != len(inputs):
        raise ValueError("Empty split or duplicate case IDs")
    return inputs


def checksum_input(path):
    return hashlib.sha256(input_bytes(path)).hexdigest()


def input_digests(inputs):
    return {name: checksum_input(ROOT / name) for name in inputs}


def partition(inputs, shard):
    """Return the deterministic 1-based round-robin shard, or the whole split."""
    if shard is None:
        return inputs
    try:
        index, count = map(int, shard.split("/"))
    except (AttributeError, ValueError):
        raise ValueError("Expected --shard I/N, for example 1/4") from None
    if not 1 <= index <= count <= len(inputs) or shard != f"{index}/{count}":
        raise ValueError(f"Invalid shard {shard!r}: require 1 <= I <= N <= {len(inputs)}")
    return inputs[index - 1::count]


def benchmark(split, solver, seed, angles, timeout, previous, runs_dir, jobs=1, num_workers=None, *,
              show_progress=True, shard=None, batch_id=None):
    inputs = split_inputs(split)
    if shard is not None and previous is not None:
        raise ValueError("Use merge --compare for comparison with the full split.")
    if batch_id is not None and (not batch_id.strip() or not shard):
        raise ValueError("--batch-id requires --shard and a nonempty name")
    inputs = partition(inputs, shard)
    parameters = SOLVER_PARAMETERS[solver].copy()
    requested_jobs = jobs
    capacity = None
    if num_workers is not None:
        if solver not in WORKER_SOLVERS:
            raise ValueError("--num-workers requires a V4 or native Sparrow solver")
        requested = num_workers
        num_workers, capacity = resolve_workers(requested, min(jobs, len(inputs)))
        parameters["num_workers"] = num_workers
        if capacity is not None:
            jobs = min(jobs, len(inputs), capacity)
            parameters.update(num_workers_requested=requested, available_cpus=capacity)
    runs_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    part = f"-part{shard.replace('/', 'of')}" if shard else ""
    run = Path(tempfile.mkdtemp(prefix=f"{stamp}-{split}-{solver}{part}-", dir=runs_dir))
    print(f"Run: {run}", flush=True)
    if capacity is not None:
        print(f"Auto workers: {capacity} available CPUs, {jobs} jobs, {num_workers} workers per case", flush=True)
    (run / "placements").mkdir()
    if previous is not None:
        previous = previous.resolve()
        if previous.is_relative_to(ROOT):
            previous = previous.relative_to(ROOT)
    metadata = {
        "checkpoint_version": 1,
        "input_sha256": input_digests(inputs),
        "compare_run": previous.as_posix() if previous is not None else None,
        "run_id": run.name,
        "started_at_utc": stamp,
        "split": split,
        "inputs": inputs,
        "solver": solver,
        "seed": seed,
        "angles": angles,
        "timeout_s": timeout,
        "solver_budget_s": timeout * 0.9,
        "jobs": jobs,
        "requested_jobs": requested_jobs,
        "python": platform.python_version(),
        "libraries": library_versions(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or None,
        "uv_lock_sha256": checksum(ROOT / "uv.lock"),
        "dataset_commit": commit(ROOT / "dataset"),
        "project_commit": commit(ROOT),
        "project_dirty": project_dirty(),
        "solver_parameters": parameters,
        "code_sha256": code_hashes(),
    }
    if shard:
        metadata.update(shard=shard, batch_id=batch_id)
    metadata["settings_sha256"] = settings_hash(metadata)
    with run_lock(run):
        (run / "attempts").mkdir()
        (run / "cases").mkdir()
        write_json(run / "run.json", metadata, durable=True)
        return run_pending(run, metadata, [], show_progress)


def settings_hash(meta):
    keys = ("split", "inputs", "solver", "seed", "angles", "timeout_s", "solver_budget_s",
            "jobs", "requested_jobs", "solver_parameters", "compare_run")
    if "shard" in meta:
        keys += ("shard", "batch_id")
    settings = json.dumps({k: meta[k] for k in keys}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(settings.encode()).hexdigest()


def scoring_code(hashes):
    return {name: value for name, value in hashes.items()
            if name.startswith("nesting/") or name in ("main.py", "experiments/bench.py", "experiments/run_state.py")}


def resume_benchmark(run, show_progress=True):
    if not (run / "run.json").is_file():
        raise ValueError(f"Missing run.json in {run}")
    with run_lock(run):
        meta = read_json(run / "run.json")
        if "shard_runs" in meta:
            raise ValueError("Merged runs are read-only. Resume the original shards instead.")
        if meta.get("checkpoint_version") != 1:
            raise ValueError("This run predates per-case checkpoints. Start a new benchmark to enable resume.")
        if meta["settings_sha256"] != settings_hash(meta):
            raise ValueError("Saved benchmark settings changed. Restore run.json or start a new run.")
        if not (run / "cases").is_dir():
            raise ValueError("Missing checkpoint directory for this run")
        inputs = partition(split_inputs(meta["split"]), meta.get("shard"))
        if inputs != meta["inputs"] or input_digests(inputs) != meta["input_sha256"]:
            raise ValueError("Resume requires the original split and input contents")
        rows = load_cases(run, inputs, meta["input_sha256"], FIELDS)
        if len(rows) < len(inputs):
            if scoring_code(code_hashes()) != scoring_code(meta["code_sha256"]):
                raise ValueError("Benchmark, solver or checker code changed. Restore that version or start a new run.")
            if (checksum(ROOT / "uv.lock") != meta["uv_lock_sha256"] or
                    platform.python_version() != meta["python"] or library_versions() != meta["libraries"]):
                raise ValueError("Python or dependencies changed. Restore the original environment or start a new run.")
            params = meta["solver_parameters"]
            if params.get("num_workers_requested") == "auto":
                count, capacity = resolve_workers("auto", min(meta["requested_jobs"], len(inputs)))
                jobs = min(meta["requested_jobs"], len(inputs), capacity)
                if (count, jobs) != (params["num_workers"], meta["jobs"]):
                    raise ValueError(f"Auto now selects {count} workers x {jobs} jobs, originally "
                                     f"{params['num_workers']} workers x {meta['jobs']} jobs. Start a new run.")
        print(f"Resume: {run} | {len(rows)}/{len(inputs)} saved | {len(inputs)-len(rows)} pending", flush=True)
        return run_pending(run, meta, rows, show_progress)


def run_pending(run, meta, rows, show_progress):
    split, inputs, solver = meta["split"], meta["inputs"], meta["solver"]
    seed, angles, timeout, jobs = meta["seed"], meta["angles"], meta["timeout_s"], meta["jobs"]
    parameters = meta["solver_parameters"]
    num_workers = parameters.get("num_workers")
    initial = len(rows)
    completed = {r["input"] for r in rows}
    pending = iter(name for name in inputs if name not in completed)
    pause = Pause()
    interactive = show_progress and sys.stderr.isatty()
    # On a narrow terminal let status lines wrap naturally above the overall bar.
    case_bars = interactive and shutil.get_terminal_size().columns >= 140
    monitor = RunMonitor(run, meta, rows)

    def emit(line):
        tqdm.write(line, file=sys.stderr)
        sys.stderr.flush()

    def execute(name):
        path = ROOT / name
        monitor.begin(path.stem)
        with tempfile.TemporaryDirectory(dir=run, prefix=".case-") as scratch:
            stage = Path(scratch)
            output = stage / "placements" / (path.stem + ".json")
            if case_bars:
                with tqdm(desc=f"[{path.stem}] starting", bar_format="{desc}", leave=False,
                          file=sys.stderr, dynamic_ncols=True) as active:
                    row = run_case(path, output, solver, seed, angles, timeout, num_workers,
                                   emit=monitor.observe(path.stem, active.set_description_str), pause=pause)
            else:
                row = run_case(path, output, solver, seed, angles, timeout, num_workers,
                               emit=monitor.observe(path.stem, emit if show_progress else None), pause=pause)
            if pause.abort:
                raise InterruptedCase()
            if row["sha256"] != meta["input_sha256"][name] or checksum_input(path) != row["sha256"]:
                raise ValueError(f"Input changed during benchmark: {name}")
            row["input"] = name
            publish_case(run, stage, row)
            return row

    started = monotonic()
    if show_progress:
        workers = parameters.get("num_workers", "-")
        emit(f"{split} | {len(inputs)} cases | {solver} | seed={seed} | jobs={jobs} | "
             f"workers/case={workers} | limit={timeout:g}s/case | solver budget={0.9 * timeout:g}s")

    restore_csv(run / "results.csv", rows, FIELDS)
    with pause, (run / "results.csv").open("a", encoding="utf-8", newline="") as stream, tqdm(
        total=len(inputs), initial=initial, desc=split, unit="case", file=sys.stderr, dynamic_ncols=True,
        disable=not interactive,
    ) as bar:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)

        def record(row):
            rows.append(row)
            writer.writerow(row)
            stream.flush()
            monitor.record(row)
            if show_progress:
                done = len(rows)
                eta = (monotonic() - started) * (len(inputs) - done) / (done - initial)
                check = row["checker_seconds"]
                check_time = "--" if check is None else f"{check:.3f}s"
                detail = f" | {row['detail']}" if row["detail"] else ""
                emit(f"[{done}/{len(inputs)}] {Path(row['input']).stem} {row['status']} | "
                     f"n={row['n']}/{row['upper_bound']} | WA={row['WA'] / 1e6:.4f} m2 | "
                     f"solve={row['seconds']:.2f}s | checker={check_time} | "
                     f"ETA {tqdm.format_interval(eta)}{detail}")
                bar.update()

        with monitor, ThreadPoolExecutor(max_workers=jobs) as pool:
            active = set()
            while True:
                while not pause.count and len(active) < jobs:
                    name = next(pending, None)
                    if name is None:
                        break
                    active.add(pool.submit(execute, name))
                monitor.publish()
                if not active:
                    break
                finished, active = wait(active, timeout=0.25, return_when=FIRST_COMPLETED)
                for future in finished:
                    try:
                        record(future.result())
                    except InterruptedCase:
                        if not pause.abort:
                            raise

    if len(rows) < len(inputs):
        monitor.publish("paused")
        print(f'Paused: {len(rows)}/{len(inputs)} saved. Resume with --resume "{run}"', flush=True)
        return 130
    # Deterministic final exports regardless of completion order or number of pauses.
    by_input = {row["input"]: row for row in rows}
    rows = [by_input[name] for name in inputs]
    result = finish_run(run, rows, meta)
    monitor.publish("complete")
    return result


def finish_run(run, rows, meta):
    """Publish the same final CSV and scores for serial, resumed and merged runs."""
    restore_csv(run / "results.csv", rows, FIELDS)
    summary = {
        "cases": len(rows),
        "ok": sum(r["status"] == "ok" for r in rows),
        "errors": sum(r["status"] in ("invalid", "error") for r in rows),
        "timeouts": sum(r["status"] == "timeout" for r in rows),
        "total_WA": math.fsum(r["WA"] for r in rows),
        "solver_seconds": math.fsum(r["seconds"] for r in rows),
        "lowest_ratio": [r["input"] for r in sorted(rows, key=lambda r: r["n_over_bound"])[:5]],
    }
    if meta["compare_run"]:
        summary["comparison"] = compare(rows, ROOT / meta["compare_run"])
    write_json(run / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary["cases"] != summary["ok"]
