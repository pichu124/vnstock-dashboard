"""Tin tối "Danh mục": một tin Telegram ngắn mỗi phiên về các mã đang giữ và các cảnh báo giá đã đặt.

Bước `holdings-note` của `run.py all`, sau `test` và trước brief: brief hỏng thì tin này vẫn tới.
Luật mức cắt lỗ, lệnh và tập trung nằm ở `vnstock_holdings`, trang Danh mục dùng chung; ở đây chỉ
chọn dòng, xếp thứ tự và gửi.

- Thứ tự: tiêu đề, "Cổ phiếu ở giữa", "Cần quyết định", "Vừa đổi", "Sắp tới", thông tin. Quá `MAX_LINES`
  thì bỏ dòng "Cổ phiếu ở giữa" trước, rồi cắt từ dưới lên và nói còn bao nhiêu dòng; "Cần quyết định"
  không bao giờ bị cắt, tin dài hơn `MAX_LINES` cũng chịu.
- Chưa so được thì nói tên mã và lý do. Câu yên ổn (`_CLEAR`) chỉ có khi đã so được thật và không còn mức
  nào của người dùng bị bỏ ngoài.
- Danh mục trống thì chỉ gửi khi có dòng cảnh báo giá hoặc quyền mua (`_Ctx.speak`).
- Giá phiên chưa chốt (🧩 giữa ngày) thì không gửi, không đóng dấu: lượt tối mới là tin của phiên.
  Chỉ một mã đang giữ không lấy được giá thì vẫn gửi, riêng mã đó ghi "chưa có giá chốt".
- Mỗi mã có mốc riêng "đã so mức cắt lỗ tới phiên nào" (`checked`), chỉ dời khi so được thật: chưa có
  giá, file hỏng, máy tắt hay Telegram hỏng thì tin sau so bù từ mốc đó.
- KHÔNG in số lượng, giá vốn, giá trị, vốn, tiền mặt của người dùng. Được in giá đóng cửa, mức cắt, phần
  trăm, khối lượng người nội bộ đã công bố.
- `_meta/holdings_note.json` vừa là dấu "phiên này đã gửi" vừa là nền để biết cái gì VỪA đổi. Dòng
  bị cắt khỏi tin thì nền của nó giữ như cũ (`_Ctx.undo`), tối sau nói lại.
- Thêm một loại dòng mới = một hàm `_…_lines(ctx) -> {nhóm: [dòng]}` + một dòng trong `_SOURCES`.

Tắt: VNSTOCK_HOLDINGS_NOTE=0. Tay: `python run.py holdings-note [--dry-run] [--force]`.
"""
from __future__ import annotations

import shutil
import time
import traceback
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path

import vnstock_events
import vnstock_exchange_status
import vnstock_holdings as h
import vnstock_holdings_feed
import vnstock_holdings_lines as hl
import vnstock_price_alerts as pa
import vnstock_source_keys
import vnstock_vn30
from vnstock_basis_guard import read_pending
from vnstock_corp_ratio import event_kind, parse_event, without_repeats
from vnstock_exchange_map import HNX_MOVED, hnx_halted
from vnstock_ops_alerts import _short, enabled, machine_label
from vnstock_parquet_io import write_json_atomic
from vnstock_rollup import failed_tickers, get_hostname, prices_final, why_prices_not_final

ENV_SWITCH = "VNSTOCK_HOLDINGS_NOTE"
STATE_NAME = "holdings_note.json"
MAX_LINES = 10
MAX_BELOW = 4               # nhiều hơn thì 3 dòng đủ chữ + một dòng chỉ có tên
MAX_MISSED = 5              # mỗi mã so bù nhiều nhất ngần này phiên gần nhất
MAX_AHEAD = 3
AHEAD_DAYS = 7
SAME_STOP = 0.002           # kho rebase xong mức có thể lệch vài đồng vì làm tròn, không phải mức mới
SEND_TRIES = 3
SEND_PAUSE_S = 5
_NO_BASELINE = ("Không đọc được kết quả tối trước nên tối nay không so được cờ của Sở với hôm trước, không so bù được "
                "mức cắt lỗ các phiên trước, và có thể nhắc lại việc đã báo.")
_GROUPS = (("decide", "Cần quyết định"), ("changed", "Vừa đổi"), ("ahead", "Sắp tới"), ("info", ""))
# (mức cắt lỗ yên, cảnh báo giá yên) → câu ngay sau tiêu đề. "stocks" = chỉ VN-Index còn chờ số như mọi tối.
_CLEAR = {(True, False): "Không mã nào đóng cửa dưới mức cắt lỗ bạn đặt.",
          (True, True): "Không mã nào đóng cửa dưới mức cắt lỗ, không cảnh báo giá nào bị chạm.",
          (True, "stocks"): "Không mã nào đóng cửa dưới mức cắt lỗ, không cảnh báo giá cổ phiếu nào bị chạm.",
          (False, True): "Không cảnh báo giá nào bị chạm.",
          (False, "stocks"): "Không cảnh báo giá cổ phiếu nào bị chạm."}


@dataclass
class _Ctx:
    warehouse: Path
    session: date
    positions: list             # cả danh mục (tập trung, tiền mặt)
    lots: list                  # chỉ lô đã có trong phiên: chạy bù sáng hôm sau thì bỏ lô vừa mua
    quotes: dict
    state: dict                 # nền lần gửi trước
    mark: dict                  # nền mới; nguồn nào chưa biết thì để nguyên phần cũ
    today: date                 # ngày CHẠY: hạn quyền mua đếm từ đây, không từ phiên
    explained: set = field(default_factory=set)     # mã đã nói "chưa có giá" ở nhóm đầu
    final: bool = True          # False = giá giữa phiên, chỉ gửi khi --force
    unsure: dict = field(default_factory=dict)      # {mã: ngày bar cuối} khi bar đó có thể là bar dở
    grown: dict = field(default_factory=dict)       # {mã: [ngày GDKHQ, số lượng các lô trước đó, tỉ lệ]}
    undo: list = field(default_factory=list)        # [(dòng, hàm trả nền về như cũ khi dòng bị cắt)]
    not_final: set = field(default_factory=set)     # mã mà bar cuối trong kho có thể là bar dở
    alerts_told: list = field(default_factory=list)     # dòng cảnh báo giá đã in, gửi xong mới lưu dấu
    speak: bool = False         # có dòng đáng gửi dù danh mục trống


def _has_bar(q: "dict | None", session: date) -> bool:
    return bool(q) and q["last_date"] == session


def _why_no_bar(ctx: _Ctx, ticker: str) -> str:
    return ("chưa có giá chốt" if ctx.unsure.get(ticker) == ctx.session
            else h.no_bar_reason(ticker, ctx.quotes[ticker], ctx.session))


def _put_back(ctx: _Ctx, section: str, key: str) -> None:
    """Nền của `key` về như lần gửi trước."""
    ctx.mark[section].pop(key, None)
    if key in ctx.state[section]:
        ctx.mark[section][key] = ctx.state[section][key]


def _named(items: "list[tuple[str, str]]") -> str:
    """"SSI, VCB (hết hạn 25/12)": lý do đi riêng từng mã."""
    return ", ".join(t + (f" ({why})" if why else "") for t, why in items)


