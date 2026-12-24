#!/usr/bin/env python3
"""vnstock_exchange_status.py — cờ của Sở (cảnh báo, hạn chế, tạm ngưng) cho mã đang giữ và theo dõi.

Nguồn: connector DNSE, đúng MỘT tool `price_get_session_detail`, một lượt gọi mỗi tối. Connector gắn
tài khoản Claude ⇒ chỉ đi qua `vnstock_claude_cli.complete_mcp`; chữ của Sở đọc THẲNG `tool_result`.

Trường không có giá trị thì VẮNG trong câu trả lời, nên "không có cờ" và "nguồn đã bỏ trường này" trông
y như nhau. Mỗi lượt kèm ba mã đối chứng đang bị cờ (`CONTROLS`, đo 24/12/2026): không mã nào trong ba
mã có cờ ⇒ cả lượt là "chưa kiểm được". Ba mã cùng hết cờ thật thì phải đổi `CONTROLS`.

Chưa biết desktop gọi được DNSE hay không ⇒ bước đêm chỉ chạy sau khi `--probe` đạt một lần.

Kho: `_meta/exchange_status.json`. Trang Danh mục và tin tối đọc qua `view()`.
Nút vặn: VNSTOCK_EXCHANGE_STATUS=0 tắt · VNSTOCK_MCP_DNSE_SERVER (tên server).

    python run.py exchange-status --probe     # 🖥️ DESKTOP, một lần để bật
    python run.py exchange-status --show
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path

import vnstock_claude_cli as cc
from vnstock_exchange_map import HNX_MOVE_DATE, HNX_MOVED, hnx_halted
from vnstock_futures_foreign import tool_error_text
from vnstock_parquet_io import write_json_atomic
from vnstock_rollup import StoreUnreadable, get_hostname, read_existing, session_covered_at

WAREHOUSE = Path(__file__).resolve().parent / "data_warehouse"
STATE_NAME = "exchange_status.json"
SCHEMA = 1

ENV_SWITCH = "VNSTOCK_EXCHANGE_STATUS"
ENV_SERVER = "VNSTOCK_MCP_DNSE_SERVER"
DEFAULT_SERVER = "claude.ai DNSE MCP"
TOOL = "price_get_session_detail"
CONTROLS = ("DGC", "HVN", "DRH")
PROBE_EXTRA = "HPG"
MAX_USER = 20 - len(CONTROLS)        # tool nhận tối đa 20 mã mỗi lượt gọi
TIMEOUT_S = 240
MAX_TURNS = 8
ERR_CAP = 200
NOT_ON = "chưa bật: chạy `python run.py exchange-status --probe` trên 🖥️ DESKTOP"
_OFF = ("0", "false", "off", "no")
_TICKER = re.compile(r"^[A-Z0-9]{3,10}$")        # 3 ký tự, ETF (E1VFVN30) dài hơn
_FIELDS = (("admin", "symbolAdminStatusCode"), ("sanction", "symbolTradingSanctionStatusCode"),
           ("method", "symbolTradingMethodStatusCode"), ("warning", "warning"), ("market", "marketId"))
_EMPTY = {"schema": SCHEMA, "probe_ok_at": None, "run_at": None, "session": None, "status": None,
          "error": None, "tickers": {}, "unknown": {}, "skipped": []}


def enabled() -> bool:
    return (os.environ.get(ENV_SWITCH) or "1").strip().lower() not in _OFF


def server_name() -> str:
    return os.environ.get(ENV_SERVER) or DEFAULT_SERVER


def _dm(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}"


# ── File trạng thái ──────────────────────────────────────────────────────────
def state_path(warehouse=None) -> Path:
    return Path(warehouse or WAREHOUSE) / "_meta" / STATE_NAME


def _read_state(path: Path) -> dict:
    st = {**_EMPTY, **json.loads(path.read_text(encoding="utf-8"))}
    if not (all(isinstance(st[k], dict) for k in ("tickers", "unknown")) and isinstance(st["skipped"], list)
            and all(isinstance(r, dict) for r in st["tickers"].values())):
        raise ValueError("sai định dạng")
    return st


def load_state(warehouse=None) -> dict:
    """Chưa có file ⇒ trạng thái rỗng; có mà không đọc được ⇒ `StoreUnreadable`."""
    return read_existing(state_path(warehouse), _read_state, dict(_EMPTY))


def _save(state: dict, warehouse) -> dict:
    write_json_atomic(state, state_path(warehouse))
    return state


# ── Mã cần hỏi ───────────────────────────────────────────────────────────────
def universe(warehouse=None) -> "tuple[list[str], str | None]":
    """(mã đang giữ rồi tới watchlist, lỗi đọc). File hỏng được nêu tên, không coi là danh sách rỗng."""
    from dashboard.watchlist_io import load_watchlist
    from vnstock_holdings import load_positions
    wh = Path(warehouse or WAREHOUSE)
    names, errors = [], []
    for what, read in (
            ("danh mục", lambda: [p.get("ticker") for p in load_positions(wh)]),
            ("danh sách theo dõi", lambda: read_existing(wh / "_meta" / "watchlist.json", load_watchlist, []))):
        try:
            names += read()
        except (OSError, ValueError) as e:
            errors.append(f"không đọc được {what} ({type(e).__name__})")
    clean = [str(n or "").strip().upper() for n in names]
    return list(dict.fromkeys(n for n in clean if n)), "; ".join(errors) or None


# ── Một lượt gọi ─────────────────────────────────────────────────────────────
def build_prompt(symbols: "list[str]", tool: str) -> "tuple[str, str]":
    """(system, user). System KHÔNG có |<>%\" hay xuống dòng (shim .cmd trên Windows)."""
    system = ("Bạn là bộ thu thập dữ liệu, không phân tích. Gọi ĐÚNG MỘT LẦN lệnh gọi tool ghi trong tin "
              "nhắn, tham số giữ y nguyên. Được dùng ToolSearch để nạp tool trước. Không gọi tool nào "
              "khác. Gọi xong thì trả lời đúng một chữ: XONG.")
    user = (f"Nếu tool chưa có sẵn: gọi ToolSearch với query select:{tool}\n"
            f"Lệnh gọi (tên tool rồi tham số JSON):\n{tool} {json.dumps({'symbols': symbols})}")
    return system, user


