"""
vnstock_holdings.py — kế hoạch thoát, ngưỡng tập trung và sổ bán của danh mục đang giữ
=====================================================================================
Trang Danh mục và tin tối cùng gọi module này để hai nơi không bao giờ nói khác nhau
về một mức cắt lỗ. Không import streamlit.

Đơn vị: portfolio / kế hoạch / sổ bán = ĐỒNG; giá kho (`quote`, `anchor.close`) = NGHÌN.

Đọc CHẶT: thiếu file = rỗng; hỏng/khoá = raise (OSError/ValueError). Coi file hỏng là rỗng
thì lần lưu kế tiếp ghi đè mất sạch, rồi Dropbox đẩy bản mất sang máy kia.

Mức cắt lỗ là số người dùng gõ theo giá LÚC ĐÓ; sau ngày không hưởng quyền, giá thị trường
đổi cơ sở. `effective_stop` tính lại mức mỗi lần đọc và không ghi ngược vào file, nên chạy
hai lần hay trên hai máy không quy đổi hai lần. Không chắc phải quy đổi thế nào ⇒ canh theo mức
CAO hơn, nói cả hai số và nhờ xem lại: báo thừa một lần còn hơn hạ mức trong im lặng.
"""

from __future__ import annotations

import json
import math
import secrets
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import vnstock_events
from vnstock_basis_guard import TOL, read_pending
from vnstock_corp_ratio import adjusted_price, combine, event_kind, without_repeats
from vnstock_exchange_map import HNX_MOVE_DATE, HNX_MOVED, hnx_halted
from vnstock_parquet_io import write_json_atomic
from vnstock_rollup import failed_tickers, prices_final
from vnstock_sectors import get_sector

SELL_REASONS = ("cắt lỗ", "chốt lời", "cần tiền", "đổi mã", "khác")
LIMIT_LABELS = {
    "nav_million": "Vốn (triệu)",
    "risk_pct": "Rủi ro mỗi lệnh (%)",
    "max_position_pct": "Mã lớn nhất (%)",
    "max_sector_pct": "Ngành lớn nhất (%)",
    "min_cash_pct": "Tiền mặt tối thiểu (%)",
    "max_adv_pct": "Bán mỗi phiên (% khối lượng trung bình 20 phiên)",
}
UNSET = object()                    # cash_million: "không đụng" khác với None = "chưa ghi"
EXPIRING_DAYS = 3
ROUNDING = 0.001                    # hai lần làm tròn giá kho tới 10 đồng lệch nhau nhiều nhất chừng này
ANCHOR_MAX_AGE_DAYS = 10            # bar cũ hơn thì có thể còn ở cơ sở giá trước quyền
_TITLE_CUT = 90                     # `vnstock_events` cắt tiêu đề ở đây: "100:15" có thể còn "100:1"
_READ_TRIES, _READ_PAUSE = 3, 0.1   # Dropbox/antivirus khoá file trong chốc lát
_META_FILES = ("portfolio", "holding_plans", "holding_limits", "sales_history", "price_alerts",
               "holdings_feed")


class StaleWrite(ValueError):
    """File trên đĩa đã khác bản người dùng đang nhìn ⇒ không ghi."""


class HalfWritten(OSError):
    """Hai file phải đi cùng nhau nhưng chỉ ghi được một, và không trả lại được."""


def _day(v) -> "date | None":
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None


def _dm(days) -> str:
    return ", ".join(f"{d:%d/%m}" for d in sorted(days))


def price_text(vnd: float) -> str:
    """Giá ĐỒNG viết theo nghìn; lẻ dưới 10 đồng thì thêm một số để 51.96 và 51.964 không in giống nhau."""
    return f"{vnd / 1000:,.2f}" if round(vnd) % 10 == 0 else f"{vnd / 1000:,.3f}"


def _pct(x: float) -> str:
    return "dưới 0.1%" if 0 < x < 0.05 else f"{x:,.1f}%"


# ── Đọc / ghi ────────────────────────────────────────────────────────────────

def _meta(warehouse, name: str) -> Path:
    return Path(warehouse) / "_meta" / f"{name}.json"


def _read_json(path: Path, kind: type):
    """Nội dung JSON, None khi không có file. Hỏng/khoá/sai kiểu ⇒ raise sau vài lần thử."""
    for attempt in range(_READ_TRIES):
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            if attempt == _READ_TRIES - 1:
                raise
            time.sleep(_READ_PAUSE)
            continue
        if not isinstance(data, kind):
            raise ValueError(f"sai định dạng: {Path(path).name} cần {kind.__name__}")
        return data


def _write_both(first: Path, a, second: Path, b, half: str) -> None:
    """Ghi `first` rồi `second`; cái sau hỏng ⇒ trả cái đầu về như cũ rồi raise.
    Trả lại cũng hỏng ⇒ `HalfWritten(half)`: người dùng phải biết hai file đang lệch."""
    before = _read_json(first, object)
    write_json_atomic(a, first)
    try:
        write_json_atomic(b, second)
    except Exception as e:
        try:
            if before is None:
                first.unlink(missing_ok=True)
            else:
                write_json_atomic(before, first)
        except Exception as undo:
            raise HalfWritten(f"{half} (lỗi: {e}; hoàn lại cũng lỗi: {undo})") from e
        raise


def portfolio_path(warehouse) -> Path:
    return _meta(warehouse, "portfolio")


def load_positions(warehouse) -> list[dict]:
    """Thiếu file ⇒ ``[]`` (hợp lệ). File hỏng/sai dạng/không đọc được ⇒ raise
    (OSError/ValueError) — caller phải chặn ghi, không coi là danh mục rỗng."""
    data = _read_json(portfolio_path(warehouse), object)
    if data is None and not portfolio_path(warehouse).exists():
        return []
    if not (isinstance(data, list) and all(isinstance(p, dict) for p in data)):
        raise ValueError("sai định dạng: cần list các vị thế dạng object "
                         "{ticker, quantity, buy_price, buy_date}")
    return data