def _grouped(items: "list[tuple[str, str]]") -> str:
    """"MBS, PVS (nghỉ giao dịch …); SSI (…)": các mã cùng lý do gộp lại."""
    by_why: dict = {}
    for t, why in items:
        by_why.setdefault(_short(why, 120), []).append(t)
    return "; ".join(f"{', '.join(names)} ({why})" for why, names in by_why.items())


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:] + "."


# ── Tiêu đề ──────────────────────────────────────────────────────────────────

def _signed(pct: float) -> str:
    r = round(pct, 1)
    return f"{'−' if r < 0 else '+' if r > 0 else ''}{abs(r):,.1f}%"


def _events(ctx: _Ctx, ticker: str) -> list:
    """Sự kiện quyền chen giữa bar trước và phiên này: % đổi giá của mã không so được."""
    q = ctx.quotes[ticker]
    prev = (q["prev_date"] if _has_bar(q, ctx.session) else q["last_date"]) if q else None
    return vnstock_events.price_events(ticker, prev or ctx.session - timedelta(days=1), ctx.session)


def _session_text(ctx: _Ctx) -> str:
    return f"phiên {ctx.session:%d/%m}" + ("" if ctx.final else ", giá chưa chốt")


def _header(ctx: _Ctx) -> str:
    base_sum, moves, left_out = 0.0, {}, []
    for t, q in ctx.quotes.items():
        lots, bases = h.lots_of(ctx.lots, t), []
        if _has_bar(q, ctx.session) and not _events(ctx, t):
            bases = [float(p.get("buy_price") or 0) / 1000
                     if str(p.get("buy_date"))[:10] == ctx.session.isoformat() else q["prev_close"] or 0
                     for p in lots]
        if not bases or min(bases) <= 0:
            left_out.append(t)
            continue
        for p, base in zip(lots, bases):
            qty = float(p.get("quantity") or 0)
            base_sum += qty * base
            moves[t] = moves.get(t, 0.0) + qty * (q["close"] - base)
    index = h.quote("VNINDEX", ctx.warehouse, ctx.session)
    # VN-Index thiếu bar phiên trước thì % là của hai phiên, không đặt cạnh % một phiên của danh mục.
    last_seen = max((q["prev_date"] for q in ctx.quotes.values()
                     if _has_bar(q, ctx.session) and q["prev_date"]), default=date.min)
    index_known = (_has_bar(index, ctx.session) and index["prev_date"]
                   and index["prev_date"] >= last_seen)
    market = (f"VN-Index {_signed((index['close'] / index['prev_close'] - 1) * 100)}" if index_known
              else "VN-Index chưa có số")
    if base_sum > 0:
        total = sum(moves.values())
        pct = total / base_sum * 100
        lead = sorted((t for t, m in moves.items() if m * total > 0), key=lambda t: -abs(moves[t]))[:2]
        why = f"do {', '.join(lead)}" if lead and round(pct, 1) else ""
        head = f"Danh mục {_signed(pct)}"
        if index_known:
            head += f", {market}" + (f"; {why}" if why else "")
        else:                       # "chưa có số; do SSI" đọc thành SSI làm VN-Index thiếu số
            head += (f" {why}; " if why else ", ") + market
    else:
        head = f"Danh mục {'chưa tính được' if ctx.quotes else 'trống'}, {market}"
    notes = [_session_text(ctx)]
    if left_out:
        notes.append(f"chưa gồm {', '.join(left_out)}")
    try:
        sold = sorted({str(s.get("ticker") or "?") for s in h.load_sales(ctx.warehouse)
                       if s.get("sell_date") == ctx.session.isoformat()})
    except (OSError, ValueError):
        sold = []                   # `_file_lines` nói sổ bán không đọc được
    if sold:
        notes.append(f"chưa gồm {', '.join(sold)} bán trong phiên")
    return f"<b>{head}</b> ({'; '.join(notes)})"


# ── Các nguồn dòng ───────────────────────────────────────────────────────────

def _below_text(row: dict) -> str:
    reason = _short(row["reason"], 60)
    return (f"{row['ticker']} {row['text']}" + (f" ({reason})" if reason else "") + "."
            + (f" {_sentence(row['note'])}" if row["note"] else ""))


def _sessions_after(ctx: _Ctx, after: date) -> list:
    """Các phiên sau `after`, trước tối nay, nhiều nhất MAX_MISSED + 1 (phiên thừa để biết còn phiên xa hơn).
    Repo không có lịch nghỉ lễ: bỏ cuối tuần rồi đòi có cổ phiếu có giá đúng ngày đó."""
    from vnstock_doctor import _prev_trading_day
    d, days = ctx.session, []
    while len(days) <= MAX_MISSED and (d := _prev_trading_day(d)) > after:
        if _market_traded({t: h.quote(t, ctx.warehouse, d) for t in ctx.quotes}, ctx.warehouse, d):
            days.insert(0, d)
    return days


def _why_late(ctx: _Ctx, d: date) -> str:
    """Vì sao tối phiên `d` chưa so được mức cắt lỗ."""
    if d > (h._day(ctx.state["close"]) or date.min):
        return "chưa gửi được tin"
    return "chưa có giá" if d <= h._day(ctx.state["checked"]["*"]) else "chưa kiểm được mức cắt lỗ"


def _stop_on(ctx: _Ctx, ticker: str, plan: dict, d: date) -> "dict | str | None":
    """So giá đóng cửa phiên đã qua `d` với mức cắt của hôm đó: dòng thủng mức · {} = không thủng · chữ =
    vì sao chưa so được · None = hôm đó chưa giữ mã này."""
    set_on, anchor = h._day(plan["set_on"]), plan.get("anchor")
    if not h.plan_active(plan, [p for p in h.lots_of(ctx.lots, ticker)
                                if str(p.get("buy_date") or "")[:10] <= d.isoformat()]):
        return None
    if set_on > d:
        return "là trước ngày đặt mức"
    q = h.quote(ticker, ctx.warehouse, d)
    if not _has_bar(q, d):
        return h.no_bar_reason(ticker, q, d) if ticker in HNX_MOVED and hnx_halted(d) else "không có giá"
    eff = h.effective_stop(ticker, plan, d, ctx.warehouse)
    if eff["status"] != "ok":
        return eff["note"]
    stop, notes = eff["stop"], [eff["note"]]
    # Không có neo thì không đo được kho đã chia giá cũ cho quyền SAU phiên `d` chưa: so với mức cao.
    if (later := vnstock_events.price_events(ticker, d, ctx.session)) and (
            not anchor or vnstock_events.price_events(ticker, h._day(anchor["date"]), set_on)):
        now = h.effective_stop(ticker, plan, ctx.session, ctx.warehouse)["stop"]
        if now != stop:
            stop, low = max(stop, now), min(stop, now)
            notes.append(f"chưa rõ mức đúng của phiên đó là {h.price_text(stop)} hay {h.price_text(low)} "
                         f"vì có quyền {h._dm({e['ex_date'] for e in later})}")
    unsure, vnd = ctx.unsure.get(ticker) == d, round(q["close"] * 1000)
    if vnd >= stop:
        return ("chưa có giá chốt" if unsure
                else "chưa rõ mức nào đúng" if eff["review"] and vnd < eff["original"]
                else "là ngày đặt mức, app không còn giữ mức trước đó nếu có" if d == set_on else {})
    if unsure:                      # đã báo thì coi là đã so, mai có giá chốt không báo lại lần nữa
        notes.append("giá phiên đó có thể chưa chốt")
    text = f"đóng cửa {h.price_text(vnd)} phiên {d:%d/%m}, dưới mức cắt lỗ {h.price_text(stop)}"
    # Cổ tức nhỏ sau phiên `d` làm updater ghi đè đúng bar này bằng giá đã trừ: giá chốt thật có thể còn trên mức.
    newest = h.quote(ticker, ctx.warehouse, date.max)["last_date"]
    if maybe := [p for p in pa._before_small_rights(ticker, vnd, d, newest) if p >= stop]:
        text = (f"đóng cửa {h.price_text(vnd)} hay {h.price_text(maybe[0])} phiên {d:%d/%m} tuỳ kho đã trừ cổ tức "
                f"sau đó chưa, mức cắt lỗ {h.price_text(stop)}")
    return {"ticker": ticker, "note": "; ".join(filter(None, notes)), "reason": f"hôm đó {_why_late(ctx, d)}",
            "text": text, "maybe": bool(maybe)}


