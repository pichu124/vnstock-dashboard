# Đọc toàn văn — lô A (7 bài)

Ngày đọc: 2026-12-03. PDF lưu trong `scratchpad/lit2/pdf/` (A1, A2, A3, A6, A7 + bản `.txt`/`.raw.txt` do pdftotext tạo).
Tôi không bịa số nào. Số nào **tôi tự tính lại từ bảng** đều ghi rõ "(tính lại)". Chữ "không rõ" nghĩa là bài không nói.

| # | ID | Đã đọc được | Kết luận |
|---|---|---|---|
| 1 | W4413220898 Hiệu ứng Tết (VN30 2012–2024) | toàn văn (10 tr.) | **ĐÁNG KIỂM LẠI TRÊN KHO** |
| 2 | W3190951448 Hợp đồng tương lai chỉ số & hiệu ứng ngày trong tuần | toàn văn (14 tr.) | **LOẠI** (kết luận chính bị chính nhóm tác giả bác ở bài 1) |
| 3 | W4361274070 Phản ứng thái quá trên HOSE (392 mã) | toàn văn (12 tr.) | **ĐÁNG KIỂM LẠI TRÊN KHO** (ưu tiên thấp, kỳ vọng thấp) |
| 4 | W4301041590 Momentum/contrarian VN 1–90 ngày (2012) | **chỉ tóm tắt** | THAM KHẢO |
| 5 | W7127306754 Momentum tích hợp entropy (Sharpe 3,96) | **chỉ tóm tắt** | THAM KHẢO (không dùng con số 3,96) |
| 6 | W4409853712 Khối ngoại giao dịch bất thường → lợi suất bất thường nhóm ngân hàng | toàn văn (17 tr.) | THAM KHẢO |
| 7 | W7128208330 Quy tắc MA/dải băng trên VN-Index, SET, IDX | toàn văn (26 tr.) | **LOẠI** |

Lỗi khi tải:
- Bài 5: `www.businessperspectives.org` chuyển hướng 301 sang `businessperspectives.org` (bỏ www). Proxy chặn tên miền này (CONNECT 403). Tôi đã thử lại sau hơn 30 giây, vẫn bị chặn. archive.org, core.ac.uk, scholar.archive.org cũng bị chặn. Vì vậy chỉ có tóm tắt (OpenAlex/Semantic Scholar).
- Bài 4: trang OJS `tckh.dlu.edu.vn/.../article/view/221` không có file toàn văn (không có link PDF; thử vài URL `article/download/221/x` đều trả 404). Chỉ có tóm tắt.
- `www.businessperspectives.org` và `tckh.dlu.edu.vn` gửi thiếu chứng chỉ trung gian. Tôi lấy đúng chứng chỉ trung gian của Sectigo (DV R36, RSA OV) rồi kiểm bằng `openssl verify` với kho root của hệ thống: kết quả OK. Sau đó ghép vào một bundle riêng trong scratchpad. Không tắt kiểm TLS.
- MDPI lần đầu trả 404/500, lần sau tải được.

---

## Phát hiện xuyên suốt: nhóm Truong & Friday (bài 1, 2, 3) có vẻ dùng log cơ số 10

Bài 1, 2, 3 cùng định nghĩa `Rt = Log(Pt) − Log(Pt−1)`. Các con số mô tả chỉ khớp nếu "Log" là **log10**, không phải ln:
- Bài 2, Bảng 4: độ lệch chuẩn ngày của VN30 (2012–2019) là **0,004574**, min là −0,025079. Độ lệch chuẩn ngày (log tự nhiên) của VN30 vào khoảng 1–1,2 %. 0,004574 × 2,3026 ≈ 1,05 % thì khớp. Nếu là ln, ngày giảm mạnh nhất cả giai đoạn chỉ −2,5 %, điều này không hợp lý.
- Bài 1, Bảng 1: độ lệch chuẩn 0,0052, min −0,0302, max 0,0225. Quy về ln (×2,3026) được khoảng −6,7 % / +5,3 %, khớp với các phiên cực trị 2020–2022.
- **Hệ quả:** mọi con số "percent" mà bài báo nêu (ví dụ "cao hơn 0,26 %") có thể **thấp hơn thực tế khoảng 2,3 lần** nếu đổi ra lợi suất thường. Hệ số t/z không đổi. Đây là **nghi vấn có bằng chứng, chưa chắc chắn**. Kiểm trên kho bằng cách tính lại Bảng 1 của bài 1 từ chuỗi VN30.

