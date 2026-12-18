# Đánh giá nội dung giữ lại trước khi dọn bản gốc

**Kết quả ngày 10/12/2026.** Đã đọc 11/11 tài liệu có ở thư mục gốc khi bắt đầu kiểm kê, gồm 6 PDF (38 trang) và 5 Markdown. Sáu tài liệu theo chủ đề trong [mục lục](README.md) bao phủ nội dung cốt lõi của cả 11 nguồn. Tập dữ liệu có README riêng và 1.000 input, được giữ tại chỗ. Đến thời điểm lập báo cáo, cả 11 bản gốc vẫn còn.

**Cách đánh giá.** Với tài liệu chính thức, đơn vị đối chiếu là điều, dòng bảng, trường biểu mẫu và yêu cầu kỹ thuật. Với tài liệu tham khảo, đơn vị là chủ đề, phương pháp, ví dụ, cảnh báo hoặc đầu mối để đọc tiếp. “Đủ theo chủ đề” nghĩa là mỗi nhóm ý đã có nơi tra, không phải tỷ lệ câu chữ được sao chép.

## Đối chiếu từng nguồn

| Nguồn cũ | Nội dung cốt lõi có thể tra trong bản mới | Phần lược hoặc cần giữ bản gốc |
|---|---|---|
| 01 - Hồ sơ đăng ký IT Hackathon.doc.pdf (5 trang) | Bìa, A1/A2/A3/A5, B1–B6 kể cả B5.1/B5.2, trường dữ liệu, ví dụ hướng đề tài, ghi chú màu và chữ ký. [Hồ sơ](ho-so-dang-ky.md) | Đủ trường để chuẩn bị nội dung. Logo, màu, ô trống, kích thước bảng và vị trí ký thuộc mẫu gốc. **Giữ PDF để làm hồ sơ.** |
| 02 - Đề thi IT Hackathon 2026.docx.pdf (5 trang) | Mục tiêu, xếp hạng, điều kiện hợp lệ, checker, dung sai, giới hạn, input/output, ví dụ cho 1 và 2 bộ, cam kết đầu vào, cách dùng dữ liệu, tập train, demo và quy định khi chạy. [Đề và checker](de-thi-va-checker.md) · [Dữ liệu](du-lieu.md) | Ví dụ 2 bộ được rút thành phép dịch x + 400, đủ để dựng lại. Giữ PDF để dẫn nguyên văn và đối chiếu khi checker hoặc mô tả có khác biệt. |
| 03 - Thể lệ IT Hackathon.docx.pdf (16 trang) | 9/9 chương, 36/36 điều. Giữ các căn cứ trong văn bản, ngoại lệ, quyền, nghĩa vụ, thời hạn, hình thức xử lý và đầu mối liên hệ. [Thể lệ](the-le.md) | 31 điều văn xuôi khớp văn bản trích xuất sau chuẩn hóa khoảng trắng và dấu gạch. 5 điều có bảng được dựng lại và so với trang PDF. Lược phần nơi nhận, thể thức ký, đầu/chân trang. Giữ PDF để trích dẫn chính thức. |
| Hackathon-2026.md | Mục tiêu, luật chấm, tập ẩn, danh sách rỗng, khe, vòng chạy offline, cách gán bộ, ba điểm chưa rõ về đỉnh thiếu, đo thời gian và set_id. [Đề và checker](de-thi-va-checker.md) · [Dữ liệu](du-lieu.md) | Đủ theo chủ đề. Gộp các đoạn lặp về xoay, hình học và trường JSON. |
| Quy-tắc-Hình-học.md | Phép quay/dời, trọng tâm và bản khớp, công thức cho tròn–tròn và tròn–đa giác, π, dung sai, số chữ số, trục y và rủi ro tích lũy sai số. [Hình học và checker](de-thi-va-checker.md) | Đủ theo chủ đề. Gộp ví dụ xoay 90° với ví dụ chính thức. |
| Sắp-Xếp-Vải.md | Input, output mẫu, cách nhận diện đỉnh khi xoay, hai khoảng hở, bộ thứ hai, WA và lỗi làm mất test. Các con số mô tả train cũ nằm cạnh số đo thực tế. [Ví dụ JSON](de-thi-va-checker.md) · [Dữ liệu](du-lieu.md) | Đủ theo chủ đề. Lược hình ASCII và các phép tính bị lặp. |
| bai_toan_nesting_tong_quan.md | Tên bài toán, ràng buộc theo bộ, quy về strip packing, các lĩnh vực kết hợp, cuộc thi tương tự, thư viện và bài báo. [Nghiên cứu](nghien-cuu.md) · [Hướng giải](huong-giai.md) | Đủ theo chủ đề. Lược sơ đồ lặp lại bảng và xếp hạng bằng sao. |
| huong_giai_cu_the.md | Cả 7 phần: train, kiến trúc T0–T4, cải tiến, rủi ro, kế hoạch 24 giờ, sản phẩm và danh mục đọc. Giữ cận trên, các mốc dừng và lưu ý các số hiệu năng chưa đo. [Hướng giải](huong-giai.md) · [Dữ liệu](du-lieu.md) · [Nghiên cứu](nghien-cuu.md) | Rút giả mã, gộp hai kế hoạch giờ công và số liệu xấp xỉ. Đối chiếu nhận định về commit với Điều 9 và 32. |
| Giải pháp IT Hackathon 2026.pdf (5 trang) | Cả hai phần hỏi đáp: quy trình giải và thiết kế baseline. Có hai lớp core/harness, 5 giao diện, smoke/dev/bench, cấu hình, log sự kiện, kết quả, so sánh các lần chạy và mốc tích hợp. [Hướng giải](huong-giai.md) | Đủ theo chủ đề. Lược cây thư mục minh họa, bản ghi log mẫu, lời mời hỏi tiếp và nhận định tốc độ chưa có phép đo. |
| Phân tích bài toán 2D Nesting.pdf (3 trang) | Phân loại, hình học, tối ưu, học máy, HPC, CG:SHOP, ESICUP, ROADEF, Opus Incertum, DRL và Φ-functions. [Nghiên cứu](nghien-cuu.md) | Đủ theo chủ đề. Gộp các định nghĩa và tài liệu tham khảo đã xuất hiện ở nguồn khác. |
| Phân tích bài toán IT Hackathon 2026.pdf (4 trang) | Biến thể fixed-container, thuật toán lai, FFT/raster, benchmark, Sparrow/jagua-rs, Polygon Transformer, GeoNest, bài tổng quan và video trong PDF. [Nghiên cứu](nghien-cuu.md) | Đủ theo chủ đề. Giữ các mục nghiên cứu mới làm từ khóa tra cứu. Chưa kiểm chứng các tuyên bố “mới nhất”, “tốt nhất” hoặc phân lớp độ phức tạp chính xác của biến thể này. |

