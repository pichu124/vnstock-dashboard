# Nhật ký nghiên cứu: đăng ký trước, rồi mới chạy

Mỗi kiểm định được ghi ở đây **trước khi** chạy trên dữ liệu thật. Sau khi xem kết quả thì không sửa phần
"Đăng ký" nữa, chỉ thêm phần "Kết quả" bên dưới. Kết quả âm cũng ghi. Muốn thử biến thể mới thì mở mục
mới và cộng thêm vào `n_trials`.

Nguồn tài liệu: `docs/research/TONG-QUAN-TAI-LIEU-2026-12.md` (§2 năm bài học, §6 cách kiểm).

**Sổ đếm phép thử dùng để quyết định (cộng dồn toàn nhật ký): `n_trials = 6`** (T1-H1, T1-H2, T2-H1, T2-H2,
T3-H1, T3-H2).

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

### Kết quả bước 0 (🖥️ desktop 03/12/2026, commit `34368ea`)

- **Giá:** 1.555 mã. Mã đạt thanh khoản (GTGD TB20 ≥ 5 tỷ) ở từng tháng 6:

  | Năm | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
  |---|---|---|---|---|---|---|---|---|---|---|
  | Số mã | 84 | 79 | 79 | 123 | 233 | 201 | 225 | 240 | 197 | 167 |

  Phần lớn mã này đủ 24 tháng lịch sử để tính BETA.
- **Mã ngừng giao dịch:** chỉ có mã có bar cuối từ 2022 trở đi (296 mã, 34 mã từng đạt thanh khoản). Mã huỷ niêm yết
  trước 2022 **không có trong kho**, nên mẫu trong giai đoạn 2017–2021 (dùng để chọn quy tắc) thiên lệch người sống
  sót. Giai đoạn ngoài mẫu (7/2022 → nay) giữ được mã ngừng giao dịch.
- **Số CP hiện tại** (`issue_share`): 1.652 mã.
- **Sự kiện quyền:** 7.305 dòng loại `bonus` nhưng chỉ 127 dòng cổ tức tiền ⇒ không dựng lại được giá chưa điều
  chỉnh.
- **Bảng cân đối năm từ nguồn:** có "Charter capital", "Owners' equity" (VCB chỉ có "Equity"), từ 2004–2009 đến
  2025.

## T2 — Walk-forward chọn quy tắc: ĐĂNG KÝ (03/12/2026, chưa chạy trên dữ liệu thật)

Script: `scripts/research_walk_forward.py`. Test trên dữ liệu giả: `tests/test_research_walk_forward.py`.
`n_trials` cộng dồn: 2 (T1) + 2 (T2-H1, T2-H2) = **4**.

### Mốc thời gian

- **Lập danh mục:** phiên cuối tháng 6 mỗi năm t, từ 2017 đến 2026.
- **Ngoài mẫu:** 7/2022 → tháng trọn cuối cùng có dữ liệu. Gồm 4 năm trọn (lập 6/2022, 6/2023, 6/2024, 6/2025) và
  phần đã trôi của năm lập 6/2026.
- **Trong mẫu cho năm ngoài mẫu t:** 5 lần lập t−5 … t−1, tức 60 tháng giữ liền trước 7/t. Không dùng tháng nào từ
  7/t trở đi.

### Vũ trụ mã ở mỗi lần lập

Mã cổ phiếu 3 chữ trong kho, sàn nào cũng được, phải thoả **đủ** các điều kiện:
- có bar trong tháng 6/t và GTGD TB 20 phiên tính đến phiên đó ≥ **5 tỷ**;
- có `issue_share`;
- vốn chủ sở hữu năm tài chính t−1 > 0;
- có giá cuối 6/t−1 và cuối 5/t (MOM);
- có ≥ 24 lợi suất tháng trong 60 tháng tính đến 6/t (BETA).

### Biến (theo bài, có hai xấp xỉ bắt buộc do dữ liệu)

- **SIZE** = giá điều chỉnh cuối 6/t × 1000 × `issue_share` (số CP **hiện tại**).
  - Đúng với cổ phiếu thưởng/chia tách, là loại sự kiện chiếm đa số ở VN.
  - Lệch khi có cổ tức tiền (giá điều chỉnh thấp hơn nên vốn hoá bị đánh giá thấp) và khi phát hành thu tiền như
    quyền mua hay riêng lẻ (bị đánh giá cao).
  - Có look-ahead nhẹ: dùng số CP của tương lai. Mức lệch lớn nhất ở các lần lập trong mẫu cũ.