def save_positions(warehouse, positions: list[dict]) -> None:
    write_json_atomic(positions, portfolio_path(warehouse))


def lots_of(positions: list[dict], ticker: str) -> list[dict]:
    return [p for p in positions if _tk(p) == ticker.upper()]


def shares_by_ticker(positions: list[dict]) -> dict:
    """{mã: tổng số lượng}, theo thứ tự xuất hiện trong danh mục."""
    out: dict = {}
    for p in positions:
        if tk := _tk(p):
            out[tk] = out.get(tk, 0) + (p.get("quantity") or 0)
    return out


def _tk(p: dict) -> str:
    return str(p.get("ticker") or "").strip().upper()


def _check_plan(ticker: str, p) -> None:
    try:
        ok = (p["stop"] is None or float(p["stop"]) > 0) and _day(p["set_on"]) is not None
        if a := p.get("anchor"):
            ok = ok and _day(a["date"]) is not None and float(a["close"]) > 0
        ok = ok and all(not p.get(k) or _day(p[k]) for k in ("order_on", "order_expires"))
    except (AttributeError, KeyError, TypeError, ValueError):
        ok = False
    if not ok:
        raise ValueError(f"sai định dạng: kế hoạch của {ticker} trong holding_plans.json")


def load_plans(warehouse) -> dict:
    """{mã: kế hoạch}. Một kế hoạch hỏng ⇒ raise cả file, không lặng lẽ bỏ mã đó."""
    data = _read_json(_meta(warehouse, "holding_plans"), dict)
    if data is None:
        return {}
    plans = data.get("plans")
    if not isinstance(plans, dict):
        raise ValueError("sai định dạng: holding_plans.json thiếu 'plans'")
    for tk, p in plans.items():
        _check_plan(tk, p)
    return plans


def save_plan(warehouse, ticker: str, plan: "dict | None", expected: "dict | None") -> None:
    """Ghi (hoặc xoá, `plan=None`) kế hoạch của MỘT mã. `expected` = kế hoạch của mã đó lúc
    vẽ trang; trên đĩa đã khác (máy kia/tab khác) ⇒ StaleWrite. Mã khác giữ theo bản trên đĩa."""
    ticker = ticker.upper()
    if plan is not None:
        _check_plan(ticker, plan)
    plans = load_plans(warehouse)
    if plans.get(ticker) != expected:
        raise StaleWrite(f"Kế hoạch của {ticker} vừa thay đổi (máy khác / tab khác), chưa ghi gì.")
    plans.pop(ticker, None)
    if plan is not None:
        plans[ticker] = plan
    write_json_atomic({"schema": 1, "plans": plans}, _meta(warehouse, "holding_plans"))


def load_limits(warehouse) -> dict:
    """Ngưỡng ngành / tiền mặt + tiền mặt đã ghi + lịch sử đổi ngưỡng; thiếu file ⇒ mặc định."""
    out = {"max_sector_pct": 40.0, "min_cash_pct": 5.0, "cash_million": None,
           "cash_holdings": {}, "cash_at": None, "changes": []}
    out.update(_read_json(_meta(warehouse, "holding_limits"), dict) or {})
    try:
        for k in ("max_sector_pct", "min_cash_pct"):
            out[k] = float(out[k])
        if out["cash_million"] is not None:
            out["cash_million"] = float(out["cash_million"])
        ok = isinstance(out["cash_holdings"], dict) and isinstance(out["changes"], list)
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise ValueError("sai định dạng: holding_limits.json")
    return out


def load_sizing() -> dict:
    """`load_sizing_config` nhưng file hỏng thì raise: hàm gốc trả mặc định, trang sẽ in
    "ngưỡng bạn đặt 25%" cho số người dùng chưa từng đặt rồi lưu đè mất vốn đã ghi."""
    import vnstock_strategy as vs
    _read_json(vs._SIZING_CONFIG, dict)
    return vs.load_sizing_config()


def save_limits(warehouse, *, positions: list[dict], now: datetime, sizing: "dict | None" = None,
                max_sector_pct: "float | None" = None, min_cash_pct: "float | None" = None,
                cash_million=UNSET) -> dict:
    """Lưu MỌI ngưỡng (cả bốn khoá của sizing_config.json, qua `sizing`) và ghi `changes`.

    Tham số bỏ trống = giữ nguyên. `cash_million`: UNSET = không đụng, None = xoá về "chưa
    ghi", 0 = có ghi và bằng 0. Truyền số nào (kể cả số cũ) là chụp lại danh mục hôm nay, tức
    người dùng XÁC NHẬN tiền mặt còn đúng ⇒ chỉ đổi ngưỡng thì phải để UNSET.
    """
    import vnstock_strategy as vs
    old, old_cfg = load_limits(warehouse), load_sizing()
    cfg = {**old_cfg, **{k: v if v is None else float(v) for k, v in (sizing or {}).items()}}
    cfg["nav_million"] = cfg["nav_million"] or None
    new = dict(old)
    if max_sector_pct is not None:
        new["max_sector_pct"] = float(max_sector_pct)
    if min_cash_pct is not None:
        new["min_cash_pct"] = float(min_cash_pct)
    if cash_million is not UNSET:
        known = cash_million is not None
        new.update(cash_million=float(cash_million) if known else None,
                   cash_holdings=shares_by_ticker(positions) if known else {},
                   cash_at=now.isoformat(timespec="seconds") if known else None)

    values = {**cfg, **{k: new[k] for k in ("max_sector_pct", "min_cash_pct")}}
    if set(values) != set(LIMIT_LABELS):
        raise ValueError(f"ngưỡng lạ: {', '.join(sorted(set(values) - set(LIMIT_LABELS)))}")
    for k in ("risk_pct", "max_position_pct", "max_sector_pct", "max_adv_pct"):
        if not 0 < (values[k] or 0) <= 100:
            raise ValueError(f"{LIMIT_LABELS[k]} phải lớn hơn 0 và không quá 100")
    if not 0 <= values["min_cash_pct"] <= 100:
        raise ValueError(f"{LIMIT_LABELS['min_cash_pct']} phải từ 0 đến 100")
    if not (values["nav_million"] or 0) >= 0 or not (new["cash_million"] or 0) >= 0:
        raise ValueError("vốn và tiền mặt không được âm")

    before = {**old_cfg, **{k: old[k] for k in ("max_sector_pct", "min_cash_pct")}}
    new["changes"] = old["changes"] + [
        {"at": now.isoformat(timespec="seconds"), "key": k, "label": label,
         "old": before[k], "new": values[k]}
        for k, label in LIMIT_LABELS.items() if before[k] != values[k]]
    path = _meta(warehouse, "holding_limits")
    if cfg == old_cfg:
        write_json_atomic(new, path)
    else:
        _write_both(path, new, Path(vs._SIZING_CONFIG), cfg,
                    "Ngưỡng ngành và tiền mặt đã ghi nhưng vốn, rủi ro, mã lớn nhất, thanh khoản "
                    "chưa ghi được. Mở lại trang, kiểm các số rồi bấm Lưu lần nữa")
    return new


