# Nghiên cứu 2D nesting cho IT Hackathon 2026

Khung thực nghiệm chạy offline trên Python 3.14. Một solver nhận khuôn rập và trả các phép đặt. Checker đọc lại JSON đã xuất để phát hiện cả lỗi thuật toán lẫn lỗi ghi tọa độ. Bắt đầu bằng một input, sau đó so sánh các chiến lược trên cùng danh sách test. [Đề thi và quy tắc checker](sources/de-thi-va-checker.md)

[Phân tích train ngày 19/12/2026](docs/experiments/2026-12-19/README.md) so sánh ba solver trên 1.000 input, phân loại từng ca thua và hướng dẫn mở báo cáo ảnh. Đội chưa chốt solver.

[Tổng kết thí nghiệm ngày 13/12/2026](docs/experiments/2026-12-13/README.md) gồm kết quả 12 lượt trên dev, minh họa ghép cụm và kế hoạch nghiên cứu sau Hybrid.

## Cài đặt và chạy một test

Chạy từ thư mục gốc, với uv và Python 3.14. Cùng một file `uv.lock` được dùng cho tất cả thí nghiệm. Nếu checkout mới chưa có `dataset/train/`, lấy [dataset của BTC](https://github.com/miqua2308/ITHackathon.git) bằng hai lệnh dưới đây. Bỏ qua hai lệnh Git nếu dữ liệu đã có.

```sh
git clone https://github.com/miqua2308/ITHackathon.git dataset
git -C dataset checkout 74dc598ba24ae50e4b483cc6d452a932927db66c
```

```sh
uv sync --locked
uv run python -m unittest discover -s tests -v
uv run main.py solve dataset/train/set_000000.json -o runs/example/24.json --solver shelf
uv run main.py check dataset/train/set_000000.json runs/example/24.json
uv run main.py solve dataset/train/set_000000.json -o runs/example/25.json --rotate piece4=85
uv run main.py render dataset/train/set_000000.json runs/example/25.json -o runs/example/25.svg
```

Mở [sơ đồ 25 bộ](runs/example/25.svg) trong trình duyệt sau khi chạy. Mỗi màu đại diện cho một loại mảnh. Mảnh vi phạm có viền đỏ, phần mô tả SVG chứa thông báo lỗi. Lệnh `check` và `render` in JSON gồm `valid`, `n`, `WA` (mm²), `util` (0–1) và `errors`. Mỗi lỗi cho biết chỉ số trong mảng placements và mã bộ/mảnh nếu xác định được. Mã thoát 0 là hợp lệ, 1 là kết quả sai, 2 là lỗi gọi lệnh hoặc đọc input.

| Trên set_000000 | Bộ | Mảnh | WA (mm²) | Dùng vải |
|---|---:|---:|---:|---:|
| Shelf với góc gốc | 24 | 288 | 2.977.720,539156 | 66,91% |
| Shelf với `--rotate piece4=85` | 25 | 300 | 2.726.792,228288 | 69,70% |

Shelf xếp hộp bao theo chiều cao giảm dần, chừa khe 1,001 mm. Solver tăng số bộ mục tiêu, thu hẹp khoảng thử sau lần thất bại đầu tiên và giữ nghiệm hoàn chỉnh tốt nhất đã tìm thấy. Đây là heuristic. Có thể lặp `--rotate ID=GÓC` cho nhiều loại (độ, dương ngược chiều kim đồng hồ). Cấu hình 85° chỉ dùng cho ví dụ trên.

## Chạy và so sánh thí nghiệm

```sh
uv run main.py bench --split smoke --solver shelf
uv run main.py bench --split dev --solver shelf --seed 0
```

Mỗi lệnh in `Run:` kèm thư mục kết quả mới. Để so hai lượt, thay đường dẫn mẫu bên dưới bằng thư mục `dev` của lượt đầu. Bộ so sánh kiểm tra danh sách input và SHA-256 nội dung trước khi tính số thắng/hòa/thua và chênh lệch tổng WA. Benchmark quy dấu xuống dòng của input về LF khi tính SHA-256, đồng thời đọc được mốc cũ dùng hash CRLF trên Windows.

```sh
uv run main.py bench --split dev --solver shelf --seed 0 --compare runs/THU_MUC_DEV_LUOT_DAU
```

| Tập cố định | Cách chọn | Baseline shelf, seed 0 |
|---|---|---|
| [smoke](experiments/splits/smoke.txt) | 6 input train và 4 ca tổng hợp cho đa giác lõm, hình tròn, 256 đỉnh, đỉnh thẳng hàng và mảnh quá khổ | 10/10 hợp lệ, tổng WA 42.366.357,40 mm² |
| [dev](experiments/splits/dev.txt) | 100 input train khác smoke. Sắp train theo cận số bộ và tên file, chia danh sách còn lại thành 100 khoảng, chọn vị trí giữa mỗi khoảng | 100/100 hợp lệ, tổng WA 370.797.300,43 mm² |

Trong terminal, `bench` hiển thị thanh `tqdm` với số ca hoàn tất, tốc độ và ETA. Trên terminal rộng, mỗi ca đang chạy có một dòng riêng. Với cửa sổ hẹp, từng cập nhật được in phía trên thanh tiến độ để có thể đọc hết. `solve` cũng hiện ID ca, bước BLF/Sparrow, mục tiêu, lần thử, số bộ tốt nhất, thời gian đã qua và ngân sách solver còn lại. Khi bước kéo dài, trạng thái được làm mới ít nhất mỗi 5 giây. CPU và RAM được lấy mẫu mỗi giây cho tiến trình solver và worker Sparrow hiện hành. 100% CPU tương ứng một CPU logic, RAM là tổng RSS (MiB). `--` nghĩa là chưa có mẫu hoặc hệ điều hành không cho đo. Sau mỗi ca, `bench` in kết quả checker, số bộ/cận, WA và thời gian solver/checker.

Tiến độ dùng stderr. Chuyển stderr vào file sẽ thu được các dòng văn bản theo thời gian, ví dụ `uv run --extra sparrow main.py bench --split dev --solver sparrow-auto --num-workers auto 2> progress.log`. Thêm `--no-progress` vào `solve` hoặc `bench` để tắt phần này. Trong lúc chạy, CSV cập nhật theo thứ tự ca hoàn tất. Khi đủ ca, benchmark xuất CSV theo thứ tự của split.

Mỗi input chạy trong tiến trình riêng. `--timeout` mặc định 120 giây tính từ lúc khởi chạy đến khi solver xuất xong. Solver nhận 90% ngân sách để tìm kiếm. Checker chạy sau đó, thời gian chấm tách khỏi thời gian solver. Nghiệm rỗng hợp lệ có thể đạt 0 bộ. Nghiệm sai, solver lỗi hoặc quá giờ đều bị tính 0 bộ và WA bằng toàn tấm. Benchmark ghi nhận từng ca và tiếp tục. Mã thoát 1 nếu có ca lỗi hoặc timeout.

Mỗi thư mục run chứa:

- `run.json` ghi split, danh sách input, solver, tham số, seed, ngân sách giờ chạy, phiên bản dataset, Python, hệ điều hành và dấu vân tay mã nguồn/uv.lock. Git commit có thể là null khi chạy từ checkout chưa có commit.
- `placements/` chứa JSON solver đã xuất. Bố cục bị checker từ chối có thêm báo cáo lỗi cùng tên.
- `attempts/` lưu log theo ca cho các solver dùng Sparrow native và `py-strip-v3`.
- `results.csv` có một dòng mỗi test với SHA-256 input, trạng thái, số bộ, cận diện tích, tỉ lệ đạt cận, WA, tỉ lệ dùng vải, thời gian solver và lỗi.
- `summary.json` có tổng WA, thời gian, số ca lỗi/timeout, 5 input đạt tỉ lệ thấp nhất và kết quả so sánh khi dùng `--compare`.

Các lượt chạy và báo cáo HTML nằm trong `runs/` trên máy tạo thí nghiệm. Để tạo lại báo cáo trên checkout mới, chạy benchmark cho cả solver mốc và solver cần so trên cùng split, rồi dùng đường dẫn `Run:` của hai lượt khi gọi `report`.

### Chạy 1.000 ca train, tạm dừng và tiếp tục

Từ thư mục gốc, chạy một ca mỗi lần với CPU khả dụng, seed 0 và mốc so sánh `shelf/train`:

```sh
uv sync --locked --extra sparrow
uv run --locked --extra sparrow main.py bench --split train --solver sparrow-auto --jobs 1 --num-workers auto --seed 0 --timeout 120 --compare experiments/baselines/shelf/train
```

**Giữ đường dẫn ở dòng `Run:`.** Mỗi lần tạo benchmark mới, chương trình cấp một thư mục riêng. Giới hạn là 120 giây/ca, ngân sách solver 108 giây. Nếu trung bình 106 giây/ca, 1.000 ca tuần tự mất khoảng 29 giờ 27 phút.

- **Tạm dừng:** nhấn `Ctrl+C` một lần. Các ca đang chạy được chấm và lưu xong rồi benchmark thoát (mã 130 nếu còn ca). Nhấn lần hai để dừng sớm hơn. Ca dở được chạy lại từ đầu trong lượt tiếp tục.
- **Tiếp tục:** thay `runs/TEN_LUOT_TRAIN` bên dưới bằng thư mục đã in. Lệnh đọc lại solver, seed, thời gian, jobs, số worker và mốc so từ `run.json`. Có thể thêm `--no-progress`.
- **Theo dõi:** dòng `Resume:` hiện số ca đã lưu và số còn lại. ETA dựa vào các ca còn phải chạy. Chỉ một tiến trình được ghi vào mỗi thư mục run.

```sh
uv run --locked --extra sparrow main.py bench --resume "runs/TEN_LUOT_TRAIN"
```

Mỗi `cases/<ID>.json` xác nhận một ca đã chấm xong, gồm cả ca lỗi và timeout. Khi khôi phục, benchmark dựng lại CSV từ các file này, giữ nguyên điểm và thời gian cũ. Ca chỉ có placement hoặc log được chạy lại. Lượt đã đủ ca có thể dựng lại CSV và tổng kết mà không gọi solver. Resume kiểm tra split, hash input, mã solver/checker/benchmark, môi trường Python và thư viện. Nếu chế độ `auto` trên máy mới sẽ chọn số worker hoặc jobs khác, benchmark báo cấu hình cũ và mới trước khi chạy. Các lượt cũ tạo trước khi có thư mục checkpoint vẫn dùng được với `report`.

Sau khi hoàn tất, xem `summary.json` trong thư mục run hoặc tạo báo cáo HTML:

```sh
uv run --locked main.py report "runs/TEN_LUOT_TRAIN" --compare experiments/baselines/shelf/train -o runs/reports/sparrow-train.html
```

### Theo dõi trực tiếp trong terminal

Xem demo khoảng 18 giây từ đóng gói đến ghép 12 phần của 8 VM. Demo mô phỏng 3.000 lượt giải, gồm cả mất kết nối và timeout. Không cần tài khoản Azure hay dataset.

```sh
uv run --locked --extra sparrow main.py monitor demo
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

Benchmark mới cập nhật `.live.json` trong thư mục run khoảng mỗi giây. Khi có `--no-progress`, monitor vẫn thấy ID ca và checkpoint nhưng thiếu bước solver và số bộ tạm thời. Lượt cũ có thể đọc từ checkpoint hoặc CSV đã hoàn tất. WA phần trăm tính theo tổng WA chia tổng diện tích của các ca có điểm, kể cả ca bị phạt. ETA lấy thời gian solver cộng checker trung bình mỗi ca nhân số ca còn lại, chia số job đồng thời của máy. Trên Azure, ETA tính riêng theo thời gian từng solver trên mỗi phần rồi lấy phần lâu nhất. Mỗi solver có 179 ca trên pilot hoặc 1.000 ca trên train. Các tập đã hoàn thành có thể khác nhau nên chỉ so điểm khi đã ghép đủ. Thời gian truyền và ghép dữ liệu tính riêng khỏi ước lượng này.

Để đổi giao diện, mỗi [khối hiển thị](experiments/monitor/panels/) có hàm `lines(frame, width)` nhận cùng một [Frame](experiments/monitor/model.py). Đăng ký khối và thứ tự mặc định tại [PANELS](experiments/monitor/panels/__init__.py). Các nguồn [demo](experiments/monitor/demo.py), [local](experiments/monitor/local.py) và [Azure](experiments/monitor/cloud.py) cung cấp dữ liệu độc lập với bố cục.

### Chia benchmark và chạy trên Azure

Xem [hướng dẫn chạy ba solver trên 8 VM Azure](docs/azure.md). Tổng 24 vCPU chạy tối đa 12 ca song song, mỗi ca có 2 vCPU. Bộ `v4` chạy [V4.1, V4.2 và V4.3](docs/azure.md#ba-thử-nghiệm-v4). Bộ `classic` mặc định vẫn chạy hai Hybrid cũ và Py-strip V3. Hai bộ này chạy trên 1.000 input. Bộ [pilot](docs/azure.md#pilot-trên-dev-và-ca-khó) chạy V4.3, V4.4 và V5.0 trên 179 input của dev và nhóm khó. Trong từng bộ, ba solver nhận cùng input, cùng seed và cùng máy cho mỗi input. Mỗi VM tự yêu cầu giải phóng khi xong, có hẹn giờ dự phòng 10 giờ.

Lệnh sau chỉ đọc manifest trên máy. Khi chạy thật, `collect` ghép 12 phần cho từng solver và tạo `runs/azure/BATCH/report.html` cùng `comparison.json`.

```sh
uv run --locked --extra sparrow python -m experiments.azure plan --suite v4
```

Để tự chia trên máy khác, thêm `--shard I/N --batch-id TEN_LUOT` vào `bench`. Dùng cùng tên lượt, tham số, mã nguồn và môi trường cho cả N phần. Chỉ số I bắt đầu từ 1. Phần 1/4 nhận các dòng 1, 5, 9… trong split. Mỗi phần có thư mục riêng và tiếp tục bằng `bench --resume THU_MUC_PHAN`. Chỉ so điểm với toàn bộ baseline sau khi ghép.

```sh
uv run --locked --extra sparrow main.py merge RUN1 RUN2 RUN3 RUN4 -o runs/merged-train --compare experiments/baselines/shelf/train
```

Thay RUN1…RUN4 bằng các thư mục chứa `run.json`. Lệnh ghép kiểm tra đủ phần, cấu hình, hash, checkpoint, CSV và chấm lại placement hợp lệ. Lệnh giữ log và các ca bị phạt, xuất theo thứ tự split vào thư mục mới. Mã thoát 1 nghĩa là đã ghép xong nhưng có ca lỗi hoặc timeout. Mã 2 báo không ghép được. Có thể dùng `report` với thư mục vừa ghép.

### Xem báo cáo HTML

```sh
uv run main.py report runs/LUOT_DEV -o runs/reports/dev.html --compare experiments/baselines/shelf/dev
```

Mở file HTML trong trình duyệt để xem kết quả, ảnh của các ca đại diện và các nhóm theo % WA, số mảnh mỗi bộ hoặc số đỉnh. Biểu đồ % WA chọn tối đa sáu khoảng quanh 80% ca ở giữa phân bố của lượt hiện tại. Hai nhóm ngoài cùng chứa các ca ở hai đầu. Khi so giữa các báo cáo, đọc ngưỡng ghi trên cột vì mỗi lượt có thể dùng khoảng khác nhau. Mục **Cấu hình & tái lập** lấy dữ liệu từ log của từng lượt. Thêm `--case set_000855` để đưa SVG của một ca cụ thể vào báo cáo khi lượt đó có placement. Lệnh đọc kết quả đã lưu và nhúng SVG sau khi kiểm tra lại số bộ và WA.

Thẻ **Tổng WA** hiển thị diện tích vải thừa theo m² và tỷ lệ trong ngoặc: `100 × tổng WA / tổng diện tích vải`. Ví dụ trên dev, `sparrow-auto` thừa 222,65 m² trên 900 m² (24,74%). Trong chi tiết ca, cận số bộ là `floor(L × W / diện tích một bộ)`, với diện tích một bộ bằng tổng diện tích mảnh nhân số lượng của từng loại. Khe 1 mm và hình dạng mảnh có thể làm số bộ xếp được thấp hơn cận.

Với baseline chỉ còn CSV, có thể cung cấp thư mục chứa các placement dựng lại qua `--recreated-placements DIR` hoặc `--recreated-reference-placements DIR` tương ứng. Các ảnh này có nhãn **Dựng lại**. Để lưu ghi chú, đặt file `notes.json` trong thư mục lượt chạy với các trường chuỗi tùy chọn `hypothesis`, `conclusion`, `next_step` và object `cases` ánh xạ ID ca sang ghi chú.

### Thử thêm một bộ bằng Sparrow

`--solver sparrow` chạy BLF để lấy mốc `n`, rồi dùng spyrrow 0.10.0 xếp đúng `n+1` bộ trên dải có chiều cao bằng khổ vải. Đa giác được xoay tự do, hoặc cố định góc theo từng ID bằng `--rotate`. Nếu các mảnh vừa vải và checker xác nhận đủ bộ, đúng hình, đúng khe, solver trả bố cục mới. Input có hình tròn, worker lỗi, hết giờ hoặc chưa đạt mục tiêu đều dùng bố cục BLF. [API spyrrow](https://spyrrow.readthedocs.io/en/latest/api.html)

```sh
uv sync --locked --extra sparrow
uv run --locked --extra sparrow python -m unittest discover -s tests -v
uv run --extra sparrow main.py solve dataset/train/set_000599.json --solver sparrow -o runs/example/sparrow.json --solver-log runs/example/sparrow-log.json
uv run main.py bench --split sparrow-pilot --solver blf --jobs 8
uv run --extra sparrow main.py bench --split sparrow-pilot --solver sparrow --jobs 8 --compare runs/LUOT_PILOT_BLF
uv run main.py report runs/LUOT_PILOT_SPARROW -o runs/reports/sparrow-pilot.html --compare runs/LUOT_PILOT_BLF
```

Thay hai đường dẫn `LUOT_PILOT_*` bằng thư mục lệnh bench in ra. [Pilot cố định](experiments/splits/sparrow-pilot.txt) gồm 5 ca có tỉ lệ `n / cận diện tích` thấp nhất và 5 ca cao nhất trên mốc BLF của dev, sắp theo ID khi bằng nhau. Để đánh giá trên 100 ca, dùng `--split dev` và một lượt BLF cùng split.

Mặc định mỗi lần thử dùng một worker native, seed của CLI và khe 1,1 mm để có dư địa cho sai số tọa độ. Các lượt 3 giây, 12 giây và phần ngân sách còn lại đều bắt đầu lại với cùng mục tiêu. Solver dừng ngay ở nghiệm đầu tiên qua checker. Ngân sách theo thời gian nên số phép tìm kiếm có thể khác khi tải máy thay đổi. Trong thư mục run, `attempts/<ID>.json` ghi số bộ BLF, mục tiêu, chiều dài dải (mm), thời gian và lý do chấp nhận hoặc trả về BLF. Mở chi tiết ca trong HTML để xem log cùng ảnh.

Kết quả đo trên dev (100 ca đa giác, seed 0, 8 jobs, giới hạn 120 giây/ca):

| Solver | Tổng bộ | Tổng WA (m²) | p95 mỗi ca | Qua checker |
|---|---:|---:|---:|---:|
| BLF | 1.447 | 339,294 | 5,22 s | 100/100 |
| BLF + Sparrow, mục tiêu thêm một bộ | 1.547 | 293,018 | 9,54 s | 100/100 |

Pilot thắng 10/10. Trên dev, 97 ca đạt mục tiêu ở lượt 3 giây và 3 ca cần lượt 12 giây. Tổng WA giảm 13,64%. Thời gian mỗi ca trong bảng gồm cả bước chạy BLF.

### Để Sparrow tự tăng số bộ

`sparrow-auto` chạy BLF một lần. Bắt đầu từ số bộ của BLF, solver tăng mục tiêu từng bộ, dựng lại toàn bộ bố cục bằng Sparrow và giữ nghiệm mới mỗi khi checker xác nhận. Từng mục tiêu dùng cùng seed, khe và lịch ngân sách như `sparrow`. Tất cả mục tiêu dùng chung deadline. Khi chạm cận diện tích, hết thời gian hoặc lần thử cuối thất bại, solver xuất bố cục tốt nhất đã giữ. Ca có hình tròn dùng BLF.

```sh
uv run --extra sparrow main.py bench --split sparrow-pilot --solver sparrow-auto --jobs 8 --compare runs/LUOT_PILOT_SPARROW
uv run --extra sparrow main.py bench --split dev --solver sparrow --jobs 8
uv run --extra sparrow main.py bench --split dev --solver sparrow-auto --jobs 8 --compare runs/LUOT_DEV_SPARROW
uv run main.py report runs/LUOT_DEV_AUTO -o runs/reports/sparrow-auto-dev.html --compare runs/LUOT_DEV_SPARROW --case set_000599 --case set_000224
```

Dùng thư mục `sparrow` một bước của đúng split làm mốc. Trong `attempts/<ID>.json`, `best_n` là số bộ được xuất. `best_elapsed_s` là số giây từ lúc vào solver (gồm cả BLF) đến lúc tìm được nghiệm đó. Mỗi lần tăng bộ thành công có `accepted_elapsed_s`. Trường `outcome` mô tả lý do dừng, kể cả khi lần thử mục tiêu cuối hết giờ và bố cục trước đó vẫn hợp lệ.

Để dồn CPU cho **một ca mỗi lần** trên Windows, Linux hoặc macOS, dùng cùng một lệnh:

```sh
uv run --extra sparrow main.py bench --split dev --solver sparrow-auto --jobs 1 --num-workers auto
```

`solve` cũng nhận `--num-workers auto`. Chương trình tính số worker lúc bắt đầu lượt chạy. Với 12 CPU logic khả dụng, `--jobs 1` cấp 12 worker/ca, còn `--jobs 4` cấp 3 worker/ca. Khi chia không hết, số worker mỗi ca làm tròn xuống. Trong chế độ auto, số ca chạy cùng lúc tối đa bằng số CPU khả dụng và số input. `run.json` ghi số jobs, số CPU phát hiện và số worker đã cấp. Các worker của một ca cùng tìm một mục tiêu Sparrow.

Linux dùng số CPU tiến trình được phép chạy và quota cgroup v1/v2 đọc được, gồm cả giới hạn ở nhóm cha. Windows xét affinity mask của tiến trình trong processor group hiện tại. Với hạn mức riêng của hệ thống chấm hoặc máy Windows nhiều processor group, có thể chỉ định số worker bằng số nguyên. Bỏ cờ dùng 1 worker để tái lập các lượt cũ.

Để thử nhiều worker trên cùng một ca, đặt `--num-workers` ở lệnh `solve` hoặc `bench` của Sparrow. `--jobs` điều khiển số ca benchmark xử lý đồng thời. Ví dụ, `--jobs 4 --num-workers 2` cho phép tối đa 4 ca cùng chạy, mỗi ca cấp 2 worker trong một lần gọi Sparrow. Deadline vẫn tính bằng thời gian thực cho từng ca. Giá trị thực dùng được ghi trong `run.json` và log từng ca.

```bash
uv run --extra sparrow main.py bench --split sparrow-pilot --solver sparrow-auto --seed 0 --jobs 1 --num-workers 1
uv run --extra sparrow main.py bench --split sparrow-pilot --solver sparrow-auto --seed 0 --jobs 1 --num-workers 2 --compare runs/LUOT_1_WORKER
uv run main.py report runs/LUOT_2_WORKER --compare runs/LUOT_1_WORKER -o runs/workers.html
```

Trên máy arm64 10 CPU logic, cấu hình khuyến nghị cho các lượt nghiên cứu `dev` là `--solver sparrow-auto --num-workers 2 --jobs 4`. Bảng ghi tổng WA cuối cùng (m²) trên cùng input và cùng seed, với giới hạn 120 giây/ca, ngân sách solver 108 giây.

| Split | Seed | Jobs | 1 worker | 2 worker | Thay đổi WA | Thắng / hòa / thua của 2 worker |
|---|---:|---:|---:|---:|---:|---:|
| Pilot (10 ca) | 0 | 1 | 20,498 | 18,708 | −8,73% | 5 / 5 / 0 |
| Dev (100 ca) | 0 | 4 | 218,334 | 205,348 | −5,95% | 35 / 64 / 1 |
| Dev (100 ca) | 1 | 4 | 219,320 | 210,456 | −4,04% | 30 / 66 / 4 |

Cả bốn lượt dev hoàn tất trong khoảng 44,1 phút/lượt. Tất cả bố cục qua checker. Trên 90 ca dev ngoài pilot, 2 worker giảm tổng WA thêm 12,22 m² ở seed 0 và 9,28 m² ở seed 1 so với 1 worker. Thí nghiệm đo thời gian thực trên máy này. Chi phí CPU cộng dồn và cấu hình 8 jobs × 2 worker chưa được đo.

Mục **Thời gian theo bước** tổng hợp số ca đã thử, số ca đạt và trung vị thời gian cho BLF, Sparrow `n+1`, `n+2`… Bấm ID ca để xem số lần thử, tổng thời gian worker và mốc có bố cục cho từng mục tiêu. Lượt mới ghi `blf_seconds` ngay khi BLF trả về. Với log cũ thiếu số đo, bảng hiện **Chưa ghi**.

Trong **Thời gian theo bước**, mục **Checker cuối** hiển thị số ca có số đo, trung vị, p95 và tổng thời gian của hàm `validate` trên JSON đầu ra đã đọc. Benchmark lưu thời gian này vào cột `checker_seconds` của `results.csv` sau khi solver kết thúc. Để đo lại lượt cũ từ placement đã lưu, thêm `--remeasure-checker` vào lệnh `report`. Báo cáo ghi rõ nguồn của số đo. Cột **Thời gian checker** ngay cạnh **Thời gian chạy** trong chi tiết ca cộng thời gian gọi cùng hàm khi Sparrow xét từng mục tiêu, thuộc ngân sách của solver. Lượt cũ thiếu số đo hiện **Chưa ghi**.

Trên 100 ca dev (seed 0, 8 jobs), `sparrow-auto` đạt 1.743 bộ so với 1.547 của `sparrow`. Tổng WA giảm từ 293,018 xuống 222,647 m², với 87 ca thắng, 13 hòa và 100 bố cục hợp lệ. Thời gian p95 tăng từ 9,54 lên 106,16 giây/ca. Trung vị thời điểm đạt nghiệm tốt nhất là 21,74 giây. Có 18 ca vẫn cải thiện sau giây 60. Ở 51 ca, tiến trình native của lần thử cuối bị ngắt theo deadline và solver xuất nghiệm đã giữ.

### Kiểm tra chiều dài thực tế của bố cục

Các solver dùng Sparrow native đo `max_x − min_x` trên tất cả đỉnh của các mảnh sau xoay và dịch. Chiều dài dải Sparrow có thể tính cả phần trống ở hai đầu. Bố cục đã nằm trong biên được giữ nguyên. Nếu bố cục lệch ngang nhưng vẫn đủ chỗ, solver dịch tất cả mảnh cùng một khoảng để căn giữa theo trục x. Cả hai biên áp dụng dung sai của checker. Checker vẫn kiểm tra JSON đã xuất, bao gồm cả biên y, khe giữa các mảnh và số bộ.

Trong log từng lần thử, `strip_length_mm` là chiều dài dải Sparrow, `occupied_length_mm` là khoảng từ đỉnh trái nhất đến đỉnh phải nhất, `x_shift_mm` là độ dịch ngang đã áp dụng. Giá trị 0 nghĩa là giữ nguyên vị trí, `null` nghĩa là các mảnh chiếm quá chiều dài vải. Ví dụ trên `set_000166`, dải 6.000,058 mm chứa 29 bộ chỉ chiếm 5.997,855 mm trên trục x và qua checker ngay tại vị trí gốc.

### Dừng sớm trong từng lần thử Sparrow

`sparrow-auto-early-exit` giữ nguyên BLF, thứ tự thử từng bộ, seed và lịch ngân sách của `sparrow-auto`. Mỗi lần thử vẫn xếp lại từ đầu. Worker đọc hàng đợi tiến độ của `spyrrow` mỗi 10 ms. Khi thấy bố cục khả thi đầu tiên có các mảnh chiếm vừa chiều dài vải trong Exploration hoặc Compression, worker xuất bố cục rồi dừng. Nếu Exploration chưa tìm được bố cục vừa vải, Sparrow vẫn chạy Compression. Nếu không bắt được sự kiện phù hợp, worker trả kết quả cuối như Auto.

Tiến trình cha dựng lại JSON và kiểm tra từng ứng viên vừa khổ. Chỉ khi checker xác nhận đủ số bộ và hợp lệ, solver mới tăng mục tiêu. Nếu bị từ chối, solver thử lại cùng mục tiêu khi còn lượt và ngân sách. Nó luôn giữ bố cục tốt nhất trước đó. Benchmark chấm lại file đầu ra độc lập.

```bash
uv run --locked --extra sparrow main.py solve dataset/train/set_000349.json -o runs/example/early.json --solver sparrow-auto-early-exit --num-workers 2 --budget 108 --solver-log runs/example/early-log.json
uv run --locked --extra sparrow main.py bench --split dev --solver sparrow-auto --jobs 4 --num-workers 2 --seed 0 --timeout 120
uv run --locked --extra sparrow main.py bench --split dev --solver sparrow-auto-early-exit --jobs 4 --num-workers 2 --seed 0 --timeout 120 --compare runs/LUOT_DEV_AUTO
uv run --locked main.py report runs/LUOT_DEV_EARLY --compare runs/LUOT_DEV_AUTO -o runs/reports/early-vs-auto.html --case set_000349
```

Thay `runs/LUOT_DEV_AUTO` và `runs/LUOT_DEV_EARLY` bằng thư mục mà từng lệnh `bench` tạo ra. Mục **Thời điểm đạt số bộ cuối cùng** tính từ lúc bắt đầu solver đến lần đầu đạt kết quả cuối của từng ca (`best_elapsed_s`). Solver có thể dành toàn bộ thời gian còn lại để thử thêm bộ. Trong chi tiết ca, `exit_phase` ghi giai đoạn trả về của worker. Thống kê theo giai đoạn chỉ đếm các mục tiêu được checker chấp nhận.

#### Kết quả Early Exit trên dev

So với lượt Auto đã lưu trên cùng 100 input, seed 0, 4 jobs × 2 worker, ngân sách solver 108 giây và giới hạn 120 giây/ca. Hai lượt dùng cùng phiên bản Python, Sparrow và checker. Mã theo dõi tiến độ và lưu checkpoint khác nhau giữa hai lượt. Mốc giữa lấy từ log của lượt chạy đủ thời gian.

| Mốc | WA Auto (m²) | WA Early Exit (m²) | Thắng / hòa / thua của Early Exit |
|---|---:|---:|---:|
| 15 giây | 245,500 | 226,630 | 42 / 58 / 0 |
| 30 giây | 220,198 | 212,835 | 25 / 75 / 0 |
| 60 giây | 213,839 | 209,676 | 11 / 89 / 0 |
| Kết thúc | 205,348 | 198,700 | 22 / 77 / 1 |

Early Exit xếp được 1.808 bộ so với 1.787 của Auto, giảm 3,24% tổng WA. Cả 200 bố cục đều hợp lệ theo checker nội bộ. Trong 361 lần tăng số bộ của Early Exit, 293 nghiệm xuất hiện ở Exploration và 68 ở Compression.

Lấy số bộ thấp hơn trong hai kết quả cuối của từng ca làm mục tiêu chung, Early Exit đạt mục tiêu nhanh hơn ở 99/100 ca. Trung vị thời gian đạt mục tiêu giảm từ 24,51 xuống 13,52 giây. Trung vị thời điểm đạt số bộ cuối của mỗi solver giảm từ 24,59 xuống 17,96 giây. Tổng thời gian chạy mỗi ca vẫn khoảng 106 giây vì solver tiếp tục thử thêm bộ. Đây là kết quả của một seed.

### Hybrid kết hợp V2 và Sparrow native

`sparrow-hybrid` dùng hai bước đầu của V2 để lấy cận dưới thay cho BLF. **1A** thử xếp dải theo hàng và cột, gồm các cặp xoay 180°. **1B** dồn các dải và thử lấp hõm để tăng thêm bộ. Với ngân sách 108 giây, mốc dừng của 1A là 1,5 giây và của cả hai bước là 3,5 giây tính từ đầu solver. Đây là các mốc kiểm tra thời gian trong vòng lặp. Solver có thể kết thúc bước sớm hơn.

Sau khi checker xác nhận được `n` bộ, Sparrow native thử xếp lại toàn bộ `n+1` bộ từ đầu với Early Exit. V2 cung cấp số bộ ban đầu và bố cục dự phòng. Vị trí mảnh của V2 không khóa các lần thử tiếp theo. Hybrid bỏ qua Stage 2 của V2. Ca có hình tròn giữ kết quả V2 1A/1B. Khi chạm cận diện tích, solver trả nghiệm ngay.

```bash
uv run --locked --extra sparrow main.py solve dataset/train/set_000349.json --solver sparrow-hybrid --num-workers 2 --budget 108 --solver-log runs/example/hybrid-log.json -o runs/example/hybrid.json
uv run --locked --extra sparrow main.py bench --split dev --solver sparrow-hybrid --jobs 4 --num-workers 2 --seed 0 --timeout 120 --compare runs/LUOT_DEV_EARLY
uv run --locked main.py report runs/LUOT_DEV_HYBRID --compare runs/LUOT_DEV_EARLY -o runs/reports/hybrid-vs-early.html --case set_000349
```

Thay tên thư mục lượt chạy bằng đường dẫn thực tế. Log `initial_steps` lưu kết quả, thời gian, chi phí checker và từng lần tăng số bộ của 1A và 1B. `initial_n` là cận dưới trước khi gọi Sparrow. Các mốc thời gian trong báo cáo tính cả nghiệm được xác nhận giữa chừng trong 1A và 1B.

#### Kết quả Hybrid trên dev

So cùng 100 input, seed 0, 4 jobs × 2 worker, giới hạn 120 giây/ca và ngân sách solver 108 giây. Hai lượt mốc dùng log đã lưu. Cả 300 bố cục qua checker nội bộ.

| Solver | Tổng bộ | WA (m²) | Lượt gọi Sparrow | Trung vị đạt số bộ cuối | Trung vị chạy cả ca |
|---|---:|---:|---:|---:|---:|
| Auto | 1.787 | 205,348 | 674 | 24,59 s | 105,98 s |
| Early Exit | 1.808 | 198,700 | 767 | 17,96 s | 105,68 s |
| Hybrid | 1.817 | 195,494 | 398 | 0,25 s | 105,82 s |

Hybrid giảm 1,61% WA so với Early Exit (10 thắng, 89 hòa, 1 thua) và 4,80% so với Auto (30 thắng, 69 hòa, 1 thua). Mốc 0,25 giây phản ánh 52 ca đã đạt số bộ cuối ngay trong 1A. Có 21 ca đạt số bộ cuối sau giây 60. Thời gian p95 để đạt số bộ cuối của Hybrid là 100,83 giây.

1A xếp 1.762 bộ, cao hơn BLF ở 99 ca và hòa 1 ca. 1B thêm 4 bộ trên 4 ca, mất trung vị 3,31 giây/ca. Sparrow native thêm 51 bộ trên 45 ca. Ở `set_000035`, 1B nâng từ 14 lên 15 bộ sau 1,73 giây, vượt kết quả cuối của Early Exit. Ở `set_000166`, Hybrid giữ 28 bộ trong khi Early Exit đạt 29. Thí nghiệm dùng một seed. Muốn đo riêng tác động của 1B lên WA cuối, cần chạy đối chứng chỉ dùng 1A trước Sparrow.

### Ba solver V4

`v4.1` chạy hai cách lấp khe V3 song song, giữ bố cục có nhiều bộ nhất qua checker. `v4.2` thêm Sparrow để xếp lại với một bộ mới. `v4.3` chừa tối đa 6 giây mỗi mục tiêu để sửa cục bộ dải còn nhô tối đa 50 mm. Cả ba chạy độc lập, cùng định dạng output và log. Xem [cấu hình thí nghiệm và cách chạy Azure](docs/azure.md).

```sh
uv run --locked --extra sparrow main.py solve dataset/train/set_000822.json --solver v4.3 --num-workers 2 --solver-log runs/example/v43-log.json -o runs/example/v43.json
uv run --locked --extra sparrow main.py check dataset/train/set_000822.json runs/example/v43.json
uv run --locked --extra sparrow main.py monitor demo --suite v4
```

Đổi `--solver` thành `v4.1` hoặc `v4.2` để chạy riêng từng bản. V4.1 chạy được với môi trường cơ bản. Khi có hình tròn, cả ba dừng sau hai nhánh V3.

Cùng lệnh trên hỗ trợ `v4.4` (chia thứ tự thử cho hai worker) và `v5.0` (quét thêm khe khi kẹt). Để thử tại máy, dùng `bench --split dev-hard` cho 179 ca hoặc `bench --split hard` cho 82 ca khó, kèm `--solver v5.0 --num-workers 2 --jobs 1`. Xem [phương pháp chọn ca và giới hạn của hai bản](docs/azure.md#pilot-trên-dev-và-ca-khó).

### Py-strip V3 và Hybrid V3 EE

Hai solver từ [nhánh của vngthin, commit f748a36](https://github.com/onecot/irregular-nesting-2d/commit/f748a361255ad020c5c93b8f21c4582345adde31) có tên riêng trong `solve` và `bench`. Lượt Azure chạy cả hai cùng `sparrow-hybrid` để đối chiếu.

| Solver | Khởi tạo với ngân sách 108 giây | Sau khi có bố cục ban đầu |
|---|---|---|
| `sparrow-hybrid` | V2 1A/1B, mốc 3,5 giây | Thử mỗi mục tiêu trong 3 giây, 12 giây rồi dùng thời gian còn lại nếu cần |
| [`py-strip-v3`](nesting/solvers/sparrow_v3.py) | V3 xét tối đa 6 phương án xếp dải, mốc 26 giây cho 1A/1B | Trả bố cục tốt nhất đã kiểm tra. Chạy bằng Python, NumPy và Shapely |
| [`hybrid-v3-ee`](nesting/solvers/sparrow_hybrid.py) | V3 tập trung vào 2 phương án đầu, ngân sách 29 giây, mốc 24 giây cho 1A/1B | Gọi Sparrow native một lần cho mỗi mục tiêu `n+1`. Khi checker chấp nhận thì tăng mục tiêu. Nếu thất bại thì giữ bố cục trước đó |

V3 dồn dải nhiều vòng rồi thử lấp hõm theo kích thước và quét lưới. Phần xếp dải của V3 chừa 0,0001 mm mỗi mép, nên có thể bỏ qua mảnh vừa khít biên. V2 vẫn cho phép đặt sát mép. Với ca có hình tròn, `hybrid-v3-ee` dùng cấu hình đầy đủ của `py-strip-v3` và bỏ qua Sparrow native.

Chạy một ca mẫu và kiểm tra JSON bằng các lệnh sau.

```sh
uv run --locked main.py solve experiments/cases/concave.json --solver py-strip-v3 --solver-log runs/example/v3-log.json -o runs/example/v3.json
uv run --locked main.py check experiments/cases/concave.json runs/example/v3.json
uv run --locked --extra sparrow main.py solve experiments/cases/concave.json --solver hybrid-v3-ee --num-workers 2 --solver-log runs/example/hybrid-v3-log.json -o runs/example/hybrid-v3.json
uv run --locked main.py check experiments/cases/concave.json runs/example/hybrid-v3.json
```

Cả hai ghi từng lần tăng số bộ trong 1A và 1B để `report` so sánh theo thời gian. Với `hybrid-v3-ee`, worker xét ứng viên dài tối đa `L + 25 mm`, đo khoảng chiếm chỗ thực trên cả hai trục và dịch đồng loạt nếu cần. Kích thước tấm vải khi chấm vẫn là `L × W`. Cột checker cộng thời gian kiểm tra trong worker và lần xác nhận ở tiến trình cha. Thời gian chạy worker đã bao gồm phần kiểm tra bên trong nó.

### So sánh sparrow-auto và sparrow-v2

`sparrow-v2` là solver Python riêng của nhóm, dùng NumPy và Shapely. Tên v2 dùng cho chiến lược xếp dải và lấp hõm trong repo. `sparrow-auto` gọi Sparrow native qua `spyrrow`. Cả hai dùng cùng định dạng JSON và checker nội bộ.

| Bước | [sparrow-auto](nesting/solvers/sparrow.py) | [sparrow-v2](nesting/solvers/sparrow_v2.py) |
|---|---|---|
| Lấy nghiệm đầu | Shelf xếp hộp bao theo hàng. BLF thử thêm một bộ, đặt từng mảnh ở vị trí khả thi thấp nhất rồi trái nhất trong các điểm đã lấy mẫu. | Thử hàng ngang và cột dọc. Với từng loại mảnh, so cách lặp cùng chiều với cách xoay xen kẽ 180°. Ước tính sức chứa và đổi hướng từng loại để tăng số bộ. |
| Thử thêm bộ | Mỗi lần gọi native nhận toàn bộ nhu cầu cho `n+1` bộ. Sparrow khám phá cách xếp và nén chiều dài dải có chiều cao cố định. Nghiệm `n` được giữ riêng để dự phòng. | Đầu tiên dựng lại các dải cho `n+1`, dịch cả dải và chèn phần còn thiếu vào hõm hoặc vùng trống trên lưới. Nếu bước này dừng, sao chép nghiệm tốt nhất và chèn thêm một bộ. |
| Xử lý xung đột | Nghiệm native phải vừa chiều dài vải và qua checker. Tăng tiếp mục tiêu sau mỗi lần thành công. | Cho phép chồng lấn tạm thời. Guided Local Search tăng phạt các cặp còn va chạm, dịch và xoay cả mảnh cũ lẫn mới. Checker chấm hình gốc sau mỗi lượt. Khi kẹt, có thể tháo một cụm để xếp lại hoặc thử từ đầu nếu mục tiêu có tối đa 500 mảnh và còn giờ. |
| Giới hạn | Gọi lại từ đầu giúp đổi toàn bộ bố cục, tốn thời gian khi cần đi qua nhiều mục tiêu. Input có hình tròn dùng BLF. | Hình tròn được xét trực tiếp. Dải lặp tận dụng mảnh giống nhau, nhưng dễ để lại khe khó dùng giữa các loại. Sau hai lượt mở rộng liên tiếp thất bại, v2 giữ nghiệm tốt nhất. |

Trên ca [concave](experiments/cases/concave.json), mỗi bộ có 2 chữ L và 3 hình vuông. Hai chữ L đầu tiên cùng chiều của BLF chiếm khoảng 1.201 mm ngang. V2 xoay chữ L thứ hai 180°, ghép cặp trong khoảng 761 mm và để lại hõm cho hình vuông. Ở các mục tiêu sau, Sparrow native cũng có thể xoay tự do. Xem [các pha của Sparrow](https://github.com/JeroenGar/sparrow) và [API spyrrow](https://spyrrow.readthedocs.io/en/latest/api.html).

```sh
uv run --locked main.py solve experiments/cases/concave.json --solver sparrow-v2 --seed 0 --budget 20 -o runs/example/v2.json
uv run --locked main.py check experiments/cases/concave.json runs/example/v2.json
uv run --locked main.py bench --solver sparrow-v2 --split smoke --jobs 1 --timeout 20
```

`--rotate ID=GÓC` cố định hướng của loại đa giác tương ứng. Với v2, dùng `--jobs` để chạy nhiều ca song song. `--num-workers` dành cho V4 và các solver gọi Sparrow native. `--solver-log` hỗ trợ các solver này và `py-strip-v3`. Benchmark v2 lưu placement, điểm, thời gian chạy, thời gian checker cuối và cấu hình để dùng với `report`, `--compare` và `--resume`.

#### Tạo GIF từ bố cục thực

Cài `ffmpeg` và `rsvg-convert` (librsvg) trong PATH. Trên macOS có thể dùng `brew install ffmpeg librsvg`. Chạy từ thư mục gốc.

```sh
uv run --locked --extra sparrow python -m experiments.animate experiments/cases/concave.json --budget 20 --num-workers 2 --seed 0 -o runs/solver-walkthrough/concave.gif
uv run --locked --extra sparrow python -m experiments.animate dataset/train/set_000877.json --budget 20 --num-workers 2 --seed 0 -o runs/solver-walkthrough/set_000877.gif
```

Hai solver chạy lần lượt với ngân sách riêng. GIF ghép các mốc tính từ lúc từng solver bắt đầu, mỗi mốc giữ khoảng một giây để đọc. Bên trái có mẫu bố cục từ `ProgressQueue` khi Sparrow đang khám phá và nén dải. Bên phải có các lần đổi dải, lấp hõm, chèn bộ và gỡ va chạm. Viền đỏ đánh dấu mảnh sai khe hoặc vượt biên. **Đang giữ** là điểm của nghiệm đã chấp nhận, kể cả khi ảnh đang hiện một lần thử dở dang.

File JSON cùng tên lưu input, seed, ngân sách, số worker Auto và từng khung với thời điểm quan sát, bố cục, số bộ đã giữ và kết quả kiểm tra lại. Ghi hình có chi phí lấy mẫu. Dùng `bench` khi so hiệu năng trên cả split.

### Thử mục tiêu bằng chặt nhị phân

`sparrow-binary` bắt đầu từ nghiệm BLF `L` và cận diện tích `U`. Khi khoảng còn rộng, mục tiêu là điểm giữa làm tròn lên. Mỗi lượt thăm dò cho Sparrow 3 giây, giới hạn tiến trình worker khoảng 6 giây. Nếu checker chấp nhận, solver giữ bố cục mới và nâng `L`. Một lần trượt chỉ hạ giới hạn thăm dò tạm thời. Solver dành tối thiểu 16 giây trong ngân sách còn lại trước khi mở một lượt thăm dò, để có thể quay lại `L+1`. Khi thu hẹp xong hoặc sắp hết giờ, nó thử `L+1` theo lịch của solver tuần tự và bỏ qua lượt 3 giây nếu mục tiêu đó đã trượt ở pha thăm dò. Hình tròn dùng nghiệm BLF.

```sh
uv run --extra sparrow main.py bench --split sparrow-pilot --solver sparrow-binary --seed 0 --jobs 8 --compare runs/LUOT_PILOT_AUTO
uv run --extra sparrow main.py bench --split dev --solver sparrow-binary --seed 0 --jobs 8 --compare runs/LUOT_DEV_AUTO
uv run main.py report runs/LUOT_DEV_BINARY -o runs/reports/sparrow-binary-dev.html --compare runs/LUOT_DEV_AUTO --case set_000599 --case set_000224
```

Báo cáo giữa `sparrow-binary` và `sparrow-auto` trên cùng split và timeout có bảng WA tại giây 15, 30, 60 và khi kết thúc. Mốc giữa đọc thời điểm checker chấp nhận nghiệm trong log của lượt chạy đầy đủ. Với log cũ thiếu thời gian BLF, thời điểm chấp nhận đầu tiên trừ tổng thời gian worker trước đó cho một giới hạn trên về thời điểm BLF xong. Chỉ so các ca xác định được số bộ ở cả hai lượt tại mốc đang xét. Điểm cuối dùng CSV do benchmark chấm.

Trên 100 ca dev, seed 0 và 8 jobs, tổng WA đo được như sau (m², thấp hơn là tốt hơn):

| Mốc | Tuần tự | Chặt nhị phân | Thắng / hòa / thua của chặt nhị phân |
|---|---:|---:|---:|
| 15 s | 258,105 | 254,009 | 18 / 76 / 6 |
| 30 s | 232,784 | 231,111 | 11 / 84 / 5 |
| 60 s | 228,831 | 228,434 | 3 / 95 / 2 |
| Kết thúc (giới hạn 120 s) | 222,647 | 222,391 | 7 / 87 / 6 |

Chặt nhị phân xếp được 1.744 bộ, tuần tự đạt 1.743 bộ. Cả hai đều có 100/100 nghiệm hợp lệ. Lượt gọi Sparrow giảm từ 617 xuống 573 và số lần chấm ứng viên giảm từ 296 xuống 204. Thời gian p95 của cả hai đều là 106,16 giây/ca do solver dành ngân sách còn lại để thử thêm bộ. Chênh lệch WA cuối là 0,12% trên lần chạy này. Riêng `set_000599`, chặt nhị phân đạt 15 bộ ở pilot và 14 bộ ở dev với cùng seed. Số phép tìm kiếm trong ngân sách thời gian có thể thay đổi theo tải máy.

## Thêm solver

1. Viết một module trong `nesting/solvers/` theo giao diện của [shelf](nesting/solvers/shelf.py): `solve(instance, *, seed, deadline, angles) -> list[Pose]`. Deadline dùng đồng hồ đơn điệu `time.monotonic()`. Solver ngẫu nhiên dùng seed được truyền vào.
2. Mỗi `Pose(set_id, piece_id, x, y, angle)` là một phép xoay quanh gốc khuôn rồi tịnh tiến (x, y). Với hình tròn, (x, y) là tâm cuối. Hoàn trả các bộ đầy đủ trước deadline. Phần xuất trong [model](nesting/model.py) áp dụng phép biến đổi lên đỉnh gốc.
3. Thêm tên và hàm vào [SOLVERS](nesting/solvers/__init__.py). Chạy test, smoke, rồi dev với `--compare` trỏ tới shelf. Có thể xem các tham số của từng lệnh bằng `--help`.
4. Khai báo các tham số mặc định đang dùng trong `SOLVER_PARAMETERS` để benchmark ghi vào log cùng seed, góc ghi đè và ngân sách thời gian.

[Checker](nesting/checker.py) dùng phép khớp xoay/dời bảo toàn chiều trên tất cả đỉnh theo đúng thứ tự. Nó đo hình sau khớp, dùng STRtree lọc hàng xóm, khoảng cách đa giác bằng Shapely và bán kính thật cho hình tròn. Dung sai theo đề là 10⁻⁶ mm. Trong phép so biên và khe, checker cộng thêm vài đơn vị ở chữ số cuối của số double để xử lý phép trừ sát ngưỡng.

Ngày 10/12/2026 đã đối chiếu worker hình học công khai của demo BTC (`layoutAnalysis.worker-ClhI_8TV.js`) chạy tại máy trên nghiệm rỗng, ví dụ 1 bộ, 2 bộ, ca chồng lấn và hai bố cục 24/25 bộ. Trạng thái, số bộ và WA khớp trong dung sai. Phép đối chiếu dùng vị trí và góc xoay mà worker nhận. Bộ nhập JSON của giao diện demo ở bản đã đọc chỉ thử bốn góc vuông khi suy tư thế từ đỉnh. Đây là giới hạn của đường nhập liệu đó, trong khi đề cho xoay liên tục. [Demo BTC](https://it-hackathon-2026.vercel.app/)

## Roadmap sau baseline

Thử nghiệm `blf` lấy nghiệm `shelf` rồi nhắm thêm một bộ. Nó giữ thứ tự theo chiều cao hộp bao và góc đã cấu hình. Ứng viên lấy từ mép vải và một số điểm trên đường biên, xếp theo y rồi x. Đa giác và hình tròn được kiểm tra trên hình dạng thật. Nếu lượt thử chưa xếp đủ bộ, quá ngân sách hoặc chạm giới hạn ứng viên, solver trả lại nghiệm `shelf`.

```sh
uv run main.py bench --split dev --solver blf --jobs 8 --compare experiments/baselines/shelf/dev
```

| Bước | Thực nghiệm | Điều kiện để đi tiếp |
|---|---|---|
| 1. Đọc ca xếp kém | Lấy 5 input trong `lowest_ratio`, dùng `render` với JSON của chính lượt chạy đó. Ghi loại mảnh, vùng trống và nguyên nhân lặp lại. | Có một giả thuyết quan sát được trên nhiều input. |
| 2. Thứ tự và góc | Lần lượt thay thứ tự cao trước bằng diện tích lớn trước, rồi thử góc căn cạnh dài hoặc hộp bao nhỏ nhất. | So từng thay đổi trên cùng dev, cùng ngân sách. Ghi tổng WA, thắng/hòa/thua, thời gian và số lỗi. |
| 3. Ghép cặp | Thử hai piece4 xoay tương đối 180°, đo khe giữa đường biên thật. Khái quát cách chọn cặp bằng hình học rồi chạy dev. | Xếp thêm bộ ở nhiều input và mọi nghiệm xuất đều qua checker. |
| 4. Tìm bộ n+1 | Từ nghiệm tốt nhất, giải phóng một vùng rồi xếp lại cùng mảnh của bộ mới. Giữ nghiệm hợp lệ dự phòng. | Tổng WA giảm trong 120 giây/test. Chỉ chọn phần cần tăng tốc native sau khi đo. |
| 5. Chốt phiên bản | Chạy toàn bộ 1.000 file train và các ca tổng hợp với cùng giao thức chấm, lưu kết quả và sơ đồ trước/sau cho demo. | Có số liệu tái lập, tách rõ chất lượng và thời gian. Dùng tài liệu [Điều 9–10](sources/the-le.md) khi chuẩn bị mã dự thi. |
