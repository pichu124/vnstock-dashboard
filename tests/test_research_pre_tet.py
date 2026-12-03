"""T1 (nghiên cứu) — lõi của `scripts/research_pre_tet.py` trên chuỗi tổng hợp: chọn đúng
T−6/T−1, bỏ kỳ thiếu dữ liệu/không thấy kỳ nghỉ, mức trôi bỏ cửa sổ Tết, sign-flip chính
xác, luật quyết định, kiểm đơn vị log10, đọc CSV kiểu investing.com, báo cáo khi thiếu chuỗi.
Đăng ký trước: docs/research/log.md mục T1.
"""
from __future__ import annotations

import importlib.util
import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def pt():
    spec = importlib.util.spec_from_file_location(
        "research_pre_tet", _REPO / "scripts" / "research_pre_tet.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod            # @dataclass cần module đã đăng ký
    spec.loader.exec_module(mod)
    yield mod
    sys.modules.pop(spec.name, None)


def _sessions(start: date, end: date, closed=lambda d: False) -> list[date]:
    out, d = [], start
    while d <= end:
        if d.weekday() < 5 and not closed(d):
            out.append(d)
        d += timedelta(days=1)
    return out


def _tet_closed(pt):
    """Nghỉ từ 3 ngày trước mùng 1 tới mùng 5 — như lịch nghỉ thật."""
    def closed(d):
        tet = pt.TET.get(d.year) or pt.TET.get(d.year + 1)
        return any(t - timedelta(days=3) <= d <= t + timedelta(days=5)
                   for t in (pt.TET.get(d.year), pt.TET.get(d.year + 1)) if t) if tet else False
    return closed


def _series(pt, start, end, boost=0.0, noise=0.0, seed=1, closed=None):
    """Giá đi ngang + nhiễu; 5 phiên trước Tết mỗi phiên +boost (log)."""
    dates = _sessions(start, end, closed or _tet_closed(pt))
    pre = set()
    for tet in pt.TET.values():
        idx = [k for k, d in enumerate(dates) if d < tet]
        if idx and (tet - dates[idx[-1]]).days <= 10:
            pre.update(idx[-5:])
    rng = random.Random(seed)
    lc, closes = math.log(1000.0), []
    for k in range(len(dates)):
        if k:
            lc += (boost if k in pre else 0.0) + rng.gauss(0, noise)
        closes.append(math.exp(lc))
    return dates, closes


def test_tet_table_complete(pt):
    assert set(pt.TET) == set(range(2001, 2028))
    for y, t in pt.TET.items():
        assert t.year == y and date(y, 1, 20) <= t <= date(y, 2, 20)
    assert pt.TET[2007] == date(2007, 2, 17)      # âm lịch VN, khác Trung Quốc


def test_event_picks_last_session_before_tet_and_five_back(pt):
    dates, closes = _series(pt, date(2024, 11, 1), date(2025, 3, 31))
    ev = pt.find_event(dates, closes, 2025, pt.TET[2025])
    assert not ev.skip
    assert ev.t1 == date(2025, 1, 24)              # thứ Sáu trước kỳ nghỉ (nghỉ từ 26/01)
    k = dates.index(ev.t1)
    assert ev.t6 == dates[k - 5]
    assert ev.r == pytest.approx(closes[k] / closes[k - 5] - 1)
    assert ev.n == pytest.approx(ev.r - pt.FEE)
    assert ev.span == (ev.t1 - ev.t6).days


def test_event_skipped_without_holiday_gap(pt):
    dates, closes = _series(pt, date(2024, 11, 1), date(2025, 3, 31), closed=lambda d: False)
    ev = pt.find_event(dates, closes, 2025, pt.TET[2025])
    assert "không thấy kỳ nghỉ" in ev.skip


def test_event_skipped_when_data_missing_near_tet(pt):
    dates, closes = _series(pt, date(2024, 11, 1), date(2025, 3, 31))
    keep = [k for k, d in enumerate(dates) if not (date(2025, 1, 10) <= d < date(2025, 1, 29))]
    ev = pt.find_event([dates[k] for k in keep], [closes[k] for k in keep], 2025, pt.TET[2025])
    assert "cách mùng 1" in ev.skip


def test_event_before_sample_start_is_skipped(pt):
    dates, closes = _series(pt, date(2011, 11, 1), date(2013, 3, 31))
    evs = pt.events_in(dates, closes, date(2012, 1, 20), date(2013, 12, 31))
    assert evs[0].tet == pt.TET[2012] and "trước đầu mẫu" in evs[0].skip
    assert not evs[1].skip


def test_drift_excludes_tet_windows(pt):
    dates, closes = _series(pt, date(2004, 1, 1), date(2011, 12, 31), boost=0.01)
    idx = pt.all_tet_idx(dates, closes)
    assert pt.drift(dates, closes, date(2004, 1, 1), date(2011, 12, 31), idx) == pytest.approx(0.0)


def test_sign_flip_exact(pt):
    assert pt.sign_flip_p([0.01, 0.02, 0.03, 0.04]) == pytest.approx(1 / 16)
    assert pt.sign_flip_p([0.01, -0.01]) == pytest.approx(0.75)   # TB 0: (+,−),(+,+)… 3/4 ≥ 0
    xs = [0.01] * 20                                             # nhánh ngẫu nhiên, n > 16
    p = pt.sign_flip_p(xs, n_random=2000)
    assert 0 < p < 0.01 and p == pt.sign_flip_p(xs, n_random=2000)


def test_block_sign_flip(pt):
    assert pt.block_sign_flip_p([0.01] * 6) == pytest.approx(1 / 8)


def test_rho1(pt):
    assert pt.rho1([1, -1] * 6) < -0.8
    assert math.isnan(pt.rho1([1, 2]))


def test_decide_passes_planted_effect(pt):
    dates, closes = _series(pt, date(2000, 7, 3), date(2011, 12, 31), boost=0.01, noise=0.002)
    idx = pt.all_tet_idx(dates, closes)
    evs = pt.events_in(dates, closes, *pt.S2)
    assert [e.year for e in evs if not e.skip] == list(range(2001, 2012))
    mu = pt.drift(dates, closes, *pt.S2, idx)
    pt.fill_excess(evs, mu)
    v = pt.decide(dates, closes, evs, *pt.S2, mu, idx, n_random=2000)
    assert v.n == 11 and v.p_x == pytest.approx(1 / 2 ** 11)
    assert v.p_h1 >= max(v.p_x, v.p_placebo)
    assert v.passed


def test_decide_fails_without_effect(pt):
    dates, closes = _series(pt, date(2000, 7, 3), date(2011, 12, 31), noise=0.01, seed=7)
    idx = pt.all_tet_idx(dates, closes)
    evs = pt.events_in(dates, closes, *pt.S2)
    mu = pt.drift(dates, closes, *pt.S2, idx)
    pt.fill_excess(evs, mu)
    v = pt.decide(dates, closes, evs, *pt.S2, mu, idx, n_random=2000)
    assert not v.passed and v.p_h2 > 0.05          # 5 phiên đi ngang không gánh nổi phí 0,4%


def test_fee_alone_can_fail_h2(pt):
    """Hiệu ứng có thật nhưng nhỏ hơn phí ⇒ H1 đạt, H2 trượt ⇒ KHÔNG ĐẠT."""
    dates, closes = _series(pt, date(2000, 7, 3), date(2011, 12, 31), boost=0.0006, noise=0.00005)
    idx = pt.all_tet_idx(dates, closes)
    evs = pt.events_in(dates, closes, *pt.S2)
    mu = pt.drift(dates, closes, *pt.S2, idx)
    pt.fill_excess(evs, mu)
    v = pt.decide(dates, closes, evs, *pt.S2, mu, idx, n_random=2000)
    assert v.p_h1 * pt.N_TRIALS < pt.ALPHA and v.mean_n < 0 and not v.passed


@pytest.mark.parametrize("unit,scale", [("ln", 1.0), ("log10", math.log(10))])
def test_unit_check_detects_paper_unit(pt, unit, scale):
    dates, closes = _series(pt, date(2012, 1, 2), date(2024, 12, 31),
                            noise=pt.PAPER["sd"] * scale, seed=3)
    evs = pt.events_in(dates, closes, *pt.S1)
    uc = pt.unit_check(dates, closes, evs)
    assert uc["unit"] == unit
    assert uc["log10"]["sd"] == pytest.approx(uc["ln"]["sd"] / math.log(10))


def test_load_csv_investing_style(pt, tmp_path):
    f = tmp_path / "vni.csv"
    f.write_text('"Date","Price","Open"\n"03/02/2011","1,234.50","1,200.00"\n'
                 '"02/02/2011","1,220.00","1,210.00"\n', encoding="utf-8")
    dates, closes = pt.load_csv(str(f), dayfirst=True)
    assert dates == [date(2011, 2, 2), date(2011, 2, 3)] and closes == [1220.0, 1234.5]


def test_load_csv_rejects_unknown_columns(pt, tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        pt.load_csv(str(f))


def test_units_in_thousands_are_normalised(pt):
    import pandas as pd
    df = pd.DataFrame({"time": ["2011-01-04", "2011-01-05"], "close": [480_000.0, 482.0]})
    assert pt._frame_to_series(df, "time", "close")[1] == [480.0, 482.0]


def test_load_all_source_error_is_reported_not_raised(pt, tmp_path):
    def boom(*_):
        raise RuntimeError("không có khoá")
    series, notes = pt.load_all(tmp_path, {}, False, date(2026, 12, 3), fetch=boom)
    assert all(not s[0] for s in series.values())
    assert sum("nguồn lỗi" in n for n in notes) == 2


def test_report_without_vnindex_says_not_enough_data(pt):
    v30 = _series(pt, date(2012, 1, 2), date(2026, 3, 31), noise=0.01)
    text = pt.report({"VNINDEX": ([], []), "VN30": v30}, ["ghi chú"], n_random=200)
    assert "KHÔNG ĐỦ DỮ LIỆU" in text and "Nghi vấn log10" in text and "S4" in text


def test_report_full_contains_verdict(pt):
    vi = _series(pt, date(2000, 7, 3), date(2026, 3, 31), boost=0.01, noise=0.002)
    v30 = _series(pt, date(2012, 1, 2), date(2026, 3, 31), boost=0.01, noise=0.002)
    text = pt.report({"VNINDEX": vi, "VN30": v30}, [], n_random=200)
    assert "**Kết luận T1: ĐẠT**" in text
    assert text.count("| 2025-01-29 |") == 2       # S3 in cả VN30 lẫn VNINDEX
