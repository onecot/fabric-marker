# So sánh ba solver trên 8 VM Azure

[Trang chính](../README.md) · [Benchmark tại máy](benchmark.md) · [Bảng điểm V5](experiments/v5/README.md)

Dùng `--suite` cho `plan`, `check` và `start`. Sau khi khởi chạy, các lệnh tự đọc danh sách solver và tập input từ `batch.json`.

| Bộ solver | Thứ tự trên phần 1 | Số lượt giải |
|---|---|---:|
| `--suite v5` | `v5.1` → `v5.2` → `v5.3` | 179 × 3 = 537 |
| `--suite pilot` | `v4.3` → `v4.4` → `v5.0` | 179 × 3 = 537 |
| `--suite v4` | `v4.1` → `v4.2` → `v4.3` | 1.000 × 3 = 3.000 |
| `--suite classic` (mặc định) | `sparrow-hybrid` → `py-strip-v3` → `hybrid-v3-ee` | 1.000 × 3 = 3.000 |

Hai lệnh sau chỉ xem cách chia việc và mô phỏng tiến độ offline.

```sh
uv run --locked --extra sparrow python -m experiments.azure plan --suite v5
uv run --locked --extra sparrow main.py monitor demo --suite v5
```

## Pilot trên dev và ca khó

[dev-hard](../experiments/splits/dev-hard.txt) giữ thứ tự của 100 ca [dev](../experiments/splits/dev.txt) rồi thêm 79 ca chưa có trong dev. Ba ca `set_000475`, `set_000599`, `set_000822` thuộc cả hai nhóm và chỉ chạy một lần cho mỗi solver. Báo cáo tách điểm dev và 82 ca [hard](../experiments/splits/hard.txt). Dùng dev để so kết quả chung. Nhóm hard giúp tìm ca bị mất bộ khi đổi solver. Do cách chọn có chủ đích và ba ca trùng, tránh cộng hai bảng hoặc ngoại suy tỷ lệ thắng của hard ra train.

Danh sách hard cố định từ lần đối chiếu `nest-861eb3f19093`. Lấy hợp của 29 ca V4.1–4.3 lệch điểm, 53 ca V4.3 thua ít nhất một trong sáu solver đã chạy, ba ca tìm thêm bộ cục bộ (`749`, `802`, `893`) và ca `255` nhạy với thứ tự xếp. Chỉ danh sách input được dùng khi chạy. Mỗi solver tự tìm nghiệm từ đầu.

- **V4.3** làm mốc, chạy lại trên cùng máy với hai bản mới.
- **V4.4** dùng [hai worker chia thứ tự chẵn và lẻ](../nesting/solvers/ordered.py) cho từng mục tiêu ở 1B. Hai phương án từng xáo trộn thứ tự nay xen kẽ các bản sao theo diện tích và số thứ tự. Nếu cùng thành công, ưu tiên thứ hạng nhỏ hơn. Sau tối đa 26 giây cho 1AB, Sparrow thử thêm từng bộ theo cách của V4.2, bỏ phần thời gian dành riêng cho sửa cục bộ của V4.3.
- **V5.0** thêm [quét khe](../nesting/solvers/scanline.py) khi cách xếp thường kẹt sau 60% danh sách cần lấp hoặc còn tối đa 12 mảnh. Bước quét dùng bao lồi để ước tính vùng cấm, có thể bỏ sót khe lõm. Vị trí đề xuất vẫn qua kiểm tra va chạm và nghiệm đủ bộ phải qua checker trên hình gốc. Trong `initial_steps` của 1B, `trials` ghi cả số lần quét và số vị trí tìm thấy. Một vị trí tìm thấy chưa chắc giúp tăng số bộ.

Thứ tự 1B được cố định. Ngân sách theo đồng hồ và quá trình tìm kiếm của Sparrow vẫn có thể khiến hai lần chạy khác điểm. Với hình tròn, hai bản mới chỉ dùng 1AB và tắt bước quét bổ sung. Có thể chạy thử một ca tại máy bằng lệnh sau.

