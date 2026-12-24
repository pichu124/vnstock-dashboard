#!/usr/bin/env python3
"""vnstock_holdings_feed.py — hạn quyền mua và người nội bộ đăng ký BÁN, cho mã đang giữ.

Nguồn: connector SSI, đúng HAI tool, một lượt `claude -p` mỗi tối. Connector gắn tài khoản Claude ⇒ chỉ đi
qua `vnstock_claude_cli.complete_mcp`; số và chữ đọc THẲNG `tool_result`, không qua chữ model.

- Quyền mua: `marketdata_list_share_issue` trả TOÀN thị trường theo issue_date. Trong lúc còn hạn đăng ký thì
  issue_date = ngày không hưởng quyền, nên hai khung 30 ngày phủ cửa sổ dài nhất đã thấy (TCI: 58 ngày); quyền
  còn trong sổ mà cũ hơn thế thì hỏi thêm đúng khung của nó, vì hạn có thể được dời (`_far`).
  Dòng đã thấy nằm lại trong sổ tới khi quá hạn đăng ký `KEEP_DAYS` ngày.
- Nội bộ: `marketdata_list_corporate_actions`, mỗi mã một lượt gọi, KHÔNG lọc eventCode (đo 24/12/2026: có
  lọc thì trả rỗng mà vẫn "ok").

Trả rỗng mà vẫn "ok" trông y như "không có gì", nên `rights_ok` / `insider_ok` (phiên gần nhất kiểm ĐỦ) chỉ
tiến khi: đúng lệnh đã lên kế hoạch có kết quả đọc được và trọn vẹn, khung phát hành nào cũng có dòng, mã đối
chứng `CONTROL` có dòng, các trường dùng để phân loại vẫn còn, và trang đầy phải nối được với lần kiểm đủ
trước. Phần hỏng giữ dữ liệu cũ.

Chưa biết desktop gọi được hai tool này hay không ⇒ bước đêm chỉ chạy sau khi `--probe` đạt một lần.

Kho: `_meta/holdings_feed.json`. Trang Danh mục và tin tối đọc qua `view()`.
Nút vặn: VNSTOCK_HOLDINGS_FEED=0 tắt · VNSTOCK_MCP_SSI_SERVER (tên server, chung với kho đa tài sản).

    python run.py holdings-feed --probe     # 🖥️ DESKTOP, một lần để bật
    python run.py holdings-feed --show
"""
from __future__ import annotations

import argparse
import contextlib
import html
import json
import os
import re
import sys
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

import vnstock_claude_cli as cc
import vnstock_futures_foreign as ff
from vnstock_assets_mcp import DEFAULT_SSI, ENV_SSI
from vnstock_parquet_io import write_json_atomic
from vnstock_rollup import StoreUnreadable, get_hostname, read_existing, session_covered_at

WAREHOUSE = Path(__file__).resolve().parent / "data_warehouse"
STATE_NAME = "holdings_feed.json"
SCHEMA = 1

ENV_SWITCH = "VNSTOCK_HOLDINGS_FEED"
T_ISSUE = "marketdata_list_share_issue"
T_ACTIONS = "marketdata_list_corporate_actions"
CONTROL = "HPG"                      # 3 tháng nào cũng có sự kiện
MAX_TICKERS = 10
PAGE = 20                            # tool chỉ nhận 10, 20, 50, 100 dòng mỗi trang
WINDOW_DAYS = 30                     # range=1m
ACTIONS_DAYS = 90                    # range=3m
KEEP_DAYS = 7
REACH_DAYS = 60                      # người nội bộ chỉ được giao dịch trong 30 ngày, công bố trước vài ngày
TIMEOUT_S = 420
MAX_TURNS = 16
ERR_CAP = 200
NOT_ON = "chưa bật: chạy `python run.py holdings-feed --probe` trên 🖥️ DESKTOP"
RIGHTS = "hạn quyền mua"             # tên phần quyền mua trong `unknown`, cạnh các mã
_TICKER = re.compile(r"^[A-Z0-9]{3,10}$")
_EMPTY = {"schema": SCHEMA, "probe_ok_at": None, "run_at": None, "session": None, "error": None,
          "rights": [], "rights_ok": None, "insiders": [], "insider_ok": {}, "unknown": {}, "skipped": []}