---

## 1. W4413220898 — "The Lunar New Year Effect on Stock Market Returns: Evidence from HOSE" (Truong, Friday, Nguyen; JRFM 18(8):448, 2025)

**Mẫu** (mục 3, tr. 4):
- Chuỗi đóng cửa ngày của **VN30-Index**, từ 06/02/2012 đến 31/12/2024, lấy từ investing.com (truy cập 22/04/2025). Đây là chỉ số giá, không gồm cổ tức.
- 3.205 quan sát (Bảng 1).
- PRE2 và POST2 mỗi biến có 24 quan sát, PRE5 và POST5 mỗi biến có 60, tức khoảng **12 kỳ Tết**. Mẫu sự kiện rất nhỏ.
- Vì là chỉ số nên không có vấn đề survivorship ở mức mã.

**Quy tắc / mô hình** (PT 1–4, tr. 4–5):
- Hồi quy OLS và EGARCH(1,1) của lợi suất ngày theo:
  - các biến giả PRE2 / POST2 (2 phiên cuối trước Tết / 2 phiên đầu sau Tết);
  - hoặc PRE5 / POST5;
  - cộng biến giả thứ Hai, Ba, Năm, Sáu (thứ Tư làm gốc).
- Lý do chọn cửa sổ 2 ngày là T+2.
- EGARCH(p,q) được chọn theo AIC (p = 1–3, q = 1–2), tức có tìm đặc tả.

**Độ lớn:**

| Bảng | Biến | Hệ số | Thống kê |
|---|---|---|---|
| Bảng 1 (mô tả) | Toàn mẫu | 0,0001/ngày | |
| Bảng 1 | PRE2 | 0,0031 | |
| Bảng 1 | PRE5 | 0,0023 | |
| Bảng 1 | POST2 | 0,0006 | |
| Bảng 1 | POST5 | 0,0002 | |
| Bảng 3 (OLS) | PRE2 | 0,00227 | t 2,15 |
| Bảng 3 (OLS) | PRE5 | 0,00204 | t 3,04 |
| Bảng 3 (OLS) | POST2 | 0,00060 | t 0,61 |
| Bảng 3 (OLS) | Thứ Hai | −0,00134 | t −4,66 |
| Bảng 3 (OLS) | Thứ Năm | −0,00089 | t −3,12 |
| Bảng 4 (EGARCH, toàn mẫu) | PRE2 | 0,00256 | z 2,37 |
| Bảng 4 | PRE5 | 0,00219 | z 4,29 |
| Bảng 4 | POST2 | 0,00006 | z 0,10 |
| Bảng 4 | POST5 | 0,00018 | z 0,38 |
| Bảng 4 | Thứ Hai | −0,00084 | z −3,91 |
| Bảng 4 | Thứ Năm | −0,00055 | z −2,54 |
| Bảng 5 (trước HĐTL, ~2012 → 09/08/2017) | PRE2 | 0,00285 | z 2,70 |
| Bảng 5 | PRE5 | 0,00207 | z 3,33 |
| Bảng 6 (sau HĐTL, 10/08/2017 → 2024) | PRE2 | 0,00261 | z 1,92 |
| Bảng 6 | PRE5 | 0,00310 | z 4,39 |
| Bảng 6 | **Thứ Hai** | **−0,00087** | **z −2,97** |
| Bảng 6 | Thứ Năm | −0,00069 | z −2,39 |

Ghi chú:
- Theo bài, PRE2/PRE5 "cao hơn ngày thường 0,26 % / 0,22 %" (tr. 7). Nếu là log10 thì thực tế khoảng 0,59 % / 0,50 % mỗi ngày (tính lại).
- Bảng 5 ghi ngày bắt đầu là "6 February 2002", nhiều khả năng là lỗi đánh máy của 2012.
- Ước tính thô từ Bảng 1: PRE5 cộng dồn 5 ngày khoảng 0,0023 × 5 = 0,0115 đơn vị log → ~1,15 % nếu ln, hoặc ~2,7 % nếu log10 (tính lại, chưa trừ lợi suất ngày thường).

**Chi phí:** không xét. **Ngoài mẫu:** không có; chỉ chia hai giai đoạn trước/sau HĐTL. **Long/short:** chỉ là hồi quy, nhưng hàm ý chiến lược là chỉ mua (mua trước Tết, bán trước kỳ nghỉ).

