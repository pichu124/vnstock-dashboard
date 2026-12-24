"""Các khối của trang Danh mục quanh bảng vị thế: kế hoạch thoát, quyền mua và người nội bộ đăng ký bán,
kiểm tra tập trung, bán, đã bán.

Mọi luật nằm ở `vnstock_holdings` (tin tối dùng chung); file này chỉ đọc một lần mỗi lượt vẽ
(`load_book`), bày ra và ghi khi bấm nút. Nút ghi dùng `on_click`: callback chạy TRƯỚC lượt vẽ kế
nên còn đổi được ô chọn, và nhận bản chụp lúc vẽ để từ chối khi máy kia/tab khác vừa đổi file.

Ô nhập mang trong key một dấu của dữ liệu trên đĩa (`_sig`): đĩa đổi thì ô nạp lại số mới. Không có
dấu này, Streamlit giữ số cũ trong ô và lần bấm Lưu kế tiếp đè im lặng lên thay đổi của máy kia.
"""

from __future__ import annotations

import json
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import vnstock_events
import vnstock_exchange_status
import vnstock_holdings as h
import vnstock_holdings_feed as feed
from dashboard import ui
from dashboard.theme import TOKENS as _T
from vnstock_corp_ratio import event_kind
from vnstock_holdings_lines import _who

_CASH_LABEL = "Tiền mặt (triệu)"
_REPLACE_LABEL = "Thay kế hoạch đang có"
EX_DATE_AHEAD_DAYS = 10


def _now() -> datetime:
    return datetime.now()


@dataclass
class Book:
    """Dữ liệu của MỘT lượt vẽ. plans/limits/sizing/sales = None khi file hỏng, câu lỗi ở `errors`."""
    warehouse: Path
    positions: list
    now: datetime
    covered: date               # phiên đáng lẽ đã có giá
    session: date               # phiên thật sự đem so
    shares: dict
    quotes: dict
    values: dict
    sectors: dict
    plans: "dict | None"
    limits: "dict | None"
    sizing: "dict | None"
    sales: "list | None"
    errors: dict
    effs: dict
    active: set                 # mã có kế hoạch của lần giữ hiện tại
    alerts: dict
    quote: Callable
    eff: Callable


def _newest_session(tickers: tuple, warehouse, covered: date) -> date:
    """Phiên mới nhất kho có, xét mã đang giữ rồi tới rổ VN30: giữ đúng một mã đang đứng giá thì phiên
    không được lùi theo mã đó, còn chưa sync/ngày lễ thì mọi mã đều thiếu và phải lùi cả trang."""
    import vnstock_vn30
    best = None
    for tk in (*tickers, *vnstock_vn30.status(allow_fetch=False)["members"]):
        q = h.quote(tk, warehouse, covered)
        if q and q["last_date"] == covered:
            return covered
        if q and (best is None or q["last_date"] > best):
            best = q["last_date"]
    return best or covered


def load_book(st, warehouse: Path, positions: list[dict]) -> Book:
    from vnstock_rollup import session_covered_at
    cache = getattr(st, "cache_data", None)

    def cached(fn, ttl=60):
        return cache(ttl=ttl, show_spinner=False)(fn) if cache else fn

    now, quote, eff = _now(), cached(h.quote), cached(h.effective_stop)
    data, errors = {}, {}
    for name, what, read in (("holding_plans", "kế hoạch", h.load_plans),
                             ("holding_limits", "ngưỡng", h.load_limits),
                             ("sizing_config", "vốn và ngưỡng", lambda _: h.load_sizing()),
                             ("sales_history", "sổ bán", h.load_sales)):
        try:
            data[name] = read(warehouse)
        except (OSError, ValueError) as e:
            data[name] = None
            errors[name] = (f"Không đọc được file {what} `{name}.json` ({e}). Đã khoá phần này để không "
                            f"ghi đè: sửa hoặc khôi phục file trong `{warehouse / '_meta'}` (Dropbox: "
                            "lịch sử phiên bản) rồi tải lại trang.")
    plans = data["holding_plans"]
    shares = h.shares_by_ticker(positions)
    covered = session_covered_at(now)
    session = cached(_newest_session)(tuple(shares), warehouse, covered) if shares else covered
    quotes = {t: quote(t, warehouse, session) for t in shares}
    lots = {t: h.lots_of(positions, t) for t in shares}
    effs = {t: eff(t, (plans or {}).get(t), session, warehouse) for t in shares}
    return Book(
        warehouse=warehouse, positions=positions, now=now, covered=covered, session=session,
        shares=shares, quotes=quotes, values=h.lot_values(positions, quotes),
        sectors=cached(h.sector_map, 300)(warehouse), plans=plans, limits=data["holding_limits"],
        sizing=data["sizing_config"], sales=data["sales_history"], errors=errors, effs=effs,
        active={t for t in shares if h.plan_active((plans or {}).get(t), lots[t])},
        alerts={t: h.plan_alerts(t, (plans or {}).get(t), effs[t], quotes[t], session, lots[t])
                for t in shares},
        quote=quote, eff=eff)


# ── Dùng chung ───────────────────────────────────────────────────────────────

