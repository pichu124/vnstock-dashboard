"""Hành vi của vnstock_holdings: mức cắt lỗ qua ngày không hưởng quyền, lệnh cần kiểm lại, tập
trung, ngưỡng, sổ bán. Kho giá và sổ sự kiện là file thật trong tmp_path."""
from __future__ import annotations

import json
from datetime import date, datetime

import pandas as pd
import pytest

import vnstock_basis_guard as bg
import vnstock_events as ev
import vnstock_holdings as h
import vnstock_parquet_io as pio
import vnstock_strategy as vs

D = date.fromisoformat
NOW = datetime(2026, 12, 24, 19, 2, 11)
BONUS = "Phát hành cổ phiếu - Cổ phiếu thưởng tỉ lệ 50.0%"


@pytest.fixture(autouse=True)
def _fast_and_isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(h, "_READ_PAUSE", 0)
    monkeypatch.setattr(pio, "_REPLACE_BACKOFF", 0)
    monkeypatch.setattr(vs, "_SIZING_CONFIG", tmp_path / "_meta" / "sizing_config.json")


def _prices(wh, ticker, closes: dict, volume=100_000):
    d = wh / "prices" / f"ticker={ticker}" / "year=2026"
    d.mkdir(parents=True, exist_ok=True)
    c = list(closes.values())
    pd.DataFrame({"time": pd.to_datetime(list(closes)), "open": c, "high": c, "low": c, "close": c,
                  "volume": volume}).astype({"close": "float32"}).to_parquet(d / "prices.parquet")


def _events(*rows):
    (ev._META / ev._LEDGER_NAME).write_text(json.dumps(
        {"events": [{"ticker": t, "ex_date": d, "title": x} for t, d, x in rows]}), encoding="utf-8")


def _lot(ticker="GMD", qty=1000, price=80_000.0, day="2026-09-01"):
    return {"ticker": ticker, "quantity": qty, "buy_price": price, "buy_date": day}


def _plan(stop=78_000.0, set_on="2026-10-02", anchor=("2026-10-01", 90.0), **kw):
    return {"stop": stop, "set_on": set_on,
            "anchor": {"date": anchor[0], "close": anchor[1]} if anchor else None,
            "reason": "", "order_placed": False, "order_on": None, "order_expires": None, **kw}


def _alerts(wh, plan, session, lots=None, ticker="GMD"):
    s = D(session)
    return h.plan_alerts(ticker, plan, h.effective_stop(ticker, plan, s, wh),
                         h.quote(ticker, wh, s), s, lots or [_lot(ticker)])


def _kinds(rows):
    return [r["kind"] for r in rows]


# ── Đọc / ghi ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name,load", [
    ("portfolio", h.load_positions), ("holding_plans", h.load_plans),
    ("holding_limits", h.load_limits), ("sales_history", h.load_sales)])
def test_missing_is_empty_but_corrupt_raises(tmp_path, name, load):
    assert not (load(tmp_path) or {}).__contains__("SSI")
    p = tmp_path / "_meta" / f"{name}.json"
    p.parent.mkdir()
    for bad in ("", "{not json", "null", "7"):
        p.write_text(bad)
        with pytest.raises(ValueError):
            load(tmp_path)


