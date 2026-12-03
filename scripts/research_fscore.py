"""T3 (NGHIÊN CỨU) — F-score Piotroski trong nhóm giá trị, chiều mua.

Bài gốc: W3189041952 (Ho, Nguyen, Tran & Vo 2022, IJoEM). ĐĂNG KÝ TRƯỚC ở `docs/research/log.md`
mục "T3 — F-score trong nhóm giá trị: ĐĂNG KÝ" — mọi hằng số dưới đây lấy từ đó; đổi gì thì mở
mục mới + cộng `n_trials`, KHÔNG sửa tại chỗ sau khi đã xem kết quả.

CHỈ ĐỌC kho. Ba BCTC năm lấy từ nguồn, chỉ giữ dòng cần dùng trong cache NGOÀI kho
(`~/vnstock_research/fscore_cache.json`) ⇒ 🖥️ DESKTOP, tránh lúc pipeline đang chạy.

    python scripts/research_fscore.py --out fscore.md
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

_REPO = Path(__file__).resolve().parent.parent
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))


def _load(name: str):
    """scripts/ không phải package ⇒ nạp module anh em theo đường dẫn (dùng lại code đã review của T2)."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


wf = _load("research_walk_forward")
mk, ym = wf.mk, wf.ym

FORMATIONS = range(2017, 2027)        # lập cuối tháng 5 năm Y, dùng BCTC năm Y−1
FIRST_OOS = 2021
FORM_MONTH = 5
LIQ_MIN_VND = 1e9
LIQ_WIN = 20
VALUE_Q = 0.7                         # nhóm giá trị = BM ≥ phân vị 70 %
HIGH_F, LOW_F = 7, 2
MIN_MEMBERS = 3
FEE = 0.004
N_RANDOM = 20_000
N_TRIALS = 6                          # cộng dồn toàn nhật ký (T1: 2, T2: 2, T3: 2)
ALPHA = 0.1
MAX_MISSING = 0.05
SILENT_STREAK = 20
CANARY = "VCB"
DEFAULT_CACHE = Path.home() / "vnstock_research" / "fscore_cache.json"
FINANCIAL = frozenset({"Ngân hàng", "Bảo hiểm", "Chứng khoán & Đầu tư tài chính"})

# khoá → (BCTC, tên dòng theo thứ tự ưu tiên)
LINES = {
    "ni": ("income_statement", ("Net profit after tax",)),
    "rev": ("income_statement", ("Net revenue",)),
    "gp": ("income_statement", ("Gross profit",)),
    "cfo": ("cash_flow", ("Net cash flows from operating activities",)),
    "issue": ("cash_flow", ("Proceeds from issuance of shares",)),
    "ta": ("balance_sheet", ("Total assets",)),
    "ca": ("balance_sheet", ("Short term assets",)),
    "cl": ("balance_sheet", ("Short term liabilities",)),
    "ltd": ("balance_sheet", ("Long term borrowings",)),
    "eq": ("balance_sheet", ("Owners' equity", "Equity")),
}
STATEMENTS = ("income_statement", "cash_flow", "balance_sheet")
ZERO_IF_MISSING = ("ltd", "issue")


# ── BCTC ───────────────────────────────────────────────────────────────────────

def _num(v) -> "float | None":
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def parse_statements(dfs: dict) -> dict:
    """{năm(str): {khoá: VND}} từ ba BCTC dạng dài (period/name/value)."""
    out: dict = {}
    rank: dict = {}
    for key, (stmt, names) in LINES.items():
        df = dfs.get(stmt)
        if df is None or len(df) == 0 or not {"period", "name", "value"} <= set(df.columns):
            continue
        pri = {n: i for i, n in enumerate(names)}
        for p, n, v in zip(df["period"], df["name"], df["value"]):
            i = pri.get(str(n).strip())
            y = str(p)[:4]
            f = _num(v)
            if i is None or not y.isdigit() or f is None:
                continue
            if i < rank.get((y, key), 99):
                rank[(y, key)] = i
                out.setdefault(y, {})[key] = f
    return out


