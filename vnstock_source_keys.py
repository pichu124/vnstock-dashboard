"""Khoá API FHSC của máy này: thấy lần đầu hôm nào, nguồn đã báo hết hạn chưa (U96).

Khoá sống 30 ngày. Hết hạn thì mọi phần chỉ FHSC có (lịch quyền, khối ngoại từng mã, báo cáo tài chính,
bảng giá trong phiên) đứng số cũ. Doctor đếm ngày và cảnh báo; lịch quyền, khối ngoại và cơ bản ghi lại lúc nguồn từ chối.

Sổ `_meta/source_keys.json` = `{máy: {"fhsc": {dấu: {"first_seen", "expired"}}}}`: kho chung hai máy, khoá
thì mỗi máy một cái. Mỗi khoá một mục riêng, vì dashboard mở từ trước lúc thay khoá vẫn dùng khoá cũ song
song với khoá mới. Dấu là sha256 cắt 12 ký tự. Khoá và mọi đoạn của nó không được in, ghi hay đưa vào câu
lỗi, nên lỗi ở đây chỉ in TÊN lỗi.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
from datetime import date, timedelta
from pathlib import Path

_META = Path(__file__).resolve().parent / "data_warehouse" / "_meta"
STATE_NAME = "source_keys.json"
KEY_DAYS = 30
_KEEP = 3
_heard_on: "date | None" = None
# Lỗi hết hạn đã nghe trong tiến trình này. Thư viện đọc khoá một lần rồi giữ trong bộ nhớ, nên từ đó mọi lượt gọi
# đều hỏng: chỗ gọi FHSC nhiều lần phải thôi. 27–28/12: gọi tiếp ~20 lượt thì FHSC chuyển sang 429 cho mọi lệnh (U98).
dead_key: "BaseException | None" = None


def _hash(keys) -> str:
    raw = "\n".join(secret.reveal() for secret in keys.values.values())
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def fingerprint() -> "str | None":
    """Dấu của khoá ĐANG có hiệu lực (biến môi trường, rồi `.env`, rồi keyring, như thư viện). None = không
    có khoá hoặc không đọc được."""
    try:
        from vnstock_oapi.core import credentials
        from vnstock_oapi.sources.fhsc import SPEC
        keys = credentials.load("fhsc", "default", SPEC.credentials)
        return _hash(keys)
    except Exception:                                                  # noqa: BLE001
        return None


def sent_fingerprint() -> "str | None":
    """Dấu của khoá tiến trình này GỬI cho FHSC. Thư viện đọc khoá một lần rồi giữ trong bộ nhớ, nên dashboard
    mở từ trước lúc thay khoá vẫn gửi khoá cũ. None = không biết."""
    try:
        import vnstock_oapi
        return _hash(vnstock_oapi.source("fhsc").credentials)
    except Exception:                                                  # noqa: BLE001
        return None


def _machine() -> str:
    return os.environ.get("COMPUTERNAME") or platform.node() or "?"


def _read() -> dict:
    """File đang bị khoá thì để lỗi bay lên: coi là rỗng rồi ghi lại là xoá mất phần của máy kia."""
    try:
        state = json.loads((_META / STATE_NAME).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def _mine(state: dict) -> dict:
    return (state.get(_machine()) or {}).get("fhsc") or {}


def _write(state: dict, mine: dict) -> None:
    from vnstock_parquet_io import write_json_atomic
    latest = sorted(mine.items(), key=lambda item: item[1]["first_seen"])[-_KEEP:]
    write_json_atomic({**state, _machine(): {"fhsc": dict(latest)}}, _META / STATE_NAME)


def key_status() -> "dict | None":
    """`{"expired": ngày nguồn báo hết hạn hoặc None, "days_left", "until"}`; None = máy này không có khoá.
    Khoá lạ thì bắt đầu đếm từ hôm nay. OSError = sổ đang bị khoá."""
    fp = fingerprint()
    if fp is None:
        return None
    state, today = _read(), date.today()
    mine = _mine(state)
    if fp not in mine:
        mine[fp] = {"first_seen": today.isoformat()}
        _write(state, mine)
    until = date.fromisoformat(mine[fp]["first_seen"]) + timedelta(days=KEY_DAYS)
    return {"expired": mine[fp].get("expired"), "days_left": (until - today).days, "until": until}


def fhsc_answered(expired: bool) -> None:
    """FHSC vừa trả lời một lệnh đọc: có số, hoặc từ chối vì khoá hết hạn. Ghi cho khoá ĐÃ GỬI. Chỉ nghe câu
    đầu tiên trong ngày của tiến trình, nên cả lượt làm mới ghi sổ nhiều nhất một lần. Không bao giờ ném lỗi."""
    global _heard_on
    today = date.today()
    if _heard_on == today:
        return
    _heard_on = today
    try:
        fp = sent_fingerprint() or fingerprint()
        if fp is None:
            return
        state = _read()
        mine = _mine(state)
        if expired and "expired" not in mine.get(fp, {}):
            mine[fp] = {"first_seen": today.isoformat(), **mine.get(fp, {}), "expired": today.isoformat()}
            _write(state, mine)
        elif not expired and "expired" in mine.get(fp, {}):
            del mine[fp]["expired"]
            _write(state, mine)
    except Exception as e:                                             # noqa: BLE001
        print(f"[source-keys] ⚠ không ghi được {STATE_NAME} ({type(e).__name__})")


def refused_as_expired(e: BaseException) -> bool:
    """`e` có phải FHSC báo khoá hết hạn không. Phải thì nhớ ở `dead_key` và ghi sổ."""
    global dead_key
    ctx = getattr(e, "context", None)
    if not (isinstance(ctx, dict) and ctx.get("source") == "fhsc"
            and ctx.get("source_code") == "AUTH_KEY_EXPIRED"):
        return False
    dead_key = e
    fhsc_answered(expired=True)
    return True


def expired_here() -> bool:
    """Khoá ĐANG có hiệu lực đã bị nguồn báo hết hạn. Vừa thay khoá thì là False."""
    try:
        return "expired" in _mine(_read()).get(fingerprint(), {})
    except Exception:                                                  # noqa: BLE001
        return False