def load_sales(warehouse) -> list[dict]:
    data = _read_json(_meta(warehouse, "sales_history"), dict)
    if data is None:
        return []
    sales = data.get("sales")
    if not (isinstance(sales, list) and all(isinstance(s, dict) for s in sales)):
        raise ValueError("sai định dạng: sales_history.json thiếu danh sách 'sales'")
    return sales


def save_sales(warehouse, sales: list[dict]) -> None:
    write_json_atomic({"schema": 1, "sales": sales}, _meta(warehouse, "sales_history"))


def conflicted_copies(warehouse) -> list[str]:
    """Tên bản Dropbox "conflicted copy" của các file danh mục: hai máy cùng ghi, một bên bị gạt ra."""
    return sorted(p.name for p in (Path(warehouse) / "_meta").glob("*")
                  if p.name.startswith(_META_FILES) and "conflicted copy" in p.name.lower())


# ── Giá kho ──────────────────────────────────────────────────────────────────

def _bars(ticker: str, warehouse):
    """[(ngày, close nghìn, khối lượng)] tăng dần, bỏ bar không có giá."""
    from vnstock_strategy import _load_history_from_parquet
    df = _load_history_from_parquet(ticker, days=0, prices_dir=Path(warehouse) / "prices")
    if df.empty:
        return []
    df = df[df["close"] > 0]
    # Kho lưu float32: 24.6 đọc ra 24.600000381.
    return [(t.date(), round(float(c), 4), float(v))
            for t, c, v in zip(df["time"], df["close"], df["volume"])]


def quote(ticker: str, warehouse, session: date) -> "dict | None":
    """Bar cuối ≤ `session` (nghìn đồng); None khi kho không có bar nào. Caller phải so
    `last_date` với `session`: khác nhau nghĩa là mã CHƯA có giá phiên đó."""
    bars = [b for b in _bars(ticker, warehouse) if b[0] <= session]
    if not bars:
        return None
    vols = [v for _, _, v in bars[-20:] if not math.isnan(v)]
    prev = bars[-2] if len(bars) > 1 else (None, None, None)
    return {"last_date": bars[-1][0], "close": bars[-1][1],
            "prev_date": prev[0], "prev_close": prev[1],
            "adv20": sum(vols) / len(vols) if vols else None}


def no_bar_reason(ticker: str, q: "dict | None", session: date) -> str:
    """Vì sao mã chưa có giá phiên này; "" khi có."""
    if q and q["last_date"] == session:
        return ""
    if ticker in HNX_MOVED and hnx_halted(session):
        return "nghỉ giao dịch 24–25/12 để sang HOSE"
    return f"giá mới nhất trong kho là ngày {q['last_date']:%d/%m}" if q else "kho chưa có giá"


# ── Kế hoạch thoát ───────────────────────────────────────────────────────────

def plan_anchor(ticker: str, warehouse, set_on: date) -> "dict | None":
    """Bar cuối TRƯỚC `set_on` (bar của chính hôm đó có thể dở dang) để sau này đo kho có đổi
    cơ sở không. None khi không có bar, hoặc có sự kiện quyền chen giữa bar đó và `set_on`:
    người dùng gõ mức theo giá SAU điều chỉnh, neo vào giá trước đó sẽ quy đổi nhầm. Bar cuối đã
    cũ, mã đang bị cách ly hay không đọc được sổ cách ly: cũng vậy, chỉ là chưa ai biết ngày quyền.
    Bar cuối kho có thể còn là giá giữa phiên của nút 📥 (tối đó máy tắt, nguồn lỗi) thì lấy bar trước nó."""
    bars = _bars(ticker, warehouse)
    if bars and (not prices_final(warehouse, bars[-1][0]) or ticker.upper() in failed_tickers(warehouse)):
        bars.pop()
    bars = [b for b in bars if b[0] < set_on]
    if not bars or (set_on - bars[-1][0]).days > ANCHOR_MAX_AGE_DAYS:
        return None
    quarantined, unreadable = read_pending(Path(warehouse))
    if (unreadable or ticker.upper() in quarantined
            or vnstock_events.price_events(ticker, bars[-1][0], set_on)):
        return None
    return {"date": bars[-1][0].isoformat(), "close": bars[-1][1]}


