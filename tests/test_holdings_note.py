"""Tin tối "Danh mục": nói đúng mức cắt lỗ, không im lặng khi chưa biết, không lộ số tiền, một tin mỗi
phiên. Kho giá, sổ sự kiện và các file _meta là file thật trong tmp_path; Telegram là một list."""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import run as runpy
import vnstock_brief as vb
import vnstock_doctor as doc
import vnstock_events as ev
import vnstock_exchange_status as es
import vnstock_holdings as h
import vnstock_holdings_feed as hf
import vnstock_holdings_note as hn
import vnstock_ops_alerts as ops
import vnstock_parquet_io as pio
import vnstock_price_alerts as pa
import vnstock_rollup as vr
import vnstock_strategy as vs
import vnstock_vn30 as vn30
from tests.test_holdings_feed import MSB, PVC, _deal
from vnstock_telegram import _sanitize_html

REPO = Path(__file__).resolve().parent.parent
S = date(2026, 12, 24)                       # thứ Năm, HNX đang nghỉ chuyển sàn
NOW = datetime(2026, 12, 24, 19, 2, 11)
QUIET = "Không mã nào đóng cửa dưới mức cắt lỗ bạn đặt."
_BANK, _BROKER = "Ngân hàng", "Chứng khoán & Đầu tư tài chính"


@pytest.fixture(autouse=True)
def _hermetic(tmp_path, monkeypatch):
    monkeypatch.setenv(hn.ENV_SWITCH, "1")
    monkeypatch.setenv(hf.ENV_SWITCH, "1")
    monkeypatch.setenv("COMPUTERNAME", "PICHU")
    monkeypatch.setattr(h, "_READ_PAUSE", 0)
    monkeypatch.setattr(pio, "_REPLACE_BACKOFF", 0)
    monkeypatch.setattr(vr, "READ_BACKOFF", 0)
    monkeypatch.setattr(vs, "_SIZING_CONFIG", tmp_path / "_meta" / "sizing_config.json")
    monkeypatch.setattr(vb, "_maybe_refresh_events", lambda: 0)
    monkeypatch.setattr(vn30, "status", lambda **k: {"members": ["ACB", "VCB"]})
    pd.DataFrame(columns=["ticker", "ex_date", "title", "category"]).to_parquet(
        ev._META / ev.UPCOMING_EVENTS_PATH.name)


def _prices(wh, ticker, prev, close, last="2026-12-24", before="2026-12-23", anchor=None):
    bars = {**({"2026-12-01": anchor} if anchor else {}), before: prev, last: close}
    d = wh / "prices" / f"ticker={ticker}" / "year=2026"
    d.mkdir(parents=True, exist_ok=True)
    c = list(bars.values())
    pd.DataFrame({"time": pd.to_datetime(list(bars)), "open": c, "high": c, "low": c, "close": c,
                  "volume": 1_000_000}).to_parquet(d / "prices.parquet")


def _lot(ticker, qty=1000, price=26_000.0, day="2026-10-02"):
    return {"ticker": ticker, "quantity": qty, "buy_price": price, "buy_date": day}


def _plan(stop=24_500.0, set_on="2026-12-02", reason="", order=True, expires=None, anchor=None):
    return {"stop": stop, "set_on": set_on, "anchor": anchor, "reason": reason, "order_placed": order,
            "order_on": set_on if order else None, "order_expires": expires}


def _events(*rows):
    (ev._META / ev._LEDGER_NAME).write_text(json.dumps(
        {"events": [{"ticker": t, "ex_date": d, "title": x} for t, d, x in rows]}), encoding="utf-8")


def _meta(wh, name, data):
    p = wh / "_meta" / f"{name}.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def _hold(wh, *lots, plans=None):
    h.save_positions(wh, list(lots))
    _meta(wh, "holding_plans", {"schema": 1, "plans": plans or {}})


def _sectors(wh, **industry):
    pd.DataFrame({"ticker": list(industry), "primary_industry": list(industry.values())}).to_parquet(
        wh / "_meta" / "industry_classification.parquet")


def _series(wh, ticker, **bars):
    """`_series(wh, "SSI", d23=25.0, d24=24.0)`: đúng từng bar tháng 12."""
    d = wh / "prices" / f"ticker={ticker}" / "year=2026"
    d.mkdir(parents=True, exist_ok=True)
    c = list(bars.values())
    pd.DataFrame({"time": pd.to_datetime([f"2026-12-{k[1:]}" for k in bars]), "open": c, "high": c, "low": c,
                  "close": c, "volume": 1_000_000}).to_parquet(d / "prices.parquet")


def _state(wh):
    return json.loads((wh / "_meta" / "holdings_note.json").read_text(encoding="utf-8"))


def _night(wh, session=S, now=NOW, **kw):
    """(trạng thái, các dòng của tin như người đọc thấy)."""
    sent: list = []
    status = hn.run(wh, session, now, send=sent.append, sleep=lambda s: None, **kw)
    assert len(sent) <= 1
    return status, _sanitize_html(sent[0]).split("\n") if sent else []


def _limits(wh, **sizing):
    h.save_limits(wh, positions=h.load_positions(wh), now=NOW, sizing=sizing)


@pytest.fixture
def calm(tmp_path):
    """SSI + FPT có mức, có lệnh, giá trên mức; không ngưỡng nào bị vượt; VN-Index có số."""
    _prices(tmp_path, "SSI", 25.0, 25.5)
    _prices(tmp_path, "FPT", 100.0, 100.0)
    _prices(tmp_path, "VNINDEX", 1800.0, 1791.0)
    _hold(tmp_path, _lot("SSI"), _lot("FPT", 100, 90_000.0),
          plans={"SSI": _plan(), "FPT": _plan(80_000.0)})
    _limits(tmp_path, max_position_pct=100.0)
    return tmp_path


# ── Tối yên và tiêu đề ───────────────────────────────────────────────────────

def test_quiet_evening_is_two_lines(calm):
    # (1000×0.5) / (1000×25 + 100×100) = 1.43%; VN-Index −0.5%
    assert _night(calm) == ("sent", [
        "<b>Danh mục +1.4%, VN-Index −0.5%; do SSI</b> (phiên 24/12)", QUIET])


def test_contributors_are_the_two_largest_in_the_direction_of_the_total(tmp_path):
    for t, prev, close in (("SSI", 25.0, 23.0), ("HPG", 27.0, 26.5), ("VCB", 60.0, 59.9), ("FPT", 100.0, 101.0),
                           ("VNINDEX", 1800.0, 1800.0)):
        _prices(tmp_path, t, prev, close)
    _hold(tmp_path, *(_lot(t) for t in ("VCB", "HPG", "FPT", "SSI")))
    assert _night(tmp_path)[1][0] == "<b>Danh mục −0.8%, VN-Index 0.0%; do SSI, HPG</b> (phiên 24/12)"


def test_a_lot_bought_this_session_is_measured_from_its_buy_price(tmp_path):
    _prices(tmp_path, "SSI", 20.0, 25.0)
    _hold(tmp_path, _lot("SSI", 1000, 24_000.0, "2026-12-24"), plans={"SSI": _plan(stop=None, reason="giữ")})
    assert _night(tmp_path)[1][0].startswith("<b>Danh mục +4.2%")          # 25/24, không phải 25/20


def test_ticker_on_its_ex_date_is_left_out_and_named(calm):
    _prices(calm, "GMD", 78.0, 52.0)
    h.save_positions(calm, h.load_positions(calm) + [_lot("GMD")])
    _events(("GMD", "2026-12-24", "Phát hành cổ phiếu - Cổ phiếu thưởng tỉ lệ 50.0%"))
    lines = _night(calm)[1]
    assert lines[0] == "<b>Danh mục +1.4%, VN-Index −0.5%; do SSI</b> (phiên 24/12; chưa gồm GMD)"
    assert ("Ngày không hưởng quyền: GMD 24/12 (giá 78.00 → 52.00, −33.3%). Giá tham chiếu đã đổi nên "
            "chưa tính vào % danh mục.") in lines


@pytest.mark.parametrize("title", ["Phát hành cổ phiếu cho người lao động", "Phát hành riêng lẻ 5,000,000 cổ phiếu",
                                   "Phát hành thêm cho cổ đông hiện hữu, quyền mua tỷ lệ 4:1"])
def test_event_without_a_ratio_is_not_called_an_ex_date_and_its_price_change_is_shown(calm, title):
    """ESOP không đổi giá tham chiếu: gọi là "ngày không hưởng quyền" sẽ che khoản lỗ lớn nhất trong ngày."""
    _prices(calm, "SSI", 25.0, 23.3)
    _hold(calm, _lot("SSI", 5000), _lot("FPT", 100, 90_000.0), plans={"FPT": _plan(80_000.0)})
    _events(("SSI", "2026-12-24", title))
    lines = _night(calm)[1]
    assert "chưa gồm SSI" in lines[0]
    assert ("SSI có sự kiện 24/12, chưa rõ giá tham chiếu có đổi không (giá 25.00 → 23.30, −6.8%), chưa tính "
            "vào % danh mục.") in lines
    assert "không hưởng quyền" not in "\n".join(lines).lower()


def test_missing_index_bar_does_not_hold_back_the_note(calm):
    _prices(calm, "VNINDEX", 1800.0, 1791.0, last="2026-12-23", before="2026-12-22")
    status, lines = _night(calm)
    assert status == "sent"
    assert "Danh mục +1.4%" in lines[0] and "VN-Index chưa có số" in lines[0]


def test_index_with_a_hole_before_the_session_is_not_a_one_day_change(calm):
    _prices(calm, "VNINDEX", 1900.0, 1791.0, before="2026-12-22")          # kho thiếu bar 23/12
    assert "VN-Index chưa có số" in _night(calm)[1][0]


def test_sale_in_the_session_is_named_in_the_header(calm):
    lot = _lot("HPG")
    h.save_sales(calm, [
        h.make_sale(lot, quantity=500, price=25_000.0, sell_date=S, reason="khác", now=NOW),
        h.make_sale(_lot("MWG"), quantity=500, price=80_000.0, sell_date="2026-12-23", reason="khác", now=NOW)])
    head = _night(calm)[1][0]
    assert "chưa gồm HPG bán trong phiên" in head and "MWG" not in head


def test_nothing_computable_is_said_not_printed_as_zero(tmp_path):
    _prices(tmp_path, "ACB", 23.0, 23.1)                                   # thị trường có phiên
    _prices(tmp_path, "SSI", 25.0, 25.5, last="2026-12-22", before="2026-12-21")
    _hold(tmp_path, _lot("SSI"), plans={"SSI": _plan()})
    lines = _night(tmp_path)[1]
    assert lines[0].startswith("<b>Danh mục chưa tính được") and "0.0%" not in lines[0]
    assert QUIET not in lines


# ── Mức cắt lỗ ───────────────────────────────────────────────────────────────

def test_close_below_the_stop_comes_right_after_the_header(calm):
    _prices(calm, "SSI", 25.0, 23.9)
    _hold(calm, _lot("SSI"), plans={"SSI": _plan(reason="thủng nền")})
    lines = _night(calm)[1]
    assert lines[1] == ("<b>Cần quyết định</b>: SSI đóng cửa 23.90, dưới mức cắt lỗ 24.50 bạn đặt ngày "
                        "02/12 (thủng nền).")
    assert QUIET not in lines


def test_close_exactly_at_the_stop_is_not_an_alert(calm):
    _prices(calm, "SSI", 25.0, 24.5)
    assert _night(calm)[1][1] == QUIET


def test_a_stop_that_may_need_restating_is_checked_at_the_higher_level(tmp_path):
    _prices(tmp_path, "GMD", 51.0, 51.5, anchor=60.0)                      # lúc đặt mức kho ghi 90
    _hold(tmp_path, _lot("GMD"), plans={"GMD": _plan(78_000.0, anchor={"date": "2026-12-01", "close": 90.0})})
    line = _night(tmp_path)[1][1]
    assert "GMD đóng cửa 51.50, dưới mức cắt lỗ 78.00 bạn đặt ngày 02/12." in line
    assert line.endswith("Giá quá khứ trong kho đã điều chỉnh, chưa rõ mức đúng là 78.00 hay 52.00, lưu lại mức "
                         "để xác nhận theo giá hôm nay.")


BONUS = "Phát hành cổ phiếu - Cổ phiếu thưởng tỉ lệ 50.0%"


def _gmd(wh, day="2026-12-24", close=60.0, before="2026-12-23", titles=(BONUS,), stop=78_000.0):
    """GMD mức 78.00, thưởng 50% ngày 24/12: kho chưa rebase nên app quy đổi mức theo tiêu đề."""
    _prices(wh, "GMD", close, close, last=day, before=before)
    _prices(wh, "ACB", 23.0, 23.0, last=day, before=before)
    _hold(wh, _lot("GMD"), plans={"GMD": _plan(stop, order=False, reason="x")})
    _events(*(("GMD", "2026-12-24", t) for t in titles))


def test_review_line_keeps_both_levels_and_the_action(tmp_path):
    _prices(tmp_path, "GMD", 130.0, 131.0, anchor=100.0)                   # lúc đặt mức kho ghi 150
    _hold(tmp_path, _lot("GMD"), plans={"GMD": _plan(128_000.0, anchor={"date": "2026-12-01", "close": 150.0})})
    line = next(x for x in _night(tmp_path)[1] if "cần xem lại" in x)
    assert line == ("Mức cắt lỗ cần xem lại: GMD (giá quá khứ trong kho đã điều chỉnh, chưa rõ mức đúng là 128.00 "
                    "hay 85.333, lưu lại mức để xác nhận theo giá hôm nay).")


def _moved(lines):
    return [x.removeprefix("<b>Vừa đổi</b>: ") for x in lines if "quy đổi từ" in x]


def test_a_restated_stop_above_water_is_told_once(tmp_path):
    _gmd(tmp_path)
    assert _moved(_night(tmp_path)[1]) == [
        "Mức cắt lỗ của GMD quy đổi từ 78.00 sang 52.00 (đã quy đổi theo quyền 24/12)."]
    assert _state(tmp_path)["stops"] == {"GMD": [78_000.0, "2026-12-02", 52_000.0]}
    _gmd(tmp_path, "2026-12-25", before="2026-12-24")
    assert _moved(_night(tmp_path, session=date(2026, 12, 25))[1]) == []
    _gmd(tmp_path, "2026-12-28", before="2026-12-25", titles=(BONUS, "Trả cổ tức bằng tiền mặt, tỷ lệ 30%"))
    assert _moved(_night(tmp_path, session=date(2026, 12, 28))[1]) == [
        "Mức cắt lỗ của GMD quy đổi từ 52.00 sang 50.00 (đã quy đổi theo quyền 24/12)."]


def test_a_breach_that_already_explains_the_restatement_is_not_told_twice(tmp_path):
    _gmd(tmp_path, close=51.0)
    lines = _night(tmp_path)[1]
    assert "dưới mức cắt lỗ 52.00" in lines[1] and "Đã quy đổi theo quyền 24/12." in lines[1]
    assert _moved(lines) == []
    _gmd(tmp_path, "2026-12-25", before="2026-12-24")                      # hết thủng, mức vẫn như đã nói
    assert _moved(_night(tmp_path, session=date(2026, 12, 25))[1]) == []


def test_a_breach_listed_by_name_only_still_gets_its_restatement(tmp_path):
    _gmd(tmp_path, close=51.0)
    names = ["AAA", "BBB", "CCC", "DDD"]
    for t in names:
        _prices(tmp_path, t, 25.0, 20.0)
    h.save_positions(tmp_path, [_lot("GMD"), *map(_lot, names)])
    _meta(tmp_path, "holding_plans", {"schema": 1, "plans": {**h.load_plans(tmp_path), **{t: _plan() for t in names}}})
    lines = _night(tmp_path)[1]
    assert any(x.startswith("Cũng dưới mức cắt lỗ:") and "GMD" in x for x in lines) and len(_moved(lines)) == 1


def test_a_restatement_cut_from_a_long_note_is_told_the_next_evening(tmp_path, monkeypatch):
    """Tin dài bị cắt từ dưới lên: dòng quy đổi chưa tới người đọc thì chưa được ghi là đã nói."""
    _gmd(tmp_path)
    monkeypatch.setattr(hn, "MAX_LINES", 3)
    lines = _night(tmp_path)[1]
    assert len(lines) == 3 and _moved(lines) == [] and lines[-1].startswith("Còn ")
    assert _state(tmp_path)["stops"] == {}
    monkeypatch.setattr(hn, "MAX_LINES", 10)
    _gmd(tmp_path, "2026-12-25", before="2026-12-24")
    assert len(_moved(_night(tmp_path, session=date(2026, 12, 25))[1])) == 1


def test_a_new_level_typed_by_the_user_starts_over_and_rounding_is_not_a_change(tmp_path):
    _gmd(tmp_path)
    _meta(tmp_path, "holdings_note", {"close": "2026-12-23", "stops": {"GMD": [78_000.0, "2026-12-02", 51_964.0]}})
    assert _moved(_night(tmp_path)[1]) == []                               # 51.964 rồi 52.00: sai số làm tròn
    _gmd(tmp_path, "2026-12-25", before="2026-12-24", stop=75_000.0)
    assert _moved(_night(tmp_path, session=date(2026, 12, 25))[1]) == [
        "Mức cắt lỗ của GMD quy đổi từ 75.00 sang 50.00 (đã quy đổi theo quyền 24/12)."]


def test_an_evening_without_the_anchor_bar_does_not_forget_what_was_told(tmp_path):
    _gmd(tmp_path)
    _night(tmp_path)
    before = _state(tmp_path)["stops"]
    plans = h.load_plans(tmp_path)
    plans["GMD"]["anchor"] = {"date": "2026-12-01", "close": 90.0}         # kho không còn bar 01/12
    _gmd(tmp_path, "2026-12-25", before="2026-12-24")
    _meta(tmp_path, "holding_plans", {"schema": 1, "plans": plans})
    assert any("Chưa so được mức cắt lỗ: GMD" in x for x in _night(tmp_path, session=date(2026, 12, 25))[1])
    assert _state(tmp_path)["stops"] == before


def test_more_than_four_breaches_keep_every_name(tmp_path):
    names = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF"]
    for i, t in enumerate(names):
        _prices(tmp_path, t, 25.0, 24.0 - i)                               # FFF thủng sâu nhất
    _hold(tmp_path, *map(_lot, names), plans={t: _plan() for t in names})
    lines = _night(tmp_path)[1]
    assert [x.split(" đóng cửa")[0].split(": ")[-1] for x in lines[1:4]] == ["FFF", "EEE", "DDD"]
    assert lines[4] == "Cũng dưới mức cắt lỗ: CCC, BBB, AAA."


