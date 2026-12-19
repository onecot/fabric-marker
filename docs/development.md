# Kiến trúc và quy trình phát triển

[Trang chính](../README.md) · [Solver](solvers.md) · [Benchmark](benchmark.md)

## Từ CLI đến kết quả

[main.py](../main.py) đọc tham số và gọi chức năng tương ứng. Chạy từ thư mục gốc để các đường dẫn trong manifest trỏ đúng dữ liệu.

| Lệnh hoặc thành phần | Nơi bắt đầu đọc mã | Trách nhiệm |
|---|---|---|
| `solve` | [model.py](../nesting/model.py), [đăng ký solver](../nesting/solvers/__init__.py) | Đọc khuôn, lấy danh sách `Pose`, xuất tọa độ từ khuôn gốc |
| `check`, `render` | [checker.py](../nesting/checker.py), [render.py](../nesting/render.py) | Đọc lại output, kiểm tra và vẽ đúng chiều trục y |
| `bench`, `--resume` | [bench.py](../experiments/bench.py), [run_state.py](../experiments/run_state.py) | Tách tiến trình mỗi ca, giới hạn giờ, ghi và khôi phục kết quả |
| `merge` | [merge.py](../experiments/merge.py) | Xác minh các phần và ghép đúng thứ tự |
| `monitor` | [terminal.py](../experiments/monitor/terminal.py), [telemetry.py](../experiments/telemetry.py) | Đọc tiến độ từ máy, Azure hoặc mô phỏng |
| `report` | [report.py](../experiments/report.py), [checkpoints.py](../experiments/checkpoints.py) | Chọn ca đại diện, đọc thời điểm có nghiệm, tạo HTML |
| So sánh nhiều solver | [comparison.py](../experiments/comparison.py), [failures.py](../experiments/failures.py) | Tổng hợp ba solver, có thể thêm mốc thứ tư, rà ca thua |
| Azure | [azure.py](../experiments/azure.py), [azure_plan.py](../experiments/azure_plan.py), [azure_runner.py](../experiments/azure_runner.py) | Điều phối máy, lập lịch, chạy từng phần trên VM |

## Hợp đồng dữ liệu

Ví dụ tối giản dùng mm. `L` là chiều ngang, `W` là chiều dọc, `quantity` là số bản sao trong **một** bộ. Mỗi loại có ID chuỗi duy nhất và dùng một trong hai trường `vertices` hoặc `radius`.

```json
{
  "L": 30, "W": 10,
  "pieces": [
    {"id": "a", "quantity": 1, "vertices": [[0,0], [10,0], [10,10], [0,10]]},
    {"id": "b", "quantity": 1, "radius": 5}
  ]
}
```

Một bộ hợp lệ có đa giác sát mép trái và đường tròn cách nó đúng 1 mm. `set_id` là số nguyên không âm. Checker đếm bộ dựa trên các ID xuất hiện.

```json
{
  "placements": [
    {"set_id": 1, "piece_id": "a", "vertices": [[0,0], [10,0], [10,10], [0,10]]},
    {"set_id": 1, "piece_id": "b", "center": [16,5]}
  ]
}
```

Xuất đa giác theo cùng số đỉnh và thứ tự như khuôn. Hình tròn chỉ cần tâm vì bán kính lấy từ input. `{"placements":[]}` là nghiệm rỗng. Xem [đặc tả và ví dụ của BTC](../sources/de-thi-va-checker.md).

## Điểm và cận diện tích

- `A = L × W`. Diện tích một bộ `S = Σ(quantity × diện tích mảnh)`. Đa giác dùng công thức dây giày, hình tròn dùng `πr²`.
- `n_UB = floor(A / S)` là cận diện tích. Cận bỏ qua khe và hình dạng. Tỉ lệ `n / n_UB` chỉ dùng để chẩn đoán khi cận dương.
- `WA = A − n × S` tính bằng mm². `util = n × S / A`. Đổi sang m² bằng cách chia cho 1.000.000. Trên nhiều ca, `% WA = 100 × ΣWA / ΣA`. Mỗi bộ có giá trị diện tích khác nhau theo input.
- Ví dụ trên có `A = 300`, `S = 100 + 25π`, cận 1 bộ và WA xấp xỉ 121,46 mm². Đổi tâm thành `[15,5]` làm khe bằng 0. Checker báo lỗi và tính 0 bộ, WA 300 mm².

## Thêm solver