def _fetch_statements(sym: str) -> "dict | None":
    """Ba BCTC năm; None nếu có BCTC rỗng (KHÔNG ghi cache ⇒ lượt sau thử lại)."""
    from vnstock_auth import get_vnstock
    from vnstock_ratelimit import call_with_rate_limit_retry
    fin = get_vnstock(sym).finance
    dfs = {}
    for stmt in STATEMENTS:
        df = call_with_rate_limit_retry(getattr(fin, stmt), period="year", lang="en")
        if df is None or len(df) == 0:
            return None
        dfs[stmt] = df
    return parse_statements(dfs)


def _matched(d) -> bool:
    """BCTC đã tải có khớp ít nhất một dòng cần dùng ở một năm nào đó."""
    return isinstance(d, dict) and any(isinstance(v, dict) and set(v) & set(LINES) for v in d.values())


def unmatched(syms: list[str], stm: dict) -> list[str]:
    """Mã tải được BCTC (không rỗng) nhưng không khớp dòng nào — vd mẫu biểu ngân hàng."""
    return [s for s in syms if s in stm and not _matched(stm[s])]


def load_statements(syms: list[str], cache_path: Path, fetch=_fetch_statements, allow_fetch: bool = True,
                    log=lambda s: print(s, file=sys.stderr)) -> "tuple[dict, list[str], list[str]]":
    """(BCTC theo mã, mã thiếu, lỗi). Cùng kỷ luật cache với T2: rỗng/lỗi không ghi, nguồn câm thì dừng.

    "Đã tải" = cả ba BCTC KHÔNG rỗng (`fetch` trả dict, kể cả dict không khớp dòng nào — vd mẫu biểu
    ngân hàng): mã đó vào cache và nếu thiếu dòng thì rơi vào nhóm "không tính được F", KHÔNG bị
    tính là thiếu BCTC. Mã đối chứng chỉ cần không rỗng (VCB dùng mẫu biểu ngân hàng)."""
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    errors: list[str] = []
    todo = [s for s in syms if not _matched(cache.get(s))]       # mã không khớp dòng: lượt nào cũng hỏi lại
    streak = 0
    if allow_fetch:
        for k, s in enumerate(todo, 1):
            try:
                got = fetch(s)
            except Exception as e:
                errors.append(f"{s}: {type(e).__name__}")
                got = False
            if isinstance(got, dict):
                cache[s], streak = got, 0
            elif got is not False:
                errors.append(f"{s}: rỗng")
                streak += 1
            if streak >= SILENT_STREAK:
                try:
                    alive = isinstance(fetch(CANARY), dict)
                except Exception:
                    alive = False
                if not alive:
                    errors.append(f"nguồn câm (mã đối chứng {CANARY} rỗng) — dừng tải ở mã {k}/{len(todo)}")
                    wf._save_cache(cache, cache_path)
                    break
                streak = 0
            if k % 25 == 0 or k == len(todo):
                wf._save_cache(cache, cache_path)
                log(f"[T3] BCTC {k}/{len(todo)} (lỗi {len(errors)})")
    data = {s: cache[s] for s in syms if isinstance(cache.get(s), dict)}
    return data, [s for s in syms if s not in data], errors


