# Chạy Hybrid trên 4 VM Azure

Để xem cách chia 1.000 ca mà chưa chạy solver, dùng lệnh sau ở thư mục gốc. Không cần đăng nhập Azure.

```sh
uv run --locked --extra sparrow python -m experiments.azure plan
```

Mỗi máy Ubuntu 24.04 x64 có 4 vCPU và 16 GiB RAM, chạy 2 ca song song với 2 worker Sparrow mỗi ca. Tổng cộng 8 ca chạy đồng thời, seed 0, giới hạn 120 giây/ca, ngân sách solver 108 giây/ca. Mỗi máy lấy cách đều 4 dòng trong [danh sách train](../experiments/splits/train.txt).

| Phần | Vùng | Loại VM | Số ca | ID đầu và cuối |
|---|---|---|---:|---|
| 1/4 | indiasouthcentral | `Standard_D4as_v4` | 250 | 000000 – 000996 |
| 2/4 | indonesiacentral | `Standard_D4as_v4` | 250 | 000001 – 000997 |
| 3/4 | malaysiawest | `Standard_D4s_v4` | 250 | 000002 – 000998 |
| 4/4 | japaneast | `Standard_D4as_v4` | 250 | 000003 – 000999 |

Cấu hình nằm trong `VM_SIZES` của [experiments/azure.py](../experiments/azure.py). Thứ tự vùng xác định phần dữ liệu. `batch.json` ghi riêng loại VM của từng vùng. Không đổi thứ tự, cấu hình hoặc script trong một lượt. Khi so kết quả, lưu ý máy ở Malaysia West dùng dòng CPU khác.

## Trước khi cấp máy

