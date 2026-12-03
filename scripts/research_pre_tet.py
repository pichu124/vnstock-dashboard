"""T1 (NGHIÊN CỨU) — hiệu ứng trước Tết: mua đóng cửa T−6, bán đóng cửa T−1.

Đăng ký trước (quy tắc, mẫu, phí, kiểm định, luật quyết định): `docs/research/log.md` mục T1.
Script này CHỈ làm đúng những gì đã đăng ký — sửa tham số ở đây = mở mục mới trong nhật ký.

CHỈ ĐỌC kho (đối chiếu phần chồng) + gọi nguồn lấy chuỗi chỉ số cũ, giữ TRONG BỘ NHỚ, không
ghi kho. Cần API key nguồn ⇒ chạy ở 🖥️ DESKTOP, tránh lúc pipeline đang chạy.

    python scripts/research_pre_tet.py --out pre_tet.md
    python scripts/research_pre_tet.py --csv VNINDEX=vnindex_investing.csv --dayfirst   # nguồn thiếu năm cũ

Mẫu (xem log.md): S2 = VNINDEX Tết 2001–2011 (DÙNG ĐỂ QUYẾT ĐỊNH, H1 + H2) · S1 = VN30 Tết
2013–2024 (tái lập + kiểm nghi vấn log10) · S3 = Tết 2025–2026 (mô tả) · S4 = paper Tết 2027.
"""
from __future__ import annotations

import argparse
import itertools
import math
import random
import sys
from bisect import bisect_left
from dataclasses import dataclass
from datetime import date
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

# Mùng 1 Tết theo âm lịch VIỆT NAM (2007 là 17/02, lệch Trung Quốc một ngày).
TET = {
    2001: date(2001, 1, 24), 2002: date(2002, 2, 12), 2003: date(2003, 2, 1),
    2004: date(2004, 1, 22), 2005: date(2005, 2, 9), 2006: date(2006, 1, 29),
    2007: date(2007, 2, 17), 2008: date(2008, 2, 7), 2009: date(2009, 1, 26),
    2010: date(2010, 2, 14), 2011: date(2011, 2, 3), 2012: date(2012, 1, 23),
    2013: date(2013, 2, 10), 2014: date(2014, 1, 31), 2015: date(2015, 2, 19),
    2016: date(2016, 2, 8), 2017: date(2017, 1, 28), 2018: date(2018, 2, 16),
    2019: date(2019, 2, 5), 2020: date(2020, 1, 25), 2021: date(2021, 2, 12),
    2022: date(2022, 2, 1), 2023: date(2023, 1, 22), 2024: date(2024, 2, 10),
    2025: date(2025, 1, 29), 2026: date(2026, 2, 17), 2027: date(2027, 2, 6),
}

HOLD = 5                    # phiên T−5…T−1 (PRE5 của bài)
FEE = 0.004                 # phí khứ hồi
DRIFT_WIN = 5               # bỏ [T−5, T+5] khi tính mức trôi μ
MAX_GAP_BEFORE = 10         # T−1 cách mùng 1 quá 10 ngày lịch ⇒ thiếu dữ liệu quanh Tết
MIN_HOLIDAY_GAP = 3         # phiên sau T−1 cách < 3 ngày lịch ⇒ không thấy kỳ nghỉ
PLACEBO_GAP = 10            # Tết giả cách mọi Tết thật > 10 phiên
N_RANDOM = 20_000
EXACT_MAX = 16              # n ≤ 16 ⇒ sign-flip liệt kê đủ 2ⁿ
SEED = 20261203
N_TRIALS = 2                # H1 + H2 — sổ đếm ở log.md
ALPHA = 0.1                 # quyết khi p × N_TRIALS < ALPHA

S1 = (date(2012, 2, 6), date(2024, 12, 31))           # mẫu bài gốc
S2 = (date(2000, 1, 1), date(2011, 12, 31))
S3 = (date(2025, 1, 1), date(2026, 12, 31))
PAPER = {"sd": 0.0052, "min": -0.0302, "max": 0.0225, "pre2": 0.0031, "pre5": 0.0023}
UNIT_TOL = 0.15
S2_REQUIRED = len([y for y, t in TET.items() if S2[0] <= t <= S2[1]])   # đủ 11 kỳ mới quyết
MAX_DAILY_JUMP = 0.5        # |ln(c_k/c_{k−1})| > 0,5 ⇒ chuỗi hỏng (sai đơn vị/định dạng số)


