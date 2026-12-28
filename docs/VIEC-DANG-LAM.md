# ✅ VIỆC ĐANG LÀM — trang DUY NHẤT cần mở

> Bản để LÀM THEO. Kho lưu chi tiết (lý do, file:line, lịch sử) ở
> `docs/CLAUDE-NOTES.md` — đừng mở nó để biết "hôm nay làm gì".
> Cập nhật: 28/12/2026 — **mục đầu "📒 24/12": còn 🖥️ D5 (khoá FHSC hết hạn), D6, D7, D4; mục "🔁 24/12": còn H2.** Bản 08/12: **mục "🩹 07–08/12": merge nhánh tự chữa sổ cách ly (🖥️ B1) + đối chiếu Op.CF (○ B3–B4).** Bản 13/11: **vnstock thế hệ 6 ĐÃ VÀO MAIN 12/11 (`0795431`); việc 🖥️ desktop tối 13/11 ở mục đầu "🔴 CÒN PHẢI LÀM" (🔁).** Các dòng "Bản trước…" (18/10 trở về trước) đã chuyển sang `docs/CLAUDE-NOTES.md`, mục "🗂️ Dòng Cập nhật cũ của VIEC-DANG-LAM.md".

## 🏷️ NHÃN MÁY — quy tắc gốc: KHO đồng bộ, CODE thì không

`C:\vnstock\data_warehouse` là **Junction** trỏ sang
`E:\Dropbox\vnstock_data\data_warehouse`. Repo `C:\vnstock` đi bằng **git**.

| Nhãn | Nghĩa |
|---|---|
| ○ **MỘT LẦN** | Đụng `data_warehouse`. Dropbox lo máy kia — **đừng làm hai lần**. |
| ⇄ **CẢ HAI** | KHÔNG nằm trong kho: `git merge`, pip, venv, task lịch, biến môi trường, `run_daily.log`. |
| 🖥️ **DESKTOP** | Máy chạy pipeline (`PICHU`, 3 task lịch từ 01/12: Daily · Weekend · Fundamentals Catchup): log phát đêm, `Get-ScheduledTaskInfo`, brief tự động. |
| 💻 **LAPTOP** | Thử nghiệm rủi ro (`CFA-BINHLD-LT`, không task) — hỏng cũng không mất brief đêm. |

**Máy đang ngồi là TRẠNG THÁI DÍNH** (chốt 20/08): user báo đổi máy thì mới
đổi; không báo thì giữ nguyên máy của lượt trước. Đừng suy từ đường dẫn venv —
cả hai đều `C:\vnstock`, venv đổi theo TÀI KHOẢN đăng nhập. Thật sự chưa biết
thì: `$env:COMPUTERNAME; Get-ScheduledTask -TaskName 'VnStock *'` (≥2 task =
desktop). **Phiên hiện tại: 🖥️ DESKTOP** (user báo 14/10 chiều, đã update code).

---

# 🔴 CÒN PHẢI LÀM

## 📒 24/12: danh mục gói 1 + gói 2 (🖥️ đã chạy bản mới 26/12, còn D4, D5)

Mỗi tối sau brief có thêm một tin Telegram **Danh mục** tối đa 10 dòng: mã thủng mức cắt lỗ, cảnh báo giá đã chạm, lệnh cần kiểm
lại, vượt ngưỡng tập trung, hạn quyền mua, người nội bộ đăng ký bán, cờ của Sở, ngày quyền sắp tới. Trang Danh mục có kế hoạch
thoát, số cp tối đa khi thêm lô, bảng quyền mua, nút Bán. Trang Phân tích: cảnh báo giá có ghi chú và ngày hết hạn, tối nào cũng
tự so với giá đóng cửa. Chi tiết: `docs/CLAUDE-NOTES.md` U91, U92. Tắt cả tin: `VNSTOCK_HOLDINGS_NOTE=0`.

| # | Việc | Máy | Khi nào | Lệnh |
|---|---|---|---|---|
| ✅ D0 | Lấy lại `main` + chạy test | 🖥️ DESKTOP | xong 26/12 (`21417d3`, 7,816 passed) | — |
| ✅ D0b | Đăng nhập claude.ai cho phần connector (U94) | 🖥️ DESKTOP | xong 26/12, cả ba connector gọi được | — |
| ✅ L1 | Lấy bản `de1ae9f` + đăng nhập claude.ai (số vàng, dầu, USD trong ngày) | 💻 LAPTOP | xong 28/12; `--check` ghi hạn đăng nhập 26/01/2027, hết thì chạy lại `claude auth login` | — |
| ✅ L2 | Lấy bản sửa lỗi `WinError 32` (U97) rồi chạy lại lượt vàng, dầu, USD | 💻 LAPTOP | xong 28/12 (`0833aea`): `[assets-mcp] ok`, 152 dòng | — |
| ✅ D1 | Bật cờ của Sở | 🖥️ DESKTOP | xong 26/12, tin tối T2 28/12 bắt đầu có | — |
| ✅ D2 | Bật hạn quyền mua + nội bộ bán | 🖥️ DESKTOP | xong 26/12, tin tối T2 28/12 bắt đầu có | — |
| **D5** | **Khoá API FHSC hết hạn 12/12 (khoá sống 30 ngày): tạo khoá mới ở https://invest.fhsc.com.vn/tai-khoan (mục Quản lý API), cất lại, lấy bù.** Hỏng theo: lịch quyền, NN ròng từng mã, dữ liệu cơ bản, bảng giá trong phiên (U94) | 🖥️ DESKTOP | càng sớm càng tốt, trước 18:00 T2 28/12 | `vnstock keys set fhsc` (`.env` có dòng `FHSC_API_KEY` thì sửa ở dòng đó) → `vnstock keys check fhsc` → tắt rồi mở lại dashboard → `python vnstock_events.py` → `python run.py foreign-flow --days 12` |
| D6 | Lấy bản có phần nhắc hết hạn khoá FHSC (U96), rồi xem mục "Khoá API FHSC" có đọc được khoá không | 🖥️ DESKTOP | đã ở `main` từ 26/12 | lấy `main` + `python run.py test` như thường lệ → `python run.py doctor`: mục đó phải ghi "còn khoảng 30 ngày", không phải "không thấy khoá" |
| D7 | Lấy bản tự dừng khi khoá FHSC hết hạn hoặc bị `429` (U98: lượt cơ bản CN 27/12 hỏi 4 giờ mà 0 mã có số) | 🖥️ DESKTOP | gộp `main` 28/12 (`9fc8506`), cùng lúc với D5, D6 | không cần chạy bù tay: khoá dùng được thì lượt T7 02/01 + CN 03/01 tự làm tiếp |
| ✅ D3 | Xem thử tin tối, không gửi | 🖥️ DESKTOP | xong 26/12 | — |
| D4 | Mở trang Danh mục, đặt mức cắt lỗ cho từng mã | ○ | sau D0 | — |

## 🔁 24/12: HNX sang HOSE (🖥️ và 💻 đã có bản mới, còn H2)

Cổ phiếu HNX nghỉ 24–25/12, giao dịch lại trên HOSE từ 28/12 (±7%). Máy nào chưa lấy bản mới thì brief tối 24 và 25/12 sẽ báo nhầm
"thiếu N mã lớn" và doctor khuyên rebase. **Đừng rebase mã HNX vì hai phiên này.** Chi tiết: `docs/CLAUDE-NOTES.md` U90.

| # | Việc | Máy | Khi nào | Lệnh |
|---|---|---|---|---|
| ✅ H1 | Lấy `main` mới + chạy test | 🖥️ DESKTOP | xong 26/12 (D0) | — |
| H2 | Hỏi công ty chứng khoán: lệnh điều kiện/cắt lỗ của mã HNX có bị huỷ không | ○ | trước 28/12 | — |

## 🔍 23/12: rà toàn app, sửa lỗi (🖥️ ĐÃ MERGE + test xanh 23/12, còn 💻 R2)

Chi tiết và lý do: `docs/CLAUDE-NOTES.md` mục **U89**. Những thứ bạn SẼ THẤY khác:

- **Khuyến nghị có thể biến mất vài đêm.** Backtest cũ coi lệnh nào cũng khớp nên đẹp hơn thật; chấm lại theo luật
  mới, chiến lược đang "ĐẠT" có thể trượt. Đó là kết quả đúng, không phải lỗi.
- **Số tăng/giảm, đỉnh/đáy 52 tuần sẽ nhỏ hơn trước**: mã ngừng giao dịch không còn được đếm vào phiên hôm nay.
- **Telegram có thêm 4 loại tin vận hành**: pipeline dừng · thiếu dữ liệu/brief đêm qua (💻 soi) · doctor có mục mới
  hỏng (tin đầu tiên là bản tổng kết) · Claude lỗi lúc 18:00. Tắt từng loại: `docs/VAN-HANH.md`, "Công tắc env".

| # | Việc | Máy | Khi nào | Lệnh |
|---|---|---|---|---|
| ✅ R1 | Merge nhánh + test đầy đủ | 🖥️ DESKTOP | xong 23/12 (6,814 passed) | — |
| ✅ R2 | Merge nhánh (cần cho đèn canh + tin giờ) | 💻 LAPTOP | xong 25/12 (`eb424e1`, `--check` ok) | — |
| R3 | Soi đêm đầu | 🖥️ DESKTOP | sáng hôm sau R1 | `Select-String -Path run_daily.log -Pattern 'ops-alert','hard failure','no_fill','không khớp' -Encoding UTF8 \| Select-Object -Last 15` |
| R4 | Muốn chấm lại chiến lược ngay, không chờ đêm | 🖥️ DESKTOP | ngoài giờ pipeline | `python vnstock_train.py --strategy-only --tier both` |

**ĐÃ CHỐT 23/12 — để như hiện tại:** mỗi tối quét lại, mã nào còn tín hiệu mua thì lệnh cũ bị thay bằng lệnh mới. Hệ quả
đã biết: lệnh có tín hiệu kéo dài không được chấm lãi/lỗ, nên win rate chỉ phản ánh các lệnh còn lại.

## 🩹 07–08/12: sổ cách ly dồn 43 mã + bước tự chữa mới (🖥️ ĐÃ MERGE, còn B3–B4)

**Chuyện gì (đã chữa tay 07–08/12, 🖥️):** đăng nhập Claude CLI hết hạn ⇒ đăng nhập lại (`brief_pack --check` ok).
Sổ cách ly lệch cơ sở dồn **43 mã ~3,5 tuần** không ai hay (FPT thiếu 8 phiên): `rebase_ticker_history.py
--from-drift-ledger --whole-series --apply` rồi `vnstock_updater.py --tickers …` (43 mã, 0 lỗi) ⇒ doctor 08/12 basis ✅ ·
GTGD ✅. Phái sinh khối ngoại đứng từ 27/11 ⇒ `futures-foreign --force` (08/12 còn VN30F2706 lỗi tạm thời).

**Code trên nhánh (qua test, chờ merge):**
1. Sổ cách ly đọc hỏng KHÔNG còn báo "✅ sổ cách ly RỖNG": rebase trả rc 2, doctor ⚠️ "không đọc được sổ".
2. Bước con **`basis-heal`** của `sync` (sau updater): sổ ≤ 30 mã ⇒ tự chữa `--whole-series` + nối bar + Telegram
   "🩹 Tự chữa lệch cơ sở…"; > 30 mã ⇒ KHÔNG đụng, chỉ réo (nghi nguồn đổi cơ sở hàng loạt — đối chiếu
   `scripts/probe_price_basis.py`). Tắt: `VNSTOCK_BASIS_AUTOHEAL=0` hoặc `run.py sync --no-auto-heal`.
3. `futures-foreign`: giữ MÃ lỗi nguồn (vd `RATE_LIMITED: Rate limit exceeded` — 08/12 SSI trả đúng lỗi này khi gọi
   dồn, nghi là nguyên nhân VN30F2706) + gọi lại hợp đồng lỗi MỘT lần; trạng thái thêm trường `retried`.
4. Sửa rò: test cũ của `cmd_sync` từng chạy bước mới với kho THẬT (ghi `_meta/basis_autoheal.json`).

| # | Việc | Máy | Khi nào | Lệnh |
|---|---|---|---|---|
| ✅ B1 | Merge nhánh + test đầy đủ | 🖥️ DESKTOP | xong, nằm trong bản test xanh 23/12 | — |
| B2 | Soi đêm đầu có bước mới | 🖥️ DESKTOP | sáng hôm sau B1 | `Select-String -Path run_daily.log -Pattern 'basis-heal' -Encoding UTF8 \| Select-Object -Last 4` ⇒ sổ rỗng chỉ có dòng `[sync] ⏱ basis-heal: 0.0s`; có mã thì thêm `[basis-heal] chữa N/M mã` + tin Telegram 🩹 |
| B3 | Op.CF brief_watch: lấy số trong sổ | ○ một lần (kho) | lúc nào cũng được | `python -c "import json; d=json.load(open('data_warehouse/_meta/brief_watch.json', encoding='utf-8')); last={e['ticker']: e for e in d.get('events', []) if e.get('kind')=='ocf_scale'}; [print(t, last[t].get('ocf_ty'), last[t].get('mcap_ty'), last[t].get('ratio')) for t in ('PAN','HSG','CDC','HHS','PSD') if t in last]"` |
| B4 | Op.CF: nguồn trả kỳ nào | ○ máy nào cũng được (chỉ đọc) | sau B3 | `$env:PYTHONIOENCODING = "utf-8"` rồi `python vnstock_fundamental_updater.py --diag HSG \| Select-Object -Last 30` — lặp với `PAN` |

**Đối chiếu SSI 08/12 cho B3–B4 (Claude, chỉ đọc):** HHS năm 2025 đã kiểm toán +1.988 tỷ / vốn hoá 3.637 = 0,55× ⇒ SỐ
THẬT nếu sổ ghi ≈ 1.988 (khi đó `python vnstock_brief_watch.py --verify HHS --note "BCTC 2025 kiểm toán, SSI"`).
**HSG: SSI năm TC 2025 +2.722 tỷ / 8.016 = 0,34× — DƯỚI ngưỡng 0,5 mà vẫn bị ghi ⇒ số trong kho KHÁC số SSI, nghi cộng
trùng kỳ (quý + lũy kế 6/9 tháng hoặc năm + quý) — ĐỪNG verify.** PAN: SSI không có dòng năm 2025, 9T/2025 +5.577 tỷ /
3.873; 2.847× nghĩa là sổ ghi ≈ 11.000 tỷ ⇒ chờ B4. CDC (9T −637 / 2.227) và PSD (9T −204 / 871) có thể là số thật cả
năm — chờ số trong sổ. Dán kết quả B3 + B4 cho Claude để chốt vá hay verify.

## 🗓️ Task chạy bù cơ bản sáng CN (01/12, PR riêng) — ✅ XONG 06/12 (C1–C4)

**Vì sao:** lượt T7 28/11 bắt đầu 21:31, nguồn ngừng lúc 00:03 (`SourceError/VNSTOCK_SOURCE_UNAVAILABLE` ×170) ⇒ 704 mã
có số rồi tự dừng (`fundamentals exit 3`); 21/11 cũng câm từ ~nửa đêm; ban ngày 14/11 không sao ⇒ nghi nguồn ngừng quanh
00:00. Máy tắt lúc 09:00 T7 nên lượt T7 hay chạy bù buổi tối. Task mới chạy bù sáng CN, ban ngày. `vnstock status`
01/12: tài khoản còn hạn tới 12/04/2027, không báo hết hạn mức (có bản 6.0.2 / oapi 0.1.3 — chưa nâng, xem ghi chú dưới).

| # | Việc | Máy | Khi nào | Lệnh |
|---|---|---|---|---|
| C1 | Merge PR + test đầy đủ | 🖥️ DESKTOP | ngoài giờ pipeline | `git fetch origin claude/pensive-noether-9wt4rv` → `git merge origin/claude/pensive-noether-9wt4rv` → `python run.py test` |
| C2 | Đăng ký lại task (thêm task thứ 4) | 🖥️ DESKTOP | sau C1, PowerShell **Run as Administrator** | `cd C:\vnstock` → `.\scripts\setup_scheduled_tasks.ps1 -PythonExe "C:\Users\admin\.venv_6x\Scripts\python.exe" -NoNewsAlert` — THIẾU `-NoNewsAlert` là đăng ký lại tin mỗi giờ ở desktop (gửi trùng với laptop) |
| C3 | Kiểm đăng ký | 🖥️ DESKTOP | sau C2 | `Get-ScheduledTask -TaskName 'VnStock *' \| ForEach-Object { $_.TaskName; $_.Actions.Execute }` ⇒ đúng 3 task (Daily, Weekend, Fundamentals Catchup), đều `.venv_6x` |
| C4 | Soi lượt CN đầu tiên | 🖥️ DESKTOP | sau 13:00 CN 06/12 | `Get-ScheduledTaskInfo -TaskName 'VnStock Fundamentals Catchup' \| Select-Object LastRunTime, LastTaskResult` (0 = xong HOẶC bỏ qua — tìm `⏭ lượt khác đang chạy` / `không phải T7/CN` trong `run_daily.log` · 3 = nguồn câm · 267014 = trần 240′, tuần sau tự đi tiếp) |

✅ C1–C3 xong 03/12 (🖥️): merge PR #52 (`c877652`), đăng ký lại với `-NoNewsAlert` ⇒ đúng 3 task, đều `.venv_6x`.
✅ C4 xong 06/12 (🖥️ `PiChu`): `LastTaskResult 0`; `fundamentals_run.json`: 09:00 → 11:32 (2h32′, dưới trần 240′), hỏi
904/904 mã — **chạy HẾT hàng đợi, không bị cắt** · 724 có số mới · 125 giữ số cũ (nguồn rỗng) · 55 dòng giữ chỗ (chưa
từng có số) · `errors 0` · `aborted null` · 1 lần `NetworkError` thoáng qua, không thành mã lỗi.

Ghi chú: vnstock 6.0.2 / vnstock-oapi 0.1.3 có thể sửa lỗi "nguồn không khả dụng" nhưng chưa đọc được ghi chú phát hành;
`requirements.txt` ghim 6.0.0 / 0.1.1. Nâng = việc riêng: đọc ghi chú → thử 🖥️ → `scripts/probe_price_basis.py` đối chiếu giá.

## 🚨 Lượt T7 21/11: nguồn câm từ nửa đêm + sổ ngày-kiểm ghi sai (sửa 25/11, PR riêng)