def _catch_up(ctx: _Ctx, plans: dict, tickers: list, compared: set) -> "tuple[dict, list, list, dict]":
    """So bù từng mã từ sau mốc của nó: ({mã: dòng thủng mức ở phiên gần nhất}, [dòng "Chưa so bù được"],
    [dòng "Đã so bù"], mốc mới). Phiên chưa so được chỉ kể khi mốc đã vượt qua nó; còn chờ giá thì tối nay đã
    có dòng "Chưa so được"."""
    old = ctx.state["checked"]
    marks = {t: h._day(old.get(t) or old["*"]) for t in tickers}
    days = _sessions_after(ctx, min(marks.values(), default=ctx.session))
    late, clean, blind = {}, {}, {}
    for t, last in marks.items():
        got = {}
        for d in days:
            try:
                r = _stop_on(ctx, t, plans[t], d) if d > last else None
            except Exception as e:                      # noqa: BLE001 — một mã nổ, mã khác vẫn phải so
                traceback.print_exc()
                r = f"code lỗi {type(e).__name__}"
            if r is not None:
                got[d] = r
        if len(got) > MAX_MISSED:                       # `days` có thừa một phiên, phiên xa nhất
            got[days[0]] = f"trở về trước đã quá xa, chỉ so bù từ phiên {days[1]:%d/%m}"
        done = [d for d, r in got.items() if isinstance(r, dict)]
        marks[t] = ctx.session if t in compared else max([last, *done])
        if below := [d for d in done if got[d]]:
            sure = [d for d in below if not got[d]["maybe"]]
            *before, d = sure or below
            note = [got[d]["note"], f"cũng {'dưới mức' if sure else 'chưa rõ'} phiên {h._dm(before)}" if before else ""]
            late[t] = {**got[d], "days": sure or below, "note": "; ".join(filter(None, note))}
        for d, r in got.items():
            if isinstance(r, str) and d < marks[t]:
                blind.setdefault((t, r), []).append(d)
            elif r == {} and not below:
                clean.setdefault((t, _why_late(ctx, d)), []).append(d)

    def told(head: str, found: dict) -> list:
        items = [(t, f"phiên {h._dm(ds)} {why}") for (t, why), ds in found.items()]
        return [f"{head}: {_grouped(items)}."] if found else []

    return (late, told("Chưa so bù được mức cắt lỗ", blind), told("Đã so bù, không dưới mức cắt lỗ", clean),
            {"*": ctx.session.isoformat(), **{t: d.isoformat() for t, d in marks.items()}})


def _stop_lines(ctx: _Ctx) -> dict:
    try:
        plans = h.load_plans(ctx.warehouse)
    except (OSError, ValueError):
        return {"decide": ["Không đọc được file kế hoạch (holding_plans.json), chưa kiểm mức cắt lỗ nào."]}
    rows, effs = {}, {}
    broken, no_stop, compared, uncovered = [], [], set(), False
    for t, q in ctx.quotes.items():
        try:
            plan, lots = plans.get(t), h.lots_of(ctx.lots, t)
            if not h.plan_active(plan, lots):
                old = bool(plan and plan.get("stop"))
                no_stop.append((t, "mức cũ của lần giữ trước không được áp dụng" if old else ""))
                uncovered |= old
                continue
            eff = h.effective_stop(t, plan, ctx.session, ctx.warehouse)
            alerts = h.plan_alerts(t, plan, eff, q, ctx.session, lots)
        except Exception as e:                          # noqa: BLE001 — một mã nổ, mã khác vẫn phải báo
            traceback.print_exc()
            broken.append((t, f"code lỗi {type(e).__name__}"))
            continue
        effs[t] = eff
        for r in alerts:
            rows.setdefault(r["kind"], []).append(r)
        if eff["status"] == "ok" and _has_bar(q, ctx.session):
            compared.add(t)
            # Mức đúng có thể vẫn là mức đã gõ ⇒ chưa được nói "không mã nào dưới mức bạn đặt".
            uncovered |= eff["review"] and round(q["close"] * 1000) < eff["original"]

    def pairs(*kinds) -> list:
        return [(r["ticker"], r["text"]) for k in kinds for r in rows.get(k, [])]

    below = sorted(rows.get("below", []), key=lambda r: r["close"] / r["stop"])
    has_stop = [t for t in ctx.quotes if (plans.get(t) or {}).get("stop") and t not in dict(no_stop)]
    late, gaps, info, marks = {}, [], [], ctx.mark["checked"]
    try:
        late, gaps, info, marks = _catch_up(ctx, plans, has_stop, compared)
    except Exception as e:                              # noqa: BLE001 — chuyện hôm trước không che tối nay
        traceback.print_exc()
        gaps = [f"Chưa so bù được mức cắt lỗ các phiên trước (code lỗi {type(e).__name__})."]
    # Mã tối nay vẫn dưới mức thì chỉ nói tối nay. Các phiên so bù dùng chung chỗ, nhóm đầu không dài thêm.
    breaches = below + [r for t, r in late.items() if t not in {b["ticker"] for b in below}]
    full = breaches if len(breaches) <= MAX_BELOW else breaches[:MAX_BELOW - 1]
    decide = [_below_text(r) for r in full]
    if rest := breaches[len(full):]:
        decide.append("Cũng dưới mức cắt lỗ: "
                      + _named([(r["ticker"], h._dm(r["days"]) + (" chưa chắc" if r["maybe"] else "")
                                 if "days" in r else "") for r in rest]) + ".")
    for r in rows.get("no_bar_stop", []):
        r["text"] = _why_no_bar(ctx, r["ticker"])
        if ctx.unsure.get(r["ticker"]) == ctx.session:      # 📥 không dời marker nên --force vẫn thấy mã lỗi
            r["text"] += (f', {machine_label()} chạy lại "python run.py sync" rồi "python run.py '
                          'holdings-note --force", hoặc chờ tối mai')
        ctx.explained.add(r["ticker"])
    at = len(decide)
    if blind := pairs("no_bar_stop", "unknown") + broken:
        decide.append(f"Chưa so được mức cắt lỗ: {_grouped(blind)}.")
    if none := [(r["ticker"], r["text"] if r["expires"] else "") for r in rows.get("no_order", [])]:
        decide.append(f"Chưa có lệnh cắt lỗ đang hiệu lực ở công ty chứng khoán: {_named(none)}.")
    if doubt := pairs("recheck_order"):
        decide.append(f"Cần kiểm lại lệnh ở công ty chứng khoán: {_grouped(doubt)}.")
    if soon := rows.get("expiring"):
        decide.append("Lệnh cắt lỗ sắp hết hạn: "
                      + ", ".join(f"{r['ticker']} {r['expires']:%d/%m}" for r in soon) + ".")
    clear = bool(compared) and not uncovered and not decide
    if gaps:            # mốc đã vượt qua các phiên này, bị cắt là mất hẳn. Chung một dòng để nhóm đầu không dài thêm
        decide[at:at + bool(blind)] = [" ".join(decide[at:at + bool(blind)] + gaps)]
    told = {r["ticker"] for r in full if "days" not in r and r["note"]}     # ghi chú mức tối nay đã in đủ chữ
    moved = _restated(ctx, plans, effs, told)
    review = [(t, eff["note"]) for t, eff in effs.items()
              if eff["status"] == "ok" and eff["review"] and t not in moved and t not in told]
    if review:
        info.append(f"Mức cắt lỗ cần xem lại: {_grouped(review)}.")
    if no_stop:
        info.append(f"Chưa đặt mức cắt lỗ: {_named(no_stop)}.")
    ctx.mark["checked"] = marks             # sau cùng: hàm nổ giữa chừng thì chưa dòng nào tới người đọc
    return {"decide": decide, "changed": list(moved.values()), "info": info, "clear": clear}


