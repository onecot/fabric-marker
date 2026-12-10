# Hướng giải và kế hoạch triển khai

Đây là thiết kế đề xuất trong các tài liệu kỹ thuật. Folder nguồn chưa có solver hay kết quả benchmark. Để chuẩn bị trước cuộc thi, dùng phần kiến trúc, ý tưởng và phân công. Việc dựng repo, viết mã, dùng mã có sẵn và khai báo AI tuân theo [Điều 9–10](the-le.md).

## Từ số bộ đến một bố cục hợp lệ

Với `n` bộ cho trước, thử xếp mọi mảnh trên dải rộng 1.500 mm và tìm chiều dài dùng ít nhất. Nếu chiều dài ≤ 6.000 mm và checker chấp nhận, đã tìm được nghiệm cho n. Một lần heuristic thất bại chưa chứng minh n bất khả thi. Với cùng input, thêm được một bộ giảm WA đúng bằng diện tích bộ. Nén chặt hơn nhưng giữ nguyên n thì WA vẫn như cũ.

| Bước | Cách làm và lưu ý |
|---|---|
| T0. Chuẩn bị hình | Giữ riêng khuôn gốc và hình làm việc. Dời tâm về trọng tâm. Nới mỗi mảnh 0,5 + δ mm bằng offset bo tròn (gợi ý δ từ 10⁻⁴ đến 10⁻³ mm). Bù sai số xấp xỉ cung khi dùng Clipper2. Chỉ dùng hình nới để kiểm tra giữa các mảnh. Kiểm tra mép vải trên hình gốc. Gộp đỉnh thẳng hàng trong bản làm việc. Nếu lấp hõm nhỏ để giảm đỉnh, kiểm tra hình đơn và bao chứa hình ban đầu. Giữ primitive hình tròn, bán kính làm việc r + d. |
| T1. Lọc va chạm | Dùng lưới ô 100–150 mm, quadtree hoặc BVH để tìm hàng xóm. Lọc bằng hộp bao, kiểm tra cạnh cắt cạnh và điểm nằm trong đa giác theo cả hai chiều. Không bỏ sót trường hợp nằm trọn bên trong. Với tròn dùng tâm–tâm, tâm–cạnh và kiểm tra tâm nằm trong đa giác. Lưu sẵn đỉnh đã xoay và hộp bao theo loại mảnh, góc. |
| T2. Tạo nghiệm nền | Bắt đầu thử quanh 0,85 lần cận diện tích. Xếp xen kẽ các bộ theo diện tích giảm dần bằng Bottom-Left Fill (BLF), ưu tiên trái rồi thấp. Thử các góc 0°, 90°, 180°, 270°, góc hộp bao diện tích nhỏ nhất bằng rotating calipers và góc căn cạnh dài. Raster bảo thủ 1–2 mm/ô cho phép nhảy qua vật cản. Phương án khác là lấy mẫu vị trí rồi dịch trái/xuống và tinh chỉnh bằng vector. Chạy nhiều thứ tự, bộ góc, tiêu chí đặt hoặc seed. Điều chỉnh n theo nghiệm tìm được. |
| T3. Thử thêm một bộ | Giữ nghiệm n riêng, thêm bộ n+1 vào một bản làm việc. Cho phép chồng lấn tạm thời, tối thiểu hóa tổng độ chồng lấn có trọng số và phạt vượt biên. Có thể dùng 10–30 đường tròn nội tiếp mỗi mảnh để ước lượng độ ăn sâu. Thử dời, xoay liên tục và tinh chỉnh tọa độ với bước giảm dần. Guided Local Search (GLS) tăng trọng số cho cặp hay mắc kẹt. Chỉ ghi nhận n+1 sau khi xác nhận bằng hình học gốc. Nhiều luồng có thể thử seed khác nhau. |
| T4. Xác thực và xuất | Tính tọa độ từ đỉnh gốc, có thể dùng long double. Kiểm tra độc lập hình, khe, mép và đủ số lượng theo bộ. Các ghi chú đề xuất ngưỡng nội bộ 1+10⁻⁵ hoặc 1,0001 mm, lùi biên cỡ 10⁻⁷ mm và in ≥12 chữ số thập phân. Nếu lỗi, dùng lại nghiệm tốt đã kiểm tra, hoặc gỡ nguyên bộ liên quan rồi kiểm tra lại toàn bộ. Giữ đúng thứ tự đỉnh và xuất JSON. Đối chiếu với checker của BTC khi phát triển. |