def make_plan(old: "dict | None", *, stop: "float | None", shown_stop: "float | None", reason: str,
              order_placed: bool, order_expires: "date | str | None", today: date,
              anchor: "dict | None", restate_ok: bool, order_recheck: bool = False,
              held_qty: "float | None" = None) -> "dict | None":
    """Kế hoạch mới từ form; None = không còn gì để giữ (xoá).

    `old` = kế hoạch ĐANG ÁP DỤNG (None nếu chưa có hoặc là của lần giữ trước). `shown_stop` =
    mức form đang hiện (đã quy đổi): nhập lại đúng số đó thì giữ mức gốc + ngày + neo, không
    thì mức bị quy đổi lần hai. `restate_ok` = `not eff["review"]`: khi app đang nhờ xem lại mức
    thì lưu đúng số cũ chính là xác nhận nó theo giá hôm nay (ngày đặt + neo mới).
    `order_recheck=True` khi `plan_alerts` đang báo recheck_order (form hiện ô CHƯA tick): tick
    lại = vừa kiểm lệnh. `held_qty` = tổng số lượng đang giữ của mã, ghi vào `order_qty` lúc tick
    để sau này biết lệnh còn khớp số đang giữ không.
    """
    stop = float(round(stop)) if stop and stop > 0 else None
    shown = float(round(shown_stop)) if shown_stop else None
    reason = " ".join(str(reason or "").split())
    if stop is None and not reason and not order_placed:
        return None
    keep = old is not None and restate_ok and stop == shown
    plan = dict(old) if keep else {"stop": stop, "set_on": today.isoformat(),
                                   "anchor": anchor if stop else None}
    ticked_before = bool(old and old.get("order_placed") and old.get("order_on")
                         and not order_recheck)
    order_on = None
    if order_placed:
        order_on = (today.isoformat() if not ticked_before else old["order_on"] if keep else None)
    expires = _day(order_expires) if order_placed else None
    plan.update(reason=reason, order_placed=bool(order_placed), order_on=order_on,
                order_expires=expires.isoformat() if expires else None)
    qty = (None if not order_on else held_qty if not ticked_before else old.get("order_qty"))
    plan.pop("order_qty", None)
    return {**plan, "order_qty": qty} if qty else plan


def plan_active(plan: "dict | None", lots: list[dict]) -> bool:
    """Kế hoạch này có thuộc lần giữ hiện tại không? Đặt TRƯỚC lô sớm nhất đang giữ nghĩa là đã
    bán hết rồi mua lại. `held_to` (do `_follow_plan` ghi) nối tiếp khi lô cũ đã bán mà lô mua
    thêm vẫn còn: mã chưa rời tay lúc nào nên kế hoạch vẫn áp dụng."""
    if not plan or not lots:
        return False
    days = [_day(p.get("buy_date")) for p in lots]
    if None in days:                 # thiếu ngày mua: không loại trừ được ⇒ vẫn canh
        return True
    return min(days) <= max(d for d in (_day(plan["set_on"]), _day(plan.get("held_to"))) if d)


def _apply_events(vnd: float, by_day: list, bars: list) -> "tuple[float, float, list]":
    """(mức cao, mức thấp, ngày không đọc được tỉ lệ) sau khi quy đổi `vnd` qua từng ngày GDKHQ.

    Tiền cổ tức tính thành phần trăm của giá NGAY TRƯỚC ngày đó, đúng cách kho sẽ nhân giá cũ: trừ thẳng
    số đồng vào mức cắt thì mức thấp hơn, và tự đổi khi kho điều chỉnh. Không có giá đó, hoặc nó đã bị
    trừ cổ tức rồi (không neo thì không biết), thì trừ thẳng lại là số cao hơn. Mức cắt lỗ canh theo số cao;
    cảnh báo "lên trên" cần cả số thấp để biết giá có đang nằm giữa hai số không."""
    unread, low = [], vnd
    for day, titles in by_day:
        price = next((close * 1000 for d, close, _ in reversed(bars) if d < day), None)

        def restated(level: float) -> list:
            return [level * adj / p for p in (price or level, level) if (adj := adjusted_price(p, titles))]
        if not restated(vnd) or any(len(t) >= _TITLE_CUT for t in titles):
            unread.append(day)
        else:
            vnd, low = max(restated(vnd)), min(restated(low) or [low])
    return vnd, low, unread


def _once(by_day: list) -> list:
    return [(day, without_repeats(titles)) for day, titles in by_day]


def _in_factor(factor: float, by_day: list, bars: list) -> "tuple[float, int, float] | None":
    """Kho đã nhân `factor` vào giá cũ: bao nhiêu ngày GDKHQ ĐẦU TIÊN đã nằm trong đó? Sự kiện sau có thể
    tới khi kho mới điều chỉnh cho sự kiện trước. (độ lệch, số ngày, hệ số theo chữ); None = không khớp.

    3,000 đồng là bao nhiêu phần trăm thì tuỳ giá NGAY TRƯỚC ngày đó, không phải giá lúc neo. Giá đó
    trong kho đã trừ chính quyền này và các quyền sau nó, nên đi lùi từ quyền cuối mà cộng trả lại."""
    fits = []
    for n in range(1, len(by_day) + 1):
        if any(len(t) >= _TITLE_CUT for t in by_day[n - 1][1]) or not combine(by_day[n - 1][1]):
            break                        # không đọc được tỉ lệ thì không biết tích phải là bao nhiêu
        expect = 1.0
        for day, titles in reversed(by_day[:n]):
            c = combine(titles)
            after = [close for d, close, _ in bars if d < day][-1] * 1000 / expect
            expect *= after / (after * (1 + c["share_ratio"]) + c["cash_vnd"])
        off = abs(factor / expect - 1)
        if off <= TOL:
            fits.append((off, n, expect))
    return min(fits, default=None)


def _either(a: float, b: float) -> str:
    return (f"chưa rõ mức đúng là {price_text(max(a, b))} hay {price_text(min(a, b))}, "
            "lưu lại mức để xác nhận theo giá hôm nay")


