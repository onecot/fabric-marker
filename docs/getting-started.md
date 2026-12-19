# Chạy một ca từ đầu đến cuối

[Trang chính](../README.md) · [Chạy nhiều ca](benchmark.md) · [Cách đọc kết quả](development.md)

## Chạy thử khi chưa tải dataset

Cài [uv](https://docs.astral.sh/uv/getting-started/installation/) rồi mở terminal tại thư mục gốc của repo. `.python-version` chọn Python 3.14. Dùng `--locked` để kiểm tra môi trường theo `uv.lock` và `--extra sparrow` để có thư viện native `spyrrow` cho V5.1. Các lệnh sau dùng ca [hai mảnh chữ L và ba hình vuông mỗi bộ](../experiments/cases/concave.json) đã có trong Git.

```sh
uv sync --locked --extra sparrow
uv run --locked --extra sparrow main.py solve experiments/cases/concave.json --solver v5.1 --seed 0 --num-workers 2 --budget 5 --solver-log runs/example/v51-log.json -o runs/example/v51.json
uv run --locked --extra sparrow main.py check experiments/cases/concave.json runs/example/v51.json
uv run --locked --extra sparrow main.py render experiments/cases/concave.json runs/example/v51.json -o runs/example/v51.svg
```

Mở `runs/example/v51.svg` bằng trình duyệt. Đọc `valid` và `n` trên terminal để biết bố cục có hợp lệ và chứa bao nhiêu bộ. File `v51-log.json` ghi các bước tìm kiếm. Mốc 5 giây phục vụ chạy thử nhanh. Khi đo như thí nghiệm Azure, dùng `--budget 108` cho một ca hoặc `bench --timeout 120` cho cả tập. Số bộ có thể thay đổi theo tải máy.

Nếu chỉ muốn kiểm tra cài đặt cơ bản, dùng `uv sync --locked` và `uv run main.py solve experiments/cases/concave.json --solver shelf -o runs/example/shelf.json`. Shelf là solver mặc định khi bỏ `--solver`.

## Cài đặt và dữ liệu

Các lệnh bên dưới cần tập train. Nếu checkout mới chưa có `dataset/train/`, lấy [dataset của BTC](https://github.com/miqua2308/ITHackathon.git) bằng hai lệnh dưới đây. Bỏ qua hai lệnh Git nếu dữ liệu đã có.

```sh
git clone https://github.com/miqua2308/ITHackathon.git dataset
git -C dataset checkout 74dc598ba24ae50e4b483cc6d452a932927db66c
```

Chạy toàn bộ kiểm thử sau khi lấy dữ liệu. Test Azure dùng mô phỏng.

```sh
uv run --locked --extra sparrow python -m unittest discover -s tests -v
```

## Tái lập 24 và 25 bộ trên train

```sh
uv run --locked --extra sparrow main.py solve dataset/train/set_000000.json -o runs/example/24.json --solver shelf
uv run --locked --extra sparrow main.py check dataset/train/set_000000.json runs/example/24.json
uv run --locked --extra sparrow main.py solve dataset/train/set_000000.json -o runs/example/25.json --solver shelf --rotate piece4=85
uv run --locked --extra sparrow main.py check dataset/train/set_000000.json runs/example/25.json
uv run --locked --extra sparrow main.py render dataset/train/set_000000.json runs/example/25.json -o runs/example/25.svg
```

Mở `runs/example/25.svg` trong trình duyệt sau khi chạy. Mỗi màu đại diện cho một loại mảnh. Mảnh vi phạm có viền đỏ, phần mô tả SVG chứa thông báo lỗi. Lệnh `check` và `render` in JSON gồm `valid`, `n`, `WA` (mm²), `util` (0–1) và `errors`. Mỗi lỗi cho biết chỉ số trong mảng placements và mã bộ/mảnh nếu xác định được. Mã thoát 0 là hợp lệ, 1 là kết quả sai, 2 là lỗi gọi lệnh hoặc đọc input.

| Trên set_000000 | Bộ | Mảnh | WA (mm²) | Dùng vải |
|---|---:|---:|---:|---:|
| Shelf với góc gốc | 24 | 288 | 2.977.720,539156 | 66,91% |
| Shelf với `--rotate piece4=85` | 25 | 300 | 2.726.792,228288 | 69,70% |

Shelf xếp hộp bao theo chiều cao giảm dần, chừa khe 1,001 mm. Solver tăng số bộ mục tiêu, thu hẹp khoảng thử sau lần thất bại đầu tiên và giữ nghiệm hoàn chỉnh tốt nhất đã tìm thấy. Đây là heuristic. Có thể lặp `--rotate ID=GÓC` cho nhiều loại (độ, dương ngược chiều kim đồng hồ). Cấu hình 85° chỉ dùng cho ví dụ trên.

## Chọn tham số cho một ca

| Tùy chọn | Tác dụng |
|---|---|
| `--solver` | Chọn [thuật toán](solvers.md) theo tên chính xác, ví dụ `v5.1`. Xem danh sách bằng `uv run main.py solve --help`. |
| `--budget` | Số giây tìm kiếm, lớn hơn 0 và tối đa 120. Mặc định 108. Đây là hạn mà solver tự theo dõi. `bench` còn có giới hạn tiến trình riêng. |
| `--seed` | Mặc định 0. Dùng cùng seed khi so sánh. Các thuật toán chịu giới hạn thời gian vẫn có thể khác kết quả. |
| `--rotate ID=GÓC` | ID phải tồn tại trong input. Mỗi loại chỉ gán một lần. Bỏ cờ để dùng chính sách riêng của solver. |
| `--num-workers N` hoặc `auto` | Số worker trong một ca của V4, V5 và các solver gọi Sparrow native. Phân biệt với `--jobs` của benchmark. |
| `--solver-log FILE` | Chi tiết từng bước cho các solver hỗ trợ worker và `py-strip-v3`. Đặt đường dẫn khác file nghiệm. |
| `--no-progress` | Tắt thông báo tiến độ trên stderr. Kết quả JSON vẫn ghi vào file sau `-o`. |

## Khi gặp lỗi

- **Thiếu `spyrrow`**. Chạy lại cả `uv sync` và `uv run` với `--locked --extra sparrow`. Xem phiên bản trong [pyproject.toml](../pyproject.toml).
- **Thiếu file train**. Kiểm tra thư mục hiện tại, `dataset/train/set_000000.json` và `git -C dataset rev-parse HEAD`. Dataset nằm ngoài Git của dự án.
- **`valid=false`**. Đọc `errors[].placements` để tìm mảnh và `errors[].message` để biết điều kiện sai. `render` vẫn có thể xuất SVG khi có lỗi hình học.
- **`valid=true` và `n=0`**. Nghiệm rỗng hợp lệ. Kiểm tra mảnh quá khổ và ngân sách. Thử lại bằng [ca quá khổ có đỉnh thẳng hàng](../experiments/cases/oversize_collinear.json) để đối chiếu.
