"""Cảnh báo giá kiểm mỗi tối theo giá đóng cửa (`vnstock_price_alerts`) và form ở trang Phân tích."""

from __future__ import annotations

import ast
import importlib
import json
import subprocess
import sys
import types
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

import vnstock_events
import vnstock_price_alerts as pa
from tests.test_dashboard_branches import (  # noqa: F401  (alert_env là fixture)
    _Rerun, alert_env, load_source_fns)
from vnstock_holdings import price_text

_ROOT = Path(__file__).resolve().parent.parent
D21, D22, D23, D24 = (date(2026, 12, n) for n in (21, 22, 23, 24))     # T2 → T5
SESSION = D24


# ── Dựng kho ────────────────────────────────────────────────────────────────

def _store(root: Path, ticker: str, closes: list, *, last: date = SESSION, vol=1_000_000.0) -> None:
    """Ghi `closes` (đơn vị KHO: cổ phiếu nghìn đồng, chỉ số điểm) cho các ngày thường kết thúc ở `last`."""
    days = pd.bdate_range(end=last, periods=len(closes))
    vols = vol if isinstance(vol, list) else [vol] * len(closes)
    df = pd.DataFrame({"time": days, "open": closes, "high": closes, "low": closes,
                       "close": closes, "volume": vols}).astype({"close": "float32"})
    for year, part in df.groupby(df["time"].dt.year):
        d = root / "prices" / f"ticker={ticker}" / f"year={year}"
        d.mkdir(parents=True, exist_ok=True)
        part.to_parquet(d / "prices.parquet", index=False)


@pytest.fixture()
def wh(tmp_path):
    """Kho tạm có ba mã làm lịch phiên."""
    for t in ("VCB", "HPG", "FPT"):
        _store(tmp_path, t, [60.0] * 10)
    return tmp_path


@pytest.fixture(autouse=True)
def holdings(monkeypatch):
    """`vnstock_holdings` giả: mức giữ nguyên, trừ khi test đặt `answers[mã]`."""
    mod = types.ModuleType("vnstock_holdings")
    mod.answers, mod.calls = {}, []

    def effective_stop(ticker, plan, session, warehouse):
        mod.calls.append((ticker, plan, session))
        return {"status": "ok", "stop": plan["stop"], "original": plan["stop"], "days": [],
                "note": "", **mod.answers.get(ticker, {})}

    mod.effective_stop, mod.price_text = effective_stop, price_text
    mod.plan_anchor = lambda ticker, warehouse, set_on: {"date": "2026-12-23", "close": 25.6}
    monkeypatch.setitem(sys.modules, "vnstock_holdings", mod)
    return mod


@pytest.fixture()
def events(monkeypatch):
    """Sổ sự kiện quyền giả: [(mã, ngày, tiêu đề)]."""
    rows: list = []
    monkeypatch.setattr(vnstock_events, "price_events", lambda t, after, through: [
        {"ticker": k, "ex_date": d, "title": s} for k, d, s in rows if k == t and after < d <= through])
    return rows


def _al(ticker, condition, target=0.0, **kw):
    return {"ticker": ticker, "condition": condition, "target": target, "fired": False,
            "created_at": "2026-12-24T09:30:00", "note": "xem lại", "expires": "2027-03-24", **kw}


def _run(wh, *alerts, session=SESSION, checked=None):
    return pa.evaluate_close(list(alerts), wh, session, checked)


def _texts(res, group=None):
    return [ln["text"] for ln in res["lines"] if group in (None, ln["group"])]


def _fired(res):
    return [a for ln in res["lines"] for a in ln["alerts"] if a.get("fired")]


# ── Đơn vị: cổ phiếu so bằng ĐỒNG, chỉ số so bằng ĐIỂM ──────────────────────

@pytest.mark.parametrize("close, condition, hits", [
    (1715.0, "above", True), (1715.0, "below", False),
    (1695.0, "above", False), (1695.0, "below", True)])
def test_index_level_is_compared_in_points(wh, close, condition, hits):
    """Loader chung chia 1000 cả chuỗi VNINDEX (không ô nào ≤ 500) ⇒ "<= 1,700" luôn đúng."""
    _store(wh, "VNINDEX", [1750.0] * 5 + [close])
    res = _run(wh, _al("VNINDEX", condition, 1700.0))
    assert bool(_fired(res)) is hits
    if hits:
        assert _fired(res)[0]["fired_price"] == close
        assert f"{close:,.2f}" in _texts(res, 1)[0] and "1,700.00" in _texts(res, 1)[0]


def test_stock_close_in_thousands_is_compared_with_a_target_in_dong(wh):
    _store(wh, "SSI", [25.0, 23.9])
    res = _run(wh, _al("SSI", "below", 24500.0, note="thủng nền"), _al("SSI", "above", 24500.0))
    hit, = _fired(res)
    assert hit["condition"] == "below" and hit["fired_price"] == 23900.0
    line, = _texts(res, 1)
    assert line.startswith("SSI đóng cửa 23.90") and "24.50" in line and "thủng nền" in line


def test_level_reached_exactly_fires_despite_float32(wh):
    _store(wh, "SSI", [25.0, 23.9])
    assert _fired(_run(wh, _al("SSI", "below", 23900.0)))
    assert _fired(_run(wh, _al("SSI", "above", 23900.0)))


# ── Các điều kiện khác ──────────────────────────────────────────────────────

@pytest.mark.parametrize("closes, condition, target, hits", [
    ([20.0, 21.0], "change_up", 5.0, True), ([20.0, 20.8], "change_up", 5.0, False),
    ([20.0, 19.0], "change_down", 5.0, True), ([20.0, 21.0], "change_down", 5.0, False)])
def test_change_alerts_use_the_session_percentage(wh, closes, condition, target, hits):
    _store(wh, "SSI", closes)
    assert bool(_fired(_run(wh, _al("SSI", condition, target)))) is hits


def test_volume_alert_compares_shares_of_the_session(wh):
    _store(wh, "SSI", [20.0, 20.0], vol=[9e6, 2e6])
    assert not _fired(_run(wh, _al("SSI", "volume_above", 5e6)))
    _store(wh, "SSI", [20.0, 20.0], vol=[1e6, 6e6])
    assert "6,000,000" in _texts(_run(wh, _al("SSI", "volume_above", 5e6)), 1)[0]


def test_ma50_alerts_fire_only_on_the_crossing_session(wh):
    _store(wh, "AAA", [20.0] * 60 + [19.0])                     # vừa cắt xuống
    _store(wh, "BBB", [20.0] * 60 + [19.0, 18.9])               # đã nằm dưới từ phiên trước
    _store(wh, "CCC", [20.0] * 60 + [21.0])                     # vừa cắt lên
    res = _run(wh, *[_al(t, c) for t in ("AAA", "BBB", "CCC") for c in ("ma50_below", "ma50_above")])
    assert [(a["ticker"], a["condition"]) for a in _fired(res)] == [
        ("AAA", "ma50_below"), ("CCC", "ma50_above")]
    assert _fired(res)[0]["fired_price"] == 19000.0
    assert "trung bình 50 phiên" in _texts(res, 1)[0] and "19.98" in _texts(res, 1)[0]


def test_ma50_without_enough_history_is_named_not_silent(wh):
    _store(wh, "NEW", [20.0] * 49 + [10.0])
    res = _run(wh, _al("NEW", "ma50_below"))
    assert not _fired(res)
    assert _texts(res, 1) == []                                 # chờ đủ phiên, không phải việc cần quyết
    assert "Chưa so được" in _texts(res, 4)[0] and "NEW" in _texts(res, 4)[0]


def test_alert_the_file_was_hand_edited_into_nonsense_is_named(wh):
    _store(wh, "SSI", [25.0, 23.9])
    res = _run(wh, _al("SSI", "xyz", 1.0), _al("SSI", "below", "hai mươi"), _al("SSI", "below", 24500.0))
    assert len(_fired(res)) == 1                                # cảnh báo lành vẫn được kiểm
    assert sum("sai định dạng" in t for t in _texts(res, 1)) == 1


# ── Quyền: mức của user giữ nguyên trên đĩa, so với mức đã quy đổi ──────────

def test_level_is_compared_after_restating_for_rights(wh, holdings):
    """78,000 trước thưởng 50% ⇒ 52,000. Giá 52,500 KHÔNG phải đã thủng 78,000."""
    _store(wh, "GMD", [52.5, 52.5])
    a = _al("GMD", "below", 78000.0, anchor={"date": "2026-12-01", "close": 80.0},
            created_at="2026-12-02T10:00:00")
    holdings.answers["GMD"] = {"stop": 52000.0, "note": "đã quy đổi theo quyền 10/12"}
    key = pa.alert_key(a)
    assert not _fired(_run(wh, a, checked={key: "2026-12-23"}))
    ticker, plan, session = holdings.calls[-1]
    assert (ticker, session) == ("GMD", SESSION)
    assert plan == {"stop": 78000.0, "set_on": "2026-12-02", "anchor": a["anchor"]}

    _store(wh, "GMD", [52.5, 51.0])
    res = _run(wh, a, checked={key: "2026-12-23"})
    assert _fired(res)[0]["target"] == 78000.0                  # không ghi mức quy đổi vào file
    assert "52.00" in _texts(res, 1)[0] and "đã quy đổi theo quyền 10/12" in _texts(res, 1)[0]


def test_unknown_level_does_not_fire_and_stays_pending(wh, holdings):
    _store(wh, "GMD", [52.5, 51.0])
    a = _al("GMD", "below", 78000.0)
    holdings.answers["GMD"] = {"status": "unknown", "stop": None, "note": "kho không còn giá ngày 02/12"}
    key = pa.alert_key(a)
    res = _run(wh, a, checked={key: "2026-12-23"})
    assert not _fired(res) and res["compared"] == 0
    assert _texts(res, 1) == ["Chưa so được cảnh báo giá: GMD (kho không còn giá ngày 02/12)."]
    assert res["checked"] == {key: "2026-12-23"}                # mai so lại phiên này


def test_index_level_never_goes_through_rights_restating(wh, holdings):
    _store(wh, "VNINDEX", [1750.0, 1695.0])
    _run(wh, _al("VNINDEX", "below", 1700.0))
    assert holdings.calls == []


_BONUS = "Thưởng cổ phiếu, tỷ lệ 2:1"                            # 30.0 ⇒ 20.0