@dataclass
class Event:
    year: int
    tet: date
    t6: "date | None" = None
    t1: "date | None" = None
    i1: int = -1               # chỉ số phiên T−1 trong chuỗi
    r: float = float("nan")    # lợi suất thường T−6 → T−1
    x: float = float("nan")    # vượt mức trôi (log)
    n: float = float("nan")    # ròng sau phí
    span: int = 0              # số ngày lịch nắm giữ
    skip: str = ""


# ── Sự kiện ────────────────────────────────────────────────────────────────────

def find_event(dates: list[date], closes: list[float], year: int, tet: date) -> Event:
    ev = Event(year, tet)
    i = bisect_left(dates, tet) - 1
    if i < 0:
        ev.skip = "không có phiên nào trước Tết"
        return ev
    if (tet - dates[i]).days > MAX_GAP_BEFORE:
        ev.skip = f"phiên cuối trước Tết ({dates[i]}) cách mùng 1 > {MAX_GAP_BEFORE} ngày"
        return ev
    if i + 1 < len(dates) and (dates[i + 1] - dates[i]).days < MIN_HOLIDAY_GAP:
        ev.skip = f"không thấy kỳ nghỉ sau {dates[i]}"
        return ev
    if i - HOLD < 0:
        ev.skip = f"chưa đủ {HOLD + 1} phiên tính đến T−1"
        return ev
    c6, c1 = closes[i - HOLD], closes[i]
    if not (c6 > 0 and c1 > 0):
        ev.skip = "giá đóng cửa không hợp lệ"
        return ev
    ev.t6, ev.t1, ev.i1 = dates[i - HOLD], dates[i], i
    ev.r = c1 / c6 - 1
    ev.n = ev.r - FEE
    ev.span = (ev.t1 - ev.t6).days
    return ev


def events_in(dates, closes, lo: date, hi: date) -> list[Event]:
    """Mọi kỳ Tết có mùng 1 trong [lo, hi] — kể cả kỳ bị bỏ (có lý do)."""
    out = []
    for y, tet in sorted(TET.items()):
        if not (lo <= tet <= hi):
            continue
        ev = find_event(dates, closes, y, tet)
        if not ev.skip and ev.t6 < lo:
            ev.skip = f"T−6 ({ev.t6}) trước đầu mẫu {lo}"
        out.append(ev)
    return out


def drift(dates, closes, lo: date, hi: date, event_idx: list[int]) -> float:
    """μ = TB lợi suất log ngày trong [lo, hi], bỏ phiên trong [T−5, T+5] của mọi Tết."""
    banned = set()
    for i in event_idx:
        banned.update(range(i - DRIFT_WIN + 1, i + DRIFT_WIN + 1))
    rets = [math.log(closes[k] / closes[k - 1])
            for k in range(1, len(dates))
            if lo <= dates[k] <= hi and k not in banned and closes[k] > 0 and closes[k - 1] > 0]
    return sum(rets) / len(rets) if rets else 0.0


def all_tet_idx(dates, closes) -> list[int]:
    """Phiên cuối trước MỌI mùng 1 có trong chuỗi — kể cả kỳ bị bỏ, để μ và placebo không
    nuốt cửa sổ Tết thật của kỳ đó."""
    out = []
    for tet in TET.values():
        i = bisect_left(dates, tet) - 1
        if i >= 0 and (tet - dates[i]).days <= 30:
            out.append(i)
    return out


def fill_excess(evs: list[Event], mu: float) -> None:
    for ev in evs:
        if not ev.skip:
            ev.x = math.log1p(ev.r) - HOLD * mu


# ── Kiểm định ──────────────────────────────────────────────────────────────────

def _mean(xs):
    return sum(xs) / len(xs)


