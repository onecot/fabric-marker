# So sánh ba solver trên 8 VM Azure

Một lượt gồm **1.000 input × 3 solver = 3.000 lượt giải**. Dùng `--suite` cho `plan`, `check` và `start`. Sau khi khởi chạy, các lệnh tự đọc danh sách solver từ `batch.json`.

| Bộ solver | Thứ tự trên phần 1 |
|---|---|
| `--suite v4` | `v4.1` → `v4.2` → `v4.3` |
| `--suite classic` (mặc định) | `sparrow-hybrid` → `py-strip-v3` → `hybrid-v3-ee` |

Hai lệnh sau chỉ xem cách chia việc và mô phỏng tiến độ offline.

```sh
uv run --locked --extra sparrow python -m experiments.azure plan --suite v4
uv run --locked --extra sparrow main.py monitor demo --suite v4
```

## Ba thử nghiệm V4

[Ba solver](../nesting/solvers/v4.py) chạy độc lập. Mỗi solver tự tính lại 1A và cả hai nhánh 1B. Mỗi bước chỉ tăng số bộ khi checker chấp nhận tọa độ xuất ra.

| Solver | Cách tìm nghiệm | Khi dừng |
|---|---|---|
| `v4.1` | Chạy 1A một lần, tối đa 2 giây. Chia cùng danh sách phương án cho nhánh đầy đủ (tối đa 6 phương án, mốc 26 giây từ đầu solver) và nhánh tập trung (2 phương án, mốc 24 giây). Mỗi nhánh dùng một CPU. | Chọn nhánh có nhiều bộ hơn. Nếu hòa, chọn nhánh đầy đủ. |
| `v4.2` | Sau V4.1, dùng hai worker Sparrow cho cùng mục tiêu `n+1`. Sparrow xếp lại toàn bộ, giữ cả khám phá và nén. Đo khoảng chiếm chỗ thực trên hai trục và dịch đồng loạt nếu cần, kể cả khi dải danh nghĩa vượt khổ hơn 25 mm. | Khi đạt mục tiêu qua checker, tăng tiếp một bộ. Dừng ở cận diện tích, khi thử thất bại hoặc hết giờ. |
| `v4.3` | Sau hai nhánh V3, chạy Sparrow như V4.2 nhưng chừa 10% thời gian còn lại, tối đa 6 giây mỗi mục tiêu. Nếu bố cục cuối nhô ngang tối đa 50 mm, [bước sửa](../nesting/solvers/v4_repair.py) thử đẩy từ hai mép, xoay mảnh được phép và mở rộng cụm xung đột qua các mức 4, 12, 32, 64 mảnh. | Tăng mục tiêu khi nghiệm đã sửa qua checker. Nếu sửa thất bại, trả về số bộ tốt nhất đã chấm. |

- V4.2 và V4.3 đặt trần thử nghiệm 150 triệu lượt đánh giá mỗi mục tiêu, cùng giới hạn đồng hồ. Tổng ngân sách solver vẫn là 108 giây. Chưa có kết quả trên cả train để kết luận các ngưỡng này tối ưu. Cùng seed vẫn có thể cho kết quả khác khi tốc độ máy làm thay đổi thời điểm dừng. V4.3 dành thời gian cho bước sửa nên có thể thua V4.2 khi cần nén lâu.
- Khi có hình tròn, cả ba dừng sau hai nhánh V3. Trên máy cục bộ, `--num-workers 1` chạy lần lượt hai nhánh. Từ 2 worker, hai nhánh có thể chạy đồng thời. Sparrow chỉ bắt đầu khi cả hai nhánh đã dừng.
- Trong `merged/<solver>/attempts/<ID>.json`, xem `branches[].trials` để biết thứ tự, hướng, góc, mảnh bị kẹt, thời gian và kết quả từng lần thử. `initial_steps` gộp các lần tăng số bộ theo mốc xác nhận đầu tiên. `attempts` ghi từng mục tiêu Sparrow, khoảng chiếm chỗ đo được và `repair` nếu có. Thời gian 1B tính theo đồng hồ, thời gian checker cộng cả hai nhánh.
- Báo cáo tách số bộ tăng từ Sparrow và số bộ tăng nhờ sửa, cùng số ca từng nhánh thắng và lỗi nội bộ. Nếu cả ba có đủ nghiệm hợp lệ, chạy thêm `uv run --locked --extra sparrow python -m experiments.failures runs/azure/BATCH` để xem các ca thua. Đối chiếu với bộ cũ bằng `main.py report` trên hai thư mục solver cùng input.

## Phân công 24 vCPU

