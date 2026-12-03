# Tổng quan tài liệu: phương pháp đầu tư cổ phiếu VN theo ngày / tháng / năm (03/12/2026)

Đây là tài liệu nghiên cứu, chỉ đọc. Chưa có dòng code nào trong dashboard đổi theo tài liệu này. Kiểu đánh dấu:
- ✔ đã đọc toàn văn;
- (tt) chỉ đọc tóm tắt, vì toàn văn bị chặn hoặc không có bản mở.

Mọi con số trong tài liệu đều là con số **của bài báo**, chưa kiểm lại trên kho.

Phần intraday (hợp đồng VN30F) nằm ở repo `pichu124/Future-trading`, file `research/literature_review_2026-12.md`.

## 1. Đã làm gì

| Bước | Số lượng |
|---|---|
| Truy vấn OpenAlex | 55 câu: VN và thị trường cận biên, ngắn hạn, trung hạn, dài hạn |
| Bài thu về | 8.904, trong đó 6.968 có tóm tắt |
| Lọc chủ đề tài chính | 1.056 bài **về Việt Nam** + 591 bài quốc tế (kinh điển ≥ 150 trích dẫn, hoặc thị trường mới nổi / nhân rộng / suy giảm) |
| Đọc hết tóm tắt (6 agent) | 1.647 bài ⇒ **331 bài có nhãn**: S 85 · M 103 · L 43 · B 76 · C 24 |
| Đọc sâu | 13 bài VN then chốt (8 toàn văn, 5 tóm tắt) |

Ý nghĩa các nhãn:
- **S** ngắn hạn: vài ngày đến vài tuần.
- **M** trung hạn: 1–12 tháng.
- **L** dài hạn: từ 1 năm trở lên.
- **B** phản bác hoặc suy giảm: dùng để **tránh**.
- **C** phương pháp kiểm định.

Danh mục đầy đủ, mỗi bài một dòng, có độ lớn, phí, ngoài mẫu và lý do liên quan VN: `docs/research/papers_2026-12.csv`.
Ghi chú đọc toàn văn: `docs/research/doc-toan-van-ngan-han.md` và `docs/research/doc-toan-van-trung-dai-han.md`.

## 2. Năm bài học chung (đọc trước khi tin bất kỳ "chiến lược" nào)

1. **Phần lớn dị thường đã công bố không sống.**
   - 65 % trong 452 dị thường ở Mỹ không vượt |t| = 1,96 (Hou–Xue–Zhang, *Replicating Anomalies*).
   - Sau spread và sau khi công bố, kỳ vọng chỉ còn khoảng 4 bp/tháng (*Zeroing In…*, 2022).
   - Sharpe giảm thêm khoảng 5 điểm phần trăm mỗi năm sau công bố (*When do systematic strategies decay?*, 2022).
   - Ở A-share, 83–87 % dị thường kiểu Hou et al. mất ý nghĩa khi tính theo trọng số vốn hoá.
2. **Chi phí và thanh khoản ăn phần lớn lợi nhuận "giấy".**
   - Ví dụ PEAD: long-short 0,04 %/tháng ở nhóm thanh khoản nhất so với 2,43 %/tháng ở nhóm kém nhất; chi phí chiếm 70–100 %.
   - Ở VN, phí cộng thuế khứ hồi khoảng 0,3–0,5 %, chưa kể trượt giá ở mã nhỏ.
3. **VN không bán khống được ⇒ chỉ chiều MUA dùng được.**
   - Rất nhiều kết quả là long-short; riêng chiều mua thường yếu hoặc âm.
   - Ví dụ: phản ứng thái quá trên HOSE có loser − winner = +1,8–2,2 % ở tháng T+2/T+3, nhưng riêng chiều mua cộng 6 tháng ≈ −1,2 % so với thị trường.
4. **Bài VN "đẹp" hầu hết dựa vào mã nhỏ, trọng số bằng nhau, so với VN-Index theo vốn hoá.**
   - Thường có survivorship: bỏ mã huỷ niêm yết, bỏ mã thiếu dữ liệu tương lai.
   - Thường có look-ahead báo cáo tài chính: dùng BCTC trước ngày công bố.
   - Gần như không bài nào vừa tính phí vừa kiểm ngoài mẫu.
