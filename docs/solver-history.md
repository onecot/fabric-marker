# Các thí nghiệm từ BLF đến Hybrid V3

[Trang chính](../README.md) · [V4 và V5](solvers.md) · [Báo cáo các lượt Azure](experiments/README.md)

Đây là các thí nghiệm trước V4. Mỗi bảng ghi điều kiện đo của riêng nó. Cùng tên solver có thể xuất hiện ở nhiều cấu hình worker và seed. Để chạy lại, dùng [môi trường và dữ liệu của dự án](getting-started.md). Thay các đường dẫn `runs/LUOT_*` bằng kết quả thực tế.

## Thử thêm một bộ bằng Sparrow

`--solver sparrow` chạy BLF để lấy mốc `n`, rồi dùng spyrrow 0.10.0 xếp đúng `n+1` bộ trên dải có chiều cao bằng khổ vải. Đa giác được xoay tự do, hoặc cố định góc theo từng ID bằng `--rotate`. Nếu các mảnh vừa vải và checker xác nhận đủ bộ, đúng hình, đúng khe, solver trả bố cục mới. Input có hình tròn, worker lỗi, hết giờ hoặc chưa đạt mục tiêu đều dùng bố cục BLF. [API spyrrow](https://spyrrow.readthedocs.io/en/latest/api.html)

```sh
uv sync --locked --extra sparrow
uv run --locked --extra sparrow python -m unittest discover -s tests -v
uv run --extra sparrow main.py solve dataset/train/set_000599.json --solver sparrow -o runs/example/sparrow.json --solver-log runs/example/sparrow-log.json
uv run main.py bench --split sparrow-pilot --solver blf --jobs 8
uv run --extra sparrow main.py bench --split sparrow-pilot --solver sparrow --jobs 8 --compare runs/LUOT_PILOT_BLF
uv run main.py report runs/LUOT_PILOT_SPARROW -o runs/reports/sparrow-pilot.html --compare runs/LUOT_PILOT_BLF
```

Thay hai đường dẫn `LUOT_PILOT_*` bằng thư mục lệnh bench in ra. [Pilot cố định](../experiments/splits/sparrow-pilot.txt) gồm 5 ca có tỉ lệ `n / cận diện tích` thấp nhất và 5 ca cao nhất trên mốc BLF của dev, sắp theo ID khi bằng nhau. Để đánh giá trên 100 ca, dùng `--split dev` và một lượt BLF cùng split.

Mặc định mỗi lần thử dùng một worker native, seed của CLI và khe 1,1 mm để có dư địa cho sai số tọa độ. Các lượt 3 giây, 12 giây và phần ngân sách còn lại đều bắt đầu lại với cùng mục tiêu. Solver dừng ngay ở nghiệm đầu tiên qua checker. Ngân sách theo thời gian nên số phép tìm kiếm có thể khác khi tải máy thay đổi. Trong thư mục run, `attempts/<ID>.json` ghi số bộ BLF, mục tiêu, chiều dài dải (mm), thời gian và lý do chấp nhận hoặc trả về BLF. Mở chi tiết ca trong HTML để xem log cùng ảnh.

Kết quả đo trên dev (100 ca đa giác, seed 0, 8 jobs, giới hạn 120 giây/ca).

| Solver | Tổng bộ | Tổng WA (m²) | p95 mỗi ca | Qua checker |
|---|---:|---:|---:|---:|
| BLF | 1.447 | 339,294 | 5,22 s | 100/100 |
| BLF + Sparrow, mục tiêu thêm một bộ | 1.547 | 293,018 | 9,54 s | 100/100 |

Pilot thắng 10/10. Trên dev, 97 ca đạt mục tiêu ở lượt 3 giây và 3 ca cần lượt 12 giây. Tổng WA giảm 13,64%. Thời gian mỗi ca trong bảng gồm cả bước chạy BLF.

## Để Sparrow tự tăng số bộ

`sparrow-auto` chạy BLF một lần. Bắt đầu từ số bộ của BLF, solver tăng mục tiêu từng bộ, dựng lại toàn bộ bố cục bằng Sparrow và giữ nghiệm mới mỗi khi checker xác nhận. Từng mục tiêu dùng cùng seed, khe và lịch ngân sách như `sparrow`. Tất cả mục tiêu dùng chung deadline. Khi chạm cận diện tích, hết thời gian hoặc lần thử cuối thất bại, solver xuất bố cục tốt nhất đã giữ. Ca có hình tròn dùng BLF.

```sh
uv run --extra sparrow main.py bench --split sparrow-pilot --solver sparrow-auto --jobs 8 --compare runs/LUOT_PILOT_SPARROW
uv run --extra sparrow main.py bench --split dev --solver sparrow --jobs 8
uv run --extra sparrow main.py bench --split dev --solver sparrow-auto --jobs 8 --compare runs/LUOT_DEV_SPARROW
uv run main.py report runs/LUOT_DEV_AUTO -o runs/reports/sparrow-auto-dev.html --compare runs/LUOT_DEV_SPARROW --case set_000599 --case set_000224
```

Dùng thư mục `sparrow` một bước của đúng split làm mốc. Trong `attempts/<ID>.json`, `best_n` là số bộ được xuất. `best_elapsed_s` là số giây từ lúc vào solver (gồm cả BLF) đến lúc tìm được nghiệm đó. Mỗi lần tăng bộ thành công có `accepted_elapsed_s`. Trường `outcome` mô tả lý do dừng, kể cả khi lần thử mục tiêu cuối hết giờ và bố cục trước đó vẫn hợp lệ.

Để dồn CPU cho **một ca mỗi lần** trên Windows, Linux hoặc macOS, dùng cùng một lệnh.

```sh
uv run --extra sparrow main.py bench --split dev --solver sparrow-auto --jobs 1 --num-workers auto
```

`solve` cũng nhận `--num-workers auto`. Chương trình tính số worker lúc bắt đầu lượt chạy. Với 12 CPU logic khả dụng, `--jobs 1` cấp 12 worker/ca, còn `--jobs 4` cấp 3 worker/ca. Khi chia không hết, số worker mỗi ca làm tròn xuống. Trong chế độ auto, số ca chạy cùng lúc tối đa bằng số CPU khả dụng và số input. `run.json` ghi số jobs, số CPU phát hiện và số worker đã cấp. Các worker của một ca cùng tìm một mục tiêu Sparrow.

Linux dùng số CPU tiến trình được phép chạy và quota cgroup v1/v2 đọc được, gồm cả giới hạn ở nhóm cha. Windows xét affinity mask của tiến trình trong processor group hiện tại. Với hạn mức riêng của hệ thống chấm hoặc máy Windows nhiều processor group, có thể chỉ định số worker bằng số nguyên. Bỏ cờ với Sparrow Auto dùng 1 worker để tái lập các lượt cũ. V4 và V5 mặc định dùng 2 worker.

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

## Kiểm tra chiều dài thực tế của bố cục

Các solver dùng Sparrow native đo `max_x − min_x` trên tất cả đỉnh của các mảnh sau xoay và dịch. Chiều dài dải Sparrow có thể tính cả phần trống ở hai đầu. Bố cục đã nằm trong biên được giữ nguyên. Nếu bố cục lệch ngang nhưng vẫn đủ chỗ, solver dịch tất cả mảnh cùng một khoảng để căn giữa theo trục x. Cả hai biên áp dụng dung sai của checker. Checker vẫn kiểm tra JSON đã xuất, bao gồm cả biên y, khe giữa các mảnh và số bộ.

Trong log từng lần thử, `strip_length_mm` là chiều dài dải Sparrow, `occupied_length_mm` là khoảng từ đỉnh trái nhất đến đỉnh phải nhất, `x_shift_mm` là độ dịch ngang đã áp dụng. Giá trị 0 nghĩa là giữ nguyên vị trí, `null` nghĩa là các mảnh chiếm quá chiều dài vải. Ví dụ trên `set_000166`, dải 6.000,058 mm chứa 29 bộ chỉ chiếm 5.997,855 mm trên trục x và qua checker ngay tại vị trí gốc.

## Dừng sớm trong từng lần thử Sparrow

`sparrow-auto-early-exit` giữ nguyên BLF, thứ tự thử từng bộ, seed và lịch ngân sách của `sparrow-auto`. Mỗi lần thử vẫn xếp lại từ đầu. Worker đọc hàng đợi tiến độ của `spyrrow` mỗi 10 ms. Khi thấy bố cục khả thi đầu tiên có các mảnh chiếm vừa chiều dài vải trong Exploration hoặc Compression, worker xuất bố cục rồi dừng. Nếu Exploration chưa tìm được bố cục vừa vải, Sparrow vẫn chạy Compression. Nếu không bắt được sự kiện phù hợp, worker trả kết quả cuối như Auto.

Tiến trình cha dựng lại JSON và kiểm tra từng ứng viên vừa khổ. Chỉ khi checker xác nhận đủ số bộ và hợp lệ, solver mới tăng mục tiêu. Nếu bị từ chối, solver thử lại cùng mục tiêu khi còn lượt và ngân sách. Nó luôn giữ bố cục tốt nhất trước đó. Benchmark chấm lại file đầu ra độc lập.

```bash
uv run --locked --extra sparrow main.py solve dataset/train/set_000349.json -o runs/example/early.json --solver sparrow-auto-early-exit --num-workers 2 --budget 108 --solver-log runs/example/early-log.json
uv run --locked --extra sparrow main.py bench --split dev --solver sparrow-auto --jobs 4 --num-workers 2 --seed 0 --timeout 120
uv run --locked --extra sparrow main.py bench --split dev --solver sparrow-auto-early-exit --jobs 4 --num-workers 2 --seed 0 --timeout 120 --compare runs/LUOT_DEV_AUTO
uv run --locked main.py report runs/LUOT_DEV_EARLY --compare runs/LUOT_DEV_AUTO -o runs/reports/early-vs-auto.html --case set_000349
```

Thay `runs/LUOT_DEV_AUTO` và `runs/LUOT_DEV_EARLY` bằng thư mục mà từng lệnh `bench` tạo ra. Mục **Thời điểm đạt số bộ cuối cùng** tính từ lúc bắt đầu solver đến lần đầu đạt kết quả cuối của từng ca (`best_elapsed_s`). Solver có thể dành toàn bộ thời gian còn lại để thử thêm bộ. Trong chi tiết ca, `exit_phase` ghi giai đoạn trả về của worker. Thống kê theo giai đoạn chỉ đếm các mục tiêu được checker chấp nhận.

### Kết quả Early Exit trên dev

So với lượt Auto đã lưu trên cùng 100 input, seed 0, 4 jobs × 2 worker, ngân sách solver 108 giây và giới hạn 120 giây/ca. Hai lượt dùng cùng phiên bản Python, Sparrow và checker. Mã theo dõi tiến độ và lưu checkpoint khác nhau giữa hai lượt. Mốc giữa lấy từ log của lượt chạy đủ thời gian.

| Mốc | WA Auto (m²) | WA Early Exit (m²) | Thắng / hòa / thua của Early Exit |
|---|---:|---:|---:|
| 15 giây | 245,500 | 226,630 | 42 / 58 / 0 |
| 30 giây | 220,198 | 212,835 | 25 / 75 / 0 |
| 60 giây | 213,839 | 209,676 | 11 / 89 / 0 |
| Kết thúc | 205,348 | 198,700 | 22 / 77 / 1 |

Early Exit xếp được 1.808 bộ so với 1.787 của Auto, giảm 3,24% tổng WA. Cả 200 bố cục đều hợp lệ theo checker nội bộ. Trong 361 lần tăng số bộ của Early Exit, 293 nghiệm xuất hiện ở Exploration và 68 ở Compression.

Lấy số bộ thấp hơn trong hai kết quả cuối của từng ca làm mục tiêu chung, Early Exit đạt mục tiêu nhanh hơn ở 99/100 ca. Trung vị thời gian đạt mục tiêu giảm từ 24,51 xuống 13,52 giây. Trung vị thời điểm đạt số bộ cuối của mỗi solver giảm từ 24,59 xuống 17,96 giây. Tổng thời gian chạy mỗi ca vẫn khoảng 106 giây vì solver tiếp tục thử thêm bộ. Đây là kết quả của một seed.

## Hybrid kết hợp V2 và Sparrow native

`sparrow-hybrid` dùng hai bước đầu của V2 để lấy cận dưới thay cho BLF. **1A** thử xếp dải theo hàng và cột, gồm các cặp xoay 180°. **1B** dồn các dải và thử lấp hõm để tăng thêm bộ. Với ngân sách 108 giây, mốc dừng của 1A là 1,5 giây và của cả hai bước là 3,5 giây tính từ đầu solver. Đây là các mốc kiểm tra thời gian trong vòng lặp. Solver có thể kết thúc bước sớm hơn.

Sau khi checker xác nhận được `n` bộ, Sparrow native thử xếp lại toàn bộ `n+1` bộ từ đầu với Early Exit. V2 cung cấp số bộ ban đầu và bố cục dự phòng. Vị trí mảnh của V2 không khóa các lần thử tiếp theo. Hybrid bỏ qua Stage 2 của V2. Ca có hình tròn giữ kết quả V2 1A/1B. Khi chạm cận diện tích, solver trả nghiệm ngay.

```bash
uv run --locked --extra sparrow main.py solve dataset/train/set_000349.json --solver sparrow-hybrid --num-workers 2 --budget 108 --solver-log runs/example/hybrid-log.json -o runs/example/hybrid.json
uv run --locked --extra sparrow main.py bench --split dev --solver sparrow-hybrid --jobs 4 --num-workers 2 --seed 0 --timeout 120 --compare runs/LUOT_DEV_EARLY
uv run --locked main.py report runs/LUOT_DEV_HYBRID --compare runs/LUOT_DEV_EARLY -o runs/reports/hybrid-vs-early.html --case set_000349
```

Thay tên thư mục lượt chạy bằng đường dẫn thực tế. Log `initial_steps` lưu kết quả, thời gian, chi phí checker và từng lần tăng số bộ của 1A và 1B. `initial_n` là cận dưới trước khi gọi Sparrow. Các mốc thời gian trong báo cáo tính cả nghiệm được xác nhận giữa chừng trong 1A và 1B.

### Kết quả Hybrid trên dev

So cùng 100 input, seed 0, 4 jobs × 2 worker, giới hạn 120 giây/ca và ngân sách solver 108 giây. Hai lượt mốc dùng log đã lưu. Cả 300 bố cục qua checker nội bộ.

| Solver | Tổng bộ | WA (m²) | Lượt gọi Sparrow | Trung vị đạt số bộ cuối | Trung vị chạy cả ca |
|---|---:|---:|---:|---:|---:|
| Auto | 1.787 | 205,348 | 674 | 24,59 s | 105,98 s |
| Early Exit | 1.808 | 198,700 | 767 | 17,96 s | 105,68 s |
| Hybrid | 1.817 | 195,494 | 398 | 0,25 s | 105,82 s |

Hybrid giảm 1,61% WA so với Early Exit (10 thắng, 89 hòa, 1 thua) và 4,80% so với Auto (30 thắng, 69 hòa, 1 thua). Mốc 0,25 giây phản ánh 52 ca đã đạt số bộ cuối ngay trong 1A. Có 21 ca đạt số bộ cuối sau giây 60. Thời gian p95 để đạt số bộ cuối của Hybrid là 100,83 giây.

1A xếp 1.762 bộ, cao hơn BLF ở 99 ca và hòa 1 ca. 1B thêm 4 bộ trên 4 ca, mất trung vị 3,31 giây/ca. Sparrow native thêm 51 bộ trên 45 ca. Ở `set_000035`, 1B nâng từ 14 lên 15 bộ sau 1,73 giây, vượt kết quả cuối của Early Exit. Ở `set_000166`, Hybrid giữ 28 bộ trong khi Early Exit đạt 29. Thí nghiệm dùng một seed. Muốn đo riêng tác động của 1B lên WA cuối, cần chạy đối chứng chỉ dùng 1A trước Sparrow.

## Py-strip V3 và Hybrid V3 EE

Hai solver từ [nhánh của vngthin, commit f748a36](https://github.com/onecot/irregular-nesting-2d/commit/f748a361255ad020c5c93b8f21c4582345adde31) có tên riêng trong `solve` và `bench`. Lượt Azure chạy cả hai cùng `sparrow-hybrid` để đối chiếu.

| Solver | Khởi tạo với ngân sách 108 giây | Sau khi có bố cục ban đầu |
|---|---|---|
| `sparrow-hybrid` | V2 1A/1B, mốc 3,5 giây | Thử mỗi mục tiêu trong 3 giây, 12 giây rồi dùng thời gian còn lại nếu cần |
| [`py-strip-v3`](../nesting/solvers/sparrow_v3.py) | V3 xét tối đa 6 phương án xếp dải, mốc 26 giây cho 1A/1B | Trả bố cục tốt nhất đã kiểm tra. Chạy bằng Python, NumPy và Shapely |
| [`hybrid-v3-ee`](../nesting/solvers/sparrow_hybrid.py) | V3 tập trung vào 2 phương án đầu, ngân sách 29 giây, mốc 24 giây cho 1A/1B | Gọi Sparrow native một lần cho mỗi mục tiêu `n+1`. Khi checker chấp nhận thì tăng mục tiêu. Nếu thất bại thì giữ bố cục trước đó |

V3 dồn dải nhiều vòng rồi thử lấp hõm theo kích thước và quét lưới. Phần xếp dải của V3 chừa 0,0001 mm mỗi mép, nên có thể bỏ qua mảnh vừa khít biên. V2 vẫn cho phép đặt sát mép. Với ca có hình tròn, `hybrid-v3-ee` dùng cấu hình đầy đủ của `py-strip-v3` và bỏ qua Sparrow native.

Chạy một ca mẫu và kiểm tra JSON bằng các lệnh sau.

```sh
uv run --locked main.py solve experiments/cases/concave.json --solver py-strip-v3 --solver-log runs/example/v3-log.json -o runs/example/v3.json
uv run --locked main.py check experiments/cases/concave.json runs/example/v3.json
uv run --locked --extra sparrow main.py solve experiments/cases/concave.json --solver hybrid-v3-ee --num-workers 2 --solver-log runs/example/hybrid-v3-log.json -o runs/example/hybrid-v3.json
uv run --locked main.py check experiments/cases/concave.json runs/example/hybrid-v3.json
```

Cả hai ghi từng lần tăng số bộ trong 1A và 1B để `report` so sánh theo thời gian. Với `hybrid-v3-ee`, worker xét ứng viên dài tối đa `L + 25 mm`, đo khoảng chiếm chỗ thực trên cả hai trục và dịch đồng loạt nếu cần. Kích thước tấm vải khi chấm vẫn là `L × W`. Cột checker cộng thời gian kiểm tra trong worker và lần xác nhận ở tiến trình cha. Thời gian chạy worker đã bao gồm phần kiểm tra bên trong nó.

## So sánh sparrow-auto và sparrow-v2

`sparrow-v2` là solver Python riêng của nhóm, dùng NumPy và Shapely. Tên v2 dùng cho chiến lược xếp dải và lấp hõm trong repo. `sparrow-auto` gọi Sparrow native qua `spyrrow`. Cả hai dùng cùng định dạng JSON và checker nội bộ.

| Bước | [sparrow-auto](../nesting/solvers/sparrow.py) | [sparrow-v2](../nesting/solvers/sparrow_v2.py) |
|---|---|---|
| Lấy nghiệm đầu | Shelf xếp hộp bao theo hàng. BLF thử thêm một bộ, đặt từng mảnh ở vị trí khả thi thấp nhất rồi trái nhất trong các điểm đã lấy mẫu. | Thử hàng ngang và cột dọc. Với từng loại mảnh, so cách lặp cùng chiều với cách xoay xen kẽ 180°. Ước tính sức chứa và đổi hướng từng loại để tăng số bộ. |
| Thử thêm bộ | Mỗi lần gọi native nhận toàn bộ nhu cầu cho `n+1` bộ. Sparrow khám phá cách xếp và nén chiều dài dải có chiều cao cố định. Nghiệm `n` được giữ riêng để dự phòng. | Đầu tiên dựng lại các dải cho `n+1`, dịch cả dải và chèn phần còn thiếu vào hõm hoặc vùng trống trên lưới. Nếu bước này dừng, sao chép nghiệm tốt nhất và chèn thêm một bộ. |
| Xử lý xung đột | Nghiệm native phải vừa chiều dài vải và qua checker. Tăng tiếp mục tiêu sau mỗi lần thành công. | Cho phép chồng lấn tạm thời. Guided Local Search tăng phạt các cặp còn va chạm, dịch và xoay cả mảnh cũ lẫn mới. Checker chấm hình gốc sau mỗi lượt. Khi kẹt, có thể tháo một cụm để xếp lại hoặc thử từ đầu nếu mục tiêu có tối đa 500 mảnh và còn giờ. |
| Giới hạn | Gọi lại từ đầu giúp đổi toàn bộ bố cục, tốn thời gian khi cần đi qua nhiều mục tiêu. Input có hình tròn dùng BLF. | Hình tròn được xét trực tiếp. Dải lặp tận dụng mảnh giống nhau, nhưng dễ để lại khe khó dùng giữa các loại. Sau hai lượt mở rộng liên tiếp thất bại, v2 giữ nghiệm tốt nhất. |

Trên ca [concave](../experiments/cases/concave.json), mỗi bộ có 2 chữ L và 3 hình vuông. Hai chữ L đầu tiên cùng chiều của BLF chiếm khoảng 1.201 mm ngang. V2 xoay chữ L thứ hai 180°, ghép cặp trong khoảng 761 mm và để lại hõm cho hình vuông. Ở các mục tiêu sau, Sparrow native cũng có thể xoay tự do. Xem [các pha của Sparrow](https://github.com/JeroenGar/sparrow) và [API spyrrow](https://spyrrow.readthedocs.io/en/latest/api.html).

```sh
uv run --locked main.py solve experiments/cases/concave.json --solver sparrow-v2 --seed 0 --budget 20 -o runs/example/v2.json
uv run --locked main.py check experiments/cases/concave.json runs/example/v2.json
uv run --locked main.py bench --solver sparrow-v2 --split smoke --jobs 1 --timeout 20
```

`--rotate ID=GÓC` cố định hướng của loại đa giác tương ứng. Với v2, dùng `--jobs` để chạy nhiều ca song song. `--num-workers` dành cho V4, V5 và các solver gọi Sparrow native. `--solver-log` hỗ trợ các solver này và `py-strip-v3`. Benchmark v2 lưu placement, điểm, thời gian chạy, thời gian checker cuối và cấu hình để dùng với `report`, `--compare` và `--resume`.

### Tạo GIF từ bố cục thực

Cài `ffmpeg` và `rsvg-convert` (librsvg) trong PATH. Trên macOS có thể dùng `brew install ffmpeg librsvg`. Chạy từ thư mục gốc.

```sh
uv run --locked --extra sparrow python -m experiments.animate experiments/cases/concave.json --budget 20 --num-workers 2 --seed 0 -o runs/solver-walkthrough/concave.gif
uv run --locked --extra sparrow python -m experiments.animate dataset/train/set_000877.json --budget 20 --num-workers 2 --seed 0 -o runs/solver-walkthrough/set_000877.gif
```

Hai solver chạy lần lượt với ngân sách riêng. GIF ghép các mốc tính từ lúc từng solver bắt đầu, mỗi mốc giữ khoảng một giây để đọc. Bên trái có mẫu bố cục từ `ProgressQueue` khi Sparrow đang khám phá và nén dải. Bên phải có các lần đổi dải, lấp hõm, chèn bộ và gỡ va chạm. Viền đỏ đánh dấu mảnh sai khe hoặc vượt biên. **Đang giữ** là điểm của nghiệm đã chấp nhận, kể cả khi ảnh đang hiện một lần thử dở dang.

File JSON cùng tên lưu input, seed, ngân sách, số worker Auto và từng khung với thời điểm quan sát, bố cục, số bộ đã giữ và kết quả kiểm tra lại. Ghi hình có chi phí lấy mẫu. Dùng `bench` khi so hiệu năng trên cả split.

## Thử mục tiêu bằng chặt nhị phân

`sparrow-binary` bắt đầu từ nghiệm BLF `L` và cận diện tích `U`. Khi khoảng còn rộng, mục tiêu là điểm giữa làm tròn lên. Mỗi lượt thăm dò cho Sparrow 3 giây, giới hạn tiến trình worker khoảng 6 giây. Nếu checker chấp nhận, solver giữ bố cục mới và nâng `L`. Một lần trượt chỉ hạ giới hạn thăm dò tạm thời. Solver dành tối thiểu 16 giây trong ngân sách còn lại trước khi mở một lượt thăm dò, để có thể quay lại `L+1`. Khi thu hẹp xong hoặc sắp hết giờ, nó thử `L+1` theo lịch của solver tuần tự và bỏ qua lượt 3 giây nếu mục tiêu đó đã trượt ở pha thăm dò. Hình tròn dùng nghiệm BLF.

```sh
uv run --extra sparrow main.py bench --split sparrow-pilot --solver sparrow-binary --seed 0 --jobs 8 --compare runs/LUOT_PILOT_AUTO
uv run --extra sparrow main.py bench --split dev --solver sparrow-binary --seed 0 --jobs 8 --compare runs/LUOT_DEV_AUTO
uv run main.py report runs/LUOT_DEV_BINARY -o runs/reports/sparrow-binary-dev.html --compare runs/LUOT_DEV_AUTO --case set_000599 --case set_000224
```

Báo cáo giữa `sparrow-binary` và `sparrow-auto` trên cùng split và timeout có bảng WA tại giây 15, 30, 60 và khi kết thúc. Mốc giữa đọc thời điểm checker chấp nhận nghiệm trong log của lượt chạy đầy đủ. Với log cũ thiếu thời gian BLF, thời điểm chấp nhận đầu tiên trừ tổng thời gian worker trước đó cho một giới hạn trên về thời điểm BLF xong. Chỉ so các ca xác định được số bộ ở cả hai lượt tại mốc đang xét. Điểm cuối dùng CSV do benchmark chấm.

Trên 100 ca dev, seed 0 và 8 jobs, tổng WA đo được theo m² như sau.

| Mốc | Tuần tự | Chặt nhị phân | Thắng / hòa / thua của chặt nhị phân |
|---|---:|---:|---:|
| 15 s | 258,105 | 254,009 | 18 / 76 / 6 |
| 30 s | 232,784 | 231,111 | 11 / 84 / 5 |
| 60 s | 228,831 | 228,434 | 3 / 95 / 2 |
| Kết thúc (giới hạn 120 s) | 222,647 | 222,391 | 7 / 87 / 6 |

Chặt nhị phân xếp được 1.744 bộ, tuần tự đạt 1.743 bộ. Cả hai đều có 100/100 nghiệm hợp lệ. Lượt gọi Sparrow giảm từ 617 xuống 573 và số lần chấm ứng viên giảm từ 296 xuống 204. Thời gian p95 của cả hai đều là 106,16 giây/ca do solver dành ngân sách còn lại để thử thêm bộ. Chênh lệch WA cuối là 0,12% trên lần chạy này. Riêng `set_000599`, chặt nhị phân đạt 15 bộ ở pilot và 14 bộ ở dev với cùng seed. Số phép tìm kiếm trong ngân sách thời gian có thể thay đổi theo tải máy.
