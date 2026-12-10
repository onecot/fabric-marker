# Nghiên cứu về giác sơ đồ cắt vải

**Marker making** là tên công đoạn giác sơ đồ trong ngành may. Trong vận trù học, bài thuộc họ *Cutting & Packing*, nhánh *2D irregular packing/nesting*. Từ khóa sát đề là *2D irregular knapsack with kit constraints, continuous rotation and minimum clearance*: một tấm hữu hạn, nhiều bản sao của một bộ, xoay tự do, không lật và phải chừa khe. Các nguồn dùng phân loại *Single Large Object Placement Problem* (SLOPP) của Wäscher và cộng sự. Bài strip packing quen thuộc cố định chiều rộng, giảm chiều dài. Có thể dùng nó làm bài con để thử xếp một số bộ cụ thể.

## Kỹ thuật liên quan

| Lĩnh vực | Ý tưởng giữ lại để tìm hiểu |
|---|---|
| Hình học tính toán | No-Fit Polygon (NFP), Inner-Fit Polygon, Minkowski sum, offset, phân rã đa giác lõm, BVH/R-tree/quadtree. SAT/GJK cho các phần lồi, khoảng cách tâm–cạnh cho hình tròn. Cache NFP theo góc rời rạc, kiểm tra lại khi cho phép xoay liên tục. |
| Vận trù học | BLF cho thứ tự đặt ban đầu, simulated annealing, tabu, GA, ILS, GLS và large neighborhood search cho bước cải thiện. MILP/CP-SAT cho bài con rời rạc. Có thể ghép cặp theo độ tương thích, dùng TSP để sắp thứ tự trong cụm. |
| Tối ưu liên tục, vật lý | Hàm phạt độ xuyên lấn và vượt biên, dịch/xoay theo tọa độ, lực đẩy hoặc lò xo, L-BFGS, Adam, Nelder–Mead. Φ-functions mô tả điều kiện tách hình và khoảng cách trong mô hình phi tuyến. |
| Học máy | GNN/Polygon Transformer mã hóa đa giác, CNN trên raster, DQN/PPO hoặc phần thưởng dày để chọn thứ tự/vị trí. Có thể học cặp mảnh, góc gợi ý (ví dụ theo PCA), chiến lược ban đầu hoặc vùng tìm kiếm khi mắc kẹt. Xác thực hình học vẫn cần thiết. |
| Ảnh và hiệu năng | Raster/FFT dò vị trí nhanh, hình học vector xác thực. C++/Rust, SIMD, tiền tính và chạy song song các chiến lược giúp dùng ngân sách 2 phút. |
| CAD/CAM ngành may | Theo dõi marker efficiency, canh sợi, chi phí và lượng vải thải. Lectra Diamino, Gerber AccuMark và Optitex là các tên sản phẩm mà ghi chú cũ nêu. |

## Cuộc thi và bộ dữ liệu để so sánh

