# Đề xuất tính năng mới — khảo sát app chứng khoán (24/12/2026)

> **Trạng thái: ĐỀ XUẤT, chưa code gì, chờ user chọn.** Khảo sát khoảng 60 app và công cụ (Việt Nam, quốc tế, danh mục, AI,
> mã nguồn mở), đối chiếu với code hiện có, rồi hai lượt phản biện: (a) code và dữ liệu có thật không, (b) bằng chứng có
> đúng không và dùng được lâu không.
>
> **Giới hạn:** môi trường nghiên cứu không mở được trang web của hãng, nên tính năng của app khác dựa trên kết quả tìm kiếm,
> chưa đọc trang gốc (trừ GitHub và hướng dẫn trong connector Finhay/DNSE/SSI). Quy định và thuế phải đọc văn bản gốc trước khi
> code. Khả năng gọi connector từ máy desktop chưa thử cho DNSE.

## 1. Kết luận

App đã mạnh ở câu hỏi "thị trường thế nào, mã nào đáng xem". Phần thiếu là **sau khi đã mua**: thoát ở đâu, danh mục có dồn vào
một chỗ không, mã đang giữ có bị Sở cảnh báo không, đã lãi lỗ thật bao nhiêu. Nhóm này cũng có bằng chứng nghiên cứu tốt hơn nhóm
"thêm tín hiệu mua".

Nguyên tắc cho mọi mục: **MỘT tin tối "Danh mục của tôi", tối đa 10 dòng**, không thêm tin lẻ. Thứ tự dòng: cần quyết định → vừa
thay đổi → sắp tới. Loại dòng nào 30 ngày không dẫn tới hành động thì đề nghị tắt.

| Gói | Mục | Công sức | Dữ liệu |
|---|---|---|---|
| **0 — gấp, trước 28/12** | F1 bản tối thiểu: mã HNX sang HOSE | S | có |
| **1 — nên làm trước** | Tin tối "Danh mục của tôi" (F4 rút gọn) | S | có |
| | Kế hoạch thoát từng mã + khối lượng theo mức lỗ (F2 + F5) | M | user nhập |
| | Ba dòng kiểm tra tập trung (F3 rút gọn) | S | có, tiền mặt user nhập |
| | Nút "Bán" ghi lịch sử (F9 bản tối thiểu) | S | user nhập |
| | Cờ cảnh báo của Sở cho mã giữ/theo dõi (F7 bản hẹp) | M | connector DNSE/SSI, phải thử ở desktop |
| **2 — sau khi gói 1 chạy ổn** | Hạn quyền mua (F11 rút gọn) | M | connector SSI |
| | Cảnh báo giá chạy mỗi tối, không cần mở app (F8 bản nhỏ) | S | có |
| | Cổ phiếu ở giữa và tỉ lệ mã thắng chỉ số (F6) | S | có, bắt đầu chuỗi từ 28/12 |
| | Đường khối ngoại từng mã; người nội bộ đăng ký BÁN (F13) | S + M | kho có NN từ ~11/2026; SSI |
| **3 — để sau** | F10 so cùng ngành · F12 mã đi cùng nhau · F14 soi lệnh đã bán (cần ≥ 20 lệnh) · F16 dải P/B | S–L | một phần |
| **Bỏ** | F15 bản đồ luân chuyển ngành (đồ thị 4 ô) | — | bảng 1T/3T đã trả lời |


## 2. Chi tiết từng mục

### F1 — Chuẩn bị cho ngày 28/12: cổ phiếu HNX chuyển sang HOSE