Một số ước lượng trong nguồn gồm giảm từ khoảng 90 xuống 30–50 đỉnh bằng cách lấp hõm có diện tích nhỏ (ví dụ 5–20 mm²), mục tiêu 10⁵–10⁶ kiểm tra/giây/nhân và mật độ 80–85% cho BLF. Đây là giả thuyết để đo. Với cận trung vị 21, một bộ tương ứng khoảng 1/21 diện tích theo cận, nên cải thiện vài phần trăm có thể vẫn chưa tăng n.

**Ngân sách chạy thử.** Trong 0–5 s lưu nghiệm hợp lệ đầu tiên, kể cả phương án dự phòng. Từ 5–20 s thử nhiều lần BLF, 20–100 s tìm n+1. Dừng khi chạm cận hoặc 15–20 s không tiến triển. Mốc cắt tìm kiếm khoảng 110 s để còn kiểm tra, xuất và dự phòng máy chấm chậm. Giới hạn chính thức là 120 s cho toàn bộ test.

## Các cải tiến để thử độc lập

- **Ghép cặp.** Với thân trái/phải hoặc loại xuất hiện hai lần, thử vị trí tương đối và xoay 180° để giảm hộp bao hay bao lồi. Xếp cụm như một mảnh trong BLF, tách lại ở T3. Không phản chiếu khuôn.
- **Lặp khối.** Tối ưu khối 1–3 bộ trên dải, lặp dọc tấm rồi lấp đoạn dư. Thử vectơ dịch để hai biên răng cưa lồng nhau, xác thực khe giữa hai khối. So kết quả với cách xếp trộn toàn tấm.
- **Căn cạnh và xếp lại một vùng.** Thử góc bằng góc cạnh hàng xóm trừ góc cạnh mảnh, cộng 180° khi cần. Nếu thiếu chỗ cho bộ cuối, giải phóng một cửa sổ trên tấm, đặt các mảnh lớn trước rồi lấp bằng mảnh nhỏ (*ruin and recreate*).
- **ML chọn cách xếp.** Dùng đặc trưng hình học như độ lõm, tỉ lệ hộp bao, phân bố diện tích và cận số bộ để chọn BLF, ghép cặp hay lặp khối, dự đoán n ban đầu hoặc tập góc. Có thể dùng gradient boosting, Optuna/irace để chỉnh tham số offline, giữ phương án mặc định nếu mô hình chọn kém. Tránh nhận diện danh tính test hay lưu sẵn bố cục.
- **Tối ưu liên tục.** Separation/compaction bằng lực đẩy, L-BFGS hoặc mô hình Φ-functions là các hướng thay thế. Chi phí tăng nhanh khi phải xử lý hàng trăm mảnh. [Công trình và bộ đối chuẩn](nghien-cuu.md)

## Kiến trúc đề xuất và thử nghiệm

**Lõi C++17/20 hoặc Rust** đọc `--input`, `--output`, `--config`, `--event-log`. Phần Python điều phối chạy lô, tự chấm, so sánh và vẽ SVG. Có thể dùng Clipper2 và nlohmann/json hoặc serde. Năm giao diện trong bản thiết kế gồm:

1. **Shape** biểu diễn Polygon/Circle với `raw_verts` và `work_verts` riêng. Trạng thái đặt chỉ cần loại mảnh, cx, cy, θ.
2. **CollisionEngine** cung cấp `collides` và `overlap_cost`, cho phép thay phần lưới, quadtree hay ước lượng độ chồng lấn.
3. **Preprocessor** chuyển input sang hình làm việc, bật/tắt từng bước qua config.
4. **IStrategy** nhận bài toán và ngân sách thời gian, gọi `on_better` khi có ứng viên. BLF, tile, GLS và portfolio dùng chung hợp đồng.
5. **SafeExporter** dựng lại từ khuôn gốc và kiểm tra trước mỗi lần lưu nghiệm tốt và khi hết giờ.