def sign_flip_p(xs: list[float], n_random: int = N_RANDOM, seed: int = SEED) -> float:
    """p một phía: tỉ lệ cách lật dấu cho TB ≥ TB thực. n ≤ 16 ⇒ chính xác."""
    n = len(xs)
    if n == 0:
        return float("nan")
    obs = _mean(xs) - 1e-12
    if n <= EXACT_MAX:
        hit = sum(1 for signs in itertools.product((1, -1), repeat=n)
                  if _mean([s * x for s, x in zip(signs, xs)]) >= obs)
        return hit / 2 ** n
    rng = random.Random(seed)
    hit = sum(1 for _ in range(n_random)
              if _mean([x if rng.random() < 0.5 else -x for x in xs]) >= obs)
    return (1 + hit) / (1 + n_random)


def block_sign_flip_p(xs: list[float], block: int = 2, **kw) -> float:
    """Lật dấu theo khối kỳ liền nhau (cùng dấu trong khối) — khi dãy có tự tương quan."""
    blocks = [xs[k:k + block] for k in range(0, len(xs), block)]
    n, obs = len(blocks), _mean(xs) - 1e-12
    total = len(xs)
    if n <= EXACT_MAX:
        hit = 0
        for signs in itertools.product((1, -1), repeat=n):
            s = sum(sg * sum(b) for sg, b in zip(signs, blocks))
            hit += s / total >= obs
        return hit / 2 ** n
    rng = random.Random(kw.get("seed", SEED))
    n_random = kw.get("n_random", N_RANDOM)
    hit = 0
    for _ in range(n_random):
        s = sum((1 if rng.random() < 0.5 else -1) * sum(b) for b in blocks)
        hit += s / total >= obs
    return (1 + hit) / (1 + n_random)


def rho1(xs: list[float]) -> float:
    n = len(xs)
    if n < 3:
        return float("nan")
    m = _mean(xs)
    den = sum((x - m) ** 2 for x in xs)
    if den == 0:
        return 0.0
    return sum((xs[k] - m) * (xs[k - 1] - m) for k in range(1, n)) / den


def placebo_p(dates, closes, lo: date, hi: date, n_events: int, obs_mean: float, mu: float,
              tet_idx: list[int], n_random: int = N_RANDOM, seed: int = SEED) -> float:
    """Rút n 'Tết giả' (phiên kết thúc ngẫu nhiên, có lặp) cách mọi Tết thật > PLACEBO_GAP phiên."""
    cands = [k for k in range(HOLD, len(dates))
             if lo <= dates[k - HOLD] and dates[k] <= hi
             and all(abs(k - i) > PLACEBO_GAP for i in tet_idx)
             and closes[k] > 0 and closes[k - HOLD] > 0]
    if not cands or n_events == 0:
        return float("nan")
    xs = [math.log(closes[k] / closes[k - HOLD]) - HOLD * mu for k in cands]
    rng = random.Random(seed)
    obs = obs_mean - 1e-12
    hit = sum(1 for _ in range(n_random)
              if _mean([xs[rng.randrange(len(xs))] for _ in range(n_events)]) >= obs)
    return (1 + hit) / (1 + n_random)


@dataclass
class Verdict:
    n: int
    mean_r: float
    mean_x: float
    mean_n: float
    hit_x: float
    rho: float
    p_x: float
    p_x_block: "float | None"
    p_placebo: float
    p_n: float
    p_n_block: "float | None"
    p_h1: float
    p_h2: float
    passed: bool


