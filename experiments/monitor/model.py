"""Common input to every panel. Panels never read files or call Azure."""

from dataclasses import dataclass, field
from time import time

from experiments.telemetry import Sample


@dataclass
class Frame:
    source: str
    title: str
    phase: str
    nodes: dict[str, Sample]
    events: list = field(default_factory=list)
    comparison: dict | None = None
    output: str = ""
    now: float = field(default_factory=time)

    @property
    def done(self):
        return sum(s.done for s in self.nodes.values())

    @property
    def total(self):
        return sum(s.total for s in self.nodes.values())

    @property
    def eta(self):
        estimates = [s.eta for s in self.nodes.values()]
        if estimates and None not in estimates:
            return max(estimates)


def duration(seconds):
    if seconds is None:
        return "—"
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    if minutes >= 60:
        return f"{minutes // 60}h{minutes % 60:02}m"
    return f"{minutes}m{seconds:02}s" if minutes else f"{seconds}s"