```sh
uv run --locked --extra sparrow main.py solve dataset/train/set_000255.json --solver v5.0 --num-workers 2 --solver-log runs/example/v50-log.json -o runs/example/v50.json
uv run --locked --extra sparrow main.py check dataset/train/set_000255.json runs/example/v50.json
```

Trên Azure, `pilot` và `v5` đều chia 12 phần, mỗi phần 14–15 input. Phần dài nhất có 45 lượt, ước tính 79 phút 30 giây ở mức 106 giây/lượt, tối đa 90 phút nếu mỗi lượt dùng đủ 120 giây. Cộng thêm thời gian cấp máy, cài đặt, chấm lại và truyền dữ liệu. Các lệnh `check` và `start` bên dưới minh họa cho pilot. Chỉ gọi `start` một lần cho một lượt.

## Thử nghiệm V5.1, V5.2, V5.3

Ba bản chạy độc lập trên cùng danh sách dev-hard. Mỗi bản bổ sung một thay đổi vào bản liền trước. Giới hạn 1A và 1B cộng lại vẫn là 26 giây. Mọi bố cục mới phải đạt đủ số bộ và qua checker trước khi thay thế kết quả cũ.

- **V5.1** điều chỉnh [thời gian mỗi phương án](../nesting/solvers/ordered.py) theo số mảnh, số đỉnh và thứ tự ưu tiên. Hai phương án đầu có tối đa 13 giây trước gia hạn. Khi còn dưới 0,5 giây, nếu đã xét ít nhất 30% của danh sách từ 40 mảnh trở lên, solver dùng tốc độ đã đo để ước tính khả năng hoàn tất trong tối đa 4 giây bổ sung. Trần chung 26 giây vẫn áp dụng.
- **V5.2** [chia đa giác lõm thành các phần lồi](../nesting/solvers/decomposed.py) và lưu vùng cấm theo loại mảnh, góc và hướng quét. Hợp các khoảng cấm trên từng đường quét giữ lại các hõm mà bao lồi có thể che. Nếu một cặp tạo hơn 128 tổ hợp phần lồi, solver quay về bao lồi cho cặp đó. Một lần quét dừng khi vượt 600.000 khoảng. Hai hình tròn dùng công thức trực tiếp. Cặp tròn và đa giác dùng đường đệm xấp xỉ, sau đó kiểm tra khoảng cách thật. Bước quét hữu hạn có thể bỏ sót khe.
- **V5.3** dành tối đa 4 giây trong ngân sách solver cho [xếp lại cục bộ](../nesting/solvers/local_insert.py) sau 1B. Thử thêm bộ mới trên bố cục hiện tại, tìm vùng ít bị che, lấy ra tối đa 8 mảnh cản đường trong mỗi lượt rồi xếp lại. Thử tối đa 6 lượt. Trong log, `initial_n` là số bộ sau 1B và `initial_steps` có thêm bước `local` nếu đã thử. Sparrow vẫn xếp lại từ đầu ở mục tiêu tiếp theo. Khi có hình tròn, cả ba bản bỏ qua Sparrow.

### Dùng lại máy và đối chiếu một lần chạy trước

Thay `OLD` bằng mã lượt pilot đã thu đủ và `NEW` bằng mã lượt mới. Lệnh `check` kiểm tra 8 máy đúng loại, đúng vùng, đã giải phóng và có cùng cách chia việc. Lệnh `start` **bật máy và tiêu credit**. Với máy cấp mới, bỏ `--reuse OLD` và kiểm tra quota như bình thường.

```sh
uv run --locked --extra sparrow python -m experiments.azure check --suite v5 --reuse OLD
uv run --locked --extra sparrow python -m experiments.azure start --suite v5 --reuse OLD --execute
uv run --locked --extra sparrow main.py monitor azure NEW
uv run --locked --extra sparrow python -m experiments.azure collect NEW --wait
uv run --locked --extra sparrow python -m experiments.comparison runs/azure/NEW/merged --reference runs/azure/OLD/merged/v5.0 -o runs/azure/NEW/vs-v5.0.html
uv run --locked --extra sparrow python -m experiments.failures runs/azure/NEW --reference runs/azure/OLD/merged/v5.0
```

