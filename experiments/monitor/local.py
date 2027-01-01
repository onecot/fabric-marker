"""Read a run on disk, including pre-monitor runs and merged exports."""

import csv
from pathlib import Path
from time import time

from experiments.telemetry import Sample
from nesting.model import read_json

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


def saved_comparison(merged, batch, events, phase):
    from experiments.azure_plan import PARTS

    nodes = {w["name"]: Sample(w["count"], jobs=len(w["parts"]), shard=w["shard"], status="merged")
             for w in batch["workers"]}
    for solver in batch["solvers"]:
        folder = merged / solver
        meta = read_json(folder / "run.json")
        with (folder / "results.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        if meta["batch_id"] != batch["id"] or meta["solver"] != solver or [r["input"] for r in rows] != meta["inputs"]:
            raise ValueError(f"Invalid merged CSV: {solver}")
        for w in batch["workers"]:
            sample = Sample(w["inputs"])
            for part in w["parts"]:
                for row in rows[part - 1::PARTS]:
                    sample.add(row)
            if sample.done != sample.total:
                raise ValueError(f"Incomplete {solver} on VM {w['index']}")
            nodes[w["name"]].include(solver, sample)
    report = merged.parent / "report.html"
    labelled = {f"{w['index']} {w['region']}": nodes[w["name"]] for w in batch["workers"]}
    comparison = None
    if phase == "done":
        data = read_json(merged.parent / "comparison.json")
        if len(batch["solvers"]) == 1:
            comparison = read_json(merged / batch["solvers"][0] / "summary.json").get("comparison")
        else:
            comparison = dict(solvers=batch["solvers"], pairs=data["pairs"])
    return Frame("AZURE", batch["id"], phase, labelled, events, comparison,
                 output=str(report) if report.is_file() else "")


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
