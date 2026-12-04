"""T2 bước 0 (nghiên cứu) — `scripts/research_wf_inventory.py` trên kho giả: đếm mã có giá /
thanh khoản ở tháng 6, số tháng lịch sử, mã ngừng giao dịch, dữ liệu phụ; không gọi nguồn.
"""
from __future__ import annotations

import importlib.util
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

_REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def inv():
    spec = importlib.util.spec_from_file_location(
        "research_wf_inventory", _REPO / "scripts" / "research_wf_inventory.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    yield mod
    sys.modules.pop(spec.name, None)


def _write(wh: Path, sym: str, start: date, end: date, close: float, volume: float):
    d, rows = start, []
    while d <= end:
        if d.weekday() < 5:
            rows.append({"time": pd.Timestamp(d), "close": close, "volume": volume})
        d += timedelta(days=1)
    df = pd.DataFrame(rows)
    for y, g in df.groupby(df["time"].dt.year):
        out = wh / "prices" / f"ticker={sym}" / f"year={y}" / "prices.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pandas(g, preserve_index=False), str(out))


@pytest.fixture()
def wh(tmp_path):
    _write(tmp_path, "AAA", date(2019, 1, 2), date(2026, 11, 30), 50.0, 200_000)  # 10 tỷ/phiên
    _write(tmp_path, "BBB", date(2021, 3, 1), date(2023, 8, 31), 10.0, 10_000)    # 0,1 tỷ, đã ngừng
    _write(tmp_path, "VN30", date(2019, 1, 2), date(2026, 11, 30), 1000.0, 1)      # không phải mã CP
    return tmp_path


def test_june_counts_and_history_months(inv, wh):
    r = inv.scan_prices(wh, date(2026, 12, 3))
    assert r["n"] == 2
    y21, y24 = r["per_year"][2021], r["per_year"][2024]
    assert (y21["june"], y21["liquid"], y21["liq_mom"], y21["liq_beta24"]) == (2, 1, 1, 1)
    assert (y24["june"], y24["liquid"], y24["liq_beta60"]) == (1, 1, 1)   # AAA từ 01/2019 ⇒ 65 tháng
    assert r["per_year"][2018]["june"] == 0


def test_stale_tickers(inv, wh):
    r = inv.scan_prices(wh, date(2026, 12, 3))
    assert r["stale_by_year"] == {2023: 1} and r["stale_ever_liquid"] == 0


def test_june_requires_bar_in_june(inv):
    df = pd.DataFrame({"time": [date(2020, 5, 29)], "close": [10.0], "volume": [1.0]})
    assert inv.june_stats(df, 2020) is None


def test_meta_scan_tolerates_missing_dirs(inv, wh):
    m = inv.scan_meta(wh)
    assert m["overview_issue_share"] == 0 and m["corp_actions_files"] == 0
    assert m["fund_history"] == [] and m["industry_cols"] == []


def test_report_renders(inv, wh):
    text = inv.report(inv.scan_prices(wh, date(2026, 12, 3)), inv.scan_meta(wh), ["- FPT: probe"])
    assert "| 2024 | 1 | 1 |" in text and "FPT: probe" in text and "chưa tính lợi suất" in text


def test_main_no_warehouse(inv, tmp_path):
    assert inv.main(["--warehouse", str(tmp_path / "none")]) == 2
