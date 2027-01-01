"""A finite accelerated replay. No manifests, files, credentials or solver calls."""

from itertools import combinations
from time import time

from experiments.azure_plan import PARTS, SOLVERS, input_count, machines, order, split_for
from experiments.telemetry import Sample

from .model import Frame

STEPS = {
    0: ("pack", "Đóng gói mã và 1.000 input"),
    1: ("upload", "Đang gửi gói nguồn lên Blob"),
    2: ("provision", "Đang cấp 8 máy"),
    3: ("launch", "Đang cài môi trường"),
    4: ("run", f"Bắt đầu {PARTS} phần trên 8 máy"),
    10: ("run", "Chậm cập nhật từ malaysiawest"),
    12: ("run", "Đã kết nối lại malaysiawest"),
    22: ("ready", "Đã nhận đủ 8 checksum trên Blob"),
    23: ("download", "Đang tải và xác minh 8 gói"),
    24: ("merge", "Ghép theo thứ tự manifest"),
    25: ("report", "Đang xuất báo cáo"),
    26: ("done", "Đã lưu kết quả mô phỏng"),
}


def final_comparison(nodes, solvers=SOLVERS):
    # Demo layouts tie except for the two penalties on distinct inputs.
    wasted, penalties = [], []
    for solver in solvers:
        scores = [node.solvers[solver] for node in nodes.values()]
        wasted.append(sum(s["wa"] for s in scores))
        penalties.append(sum(s["errors"] + s["timeouts"] for s in scores))
    pairs = [dict(a=a, b=b, wins=penalties[b], losses=penalties[a],
                  ties=input_count(solvers)-penalties[a]-penalties[b], delta_WA=wasted[a]-wasted[b])
             for a, b in combinations(range(len(solvers)), 2)]
    return dict(solvers=solvers, pairs=pairs)


class Demo:
    def __init__(self, start=0, solvers=SOLVERS):
        self.solvers = solvers
        self.workers = list(machines(solvers))
        self.count = input_count(solvers)
        self.tick = start

    def read(self):
        t = min(self.tick, max(STEPS))
        self.tick += 1
        now = time()
        events = [(now - (t - i) * 60, "local", msg) for i, (_, msg) in STEPS.items() if i <= t]
        events[0] = (events[0][0], "local", f"Đóng gói mã và {self.count} input")
        phase = STEPS[max(i for i in STEPS if i <= t)][0]
        nodes = {}
        for i, worker in enumerate(self.workers):
            stale = i == 2 and t in (10, 11)
            k = 9 if stale else t
            total = worker["count"]
            n = min(total, total * max(0, k - 4) // (18 - i % 3))
            age = (t - k) * 120 + 4 + i
            status = ("waiting", "upload", "provision", "installing")[t] if t < 4 else "running"
            if stale:
                status = "stale"
            if n == total:
                status = "merged" if t >= 25 else "verified" if t >= 24 else "uploaded"
            s = Sample(total, len(worker["parts"]), worker["shard"], status=status, updated=now-age)
            for part in worker["parts"]:
                count = len(range(part-1, self.count, PARTS))
                progress = len(self.solvers) * count * max(0, k-4) // (18 - i % 3)
                for j, solver in enumerate(order(part, self.solvers)):
                    done = max(0, min(count, progress - j * count))
                    timeout = int(part == 4 and j == 0 and done >= 40)
                    error = int(part == 2 and j == 1 and done >= 40)
                    seconds = 24 if solver in ("py-strip-v3", "v4.1") else 105
                    s.include(solver, Sample(count, done=done, ok=done-timeout-error, errors=error,
                              timeouts=timeout, area=done*9e6, wa=(done-error-timeout)*(1.79+i*.05)*1e6
                              + (timeout+error)*9e6, seconds=done*seconds))
                    if s.status in ("running", "stale") and j*count <= progress < (j+1)*count:
                        case = f"set_{done*PARTS+part-1:06}"
                        stage = "v3: filling pockets" if seconds == 24 else "Sparrow target=14 attempt=1"
                        if solver == "v4.1":
                            stage = "v4: 1B full + focused"
                        s.active[case] = dict(stage=stage, solver=solver, part=part, best=13, started=s.updated-12)
                        s.events.append((s.updated, f"{case} · {solver}"))
            if status in ("running", "stale"):
                s.cpu, s.ram = 87 + (k*3+i) % 13, 18 + (i+k) % 7
                s.remaining_s = (s.total-s.done)*79/s.jobs
            nodes[f"{worker['index']} {worker['region']}"] = s
        return Frame("DEMO · MÔ PHỎNG", f"{len(self.solvers)} solver / {split_for(self.solvers)}", phase, nodes, events,
                     final_comparison(nodes, self.solvers) if t == 26 else None, "report.html  (mô phỏng)" if t == 26 else "", now)
