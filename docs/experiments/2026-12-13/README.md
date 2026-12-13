# Tổng kết thí nghiệm 2D nesting và hướng nghiên cứu sau Hybrid

**13/12/2026 · Quyết định đề xuất:** Giữ Hybrid làm mốc so sánh. Đo lại sau khi sửa bộ lọc chiều dài, sau đó ưu tiên thử ghép cụm nhiều loại mảnh và xếp lại từng vùng trên tấm vải cố định.

Trên 100 ca dev, Hybrid xếp được **1.817 bộ**, thừa **195,494 m²** trên 900 m² vải (**21,72% WA**). Tổng WA giảm **47,28%** so với Shelf. Điểm này được đo **trước khi sửa bộ lọc chiều dài dải**. Các lần chạy lại riêng lẻ sau đó được ghi riêng ở mục 3.

[Tổng hợp 12 lượt](tong-hop.csv) · [Chi tiết từng ca](dev-100.csv) · [Danh sách dev](../../../experiments/splits/dev.txt) · [Cách chấm điểm](../../../sources/de-thi-va-checker.md)

## 1. Từ Shelf đến Hybrid

Mỗi ca dùng tấm vải 6.000 × 1.500 mm. Thêm một bộ hoàn chỉnh làm WA giảm đúng bằng diện tích một bộ trên input đó. Xếp hạng theo tổng WA, càng thấp càng tốt. Tổng số bộ giúp giải thích kết quả vì diện tích mỗi bộ khác nhau giữa các ca.

Bảng dưới lấy 10 lượt seed 0. Cả 10 lượt đều có 100/100 đầu ra hợp lệ theo checker nội bộ. Hai lượt Auto seed 1 nằm trong [bảng tổng hợp](tong-hop.csv). Cấu hình 4 × 2 nghĩa là chạy 4 ca song song, mỗi ca dùng 2 worker Sparrow. Giới hạn 120 giây/ca, ngân sách solver 108 giây. V2 dùng script đo thời gian riêng. Các lượt khác cấu hình chỉ cho thấy tiến trình chung.

| Solver | Cấu hình | Tổng bộ | WA (m²) | WA (%) |
|---|---|---:|---:|---:|
| Shelf | Mốc lưu trữ | 1.374 | 370,797 | 41,20 |
| BLF | 8 jobs | 1.447 | 339,294 | 37,70 |
| BLF + Sparrow thử thêm một bộ | 8 × 1 | 1.547 | 293,018 | 32,56 |
| Auto tăng từng bộ | 8 × 1 | 1.743 | 222,647 | 24,74 |
| Chặt nhị phân | 8 × 1 | 1.744 | 222,391 | 24,71 |
| Auto | 4 × 1 | 1.752 | 218,334 | 24,26 |
| V2 riêng | 10 jobs | 1.773 | 213,685 | 23,74 |
| Auto | 4 × 2 | 1.787 | 205,348 | 22,82 |
| Auto Early Exit | 4 × 2 | 1.808 | 198,700 | 22,08 |
| **Hybrid** | **4 × 2** | **1.817** | **195,494** | **21,72** |

Trong CSV, `auto4-w2-s1` là Auto với 4 jobs, 2 worker và seed 1. Các cột `hybrid_wins`, `ties` và `hybrid_losses` tính theo góc nhìn của Hybrid. Mỗi lượt chạy đủ 100 ca được tính riêng. Các solver thử nghiệm được mô tả theo phiên bản lúc đo, nên tên trong bảng có thể chưa có trong CLI của nhánh đang đọc.

### Quyết định từ từng thí nghiệm

| Thử nghiệm | Bằng chứng | Quyết định |
|---|---|---|
| Chặt nhị phân | Trước Auto 8 × 1, thắng 7, hòa 87, thua 6. WA giảm 0,12% | Tạm gác. Một lần thử ngắn thất bại chưa chứng minh mục tiêu bất khả thi |
| Tăng worker | Giữ 4 jobs, tăng 1 → 2 worker giúp Auto giảm WA 5,95% ở seed 0 và 4,04% ở seed 1 | Giữ 4 × 2 cho phép đo đối chứng. Đo riêng khi dồn CPU cho một ca |
| Early Exit | Trước Auto 4 × 2, thắng 22, hòa 77, thua 1. WA giảm 3,24% | Dừng lượt thử khi có ứng viên vừa khổ và kiểm tra trước khi tăng mục tiêu |
| Compression | 293/361 lần tăng bộ thành công trong Exploration, 68/361 trong Compression | Giữ bước nén khi chưa vừa khổ |
| Hybrid | Trước Early Exit, thắng 10, hòa 89, thua 1. WA giảm 1,61% | Giữ Hybrid làm mốc cho các thí nghiệm tiếp theo |

