"""Read a run on disk, including pre-monitor runs and merged exports."""

import csv
from pathlib import Path
from time import time

from nesting.model import read_json
from experiments.telemetry import Sample
from .model import Frame


def saved(run, workers=None):
    meta = read_json(run / "run.json")
    summary = read_json(run / "summary.json")
    with (run / "results.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != summary["cases"] or len(rows) != len(meta["inputs"]):
        raise ValueError(f"Số ca trong CSV và tổng kết không khớp ở {run}")
    nodes = {}
    if workers:
        # merge_runs exports rows in manifest order (the inverse of round-robin).
        if [r["input"] for r in rows] != meta["inputs"]:
            raise ValueError("Thứ tự kết quả đã ghép khác manifest")
        for w in workers:
            sample = Sample(w["count"], shard=w["shard"], status="merged")
            for row in rows[w["index"] - 1::len(workers)]:
                sample.add(row)
            nodes[w["region"]] = sample
    else:
        sample = Sample(len(rows), shard=meta.get("shard", ""), status="complete")
        for row in rows:
            sample.add(row)
        nodes["local"] = sample
    return Frame("LOCAL", f'{meta["solver"]} / {meta["split"]}', "done", nodes,
                 comparison=summary.get("comparison"), output=str(run / "results.csv"))


class Local:
    def __init__(self, path):
        self.run = Path(path)

    def read(self):
        run = self.run
        if (run / "summary.json").exists():
            return saved(run)
        meta = read_json(run / "run.json")
        if (run / ".live.json").exists():
            sample = Sample(**read_json(run / ".live.json"))
            if sample.status == "running" and time() - sample.updated > 10:
                sample.status = "stale"
        else:
            sample = Sample(len(meta["inputs"]), meta["jobs"], status="saved")
            for marker in (run / "cases").glob("*.json"):
                sample.add(read_json(marker))
        return Frame("LOCAL", f'{meta["solver"]} / {meta["split"]}', sample.status, {"local": sample})