def fscore(d: dict, t: int) -> "int | None":
    """F-score năm tài chính t (cần t, t−1, t−2); None nếu không tính được (log.md mục F-score)."""
    a, b, c = d.get(str(t)), d.get(str(t - 1)), d.get(str(t - 2))
    if not (a and b and c):
        return None
    need = {"a": (a, ("ni", "cfo", "ta", "ca", "cl", "rev", "gp")),
            "b": (b, ("ni", "ta", "ca", "cl", "rev", "gp")), "c": (c, ("ta",))}
    for x, keys in need.values():
        if any(x.get(k) is None for k in keys):
            return None
    if min(a["ta"], b["ta"], c["ta"]) <= 0 or min(a["cl"], b["cl"]) <= 0 or min(a["rev"], b["rev"]) <= 0:
        return None
    z = {k: (a.get(k) or 0.0, b.get(k) or 0.0) for k in ZERO_IF_MISSING}
    roa, roa0 = a["ni"] / b["ta"], b["ni"] / c["ta"]
    lev = z["ltd"][0] / ((a["ta"] + b["ta"]) / 2)
    lev0 = z["ltd"][1] / ((b["ta"] + c["ta"]) / 2)
    signals = (
        roa > 0,
        a["cfo"] / b["ta"] > 0,
        roa > roa0,
        a["cfo"] > a["ni"],
        lev < lev0,
        a["ca"] / a["cl"] > b["ca"] / b["cl"],
        z["issue"][0] <= 0,
        a["gp"] / a["rev"] > b["gp"] / b["rev"],
        a["rev"] / b["ta"] > b["rev"] / c["ta"],
    )
    return int(sum(signals))


# ── Giá ────────────────────────────────────────────────────────────────────────

def may_gtgd(df, year: int) -> "float | None":
    """GTGD TB20 (VND) tại phiên cuối tháng 5/year; None nếu tháng 5 không có bar. Bỏ phiên thiếu KL."""
    if df is None or df.empty:
        return None
    sub = df[df["time"] < date(year, FORM_MONTH + 1, 1)]
    if sub.empty or sub["time"].iloc[-1] < date(year, FORM_MONTH, 1):
        return None
    if "volume" not in sub.columns:
        return 0.0
    tail = sub.tail(LIQ_WIN)
    v = (tail["close"] * 1000 * tail["volume"]).dropna()
    return float(v.mean()) if len(v) else 0.0


def holding_months(y: int, months: list[int]) -> list[int]:
    keep = set(months)
    return [m for m in range(mk(y, FORM_MONTH + 1), mk(y + 1, FORM_MONTH) + 1) if m in keep]


def bh_returns(px: pd.DataFrame, syms: list[str], y: int) -> pd.Series:
    """EW mua cuối 5/y, giữ nguyên tới 5/y+1 (rỗng nếu < MIN_MEMBERS mã)."""
    hm = holding_months(y, list(px.index))
    if len(syms) < MIN_MEMBERS or not hm:
        return pd.Series(dtype=float)
    base = px.loc[mk(y, FORM_MONTH), syms]
    rel = px.loc[hm, syms].divide(base, axis=1)
    v = pd.concat([pd.Series([1.0], index=[mk(y, FORM_MONTH)]), rel.mean(axis=1)])
    return (v / v.shift(1) - 1).iloc[1:]


# ── Lập danh mục ───────────────────────────────────────────────────────────────

def formation(y: int, px: pd.DataFrame, gtgd: dict, shares: dict, stm: dict, industry: dict) -> pd.DataFrame:
    """Vũ trụ lần lập y: cột BM, F (NaN nếu không tính được). Chỉ dùng BCTC ≤ năm y−1, giá ≤ 5/y."""
    t = y - 1
    rows = {}
    no_eq = 0
    for s, g in gtgd.get(y, {}).items():
        if industry.get(s) in FINANCIAL or not (g >= LIQ_MIN_VND) or not shares.get(s, 0) > 0:
            continue
        d = stm.get(s)
        if d is None:                     # thiếu BCTC: đếm ở cửa 5 % (main), không ở đây
            continue
        eq = (d.get(str(t)) or {}).get("eq")
        if eq is None or eq <= 0:         # có BCTC mà thiếu/âm vốn CSH năm y−1 ⇒ loại, có đếm
            no_eq += 1
            continue
        if s not in px.columns:
            continue
        p_dec, p_may = px.at[mk(t, 12), s], px.at[mk(y, FORM_MONTH), s]
        if not (p_dec > 0 and p_may > 0):
            continue
        f = fscore(d, t)
        rows[s] = {"BM": eq / (p_dec * 1000 * shares[s]), "F": np.nan if f is None else f}
    out = pd.DataFrame(rows).T if rows else pd.DataFrame(columns=["BM", "F"])
    out.attrs["no_eq"] = no_eq
    return out