def decide(dates, closes, evs: list[Event], lo: date, hi: date, mu: float,
           tet_idx: list[int], n_random: int = N_RANDOM) -> "Verdict | None":
    ok = [e for e in evs if not e.skip]
    if not ok:
        return None
    xs, ns = [e.x for e in ok], [e.n for e in ok]
    n = len(ok)
    rho = rho1(xs)
    need_block = not math.isnan(rho) and abs(rho) > 2 / math.sqrt(n)
    p_x = sign_flip_p(xs, n_random)
    p_n = sign_flip_p(ns, n_random)
    p_xb = block_sign_flip_p(xs, n_random=n_random) if need_block else None
    p_nb = block_sign_flip_p(ns, n_random=n_random) if need_block else None
    p_pl = placebo_p(dates, closes, lo, hi, n, _mean(xs), mu, tet_idx, n_random)
    # placebo không tính được ⇒ p cuối H1 = NaN ⇒ không bao giờ ĐẠT (log.md: max của cả ba)
    p_h1 = float("nan") if math.isnan(p_pl) else max(p for p in (p_x, p_xb, p_pl) if p is not None)
    p_h2 = max(p for p in (p_n, p_nb) if p is not None)
    return Verdict(n, _mean([e.r for e in ok]), _mean(xs), _mean(ns),
                   sum(x > 0 for x in xs) / n, rho, p_x, p_xb, p_pl, p_n, p_nb,
                   p_h1, p_h2,
                   passed=(not math.isnan(p_h1)) and p_h1 * N_TRIALS < ALPHA
                   and p_h2 * N_TRIALS < ALPHA)


# ── Tái lập S1 + nghi vấn log10 ────────────────────────────────────────────────

def unit_check(dates, closes, evs: list[Event], lo: date = S1[0], hi: date = S1[1]) -> dict:
    ln = [(dates[k], math.log(closes[k] / closes[k - 1])) for k in range(1, len(dates))
          if lo <= dates[k] <= hi and dates[k - 1] >= lo and closes[k] > 0 and closes[k - 1] > 0]
    if len(ln) < 30:
        return {}
    pre2, pre5 = [], []
    for e in evs:
        if e.skip:
            continue
        for back in range(HOLD):
            k = e.i1 - back
            r = math.log(closes[k] / closes[k - 1])
            pre5.append(r)
            if back < 2:
                pre2.append(r)
    vals = [r for _, r in ln]
    m = _mean(vals)
    sd = math.sqrt(sum((r - m) ** 2 for r in vals) / (len(vals) - 1))
    out = {"n": len(vals)}
    for unit, k in (("ln", 1.0), ("log10", 1 / math.log(10))):
        out[unit] = {"sd": sd * k, "min": min(vals) * k, "max": max(vals) * k,
                     "pre2": _mean(pre2) * k if pre2 else float("nan"),
                     "pre5": _mean(pre5) * k if pre5 else float("nan")}
    fits = [u for u in ("ln", "log10") if abs(out[u]["sd"] / PAPER["sd"] - 1) <= UNIT_TOL]
    out["unit"] = fits[0] if len(fits) == 1 else ("không rõ" if not fits else "cả hai")
    return out


# ── Dữ liệu ────────────────────────────────────────────────────────────────────

def _norm(c: float) -> float:
    c = float(c)
    return c / 1000 if c > 5000 else c


def _fetch_source(sym: str, start: str, end: str) -> "tuple[list[date], list[float]]":
    import vnstock_updater as up
    df = up._fetch_prices(sym, start, end)
    return _frame_to_series(df, "time", "close")


def _frame_to_series(df, tcol: str, ccol: str, dayfirst: bool = False):
    import pandas as pd
    if df is None or len(df) == 0:
        return [], []
    t = pd.to_datetime(df[tcol], dayfirst=dayfirst)
    c = df[ccol]
    if not pd.api.types.is_numeric_dtype(c):
        c = c.astype(str).str.strip()
        if c.str.fullmatch(_VN_NUM).mean() > 0.5:      # "1.041,33" — investing.com bản tiếng Việt
            c = c.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
        else:                                          # "1,041.33" — bản tiếng Anh
            c = c.str.replace(",", "", regex=False)
    pairs = {}
    for d, v in zip(t, pd.to_numeric(c, errors="coerce")):
        if pd.notna(d) and pd.notna(v) and v > 0:
            pairs[d.date()] = _norm(v)
    ds = sorted(pairs)
    return ds, [pairs[d] for d in ds]


_VN_NUM = r"\d{1,3}(?:\.\d{3})*,\d+|\d+,\d+"


def first_jump(dates: list[date], closes: list[float]) -> "date | None":
    """Phiên đầu tiên có |ln(c_k/c_{k−1})| > MAX_DAILY_JUMP — dấu hiệu sai đơn vị/định dạng."""
    for k in range(1, len(closes)):
        if abs(math.log(closes[k] / closes[k - 1])) > MAX_DAILY_JUMP:
            return dates[k]
    return None