def test_order_lines_are_grouped_with_their_reason(tmp_path):
    for t in ("SSI", "VCB", "GMD", "FPT"):
        _prices(tmp_path, t, 90.0, 91.0)
    _hold(tmp_path, *map(_lot, ("SSI", "VCB", "GMD", "FPT")), plans={
        "SSI": _plan(order=False), "VCB": _plan(expires="2026-12-20"),
        "GMD": _plan(), "FPT": _plan(expires="2026-12-26")})
    _events(("GMD", "2026-12-10", "Trả cổ tức bằng tiền mặt, tỷ lệ 10%"))
    lines = _night(tmp_path)[1]
    assert lines[1:4] == [
        "<b>Cần quyết định</b>: Chưa có lệnh cắt lỗ đang hiệu lực ở công ty chứng khoán: SSI, "
        "VCB (hết hạn 20/12).",
        "Cần kiểm lại lệnh ở công ty chứng khoán: GMD (đã qua ngày không hưởng quyền 10/12).",
        "Lệnh cắt lỗ sắp hết hạn: FPT 26/12."]
    assert QUIET not in lines


def test_halted_hnx_names_are_reported_as_not_compared(calm):
    for t in ("MBS", "PVS"):
        _prices(calm, t, 30.0, 31.0, last="2026-12-23", before="2026-12-22")
    _hold(calm, _lot("SSI"), _lot("MBS"), _lot("PVS"),
          plans={t: _plan() for t in ("SSI", "MBS", "PVS")})
    lines = _night(calm)[1]
    assert lines[0].endswith("(phiên 24/12; chưa gồm MBS, PVS)")
    assert lines[1] == ("<b>Cần quyết định</b>: Chưa so được mức cắt lỗ: MBS, PVS (nghỉ giao dịch 24–25/12 "
                        "để sang HOSE).")
    assert QUIET not in lines and sum("MBS" in x for x in lines) == 2      # không kể lại lần nữa ở cuối


def test_missing_price_without_a_stop_is_still_explained(calm):
    _prices(calm, "MBS", 30.0, 31.0, last="2026-12-23", before="2026-12-22")
    h.save_positions(calm, h.load_positions(calm) + [_lot("MBS")])
    lines = _night(calm)[1]
    assert "Chưa có giá phiên 24/12: MBS (nghỉ giao dịch 24–25/12 để sang HOSE)." in lines


def test_tickers_without_a_plan_are_named_but_a_reason_only_plan_is_deliberate(calm):
    for t in ("VCB", "HPG", "MWG"):
        _prices(calm, t, 60.0, 60.0)
    _hold(calm, *map(_lot, ("SSI", "VCB", "HPG", "MWG")), plans={
        "SSI": _plan(), "HPG": _plan(stop=None, reason="giữ dài hạn", order=False)})
    lines = _night(calm)[1]
    assert lines[1] == QUIET
    assert lines[2] == "Chưa đặt mức cắt lỗ: VCB, MWG."


def test_an_old_plan_that_is_not_applied_blocks_the_all_clear(calm):
    """Laptop chạy bản cũ xoá lô đầu là mức cắt thôi được canh: đừng nói yên khi mã có thể đang thủng mức."""
    _prices(calm, "MWG", 60.0, 60.0)
    _hold(calm, _lot("SSI"), _lot("MWG"), plans={"SSI": _plan(), "MWG": _plan(set_on="2026-09-01")})
    lines = _night(calm)[1]
    assert QUIET not in lines
    assert "Chưa đặt mức cắt lỗ: MWG (mức cũ của lần giữ trước không được áp dụng)." in lines


def test_between_the_two_plausible_levels_is_told_as_a_breach_of_the_higher_one(tmp_path):
    """Kho đã điều chỉnh mà quyền biết được không giải thích hết: mức đúng là 75.00 hay 66.667 chưa rõ,
    đóng cửa 70.00 thì báo theo mức cao và nói cả hai."""
    _prices(tmp_path, "GMD", 70.0, 70.0, anchor=80.0)                      # lúc đặt mức kho ghi 90
    _hold(tmp_path, _lot("GMD"), plans={"GMD": {**_plan(75_000.0, anchor={"date": "2026-12-01", "close": 90.0}),
                                                "order_on": "2026-12-15"}})
    _events(("GMD", "2026-12-10", "Phát hành thêm cho cổ đông hiện hữu, quyền mua tỷ lệ 4:1"))
    lines = _night(tmp_path)[1]
    assert QUIET not in lines and "GMD đóng cửa 70.00, dưới mức cắt lỗ 75.00" in lines[1]
    assert len([x for x in lines if "66.667" in x and "75.00" in x]) == 1  # nói cả hai mức, một lần


def test_a_doubtful_level_in_the_names_only_line_still_shows_both_levels(tmp_path):
    names = ["AAA", "BBB", "CCC", "DDD"]
    for t in names:
        _prices(tmp_path, t, 25.0, 20.0)
    _prices(tmp_path, "GMD", 60.0, 53.0, anchor=60.0)                      # lúc đặt mức kho ghi 90
    _hold(tmp_path, *map(_lot, [*names, "GMD"]), plans={
        **{t: _plan() for t in names}, "GMD": _plan(55_000.0, anchor={"date": "2026-12-01", "close": 90.0})})
    lines = _night(tmp_path)[1]
    assert "Cũng dưới mức cắt lỗ: DDD, GMD." in lines
    assert any(x.startswith("Mức cắt lỗ cần xem lại: GMD (") and "55.00" in x and "36.667" in x for x in lines)


def test_no_stop_was_compared_so_no_all_clear(tmp_path):
    _prices(tmp_path, "SSI", 25.0, 25.5)
    _hold(tmp_path, _lot("SSI"))
    lines = _night(tmp_path)[1]
    assert QUIET not in lines and "Chưa đặt mức cắt lỗ: SSI." in lines


def test_unreadable_ratio_above_the_stop_still_asks_for_a_review(calm):
    _events(("SSI", "2026-12-10", "Phát hành cổ phiếu cho người lao động"))
    assert any(x.startswith("Mức cắt lỗ cần xem lại: SSI (có sự kiện 10/12") for x in _night(calm)[1])


# ── Giá giữa phiên ───────────────────────────────────────────────────────────

def _synced(wh, covered):
    return _meta(wh, "pipeline_status", {"updater": {"covered_session": covered, "last_result": "success"}})


def _half_day(wh, close):
    """Phiên 29/12, SSI mức 24.50; `close` là giá đang có trong kho."""
    _prices(wh, "SSI", 25.0, close, last="2026-12-29", before="2026-12-28")
    _hold(wh, _lot("SSI"), plans={"SSI": _plan()})
    _limits(wh, max_position_pct=100.0)


def _cmd(wh, monkeypatch, at, **kw):
    import vnstock_telegram as tg
    sent: list = []
    monkeypatch.setattr(tg, "send_message", lambda text, **k: sent.append(text))
    monkeypatch.setattr(runpy, "_datetime", SimpleNamespace(now=lambda: at))
    return runpy.cmd_holdings_note(SimpleNamespace(warehouse=str(wh), **kw)), sent


def test_intraday_prices_do_not_use_up_the_evening_note(tmp_path, monkeypatch, capsys):
    """14:00 bấm 📥 rồi 🧩: bar dở 24.80. 18:00 giá chốt 23.90: tin thủng mức phải ra."""
    _half_day(tmp_path, 24.8)
    _synced(tmp_path, "2026-12-28")
    assert _cmd(tmp_path, monkeypatch, datetime(2026, 12, 29, 15, 10)) == (0, [])
    out = capsys.readouterr().out
    assert "29/12" in out and "chưa chốt" in out
    assert _state(tmp_path)["close"] is None                               # chỉ có mốc để so bù, phiên còn ngỏ
    _half_day(tmp_path, 23.9)
    _synced(tmp_path, "2026-12-29")
    rc, sent = _cmd(tmp_path, monkeypatch, datetime(2026, 12, 29, 19, 0))
    assert rc == 0 and len(sent) == 1 and "SSI đóng cửa 23.90, dưới mức cắt lỗ 24.50" in sent[0]
    assert "chưa chốt" not in sent[0]


def test_forced_intraday_note_says_so_and_leaves_the_evening_open(tmp_path, capsys):
    _half_day(tmp_path, 24.8)
    _synced(tmp_path, "2026-12-28")
    d, at = date(2026, 12, 29), datetime(2026, 12, 29, 15, 10)
    status, lines = _night(tmp_path, session=d, now=at, force=True)
    assert status == "sent" and "giá chưa chốt" in lines[0] and QUIET not in lines
    assert _state(tmp_path)["close"] is None and _state(tmp_path)["checked"] == {"*": "2026-12-28"}
    assert _night(tmp_path, session=d, now=at, dry_run=True)[0] == "dry_run"
    assert "giá chưa chốt" in capsys.readouterr().out
    _synced(tmp_path, "2026-12-29")
    assert _night(tmp_path, session=d, now=at)[0] == "sent"


@pytest.mark.parametrize("marker,final", [
    (None, True), ("{hỏng", True), ("[]", True), ('{"updater": 3}', True), ('{"rollup": {}}', True),
    ({"updater": {"covered_session": "2026-12-28"}}, False),
    ({"updater": {"covered_session": "2026-12-28", "last_result": "partial"}}, False),
    ({"updater": {"covered_session": "2026-12-29"}}, True),
    ({"updater": {"covered_session": "2026-12-30"}}, True),
    ({"updater": {"covered_session": "2026-12-29", "tickers_updated": 0, "tickers_up_to_date": 0,
                  "errors": 1700, "failed_tickers": ["SSI"]}}, False),
    ({"updater": {"covered_session": "2026-12-29", "tickers_updated": 0, "tickers_up_to_date": 9,
                  "failed_tickers": ["SSI"]}}, True),
    ({"updater": {"covered_session": "2026-12-29", "tickers_updated": 0, "tickers_up_to_date": 0}}, True),
    ({"updater": {"last_run_at": "2026-12-29T14:00:00", "last_success_date": "2026-12-29"}}, False)])
def test_prices_final_only_says_no_when_the_marker_says_no(tmp_path, marker, final):
    if marker is not None:
        _meta(tmp_path, "pipeline_status", marker)
    assert vr.prices_final(tmp_path, date(2026, 12, 29)) is final


def _failed(wh, *tickers, covered="2026-12-29", updated=1697):
    return _meta(wh, "pipeline_status", {"updater": {
        "covered_session": covered, "last_result": "partial", "tickers_updated": updated, "tickers_up_to_date": 0,
        "errors": len(tickers), "failed_tickers": sorted(tickers)}})


D29, AT29 = date(2026, 12, 29), datetime(2026, 12, 29, 19)


@pytest.mark.parametrize("intraday", [24.8, 23.9])
def test_a_held_ticker_the_updater_could_not_fetch_is_not_compared(tmp_path, intraday):
    """📥 lúc 14:00 để lại bar dở, 18:00 cập nhật hỏng đúng mã đó: số trong kho không phải giá đóng cửa."""
    _half_day(tmp_path, intraday)
    _prices(tmp_path, "FPT", 100.0, 101.0, last="2026-12-29", before="2026-12-28")
    _hold(tmp_path, _lot("SSI"), _lot("FPT"), plans={"SSI": _plan(), "FPT": _plan(80_000.0)})
    _failed(tmp_path, "SSI", "AAA")
    status, lines = _night(tmp_path, session=D29, now=AT29)
    assert status == "sent" and lines[0].startswith("<b>Danh mục +1.0%") and "chưa gồm SSI" in lines[0]
    assert lines[1] == ("<b>Cần quyết định</b>: Chưa so được mức cắt lỗ: SSI (chưa có giá chốt, 🖥️ DESKTOP chạy "
                        "lại \"python run.py sync\" rồi \"python run.py holdings-note --force\", hoặc chờ tối "
                        "mai).")
    assert QUIET not in lines and f"{intraday:.2f}" not in "\n".join(lines)


def test_a_failed_ticker_without_a_stop_is_named_as_having_no_final_price(tmp_path):
    _half_day(tmp_path, 24.8)
    _hold(tmp_path, _lot("SSI"))
    _failed(tmp_path, "SSI")
    assert "Chưa có giá phiên 29/12: SSI (chưa có giá chốt)." in _night(tmp_path, session=D29, now=AT29)[1]


def test_a_bar_after_the_session_proves_the_price_of_a_failed_ticker(tmp_path):
    _series(tmp_path, "SSI", d28=25.0, d29=23.9, d30=24.0)
    _hold(tmp_path, _lot("SSI"), plans={"SSI": _plan()})
    _failed(tmp_path, "SSI")
    lines = _night(tmp_path, session=D29, now=datetime(2026, 12, 30, 10))[1]
    assert "SSI đóng cửa 23.90, dưới mức cắt lỗ 24.50" in lines[1] and "chưa gồm" not in lines[0]


def test_a_ticker_locked_out_by_the_price_basis_check_is_not_compared_at_its_intraday_bar(tmp_path):
    """📥 lúc 14:00 để lại bar dở, 18:00 cửa cơ sở giá chặn mã đó: updater không tính là lỗi, số trong kho
    vẫn là số giữa phiên."""
    _half_day(tmp_path, 24.8)
    _synced(tmp_path, "2026-12-29")
    _meta(tmp_path, "basis_drift_pending", {"SSI": {"ratio": 0.9}})
    lines = _night(tmp_path, session=D29, now=AT29)[1]
    assert "Chưa so được mức cắt lỗ: SSI (chưa có giá chốt, " in lines[1] and QUIET not in lines


@pytest.mark.parametrize("failed", [["VNINDEX"], ["AAA", "VNINDEX"], None, 3])
def test_failures_of_the_index_or_of_other_tickers_do_not_matter(calm, failed):
    _meta(calm, "pipeline_status", {"updater": {"covered_session": "2026-12-24", "tickers_updated": 9,
                                                "tickers_up_to_date": 0, "failed_tickers": failed}})
    assert _night(calm) == ("sent", ["<b>Danh mục +1.4%, VN-Index −0.5%; do SSI</b> (phiên 24/12)", QUIET])


def test_an_update_that_fetched_nothing_leaves_the_session_open(tmp_path, capsys):
    _half_day(tmp_path, 24.8)
    _failed(tmp_path, "SSI", updated=0)
    assert _night(tmp_path, session=D29, now=AT29) == ("not_final", [])
    assert "không lấy được giá" in capsys.readouterr().out
    assert _state(tmp_path)["close"] is None
    status, lines = _night(tmp_path, session=D29, now=AT29, force=True)    # xem tay: vẫn so theo giá đang có
    assert status == "sent" and "giá chưa chốt" in lines[0] and "Chưa so được" not in "\n".join(lines)


def test_friday_is_final_on_monday_when_every_held_ticker_has_a_later_bar(tmp_path):
    """Máy tắt tối thứ Sáu; 10:05 thứ Hai bấm 📥 rồi 🧩: bar thứ Sáu đã được lấy lại, marker còn thứ Năm."""
    friday, monday = date(2026, 12, 18), datetime(2026, 12, 21, 10, 5)
    for t in ("SSI", "FPT"):
        _series(tmp_path, t, d17=25.0, d18=24.0, d21=24.9)
    _hold(tmp_path, _lot("SSI"), _lot("FPT"), plans={"SSI": _plan()})
    _synced(tmp_path, "2026-12-17")
    _series(tmp_path, "FPT", d17=25.0, d18=24.0)
    assert _night(tmp_path, session=friday, now=monday)[0] == "not_final"  # FPT chưa có bar sau
    _series(tmp_path, "FPT", d17=25.0, d18=24.0, d21=24.9)
    status, lines = _night(tmp_path, session=friday, now=monday)
    assert status == "sent" and "chưa chốt" not in lines[0] and "SSI đóng cửa 24.00" in lines[1]
    assert _state(tmp_path)["close"] == "2026-12-18"


def _whole_run(wh, monkeypatch, start, at, **kw):
    """`cmd_all` thật với bước holdings-note thật: khởi động lúc `start`, tới bước đó lúc `at`."""
    sent: list = []
    monkeypatch.setattr(ops, "_default_send", sent.append)
    monkeypatch.setattr(runpy, "_nightly_doctor_alert", lambda *a: None)
    clock = iter([start])
    monkeypatch.setattr(runpy, "_datetime", SimpleNamespace(now=lambda: next(clock, at)))
    monkeypatch.setattr(runpy, "_all_steps", lambda a: [("holdings-note", runpy.cmd_holdings_note)])
    assert runpy.cmd_all(SimpleNamespace(no_llm_audit=True, warehouse=str(wh), **kw)) == 0
    return sent


def test_prices_not_final_after_a_sync_is_reported_as_a_lost_note(tmp_path, monkeypatch):
    """18:00 cập nhật xong nhưng marker không ghi được: tin không đi thì người dùng phải được báo."""
    _half_day(tmp_path, 23.9)
    _synced(tmp_path, "2026-12-28")
    evening = datetime(2026, 12, 29, 18), AT29
    assert _whole_run(tmp_path, monkeypatch, *evening, no_sync=True) == []
    [text] = _whole_run(tmp_path, monkeypatch, *evening)
    assert "Tin danh mục phiên 29/12 chưa gửi được" in text and "mới phủ phiên 28/12" in text
    assert "python run.py holdings-note --force" in text and "Traceback" not in text
    assert _whole_run(tmp_path, monkeypatch, *evening) == []                # mỗi phiên một lần


def test_a_run_started_before_the_close_does_not_lose_tonights_note(tmp_path, monkeypatch):
    _half_day(tmp_path, 24.8)
    _synced(tmp_path, "2026-12-28")
    assert _whole_run(tmp_path, monkeypatch, datetime(2026, 12, 29, 14, 50), datetime(2026, 12, 29, 15, 20)) == []


# ── Phiên chưa gửi được tin ──────────────────────────────────────────────────

def _gap(wh, last="2026-12-23", plans=None, lots=None, **bars):
    """Tin gần nhất là phiên `last`; tối nay phiên 25/12, SSI mức 24.50."""
    _series(wh, "SSI", **bars or dict(d23=25.0, d24=24.0, d25=25.2))
    _hold(wh, *lots or [_lot("SSI")], plans=plans or {"SSI": _plan()})
    _limits(wh, max_position_pct=100.0)
    _meta(wh, "holdings_note", {"close": last})
    return _night(wh, session=date(2026, 12, 25), now=datetime(2026, 12, 25, 19))[1]


def test_a_breach_in_a_missed_session_is_told_in_the_next_note(tmp_path):
    lines = _gap(tmp_path)
    assert lines[1] == ("<b>Cần quyết định</b>: SSI đóng cửa 24.00 phiên 24/12, dưới mức cắt lỗ 24.50 "
                        "(hôm đó chưa gửi được tin).")
    assert QUIET not in lines and "đã so bù" not in "\n".join(lines)


def test_a_missed_session_without_a_breach_is_one_info_line(tmp_path):
    lines = _gap(tmp_path, d23=25.0, d24=24.5, d25=25.2)
    assert lines[1:] == [QUIET, "Đã so bù, không dưới mức cắt lỗ: SSI (phiên 24/12 chưa gửi được tin)."]