@pytest.mark.parametrize("condition", ["change_down", "ma50_below"])
def test_rights_day_with_old_prices_not_adjusted_is_not_a_crash(wh, events, condition):
    """Kho còn giá cũ 30.0, phiên mới 20.1: −33% này không có thật."""
    _store(wh, "GMD", [30.0] * 60 + [20.1])
    events.append(("GMD", SESSION, _BONUS))
    a = _al("GMD", condition, 5.0, anchor={"date": "2026-12-22", "close": 30.0})
    key = pa.alert_key(a)
    res = _run(wh, a)
    assert not _fired(res)
    assert "GMD" in _texts(res, 1)[0] and "24/12" in _texts(res, 1)[0]
    assert key not in res["checked"]                            # tối mai so lại phiên này một lần

    _store(wh, "GMD", [30.0] * 60 + [20.1, 20.2], last=date(2026, 12, 25))
    res = _run(wh, a, session=date(2026, 12, 25), checked=res["checked"])
    assert not _fired(res) and "24/12" in _texts(res, 1)[0]     # bỏ thì vẫn phải nói
    assert res["checked"] == {key: "2026-12-25"}                # vẫn chưa điều chỉnh ⇒ bỏ, không kẹt mãi


def test_rights_day_is_compared_once_the_warehouse_is_restated(wh, events):
    _store(wh, "GMD", [20.0, 20.0, 18.0])                       # 30.0 cũ đã thành 20.0
    events.append(("GMD", SESSION, _BONUS))
    a = _al("GMD", "change_down", 5.0, anchor={"date": "2026-12-22", "close": 30.0})
    assert "10.0%" in _texts(_run(wh, a), 1)[0]


def test_rights_day_without_an_anchor_or_with_an_unreadable_title_is_not_guessed(wh, events):
    _store(wh, "GMD", [20.0, 20.0, 18.0])
    events.append(("GMD", SESSION, _BONUS))
    assert not _fired(_run(wh, _al("GMD", "change_down", 5.0)))
    events[:] = [("GMD", SESSION, "Quyền mua cổ phiếu phát hành thêm tỷ lệ 100:25")]
    a = _al("GMD", "change_down", 5.0, anchor={"date": "2026-12-22", "close": 20.0})
    assert not _fired(_run(wh, a))


def test_old_alert_without_anchor_skips_sessions_before_the_last_rights_day(wh, events):
    """Alert kiểu cũ không có neo: kho đã điều chỉnh cả chuỗi nên bar trước GDKHQ thấp hẳn đi."""
    _store(wh, "GMD", [20.0, 20.0, 26.0, 26.0])                 # 21,22 | 23 = GDKHQ, 24
    events.append(("GMD", D23, _BONUS))
    a = _al("GMD", "below", 24500.0, created_at="2026-12-21T09:00:00")
    assert not _fired(_run(wh, a))
    _store(wh, "GMD", [20.0, 20.0, 24.0, 26.0])
    assert "ngày 23/12" in _texts(_run(wh, a), 1)[0]


# ── Không bỏ sót phiên nào ──────────────────────────────────────────────────

def test_late_index_bar_is_checked_the_next_night(wh):
    """VNINDEX về trễ một phiên: tối 24 mới có bar 23. Không báo thiếu, không bỏ sót."""
    _store(wh, "VNINDEX", [1750.0] * 5, last=D23)
    a = _al("VNINDEX", "below", 1700.0, created_at="2026-12-23T10:00:00")
    key = pa.alert_key(a)
    res = _run(wh, a)
    assert res["lines"] == [] and res["compared"] == 0          # phiên 24 CHƯA được so
    assert res["checked"] == {key: "2026-12-23"}

    _store(wh, "VNINDEX", [1750.0] * 5 + [1690.0, 1760.0], last=date(2026, 12, 25))
    res = _run(wh, a, session=date(2026, 12, 25), checked=res["checked"])
    assert "ngày 24/12" in _texts(res, 1)[0]
    assert res["checked"] == {key: "2026-12-24"}
    assert _fired(res)[0]["fired_at"].startswith("2026-12-24")


def test_nights_the_machine_was_off_are_caught_up(wh):
    _store(wh, "AAA", [20.0] * 60 + [19.0, 18.9, 18.8])         # cắt xuống ngày 22
    a = _al("AAA", "ma50_below", created_at="2026-12-14T09:00:00")
    res = _run(wh, a, checked={pa.alert_key(a): "2026-12-21"})
    assert "ngày 22/12" in _texts(res, 1)[0]


@pytest.mark.parametrize("created, hits", [
    ("2026-12-22T10:00:00", True),       # phiên 22 là phiên đầu được kiểm
    ("2026-12-22T15:04:00", True),
    ("2026-12-22T15:06:00", False),      # đã biết giá đóng cửa 22 ⇒ tính từ phiên sau
    ("2026-12-23T09:00:00", False)])
def test_first_check_starts_at_the_session_the_alert_was_made_for(wh, created, hits):
    _store(wh, "SSI", [25.0, 23.9, 25.0, 25.0])                 # chỉ phiên 22 dưới mức
    assert bool(_fired(_run(wh, _al("SSI", "below", 24500.0, created_at=created)))) is hits


def test_ticker_is_named_only_after_missing_two_sessions(wh):
    _store(wh, "ONE", [25.0] * 5, last=D23)
    _store(wh, "TWO", [25.0] * 5, last=D22)
    old = "2026-12-01T09:00:00"
    res = _run(wh, _al("ONE", "below", 10000.0, created_at=old), _al("TWO", "below", 10000.0, created_at=old),
               _al("TWO", "above", 9e5, created_at=old),
               _al("SSSI", "below", 100.0))
    line, = _texts(res)
    assert res["lines"][0]["group"] == 4
    assert "ONE" not in line and line.count("TWO (giá mới nhất 22/12)") == 1 and "SSSI (kho chưa có giá)" in line


def test_missing_sessions_are_not_counted_over_a_holiday(wh):
    """Nghỉ lễ dài: phiên 24/02 là phiên đầu sau Tết, mã trễ một bar chỉ mới thiếu MỘT phiên."""
    for t in ("VCB", "HPG", "FPT"):
        _store(wh, t, [60.0] * 5, last=date(2027, 2, 4))
    _store(wh, "ONE", [25.0] * 5, last=date(2027, 2, 4))
    a = _al("ONE", "below", 10000.0, created_at="2027-02-01T09:00:00")
    assert _run(wh, a, session=date(2027, 2, 24))["lines"] == []


def test_stopped_indices_get_one_line_then_are_retired(wh):
    _store(wh, "HNXINDEX", [250.0] * 5, last=D23)
    _store(wh, "HNX30", [560.0] * 5, last=D23)
    monday = date(2026, 12, 28)
    res = _run(wh, _al("HNXINDEX", "below", 200.0), _al("HNX30", "below", 200.0), session=monday)
    ln, = res["lines"]
    assert ln["group"] == 4 and "đã dừng" in ln["text"]
    assert "HNXINDEX" in ln["text"] and "HNX30" in ln["text"]
    assert _run(wh, *ln["alerts"], session=monday)["lines"] == []


# ── Hết hạn, đã bắn ─────────────────────────────────────────────────────────

def test_expired_alerts_are_grouped_once_and_no_longer_checked(wh):
    _store(wh, "SSI", [25.0, 25.0, 23.9])
    a = _al("SSI", "below", 24500.0, expires="2026-12-23", created_at="2026-12-20T09:00:00")
    b = _al("VCB", "above", 99000.0, expires="2026-12-22", created_at="2026-12-20T09:00:00")
    res = _run(wh, a, b)
    ln, = res["lines"]
    assert ln["group"] == 4 and "hết hạn" in ln["text"] and "SSI" in ln["text"] and "VCB" in ln["text"]
    assert [x["expired"] for x in ln["alerts"]] == [True, True] and not _fired(res)
    assert _run(wh, *ln["alerts"])["lines"] == []


def test_expiry_day_itself_still_counts(wh):
    _store(wh, "SSI", [25.0, 23.9])
    assert _fired(_run(wh, _al("SSI", "below", 24500.0, expires="2026-12-24")))
    # máy tắt đúng tối hết hạn: tối sau vẫn kiểm phiên đó trước khi bỏ
    _store(wh, "SSI", [25.0, 23.9, 25.0], last=date(2026, 12, 25))
    res = _run(wh, _al("SSI", "below", 24500.0, expires="2026-12-24"), session=date(2026, 12, 25))
    assert _fired(res) and "ngày 24/12" in _texts(res, 1)[0]


def test_alert_fired_live_in_the_session_is_repeated_once_in_the_evening(wh):
    """Trang Live đánh dấu đã bắn kể cả khi không gửi được Telegram ⇒ tin tối phải nhắc."""
    _store(wh, "SSI", [25.0, 23.9])
    a = _al("SSI", "below", 24500.0, fired=True, fired_at="2026-12-24T10:32:11", fired_price=24400.0)
    old = {**a, "fired_at": "2026-12-22T10:00:00"}
    res = _run(wh, a, old)
    assert _texts(res, 1) == ["Đã chạm trong phiên: SSI <= 24.50 lúc 10:32."]
    assert res["lines"][0]["alerts"] == []
    assert res["checked"] == {pa.alert_key(a): "2026-12-24"}    # dấu "đã nhắc"


def test_live_hit_on_a_night_without_a_message_is_told_later(wh):
    _store(wh, "SSI", [25.0] * 5)
    a = _al("SSI", "below", 24500.0, fired=True, fired_at="2026-12-23T10:32:11")
    res = _run(wh, a, checked={pa.alert_key(a): "2026-12-22"})
    assert "SSI <= 24.50 lúc 10:32 ngày 23/12" in _texts(res, 1)[0]
    assert _run(wh, a, checked=res["checked"])["lines"] == []


def test_more_than_four_hits_become_three_lines_and_one_with_every_name(wh):
    names = ["AAA", "BBB", "CCC", "DDD", "EEE", "GGG"]
    for t in names:
        _store(wh, t, [25.0, 23.9])
    four = _run(wh, *[_al(t, "below", 24500.0) for t in names[:4]])
    assert len(_texts(four, 1)) == 4
    res = _run(wh, *[_al(t, "below", 24500.0) for t in names])
    lines = _texts(res, 1)
    assert len(lines) == 4 and all(t in lines[3] for t in names[3:])
    assert [a["ticker"] for a in _fired(res)] == names          # dòng gộp vẫn mang đủ alert để lưu


def test_evening_text_survives_telegram_html(wh):
    from vnstock_telegram import _sanitize_html
    _store(wh, "SSI", [25.0, 23.9])
    live = _al("SSI", "below", 24000.0, fired=True, fired_at="2026-12-24T10:32:11")
    text = _sanitize_html("\n".join(_texts(_run(
        wh, _al("SSI", "below", 24500.0, note="<b>bán & chạy\nngay"), live))))
    assert "<b>" not in text and "‹b›bán &amp; chạy ngay" in text
    assert "SSI &lt;= 24.00" in text


# ── Lưu: chỉ thứ đã in, không đè alert vừa thêm ─────────────────────────────

def _file(wh) -> Path:
    return pa.alerts_path(wh)