def price_unit_hint(ticker: str, price: float, warehouse: Path, what: str = "giá mua",
                    bought: float = 0.0) -> "str | None":
    """Câu gợi ý khi giá nhập (đồng) lệch ~1000 lần so với close cuối trong kho; None = hợp lệ
    hoặc không có gì để so. Kho chưa có mã ⇒ so với `bought` (giá mua, đồng): mức cắt gõ theo nghìn
    mà lưu được thì không bao giờ báo. Không tự sửa: chỉ user biết mình định gõ gì."""
    from vnstock_networth import _close_series
    from vnstock_price_units import normalize_live_price
    series = _close_series(ticker, 365, prices_dir=warehouse / "prices")     # nghìn đồng
    last = series[-1][1] * 1000 if series else bought
    fixed = normalize_live_price(last, price)
    if fixed == price:
        return None
    ref = (f"giá đóng cửa {last:,.0f} đồng của {ticker} trong kho" if series else
           f"giá mua {last:,.0f} đồng của {ticker}, một trong hai số đang sai đơn vị")
    return (f"{what} {price:,.2f} đồng lệch khoảng 1,000 lần so với {ref}. Ô này nhập theo ĐỒNG — "
            f"có phải ý bạn là {fixed:,.0f}?")


def _say(st, block: str, level: str, text: str) -> None:
    """Để dành câu báo cho lượt vẽ này: callback mà vẽ thẳng thì chữ hiện ở đầu trang, xa nút bấm."""
    st.session_state.setdefault(f"pf_msg_{block}", []).append((level, text))


def _show(st, block: str) -> None:
    """Luôn chiếm đúng một chỗ, có câu báo hay không: số phần tử phía trên đổi thì Streamlit gập lại
    các expander bên dưới, đúng lúc người dùng cần sửa tiếp."""
    with st.container():
        for level, text in st.session_state.pop(f"pf_msg_{block}", []):
            getattr(st, level)(text)


def _why(e: Exception, what: str) -> str:
    return str(e) if isinstance(e, (h.StaleWrite, h.HalfWritten)) else f"{what}: {e}."


def _sig(*parts) -> str:
    return f"{zlib.crc32(json.dumps(parts, sort_keys=True, default=str).encode()):08x}"


def _iso(v) -> "date | None":
    try:
        return date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None


def _dmy(v) -> str:
    d = _iso(v)
    return f"{d:%d/%m/%Y}" if d else "—"


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _table(st, rows: list[dict], paint: "tuple[str, list] | None" = None, **layout) -> None:
    """Bảng một dòng mỗi dict; `paint` = (cột, [tên token màu | None] theo dòng)."""
    import pandas as pd
    df = pd.DataFrame(rows)
    if paint:
        column, tokens = paint
        df = df.style.apply(lambda _: [f"color: {_T[t]}" if t else "" for t in tokens],
                            subset=[column])
    st.dataframe(df, use_container_width=True, hide_index=True, **layout)


def conflict_warning(st, book: Book) -> None:
    if names := h.conflicted_copies(book.warehouse):
        st.warning(f"Dropbox để lại bản trùng của file danh mục: {', '.join(names)}. Hai máy đã cùng "
                   "ghi và một bên bị gạt ra: mở cả hai file để đối chiếu, xong thì xoá bản trùng.")


# ── Mức cắt lỗ ở form Thêm vị thế ────────────────────────────────────────────

def _plan_words(plan: dict, eff: dict) -> str:
    level = eff["stop"] or eff["original"]
    head = (f"mức cắt {h.price_text(level)} đặt {_dmy(plan['set_on'])}" if level
            else f"không đặt mức, ghi ngày {_dmy(plan['set_on'])}")
    return head + (f" ({plan['reason']})" if plan.get("reason") else "")


def _ex_date_note(book: Book, ticker: str) -> str:
    """Mức sắp gõ theo giá nào. Ngày quyền chen giữa bar cuối và hôm nay: `plan_anchor` coi đó là giá
    SAU điều chỉnh. Ngày quyền sắp tới: app sẽ tự chia, gõ sẵn mức của ngày mai là bị chia hai lần."""
    today = book.now.date()

    def days(events) -> str:
        return ", ".join(f"{d:%d/%m}" for d in sorted({e["ex_date"] for e in events}))
    q, notes = book.quote(ticker, book.warehouse, today - timedelta(days=1)), []
    if q and (past := vnstock_events.price_events(ticker, q["last_date"], today)):
        notes.append(f"{ticker} có ngày không hưởng quyền {days(past)}: gõ mức cắt theo giá SAU điều chỉnh.")
    ahead = vnstock_events.price_events(ticker, today, today + timedelta(days=EX_DATE_AHEAD_DAYS))
    if read := [e for e in ahead if event_kind(e["title"])]:
        notes.append(f"{ticker} không hưởng quyền {days(read)}: gõ mức theo giá hôm nay, app tự quy đổi "
                     "sau ngày đó.")
    if unread := [e for e in ahead if not event_kind(e["title"])]:
        notes.append(f"{ticker} có sự kiện {days(unread)}, app chưa đọc được tỉ lệ: gõ mức theo giá hôm nay, "
                     "qua ngày đó xem lại mức.")
    return " ".join(notes)