Khi dùng lại máy, mỗi container Blob có thư mục `NEW/` và thư mục làm việc trên VM là `/home/nestbench/NEW`. Lệnh `cleanup` dùng mã nhóm sở hữu máy, sau khi đã thu đủ mọi lượt dùng chung. Xóa nhóm đó cũng xóa bản sao trên Azure của các lượt sau. Máy tự yêu cầu giải phóng khi dịch vụ kết thúc hoặc thất bại. Dịch vụ dev-hard giới hạn 2 giờ, hẹn giờ dự phòng trên máy vẫn là 10 giờ.

Báo cáo `vs-v5.0.html` và `vs-v5.0.json` giữ riêng khỏi báo cáo 3 bản. Khi so với mốc, công cụ kiểm tra input, hash, thời gian, seed và cách phân máy. Thay đổi thời điểm chạy và thứ tự chạy trên từng phần có thể ảnh hưởng kết quả. Đọc riêng điểm dev và hard, số bộ tăng tại 1B, xếp lại cục bộ và Sparrow.

`--reference` nhận thư mục kết quả ghép của một solver khác từ Azure, có `shard_runs` trong `run.json`. Dùng tên tệp riêng khi xuất báo cáo. `experiments.failures` cần placement và log của cả bốn solver để vẽ `reference-failures.html` và ghi `reference-train.csv`, `reference-losses.csv`. Tên `train.csv` được giữ cả khi chạy dev-hard. Công cụ `experiments.failures` yêu cầu toàn bộ kết quả hợp lệ, các ca lệch điểm chỉ gồm đa giác và có ít nhất một ca lệch điểm. Mốc rút gọn trong Git dùng cho `main.py report --compare`, không đủ để dựng bộ ảnh này.

## Ba thử nghiệm V4

[Ba solver](../nesting/solvers/v4.py) chạy độc lập. Mỗi solver tự tính lại 1A và cả hai nhánh 1B. Mỗi bước chỉ tăng số bộ khi checker chấp nhận tọa độ xuất ra.

| Solver | Cách tìm nghiệm | Khi dừng |
|---|---|---|
| `v4.1` | Chạy 1A một lần, tối đa 2 giây. Chia cùng danh sách phương án cho nhánh đầy đủ (tối đa 6 phương án, mốc 26 giây từ đầu solver) và nhánh tập trung (2 phương án, mốc 24 giây). Mỗi nhánh dùng một CPU. | Chọn nhánh có nhiều bộ hơn. Nếu hòa, chọn nhánh đầy đủ. |
| `v4.2` | Sau V4.1, dùng hai worker Sparrow cho cùng mục tiêu `n+1`. Sparrow xếp lại toàn bộ, giữ cả khám phá và nén. Đo khoảng chiếm chỗ thực trên hai trục và dịch đồng loạt nếu cần, kể cả khi dải danh nghĩa vượt khổ hơn 25 mm. | Khi đạt mục tiêu qua checker, tăng tiếp một bộ. Dừng ở cận diện tích, khi thử thất bại hoặc hết giờ. |
| `v4.3` | Sau hai nhánh V3, chạy Sparrow như V4.2 nhưng chừa 10% thời gian còn lại, tối đa 6 giây mỗi mục tiêu. Nếu bố cục cuối nhô ngang tối đa 50 mm, [bước sửa](../nesting/solvers/v4_repair.py) thử đẩy từ hai mép, xoay mảnh được phép và mở rộng cụm xung đột qua các mức 4, 12, 32, 64 mảnh. | Tăng mục tiêu khi nghiệm đã sửa qua checker. Nếu sửa thất bại, trả về số bộ tốt nhất đã chấm. |