## 2. Hybrid cải thiện ở bước nào?

V2 tạo bố cục ban đầu. Sparrow native lấy số bộ đó làm cận dưới và thử xếp lại toàn bộ `n+1` bộ từ đầu. Sau mỗi lần checker chấp nhận, solver giữ bố cục mới và tăng mục tiêu. Khi hết giờ, solver trả nghiệm tốt nhất đã giữ.

| Bước trong cùng lượt Hybrid | Tổng bộ | WA (m²) | Đóng góp |
|---|---:|---:|---|
| 1A xếp dải ngang hoặc dọc, có thể xoay xen kẽ 180° | 1.762 | 218,406 | Hơn BLF 99 ca, hòa 1 ca. Trung vị 0,177 giây |
| 1B dồn dải và lấp hõm | 1.766 | 216,907 | Thêm 4 bộ trên 4 ca. Trung vị 3,311 giây |
| Sparrow native với Early Exit | 1.817 | 195,494 | Thêm 51 bộ trên 45 ca |

So với V2 riêng, Hybrid thắng 39 ca và hòa 61 ca. BLF cũ chỉ đạt 1.447 bộ với trung vị 1,45 giây. Sức mạnh của 1A gợi ý nên khai thác thêm tính lặp lại của hình học.

### Thời gian tìm nghiệm và thời gian chạy

| Thời gian từ đầu solver | 0,5 s | 5 s | 15 s | 30 s | 60 s | 90 s | Kết thúc |
|---|---:|---:|---:|---:|---:|---:|---:|
| Số ca Hybrid đã đạt số bộ cuối cùng | 52 | 57 | 62 | 75 | 79 | 90 | 100 |

Trung vị thời điểm đạt nghiệm cuối là **0,249 giây**, nhưng p95 là **100,83 giây**. Trung vị thời gian cả ca là **105,82 giây** vì solver tiếp tục thử thêm bộ. Có 21 ca cải thiện sau giây 60. Chưa có đủ cơ sở để đặt một mốc dừng sớm chung cho mọi ca.

| Tổng WA theo thời điểm (m²) | Auto 4 × 2 | Early Exit 4 × 2 | Hybrid 4 × 2 |
|---|---:|---:|---:|
| 15 giây | 245,500 | 226,630 | 210,707 |
| 30 giây | 220,198 | 212,835 | 205,224 |
| 60 giây | 213,839 | 209,676 | 203,801 |
| Kết thúc | 205,348 | 198,700 | 195,494 |

Các mốc giữa dựng từ log của lượt chạy đầy đủ. Đặt ngân sách ngắn ngay từ đầu có thể thay đổi diễn biến tìm kiếm. Checker trong solver chiếm 4,72 giây trong 10.563 giây cộng dồn của 100 ca. Chưa cần ưu tiên tối ưu checker.

## 3. Vấn đề còn tồn đọng

**Các kết quả cũ chỉ bổ sung được ba ca.** Nếu biết trước lượt tốt nhất cho từng input trong 12 lượt đầy đủ, ta có thể chọn được 1.820 bộ với WA 194,190 m². Hybrid đã đạt hoặc đồng hạng mức cao nhất ở 97/100 ca. Khoảng cải thiện 0,67% là phép tính hồi cứu trên các lượt đã ghi. Nó không giới hạn khả năng của thuật toán mới.

| Ca | Hybrid cũ | Số bộ cao nhất đã ghi | Lượt đạt | Giá trị thêm một bộ (m²) |
|---|---:|---:|---|---:|
| `set_000855` | 9 | 10 | Auto 4 × 2, seed 0 | 0,730 |
| `set_000445` | 22 | 23 | Auto 4 × 2, seed 1 | 0,320 |
| `set_000166` | 28 | 29 | Early Exit, seed 0 | 0,254 |

**Bộ lọc chiều dài và độ ổn định.** Lọc theo chiều dài dải Sparrow có thể loại nhầm bố cục vì dải chứa khoảng trống ở hai đầu. Bản sửa đo `max_x − min_x` của các đỉnh sau khi đặt, dịch đồng loạt theo trục x nếu cần rồi chạy checker. Hai lần xác nhận sau bản sửa minh họa hiệu quả của cách đo này.

- `set_000855` chạy riêng đạt 10 bộ sau 104,07 giây. Dải dài 6.001,251 mm nhưng các mảnh chỉ chiếm 5.999,048 mm. Dịch −0,626 mm giúp bố cục vừa khổ. Bốn lượt song song cùng seed đều giữ 9 bộ do worker cuối hết giờ.
- `set_000166` thử riêng mục tiêu 29 bộ đạt nghiệm hợp lệ với dải 6.000,053 mm. Các mảnh chỉ chiếm 5.997,852 mm, giữ nguyên tọa độ.