def _collect(user: str, system: str, allowed: "list[str]") -> "tuple[list, str | None, dict]":
    return cc.complete_mcp(user, system=system, allowed_tools=allowed, timeout_s=TIMEOUT_S,
                           max_turns=MAX_TURNS, tag="exchange_status")


def _tool() -> str:
    return cc.mcp_server_prefix(server_name()) + TOOL


def _row(item: dict) -> dict:
    row = {k: str(item.get(src) or "").strip() or None for k, src in _FIELDS}
    as_of = str(item.get("tradingTime") or "")[:10]
    try:
        date.fromisoformat(as_of)
    except ValueError:
        as_of = None
    return {**row, "as_of": as_of}


def read_answer(exchanges: "list[dict]", err: "str | None") -> "tuple[dict, set, str | None]":
    """({mã: cờ}, {mã nguồn nói không có}, lỗi của CẢ lượt)."""
    rows, not_found, why = {}, set(), None
    for e in exchanges or []:
        text = e.get("text")
        if text is None:
            continue
        if e.get("is_error"):
            why = f"DNSE báo lỗi: {tool_error_text(text)}"
            continue
        try:
            data = json.loads(text)["data"]
            rows.update({str(it["symbol"]).upper(): _row(it) for it in data["items"]})
            not_found.update(str(s).upper() for s in data.get("not_found") or [])
        except (ValueError, KeyError, TypeError, AttributeError):
            why = f"DNSE trả về chữ không đọc được: {' '.join(text.split())}"
    # Chỉ xét trường `admin`: cả ba mã đối chứng đều có, còn chữ ở trường khác không chứng minh được
    # là nguồn vẫn trả trường này.
    if any((rows.get(t) or {}).get("admin") for t in CONTROLS):
        return rows, not_found, None
    if rows or not_found:
        why = f"không thấy cờ ở mã đối chứng nào ({', '.join(CONTROLS)}), nguồn có thể đã bỏ trường này"
    why = why or f"không gọi được DNSE qua server '{server_name()}' ({err or 'không có kết quả'})"
    return {}, set(), why[:ERR_CAP]


def check(symbols: "list[str]", collect=None) -> "tuple[dict, dict, str | None, dict]":
    """Hỏi `symbols` trong một lượt → ({mã: cờ}, {mã: lý do chưa biết}, lỗi cả lượt, info)."""
    tool = _tool()
    system, user = build_prompt(symbols, tool)
    exchanges, err, info = (collect or _collect)(user, system, [tool])
    rows, not_found, err = read_answer(exchanges, err)
    unknown = {}
    for t in symbols:
        row = rows.get(t)
        if err:
            unknown[t] = err
        elif row is None:
            unknown[t] = "DNSE không có mã này" if t in not_found else "DNSE không trả về mã này"
        elif not (row["as_of"] or row["admin"] or row["sanction"]):
            unknown[t] = "DNSE không ghi ngày của trạng thái"
    return {t: rows[t] for t in symbols if t not in unknown}, unknown, err, info or {}


