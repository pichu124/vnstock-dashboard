"""T3 (nghiên cứu) — `scripts/research_fscore.py` trên dữ liệu giả: F-score từng tín hiệu, lập
danh mục không nhìn trước, alpha cài sẵn thì bắt được, không có alpha thì không ĐẠT, cache BCTC
theo kỷ luật đăng ký (docs/research/log.md mục T3). Không gọi nguồn.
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
def fs():
    spec = importlib.util.spec_from_file_location("research_fscore", _REPO / "scripts" / "research_fscore.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    yield mod
    sys.modules.pop(spec.name, None)


def _good(k: int, eq: float) -> dict:
    """Năm k (=năm − 2010) của công ty cải thiện mọi mặt mỗi năm ⇒ F = 9."""
    ta = 100 * 1.01 ** k
    rev = 100 * 1.02 ** k
    return {"ta": ta, "rev": rev, "gp": rev * (0.2 + 0.001 * k), "ni": 100 * 1.01 ** (k - 1) * (0.05 + 0.001 * k),
            "cfo": 100 * 1.01 ** (k - 1) * (0.05 + 0.001 * k) * 1.5, "ltd": 0.3 * 0.95 ** k * ta,
            "ca": 50 * 1.03 ** k, "cl": 40 * 1.01 ** k, "issue": 0.0, "eq": eq}


def _bad(k: int, eq: float) -> dict:
    """Xấu đi mọi mặt + phát hành thu tiền ⇒ F = 0."""
    ta = 100 * 1.01 ** k
    rev = 100 * 0.98 ** k
    ni = -100 * 1.01 ** (k - 1) * (0.01 + 0.001 * k)
    return {"ta": ta, "rev": rev, "gp": rev * (0.3 - 0.005 * k), "ni": ni, "cfo": ni * 2,
            "ltd": 0.1 * 1.05 ** k * ta, "ca": 50 * 0.98 ** k, "cl": 40 * 1.02 ** k, "issue": 10.0, "eq": eq}


def _stm(kind, eq: float) -> dict:
    return {str(y): kind(y - 2010, eq) for y in range(2010, 2026)}


def _world(fs, alpha: float = 0.0, seed: int = 7, n: int = 30):
    """30 mã phi tài chính: i < 12 vốn CSH cao (top 30 % BM = i 0..8), i chẵn là công ty tốt (F 9).
    Thêm 1 ngân hàng tốt (phải bị loại) và 1 mã kém thanh khoản tốt (phải bị loại)."""
    rng = np.random.default_rng(seed)
    months = list(range(fs.mk(2016, 1), fs.mk(2026, 11) + 1))
    syms = [f"S{i:02d}" for i in range(n)] + ["BNK", "ILQ"]
    good = {s for i, s in enumerate(syms[:n]) if i % 2 == 0} | {"BNK", "ILQ"}
    rets = pd.DataFrame(rng.normal(0, 0.05, (len(months), len(syms))), index=months, columns=syms)
    for s in good:
        rets[s] += alpha
    px = 10 * (1 + rets).cumprod()
    mkt = pd.Series(1000 * (1 + rng.normal(0, 0.03, len(months))).cumprod(), index=months)
    shares = {s: 1e6 for s in syms}
    stm = {}
    for i, s in enumerate(syms[:n]):
        eq = (5000.0 - 10 * i) * 1e7 if i < 12 else 100.0 * 1e7
        stm[s] = _stm(_good if s in good else _bad, eq)
    stm["BNK"] = _stm(_good, 1e12)
    stm["ILQ"] = _stm(_good, 1e12)
    for s in syms:                                  # vốn CSH theo giá tháng 12 ⇒ BM (và nhóm giá trị) không trôi
        for y in range(2016, 2026):
            stm[s][str(y)]["eq"] *= px.at[fs.mk(y, 12), s] / 10
    gtgd = {y: {s: (0.5e9 if s == "ILQ" else 2e9) for s in syms} for y in fs.FORMATIONS}
    industry = {s: "Thép & Kim loại" for s in syms}
    industry["BNK"] = "Ngân hàng"
    return px, mkt, gtgd, shares, stm, industry


# ── F-score ────────────────────────────────────────────────────────────────────

def test_fscore_extremes_and_missing(fs):
    assert fs.fscore(_stm(_good, 1.0), 2020) == 9
    assert fs.fscore(_stm(_bad, 1.0), 2020) == 0
    d = _stm(_good, 1.0)
    del d["2018"]                                   # cần t, t−1, t−2
    assert fs.fscore(d, 2020) is None
    d = _stm(_good, 1.0)
    d["2020"].pop("cfo")
    assert fs.fscore(d, 2020) is None
    d = _stm(_good, 1.0)
    d["2019"]["rev"] = 0.0                          # doanh thu ≤ 0 ⇒ không tính được
    assert fs.fscore(d, 2020) is None


def test_fscore_single_signals(fs):
    d = _stm(_good, 1.0)
    d["2020"]["issue"] = 5.0                        # phát hành thu tiền ⇒ mất EQ_OFFER
    assert fs.fscore(d, 2020) == 8
    d = _stm(_good, 1.0)
    for y in ("2018", "2019", "2020"):
        d[y].pop("ltd")                             # không nợ vay dài hạn cả hai năm ⇒ ΔLEVER = 0 (dấu < chặt)
        d[y].pop("issue")                           # thiếu dòng phát hành ⇒ coi là 0 ⇒ vẫn được điểm
    assert fs.fscore(d, 2020) == 8
    d = _stm(_good, 1.0)
    d["2020"]["cfo"] = d["2020"]["ni"] * 0.5        # CFO < NI ⇒ mất ACCRUAL, CFO vẫn > 0
    assert fs.fscore(d, 2020) == 8


def test_parse_statements_prefers_owners_equity(fs):
    def long(rows):
        return pd.DataFrame(rows, columns=["period", "name", "value"])
    dfs = {"balance_sheet": long([("2024", "Equity", 9.0), ("2024", "Owners' equity", 7.0),
                                  ("2024", "Total assets", 20.0), ("2023", "Equity", 5.0),
                                  ("2024", "Short term assets", float("nan"))]),
           "income_statement": long([("2024", "Net profit after tax", 1.0), ("2024", "Revenue", 99.0)]),
           "cash_flow": long([("2024", "Net cash flows from operating activities", 2.0)])}
    out = fs.parse_statements(dfs)
    assert out["2024"] == {"eq": 7.0, "ta": 20.0, "ni": 1.0, "cfo": 2.0}
    assert out["2023"] == {"eq": 5.0}


# ── Lập danh mục ───────────────────────────────────────────────────────────────

def test_formation_universe_filters(fs):
    px, mkt, gtgd, shares, stm, industry = _world(fs)
    u = fs.formation(2022, px, gtgd, shares, stm, industry)
    assert "BNK" not in u.index and "ILQ" not in u.index
    assert len(u) == 30 and set(u["F"]) == {0.0, 9.0}
    shares["S03"] = 0
    assert "S03" not in fs.formation(2022, px, gtgd, shares, stm, industry).index


def test_formation_no_look_ahead(fs):
    px, mkt, gtgd, shares, stm, industry = _world(fs)
    before = fs.formation(2022, px, gtgd, shares, stm, industry)
    px2 = px.copy()
    px2.loc[px2.index > fs.mk(2022, 5)] *= 3.0      # giá sau 5/2022
    stm2 = json.loads(json.dumps(stm))
    for s in stm2:                                  # BCTC năm 2022 trở đi (công bố sau lần lập)
        for y in ("2022", "2023", "2024", "2025"):
            stm2[s][y] = _bad(int(y) - 2010, 1.0)
    after = fs.formation(2022, px2, gtgd, shares, stm2, industry)
    pd.testing.assert_frame_equal(before.sort_index(), after.sort_index())


def test_planted_alpha_detected(fs):
    res = fs.run(*_world(fs, alpha=0.03))
    st = res.stats[2022]
    assert (st["universe"], st["value"], st["high"], st["low"]) == (30, 9, 5, 4)
    text = fs.report(res, [], n_random=2000)
    assert "**Kết luận T3: ĐẠT**" in text
    oos = [m for m in res.value.index if m >= fs.mk(2021, 6)]
    assert oos[0] == fs.mk(2021, 6) and oos[-1] == fs.mk(2026, 11) and len(oos) == 66


def test_no_alpha_not_passed(fs):
    text = fs.report(fs.run(*_world(fs, alpha=0.0)), [], n_random=2000)
    assert "**Kết luận T3: KHÔNG ĐẠT**" in text


def test_fee_first_month_and_cash_when_few(fs):
    px, mkt, gtgd, shares, stm, industry = _world(fs)
    flat = pd.DataFrame(10.0, index=px.index, columns=px.columns)
    res = fs.run(flat, pd.Series(1000.0, index=px.index), gtgd, shares, stm, industry)
    assert res.high[fs.mk(2022, 6)] == pytest.approx(-fs.FEE)
    assert res.value[fs.mk(2022, 6)] == pytest.approx(-fs.FEE)        # chuẩn H1 cũng chịu phí
    assert res.value[fs.mk(2022, 7)] == pytest.approx(0.0)
    assert res.vni[fs.mk(2022, 6)] == pytest.approx(0.0)
    u = fs.formation(2022, flat, gtgd, shares, stm, industry)
    val = u[u["BM"] >= u["BM"].quantile(fs.VALUE_Q)]
    for s in sorted(val.index[val["F"] >= fs.HIGH_F])[2:]:     # còn 2 mã High-F ⇒ cầm tiền, không phí
        eq = {y: v["eq"] for y, v in stm[s].items()}
        stm[s] = {y: {**_bad(int(y) - 2010, 1.0), "eq": eq[y]} for y in stm[s]}
    res = fs.run(flat, pd.Series(1000.0, index=px.index), gtgd, shares, stm, industry)
    assert res.stats[2022]["high"] == 2
    assert res.high[fs.mk(2022, 6)] == 0.0


def test_missing_statements_block_verdict(fs):
    text = fs.report(fs.run(*_world(fs, alpha=0.03)), [], n_random=2000, missing_frac=0.08)
    assert "KHÔNG ĐỦ DỮ LIỆU" in text and "Kết luận T3" not in text


def test_may_gtgd(fs):
    df = pd.DataFrame({"time": [date(2024, 4, 26), date(2024, 5, 31), date(2024, 6, 3)],
                       "close": [10.0, 10.0, 10.0], "volume": [1e5, 3e5, 9e9]})
    assert fs.may_gtgd(df, 2024) == pytest.approx((1e9 + 3e9) / 2)
    assert fs.may_gtgd(df[df["time"] != date(2024, 5, 31)], 2024) is None


# ── Cache BCTC ─────────────────────────────────────────────────────────────────

def test_empty_or_error_not_cached_and_silent_source_stops(fs, tmp_path):
    cache = tmp_path / "c.json"
    good = {"2024": {"ni": 1.0, "cfo": 1.0, "ta": 5.0}}

    def fetch(s):
        if s == "ERR":
            raise RuntimeError("boom")
        return good if s in ("AAA", fs.CANARY) else None

    data, missing, errors = fs.load_statements(["AAA", "EMP", "ERR"], cache, fetch=fetch, log=lambda s: None)
    assert set(data) == {"AAA"} and missing == ["EMP", "ERR"]
    assert set(json.loads(cache.read_text(encoding="utf-8"))) == {"AAA"}
    assert any("EMP: rỗng" in e for e in errors) and any("ERR: RuntimeError" in e for e in errors)

    calls = []

    def dead(s):
        calls.append(s)
        return None

    syms = [f"Z{i:02d}" for i in range(40)]
    _, missing, errors = fs.load_statements(syms, tmp_path / "d.json", fetch=dead, log=lambda s: None)
    assert len(missing) == 40 and "nguồn câm" in errors[-1]
    assert len(calls) == fs.SILENT_STREAK + 1        # 20 mã + 1 lần hỏi mã đối chứng rồi dừng


def test_canary_with_bank_template_keeps_fetching(fs, tmp_path):
    """VCB trả BCTC mẫu ngân hàng (không khớp dòng nào ⇒ dict rỗng) vẫn là nguồn SỐNG; mã khác mẫu
    biểu vào cache (rơi vào 'không tính được F'), không bị đếm là thiếu BCTC."""
    def fetch(s):
        if s == fs.CANARY or s == "FIN":
            return {}
        if s.startswith("E"):
            return None
        return {"2024": {"ni": 1.0}}

    syms = [f"E{i:02d}" for i in range(25)] + ["FIN", "OK1"]
    data, missing, errors = fs.load_statements(syms, tmp_path / "c.json", fetch=fetch, log=lambda s: None)
    assert not any("nguồn câm" in e for e in errors)
    assert set(data) == {"FIN", "OK1"} and len(missing) == 25
    assert fs.fscore(data["FIN"], 2024) is None


def test_unmatched_statements_counted_and_refetched(fs, tmp_path):
    """Mã có BCTC không khớp dòng nào (cache {}) không được lặng lẽ biến mất: đếm ở no_eq, liệt kê
    bằng unmatched(), và lượt sau tải lại."""
    px, mkt, gtgd, shares, stm, industry = _world(fs)
    stm["S29"] = {}
    u = fs.formation(2022, px, gtgd, shares, stm, industry)
    assert "S29" not in u.index and u.attrs["no_eq"] == 1
    assert fs.run(px, mkt, gtgd, shares, stm, industry).stats[2022]["no_eq"] == 1
    assert fs.unmatched(["S28", "S29", "XXX"], stm) == ["S29"]

    calls = []

    def fetch(s):
        calls.append(s)
        return {}
    cache = tmp_path / "c.json"
    fs.load_statements(["AAA"], cache, fetch=fetch, log=lambda s: None)
    data, missing, _ = fs.load_statements(["AAA"], cache, fetch=fetch, log=lambda s: None)
    assert calls == ["AAA", "AAA"] and data == {"AAA": {}} and missing == []
