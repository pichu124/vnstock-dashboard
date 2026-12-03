# Nhật ký nghiên cứu: đăng ký trước, rồi mới chạy

Mỗi kiểm định được ghi ở đây **trước khi** chạy trên dữ liệu thật. Sau khi xem kết quả thì không sửa phần
"Đăng ký" nữa, chỉ thêm phần "Kết quả" bên dưới. Kết quả âm cũng ghi. Muốn thử biến thể mới thì mở mục
mới và cộng thêm vào `n_trials`.

Nguồn tài liệu: `docs/research/TONG-QUAN-TAI-LIEU-2026-12.md` (§2 năm bài học, §6 cách kiểm).

**Sổ đếm phép thử dùng để quyết định (cộng dồn toàn nhật ký): `n_trials = 2`** (T1-H1, T1-H2).

---

## T1 — Hiệu ứng trước Tết (đăng ký 03/12/2026, chưa chạy trên dữ liệu thật)

Bài gốc: W4413220898 (Truong, Friday, Nguyen; JRFM 18(8):448, 2025). Mẫu bài: VN30, 06/02/2012 → 31/12/2024,
khoảng 12 kỳ Tết. Ghi chú đọc toàn văn: `docs/research/doc-toan-van-ngan-han.md` mục 1.

Script: `scripts/research_pre_tet.py`. Test trên dữ liệu giả: `tests/test_research_pre_tet.py`.

### Quy tắc (đóng băng, lấy nguyên từ bài, không tối ưu)

- **T−1** = phiên giao dịch cuối cùng có ngày **trước** mùng 1 Tết (âm lịch Việt Nam; bảng ngày cứng trong script).
- **Mua** đóng cửa phiên **T−6**, **bán** đóng cửa phiên **T−1** ⇒ ăn lợi suất 5 phiên T−5…T−1 (đúng PRE5 của bài).
- Chỉ chiều mua. Ngoài 5 phiên đó cầm tiền mặt (lãi 0, không cộng lãi tiền gửi).
- Công cụ: chỉ số giá (không gồm cổ tức; 5 phiên nên bỏ qua được). Thực thi thật sẽ qua ETF VN30.
- **Phí khứ hồi 0,4 %** (trừ thẳng 0,004 vào lợi suất thường của mỗi lần).

### Mẫu

| Mẫu | Chuỗi | Kỳ Tết | Vai trò |
|---|---|---|---|
| **S2 — ngoài mẫu, trước bài** | VNINDEX | 2001 → 2011 (≈ 11 kỳ) | **Dùng để quyết định** (H1, H2) |
| S1 — tái lập trong mẫu | VN30 | 2013 → 2024 (12 kỳ; Tết 2012 rơi trước ngày đầu mẫu bài) | Chỉ mô tả + kiểm nghi vấn log10 |
| S3 — ngoài mẫu, sau bài | VN30 và VNINDEX | 2025, 2026 | Chỉ mô tả (2 kỳ, không đủ để kiểm định) |
| S4 — paper | VN30 + E1VFVN30 | 2027 (mùng 1 = 06/02/2027) | Ghi giá vào nhật ký này theo đúng quy tắc trên |

HOSE những năm 2000–2002 chưa giao dịch mọi ngày (vài phiên mỗi tuần), nên 5 phiên ở S2 đầu mẫu kéo dài hơn một
tuần lịch. **Không loại** các kỳ này; báo cáo in độ dài lịch của từng lần nắm giữ để người đọc tự thấy.

Một kỳ bị **bỏ** (có ghi lý do trong báo cáo) chỉ khi:
- thiếu dữ liệu, không đủ 6 phiên tính đến T−1;
- phiên T−1 cách mùng 1 hơn 10 ngày lịch (thiếu dữ liệu quanh Tết);
- không thấy kỳ nghỉ, tức phiên sau T−1 cách T−1 dưới 3 ngày lịch.

**S2 phải đủ cả 11 kỳ (2001–2011) mới ra kết luận.** Thiếu dù một kỳ thì H1/H2 ghi "không đủ dữ liệu" và bổ sung
bằng CSV. Không quyết trên mẫu đã co lại.

### Thước đo của mỗi kỳ

- `R` = đóng cửa T−1 / đóng cửa T−6 − 1 (lợi suất thường, trước phí).
- `X` (vượt mức trôi): `X = ln(1 + R) − 5·μ`. Trong đó μ là trung bình lợi suất log **ngày** của chính chuỗi đó, tính
  trên cùng giai đoạn mẫu, bỏ mọi phiên nằm trong cửa sổ [T−5, T+5] của bất kỳ kỳ Tết nào (kể cả kỳ bị bỏ). Đây là chuẩn "cầm chỉ số
  một tuần bình thường".
