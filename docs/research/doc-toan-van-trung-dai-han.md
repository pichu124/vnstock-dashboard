# Đọc toàn văn — nhóm B (6 bài)

Ngày đọc: 2026-12-03. PDF lưu ở ``.

| # | ID | Đã đọc được | Kết luận |
|---|---|---|---|
| 1 | W4318571783 | **Toàn văn** (`r1.pdf`, Applied Finance Letters, tập 11, 2022, tr. 135–145) | **ĐÁNG KIỂM LẠI TRÊN KHO** |
| 2 | W4389374417 | **Chỉ tóm tắt** (dl.acm.org trả trang chặn Cloudflare 403, đã thử lại) | **THAM KHẢO** |
| 3 | W3189041952 | **Toàn văn** (bản thảo đã được chấp nhận, AAM, Bristol, `p3.pdf`, 53 tr.) | **ĐÁNG KIỂM LẠI TRÊN KHO** (chỉ chiều mua) |
| 4 | W4391402387 | **Chỉ tóm tắt** (emerald.com bị Cloudflare 403, đã thử lại) | **THAM KHẢO** |
| 5 | W4386186033 | **Chỉ tóm tắt** (journaljemt.com bị Cloudflare 403; hal.science bị proxy chặn, đã thử lại) | **PHẢN BÁC (dùng để tránh)**, bằng chứng yếu |
| 6 | W7240535575 | **Toàn văn** (Zenodo, `p6.pdf`, 9 tr.) | Chiến lược: **THAM KHẢO**; phương pháp: **nên áp dụng** (mục 6.3) |

Ghi chú truy cập: URL OJS cũ `ojs.aut.ac.nz/applied-finance-letters/article/download/534/162` trả 404. Đường dẫn đúng hiện nay có thêm `/1/`: `ojs.aut.ac.nz/applied-finance-letters/1/article/download/534/162`. Với bài 3, URL `files/…` bị Cloudflare chặn, còn `ws/portalfiles/portal/281172248/Fscore_Vietnam_Accepted_version.PDF` tải được. doi.org, doaj.org, core.ac.uk, hal.science bị proxy chặn. emerald.com, dl.acm.org, journaljemt.com qua proxy được nhưng bị Cloudflare chặn.

---

## 1. W4318571783 — Nguyen (2022), "Ex-ante predictability of stock returns in a frontier market" — toàn văn

**Mẫu**
- Mọi cổ phiếu phổ thông niêm yết HOSE + HNX, giai đoạn 06/2008 – 06/2022. Giá tháng, chỉ số và BCTC lấy từ S&P Capital IQ (tr. 137).
- Số mã theo năm đi từ 240 (2008) đến 732 (2021) và 693 (2022) (Bảng 1). Phần kết luận ghi tổng cộng 848 mã.
- **Không nói** cách xử lý mã huỷ niêm yết hay survivorship. Câu "all common stocks listed … during the period" gợi ý mẫu gồm cả mã đã huỷ, nhưng không có chi tiết về lợi suất lúc huỷ niêm yết.
- Không có UPCoM. Không có bộ lọc thanh khoản.

**Quy tắc** (tr. 137–139, theo Cooper et al. 2005)
- Cuối tháng 6 mỗi năm, tạo 4 biến:
  - BM = vốn chủ sở hữu cuối năm tài chính t−1 / vốn hoá tháng 12 năm t−1;
  - SIZE = vốn hoá tháng 6 năm t;
  - MOM = lợi suất nắm giữ từ 7/t−1 đến 5/t (bỏ tháng 6);
  - BETA = tổng hệ số hồi quy của lợi suất mã lên lợi suất thị trường cùng kỳ và trễ, dùng 24–60 tháng.
- Chia tercile theo từng biến, rồi tạo **66 quy tắc**: 12 quy tắc một chiều và 54 quy tắc giao hai chiều.
- Cửa sổ trong mẫu cuộn 5 năm: xếp hạng 66 quy tắc theo lợi suất trung bình tháng, **danh mục có trọng số bằng nhau**.
- Lấy **7 quy tắc tốt nhất** (≈10 %) để chọn mã mua trong 12 tháng ngoài mẫu kế tiếp. Cuộn 1 năm/lần, được 9 cặp; ngoài mẫu từ 7/2013 đến 6/2022, tổng 108 tháng.
- **Chỉ chiều mua.** Tác giả nói rõ bỏ chiều bán vì VN cấm bán khống (tr. 139).
- Quy tắc được chọn gần như luôn chứa **SIZE1 (tercile nhỏ nhất)**: 48 lần xuất hiện. SIZE2 và MOM2 không bao giờ được chọn (Bảng 2, Panel B).