def exit_inputs(st, book: Book, ticker: str, qty: float, price: float, day) -> dict:
    """Hai ô mức cắt lỗ + dòng rủi ro sống của form Thêm vị thế; kết quả đưa cho `save_exit`."""
    if st.session_state.pop("pf_exit_reset", False):
        st.session_state["pf_stop"], st.session_state["pf_reason"] = 0.0, ""
    stop = st.number_input("Giá cắt lỗ (VND, không bắt buộc)", min_value=0.0, step=100.0,
                           format="%.0f", key="pf_stop", help="0 = không đặt.")
    reason = " ".join(st.text_input("Lý do, một dòng", key="pf_reason").split())

    plan = (book.plans or {}).get(ticker)
    lots = h.lots_of(book.positions, ticker) + [{"ticker": ticker, "buy_date": str(day)}]
    active = h.plan_active(plan, lots)
    eff = book.eff(ticker, plan, book.session, book.warehouse)
    level = eff["stop"] or eff["original"]
    replace = False
    if active:
        st.caption(f"{ticker} đang có kế hoạch: {_plan_words(plan, eff)}. Kế hoạch áp dụng cho cả mã, "
                   "lô này dùng chung.")
        if eff["review"]:
            st.caption(f"{_cap(eff['note'])}.")
        if stop and round(stop) != round(level or 0):
            replace = st.checkbox(_REPLACE_LABEL, key=f"pf_replace_{ticker}")
    elif plan:
        st.caption(f"{ticker} có kế hoạch từ lần giữ trước: {_plan_words(plan, eff)}. Kế hoạch đó không "
                   "áp dụng cho lô này, muốn dùng lại thì nhập mức ở ô trên.")
    if ticker and stop and (note := _ex_date_note(book, ticker)):
        st.caption(note)
    if book.sizing is None or book.limits is None:
        if ticker:
            st.caption("Không đọc được file ngưỡng nên chưa tính được rủi ro của lệnh này.")
    elif line := h.risk_line(ticker, qty, price, stop or (level if active else None), book.sizing,
                             book.values, book.sectors,
                             adv=(book.quote(ticker, book.warehouse, book.session) or {}).get("adv20"),
                             max_sector_pct=book.limits["max_sector_pct"]):
        st.caption(line)
    return {"ticker": ticker, "price": price, "stop": stop, "reason": reason, "on_disk": plan,
            "old": plan if active else None, "eff": eff, "level": level, "replace": replace}


def reset_exit_inputs(st) -> None:
    """Lượt sau xoá trắng hai ô mức cắt: để nguyên thì mã thêm kế tiếp thừa hưởng mức của mã trước."""
    st.session_state["pf_exit_reset"] = True


def save_exit(st, book: Book, form: dict) -> bool:
    """Lưu kế hoạch đi kèm vị thế sắp thêm. False = đã báo lý do, ĐỪNG thêm vị thế: có vị thế mà
    mức cắt rơi mất thì người dùng tưởng đang được canh."""
    ticker, stop, old, eff = form["ticker"], form["stop"], form["old"], form["eff"]
    reason = form["reason"]
    if not stop and not reason:
        return True
    if book.plans is None:
        st.error("Chưa lưu: không đọc được file kế hoạch nên chưa đặt được mức cắt. Để trống giá cắt lỗ "
                 "và lý do nếu chỉ muốn thêm vị thế.")
        return False
    if stop and (hint := price_unit_hint(ticker, stop, book.warehouse, "giá cắt lỗ", form["price"])):
        st.warning(f"Chưa lưu — {hint}")
        return False
    same = bool(stop) and round(stop) == round(form["level"] or 0)
    if old and (not stop or same and not eff["review"]):     # đang nhờ xem lại: gõ đúng số đó là xác nhận
        if reason in ("", old.get("reason")):
            return True
        st.warning(f"Chưa lưu — {ticker} đã có kế hoạch: sửa lý do ở mục Sửa kế hoạch, hoặc xoá trống ô lý "
                   "do rồi bấm lại.")
        return False
    if old and not same and not form["replace"]:
        st.warning(f"Chưa lưu — {ticker} đang có {_plan_words(old, eff)}. Tick “{_REPLACE_LABEL}” để dùng "
                   "mức mới, hoặc để giá cắt lỗ bằng 0 để giữ mức cũ.")
        return False
    today = _now().date()
    plan = h.make_plan(old, stop=stop, shown_stop=eff["stop"] if old else None,
                       reason=reason or (old or {}).get("reason", ""),
                       order_placed=bool(old and old.get("order_placed")),
                       order_expires=(old or {}).get("order_expires"), today=today,
                       anchor=h.plan_anchor(ticker, book.warehouse, today),
                       restate_ok=not eff["review"])
    if old and old.get("order_placed"):
        plan["order_on"] = None      # form này không hỏi về lệnh: lệnh cũ còn theo mức cũ, phải kiểm lại
    try:
        h.save_plan(book.warehouse, ticker, plan, form["on_disk"])
    except (OSError, ValueError) as e:
        st.error(_why(e, "Không ghi được kế hoạch") + " Vì vậy chưa thêm vị thế.")
        return False
    return True


# ── Kế hoạch thoát ───────────────────────────────────────────────────────────