def test_a_ticker_still_below_its_stop_is_not_told_twice(tmp_path):
    lines = _gap(tmp_path, d23=25.0, d24=24.0, d25=24.2)
    assert len(lines) == 2 and "SSI đóng cửa 24.20, dưới mức cắt lỗ 24.50" in lines[1]


def test_no_session_was_missed_so_nothing_is_said(tmp_path):
    assert _gap(tmp_path, last="2026-12-24")[1:] == [QUIET]
    assert _gap(tmp_path, d23=25.0, d25=25.2)[1:] == [QUIET]               # 24/12 không ai giao dịch: ngày nghỉ
    assert _gap(tmp_path, last=None)[1:] == [QUIET]                        # chưa từng gửi tin nào
    assert _gap(tmp_path, lots=[_lot("SSI", day="2026-12-25")],
                plans={"SSI": _plan(set_on="2026-12-25")})[1:] == [QUIET]  # mua sau phiên đó


def test_what_could_not_be_compared_in_a_missed_session_is_not_called_clean(tmp_path):
    """MBS nghỉ chuyển sàn (tối nay cũng vậy), FPT đặt mức sau phiên đó: chỉ SSI được so."""
    _series(tmp_path, "MBS", d23=30.0)
    _series(tmp_path, "FPT", d23=100.0, d24=70.0, d25=100.0)
    lots = [_lot("SSI"), _lot("MBS"), _lot("FPT")]
    plans = {"SSI": _plan(), "MBS": _plan(), "FPT": _plan(80_000.0, set_on="2026-12-25")}
    lines = _gap(tmp_path, lots=lots, plans=plans, d23=25.0, d24=24.9, d25=25.2)
    assert lines[1:] == [
        "<b>Cần quyết định</b>: Chưa so được mức cắt lỗ: MBS (nghỉ giao dịch 24–25/12 để sang HOSE). "
        "Chưa so bù được mức cắt lỗ: FPT (phiên 24/12 là trước ngày đặt mức).",
        "Đã so bù, không dưới mức cắt lỗ: SSI (phiên 24/12 chưa gửi được tin)."]
    _series(tmp_path, "MBS", d23=30.0, d28=30.0)                           # có giá lại: nói rõ hai phiên không so được
    for t in ("SSI", "FPT"):
        _series(tmp_path, t, d24=100.0, d25=100.0, d28=100.0)
    assert [x for x in _night(tmp_path, session=date(2026, 12, 28))[1] if "so bù" in x] == [
        "<b>Cần quyết định</b>: Chưa so bù được mức cắt lỗ: MBS (phiên 24/12, 25/12 nghỉ giao dịch 24–25/12 để "
        "sang HOSE)."]


def test_a_missed_session_uses_the_price_basis_of_that_day(tmp_path):
    """Kho rebase sau quyền 25/12: bar 24/12 đã chia, mức cắt của phiên đó cũng phải chia."""
    _series(tmp_path, "GMD", d01=60.0, d23=60.0, d24=51.0, d25=61.0)       # lúc đặt mức kho ghi 90
    _events(("GMD", "2026-12-25", BONUS))
    lines = _gap(tmp_path, lots=[_lot("GMD")],
                 plans={"GMD": _plan(78_000.0, anchor={"date": "2026-12-01", "close": 90.0})})
    assert "GMD đóng cửa 51.00 phiên 24/12, dưới mức cắt lỗ 52.00 (hôm đó chưa gửi được tin)." in lines[1]


def test_a_missed_session_on_an_unknown_basis_names_both_levels(tmp_path):
    """Không có neo nên không biết bar 24/12 trong kho là giá trước hay sau khi chia quyền 25/12."""
    _series(tmp_path, "GMD", d23=60.0, d24=60.0, d25=61.0)
    _events(("GMD", "2026-12-25", BONUS))
    line = _gap(tmp_path, lots=[_lot("GMD")], plans={"GMD": _plan(78_000.0)})[1]
    assert "GMD đóng cửa 60.00 phiên 24/12, dưới mức cắt lỗ 78.00" in line and "52.00" in line and "25/12" in line


_CASH_200 = "Trả cổ tức bằng tiền mặt, 200 đồng/CP"


@pytest.mark.parametrize("anchor", [None, {"date": "2026-12-23", "close": 25.0}])
def test_a_missed_close_reduced_by_a_later_small_dividend_is_not_called_a_breach(tmp_path, anchor):
    """Chốt 24,600 phiên 24/12, tin mất; 25/12 trả cổ tức 200 đ nên updater ghi đè bar 24/12 thành 24,400."""
    _events(("SSI", "2026-12-25", _CASH_200))
    lines = _gap(tmp_path, plans={"SSI": _plan(anchor=anchor)}, d23=25.0, d24=24.4, d25=24.65)
    assert ("SSI đóng cửa 24.40 hay 24.60 phiên 24/12 tuỳ kho đã trừ cổ tức sau đó chưa, mức cắt lỗ 24.50 "
            "(hôm đó chưa gửi được tin).") in lines[1]
    assert "dưới mức" not in "\n".join(lines) and QUIET not in lines


def test_a_missed_close_exactly_at_the_stop_survives_the_rounding_of_the_dividend(tmp_path):
    """Chốt đúng 24,500 = mức; trừ cổ tức 155 đ kho ghi 24.34, cộng ngược ra 24,495: không phải thủng mức."""
    _events(("SSI", "2026-12-25", "Trả cổ tức bằng tiền mặt, 155 đồng/CP"))
    lines = _gap(tmp_path, plans={"SSI": _plan(anchor={"date": "2026-12-23", "close": 25.0})},
                 d23=25.0, d24=24.34, d25=24.65)
    assert "24.34 hay 24.50 phiên 24/12" in lines[1] and "dưới mức" not in lines[1]


def test_a_missed_close_below_the_stop_either_way_is_a_plain_breach(tmp_path):
    _events(("SSI", "2026-12-25", _CASH_200))
    lines = _gap(tmp_path, plans={"SSI": _plan(anchor={"date": "2026-12-23", "close": 25.0})},
                 d23=25.0, d24=24.2, d25=24.65)
    assert "SSI đóng cửa 24.20 phiên 24/12, dưới mức cắt lỗ 24.50" in lines[1] and "tuỳ kho" not in lines[1]


def test_a_sure_missed_breach_is_told_before_a_doubtful_one(tmp_path):
    """22/12 thủng thật, 24/12 chưa rõ: nói phiên chắc chắn, không gộp phiên chưa rõ vào chữ "cũng dưới mức"."""
    _events(("SSI", "2026-12-25", _CASH_200))
    plans = {"SSI": _plan(anchor={"date": "2026-12-21", "close": 25.0})}
    line = _gap(tmp_path, last="2026-12-21", plans=plans, d21=25.0, d22=24.0, d23=25.0, d24=24.4, d25=24.65)[1]
    assert "SSI đóng cửa 24.00 phiên 22/12, dưới mức cắt lỗ 24.50" in line and "cũng dưới mức" not in line.lower()
    _meta(tmp_path, "holdings_note", {"close": "2026-12-21"})
    line = _gap(tmp_path, last="2026-12-21", plans=plans, d21=25.0, d22=25.0, d23=24.4, d24=24.4, d25=24.65)[1]
    assert "24.40 hay 24.60 phiên 24/12" in line and "ũng chưa rõ phiên 23/12" in line


def test_a_missed_bar_that_may_be_intraday_can_alarm_but_not_clear(tmp_path):
    """Lượt 25/12 không lấy được SSI, bar cuối là 24/12: chưa có gì chứng minh đó là giá chốt."""
    _series(tmp_path, "FPT", d23=100.0, d24=100.0, d25=100.0)
    lots = [_lot("SSI"), _lot("FPT")]
    _failed(tmp_path, "SSI", covered="2026-12-25")
    text = "\n".join(_gap(tmp_path, lots=lots, d23=25.0, d24=24.0))
    assert "SSI đóng cửa 24.00 phiên 24/12, dưới mức cắt lỗ 24.50" in text and "có thể chưa chốt" in text
    text = "\n".join(_gap(tmp_path, lots=lots, d23=25.0, d24=25.0))
    assert "Chưa so được mức cắt lỗ: SSI (" in text and "không dưới mức" not in text and QUIET not in text
    assert _state(tmp_path)["checked"]["SSI"] == "2026-12-23"              # tối sau có giá chốt thì so lại 24/12


def test_a_crash_while_looking_back_does_not_hide_tonights_breach(tmp_path, monkeypatch):
    import vnstock_doctor
    monkeypatch.setattr(vnstock_doctor, "_prev_trading_day", lambda d: 1 / 0)
    lines = _gap(tmp_path, d23=25.0, d24=24.0, d25=24.2)
    assert "SSI đóng cửa 24.20, dưới mức cắt lỗ 24.50" in lines[1]
    assert "Chưa so bù được mức cắt lỗ các phiên trước (code lỗi ZeroDivisionError)." in lines[2]


def test_only_the_last_five_missed_sessions_are_compared(tmp_path):
    bars = {f"d{d}": 25.0 for d in (14, 15, 16, 17, 18, 21, 22, 23, 24, 25)}
    lines = _gap(tmp_path, last="2026-12-14", **{**bars, "d17": 24.0})     # thủng ở phiên quá xa
    assert lines[1:] == [
        QUIET, "<b>Cần quyết định</b>: Chưa so bù được mức cắt lỗ: SSI (phiên 17/12 trở về trước đã quá xa, chỉ so bù "
        "từ phiên 18/12).",
        "Đã so bù, không dưới mức cắt lỗ: SSI (phiên 18/12, 21/12, 22/12, 23/12, 24/12 chưa gửi được tin)."]


def test_missed_breaches_never_push_a_name_out_of_the_first_group(tmp_path):
    """Nhóm 1 đầy nhất: 6 mã thủng tối nay, 3 mã thủng phiên chưa gửi tin, đủ bốn dòng gộp, FPT có phiên không
    so bù được (mốc đã vượt qua phiên đó nên tối nay không nói thì không bao giờ nói)."""
    now_low, then_low = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF"], ["GGG", "HHH", "III"]
    rest = ["MBS", "VCB", "HPG", "FPT"]
    for t in now_low:
        _series(tmp_path, t, d23=25.0, d24=25.0, d25=20.0)
    for t in then_low:
        _series(tmp_path, t, d23=25.0, d24=20.0, d25=25.0)
    for t in ("VCB", "HPG", "FPT"):
        _series(tmp_path, t, d23=60.0, d24=60.0, d25=60.0)
    _series(tmp_path, "MBS", d23=30.0)
    _events(("HPG", "2026-12-10", "Trả cổ tức bằng tiền mặt, tỷ lệ 10%"),
            ("VCB", "2026-12-29", "Trả cổ tức bằng tiền mặt, tỷ lệ 5%"))
    names = [*now_low, *then_low, *rest]
    lines = _gap(tmp_path, lots=[*map(_lot, names)], plans={
        **{t: _plan() for t in names}, "VCB": _plan(order=False), "FPT": _plan(expires="2026-12-26", set_on="2026-12-25")})
    assert len(lines) == 10 and lines[-1].startswith("Còn ")
    assert "Chưa so bù được mức cắt lỗ: FPT (phiên 24/12 là trước ngày đặt mức)." in "\n".join(lines[1:9])
    assert "GGG (24/12), HHH (24/12), III (24/12)" in "\n".join(lines)
    for t in names:
        assert t in "\n".join(lines[1:9])


def test_a_night_whose_files_could_not_be_read_is_compared_the_next_evening(calm):
    """Danh mục hỏng tối 24/12: phiên đó có tin một dòng nhưng chưa ai so mức cắt lỗ."""
    _meta(calm, "holdings_note", {"close": "2026-12-23"})
    good = (calm / "_meta" / "portfolio.json").read_text(encoding="utf-8")
    _series(calm, "ACB", d23=23.0, d24=23.0, d25=23.0)
    _meta(calm, "portfolio", "{hỏng")
    assert _night(calm)[0] == "sent"
    _meta(calm, "portfolio", good)
    _series(calm, "SSI", d23=25.0, d24=24.0, d25=25.2)
    _series(calm, "FPT", d23=100.0, d24=100.0, d25=100.0)
    lines = _night(calm, session=date(2026, 12, 25), now=datetime(2026, 12, 25, 19))[1]
    assert "SSI đóng cửa 24.00 phiên 24/12, dưới mức cắt lỗ 24.50 (hôm đó chưa kiểm được mức cắt lỗ)." in lines[1]


# ── Mốc đã so của TỪNG mã ────────────────────────────────────────────────────

def _ago(wh, close="2026-12-28", **checked):
    """Tin gần nhất là phiên `close`; `_ago(wh, SSI="2026-12-24")`: riêng SSI mới so tới 24/12."""
    _meta(wh, "holdings_note", {"close": close, "checked": {"*": close, **checked}})


def _dec(wh, day):
    return _night(wh, session=date(2026, 12, day), now=datetime(2026, 12, day, 19))[1]


def _two(wh, **ssi):
    """SSI mức 24.50, FPT mức 80.00 luôn ở 100.00; SSI theo tham số."""
    _series(wh, "SSI", **ssi)
    _series(wh, "FPT", **{f"d{d}": 100.0 for d in (15, 16, 17, 18, 21, 22, 23, 24, 25, 28, 29, 30, 31)})
    _hold(wh, _lot("SSI"), _lot("FPT"), plans={"SSI": _plan(), "FPT": _plan(80_000.0)})
    _limits(wh, max_position_pct=100.0)


def test_a_price_that_arrives_a_day_late_is_compared_with_its_stop(tmp_path):
    """29/12 nguồn lỗi đúng mã SSI, giá thật 23.90; tối 30/12 kho mới có giá đó."""
    _ago(tmp_path)
    _two(tmp_path, d25=25.0, d28=25.0, d29=24.8)                           # 24.80 là bar dở từ nút 📥
    _failed(tmp_path, "SSI")
    assert "Chưa so được mức cắt lỗ: SSI" in _dec(tmp_path, 29)[1]
    assert _state(tmp_path)["checked"] == {"*": "2026-12-29", "SSI": "2026-12-28", "FPT": "2026-12-29"}
    _two(tmp_path, d25=25.0, d28=25.0, d29=23.9, d30=25.0)
    _synced(tmp_path, "2026-12-30")
    lines = _dec(tmp_path, 30)
    assert lines[1] == ("<b>Cần quyết định</b>: SSI đóng cửa 23.90 phiên 29/12, dưới mức cắt lỗ 24.50 "
                        "(hôm đó chưa có giá).")
    assert QUIET not in lines and "so bù" not in "\n".join(lines)
    _two(tmp_path, d25=25.0, d28=25.0, d29=23.9, d30=25.0, d31=25.0)
    _synced(tmp_path, "2026-12-31")
    assert _dec(tmp_path, 31)[1:] == [QUIET]                               # mỗi lần thủng mức chỉ nói một lần


def test_pressing_the_price_button_after_a_failed_night_says_what_to_do_next(tmp_path):
    """📥 lúc 20:00 lấy được 23.90 nhưng marker vẫn ghi SSI lỗi: chưa so, chỉ rõ việc cần làm."""
    _ago(tmp_path)
    _two(tmp_path, d28=25.0, d29=23.9)
    _failed(tmp_path, "SSI")
    for kw in ({}, {"force": True}):
        assert _night(tmp_path, session=D29, now=AT29, **kw)[1][1] == (
            "<b>Cần quyết định</b>: Chưa so được mức cắt lỗ: SSI (chưa có giá chốt, 🖥️ DESKTOP chạy lại "
            "\"python run.py sync\" rồi \"python run.py holdings-note --force\", hoặc chờ tối mai).")
    _synced(tmp_path, "2026-12-29")                                        # chạy lại sync rồi gửi lại
    assert "SSI đóng cửa 23.90, dưới mức cắt lỗ 24.50" in _night(tmp_path, session=D29, now=AT29, force=True)[1][1]


def test_closes_of_a_quarantined_ticker_are_told_once_it_is_healed(tmp_path):
    _ago(tmp_path)
    _meta(tmp_path, "basis_drift_pending", {"SSI": {"ratio": 0.9}})
    for day in (29, 30):
        _two(tmp_path, d25=25.0, d28=25.0)
        lines = _dec(tmp_path, day)
        assert "Chưa so được mức cắt lỗ: SSI (giá mới nhất trong kho là ngày 28/12)." in lines[1] and len(lines) == 2
    _meta(tmp_path, "basis_drift_pending", {})
    _two(tmp_path, d25=25.0, d28=25.0, d29=23.9, d30=24.0, d31=25.0)
    assert _dec(tmp_path, 31)[1] == (
        "<b>Cần quyết định</b>: SSI đóng cửa 24.00 phiên 30/12, dưới mức cắt lỗ 24.50 (hôm đó chưa có giá). "
        "Cũng dưới mức phiên 29/12.")


def test_a_late_price_above_the_stop_is_cleared_by_name_only(tmp_path):
    """FPT thủng mức 29/12 và đã được báo tối đó: tối sau không được nói "không mã nào" cho phiên 29/12."""
    _ago(tmp_path)
    _two(tmp_path, d28=25.0)
    _series(tmp_path, "FPT", d28=100.0, d29=79.0)
    assert "FPT đóng cửa 79.00" in _dec(tmp_path, 29)[1]
    _two(tmp_path, d28=25.0, d29=24.5, d30=25.0)
    _series(tmp_path, "FPT", d28=100.0, d29=79.0, d30=100.0)
    assert _dec(tmp_path, 30)[1:] == [QUIET, "Đã so bù, không dưới mức cắt lỗ: SSI (phiên 29/12 chưa có giá)."]


def test_a_missed_session_stays_open_for_a_ticker_that_was_blind_when_it_was_compared(tmp_path):
    """24/12 máy tắt; 25/12 so bù mà SSI chưa có giá; 28/12 mới có đủ."""
    _ago(tmp_path, close="2026-12-23")
    _two(tmp_path, d23=25.0)
    lines = _dec(tmp_path, 25)
    assert lines[2:] == ["Đã so bù, không dưới mức cắt lỗ: FPT (phiên 24/12 chưa gửi được tin)."]
    assert "Chưa so được mức cắt lỗ: SSI" in lines[1]
    _two(tmp_path, d23=25.0, d24=24.0, d25=25.0, d28=25.0)
    assert "SSI đóng cửa 24.00 phiên 24/12, dưới mức cắt lỗ 24.50 (hôm đó chưa " in _dec(tmp_path, 28)[1]


def test_both_reasons_are_told_apart(tmp_path):
    """29/12 SSI không có giá, 30/12 cả tin không gửi được."""
    _ago(tmp_path, close="2026-12-29", SSI="2026-12-28")
    _two(tmp_path, d28=25.0, d29=25.0, d30=25.0, d31=25.0)
    assert _dec(tmp_path, 31)[1:] == [QUIET, (
        "Đã so bù, không dưới mức cắt lỗ: SSI (phiên 29/12 chưa có giá); "
        "SSI, FPT (phiên 30/12 chưa gửi được tin).")]