**Độ lớn** (Bảng 3, 108 tháng ngoài mẫu)

| | TB %/tháng | ĐLC | t | p (một phía) |
|---|---|---|---|---|
| Danh mục mua, chưa trừ phí | 2,85 | 8,01 | 3,70 | 0,000 |
| Mua − VNIndex, chưa trừ phí | 1,84 | 7,28 | 2,63 | 0,005 |
| Danh mục mua, sau phí | 2,44 | 7,99 | 3,18 | 0,001 |
| Mua − VNIndex, sau phí | 1,43 | 7,27 | 2,05 | 0,022 |
| Mua − MSCI VN, sau phí | 1,98 | 7,84 | 2,63 | 0,005 |
| VNIndex | 1,01 | 5,67 | 1,85 | 0,033 |

- Sharpe năm (tôi tự tính từ Bảng 3, chưa trừ lãi phi rủi ro): danh mục sau phí ≈ 1,06; VNIndex ≈ 0,62.
- Kiểm tra độ vững (Bảng 4): xếp hạng quy tắc theo Sharpe thay vì lợi suất TB thì mức vượt VNIndex sau phí chỉ còn **0,67 %/tháng, t = 1,25, p hai phía = 0,213 — không có ý nghĩa thống kê**. Xếp hạng theo terminal wealth: 1,06 %/tháng, t = 1,71, p hai phía = 0,090.
- Bảng 5 liệt kê các biến thể (cửa sổ 3/7/10 năm, top 4/10 quy tắc, chuẩn so sánh EW/VW toàn mẫu). Tác giả chỉ viết "results remain unchanged", **không đưa số**.

**Chi phí**
- Bài ghi "0.15% annually" theo Vo & Truong (2018). Nhưng chênh giữa Panel A và Panel B là 2,85 − 2,44 = **0,41 %/tháng**, tức khoảng 5 %/năm. Hai con số này **không khớp nhau**, và bài không giải thích cách tính.
- Không có trượt giá. Không xét trần/sàn giá hay thanh khoản của mã nhỏ.

**Ngoài mẫu:** có. Walk-forward thật: chọn quy tắc trên cửa sổ trong mẫu, đánh giá trên năm kế tiếp. Ngoài mẫu dương 8/9 năm; năm 7/2017–6/2018 hơi âm.

**Đánh giá cho vnstock-dashboard**
- *Tái lập:* được. Cần giá ngày (gộp thành tháng), vốn hoá (cần số cổ phiếu lưu hành theo thời gian), vốn chủ sở hữu cuối năm tài chính và chỉ số VNIndex. Mỗi năm chỉ tái cân bằng một lần vào cuối tháng 6. Toàn bộ là chiều mua.
- *Look-ahead BCTC:* nhẹ, vì BM dùng BCTC năm t−1 vào tháng 6 năm t, trễ 6 tháng.
- *Rủi ro tự lừa:*
  1. Phần lớn lợi nhuận có thể đến từ **hiệu ứng mã nhỏ có trọng số bằng nhau** so với chuẩn VNIndex theo vốn hoá. Phải so với chuẩn EW toàn thị trường, nhưng bài không đưa số cho phép so này.
  2. Mã nhỏ HNX kém thanh khoản, hay chạm trần/sàn. Lợi suất tháng trên giấy khó đạt được.
  3. Mức phí thiếu nhất quán (xem trên).
  4. Kết quả nhạy với cách xếp hạng: theo Sharpe thì mất ý nghĩa.
  5. Survivorship không rõ. Kho chỉ biết các mã đã huỷ mà nó từng lưu (`vnstock_updater.is_delisted`); mã huỷ trước khi kho bắt đầu lưu thì thiếu hẳn.
- *Cách kiểm trên kho:*
  - giữ đúng 66 quy tắc, top-7, cửa sổ 5 năm, chọn walk-forward;
  - **thêm bộ lọc thanh khoản** (ví dụ GTGD TB 20 phiên ≥ ngưỡng);
  - so với chuẩn EW cùng tập thanh khoản;
  - trừ phí khứ hồi 0,3–0,5 % cho mỗi lần tái cân bằng năm;
  - ghi `n_trials` = số biến thể đã thử.
