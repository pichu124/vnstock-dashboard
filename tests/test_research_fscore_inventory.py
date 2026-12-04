"""T3 bước 0 (nghiên cứu) — `scripts/research_fscore_inventory.py` trên kho giả: đếm mã phi tài
chính có bar/thanh khoản ở cuối tháng 4–5, in tên dòng BCTC; không gọi nguồn.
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
        "research_fscore_inventory", _REPO / "scripts" / "research_fscore_inventory.py")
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
    _write(tmp_path, "AAA", date(2019, 1, 2), date(2026, 11, 30), 30.0, 100_000)   # 3 tỷ/phiên
    _write(tmp_path, "BBB", date(2019, 1, 2), date(2026, 11, 30), 10.0, 70_000)    # 0,7 tỷ
    _write(tmp_path, "VCB", date(2019, 1, 2), date(2026, 11, 30), 90.0, 1_000_000)  # ngân hàng
    _write(tmp_path, "CCC", date(2022, 6, 1), date(2026, 11, 30), 20.0, 300_000)   # chưa phân ngành
    meta = tmp_path / "_meta"
    meta.mkdir()
    pq.write_table(pa.table({"ticker": ["AAA", "BBB", "VCB"],
                             "primary_industry": ["Thép & Kim loại", "Bất động sản", "Ngân hàng"]}),
                   str(meta / "industry_classification.parquet"))
    return tmp_path


def test_scan_excludes_financials_and_counts_thresholds(inv, wh):
    sc = inv.scan(wh, inv.load_industry(wh))
    assert (sc["n"], sc["n_fin"]) == (4, 1)
    r21 = sc["rows"][(2021, 5)]
    assert (r21["bar"], r21["nonfin"], r21["unclassified"]) == (3, 2, 0)
    assert (r21[0.5e9], r21[1e9], r21[2e9], r21[5e9]) == (2, 1, 1, 0)
    r23 = sc["rows"][(2023, 4)]
    assert (r23["bar"], r23["nonfin"], r23["unclassified"], r23[5e9]) == (4, 3, 1, 1)
    assert sc["rows"][(2018, 5)]["bar"] == 0


def test_month_gtgd_needs_bar_in_month_and_skips_nan_volume(inv):
    df = pd.DataFrame({"time": [date(2024, 3, 29), date(2024, 5, 2), date(2024, 5, 3)],
                       "close": [10.0, 10.0, 10.0], "volume": [1e6, float("nan"), 2e5]})
    assert inv.month_gtgd(df, 2024, 4) is None
    assert inv.month_gtgd(df, 2024, 5) == pytest.approx((1e10 + 2e9) / 2)
    dec = pd.DataFrame({"time": [date(2024, 12, 31), date(2025, 1, 2)], "close": [10.0, 10.0],
                        "volume": [1e5, 9e9]})
    assert inv.month_gtgd(dec, 2024, 12) == pytest.approx(1e9)          # không lấn sang tháng 1
    assert inv.month_gtgd(pd.DataFrame(columns=["time", "close", "volume"]), 2024, 5) is None


def test_probe_lists_names_then_diffs(inv):
    def long(names):
        return pd.DataFrame({"period": ["2024", "2025"] * len(names),
                             "name": [n for n in names for _ in (0, 1)], "value": 1.0})
    data = {("AAA", "income_statement"): long(["Revenue", "Gross profit", "Net profit"]),
            ("AAA", "cash_flow"): long(["Net cash from operating activities"]),
            ("AAA", "balance_sheet"): long(["Total assets"]),
            ("BBB", "income_statement"): long(["Revenue", "Net profit", "Net interest income"]),
            ("BBB", "cash_flow"): None}

    def fetch(t, stmt):
        if (t, stmt) not in data:
            raise ValueError("no data")
        return data[(t, stmt)]

    text = "\n".join(inv.probe_statements(["AAA", "BBB"], fetch))
    assert "2 kỳ (2024 → 2025)" in text and "  - Gross profit" in text
    assert "thiếu 1 dòng so với AAA; dòng riêng (1):\n  - Net interest income" in text
    assert "`cash_flow`: rỗng" in text and "`balance_sheet`: lỗi ValueError" in text


def test_probe_base_is_first_successful_ticker(inv):
    def fetch(t, stmt):
        if t == "AAA":
            raise ValueError("down")
        return pd.DataFrame({"period": ["2025"], "name": [f"{t} line"], "value": [1.0]})
    text = "\n".join(inv.probe_statements(["AAA", "BBB", "CCC"], fetch))
    assert "1 dòng:\n  - BBB line" in text
    assert "thiếu 1 dòng so với BBB; dòng riêng (1):\n  - CCC line" in text


def test_load_industry_skips_null(inv, tmp_path):
    (tmp_path / "_meta").mkdir()
    pq.write_table(pa.table({"ticker": ["AAA", "BBB"], "primary_industry": ["Bất động sản", None]}),
                   str(tmp_path / "_meta" / "industry_classification.parquet"))
    assert inv.load_industry(tmp_path) == {"AAA": "Bất động sản"}


def test_month_gtgd_without_volume_column(inv):
    df = pd.DataFrame({"time": [date(2024, 5, 2)], "close": [10.0]})
    assert inv.month_gtgd(df, 2024, 5) == 0.0


def test_main_without_prices_fails(inv, tmp_path):
    assert inv.main(["--warehouse", str(tmp_path)]) == 2