- **BM** = vốn chủ sở hữu năm tài chính t−1 ("Owners' equity", không có thì lấy "Equity") / (giá điều chỉnh cuối
  12/t−1 × 1000 × `issue_share`). Cùng xấp xỉ mẫu số như SIZE. BCTC năm t−1 dùng vào 6/t, tức trễ 6 tháng như bài.
- **MOM** = giá cuối 5/t / giá cuối 6/t−1 − 1 (bỏ tháng 6).
- **BETA** = b₀ + b₁ trong hồi quy lợi suất tháng của mã theo lợi suất VNINDEX cùng tháng và tháng trước (Dimson),
  trên tối đa 60 tháng, tối thiểu 24 tháng.
- Mỗi biến chia **tercile** (1 = thấp, 3 = cao) trên vũ trụ của lần lập đó.
- **66 quy tắc** = 12 quy tắc một chiều (4 biến × 3 tercile) + 54 quy tắc giao hai chiều (6 cặp biến × 9 ô).
  Quy tắc có < 3 mã ở một lần lập thì coi là rỗng ở lần đó.

### Danh mục

- Mỗi quy tắc: **trọng số bằng nhau lúc mua, giữ nguyên 12 tháng** (tái cân bằng mỗi năm một lần). Giá tháng là
  đóng cửa phiên cuối tháng.
- Mã ngừng giao dịch giữa năm: đứng giá bar cuối (lợi suất 0) tới hết năm.
- **Chọn quy tắc** cho năm ngoài mẫu t: xếp 66 quy tắc theo lợi suất tháng trung bình trong 60 tháng trong mẫu
  (bỏ quy tắc có < 36 tháng hợp lệ), lấy **top 7**.
- **Danh mục chiến lược** năm t = trung bình lợi suất tháng của 7 danh mục quy tắc đó (lập ở 6/t), bỏ quy tắc rỗng.
  Bài không nói rõ là gộp hay hợp mã; tôi chọn trung bình theo kiểu Cooper et al. 2005 và chốt luôn ở đây.
- **Phí:** 0,4 % trừ vào tháng 7 mỗi năm, coi như thay toàn bộ danh mục (thận trọng). Áp cho cả chiến lược lẫn
  chuẩn EW.

### Chuẩn so sánh

- **EW:** trọng số bằng nhau toàn vũ trụ của lần lập đó, cùng cách giữ, cùng phí.
- **VNINDEX:** chỉ số giá (từ nguồn, giữ trong bộ nhớ), không trừ phí.

### Giả thuyết (một phía, trên chuỗi lợi suất tháng ngoài mẫu)

- **H1:** TB(chiến lược − EW) > 0. Câu hỏi: chọn quy tắc có hơn mua đều cả vũ trụ thanh khoản không?
- **H2:** TB(chiến lược − VNINDEX) > 0. Câu hỏi: có hơn mua chỉ số không?

### Kiểm định và luật quyết định

- Sign-flip 20.000 lần (hạt giống cố định) trên chuỗi chênh lệch tháng.
- Báo ρ₁. Nếu |ρ₁| > 2/√n thì chạy thêm sign-flip theo khối 3 tháng và lấy p lớn hơn.
- **ĐẠT** khi cả hai p × 4 < 0,1, tức p < 0,025.
- KHÔNG ĐẠT thì ghi kết quả và dừng. Không thử biến thể của bài: cửa sổ 3/7/10 năm, top 4/10, xếp theo Sharpe, ngưỡng
  thanh khoản khác.

### Báo cáo mô tả (không dùng để quyết định)

Báo cáo in thêm các thông tin sau, chỉ để đọc:
- lợi suất theo từng năm ngoài mẫu;
- 7 quy tắc được chọn mỗi năm, và bao nhiêu quy tắc chứa SIZE1;
- số mã trung bình trong danh mục;
- tỉ lệ trùng của tercile SIZE ở lần lập 6/2026 khi tính theo số CP hiện tại so với vốn góp năm 2025 / 10.000 (kiểm
  độ xấp xỉ).