**Đánh giá cho vnstock-dashboard:**
- **Tái lập dễ:** chỉ cần chuỗi VN30/VN-Index ngày và lịch Tết (đã có `holidays.yaml`).
- **Có mẫu ngoài thật để kiểm:**
  - VN-Index 2001–2011, khoảng 10 kỳ Tết trước mẫu;
  - Tết 2025 (29/01) và Tết 2026 (17/02), sau mẫu;
  - mở rộng ra cấp mã (VN30, vốn hoá nhỏ) để xem hiệu ứng ở nhóm nào.
- **Làm phía mua được:** qua ETF VN30 (E1VFVN30/FUEVFVND) hoặc rổ cổ phiếu. Chi phí khứ hồi 0,3–0,5 % so với lợi suất thô ~1–2,7 % cho 5 phiên vẫn còn lãi trên giấy.
- **Rủi ro tự lừa:**
  - chỉ ~12 sự kiện;
  - số liệu EGARCH theo ngày có tương quan trong cùng sự kiện, nên t-stat thổi phồng hiệu lực;
  - cửa sổ 2/5 ngày được chọn sau khi biết;
  - nghi vấn log10.
- Kiểm bằng hoán vị: chọn ngày ngẫu nhiên làm "Tết giả", tính p-value theo **sự kiện**, không theo ngày.
- Với repo VN30F hiện tại: hiệu ứng nằm ở cấp chỉ số nên có thể xuất hiện trên VN30F1M. Nhưng đó là hiệu ứng nhiều ngày, không phải intraday, nên chỉ nên ghi vào `research/log.md`, không đưa vào bot.

**Kết luận: ĐÁNG KIỂM LẠI TRÊN KHO.** Thiết kế rẻ, có ngoài mẫu trước và sau, và làm được phía mua.

---

## 2. W3190951448 — "The Impact of the Introduction of Index Futures on the Daily Returns Anomaly in HOSE" (Truong & Friday; IJFS 9:43, 2021)

**Mẫu** (mục 4, tr. 6):
- VN30-Index ngày, 06/02/2012 → 31/12/2019, lấy từ hsx.vn. 1.973 quan sát (Bảng 4).
- Trước HĐTL: 1.373 quan sát (Bảng 6). Sau HĐTL (10/08/2017 → 31/12/2019): **599 quan sát, khoảng 2,4 năm** (Bảng 7).

**Mô hình** (PT 2–5):
- OLS / GARCH(1,1) / EGARCH(1,1) với biến giả từng ngày trong tuần (thứ Tư làm gốc), biến giả tháng Giêng, 1 trễ lợi suất (chọn theo AIC).
- Có biến tương tác ngày × sau HĐTL. Phương sai có biến giả theo ngày.

**Độ lớn:**
- Bảng 4: lợi suất trung bình ngày: thứ Hai −0,000117, thứ Ba −0,000081, thứ Tư 0,000571, thứ Năm −0,000279, thứ Sáu 0,000644.
- Bảng 5 (toàn mẫu):
  - OLS thứ Hai −0,000710 (t −2,18);
  - GARCH thứ Hai −0,000499 (z −1,66);
  - EGARCH có tương tác: thứ Hai −0,000578 (z −1,71), thứ Hai × sau HĐTL +0,000257 (z 1,79).
  - Bài viết "significant at the one percent level" cho thứ Hai trong GARCH/EGARCH (tr. 9), nhưng **z −1,66 / −1,71 chỉ có ý nghĩa ở mức 10 %**. Lời văn không khớp bảng.
- Bảng 6 (trước HĐTL): thứ Hai OLS −0,000928 (t −2,43); EGARCH −0,000637 (z −1,76).
- Bảng 7 (sau HĐTL): mọi hệ số ngày đều không có ý nghĩa ở mức 10 % trong GARCH/EGARCH. Riêng **OLS thứ Năm −0,001383 (t −2,26)**, ước lượng điểm còn **lớn hơn** giai đoạn trước.

