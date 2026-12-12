"""Live, per-case solver status on stderr. The native Sparrow worker is a separate process."""

import sys
from threading import Event, Lock, Thread
from time import monotonic

import psutil


class CaseProgress:
    def __init__(self, name, budget):
        self.name = name
        self.budget = budget
        self.stage = "starting"
        self.best = None
        self.parent = psutil.Process()
        self.native = None
        self.resources = "CPU -- | RAM --"
        self.lock = Lock()
        self.stop = Event()
        self.thread = Thread(target=self._monitor, daemon=True)

    def __enter__(self):
        self.start = self.last_print = monotonic()
        self._sample(first=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join()

    def worker(self, pid):
        with self.lock:
            self.native = None
            if pid is not None:
                try:
                    self.native = psutil.Process(pid)
                    self.native.cpu_percent()  # establish the baseline for the next sample
                except (psutil.Error, OSError):
                    pass

    def _sample(self, first=False):
        cpu = 0
        rss = 0
        try:
            for process in (self.parent, self.native):
                if process is not None:
                    cpu += process.cpu_percent()
                    rss += process.memory_info().rss
            percent = "--" if first else f"{cpu:.0f}%"
            self.resources = f"CPU {percent} | RAM {rss / 2**20:.0f} MiB"
        except (psutil.Error, OSError):
            self.resources = "CPU -- | RAM --"

    def _print(self):
        elapsed = monotonic() - self.start
        remaining = max(0, self.budget - elapsed)
        best = self.best if self.best is not None else "--"
        print(f"[{self.name}] {self.stage} | best={best} | {elapsed:.1f}s elapsed | "
              f"{remaining:.1f}s left (solver) | {self.resources}", file=sys.stderr, flush=True)
        self.last_print = monotonic()

    def update(self, stage, best=None):
        with self.lock:
            self.stage = stage
            if best is not None:
                self.best = best
            self._print()

    def _monitor(self):
        while not self.stop.wait(1):
            with self.lock:
                self._sample()
                if monotonic() - self.last_print >= 5:
                    self._print()
