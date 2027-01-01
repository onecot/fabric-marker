# Usage & CLI Guide

## Prerequisites & Installation

Requires **Python 3.14+** and [`uv`](https://docs.astral.sh/uv/).

```bash
# Core dependencies (Python solvers, checker, renderer, dashboards, tests)
uv sync --locked

# Include native Rust spyrrow engine (required for v4.2+, v5.x, and sparrow-* solvers)
uv sync --locked --extra sparrow
```

## Solve, Validate, and Render a Single Case

Tracked synthetic test cases live in [`experiments/cases/`](../experiments/cases/) (`official.json`, `concave.json`, `many_vertices.json`, `oversize_collinear.json`).

```bash
# Solve a case with V5.1 (10-second budget, deterministic seed 0)
uv run --locked --extra sparrow main.py solve experiments/cases/concave.json \
  --solver v5.1 --budget 10 --seed 0 -o runs/concave-out.json

# Validate output JSON with the independent geometric checker
uv run main.py check experiments/cases/concave.json runs/concave-out.json

# Render layout to SVG (violations highlighted in red if any)
uv run main.py render experiments/cases/concave.json runs/concave-out.json \
  -o runs/concave-out.svg
```

Common flags on `solve`:
- `--solver NAME` — any solver in [`nesting/solvers/__init__.py`](../nesting/solvers/__init__.py) (default: `shelf`)
- `--budget SECONDS` — solver time budget in `(0, 120]` seconds (default: `108`)
- `--num-workers auto|N` — worker threads/processes for V4/V5 and native Sparrow solvers
- `--rotate PIECE_ID=DEGREES` — pin a piece to a fixed angle (repeatable)
- `--solver-log PATH` — export stage-by-stage timing and attempt diagnostics JSON

## Local Benchmarks, Resume & Offline HTML Reports

Fixed case lists live in [`experiments/splits/`](../experiments/splits/) (`smoke`, `dev`, `hard`, `dev-hard`, `train`). Splits referencing `dataset/train/*.json` require placing the external dataset checkout at `dataset/`.

```bash
# Run a benchmark split with isolated per-case subprocesses and checkpointing
uv run --locked --extra sparrow main.py bench \
  --split dev-hard --solver v5.1 --jobs 2 --num-workers 2 \
  --compare experiments/baselines/v5.1/dev-hard

# Resume an interrupted run (reuses saved settings & verifies code/input hashes)
uv run --locked --extra sparrow main.py bench --resume runs/<run-dir>

# Merge completed shards in deterministic split order
uv run main.py merge runs/part1 runs/part2 -o runs/merged

# Generate a self-contained offline HTML report (with optional baseline comparison)
uv run main.py report runs/<run-dir> \
  --compare experiments/baselines/shelf/train \
  -o runs/report.html
```

## Live Terminal Monitor (TUI)

Inspect benchmark progress without touching running processes, or preview the dashboard offline with simulated multi-VM telemetry:

```bash
# Offline simulated dashboard for the 1,000-case V5.1 Azure suite
uv run main.py monitor demo --suite v51-train

# Single plain-text snapshot (CI / non-interactive terminals)
uv run main.py monitor demo --suite v5 --once

# Watch a local benchmark run or live Azure batch
uv run main.py monitor local runs/<run-dir>
uv run main.py monitor azure <batch-id>
```

## Distributed Azure Benchmarking

The Azure orchestrator (`experiments/azure.py`) provisions or reuses 8 multi-region VMs (24 vCPU across 12 deterministic shards) with automatic idle/completion deallocation:

```bash
# Inspect deterministic shard plan offline (zero cloud calls)
uv run --locked --extra sparrow python -m experiments.azure plan --suite v51-train

# Preflight quota & subscription checks (add --reuse <owner-batch> to reuse deallocated VMs)
uv run --locked --extra sparrow python -m experiments.azure check --suite v51-train

# Launch paid cloud batch (explicit --execute required)
uv run --locked --extra sparrow python -m experiments.azure start --suite v51-train --execute

# Wait for shards, verify Blob checksums, merge results, and generate report.html
uv run --locked --extra sparrow python -m experiments.azure collect <batch-id> --wait
```

Available `--suite` presets: `v51-train` (`v5.1` × 1,000), `v5` (`v5.1`–`v5.3` × 179), `pilot` (`v4.3`, `v4.4`, `v5.0` × 179), `v4` (`v4.1`–`v4.3` × 1,000), and `classic` (`sparrow-hybrid`, `py-strip-v3`, `hybrid-v3-ee` × 1,000).

## Running Tests & Linting

```bash
# Run the full unittest suite (dataset-specific tests auto-skip when dataset/ is absent)
uv run --locked --extra sparrow python -m unittest discover -s tests -v

# Lint with Ruff
uvx ruff check .
```