def test_only_printed_lines_are_saved_and_a_new_alert_survives(wh):
    _store(wh, "SSI", [25.0, 23.9])
    hit = _al("SSI", "below", 24500.0)
    gone = _al("VCB", "above", 99000.0, expires="2026-12-20", created_at="2026-12-10T09:00:00")
    pa.save(_file(wh), [hit, gone])
    res = pa.gather(wh, SESSION)
    added = _al("HPG", "above", 70000.0, created_at="2026-12-24T18:01:00")
    pa.save(_file(wh), [hit, gone, added])                      # user thêm trong lúc gửi tin

    pa.save_printed(wh, [ln for ln in res["lines"] if ln["group"] == 1])     # dòng nhóm 4 bị cắt

    on_disk = pa.load(_file(wh))
    assert on_disk[0]["fired"] is True and on_disk[0]["fired_price"] == 23900.0
    assert on_disk[0]["target"] == 24500.0
    assert on_disk[1:] == [gone, added]
    assert "hết hạn" in _texts(pa.gather(wh, SESSION), 4)[0]    # tối sau in lại
    pa.save_printed(wh, pa.gather(wh, SESSION)["lines"])
    assert pa.load(_file(wh))[1]["expired"] is True


def test_saving_does_not_undo_a_live_hit_that_came_first(wh):
    a = _al("SSI", "below", 24500.0)
    live = {**a, "fired": True, "fired_at": "2026-12-24T14:20:00", "fired_price": 24400.0, "message": "x"}
    pa.save(_file(wh), [live])
    pa.save_printed(wh, [{"group": 1, "text": "", "alerts": [
        {**a, "fired": True, "fired_at": "2026-12-24T15:00:00", "fired_price": 23900.0}]}])
    assert pa.load(_file(wh)) == [live]


def test_dropbox_conflict_of_the_alert_and_feed_files_is_named(wh, real_holdings):
    (wh / "_meta").mkdir()
    names = [f"{n} (PICHU's conflicted copy 2026-12-24).json" for n in ("holdings_feed", "price_alerts")]
    for n in (*names, "price_alerts.json"):
        (wh / "_meta" / n).write_text("[]", encoding="utf-8")
    assert real_holdings.conflicted_copies(wh) == names


def test_nothing_to_save_leaves_the_shared_file_alone(wh, monkeypatch):
    pa.save(_file(wh), [_al("SSI", "below", 100.0)])
    monkeypatch.setattr(pa, "write_json_atomic", lambda *a, **k: pytest.fail("không được ghi"))
    pa.save_printed(wh, pa.gather(wh, SESSION)["lines"])


def test_broken_file_says_so_and_is_not_touched(wh, monkeypatch):
    monkeypatch.setattr(pa, "_READ_PAUSE", 0)
    _file(wh).parent.mkdir(parents=True)
    _file(wh).write_bytes(b'[{"ticker": "HPG", "targ')
    res = pa.gather(wh, SESSION, {"k": "2026-12-23"})
    ln, = res["lines"]
    assert ln["group"] == 1 and "Không đọc được file cảnh báo giá" in ln["text"]
    assert res["checked"] == {"k": "2026-12-23"} and res["compared"] == 0
    pa.save_printed(wh, res["lines"])
    assert _file(wh).read_bytes() == b'[{"ticker": "HPG", "targ'


def test_missing_file_means_no_alerts(wh):
    assert pa.gather(wh, SESSION) == {"lines": [], "checked": {}, "compared": 0, "stocks": 0, "uncompared": [],
                                      "unchecked": []}


def test_load_retries_while_dropbox_holds_the_file(wh, monkeypatch):
    monkeypatch.setattr(pa, "_READ_PAUSE", 0)
    pa.save(_file(wh), [_al("SSI", "below", 100.0)])
    real, calls = Path.read_text, []

    def flaky(self, *a, **k):
        calls.append(self)
        if len(calls) == 1:
            raise PermissionError(13, "Dropbox đang giữ file")
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", flaky)
    assert len(pa.load(_file(wh))) == 1


def test_compared_counts_only_levels_checked_against_the_session(wh):
    _store(wh, "SSI", [25.0, 25.0])
    _store(wh, "OLD", [25.0] * 5, last=D22)
    a = _al("SSI", "below", 10000.0)
    late = _al("SSI", "above", 99e3, created_at="2026-12-24T18:00:00")        # tạo sau giờ đóng cửa
    res = _run(wh, a, late, _al("OLD", "below", 100.0))
    assert res["compared"] == 1
    assert _run(wh, a, checked=res["checked"])["compared"] == 1               # gửi lại (--force)