**Lỗi kỹ thuật phát hiện được:**
- Bảng 7, cột GARCH(1,1): γ = **0,150000**, δ = **0,600000**, và mọi hệ số phương trình trung bình **trùng hệt cột OLS**. Đây là dấu hiệu GARCH **không hội tụ**: phần mềm trả về giá trị khởi tạo mặc định. Cột này vô nghĩa.
- Kết luận "hiệu ứng biến mất sau HĐTL" thực chất là "**không bác bỏ được trên 599 quan sát**", tức thiếu lực kiểm định. Chính tác giả thừa nhận (tr. 10): "increased volatility … reduced the power of statistical tests".
- **Bị chính nhóm tác giả bác:** bài 1 (2025), Bảng 6, giai đoạn 10/08/2017 → 2024 cho thứ Hai −0,00087 (z −2,97) và thứ Năm −0,00069 (z −2,39). Hiệu ứng ngày trong tuần **vẫn còn** sau khi có HĐTL.
- Cùng nghi vấn log10 (độ lệch chuẩn 0,004574).

**Chi phí:** không xét. **Ngoài mẫu:** không có. **Chiến lược:** không có, chỉ hồi quy.

**Đánh giá cho vnstock-dashboard:**
- Bài chỉ có giá trị như một nguồn gợi ý "thứ Hai/thứ Năm yếu hơn thứ Tư".
- Nếu muốn dùng để định thời điểm mua (ví dụ đặt lệnh mua chiều thứ Hai thay vì thứ Sáu), kiểm trực tiếp trên kho, chung một lần với bài 1.

**Kết luận: LOẠI.** Kết luận chính không được dữ liệu ủng hộ và bị bài 1 bác. GARCH ở Bảng 7 không hội tụ. Lời văn và bảng mâu thuẫn về mức ý nghĩa.

---

## 3. W4361274070 — "Overreaction in a Frontier Market: Evidence from HOSE" (Truong, Cao, Friday, Doan; IJFS 11:58, 2023)

**Mẫu** (mục 3.1, tr. 4–5):
- Giá **tháng** của "all stocks listed on the HOSE", tổng 392 mã, cùng VN-Index tháng. Lấy từ hsx.vn (truy cập 15/07/2021). Giai đoạn 05/01/2004 → 30/06/2021.
- Bảng 1 ghi số công ty niêm yết theo năm (năm 2021 là 392).
- **Không nói** có gồm mã đã huỷ niêm yết không. Nguồn hsx.vn cùng con số 392 = số đang niêm yết năm 2021 gợi ý **có thể có survivorship**.
- **Không nói** giá có điều chỉnh cổ tức/chia tách không. VN có rất nhiều đợt thưởng cổ phiếu, nên giá chưa điều chỉnh sẽ làm nhiễu danh mục "thua".
- Không lọc thanh khoản, không lọc trần/sàn.

**Quy tắc** (mục 3.2, tr. 6–7; mục 4.1, tr. 8):
- Lợi suất bất thường = lợi suất mã − lợi suất VN-Index (market-adjusted).
- Hình thành trong **1 tháng**: 10 mã AR cao nhất là "winner", 10 mã thấp nhất là "loser". Theo dõi 6 tháng sau.
- 30 kỳ không chồng lấn, mỗi kỳ 7 tháng. **n = 30**.
- Danh mục trọng số đều 10 mã.
- Lưu ý: "ACAR" trong PT 4 có hệ số 1/n, tức là **trung bình** AR các tháng, không phải cộng dồn. Kiểm: (−0,0134 + 0,0109)/2 = −0,00125 khớp Bảng 5 ghi −0,0012.

**Độ lớn:**
- Bảng 4: tháng hình thành winner +0,1017, loser −0,1178.

| Tháng | AR_L − AR_W | t |
|---|---|---|
| T+1 | −0,0094 | −1,25 |
| T+2 | **+0,0180** | **2,06** |
| T+3 | **+0,0217** | **2,43** |
| T+4 | 0,0024 | 0,30 |
| T+5 | 0,0025 | 0,39 |
| T+6 | 0,0041 | 0,47 |

- Bảng 5 (ACAR, thực chất là trung bình): T+3 0,0101 (t 2,41) … T+6 0,0065 (t 2,00).
- **Riêng phía MUA (loser), Bảng 4**, AR_L từng tháng: T+1 −0,0134, T+2 +0,0109, T+3 +0,0106, T+4 −0,0073, T+5 −0,0087, T+6 −0,0044.
  - **Cộng 6 tháng ≈ −1,23 % so với thị trường; cộng T+1..T+3 ≈ +0,81 %** (tính lại, đơn vị log, trước phí).
  - Chỉ ra lãi nếu né được T+1 và thoát đúng sau T+3, tức cửa sổ chọn sau khi biết.