Theo báo chí và thông báo của công ty chứng khoán, từ thứ Hai 28/12/2026 khoảng 299 mã HNX sang HOSE: biên độ còn ±7% (trước là ±10%), nghỉ giao dịch 24–25/12, HNX-Index và HNX30 ngừng tính. App vẫn coi các mã này thuộc HNX. Vì vậy app có thể báo thiếu dữ liệu giả, hiện sai sàn và để trống ô chỉ số.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Một dải báo ở trang Tổng quan và một tin Telegram. Ví dụ: "28/12: SHS, PVS trong danh sách của bạn chuyển sang HOSE. Biên độ mới ±7%. Hai phiên 24–25/12 không có giá là do nghỉ chuyển sàn, không phải lỗi dữ liệu." Kèm bảng kiểm 4 dòng: đã đổi sàn · đã có nến 28/12 · không báo thiếu dữ liệu 24–25/12 · đã ẩn HNX-Index/HNX30. Thêm bảng nhỏ "luật nào đổi ngày nào", mỗi dòng có link nguồn. Nhãn Prime/Standard chỉ hiện khi có danh sách chính thức.
- **App khác / nguồn:** [Báo SGGP (nhu cầu do thị trường đổi luật, không phải tính năng của app khác)](https://www.sggp.org.vn/tu-ngay-28-12-co-phieu-hnx-chinh-thuc-giao-dich-tren-san-hose-voi-loat-quy-dinh-moi-post886333.html) · [Thời báo Tài chính (299 mã dự kiến)](https://thoibaotaichinhvietnam.vn/299-ma-co-phieu-du-kien-chuyen-sang-hose-tu-28-12-duoc-tinh-ngay-vao-vn-index-208242.html) · [Chứng khoán ASEAN (thông báo khách hàng)](https://www.aseansc.com.vn/thong-bao-ve-viec-chuyen-san-va-quy-dinh-giao-dich-co-phieu-tu-hnx-sang-hose-ke-tu-ngay-28-12-2026/) · [CafeF (danh sách dự kiến Prime Board)](https://cafef.vn/nong-hose-cong-bo-danh-sach-131-co-phieu-du-kien-lot-prime-board-188261214212930896.chn)
- **Đang có, còn thiếu:** App has an exchange map, but it is refreshed only by the manual command `run.py refresh-metadata` (/home/user/vnstock-dashboard/run.py:421-434, 2374), not nightly, and the older industry-classifier value wins over the listing (vnstock_exchange_map.py:48, 62-75). vnstock_anomaly.py:80-90,159 applies ONE exchange per ticker to a 60-day window, so legitimate ±7.5–10% HNX days before 28/12 would be flagged once the map says HOSE. vnstock_runner.py:232-262, 747-780 lists heavy tickers without a bar as `gtgd_missing_heavy`, and doctor (vnstock_doctor.py:2073-2110) then advises a rebase: a false alarm on 24–25/12. HNX indices are hard-coded in vnstock_dashboard.py:2769-2773, dashboard/market_tab.py:410, dashboard/analysis_tab.py:69, vnstock_wss.py:95, vnstock_session_stats.py:45-73, vnstock_anomaly.py:68, vnstock_rollup.py:310. No mention of 28/12 found in .py/.md.
- **Dữ liệu đã thử:** Read 24/12. DNSE session detail: PVS marketId HNX, reference 25.3, band 22.8-27.8 (about 10%), status 'Tạm ngưng giao dịch'; HPG on HOSE has no such status. That supports the halt for ONE ticker on 24/12. Finhay quote and listing also still say HNX for PVS. Finhay HNX30 history has bars 18-23/12. SSI corporate actions MOVE, exchange=HOSE, 6 months: 7 rows, all UPCoM to HOSE (first-day band 20%), no HNX to HOSE row; without 'exchange' the same call returns empty. SSI news title search 'chuyển giao dịch' returned unrelated fund notices. NOT checked by me: the 299-ticker list, the halt on 25/12, the 7% band, the Prime/Standard list (press claims). The stored map's HNX tickers can serve as a provisional list. The nightly Python code cannot call these connectors itself.
- **Bẫy:** Refreshing the exchange map changes nothing by itself, because the classifier value overrides the new listing. The branch claude/pensive-noether-9wt4rv must be merged on the desktop first. The 18:00 run tonight (24/12) can already raise the false alarm before any code lands.
- **Phản đối mạnh nhất:** It is a one-off. The false missing-data warning lasts two evenings and clears itself on Monday. After that only the exchange map and the dead HNX cells matter. Building a rules module, a history file and a checklist by Monday, on top of an unmerged branch, risks breaking the nightly run to fix cosmetic noise.
- **Bản gọn nên làm:** Before Monday, two things only:
(1) One Telegram message for held and watched names that move: +/-7%, reference = 23/12 close, 28/12 round lots only. Add the line that matters for money: 'check whether your broker cancelled your conditional or stop orders'. A search summary says SHS cancels them after 23/12; a second search did not find that notice again, so tell the user to check his own broker.
(2) Do not raise the missing-bar warning for these tickers on 24-25/12.
Next week: fill the exchange map by date from the SSI 'Chuyen san' rows, and hide HNX-Index/HNX30. Skip the public rules table.
- **Chấm:** công sức S · giá trị 4/5 · đã có trong app: partly

### F4 — Tiền của tôi hôm nay: tin ngắn chỉ nói về mã đang giữ

Brief chiều dài và nói về cả thị trường. Câu hỏi đầu tiên mỗi tối là danh mục được hay mất bao nhiêu tiền, và do mã nào.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Một tin Telegram tối đa 10 dòng, gửi trước brief. Ví dụ: "Danh mục −4.2 triệu (−0.8%), VN-Index −0.5%. Kéo xuống: SSI −2.9 triệu, HPG −1.1 triệu. Kéo lên: FPT +0.8 triệu. Các mã còn lại −1.0 triệu. Ước tính: do thị trường −2.6, do ngành −0.9, do riêng mã −0.7. SSI giảm mà app không thấy sự kiện nào: chưa rõ nguyên nhân. Sắp tới: HPG chốt quyền 29/12." Ngày không có gì đáng nói thì tin ghi đúng như vậy.
- **App khác / nguồn:** [Robinhood Cortex Digests](https://robinhood.com/us/en/support/articles/cortex-digests) · [Sharesight (phân tích đóng góp)](https://www.sharesight.com/blog/explore-your-portfolio-performance-with-the-contribution-analysis-report/) · [VNDIRECT My DGO](https://support.vndirect.com.vn/hc/vi/articles/40294110598425-H%C6%B0%E1%BB%9Bng-d%E1%BA%ABn-s%E1%BB%AD-d%E1%BB%A5ng-My-DGO-tr%C3%AAn-VNDGO-App)
- **Đang có, còn thiếu:** The brief has a portfolio block (vnstock_brief.py:2155-2215), but it is AI-written text inside a long message. Gap: no table of how many dong each holding added or took away today, and no short message about holdings only.
- **Dữ liệu đã thử:** Needs only holdings, the last two closes and the stored events file; all are produced before the brief. No AI model or connector needed.
- **Bẫy:** A ticker with no bar for the session (quarantined, late, or halted such as HNX names on 24/12) must show 'chưa có giá', never 0 dong. It also needs its own sent-marker, or a re-run sends the message twice.
- **Phản đối mạnh nhất:** His broker app already shows today's gain or loss, live. A nightly 'you lost 4.2 million' may hurt decisions: traders shown prices less often took more risk and earned more in one field experiment (https://www.nber.org/papers/w22605.pdf), though a year-long test on retail investors found no such effect. The market/sector/own split is an estimate that looks exact. It also adds another message beside two briefs and hourly news.
- **Bản gọn nên làm:** Make it the header of the single evening holdings message: 'Danh mục −0.8%, VN-Index −0.5%; do SSI, HPG', then the lines from F2, F3, F7 and F11. Percent first, dong amounts on the page only. Drop the three-way split. Remove the matching portfolio lines from the long brief so nothing is said twice.
- **Chấm:** công sức S · giá trị 3/5 · đã có trong app: partly

### F2 — Kế hoạch cho từng mã đang giữ: lý do mua, giá cắt lỗ, giá mục tiêu, ngày xem lại

Người mua lẻ thường ôm mã lỗ và bán mã lãi quá sớm; nghiên cứu ở Việt Nam cũng thấy vậy. App hiện chỉ lưu giá mua, số lượng và ngày mua. Nó không biết bạn định thoát ở đâu nên không thể nhắc.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Form thêm vị thế có thêm 4 ô không bắt buộc. Tin Telegram buổi tối, ví dụ: "SSI đóng cửa 23.9, dưới giá cắt lỗ 24.5 bạn tự đặt ngày 02/12. Đã qua 3 phiên, lỗ thêm 1.8 triệu (3,000 cp) kể từ mức đó. Bán, hay ghi lý do dời?" Mã nằm trong mục "Quyết định đang nợ" tới khi bạn ghi đã bán hoặc ghi lý do. Thứ Bảy có nút "Nếu chưa có mã này, hôm nay bạn có mua không?": màn hình che giá vốn và lãi/lỗ, bạn chọn Giữ, Bớt hoặc Bán và app lưu lại câu trả lời.
- **App khác / nguồn:** [Finviz (ghi chú danh mục)](https://finviz.com/blog/introducing-portfolio-notes-track-your-thinking-behind-every-trade) · [TradeZella](https://tradezella.com/blog/trading-discipline) · [AllMind (theo dõi luận điểm)](https://complete-docs-x17s80.allmind.ai/docs/thesis-monitoring/guide) · [Nghiên cứu: che giá mua làm giảm thói quen ôm lỗ](https://pmc.ncbi.nlm.nih.gov/articles/PMC4357845) · [Nghiên cứu: nhắc suông không đủ, bán tự động mới có tác dụng](https://econpapers.repec.org/RePEc:oup:rfinst:v:30:y:2017:i:6:p:2110-2129.) · [Nghiên cứu về nhà đầu tư Việt Nam](https://vjol.info.vn/index.php/ed/article/view/34279)
- **Đang có, còn thiếu:** _meta/portfolio.json holds only ticker, quantity, buy_price, buy_date (dashboard/portfolio_tab.py:331-356). Stop and target exist only for AI recommendations (dashboard/brief_strategy_panel.py:320-445, vnstock_memory.py:485, 529). Trailing-stop hints exist as functions (vnstock_strategy.py:1521, 1541) but are not tied to holdings. vnstock_reconciler.py is a data reconciler, not a stop monitor. Gap: nothing stores or watches the user's own exit plan.
- **Dữ liệu đã thử:** Four fields typed by the user plus closes the pipeline already stores. Readers of portfolio.json in the brief use .get (vnstock_brief.py:2169-2215), so extra keys are tolerated. Ex-date restating exists for cash and stock events in vnstock_corp_ratio.py, which deliberately returns None for rights issues with a purchase price. No connector needed; runs nightly in plain Python.
- **Bẫy:** Units and ex-dates: buy_price is in VND while warehouse closes are in thousand dong, and a stop that is not restated on an ex-date fires falsely. Rights issues with a price cannot be restated from the title, so the alert must pause and say so. Lots have no id (delete is by row index), so a decision log cannot point to a lot until ids are added. Both machines share the file through Dropbox.
- **Phản đối mạnh nhất:** Its own cited study says reminders do nothing. The feature is mostly a reminder, and it arrives after the close when nothing can be sold. The 'owed decision' list is an untested guess. After two weeks he may type 'dời, chờ hồi' each time, and the app becomes a log of excuses. The Saturday question adds one more chore.
- **Bản gọn nên làm:** Track the device that worked in the study: a real stop order. Fields: exit price, one-line reason, and 'stop order placed at the broker? expires on ...'. Alert in only three cases: the close is below the exit price, a holding has no live stop order, or the order expires within 3 days. Put these in ONE evening holdings message shared with F3, F4, F7 and F11. Leave the Saturday blind question until the fields are really being filled in.
- **Chấm:** công sức M · giá trị 4/5 · đã có trong app: no

### F5 — Thẻ trước khi mua: mua bao nhiêu, thoát thế nào, vướng gì

Khối lượng mua thường chọn theo cảm giác. App đã có công thức tính khối lượng theo mức lỗ chịu được, nhưng chỉ dùng cho khuyến nghị của AI, không dùng được cho mã bạn tự chọn.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Trên trang Phân tích mã, nhập giá mua 24.5 và giá cắt lỗ 22.0. Ví dụ với vốn 300 triệu, chịu lỗ 1%: "Tối đa 1,200 cp (29.4 triệu, 9.8% vốn). Chạm cắt lỗ thì mất 3.0 triệu, bằng 1% vốn, chưa tính phí. Khoảng cách cắt lỗ bằng 2.8 lần dao động trung bình một ngày. Mua xong, ngành Chứng khoán chiếm 38% danh mục. Bán hết trong 1 phiên. Lưu ý: chốt quyền ngày 29/12." Có nút "Lưu thành vị thế kèm kế hoạch".
- **App khác / nguồn:** [Pinetree](https://pinetree.vn/post/20261015/thi-truong-nang-hang-nha-dau-tu-can-chuan-bi-gi-cho-giai-doan-moi/) · [DNSE (cảnh báo khối lượng tối đa)](https://hdsd.dnse.com.vn/cap-nhat-tinh-nang-moi/nam-2026/thang-12-2026) · [DNSE (mẫu câu lệnh checklist mua)](https://hdsd.dnse.com.vn/san-pham-dich-vu/dnse-mcp/thu-vien-cau-lenh-and-du-lieu) · [Nghiên cứu về chọn khối lượng cược](https://arxiv.org/pdf/1701.01427)
- **Đang có, còn thiếu:** suggest_position_size is a pure reusable function (vnstock_strategy.py:1444-1500) with settings in _meta/sizing_config.json, but its only screen is the AI-recommendation panel (dashboard/brief_strategy_panel.py:448-491) and capital is typed by hand. Gap: no card for a ticker the user picks, no combined view of size, sector weight, exit time and ex-date.
- **Dữ liệu đã thử:** Closes, average volume, sector map and events are stored; capital and risk percent already have a settings file. No connector needed.
- **Bẫy:** The example is wrong for the existing function: it already counts round-trip fees, so 300 million capital, 1% risk, entry 24.5 and stop 22.0 gives about 1,100 shares at the 0.4% fee in the docs, not 1,200 'before fees'. It returns nothing when capital is not set, so the card needs a clear empty state.
- **Phản đối mạnh nhất:** He buys in the broker app, not here, so the card is an extra stop he will skip when a price is moving. If he buys a few times a month he will forget it exists. '1,200 shares' looks exact but depends on a stop he picked by eye, and tightening the stop raises the allowed size, so it can encourage bigger bets.
- **Bản gọn nên làm:** Do not build a separate card. Add one live line to the F2 'add position' form: 'Chạm cắt lỗ mất 3.0 triệu = 1% vốn; vượt mức thì tối đa 1,200 cp; ngành thành 38%'. It reuses the existing sizing function and appears at the moment he is already typing the plan.
- **Chấm:** công sức S · giá trị 3/5 · đã có trong app: partly

### F3 — Khám sức khoẻ danh mục: 6 câu kiểm tra, ngưỡng do bạn đặt

Một mã quá to, một ngành quá nặng, hoặc mã không bán kịp là những cách mất tiền thường gặp. Brief chỉ nhắc vài dòng khi tình hình đã nặng, và trang Danh mục không có bảng kiểm nào.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Bảng trên trang Danh mục, ví dụ: "Mã lớn nhất: VHM 34% (ngưỡng 25%) KHÔNG ĐẠT · Ngành lớn nhất: Ngân hàng 38% (ngưỡng 40%) đạt · Tiền mặt 8% (ngưỡng 5%) đạt · Bán hết mất 6.5 phiên nếu mỗi phiên bán 10% khối lượng trung bình, chậm nhất là ABC, CẦN XEM · Số phiên nằm sàn trong 1 năm: 3 · Mã bị Sở cảnh báo: chưa kiểm được". Telegram chỉ báo khi một dòng chuyển từ đạt sang không đạt.
- **App khác / nguồn:** [Ghostfolio (X-ray rules)](https://github.com/ghostfolio/ghostfolio/tree/main/apps/api/src/models/rules) · [Morningstar (số ngày để bán hết)](https://gladmainnew.morningstar.com/directhelp/Ownership/__of_Days_to_Liquidate.htm)
- **Đang có, còn thiếu:** The brief has risk constants (vnstock_brief_canon.py:785-802, sector cluster flagged only at ≥50%) and helpers _risk_weights/_risk_cluster_of (vnstock_brief_guards_sections.py:2007-2100). portfolio_tab shows a sector split versus VN30. Portfolio risk limits are parked in docs/CLAUDE-NOTES.md:1888. Gap: no single-stock limit, no days-to-exit, no user-set thresholds, nothing on the page.
- **Dữ liệu đã thử:** Judged from writer code: holdings, closes, volume and the sector map are all written by the pipeline. Cash is not stored anywhere, so the user must type it. The 'warned by the exchange' line needs F7. No connector needed for the other five checks.
- **Bẫy:** Thresholds already live in the sizing settings (25% / 10% of volume) and in the brief constants (50%). A third set would make the page, the brief and the sizing card disagree. Today's weights also leave out cash, so adding cash changes every percentage.
- **Phản đối mạnh nhất:** The table hardly changes, so he will stop opening it. With 5-8 holdings, 'largest position 34%' is something he already knows. A small account always passes the liquidity line, which gives false comfort. He sets the limits himself, so he can raise 25% to 35% when it bothers him.
- **Bản gọn nên làm:** Three lines, not six: largest ticker, largest sector, cash. Show a liquidity line only when it fails. Send a Telegram line only when a check flips to fail, inside the evening holdings message. Record every change of a limit with its date, so loosening the rule is visible. Leave the exchange-status line out until F7 exists.
- **Chấm:** công sức S · giá trị 4/5 · đã có trong app: partly

### F9 — Sổ giao dịch thật: mua, bán, cổ tức, phí, thuế, tiền mặt

Bán xong bạn chỉ có cách xoá dòng, nên mất luôn lãi/lỗ đã chốt. Sau khi chia cổ tức bằng cổ phiếu, giá vốn bị sai. Bạn không biết sau phí và thuế mình có hơn VN-Index hay hơn gửi ngân hàng không.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Tab "Sổ giao dịch", ví dụ: "Đã chốt năm nay +12.4 triệu · Cổ tức sau thuế +1.1 triệu · Phí và thuế −2.3 triệu · Lãi thực +6.8%/năm, so với +4.1% nếu nạp cùng số tiền cùng ngày vào VN-Index." Khi có chia quyền, app hỏi: "1,000 cp giá vốn 30.0 thành 1,150 cp giá vốn 26.09, bạn xác nhận?" Biểu đồ mã hiện điểm mua và bán của chính bạn.
- **App khác / nguồn:** [DNSE Trade Analytics](https://hdsd.dnse.com.vn/san-pham-dich-vu/trade-analytics/hieu-suat-dau-tu/hieu-suat-dau-tu-tren-web) · [VNDIRECT (báo cáo tăng trưởng tài sản)](https://support.vndirect.com.vn/hc/vi/articles/26816196389913-Thuy%E1%BA%BFt-minh-B%C3%A1o-c%C3%A1o-T%C4%83ng-tr%C6%B0%E1%BB%9Fng-t%C3%A0i-s%E1%BA%A3n) · [Portfolio Performance](https://help.portfolio-performance.info/en/about/) · [Sharesight (cổ phiếu đã bán)](https://help.sharesight.com/sold_shares/) · [Stock Rover](https://www.stockrover.com/portfolio-performance-report/) · [Thư viện Pháp luật (thuế chuyển nhượng)](https://thuvienphapluat.vn/ma-so-thue/phap-luat-thue/tu-172026-chuyen-nhuong-chung-khoan-nop-thue-tncn-bao-nhieu-phan-tram-218598.html) · [Thư viện Pháp luật (thuế cổ tức cổ phiếu)](https://thuvienphapluat.vn/phap-luat/ca-nhan-nhan-co-tuc-bang-co-phieu-thi-thu-nhap-tinh-thue-tncn-xac-dinh-the-nao-thoi-diem-tinh-thue--944500-287101.html)
- **Đang có, còn thiếu:** dashboard/portfolio_tab.py supports add, delete (:737) and clear all (:357); it only warns about ratio events (:447-453). vnstock_networth.py:154, 297 draws net worth with implied cash and no sales. Gap: no sells, realised profit, dividends, fees, tax, cash or cost-basis conversion.
- **Dữ liệu đã thử:** Trades must be typed. SSI share_issue (1 week by ex-date, whole market) returned dividend per share, ratio and payment date, e.g. VNM 1,500 dong paid 25/03/2027, so dividends can be pre-filled; from the nightly run only through claude -p on the desktop. vnstock_corp_ratio.py refuses rights issues with a purchase price. The '127 cash-dividend rows' claim and the tax rules were not checked.
- **Bẫy:** At least five modules read portfolio.json (vnstock_brief.py, vnstock_mcp_enrich.py, vnstock_news.py, vnstock_networth.py, vnstock_ta_score_io.py). Turning it into a file derived from a ledger means migrating existing lots with no loss and keeping the format identical, on a file two machines share.
- **Phản đối mạnh nhất:** DNSE and VNDIRECT already do this for free with exact data; ask whether his broker does too. Here he must retype every trade, fee and dividend. Most people stop after two weeks, and a half-filled ledger is worse than none because it prints a confident wrong return. Full cost-basis, tax and return maths is a lot of code for one person.
- **Bản gọn nên làm:** Build only the part that cannot be recovered later: today a sale is recorded by deleting the row, so that history is lost for good. Add a 'Bán' button (quantity, price, date, one-word reason) writing to an append-only file, realised profit before fees, and a confirm step for stock dividends. Leave fees, tax and yearly return to the broker report until 20 sales exist. When a comparison is added, use an index ETF he could really have bought, not only VN-Index, which a few names distort.
- **Chấm:** công sức L · giá trị 4/5 · đã có trong app: partly

### F7 — Sổ cờ đỏ của Sở: cảnh báo, kiểm soát, đình chỉ, cắt ký quỹ

Một mã trông rẻ có thể đang bị Sở cảnh báo hoặc chậm nộp báo cáo. Giữ tới khi bị đình chỉ là không bán được. App không có thông tin này ở bộ lọc, danh mục hay brief. Ví dụ DGC năm 2026: cắt ký quỹ 08/04, cảnh báo 23/04, kiểm soát 13/05, mỗi bước đều được báo trước.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Nhãn cạnh mã ở mọi bảng, ví dụ: "DGC · KIỂM SOÁT từ 13/05/2026 · lý do: chậm nộp báo cáo kiểm toán". Bộ lọc mặc định ẩn mã có cờ đỏ và ghi rõ "đã ẩn N mã", có nút hiện lại. Telegram chỉ báo khi mã bạn giữ hoặc theo dõi vào, ra hoặc nặng thêm. Ví dụ thật app có thể báo: "DRH ra khỏi diện cảnh báo từ 14/12/2026 (HOSE công bố 11/12)."
- **App khác / nguồn:** [HOSE (danh sách ký quỹ)](https://www.hsx.vn/vi/giao-dich-ky-quy) · [HNX (chứng khoán không ký quỹ)](https://hnx.vn/vi-vn/co-phieu-etfs/chung-khoan-ny-khong-ky-quy.html) · [CafeF](https://cafef.vn/nhung-co-phieu-nao-dang-bi-cat-margin-tren-hose-188261116101337546.chn) · [VietnamFinance (DGC)](https://vietnamfinance.vn/co-phieu-dgc-bi-dua-vao-dien-canh-bao-d143550.html) · [Stock Rover (investor warnings)](https://ww1.stockrover.com/blog/product-features/investor-warnings/)
- **Đang có, còn thiếu:** No status feature found in the screener, portfolio, brief or ticker page. The current event source lists trading_suspension and delisting types (vnstock_adjust.py:306-323), but only for about 50 tickers and not as a status. Gap: the whole feature.
- **Dữ liệu đã thử:** New finding 24/12: DNSE price_get_session_detail (1-20 tickers per call) returns the CURRENT status. DGC: 'Bị cảnh báo do vi phạm báo cáo tài chính'. DRH: 'Bị hạn chế giao dịch' plus 'Tạm ngưng giao dịch'. HPG: no status field. It gives no start date and showed no margin-cut field. SSI news title search 'cảnh báo' (1 month, whole market) returned 2 rows, DRH leaving the warning list from 14/12 and FID: a change feed with no starting list. SSI SUSP/RETU/OTHE events held no warning statuses. The exchange list pages were not seen. Pipeline reach: DNSE is NOT in scripts/probe_mcp.py, so whether claude -p on the desktop can call it is unknown; SSI was reachable there on 13/11.
- **Bẫy:** Empty is not clean: a failed call, or a missing status field, must read 'chưa kiểm được' unless the ticker itself came back. The sources also differ: the candidate says DGC is under control ('kiểm soát') since 13/05, while DNSE shows it as warned ('cảnh báo') today. Print the source and date, never a hand-written status.
- **Phản đối mạnh nhất:** If he holds mostly large names this fires perhaps once a year, and brokers have their own reasons to tell clients about margin cuts. By the time the notice is out the price has often already fallen. It also means maintaining scrapers for two government sites that he may never look at. Hiding flagged tickers by default would silently change all 14 screener presets.
- **Bản gọn nên làm:** Phase 1, small: fetch the two margin-ban lists nightly. They already carry warning and control reasons. Show a label next to the ticker everywhere, and send one Telegram line only when a held or watched name enters, leaves or gets worse. Show the list date, and 'chưa kiểm được' when a fetch fails. Do not hide anything in the screener yet. Say clearly that UPCoM names are not covered. Reload both lists on 28/12.
- **Chấm:** công sức M · giá trị 4/5 · đã có trong app: no

### F11 — Lịch của tôi: chốt quyền, hạn nộp tiền mua thêm, ngày đổi rổ chỉ số

Quên hạn nộp tiền mua cổ phiếu ưu đãi là mất quyền, trong khi giá đã bị trừ. Nhầm ngày chốt quyền với giá sập cũng dễ bán sai. Sự kiện hiện chỉ in tối đa 12 dòng trong brief và không gồm danh sách theo dõi.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Trang lịch 60 ngày, và Telegram nhắc trước 7, 3 và 1 ngày. Ví dụ thật nếu bạn giữ 1,000 cp PVC từ trước ngày chốt quyền 18/12: "PVC: quyền mua 970 cp giá 10,000 đ, cần khoảng 9.7 triệu. Hạn đăng ký 29/01/2027. Muốn bán quyền thì hạn chuyển nhượng là 25/01/2027." Có dòng riêng cho ngày rổ HOSE và FTSE thay đổi. Ngày sự kiện được đánh dấu trên biểu đồ giá.
- **App khác / nguồn:** [VNDIRECT DBoard (dấu sự kiện quyền)](https://support.vndirect.com.vn/hc/vi/articles/24106736825881-H%C6%B0%E1%BB%9Bng-d%E1%BA%ABn-s%E1%BB%AD-d%E1%BB%A5ng-t%C3%ADnh-n%C4%83ng-S%E1%BB%B1-ki%E1%BB%87n-quy%E1%BB%81n-tr%C3%AAn-B%E1%BA%A3ng-gi%C3%A1-DBoard) · [VNDIRECT (đăng ký quyền mua)](https://support.vndirect.com.vn/hc/vi/articles/360002259974-H%C6%B0%E1%BB%9Bng-d%E1%BA%ABn-th%E1%BB%B1c-hi%E1%BB%87n-quy%E1%BB%81n-mua-v%C3%A0-chuy%E1%BB%83n-nh%C6%B0%E1%BB%A3ng-quy%E1%BB%81n) · [FiinPro-X (lịch sự kiện)](https://docs.fiinpro.com/doanh-nghiep/tin-tuc-and-su-kien/su-kien) · [Snowball Analytics](https://snowball-analytics.com/dividend-tracker) · [BSC (lịch FTSE)](http://static1.vietstock.vn/edocs/19712/BSC_Insight_FTSE_Russell_chinh_thuc_thong_bao_nang_hang_TTCK_Viet_Nam_Ky_4.pdf) · [Thời báo Tài chính (kỳ xét rổ chỉ số)](https://thoibaotaichinhvietnam.vn/chuyen-san-hose-co-hoi-dinh-vi-lai-gia-tri-doanh-nghiep-208896.html)
- **Đang có, còn thiếu:** vnstock_events.py:191, 260, 365 stores events for VN30, held and recommended tickers; the brief prints at most 12 lines (vnstock_brief.py:2028-2050); portfolio_tab.py:242-263 warns on ratio events only. Gap: no calendar page, watchlist not covered, no subscription deadlines, no reminders, no index-review dates.
- **Dữ liệu đã thử:** SSI share_issue, 1 week, whole market: PVC 100:97.05 at 10,000 dong, ex-date 18/12, subscription 24/12 to 29/01/2027, rights transfer to 25/01/2027; TCI 2:1 at 10,000 dong, subscription to 17/02/2027. Future ex-dates: asking share_issue for a future toDate is refused (VALIDATION_FAILED), but SSI corporate_actions filtered by PUBLICATION date returned BCM, published 23/12, ex-date 30/12/2026. Pipeline reach: only through claude -p on the desktop (SSI reachable there on 13/11, about $0.23 a run); a machine without the Claude CLI skips it. Index-review dates need a hand-kept table.
- **Bẫy:** Three ways to miss a deadline silently: leaving out 'exchange' returns an empty answer that looks like 'no events'; filtering by ex-date never shows future events; a very large result can fail (vnstock_assets_mcp.py:273). Connectors were also down 07-13/11. So use short ranges, one call per exchange, and show 'chưa kiểm được' on failure.
- **Phản đối mạnh nhất:** His broker already holds his rights and shows them, and the subscription can only be done there. A 60-day calendar page will be opened twice. Reminders at 7, 3 and 1 days for every ex-date and shareholder meeting will be muted, and then the one that matters gets missed too.
- **Bản gọn nên làm:** Only events where doing nothing costs money, for held tickers: subscription and transfer deadlines of paid rights issues, at 7 days and 2 days. Plus one evening line the day before any ex-date, so the drop is not read as a crash. Two or three lines in the evening holdings message, no new page. Never use the eventCode filter; filter in our own code. Make this the first addition once that message exists.
- **Chấm:** công sức M · giá trị 4/5 · đã có trong app: partly

### F8 — Điều kiện tự ghép: đặt một lần, app kiểm mỗi tối và tự chấm điểm

Cảnh báo giá hiện chỉ chạy khi bạn đang mở trang Phân tích và bật chế độ Live. Bộ lọc có 14 mẫu cứng, không ghép thêm và không lưu được bộ của riêng bạn.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Bạn đặt: "Tên: Ngân hàng rẻ có khối ngoại · P/B dưới 1.2 VÀ ROE trên 15% VÀ khối ngoại mua ròng 3 phiên · hết hạn 31/03". Sau 18:00 nhận một tin gộp, ví dụ: "2 điều kiện khớp: MBB vào 'Ngân hàng rẻ có khối ngoại'; HPG đóng cửa dưới đường trung bình 50 phiên (bạn ghi: xem lại)." Trang lịch sử ghi: "Điều kiện này đã báo 23 lần. Sau 20 phiên, kết quả ở giữa là −0.4% so với VN-Index (n=23)." Dưới 20 lần thì chỉ ghi "chưa đủ mẫu".
- **App khác / nguồn:** [VNDIRECT DStock](https://support.vndirect.com.vn/hc/vi/articles/11461564705561-FAQs-v%E1%BB%81-t%C3%ADnh-n%C4%83ng-c%E1%BA%A3nh-b%C3%A1o-bi%E1%BA%BFn-%C4%91%E1%BB%99ng-gi%C3%A1-c%E1%BB%95-phi%E1%BA%BFu-tr%C3%AAn-DStock-App) · [VPBankS NEO Invest](https://hdsd.vpbanks.com.vn/web-neo-invest/phan-tich-dau-tu/canh-bao-co-phieu) · [FireAnt](https://fireant.vn/goi-hoi-vien) · [TrendSpider](https://help.trendspider.com/kb/alerts/multi-factor-alerts-overview) · [Koyfin](https://www.koyfin.com/help/custom-formulas/amp/)
- **Đang có, còn thiếu:** Price alerts exist (vnstock_dashboard.py:885-1016, dashboard/analysis_tab.py:174-275, 602) but read live quotes and need an open page. Screener has fixed filters and an in-app enter/leave list (dashboard/screener_tab.py:111-132, 284-315). Preset grading versus VN-Index exists (vnstock_preset_score.py) and can be reused. Gap: no saved combined conditions, no nightly run without a browser, no grading of the user's own conditions.
- **Dữ liệu đã thử:** From writer code: closes, indicators and fundamentals are stored. Per-ticker net foreign value is cached per day in _meta/nn_screener (vnstock_foreign_flow.py:44-135) but only since about 11/2026. Fundamentals run of 06/12: 904 asked, 724 with new figures, 125 kept old, 55 placeholders. No connector needed.
- **Bẫy:** Grading: hits on neighbouring days overlap over 20 sessions, so n=23 hits is far fewer than 23 independent results. Screener history keeps only about 30 days, so hits must be stored separately. Foreign flow must come from the full-board cache, not the runner's top-100 list.
- **Phản đối mạnh nhất:** This is the candidate most likely to cost him money. A study of 932 alert users on a Taiwanese fund platform found they did about 2% a year worse, because they traded more (https://www.irishtimes.com/your-money/2023/07/25/stocktake-price-alerts-will-make-you-poorer-not-richer, https://aisel.aisnet.org/misq/vol50/iss4/9). A UK regulator experiment found push messages raised trades by 11%. The self-grading is weak too: 23 hits in one falling week are close to one observation, not 23, so 'n=23' is false precision and invites tuning rules until one looks good.
- **Bản gọn nên làm:** Fix only the real defect: price alerts that work only while the page is open. Check them nightly at the close, for held and watched tickers, one condition each (price level or 50-day average), with a required note and an expiry. Deliver inside the evening holdings message. No AND builder, no market-wide scan. If grading is added, count distinct dates, not hits.
- **Chấm:** công sức M · giá trị 3/5 · đã có trong app: partly

### F6 — Điều chỉ số không nói: cổ phiếu ở giữa ra sao, bao nhiêu mã thắng chỉ số

VN-Index bị vài mã rất lớn kéo. Theo MBS dẫn trên CafeF, năm 2026 chỉ số giảm khoảng 7%, nhưng nhóm vừa giảm 21.4% và nhóm nhỏ giảm 23.3%. Nhìn mỗi chỉ số thì dễ tưởng thị trường khoẻ hơn thực tế.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Một ô nhỏ ở trang Tổng quan và một dòng trong brief. Ví dụ: "Hôm nay VN-Index +0.6%, bỏ nhóm Vingroup thì −0.1% (ước tính), cổ phiếu ở giữa −0.4%, chỉ 31% số mã thắng chỉ số. Chỉ số đang được vài mã lớn kéo." Kèm biểu đồ tỉ lệ mã nằm trên đường trung bình 50 và 200 phiên qua nhiều năm, ghi rõ mức hôm nay thấp hơn bao nhiêu phần trăm số phiên trước.
- **App khác / nguồn:** [CafeF dẫn MBS](https://cafef.vn/vn-index-chi-giam-7-vi-sao-nhieu-nha-dau-tu-van-thua-lo-nang-188261215142609891.chn) · [Investing.com Việt Nam](https://vn.investing.com/news/stock-market-news/vnindex-giam-hon-7-trong-nam-65-co-phieu-giam-manh-hon-chi-so-2776017) · [TradingView (độ rộng thị trường)](https://it.tradingview.com/support/solutions/43000794827/) · [Finviz Matrix](https://finviz.com/blog/the-finviz-matrix-market-breadth-visualized/)
- **Đang có, còn thiếu:** Daily up/down breadth exists (vnstock_runner.py:289, vnstock_breadth_universe.py). Gap: no index excluding the Vingroup names, no median stock, no share of tickers beating the index, no multi-year chart.
- **Dữ liệu đã thử:** Median and share-beating-index need only closes. The ex-Vingroup figure uses only the latest share count per ticker (vnstock_runner.py:402-413), so past values are approximate. VN-Index is stored from 02/01/2024 only (docs/THIET-KE-BRIEF-3-KHUNG.md:954); older index data exists at the source (Finhay returned VN-Index for 01-08/04/2022).
- **Bẫy:** On 28/12 the group of HOSE stocks changes, so any 'lower than X% of past sessions' statement across that date compares two different markets unless the ticker set is fixed or the break is marked.
- **Phản đối mạnh nhất:** It explains why he feels poor but changes no decision. After the third night of 'the index is being pulled by a few names' he will skip the line. The ex-Vingroup figure is approximate and will not match the press figure, which invites arguing with the number. The long history is flattered by missing delisted tickers.
- **Bản gọn nên làm:** One line printed by code: 'Cổ phiếu ở giữa −0.4%, 31% số mã thắng VN-Index'. Start the series on 28/12, when the HOSE list changes, and skip the multi-year backfill. Use the middle stock as the second yardstick for his own portfolio in F4 and F9; that is where it helps. Drop the ex-Vingroup number at first. If wanted later, quarterly share counts can come from charter capital in the Finhay balance sheet (it came back for HPG as far as Q4/2021).
- **Chấm:** công sức S · giá trị 3/5 · đã có trong app: partly

### F13 — Ai đang mua bán mã của tôi: khối ngoại, tự doanh, người nội bộ

App chỉ cộng khối ngoại theo ngành và top 10, không cho xem từng mã đang giữ. Người nội bộ phải đăng ký trước khi giao dịch, nhưng app không nhắc bạn khi có đăng ký bán.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Đường khối ngoại cộng dồn dưới biểu đồ giá, ví dụ: "HPG: khối ngoại bán ròng 7 phiên liền, tổng −412 tỷ." Telegram, ví dụ: "XYZ: người nội bộ đăng ký bán 1,000,000 cp từ 28/12 đến 26/01, bằng 1.6 phiên giao dịch trung bình." Hết hạn, app báo tiếp đã bán bao nhiêu so với đăng ký.
- **App khác / nguồn:** [Vietstock Finance (giao dịch nội bộ)](https://finance.vietstock.vn/giao-dich-noi-bo) · [24HMoney (tự doanh)](https://24hmoney.vn/indices/vn-index/giao-dich-tu-doanh) · [FiinPro-X (cơ cấu sở hữu)](https://docs.fiinpro.com/doanh-nghiep/co-cau-so-huu) · [FireAnt](https://help.fireant.vn/fireant-membership/so-sanh-goi/)
- **Đang có, còn thiếu:** Per-ticker foreign flow is stored daily in _meta/nn_screener but shown only as sector totals and top lists (vnstock_foreign_flow.py). The insider category skipped at vnstock_events.py:39 is a leftover from the old source: the current source's 23 event types (vnstock_adjust.py:306-323) include no insider type, so insider data is not being fetched. Gap: per-ticker foreign chart, proprietary flow, insider notices.
- **Dữ liệu đã thử:** Finhay insider trading HPG: 9 items; some rows DO carry a job title ('Thành viên HĐQT độc lập'), which partly refutes the candidate's 'no job title' risk, others lack title and type. Statuses seen: COMPLETED, PARTIALLY_EXECUTED or missing. Finhay proprietary flow HPG 14-23/12: 8 sessions with buy, sell and net (23/12 net +16.35 billion, 22/12 -47.9 billion). Foreign flow is stored only since about 11/2026. Finhay was reachable from the desktop through claude -p on 13/11.
- **Bẫy:** Registered and completed trades appear as separate rows and some have no status, so a careless reader announces the same sale twice or reports a sale that never happened. A missing day in the foreign cache must break or flag the streak.
- **Phản đối mạnh nhất:** Most of it is noise. In the last 3 months PVS alone had 4 insider rows from 3 people, each registering 100,000 shares out of 613 million. The HOSE feed also mixes in a broker's trades in an ETF and a batch of small executive purchases at CTD. Foreign flow history starts around 11/2026, so 'sold 7 days running' has no baseline. 'Foreigners are selling' is a classic reason for panic selling.
- **Bản gọn nên làm:** Insider SELL registrations only, held names only, and only when the size is at least one average session or the person is the chairman, general director or their family. Use SSI as the source. Show foreign flow as a quiet line under the price chart with no alert. Leave out proprietary flow: it is data without a decision attached.
- **Chấm:** công sức M · giá trị 3/5 · đã có trong app: partly

### F10 — So với hàng xóm: mã này đắt rẻ, tốt xấu thế nào trong ngành

P/B 1.3 là đắt hay rẻ thì phải so với mã cùng ngành. Trang phân tích hiện cho số của một mã, bạn phải tự mở từng mã khác để so.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Trên trang Phân tích mã, ví dụ: "ACB: P/B 1.3, rẻ hơn 62% số ngân hàng. ROE 21%, cao hơn 80% số ngân hàng (n=27)." Kèm biểu đồ chấm P/B và ROE của cả ngành, mã đang xem tô đậm, và đường giá tương đối so với 3–5 mã cùng ngành. Mã đang lỗ ghi "P/E không áp dụng".
- **App khác / nguồn:** [Koyfin (percentile rank)](https://www.koyfin.com/help/percentile-rank-snapshot-feature/amp/) · [Moomoo](https://www.moomoo.com/ca/manual/topic-14-237) · [FiinPro-X](https://docs.fiinpro.com/nganh/nganh-chi-tiet/xep-hang-co-phieu)
- **Đang có, còn thiếu:** Industry medians are computed only for the value preset (vnstock_fundamental_updater.py:1276-1279, vnstock_screener.py:677). The ticker page's fundamentals sit behind a toggle and show one company (dashboard/analysis_tab.py:144). The brief prompt states 'P/E versus industry' is missing (vnstock_brief.py:352). Gap: no peer ranking or peer chart.
- **Dữ liệu đã thử:** One row per ticker in fundamentals.parquet plus the sector map. Run of 06/12 (docs/VIEC-DANG-LAM.md): 904 asked, 724 with new figures, 125 kept old, 55 placeholder rows. No connector needed.
- **Bẫy:** Rows in one industry can be on different report periods, and placeholder rows can slip into the ranking. Show n and the period, and hide industries with too few tickers.
- **Phản đối mạnh nhất:** 'Cheaper than 62% of banks' feels like a reason to buy, and it is not one: the cheap ones are often cheap because of bad loans. Outside banks and brokers the peer groups are too mixed for the rank to mean anything. He would look at it while researching a new name, then not again for that name.
- **Bản gọn nên làm:** One chart for two sectors where P/B against ROE makes sense: banks and securities firms, with held names highlighted. Show the report quarter on each dot. Skip the percentile sentence and all other sectors until this one gets used. Pairs well with F16 later.
- **Chấm:** công sức S · giá trị 3/5 · đã có trong app: partly

### F12 — Rủi ro ẩn: mã nào đi cùng nhau, và thử cú sập cũ lên danh mục

Tám mã có thể chỉ là một canh bạc nếu chúng cùng lên cùng xuống. Bạn cũng chưa biết nếu thị trường rơi như tháng 4–11/2022 thì mình mất khoảng bao nhiêu tiền.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Một mục trên trang Danh mục, ví dụ với danh mục 500 triệu: "SSI chiếm 15% tiền nhưng gây 31% độ rung. SSI, HCM và VND gần như đi cùng nhau (0.8 trên 1). Nếu lặp lại 04–11/2022: mất khoảng 190 triệu (−38%), trong đó 4 mã dùng giá thật, 2 mã phải ước tính." Thêm một nút thử "VN-Index giảm 10%".
- **App khác / nguồn:** [Vanguard (stress testing)](https://advisors.vanguard.com/strategies/portfolio-strategies/portfolio-analysis/stress-testing) · [Stock Rover (tương quan)](https://stockrover.com/help/correlation/correlation-overview) · [InvestSkill](https://raw.githubusercontent.com/yennanliu/InvestSkill/main/prompts/risk-stress-test.md) · [skfolio](https://github.com/skfolio/skfolio)
- **Đang có, còn thiếu:** The only correlation code is for commodity pairs (vnstock_assets_links.py:160). Gap: nothing on correlation, risk share or stress for the user's own holdings.
- **Dữ liệu đã thử:** VN-Index for 2022 is obtainable: Finhay returned daily bars 01-08/04/2022, and scripts/research_reentry.py:298-330 already joins older VN-Index from the source in memory (2,211 sessions from 12/2017 per docs/VIEC-DANG-LAM.md). The warehouse itself holds VN-Index from 02/01/2024 only. How far back each holding goes could not be checked here, because the container warehouse is empty.
- **Bẫy:** Do not backfill 2022 into the stored VN-Index file: that series feeds the live three-horizon state (scripts/research_reentry.py:37-41). Load it in memory or keep it in a separate file. Thinly traded tickers will also look safer than they are.
- **Phản đối mạnh nhất:** It teaches one lesson once: 'my three brokers are one bet'. After that the numbers barely move and he will not reopen the page. '-190 million (-38%)' is false precision: a past crash, today's holdings, and guessed numbers for some tickers. A frightening figure can also make him sell at a low.
- **Bản gọn nên làm:** One small table with two facts: 'If VN-Index falls 10%, this portfolio probably loses 11-15%', and 'These three names have moved together for a year: SSI, HCM, VND, together 38% of your money'. Feed that group into the F3 check as one position; that is the lasting use. Leave the 2022 replay as an optional button, shown as a range.
- **Chấm:** công sức M · giá trị 3/5 · đã có trong app: no

### F14 — Soi lại lệnh đã bán: bán sớm, bán muộn, thói quen nào tốn tiền nhất

Bán xong là quên. Bạn không biết mình hay bán mã lãi quá sớm, ôm mã lỗ quá lâu, hay mất tiền vì mua bán quá nhiều.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Trang hằng tháng và một tin Telegram, ví dụ: "24 lệnh đã đóng. Mã lỗ giữ trung bình 41 phiên, mã lãi 9 phiên. Sau khi bạn bán 20 phiên, giá thường tăng thêm 3.1%. Phí và thuế bằng 1.9% vốn. Nếu từ 01/01 không mua bán gì, bạn hơn hiện tại 2.4 triệu." Dưới 20 lệnh thì chỉ hiện danh sách và ghi "chưa đủ mẫu (n=12)".
- **App khác / nguồn:** [TradesViz (exit insights)](https://www.tradesviz.com/blog/exit-insights/) · [Edgewonk](https://edgewonk.com/trading-journal-for-profitable-traders) · [TradeZella (playbook)](https://help.tradezella.com/en/articles/7020769-getting-started-with-the-playbook) · [Nghiên cứu NBER về quyết định bán](https://nber.org/papers/w29076) · [Nghiên cứu về phản hồi kết quả giao dịch](https://econpapers.repec.org/RePEc:zbw:safewp:157)
- **Đang có, còn thiếu:** Only AI recommendations are graded after the fact (vnstock_memory.rec_outcomes, dashboard/brief_strategy_panel.py:540 onward). Gap: nothing reviews the user's own trades, because sells are not recorded.
- **Dữ liệu đã thử:** The user's closed trades are not stored anywhere in the code I read, so the input does not exist until F9 or its small 'Bán' button is in use.
- **Bẫy:** With 20 or fewer closed trades, averages such as 'price rises 3.1% after you sell' are mostly noise, and the market's own move must be removed first.
- **Phản đối mạnh nhất:** It has nothing to show for months, and by then he may have stopped logging sales. Looking at what a stock did 20 sessions after he sold is a regret machine: it can push him to hold losers longer, the opposite of the goal. With about 24 trades, 'you sell winners too early' is mostly luck.
- **Bản gọn nên làm:** Copy what was tested: a quarterly half-page with four numbers. They are return against an index ETF, total cost, largest position, and number of trades. Add one comparison: 'if you had done nothing since 01/01'. Do not show price moves after each sale until 30 or more closed trades exist. Collect the data now through the F9 'Bán' button.
- **Chấm:** công sức M · giá trị 3/5 · đã có trong app: no

### F16 — Đắt hay rẻ so với chính nó: dải P/E và P/B nhiều năm

Biết P/B hôm nay là 1.4 chưa đủ. Câu cần hỏi là 5 năm qua mã này thường được trả giá bao nhiêu.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Trên trang Phân tích mã, ví dụ: "HPG: P/B 1.4, thấp hơn 78% số phiên trong 5 năm (n=1,240)." Kèm biểu đồ có dải thường gặp tô nền. Ngân hàng và chứng khoán mặc định dùng P/B. Công ty lỗ ghi "P/E không áp dụng".
- **App khác / nguồn:** [Koyfin](https://www.koyfin.com/help/release-notes/release-v3-15/amp/) · [FiinPro-X](https://docs.fiinpro.com/fiinpro-x/huong-dan-chung/so-do-tinh-nang-chinh/cum-thi-truong) · [GuruFocus](https://www.gurufocus.com/term/gf-value)
- **Đang có, còn thiếu:** Already specified and parked in docs/CLAUDE-NOTES.md:2617-2620, waiting for the user to ask for historical valuation or for reporting season. fundamentals.parquet holds only the latest period; monthly snapshots start 10/2026. Gap: quarterly history and the chart.
- **Dữ liệu đã thử:** Better than the candidate says on depth: Finhay quarterly P/B, BVPS and market cap for HPG go back to 2014Q4; quarterly statements for 2019 returned Q3 and Q4. But P/E was requested and not returned for quarters, and no publication date was seen. SSI finance_indicator HPG 2020 has P/E and P/B for Q1-Q3 only. The two sources disagree: HPG 2020Q3 P/B is 1.60 at Finhay and 2.46 at SSI. SSI daily valuation history is limited to 730 days.
- **Bẫy:** Using a quarter's figures before they were published, and mixing two sources that disagree by about 50% for the same quarter. Pick one source for the whole band and treat a quarter as known only from its filing deadline.
- **Phản đối mạnh nhất:** Five years in Vietnam is one boom and one crash, so 'cheaper than 78% of sessions' compares today with the 2021 bubble. HPG at a low P/B may be fairly priced for lower returns. It answers 'is it cheap', which he may check once per stock, for the largest amount of work on the list.
- **Bản gọn nên làm:** P/B only, for banks, securities firms and held tickers. Take share counts from charter capital in each quarter's balance sheet (divide by 10,000), which should handle bonus shares and removes the hardest part. Use SSI publication dates for the last two years and the legal deadline before that. Show the band next to ROE on the F10 chart. Start by storing the quarterly data now; draw the chart later.
- **Chấm:** công sức L · giá trị 3/5 · đã có trong app: no

### F15 — Bản đồ luân chuyển ngành

App cho biết ngành nào tăng mạnh, nhưng chưa cho thấy ngành nào đang mạnh lên hay yếu đi so với thị trường. Bạn phải tự so bảng 1 tháng với bảng 3 tháng.

- **User thấy gì (bản đầy đủ, chưa rút gọn):** Một biểu đồ 4 ô: Dẫn dắt, Suy yếu, Tụt hậu, Cải thiện. Mỗi ngành là một chấm có đuôi 8 tuần; ngành có mã bạn đang giữ được viền đậm. Brief chỉ thêm một dòng khi có ngành đổi ô trong tuần, ví dụ: "Chứng khoán chuyển từ Dẫn dắt sang Suy yếu. Bạn đang có 38% ở ngành này."
- **App khác / nguồn:** [FireAnt](https://help.fireant.vn/fireant-web/thi-truong/rrg/) · [Vietstock Finance](https://finance.vietstock.vn/suc-manh-gia-rrg) · [VPBankS NEO Invest](https://hdsd.vpbanks.com.vn/web-neo-invest/phan-tich-dau-tu/bieu-do-xoay-vi) · [StockCharts](https://chartschool.stockcharts.com/table-of-contents/chart-analysis/chart-types/relative-rotation-graphs-rrg-charts)
- **Đang có, còn thiếu:** 1-month versus 3-month sector bars exist (dashboard/market_tab.py:1238) and a text flag (vnstock_market_analyzer.py:296, 716). Gap: no view of direction over time and no link to the user's holdings.
- **Dữ liệu đã thử:** Closes and the sector map are stored; no connector needed. The original chart formula was not looked up; any version here would be an approximation.
- **Bẫy:** The four labels (leading, weakening, lagging, improving) read like buy and sell advice, although the project has not tested sector momentum. The 28/12 change also breaks the benchmark in the middle of the 8-week tails.
- **Phản đối mạnh nhất:** It looks impressive and invites trading. 'Moved from Leading to Weakening' reads as an order to switch sectors, on a home-made formula not tested on Vietnamese data. The app already has a 1-month against 3-month sector chart that says nearly the same. He can open the Vietstock page when curious.
- **Bản gọn nên làm:** One sentence, only for a sector above 20% of his money: 'Chứng khoán (38% danh mục) kém thị trường 1 tháng qua, trong khi 3 tháng qua vẫn hơn'. It comes from numbers already computed. No chart, no tails, no quadrants.
- **Chấm:** công sức M · giá trị 2/5 · đã có trong app: partly

## 3. Ý bổ sung từ lượt phản biện

- One evening holdings message with a hard limit. F1, F2, F3, F4, F7, F8, F11, F13 and F14 each add their own Telegram message on top of two briefs and hourly news. Merge them into a single message of at most 10 lines, ordered by 'needs a decision', 'changed today', 'coming up'. If a line type leads to no action for 30 days, propose switching it off. This matters more than any single feature on the list.
- Late-report warning for held names, a step earlier than F7. DGC's 2026 trouble began with a late audited report: margin cut, then warning, then control, then afternoon-only trading. The SSI feed gives the date each report was published (VNM Q3/2026 on 30/10, PVS on 28/10, NTP on 21/10). So the app can say 'the deadline has passed and XYZ has not filed'. This also overturns the reason for dropping the reporting-season idea ('no publication dates'). Check the legal deadlines and extensions before coding.
- New-shares-arriving line for held names. The SSI feed lists when newly issued shares start trading. Example seen today: BAF, 40,382,955 new shares tradable from 30/12/2026, about 10% of all its shares. That is dated extra supply that F11 does not cover. One line a few days before, only when the amount is large against average daily volume.
- Track the real stop order at the broker, not just the intended stop. Fields: placed or not, price, expiry date. In the cited study automatic selling worked and reminders did not. Orders can lapse without notice, including possibly those on HNX names moved after 23/12. This can live inside F2, but it deserves to be named because it is the part with evidence behind it.
- Empty-answer check for every connector feature. On 24/12 the SSI corporate-action call returned 'ok' with zero rows whenever the event filter was used, although the rows exist without the filter. F1, F7, F11, F13 and F16 would then report 'no events' and look healthy. Each nightly fetch should also query one ticker known to have rows, and show 'chưa kiểm được' if that comes back empty.

## 4. Đã cân nhắc và loại (đừng đề xuất lại nếu lý do chưa đổi)

- **Tự động nhập danh mục từ tài khoản công ty chứng khoán** — User decision: broker account tools are never opened. F9 uses typed or pasted trades instead.
- **Cảnh báo hoặc chấm điểm tâm lý từ tin tức chung của từng mã** — The per-ticker news source ended in the current data version and the user turned ticker news off.
- **Dòng tiền ròng theo nhóm nhà đầu tư (cá nhân, tổ chức trong nước)** — Licensed data; no free source was found in the research.
- **Kết luận dòng tiền một dòng kiểu 'sáu nguồn'** — FireAnt's formula is not disclosed, the app already has a money-flow score, and half the inputs are missing.
- **Mua bán chủ động theo cỡ lệnh** — Needs tick data with buy/sell side; the user works from end-of-day data.
- **Bảng giao dịch thoả thuận đột biến** — The warehouse stores matched volume only. Low weekly use for one person.
- **Chấm điểm chữ A–F hoặc điểm tổng hợp kiểu SSI100** — A composite score and quant ranking already exist, growth fields are gone, and the score has no proven link to returns.
- **Bảng Z-score, M-score, F-score** — Full statements are not stored, the F-score test failed in the project's research, and the user removed the debt/cash-flow block from the brief. Can be revisited after F16's backfill.
- **Giá trị nội tại, DCF, DCF ngược** — Fake precision: needs multi-year earnings and growth guesses the app does not have.
- **Giá mục tiêu trung bình và bảng điểm công ty chứng khoán** — Needs at least 20–30 past calls per broker and a new store before it can be judged. A connector exists, so it can come later.
- **Theo dõi quỹ nào nắm mã nào** — New source, published monthly and late; weak help for a weekly decision.
- **Ước tính khối lượng ETF phải mua bán khi đổi rổ** — Published estimates differ by about three times. Only the dates are kept, in F11.
- **Khoảng cách tới ngưỡng Prime/Standard và ngưỡng VNDiamond** — Thresholds are not confirmed. Only the official label is kept, in F1.
- **Trang luật thị trường riêng** — Merged into F1 as a small dated table.
- **Bảng 'có gì thay đổi từ lần xem trước'** — Merged: F4 covers holdings, F7 covers exchange status, F8 covers conditions.
- **Đồng hồ đo độ nóng margin thị trường** — Margin by ticker is not published, and the regular market-wide figure is only a draft rule for 2027.
- **Gợi ý bán mã nào khi bị gọi ký quỹ** — Unknown whether the user borrows. The 'what if' part is covered by F12.
- **Máy tính phòng hộ bằng hợp đồng tương lai hoặc quyền chọn VN30** — Options are not listed, and an index hedge fits a small personal portfolio poorly.
- **Bảng mùa vụ theo tháng hoặc trước Tết** — The pre-Tet test failed and day/turn-of-month effects were rejected in the project's own research.
- **Biểu đồ phân bố giá vốn của thị trường** — It is a model guess, volume profile already exists, and no evidence was found that it helps.
- **Thẻ 'sự kiện này trước đây giá phản ứng thế nào'** — Parked: too few dated events (about 127 cash dividends, no result dates). F11 and F13 will accumulate them.
- **Theo dõi mùa báo cáo và mức bất ngờ lợi nhuận** — No publication dates (the statement source checked on 24/12 has none either) and no forecasts. F16 starts recording first-seen dates.
- **Ma trận ngành và vốn hoá, đổi cách tô màu bản đồ nhiệt** — A heatmap already exists; this is cosmetic.
- **Tạo chiến lược và kiểm thử bằng câu tiếng Việt** — The engine exists, overfitting risk is high, and three research tests failed. F8 grades conditions going forward instead.
- **Tỉ lệ cổ phiếu/tiền mặt hằng tuần kèm xác suất kịch bản** — The AI is not allowed to invent percentages. Possible only after past calls are calibrated, which is already in the project's plan.
- **Cảnh báo mốc giá tuần, thẻ kỹ thuật trên trang Phân tích, chấm điểm nhận định của brief** — Already in the project's plan (3-horizon P2, technical-score P2/P4). Finish those; they are not new ideas.
- **Khung chat hỏi dữ liệu của tôi, hoặc máy chủ MCP riêng** — Large effort, every number would need a guard, and the user can already ask Claude directly.
- **Máy kiểm tra tin 'phím hàng'** — Rarely used, and depends on F7 and F10. Reconsider once those exist.
- **Thử lại quá khứ với luật khác (nếu tôi cắt lỗ 7% thì sao)** — Invites fitting rules to the past. Only the plain 'did nothing' comparison is kept, in F14.
- **Bảng điểm theo từng kiểu vào lệnh** — Merged into F14 as a tag on each trade.
- **Tỉ trọng mục tiêu và gợi ý rót tiền mới vào đâu** — An allocation page already exists; low use and thin evidence of benefit.
- **Trang thu nhập cổ tức 12 tháng** — Stored cash-dividend data is too sparse and an income view can mislead. Dividends are handled in F9 and F11.
- **Bản in danh mục phòng khi mất mạng** — F4 already sends the holdings every night, and the app cannot place orders.
- **Trang so sánh nhiều mã** — The useful part, relative price lines, is included in F10.
- **Đồng hồ pha loãng cổ phiếu theo kế hoạch đại hội** — Plans must be typed by hand; the part for unlisted shares is already in the shadow connector run.
- **Giờ yên tĩnh cho tin Telegram** — Already waiting for the user's decision in the project's task list.
- **AI chọn cổ phiếu, sao chép lệnh, huy hiệu và bảng xếp hạng** — No measured benefit, or only a broker can offer it. A signal without a way to check it breaks the brief for this work.

## 5. Kiểm lại bằng tay 24/12 (phiên chính)

- DNSE `price_get_session_detail` lúc 08:06: SHS, PVS, MBS, IDC, CEO, HUT, NTP, VCS đều `Tạm ngưng giao dịch`; HPG, FPT bình
  thường; DGC `Bị cảnh báo do vi phạm báo cáo tài chính` ⇒ connector này trả được trạng thái Sở theo mã.
- SSI `corporate_actions` của SHS và PVS: huỷ niêm yết HNX 24/12, giao dịch đầu tiên trên HOSE 28/12, giá tham chiếu = đóng cửa 23/12.
  Tham số `exchange`/`eventCode` có thể trả rỗng dù có dữ liệu ⇒ hỏi theo mã rồi tự lọc.
- Code: `heavy_missing` (vnstock_runner.py) kê mã lớn thiếu bar ở phiên mới nhất ⇒ tối 24 và 25/12 badge `gtgd_coverage` sẽ vàng và
  gợi ý chạy rebase. ĐÓ LÀ BÁO GIẢ cho mã HNX, đừng rebase.
- `portfolio_tab.py` chỉ có thêm/xoá, không có bán; `check_and_fire_alerts` chỉ đọc giá Live ⇒ cần trang Phân tích đang mở.
- Không thấy chỗ nào trong code đọc trạng thái cảnh báo/kiểm soát/hạn chế giao dịch của Sở.