- V4.2 và V4.3 đặt trần thử nghiệm 150 triệu lượt đánh giá mỗi mục tiêu, cùng giới hạn đồng hồ. Tổng ngân sách solver vẫn là 108 giây. Cùng seed vẫn có thể cho kết quả khác khi tốc độ máy làm thay đổi thời điểm dừng. V4.3 dành thời gian cho bước sửa nên có thể thua V4.2 khi cần nén lâu.
- Khi có hình tròn, cả ba dừng sau hai nhánh V3. Trên máy cục bộ, `--num-workers 1` chạy lần lượt hai nhánh. Từ 2 worker, hai nhánh có thể chạy đồng thời. Sparrow chỉ bắt đầu khi cả hai nhánh đã dừng.
- Trong `merged/<solver>/attempts/<ID>.json`, xem `branches[].trials` để biết thứ tự, hướng, góc, mảnh bị kẹt, thời gian và kết quả từng lần thử. `initial_steps` gộp các lần tăng số bộ theo mốc xác nhận đầu tiên. `attempts` ghi từng mục tiêu Sparrow, khoảng chiếm chỗ đo được và `repair` nếu có. Thời gian 1B tính theo đồng hồ, thời gian checker cộng cả hai nhánh.
- Báo cáo tách số bộ tăng từ Sparrow và số bộ tăng nhờ sửa, cùng số ca từng nhánh thắng và lỗi nội bộ. Nếu cả ba có đủ nghiệm hợp lệ, chạy thêm `uv run --locked --extra sparrow python -m experiments.failures runs/azure/BATCH` để xem các ca thua. Đối chiếu với bộ cũ bằng `main.py report` trên hai thư mục solver cùng input.

## Phân công 24 vCPU

Bảng sau áp dụng cho `v4` và `classic`. [Danh sách train](../experiments/splits/train.txt) được chia cách đều thành 12 phần. Phần 1 nhận các dòng 1, 13, 25… Bốn phần đầu có 84 input, tám phần còn lại có 83. Mỗi vùng nhận 250 input, tương ứng 750 lượt giải. Hai bộ pilot và v5 giữ cùng cấu hình máy và đổi số input theo danh sách dev-hard.

| VM | Vùng | Loại máy | vCPU | Phần | Input | Lượt giải |
|---|---|---|---:|---|---:|---:|
| 1 | indiasouthcentral | `Standard_D4as_v4` | 4 | 1, 5 | 167 | 501 |
| 2 | indonesiacentral | `Standard_D4as_v4` | 4 | 2, 6 | 167 | 501 |
| 3 | malaysiawest | `Standard_D4s_v4` | 4 | 3, 7 | 167 | 501 |
| 4 | japaneast | `Standard_D4as_v4` | 4 | 4, 8 | 167 | 501 |
| 5 | indiasouthcentral | `Standard_E2as_v4` | 2 | 9 | 83 | 249 |
| 6 | indonesiacentral | `Standard_D2s_v4` | 2 | 10 | 83 | 249 |
| 7 | malaysiawest | `Standard_D2ds_v4` | 2 | 11 | 83 | 249 |
| 8 | japaneast | `Standard_D2s_v4` | 2 | 12 | 83 | 249 |

- [Runner](../experiments/azure_runner.py) dùng `taskset` trên Ubuntu 24.04 x64 để gán một cặp vCPU riêng cho mỗi phần. Máy 4 vCPU chạy hai phần song song, máy 2 vCPU chạy một phần. Mỗi phần dùng `--jobs 1`. Tổng tối đa 12 ca đang giải.
- Mỗi phần lần lượt chạy hết các input của mình với từng solver. Phần 1 dùng thứ tự trong bảng trên. Phần 2 bắt đầu bằng solver thứ hai, phần 3 bằng solver thứ ba rồi lặp lại. Mỗi solver bắt đầu trước ở 4 phần. Theo [kế hoạch](../experiments/azure_plan.py), cùng input luôn nằm trên cùng VM và cặp vCPU cho cả ba solver. CPU và tải thực tế có thể khác giữa các máy.
- Seed 0, góc tự do, giới hạn tiến trình 120 giây/ca, ngân sách solver 108 giây. Checker cuối chạy riêng. Các solver V4, V5 và hai Hybrid cũ đều dùng `--num-workers 2`. Trong bộ classic, `py-strip-v3` dùng cùng cặp vCPU, không gọi Sparrow và giữ giới hạn 26 giây cho giai đoạn 1AB.
- ETA ban đầu dùng giả định 26, 106 và 106 giây/ca cho V4, 106, 26 và 106 giây/ca cho classic. Phần dài nhất mất khoảng **5 giờ 33 phút** theo giả định này. Nếu cả ba đều dùng hết 120 giây, riêng thời gian giải của 84 × 3 lượt là **8 giờ 24 phút**. Cần cộng thêm cấp máy, cài đặt, checker cuối, truyền và ghép dữ liệu.