**Chuyện gì:** máy tắt lúc 09:00 ⇒ task Weekend chạy bù 22:33 (`LastTaskResult 2` = bước `models` như mọi tuần).
Bước cơ bản: 21 mã chưa kiểm + nhóm "giữ data cũ" đi đầu (rỗng — đúng), lô 200–525 gần như mã nào cũng có số, rồi
từ ~mã 525 (khoảng nửa đêm) **mọi mã đều rỗng**: kết thúc `OK 299 · Errors 0 · Giữ data cũ 1.400`. Dữ liệu KHÔNG
mất (số cũ giữ nguyên) nhưng 1.200+ mã không được làm mới. Lỗi của bản xoay vòng (PR #44): mã rỗng bị đóng dấu
"đã kiểm" ⇒ sổ `fundamentals_checked.json` coi gần cả kho vừa kiểm 21/11 ⇒ T7 28/11 sẽ quay về bảng chữ cái và
doctor xanh 21 ngày. Nguyên nhân nguồn câm CHƯA biết (lỗi bị nuốt, không ghi lại).

**Đã sửa (qua review độc lập):** mã rỗng vì lỗi nguồn không bao giờ được đóng dấu; mã rỗng sạch chỉ được đóng
dấu khi xác nhận nguồn còn sống; chuỗi mã rỗng mà mã đối chứng (VCB/FPT) rỗng hai lần liền (đuôi lượt: một vòng) ⇒ updater DỪNG lượt,
log ghi `fundamentals exit 3`; `_meta/fundamentals_run.json` ghi từ đầu lượt kèm loại lỗi nguồn; doctor réo.
Sửa kèm: route dòng tiền câm không còn xoá số dòng tiền cũ; `--check` không nổ với dòng giữ chỗ; `--diag` in lỗi nguồn.

| # | Việc | Máy | Khi nào | Lệnh |
|---|---|---|---|---|
| N1 | Kiểm nguồn hiện có trả số không | 🖥️ DESKTOP | lúc nào cũng được | `$env:PYTHONIOENCODING = "utf-8"` rồi `python vnstock_fundamental_updater.py --diag VCB \| Select-Object -First 60` — THIẾU dòng đầu thì ống `\|` của PowerShell ghi bằng bảng mã cũ, `rich` nổ ngay dòng tiêu đề (🔬, dấu gạch dài) trước khi gọi nguồn (vết 25/11) |
| N2 | Merge PR + test đầy đủ | 🖥️ DESKTOP | trước T7 28/11, ngoài giờ pipeline | `git fetch origin claude/pensive-noether-9wt4rv` → `git merge origin/claude/pensive-noether-9wt4rv` → `python run.py test` |
| N3 | Chữa sổ ngày-kiểm: bỏ đúng các mục đóng dấu oan (dấu 21 HOẶC 22/11 — lượt chạy qua nửa đêm — mà số vẫn 14/11), giữ dấu nhóm rỗng thật và nhóm có số ⇒ lượt sau đi thẳng vào các mã bị câm. Lệnh in số mục theo ngày TRƯỚC khi bỏ (thử trên kho giả cùng dạng: sổ trước {21/11: 506, 22/11: 1.200} → bỏ 1.247 · còn 459). Dòng giữ chỗ ghi sau nửa đêm mang `updated_at` 22/11 ngay trong kho nên vẫn xếp cuối — nhóm nhỏ, mã chưa từng có số | ○ một lần (kho) | SAU N2, trước T7 28/11, ngoài giờ pipeline | trong `C:\vnstock`, venv bật: `python -c "import collections, pandas as pd, vnstock_fund_checked as fc; p='data_warehouse/_meta/'; d=fc.load(p+fc.LEDGER_NAME); u=dict(pd.read_parquet(p+'fundamentals.parquet',columns=['ticker','updated_at']).values); print('sổ trước:', dict(collections.Counter(d.values()))); bad=[t for t,v in d.items() if v in ('2026-11-21','2026-11-22') and u.get(t)=='2026-11-14']; [d.pop(t) for t in bad]; fc.save(d, p+fc.LEDGER_NAME); print('bỏ', len(bad), 'mục · còn', len(d))"` |
| N4 | Soi lượt T7 28/11 | 🖥️ DESKTOP | sau 12:00 T7 28/11 | `Select-String -Path run_daily.log -Pattern 'Thứ tự: mã lâu|DỪNG SỚM|Nguồn báo lỗi|rỗng vì lỗi nguồn|OK: .*Errors|fundamentals exit' -Encoding UTF8 \| Select-Object -Last 6` |

## 🔄 Cơ bản T7 xoay vòng — lượt Weekend 14/11 bị cắt ở bước fundamentals (thế hệ 6: ≈ 5 giờ thay vì 30–40 phút)

**Chuyện gì:** T7 14/11 (lượt Weekend đầu tiên trên thế hệ 6) `LastTaskResult 267014`: bước `fundamentals --force`
chạy từ ~09:23, bị trần 180′ cắt lúc 12:00 ở lô 850/1.754 (0 lỗi). 🖥️ đã chạy bù tay 939 mã còn lại: 2h42, 778 OK,
0 lỗi, 160 "giữ data cũ" ⇒ ~5,8 mã/phút, đủ kho ≈ 5 giờ. Kho 14/11 ĐÃ đủ. `models exit 2` là tín hiệu model watch
(tuần trước cũng vậy), không liên quan.

**Đã sửa (PR riêng, chờ merge):** updater chạy "mã lâu chưa được kiểm nhất trước" (sổ `_meta/fundamentals_checked.json`)
⇒ bị cắt ở đâu tuần sau đi tiếp ở đó, mỗi mã được hỏi lại trong ≤ 21 ngày (hai thứ Bảy phủ 1.700/1.754 mã);
sổ kỳ BCTC nay ghi theo từng lô nên lượt bị cắt vẫn sinh dòng "Kỳ BCTC mới". Lệnh của task không đổi, không phải đăng ký lại task.
Doctor `fundamentals` thêm độ phủ (réo khi >10% kho bị bỏ quên quá 21 ngày).

| # | Việc | Máy | Khi nào | Lệnh |
|---|---|---|---|---|
| F1 | Merge PR + test đầy đủ | 🖥️ DESKTOP | trước T7 21/11, ngoài giờ pipeline | `git fetch origin claude/pensive-noether-9wt4rv` → `git merge origin/claude/pensive-noether-9wt4rv` → `python run.py test` |
| F2 | Soi lượt T7 21/11 (lượt xoay vòng đầu tiên) | 🖥️ DESKTOP | sau 12:00 T7 21/11 | `Select-String -Path run_daily.log -Pattern 'Thứ tự: mã lâu chưa kiểm' -Encoding UTF8 \| Select-Object -Last 2` — phải có dòng này; `267014` vẫn là bình thường |
| F3 | Soi lượt T7 28/11: phải bắt đầu từ phần 21/11 bỏ dở | 🖥️ DESKTOP | sau 12:00 T7 28/11 | `python run.py doctor` — dòng Cơ bản phải ✅ kèm "N/N mã được kiểm trong 21 ngày" (N = số mã có dòng trong kho cơ bản) |
| F4 | (tuỳ) Muốn đủ kho trong MỘT ngày (mùa BCTC) | 🖥️ DESKTOP | sau khi task T7 dừng | `python vnstock_fundamental_updater.py --force --workers 4 --delay 1 --min-age-days 1` (~2,5 giờ) |
| F5 | (tuỳ) Đo `--workers 8` trên thế hệ 6 xem có nhanh gấp đôi không | 🖥️ DESKTOP | lúc rảnh | `python vnstock_fundamental_updater.py --force --workers 8 --delay 1 --tickers ACB FPT HPG MWG VCB VNM SSI TCB MBB VIC` rồi đọc cột thời gian; nhiều `✗` = chạm hạn mức, giữ 4 |

## 🔁 vnstock thế hệ 6 — ĐÃ VÀO MAIN 12/11 (`0795431`, PR #40) · nguồn `dnse,fhsc` · còn việc tối 13/11 ↓

✅ 12/11 xong: khoá dnse + fhsc (🖥️) · `.venv_6x` · `.env` `VNSTOCK_SOURCE=dnse,fhsc` · `gen6_check` + dò cơ sở
50 mã (cả hai thứ tự) · 🖥️ full 6.227 passed · merge · task Daily/Weekend trỏ `.venv_6x`, News Alert gỡ khỏi
desktop (`-NoNewsAlert`). Task 18:00 12/11 còn venv cũ ⇒ hỏng (`Errors: 1724`) ⇒ chạy bù 23:2x bằng venv mới.
Lượt bù: sync 1.419 mã OK · **205 lỗi** "dnse: invalid symbol" · **30 mã vào sổ cách ly** (lệch 1,01–1,16×:
DNSE đã điều chỉnh lùi theo sự kiện quyền 20/10–10/11, kho chưa — vd BMI/VPI 1,1000×, VNM 1,045×).
Đo `gen6_missing_symbols` (12/11 khuya): 39/40 mã "thiếu phiên 12/11" là mã ÍT THANH KHOẢN (DNSE dừng cùng
ngày với kho) — không lỗi; 205 mã lỗi KHÔNG nằm trong nhóm có bar 10 ngày gần ⇒ nghi đã ngừng giao dịch từ
trước; **Finhay trả `SourceError UNAVAILABLE` cho giá ngày cả 40 mã** ⇒ giá ngày hiện CHỈ có DNSE.

### ✅ XONG tối 13/11 (🖥️, 22:46–22:56)
Pipeline 13/11 43,4′ (brief Claude 64s) · 205 mã lỗi = mã ngừng giao dịch (10/10 mẫu, cả dnse lẫn fhsc không có) ⇒
`87628d1` updater xếp "ngừng giao dịch" (`VNSTOCK_DELISTED_MIN_DAYS`) · Finhay TRẢ giá ngày (FPT/VCB/HPG khớp DNSE —
`UNAVAILABLE` 12/11 là tạm) · rebase `--whole-series --apply` **33/34** (SCL/VBB nhờ vá `d79e5cb`) + updater nối 33 mã,
0 lỗi ⇒ sổ cách ly còn **TV6** (tỉ lệ lởm chởm 1,00–1,15× — cửa từ chối đúng, soi riêng bằng `probe_price_basis`).
Còn mở: (a) brief 13/11 chạy code CŨ ⇒ có thể còn "% VNINDEX = % GTGD" — hết từ T2 16/11; (b) GTGD 12/11 "+34% so
phiên trước" trong khi KL VNINDEX −5% — nghi KLGD DNSE gồm thoả thuận, Claude soát; (c) connector MCP (SSI/TCBS) lỗi
từ ~07/11 ⇒ phái sinh NN đứng phiên 06/11, `mcp-enrich` lỗi — CÓ TỪ TRƯỚC gen6; (d) nhánh `vnstock-gen6` (sau
`0795431`) mới merge vào `main` CỤC BỘ desktop — cần PR lên `origin/main`.

### ✅ XONG khuya 13/11 — việc còn mở (b)(c)(TV6) đã đóng
- (b) GTGD KHÔNG phình: KL kho = SSI `total_match_volume` từng mã (FPT 17.335.200 · VCB 2.320.600 · HPG 14.696.900
  phiên 12/11) ⇒ DNSE chỉ khớp lệnh; +34% là thật (FPT KL 2,65× phiên trước).
- (c) connector MCP: `probe_mcp` — bộ cờ `--setting-sources ""` thấy 0 tool (CLI mới), `user` gọi được SSI + Finhay
  ⇒ mặc định `user` (`e7cd039`, env `VNSTOCK_CLAUDE_MCP_SETTING_SOURCES`), ~$0,23/lượt. `futures-foreign --force`
  lấy bù tới 13/11 (32 dòng). SSI thiếu số NN vài phiên (12/11…) ⇒ sai số ±14.386 HĐ, brief tự ghi chú.
  ⏳ **TCBS còn `Needs authentication`** ⇒ ○ user: claude.ai → Settings → Connectors → TCBS MCP → Connect.
- TV6: cổ tức cp 15% GDKHQ 05/11 (SSI); kho lẫn cơ sở từ bar 04/11 ⇒ `--break-date 2026-11-04 --apply` hệ số
  1,1506× ⇒ **sổ cách ly RỖNG**.
- ⏳ Commit sau PR #41 (`a280a0a`, `e7cd039`, docs) mới ở nhánh `vnstock-gen6` + main cục bộ desktop ⇒ cần PR.

### (đã làm) 🖥️ DESKTOP — TỐI 13/11, làm SAU khi `run_daily.log` in `⏱ TỔNG`
Shell đã kích hoạt `& "$HOME\.venv_6x\Scripts\Activate.ps1"`, đứng ở `C:\vnstock`. Dán kết quả bước 2–4 cho Claude.
1. Lấy code mới: `git fetch origin vnstock-gen6` → `git merge origin/vnstock-gen6`
   (`git log --oneline -1` ≥ `ae0732c` — gồm bản vá guard GTGD đè % VNINDEX: brief 12/11 ghi "+34%", thật
   −0,70%; brief 13/11 chạy lúc 18:00 TRƯỚC khi merge nên có thể còn lỗi này).
2. Xác nhận 205 mã lỗi là mã ngừng giao dịch (chỉ đọc):
   `python scripts/gen6_missing_symbols.py --tickers AGE,AMD,ASA,ATB,AUM,AVF,B82,BBC,BCO,BCG`
   ⇒ cả 10 ra "KHÔNG nguồn nào có mã này" thì Claude cho updater xếp "invalid symbol" vào nhóm ngừng giao
   dịch (marker/badge khỏi đỏ mỗi đêm).
3. Finhay có trả giá ngày không (chỉ đọc): `python scripts/gen6_missing_symbols.py --tickers FPT,VCB,HPG`
   ⇒ cột `fhsc:` ra "N bar" là có dự phòng; vẫn `UNAVAILABLE` ⇒ DNSE sập là không có nguồn thay.
4. Chạy THỬ điều chỉnh 30 mã cách ly (chưa ghi kho):
   `python scripts/rebase_ticker_history.py --from-drift-ledger --whole-series`
   ⇒ Claude xem xong, chạy lại kèm `--apply` (tự sao lưu `_meta/backup_rebase/`). Chữa kho = ○ MỘT lần,
   Dropbox đưa sang laptop. Lượt Daily kế tiếp (T2 16/11; T7 chỉ có Weekend) nối bar cho 30 mã.
5. Kiểm brief 13/11 + lượt tự động đầu tiên bằng thế hệ 6 (Claude soi thêm: GTGD 12/11 "+34% so phiên trước"
   trong khi KL VNINDEX −5% (482,6 tr vs 509,3 tr) — nghi KLGD nguồn DNSE gồm cả thoả thuận ⇒ GTGD phình):
   `Select-String -Path C:\vnstock\run_daily.log -Pattern "⏱|❌|Traceback|exit 2" | Select -Last 25`

Ghi nhớ thao tác (12/11):
- Đăng ký task desktop: `.\scripts\setup_scheduled_tasks.ps1 -PythonExe "$HOME\.venv_6x\Scripts\python.exe" -NoNewsAlert`
  (Run as Administrator; KHÔNG cần kích hoạt venv). Thiếu `-NoNewsAlert` ⇒ đăng ký lại tin mỗi giờ ở desktop
  ⇒ hai máy cùng gửi tin. Kiểm: `Get-ScheduledTask -TaskName 'VnStock *' | ForEach-Object { $_.TaskName; $_.Actions.Execute }`
  ⇒ đúng 2 task, đều `.venv_6x`.
- Task vừa đăng ký lại ⇒ `LastTaskResult 267011` + `LastRunTime 1999` = "chưa chạy lần nào", không phải lỗi.
- Chạy bù brief chiều PHẢI khởi động trước 0 giờ (cửa brief so PHIÊN PHỦ theo ngày khởi động).
- `$env:VNSTOCK_SOURCE=…` trong cửa sổ PowerShell KHÔNG tới task — task chỉ đọc `.env`.
- 💻 LAPTOP — KHÔNG cần làm gì cho thế hệ 6: task tin mỗi giờ không dùng vnstock, giữ venv cũ. Khoá nguồn chỉ
  có ở desktop ⇒ mọi lệnh lấy dữ liệu (gen6_check, rebase, dò nguồn) là 🖥️. ĐỪNG `pip install -r
  requirements.txt` vào venv cũ.
- ⏰ HẠN: tài khoản vnstock hết hạn **12/04/2027** (gói "Tự động hoá cá nhân", đến trước); bản 6.0.0 dùng tới
  10/11/2027 — trước đó `vnstock update`.
- Thiếu (chỉ ssi có): thống kê lệnh (Lệnh lớn, Net BS, GTGD chỉ số) và rổ VN30 sống (dự phòng cache + hằng số).

Chưa có tương đương ở thế hệ 6 (đã xử như nguồn lỗi, không bịa số): tin theo mã (`company.news`) · lịch sử vốn
(`capital_history` ⇒ đọc `events()`) · tỷ giá trung tâm mbk (giữ số đã lưu) · vốn điều lệ · NN mua/bán TÁCH riêng
(chỉ còn RÒNG). `Debt/Assets` nay là tổng nợ/tổng tài sản.

## 📈 Nâng nhận định phân tích kỹ thuật — P0 + P1 đợt 1 CODE XONG 04/11 · CHỜ USER CHẠY 2 LỆNH (`docs/THIET-KE-PHAN-TICH-KY-THUAT.md` §14)

Nhánh `claude/adoring-bardeen-vpuq5b`. Chưa đổi chữ nào trong brief / số nào trong screener.

- ○ **máy nào cũng được** (kho Dropbox chung) — lấy code: `git fetch origin claude/adoring-bardeen-vpuq5b` rồi
  `git merge origin/claude/adoring-bardeen-vpuq5b`. **Tránh giờ pipeline** (18:00 → log in `⏱ TỔNG`).
- ○ Thước đo P0 (chấm lại lịch sử brief + backtest trạng thái): `python run.py ta-score --backfill` rồi
  `python run.py ta-score --show` ⇒ dán bảng in ra cho Claude. `--backfill` có thể mất vài phút.
- ○ So công thức P1 (chỉ ĐỌC kho): `python scripts/compare_indicator_formulas.py --days 120 --json so_cong_thuc.json`
  ⇒ dán phần in ra (+ file JSON nếu Claude hỏi). Có số này mới chuyển screener/độ rộng sang RSI Wilder + SMA200.
- Ghi chú: lần đầu brief chạy với code mới, `brief_memory.db` được thêm cột `sent` (đánh dấu bản đã gửi Telegram) —
  tự động, một lần, qua Dropbox như các lần nâng cấp DB trước.

## 🎨 Thiết kế lại giao diện — P0→P5 CODE XONG 31/10 · CHỜ USER MERGE + SOI MẮT (`docs/THIET-KE-GIAO-DIEN.md`)

Nhánh `claude/adoring-bardeen-vpuq5b`. Không đổi số liệu/logic — chỉ cách trình bày. Một máy đã đo Streamlit 1.56.0.

- ⇄ **CẢ HAI** — lấy code + **RESTART** dashboard (theme/font chỉ đọc lúc khởi động):
  `git fetch origin claude/adoring-bardeen-vpuq5b` rồi `git merge origin/claude/adoring-bardeen-vpuq5b`
  → đóng cửa sổ dashboard cũ → `python run.py dashboard`.
- ⇄ **CẢ HAI** — máy còn lại chưa đo Streamlit: `python -c "import streamlit; print(streamlit.__version__)"` chạy
  TRONG venv (requirements ghim `>=1.56.0,<1.57`; dưới 1.56 thì `pip install -r requirements.txt`).
- ○ **Soi mắt** (cloud không có kho thật — số thật chỉ thấy ở máy bạn):
  1. Mở `localhost:8501` ⇒ vào thẳng **Tổng quan**; menu trên cùng 5 nhóm; F5 ở `/phan-tich` vẫn ở Phân tích.
  2. Thanh trạng thái mỗi trang: VN-Index (từ kho) · phiên · dữ liệu · Live · chấm **Hệ thống** (bấm ra 3 badge cũ).
  3. **Phân tích mã** (FPT…): chart 4 panel kéo/zoom đồng bộ như cũ; tiêu đề `MÃ — tên` + `sàn · ngành`; giá tô theo tham chiếu.
  4. **Tổng quan** trong phiên + Live bật: heatmap VN30 tăng xanh / giảm đỏ / đứng giá vàng.
  5. Menu **⋮ → Light**: mọi trang sáng, chữ giá đọc rõ; **⋮ → Dark** quay lại (~1 giây tự vẽ lại).
     Trong phiên + Live bật: khối tự làm mới (giá Live ở Phân tích, heatmap, Live Scan) cũng phải SÁNG —
     lỗi này đã sửa 31/10 (fragment chạy luồng riêng từng vẽ màu tối), máy thật là chỗ duy nhất có dữ liệu Live.
  6. Trang **Hệ thống**: 3 nút 📥/🧩/🚀 + **Chế độ chẩn đoán** (bật mới thấy stack trace / JSON thô).
- ○ (tuỳ) Chụp mốc: `pip install playwright` → `python -m playwright install chromium` →
  `python scripts/ui_snapshots.py --label may-that` (ảnh ở `ui_snapshots/`, gitignore). Thêm `--scheme light` cho chế độ sáng.
- Muốn mở PR về `main` thì bảo Claude (Claude chạy FULL test trước PR theo CLAUDE.md).

## PR #31 — sửa ~60 lỗi dashboard + kit đội agent (18/10, nhánh `trial/agent-team`) — ĐÃ MERGE `4e8ba80`

CI `tests.yml` xanh; 🖥️ CHECK_FULL tại `aa6afdf` 5.101 passed / 0 skipped. Chi tiết thay đổi + rủi ro: mô tả
https://github.com/pichu124/vnstock-dashboard/pull/31. Thay đổi bạn SẼ THẤY sau merge:
- NN 1T = đúng 5 phiên (trước đếm 6) ⇒ số NN 1T trong brief/dashboard nhỏ đi là ĐÚNG.
- Screener EOD + Live Scan bỏ mã có bar cuối trễ > 5 phiên (~390/1.596 mã, đo kho thật 17/10);
  `VNSTOCK_SCREENER_STALE_SESSIONS=0` trong `.env` để tắt.
- Sub-tab của 🗞️ Tin tức và 💱 chạy lười: chuyển sub-tab mất bộ lọc/file đang upload dở.
- Kit agent vào `main`: stop hook chạy `./scripts/check.sh` cuối lượt Claude có thay đổi chưa push, guard hỏi
  trước thao tác không đảo ngược; `AGENT_STOP_GATE=off` tắt gate cho một phiên.
- Workflow cũ `.github/workflows/test.yml` (đỏ từ cuối 09 vì `vnstock` không có trên PyPI) đã xoá; CI còn `tests.yml`.

1. ○ — duyệt + merge PR #31 trên GitHub (bạn quyết).
   ✅ 18/10: merge commit `4e8ba80`.
2. ⇄ CẢ HAI — lấy code, NGOÀI khung pipeline (trước 18:00 hoặc sau `⏱ TỔNG`): `git pull` (đang ở `main`) rồi
   `python run.py test` (FULL) ⇒ ~5.100 passed. 🖥️ trước; 💻 khi quay lại máy đó.
   ✅ 🖥️ DESKTOP 18/10: `4e8ba80`, FULL **5.101 passed / 408,6s**, exit 0. Còn 💻 LAPTOP.
   Bước test trong phát tối dài thêm ~3–4′ (05/10: 3.592 passed / 156–242s); trần task Daily 240′.
3. 💻 LAPTOP — sub-tab lười trên Streamlit của laptop (🖥️ 1.56.0 đã chạy; bản cũ hơn chưa thử):
   `python -c "import streamlit; print(streamlit.__version__)"`, mở 🗞️ Tin tức + 💱, chuyển qua lại các sub-tab ⇒
   không lỗi. Phiên Claude đầu tiên trên laptop mà stop hook báo "Không tìm thấy Python có pytest" ⇒ đặt
   `{"env": {"PYTHON": "<venv>/Scripts/python.exe"}}` trong `.claude/settings.local.json`.
4. 🖥️ DESKTOP — sau phát tối đầu tiên chạy code mới (T2 19/10):
   - `run_daily.log` có dòng `⏸ Bỏ N mã kho cũ khỏi mọi preset`;
   - `python run.py doctor` ⇒ badge "Screener — mã bỏ vì kho đứng im" ✅ khoảng 15–23% (⚠️ khi > 30%, hoặc khi
     kho thiếu lịch VNINDEX nên lọc không chạy);
   - sáng 20/10 `/brief-review`: NN 1T nhỏ hơn trước là đúng; danh sách mã có thể đổi vì bỏ mã kho cũ.
5. ○ — dashboard sau phát đó (`python run.py dashboard`): tab Screener có expander ⏸ liệt kê mã bị loại + độ trễ
   (trước phát này chưa hiện — `screener_results.json` còn do runner cũ ghi); bấm đủ 9 tab không lỗi.
6. ○ — trong giờ giao dịch (T2 19/10, 9:00–14:45): bật 🔴 Live Mode + Live Scan; tab 🔬 Phân tích có nến live,
   4 panel Price/Volume/RSI/MACD cùng số bar; alert giá chạm ngưỡng gửi Telegram MỘT lần, không lặp mỗi 10s.
7. 🖥️ + 💻 cùng lúc — marker hai máy: trong lúc 🖥️ chạy phát 18:00, mở dashboard ở 💻 (đã pull) ⇒ 3 nút 📥/🧩/🚀
   bị khoá kèm ô "Vẫn chạy". 💻 chưa pull thì để tới lần pull.
8. Để sau (Claude, không gấp): `requirements.txt` ghi `vnstock>=3.5.0` mà PyPI không trả bản nào ⇒ máy MỚI
   `pip install -r requirements.txt` nhiều khả năng hỏng ở dòng đó (chưa thử trên máy). Manh mối 🖥️ 18/10: cảnh báo
   pytest in `pip install --upgrade --extra-index-url https://vnstocks.com/api/simple vnii` ⇒ gói vnstock bản
   subscription đi qua index riêng vnstocks.com — chưa kiểm vnstock lõi có ở đó không. Alert "below" thấp hơn 1/5
   giá với quote nghìn đồng từ nhánh dự phòng WSS vẫn có thể bắn sai (rất hiếm, đã ghi `ponytail:`).

## U88 — VỊ THẾ PHÁI SINH KHỐI NGOẠI vào brief + dashboard (15/10, nhánh `claude/vibrant-maxwell-4g4edj`)

Code xong: kho + seed 2 năm (SSI, 28 hợp đồng) + bước pipeline `futures-foreign` (SSI MCP, TRƯỚC brief) + mục
brief `📑 Phái sinh: vị thế khối ngoại (VN30F)` (dòng do CODE dựng) + tab dashboard `📑 Phái sinh NN` + badge doctor.
Chi tiết: `docs/CLAUDE-NOTES.md` U88. Tắt khẩn: `VNSTOCK_BRIEF_FUTURES_FOREIGN=0` (bỏ mục brief) /
`VNSTOCK_FUTURES_FOREIGN=0` (bỏ cả bước MCP) trong `.env`.

1. 🖥️ DESKTOP — merge + FULL test, NGOÀI khung pipeline (trước 18:00 hoặc sau `⏱ TỔNG`):
   `git fetch origin claude/vibrant-maxwell-4g4edj && git merge origin/claude/vibrant-maxwell-4g4edj`
   rồi `python run.py test`. (💻 LAPTOP: chỉ cần merge khi quay lại máy đó.)
   ✅ 🖥️ DESKTOP 15/10: FULL **4.820 passed / 165,2s** (= 4.783 trước U88 + 37 test mới) — merge xong, test xanh.
2. ○ một lần — nạp lịch sử (không gọi MCP, kho đi qua Dropbox): `python run.py futures-foreign --seed`
   rồi `python run.py futures-foreign --show` ⇒ phải in "short 1,881 HĐ" phiên 15/10/2026.
   ✅ 🖥️ 15/10: seed 2.230 dòng · 28 hợp đồng · 2024-04-19 → 2026-10-15; `--show` in đúng 5 dòng mục 📑.
3. 🖥️ DESKTOP — thử MCP thật dưới tài khoản chạy task: `python run.py futures-foreign --dry-run` (in 5 lượt gọi,
   không gọi) rồi `python run.py futures-foreign --force` ⇒ dòng `[futures-foreign] {"status": "ok", …}`. Lỗi
   (tên server khác `claude.ai SSI MCP`, connector chưa bật…) ⇒ gửi nguyên dòng đó cho Claude. Lượt tự động mỗi tối
   chạy ngay trước brief; kho đã có phiên thì bỏ qua (không tốn lượt).
   ✅ 🖥️ 16/10 01:01: `ok` · 5 lượt gọi · 28 dòng (4 hợp đồng × 7 phiên; F2706 chưa niêm yết ⇒ rỗng, không lỗi) ·
   Sonnet · 16,9s · $0,166 (dự tính $0,05–0,10 — lệch vì 5 kết quả vào ngữ cảnh model). Server `claude.ai SSI MCP` đúng tên.
   `--show` sau lượt đó: vẫn 2.230 dòng, short 1,881 HĐ ⇒ số SSI trả lại KHỚP seed. Còn bước 4 (sáng 17/10).
4. 🖥️ DESKTOP — sáng hôm sau: brief chiều có mục 📑 sau 💰 Dòng tiền; doctor badge "Phái sinh khối ngoại (VN30F)" ✅;
   dashboard tab `📑 Phái sinh NN` (4 ô số, biểu đồ vị thế/giá/dòng lệnh, theo kỳ hạn, lịch sử, tải CSV).

## P1b — BRIEF 3 KHUNG (#19–#27, nhánh `claude/vibrant-maxwell-4g4edj`) — ĐÃ DUYỆT 14/10, mặc định BẬT

Code xong #19–#26. **User giao Claude duyệt 14/10 ⇒ `VNSTOCK_HORIZONS` mặc định BẬT** từ commit
bật công tắc: brief tối đầu tiên sau khi 🖥️ desktop merge là brief 3 khung. **Tắt khẩn** (không cần
code): thêm `VNSTOCK_HORIZONS=0` vào `.env` 🖥️ desktop (doctor sẽ ⚠️ "brief quay về khung CŨ").

1. ⇄ CẢ HAI — merge + FULL test (ngoài khung pipeline 18:00 → `⏱ TỔNG`):
   `git fetch origin claude/vibrant-maxwell-4g4edj && git merge origin/claude/vibrant-maxwell-4g4edj`
   rồi `python run.py test` (FULL, không phải `--fast`). 🖥️ desktop: ĐÃ merge 14/10, CHƯA test —
   tối nay pipeline tự chạy bước test, đỏ là MẤT brief ⇒ chạy FULL ở 💻 laptop trước để báo sớm.
   ✅ 💻 laptop 14/10: FULL **4.766 passed** (792s lần đầu, 434s lần hai `--slow`). 260s trong đó là
   MỘT test tin mỗi giờ gọi Groq/Gemini THẬT (Claude giả rỗng ⇒ rơi về ladder không stub; cloud không
   key nên không lộ) — đã vá + test canh (`e991d09`). ✅ 💻 sau vá: FULL **4.767 passed / 160,6s**.
   Sáng 15/10 🖥️ xem dòng `⏱ test:` trong `run_daily.log` (pipeline đêm chạy test FULL).
2. ○ — vòng tròn trên 5 brief THẬT: `python scripts/sample_horizons_brief.py --check 5`
   (phải ✅ 5/5; ❌ thì gửi nguyên output cho Claude). Sổ brief mở CHỈ ĐỌC.
   ✅ 💻 14/10: **5/5 đạt** (07–13/10: 🔭 đúng canon, 2 lượt guard giống nhau).
3. ○ — bản mẫu để duyệt: `python scripts/sample_horizons_brief.py --out mau_3khung.md`
   (không gọi LLM, không gửi Telegram, không ghi kho) ⇒ đọc rồi báo Claude "duyệt" hoặc sửa gì.
   💻 14/10: user đã xem bản mẫu phiên 13/10, giao Claude tự quyết 3 điểm ⇒ đã vá (tuổi trung hạn
   "N lần đóng tuần" · 🚨 bỏ "Không đổi xu hướng." khi trung hạn GIẢM · câu nhắc lệnh MUA bắt cả dòng
   "entry · TP · SL") + xem trước Telegram tách theo mục (`0e7bd4c`; 💻 FULL **4.770 passed / 180,7s**).
   ✅ User giao Claude quyết luôn việc duyệt (14/10) ⇒ bước 4.
4. ✅ Claude đã đổi mặc định BẬT (14/10, `1d88e8a`). ✅ 💻 LAPTOP FULL **4.770 passed / 177,4s**.
   **CÒN:** 🖥️ DESKTOP merge + `python run.py test` (FULL) — trước 18:00 thì brief TỐI NAY là 3 khung, không
   thì merge sau khi phát tối in `⏱ TỔNG` (tối nay chạy code cũ). Sau merge 🖥️:
   `python run.py horizons --legend` (1 tin giải thích từ vựng vào Telegram).
5. 🖥️ DESKTOP — 5 phiên đầu sau khi bật: mỗi sáng xem tin Telegram (header 📊/🔭, khối 🔭 sau
   TLDR, Stance) + `Select-String -Path run_daily.log -Pattern '\[horizons\]|horizons_apply' |
   Select-Object -Last 5`; doctor badge "Brief 3 khung" phải ✅ (bật rồi thì state cũ là ❌).
   Brief bị cắt cụt (`python vnstock_llm_ledger.py --show` báo cụt) mới nâng trần token.

6. ○ (máy nào cũng được, NGOÀI khung pipeline) — số cho #27 "quay lại sớm":
   `python scripts/research_reentry.py --out reentry.md` (chỉ đọc kho, ~1–3 phút) ⇒ gửi file
   cho Claude; Claude trình bảng A/B/C để bạn chọn (hoặc không chọn).
   💻 14/10 lượt 1 (690 phiên 2024-01 → 2026-10, kho chỉ có từ 2024 ⇒ KHÔNG có năm giảm dài
   2018/2022): A, C **không lần nào kích hoạt**; B 1 lần (+0,29 điểm % CAGR) ⇒ Claude đề xuất
   KHÔNG làm A/B/C. Phát hiện lớn hơn: kẹp hiện tại (Câu 14 = B) **3,17% vs không kẹp 5,26% CAGR,
   max DD −10,0% vs −9,1%** ⇒ thêm dòng đối chứng `capA` (Câu 14 = A) + cột lượt đổi/năm.
   💻 lượt 2: capA 3,97% / −9,8% / 20,5 lượt đổi/năm (B 13,3; không kẹp 24,1) ⇒ **Claude đề xuất
   giữ B, không làm A/B/C**; chi phí của B để P3 (band v2 gốc theo trung hạn) xử. Bảng ở
   `THIET-KE-BRIEF-3-KHUNG.md` mục "Câu 14 — ĐO 14/10". Không đổi code.
   Lượt 3 (user hỏi sao không có 2018/2022): kho chỉ có VNINDEX từ 02/01/2024 (updater chỉ nối
   VỀ SAU) ⇒ script nay nối VNINDEX cũ từ VCI CHỈ TRONG BỘ NHỚ (đối chiếu phần chồng, không ghi
   kho) + in số mã độ rộng theo năm ⇒ 💻 merge rồi chạy lại cùng lệnh, gửi Claude.
   ✅ Lượt 3 (2.211 phiên 12/2017 → 10/2026, có 2018/2020/2022): B 2.45% / −19.0%, **A 3.62% /
   −16.4%**, không kẹp 3.83% / −18.8% ⇒ **user chốt 14/10: Câu 14 = A** (chỉ chặn tăng khi trung
   hạn GIẢM hoặc 🚨; ĐI NGANG tăng dần qua ⏳ báo trước 1 tuần), không làm A/B/C. Claude đã sửa
   code (`531b443`; ✅ 💻 FULL **4.778 passed / 185,5s**) — 🖥️ DESKTOP merge + `python run.py test`
   (FULL, đổi luật phân bổ chạy thật).

Chốt 14/10: #22 GIỮ (ô ép TĂNG vẫn giữ GIẢM của agent) · #23 GIỮ (chỉ nhịp chỉnh = bảo vệ
MỀM) · #27 Câu 14 = A, không làm A/B/C · **#20 đo xong ⇒ user chốt "cắt thẳng"**: tăng vẫn ≤1
bậc/lần + ⏳, GIẢM cắt thẳng tới bậc dữ liệu sau 2 phiên xác nhận (3.65%/−16.0%/13.1 lượt đổi vs
từng bậc 3.62%/−16.4%/14.7). Claude đã sửa code — 🖥️ DESKTOP merge + `python run.py test` (FULL).
💻 chạy lại 12:20 trên `13f541e`: cap 3.65%/−16.0%/13.1 · capStep 3.62%/−16.4%/14.7 — khớp. Cột "Mở
sớm/Đảo" của A/B/C lượt đó so nhầm với `cap` thay vì `capB` (vá `8f6afca`, không đổi quyết định nào).
✅ 💻 LAPTOP FULL **4.783 passed / 158,2s** tại `8f6afca` ⇒ CHỈ CÒN 🖥️ DESKTOP: merge (`git log
--oneline -1` = `8f6afca`) + `python run.py test` + `python run.py horizons --legend`.


