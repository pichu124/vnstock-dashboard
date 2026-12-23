"""Lưới cho việc kho ĐỒNG BỘ QUA DROPBOX có thể tạm có 2 file trong một year-dir.

Sự thật hạ tầng (user xác nhận 19/08): `C:\\vnstock` đồng bộ Dropbox giữa
desktop `PICHU` và laptop `CFA-BINHLD-LT`. Hai máy ghi cùng file ⇒ Dropbox đẻ
`prices (X's conflicted copy YYYY-MM-DD).parquet` NGAY trong year-dir, và nó
cũng kết thúc bằng `.parquet` nên mọi glob đều nhặt.

Repo ĐÃ xử tốt ở đường ghi: `vnstock_parquet_io.read_year_frames` gộp mọi file
(không mất data nằm ở bản kia), `vnstock_updater._read_year` khử trùng ngày giữ
bản mtime mới nhất, `_write_year` dồn lại còn đúng 1 file, và `vnstock_health`
báo year-dir nào có >1 file.

Chỗ CHƯA xử là đường ĐỌC PHÂN TÍCH: `_load_history_from_parquet` (loader của
backtest) nối thẳng mọi file, không khử trùng ⇒ bar nằm ở cả hai file bị đếm
HAI LẦN. n_trades và Sharpe sai mà không có dấu hiệu gì — đúng loại lỗi im
lặng đã ngốn cả ngày 19/08.
"""
from __future__ import annotations

import os
from datetime import date

import pandas as pd
import pytest

from vnstock_strategy import _load_history_from_parquet

_COLS = ["time", "open", "high", "low", "close", "volume"]


def _bars(days, close):
    return pd.DataFrame({"time": days, "open": close, "high": close,
                         "low": close, "close": close,
                         "volume": [1e6] * len(days)})[_COLS]


@pytest.fixture()
def year_dir(tmp_path):
    d = tmp_path / "ticker=AAA" / "year=2026"
    d.mkdir(parents=True)
    return tmp_path, d


def _days(n=10):
    return list(pd.bdate_range(end="2026-08-17", periods=n).date)


def test_single_file_reads_every_bar_once(year_dir):
    root, d = year_dir
    days = _days()
    _bars(days, [100.0 + i for i in range(len(days))]).to_parquet(
        d / "prices.parquet", index=False)
    out = _load_history_from_parquet("AAA", days=0, prices_dir=root)
    assert len(out) == len(days)


def test_conflicted_copy_does_not_double_count_bars(year_dir):
    """Bar nằm ở CẢ HAI file phải tính MỘT lần — nếu không, backtest thấy gấp
    đôi số phiên và mọi thống kê per-trade lệch theo."""
    root, d = year_dir
    days = _days()
    px = [100.0 + i for i in range(len(days))]
    _bars(days, px).to_parquet(d / "prices.parquet", index=False)
    _bars(days, px).to_parquet(
        d / "prices (PICHU's conflicted copy 2026-08-19).parquet", index=False)
    out = _load_history_from_parquet("AAA", days=0, prices_dir=root)
    assert len(out) == len(days), "bar bị đếm hai lần"
    assert out["time"].is_unique


def test_the_newer_file_wins_on_a_clashing_day(year_dir):
    """Cùng ngữ nghĩa `_read_year`: file mtime MỚI hơn thắng."""
    import os
    import time as _t

    root, d = year_dir
    days = _days()
    old = d / "prices.parquet"
    _bars(days, [100.0] * len(days)).to_parquet(old, index=False)
    _t.sleep(0.01)
    new = d / "prices (conflicted copy).parquet"
    _bars(days, [55.0] * len(days)).to_parquet(new, index=False)
    os.utime(old, (0, 1_000_000))          # ép old thành CŨ hơn hẳn
    os.utime(new, (0, 2_000_000))
    out = _load_history_from_parquet("AAA", days=0, prices_dir=root)
    assert out["close"].iloc[0] == pytest.approx(55.0)


def test_bars_only_in_the_conflicted_copy_are_not_lost(year_dir):
    """Bản kia có thể mang phiên MỚI hơn — bỏ nó là mất data thật."""
    root, d = year_dir
    days = _days()
    _bars(days[:-2], [100.0] * (len(days) - 2)).to_parquet(
        d / "prices.parquet", index=False)
    _bars(days[-2:], [200.0, 201.0]).to_parquet(
        d / "prices (conflicted copy).parquet", index=False)
    out = _load_history_from_parquet("AAA", days=0, prices_dir=root)
    assert len(out) == len(days)


def test_strategy_history_short_window_keeps_high_priced_stock(tmp_path):
    """VNZ 18/10: cắt `days` TRƯỚC khi chuẩn hoá ⇒ cửa sổ toàn bar > 500 nghìn không còn mốc,
    rơi về luật cũ chia hết (0.579). Backtest/grading rec đọc qua đây."""
    days = list(pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=80).date)
    bars = _bars(days, [450.0] * 60 + [600.0] * 20)
    for year, grp in bars.groupby(pd.to_datetime(bars["time"]).dt.year):
        d = tmp_path / "ticker=AAA" / f"year={year}"
        d.mkdir(parents=True)
        grp.to_parquet(d / "prices.parquet", index=False)
    out = _load_history_from_parquet("AAA", days=17, prices_dir=tmp_path)
    assert len(out) and (out["close"] == 600.0).all()


