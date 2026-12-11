# Nghiên cứu 2D nesting cho IT Hackathon 2026

Khung thực nghiệm chạy offline trên Python 3.14. Một solver nhận khuôn rập và trả các phép đặt. Checker đọc lại JSON đã xuất để phát hiện cả lỗi thuật toán lẫn lỗi ghi tọa độ. Bắt đầu bằng một input, sau đó so sánh các chiến lược trên cùng danh sách test. [Đề thi và quy tắc checker](sources/de-thi-va-checker.md)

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

Mỗi input chạy trong tiến trình riêng. `--timeout` mặc định 120 giây tính từ lúc khởi chạy đến khi solver xuất xong. Solver nhận 90% ngân sách để tìm kiếm. Checker chạy sau đó, thời gian chấm tách khỏi thời gian solver. Nghiệm rỗng hợp lệ có thể đạt 0 bộ. Nghiệm sai, solver lỗi hoặc quá giờ đều bị tính 0 bộ và WA bằng toàn tấm. Benchmark ghi nhận từng ca và tiếp tục. Mã thoát 1 nếu có ca lỗi hoặc timeout.

Mỗi thư mục run chứa:

- `run.json` ghi split, danh sách input, solver, tham số, seed, ngân sách giờ chạy, phiên bản dataset, Python, hệ điều hành và dấu vân tay mã nguồn/uv.lock. Git commit có thể là null khi chạy từ checkout chưa có commit.
- `placements/` chứa JSON solver đã xuất. Bố cục bị checker từ chối có thêm báo cáo lỗi cùng tên.
- `results.csv` có một dòng mỗi test với SHA-256 input, trạng thái, số bộ, cận diện tích, tỉ lệ đạt cận, WA, tỉ lệ dùng vải, thời gian solver và lỗi.
- `summary.json` có tổng WA, thời gian, số ca lỗi/timeout, 5 input đạt tỉ lệ thấp nhất và kết quả so sánh khi dùng `--compare`.

Các lượt chạy và báo cáo HTML nằm trong `runs/` trên máy tạo thí nghiệm. Để tạo lại báo cáo trên checkout mới, chạy benchmark cho cả solver mốc và solver cần so trên cùng split, rồi dùng đường dẫn `Run:` của hai lượt khi gọi `report`.

### Xem báo cáo HTML

```sh
uv run main.py report runs/LUOT_DEV -o runs/reports/dev.html --compare experiments/baselines/shelf/dev
```

Mở file HTML trong trình duyệt để xem kết quả, ảnh của các ca đại diện và các nhóm theo % WA, số mảnh mỗi bộ hoặc số đỉnh. Biểu đồ % WA chọn tối đa sáu khoảng quanh 80% ca ở giữa phân bố của lượt hiện tại. Hai nhóm ngoài cùng chứa các ca ở hai đầu. Khi so giữa các báo cáo, đọc ngưỡng ghi trên cột vì mỗi lượt có thể dùng khoảng khác nhau. Mục **Cấu hình & tái lập** lấy dữ liệu từ log của từng lượt. Thêm `--case set_000855` để đưa SVG của một ca cụ thể vào báo cáo khi lượt đó có placement. Lệnh đọc kết quả đã lưu và nhúng SVG sau khi kiểm tra lại số bộ và WA.

Thẻ **Tổng WA** hiển thị diện tích vải thừa theo m² và tỷ lệ trong ngoặc: `100 × tổng WA / tổng diện tích vải`. Ví dụ trên dev, `sparrow-auto` thừa 222,65 m² trên 900 m² (24,74%). Trong chi tiết ca, cận số bộ là `floor(L × W / diện tích một bộ)`, với diện tích một bộ bằng tổng diện tích mảnh nhân số lượng của từng loại. Khe 1 mm và hình dạng mảnh có thể làm số bộ xếp được thấp hơn cận.