def refresh(warehouse=None, now: "datetime | None" = None, *, force: bool = False, collect=None) -> dict:
    """Lượt đêm. No-op khi tắt, chưa probe đạt, hoặc phiên này đã hỏi đủ mã. Lượt hỏng giữ dòng cũ."""
    if not enabled():
        return {"status": "disabled", "reason": f"{ENV_SWITCH}=0"}
    try:
        state = load_state(warehouse)
    except StoreUnreadable as e:
        return {"status": "error", "error": f"không đọc được {e}. Vẫn hỏng thì chạy lại --probe"}
    if not state["probe_ok_at"]:
        return {"status": "skipped", "reason": NOT_ON}
    now = now or datetime.now()
    session = session_covered_at(now).isoformat()
    names, list_err = universe(warehouse)
    if not names and not list_err:
        return {"status": "skipped", "reason": "không có mã đang giữ hay theo dõi"}
    valid = [t for t in names if _TICKER.match(t)]
    others = [t for t in valid if t not in CONTROLS]
    mine = [t for t in valid if t in CONTROLS] + others[:MAX_USER]
    if (not force and state["session"] == session and state["status"] in ("ok", "partial")
            and all(t in state["unknown"] or (state["tickers"].get(t) or {}).get("session") == session
                    for t in mine)):
        return {"status": "skipped", "reason": f"đã kiểm phiên {session}"}
    rows, unknown, err = {}, {}, None
    if mine:
        rows, unknown, err, info = check([*CONTROLS, *others[:MAX_USER]], collect)
        if info.get("no_exe"):
            return {"status": "skipped", "reason": "máy này không có Claude Code CLI"}
    unknown = {t: why for t, why in unknown.items() if t in mine}
    unknown.update({t: "mã không hợp lệ" for t in names if t not in valid})
    skipped = others[MAX_USER:]
    status = "error" if err or (list_err and not mine) else "partial" if unknown or skipped or list_err else "ok"
    return _save({**state, "schema": SCHEMA, "run_at": now.isoformat(timespec="seconds"),
                  "session": session, "status": status, "machine": get_hostname(),
                  "error": "; ".join(x for x in (err, list_err) if x) or None,
                  "tickers": {**state["tickers"], **{t: {**r, "session": session} for t, r in rows.items()}},
                  "unknown": unknown, "skipped": skipped}, warehouse)


def probe(warehouse=None, now: "datetime | None" = None, *, collect=None) -> "tuple[bool, str]":
    """Một lượt gọi thật với mã đối chứng + HPG. Đạt ⇒ ghi `probe_ok_at` (bật bước đêm); hỏng ⇒ không ghi."""
    if not enabled():
        return False, f"Chưa đạt: {ENV_SWITCH}=0 đang tắt bước này, bỏ biến đó rồi chạy lại"
    now = now or datetime.now()
    rows, unknown, err, info = check([*CONTROLS, PROBE_EXTRA], collect)
    out = [f"Server: {server_name()} (đổi tên bằng {ENV_SERVER})"]
    out += [_line(t, r, now.date()) for t, r in rows.items()]
    out += [] if err else [f"  {t:<9} chưa kiểm được: {why}" for t, why in unknown.items()]
    if info.get("cost_usd"):
        out.append(f"Chi phí lượt này: ${info['cost_usd']:,.3f}")
    if PROBE_EXTRA in unknown:
        return False, "\n".join([*out, f"Chưa đạt: {err or unknown[PROBE_EXTRA]}"])
    try:
        state = load_state(warehouse)
    except StoreUnreadable as e:
        if not isinstance(e.__cause__, (ValueError, TypeError)):      # bị khoá: file có thể vẫn tốt
            return False, "\n".join([*out, f"Chưa đạt: không đọc được {e}"])
        state = _EMPTY                                                # nội dung hỏng, dựng lại được
    _save({**state, "probe_ok_at": now.isoformat(timespec="seconds")}, warehouse)
    return True, "\n".join([*out, "Đạt. Bước đêm đã bật."])


# ── Đọc ra cho người ─────────────────────────────────────────────────────────
def label(ticker: str, row: dict, day: date) -> str:
    """Chữ nguyên văn của Sở, "" = không có cờ. Vừa để hiện vừa để so hai tối, nên bỏ những chữ tự bật
    tắt mà cờ không đổi: tạm ngưng do HNX nghỉ chuyển sàn, và "Ngưng giao dịch do bị hạn chế" của mã
    chỉ giao dịch một ngày mỗi tuần (hệ quả của chữ "Bị hạn chế giao dịch" đã có trong nhãn).

    Ngày nghỉ xét theo ngày của CÂU TRẢ LỜI; `day` (phiên) chỉ thay khi dòng không ghi ngày. Hỏi
    trước 15:05 thì phiên còn là hôm trước, xét theo phiên là gắn cờ giả rồi tối đó báo "vừa đổi".
    Nhưng từ phiên HOSE đầu tiên thì không bỏ nữa: DNSE giữ ngày cũ cho mã đang ngưng, nên dòng còn
    ghi 24–25/12 lúc đó là mã ngưng thật."""
    admin, sanction = row.get("admin") or "", row.get("sanction") or ""
    seen = date.fromisoformat(row["as_of"]) if row.get("as_of") else day
    if (sanction == "Tạm ngưng giao dịch" and ticker in HNX_MOVED and hnx_halted(seen)
            and day < HNX_MOVE_DATE):
        sanction = ""
    if admin and "do bị hạn chế" in sanction:
        sanction = ""
    return "; ".join(x for x in (admin, sanction) if x)


