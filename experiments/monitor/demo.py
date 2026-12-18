"""A finite accelerated replay. No manifests, files, credentials or solver calls."""

from time import time

from experiments.azure import REGIONS, TRAIN_COUNT
from experiments.telemetry import Sample
from .model import Frame


PARTS = len(REGIONS)
STEPS = {
    0: ("pack", "Đóng gói mã và 1.000 input"),
    1: ("upload", "Đang gửi gói nguồn lên Blob"),
    2: ("provision", f"Đang cấp {PARTS} máy"),
    3: ("launch", "Đang cài môi trường"),
    4: ("run", f"Bắt đầu {PARTS} phần, mỗi máy chạy 2 ca"),
    10: ("run", "Chậm cập nhật từ malaysiawest"),
    12: ("run", "Đã kết nối lại malaysiawest"),
    22: ("ready", f"Đã nhận đủ {PARTS} checksum trên Blob"),
    23: ("download", f"Đang tải và xác minh {PARTS} gói"),
    24: ("merge", "Ghép theo thứ tự manifest"),
    25: ("report", "So điểm với Shelf"),
    26: ("done", "Đã lưu kết quả mô phỏng"),
}


class Demo:
    def __init__(self, start=0):
        self.tick = start

    def read(self):
        t = min(self.tick, max(STEPS))
        self.tick += 1
        now = time()
        events = [(now - (t - i) * 60, "local", msg) for i, (_, msg) in STEPS.items() if i <= t]
        phase = STEPS[max(i for i in STEPS if i <= t)][0]
        nodes = {}
        for i, region in enumerate(REGIONS):
            stale = i == 2 and t in (10, 11)
            k = 9 if stale else t
            total = len(range(i, TRAIN_COUNT, PARTS))
            n = min(total, total * max(0, k - 4) // (18 - i % 3))
            age = (t - k) * 120 + 4 + i
            status = ("waiting", "upload", "provision", "installing")[t] if t < 4 else "running"
            if stale:
                status = "stale"
            if n == total:
                status = "merged" if t >= 25 else "verified" if t >= 24 else "uploaded"
            timeout = int(i == 3 and n >= 80)
            error = int(i == 1 and n >= 150)
            s = Sample(total, 2, f"{i+1}/{PARTS}", status=status, updated=now - age,
                       done=n, ok=n-timeout-error, errors=error, timeouts=timeout,
                       area=n*9e6, wa=(n-timeout-error)*(1.79+i*.05)*1e6 + (timeout+error)*9e6,
                       seconds=n*(108-i*3))
            if status in ("running", "stale"):
                s.cpu, s.ram = 87 + (k * 3 + i) % 13, 18 + (i + k) % 7
                for j in range(n, min(n + 2, total)):
                    best = 5 + (j + i) % 18
                    stage = f"Sparrow target={best+1} attempt=1" if j % 3 else "v2: compacting strips"
                    s.active[f"set_{j*PARTS+i:06}"] = dict(stage=stage, best=best, started=s.updated-(13*j+7*i)%105)
                if n:
                    s.events = [(s.updated, f"set_{(n-1)*PARTS+i:06}  ok  n={5+(n-1+i)%18}  {108-i*3}s")]
            nodes[region] = s
        comparison = dict(wins=962, ties=34, losses=4, delta_WA=-1.81e9) if t == 26 else None
        return Frame("DEMO · MÔ PHỎNG", "sparrow-hybrid / train", phase, nodes, events,
                     comparison, "merged/results.csv  (mô phỏng)" if t == 26 else "", now)
