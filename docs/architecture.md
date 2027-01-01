# System Architecture

The codebase separates **core packing & geometric verification** (`nesting/`), **reproducible experimentation & visualization** (`experiments/`), and a single **CLI entrypoint** (`main.py`).

![System Architecture](assets/architecture.png)

## 1. Core Engine (`nesting/`)

- **Data model & export (`nesting/model.py`):** Parses input JSON into immutable `Instance` / `Piece` models, computes shoelace areas and centroids, and exports `Pose` lists back to exact transformed vertex coordinates (with configurable decimal precision).
- **Independent geometric checker (`nesting/checker.py`):** Validates serialized output JSON independently of solver internals—verifying kit completeness, rigid-transform vertex accuracy ($\le 10^{-6}\text{ mm}$), sheet bounds, and exact `1.0 mm` minimum clearance across polygon–polygon, polygon–circle, and circle–circle pairs.
- **SVG renderer (`nesting/render.py`):** Draws sheet boundaries, color-coded piece types, and red-highlighted violation diagnostics with y-axis inversion for CAD/fabric orientation.
- **Worker resolution (`nesting/workers.py`) & live progress (`nesting/progress.py`):** Detects OS CPU quotas (Linux cgroup v1/v2, Windows affinity masks, macOS) to bound parallel workers deterministically inside containers and VMs.

## 2. V5.1 Multi-Stage Solver Pipeline

All 14 solvers registered in [`nesting/solvers/__init__.py`](../nesting/solvers/__init__.py) share a uniform `(instance, seed, deadline, angles, ...)` interface. **V5.1** (`nesting/solvers/v4.py`, `ordered.py`, `scanline.py`, `sparrow_v3.py`, `sparrow_hybrid.py`) is the flagship configuration:

1. **Stage 1A — Blueprint Discovery (`sparrow_v3.py`):** Evaluates interlocking strip and row/column blueprints with discrete orientations and area-plus-copy-rank ordering.
2. **Stage 1B — Adaptive Strip & Gap Fill + Convex NFP Scanline Rescue (`ordered.py`, `scanline.py`, `_cde.py`):**
   - Schedules disjoint blueprint ranks across workers so each target kit tries non-overlapping candidates inside a shared `26 s` Stage 1A+1B budget.
   - Estimates per-blueprint complexity as $T = P / 85 + V / 6000$ (where $P$ and $V$ are total target pieces and polygon vertices) and assigns tiered caps: ranks `1–2` receive `clamp(T, 4 s, 13 s)`, ranks `3–8` receive `clamp(0.75 T, 4 s, 9 s)`, and ranks `9+` receive `clamp(0.50 T, 2.5 s, 7 s)`.
   - Grants up to `+4.0 s` grace extension only when observed placement pace projects completion within the remaining grace window with a `15%` safety margin (`slow_fill_margin = 1.15`).
   - When greedy strip fill stalls near a full kit, `Scanline` computes convex Minkowski-sum no-fit-polygon (NFP) intervals along both sheet axes to rescue remaining pieces into tight gaps.
3. **Stage 2 — Checker-Gated Native Sparrow Refinement (`sparrow_hybrid.py`, `sparrow_hybrid_worker.py`):**
   - On polygon-only instances, iteratively targets $n+1$ complete kits using the Rust `spyrrow` (`0.10.0`) engine inside isolated subprocesses with early exit and `150M` max evaluations.
   - Every candidate layout is independently validated before updating the incumbent; mixed polygon+circle instances safely stay on the geometry-exact Python stages.

### Solver Registry Overview

