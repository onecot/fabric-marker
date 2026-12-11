"""Run the actual CLI in fresh processes and check its serialized output independently."""

import csv
import hashlib
import json
import math
import platform
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

from nesting.checker import validate
from nesting.model import parse_instance, read_json, write_json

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
    "detail",
)


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def run_case(input_path, output_path, solver, seed, angles, timeout):
    instance = parse_instance(read_json(input_path))
    row = {
        "status": "error",
        "n": 0,
        "upper_bound": instance.upper_bound,
        "n_over_bound": 0.0,
        "WA": instance.fabric_area,
        "util": 0.0,
        "sha256": checksum(input_path),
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
    for name, angle in sorted(angles.items()):
        cmd.extend(["--rotate", f"{name}={angle}"])
    start = monotonic()
    try:
        proc = subprocess.run(cmd, timeout=timeout, capture_output=True, text=True, check=False)
    except subprocess.TimeoutExpired:
        row.update(
            status="timeout", seconds=monotonic() - start, detail="solver exceeded wall-clock limit"
        )
        return row
    row["seconds"] = monotonic() - start
    if proc.returncode:
        row["detail"] = proc.stderr.strip() or f"exit {proc.returncode}"
        return row
    try:
        report = validate(instance, read_json(output_path))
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


def compare(rows, previous):
    with (previous / "results.csv").open(encoding="utf-8", newline="") as stream:
        old = {r["input"]: r for r in csv.DictReader(stream)}
    if {r["input"]: r["sha256"] for r in rows} != {k: r["sha256"] for k, r in old.items()}:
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


def benchmark(split, solver, seed, angles, timeout, previous, runs_dir, jobs=1):
    manifest = ROOT / "experiments" / "splits" / f"{split}.txt"
    inputs = manifest.read_text(encoding="utf-8").splitlines()
    if not inputs or len(set(inputs)) != len(inputs):
        raise ValueError("Empty split or repeated inputs")
    runs_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run = Path(tempfile.mkdtemp(prefix=f"{stamp}-{split}-{solver}-", dir=runs_dir))
    print(f"Run: {run}", flush=True)
    (run / "placements").mkdir()
    code = [
        ROOT / "main.py",
        *sorted((ROOT / "nesting").rglob("*.py")),
        *sorted((ROOT / "experiments").glob("*.py")),
    ]
    write_json(
        run / "run.json",
        {
            "split": split,
            "inputs": inputs,
            "solver": solver,
            "seed": seed,
            "angles": angles,
            "timeout_s": timeout,
            "jobs": jobs,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "uv_lock_sha256": checksum(ROOT / "uv.lock"),
            "dataset_commit": commit(ROOT / "dataset"),
            "project_commit": commit(ROOT),
            "code_sha256": {str(p.relative_to(ROOT)): checksum(p) for p in code},
        },
    )

    def execute(name):
        path = ROOT / name
        output = run / "placements" / (path.stem + ".json")
        row = run_case(path, output, solver, seed, angles, timeout)
        row["input"] = name
        return row

    def write_rows(stream_rows, writer, stream):
        for idx, row in enumerate(stream_rows, 1):
            rows.append(row)
            writer.writerow(row)
            stream.flush()
            if idx % 25 == 0:
                print(f"{idx}/{len(inputs)}", flush=True)

    rows = []
    with (run / "results.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        if jobs == 1:
            write_rows((execute(name) for name in inputs), writer, stream)
        else:
            with ThreadPoolExecutor(max_workers=jobs) as pool:
                write_rows(pool.map(execute, inputs), writer, stream)
    summary = {
        "cases": len(rows),
        "ok": sum(r["status"] == "ok" for r in rows),
        "errors": sum(r["status"] in ("invalid", "error") for r in rows),
        "timeouts": sum(r["status"] == "timeout" for r in rows),
        "total_WA": math.fsum(r["WA"] for r in rows),
        "solver_seconds": math.fsum(r["seconds"] for r in rows),
        "lowest_ratio": [r["input"] for r in sorted(rows, key=lambda r: r["n_over_bound"])[:5]],
    }
    if previous:
        summary["comparison"] = compare(rows, previous)
    write_json(run / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary["cases"] != summary["ok"]