- `N` (ròng): `N = R − 0,004`. Đây là chuẩn "cầm tiền mặt".

Chuẩn trọng số bằng nhau (§6.6 của tổng quan) không áp dụng ở T1, vì T1 là định thời điểm trên chỉ số, không phải
chọn mã.

### Giả thuyết dùng để quyết định (một phía, chỉ trên S2)

- **H1** (có dị thường): trung bình `X` > 0.
- **H2** (giao dịch được sau phí): trung bình `N` > 0.

### Kiểm định

- **Sign-flip** trên dãy theo kỳ (mỗi Tết một số, không dùng dãy ngày, để tránh t-stat bị thổi lên do tương quan
  trong cùng một kỳ):
  - n ≤ 16: liệt kê đủ 2ⁿ cách lật dấu (chính xác);
  - n > 16: lật ngẫu nhiên 20.000 lần, hạt giống cố định.
- **Tự tương quan:** báo ρ₁ của dãy theo kỳ. Nếu |ρ₁| > 2/√n thì chạy thêm sign-flip theo khối 2 kỳ liền nhau và lấy
  p lớn hơn.
- **Placebo ngày ngẫu nhiên** (chỉ cho H1): rút 20.000 bộ, mỗi bộ n "Tết giả", tức n phiên kết thúc ngẫu nhiên, có lặp,
  trong các phiên cách mọi kỳ Tết thật hơn 10 phiên. Mỗi bộ tính trung bình `X`. Khi đó
  `p = (1 + số bộ ≥ thực) / (1 + 20.000)`.
- **p cuối của H1** = max(p sign-flip, p khối nếu có, p placebo); placebo không tính được thì H1 không đạt. **p cuối của H2** = max(p sign-flip, p khối nếu có).

### Luật quyết định

- **ĐẠT** khi p cuối của H1 × `n_trials` < 0,1 **và** p cuối của H2 × `n_trials` < 0,1, với `n_trials` = 2. Nghĩa là
  cả hai p < 0,05.
- **KHÔNG ĐẠT** thì ghi kết quả, dừng T1 và không chỉnh cửa sổ (không thử PRE2, PRE3…). Paper Tết 2027 vẫn ghi nhật ký
  vì không tốn gì.
- ĐẠT cũng **không** có nghĩa là dùng tiền thật ngay. Cần thêm S3 (2025, 2026) cùng dấu và paper 2027 dương, rồi
  user mới quyết.

### Tái lập S1, kiểm nghi vấn log10 (không dùng để quyết định)

Tính trên VN30, 06/02/2012 → 31/12/2024. Với lợi suất ngày theo cả ln lẫn log10, tính SD, min, max, cùng trung bình
lợi suất ngày ở các phiên PRE2 và PRE5. So với Bảng 1 của bài:
- SD 0,0052; min −0,0302; max 0,0225;
- PRE2 0,0031; PRE5 0,0023.

Đơn vị nào cho SD lệch ≤ 15 % so với 0,0052 thì kết luận đó là đơn vị bài đã dùng. Nếu là log10 thì mọi con số "%"
của bài phải nhân khoảng 2,303.

### Dữ liệu

- Kho chỉ có VNINDEX từ 02/01/2024 (updater không tải ngược). Script lấy phần cũ từ nguồn qua
  `vnstock_updater._fetch_prices`, nguồn do `VNSTOCK_SOURCE` quyết, và **chỉ giữ trong bộ nhớ, không ghi kho**.
  Phần chồng với kho được đối chiếu và báo trung vị lệch.
- Chuỗi có phiên nào giá nhảy |ln(c_k/c_{k−1})| > 0,5 thì bị bỏ cả chuỗi, vì đó là dấu hiệu sai đơn vị hoặc sai
  định dạng số (CSV tiếng Việt ghi "1.041,33").
- Nguồn không có đủ năm cũ thì được thay bằng CSV ngoài (ví dụ investing.com) qua `--csv MÃ=đường_dẫn`, quy tắc
  giữ nguyên. Báo cáo phải ghi rõ nguồn của từng chuỗi. Nếu không có cả hai, H1/H2 ghi "không đủ dữ liệu",
  **không** thay mẫu khác.

Sửa trước khi chạy (03/12/2026, sau review code, chưa ai xem dữ liệu thật): thêm luật "S2 đủ 11 kỳ", luật bỏ
chuỗi có bước nhảy, μ và placebo bỏ cửa sổ của cả kỳ bị bỏ, placebo không tính được thì H1 không đạt. Không đổi
quy tắc, mẫu, phí hay ngưỡng quyết định.

