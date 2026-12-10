# Dữ liệu huấn luyện

Có **1.000 file JSON UTF-8**, từ `set_000000.json` đến `set_000999.json`. Mỗi file mô tả khuôn của một bộ và số lượng từng loại để solver tự xếp. Tất cả dùng vải 6.000 × 1.500 mm. [README của dataset](../dataset/README.md) · [Thư mục train](../dataset/train/) · [Một input mẫu](../dataset/train/set_000000.json) · [Kho dataset ghi trong đề](https://github.com/miqua2308/ITHackathon.git)

## Phạm vi thực tế và phạm vi của đề

| Thuộc tính | Đề thi, trang 5 mô tả tập train | Đo trên 1.000 file hiện có | Giới hạn khi làm solver |
|---|---|---|---|
| Loại mảnh mỗi bộ | 6–16 | 6–16 | Tối đa 30 |
| Tổng số mảnh mỗi bộ | 8–40 | 9–40, trung vị 25 | Tối đa 40 |
| Số đỉnh mỗi đa giác | 52–75 | 4–96 | 3–256 |
| Hình tròn | Mô tả train là đường viền rập quần | 0 loại hình tròn | Có thể gặp bán kính nguyên ≥ 1 |
| Đường kính bao quanh trọng tâm | Tối đa 583 mm | Tối đa 603,49 mm nếu lấy trọng tâm diện tích. Có 12 file vượt 583 mm theo cách đo này | Ngoài train, đề cho phép dùng đường viền hoặc khoảng giá trị khác |

Đường kính trên được tính bằng **hai lần khoảng cách lớn nhất từ trọng tâm diện tích tới một đỉnh**. Có thể kiểm tra giá trị lớn nhất ở loại `piece4`. Mức 603,49 mm vẫn nhỏ hơn chiều rộng 1.500 mm nên các mảnh train đều vừa khổ ở mọi góc. Không giả định điều đó cho test khác. [Input có giá trị lớn nhất](../dataset/train/set_000598.json)

## Quy mô bài toán khi thử xếp

| Đại lượng tính theo từng file | Nhỏ nhất | Trung vị | Lớn nhất |
|---|---:|---:|---:|
| Diện tích một bộ (mm², làm tròn) | 201.518 | 420.050 | 1.350.210 |
| Cận trên số bộ theo diện tích | 6 | 21 | 44 |
| Tổng số bản mảnh khi thử xếp đến cận trên | 180 | 483 | 1.428 |
| Số đỉnh của đa giác nhiều đỉnh nhất trong mỗi file | 52 | 89 | 96 |
| Cạnh dài nhất của hộp bao song song trục trong mỗi file (mm) | 326,30 | 444,37 | 560,91 |

Diện tích bộ được tính bằng công thức dây giày và nhân theo `quantity`. Cận diện tích bằng phần nguyên của 9.000.000 chia diện tích bộ. Số bản mảnh ở cận trên bằng cận đó nhân tổng `quantity`. Các con số mô tả khối lượng tính toán, chưa đo số bộ mà một thuật toán thực sự xếp được.

Các ca cần bổ sung khi thử solver gồm hình tròn, đa giác lõm có thể lồng nhau, đa giác 256 đỉnh, các đỉnh thẳng hàng, mảnh dài hơn khổ vải ở một số góc và trường hợp một bộ cũng không vừa. [Quy tắc hình học](de-thi-va-checker.md) · [Kế hoạch thử nghiệm](huong-giai.md)
