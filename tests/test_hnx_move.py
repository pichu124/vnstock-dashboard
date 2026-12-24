"""Cổ phiếu HNX sang HOSE: nghỉ 24–25/12/2026, giao dịch lại 28/12 với biên độ ±7%.

Hai phiên nghỉ KHÔNG phải thiếu dữ liệu (đừng để brief/doctor bảo đi chữa kho), nến trước 28/12
vẫn soi theo ±10%, và HNX-Index/HNX30 dừng tính nên không còn trong bảng nào."""
import json
from datetime import date, timedelta

import pandas as pd
import pytest

import vnstock_exchange_map as em

D23, D24, D25, D28 = (date(2026, 12, d) for d in (23, 24, 25, 28))


# ── bản đồ sàn ──────────────────────────────────────────────────────────────

def test_moved_list_is_the_299_names_and_excludes_other_exchanges():
    assert len(em.HNX_MOVED) == 299
    assert {"SHS", "PVS", "MBS", "IDC", "CEO", "NVB", "BAB"} <= em.HNX_MOVED
    assert not {"SHB", "HPG", "FPT", "DGC", "VCB"} & em.HNX_MOVED


@pytest.mark.parametrize("stored", ["HNX", "HOSE"])      # nhãn trong kho lưu trước / sau đợt chuyển
def test_exchange_depends_on_the_day_not_on_when_the_label_was_saved(tmp_path, stored):
    (tmp_path / "_meta").mkdir()
    (tmp_path / "_meta" / "exchange_map.json").write_text(
        json.dumps({"SHS": stored, "HPG": "HOSE", "OIL": "UPCOM"}))
    assert em.load_exchange_map(tmp_path, on=D25) == {"SHS": "HNX", "HPG": "HOSE", "OIL": "UPCOM"}
    assert em.load_exchange_map(tmp_path, on=D28) == {"SHS": "HOSE", "HPG": "HOSE", "OIL": "UPCOM"}


def test_stale_hnx_label_of_a_name_that_never_moved_becomes_unknown(tmp_path):
    """Mã đã xuống UPCoM mà kho còn nhãn HNX: từ 28/12 không được soi như HOSE ±7%."""
    (tmp_path / "_meta").mkdir()
    (tmp_path / "_meta" / "exchange_map.json").write_text(json.dumps({"ZZZ": "HNX"}))
    assert em.load_exchange_map(tmp_path, on=D25) == {"ZZZ": "HNX"}
    assert em.load_exchange_map(tmp_path, on=D28) == {}


def test_live_indices_and_notice_follow_the_calendar():
    names = ["VNINDEX", "VN30", "HNXINDEX", "HNX30", "HNX", "UPCOM"]
    assert em.live_indices(names, D25) == names
    assert em.live_indices(names, D28) == ["VNINDEX", "VN30", "UPCOM"]
    assert em.hnx_move_note(D23) == ""
    assert "nghỉ giao dịch 24–25/12" in em.hnx_move_note(D24)
    assert "HNX-Index và HNX30 đã dừng" in em.hnx_move_note(D28)
    assert em.hnx_move_note(date(2027, 1, 9)) == ""


# ── soi giá bất thường ──────────────────────────────────────────────────────

def _bars(days, closes):
    return pd.DataFrame({"time": pd.to_datetime(days), "open": closes, "high": closes,
                         "low": closes, "close": closes, "volume": [1_000_000] * len(days)})


@pytest.mark.parametrize("day,flagged", [(D23, False), (D28, True), (date(2026, 12, 29), True)])
def test_nine_percent_move_is_normal_on_hnx_and_a_breach_on_hose(day, flagged):
    from vnstock_anomaly import scan_ticker
    out = scan_ticker(_bars([day - timedelta(days=1), day], [10.0, 10.9]), "SHS",
                      exchange="HNX", lookback=0)
    assert bool([a for a in out if a.kind == "band"]) is flagged


# ── GTGD cả ngày: nghỉ chuyển sàn ≠ thiếu dữ liệu ───────────────────────────

def _warehouse(root, last_by_ticker):
    """Kho tối thiểu cho `build_market_overview`: mỗi mã 30 phiên, 10 đồng × 10 tr cp = 100 tỷ."""
    (root / "_meta").mkdir(parents=True)
    pd.DataFrame({"ticker": list(last_by_ticker), "primary_industry": "Khác"}).to_parquet(
        root / "_meta" / "industry_classification.parquet", index=False)
    for tk, last in last_by_ticker.items():
        days = [d for d in pd.bdate_range(end=D25, periods=32).date if d <= last]
        for year, part in _bars(days, [10.0] * len(days)).assign(volume=10_000_000).groupby(
                lambda i: days[i].year):
            p = root / "prices" / f"ticker={tk}" / f"year={year}"
            p.mkdir(parents=True)
            part.assign(time=part["time"].dt.date).to_parquet(p / "data.parquet", index=False)