## Trước khi cấp máy

Máy điều phối cần `uv`, Python 3.14, `ssh-keygen`, [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) và [dataset đúng phiên bản](getting-started.md#cài-đặt-và-dữ-liệu). Dùng tài khoản người dùng có quyền tạo tài nguyên và gán vai trò trên gói Azure for Students. Đăng nhập và chọn đúng gói trước khi kiểm tra.

```sh
az login
az account set --subscription "Azure for Students"
uv run --locked --extra sparrow python -m experiments.azure check --suite pilot
```

`check` chỉ đọc. Lệnh kiểm tra đủ 1.000 input khớp Shelf, tài khoản, provider, hỗ trợ mạng, storage, Run Command, loại VM, quota tổng, quota dòng máy và image Ubuntu x64 ở từng vùng. Mỗi vùng cần 6 vCPU còn trống và 2 IP công khai Standard. Khi Azure chưa trả dữ liệu IP, lệnh in cảnh báo và chưa thể xác nhận đủ IP. Lỗi làm lệnh trả mã 2. Provider còn thiếu sẽ được liệt kê và chỉ được đăng ký khi khởi chạy thật. Kiểm tra thêm chính sách vùng, số dư và hạn credit. [Đủ quota vẫn có thể gặp tình trạng hết máy](https://learn.microsoft.com/azure/virtual-machines/quotas).

## Chỉ khởi chạy khi đã quyết định sử dụng credit

**Lệnh sau tạo tài nguyên có tính phí và bắt đầu benchmark.** Mỗi lần gọi tạo một lượt độc lập. Nếu bị ngắt khi gửi dữ liệu, dùng `retry-upload`. Với VM đã cấp, xem mục `resume` bên dưới.

```sh
uv run --locked --extra sparrow python -m experiments.azure start --suite pilot --execute
```

1. Chương trình đăng ký các provider còn thiếu cho Compute, Network và Storage, kiểm tra điều kiện, rồi in mã lượt dạng `nest-012345abcdef`. Giữ thư mục `runs/azure/<mã-lượt>/` trên máy điều phối.
2. Một resource group mới chứa storage account, 8 container Blob riêng và các VM cùng tài nguyên mạng, đĩa. Gói nguồn lấy trực tiếp từ thư mục làm việc, gồm mã Python của dự án, cấu hình, lockfile, manifest và đúng 179 input cho pilot và v5 hoặc 1.000 input cho v4 và classic. Kiểm tra cả file Python chưa commit trước khi chạy. Không gửi thư mục Git, môi trường ảo, cache hay kết quả cũ. Bản lưu `source.tgz` và `batch.json` giúp truy lại mã thực tế.
3. Máy điều phối dùng đăng nhập Azure CLI. VM dùng managed identity với quyền dữ liệu trên container của chính nó và [quyền bật/tắt riêng VM đó](https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/compute#desktop-virtualization-power-on-off-contributor). Mỗi VM có IP công khai để tải phụ thuộc, không mở SSH từ Internet. Script khởi động qua [Azure Run Command](https://learn.microsoft.com/azure/virtual-machines/linux/run-command). Không cần đưa token GitHub hoặc mật khẩu vào script.
4. Khi cấp máy, [cloud-init](https://learn.microsoft.com/en-us/azure/virtual-machines/custom-data) cài [bộ hẹn giờ riêng trên từng VM](../experiments/azure_guard.sh). Trước khi chạy bất kỳ phần nào, máy điều phối kiểm tra đủ 8 bộ hẹn giờ, service và quyền đọc VM của chính managed identity qua Azure Resource Manager. Nếu cấp máy hoặc kiểm tra bước này thất bại, chương trình yêu cầu deallocate các máy đã tạo. Kiểm tra lại trạng thái trên portal.
5. Sau khi cả 8 máy sẵn sàng, mỗi máy chạy [worker](../experiments/azure_worker.sh) bằng systemd, cài uv và Python 3.14.6, đồng bộ bằng `uv sync --locked --extra sparrow` rồi chạy các phần được giao. Giữ nguyên dữ liệu, cấu hình, script và mã nguồn giữa lượt. Nếu riêng bước khởi chạy worker lỗi, máy điều phối yêu cầu deallocate VM tương ứng. Có thể ngắt laptop sau dòng `All workers launched`. Kiểm tra monitor để biết worker đã cài xong môi trường chưa.

### Khi bị ngắt lúc tải gói nguồn lên Blob

`retry-upload` chỉ áp dụng khi cấp nhóm tài nguyên mới. Lượt dùng lại máy qua `--reuse` có thư mục Blob riêng, lệnh này sẽ từ chối.

Quyền ghi Blob [có thể mất tới 10 phút để có hiệu lực](https://learn.microsoft.com/en-us/azure/storage/blobs/assign-azure-role-data-access). Runner tự thử lại khi tạo container hoặc gửi gói nguồn gặp lỗi quyền. Giữ nguyên thư mục `runs/azure/BATCH` và thay `BATCH` bằng mã lượt đã in. Lệnh sau chỉ kiểm tra.

```sh
uv run --locked --extra sparrow python -m experiments.azure retry-upload BATCH
```

Nếu resource group chỉ có storage account của lượt và các gói đã gửi đều khớp SHA-256, dùng lệnh sau để **gửi phần còn thiếu, cấp VM và chạy benchmark có tính phí**. Lệnh dùng lại `source.tgz`, cấu hình và mã lượt cũ. Nó từ chối ghi đè các gói khác nội dung hoặc tiếp tục khi đã bắt đầu cấp VM.

```sh
uv run --locked --extra sparrow python -m experiments.azure retry-upload BATCH --execute
```

## Cơ chế giải phóng máy

- Khi worker **hoàn tất**, VM gửi kết quả nén, SHA-256 và log. Khi worker thoát thành công hoặc lỗi, systemd gọi `nest-deallocate.service` để yêu cầu Azure giải phóng VM qua API [deallocate](https://learn.microsoft.com/en-us/rest/api/compute/virtual-machines/deallocate). Service dùng Python hệ thống và managed identity giới hạn trên chính VM đó. Không cần venv của solver hay máy điều phối.
- Dịch vụ `nesting.service` có giới hạn **2 giờ cho dev-hard** và **9 giờ 30 phút cho train** tính từ lúc khởi chạy, gồm cả cài đặt và tải lên. Nếu quá hạn, systemd dừng dịch vụ, cho tối đa 90 giây để thoát và kích hoạt giải phóng.
- Bộ hẹn giờ **dự phòng** `nest-deallocate.timer` chạy độc lập từ khi cloud-init bật timer. Sau **10 giờ**, timer gọi cùng service kể cả khi worker bị treo. Nếu API báo lỗi, service thử lại sau 60 giây. Timer gọi lại sau mỗi 2 phút nếu máy vẫn chạy. Ca đang dở có thể phải làm lại khi resume.
- **Bộ hẹn giờ chạy bên trong VM.** Máy có thể tiếp tục tính phí nếu hệ điều hành treo, mạng gián đoạn kéo dài, managed identity mất quyền hoặc máy điều phối ngắt kết nối trước khi gán quyền. Khi hệ điều hành khởi động lại, hạn 10 giờ bắt đầu lại. Hãy kiểm tra `power=deallocated` sau lượt chạy. Nếu cần xử lý thủ công, chọn đúng resource group của lượt trên Azure Portal và dừng VM đến khi thấy `Stopped (deallocated)`.
- **Khi có lỗi**, dùng Run Command trên VM với `systemctl list-timers nest-deallocate.timer` và `journalctl -u nest-deallocate.service --no-pager -n 50`. Lệnh `/usr/local/sbin/nest-deallocate --check` chỉ đọc để kiểm tra danh tính. Chạy `status` bên dưới từ máy điều phối để xem riêng trạng thái upload và nguồn điện.

## Theo dõi và thu kết quả

Sau khi kiểm tra điều kiện, `start` in mã lượt ngay khi bắt đầu đóng gói. Tại máy điều phối, mở terminal khác ở cùng repo và thay `BATCH` bằng mã đó.

```sh
uv run --locked --extra sparrow main.py monitor azure BATCH
```

- Khi cấp máy và thu kết quả, monitor đọc `runs/azure/BATCH/steps.jsonl` trên máy điều phối. Khi VM chạy, mỗi máy gửi `live.json` vào container riêng khoảng 30 giây/lần. Monitor dùng Azure CLI đã đăng nhập để đọc. Tăng tốc độ vẽ lại terminal không tăng tần suất đọc Blob.
- Khối `solvers` hiển thị tiến độ, WA và thời gian trung bình theo solver. Bộ V4 hiện tên từng phiên bản. Trong bộ classic, các ký hiệu H, V3 và EE lần lượt là `sparrow-hybrid`, `py-strip-v3` và `hybrid-v3-ee`. ETA cập nhật từ số đo theo solver và phần, lấy phần lâu nhất. Dùng `--panels summary,solvers,workers` hoặc `--panels cases,events` khi terminal nhỏ. Chờ cả ba solver hoàn thành cùng tập trước khi so tổng WA.
- Cột **Cách đây** là thời gian từ lần đo gần nhất. Sau 100 giây thiếu mẫu, monitor đánh dấu dữ liệu cũ. Nếu không đọc được Blob, monitor giữ số gần nhất và báo lỗi đọc. Khi chỉ có `status.txt`, monitor có thể hiện số checkpoint mà chưa có WA. Cột **Lỗi+TO** tách số ca lỗi và số timeout.
- **Trên Blob** nghĩa là VM đã gửi mã kiểm tra của gói kết quả. **Đã kiểm tra** nghĩa là máy điều phối đã tải và xác minh gói. **Đã ghép** dùng điểm từ CSV sau khi kiểm tra và ghép đủ các phần. Trạng thái gửi kết quả chưa xác nhận VM đã deallocate.
- Monitor chỉ đọc. Đóng bằng `Ctrl+C` không ảnh hưởng đến VM hoặc `collect`. Khi màn hình hiện **Chờ thu**, chạy `collect` riêng. Cũng có thể gọi `collect BATCH --wait` từ trước để tự thu khi đủ phần. Sau khi ghép, mở lại monitor được cả khi đã dọn tài nguyên Azure.

Xem [demo offline và cách đổi bố cục](benchmark.md#theo-dõi-trực-tiếp-trong-terminal).

Thay `BATCH` bằng mã lượt đã in. Các lệnh này không khởi chạy solver.

```sh
uv run --locked --extra sparrow python -m experiments.azure status BATCH
uv run --locked --extra sparrow python -m experiments.azure collect BATCH --wait
```

`collect --wait` chờ tối đa 11 giờ trên máy điều phối. Có thể tắt máy và gọi lại sau. Bỏ `--wait` để kiểm tra một lần. Khi đủ 8 gói, lệnh kiểm tra SHA-256, cấu hình, hash input, checkpoint và CSV, chấm lại placement của mọi ca hợp lệ rồi ghép 12 phần theo thứ tự manifest cho từng solver. Chỉ công bố thư mục `merged` khi cả ba solver đã ghép đủ.

Trong `runs/azure/BATCH/` có các kết quả sau.

- `nest-1.tgz` đến `nest-8.tgz` và `checksums.json` giữ bản gốc đã tải về.
- `merged/<solver>/` chứa CSV, tổng kết, log từng ca, checkpoint, placement và cấu hình từng phần. Chỉ hai lượt toàn train có đối chiếu tự động với Shelf train. Thời gian cộng dồn của các ca khác với thời gian chờ thực tế.
- `report.html` mở offline. Báo cáo có tổng WA và % WA, hợp lệ, lỗi, timeout, thắng/hòa/thua từng cặp, bố cục đã qua checker, thời gian đạt số bộ cuối và thời gian checker. ΔWA tính bằng WA của solver đứng trước trừ WA của solver đứng sau. Giá trị âm có lợi cho solver đứng trước.
- `comparison.json` giữ số liệu để phân tích tiếp. Các mốc 5, 15, 30 và 60 giây dùng nghiệm đã xác nhận trong log. Tại mỗi mốc, input thiếu bằng chứng thời gian bị bỏ khỏi cả ba cột. Ca lỗi hoặc timeout nhận WA toàn tấm. Tổng WA cuối cùng luôn dùng đủ 179 ca cho pilot và v5 hoặc 1.000 ca cho v4 và classic. Kết quả chọn solver tốt nhất cho từng ca là số liệu hồi cứu.
- Mã thoát 1 vẫn có kết quả nhưng có ca bị phạt. Mã 2 báo chưa đủ phần hoặc lỗi thao tác. Khi đã ghép xong, có thể xuất lại báo cáo từ máy, kể cả sau khi dọn Azure.

```sh
uv run --locked --extra sparrow python -m experiments.comparison runs/azure/BATCH/merged -o runs/azure/BATCH/report.html
uv run --locked --extra sparrow main.py report runs/azure/BATCH/merged/v5.0 --compare runs/azure/BATCH/merged/v4.3 -o runs/azure/BATCH/pair.html
```

### Khi một máy bị ngắt

Nếu VM 3 dừng, dùng lệnh sau để bật lại đúng VM đó và chạy tiếp từ checkpoint trên đĩa. Thao tác có thể tiêu thêm credit.

```sh
uv run --locked --extra sparrow python -m experiments.azure resume BATCH --vm 3 --execute
```

Khi resume, chương trình xác minh lại bộ hẹn giờ và danh tính, đặt lại hạn 10 giờ cho VM cần chạy tiếp, rồi dùng checkpoint trên đĩa. Ví dụ, VM 3 tiếp tục phần 3 và 7, bỏ qua các solver đã hoàn thành. Chỉ số sau `--vm` là số máy từ 1 đến 8. Nếu máy đã gửi kết quả, chỉ cần thu lại. Nếu máy chưa khởi động được worker hoặc chưa gửi log, xem bằng Run Command trên portal với `tail -100 /home/nestbench/worker.log` hoặc `journalctl -u nesting --no-pager -n 100`. Với `--reuse`, log nằm ở `/home/nestbench/BATCH/worker.log`. Khi đĩa bị xóa, các checkpoint chưa tải lên cũng mất. Nếu cấp máy thất bại từ đầu, kiểm tra và dọn resource group tạo dở trên portal trước khi thử một lượt mới.

## Dọn tài nguyên sau khi kiểm tra kết quả

[Deallocate dừng phí compute](https://learn.microsoft.com/azure/virtual-machines/states-billing). Đĩa, Blob và IP có thể vẫn tính phí. Kiểm tra tình trạng máy và tải đủ kết quả trước khi dọn. Không đặt tài nguyên khác vào group của lượt chạy.

**Lệnh sau yêu cầu xóa toàn bộ resource group chuyên biệt của lượt**, gồm mọi đĩa và bản sao trên Azure. Lệnh kiểm tra tên, tag, ba bộ kết quả đã ghép, báo cáo và checksum của tám gói tại máy. Dữ liệu local được giữ lại.

```sh
uv run --locked --extra sparrow python -m experiments.azure cleanup BATCH --execute
```