def _alert_lines(ctx: _Ctx) -> dict:
    """Cảnh báo giá so với giá đóng cửa. Hỏi thẳng `prices_final` chứ không xem `ctx.final`: mã có cảnh báo
    có thể không nằm trong danh mục. Chưa chốt thì để nguyên mốc, tin sau kiểm bù."""
    if not prices_final(ctx.warehouse, ctx.session):
        waiting = any(pa.waiting(a, ctx.session) for a in pa.load(pa.alerts_path(ctx.warehouse)))
        return {"info": ["Giá phiên này chưa chốt nên chưa kiểm cảnh báo giá, tin sau kiểm bù."] if waiting else []}
    ctx.speak = True                                    # nổ ở dưới thì dòng báo lỗi cũng phải tới nơi
    old = ctx.state["alerts_checked"]
    got = pa.gather(ctx.warehouse, ctx.session, old, not_final=ctx.not_final)
    decide = [ln["text"] for ln in got["lines"] if ln["group"] == 1]
    info = [ln["text"] for ln in got["lines"] if ln["group"] != 1]
    late, waits = got["uncompared"], got["unchecked"]
    # Số VN-Index về trễ một phiên là chuyện mọi tối và tiêu đề đã nói, thêm một dòng nữa là thừa.
    usual = late == ["VNINDEX"] and not _has_bar(h.quote("VNINDEX", ctx.warehouse, ctx.session), ctx.session)
    if late and not usual:
        info.append(f"Chưa có giá phiên này để so cảnh báo giá: {', '.join(late)}, tối sau kiểm bù.")
    clear = got["compared"] > 0 if not waits else "stocks" if usual and waits == late and got["stocks"] else False

    def not_told(line: dict) -> None:
        ctx.alerts_told.remove(line)
        if not line["alerts"]:      # "chưa đủ 51 phiên" chỉ nói ở lần kiểm ĐẦU: coi như chưa có lần đó
            ctx.mark["alerts_checked"] = {k: v for k, v in ctx.mark["alerts_checked"].items()
                                          if k in old or "|ma50_" not in k}
    ctx.undo += [(ln["text"], partial(not_told, ln)) for ln in got["lines"]]
    ctx.alerts_told, ctx.mark["alerts_checked"] = list(got["lines"]), got["checked"]
    ctx.speak = bool(got["lines"])
    return {"decide": decide, "info": info, "clear": clear if not decide else False}


def _feed_view(warehouse: Path, lots: list, session: date) -> dict:
    """Đưa cả sổ bán: bán từ ngày không hưởng quyền trở đi thì quyền mua vẫn của người bán."""
    try:
        sales = h.load_sales(warehouse)
    except (OSError, ValueError):
        sales = []                  # `_file_lines` nói sổ bán không đọc được
    return vnstock_holdings_feed.view(warehouse, lots, sales, session)


def _feed_lines(ctx: _Ctx) -> dict:
    """Hạn quyền mua, người nội bộ đăng ký bán, và một lần "chưa kiểm được" khi nguồn hỏng."""
    v = _feed_view(ctx.warehouse, ctx.lots, ctx.session)
    if not v["active"]:
        return {}
    out: dict = {"decide": [], "changed": [], "ahead": []}
    told, adv20 = ctx.state["told"], {t: q["adv20"] if q else None for t, q in ctx.quotes.items()}
    rights = hl.rights_lines(v["rights"], told, ctx.today, ctx.session)
    ctx.speak |= bool(rights)
    keys: list = []
    for ln in rights + hl.insider_lines(v["insiders"], adv20, told, ctx.today):
        text = _short(ln["text"], 400)
        out["ahead" if ln["group"] == "soon" else ln["group"]].append(text)
        keys += ln["keys"]
        ctx.undo += [(text, partial(_put_back, ctx, "told", k)) for k in ln["keys"]]
    if v["error"]:
        print(f"[holdings-note] ⚠ {v['error']}")
    # Nhớ TỪNG phần đang hỏng: một mã hỏng mãi không được che tối cả nguồn chết.
    if new := [p for p in v["failing"] if p not in ctx.state["feed_failed"]]:
        out["changed"].append(_short(hl.gap_text(new, v["unreadable"]), 400))
        known = [p for p in v["failing"] if p not in new]
        ctx.undo.append((out["changed"][-1], partial(ctx.mark.update, feed_failed=known)))
    ctx.mark.update(told=hl.prune_told({**told, **hl.told_entries(keys)}, ctx.today), feed_failed=v["failing"])
    return out


def _median_lines(ctx: _Ctx) -> dict:
    from vnstock_runner import median_breadth_line
    line = median_breadth_line(ctx.warehouse, ctx.session)
    return {"market": [line]} if line else {}


