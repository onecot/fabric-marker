"""Read orchestration events on this machine and worker snapshots from private blobs."""

import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from time import monotonic, time

from experiments import azure
from experiments.telemetry import Sample
from nesting.model import read_json

from .local import saved, saved_comparison
from .model import Frame


def steps(folder):
    path = folder / "steps.jsonl"
    entries = []
    if path.exists():
        for line in path.read_bytes().splitlines():
            try:
                entries.append(json.loads(line))
            except ValueError:  # The controller may still be appending a line.
                continue
    return entries


def machine(worker):
    return f"{worker['index']} {worker['region']}" if "parts" in worker else worker["region"]


def empty_vm(batch, worker, status="waiting"):
    sample = Sample(worker["count"], jobs=len(worker.get("parts", [1])), shard=worker["shard"], status=status)
    for solver in batch.get("solvers", []):
        sample.include(solver, Sample(worker["inputs"]))
    return sample


def read_worker(batch, worker, previous):
    sample = previous or empty_vm(batch, worker)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "live.json"
            try:
                azure.download(batch, worker, "live.json", file, timeout=12)
            except RuntimeError as exc:
                if "BlobNotFound" not in str(exc):
                    raise
            else:
                live = Sample(**read_json(file))
                if (live.batch_id != batch["id"] or live.shard != worker["shard"]
                        or live.total != worker["count"] or not 0 <= live.scored == live.done <= live.total
                        or live.jobs < 1):
                    raise ValueError("Invalid snapshot")
                if "solvers" in batch and (
                    live.jobs != len(worker["parts"]) or set(live.solvers) != set(batch["solvers"])
                    or any(d["total"] != worker["inputs"] or not 0 <= d["done"] <= d["total"]
                           or d["done"] != d["ok"] + d["errors"] + d["timeouts"] for d in live.solvers.values())
                    or sum(d["done"] for d in live.solvers.values()) != live.done
                ):
                    raise ValueError("Invalid per-solver data")
                sample = live
                if live.status == "running" and time() - live.updated < 100:
                    return live
        # Legacy worker, missing/stale heartbeat, or the solver has finished.
        # Only status.txt carries proof that the final archive was uploaded.
        state = azure.worker_status(batch, worker, timeout=12)
        if re.fullmatch("[0-9a-f]{64}", state):
            return replace(sample, status="uploaded", done=sample.total, active={}, cpu=None, ram=None)
        if state.startswith(("failed", "stopped", "installing")):
            return replace(sample, status=state.split()[0], active={}, cpu=None, ram=None)
        match = re.fullmatch(r"running (\d+)/(\d+)", state)
        if match and int(match[2]) == sample.total:
            status = "uploading" if sample.status == "complete" else "stale" if sample.updated else "saved"
            return replace(sample, status=status, done=max(sample.done, min(int(match[1]), sample.total)))
        return replace(sample, status="waiting")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
        # Retain the last known values without presenting them as live.
        notice = "Không đọc được Blob · kiểm tra Azure CLI, đăng nhập và mạng"
        return replace(sample, status="offline", events=[*sample.events[-5:], (time(), notice)])


class Cloud:
    def __init__(self, batch_id, *, background=False):
        if not re.fullmatch("nest-[0-9a-f]{12}", batch_id):
            raise ValueError("Cần mã lượt Azure có dạng nest-012345abcdef")
        self.batch_id = batch_id
        self.folder = azure.RUNS / batch_id
        if not self.folder.is_dir():
            raise ValueError(f"Không có thư mục {self.folder}")
        self.nodes = {}
        self.next_poll = 0
        self.background = background
        self.pending = {}

    def poll(self, batch):
        # A slow region must not hold up the other rows or local controller events.
        if monotonic() >= self.next_poll and not self.pending:
            pool = ThreadPoolExecutor(max_workers=len(batch["workers"]))
            for worker in batch["workers"]:
                region = machine(worker)
                previous = self.nodes.setdefault(region, empty_vm(batch, worker))
                if previous.status not in ("uploaded", "verified"):
                    self.pending[region] = pool.submit(read_worker, batch, worker, previous)
            pool.shutdown(wait=not self.background)
            self.next_poll = monotonic() + 30
        for region, future in list(self.pending.items()):
            if future.done():
                self.nodes[region] = future.result()
                del self.pending[region]

    def read(self):
        entries = steps(self.folder)
        phase = entries[-1][1] if entries else "run"
        events = [(t, name or "local", text) for t, _, text, name in entries]
        if not (self.folder / "batch.json").exists() and entries:
            return Frame("AZURE", self.batch_id, phase, {}, events)
        batch = azure.local_batch(self.batch_id)
        workers = batch["workers"]
        merged = self.folder / "merged"
        if "solvers" in batch and merged.is_dir():
            return saved_comparison(merged, batch, events, phase)
        if (merged / "summary.json").exists():
            result = saved(merged, workers)
            result.source, result.title, result.events = "AZURE", self.batch_id, events
            if phase in ("report", "collect_failed"):
                result.phase = phase
            return result
        if phase in ("pack", "upload", "provision", "launch", "failed"):
            last = {name: step for _, step, _, name in entries}
            self.nodes = {machine(w): empty_vm(batch, w, last.get(w["name"], "waiting")) for w in workers}
        else:
            self.poll(batch)
            for w in workers:
                name = machine(w)
                s = self.nodes[name]
                if phase in ("download", "merge"):
                    verified = any(step == "download" and vm == w["name"]
                                   for _, step, _, vm in entries)
                    self.nodes[name] = replace(s, status="verified" if verified else "uploaded",
                                               done=s.total, active={}, cpu=None, ram=None)
                elif s.status == "running" and time() - s.updated > 100:
                    self.nodes[name] = replace(s, status="stale")
        if phase == "run" and all(s.status == "uploaded" for s in self.nodes.values()):
            phase = "ready"
        return Frame("AZURE", self.batch_id, phase, self.nodes.copy(), events)