@dataclass
class Result:
    high: pd.Series                 # lợi suất tháng High-F (sau phí)
    value: pd.Series                # toàn nhóm giá trị (sau phí)
    low: pd.Series                  # Low-F (sau phí, chỉ mô tả)
    vni: pd.Series
    stats: dict = field(default_factory=dict)       # năm lập → số đếm
    med_adj: dict = field(default_factory=dict)     # năm lập → trung vị (mã High-F 12 tháng − VNINDEX)


def run(px: pd.DataFrame, mkt: pd.Series, gtgd: dict, shares: dict, stm: dict, industry: dict) -> Result:
    hi, va, lo = [], [], []
    stats, med = {}, {}
    vret = mkt / mkt.shift(1) - 1
    for y in FORMATIONS:
        if mk(y, FORM_MONTH) not in px.index:
            continue
        u = formation(y, px, gtgd, shares, stm, industry)
        ok = u.dropna(subset=["F"]) if len(u) else u
        if len(ok) < MIN_MEMBERS:
            continue
        cut = ok["BM"].quantile(VALUE_Q)
        val = ok[ok["BM"] >= cut]
        h = sorted(val.index[val["F"] >= HIGH_F])
        low = sorted(val.index[val["F"] <= LOW_F])
        rv = bh_returns(px, sorted(val.index), y)
        if rv.empty:
            continue
        rh = bh_returns(px, h, y)
        rh = wf.apply_fee(rh) if len(rh) else pd.Series(0.0, index=rv.index)     # < 3 mã ⇒ cầm tiền
        rl = bh_returns(px, low, y)
        hi.append(rh)
        va.append(wf.apply_fee(rv))
        lo.append(wf.apply_fee(rl) if len(rl) else pd.Series(np.nan, index=rv.index))
        stats[y] = {"universe": len(u), "no_f": int(u["F"].isna().sum()), "no_eq": u.attrs.get("no_eq", 0),
                    "value": len(val),
                    "high": len(h), "low": len(low), "median_bm": float(ok["BM"].median()),
                    "mean_f_value": float(val["F"].mean())}
        hm = holding_months(y, list(px.index))
        if len(hm) == 12 and len(h) >= MIN_MEMBERS:
            stock = px.loc[hm[-1], h] / px.loc[mk(y, FORM_MONTH), h] - 1
            idx = float((1 + vret.reindex(hm)).prod() - 1)
            med[y] = float((stock - idx).median())
    cat = lambda xs: pd.concat(xs).sort_index() if xs else pd.Series(dtype=float)  # noqa: E731
    high, value, low = cat(hi), cat(va), cat(lo)
    return Result(high, value, low, vret.reindex(value.index), stats, med)


# ── Báo cáo ────────────────────────────────────────────────────────────────────

def _year_of(m: int) -> int:
    y, mo = ym(m)
    return y if mo > FORM_MONTH else y - 1