def _events_by_day(ticker: str, after: date, through: date) -> list:
    """[(ngày GDKHQ, [tiêu đề])] của các sự kiện đổi giá trong (after, through]."""
    titles: dict = {}
    for e in vnstock_events.price_events(ticker, after, through):
        titles.setdefault(e["ex_date"], []).append(e["title"])
    return sorted(titles.items())


def effective_stop(ticker: str, plan: "dict | None", session: date, warehouse) -> dict:
    """Mức cắt theo cơ sở giá của `session`: {status, stop, low, original, days, note, review}. `low` =
    số thấp nhất cũng đọc ra được từ cùng các quyền đó (cổ tức tiền mặt trừ thẳng hay theo phần trăm).

    ĐO TRƯỚC, đọc chữ sau: giá kho tại ngày neo đã đổi so với lúc đặt mức ⇒ nhân đúng tỉ lệ đo
    được, rồi áp tiếp tiêu đề của những quyền kho chưa kịp tính. Chưa đổi mà có sự kiện quyền ⇒ tính
    theo tiêu đề. Tiêu đề không đọc được tỉ lệ (ESOP, niêm yết thêm, quyền mua…) ⇒ giữ nguyên mức và
    nói rõ, KHÔNG tắt cảnh báo. Kho đã đổi mà các quyền đã biết không giải thích được, hoặc sổ ghi một
    quyền hai lần ⇒ có hai mức đều có thể đúng: so với mức CAO hơn và nói cả hai. `review=True` = app
    đang nhờ người dùng xem lại mức: lưu lại đúng số đó phải làm lời nhắc biến mất.
    """
    original = plan.get("stop") if plan else None
    out = {"status": "none", "stop": None, "low": None, "original": original, "days": [], "note": "",
           "review": False}
    if not original:
        return out
    anchor, set_on = plan.get("anchor"), _day(plan["set_on"])
    # Sổ sự kiện có thể chỉ biết ngày quyền SAU lúc lưu kế hoạch ⇒ xét lại điều kiện của `plan_anchor`.
    if anchor and vnstock_events.price_events(ticker, _day(anchor["date"]), set_on):
        anchor = None
    start = _day(anchor["date"]) if anchor else set_on
    by_day = _events_by_day(ticker, start, session)
    out["days"] = [d for d, _ in by_day]

    stop, pending, restated, notes, review = float(original), by_day, [], [], False
    bars = _bars(ticker, warehouse) if anchor or by_day else []
    if anchor:
        now = next((c for d, c, _ in bars if d == start), None)
        if now is None:
            out.update(status="unknown", review=True,
                       note=f"kho không còn giá ngày {start:%d/%m} để đối chiếu, "
                            "nhập lại mức này")
            return out
        factor = now / float(anchor["close"])
        if abs(factor - 1) > TOL:
            measured, pending = stop * factor, []
            # Kho có bar mới hơn phiên đang xét thì giá cũ có thể đã chia cho cả quyền của bar đó.
            known = _events_by_day(ticker, start, max(session, bars[-1][0]))
            # Sổ ghi trùng một ngày thì chính tỉ lệ đo được nói đó là một quyền hay hai.
            fits = [f for days in (known, _once(known)) if (f := _in_factor(factor, days, bars))]
            if fits:
                off, n, expect = min(fits)
                # Kho làm tròn giá tới 10 đồng nên hệ số đo được lệch theo: 30,000 thành 30,003. Lệch chừng
                # ấy thì lấy hệ số theo chữ, không thì đóng cửa đúng bằng mức lại thành chưa tới.
                stop = stop * expect if off <= ROUNDING else measured
                restated = [d for d, _ in known[:n]]
                pending = [x for x in known[n:] if x[0] <= session]
            else:
                either = _either(stop, measured)
                notes.append(f"{either} (giá trong kho không khớp quyền {_dm(out['days'])})" if by_day
                             else f"giá quá khứ trong kho đã điều chỉnh, {either}")
                stop, review = max(stop, measured), True
    twice, *_ = _apply_events(stop, pending, bars)
    stop, low, unread = _apply_events(stop, _once(pending), bars)
    if round(twice) != round(stop):          # một quyền bị ghi hai lần, hay hai quyền thật bằng nhau?
        days = _dm(d for d, titles in pending if d not in unread and without_repeats(titles) != titles)
        notes.append(f"{_either(stop, twice)} (lịch ghi trùng quyền {days})")
        stop, review = max(stop, twice), True
    restated += [d for d, _ in pending if d not in unread]
    if restated:
        notes.append(f"đã quy đổi theo quyền {_dm(restated)}")
    if unread:
        notes.append(f"có sự kiện {_dm(unread)} app không đọc được tỉ lệ, xem lại mức này")
    out.update(status="ok", stop=float(round(stop)), low=float(round(low)), note="; ".join(notes),
               review=review or bool(unread))
    return out


def _order_doubt(ticker: str, plan: dict, eff: dict, session: date, lots: list[dict]) -> str:
    """Vì sao lệnh đã tick ở công ty chứng khoán có thể không còn đúng; "" khi không nghi."""
    on = _day(plan.get("order_on"))
    if on is None:
        return "mức cắt đã đổi sau khi đặt lệnh"
    if events := vnstock_events.price_events(ticker, on, session):
        if ex := {e["ex_date"] for e in events if event_kind(e["title"])}:
            return f"đã qua ngày không hưởng quyền {_dm(ex)}"
        return f"có sự kiện {_dm({e['ex_date'] for e in events})}, chưa rõ giá tham chiếu có đổi không"
    if ticker in HNX_MOVED and on < HNX_MOVE_DATE <= session:
        return f"đã chuyển sang HOSE {HNX_MOVE_DATE:%d/%m}"
    if qty := plan.get("order_qty"):
        if sum(p.get("quantity") or 0 for p in lots) != qty:
            return "số lượng đang giữ đã khác lúc đặt lệnh"
    elif later := [d for p in lots if (d := _day(p.get("buy_date"))) and d > on]:
        return f"mua thêm ngày {_dm({max(later)})} sau khi đặt lệnh"
    if (eff["status"] == "ok" and not eff["days"] and on <= _day(plan["set_on"])
            and (eff["review"] or eff["stop"] != round(eff["original"]))):
        return "giá quá khứ trong kho đã điều chỉnh sau khi đặt lệnh"
    return ""