def _restated(ctx: _Ctx, plans: dict, effs: dict, explained: set) -> dict:
    """{mã: câu "mức quy đổi từ X sang Y"} cho mỗi mức vừa khác lần nói trước; `explained` = mã mà dòng
    thủng mức đã kèm ghi chú quy đổi. App hạ mức người dùng gõ thì phải nói, dù giá còn xa mức đó."""
    lines, stops = {}, {}
    for t in ctx.quotes:
        eff, last = effs.get(t), ctx.state["stops"].get(t)
        if eff is None or eff["status"] != "ok":
            if last and t in plans:             # tối nay không tính được thì giữ điều đã nói
                stops[t] = last
            continue
        typed, new = [eff["original"], plans[t]["set_on"]], eff["stop"]
        fresh = not last or last[:2] != typed
        told = eff["original"] if fresh else last[2]
        if new != told and (told == eff["original"] or abs(new / told - 1) > SAME_STOP):
            if t not in explained:
                lines[t] = (f"Mức cắt lỗ của {t} quy đổi từ {h.price_text(told)} sang {h.price_text(new)}"
                            + (f" ({eff['note']})" if eff["note"] else "") + ".")
                ctx.undo.append((lines[t], partial(_put_back, ctx, "stops", t)))
            told = new
        stops[t] = [*typed, told]
    ctx.mark["stops"] = stops
    return lines


def _quantity_lines(ctx: _Ctx) -> dict:
    """Thưởng, cổ tức cổ phiếu, chia tách: giá chia ngay, số lượng trong danh mục còn là số cũ. Nhớ mã đó
    (`grown`) để `_limit_lines` tính cả phần mới, tới khi các lô mua TRƯỚC ngày GDKHQ tăng số lượng, hoặc có
    lô từ ngày đó trở đi đúng bằng số cổ phiếu được chia: mua thêm số khác hay bán bớt không phải là sửa số
    lượng. Nhắc sửa một lần."""
    def older(ticker: str, day: date) -> float:
        return sum(p.get("quantity") or 0 for p in h.lots_of(ctx.positions, ticker)
                   if str(p.get("buy_date") or "")[:10] < day.isoformat())

    qty, after = h.shares_by_ticker(ctx.lots), h._day(ctx.state["qty_at"])
    remind = set(ctx.state["remind"])
    for t in qty:
        if (old := ctx.state["grown"].get(t)) and 0 < (n := older(t, h._day(old[0]))) <= old[1]:
            ctx.grown[t] = [old[0], n, old[2]]
        n = older(t, after + timedelta(days=1))
        if n > ctx.state["qty"].get(t, n):              # vừa sửa số lượng từ sau tin trước
            continue
        for ex, titles in h._events_by_day(t, after, ctx.session):
            ratio = sum(parse_event(x)["share_ratio"] for x in without_repeats(titles) if event_kind(x) == "stock")
            if ratio and (n := older(t, ex)):
                kept = ctx.grown[t][2] if t in ctx.grown else 0
                ctx.grown[t] = [ex.isoformat(), n, round((1 + kept) * (1 + ratio) - 1, 6)]
                remind.add(t)
    for t, (ex, n, ratio) in list(ctx.grown.items()):       # ± 1: phần lẻ cổ phiếu, mỗi nơi làm tròn một kiểu
        if any(str(p.get("buy_date") or "") >= ex and abs((p.get("quantity") or 0) - n * ratio) <= 1
               for p in h.lots_of(ctx.positions, t)):
            del ctx.grown[t]
    ctx.mark.update(qty=qty, qty_at=ctx.session.isoformat(), grown=ctx.grown, remind=[])
    names = [t for t in ctx.grown if t in remind]
    if not names:
        return {}
    line = (f"Số lượng {', '.join(names)} có thể cần cập nhật vì có chia thêm cổ phiếu ngày "
            f"{h._dm({h._day(ctx.grown[t][0]) for t in names})}: ở trang Danh mục, xoá vị thế cũ rồi thêm lại với số "
            "lượng và giá mua sau khi chia, giữ nguyên ngày mua cũ. Trong lúc chờ, tỉ trọng tính cả phần mới.")
    ctx.undo.append((line, partial(ctx.mark.update, remind=names)))
    return {"info": [line]}


def _with_new_shares(ctx: _Ctx, quotes: dict) -> "tuple[list, list]":
    """(danh mục đã cộng cổ phiếu mới, các mã được cộng). Mã chưa có giá từ ngày GDKHQ thì chưa cộng: giá
    trong kho còn là giá trước khi chia. Lô mua từ ngày đó trở đi không được chia."""
    new = {t: g for t, g in ctx.grown.items() if (q := quotes.get(t)) and q["last_date"].isoformat() >= g[0]}
    positions = []
    for p in ctx.positions:
        ex, _, ratio = new.get(h._tk(p), ("", 0, 0))
        positions.append({**p, "quantity": (p.get("quantity") or 0) * (1 + ratio)}
                         if str(p.get("buy_date") or "") < ex else p)
    return positions, sorted(new)


def _limit_lines(ctx: _Ctx) -> dict:
    """Báo khi một phép kiểm không đạt mà lần trước chưa phải là không đạt, kể cả tối đầu tiên và khi
    mẫu số vừa đổi. Mã vừa chia thêm cổ phiếu thì tính cả phần mới và nói rõ như vậy."""
    try:
        limits, sizing = h.load_limits(ctx.warehouse), h.load_sizing()
    except (OSError, ValueError):
        return {"info": ["Không đọc được file ngưỡng (holding_limits.json hoặc sizing_config.json), "
                         "chưa kiểm tập trung."]}
    quotes = {t: ctx.quotes[t] if t in ctx.quotes else h.quote(t, ctx.warehouse, ctx.session)
              for t in h.shares_by_ticker(ctx.positions)}
    positions, new = _with_new_shares(ctx, quotes)
    res = h.concentration(
        h.lot_values(positions, quotes), h.shares_by_ticker(positions),
        {t: q["adv20"] if q else None for t, q in quotes.items()}, h.sector_map(ctx.warehouse),
        sizing, limits, h.cash_state(limits, ctx.positions))
    old = ctx.state["checks"]
    no_cash = res["basis"] == "stock" and (limits["cash_million"] is not None or ctx.state["basis"] == "cash")
    ctx.mark["basis"] = res["basis"]
    ctx.mark["checks"] = {**old, **{r["key"]: r["status"] for r in res["rows"] if r["status"] != "unknown"}}

    def text(r: dict) -> str:
        notes = []
        if r["key"] == "liquidity":         # số phiên × % khối lượng = ra số lượng đang giữ
            line = (f"{r['name']} cần hơn một phiên mới bán hết nếu mỗi phiên bán "
                    f"{sizing['max_adv_pct']:,.1f}% khối lượng trung bình 20 phiên")
        elif r["key"] == "cash":
            line = f"Tiền mặt dưới ngưỡng: {r['text'].removeprefix('Tiền mặt ').rstrip('.')}"
        else:                               # câu sau của dòng ngành (mã chưa rõ ngành) để cho trang Danh mục
            line = f"Vượt ngưỡng tập trung: {r['text'].split('. ')[0].rstrip('.')}"
            if no_cash:
                notes.append("chưa tính tiền mặt, ghi lại tiền mặt để tính đúng")
        if new and (r["key"] != "liquidity" or r["name"] in new):
            notes.append(f"đã tính cổ phiếu mới của {', '.join(new)}, số lượng trong danh mục chưa cập nhật")
        return line + (f" ({'; '.join(notes)})" if notes else "") + "."

    lines = []
    for r in res["rows"]:
        if r["status"] == "fail" and old.get(r["key"]) != "fail":
            lines.append(text(r))
            ctx.undo.append((lines[-1], partial(_put_back, ctx, "checks", r["key"])))
    return {"changed": lines}