def test_a_gap_of_more_than_five_sessions_says_where_the_check_starts(tmp_path):
    """Cách ly 16/12 tới 24/12 (7 phiên): thủng mức 17/12 và 23/12, chỉ 23/12 còn trong tầm so bù."""
    _ago(tmp_path, close="2026-12-24", SSI="2026-12-15")
    bars = {f"d{d}": 25.0 for d in (15, 16, 17, 18, 21, 22, 23, 24, 25)}
    _two(tmp_path, **{**bars, "d17": 24.0, "d23": 24.0})
    lines = _dec(tmp_path, 25)
    assert "SSI đóng cửa 24.00 phiên 23/12" in lines[1]
    assert "Chưa so bù được mức cắt lỗ: SSI (phiên 17/12 trở về trước đã quá xa, chỉ so bù từ phiên 18/12)." in lines[2]


def test_a_long_quarantine_does_not_repeat_the_gap_every_evening(tmp_path):
    _ago(tmp_path, close="2026-12-24", SSI="2026-12-15")
    _two(tmp_path, d15=25.0)
    lines = _dec(tmp_path, 25)
    assert len(lines) == 2 and "Chưa so được mức cắt lỗ: SSI" in lines[1]
    assert _state(tmp_path)["checked"]["SSI"] == "2026-12-15"


def test_an_alarm_on_a_price_that_may_not_be_final_is_not_repeated(tmp_path):
    """Bar 24/12 có thể là giá giữa phiên: báo trước, hôm sau giá chốt vẫn dưới mức thì không báo lại."""
    _ago(tmp_path, close="2026-12-23")
    _two(tmp_path, d23=25.0, d24=24.0)
    _failed(tmp_path, "SSI", covered="2026-12-25")
    assert "SSI đóng cửa 24.00 phiên 24/12" in _dec(tmp_path, 25)[1]
    _two(tmp_path, d23=25.0, d24=23.9, d25=25.0, d28=25.0)
    _synced(tmp_path, "2026-12-28")
    lines = _dec(tmp_path, 28)
    assert lines[1:] == [QUIET, "Đã so bù, không dưới mức cắt lỗ: SSI (phiên 25/12 chưa có giá)."]


def test_a_session_without_a_trade_is_named_once_and_not_called_clean(tmp_path):
    _ago(tmp_path)
    _two(tmp_path, d28=25.0)
    _dec(tmp_path, 29)
    _two(tmp_path, d28=25.0, d30=25.0)                                     # 29/12 SSI không khớp lệnh nào
    assert _dec(tmp_path, 30)[1:] == [
        QUIET, "<b>Cần quyết định</b>: Chưa so bù được mức cắt lỗ: SSI (phiên 29/12 không có giá)."]
    _two(tmp_path, d28=25.0, d30=25.0, d31=25.0)
    assert _dec(tmp_path, 31)[1:] == [QUIET]


@pytest.mark.parametrize("name", ["portfolio", "holding_plans"])
def test_an_evening_with_an_unreadable_file_is_compared_later_even_when_it_was_the_first(tmp_path, name):
    _two(tmp_path, d28=25.0, d29=23.9)
    good = (tmp_path / "_meta" / f"{name}.json").read_text(encoding="utf-8")
    _series(tmp_path, "ACB", d28=23.0, d29=23.0, d30=23.0)
    _meta(tmp_path, name, "{hỏng")
    assert "Không đọc được file" in "\n".join(_dec(tmp_path, 29))
    _meta(tmp_path, name, good)
    _series(tmp_path, "SSI", d28=25.0, d29=23.9, d30=25.0)
    assert ("SSI đóng cửa 23.90 phiên 29/12, dưới mức cắt lỗ 24.50 (hôm đó chưa kiểm được mức cắt lỗ)."
            in _dec(tmp_path, 30)[1])


def _down(*a, **k):
    raise ConnectionError("mất mạng")


@pytest.mark.parametrize("before", [None, "{hỏng"])
def test_a_first_note_that_never_left_is_caught_up_the_next_evening(tmp_path, before):
    """Chưa có mốc nào (hoặc file mốc hỏng) mà Telegram từ chối cả tối: phiên đó vẫn phải được so bù."""
    _two(tmp_path, d28=25.0, d29=24.0)
    if before:
        _meta(tmp_path, "holdings_note", before)
    with pytest.raises(RuntimeError):
        hn.run(tmp_path, D29, AT29, send=_down, sleep=lambda s: None)
    assert _state(tmp_path)["close"] is None                               # chưa gửi thì chưa được tính là đã gửi
    _two(tmp_path, d28=25.0, d29=24.0, d30=25.0)
    lines = _dec(tmp_path, 30)
    assert "SSI đóng cửa 24.00 phiên 29/12, dưới mức cắt lỗ 24.50 (hôm đó chưa gửi được tin)." in lines[1]
    assert any("Không đọc được kết quả tối trước" in x for x in lines) is bool(before)


def test_a_first_evening_without_final_prices_is_caught_up_too(tmp_path):
    _two(tmp_path, d28=25.0, d29=23.9)
    _synced(tmp_path, "2026-12-28")                                        # marker bị khoá, giá thật ra đã chốt
    assert _night(tmp_path, session=D29, now=AT29) == ("not_final", [])
    _two(tmp_path, d28=25.0, d29=23.9, d30=25.0)
    _synced(tmp_path, "2026-12-30")
    assert "SSI đóng cửa 23.90 phiên 29/12" in _dec(tmp_path, 30)[1]


def test_a_locked_mark_is_not_replaced_before_the_note_is_out(tmp_path, monkeypatch):
    """Dropbox khoá file mốc đúng lúc đọc, Telegram cũng hỏng: mốc thật còn nguyên cho tối sau."""
    _ago(tmp_path, SSI="2026-12-24")
    _two(tmp_path, d24=25.0, d25=24.0, d28=25.0, d29=25.0)
    before, real = _state(tmp_path), Path.read_text

    def locked(self, *a, **k):
        if self.name == "holdings_note.json":
            raise PermissionError("Dropbox đang giữ file")
        return real(self, *a, **k)
    with monkeypatch.context() as m:
        m.setattr(Path, "read_text", locked)
        with pytest.raises(RuntimeError):
            hn.run(tmp_path, D29, AT29, send=_down, sleep=lambda s: None)
    assert _state(tmp_path) == before


def _pending(wh, monkeypatch, reads):
    """SSI thủng mức 28/12 và 29/12 lúc còn bị cách ly; tối 30/12 đã có giá nhưng `reads` lần đọc file mốc đầu
    tiên bị khoá. Trả (trạng thái, nội dung file mốc trước tối đó)."""
    _meta(wh, "holdings_note", {
        "close": "2026-12-29", "checked": {"*": "2026-12-29", "SSI": "2026-12-25", "FPT": "2026-12-29"},
        "flags": {"SSI": "Bị cảnh báo"}, "grown": {"FPT": ["2026-12-15", 1000, 0.5]}, "qty_at": "2026-12-29"})
    _two(wh, d25=25.0, d28=23.9, d29=24.0, d30=25.0, d31=25.0)
    before, real, calls = _state(wh), Path.read_text, []

    def locked(self, *a, **k):
        if self.name == "holdings_note.json" and len(calls) < reads:
            calls.append(1)
            raise PermissionError("Dropbox đang giữ file")
        return real(self, *a, **k)
    with monkeypatch.context() as m:
        m.setattr(Path, "read_text", locked)
        status, lines = _night(wh, session=date(2026, 12, 30), now=datetime(2026, 12, 30, 19))
    assert any("Không đọc được kết quả tối trước" in x for x in lines)
    return status, before


PENDING = ("<b>Cần quyết định</b>: SSI đóng cửa 24.00 phiên 29/12, dưới mức cắt lỗ 24.50 (hôm đó chưa có giá). "
           "Cũng dưới mức phiên 28/12.")


def test_a_mark_locked_only_while_it_was_read_keeps_what_it_knew(tmp_path, monkeypatch):
    status, before = _pending(tmp_path, monkeypatch, h._READ_TRIES)
    after = _state(tmp_path)
    assert status == "sent" and after["close"] == "2026-12-30"
    assert after["checked"] == {"*": "2026-12-30", "SSI": "2026-12-25", "FPT": "2026-12-30"}
    assert {k: after[k] for k in ("flags", "grown", "qty_at")} == {k: before[k] for k in ("flags", "grown", "qty_at")}
    lines = _dec(tmp_path, 31)
    assert lines[1] == PENDING and "FPT" not in "\n".join(lines)            # FPT tối 30/12 đã so rồi


def test_a_mark_still_locked_after_sending_is_left_alone(tmp_path, monkeypatch):
    status, before = _pending(tmp_path, monkeypatch, 99)
    assert status == "sent_unmarked" and _state(tmp_path) == before
    assert _dec(tmp_path, 31)[1] == PENDING


def test_a_mark_locked_and_then_found_broken_is_written_anew(tmp_path, monkeypatch):
    real = hn._load_state
    monkeypatch.setattr(hn, "_load_state", lambda p: _meta(tmp_path, "holdings_note", "{hỏng") and real(p))
    status, _ = _pending(tmp_path, monkeypatch, h._READ_TRIES)
    monkeypatch.setattr(hn, "_load_state", real)
    assert status == "sent" and _state(tmp_path)["checked"]["SSI"] == "2026-12-30"


def test_a_crash_in_the_stop_lines_does_not_move_the_dates(tmp_path, monkeypatch):
    """Dòng thủng mức mất vì code lỗi: mốc phải đứng yên để tối sau còn báo."""
    _ago(tmp_path)
    _two(tmp_path, d28=25.0, d29=23.9)
    with monkeypatch.context() as m:
        m.setattr(hn, "_restated", lambda *a: 1 / 0)
        assert "Chưa kiểm được mức cắt lỗ (code lỗi ZeroDivisionError)." in _dec(tmp_path, 29)[1]
    _two(tmp_path, d28=25.0, d29=23.9, d30=25.0)
    assert "SSI đóng cửa 23.90 phiên 29/12, dưới mức cắt lỗ 24.50" in _dec(tmp_path, 30)[1]


def test_a_late_price_between_two_possible_levels_is_not_called_clean(tmp_path):
    """Thưởng 50% đã vào kho (78.00 → 52.00) nhưng ESOP sau đó app không đọc được: 60.00 chưa chắc là trên mức."""
    _ago(tmp_path, close="2026-12-23", GMD="2026-12-22")
    _series(tmp_path, "GMD", d01=60.0, d22=60.0, d23=60.0, d24=90.0)       # lúc đặt mức kho ghi 90
    _hold(tmp_path, _lot("GMD"), plans={"GMD": _plan(78_000.0, anchor={"date": "2026-12-01", "close": 90.0})})
    _events(("GMD", "2026-12-10", BONUS), ("GMD", "2026-12-15", "Phát hành cổ phiếu cho người lao động"))
    lines = _dec(tmp_path, 24)
    assert "Chưa so bù được mức cắt lỗ: GMD (phiên 23/12 chưa rõ mức nào đúng)." in lines[1]
    assert not any("không dưới mức" in x for x in lines)


def test_an_old_mark_with_one_date_starts_every_ticker_there(tmp_path):
    _meta(tmp_path, "holdings_note", {"close": "2026-12-29", "checked": "2026-12-28"})
    _two(tmp_path, d28=25.0, d29=24.0, d30=25.0)
    lines = _dec(tmp_path, 30)
    assert "SSI đóng cửa 24.00 phiên 29/12" in lines[1]
    assert _state(tmp_path)["checked"] == {"*": "2026-12-30", "SSI": "2026-12-30", "FPT": "2026-12-30"}


def test_a_level_changed_after_the_blind_session_is_not_applied_backwards(tmp_path):
    _ago(tmp_path, close="2026-12-29", SSI="2026-12-28")
    _two(tmp_path, d28=25.0, d29=23.9, d30=25.0)
    _hold(tmp_path, _lot("SSI"), plans={"SSI": _plan(24_000.0, set_on="2026-12-30")})
    assert _dec(tmp_path, 30)[1:] == [
        QUIET, "<b>Cần quyết định</b>: Chưa so bù được mức cắt lỗ: SSI (phiên 29/12 là trước ngày đặt mức)."]


def test_a_blind_session_on_the_day_the_level_was_typed_is_not_called_clean(tmp_path):
    """29/12 nguồn lỗi mã SSI (giá thật 23.90, mức 24.50), tối đó người dùng hạ mức còn 23.50."""
    _ago(tmp_path, close="2026-12-29", SSI="2026-12-28")
    _two(tmp_path, d28=25.0, d29=23.9, d30=25.0)
    _hold(tmp_path, _lot("SSI"), plans={"SSI": _plan(23_500.0, set_on="2026-12-29")})
    assert _dec(tmp_path, 30)[1:] == [
        QUIET, "<b>Cần quyết định</b>: Chưa so bù được mức cắt lỗ: SSI (phiên 29/12 là ngày đặt mức, app không còn giữ "
        "mức trước đó nếu có)."]


def test_a_close_below_the_level_typed_that_same_day_is_still_told(tmp_path):
    _ago(tmp_path, close="2026-12-29", SSI="2026-12-28")
    _two(tmp_path, d28=25.0, d29=23.4, d30=25.0)
    _hold(tmp_path, _lot("SSI"), plans={"SSI": _plan(23_500.0, set_on="2026-12-29")})
    assert "SSI đóng cửa 23.40 phiên 29/12, dưới mức cắt lỗ 23.50 (hôm đó chưa có giá)." in _dec(tmp_path, 30)[1]


def test_a_ticker_that_only_now_gets_a_stop_has_nothing_to_catch_up(tmp_path):
    _ago(tmp_path, close="2026-12-29")
    _two(tmp_path, d28=25.0, d29=23.9, d30=25.0)
    _hold(tmp_path, _lot("SSI"), plans={"SSI": _plan(set_on="2026-12-30")})
    assert _dec(tmp_path, 30)[1:] == [QUIET]
    assert _state(tmp_path)["checked"] == {"*": "2026-12-30", "SSI": "2026-12-30"}


# ── Có phiên hay không, một tin mỗi phiên ────────────────────────────────────

def test_holiday_sends_nothing_and_leaves_no_mark(calm, capsys):
    status, lines = _night(calm, session=date(2026, 12, 25), now=datetime(2026, 12, 25, 19, 0))
    assert (status, lines) == ("no_session", []) and "25/12" in capsys.readouterr().out
    assert not (calm / "_meta" / "holdings_note.json").exists()


def test_an_index_bar_alone_is_not_a_session(calm):
    _prices(calm, "VNINDEX", 1791.0, 1795.0, last="2026-12-25", before="2026-12-24")
    assert _night(calm, session=date(2026, 12, 25))[0] == "no_session"


def test_one_note_per_session_even_when_the_pipeline_reruns(calm):
    assert _night(calm)[0] == "sent"
    assert _night(calm, now=datetime(2026, 12, 25, 8, 20)) == ("already", [])
    assert _night(calm, force=True)[0] == "sent"
    assert _state(calm)["close"] == "2026-12-24" and _state(calm)["machine"] == "PICHU"
    for t in ("SSI", "FPT"):
        _prices(calm, t, 25.5, 25.5, last="2026-12-25", before="2026-12-24")
    assert _night(calm, session=date(2026, 12, 25))[0] == "sent"


def test_morning_catch_up_ignores_what_was_bought_after_the_session(calm):
    _prices(calm, "HPG", 27.0, 27.0)
    h.save_positions(calm, h.load_positions(calm) + [_lot("HPG", day="2026-12-25")])
    lines = _night(calm, now=datetime(2026, 12, 25, 8, 40))[1]
    assert "(phiên 24/12)" in lines[0] and not any("HPG" in x for x in lines)


def test_empty_portfolio_sends_nothing(tmp_path):
    _prices(tmp_path, "ACB", 23.0, 23.1)
    assert _night(tmp_path)[0] == "empty"
    _hold(tmp_path)
    assert _night(tmp_path)[0] == "empty"


def test_switch_off(calm, monkeypatch):
    monkeypatch.setenv(hn.ENV_SWITCH, "0")
    assert _night(calm, force=True) == ("off", [])


def test_dry_run_prints_but_does_not_send_or_write(calm, monkeypatch, capsys):
    monkeypatch.setattr(vb, "_maybe_refresh_events", lambda: pytest.fail("dry-run không được ghi kho"))
    assert _night(calm, dry_run=True) == ("dry_run", [])
    assert QUIET in capsys.readouterr().out and not (calm / "_meta" / "holdings_note.json").exists()


def test_event_refresh_runs_first_and_its_failure_is_harmless(calm, monkeypatch):
    calls: list = []

    def boom():
        calls.append(1)
        raise ConnectionError("nguồn sập")
    monkeypatch.setattr(vb, "_maybe_refresh_events", boom)
    assert _night(calm)[0] == "sent" and calls == [1]


# ── Vừa đổi ──────────────────────────────────────────────────────────────────

def _next(wh, day, ssi=25.5):
    """Phiên kế: giá FPT đứng yên, SSI theo tham số."""
    prev = "2026-12-24" if day == 25 else "2026-12-25"
    _prices(wh, "SSI", ssi, ssi, last=f"2026-12-{day}", before=prev)
    _prices(wh, "FPT", 100.0, 100.0, last=f"2026-12-{day}", before=prev)
    return _night(wh, session=date(2026, 12, day))[1]


def test_crossing_a_limit_is_told_once(calm):
    _limits(calm, max_position_pct=75.0)                                   # SSI 71.8%
    assert not any("Vừa đổi" in x for x in _night(calm)[1])                # lần đầu chỉ ghi nền
    lines = _next(calm, 25, ssi=40.0)                                      # 80.0%
    assert lines[1:] == [QUIET, "<b>Vừa đổi</b>: Vượt ngưỡng tập trung: SSI chiếm 80.0% danh mục, ngưỡng 75.0%."]
    assert not any("Vượt ngưỡng" in x for x in _next(calm, 28, ssi=41.0))


def test_a_limit_already_broken_on_the_first_night_is_told_once(calm):
    _limits(calm, max_position_pct=70.0)
    assert "<b>Vừa đổi</b>: Vượt ngưỡng tập trung: SSI chiếm 71.8% danh mục, ngưỡng 70.0%." in _night(calm)[1]
    assert not any("ngưỡng" in x for x in _next(calm, 25))


def test_low_cash_is_told_as_cash(calm):
    h.save_limits(calm, positions=h.load_positions(calm), now=NOW, cash_million=1.0)      # 1 / 36.5 triệu
    assert "<b>Vừa đổi</b>: Tiền mặt dưới ngưỡng: 2.7% danh mục, tối thiểu 5.0%." in _night(calm)[1]
    assert not any("ngưỡng" in x for x in _next(calm, 25))


