# Benchmarks & Verified Results

All numbers below are computed directly from tracked CSV/JSON artifacts in [`experiments/baselines/`](../experiments/baselines/) and [`docs/experiments/`](experiments/) and verified against the project's independent geometric checker (`nesting/checker.py`, `1.0 mm` pairwise clearance, exact rigid-transform tolerances).

> The formal competition objective minimizes total **Waste Area (WA)** across a test suite. For readability, results below lead with **Fabric Utilization (`Util % = 1 − WA / Total Area`, higher is better)** alongside the formal WA metric.

## 1. Full 1,000-Case Train Split (`9,000 m²` Total Fabric)

Settings for V4/V5 and hybrid solvers: `seed=0`, `108 s` solver budget, `120 s` subprocess hard timeout, `2` workers/case on Linux x86_64 with `Python 3.14` and `spyrrow 0.10.0`.

| Solver | Fabric Util | Complete Kits | Formal WA (m²) | Checker Valid | Source |
|---|---:|---:|---:|---:|---|
| `shelf` (baseline) | 58.27% | 13,573 | 3,755.270 | 1,000 / 1,000 | [`shelf/train`](../experiments/baselines/shelf/train/summary.json) |
| `sparrow-hybrid` | 77.55% | 17,979 | 2,020.081 | 1,000 / 1,000 | [`train-v4.csv`](experiments/train-v4.csv) |
| `v4.1` (strip portfolio) | 79.34% | 18,415 | 1,859.830 | 1,000 / 1,000 | [`train-v4.csv`](experiments/train-v4.csv) |
| `hybrid-v3-ee` | 79.36% | 18,439 | 1,857.787 | 1,000 / 1,000 | [`train-v4.csv`](experiments/train-v4.csv) |
| `py-strip-v3` | 79.43% | 18,442 | 1,851.620 | 1,000 / 1,000 | [`train-v4.csv`](experiments/train-v4.csv) |
| `v4.2` (+ native Sparrow) | 79.43% | 18,435 | 1,851.462 | 1,000 / 1,000 | [`train-v4.csv`](experiments/train-v4.csv) |
| `v4.3` (+ border repair) | 79.44% | 18,437 | 1,850.583 | 1,000 / 1,000 | [`train-v4.csv`](experiments/train-v4.csv) |
| **`v5.1` (adaptive + scanline + Sparrow)** | **79.53%** | **18,466** | **1,842.063** | **1,000 / 1,000** | [`v5.1/train`](../experiments/baselines/v5.1/train/summary.json) |

Head-to-head on the 1,000-case split:
- **`v5.1` vs `shelf`:** 1,000 wins / 0 ties / 0 losses (+21.26 pp utilization, +4,893 kits).
- **`v5.1` vs `v4.3`:** 37 wins / 955 ties / 8 losses (+0.09 pp utilization, +29 kits).

### V5.1 Stage-by-Stage Breakdown & Area Bound (`train`, 1,000 Cases)

Cumulative progress across the three V5.1 stages on the 1,000-case run (`mean 104.56 s/case`, `max 104.98 s/case`, final independent check `0.054 s/case`):

| Stage Completed | Cumulative Util | Cumulative Kits | Gain Over Previous Stage | Formal WA (m²) | Mean Stage Time |
|---|---:|---:|---|---:|---:|
| **Stage 1A — Strip Blueprints** | 75.73% | 17,587 | — | 2,183.893 | 0.44 s/case |
| **Stage 1B — Adaptive Gap-Fill & NFP Scanline** | 79.45% | 18,447 | +860 kits (`684` cases improved) | 1,849.685 | 18.91 s/case |
| **Stage 2 — Native Sparrow Refinement** | **79.53%** | **18,466** | +19 kits (`18` cases improved) | **1,842.063** | 85.00 s/case |