Lượt dev cũ không lưu tọa độ ứng viên bị loại nên chưa thể quy mọi ca thua cho bộ lọc. 37/100 ca Hybrid có worker cuối hết giờ, nhưng cả 100 ca đều trả nghiệm hợp lệ. Cần phân biệt worker bị ngắt với cả ca bị phạt timeout.

**Mục tiêu tìm kiếm.** Sparrow tìm cách thu ngắn dải cho số mảnh cố định. Đề yêu cầu tối đa hóa số bộ nguyên trên tấm cố định. Early Exit giúp dừng khi đủ chỗ, nhưng mỗi mục tiêu mới vẫn bỏ vị trí của các mảnh đã xếp tốt.

**Khả năng tổng quát.** [Dữ liệu train](../../../sources/du-lieu.md) có 1.000 ca, không có hình tròn và tối đa 96 đỉnh/mảnh. Đề cho phép hình tròn và đa giác đến 256 đỉnh. Hybrid gặp hình tròn sẽ giữ kết quả sau 1A/1B. Chỉ Shelf đã chạy toàn train. Cần đo lại Hybrid đã sửa trên dev, kiểm tra trên dữ liệu chưa dùng để điều chỉnh thuật toán và đối chiếu checker BTC khi có thể.

## 4. Hướng nghiên cứu ưu tiên — ghép nhiều loại mảnh thành cụm

Trên dev, trung vị mỗi ca có **12 loại mảnh** và trung vị bố cục cuối có **388 mảnh**. Một cách ghép hiệu quả có thể lặp lại hàng chục lần. 1A đã ghép cùng loại theo dải. Bước tiếp theo là tìm các loại khác nhau có thể lấp khoảng trống của nhau.

### Thử nghiệm hình học trên `set_000791`

![Ba mảnh nhỏ nằm trọn trong hộp bao của piece0](cum-791.png)

Giữ `piece0` ở góc gốc. Xoay ba mảnh còn lại 90° rồi đặt theo tọa độ tương đối dưới đây. Khe nhỏ nhất giữa các mảnh trong cụm là 2,62 mm.

| Mảnh | x (mm) | y (mm) | Số bản mỗi bộ |
|---|---:|---:|---:|
| `piece0` | 0 | 0 | 4 |
| `piece2` | 219 | 153,4 | 4 |
| `piece7` | 282 | 151 | 4 |
| `piece9` | 420 | 131 | 4 |

**Thử riêng 4 loại.** Lặp 28 cụm thành 2 hàng, mỗi hàng 14 cụm, bước ngang 426 mm và dọc 173 mm. Checker xác nhận 112 mảnh hợp lệ trên input rút gọn. Để hoàn thành 7 bộ trên input gốc vẫn còn 147 mảnh thuộc 10 loại khác cần xếp.

**Thử trên input đầy đủ.** Dùng bao lồi của mỗi cụm làm một vật thể cho 1A/1B. Sau khi xếp, tách cụm, khôi phục các mảnh gốc và kiểm tra toàn bộ bố cục. Đây là phép thử với cụm chọn thủ công, chỉ chạy hai bước đầu của V2.

| Chỉ số | [Bố cục gốc](791-base-checked.svg) | [Bố cục ghép cụm](791-cluster-checked.svg) |
|---|---:|---:|
| Đối tượng cần xếp | 222 | 150 |
| Mảnh thực tế sau khi tách | 222 | 222 |
| Chiều cao đã dùng | 1.422,63 mm | 1.405,89 mm |
| Số bộ hợp lệ | 6 | 6 |
| WA | 2,775 m² | 2,775 m² |

Ghép cụm tiết kiệm 16,74 mm chiều cao. **Điểm vẫn hòa.** Tiêu chí thành công của bước tiếp theo là tăng số bộ hoàn chỉnh trên cả tấm.

### Ba ca thử đầu tiên

| Ca | Mục tiêu | Dải cuối của lượt cũ vượt khổ (mm) | WA giảm nếu thêm một bộ (m²) |
|---|---:|---:|---:|
| `set_000791` | 6 → 7 | 52,93 | 1,038 |
| `set_000535` | 9 → 10 | 52,39 | 0,735 |
| `set_000796` | 10 → 11 | 32,33 | 0,672 |

Các độ vượt là số đo dải cũ, chỉ dùng để chọn ca điều tra. Nếu cả ba ca đều tăng một bộ và các ca khác giữ nguyên, tổng WA giảm **2,444 m²** tính theo diện tích chưa làm tròn.

