"""Quét phát lệnh, decay theo tầng, prompt phân tích mã, cổng số lệnh (23/12)."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd
import pytest

import vnstock_memory as vm
import vnstock_strategy as vs

_LAST = pd.Timestamp("2026-12-22")


def _hist(px=20.0, *, lag=0, n=80):
    t = pd.bdate_range(end=_LAST - pd.offsets.BDay(lag), periods=n)
    return pd.DataFrame({"time": t, "open": px, "high": px * 1.01, "low": px * 0.99,
                         "close": px, "volume": 1e6})


@pytest.fixture
def scan(tmp_path, monkeypatch):
    """`scan({mã: (confidence, số phiên trễ)}, n_strats)` trên DB tạm."""
    monkeypatch.setattr(vm, "DB_PATH", tmp_path / "m.db")
    vm.init_db()

    def _run(universe, tiers=("short",), max_recs=5, sessions=()):
        for i, tier in enumerate(tiers):
            sid = vm.save_strategy("x", tier, f"#{tier}", status="active", tier=tier)
            vm.save_backtest(sid, "a", "b", "u", {"n_trades": 50, "win_rate": 0.6,
                                                  "expectancy": 2.0 - i})
        # giá mã hoá tên mã để executor biết đang chạy mã nào
        names = list(universe)
        monkeypatch.setattr(vs, "_load_history", lambda t, days=0: _hist(
            20.0 + names.index(t), lag=universe[t][1]))
        monkeypatch.setattr("vnstock_screener.market_sessions",
                            lambda d, years=2: pd.DatetimeIndex(list(sessions)))

        class _Exec:
            @staticmethod
            def run(code, w, params):
                p = float(w["close"].iloc[-1])
                return {"action": "buy", "entry": p, "tp": p * 1.07, "sl": p * 0.95,
                        "confidence": universe[names[int(p - 20)]][0]}

        monkeypatch.setattr(vs, "EXECUTOR", _Exec)
        out = vs.emit_recommendations(names, max_recs=max_recs)
        return [r["ticker"] for r in out[:-1]], out[-1]

    return _run


def test_stale_ticker_never_becomes_a_recommendation(scan):
    got, stats = scan({"AAH": (0.99, 18), "FPT": (0.5, 0), "VCB": (0.6, 1)})
    assert got == ["FPT"]
    assert stats["n_stale"] == 2 and stats["n_executed"] == 1


def test_whole_warehouse_one_day_behind_still_scans(scan):
    """Kho trễ cả loạt so với lịch: so với phiên MỚI NHẤT CÓ TRONG KHO."""
    ahead = pd.bdate_range(end=_LAST, periods=40)         # VNINDEX đã có phiên mới
    got, stats = scan({"FPT": (0.5, 1), "VCB": (0.6, 1)}, sessions=ahead)
    assert got == ["VCB", "FPT"] and stats["n_stale"] == 0


def test_one_ticker_ahead_does_not_hide_the_rest(scan):
    """Một mã được nạp lẻ phiên mới, VNINDEX và phần còn lại chưa."""
    upto = pd.bdate_range(end=_LAST - pd.offsets.BDay(1), periods=40)
    got, stats = scan({"AAA": (0.4, 0), "FPT": (0.5, 1), "VCB": (0.6, 1)}, sessions=upto)
    assert got == ["VCB", "FPT", "AAA"] and stats["n_stale"] == 0


def test_strongest_signals_win_not_the_alphabet(scan):
    uni = {t: (0.31, 0) for t in ("AAA", "ABC", "ACB", "ADC", "AGG")}
    got, stats = scan({**uni, "VCB": (0.95, 0), "FPT": (0.95, 0)}, max_recs=3)
    assert got == ["FPT", "VCB", "AAA"]
    assert stats["n_buy"] == 7                     # mọi tín hiệu mua, không chỉ số đã phát


def test_index_is_not_a_tradable_ticker(scan):
    got, _ = scan({"VNINDEX": (0.99, 0), "FPT": (0.5, 0)})
    assert got == ["FPT"]


def test_second_strategy_does_not_supersede_the_first_in_one_run(scan):
    got, _ = scan({"AAA": (0.5, 0), "BBB": (0.5, 0)}, tiers=("short", "position"))
    assert got == ["AAA", "BBB"]
    assert vm.outcome_distribution() == {}         # không lệnh nào bị thay thế
    assert {r["horizon_days"] for r in vm.open_recommendations()} == {5}


# ── Decay: mọi tầng ──────────────────────────────────────────────────────────

def _losing(sid, n=10):
    for k in range(n):
        rid = vm.save_recommendation(ticker=f"P{k}", action="buy", entry=20, tp=22,
                                     sl=19, horizon_days=20, strategy_id=sid)
        vm.close_recommendation(rid, exit_price=19, hit_target="sl")


def test_decay_check_covers_the_position_tier(tmp_path, monkeypatch):
    monkeypatch.setattr(vm, "DB_PATH", tmp_path / "m.db")
    vm.init_db()
    ids = {}
    for tier in ("short", "position"):
        ids[tier] = vm.save_strategy("x", tier, "c", status="active", tier=tier)
        vm.save_backtest(ids[tier], "a", "b", "u", {"n_trades": 50, "win_rate": 0.6,
                                                    "expectancy": 1.0})
    _losing(ids["position"])
    r = vs.check_strategy_decay()
    # tầng nặng nhất nằm ở mức trên cùng (hình dạng cũ), đủ mọi tầng ở "tiers"
    assert (r["strategy_id"], r["state"], r["applied"]) == (ids["position"], "decayed", True)
    assert {t: x["state"] for t, x in r["tiers"].items()} == {
        "short": "insufficient", "position": "decayed"}
    assert vm.get_active_family("position") is None
    assert vm.get_active_family("short")["id"] == ids["short"]


# ── Prompt phân tích một mã: giá kho là NGHÌN đồng ───────────────────────────

class _Agent:
    name, is_available = "a", True

    def __init__(self):
        self.prompts = []

    def generate(self, prompt, max_tokens=0):
        self.prompts.append(prompt)
        return "ĐÁNH GIÁ: MUA\nĐỒNG Ý VỚI STRATEGY: CÓ\nLÝ DO: x", None


@pytest.fixture
def ask(monkeypatch):
    monkeypatch.setattr(vs.mem, "get_active_family", lambda *a, **k: {
        "id": 1, "name": "S", "code": "x", "params_json": "{}"})

    def _ask(ticker, last):
        c = np.linspace(last * 0.9, last, 100)
        df = pd.DataFrame({"time": pd.bdate_range("2026-01-05", periods=100), "open": c,
                           "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6})

        class _Exec:
            @staticmethod
            def run(code, w, params):
                return {"action": "buy", "entry": last, "tp": last * 1.05,
                        "sl": last * 0.97, "confidence": 0.7}

        monkeypatch.setattr(vs, "EXECUTOR", _Exec)
        a = _Agent()
        single = vs.analyze_ticker(a, ticker, df)
        vs.analyze_ticker_consensus([a], ticker, df)
        return single, a.prompts                 # [đơn, vote, đồng thuận]

    return _ask


def test_stock_prices_reach_the_llm_in_dong(ask):
    single, prompts = ask("ZZZ", 26.65)
    assert len(prompts) == 3
    for p in prompts:
        assert "26,650 VND" in p and "27,982 VND" in p      # entry, TP
        assert not re.search(r"\b2[0-9] VND", p)            # "27 VND" của bản cũ
    assert single["entry"] == 26.65                         # UI vẫn nhận nghìn đồng
    assert single["tp"] == pytest.approx(26.65 * 1.05)


def test_index_is_points_not_dong(ask):
    _, prompts = ask("VNINDEX", 1712.34)
    for p in prompts:
        assert "1,712.34 điểm" in p and "1,712,340" not in p


def test_neighbouring_pivots_stay_distinct():
    n = 60
    h = np.full(n, 26.5)
    lo = np.full(n, 26.9)
    h[10], h[11] = 26.85, 27.10
    lo[20], lo[21] = 26.40, 26.15
    df = pd.DataFrame({"high": h, "low": lo})
    line = vs._ticker_pivots(df, 26.65, "ZZZ")
    assert "S2=26,150 | S1=26,400 | R1=26,850 | R2=27,100" in line


# ── Cổng số lệnh đứng TRƯỚC phép chọn best ───────────────────────────────────

class _Named:
    is_available = True

    def __init__(self, name):
        self.name = name


def _bt(exp, n):
    return ({"expectancy": exp, "n_trades": n, "win_rate": 0.6,
             "validation": {"passed": True, "reasons": []}}, "a", "b")


_BY_K = {0: _bt(0.5, 40), 1: _bt(1.5, 40), 2: _bt(4.0, 3)}


@pytest.fixture
def contest(monkeypatch):
    log = []
    monkeypatch.setattr(vs, "_do_backtest", lambda code, p, cfg: _BY_K[p["k"]])
    monkeypatch.setattr(vs.mem, "save_backtest", lambda *a, **k: None)
    monkeypatch.setattr(vs.mem, "update_strategy_params",
                        lambda sid, p, name: log.append(("params", name)))
    monkeypatch.setattr(vs.mem, "save_strategy", lambda **k: 9)
    monkeypatch.setattr(vs.mem, "promote_strategy",
                        lambda sid, retire_others=True: log.append(("promote", sid)))
    monkeypatch.setattr(vs.mem, "update_strategy_status", lambda *a: log.append(a))
    monkeypatch.setattr(vs, "_check_stability", lambda fam: False)
    monkeypatch.setattr(vs, "tune_params", lambda ag, *a, **k: ({"k": int(ag.name)}, None))
    monkeypatch.setattr(vs, "revise_strategy",
                        lambda ag, *a, **k: ("c", {"k": int(ag.name)}, None))
    return log


_ACTIVE = {"id": 5, "code": "x", "params_json": '{"k": 0}', "family_id": "f"}


def test_tune_winner_is_picked_among_candidates_with_enough_trades(contest):
    """Ứng viên 3 lệnh expectancy 4,0 từng thắng phép max rồi bị loại vì mẫu
    mỏng, kéo theo ứng viên 40 lệnh (1,5 > 0,5) bị bỏ."""
    _, out = vs._do_tune([_Named("1"), _Named("2")], dict(_ACTIVE),
                         vs.BacktestConfig(universe=["A"]))
    assert contest == [("params", "1")] and out["expectancy"] == 1.5
    assert out["validation"].get("n_trials") in (None, 2)


def test_revise_winner_is_picked_among_candidates_with_enough_trades(contest):
    _, out = vs._do_revise(_Named("1"), dict(_ACTIVE), vs.BacktestConfig(universe=["A"]),
                           extra_agents=[_Named("2")])
    assert ("promote", 9) in contest and out["revise_winner"] == "1"


def test_cold_start_winner_is_picked_among_candidates_with_enough_trades(contest, monkeypatch):
    monkeypatch.setattr(vs, "generate_strategy",
                        lambda ag, **k: ("c", {"k": int(ag.name)}, None))
    _, out = vs._cold_start(_Named("1"), ["A"], "", vs.BacktestConfig(universe=["A"]),
                            extra_agents=[_Named("2")])
    assert out["cold_start_winner"] == "1"


def test_contest_of_only_thin_candidates_is_still_refused(contest):
    vs._do_revise(_Named("2"), dict(_ACTIVE), vs.BacktestConfig(universe=["A"]))
    assert contest == [(9, "retired")]