- **Area upper-bound context:** Across the 1,000 cases, the sum of theoretical area-only upper bounds ($\lfloor 9\text{ m}^2 / A_{\text{kit}} \rfloor$, ignoring concavity and the `1.0 mm` gap) is `22,508` kits. V5.1 packs `18,466 / 22,508` (**82.04%** of the area bound): `15` cases finish within `1` kit of the area bound, `149` within `2` kits, and `836` at `≥ 3` kits.
- **Compute trade-off:** Stage 1A + 1B deliver `99.9%` of the final kit count (`18,447 / 18,466`) in `19.35 s/case` on average, while Stage 2 spends ~81% of total runtime to recover `+19` kits on the hardest `1.8%` of cases — pointing to learned/heuristic Stage 2 gating as the clearest next speed optimization.

## 2. V5 Ablation on `dev-hard` (179 Cases, `1,611 m²` Total Fabric)

The `dev-hard` split combines `100` `dev` cases and `82` historical `hard` cases (`3` overlapping cases counted once). All four V5 variants tie case-for-case on `dev`; every gain appears on the `hard` subset.

| Variant | Key Addition | Combined Util | Dev 100 Util | Hard 82 Util | Complete Kits | Formal WA (m²) | W / T / L vs V5.0 |
|---|---|---:|---:|---:|---:|---:|---:|
| `v5.0` | Ordered 1B + convex NFP scanline | 80.03% | 79.41% | 80.68% | 3,807 | 321.665 | — |
| **`v5.1`** | **Adaptive complexity-scaled 1B budgets** | **80.24%** | **79.41%** | **81.14%** | **3,818** | **318.260** | **11 / 168 / 0** |
| `v5.2` | Decomposed concave NFP scanline | 80.21% | 79.41% | 81.07% | 3,816 | 318.750 | 10 / 168 / 1 |
| `v5.3` | Local ejection/re-insertion pre-pass | 80.17% | 79.41% | 80.98% | 3,813 | 319.437 | 8 / 169 / 2 |

Head-to-head inside the same Azure batch ([`docs/experiments/v5/scores.csv`](experiments/v5/scores.csv)):
- `v5.1` vs `v5.2`: 2 wins / 177 ties / 0 losses
- `v5.1` vs `v5.3`: 5 wins / 174 ties / 0 losses

### Timing Profile (`dev-hard`, 179 cases)

| Variant | Mean Solve Time | Median Time to Best Kit | p95 Time to Best Kit | Median Final Check |
|---|---:|---:|---:|---:|
| `v5.0` | 104.43 s | 5.12 s | 90.59 s | 54.3 ms |
| **`v5.1`** | **104.48 s** | **5.44 s** | **91.54 s** | **54.3 ms** |
| `v5.2` | 104.46 s | 5.62 s | 91.98 s | 54.9 ms |
| `v5.3` | 104.53 s | 5.36 s | 89.88 s | 54.8 ms |

## 3. Tracked Data Artifacts

- [`experiments/baselines/v5.1/train/`](../experiments/baselines/v5.1/train/) — 1,000-case V5.1 `summary.json`, `results.csv`, and `run.json` (Azure batch `nest-d0b0dfc13783`, 8 VMs / 12 shards, `104,560.6 s` summed solver CPU time, `0` errors/timeouts).
- [`experiments/baselines/v5.1/dev-hard/`](../experiments/baselines/v5.1/dev-hard/) — 179-case V5.1 baseline used for `--compare`.
- [`experiments/baselines/shelf/`](../experiments/baselines/shelf/) — `smoke` (10), `dev` (100), and `train` (1,000) Shelf baselines.
- [`docs/experiments/v5/`](experiments/v5/) — per-case `scores.csv`, `losses.csv`, and `pilot.csv` for V5.0–V5.3.
- [`docs/experiments/train-v4.csv`](experiments/train-v4.csv) & [`pairs-v4.csv`](experiments/pairs-v4.csv) — 1,000-case comparison across `sparrow-hybrid`, `py-strip-v3`, `hybrid-v3-ee`, and `v4.1`–`v4.3`.
