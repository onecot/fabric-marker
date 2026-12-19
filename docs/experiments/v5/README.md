# V5.1–V5.3 so với V5.0 trên 179 ca

[Thí nghiệm khác](../README.md) · [Cách xếp V5](../../solvers.md) · [Dùng mốc V5.1 tại máy](../../benchmark.md) · [Chạy trên Azure](../../azure.md)

**Chọn V5.1 làm mốc trên dev-hard.** Bản này đạt hoặc đồng hạng nhất ở cả 179 input trong bốn phiên bản V5 đã đo. So với lượt V5.0 đã lưu, V5.1 tăng 11 bộ, giảm 3,405 m² vải thừa (1,06% tổng WA cũ). Cả 11 ca đều thuộc nhóm khó, mỗi ca tăng đúng một bộ. Trên dev, mọi phiên bản cho số bộ giống nhau ở từng ca.

[Điểm và tiến độ 179 ca](scores.csv) · [18 lượt thua trên 13 ca lệch điểm](losses.csv) · [Mốc V4.3, V4.4 và V5.0](pilot.csv) · [Kết quả V5.1 dùng cho CLI](../../../experiments/baselines/v5.1/dev-hard/)

## Bảng điểm

WA tính bằng m², càng thấp càng tốt. Tỷ lệ vải thừa tính theo tổng WA chia tổng diện tích vải, không lấy trung bình các phần trăm. Mỗi ô thắng, hòa, thua nhìn từ phiên bản ở đầu hàng.

| Bản | Dev 100 | Khó 82 | Chung 179 | % WA | Tổng bộ | Thắng / hòa / thua V5.0 |
|---|---:|---:|---:|---:|---:|---:|
| V5.0 đã lưu | 185,317 | 142,601 | 321,665 | 19,97% | 3.807 | — |
| V5.1 | 185,317 | 139,196 | **318,260** | **19,76%** | **3.818** | **11 / 168 / 0** |
| V5.2 | 185,317 | 139,686 | 318,750 | 19,79% | 3.816 | 10 / 168 / 1 |
| V5.3 | 185,317 | 140,373 | 319,437 | 19,83% | 3.813 | 8 / 169 / 2 |

Ba ca 475, 599 và 822 thuộc cả dev lẫn nhóm khó. Tổng chung tính mỗi ca đúng một lần. Nhóm khó được chọn có chủ đích theo lịch sử, nên mức giảm 2,39% WA trên nhóm này chưa đại diện cho toàn train. Lượt này chỉ dùng dev và ca khó.

| So sánh cùng lượt | Thắng | Hòa | Thua | Chênh WA |
|---|---:|---:|---:|---:|
| V5.1 so với V5.2 | 2 | 177 | 0 | −0,490 m² |
| V5.1 so với V5.3 | 5 | 174 | 0 | −1,177 m² |
| V5.2 so với V5.3 | 3 | 176 | 0 | −0,687 m² |

## Ví dụ set_000747

Cùng một tấm 6.000 × 1.500 mm, cùng loại mảnh và số lượng mỗi bộ. Hai sơ đồ lấy từ JSON đã lưu, được chấm lại và đối chiếu với CSV. Các mảnh cùng loại có cùng màu giữa hai hình. Nền sáng là phần vải thừa.

**V5.0 · 12 bộ · WA 2,283 m² (25,36%)**

![Bố cục V5.0 trên set_000747, 12 bộ](747-v5.0.svg)

**V5.1 · 13 bộ · WA 1,723 m² (19,14%)**

![Bố cục V5.1 trên set_000747, 13 bộ](747-v5.1.svg)

## Thay đổi nào giúp xếp thêm bộ?

**V5.1 chia thời gian theo lượng việc và tốc độ lấp khe.** Trong 11 ca thắng V5.0, 9 ca đã vượt số bộ cuối của V5.0 ngay sau 1B. Hai ca còn lại, 221 và 421, tăng trong Sparrow. Không thể quy hai ca này cho cách chia thời gian 1B chỉ từ một lượt chạy.

- Ở `set_000747`, phương án có `rank=9` của V5.0 bị ngắt sau 2,79 giây ở mảnh 127/241. V5.1 hoàn thành phương án sau 4,28 giây và tăng từ 12 lên 13 bộ, tiết kiệm 0,560 m².
- Ở `set_000749`, V5.0 dừng sau 8 giây ở mảnh 309/529. V5.1 hoàn thành 529/529 sau khoảng 13 giây cho phương án đó và đạt 35 bộ thay vì 34. V5.3 dừng ở 528/529 ngay trong 1B, trước bước xếp lại.

**V5.2 quét khe bằng cách chia đa giác lõm thành các phần lồi.** So với V5.1, V5.2 mất một bộ ở mỗi ca 041 và 130. Tại 041, phương án đạt 26 bộ của V5.1 cần 9,62 giây. Cùng phương án ở V5.2 chỉ chạy được 6,39 giây trước khi chạm hạn. Tại 130, một phương án của V5.2 hết giờ ở 624/629. Các log xác nhận hết giờ nhưng chưa tách riêng toàn bộ chi phí tính vùng cấm. Tập này không đại diện cho các ca hình tròn. Hình tròn và đa giác 256 đỉnh được kiểm tra cục bộ.

**V5.3 thử xếp lại một vùng từ bố cục hiện tại trước Sparrow.** Bước này dùng tổng cộng 579,73 giây trên 179 ca, trung bình 3,24 giây/ca, trong ngân sách sẵn có. Hai lần xếp lại tăng bộ đều giúp đạt nghiệm sớm hơn. Ca 338 đạt 23 bộ sau 10,6 giây so với 48,1 giây ở V5.1. Ca 757 đạt 17 bộ sau 15,8 giây so với 91,5 giây. Khi hết giờ, V5.1 đạt cùng số bộ ở cả hai. Hai trong ba ca V5.3 thua V5.2 đã tụt ngay ở 1B, nên chưa thể quy mọi ca thua cho bước xếp lại.