- **Kết luận: ĐÁNG KIỂM LẠI TRÊN KHO.** Dễ làm, chỉ chiều mua, đã là walk-forward. Kỳ vọng thực tế: mức vượt chuẩn còn lại sau bộ lọc thanh khoản và chuẩn EW có thể nhỏ hoặc bằng 0.

---

## 2. W4389374417 — Do & Luong (2023), "Bias-free trading algorithms with momentum scores for the Vietnamese stock market" — **chỉ tóm tắt**

Toàn văn không tải được: dl.acm.org trả trang thử thách Cloudflare (403), cả lần đầu lẫn lần thử lại.

**Tóm tắt nói gì**
- Chiến lược "Momentum Score" chạy trong rổ VN100, 02/2015 – 06/2023.
- Lợi suất cộng dồn **498,90 %**, so với **95,97 %** của chỉ số VN100. Quy ra năm (tôi tự tính, 8,33 năm): ≈ 24,0 %/năm so với ≈ 8,4 %/năm.
- Tỷ lệ lợi suất / max drawdown tốt hơn VN100 "khoảng 9,7 lần".
- Tác giả nhấn mạnh "ảnh hưởng đáng kể của survivorship bias" lên kết quả.

**Không rõ** (cần toàn văn):
- định nghĩa Momentum Score;
- kỳ hình thành, kỳ giữ, tần suất tái cân bằng, số mã giữ, trọng số;
- có dùng lịch sử thành phần VN100 theo thời gian không;
- chi phí, trượt giá;
- có chia ngoài mẫu không;
- t-stat, Sharpe;
- lợi nhuận mất bao nhiêu khi sửa survivorship.

**Đánh giá**
- *Tái lập:* có thể, vì cần giá ngày và **lịch sử thành phần VN100 theo ngày hiệu lực**. Kho có rổ VN30 (`vnstock_vn30*.py`); lịch sử VN100 thì chưa thấy.
- *Chiều mua:* momentum xếp hạng rồi mua top là long-only tự nhiên.
- *Rủi ro tự lừa:*
  - số liệu cộng dồn không kèm kiểm định thống kê;
  - giai đoạn chứa đợt tăng mạnh 2020–2021;
  - kỷ yếu hội nghị CNTT, không phải tạp chí tài chính;
  - chính tác giả thừa nhận survivorship có ảnh hưởng lớn — **không biết** con số 498,90 % là trước hay sau khi sửa.
- **Kết luận: THAM KHẢO.** Giá trị chính có lẽ là phần đo mức thổi phồng do survivorship khi dùng rổ VN100 hiện tại. Nên đọc toàn văn trước khi dùng.

---

## 3. W3189041952 — Ho, Nguyen, Tran & Vo (2022), "Fundamental analysis … F-score … Vietnam" (IJoEM 18(10)) — toàn văn (bản AAM)

**Mẫu**
- Mọi công ty phi tài chính trên HOSE + HNX, 2009–2019. Dữ liệu BCTC và lợi suất lấy từ **Bloomberg** (mục 3.1).
- Lọc mẫu (Bảng 1): 7.034 quan sát công ty-năm ban đầu
  - −1.844 vì không đủ 3 năm BCTC liên tiếp;
  - −246 vì thiếu BM;
  - −1.079 vì "không có dữ liệu giao dịch";
  - còn **3.865 quan sát**.
- Tóm tắt bản AAM ghi 622 công ty; tóm tắt bản xuất bản ghi 501 công ty. Hai số **không khớp** và bài không giải thích.
- **Survivorship:** bài loại công ty "insufficient trading data for calculating subsequent returns after fiscal-year-end" (tr. 7). Tức là **yêu cầu mã phải còn giao dịch trong kỳ giữ tương lai**. Đây là look-ahead/survivorship rõ ràng: mã bị huỷ niêm yết hay ngừng giao dịch trong năm giữ bị loại.

