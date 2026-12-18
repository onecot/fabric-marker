# Vì sao ba solver thua ở những ca khác nhau?

**Train · 19/12/2026 · Chưa chốt solver.** Cả ba có 1.000/1.000 nghiệm hợp lệ qua checker nội bộ, kể cả khi tiến trình con của Sparrow hết giờ. 535 input có cùng số bộ ở cả ba solver. Trên 465 input còn lại, có 539 lượt thua vì một input có thể có hai solver thua.

[Điểm và các bước của 1.000 input](train.csv) · [539 lượt thua theo diện tích mất thêm](losses.csv) · [Cách chạy Azure](../../azure.md)

## Điểm cuối và khoảng cách với nghiệm tốt nhất đã thấy

Một lượt thua khi solver trả ít bộ hơn số bộ cao nhất trong **ba kết quả trên cùng input**. Tính WA bằng diện tích tấm vải trừ đi diện tích các bộ hoàn chỉnh. Cột cuối cộng phần vải thừa tăng thêm trên các ca thua của riêng solver đó.

| Solver | Tổng bộ | WA (m²) | WA (%) | Giây/ca TB | Ca thua | Thiếu bộ | WA tăng (m²) |
|---|---:|---:|---:|---:|---:|---:|---:|
| py-strip-v3 | 18.442 | 1.851,62 | 20,57 | 19,84 | 44 | 45 | 16,15 |
| hybrid-v3-ee | 18.439 | 1.857,79 | 20,64 | 104,49 | 48 | 48 | 22,31 |
| sparrow-hybrid | 17.979 | 2.020,08 | 22,45 | 106,09 | 447 | 508 | 184,61 |

Chọn sau khi chạy cả ba cho từng input cho tổng 18.487 bộ và 1.835,47 m² WA. Mốc này chỉ dùng để đo khoảng cách. Chưa có một thuật toán đạt điểm đó trong giới hạn 120 giây.

| Cặp đối đầu | Trái thắng | Hòa | Phải thắng |
|---|---:|---:|---:|
| py-strip-v3 / hybrid-v3-ee | 46 | 912 | 42 |
| py-strip-v3 / sparrow-hybrid | 426 | 555 | 19 |
| hybrid-v3-ee / sparrow-hybrid | 411 | 587 | 2 |

## Khoanh vùng từng nhóm thua

Bước 1A tạo các phương án xếp dải. Bước 1B thử xếp lại, ghép dải và lấp khe. Hai Hybrid gọi Sparrow để thử thêm bộ. So theo thứ tự bước, tìm bước đầu tiên mà ít nhất một đối thủ vượt **số bộ cuối cùng** của solver bị xét. Không có đối thủ nào vượt ngay từ 1A trên 539 lượt này.

### py-strip-v3

- **21 ca bị vượt ngay trong 1B, mất 6,05 m² so với kết quả cuối tốt nhất.** Hai bản V3 có cùng số bộ sau 1A trên cả 1.000 ca. Trên 21 ca này, py-strip-v3 dùng ít nhất 25,95 giây cho 1AB, sát mốc 26 giây. Hybrid V3 tập trung vào hai phương án đầu, thay đổi thứ tự tìm, thời gian mỗi lần thử và điều kiện gia hạn. Log chưa ghi từng phương án thất bại nên chưa thể quy kết cho một tham số cụ thể.
- **23 ca chỉ bị vượt khi đối thủ dùng Sparrow, mất 10,10 m².** Cả hai Hybrid vượt ở 16 ca, riêng hybrid-v3-ee vượt ở 5 ca và riêng sparrow-hybrid vượt ở 2 ca. Chỉ 4/23 ca chạm mốc 25,95 giây. Với nhóm này cần kiểm tra việc xếp lại sau khi hết phương án của 1B.
- **Ca duy nhất thiếu hai bộ là set_000678.** Python dừng ở 33. Hybrid V3 đạt 34 sau 1B, sau đó nén được 35 ở giây 97,40. Chỉ thử thêm một bộ sẽ bỏ sót phần còn lại của chênh lệch.