5. **Chuẩn khó thắng là VN30 thụ động:** chỉ 1/12 quỹ mở VN thắng VN30 giai đoạn 2013–2021 (tt). Mọi kiểm định trên kho nên so với
   **cả** VN30 (hoặc VN-Index) **và** danh mục trọng số bằng nhau cùng bộ lọc thanh khoản.

## 3. Ngắn hạn (ngày – tuần)

| Hiệu ứng | Bằng chứng | Đánh giá |
|---|---|---|
| **Trước Tết** ✔ | VN30 2012–2024, EGARCH. PRE2 ≈ +0,26 %/ngày (z 2,37), PRE5 ≈ +0,22 %/ngày (z 4,29); sau Tết không có. Bài 2015 (tt): trước Tết +2,7 % trong 3 phiên, trước lễ +0,65 %/ngày | **ĐÁNG KIỂM LẠI**, ưu tiên 1. Mua 5 phiên trước Tết, bán phiên cuối trước nghỉ. Rẻ, làm được bằng chiều mua (ETF VN30). Chỉ ~12 kỳ trong mẫu bài; ngoài mẫu tự nhiên là VN-Index 2001–2011 và Tết 2025–2026. ⚠ Nhóm tác giả có vẻ dùng log cơ số 10 (độ lệch chuẩn ngày 0,46–0,52 %, thực tế ~1,1 %): con số % có thể thấp hơn thực tế ~2,3 lần, t-stat không đổi. Kiểm lại từ chuỗi VN30 trong kho |
| Ngày trong tuần ✔ | Thứ Hai 2017–2024 −0,087 %/ngày (z −2,97); bài 2015: thứ Ba −0,16 %, thứ Sáu +0,25 %. Bài nói "biến mất sau khi có hợp đồng tương lai" là thiếu lực (599 quan sát, GARCH không hội tụ) | THAM KHẢO. Quá nhỏ so với chi phí khứ hồi; chỉ dùng để chọn ngày giải ngân (tránh mua thứ Sáu, ưu tiên thứ Hai/thứ Ba) |
| Đầu – cuối tháng | 31/35 nước (1926–2005). Nhưng Đông Nam Á về 0 trong thập niên 2010; VN mất sau khi hiệu chỉnh | **PHẢN BÁC** cho VN |
| Khối ngoại mua/bán bất thường (ngân hàng) ✔ | Lợi suất bất thường ngày sự kiện +1,08 % (không bắt được). Từ t+1: +0,53 % trong 30 phiên, trước phí. **Bán** bất thường: −0,46 % trong 10 phiên | THAM KHẢO. Không đủ làm tín hiệu mua sau phí; có thể làm **bộ lọc thoát/tránh mua** khi khối ngoại bán bất thường. Kho đã có dòng ngoại theo ngày |
| Momentum ngắn (1–90 ngày, tốt nhất giữ 5 ngày) (tt) | VN 2007–2011; nhiều bài khác: momentum mất sau khi kiểm soát rủi ro | THAM KHẢO, bằng chứng yếu |
| "Momentum tích hợp entropy", Sharpe 3,96 (tt) | 26 tháng 2023–25; phí, số cấu hình, survivorship đều không rõ | **Không dùng con số này** |
| Mua ở giá mở cửa (Mỹ) | Chi phí ngầm khi mua gần giá mở thường vượt nửa spread; lợi suất qua đêm dương rồi đảo chiều trong ngày ở mã được cá nhân chú ý | Bài học thực thi: tránh lệnh ATO ở mã nóng |
| Quy tắc MA / dải băng trên VN-Index ✔ | Bài mâu thuẫn nội bộ (số tín hiệu không khớp, bảng chép dán) | LOẠI vì chất lượng. Tóm tắt: trước 2008 thắng mua-giữ, sau 2008 thua; phí 1 % ảnh hưởng mạnh |

## 4. Trung hạn (1–12 tháng)