- **ESICUP** có các bộ Albano, Dagli, Jakobs, Shapes, Shirts, Trousers và Swim. Shirts/Trousers liên quan trực tiếp đến rập may. Khi so kết quả cần đối chiếu góc được phép xoay, khe hở và mục tiêu của từng bộ. [Kho ESICUP được nêu trong tài liệu](https://github.com/ESICUP/datasets)
- **CG:SHOP 2024, Maximum Polygon Packing** chọn các đa giác để tối đa tổng giá trị trong khung cho trước. Hướng giải của Shadoks đáng đọc về heuristic. Theo ghi chú tổng quan, cuộc thi chỉ cho tịnh tiến.
- **Kaggle Santa 2025, Christmas Tree Packing Challenge** xếp 1–200 hình cây thông lõm được xoay tự do vào hình vuông nhỏ nhất. Có thể học cách khởi tạo tham lam, dịch/xoay ngẫu nhiên và tinh chỉnh.
- **ROADEF/EURO** năm 2018 (cắt kính chữ nhật, đường cắt guillotine) và năm 2022 (xếp container theo PDF phân tích) cung cấp ví dụ công nghiệp về tối ưu lân cận. *Erich Friedman's Packing Center* và *Packomania* là đầu mối về xếp hình tròn.

## Công cụ và danh mục đọc

| Nguồn được nhắc tới | Dùng để tra |
|---|---|
| Gardeyn & Wauters, *An open-source heuristic to reboot 2D nesting research* | Tách lõi va chạm Rust khỏi thuật toán tìm kiếm, hai pha exploration/compression. Các ghi chú khác nhau về hỗ trợ khe tối thiểu. Kiểm tra phiên bản, tham số `min_item_separation`, hình tròn và cách xử lý mép trước khi dùng. [sparrow](https://github.com/JeroenGar/sparrow) · [jagua-rs](https://github.com/JeroenGar/jagua-rs) |
| SVGnest, Deepnest, Shapely, Clipper2 | NFP và GA, phép giao và khoảng cách, polygon offset. Khi dùng Clipper2 xem `JoinType::Round` và `ArcTolerance`. |
| Wäscher, Haußner & Schumann (2007), *An improved typology of cutting and packing problems*, EJOR 183(3), 1109–1130 | Từ vựng và phân loại cho phần tổng quan S1. |
| Bennell & Oliveira (2008), *The geometry of nesting problems: A tutorial*, EJOR. Cùng tác giả (2009), *A tutorial in irregular shape packing problems*, JORS | NFP, đa giác lõm, Φ-functions và quy trình giải nesting. |
| Egeblad, Nielsen & Odgaard (2007), *Fast neighborhood search for two- and three-dimensional nesting problems* | Dịch theo trục và tìm lân cận. |
| Imamichi, Yagiura & Nagamochi (2009), *An iterated local search algorithm based on nonlinear programming for the irregular strip packing problem*. Umetani và cộng sự (2009), *Solving the irregular strip packing problem via guided local search for overlap minimization* | ILS/NLP và GLS để gỡ chồng lấn. |
| Leung, Lin & Zhang (2012), *Extended local search algorithm based on nonlinear programming for 2D irregular strip packing*. Elkeran (2013), *A new approach for sheet nesting problem using guided cuckoo search and pairwise clustering* | Tối ưu cục bộ và ghép cặp cho sơ đồ may. |
| Stoyan, Romanova, Pankratov và cộng sự | Φ-functions cho đa giác, hình tròn, xoay liên tục và khoảng cách tối thiểu. |
| *Two-dimensional irregular packing problems: A review* (2022). *Opus Incertum Algorithm* (2024, arXiv:2402.17542 theo nguồn) | Tổng quan NFP/raster, tương thích cặp mảnh, gom cụm và sắp thứ tự. |
| *Learning based 2D Irregular Shape Packing* (arXiv:2309.10329 theo nguồn). *A Deep Reinforcement Learning Method for 2D Irregular Packing with Dense Reward* (2023). Abdou và cộng sự (2025), *Nest smarter, not harder* | Học thứ tự, xoay và chọn vị trí. |
| *Geometry-Aware Reinforcement Learning for 2D Irregular Nesting* và *GeoNest: Learning to Select Failure-Aware Neighborhoods* (2026 theo PDF) | Hai đầu mối mà PDF phân tích gợi ý về mã hóa vòng đỉnh và chọn vùng lân cận theo lịch sử thất bại. |

Các tên bài, năm, mã arXiv và nhận xét hiệu năng ở đây được trích từ ghi chú hoặc bản xuất trao đổi AI. Cần đối chiếu công trình gốc trước khi đưa vào B1/B4 hoặc dùng tuyên bố về thứ hạng. Hai PDF phân tích có nhiều mục trùng nhau. Mỗi công trình chỉ được liệt kê một lần.

*Nguồn: bai_toan_nesting_tong_quan.md, hai bản Phân tích bài toán và phần đọc thêm của Giải pháp IT Hackathon 2026.* [Bản trao đổi 2D Nesting](https://gemini.google.com/app/9bd1f713f39b71f7) · [Bản trao đổi phân tích Hackathon](https://gemini.google.com/app/cb193e042f1f3f85) · [Bản trao đổi về giải pháp](https://gemini.google.com/app/4b14e3b241899b50) · [Video minh họa được dẫn trong PDF](https://www.youtube.com/shorts/ZkhL70gQhA4)