## 0. ✅ XONG 15/09 13:33 — HAI KHO ĐÃ TÁCH NHAU từ 07/09 (Dropbox desktop tắt sync) · đã sync lại, merge, chữa 25/25 mã lệch cơ sở

**Nguyên nhân (user 10/09): Dropbox ở 🖥️ desktop bị TẮT SYNC bằng tay từ tối
07/09, quên bật lại.** Không phải code, không phải junction, không phải
conflicted copy. Đã bật lại 10/09 — đang upload.

Bằng chứng đã đo 09/09 trên laptop (U56): sổ cách ly 70 mã mtime 07/09 21:07 ·
`--from-drift-ledger --whole-series` (thử) tái tạo nguyên văn bảng U53 (VIM 35 ·
HU4 24 · SGR 9 · PJS 6 · ND2 5 · CHP 4) ⇒ bản laptop = bản trước chiến dịch ·
laptop Dropbox "Up to date" ⇒ server cũng vậy ⇒ bên không upload là desktop.

### 🖥️ DESKTOP — làm theo thứ tự, mỗi bước đợi bước trước xong

**Bước 1 ĐÃ LÀM tối 14/09 (22:04) — khác dự đoán ở 3 chỗ, đều đọc được:**
- `triage_basis_drift.py` KHÔNG rỗng: **25 mã** — nhưng KHÔNG PHẢI 70 mã cũ của
  laptop (không có VIM/HU4/SGR/PJS/ND2/CHP) ⇒ Dropbox đã đưa đúng bản desktop
  lên. 22/25 kho đứng 0–7 ngày = lệch cơ sở MỚI, phát sinh SAU chiến dịch 07/09
  (mùa sự kiện quyền tháng 9: HTN 1,50 · VIB 1,0952 · DGC 1,21 · PHR 1,84…).
  8 mã `0d` (BMI DVN DVP ELC PDN PTB TIP VLW) kho đã có bar 14/09 — **KHÔNG
  phải sạch** (đoán sai lúc 22:04): rebase chạy thử vẫn thấy vách 06–09/09 với
  2–4 bar cuối khớp nguồn ⇒ bar mới vào kho bằng đường KHÁC V1 (đêm 14/09 là
  đêm fallback KBS, cửa riêng 8%). Chữa như các mã kia.
  TW3 đứng **175 ngày** (kho dừng ~23/03) — mã đóng băng kiểu GH3. **VIB là
  VN30** ⇒ brief/heatmap thiếu bar VIB từ 09/09. "Kho sự kiện mù 0/25" là
  chuyện sổ đăng ký, không phải cửa chữa — script tự nói vậy.
- `pipeline_status.json`: updater `last_success 11/09` dù phát 14/09 đã qua
  chặng sync lúc 21:55 ⇒ updater 14/09 kết thúc với **`Errors > 0`** (marker
  chỉ ghi khi `error == 0`, `vnstock_updater.py:889`; `basis_drift` KHÔNG đếm
  là lỗi). Lỗi gì thì dòng tổng kết ở bước 5 nói. Rollup `18/08` là BÌNH
  THƯỜNG: chỉ ghi marker khi có data 1 phút để cuộn (`vnstock_rollup.py:559`).
- `⏱`: sync lưỡng cực — 10/09 9,0′ · 11/09 8,7′ nhưng 08/09 109′ · 09/09 113′ ·
  14/09 85′ (updater 4.860s). Trần task là **180′** (nâng 19/08, không phải
  120′ như CLAUDE.md cũ ghi) nên 152′/159′ vẫn đủ 14/14. Nghi đầu tiên:
  rate-limit (`⏳ …: rate-limit, chờ Ns`, `vnstock_updater.py:493`) — đếm ở bước 5.
- ✅ `⏱ TỔNG [2026-09-14 22:51] 140,8′ (14 bước)` đã in ⇒ các bước ghi bên dưới
  được phép chạy (user dán 22:5x).

2. **Đợi `⏱ TỔNG` 14/09 + icon Dropbox "Up to date"**, rồi dọn conflicted copy
   (laptop ghi vài file `_meta` hôm 09/09; `prices/` không có gì để dọn):
   ```powershell
   Select-String -Path run_daily.log -Pattern '⏱ TỔNG' | Select-Object -Last 1
   Get-ChildItem data_warehouse\_meta -Filter '*conflicted copy 2026-09*'
   Get-ChildItem data_warehouse\_meta -Filter '*conflicted copy 2026-09*' | Remove-Item
   ```
3. **Merge code** (⇄, code không đi qua Dropbox; mỗi bước pipeline là một
   subprocess riêng nên đổi code giữa chừng = các bước sau chạy code khác bước
   trước — vì thế mới phải đợi `⏱ TỔNG`):
   ```powershell
   git fetch origin claude/laptop-work-ono4qt
   git merge origin/claude/laptop-work-ono4qt
   git log --oneline -1            # dòng đầu phải ghi (HEAD -> main, origin/claude/laptop-work-ono4qt)
   python run.py test --fast       # ~2.565 passed
   ```
4. **Xoá lại `brief_watch.json`** rồi doctor. Kỳ vọng MỚI: "đã soi 0 phiên";
   sổ cách ly **25 mã** (chưa rỗng — chữa ở bước 5); VNINDEX bar cuối = **14/09**:
   ```powershell
   Remove-Item data_warehouse\_meta\brief_watch.json
   python run.py doctor
   ```
5. **Chữa 25 mã theo sổ cách ly** (○ một lần vì kho dùng chung — làm ở desktop
   vì đang ngồi đây; TUYỆT ĐỐI ngoài cửa sổ pipeline) + lấy dòng tổng kết updater
   14/09 (số lỗi + số lần chờ rate-limit) cho mục #2:
   ```powershell
   python scripts\triage_basis_drift.py --plan
   python scripts\rebase_ticker_history.py --from-drift-ledger --whole-series   # chạy thử — dán cho Claude
   Select-String -Path run_daily.log -Pattern '✅ Updated|❌ \d+ lỗi|Fallback KBS' | Select-Object -Last 8
   (Get-Content run_daily.log | Select-Object -Skip 49482 | Select-String -Pattern 'rate-limit, chờ' | Measure-Object).Count
   ```
   Chạy thử ổn (mỗi mã tự qua cửa `uniform_offset_report`; mã bị từ chối ⇒
   `--ticker <MÃ> --explain`) ⇒ thêm `--apply`, rồi `triage --plan` lại phải vơi.

   **✅ 15/09 — XONG 24/25.** 06:41–07:31 chạy thử lại: 14 OK, 5 không lấy được
   nguồn (VCI timeout ngắt quãng, mỗi mã ~6 lần × 30s), dừng sớm ĐÚNG thông
   điệp mới. 12:40 `--ticker ×14 --whole-series --apply`: **14/14 trong 70s**,
   không một timeout. 13:23 `--from-drift-ledger` chạy thử 10/11 rồi `--apply`
   **10/11 trong 45s** (VIB xong ⇒ VN30 đủ). Mỗi mã: sao lưu
   `_meta/backup_rebase/<MÃ>_20260915-*`, ghi nguyên tử, "chuỗi đã liền · bộ
   dò MỨC cũng sạch", tự xoá khỏi sổ. Hệ số đáng nhớ: PHR 1,8426 · HTN 1,5000
   · PTB 1,2624 · DGC 1,2064 · HUB 1,1372 · SVT 1,1065 · VIB 1,0950 (nguồn
   không đổi khối lượng ⇒ tool giữ nguyên, đúng). Bài học: VCI khoẻ/ốm theo
   GIỜ — 06:40 và 23:00 ốm, 12:40 và 13:20 khoẻ; lượt sau cứ thăm dò
   `--ticker BMI --explain` trước.
   **Còn TW3** (kho dừng ~23/03, 176 ngày): `--whole-series` từ chối vì tỉ lệ
   kho/nguồn trong vùng chồng lấn đi từ 1,0000 lên 1,0837 — có VÁCH trong vùng
   chồng lấn mà bộ dò bậc không thấy (dưới sàn 5 bar/phía sát ngày đóng
   băng?). Đường đi: `--ticker TW3 --explain` (đọc 12 bar đuôi, tìm ngày tỉ
   lệ đổi) ⇒ `--ticker TW3 --break-date <ngày> ` chạy thử ⇒ `--apply`.
   **✅ 13:32 XONG:** `--explain` cho thấy 11 bar đuôi 1,0834× và bar cuối 23/03
   khớp 1,0000× (13,00 ÷ 1,0834 = 12,00 — chính phiên GDKHQ); bộ dò MỨC cần
   ≥2 bar sau vách nên im. `--ticker TW3 --break-date 2026-03-23 --apply`:
   2.256 bar lấy thẳng nguồn + 6 bar (18–25/10/2016, trước độ phủ nguồn)
   nhân hệ số, "chuỗi đã liền". `triage --plan` ⇒ **sổ cách ly RỖNG**.

   **Kết quả 14/09 23:16–23:52:** `--plan` in đúng ba lệnh (sổ đăng ký 37 mã /
   493 dòng ⇒ không nạp lại). Chạy thử **10/25 mã OK** — BMI DGC DHG DIG DMC DNC
   DP1 DVN DVP ELC đều "lấy thẳng từ nguồn", giữ nguyên khối lượng — rồi
   **DỪNG SỚM**: `trading.vietcap.com.vn` Read timed out (30s) ~40 lần trong
   35 phút ⇒ HAD (RetryError), HTN, HUB ("nguồn trả rỗng") không lấy được nguồn;
   **12 mã chưa tới lượt** (IST PDN PHR PTB SHC SVT SZC TIP TW3 VAV **VIB** VLW).
   Dòng dừng sớm đổ cho "bước GHI / Dropbox/AV" là SAI (chạy thử không ghi gì)
   — đã vá `rebase_ticker_history.py`: phân loại nguồn/ghi, in đúng nguyên
   nhân, tổng kết tách "chưa lấy được nguồn" và "chưa tới lượt".
   Updater 14/09: `⚡ Fallback KBS: 1245 mã · Updated 1524 · Errors 181`;
   09/09: `Fallback KBS 1130 · Errors 150`; 10/09 và 11/09: `Errors 0`;
   `rate-limit, chờ` = **0** ⇒ chậm là VCI timeout, không phải rate-limit.
   **Còn làm (🖥️ desktop, ngoài cửa sổ pipeline, khi VCI trả lời):**
   ```powershell
   git fetch origin claude/laptop-work-ono4qt; git merge origin/claude/laptop-work-ono4qt   # bản vá dừng sớm
   python scripts\rebase_ticker_history.py --ticker BMI --explain            # thăm dò: xong trong vài giây = VCI sống
   python scripts\rebase_ticker_history.py --from-drift-ledger --whole-series   # chạy thử đủ 25 mã
   python scripts\rebase_ticker_history.py --from-drift-ledger --whole-series --apply
   python scripts\triage_basis_drift.py --plan                              # phải vơi
   ```
6. Brief close **15/09** là brief đầu tiên có đủ bản vá (tối 14/09 vẫn code cũ)
   — soi 4 chỗ ở mục 4b + dòng ledger Gemini.

### Bài học vận hành (đã đưa vào CLAUDE.md, hệ quả #5)
Kho lệch giữa hai máy mà `prices/` **không** có conflicted copy ⇒ nghi **sync bị
tắt** trước khi nghi code. Dấu hiệu rẻ nhất: icon Dropbox ở khay, và
`pipeline_status.json` hai bên lệch ngày. Doctor 09/09 trên laptop THẬT RA đã
réo — ⚠️ market_overview 07/09 · ⚠️ NN ròng 07/09 — nhưng đọc thành "pipeline
chưa chạy" chứ không phải "phát đã chạy ở máy kia mà chưa tới đây" (việc #11).

## 1. 🎚️ Hai badge "đủ mẫu" — ĐÃ XỬ, và cả hai đều khác dự đoán

**(a) auto-heal — ĐỪNG tắt vội, và lời khuyên cũ của badge là BẪY.**
`VNSTOCK_AUTOHEAL_BUDGET_S=0` trước đây **không tắt** mà **bỏ trần giờ** —
làm đúng theo badge sẽ cho auto-heal chạy không giới hạn, đúng hình dạng đã
giết lượt chạy 04/09. Đã vá (U54): `0` nay tắt thật.

Nhưng **đừng đặt nó**: `⏱ CHẶNG` tối 07/09 ghi `auto-heal 0s` — nó không tốn
gì. Badge chỉ đo HIỆU SUẤT (0 lành), không đo CHI PHÍ, và Claude đã chép lời
nó thành một lý do kinh tế mà số đo không đỡ. Yield 0 là **hệ quả của bản vá
`vnstock_ohlc_repair`** (rút mất lớp chiếm phần lớn hàng đợi), không phải dấu
hiệu hỏng. Tắt thì hàng đợi cách ly còn không được **dọn**, chỉ phình.

⇒ Để nguyên. Khi nào `auto-heal` ăn giờ trong `⏱ CHẶNG` thì mới hạ trần
`=120`, hoặc `=0` để tắt hẳn (chạy tay khi cần: `python run.py heal`).

**(b) Op.CF/vốn hoá — số THẬT, không lệch đơn vị. Sổ đếm nhầm ngành.**
Đầu bảng BID · BSI · DSE · HDB · NAB — **5/6 là ngân hàng/chứng khoán**, mà
với định chế tài chính thì Op.CF theo VAS gồm cả biến động tiền gửi/cho vay
(dòng bảng cân đối). Repo đã biết từ trước và xếp hạng rủi ro của brief ĐÃ
loại nhóm này. Sổ đang đếm mã không bao giờ tới được mục Rủi ro.

Đã vá: `scan_ocf_scale` dùng CHUNG danh sách với xếp hạng. KBC (BĐS) vẫn giữ.
○ **Việc của anh (một lần, kho chung — nhãn cũ 🖥️ là sai): xoá
`data_warehouse\_meta\brief_watch.json` để đếm lại** — sổ cũ toàn số rác. Vài
phiên nữa badge sẽ nói điều khác.

## 2. 📊 ĐÃ ĐO XONG phát tối 07/09 — còn đúng một chỗ đáng đào

**⏱ TỔNG 90,3′ → 38,3′** (mốc 09-03; 09-04 bị trần 120′ chấm dứt).
**Đệm dưới trần: 29,7′ → 81,7′** ⇒ rủi ro chạm trần coi như hết.

| bước | 09-03 | 09-07 | |
|---|---|---|---|
| ↳ updater | 10.527s* | **316s** | **−97%** — bản vá lớn nhất |
| brief | 646s | 59s | −91% |
| sync | 2.748s | 572s | −79% |
| train | 485s | 159s | −67% |
| screener | 846s | 669s | −21% |
| **validate** | 84s | **286s** | **+240%** ⚠️ chưa rõ vì sao |

\* từ chặng 09-04 (lần bị kill).

**Net BS là chỗ duy nhất còn đáng đào.** 09-03 `377s · 3,7 mã/s` → 09-07
`411s · 3,4 mã/s` — **chậm hơn**, và chiếm **411s/669s** của bước screener.
Screener trừ Net BS còn ~258s so với mốc 1.318s ⇒ bản vá 14 lượt → 1 đã ăn.

Hai cách đọc chưa tách được: (a) trần 8 req/s chạy đúng thiết kế và con số
"~125s" là phép tính sai vì giả định 1 request/mã — nếu mỗi mã tốn ~2,4
request thì ra đúng 3,3 mã/s; (b) song song không đạt nhịp. Muốn tách phải
đếm số request thật/mã.

**Đo lại 08–14/09 (desktop dán tối 14/09):**

| phát | ⏱ TỔNG | sync | updater | screener | brief | validate |
|---|---|---|---|---|---|---|
| 08/09 | 152,4′ | 6.547s | — | 656s | 322s | 91s |
| 09/09 | 158,6′ | 6.805s | 6.501s | 762s | 444s | 354s |
| 10/09 | 50,9′ | 540s | 263s | 690s | 523s | 330s |
| 11/09 | 41,7′ | 525s | 274s | 669s | 340s | 157s |
| 14/09 | **140,8′** (xong 22:51) | 5.121s | **4.860s** | **1.117s** | 754s | 89s |

Đọc: (a) **updater lưỡng cực — ĐÃ RÕ (14/09):** ~270s khi VCI khoẻ (10/09,
11/09: `Errors 0`), 4.860–6.500s đêm VCI timeout: 09/09 `⚡ Fallback KBS 1130 mã ·
Errors 150`, 14/09 `Fallback KBS 1245 · Errors 181`; `rate-limit, chờ` = 0.
Không phải khối lượng, không phải code — là nguồn. Hệ quả: đêm ấy marker
`pipeline_status` updater không ghi (chỉ ghi khi lỗi = 0) ⇒ việc #12. (b) Trần task thật là
**180′** (ps1 nâng 19/08) — 152′/159′ không bị chấm dứt, nhưng đệm chỉ còn
~25′ vào đêm xấu. (c) screener 656–762s: Net BS vẫn là khối lớn nhất, không
đổi. (d) validate 91 → 354 → 330 → 157s: vẫn chưa rõ vì sao, dao động 4×.
(e) brief 322–754s so 59s hôm 07/09 — chưa rõ, có thể ladder gọi lại; ledger
Gemini sẽ nói. (f) 14/09: screener **1.117s** (cao nhất từ 09-03: 846s) và
test **302s** (mọi đêm khác 95–109s) — cùng lúc user chạy triage/đọc log và
Dropbox đang upload sau khi bật lại; đêm 15/09 mà vẫn cao thì mới là việc.
Đệm dưới trần 180′ đêm 14/09: 39′.

## 3. 💳 Quyết Cerebras 402 — ○ máy nào cũng được · **NAY CÓ BẰNG CHỨNG**

Model watch T7 22/08: **Cerebras HTTP 402 "Payment required"** ở cả hai model.
Đây là hỏng **TÀI KHOẢN**, không phải model chết — đổi slug KHÔNG cứu được.

Hệ thống vẫn chạy, nhưng lưới dự phòng mỏng hẳn:

| Điểm | Còn sống |
|---|---|
| [1] sentiment | Gemini → Groq (từ 4 nấc còn 2) |
| [3-6] digest | Gemini + nemotron · Groq×2 → Gemini-lite |
| [7] brief | Gemini (agent CHÍNH) |