[Danh sách train](../experiments/splits/train.txt) được chia cách đều thành 12 phần. Phần 1 nhận các dòng 1, 13, 25… Bốn phần đầu có 84 input, tám phần còn lại có 83. Mỗi vùng nhận 250 input, tương ứng 750 lượt giải.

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
- Seed 0, góc tự do, giới hạn tiến trình 120 giây/ca, ngân sách solver 108 giây. Checker cuối chạy riêng. Các solver V4 và hai Hybrid cũ đều dùng `--num-workers 2`. Trong bộ classic, `py-strip-v3` dùng cùng cặp vCPU, không gọi Sparrow và giữ giới hạn 26 giây cho giai đoạn 1AB.
- ETA ban đầu dùng giả định 26, 106 và 106 giây/ca cho V4, 106, 26 và 106 giây/ca cho classic. Phần dài nhất mất khoảng **5 giờ 33 phút** theo giả định này. Nếu cả ba đều dùng hết 120 giây, riêng thời gian giải của 84 × 3 lượt là **8 giờ 24 phút**. Cần cộng thêm cấp máy, cài đặt, checker cuối, truyền và ghép dữ liệu.

## Trước khi cấp máy

Máy điều phối cần `uv`, Python 3.14, `ssh-keygen`, [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) và [dataset đúng phiên bản](../README.md#cài-đặt-và-chạy-một-test). Dùng tài khoản người dùng có quyền tạo tài nguyên và gán vai trò trên gói Azure for Students. Đăng nhập và chọn đúng gói trước khi kiểm tra.

```sh
az login
az account set --subscription "Azure for Students"
uv run --locked --extra sparrow python -m experiments.azure check --suite v4
```

`check` chỉ đọc. Lệnh kiểm tra đủ 1.000 input khớp Shelf, tài khoản, provider, hỗ trợ mạng, storage, Run Command, loại VM, quota tổng, quota dòng máy và image Ubuntu x64 ở từng vùng. Mỗi vùng cần 6 vCPU còn trống và 2 IP công khai Standard. Khi Azure chưa trả dữ liệu IP, lệnh in cảnh báo và chưa thể xác nhận đủ IP. Lỗi làm lệnh trả mã 2. Provider còn thiếu sẽ được liệt kê và chỉ được đăng ký khi khởi chạy thật. Kiểm tra thêm chính sách vùng, số dư và hạn credit. [Đủ quota vẫn có thể gặp tình trạng hết máy](https://learn.microsoft.com/azure/virtual-machines/quotas).

## Chỉ khởi chạy khi đã quyết định sử dụng credit

**Lệnh sau tạo tài nguyên có tính phí và bắt đầu benchmark.** Mỗi lần gọi tạo một lượt độc lập. Nếu bị ngắt khi gửi dữ liệu, dùng `retry-upload`. Với VM đã cấp, xem mục `resume` bên dưới.

```sh
uv run --locked --extra sparrow python -m experiments.azure start --suite v4 --execute
```

1. Chương trình đăng ký các provider còn thiếu cho Compute, Network và Storage, kiểm tra điều kiện, rồi in mã lượt dạng `nest-012345abcdef`. Giữ thư mục `runs/azure/<mã-lượt>/` trên máy điều phối.
2. Một resource group mới chứa storage account, 8 container Blob riêng và các VM cùng tài nguyên mạng, đĩa. Gói nguồn lấy trực tiếp từ thư mục làm việc, gồm mã Python của dự án, cấu hình, lockfile, manifest và 1.000 input train. Kiểm tra cả file Python chưa commit trước khi chạy. Không gửi thư mục Git, môi trường ảo, cache hay kết quả cũ. Bản lưu `source.tgz` và `batch.json` giúp truy lại mã thực tế.
3. Máy điều phối dùng đăng nhập Azure CLI. VM dùng managed identity với quyền dữ liệu trên container của chính nó và [quyền bật/tắt riêng VM đó](https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/compute#desktop-virtualization-power-on-off-contributor). Mỗi VM có IP công khai để tải phụ thuộc, không mở SSH từ Internet. Script khởi động qua [Azure Run Command](https://learn.microsoft.com/azure/virtual-machines/linux/run-command). Không cần đưa token GitHub hoặc mật khẩu vào script.
4. Khi cấp máy, [cloud-init](https://learn.microsoft.com/en-us/azure/virtual-machines/custom-data) cài [bộ hẹn giờ riêng trên từng VM](../experiments/azure_guard.sh). Trước khi chạy bất kỳ phần nào, máy điều phối kiểm tra đủ 8 bộ hẹn giờ, service và quyền đọc VM của chính managed identity qua Azure Resource Manager. Nếu cấp máy hoặc kiểm tra bước này thất bại, chương trình yêu cầu deallocate các máy đã tạo. Kiểm tra lại trạng thái trên portal.
5. Sau khi cả 8 máy sẵn sàng, mỗi máy chạy [worker](../experiments/azure_worker.sh) bằng systemd, cài uv và Python 3.14.6, đồng bộ bằng `uv sync --locked --extra sparrow` rồi chạy các phần được giao. Giữ nguyên dữ liệu, cấu hình, script và mã nguồn giữa lượt. Nếu riêng bước khởi chạy worker lỗi, máy điều phối yêu cầu deallocate VM tương ứng. Có thể ngắt laptop sau dòng `All workers launched`. Kiểm tra monitor để biết worker đã cài xong môi trường chưa.

### Khi bị ngắt lúc tải gói nguồn lên Blob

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
- Dịch vụ `nesting.service` có giới hạn **9 giờ 30 phút** tính từ lúc khởi chạy, gồm cả cài đặt và tải lên. Nếu quá hạn, systemd dừng dịch vụ, cho tối đa 90 giây để thoát và kích hoạt giải phóng.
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

Xem [demo offline và cách đổi bố cục](../README.md#theo-dõi-trực-tiếp-trong-terminal).

Thay `BATCH` bằng mã lượt đã in. Các lệnh này không khởi chạy solver.

```sh
uv run --locked --extra sparrow python -m experiments.azure status BATCH
uv run --locked --extra sparrow python -m experiments.azure collect BATCH --wait
```

`collect --wait` chờ tối đa 11 giờ trên máy điều phối. Có thể tắt máy và gọi lại sau. Bỏ `--wait` để kiểm tra một lần. Khi đủ 8 gói, lệnh kiểm tra SHA-256, cấu hình, hash input, checkpoint và CSV, chấm lại placement của mọi ca hợp lệ rồi ghép 12 phần theo thứ tự manifest cho từng solver. Chỉ công bố thư mục `merged` khi cả ba solver đã ghép đủ.

Trong `runs/azure/BATCH/` có các kết quả sau.

- `nest-1.tgz` đến `nest-8.tgz` và `checksums.json` giữ bản gốc đã tải về.
- `merged/<solver>/` chứa CSV, tổng kết so với Shelf train, log từng ca, checkpoint, placement và cấu hình từng phần. Thời gian cộng dồn của các ca khác với thời gian chờ thực tế.
- `report.html` mở offline. Báo cáo có tổng WA và % WA, hợp lệ, lỗi, timeout, thắng/hòa/thua từng cặp, bố cục đã qua checker, thời gian đạt số bộ cuối và thời gian checker. ΔWA tính bằng WA của solver đứng trước trừ WA của solver đứng sau. Giá trị âm có lợi cho solver đứng trước.
- `comparison.json` giữ số liệu để phân tích tiếp. Các mốc 5, 15, 30 và 60 giây dùng nghiệm đã xác nhận trong log. Tại mỗi mốc, input thiếu bằng chứng thời gian bị bỏ khỏi cả ba cột. Ca lỗi hoặc timeout nhận WA toàn tấm. Tổng WA cuối cùng luôn dùng đủ 1.000 ca. Kết quả chọn solver tốt nhất cho từng ca là số liệu hồi cứu.
- Mã thoát 1 vẫn có kết quả nhưng có ca bị phạt. Mã 2 báo chưa đủ phần hoặc lỗi thao tác. Khi đã ghép xong, có thể xuất lại báo cáo từ máy, kể cả sau khi dọn Azure.

```sh
uv run --locked --extra sparrow python -m experiments.comparison runs/azure/BATCH/merged -o runs/azure/BATCH/report.html
uv run --locked --extra sparrow main.py report runs/azure/BATCH/merged/v4.3 --compare runs/azure/BATCH/merged/v4.2 -o runs/azure/BATCH/pair.html
```

### Khi một máy bị ngắt

Nếu VM 3 dừng, dùng lệnh sau để bật lại đúng VM đó và chạy tiếp từ checkpoint trên đĩa. Thao tác có thể tiêu thêm credit.

```sh
uv run --locked --extra sparrow python -m experiments.azure resume BATCH --vm 3 --execute
```

Khi resume, chương trình xác minh lại bộ hẹn giờ và danh tính, đặt lại hạn 10 giờ cho VM cần chạy tiếp, rồi dùng checkpoint trên đĩa. Ví dụ, VM 3 tiếp tục phần 3 và 7, bỏ qua các solver đã hoàn thành. Chỉ số sau `--vm` là số máy từ 1 đến 8. Nếu máy đã gửi kết quả, chỉ cần thu lại. Nếu máy chưa khởi động được worker hoặc chưa gửi log, xem bằng Run Command trên portal với `tail -100 /home/nestbench/worker.log` hoặc `journalctl -u nesting --no-pager -n 100`. Khi đĩa bị xóa, các checkpoint chưa tải lên cũng mất. Nếu cấp máy thất bại từ đầu, kiểm tra và dọn resource group tạo dở trên portal trước khi thử một lượt mới.

## Dọn tài nguyên sau khi kiểm tra kết quả

[Deallocate dừng phí compute](https://learn.microsoft.com/azure/virtual-machines/states-billing). Đĩa, Blob và IP có thể vẫn tính phí. Kiểm tra tình trạng máy và tải đủ kết quả trước khi dọn. Không đặt tài nguyên khác vào group của lượt chạy.

**Lệnh sau yêu cầu xóa toàn bộ resource group chuyên biệt của lượt**, gồm mọi đĩa và bản sao trên Azure. Lệnh kiểm tra tên, tag, ba bộ kết quả đã ghép, báo cáo và checksum của tám gói tại máy. Dữ liệu local được giữ lại.

```sh
uv run --locked --extra sparrow python -m experiments.azure cleanup BATCH --execute
```