_ALERT_TEXT = {"below": "{}", "no_bar_stop": "chưa so được mức cắt: {}",
               "unknown": "chưa so được mức cắt: {}", "recheck_order": "kiểm lại lệnh: {}",
               "expiring": "lệnh sắp {}"}


def _status(book: Book, ticker: str) -> str:
    plan, eff, alerts = book.plans.get(ticker), book.effs[ticker], book.alerts[ticker]
    if ticker not in book.active:
        return "Chưa đặt mức cắt" + (
            f"; kế hoạch từ lần giữ trước chưa áp dụng ({_plan_words(plan, eff)})" if plan else "")
    parts = []
    if eff["status"] == "none":
        parts.append("không đặt mức")
    elif not {"below", "no_bar_stop", "unknown"} & {a["kind"] for a in alerts}:
        close = book.quotes[ticker]["close"] * 1000
        parts.append(f"đóng cửa {h.price_text(close)}, không dưới mức cắt")
    if eff["status"] == "ok" and eff["review"]:
        parts.append("cần xem lại mức cắt")
    for a in alerts:
        fmt = _ALERT_TEXT.get(a["kind"]) or ("lệnh {}" if a["expires"] else "{}")      # no_order
        parts.append(fmt.format(a["text"]))
    return _cap("; ".join(parts))


def _order_doubt(alerts: list[dict]) -> "dict | None":
    """Dòng khiến lệnh đã tick phải kiểm lại: có nghi ngờ, hoặc đã hết hạn."""
    return next((a for a in alerts if a["kind"] == "recheck_order"
                 or (a["kind"] == "no_order" and a["expires"])), None)


def _order_cell(plan: dict, alerts: list[dict]) -> str:
    if not plan.get("order_placed"):
        return "Chưa đặt"
    if doubt := _order_doubt(alerts):
        return "Hết hạn" if doubt["kind"] == "no_order" else "Cần kiểm lại"
    return f"Đã đặt {_iso(plan['order_on']):%d/%m}"


def _flag_cell(flags: dict, ticker: str) -> str:
    row = flags["rows"][ticker]
    if not row["known"]:
        return f"chưa kiểm được: {row['why']}"
    return (row["label"] or "không có cờ") + (f" ({_dmy(row['as_of'])})" if row["as_of"] else "")


def render_plans(st, book: Book) -> None:
    ui.section("Kế hoạch thoát")
    _show(st, "plan")
    if book.plans is None:
        st.error(book.errors["holding_plans"])
        return
    with st.container():
        _plan_table(st, book)
    with st.expander("Sửa kế hoạch"):
        ticker = st.selectbox("Mã", options=[None, *book.shares], key="pf_plan_select",
                              placeholder="Chọn mã", format_func=lambda t: t or "Chọn mã")
        if ticker is not None:
            _plan_form(st, book, ticker)


def _plan_table(st, book: Book) -> None:
    flags = vnstock_exchange_status.view(book.warehouse, list(book.shares), book.session)
    rows, colors = [], []
    is_below = {t: any(a["kind"] == "below" for a in book.alerts[t]) for t in book.shares}
    for t in sorted(book.shares, key=lambda t: not is_below[t]):
        plan = book.plans.get(t) if t in book.active else None
        level = plan and (book.effs[t]["stop"] or book.effs[t]["original"])
        rows.append({
            "Mã": t, "Mức cắt (nghìn)": h.price_text(level) if level else "—",
            "Tình trạng": _status(book, t),
            **({"Cờ của Sở": _flag_cell(flags, t)} if flags["active"] else {}),
            "Lệnh ở CTCK": _order_cell(plan, book.alerts[t]) if plan else "—",
            "Hết hạn": _dmy((plan or {}).get("order_expires")),
            "Đặt ngày": _dmy(plan["set_on"]) if plan else "—",
            "Lý do": (plan or {}).get("reason") or "—"})
        colors.append("down" if is_below[t] else
                      "warn" if book.alerts[t] or (plan and book.effs[t]["review"]) else None)
    # Streamlit chỉ cho chữ xuống dòng trong ô khi hàng cao hơn 64px; để thấp thì câu cảnh báo bị cắt đuôi.
    _table(st, rows, ("Tình trạng", colors), row_height=66, height="content", column_config={
        c: st.column_config.Column(width=w)
        for c, w in (("Lý do", 120), ("Tình trạng", 320), ("Cờ của Sở", 150))})
    st.caption(f"So với giá đóng cửa phiên {book.session:%d/%m}." if book.session == book.covered else
               f"Kho chưa có giá phiên {book.covered:%d/%m}, bảng này so với phiên {book.session:%d/%m}.")
    for t in book.shares:
        if t in book.active and book.effs[t]["status"] == "ok" and (note := book.effs[t]["note"]):
            original = h.price_text(book.effs[t]["original"])
            st.caption(f"{t}: " + (f"mức gốc {original}, " if original not in note else "") + f"{note}.")
    if not flags["active"]:
        st.caption(f"Cờ của Sở (kiểm soát, hạn chế giao dịch…) {next(iter(flags['rows'].values()))['why']}.")
    elif flags["error"]:
        st.caption(f"Cờ của Sở: {flags['error']}.")