_TCOLS = ("time", "date", "Date", "Ngày", "ngày")
_CCOLS = ("close", "Close", "Price", "Đóng cửa", "Lần cuối")


def load_csv(path: str, dayfirst: bool = False):
    import pandas as pd
    df = pd.read_csv(path)
    tcol = next((c for c in _TCOLS if c in df.columns), None)
    ccol = next((c for c in _CCOLS if c in df.columns), None)
    if not tcol or not ccol:
        raise ValueError(f"{path}: cần cột ngày {_TCOLS} và cột đóng cửa {_CCOLS}; có {list(df.columns)}")
    return _frame_to_series(df, tcol, ccol, dayfirst)


def warehouse_series(warehouse: Path, sym: str):
    import pandas as pd
    import pyarrow.parquet as pq
    frames = []
    for pf in sorted((warehouse / "prices" / f"ticker={sym}").glob("year=*/*.parquet")):
        try:
            frames.append(pq.read_table(str(pf), columns=["time", "close"]).to_pandas())
        except Exception:
            continue
    if not frames:
        return [], []
    return _frame_to_series(pd.concat(frames, ignore_index=True), "time", "close")


def overlap_note(src: tuple, wh: tuple) -> str:
    if not wh[0]:
        return "kho không có chuỗi này để đối chiếu"
    w = dict(zip(*wh))
    devs = sorted(abs(c / w[d] - 1) for d, c in zip(*src) if d in w and w[d])
    if not devs:
        return "không có phiên chồng với kho"
    return f"lệch kho trung vị {devs[len(devs) // 2]:.2%} trên {len(devs)} phiên chồng"


def coverage(dates: list[date]) -> str:
    years: dict = {}
    for d in dates:
        years[d.year] = years.get(d.year, 0) + 1
    return " · ".join(f"{y}: {n}" for y, n in sorted(years.items()))


# ── Báo cáo ────────────────────────────────────────────────────────────────────

def _pct(v: float) -> str:
    return "—" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v * 100:+.2f}%"


def _p(v) -> str:
    return "—" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.4f}"


def event_table(evs: list[Event]) -> list[str]:
    lines = ["| Tết | T−6 | T−1 | Ngày lịch | R | X (vượt trôi) | N (ròng) | Ghi chú |",
             "|---|---|---|---|---|---|---|---|"]
    for e in evs:
        if e.skip:
            lines.append(f"| {e.tet} | — | — | — | — | — | — | bỏ: {e.skip} |")
        else:
            x = math.expm1(e.x) if not math.isnan(e.x) else float("nan")
            lines.append(f"| {e.tet} | {e.t6} | {e.t1} | {e.span} | {_pct(e.r)} | {_pct(x)} "
                         f"| {_pct(e.n)} | |")
    return lines


def describe(evs: list[Event]) -> str:
    ok = [e for e in evs if not e.skip]
    if not ok:
        return "không có kỳ nào dùng được"
    return (f"n = {len(ok)} · TB R {_pct(_mean([e.r for e in ok]))} · "
            f"TB X {_pct(math.expm1(_mean([e.x for e in ok])))} · TB N {_pct(_mean([e.n for e in ok]))} · "
            f"số kỳ X > 0: {sum(e.x > 0 for e in ok)}/{len(ok)}")


