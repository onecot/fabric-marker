# Cách các solver xếp mảnh

[Trang chính](../README.md) · [Cách chạy](getting-started.md) · [Thí nghiệm trước V4](solver-history.md)

## Chọn solver

Tên dưới đây dùng với cả `solve --solver` và `bench --solver`. [Danh sách đăng ký](../nesting/solvers/__init__.py) quyết định tên CLI, khả năng ghi log và tham số mặc định. Các solver gọi native dùng `uv run --locked --extra sparrow`.

| Solver | Nghiệm đầu và cách cải thiện | Khi input có hình tròn |
|---|---|---|
| [`shelf`](../nesting/solvers/shelf.py) | Xếp các hộp bao cao trước theo hàng. Mặc định của CLI, phù hợp để kiểm tra nhanh. | Dùng hộp bao |
| [`blf`](../nesting/solvers/blf.py) | Lấy mốc Shelf, thử thêm một bộ bằng các điểm mẫu trên biên, ưu tiên thấp rồi trái. Giữ Shelf nếu thất bại. | Đo trên hình thật |
| `sparrow`, `sparrow-auto` | BLF rồi gọi Sparrow cho một mục tiêu hoặc lần lượt tăng từng bộ. | Giữ BLF |
| `sparrow-binary`, `sparrow-auto-early-exit` | Thử mục tiêu giữa hai cận hoặc dừng từng lượt khi đã thấy bố cục vừa khổ. | Giữ BLF |
| [`sparrow-v2`](../nesting/solvers/sparrow_v2.py) | Dải lặp, lấp hõm và tìm kiếm cục bộ có hướng dẫn bằng Python. | Xử lý trực tiếp |
| `sparrow-hybrid` | Hai bước đầu V2 rồi Sparrow với Early Exit. | Giữ kết quả hai bước đầu |
| `py-strip-v3`, `hybrid-v3-ee` | V3 cải tiến nén và lấp khe. Hybrid chọn ít phương án hơn rồi gọi native. | Chạy V3 đầy đủ |
| `v4.1`, `v4.2`, `v4.3` | Hai nhánh V3, lần lượt bổ sung Sparrow rồi thử sửa dải vượt khổ. | Giữ kết quả hai nhánh |
| `v4.4`, `v5.0`, **`v5.1`** | Chia thứ tự thử, bổ sung quét khe, rồi phân bổ thời gian theo phương án. | Giữ 1A/1B, bỏ quét bổ sung và native |
| `v5.2`, `v5.3` | Quét khe trong hõm lõm và giữa các hình tròn. V5.3 thêm xếp lại cục bộ. | Vẫn quét và thử bước cục bộ nếu có, bỏ native |

`sparrow-v2` và `py-strip-v3` là các thuật toán Python trong repo. Thư viện `spyrrow` chỉ cần cho phần gọi Sparrow native. [Tài liệu các bản trước](solver-history.md) có cách chạy riêng, số liệu theo từng cấu hình và cách tạo GIF so sánh Auto với V2.

## Một ca đi qua V5.1 như thế nào?