def _flag_lines(ctx: _Ctx) -> dict:
    """Cờ của Sở đổi nhãn, mã chưa kiểm được cờ, mã từng chưa kiểm được nay thấy có cờ (mỗi việc nói một
    lần, kể cả tối đầu tiên)."""
    v = vnstock_exchange_status.view(ctx.warehouse, list(ctx.quotes), ctx.session)
    if not v["active"]:
        return {}
    old, was_failing = ctx.state["flags"], ctx.state["flags_failed"]
    now = {t: r["label"] for t, r in v["rows"].items() if r["known"]}
    failing = [t for t in v["rows"] if t not in now]
    ctx.mark["flags"] = {**{t: old[t] for t in v["rows"] if t in old}, **now}
    ctx.mark["flags_failed"] = failing
    lines = []
    for t, label in now.items():
        if t in old and old[t] != label:
            lines.append(f"Cờ của Sở cho {t} đổi từ \"{_short(old[t], 90) or 'không có cờ'}\" sang "
                         f"\"{_short(label, 90) or 'không có cờ'}\".")
            ctx.undo.append((lines[-1], partial(_put_back, ctx, "flags", t)))
    if found := {t: label for t, label in now.items() if label and t in was_failing and t not in old}:
        lines.append("Đã kiểm được cờ của Sở: "
                     + ", ".join(f'{t} "{_short(label, 90)}"' for t, label in found.items()) + ".")

        def still_failing() -> None:
            for t in found:
                _put_back(ctx, "flags", t)
            ctx.mark["flags_failed"] = [*ctx.mark["flags_failed"], *found]
        ctx.undo.append((lines[-1], still_failing))
    if lost := {t: v["rows"][t]["why"] for t in failing if t not in was_failing}:
        lines.append(f"Chưa kiểm được cờ của Sở: {_grouped(list(lost.items()))}.")

        def not_told() -> None:
            ctx.mark["flags_failed"] = [t for t in ctx.mark["flags_failed"] if t not in lost]
        ctx.undo.append((lines[-1], not_told))
    return {"changed": lines}


def _ahead_lines(ctx: _Ctx) -> dict:
    days: dict = {}
    for t in ctx.quotes:
        for e in vnstock_events.price_events(t, ctx.session, ctx.session + timedelta(days=AHEAD_DAYS)):
            days.setdefault((e["ex_date"], t), []).append(e["title"])
    lines = [f"{t} {'không hưởng quyền' if any(map(event_kind, titles)) else 'có sự kiện'} {d:%d/%m}: "
             f"{_short('; '.join(titles), 120)}" for (d, t), titles in sorted(days.items())]
    if len(lines) > MAX_AHEAD:
        lines[MAX_AHEAD - 1] += f" (còn {len(lines) - MAX_AHEAD} lịch nữa trong {AHEAD_DAYS} ngày tới)"
    out = {"ahead": [x.rstrip(".") + "." for x in lines[:MAX_AHEAD]]}
    cache = vnstock_events._META / vnstock_events.UPCOMING_EVENTS_PATH.name
    miss = "có thể thiếu ngày không hưởng quyền."
    if not cache.exists():
        out["info"] = [f"Chưa có lịch quyền, {miss}"]
    elif (at := date.fromtimestamp(cache.stat().st_mtime)) < ctx.session - timedelta(days=AHEAD_DAYS):
        why = " (khoá FHSC hết hạn)" if vnstock_source_keys.expired_here() else ""
        out["info"] = [f"Lịch quyền cập nhật lần cuối {at:%d/%m}{why}, {miss}"]
    return out


def _price_lines(ctx: _Ctx) -> dict:
    info = []
    no_bar = [(t, _why_no_bar(ctx, t)) for t, q in ctx.quotes.items()
              if not _has_bar(q, ctx.session) and t not in ctx.explained]
    if no_bar:
        info.append(f"Chưa có giá phiên {ctx.session:%d/%m}: {_grouped(no_bar)}.")
    ex = []
    for t, q in ctx.quotes.items():
        if not (events := _events(ctx, t)):
            continue
        days, move = h._dm({e["ex_date"] for e in events}), ""
        if _has_bar(q, ctx.session) and q["prev_close"]:
            move = (f" (giá {h.price_text(q['prev_close'] * 1000)} → {h.price_text(q['close'] * 1000)}, "
                    f"{_signed((q['close'] / q['prev_close'] - 1) * 100)})")
        if any(event_kind(e["title"]) for e in events):
            ex.append(f"{t} {days}{move}")
        else:                       # ESOP, phát hành riêng lẻ…: nhiều khi giá tham chiếu không hề đổi
            info.append(f"{t} có sự kiện {days}, chưa rõ giá tham chiếu có đổi không{move}, "
                        "chưa tính vào % danh mục.")
    if ex:
        info.append(f"Ngày không hưởng quyền: {'; '.join(ex)}. Giá tham chiếu đã đổi nên chưa "
                    "tính vào % danh mục.")
    return {"info": info}


def _file_lines(ctx: _Ctx) -> dict:
    info = []
    try:
        h.load_sales(ctx.warehouse)
    except (OSError, ValueError):
        info.append("Không đọc được sổ bán (sales_history.json), chưa rõ có mã nào bán trong phiên và còn "
                    "quyền mua nào của mã đã bán.")
    if copies := h.conflicted_copies(ctx.warehouse):
        info.append("Hai máy cùng ghi file danh mục, Dropbox để lại bản trùng trong _meta: "
                    f"{', '.join(_short(c, 90) for c in copies)}.")
    return {"info": info}


# (hàm, nhóm nhận dòng báo khi hàm nổ, việc chưa làm được)
_SOURCES = ((_stop_lines, "decide", "mức cắt lỗ"),
            (_alert_lines, "decide", "cảnh báo giá"),
            (_feed_lines, "info", "hạn quyền mua và người nội bộ bán"),
            (_median_lines, "info", "cổ phiếu ở giữa của cả thị trường"),
            (_quantity_lines, "info", "số lượng sau khi chia thêm cổ phiếu"),    # trước ngưỡng tập trung
            (_limit_lines, "info", "ngưỡng tập trung"),
            (_flag_lines, "info", "cờ của Sở"),
            (_ahead_lines, "info", "lịch quyền"),
            (_price_lines, "info", "mã chưa có giá phiên này"),
            (_file_lines, "info", "file trùng của Dropbox"))
# Danh mục trống: nguồn còn lại không có gì để nói, và nền của chúng phải đứng yên (file danh mục có khi chỉ
# vắng mặt một tối vì Dropbox; tối sau còn so bù từ mốc cũ).
_WITHOUT_HOLDINGS = (_alert_lines, _feed_lines, _median_lines, _file_lines)