Với baseline chỉ còn CSV, có thể cung cấp thư mục chứa các placement dựng lại qua `--recreated-placements DIR` hoặc `--recreated-reference-placements DIR` tương ứng. Các ảnh này có nhãn **Dựng lại**. Để lưu ghi chú, đặt file `notes.json` trong thư mục lượt chạy với các trường chuỗi tùy chọn `hypothesis`, `conclusion`, `next_step` và object `cases` ánh xạ ID ca sang ghi chú.

### Thử thêm một bộ bằng Sparrow

`--solver sparrow` chạy BLF để lấy mốc `n`, rồi dùng spyrrow 0.10.0 xếp đúng `n+1` bộ trên dải có chiều cao bằng khổ vải. Đa giác được xoay tự do, hoặc cố định góc theo từng ID bằng `--rotate`. Nếu dải đủ ngắn và checker xác nhận đủ bộ, đúng hình, đúng khe, solver trả bố cục mới. Input có hình tròn, worker lỗi, hết giờ hoặc chưa đạt mục tiêu đều dùng bố cục BLF. [API spyrrow](https://spyrrow.readthedocs.io/en/latest/api.html)

```sh
uv sync --locked --extra sparrow
uv run --locked --extra sparrow python -m unittest discover -s tests -v
uv run --extra sparrow main.py solve dataset/train/set_000599.json --solver sparrow -o runs/example/sparrow.json --solver-log runs/example/sparrow-log.json
uv run main.py bench --split sparrow-pilot --solver blf --jobs 8
uv run --extra sparrow main.py bench --split sparrow-pilot --solver sparrow --jobs 8 --compare runs/LUOT_PILOT_BLF
uv run main.py report runs/LUOT_PILOT_SPARROW -o runs/reports/sparrow-pilot.html --compare runs/LUOT_PILOT_BLF
```

Thay hai đường dẫn `LUOT_PILOT_*` bằng thư mục lệnh bench in ra. [Pilot cố định](experiments/splits/sparrow-pilot.txt) gồm 5 ca có tỉ lệ `n / cận diện tích` thấp nhất và 5 ca cao nhất trên mốc BLF của dev, sắp theo ID khi bằng nhau. Để đánh giá trên 100 ca, dùng `--split dev` và một lượt BLF cùng split.

Mỗi lần thử dùng một worker native, seed của CLI và khe 1,1 mm để có dư địa cho sai số tọa độ. Các lượt 3 giây, 12 giây và phần ngân sách còn lại đều bắt đầu lại với cùng mục tiêu. Solver dừng ngay ở nghiệm đầu tiên qua checker. Ngân sách theo thời gian nên số phép tìm kiếm có thể khác khi tải máy thay đổi. Trong thư mục run, `attempts/<ID>.json` ghi số bộ BLF, mục tiêu, chiều dài dải (mm), thời gian và lý do chấp nhận hoặc trả về BLF. Mở chi tiết ca trong HTML để xem log cùng ảnh.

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

Mục **Thời gian theo bước** tổng hợp số ca đã thử, số ca đạt và trung vị thời gian cho BLF, Sparrow `n+1`, `n+2`… Bấm ID ca để xem số lần thử, tổng thời gian worker và mốc có bố cục cho từng mục tiêu. Lượt mới ghi `blf_seconds` ngay khi BLF trả về. Với log cũ thiếu số đo, bảng hiện **Chưa ghi**.

Trong **Thời gian theo bước**, mục **Checker cuối** hiển thị số ca có số đo, trung vị, p95 và tổng thời gian của hàm `validate` trên JSON đầu ra đã đọc. Benchmark lưu thời gian này vào cột `checker_seconds` của `results.csv` sau khi solver kết thúc. Để đo lại lượt cũ từ placement đã lưu, thêm `--remeasure-checker` vào lệnh `report`. Báo cáo ghi rõ nguồn của số đo. Cột **Thời gian checker** ngay cạnh **Thời gian chạy** trong chi tiết ca cộng thời gian gọi cùng hàm khi Sparrow xét từng mục tiêu, thuộc ngân sách của solver. Lượt cũ thiếu số đo hiện **Chưa ghi**.

Trên 100 ca dev (seed 0, 8 jobs), `sparrow-auto` đạt 1.743 bộ so với 1.547 của `sparrow`. Tổng WA giảm từ 293,018 xuống 222,647 m², với 87 ca thắng, 13 hòa và 100 bố cục hợp lệ. Thời gian p95 tăng từ 9,54 lên 106,16 giây/ca. Trung vị thời điểm đạt nghiệm tốt nhất là 21,74 giây. Có 18 ca vẫn cải thiện sau giây 60. Ở 51 ca, tiến trình native của lần thử cuối bị ngắt theo deadline và solver xuất nghiệm đã giữ.

## Thêm solver

1. Viết một module trong `nesting/solvers/` theo giao diện của [shelf](nesting/solvers/shelf.py): `solve(instance, *, seed, deadline, angles) -> list[Pose]`. Deadline dùng đồng hồ đơn điệu `time.monotonic()`. Solver ngẫu nhiên dùng seed được truyền vào.
2. Mỗi `Pose(set_id, piece_id, x, y, angle)` là một phép xoay quanh gốc khuôn rồi tịnh tiến (x, y). Với hình tròn, (x, y) là tâm cuối. Hoàn trả các bộ đầy đủ trước deadline. Phần xuất trong [model](nesting/model.py) áp dụng phép biến đổi lên đỉnh gốc.
3. Thêm tên và hàm vào [SOLVERS](nesting/solvers/__init__.py). Chạy test, smoke, rồi dev với `--compare` trỏ tới shelf. Có thể xem các tham số của từng lệnh bằng `--help`.
4. Khai báo các tham số mặc định đang dùng trong `SOLVER_PARAMETERS` để benchmark ghi vào log cùng seed, góc ghi đè và ngân sách thời gian.

[Checker](nesting/checker.py) dùng phép khớp xoay/dời bảo toàn chiều trên tất cả đỉnh theo đúng thứ tự. Nó đo hình sau khớp, dùng STRtree lọc hàng xóm, khoảng cách đa giác bằng Shapely và bán kính thật cho hình tròn. Dung sai theo đề là 10⁻⁶ mm. Trong phép so biên và khe, checker cộng thêm vài đơn vị ở chữ số cuối của số double để xử lý phép trừ sát ngưỡng.

Ngày 10/12/2026 đã đối chiếu worker hình học công khai của demo BTC (`layoutAnalysis.worker-ClhI_8TV.js`) chạy tại máy trên nghiệm rỗng, ví dụ 1 bộ, 2 bộ, ca chồng lấn và hai bố cục 24/25 bộ. Trạng thái, số bộ và WA khớp trong dung sai. Phép đối chiếu dùng vị trí và góc xoay mà worker nhận. Bộ nhập JSON của giao diện demo ở bản đã đọc chỉ thử bốn góc vuông khi suy tư thế từ đỉnh. Đây là giới hạn của đường nhập liệu đó, trong khi đề cho xoay liên tục. [Demo BTC](https://it-hackathon-2026.vercel.app/)

## Roadmap sau baseline

**Thí nghiệm đề xuất sau mốc `sparrow-auto`.** Giữ số bộ của bố cục BLF làm cận dưới và thử mục tiêu ở giữa khoảng tới cận diện tích. Một bố cục qua checker cho phép nâng cận dưới. Nếu Sparrow hết giờ, mục tiêu đó vẫn có thể khả thi. Đối chiếu biến thể này với cách tăng từng bộ bằng tổng WA ở giây 15, 30, 60 và 120 trên cùng split. Phiên bản mô tả phía trên dùng cách tăng từng bộ.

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