1. Viết một module trong `nesting/solvers/` theo giao diện `solve(instance, *, seed, deadline, angles) -> list[Pose]` của [Shelf](../nesting/solvers/shelf.py). Deadline dùng đồng hồ đơn điệu `time.monotonic()`. Solver ngẫu nhiên dùng seed được truyền vào.
2. Mỗi `Pose(set_id, piece_id, x, y, angle)` là một phép xoay quanh gốc khuôn rồi tịnh tiến (x, y). Với hình tròn, (x, y) là tâm cuối. Hoàn trả các bộ đầy đủ trước deadline. Phần xuất trong [model](../nesting/model.py) áp dụng phép biến đổi lên đỉnh gốc.
3. Thêm tên và hàm vào [SOLVERS](../nesting/solvers/__init__.py). Chạy test, smoke, rồi dev với `--compare` trỏ tới shelf. Có thể xem các tham số của từng lệnh bằng `--help`.
4. Khai báo các tham số mặc định đang dùng trong `SOLVER_PARAMETERS` để benchmark ghi vào log cùng seed, góc ghi đè và ngân sách thời gian.
5. Khi cần `--num-workers`, thêm `num_workers` trong tham số mặc định, hỗ trợ `diagnostic` và `progress` trong hàm giải. Kiểm tra `WORKER_SOLVERS`, `LOGGED_SOLVERS` và `SPARROW_SOLVERS` vì repo suy ra các nhóm này từ cấu hình. Nếu solver không dùng native, cập nhật phân loại tương ứng.
6. Viết test trên ca nhỏ có đáp án biết trước, cả ca quá khổ và ca bị cắt giờ. Xác minh kết quả sau `export` bằng `validate`. Với mọi thuật toán có bước thử nghiệm rủi ro, giữ riêng nghiệm đã qua kiểm tra cho tới khi phương án mới hoàn chỉnh.

## Checker và giới hạn đối chiếu

[Checker](../nesting/checker.py) dùng phép khớp xoay/dời bảo toàn chiều trên tất cả đỉnh theo đúng thứ tự. Nó đo hình sau khớp, dùng STRtree lọc hàng xóm, khoảng cách đa giác bằng Shapely và bán kính thật cho hình tròn. Dung sai theo đề là 10⁻⁶ mm. Trong phép so biên và khe, checker cộng thêm vài đơn vị ở chữ số cuối của số double để xử lý phép trừ sát ngưỡng.

Ngày 10/12/2026 đã đối chiếu worker hình học công khai của demo BTC (`layoutAnalysis.worker-ClhI_8TV.js`) chạy tại máy trên nghiệm rỗng, ví dụ 1 bộ, 2 bộ, ca chồng lấn và hai bố cục 24/25 bộ. Trạng thái, số bộ và WA khớp trong dung sai. Phép đối chiếu dùng vị trí và góc xoay mà worker nhận. Bộ nhập JSON của giao diện demo ở bản đã đọc chỉ thử bốn góc vuông khi suy tư thế từ đỉnh. Đây là giới hạn của đường nhập liệu đó, trong khi đề cho xoay liên tục. [Demo BTC](https://it-hackathon-2026.vercel.app/)

Đối chiếu cục bộ chỉ bao phủ các ca nêu trên. Chưa có xác nhận tương đương với hệ thống chấm chính thức trên mọi input. Xem thêm [test checker](../tests/test_checker.py), [test V5](../tests/test_v5.py) và [luồng CLI](../tests/test_workflow.py).

## Kiểm thử trước khi chia sẻ

```sh
uv run --locked --extra sparrow python -m unittest discover -s tests -v
uv run --locked --extra sparrow main.py bench --split smoke --solver shelf --compare experiments/baselines/shelf/smoke
uv run --locked --extra sparrow python -m experiments.azure plan --suite v5
```

Lệnh cuối mô phỏng cách phân công, không cấp VM. Với thay đổi solver, chạy thêm smoke bằng chính solver đó rồi mới so cùng seed và thời gian trên dev hoặc dev-hard. Tách thời điểm tìm thấy nghiệm tốt nhất khỏi tổng thời gian chạy. Dùng [hướng dẫn benchmark](benchmark.md) để đọc checkpoint nếu lượt bị gián đoạn.

## Cách đánh giá một thay đổi

| Bước | Thực nghiệm | Điều kiện để đi tiếp |
|---|---|---|
| 1. Đọc ca xếp kém | Lấy 5 input trong `lowest_ratio`, dùng `render` với JSON của chính lượt chạy đó. Ghi loại mảnh, vùng trống và nguyên nhân lặp lại. | Có một giả thuyết quan sát được trên nhiều input. |
| 2. Thứ tự và góc | Lần lượt thay thứ tự cao trước bằng diện tích lớn trước, rồi thử góc căn cạnh dài hoặc hộp bao nhỏ nhất. | So từng thay đổi trên cùng dev, cùng ngân sách. Ghi tổng WA, thắng/hòa/thua, thời gian và số lỗi. |
| 3. Ghép cặp | Thử hai piece4 xoay tương đối 180°, đo khe giữa đường biên thật. Khái quát cách chọn cặp bằng hình học rồi chạy dev. | Xếp thêm bộ ở nhiều input và mọi nghiệm xuất đều qua checker. |
| 4. Tìm bộ n+1 | Từ nghiệm tốt nhất, giải phóng một vùng rồi xếp lại cùng mảnh của bộ mới. Giữ nghiệm hợp lệ dự phòng. | Tổng WA giảm trong 120 giây/test. Chỉ chọn phần cần tăng tốc native sau khi đo. |
| 5. Chốt phiên bản | Chạy toàn bộ 1.000 file train và các ca tổng hợp với cùng giao thức chấm, lưu kết quả và sơ đồ trước/sau cho demo. | Có số liệu tái lập, tách rõ chất lượng và thời gian. Dùng tài liệu [Điều 9–10](../sources/the-le.md) khi chuẩn bị mã dự thi. |