### Dữ liệu

- Bảng cân đối năm lấy từ nguồn cho mọi mã từng đạt thanh khoản ở một tháng 6 trong 2017–2026.
- Kết quả lưu cache ngoài kho (`~/vnstock_research/wf_bs_cache.json`), chạy lại không phải tải lại.
- VNINDEX lấy từ nguồn, giữ trong bộ nhớ.
- Không ghi gì vào `data_warehouse`.

Sửa trước khi chạy (03/12/2026, sau review code, chưa ai xem dữ liệu thật):
- Nguồn trả bảng cân đối rỗng thì **không** ghi cache, mã tính là thiếu. Gặp 20 mã rỗng liền thì hỏi VCB; VCB cũng
  rỗng thì dừng tải.
- Mã thiếu BCTC chia làm hai nhóm:
  - **Đã ngừng giao dịch** (bar cuối cũ hơn 60 ngày so với phiên cuối của kho): nguồn thường không còn BCTC. Nhóm
    này bị loại khỏi vũ trụ, báo cáo liệt kê tên, và ghi nhận đây là thiên lệch người sống sót ở giai đoạn ngoài mẫu.
  - **Còn giao dịch:** nếu thiếu > 5 % số mã còn giao dịch cần BCTC thì **không ra kết luận**. Chạy lại để tải tiếp;
    sau 2 lượt mà vẫn thiếu > 5 % thì T2 dừng, ghi "không đủ dữ liệu". Không nới ngưỡng.
- BETA chỉ dùng tháng có bar ở **cả** tháng đó lẫn tháng trước, để không gộp nhiều tháng thành một.
- GTGD bỏ qua phiên thiếu khối lượng.
- Cả 7 quy tắc rỗng thì cầm tiền, không trừ phí.
- Tháng trọn cuối cùng lấy theo phiên cuối trong kho: phải là ngày 25 trở đi mới tính trọn tháng đó. VNINDEX cũng
  cắt ở đúng phiên cuối đó.
- Báo cáo in trung vị BM mỗi lần lập để soi đơn vị BCTC.

Không đổi quy tắc, vũ trụ, phí, chuẩn hay ngưỡng quyết định.


### Kết quả (chạy 🖥️ desktop 03/12/2026, commit `3a31f5e`)

**KẾT LUẬN: KHÔNG ĐẠT.** Theo luật đã đăng ký: ghi kết quả và dừng T2. Không thử cửa sổ 3/7/10 năm, top 4/10, xếp theo
Sharpe hay ngưỡng thanh khoản khác.

**Dữ liệu đủ để ra kết luận:**
- Cần BCTC năm của 370 mã, thiếu 10. Cả 10 mã đều đã ngừng giao dịch: AMD, BII, CEE, FLC, GAB, HAI, KLF, KSH, ROS,
  VOC. Số mã còn giao dịch bị thiếu BCTC là **0**.
- SIZE tính theo số CP hiện tại trùng 99 % tercile với SIZE tính theo vốn góp 2025 / 10.000 (lần lập 6/2026), nên
  xấp xỉ dùng được.
- Trung vị BM mỗi lần lập nằm trong 0,49–1,26, nghĩa là đơn vị BCTC khớp.
- Vũ trụ mỗi lần lập: 56–235 mã.

**Ngoài mẫu 07/2022 → 11/2026, 53 tháng.** Năm lập 2026 mới có 5 tháng.

| Năm lập | Chiến lược | EW | VNINDEX |
|---|---|---|---|
| 2022 | −2,92 % | −7,96 % | −6,46 % |
| 2023 | +4,74 % | +16,34 % | +11,17 % |
| 2024 | +0,90 % | −2,56 % | +10,50 % |
| 2025 | +13,58 % | +6,14 % | +35,17 % |
| 2026 (5 tháng) | −14,03 % | −16,45 % | −11,15 % |
| **Cộng dồn** | **+0,18 %** | **−7,48 %** | **+38,00 %** |

| Giả thuyết | n | TB/tháng | SD | ρ₁ | p cuối | p × 4 |
|---|---|---|---|---|---|---|
| H1: chiến lược − EW > 0 | 53 | +0,19 % | 1,82 % | +0,20 | 0,2254 | **0,90** |
| H2: chiến lược − VNINDEX > 0 | 53 | −0,47 % | 3,95 % | −0,15 | 0,8021 | **3,21** |