def test_runner_treats_halted_hnx_names_as_a_halt_and_keeps_baselines_like_for_like(tmp_path):
    import vnstock_runner as vr
    _warehouse(tmp_path, {"HPG": D24, "FPT": D24, "VCB": D24, "SHS": D23, "PVS": D23, "VPB": D23})
    out = vr.build_market_overview(str(tmp_path), today=D25)
    assert out["data_date"] == "2026-12-24"
    assert [m["ticker"] for m in out["gtgd_missing_heavy"]] == ["VPB"]      # mã HOSE thiếu thật
    assert out["gtgd_halted_hnx"] == 2
    prev = out["gtgd_by_date"]["2026-12-23"]
    today = out["gtgd_by_date"]["2026-12-24"]
    assert today["total"] == pytest.approx(prev["excl_missing"])            # cùng 3 mã, cùng số tiền
    assert prev["total"] == pytest.approx(2 * prev["excl_missing"])


def test_runner_still_reports_an_hnx_gap_before_the_halt(tmp_path):
    import vnstock_runner as vr
    d22 = date(2026, 12, 22)
    _warehouse(tmp_path, {"HPG": D23, "FPT": D23, "SHS": d22})
    out = vr.build_market_overview(str(tmp_path), today=D25)
    assert [m["ticker"] for m in out["gtgd_missing_heavy"]] == ["SHS"]
    assert out["gtgd_halted_hnx"] == 0


def test_brief_note_explains_the_halt_then_the_wider_basket():
    from vnstock_brief import _gtgd_missing_note
    from vnstock_brief_guards_numbers import enforce_gtgd_missing_note
    halted = {"date": "2026-12-24", "gtgd_halted_hnx": 285, "gtgd_missing_heavy": [],
              "full_day_gtgd": 15_000.0}
    note = _gtgd_missing_note(halted)
    assert "285 mã" in note and "KHÔNG phải thiếu dữ liệu" in note and "THIẾU bar" not in note
    text = "GTGD: 15,000.0 tỷ đồng."
    assert enforce_gtgd_missing_note(text, halted) == text
    both = _gtgd_missing_note({**halted, "gtgd_missing_heavy": [{"ticker": "FPT", "avg_gtgd": 800.0}]})
    assert "THIẾU bar phiên này của 1 mã lớn" in both and "285 mã" in both
    # TB20 còn chứa phiên trước 28/12 tới cuối tháng 1
    for d, warned in (("2026-12-23", False), ("2026-12-28", True), ("2027-01-22", True),
                      ("2027-02-01", False)):
        assert ("THÊM MÃ" in _gtgd_missing_note({"date": d})) is warned, d


@pytest.mark.parametrize("morning,where", [(True, "sáng-với-sáng"), (False, "CẢ-NGÀY")])
def test_wider_basket_warning_reaches_both_briefs_once(morning, where):
    from vnstock_brief import build_prompt
    ctx = {"date": "2026-12-28", "time": "11:30" if morning else "15:30",
           "session_timing": {"signal": "sig", "detail": "det"},
           "session_stats": {"9h-11h30": {"VNINDEX": {"gtgd": 9_000.0}}},
           "morning_gtgd": {"prev": 8_000.0, "avg5": 8_100.0},
           "full_day_gtgd": 20_000.0, "full_day_gtgd_cmp": {"prev": 18_000.0, "avg5": 18_500.0}}
    prompt = build_prompt(ctx, "morning" if morning else "afternoon")
    assert prompt.count("có phần do THÊM MÃ") == 1 and where in prompt


@pytest.mark.parametrize("data_date", ["2026-12-24", "2026-12-25"])      # 25: VNINDEX trễ 1 phiên
def test_collect_context_uses_like_for_like_baseline_on_halt_days(tmp_path, monkeypatch, data_date):
    """Chỉ có mã nghỉ (không mã lớn nào thiếu) thì % vẫn phải lấy `excl_missing`."""
    import vnstock_brief as vb
    byd = {f"2026-12-{d:02d}": {"total": 20_000.0, "count": 1500, "excl_missing": 18_000.0}
           for d in (17, 18, 21, 22, 23)}
    data = {"gtgd_by_date": byd | {"2026-12-24": {"total": 18_900.0, "count": 1300,
                                                  "excl_missing": 18_900.0}},
            "gtgd_date": data_date, "data_date": data_date, "total_gtgd_day": 18_900.0,
            "gtgd_ticker_count": 1300, "gtgd_missing_heavy": [], "gtgd_halted_hnx": 285,
            "sectors": [], "tickers": [], "breadth": {}}
    meta = tmp_path / "data_warehouse" / "_meta"
    meta.mkdir(parents=True)
    (meta / "market_overview.json").write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(vb, "effective_trading_date", lambda *_a, **_k: "2026-12-24")
    ctx = vb.collect_context()
    assert ctx["gtgd_halted_hnx"] == 285
    assert ctx["full_day_gtgd_cmp"]["prev"] == 18_000.0


