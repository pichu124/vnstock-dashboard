"""Báo Telegram khi VẬN HÀNH hỏng (23/12) — thứ từng chỉ nằm trong `run_daily.log`.

Bốn tin, mỗi tin một công tắc env (mặc định BẬT, `0` = tắt):
- `notify_stop`       pipeline dừng cứng giữa chừng (bước nào, xem log ở đâu);
- `run_watchdog`      💻 laptop mỗi giờ soi marker chung: đêm qua sync/brief có tới kho không;
- `run_doctor_diff`   sau brief: chỉ mục doctor MỚI xấu đi so với đêm trước, thứ Hai nhắc việc còn mở;
- `claude_preflight`  đầu phát tối: Claude chết thì báo ngay lúc còn kịp thay token.
Tin thứ năm, `notify_note_lost` (tin danh mục không gửi được), theo công tắc của chính tin đó.

Không hàm nào được làm hỏng bước gọi nó: lỗi thì in ra log rồi thôi. Import cấp module chỉ
gồm thư viện chuẩn — updater/rollup gọi `exit_2_on_crash()` trước khi nạp pandas.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from datetime import date, datetime
from pathlib import Path

ENV_STOP = "VNSTOCK_OPS_STOP_ALERT"
ENV_WATCHDOG = "VNSTOCK_OPS_WATCHDOG"
ENV_DOCTOR = "VNSTOCK_OPS_DOCTOR_ALERT"
ENV_CLAUDE = "VNSTOCK_OPS_CLAUDE_PREFLIGHT"
ENVS = (ENV_STOP, ENV_WATCHDOG, ENV_DOCTOR, ENV_CLAUDE)
TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"
_OFF = ("0", "false", "off", "no")

WATCHDOG_STATE = "watchdog_state.json"
DOCTOR_STATE = "doctor_alert_state.json"
NOTE_STATE = "holdings_note_alert.json"
# Từ 08:00 (chạy bù sáng StartWhenAvailable thường chưa bắt đầu) tới trước phát tối 18:00.
WATCHDOG_HOURS = range(8, 18)
# Ngày nghỉ dương lịch cố định. Tết/Giỗ Tổ theo âm lịch thì tin tự ghi "có thể là nghỉ lễ".
_FIXED_HOLIDAYS = {(1, 1), (4, 30), (5, 1), (9, 2)}
QUIET_DAYS = 7          # mục doctor phải yên hơn ngần này ngày mới được tính là "mới hỏng" lại
MAX_ITEMS = 6
_ICON = {"warn": "⚠️", "error": "❌"}
_MACHINES = {"PICHU": "🖥️ DESKTOP", "CFA-BINHLD-LT": "💻 LAPTOP"}


def exit_2_on_crash() -> None:
    """Ngoại lệ không ai bắt (kể cả lúc import) ⇒ traceback + mã 2. Python mặc định thoát 1,
    mà 1 của updater/rollup nghĩa là "vài mã lỗi, pipeline đi tiếp"."""
    def hook(tp, exc, tb):
        if issubclass(tp, KeyboardInterrupt):
            sys.__excepthook__(tp, exc, tb)
            return
        traceback.print_exception(tp, exc, tb)
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(2)                 # excepthook không đổi được mã thoát bằng cách khác
    sys.excepthook = hook


def enabled(env: str) -> bool:
    try:
        import vnstock_claude_cli as vcc
        vcc._ensure_env_loaded()                    # công tắc sống trong .env
    except Exception:
        pass
    return (os.environ.get(env) or "1").strip().lower() not in _OFF


def machine_label() -> str:
    host = os.environ.get("COMPUTERNAME") or ""
    return _MACHINES.get(host.upper(), host or "máy này")


def _default_send(text: str) -> None:
    from vnstock_telegram import send_message
    try:
        send_message(text)
    except RuntimeError:            # máy chỉ khai TELEGRAM_NEWS_* (laptop chạy tin giờ)
        send_message(text, channel="news")


def _send(text: str, what: str) -> bool:
    try:
        _default_send(text)
        print(f"[ops-alert] đã báo Telegram: {what}")
        return True
    except Exception as e:                              # noqa: BLE001
        print(f"[ops-alert] ⚠ không gửi được Telegram ({what}): {type(e).__name__}: {e}")
        return False


def _short(s, limit: int) -> str:
    """Một dòng, cắt ở ranh giới từ. Đổi `<>` để chữ lỗi không thành tag; không escape `&` vì
    `send_message` tự làm (escape hai lần ⇒ Telegram hiện "&amp;")."""
    s = " ".join(str(s or "").split()).replace("<", "‹").replace(">", "›")
    return s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0].rstrip(" ·;,—(") + "…"


def _load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(path: Path, data: dict) -> None:
    from vnstock_parquet_io import write_json_atomic
    write_json_atomic(data, path)


def _dmy(d: date) -> str:
    return d.strftime("%d/%m")


# ── Pipeline dừng cứng ───────────────────────────────────────────────────────

_STOP_WHY = {
    "test": "test đỏ nên pipeline cố ý dừng, không gửi brief bằng code đang lỗi",
    "sync": "không cập nhật được giá (nguồn dữ liệu hoặc mạng hỏng)",
}


def stop_text(step: str, rc: int, crash: "BaseException | None", skipped: "list[str]",
              now: datetime) -> str:
    why = (f"code lỗi {type(crash).__name__}: {_short(crash, 120)}" if crash is not None
           else f"{_STOP_WHY.get(step, 'bước này báo hỏng')} (mã {rc})")
    # Select-String không phân biệt hoa thường, và doctor chạy ngay sau in thêm nhiều dòng ❌.
    pattern = ("^(FAILED|ERROR) " if step == "test" and crash is None
               else "Traceback|Error:|✗|hard failure")
    lines = [f"⛔ <b>Pipeline dừng ở bước {step}</b> ({machine_label()}, {now:%H:%M %d/%m})",
             f"Lý do: {why}."]
    if skipped:
        lines.append(f"Chưa chạy: {', '.join(skipped)}."
                     + (" Tin danh mục chưa gửi." if "holdings-note" in skipped else "")
                     + (" Brief chiều chưa gửi." if "brief" in skipped else ""))
    rerun = "python run.py all" + ("" if step in ("sync", "validate") else " --no-sync")
    lines += [f"Xem lỗi, {machine_label()}: Select-String -Path run_daily.log -Pattern "
              f"'{pattern}' | Select-Object -Last 10",
              f"Sửa xong, chạy lại trong tối nay: {rerun}"]
    return "\n".join(lines)


def notify_stop(step: str, rc: int, crash: "BaseException | None", skipped: "list[str]") -> None:
    _send(stop_text(step, rc, crash, skipped, datetime.now()), f"pipeline dừng ở {step}")


# ── Tin danh mục không gửi được ──────────────────────────────────────────────

def notify_note_lost(meta: Path, session: date, exc: "BaseException | None", not_final: str = "") -> None:
    """Mỗi PHIÊN mất tin là một sự cố riêng (tối đó không ai canh mức cắt lỗ), nên không đi qua luật
    "chỉ báo mục mới" của doctor, vốn im 7 ngày. Cùng phiên thì báo một lần; Telegram từ chối thì
    không ghi sổ để lượt sau báo lại. `not_final` = bước không nổ mà tự bỏ qua vì giá phiên chưa chốt."""
    path, day = meta / NOTE_STATE, session.isoformat()
    if not enabled("VNSTOCK_HOLDINGS_NOTE") or _load(path).get("session") == day:
        return
    here = machine_label()
    why = ([f"Lý do: giá phiên {_dmy(session)} chưa chốt, {not_final}.",
            f"Làm gì, {here}: python run.py holdings-note --force (tin sẽ ghi \"giá chưa chốt\")"]
           if exc is None else
           [f"Lỗi: {type(exc).__name__}: {_short(exc, 160)}",
            f"Làm gì, {here}: python run.py holdings-note",
            f"Vẫn lỗi thì xem: {_LAST_TRACE}"])
    text = "\n".join([
        f"⚠️ <b>Tin danh mục phiên {_dmy(session)} chưa gửi được</b> ({here})",
        "Mức cắt lỗ, cảnh báo giá và hạn quyền mua tối nay chưa được báo.", *why])
    if _send(text, f"tin danh mục phiên {day} chưa gửi được"):
        try:
            _save(path, {"session": day})
        except Exception as e:                          # noqa: BLE001 — báo trùng còn hơn không báo
            print(f"[ops-alert] ⚠ không ghi được {NOTE_STATE}: {e}")


# ── A. Đèn canh chéo máy ─────────────────────────────────────────────────────

_CAUSE = "pipeline không chạy HOẶC Dropbox tắt sync (cũng có thể là nghỉ lễ, không có phiên)"


def watchdog_text(verdict: dict, status: dict, now: datetime) -> str:
    session = date.fromisoformat(verdict["session"])
    try:
        ran = f"{datetime.fromisoformat(str(status.get('last_run_at'))):%H:%M %d/%m}"
    except ValueError:
        ran = "?"
    who = status.get("last_machine") or "?"
    if verdict["missing"] == "sync":
        head = f"⚠️ <b>Dữ liệu phiên {_dmy(session)} chưa tới kho chung</b>"
        body = f"Lần cập nhật gần nhất: {ran} bởi {who}."
        last = "3. 🖥️ DESKTOP: chưa chạy thì gõ python run.py all"
    else:
        head = f"⚠️ <b>Brief chiều {_dmy(session)} chưa thấy gửi</b>"
        body = f"Giá đã cập nhật ({ran} bởi {who}) nhưng không có dấu đã gửi brief."
        last = ("3. 🖥️ DESKTOP: gửi bù python run.py telegram close" if now.weekday() >= 5 else
                "3. 🖥️ DESKTOP: xem lỗi Select-String -Path run_daily.log -Pattern '\\[brief\\]' "
                "| Select-Object -Last 5 (brief phiên cũ không gửi bù được, chờ brief tối nay)")
    return "\n".join([
        f"{head} ({machine_label()} kiểm {now:%H:%M %d/%m})", body,
        f"Nguyên nhân: {_CAUSE}.",
        "1. ⇄ CẢ HAI: xem icon Dropbox ở khay, đang tạm dừng thì bật lại",
        "2. 🖥️ DESKTOP: Get-ScheduledTaskInfo -TaskName 'VnStock Daily Pipeline'",
        last])


def run_watchdog(meta: Path, now: "datetime | None" = None) -> None:
    """Mỗi phiên thiếu báo tối đa MỘT lần, mỗi ngày tối đa một tin. Thứ Hai vẫn soi thứ Sáu
    (laptop có thể tắt cả cuối tuần) nhưng không bao giờ đòi phiên T7/CN."""
    if not enabled(ENV_WATCHDOG):
        return
    from vnstock_doctor import _prev_trading_day, pipeline_reach_verdict
    from vnstock_pipeline_marker import MARKER_NAME, is_pipeline_running, read_marker
    now = now or datetime.now()
    last = _prev_trading_day(now.date())
    if now.hour not in WATCHDOG_HOURS or (last.month, last.day) in _FIXED_HOLIDAYS:
        return
    if is_pipeline_running(read_marker(meta / MARKER_NAME), now)[0]:
        return
    status = _load(meta / "pipeline_status.json").get("updater")
    verdict = pipeline_reach_verdict(status, _load(meta / "brief_push.json"), now)
    if verdict["status"] != "warn" or not verdict.get("missing"):
        return
    state = _load(meta / WATCHDOG_STATE)
    today = now.date().isoformat()
    if state.get("sent_on") == today or str(state.get("session") or "") >= verdict["session"]:
        return
    # Ghi sổ TRƯỚC khi gửi: sổ không ghi được mà vẫn gửi là 10 tin giống nhau mỗi ngày.
    try:
        _save(meta / WATCHDOG_STATE, {"session": verdict["session"], "sent_on": today})
    except Exception as e:                              # noqa: BLE001
        print(f"[ops-alert] ⚠ không ghi được {WATCHDOG_STATE}, chưa báo: {e} — {verdict['message']}")
        return
    if not _send(watchdog_text(verdict, status, now), f"thiếu {verdict['missing']} {verdict['session']}"):
        _save(meta / WATCHDOG_STATE, state)             # giờ sau thử lại


# ── B. Doctor: chỉ báo mục MỚI xấu đi ────────────────────────────────────────

_LAST_TRACE = ("Select-String -Path run_daily.log -Pattern 'Traceback' -Context 0,15 "
               "| Select-Object -Last 1")


def step_crash_result(step: str, exc: BaseException) -> dict:
    """Bước mềm nổ (pipeline đi tiếp) = một mục doctor giả, đi chung luật chống lặp."""
    here = machine_label()
    look = f"{here}: {_LAST_TRACE}"
    if step == "brief":
        look = f"{here}, chạy lại trong tối nay: python run.py brief. Vẫn lỗi thì xem {look}"
    return {"key": f"step:{step}", "name": f"Bước {step}", "status": "error",
            "message": f"code lỗi {type(exc).__name__}: {exc}; pipeline bỏ qua bước này rồi chạy tiếp",
            "fix": look}


def diff_doctor(results: "list[dict]", state: dict, today: date) -> "tuple[list, list, dict]":
    """(mới xấu, vẫn xấu, sổ mới). "Mới" = chưa báo, hoặc đã yên hơn QUIET_DAYS ngày, hoặc
    từ cảnh báo thành lỗi. Mục đứng yên ở warn hay chập chờn vài ngày một lần ⇒ không báo lại."""
    prev = state.get("open") if isinstance(state.get("open"), dict) else {}
    new, still, book = [], [], {}
    for key, old in prev.items():
        try:
            if (today - date.fromisoformat(old["last_bad"])).days <= QUIET_DAYS:
                book[key] = old
        except (KeyError, TypeError, ValueError):
            pass
    for r in results:
        if r["status"] not in _ICON:
            continue
        old = book.get(r["key"])
        is_new = old is None or (r["status"] == "error" and old.get("level") == "warn")
        (new if is_new else still).append(r)
        book[r["key"]] = {"level": r["status"] if is_new else old.get("level"),
                          "last_bad": today.isoformat()}
    return new, still, book


def _item(r: dict) -> str:
    fix = _short(r.get("fix"), 200)
    if fix and not any(m in fix for m in ("🖥️", "💻", "⇄", "○")):
        fix = f"{machine_label()}: {fix}"
    return (f"{_ICON[r['status']]} <b>{_short(r['name'], 60)}</b>: {_short(r['message'], 140)}"
            + (f"\n   Làm gì: {fix}" if fix else ""))


def doctor_text(new: "list[dict]", still: "list[dict]", now: datetime, first: bool) -> str:
    lines = []
    if new:
        lines.append(f"🩺 <b>Khám hệ thống {_dmy(now)}: "
                     + (f"{len(new)} mục đang cần để ý</b> (tổng kết lần đầu, sau này chỉ báo mục mới)"
                        if first else f"{len(new)} mục mới có vấn đề</b>"))
        lines += [_item(r) for r in new[:MAX_ITEMS]]
        if len(new) > MAX_ITEMS:
            lines.append(f"và {len(new) - MAX_ITEMS} mục nữa: "
                         + _short(", ".join(r["name"] for r in new[MAX_ITEMS:]), 200))
    if still:
        lines.append(f"📌 Nhắc đầu tuần, {len(still)} mục vẫn chưa xong: "
                     + _short(", ".join(r["name"] for r in still), 400))
    lines.append(f"Xem đủ, {machine_label()}: python run.py doctor")
    return "\n".join(lines)


def run_doctor_diff(results: "list[dict]", meta: Path, now: "datetime | None" = None,
                    claude_told: bool = False) -> None:
    """So với sổ riêng `doctor_alert_state.json` (chạy doctor tay chỉ đè doctor_status.json)."""
    now = now or datetime.now()
    today = now.date()
    path = meta / DOCTOR_STATE
    state = _load(path)
    first = not state
    new, still, book = diff_doctor(results, state, today)
    # Một sự cố Claude = một dòng: tin đầu phát đã nói thì thôi; không thì giữ badge brief.
    drop = {"brief_engine"} if claude_told else set()
    if claude_told or any(r["key"] == "brief_engine" for r in new + still):
        drop |= {r["key"] for r in results
                 if r["key"] == "llm_ledger" and "Claude Code" in r["message"]}
    new = [r for r in new if r["key"] not in drop]
    try:
        waited = (today - date.fromisoformat(state["reminded"])).days
    except (KeyError, TypeError, ValueError):
        waited = 0
    remind = waited >= 8 or (today.weekday() == 0 and waited > 0)   # ≥ 8: thứ Hai máy tắt
    still = [r for r in still if r["key"] not in drop] if remind else []
    if (new or still) and not _send(doctor_text(new, still, now, first), "doctor có mục mới"):
        return                                          # giữ sổ cũ ⇒ đêm sau báo lại
    _save(path, {"ran_at": now.isoformat(timespec="seconds"), "open": book,
                 "reminded": today.isoformat() if first or remind else state.get("reminded")})


# ── C. Probe Claude đầu phát ─────────────────────────────────────────────────

def claude_text(err: str, exe: "str | None", now: datetime) -> str:
    from vnstock_claude_cli import _AUTH_ERR_RE
    here = machine_label()
    lines = [f"⚠️ <b>Claude đang lỗi, brief tối nay có thể phải dùng model dự phòng</b> "
             f"({here}, {now:%H:%M %d/%m})",
             f"Lỗi: {_short(err, 160)}"]
    if not exe:
        lines.append(f"Làm gì, {here}: cài lại Claude Code, hoặc sửa VNSTOCK_CLAUDE_CLI_EXE trong .env")
    elif not _AUTH_ERR_RE.search(err):
        lines.append("Không phải lỗi đăng nhập nên chưa cần làm gì: bước brief sẽ tự thử lại Claude")
    else:
        lines += [f"Làm gì, {here} (kịp trước bước brief thì brief tự dùng token mới):",
                  f"1. & \"{exe}\" setup-token",
                  f"2. Mở .env, thay giá trị {TOKEN_ENV} bằng token vừa nhận, lưu lại",
                  "3. Thử: python vnstock_brief_pack.py --check phải ra \"ok\": true"]
    lines.append(f"Brief đã gửi rồi mới sửa xong: {here}, trong tối nay chạy "
                 "python run.py brief --force để gửi lại bản Claude viết")
    return "\n".join(lines)


def claude_preflight(now: "datetime | None" = None) -> "tuple[bool, bool]":
    """(Claude đang chết, đã báo được Telegram). Probe hỏng KHÔNG được đánh chết Claude cho
    cả phát: xoá memo ngay sau probe để các bước sau tự thử."""
    if not enabled(ENV_CLAUDE):
        return False, False
    import vnstock_claude_cli as vcc
    try:
        res = vcc.cli_check()
    finally:
        vcc.reset_dead_memo()
    if res.get("ok"):
        print("[ops-alert] Claude CLI trả lời được, brief dùng Claude")
        return False, False
    err = res.get("error") or (res.get("probe") or {}).get("error") or "không rõ"
    print(f"[ops-alert] ⚠ probe Claude đầu phát hỏng: {err}")
    return True, _send(claude_text(err, res.get("exe"), now or datetime.now()), "Claude lỗi đầu phát")


def refresh_claude_token() -> None:
    """Đọc lại ĐÚNG biến token từ `.env` — tiến trình nạp `.env` một lần lúc 18:00 (không đè),
    nên token user thay giữa phát không tự vào."""
    import vnstock_claude_cli as vcc
    import vnstock_doctor as doc
    from dotenv import dotenv_values
    token = (dotenv_values(doc._REPO / ".env", encoding="utf-8-sig").get(TOKEN_ENV) or "").strip()
    if token and token != os.environ.get(TOKEN_ENV):
        os.environ[TOKEN_ENV] = token
        print(f"[ops-alert] {TOKEN_ENV} trong .env đã đổi, bước brief dùng token mới")
    vcc.reset_dead_memo()