def report(res: Result, notes: list[str], n_random: int = N_RANDOM, missing_frac: float = 0.0) -> str:
    pct, p4, comp = wf._pct, wf._p, wf._compound
    out = ["# T3 — F-score trong nhóm giá trị: kết quả", "",
           f"Đăng ký trước: `docs/research/log.md` mục T3. Lập cuối tháng {FORM_MONTH}, giữ 12 tháng, phí "
           f"{FEE:.1%}/năm. `n_trials` cộng dồn = {N_TRIALS}; quyết khi p × {N_TRIALS} < {ALPHA}.", "",
           "## Dữ liệu", ""]
    out += [f"- {n}" for n in notes]
    out += ["", "## Theo năm lập", "",
            "| Năm lập | Vũ trụ | không tính được F | thiếu/âm vốn CSH Y−1 (bị loại) | Giá trị | High-F | Low-F | Trung vị BM | TB F (giá trị) "
            "| High-F | Toàn giá trị | Low-F | VNINDEX | Trung vị mã High-F − VNINDEX |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for y, st in sorted(res.stats.items()):
        ms = [m for m in res.value.index if _year_of(m) == y]
        tag = " (ngoài mẫu)" if y >= FIRST_OOS else ""
        out.append(f"| {y}{tag} | {st['universe']} | {st['no_f']} | {st.get('no_eq', 0)} | {st['value']} | {st['high']} | {st['low']} | "
                   f"{st['median_bm']:.2f} | {st['mean_f_value']:.1f} | {pct(comp(res.high.reindex(ms)))} | "
                   f"{pct(comp(res.value.reindex(ms)))} | {pct(comp(res.low.reindex(ms)))} | "
                   f"{pct(comp(res.vni.reindex(ms)))} | {pct(res.med_adj.get(y))} |")
    oos = [m for m in res.value.index if _year_of(m) >= FIRST_OOS]
    ins = [m for m in res.value.index if _year_of(m) < FIRST_OOS]
    for label, ms in (("Mô tả, lập 2017–2020 (thiên lệch người sống sót)", ins), ("Ngoài mẫu", oos)):
        if ms:
            a, b = ym(ms[0]), ym(ms[-1])
            out += ["", f"{label}, {a[1]:02d}/{a[0]} → {b[1]:02d}/{b[0]} ({len(ms)} tháng), cộng dồn: High-F "
                        f"{pct(comp(res.high.reindex(ms)))} · toàn giá trị {pct(comp(res.value.reindex(ms)))} · "
                        f"Low-F {pct(comp(res.low.reindex(ms)))} · VNINDEX {pct(comp(res.vni.reindex(ms)))}"]
    out += ["", "## Kiểm định ngoài mẫu (chuỗi chênh lệch tháng)", "",
            "| Giả thuyết | n | TB/tháng | SD | ρ₁ | sign-flip | khối 3 tháng | p cuối | p × n_trials |",
            "|---|---|---|---|---|---|---|---|---|"]
    h = res.high.reindex(oos)
    tests = {"H1: High-F − toàn giá trị > 0": wf.test_diff(h - res.value.reindex(oos), n_random),
             "H2: High-F − VNINDEX > 0": wf.test_diff(h - res.vni.reindex(oos), n_random)}
    for name, t in tests.items():
        if t is None:
            out.append(f"| {name} | — | — | — | — | — | — | — | — |")
        else:
            out.append(f"| {name} | {t.n} | {pct(t.mean)} | {pct(t.sd)} | {t.rho:+.2f} | {p4(t.p)} | "
                       f"{p4(t.p_block)} | {p4(t.p_final)} | {p4(t.p_final * N_TRIALS)} |")
    ok = all(t is not None and t.p_final * N_TRIALS < ALPHA for t in tests.values())
    if missing_frac > MAX_MISSING:
        out += ["", f"**H1/H2: KHÔNG ĐỦ DỮ LIỆU** — thiếu BCTC {missing_frac:.0%} số mã còn giao dịch "
                    f"(> {MAX_MISSING:.0%}); chạy lại để tải tiếp (cache giữ phần đã có). Sau 2 lượt vẫn thiếu "
                    "thì T3 dừng ở đây (log.md). Bảng trên chỉ để soi lỗi, không phải kết quả."]
    elif any(t is None for t in tests.values()):
        out += ["", "**H1/H2: KHÔNG ĐỦ DỮ LIỆU** (< 6 tháng ngoài mẫu)."]
    else:
        out += ["", f"**Kết luận T3: {'ĐẠT' if ok else 'KHÔNG ĐẠT'}** (cần cả hai p × {N_TRIALS} < {ALPHA})."]
    return "\n".join(out)


# ── Chạy thật ──────────────────────────────────────────────────────────────────

def candidates(daily: dict, shares: dict, industry: dict) -> "tuple[dict, list[str]]":
    """(GTGD tháng 5 theo năm, mã cần BCTC = phi tài chính từng ≥ 1 tỷ ở một cuối tháng 5)."""
    gtgd: dict = {}
    need = set()
    for s, df in daily.items():
        for y in FORMATIONS:
            g = may_gtgd(df, y)
            if g is None:
                continue
            gtgd.setdefault(y, {})[s] = g
            if g >= LIQ_MIN_VND and industry.get(s) not in FINANCIAL and shares.get(s, 0) > 0:
                need.add(s)
    return gtgd, sorted(need)


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(description="T3: F-score trong nhóm giá trị (đăng ký ở docs/research/log.md)")
    ap.add_argument("--warehouse", default=str(_REPO / "data_warehouse"))
    ap.add_argument("--cache", default=str(DEFAULT_CACHE))
    ap.add_argument("--no-fetch", action="store_true", help="chỉ dùng cache BCTC, không gọi nguồn")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    wh, today = Path(a.warehouse), date.today()
    if not (wh / "prices").exists():
        print(f"[T3] ❌ không thấy {wh / 'prices'}")
        return 2
    inv = _load("research_fscore_inventory")
    industry = inv.load_industry(wh)
    if not industry:
        print("[T3] ❌ không đọc được _meta/industry_classification.parquet — không loại được mã tài chính")
        return 2
    print("[T3] đọc giá…", file=sys.stderr)
    daily = wf._read_daily(wh)
    shares = wf._read_shares(wh)
    data_end = max((df["time"].iloc[-1] for df in daily.values() if len(df)), default=None)
    if data_end is None:
        print("[T3] ❌ kho không có giá")
        return 2
    last = min(wf.data_last_month(data_end), wf.last_complete_month(today))
    months = list(range(mk(min(FORMATIONS) - 1, 1), last + 1))
    px = wf.build_panel(daily, months).px
    try:
        mkt, vnote = wf._vnindex(months, today, data_end)
    except Exception as e:
        print(f"[T3] ❌ không lấy được VNINDEX từ nguồn: {type(e).__name__}: {e}")
        return 2
    gtgd, need = candidates(daily, shares, industry)
    print(f"[T3] cần BCTC năm của {len(need)} mã (cache {a.cache})…", file=sys.stderr)
    stm, missing, errors = load_statements(need, Path(a.cache), allow_fetch=not a.no_fetch)
    stale, active = wf.split_missing(missing, daily, data_end)
    n_active = sum(1 for s in need if s not in stale)
    unm = unmatched(need, stm)
    unm_stale, _ = wf.split_missing([s for s in unm if s in industry], daily, data_end)
    unm_gate = [s for s in unm if s in industry and s not in unm_stale]   # phi tài chính đã phân ngành, còn GD
    notes = [vnote, f"Giá: {len(daily)} mã; số CP hiện tại: {len(shares)} mã; phân ngành: {len(industry)} mã",
             f"Phiên cuối trong kho {data_end} ⇒ tháng trọn cuối cùng {ym(last)[1]:02d}/{ym(last)[0]}",
             f"BCTC năm: cần {len(need)} mã, thiếu {len(missing)}"
             + (f" (lỗi nguồn: {', '.join(errors[:15])}{' …' if len(errors) > 15 else ''})" if errors else ""),
             f"Thiếu BCTC — mã đã ngừng giao dịch ({len(stale)}, bị loại): {', '.join(stale) or 'không có'}",
             f"Thiếu BCTC — mã còn giao dịch ({len(active)}): {', '.join(active) or 'không có'}",
             f"BCTC tải được nhưng không khớp dòng nào ({len(unm)}; {len(unm_gate)} mã đã phân ngành phi tài "
             f"chính còn giao dịch tính vào cửa thiếu): {', '.join(unm) or 'không có'}"]
    res = run(px, mkt, gtgd, shares, stm, industry)
    text = report(res, notes, missing_frac=(len(active) + len(unm_gate)) / n_active if n_active else 0.0)
    print(text)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
        print(f"[T3] đã ghi {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