def _plan_form(st, book: Book, ticker: str) -> None:
    on_disk, eff, active = book.plans.get(ticker), book.effs[ticker], ticker in book.active
    level, base = eff["stop"] or eff["original"], on_disk if active else None
    if on_disk and not active:
        st.caption(f"{ticker} có kế hoạch từ lần giữ trước: {_plan_words(on_disk, eff)}. App không tự áp "
                   "dụng lại.")
        if st.checkbox("Dùng lại kế hoạch cũ", key=f"pf_plan_reuse_{ticker}"):
            base = on_disk
    doubt = _order_doubt(book.alerts[ticker])
    if eff["review"] and active:
        st.caption(f"{_cap(eff['note'])}. Đúng mức rồi thì bấm Lưu kế hoạch để xác nhận.")
    if note := _ex_date_note(book, ticker):
        st.caption(note)

    key = f"pf_plan_{ticker}_{_sig(on_disk, level, doubt and doubt['text'], base is None)}"
    base = base or {}
    st.number_input("Giá cắt lỗ (VND)", min_value=0.0, step=100.0, format="%.0f", key=f"{key}_stop",
                    value=float(level or 0) if base else 0.0, help="0 = không đặt mức.")
    st.text_input("Lý do, một dòng", value=base.get("reason") or "", key=f"{key}_reason")
    if doubt:
        st.caption(f"Lệnh cần kiểm lại: {doubt['text']}. Kiểm hoặc đặt lại ở công ty chứng khoán xong thì "
                   "tick lại ô dưới.")
    placed = st.checkbox("Đã đặt lệnh cắt lỗ ở công ty chứng khoán", key=f"{key}_placed",
                         value=bool(active and base.get("order_placed") and not doubt))
    expires = _iso(base.get("order_expires")) if active else None
    st.date_input("Lệnh hết hạn ngày (để trống nếu không có hạn)", key=f"{key}_expires", format="DD/MM/YYYY",
                  value=None if expires and expires <= book.session else expires, disabled=not placed)
    st.button("Lưu kế hoạch", key="pf_plan_save", on_click=_save_plan, args=(st, book, ticker, key))
    if on_disk:
        st.button("Bỏ kế hoạch", key="pf_plan_drop", on_click=_drop_plan, args=(st, book, ticker))


def _save_plan(st, book: Book, ticker: str, key: str) -> None:
    state = st.session_state
    if f"{key}_stop" not in state:            # bấm đúp: Streamlit gọi lại callback của form đã lưu xong
        return
    on_disk, eff, today = book.plans.get(ticker), book.effs[ticker], _now().date()
    old = on_disk if ticker in book.active else None
    stop, placed = state[f"{key}_stop"], state[f"{key}_placed"]
    expires = state[f"{key}_expires"]
    bought = max((p.get("buy_price") or 0 for p in h.lots_of(book.positions, ticker)), default=0)
    if stop and (hint := price_unit_hint(ticker, stop, book.warehouse, "giá cắt lỗ", bought)):
        return _say(st, "plan", "warning", f"Chưa lưu — {hint}")
    if placed and expires and expires < today:
        return _say(st, "plan", "warning", f"Chưa lưu — Ngày hết hạn {_dmy(expires)} đã qua.")
    plan = h.make_plan(old, stop=stop, shown_stop=eff["stop"], reason=state[f"{key}_reason"],
                       order_placed=placed, order_expires=expires, today=today,
                       anchor=h.plan_anchor(ticker, book.warehouse, today),
                       restate_ok=not eff["review"],
                       order_recheck=_order_doubt(book.alerts[ticker]) is not None,
                       held_qty=book.shares[ticker])
    if plan is None and not old:
        return _say(st, "plan", "warning", "Chưa lưu — chưa nhập mức cắt, lý do hay lệnh nào.")
    try:
        h.save_plan(book.warehouse, ticker, plan, on_disk)
    except (OSError, ValueError) as e:
        return _say(st, "plan", "error", _why(e, "Chưa lưu được kế hoạch"))
    if plan is None:
        return _say(st, "plan", "success", f"Đã bỏ kế hoạch của {ticker}.")
    _say(st, "plan", "success", f"Đã lưu kế hoạch của {ticker}.")
    if plan["order_placed"] and not plan["order_on"]:
        _say(st, "plan", "warning", "Mức cắt vừa đổi, lệnh ở công ty chứng khoán cũng phải sửa. Sửa xong "
                                    "thì tick lại ô đã đặt lệnh.")


def _drop_plan(st, book: Book, ticker: str) -> None:
    try:
        h.save_plan(book.warehouse, ticker, None, book.plans.get(ticker))
    except (OSError, ValueError) as e:
        return _say(st, "plan", "error", _why(e, "Chưa bỏ được kế hoạch"))
    _say(st, "plan", "success", f"Đã bỏ kế hoạch của {ticker}.")


# ── Quyền mua, người nội bộ đăng ký bán ─────────────────────────────────────

