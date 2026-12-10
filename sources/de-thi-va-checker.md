# Đề thi, định dạng JSON và cách checker chấm

Mỗi input mô tả **một bộ sản phẩm**. Xếp được càng nhiều bản sao đầy đủ của bộ đó lên tấm vải 6.000 × 1.500 mm thì diện tích thừa càng nhỏ. Các mảnh của nhiều bộ được xen kẽ. Có thể gán mã bộ sau khi xếp, miễn từng mã có đủ số lượng của mọi loại mảnh.

## Mục tiêu và điều kiện hợp lệ

- Gọi `A_bộ` là tổng diện tích từng loại nhân với số lượng. Với `n` bộ hoàn chỉnh, `WA = L × W − n × A_bộ` (mm²), tỉ lệ sử dụng là `n × A_bộ / (L × W)`. Cận trên theo diện tích là `floor(L × W / A_bộ)`. Khe hở và hình dáng có thể làm cận này không đạt được.
- Xếp hạng kỹ thuật theo tổng WA trên các test, càng nhỏ càng tốt. Hai tổng chênh **dưới 0,01 mm²** được xem là bằng, khi đó xét thời gian chạy. Đề ghi cách đo thời gian sẽ công bố sau. Hội đồng chấm sản phẩm theo thang 100 riêng tại Điều 15–16 của thể lệ.
- Tối đa **2 phút/test**. Lời giải sai hoặc quá giờ nhận `n = 0`, `WA = L × W = 9.000.000 mm²` và vẫn tính vào tổng. Đầu ra rỗng `{"placements":[]}` hợp lệ, tối ưu nếu không bộ nào vừa. Checker trả trạng thái hợp lệ, n, WA, tỉ lệ sử dụng và danh sách lỗi.
- Mỗi mảnh được dời và xoay liên tục từ 0° đến dưới 360°. Giữ nguyên hình dạng, kích thước và chiều của khuôn. Hai mảnh trái/phải đối xứng là hai loại riêng. Tấm vải là hình chữ nhật đóng, mảnh được chạm mép.
- **Khe dao 1 mm** tính theo khoảng cách Euclid nhỏ nhất giữa mọi cặp mảnh, kể cả trong cùng bộ. Chạm nhau, cắt nhau hoặc một mảnh nằm trong phần vật liệu của mảnh khác đều vi phạm. Được đặt vào hõm chữ L, T hay hình sao nếu đủ khe. Mép vải không cần khe dao.

## Dữ liệu vào và ra

| | Hợp đồng |
|---|---|
| Input | JSON có `L`, `W` nguyên (mm) và mảng `pieces`. Mỗi phần tử có `id`, `quantity` và một trong hai trường `vertices` hoặc `radius`. Khe 1 mm cố định nên không có trường riêng. |
| Đa giác | Đơn, diện tích dương, không lỗ, có thể lõm, 3–256 đỉnh theo chiều ngược kim đồng hồ. Tọa độ tối đa 6 chữ số thập phân. Hai đỉnh liên tiếp phân biệt, có thể có ba đỉnh thẳng hàng. |
| Hình tròn | Bán kính nguyên ≥ 1 mm. |
| Giới hạn bộ | Tối đa 30 loại, tổng tối đa 40 mảnh sau khi tính `quantity`. |
| Output | Đối tượng JSON có mảng `placements`. Mỗi bản đặt có `set_id` nguyên, `piece_id` bằng ID loại và `vertices` sau phép biến đổi (đúng số lượng, đúng thứ tự), hoặc `center: [x,y]` cho hình tròn. Không cần góc, bán kính, n hay WA trong output. |

**Ví dụ của đề.** Một bộ gồm hai chữ nhật 60 × 80 và một hình tròn bán kính 50.

```json
{"L":6000,"W":1500,"pieces":[
  {"id":"R1","quantity":2,"vertices":[[0,0],[60,0],[60,80],[0,80]]},
  {"id":"C1","quantity":1,"radius":50}
]}
```

```json
{"placements":[
  {"set_id":1,"piece_id":"R1","vertices":[[0,0],[60,0],[60,80],[0,80]]},
  {"set_id":1,"piece_id":"R1","vertices":[[180,0],[180,60],[100,60],[100,0]]},
  {"set_id":1,"piece_id":"C1","center":[260,50]}
]}
```

