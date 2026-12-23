"""Tests for vnstock_health — system health collector."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from vnstock_health import collect, HealthSnapshot


@pytest.fixture
def mini_warehouse(tmp_path: Path) -> Path:
    """Build a tiny fake warehouse with 2 tickers × 2 years."""
    prices = tmp_path / "prices"
    for ticker, closes in [("VCB", [100.0] * 10), ("FPT", [120.0] * 10)]:
        for year in (2024, 2025):
            year_dir = prices / f"ticker={ticker}" / f"year={year}"
            year_dir.mkdir(parents=True, exist_ok=True)
            dates = pd.date_range(f"{year}-01-02", periods=len(closes), freq="B")
            df = pd.DataFrame({
                "time": dates.date,
                "open": closes, "high": closes, "low": closes, "close": closes,
                "volume": [1_000_000] * len(closes),
            })
            table = pa.Table.from_pandas(df)
            pq.write_table(table, year_dir / "p.parquet", compression="snappy")
    return tmp_path


def test_collect_on_empty_warehouse(tmp_path):
    snap = collect(tmp_path)
    assert isinstance(snap, HealthSnapshot)
    assert snap.ticker_count == 0
    # Hiện thẳng lên trang Hệ thống ⇒ tiếng Việt (giao diện P3)
    assert any("Không thấy thư mục giá" in w for w in snap.warnings), snap.warnings
    assert any("Kho trống" in w for w in snap.warnings), snap.warnings


def test_health_panel_section_titles_and_vietnamese_warnings(tmp_path, monkeypatch):
    """Phần dưới trang Hệ thống (tiêu đề trang do `_page_system` vẽ): tiêu đề mục chuẩn thay
    `st.subheader("⚕️ …")`/`### 🛠 …`, cảnh báo kho bằng tiếng Việt."""
    import sys
    from tests.test_tab_render_smoke import _fake_streamlit
    from vnstock_health import render_health_tab

    st = _fake_streamlit()
    st.form_submit_button = lambda *a, **k: False          # không bấm gì (nhánh sau bấm = sửa kho)
    monkeypatch.setitem(sys.modules, "streamlit", st)

    render_health_tab(tmp_path)

    md = [str(c.args[0]) for c in st.markdown.call_args_list if c.args]
    for title in ("Sức khoẻ nguồn dữ liệu", "Hành động nhanh"):
        assert any(f">{title}<" in s for s in md), (title, md)
    assert not st.subheader.called
    assert not [s for s in md if s.lstrip().startswith("#")], md
    assert any("Kho trống" in str(c.args[0]) for c in st.warning.call_args_list)


def test_collect_reports_tickers_and_rows(mini_warehouse):
    snap = collect(mini_warehouse)
    assert snap.ticker_count == 2
    assert snap.row_count == 2 * 2 * 10   # 2 tickers * 2 years * 10 bars
    assert snap.partition_count == 4


def test_collect_reports_date_range(mini_warehouse):
    snap = collect(mini_warehouse)
    assert snap.oldest_bar is not None
    assert snap.newest_bar is not None
    assert snap.oldest_bar <= snap.newest_bar


def test_collect_ingests_metadata_reports(mini_warehouse):
    meta = mini_warehouse / "_meta"
    meta.mkdir(parents=True, exist_ok=True)
    (meta / "last_sync.json").write_text(json.dumps({"VCB": "2025-04-17"}))
    (meta / "pipeline_status.json").write_text(json.dumps({
        "updater": {"last_success_date": "2025-04-17", "machine": "vm-1"}
    }))
    (meta / "reconciliation_report.json").write_text(json.dumps({
        "ok": 10, "warn": 2, "fail": 0,
        "missing_in_api": 0, "missing_in_rolled": 1,
        "discrepancies": [],
    }))
    (meta / "anomalies.json").write_text(json.dumps({
        "total": 3,
        "by_kind": {"band": 2, "vol_spike": 1},
        "by_severity": {"warn": 3},
        "anomalies": [],
    }))

    snap = collect(mini_warehouse)
    assert snap.last_sync == {"VCB": "2025-04-17"}
    assert "updater" in snap.pipeline_status
    assert snap.reconciler["ok"] == 10
    assert snap.anomalies["total"] == 3


def test_wss_coverage_summarised_from_reconciler(mini_warehouse):
    meta = mini_warehouse / "_meta"
    meta.mkdir(parents=True, exist_ok=True)
    (meta / "reconciliation_report.json").write_text(json.dumps({
        "ok": 100, "warn": 17, "fail": 0,
        "missing_in_api": 0, "missing_in_rolled": 0,
        "discrepancies": [
            {"ticker": "PNJ", "trading_date": "2026-04-20",
             "reason": "wss_partial_miss (4% vol captured)",
             "severity": "warn"},
            {"ticker": "VIC", "trading_date": "2026-04-20",
             "reason": "wss_partial_miss (17% vol captured)",
             "severity": "warn"},
            {"ticker": "BMP", "trading_date": "2026-04-20",
             "reason": "wss_partial_miss (2% vol captured)",
             "severity": "warn"},
            {"ticker": "VCB", "trading_date": "2026-04-20",
             "reason": "close drift 5.00%",   # not a partial miss
             "severity": "warn"},
        ],
    }))

    snap = collect(mini_warehouse)
    cov = snap.wss_coverage
    assert cov is not None
    assert cov["partial_miss_count"] == 3
    assert set(cov["partial_miss_tickers"]) == {"PNJ", "VIC", "BMP"}
    # Average of 4, 17, 2 → 7.67 → rounded to 7.7
    assert cov["avg_captured_pct"] == pytest.approx(7.7, abs=0.1)
    assert cov["by_date"] == {"2026-04-20": 3}


def test_wss_coverage_absent_when_no_partial_miss(mini_warehouse):
    meta = mini_warehouse / "_meta"
    meta.mkdir(parents=True, exist_ok=True)
    (meta / "reconciliation_report.json").write_text(json.dumps({
        "ok": 100, "warn": 0, "fail": 0,
        "missing_in_api": 0, "missing_in_rolled": 0,
        "discrepancies": [],
    }))

    snap = collect(mini_warehouse)
    assert snap.wss_coverage == {
        "partial_miss_count": 0,
        "partial_miss_tickers": [],
        "avg_captured_pct": None,
        "by_date": {},
    }


def test_wss_coverage_warning_fires_above_10(mini_warehouse):
    meta = mini_warehouse / "_meta"
    meta.mkdir(parents=True, exist_ok=True)
    discs = [
        {"ticker": f"T{i}", "trading_date": "2026-04-20",
         "reason": "wss_partial_miss (5% vol captured)", "severity": "warn"}
        for i in range(12)
    ]
    (meta / "reconciliation_report.json").write_text(json.dumps({
        "ok": 100, "warn": 12, "fail": 0,
        "missing_in_api": 0, "missing_in_rolled": 0,
        "discrepancies": discs,
    }))

    snap = collect(mini_warehouse)
    assert any("wss partial-miss" in w.lower() for w in snap.warnings)


def test_collect_handles_corrupt_metadata(mini_warehouse):
    meta = mini_warehouse / "_meta"
    meta.mkdir(parents=True, exist_ok=True)
    (meta / "last_sync.json").write_text("{not json")
    snap = collect(mini_warehouse)
    assert any("corrupt" in w for w in snap.warnings)


def test_snapshot_roundtrips_to_dict(mini_warehouse):
    snap = collect(mini_warehouse)
    d = snap.to_dict()
    assert d["ticker_count"] == snap.ticker_count
    assert d["warehouse_path"] == str(mini_warehouse)
    # json-serialisable
    json.dumps(d, default=str)


def test_health_splits_active_from_zombie(tmp_path: Path):
    """Stocks with no bars in the lookback window are zombies — excluded
    from the 'active' missing-rate calculation."""
    import pandas as pd
    import pyarrow as pa
    import pyarrow.parquet as pq

    prices = tmp_path / "prices"
    today = pd.Timestamp.today().normalize()

    # Active ticker: recent bar
    adir = prices / "ticker=VCB" / f"year={today.year}"
    adir.mkdir(parents=True, exist_ok=True)
    adf = pd.DataFrame({
        "time": [today - pd.Timedelta(days=1)],
        "open": [100.0], "high": [100.0], "low": [100.0],
        "close": [100.0], "volume": [1_000_000],
    })
    pq.write_table(pa.Table.from_pandas(adf, preserve_index=False),
                   adir / "p.parquet")

    # Zombie ticker: only old bars from 2022
    zdir = prices / "ticker=DEAD" / "year=2022"
    zdir.mkdir(parents=True, exist_ok=True)
    zdf = pd.DataFrame({
        "time": [pd.Timestamp("2022-04-15")],
        "open": [50.0], "high": [50.0], "low": [50.0],
        "close": [50.0], "volume": [100],
    })
    pq.write_table(pa.Table.from_pandas(zdf, preserve_index=False),
                   zdir / "p.parquet")

    snap = collect(tmp_path, lookback_days=30)
    assert snap.stock_count == 2
    assert snap.active_count == 1     # VCB
    assert snap.inactive_count == 1   # DEAD
    # Active missing rate should reflect ~1 ticker with 1 present day of 21
    assert snap.missing_rate_active_pct is not None
    assert snap.missing_rate_active_pct < snap.missing_rate_pct


def test_health_splits_stocks_from_non_stocks(tmp_path: Path):
    """HNX internal codes / CW / futures are excluded from stock_count
    and from missing-rate calculation — they would otherwise dominate."""
    import pandas as pd
    import pyarrow as pa
    import pyarrow.parquet as pq

    prices = tmp_path / "prices"

    def _seed(ticker: str, year: int):
        ydir = prices / f"ticker={ticker}" / f"year={year}"
        ydir.mkdir(parents=True, exist_ok=True)
        dates = pd.date_range(f"{year}-01-02", periods=5, freq="B")
        df = pd.DataFrame({
            "time": dates.date,
            "open": [100.0] * 5, "high": [100.0] * 5,
            "low": [100.0] * 5, "close": [100.0] * 5,
            "volume": [1_000_000] * 5,
        })
        pq.write_table(pa.Table.from_pandas(df, preserve_index=False),
                       ydir / "p.parquet")

    # 2 stocks + 2 non-stocks
    _seed("VCB", 2025)
    _seed("FPT", 2025)
    _seed("CFPT2409", 2025)    # covered warrant
    _seed("41I1F7000", 2025)   # HNX internal derivative

    snap = collect(tmp_path)
    assert snap.ticker_count == 4          # all folders
    assert snap.stock_count == 2           # VCB + FPT only
    assert snap.non_stock_count == 2       # CW + HNX derivative
    # Missing rate calc should only consider stocks
    top_tickers = {row["ticker"] for row in snap.missing_top}
    assert top_tickers <= {"VCB", "FPT"}


def test_conflicted_year_dirs_detected(mini_warehouse):
    """A year dir with 2 parquet files (Dropbox conflicted copy) must be
    flagged — loaders concat every file so bars get silently doubled."""
    import shutil
    ydir = mini_warehouse / "prices" / "ticker=VCB" / "year=2025"
    shutil.copy(ydir / "p.parquet",
                ydir / "p (conflicted copy 2026-06-16).parquet")
    snap = collect(mini_warehouse)
    assert snap.conflicted_year_dirs == ["ticker=VCB/year=2025"]
    assert any("conflicted copy" in w.lower() for w in snap.warnings)


def test_conflicted_year_dirs_clean_warehouse_is_silent(mini_warehouse):
    snap = collect(mini_warehouse)
    assert snap.conflicted_year_dirs == []
    assert not any("conflicted" in w.lower() for w in snap.warnings)


# ── Nghỉ lễ ≠ thiếu dữ liệu (23/12) ─────────────────────────────────────────

_NEW_YEAR = {"2027-01-01"}
_TET = _NEW_YEAR | {"2027-02-04", "2027-02-05", "2027-02-08", "2027-02-09", "2027-02-10"}


def _collect_on(tmp_path, monkeypatch, today: str, *, holidays=(), last="2100-01-01", tickers=8,
                drop=lambda t, d: False, ran_at=None):
    """Kho `tickers` mã đủ bar mọi ngày làm việc trừ `holidays`, tới `last` (trước `today`)."""
    import datetime as dt
    import vnstock_health as vh

    class _D(dt.date):
        @classmethod
        def today(cls):
            return dt.date.fromisoformat(today)
    monkeypatch.setattr(vh, "date", _D)
    days = [d.date() for d in pd.date_range("2026-09-01", today, freq="B")
            if d.date().isoformat() not in holidays and d.date().isoformat() < min(today, last)]
    for i in range(tickers):
        t = f"AA{chr(65 + i)}"
        mine = [d for d in days if not drop(i, d.isoformat())]
        for y in sorted({d.year for d in mine}):
            p = tmp_path / "prices" / f"ticker={t}" / f"year={y}"
            p.mkdir(parents=True)
            pd.DataFrame({"time": [d for d in mine if d.year == y], "close": 1.0, "volume": 1}) \
                .to_parquet(p / "prices.parquet", index=False)
    if ran_at:
        (tmp_path / "_meta").mkdir()
        (tmp_path / "_meta" / "pipeline_status.json").write_text(json.dumps(
            {"updater": {"last_run_at": ran_at, "last_result": "success"}}))
    return collect(tmp_path)


@pytest.mark.parametrize("today, holidays", [
    ("2026-12-23", ()), ("2027-01-04", _NEW_YEAR), ("2027-03-05", _TET), ("2027-03-18", _TET)])
def test_holidays_are_not_missing_data(tmp_path, monkeypatch, today, holidays):
    snap = _collect_on(tmp_path, monkeypatch, today, holidays=holidays)
    assert snap.missing_rate_active_pct == 0.0 and snap.warnings == []


def test_first_days_after_tet_with_the_updater_running_is_quiet(tmp_path, monkeypatch):
    """Lượt 18:00 vẫn chạy sạch trong kỳ nghỉ mà không có bar nào mới ⇒ thị trường nghỉ, không phải hỏng."""
    snap = _collect_on(tmp_path, monkeypatch, "2027-02-11", holidays=_TET, ran_at="2027-02-10T18:40:00")
    assert snap.newest_bar == "2027-02-03" and snap.warnings == []


@pytest.mark.parametrize("ran_at", [None, "2027-02-03T18:40:00"])
def test_long_gap_without_updater_runs_warns_and_mentions_holidays(tmp_path, monkeypatch, ran_at):
    snap = _collect_on(tmp_path, monkeypatch, "2027-02-11", holidays=_TET, ran_at=ran_at)
    assert len(snap.warnings) == 1
    assert "8 ngày" in snap.warnings[0] and "2027-02-03" in snap.warnings[0] and "nghỉ lễ" in snap.warnings[0]


@pytest.mark.parametrize("today, last, ran_at", [
    ("2026-12-23", "2026-12-17", None),                       # dừng thật giữa tuần thường
    ("2026-12-23", "2026-11-02", None),                       # dừng hơn cả cửa sổ 30 phiên
    ("2027-03-18", "2027-03-01", "2027-03-17T18:40:00"),      # chạy sạch mà nguồn đứng: dài hơn mọi kỳ nghỉ
])
def test_a_really_stopped_feed_still_warns(tmp_path, monkeypatch, today, last, ran_at):
    snap = _collect_on(tmp_path, monkeypatch, today, last=last, ran_at=ran_at)
    assert any(snap.newest_bar in w for w in snap.warnings), snap.warnings


def test_many_tickers_missing_many_sessions_still_warns(tmp_path, monkeypatch):
    """5/8 mã mất 6 phiên liền (updater lỗi phần lớn kho): các phiên đó vẫn LÀ phiên."""
    snap = _collect_on(tmp_path, monkeypatch, "2026-12-23",
                       drop=lambda i, d: i < 5 and "2026-12-10" <= d <= "2026-12-17")
    assert snap.missing_rate_active_pct > 5
    assert any("missing rate" in w for w in snap.warnings)
    assert snap.missing_top[0]["missing"] == 6


def test_stray_bar_on_a_holiday_is_not_a_session(tmp_path, monkeypatch):
    snap = _collect_on(tmp_path, monkeypatch, "2026-12-23", tickers=12,
                       drop=lambda i, d: i > 0 and d == "2026-12-10")
    assert snap.missing_rate_active_pct == 0.0