**Quy tắc** (mục 3.2–3.3, Bảng 2)
- F-score gồm 9 tín hiệu nhị phân theo Piotroski: ROA>0, CFO>0, ΔROA>0, ACCRUAL<0, ΔLEVER<0, ΔLIQUID>0, không phát hành cổ phiếu, ΔMARGIN>0, ΔTURN>0.
- Mỗi năm chia BM theo ngưỡng 30/70 % → nhóm giá trị (high BM).
- Mua F-score ≥ 7, "bán" F-score ≤ 2.
- **Bỏ 4 tháng sau ngày kết thúc năm tài chính**, rồi tính lợi suất mua-và-giữ 1 năm hoặc 2 năm.
- Danh mục trọng số bằng nhau (trung bình đơn giản theo quan sát công ty-năm).
- Lợi suất điều chỉnh thị trường = lợi suất cổ phiếu − lợi suất VN-Index cùng kỳ. Không dùng mô hình nhân tố vì "dữ liệu VN hạn chế".

**Độ lớn** (nhóm giá trị, N = 1.190 có lợi suất 1 năm)

| | 1 năm thô | 1 năm điều chỉnh TT | Nguồn |
|---|---|---|---|
| Mọi mã high-BM | 18,4 % | 2,1 % | Bảng 5A/5B |
| **High F (≥7), N = 237** | **31,1 %** | **14,3 %** (trung vị **−0,2 %**) | Bảng 5A/5B |
| Low F (≤2), N = 108 | 0,3 % | −16,2 % | Bảng 5A/5B |
| High − All | 12,7 % (p 0,007) | 12,2 % (p 0,003; bootstrap 0,002) | Bảng 5 |
| High − Low | 30,8 % (p<0,001) | 30,5 % (p<0,001) | Bảng 5 |

- 2 năm, điều chỉnh TT: High − All = 14,6 % (p<0,10); High − Low = 44,3 % (Bảng 5C).
- Tách theo quy mô (Bảng 8), High − All điều chỉnh TT:
  - mã nhỏ: 17,4 % (p 0,026);
  - mã vừa: 8,1 % (p 0,149);
  - mã lớn: 12,0 % (p 0,200).
  → **Chiều mua chỉ có ý nghĩa ở nhóm mã nhỏ.**
- Nhóm tăng trưởng (low BM, Bảng 7): High − All = 5,7 % (p<0,05); High − Low điều chỉnh TT = 13,6 %.
- Hồi quy (Bảng 10): mỗi điểm F-score tương ứng +4 % lợi suất điều chỉnh TT 1 năm. Với hiệu ứng cố định, hệ số còn 3,1 % (p<0,05) sau khi kiểm soát size, BM, momentum, accrual, phát hành.
- Kỳ giữ 6 tháng (Bảng 11): hedge 17,3 %; High − All 5,3 %.

**Chi phí:** không trừ phí. Tác giả lập luận vẫn có lợi nhuận ở nhóm thanh khoản thấp (Bảng 9), nhưng không mô hình hoá chi phí. Vì chỉ tái cân bằng mỗi năm một lần, chi phí thực khoảng 0,3–0,5 %/năm, nhỏ so với mức chênh được báo cáo.

**Ngoài mẫu:** không. Toàn mẫu 2009–2019, không có holdout. Bootstrap chỉ thay cho t-test, không phải kiểm ngoài mẫu.

**Long-only hay long-short:** con số tiêu đề là long-short. Chiều mua làm riêng được: High F so với toàn nhóm high-BM là +12,2 %, so với VN-Index là +14,3 % điều chỉnh TT.

**Đánh giá cho vnstock-dashboard**
- *Tái lập:* được, nếu kho BCTC có đủ 9 trường theo năm, cùng số cổ phiếu phát hành thêm. Cụ thể là lợi nhuận trước khoản bất thường, CFO, tổng tài sản đầu kỳ, nợ dài hạn, tài sản/nợ ngắn hạn, doanh thu, lãi gộp, phát hành vốn. Cần kiểm xem `fundamentals.parquet` có đủ lịch sử nhiều năm cho từng trường không. Theo `vnstock_fund_periods.py`, hiện chỉ theo dõi một vài chỉ số (D/E, Op.CF) với kỳ hiện tại và kỳ trước.
- *Look-ahead BCTC:* trễ 4 tháng (đến cuối tháng 4) là gần đủ với hạn nộp BCTC năm kiểm toán (90 ngày). Nhưng mã xin gia hạn và BCTC kiểm toán bị điều chỉnh sau kiểm toán thì không được xử lý. Kho **không có ngày công bố lịch sử**: `first_seen` trong `fundamentals_periods.json` chỉ có từ khi triển khai. Để an toàn, dùng trễ ≥ 4–5 tháng và chỉ dùng số liệu như đã công bố lần đầu.
- *Rủi ro tự lừa:*
  1. Loại mã thiếu dữ liệu giao dịch tương lai → thổi phồng kết quả, nhất là nhánh low F, nhưng cả nhánh high F cũng bị.
  2. Trung vị của High F điều chỉnh TT ≈ 0: kết quả do vài mã tăng cực mạnh kéo lên (lệch phải). Với khoảng 20 mã/năm, phương sai thực tế rất lớn.
  3. So với VN-Index theo vốn hoá trong khi danh mục là mã nhỏ trọng số bằng nhau → lẫn hiệu ứng size.
  4. Không có ngoài mẫu. Mẫu 11 năm, khoảng 22 mã high-F/năm.
