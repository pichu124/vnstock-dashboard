"""vnstock_basis_heal.py — tự chữa sổ cách ly lệch cơ sở trong pipeline đêm (08/12).

Bước con cuối của `run.py sync`, sau updater + rollup:

1. Đọc sổ `_meta/basis_drift_pending.json` (cửa gác V1 ghi mã nó TỪ CHỐI nối bar).
2. Có mã ⇒ chạy đúng lệnh người vẫn chạy tay:
   ``scripts/rebase_ticker_history.py --whole-series --apply --ticker …``.
   Công cụ đó tự từ chối ca không an toàn (tỉ lệ không ổn định, sai đơn vị, thiếu
   nguồn…), sao lưu từng mã vào `_meta/backup_rebase/`, tự kiểm sau khi ghi và chỉ
   xoá mã khỏi sổ khi đã sạch.
3. Mã đã rời sổ ⇒ ``vnstock_updater.py --tickers …`` nối bar còn thiếu ngay (công cụ
   chữa không nối bar mới). Không ``--skip-if-done`` ⇒ không đụng marker pipeline.
4. Báo Telegram MỘT tin khi có mã được chữa, khi có mã MỚI bị từ chối, hoặc khi sổ
   quá ngưỡng có mã MỚI. Mã bị từ chối đêm nào cũng thử lại nhưng chỉ réo lần đầu.
   "Đã réo" (`announced` / `over_cap_announced` trong trạng thái) chỉ ghi khi tin ĐÃ
   gửi được và mã ĐÃ được thử chữa — review 08/12: ghi sớm hơn thì mã bị chặn giá
   (sổ quá ngưỡng rồi nâng ngưỡng, Telegram hỏng, lỗi giữa chừng) không bao giờ được réo.

Vì sao (07/12): sổ dồn 43 mã trong ~3,5 tuần mà không ai hay — FPT thiếu 8 phiên,
brief đọc GTGD thấp. Nguồn DNSE điều chỉnh lùi sau MỖI sự kiện quyền nên sổ lại
đầy mỗi tháng. Lượt chữa tay 07/12 (43/43 qua) là bằng chứng công cụ đủ chặt để chạy
không người trông.

Sổ > `VNSTOCK_BASIS_AUTOHEAL_MAX` mã (mặc định 30) ⇒ KHÔNG tự chữa: nhiều mã cùng
lúc thường là nguồn đổi cơ sở hàng loạt (19/08: 70/159 mã) — CLAUDE.md bắt đối chiếu
bằng `scripts/probe_price_basis.py` TRƯỚC. Tắt hẳn: `VNSTOCK_BASIS_AUTOHEAL=0`.

Best-effort tuyệt đối: không bao giờ ném vào pipeline; trạng thái lượt cuối ghi ở
`_meta/basis_autoheal.json`.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

ENV_ON = "VNSTOCK_BASIS_AUTOHEAL"
ENV_MAX = "VNSTOCK_BASIS_AUTOHEAL_MAX"
DEFAULT_MAX = 30
STATE_NAME = "basis_autoheal.json"
_SHOW = 8                     # số mã tối đa gọi tên trong một tin Telegram
_REREAD_TRIES = 3             # đọc lại sổ sau rebase: Dropbox có thể giữ file một nhịp
_SLEEP = time.sleep           # test thay bằng hàm giả


def enabled() -> bool:
    return (os.environ.get(ENV_ON) or "1").strip().lower() not in ("0", "off", "no", "false")


def max_tickers() -> int:
    raw = (os.environ.get(ENV_MAX) or "").strip()
    try:
        v = int(raw)
    except ValueError:
        return DEFAULT_MAX
    return v if v > 0 else DEFAULT_MAX


def decide(pending: dict, err: "str | None", cap: int) -> "tuple[str, list[str]]":
    """(hành động, mã). empty · unreadable · over_cap · heal."""
    if err:
        return "unreadable", []
    if not pending:
        return "empty", []
    tickers = sorted(str(t).upper() for t in pending)
    if len(tickers) > cap:
        return "over_cap", tickers
    return "heal", tickers


def _state_path(wh: Path) -> Path:
    return Path(wh) / "_meta" / STATE_NAME


def _load_state(wh: Path) -> dict:
    try:
        data = json.loads(_state_path(wh).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:                           # noqa: BLE001 — chưa có / hỏng ⇒ coi như mới
        return {}


def _save_state(wh: Path, res: dict) -> None:
    try:
        p = _state_path(wh)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(res, ensure_ascii=False, indent=2, sort_keys=True),
                       encoding="utf-8")
        os.replace(tmp, p)
    except Exception:                           # noqa: BLE001
        pass


def _names(items: "list[str]") -> str:
    more = f" (+{len(items) - _SHOW})" if len(items) > _SHOW else ""
    return ", ".join(items[:_SHOW]) + more


def telegram_text(res: dict, prev_announced: "set[str]" = frozenset(),
                  prev_over_cap: "set[str]" = frozenset()) -> "str | None":
    """Tin Telegram cho một lượt, hoặc None khi không có gì đáng báo. Hàm thuần.

    `prev_announced`: mã bị từ chối ĐÃ báo được ở lượt trước · `prev_over_cap`: tập mã quá
    ngưỡng đã báo được. Sổ quá ngưỡng mà không có mã nào mới ⇒ im (badge doctor vẫn réo)."""
    act = res.get("action")
    if act == "over_cap":
        if set(res.get("tickers") or []) <= set(prev_over_cap):
            return None
        n = len(res.get("tickers") or [])
        return (f"⚠️ <b>Sổ cách ly lệch cơ sở: {n} mã</b> (> ngưỡng tự chữa "
                f"{res.get('cap')}) — KHÔNG tự chữa. Nhiều mã cùng lúc thường là nguồn đổi "
                f"cơ sở hàng loạt: soi trước bằng scripts/probe_price_basis.py, chắc rồi "
                f"mới chạy tay rebase_ticker_history.py --from-drift-ledger --whole-series "
                f"--apply. Mã: {_names(res.get('tickers') or [])}")
    if act != "heal":
        return None
    healed = res.get("healed") or {}
    left = [] if res.get("after_unknown") else list(res.get("left") or [])
    new_left = [t for t in left if t not in prev_announced]
    if not healed and not new_left:
        return None
    lines = []
    if healed:
        items = [f"{t} {r:.4f}×" for t, r in sorted(healed.items())]
        rc = res.get("updater_rc")
        tail = ("nối bar ✅" if rc == 0 else
                f"⚠️ nối bar lỗi (rc={rc}) — lượt Daily sau nối tiếp")
        lines.append(f"🩹 <b>Tự chữa lệch cơ sở</b>: {len(healed)} mã — "
                     f"{_names(items)} · {tail}")
    if new_left:
        lines.append(f"⚠️ {len(new_left)} mã KHÔNG tự chữa được, vẫn bị chặn giá: "
                     f"{_names(new_left)} — soi: python scripts/rebase_ticker_history.py "
                     f"--ticker {new_left[0]} --explain")
    return "\n".join(lines)


def _default_send(text: str) -> None:
    from vnstock_telegram import send_message
    send_message(text)


def run(warehouse: Path, *, run_cmd: "Callable[[list[str]], int]", python: str,
        force: bool = False, send: "Callable[[str], object] | None" = None,
        now: "datetime | None" = None) -> dict:
    """Một lượt tự chữa. Trả (và ghi) dict trạng thái; KHÔNG ném."""
    from vnstock_basis_guard import read_pending
    wh = Path(warehouse)
    res: dict = {"ran_at": (now or datetime.now()).isoformat(timespec="seconds")}
    if not enabled():
        res["action"] = "disabled"
        print(f"[basis-heal] TẮT ({ENV_ON}=0) — sổ cách ly giữ nguyên, chữa tay khi cần")
        return res
    prev = _load_state(wh)
    prev_ann = set(prev.get("announced") or [])
    prev_oc = set(prev.get("over_cap_announced") or [])
    # Mặc định GIỮ sổ "đã réo" — chỉ lượt chạy trọn vẹn + tin đã gửi được mới đổi nó.
    res.update(announced=sorted(prev_ann), over_cap_announced=sorted(prev_oc))
    try:
        pending, err = read_pending(wh)
        cap = max_tickers()
        action, tickers = decide(pending, err, cap)
        res.update(action=action, tickers=tickers, cap=cap)
        if action == "unreadable":
            res["error"] = err
            print(f"[basis-heal] ✗ không đọc được sổ cách ly ({err}) — bỏ lượt này")
        elif action == "empty":
            res.update(left=[], announced=[], over_cap_announced=[])
        elif action == "over_cap":
            print(f"[basis-heal] ⚠️ sổ có {len(tickers)} mã > ngưỡng {cap} — KHÔNG tự "
                  f"chữa (nghi nguồn đổi cơ sở hàng loạt); soi tay trước")
        else:
            print(f"[basis-heal] {len(tickers)} mã trong sổ — chữa bằng --whole-series")
            cmd = [python, "scripts/rebase_ticker_history.py", "--warehouse", str(wh),
                   "--whole-series", "--apply"]
            for t in tickers:
                cmd += ["--ticker", t]
            res["rebase_rc"] = run_cmd(cmd)
            after, err2 = read_pending(wh)
            for _ in range(_REREAD_TRIES - 1):
                if not err2:
                    break
                _SLEEP(1.0)
                after, err2 = read_pending(wh)
            if err2:
                # Không biết mã nào đã rời sổ ⇒ KHÔNG kết tội mã nào là "từ chối", không nối
                # bar (lượt Daily sau nối mã đã rời sổ như thường).
                res["error"] = f"đọc lại sổ hỏng: {err2}"
                res["after_unknown"] = True
                healed = []
            else:
                after_set = {str(t).upper() for t in after}
                healed = [t for t in tickers if t not in after_set]
            res["healed"] = {t: round(float((pending.get(t) or {}).get("ratio") or 0), 4)
                             for t in healed}
            res["left"] = [t for t in tickers if t not in healed]
            if healed:
                up = [python, "vnstock_updater.py", "--tickers", *healed]
                if force:
                    up.append("--force")
                res["updater_rc"] = run_cmd(up)
            print(f"[basis-heal] chữa {len(healed)}/{len(tickers)} mã"
                  + (f" · còn trong sổ: {', '.join(res['left'])}" if res["left"] else ""))
    except Exception as e:                      # noqa: BLE001 — không bao giờ làm hỏng sync
        res["action"] = "error"
        res["error"] = f"{type(e).__name__}: {e}"
        print(f"[basis-heal] ✗ lỗi, bỏ qua: {res['error']}")
    text = telegram_text(res, prev_ann, prev_oc)
    sent_ok = True
    if text:
        try:
            (send or _default_send)(text)
            res["notified"] = True
        except Exception as e:                  # noqa: BLE001
            res["notified"] = sent_ok = False
            print(f"[basis-heal] Telegram lỗi (bỏ qua): {e}")
    # Mọi lượt ĐỌC ĐƯỢC sổ thu hẹp hai tập "đã réo" về đúng mã đang trong sổ: mã rời sổ (chữa
    # tay / tự chữa) rồi quay lại ⇒ réo lại. Thiếu bước này thì một đợt quá ngưỡng sau gồm
    # mã quen thuộc im hoàn toàn (review 08/12 lượt 2). Lúc quá ngưỡng không gì tự xoá mã
    # khỏi sổ nên thu hẹp không đẻ ra réo mỗi đêm.
    act = res.get("action")
    if act == "heal":
        res["over_cap_announced"] = []          # sổ đã về dưới ngưỡng ⇒ đợt quá ngưỡng kết thúc
        if not res.get("after_unknown"):
            left = set(res.get("left") or [])
            res["announced"] = sorted(left if sent_ok else left & prev_ann)
    elif act == "over_cap":
        now_in = set(res.get("tickers") or [])
        res["announced"] = sorted(prev_ann & now_in)
        res["over_cap_announced"] = sorted(now_in if (text and sent_ok) else prev_oc & now_in)
    _save_state(wh, res)
    return res