def test_a_breach_after_the_cash_note_went_stale_is_told_with_the_reason(calm):
    """Mua thêm làm tiền mặt đã ghi thành cũ: mẫu số đổi, nhưng mã vượt ngưỡng vẫn phải được nói."""
    _limits(calm, max_position_pct=75.0)
    h.save_limits(calm, positions=h.load_positions(calm), now=NOW, cash_million=100.0)
    assert not any("ngưỡng" in x for x in _night(calm)[1])
    assert _state(calm)["basis"] == "cash" and _state(calm)["checks"]["ticker"] == "pass"
    h.save_positions(calm, [_lot("SSI", 2000), _lot("FPT", 100, 90_000.0)])
    lines = _next(calm, 25)
    assert ("<b>Vừa đổi</b>: Vượt ngưỡng tập trung: SSI chiếm 83.6% danh mục, ngưỡng 75.0% (chưa tính tiền mặt, "
            "ghi lại tiền mặt để tính đúng).") in lines
    assert _state(calm)["basis"] == "stock"
    assert not any("ngưỡng" in x for x in _next(calm, 28))


def _bonus(wh, ssi=1500, extra=()):
    """GMD 1,000 cp thưởng 50% ngày 24/12, giá 90 → 60; ngưỡng ngành 35%. Ngành chứng khoán thật ra 29.4%,
    tính theo số lượng GMD cũ là 38.5%."""
    _sectors(wh, SSI=_BROKER)
    lots = [_lot("GMD"), _lot("SSI", ssi), *extra]
    _hold(wh, *lots, plans={"SSI": _plan(20_000.0), "GMD": _plan(stop=None, reason="giữ", order=False)})
    h.save_limits(wh, positions=lots, now=NOW, max_sector_pct=35.0, sizing={"max_position_pct": 100.0})
    _series(wh, "SSI", **{f"d{d}": 25.0 for d in (22, 23, 24, 25, 28)})
    _series(wh, "GMD", d22=90.0, d23=90.0)
    _night(wh, session=date(2026, 12, 23), now=datetime(2026, 12, 23, 19))
    _series(wh, "GMD", d22=90.0, d23=90.0, **{f"d{d}": 60.0 for d in (24, 25, 28)})
    _events(("GMD", "2026-12-24", BONUS))
    return lots


def _on(wh, day, **kw):
    return _night(wh, session=date(2026, 12, day), now=datetime(2026, 12, day, 19), **kw)[1]


OLD_QTY = ("Số lượng GMD có thể cần cập nhật vì có chia thêm cổ phiếu ngày 24/12: ở trang Danh mục, xoá vị thế cũ rồi "
           "thêm lại với số lượng và giá mua sau khi chia, giữ nguyên ngày mua cũ. Trong lúc chờ, tỉ trọng tính cả "
           "phần mới.")
NEW_SHARES = "đã tính cổ phiếu mới của GMD, số lượng trong danh mục chưa cập nhật"


def test_new_shares_are_counted_until_the_quantity_in_the_portfolio_changes(calm):
    """Thưởng 50%: giá chia ngay, số lượng trong danh mục còn cũ, nên tỉ trọng mã khác tăng GIẢ."""
    _bonus(calm)
    lines = _on(calm, 24)
    assert OLD_QTY in lines and not any("Vượt ngưỡng" in x for x in lines)
    assert _state(calm)["checks"]["sector"] == "pass"
    assert _state(calm)["qty"] == {"GMD": 1000, "SSI": 1500}
    assert _state(calm)["grown"] == {"GMD": ["2026-12-24", 1000, 0.5]}
    lines = _on(calm, 25)                                                  # tối sau: vẫn đúng, không nhắc lại
    assert not any("ngưỡng" in x or "Số lượng" in x for x in lines)
    h.save_positions(calm, [_lot("GMD", 1500), _lot("SSI", 1500)])
    lines = _on(calm, 28)
    assert not any("ngưỡng" in x or "Số lượng" in x for x in lines) and _state(calm)["grown"] == {}


def test_a_real_breach_on_the_bonus_evening_is_told(calm):
    lots = _bonus(calm)
    h.save_positions(calm, [*lots, _lot("SSI", 10_000, 25_000.0, "2026-12-24")])
    # 11,500×25 / (11,500×25 + 1,500×60) = 76.2%
    assert (f"<b>Vừa đổi</b>: Vượt ngưỡng tập trung: Ngành {_group(calm)} chiếm 76.2% danh mục, ngưỡng 35.0% "
            f"({NEW_SHARES}).") in _on(calm, 24)
    h.save_positions(calm, [_lot("GMD", 1500), _lot("SSI", 11_500)])
    assert not any("ngưỡng" in x for x in _on(calm, 25))


def _group(wh):
    return h.sector_map(wh)["SSI"]


def test_new_shares_belong_to_lots_bought_before_the_ex_date_only(calm):
    """Lô mua đúng ngày 24/12 không được chia; quyền tiền mặt không đổi số cổ phiếu."""
    _bonus(calm, ssi=4000, extra=[_lot("GMD", 1000, 60_000.0, "2026-12-24")])
    _on(calm, 24)
    # 100 / (100 + 1,500×60 + 1,000×60) triệu = 40.0%; chia cả lô mới thì chỉ còn 35.7%
    h.save_limits(calm, positions=h.load_positions(calm), now=NOW, max_sector_pct=39.0)
    _meta(calm, "holdings_note", {**_state(calm), "checks": {}})
    assert any("chiếm 40.0% danh mục" in x and NEW_SHARES in x for x in _on(calm, 25))


def test_a_quantity_already_updated_before_the_note_is_not_grown_again(calm):
    _bonus(calm)
    h.save_positions(calm, [_lot("GMD", 1500), _lot("SSI", 1500)])
    for kw in ({}, {"force": True}):                                       # gửi lại cũng không nhân thêm lần nữa
        assert not any("Số lượng" in x for x in _on(calm, 24, **kw)) and _state(calm)["grown"] == {}


def test_a_resend_does_not_grow_the_same_bonus_twice(calm, monkeypatch):
    _bonus(calm)
    monkeypatch.setattr(hn, "MAX_LINES", 3)
    assert OLD_QTY not in _on(calm, 24)                                    # bị cắt: chưa được coi là đã nhắc
    monkeypatch.setattr(hn, "MAX_LINES", 10)
    assert OLD_QTY in _on(calm, 24, force=True)
    assert _state(calm)["grown"] == {"GMD": ["2026-12-24", 1000, 0.5]}
    assert OLD_QTY not in _on(calm, 25)


def test_two_share_events_add_up_while_the_quantity_is_still_old(calm):
    _bonus(calm)
    _on(calm, 24)
    _events(("GMD", "2026-12-24", BONUS), ("GMD", "2026-12-25", "Trả cổ tức bằng cổ phiếu, tỷ lệ 10:1"),
            ("GMD", "2026-12-25", "Trả cổ tức bằng tiền mặt, tỷ lệ 10%"))
    assert any("Số lượng GMD" in x and "25/12" in x for x in _on(calm, 25))
    ex, qty, ratio = _state(calm)["grown"]["GMD"]
    assert (ex, qty) == ("2026-12-25", 1000) and ratio == pytest.approx(0.65)


def test_buying_on_the_ex_date_is_not_a_correction_of_the_old_quantity(calm):
    """Mua thêm 100 GMD đúng ngày 24/12: 1,000 cổ cũ vẫn chưa cộng phần thưởng."""
    lots = _bonus(calm)
    h.save_positions(calm, [*lots, _lot("GMD", 100, 60_000.0, "2026-12-24")])
    lines = _on(calm, 24)
    assert OLD_QTY in lines and not any("Vượt ngưỡng" in x for x in lines)
    assert _state(calm)["grown"] == {"GMD": ["2026-12-24", 1000, 0.5]}
    h.save_positions(calm, [*lots, _lot("GMD", 100, 60_000.0, "2026-12-24"), _lot("GMD", 700, 60_000.0, "2026-12-25")])
    assert not any("ngưỡng" in x for x in _on(calm, 25))
    assert _state(calm)["grown"] == {"GMD": ["2026-12-24", 1000, 0.5]}
    h.save_positions(calm, [_lot("GMD", 1500), _lot("SSI", 1500), _lot("GMD", 800, 60_000.0, "2026-12-24")])
    _on(calm, 28)
    assert _state(calm)["grown"] == {}


@pytest.mark.parametrize("old,new", [(1000, 500), (1001, 500), (1001, 501)])        # 500.5: cổ phiếu lẻ
def test_the_new_shares_entered_as_their_own_lot_end_the_waiting(calm, old, new):
    _bonus(calm)
    lots = [_lot("GMD", old), _lot("SSI", 1500)]
    h.save_positions(calm, lots)
    _meta(calm, "holdings_note", {**_state(calm), "qty": {"GMD": old, "SSI": 1500}})
    _on(calm, 24)
    assert _state(calm)["grown"] == {"GMD": ["2026-12-24", old, 0.5]}
    h.save_positions(calm, [*lots, _lot("GMD", new, 60_000.0, "2026-12-28")])
    assert not any("ngưỡng" in x or "Số lượng" in x for x in _on(calm, 28))
    assert _state(calm)["grown"] == {}


def test_new_shares_already_entered_as_a_lot_on_the_ex_date_need_no_reminder(calm):
    lots = _bonus(calm)
    h.save_positions(calm, [*lots, _lot("GMD", 500, 60_000.0, "2026-12-24")])
    assert not any("Số lượng" in x for x in _on(calm, 24)) and _state(calm)["grown"] == {}


def test_selling_old_shares_keeps_the_pending_bonus_with_the_new_quantity(calm):
    lots = _bonus(calm)
    _on(calm, 24)
    h.save_positions(calm, [_lot("GMD", 800), lots[1]])                    # 37.5 / (37.5 + 72) triệu = 34.2%
    assert not any("ngưỡng" in x for x in _on(calm, 25))
    assert _state(calm)["grown"] == {"GMD": ["2026-12-24", 800, 0.5]}
    h.save_positions(calm, [_lot("GMD", 1200), lots[1]])
    _on(calm, 28)
    assert _state(calm)["grown"] == {}


def test_a_sale_before_the_note_of_the_bonus_evening_is_not_a_correction(calm):
    lots = _bonus(calm)
    h.save_positions(calm, [_lot("GMD", 800), lots[1]])
    assert OLD_QTY in _on(calm, 24) and _state(calm)["grown"] == {"GMD": ["2026-12-24", 800, 0.5]}
    h.save_positions(calm, [lots[1]])                                      # bán hết: không còn gì để nhắc
    _on(calm, 25)
    assert _state(calm)["grown"] == {}


@pytest.mark.parametrize("evening", ["force", "next"])
def test_the_bonus_survives_an_evening_with_an_unreadable_portfolio(calm, evening):
    _bonus(calm)
    _series(calm, "ACB", d23=23.0, d24=23.0, d25=23.0)
    good = (calm / "_meta" / "portfolio.json").read_text(encoding="utf-8")
    _meta(calm, "portfolio", "{hỏng")
    assert "Không đọc được file danh mục" in _on(calm, 24)[0]
    _meta(calm, "portfolio", good)
    lines = _on(calm, 24, force=True) if evening == "force" else _on(calm, 25)
    assert OLD_QTY in lines and not any("Vượt ngưỡng" in x for x in lines)


def test_a_mark_of_the_old_version_still_counts_the_bonus_when_resent(calm):
    _bonus(calm)
    _meta(calm, "holdings_note", {"close": "2026-12-24", "checks": {"sector": "pass"}, "flags": {}, "stops": {}})
    lines = _on(calm, 24, force=True)
    assert OLD_QTY in lines and not any("Vượt ngưỡng" in x for x in lines)


def test_a_ticker_without_a_bar_since_the_ex_date_is_not_grown(calm):
    """Mã bị cách ly: giá trong kho còn là giá TRƯỚC khi chia, nhân thêm số lượng là đếm hai lần."""
    _bonus(calm, ssi=2500)
    _series(calm, "GMD", d22=90.0, d23=90.0)
    _meta(calm, "holdings_note", {**_state(calm), "checks": {}})
    assert any("chiếm 41.0% danh mục, ngưỡng 35.0%." in x for x in _on(calm, 24))         # 62.5 / 152.5


@pytest.mark.parametrize("title,bought", [("Trả cổ tức bằng tiền mặt, tỷ lệ 10%", "2026-10-02"),
                                          (BONUS, "2026-12-24")])          # mua đúng ngày GDKHQ: không được chia
def test_quantity_is_not_questioned_when_no_shares_were_added(calm, title, bought):
    _prices(calm, "GMD", 60.0, 60.0)
    _limits(calm, max_position_pct=60.0)
    h.save_positions(calm, h.load_positions(calm) + [_lot("GMD", 3000, 60_000.0, bought)])
    _events(("GMD", "2026-12-24", title))
    lines = _night(calm)[1]
    assert not any("Số lượng" in x for x in lines) and any("Vượt ngưỡng tập trung: GMD" in x for x in lines)


def test_an_unknown_evening_does_not_erase_the_baseline(calm):
    sectors = calm / "_meta" / "industry_classification.parquet"

    def classify():
        pd.DataFrame({"ticker": ["SSI", "FPT"], "primary_industry": [_BROKER, _BANK]}).to_parquet(sectors)
    h.save_limits(calm, positions=h.load_positions(calm), now=NOW, max_sector_pct=75.0)
    classify()
    _night(calm)
    assert _state(calm)["checks"]["sector"] == "pass"                      # 71.8%
    sectors.unlink()
    _next(calm, 25)
    assert _state(calm)["checks"]["sector"] == "pass"
    classify()
    assert any("Vượt ngưỡng tập trung: Ngành" in x for x in _next(calm, 28, ssi=40.0))


def test_unreadable_limits_are_said_and_keep_the_baseline(calm):
    _limits(calm, max_position_pct=70.0)
    _night(calm)
    before = _state(calm)["checks"]
    assert before["ticker"] == "fail"
    _meta(calm, "holding_limits", "{hỏng")
    lines = _next(calm, 25)
    assert any("holding_limits.json" in x and "chưa kiểm" in x for x in lines)
    assert _state(calm)["checks"] == before


def test_slow_exit_line_does_not_reveal_the_size(calm):
    _limits(calm, max_position_pct=100.0, max_adv_pct=10.0)
    _night(calm)
    lots = [_lot("SSI", 700_000), _lot("FPT", 100)]
    h.save_positions(calm, lots)
    text = "\n".join(_next(calm, 25))
    assert "SSI cần hơn một phiên mới bán hết" in text and "7 phiên" not in text and "700" not in text


def _flags(monkeypatch, rows, active=True, error=None):
    monkeypatch.setattr(es, "view", lambda wh, tickers, session: {
        "active": active, "error": error, "rows": {t: {
            "known": rows.get(t) is not None, "label": rows.get(t) or "", "as_of": "2026-12-24",
            "why": "" if rows.get(t) is not None else "không gọi được DNSE"} for t in tickers}})


def test_exchange_flag_changes_are_told_once(calm, monkeypatch):
    _flags(monkeypatch, {"SSI": "", "FPT": "Bị cảnh báo"})
    assert not any("Cờ của Sở" in x for x in _night(calm)[1])
    _flags(monkeypatch, {"SSI": "Bị kiểm soát", "FPT": "Bị cảnh báo"})
    assert '<b>Vừa đổi</b>: Cờ của Sở cho SSI đổi từ "không có cờ" sang "Bị kiểm soát".' in _next(calm, 25)
    assert not any("Cờ của Sở" in x for x in _next(calm, 28))


def test_losing_the_flag_check_is_told_once_and_does_not_forget_the_label(calm, monkeypatch):
    _flags(monkeypatch, {"SSI": "", "FPT": ""})
    _night(calm)
    _flags(monkeypatch, {}, error="không gọi được DNSE")
    assert any("Chưa kiểm được cờ của Sở: SSI, FPT (không gọi được DNSE)." in x for x in _next(calm, 25))
    assert not any("cờ của Sở" in x for x in _next(calm, 28))
    _flags(monkeypatch, {"SSI": "Bị kiểm soát", "FPT": ""})
    _prices(calm, "SSI", 25.5, 25.5, last="2026-12-29", before="2026-12-28")
    assert any('SSI đổi từ "không có cờ" sang "Bị kiểm soát"' in x
               for x in _night(calm, session=date(2026, 12, 29))[1])


def test_flags_that_cannot_be_checked_from_the_first_night_are_told_once(calm, monkeypatch):
    """Probe đạt rồi connector hỏng luôn: chưa mã nào từng có nhãn, vẫn phải nói là chưa kiểm được."""
    _flags(monkeypatch, {}, error="không gọi được DNSE")
    assert "<b>Vừa đổi</b>: Chưa kiểm được cờ của Sở: SSI, FPT (không gọi được DNSE)." in _night(calm)[1]
    assert not any("cờ của Sở" in x for x in _next(calm, 25))
    h.save_positions(calm, h.load_positions(calm) + [_lot("HPG")])         # mã mới mua khi nguồn còn hỏng
    _prices(calm, "HPG", 27.0, 27.0, last="2026-12-28", before="2026-12-25")
    assert any("Chưa kiểm được cờ của Sở: HPG (" in x for x in _next(calm, 28))


def test_a_flag_found_by_the_first_check_that_works_is_told(calm, monkeypatch):
    _flags(monkeypatch, {}, error="không gọi được DNSE")
    _night(calm)
    _flags(monkeypatch, {"SSI": "Bị hạn chế giao dịch", "FPT": ""})
    lines = _next(calm, 25)
    assert '<b>Vừa đổi</b>: Đã kiểm được cờ của Sở: SSI "Bị hạn chế giao dịch".' in lines
    assert not any("cờ của Sở" in x for x in _next(calm, 28))


def test_flags_that_were_never_switched_on_are_not_mentioned(calm, monkeypatch):
    _flags(monkeypatch, {}, active=False)
    text = "\n".join(_night(calm)[1])
    assert "Sở" not in text and _state(calm)["flags"] == {}


# ── Sắp tới ──────────────────────────────────────────────────────────────────

def test_upcoming_ex_dates_of_held_tickers_only(calm):
    _events(("FPT", "2026-12-31", "Trả cổ tức bằng cổ phiếu, tỷ lệ 10:1"),
            ("SSI", "2027-01-01", "Tổ chức ĐHĐCĐ bất thường"),             # không đổi giá
            ("SSI", "2027-01-04", "Trả cổ tức bằng tiền mặt, tỷ lệ 10%"),  # ngoài 7 ngày
            ("VCB", "2026-12-30", "Trả cổ tức bằng tiền mặt, tỷ lệ 5%"))   # không giữ
    assert _night(calm)[1] == [
        "<b>Danh mục +1.4%, VN-Index −0.5%; do SSI</b> (phiên 24/12)", QUIET,
        "<b>Sắp tới</b>: FPT không hưởng quyền 31/12: Trả cổ tức bằng cổ phiếu, tỷ lệ 10:1."]