|ρ₁| đều dưới ngưỡng 2/√53 ≈ 0,27, nên không cần lật theo khối.

**Đọc thêm (mô tả, không dùng để quyết định):**
- Chiến lược nhỉnh hơn EW (+0,19 %/tháng), nhưng chênh lệch này hoàn toàn nằm trong nhiễu (p 0,23).
- Không quy tắc nào chứa SIZE1 được chọn (0/35). Quy tắc hay được chọn nhất là SIZE3∧BM3, có mặt 4/5 năm. Kết quả
  này **ngược** với bài gốc: ở đó quy tắc được chọn gần như luôn chứa SIZE1 (48 lần, Bảng 2B). Khả năng cao là do vũ
  trụ ở đây đã lọc thanh khoản ≥ 5 tỷ, còn bài gốc thì không. Đúng như ghi chú đọc bài đã dự báo: sau bộ lọc thanh
  khoản và chuẩn EW, mức vượt chuẩn còn lại nhỏ hoặc bằng 0.
- **VNINDEX vượt EW của vũ trụ thanh khoản tới 45 điểm % cộng dồn** trong giai đoạn này. Nhóm vốn hoá rất lớn kéo
  chỉ số. Mọi danh mục trọng số bằng nhau đều khó qua H2 trong giai đoạn 2022–2026. Đây là sự thật đã biết **trước**
  khi đăng ký T3, nên phải ghi lại ở đây.

---

## T3 — F-score trong nhóm giá trị (bước 0: kiểm kê dữ liệu, 03/12/2026)

Bài gốc: W3189041952 (Ho, Nguyen, Tran & Vo 2022, IJoEM 18(10)). Ghi chú đọc ở
`docs/research/doc-toan-van-trung-dai-han.md` mục 3. Ngoài mẫu sạch tự nhiên: các năm tài chính 2019 trở đi, tức mua
từ 2020, sau giai đoạn 2009–2019 của bài.

**Chưa đăng ký thiết kế.** Cần biết ba điều trước khi chốt:
1. Nguồn có đủ **9 tín hiệu** Piotroski theo năm không, và từng dòng tên là gì: lợi nhuận, CFO, tổng tài sản, nợ dài
   hạn, tài sản/nợ ngắn hạn, doanh thu, lãi gộp, phát hành cổ phiếu. VN có cổ phiếu thưởng làm tăng vốn góp mà không
   thu tiền, nên cần tìm dòng "tiền thu từ phát hành cổ phiếu" trong lưu chuyển tiền tệ.
2. Vũ trụ mã **phi tài chính** (bỏ ngân hàng, bảo hiểm, chứng khoán như bài) ở cuối tháng 4 và tháng 5 mỗi năm, dưới
   các ngưỡng thanh khoản 0,5 / 1 / 2 / 5 tỷ. Bài không lọc thanh khoản. T2 cho thấy lọc ≥ 5 tỷ làm mất hẳn nhóm mã
   nhỏ, mà bài nói chiều mua chỉ có ý nghĩa ở mã nhỏ. Vì vậy phải biết mỗi ngưỡng còn bao nhiêu mã.
3. Lập danh mục cuối tháng 4 (trễ 4 tháng như bài) hay cuối tháng 5 (an toàn hơn vì kho không có ngày công bố BCTC):
   đếm độ phủ ở cả hai mốc.

Script `scripts/research_fscore_inventory.py` chỉ **đếm** và in **tên dòng** BCTC. Script không tính F-score hay lợi
suất nào. `n_trials` không đổi.

Biết trước khi đăng ký, phải ghi lại: kết quả T2 cho thấy giai đoạn 2022–2026 VNINDEX vượt EW của vũ trụ thanh khoản
45 điểm %. Chuẩn VNINDEX của T3 sẽ lấy theo bài (lợi suất điều chỉnh theo VN-Index), **không** chọn lại chuẩn dựa trên
điều đã thấy ở T2.

### Kết quả bước 0 (🖥️ desktop 03/12/2026, commit `8e64b9a`)