def _rights_and_insiders(st, book: Book) -> None:
    """Còn hạn hay không xét theo HÔM NAY; đã kiểm hay chưa xét theo phiên đem so như cờ của Sở. Cột quan trọng
    đứng trước vì điện thoại chỉ thấy ba cột đầu."""
    got, today = feed.view(book.warehouse, book.positions, book.sales or [], book.session), book.now.date()
    if not got["active"]:
        if book.positions:
            st.caption("Hạn quyền mua và người nội bộ đăng ký bán "
                       + (feed.NOT_ON if feed.enabled() else f"đang tắt ({feed.ENV_SWITCH}=0)") + ".")
        return
    if rights := [r for r in got["rights"] if r["sub_end"] >= today.isoformat()]:
        ui.section("Quyền mua còn hạn")
        _table(st, [_right_row(r, today) for r in rights])
        st.caption("Không làm gì là mất quyền. Công ty chứng khoán thường khoá sớm hơn 1–2 ngày, hỏi lại hạn "
                   "của họ.")
    if insiders := [r for r in got["insiders"] if r["to"] >= today.isoformat()]:
        ui.section("Người nội bộ đăng ký bán")
        _table(st, [{"Mã": r["symbol"], "Người đăng ký bán": _who(r), "Số lượng (cp)": f"{r['quantity']:,}",
                     "Từ ngày": _dmy(r["from"]), "Đến ngày": _dmy(r["to"]), "Công bố": _dmy(r["public_date"])}
                    for r in sorted(insiders, key=lambda r: r["to"])],
               row_height=66, column_config={"Người đăng ký bán": st.column_config.Column(width=280)})
    if got["error"]:
        st.warning(f"{_cap(got['error'])}. Quyền mua và người nội bộ đăng ký bán ở trang này có thể thiếu.")
    if got["skipped"]:
        st.caption(f"Chưa hỏi người nội bộ đăng ký bán của {', '.join(got['skipped'])}: mỗi tối chỉ hỏi được "
                   f"{feed.MAX_TICKERS} mã.")
    if book.sales is None:
        st.caption("Không đọc được sổ bán: quyền mua của cổ phiếu đã bán có thể thiếu ở đây.")


def _right_row(r: dict, today: date) -> dict:
    # 100 cp với tỉ lệ 1:0.29 là 28.999999999999996 theo số thực dấu phẩy động, không phải 28 cp
    buy, end = int(r["shares"] * r["ratio_earn"] / r["ratio_own"] + 1e-6), r["transfer_end"]
    sell_by = "chưa rõ" if not end else _dmy(end) if end >= today.isoformat() else f"đã hết ({_dmy(end)})"
    return {"Mã": r["symbol"], "Hạn đăng ký": _dmy(r["sub_end"]), "Hạn bán quyền": sell_by,
            "Số tiền cần (đồng)": f"{buy * r['price']:,.0f}", "Số cp được mua": f"{buy:,}",
            "Giá mua (đồng)": f"{r['price']:,.0f}", "Tỉ lệ": f"{r['ratio_own']:,g}:{r['ratio_earn']:,g}"}


# ── Kiểm tra tập trung + ngưỡng ─────────────────────────────────────────────

def _limit_cell(book: Book, key: str, limit: float) -> str:
    """Số người dùng chưa từng đổi phải ghi là mặc định, đừng gọi là số "bạn đặt"."""
    from vnstock_strategy import _SIZING_DEFAULTS
    touched = any(c.get("key") == key for c in book.limits["changes"])
    default = not touched and limit == _SIZING_DEFAULTS.get(key, limit)
    return f"{limit:,.1f}%" + (" (mặc định)" if default else "")


_LIMIT_OF = {"ticker": "max_position_pct", "sector": "max_sector_pct", "cash": "min_cash_pct"}


def render_concentration(st, book: Book) -> None:
    """Quyền mua đứng ở đầu hàm này vì trang gọi nó cả khi danh mục đã bán hết (vẫn còn quyền) và khi file kế
    hoạch hỏng."""
    with st.container():
        _rights_and_insiders(st, book)
    ui.section("Kiểm tra tập trung" if book.positions else "Vốn và ngưỡng")
    _show(st, "limits")
    broken = [book.errors[n] for n in ("holding_limits", "sizing_config") if n in book.errors]
    for text in broken:
        st.error(text)
    if broken:
        return
    if book.positions:
        with st.container():
            _checks(st, book)
    with st.expander("Vốn, tiền mặt và ngưỡng"):
        _limits_form(st, book)


def _checks(st, book: Book) -> None:
    adv = {t: q and q["adv20"] for t, q in book.quotes.items()}
    result = h.concentration(book.values, book.shares, adv, book.sectors, book.sizing, book.limits,
                             h.cash_state(book.limits, book.positions))
    rows, colors, notes = [], [], []
    for r in result["rows"]:
        if r["key"] == "liquidity":
            if r["status"] == "pass":
                continue
            now, limit = f"{r['name']} {r['value'] or 0:,.1f} phiên", "1.0 phiên"
        else:
            now = f"{r['name']} {r['value'] or 0:,.1f}%"
            limit = _limit_cell(book, _LIMIT_OF[r["key"]], r["limit"])
        rows.append({
            "Kiểm tra": r["label"],
            "Kết quả": {"pass": "Đạt", "unknown": "Chưa đủ dữ liệu"}.get(r["status"]) or (
                "Thấp hơn ngưỡng" if r["key"] == "cash" else "Vượt"),
            "Hiện tại": "chưa biết" if r["value"] is None else now.strip(), "Ngưỡng bạn đặt": limit})
        colors.append({"fail": "down", "unknown": "warn"}.get(r["status"]))
        no_sector = r["key"] == "sector" and any(
            book.sectors.get(t, "Khác") == "Khác" for t in book.values)
        if r["status"] == "unknown" or r["key"] == "liquidity" or no_sector:
            notes.append(r["text"])
    _table(st, rows, ("Kết quả", colors))

    total = result["total"] / 1e6
    st.caption(f"Phần trăm tính trên cổ phiếu + tiền mặt: {total:,.1f} triệu đồng."
               if result["basis"] == "cash" else
               f"Phần trăm tính trên riêng phần cổ phiếu {total:,.1f} triệu đồng, chưa có tiền mặt.")
    if unpriced := [t for t, q in book.quotes.items() if not q]:
        notes.append(f"{', '.join(unpriced)} chưa có giá trong kho, tính theo giá mua.")
    for note in notes:
        st.caption(note)
    nav = book.sizing["nav_million"]
    if nav and result["basis"] == "cash" and abs(nav - total) > 0.1 * total:
        st.caption(f"Vốn đã ghi {nav:,.1f} triệu, cổ phiếu + tiền mặt đang là {total:,.1f} triệu: lệch hơn "
                   "10%, ghi lại vốn thì mức rủi ro mỗi lệnh mới đúng.")