def test_an_upcoming_event_without_a_ratio_is_not_called_an_ex_date(calm):
    _events(("SSI", "2026-12-30", "Phát hành cổ phiếu cho người lao động"))
    assert "<b>Sắp tới</b>: SSI có sự kiện 30/12: Phát hành cổ phiếu cho người lao động." in _night(calm)[1]


def test_more_than_three_upcoming_dates_say_how_many_are_left(calm):
    names = ["FPT", "SSI", "VCB", "HPG", "ACB"]
    for t in names:
        _prices(calm, t, 25.0, 25.0)
    _hold(calm, *map(_lot, names))
    _events(*((t, f"2026-12-{27 + i}", "Trả cổ tức bằng tiền mặt, tỷ lệ 10%") for i, t in enumerate(names)))
    lines = [x for x in _night(calm)[1] if "không hưởng quyền" in x]
    assert len(lines) == 3 and "29/12" in lines[2] and lines[2].endswith("(còn 2 lịch nữa trong 7 ngày tới).")


def test_an_old_or_missing_calendar_is_said(calm):
    cache = ev._META / ev.UPCOMING_EVENTS_PATH.name
    old = datetime(2026, 12, 10, 19).timestamp()
    os.utime(cache, (old, old))
    assert any("Lịch quyền cập nhật lần cuối 10/12" in x for x in _night(calm)[1])
    cache.unlink()
    assert any("Chưa có lịch quyền" in x for x in _night(calm, force=True)[1])


def test_an_old_calendar_names_the_expired_key_but_not_after_it_was_replaced(calm, monkeypatch):
    import vnstock_source_keys as sk
    cache = ev._META / ev.UPCOMING_EVENTS_PATH.name
    old = datetime(2026, 12, 11, 19).timestamp()
    os.utime(cache, (old, old))
    monkeypatch.setattr(sk, "fingerprint", lambda: "cũ")
    sk.fhsc_answered(expired=True)
    assert ("Lịch quyền cập nhật lần cuối 11/12 (khoá FHSC hết hạn), có thể thiếu ngày không hưởng quyền."
            in _night(calm)[1])
    monkeypatch.setattr(sk, "fingerprint", lambda: "mới")
    assert ("Lịch quyền cập nhật lần cuối 11/12, có thể thiếu ngày không hưởng quyền."
            in _night(calm, force=True)[1])


# ── Cảnh báo giá ─────────────────────────────────────────────────────────────

BOTH_QUIET = "Không mã nào đóng cửa dưới mức cắt lỗ, không cảnh báo giá nào bị chạm."


def _alert(ticker, condition, target=0.0, made="2026-12-23T19:30:00", expires="2027-03-23", **rest):
    return {"ticker": ticker, "condition": condition, "target": target, "fired": False, "created_at": made,
            "note": "", "expires": expires, **rest}


def _alerts(wh, *alerts):
    _meta(wh, "price_alerts", list(alerts))


def _on_file(wh):
    return pa.load(pa.alerts_path(wh))


def test_a_price_alert_comes_right_after_the_stop_lines_and_is_told_once(calm):
    _prices(calm, "SSI", 25.0, 23.9)
    _hold(calm, _lot("SSI"), _lot("FPT", 100, 90_000.0),
          plans={"SSI": _plan(), "FPT": _plan(80_000.0, order=False)})
    _alerts(calm, _alert("FPT", "above", 99_000.0))
    lines = _night(calm)[1]
    assert lines[1].startswith("<b>Cần quyết định</b>: SSI đóng cửa 23.90, dưới mức cắt lỗ 24.50")
    assert lines[2].startswith("Chưa có lệnh cắt lỗ")
    assert lines[3] == "FPT đóng cửa 100.00, lên tới mức báo 99.00 đặt ngày 23/12."
    assert not any("cảnh báo giá nào" in x or x == QUIET for x in lines)
    assert [a["fired"] for a in _on_file(calm)] == [True] and _state(calm)["alerts_checked"]
    assert not any("mức báo" in x or "Đã chạm" in x for x in _next(calm, 25))


def test_an_alert_whose_note_never_left_is_told_the_next_evening(calm):
    _alerts(calm, _alert("FPT", "above", 99_000.0))
    with pytest.raises(RuntimeError):
        hn.run(calm, S, NOW, send=_down, sleep=lambda s: None)
    assert _on_file(calm)[0]["fired"] is False and _state(calm)["alerts_checked"] == {}
    assert ("<b>Cần quyết định</b>: FPT ngày 24/12 đóng cửa 100.00, lên tới mức báo 99.00 đặt ngày 23/12."
            in _next_series(calm))


def _next_series(wh):
    _series(wh, "SSI", d23=25.0, d24=25.5, d25=25.5)
    _series(wh, "FPT", d23=100.0, d24=100.0, d25=98.0)
    return _night(wh, session=date(2026, 12, 25), now=datetime(2026, 12, 25, 19))[1]


def test_untouched_alerts_join_the_all_clear(calm):
    _alerts(calm, _alert("FPT", "above", 120_000.0), _alert("VNINDEX", "below", 1_700.0))
    assert _night(calm)[1][1:] == [BOTH_QUIET]


def test_a_touched_alert_does_not_hide_that_the_stops_are_fine(calm):
    _alerts(calm, _alert("FPT", "above", 99_000.0))
    lines = _night(calm)[1]
    assert lines[1] == QUIET and lines[2].startswith("<b>Cần quyết định</b>: FPT đóng cửa 100.00")


def test_a_broken_stop_is_not_introduced_by_calm_alerts(calm):
    _prices(calm, "SSI", 25.0, 23.9)
    _alerts(calm, _alert("FPT", "above", 120_000.0))
    assert _night(calm)[1][1].startswith("<b>Cần quyết định</b>: SSI đóng cửa 23.90, dưới mức cắt lỗ 24.50")


def test_untouched_alerts_without_any_stop_only_speak_for_themselves(calm):
    _hold(calm, _lot("SSI"))
    _alerts(calm, _alert("FPT", "above", 120_000.0))
    assert _night(calm)[1][1:] == ["Không cảnh báo giá nào bị chạm.", "Chưa đặt mức cắt lỗ: SSI."]


def test_an_alert_still_waiting_for_its_price_is_not_called_untouched(calm):
    """Bar VN-Index hay về trễ một phiên: chưa so được thì nói tên, tối sau so bù."""
    _alerts(calm, _alert("FPT", "above", 120_000.0), _alert("VNINDEX", "below", 1_795.0),
            _alert("HPG", "below", 20_000.0))
    _series(calm, "VNINDEX", d22=1800.0, d23=1800.0)
    _series(calm, "HPG", d22=27.0, d23=27.0)
    assert _night(calm)[1][1:] == [
        QUIET, "Chưa có giá phiên này để so cảnh báo giá: VNINDEX, HPG, tối sau kiểm bù."]
    _series(calm, "VNINDEX", d22=1800.0, d23=1800.0, d24=1791.0)
    assert any("VNINDEX ngày 24/12 đóng cửa 1,791.00" in x for x in _next(calm, 25))


def test_an_index_bar_that_is_late_as_usual_is_not_repeated_every_evening(calm):
    """Tiêu đề đã nói VN-Index chưa có số: khỏi thêm một dòng mỗi tối, câu yên ổn chỉ nói về cổ phiếu."""
    index = _alert("VNINDEX", "below", 1_600.0)
    _alerts(calm, _alert("FPT", "above", 120_000.0), index)
    _series(calm, "VNINDEX", d22=1800.0, d23=1800.0)
    lines = _night(calm)[1]
    assert "VN-Index chưa có số" in lines[0] and lines[1:] == [
        "Không mã nào đóng cửa dưới mức cắt lỗ, không cảnh báo giá cổ phiếu nào bị chạm."]
    _alerts(calm, index)                                        # không cảnh báo cổ phiếu nào được so: đừng nói gì
    assert _night(calm, force=True)[1][1:] == [QUIET]


def test_an_index_two_sessions_behind_is_named(calm):
    _series(calm, "SSI", d22=25.0, d23=25.0, d24=25.5)
    _series(calm, "VCB", d22=60.0, d23=60.0, d24=60.0)
    _series(calm, "VNINDEX", d21=1800.0, d22=1800.0)
    _alerts(calm, _alert("FPT", "above", 120_000.0), _alert("VNINDEX", "below", 1_600.0, made="2026-12-21T09:00:00"))
    assert _night(calm)[1][1:] == [
        QUIET, "Cảnh báo giá chưa kiểm được vì thiếu giá: VNINDEX (giá mới nhất 22/12)."]


def _two_behind(wh):
    """HPG có cảnh báo mà thiếu giá hai phiên 23 và 24/12."""
    _series(wh, "VCB", d22=60.0, d23=60.0, d24=60.0)
    _series(wh, "HPG", d21=27.0, d22=27.0)
    _alerts(wh, _alert("FPT", "above", 120_000.0), _alert("HPG", "below", 20_000.0, made="2026-12-21T09:00:00"))


def test_an_alert_that_missed_two_sessions_is_not_called_untouched(calm):
    _two_behind(calm)
    assert _night(calm)[1][1:] == [QUIET, "Cảnh báo giá chưa kiểm được vì thiếu giá: HPG (giá mới nhất 22/12)."]


def test_the_all_clear_does_not_cover_an_alert_whose_line_was_cut(calm, monkeypatch):
    _two_behind(calm)
    _hold(calm, _lot("SSI"), _lot("FPT", 100, 90_000.0), _lot("VCB"), plans={"SSI": _plan(), "FPT": _plan(80_000.0)})
    monkeypatch.setattr(hn, "MAX_LINES", 3)
    assert _night(calm)[1][1:] == [QUIET, "Còn 2 dòng nữa ở trang Danh mục."]


def test_an_average_alert_without_enough_sessions_never_joins_the_all_clear(calm):
    _alerts(calm, _alert("FPT", "above", 120_000.0), _alert("SSI", "ma50_below"))
    assert _night(calm)[1][1] == QUIET                           # tối đầu nói "chưa đủ 51 phiên"
    lines = _next_series(calm)
    assert lines[1:] == [QUIET]                                  # tối sau không nhắc, cũng không gọi là yên


def _locked_while_read(monkeypatch, reads):
    """`reads` lần đọc holdings_note.json đầu tiên bị khoá."""
    real, calls = Path.read_text, []

    def locked(self, *a, **k):
        if self.name == "holdings_note.json" and len(calls) < reads:
            calls.append(1)
            raise PermissionError("Dropbox đang giữ file")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", locked)


@pytest.mark.parametrize("reads,status", [(h._READ_TRIES, "sent"), (99, "sent_unmarked")])
def test_alerts_told_while_the_mark_was_locked_are_not_told_again(calm, monkeypatch, reads, status):
    """Khoá lúc đọc rồi mở, hay khoá cả tối: tối sau không nói lại thành "Đã chạm trong phiên … lúc 15:00"."""
    touched = _alert("FPT", "above", 99_000.0)
    waits = _alert("SSI", "below", 20_000.0, made="2026-12-22T19:00:00")
    live = _alert("SSI", "above", 25_400.0, fired=True, fired_at="2026-12-24T10:12:00", fired_price=25_400.0)
    _alerts(calm, touched, waits, live)
    old = {pa.alert_key(a): "2026-12-23" for a in (touched, waits)}
    _meta(calm, "holdings_note", {"close": "2026-12-23", "checked": {"*": "2026-12-23"}, "alerts_checked": old})
    with monkeypatch.context() as m:
        _locked_while_read(m, reads)
        got, lines = _night(calm)
    assert got == status and any("mức báo 99.00" in x for x in lines) and any("lúc 10:12" in x for x in lines)
    if status == "sent":                                         # chưa báo gì về nó: giữ mốc trong file
        assert _state(calm)["alerts_checked"][pa.alert_key(waits)] == "2026-12-23"
    lines = "\n".join(_next_series(calm))
    assert "lúc 15:00" not in lines and "mức báo" not in lines
    assert ("lúc 10:12" in lines) is (status == "sent_unmarked")   # khoá cả tối: không còn chỗ nào ghi là đã nhắc


def test_an_alert_on_a_ticker_without_a_final_price_waits(calm):
    """HPG không nằm trong danh mục: nút 📥 để lại bar dở 24.0, tối updater không lấy được mã này."""
    _prices(calm, "HPG", 27.0, 24.0)
    _failed(calm, "HPG", covered="2026-12-24")
    _alerts(calm, _alert("HPG", "below", 25_000.0))
    assert "Chưa có giá phiên này để so cảnh báo giá: HPG, tối sau kiểm bù." in _night(calm)[1]
    assert _on_file(calm)[0]["fired"] is False


def test_alerts_are_left_alone_while_prices_are_not_final(calm):
    _synced(calm, "2026-12-23")
    _alerts(calm, _alert("FPT", "above", 99_000.0))
    before = _on_file(calm)
    status, lines = _night(calm, force=True)
    assert status == "sent" and "Giá phiên này chưa chốt nên chưa kiểm cảnh báo giá, tin sau kiểm bù." in lines
    assert "mức báo" not in "\n".join(lines)
    assert _on_file(calm) == before and _state(calm)["alerts_checked"] == {}
    _alerts(calm, {**_alert("FPT", "above", 99_000.0), "fired": True, "fired_at": "2026-12-01T15:00:00"})
    assert not any("cảnh báo giá" in x for x in _night(calm, force=True)[1])                # không có gì đang chờ


def test_a_cut_alert_line_is_not_marked_and_comes_back(calm, monkeypatch):
    _alerts(calm, _alert("FPT", "above", 120_000.0, expires="2026-12-20"))
    monkeypatch.setattr(hn, "MAX_LINES", 1)
    assert not any("hết hạn" in x for x in _night(calm)[1])
    assert "expired" not in _on_file(calm)[0]
    monkeypatch.setattr(hn, "MAX_LINES", 10)
    assert any("Cảnh báo giá hết hạn, thôi kiểm: FPT &gt;= 120.00." in x for x in _next(calm, 25))
    assert _on_file(calm)[0]["expired"] is True


def test_a_cut_note_about_a_short_price_history_comes_back(calm, monkeypatch):
    _alerts(calm, _alert("FPT", "ma50_below"))
    monkeypatch.setattr(hn, "MAX_LINES", 1)
    assert not any("51 phiên" in x for x in _night(calm)[1])
    monkeypatch.setattr(hn, "MAX_LINES", 10)
    assert any("Chưa so được vì chưa đủ 51 phiên giá: FPT" in x for x in _next(calm, 25))
    assert not any("51 phiên" in x for x in _next(calm, 28))


def test_a_crash_in_the_alert_check_keeps_the_stop_lines_and_the_old_marks(calm, monkeypatch):
    _prices(calm, "SSI", 25.0, 23.9)
    _meta(calm, "holdings_note", {"close": "2026-12-23", "alerts_checked": {"k": "2026-12-23"}})
    monkeypatch.setattr(pa, "gather", lambda *a, **k: 1 / 0)
    lines = _night(calm)[1]
    assert "SSI đóng cửa 23.90" in lines[1]
    assert "Chưa kiểm được cảnh báo giá (code lỗi ZeroDivisionError)." in lines[2:]
    assert _state(calm)["alerts_checked"] == {"k": "2026-12-23"}


def test_a_sent_note_whose_alert_mark_cannot_be_saved_is_still_a_sent_note(calm, monkeypatch, capsys):
    def locked(*a):
        raise PermissionError("Dropbox đang giữ file")
    _alerts(calm, _alert("FPT", "above", 99_000.0))
    monkeypatch.setattr(pa, "save_printed", locked)
    assert _night(calm)[0] == "sent" and _state(calm)["close"] == "2026-12-24"
    assert "price_alerts.json" in capsys.readouterr().out


def test_an_unreadable_portfolio_does_not_pass_the_alerts_off_as_checked(calm):
    _alerts(calm, _alert("FPT", "above", 99_000.0))
    _prices(calm, "ACB", 23.0, 23.0)
    _meta(calm, "portfolio", "{hỏng")
    assert "chưa kiểm mức cắt lỗ, cảnh báo giá và hạn quyền mua" in _night(calm)[1][0]
    assert _on_file(calm)[0]["fired"] is False and _state(calm)["alerts_checked"] == {}


# ── Danh mục trống ───────────────────────────────────────────────────────────

@pytest.fixture
def bare(tmp_path):
    """Không giữ mã nào; phiên 24/12 có giao dịch."""
    _prices(tmp_path, "ACB", 23.0, 23.1)
    _prices(tmp_path, "FPT", 100.0, 100.0)
    _prices(tmp_path, "VNINDEX", 1800.0, 1791.0)
    return tmp_path


def test_a_touched_alert_is_told_even_with_an_empty_portfolio(bare):
    _alerts(bare, _alert("FPT", "above", 99_000.0))
    assert _night(bare) == ("sent", [
        "<b>Danh mục trống, VN-Index −0.5%</b> (phiên 24/12)",
        "<b>Cần quyết định</b>: FPT đóng cửa 100.00, lên tới mức báo 99.00 đặt ngày 23/12."])
    assert _on_file(bare)[0]["fired"] is True
    assert _night(bare) == ("already", [])
    assert _night(bare, force=True)[1][1] == "<b>Cần quyết định</b>: Đã chạm trong phiên: FPT &gt;= 99.00 lúc 15:00."


def test_a_quiet_evening_with_an_empty_portfolio_only_remembers_what_was_checked(bare):
    _alerts(bare, _alert("FPT", "above", 120_000.0), _alert("VNINDEX", "below", 1_600.0))
    _series(bare, "VNINDEX", d22=1800.0, d23=1800.0)                       # trễ một phiên: tối nào cũng vậy
    assert _night(bare) == ("empty", [])
    st = _state(bare)
    assert [k.split("|")[0] for k in st["alerts_checked"]] == ["FPT"] and st["close"] is None
    _prices(bare, "ACB", 23.0, 23.1, last="2026-12-25", before="2026-12-24")
    _series(bare, "VNINDEX", d22=1800.0, d23=1800.0, d24=1590.0)
    lines = _night(bare, session=date(2026, 12, 25))[1]
    assert "VNINDEX ngày 24/12 đóng cửa 1,590.00" in lines[1]


@pytest.mark.parametrize("target,status", [(120_000.0, "empty"), (99_000.0, "sent")])
def test_a_portfolio_file_missing_for_one_evening_does_not_lose_that_session(calm, target, status):
    """Dropbox chưa tải xong portfolio.json tối 24/12 thì trông như danh mục trống: tối sau vẫn so bù SSI."""
    _meta(calm, "holdings_note", {"close": "2026-12-23", "checked": {"*": "2026-12-23"}, "qty": {"SSI": 1000}})
    _alerts(calm, _alert("FPT", "above", target))
    lots = h.load_positions(calm)
    _prices(calm, "ACB", 23.0, 23.0)
    (calm / "_meta" / "portfolio.json").unlink()
    assert _night(calm)[0] == status
    assert _state(calm)["checked"] == {"*": "2026-12-23"} and _state(calm)["qty"] == {"SSI": 1000}
    h.save_positions(calm, lots)
    _series(calm, "SSI", d23=25.0, d24=24.0, d25=25.0)
    _series(calm, "FPT", d23=100.0, d24=100.0, d25=100.0)
    lines = _night(calm, session=date(2026, 12, 25), now=datetime(2026, 12, 25, 19))[1]
    assert "SSI đóng cửa 24.00 phiên 24/12, dưới mức cắt lỗ 24.50" in lines[1]