def gather(ctx: _Ctx) -> dict:
    """{nhóm: [dòng]}, thêm "market" (dòng ngay sau tiêu đề) và "all_clear" (một câu, hoặc ""). Một nguồn nổ
    thì thành một dòng "Chưa kiểm được …", tin vẫn đi."""
    out: dict = {"market": [], **{key: [] for key, _ in _GROUPS}}
    clear = {}
    for source, group, what in _SOURCES:
        if not ctx.quotes and source not in _WITHOUT_HOLDINGS:
            continue
        try:
            part = source(ctx)
        except Exception as e:                          # noqa: BLE001
            traceback.print_exc()
            part = {group: [f"Chưa kiểm được {what} (code lỗi {type(e).__name__})."]}
        clear[source] = part.pop("clear", False)
        for key, lines in part.items():
            out[key] += lines
    # Mỗi nửa câu chỉ nói về nguồn của nó; việc cần quyết định đứng ngay dưới thì khỏi mở đầu bằng cảnh báo giá yên.
    stops, alerts = clear.get(_stop_lines, False), clear.get(_alert_lines, False)
    out["all_clear"] = _CLEAR.get((stops, alerts), "") if ctx.final and (stops or not out["decide"]) else ""
    return out


def compose(ctx: _Ctx) -> str:
    groups = gather(ctx)
    try:
        lines = [_header(ctx)]
    except Exception:                                   # noqa: BLE001 — mất % còn hơn mất mức cắt lỗ
        traceback.print_exc()
        lines = [f"<b>Danh mục chưa tính được</b> ({_session_text(ctx)})"]
    if ctx.state.get("unreadable"):         # tiêu đề không bao giờ bị cắt; tối mai không còn dấu vết để nói
        lines[0] += f". {_NO_BASELINE}"
    if groups["all_clear"]:
        lines.append(groups["all_clear"])
    for key, title in _GROUPS:
        rows = groups[key]
        lines += [f"<b>{title}</b>: {rows[0]}", *rows[1:]] if rows and title else rows
    if len(lines) + len(groups["market"]) <= MAX_LINES:
        lines[1:1] = groups["market"]
    cut = len(lines) - max(MAX_LINES - 1, 1 + len(groups["decide"]))
    if cut > 1:                             # cắt một dòng để ghi "Còn 1 dòng" thì tin không ngắn đi
        lines = lines[:-cut] + [f"Còn {cut} dòng nữa ở trang Danh mục."]
    text = "\n".join(lines)
    for line, undo in ctx.undo:
        if line not in text:                # bị cắt mất: mai nói lại, đừng ghi là đã nói
            undo()
    return text


# ── Dấu đã gửi + nền so sánh ─────────────────────────────────────────────────

def _load_state(path: Path) -> dict:
    """Hỏng ⇒ giữ một bản `.corrupt` rồi coi như lần đầu (`unreadable`): mất phần "Vừa đổi" của một
    tối còn hơn mất cả tin."""
    empty = {"close": None, "checked": {}, "basis": None, "checks": {}, "flags": {}, "flags_failed": [],
             "stops": {}, "qty": {}, "qty_at": None, "grown": {}, "remind": [],
             "alerts_checked": {}, "told": {}, "feed_failed": []}
    try:
        state = {**empty, **(h._read_json(path, dict) or {})}
        if isinstance(state["checked"], str):           # file cũ: một ngày chung cho mọi mã
            state["checked"] = {"*": state["checked"]}
        if isinstance(state["feed_failed"], bool):      # file cũ: có hỏng hay không, không rõ phần nào
            state["feed_failed"] = []
        if (any(not isinstance(state[k], (str, type(None)) if v is None else type(v)) for k, v in empty.items())
                or None in map(h._day, state["checked"].values())):
            raise ValueError("sai định dạng")
        return state
    except (OSError, ValueError) as e:
        print(f"[holdings-note] ⚠ không đọc được {STATE_NAME} ({type(e).__name__}: {e}), coi như lần đầu")
        try:
            shutil.copyfile(path, path.with_name(path.name + ".corrupt"))
        except OSError as e2:
            print(f"[holdings-note] ⚠ không chép được bản hỏng: {e2}")
        return {**empty, "unreadable": "khoá" if isinstance(e, OSError) else "hỏng"}


def _keep_dates(ctx: _Ctx, real: dict) -> dict:
    """Tối nay file mốc bị khoá lúc đọc, gửi xong mới đọc lại được (`real` = `checked` trong file): mã còn phiên
    chưa so trước tối nay thì đứng yên ở mốc trong file, tối sau so bù."""
    new, dates = ctx.mark["checked"], {}
    for t in {**real, **new}:
        old = real.get(t) or real["*"]
        dates[t] = old if _sessions_after(ctx, h._day(old)) else max(old, new.get(t) or new["*"])
    return dates


def _deliver(text: str, send, sleep) -> None:
    """Chỉ bot/chat mặc định: danh mục không được rơi sang group tin mỗi giờ."""
    if send is None:
        from vnstock_telegram import send_message as send
    for n in range(1, SEND_TRIES + 1):
        try:
            send(text)
            return
        except Exception as e:                          # noqa: BLE001
            print(f"[holdings-note] ⚠ gửi lần {n}/{SEND_TRIES} hỏng: {type(e).__name__}: {e}")
            last = e
        if n < SEND_TRIES:
            sleep(SEND_PAUSE_S * n)
    raise RuntimeError(f"không gửi được tin danh mục sau {SEND_TRIES} lần "
                       f"({type(last).__name__}: {last})") from last


def _market_traded(quotes: dict, warehouse: Path, session: date) -> bool:
    """Xét bar CỔ PHIẾU, không xét VN-Index: bar VN-Index hay về trễ một phiên."""
    if any(_has_bar(q, session) for q in quotes.values()):
        return True
    return any(_has_bar(h.quote(t, warehouse, session), session)
               for t in vnstock_vn30.status(allow_fetch=False)["members"])


def _refresh_events() -> None:
    """Brief cũng làm việc này nhưng chạy sau; mức cắt lỗ cần lịch quyền của tối nay."""
    try:
        from vnstock_brief import _maybe_refresh_events
        _maybe_refresh_events()
    except Exception as e:                              # noqa: BLE001
        print(f"[holdings-note] ⚠ chưa làm mới được lịch quyền: {type(e).__name__}: {e}")


def _something_to_watch(warehouse: Path, session: date) -> bool:
    """Danh mục trống mà vẫn có việc: đã đặt cảnh báo giá (hoặc file đó không đọc được), hay còn quyền mua
    của cổ phiếu đã bán."""
    try:
        if pa.load(pa.alerts_path(warehouse)):
            return True
    except (OSError, ValueError):
        return True
    return bool(_feed_view(warehouse, [], session)["rights"])


def _save_alerts_checked(checked: dict, path: Path) -> None:
    """Danh mục trống và không gửi gì: chỉ cất mốc đã kiểm cảnh báo giá, phần còn lại của file để nguyên."""
    state = _load_state(path)
    if state.get("unreadable") == "khoá":
        return
    try:
        write_json_atomic({**state, "alerts_checked": checked}, path)
    except OSError as e:
        print(f"[holdings-note] ⚠ chưa ghi được mốc đã kiểm cảnh báo giá vào {STATE_NAME}: {e}")