def plan_alerts(ticker: str, plan: "dict | None", eff: dict, q: "dict | None", session: date,
                lots: list[dict]) -> list[dict]:
    """Việc cần xem của một mã; [] khi không có kế hoạch đang áp dụng.

    Mỗi dòng {"kind", "ticker", "text", …}, `text` không kèm tên mã. kind: below · no_bar_stop ·
    unknown (đúng một trong ba, hoặc không có) và no_order · recheck_order · expiring.
    """
    if not plan_active(plan, lots):
        return []
    rows: list[dict] = []

    def add(kind: str, text: str, **extra) -> None:
        rows.append({"kind": kind, "ticker": ticker, "text": text, **extra})

    if eff["status"] == "unknown":
        add("unknown", eff["note"], original=eff["original"])
    elif eff["status"] == "ok":
        stop = eff["stop"]
        if why := no_bar_reason(ticker, q, session):
            add("no_bar_stop", why, stop=stop, last_date=q["last_date"] if q else None)
        elif round(q["close"] * 1000) < stop:
            set_on = _day(plan["set_on"])
            add("below", f"đóng cửa {price_text(q['close'] * 1000)}, dưới mức cắt lỗ "
                         f"{price_text(stop)} bạn đặt ngày {set_on:%d/%m}",
                close=q["close"], stop=stop, set_on=set_on, reason=plan.get("reason") or "",
                note=eff["note"])

    expires = _day(plan.get("order_expires"))
    if not plan.get("order_placed"):
        if plan.get("stop"):
            add("no_order", "chưa có lệnh", expires=None)
    elif expires and expires <= session:
        add("no_order", f"hết hạn {expires:%d/%m}", expires=expires)
    else:
        if why := _order_doubt(ticker, plan, eff, session, lots):
            add("recheck_order", why)
        if expires and expires <= session + timedelta(days=EXPIRING_DAYS):
            add("expiring", f"hết hạn {expires:%d/%m}", expires=expires)
    return rows


# ── Tập trung ────────────────────────────────────────────────────────────────

def sector_map(warehouse) -> dict:
    """{mã: nhóm ngành}; thiếu hoặc không đọc được bảng ngành ⇒ {} (dòng ngành sẽ là "unknown")."""
    import pandas as pd
    path = Path(warehouse) / "_meta" / "industry_classification.parquet"
    try:
        df = pd.read_parquet(path, columns=["ticker", "primary_industry"])
    except Exception:
        return {}
    return {t: get_sector(i) for t, i in zip(df["ticker"], df["primary_industry"])
            if isinstance(i, str) and i}


def lot_values(positions: list[dict], quotes: dict) -> dict:
    """{mã: giá trị đồng}. Mã chưa có giá (`quotes[mã]` None/thiếu) thì tính theo giá mua."""
    out: dict = {}
    for p in positions:
        if tk := _tk(p):
            q = quotes.get(tk)
            price = q["close"] * 1000 if q else (p.get("buy_price") or 0)
            out[tk] = out.get(tk, 0.0) + (p.get("quantity") or 0) * price
    return out


def cash_state(limits: dict, positions: list[dict]) -> "tuple[float | None, str]":
    """(tiền mặt đồng, "") hoặc (None, lý do). Danh mục đổi sau lúc ghi thì tiền cũng đã đổi."""
    if limits["cash_million"] is None:
        return None, "Chưa ghi tiền mặt."
    if limits["cash_holdings"] != shares_by_ticker(positions):
        at = _day(limits.get("cash_at"))
        return None, (f"Tiền mặt ghi ngày {at:%d/%m}, sau đó danh mục đã đổi, ghi lại để tính đúng."
                      if at else "Danh mục đã đổi từ lúc ghi tiền mặt, ghi lại để tính đúng.")
    return limits["cash_million"] * 1e6, ""


