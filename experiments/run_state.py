"""Per-run writer lock, pause signals and atomic per-case benchmark checkpoints."""

import csv
import os
import signal
import tempfile
from contextlib import contextmanager
from pathlib import Path
from threading import current_thread, main_thread

from nesting.model import read_json, sync_directory, write_json


@contextmanager
def run_lock(run):
    # Keep the inode in place. The OS releases the lock even if the writer dies.
    with (run / ".bench.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError(f"Cannot acquire run lock (another benchmark may be active): {run}") from exc
        yield


class Pause:
    count = 0

    def handle(self, signum, frame):
        self.count += 1
        message = ("Pausing after active cases. Press Ctrl+C again to stop now.\n"
                   if self.count == 1 else "Stopping active cases now.\n")
        os.write(2, message.encode("ascii"))

    @property
    def abort(self):
        return self.count >= 2

    def __enter__(self):
        self.previous = None
        if current_thread() is main_thread():
            self.previous = signal.signal(signal.SIGINT, self.handle)
        return self

    def __exit__(self, *exc):
        if self.previous is not None:
            signal.signal(signal.SIGINT, self.previous)


def load_cases(run, inputs, hashes, fields):
    rows = []
    for name in inputs:
        marker = run / "cases" / (Path(name).stem + ".json")
        if not marker.exists():
            continue
        row = read_json(marker)
        if (not isinstance(row, dict) or set(row) != set(fields) or row["input"] != name
                or row["sha256"] != hashes[name] or row["status"] not in {"ok", "invalid", "error", "timeout"}):
            raise ValueError(f"Invalid checkpoint: {marker}")
        if row["status"] == "ok" and not (run / "placements" / marker.name).is_file():
            raise ValueError(f"Missing checked placement for {name}")
        rows.append(row)
    return rows


def publish_case(run, stage, row):
    # A killed solver may still finish writing to its own staging directory.
    # Only the benchmark holding the run lock publishes artifacts and then the marker.
    filename = Path(row["input"]).stem + ".json"
    if row["status"] == "ok" and not (stage / "placements" / filename).is_file():
        raise ValueError(f"Cannot checkpoint {filename} without its checked placement")
    for relative in (Path("placements") / filename, Path("attempts") / filename,
                     Path("placements") / Path(filename).with_suffix(".errors.json")):
        source, dest = stage / relative, run / relative
        if source.is_file():
            dest.parent.mkdir(exist_ok=True)
            with source.open("rb+") as artifact:
                os.fsync(artifact.fileno())
            source.replace(dest)
            sync_directory(dest.parent)
        elif dest.exists():
            dest.unlink()
            sync_directory(dest.parent)
    write_json(run / "cases" / filename, row, durable=True)


def restore_csv(path, rows, fields):
    # CSV can end with a partial row after interruption. Checkpoints are authoritative.
    fd, name = tempfile.mkstemp(dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