- **Giá:** 1.555 mã, trong đó 91 mã tài chính (ngân hàng, bảo hiểm, chứng khoán). Mã chưa phân ngành: 4–35 mỗi năm.
- **Mã phi tài chính có bar ở cuối tháng 5, theo ngưỡng GTGD TB20:**

  | Năm | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
  |---|---|---|---|---|---|---|---|---|---|---|
  | ≥ 0,5 tỷ | 226 | 177 | 201 | 230 | 365 | 388 | 337 | 380 | 353 | 317 |
  | ≥ 1 tỷ | 174 | 135 | 151 | 183 | 296 | 317 | 280 | 305 | 283 | 233 |
  | ≥ 5 tỷ | 76 | 63 | 58 | 93 | 163 | 174 | 162 | 176 | 167 | 133 |

  Cuối tháng 4 cho số tương tự.
- **BCTC năm từ nguồn:** FPT, HPG, NLG, PVS dùng **cùng một mẫu biểu chuẩn** (25 dòng KQKD, 48 dòng LCTT, 136 dòng
  CĐKT), có từ 2004–2009 đến 2025, đơn vị VND. Đủ dòng cho cả 9 tín hiệu. Có dòng `Proceeds from issuance of
  shares`, nên đo được phát hành thu tiền mà không lẫn cổ phiếu thưởng. Nguồn cảnh báo vài đẳng thức mẫu biểu lệch
  ở các kỳ 2008–2011, ngoài giai đoạn dùng.

## T3 — F-score trong nhóm giá trị: ĐĂNG KÝ (03/12/2026, chưa chạy trên dữ liệu thật)

Script: `scripts/research_fscore.py`. Test trên dữ liệu giả: `tests/test_research_fscore.py`.
`n_trials` cộng dồn: 4 (T1, T2) + 2 (T3-H1, T3-H2) = **6**.

### Mốc thời gian

- **Lập danh mục:** phiên cuối tháng 5 năm Y, dùng BCTC năm tài chính Y−1, tức trễ 5 tháng. Bài trễ 4 tháng. Tôi chọn
  5 tháng vì kho không có ngày công bố BCTC, còn hạn nộp BCTC kiểm toán là 90 ngày và có mã xin gia hạn. Số mã đủ
  điều kiện ở hai mốc gần như nhau (bước 0).
- **Giữ:** 12 tháng, 6/Y → 5/Y+1.
- **Ngoài mẫu (dùng để quyết định):** các lần lập Y = 2021 … 2026, tức BCTC năm 2020 trở đi, tới tháng trọn cuối cùng
  có dữ liệu. Lần lập 2026 mới có một phần năm giữ. Không lấy lần lập 2020 (BCTC 2019) vì năm 2019 có thể nằm trong
  mẫu 2009–2019 của bài.
- **Mô tả (không quyết định):** lần lập 2017–2020. Giai đoạn này thiên lệch người sống sót, vì kho không có mã ngừng
  giao dịch trước 2022.

### Vũ trụ mã ở mỗi lần lập Y

Mã cổ phiếu 3 chữ trong kho, sàn nào cũng được, phải thoả **đủ** các điều kiện:
- **Phi tài chính:** `primary_industry` không phải "Ngân hàng", "Bảo hiểm" hay "Chứng khoán & Đầu tư tài chính", như
  bài. Mã chưa phân ngành được giữ lại.
- Có bar trong tháng 5/Y và GTGD TB 20 phiên tính đến phiên đó **≥ 1 tỷ**.
  - Bài không lọc thanh khoản, và nói chiều mua chỉ có ý nghĩa ở mã nhỏ. T2 cho thấy ngưỡng 5 tỷ loại hết nhóm mã nhỏ.
  - 1 tỷ/phiên vẫn đủ cho một vị thế cỡ nhà đầu tư cá nhân, và còn khoảng 230–320 mã mỗi năm (bước 0).
  - Ngưỡng chốt ở đây, trước khi tính bất kỳ lợi suất nào.
- Có `issue_share`, vốn chủ sở hữu năm Y−1 > 0, có giá cuối 12/Y−1 và cuối 5/Y.
- Tính được F-score, tức có đủ BCTC các năm Y−1, Y−2, Y−3 (bài cũng đòi 3 năm liên tiếp).

### F-score (9 tín hiệu Piotroski, mỗi tín hiệu 0/1)

Ký hiệu: t = năm Y−1. TA = `Total assets`. NI = `Net profit after tax`. CFO = `Net cash flows from operating
activities`.

