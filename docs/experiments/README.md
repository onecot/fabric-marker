# Lịch sử thí nghiệm

[Trang chính](../../README.md) · [Các thuật toán](../solvers.md) · [Chạy lại và so điểm](../benchmark.md) · [Azure](../azure.md)

**Mốc mới nhất là [V5.1 trên dev-hard](v5/README.md).** Khi đối chiếu lịch sử, chỉ so trực tiếp những lượt có cùng input và cùng cách chấm. Mỗi bảng bên dưới có phạm vi riêng. Mọi kết quả hợp lệ đều do checker nội bộ xác nhận.

| Giai đoạn | Câu hỏi đã thử | Dữ liệu |
|---|---|---|
| Shelf, BLF | Xếp hộp bao và lấp các khoảng trống đầu tiên được bao nhiêu bộ? | [Mốc Shelf trên smoke, dev, train](../../experiments/baselines/shelf/README.md) |
| Sparrow, V2 và Hybrid | Xếp từ đầu, thử thêm từng bộ, dừng sớm hoặc khởi tạo bằng dải có giúp cải thiện? | [Lệnh và bảng theo thời gian](../solver-history.md), [12 lượt dev ngày 13/12](2026-12-13/README.md) |
| Hybrid và V3 | Mỗi cách xếp mất bộ ở những ca nào? | [539 lượt thua của ba solver trên train](2026-12-19/README.md) |
| V4.1–V4.3 | Hai nhánh lấp khe, Sparrow và sửa dải vượt khổ đóng góp bao nhiêu? | [Kết quả 1.000 ca](train-v4.csv), [15 cặp solver](pairs-v4.csv) |
| V4.4 và V5.0 | Chia thứ tự thử và quét khe có giúp trên nhóm khó? | [179 ca pilot](v5/pilot.csv) |
| V5.1–V5.3 | Cấp thêm thời gian theo tiến độ, quét hõm và chèn cục bộ có tăng số bộ? | [Báo cáo kèm bố cục](v5/README.md), [CSV bốn bản](v5/scores.csv) |

## Toàn bộ train · 1.000 ca

Hai lượt Azure `nest-b089234fccb5` và `nest-861eb3f19093` cùng danh sách, seed 0, 120 giây/ca, ngân sách solver 108 giây. Có 6.000 nghiệm hợp lệ. Lượt chạy khác thời điểm. Cột cuối đếm các input mà ít nhất một trong năm solver khác xếp được nhiều bộ hơn.

| Solver | Tổng WA (m²) | Tổng bộ | Số ca dưới mức tốt nhất đã thấy |
|---|---:|---:|---:|
| V4.3 | 1.850,583 | 18.437 | 53 |
| V4.2 | 1.851,462 | 18.435 | 55 |
| Py-strip V3 | 1.851,620 | 18.442 | 48 |
| Hybrid V3 EE | 1.857,787 | 18.439 | 52 |
| V4.1 | 1.859,830 | 18.415 | 74 |
| Sparrow Hybrid | 2.020,081 | 17.979 | 450 |

V4.3 có tổng WA thấp nhất dù Py-strip V3 có nhiều bộ hơn. Mỗi bộ có diện tích khác nhau theo input. Khi gặp Py-strip V3, V4.3 thắng 27, hòa 941 và thua 32 ca, vẫn tiết kiệm ròng 1,037 m². Nếu chọn kết quả tốt nhất từng ca **sau khi biết điểm cả sáu bản**, tổng WA là 1.834,476 m². Con số này chỉ dùng để đo khoảng cách tới các nghiệm đã biết.

Trong [bảng train](train-v4.csv), các cột tên solver là số bộ đo trên Azure. `azure_best` là mức cao nhất của sáu bản. Các cột `replay_n`, `extra_trial_n` và `local_checked_n` là thử nghiệm bổ sung cục bộ, không tham gia bảng trên. Các cột `left` và `right` trong [bảng cặp](pairs-v4.csv) xác định thứ tự tính thắng, hòa, thua và `ΔWA = WA trái − WA phải`.

## Từ 1.000 ca xuống 179 ca

Để kiểm tra nhanh một thay đổi, đội lấy 100 ca dev và [82 ca khó đã chọn theo lịch sử](../azure.md#pilot-trên-dev-và-ca-khó). Ba ca cùng xuất hiện ở hai nhóm. Lượt `nest-7c46db04a97a` chạy lại V4.3 cùng V4.4 và V5.0, mỗi bản trên 179 input khác nhau.

| Solver | WA dev (m²) | WA hard (m²) | WA trên hợp hai nhóm (m²) | Tổng bộ |
|---|---:|---:|---:|---:|
| V4.3 | 185,314 | 149,517 | 328,810 | 3.784 |
| V4.4 | 185,317 | 143,283 | 322,347 | 3.806 |
| V5.0 | 185,317 | 142,601 | 321,665 | 3.807 |

V4.4 cải thiện chủ yếu nhờ đổi thứ tự và chia việc ở 1B. V5.0 thắng thêm đúng một ca so với V4.4, `set_000893` từ 10 lên 11 bộ. So với V4.3 chạy lại, V5.0 thắng 27, hòa 148, thua 4. Hai trong bốn ca thua có phương án 1B hết giờ giữa chừng. Quan sát này dẫn đến [thử nghiệm ngân sách thích ứng của V5.1](v5/README.md).

Ngay cả V4.3 chạy lại cũng thay đổi số bộ trên 11/179 ca so với lượt train. Cần lặp lại các ca nhạy với thời gian nếu muốn tách tác động của thuật toán khỏi tải máy. V5 chưa có kết quả trên toàn train.

## Những câu hỏi còn mở

1. Mức tăng của V5.1 có lặp lại ở 11 ca thắng và hai ca còn thua V4.3 là `set_000475` và `set_000295` khi giữ nguyên seed và điều kiện đo?
2. V5.2 xử lý hình tròn và hõm, V5.3 có thể tăng bộ sớm. Lợi ích trên dữ liệu nhiều hình tròn, nhiều đỉnh hoặc đa giác lõm sâu có bù được thời gian bổ sung?
3. Trước khi đánh giá toàn train, chạy lại [smoke và các test hình học](../development.md#kiểm-thử-trước-khi-chia-sẻ), kiểm tra lỗi, timeout và thời gian đạt số bộ cuối.
