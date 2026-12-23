"""Khớp lệnh trong backtest và trong phép chấm lệnh thật (23/12).

Tín hiệu biết SAU giờ đóng cửa bar 0 ⇒ entry là lệnh GIỚI HẠN sống từ bar kế
tiếp. Bản cũ cho mọi lệnh khớp ngay ở entry dù giá chưa từng về tới: chuỗi
ngẫu nhiên không có edge đặt entry = close × 0,97 "đạt kiểm định" với +2,6%/lệnh.
Backtest và `reconcile_recommendations` dùng CHUNG `vs.walk_limit_order`.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

import numpy as np
import pandas as pd
import pytest

import vnstock_memory as vm
import vnstock_strategy as vs
import vnstock_train as vt


@pytest.fixture(autouse=True)
def _fixed_cost(monkeypatch):
    monkeypatch.setenv("VNSTOCK_COST_ROUNDTRIP_PCT", "0.4")


def _bars(*rows):
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"])


def _sig(action="buy", entry=100.0, tp=107.0, sl=95.0, confidence=0.5):
    return {"action": action, "entry": entry, "tp": tp, "sl": sl,
            "confidence": confidence}


QUIET = (100, 101, 99.5, 100)          # khớp tại open 100, không chạm TP/SL


# ── Khớp hay không khớp ──────────────────────────────────────────────────────

def test_price_never_reaching_the_limit_is_not_a_trade():
    up = _bars((101, 103, 100.5, 102), (102, 109, 101.5, 108))
    assert vs.walk_limit_order(up, "buy", 100.0, 107.0, 95.0) == (None, None, "no_fill")
    assert vs._simulate_trade(up, _sig()) == (0.0, "no_fill")
    assert vt._grade_rec(up, 100.0, 107.0, 95.0) == (None, "no_fill", None)


@pytest.mark.parametrize("bar,fill", [
    ((102, 103, 99, 100), 100.0),              # nhúng xuống trong phiên ⇒ khớp ở entry
    ((98, 101, 97, 100), 98.0),                # mở cửa đã rẻ hơn ⇒ khớp ở open
    ((float("nan"), 101, 99, 100), 100.0),     # open hỏng ⇒ entry
    ((0, 101, 99, 100), 100.0),
])
def test_buy_fill_price(bar, fill):
    assert vs.walk_limit_order(_bars(bar), "buy", 100.0, 120.0, 80.0)[0] == fill


def test_sell_fill_is_the_mirror_image():
    args = ("sell", 100.0, 90.0, 105.0)
    assert vs.walk_limit_order(_bars((98, 99.5, 91, 92)), *args)[2] == "no_fill"
    assert vs.walk_limit_order(_bars((98, 100, 97, 99)), *args)[0] == 100.0
    assert vs.walk_limit_order(_bars((102, 103, 101, 102)), *args)[0] == 102.0
    # mở cửa nhảy qua cắt lỗ (phía trên) ⇒ thoát ở open, xấu hơn mốc SL
    gap = _bars((100, 101, 99, 100), (110, 111, 108, 109))
    assert vs.walk_limit_order(gap, *args) == (100.0, 110.0, "sl")


def test_high_seen_before_the_dip_is_not_a_take_profit():
    """Mở 106, chạm 108 rồi mới rơi về 99: lúc giá ở 108 lệnh CHƯA khớp."""
    assert vs.walk_limit_order(_bars((106, 108, 99, 100)), "buy", 100.0, 107.0, 95.0) \
        == (100.0, 100.0, "expire")
    # đáy gần open hơn ⇒ khớp trước rồi mới lên tới TP
    assert vs.walk_limit_order(_bars((101, 108, 99, 107)), "buy", 100.0, 107.0, 95.0) \
        == (100.0, 107.0, "tp")


# ── Giá thoát ────────────────────────────────────────────────────────────────

def test_gap_below_the_stop_exits_at_the_open():
    fut = _bars(QUIET, (90, 91, 88, 89))
    assert vs.walk_limit_order(fut, "buy", 100.0, 107.0, 95.0) == (100.0, 90.0, "sl")
    pnl, reason = vs._simulate_trade(fut, _sig())
    assert reason == "sl" and pnl == pytest.approx(-10.0 - 0.4)
    # bar gap chứa cả TP: mở cửa dưới SL là đã bán ở open, không chờ tới TP
    both = _bars(QUIET, (94, 108, 80, 107))
    assert vs.walk_limit_order(both, "buy", 100.0, 107.0, 95.0)[1:] == (94.0, "sl")


def test_filled_at_an_open_already_below_the_stop_exits_flat():
    fut = _bars((90, 91, 88, 89), (89, 90, 88, 89))
    assert vs.walk_limit_order(fut, "buy", 100.0, 107.0, 95.0) == (90.0, 90.0, "sl")
    assert vs._simulate_trade(fut, _sig())[0] == pytest.approx(-0.4)


def test_stop_above_entry_cannot_manufacture_a_profit():
    """SL đặt nhầm TRÊN entry: khớp 97 rồi "cắt lỗ" ở 99 là lãi bịa."""
    fill, exit_, reason = vs.walk_limit_order(
        _bars((100, 101, 96, 97)), "buy", 97.0, 110.0, 99.0)
    assert reason == "sl" and exit_ == fill == 97.0


def test_take_profit_never_better_than_the_target():
    fut = _bars(QUIET, (110, 112, 109, 111))
    assert vs.walk_limit_order(fut, "buy", 100.0, 107.0, 95.0)[1:] == (107.0, "tp")


def test_pnl_is_measured_from_the_fill_not_the_limit():
    fut = _bars((98, 101, 97, 100), (100, 108, 99, 107))
    pnl, reason = vs._simulate_trade(fut, _sig())
    assert reason == "tp" and pnl == pytest.approx((107 / 98 - 1) * 100 - 0.4)


# ── Backtest ─────────────────────────────────────────────────────────────────

def _random_walk(rng, n=300, steps=40, sd=0.02):
    st = rng.normal(0, sd / np.sqrt(steps), (n, steps)) - 0.5 * sd ** 2 / steps
    p = 30 * np.exp(np.cumsum(st.ravel())).reshape(n, steps)
    return pd.DataFrame({
        "time": pd.bdate_range("2025-01-01", periods=n), "open": p[:, 0],
        "high": p.max(1), "low": p.min(1), "close": p[:, -1], "volume": 1e6})


def test_float_noise_from_rebasing_does_not_turn_a_touch_into_a_miss():
    f = 63.73 / 73.25                       # 73.25*f = 63.72999999999999
    entry = 73.25 * f
    assert entry < 63.73
    fut = _bars((65, 66, 63.73, 65.0))
    assert vs.walk_limit_order(fut, "buy", entry, 70.0, 60.0)[2] == "expire"
    sell = _bars((60, 63.73, 59, 60))
    assert vs.walk_limit_order(sell, "sell", 63.73 * (1 + 1e-15), 50.0, 70.0)[2] == "expire"


@pytest.mark.parametrize("k", [1.0, 0.99, 0.97])
def test_no_edge_random_walk_never_passes_validation(monkeypatch, k):
    rng = np.random.default_rng(7)
    hist = {f"T{i}": _random_walk(rng) for i in range(40)}
    monkeypatch.setattr(vs, "_load_history", lambda t, days=0: hist[t])

    class _Exec:
        @staticmethod
        def run(code, w, params):
            e = float(w["close"].iloc[-1]) * k
            return _sig(entry=e, tp=e * 1.07, sl=e * 0.95)

    monkeypatch.setattr(vs, "EXECUTOR", _Exec)
    m = vs.backtest("x", vs.BacktestConfig(universe=list(hist)))
    assert m["n_trades"] > 500
    assert m["expectancy"] < 0
    assert m["validation"]["passed"] is False


def test_unfilled_orders_are_counted_not_averaged(monkeypatch):
    """5 cửa sổ, giá chỉ đi lên ⇒ entry dưới giá không khớp lần nào."""
    c = 20.0 + np.arange(45) * 0.5
    h = pd.DataFrame({"time": pd.bdate_range("2026-01-05", periods=45), "open": c,
                      "high": c * 1.01, "low": c * 0.999, "close": c, "volume": 1e6})
    monkeypatch.setattr(vs, "_load_history", lambda t, days=0: h)
    k = {"v": 0.97}

    class _Exec:
        @staticmethod
        def run(code, w, params):
            e = float(w["close"].iloc[-1]) * k["v"]
            return _sig(entry=e, tp=e * 1.5, sl=e * 0.5)

    monkeypatch.setattr(vs, "EXECUTOR", _Exec)
    cfg = vs.BacktestConfig(universe=["AAA"], window_size=20)
    m = vs.backtest("x", cfg)
    assert (m["n_trades"], m["n_no_fill"], m["win_rate"]) == (0, 5, None)
    k["v"] = 1.10                              # đặt trên giá ⇒ khớp ngay ở open
    m = vs.backtest("x", cfg)
    assert (m["n_trades"], m["n_no_fill"]) == (5, 0)
    assert "no_fill" not in m["exit_mix"]


def test_history_of_exactly_one_window_is_tested_once(monkeypatch):
    h = _random_walk(np.random.default_rng(1), n=65)
    monkeypatch.setattr(vs, "_load_history", lambda t, days=0: h)
    seen = []

    class _Exec:
        @staticmethod
        def run(code, w, params):
            seen.append(w["time"].iloc[0])
            return {"action": "hold"}

    monkeypatch.setattr(vs, "EXECUTOR", _Exec)
    vs.backtest("x", vs.BacktestConfig(universe=["AAA"]))          # 60 + 5 bar
    assert seen == [h["time"].iloc[0]]


def test_verdict_says_which_fill_rule_it_was_graded_under():
    trades = [{"ticker": "A", "start_idx": i, "pnl": 1.0 + i % 3, "reason": "tp"}
              for i in range(12)]
    v = vs.validate_backtest_quality(trades)
    assert vs.graded_by_old_rule(v) is False
    assert vs.graded_by_old_rule({"passed": True, "p_value_sharpe": 0.01}) is True
    assert vs.graded_by_old_rule(None) is False      # chưa kiểm định ≠ luật cũ


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), "nan", None])
def test_non_finite_signal_numbers_count_as_missing(bad):
    s = vs._validate_signal_output(
        {"action": "buy", "entry": bad, "tp": bad, "sl": bad, "confidence": bad})
    assert s == {"action": "buy", "entry": 0.0, "tp": 0.0, "sl": 0.0,
                 "confidence": 0.5}


# ── Lệnh thật: reconcile qua SQLite thật (DB tạm) ────────────────────────────

@pytest.fixture
def book(tmp_path, monkeypatch):
    """Sổ lệnh trên DB tạm + kho giả: `book(age, rows, horizon)` ⇒ dòng đã đóng."""
    monkeypatch.setattr(vm, "DB_PATH", tmp_path / "m.db")
    monkeypatch.setattr(vt, "_REBASE_BACKUP_ROOT", tmp_path / "none")
    monkeypatch.setattr(vt, "_material_exdates", lambda *a: [])
    vm.init_db()

    def _run(age_days, rows, horizon=5, at=(18, 0)):
        # Giờ tạo ghim cứng: trước 09:00 thì phiên cùng ngày cũng được chấm.
        created = datetime.combine(datetime.now().date() - timedelta(days=age_days), time(*at))
        rid = vm.save_recommendation(ticker="AAA", action="buy", entry=100.0,
                                     tp=107.0, sl=95.0, horizon_days=horizon)
        with vm._conn() as c:
            c.execute("UPDATE recommendations SET created_at=? WHERE id=?",
                      (created.isoformat(), rid))
        h = _bars((100, 100.5, 99.5, 100), *rows)
        h["time"] = [pd.Timestamp(created.date()) + pd.Timedelta(days=i)
                     for i in range(len(h))]
        h["volume"] = 1e6
        monkeypatch.setattr(vs, "_load_history", lambda t, days=0: h[
            h["time"] >= pd.Timestamp.now() - pd.Timedelta(days=days)]
            .reset_index(drop=True))
        summary = vt.reconcile_recommendations(verbose=False)
        closed = vm.recent_closed_recommendations(limit=5)
        return summary, (closed[0] if closed else None)

    return _run


HIGH = (102, 103, 101, 102)            # không bao giờ về 100


def test_live_order_never_filled_closes_without_pnl(book):
    summary, row = book(6, [HIGH] * 5)
    assert row["hit_target"] == "no_fill"
    assert row["pnl_pct"] is None and row["exit_price"] is None
    assert summary["no_fill"] == 1
    assert vm.recommendation_performance() == {"n": 0}      # không vào win-rate


def test_live_order_keeps_waiting_until_the_window_ends(book):
    summary, row = book(4, [HIGH] * 3)
    assert row is None and summary["still_open"] == 1


def test_live_pnl_uses_the_actual_fill(book):
    _, row = book(4, [(98, 99, 97, 98.5), (100, 108, 99, 107)])
    assert row["hit_target"] == "tp"
    assert row["pnl_pct"] == pytest.approx((107 / 98 - 1) * 100)
    assert "98" in row["notes"]


def test_live_gap_through_the_stop_books_the_real_loss(book):
    _, row = book(4, [QUIET, (90, 91, 88, 89)])
    assert (row["hit_target"], row["exit_price"]) == ("sl", 90.0)
    assert row["pnl_pct"] == pytest.approx(-10.0)


def test_late_reconcile_still_sees_the_first_sessions(book):
    """Chạy trễ 25 ngày: TP chạm phiên 2, giá sập mãi về sau. Cửa sổ đọc kho
    tính từ hôm nay cắt mất các phiên đầu ⇒ chấm nhầm "sl"."""
    rows = [QUIET, (100, 108, 99, 107), QUIET, QUIET, QUIET] + [QUIET] * 8 + \
           [(80, 81, 79, 80)] * 12
    _, row = book(25, rows)
    assert row["hit_target"] == "tp" and row["pnl_pct"] == pytest.approx(7.0)


@pytest.mark.parametrize("at, hit", [((8, 30), "tp"), ((10, 0), "no_fill"), ((18, 0), "no_fill")])
def test_order_created_before_the_open_is_live_that_same_session(book, at, hit):
    """Quét 08:30: bar tín hiệu là phiên trước, phiên hôm đó là bar KẾ — backtest tính nó.
    Tạo trong/sau phiên thì bar cùng ngày có phần giá xảy ra trước khi có lệnh."""
    _, row = book(8, [HIGH] * 3 + [(102, 108, 101, 107), HIGH], at=at)
    assert row["hit_target"] == hit