| Phương pháp | Bằng chứng | Đánh giá |
|---|---|---|
| **Chọn quy tắc dự báo theo walk-forward** ✔ (Applied Finance Letters 2023) | 66 quy tắc chia tercile; mỗi năm chọn 7 quy tắc tốt nhất trên dữ liệu quá khứ; chỉ chiều mua; trọng số bằng nhau. Ngoài mẫu 7/2013–6/2022 sau phí: 2,44 %/tháng (t 3,18), vượt VN-Index 1,43 %/tháng (t 2,05). Nhưng gần như toàn mã nhỏ nhất; xếp theo Sharpe thì vượt VN-Index không còn ý nghĩa (p 0,21); phí ghi trong bài không khớp phí thực trừ | **ĐÁNG KIỂM LẠI**, ưu tiên 2. Ngoài mẫu sạch tự nhiên: 7/2022 → nay. Bắt buộc lọc thanh khoản, so với chuẩn trọng số bằng nhau, giữ mã huỷ niêm yết |
| **F-score Piotroski trong nhóm mã giá trị** ✔ (IJOEM 2022) | VN 2009–2019. Nhóm F-score cao vượt toàn nhóm giá trị 12,2 %/năm (p 0,003); điều chỉnh thị trường +14,3 %/năm nhưng **trung vị −0,2 %** (vài mã kéo trung bình). Chiều mua chỉ có ý nghĩa ở mã nhỏ. Không phí, không ngoài mẫu; loại mã thiếu dữ liệu tương lai | **ĐÁNG KIỂM LẠI**, ưu tiên 3. Ngoài mẫu: 2020 → nay. Kho không có ngày công bố BCTC lịch sử ⇒ trễ BCTC **≥ 4 tháng** |
| Momentum 6–12 tháng ở VN | Sinh lời tới ~9 tháng sau hình thành; "growth effect" ở VN thực chất là momentum (tt). Có bài thấy momentum mất sau khi kiểm soát rủi ro | THAM KHẢO. Muốn dùng thì kiểm theo kiểu walk-forward ở trên |
| Momentum dư điều chỉnh biến động (quốc tế) | 51 chỉ số quốc gia + 888 ngành: Sharpe gấp 2–3 lần momentum chuẩn | Ý tưởng cho **luân chuyển ngành** (`vnstock_sectors`): mua 2–3 ngành mạnh nhất sau điều chỉnh biến động. Chưa có bằng chứng VN |
| Momentum ngành (Moskowitz–Grinblatt 1999) | Còn sau khi kiểm soát momentum cổ phiếu, size, B/M | Như trên |
| Momentum chuỗi thời gian (TSMOM) | Ổn định trên nhiều tài sản gồm thị trường mới nổi | Dùng trên **chỉ số / VN30** (giữ hay đứng ngoài), không cần bán khống |
| Momentum quản lý biến động + công tắc thị trường giảm ✔ (đăng ký trước, 2026) | Holdout đúng một lần: Sharpe 0,56 so với 0,21 (p 0,05); nhân tố long-short Mỹ, chưa trừ phí danh mục | THAM KHẢO. **Phương pháp đáng học**: xem §6 |
| Sở hữu ngoại bất thường → lợi suất 1–3 quý (tt) | Hồi quy GMM, không có quy tắc giao dịch | THAM KHẢO. Kho có dòng ngoại theo ngày nhưng chưa có tỷ lệ sở hữu theo quý |
| Phản ứng thái quá (mua mã thua) ✔ | Long-short dương nhưng chiều mua ≈ −1,2 % trong 6 tháng; 30 kỳ | **Không dùng** chiều mua |

## 5. Dài hạn (≥ 1 năm)

| Phương pháp | Bằng chứng | Đánh giá |
|---|---|---|
| **Value và size ở VN** | SMB loading 0,54, HML 0,35 (768 mã); value > growth 2013–2023 nhưng **kèm rủi ro cao hơn** (phần bù rủi ro, không phải bữa trưa miễn phí); value có lúc biến mất | Nhân tố thật nhưng có giai đoạn chịu thua dài; dùng để **đa dạng hoá**, không để đặt cược ngắn hạn |
| Chất lượng / khả năng sinh lời | FF5 giải thích VN tốt hơn FF3; value và operating profitability đóng góp nhiều nhất; QMJ có lời ở Mỹ + 24 nước | Kết hợp với F-score (§4). Chỉ chiều mua |
| Biến động thấp | Mạnh nhất trong các yếu tố ở Trung Quốc, vẫn mạnh ở nhóm lớn và thanh khoản; vòng quay thấp | Ứng viên tốt cho thị trường nhiều cá nhân, **chưa có bằng chứng VN**; nên kiểm trên kho |
| Phần bù nhân tố toàn cầu 1800–2016 | Phần lớn bền, suy giảm ngoài mẫu hạn chế | Đối trọng với bài học §2.1: nhân tố lớn (value, momentum, low-vol, carry) bền hơn các dị thường nhỏ lẻ |
| Lọc xu hướng + CAPE (Mỹ) | Giảm rủi ro chuỗi lợi suất | Chưa kiểm ở VN; định giá toàn thị trường VN (P/E VN-Index) có thể thay CAPE |
| Phân bổ theo hiệp phương sai co rút (VN 2013–2023) (tt) | Hơn trọng số bằng nhau lúc ổn định, kém bền khi căng thẳng | Liên quan `vnstock_allocation`; tóm tắt không có số |
| Mua một lần vs DCA | Một lần thắng về lợi suất, DCA thắng về lợi suất/rủi ro (hai bài đo khác thước) | Chọn theo mục tiêu, không phải "edge" |
| Quỹ mở VN vs VN30 (tt) | 1/12 quỹ thắng | VN30 thụ động là chuẩn mặc định |