# ── Dashboard: `load_price_history` (chart + phân tích từng mã) ─────────────

def _dashboard_loader(prices_dir):
    from datetime import datetime, timedelta

    import pyarrow.parquet as pq

    from tests.test_dashboard_branches import load_source_fns
    from vnstock_price_units import normalize_price_units

    return load_source_fns(
        "vnstock_dashboard.py", "load_price_history",
        PRICES_DIR=prices_dir, pq=pq, pd=pd, datetime=datetime,
        timedelta=timedelta, _normalize_price_units=normalize_price_units,
    )["load_price_history"]


def test_dashboard_history_short_window_keeps_high_priced_stock(tmp_path):
    """VNZ 18/10: `days=17` toàn bar > 500 nghìn ⇒ chuẩn hoá SAU khi cắt không còn mốc ≤ 500,
    rơi về luật cũ chia hết (0.579); `days ≥ 27` lại ra 579. Mốc phải lấy trên cả lịch sử."""
    days = list(pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=80).date)
    bars = _bars(days, [450.0] * 60 + [600.0] * 20)
    for year, grp in bars.groupby(pd.to_datetime(bars["time"]).dt.year):
        d = tmp_path / "ticker=AAA" / f"year={year}"
        d.mkdir(parents=True)
        grp.to_parquet(d / "prices.parquet", index=False)
    out = _dashboard_loader(tmp_path)("AAA", days=17)
    assert len(out) and (out["close"] == 600.0).all()


def test_dashboard_history_does_not_double_count_conflicted_copy(year_dir):
    root, d = year_dir
    days = _days()
    px = [100.0 + i for i in range(len(days))]
    _bars(days, px).to_parquet(d / "prices.parquet", index=False)
    _bars(days, px).to_parquet(
        d / "prices (PICHU's conflicted copy 2026-08-19).parquet", index=False)
    out = _dashboard_loader(root)("AAA")
    assert len(out) == len(days), "bar bị đếm hai lần"
    assert out["time"].is_unique


def test_dashboard_history_newer_file_wins(year_dir):
    import os

    root, d = year_dir
    days = _days()
    old, new = d / "prices.parquet", d / "prices (conflicted copy).parquet"
    _bars(days, [100.0] * len(days)).to_parquet(old, index=False)
    _bars(days, [55.0] * len(days)).to_parquet(new, index=False)
    os.utime(new, (0, 2_000_000))
    os.utime(old, (0, 1_000_000))
    out = _dashboard_loader(root)("AAA")
    assert out["close"].tolist() == [55.0] * len(days)


# ── Screener: `MarketScreener._load_ticker` (14 preset) ─────────────────────

def _screener_wh(tmp_path):
    """250 phiên (≤ 2 thư mục năm — screener chỉ đọc từ năm ngoái) đi ngang, phiên cuối +5%;
    trả (bars, hàm ghi thêm bản conflicted)."""
    days = list(pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=250).date)
    px = [20.0 + 0.1 * (i % 7) for i in range(249)]
    bars = _bars(days, px + [px[-1] * 1.05])

    def write(df, name):
        out = []
        for year, grp in df.groupby(pd.to_datetime(df["time"]).dt.year):
            d = tmp_path / "prices" / "ticker=AAA" / f"year={year}"
            d.mkdir(parents=True, exist_ok=True)
            grp.to_parquet(d / name, index=False)
            out.append(d / name)
        return out

    write(bars, "prices.parquet")
    return bars, write


_CONFLICT = "prices (PICHU's conflicted copy 2026-12-22).parquet"


def test_screener_does_not_double_count_conflicted_copy(tmp_path):
    from vnstock_screener import MarketScreener
    bars, write = _screener_wh(tmp_path)
    clean = MarketScreener(str(tmp_path))._indicators_for("AAA", 60)
    write(bars, _CONFLICT)
    s = MarketScreener(str(tmp_path))
    df = s._load_ticker("AAA")
    assert len(df) == 250 and df["time"].is_unique
    dup = s._indicators_for("AAA", 60)
    assert dup["chg_1d_pct"] == clean["chg_1d_pct"] == pytest.approx(5.0, abs=0.01)
    assert dup == clean


def test_screener_newer_file_wins(tmp_path):
    import os

    from vnstock_screener import MarketScreener
    bars, write = _screener_wh(tmp_path)
    for f in write(bars.assign(close=55.0), _CONFLICT):
        os.utime(f, (0, 2_000_000))
        os.utime(f.with_name("prices.parquet"), (0, 1_000_000))
    df = MarketScreener(str(tmp_path))._load_ticker("AAA")
    assert df["close"].tolist() == [55.0] * 250


def test_horizons_reader_newer_file_wins_whatever_its_name(tmp_path):
    """`read_ticker` gộp theo thứ tự glob ⇒ bản nào thắng là hên xui."""
    from vnstock_horizons_state import read_ticker
    yd = tmp_path / "ticker=AAA" / "year=2026"
    yd.mkdir(parents=True)
    names = ["2026.parquet", "2026 (PICHU's conflicted copy).parquet"]
    for newest in names:
        for n in names:
            pf = yd / n
            _bars(_days(), 20.0 if n == newest else 10.0).to_parquet(pf)
            os.utime(pf, (2_000_000_000, 2_000_000_000) if n == newest else (1_000_000_000,) * 2)
        assert set(read_ticker(tmp_path / "ticker=AAA")["close"]) == {20.0}