def test_evening_module_never_loads_streamlit_or_the_dashboard(wh):
    """Import `vnstock_dashboard` là chạy cả app ngay trong pipeline."""
    _store(wh, "SSI", [25.0, 23.9])
    pa.save(_file(wh), [_al("SSI", "volume_above", 1.0), _al("VNINDEX", "below", 1.0)])
    code = ("import sys, vnstock_price_alerts as pa; from datetime import date; "
            f"r = pa.gather({str(wh)!r}, date(2026, 12, 24)); "
            "assert r['lines'], r; "
            "assert not {'streamlit', 'vnstock_dashboard'} & set(sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], cwd=_ROOT, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr


def test_real_holdings_module_restates_a_rebased_and_a_not_yet_rebased_store(wh, events, monkeypatch):
    """Chạy với `vnstock_holdings` THẬT (gói 1): 78,000 trước thưởng 2:1 thành 52,000."""
    monkeypatch.delitem(sys.modules, "vnstock_holdings")
    events.append(("GMD", D23, _BONUS))
    a = _al("GMD", "below", 78000.0, created_at="2026-12-22T09:00:00",
            anchor={"date": "2026-12-21", "close": 81.0})
    up = {**a, "condition": "above", "target": 84000.0}
    _store(wh, "GMD", [54.0, 53.4, 53.0, 52.5])                 # kho đã điều chỉnh cả chuỗi
    assert not _fired(_run(wh, a, up))
    _store(wh, "GMD", [81.0, 80.0, 53.0, 52.5])                 # kho chưa điều chỉnh giá cũ
    assert not _fired(_run(wh, a, up))
    _store(wh, "GMD", [81.0, 80.0, 53.0, 51.9])
    text, = _texts(_run(wh, a, up), 1)
    assert "51.90" in text and "52.00" in text and "quyền 23/12" in text


# ── Tạo alert + trang Live ──────────────────────────────────────────────────

def test_new_alert_records_anchor_for_stocks_only(wh):
    now = datetime(2026, 12, 24, 10, 0)
    a = pa.new_alert("SSI", "below", 24500.0, "thủng nền", date(2027, 3, 24), wh, now)
    assert a == {"ticker": "SSI", "condition": "below", "target": 24500.0, "fired": False,
                 "created_at": "2026-12-24T10:00:00", "note": "thủng nền", "expires": "2027-03-24",
                 "anchor": {"date": "2026-12-23", "close": 25.6}}
    assert "anchor" not in pa.new_alert("VNINDEX", "below", 1700.0, "x", date(2027, 3, 24), wh, now)
    assert pa.new_alert("SSI", "ma50_below", 5.0, "x", date(2027, 3, 24), wh, now)["target"] == 0.0


def test_new_alert_is_still_created_when_the_anchor_cannot_be_read(wh, holdings):
    def broken(*a):
        raise OSError("kho bị khoá")

    holdings.plan_anchor = broken
    a = pa.new_alert("SSI", "below", 24500.0, "x", date(2027, 3, 24), wh, datetime(2026, 12, 24, 10, 0))
    assert a["ticker"] == "SSI" and "anchor" not in a


def test_live_checker_skips_expired_and_ma50_alerts(alert_env):  # noqa: F811
    today = date.today()
    base = {"ticker": "VCB", "condition": "above", "target": 25.0, "fired": False}
    alerts = [{**base, "created_at": "a", "expires": str(today - timedelta(days=1))},
              {**base, "created_at": "b", "expired": True},
              {**base, "created_at": "c", "condition": "ma50_above", "target": 0.0},
              {**base, "created_at": "d", "expires": str(today)}]
    alert_env["save_alerts"](alerts)
    st = types.SimpleNamespace(session_state={"_tg_token": "t", "_tg_chat": "c"}, toast=lambda m: None)
    load_source_fns("dashboard/analysis_tab.py", "_alert_checker", "_ALERT_SAVE_FAIL_MAX", st=st,
                    **{k: alert_env[k] for k in ("load_alerts", "save_alerts", "check_and_fire_alerts")}
                    )["_alert_checker"]()
    on_disk = alert_env["load_alerts"]()
    assert on_disk[:3] == alerts[:3]
    assert on_disk[3]["fired"] is True and len(alert_env["sent"]) == 1


def _sidebar(alert_env, click=None, **inputs):  # noqa: F811
    """Chạy ĐÚNG khối "Cảnh báo giá" ở sidebar trang Phân tích với các ô đã điền `inputs`."""
    import dashboard.analysis_tab as tab
    from tests.test_tab_render_smoke import _fake_streamlit

    tree = ast.parse((_ROOT / "dashboard" / "analysis_tab.py").read_text(encoding="utf-8"))
    side = next(n for n in ast.walk(tree) if isinstance(n, ast.With) and "Cảnh báo giá" in ast.unparse(n))
    start = next(i for i, n in enumerate(side.body) if "Cảnh báo giá" in ast.unparse(n))
    st = _fake_streamlit()
    shown: list = []

    def widget(default):
        def _w(label, *a, key=None, value=None, **k):
            shown.append((key, label))
            return inputs.get(key, value if value is not None else default)
        return _w

    st.text_input, st.number_input, st.date_input = widget(""), widget(0.0), widget(None)
    st.selectbox = lambda label, options, *, key=None, format_func=str, **k: (
        shown.append((key, [format_func(o) for o in options])) or inputs.get(key, options[0]))
    st.button = lambda label, key=None, **k: shown.append((key, label)) or key == click

    def _rerun():
        raise _Rerun

    st.rerun = _rerun
    try:
        exec(compile(ast.Module(side.body[start:], []), "analysis_tab.py", "exec"),
             {**vars(tab), "st": st, **{k: alert_env[k] for k in
                                        ("ALERTS_PATH", "load_alerts", "save_alerts")}})
    except _Rerun:
        pass
    st.shown = shown
    return st


_FORM = {"alert_ticker": "ssi", "alert_cond": "below", "alert_target": 24500.0, "alert_note": " thủng nền "}


def test_form_saves_note_expiry_and_anchor(alert_env):  # noqa: F811
    _sidebar(alert_env, "alert_create", **_FORM)
    a, = alert_env["load_alerts"]()
    assert (a["ticker"], a["condition"], a["target"], a["note"]) == ("SSI", "below", 24500.0, "thủng nền")
    assert a["expires"] == str(date.today() + timedelta(days=90))
    assert a["anchor"] == {"date": "2026-12-23", "close": 25.6}


@pytest.mark.parametrize("change, named", [
    ({"alert_note": "  "}, "ghi chú"), ({"alert_target": 0.0}, "giá trị mục tiêu"),
    ({"alert_ticker": ""}, "mã"), ({"alert_expires": date(2020, 1, 1)}, "ngày hết hạn")])
def test_form_refuses_an_incomplete_alert_and_says_what_is_missing(alert_env, change, named):  # noqa: F811
    st = _sidebar(alert_env, "alert_create", **{**_FORM, **change})
    assert alert_env["load_alerts"]() == []
    assert named in st.warning.call_args.args[0]


def test_ma50_alert_needs_no_target_and_hides_the_box(alert_env):  # noqa: F811
    st = _sidebar(alert_env, "alert_create", **{**_FORM, "alert_cond": "ma50_below"})
    assert "alert_target" not in [k for k, _ in st.shown]
    a, = alert_env["load_alerts"]()
    assert a["condition"] == "ma50_below" and a["target"] == 0.0


def test_form_catches_a_price_typed_in_thousands(alert_env):  # noqa: F811
    root = alert_env["ALERTS_PATH"].parent.parent
    _store(root, "SSI", [25.0] * 5, last=date.today())
    _store(root, "VNINDEX", [1700.0] * 5, last=date.today())
    st = _sidebar(alert_env, "alert_create", **{**_FORM, "alert_target": 24.5})
    assert alert_env["load_alerts"]() == [] and "24,500" in st.warning.call_args.args[0]
    _sidebar(alert_env, "alert_create", **_FORM)
    _sidebar(alert_env, "alert_create", **{**_FORM, "alert_ticker": "VNINDEX", "alert_target": 1650.0})
    assert [a["ticker"] for a in alert_env["load_alerts"]()] == ["SSI", "VNINDEX"]


def test_sidebar_lists_ma50_and_treats_expired_like_fired(alert_env):  # noqa: F811
    live = _al("SSI", "ma50_below", expires=str(date.today()), note="xem <lại>")
    alert_env["save_alerts"]([
        live, _al("VCB", "above", 1.0, expires=str(date.today() - timedelta(days=1))),
        _al("HPG", "above", 1.0, expired=True), _al("FPT", "above", 1.0, fired=True)])
    st = _sidebar(alert_env)
    captions = [c.args[0] for c in st.caption.call_args_list]
    assert any(c.startswith("1 đang chờ · 3 ") for c in captions)
    assert any("không cần mở app" in c and "Live" in c for c in captions)
    rows = [c.args[0] for c in st.markdown.call_args_list if "SSI" in c.args[0]]
    assert len(rows) == 1 and "50 phiên" in rows[0] and "?" not in rows[0] and "xem &lt;lại&gt;" in rows[0]
    _sidebar(alert_env, "alert_clear")
    assert alert_env["load_alerts"]() == [live]


def test_form_offers_both_ma50_conditions(alert_env):  # noqa: F811
    labels = dict(_sidebar(alert_env).shown)["alert_cond"]
    assert sum("trung bình 50 phiên" in x for x in labels) == 2


def test_dashboard_reads_alerts_through_the_shared_strict_reader(alert_env, tmp_path):  # noqa: F811
    alert_env["save_alerts"]([_al("SSI", "below", 1.0)])
    assert alert_env["load_alerts"]() == pa.load(alert_env["ALERTS_PATH"])
    alert_env["ALERTS_PATH"].write_text(json.dumps({"a": 1}), encoding="utf-8")
    for read in (alert_env["load_alerts"], lambda: pa.load(alert_env["ALERTS_PATH"])):
        with pytest.raises(ValueError):
            read()


# ── Vòng soi độc lập 24/12: mỗi test một lỗi đã dựng lại được ───────────────────

D25 = date(2026, 12, 25)


@pytest.fixture()
def real_holdings(monkeypatch):
    """`vnstock_holdings` THẬT (gói 1) thay bản giả."""
    monkeypatch.delitem(sys.modules, "vnstock_holdings")
    return importlib.import_module("vnstock_holdings")


def _nights(wh, a, closes, first=D21):
    """Chạy tin tối liền nhau: mỗi phần tử của `closes` là cả chuỗi kho của tối đó. Trả kết quả từng tối."""
    out, checked = [], {}
    for day, series in zip(pd.bdate_range(first, periods=len(closes)), closes):
        _store(wh, a["ticker"], series, last=day.date())
        res = _run(wh, a, session=day.date(), checked=json.loads(json.dumps(checked)))
        out.append(res)
        checked = res["checked"]                                # holdings_note.json giữ qua JSON
    return out


def _old(ticker, condition, target, created):
    """Alert của form cũ: không ghi chú, không hạn, không neo."""
    return {"ticker": ticker, "condition": condition, "target": target, "fired": False,
            "created_at": created}


# 1. Tạo đúng ngày GDKHQ mà sổ sự kiện không biết: neo là giá TRƯỚC quyền, mức gõ là giá SAU quyền.

def test_alert_made_on_an_unknown_ex_day_keeps_the_level_the_user_typed(wh, real_holdings):
    made = {"created_at": "2026-12-24T10:00:00", "anchor": {"date": "2026-12-23", "close": 60.0}}
    _store(wh, "XYZ", [40.0, 40.0, 38.5])                       # tối đó kho đã điều chỉnh 60 ⇒ 40
    up, down = _al("XYZ", "above", 42000.0, **made), _al("XYZ", "below", 39000.0, **made)
    res = _run(wh, up, down)
    assert [a["condition"] for a in _fired(res)] == ["below"]
    text, = _texts(res, 1)
    assert "38.50" in text and "39.00" in text and "quy đổi" not in text

    _store(wh, "XYZ", [40.0, 40.0, 38.5, 41.0], last=D25)       # 41,000 > 28,000 nhưng < 42,000
    assert not _fired(_run(wh, up, session=D25, checked=res["checked"]))
    _store(wh, "XYZ", [40.0, 40.0, 38.5, 42.5], last=D25)
    assert "42.00" in _texts(_run(wh, up, session=D25, checked=res["checked"]), 1)[0]


def test_level_from_a_day_that_was_never_checked_is_not_restated_by_guess(wh, real_holdings, events):
    """Đặt trong phiên 23, tối 23 không gửi được tin, kho đã điều chỉnh: quyền là ngày 23 (mức gõ đã
    theo giá mới) hay ngày 24 (phải quy đổi)? Chỉ sổ sự kiện biết."""
    a = _al("XYZ", "above", 42000.0, created_at="2026-12-23T10:00:00",
            anchor={"date": "2026-12-22", "close": 60.0})
    _store(wh, "XYZ", [40.0, 38.5, 38.5])
    res = _run(wh, a)
    assert not _fired(res) and res["checked"] == {} and "XYZ" in _texts(res, 1)[0]
    events.append(("XYZ", D23, _BONUS))
    assert _run(wh, a)["lines"] == []                           # 42,000 đã theo giá sau quyền
    events[:] = [("XYZ", D24, _BONUS)]
    assert "28.00" in _texts(_run(wh, a), 1)[0]


def test_pending_tickers_are_offered_to_the_event_refresh(wh):
    """Lịch quyền chỉ phủ VN30, 40 mã sôi động, lệnh mở và mã đang giữ. Mã gõ nhầm (không có trong
    kho) thì không gọi: ba mã lỗi liền là lượt làm mới tự dừng."""
    for t in ("XYZ", "OLD", "HIT"):
        _store(wh, t, [40.0])
    pa.save(_file(wh), [_al("xyz ", "above", 42000.0, expires="2999-01-01"),
                        _al("OLD", "below", 1.0, expires="2020-01-01"),
                        _al("HIT", "below", 1.0, fired=True), _al("SSSI", "below", 1.0),
                        _al("VNINDEX", "below", 1700.0), _al("", "below", 1.0)])
    assert pa.pending_tickers(wh) == ["XYZ"]


# 2. Alert không có neo.

def test_old_alert_from_before_the_event_ledger_is_asked_about_not_fired(wh, real_holdings):
    """60,000 gõ lúc giá 78,000; thưởng 2:1 trước khi có sổ sự kiện ⇒ 52,000 không phải đã thủng."""
    _store(wh, "GMD", [52.0] * 60)
    res = _run(wh, _old("GMD", "below", 60000.0, "2026-10-01T09:00:00"))
    assert not _fired(res) and res["compared"] == 0 and res["checked"] == {}      # tối mai hỏi lại
    line, = _texts(res, 1)
    assert "GMD" in line and "01/10" in line and "đặt lại" in line


def test_nightly_alert_without_an_anchor_survives_a_rebase_nobody_announced(wh, real_holdings):
    """Kho bỗng chia 60 thành 40 mà sổ sự kiện không biết: mức đúng là 55,000 hay 36,667 thì chưa rõ. Mức
    "xuống dưới" so với số CAO hơn: báo thừa một lần, nêu cả hai số và nhờ đặt lại."""
    a = _old("XYZ", "below", 55000.0, "2026-12-21T10:00:00")
    before = [[60.0] * 5, [60.0] * 6, [60.0] * 7]
    nights = _nights(wh, a, [*before, [40.0] * 7 + [38.5]])
    assert all(r["lines"] == [] for r in nights[:3])            # neo ghi tối đầu, tối thứ tư mới đo ra
    text, = _texts(nights[3], 1)
    assert "38.50" in text and "55.00 hay 36.667" in text and "đặt lại cảnh báo" in text


def test_unsure_above_level_is_named_every_night_and_fires_only_at_the_higher_level(wh, real_holdings):
    """Cùng cảnh đó với mức "lên trên" 65,000 (hay 43,333): so với số cao thì 44,000 là "chưa tới", mà có
    thể đã tới rồi ⇒ phải nói chưa so được, không được im."""
    a = _old("XYZ", "above", 65000.0, "2026-12-21T10:00:00")
    before = [[60.0] * 5, [60.0] * 6]
    *_, third, fourth = _nights(wh, a, [*before, [40.0] * 6 + [44.0], [40.0] * 6 + [44.0, 42.0]])
    for res in (third, fourth):
        assert not _fired(res) and res["compared"] == 0
        line, = _texts(res, 1)
        assert line.startswith("Chưa so được cảnh báo giá: XYZ") and "65.00 hay 43.333" in line
        assert "đặt lại cảnh báo" in line and "lưu lại mức" not in line      # trang chỉ có xoá và đặt mới
    sure = _nights(wh, a, [*before, [40.0] * 6 + [66.0]])[-1]    # tới cả số cao: chắc chắn
    assert "66.00" in _texts(sure, 1)[0] and len(_fired(sure)) == 1


def test_sessions_that_were_unsure_are_compared_once_the_rights_day_is_known(wh, real_holdings, events):
    a = _al("XYZ", "above", 65000.0, created_at="2026-12-21T10:00:00",
            anchor={"date": "2026-12-18", "close": 60.0})
    checked = {pa.alert_key(a): "2026-12-22"}
    _store(wh, "XYZ", [40.0] * 6 + [44.0, 42.0])                # 23: 44.0, 24: 42.0
    res = _run(wh, a, checked=checked)
    assert not _fired(res) and res["checked"] == checked        # cả hai phiên còn chờ
    events.append(("XYZ", D23, _BONUS))                         # tối sau sổ mới biết: mức là 43,333
    _store(wh, "XYZ", [40.0] * 6 + [44.0, 42.0, 42.0], last=D25)
    text, = _texts(_run(wh, a, session=D25, checked=res["checked"]), 1)
    assert "ngày 23/12" in text and "44.00" in text and "43.333" in text


def test_live_hit_is_not_called_false_while_the_level_is_unsure(wh, real_holdings):
    """Kho bị nâng giá cũ mà không ai biết vì sao: số cao hơn có thể không phải mức đúng. Cũng không nói trơn
    là đã chạm."""
    a = _al("XYZ", "above", 42000.0, created_at="2026-12-22T10:00:00", anchor={"date": "2026-12-21", "close": 40.0},
            fired=True, fired_at="2026-12-24T10:32:11", fired_price=43000.0)
    _store(wh, "XYZ", [44.0] * 5)                               # 42,000 hay 46,200
    assert _texts(_run(wh, a), 1) == [
        "Đã chạm trong phiên: XYZ >= 42.00 lúc 10:32 (giá quá khứ trong kho đã điều chỉnh, chưa rõ mức đúng là "
        "46.20 hay 42.00, đặt lại cảnh báo theo giá hôm nay)."]


def test_old_alert_does_not_dig_up_sessions_from_before_the_feature(wh, real_holdings):
    a = _old("SSI", "below", 24500.0, "2026-12-01T09:00:00")
    _store(wh, "SSI", [25.0] * 5 + [23.9, 25.0, 25.0])
    res = _run(wh, a)
    assert res["lines"] == [] and res["compared"] == 1
    # tối đầu ghi lại neo ⇒ kho đổi cơ sở tối sau vẫn đo được: nói cả hai mức, không báo trơn 24,500
    _store(wh, "SSI", [16.67] * 8 + [16.5], last=D25)
    assert "24.50 hay 16.337" in _texts(_run(wh, a, session=D25, checked=res["checked"]), 1)[0]


# 3. Mã chỉ thiếu đúng phiên này.

def test_alert_waiting_for_tonights_price_is_reported_as_not_compared(wh):
    _store(wh, "VNINDEX", [1750.0] * 5, last=D23)
    nan = [25.0] * 5 + [float("nan")]
    _store(wh, "SSI", nan)
    res = _run(wh, _al("VNINDEX", "below", 1700.0), _al("VNINDEX", "above", 1800.0),
               _al("SSI", "below", 24500.0), _al("VCB", "below", 10000.0))
    assert res["lines"] == [] and res["compared"] == 1
    assert res["uncompared"] == ["VNINDEX", "SSI"]
    # đặt sau giờ đóng cửa: phiên này không thuộc phần phải kiểm
    late = _al("VNINDEX", "below", 1700.0, created_at="2026-12-24T18:00:00")
    assert _run(wh, late)["uncompared"] == []


# 3b. Mã updater không lấy được giá, hoặc đang bị cách ly: bar cuối trong kho có thể là bar dở của nút 📥.

def test_unfinished_bar_is_not_compared_until_the_price_is_final(wh):
    _store(wh, "SSI", [25.0, 25.0, 23.9])
    _store(wh, "MBS", [25.0, 25.0, 25.0])
    a, b = (_al(t, "below", 24500.0, created_at="2026-12-23T09:30:00") for t in ("SSI", "MBS"))
    checked = {pa.alert_key(x): "2026-12-23" for x in (a, b)}
    pa.save(_file(wh), [a, b])
    res = pa.gather(wh, SESSION, checked, not_final={"SSI"})
    assert res["lines"] == [] and res["compared"] == 1 and res["uncompared"] == ["SSI"]
    assert res["checked"][pa.alert_key(a)] == "2026-12-23"
    assert res["checked"][pa.alert_key(b)]["day"] == "2026-12-24"
    _store(wh, "SSI", [25.0, 25.0, 24.4, 25.0], last=D25)        # tối sau có giá chốt: so bù
    text, = _texts(pa.gather(wh, D25, res["checked"]), 1)
    assert "ngày 24/12" in text and "24.40" in text


def test_ticker_still_failing_the_next_night_keeps_its_old_bar_waiting(wh):
    """Bar dở của phiên 23, tối 24 vẫn không lấy được giá: bar đó chưa thành giá đóng cửa."""
    _store(wh, "SSI", [25.0, 25.0, 23.9], last=D23)
    a = _al("SSI", "below", 24500.0, created_at="2026-12-22T09:30:00")
    res = pa.evaluate_close([a], wh, SESSION, {pa.alert_key(a): "2026-12-22"}, not_final={"SSI"})
    assert res["lines"] == [] and res["checked"] == {pa.alert_key(a): "2026-12-22"}
    assert res["uncompared"] == ["SSI"]


def test_quarantined_ticker_is_not_said_to_be_older_than_it_is(wh):
    _store(wh, "OLD", [25.0] * 5, last=D22)
    a = _al("OLD", "below", 10000.0, created_at="2026-12-01T09:00:00")
    res = pa.evaluate_close([a], wh, SESSION, None, not_final={"OLD"})
    assert _texts(res, 4) == ["Cảnh báo giá chưa kiểm được vì thiếu giá: OLD (giá mới nhất 22/12)."]


def test_bar_followed_by_a_newer_one_is_final(wh):
    """Lượt cập nhật lấy lại bar cuối trước khi nối: chạy bù thứ Hai thì bar phiên trước đã là giá chốt."""
    _store(wh, "SSI", [25.0, 23.9, 25.0], last=D25)
    a = _al("SSI", "below", 24500.0)
    assert _fired(pa.evaluate_close([a], wh, SESSION, None, not_final={"SSI"}))


# 4. Mã vài trăm đồng kho để nguyên theo đồng.

def test_penny_stored_raw_in_dong_is_not_multiplied_again(wh):
    _store(wh, "AVF", [400.0, 500.0, 400.0])
    res = _run(wh, _al("AVF", "above", 500.0), _al("AVF", "below", 450.0))
    assert [a["condition"] for a in _fired(res)] == ["below"]
    assert _fired(res)[0]["fired_price"] == 400.0 and "đóng cửa 0.40," in _texts(res, 1)[0]
    assert "đóng cửa 0.40," in _texts(_run(wh, _al("AVF", "change_down", 5.0)), 1)[0]


def test_stock_worth_400_thousand_is_still_read_in_thousands(wh):
    _store(wh, "VNZ", [400.0, 400.0])
    res = _run(wh, _al("VNZ", "below", 450000.0), _al("VNZ", "above", 450000.0))
    assert [a["fired_price"] for a in _fired(res)] == [400000.0]


def test_form_accepts_a_penny_stored_raw_in_dong(alert_env):  # noqa: F811
    _store(alert_env["ALERTS_PATH"].parent.parent, "AVF", [400.0] * 5, last=date.today())
    st = _sidebar(alert_env, "alert_create", **{**_FORM, "alert_ticker": "AVF", "alert_target": 350.0})
    assert not st.warning.called
    assert alert_env["load_alerts"]()[0]["target"] == 350.0


# 5. Alert đang chờ phải xoá được, alert cũ không hạn phải có hạn.

def test_pending_alert_can_be_deleted_from_its_row(alert_env):  # noqa: F811
    until = str(date.today())
    keep = _al("SSI", "below", 24500.0, expires=until)
    typo = _al("SSSI", "below", 24500.0, expires=until)
    broken = {"ticker": "<b>HPG", "target": "hai mươi", "expires": until}
    alert_env["save_alerts"]([keep, typo, broken])
    st = _sidebar(alert_env)                                    # alert sai định dạng không làm sập trang
    assert any("&lt;b&gt;HPG" in c.args[0] for c in st.markdown.call_args_list)
    keys = [k for k, _ in st.shown if str(k).startswith("alert_del_")]
    assert len(set(keys)) == 3

    fresh = _al("VCB", "above", 99000.0, expires=until)
    before = alert_env["load_alerts"]
    calls = []

    def load():                                                 # alert user thêm sau khi vẽ trang
        calls.append(1)
        if len(calls) == 2:
            alert_env["save_alerts"]([keep, typo, broken, fresh])
        return before()

    alert_env["load_alerts"] = load
    _sidebar(alert_env, f"alert_del_{pa.alert_key(typo)}")
    assert before() == [keep, broken, fresh]
    _sidebar(alert_env, f"alert_del_{pa.alert_key(broken)}")
    assert before() == [keep, fresh]


@pytest.mark.parametrize("load, save", [("raise", True), ("ok", False)])
def test_failed_delete_says_so(alert_env, load, save):  # noqa: F811
    a = _al("SSI", "below", 24500.0, expires=str(date.today()))
    alert_env["save_alerts"]([a])
    real, calls = alert_env["load_alerts"], []

    def flaky():
        calls.append(1)
        if load == "raise" and len(calls) == 2:
            raise ValueError("Dropbox đang ghi dở")
        return real()

    alert_env["load_alerts"] = flaky
    if not save:
        alert_env["save_alerts"] = lambda al: False
    st = _sidebar(alert_env, f"alert_del_{pa.alert_key(a)}")
    assert "chưa xoá" in st.error.call_args.args[0] and real() == [a]


def test_old_alert_without_expiry_stops_after_90_days(wh):
    """VN30F1M không có giá ngày trong kho: trước đây in "kho chưa có giá" mỗi tối mãi mãi."""
    a = _old("VN30F1M", "below", 1700.0, "2026-06-05T09:00:00")
    ln, = _run(wh, a)["lines"]
    assert ln["group"] == 4 and "hết hạn" in ln["text"] and ln["alerts"][0]["expired"] is True
    assert pa.is_expired(a, date(2026, 9, 4)) and not pa.is_expired(a, date(2026, 9, 3))
    assert not pa.is_expired({"ticker": "SSI"})                 # không rõ ngày tạo thì không tự bỏ


# 6. Trang Live so mức gốc sau ngày quyền.

def _gmd_live(alert_env, events):  # noqa: F811
    """GMD below 70,000 gõ lúc 78,000; hôm nay thưởng 2:1, giá 52,000 (mức đúng là ~46,667)."""
    today = date.today()
    a = _al("GMD", "below", 70000.0, created_at=f"{today - timedelta(days=20)}T09:00:00",
            expires=str(today + timedelta(days=30)))
    alert_env["save_alerts"]([a])
    alert_env["load_live_quote"] = lambda t: {"price": 52000.0, "chg_pct": 0.0, "volume": 1e6}
    st = types.SimpleNamespace(session_state={"_tg_token": "t", "_tg_chat": "c"}, toast=lambda m: None)
    return a, today, load_source_fns(
        "dashboard/analysis_tab.py", "_alert_checker", "_ALERT_SAVE_FAIL_MAX", st=st,
        **{k: alert_env[k] for k in ("load_alerts", "save_alerts", "check_and_fire_alerts")}
    )["_alert_checker"]


def test_live_leaves_a_level_from_before_the_ex_day_to_the_evening(alert_env, events):  # noqa: F811
    a, today, check = _gmd_live(alert_env, events)
    events.append(("GMD", today, _BONUS))
    check()
    assert alert_env["sent"] == [] and alert_env["load_alerts"]() == [a]
    events[:] = [("GMD", today - timedelta(days=30), _BONUS)]   # quyền trước lúc đặt mức: so được
    check()
    assert len(alert_env["sent"]) == 1


def _false_live(**kw):
    return _al("GMD", "below", 70000.0, created_at="2026-12-02T10:00:00",
               anchor={"date": "2026-12-01", "close": 78.0}, fired=True,
               fired_at="2026-12-24T09:15:02", fired_price=52000.0, message="x", **kw)


def test_false_live_hit_is_corrected_and_the_alert_stays_pending(wh, events, real_holdings):
    events.append(("GMD", D24, _BONUS))
    a = _false_live()
    pa.save(_file(wh), [a])
    _store(wh, "GMD", [52.0] * 18)                              # kho đã điều chỉnh 78 ⇒ 52
    res = pa.gather(wh, SESSION, {pa.alert_key(a): "2026-12-23"})
    line, = _texts(res, 1)
    assert "báo nhầm" in line and "46.667" in line and "52.00" in line and "09:15" in line
    pa.save_printed(wh, res["lines"])
    on_disk, = pa.load(_file(wh))
    assert on_disk == {k: v for k, v in {**a, "fired": False}.items()
                       if k not in ("fired_at", "fired_price", "message")}
    _store(wh, "GMD", [52.0] * 18 + [46.0], last=D25)           # lần chạm THẬT vẫn được báo
    res = pa.gather(wh, D25, res["checked"])
    assert "46.00" in _texts(res, 1)[0] and len(_fired(res)) == 1


def test_true_live_hit_after_a_rights_day_is_not_called_false(wh, events, real_holdings):
    events.append(("GMD", D24, _BONUS))
    _store(wh, "GMD", [52.0] * 18)
    a = {**_false_live(), "fired_price": 46000.0}
    assert _texts(_run(wh, a, checked={pa.alert_key(a): "2026-12-23"}), 1) == [
        "Đã chạm trong phiên: GMD <= 70.00 lúc 09:15."]


def test_undoing_a_live_hit_does_not_touch_a_newer_one(wh):
    a = _false_live()
    newer = {**a, "fired_at": "2026-12-24T14:40:00", "fired_price": 46000.0}
    undo = {**a, "fired": False}
    assert pa.merge_fired([newer], [undo]) == [newer]
    clean = {k: v for k, v in undo.items() if k not in ("fired_at", "fired_price", "message")}
    assert pa.merge_fired([clean], [undo]) == [clean]


# 7. Quyền không đọc được tỉ lệ.

def test_unreadable_rights_event_asks_to_review_a_level_that_did_not_fire(wh, holdings):
    _store(wh, "GMD", [46.0, 46.0])
    holdings.answers["GMD"] = {"review": True, "note": "có sự kiện 23/12 app không đọc được tỉ lệ, xem lại mức này"}
    a = _al("GMD", "above", 62000.0)
    res = _run(wh, a)
    assert not _fired(res) and res["compared"] == 0
    note = holdings.answers["GMD"]["note"]
    assert _texts(res, 1) == [f"Chưa so được cảnh báo giá: GMD ({note})."]
    assert _fired(_run(wh, {**a, "condition": "below"}))        # đã chạm thì vẫn báo, kèm lời dặn


# 8. Nhiều mã chạm cùng lúc.

def test_tonights_hits_come_first_and_every_merged_name_keeps_its_date(wh):
    names = ["AAA", "BBB", "CCC", "DDD"]
    for t in names:
        _store(wh, t, [20.0, 30.0, 20.0, 20.0, 20.0])           # chỉ chạm phiên 21/12
    _store(wh, "SSI", [25.0, 23.9])
    res = _run(wh, *[_al(t, "above", 28000.0, created_at="2026-12-18T09:00:00") for t in names],
               _al("SSI", "below", 24500.0, note="bán hết"))
    lines = _texts(res, 1)
    assert lines[0].startswith("SSI đóng cửa 23.90") and "bán hết" in lines[0]
    assert lines[3] == "Cũng chạm mức báo: CCC >= 28.00 ngày 21/12, DDD >= 28.00 ngày 21/12."
    assert len(lines) == 4 and len(_fired(res)) == 5


# 9. Alert cũ gõ theo nghìn đồng.

@pytest.mark.parametrize("condition, target", [("below", 24.5), ("above", 20.0)])
def test_old_level_typed_in_thousands_is_asked_about(wh, condition, target):
    _store(wh, "SSI", [25.0, 25.3, 23.9])
    res = _run(wh, _old("SSI", condition, target, "2026-12-20T09:00:00"))
    assert not _fired(res) and res["compared"] == 0 and res["checked"] == {}
    line, = _texts(res, 1)
    assert "SSI" in line and f"{target * 1000:,.0f}" in line and "1,000 lần" in line


# 10. Cổ tức nhỏ hơn sai số đo cơ sở giá.

_CASH_250 = "Trả cổ tức bằng tiền mặt, 250 đồng/CP"


@pytest.mark.parametrize("closes, anchor, target, hits", [
    ([25.0, 23.74], ("2026-12-23", 25.0), 5.0, 0),              # kho còn 25.0: thật là −4.08%
    ([25.0, 23.74], ("2026-12-23", 25.0), 4.0, 1),
    ([24.75, 23.5], ("2026-12-23", 25.0), 5.0, 1)])             # kho đã trừ: −5.05%
def test_small_dividend_day_uses_the_price_after_the_dividend(wh, events, closes, anchor, target, hits):
    _store(wh, "SSI", closes)
    events.append(("SSI", SESSION, _CASH_250))
    res = _run(wh, _al("SSI", "change_down", target,
                       anchor={"date": anchor[0], "close": anchor[1]}))
    assert len(_fired(res)) == hits
    if hits:
        assert ("giảm 4.1%" if target == 4.0 else "giảm 5.0%") in _texts(res, 1)[0]
    else:
        assert res["lines"] == [] and res["compared"] == 1


def test_small_dividend_with_an_older_anchor_is_only_told_when_both_readings_agree(wh, events):
    """Lượt cập nhật chỉ ghi đè bar cuối cũ: neo xa hơn không cho biết bar đó đã trừ cổ tức chưa."""
    events.append(("SSI", SESSION, _CASH_250))
    anchor = {"date": "2026-12-22", "close": 25.0}
    _store(wh, "SSI", [25.0, 25.0, 23.74])                      # −5.04% hay −4.08%
    res = _run(wh, _al("SSI", "change_down", 5.0, anchor=anchor))
    assert not _fired(res) and "24/12" in _texts(res, 1)[0]
    _store(wh, "SSI", [25.0, 25.0, 23.0])                       # đằng nào cũng quá 5%
    assert _fired(_run(wh, _al("SSI", "change_down", 5.0, anchor=anchor)))


# 11. Live bắn đúng ngày tạo mà tối đó không gửi được tin.

def test_live_hit_on_the_first_day_is_told_after_a_failed_message(wh):
    a = _al("SSI", "below", 24500.0, created_at="2026-12-23T09:30:00", fired=True,
            fired_at="2026-12-23T10:32:11", fired_price=24400.0)
    res = _run(wh, a)
    assert _texts(res, 1) == ["Đã chạm trong phiên: SSI <= 24.50 lúc 10:32 ngày 23/12."]
    assert _run(wh, a, session=D25, checked=res["checked"])["lines"] == []        # chỉ nhắc một lần
    old = {**a, "created_at": "2026-11-02T09:30:00", "fired_at": "2026-11-02T10:32:11"}
    assert _run(wh, old)["lines"] == []                          # chuyện hàng tháng trước thì thôi


# 12. Mã mới niêm yết chưa đủ 51 phiên.

def test_ma50_on_a_new_listing_is_mentioned_once_as_information(wh):
    a = _al("NEW", "ma50_below", created_at="2026-12-21T09:00:00")
    nights = _nights(wh, a, [[20.0] * n for n in (48, 49, 50, 51)] + [[20.0] * 51 + [19.0]])
    assert [len(r["lines"]) for r in nights] == [1, 0, 0, 0, 1]
    assert nights[0]["lines"][0]["group"] == 4 and "NEW" in nights[0]["lines"][0]["text"]
    assert [r["compared"] for r in nights] == [0, 0, 0, 1, 1]
    assert _fired(nights[4]) and all(r["uncompared"] == [] for r in nights)


# ── Vòng soi độc lập thứ hai ─────────────────────────────────────────────────

D28 = date(2026, 12, 28)


def _final(ln):
    """Dòng thôi kiểm: alert được đánh dấu hết hạn."""
    return [a["ticker"] for a in ln["alerts"] if a.get("expired")]


# 13. Hết hạn mà phiên cuối chưa so được: chưa được bỏ.

def test_an_expired_alert_waits_for_the_price_of_its_last_session(wh):
    """Bị cách ly đúng phiên hết hạn, phiên đó chạm mức: giá chốt về thì vẫn phải báo."""
    a = _al("SSI", "below", 24500.0, expires="2026-12-24")
    _store(wh, "SSI", [25.0, 25.0], last=D23)
    res = _run(wh, a)
    assert res["lines"] == [] and res["uncompared"] == ["SSI"]
    res = _run(wh, a, session=D25, checked=res["checked"])      # vẫn chưa có giá phiên 24/12
    for t in ("VCB", "HPG", "FPT"):
        _store(wh, t, [60.0] * 10, last=D28)
    res = _run(wh, a, session=D28, checked=res["checked"])
    ln, = res["lines"]
    assert "SSI (giá mới nhất 23/12)" in ln["text"] and _final(ln) == []
    _store(wh, "SSI", [25.0, 25.0, 23.9, 25.0, 25.0], last=D28)
    assert "SSI ngày 24/12 đóng cửa 23.90" in _texts(_run(wh, a, session=D28, checked=res["checked"]), 1)[0]


def test_a_touch_on_the_last_day_survives_a_lost_note_and_a_failed_update(wh):
    """Tối hết hạn Telegram hỏng, tối sau updater không lấy được mã: bar 24/12 lúc đó chưa chắc là giá chốt."""
    a = _al("SSI", "below", 24500.0, expires="2026-12-24")
    checked = {pa.alert_key(a): "2026-12-23"}
    _store(wh, "SSI", [25.0, 23.9])
    res = pa.evaluate_close([a], wh, D25, checked, not_final={"SSI"})
    assert res["lines"] == [] and res["uncompared"] == ["SSI"] and res["checked"] == checked
    _store(wh, "SSI", [25.0, 23.9, 25.0], last=D25)
    assert "ngày 24/12" in _texts(_run(wh, a, session=D25, checked=res["checked"]), 1)[0]


def test_an_expired_alert_stops_waiting_after_two_weeks_and_says_so(wh):
    a = _al("SSI", "below", 24500.0, expires="2026-12-24")
    checked = {pa.alert_key(a): "2026-12-23"}
    _store(wh, "SSI", [25.0], last=D23)
    late = date(2027, 1, 8)
    for t in ("VCB", "HPG", "FPT"):
        _store(wh, t, [60.0] * 20, last=late)
    assert _final(_run(wh, a, session=date(2027, 1, 7), checked=checked)["lines"][0]) == []
    ln, = _run(wh, a, session=late, checked=checked)["lines"]
    assert ln["group"] == 1 and _final(ln) == ["SSI"]
    assert "hết hạn mà chưa so được" in ln["text"] and "SSI <= 24.50 (phiên 24/12" in ln["text"]


def test_a_long_list_of_uncompared_sessions_is_told_as_a_range(wh, holdings):
    holdings.answers["SSI"] = {"review": True, "note": "xem lại"}
    a = _al("SSI", "above", 33000.0, created_at="2026-11-02T10:00:00", expires="2026-12-04")
    _store(wh, "SSI", [27.3] * 60, last=D28)
    ln, = _run(wh, a, session=D28)["lines"]
    assert "SSI >= 33.00 (từ phiên 02/11 tới 04/12 chưa rõ mức nào đúng)" in ln["text"]
    few = {**a, "expires": "2026-11-04"}
    ln, = _run(wh, few, session=D28)["lines"]
    assert "(phiên 02/11, 03/11, 04/11 chưa rõ mức nào đúng)" in ln["text"]


def test_a_level_in_doubt_on_its_last_day_is_not_dropped_as_expired(wh, real_holdings, events):
    a = _al("XYZ", "above", 65000.0, created_at="2026-12-21T10:00:00", expires="2026-12-23",
            anchor={"date": "2026-12-18", "close": 60.0})
    checked = {pa.alert_key(a): "2026-12-22"}
    _store(wh, "XYZ", [40.0] * 6 + [44.0, 42.0])                # 23: 44.0; kho chia 1.5 mà chưa ai biết vì sao
    ln, = _run(wh, a, checked=checked)["lines"]
    assert ln["text"].startswith("Chưa so được cảnh báo giá: XYZ") and _final(ln) == []
    events.append(("XYZ", D23, _BONUS))
    assert "ngày 23/12" in _texts(_run(wh, a, checked=checked), 1)[0]


def test_an_expired_alert_only_the_user_can_repair_is_not_kept_waiting(wh):
    _store(wh, "SSI", [25.0, 25.3, 23.9])
    ln, = _run(wh, _al("SSI", "below", 24.5, expires="2026-12-23", created_at="2026-12-21T09:00:00"))["lines"]
    assert ln["group"] == 1 and _final(ln) == ["SSI"]
    assert "hết hạn mà chưa so được" in ln["text"] and "1,000 lần" in ln["text"]


def test_a_last_session_without_a_trade_is_not_waited_for(wh):
    """Mã nghỉ giao dịch đúng ngày hết hạn, sau đó có bar mới: không còn giá nào để chờ."""
    for t in ("VCB", "HPG", "FPT"):
        _store(wh, t, [60.0] * 10, last=D28)
    a = _al("MBS", "below", 20000.0, expires="2026-12-25", created_at="2026-12-22T09:00:00")
    _store(wh, "MBS", [25.0, 25.0], last=D23)
    _store(wh, "MBS", [25.0], last=D28)
    df = pd.DataFrame({"time": pd.to_datetime(["2026-12-22", "2026-12-23", "2026-12-28"]), "open": 25.0, "high": 25.0,
                       "low": 25.0, "close": 25.0, "volume": 1e6})
    df.to_parquet(wh / "prices" / "ticker=MBS" / "year=2026" / "prices.parquet", index=False)
    ln, = _run(wh, a, session=D28)["lines"]
    assert ln["group"] == 4 and _final(ln) == ["MBS"]


def test_pending_tickers_cover_what_is_still_owed_an_answer(wh):
    """Mã vừa hết hạn mà chưa so xong, và mã Live vừa bắn: cả hai còn cần biết ngày quyền."""
    today = date.today()
    ago = [str(today - timedelta(days=n)) for n in range(30)]
    for t in ("OWED", "DONE", "GONE", "LIVE", "TET", "OLD"):
        _store(wh, t, [40.0])
    pa.save(_file(wh), [_al("OWED", "below", 1.0, expires=ago[5]),
                        _al("DONE", "below", 1.0, expires=ago[5], expired=True),
                        _al("GONE", "below", 1.0, expires=ago[20]),
                        _al("LIVE", "below", 1.0, expires=ago[0], fired=True, fired_at=f"{ago[3]}T09:15:00"),
                        _al("TET", "below", 1.0, expires=ago[0], fired=True, fired_at=f"{ago[11]}T09:15:00"),
                        _al("OLD", "below", 1.0, expires=ago[0], fired=True, fired_at=f"{ago[20]}T09:15:00")])
    assert pa.pending_tickers(wh) == ["LIVE", "OWED", "TET"]


# 14. Câu yên ổn: mọi cảnh báo đang chờ phải so được với CHÍNH phiên này.

def test_every_pending_alert_not_compared_with_this_session_is_listed(wh, holdings):
    _store(wh, "ONE", [25.0] * 5, last=D23)
    _store(wh, "TWO", [25.0] * 5, last=D22)
    _store(wh, "NEW", [20.0] * 30)
    _store(wh, "SSI", [25.0] * 5)
    _store(wh, "GMD", [25.0] * 5)
    holdings.answers["GMD"] = {"review": True, "note": "xem lại"}
    made = {"created_at": "2026-12-01T09:00:00"}
    alerts = [_al("ONE", "below", 10000.0, **made), _al("TWO", "below", 10000.0, **made),
              _al("NEW", "ma50_below", **made), _al("SSI", "below", 10000.0, **made),
              _al("GMD", "above", 90000.0, **made)]
    res = _run(wh, *alerts)
    assert res["unchecked"] == ["ONE", "TWO", "NEW", "GMD"] and res["compared"] == 1
    again = _run(wh, *alerts, checked=res["checked"])
    assert again["unchecked"] == ["ONE", "TWO", "NEW", "GMD"]    # câu "chưa đủ 51 phiên" thôi nói, sự thật vẫn vậy


# 15. Mức gõ trước 9 giờ ĐÚNG ngày không hưởng quyền.

@pytest.mark.parametrize("condition, target", [("below", 70000.0), ("above", 82000.0)])
def test_a_level_typed_before_the_open_of_an_ex_day_is_asked_about(wh, real_holdings, events, condition, target):
    """GMD 78,000, thưởng 100:50 ngày 24/12, gõ lúc 08:30: bảng giá khi đó còn là giá hôm trước."""
    events.append(("GMD", D24, "Thưởng cổ phiếu, tỷ lệ 100:50"))
    _store(wh, "GMD", [52.0] * 10 + [55.0])
    a = _al("GMD", condition, target, created_at="2026-12-24T08:30:00")
    res = _run(wh, a)
    assert not _fired(res) and res["compared"] == 0 and res["checked"] == {}
    line, = _texts(res, 1)
    assert "GMD (đặt trước giờ mở cửa đúng ngày không hưởng quyền" in line and "đặt lại cảnh báo" in line
    later = {**a, "created_at": "2026-12-24T09:05:00", "target": 56000.0 if condition == "below" else 54000.0}
    assert len(_fired(_run(wh, later))) == 1                     # đã mở cửa: đang nhìn giá sau quyền


def test_live_leaves_a_level_typed_before_the_open_of_an_ex_day_to_the_evening(events):
    today, far = date.today(), str(date.today() + timedelta(days=30))
    events.append(("GMD", today, _BONUS))
    early = _al("GMD", "below", 70000.0, created_at=f"{today}T08:30:00", expires=far)
    assert not pa.live_checkable(early)
    assert pa.live_checkable({**early, "created_at": f"{today}T09:01:00"})
    assert pa.live_checkable({**early, "condition": "volume_above"})


def test_form_does_not_take_a_level_before_the_open_of_an_ex_day(alert_env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pa, "typed_before_ex_day_opens", lambda a: a["ticker"] == "SSI")
    st = _sidebar(alert_env, "alert_create", **_FORM)
    assert alert_env["load_alerts"]() == [] and "không hưởng quyền" in st.warning.call_args.args[0]


# 16. So bù một phiên mà kho đã trừ cổ tức nhỏ của ngày sau đó.

_CASH_300 = "Trả cổ tức bằng tiền mặt, 300 đồng/CP"


@pytest.mark.parametrize("condition, target, closes, said", [
    ("above", 30000.0, [29.0, 29.0, 29.8, 29.5], "chưa rõ"),     # chốt 30,100 đã chạm, kho nay ghi 29,800
    ("below", 29900.0, [31.0, 31.0, 29.8, 30.1], "chưa rõ"),     # chốt 30,100 chưa chạm
    ("above", 29500.0, [29.0, 29.0, 29.8, 29.2], "chạm"),        # đằng nào cũng tới mức
    ("above", 30100.0, [29.0, 29.0, 29.79, 29.7], "chưa rõ"),    # chốt đúng mức, kho làm tròn mất 10 đ
    ("above", 30500.0, [29.0, 29.0, 29.8, 29.7], "")])           # đằng nào cũng chưa tới
def test_a_caught_up_close_may_already_be_reduced_by_a_small_dividend(
        wh, real_holdings, events, condition, target, closes, said):
    """Chốt 30,100 phiên 24/12, tin mất; 25/12 trả cổ tức 300 đ nên updater ghi đè bar 24/12 thành 29,800."""
    events.append(("SSI", D25, _CASH_300))
    _store(wh, "SSI", closes, last=D25)
    a = _al("SSI", condition, target, created_at="2026-12-23T10:00:00",
            anchor={"date": "2026-12-22", "close": closes[0]})
    res = _run(wh, a, session=D25, checked={pa.alert_key(a): "2026-12-23"})
    if said == "chưa rõ":
        line, = _texts(res, 1)
        assert not _fired(res)
        assert line.startswith(f"Chưa so được cảnh báo giá: SSI (phiên 24/12 đóng cửa {closes[2]:.2f} hay 30.10")
    else:
        assert len(_fired(res)) == (said == "chạm")
        assert bool(res["lines"]) is (said == "chạm")


# 17. Mức quy đổi đo từ kho lệch vài đồng vì làm tròn.

@pytest.mark.parametrize("condition, adjusted", [("above", 30.01), ("below", 29.99)])
def test_a_close_exactly_at_the_restated_level_is_a_touch(wh, real_holdings, events, condition, adjusted):
    """45,000 trước thưởng 2:1 là đúng 30,000. Kho làm tròn giá neo 45.0 ⇒ 30.01 thì đo ra 30,010."""
    events.append(("GMD", D23, _BONUS))
    _store(wh, "GMD", [adjusted, 30.5 if condition == "below" else 29.5, 30.0], last=D24)
    a = _al("GMD", condition, 45000.0, created_at="2026-12-22T17:00:00", anchor={"date": "2026-12-22", "close": 45.0})
    text, = _texts(_run(wh, a, checked={pa.alert_key(a): "2026-12-23"}), 1)
    assert "đóng cửa 30.00" in text and "tới mức báo 30.00" in text


# 18. Live bắn nhầm đúng ngày thưởng mà sổ chưa biết.

def test_a_live_hit_on_an_unknown_bonus_day_is_doubted_then_corrected(wh, events, real_holdings):
    a = _false_live()                                            # below 70,000 bắn ở 52,000 sáng 24/12
    pa.save(_file(wh), [a])
    _store(wh, "GMD", [52.0] * 18)                               # kho đã chia, sổ chưa có thưởng 2:1
    first = pa.gather(wh, SESSION, {pa.alert_key(a): "2026-12-23"})
    line, = _texts(first, 1)
    assert line.startswith("Đã chạm trong phiên: GMD <= 70.00 lúc 09:15 (") and "70.00 hay 46.667" in line
    _store(wh, "GMD", [52.0] * 19, last=D25)
    second = pa.gather(wh, D25, json.loads(json.dumps(first["checked"])))
    assert second["lines"] == []                                 # chưa biết gì thêm thì không nhắc lại
    events.append(("GMD", D24, _BONUS))
    _store(wh, "GMD", [52.0] * 20, last=D28)
    third = pa.gather(wh, D28, json.loads(json.dumps(second["checked"])))
    assert "báo nhầm" in _texts(third, 1)[0] and "46.667" in _texts(third, 1)[0]
    pa.save_printed(wh, third["lines"])
    assert pa.load(_file(wh))[0]["fired"] is False
    d29 = date(2026, 12, 29)
    _store(wh, "GMD", [52.0] * 20 + [46.0], last=d29)
    fourth = pa.gather(wh, d29, json.loads(json.dumps(third["checked"])))
    assert "GMD đóng cửa 46.00" in _texts(fourth, 1)[0] and len(_fired(fourth)) == 1


def test_a_real_touch_before_the_bonus_was_known_is_told_once_it_is(wh, events, real_holdings):
    """Chạm thật 25/12 nằm giữa lần Live bắn nhầm 24/12 và tối sổ mới biết ngày thưởng."""
    a = _false_live()
    _store(wh, "GMD", [52.0] * 18)
    checked = _run(wh, a, checked={pa.alert_key(a): "2026-12-23"})["checked"]
    events.append(("GMD", D24, _BONUS))
    _store(wh, "GMD", [52.0] * 18 + [46.0], last=D25)
    assert "GMD đóng cửa 46.00" in _texts(_run(wh, a, session=D25, checked=checked), 1)[0]


@pytest.mark.parametrize("closes, last, not_final", [
    ([78.0] * 17, D23, ()),                    # tối 24/12 không có bar: mã nằm sổ cách ly hoặc nguồn không trả
    ([78.0] * 17 + [52.0], D24, {"GMD"})])     # có bar mà chưa chắc là giá chốt
def test_a_live_hit_without_a_final_close_is_checked_again(wh, events, real_holdings, closes, last, not_final):
    """Kho chưa có giá chốt của ngày bắn nên không thấy kho đổi cơ sở: báo kèm chữ nghi, tối sau xét lại."""
    a = _false_live()
    pa.save(_file(wh), [a])
    _store(wh, "GMD", closes, last=last)
    first = pa.gather(wh, SESSION, {pa.alert_key(a): "2026-12-23"}, not_final)
    line, = _texts(first, 1)
    assert line == "Đã chạm trong phiên: GMD <= 70.00 lúc 09:15 (chưa có giá chốt để kiểm lại)."
    events.append(("GMD", D24, _BONUS))
    _store(wh, "GMD", [52.0] * 19, last=D25)
    second = pa.gather(wh, D25, json.loads(json.dumps(first["checked"])))
    assert "báo nhầm" in _texts(second, 1)[0] and "46.667" in _texts(second, 1)[0]


def test_a_live_hit_still_in_doubt_once_the_close_arrives_says_what_is_unclear(wh, events, real_holdings):
    """Tối bắn chưa có giá, tối sau kho đã chia mà sổ không bao giờ biết: lúc đó mới nói được hai mức."""
    a = _false_live()
    _store(wh, "GMD", [78.0] * 17, last=D23)
    first = _run(wh, a, checked={pa.alert_key(a): "2026-12-23"})
    _store(wh, "GMD", [52.0] * 19, last=D25)
    second = _run(wh, a, session=D25, checked=json.loads(json.dumps(first["checked"])))
    line, = _texts(second, 1)
    assert line.startswith("Đã chạm trong phiên: GMD <= 70.00 lúc 09:15 ngày 24/12 (")
    assert "70.00 hay 46.667" in line and "đặt lại cảnh báo" in line
    _store(wh, "GMD", [52.0] * 20, last=D28)
    assert _run(wh, a, session=D28, checked=json.loads(json.dumps(second["checked"])))["lines"] == []


@pytest.mark.parametrize("known", [True, False])
def test_a_close_that_comes_after_a_long_holiday_still_settles_the_live_hit(wh, events, real_holdings, known):
    """Bắn phiên cuối trước Tết, tối đó thiếu giá: phiên kế cách 11 ngày."""
    a, back = _false_live(), date(2027, 1, 4)
    _store(wh, "GMD", [78.0] * 17, last=D23)
    first = _run(wh, a, checked={pa.alert_key(a): "2026-12-23"})
    if known:
        events.append(("GMD", D24, _BONUS))
    _store(wh, "GMD", [52.0] * 25, last=back)
    line, = _texts(_run(wh, a, session=back, checked=first["checked"]), 1)
    assert ("báo nhầm" if known else "70.00 hay 46.667") in line


def test_a_later_close_settles_a_live_hit_whose_own_day_has_no_bar(wh, events, real_holdings):
    a = _al("SSI", "below", 24500.0, created_at="2026-12-22T10:00:00", fired=True, fired_at="2026-12-24T10:15:00",
            fired_price=24400.0, anchor={"date": "2026-12-22", "close": 25.0})
    _store(wh, "SSI", [25.0] * 5, last=D23)
    first = _run(wh, a, checked={pa.alert_key(a): "2026-12-23"})
    df = pd.DataFrame({"time": pd.to_datetime(["2026-12-22", "2026-12-23", "2026-12-25"]), "open": 25.0, "high": 25.0,
                       "low": 25.0, "close": 25.0, "volume": 1e6})
    df.to_parquet(wh / "prices" / "ticker=SSI" / "year=2026" / "prices.parquet", index=False)
    second = _run(wh, a, session=D25, checked=first["checked"])
    assert second["lines"] == [] and second["checked"] == {pa.alert_key(a): "2026-12-25"}


def test_a_live_hit_whose_close_never_comes_ends_with_one_line(wh, events, real_holdings):
    a, checked, said = _false_live(), {}, {}
    _store(wh, "GMD", [78.0] * 17, last=D23)
    checked = {pa.alert_key(a): "2026-12-23"}
    for day in pd.bdate_range(D24, periods=20):
        res = _run(wh, a, session=day.date(), checked=checked)
        checked = json.loads(json.dumps(res["checked"]))
        if texts := _texts(res, 1):
            said[day.date()] = texts
    assert list(said) == [D24, date(2027, 1, 8)]
    assert "vẫn chưa có giá chốt để kiểm lại, còn muốn canh thì đặt lại cảnh báo" in said[date(2027, 1, 8)][0]


def test_a_live_hit_confirmed_once_the_close_arrives_is_not_told_twice(wh, real_holdings):
    _store(wh, "SSI", [25.0] * 5, last=D23)
    a = _al("SSI", "below", 24500.0, created_at="2026-12-22T10:00:00", fired=True, fired_at="2026-12-24T10:15:00",
            fired_price=24400.0, anchor={"date": "2026-12-22", "close": 25.0})
    first = _run(wh, a, checked={pa.alert_key(a): "2026-12-23"})
    assert "chưa có giá chốt" in _texts(first, 1)[0]
    _store(wh, "SSI", [25.0] * 5 + [24.3, 24.6], last=D25)
    second = _run(wh, a, session=D25, checked=first["checked"])
    assert second["lines"] == [] and second["checked"] == {pa.alert_key(a): "2026-12-25"}


def test_a_doubtful_live_hit_that_turns_out_right_is_not_told_twice(wh, events, real_holdings):
    a = {**_false_live(), "fired_price": 46000.0}
    _store(wh, "GMD", [52.0] * 18)
    first = _run(wh, a, checked={pa.alert_key(a): "2026-12-23"})
    assert "70.00 hay 46.667" in _texts(first, 1)[0]
    events.append(("GMD", D24, _BONUS))
    _store(wh, "GMD", [52.0] * 19, last=D25)
    assert _run(wh, a, session=D25, checked=first["checked"])["lines"] == []


# 19. Cổ tức tiền mặt lớn, không có neo: hai cách quy đổi ra hai mức.

@pytest.mark.parametrize("close, said", [(47.1, ""), (47.6, "chưa rõ"), (47.7, "chưa rõ"), (48.0, "chạm")])
def test_an_above_level_between_two_readings_of_a_big_dividend_is_not_called_untouched(
        wh, real_holdings, events, close, said):
    """51,000 đặt lúc 40,000, cổ tức 3,000 đ: 48,000 nếu trừ thẳng, 47,175 nếu theo phần trăm."""
    events.append(("SSI", D23, "Trả cổ tức bằng tiền mặt, 3,000 đồng/CP"))
    _store(wh, "SSI", [40.0, 40.0, 37.0, close])
    a = _al("SSI", "above", 51000.0, created_at="2026-12-21T17:00:00")
    res = _run(wh, a, checked={pa.alert_key(a): "2026-12-23"})
    assert len(_fired(res)) == (said == "chạm")
    if said == "chưa rõ":
        line, = _texts(res, 1)
        assert "48.00" in line and "47.175" in line and "đặt lại cảnh báo" in line and res["compared"] == 0
    elif not said:
        assert res["lines"] == [] and res["compared"] == 1


# 20. Tin tối đã báo mà holdings_note.json bị khoá cả tối: dấu bắn 15:00 do chính tin tối ghi.

def test_an_evening_hit_is_not_retold_as_a_live_one(wh):
    _store(wh, "SSI", [25.0, 23.9, 25.0], last=D25)
    a = _al("SSI", "below", 24500.0, fired=True, fired_at="2026-12-24T15:00:00", fired_price=23900.0)
    old = {pa.alert_key(a): "2026-12-23"}
    assert _run(wh, a, session=D25, checked=old)["lines"] == []
    live = {**a, "fired_at": "2026-12-24T14:59:58"}
    assert len(_run(wh, live, session=D25, checked=old)["lines"]) == 1