| Tập thử đề xuất | Mục đích |
|---|---|
| Smoke, 10 file | 6 input train nhỏ và 4 ca tự sinh bao phủ tròn, lõm lồng nhau, 256 đỉnh, thẳng hàng và mảnh quá dài. Mục tiêu kiểm tra nhanh dưới 15 s theo cấu hình smoke. |
| Dev, 50–100 file cố định | Lấy mẫu phân tầng theo cận n thấp, trung vị và cao. So mọi thay đổi với cùng baseline, ghi số ca hợp lệ, tổng WA, n/cận và thời gian. |
| Bench | 200 file hoặc toàn bộ train ở các mốc lớn. Có thể đối chiếu thêm ESICUP Shirts/Trousers với cùng điều kiện hình học. |

Mỗi lần chạy giữ ID thí nghiệm, thời điểm, Git hash, cấu hình và seed. `events/<file_id>.jsonl` ghi thời gian, pha, n, WA và tỉ lệ dùng vải mỗi khi đổi pha/cải thiện. `results.csv` lưu file_id, valid, error_type, n, n_ub, ratio_n_ub, wa, time_s, best_found_s. So số ca thắng/hòa/thua, Δ tổng WA, thời gian và số ca sai. Xuất SVG cho mọi ca sai và 5 ca có n/cận thấp nhất. Nhật ký này cũng cấp dữ liệu cho demo.

## Phân công và mốc trong ngày thi

| Giờ từ lúc bắt đầu | Kết quả kỳ vọng của nhóm |
|---|---|
| 0–3 | I/O cho đa giác và tròn, checker độc lập, vẽ SVG, bộ smoke/dev. Đối chiếu nghiệm rỗng và một bộ với checker web. |
| 3–6, chậm nhất giờ 8 | BLF đơn luồng, offset, kiểm tra va chạm và ghi log. Có điểm nền trên dev, nhắm nộp nghiệm hợp lệ đầu tiên trước giờ 8. Đây là mốc nội bộ. |
| 6–13 | Chạy nhiều điểm khởi đầu, ghép cặp, lặp khối và cải thiện tốc độ. Chỉ nhận thay đổi có số đo trên cùng tập dev. |
| 12–19 | GLS cho bộ kế tiếp, căn cạnh, kiểm tra timeout trên ca lớn và hình tròn. |
| 19–24 | Chỉnh tham số, thử bộ chọn ML có dự phòng, đóng băng phiên bản, chốt tag và hồ sơ, chuẩn bị demo, slide và khai báo AI. |

Gợi ý phân vai cho 3–4 người: hình học và xác thực, thuật toán xếp, dữ liệu và thực nghiệm, sản phẩm và trình bày. Đội 3 người có thể kiêm nhiệm. Điều 6 cho phép đội **3–5 người**. [Thể lệ và lịch có các mốc chưa thống nhất](the-le.md)

**Demo và giá trị ứng dụng.** Tải rập, xem sơ đồ và tiến trình tăng n, so sánh trước/sau, xuất JSON và tùy chọn SVG/DXF cho người dùng. Ước tính giá trị tiết kiệm bằng mức tăng tỉ lệ dùng vải × diện tích vải sử dụng hằng năm × đơn giá. Dùng số liệu có nguồn khi trình bày. Có thể mở rộng sang vải tồn, nhiều khổ, canh sợi, sọc, da, gỗ hoặc kim loại tấm. Ghi rõ phần tự làm, phần AI, giấy phép và phương án dự phòng.

*Nguồn: huong_giai_cu_the.md, phần 1–7 và Giải pháp IT Hackathon 2026, trang 1–5. Các tên giao diện, tập thử và con số hiệu năng là đề xuất, chưa có hiện thực tương ứng trong folder.*