**Chi phí:** chỉ nhắc chi phí tổ chức ~0,20 %/lệnh (0,15 % môi giới + 0,05 % phí, tr. 9), **không trừ vào kết quả**. **Ngoài mẫu:** không có. **Long-short:** khuyến nghị "bán winner, mua loser", nhưng **ở VN không bán khống được**.

**Đánh giá cho vnstock-dashboard:**
- **Tái lập dễ** với giá ngày ~1.100 mã. Cần:
  - giá **điều chỉnh** cổ tức/thưởng;
  - danh sách mã **đã huỷ niêm yết**;
  - lọc thanh khoản (GTGD tối thiểu);
  - đánh dấu mã chạm sàn/trần liên tiếp (không mua được thật).
- Mở rộng ra HNX/UPCoM; dùng thập phân vị thay vì top 10; danh mục chồng lấn hằng tháng (n ≈ 200 thay vì 30); kiểm thêm theo quy mô (bài tự nhận chưa kiểm).
- Rủi ro tự lừa:
  - n = 30;
  - danh mục 10 mã cực trị (thường là mã nhỏ, kém thanh khoản, chạm biên độ);
  - bid-ask bounce;
  - survivorship;
  - giá chưa điều chỉnh;
  - chỉ T+2/T+3 có ý nghĩa, còn T+1 ngược dấu.
- **Mâu thuẫn với bài 4** (momentum 1–90 ngày, contrarian không lãi) và với tóm tắt bài 5 (momentum ngắn hạn, đảo chiều trung hạn). Một bài kiểm duy nhất trên kho trả lời được cả ba: lợi suất mua nhóm thua/thắng theo kỳ hình thành 5 ngày, 1 tháng, 3 tháng × kỳ giữ 5 ngày đến 6 tháng, chỉ phía mua, sau phí.

**Kết luận: ĐÁNG KIỂM LẠI TRÊN KHO** (ưu tiên thấp, kỳ vọng thấp vì phía mua đơn lẻ gần như không có lãi). Lý do giữ: kiểm rẻ và cần để phân xử mâu thuẫn giữa bài 3, 4, 5.

---

## 4. W4301041590 — "Momentum and Contrarian Strategies Evidence in Vietnam Stock Market" (Thảo & Anh; Dalat Univ. J. Sci. 2(4):65–75, 2012) — **CHỈ TÓM TẮT**

**Theo tóm tắt và trang bài:**
- Giai đoạn 01/2007 → 03/2011, phương pháp Jegadeesh–Titman (1993).
- Momentum "works effectively" ở kỳ 1, 5, 10, 20, 60, 90 ngày; không chiến lược contrarian nào lãi có ý nghĩa.
- Lợi nhuận momentum giảm nhanh khi giữ lâu; tốt nhất là kỳ hình thành/giữ **5 ngày**.
- "Mua winner khối lượng cao, bán loser khối lượng cao" lãi hơn nhóm khối lượng thấp.

**Không rõ** (không có toàn văn): số mã, sàn, survivorship, độ lớn, t-stat, chi phí, long-short hay không, có bỏ khoảng giữa hình thành và giữ để tránh bid-ask bounce không.

**Đánh giá:**
- Mẫu ~4 năm gồm cả cú sập 2008 và thời biên độ/T+3 khác hiện nay.
- Momentum 5 ngày trên mã VN rất dễ bị ảnh hưởng bởi trần/sàn liên tiếp (giá "dính" trần kéo sang ngày sau, không mua được thật).
- Nếu là long-short thì không làm được ở VN.
- Tái lập dễ trên kho (giá + khối lượng ngày). Gộp vào bài kiểm chung nêu ở bài 3.

**Kết luận: THAM KHẢO.** Chỉ có tóm tắt, mẫu cũ và ngắn.

---

## 5. W7127306754 — "An integrated momentum strategy based on entropy and behavioral overreaction: Evidence from Vietnam" (Vu, Nguyen, Hoang; IMFI 23(1), 2026) — **CHỈ TÓM TẮT**

**Theo tóm tắt (OpenAlex/Semantic Scholar):**
- Giá và khối lượng của "all stocks listed on the VNINDEX", 01/2015 → 02/2025.
- Dùng entropy hoán vị (permutation entropy) để bắt mẫu hình ngắn hạn, kết hợp khung hình thành–giữ với "Continuing Overreaction" cho trung/dài hạn.
- Momentum ngắn hạn bền và gắn với mẫu hình giá/khối lượng ít phức tạp. Continuing Overreaction trung/dài hạn **âm** ở mọi kỳ, tức đảo chiều.
- **Backtest 01/2023 → 02/2025: Sharpe 3,96, so với 0,64 của VNINDEX mua-và-giữ.** Theo bài, kết quả "robust across alternative portfolio construction settings", và đến từ kiểm soát rủi ro giảm giá.