- *Cách kiểm trên kho:*
  - chiều mua: high-BM ∩ F ≥ 7, mua cuối tháng 4 hoặc tháng 5, giữ 12 tháng, trọng số bằng nhau;
  - giữ mã huỷ niêm yết với lợi suất đến phiên cuối;
  - chuẩn = EW toàn nhóm high-BM **và** EW toàn thị trường đã qua bộ lọc thanh khoản;
  - trừ phí, báo cáo cả trung vị;
  - dùng 2009–2019 để so với bài, **2020–2026 là ngoài mẫu thật** (sau giai đoạn của bài).
- **Kết luận: ĐÁNG KIỂM LẠI TRÊN KHO** (chiều mua, bộ lọc chất lượng cho nhóm giá trị). Có holdout tự nhiên 2020–2026 mà bài chưa dùng.

---

## 4. W4391402387 — Nguyen, Huynh & Huynh (2024), "Foreign investment and the firm performance in emerging securities market: evidence from Vietnam" (JED) — **chỉ tóm tắt**

Toàn văn không tải được: emerald.com bị Cloudflare 403, đã thử lại 2 URL. Tóm tắt trong OpenAlex cũng bị cắt ở mục "Research limitations".

**Tóm tắt nói gì**
- AFI (abnormal foreign investment) = phần dư của phương trình sở hữu nước ngoài, hồi quy theo **quý** trên trễ 1 kỳ và các nhân tố.
- Biến phụ thuộc: Tobin's q của các quý t+k. Ước lượng bằng GMM hai bước, kiểm nội sinh bằng D-GMM.
- AFI quý hiện tại tương quan dương với Tobin's q ở mỗi quý trong 4 quý tới. Hiệu ứng mạnh hơn ở mã lớn, mã thanh khoản, mã không có nhà đầu tư ngoại lớn.
- AFI cũng **tương quan dương với lợi suất cổ phiếu ở từng quý trong 3 quý tới**.

**Không rõ:**
- giai đoạn, số mã, nguồn dữ liệu sở hữu ngoại;
- độ lớn hệ số và t-stat;
- có chia danh mục không, có tính lợi suất giao dịch được không;
- chi phí; ngoài mẫu (có vẻ là không — đây là hồi quy bảng GMM).

**Đánh giá**
- *Tái lập:* một phần.
  - Kho có dòng tiền khối ngoại ròng theo ngày cho toàn thị trường (`vnstock_foreign_flow.py`), nhưng đó là **dòng tiền**, không phải **tỷ lệ sở hữu** cuối quý.
  - Cần lịch sử room/sở hữu ngoại theo quý. Có thể lấy từ Finhay `get_stock_foreign_room_history`; độ dài lịch sử chưa kiểm.
  - Có thể ước lượng xấp xỉ bằng dòng ròng cộng dồn theo quý chia cho vốn hoá.
- *Chiều mua:* được (mua mã có AFI dương cao), nhưng bài không kiểm danh mục.
- *Rủi ro tự lừa:*
  - AFI là phần dư của một mô hình ước lượng trên toàn mẫu → look-ahead nếu không ước lượng cuộn;
  - Tobin's q và lợi suất quý chồng lấn (overlapping);
  - tỷ lệ sở hữu ngoại công bố có độ trễ;
  - hồi quy GMM không chứng minh được lợi nhuận giao dịch.
- **Kết luận: THAM KHẢO.** Gợi ý một tín hiệu trung hạn (1–3 quý) từ thay đổi bất thường của sở hữu ngoại, đáng làm biến ứng viên. Nhưng bài không cho quy tắc hay độ lớn có thể giao dịch.

---

## 5. W4386186033 — Minh, Do, Thu & Nguyen (2023), "The Performance of Open-Ended Funds in Vietnam" (JEMT) — **chỉ tóm tắt**

