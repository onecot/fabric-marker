# Team & Contributions

Built by a two-member team for **HCMIU IT Hackathon 2026**. The breakdown below is verified against git commit history across `main` and feature development branches.

## Contributors

### Le Minh Tan (`onecot`)
- **Core architecture, data model & verification (`nesting/`, `main.py`):** Designed the CLI workflow (`solve`, `check`, `render`, `bench`, `merge`, `report`, `monitor`), canonical JSON I/O model, independent geometric checker (`nesting/checker.py`), SVG renderer (`nesting/render.py`), and cross-platform worker quota resolution (`nesting/workers.py`).
- **V4 & V5 solver series (`nesting/solvers/v4.py`, `v4_repair.py`, `ordered.py`, `scanline.py`, `decomposed.py`, `local_insert.py`, `blf.py`, `shelf.py`, `sparrow.py`):** Built the Shelf, BLF, and native `spyrrow` solver integrations; engineered the V4.1–V4.4 strip portfolio with border repair and ordered disjoint scheduling; designed the flagship **V5.1** adaptive budget scheduler and convex Minkowski NFP scanline rescue (plus V5.2/V5.3 ablations).
- **Experimentation, analytics & cloud infrastructure (`experiments/`):** Built the crash-safe resumable benchmark runner, shard merger, offline interactive HTML dashboards (`report.html`, `comparison.html`, `failures.html`), placement animator (`animate.py`), read-only terminal TUI monitor (`experiments/monitor/`), and multi-region Azure VM benchmark orchestrator (`azure.py`, `azure_plan.py`, `azure_runner.py`).
- **Testing & benchmarking (`tests/`, `experiments/baselines/v5.1/`):** Authored unit/regression test suites for checker, workflow, workers, resumability, V4/V5 solvers, TUI monitor, and Azure orchestration, and executed the 179-case `dev-hard` and 1,000-case `train` Azure benchmarks.

### Nguyen Dang Quoc Thinh (`vngthin`)
- **Dataset split & Shelf baseline (`experiments/splits/train.txt`, `experiments/baselines/shelf/`, `experiments/bench.py`):** Added the 1,000-case `train` split, parallel `--jobs` benchmark execution, and full `smoke` / `dev` / `train` Shelf baseline results (PR #1, commit `7660a6b`).
- **Python CDE & interlocking strip solvers (`nesting/solvers/_cde.py`, `sparrow_v2.py`, `sparrow_v3.py`):** Authored the NumPy/Shapely collision detection engine (`LayoutCDE`), tuned `sparrow-v2` (interlocking rows/columns + guided local search), and developed `py-strip-v3` (strip blueprints, rescue BLF scan, piece-count grace) and its regression test suites (`tests/test_sparrow_v2.py`, `tests/test_sparrow_v3.py`).
- **Hybrid V3 + Early-Exit native warm-start (`nesting/solvers/sparrow_hybrid.py`, `sparrow_hybrid_worker.py`, `tests/test_sparrow_hybrid.py`):** Designed and tuned `hybrid-v3-ee` with early exit, border shift, and focused warm-start, integrated into `main` in co-authored commit `72776e0`.

## Acknowledgements & Open-Source Dependencies

- **HCMIU IT Hackathon 2026** (School of Computer Science and Engineering, International University — VNU-HCM) for hosting the competition and formulating the 2D irregular garment kit-nesting challenge ([official problem statement](https://docs.google.com/document/d/1njmnKPSuhtUYkZwaulVTtCOkXdtalkSG/edit?usp=sharing)).
- **[Sparrow](https://github.com/JeroenGar/sparrow) / [`spyrrow`](https://pypi.org/project/spyrrow/) (`0.10.0`)** by Jeroen Gardeyn, Greet Vanden Berghe, and Tony Wauters (2025) — the open-source Rust 2D irregular nesting heuristic powering Stage 2 full-sheet refinement.
- **Core Python & Tooling Ecosystem:** [Shapely](https://shapely.readthedocs.io/) / GEOS (exact polygon operations and `1.0 mm` clearance verification), [NumPy](https://numpy.org/), [pandas](https://pandas.pydata.org/), [psutil](https://psutil.readthedocs.io/), [tqdm](https://tqdm.github.io/), [uv](https://docs.astral.sh/uv/), and [Ruff](https://docs.astral.sh/ruff/).
- **Academic Literature:** Full citations for the nesting geometry, guided local search, and hyper-heuristic works referenced in this project are listed in [`docs/architecture.md`](architecture.md#4-references).