def test_doctor_badge_stays_ok_on_halt_days(tmp_path, monkeypatch):
    import vnstock_doctor as vd
    monkeypatch.setattr(vd, "_META", tmp_path)
    p = tmp_path / "market_overview.json"
    base = {"data_date": "2026-12-24", "gtgd_halted_hnx": 285, "gtgd_heavy_min": 50.0}
    p.write_text(json.dumps({**base, "gtgd_missing_heavy": []}))
    r = vd.check_gtgd_coverage()
    assert r["status"] == "ok" and "285 mã HNX nghỉ 24–25/12" in r["message"]
    p.write_text(json.dumps({**base, "gtgd_missing_est": 800.0, "gtgd_missing_heavy": [
        {"ticker": "FPT", "last_date": "2026-12-23", "avg_gtgd": 800.0}]}))
    r = vd.check_gtgd_coverage()
    assert r["status"] == "warn" and "1 mã lớn" in r["message"]


# ── thống kê phiên: ngày cũ còn HNX, ngày mới không đòi HNX nữa ─────────────

@pytest.mark.parametrize("day,has_hnx", [(D23, True), (D24, False), (D28, False)])
def test_session_stats_ask_for_hnx_only_while_it_existed(monkeypatch, day, has_hnx):
    import vnstock_session_stats as ss
    asked = []
    monkeypatch.setattr(ss, "_fetch_price_history", lambda idx: pd.DataFrame())
    monkeypatch.setattr(ss, "_fetch_intraday_volume",
                        lambda idx, *_a, **_k: (asked.append(idx), pd.DataFrame())[1])
    out = ss.compute_session_stats(day)
    assert ("HNX" in asked) is has_hnx
    assert all(("HNX" in w) is has_hnx for w in out.values())


def test_halt_days_do_not_make_backfill_and_reconcile_rewrite_forever(monkeypatch):
    """Nguồn không có dòng HNX cho 24–25/12: lượt hai phải thấy "đủ rồi", không tải/ghi lại."""
    import vnstock_session_stats as ss
    store, writes = {}, []

    def hist(idx):
        days = [D23] if idx == "HNX" else [D23, D24, D25]
        return pd.DataFrame({"trading_date": days, "total_value": 1e13, "total_volume": 1e9,
                             "matched_value": 9e12, "matched_volume": 9e8, "deal_value": 1e12})

    def intraday(idx, day, **_k):
        if idx == "HNX" and day > D23:
            return pd.DataFrame()
        return pd.DataFrame({"time": pd.to_datetime([f"{day} 09:15", f"{day} 10:30", f"{day} 13:30"]),
                             "volume": [1e8] * 3})

    monkeypatch.setattr(ss, "_fetch_price_history", hist)
    monkeypatch.setattr(ss, "_fetch_intraday_volume", intraday)
    monkeypatch.setattr(ss, "load_session_stats_history", lambda: json.loads(json.dumps(store)))
    monkeypatch.setattr(ss, "_write_history",
                        lambda d, **_k: (writes.append(1), store.clear(), store.update(d)))
    assert ss.backfill_session_stats(days=9_999) == 3
    assert ss.backfill_session_stats(days=9_999) == 0
    assert ss.reconcile_with_price_history() == 0
    assert len(writes) == 1
    assert "HNX" in store["2026-12-23"]["9h-15h"] and "HNX" not in store["2026-12-24"]["9h-15h"]


def test_reconcile_considers_a_day_complete_without_hnx_after_the_move(monkeypatch):
    import vnstock_session_stats as ss
    exact = {i: {"status": "exact"} for i in ("VNINDEX", "VN30", "UPCOM")}
    hist = pd.DataFrame({"trading_date": [D23, D28], "total_value": [1e13] * 2,
                         "total_volume": [1e9] * 2})
    data = {"2026-12-28": {"9h-15h": dict(exact)}, "2026-12-23": {"9h-15h": dict(exact)}}
    monkeypatch.setattr(ss, "load_session_stats_history", lambda: data)
    monkeypatch.setattr(ss, "_fetch_price_history", lambda idx: hist)
    monkeypatch.setattr(ss, "_write_history", lambda *_a, **_k: None)
    ss.reconcile_with_price_history()
    assert "HNX" in data["2026-12-23"]["9h-15h"]
    assert "HNX" not in data["2026-12-28"]["9h-15h"]
