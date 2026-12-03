"""T2 (NGHIÊN CỨU) — walk-forward chọn quy tắc (Nguyen 2022, W4318571783), chỉ chiều mua.

Đăng ký trước (vũ trụ, biến, 66 quy tắc, top-7, phí, chuẩn, kiểm định, luật quyết định):
`docs/research/log.md` mục "T2 — ĐĂNG KÝ". Script làm ĐÚNG phần đó — đổi tham số = mở mục mới.

CHỈ ĐỌC kho. Gọi nguồn lấy VNINDEX (bộ nhớ) và bảng cân đối năm (cache NGOÀI kho:
`~/vnstock_research/wf_bs_cache.json`). Cần API key ⇒ 🖥️ DESKTOP, tránh lúc pipeline chạy.

    python scripts/research_walk_forward.py --out wf.md            # lần đầu tải BCTC (~vài chục phút)
    python scripts/research_walk_forward.py --no-fetch --out wf.md # chỉ dùng cache
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import os
import sys
from dataclasses import dataclass, field
from datetime import date
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

_REPO = Path(__file__).resolve().parent.parent
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

FORMATIONS = range(2017, 2027)       # lập danh mục cuối tháng 6 các năm này
FIRST_OOS = 2022
WINDOW = 5                           # số lần lập trong mẫu
TOP = 7
LIQ_MIN_VND = 5e9
LIQ_WIN = 20
MIN_MEMBERS = 3
MIN_IS_MONTHS = 36
BETA_MIN, BETA_MAX = 24, 60
FEE = 0.004
N_RANDOM = 20_000
SEED = 20261203
N_TRIALS = 4                         # cộng dồn toàn nhật ký (T1: 2, T2: 2)
ALPHA = 0.1
BLOCK = 3
VARS = ("SIZE", "BM", "MOM", "BETA")
DEFAULT_CACHE = Path.home() / "vnstock_research" / "wf_bs_cache.json"
MAX_MISSING_BS = 0.05                # thiếu BCTC > 5 % số mã CÒN GIAO DỊCH cần ⇒ không ra kết luận
STALE_DAYS = 60                      # bar cuối cũ hơn 60 ngày ⇒ mã đã ngừng giao dịch
SILENT_STREAK = 20                   # 20 mã rỗng liền ⇒ hỏi mã đối chứng
CANARY = "VCB"


def _rules() -> list[tuple]:
    one = [((v, k),) for v in VARS for k in (1, 2, 3)]
    two = [((a, i), (b, j)) for a, b in combinations(VARS, 2) for i in (1, 2, 3) for j in (1, 2, 3)]
    return one + two


RULES = _rules()


def rule_name(rule: tuple) -> str:
    return "∧".join(f"{v}{k}" for v, k in rule)


# ── Lưới tháng (khoá tháng = năm·12 + tháng − 1, số nguyên) ───────────────────

def mk(y: int, m: int) -> int:
    return y * 12 + m - 1


def ym(k: int) -> "tuple[int, int]":
    return k // 12, k % 12 + 1


def month_grid(start: int, end: int) -> list[int]:
    return list(range(start, end + 1))


def last_complete_month(today: date) -> int:
    return mk(today.year, today.month) - 1


def data_last_month(data_end: date) -> int:
    """Tháng của phiên cuối trong kho chỉ tính là trọn khi phiên đó từ ngày 25 trở đi."""
    k = mk(data_end.year, data_end.month)
    return k if data_end.day >= 25 else k - 1


def holding_months(t: int, months: list[int]) -> list[int]:
    """Tháng 7/t … 6/t+1 có trong lưới."""
    keep = set(months)
    return [m for m in range(mk(t, 7), mk(t + 1, 6) + 1) if m in keep]


# ── Dữ liệu giá ────────────────────────────────────────────────────────────────

@dataclass
class Panel:
    months: list              # khoá tháng (int)
    px: pd.DataFrame          # tháng × mã: đóng cửa cuối tháng (đứng giá sau bar cuối; NaN trước bar đầu)
    has_bar: pd.DataFrame     # tháng × mã: tháng đó có bar thật
    gtgd: dict = field(default_factory=dict)   # năm → {mã: GTGD TB20 tại phiên cuối tháng 6} (chỉ mã có bar tháng 6)


def build_panel(daily: dict, months: list[int]) -> Panel:
    """daily: {mã: DataFrame time(date)/close/volume}."""
    idx = pd.Index(months)
    px, hb, gt = {}, {}, {}
    for sym, df in daily.items():
        if df.empty:
            continue
        t = pd.to_datetime(df["time"])
        keys = (t.dt.year * 12 + t.dt.month - 1).to_numpy()
        last = pd.Series(df["close"].to_numpy(dtype=float), index=keys).groupby(level=0).last()
        s = last.reindex(idx)
        hb[sym] = s.notna()
        px[sym] = s.ffill()                       # ffill không lấp trước bar đầu
        vol = df["volume"].to_numpy(dtype=float) if "volume" in df else np.zeros(len(df))
        val = df["close"].to_numpy(dtype=float) * 1000 * vol
        dts = df["time"].to_list()
        for y in FORMATIONS:
            k = bisect.bisect_right(dts, date(y, 6, 30)) - 1
            if k >= 0 and dts[k] >= date(y, 6, 1):
                win = val[max(0, k - LIQ_WIN + 1):k + 1]
                gt.setdefault(y, {})[sym] = float(np.nanmean(win)) if np.isfinite(win).any() else 0.0
    return Panel(months, pd.DataFrame(px, index=idx), pd.DataFrame(hb, index=idx).fillna(False), gt)


# ── Biến ở mỗi lần lập ─────────────────────────────────────────────────────────

def beta_dimson(r: np.ndarray, mkt: np.ndarray, mkt_lag: np.ndarray) -> float:
    ok = ~(np.isnan(r) | np.isnan(mkt) | np.isnan(mkt_lag))
    if ok.sum() < BETA_MIN:
        return float("nan")
    X = np.column_stack([np.ones(ok.sum()), mkt[ok], mkt_lag[ok]])
    coef, *_ = np.linalg.lstsq(X, r[ok], rcond=None)
    return float(coef[1] + coef[2])


def formation_vars(t: int, panel: Panel, mkt: pd.Series, shares: dict, equity: dict) -> pd.DataFrame:
    """Vũ trụ + 4 biến ở cuối 6/t (log.md). equity: {mã: {năm: vốn CSH VND}}."""
    months = panel.months
    jun, may, prev_jun, dec = mk(t, 6), mk(t, 5), mk(t - 1, 6), mk(t - 1, 12)
    if jun not in panel.px.index or dec not in panel.px.index:
        return pd.DataFrame(columns=list(VARS))
    win = [m for m in months if mk(t - 5, 7) <= m <= jun]                  # ≤ 60 tháng
    mret = mkt.pct_change()
    m_now = mret.reindex(win).to_numpy()
    m_lag = mret.shift(1).reindex(win).to_numpy()
    rows = {}
    for sym, g in panel.gtgd.get(t, {}).items():
        if not (g >= LIQ_MIN_VND) or sym not in panel.px.columns or not panel.has_bar.at[jun, sym]:
            continue
        n = shares.get(sym)
        eq = (equity.get(sym) or {}).get(t - 1)
        p_jun, p_may, p_pj, p_dec = (panel.px.at[m, sym] for m in (jun, may, prev_jun, dec))
        if not n or n <= 0 or eq is None or eq <= 0:
            continue
        if any(np.isnan(v) or v <= 0 for v in (p_jun, p_may, p_pj, p_dec)):
            continue
        col = panel.px[sym]
        hb = panel.has_bar[sym]
        r = (col / col.shift(1) - 1).where(hb & hb.shift(1, fill_value=False)).reindex(win).to_numpy()
        beta = beta_dimson(r, m_now, m_lag)
        if np.isnan(beta):
            continue
        rows[sym] = {"SIZE": p_jun * 1000 * n, "BM": eq / (p_dec * 1000 * n),
                     "MOM": p_may / p_pj - 1, "BETA": beta}
    return pd.DataFrame.from_dict(rows, orient="index", columns=list(VARS))


def terciles(df: pd.DataFrame) -> pd.DataFrame:
    """1 = thấp, 3 = cao; theo hạng (hoà hạng chia đều)."""
    out = pd.DataFrame(index=df.index)
    for v in VARS:
        pct = df[v].rank(method="first", pct=True)
        out[v] = np.ceil(pct * 3).clip(1, 3).astype(int)
    return out


def members(terc: pd.DataFrame, rule: tuple) -> list[str]:
    mask = pd.Series(True, index=terc.index)
    for v, k in rule:
        mask &= terc[v] == k
    return list(terc.index[mask])


def bh_returns(panel: Panel, syms: list[str], t: int) -> pd.Series:
    """Lợi suất tháng của danh mục EW mua cuối 6/t, giữ nguyên tới 6/t+1 (rỗng nếu < MIN_MEMBERS mã)."""
    hm = holding_months(t, panel.months)
    if len(syms) < MIN_MEMBERS or not hm:
        return pd.Series(dtype=float)
    base = panel.px.loc[mk(t, 6), syms]
    rel = panel.px.loc[hm, syms].divide(base, axis=1)
    v = pd.concat([pd.Series([1.0], index=[mk(t, 6)]), rel.mean(axis=1)])
    return (v / v.shift(1) - 1).iloc[1:]


# ── Walk-forward ───────────────────────────────────────────────────────────────

@dataclass
class Result:
    strat: pd.Series
    ew: pd.Series
    vni: pd.Series
    picks: dict          # năm ngoài mẫu → list quy tắc
    n_members: dict      # năm → TB số mã/quy tắc được chọn
    universe: dict       # năm lập → số mã
    median_bm: dict = field(default_factory=dict)   # năm lập → trung vị BM (soi đơn vị BCTC)


def apply_fee(s: pd.Series) -> pd.Series:
    s = s.copy()
    if len(s):
        s.iloc[0] = (1 + s.iloc[0]) * (1 - FEE) - 1
    return s


def walk_forward(panel: Panel, mkt: pd.Series, shares: dict, equity: dict,
                 formations=FORMATIONS, first_oos: int = FIRST_OOS) -> Result:
    rule_ret: dict = {}
    terc_by: dict = {}
    universe: dict = {}
    median_bm: dict = {}
    for t in formations:
        fv = formation_vars(t, panel, mkt, shares, equity)
        universe[t] = len(fv)
        if fv.empty:
            continue
        median_bm[t] = float(fv["BM"].median())
        terc = terciles(fv)
        terc_by[t] = terc
        rule_ret[t] = {r: bh_returns(panel, members(terc, r), t) for r in RULES}
    strat, ew, vni, picks, nmem = [], [], [], {}, {}
    mret = mkt.pct_change()
    for t in formations:
        if t < first_oos or t not in rule_ret:
            continue
        hist = [rule_ret[s] for s in range(t - WINDOW, t) if s in rule_ret]
        score = {}
        for r in RULES:
            parts = [h[r] for h in hist if len(h[r])]
            vals = pd.concat(parts) if parts else pd.Series(dtype=float)
            if len(vals) >= MIN_IS_MONTHS:
                score[r] = vals.mean()
        top = sorted(score, key=lambda r: (-score[r], rule_name(r)))[:TOP]
        picks[t] = top
        cur = [rule_ret[t][r] for r in top if len(rule_ret[t][r])]
        nmem[t] = (sum(len(members(terc_by[t], r)) for r in top) / len(top)) if top else 0
        hm = holding_months(t, panel.months)
        if not hm:
            continue
        if cur:
            strat.append(apply_fee(pd.concat(cur, axis=1).mean(axis=1).reindex(hm).fillna(0.0)))
        else:                                    # cả 7 quy tắc rỗng ⇒ cầm tiền, không giao dịch
            strat.append(pd.Series(0.0, index=hm))
        ew.append(apply_fee(bh_returns(panel, list(terc_by[t].index), t).reindex(hm)))
        vni.append(mret.reindex(hm))
    cat = lambda xs: pd.concat(xs) if xs else pd.Series(dtype=float)  # noqa: E731
    return Result(cat(strat), cat(ew), cat(vni), picks, nmem, universe, median_bm)


# ── Kiểm định ──────────────────────────────────────────────────────────────────

def rho1(x: np.ndarray) -> float:
    if len(x) < 3:
        return float("nan")
    d = x - x.mean()
    den = (d ** 2).sum()
    return float((d[1:] * d[:-1]).sum() / den) if den else 0.0


def sign_flip_p(x: np.ndarray, block: int = 1, n_random: int = N_RANDOM, seed: int = SEED) -> float:
    if len(x) == 0:
        return float("nan")
    rng = np.random.default_rng(seed)
    nb = math.ceil(len(x) / block)
    signs = rng.choice([-1.0, 1.0], size=(n_random, nb))
    full = np.repeat(signs, block, axis=1)[:, :len(x)]
    sims = (full * x).mean(axis=1)
    return float((1 + (sims >= x.mean() - 1e-15).sum()) / (1 + n_random))


@dataclass
class Test:
    n: int
    mean: float
    sd: float
    rho: float
    p: float
    p_block: "float | None"
    p_final: float


def test_diff(d: pd.Series, n_random: int = N_RANDOM) -> "Test | None":
    x = d.dropna().to_numpy(dtype=float)
    if len(x) < 6:
        return None
    rho = rho1(x)
    p = sign_flip_p(x, n_random=n_random)
    pb = sign_flip_p(x, block=BLOCK, n_random=n_random) if abs(rho) > 2 / math.sqrt(len(x)) else None
    return Test(len(x), float(x.mean()), float(x.std(ddof=1)), rho, p, pb, max(p, pb or 0.0))


# ── Bảng cân đối năm (nguồn + cache ngoài kho) ─────────────────────────────────

def parse_bs(df) -> dict:
    """{năm: {"equity": VND, "charter": VND}} từ bảng cân đối dạng dài (period/name/value)."""
    out: dict = {}
    if df is None or len(df) == 0 or not {"period", "name", "value"} <= set(df.columns):
        return out
    pick = {"Owners' equity": ("equity", 0), "Equity": ("equity", 1), "Charter capital": ("charter", 0)}
    rank: dict = {}
    for p, n, v in zip(df["period"], df["name"], df["value"]):
        key = pick.get(str(n).strip())
        y = str(p)[:4]
        if not key or not y.isdigit() or v is None or (isinstance(v, float) and math.isnan(v)):
            continue
        field_, pri = key
        if pri < rank.get((y, field_), 99):
            rank[(y, field_)] = pri
            out.setdefault(y, {})[field_] = float(v)
    return out


def _fetch_bs(sym: str) -> dict:
    from vnstock_auth import get_vnstock
    from vnstock_ratelimit import call_with_rate_limit_retry
    df = call_with_rate_limit_retry(get_vnstock(sym).finance.balance_sheet, period="year", lang="en")
    return parse_bs(df)


def load_bs(syms: list[str], cache_path: Path, fetch=_fetch_bs, allow_fetch: bool = True,
            log=lambda s: print(s, file=sys.stderr)) -> "tuple[dict, list[str]]":
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    errors = []
    todo = [s for s in syms if not _has_equity(cache.get(s))]
    streak = 0
    if allow_fetch:
        for k, s in enumerate(todo, 1):
            try:
                got = fetch(s)
            except Exception as e:           # lỗi không ghi cache ⇒ lượt sau thử lại
                errors.append(f"{s}: {type(e).__name__}")
                got = None
            if got is not None and _has_equity(got):
                cache[s], streak = got, 0
            elif got is not None:            # rỗng KHÔNG ghi cache (nguồn câm 21/11 trả rỗng hàng loạt)
                errors.append(f"{s}: rỗng")
                streak += 1
            if streak >= SILENT_STREAK:
                try:
                    alive = _has_equity(fetch(CANARY))
                except Exception:
                    alive = False
                if not alive:
                    errors.append(f"nguồn câm (mã đối chứng {CANARY} rỗng) — dừng tải ở mã {k}/{len(todo)}")
                    _save_cache(cache, cache_path)
                    break
                streak = 0
            if k % 25 == 0 or k == len(todo):
                _save_cache(cache, cache_path)
                log(f"[T2] BCTC {k}/{len(todo)} (lỗi {len(errors)})")
    equity = {s: {int(y): d["equity"] for y, d in (cache.get(s) or {}).items() if "equity" in d}
              for s in syms}
    charter = {s: {int(y): d["charter"] for y, d in (cache.get(s) or {}).items() if "charter" in d}
               for s in syms}
    return ({"equity": equity, "charter": charter,
             "missing": [s for s in syms if not _has_equity(cache.get(s))]}, errors)


def split_missing(missing: list[str], daily: dict, data_end: date) -> "tuple[list[str], list[str]]":
    """(đã ngừng giao dịch, còn giao dịch) — theo bar cuối trong kho so với phiên cuối của kho."""
    stale, active = [], []
    for s in missing:
        df = daily.get(s)
        last = df["time"].iloc[-1] if df is not None and len(df) else None
        (stale if last is None or (data_end - last).days > STALE_DAYS else active).append(s)
    return stale, active


def _has_equity(d) -> bool:
    return isinstance(d, dict) and any(isinstance(v, dict) and "equity" in v for v in d.values())


def _save_cache(cache: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def size_agreement(t: int, panel: Panel, mkt, shares: dict, equity: dict, charter: dict) -> "float | None":
    """Tỉ lệ mã cùng tercile SIZE khi dùng số CP hiện tại vs vốn góp năm t−1 / 10.000."""
    fv = formation_vars(t, panel, mkt, shares, equity)
    alt = {s: (charter.get(s) or {}).get(t - 1) for s in fv.index}
    keep = [s for s in fv.index if alt.get(s)]
    if len(keep) < 9:
        return None
    a = terciles(fv.loc[keep])["SIZE"]
    b_df = fv.loc[keep].copy()
    b_df["SIZE"] = [panel.px.at[mk(t, 6), s] * 1000 * alt[s] / 10_000 for s in keep]
    b = terciles(b_df)["SIZE"]
    return float((a == b).mean())


# ── Báo cáo ────────────────────────────────────────────────────────────────────

def _pct(v) -> str:
    return "—" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v * 100:+.2f}%"


def _p(v) -> str:
    return "—" if v is None else f"{v:.4f}"


def _compound(s: pd.Series) -> float:
    return float((1 + s.dropna()).prod() - 1) if len(s.dropna()) else float("nan")


def report(res: Result, notes: list[str], n_random: int = N_RANDOM, missing_frac: float = 0.0) -> str:
    out = ["# T2 — Walk-forward chọn quy tắc: kết quả", "",
           f"Đăng ký trước: `docs/research/log.md` mục T2. Phí {FEE:.1%}/năm (tháng 7). "
           f"`n_trials` cộng dồn = {N_TRIALS}; quyết khi p × {N_TRIALS} < {ALPHA}.", "", "## Dữ liệu", ""]
    out += [f"- {n}" for n in notes]
    out += ["- Số mã trong vũ trụ mỗi lần lập: "
            + " · ".join(f"{t}: {n}" for t, n in sorted(res.universe.items())),
            "- Trung vị BM mỗi lần lập (soi đơn vị BCTC; cỡ 0,3–2 là hợp lý): "
            + " · ".join(f"{t}: {v:.2f}" for t, v in sorted(res.median_bm.items()))]
    out += ["", "## Theo năm ngoài mẫu", "",
            "| Năm lập | 7 quy tắc được chọn | Số mã TB/quy tắc | Chiến lược | EW | VNINDEX |",
            "|---|---|---|---|---|---|"]
    for t, top in sorted(res.picks.items()):
        hm = [m for m in res.strat.index if mk(t, 7) <= m <= mk(t + 1, 6)]
        out.append(f"| {t} | {', '.join(rule_name(r) for r in top)} | {res.n_members.get(t, 0):.1f} | "
                   f"{_pct(_compound(res.strat.reindex(hm)))} | {_pct(_compound(res.ew.reindex(hm)))} | "
                   f"{_pct(_compound(res.vni.reindex(hm)))} |")
    s1 = sum(any(c == ("SIZE", 1) for c in r) for top in res.picks.values() for r in top)
    tot = sum(len(top) for top in res.picks.values())
    out += ["", f"Quy tắc chứa SIZE1 (nhóm nhỏ nhất): {s1}/{tot}."]
    n = len(res.strat.dropna())
    if n:
        m0, m1 = ym(res.strat.index[0]), ym(res.strat.index[-1])
        out += ["", f"Cộng dồn {m0[1]:02d}/{m0[0]} → {m1[1]:02d}/{m1[0]} ({n} tháng): chiến lược "
                    f"{_pct(_compound(res.strat))} · EW {_pct(_compound(res.ew))} · VNINDEX {_pct(_compound(res.vni))}"]
    out += ["", "## Kiểm định (chuỗi chênh lệch tháng)", "",
            "| Giả thuyết | n | TB/tháng | SD | ρ₁ | sign-flip | khối 3 tháng | p cuối | p × n_trials |",
            "|---|---|---|---|---|---|---|---|---|"]
    tests = {"H1: chiến lược − EW > 0": test_diff(res.strat - res.ew, n_random),
             "H2: chiến lược − VNINDEX > 0": test_diff(res.strat - res.vni, n_random)}
    for name, t in tests.items():
        if t is None:
            out.append(f"| {name} | — | — | — | — | — | — | — | — |")
        else:
            out.append(f"| {name} | {t.n} | {_pct(t.mean)} | {_pct(t.sd)} | {t.rho:+.2f} | {_p(t.p)} | "
                       f"{_p(t.p_block)} | {_p(t.p_final)} | {_p(t.p_final * N_TRIALS)} |")
    ok = all(t is not None and t.p_final * N_TRIALS < ALPHA for t in tests.values())
    if missing_frac > MAX_MISSING_BS:
        out += ["", f"**H1/H2: KHÔNG ĐỦ DỮ LIỆU** — thiếu BCTC {missing_frac:.0%} số mã còn giao dịch "
                    f"(> {MAX_MISSING_BS:.0%}); chạy lại để tải tiếp (cache giữ phần đã có). Sau 2 lượt "
                    "vẫn thiếu thì T2 dừng ở đây (log.md). Bảng trên chỉ để soi lỗi, không phải kết quả."]
    elif any(t is None for t in tests.values()):
        out += ["", "**H1/H2: KHÔNG ĐỦ DỮ LIỆU** (< 6 tháng ngoài mẫu)."]
    else:
        out += ["", f"**Kết luận T2: {'ĐẠT' if ok else 'KHÔNG ĐẠT'}** (cần cả hai p × {N_TRIALS} < {ALPHA})."]
    return "\n".join(out)


# ── Chạy thật ──────────────────────────────────────────────────────────────────

def _read_daily(warehouse: Path) -> dict:
    import pyarrow.parquet as pq
    out = {}
    for d in sorted((warehouse / "prices").glob("ticker=*")):
        sym = d.name.split("=", 1)[1]
        if not (len(sym) == 3 and sym.isalpha() and sym.isupper()):
            continue
        frames = []
        for pf in sorted(d.glob("year=*/*.parquet")):
            try:
                t = pq.read_table(str(pf))
                frames.append(t.select([c for c in ("time", "close", "volume") if c in t.column_names]).to_pandas())
            except Exception:
                continue
        if not frames:
            continue
        df = pd.concat(frames, ignore_index=True)
        df["time"] = pd.to_datetime(df["time"]).dt.date
        out[sym] = df.drop_duplicates("time", keep="last").sort_values("time").reset_index(drop=True)
    return out


def _read_shares(warehouse: Path) -> dict:
    import pyarrow.parquet as pq
    out = {}
    for f in (warehouse / "companies").glob("ticker=*/overview.parquet"):
        try:
            t = pq.read_table(str(f), columns=["issue_share"]).to_pandas()
            if len(t) and pd.notna(t["issue_share"].iloc[0]):
                out[f.parent.name.split("=", 1)[1]] = float(t["issue_share"].iloc[0])
        except Exception:
            continue
    return out


def _vnindex(months: list[int], today: date, data_end: date) -> "tuple[pd.Series, str]":
    import vnstock_updater as up
    df = up._fetch_prices("VNINDEX", "2010-01-01", today.isoformat())
    df = df[pd.to_datetime(df["time"]).dt.date <= data_end]          # khớp phiên cuối của kho
    t = pd.to_datetime(df["time"])
    c = df["close"].astype(float).where(lambda x: x <= 5000, lambda x: x / 1000)
    s = pd.Series(c.to_numpy(), index=(t.dt.year * 12 + t.dt.month - 1).to_numpy()).groupby(level=0).last()
    return s.reindex(pd.Index(months)).ffill(), f"VNINDEX từ nguồn {t.iloc[0].date()} → {t.iloc[-1].date()} (bộ nhớ)"


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(description="T2: walk-forward chọn quy tắc (đăng ký ở docs/research/log.md)")
    ap.add_argument("--warehouse", default=str(_REPO / "data_warehouse"))
    ap.add_argument("--bs-cache", default=str(DEFAULT_CACHE))
    ap.add_argument("--no-fetch", action="store_true", help="chỉ dùng cache BCTC, không gọi nguồn")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    wh, today = Path(a.warehouse), date.today()
    if not (wh / "prices").exists():
        print(f"[T2] ❌ không thấy {wh / 'prices'}")
        return 2
    print("[T2] đọc giá + dựng bảng tháng…", file=sys.stderr)
    daily = _read_daily(wh)
    data_end = max((df["time"].iloc[-1] for df in daily.values() if len(df)), default=today)
    last = min(last_complete_month(today), data_last_month(data_end))
    months = month_grid(mk(2010, 1), last)
    panel = build_panel(daily, months)
    shares = _read_shares(wh)
    try:
        mkt, vnote = _vnindex(months, today, data_end)
    except Exception as e:
        print(f"[T2] ❌ không lấy được VNINDEX từ nguồn: {type(e).__name__}: {e}")
        return 2
    need = sorted({s for y in FORMATIONS for s, g in panel.gtgd.get(y, {}).items()
                   if g >= LIQ_MIN_VND and s in shares})
    print(f"[T2] cần BCTC năm của {len(need)} mã (cache {a.bs_cache})…", file=sys.stderr)
    bs, errors = load_bs(need, Path(a.bs_cache), allow_fetch=not a.no_fetch)
    notes = [vnote, f"Giá: {len(panel.px.columns)} mã; số CP hiện tại: {len(shares)} mã",
             f"BCTC năm: cần {len(need)} mã, thiếu {len(bs['missing'])}"
             + (f" (lỗi nguồn: {', '.join(errors[:10])}{' …' if len(errors) > 10 else ''})" if errors else "")]
    agree = size_agreement(max(FORMATIONS), panel, mkt, shares, bs["equity"], bs["charter"])
    notes.append("Trùng tercile SIZE 6/2026 (số CP hiện tại vs vốn góp 2025/10.000): "
                 + ("—" if agree is None else f"{agree:.0%}"))
    notes.append(f"Phiên cuối trong kho {data_end} ⇒ tháng trọn cuối cùng {ym(last)[1]:02d}/{ym(last)[0]}")
    stale, active = split_missing(bs["missing"], daily, data_end)
    notes.append(f"Thiếu BCTC — mã đã ngừng giao dịch ({len(stale)}, bị loại, ghi nhận thiên lệch): "
                 f"{', '.join(stale) or 'không có'}")
    notes.append(f"Thiếu BCTC — mã còn giao dịch ({len(active)}): {', '.join(active) or 'không có'}")
    n_active = sum(1 for s in need if s not in stale)
    res = walk_forward(panel, mkt, shares, bs["equity"])
    text = report(res, notes, missing_frac=len(active) / n_active if n_active else 0.0)
    print(text)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
        print(f"[T2] đã ghi {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