### Kết quả (chạy 🖥️ desktop 03/12/2026, commit `9bcd3e4`)

**KẾT LUẬN: KHÔNG ĐẠT.** Theo luật đã đăng ký: dừng T1, không thử cửa sổ khác (PRE2, PRE3…), không gộp mẫu sau khi
đã xem kết quả. Paper Tết 2027 vẫn ghi nhật ký (không tốn gì) nhưng không phải tín hiệu dùng tiền.

Dữ liệu: VNINDEX từ nguồn 28/07/2000 → 03/12/2026 (6.377 phiên, lệch kho 0,00 % trên 725 phiên chồng). VN30 từ
nguồn chỉ có từ 11/05/2020.

**S2 — VNINDEX Tết 2001–2011 (dùng để quyết định), n = 11:**

| | TB | Số kỳ > 0 |
|---|---|---|
| R (thô) | +2,43 % | |
| X (vượt mức trôi; μ = +0,0376 %/ngày) | +2,16 % | 7/11 |
| N (ròng sau phí 0,4 %) | +2,03 % | |

| Giả thuyết | sign-flip | placebo | p cuối | p × 2 |
|---|---|---|---|---|
| H1: TB X > 0 | 0,0674 | 0,0746 | 0,0746 | **0,149** |
| H2: TB N > 0 | 0,0830 | — | 0,0830 | **0,166** |

ρ₁ = −0,31 (ngưỡng ±0,60) nên không cần lật theo khối. Chiều dương nhưng không đủ mạnh trên 11 kỳ. Trung bình bị
kéo bởi vài kỳ lớn: 2008 +10,8 %, 2001 +8,6 %, 2004 +5,8 %. Có 4/11 kỳ âm sau phí.

**S1 — tái lập VN30 2013–2024:** không làm được trọn. Nguồn chỉ có VN30 từ 05/2020, nên chỉ còn 4 kỳ (2021–2024),
TB N +1,47 %, 3/4 dương. Kỳ 2021 kéo dài 22 ngày lịch: nguồn thiếu phiên quanh Tết 2021 (năm 2020 và 2021 chỉ có
235–236 phiên ở cả VNINDEX lẫn VN30, thay vì khoảng 250). Chỉ để tham khảo.

**Nghi vấn log10: gần như chắc chắn ĐÚNG.**
- Đo trên VN30 2020–2024 (chỉ phần nguồn có, n = 1.133).
- SD tính bằng log10 là 0,0056, so với 0,0052 của bài; tính bằng ln là 0,0129.
- Max tính bằng log10 là 0,0225, **trùng khít** max trong Bảng 1 của bài.

⇒ Mọi con số "%" của bài W4413220898 thấp hơn thực khoảng 2,3 lần; hệ số t/z không đổi.

**S3 — Tết 2025–2026 (mô tả):** cả hai kỳ dương. VN30 N lần lượt +1,44 % / +3,46 %; VNINDEX N +0,88 % / +3,51 %.
Không gộp vào S2 vì luật đăng ký trước không cho.

Ghi chú kỹ thuật: lệnh `Get-Content` của PowerShell 5 đọc file UTF-8 không có BOM thành chữ lỗi; xem file báo cáo
bằng `Get-Content -Encoding utf8`.

---

## T2 — Walk-forward chọn quy tắc (bước 0: kiểm kê dữ liệu, 03/12/2026)

Bài gốc: W4318571783 (Nguyen 2022, Applied Finance Letters 11). Ghi chú đọc: `docs/research/doc-toan-van-trung-dai-han.md`
mục 1. Ngoài mẫu sạch tự nhiên: 7/2022 → nay.

**Chưa đăng ký thiết kế.** Kho chưa có sẵn hai biến của bài theo thời điểm:
- vốn hoá lịch sử (SIZE): chỉ có số CP hiện tại;
- vốn chủ sở hữu năm t−1 (BM): `fundamentals_history` chỉ có từ 08/2025.

Vì vậy bước 0 chạy `scripts/research_wf_inventory.py`. Script chỉ **đếm độ phủ dữ liệu**: số mã có giá, có thanh
khoản, đủ lịch sử ở từng tháng 6, mã ngừng giao dịch, sự kiện quyền, và bảng cân đối năm từ nguồn. Script **không
tính lợi suất** của bất kỳ quy tắc nào, nên thiết kế chốt sau bước này vẫn là đăng ký trước. `n_trials` không đổi.

### Kết quả bước 0

*(chưa chạy)*

