"""Shared, deterministic Azure assignments for train and dev-hard runs."""

import json

from experiments import bench
from nesting.solvers import SOLVER_PARAMETERS, WORKER_SOLVERS

SOLVERS = ("sparrow-hybrid", "py-strip-v3", "hybrid-v3-ee")
SUITES = {"classic": SOLVERS, "v4": ("v4.1", "v4.2", "v4.3"),
          "pilot": ("v4.3", "v4.4", "v5.0"),
          "v5": ("v5.1", "v5.2", "v5.3"),
          "v51-train": ("v5.1",)}
VM_SIZES = {
    "indiasouthcentral": "Standard_D4as_v4",
    "indonesiacentral": "Standard_D4as_v4",
    "malaysiawest": "Standard_D4s_v4",
    "japaneast": "Standard_D4as_v4",
}
EXTRA_SIZES = {
    "indiasouthcentral": "Standard_E2as_v4",
    "indonesiacentral": "Standard_D2s_v4",
    "malaysiawest": "Standard_D2ds_v4",
    "japaneast": "Standard_D2s_v4",
}
REGIONS = tuple(VM_SIZES)
PARTS = len(REGIONS) * 3
TRAIN_COUNT = 1000
PILOT_COUNT = 179
TIMEOUT = 120
NATIVE_WORKERS = 2
SEED = 0


def suite_for(solvers):
    for name, expected in SUITES.items():
        if solvers in (expected, list(expected)):
            return name
    raise ValueError("Unknown Azure solver suite or order")


def order(part, solvers=SOLVERS):
    start = (part - 1) % len(solvers)
    return solvers[start:] + solvers[:start]


def shard(part):
    return f"{part}/{PARTS}"


def split_for(solvers):
    return "dev-hard" if suite_for(solvers) in ("pilot", "v5") else "train"


def input_count(solvers):
    return PILOT_COUNT if split_for(solvers) == "dev-hard" else TRAIN_COUNT


def machines(solvers=SOLVERS):
    total = input_count(solvers)
    # Keep a region's original 1/4 of the manifest on its two machines.
    for offset, sizes in enumerate((VM_SIZES, EXTRA_SIZES)):
        for i, region in enumerate(REGIONS, 1):
            index = i + offset * len(REGIONS)
            parts = [i, i + len(REGIONS)] if not offset else [i + 2 * len(REGIONS)]
            count = sum(len(range(p - 1, total, PARTS)) for p in parts)
            yield dict(index=index, name=f"nest-{index}", region=region, size=sizes[region],
                       parts=parts, shard=",".join(map(str, parts)) + f"/{PARTS}",
                       cpus=len(parts) * NATIVE_WORKERS, inputs=count, count=count * len(solvers))


def plan(solvers=SOLVERS):
    split = split_for(solvers)
    inputs = bench.split_inputs(split)
    if len(inputs) != input_count(solvers):
        raise ValueError(f"Unexpected {split} input count")
    if split == "dev-hard":
        dev, hard = bench.split_inputs("dev"), bench.split_inputs("hard")
        if (inputs != list(dict.fromkeys(dev + hard)) or len(dev) != 100 or len(hard) != 82
                or not set(inputs).issubset(bench.split_inputs("train"))):
            raise ValueError("Expected dev plus hard train cases in manifest order")
    return list(machines(solvers))


def check_run(meta, batch_id, part, solver, split="train"):
    """Enforce the same input, budget and native worker settings on resume and collection."""
    params = dict(SOLVER_PARAMETERS[solver])
    if solver in WORKER_SOLVERS:
        params["num_workers"] = NATIVE_WORKERS
    expected = dict(batch_id=batch_id, split=split, shard=shard(part), solver=solver, seed=SEED,
                    timeout_s=TIMEOUT, solver_budget_s=TIMEOUT * 0.9, angles={}, jobs=1,
                    requested_jobs=1, solver_parameters=json.loads(json.dumps(params)),
                    inputs=bench.partition(bench.split_inputs(split), shard(part)))
    wrong = [k for k, value in expected.items() if meta.get(k) != value]
    if wrong or meta.get("settings_sha256") != bench.settings_hash(meta):
        raise ValueError(f"Inconsistent {shard(part)} {solver} settings: {wrong or 'settings_sha256'}")