⚠️ **Gemini nay gánh cả ba chỗ** — nghẽn Gemini là hụt nhiều nơi cùng lúc.

📌 **Và nó đã nghẽn thật.** Doctor 07/09: `86 call · 30 lỗi · 25 rate-limit —
chạm trần Gemini:gemini-3.5-flash, Gemini:gemini-3.5-flash-lite,
Mistral:mistral-small-latest`. Đây không còn là lo xa.

Ba lựa chọn: **kệ** (rẻ nhất, rủi ro dồn vào Gemini) · **nạp tiền Cerebras**
(về nguyên trạng, không đụng code) · **tìm free thay thế** — phải probe SỐNG
trước rồi báo Claude:
```powershell
python scripts\probe_models.py --slug "OpenRouter=<slug>"
```

## 4. ⏰ NSO — ✅ TỰ XONG, KHÔNG PHẢI LÀM GÌ

Brief close 08/09 đã ghi **CPI 4.89% · IIP 14.4% · cán cân −0.12 tỷ USD, tất
cả `as_of 2026-08-31`** — kỳ tháng 8 đã về, không còn kẹt ở `2026-07-31`. GDP
vẫn `2026-06-30` là ĐÚNG (quý). ⇒ mạng nhà KHÔNG chặn NSO, bỏ luôn việc phát
4G. *(Jina ⚠️ cùng cụm nhưng **không gấp** — chỉ làm tin chấm bằng title+summary.)*

## 4b. ✅ XONG 15/09 20:41 — đối chiếu brief kế tiếp sau đợt vá 09/09: 4/4 đạt

~~Dọn cache tin cụt~~ — **không cần nữa** (đo 09/09): `--reanalyze` chỉ chấm
lại 8 tin MỚI NHẤT, mà 09/09 đã có 12 tin mới nên hai câu cụt của 08/09 không
được đụng tới — nhưng chúng cũng đã **rơi khỏi cửa sổ brief** (brief lấy 6 tin
mới nhất trong 3 ngày). Vô hại; chỉ còn hiện ở sub-tab Vĩ mô của dashboard.
Muốn sạch hẳn thì `python vnstock_news_feeds.py --reanalyze --max-analyze 30`
(≈30 call LLM, ngoài giờ pipeline) — tuỳ, không bắt buộc.

Lượt `--reanalyze` 09/09: 3/8 tin trống. Ledger đọc ra: **~nửa câu đầu bị cắt
ở 256 token** (Gemini 3.5 Flash suy nghĩ tiêu trần — gốc thật của "tác động:
Nh") và 3 lần gọi lại dính 429 vì bắn sát lần đầu. Đã vá tiếp (U55-1b): kê
768 token từ đầu · gọi lại lỗi thì đi tiếp nấc kế thay vì trả câu cụt · có vết
`✂ provider cắt giữa câu (<nấc>)` trong `--show` + tổng kết CLI + WARNING trong
`run_daily.log`. Lần `--refresh` sau kỳ vọng: **12 call cho 8 tin → ~8-9**,
không còn dòng `✂` (có thì dán cho Claude).

Brief close 15/09 20:41 (`telegram close --force`, code `661b193`) — soi 4 chỗ:
1. ✅ Header sạch, không còn `(2 dòng)` / `(1 dòng, optional)`.
2. ✅ "10Y − lãi suất điều hành = -0.07 điểm % → mỏng — sát 0 (… chưa tính
   ÂM)"; band phân bổ −0.08 (dự đoán ≈ −0.07; ON nhảy +1,88 điểm % lên 5,16%
   nên gauge thanh khoản đổi, lệch 0,01 là hợp lý).
3. ✅ "Sự kiện sắp tới" chỉ 16/09 (MSR) và 17/09 (TCX, GEE) — không có 15/09.
4. ✅ Dẫn dắt +0.099pp · Tụt hậu -0.273pp — cùng 3 số lẻ.

Quan sát thêm, CHƯA đủ mẫu để vá (để `brief_watch` đếm, đừng ghi thành việc):
- TLDR "thanh khoản vẫn dưới trung bình" nhưng Tổng kết "tăng 4% so với trung
  bình 5 phiên" — có thể TLDR so trung bình dài hơn; soi lại nếu lặp.
- Danh mục EIB: "GIỮ vì … có thông tin thay đổi địa điểm chi nhánh hỗ trợ kỹ
  thuật" — model gán tin vặt làm lý do kỹ thuật (nói nhảm mềm, guard chữ
  không bắt được).
- 17/09 TCX (VN30) trả cổ tức cổ phiếu 20% ⇒ đêm 17/09 (hoặc 18/09) V1/cửa
  KBS sẽ cách ly TCX (lệch ~16,7%), badge doctor `basis_drift` réo — là ĐÚNG,
  chữa bằng `--from-drift-ledger --whole-series` như mục Lệch cơ sở. MSR cổ
  tức tiền 1.000đ có thể cũng vào sổ (tuỳ giá).

## 4c. ✅ XONG — đo 29/09: super 5/5 · ultra 4/4 OK ở trần 8.000; suy nghĩ 53–79% token ra (trần 2.800 cũ bị thinking ăn)

Đo 15/09: super cụt 3/3, ultra cụt 1/1 cho brief (ultra 2/2 OK cho digest
ngắn; 14/09 super 2/3 OK) ⇒ trần `_BRIEF_MAX_TOKENS` = 2.800 vừa khít bản brief
tiếng Việt ~1.100 từ với tokenizer nemotron (2–3 token/từ), ngày dài tin/sự
kiện là đứt; Gemini có `_THINK_HEADROOM` 8.000 nên không sao.

**Vá (cùng commit):**
1. Sổ LLM ghi `usage` cả khi call LỖI (mọi vòng: base/Gemini/Mistral, Cerebras,
   OpenRouter, Claude) và tách `reasoning_tokens` từ
   `completion_tokens_details` ⇒ `python vnstock_llm_ledger.py --show` in thêm
   `↳ suy nghĩ: N token (x% token ra)` và `↳ lần lỗi cuối tốn: vào · ra · trong
   đó suy nghĩ`. Số cố ý KHÔNG vào `last_error` (cầu dao dò `\b40[123]\b`).
2. `OpenRouterAgent._OUTPUT_HEADROOM = 5200` cộng vào mọi call (2.800 → 8.000
   cho brief) — trần, :free không tốn.

**Phép đo (ledger đêm kế có gọi OpenRouter, tức khi Gemini hỏng ≥ 1 lượt):**
- super hoặc ultra có `OK ≥ 1` cho brief ⇒ nới trần là đủ, đóng mục.
- vẫn cụt: đọc dòng `lần lỗi cuối tốn` — `ra ≈ 8.000` mà `suy nghĩ` gần hết ⇒
  model nghĩ tiêu budget ⇒ bước kế là tắt/giới hạn reasoning (tham số
  `reasoning` của OpenRouter — PHẢI probe sống trên máy thật trước, chưa có
  bằng chứng nemotron nhận tham số này); `suy nghĩ ~0` mà `ra ≈ 8.000` ⇒ model
  lan man, đổi model.
- Không thấy dòng nào vì Gemini OK cả đêm ⇒ chưa đo được, KHÔNG phải xong.
- **Đo 16/09:** super 2 call · 1 OK · 1 cụt (trần 8.000 — từ 0/4 lên 1/2), ultra 1/1 OK. Call cụt KHÔNG mang usage (không có dòng `lần lỗi cuối tốn`) ⇒ nghi OpenRouter không trả `usage` khi cắt, hoặc call đó chạy trước khi merge 4c. Chưa kết luận reasoning — đo thêm một đêm có OpenRouter gọi.
- **Đo 29/09 (chốt):** super 5 call/5 OK, `suy nghĩ: 3,589 token (53% token ra)`; ultra 4/4 OK, `4,709 token (79%)`. Nới trần là đủ và đúng chẩn đoán: thinking ăn gần hết 2.800 cũ. Hệ quả: call nemotron dài hơn (mỗi call ≤90s timeout), brief bước 14 tối 29/09 1.743s — nếu lặp, cân nhắc giới hạn reasoning (tham số `reasoning` OpenRouter, PHẢI probe sống) hoặc log giờ từng agent.

## 5. 🧭 Brief phân bổ tháng 9 — ✅ XONG 29/09 ~23:00

Tạo từ dashboard (Tin tức → 🧭 Phân bổ → 📝 Tạo brief): Gemini (qua lite) +
Nemotron Super đều ra bản đủ; Cerebras bị cầu dao bỏ đúng thiết kế. Điểm tổng
hợp −0,342 khớp 7 dòng trọng số. Bản Super: thập phân kiểu VN ("-0,34",
"25 917"), lẫn tiếng Anh/Pháp ("weakening", "dominer") và đọc SAI nghĩa tilt
(+1 band = phòng thủ hơn, không phải "xu hướng tăng") — chỉ là bản phụ, ghi
nhận cho 4c. Badge `allocation` sẽ hết ⚠️ ở doctor kế.

## 8. 🤖 Brief chiều bằng CLAUDE thay ladder free — code xong 30/09 (đã qua thẩm định 3 góc), CHỜ USER LÀM 4 BƯỚC

Lõi `vnstock_claude_cli` (backend Claude Code headless dùng chung) +
`vnstock_brief_pack` + `run.py brief --engine|--export-pack|--from-file` +
skill `/brief-close` (viết tay) + `/brief-review` (soi sáng hôm sau) đã vào
nhánh (#25, U61 + U62). Mọi thứ quanh thân brief (guard, memory, sổ LLM, khung
Telegram, marker một-brief-mỗi-phiên) là code cũ — chỉ AGENT đổi. Đường Claude
hỏng ⇒ tự rơi về ladder, KHÔNG mất brief; marker ghi `claude_error`, badge
doctor "Engine brief" nói lý do, đỏ khi hỏng ≥ 3 ngày liền.

**Thẩm định (workflow 3 thiết kế × 3 giám khảo, 30/09):** A = CLI headless
trong bước 14 (8/7/8) là đường chính; B = tay bằng skill là đường ghi đè; C =
API trả tiền chỉ khi user muốn; D = Routine cloud LOẠI (cloud không gọi được
`api.telegram.org`, kho không lên cloud, cửa gác nửa đêm chặn fallback).

**A. 🖥️ DESKTOP — 4 bước, làm dưới ĐÚNG tài khoản Windows chạy task (`admin`)**

> **Trạng thái 01/10 ~01:30 (🖥️ desktop, tài khoản `admin`):** bước 1 ✅
> (`c7686ca`, `--fast` 2.759 / 108s, 30/09 tối) · bước 2 ✅ (`--check` ok,
> auth Max, probe `claude-opus-5-5` 4,8s; lần đầu `shim: true` vì máy chỉ có
> `claude.cmd` npm → cài native v2.1.285 vào `C:\Users\admin\.local\bin`,
> ghim `VNSTOCK_CLAUDE_CLI_EXE` bằng dấu `/`, `shim: false`) · bước 4 ✅
> (`VNSTOCK_LLM_ENGINE=claude`, `--check` 6/6 engine = claude) · bước 3 A/B ✅
> 01/10 ~02:45 `telegram close --engine claude --force` bù phiên 30/09: log
> `[brief] ⏱ claude-cli: 56s · ✅ 5,636 ký tự · $0.31` — ĐƯỜNG A CHẠY THẬT trên
> desktop lần đầu. Phát 30/09 chạy ladder (công tắc bật sau 18:00). **Phát 18:00 01/10 là
> ĐÊM CLAUDE ĐẦU TIÊN** — sáng 02/10: `/brief-review` (○) + 🖥️
> `Select-String '⏱ claude-cli' run_daily.log` phải có `[news]` `[audit]`
> `[train]` `[brief]`; #913 và #914 đều 4 sao (#914 chấm qua `/brief-review` desktop 01/10 sáng, U66).
> **`--review` sau lượt bù (01/10 ~03:00):** marker `close=2026-09-30 · engine=claude ·
> máy=PICHU`, memory #914 (8.136 ký tự, auto 0.823), guard raw 73 → final 77 ·
> 48 dòng khác. **Soi diff raw/final #914** (`Get-Content -Encoding UTF8`): gần
> hết 48 dòng là khối canon thay theo thiết kế (vĩ mô 13 · tin 6 · sự kiện 4 ·
> báo cáo 3 · rủi ro 3 · dẫn dắt 1 · caveat 1); sửa thật vào chữ Claude chỉ
> "tăng +8%" → "tăng 8%" và dạng dòng Tụt hậu — KHÔNG có số nào phải sửa. Giá
> phải trả: guard canon BỎ 3 câu đúng và có giá trị của Claude — "Hàm ý: môi
> trường thắt chặt nhẹ, bất lợi cho nhóm vay nợ cao và dòng vốn ngoại" (vĩ mô),
> "Khung tháng đồng chiều với bias GIẢM của ngày" (báo cáo), "PET vừa tăng
> +28.2%…" (rủi ro) — và bản sự kiện gộp gọn có thêm MWG/KDH 07/10. Guard sinh
> ra cho ladder hay bịa; với Claude nó đang cắt bớt. **CHỜ ĐẾM ≥3 đêm Claude rồi
> quyết** (ứng viên: canon guard giữ câu "Hàm ý" KHÔNG chứa số của model).
1. Merge code: `git fetch origin claude/laptop-work-ono4qt && git merge
   origin/claude/laptop-work-ono4qt` rồi `python run.py test --fast`.
2. Cài Claude Code CLI **bản cài native** (ra `claude.exe`, không phải
   `claude.cmd` của npm) + đăng nhập (`claude` → `/login`). Go/no-go bằng
   ĐÚNG cờ của đêm: `python vnstock_brief_pack.py --check` → JSON `ok: true`,
   `auth.loggedIn: true`, `probe.model`, **`shim: false`**. Nếu `shim: true`
   hoặc `exe_source: path` thì ghim `VNSTOCK_CLAUDE_CLI_EXE=C:\\Users\\admin\\.local\\bin\\claude.exe`
   vào `.env` (Task Scheduler dùng PATH registry; shim `.cmd` làm cmd.exe
   đọc lại argv ⇒ prompt của news/audit có `|<>%` sẽ hỏng dù brief chạy được).
   Gói thuê bao không mở Opus ⇒ `VNSTOCK_CLAUDE_CLI_MODEL=claude-sonnet-5-5`.
3. A/B có ý thức (sau 15:05, sẽ gửi TRÙNG nếu phiên đã có brief):
   `python run.py telegram close --engine claude --force` → log
   `[brief] ⏱ claude-cli: Ns · ✅ N ký tự · $x`, Telegram footer
   `🤖 Claude Code · opus-5-5`, kho có `_meta\brief_claude_raw.md` +
   `_meta\brief_claude.md`.
4. Bật cho pipeline: `.env` thêm **`VNSTOCK_LLM_ENGINE=claude`** (công tắc
   CHUNG cho cả 5 bước LLM: news · audit · train · reflection · brief — #26
   xong) — hoặc chỉ một bước, ví dụ `VNSTOCK_BRIEF_ENGINE=claude`; đè riêng
   `VNSTOCK_<NEWS|AUDIT|TRAIN|REFLECTION|DIGEST|BRIEF>_ENGINE=ladder` để tắt
   lẻ. `.env` KHÔNG đồng bộ ⇒ chỉ desktop. Tắt = xoá dòng. Phép đo sáng hôm
   sau ngoài brief: `Select-String '⏱ claude-cli' run_daily.log` phải có dòng
   `[news]`, `[audit]`, `[train]` (và `[reflection]` khi có lệnh đóng);
   `llm_ledger --show` dòng `ClaudeCode:*` nhiều call.
   Sáng hôm sau: `/brief-review` (○) — nó chạy `vnstock_brief_pack.py --review`
   rồi hỏi chấm sao; ≥4 sao thành mẫu few-shot.

**B. ○ tay — `/brief-close`** (khi muốn tự thay bản ladder hôm đó, hoặc
desktop đêm rơi về ladder). **Từ 01/10 skill làm TRỌN VÒNG trên máy đang
ngồi** (🖥️ desktop hay 💻 laptop đều được, miễn Claude Code mở tại
`C:\vnstock` có kho): tự kiểm gói đúng phiên, thiếu/cũ thì tự `run.py brief
--export-pack`, đọc `brief_prompt.md`, ghi `_meta\brief_claude.md`, HỎI user
rồi mới `run.py brief --from-file` (guard → memory → Telegram → marker
`engine=claude-file`). Python luôn gọi thẳng `%USERPROFILE%\.venv\Scripts\
python.exe` vì Claude Code mở từ shell trần từng trỏ `C:\Python314` không có
pandas (30/09 desktop). Điều kiện: kho đã có bar hôm nay (sau sync 18:00 hoặc
tự `run.py sync`); gói xuất lúc kho chưa sync là phiên HÔM QUA — skill tự nhận
ra và dừng, không viết từ dữ liệu cũ. Ngày làm việc từ 18:00 tới `⏱ TỔNG` KHÔNG
xuất gói từ laptop (pipeline đang ghi kho). Cửa một-brief-mỗi-phiên: phiên đã
có brief thì lệnh im, skill hỏi có gửi bản thứ hai bằng `--force` không (A/B
có ý thức); gửi TRƯỚC 18:00 thì bước brief của phát tối tự bỏ qua, không trùng.
Không có Claude Code thì dán `brief_prompt.md` vào claude.ai, dán trả lời vào
`brief_claude.md`, rồi `--from-file` tay. Telegram lỗi đêm A ⇒ gửi lại bằng
`--from-file` (bản đã qua guard ở `brief_claude.md`, không tốn call). Skill là
file trong repo ⇒ **⇄ CẢ HAI merge** mới có bản mới. `/brief-review` cũng đã
đổi sang venv Python.

**C. API trả tiền theo token**: `ANTHROPIC_API_KEY` + bật agent Claude trong
⚙️ (checkbox nay hết bị khoá — `ClaudeAgent._ENV_KEY`). `ClaudeAgent` vẫn
Haiku qua HTTP thô; nâng lên Opus 5.5 + SDK chỉ khi user chọn C.

## 7. 🔎 Soi brief 16–29/09 — việc còn lại cho user (chi tiết U60)

