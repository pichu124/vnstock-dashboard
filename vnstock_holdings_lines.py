"""vnstock_holdings_lines.py — câu chữ của tin tối cho hạn quyền mua và người nội bộ đăng ký bán.

Hàm thuần: không đọc file, không gọi mạng, không tự hỏi hôm nay là ngày nào. Dòng vào là `rights` /
`insiders` của `vnstock_holdings_feed.view()`.

Mỗi dòng ra là {"group": "decide" | "soon" | "changed", "text": str, "keys": [str]}. `text` là CHỮ THƯỜNG,
chưa đổi `<` `>` `&` cho Telegram, và không có số lượng hay số tiền của người dùng (`shares` không được
in). Dòng nào in ra và gửi XONG thì nơi gọi cất khoá:

    told = prune_told({**told, **told_entries(line["keys"])}, today)

Dòng bị cắt khỏi tin thì đừng cất: tối sau dòng đó tự có lại, miễn chưa tới hạn.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable
from datetime import date, timedelta

from vnstock_holdings_feed import RIGHTS, notable, top_role
from vnstock_ops_alerts import _FIXED_HOLIDAYS

NEAR, FAR = MILESTONES = (2, 7)      # còn ngần này ngày (`weekdays_left`)
TOLD_KEEP_DAYS = 60
_DEADLINES = (("transfer", "transfer_end"), ("register", "sub_end"))
_KIN = {"vợ", "chồng", "cha", "bố", "mẹ", "con", "anh", "chị", "em"}


def weekdays_left(run_date: date, deadline: date) -> int:
    """Số ngày thứ Hai đến thứ Sáu sau `run_date`, tính cả `deadline`, trừ lễ dương lịch cố định (tối đó không
    có tin). Tết, Giỗ Tổ và ngày nghỉ bù thì không biết."""
    days = (run_date + timedelta(days=n) for n in range(1, (deadline - run_date).days + 1))
    return sum(d.weekday() < 5 and (d.month, d.day) not in _FIXED_HOLIDAYS for d in days)


def _dm(iso: str, run_date: date) -> str:
    return f"{iso[8:10]}/{iso[5:7]}" + ("" if iso[:4] == f"{run_date:%Y}" else f"/{iso[:4]}")


# ── Quyền mua ────────────────────────────────────────────────────────────────

def _right_text(r: dict, run_date: date) -> str:
    end, today = r["transfer_end"], run_date.isoformat()

    def due(iso: str) -> str:       # đúng ngày hạn: tin chạy bù buổi sáng vẫn còn cả phiên để làm
        return f"hôm nay ({_dm(iso, run_date)})" if iso == today else _dm(iso, run_date)
    sell = "chưa rõ hạn bán quyền" if not end else "đã hết hạn bán quyền" if end < today else (
        f"hạn bán quyền {due(end)}")
    return (f"{r['symbol']}: quyền mua {r['ratio_own']:,g}:{r['ratio_earn']:,g} giá {r['price']:,.0f} đ, "
            f"hạn đăng ký và nộp tiền {due(r['sub_end'])}, {sell}. Không làm gì là mất quyền.")


def rights_lines(rights: Iterable[dict], told: Collection[str], run_date: date,
                 covered: "date | None" = None) -> "list[dict]":
    """Mỗi quyền tối đa một dòng, khi có hạn vừa tới mốc 2 ngày ("decide") hoặc 7 ngày ("soon") mà chưa nói.
    Mốc lỡ vì máy tắt vẫn nói ở lần chạy sau. `covered` = phiên mà tin nói tới (bỏ trống = chính `run_date`, tin
    tối): hạn tới phiên đó là đã muộn, còn tin chạy bù trước giờ mở cửa ĐÚNG ngày hạn là lần nhắc cuối. Hạn bị
    dời là khoá mới, được nói lại."""
    late = (covered or run_date).isoformat()
    out = []
    for r in rights:
        nearest, keys = [], []
        for kind, field in _DEADLINES:
            end = r[field]
            if not end or end <= late or end < run_date.isoformat():
                continue
            left = weekdays_left(run_date, date.fromisoformat(end))
            due = {m: f"{r['symbol']}|{r['exright']}|{kind}|{end}|{m}" for m in MILESTONES if left <= m}
            if due and due[min(due)] not in told:
                nearest.append(min(due))
                keys += [k for k in due.values() if k not in told]
        if keys:
            out.append({"group": "decide" if NEAR in nearest else "soon", "text": _right_text(r, run_date),
                        "keys": keys})
    return out


# ── Người nội bộ đăng ký bán ─────────────────────────────────────────────────

def _who(row: dict) -> str:
    """Chức vụ là của người nội bộ: của `related` nếu có. Quan hệ không phải họ hàng (công ty có người nội bộ
    làm chủ tịch…) thì không rõ ai là gì của ai, chỉ nói "có liên quan tới"."""
    role = top_role(row["position"]) or row["position"]
    if row["related"]:
        words = row["relation"].lower().split()
        kin = 0 < len(words) <= 3 and words[0] in _KIN
        tie = f"{' '.join(words)} của" if kin else "có liên quan tới"
        role = f"{tie} {row['related']}" + (f", {role}" if role else "")
    return row["person"] + (f" ({role})" if role else "")


def _against_volume(quantity: int, adv20: "float | None") -> str:
    if not adv20:
        return ""
    n = quantity / adv20
    return f", {f'bằng {n:,.1f}' if n >= 0.1 else 'chưa tới 0.1'} phiên giao dịch trung bình"


def insider_lines(insiders: Iterable[dict], adv20_by_ticker: "dict[str, float | None]",
                  told: Collection[str], run_date: date) -> "list[dict]":
    """Mỗi đăng ký bán đáng báo (`notable`) một dòng, nói một lần. Khối lượng trong câu là của người nội bộ đã
    công bố. `run_date` chỉ để biết ngày nào phải ghi cả năm."""
    out = []
    for row in insiders:
        adv20 = adv20_by_ticker.get(row["symbol"])
        if row["key"] in told or not notable(row, adv20):
            continue
        out.append({"group": "changed", "keys": [row["key"]], "text": (
            f"{row['symbol']}: {_who(row)} đăng ký bán {row['quantity']:,} cp từ {_dm(row['from'], run_date)} "
            f"đến {_dm(row['to'], run_date)}{_against_volume(row['quantity'], adv20)}.")})
    return out


# ── Phần chưa kiểm được ──────────────────────────────────────────────────────

def gap_text(parts: Collection[str], unreadable: bool) -> str:
    """Câu cho người đọc về các phần chưa kiểm được (`view()["failing"]`); lý do kỹ thuật để ở log."""
    if unreadable:
        return "Không đọc được dữ liệu hạn quyền mua và người nội bộ đăng ký bán, tối nay chưa kiểm."
    tickers = [p for p in parts if p != RIGHTS]
    what = [RIGHTS] * (RIGHTS in parts) + [f"người nội bộ đăng ký bán của {', '.join(tickers)}"] * bool(tickers)
    return f"Chưa kiểm được {' và '.join(what)} (chưa lấy được dữ liệu từ nguồn SSI)."


# ── Sổ đã nói ────────────────────────────────────────────────────────────────

def told_entries(keys: Iterable[str]) -> "dict[str, str]":
    """{khoá: ngày hạn ISO} để cất vào `told`. Cả hai loại khoá đều để ngày hạn ở phần áp chót (khoá nội bộ do
    `vnstock_holdings_feed.parse_insider` đặt)."""
    return {k: k.split("|")[-2] for k in keys}


def prune_told(told: "dict[str, str]", today: date) -> "dict[str, str]":
    """Bản mới của `told`, bỏ khoá đã quá ngày hạn hơn `TOLD_KEEP_DAYS` ngày."""
    oldest = (today - timedelta(days=TOLD_KEEP_DAYS)).isoformat()
    return {k: end for k, end in told.items() if end >= oldest}