def test_a_crash_in_the_alert_check_is_told_even_with_an_empty_portfolio(bare, monkeypatch):
    _alerts(bare, _alert("FPT", "above", 120_000.0))
    monkeypatch.setattr(pa, "gather", lambda *a, **k: 1 / 0)
    assert _night(bare)[1][1:] == [
        "<b>Cần quyết định</b>: Chưa kiểm được cảnh báo giá (code lỗi ZeroDivisionError)."]


@pytest.mark.parametrize("locked", [range(1, h._READ_TRIES + 1), range(2, 99)], ids=["dau", "cat"])
def test_a_locked_mark_is_left_alone_on_a_quiet_evening(bare, monkeypatch, locked):
    """Dropbox khoá file mốc: mốc thật (còn nợ phiên 23/12) không được thay bằng mốc của lượt đọc hụt."""
    _alerts(bare, _alert("FPT", "above", 120_000.0))
    _meta(bare, "holdings_note", {"close": "2026-12-22", "alerts_checked": {"k": "2026-12-22"}})
    before, real, reads = _state(bare), Path.read_text, []

    def flaky(self, *a, **k):
        if self.name == "holdings_note.json":
            reads.append(1)
            if len(reads) in locked:
                raise PermissionError("Dropbox đang giữ file")
        return real(self, *a, **k)
    with monkeypatch.context() as m:
        m.setattr(Path, "read_text", flaky)
        assert _night(bare) == ("empty", [])
    assert _state(bare) == before


def test_a_dry_run_with_an_empty_portfolio_writes_nothing(bare):
    _alerts(bare, _alert("FPT", "above", 120_000.0))
    assert _night(bare, dry_run=True)[0] == "empty"
    assert not (bare / "_meta" / "holdings_note.json").exists()


@pytest.mark.parametrize("alerts,status", [((), "empty"), ((_alert("FPT", "above", 99_000.0),), "not_final")])
def test_prices_not_final_matter_to_an_empty_portfolio_only_when_an_alert_waits(bare, alerts, status):
    """`not_final` sau sync được báo là "tin chưa gửi được": không có gì để gửi thì đừng báo."""
    _synced(bare, "2026-12-23")
    if alerts:
        _alerts(bare, *alerts)
    assert _night(bare) == (status, [])
    assert not any("cảnh báo giá" in x for x in _night(bare, force=True)[1])
    if alerts:
        assert _on_file(bare)[0]["fired"] is False
    assert not (bare / "_meta" / "holdings_note.json").exists()


def test_a_failing_rights_check_alone_is_no_reason_to_write_to_an_empty_portfolio(bare):
    """Không gửi thì cũng chưa được tính là đã nói "chưa kiểm được"."""
    h.save_sales(bare, [h.make_sale(_lot("MSB"), quantity=1000, price=12_000.0, sell_date="2026-12-15",
                                    reason="cần tiền", now=NOW)])
    _alerts(bare, _alert("FPT", "above", 120_000.0))
    _feed(bare, "2026-12-24", unknown={hf.RIGHTS: "SSI báo lỗi"}, rights_ok="2026-12-23")
    assert _night(bare) == ("empty", []) and _state(bare)["feed_failed"] == []


def test_an_empty_portfolio_with_an_unreadable_alert_file_is_told(bare):
    _meta(bare, "price_alerts", "{hỏng")
    assert _night(bare)[1][1] == "<b>Cần quyết định</b>: Không đọc được file cảnh báo giá, chưa kiểm mức nào."


def test_a_right_that_stayed_with_the_seller_is_told_with_an_empty_portfolio(bare):
    """Bán hết MSB sau ngày không hưởng quyền: quyền mua vẫn của người bán."""
    h.save_sales(bare, [h.make_sale(_lot("MSB"), quantity=1000, price=12_000.0, sell_date="2026-12-15",
                                    reason="cần tiền", now=NOW)])
    _feed(bare, "2026-12-24", rights=[MSB])
    lines = _night(bare)[1]
    assert lines[0].startswith("<b>Danh mục trống") and "MSB: quyền mua 100:25" in lines[1]


# ── Quyền mua, người nội bộ đăng ký bán ──────────────────────────────────────

def _feed(wh, day, rights=(), insiders=(), held=("SSI", "FPT", "MSB", "PVC"), **rest):
    _meta(wh, "holdings_feed", {
        **hf._EMPTY, "probe_ok_at": "2026-12-20T09:00:00", "session": day, "rights_ok": day,
        "insider_ok": {t: day for t in held}, "rights": [hf.parse_right(r) for r in rights],
        "insiders": [hf.parse_insider(r) for r in insiders], **rest})


def _owner(wh, raw, now, session=None, **kw):
    """Một tin của người giữ `raw["symbol"]`: phiên `session`, chạy lúc `now`."""
    ticker, session = raw["symbol"], session or now.date()
    if not (wh / "_meta" / "portfolio.json").exists():
        _hold(wh, _lot(ticker, 12_347), plans={ticker: _plan(stop=None, reason="giữ", order=False)})
        _limits(wh, max_position_pct=100.0, max_adv_pct=100.0)
    d = wh / "prices" / f"ticker={ticker}" / f"year={session.year}"
    d.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"time": pd.to_datetime([session]), "open": 12.0, "high": 12.0, "low": 12.0, "close": 12.0,
                  "volume": 1_000_000}).to_parquet(d / "prices.parquet")
    _feed(wh, session.isoformat(), rights=[raw])
    status, lines = _night(wh, session=session, now=now, **kw)
    return [x for x in lines if "quyền mua" in x]


def _at(day: str, hour=19):
    return datetime.fromisoformat(f"{day}T{hour:02d}:00:00")


def test_msb_is_told_on_the_last_evening_that_leaves_two_working_days(tmp_path):
    told = {d: _owner(tmp_path, MSB, _at(d)) for d in ("2026-12-24", "2026-12-25", "2026-12-28", "2026-12-31")}
    assert told["2026-12-24"] == [
        "<b>Sắp tới</b>: MSB: quyền mua 100:25 giá 10,000 đ, hạn đăng ký và nộp tiền 05/01/2027, hạn bán quyền "
        "29/12. Không làm gì là mất quyền."]
    assert told["2026-12-25"] == [told["2026-12-24"][0].replace("Sắp tới", "Cần quyết định")]
    assert told["2026-12-28"] == []
    assert told["2026-12-31"][0].startswith("<b>Cần quyết định</b>: MSB:") and "đã hết hạn bán quyền" in told[
        "2026-12-31"][0]
    assert set(_state(tmp_path)["told"].values()) == {"2026-12-29", "2027-01-05"}


@pytest.mark.parametrize("day,said", [("2027-01-20", "Sắp tới"), ("2027-01-21", "Cần quyết định"),
                                      ("2027-01-22", "Cần quyết định")])       # máy tắt tối 21/01
def test_pvc_with_a_monday_deadline_is_a_decision_from_thursday(tmp_path, day, said):
    assert _owner(tmp_path, PVC, _at(day))[0].startswith(f"<b>{said}</b>: PVC:")


@pytest.mark.parametrize("now", [_at("2026-12-26", 8), _at("2026-12-28", 8)])
def test_a_catch_up_run_counts_from_the_day_it_runs(tmp_path, now):
    """Phiên thứ Sáu 25/12 chạy bù sáng thứ Bảy hoặc sáng thứ Hai: hạn bán quyền thứ Ba 29/12."""
    [line] = _owner(tmp_path, MSB, now, session=date(2026, 12, 25))
    assert line.startswith("<b>Cần quyết định</b>: MSB:") and "hạn bán quyền 29/12" in line


@pytest.mark.parametrize("session,now,said", [
    # tối 31/12 và 04/01 máy tắt, chạy bù 08:20 đúng ngày hạn nộp tiền
    (date(2027, 1, 4), datetime(2027, 1, 5, 8, 20), "hạn đăng ký và nộp tiền hôm nay (05/01)"),
    # tin thứ Sáu 25/12 mất, lượt thứ Hai chạy tới 00:20 của ngày hạn bán quyền
    (date(2026, 12, 28), datetime(2026, 12, 29, 0, 20), "hạn bán quyền hôm nay (29/12)")])
def test_a_note_that_leaves_on_the_deadline_day_before_the_market_is_not_too_late(tmp_path, session, now, said):
    [line] = _owner(tmp_path, MSB, now, session=session)
    assert line.startswith("<b>Cần quyết định</b>: MSB:") and said in line


def test_a_right_whose_note_never_left_is_told_later(tmp_path):
    with pytest.raises(RuntimeError):
        _hold(tmp_path, _lot("MSB"))
        _prices(tmp_path, "MSB", 12.0, 12.0)
        _feed(tmp_path, "2026-12-24", rights=[MSB])
        hn.run(tmp_path, S, NOW, send=_down, sleep=lambda s: None)
    assert _state(tmp_path)["told"] == {}
    assert len(_owner(tmp_path, MSB, NOW)) == 1
    assert _night(tmp_path) == ("already", [])


def test_a_right_told_while_the_mark_was_locked_is_not_told_again(tmp_path, monkeypatch):
    """File mốc bị khoá lúc đọc, gửi xong thì mở lại được: giữ mốc cũ trong file, cộng thêm việc vừa nói."""
    old = {"XYZ|cũ": "2027-01-05"}
    _meta(tmp_path, "holdings_note", {"close": "2026-12-23", "checked": {"*": "2026-12-23"}, "told": old})
    real, calls = Path.read_text, []

    def locked(self, *a, **k):
        if self.name == "holdings_note.json" and len(calls) < h._READ_TRIES:
            calls.append(1)
            raise PermissionError("Dropbox đang giữ file")
        return real(self, *a, **k)
    with monkeypatch.context() as m:
        m.setattr(Path, "read_text", locked)
        assert len(_owner(tmp_path, MSB, NOW)) == 1
    assert old.items() < _state(tmp_path)["told"].items()
    assert _owner(tmp_path, MSB, NOW, force=True) == []


def test_a_cut_right_is_not_marked_as_told(tmp_path, monkeypatch):
    _hold(tmp_path, _lot("MSB"))
    monkeypatch.setattr(hn, "MAX_LINES", 1)
    assert _owner(tmp_path, MSB, NOW) == [] and _state(tmp_path)["told"] == {}
    monkeypatch.setattr(hn, "MAX_LINES", 10)
    assert len(_owner(tmp_path, MSB, NOW, force=True)) == 1
    assert list(_state(tmp_path)["told"].values()) == ["2026-12-29", "2027-01-05"]


SELL = _deal("SSI", "23/12/2026", "Trần C", "Chủ tịch Hội đồng Quản trị", "Bán", 3_000_000, "28/12/2026", "26/01/2027")
SMALL = _deal("FPT", "23/12/2026", "Lê D", "Kế toán trưởng", "Bán", 10_000, "28/12/2026", "26/01/2027")


def test_an_insider_sale_is_told_once_with_its_size(calm):
    _feed(calm, "2026-12-24", insiders=[SELL, SMALL])
    assert _night(calm)[1][1:] == [QUIET, (
        "<b>Vừa đổi</b>: SSI: Trần C (Chủ tịch HĐQT) đăng ký bán 3,000,000 cp từ 28/12 đến 26/01/2027, "
        "bằng 3.0 phiên giao dịch trung bình.")]
    st = _state(calm)
    _meta(calm, "holdings_note", {**st, "told": {**st["told"], "XYZ|cũ": "2026-01-05"}})
    _feed(calm, "2026-12-25", insiders=[SELL, SMALL])
    assert _next(calm, 25)[1:] == [QUIET]
    assert _state(calm)["told"] == st["told"]                              # khoá quá hạn đã lâu thì dọn


def test_losing_the_rights_check_is_told_once_until_it_works_again(calm, monkeypatch, capsys):
    bad = {"unknown": {hf.RIGHTS: "SSI báo lỗi: <timeout>"}, "rights_ok": "2026-12-23"}
    said = "Chưa kiểm được hạn quyền mua (chưa lấy được dữ liệu từ nguồn SSI)."
    _feed(calm, "2026-12-24", **bad)
    monkeypatch.setattr(hn, "MAX_LINES", 2)
    _night(calm)
    assert _state(calm)["feed_failed"] == []                               # dòng bị cắt thì chưa phải đã nói
    assert "SSI báo lỗi: <timeout>" in capsys.readouterr().out             # lý do kỹ thuật nằm ở log
    monkeypatch.setattr(hn, "MAX_LINES", 10)
    _feed(calm, "2026-12-25", **bad)
    assert f"<b>Vừa đổi</b>: {said}" in _next(calm, 25)
    _feed(calm, "2026-12-28", **bad)
    assert not any("quyền mua" in x for x in _next(calm, 28))
    _feed(calm, "2026-12-29")
    _prices(calm, "SSI", 25.5, 25.5, last="2026-12-29", before="2026-12-28")
    assert _night(calm, session=D29)[0] == "sent" and _state(calm)["feed_failed"] == []


def test_an_old_gap_of_one_ticker_does_not_hide_a_later_total_failure(calm):
    """Tối 24/12 SSI không trả được người nội bộ của FPT, hỏng mãi không khỏi; tối 25/12 cả nguồn chết."""
    gap = "Chưa kiểm được {} (chưa lấy được dữ liệu từ nguồn SSI)."
    _feed(calm, "2026-12-24", unknown={"FPT": "hết giờ"}, insider_ok={"SSI": "2026-12-24", "FPT": "2026-12-23"})
    assert "<b>Vừa đổi</b>: " + gap.format("người nội bộ đăng ký bán của FPT") in _night(calm)[1]
    everything = {"rights_ok": "2026-12-24", "insider_ok": {"SSI": "2026-12-24", "FPT": "2026-12-23"}}
    _feed(calm, "2026-12-25", **everything)
    said = gap.format("hạn quyền mua và người nội bộ đăng ký bán của SSI")
    assert f"<b>Vừa đổi</b>: {said}" in _next(calm, 25)                    # FPT thì đã nói rồi
    _feed(calm, "2026-12-28", **everything)
    assert not any("Chưa kiểm được" in x for x in _next(calm, 28))
    assert sorted(_state(calm)["feed_failed"]) == ["FPT", "SSI", hf.RIGHTS]


def test_an_unreadable_feed_file_is_told_in_plain_words(calm, capsys):
    _meta(calm, "holdings_feed", "{hỏng")
    assert ("<b>Vừa đổi</b>: Không đọc được dữ liệu hạn quyền mua và người nội bộ đăng ký bán, tối nay chưa kiểm."
            in _night(calm)[1])
    assert "holdings_feed.json" in capsys.readouterr().out
    assert _state(calm)["feed_failed"] == [hf.RIGHTS, "SSI", "FPT"]


def test_a_mark_with_the_old_yes_or_no_flag_is_read_as_nothing_told_yet(calm):
    _feed(calm, "2026-12-24", unknown={hf.RIGHTS: "hết giờ"}, rights_ok="2026-12-23")
    _meta(calm, "holdings_note", {"close": "2026-12-23", "checked": {"*": "2026-12-23"}, "feed_failed": True})
    lines = _night(calm)[1]
    assert any("Chưa kiểm được hạn quyền mua" in x for x in lines)
    assert not any("Không đọc được kết quả tối trước" in x for x in lines)


def test_a_gap_told_while_the_mark_was_locked_is_not_told_again(calm, monkeypatch):
    bad = {"unknown": {hf.RIGHTS: "hết giờ"}, "rights_ok": "2026-12-23"}
    _meta(calm, "holdings_note", {"close": "2026-12-23", "checked": {"*": "2026-12-23"}})
    _feed(calm, "2026-12-24", **bad)
    with monkeypatch.context() as m:
        _locked_while_read(m, h._READ_TRIES)
        assert any("Chưa kiểm được hạn quyền mua" in x for x in _night(calm)[1])
    assert _state(calm)["feed_failed"] == [hf.RIGHTS]


def test_a_rights_step_that_was_never_switched_on_is_not_mentioned(calm):
    _feed(calm, "2026-12-01", rights=[MSB], probe_ok_at=None)
    assert _night(calm)[1][1:] == [QUIET]


def test_a_crash_in_the_rights_lines_does_not_hide_the_rest(calm, monkeypatch):
    _prices(calm, "SSI", 25.0, 23.9)
    monkeypatch.setattr(hf, "view", lambda *a: 1 / 0)
    lines = _night(calm)[1]
    assert "SSI đóng cửa 23.90" in lines[1]
    assert "Chưa kiểm được hạn quyền mua và người nội bộ bán (code lỗi ZeroDivisionError)." in lines


# ── Cổ phiếu ở giữa ──────────────────────────────────────────────────────────

MIDDLE = "Cổ phiếu ở giữa −0.4%, 31% số mã HOSE thắng VN-Index."


def _middle(wh, day="2026-12-24"):
    _meta(wh, "median_breadth", {day: {"median_pct": -0.41, "beat_index_pct": 31.2, "vnindex_pct": -0.5, "n": 380}})


def test_the_median_line_follows_the_header_only_for_this_session(calm):
    _middle(calm)
    assert _night(calm)[1][1:] == [MIDDLE, QUIET]
    assert not any("Cổ phiếu ở giữa" in x for x in _next(calm, 25))


# ── Tối đa 10 dòng ───────────────────────────────────────────────────────────

def _busy(wh, monkeypatch):
    """Nhóm 1 đầy nhất có thể + cả ba nhóm sau."""
    low = [f"A{c}A" for c in "BCDEFG"]
    for t in low:
        _prices(wh, t, 25.0, 23.0)
    for t in ("VCB", "HPG", "FPT", "SSI", "GMD"):
        _prices(wh, t, 60.0, 60.0)
    _prices(wh, "MBS", 30.0, 30.0, last="2026-12-23", before="2026-12-22")
    plans = {t: _plan() for t in low}
    plans |= {"MBS": _plan(), "VCB": _plan(order=False), "HPG": _plan(), "FPT": _plan(expires="2026-12-25")}
    _hold(wh, *map(_lot, [*low, "MBS", "VCB", "HPG", "FPT", "SSI", "GMD"]), plans=plans)
    _events(("HPG", "2026-12-10", "Trả cổ tức bằng tiền mặt, tỷ lệ 10%"),
            *((t, "2026-12-29", "Trả cổ tức bằng tiền mặt, tỷ lệ 5%") for t in ("SSI", "GMD")))
    (wh / "_meta" / "portfolio (PICHU's conflicted copy 2026-12-24).json").write_text("[]")
    _meta(wh, "holdings_note", {"close": "2026-12-23", "basis": "stock", "checks": {},
                                "flags": {t: "" for t in low}, "flags_failed": []})
    _flags(monkeypatch, {t: "Bị cảnh báo" for t in low})
    return low


