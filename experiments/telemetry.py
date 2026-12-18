"""Small, replaceable snapshots. Only checkpoints and final exports are authoritative."""

from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import Lock
from time import monotonic, time

import psutil

from nesting.model import write_json


@dataclass
class Sample:
    total: int
    jobs: int = 1
    shard: str = ""
    batch_id: str = ""
    status: str = "running"
    updated: float = 0
    done: int = 0
    ok: int = 0
    errors: int = 0
    timeouts: int = 0
    wa: float = 0
    area: float | None = 0
    seconds: float = 0
    cpu: float | None = None
    ram: float | None = None
    active: dict = field(default_factory=dict)
    events: list = field(default_factory=list)
    solvers: dict = field(default_factory=dict)
    remaining_s: float | None = None

    @property
    def scored(self):
        return self.ok + self.errors + self.timeouts

    @property
    def eta(self):
        if self.done == self.total:
            return 0
        if self.solvers:
            return self.remaining_s if self.status == "running" else None
        if self.status == "running" and self.scored:
            return (self.total - self.done) * self.seconds / self.scored / self.jobs

    def add(self, row):
        self.done += 1
        self.ok += row["status"] == "ok"
        self.timeouts += row["status"] == "timeout"
        self.errors += row["status"] in ("invalid", "error")
        self.seconds += float(row["seconds"]) + float(row.get("checker_seconds") or 0)
        self.wa += float(row["WA"])
        # L and W are integers. Old CSVs only store WA and the fraction used.
        if self.area is not None:
            waste = 1 - float(row["util"])
            self.area = self.area + round(float(row["WA"]) / waste) if waste > 0 else None

    def include(self, solver, sample):
        """Add one part to its VM, keeping solver scores separate."""
        counts = self.solvers.setdefault(solver, dict(total=0, done=0, ok=0, errors=0, timeouts=0,
                                                     wa=0, area=0, seconds=0))
        counts["total"] += sample.total
        for field_name in ("done", "ok", "errors", "timeouts", "wa", "seconds"):
            value = getattr(sample, field_name)
            counts[field_name] += value
            setattr(self, field_name, getattr(self, field_name) + value)
        counts["area"] = counts["area"] + sample.area if None not in (counts["area"], sample.area) else None
        self.area = self.area + sample.area if None not in (self.area, sample.area) else None


class RunMonitor:
    """The bench coordinator publishes at most once per second. No network in the solver."""

    def __init__(self, run, meta, rows):
        self.path = run / ".live.json"
        self.lock = Lock()
        self.last = None
        self.sample = Sample(len(meta["inputs"]), meta["jobs"], meta.get("shard", ""),
                             meta.get("batch_id") or "")
        for row in rows:
            self.sample.add(row)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *_):
        if exc_type:
            self.publish("failed")

    def begin(self, name):
        with self.lock:
            self.sample.active[name] = dict(stage="running", best=None, started=time())

    def observe(self, name, emit):
        if emit is None:
            return None

        def forward(line):
            emit(line)
            prefix = f"[{name}] "
            if not line.startswith(prefix):
                return
            stage, _, rest = line[len(prefix):].partition(" | best=")
            best = rest.partition(" | ")[0]
            with self.lock:
                case = self.sample.active[name]
                case["stage"] = stage[:120]
                if best.isdecimal() and len(best) < 12:
                    case["best"] = int(best)

        return forward

    def record(self, row):
        name = Path(row["input"]).stem
        s = self.sample
        with self.lock:
            s.active.pop(name, None)
            s.add(row)
            message = f"{name}  {row['status']}  n={row['n']}/{row['upper_bound']}  {row['seconds']:.1f}s"
            s.events = [*s.events[-5:], (time(), message)]

    def publish(self, state=None):
        now = monotonic()
        if not state and self.last is not None and now - self.last < 1:
            return
        s = self.sample
        try:
            cpu = psutil.cpu_percent()
            s.cpu = cpu if self.last is not None else None
            s.ram = psutil.virtual_memory().percent
        except (psutil.Error, OSError):
            s.cpu = s.ram = None
        self.last = now
        with self.lock:
            s.updated = time()
            if state:
                s.status = state
                s.active.clear()
                s.cpu = s.ram = None
            data = asdict(s)
        try:
            write_json(self.path, data)
        except (OSError, ValueError):
            pass  # A busy snapshot file must never interrupt checkpoint publication.