| Tín hiệu | Bằng 1 khi |
|---|---|
| ROA | NI_t / TA_{t−1} > 0 |
| CFO | CFO_t / TA_{t−1} > 0 |
| ΔROA | NI_t / TA_{t−1} > NI_{t−1} / TA_{t−2} |
| ACCRUAL | CFO_t > NI_t |
| ΔLEVER | `Long term borrowings`_t / TA bình quân(t, t−1) **<** cùng tỉ số năm t−1 |
| ΔLIQUID | `Short term assets` / `Short term liabilities`: năm t > năm t−1 |
| EQ_OFFER | `Proceeds from issuance of shares`_t ≤ 0, tức không phát hành thu tiền |
| ΔMARGIN | `Gross profit` / `Net revenue`: năm t > năm t−1 |
| ΔTURN | `Net revenue`_t / TA_{t−1} > `Net revenue`_{t−1} / TA_{t−2} |

- Thiếu `Long term borrowings` hoặc `Proceeds from issuance of shares` thì coi là 0.
- Thiếu dòng nào khác, hoặc TA ≤ 0, nợ ngắn hạn ≤ 0, doanh thu thuần ≤ 0, thì mã-năm đó không tính được F-score và
  bị loại. Báo cáo đếm số mã bị loại vì lý do này.
- ΔLEVER dùng dấu `<` chặt như Piotroski. Mã không có nợ vay dài hạn cả hai năm được 0 điểm ở tín hiệu này.

### Danh mục

- **BM** = `Owners' equity` năm Y−1 (không có thì lấy `Equity`) / (giá điều chỉnh cuối 12/Y−1 × 1000 ×
  `issue_share`). Cùng xấp xỉ mẫu số như T2: ở T2, SIZE theo số CP hiện tại trùng 99 % tercile với SIZE theo vốn góp.
- **Nhóm giá trị** = 30 % mã có BM cao nhất trong vũ trụ (BM ≥ phân vị 70 %), như ngưỡng 30/70 của bài.
- **High-F** = nhóm giá trị có F ≥ 7. **Low-F** = nhóm giá trị có F ≤ 2 (chỉ mô tả).
- Mỗi danh mục: **trọng số bằng nhau lúc mua cuối 5/Y, giữ nguyên 12 tháng**.
- Mã ngừng giao dịch giữa chừng: đứng giá bar cuối (lợi suất 0) tới hết năm giữ.
- High-F có < 3 mã thì năm đó cầm tiền: lợi suất 0, không phí.
- **Phí:** 0,4 % trừ vào tháng 6 mỗi năm, cho cả High-F lẫn nhóm giá trị.

### Chuẩn so sánh

- **Toàn nhóm giá trị (EW):** câu hỏi chính của bài (High − All).
- **VNINDEX:** chỉ số giá, không trừ phí. Bài dùng lợi suất điều chỉnh theo VN-Index. Chuẩn này giữ theo bài dù T2 đã
  cho thấy VNINDEX rất mạnh giai đoạn 2022–2026 (xem phần Kết quả của T2).

### Giả thuyết (một phía, trên chuỗi lợi suất tháng ngoài mẫu)

- **H1:** TB(High-F − toàn nhóm giá trị) > 0. Câu hỏi: lọc F-score có thêm gì so với chỉ mua mã giá trị không?
- **H2:** TB(High-F − VNINDEX) > 0. Câu hỏi: có hơn mua chỉ số không?

### Kiểm định và luật quyết định

- Giống T2: sign-flip 20.000 lần (hạt giống 20261203) trên chuỗi chênh lệch tháng.
- Báo ρ₁. Nếu |ρ₁| > 2/√n thì chạy thêm sign-flip theo khối 3 tháng và lấy p lớn hơn.
- **ĐẠT** khi cả hai p × 6 < 0,1, tức p < 0,0167.
- KHÔNG ĐẠT thì ghi kết quả và dừng. Không thử ngưỡng F khác (≥ 6, ≥ 8), ngưỡng BM khác (20/80, tercile), trễ 4 tháng,
  ngưỡng thanh khoản khác, hay giữ 6 tháng / 24 tháng.

### Báo cáo mô tả (không dùng để quyết định)

