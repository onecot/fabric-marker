<div align="center">

# Fabric Marker

**Automated 2D garment marker-making optimizer, independent geometric checker, and distributed benchmarking suite** — built for [HCMIU IT Hackathon 2026](https://www.facebook.com/cseiu.info/posts/pfbid02wCrXrhiQM6SquwrbJYsduvcys6bioWCQpVRwWhgfqvQaW19SGbuUqWA7LW2nUcWQl).

[Architecture](docs/architecture.md) · [Benchmarks](docs/benchmarks.md) · [Usage](docs/usage.md) · [Problem Spec](docs/problem.md) · [Team](docs/contributions.md)

[![CI](https://github.com/onecot/fabric-marker/actions/workflows/ci.yml/badge.svg)](https://github.com/onecot/fabric-marker/actions/workflows/ci.yml)
![Python 3.14+](https://img.shields.io/badge/Python-3.14%2B-3776AB?style=flat&logo=python&logoColor=white)
![Rust spyrrow](https://img.shields.io/badge/Rust-spyrrow%200.10-0F766E?style=flat&logo=rust&logoColor=white)
![V5.1 Utilization](https://img.shields.io/badge/V5.1%20Util-79.53%25-4338CA?style=flat)
![Checker Valid](https://img.shields.io/badge/Checker%20Valid-1000%2F1000-047857?style=flat)

</div>

---

## Overview

**Fabric Marker** solves the apparel cutting-room **2D irregular kit-nesting** problem ([official problem statement](https://docs.google.com/document/d/1njmnKPSuhtUYkZwaulVTtCOkXdtalkSG/edit?usp=sharing)): arrange as many **complete garment kits** (concave polygons and exact circles) as possible onto a `6,000 × 1,500 mm` fabric roll with continuous rotation ($0^\circ\text{–}360^\circ$), no flipping, and at least **`1.0 mm` pairwise knife clearance**. While the formal optimization objective minimizes unused area (Waste Area), results are reported primarily by **fabric utilization (`util %`)**.

## V5.1 Results

Verified with the independent geometric checker ([`nesting/checker.py`](nesting/checker.py)) across all splits (`seed=0`, `108 s` solver budget, `120 s` subprocess timeout):

| Split | Cases | Fabric Util | Complete Kits | Checker Valid | Tracked Artifact |
|---|---:|---:|---:|---:|---|
| **`train`** (`9,000 m²`) | 1,000 | **79.53%** | **18,466** | **1,000 / 1,000** | [`v5.1/train`](experiments/baselines/v5.1/train/summary.json) |
| **`dev-hard`** (`1,611 m²`) | 179 | **80.24%** | **3,818** | **179 / 179** | [`v5.1/dev-hard`](experiments/baselines/v5.1/dev-hard/summary.json) |

Full solver progression (`shelf` → `sparrow-hybrid` → `v4.1`–`v4.3` → `v5.0`–`v5.3`) and timing breakdowns live in [`docs/benchmarks.md`](docs/benchmarks.md).

## Marker Preview

Verified **V5.1** cutting markers on two multi-piece irregular garment kits (`86.8%` and `86.5%` fabric utilization, `0` overlaps):

![V5.1 Garment Marker Layouts](docs/assets/demo-preview.png)

## Architecture

![Fabric Marker System Architecture](docs/assets/architecture.png)

- **Multi-stage V5.1 engine:** Pairs adaptive interlocking strip packing and convex Minkowski NFP scanline gap-rescue (`nesting/solvers/ordered.py`, `scanline.py`) with checker-gated Rust `spyrrow` iterative $n+1$ refinement (`v4.py`, `sparrow_hybrid.py`).
- **Independent geometric gate:** Reconstructs exact transformed vertices from templates and verifies rigid-transform accuracy ($\le 10^{-6}\text{ mm}$), sheet bounds, kit multiplicity, and `≥ 1.0 mm` pairwise clearance (`nesting/checker.py`).
- **End-to-end experimentation:** Ships crash-safe resumable benchmarks, offline interactive HTML dashboards (`report`, `comparison`, `failures`), SVG rendering/animation, a read-only TUI monitor, and an 8-VM Azure runner (`experiments/`).

## Quickstart & Testing

Requires **Python 3.14+** and [`uv`](https://docs.astral.sh/uv/):

```bash
# Install dependencies + native Rust spyrrow engine
uv sync --locked --extra sparrow

# Solve, validate, and render a tracked synthetic case
uv run --locked --extra sparrow main.py solve experiments/cases/concave.json --solver v5.1 --budget 10 -o runs/out.json
uv run main.py check experiments/cases/concave.json runs/out.json
uv run main.py render experiments/cases/concave.json runs/out.json -o runs/out.svg

# Preview the read-only terminal monitor offline
uv run main.py monitor demo --suite v51-train --once

# Run tests and linter
uv run --locked --extra sparrow python -m unittest discover -s tests -v
uvx ruff check .
```

See [`docs/usage.md`](docs/usage.md) for local resumable benchmarking, offline HTML reports, and multi-region Azure runs.

## Repo Map

| Path | Description |
|---|---|
| [`main.py`](main.py) | Unified CLI (`solve`, `check`, `render`, `bench`, `merge`, `report`, `monitor`) |
| [`nesting/`](nesting/) | Data model, 14 registered solvers (`v5.1` flagship), independent checker, SVG renderer |
| [`experiments/`](experiments/) | Resumable benchmarker, offline HTML dashboards, TUI monitor, Azure 8-VM runner, tracked baselines & synthetic cases |
| [`tests/`](tests/) | Unit and regression test suite (`145` tests locally; dataset-independent tests run automatically in CI) |
| [`docs/`](docs/) | [Architecture](docs/architecture.md), [Benchmarks](docs/benchmarks.md), [Usage](docs/usage.md), [Problem Spec](docs/problem.md), [Team & Contributions](docs/contributions.md) |

## Acknowledgements & References

- Built by **Le Minh Tan** ([`@onecot`](https://github.com/onecot)) and **Nguyen Dang Quoc Thinh** ([`@vngthin`](https://github.com/vngthin)) for [HCMIU IT Hackathon 2026](https://www.facebook.com/cseiu.info/posts/pfbid02wCrXrhiQM6SquwrbJYsduvcys6bioWCQpVRwWhgfqvQaW19SGbuUqWA7LW2nUcWQl) — see [`docs/contributions.md`](docs/contributions.md) for the git-verified breakdown.
- Stage 2 refinement integrates **[Sparrow](https://github.com/JeroenGar/sparrow) / [`spyrrow`](https://pypi.org/project/spyrrow/)** (Gardeyn et al., 2025, [arXiv:2509.13329](https://arxiv.org/abs/2509.13329)); exact geometric verification builds on **[Shapely](https://shapely.readthedocs.io/) / GEOS** and **NumPy**.
- Full bibliography (Bennell & Oliveira 2008, Umetani et al. 2009, Gardeyn et al. 2025, Wang et al. 2026, and garment-marker studies) is listed in [`docs/architecture.md`](docs/architecture.md#4-references).
