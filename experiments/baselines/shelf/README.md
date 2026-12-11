# Mốc Baseline `shelf` (seed 0)

Thư mục này lưu lại kết quả chuẩn của baseline `shelf` (FFDH theo AABB, góc `0°`, khe `1.001 mm`) trên 3 tập cố định để làm mốc đối chiếu trực tiếp bằng `--compare` cho các solver sau này (chỉ lưu `results.csv`, `run.json`, `summary.json`, không kèm `placements/` hay dữ liệu `dataset/`).

## 1. Tổng hợp kết quả

| Tập | Số đề | Hợp lệ | `Total_WA` (mm²) | `util` TB | `n / n_UB` TB | Tổng `n / n_UB` | Thư mục mốc |
|---|---:|---:|---:|---:|---:|---:|---|
| `smoke` (6 train + 4 biên) | 10 | 10/10 | `42.366.357,40` | 53,31% *(9 ca xếp được: 59,23%)* | 55,3% | `497 / 648` | [smoke/](smoke/) |
| `dev` (100 train phân tầng) | 100 | 100/100 | `370.797.300,43` | `58,80%` | `60,35%` | `1.374 / 2.251` | [dev/](dev/) |
| `train` (toàn bộ tập train) | 1.000 | 1.000/1.000 | `3.755.269.968,35` | `58,27%` | `59,83%` | `13.573 / 22.508` | [train/](train/) |

## 2. Chi tiết trên toàn bộ 1.000 tập `train`

- **Môi trường:** Python `3.14.8`, `numpy 2.5.5`, `shapely 2.2.0`, Windows 11, `timeout = 120s`, `jobs = 8`, dataset commit `74dc598ba24ae50e4b483cc6d452a932927db66c`.
- **Thời gian chạy:** ~`10m03s` thực tế với `--jobs 8` (tổng thời gian các tiến trình con: `3.021,23 s`, `mean = 3,021 s`, `median = 2,418 s`, `max = 31,331 s`).
- **`WA` (mm²):** `mean = 3.755.269,97`, `median = 3.757.668,24`, `stdev = 455.861,09`, `min = 2.435.943,31`, `max = 5.394.649,25`.
- **`util` (%):** `mean = 58,27%`, `median = 58,25%`, `stdev = 5,07%`, `min = 40,06%`, `max = 72,93%`.
- **`n / n_UB` (%):** `mean = 59,83%`, `median = 60,00%`, `stdev = 5,08%`, `min = 44,44%`, `max = 74,29%`.

### Phân tầng theo `n_UB`
| Nhóm `n_UB` | Số đề | `util` TB | `n / n_UB` TB | `WA` TB (mm²) | Tổng `WA` (mm²) |
|---|---:|---:|---:|---:|---:|
| `≤ 15` | 259 | 55,66% | 58,09% | 3.990.193,57 | 1.033.460.133,65 |
| `16 – 25` | 405 | 58,35% | 59,86% | 3.748.160,45 | 1.518.004.982,22 |
| `26 – 35` | 228 | 59,94% | 60,95% | 3.605.118,08 | 821.966.922,08 |
| `≥ 36` | 108 | 60,72% | 61,55% | 3.535.536,39 | 381.837.930,41 |

### Phân bố `util`
- `< 50%`: `52` (`5,2%`)
- `50% – <55%`: `211` (`21,1%`)
- `55% – <60%`: `361` (`36,1%`)
- `60% – <65%`: `285` (`28,5%`)
- `65% – <70%`: `83` (`8,3%`)
- `≥ 70%`: `8` (`0,8%`)

### Top 5 ca tệ nhất & Top 5 ca tốt nhất trên `train`
- **Tệ nhất (`n / n_UB`):** `set_000978` (`4/9`, `40,06%`), `set_000569` (`5/11`, `44,21%`), `set_000673` (`5/11`, `45,31%`), `set_000137` (`6/13`, `45,58%`), `set_000848` (`7/15`, `45,58%`).
- **Tốt nhất (`util`):** `set_000984` (`26/35`, `72,93%`), `set_000674` (`24/33`, `72,54%`), `set_000403` (`28/39`, `71,27%`), `set_000001` (`20/28`, `71,04%`), `set_000010` (`19/26`, `70,96%`).

## 3. Lệnh đối chiếu các model sau này

```sh
uv run main.py bench --split smoke --solver <ten_solver> --seed 0 --compare experiments/baselines/shelf/smoke
uv run main.py bench --split dev --solver <ten_solver> --seed 0 --jobs 8 --compare experiments/baselines/shelf/dev
uv run main.py bench --split train --solver <ten_solver> --seed 0 --jobs 8 --compare experiments/baselines/shelf/train
```
