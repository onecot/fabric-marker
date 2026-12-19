# Benchmark, theo dõi và báo cáo

[Trang chính](../README.md) · [Cài đặt](getting-started.md) · [Các solver](solvers.md) · [Azure](azure.md)

## Đối chiếu với mốc V5.1

[Điểm V5.1 trên 179 ca](../experiments/baselines/v5.1/dev-hard/) đã có sẵn. Sau khi [tải dataset](getting-started.md#cài-đặt-và-dữ-liệu), có thể xem kết quả mà không chạy lại solver. Dữ liệu mốc gồm cấu hình, CSV và tổng kết. Các ảnh mẫu có trong [phân tích V5](experiments/v5/README.md).

```sh
uv run --locked --extra sparrow main.py report experiments/baselines/v5.1/dev-hard -o runs/reports/v51-scores.html
```

Ví dụ sau chạy V5.2 cục bộ với cùng giới hạn mỗi ca. Thay `runs/LUOT_MOI` bằng đường dẫn ở dòng `Run:`. Nếu mỗi ca mất khoảng 105 giây thì chạy tuần tự 179 ca mất khoảng 5 giờ 13 phút. Chọn `smoke` bên dưới để kiểm tra nhanh trước.

```sh
uv run --locked --extra sparrow main.py bench --solver v5.2 --split dev-hard --jobs 1 --num-workers 2 --timeout 120 --seed 0 --compare experiments/baselines/v5.1/dev-hard
uv run --locked --extra sparrow main.py report runs/LUOT_MOI --compare experiments/baselines/v5.1/dev-hard --case set_000747 -o runs/reports/v52-vs-v51.html
```

Mốc trong Git dùng được để tính điểm. Muốn xem cả hai ảnh và thời gian từng bước, cần thư mục lượt đầy đủ có `placements/` và `attempts/`. `--compare` yêu cầu cùng input và hash. Người đọc cần đối chiếu cả phần cứng, số worker, seed và ngân sách trong `run.json` trước khi kết luận.

## So sánh hai lượt

```sh
uv run main.py bench --split smoke --solver shelf
uv run main.py bench --split dev --solver shelf --seed 0
```

Mỗi lệnh in `Run:` kèm thư mục kết quả mới. Để so hai lượt, thay đường dẫn mẫu bên dưới bằng thư mục `dev` của lượt đầu. Bộ so sánh kiểm tra danh sách input và SHA-256 nội dung trước khi tính số thắng/hòa/thua và chênh lệch tổng WA. Benchmark quy dấu xuống dòng của input về LF khi tính SHA-256, đồng thời đọc được mốc cũ dùng hash CRLF trên Windows.

```sh
uv run main.py bench --split dev --solver shelf --seed 0 --compare runs/THU_MUC_DEV_LUOT_DAU
```

## Chọn tập thử

| Tập cố định | Cách chọn | Mốc có sẵn |
|---|---|---|
| [smoke](../experiments/splits/smoke.txt) | 6 input train và 4 ca tổng hợp cho đa giác lõm, hình tròn, 256 đỉnh, đỉnh thẳng hàng và mảnh quá khổ | 10/10 hợp lệ, tổng WA 42.366.357,40 mm² |
| [dev](../experiments/splits/dev.txt) | 100 input train khác smoke. Sắp train theo cận số bộ và tên file, chia danh sách còn lại thành 100 khoảng, chọn vị trí giữa mỗi khoảng | 100/100 hợp lệ, tổng WA 370.797.300,43 mm² |
| [sparrow-pilot](../experiments/splits/sparrow-pilot.txt) | 5 ca đạt cận thấp nhất và 5 ca cao nhất của BLF trên dev | 10 ca để thăm dò |
| [hard](../experiments/splits/hard.txt) | 82 ca chọn từ lịch sử lệch điểm và các ca nhạy với thứ tự | [Cách chọn](azure.md#pilot-trên-dev-và-ca-khó) |
| [dev-hard](../experiments/splits/dev-hard.txt) | 100 dev và 82 hard có 3 ca trùng, giữ thứ tự dev trước | V5.1, 179/179 hợp lệ, WA 318,260 m² |
| [train](../experiments/splits/train.txt) | Toàn bộ 1.000 input do BTC cung cấp | Shelf, WA 3.755,270 m² |

Hai dòng đầu dùng [Shelf, seed 0](../experiments/baselines/shelf/README.md). `sparrow-pilot` 10 ca khác với `--suite pilot` trên Azure, nơi ba solver chạy trên `dev-hard`. Tất cả input dev và hard đều thuộc train. Tránh dùng nhóm đã chọn vì từng thua để ước lượng mức cải thiện trên dữ liệu mới.

## CPU và giới hạn thời gian

`--jobs` mặc định 1, quyết định số ca chạy đồng thời. `--num-workers` đặt số worker trong mỗi ca. Trên máy cho phép dùng 8 CPU logic, `--jobs 4 --num-workers auto` cấp 2 worker cho mỗi ca. Với V5, bước 1B dùng tối đa hai luồng tìm kiếm theo thứ tự chẵn/lẻ. Sparrow có thể dùng nhiều worker hơn cho cùng một mục tiêu. Nếu đặt số cụ thể, hãy kiểm tra tổng tải máy. [Cách phát hiện CPU khả dụng](../nesting/workers.py).

Trong terminal, `bench` hiển thị thanh `tqdm` với số ca hoàn tất, tốc độ và ETA. Trên terminal rộng, mỗi ca đang chạy có một dòng riêng. Với cửa sổ hẹp, từng cập nhật được in phía trên thanh tiến độ để có thể đọc hết. `solve` cũng hiện ID ca, bước BLF/Sparrow, mục tiêu, lần thử, số bộ tốt nhất, thời gian đã qua và ngân sách solver còn lại. Khi bước kéo dài, trạng thái được làm mới ít nhất mỗi 5 giây. CPU và RAM được lấy mẫu mỗi giây cho tiến trình solver và worker Sparrow hiện hành. 100% CPU tương ứng một CPU logic, RAM là tổng RSS (MiB). `--` nghĩa là chưa có mẫu hoặc hệ điều hành không cho đo. Sau mỗi ca, `bench` in kết quả checker, số bộ/cận, WA và thời gian solver/checker.

Tiến độ dùng stderr. Chuyển stderr vào file sẽ thu được các dòng văn bản theo thời gian, ví dụ `uv run --extra sparrow main.py bench --split dev --solver sparrow-auto --num-workers auto 2> progress.log`. Thêm `--no-progress` vào `solve` hoặc `bench` để tắt phần này. Trong lúc chạy, CSV cập nhật theo thứ tự ca hoàn tất. Khi đủ ca, benchmark xuất CSV theo thứ tự của split.

Mỗi input chạy trong tiến trình riêng. `--timeout` mặc định 120 giây tính từ lúc khởi chạy đến khi solver xuất xong. Solver nhận 90% ngân sách để tìm kiếm. Checker chạy sau đó, thời gian chấm tách khỏi thời gian solver. Nghiệm rỗng hợp lệ có thể đạt 0 bộ. Nghiệm sai, solver lỗi hoặc quá giờ đều bị tính 0 bộ và WA bằng toàn tấm. Benchmark ghi nhận từng ca và tiếp tục. Mã thoát 1 nếu có ca lỗi hoặc timeout.

## Đọc kết quả và log

Trong `results.csv`, `status=ok` nghĩa là checker đã chấp nhận. `invalid` là bố cục bị từ chối, `error` là lỗi thực thi hoặc đọc kết quả, `timeout` là quá hạn tiến trình. Cột `seconds` đo thời gian chạy tiến trình giải, kể cả khởi động và xuất kết quả. `checker_seconds` chỉ đo lần xác nhận cuối sau khi đọc JSON. Các lần kiểm tra bên trong solver đã nằm trong thời gian giải.

Khi so hai lượt, `ΔWA = WA mới − WA mốc`. Giá trị âm là cải thiện. Một ca hòa nếu `|ΔWA| < 0,01 mm²`. So với mốc toàn bộ tập sau khi đã ghép đủ phần. Xem [công thức điểm và cận](development.md#điểm-và-cận-diện-tích).

Các tệp của một lượt chạy nằm chung trong thư mục in ở dòng `Run:`.

- `cases/<ID>.json` đánh dấu ca đã chấm xong để tiếp tục sau gián đoạn.
- `run.json` ghi split, danh sách input, solver, tham số, seed, ngân sách giờ chạy, phiên bản dataset, Python, hệ điều hành và dấu vân tay mã nguồn/uv.lock. Git commit có thể là null khi chạy từ checkout chưa có commit.
- `placements/` chứa JSON solver đã xuất. Bố cục bị checker từ chối có thêm báo cáo lỗi cùng tên.
- `attempts/` lưu log theo ca cho các solver V4, V5, `py-strip-v3` và những solver gọi Sparrow native.
- `results.csv` có một dòng mỗi test với SHA-256 input, trạng thái, số bộ, cận diện tích, tỉ lệ đạt cận, WA, tỉ lệ dùng vải, thời gian tiến trình, thời gian checker cuối và lỗi.
- `summary.json` có tổng WA, thời gian, số ca lỗi/timeout, 5 input đạt tỉ lệ thấp nhất và kết quả so sánh khi dùng `--compare`.

Các lượt chạy và báo cáo HTML nằm trong `runs/` trên máy tạo thí nghiệm. Để tạo lại báo cáo trên checkout mới, chạy benchmark cho cả solver mốc và solver cần so trên cùng split, rồi dùng đường dẫn `Run:` của hai lượt khi gọi `report`.

## Tạm dừng và tiếp tục trên 1.000 ca train

Từ thư mục gốc, chạy một ca mỗi lần với CPU khả dụng, seed 0 và mốc so sánh `shelf/train`.

```sh
uv sync --locked --extra sparrow
uv run --locked --extra sparrow main.py bench --split train --solver v5.1 --jobs 1 --num-workers auto --seed 0 --timeout 120 --compare experiments/baselines/shelf/train
```

**Giữ đường dẫn ở dòng `Run:`.** Mỗi lần tạo benchmark mới, chương trình cấp một thư mục riêng. Giới hạn là 120 giây/ca, ngân sách solver 108 giây. Nếu trung bình 106 giây/ca, 1.000 ca tuần tự mất khoảng 29 giờ 27 phút.

- **Tạm dừng** bằng cách nhấn `Ctrl+C` một lần. Các ca đang chạy được chấm và lưu xong rồi benchmark thoát (mã 130 nếu còn ca). Nhấn lần hai để dừng sớm hơn. Ca dở được chạy lại từ đầu trong lượt tiếp tục.
- **Tiếp tục** bằng cách thay `runs/TEN_LUOT_TRAIN` bên dưới bằng thư mục đã in. Lệnh đọc lại solver, seed, thời gian, jobs, số worker và mốc so từ `run.json`. Có thể thêm `--no-progress`.
- **Theo dõi** qua dòng `Resume:` hiện số ca đã lưu và số còn lại. ETA dựa vào các ca còn phải chạy. Chỉ một tiến trình được ghi vào mỗi thư mục run.

```sh
uv run --locked --extra sparrow main.py bench --resume "runs/TEN_LUOT_TRAIN"
```

Mỗi `cases/<ID>.json` xác nhận một ca đã chấm xong, gồm cả ca lỗi và timeout. Khi khôi phục, benchmark dựng lại CSV từ các file này, giữ nguyên điểm và thời gian cũ. Ca chỉ có placement hoặc log được chạy lại. Lượt đã đủ ca có thể dựng lại CSV và tổng kết mà không gọi solver. Resume kiểm tra split, hash input, mã solver/checker/benchmark, môi trường Python và thư viện. Nếu chế độ `auto` trên máy mới sẽ chọn số worker hoặc jobs khác, benchmark báo cấu hình cũ và mới trước khi chạy. Các lượt cũ tạo trước khi có thư mục checkpoint vẫn dùng được với `report`.

Sau khi hoàn tất, xem `summary.json` trong thư mục run hoặc xuất HTML bằng lệnh sau.

```sh
uv run --locked main.py report "runs/TEN_LUOT_TRAIN" --compare experiments/baselines/shelf/train -o runs/reports/v51-train.html
```

## Theo dõi trực tiếp trong terminal

Xem demo mặc định khoảng 18 giây từ đóng gói đến ghép 12 phần của 8 VM. Demo mặc định mô phỏng 3.000 lượt giải, gồm cả mất kết nối và timeout. Lệnh thứ hai in một khung của bộ V5 với 537 lượt giải. Không cần tài khoản Azure hay dataset.

```sh
uv run --locked --extra sparrow main.py monitor demo
uv run --locked --extra sparrow main.py monitor demo --suite v5 --once
```

Mở terminal thứ hai tại thư mục dự án để theo dõi lượt thật. Thay `RUN` bằng đường dẫn ở dòng `Run:` của benchmark, hoặc `BATCH` bằng mã lượt Azure. `Ctrl+C` trong cửa sổ monitor chỉ đóng màn hình theo dõi.

```sh
uv run --locked --extra sparrow main.py monitor local RUN
uv run --locked --extra sparrow main.py monitor azure BATCH
```

Chọn một khối hoặc sắp xếp nhiều khối từ trên xuống bằng `--panels`. Chẳng hạn, mở hai cửa sổ cạnh nhau với hai lệnh đầu. Lệnh cuối in một khung giữa demo.

```sh
uv run --locked --extra sparrow main.py monitor demo --panels summary,solvers,workers,results
uv run --locked --extra sparrow main.py monitor demo --panels cases,events
uv run --locked --extra sparrow main.py monitor demo --once
```

| Khối | Nội dung |
|---|---|
| `pipeline` | Các bước của lượt Azure từ gói nguồn đến kết quả trên máy |
| `summary` | Tiến độ, ETA, hợp lệ, lỗi, timeout và WA của các ca đã chấm |
| `solvers` | Tiến độ từng solver, WA, thời gian trung bình, lỗi và timeout trên các ca đã chấm |
| `workers` | Trạng thái từng máy, CPU và RAM toàn máy, tuổi bản cập nhật, ETA, lỗi và timeout |
| `cases` | Phần đang chạy, ID ca, số bộ tốt nhất mà solver báo, mục tiêu và thời gian tại lần cập nhật |
| `events` | Các mốc điều phối và ca vừa hoàn tất, theo giờ máy xem |
| `results` | Đường dẫn kết quả, ΔWA và thắng/hòa/thua từng cặp sau khi ghép hoặc so với mốc |

`--interval 2` vẽ lại sau mỗi 2 giây. `--once` hoặc chuyển stdout vào file sẽ in một lần, không có mã màu. Khi xem trực tiếp, màn hình tự điều chỉnh theo kích thước terminal và ẩn khối trống. Dùng `--panels cases` nếu có quá nhiều ca để xem cùng lúc.

Benchmark mới cập nhật `.live.json` trong thư mục run khoảng mỗi giây. Khi có `--no-progress`, monitor vẫn thấy ID ca và checkpoint nhưng thiếu bước solver và số bộ tạm thời. Lượt cũ có thể đọc từ checkpoint hoặc CSV đã hoàn tất. WA phần trăm tính theo tổng WA chia tổng diện tích của các ca có điểm, kể cả ca bị phạt. ETA lấy thời gian solver cộng checker trung bình mỗi ca nhân số ca còn lại, chia số job đồng thời của máy. Trên Azure, ETA tính riêng theo thời gian từng solver trên mỗi phần rồi lấy phần lâu nhất. Mỗi solver có 179 ca trên pilot hoặc v5 hoặc 1.000 ca trên train. Các tập đã hoàn thành có thể khác nhau nên chỉ so điểm khi đã ghép đủ. Thời gian truyền và ghép dữ liệu tính riêng khỏi ước lượng này.

Để đổi giao diện, mỗi [khối hiển thị](../experiments/monitor/panels/) có hàm `lines(frame, width)` nhận cùng một [Frame](../experiments/monitor/model.py). Đăng ký khối và thứ tự mặc định tại [PANELS](../experiments/monitor/panels/__init__.py). Các nguồn [demo](../experiments/monitor/demo.py), [local](../experiments/monitor/local.py) và [Azure](../experiments/monitor/cloud.py) cung cấp dữ liệu độc lập với bố cục.

## Chia benchmark và chạy trên Azure

Xem [hướng dẫn chạy ba solver trên 8 VM Azure](azure.md). Tổng 24 vCPU chạy tối đa 12 ca song song, mỗi ca có 2 vCPU. Bộ `v4` chạy [V4.1, V4.2 và V4.3](azure.md#ba-thử-nghiệm-v4). Bộ `classic` mặc định vẫn chạy hai Hybrid cũ và Py-strip V3. Hai bộ này chạy trên 1.000 input. Bộ [pilot](azure.md#pilot-trên-dev-và-ca-khó) chạy V4.3, V4.4 và V5.0 trên 179 input của dev và nhóm khó. Trong từng bộ, ba solver nhận cùng input, cùng seed và cùng máy cho mỗi input. Mỗi VM tự yêu cầu giải phóng khi xong, có hẹn giờ dự phòng 10 giờ.

Bộ `v5` dùng cùng 179 input cho V5.1–V5.3. Lệnh sau chỉ đọc manifest trên máy. Khi chạy thật, `collect` ghép 12 phần cho từng solver và tạo `runs/azure/BATCH/report.html` cùng `comparison.json`.

```sh
uv run --locked --extra sparrow python -m experiments.azure plan --suite v5
```

Để tự chia trên máy khác, thêm `--shard I/N --batch-id TEN_LUOT` vào `bench`. Dùng cùng tên lượt, tham số, mã nguồn và môi trường cho cả N phần. Chỉ số I bắt đầu từ 1. Phần 1/4 nhận các dòng 1, 5, 9… trong split. Mỗi phần có thư mục riêng và tiếp tục bằng `bench --resume THU_MUC_PHAN`. Chỉ so điểm với toàn bộ baseline sau khi ghép.

```sh
uv run --locked --extra sparrow main.py merge RUN1 RUN2 RUN3 RUN4 -o runs/merged-train --compare experiments/baselines/shelf/train
```

Thay RUN1…RUN4 bằng các thư mục chứa `run.json`. Lệnh ghép kiểm tra đủ phần, cấu hình, hash, checkpoint, CSV và chấm lại placement hợp lệ. Lệnh giữ log và các ca bị phạt, xuất theo thứ tự split vào thư mục mới. Mã thoát 1 nghĩa là đã ghép xong nhưng có ca lỗi hoặc timeout. Mã 2 báo không ghép được. Có thể dùng `report` với thư mục vừa ghép.

## Xem báo cáo HTML

```sh
uv run --locked --extra sparrow main.py report runs/LUOT_DEV -o runs/reports/dev.html --compare experiments/baselines/shelf/dev
```

Mở file HTML trong trình duyệt để xem kết quả, ảnh của các ca đại diện và các nhóm theo % WA, số mảnh mỗi bộ hoặc số đỉnh. Biểu đồ % WA chọn tối đa sáu khoảng quanh 80% ca ở giữa phân bố của lượt hiện tại. Hai nhóm ngoài cùng chứa các ca ở hai đầu. Khi so giữa các báo cáo, đọc ngưỡng ghi trên cột vì mỗi lượt có thể dùng khoảng khác nhau. Mục **Cấu hình & tái lập** lấy dữ liệu từ log của từng lượt. Thêm `--case set_000855` để đưa SVG của một ca cụ thể vào báo cáo khi lượt đó có placement. Lệnh đọc kết quả đã lưu và nhúng SVG sau khi kiểm tra lại số bộ và WA.

Thẻ **Tổng WA** hiển thị diện tích vải thừa theo m² và tỷ lệ trong ngoặc theo công thức `100 × tổng WA / tổng diện tích vải`. Ví dụ trên dev, `sparrow-auto` thừa 222,65 m² trên 900 m² (24,74%). Trong chi tiết ca, cận số bộ là `floor(L × W / diện tích một bộ)`, với diện tích một bộ bằng tổng diện tích mảnh nhân số lượng của từng loại. Khe 1 mm và hình dạng mảnh có thể làm số bộ xếp được thấp hơn cận.

Với baseline chỉ còn CSV, có thể cung cấp thư mục chứa các placement dựng lại qua `--recreated-placements DIR` hoặc `--recreated-reference-placements DIR` tương ứng. Các ảnh này có nhãn **Dựng lại**. Để lưu ghi chú, đặt file `notes.json` trong thư mục lượt chạy với các trường chuỗi tùy chọn `hypothesis`, `conclusion`, `next_step` và object `cases` ánh xạ ID ca sang ghi chú.