- Mỗi lần lập 2017–2026: số mã trong vũ trụ, nhóm giá trị, High-F, Low-F, số mã không tính được F-score, trung vị BM.
- Lợi suất mỗi năm giữ: High-F, toàn nhóm giá trị, Low-F, VNINDEX.
- **Trung vị** lợi suất 12 tháng của từng mã High-F trừ VNINDEX, chỉ tính năm giữ trọn. Bài báo cáo trung vị
  −0,2 % dù TB là +14,3 %.
- Cộng dồn giai đoạn lập 2017–2020, để so chiều với bài.

### Dữ liệu

- Ba BCTC năm lấy từ nguồn cho mọi mã phi tài chính từng có GTGD TB20 ≥ 1 tỷ ở một cuối tháng 5 trong 2017–2026.
- Chỉ giữ các dòng cần dùng, lưu cache ngoài kho (`~/vnstock_research/fscore_cache.json`).
- Mã nào có một BCTC trả rỗng hoặc lỗi thì không ghi cache, lượt sau tải lại. Gặp 20 mã rỗng liền thì hỏi VCB; VCB
  cũng rỗng thì dừng tải.
- Mã thiếu BCTC chia làm hai nhóm, giống T2:
  - **Đã ngừng giao dịch** (bar cuối cũ hơn 60 ngày): bị loại, báo cáo liệt kê tên.
  - **Còn giao dịch:** thiếu > 5 % thì **không ra kết luận**. Chạy lại để tải tiếp; sau 2 lượt vẫn thiếu thì T3 dừng,
    ghi "không đủ dữ liệu". Không nới ngưỡng.
- VNINDEX lấy từ nguồn, giữ trong bộ nhớ, cắt ở phiên cuối của kho. Tháng trọn cuối cùng tính giống T2 (phiên cuối
  từ ngày 25 trở đi).
- Không ghi gì vào `data_warehouse`.

Sửa trước khi chạy (03/12/2026, sau review code, chưa ai xem dữ liệu thật):
- **"Đã tải BCTC"** nghĩa là nguồn trả cả ba BCTC **không rỗng**. Mã như vậy được ghi cache dù không khớp dòng nào
  (ví dụ mẫu biểu ngân hàng của một mã chưa phân ngành). Có vốn CSH mà thiếu dòng khác thì vào nhóm "không tính được
  F-score". Thiếu cả vốn CSH thì bị loại và đếm riêng (xem dưới). Cả hai trường hợp đều **không** bị tính là thiếu
  BCTC ở cửa 5 %, trừ ngoại lệ ghi ở mục sau.
- Mã có BCTC không khớp dòng nào được tải lại mỗi lượt và **liệt kê** trong báo cáo. Nếu mã đó đã được phân ngành
  phi tài chính và còn giao dịch thì tính vào cửa thiếu 5 %, vì đây là dấu hiệu nguồn đổi tên dòng chứ không phải mẫu
  biểu ngân hàng. Mã có BCTC mà thiếu hoặc âm vốn chủ sở hữu năm Y−1 thì bị loại khỏi vũ trụ, và được đếm theo từng
  lần lập.
- **Mã đối chứng VCB** chỉ cần trả BCTC không rỗng là coi như nguồn còn sống. VCB dùng mẫu biểu ngân hàng, nên không
  được đòi các dòng của mẫu phi tài chính.
- Lỗi lấy VNINDEX hoặc kho không có giá thì thoát mã 2, kèm thông báo.

Không đổi quy tắc, vũ trụ, phí, chuẩn hay ngưỡng quyết định.

### Kết quả (chạy 🖥️ desktop 04/12/2026, commit `253a0ec`)

**KẾT LUẬN: KHÔNG ĐẠT.** Theo luật đã đăng ký: ghi kết quả và dừng T3. Không thử ngưỡng F khác, ngưỡng BM khác, trễ 4
tháng, ngưỡng thanh khoản khác hay giữ 6/24 tháng.

**Dữ liệu đủ để ra kết luận:**
- Cần BCTC năm của 493 mã, thiếu 18. Trong đó 16 mã đã ngừng giao dịch, bị loại. 2 mã còn giao dịch (HHV, IDJ) lỗi
  mạng, tức 0,4 % số mã còn giao dịch, dưới cửa 5 %.