### hybrid-v3-ee

- **46/48 ca bị py-strip-v3 vượt ở 1B.** Hai ca còn lại là set_000108 và set_000822. Sparrow của bản Hybrid cũ tìm được thêm một bộ ở bước nén, lần lượt tại giây 94,38 và 93,09 tính từ đầu solver.
- **Cả 48 ca đều dừng ở kiểm tra chiều dài khi thử thêm một bộ.** 43 dải vượt ngưỡng 6.025 mm nên solver chưa đo chiều dài thực. 5 ca có đo và đều vượt 6.000 mm. Các ID kết thúc bằng 452, 473, 822, 915 và 992 lần lượt vượt 6,92, 6,62, 9,54, 5,90 và 8,76 mm. Không có lượt nào trong 48 lần thử này gọi checker cho bộ tiếp theo. 27 lần trả dải khi chạm giới hạn thời gian nội bộ, 21 lần kết thúc tìm kiếm bình thường.
- **Tách hiệu quả hai giai đoạn trên toàn train.** Sau 1B, Hybrid V3 hơn Python ở 21 ca, bằng 926 và kém 53, tức WA cao hơn 17,76 m². Sparrow giúp 29 ca tăng một bộ, giảm 11,59 m². Trong đó 7 ca từ thua lên hòa, 21 ca từ hòa lên thắng và 1 ca đã thắng còn tăng thêm một bộ. Chênh lệch cuối còn 6,17 m².

### sparrow-hybrid

- **441/447 ca bị vượt ngay ở 1B của ít nhất một bản V3.** 6 ca còn lại chỉ bị vượt sau khi đối thủ gọi Sparrow. Trong 447 ca này, 90 lần Sparrow đã cải thiện bố cục V2 nhưng vẫn thua, 357 lần giữ số bộ ban đầu.
- 375 lượt dừng vì worker cuối hết giờ. 70 lượt có kết quả trả về nhưng chiều dài thực vượt khổ. 2 lượt dùng hết ngân sách sau một lần tăng bộ thành công. Các lần worker hết giờ vẫn có nghiệm dự phòng hợp lệ. Log thiếu chiều dài của lần thử bị ngắt nên không thể kết luận nó gần thành công đến đâu.

## Bốn ca nên mở cạnh nhau

| ID | sparrow-hybrid | py-strip-v3 | hybrid-v3-ee | Điều quan sát được |
|---|---:|---:|---:|---|
| set_000948 | 5 | 6 | 6 | Mức chênh lớn nhất, 1,179 m². Cả hai V3 đạt 6 bộ sau khoảng 2 giây. Hybrid cũ thử ba lần cho bộ thứ 6 rồi hết giờ ở worker cuối. |
| set_000375 | 24 | 25 | 26 | Cả ba có 24 bộ ở 1A. Hybrid V3 đạt 26 ngay ở 1B sau 10,55 giây. Sparrow sau đó thử bộ thứ 27. |
| set_000379 | 6 | 7 | 6 | Python đạt 7 ở giây 7,08. Hybrid V3 trả dải 6.060,74 mm cho mục tiêu 7 và dừng ở bộ lọc chiều dài. |
| set_000822 | 8 | 7 | 7 | Hybrid cũ nén được 8 bộ. Hybrid V3 trả bố cục 8 bộ chiếm ngang 6.009,54 mm. Dịch cả bố cục vẫn thiếu 9,54 mm. |

## Giữ nguyên bố cục có chèn thêm bộ được không?

**159/539 bố cục buộc phải dịch ít nhất một mảnh đã đặt** nếu muốn thêm một bộ. Trong đó có 129 của sparrow-hybrid, 16 của py-strip-v3 và 14 của hybrid-v3-ee. 380 ca còn lại chưa đủ bằng chứng để kết luận.

