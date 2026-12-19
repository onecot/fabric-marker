# 2D nesting · IT Hackathon 2026

Đội nghiên cứu cách xếp nhiều **bộ rập hoàn chỉnh** nhất trên một tấm vải. Mỗi bộ gồm đúng số lượng từng loại mảnh. Mảnh được xoay và dịch chuyển, phải nằm trong khổ vải và cách nhau ít nhất 1 mm. Đội so sánh các thuật toán bằng tổng diện tích vải thừa (WA), càng thấp càng tốt.

## Kết quả hiện tại

**V5.1 là mốc nghiên cứu trên 179 ca dev và ca khó.** Solver xếp mảnh theo dải, điều chỉnh thời gian lấp khe theo độ phức tạp của từng phương án, rồi dùng Sparrow để thử thêm từng bộ trên các ca chỉ có đa giác.

| Số bộ | Vải thừa | Qua checker nội bộ | Thắng / hòa / thua V5.0 |
|---:|---:|---:|---:|
| 3.818 | 318,260 m² (19,76%) | 179/179 | 11 / 168 / 0 |

Cả 11 ca cải thiện thuộc nhóm khó. Trên 100 ca dev, bốn bản V5 hòa từng ca. V5.1 chưa chạy toàn bộ 1.000 ca train. [Xem bố cục, số liệu và giới hạn của thử nghiệm](docs/experiments/v5/README.md).

## Cách dự án hoạt động

`main.py` nhận input JSON và gọi solver trong [nesting/solvers](nesting/solvers/). Solver trả về vị trí và góc xoay. Chương trình dựng lại tọa độ từ khuôn gốc, ghi JSON rồi cho phép kiểm tra độc lập và vẽ SVG. [Bộ công cụ thí nghiệm](experiments/) chạy nhiều ca, lưu tiến độ, ghép kết quả và tạo báo cáo HTML mở offline.

## Tài liệu

| Bạn muốn làm gì? | Bắt đầu ở đâu? |
|---|---|
| Chạy thử từ một checkout mới | [Cài Python 3.14 với uv, giải, kiểm tra và vẽ một ca](docs/getting-started.md) |
| Hiểu V5.1 và các biến thể | [Các bước xếp mảnh, ngân sách và giới hạn](docs/solvers.md) |
| Chạy và so điểm trên máy | [Benchmark, monitor, tiếp tục lượt dở và đọc báo cáo](docs/benchmark.md) |
| Chạy trên Azure | [Chia việc, dùng lại VM, thu kết quả và dọn tài nguyên](docs/azure.md) |
| Xem đội đã thử gì | [Lịch sử thí nghiệm và dữ liệu đối chiếu](docs/experiments/README.md) |
| Phát triển solver | [Kiến trúc, định dạng JSON, checker và kiểm thử](docs/development.md) |
| Tra cứu cuộc thi | [Đề bài, thể lệ, hồ sơ và tài liệu nghiên cứu](sources/README.md) |

Repo phục vụ nghiên cứu. Khi dùng mã có sẵn trong bài thi, xem [Điều 9–10 về mã viết trước, thư viện và khai báo AI](sources/the-le.md).