_LABELS = {"cá nhân/tổ chức thực hiện giao dịch": "person", "tên người nội bộ liên quan": "related",
           "chức vụ hiện tại": "position", "mối quan hệ": "relation", "loại đăng ký giao dịch": "kind",
           "số lượng cp đăng ký giao dịch": "quantity", "thời gian thực hiện giao dịch": "window"}
_REGISTER, _RESULT = "thông báo đăng ký giao dịch nội bộ", "kết quả giao dịch nội bộ"      # trong tiêu đề
_CONTROL_FIELDS = ("event_title", "public_date", "event_list_code")
_TOP_ROLES = ("chủ tịch hđqt", "tổng giám đốc")       # đầu chức vụ, nên "Phó …" tự rơi


def enabled() -> bool:
    return (os.environ.get(ENV_SWITCH) or "1").strip().lower() not in ff._OFF


def _dm(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}"


# ── File trạng thái ──────────────────────────────────────────────────────────
def state_path(warehouse=None) -> Path:
    return Path(warehouse or WAREHOUSE) / "_meta" / STATE_NAME


def _read_state(path: Path) -> dict:
    st = {**_EMPTY, **json.loads(path.read_text(encoding="utf-8"))}
    ok = all(isinstance(st[k], dict) for k in ("insider_ok", "unknown")) and all(
        isinstance(st[k], list) for k in ("rights", "insiders", "skipped"))
    if not (ok and all({"symbol", "exright", "sub_end", "right_code"} <= set(r) for r in st["rights"])
            and all({"symbol", "to", "key"} <= set(r) for r in st["insiders"])):
        raise ValueError("sai định dạng")
    return st


def load_state(warehouse=None) -> dict:
    """Chưa có file ⇒ trạng thái rỗng; có mà không đọc được ⇒ `StoreUnreadable`."""
    return read_existing(state_path(warehouse), _read_state, dict(_EMPTY))


def _tk(row: dict) -> str:
    return str(row.get("ticker") or "").strip().upper()


def _load_book(warehouse=None) -> "tuple[list[dict], list[dict]]":
    """(vị thế, sổ bán). File hỏng ⇒ raise (OSError/ValueError), không coi là không giữ gì."""
    from vnstock_holdings import load_positions, load_sales
    wh = Path(warehouse or WAREHOUSE)
    return load_positions(wh), load_sales(wh)


def _held(positions: "list[dict] | None") -> "list[str]":
    return list(dict.fromkeys(t for t in map(_tk, positions or []) if t))


def _owners(positions, sales, rights: "list[dict]", session: str) -> "set[str]":
    """Mã có thể còn quyền mua: đang giữ, vừa bán trong tầm hai khung phát hành (bán từ ngày không hưởng quyền
    thì quyền ở lại với người bán), hoặc có quyền đã nằm trong sổ."""
    since = (date.fromisoformat(session) - timedelta(days=2 * WINDOW_DAYS)).isoformat()
    sold = [s for s in sales or [] if str(s.get("sell_date") or "")[:10] >= since]
    return {*_held(positions), *_held(sold), *(r["symbol"] for r in rights if entitled_shares(r, positions, sales))}


def _askable(held: "list[str]") -> "list[str]":
    """Mã hợp lệ, `CONTROL` đứng đầu để không bao giờ rơi ra ngoài trần."""
    return sorted((t for t in held if _TICKER.match(t)), key=lambda t: t != CONTROL)


# ── Lượt gọi ─────────────────────────────────────────────────────────────────
def _far(state: dict, positions, sales, today: date) -> "list[str]":
    """Ngày phát hành cần hỏi thêm khi đã ra ngoài hai khung thường: quyền người dùng có (hạn còn có thể dời),
    và một khung xa hơn nếu chưa kiểm đủ lần nào hoặc lần kiểm đủ trước đã cũ hơn hai khung."""
    far = [r["exright"] for r in state["rights"] if entitled_shares(r, positions, sales)]
    if (state["rights_ok"] or "") < (today - timedelta(days=2 * WINDOW_DAYS)).isoformat():
        far.append((today - timedelta(days=3 * WINDOW_DAYS)).isoformat())
    return far