**Những gì brief yêu cầu soi nhưng KHÔNG kiểm được** (không có toàn văn):
- Giai đoạn 2023–25 là ngoài mẫu thật hay chỉ là giai đoạn kiểm sau khi đã chọn tham số trên 2015–2022? Không rõ.
- Chi phí giao dịch: không rõ.
- Số cấu hình đã thử (ngưỡng entropy, độ dài cửa sổ, kỳ hình thành/giữ, số mã): không rõ.
- Long-only hay long-short: không rõ.
- Survivorship: "all stocks listed on the VNINDEX" nhiều khả năng là các mã đang niêm yết lúc lấy dữ liệu. Không rõ.

**Cờ đỏ dựa trên tóm tắt:**
- Sharpe 3,96 trên **~26 tháng** cổ phiếu VN là quá cao để tin nếu chưa có chi phí và hiệu chỉnh nhiều phép thử.
- 26 tháng là quá ngắn (khoảng 26 điểm dữ liệu tháng). Khoảng tin cậy của Sharpe sẽ rất rộng.
- "Robust across alternative settings" mà không nêu số cấu hình gợi ý đã tìm nhiều cấu hình.

**Đánh giá cho vnstock-dashboard:**
- Ý tưởng lõi (momentum ngắn + đảo chiều trung hạn, có lọc theo khối lượng) tái lập được trên giá + khối lượng ngày.
- Entropy hoán vị là numpy thuần, không cần thư viện lớn.
- Phải kiểm bằng `validate_trades()` + `apply_selection_penalty` với `n_trials` trung thực.

**Kết luận: THAM KHẢO.** Không trích dẫn hay dựa vào con số Sharpe 3,96. Cần toàn văn (host `businessperspectives.org` phải được mở) mới đánh giá được đúng.

---

## 6. W4409853712 — "The Impact of Foreign Investors' Abnormal Trading on the Abnormal Returns of Banking Sector Stocks: The Case of Vietnam" (Dang, Le, Trinh; IJBS 26(1):1–17, 2025)

**Mẫu** (mục 3.2, tr. 8):
- 27 ngân hàng niêm yết HOSE + HNX, 2006–2023. Dữ liệu giá và khối lượng lấy từ HOSE/HNX.
- Survivorship: không bàn. Nhiều ngân hàng mới niêm yết 2017–2021 nên số sự kiện dồn về cuối mẫu (không rõ phân bố).

**Quy tắc** (mục 3.1, tr. 6–7):
- Sự kiện khi **NAV > 2,33**, với NAV = (TV_t − μ) / σ:
  - TV là khối lượng giao dịch của khối ngoại;
  - μ, σ tính trên 60 phiên trước (t−60 … t−1).
- Bốn loại sự kiện: mua bất thường, mua bất thường trong ngày mua ròng, bán bất thường, bán bất thường trong ngày bán ròng.
- Các sự kiện của cùng một mã cách nhau ≥ 30 phiên.
- Cửa sổ ước lượng [−65; −6], cửa sổ sự kiện [−5; +5], sau sự kiện [+6; +30].
- Lợi suất kỳ vọng: "market and risk-adjusted model" (AAR1) và mean-adjusted (AAR2). Kiểm bằng t-test và sign test.

**Độ lớn:**
- Bảng 2: mua bất thường 631 sự kiện, lợi suất ngày sự kiện trung bình 1,26 % (65 % dương); mua ròng 571 sự kiện, 1,41 %; bán bất thường 477, −0,05 %; bán ròng 432, −0,15 %.

| Bảng / loại | AAR1[0] | CAAR1[−5;−1] | CAAR1[0;5] | CAAR1[0;10] | CAAR1[0;30] |
|---|---|---|---|---|---|
| Bảng 3, mua (631) | **1,08 %** (t 12,41) | 0,62 % (t 3,94) | 1,07 % | 0,94 % | 1,61 % (t 10,30; sign 3,31) |
| Bảng 4, mua ròng (571) | **1,19 %** | 0,78 % | 1,14 % | 1,01 % | 1,47 % |
| Bảng 5, bán (477) | −0,01 % (không ý nghĩa) | | −0,21 % (sign −2,61) | −0,47 % (t −2,25) | +0,34 % (t 1,64) |
| Bảng 6, bán ròng (432) | −0,07 % | | | −0,56 % (t −2,44) | +0,35 % (không ý nghĩa) |