- Không mã nào có BCTC không khớp dòng. Mỗi lần lập chỉ 0–7 mã không tính được F và 0–4 mã thiếu vốn CSH, nên tên dòng
  của nguồn không đổi.
- Trung vị BM 0,55–1,33. Vũ trụ 225–303 mã mỗi lần lập ngoài mẫu. High-F có 6–24 mã.

**Ngoài mẫu 06/2021 → 11/2026, 66 tháng.** Năm lập 2026 mới có 6 tháng.

| Năm lập | High-F | Toàn giá trị | Low-F | VNINDEX | Trung vị mã High-F − VNINDEX |
|---|---|---|---|---|---|
| 2021 | +31,66 % | +50,79 % | — | −2,66 % | +29,50 % |
| 2022 | −27,71 % | −23,05 % | −14,80 % | −16,83 % | −15,19 % |
| 2023 | +2,49 % | +4,91 % | −4,72 % | +17,35 % | −24,08 % |
| 2024 | −21,71 % | −11,43 % | +6,31 % | +5,62 % | −34,12 % |
| 2025 | −0,48 % | −6,26 % | +13,02 % | +39,84 % | −39,62 % |
| 2026 (6 tháng) | −18,62 % | −21,45 % | — | −11,31 % | — |
| **Cộng dồn** | **−38,15 %** | **−20,62 %** | −2,46 % | **+24,44 %** | |

| Giả thuyết | n | TB/tháng | SD | ρ₁ | p cuối | p × 6 |
|---|---|---|---|---|---|---|
| H1: High-F − toàn giá trị > 0 | 66 | −0,35 % | 3,15 % | −0,23 | 0,8130 | **4,88** |
| H2: High-F − VNINDEX > 0 | 66 | −0,74 % | 7,15 % | +0,10 | 0,8008 | **4,80** |

|ρ₁| đều dưới ngưỡng 2/√66 ≈ 0,25, nên không cần lật theo khối.

**Đọc thêm (mô tả, không dùng để quyết định):**
- Ngoài mẫu, kết quả **ngược chiều** với bài. High-F thua toàn nhóm giá trị 4/5 năm trọn, và cộng dồn thua 17,5 điểm %.
  Trung vị lợi suất từng mã High-F trừ VNINDEX âm ở 4/5 năm trọn.
- Giai đoạn mô tả, lập 2017–2020, thì **cùng chiều** với bài: High-F +175 % so với toàn nhóm giá trị +72 %. Nhưng giai
  đoạn này thiên lệch người sống sót, có ít mã (6–15 mã High-F), và năm lập 2020 (+169 %) kéo gần hết.
- Ngoài mẫu, toàn nhóm giá trị (EW) thua VNINDEX 45 điểm %. Mức chênh này gần bằng mức chênh EW − VNINDEX ở T2.

---

## Tổng kết đợt 1 (04/12/2026): T1, T2, T3 đều KHÔNG ĐẠT

| | Ý tưởng | Câu hỏi quyết định | Kết quả |
|---|---|---|---|
| T1 | Trước Tết 5 phiên | VNINDEX Tết 2001–2011 | Cùng chiều với bài nhưng yếu, p × 2 ≈ 0,15 |
| T2 | Walk-forward chọn 7/66 quy tắc | Ngoài mẫu 07/2022 → 11/2026 | Hơn EW không đáng kể (p × 4 = 0,90), thua VNINDEX |
| T3 | F-score ≥ 7 trong nhóm giá trị | Ngoài mẫu 06/2021 → 11/2026 | Ngược chiều với bài |

- Không ý tưởng nào trong ba ý tưởng "đáng kiểm lại" (TONG-QUAN §2) sống sót qua dữ liệu sau giai đoạn của bài và qua
  phí. `n_trials` hiện là 6. Ý tưởng mới phải mở mục mới và cộng tiếp.
- Bài học chung: giai đoạn 2021–2026, **VNINDEX vượt rổ trọng số bằng nhau của các mã thanh khoản khoảng 45 điểm %**
  (cả T2 lẫn T3). Mọi chiến lược chọn mã trọng số bằng nhau đều phải vượt được khoảng cách này trước khi nói đến alpha.
- Việc còn lại của T1: ghi paper Tết 2027 vào nhật ký. Không dùng làm tín hiệu bỏ tiền.