| Family | Solvers | Strategy |
|---|---|---|
| Fast baselines | `shelf`, `blf` | Axis-aligned shelf packing; bottom-left-fill +1 kit search |
| Native Rust (`spyrrow`) | `sparrow`, `sparrow-auto`, `sparrow-auto-early-exit`, `sparrow-hybrid`, `sparrow-binary` | Direct `spyrrow` wrappers with binary or incremental kit search |
| Python CDE / Strip | `sparrow-v2`, `py-strip-v3`, `hybrid-v3-ee` | NumPy/Shapely collision detection engine (`_cde.py`), interlocking strips, guided local search, hybrid warm-start |
| V4–V5 Series | `v4.1`–`v4.4`, `v5.0`–`v5.3` | Checker-gated strip portfolio + native refinement; V4.3 adds border repair (`v4_repair.py`); V5.0–V5.3 add ordered scheduling, NFP scanline (`scanline.py`, `decomposed.py`), adaptive budgets (V5.1), and local re-insertion (`local_insert.py`) |

## 3. Benchmarking, Reporting & Cloud Orchestration (`experiments/`)

- **Isolated benchmark runner (`experiments/bench.py`, `checkpoints.py`, `run_state.py`, `merge.py`):** Executes each case in an isolated child process with hard timeouts, input/code SHA-256 checksums, crash-safe atomic checkpointing (`--resume`), and deterministic shard merging.
- **Offline HTML analytics (`experiments/report.py`, `comparison.py`, `failures.py`):** Generates self-contained offline HTML dashboards (`report.html`, `comparison.html`, `failures.html`) with interactive case tables, win/tie/loss breakdowns, and embedded SVG layout previews.
- **Read-only terminal TUI (`experiments/monitor/`):** Live terminal dashboard supporting offline simulation (`demo`), local runs (`local`), and Azure cloud batches (`azure`).
- **Azure multi-region runner (`experiments/azure.py`, `azure_plan.py`, `azure_runner.py`, `azure_worker.sh`, `azure_guard.sh`):** Deterministically shards 179-case (`v5`, `pilot`) or 1,000-case (`v51-train`, `v4`, `classic`) suites across 8 VMs (24 vCPU, 12 shards), uploads checksum-verified archives to Blob Storage, and auto-deallocates VMs upon completion.

## 4. References

Key literature informing the geometric representation, local search, adaptive search control, and apparel domain framing:

1. **Bennell, J. A., & Oliveira, J. F. (2008).** *The geometry of nesting problems: A tutorial.* European Journal of Operational Research, 184(2), 397–415. *(No-Fit Polygon geometry and collision-free placement representations.)*
2. **Umetani, S., Yagiura, M., Imahori, S., Imamichi, T., Nonobe, K., & Ibaraki, T. (2009).** *Solving the irregular strip packing problem via guided local search for overlap minimization.* International Transactions in Operational Research, 16(6), 661–683. *(Guided Local Search overlap penalty formulation.)*
3. **Gardeyn, J., Vanden Berghe, G., & Wauters, T. (2025).** *An open-source heuristic to reboot 2D nesting research.* [arXiv:2509.13329](https://arxiv.org/abs/2509.13329). *(Sparrow / `spyrrow` Rust nesting heuristic used in Stage 2 refinement.)*
4. **Wang, Y., Peng, Q., Wang, Z., Huang, S., Xu, Z., Huang, C., & Guo, B. (2026).** *Q-learning-based hyper-heuristic algorithm for open dimension irregular packing problems.* Computers & Operations Research, 185, 107279. *(Progress-aware search effort allocation across packing operators.)*
5. **Do Thi, T., & Pham Thi, H. (2026).** *Modeling the impact of marker parameters on fabric consumption in garment manufacturing.* HaUI Journal of Science and Technology, 62(5). *(Empirical impact of marker utilization on apparel material cost.)*
6. **Ngo, Q. V., Pham, T. T., Pham, P. T., & Nguyen, Q. C. (2023).** *Design and development of an automatic fabric cutting machine.* Can Tho University Journal of Science, 59(4), 50–56. *(Applied nesting integration in automated textile cutting.)*
7. **HCMIU IT Hackathon 2026 Organizing Committee (2026).** [*Official Problem Statement — 2D Irregular Kit Nesting.*](https://docs.google.com/document/d/1njmnKPSuhtUYkZwaulVTtCOkXdtalkSG/edit?usp=sharing) School of Computer Science and Engineering, International University — VNU-HCM.