## Thời gian và các ca còn yếu

| Bản | Chạy trung bình | Đạt số bộ cuối, trung vị | Đạt số bộ cuối, p95 | Checker cuối, trung vị |
|---|---:|---:|---:|---:|
| V5.0 | 104,43 s | 5,12 s | 90,59 s | 54,3 ms |
| V5.1 | 104,48 s | 5,44 s | 91,54 s | 54,3 ms |
| V5.2 | 104,46 s | 5,62 s | 91,98 s | 54,9 ms |
| V5.3 | 104,53 s | 5,36 s | 89,88 s | 54,8 ms |

Ở giây 60, V5.1 còn 324,324 m² WA. Khi kết thúc còn 318,260 m². Giữ đủ ngân sách có lợi cho các ca tìm ra bộ cuối muộn.

Trong bốn ca V5.0 từng thua V4.3, V5.1 bắt kịp ở 421 và 749. Hai ca còn lại đáng ưu tiên nếu tiếp tục nghiên cứu.

- `set_000475` vẫn đạt 31 bộ, trong khi V4.3 đạt 32 bộ. Phương án từng hết giờ ở mảnh 95 nay đi đến mảnh 99 nhưng không tìm được vị trí. Nên xem lại thứ tự xếp và cách nén của phương án đó.
- `set_000295` đạt 30 bộ, trong khi V4.3 đạt 31 bộ. Bố cục thử 31 bộ chiếm 6.003,09 mm, vượt khổ 3,09 mm. Nên kiểm tra khả năng dịch hoặc xoay cụm mảnh sát biên.

## Điều kiện đo

Ngày 19/12/2026. Tập [dev-hard](../../../experiments/splits/dev-hard.txt) gồm 179 tấm, tổng diện tích 1.611 m². Trong [cấu hình mốc](../../../experiments/baselines/v5.1/dev-hard/run.json), Python 3.14.6 chạy trên Linux x86_64 với spyrrow 0.10.0. Mã được đóng gói từ thư mục làm việc có thay đổi trên commit `8b31186`. Trường `project_dirty` là `true`. Phiên bản solver đã lưu trong [commit 9d97727](https://github.com/onecot/irregular-nesting-2d/commit/9d97727). Đối chiếu `code_sha256` khi tái lập. Các tệp solver và checker khớp lượt chạy, hai tệp phân tích `comparison.py` và `failures.py` đã được cập nhật sau lúc đóng gói.

Lượt mới `nest-e383b66f8b20`, mốc `nest-7c46db04a97a`. Hai lượt khớp nội dung và thứ tự 179 input, phân máy, Python, thư viện, seed 0, 2 worker/ca, 108 giây cho solver và 120 giây cho tiến trình. Mỗi lượt dùng 8 VM, tổng 24 vCPU và 12 phần song song. Từ lúc đóng gói lượt mới đến lúc xuất báo cáo mất 1 giờ 22 phút 45 giây.

Đã xác minh checksum 8 gói mới và chấm lại 537 nghiệm mới cùng 179 nghiệm đã lưu bằng checker nội bộ. Tất cả hợp lệ, không lỗi hoặc timeout. Mốc V5.0 đến từ lần chạy trước. Khác biệt tải máy và tìm kiếm Sparrow vẫn có thể làm điểm thay đổi. Kết quả không chứng minh V5.1 sẽ luôn thắng trên dữ liệu khác hay khi chạy lại.

## Dùng lại số liệu

- [scores.csv](scores.csv) có một dòng cho mỗi ID. `dev` và `hard` là cờ thành viên. Các cột `delta_n`, `delta_wa_m2` lấy bản đang đọc trừ V5.0. `t_s` là thời gian tiến trình giải, `best_s` là thời điểm đạt số bộ cuối, `checker_s` là lần kiểm tra cuối. Dùng cột `n_1a`, `n_1b` và `n_local` để biết bộ mới xuất hiện ở bước nào. Khi không có bước cục bộ, `n_local` giữ giá trị sau 1B.
- [losses.csv](losses.csv) có một dòng cho mỗi solver đạt ít bộ hơn mức cao nhất trên cùng input. Một ID có thể xuất hiện nhiều lần. `first_pass` đánh dấu bước mà một bản khác vượt số bộ cuối của bản thua. `stop` ghi dấu hiệu ở lần thử cuối. Các dấu hiệu này chỉ giúp chọn ca để phân tích.
- [pilot.csv](pilot.csv) giữ điểm ba bản ở lượt trước. Ghép theo `id`. Dùng `v4.3` cho kết quả chạy lại trong pilot và `historical_v43` cho kết quả trên train trước đó.
- Để so solver mới trên cùng tập, dùng `--split dev-hard --compare experiments/baselines/v5.1/dev-hard`. [Hướng dẫn chạy và dựng báo cáo](../../benchmark.md#đối-chiếu-với-mốc-v51) có lệnh hoàn chỉnh.
- Nếu có cả hai thư mục Azure tại máy, báo cáo so sánh và ảnh của 13 ca khác điểm nằm trong `runs/azure/nest-e383b66f8b20/` dưới tên `vs-v5.0.html` và `reference-failures.html`. Xem [cách dựng lại từ hai lượt](../../azure.md#dùng-lại-máy-và-đối-chiếu-một-lần-chạy-trước). Git chỉ lưu bảng số liệu và hai ảnh minh họa trên trang này.