Thêm: Bảng 3 AAR1[1] = 0,17 % (t 1,92; sign 0,84); Bảng 5 AAR1[1] = +0,24 % (t 2,67), AAR1[4] = −0,25 % (t −2,84); Bảng 6 AAR1[1] = +0,26 %.

**Phần giao dịch được** (tính lại = CAAR − AAR[0], vào lệnh ở giá đóng cửa ngày 0 sau khi biết khối ngoại mua):

| Loại | [1;5] | [1;10] | [1;30] |
|---|---|---|---|
| Mua | −0,01 % | −0,14 % | **+0,53 %** |
| Mua ròng | −0,05 % | −0,18 % | +0,28 % |
| Bán | | **−0,46 %** | |

- Với tín hiệu mua: ~0,3–0,5 % trong 30 phiên, trước phí, chưa có t-stat. **Gần như bằng chi phí khứ hồi.**
- Với tín hiệu bán: −0,46 % trong 10 phiên. Không bán khống được, nhưng dùng làm **bộ lọc thoát/né** được.
- Giá đã chạy trước sự kiện (CAAR[−5;−1] dương), phù hợp với khối ngoại là "positive feedback trader". Chiều nhân quả ngày 0 (khối ngoại mua vì giá tăng hay giá tăng vì khối ngoại mua) không tách được.

**Chi phí:** không xét. **Ngoài mẫu:** không có. **Chiến lược:** không có, chỉ là event study. Theo hàm ý, phía mua là "tham khảo" hành vi khối ngoại.

**Đánh giá cho vnstock-dashboard:**
- **Tái lập dễ.** Kho có dòng ngoại ngày cho mọi mã, nên mở rộng được ra ngoài nhóm ngân hàng.
- Điều kiện tái lập:
  - tách khối lượng **mua** và **bán** của khối ngoại;
  - dùng cửa sổ chuẩn hoá 60 phiên **không gồm ngày t**;
  - tính lợi suất **từ t+1**.
- Rủi ro tự lừa:
  - phần lớn hiệu ứng nằm ở ngày 0 (không giao dịch được);
  - bài trình bày lợi suất ngày sự kiện như thể là tín hiệu;
  - sign test và t-test mâu thuẫn ở nhiều ngày (ví dụ Bảng 5 ngày 1: t +2,67 nhưng sign −2,33);
  - mẫu ngân hàng chịu ảnh hưởng room ngoại (gần đầy) nên có thể không khái quát được.

**Kết luận: THAM KHẢO.** Phía mua sau khi trừ ngày 0 không còn edge đáng kể. Kiểm rẻ, có thể giữ ý "bán bất thường ⇒ −0,46 %/10 phiên" làm bộ lọc rủi ro.

---

## 7. W7128208330 — "Performance of Fixed Moving Average and Bandwidth Trading Rules in Frontier and Emerging Stock Markets" (Nguyen H. Hung, Bui Giang, Thien Chi; Adv. Appl. Stat. 92(9):1345–1370, 2025)

**Mẫu** (mục 3.1, tr. 1351–1353):
- Đóng cửa ngày **VN-Index** (nguồn CafeF), SET và IDX (investing.com), 31/07/2000 → 31/12/2019.
- Hai giai đoạn: 2000–2007 và 2008–2019.
- VN-Index có 4.693 quan sát. Lợi suất ngày trung bình toàn mẫu 0,000479; giai đoạn 2 chỉ 0,0000120.

**Quy tắc** (mục 3.2, tr. 1353–1354):
- Bốn quy tắc: FMA(1,50,0), FMA(1,150,0), FMA(5,150,0), FMA(1,50,0,01) với dải băng 1 %.
- Cắt lên là mua (long), cắt xuống là **bán (short)**. Giữ cố định 10 ngày.
- "Net return" = (Buy − Sell)/2 − 1 % phí khứ hồi.
- So với lợi suất 10 ngày của mua-và-giữ bằng paired t-test.
- Không rõ lợi suất 10 ngày có tính cả ngày phát tín hiệu không (rủi ro look-ahead).