Toàn văn không tải được: journaljemt.com bị Cloudflare 403; bản trên hal.science (hal-05165215) bị proxy chặn; đã thử lại cả hai.

**Tóm tắt nói gì**
- 12 quỹ mở hoạt động ở VN, 2013–2021. Đo bằng alpha Jensen so với **VN30-Index**.
- Hồi quy gộp dữ liệu bảng (pooled), rồi chuỗi thời gian cho từng quỹ.
- Trung bình 12 quỹ **không vượt** VN30. **Chỉ 1 quỹ** vượt VN30 có ý nghĩa.

**Không rõ:**
- tên quỹ; tần suất lợi suất (ngày/tháng); NAV trước hay sau phí quản lý;
- lãi phi rủi ro dùng gì;
- độ lớn alpha và t-stat;
- có xử lý quỹ đóng cửa hay sáp nhập không (survivorship quỹ);
- quỹ cổ phiếu hay cân bằng.

**Đánh giá**
- Không phải chiến lược. Giá trị duy nhất là làm chuẩn so sánh: chọn cổ phiếu chủ động ở VN hiếm khi vượt VN30 (ETF E1VFVN30, FUEVFVND…).
- *Rủi ro:*
  - mẫu rất nhỏ (12 quỹ);
  - chỉ quỹ còn sống → nếu có survivorship thì kết luận "không vượt" còn **lạc quan** hơn thực tế;
  - nhà xuất bản (nhóm SCIENCEDOMAIN/journaljemt) có chất lượng bình duyệt đáng ngờ;
  - chỉ có tóm tắt.
- **Kết luận: PHẢN BÁC (dùng để tránh)**, bằng chứng yếu. Dùng làm lời nhắc: chuẩn so sánh mặc định cho mọi chiến lược chọn cổ phiếu trên kho phải là VN30/ETF VN30 **sau phí**, và kỳ vọng tiên nghiệm là phần lớn cách chọn mã sẽ không thắng.

---

## 6. W7240535575 — Mthembu (2026), "Six Remixed Anomalies, One Frozen Test" (Zenodo) — toàn văn

### 6.1 Nội dung

**Thiết kế** (mục 2, Bảng 1)
- 6 ứng viên, mỗi cái là một anomaly đã công bố cộng một "twist":
  1. front-run dòng tái cân bằng cuối tháng SPY/TLT;
  2. turn-of-the-month (TOM) chỉ khi thị trường trên MA200;
  3. "Shannon's demon" trên Bitcoin;
  4. momentum quản lý biến động + công tắc thị trường giá xuống;
  5. thị trường quản lý biến động + lọc xu hướng;
  6. trend đa tài sản + dải tái cân bằng.
- Tổng **58 biến thể**.
- `configs/tournament.yaml` ghi sẵn trước khi tải dữ liệu: quy tắc, lưới biến thể, chuẩn so sánh, phí một chiều, năm huấn luyện/holdout, và 3 luật:
  - **chọn biến thể** = Sharpe ròng tốt nhất trên năm huấn luyện;
  - **danh sách rút gọn** = biến thể thắng Sharpe của chuẩn ở năm huấn luyện **và** deflated Sharpe ratio (DSR, Bailey & López de Prado 2014), tính trên **cả 58 biến thể**, > 0,90;
  - **chọn chung kết** = tác giả chọn từ danh sách rút gọn, chỉ dựa trên số liệu huấn luyện.
- Mỗi bước là một commit có dấu thời gian (Bảng 1): 15:02 đăng ký trước → 15:05 code → 15:06 chạy huấn luyện, tag `tournament-frozen` → 15:09 chọn chung kết → 15:10 chạy holdout **một lần** cho mọi ứng viên.
- Quyết định ở cuối ngày t chỉ dùng dữ liệu đến cuối ngày t−1. Lợi suất đã trừ phí trên notional giao dịch: 0,03 % (dòng cuối tháng), 0,05 % (thị trường/ETF), 0,10 % (Bitcoin và thay đổi exposure momentum).

**Kết quả** (Bảng 2–5)
- Danh sách rút gọn có 2 ứng viên.
- **TOM + xu hướng** (ứng viên được chọn chung kết):
  - huấn luyện 1927–1999: Sharpe 0,92 so với 0,47; DSR 0,91;
  - holdout 2000–2026: **Sharpe 0,22 so với 0,42** của thị trường, 3,0 %/năm so với 8,6 %/năm → **thất bại**;
  - biến thể tốt nhất trong 8 biến thể đạt holdout Sharpe 0,36 (Bảng 5).
