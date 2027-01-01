# Shelf Baseline Results

Reference benchmark outputs for the fast `shelf` baseline (`seed=0`, `108 s` budget, `120 s` timeout) across three fixed splits:

| Split | Cases | Fabric Util | Complete Kits | Formal WA (m²) | Valid |
|---|---:|---:|---:|---:|---:|
| [`smoke`](smoke/summary.json) | 10 | 52.93% | 524 | 42.366 | 10 / 10 |
| [`dev`](dev/summary.json) | 100 | 58.80% | 1,374 | 370.797 | 100 / 100 |
| [`train`](train/summary.json) | 1,000 | 58.27% | 13,573 | 3,755.270 | 1,000 / 1,000 |

Use any split folder as a comparison reference with `main.py bench --compare` or `main.py report --compare`. See [`docs/benchmarks.md`](../../../docs/benchmarks.md) for the full progression against V4 and V5.1.