**Độ lớn (Bảng 1, VN-Index toàn mẫu):**

| Quy tắc | N mua | Buy | Sell | Buy−Sell | Net |
|---|---|---|---|---|---|
| FMA(1,50,0) | 100 | 0,0258 | −0,0214 | 0,0472 | 0,0136 |
| FMA(1,50,0,01) | 47 | 0,0294 | −0,0362 | 0,0656 | 0,0228 |
| FMA(5,150,0) | | | | | −0,0046 |

Lợi suất mua-và-giữ 10 ngày: 0,00418.

Bảng 3 (2008–2019): FMA(1,50,0) Buy 0,0232, Net 0,0149; FMA(1,50,0,01) Buy 0,0278 (N = 96), Net 0,0171; mua-và-giữ 10 ngày 0,000253.

**Mâu thuẫn nội tại** (đủ để loại bài):
- **Tóm tắt nói** "post-2008, most FMA rules underperformed the buy-and-hold strategy". **Bảng 3** lại cho 3/4 quy tắc có Net > mua-và-giữ, và văn bản tr. 1359 cũng nói vậy.
- **Số tín hiệu không cộng lại được:**
  - FMA(1,50,0,01): toàn mẫu 47, nhưng 13 + 96 = 109 ở hai giai đoạn;
  - FMA(1,50,0): 100 so với 59 + 66 = 125.
- **Văn bản giai đoạn 1** (tr. 1358) chép lại số toàn mẫu (2,94 % / −3,62 % / 6,56 %), trong khi Bảng 2 ghi 4,56 % / −4,92 % / 9,48 %.
- Bảng 3: thống kê t của FMA(5,150,0) **trùng hệt** FMA(1,150,0), có vẻ là chép dán.
- Bảng IDX 2008–2019: "Average" Sell = 0,653362, vô lý.
- Mọi t-stat đều âm kể cả khi Buy > mua-và-giữ, dấu không nhất quán.
- Đoạn chống dò dữ liệu (tr. 1352) chỉ là "kiểm trên 3 thị trường + 2 giai đoạn". Không hiệu chỉnh nhiều phép thử. Dải băng 1 % và giữ 10 ngày lấy theo Hudson.

**Chi phí:** 1 % khứ hồi, có xét. **Ngoài mẫu:** chỉ chia giai đoạn. **Long-short trên chỉ số:** VN-Index không giao dịch được trực tiếp trước khi có ETF (2014) và HĐTL (2017), và không bán khống được.
- Thêm nữa, tự tương quan của VN-Index thời 2000–2007 (ít mã, biên độ hẹp, giá "đứng") làm MA ngắn trên chỉ số trông có lãi mà không tái hiện được bằng rổ cổ phiếu thật.

**Đánh giá cho vnstock-dashboard:**
- Phía mua FMA(1,50) trên VN-Index/VN30 cực dễ tự kiểm trên kho (hoặc trên ETF E1VFVN30 để có giá giao dịch được).
- Không cần, và không nên, dựa vào số của bài này.

**Kết luận: LOẠI** (bài yếu). Bảng và văn bản mâu thuẫn, số tín hiệu không khớp giữa các giai đoạn, có bảng chép dán, chiến lược long-short trên chỉ số không giao dịch được.

---

## Gợi ý một bài kiểm duy nhất trên kho (gộp bài 1, 2, 3, 4, 5, 6)

1. **Lịch**: từ VN-Index 2001–2026 và VN30 2012–2026, đo lợi suất PRE2/PRE5/POST theo **sự kiện Tết** và theo ngày trong tuần.
   - p-value hoán vị trên sự kiện.
   - Giai đoạn 2001–2011 và Tết 2025–2026 làm ngoài mẫu so với bài 1.
   - Thực thi qua ETF VN30.
2. **Momentum/đảo chiều chéo mã**:
   - kỳ hình thành {5 ngày, 1 tháng, 3 tháng} × kỳ giữ {5 ngày, 1, 2, 3, 6 tháng};
   - chỉ phía mua (thập phân vị thắng / thập phân vị thua);
   - giá điều chỉnh, gồm mã huỷ niêm yết, lọc GTGD, loại mã kẹt trần/sàn;
   - trừ phí 0,3–0,5 % khứ hồi; ghi `n_trials` thật.
3. **Dòng ngoại**: sự kiện NAV > 2,33 cho mọi mã, lợi suất từ t+1. Dùng chiều bán làm bộ lọc thoát.