def test_at_most_ten_lines_and_the_first_group_is_never_cut(tmp_path, monkeypatch):
    low = _busy(tmp_path, monkeypatch)
    lines = _night(tmp_path)[1]
    assert len(lines) == 10
    assert re.fullmatch(r"Còn \d+ dòng nữa ở trang Danh mục\.", lines[-1])
    body = "\n".join(lines[1:9])
    for t in [*low, "MBS", "VCB", "HPG", "FPT"]:
        assert t in body
    assert "conflicted" not in body                                        # nhóm cuối bị cắt trước


def _rows(n):
    return lambda ctx: {"info": [f"dòng {i}" for i in range(n)]}


@pytest.mark.parametrize("others,middle,left", [(7, True, 0), (8, False, 0), (9, False, 2)])
def test_the_median_line_is_the_first_to_go(calm, monkeypatch, others, middle, left):
    """Tiêu đề, câu yên ổn và `others` dòng thông tin: thiếu chỗ thì bỏ dòng này trước, không kể là còn dòng."""
    _middle(calm)
    monkeypatch.setattr(hn, "_SOURCES", (*hn._SOURCES, (_rows(others), "info", "x")))
    lines = _night(calm)[1]
    assert len(lines) == 10 and (MIDDLE in lines) is middle
    assert [x for x in lines if x.startswith("Còn ")] == [f"Còn {left} dòng nữa ở trang Danh mục."] * bool(left)


def test_a_decision_is_never_cut_even_past_ten_lines(tmp_path, monkeypatch):
    """Nhóm đầu của gói 1 đã đầy; thêm bốn cảnh báo giá, một dòng chưa so được và hai hạn quyền mua."""
    _busy(tmp_path, monkeypatch)
    _middle(tmp_path)
    targets = [("VCB", 61_000.0), ("HPG", 62_000.0), ("FPT", 63_000.0), ("SSI", 64_000.0)]
    _alerts(tmp_path, *(_alert(t, "below", x) for t, x in targets), _alert("GMD", "below", 50.0))
    for t in ("MSB", "PVC"):
        _prices(tmp_path, t, 12.0, 12.0)
    h.save_positions(tmp_path, [*h.load_positions(tmp_path), _lot("MSB"), _lot("PVC")])
    _feed(tmp_path, "2026-12-24", rights=[MSB, {**PVC, "right_transfer_period_end": "28/12/2026"}])
    lines = _night(tmp_path, now=_at("2026-12-25", 8))[1]
    text = "\n".join(lines)
    first = next(i for i, x in enumerate(lines) if x.startswith("VCB đóng cửa 60.00"))
    assert "Lệnh cắt lỗ sắp hết hạn" in lines[first - 1]                   # mức cắt lỗ, rồi cảnh báo giá, rồi quyền
    assert [x[:3] for x in lines[first:]] == ["VCB", "HPG", "FPT", "SSI", "Chư", "MSB", "PVC", "Còn"]
    assert "Vừa đổi" not in text and MIDDLE not in text
    assert [a["fired"] for a in _on_file(tmp_path)] == [True] * 4 + [False]


def test_an_unreadable_mark_is_said_even_in_the_longest_note(tmp_path, monkeypatch):
    """Mốc của các mã còn chờ giá mất theo file: không nói tối nay thì không tối nào nói nữa."""
    _busy(tmp_path, monkeypatch)
    _meta(tmp_path, "holdings_note", "{hỏng")
    lines = _night(tmp_path)[1]
    assert len(lines) == 10 and "Không đọc được kết quả tối trước nên tối nay không so được cờ của Sở" in lines[0]


def test_every_change_cut_from_a_long_note_comes_the_next_evening(calm, monkeypatch):
    """Một ngưỡng vượt, một cờ đổi, một cờ mới kiểm được, một mã mất đường kiểm: dòng nào bị cắt thì mai nói lại."""
    _limits(calm, max_position_pct=70.0)                                   # SSI 71.8%
    for t in ("HPG", "VCB"):
        _prices(calm, t, 1.0, 1.0)
    h.save_positions(calm, h.load_positions(calm) + [_lot("HPG", 1), _lot("VCB", 1)])
    before = {"close": "2026-12-23", "basis": "stock", "checks": {"ticker": "pass"}, "flags": {"FPT": "", "VCB": ""},
              "flags_failed": ["HPG"]}
    _meta(calm, "holdings_note", before)
    _flags(monkeypatch, {"SSI": "", "FPT": "Bị cảnh báo", "HPG": "Bị kiểm soát"})
    monkeypatch.setattr(hn, "MAX_LINES", 3)
    assert not any("Sở" in x or "ngưỡng" in x for x in _night(calm)[1][2:])
    st = _state(calm)
    assert st["checks"]["ticker"] == "pass" and st["flags"] == {"SSI": "", "FPT": "", "VCB": ""}
    assert st["flags_failed"] == ["HPG"]
    monkeypatch.setattr(hn, "MAX_LINES", 20)
    for t in ("HPG", "VCB"):
        _prices(calm, t, 1.0, 1.0, last="2026-12-25", before="2026-12-24")
    text = "\n".join(_next(calm, 25))
    for said in ("Vượt ngưỡng tập trung: SSI", "Cờ của Sở cho FPT đổi", 'Đã kiểm được cờ của Sở: HPG "Bị kiểm soát"',
                 "Chưa kiểm được cờ của Sở: VCB ("):
        assert said in text


def test_conflicted_copy_is_named(calm):
    (calm / "_meta" / "portfolio (PICHU's conflicted copy 2026-12-24).json").write_text("[]")
    assert any("portfolio (PICHU's conflicted copy 2026-12-24).json" in x for x in _night(calm)[1])


# ── Riêng tư, HTML ───────────────────────────────────────────────────────────

def test_no_quantity_cost_or_money_leaves_the_machine(tmp_path, monkeypatch):
    _busy(tmp_path, monkeypatch)
    pos = [{**p, "quantity": 12_347, "buy_price": 31_770.0} for p in h.load_positions(tmp_path)]
    h.save_positions(tmp_path, pos)
    h.save_limits(tmp_path, positions=pos, now=NOW, sizing={"nav_million": 5_678.0}, cash_million=432.0)
    h.save_sales(tmp_path, [h.make_sale(_lot("MWG", 9_876, 41_110.0), quantity=9_876, price=45_550.0,
                                        sell_date=S, reason="chốt lời", now=NOW)])
    _alerts(tmp_path, _alert("SSI", "below", 61_000.0))
    _feed(tmp_path, "2026-12-24", rights=[{**MSB, "symbol": "SSI"}], insiders=[SELL])
    monkeypatch.setattr(hn, "MAX_LINES", 99)
    text = "\n".join(_night(tmp_path)[1])
    assert "MWG" in text and "mức báo 61.00" in text and "SSI: quyền mua 100:25" in text and "Trần C" in text
    for secret in ("12,347", "12347", "31.77", "31,770", "5,678", "5678", "432", "9,876", "9876", "41.11",
                   "45.55", "triệu", "tỷ đồng", "chốt lời"):
        assert secret not in text, secret


def test_user_text_cannot_break_the_message(calm):
    _prices(calm, "SSI", 25.0, 23.9)
    _hold(calm, _lot("SSI"), plans={"SSI": _plan(reason="P/E <b>10</b> & R&D")})
    line = _night(calm)[1][1]
    assert "(P/E ‹b›10‹/b› &amp; R&amp;D)" in line and line.count("<b>") == 1


# ── Gửi ──────────────────────────────────────────────────────────────────────

def test_two_failures_then_success_marks_the_session(calm):
    tries, naps = [], []

    def flaky(text):
        tries.append(text)
        if len(tries) < 3:
            raise ConnectionError("mất mạng")
    assert hn.run(calm, S, NOW, send=flaky, sleep=naps.append) == "sent"
    assert len(tries) == 3 and len(naps) == 2 and _state(calm)["close"] == "2026-12-24"


def test_three_failures_raise_and_leave_the_session_open(calm):
    tries: list = []

    def down(text):
        tries.append(1)
        raise ConnectionError("mất mạng")
    with pytest.raises(RuntimeError, match="3 lần.*mất mạng"):
        hn.run(calm, S, NOW, send=down, sleep=lambda s: None)
    assert len(tries) == 3 and _state(calm)["close"] is None
    assert _night(calm)[0] == "sent"


def test_default_channel_only(calm, monkeypatch):
    """Danh mục không được rơi sang bot/group tin mỗi giờ."""
    import vnstock_telegram as tg
    seen: list = []

    def send(text, **kw):
        seen.append(kw)
        raise RuntimeError("TELEGRAM_BOT_TOKEN chưa set trong .env")
    monkeypatch.setattr(tg, "send_message", send)
    with pytest.raises(RuntimeError):
        hn.run(calm, S, NOW, sleep=lambda s: None)
    assert seen == [{}, {}, {}]


def test_sent_but_not_marked_is_a_warning_not_a_resend(calm, monkeypatch, capsys):
    def locked(*a, **k):
        raise PermissionError("Dropbox đang giữ file")
    monkeypatch.setattr(hn, "write_json_atomic", locked)
    status, lines = _night(calm)
    assert status == "sent_unmarked" and lines[1] == QUIET
    assert "holdings_note.json" in capsys.readouterr().out


# ── File hỏng, một nguồn nổ ──────────────────────────────────────────────────

def test_unreadable_portfolio_sends_one_line_once_and_keeps_the_baseline(calm):
    _night(calm)
    before = _state(calm)
    for t in ("SSI", "ACB"):
        _prices(calm, t, 25.5, 25.5, last="2026-12-25", before="2026-12-24")
    _meta(calm, "portfolio", "{hỏng")
    d25 = date(2026, 12, 25)
    status, lines = _night(calm, session=d25)
    assert status == "sent" and len(lines) == 1
    assert "Không đọc được file danh mục, chưa kiểm mức cắt lỗ" in lines[0] and "25/12" in lines[0]
    assert "🖥️ DESKTOP: python run.py holdings-note --force" in lines[0]
    assert _night(calm, session=d25)[0] == "already"
    after = _state(calm)
    assert after["close"] == "2026-12-25"
    assert (after["checks"], after["basis"]) == (before["checks"], before["basis"])


def test_an_unreadable_portfolio_does_not_hide_an_unreadable_mark(calm):
    _prices(calm, "ACB", 23.0, 23.0)
    _meta(calm, "portfolio", "{hỏng")
    _meta(calm, "holdings_note", "{hỏng")
    line, = _night(calm)[1]
    assert "Không đọc được file danh mục" in line and "Không đọc được kết quả tối trước" in line


def test_unreadable_plans_keep_the_header_and_lead_with_the_problem(calm):
    _meta(calm, "holding_plans", "{hỏng")
    lines = _night(calm)[1]
    assert "Danh mục +1.4%" in lines[0]
    assert lines[1].startswith("<b>Cần quyết định</b>: Không đọc được file kế hoạch (holding_plans.json)")
    assert not any("Chưa đặt mức" in x or x == QUIET for x in lines)


@pytest.mark.parametrize("bad", ["{hỏng", "[]", '{"checks": 3}', '{"stops": []}',
                                 '{"qty": 3}', '{"grown": []}', '{"close": 5}', '{"alerts_checked": []}',
                                 '{"told": 3}'])
def test_corrupt_marker_is_kept_aside_and_the_note_still_goes(calm, bad):
    p = _meta(calm, "holdings_note", bad)
    status, lines = _night(calm)
    assert status == "sent" and not any("Vừa đổi" in x for x in lines)
    assert any("Không đọc được kết quả tối trước" in x for x in lines)
    assert p.with_name("holdings_note.json.corrupt").read_text(encoding="utf-8") == bad
    assert _state(calm)["close"] == "2026-12-24"


def test_a_marker_written_before_the_new_keys_still_loads(calm):
    _meta(calm, "holdings_note", {"close": "2026-12-23", "sent_at": "2026-12-23T19:02:11", "machine": "PICHU",
                                  "basis": "stock", "checks": {"ticker": "pass"}, "flags": {"SSI": ""},
                                  "flags_failed": []})
    status, lines = _night(calm)
    assert status == "sent" and lines[1:] == [QUIET]
    st = _state(calm)
    assert (st["alerts_checked"], st["told"], st["feed_failed"]) == ({}, {}, [])
    assert st["stops"] == {"SSI": [24_500.0, "2026-12-02", 24_500.0], "FPT": [80_000.0, "2026-12-02", 80_000.0]}
    assert st["qty"] == {"SSI": 1000, "FPT": 100} and st["grown"] == {}


def test_marker_locked_for_a_moment_does_not_send_twice(calm, monkeypatch):
    _night(calm)
    real, calls = Path.read_text, []

    def flaky(self, *a, **k):
        if self.name == "holdings_note.json" and not calls:
            calls.append(1)
            raise PermissionError("Dropbox đang giữ file")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", flaky)
    assert _night(calm)[0] == "already" and calls == [1]


def test_unreadable_sales_history_is_said(calm):
    _meta(calm, "sales_history", "{hỏng")
    status, lines = _night(calm)
    assert status == "sent" and any("sales_history.json" in x for x in lines)


def test_one_broken_stop_does_not_hide_the_others(calm, monkeypatch):
    _prices(calm, "SSI", 25.0, 23.9)
    real = h.effective_stop

    def odd(ticker, *a):
        if ticker == "FPT":
            raise KeyError("x")
        return real(ticker, *a)
    monkeypatch.setattr(h, "effective_stop", odd)
    lines = _night(calm)[1]
    assert "SSI đóng cửa 23.90" in lines[1]
    assert lines[2] == "Chưa so được mức cắt lỗ: FPT (code lỗi KeyError)."


@pytest.mark.parametrize("name,where", [
    ("plan_active", "mức cắt lỗ"), ("concentration", "ngưỡng tập trung"), ("conflicted_copies", "file trùng")])
def test_one_broken_source_becomes_a_line_not_a_lost_note(calm, monkeypatch, name, where):
    def boom(*a, **k):
        raise KeyError("x")
    monkeypatch.setattr(h, name, boom)
    status, lines = _night(calm)
    assert status == "sent" and "Danh mục +1.4%" in lines[0]
    assert any(re.search(rf"Chưa (kiểm|so) được {where}", x) for x in lines)
    assert (QUIET in lines) is (name != "plan_active")


# ── run.py ───────────────────────────────────────────────────────────────────

def test_steps_parser_and_fast_list_are_wired():
    names = [n for n, _ in runpy._all_steps(SimpleNamespace())]
    assert names.index("holdings-note") == names.index("test") + 1 == names.index("audit") - 1
    assert names.index("exchange-status") == names.index("futures-foreign") + 1
    a = runpy.build_parser().parse_args(["holdings-note", "--dry-run", "--force"])
    assert a.dry_run and a.force and runpy._DISPATCH["holdings-note"] is runpy.cmd_holdings_note
    assert runpy.build_parser().parse_args(["exchange-status", "--probe"]).probe
    assert runpy._DISPATCH["exchange-status"] is runpy.cmd_exchange_status
    src = (REPO / "run.py").read_text(encoding="utf-8")
    for f in ("holdings", "portfolio_panels", "holdings_note", "exchange_status"):
        assert f'"tests/test_{f}.py"' in src


def test_exchange_status_step_never_hard_fails(monkeypatch):
    seen: list = []
    monkeypatch.setattr(runpy, "_run", lambda cmd: seen.append(cmd[2:]) or 2)
    assert runpy.cmd_exchange_status(SimpleNamespace()) == 1
    for flag in ("probe", "show", "force", "dry_run"):
        runpy.cmd_exchange_status(SimpleNamespace(**{flag: True}))
    assert seen == [["--refresh"], ["--probe"], ["--show"], ["--force"], ["--dry-run"]]


def test_cmd_uses_the_covered_session_and_returns_only_0_or_1(calm, monkeypatch):
    got: list = []
    monkeypatch.setattr(runpy, "_datetime", SimpleNamespace(now=lambda: datetime(2026, 12, 25, 8, 40)))

    def fake(wh, session, now, **kw):
        got.append((wh, session, kw))
        return ("sent", "sent_unmarked")[len(got) - 1]
    monkeypatch.setattr(hn, "run", fake)
    args = SimpleNamespace(warehouse=str(calm))
    assert [runpy.cmd_holdings_note(args), runpy.cmd_holdings_note(args)] == [0, 1]
    assert got[0] == (calm, S, {"dry_run": False, "force": False})         # chạy bù sáng thứ Sáu


def test_a_note_telegram_refused_is_reported_at_the_end_of_the_run(calm, monkeypatch):
    sent: list = []
    monkeypatch.setattr(ops, "_default_send", sent.append)
    monkeypatch.setenv(ops.ENV_DOCTOR, "1")
    monkeypatch.setattr(doc, "_META", calm / "_meta")
    monkeypatch.setattr(doc, "run_checks", lambda net=False: [
        {"key": "a", "name": "A", "status": "ok", "message": "", "fix": ""}])

    def down(*a, **k):
        raise RuntimeError("không gửi được tin danh mục sau 3 lần")
    monkeypatch.setattr(hn, "run", down)
    ran: list = []
    monkeypatch.setattr(runpy, "_all_steps", lambda a: [
        ("holdings-note", runpy.cmd_holdings_note), ("brief", lambda a: ran.append(1) or 0)])
    assert runpy.cmd_all(SimpleNamespace(no_llm_audit=True, warehouse=str(calm))) == 0
    assert ran == [1] and len(sent) == 1
    assert "holdings-note" in sent[0] and "không gửi được tin danh mục" in sent[0]
    assert "python run.py holdings-note" in sent[0]


def test_stop_alert_says_the_holdings_note_did_not_go():
    text = ops.stop_text("test", 2, None, ["holdings-note", "audit", "brief"], NOW)
    assert "Tin danh mục chưa gửi." in text and "Brief chiều chưa gửi." in text
    assert "Tin danh mục" not in ops.stop_text("audit", 2, None, ["brief"], NOW)


def test_switches_are_documented():
    text = (REPO / "docs" / "VAN-HANH.md").read_text(encoding="utf-8")
    for env in (hn.ENV_SWITCH, es.ENV_SWITCH, es.ENV_SERVER):
        assert env in text


def test_doctor_names_the_two_steps_when_they_are_switched_off(monkeypatch, tmp_path):
    monkeypatch.setattr(doc, "_REPO", tmp_path)
    monkeypatch.setenv(hn.ENV_SWITCH, "0")
    monkeypatch.setenv(es.ENV_SWITCH, "0")
    r = doc.check_kill_switches()
    assert r["status"] == "warn" and hn.ENV_SWITCH in r["message"] and es.ENV_SWITCH in r["message"]