def build_plan(today: date, tickers: "list[str]", far: "list[str]" = ()) -> "list[dict]":
    p = ff.ssi_prefix()
    back = {0, 1} | {max(0, ((today - date.fromisoformat(d)).days - 1) // WINDOW_DAYS) for d in far}
    plan = [{"key": RIGHTS, "tool": p + T_ISSUE, "input": {
        "range": "1m", "dateType": "IssueDate", "toDate": f"{today - timedelta(days=n * WINDOW_DAYS):%d/%m/%Y}"}}
            for n in sorted(back)]
    return plan + [{"key": t, "tool": p + T_ACTIONS, "input": {"symbol": t, "range": "3m", "pageSize": PAGE}}
                   for t in dict.fromkeys([*tickers, CONTROL])]


def _collect(user: str, system: str, allowed: "list[str]") -> "tuple[list, str | None, dict]":
    return cc.complete_mcp(user, system=system, allowed_tools=allowed, timeout_s=TIMEOUT_S,
                           max_turns=MAX_TURNS, tag="holdings_feed")


def _ask(plan: "list[dict]", collect=None) -> "tuple[list, dict]":
    """([(lệnh, [dòng thô], lỗi)], info). Mỗi lệnh phải tự có kết quả: `complete_mcp` chỉ báo lỗi khi KHÔNG
    lượt gọi nào thành công."""
    system, user = ff.build_prompt(plan)
    exchanges, err, info = (collect or _collect)(user, system, sorted({p["tool"] for p in plan}))
    return [(p, *_answer(p, exchanges or [], err)) for p in plan], info or {}


def _answer(call: dict, exchanges: "list[dict]", err: "str | None") -> "tuple[list, str | None]":
    """Ghép theo tool + TOÀN BỘ tham số: model tự thêm eventCode thì nguồn trả rỗng mà vẫn "ok". Gọi lại nhiều
    lần thì lấy câu trả lời có dòng và trọn vẹn; chỉ có câu thiếu thì trả dòng KÈM lỗi."""
    def same(e):
        got = {k: str(v) for k, v in (e.get("input") or {}).items() if v not in (None, "")}
        return e.get("name") == call["tool"] and got == {k: str(v) for k, v in call["input"].items()}
    why = f"model không gọi đúng lệnh này{f' ({err})' if err else ''}"
    field = "share_issues" if call["key"] == RIGHTS else "corporate_actions"
    best = None
    for e in filter(same, exchanges):
        text = e.get("text")
        if text is None:
            continue
        data = None if e.get("is_error") else ff._loads(text)
        if e.get("is_error") or (isinstance(data, dict) and (
                data.get("error") or str(data.get("status") or "ok").lower() != "ok")):
            why = f"SSI báo lỗi: {ff.tool_error_text(text)}"[:ERR_CAP]
            continue
        inner, meta = (data.get("data"), data.get("meta")) if isinstance(data, dict) else (None, None)
        rows = inner.get(field) if isinstance(inner, dict) else None
        if not (isinstance(rows, list) and all(isinstance(r, dict) for r in rows)):
            why = f"không đọc được kết quả: {' '.join(text.split())}"[:ERR_CAP]
            continue
        # Trang đầy thì còn trang sau là bình thường: `_reaches_back` xét.
        more = isinstance(meta, dict) and meta.get("nextCursor") and len(rows) != call["input"].get("pageSize")
        if rows and not more:
            return rows, None
        if best is None or (rows and not best[0]):
            best = rows, "SSI chỉ trả một phần" if more else None
    return best or ([], why)


# ── Đọc từng dòng ────────────────────────────────────────────────────────────
def _date(row: dict, field: str, required: bool = False) -> "str | None":
    raw = str(row.get(field) or "").strip()
    iso = ff._iso(raw)
    if iso is None and (raw or required):
        raise ValueError(f"{field}={raw!r}")
    return iso


def parse_right(row: dict) -> "dict | None":
    """None = không phải quyền mua: cổ tức, thưởng, hoặc dòng loại 7 ("còn lại") không có dấu vết nào của quyền
    như ESOP, riêng lẻ. Là quyền mua mà thiếu ngày/tỉ lệ, hoặc giá có mà không đọc được ⇒ ValueError."""
    own, earn = (ff._float(row.get(f"exercise_ratio_{k}")) or 0 for k in ("own", "earn"))
    ratio = own > 0 and earn > 0
    if ff._int(row.get("issue_method_code")) != 7 or not (ratio or any(row.get(k) for k in (
            "right_code", "exright_date", "right_transfer_period_start", "right_transfer_period_end"))):
        return None
    if row.get("right_code") and (gone := {"issue_price", "subscription_period_end"} - row.keys()):
        raise ValueError(f"thiếu trường {', '.join(sorted(gone))}")
    price = ff._float(row.get("issue_price"))
    if price is None and row.get("issue_price") not in (None, ""):
        raise ValueError(f"issue_price={row['issue_price']!r}")
    if (price or 0) <= 0 or not row.get("subscription_period_end"):
        return None
    if not ratio:
        raise ValueError("thiếu tỉ lệ")
    return {"symbol": str(row.get("symbol") or "").upper(), "ratio_own": own, "ratio_earn": earn, "price": price,
            "exright": _date(row, "exright_date", True), "sub_start": _date(row, "subscription_period_start"),
            "sub_end": _date(row, "subscription_period_end", True),
            "transfer_end": _date(row, "right_transfer_period_end"), "right_code": row.get("right_code") or None}


def _same_right(a: dict, b: dict) -> bool:
    """Cùng một đợt quyền, kể cả khi mã quyền có sau hoặc ngày không hưởng quyền bị dời."""
    if a["right_code"] and b["right_code"]:
        return a["right_code"] == b["right_code"]
    return (a["symbol"], a["exright"]) == (b["symbol"], b["exright"])


def _plain(text) -> str:
    """HTML (có khi bị escape hai lớp) → chữ thường, mỗi <br> một dòng."""
    s = str(text or "")
    while (once := html.unescape(s)) != s:
        s = once
    return unicodedata.normalize("NFC", re.sub(r"<[^>]*>", "", re.sub(r"(?i)<br\s*/?>", "\n", s)))


def _roles(position) -> "list[str]":
    text = re.sub(r"(?i)hội đồng quản trị", "HĐQT", " ".join(_plain(position).split()))
    return [p.strip() for p in re.split(r"[,;]|\bkiêm\b", text) if p.strip()]


def _quantity(text: str) -> int:
    m = re.match(r"\d{1,3}(?:[., ]\d{3})+|\d+", text)
    if not m or not (n := int(re.sub(r"\D", "", m.group()))):
        raise ValueError(f"số lượng {text!r}")
    return n


def _deal_fields(row: dict) -> "tuple[dict, list]":
    """({trường: chữ}, [ngày bắt đầu, ngày kết thúc]) trong mô tả."""
    got = {}
    for line in _plain(row.get("event_description")).splitlines():
        label, _, value = line.strip().lstrip("-• ").partition(":")
        if key := _LABELS.get(label.strip().casefold()):
            got[key] = " ".join(value.split())
    return got, [ff._iso(d) for d in re.findall(r"\d{1,2}/\d{1,2}/\d{4}", got.get("window", ""))]


def parse_insider(row: dict, want: str = _REGISTER) -> "dict | None":
    """None = không phải đăng ký (`want=_RESULT`: kết quả) BÁN của người nội bộ. Đúng loại mà không đọc được, hoặc
    dòng giao dịch nội bộ có tiêu đề lạ ⇒ ValueError.
    `position` là chức vụ của NGƯỜI NỘI BỘ: của `related` nếu có, không thì của `person`."""
    title = _plain(row.get("event_title")).casefold()
    if want not in title:
        if str(row.get("event_list_code") or "").startswith("DD") and not (_REGISTER in title or _RESULT in title):
            raise ValueError(f"tiêu đề {title[:80]!r}")
        return None
    got, days = _deal_fields(row)
    kind = got.get("kind", "").casefold()
    if kind and kind != "bán":
        return None
    if not kind or not got.get("person") or len(days) != 2 or not all(days):
        raise ValueError("đăng ký thiếu loại, người hoặc thời gian")
    out = {"symbol": str(row["symbol"]).upper(), "person": got["person"], "related": got.get("related", ""),
           "position": ", ".join(_roles(got.get("position"))), "relation": got.get("relation", ""),
           "quantity": _quantity(got.get("quantity", "")), "from": days[0], "to": days[1],
           "public_date": _date(row, "public_date")}
    return {**out, "key": "|".join(str(out[k]) for k in ("symbol", "person", "from", "to", "quantity"))}


def _deal_id(deal: dict) -> tuple:
    """Kết quả giao dịch mang lại đúng bốn thứ này của đăng ký; ngày kết thúc thì có thể sớm hơn."""
    return deal["symbol"], deal["person"], deal["from"], deal["quantity"]


def _over(row: dict, session: date) -> bool:
    """Đăng ký chắc chắn đã hết hiệu lực dù không đọc được hết: không còn gì để báo."""
    _, days = _deal_fields(row)
    public = ff._iso(row.get("public_date"))
    return bool(len(days) == 2 and days[1] and days[1] < session.isoformat()
                or public and public < (session - timedelta(days=REACH_DAYS)).isoformat())


def _reaches_back(rows: "list[dict]", last_ok: "str | None", session: date) -> bool:
    """Trang đầy có thể đã đẩy mất dòng: phải thấy dòng CŨ HƠN lần kiểm đủ trước (dòng đăng tối hôm đó, sau
    lượt kiểm, cũng tính là chưa thấy), hoặc cũ hơn mọi đăng ký còn hiệu lực."""
    if len(rows) < PAGE:
        return True
    floor = max(last_ok or "", (session - timedelta(days=REACH_DAYS)).isoformat())
    return min(_date(r, "public_date", True) for r in rows) < floor


def _join(unknown: dict) -> "str | None":
    """{phần chưa kiểm được: lý do} → một dòng, các mã cùng lý do đi chung."""
    by_why: dict = {}
    for name, why in unknown.items():
        by_why.setdefault(why, []).append(name)
    out = []
    for why, names in by_why.items():
        ts = ", ".join(n for n in names if n != RIGHTS)
        what = [RIGHTS] * (RIGHTS in names) + [f"người nội bộ đăng ký bán của {ts}"] * bool(ts)
        out.append(f"{' và '.join(what)} ({why})")
    return "; ".join(out) or None


# ── Lượt đêm ─────────────────────────────────────────────────────────────────
def _read_rights(answers: list, owners: "set[str]") -> "tuple[list[dict], str | None]":
    """([quyền mua], vì sao chưa kiểm đủ). Dòng hỏng của mã không liên quan không chặn cả thị trường."""
    rows, why = [], None
    if (every := [r for a in answers for r in a[1]]) and not any(
            r.get("symbol") and ff._int(r.get("issue_method_code")) for r in every):
        why = "không dòng nào đọc được symbol và issue_method_code, nguồn có thể đã đổi trường"
    for call, raw, err in answers:
        why = why or err or (None if raw else f"không có dòng nào tới {call['input']['toDate'][:5]}, "
                                              "nguồn có thể đang hỏng")
        for r in raw:
            try:
                rows.append(parse_right(r))
            except ValueError as e:
                if str(r.get("symbol") or "").upper() in owners:
                    why = why or f"không đọc được quyền mua {r['symbol']}: {e}"
    return [r for r in rows if r], why


def _control_error(rows: "list[dict]", err: "str | None") -> "str | None":
    """Vì sao mã đối chứng cho thấy nguồn đang hỏng. Có dòng mà mất trường phân loại thì cũng là hỏng."""
    gone = [k for k in _CONTROL_FIELDS if not any(r.get(k) for r in rows)]
    if not gone:
        return None
    return f"mã đối chứng {CONTROL}: " + (
        f"không dòng nào có {', '.join(gone)}, nguồn có thể đã đổi trường" if rows
        else err or "không có dòng nào, nguồn có thể đang hỏng")


def _read_insiders(ticker: str, raw: "list[dict]", last_ok,
                   session: date) -> "tuple[list[dict], set[tuple], str | None]":
    """([đăng ký bán], {`_deal_id` đã có kết quả}, vì sao chưa kiểm đủ)."""
    if any(str(r.get("symbol") or "").upper() != ticker for r in raw):
        return [], set(), "SSI trả dòng của mã khác"
    rows, closed, why = [], set(), None
    for r in raw:
        with contextlib.suppress(ValueError):            # kết quả không đọc được thì đăng ký cứ hiện tới hết hạn
            if done := parse_insider(r, _RESULT):
                closed.add(_deal_id(done))
        try:
            rows.append(parse_insider(r))
        except ValueError as e:
            if not _over(r, session):
                why = f"có đăng ký không đọc được: {e}"
    try:
        full = _reaches_back(raw, last_ok, session)
    except ValueError:
        full = False
    return [r for r in rows if r], closed, why or (
        None if full else f"chưa kiểm hết: {PAGE} dòng mới nhất chưa phủ tới lần kiểm trước")


def _broken_state(e: StoreUnreadable) -> dict:
    return {"status": "error", "error": f"không đọc được {e}. Vẫn hỏng thì chạy lại --probe"}


def refresh(warehouse=None, now: "datetime | None" = None, *, force: bool = False, collect=None) -> dict:
    """Lượt đêm. No-op khi tắt, chưa probe đạt, không có mã nào để hỏi, hoặc phiên này đã kiểm đủ. Phần nào
    hỏng thì giữ dữ liệu và dấu `*_ok` cũ của phần đó."""
    if not enabled():
        return {"status": "disabled", "reason": f"{ENV_SWITCH}=0"}
    try:
        state = load_state(warehouse)
    except StoreUnreadable as e:
        return _broken_state(e)
    if not state["probe_ok_at"]:
        return {"status": "skipped", "reason": NOT_ON}
    try:
        positions, sales = _load_book(warehouse)
    except (OSError, ValueError) as e:
        return {"status": "error", "error": f"không đọc được danh mục hoặc sổ bán ({e})"}
    now = now or datetime.now()
    day = session_covered_at(now)            # KHÔNG dùng ff.expected_session: bar VNINDEX hay về trễ một phiên
    session = day.isoformat()
    held, owners = _held(positions), _owners(positions, sales, state["rights"], session)
    if not owners:
        return {"status": "skipped", "reason": "không giữ mã nào"}
    valid = _askable(held)
    mine = valid[:MAX_TICKERS]
    if not force and all((x or "") >= session for x in (
            state["rights_ok"], *(state["insider_ok"].get(t) for t in mine))):
        return {"status": "skipped", "reason": f"đã kiểm phiên {session}"}
    answers, info = _ask(build_plan(now.date(), mine, _far(state, positions, sales, now.date())), collect)
    if info.get("no_exe"):
        return {"status": "skipped", "reason": "máy này không có Claude Code CLI"}
    try:
        # Lượt gọi dài nhiều phút: máy kia có thể vừa ghi xong. File biến mất thì dùng bản đã đọc.
        if (fresh := load_state(warehouse))["probe_ok_at"]:
            state = fresh
    except StoreUnreadable as e:
        return _broken_state(e)

    rights, why = _read_rights([a for a in answers if a[0]["key"] == RIGHTS], owners)
    unknown = {RIGHTS: why} if why else {}
    book = state["rights"]
    for new in rights:
        book = [r for r in book if not _same_right(r, new)] + [new]

    raw = {a[0]["key"]: a[1:] for a in answers if a[0]["key"] != RIGHTS}
    control = _control_error(*raw[CONTROL])
    recent = (now.date() - timedelta(days=ACTIONS_DAYS)).isoformat()
    insiders, insider_ok = {r["key"]: r for r in state["insiders"]}, dict(state["insider_ok"])
    for t in mine:
        rows, err = raw[t]
        if not rows and any(r["symbol"] == t and (r.get("public_date") or "") > recent for r in state["insiders"]):
            err = err or "SSI trả rỗng dù mã này có đăng ký công bố trong 3 tháng"
        found, closed, why = _read_insiders(t, rows, insider_ok.get(t), day)
        insiders.update({r["key"]: r for r in found})
        insiders = {k: r for k, r in insiders.items() if _deal_id(r) not in closed}
        if why := err or control or why:
            unknown[t] = why
        else:
            insider_ok[t] = session
    checked = RIGHTS not in unknown or any(t not in unknown for t in mine)
    unknown.update({t: "mã không hợp lệ" for t in held if t not in valid})
    keep = (day - timedelta(days=KEEP_DAYS)).isoformat()
    state = {**state, "schema": SCHEMA, "run_at": now.isoformat(timespec="seconds"), "session": session,
             "machine": get_hostname(), "error": _join(unknown), "unknown": unknown,
             "rights": [r for r in book if r["sub_end"] >= keep],
             "rights_ok": state["rights_ok"] if RIGHTS in unknown else session,
             "insiders": [r for r in insiders.values() if r["to"] >= session], "insider_ok": insider_ok,
             "skipped": valid[MAX_TICKERS:]}
    write_json_atomic(state, state_path(warehouse))
    return {**state, "status": "ok" if not unknown else "partial" if checked else "error"}


def probe(warehouse=None, now: "datetime | None" = None, *, collect=None) -> "tuple[bool, str]":
    """Lượt gọi thật như ban đêm nhưng chỉ với mã đối chứng. Đạt ⇒ ghi `probe_ok_at` (bật bước đêm)."""
    if not enabled():
        return False, f"Chưa đạt: {ENV_SWITCH}=0 đang tắt bước này, bỏ biến đó rồi chạy lại"
    now = now or datetime.now()
    answers, info = _ask(build_plan(now.date(), []), collect)
    out = [f"Server: {os.environ.get(ENV_SSI) or DEFAULT_SSI} (đổi tên bằng {ENV_SSI})"]
    for call, rows, err in answers:
        what = f"đợt phát hành tới {call['input']['toDate']}" if call["key"] == RIGHTS else f"sự kiện {CONTROL}"
        out.append(f"  {what}: {err or f'{len(rows):,} dòng'}")
    if info.get("cost_usd"):
        out.append(f"Chi phí lượt này: ${info['cost_usd']:,.3f}")
    if not all(rows for _, rows, _ in answers):
        return False, "\n".join([*out, "Chưa đạt: cả ba lệnh gọi đều phải có dòng"])
    try:
        state = load_state(warehouse)
    except StoreUnreadable as e:
        if not isinstance(e.__cause__, (ValueError, TypeError)):      # bị khoá: file có thể vẫn tốt
            return False, "\n".join([*out, f"Chưa đạt: không đọc được {e}"])
        state = _EMPTY                                                # nội dung hỏng, dựng lại được
    write_json_atomic({**state, "probe_ok_at": now.isoformat(timespec="seconds")}, state_path(warehouse))
    return True, "\n".join([*out, "Đạt. Bước đêm đã bật."])


# ── Đọc ra cho người ─────────────────────────────────────────────────────────
def top_role(position) -> str:
    """"Chủ tịch HĐQT" / "Tổng Giám đốc" nếu có trong chức vụ (có khi là một danh sách), không thì ""."""
    return next((r for r in _roles(position) if r.casefold().startswith(_TOP_ROLES)), "")


def notable(row: dict, adv20: "float | None") -> bool:
    """Đăng ký bán đáng báo: người đứng đầu, hoặc lượng bán từ một phiên giao dịch trung bình (`adv20` cổ
    phiếu) trở lên. Chưa biết thanh khoản ⇒ vẫn báo."""
    return bool(top_role(row.get("position"))) or not adv20 or row["quantity"] >= adv20


def entitled_shares(right: dict, positions: "list[dict]", sales: "list[dict]") -> int:
    """Số cổ phiếu có quyền: mua TRƯỚC ngày không hưởng quyền, còn giữ hoặc bán từ ngày đó trở đi."""
    def before(p):
        return _tk(p) == right["symbol"] and str(p.get("buy_date") or "")[:10] < right["exright"]
    kept = [p for p in positions or [] if before(p)]
    sold = [s for s in sales or [] if before(s) and str(s.get("sell_date") or "")[:10] >= right["exright"]]
    return int(sum(float(p.get("quantity") or 0) for p in kept + sold))


def view(warehouse, positions: "list[dict]", sales: "list[dict]", session) -> dict:
    """{"active", "error", "failing", "unreadable", "rights", "insiders", "skipped"} cho phiên `session` (date
    hoặc ISO). `rights` = quyền còn hạn đăng ký mà người dùng CÓ, kèm "shares" (số cổ phiếu có quyền);
    `insiders` = đăng ký bán còn hiệu lực ở mã đang giữ, chưa lọc `notable`; `skipped` = mã đang giữ không được
    hỏi vì quá trần (không tính là lỗi). `error` khác None ⇒ có phần chưa kiểm được cho phiên này (lý do kỹ
    thuật, cho trang và log), dữ liệu cũ vẫn trả; `failing` = tên các phần đó (`RIGHTS`, mã đang giữ);
    `unreadable` = cả file không đọc được. Không bao giờ ném."""
    out = {"active": False, "error": None, "failing": [], "unreadable": False, "rights": [], "insiders": [],
           "skipped": []}
    if not enabled():
        return out
    held: list = []
    try:
        held = _held(positions)
        state = load_state(warehouse)
        if not state["probe_ok_at"]:
            return out
        want = str(session)[:10]
        skipped = [t for t in held if t in state["skipped"]]
        stale = None if (state["session"] or "") >= want else f"chưa có lượt kiểm phiên {_dm(want)}"
        done = {t: state["insider_ok"].get(t) for t in held if t not in skipped}
        if _owners(positions, sales, state["rights"], want):
            done = {RIGHTS: state["rights_ok"], **done}
        unknown = {k: stale or state["unknown"].get(k) or "chưa có trong lượt kiểm gần nhất"
                   for k, ok in done.items() if (ok or "") < want}
        rights = [{**r, "shares": entitled_shares(r, positions, sales)}
                  for r in state["rights"] if r["sub_end"] >= want]
        return {**out, "active": True, "error": f"chưa kiểm được {_join(unknown)}" if unknown else None,
                "failing": list(unknown),
                "rights": sorted((r for r in rights if r["shares"]), key=lambda r: r["sub_end"]),
                "insiders": [r for r in state["insiders"] if r["symbol"] in held and r["to"] >= want],
                "skipped": skipped}
    except Exception as e:                                         # noqa: BLE001 — trang và tin tối vẫn phải ra
        return {**out, "active": True, "failing": [RIGHTS, *held], "unreadable": True,
                "error": f"không đọc được {STATE_NAME} ({type(e.__cause__ or e).__name__})"}


def show(warehouse=None) -> str:
    try:
        st = load_state(warehouse)
    except StoreUnreadable as e:
        return f"[holdings-feed] không đọc được {e}"
    if not st["probe_ok_at"]:
        return f"[holdings-feed] {NOT_ON}"
    out = [f"[holdings-feed] phiên {st['session'] or '—'} · chạy lúc {st['run_at'] or '—'} · máy "
           f"{st.get('machine') or '—'} · probe đạt {st['probe_ok_at']}"]
    if st["error"]:
        out.append(f"  Chưa kiểm được: {st['error']}")
    if st["skipped"]:
        out.append(f"  Chưa hỏi người nội bộ vì quá {MAX_TICKERS} mã: {', '.join(st['skipped'])}")
    out += [f"  {r['symbol']:<5} quyền mua {r['ratio_own']:g}:{r['ratio_earn']:g} giá {r['price']:,.0f} đ · GDKHQ "
            f"{r['exright']} · bán quyền tới {r['transfer_end'] or '—'} · đăng ký tới {r['sub_end']}"
            for r in sorted(st["rights"], key=lambda r: r["sub_end"])]
    out += [f"  {r['symbol']:<5} {r['person']} ({r['position']}) đăng ký bán {r['quantity']:,} cp "
            f"{r['from']} → {r['to']}" for r in st["insiders"]]
    return "\n".join(out)


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(description="Hạn quyền mua và người nội bộ đăng ký bán (connector SSI)")
    ap.add_argument("--probe", action="store_true", help="gọi thử một lượt; đạt thì bật bước đêm")
    ap.add_argument("--refresh", action="store_true", help="lượt đêm (no-op khi phiên này đã kiểm)")
    ap.add_argument("--force", action="store_true", help="gọi lại dù phiên này đã kiểm")
    ap.add_argument("--dry-run", action="store_true", help="in lệnh gọi, không gọi")
    ap.add_argument("--show", action="store_true", help="in bản mới nhất (mặc định)")
    a = ap.parse_args(argv)
    cc._ensure_env_loaded()
    if a.probe:
        ok, text = probe()
        print(text)
        return 0 if ok else 1
    if a.dry_run:
        (positions, sales), today = _load_book(), date.today()
        print(ff.build_prompt(build_plan(today, _askable(_held(positions))[:MAX_TICKERS],
                                         _far(load_state(), positions, sales, today)))[1])
        return 0
    if a.refresh or a.force:
        res = refresh(force=a.force)
        if res["status"] in ("disabled", "skipped"):
            print(f"[holdings-feed] bỏ qua: {res['reason']}")
            return 0
        print(show() if "session" in res else f"[holdings-feed] {res['error']}")
        return 1 if res["status"] == "error" else 0
    print(show())
    return 0


if __name__ == "__main__":
    sys.exit(main())