- **Momentum quản lý biến động + công tắc thị trường giá xuống:**
  - quy tắc: exposure vào nhân tố momentum Fama–French mục tiêu biến động 12 %/năm, trần 2×; về 0 khi lợi suất 24 tháng của thị trường < 0;
  - huấn luyện 1928–1999: Sharpe 1,22 so với 0,67;
  - holdout 2000–2026: **8,3 %/năm, biến động 12,1 %, Sharpe 0,56 so với 0,21** (Ledoit–Wolf HAC p = 0,05); max drawdown 24,9 % so với 63,3 % (bootstrap p < 0,01);
  - chênh lợi suất trung bình 3,1 điểm %/năm, **không có ý nghĩa** (p = 0,19);
  - tách phần (Bảng 3, holdout): chỉ scale biến động → Sharpe 0,51 (p<0,01); chỉ công tắc → 0,39 (p 0,24);
  - 6 biến thể có holdout Sharpe 0,51–0,57 (Bảng 5);
  - 6 tháng tệ nhất của momentum thường cộng dồn −68,7 %, chiến lược −16,9 %. Tháng 3–5/2009 chiến lược đứng ngoài (0 %).
- **Market vol-managed + trend** đạt holdout 0,60 so với 0,43 nhưng trượt danh sách rút gọn (DSR 0,05). Tác giả **từ chối** đẩy nó lên sau khi xem kết quả: chỉ là ứng viên cho lần kiểm đóng băng sau.

**Cảnh báo của chính tác giả** (mục 4)
- Lợi suất nhân tố momentum là **trước chi phí giao dịch của chính danh mục long-short** đó; theo Novy-Marx & Velikov 2016 chi phí này lớn.
- Cần đòn bẩy tới 2×.
- Bản long-only (S&P 500 + nghiêng momentum ETF) chỉ để minh hoạ, **không** phải bằng chứng.

### 6.2 Kết luận về chiến lược đối với VN

**THAM KHẢO.**
- Kết quả là trên nhân tố long-short của Mỹ, trước chi phí của danh mục nền → không chuyển thẳng sang VN, nơi không bán khống.
- Thứ chuyển được là ý tưởng **quản lý exposure**: scale theo biến động gần đây và tắt khi thị trường 24 tháng âm. Ý tưởng này áp dụng cho danh mục **chỉ mua** của chiến lược momentum hay chọn mã (ví dụ giảm tỷ trọng cổ phiếu, chuyển sang tiền mặt).
- Nhưng p = 0,05 cho chênh Sharpe là sát ngưỡng, và chênh lợi suất không có ý nghĩa. Lợi ích chắc chắn nhất là **giảm drawdown**.
- Kết quả TOM thất bại là một bằng chứng **phản bác** hiệu ứng lịch đã được biết rộng rãi.

### 6.3 Phương pháp: có áp dụng cho kho vnstock-dashboard được không?

**Được, và nên áp dụng, nhưng phải điều chỉnh vì kho đã bị "nhìn" rồi.**

Áp dụng được ngay:
1. **File đăng ký trước** kiểu `tournament.yaml`, commit trước khi chạy, gồm: ứng viên, lưới biến thể đầy đủ, phí một chiều theo VN (0,15–0,25 % + thuế bán 0,1 %), luật chọn biến thể, luật danh sách rút gọn, năm huấn luyện/holdout, chuẩn so sánh (VN30/ETF hoặc EW đã lọc thanh khoản).
2. **DSR tính trên toàn bộ số biến thể của cả giải đấu**, không phải từng ứng viên. Repo Future-trading đã có tư duy tương tự (`backtest/validation.py`: `apply_selection_penalty`, `haircut_edge`, `n_trials` ghi vào `research/log.md`). Có thể thêm hàm DSR thuần numpy với cùng giao diện.
3. **Chạy holdout một lần, cho mọi ứng viên**, kể cả ứng viên thua → báo cáo cả thất bại. Ứng viên tốt trong holdout mà không qua luật trước (như "vol-managed market") chỉ được ghi là "ứng viên cho lần đóng băng sau".
4. **Tag git cho từng mốc** (đã đăng ký / đã đóng băng huấn luyện / đã chọn chung kết / đã chạy holdout). Tag rẻ và kiểm được.
5. Quy ước dữ liệu: quyết định ở t chỉ dùng dữ liệu đến t−1, khớp với luật §6 của CLAUDE.md (tín hiệu trên bar đã đóng, khớp ở bar kế tiếp).