## 5. Bốn hướng nghiên cứu và cách đánh giá

Tỷ lệ dưới đây là đề xuất phân bổ công sức nghiên cứu, tách biệt với ngân sách 120 giây của mỗi ca.

| Hướng | Công sức | Thí nghiệm và tiêu chí |
|---|---:|---|
| Hoàn thiện Hybrid | 20% | Đo lại bản sửa, thử bỏ 1B, đo 1/2/4/8 worker khi chạy riêng một ca nếu máy đủ CPU. Lưu nghiệm tốt trước deadline và khảo sát phân bổ thời gian Exploration/Compression |
| Ghép cụm nhiều loại | 45% | Sinh cặp và cụm 2–4 mảnh dựa trên tiếp xúc cạnh, lấp hõm và No-Fit Polygon. So tổng WA và chi phí tạo cụm với Hybrid |
| Tìm kiếm lân cận lớn trên tấm cố định (LNS) | 25% | Giữ phần bố cục tốt, xếp lại vùng bị kẹt cùng các mảnh của bộ mới. Đo số ca tăng bộ và thời gian đạt mục tiêu |
| AI hỗ trợ lựa chọn | 10% | Ghi dữ liệu hình học và kết quả cả tấm. So mô hình xếp hạng với quy tắc hình học trong cùng ngân sách |

**Ghép cụm.** Giữ cả lựa chọn mảnh rời. Dùng quy hoạch nguyên để chọn số lần lặp từng cụm sao cho mỗi loại đủ `(n+1) × quantity` bản. Sau đó xếp cụm trên tấm thật, cho phép phá cụm ở mép, tinh chỉnh phần dư và kiểm tra lại. Cách tạo cụm tham khảo [Shadoks, SoCG 2024, mục 2.3](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.SoCG.2024.84). Bài gốc dùng phép tịnh tiến và tối đa hóa tổng giá trị. Khi áp dụng cần xử lý xoay, khe và số bộ hoàn chỉnh.

**LNS.** Từ nghiệm 20 bộ, tháo một nhóm mảnh quanh khoảng trống, đưa các mảnh của bộ 21 vào và thử xếp lại. Nếu thất bại, đổi vùng, mở rộng vùng hoặc chọn nhiều vùng cùng lúc. Luôn giữ nghiệm 20 bộ trước đó. [Wang, Xu và Yang, EJOR](https://doi.org/10.1016/j.ejor.2026.06.039) nghiên cứu nhiều thùng và góc xoay giới hạn. Hiệu quả trên tấm cố định cần được kiểm chứng.

**AI.** Ưu tiên GNN để xếp hạng các cặp có khả năng ghép tốt. Chỉ đưa nhóm ứng viên tốt nhất sang bước tính hình học. Có thể thử CNN nhận diện vùng trống, học tăng cường để chọn vùng tháo và XGBoost hoặc LightGBM để chọn chiến lược. Lưu cả thành công và thất bại, tách dữ liệu theo input và dùng checker xác nhận nghiệm. Tham khảo [Abdou và cộng sự, Smart nesting, Journal of Intelligent Manufacturing](https://link.springer.com/article/10.1007/s10845-023-02179-0).

## 6. Thứ tự thực hiện

1. Đo lại Hybrid sau sửa biên trên dev, seed 0 và 1, 4 jobs × 2 worker. Ghi số nghiệm được cứu nhờ đo tọa độ thực tế.
2. So 1A → Sparrow với 1A → 1B → Sparrow trong cùng điều kiện. Theo dõi riêng `set_000035`, `set_000154`, `set_000010`, `set_000786` vì 1B từng tăng bộ trên bốn ca đó.
3. Tự động tìm cụm trên ba ca đã chọn, thêm ca dễ đối chứng, rồi đánh giá trên toàn dev.
4. Thử LNS cho mục tiêu `n+1`. Đo hiệu quả tái sử dụng bố cục và số lần cần mở rộng vùng.
5. Thu thập dữ liệu lựa chọn cụm, thứ tự và vùng xếp lại, kèm thời gian và WA cuối.
6. Huấn luyện mô hình hỗ trợ lựa chọn khi đã có đủ dữ liệu. Đo trên các input tách riêng.
7. Kiểm chứng trên 1.000 ca train, một tập giữ riêng chưa dùng để tinh chỉnh và các ca tổng hợp có hình tròn, mảnh dài, cạnh thẳng hàng, đa giác 256 đỉnh.

Mỗi lần thay một yếu tố. So tổng WA trên cùng input, số ca thắng/hòa/thua, độ hợp lệ, timeout và thời gian đạt số bộ cuối. Chỉ dùng kết quả từ nghiệm hoàn chỉnh đã qua checker để kết luận.