def concentration(values: dict, shares: dict, adv: dict, sectors: dict, sizing_cfg: dict,
                  limits: dict, cash: "tuple[float | None, str]") -> dict:
    """Bốn phép kiểm tập trung. `cash` = kết quả `cash_state`; `adv` = {mã: adv20 | None}.

    So ở độ chính xác được in (một số lẻ) để không có dòng "25.0%, ngưỡng 25.0%, vượt".
    `text` chỉ có phần trăm và tên mã, dùng được cho tin Telegram.
    """
    cash_vnd, cash_why = cash
    total = sum(values.values()) + (cash_vnd or 0)
    rows: list[dict] = []

    def add(key, label, name, value, limit, status, text) -> None:
        rows.append({"key": key, "label": label, "name": name, "value": value, "limit": limit,
                     "status": status, "text": text})

    def share(vnd) -> float:
        return vnd / total * 100

    def over(value, limit) -> str:
        return "fail" if round(value, 1) > round(limit, 1) else "pass"

    empty = "Chưa có vị thế nào." if not values else "Chưa có giá trị để tính."
    valued = sum(values.values()) > 0
    limit = sizing_cfg["max_position_pct"]
    if valued:
        top = max(values, key=values.get)
        pct = share(values[top])
        add("ticker", "Mã lớn nhất", top, pct, limit, over(pct, limit),
            f"{top} chiếm {pct:,.1f}% danh mục, ngưỡng {limit:,.1f}%.")
    else:
        add("ticker", "Mã lớn nhất", "", None, limit, "unknown", empty)

    by_sector: dict = {}
    for tk, v in values.items():
        by_sector.setdefault(_known_sector(sectors, tk), []).append((tk, v))
    blank = by_sector.pop(None, [])
    sums = {s: sum(v for _, v in rows_) for s, rows_ in by_sector.items()}
    limit = limits["max_sector_pct"]
    unclear = (f"Chưa rõ ngành của {', '.join(t for t, _ in blank)}"
               + (f" ({share(sum(v for _, v in blank)):,.1f}% danh mục)." if valued else ".")
               if blank else "")
    if valued and sums:
        top = max(sums, key=sums.get)
        pct = share(sums[top])
        add("sector", "Ngành lớn nhất", top, pct, limit, over(pct, limit),
            " ".join(filter(None, (f"Ngành {top} chiếm {pct:,.1f}% danh mục, ngưỡng {limit:,.1f}%.",
                                   unclear))))
    else:
        add("sector", "Ngành lớn nhất", "", None, limit, "unknown", unclear or empty)

    limit = limits["min_cash_pct"]
    if cash_vnd is None or total <= 0:
        add("cash", "Tiền mặt", "", None, limit, "unknown", cash_why or empty)
    else:
        pct = share(cash_vnd)
        add("cash", "Tiền mặt", "", pct, limit,
            "fail" if round(pct, 1) < round(limit, 1) else "pass",
            f"Tiền mặt {pct:,.1f}% danh mục, tối thiểu {limit:,.1f}%.")

    per_day = sizing_cfg["max_adv_pct"] / 100
    need = {t: n / (adv[t] * per_day) for t, n in shares.items() if n and adv.get(t)}
    missing = [t for t, n in shares.items() if n and not adv.get(t)]
    slow = max(need, key=need.get, default="")
    texts = []
    if slow:
        texts.append(f"Bán hết {slow} cần khoảng {max(1, math.ceil(need[slow] - 1e-9)):,} phiên nếu mỗi "
                     f"phiên bán {sizing_cfg['max_adv_pct']:,.1f}% khối lượng trung bình 20 phiên.")
    if missing:
        texts.append(f"Chưa có khối lượng của {', '.join(missing)}.")
    status = ("fail" if slow and need[slow] > 1 + 1e-9 else
              "unknown" if missing or not slow else "pass")
    add("liquidity", "Thanh khoản", slow, need.get(slow), 1.0, status, " ".join(texts) or empty)
    return {"basis": "stock" if cash_vnd is None else "cash", "total": total, "rows": rows}


def _known_sector(sectors: dict, ticker: str) -> "str | None":
    sec = sectors.get(ticker)
    return sec if sec and sec != "Khác" else None