Vướng mắc riêng của kho:
- **Holdout lịch sử không còn "sạch".** Dữ liệu giá ngày nhiều năm đã được nhìn và dùng nhiều lần, kể cả vòng LLM tự sinh/tự tune chiến lược của `vnstock_strategy` (CLAUDE.md §9 cấm port chính vì lý do này). Holdout lịch sử của bất kỳ ứng viên nào từng được thử trong vòng đó đều đã nhiễm. Cách khắc phục:
  - (a) **holdout tiến (forward holdout):** đóng băng hôm nay, đánh giá trên dữ liệu phát sinh sau ngày commit (paper-trade). Đây là cách duy nhất sạch hoàn toàn, nhưng cần nhiều tháng đến vài năm cho chiến lược tháng/năm;
  - (b) với ứng viên **chưa từng chạy trên kho** (như bài 1 và bài 3): dùng holdout lịch sử, nhưng ghi rõ trong file đăng ký là "đã biết kết quả bài gốc giai đoạn X". Holdout tốt nhất là **giai đoạn sau bài gốc**: bài 3 → 2020–2026, bài 1 → 7/2022–2026.
- **Mẫu ngắn:** VN có khoảng 15–18 năm dữ liệu, và chiến lược tái cân bằng năm chỉ có ~15 quan sát. DSR với ít quan sát và nhiều biến thể sẽ rất khắt khe. Bài gốc cũng gặp vấn đề này: ứng viên dòng cuối tháng, chỉ có 12 năm huấn luyện, có DSR 0,41 dù Sharpe 0,71. Nên chấp nhận rằng luật DSR > 0,90 thường sẽ loại hết; đó là thông tin, không phải lỗi.
- **Survivorship và ngày công bố BCTC** phải được ghi vào file đăng ký thành điều kiện dữ liệu: danh sách mã gồm cả mã đã huỷ, trễ BCTC ≥ 4 tháng. Nếu không, "đóng băng" chỉ đóng băng một quy trình có lỗi sẵn.
- **Phí VN cao hơn nhiều** so với 0,03–0,10 % của bài. Chiến lược quay vòng nhiều (ngày/tuần) sẽ bị loại ngay ở bước huấn luyện. Điều này đúng hướng.

Tóm lại: **phương pháp đáng áp dụng cho kho** (nhãn C). Cụ thể hoá thành:
- một thư mục `research/prereg/` gồm YAML đăng ký trước, tag và log kết quả holdout;
- một hàm DSR đặt cạnh `apply_selection_penalty`;
- quy ước "holdout = giai đoạn sau bài gốc hoặc dữ liệu tương lai".

Việc này chỉ là đề xuất. File này không tạo hay sửa gì trong repo.

---

## Phát hiện quan trọng nhất

1. **Cả hai bài VN có kết quả đẹp (1 và 3) đều dựa nhiều vào mã nhỏ có trọng số bằng nhau, so với VN-Index theo vốn hoá, và có lỗ hổng dữ liệu.**
   - Bài 3 loại mã thiếu dữ liệu giao dịch tương lai, tức survivorship/look-ahead.
   - Bài 1 có mức phí không nhất quán: ghi 0,15 %/năm nhưng thực trừ 0,41 %/tháng. Kết quả mất ý nghĩa khi đổi cách xếp hạng.
   - Lợi suất chiều mua của High F trong bài 3 có trung vị ≈ 0 và chỉ có ý nghĩa ở mã nhỏ.
   - Cả hai đều tái lập được trên kho, chỉ chiều mua, và **có holdout tự nhiên sau giai đoạn của bài**: 2020–2026 cho bài 3, 7/2022–2026 cho bài 1. Phải thêm bộ lọc thanh khoản, chuẩn EW và giữ mã đã huỷ niêm yết.
2. **Bài 6 cho một quy trình đăng ký trước + DSR trên toàn bộ biến thể + holdout chạy một lần, áp dụng được cho kho.** Nhưng vì kho đã bị khai thác (vòng LLM tự tune), holdout sạch chỉ còn là **dữ liệu tương lai** hoặc **giai đoạn sau bài gốc**. Ngay trong bài, ứng viên tác giả chọn (TOM) đã thất bại ngoài mẫu.