Máy điều phối cần `uv`, Python 3.14, `ssh-keygen`, [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) và [dataset đúng phiên bản](../README.md#cài-đặt-và-chạy-một-test). Dùng tài khoản người dùng có quyền tạo tài nguyên và gán vai trò trên gói Azure for Students. Đăng nhập và chọn đúng gói trước khi kiểm tra.

```sh
az login
az account set --subscription "Azure for Students"
uv run --locked --extra sparrow python -m experiments.azure check
```

`check` chỉ đọc. Lệnh kiểm tra đủ 1.000 input khớp Shelf, tài khoản, provider, hỗ trợ mạng, storage, Run Command, loại VM, quota tổng, quota dòng máy và image Ubuntu x64 ở từng vùng. Lỗi làm lệnh trả mã 2. Provider còn thiếu sẽ được liệt kê và chỉ được đăng ký khi khởi chạy thật. Kiểm tra thêm chính sách vùng, số dư và hạn credit. [Đủ quota vẫn có thể gặp tình trạng hết máy](https://learn.microsoft.com/azure/virtual-machines/quotas).

## Chỉ khởi chạy khi đã quyết định sử dụng credit

**Lệnh sau tạo tài nguyên có tính phí và bắt đầu benchmark.** Mỗi lần gọi tạo một lượt độc lập. Để tiếp tục lượt cũ, dùng `resume` bên dưới.

```sh
uv run --locked --extra sparrow python -m experiments.azure start --execute
```

1. Chương trình đăng ký các provider còn thiếu cho Compute, Network và Storage, kiểm tra điều kiện, rồi in mã lượt dạng `nest-012345abcdef`. Giữ thư mục `runs/azure/<mã-lượt>/` trên máy điều phối.
2. Một resource group mới chứa storage account, 4 container Blob riêng và các VM cùng tài nguyên mạng, đĩa. Gói nguồn lấy trực tiếp từ thư mục làm việc, gồm mã Python của dự án, cấu hình, lockfile, manifest và 1.000 input train. Kiểm tra cả file Python chưa commit trước khi chạy. Không gửi thư mục Git, môi trường ảo, cache hay kết quả cũ. Bản lưu `source.tgz` và `batch.json` giúp truy lại mã thực tế.
3. Máy điều phối dùng đăng nhập Azure CLI. VM dùng managed identity với quyền dữ liệu trên container của chính nó và quyền bật/tắt riêng VM đó. Mỗi VM có IP công khai để tải phụ thuộc, không mở SSH từ Internet. Script khởi động qua [Azure Run Command](https://learn.microsoft.com/azure/virtual-machines/linux/run-command). Không cần đưa token GitHub hoặc mật khẩu vào script.
4. Khi cấp máy, [cloud-init](https://learn.microsoft.com/en-us/azure/virtual-machines/custom-data) cài [bộ hẹn giờ riêng trên từng VM](../experiments/azure_guard.sh). Trước khi chạy bất kỳ phần nào, máy điều phối kiểm tra đủ 4 bộ hẹn giờ, service và quyền đọc VM của chính managed identity qua Azure Resource Manager. Nếu cấp máy hoặc kiểm tra bước này thất bại, chương trình yêu cầu deallocate các máy đã tạo. Kiểm tra lại trạng thái trên portal.
5. Sau khi cả 4 máy sẵn sàng, mỗi máy chạy [worker](../experiments/azure_worker.sh) bằng systemd, cài uv và Python 3.14.6, đồng bộ bằng `uv sync --locked --extra sparrow` rồi chạy Hybrid. Nếu riêng bước khởi chạy worker lỗi, máy điều phối yêu cầu deallocate VM tương ứng. Có thể ngắt laptop sau dòng `All workers launched`. Kiểm tra monitor để biết worker đã cài xong môi trường chưa.

## Cơ chế giải phóng máy

- Khi worker **hoàn tất**, VM gửi kết quả nén, SHA-256 và log. Khi worker thoát thành công hoặc lỗi, systemd gọi `nest-deallocate.service` để yêu cầu Azure giải phóng VM qua API [deallocate](https://learn.microsoft.com/en-us/rest/api/compute/virtual-machines/deallocate). Service dùng Python hệ thống và managed identity giới hạn trên chính VM đó. Không cần venv của solver hay máy điều phối.
- Bộ hẹn giờ **dự phòng** `nest-deallocate.timer` chạy độc lập với worker, bắt đầu khi cloud-init kích hoạt timer. Sau 5 giờ, timer gọi cùng service kể cả khi worker bị treo. Nếu API báo lỗi, service thử lại sau 60 giây. Timer gọi lại sau mỗi 2 phút nếu máy vẫn chạy. Cơ chế này không dùng DevTestLab. Thời gian 5 giờ tính cả thời gian cài môi trường. Ca đang dở có thể phải làm lại khi resume.
- **Bộ hẹn giờ chạy bên trong VM.** Máy có thể tiếp tục tính phí nếu hệ điều hành treo, mạng gián đoạn kéo dài, managed identity mất quyền hoặc máy điều phối ngắt kết nối trước khi gán quyền. Khi hệ điều hành khởi động lại, hạn 5 giờ bắt đầu lại. Hãy kiểm tra `power=deallocated` sau lượt chạy. Nếu cần xử lý thủ công, chọn đúng resource group của lượt trên Azure Portal và dừng VM đến khi thấy `Stopped (deallocated)`.
- **Khi có lỗi**, dùng Run Command trên VM với `systemctl list-timers nest-deallocate.timer` và `journalctl -u nest-deallocate.service --no-pager -n 50`. Lệnh `/usr/local/sbin/nest-deallocate --check` chỉ đọc để kiểm tra danh tính. Chạy `status` bên dưới từ máy điều phối để xem riêng trạng thái upload và nguồn điện.

## Theo dõi và thu kết quả

Sau khi kiểm tra điều kiện, `start` in mã lượt ngay khi bắt đầu đóng gói. Tại máy điều phối, mở terminal khác ở cùng repo và thay `BATCH` bằng mã đó.

```sh
uv run --locked --extra sparrow main.py monitor azure BATCH
```

- Khi cấp máy và thu kết quả, monitor đọc `runs/azure/BATCH/steps.jsonl` trên máy điều phối. Khi VM chạy, mỗi máy gửi `live.json` vào container riêng khoảng 30 giây/lần. Monitor dùng Azure CLI đã đăng nhập để đọc. Tăng tốc độ vẽ lại terminal không tăng tần suất đọc Blob.
- Cột **Cách đây** là thời gian từ lần đo gần nhất. Sau 100 giây thiếu mẫu, monitor đánh dấu dữ liệu cũ. Nếu không đọc được Blob, monitor giữ số gần nhất và báo lỗi đọc. Khi chỉ có `status.txt`, monitor có thể hiện số checkpoint mà chưa có WA. Cột **Lỗi+TO** tách số ca lỗi và số timeout.
- **Trên Blob** nghĩa là VM đã gửi mã kiểm tra của gói kết quả. **Đã kiểm tra** nghĩa là máy điều phối đã tải và xác minh gói. **Đã ghép** dùng điểm từ CSV sau khi kiểm tra và ghép đủ các phần. Trạng thái gửi kết quả chưa xác nhận VM đã deallocate.
- Monitor chỉ đọc. Đóng bằng `Ctrl+C` không ảnh hưởng đến VM hoặc `collect`. Khi màn hình hiện **Chờ thu**, chạy `collect` riêng. Cũng có thể gọi `collect BATCH --wait` từ trước để tự thu khi đủ phần. Sau khi ghép, mở lại monitor được cả khi đã dọn tài nguyên Azure.

Xem [demo offline và cách đổi bố cục](../README.md#theo-dõi-trực-tiếp-trong-terminal).

Thay `BATCH` bằng mã lượt đã in. Các lệnh này không khởi chạy solver.

```sh
uv run --locked --extra sparrow python -m experiments.azure status BATCH
uv run --locked --extra sparrow python -m experiments.azure collect BATCH --wait
```

`collect --wait` chờ tối đa 6 giờ trên máy điều phối. Có thể tắt máy và gọi lại sau. Bỏ `--wait` để kiểm tra một lần. Khi đủ 4 phần, lệnh kiểm tra checksum, cấu hình và dữ liệu, ghép kết quả theo manifest, so điểm với Shelf train, rồi tạo báo cáo. Không chia sẻ thư mục run đang ghi giữa nhiều tiến trình.

- `runs/azure/BATCH/merged/` có CSV, tổng kết, log, checkpoint, placement và metadata từng vùng. Thời gian solver cộng dồn khác thời gian thực khi chạy song song.
- `runs/azure/BATCH/report.html` mở offline. Baseline Shelf lưu trữ có thể thiếu ảnh.
- Mã thoát 1 vẫn có kết quả nhưng có ca bị phạt. Mã 2 báo chưa đủ phần hoặc lỗi thao tác. Kiểm tra trạng thái và log trước khi thử lại.

### Khi một máy bị ngắt

Nếu phần 3 dừng, dùng lệnh sau để bật lại đúng VM đó và chạy tiếp từ checkpoint trên đĩa. Thao tác có thể tiêu thêm credit.

```sh
uv run --locked --extra sparrow python -m experiments.azure resume BATCH --part 3 --execute
```

Khi resume, chương trình xác minh lại bộ hẹn giờ và danh tính, đặt lại hạn 5 giờ cho VM cần chạy tiếp, rồi dùng checkpoint trên đĩa. Nếu máy đã gửi kết quả, chỉ cần thu lại. Nếu máy chưa khởi động được worker hoặc chưa gửi log, xem bằng Run Command trên portal với `tail -100 /home/nestbench/worker.log` hoặc `journalctl -u nesting --no-pager -n 100`. Khi đĩa bị xóa, các checkpoint chưa tải lên cũng mất. Nếu cấp máy thất bại từ đầu, kiểm tra và dọn resource group tạo dở trên portal trước khi thử một lượt mới.

## Dọn tài nguyên sau khi kiểm tra kết quả

[Deallocate dừng phí compute](https://learn.microsoft.com/azure/virtual-machines/states-billing). Đĩa, Blob và IP có thể vẫn tính phí. Kiểm tra tình trạng máy và tải đủ kết quả trước khi dọn. Không đặt tài nguyên khác vào group của lượt chạy.

**Lệnh sau yêu cầu xóa toàn bộ resource group chuyên biệt của lượt**, gồm mọi đĩa và bản sao trên Azure. Lệnh kiểm tra tên, tag và sự tồn tại của tổng kết đã ghép tại máy. Dữ liệu local được giữ lại.

```sh
uv run --locked --extra sparrow python -m experiments.azure cleanup BATCH --execute
```