Lấy `set_000747` làm ví dụ. Mỗi bộ có cùng danh sách mảnh. Để tăng từ 12 lên 13 bộ, solver cần tìm đủ vị trí cho **toàn bộ** nhu cầu của 13 bộ. Chỉ cần thiếu một mảnh là phương án đó bị bỏ. [Xem hai sơ đồ đã kiểm tra](experiments/v5/README.md#ví-dụ-set_000747).

1. **1A tìm bố cục ban đầu.** [V3](../nesting/solvers/sparrow_v3.py) thử dải theo hàng và cột, gồm cả các cặp xoay tương đối 180°. Bước này giữ bố cục hợp lệ và danh sách cách xếp triển vọng. Ở ngân sách chuẩn, mốc 1A là 2 giây.
2. **1B thử thêm từng bộ.** Dựng dải cho mục tiêu mới, dồn dải một lượt rồi lấp phần còn thiếu bằng các hõm và lưới. Thứ tự dựa vào diện tích và thứ hạng bản sao. [Bộ điều phối](../nesting/solvers/ordered.py) chia phương án chẵn và lẻ cho tối đa hai tiến trình cùng thử một mục tiêu. Nếu cả hai thành công, chọn phương án có `rank` nhỏ hơn. Một worker thì xét lần lượt. Mốc 26 giây tính từ đầu 1A, dùng chung qua các mục tiêu.
3. **Quét khe khi kẹt.** Sau khi đã xét 60% danh sách cần lấp hoặc còn tối đa 12 mảnh, [bước quét](../nesting/solvers/scanline.py) tìm vị trí còn trống. Với một góc xoay cố định, No-Fit Polygon (NFP) mô tả vùng tịnh tiến gây va chạm. Solver cắt các vùng cấm theo từng đường quét và xét các khoảng còn lại, tối đa 4 góc và 64 ứng viên mỗi góc. V5.1 dùng bao lồi nên có thể bỏ qua hõm. Mỗi ứng viên vẫn cần kiểm tra va chạm.
4. **Sparrow thử tiếp từ số bộ tốt nhất.** [Vòng gọi native](../nesting/solvers/v4.py) xếp lại từ đầu cho `n+1`, cùng seed và các góc bị cố định nếu có. Nó giữ nghiệm `n` để dự phòng. Hai worker native cùng tìm một mục tiêu. Khi phát hiện bố cục khả thi, [worker](../nesting/solvers/sparrow_hybrid_worker.py) đo phần thực chiếm trên cả hai trục và thử dịch cả bố cục vào khổ. Nếu chưa vừa, Sparrow có thể tiếp tục nén. Khi checker chấp nhận, solver tăng mục tiêu. Khi không đạt, hết giờ hoặc chạm cận diện tích, solver xuất nghiệm tốt nhất đã giữ.

**Early Exit** dừng lần tìm đã có ứng viên phù hợp để kiểm tra. Cơ chế này không giới hạn số lần khám phá thất bại ở một con số cố định. [Tham số V5](../nesting/solvers/v4.py) đặt trần 150 triệu lượt đánh giá mỗi mục tiêu native và giữ khoảng dự phòng 2 giây cho phần kết thúc. Ngân sách ngắn có thể khiến một số bước không chạy.

### Thời gian của một phương án 1B

V5.0 dùng số mảnh để tính trần, tối đa 8 giây cho 8 phương án đầu và 5 giây cho phần còn lại trước gia hạn. Từ V5.1, gọi `P` là tổng số mảnh của số bộ **đang thử**, `V` là tổng số đỉnh đa giác có tính số bản sao. Hình tròn đóng góp vào `P` và không thêm đỉnh. Đặt `C = P / 85 + V / 6000` giây.

| `rank` trong log, bắt đầu từ 0 | Thời gian trước gia hạn |
|---|---|
| 0–1 | `C` giới hạn trong 4–13 giây |
| 2–7 | `0,75 × C` giới hạn trong 4–9 giây |
| Từ 8 | `0,5 × C` giới hạn trong 2,5–7 giây |

Khi danh sách cần lấp có ít nhất 40 mảnh và tiến độ đạt khoảng 30%, solver xét gia hạn trong 0,5 giây cuối. Nó ước tính thời gian còn cần từ tốc độ lấp đã đo, nhân 1,15 để dự phòng. Chỉ gia hạn khi ước tính vừa phần thời gian còn lại gồm tối đa 4 giây thêm. Mọi hạn đều bị chặn bởi mốc chung 1A/1B. Tốc độ máy, thứ tự hoàn tất và tìm kiếm native có thể làm thay đổi điểm dù cùng seed.

### Hai thay đổi tiếp theo

- [V5.2](../nesting/solvers/decomposed.py) tách đa giác lõm thành phần lồi và hợp các khoảng cấm. Với hơn 128 cặp phần lồi, solver dùng bao lồi cho cặp đa giác đó. Quá 600.000 khoảng thì bỏ lượt quét. Hai đường tròn dùng công thức trực tiếp. Với tròn và đa giác, solver xấp xỉ đường đệm rồi kiểm tra lại bằng bán kính thật.
- [V5.3](../nesting/solvers/local_insert.py) sao chép bố cục tốt nhất sau 1B, thử chèn một bộ, di chuyển tối đa 8 mảnh cản mỗi lượt và đặt lại chúng. Tối đa 6 lượt trong 4 giây chung. Chỉ thay bố cục khi checker xác nhận. Nếu còn thời gian, native vẫn dựng lại từ đầu.

## Đọc log một ca

Mở `--solver-log FILE` hoặc `attempts/<ID>.json` của benchmark. [Ví dụ một ca tại máy](getting-started.md).

| Trường | Cách đọc |
|---|---|
| `initial_steps` | Từng giai đoạn 1A, 1B và `local` nếu đã thử. `improvements` ghi mục tiêu và giây xác nhận tính từ đầu solver. |
| `trials` của 1B | Xem `target`, `rank`, `piece`, `examined`, `result`, `budget_s` và `seconds`. `extended_at` chỉ xuất hiện khi đã gia hạn. `scan_hits` đếm vị trí tìm thấy, kể cả trên phương án sau đó thất bại. |
| `initial_n` và `best_n` | Số bộ sau 1B và số bộ cuối. Với V5.3, xem thêm `local` để tách phần tăng do chèn trước Sparrow. |
| `attempts` | Từng lần gọi native. So bề rộng thực chiếm với khổ vải trước khi quy nguyên nhân cho checker. |
| `best_elapsed_s` | Thời điểm đầu tiên đạt số bộ cuối theo log. Solver có thể dùng phần còn lại để thử thêm bộ. |
| `outcome` | Lý do kết thúc tìm kiếm. Đọc `status` trong `results.csv` để biết kết quả chấm cuối. Một lần thử thất bại vẫn có thể trả nghiệm dự phòng hợp lệ. |

## Từ hai nhánh V4 đến thứ tự thử chung

`v4.1` chạy hai cách lấp khe V3 song song, giữ bố cục có nhiều bộ nhất qua checker. `v4.2` thêm Sparrow để xếp lại với một bộ mới. `v4.3` chừa tối đa 6 giây mỗi mục tiêu để sửa cục bộ dải còn nhô tối đa 50 mm. Cả ba chạy độc lập, cùng định dạng output và log. Xem [cấu hình thí nghiệm và cách chạy Azure](azure.md).

```sh
uv run --locked --extra sparrow main.py solve dataset/train/set_000822.json --solver v4.3 --num-workers 2 --solver-log runs/example/v43-log.json -o runs/example/v43.json
uv run --locked --extra sparrow main.py check dataset/train/set_000822.json runs/example/v43.json
uv run --locked --extra sparrow main.py monitor demo --suite v4
```

Đổi `--solver` thành `v4.1` hoặc `v4.2` để chạy riêng từng bản. V4.1 chạy được với môi trường cơ bản. Khi có hình tròn, cả ba dừng sau hai nhánh V3.

Cùng lệnh trên hỗ trợ `v4.4` (chia thứ tự thử cho hai worker), `v5.0` (quét thêm khe khi kẹt), `v5.1` (điều chỉnh thời gian), `v5.2` (quét hình lõm và hình tròn) và `v5.3` (xếp lại cục bộ). Để thử tại máy, dùng `bench --split dev-hard` cho 179 ca hoặc `bench --split hard` cho 82 ca khó, kèm `--solver v5.3 --num-workers 2 --jobs 1`. Xem [phương pháp chọn ca](azure.md#pilot-trên-dev-và-ca-khó) và [cách so với V5.0 đã lưu](azure.md#thử-nghiệm-v51-v52-v53).