def test_file_locked_for_a_moment_is_retried(tmp_path, monkeypatch):
    h.save_positions(tmp_path, [_lot()])
    real, calls = h.Path.read_text, []

    def flaky(self, *a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise PermissionError("Dropbox đang giữ file")
        return real(self, *a, **k)
    monkeypatch.setattr(h.Path, "read_text", flaky)
    assert h.load_positions(tmp_path) == [_lot()]


def test_file_locked_for_good_raises(tmp_path, monkeypatch):
    h.save_positions(tmp_path, [_lot()])

    def locked(self, *a, **k):
        raise PermissionError("khoá")
    monkeypatch.setattr(h.Path, "read_text", locked)
    with pytest.raises(PermissionError):
        h.load_positions(tmp_path)


def test_one_malformed_plan_is_not_silently_dropped(tmp_path):
    p = tmp_path / "_meta" / "holding_plans.json"
    p.parent.mkdir()
    p.write_text(json.dumps({"schema": 1, "plans": {"SSI": {"stop": "abc", "set_on": "2026-12-02"}}}))
    with pytest.raises(ValueError, match="SSI"):
        h.load_plans(tmp_path)


def test_save_plan_keeps_other_tickers_and_refuses_stale(tmp_path):
    a, b = _plan(), _plan(stop=20_000.0)
    h.save_plan(tmp_path, "GMD", a, None)
    h.save_plan(tmp_path, "ssi", b, None)
    assert h.load_plans(tmp_path) == {"GMD": a, "SSI": b}
    with pytest.raises(h.StaleWrite):
        h.save_plan(tmp_path, "GMD", b, None)           # trang vẽ lúc chưa có kế hoạch
    assert h.load_plans(tmp_path)["GMD"] == a
    h.save_plan(tmp_path, "GMD", None, a)
    assert h.load_plans(tmp_path) == {"SSI": b}


def test_conflicted_copies_named(tmp_path):
    meta = tmp_path / "_meta"
    assert h.conflicted_copies(tmp_path) == []
    meta.mkdir()
    for n in ("portfolio.json", "portfolio (PICHU's conflicted copy 2026-12-24).json",
              "holding_plans (CFA conflicted copy 2026-12-24).json",
              "market_overview (PICHU's conflicted copy 2026-12-24).json"):
        (meta / n).write_text("[]")
    assert h.conflicted_copies(tmp_path) == [
        "holding_plans (CFA conflicted copy 2026-12-24).json",
        "portfolio (PICHU's conflicted copy 2026-12-24).json"]


# ── Giá kho ──────────────────────────────────────────────────────────────────

def test_quote_reads_up_to_the_session_only(tmp_path):
    _prices(tmp_path, "SSI", {"2026-12-22": 24.6, "2026-12-23": 24.0, "2026-12-24": 23.9})
    q = h.quote("SSI", tmp_path, D("2026-12-23"))
    assert q == {"last_date": D("2026-12-23"), "close": 24.0, "prev_date": D("2026-12-22"),
                 "prev_close": 24.6, "adv20": 100_000}
    assert h.quote("SSI", tmp_path, D("2026-12-21")) is None
    assert h.quote("ZZZ", tmp_path, D("2026-12-23")) is None


# ── Mức cắt qua ngày không hưởng quyền ───────────────────────────────────────

def test_no_event_keeps_the_stop(tmp_path):
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-08": 77.9})
    e = h.effective_stop("GMD", _plan(), D("2026-10-08"), tmp_path)
    assert (e["status"], e["stop"], e["note"]) == ("ok", 78_000, "")


def test_rebased_warehouse_restates_by_the_measured_factor(tmp_path):
    """Thưởng 50%, kho đã rebase: 78,000 → 52,000."""
    _prices(tmp_path, "GMD", {"2026-10-01": 60.0, "2026-10-08": 53.0})
    _events(("GMD", "2026-10-07", BONUS))
    e = h.effective_stop("GMD", _plan(), D("2026-10-08"), tmp_path)
    assert (e["status"], e["stop"], e["original"]) == ("ok", 52_000, 78_000)
    assert e["note"] == "đã quy đổi theo quyền 07/10" and e["days"] == [D("2026-10-07")]


def test_rebased_warehouse_without_a_known_event_never_lowers_the_level(tmp_path):
    """Không biết ngày quyền nào thì không biết mức được gõ theo giá TRƯỚC hay SAU quyền: so với
    mức cao hơn, nói cả hai số và nhờ xác nhận."""
    _prices(tmp_path, "GMD", {"2026-10-01": 60.0, "2026-10-08": 53.0})
    e = h.effective_stop("GMD", _plan(), D("2026-10-08"), tmp_path)
    assert (e["status"], e["stop"], e["original"], e["review"]) == ("ok", 78_000, 78_000, True)
    assert "giá quá khứ trong kho đã điều chỉnh" in e["note"]
    assert "78.00 hay 52.00" in e["note"] and "lưu lại mức để xác nhận theo giá hôm nay" in e["note"]
    assert len(e["note"]) <= 120                          # tin tối cắt lý do ở 120 ký tự
    below = _alerts(tmp_path, _plan(), "2026-10-08")[0]
    assert (below["kind"], below["note"]) == ("below", e["note"])
    _prices(tmp_path, "GMD", {"2026-10-01": 180.0, "2026-10-08": 170.0})      # kho được trả về giá cũ
    e = h.effective_stop("GMD", _plan(), D("2026-10-08"), tmp_path)
    assert e["stop"] == 156_000 and e["review"] and "156.00 hay 78.00" in e["note"]


def test_level_typed_on_the_exdate_before_the_calendar_knew(tmp_path):
    """Mua GMD đúng ngày thưởng 50%, gõ mức 55,000 theo giá SAU quyền; sổ chưa có sự kiện. Kho tự
    chữa tối đó không được kéo mức xuống 36,667 rồi im khi giá đóng cửa 53.00. Lưu lại là hết hỏi."""
    _prices(tmp_path, "GMD", {"2026-12-22": 89.0, "2026-12-23": 90.0})
    today, lots = D("2026-12-24"), [_lot(day="2026-12-24")]
    form = dict(reason="", order_placed=False, order_expires=None, today=today)
    p = h.make_plan(None, stop=55_000.0, shown_stop=None, restate_ok=True,
                    anchor=h.plan_anchor("GMD", tmp_path, today), **form)
    _prices(tmp_path, "GMD", {"2026-12-22": 89 / 1.5, "2026-12-23": 60.0, "2026-12-24": 53.0})
    below = _alerts(tmp_path, p, "2026-12-24", lots)[0]
    assert (below["kind"], below["stop"]) == ("below", 55_000) and "55.00 hay 36.667" in below["note"]
    e = h.effective_stop("GMD", p, today, tmp_path)
    p = h.make_plan(p, stop=e["stop"], shown_stop=e["stop"], restate_ok=not e["review"],
                    anchor=h.plan_anchor("GMD", tmp_path, today), **form)
    e = h.effective_stop("GMD", p, today, tmp_path)
    assert (e["stop"], e["review"], e["note"]) == (55_000, False, "")


def test_not_yet_rebased_restates_from_the_title(tmp_path):
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-07": 60.0})
    _events(("GMD", "2026-10-07", BONUS))
    assert h.effective_stop("GMD", _plan(), D("2026-10-06"), tmp_path)["stop"] == 78_000
    e = h.effective_stop("GMD", _plan(), D("2026-10-07"), tmp_path)
    assert e["stop"] == 52_000 and _kinds(_alerts(tmp_path, _plan(), "2026-10-07")) == ["no_order"]


def test_second_event_not_yet_in_the_warehouse_factor(tmp_path):
    """Kho đã rebase cho sự kiện đầu; tối GDKHQ thứ hai phải trừ tiếp bằng tiêu đề, không
    thì giá sau quyền nằm dưới mức cắt cũ và báo động giả."""
    _prices(tmp_path, "GMD", {"2026-10-01": 60.0, "2026-12-01": 45.0})
    _events(("GMD", "2026-10-07", BONUS), ("GMD", "2026-12-01", "Thưởng cổ phiếu, tỷ lệ 10:3"))
    e = h.effective_stop("GMD", _plan(), D("2026-12-01"), tmp_path)
    assert e["stop"] == 40_000 and e["note"] == "đã quy đổi theo quyền 07/10, 01/12"
    _prices(tmp_path, "GMD", {"2026-10-01": 90 / 1.5 / 1.3, "2026-12-01": 45.0})   # đã rebase cả hai
    assert h.effective_stop("GMD", _plan(), D("2026-12-01"), tmp_path)["stop"] == 40_000


CASH = "Trả cổ tức bằng tiền mặt, tỷ lệ 30%"             # 3,000 đồng


def test_cash_is_measured_against_the_price_of_that_day(tmp_path):
    """Neo lúc giá 50, cổ tức 3,000 đồng khi giá đã 90 (kho đã điều chỉnh), thưởng 50% đúng phiên này
    (kho chưa). So với giá lúc neo thì không khớp sự kiện nào và mức dừng ở 72,500."""
    f = 1 - 3 / 90
    _prices(tmp_path, "GMD", {"2026-10-01": 50 * f, "2026-11-09": 90 * f, "2026-12-23": 88.0,
                              "2026-12-24": 58.0})
    _events(("GMD", "2026-11-10", CASH), ("GMD", "2026-12-24", BONUS))
    p = _plan(stop=75_000.0, anchor=("2026-10-01", 50.0))
    e = h.effective_stop("GMD", p, D("2026-12-24"), tmp_path)
    assert (e["stop"], e["review"], e["note"]) == (48_333, False, "đã quy đổi theo quyền 10/11, 24/12")
    assert _kinds(_alerts(tmp_path, p, "2026-12-24")) == ["no_order"]
    # Kho đã điều chỉnh cho cả hai: cổ tức 3,000 đồng giờ đứng cạnh giá đã chia 1.5
    _prices(tmp_path, "GMD", {"2026-10-01": 50 * f / 1.5, "2026-11-09": 58.0, "2026-12-23": 88 / 1.5,
                              "2026-12-24": 58.0})
    e = h.effective_stop("GMD", p, D("2026-12-24"), tmp_path)
    assert (e["stop"], e["review"], e["note"]) == (48_333, False, "đã quy đổi theo quyền 10/11, 24/12")


def test_cash_level_is_the_same_before_and_after_the_warehouse_adjusts(tmp_path):
    """Cổ tức 3,000 đồng khi giá 15.00: kho nhân giá cũ với 12/15. Tối đầu mà trừ thẳng 3,000 vào mức
    14,000 thì ra 11,000, thấp hơn 1.8% trong im lặng, rồi hôm sau kho điều chỉnh mức lại tự đổi."""
    _events(("GMD", "2026-11-10", CASH))
    p = _plan(stop=14_000.0, anchor=("2026-10-01", 14.5))
    for f in (1, 12 / 15):
        _prices(tmp_path, "GMD", {"2026-10-01": 14.5 * f, "2026-11-09": 15 * f, "2026-11-10": 11.1})
        e = h.effective_stop("GMD", p, D("2026-11-10"), tmp_path)
        assert (e["stop"], e["review"]) == (11_200, False)
        assert _kinds(_alerts(tmp_path, p, "2026-11-10")) == ["below", "no_order"]


def test_the_other_reading_of_a_cash_dividend_is_offered_beside_the_stop(tmp_path):
    """Trừ phần trăm ra 11,200, trừ thẳng 3,000 đồng ra 11,000. Mức cắt lỗ vẫn là số cao."""
    _events(("GMD", "2026-11-10", CASH))
    _prices(tmp_path, "GMD", {"2026-10-01": 14.5, "2026-11-09": 15.0, "2026-11-10": 11.1})
    e = h.effective_stop("GMD", _plan(stop=14_000.0, anchor=("2026-10-01", 14.5)), D("2026-11-10"), tmp_path)
    assert (e["stop"], e["low"]) == (11_200, 11_000)
    assert h.effective_stop("GMD", None, D("2026-11-10"), tmp_path)["low"] is None


def test_a_close_exactly_at_the_restated_stop_is_not_below_it(tmp_path):
    """Kho làm tròn giá tới 10 đồng: 42.70 chia 1.5 thành 28.47, hệ số đo được kéo mức 30,000 lên 30,004."""
    _events(("GMD", "2026-10-07", BONUS))
    _prices(tmp_path, "GMD", {"2026-10-01": 28.47, "2026-10-07": 30.0})
    p = _plan(stop=45_000.0, anchor=("2026-10-01", 42.7))
    e = h.effective_stop("GMD", p, D("2026-10-07"), tmp_path)
    assert (e["stop"], e["note"]) == (30_000, "đã quy đổi theo quyền 07/10")
    assert _kinds(_alerts(tmp_path, p, "2026-10-07")) == ["no_order"]


@pytest.mark.parametrize("before,stop", [(15.0, 11_200), (12.0, 11_000)])
def test_cash_level_without_an_anchor_takes_the_higher_reading(tmp_path, before, stop):
    """Không có neo thì không biết 12.00 là giá đã trừ cổ tức hay chưa: trừ phần trăm theo giá đó ra
    10,500, trừ thẳng ra 11,000. So với mức cao hơn."""
    _events(("GMD", "2026-11-10", CASH))
    _prices(tmp_path, "GMD", {"2026-11-09": before, "2026-11-10": 11.5})
    e = h.effective_stop("GMD", _plan(stop=14_000.0, anchor=None), D("2026-11-10"), tmp_path)
    assert (e["status"], e["stop"], e["review"]) == ("ok", stop, False)


@pytest.mark.parametrize("events,days", [
    ([("2026-11-10", "Quyền mua cổ phiếu, tỷ lệ 5:1"), ("2026-12-24", BONUS)], "10/11, 24/12"),
    ([("2026-11-10", "Quyền mua cổ phiếu, tỷ lệ 5:1")], "10/11"),
    ([("2026-11-10", "Thưởng cổ phiếu, tỷ lệ 10:7")], "10/11")])
def test_factor_that_no_title_explains_is_compared_with_the_higher_level(tmp_path, events, days):
    """Giá 70.00 nằm giữa hai mức có thể đúng (75.00 và 66.667): so với mức thấp là câm mất cảnh báo."""
    _prices(tmp_path, "GMD", {"2026-10-01": 80.0, "2026-12-23": 72.0, "2026-12-24": 70.0})
    _events(*(("GMD", d, t) for d, t in events))
    p = _plan(stop=75_000.0)
    e = h.effective_stop("GMD", p, D("2026-12-24"), tmp_path)
    assert (e["status"], e["stop"], e["review"]) == ("ok", 75_000, True)
    assert e["note"].startswith("chưa rõ mức đúng là 75.00 hay 66.667, lưu lại mức để xác nhận")
    assert f"quyền {days}" in e["note"] and "đã quy đổi theo" not in e["note"]
    below = _alerts(tmp_path, p, "2026-12-24")[0]
    assert (below["kind"], below["stop"], below["note"]) == ("below", 75_000, e["note"])


def test_a_later_small_dividend_does_not_switch_off_a_firing_alarm(tmp_path):
    """Thưởng 50% ngày 24/11 app không hề biết, mức 55,000 gõ theo giá sau quyền và đang báo thủng. Cổ
    tức 500 đồng ngày 11/12 app biết: không được kéo mức xuống 36.321 rồi im."""
    p = _plan(stop=55_000.0, set_on="2026-11-24", anchor=("2026-11-23", 90.0))
    lots = [_lot(day="2026-11-24")]
    _prices(tmp_path, "GMD", {"2026-11-23": 60.0, "2026-12-10": 53.0})
    assert _alerts(tmp_path, p, "2026-12-10", lots)[0]["stop"] == 55_000
    f = 1 - 0.5 / 53
    _prices(tmp_path, "GMD", {"2026-11-23": 60 * f, "2026-12-10": 53 * f, "2026-12-11": 52.0})
    _events(("GMD", "2026-12-11", "Trả cổ tức bằng tiền mặt, tỷ lệ 5%"))
    below = _alerts(tmp_path, p, "2026-12-11", lots)[0]
    assert (below["kind"], below["stop"]) == ("below", 55_000) and "55.00 hay 36.321" in below["note"]


SAME = [(BONUS, "Thưởng cổ phiếu, tỷ lệ 100:50"), (BONUS, "Phát hành cổ phiếu - Cổ phiếu thưởng tỉ lệ 50%")]


@pytest.mark.parametrize("titles", SAME)
def test_one_event_listed_twice_is_applied_once_and_asked_about(tmp_path, titles):
    """Hai dòng 50% cùng ngày: một quyền bị ghi hai lần (52.00) hay hai quyền thật (39.00)? Không biết."""
    _events(*(("GMD", "2026-10-07", t) for t in titles))
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-07": 45.0})             # kho chưa điều chỉnh
    e = h.effective_stop("GMD", _plan(), D("2026-10-07"), tmp_path)
    assert (e["status"], e["stop"], e["review"]) == ("ok", 52_000, True)
    assert e["note"].startswith("chưa rõ mức đúng là 52.00 hay 39.00, lưu lại mức để xác nhận")
    assert "quyền 07/10" in e["note"]
    assert _kinds(_alerts(tmp_path, _plan(), "2026-10-07")) == ["below", "no_order"]


def test_repeated_line_beside_an_unreadable_right_does_not_offer_two_equal_levels(tmp_path):
    _events(*(("GMD", "2026-10-07", t) for t in (*SAME[0], "Quyền mua cổ phiếu, tỷ lệ 5:1")))
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-07": 45.0})
    e = h.effective_stop("GMD", _plan(), D("2026-10-07"), tmp_path)
    assert (e["stop"], e["review"]) == (78_000, True)
    assert e["note"] == "có sự kiện 07/10 app không đọc được tỉ lệ, xem lại mức này"


@pytest.mark.parametrize("old_close,stop", [(60.0, 52_000), (45.0, 39_000)])
def test_the_warehouse_tells_whether_the_repeated_line_was_one_event(tmp_path, old_close, stop):
    """Kho đã chia: 90 → 60 là một quyền, 90 → 45 là hai. Đo được thì không cần hỏi."""
    _events(*(("GMD", "2026-10-07", t) for t in SAME[0]))
    _prices(tmp_path, "GMD", {"2026-10-01": old_close, "2026-10-07": 45.0})
    e = h.effective_stop("GMD", _plan(), D("2026-10-07"), tmp_path)
    assert (e["stop"], e["review"], e["note"]) == (stop, False, "đã quy đổi theo quyền 07/10")


def test_two_different_ratios_on_one_day_are_still_added(tmp_path):
    _events(("GMD", "2026-10-07", "Trả cổ tức bằng cổ phiếu, tỷ lệ 20:1"),
            ("GMD", "2026-10-07", "Thưởng cổ phiếu, tỷ lệ 5:2"))
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-07": 62.0})
    e = h.effective_stop("GMD", _plan(), D("2026-10-07"), tmp_path)
    assert (e["stop"], e["review"]) == (round(78_000 / 1.45), False)


def test_warehouse_already_restated_for_an_exdate_after_the_compared_session(tmp_path):
    """Cập nhật giá giữa phiên GDKHQ: trang còn so với phiên hôm trước nhưng cả chuỗi giá đã chia rồi."""
    _prices(tmp_path, "GMD", {"2026-10-01": 60.0, "2026-10-06": 57.0, "2026-10-07": 56.0})
    _events(("GMD", "2026-10-07", BONUS))
    e = h.effective_stop("GMD", _plan(), D("2026-10-06"), tmp_path)
    assert (e["stop"], e["review"]) == (52_000, False)
    on = _plan(order_placed=True, order_on="2026-10-02")
    assert _kinds(_alerts(tmp_path, on, "2026-10-06")) == ["recheck_order"]


@pytest.mark.parametrize("title", [
    "Phát hành cổ phiếu ESOP", "Phát hành riêng lẻ 5,000,000 CP", "Quyền mua cổ phiếu, tỷ lệ 5:1",
    # Sổ sự kiện cắt tiêu đề ở 90 ký tự: "100:15" có thể chỉ còn "100:1"
    f"{'Trả cổ tức bằng cổ phiếu cho cổ đông hiện hữu ':.<77}, tỷ lệ 100:1"])
def test_unreadable_event_never_silences_the_stop(tmp_path, title):
    assert len(title) <= 90
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-08": 77.9})
    _events(("GMD", "2026-10-07", title))
    e = h.effective_stop("GMD", _plan(), D("2026-10-08"), tmp_path)
    assert (e["status"], e["stop"], e["review"]) == ("ok", 78_000, True)
    assert "07/10 app không đọc được tỉ lệ, xem lại mức này" in e["note"]
    assert "below" in _kinds(_alerts(tmp_path, _plan(), "2026-10-08"))


@pytest.mark.parametrize("title", [
    "Niêm yết thêm 5,000,000 CP", "Chuyển sàn giao dịch từ HNX sang HOSE",
    # Cổ phiếu thưởng tháng trước nay mới được niêm yết: giá đã đổi từ ngày không hưởng quyền rồi
    "Niêm yết bổ sung cổ phiếu thưởng tỉ lệ 50.0%"])
def test_listing_and_exchange_moves_are_not_an_ex_date(tmp_path, title):
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-08": 77.9})
    _events(("GMD", "2026-10-07", title))
    p = _plan(order_placed=True, order_on="2026-10-02")
    e = h.effective_stop("GMD", p, D("2026-10-08"), tmp_path)
    assert (e["stop"], e["review"], e["note"]) == (78_000, False, "")
    assert _kinds(_alerts(tmp_path, p, "2026-10-08")) == ["below"]


def test_anchor_bar_gone_is_unknown_not_ok(tmp_path):
    _prices(tmp_path, "GMD", {"2026-10-08": 50.0})
    e = h.effective_stop("GMD", _plan(), D("2026-10-08"), tmp_path)
    assert (e["status"], e["stop"], e["original"]) == ("unknown", None, 78_000) and "01/10" in e["note"]
    assert _kinds(_alerts(tmp_path, _plan(), "2026-10-08")) == ["unknown", "no_order"]


def test_plan_without_anchor_counts_events_after_set_on(tmp_path):
    _prices(tmp_path, "GMD", {"2026-10-08": 53.0})
    _events(("GMD", "2026-10-02", BONUS), ("GMD", "2026-10-07", BONUS))
    e = h.effective_stop("GMD", _plan(anchor=None), D("2026-10-08"), tmp_path)
    assert e["stop"] == 52_000 and e["days"] == [D("2026-10-07")]


def test_event_learnt_after_saving_does_not_restate_a_post_event_level(tmp_path):
    """Gõ 50,000 đúng ngày GDKHQ khi sổ sự kiện chưa biết mã này ⇒ neo là giá TRƯỚC quyền. Sổ
    cập nhật và kho rebase sau đó không được kéo mức xuống 33,333."""
    _prices(tmp_path, "GMD", {"2026-10-01": 60.0, "2026-10-08": 53.0})
    p = _plan(stop=50_000.0, set_on="2026-10-02", anchor=("2026-10-01", 90.0))
    _events(("GMD", "2026-10-02", BONUS))
    e = h.effective_stop("GMD", p, D("2026-10-08"), tmp_path)
    assert (e["status"], e["stop"], e["days"]) == ("ok", 50_000, [])


def test_no_plan_or_no_level_is_none(tmp_path):
    for p in (None, _plan(stop=None, anchor=None)):
        assert h.effective_stop("GMD", p, D("2026-10-08"), tmp_path)["status"] == "none"


def test_anchor_is_the_bar_before_and_drops_when_an_event_sits_between(tmp_path):
    _prices(tmp_path, "GMD", {"2026-10-05": 91.0, "2026-10-06": 90.0, "2026-10-07": 60.0})
    assert h.plan_anchor("GMD", tmp_path, D("2026-10-07")) == {"date": "2026-10-06", "close": 90.0}
    _events(("GMD", "2026-10-07", BONUS))
    assert h.plan_anchor("GMD", tmp_path, D("2026-10-07")) is None      # gõ theo giá SAU quyền
    assert h.plan_anchor("GMD", tmp_path, D("2026-10-08")) == {"date": "2026-10-07", "close": 60.0}
    assert h.plan_anchor("ZZZ", tmp_path, D("2026-10-08")) is None


def test_no_anchor_on_prices_that_may_be_on_the_old_basis(tmp_path):
    """Mã đang bị cách ly thì kho đứng ở cơ sở giá cũ, còn mức vừa gõ theo giá hôm nay."""
    _prices(tmp_path, "GMD", {"2026-12-10": 89.0, "2026-12-11": 90.0})
    assert h.plan_anchor("GMD", tmp_path, D("2026-12-21")) == {"date": "2026-12-11", "close": 90.0}
    assert h.plan_anchor("GMD", tmp_path, D("2026-12-22")) is None           # bar cuối quá 10 ngày
    bg.record_drift(tmp_path, "SSI", {"ratio": 1.5, "pct": 50.0, "n": 8})
    assert h.plan_anchor("GMD", tmp_path, D("2026-12-21")) is not None       # mã khác bị cách ly
    bg.record_drift(tmp_path, "GMD", {"ratio": 1.5, "pct": 50.0, "n": 8})
    assert h.plan_anchor("GMD", tmp_path, D("2026-12-21")) is None
    bg.pending_path(tmp_path).write_text("{hỏng", encoding="utf-8")          # không biết ⇒ không neo
    assert h.plan_anchor("GMD", tmp_path, D("2026-12-21")) is None


@pytest.mark.parametrize("marker", [
    {"covered_session": "2026-12-18"},                                      # máy tắt tối 21/12
    {"covered_session": "2026-12-21", "failed_tickers": ["GMD"]}])           # nguồn lỗi đúng mã này
def test_a_bar_left_at_midday_is_not_an_anchor(tmp_path, marker):
    """📥 lúc 14:00 ngày 21/12 để lại 24.60, giá đóng cửa thật là 25.20: neo vào 24.60 thì khi giá thật về, app
    tưởng kho đã điều chỉnh giá cũ và so với mức 25.507 người dùng không hề đặt."""
    (tmp_path / "_meta").mkdir()
    (tmp_path / "_meta" / "pipeline_status.json").write_text(json.dumps({"updater": marker}))
    bars, today = {"2026-12-17": 25.0, "2026-12-18": 25.0}, D("2026-12-22")
    _prices(tmp_path, "GMD", {**bars, "2026-12-21": 24.6})
    anchor = h.plan_anchor("GMD", tmp_path, today)
    assert anchor == {"date": "2026-12-18", "close": 25.0}
    plan = h.make_plan(None, stop=24_900.0, shown_stop=None, reason="", order_placed=False, order_expires=None,
                       today=today, anchor=anchor, restate_ok=True)
    _prices(tmp_path, "GMD", {**bars, "2026-12-21": 25.2, "2026-12-22": 25.1})
    e = h.effective_stop("GMD", plan, today, tmp_path)
    assert (e["stop"], e["review"], e["note"]) == (24_900, False, "")
    # Có bar sau nó thì bar 21/12 đã được lấy lại: neo được, kể cả khi marker chưa dời.
    assert h.plan_anchor("GMD", tmp_path, today) == {"date": "2026-12-21", "close": 25.2}


def test_the_bar_before_a_midday_bar_is_no_anchor_across_an_ex_date(tmp_path):
    (tmp_path / "_meta").mkdir()
    (tmp_path / "_meta" / "pipeline_status.json").write_text(json.dumps({"updater": {"covered_session": "2026-12-18"}}))
    _prices(tmp_path, "GMD", {"2026-12-18": 90.0, "2026-12-21": 60.0})
    _events(("GMD", "2026-12-21", BONUS))
    assert h.plan_anchor("GMD", tmp_path, D("2026-12-22")) is None


# ── make_plan / plan_active ──────────────────────────────────────────────────

def _make(old, **kw):
    a = dict(stop=78_000, shown_stop=78_000, reason="thủng nền", order_placed=False,
             order_expires=None, today=D("2026-10-20"), anchor={"date": "2026-10-19", "close": 55.0},
             restate_ok=True)
    return h.make_plan(old, **{**a, **kw})


def test_saving_the_shown_level_does_not_restate_twice():
    p = _make(_plan(), stop=52_000.0, shown_stop=52_000.4)
    assert (p["stop"], p["set_on"], p["anchor"]["close"]) == (78_000, "2026-10-02", 90.0)
    assert p["reason"] == "thủng nền"


@pytest.mark.parametrize("kw", [{"stop": 50_000}, {"restate_ok": False}])
def test_new_level_or_confirmed_level_gets_a_new_date_and_anchor(kw):
    p = _make(_plan(), **kw)
    assert (p["set_on"], p["anchor"]["close"]) == ("2026-10-20", 55.0)
    assert p["stop"] == kw.get("stop", 78_000)


def test_empty_form_deletes_the_plan_and_reason_alone_keeps_it():
    assert _make(_plan(), stop=0, reason="  ") is None
    assert _make(None, stop=None, shown_stop=None, reason=" giữ \n dài hạn ") == {
        "stop": None, "set_on": "2026-10-20", "anchor": None, "reason": "giữ dài hạn",
        "order_placed": False, "order_on": None, "order_expires": None}


def test_order_date_follows_the_tick():
    old = _plan(order_placed=True, order_on="2026-10-02", order_expires="2026-11-30")
    tick = dict(order_placed=True, order_expires=D("2026-12-31"))
    assert _make(_plan(), **tick)["order_on"] == "2026-10-20"                       # tick mới
    kept = _make(old, **tick)
    assert (kept["order_on"], kept["order_expires"]) == ("2026-10-02", "2026-12-31")
    assert _make(old, stop=50_000, **tick)["order_on"] is None                      # mức đổi
    assert _make(old, order_recheck=True, **tick)["order_on"] == "2026-10-20"       # tick lại
    assert _make({**old, "order_on": None}, **tick)["order_on"] == "2026-10-20"
    off = _make(old)
    assert (off["order_placed"], off["order_on"], off["order_expires"]) == (False, None, None)


def test_order_quantity_is_remembered_with_the_tick():
    tick = dict(order_placed=True, order_expires=None)
    p = _make(_plan(), held_qty=1000, **tick)
    assert (p["order_on"], p["order_qty"]) == ("2026-10-20", 1000)                   # tick mới
    assert _make(p, shown_stop=78_000, held_qty=1500, **tick)["order_qty"] == 1000   # sửa lý do: lệnh cũ
    again = _make(p, order_recheck=True, held_qty=1500, **tick)
    assert again["order_qty"] == 1500                                                # tick lại
    changed = _make(p, stop=50_000, held_qty=1500, **tick)
    assert changed["order_on"] is None and "order_qty" not in changed
    assert "order_qty" not in _make(p, held_qty=1500)                                # bỏ tick
    old = _plan(order_placed=True, order_on="2026-10-02")
    assert "order_qty" not in _make(old, held_qty=1500, **tick)     # không rõ lúc đó giữ bao nhiêu
    assert "order_qty" not in _make(_plan(), **tick)


def test_plan_from_a_previous_holding_is_not_active():
    p = _plan(set_on="2026-10-02")
    assert h.plan_active(p, [_lot(day="2026-10-02")])            # đặt cùng ngày mua
    assert h.plan_active(p, [_lot(day="2026-11-01"), _lot(day="2026-09-01")])
    assert not h.plan_active(p, [_lot(day="2026-10-03")])        # bán hết rồi mua lại
    assert not h.plan_active(p, []) and not h.plan_active(None, [_lot()])
    assert h.plan_active(p, [_lot(day="")])                      # thiếu ngày mua ⇒ vẫn canh


# ── plan_alerts ──────────────────────────────────────────────────────────────

def test_below_only_when_strictly_below(tmp_path):
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-07": 78.0, "2026-10-08": 77.99})
    assert _kinds(_alerts(tmp_path, _plan(), "2026-10-07")) == ["no_order"]
    row = _alerts(tmp_path, _plan(reason="thủng nền"), "2026-10-08")[0]
    assert row["kind"] == "below" and row["reason"] == "thủng nền"
    assert row["text"] == "đóng cửa 77.99, dưới mức cắt lỗ 78.00 bạn đặt ngày 02/10"


def test_missing_session_bar_is_reported_not_compared(tmp_path):
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-07": 70.0})
    row = _alerts(tmp_path, _plan(), "2026-10-08")[0]
    assert row["kind"] == "no_bar_stop" and row["text"] == "giá mới nhất trong kho là ngày 07/10"


def test_hnx_halt_reason_and_order_recheck_after_the_move(tmp_path):
    _prices(tmp_path, "SHS", {"2026-12-01": 25.0, "2026-12-23": 25.0, "2026-12-28": 25.0})
    p = _plan(stop=20_000.0, set_on="2026-12-02", anchor=("2026-12-01", 25.0), order_placed=True,
              order_on="2026-12-02")
    lots = [_lot("SHS", day="2026-11-01")]
    halted = _alerts(tmp_path, p, "2026-12-24", lots, "SHS")
    assert [(r["kind"], r["text"]) for r in halted] == [
        ("no_bar_stop", "nghỉ giao dịch 24–25/12 để sang HOSE")]
    moved = _alerts(tmp_path, p, "2026-12-28", lots, "SHS")
    assert [(r["kind"], r["text"]) for r in moved] == [("recheck_order", "đã chuyển sang HOSE 28/12")]
    assert _alerts(tmp_path, {**p, "order_on": "2026-12-28"}, "2026-12-28", lots, "SHS") == []


def test_order_states(tmp_path):
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-20": 85.0})
    on = dict(order_placed=True, order_on="2026-10-02")

    def kinds(lots=None, **kw):
        return _kinds(_alerts(tmp_path, _plan(**{**on, **kw}), "2026-10-20", lots))
    assert kinds() == [] and kinds(order_expires="2026-10-24") == []
    assert kinds(order_expires="2026-10-23") == ["expiring"]
    assert kinds(order_expires="2026-10-20") == ["no_order"]                # hết hạn đúng phiên
    assert kinds(order_on=None) == ["recheck_order"]
    assert kinds(order_on=None, order_expires="2026-10-20") == ["no_order"]
    assert kinds([_lot(), _lot(day="2026-10-10")]) == ["recheck_order"]     # mua thêm sau khi đặt
    assert kinds([_lot(), _lot(day="2026-10-02")]) == []
    assert kinds(order_placed=False) == ["no_order"]


def test_order_needs_recheck_when_the_quantity_differs(tmp_path):
    """Bán bớt, mua thêm cùng ngày đặt lệnh, nhập muộn lô có ngày mua lùi: luật ngày không thấy ca nào."""
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-20": 85.0})
    p = _plan(order_placed=True, order_on="2026-10-02", order_qty=1000)

    def rows(*lots, plan=p):
        return [(r["kind"], r["text"]) for r in _alerts(tmp_path, plan, "2026-10-20", list(lots))]
    differs = [("recheck_order", "số lượng đang giữ đã khác lúc đặt lệnh")]
    assert rows(_lot()) == [] and rows(_lot(qty=400), _lot(qty=600)) == []
    assert rows(_lot(qty=500)) == differs
    assert rows(_lot(), _lot(qty=5000, day="2026-10-02")) == differs
    assert rows(_lot(), _lot(qty=5000, day="2026-08-01")) == differs
    assert rows(_lot(qty=400), _lot(qty=600, day="2026-10-10")) == []     # tổng vẫn đúng số đã đặt
    old = {k: v for k, v in p.items() if k != "order_qty"}                # kế hoạch lưu trước khi có số này
    assert rows(_lot(qty=500), plan=old) == []
    assert rows(_lot(), _lot(day="2026-10-10"), plan=old) == [
        ("recheck_order", "mua thêm ngày 10/10 sau khi đặt lệnh")]


def test_order_needs_recheck_after_an_exdate(tmp_path):
    _prices(tmp_path, "GMD", {"2026-10-01": 60.0, "2026-10-08": 58.0})
    _events(("GMD", "2026-10-07", BONUS))
    p = _plan(order_placed=True, order_on="2026-10-02")
    rows = _alerts(tmp_path, p, "2026-10-08")
    assert [(r["kind"], r["text"]) for r in rows] == [
        ("recheck_order", "đã qua ngày không hưởng quyền 07/10")]
    assert _alerts(tmp_path, {**p, "order_on": "2026-10-07"}, "2026-10-08") == []


def test_order_recheck_does_not_call_an_unreadable_event_an_ex_date(tmp_path):
    """ESOP thường không đổi giá tham chiếu: nói "đã qua ngày không hưởng quyền" là khẳng định thừa."""
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-08": 88.0})
    p = _plan(order_placed=True, order_on="2026-10-02")
    esop = ("GMD", "2026-10-07", "Phát hành cổ phiếu cho người lao động")

    def why():
        return [r["text"] for r in _alerts(tmp_path, p, "2026-10-08") if r["kind"] == "recheck_order"]
    _events(esop)
    assert why() == ["có sự kiện 07/10, chưa rõ giá tham chiếu có đổi không"]
    _events(esop, ("GMD", "2026-10-05", "Trả cổ tức bằng tiền, 500 đồng/CP"))
    assert why() == ["đã qua ngày không hưởng quyền 05/10"]


def test_order_needs_recheck_when_only_the_warehouse_moved(tmp_path):
    _prices(tmp_path, "GMD", {"2026-10-01": 60.0, "2026-10-08": 58.0})
    p = _plan(order_placed=True, order_on="2026-10-02")
    assert _kinds(_alerts(tmp_path, p, "2026-10-08")) == ["below", "recheck_order"]
    assert _kinds(_alerts(tmp_path, {**p, "order_on": "2026-10-08"}, "2026-10-08")) == ["below"]


def test_inactive_plan_raises_no_alert(tmp_path):
    _prices(tmp_path, "GMD", {"2026-10-01": 90.0, "2026-10-08": 10.0})
    assert _alerts(tmp_path, _plan(), "2026-10-08", [_lot(day="2026-10-05")]) == []


# ── Tập trung ────────────────────────────────────────────────────────────────

CFG = {"nav_million": None, "risk_pct": 1.0, "max_position_pct": 25.0, "max_adv_pct": 10.0}
SECTORS = {"SSI": "Chứng khoán", "VND": "Chứng khoán", "VCB": "Ngân hàng", "REE": "Khác"}


def _conc(tmp_path, values, *, cash=(None, "Chưa ghi tiền mặt."), shares=None, adv=None, **limits):
    out = h.concentration(values, shares or {}, adv or {}, SECTORS, CFG,
                          {**h.load_limits(tmp_path), **limits}, cash)
    return out, {r["key"]: r for r in out["rows"]}


def test_exactly_at_the_limit_passes(tmp_path):
    out, r = _conc(tmp_path, {"SSI": 25e6, "VND": 15e6, "VCB": 25e6, "REE": 30e6}, cash=(5e6, ""))
    assert out["basis"] == "cash" and out["total"] == 100e6
    assert (r["ticker"]["name"], r["ticker"]["value"], r["ticker"]["status"]) == ("REE", 30.0, "fail")
    assert (r["sector"]["name"], r["sector"]["value"], r["sector"]["status"]) == ("Chứng khoán", 40.0, "pass")
    assert (r["cash"]["value"], r["cash"]["status"]) == (5.0, "pass")
    _, r = _conc(tmp_path, {"SSI": 25e6, "VND": 25e6, "VCB": 25e6, "REE": 25e6})
    assert r["ticker"]["status"] == "pass" and r["sector"]["status"] == "fail"


def test_unknown_cash_uses_stocks_only_and_says_so(tmp_path):
    out, r = _conc(tmp_path, {"SSI": 60e6, "VCB": 40e6})
    assert out["basis"] == "stock" and r["ticker"]["value"] == 60.0
    assert (r["cash"]["status"], r["cash"]["value"], r["cash"]["text"]) == (
        "unknown", None, "Chưa ghi tiền mặt.")
    _, r = _conc(tmp_path, {"SSI": 60e6}, cash=(0.0, ""))              # có ghi, bằng 0
    assert (r["cash"]["status"], r["cash"]["value"]) == ("fail", 0.0)


def test_unclassified_names_are_never_the_largest_sector(tmp_path):
    _, r = _conc(tmp_path, {"REE": 70e6, "E1VFVN30": 10e6, "VCB": 20e6})
    assert (r["sector"]["name"], r["sector"]["value"], r["sector"]["status"]) == ("Ngân hàng", 20.0, "pass")
    assert "REE, E1VFVN30 (80.0% danh mục)" in r["sector"]["text"]
    _, r = _conc(tmp_path, {"REE": 70e6})
    assert r["sector"]["status"] == "unknown" and "REE" in r["sector"]["text"]


def test_liquidity_reports_the_slowest_name(tmp_path):
    v = {"SSI": 1e6, "VCB": 1e6}
    adv = {"SSI": 10_000, "VCB": 10_000}
    _, r = _conc(tmp_path, v, shares={"SSI": 2_500, "VCB": 1_000}, adv=adv)
    assert (r["liquidity"]["name"], r["liquidity"]["value"], r["liquidity"]["status"]) == ("SSI", 2.5, "fail")
    assert "khoảng 3 phiên" in r["liquidity"]["text"]
    assert _conc(tmp_path, v, shares={"SSI": 1_000}, adv=adv)[1]["liquidity"]["status"] == "pass"
    _, r = _conc(tmp_path, v, shares={"SSI": 1_000, "VCB": 1}, adv={"SSI": 10_000, "VCB": None})
    assert r["liquidity"]["status"] == "unknown" and "VCB" in r["liquidity"]["text"]


def test_empty_portfolio_is_unknown_not_zero(tmp_path):
    _, r = _conc(tmp_path, {})
    assert {x["status"] for x in r.values()} == {"unknown"} and all(x["value"] is None for x in r.values())


def test_lot_values_fall_back_to_the_buy_price():
    pos = [_lot("SSI", 100, 26_000.0), _lot("SSI", 200, 27_000.0), _lot("VCB", 10, 60_000.0)]
    assert h.lot_values(pos, {"SSI": {"close": 25.0}, "VCB": None}) == {"SSI": 7_500_000, "VCB": 600_000}


def test_cash_goes_stale_when_holdings_change(tmp_path):
    pos = [_lot("SSI", 1000)]
    assert h.cash_state(h.load_limits(tmp_path), pos) == (None, "Chưa ghi tiền mặt.")
    lim = h.save_limits(tmp_path, positions=pos, now=NOW, cash_million=0)
    assert h.cash_state(lim, pos) == (0.0, "")
    vnd, why = h.cash_state(h.load_limits(tmp_path), [_lot("SSI", 500)])
    assert vnd is None and why.startswith("Tiền mặt ghi ngày 24/12, sau đó danh mục đã đổi")


def test_sector_map_reads_the_classification(tmp_path):
    assert h.sector_map(tmp_path) == {}
    (tmp_path / "_meta").mkdir()
    pd.DataFrame({"ticker": ["SSI", "VCB", "ZZZ"],
                  "primary_industry": ["Chứng khoán & Đầu tư tài chính", "Ngân hàng", None]}
                 ).to_parquet(tmp_path / "_meta" / "industry_classification.parquet")
    assert h.sector_map(tmp_path) == {"SSI": "Chứng khoán", "VCB": "Ngân hàng"}


# ── Lưu ngưỡng ───────────────────────────────────────────────────────────────

def test_limit_changes_are_logged_once_with_date(tmp_path):
    lim = h.save_limits(tmp_path, positions=[], now=NOW, max_sector_pct=40, min_cash_pct=10,
                        sizing={"nav_million": 300, "risk_pct": 1.0, "max_position_pct": 35,
                                "max_adv_pct": 10})
    assert [(c["key"], c["old"], c["new"], c["at"][:10]) for c in lim["changes"]] == [
        ("nav_million", None, 300.0, "2026-12-24"), ("max_position_pct", 25.0, 35.0, "2026-12-24"),
        ("min_cash_pct", 5.0, 10.0, "2026-12-24")]
    assert h.load_sizing() == {"nav_million": 300.0, "risk_pct": 1.0, "max_position_pct": 35.0,
                               "max_adv_pct": 10.0}
    again = h.save_limits(tmp_path, positions=[], now=NOW, max_sector_pct=40, min_cash_pct=10,
                          sizing=h.load_sizing(), cash_million=45)
    assert len(again["changes"]) == 3 and again["cash_million"] == 45.0      # tiền mặt không phải ngưỡng
    assert h.load_limits(tmp_path) == again


def test_changing_a_limit_does_not_refresh_old_cash(tmp_path):
    h.save_limits(tmp_path, positions=[_lot("SSI", 1000)], now=NOW, cash_million=45)
    now = [_lot("SSI", 500)]
    lim = h.save_limits(tmp_path, positions=now, now=NOW, min_cash_pct=8)
    assert lim["cash_holdings"] == {"SSI": 1000} and h.cash_state(lim, now)[0] is None
    cleared = h.save_limits(tmp_path, positions=now, now=NOW, cash_million=None)
    assert (cleared["cash_million"], cleared["cash_holdings"], cleared["cash_at"]) == (None, {}, None)


@pytest.mark.parametrize("kw", [
    {"max_sector_pct": 0}, {"min_cash_pct": -1}, {"max_sector_pct": 101}, {"cash_million": -1},
    {"sizing": {"risk_pct": 0}}, {"sizing": {"nav_million": -5}}, {"sizing": {"cash_million": 5}},
    {"cash_million": float("nan")}])
def test_nonsense_limits_are_refused_before_writing(tmp_path, kw):
    with pytest.raises(ValueError):
        h.save_limits(tmp_path, positions=[], now=NOW, **kw)
    assert not (tmp_path / "_meta").exists()


def test_corrupt_sizing_file_is_not_overwritten(tmp_path):
    p = tmp_path / "_meta" / "sizing_config.json"
    p.parent.mkdir()
    p.write_text("{hỏng", encoding="utf-8")
    with pytest.raises(ValueError):
        h.save_limits(tmp_path, positions=[], now=NOW, sizing={"risk_pct": 2.0})
    assert p.read_text(encoding="utf-8") == "{hỏng"
    assert not (tmp_path / "_meta" / "holding_limits.json").exists()


def _fail_writes_to(monkeypatch, name, times=99):
    real, left = h.write_json_atomic, [times]

    def write(payload, path, **k):
        if name in str(path) and left[0] > 0:
            left[0] -= 1
            raise OSError("đĩa đầy")
        return real(payload, path, **k)
    monkeypatch.setattr(h, "write_json_atomic", write)


def test_failed_sizing_write_rolls_the_change_log_back(tmp_path, monkeypatch):
    first = h.save_limits(tmp_path, positions=[], now=NOW, min_cash_pct=10)
    _fail_writes_to(monkeypatch, "sizing_config")
    with pytest.raises(OSError):
        h.save_limits(tmp_path, positions=[], now=NOW, sizing={"risk_pct": 2.0})
    assert h.load_limits(tmp_path) == first and h.load_sizing()["risk_pct"] == 1.0


# ── Dòng sống ở form ─────────────────────────────────────────────────────────

def _risk(tmp_path, qty=1200, entry=24_500, stop=22_000, nav=300.0, values=None, **kw):
    return h.risk_line("SSI", qty, entry, stop, {**CFG, "nav_million": nav}, values or {}, SECTORS, **kw)


def test_risk_line_within_and_over(tmp_path):
    assert _risk(tmp_path, qty=1100, values={"VCB": 26_950_000.0}) == (
        "Chạm cắt lỗ mất 2.8 triệu = 0.9% vốn; tối đa 1,100 cp theo mức rủi ro 1.0%; "
        "ngành Chứng khoán thành 50.0% danh mục cổ phiếu.")
    over = _risk(tmp_path, qty=2400, values={"VCB": 26_950_000.0}, max_sector_pct=40.0)
    assert "2.0% vốn, vượt mức rủi ro 1.0%" in over and "vượt tối đa 1,100 cp" in over
    assert "vượt ngưỡng 40.0%" in over
    assert "tối đa 100 cp theo thanh khoản" in _risk(tmp_path, adv=1_000)


def test_risk_line_counts_the_shares_already_held(tmp_path):
    """Vốn 300 triệu, mã lớn nhất 25% = 75 triệu: phần SSI đang giữ phải trừ trước khi nói "tối đa"."""
    def line(held, qty=2000):
        return _risk(tmp_path, qty=qty, entry=25_000, stop=24_500, values={"SSI": held, "VCB": 100e6})
    assert "tối đa 3,000 cp theo ngưỡng mã lớn nhất 25.0%;" in line(0) and line(0).startswith("Chạm")
    over = line(70e6)
    assert over.startswith("Lô này chạm cắt lỗ mất 1.0 triệu = 0.3% vốn; ")
    assert "vượt tối đa 200 cp theo ngưỡng mã lớn nhất 25.0%, đã trừ phần đang giữ" in over
    fits = line(20e6)
    assert "; tối đa 2,200 cp" in fits and "vượt" not in fits
    full = line(75e6)
    assert "vượt ngưỡng mã lớn nhất 25.0%: SSI đang giữ đã 25.0% vốn, không mua thêm được" in full
    assert "tối đa" not in full
    # Mức rủi ro chặt hơn phần còn trống thì vẫn là mức rủi ro
    risk = _risk(tmp_path, qty=1000, values={"SSI": 10e6})
    assert "; tối đa 1,100 cp theo mức rủi ro 1.0%;" in risk and risk.startswith("Lô này chạm")


def test_risk_line_names_what_is_missing(tmp_path):
    no_nav = _risk(tmp_path, nav=None)
    assert "mất 3.0 triệu" in no_nav and "chưa ghi vốn" in no_nav and "% vốn;" not in no_nav
    assert _risk(tmp_path, stop=0).startswith("Chưa có mức cắt lỗ")
    assert "chưa rõ ngành của REE" in h.risk_line("REE", 100, 60_000, 0, CFG, {}, SECTORS)
    assert _risk(tmp_path, stop=24_500) == "Mức cắt không thấp hơn giá mua, chạm mức này chưa lỗ."
    assert _risk(tmp_path, qty=0) == ""


# ── Bán ──────────────────────────────────────────────────────────────────────

SSI = {"ticker": "SSI", "quantity": 1000, "buy_price": 26_000.0, "buy_date": "2026-10-02"}


def _sale(lot=SSI, **kw):
    a = dict(quantity=500, price=24_800.0, sell_date=D("2026-12-24"), reason="cắt lỗ", now=NOW)
    return h.make_sale(lot, **{**a, **kw})


def test_make_sale_profit_before_fees():
    s = _sale()
    assert s.pop("id").startswith("20261224-190211-")
    assert s == {"at": "2026-12-24T19:02:11", "ticker": "SSI", "quantity": 500, "price": 24_800.0,
                 "sell_date": "2026-12-24", "reason": "cắt lỗ", "buy_price": 26_000.0,
                 "buy_date": "2026-10-02", "pnl_vnd": -600_000, "pnl_pct": -4.62}
    assert _sale(sell_date="2026-10-02", quantity=1000)["quantity"] == 1000      # cả lô, đúng ngày mua


@pytest.mark.parametrize("kw", [
    {"quantity": 0}, {"quantity": 1001}, {"price": 0}, {"price": float("nan")},
    {"sell_date": D("2026-10-01")}, {"sell_date": D("2026-12-25")}, {"sell_date": None}])
def test_make_sale_refuses_nonsense(kw):
    with pytest.raises(ValueError):
        _sale(**kw)


def test_reduce_lot_touches_one_lot_only():
    twin = [dict(SSI), dict(SSI)]
    assert [p["quantity"] for p in h.reduce_lot(twin, 1, 400)] == [1000, 600]
    assert h.reduce_lot(twin, 0, 1000) == [SSI] and twin[0]["quantity"] == 1000
    with pytest.raises(ValueError):
        h.reduce_lot(twin, 0, 1001)


def test_record_sale_then_double_click_is_refused(tmp_path):
    pos, sale = [SSI, _lot("VCB")], _sale()
    h.save_positions(tmp_path, pos)
    assert h.record_sale(tmp_path, 0, pos, sale) == ""
    assert h.load_positions(tmp_path) == [{**SSI, "quantity": 500}, _lot("VCB")]
    with pytest.raises(h.StaleWrite):
        h.record_sale(tmp_path, 0, pos, sale)
    assert h.load_sales(tmp_path) == [sale]


def test_record_sale_rolls_back_when_the_portfolio_write_fails(tmp_path, monkeypatch):
    pos = [SSI]
    h.save_positions(tmp_path, pos)
    _fail_writes_to(monkeypatch, "portfolio")
    with pytest.raises(OSError, match="đĩa đầy"):
        h.record_sale(tmp_path, 0, pos, _sale())
    assert h.load_sales(tmp_path) == [] and h.load_positions(tmp_path) == pos


def test_record_sale_says_what_to_do_when_rollback_fails_too(tmp_path, monkeypatch):
    pos, old, sale = [SSI], _sale(quantity=1), _sale()
    h.save_positions(tmp_path, pos)
    h.save_sales(tmp_path, [old])
    real = h.write_json_atomic

    def write(payload, path, **k):
        if "portfolio" in str(path) or len(payload["sales"]) == 1:
            raise OSError("đĩa đầy")
        return real(payload, path, **k)
    monkeypatch.setattr(h, "write_json_atomic", write)
    with pytest.raises(h.HalfWritten) as e:
        h.record_sale(tmp_path, 0, pos, sale)
    assert "500 cp SSI" in str(e.value) and sale["id"] in str(e.value)


def test_corrupt_sales_file_blocks_the_sale(tmp_path):
    h.save_positions(tmp_path, [SSI])
    (tmp_path / "_meta" / "sales_history.json").write_text("{hỏng", encoding="utf-8")
    with pytest.raises(ValueError):
        h.record_sale(tmp_path, 0, [SSI], _sale())
    assert h.load_positions(tmp_path) == [SSI]


def test_plan_goes_with_the_last_lot(tmp_path, monkeypatch):
    pos = [SSI, {**SSI, "quantity": 300}]
    plan = _plan(stop=24_500.0, set_on="2026-12-02", anchor=None)
    h.save_positions(tmp_path, pos)
    h.save_plan(tmp_path, "SSI", plan, None)
    h.record_sale(tmp_path, 0, pos, _sale(quantity=1000))
    assert h.load_plans(tmp_path) == {"SSI": plan}
    _fail_writes_to(monkeypatch, "holding_plans", times=1)
    left = h.load_positions(tmp_path)
    warn = h.record_sale(tmp_path, 0, left, _sale(left[0], quantity=300))
    assert "SSI" in warn and h.load_positions(tmp_path) == [] and len(h.load_sales(tmp_path)) == 2
    monkeypatch.undo()
    h.save_positions(tmp_path, left)
    assert h.record_sale(tmp_path, 0, left, _sale(left[0], quantity=300)) == ""
    assert h.load_plans(tmp_path) == {}


def test_selling_the_older_lot_keeps_the_plan_watching_the_newer_one(tmp_path):
    """Lô mua thêm có ngày mua SAU ngày đặt mức: bán lô cũ xong, mã chưa rời tay lúc nào nên
    mức cắt phải còn hiệu lực; bán hết rồi mua lại thì không."""
    newer = {**SSI, "buy_date": "2026-12-10"}
    pos, plan = [SSI, newer], _plan(stop=24_500.0, set_on="2026-12-02", anchor=None)
    h.save_positions(tmp_path, pos)
    h.save_plan(tmp_path, "SSI", plan, None)
    assert h.record_sale(tmp_path, 0, pos, _sale(quantity=1000)) == ""
    kept = h.load_plans(tmp_path)["SSI"]
    assert h.plan_active(kept, [newer]) and kept["stop"] == 24_500.0
    assert not h.plan_active(kept, [{**SSI, "buy_date": "2026-12-20"}])


@pytest.mark.parametrize("before", [[SSI], [SSI, _lot("VCB")]])
def test_deleting_the_older_lot_keeps_the_plan_watching(tmp_path, monkeypatch, before):
    """Xoá lô gõ nhầm cũng như bán lô cũ: mã chưa rời tay thì mức cắt phải còn được canh."""
    newer = {**SSI, "buy_date": "2026-12-10"}
    plan = _plan(stop=24_500.0, set_on="2026-12-02", anchor=None)
    h.save_plan(tmp_path, "SSI", plan, None)
    assert h.plan_after_delete(tmp_path, "SSI", [*before, newer], [*before[1:], newer]) == ""
    kept = h.load_plans(tmp_path)["SSI"]
    assert h.plan_active(kept, [newer]) and kept["stop"] == 24_500.0
    # Xoá là để sửa số gõ nhầm: hết lô vẫn giữ kế hoạch, nhập lại lô đúng là mức cắt chạy tiếp
    assert h.plan_after_delete(tmp_path, "SSI", [newer], []) == ""
    assert h.load_plans(tmp_path)["SSI"] == kept
    assert h.plan_after_delete(tmp_path, "HPG", [_lot("HPG")], []) == ""         # chưa có kế hoạch


def test_delete_says_when_the_plan_could_not_follow(tmp_path, monkeypatch):
    newer = {**SSI, "buy_date": "2026-12-10"}
    h.save_plan(tmp_path, "SSI", _plan(set_on="2026-12-02", anchor=None), None)
    _fail_writes_to(monkeypatch, "holding_plans")
    warn = h.plan_after_delete(tmp_path, "SSI", [SSI, newer], [newer])
    assert "SSI" in warn and "đĩa đầy" in warn