Trong mỗi bộ, tìm một đĩa tròn nằm trong một mảnh bắt buộc. Dù xoay mảnh theo hướng nào, đĩa vẫn phải lọt vào vùng trống. Với mỗi ô chữ nhật trên vải, khoảng cách từ tâm tới vật cản gần nhất cộng nửa đường chéo cho cận trên của bán kính trống trong ô. Vật cản gồm biên vải và mọi mảnh đang có. Chia nhỏ các ô còn khả năng tốt hơn đến khi hai cận chênh tối đa 1 mm. Bỏ qua khe dao và chừa thêm 0,01 mm để tránh kết luận do sai số. Nếu cận trên vẫn nhỏ hơn bán kính đĩa cần chèn, bố cục hiện tại không thể giữ nguyên.

Ví dụ, ở set_000375, piece6 chứa một đĩa bán kính 77,94 mm. Bố cục Python 25 bộ chỉ có thể chứa đĩa trống bán kính tối đa 38,83 mm. Cần xếp lại nếu muốn đạt 26 bộ. Kết luận này áp dụng cho bố cục đã lưu, không xác định bước nào trong solver gây ra khoảng trống đó.

## Hướng kiểm chứng tiếp theo

1. Đối chiếu 21 ca Python bị vượt ở 1B với 46 ca Hybrid V3 bị vượt ở 1B. Ghi phương án, thứ tự, thời gian và mảnh đầu tiên không đặt được. Giữ nguyên các điều kiện khác khi đổi cách chia thời gian.
2. Trên 23 ca chỉ bị vượt bởi Sparrow, thử bắt đầu từ số bộ của V3 đầy đủ, đồng thời giữ nghiệm đó để trả về khi hết giờ. Tách thời gian khám phá, nén và kiểm tra. Giữ set_000108 và set_000822 để phát hiện hồi quy.
3. Với 43 dải vượt bộ lọc 6.025 mm, đo thêm kích thước thực trước khi loại để biết có bỏ sót nghiệm hay không. Chưa có bằng chứng các dải này xếp vừa. Đánh giá lại trên cả split, vì tập ca thua đã được chọn theo kết quả.

## Đọc dữ liệu và dựng lại

Lượt chạy dùng commit `3591767`, dataset `74dc598`, seed 0, 8 VM, tổng 24 vCPU, 2 vCPU/ca, 120 giây giới hạn tiến trình và 108 giây cho solver. Cùng input chạy trên cùng máy, mỗi lần chỉ có một solver dùng cặp CPU đó. Hai Hybrid dùng 2 worker cho Sparrow. Thời gian tính từ đóng gói đến có báo cáo là 5 giờ 31 phút 17 giây. Một lượt seed 0 chưa đo được độ biến động giữa các lần chạy và cũng chưa kiểm chứng trên test ẩn.

- [train.csv](train.csv) ghi số bộ cuối, WA (mm²), giây chạy, giây đầu tiên đạt kết quả tốt nhất, số bộ sau 1A và 1B, trạng thái nội bộ từng solver.
- [losses.csv](losses.csv) có một dòng cho mỗi cặp ID và solver thua. `first_pass` và `passed_by` chỉ bước vượt và đối thủ. `native_tries` và `native_seconds` chỉ tính các lần thử cho mục tiêu kế tiếp. `stop`, `exit_phase`, `strip_mm` và `span_*_mm` mô tả lần thử cuối, ô trống là thiếu phép đo. `must_move=True` là kết luận hình học bên trên. Tọa độ và bán kính tính bằng mm.

Để dựng lại hai bảng và trang xem ảnh, dùng thư mục batch đã thu về có đủ `merged/`, log và các bố cục gốc. Thay `BATCH` bằng ID lượt chạy. Lệnh chỉ đọc kết quả và chạy checker nội bộ trên các ca có chênh lệch. Công cụ dành cho train toàn đa giác, đủ log và cả ba solver hợp lệ.

```sh
uv run --locked python -m experiments.failures runs/azure/BATCH
```

Mở `runs/azure/BATCH/failures.html` trực tiếp. Lọc theo solver, bước vượt, khả năng chèn và ID. Bấm từng sơ đồ để phóng to. Hai bảng CSV đủ để tra điểm khi không có dữ liệu thô.