def report(series: dict, notes: list[str], n_random: int = N_RANDOM) -> str:
    """series: {"VNINDEX": (dates, closes), "VN30": (dates, closes)} — chuỗi có thể rỗng."""
    out = ["# T1 — Hiệu ứng trước Tết: kết quả", "",
           f"Đăng ký trước: `docs/research/log.md` mục T1. Phí khứ hồi {FEE:.1%}. "
           f"`n_trials` = {N_TRIALS}; quyết khi p × {N_TRIALS} < {ALPHA}.", "", "## Dữ liệu", ""]
    out += [f"- {n}" for n in notes]

    vi = series.get("VNINDEX", ([], []))
    v30 = series.get("VN30", ([], []))

    out += ["", "## S2 — VNINDEX Tết 2001–2011 (ngoài mẫu, DÙNG ĐỂ QUYẾT ĐỊNH)", ""]
    verdict = None
    if vi[0]:
        idx = all_tet_idx(*vi)
        evs = events_in(*vi, *S2)
        mu = drift(*vi, *S2, idx)
        fill_excess(evs, mu)
        out += [f"Mức trôi μ = {mu * 100:+.4f}%/ngày (5 phiên: {_pct(math.expm1(HOLD * mu))}).", ""]
        out += event_table(evs)
        n_ok = sum(not e.skip for e in evs)
        if n_ok == S2_REQUIRED:
            verdict = decide(*vi, evs, *S2, mu, idx, n_random)
        else:
            out += ["", f"Chỉ {n_ok}/{S2_REQUIRED} kỳ dùng được — mẫu quyết định phải đủ "
                        f"{S2_REQUIRED} kỳ (log.md)."]
    if verdict is None:
        out += ["", "**H1/H2: KHÔNG ĐỦ DỮ LIỆU** — bổ sung năm cũ bằng `--csv VNINDEX=…`; "
                    "không thay mẫu khác (log.md)."]
    else:
        v = verdict
        out += ["", f"n = {v.n} · TB R {_pct(v.mean_r)} · TB X {_pct(math.expm1(v.mean_x))} · "
                    f"TB N {_pct(v.mean_n)} · tỉ lệ X > 0: {v.hit_x:.0%} · ρ₁ = {v.rho:+.2f} "
                    f"(ngưỡng ±{2 / math.sqrt(v.n):.2f})", "",
                "| Giả thuyết | sign-flip | khối 2 kỳ | placebo | p cuối | p × n_trials |",
                "|---|---|---|---|---|---|",
                f"| H1: TB X > 0 | {_p(v.p_x)} | {_p(v.p_x_block)} | {_p(v.p_placebo)} | "
                f"{_p(v.p_h1)} | {_p(v.p_h1 * N_TRIALS)} |",
                f"| H2: TB N > 0 | {_p(v.p_n)} | {_p(v.p_n_block)} | — | "
                f"{_p(v.p_h2)} | {_p(v.p_h2 * N_TRIALS)} |", "",
                f"**Kết luận T1: {'ĐẠT' if v.passed else 'KHÔNG ĐẠT'}** "
                f"(cần cả hai p × {N_TRIALS} < {ALPHA}).",
                "Ghi chú: ĐẠT chưa phải là dùng tiền thật — còn chờ S3 cùng dấu và paper Tết 2027 (log.md)."]

    out += ["", "## S1 — VN30 Tết 2013–2024 (tái lập trong mẫu, chỉ mô tả)", ""]
    if v30[0]:
        idx = all_tet_idx(*v30)
        evs = events_in(*v30, *S1)
        mu = drift(*v30, *S1, idx)
        fill_excess(evs, mu)
        out += event_table(evs) + ["", describe(evs), ""]
        uc = unit_check(*v30, evs)
        if uc:
            out += [f"**Nghi vấn log10** (lợi suất ngày VN30 {S1[0]} → {S1[1]}, n = {uc['n']}):", "",
                    "| | SD | min | max | TB PRE2 | TB PRE5 |", "|---|---|---|---|---|---|",
                    f"| Bài (Bảng 1) | {PAPER['sd']:.4f} | {PAPER['min']:.4f} | {PAPER['max']:.4f} "
                    f"| {PAPER['pre2']:.4f} | {PAPER['pre5']:.4f} |"]
            for u in ("ln", "log10"):
                s = uc[u]
                out.append(f"| Kho, {u} | {s['sd']:.4f} | {s['min']:.4f} | {s['max']:.4f} "
                           f"| {s['pre2']:.4f} | {s['pre5']:.4f} |")
            out += ["", f"Đơn vị khớp SD của bài (±{UNIT_TOL:.0%}): **{uc['unit']}**."
                    + (" ⇒ mọi con số % của bài cần nhân ≈ 2,303." if uc["unit"] == "log10" else "")]
        else:
            out.append("Không đủ phiên VN30 trong mẫu bài để kiểm đơn vị.")
    else:
        out.append("Không có chuỗi VN30.")

    out += ["", "## S3 — Tết 2025–2026 (ngoài mẫu sau bài, chỉ mô tả)", ""]
    for sym, ser in (("VN30", v30), ("VNINDEX", vi)):
        if not ser[0]:
            out.append(f"- {sym}: không có chuỗi.")
            continue
        idx = all_tet_idx(*ser)
        evs = events_in(*ser, *S3)
        mu = drift(*ser, S1[0] if sym == "VN30" else S2[0], S3[1], idx)
        fill_excess(evs, mu)
        out += [f"**{sym}** (μ tính từ đầu chuỗi tới hết 2026):", ""] + event_table(evs) + [""]

    out += ["## S4 — Paper Tết 2027", "",
            f"Mùng 1 = {TET[2027]}. T−1 = phiên cuối trước kỳ nghỉ theo lịch nghỉ chính thức HOSE; "
            "mua đóng cửa T−6, bán đóng cửa T−1 trên VN30 và E1VFVN30. Ghi giá vào log.md khi tới ngày."]
    return "\n".join(out)