def _save_alert_marks(warehouse: Path, told: list) -> None:
    """Tin đã đi rồi: không ghi được dấu thì chỉ nói ra, tối sau cảnh báo đó có thể được nhắc lại."""
    try:
        pa.save_printed(warehouse, told)
    except (OSError, ValueError) as e:
        print(f"[holdings-note] ⚠ chưa ghi được dấu đã báo vào price_alerts.json ({type(e).__name__}: {e})")


def run(warehouse, session: date, now: datetime, *, dry_run: bool = False, force: bool = False,
        send=None, sleep=time.sleep) -> str:
    """Trạng thái: off · already · empty (danh mục trống và không có gì để báo) · no_session · not_final (giá
    giữa phiên, lượt tối sẽ gửi) · dry_run · sent · sent_unmarked (đã gửi mà không ghi được dấu). Telegram từ
    chối cả ba lần ⇒ RuntimeError, phiên để ngỏ để gửi lại. `force` lúc giá chưa chốt: gửi, ghi rõ, không
    đóng dấu."""
    def skip(status: str, why: str) -> str:
        print(f"[holdings-note] bỏ qua: {why}")
        return status

    if not enabled(ENV_SWITCH):
        return skip("off", f"{ENV_SWITCH}=0")
    warehouse, day = Path(warehouse), session.isoformat()
    path = warehouse / "_meta" / STATE_NAME
    state = _load_state(path)
    if state["close"] == day and not (force or dry_run):
        return skip("already", f"đã gửi tin danh mục phiên {day}")
    trouble, positions = None, []
    try:
        positions = h.load_positions(warehouse)
    except (OSError, ValueError) as e:
        print(f"[holdings-note] ❌ không đọc được danh mục: {type(e).__name__}: {e}")
        trouble = type(e).__name__
    lots = [p for p in positions if str(p.get("buy_date") or "")[:10] <= day]
    held = list(h.shares_by_ticker(lots))
    if not held and not trouble and not _something_to_watch(warehouse, session):
        return skip("empty", f"không giữ mã nào trong phiên {day}")
    quotes = {t: h.quote(t, warehouse, session) for t in held}
    if not _market_traded(quotes, warehouse, session):
        return skip("no_session", f"chưa cổ phiếu nào (đang giữ và VN30) có giá phiên {session:%d/%m}, "
                                  "có thể là ngày nghỉ")
    before = session - timedelta(days=1)
    first = not (state["checked"] or state["close"])
    state["checked"].setdefault("*", state["close"] or before.isoformat())
    state["qty_at"] = state["qty_at"] or min(state["close"] or day, before.isoformat())
    # Mốc đầu tiên ghi TRƯỚC khi gửi: tối nay tin không đi được thì tối mai mới biết phải so bù phiên này.
    # File đang bị khoá thì để yên, mốc thật còn trong đó.
    if first and (held or trouble) and not dry_run and state.get("unreadable") != "khoá":
        try:
            write_json_atomic(state, path)
        except OSError as e:
            print(f"[holdings-note] ⚠ chưa ghi được mốc đầu tiên vào {STATE_NAME}: {e}")
    last = {t: q["last_date"] for t in held if (q := h.quote(t, warehouse, date.max))}
    # Updater lấy lại bar cuối trước khi nối bar mới, nên có bar SAU phiên là bar phiên đã chốt (sáng thứ
    # Hai cập nhật bù thứ Sáu, marker còn ở thứ Năm).
    final = prices_final(warehouse, session) or (
        bool(held) and all(last.get(t, date.min) > session for t in held))
    if not final and not (force or dry_run):
        return skip("not_final", f"giá phiên {session:%d/%m} chưa chốt "
                                 f"({why_prices_not_final(warehouse, session)}), tin sẽ đi sau lượt cập nhật giá "
                                 "kế tiếp. Xem ngay: python run.py holdings-note --force")
    # Mã updater không lấy được, hoặc bị chặn vì lệch cơ sở giá: bar cuối có thể là bar dở từ nút 📥.
    doubted = failed_tickers(warehouse) | set(read_pending(warehouse)[0]) if final else set()
    unsure = {t: d for t, d in last.items() if t in doubted}
    quotes.update({t: h.quote(t, warehouse, before) for t, d in unsure.items() if d == session})
    mark = {k: state[k] for k in ("checked", "basis", "checks", "flags", "flags_failed", "stops",
                                  "qty", "qty_at", "grown", "remind", "alerts_checked", "told", "feed_failed")}
    ctx = _Ctx(warehouse, session, positions, lots, quotes, state, mark, now.date(), final=final, unsure=unsure,
               not_final=doubted)
    if trouble:
        lost = f"{_NO_BASELINE} " if state.get("unreadable") else ""
        text = ("<b>Không đọc được file danh mục, chưa kiểm mức cắt lỗ, cảnh báo giá và hạn quyền mua</b> "
                f"(phiên {session:%d/%m}, {trouble}). {lost}Mở lại được trang Danh mục rồi thì gửi lại tin này, "
                f"{machine_label()}: python run.py holdings-note --force")
    else:
        if not dry_run:
            _refresh_events()
        text = compose(ctx)
        if not held and not ctx.speak:
            if final and not dry_run and state.get("unreadable") != "khoá":     # đọc hụt mốc cũ thì đừng thay nó
                _save_alerts_checked(mark["alerts_checked"], path)
            return skip("empty", f"không giữ mã nào trong phiên {day}, cảnh báo giá và quyền mua không có gì để báo")
    if dry_run:
        print(text)
        return "dry_run"
    _deliver(text, send, sleep)
    _save_alert_marks(warehouse, ctx.alerts_told)
    print(f"[holdings-note] đã gửi tin danh mục phiên {day}")
    if not final:
        print("[holdings-note] giá chưa chốt nên không ghi dấu, lượt tối vẫn gửi tin của phiên này")
        return "sent"
    if state.get("unreadable") == "khoá":       # nền thật còn trong file: giữ nguyên, chỉ thêm dấu tối nay
        real = _load_state(path)
        if real.get("unreadable") == "khoá":
            print(f"[holdings-note] ⚠ đã gửi nhưng {STATE_NAME} vẫn bị khoá nên để yên file: chạy lại sẽ gửi trùng")
            return "sent_unmarked"
        if real["close"] or real["checked"]:
            real["checked"].setdefault("*", real["close"] or before.isoformat())
            told = {k for ln in ctx.alerts_told for k in ln["keys"]}
            mark = {**{k: real[k] for k in mark}, "checked": _keep_dates(ctx, real["checked"]),
                    "told": {**real["told"], **mark["told"]}, "feed_failed": mark["feed_failed"],
                    "alerts_checked": {**real["alerts_checked"], **{
                        k: v for k, v in mark["alerts_checked"].items() if k in told}}}
    try:
        write_json_atomic({"close": day, "sent_at": now.isoformat(timespec="seconds"),
                           "machine": get_hostname(), **mark}, path)
    except OSError as e:
        print(f"[holdings-note] ⚠ đã gửi nhưng không ghi được {STATE_NAME} ({e}): chạy lại sẽ gửi trùng")
        return "sent_unmarked"
    return "sent"