## Kiểm tra các phần dễ mất khi rút gọn

| Phần đã kiểm tra | Kết quả |
|---|---|
| Các bảng trong thể lệ | Đối chiếu với trang 4, 7–8, 11–12 và 14. Giữ 8 mốc lịch, 6 tiêu chí với tổng 100 điểm, 6 loại giải, 4 nhóm dữ liệu A–D và 5 nhóm chế tài. Các đoạn giải thích dưới bảng cũng được giữ. |
| Hồ sơ nộp, thời hạn và ngoại lệ | Điều 9–12 còn quy định repo mới, quyền đọc của BTC, commit, ngoại lệ mã có sẵn, khai báo AI, dữ liệu, tag cuối giờ, README, slide tối đa 12 trang, video tối đa 3 phút, thuyết trình 5 phút và hỏi đáp 3 phút. Điều 13–36 giữ cả an toàn, quyền tác giả, chia sẻ dữ liệu, hạn nhận giải và khiếu nại. |
| Ví dụ chính thức và lưu ý checker | Đã phân tích được hai khối JSON trong bản mới, đối chiếu tọa độ sau phép xoay, số lượng từng loại, khe 40/30 mm, WA làm tròn cho 1 và 2 bộ và cận 515. Giữ các trường hợp nằm trong nhau, lọt hõm, chạm mép, tròn thật, đỉnh thẳng hàng, sai thứ tự và timeout. |
| Dữ liệu dùng để kiểm chứng | Đọc liên tục 1.000 input từ 000000 đến 000999. Tính lại số mảnh/đỉnh, diện tích bộ, cận số bộ, khối lượng ở cận, hộp bao và đường kính quanh trọng tâm. Đã tách rõ giới hạn chính thức, số đo train và giả định để thử nghiệm. |

## Các khác biệt còn mở

- **Số đội và thời gian thi.** Bản PDF cũ ghi khác nhau về số đội và thời lượng thi. Đối chiếu ngày 19/12/2026 với [bản BTC sửa ngày 18/12](https://docs.google.com/document/d/1jIezSsPTNhp5ivj2uzhcDu2BRN-9w39J/preview), Điều 6 và 8 đã thống nhất tối đa 10 đội. Điều 8 bổ sung giờ đóng đăng ký, Điều 9 cho biết BTC sẽ chốt thời gian cộng thêm trước chung kết. Hai mốc nộp ở Điều 8 và 12 vẫn cần phân biệt. Xem [lịch đã cập nhật và lưu ý của đội](the-le.md).
- **CCCD và tài khoản.** S1 có ô cho trưởng nhóm, trong khi Điều 18.3 và nhóm D của Điều 25 mô tả việc thu thông tin chi trả từ người đạt giải. Không tự suy ra rằng các ô này bắt buộc lúc đăng ký.
- **Train.** Đề mô tả 8–40 mảnh, 52–75 đỉnh và đường kính quanh trọng tâm tối đa 583 mm. File thực tế có 9–40 mảnh, 4–96 đỉnh, đường kính tới 603,49 mm theo cách đo đã nêu. Cả mô tả lẫn phép đo được giữ.
- **Tự kiểm.** Ghi chú cũ có chỗ xem khe 0,999999 mm là lỗi chắc chắn. Đề ghi ngưỡng chấp nhận ≥ 1 − ε với ε = 10⁻⁶ mm. Bản mới giữ ngưỡng của đề cùng khuyến nghị chừa biên. Một ghi chú mô tả checker web dùng BigInt/hữu tỉ, trong khi đề mô tả double. Chưa xác minh nội bộ checker web. Giữ cách tính của đề cho đặc tả.
- **Kết quả kỹ thuật.** Mật độ BLF, tốc độ va chạm, lợi ích ghép cặp và chất lượng mô hình là ước lượng hoặc đề xuất của nguồn cũ. Chưa có số đo solver trên tập này. Các đầu mối học thuật cũng chưa được xác minh độc lập.

## Kết quả dọn nguồn sau khi duyệt

Ngày 10/12/2026, sau khi báo cáo được duyệt, đã xóa **5 ghi chú Markdown và 3 PDF phân tích/giải pháp** có tên trong bảng đối chiếu. Các liên kết trong bảng dẫn đến phần nội dung được giữ lại. **3 PDF chính thức của BTC (01, 02, 03)** vẫn ở thư mục gốc để điền mẫu S1 và đối chiếu theo trang.
