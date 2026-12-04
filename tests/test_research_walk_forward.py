"""T2 (nghiên cứu) — lõi `scripts/research_walk_forward.py` trên dữ liệu giả: 66 quy tắc,
lưới tháng, bảng giá tháng (đứng giá sau khi ngừng giao dịch), BETA Dimson, tercile, danh mục
mua-giữ EW, vũ trụ, chọn top-7 KHÔNG nhìn tương lai, phí, đọc BCTC + cache, kiểm định.
Đăng ký trước: docs/research/log.md mục T2.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def wf():
    spec = importlib.util.spec_from_file_location(
        "research_walk_forward", _REPO / "scripts" / "research_walk_forward.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    yield mod
    sys.modules.pop(spec.name, None)


def _daily(closes: dict, start=(2012, 1), volume=1_000_000):
    """{mã: [giá tháng...]} → một bar ngày 15 mỗi tháng (đủ cho lõi chạy theo tháng)."""
    out = {}
    for sym, cs in closes.items():
        y, m, rows = *start, []
        for c in cs:
            if c is not None:
                rows.append({"time": date(y, m, 15), "close": float(c), "volume": float(volume)})
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        out[sym] = pd.DataFrame(rows)
    return out


def _world(wf, n=45, alpha=0.0, seed=1, alpha_from=None, alpha_group="small"):
    """n mã, 2012-01 → 2026-11. Lợi suất = β·thị trường + nhiễu; một nhóm được +alpha mỗi tháng
    (từ tháng `alpha_from` nếu có): "small"/"big" = 1/3 số CP nhỏ/lớn nhất, "beta" = β ≥ 1,25.
    Vốn CSH bám vốn hoá cuối năm (BM ≈ 0,8 ± nhiễu) để alpha không lộ qua BM."""
    rng = np.random.default_rng(seed)
    months = wf.month_grid(wf.mk(2012, 1), wf.mk(2026, 11))
    T = len(months)
    mret = rng.normal(0.008, 0.05, T)
    mret[0] = 0
    mkt = pd.Series(1000 * np.cumprod(1 + mret), index=pd.Index(months))
    shares = {f"S{i:02d}": float(10 ** (6 + 3 * i / n)) for i in range(n)}
    syms = sorted(shares)
    cut = sorted(shares.values())[n // 3]
    top = sorted(shares.values())[-n // 3]
    closes = {}
    for i, s in enumerate(syms):
        beta = 0.5 + i % 5 * 0.25
        r = beta * mret + rng.normal(0, 0.04, T)
        grp = {"small": shares[s] < cut, "big": shares[s] >= top, "beta": beta >= 1.25}[alpha_group]
        if grp:
            mask = np.ones(T, bool) if alpha_from is None else np.array([m >= alpha_from for m in months])
            r = r + alpha * mask
        r[0] = 0
        closes["".join(ch for ch in s)] = list(20 * np.cumprod(1 + r))
    # mã 3 chữ cho giống kho
    rename = {s: "A" + chr(65 + i // 26) + chr(65 + i % 26) for i, s in enumerate(syms)}
    daily = _daily({rename[s]: c for s, c in closes.items()}, volume=10_000_000)
    shares = {rename[s]: v for s, v in shares.items()}
    panel = wf.build_panel(daily, months)
    equity = {sym: {y: 0.8 * float(rng.lognormal(0, 0.3)) * panel.px.at[wf.mk(y, 12), sym] * 1000 * v
                    for y in range(2012, 2026)} for sym, v in shares.items()}
    return panel, mkt, shares, equity


def test_rules_66(wf):
    assert len(wf.RULES) == 66 and len(set(wf.RULES)) == 66
    assert sum(len(r) == 1 for r in wf.RULES) == 12


def test_month_helpers(wf):
    assert wf.ym(wf.mk(2024, 12)) == (2024, 12)
    assert wf.last_complete_month(date(2026, 12, 3)) == wf.mk(2026, 11)
    assert wf.last_complete_month(date(2027, 1, 2)) == wf.mk(2026, 12)
    grid = wf.month_grid(wf.mk(2020, 1), wf.mk(2023, 12))
    hm = wf.holding_months(2021, grid)
    assert len(hm) == 12 and hm[0] == wf.mk(2021, 7) and hm[-1] == wf.mk(2022, 6)
    assert len(wf.holding_months(2023, grid)) == 6        # năm dở dang


def test_panel_ffill_after_delisting_and_nan_before_first(wf):
    months = wf.month_grid(wf.mk(2020, 1), wf.mk(2020, 12))
    daily = _daily({"AAA": [None, None, 10, 11, 12] + [None] * 7}, start=(2020, 1))
    p = wf.build_panel(daily, months)
    col = p.px["AAA"]
    assert np.isnan(col[wf.mk(2020, 2)]) and col[wf.mk(2020, 12)] == 12
    assert p.has_bar.at[wf.mk(2020, 5), "AAA"] and not p.has_bar.at[wf.mk(2020, 6), "AAA"]
    assert "AAA" not in p.gtgd.get(2020, {})              # không có bar tháng 6


def test_beta_dimson(wf):
    rng = np.random.default_rng(0)
    m = rng.normal(0, 0.05, 61)
    r = 1.0 * m[1:] + 0.5 * m[:-1]
    assert wf.beta_dimson(r, m[1:], m[:-1]) == pytest.approx(1.5)
    assert np.isnan(wf.beta_dimson(r[:20], m[1:21], m[:20]))


def test_terciles_balanced(wf):
    df = pd.DataFrame({v: range(9) for v in wf.VARS}, index=[f"X{i}" for i in range(9)])
    t = wf.terciles(df)
    assert t["SIZE"].value_counts().to_dict() == {1: 3, 2: 3, 3: 3}
    assert t.loc["X0", "BM"] == 1 and t.loc["X8", "MOM"] == 3


def test_bh_returns_buy_and_hold_with_freeze(wf):
    months = wf.month_grid(wf.mk(2021, 1), wf.mk(2022, 12))
    up = [10] * 6 + [10 * 2 ** (k / 12) for k in range(1, 13)] + [20] * 6     # gấp đôi trong 12 tháng
    flat = [10] * 24
    dead = [10] * 6 + [5] + [None] * 17                                         # rớt 50% rồi ngừng
    p = wf.build_panel(_daily({"AAA": up, "BBB": flat, "CCC": dead}, start=(2021, 1)), months)
    r = wf.bh_returns(p, ["AAA", "BBB", "CCC"], 2021)
    assert len(r) == 12
    assert (1 + r).prod() - 1 == pytest.approx((2 + 1 + 0.5) / 3 - 1)
    assert wf.bh_returns(p, ["AAA", "BBB"], 2021).empty                        # < 3 mã


def test_universe_filters(wf):
    panel, mkt, shares, equity = _world(wf, n=12)
    syms = sorted(shares)
    eq = {s: dict(v) for s, v in equity.items()}
    eq[syms[0]][2021] = -1.0                       # vốn CSH âm
    del eq[syms[1]][2021]                          # thiếu BCTC năm t−1
    sh = dict(shares)
    del sh[syms[2]]                                # thiếu số CP
    panel.gtgd[2022][syms[3]] = 1e9                # dưới ngưỡng thanh khoản
    fv = wf.formation_vars(2022, panel, mkt, sh, eq)
    assert set(fv.index) == set(syms[4:])
    assert (fv["SIZE"] > 0).all() and fv["BETA"].notna().all()


def test_short_history_excluded_from_beta(wf):
    panel, mkt, shares, equity = _world(wf, n=12)
    sym = sorted(shares)[5]
    cut = wf.mk(2021, 1)
    panel.px.loc[panel.px.index < cut, sym] = np.nan
    panel.has_bar.loc[panel.has_bar.index < cut, sym] = False
    assert sym not in wf.formation_vars(2022, panel, mkt, shares, equity).index


def test_planted_alpha_is_found(wf):
    """+3%/tháng cho mã β cao ⇒ quy tắc chứa BETA3 hoặc MOM3 (alpha bền = momentum) chiếm đa
    số lựa chọn và kiểm định ĐẠT."""
    panel, mkt, shares, equity = _world(wf, alpha=0.03, alpha_group="beta")
    res = wf.walk_forward(panel, mkt, shares, equity)
    assert sorted(res.picks) == [2022, 2023, 2024, 2025, 2026]
    assert all(len(top) == 7 for top in res.picks.values())
    hit = sum(any(c in (("BETA", 3), ("MOM", 3)) for c in r) for top in res.picks.values() for r in top)
    assert hit >= 30
    assert len(res.strat) == len(res.ew) == len(res.vni) == 53            # 7/2022 → 11/2026
    text = wf.report(res, [], n_random=2000)
    assert "**Kết luận T2: ĐẠT**" in text


def test_no_alpha_does_not_pass(wf):
    panel, mkt, shares, equity = _world(wf, alpha=0.0, seed=4)
    res = wf.walk_forward(panel, mkt, shares, equity)
    assert "**Kết luận T2: KHÔNG ĐẠT**" in wf.report(res, [], n_random=2000)


def test_selection_does_not_look_ahead(wf):
    """Đổi dữ liệu SAU 6/2022 (cài alpha cho nhóm lớn) ⇒ 7 quy tắc chọn cho năm 2022 KHÔNG đổi."""
    a = wf.walk_forward(*_world(wf, seed=2))
    b = wf.walk_forward(*_world(wf, seed=2, alpha=0.2, alpha_from=wf.mk(2022, 7), alpha_group="big"))
    assert a.picks[2022] == b.picks[2022]
    assert a.picks[2024] != b.picks[2024]                  # năm sau thì thấy (dữ liệu đã thành quá khứ)


def test_fee_once_per_year(wf):
    s = pd.Series([0.0] * 3, index=[1, 2, 3])
    f = wf.apply_fee(s)
    assert f.iloc[0] == pytest.approx(-wf.FEE) and (f.iloc[1:] == 0).all()


def test_parse_bs_prefers_owners_equity(wf):
    df = pd.DataFrame({
        "period": ["2023", "2023", "2023", "2024", "2024", "bad"],
        "name": ["Equity", "Owners' equity", "Charter capital", "Equity", "Charter capital", "Equity"],
        "value": [5.0, 4.0, 1.0, 7.0, float("nan"), 9.0]})
    assert wf.parse_bs(df) == {"2023": {"equity": 4.0, "charter": 1.0}, "2024": {"equity": 7.0}}
    assert wf.parse_bs(pd.DataFrame({"a": [1]})) == {}


def test_load_bs_cache_and_errors(wf, tmp_path):
    calls = []

    def fetch(sym):
        calls.append(sym)
        if sym == "BAD":
            raise RuntimeError("x")
        return {"2021": {"equity": 10.0, "charter": 2.0}}

    cache = tmp_path / "c.json"
    bs, err = wf.load_bs(["AAA", "BAD"], cache, fetch=fetch, log=lambda s: None)
    assert bs["equity"]["AAA"] == {2021: 10.0} and bs["missing"] == ["BAD"] and err == ["BAD: RuntimeError"]
    assert "BAD" not in json.loads(cache.read_text(encoding="utf-8"))
    calls.clear()
    wf.load_bs(["AAA"], cache, fetch=fetch, log=lambda s: None)
    assert calls == []                                      # đã có cache
    bs, _ = wf.load_bs(["AAA", "CCC"], cache, fetch=fetch, allow_fetch=False, log=lambda s: None)
    assert calls == [] and bs["missing"] == ["CCC"]


def test_sign_flip_and_test_diff(wf):
    x = np.full(40, 0.01)
    assert wf.sign_flip_p(x, n_random=2000) < 0.01
    assert wf.sign_flip_p(x, block=3, n_random=2000) < 0.01
    assert wf.sign_flip_p(np.array([0.01, -0.01] * 20), n_random=2000) > 0.3
    assert wf.test_diff(pd.Series([0.01] * 5)) is None
    t = wf.test_diff(pd.Series([0.01, 0.02] * 10), n_random=500)
    assert t.n == 20 and t.p_block is not None and t.p_final >= t.p      # ρ₁ âm mạnh ⇒ chạy khối


def test_size_agreement(wf):
    panel, mkt, shares, equity = _world(wf, n=30)
    charter = {s: {2025: v * 10_000} for s, v in shares.items()}       # vốn góp khớp số CP
    assert wf.size_agreement(2026, panel, mkt, shares, equity, charter) == pytest.approx(1.0)


def test_empty_balance_sheet_not_cached(wf, tmp_path):
    """Nguồn trả rỗng (không ném lỗi) ⇒ KHÔNG ghi cache, vào `missing`, lượt sau tải lại."""
    cache = tmp_path / "c.json"
    fetch = lambda s: {} if s == "BBB" else {"2021": {"equity": 1.0}}    # noqa: E731
    bs, err = wf.load_bs(["AAA", "BBB"], cache, fetch=fetch, log=lambda s: None)
    assert bs["missing"] == ["BBB"] and err == ["BBB: rỗng"]
    assert "BBB" not in json.loads(cache.read_text(encoding="utf-8"))
    calls = []
    wf.load_bs(["AAA", "BBB"], cache, fetch=lambda s: calls.append(s) or {}, log=lambda s: None)
    assert calls == ["BBB"]


def test_silent_source_stops_fetching(wf, tmp_path):
    calls = []

    def fetch(s):
        calls.append(s)
        return {}
    syms = [f"X{i:02d}" for i in range(50)]
    bs, err = wf.load_bs(syms, tmp_path / "c.json", fetch=fetch, log=lambda s: None)
    assert calls == syms[:wf.SILENT_STREAK] + [wf.CANARY]
    assert any("nguồn câm" in e for e in err) and len(bs["missing"]) == 50


def test_missing_bs_blocks_verdict(wf):
    panel, mkt, shares, equity = _world(wf, alpha=0.03, alpha_group="beta")
    res = wf.walk_forward(panel, mkt, shares, equity)
    text = wf.report(res, [], n_random=500, missing_frac=0.2)
    assert "KHÔNG ĐỦ DỮ LIỆU" in text and "Kết luận T2" not in text
    assert "Trung vị BM" in text


def test_beta_ignores_gap_months(wf):
    """Mã chỉ có bar cách tháng: không cặp tháng liền nào ⇒ 0 lợi suất hợp lệ ⇒ bị loại khỏi vũ trụ
    (code cũ gộp hai tháng thành một lợi suất và vẫn đủ 24 quan sát)."""
    panel, mkt, shares, equity = _world(wf, n=12)
    sym = sorted(shares)[5]
    odd = [m for m in panel.months if m % 2 == 1 and m < wf.mk(2022, 6)]
    panel.has_bar.loc[odd, sym] = False
    assert sym not in wf.formation_vars(2022, panel, mkt, shares, equity).index
    assert sorted(shares)[6] in wf.formation_vars(2022, panel, mkt, shares, equity).index


def test_split_missing(wf):
    daily = {"OLD": pd.DataFrame({"time": [date(2024, 1, 5)]}),
             "NEW": pd.DataFrame({"time": [date(2026, 11, 27)]})}
    assert wf.split_missing(["OLD", "NEW", "GONE"], daily, date(2026, 11, 28)) == (["OLD", "GONE"], ["NEW"])


def test_gtgd_ignores_nan_volume(wf):
    months = wf.month_grid(wf.mk(2022, 1), wf.mk(2022, 12))
    df = pd.DataFrame({"time": [date(2022, 6, d) for d in (1, 2, 3)], "close": [10.0] * 3,
                       "volume": [1e6, float("nan"), 1e6]})
    p = wf.build_panel({"AAA": df}, months)
    assert p.gtgd[2022]["AAA"] == pytest.approx(10.0 * 1000 * 1e6)


def test_fee_on_strategy_and_ew_not_vnindex(wf):
    """Thế giới đứng giá: tháng 7 chiến lược và EW = −0,4 %, VNINDEX = 0."""
    months = wf.month_grid(wf.mk(2012, 1), wf.mk(2023, 12))
    syms = ["A" + chr(65 + i // 26) + chr(65 + i % 26) for i in range(12)]
    daily = _daily({s: [10.0] * len(months) for s in syms}, volume=10_000_000)
    panel = wf.build_panel(daily, months)
    mkt = pd.Series(1000.0, index=pd.Index(months))
    shares = {s: 1e6 * (i + 1) for i, s in enumerate(syms)}
    equity = {s: {y: 1e9 for y in range(2010, 2024)} for s in syms}
    res = wf.walk_forward(panel, mkt, shares, equity, formations=range(2017, 2024))
    jul = wf.mk(2022, 7)
    assert res.strat[jul] == pytest.approx(-wf.FEE) and res.ew[jul] == pytest.approx(-wf.FEE)
    assert res.vni[jul] == 0 and res.strat[wf.mk(2022, 8)] == 0


def test_data_last_month(wf):
    assert wf.data_last_month(date(2026, 11, 28)) == wf.mk(2026, 11)
    assert wf.data_last_month(date(2026, 11, 20)) == wf.mk(2026, 10)