def _limits_form(st, book: Book) -> None:
    limits, sizing = book.limits, book.sizing
    shown = {"nav_million": sizing["nav_million"] or 0.0, "cash_million": limits["cash_million"],
             **{k: sizing.get(k, limits.get(k)) for k in h.LIMIT_LABELS if k != "nav_million"}}
    key = f"pf_lim_{_sig(shown, limits['cash_at'])}"
    st.caption("Để vốn bằng 0 là chưa ghi. Tiền mặt để trống là chưa ghi, 0 là không còn tiền mặt.")
    fields = [("nav_million", 50.0), ("cash_million", 1.0), ("risk_pct", 0.1), ("max_position_pct", 5.0),
              ("max_sector_pct", 5.0), ("min_cash_pct", 1.0), ("max_adv_pct", 5.0)]
    columns = [*st.columns(4), *st.columns(3)]
    for column, (name, step) in zip(columns, fields):
        with column:
            st.number_input(h.LIMIT_LABELS.get(name, _CASH_LABEL), value=shown[name], step=step,
                            format="%.1f", key=f"{key}_{name}")
    known = limits["cash_million"] is not None
    if known and h.cash_state(limits, book.positions)[0] is None:
        st.checkbox(f"Tiền mặt {limits['cash_million']:,.1f} triệu vẫn đúng với danh mục hiện tại",
                    key=f"{key}_cash_ok")
    st.button("Lưu", key="pf_lim_save", on_click=_save_limits, args=(st, book, key, shown))
    if known:
        st.button("Xoá số tiền mặt đã ghi", key="pf_lim_cash_clear", on_click=_write_limits,
                  args=(st, book, {"cash_million": None}))
    if limits["changes"]:
        st.caption("Các lần đổi ngưỡng, mới nhất ở trên:")
        _table(st, [{"Ngày": _dmy(c.get("at")), "Ngưỡng": c.get("label"),
                     **{head: "chưa ghi" if c.get(k) is None else f"{c[k]:,.1f}"
                        for head, k in (("Cũ", "old"), ("Mới", "new"))}}
                    for c in reversed(limits["changes"])])


def _save_limits(st, book: Book, key: str, shown: dict) -> None:
    """Chỉ gửi ô người dùng ĐÃ sửa: ô khác có thể vừa được máy kia đổi, còn tiền mặt mà gửi lại số cũ
    là lén xác nhận nó vẫn đúng."""
    state = st.session_state
    changed = {k: v for k in shown if (v := state.get(f"{key}_{k}", shown[k])) != shown[k]}
    if "cash_million" not in changed and state.get(f"{key}_cash_ok"):
        changed["cash_million"] = shown["cash_million"]
    if not changed:
        return _say(st, "limits", "info", "Không có số nào thay đổi.")
    _write_limits(st, book, changed)


def _write_limits(st, book: Book, changed: dict) -> None:
    own = {k: v for k, v in changed.items() if k in ("max_sector_pct", "min_cash_pct", "cash_million")}
    try:
        h.save_limits(book.warehouse, positions=book.positions, now=_now(), **own,
                      sizing={k: v for k, v in changed.items() if k not in own})
    except (OSError, ValueError) as e:
        return _say(st, "limits", "error", _why(e, "Chưa lưu"))
    _say(st, "limits", "success",
         f"Đã lưu: {', '.join(h.LIMIT_LABELS.get(k, _CASH_LABEL) for k in changed)}.")


# ── Bán / Đã bán ─────────────────────────────────────────────────────────────