**🖥️ DESKTOP, thứ tự:** (1) ✅ đã merge `34f614e`, `--fast` 2.640 passed / 137s
(29/09 ~23:20). (1b) ✅ đã merge `1a45a91` (cửa brief chiều), `--fast` 2.643 / 327s (máy bận
nhất thời). (1c) ✅ **đã merge `a4407b0`** (log từng agent + cap 240 trong
script), `--fast` 2.645 passed / 102s (30/09 00:40) — phát tối 30/09 in
`[brief] ⏱ …`. (1d) 00:50 chạy lại script Admin: `PT4H` ✅ NHƯNG script chọn
**`C:\Python314\python.exe`** (Python hệ thống 3.14) vì cửa sổ Admin chưa kích
hoạt venv ⇒ đăng ký lại ngay 00:55 với venv thật ✅ (`Actions.Execute` =
`C:\Users\admin\.venv\Scripts\python.exe`, `PT4H`, Weekend cũng theo venv). Lệnh đã dùng:
```powershell
.\scripts\setup_scheduled_tasks.ps1 -PythonExe 'C:\Users\admin\.venv\Scripts\python.exe'
(Get-ScheduledTask -TaskName 'VnStock Daily Pipeline').Actions.Execute
```
(dòng cuối phải in đường venv; đường này lấy từ chính dòng `Update: …` của gói
vnstock trên desktop). Script đã thêm lưới: nhận `$env:VIRTUAL_ENV`, từ chối
Python hệ thống trừ `-AllowSystemPython`.
(1e) ✅ **01:15 desktop merge `e3ffab4`** (cửa dừng VCI trong `refresh_upcoming` +
lưới script), `--fast` 2.647 passed / 102s ⇒ phát tối 30/09 chạy với TRỌN BỘ vá
đêm 29/09: guard brief, slug mới, cửa brief phiên phủ, log từng agent, cap 240
bằng venv, cửa dừng VCI. Phép đo: `Select-String '⏱ TỔNG|\[brief\] ⏱|\[events\]'
run_daily.log | Select-Object -Last 10`.
(1f) ✅ **01:40 desktop merge `22e1678`** (gauge thanh khoản phân kỳ kỳ hạn, #19),
`--fast` 2.648 passed / 101s. Không còn việc nào chờ tay user cho phát 30/09.
(2) **28/09 ĐÃ RÕ** (log 29/09 23:30): pipeline khởi động 21:15, sync 7.272s
(VCI ốm → KBS 1.027 mã, partial 151 lúc 23:11), tới bước brief lúc **00:13** →
cửa `_should_push_close` thấy "ngày làm việc, trước 15:00" → bỏ qua như chạy
bù sáng → `brief 0s`. Đã vá (#20a). **21/09 chưa rõ**: `run_daily.log` xoay
vòng ở 5 MB nên chỉ còn từ 25/09; đời cũ ở `run_daily.1.log`. Dán:
```powershell
Select-String '⏱ TỔNG' run_daily.1.log, run_daily.2.log
Select-String '\[brief\] (bỏ qua|close brief sent|❌)' run_daily.log, run_daily.1.log, run_daily.2.log
Get-ScheduledTaskInfo -TaskName 'VnStock Daily Pipeline' | Select-Object LastRunTime, LastTaskResult, NextRunTime
```
(tên task đúng là `VnStock Daily Pipeline`; `brief_push.json` chỉ giữ phiên
mới nhất nên không kể được quá khứ.)
**Đọc log 23:55:** `run_daily.1.log` có `⏱ TỔNG` 11→18/09 và 22→25/09, **KHÔNG có
21/09**; `[brief]` nhảy từ msg 271 (18/09) sang 275 (22/09) — 272/273 là hai tin T7
19/09, 274 là alert ladder DOWN 22/09 ⇒ 21/09 không gửi gì. Nhưng sổ LLM 21/09 có
133 call gồm đúng bộ agent brief (Mistral 4 · super 3 · ultra 2) ⇒ pipeline 21/09
CHẠY tới bước brief rồi CHẾT giữa chừng (không `⏱ TỔNG`, không dòng `[brief]`):
nghi chạm trần 180′ ngay trong bước brief (bước brief từ 22/09 mất 1.393–2.532s vì
Gemini 503/timeout) hoặc máy tắt. 28/09 xác nhận bằng dòng log
`[brief] bỏ qua: chưa tới 15:00 (hiện 00:13)` — đúng bug #20a. Task lịch khoẻ
(LastTaskResult 0, Next 30/09 18:00). Lệnh kế, 🖥️ DESKTOP:
```powershell
Select-String '^\[run\.py\] 2026-09|=== run.py all ::|\[run\.py\] ⏱ |partial:|Fallback KBS|Traceback' run_daily.1.log | Where-Object { $_.LineNumber -gt 28158 -and $_.LineNumber -lt 39830 }
Select-String 'OpenRouter|Nemotron|Gemini|Mistral|Cerebras|ladder|\[brief\]|không đạt|loại' run_daily.1.log | Where-Object { $_.LineNumber -gt 33500 -and $_.LineNumber -lt 39830 } | Select-Object -Last 80
```
**Đọc log 00:20 — 21/09 ĐÃ RÕ:** khởi động 20:12:20, sync 5.940s (KBS 1.165 mã,
partial 171), screener 1.363s, news 1.041s, train 739s, audit 460s… cộng dồn 168′
khi `=== brief ===` bắt đầu (~23:00); 25 dòng sau là header phát 22/09 ⇒ **trần
180′ giết giữa bước brief** lúc ~23:12. Sổ LLM: doctor đếm 133 call trước brief,
cuối ngày vẫn 133 ⇒ bước brief chưa ghi nổi một call (calls Mistral/super/ultra
21/09 là của `strategy_loop` trong train + auditor). Vá: (a) script cap Daily
180 → 240 (#21) — 🖥️ DESKTOP **Run as Administrator** chạy lại
`scripts\setup_scheduled_tasks.ps1` thì mới ăn; (b) log bước brief nay in
`[brief] ⏱ ctx+prompt: Ns` + `[brief] ⏱ <agent>: Ns · ✅/❌ …` từng agent (#21a).
**22/09 đoạn log thô (01:00) — thủ phạm của cả #21:** bước brief mở 21:49, rồi 52
dòng `vnstock.core.utils.client - ERROR - API request failed: … iq.vietcap.com.vn …
Read timed out (read timeout=30)` liên tiếp tới 22:17 = 28′ trong 30,8′ của bước.
Đó là `_auto_refresh_events` → `vnstock_events.refresh_upcoming` gõ VCI cho VN30 ∪
movers (~52 mã) đúng đêm VCI ngã (updater đã phải rơi sang KBS), không có cửa dừng.
Đã vá (#21b, `refresh_upcoming` dừng sau 3 mã lỗi liền, giữ cache, không ghi đè
file khi 0 mã OK). Phần LLM chỉ ~2′; "+1 OK mà bản trắng" (#24) chờ dòng log từng
agent ở phát kế.
(3) Đêm 22/09 ladder DOWN: `python vnstock_llm_ledger.py --show --day 2026-09-22`
(tin Telegram cắt sau dòng flash-lite, chưa thấy OpenRouter/Groq đêm đó).
(4) ✅ LNH ON: `--diag` 01:20 fetch tươi in y hệt cache (28/09 ON 0,48 · 1W 6,20;
25/09 ON 0,87 · 1W 4,73; 24/09 ON 1,10 · 1W 5,06) ⇒ parse đúng, số của SBV. Vá ở
gauge (#19): ON và 1W phân kỳ > 1,5 điểm ⇒ `dir 0`, nhãn in cả hai số — chờ desktop
merge cùng đợt sau. **○ máy nào cũng được:** console.mistral.ai xem quota để biết
có bật lại giọng thứ tư không.

## 6. 💻 Laptop — merge + nâng vnstock 4.0.7 TRƯỚC desktop

✅ **Laptop ĐÃ merge** `claude/laptop-work-ono4qt` — full `3.158 passed / 161,8s`
tại `c969d6a`, rồi `--fast` **2.565 passed / 110,6s** tại `b04c908` (09/09,
vnstock 4.0.4). Laptop `main` = đầu nhánh.

🖥️ **DESKTOP CHƯA MERGE (tới 14/09 22:04) — brief tối 14/09 vẫn sinh bằng CODE
CŨ.** Lệnh merge nằm ở #0 bước 3. Làm **ngoài cửa sổ pipeline**: từ lúc task
Daily khởi động (18:00; máy tắt giờ đó thì `StartWhenAvailable` chạy bù ngay khi
bật máy — phát 08–14/09 đều khởi động ~20:15–20:40) tới dòng `⏱ TỔNG`
(~21:00–23:15). Brief đầu tiên có bản vá = phiên kế tiếp sau khi merge.

**📦 vnstock 4.0.8 đã ra (16/09; 4.0.7 ra trước đó) — cổng gỡ chặn 4.0.6 đã mở.** Đúng thứ tự:
1. 💻 Laptop TRƯỚC: `pip install vnstock==4.0.8` → `run.py doctor --net` +
   `run.py test` **ngay**.
2. Chạy vài ngày xem có gì lạ.
3. Sạch rồi mới đụng 🖥️ desktop, và **không nâng sát 18:00**.
4. Hỏng thì lùi: `pip install vnstock==4.0.4 vnai==2.4.8`.

Desktop giữ 4.0.4 — nó chạy phát tối, không phải chỗ để thử.
*(4.0.6 làm chết mọi lệnh gọi mạng — `env.py:136 UnboundLocalError`.)*

## 9. 📰 Cảnh báo TIN QUAN TRỌNG mỗi giờ → Telegram — ĐÃ CHẠY trên 🖥️ desktop 04/10 (#31)

### 📋 CÒN PHẢI LÀM — chốt 04/10 tối (news-alert + Bluesky)

**Việc của USER**

| # | Việc | Máy | Khi nào | Lệnh / cách làm |
|---|---|---|---|---|
| ~~U1~~ | ✅ **XONG 04/10** — đã merge bản vá **tin dư hết hạn sau 6h** (`d6c723c`) | 🖥️ DESKTOP | — | `git fetch origin claude/magical-dirac-yu672i` rồi `git merge origin/claude/magical-dirac-yu672i` |
| ~~U2~~ | ✅ **XONG 04/10** — đã xoá mật khẩu khỏi phiên + **thu hồi App Password** (lần sau cần thêm/bớt người thì tạo mới) | 🖥️ DESKTOP + app Bluesky | — | `Remove-Item Env:BSKY_APP_PASSWORD, Env:BSKY_HANDLE` · bsky.app → Settings → Privacy and security → App passwords → xoá |
| U3 | Để máy **bật, không ngủ** — 24/7 chỉ chạy khi máy thức (tắt/ngủ thì bật lại chạy bù 1 lượt, gom tối đa 36h) | 🖥️ DESKTOP | Một lần | Settings → System → Power → Sleep: Never |
| U4 | **Theo dõi số tin/giờ.** 07/10 đo: ngưỡng 75 ⇒ 0 tin/23h (điểm cao nhất 72 — prompt nén thang) ⇒ **chốt 65 qua `.env` desktop** (`VNSTOCK_NEWS_ALERT_MIN_SCORE=65`, ~10 tin/ngày theo số đo). Theo dõi 2–3 ngày: nhiều ⇒ `=70`, ít ⇒ `=60`; KHÔNG sửa prompt. Lọc trùng link/tiêu đề trước khi gửi: VÀO MAIN `292626b`. 07/10 khuya: gửi bù xong + `.env` đặt 65; user thấy ít, đo lại 24h: ≥65 = 13 · ≥60 = 31 · ≥55 = 72 ⇒ khuyên **`=60`** (vùng phẳng 58–62; ĐỪNG xuống dưới 58) ⇒ đếm tiếp vài ngày | 🖥️ DESKTOP / Telegram | 08–10/10 | `Select-String '\[news-alert\]' C:\vnstock\run_daily.log -Encoding UTF8 \| Select-Object -Last 12` |
| U5 | Thấy **một sự kiện bị gửi lặp** qua nhiều giờ (bài theo sau KHÁC tiêu đề — mới chặn bằng prompt) ⇒ forward 2–3 tin mẫu cho Claude | Telegram | Khi gặp | — |
| U6 | **Chấm lại List Bluesky sau FOMC cuối tháng 10** — Claude tự NHẮC lúc 08:00 CN 01/11 (Routine `trig_01GKctN7TFpWfc1Dr4f7GXqZ`) | 🖥️ DESKTOP | 01/11 | merge → `python scripts/bsky_eval.py` → `y` → dán output cho Claude → Claude sửa ⭐ → `bsky_make_list.py --write-env --prune` (App Password, nhập TỪNG DÒNG) |
| U7 | (Tuỳ) Nâng `vnii 0.2.6` / `vnstock-installer 3.1.3` — thử ở laptop TRƯỚC, `run.py test` xanh rồi mới desktop | 💻 LAPTOP → 🖥️ | Khi rảnh | lệnh `pip install --upgrade --extra-index-url https://vnstocks.com/api/simple …` in trong cảnh báo pytest |
| ~~U8~~ | ✅ **XONG 07/10 ~00:30 (🖥️ desktop, main `71a3f6b` full 3.832 passed):** (1) sổ nghi ngờ Op.CF = SỐ THẬT (BCTC 2025 Finhay) ⇒ U77 `--verify` đã ghi HDC −1,016.8 · KBC −17,343.9 · PVC −529.5 · VVS +2,133.5 tỷ ⇒ sổ 0 phiên, chỉ réo lại khi số đổi · (2) brief phân bổ tháng 10 đã tạo (B4, CP 15%) — 3 lưu ý: dòng NN dính gạch (đã vá `71a3f6b`), '400 triệu USD' không khung thời gian, tóm tắt Q4 '20-15%' lệch ghi chép '20–30%' (soi tab Báo cáo) | 🖥️ DESKTOP | — | — |
| ~~U9~~ | ✅ **XONG 12/10: Q3_update đọc ảnh + digest; tilt mất vì Q3 kéo loãng Q4 ⇒ Claude thêm luật "cùng nguồn, quý mới thay quý cũ" (user chốt); 🖥️ desktop đã merge + test 21:28, tilt +1 trở lại (U28).** Bản gốc: Q4.docx: ✅ **đọc ảnh XONG 04/10** (26 ảnh → 53.486 ký tự, $1,15) + digest — nhưng digest khi ấy chỉ thấy 12K đầu (đã vá: nấc Claude Code đọc trọn) ⇒ **merge rồi chấm lại riêng Q4**, sửa chính tả nguồn. ✅ chấm lại 23:53 (CP −1) — nhưng prompt sau đó neo stance vào danh mục VN + sửa tóm tắt cắt giữa chữ ⇒ ✅ **chấm lại lần 2 XONG 05/10 00:00** (2 báo cáo): Q4 CP −1 có căn cứ (báo cáo khuyên cổ phiếu 20–30%, thậm chí ~0), Vàng −2→−1, Trái phiếu +1→0 (bỏ quan điểm trái phiếu Mỹ); consensus CP −1,00 ⇒ **tilt +1 (phòng thủ hơn)**. **05/10: tilt NHẠT DẦN theo tuổi** (đủ 1 band tới 30 ngày, trượt tuyến tính về 0 ở 90 ngày — Q4 đủ tới 03/11, nửa band 03/12, hết 02/01/2027). Còn Q3_update. **12/10 `--show`: Q3_update ĐÃ có `report_date 2026-07-17` + source (gõ nhầm "HedgeAcedemy"), chỉ thiếu CHỮ (🖼); nhưng tên file ghi `11.08.2026` ⇒ user mở file xem ngày thật. 17/07 = 87 ngày, trọng số 0,05, hết hẳn 15/10 ⇒ BỎ, khỏi đọc ảnh. 11/08 = trọng số ~0,47 tới hết 09/11 ⇒ đáng làm, NHƯNG đồng thuận CP đang đúng −1,00 = ngưỡng tilt ⇒ báo cáo cũ hơn mà bớt bi quan sẽ kéo tilt +1 về 0.** Q3_update: cùng quy trình (thiếu chữ) | 🖥️ DESKTOP (có Claude Code) | Khi rảnh | merge → `python vnstock_reports.py --set-meta 57ab0fd0d74c6cb5 --source HedgeAcademy` → `python vnstock_report_digest.py --redigest --id 57ab0fd0d74c6cb5` (log KHÔNG được có "⚠ chỉ đọc") · Q3: `--set-meta 8b6920e1a242f5b0 --report-date <YYYY-MM-DD>` → `vnstock_report_vision.py 8b6920e1a242f5b0` → `vnstock_report_digest.py --refresh` |
| ~~U10~~ | ✅ **XONG 05/10** (test cả 2 kênh tới đúng group; `.env` hết dòng trùng) — **CẤU HÌNH XONG 05/10 ~02:30** (doctor: "tin mỗi giờ → bot + group riêng"; bot tin `@News_hourly_bot` → group News Hourly Update `-5480122941`; bot brief Marketview daily → group Brief `-5561219238`; merge `ca1b367`, full 3.584) — `telegram test --channel news` tới đúng group ✅, Folder "VnStock" ✅; lượt tin giờ tới News Hourly Update ✅ (doctor 06:00: 8 mới · 2 gửi). Badge mới "Khoá trùng trong .env" ✅ 18 khoá (PICHU), full 3.592 tại `b9fd673`. **Tách Telegram: 2 bot → 2 group, gom 1 thư mục** (user chọn 05/10): bot MỚI + group "📰 Tin mỗi giờ" cho news-alert; bot HIỆN TẠI + group "📊 Brief & báo cáo" cho mọi thứ còn lại | 🖥️ DESKTOP (.env) + ○ app Telegram; laptop chỉ đổi `TELEGRAM_CHAT_ID` nếu có gửi brief từ laptop | Khi rảnh (trước 18:00 nếu muốn brief tối nay vào group) | merge + `run.py test` → @BotFather `/newbot` → tạo 2 group, thêm đúng bot, gõ `/start@<bot>` → `.env` thêm `TELEGRAM_NEWS_BOT_TOKEN` → `run.py telegram chats --channel news` + `run.py telegram chats` → `.env`: `TELEGRAM_NEWS_CHAT_ID=<id group tin>`, `TELEGRAM_CHAT_ID=<id group brief>` → `run.py telegram test` + `test --channel news` → Settings → Chat Folders → "VnStock" |
| ~~U11~~ | ✅ **CHỐT 05/10** — "theo khuyến nghị hết" (13 câu §8 + 5 cách §7.3); brief sáng chỉ đọc lại state, chạy tay | — | — | `docs/THIET-KE-BRIEF-3-KHUNG.md` |
| ~~U12~~ | ✅ **P0 XONG 05/10** — tham số giữ nguyên (vùng phẳng trên kho khớp Finhay), breadth tái dựng lệch 0.8 điểm % | — | — | kết quả: cuối §6 P0 `docs/THIET-KE-BRIEF-3-KHUNG.md` |
| ~~U13~~ | ✅ **XONG — doctor 10/10: bước `horizons` chạy trên 🖥️, 4 phiên live (gấp lại khớp 4/4); còn U14.** Bản gốc: **P1a brief 3 khung chạy bóng** (brief KHÔNG đổi). ✅ backfill XONG 05/10 trên 💻 laptop (120 phiên, state nằm trong kho ⇒ desktop KHÔNG cần chạy lại). CÒN: desktop merge code + chạy test FULL (pipeline đêm chạy FULL — test đỏ là mất brief, U65) TRƯỚC 18:00, không thì bước `horizons` chưa có trên máy chạy pipeline | 🖥️ DESKTOP | Trước 18:00 | `git fetch origin claude/magical-dirac-yu672i` → `git merge origin/claude/magical-dirac-yu672i` → `git log --oneline -1` (≥ `2625b9f`) → `python run.py test` (phải xanh) |
| ~~U14~~ | ✅ **XONG 13/10 ~23:30 (🖥️ DESKTOP): 6 phiên live 06·07·08·09·12·13/10 · `--replay` F1 gấp lại == published 6/6 · revision 0 · F2 điểm backfill == live 6/6 · doctor "Brief 3 khung (chạy bóng)" ok ⇒ ĐỦ 3 điều kiện máy kiểm để qua P1b** (còn: test vòng tròn 🔭 trên 5 ctx thật — Claude; duyệt 1 mẫu — user). Trạng thái 13/10: trung hạn GIẢM từ 02/10, ngắn hạn nhịp chỉnh −7/7, 🚨1, Stance GIẢM; rời GIẢM khi 2 tuần đóng > 1,802. Bản gốc: theo dõi 5 phiên chạy bóng rồi `--replay` | 🖥️ DESKTOP | — | — |
| ~~U15~~ | ✅ **CHỐT 06/10: 14 = B** — chỉ TĂNG % cổ phiếu khi trung hạn TĂNG; ĐI NGANG/GIẢM chỉ giữ hoặc giảm (§3.8 + test P1b đã sửa; code ở P1b) | — | — | — |
| ~~U16~~ | ✅ **TRẢ LỜI 06/10: câu 1 = b, câu 2 = có** — code xong, VÀO MAIN `bcaf013` (U75, `#35`, 💻 laptop full 3.764 xanh): 🖥️ DESKTOP `git pull` + `python run.py test` (đổi template + chuỗi guard ⇒ bắt buộc FULL, U65) TRƯỚC 18:00; sáng hôm sau ○ `/brief-review` soi mục Rủi ro. Tắt khẩn: `VNSTOCK_BRIEF_RISK_TODAY=0` trong `.env` 🖥️ (không đi qua Dropbox) | 🖥️ DESKTOP | Trước 18:00 | xem cột việc |
| ~~U17~~ | ✅ **ĐÓNG HẲN 10/10 (🖥️): `fundamentals-2026-10.parquet` 1.701 mã THẬT** — ảnh chụp tháng thật đầu tiên, không còn file giả (sổ kỳ 1.694 mã: 7 mã không có cả D/E lẫn Op.CF). Bản cũ: ✅ **XONG 06/10** (💻 laptop): cả 3 ảnh chụp 08·09·10 đều GIẢ (3 mã) ⇒ đã xoá, thư mục trống. Lịch sử cơ bản theo thời điểm CHƯA có tháng thật nào — 08/09 mất hẳn, ảnh thật đầu tiên = bước `fundamentals` T7 10/10. **06/10 ~22:00 🖥️ desktop: đúng như dự đoán, pipeline tối 06/10 chạy test CŨ (desktop còn `b9fd673`, chưa có `4ad92f7`) đẻ lại `fundamentals-2026-10` 3 mã GIẢ ⇒ đã pull `6a75221` (full 3.823 passed) rồi `--apply` lần 2, thư mục trống.** CÒN: sau T7 10/10 chạy lại lệnh dưới bảng — phải thấy `fundamentals-2026-10` ~nghìn mã **thật** (cùng lúc U19) | ○ một lần (kho) | Sáng 07/10 kiểm lại | lệnh ngay dưới bảng |
| ~~U18~~ | ✅ **ĐÃ MERGE 06/10 (main `6a75221`, laptop push)** — **Merge pha 2 câu 1 = b (bảng cực trị theo KỲ BCTC)** — đổi schema fundamentals + mục Rủi ro ⇒ bắt buộc test FULL (U65). Không gấp: lượt `fundamentals` đầu tiên là T7 10/10, trước đó code mới không in gì thêm | 💻 LAPTOP → 🖥️ DESKTOP | Trước T7 10/10 | `git fetch origin claude/vibrant-maxwell-4g4edj` → `git merge origin/claude/vibrant-maxwell-4g4edj` → `python run.py test` (xanh) → `git push origin main`; 🖥️ `git pull` + `python run.py test` |
| ~~U19~~ | ✅ **XONG 10/10 (🖥️): sổ MỐC 1.694 mã, 0 sự kiện; D/E theo QUÝ (Q2/2026 ×1.489), Op.CF theo NĂM (2025 ×1.492)** ⇒ dòng `- Kỳ BCTC mới` nửa D/E bắn mùa BCTC Q3 (~20/10 → giữa 11, phiên chiều T2 sau lượt T7), Op.CF sớm nhất 01/2027; giữ thiết kế (CLAUDE-NOTES U75 pha 2). Bản gốc: **Soi sổ kỳ BCTC sau lượt `fundamentals` T7 10/10** — phải thấy ~nghìn mã, 0 sự kiện (lần đầu = MỐC). Dán cho Claude để biết VCI trả kỳ NĂM hay QUÝ cho D/E (quyết nhịp bảng in lại) — chính là hai dòng `de:`/`ocf:` (phân bố kỳ), không cần lệnh khác. Lượt Weekend 09:00 T7, `fundamentals` đứng CUỐI (~25–30′) ⇒ chạy sau ~10:30; dòng đầu phải ghi `cập nhật 2026-10-10` (ngày cũ/"chưa có" = bước chưa xong hoặc lỗi ⇒ `Get-ScheduledTaskInfo 'VnStock Weekend Pipeline'`). Cùng lúc chạy lệnh U17 dưới bảng | ○ máy nào cũng được (kho) | Sau T7 10/10 | `python vnstock_fund_periods.py` |
| ~~U20~~ | ✅ **XONG 08/10** — đo connector MCP (U78): bộ cờ gọn `lean_ts` gọi được cả SSI/TCBS/Finhay ~$0,06/lượt; wrapper hiện nay không thấy MCP (an toàn) | — | — | — |
| U21 | **Theo dõi 5 phiên chạy bóng connector MCP** (U79 pha 1): ✅ main `1fd4f38` (full 3.895 passed), lượt tay 08/10 ok 7 mã $0,115/29s, GMD ra `bonus` đúng. Tự chạy từ tối 09/10 (CUỐI pipeline, sau brief). 5 phiên = 09·12·13·14·15/10 (10/10 là T7); Claude NHẮC 08:00 T6 16/10 (`trig_01BFndiDnYTBUZ5PsZFxNUVq`). Sáng hôm sau soi bản ghi — phải thấy mã đang giữ + lệnh mở, SHB `unlisted` ~750 tr, mã vừa thưởng cp ra `bonus`, chi phí ~$0,1–0,5/đêm. Sau 5 phiên dán cho Claude ⇒ pha 2 (brief đọc) | 🖥️ DESKTOP | 09–15/10 | `python run.py mcp-enrich --show` (lỗi/cụt: `python run.py mcp-enrich --force` chạy lại tay) |
| ~~U22~~ | ✅ **XONG 08/10 khuya** — main `f1ff466` (full 3.902 passed): footer in "GMD BUY @52 … đã quy đổi theo GDKHQ 07/10, mốc gốc @78" (neo lấy từ bản sao lưu rebase, lượt chấm tối 09/10 sẽ LƯU neo vào sổ) | — | — | — |
| ~~U23~~ | ✅ **XONG 10/10 20:24 (🖥️)** — updater `--force` nối 11/11 (LNC +37 bar, NET +5), doctor "Lệch cơ sở — không mã nào bị cách ly" ✅. ⚠️ GTGD còn kê HDB/SHS là ĐÚNG: badge đọc `market_overview.json` của screener 09/10, tự hết sau screener T2 12/10. **REBASE 10/10 18:12: 11/11 mã `--apply`, mã nào cũng "chuỗi đã liền · bộ dò MỨC sạch"** — AGR 1.0600 · ANT 1.2002 · BTP 1.0724 · CCS 1.1111 · GDA 1.0851 · HDB 1.3001 · LNC 1.0146 (đứng từ 13/08) · NET 1.1093 · PPS 1.0858 · SHS 1.0413 · SNZ 1.0599 (vách 02/10, 3 bar sau vách đã khớp nguồn). ANT: vách dò ra 12/05 chứ không phải 08/10 ⇒ giá lấy thẳng nguồn (đúng), riêng khối lượng chỉ nhân 1,2 cho bar trước 12/05 — lỗi có biên, mã nhỏ, để nguyên. **CÒN: updater nối bar — T7/CN phải `--force`** (cờ này chỉ bỏ kiểm tra cuối tuần, không ghi marker) → doctor. Bản gốc: **HDB GDKHQ 09/10 (thưởng 5% + cổ tức cp 25% ⇒ ×1/1,30)** — lệnh mở HDB BUY @27 (CÓ neo, chụp tối 07/10). Tối 09/10 cửa gác lệch cơ sở sẽ đưa HDB vào sổ cách ly (doctor ⚠️) ⇒ rebase như 13 mã ngày 07/10; sau đó footer in HDB ~@20.8 "đã quy đổi theo GDKHQ 09/10". Trước rebase footer ghi "⚠️ CHƯA quy đổi" là ĐÚNG. **Doctor 10/10: sổ cách ly 11 mã. Claude soi trước qua TCBS (10/10): 6 mã doctor in tên đều có GDKHQ THẬT 08–09/10, hệ số khớp** — HDB cp 25% + thưởng 5% = 1,30 (đo 1.2999×) · AGR cp 6% (1.0601×) · ANT cp 20% (1.2001×) · BTP tiền 500đ (1.0721×) · CCS tiền 700đ (1.1111×) · GDA tiền 1.000đ (1.0849×). SHS (đứng từ 07/10, thiếu ≈106 tỷ GTGD) = tiền 500đ GDKHQ 08/10, giá ~12.500 ⇒ ~1,04× — gần chắc nằm trong "+5 mã". Bản xem trước có mã/hệ số lạ ngoài danh sách này ⇒ dán cho Claude TRƯỚC `--apply`. Rebase KHÔNG nối bar ⇒ updater cho MỌI mã vừa rebase, không chỉ HDB (không chạy thì sync 18:00 T2 cũng tự nối) | 🖥️ DESKTOP | Sáng/tối 10/10 (sau pipeline 09/10) | `python scripts/rebase_ticker_history.py --from-drift-ledger --whole-series` (xem) → thêm `--apply` → `python vnstock_updater.py --tickers AGR ANT BTP CCS GDA HDB LNC NET PPS SHS SNZ --force` → `python run.py doctor` (Lệch cơ sở ✅, GTGD đủ mã lớn) |
| ~~U24~~ | ✅ **XONG 09/10 19:51** — 🖥️ `probe_assets.py --mcp`: FRED/Yahoo/SJC/VCB/vnstock_data/MCP Finhay+SSI sống; goldprice.org 403 + exchangerate.host hết VND (nấc chết trong pipeline, nấc sau gánh); stooq chết. Bảng nguồn đề xuất ở `docs/THIET-KE-DA-TAI-SAN.md` §4c — chờ user duyệt P1 | — | — | — |
| ~~U25~~ | ✅ **XONG 09/10 20:20** — 🖥️ `probe_nowcast.py`: USD rộng ước tính p90 ~0,3% (hiện kèm dải); Brent giao ngay KHÔNG hiện (p90 5,7%, chênh giao ngay−HĐTL +24,7%); WTI giao ngay chỉ ≤3 phiên; đường cong HĐTL Yahoo sống; OPEC 403 bỏ. Bảng nguồn `docs/THIET-KE-DA-TAI-SAN.md` §4c — chờ user duyệt P1 | — | — | — |
| U29 | **🖥️ 12/10 tối đo THẬT: `--check` native exe, mọi engine claude; `.env` MIN_SCORE=45; recheck 30 tin ⇒ thân bài 11 · tường phí 16; giữ 6/30. Claude vá 3 lỗi (recheck bỏ qua cửa tác động — CPI Ấn Độ báo ✓ mà thật không đi; thân bài cắt 3.500 không dấu ⇒ model chê "cụt"; recheck thiếu ngữ cảnh ĐÃ GỬI). ✅ merge + `--fast` 3.495 passed + recheck lần 2: giữ 6/30 (≈ 3 tin/ngày, trước ~15), ngưỡng 50 hay 60 chỉ khác 1 tin ⇒ GIỮ mặc định 60, KHÔNG sửa `.env`. Bước đọc kỹ CHẠY THẬT từ lượt giờ kế tiếp. User: "nhận hơi ít, ít nhất ~1 tin/giờ" ⇒ Claude thêm CHỈ TIÊU: thiếu thì bù tin đã đọc kỹ tốt nhất trên sàn đọc 40 (`➕ tin bù`). CÒN: merge → `--fast` → sau ~1 ngày `python run.py doctor` xem dòng tin mỗi giờ "24h gửi N" (mục tiêu ~24); thiếu ⇒ hạ `VNSTOCK_NEWS_ALERT_FLOOR_VALUE` (35) trong `.env`; 1–2 tuần sau pha C (👍/👎).** 12/10 các lượt recheck chạy trên 💻 LAPTOP (engine ladder, shim, Jina hỏng ⇒ 29/29 "chỉ tiêu đề") — LÀM LẠI trên 🖥️ DESKTOP: merge → `--check` (exe/shim/engine news_alert) → `Select-String '^VNSTOCK_NEWS_ALERT' .env` (MIN_SCORE?) → `--recheck-sent 48` (phải có "thân bài k/30").** Trước đó: recheck lần 2 lộ GỐC — máy chạy dùng shim `claude.cmd`, system prompt bị cắt ở dòng 1 (đã vá: đi qua file). Merge → `python vnstock_brief_pack.py --check` (dán: exe + shim?) → `--recheck-sent 48` lại.** Bản gốc: **Tin mỗi giờ — bước 2 ĐỌC KỸ (12/10, U87)**: tin đạt tác động được đọc thân bài, chấm giá trị đọc + điểm chính, chỉ gửi khi đạt cả hai. Merge rồi HIỆU CHỈNH: `--recheck-sent 48` in ✓ giữ / ✗ loại các tin đã nhận 2 ngày qua ⇒ dán cho Claude kèm cảm nhận (tin nào bạn thấy đáng). Ngưỡng `VNSTOCK_NEWS_ALERT_MIN_VALUE` (mặc định 60) chỉnh trong `.env`; tắt hẳn: `VNSTOCK_NEWS_ALERT_REVIEW=0` | 🖥️ DESKTOP (task tin chỉ chạy ở desktop) | Khi tiện | `git fetch origin claude/vibrant-maxwell-4g4edj && git merge origin/claude/vibrant-maxwell-4g4edj` → `python run.py test --fast` → `python run.py news-alert --recheck-sent 48` |
| ~~U28~~ | ✅ **XONG 12/10 21:28 (🖥️ DESKTOP): merge `551c198` → test FULL 4.083 passed / 235s → `run.py allocation` band B4 = data B3 + tilt +1 (1 báo cáo, CP −1,00); điểm −0,595, hysteresis chờ đổi data sang B4 (1/2 phiên) — B4 là band TRẦN nên xác nhận xong vẫn B4. Brief đêm 12/10 có thể đã chạy code cũ (tilt 0) — một đêm, không phải chữa.** Trước đó 💻 LAPTOP làm trước, desktop chưa có code. Bản 💻: test FULL 4.049 passed / 263s; `--consensus` 1 báo cáo, CP −1, tilt +1, "⤳ bỏ … Q3/2026"; `run.py allocation` band B4 (data B3 + tilt +1): CP 15 · TP 25 · TG 40 · Vàng 12 · USD 8.** Bản gốc: **Merge luật "quý mới thay quý cũ" (12/10)** — đụng `vnstock_brief.py` (collect_context) ⇒ test FULL trước pipeline (U65). Sau đó `--consensus` phải ra 1 báo cáo, CP −1, "tilt +1" + dòng "⤳ bỏ … Q3/2026 — cùng nguồn đã có Q4/2026" | 🖥️ DESKTOP | Trước 18:00 hôm nay, hoặc sau khi pipeline tối nay xong | `git fetch origin claude/vibrant-maxwell-4g4edj && git merge origin/claude/vibrant-maxwell-4g4edj` → `python run.py test` → `python vnstock_report_digest.py --consensus` → `python run.py allocation` |
| ~~U27~~ | ✅ **XONG 10/10 tối — 🖥️ user xem tab, 4 mục vẽ đủ, không mục nào lỗi; Claude vá 2 lỗi hiển thị: nhãn 🪙 thành ô vuông trên Windows 10 ⇒ tab đổi 💱 (brief giữ 🪙), bảng đối chiếu in "—" thay 0/None khi chưa có ngày chung.** Bản gốc: **⏰ USER HẸN LÀM SAU (10/10) — P2–P5 đa tài sản: merge + kiểm trên dữ liệu thật.** **10/10 tối 🖥️: `--fast` 3.440 passed + test FULL 4.032 passed / 253s ⇒ (1)–(4) XONG, pipeline T2 qua được bước test; CHỈ CÒN (5) dashboard.** 🖥️ 10/10: (2)(3)(4) ĐẠT — 12/12 nguồn, 20 cặp độ nhạy (1 có: PNJ +1,57%/1% nhẫn SJC), mục 🪙 4 dòng, cảnh báo im; `--fast` 1 đỏ do TEST đọc đồng hồ thật (sửa `96d8755`) ⇒ merge lại + chạy lại (1); còn (5) dashboard. (1) `--fast` xanh. (2) `run.py assets` (lượt Python + tính độ nhạy P4) → `python vnstock_assets_links.py --show`. (3) Xem trước mục 🪙 sẽ vào brief: `python vnstock_assets_brief.py`. (4) Thử cảnh báo không gửi: `python vnstock_assets_alerts.py --dry-run`. (5) `run.py dashboard` → tab "🪙 Hàng hoá & Tiền tệ": 4 thẻ Vàng · Dầu · USD · 🔗 Liên kết + expander "Đối chiếu nguồn". Báo Claude chỗ khó đọc/số lạ. Sau merge: brief tối có mục 🪙 (tắt: `VNSTOCK_BRIEF_ASSETS=0`), cảnh báo biến động vào group tin (tắt: `VNSTOCK_ASSETS_ALERTS=0`), đối chiếu MCP cần ~5 phiên mới "đạt" | 🖥️ DESKTOP (merge trên máy chạy task; xem tab ○) | khi tiện | `git fetch origin claude/vibrant-maxwell-4g4edj && git merge origin/claude/vibrant-maxwell-4g4edj` → `python run.py test --fast` → `python run.py assets` → `python vnstock_assets_brief.py` → `python vnstock_assets_alerts.py --dry-run` → `python run.py dashboard` |
| ~~U26~~ | ✅ **XONG 10/10 01:37 — P1 kho đa tài sản chạy thật** (4 vòng): 22/22 chuỗi trong ngày, MCP ok, SJC miếng từ 2015, đường cong Brent/WTI, USD rộng ước tính, tỷ giá trung tâm ĐÚNG ngày (59/61); doctor ✅. Chi tiết `docs/THIET-KE-DA-TAI-SAN.md` §9b–§9c | — | — | — |

Lệnh U17 (PowerShell ở `C:\vnstock`, venv đã kích hoạt; xoá CHỈ file < 50 mã có đủ AAA/BBB/CCC — thử 06/10 trên bản sao):
```powershell
@'
import pandas as pd, pathlib, sys
d = pathlib.Path("data_warehouse/_meta/fundamentals_history")
for f in sorted(d.glob("fundamentals-*.parquet")):
    t = set(pd.read_parquet(f, columns=["ticker"])["ticker"])
    fake = len(t) < 50 and {"AAA", "BBB", "CCC"} <= t
    print(f.name, len(t), "mã", "GIẢ" if fake else "thật")
    if fake and "--apply" in sys.argv:
        f.unlink(); print("  -> đã xoá")
'@ | Set-Content $env:TEMP\u17.py -Encoding utf8
python $env:TEMP\u17.py            # chỉ in
python $env:TEMP\u17.py --apply    # xoá file GIẢ
```

**LLM báo cáo vĩ mô (user hỏi 04/10):** digest báo cáo (`vnstock_report_digest.digest_call(step="digest")`, nút 🧠 tab Báo cáo / `python vnstock_report_digest.py --refresh`) ĐÃ đi Claude Code nấc đầu từ 30/09 (#26) khi `VNSTOCK_LLM_ENGINE=claude` (🖥️ desktop có; 💻 laptop thì tuỳ `.env`) — digest cũ trước 30/09 xem "via …" ở tab Báo cáo, chấm lại: `--refresh --redigest`. Brief PHÂN BỔ (nút 📝) trước đây chạy agent ladder (Gemini…) vì agent Claude Code tắt trong config — nay `_allocation_claude_lead` cho Claude Code làm lead khi engine bước brief = claude (ladder vẫn chạy kèm, lỗi CLI vẫn có bản). Báo cáo lãi suất tuần: KHÔNG dùng LLM.

**Việc của CLAUDE — chờ user gọi** (nói "làm #…" là chạy)

| # | Việc | Điều kiện |
|---|---|---|
| #32 | **Gửi im lặng ban đêm** 23:00–06:00 (trừ lô có tin 5/5) — thiết kế ở bảng cuối file | User gọi |
| ~~#33~~ | ✅ **XONG 04/10** — gỡ Yahoo Finance `rssindex` khỏi `_FEEDS` (11 feed còn lại), test ghim không thêm lại | — |
| — | Guard deterministic "cùng SỰ KIỆN đã gửi" cho bài KHÁC tiêu đề (hiện chỉ có luật prompt + guard tiêu đề gần trùng 0,85) | Khi U5 có mẫu |
| — | Trần RIÊNG cho nguồn Bluesky (hiện chung 6 bài/lượt, 18 lượt bắt bù) | Khi `--diag --sources bsky` thường > 6 bài mới/giờ |
| — | Đảo thứ tự luật `bsky_eval.verdict` (xét lạc đề TRƯỚC khi cho ⭐) | Chỉ khi tự động hoá việc chọn ⭐ — hiện Claude đọc bảng rồi mới chốt |


User hỏi 02/10: dùng Claude Code/Cowork kéo tin kinh tế-tài chính về Telegram
mỗi giờ được không. Ba đường đã cân (U67): **A** Task Scheduler + `run.py
news-alert` (CHỌN) · B Routine cloud (loại — đo lại 02/10 cloud vẫn 403
`api.telegram.org` + mọi feed, kho không lên cloud, mỗi lượt là một phiên Claude
Code) · C Cowork scheduled task (cùng ràng buộc máy mở như A mà kém tất định).

**Đường chạy** (`vnstock_news_alert.py`): registry `SOURCES` (11 feed RSS — Yahoo gỡ 04/10, #33 — lấy
thẳng từ `vnstock_news_feeds._FEEDS` — thêm feed ở đó là bước news lẫn cảnh báo
cùng thấy; adapter tin theo mã qua vnstock bật bằng
`VNSTOCK_NEWS_ALERT_TICKERS=VCB,HPG`; nguồn mới = một `Source(key, name, fetch,
kind, relevant)` hoặc `register_source`) → `normalize_item` → lọc liên quan từng
nguồn → tin đăng trong **3h** (`_published_at` mới thêm vào `parse_feed`) →
`deduplicate_news` + sổ `_meta/news_alert_seen.json` (7 ngày, trong kho ⇒
Dropbox lo chống trùng hai máy) → **Claude Code chấm 0–100 cả lô MỘT call** (06/10, U76 — trước đó 1–5)
`--json-schema` (engine `VNSTOCK_NEWS_ALERT_ENGINE` > `VNSTOCK_LLM_ENGINE`; hỏng
⇒ ladder free từng tin + mức độ từ từ khoá; không provider ⇒ KHÔNG gửi tin thô)
→ **≥ 75/100** gửi (trước 06/10: ≥ 3/5), ≤ 8 tin/lượt, dư để lượt sau không chấm lại → marker
`_meta/news_alert_status.json{machine, error, error_streak}` → badge doctor
**"Cảnh báo tin mỗi giờ"** (⬜ chưa chạy · ⚠️ lượt lỗi / >3h không lượt trong
khung giờ · ❌ lỗi ≥3 lượt liền). Không tin mới ⇒ im lặng, không gọi LLM. Không
đụng `market_news_cache.json`. Kill-switch `VNSTOCK_NEWS_ALERT=0` (doctor réo).
Nút vặn: `VNSTOCK_NEWS_ALERT_{HOURS=0-23, DAYS=1-7 (24/7 từ 04/10), MIN_SCORE=75 (0–100; desktop `.env` =65 từ 07/10), WINDOW_H=3,
MAX_SEND=8, MAX_SCORE=30, SOURCES, CLI_MODEL, CLI_TIMEOUT_S}`. Log:
`Select-String '\[news-alert\]' run_daily.log` (main() tee mọi lệnh).
**Model chấm: đặt `VNSTOCK_NEWS_ALERT_CLI_MODEL=claude-sonnet-5-5` trong `.env`
desktop** — A/B 04/10: Sonnet 13s/$0,04 vs Opus 29s/$0,11 mỗi lượt, điểm lệch
±1 ở 2/7 tin chung (U68). Không đặt ⇒ ăn Opus mặc định của CLI (~16 lượt/ngày,
trừ chung hạn mức gói Claude với phiên code).

> 💤 **Để dành (#32):** gửi IM LẶNG ban đêm 23:00–06:00 (trừ tin 5/5) — user 04/10 hẹn làm sau; thiết kế ở bảng việc của Claude.

**🖥️ DESKTOP — 2 bước (tài khoản chạy task `admin`, venv đã kích hoạt):**
1. Merge code: `git fetch origin claude/magical-dirac-yu672i && git merge
   origin/claude/magical-dirac-yu672i` rồi `python run.py test --fast`
   (whitelist có `tests/test_news_alert.py`, +71; sandbox thiếu `vnstock` nên chỉ
   đo được 2.748 passed, 33 fail đều là ModuleNotFoundError — U67 (d)). Thử tay
   TRƯỚC khi đăng ký:
   `python run.py news-alert --diag` (từng nguồn: thô/lọc/3h/mới nhất/giây — ❌ ⇒
   sửa URL hoặc `enabled: False` trong `_ALERT_FEEDS`, dán kết quả cho Claude),
   `python run.py news-alert --dry-run --force` (in tin sẽ gửi, không gửi, không
   ghi sổ; `--force` bỏ cửa khung giờ) rồi `python run.py news-alert --force` một
   lần để nhận tin thật trên Telegram. Lượt đầu chỉ xét tin 3h qua nên không dội.
2. Đăng ký task thứ ba: Run as Administrator **trong shell đã kích hoạt venv**
   `.\scripts\setup_scheduled_tasks.ps1` (script tự thay 2 task cũ, thêm
   `VnStock News Alert` mỗi giờ 24/7 kể cả CN (từ 04/10; bản 02/10 là 07–22h T2–T7), trần 15′;
   đổi khung: `-NewsAlertStart 08:00 -NewsAlertEnd 20:00 -NewsAlertDays Monday,Friday` +
   `VNSTOCK_NEWS_ALERT_HOURS/DAYS` trong `.env` cho khớp; không muốn: `-NoNewsAlert`).
   Kiểm: `Get-ScheduledTask -TaskName 'VnStock *'` phải ra **3 task**. 💻 LAPTOP
   KHÔNG chạy script này (gửi đôi tới khi Dropbox sync sổ).

**User chốt 02/10 sáng:** chỉ tin THỊ TRƯỜNG / VĨ MÔ quan trọng; adapter tin theo
mã (nguồn 2) ĐỂ TẮT — không đặt `VNSTOCK_NEWS_ALERT_TICKERS`. Prompt chấm đổi theo:
tin riêng một doanh nghiệp (kể cả VN30) mặc định mức 2, chỉ lên 4 khi đổi kỳ vọng
cả ngành/thị trường (test ghim `test_score_prompt_is_macro_first_company_news_capped`).
Khử trùng chéo nguồn 1↔2 vì thế KHÔNG cần — hai nguồn không trùng bài (nguồn 2 là
bài Vietstock gắn mã, nguồn 1 không có feed Vietstock), chỉ có thể trùng sự kiện.

**Mở rộng 02/10 trưa (U68) — báo nước ngoài + mạng xã hội, user hỏi "lấy tin
báo nước ngoài / phân tích từ X được không":**
- **Cửa sổ bắt bù qua đêm (#32):** lượt 07:00 tự nới cửa sổ tới `covered_until`
  của lượt trước + 1h (trần 36h, `VNSTOCK_NEWS_ALERT_MAX_CATCHUP_H`) — tin Fed 01:00
  VN không rơi mất; lô chấm nở theo (tối đa ×2 trần 30, ≤ 6×3 tin/nguồn).
- **20 nguồn nước ngoài RIÊNG cho cảnh báo** (`_ALERT_FEEDS`, không vào `_FEEDS` ⇒
  brief không đổi): Bloomberg Markets/Economics · WSJ Markets/World (host MỚI
  `feeds.content.dowjones.io` — host cũ `feeds.a.dj.com` ĐÓNG BĂNG 01/2025 dù vẫn
  200) · FT Markets · MarketWatch Bulletins · CNBC World/Asia · investingLive
  (ForexLive) · OilPrice · Nikkei Asia (lọc `_relevant_en`, từ khoá có BIÊN TỪ);
  Fed monetary / BLS / BEA (chính thức, không lọc, prompt chấm ≥4 cho dữ liệu);
  6 Google News `when:2d`: `site:reuters.com`, Fed, Vietnam macro + VN-Index/FTSE
  Russell, Oil, China, Treasuries/USD. CNBC/MarketWatch/Yahoo trong `_FEEDS` nay
  cũng lọc `_relevant_en`. Mỗi nguồn ≤ 6 tin/lô, fetch có tường 45s
  (`VNSTOCK_NEWS_ALERT_FETCH_BUDGET_S`). **URL là ứng viên — sandbox không fetch
  được**: `python run.py news-alert --diag` in thô/lọc/3h/mới nhất/giây từng
  nguồn, ❌ thì sửa hoặc `enabled: False`.
- **Bluesky (đường chính cho "phân tích chuyên gia", miễn phí, sạch ToS):** danh
  sách gợi ý **140 tài khoản / 6 mảng, nhóm ⭐ xuất phát 24 — ✅ List ĐÃ TẠO 04/10 (24/24, URL trong `.env` desktop, `--diag` ✅)** (`--check` 04/10 bỏ 6 tài khoản ngừng đăng, 3 hãng tin thành ⛔) đã khảo sát 02/10 ở
  `docs/bluesky-macro-list.md` (mỗi handle kèm URL bằng chứng + độ tin cậy; bẫy tài
  khoản giả ghi ở ghi chú từng mảng). **Không cần thêm tay**: tạo App Password
  (Bluesky → Settings → Privacy and security → App passwords), rồi 🖥️ DESKTOP
  `python scripts/bsky_make_list.py --check` (xác minh handle, không đăng nhập) →
  `python scripts/bsky_make_list.py --write-env` (tạo List, thêm nhóm ⭐, ghi `.env`;
  chạy lại an toàn, chỉ thêm người chưa có; `--all` = cả bảng trừ độ tin cậy thấp và ⛔). Muốn đọc thử cả bảng để chọn người: `--browse` tạo List RIÊNG "Vĩ mô — đọc thử (đầy đủ)" (86 người sau khi `--check --browse` 04/10 ⛔ 45 tài khoản giả/rỗng/ngừng đăng/báo lớn — ✅ ĐÃ TẠO 04/10, 86/86, user Pin to home; **✅ ĐÃ CHẤM 04/10** (`bsky_eval.py`, 541 bài, ~$0,8): ⭐ +8/−8 (vẫn 24), List đọc thử ⛔ 17 (còn 69) — chi tiết đầu `docs/bluesky-macro-list.md`. **✅ ÁP 04/10 trên 🖥️ desktop:** List cảnh báo +8/−8 (24), List đọc thử −17 (69), 0 lỗi; `.env` không đổi (cùng URL List — lượt giờ kế tiếp tự đọc danh sách mới). Chấm lại sau FOMC cuối tháng 10 (tuần mẫu không có họp Fed), `johnauthers` tên trống đã xác minh tay là THẬT 04/10), không đụng `.env` (gộp vào List cảnh báo thì suất 6 bài/lượt rơi vào người đăng nhiều nhất).
  Hoặc tay: tạo List trong app, thêm nhóm ⭐, rồi `.env`:
  `VNSTOCK_NEWS_ALERT_BSKY_LIST=https://bsky.app/profile/<handle>/lists/<rkey>`
  (hoặc `VNSTOCK_NEWS_ALERT_BSKY_HANDLES=a.bsky.social,b.bsky.social`). Một call
  `getListFeed`/giờ, ≤3 bài/người, bỏ bài <60 ký tự; prompt chấm bình luận theo
  giá trị phân tích, tối đa 4.
- **X (chỉ khi muốn, có key):** `VNSTOCK_NEWS_ALERT_X_HANDLES=setser,brentdonnelly`
  + MỘT trong hai: `TWITTERAPI_IO_KEY` (twitterapi.io, $0,15/1.000 tweet ≈ $1–5/tháng,
  VÙNG XÁM ToS — rủi ro ở nhà cung cấp) hoặc `X_BEARER_TOKEN` (X API trả theo lượt
  đọc $0,005/post từ 06/02/2026, sạch ToS, ≈ $10–15/tháng cho ≤10 tài khoản;
  `since_id` lưu `_meta/news_alert_x_state.json` để không trả tiền hai lần).
  Ép provider: `VNSTOCK_NEWS_ALERT_X_PROVIDER=twitterapi|official`. Một call tìm
  kiếm `from:a OR from:b` mỗi giờ. KHÔNG dùng Nitter/RSSHub/Grok x_search (lý do U68).

**Đo thật 02/10 tối (🖥️ desktop):** `--fast` 2.862 passed; `--diag` 30/32 nguồn ✅. ForexLive + BLS ❌ ⇒ tắt (BLS thay bằng Google News "GN US data"); Báo Chính phủ + Nikkei không đọc được ngày ⇒ vá bộ đọc ngày + lấy giờ thấy lần đầu (U68). Thử URL feed mới: `python run.py news-alert --diag-url <url>`.

**Phép đo sau 1 ngày:** `python run.py doctor` badge "Cảnh báo tin mỗi giờ" ✅
kèm `N gửi · engine claude`; `python vnstock_llm_ledger.py --show` dòng
`ClaudeCode` ~10–15 call/ngày; Telegram ≤ ~8 tin/giờ. Desktop đang
`VNSTOCK_NEWS_ALERT_MIN_SCORE=65` (07/10); nhiễu quá ⇒ `=70`, im quá ⇒ `=60` (thang 0–100 từ 06/10; số 1–5 cũ tự ×20; KHÔNG sửa prompt — U76). Muốn nguồn mới: một dòng
`_FEEDS` (RSS) hoặc một `Source` + `register_source` (API/scraper).

---

# 🔔 MÁY TỰ NHẮC — không phải việc gõ tay

Chạy `python run.py doctor` và chỉ **nhìn badge**. Vàng ở đây thường là dấu
hiệu guard đang LÀM VIỆC, không phải hỏng.

| Badge | Khi nào gọi Claude |
|---|---|
| **Sổ theo dõi nghi ngờ brief** | ⚠️ ĐỦ mẫu 29/09 (Op.CF/vốn hoá KBC·PVC ×9) — **đã quyết 29/09: số THẬT** (BCTC Finhay: KBC OCF TTM −16.510 tỷ, PVC −462 tỷ; ngưỡng 0,5× vốn hoá bắt đúng BĐS/vốn hoá nhỏ chứ không bắt lỗi đơn vị) ⇒ 🖥️ desktop xoá `data_warehouse\_meta\brief_watch.json` để đếm lại; nếu lại đủ mẫu cùng mã ⇒ nâng `OCF_SCALE_NOTE` hoặc bỏ phép đo này (việc của Claude, nói "làm đi"). Câu dòng tiền ngoại ngược data chưa lần nào ghi. |
| **Hiệu suất auto-heal** | `⚠️` = 0 lành dù đủ mẫu ⇒ quyết hạ trần `VNSTOCK_AUTOHEAL_BUDGET_S=120` hay tắt hẳn |
| **Lệch cơ sở — mã bị cách ly** | **29/09 21:14 chữa 44/45** (`--from-drift-ledger --whole-series --apply`, VCI khoẻ; VN30 TCX 1,2× · PVS 1,2× · VPB 1,2603× · GAS vách 21/09 đã liền; SZL lệch đều 1,7889× lấy nguyên nguồn; CMP kho đứng từ 01/12/2025 — đuổi kịp ở sync kế; XHC hệ số đo trên 1 bar, chỉ 5 bar cũ nhân hệ số). **FPT chữa 22:39** bằng `--ticker FPT --break-date 2026-05-28 --apply`: `--whole-series` từ chối ĐÚNG vì hai đợt quyền trong một năm (Finhay: cổ tức tiền 1.000đ GDKHQ 28/05/2026 ⇒ bậc 1,0137; cổ phiếu thưởng 10:1 GDKHQ 21/09/2026 ⇒ 1,10 trọn chuỗi; 1,10 × 1,0138 = 1,1152 khớp trung vị). Chạy thử đạt cả ba điều kiện: probe tại vách 1,0138× (20 bar trước · 22 sau), `nguồn phủ từ 2006-12-13` (4.931 bar), **4.924 bar lấy thẳng nguồn · 0 nhân hệ số** — `last_divergent_day` thấy bar lệch cuối 18/09 nên kéo mốc cắt tới 19/09, một lượt xử cả hai bậc. Khối lượng giữ nguyên (nguồn/kho 1,0000×, cổ tức tiền không đổi số CP). 21 file nguyên tử, sao lưu `_meta/backup_rebase/FPT_20260929-223915`. Tool KHÔNG nối bar mới ⇒ `python vnstock_updater.py --tickers FPT` (không `--skip-if-done`, không đụng marker) nối 7 bar 19→29/09; `--explain` sau đó: 4.931 bar, đứng 0 ngày, 1,0000×/spread 1,0000, SẠCH. Chi tiết U59. ⚠️ Bẫy PowerShell: output qua ống `\|` phải đặt `$env:PYTHONUTF8='1'` + `[Console]::OutputEncoding=UTF8`, không thì Python chết im ở dòng đầu (UnicodeEncodeError vào ống, màn hình trống). | Có mã mới ⇒ `python scripts\rebase_ticker_history.py --from-drift-ledger --whole-series` (chạy thử) rồi thêm `--apply`. Mã bị từ chối ⇒ `--ticker <MÃ> --explain` |
| **Nới OHLC (bar tự mâu thuẫn)** | Nới sát trần 20% ⇒ soi lại bar đó |
| **Rổ VN30** | `⚠️ rổ thật đã đổi` ⇒ dán dòng badge cho Claude |
| **Phát tối — đã tới kho này chưa** | ⚠️ `CHƯA tới kho này` ⇒ ⇄ CẢ HAI kiểm icon Dropbox ở khay TRƯỚC, rồi 🖥️ DESKTOP `Get-ScheduledTaskInfo -TaskName 'VnStock Daily Pipeline'` + đuôi `run_daily.log`. ⚠️ `brief chiều CHƯA` (chỉ hiện từ sáng hôm sau) ⇒ 🖥️ DESKTOP soi `[brief]` trong log; gửi tay ○ MỘT LẦN `python run.py telegram close`. Badge do pipeline tự ghi (bước 13) luôn chụp TRƯỚC brief ⇒ ghi "đang tới … xét lại từ sáng mai" là bình thường; muốn thấy "đã đẩy" thì chạy `python run.py doctor` tay (trong giờ pipeline chạy thì `python vnstock_doctor.py --no-save` để không đè badge). Caption badge nay ghi MÁY nào khám. |
| **Cảnh báo tin mỗi giờ (news-alert)** | ⬜ = task chưa đăng ký (mục 9). ⚠️ `>3h không có lượt mới` (24/7 từ 04/10 — máy tắt/ngủ cũng réo) ⇒ 🖥️ DESKTOP `Get-ScheduledTaskInfo -TaskName 'VnStock News Alert'` (máy tắt? task tắt? Dropbox tắt?). ⚠️ `mọi nguồn đều rỗng` ⇒ mạng/feed: `python vnstock_news_feeds.py --diag`. ⚠️ Telegram/Claude lỗi ⇒ `run.py telegram test` / `vnstock_brief_pack.py --check`. ❌ lỗi ≥3 lượt liền ⇒ dán dòng badge cho Claude. Caption ghi MÁY nào chạy lượt. |
---

# 🟠 VIỆC CỦA CLAUDE — nói "làm đi" là chạy

| # | Việc | Trạng thái |
|---|---|---|
| ~~1~~ | **Pivot THẬT cho mốc watchlist** | ✅ **XONG 26/08** — `ticker_sr_levels` (pivot 60 phiên, bỏ 2 bar cuối, có 3 sàn nhiễu). Thiếu vế nào thì NÓI là thiếu, không bịa. *(Recon lật kế hoạch: `_ticker_pivots` là hàm SAI — trả chuỗi, làm tròn 1,2%, không sàn nào.)* |
| ~~2~~ | **`screener` 1.318s** | ✅ **XONG 26/08** — nó quét kho **14 lần y hệt nhau** (14 preset, filter chỉ áp SAU khi đã đọc + tính). Nhớ chỉ báo ⇒ 14 lượt → 1. |
| ~~3~~ | **`fix-units` 316s** | ✅ **XONG 26/08** — lọc bằng **thống kê footer parquet** (tương đương chứng minh được, không thêm state), + chỉ giải nén `time`/`close`. |
| ~~1~~ | **Vòng lặp Net BS** | ✅ **XONG 26/08** — song song có nhịp (8 luồng, tổng tốc độ chặn ở 8 req/s < quota 10). Kỳ vọng ~650s → ~125s. |
| ~~5~~ | **`--whole-series` — chữa lớp lệch ĐỒNG ĐỀU** | ✅ **XONG 26/08** — U42 mới chỉ làm công cụ *từ chối trung thực*; nay có đường chữa thật. Cửa vào KHÔNG phải `_probe` (nó luôn phán `aligned` vì trước = sau) mà là `uniform_offset_report`, chặt hơn: tỉ lệ phải **ổn định**. Thêm bước tự kiểm thứ 3 đo MỨC — hai bước cũ đều đo đạo hàm nên mù đúng lớp lỗi này. Xem U43 · việc user: **#5** |
| ~~4~~ | **Đường CafeF `cash-dividends`** | ✅ **XONG 26/08** — soi ra chuyện lớn hơn: cái nó nuôi (`load_recent_exdiv`, bộ chặn cờ "phân phối" giả) **chạy chay từ 19/08**, im lặng. Nối sang sổ đăng ký → badge xác nhận `registry trả 1 mã` → **xoá hẳn** cả đường ghi lẫn đường đọc. Xem U36 |

| ~~6~~ | **Impact tin bị cắt CỤT** | ✅ **XONG 09/09** — `chat_complete_ex`/`anthropic_complete_ex` (`vnstock_sentiment`) đọc `finish_reason`/`stop_reason`; bị cắt ⇒ gọi lại ĐÚNG nấc đó **một lần** với trần ×3, trả cờ `truncated`. `analyze_item` gặp cờ ⇒ trả `('','')` = **không cache**, lượt refresh sau chấm lại. Bản cũ `chat_complete`/`anthropic_complete` là wrapper, chữ ký không đổi. Xem U55 |
| ~~7~~ | **`term_spread` không có vùng chết** | ✅ **XONG 09/09** — `_GAUGE_NOISE_BAND = 0.10` dùng chung `term_spread` + `intl_spread`: âm dưới 10 bp ⇒ nhãn "mỏng — sát 0 (… chưa tính ÂM)", `dir=0`; **−0.10 vẫn là ÂM** (data 03/07 giữ nguyên). Với data close 08/09, sub-score `term` của band phân bổ về 0 thay vì −0.5 (điểm −0.12 → −0.07). |
| ~~8~~ | **Header prompt lọt ra brief** | ✅ **XONG 09/09** — guard `enforce_no_header_scaffold` (`_guards_text`, nối sau `enforce_no_instruction_leak`): cắt "(N dòng/câu)" / "(… optional)" ở CUỐI dòng header (`##`/emoji mục/nhãn đậm); câu nội dung có ngoặc để yên. |
| ~~9~~ | **"Sự kiện sắp tới" brief CLOSE tính cả hôm nay** | ✅ **XONG 09/09** — `_upcoming_window_start(brief_type, data_date)`: brief chiều mở cửa sổ từ **ngày kế tiếp** phiên đã đóng; brief sáng giữ hôm nay. Có lưới nối dây (`test_collect_context_wires_the_window_start_into_load_upcoming`). |
| ~~10~~ | **`pp` khi 2 số lẻ, khi 3** | ✅ **XONG 09/09** — chốt **3 số lẻ** (không phải 2 như ghi hôm qua): ngưỡng lead/lag 0.05pp nằm ở số lẻ thứ 2, in 2 số lẻ thì "+0.05pp < 0.05" tự đá nhau. Đổi đúng một chỗ: header khối ngành `vnstock_brief.py` `:+.2f` → `:+.3f`. |

| ~~11~~ | **Doctor: "phát tối chưa tới kho này" là một badge riêng** | ✅ **XONG 16/09** — `check_pipeline_reach` (hàm thuần `pipeline_reach_verdict`, `now` cắm được; `vnstock_doctor.py`) đọc `pipeline_status.json[updater]` + `brief_push.json`. Ba luật rút từ vòng phản biện 3 góc nhìn: (1) sync so **phiên PHỦ** (`covered_session`; marker cũ suy từ giờ chạy với mốc 15:05), không so ngày lịch; (2) **cùng đêm không bao giờ kết luận "brief chưa"** — doctor bước 13 luôn trước brief bước 14, kết luận đó ghi vào `doctor_status.json` là sai suốt 24h ở CẢ HAI máy; brief chỉ xét từ sáng hôm sau, cửa sổ 150′ cho chạy bù ngày khác; (3) hạn phát tối **23:00** (máy bật muộn xong tới 23:15), sáng hôm sau verdict không đổi. ⚠️ "CHƯA tới kho này" nói cả hai nguyên nhân (pipeline không chạy / Dropbox tắt sync) + hedge máy bật muộn, nghỉ lễ, chạy bù T7 code cũ. Cờ `VNSTOCK_PIPELINE_BRIEF=0` là theo MÁY (.env không đồng bộ) ⇒ `cmd_brief` ghi `skipped` vào marker chung để máy kia không réo giả. `doctor_status.json` + caption sidebar có `machine`. Test: `tests/test_doctor.py` (+21, có parity `_session_for` ↔ `run._close_session_date`, `_BRIEF_OFF` ↔ `_OFF_VALUES`). |
| ~~14~~ | **Đường chạy bù (StartWhenAvailable): marker so NGÀY LỊCH** | ✅ **XONG 16/09** — hai lỗ hổng: (1) máy tắt 18:00 T2, bật 08:20 T3 ⇒ sync bù lấy bar tới T2 nhưng đóng dấu ngày T3 ⇒ task 18:00 T3 "✓ đã chạy hôm nay" bỏ sync, bar T3 chờ tới T4, brief chiều T3 dựng trên bar T2; (2) chạy bù T7 ⇒ updater bỏ qua cuối tuần (không `--force`) mà brief T6 vẫn đẩy (luật 15/08) trên bar T5, bar T6 chờ tới T2. Vá: `vnstock_rollup.session_covered_at(now)` (trước 15:05 = phiên trước; T7/CN = T6; mốc PHẢI KHỚP `vnstock_brief.SESSION_CLOSE_CUTOFF`, có test canh), marker updater/rollup ghi `covered_session`, `is_already_done_today(job, now)` so trường đó (`marker_covered_session` đọc được marker cũ qua `last_run_at`); rollup mặc định cuộn phiên PHỦ (chạy bù sáng cuộn bar 1m hôm qua, T7 cuộn T6); `run.py sync` thêm `--force` cho updater T7/CN (chỉ tắt `skip_weekends`, không gì khác). Test: `test_pipeline_status_gate.py` (+6, hai timeline đều fail trước/pass sau), `test_run_pipeline.py` (+2). **Phép đo: lần chạy bù kế tiếp** — 🖥️ DESKTOP dán `run_daily.log` đoạn `[run.py] $ ... vnstock_updater.py` (T7/CN phải có `--force`), dòng `✓ Updater đã phủ phiên ...` nếu bị bỏ qua, và `_meta/pipeline_status.json` (trường `covered_session` phải là phiên TRƯỚC khi chạy sáng). |

| ~~12~~ | **Marker updater câm đêm fallback** | ✅ **XONG 15/09** — `updater_status_update(stats, today, now, machine)` (hàm thuần, `vnstock_updater.py`): lỗi = 0 ⇒ `success` như cũ; lỗi > 0 ⇒ `last_result: "partial"` + `last_partial_date` + `errors` + `fallback` + `tickers_updated`, **không đụng `last_success_date`** ⇒ `is_already_done_today` vẫn không coi lượt hụt là xong. Console in `partial: N lỗi · F mã qua KBS`. Test: `test_pipeline_status_gate.py` (+2). |
| ~~13~~ | **Tỉa ladder LLM — 29/66 call lỗi đêm 14/09, brief 754s** | ✅ **XONG 15/09** — hai lưới: (1) **cầu dao tài khoản** `vnstock_llm_ledger.provider_blocked_today(provider)`: hôm nay có lỗi 401/402/403 và CHƯA call nào OK ⇒ brief agent (base/Cerebras/OpenRouter), sentiment `_call_provider` + `chat_complete_ex`, digest `_call_free` đều BỎ nấc đó trong ngày (Cerebras 402 hết tốn 4 call/đêm); 429/5xx/timeout KHÔNG chặn (Gemini dính 429 sáng vẫn được gọi chiều). Kill-switch `VNSTOCK_LLM_BREAKER=0`. (2) **OpenRouter** không đi hết danh mục `:free` nữa: `_MODEL_FALLBACKS = [nemotron-3-ultra-550b:free]` (slug đã sống trong code — không thêm slug chưa probe), `_MAX_CANDIDATES = 3`, danh mục chỉ để BỎ slug đã biến mất; **429 ⇒ dừng** (quota theo KEY, 50 req/ngày), chỉ 404/5xx mới sang model kế. Groq qwen 413 đã có `_BRIEF_AGENT_DISABLES`. Đã khai vào cả hai lưới `_all_live_slugs` + `_ladder_slugs`. Test: `tests/test_llm_breaker.py`. **Phép đo 15/09: ledger 34 call · 9 lỗi (từ 66/29), không còn chuỗi OpenRouter cụt, Cerebras 1 call (cầu dao ăn) — NHƯNG brief close TRẮNG** vì (a) bộ lọc "có trong danh mục" bỏ nhầm nemotron-ultra (danh mục /models cắt trang 400, ultra sống: digest 2/2 OK) nên super cụt ×2 là hết nấc; (b) Gemini flash 429 rồi 503 hai lượt cách vài giây, base agent không đợi; (c) Mistral quota, Cerebras 402. **Vá tối 15/09:** bỏ hỏi danh mục (`_candidates` chỉ = chính + dự phòng chọn tay); `_OpenAICompatAgent.generate` thành vòng ứng viên: 429/5xx ⇒ đợi `_TRANSIENT_RETRY_S`=20s gọi lại ĐÚNG model một lần ⇒ sang `_MODEL_FALLBACKS`; cụt ⇒ sang dự phòng ngay; 401/402/403 dừng hẳn. Gemini có `_MODEL_FALLBACKS=[flash-lite]`. Lưới gom fallback qua `AGENT_REGISTRY`. Test 28. Desktop merge `661b193` + `--fast` 2.591 passed / 86s tối 15/09. **Đo 20:41 (`telegram close --force`): brief CÓ AI Outlook.** Ledger 19:12→20:41: +6 call · +1 OK · +5 lỗi = flash 503 → đợi 20s → OK (nguồn brief) · Cerebras 0 call (cầu dao ăn) · flash-lite 0 call (không cần) · Mistral 429 ×2 (đợi rồi gọi lại, đúng thiết kế) · super cụt → **ultra ĐƯỢC gọi nhưng cũng cụt** (`finish_reason=length` ở 2.800 token — ultra 2/2 OK cho digest ngắn, brief thì không; 14/09 super còn 2/3 OK ⇒ cụt là chuyện dài/ngắn bản brief, không phải slug chết). Dự phòng OpenRouter vì thế CHƯA gánh nổi brief — xem 4c. **Còn đo: brief tự động 16/09 phải CÓ AI Outlook; ledger có dòng flash-lite chỉ khi flash hỏng cả hai lượt.** |

| ~~15~~ | **Cửa KBS 8% từ chối thì phải VÀO SỔ cách ly** | ✅ **HẾT HIỆU LỰC từ thế hệ 6 (11/11), đóng 13/11** — nhánh fallback KBS và cửa riêng 8% đã gỡ khỏi updater; `vnstock_price_fallback.py` đã xoá 13/11. MỌI lượt nối nay qua cửa V1 (`vnstock_basis_guard`, lệch >1,2% ⇒ `record_drift` ⇒ vào sổ cách ly) nên lỗ hổng này không còn. Mô tả gốc: 🟠 MỚI 16/09 — đêm VCI timeout, mã đi đường KBS: `reconcile_fallback_df` lệch >8% ⇒ `status="error"` "khác adjustment basis? — giữ kho cũ" (`vnstock_updater.py` ~L526), CHỈ đếm vào `❌ N lỗi`, **không `record_drift`** ⇒ badge Lệch cơ sở mù, mã đứng im tới khi có người soi. Nguy hiểm đúng ngày GDKHQ lớn rơi vào đêm VCI ốm (TCX 17/09 chia 20% ⇒ lệch ~16,7% > 8%): VN30 đóng băng mà doctor xanh. Vá: nhánh fallback từ chối vì lệch cơ sở ⇒ gọi `bg.record_drift` với ratio đo được (kèm `source=kbs`), giữ `status=error` như cũ; test ở `tests/test_price_fallback*.py`. Đo: đêm KBS kế tiếp badge phải liệt kê mã bị KBS từ chối. |

| 16 | **rebase: ca HAI BẬC trong một năm (cổ tức tiền + thưởng)** | 🟠 MỚI 29/09 — FPT: `--whole-series` từ chối vì 33% bar khác trung vị, `--explain` chỉ in 12 bar đuôi nên phải tra lịch quyền bằng tay (Finhay) mới biết vách 28/05. Hai việc nhỏ trong `scripts/rebase_ticker_history.py`: (a) `--explain` in **PHÂN ĐOẠN** tỉ lệ kho/nguồn theo thời gian (hàm thuần gom bar liên tiếp cùng tỉ lệ ±1,2%: `29/09/25→27/05/26: 1,1151× (161 bar) · 28/05→18/09: 1,1000× (81 bar)`) ⇒ đọc ra ngày vách và số đợt ngay; (b) `--whole-series` cho ca **nhiều bậc** khi `nguồn phủ từ ≤ bar đầu kho`: mọi bar đều lấy thẳng nguồn, `0 nhân hệ số`, nên hệ số không đồng đều cũng không 'bôi cái sai' — chỉ từ chối khi còn bar ngoài vùng phủ. Test: `tests/test_rebase_whole_series.py` (+ ca hai bậc phủ trọn / không phủ trọn). (c) câu `⚠️ còn bậc SAU vách … (mã bị rebase nhiều lần)` (`rebase_ticker_history.py:1132`) phải nói thêm 'hoặc có ĐỢT QUYỀN THỨ HAI sau vách' — FPT 29/09 là ca này, chữ cũ làm người đọc đi tìm lượt rebase không có. Mùa quyền nào cũng có VN30 dính ca này (FPT, VNM…). **Ca FPT 29/09 đã chữa xong bằng `--break-date` (U59) — việc này chỉ còn là tiện tay cho lần sau.** |
| ~~17~~ | **Slug chết + 4 lỗi brief soi 16–29/09** | ✅ **XONG 29/09 khuya** (chờ desktop merge). Groq `qwen/qwen3.6-27b` 404 "does not exist", Cerebras `gemma-4-31b` archived — model watch réo 19/09 + 26/09, không ai ở nhà. qwen → `openai/gpt-oss-120b` (Groq, slug sống ở digest bậc 2 từ 22/07, watch 26/09 không réo) tại `_ANALYZE_MODELS` · `_CLASSIFY_MODELS` · `_FREE_TIER2` (gỡ dòng) · `_DEFAULT_AGENT_CONFIGS` · `GroqAgent` · `_BRIEF_AGENT_DISABLES` (413 là trần tier, giữ tắt) · `_MODEL_MIGRATIONS` (+ llama-3.3-70b đổi đích); gemma gỡ khỏi `vnstock_sentiment._PROVIDERS` (thang còn 2 nấc, 22/09 tốn 10 call/ngày 404 vì cầu dao không chặn 404) và Cerebras `_MODEL_FALLBACKS`. `_DEAD_SLUGS` +2. Bốn guard/vá: `enforce_watchlist_levels` (mốc sai chiều hoặc cách mốc kích hoạt >25% → bỏ setup; ô mẫu "mục tiêu về thấp hơn" → cắt), `enforce_no_price_scaffold` ("(Giá X từ data)"), `enforce_rec_line_format` (`BUY entry=…` → "MUA vùng · chốt lời · cắt lỗ"), `vnstock_macro` ba gauge `+ 0.0` (hết `-0.00`). Test: `tests/test_brief.py` +4, `tests/test_macro.py` +1, ladder/sentiment/classifier sửa theo. Fast 2.640 passed. |
| ~~27~~ | **Guard #17 trượt biến thể của Claude (tin 290)** | ✅ **XONG 30/09 chiều** — `enforce_rec_line_format` bắt `- MSN BUY entry=68.7 · TP=74.6 · SL=65.6 (~1,400 cp, rủi ro 1% NAV).` (không dấu hai chấm, ngăn `·`, đuôi KL gợi ý giữ lại) và bỏ nhãn `(Strategy #69, conf …)` ở mọi dòng; test bằng chính 3 dòng tin 290. Hội đồng 10 agent chốt **4★** (U64; lệnh `--rate <id> 4 "…"` sẵn ở đó) — điểm trừ chính do Claude: nhãn `(Strategy #69, conf …)` tự gom, FRT hai bộ mốc trong một tin, EIB/SSI không mốc. |
| ~~28~~ | **Guard khung NN trượt dòng Danh mục tin 290** | ✅ **XONG 30/09 chiều** — `enforce_nn_frame_labels` không bắt `ngân hàng bị NN bán ròng mạnh nhất (-2,536 tỷ)` (tên ngành chữ thường, cách số 27 ký tự > cửa sổ 18) ⇒ số tuần đứng không khung cạnh `NN ròng toàn thị trường 1D -380 tỷ`. Nay IGNORECASE + cửa sổ 40, trong ngoặc gắn `, 1 tuần`. Test bằng đúng dòng EIB. Hội đồng chấm tìm ra (U64). |
| ~~29~~ | **Phát 30/09 dừng ở bước test (rc=2) — không brief** | ✅ **XONG 01/10 rạng sáng** — `test_analyze_models_slugs_22_07` (`tests/test_news_analyze_route.py`, NGOÀI whitelist) còn ghim `qwen/qwen3.6-27b` mà #17 đổi 29/09 ⇒ lần full đầu sau #17 đỏ, pipeline dừng trước audit/train/reflection/brief. Vá test + đưa file vào whitelist (fast 2.773, full 3.359; `.env` engine Claude vô can). ✅ 🖥️ desktop đã merge `ceddbfb`, full **3.359 passed / 101s** (01/10 ~02:30). Phiên 30/09 đã bù ~02:45 bằng đường A (`claude-cli: 56s · 5,636 ký tự`): `--rate 913 4 …` rồi `python run.py telegram close --engine claude --force`. **Chờ user:** test đỏ có nên chặn brief? (U65) |
| ~~30~~ | **Validator VNINDEX báo hallucinate GIẢ — năm trong ngày ISO của headline tin** | ✅ **XONG 01/10 sáng** (Claude Code desktop `49c78d6`, gộp về nhánh Claude `7da5a4a`) — `validate_brief_factuality` quét số 800–2500 trên dòng có 'VN-Index'; dòng tin canon `- ⚪ [2026-10-01] Lãi suất và VN-Index…` ⇒ đọc 2026 thành chỉ số ⇒ log 'VNINDEX ≈ 2,026 (+14.6%) → khả năng hallucinate' cho #914 dù brief ghi 1,768.62 đúng. Chỉ cảnh báo, không chặn gửi; réo với MỌI engine khi headline có 'VN-Index' + ngày 2026. Vá: strip `\d{4}-\d{2}-\d{2}` trước khi quét ở cả hai điểm; 2 ca test. Fast 2.773 · full 3.359. Còn hở: năm trần ('VN-Index năm 2026') vẫn lọt — chờ thấy mới vá. #914 chấm 4 sao (U66). |
| 31 | **Cảnh báo tin quan trọng MỖI GIỜ → Telegram (news-alert)** | ✅ **CHẠY THẬT 04/10** (🖥️ desktop merge `a0bd94a`, `.env` `VNSTOCK_NEWS_ALERT_CLI_MODEL=claude-sonnet-5-5`, task đăng ký; còn: soi lượt tự động 07:00 05/10 + vài ngày xem bài theo sau KHÁC tiêu đề có lặp không — U68) — `vnstock_news_alert.py`: registry nguồn (12 RSS từ `_FEEDS` + adapter tin theo mã) → cửa sổ 3h → sổ đã-thấy → Claude chấm 1–5 theo lô → ≥3 gửi ≤8 tin, dư lượt sau · `run.py news-alert` · task thứ ba trong `setup_scheduled_tasks.ps1` · badge doctor + kill-switch `VNSTOCK_NEWS_ALERT` · `parse_feed` thêm `_published_at` · 71 test (U67, U68). Routine cloud đo lại 02/10 vẫn 403 ⇒ loại. **Mở rộng 02/10 trưa (U68): bắt bù qua đêm, 20 nguồn nước ngoài riêng, Bluesky/X adapter, `--diag`, cap 6 tin/nguồn, tường fetch 45s.** **User chốt 02/10: chỉ tin vĩ mô, nguồn 2 tắt** — prompt hạ tin riêng doanh nghiệp về mức 2. |
| 32 | **Cảnh báo tin: GỬI IM LẶNG ban đêm (không rung)** | 💤 **CHỜ USER GỌI** — user 04/10: "lưu lại, khi nào cần tôi sẽ làm sau" (sinh ra khi chuyển news-alert sang 24/7, #31). Thiết kế đã chốt với user: 23:00–06:00 gửi bằng `disable_notification=True` của Telegram Bot API (tin vẫn tới, vẫn đếm chưa đọc, chỉ không rung/kêu) — **TRỪ lô có tin 5/5** (sốc hệ thống: Fed/SBV đổi lãi suất, thuế quan lên VN, chiến sự lớn) vẫn rung. Khác Mute cả bot: ban ngày + brief sáng/chiều không bị ảnh hưởng. Cách làm: `vnstock_telegram.send_message(..., disable_notification=False)` truyền vào cả hai lần POST (kể cả nhánh rơi về plain) · `vnstock_news_alert`: env `VNSTOCK_NEWS_ALERT_QUIET_HOURS` (mặc định `23-6`, khoảng vắt qua nửa đêm; `off` = tắt) → `_default_sender` nhận cờ im lặng khi `now` trong khung VÀ `max(score) < 5` · marker ghi `silent: true/false` · footer tin nhắn thêm 🔕 · test: trong/ngoài khung, vắt nửa đêm, lô có 5/5 vẫn rung, `off`, env rác về mặc định. User nói "làm đi" là làm (~30′, 🖥️ desktop chỉ cần merge, không phải đăng ký lại task). |
| 34 | **Lệnh mở xuyên GDKHQ bị chấm "sl" giả (GMD BUY @78, thưởng 50% 07/10)** | 🟠 **VÀO MAIN 06/10 `b78dfcf`** (💻 laptop full 3.710 passed, đã push; U74) — reconcile TREO lệnh có sự kiện đổi giá đáng kể khi kho chưa rebase (chỉ chấm bar trước GDKHQ), QUY ĐỔI mốc × hệ số đo tại neo khi kho đã rebase, treo quá hạn + grace ⇒ đóng `corp_action` không giá. Neo `rec_basis_anchor` chụp ở emit; sổ sự kiện đã qua `_meta/corp_actions_ledger.json`; universe sự kiện ∪ mã lệnh mở. Công tắc `VNSTOCK_REC_GDKHQ_HOLD=0`. **CÒN: 🖥️ DESKTOP `git pull` + `python run.py test` TRƯỚC phát 18:00 06/10** để lượt reconcile tối nay chụp neo GMD (sau GDKHQ là hết chụp được). **Đừng rebase GMD trước khi merge.** Soi: log `[reconcile] … held_gdkhq=1` từ đêm 07/10. |
| 35 | **Mục ⚠️ Rủi ro theo PHƠI NHIỄM (risk_today) — khối cực trị VTZ/KBC rời brief ngày** | 🟠 **VÀO MAIN 06/10 `bcaf013`** (💻 laptop full 3.764 passed / 224s, đã push; U75, đặc tả `docs/THIET-KE-MUC-RUI-RO.md`) — guard `enforce_risk_today` (chuỗi 55), tầng P (tập trung + dòng tiền ngoại / biến cố từng mã / GDKHQ mã giữ), M (tiền tệ xấu đi, NN 1D ≤ −1.000 tỷ), R (GDKHQ chạm lệnh mở — GMD ≈52), F (cơ bản lệnh mới); model ≤1 dòng không số; sổ brief_watch đếm 'mục Rủi ro trùng phiên trước' + badge doctor. **CÒN: 🖥️ DESKTOP `git pull` + test FULL trước 18:00; ○ brief chiều 06/10 phải có dòng R của GMD (≈52); sáng 07/10 ○ `/brief-review` soi mục Rủi ro.** **Pha 2 (câu 1 = b): CODE XONG 06/10 tối** (nhánh `claude/vibrant-maxwell-4g4edj`) — updater ghi kỳ BCTC + sổ `_meta/fundamentals_periods.json`, brief in dòng `- Kỳ BCTC mới — …` (kèm kỳ trước) CHỈ khi kỳ mới chạm bảng; tắt riêng `VNSTOCK_BRIEF_FUND_PERIODS=0`. CÒN: merge + test FULL (U18), sau T7 10/10 soi sổ (U19). |
| ~~33~~ | **Gỡ Yahoo Finance `rssindex` khỏi `_FEEDS`** | ✅ **XONG 04/10 tối** (user gật) — xoá dòng + chú thích lý do trong `_FEEDS`, test `test_dead_yahoo_rssindex_stays_removed` (11 feed). Trước đó: 💤 CHỜ USER ĐỒNG Ý — `--diag` 04/10: chuỗi ngày mới nhất `2026-09-23T01:52:26Z`, đứng 11 ngày; `_FEEDS` dùng chung bước news (brief) lẫn cảnh báo tin nên gỡ là đổi cả hai — cần user gật. Cách làm: xoá/`enabled: False` mục Yahoo trong `vnstock_news_feeds._FEEDS` + test đếm feed + ghi U68. |
| ~~18~~ | **GTGD cả ngày hụt vì MÃ LỚN bị cách ly — cổng coverage đếm SỐ MÃ, mù với GIÁ TRỊ** | ✅ **XONG 30/09 02:10** (chờ desktop merge) — `vnstock_runner`: giữ `{ticker: {ngày: giá×KLGD}}` 22 bar cuối; `heavy_missing()` (thuần) kê mã TB ≥ `_HEAVY_GTGD_TY` 50 tỷ/phiên KHÔNG có bar ở phiên mới nhất nhưng còn bar trong 45 ngày (lâu hơn = hủy niêm yết); `excl_missing_totals()` = total từng ngày trừ giá trị NGÀY ĐÓ của các mã thiếu (chỉ trừ khi mã có bar) → `gtgd_by_date[d]["excl_missing"]`, top-level `gtgd_missing_heavy` [{ticker,last_date,avg_gtgd}] + `gtgd_missing_est` + `gtgd_heavy_min`. `vnstock_brief._gtgd_baselines(use_excl=)` lấy excl khi brief nói đúng phiên runner kê thiếu ⇒ prev/TB5/TB20 cùng tập mã với hôm nay (hết "+27%" ảo); ctx `gtgd_missing_heavy`; prompt in "⚠️ Kho THIẾU bar phiên này của N mã lớn (…; ≈X tỷ/phiên) → ƯỚC TÍNH THẤP"; guard `enforce_gtgd_missing_note` gắn "(chưa gồm N mã lớn thiếu data)" một lần sau số canon. Doctor `check_gtgd_coverage` (off/ok/warn kê 5 mã + bar cuối, fix trỏ #15). Test `tests/test_gtgd_coverage.py` (6, vào whitelist). Fast 2.654. Mức tuyệt đối vẫn là Σ mã có bar (không bù bịa) — chỉ % và chú thích được sửa. |
| ~~19~~ | **LNH ON 0,48% mà 1W 6,20% — gauge thanh khoản +1,00 dựng trên ON phân kỳ** | ✅ **XONG 30/09 01:30** (chờ desktop merge) — `--diag` 01:20 fetch tươi từ SBV in y hệt cache: 28/09 ON 0,48 · 1W 6,20 · 2W 6,18 · 1M 6,60 · 3M 6,99 · 6M 7,69; 25/09 ON 0,87 · 1W 4,73; 24/09 ON 1,10 · 1W 5,06 ⇒ parse ĐÚNG, đây là số SBV công bố. Vậy vá ở gauge: `vnstock_macro.liquidity_spread` thêm `_TENOR_DIVERGENCE_PP = 1.5` — có `interbank_1w` và \|ON − 1W\| > 1,5 điểm ⇒ `dir 0`, nhãn "ON 0.48% và 1 tuần 6.20% phân kỳ 5.72 điểm % — ON không đại diện thanh khoản hệ thống, không kết luận" (brief in nhãn này sau dấu →; allocation nhận `dir 0` ⇒ hết +0,10 vào điểm band). 1W đồng thuận thì luật cũ nguyên vẹn; không có 1W thì giữ luật cũ. Test `tests/test_macro.py` +1 với đúng số 28/09 và 25/09. Không thêm badge doctor: gauge đã tự nói. |
| ~~20a~~ | **Cửa brief chiều chặn nhầm lượt tràn nửa đêm** | ✅ **XONG 29/09 23:40** (chờ desktop merge) — `run.py._close_session_date` nay = `vnstock_rollup.session_covered_at` (PHIÊN PHỦ, cùng luật `--skip-if-done` #14): trước 15:05 ngày làm việc là phiên TRƯỚC, nên 00:13 T3 = phiên T2 và marker ghi đúng phiên (bản cũ sẽ ghi 29/09 → brief T3 tối đó bị coi là trùng). `_should_push_close(now, marker, started=)`: lượt KHỞI ĐỘNG trong ngày phiên (`args.pipeline_started`, cmd_all gắn) tràn qua nửa đêm vẫn đẩy; chạy bù sáng và lệnh tay không biết giờ khởi động thì chặn như cũ (user chốt 15/08). `_CLOSE_CUTOFF` = 15:05 có test parity với rollup. Test `tests/test_run_pipeline.py` +3, parity doctor đổi mốc 12:00→16:00. Fast 2.643. |
| ~~20~~ | **Thiếu brief thứ Hai 21/09** | ✅ **RÕ 30/09 00:20** — trần 180′ giết giữa bước brief (mục 7). 22/09 ladder DOWN tách sang #24. | 
| ~~24~~ | **22/09 brief trắng dù bước brief có 1 call OK (super)** | ✅ **VÁ THEO GIẢ THUYẾT MẠNH NHẤT 30/09 02:40** — đọc code ra lỗ hổng khớp mọi dấu vết: bản cũ GHI SỔ OK **trước** khi mổ `choice["message"]["content"]`, và content RỖNG (model reasoning trả toàn "suy nghĩ", `content: ""`) vẫn `return "", None` ⇒ generate_brief thấy bản trắng, alert "mọi agent đều lỗi", mà sổ đếm OK (22/09: super +1 OK trong bước brief, bản trắng). Nay `_openai_extract` coi content rỗng là LỖI agent ("content rỗng (suy nghĩ N token…)"), sổ ghi fail, sang model dự phòng ngay; sổ chỉ ghi OK khi có chữ thật. Chưa có bằng chứng trực tiếp của đêm 22/09 (log cũ không in từng agent) — dòng `[brief] ⏱ <agent>` từ phát 30/09 là phép đo; nếu ca khác thì mở lại. |
| ~~25~~ | **Brief chiều bằng CLAUDE — engine ngoài ladder** | ✅ **CODE XONG 30/09 sáng, CỨNG HOÁ theo thẩm định 30/09 trưa (U62)** (chờ user làm 4 bước mục 8) — `vnstock_brief_pack`: `build_pack` (ctx+prompt cùng đường refresh của `generate_brief` → `_meta/brief_pack.json`), `finalize_brief` (chữ → 55 guard → validate → memory `agent_type=claude` → brief_watch), `run_claude_cli` (`claude -p` prompt qua STDIN, `--output-format json`, sổ `ClaudeCode`, giấu `ANTHROPIC_API_KEY`). `run.py brief --engine {ladder,claude}` / `--export-pack` / `--from-file MD [--force]`; `cmd_brief` + `telegram close` đi chung `_send_close_brief` (lỗi ⇒ rơi về ladder, in `↩`); marker `engine`; `push_close_brief(ai_block, engine)` + `_snippet_from_text` (một luật dọn markdown); footer `🤖`. Skill `.claude/skills/brief-close/SKILL.md` (test canh nó nói đúng tên gói/lệnh). Giá Opus/Sonnet 5.5 vào sổ; slug vào `_all_live_slugs`. Test `tests/test_brief_pack.py` (25, whitelist) + pipeline +8 + telegram +3 ⇒ fast **2.689**. Chưa làm: `ClaudeAgent` API lên Opus/SDK (đường C), điểm AI khác, brief sáng. Chi tiết U61. |
| ~~26~~ | **Claude cho 4 bước LLM còn lại: news (sentiment + chấm tin theo LÔ), audit, train, reflection** | ✅ **CODE XONG 30/09 chiều** (chờ user bật) — cùng backend `vnstock_claude_cli.complete` (U62 §3b). (1) `vnstock_report_digest.digest_call(…, step=)` thêm nấc **`claude-cli` ĐẦU cascade** khi `engine_for(step)=claude` — `vnstock_reflection._reflect_call` (step reflection), `FreeAuditorAgent` (step audit; `make_auditor("auto")` chọn Free khi engine claude, thắng cả key API), debate/digest (step digest); `accept`/feedback/self-fix/alert như cũ; lỗi ⇒ nấc kế. (2) `vnstock_sentiment.score_batch_cli`: cả lô `to_score` (chunk 50) MỘT call `--json-schema` `{results:[{i,sentiment}]}`, map `i`→hash tại chỗ, nhãn lạ/thiếu ⇒ ladder từng tin, cột `model=ClaudeCode:<slug>`; `cli_engine_label()` mở cổng `cmd_news` khi không key free. (3) `vnstock_news_feeds.analyze_items_cli`: ≤8 tin một call (`_ANALYZE_SYSTEM` + CHẾ ĐỘ LÔ), Jina fulltext vẫn từng tin, `sanitize_impact` từng câu, thiếu ⇒ `analyze_item`. (4) `vnstock_train._inject_claude_lead`: engine train = claude ⇒ `ClaudeCodeAgent` làm LEAD (revise/cold-start), ladder free = pool thi đấu; không CLI ⇒ giữ ladder. (5) `vnstock_brief.ClaudeCodeAgent` (type `claude-code`, TẮT mặc định, `_AGENT_STRENGTH` đầu) — bật trong ⚙️ để A/B trên nút brief dashboard. Trần chờ nấc: digest/audit/reflection/news 300s (đè `VNSTOCK_<STEP>_CLI_TIMEOUT_S`), model đè `VNSTOCK_<STEP>_CLI_MODEL`. Test `tests/test_claude_steps.py` (18, whitelist). **Bật tất cả = một dòng `.env`: `VNSTOCK_LLM_ENGINE=claude`** (mục 8 bước 4). **Thẩm định ngược cùng chiều (U62 §3c) vá 9 chỗ**: lưới hermetic conftest (fast xanh cả khi mô phỏng env desktop), memo "CLI chết" trong tiến trình, trần 300 tin/lượt sentiment (dư để đêm sau), `allow_cli=False` cho dashboard, né shim `claude.cmd` + probe ký tự đặc biệt trong `--check`, audit `--json-schema` + nhãn `claude-cli`, dự phòng brief không spawn lần 2, log candidate bị bỏ, doctor keys biết engine, `.env.example`. |
| 21 | **Bước brief phình 1.393–2.532s từ 22/09 (trước đó 37–754s) — cùng đêm VCI ốm là chạm trần 180′** | 🟠 MỚI 29/09 khuya — `⏱ TỔNG` 22/09 brief 1.848s · 23/09 1.930s · 24/09 2.532s · 25/09 1.393s · 29/09 1.743s, trùng đúng đợt Gemini flash 503 + lite read-timeout 90s (agent đợi 20s gọi lại rồi sang lite, mỗi nấc lại 90s). Với sync 7.272s đêm 28/09 thì brief chỉ còn 2′ trước trần; 21/09 có thể đã chết đúng chỗ này. **GỐC RỄ TÌM RA 01:00 (đoạn log thô 22/09): 52 timeout VCI × 30s trong `refresh_upcoming` (auto-refresh sự kiện GDKHQ của brief) = 28′/31′ của bước brief; LLM chỉ ~2′.** **(b) ✅ 01:10** `vnstock_events.refresh_upcoming(max_consecutive_failures=3)`: 3 mã lỗi liền → dừng, giữ cache cũ, 0 mã OK thì không ghi đè file (mtime giữ để lượt sau thử lại); `tests/test_events.py` +2. **(a) ✅ 30/09 00:30** `_agent_outcome_line` + dòng `ctx+prompt` trong `generate_brief`. **Cap Daily 240 đã đăng ký** (00:55). **(c) ✅ 30/09 trưa — đo thật trên 💻 laptop:** `run.py brief --export-pack` 12:46→12:56 in **18 dòng `Read timed out` (VCI)** dù cửa (b) đã có: thư viện vnstock tự thử lại ~6 lần/mã ⇒ 3 mã = 18 timeout = 9,8′. Thêm NGÂN SÁCH TƯỜNG 120s (`refresh_upcoming(budget_s=)`, env `VNSTOCK_EVENTS_REFRESH_BUDGET_S`): có mã lỗi mà quá budget ⇒ dừng ngay sau mã đầu (~3′ thay vì 10′); + BACKOFF 90′ (`_meta/upcoming_events.backoff.json`, env `VNSTOCK_EVENTS_BACKOFF_MIN`): lượt trắng tay ghi marker, `_maybe_refresh_events` bỏ qua tới hết hạn (in `[events] bỏ qua auto-refresh…`), refresh thành công xoá marker; chạy tay `vnstock_events.py --refresh` không xét backoff. Test `tests/test_events.py` +4. Marker đi Dropbox ⇒ máy kia cũng nghỉ (VCI ngã là ngã chung). Còn để ngỏ, chưa cần: ngân sách tường cho bước brief; đưa `test` xuống sau brief; news 1.041s đêm 21/09 (vs 72–85s) có thể cùng bệnh VCI ở chỗ khác — soi khi có đêm VCI ốm kế với log mới. |
| ~~23~~ | **OpenRouter trả body không có `choices`/`message` → agent nổ `KeyError` thay vì in lỗi của provider** | ✅ **XONG 30/09 02:40** (chờ desktop merge) — `vnstock_brief._openai_extract(body)` mổ body OpenAI-compat ở MỘT chỗ cho cả ba agent (base/Cerebras/OpenRouter): `{"error": {"message", "code"}}` hoặc không `choices` ⇒ lỗi "provider trả lỗi trong body: Upstream error from Nvidia … (code 503)", transient (429/5xx trong body) thì base agent đợi 20s gọi lại đúng model một lần, OpenRouter/Cerebras sang model kế; cụt như cũ; sổ ghi fail kèm usage. Test: body thật 21–22/09 → sang ultra, sổ đúng 1 lỗi mang chữ provider, không còn "KeyError". Đường digest/sentiment vẫn tự bắt exception và in body ("thử nấc sau") nên chỉ xấu chữ, không sửa thêm. |

**📏 Phát kế tiếp là phép đo của cả ba bản vá** — dán `⏱ TỔNG` + `⏱ CHẶNG` +
dòng `screener` như thường lệ.

---

# ⏳ TỰ ĐẾN — chỉ đọc

* **T7 hàng tuần**: model watch. Bản mới gộp lỗi TÀI KHOẢN thành một dòng 🏦
  thay vì n dòng ❌ (U24).
* **Vài đêm tới**: #32 mới 39 lệnh, chỉ hơn sàn 30 đúng 9 — một vòng tune xấu
  là mục Khuyến nghị tự tắt. Close 24/08 báo **14 lệnh ẩn** (tăng từ 11) ⇒
  chiến lược nguồn vẫn CHƯA đạt kiểm định. Đó là cổng đang đóng, không phải lỗi.
* **~2 đêm nữa**: hàng đợi auto-heal sạch (1.704 → 1.631 → 778 → …). Rút bằng
  LƯU TRỮ chứ không phải bằng chữa — `healed = 0 / 4.707 lượt` qua ba đêm.
* **Phát tối mai — GH3 có đuổi kịp không.** Kho nó đóng băng từ **2025-09-24**
  (348 ngày), tức **11 tháng TRƯỚC** khi cửa gác ra đời ⇒ gác không phải
  nguyên nhân. Nguồn có sẵn 1.267 bar trong khi kho chỉ 1.033 ⇒ ~234 bar đang
  chờ nối. Chữa cơ sở xong, gác hết lý do chặn. Đuổi kịp ⇒ xong chuyện; vẫn
  dừng ở 2025-09-24 ⇒ nguyên nhân nằm chỗ khác, dán `--explain --ticker GH3`.

---

# ✅ ĐÃ ĐÓNG — không phải làm lại

| Việc | Kết quả |
|---|---|
| Lệch cơ sở kho giá | **SỔ RỖNG 15/09** (70 mã 09/09 là ảnh chụp cũ do Dropbox desktop tắt sync — U56; 25 mã mới tháng 9 chữa 15/09 — U57) — 73 mã chữa trong một tối (76 mã đợt 18-19/08 + 73 đợt này) · V1 chặn tái phát ở đường ghi · công cụ nay có `--whole-series`, `--from-drift-ledger`, `--explain`, `--restore` |
| Rổ VN30 kỳ 08/2026 | Lấy động (API → cache → hằng số) · VÀO BSR·LPB·MCH·TCX·VPL, RỜI BCM·BVH·PLX·POW·TPB · cả 30 mã có giá trong kho |
| Live mode | `verify_wss_live` ✅ cả 3 bất biến (24/30 mã volume) + **mắt người** xác nhận heatmap chạy |
| Tốc độ heatmap | Fragment 5s → 2s · tầng nóng (VN30 mỗi vòng, ~1.100 mã mỗi 5 vòng) |
| Rủi ro chạm trần task | 166,3′ → 69,0′ ⇒ đệm 13,7′ → **111′** *(số chưa sạch — xem việc #1)* |
| Phát tự động trọn vẹn | 21/08, 24/08, 25/08 đều đủ 14 bước và **có brief Telegram** |
| Chất lượng brief | Guard số chỉ số (trạng từ) · dọn khối tin · GDKHQ không cảnh báo cho ĐHĐCĐ · dải ±3% gọi đúng tên |
| Đồng bộ code | 💻 laptop = đầu nhánh `b04c908` (`--fast` 2.565 / 110,6s, full 3.158 tại `c969d6a`); 🖥️ desktop **vẫn `2.615`, chưa merge** — xem việc #6 |
| `fix-units` đối chứng | 26/08 trên KHO THẬT: `fix_count` khớp, giải nén **ít hơn 1.125×**, bỏ qua **98,6%** mã. Lượt đối chứng còn tìm ra bug HFB (`time` trộn kiểu ⇒ mã bị bỏ sót im lặng) — đã vá (U32) |
| Sổ lệnh | **Không mất** — 805 briefs · 148 rec · 138 outcome |
| BCTC ngân hàng 2015-2016 | **TẠM DỪNG** (user chốt 26/08) — đã đo 5 nguồn: `vci` sớm nhất 2018-Q1 (đúng khung, tốt nhất) · `finhay` trần 5 kỳ · `cafef` có 2015-2016 nhưng **sai khung (doanh nghiệp thường)** · `kbs` rỗng · `tcbs` 404. Muốn data cũ hơn ⇒ user xuất Wichart/FiinPro, Claude viết bộ đọc. **Đừng dò lại** — xem U34 `docs/CLAUDE-NOTES.md` |
| Rác `C:\proc` | **Không tồn tại** — Claude suy nhầm là đã tạo, user kiểm 25/08 ra PathNotFound (U26) |