def risk_line(ticker: str, qty: float, entry: float, stop: "float | None", sizing_cfg: dict,
              values: dict, sectors: dict, adv: "float | None" = None,
              max_sector_pct: "float | None" = None) -> str:
    """Dòng sống ở form thêm vị thế (giá ĐỒNG); "" khi chưa đủ mã / số lượng / giá mua.
    `values` = giá trị các vị thế đang có, kể cả của chính mã này: phần đó trừ vào ngưỡng mã lớn
    nhất. Thiếu gì thì nói thiếu gì, không in % đoán."""
    from vnstock_strategy import suggest_position_size
    ticker = ticker.upper()
    if not ticker or not qty or qty <= 0 or not entry or entry <= 0:
        return ""
    if stop and stop >= entry:
        return "Mức cắt không thấp hơn giá mua, chạm mức này chưa lỗ."
    parts = []
    nav, risk, held = sizing_cfg.get("nav_million"), sizing_cfg["risk_pct"], values.get(ticker) or 0
    cap = sizing_cfg["max_position_pct"]
    hit = "lô này chạm cắt lỗ mất" if held else "chạm cắt lỗ mất"
    if not stop or stop <= 0:
        parts.append("chưa có mức cắt lỗ nên chưa tính được số tiền mất")
    else:
        loss = qty * (entry - stop)
        lost = f"{loss / 1e6:,.1f} triệu" if loss >= 1e5 else f"{loss:,.0f} đồng"
        if not nav:
            parts += [f"{hit} {lost}",
                      "chưa ghi vốn nên chưa tính được % vốn và khối lượng tối đa"]
        else:
            pct = loss / (nav * 1e6) * 100
            parts.append(f"{hit} {lost} = {_pct(pct)} vốn"
                         + (f", vượt mức rủi ro {risk:,.1f}%" if round(pct, 1) > round(risk, 1) else ""))
            best = suggest_position_size(entry / 1000, stop / 1000, nav_million=nav, risk_pct=risk,
                                         adv_shares=adv)
            left = nav * 1e6 * cap / 100 - held
            room = max(0, int(left // (entry * 100)) * 100)                  # tròn xuống lô 100
            if held and not room:
                parts.append(f"{'vượt ' if qty * entry > left else ''}ngưỡng mã lớn nhất {cap:,.1f}%: {ticker} "
                             f"đang giữ đã {held / (nav * 1e6) * 100:,.1f}% vốn, không mua thêm được lô nào")
            elif best is None:
                parts.append("theo vốn và các ngưỡng thì chưa đủ một lô 100 cp")
            else:
                why = (f"thanh khoản, {sizing_cfg['max_adv_pct']:,.1f}% khối lượng trung bình 20 phiên"
                       if best["capped_adv"] else f"ngưỡng mã lớn nhất {cap:,.1f}%"
                       if best["capped"] else f"mức rủi ro {risk:,.1f}%")
                most = best["qty"]
                if held and room < most:
                    most, why = room, f"ngưỡng mã lớn nhất {cap:,.1f}%, đã trừ phần đang giữ"
                parts.append(f"{'vượt ' if qty > most else ''}tối đa {most:,} cp theo {why}")
    sec = _known_sector(sectors, ticker)
    if sec is None:
        parts.append(f"chưa rõ ngành của {ticker}")
    else:
        new = qty * entry
        same = sum(v for t, v in values.items() if _known_sector(sectors, t) == sec) + new
        pct = same / (sum(values.values()) + new) * 100
        parts.append(f"ngành {sec} thành {pct:,.1f}% danh mục cổ phiếu"
                     + (f", vượt ngưỡng {max_sector_pct:,.1f}%"
                        if max_sector_pct and round(pct, 1) > round(max_sector_pct, 1) else ""))
    text = "; ".join(parts)
    return text[0].upper() + text[1:] + "."


# ── Bán ──────────────────────────────────────────────────────────────────────

def make_sale(lot: dict, *, quantity: int, price: float, sell_date, reason: str,
              now: datetime) -> dict:
    """Dòng sổ bán của MỘT lô; lãi/lỗ TRƯỚC phí và thuế. Dữ liệu vô lý ⇒ ValueError."""
    ticker, day, bought = _tk(lot), _day(sell_date), _day(lot.get("buy_date"))
    held, cost = lot.get("quantity") or 0, float(lot.get("buy_price") or 0)
    if not 1 <= quantity <= held:
        raise ValueError(f"Số lượng bán phải từ 1 đến {held:,} cp (số đang giữ của lô này).")
    if not price > 0:
        raise ValueError("Giá bán phải lớn hơn 0.")
    if day is None or day > now.date():
        raise ValueError("Ngày bán không được ở tương lai.")
    if bought and day < bought:
        raise ValueError(f"Ngày bán không được trước ngày mua {bought:%d/%m/%Y}.")
    return {"id": f"{now:%Y%m%d-%H%M%S}-{secrets.token_hex(3)}",
            "at": now.isoformat(timespec="seconds"), "ticker": ticker, "quantity": quantity,
            "price": float(price), "sell_date": day.isoformat(), "reason": reason,
            "buy_price": cost, "buy_date": str(lot.get("buy_date") or ""),
            "pnl_vnd": round((price - cost) * quantity),
            "pnl_pct": round((price / cost - 1) * 100, 2) if cost > 0 else None}


def reduce_lot(positions: list[dict], idx: int, quantity: int) -> list[dict]:
    """Danh mục mới sau khi bớt `quantity` ở lô `idx`; bán hết thì bỏ dòng."""
    left = positions[idx]["quantity"] - quantity
    if quantity < 1 or left < 0:
        raise ValueError("Số lượng bán lớn hơn số đang giữ của lô.")
    return [{**p, "quantity": left} if i == idx else p
            for i, p in enumerate(positions) if i != idx or left > 0]


def record_sale(warehouse, idx: int, expected: list[dict], sale: dict) -> str:
    """Ghi sổ bán rồi trừ danh mục; trả câu cảnh báo ("" = trọn vẹn).

    `expected` = cả danh mục lúc vẽ trang; trên đĩa đã khác (máy kia, bấm đúp) ⇒ StaleWrite.
    Sổ bán ghi TRƯỚC: nếu đứt giữa chừng thì còn vết để sửa, chứ không mất cổ phiếu không dấu.
    """
    positions = load_positions(warehouse)
    ticker, quantity = sale["ticker"], sale["quantity"]
    if positions != expected or not 0 <= idx < len(positions) or _tk(positions[idx]) != ticker:
        raise StaleWrite("Danh mục vừa thay đổi (máy khác / tab khác), chưa ghi bán. "
                         "Hãy chọn lại lô cần bán.")
    after = reduce_lot(positions, idx, quantity)
    _write_both(_meta(warehouse, "sales_history"),
                {"schema": 1, "sales": load_sales(warehouse) + [sale]},
                portfolio_path(warehouse), after,
                f"Sổ bán đã có dòng bán {quantity:,} cp {ticker} nhưng danh mục CHƯA trừ. Đừng bấm "
                f"Ghi bán lần nữa: xoá dòng id {sale['id']} trong sales_history.json rồi ghi lại")
    try:
        _follow_plan(warehouse, ticker, lots_of(positions, ticker), lots_of(after, ticker))
    except (OSError, ValueError) as e:
        return f"Đã ghi bán, nhưng chưa cập nhật được kế hoạch của {ticker} ({e})."
    return ""


def plan_after_delete(warehouse, ticker: str, before: list[dict], after: list[dict]) -> str:
    """Gọi sau khi XOÁ một lô gõ nhầm; trả câu cảnh báo ("" = trọn vẹn). `before` / `after` = danh
    mục (hoặc riêng các lô của mã) trước và sau khi xoá. Khác bán: hết lô vẫn giữ kế hoạch, người
    dùng thường xoá để nhập lại cho đúng."""
    ticker = ticker.upper()
    try:
        if left := lots_of(after, ticker):
            _follow_plan(warehouse, ticker, lots_of(before, ticker), left)
    except (OSError, ValueError) as e:
        return (f"Đã xoá lô, nhưng chưa cập nhật được kế hoạch của {ticker} ({e}). Mở mục Sửa kế hoạch "
                "xem mức cắt lỗ còn được áp dụng không.")
    return ""


def _follow_plan(warehouse, ticker: str, before: list[dict], after: list[dict]) -> None:
    """Bán hết ⇒ xoá kế hoạch. Bớt lô cũ mà còn lô mua sau ngày đặt mức ⇒ ghi `held_to`, không
    thì `plan_active` tưởng là lần giữ mới và mức cắt im lặng thôi được canh."""
    plan = load_plans(warehouse).get(ticker)
    if plan is None:
        return
    if not after:
        save_plan(warehouse, ticker, None, plan)
    elif plan_active(plan, before) and not plan_active(plan, after):
        held_to = min(_day(p["buy_date"]) for p in after).isoformat()
        save_plan(warehouse, ticker, {**plan, "held_to": held_to}, plan)
