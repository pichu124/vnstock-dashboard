"""
vnstock_price_alerts.py — cảnh báo giá: file dùng chung và lượt kiểm mỗi tối theo giá đóng cửa
==============================================================================================
Trước đây cảnh báo chỉ chạy khi trang Phân tích đang mở và bật Live. Module này (không import
streamlit) cho tin tối kiểm cùng file `_meta/price_alerts.json`; trang Live vẫn kiểm trong phiên.

Đơn vị: `target` = ĐỒNG cho cổ phiếu, ĐIỂM cho chỉ số / phái sinh. Mức người dùng gõ không bao
giờ bị ghi đè: sau ngày không hưởng quyền thì so với mức quy đổi (`vnstock_holdings.effective_stop`).

Tin tối dùng ba bước: `gather` → gửi tin → gửi XONG mới `save_printed` các dòng đã in và cất
`checked` vào holdings_note.json (không cất ở file alert, để file dùng chung không bị ghi mỗi tối).

Alert "kiểu cũ" (form trước gói này) không có `expires` lẫn `anchor`: hết hạn 90 ngày sau ngày tạo,
tối đầu chỉ xét bar mới nhất, và không có gì chứng minh mức gõ còn cùng cơ sở giá với kho.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Collection
from datetime import date, datetime, time as clock, timedelta
from itertools import groupby
from pathlib import Path

from vnstock_exchange_map import live_indices
from vnstock_parquet_io import write_json_atomic

_log = logging.getLogger(__name__)

MA50 = ("ma50_below", "ma50_above")
LEVELS = ("above", "below")
CONDITIONS = (*LEVELS, "change_up", "change_down", "volume_above", *MA50)
EXPIRE_DAYS = 90
_LEDGER_START = date(2026, 10, 6)     # `vnstock_events.price_events` không biết quyền nào trước ngày này
_RETELL_DAYS = 7                      # Live bắn mà tối đó không gửi được tin: nhắc lại trong chừng ấy ngày
_OWED_DAYS = 14                       # phiên cuối trong hạn, hay lần Live bắn, chưa so được: chờ tới đây (quá Tết)
_NO_CLOSE = "chưa có giá chốt để kiểm lại"
_OPEN = clock(9, 0)                   # từ giờ này bảng giá mới theo giá tham chiếu của ngày không hưởng quyền
_CLOSE_STAMP = "T15:00:00"            # `fired_at` do tin tối ghi; lần bắn của trang Live mang giờ thật
_FIRE_FIELDS = ("fired", "fired_at", "fired_price", "message", "expired")
_READ_TRIES, _READ_PAUSE = 3, 0.1     # Dropbox/antivirus khoá file trong chốc lát
_REF_TICKERS = ("VCB", "HPG", "FPT")  # lịch phiên: có bar gần như mọi phiên; VNINDEX hay về trễ
_SHOW = 4                             # quá số này thì gộp phần dư vào một dòng


# ── File cảnh báo ───────────────────────────────────────────────────────────

def alerts_path(warehouse) -> Path:
    return Path(warehouse) / "_meta" / "price_alerts.json"


def load(path) -> list[dict]:
    """Thiếu file ⇒ ``[]`` (hợp lệ). File hỏng/không đọc được ⇒ raise (OSError/ValueError) sau vài
    lần thử — caller phải chặn ghi, không coi là chưa có alert."""
    for attempt in range(_READ_TRIES):
        try:
            alerts = json.loads(Path(path).read_text(encoding="utf-8"))
            break
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
            if attempt == _READ_TRIES - 1:
                raise
            time.sleep(_READ_PAUSE)
    if not isinstance(alerts, list) or not all(isinstance(a, dict) for a in alerts):
        raise ValueError(f"không phải danh sách alert (list of dict): {type(alerts).__name__}")
    return alerts


def save(path, alerts: list[dict]) -> None:
    write_json_atomic(alerts, path)


def alert_key(a: dict) -> str:
    return "|".join(str(a.get(k)) for k in ("ticker", "condition", "target", "created_at"))


def merge_fired(on_disk: list[dict], fresh: list[dict]) -> list[dict]:
    """Bản trên đĩa + dấu "đã bắn"/"hết hạn" của `fresh`. Alert vừa thêm giữ nguyên; alert đã bắn
    ở nơi khác giữ dấu của nơi đó. `fresh` có fired=False mà còn `fired_at` = gỡ ĐÚNG lần bắn đó
    (trang Live bắn nhầm), lần bắn khác thì không đụng."""
    shot = {alert_key(a): a for a in fresh}
    out = []
    for a in on_disk:
        f = shot.get(alert_key(a))
        if f and f.get("fired_at") and not f.get("fired"):
            if a.get("fired") and a.get("fired_at") == f["fired_at"]:
                a = _unfired(a)
        elif f and not a.get("fired"):
            a = {**a, **{k: f[k] for k in _FIRE_FIELDS if k in f}}
        out.append(a)
    return out


def _unfired(a: dict) -> dict:
    return {**{k: v for k, v in a.items() if k not in _FIRE_FIELDS}, "fired": False}


def _last_day(a: dict) -> "date | None":
    made = _day(a.get("created_at"))
    return _day(a.get("expires")) or (made and made + timedelta(days=EXPIRE_DAYS))


def is_expired(a: dict, today: "date | None" = None) -> bool:
    last = _last_day(a)
    return bool(a.get("expired")) or (last is not None and last < (today or date.today()))


def waiting(a: dict, today: date) -> bool:
    """Còn phải kiểm: chưa bắn, và còn hạn hoặc hết hạn chưa lâu (phiên cuối có thể chưa so được)."""
    return not a.get("fired") and not is_expired(a, today - timedelta(days=_OWED_DAYS))


def default_expiry() -> date:
    return date.today() + timedelta(days=EXPIRE_DAYS)


def typed_before_ex_day_opens(a: dict) -> bool:
    """Mức gõ trước giờ mở cửa ĐÚNG ngày không hưởng quyền: bảng giá lúc đó còn là giá hôm trước, nên không
    biết người dùng gõ theo giá trước hay sau quyền."""
    at, ticker = _made_at(a), _tk(a)
    return (at is not None and at.time() < _OPEN and a.get("condition") in LEVELS and not in_points(ticker)
            and bool(_events(ticker, at.date() - timedelta(days=1), at.date())))


def live_checkable(a: dict) -> bool:
    """Trang Live có được kiểm alert này không: MA50 cần giá đóng cửa, hết hạn thì thôi. Trang Live
    so mức GỐC, nên mức đặt trước một ngày không hưởng quyền để tin tối so (mức đã quy đổi)."""
    if a.get("condition") in MA50 or is_expired(a) or typed_before_ex_day_opens(a):
        return False
    ticker, made = _tk(a), _day(a.get("created_at"))
    return not (a.get("condition") in LEVELS and made and not in_points(ticker)
                and _events(ticker, made, date.today()))


def pending_tickers(warehouse) -> list[str]:
    """Cổ phiếu có cảnh báo đang chờ, để lượt làm mới lịch quyền (`vnstock_brief._exposure_tickers`)
    phủ tới; gồm cả cái vừa hết hạn mà chưa so xong và cái Live vừa bắn: có khi chính ngày quyền chưa ai biết
    làm nó bắn nhầm. Bỏ mã không có trong kho: mã gõ nhầm luôn lỗi, ba lỗi liền là lượt làm mới tự dừng.
    Raise (OSError/ValueError) khi không đọc được file."""
    recent = date.today() - timedelta(days=_OWED_DAYS)
    names = {_tk(a) for a in load(alerts_path(warehouse))
             if ((_day(a.get("fired_at")) or date.min) >= recent if a.get("fired") else waiting(a, date.today()))}
    return sorted(t for t in names if t and not in_points(t)
                  and (Path(warehouse) / "prices" / f"ticker={t}").is_dir())


def new_alert(ticker: str, condition: str, target: float, note: str, expires: date, warehouse,
              now: "datetime | None" = None) -> dict:
    """Alert mới từ form. `anchor` = giá kho lúc gõ mức, để sau này biết kho đã đổi cơ sở chưa."""
    now = now or datetime.now()
    a = {"ticker": ticker, "condition": condition, "target": 0.0 if condition in MA50 else target,
         "fired": False, "created_at": now.isoformat(timespec="seconds"), "note": note,
         "expires": str(expires)}
    if not in_points(ticker):
        try:
            from vnstock_holdings import plan_anchor
            anchor = plan_anchor(ticker, warehouse, now.date())
        except Exception as e:      # thiếu neo thì vẫn quy đổi được theo tiêu đề sự kiện
            _log.warning("Alert %s không có neo giá: %s", ticker, e)
            anchor = None
        if anchor:
            a["anchor"] = anchor
    return a


def in_points(ticker: str) -> bool:
    from vnstock_auth import is_futures_symbol, is_index_symbol
    return is_index_symbol(ticker) or is_futures_symbol(ticker)


def unit_hint(ticker: str, target: float, warehouse) -> str:
    """Câu hỏi lại khi mức gõ (đồng) lệch ~1000 lần so với giá đóng cửa cuối trong kho; "" khi hợp
    lệ, là chỉ số, hoặc kho chưa có mã. Không tự sửa: chỉ người dùng biết mình định gõ gì."""
    bars = [] if in_points(ticker) else _bars(ticker, warehouse)
    return _unit_doubt(bars, target) if bars else ""


# ── Lượt kiểm buổi tối ──────────────────────────────────────────────────────

def gather(warehouse, session: date, checked: "dict | None" = None,
           not_final: Collection[str] = ()) -> dict:
    """Đọc file rồi `evaluate_close`. File hỏng ⇒ một dòng nói rõ, `checked` giữ nguyên."""
    try:
        alerts = load(alerts_path(warehouse))
    except (OSError, ValueError) as e:
        _log.warning("Không đọc được %s: %s", alerts_path(warehouse), e)
        return {"lines": [_line(1, "Không đọc được file cảnh báo giá, chưa kiểm mức nào.")],
                "checked": dict(checked or {}), "compared": 0, "stocks": 0, "uncompared": [], "unchecked": []}
    return evaluate_close(alerts, warehouse, session, checked, not_final)


def save_printed(warehouse, printed: list[dict]) -> None:
    """Lưu dấu đã bắn / hết hạn của những DÒNG ĐÃ IN; dòng bị cắt để tối sau in lại. Đọc lại file
    rồi gộp. Raise (OSError/ValueError) khi không đọc/ghi được."""
    fresh = [a for ln in printed for a in ln["alerts"]]
    if fresh:
        path = alerts_path(warehouse)
        save(path, merge_fired(load(path), fresh))


def evaluate_close(alerts: list[dict], warehouse, session: date, checked: "dict | None" = None,
                   not_final: Collection[str] = ()) -> dict:
    """Kiểm mọi bar CHƯA kiểm (lần trước < ngày ≤ `session`): VNINDEX hay về trễ một phiên, máy có
    thể tắt vài tối, mã có thể nằm sổ cách ly. Hàm không ghi file, không đổi `alerts`.

    `checked` = {alert_key: ngày bar cuối đã kiểm, hoặc {"day", "anchor", "before", "no_close"} khi phải nhớ
    thêm giá kho lúc đó, hay mốc trước một lần Live bắn còn nghi (`no_close`: mới nói là chưa có giá chốt)}; caller cất nguyên và đưa lại nguyên. Trả {"lines":
    [{"group": 1 cần quyết định | 4 thông tin, "text", "alerts": alert cần lưu dấu, "keys": alert mà dòng này
    báo}], "checked": bản mới, "compared": số alert đã so với giá phiên này ("stocks": riêng cổ phiếu),
    "uncompared": [mã chỉ mới thiếu giá phiên này, KHÔNG có dòng nào nói tới], "unchecked": [mọi mã có alert
    đang chờ mà chưa so được với phiên này, vì bất cứ lý do gì]}. Dòng nhóm 1 phải được in đủ, dòng nhóm 4 cắt
    được. Chỉ được nói "không có cảnh báo nào" khi compared > 0, không có dòng nhóm 1 và `unchecked` rỗng.
    Alert hết hạn chưa bị bỏ khi còn phiên trong hạn chưa so được: chờ thêm tối đa `_OWED_DAYS` ngày.

    `not_final` = mã mà bar CUỐI trong kho có thể là bar dở của nút 📥 (`vnstock_rollup.failed_tickers` và
    sổ cách ly lệch cơ sở): coi như chưa có bar đó, giá chốt về thì so bù. Có bar mới hơn thì bar phiên
    này đã chốt, vì updater lấy lại bar cuối trước khi nối.
    """
    checked, cache, dropped, newest_bar = checked or {}, {}, {}, {}

    def bars(ticker: str) -> list:
        if ticker not in cache:
            every = _bars(ticker, warehouse)
            if every and ticker in not_final:
                dropped[ticker] = every.pop()[0]
            newest_bar[ticker] = every[-1][0] if every else session
            cache[ticker] = [b for b in every if b[0] <= session]
        return cache[ticker]

    done, compared, stocks = {}, 0, 0
    hits, live, wrong, unsure, short, stopped, expired, gave_up, missing, late, unchecked = (
        [] for _ in range(11))
    for a in alerts:
        key, ticker, made = alert_key(a), _tk(a), _day(a.get("created_at"))
        last, kept, before, no_close = _recall(checked.get(key))
        undo, miss = None, ""
        if a.get("fired"):
            day = _day(a.get("fired_at"))
            since = last or max(_start(a, session), session - timedelta(days=_RETELL_DAYS))
            told = day is not None and (day == session or since < day < session)
            if told and day < session and str(a["fired_at"]).endswith(_CLOSE_STAMP):
                told = False        # tin tối đã báo rồi, chỉ là holdings_note.json lúc đó bị khoá nên mất mốc
            before = before if day else None
            doubt, given_up = "", bool(before) and session - day > timedelta(days=_OWED_DAYS)
            if told or before:
                miss, doubt = _live_miss(a, kept or a.get("anchor"), day, warehouse,
                                         any(d >= day for d, _, _ in bars(ticker)))
            if not miss:
                if doubt == _NO_CLOSE and given_up:
                    doubt = f"vẫn {_NO_CLOSE}, còn muốn canh thì đặt lại cảnh báo"
                # Lần trước mới nói "chưa có giá chốt": nay có lý do khác, hay thôi chờ, thì nói thêm một lần.
                if told or (no_close and doubt not in ("", _NO_CLOSE)):
                    live.append((key, f"{_short_cond(a)} lúc {str(a['fired_at'])[11:16]}{_on(day, session)}"
                                 + (f" ({doubt})" if doubt else "")))
                if told or last:
                    done[key] = session.isoformat()     # dấu "đã nhắc"
                if doubt and not given_up:  # có giá, có ngày quyền thì xét lại; nhầm thì so tiếp từ mốc TRƯỚC lần bắn
                    done[key] = {"day": done[key], "anchor": kept, "before": (before or since).isoformat(),
                                 "no_close": doubt == _NO_CLOSE}
                continue
            undo, a, last = {**a, "fired": False}, _unfired(a), before or last
        if a.get("expired"):
            continue
        if not _valid(a):
            unsure.append(f"{ticker or '?'} (cảnh báo sai định dạng)")
            continue

        raw, target = bars(ticker), float(a.get("target") or 0)
        stock, level = not in_points(ticker), a["condition"] in LEVELS
        unit = _unit(raw, target if level else 0) if stock and raw else 1
        rows = [(d, float(round(c * unit)), v) for d, c, v in raw] if stock else raw
        few = a["condition"] in MA50 and 0 < len(rows) < 51
        anchor = kept or a.get("anchor")
        first_day = stock and level and not last and made == session and bool(rows) and rows[-1][0] == session
        if first_day:
            # Mức gõ trong phiên này thì theo giá phiên này. Neo lúc tạo là giá phiên TRƯỚC: đúng ngày
            # không hưởng quyền mà sổ sự kiện không biết thì nó quy đổi mức lần thứ hai.
            anchor = {"date": session.isoformat(), "close": raw[-1][1]}
        start = seen = last or _start(a, session)
        if not last and not a.get("expires") and len(rows) > 1:
            start = seen = max(start, rows[-2][0])      # alert kiểu cũ: chỉ xét bar mới nhất
        if stock and not anchor:
            # Không neo thì không biết kho đã điều chỉnh giá trước GDKHQ chưa ⇒ chỉ so từ ngày đó.
            start = seen = max([seen] + [e["ex_date"] - timedelta(days=1)
                                         for e in _events(ticker, seen, session)])
        doubt = _unit_doubt(raw, target) if stock and level and raw else ""
        if stock and level and raw and not doubt and not anchor and made and made < _LEDGER_START:
            doubt = f"mức đặt ngày {made:%d/%m}, chưa rõ mã đã chia tách từ đó chưa, xoá rồi đặt lại"
        if not doubt and raw and typed_before_ex_day_opens(a):
            doubt = ("đặt trước giờ mở cửa đúng ngày không hưởng quyền, chưa rõ mức theo giá trước hay sau quyền, "
                     "đặt lại cảnh báo")
        stuck, skipped = doubt, []                      # `stuck`: chờ mấy cũng vậy, phải người dùng sửa
        hit, until = "", min(session, _last_day(a) or session)
        for i, (day, price, _) in enumerate([] if doubt else rows):
            if not seen < day <= until:
                continue
            hit, why = _check_bar({**a, "anchor": anchor}, ticker, rows, i, warehouse, unit, newest_bar[ticker])
            doubt = why or doubt
            # Chưa so được thì tối mai so lại. Mức chưa rõ thì chờ tới khi biết là quyền nào; điều kiện khác
            # chỉ chờ thêm một tối rồi bỏ.
            if why and (level or day == session):
                skipped.append(day)
                continue
            seen = day
            if hit:
                hits.append((day, {**a, "fired": True, "fired_at": f"{day}{_CLOSE_STAMP}", "fired_price": price},
                             f"{ticker}{_on(day, session)} {hit}{_noted(a)}."))
                break
        if last or seen > start:
            if stock and seen > start and not kept and (first_day or not a.get("anchor")):
                kept = _anchor_now(ticker, raw, made or seen, seen)
            done[key] = {"day": seen.isoformat(), "anchor": kept} if kept else seen.isoformat()
            compared += seen == session and not few
            stocks += seen == session and not few and stock
        if hit:
            continue
        past, owed = is_expired(a, session), []
        if past and (raw or ticker in dropped):
            # Phiên trong hạn mà chưa rõ mức, hoặc thị trường có mà mã chưa có giá chốt nào từ ngày đó trở đi.
            newest = max(seen, rows[-1][0]) if rows else seen
            owed = [d for d in skipped if d > seen] + sorted(
                {d for t in _REF_TICKERS for d, _, _ in bars(t) if newest < d <= until})
        if undo:
            wrong.append((undo, miss))
        elif not live_indices([ticker], on=session):
            stopped.append({**a, "expired": True})
        elif past and stuck:
            gave_up.append(({**a, "expired": True}, stuck))
        elif past and owed and not waiting(a, session):
            days = (f"phiên {', '.join(f'{d:%d/%m}' for d in owed)}" if len(owed) <= _SHOW
                    else f"từ phiên {owed[0]:%d/%m} tới {owed[-1]:%d/%m}")
            gave_up.append(({**a, "expired": True},
                            f"{days} {'chưa rõ mức nào đúng' if doubt else 'chưa có giá chốt'}"))
        elif past and not owed:
            expired.append({**a, "expired": True})
        else:
            if doubt:
                unsure.append(f"{ticker} ({doubt})")
            elif few:
                if not last and seen > start:           # nói một lần; đủ 51 phiên thì tự kiểm
                    short.append(f"{_short_cond(a)} (mới có {len(rows)})")
            elif not (newest := dropped.get(ticker) or (rows and rows[-1][0])):
                missing.append(f"{ticker} (kho chưa có giá)")
            elif any(newest < d < session for t in _REF_TICKERS for d, _, _ in bars(t)):
                missing.append(f"{ticker} (giá mới nhất {newest:%d/%m})")       # thiếu từ HAI phiên
            elif seen < session:
                late.append(ticker)
            if doubt or few or seen < session:
                unchecked.append(ticker)

    hits.sort(key=lambda h: h[0], reverse=True)         # chuyện tối nay không nhường chỗ cho bar kiểm bù
    lines = [_line(1, text, [a]) for _, a, text in (hits if len(hits) <= _SHOW else hits[:_SHOW - 1])]
    if rest := hits[len(lines):]:
        lines.append(_line(1, "Cũng chạm mức báo: "
                              + ", ".join(_short_cond(a) + _on(day, session) for day, a, _ in rest) + ".",
                           [a for _, a, _ in rest]))
    if live:
        lines.append(_line(1, f"Đã chạm trong phiên: {', '.join(text for _, text in live)}.",
                           keys=[key for key, _ in live]))
    lines += [_line(1, text, [a]) for a, text in wrong]
    if unsure:
        lines.append(_line(1, f"Chưa so được cảnh báo giá: {', '.join(dict.fromkeys(unsure))}."))
    if gave_up:
        lines.append(_line(1, "Cảnh báo giá hết hạn mà chưa so được: "
                              + ", ".join(f"{_short_cond(a)} ({why})" for a, why in gave_up)
                              + ". Còn muốn canh thì đặt lại.", [a for a, _ in gave_up]))
    if missing:
        lines.append(_line(4, f"Cảnh báo giá chưa kiểm được vì thiếu giá: {', '.join(dict.fromkeys(missing))}."))
    if short:
        lines.append(_line(4, f"Chưa so được vì chưa đủ 51 phiên giá: {', '.join(short)}. Đủ thì tự kiểm."))
    if stopped:
        lines.append(_line(4, "Chỉ số đã dừng, thôi kiểm cảnh báo: "
                              + ", ".join(_short_cond(a) for a in stopped) + ".", stopped))
    if expired:
        lines.append(_line(4, "Cảnh báo giá hết hạn, thôi kiểm: "
                              + ", ".join(_short_cond(a) for a in expired) + ".", expired))
    return {"lines": lines, "checked": done, "compared": compared, "stocks": stocks,
            "uncompared": list(dict.fromkeys(late)), "unchecked": list(dict.fromkeys(unchecked))}


def _line(group: int, text: str, alerts: Collection[dict] = (), keys: Collection[str] = ()) -> dict:
    return {"group": group, "text": text, "alerts": list(alerts), "keys": list(keys or map(alert_key, alerts))}


def _recall(memo) -> "tuple[date | None, dict | None, date | None, bool]":
    """(ngày bar cuối đã kiểm, neo ghi lúc đó, mốc trước lần Live bắn còn nghi, lần đó mới nói là chưa có giá
    chốt) từ một ô của `checked`."""
    memo = memo if isinstance(memo, dict) else {"day": memo}
    return _day(memo.get("day")), memo.get("anchor"), _day(memo.get("before")), bool(memo.get("no_close"))


def _anchor_now(ticker: str, raw: list, made: date, seen: date) -> "dict | None":
    """Neo theo giá kho TỐI NAY tại bar `seen`, cho alert không có neo dùng được: kho đổi cơ sở tối
    sau thì vẫn đo ra dù sổ sự kiện không biết. Đã có quyền từ lúc đặt mức thì mức gốc không còn cùng
    cơ sở với bar này ⇒ None, tiếp tục quy đổi theo tiêu đề."""
    close = next((c for d, c, _ in raw if d == seen), None)
    if close is None or _events(ticker, made, seen):
        return None
    return {"date": seen.isoformat(), "close": close}


def _level(a: dict, anchor: "dict | None", ticker: str, day: date, warehouse) -> dict:
    """Mức của một cổ phiếu theo cơ sở giá của `day` (`vnstock_holdings.effective_stop`). `review` = chưa
    chắc, `stop` khi đó là số CAO nhất có thể đúng: giá chưa xuống tới nó thì chắc chắn chưa chạm mức
    dưới, còn chưa LÊN tới nó thì không nói được gì về mức trên. `low` = số thấp khi cùng một cổ tức tiền mặt
    đọc ra hai mức."""
    from vnstock_holdings import effective_stop
    eff = effective_stop(ticker, {"stop": float(a["target"]), "anchor": anchor,
                                  "set_on": str(a.get("created_at") or day)[:10]}, day, warehouse)
    # Câu viết cho trang Danh mục: ở đó có nút lưu lại mức.
    return {**eff, "low": eff.get("low") or eff["stop"],
            "note": eff["note"].replace("lưu lại mức để xác nhận", "đặt lại cảnh báo")}


def _live_miss(a: dict, anchor: "dict | None", day: date, warehouse, has_close: bool) -> "tuple[str, str]":
    """Trang Live so mức GỐC (sổ sự kiện có thể chưa biết ngày quyền lúc đó). (câu đính chính khi giá lúc bắn
    chưa tới mức đã quy đổi | "", vì sao chưa chắc lần bắn đúng | ""). `has_close` = kho đã có giá chốt từ `day` trở đi;
    chưa có thì kho cũng chưa cho thấy nó đổi cơ sở."""
    ticker, price = _tk(a), float(a.get("fired_price") or 0)
    if (not _valid(a) or a["condition"] not in LEVELS or in_points(ticker) or price <= 0
            or day == _day(a.get("created_at"))):
        return "", ""
    eff, above = _level(a, anchor, ticker, day, warehouse), a["condition"] == "above"
    if eff["status"] != "ok":
        return "", eff["note"]
    reached = price >= eff["stop"] if above else price <= eff["stop"]
    if eff.get("review") and reached != above:          # chỉ mức CAO đã tới (dưới) hoặc chưa tới (trên): chưa chắc
        return "", eff["note"]
    if reached or eff["stop"] == float(a["target"]) or (above and price >= eff["low"]):
        return "", "" if has_close else _NO_CLOSE
    return (f"Trang Live báo nhầm {_short_cond(a)} lúc {str(a['fired_at'])[11:16]} ngày {day:%d/%m}: giá lúc đó "
            f"{_money(ticker, price)}, mức này nay là {_money(ticker, eff['stop'])} ({eff['note']}). "
            "Cảnh báo vẫn được kiểm tiếp."), ""


def _check_bar(a: dict, ticker: str, rows: list, i: int, warehouse, unit: float,
               newest: date) -> "tuple[str, str]":
    """(chữ khi chạm | "", lý do khi KHÔNG so được | "") của alert tại bar thứ `i`; `newest` = ngày bar cuối
    kho đang có của mã."""
    day, price, volume = rows[i]
    cond, target = a["condition"], float(a.get("target") or 0)
    if cond in LEVELS:
        note, prices, eff = "", [price], {}
        if not in_points(ticker):
            eff = _level(a, a["anchor"], ticker, day, warehouse)
            if eff["status"] != "ok":
                return "", eff["note"] or "không quy đổi được mức"
            target, note = eff["stop"], eff["note"]
            prices += _before_small_rights(ticker, price, day, newest)
        reached = [p >= target if cond == "above" else p <= target for p in prices]
        if not all(reached):
            if any(reached):
                closes = " hay ".join(_money(ticker, p) for p in prices)
                return "", (f"phiên {day:%d/%m} đóng cửa {closes} tuỳ kho đã trừ cổ tức sau đó chưa, chưa rõ đã tới "
                            f"mức báo {_money(ticker, target)}")
            if eff.get("review"):       # còn sự kiện không đọc được tỉ lệ thì "chưa tới mức" cũng chưa chắc
                return "", eff["note"]
            if cond == "above" and max(prices) >= eff.get("low", target):
                return "", (f"đóng cửa {_money(ticker, price)}, chưa rõ mức đúng là {_money(ticker, target)} hay "
                            f"{_money(ticker, eff['low'])}, đặt lại cảnh báo theo giá hôm nay")
            return "", ""
        return (f"đóng cửa {_money(ticker, price)}, {'lên' if cond == 'above' else 'xuống'} tới mức báo "
                f"{_money(ticker, target)}{_set_on(a)}" + (f", {note}" if note else "")), ""
    if cond == "volume_above":
        return (f"khớp {volume:,.0f} cp, mức báo {target:,.0f} cp" if volume >= target else ""), ""

    if cond in MA50 and i < 50:
        return "", ""                       # `evaluate_close` đã nói mã chưa đủ phiên
    if i == 0:
        return "", "chưa có phiên trước để so"
    prevs, why = _prev_closes(a, ticker, rows, i, unit)
    if why:
        return "", why
    prev = rows[i - 1][1]
    if cond in MA50:
        ma, prev_ma = (sum(p for _, p, _ in rows[k - 49:k + 1]) / 50 for k in (i, i - 1))
        crossed = (prev >= prev_ma and price < ma) if cond == "ma50_below" else (
            prev <= prev_ma and price > ma)
        way = "xuống dưới" if cond == "ma50_below" else "lên trên"
        return (f"đóng cửa {_money(ticker, price)}, cắt {way} đường trung bình 50 phiên "
                f"({_money(ticker, ma)})" if crossed else ""), ""
    changes = [round((price / p - 1) * 100, 2) for p in prevs]
    reached = [c >= target if cond == "change_up" else c <= -target for c in changes]
    if not all(reached):
        return "", (f"{day:%d/%m} là ngày không hưởng quyền, chưa rõ giá phiên trước đã trừ cổ tức chưa"
                    if any(reached) else "")
    change = changes[0]
    return (f"đóng cửa {_money(ticker, price)}, {'tăng' if change > 0 else 'giảm'} "
            f"{abs(change):,.1f}% trong phiên, mức báo {target:,.1f}%"), ""


def _prev_closes(a: dict, ticker: str, rows: list, i: int, unit: float) -> "tuple[list, str]":
    """Giá phiên trước theo cơ sở của bar `i` (hai số khi chưa rõ kho đã trừ cổ tức nhỏ chưa), hoặc lý
    do không biết. Thiếu bước này thì mọi đợt thưởng cổ phiếu thành "giảm 33%". Bằng chứng: giá kho tại
    ngày neo bây giờ bằng giá lúc tạo alert sau khi trừ hết các quyền."""
    from vnstock_basis_guard import TOL
    day, (prev_day, prev, _) = rows[i][0], rows[i - 1]
    rights = [] if in_points(ticker) else _events(ticker, prev_day, day)
    if not rights:
        return [prev], ""
    anchor = a.get("anchor") or {}
    start = _day(anchor.get("date"))
    now = next((price for d, price, _ in rows if d == start), None)
    if now:
        before = _ex_price(float(anchor["close"]) * unit, _events(ticker, start, prev_day))
        after = _ex_price(before, rights)
        if after and abs(now / after - 1) <= TOL:
            if abs(after / before - 1) > TOL:
                return [prev], ""
            # Cổ tức nhỏ hơn sai số: kho được nối tiếp mà không điều chỉnh lại, chỉ bar cuối cũ bị ghi
            # đè ⇒ chỉ neo đúng tại bar đó mới cho biết nó đã trừ cổ tức chưa.
            cut = _ex_price(prev, rights)
            if start != prev_day:
                return [prev, cut], ""
            return [prev if abs(now - after) <= abs(now - before) else cut], ""
    return [], f"{day:%d/%m} là ngày không hưởng quyền, giá trước đó trong kho có thể chưa điều chỉnh"


def _before_small_rights(ticker: str, price: float, day: date, newest: date) -> list:
    """[giá chưa trừ các cổ tức nhỏ sau `day`], hoặc [] khi không có. Cổ tức nhỏ hơn sai số không làm kho điều
    chỉnh lại cả chuỗi, updater chỉ ghi đè bar cuối cũ bằng giá đã trừ: khi so bù thì không biết bar này là giá
    nào. Quyền lớn hơn thì cả chuỗi đổi, `effective_stop` đo được ở neo."""
    from vnstock_basis_guard import TOL
    from vnstock_corp_ratio import combine, without_repeats
    from vnstock_strategy import _round_to_tick
    by_day = [list(rows) for _, rows in groupby(_events(ticker, day, newest), key=lambda e: e["ex_date"])]
    before = price
    for rows in reversed(by_day):
        if c := combine(without_repeats([e["title"] for e in rows])):
            before = before * (1 + c["share_ratio"]) + c["cash_vnd"]
    if before != price:             # kho làm tròn tới 10 đồng: giá thật nằm đúng bước giá
        before = _round_to_tick(before / 1000, ticker) * 1000
    return [before] if before != price and abs(price / before - 1) <= TOL else []


def _ex_price(price: float, events: list[dict]) -> float:
    """`price` (đồng) sau khi trừ hết `events`; 0 khi có tiêu đề không đọc được tỉ lệ."""
    from vnstock_corp_ratio import adjusted_price
    for _, same_day in groupby(events, key=lambda e: e["ex_date"]):
        price = adjusted_price(price, [e["title"] for e in same_day]) or 0
    return price


def _events(ticker: str, after: date, through: date) -> list[dict]:
    import vnstock_events
    return vnstock_events.price_events(ticker, after, through)


def _bars(ticker: str, warehouse) -> list:
    """[(ngày, giá đóng cửa, khối lượng)] tăng dần, theo đơn vị KHO (`_unit` đổi cổ phiếu ra đồng).
    Chỉ số không đi qua loader chung: loader chia 1000 mọi chuỗi không có ô nào ≤ 500."""
    prices = Path(warehouse) / "prices"
    points = in_points(ticker)
    if points:
        from vnstock_horizons_state import load_vnindex, read_ticker
        df = read_ticker(prices / f"ticker={ticker}")
        if ticker == "VNINDEX" and not df.empty:        # luật thang điểm của VNINDEX nằm ở đó
            df["close"] = df["time"].dt.date.map(dict(zip(*load_vnindex(Path(warehouse)))))
    else:
        from vnstock_strategy import _load_history_from_parquet
        df = _load_history_from_parquet(ticker, days=0, prices_dir=prices)
    if df.empty:
        return []
    df = df[df["close"] > 0]
    # Kho lưu float32: 24.6 đọc ra 24.600000381.
    return [(t.date(), round(float(c), 2 if points else 4), float(v))
            for t, c, v in zip(df["time"], df["close"], df["volume"])]


def _unit(bars: list, target: float = 0) -> int:
    """Nhân giá kho của cổ phiếu với bao nhiêu để ra đồng. Kho là nghìn đồng, trừ mã vài trăm đồng:
    loader chung để nguyên chuỗi ≤ 500 vì không biết 400 là 400 đồng hay 400 nghìn. Dấu hiệu là bước
    giá: giá theo đồng luôn chia hết cho 10, giá theo nghìn thì không thể cả chuỗi như vậy (trừ chuỗi
    đứng yên, nên mức người dùng gõ được hỏi trước)."""
    closes = [c for _, c, _ in bars]
    if target and 0.2 <= closes[-1] * 1000 / target <= 5:
        return 1000
    return 1 if max(closes) >= 100 and all(c % 10 == 0 for c in closes) else 1000


def _unit_doubt(bars: list, target: float) -> str:
    """Câu hỏi lại khi mức lệch ~1000 lần so với giá đóng cửa cuối; "" khi cùng thang."""
    from vnstock_price_units import normalize_live_price
    close = bars[-1][1] * _unit(bars, target)
    meant = normalize_live_price(close, target)
    if meant == target:
        return ""
    return (f"mức {target:,.10g} đồng lệch khoảng 1,000 lần so với giá đóng cửa {close:,.0f} đồng, "
            f"có phải ý bạn là {meant:,.0f}?")


def _start(a: dict, session: date) -> date:
    """Ngày coi như đã kiểm xong khi alert chưa được kiểm lần nào: tạo sau giờ đóng cửa thì người
    dùng đã biết giá phiên đó, phiên đầu tiên là phiên sau."""
    from vnstock_rollup import _SESSION_CLOSE_CUTOFF
    made = _made_at(a)
    if made is None:
        return session - timedelta(days=1)
    return made.date() - timedelta(days=0 if made.time() >= _SESSION_CLOSE_CUTOFF else 1)


def _valid(a: dict) -> bool:
    try:
        target = float(a.get("target") or 0)
    except (TypeError, ValueError):
        return False
    return bool(_tk(a)) and a.get("condition") in CONDITIONS and (a["condition"] in MA50 or target > 0)


def _day(v) -> "date | None":
    try:
        return date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None


def _made_at(a: dict) -> "datetime | None":
    try:
        return datetime.fromisoformat(str(a.get("created_at")))
    except ValueError:
        return None


def _tk(a: dict) -> str:
    return str(a.get("ticker") or "").strip().upper()


# ── Chữ ─────────────────────────────────────────────────────────────────────

def _money(ticker: str, v: float) -> str:
    """Cổ phiếu in theo nghìn như dòng mức cắt lỗ: hai dòng nằm cùng một tin, có khi cùng một giá đóng cửa."""
    from vnstock_holdings import price_text
    return f"{v:,.2f}" if in_points(ticker) else price_text(v)


def _on(day: date, session: date) -> str:
    return "" if day == session else f" ngày {day:%d/%m}"


def _set_on(a: dict) -> str:
    made = _day(a.get("created_at"))
    return f" đặt ngày {made:%d/%m}" if made else ""


def _noted(a: dict) -> str:
    from vnstock_ops_alerts import _short
    note = _short(a.get("note"), 80)
    return f" (bạn ghi: {note})" if note else ""


def _short_cond(a: dict) -> str:
    """``SSI <= 24.50`` — tên alert gọn cho các dòng gộp."""
    ticker, target = _tk(a), float(a.get("target") or 0)
    return f"{ticker} " + {
        "above": f">= {_money(ticker, target)}", "below": f"<= {_money(ticker, target)}",
        "change_up": f"tăng >= {target:,.1f}%", "change_down": f"giảm >= {target:,.1f}%",
        "volume_above": f"khối lượng >= {target:,.0f}",
        "ma50_below": "xuống dưới TB 50 phiên", "ma50_above": "lên trên TB 50 phiên",
    }.get(a.get("condition"), "")