def load_all(warehouse: Path, csvs: dict, dayfirst: bool, today: date,
             fetch=_fetch_source) -> "tuple[dict, list[str]]":
    series, notes = {}, []
    for sym, start in (("VNINDEX", "2000-07-01"), ("VN30", "2012-01-01")):
        if sym in csvs:
            src, how = load_csv(csvs[sym], dayfirst), f"CSV `{csvs[sym]}`"
        else:
            try:
                src, how = fetch(sym, start, today.isoformat()), "nguồn (`VNSTOCK_SOURCE`)"
            except Exception as e:           # mạng / API key / nguồn không có mã
                src, how = ([], []), f"nguồn lỗi ({type(e).__name__}: {e})"
        jump = first_jump(*src) if src[0] else None
        if jump:
            notes.append(f"{sym}: BỎ chuỗi — giá nhảy > e^{MAX_DAILY_JUMP} lần trong một phiên "
                         f"tại {jump} ({how}); kiểm đơn vị / định dạng số")
            src = ([], [])
        series[sym] = src
        if not src[0]:
            if not jump:
                notes.append(f"{sym}: KHÔNG có dữ liệu — {how}")
            continue
        notes.append(f"{sym}: {how}, {src[0][0]} → {src[0][-1]}, {len(src[0])} phiên; "
                     f"{overlap_note(src, warehouse_series(warehouse, sym))}; giữ trong bộ nhớ, không ghi kho")
        notes.append(f"{sym} số phiên theo năm: {coverage(src[0])}")
    return series, notes


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(description="T1: hiệu ứng trước Tết (đăng ký ở docs/research/log.md)")
    ap.add_argument("--out", default=None, help="ghi báo cáo Markdown ra file (ngoài kho)")
    ap.add_argument("--warehouse", default=str(_REPO / "data_warehouse"))
    ap.add_argument("--csv", action="append", default=[], metavar="MÃ=ĐƯỜNG_DẪN",
                    help="thay nguồn bằng CSV (cột ngày + đóng cửa) cho VNINDEX hoặc VN30")
    ap.add_argument("--dayfirst", action="store_true", help="CSV ghi ngày dạng dd/mm/yyyy")
    a = ap.parse_args(argv)
    csvs = {}
    for item in a.csv:
        sym, _, path = item.partition("=")
        if sym.upper() not in ("VNINDEX", "VN30") or not path:
            ap.error(f"--csv phải dạng VNINDEX=đường_dẫn hoặc VN30=đường_dẫn, nhận '{item}'")
        csvs[sym.upper()] = path
    series, notes = load_all(Path(a.warehouse), csvs, a.dayfirst, date.today())
    if not any(s[0] for s in series.values()):
        print("[T1] ❌ không lấy được chuỗi nào — xem ghi chú dữ liệu:\n" + "\n".join(notes))
        return 2
    text = report(series, notes)
    print(text)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
        print(f"[T1] đã ghi {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