## 6. Cách kiểm trên kho mà không tự lừa (đề xuất, CHƯA làm)

Kho lịch sử của dashboard **đã bị dùng** bởi vòng LLM tự sinh/tự tune chiến lược của `vnstock_strategy`. Vì vậy:

1. **Ngoài mẫu sạch chỉ có hai loại:**
   - giai đoạn **sau** mẫu của bài gốc, chưa ai tune trên đó: Tết 2025–2026; walk-forward 7/2022 → nay; F-score 2020 → nay;
   - dữ liệu **tương lai**, tức paper-trade kể từ ngày đóng băng quy tắc.
2. **Đăng ký trước:** ghi quy tắc, ngưỡng, kỳ giữ, phí và chuẩn so sánh vào một file trước khi chạy. Đếm `n_trials` cho **mọi** biến thể
   đã thử và hiệu chỉnh Bonferroni (p × n_trials < 0,1), giống `research/log.md` của Future-trading.
3. **Kiểm định:**
   - sign-flip trên lợi suất vượt chuẩn theo tháng (hoặc theo sự kiện với Tết);
   - báo tự tương quan; tự tương quan lớn thì dùng lật theo khối;
   - mã nhỏ thì bootstrap CI.
4. **Dữ liệu:**
   - giữ mã huỷ niêm yết; lọc thanh khoản (ví dụ GTGD TB20 ≥ 5 tỷ);
   - BCTC trễ ≥ 4 tháng; giá điều chỉnh cổ tức/quyền đúng ngày GDKHQ (`vnstock_corp_ratio`).
5. **Phí:** khứ hồi ≥ 0,4 %, cộng trượt giá theo thanh khoản.
6. **Hai chuẩn so sánh:** VN30 (hoặc VN-Index) và danh mục trọng số bằng nhau cùng bộ lọc.

### Ba kiểm định đề xuất, theo ưu tiên

1. **Hiệu ứng trước Tết:** rẻ nhất, ít tham số nhất.
   - Quy tắc cố định từ bài: mua đóng cửa T−6, bán đóng cửa T−1 trước Tết.
   - Chạy trên VN30 / VN-Index 2001–2011 (trước mẫu của bài) và 2025–2026.
2. **Walk-forward chọn quy tắc:** tái lập đúng 66 quy tắc + chọn top-7 mỗi năm. Chỉ chạy trên 7/2022 → nay, có lọc thanh khoản.
3. **F-score trong nhóm giá trị:** chiều mua, 2020 → nay, BCTC trễ 4 tháng.

Mỗi kiểm định tính là một lần thử. Không chỉnh tham số sau khi xem kết quả. Kết quả âm cũng ghi lại.

## 7. Giới hạn của tổng quan này

- Chỉ đọc qua OpenAlex. Bài nằm sau tường phí và SSRN không đọc được toàn văn. Một số trang (ScienceDirect, ACM, Emerald) chặn máy cloud.
- Sàng lọc tóm tắt do agent làm: có thể sót bài, và nhãn mang tính phán đoán. Danh mục CSV để người đọc tự kiểm.
- Phần lớn bài VN là hồi quy trong mẫu, không phải backtest có phí. "ĐÁNG KIỂM LẠI" nghĩa là **đáng kiểm**, không phải "có lợi thế".