R1 thứ hai xoay 90° quanh trọng tâm (30,40) rồi đặt trọng tâm tại (140,30), nên đỉnh gốc (0,0) tới (180,0). Hai khoảng hở liên tiếp là 40 và 30 mm. Muốn dựng ví dụ hai bộ, giữ bộ 1, chép ba mảnh, cộng 400 vào mọi tọa độ x của bản chép và gán `set_id = 2`. Với `A_bộ = 9.600 + 2.500π ≈ 17.454 mm²`, WA lần lượt xấp xỉ 8.982.546 và 8.965.092 mm². Đây là ví dụ định dạng, cận diện tích là 515 bộ.

## Hình học, số thực và các lỗi dễ mất cả test

1. Gốc dưới trái, x sang phải, y lên trên, góc dương ngược chiều kim đồng hồ. Với tâm quay là trọng tâm diện tích G tính bằng công thức dây giày, tọa độ mới là `Q = C + R(θ)(P − G)`. Tương đương `x′ = Tx + x cosθ − y sinθ`, `y′ = Ty + x sinθ + y cosθ`. Tính từ đỉnh gốc cho mỗi phép đặt để tránh tích lũy sai số.
2. Checker tìm phép xoay và dời khớp nhất bằng trung bình các đỉnh và phép quay số phức. Từng đỉnh nộp phải cách đỉnh tương ứng của bản khớp tối đa `ε = 0,000001 mm`. Kiểm tra khe và mép trên **bản khớp**. Đảo thứ tự đỉnh, gộp mất đỉnh thẳng hàng hoặc xuất hình đã nới biên đều có thể làm hỏng test.
3. Đề mô tả số học double IEEE 754, khe đo được ≥ `1 − ε`, biên nằm trong `[−ε,L+ε] × [−ε,W+ε]`. Đề khuyên in ít nhất **9 chữ số thập phân** và để biên an toàn lớn hơn ε. Ghi chú kỹ thuật gợi ý nhắm khe 1,0001 mm, có thể lùi nhẹ khỏi mép và xuất 12 chữ số. Đây là lựa chọn triển khai. Khoảng cách đúng 1 mm và chạm mép đều được đề cho phép.
4. Với hình tròn tâm (cx,cy), dùng `r ≤ cx ≤ L−r` và `r ≤ cy ≤ W−r`. Hai tâm cách nhau ít nhất `r₁+r₂+1`. Giữa tròn và đa giác, tâm phải nằm ngoài đa giác và cách cạnh gần nhất ít nhất `r+1`. Đây là hệ quả hình học trước dung sai. Dùng hình tròn thật khi xác thực. Nếu cần đa giác để tìm kiếm, dùng đa giác ngoại tiếp bảo thủ. Đề không ấn định giá trị riêng cho π, checker tính WA.
5. Có thể dùng SVG, lưới, bitmap, đa giác xấp xỉ hay thư viện hình học để tìm cách xếp. Ở 1 mm/pixel sai số biên có thể lớn hơn khe dao. Khi vẽ SVG nhớ đảo y. Đầu ra nộp là JSON và được kiểm tra bằng hình học vector trên khuôn gốc.
6. Tính bố cục từ input. Đề cấm truy cập mạng khi solver chạy và cấm nhận diện test bằng tên file, mã băm hay kích thước để trả bố cục làm sẵn. Script sinh test và hạt giống không công bố.

**Hai chỗ phải đọc cùng nhau.** Đề có cả câu “thiếu 1 đỉnh coi như bộ đó không tính” và quy tắc một vi phạm làm cả lời giải không hợp lệ. Bản tự kiểm nên loại mọi lời giải thiếu đỉnh trước khi nộp. Đề gọi `set_id` là số nguyên và đếm số giá trị phân biệt. Đánh số 1…n theo ví dụ là quy ước triển khai.

*Nguồn: Đề thi chính thức, trang 1–5. Các lưu ý triển khai và diễn giải ví dụ được hợp nhất từ Hackathon-2026, Quy-tắc-Hình-học và Sắp-Xếp-Vải.* [Checker, SVG và leaderboard theo đề](https://it-hackathon-2026.vercel.app/) · [Đặc điểm tập train](du-lieu.md)