def _line(ticker: str, row: dict, day: date) -> str:
    extra = "; ".join(x for x in (row.get("method"), row.get("warning")) if x)
    return (f"  {ticker:<9} {row.get('market') or '':<6} {label(ticker, row, day) or 'không có cờ'}"
            + (f" ({extra})" if extra else "") + (f" · {_dm(row['as_of'])}" if row.get("as_of") else ""))


def _view_row(state: dict, ticker: str, want: str, stale: "str | None") -> dict:
    row = state["tickers"].get(ticker)
    seen = str((row or {}).get("session") or "")
    text = label(ticker, row, date.fromisoformat(seen)) if row else ""
    if row and seen >= want:
        return {"known": True, "label": text, "as_of": row.get("as_of"), "why": ""}
    why = stale or state["unknown"].get(ticker) or (
        f"quá {MAX_USER} mã mỗi lượt" if ticker in state["skipped"] else "mã chưa có trong lượt kiểm gần nhất")
    if row:
        why += f"; lần kiểm được gần nhất {_dm(seen)}: {text or 'không có cờ'}"
    return {"known": False, "label": "", "as_of": None, "why": why}


def view(warehouse, tickers: "list[str]", session) -> dict:
    """{"active", "error", "rows": {mã: {"known", "label", "as_of", "why"}}} cho phiên `session` (date
    hoặc ISO). Mọi mã hỏi đều có dòng; known=False ⇒ `label` rỗng và `why` nói lý do. Không bao giờ ném."""
    def blank(active, why):
        return {"active": active, "error": why if active else None,
                "rows": {t: {"known": False, "label": "", "as_of": None, "why": why} for t in tickers}}
    if not enabled():
        return blank(False, f"đã tắt bằng {ENV_SWITCH}=0")
    try:
        state = load_state(warehouse)
        if not state["probe_ok_at"]:
            return blank(False, NOT_ON)
        want = str(session)[:10]
        stale = f"chưa có lượt kiểm phiên {_dm(want)}" if str(state["session"] or "") < want else None
        return {"active": True, "error": stale or state["error"],
                "rows": {t: _view_row(state, str(t).strip().upper(), want, stale) for t in tickers}}
    except Exception as e:                                         # noqa: BLE001 — trang và tin tối vẫn phải ra
        return blank(True, f"không đọc được {STATE_NAME} ({type(e.__cause__ or e).__name__})")


def show(warehouse=None) -> str:
    try:
        st = load_state(warehouse)
    except StoreUnreadable as e:
        return f"[exchange-status] không đọc được {e}"
    if not st["probe_ok_at"]:
        return f"[exchange-status] {NOT_ON}"
    out = [f"[exchange-status] phiên {st['session'] or '—'} · {st['status'] or 'chưa chạy lượt nào'} · "
           f"chạy lúc {st['run_at'] or '—'} · máy {st.get('machine') or '—'} · probe đạt {st['probe_ok_at']}"]
    if st["error"]:
        out.append(f"  Lỗi: {st['error']}")
    for t, r in sorted(st["tickers"].items()):
        old = "" if r["session"] == st["session"] else f" [kiểm phiên {_dm(r['session'])}]"
        out.append(_line(t, r, date.fromisoformat(r["session"])) + old)
    out += [f"  {t:<9} chưa kiểm được: {why}" for t, why in sorted(st["unknown"].items())]
    if st["skipped"]:
        out.append(f"  Chưa kiểm vì quá {MAX_USER} mã mỗi lượt: {', '.join(st['skipped'])}")
    return "\n".join(out)


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(description="Cờ của Sở cho mã đang giữ và theo dõi (connector DNSE)")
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
        names, err = universe()
        users = [t for t in names if _TICKER.match(t) and t not in CONTROLS]
        print("\n".join(x for x in (err, build_prompt([*CONTROLS, *users[:MAX_USER]], _tool())[1]) if x))
        return 0
    if a.refresh or a.force:
        res = refresh(force=a.force)
        if res["status"] in ("disabled", "skipped"):
            print(f"[exchange-status] bỏ qua: {res['reason']}")
            return 0
        print(show() if "session" in res else f"[exchange-status] {res['error']}")
        return 1 if res["status"] == "error" else 0
    print(show())
    return 0


if __name__ == "__main__":
    sys.exit(main())