def render_sell(st, book: Book, lot_label: Callable) -> None:
    ui.section("Bán", "Mỗi lần ghi bán chỉ trừ MỘT lô. Bán nhiều lô thì ghi riêng từng lô.")
    _show(st, "sale")
    if book.sales is None:
        st.caption("Không đọc được sổ bán (xem mục Đã bán) nên chưa ghi bán được.")
        return
    idx = st.selectbox("Lô cần bán", options=[None, *range(len(book.positions))], key="pf_sell_select",
                       placeholder="Chọn lô", format_func=lambda i: "Chọn lô" if i is None else lot_label(i))
    if idx is None:
        return
    lot = book.positions[idx]
    key = f"pf_sell_{idx}_{_sig(lot)}"
    columns = st.columns(4)
    with columns[0]:
        st.number_input("Số lượng bán (cp)", value=int(lot["quantity"]), step=100, key=f"{key}_qty")
    with columns[1]:
        st.number_input("Giá bán (VND)", min_value=0.0, value=0.0, step=100.0, format="%.0f",
                        key=f"{key}_price")
    with columns[2]:
        st.date_input("Ngày bán", value=book.now.date(), format="DD/MM/YYYY", key=f"{key}_date")
    with columns[3]:
        st.selectbox("Lý do bán", options=h.SELL_REASONS, index=None, placeholder="Chọn lý do",
                     key=f"{key}_reason")
    st.button("Ghi bán", key="pf_sell_btn", on_click=_sell,
              args=(st, book, idx, key, list(map(dict, book.positions))))


def _sell(st, book: Book, idx: int, key: str, expected: list[dict]) -> None:
    """`expected` = cả danh mục lúc vẽ: bấm đúp hay máy kia vừa đổi thì dòng `idx` có thể đã là lô
    khác ⇒ `record_sale` từ chối."""
    state = st.session_state
    if f"{key}_qty" not in state:
        return
    lot, price, reason = expected[idx], state[f"{key}_price"], state[f"{key}_reason"]
    if missing := [n for n, ok in (("giá bán", price), ("lý do", reason)) if not ok]:
        return _say(st, "sale", "warning", f"Chưa ghi — còn thiếu: {', '.join(missing)}.")
    if hint := price_unit_hint(lot["ticker"], price, book.warehouse, "giá bán", lot["buy_price"] or 0):
        return _say(st, "sale", "warning", f"Chưa ghi — {hint}")
    try:
        sale = h.make_sale(lot, quantity=state[f"{key}_qty"] or 0, price=price,
                           sell_date=state[f"{key}_date"], reason=reason, now=_now())
    except ValueError as e:
        return _say(st, "sale", "warning", f"Chưa ghi — {e}")
    try:
        warning = h.record_sale(book.warehouse, idx, expected, sale)
    except h.StaleWrite as e:
        state["pf_sell_select"] = None
        return _say(st, "sale", "error", f"{e} Nếu vừa bấm hai lần thì xem bảng Đã bán trước.")
    except (OSError, ValueError) as e:
        return _say(st, "sale", "error", _why(e, "Chưa ghi bán, danh mục giữ nguyên"))
    state["pf_sell_select"] = None
    _say(st, "sale", "success", f"Đã ghi bán {sale['quantity']:,} cp {sale['ticker']}, lãi/lỗ trước phí "
                                f"{sale['pnl_vnd']:+,.0f} đồng.")
    if warning:
        _say(st, "sale", "warning", warning)


def render_sales(st, book: Book, events_of: Callable) -> None:
    ui.section("Đã bán")
    _show(st, "sale")                # vừa bán lô cuối cùng: khối Bán không còn được vẽ
    if book.sales is None:
        st.error(book.errors["sales_history"])
        return
    if not book.sales:
        st.caption("Chưa ghi lần bán nào.")
        return
    try:
        rows, marked = _sales_rows(book.sales, events_of)
    except (KeyError, TypeError, ValueError) as e:         # dòng sửa tay thiếu hoặc sai kiểu
        st.error(f"Sổ bán `sales_history.json` có dòng thiếu hoặc sai dữ liệu ({type(e).__name__}: {e}), "
                 "chưa vẽ được bảng này. Sửa dòng đó rồi tải lại trang.")
        return
    _table(st, rows)
    if marked:
        names = ", ".join(f"{t} ({', '.join(days)})" for t, days in marked.items())
        st.caption(f"⚠ {names}: có chia tách, thưởng hoặc quyền giữa ngày mua và ngày bán, số lượng và giá "
                   "mua chưa quy đổi nên lãi/lỗ có thể sai.")


def _sales_rows(sales: list[dict], events_of: Callable) -> "tuple[list[dict], dict]":
    """(dòng bảng, mới nhất trước; {mã: ngày quyền nằm giữa mua và bán})."""
    rows, marked = [], {}
    for s in sorted(sales, key=lambda s: (str(s["sell_date"]), str(s.get("at"))), reverse=True):
        ratio_days, _ = events_of(s["ticker"], s.get("buy_date"), s["sell_date"])
        if ratio_days:
            marked.setdefault(s["ticker"], []).extend(d for d in ratio_days
                                                      if d not in marked.get(s["ticker"], []))
        pct = s.get("pnl_pct")
        rows.append({
            "Ngày bán": _dmy(s["sell_date"]), "Mã": s["ticker"], "Số lượng": f"{s['quantity']:,}",
            "Giá mua": f"{s['buy_price']:,.0f}", "Giá bán": f"{s['price']:,.0f}",
            "Lãi/lỗ trước phí": f"{s['pnl_vnd']:+,.0f}",
            "%": ("⚠ " if ratio_days else "") + ("—" if pct is None else f"{pct:+.2f}%"),
            "Lý do": s.get("reason") or "—"})
    return rows, marked
