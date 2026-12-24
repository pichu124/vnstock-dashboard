"""Hạn quyền mua và người nội bộ đăng ký BÁN qua connector SSI: đọc câu trả lời, khi nào được nói "đã
kiểm", ai có quyền, dòng nào đáng báo. Các dòng mẫu chép từ hai lượt gọi thật 24/12/2026; `collect` luôn là
bản giả, mọi file ở tmp_path."""
from __future__ import annotations

import html
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

import vnstock_futures_foreign as ff
import vnstock_holdings_feed as hf
import vnstock_rollup as vr

NOW = datetime(2026, 12, 24, 18, 30)
DAY = "2026-12-24"
NEXT = datetime(2026, 12, 25, 18, 30)
ISSUE = "mcp__test_SSI__marketdata_list_share_issue"           # tiền tố giả của conftest
ACTIONS = "mcp__test_SSI__marketdata_list_corporate_actions"


# ── Dòng thật ────────────────────────────────────────────────────────────────

def _issue(symbol, code, own, earn, price, exright, issue_date=None, **rest):
    return {"symbol": symbol, "public_date": "01/12/2026", "issue_method_code": code,
            "exercise_ratio_own": own, "exercise_ratio_earn": earn, "issue_price": price,
            "exright_date": exright, "issue_date": issue_date or exright, "value_per_share": 0.0,
            "exercise_rate": 0.0, **rest}


def _right(symbol, own, earn, price, exright, start, end, transfer_end, issue_date=None, **rest):
    return _issue(symbol, 7, own, earn, price, exright, issue_date, **{
        "subscription_period_start": start, "subscription_period_end": end,
        "right_transfer_period_start": start, "right_transfer_period_end": transfer_end,
        "right_code": f"MIR{symbol}261", **rest})


DHC = _issue("DHC", 6, 100.0, 10.0, 0.0, "24/12/2026")
TCI = _right("TCI", 2.0, 1.0, 10000.0, "21/12/2026", "24/12/2026", "17/02/2027", "29/01/2027")
PVC = _right("PVC", 100.0, 97.050953, 10000.0, "18/12/2026", "24/12/2026", "29/01/2027", "25/01/2027")
MSB = _right("MSB", 100.0, 25.0, 10000.0, "08/12/2026", "14/12/2026", "05/01/2027", "29/12/2026")
SCL = _right("SCL", 100.0, 15.4453, 12500.0, "09/11/2026", "17/11/2026", "08/12/2026", "03/12/2026",
             issue_date="21/12/2026")
ISSUES = [DHC, TCI, PVC, MSB, SCL]

REGISTER = "Thông báo đăng ký giao dịch nội bộ/CĐL"
RESULT = "Kết quả giao dịch nội bộ/CĐL"


def _deal(symbol, public, person, position, kind, quantity, start, end, *, title=REGISTER, related="",
          relation="", done=""):
    return {"symbol": symbol, "event_name": "Giao dịch nội bộ", "issue_date": end,
            "event_title": f"{symbol} - {title}", "public_date": public, "exchange": "HOSE",
            "event_list_code": "DDALL", "value": "0", "ratio": "0",
            "event_description":
                f"\r\n- Cá nhân/Tổ chức thực hiện giao dịch: {person}<br />"
                f"\r\n- Tên người nội bộ liên quan:{related and ' ' + related}<br />"
                f"\r\n- Chức vụ hiện tại: {position}<br />"
                f"\r\n- Mối quan hệ:{relation and ' ' + relation}<br />"
                f"\r\n- Loại đăng ký giao dịch: {kind}<br />"
                "\r\n- Số lượng, tỷ lệ CP nắm giữ trước khi thực hiện giao dịch: 550000 CP, tỷ lệ 0.01%<br />"
                f"\r\n- Số lượng CP đăng ký giao dịch: {quantity} CP<br />{done}"
                f"\r\n- Thời gian thực hiện giao dịch: Từ ngày {start} đến ngày {end}</p>"}


SOLD_NONE = "\r\n- Số lượng CP đã giao dịch: 0 CP<br />"
HPG_RESULT = _deal("HPG", "07/12/2026", "Đặng Ngọc Khánh", "Thành viên Hội đồng Quản trị độc lập", "Bán",
                   100000, "04/11/2026", "03/12/2026", title=RESULT, done=SOLD_NONE)
HPG_SELL = _deal("HPG", "30/10/2026", "Đặng Ngọc Khánh", "Thành viên Hội đồng Quản trị độc lập", "Bán",
                 100000, "04/11/2026", "03/12/2026")
HPG_BCTC = {"symbol": "HPG", "event_name": "Kết quả kinh doanh quý", "issue_date": "29/10/2026",
            "event_title": "HPG - BCTC Quý 3/2026", "public_date": "29/10/2026", "exchange": "HOSE",
            "event_list_code": "KQQY", "value": "0", "ratio": "0",
            "event_description": "HPG - BCTC Quý 3/2026"}
HPG_ROWS = [HPG_RESULT, HPG_SELL, HPG_BCTC]
PVS_CEO = "Người đại diện Pháp luật,Thành viên Hội đồng Quản trị,Tổng Giám đốc"
PVS_BUY = _deal("PVS", "18/12/2026", "Trần Hồ Bắc", PVS_CEO, "Mua", 100000, "21/12/2026", "15/01/2027")
# Hai dòng dưới dựng theo đúng khuôn trên: trong mẫu thật không có đăng ký BÁN nào còn hạn.
PVS_SELL = _deal("PVS", "18/12/2026", "Trần Hồ Bắc", PVS_CEO, "Bán", 1000000, "21/12/2026", "15/01/2027")
HPG_SON = _deal("HPG", "22/12/2026", "Trần Vũ Minh", "Chủ tịch Hội đồng Quản trị", "Bán", "50,000,000",
                "28/12/2026", "26/01/2027", related="Trần Đình Long", relation="Con")


class SSI:
    """Connector giả: đọc đúng danh sách lệnh trong prompt rồi trả lời từng lệnh.
    `override(tool, input)` trả None = trả lời bình thường, hoặc dict đè lên exchange / danh sách exchange."""

    def __init__(self, issues=ISSUES, actions=None, *, override=None, silent=False, err=None, info=None):
        self.issues, self.override = issues, override
        self.actions = {"HPG": HPG_ROWS, "PVS": [PVS_BUY], **(actions or {})}
        self.silent, self.err, self.info = silent, err, info or {}
        self.calls: list = []                                  # mỗi phần tử = một lượt claude -p

    def answer(self, tool, inp):
        rows = ({"share_issues": self.issues} if tool == ISSUE
                else {"corporate_actions": self.actions.get(inp["symbol"], [])[:inp["pageSize"]]})
        return {"id": "1", "name": tool, "input": inp, "is_error": False, "text": json.dumps(
            {"status": "ok", "data": rows, "error": None, "meta": {"nextCursor": None}}, ensure_ascii=False)}

    def __call__(self, user, system, allowed):
        plan = [ln.split(" ", 2)[1:] for ln in user.splitlines() if ln[:1].isdigit()]
        plan = [(tool, json.loads(inp)) for tool, inp in plan]
        self.calls.append({"plan": plan, "allowed": allowed, "system": system})
        if self.silent:
            return [], self.err, self.info
        out = []
        for tool, inp in plan:
            e = self.answer(tool, inp)
            o = self.override(tool, inp) if self.override else None
            out += o if isinstance(o, list) else [{**e, **(o or {})}]
        return out, self.err, self.info

    @property
    def symbols(self):
        return [inp["symbol"] for tool, inp in self.calls[-1]["plan"] if tool == ACTIONS]


def _only(tool, match, answer):
    """override cho đúng lệnh `tool` có `match` nằm trong tham số."""
    return lambda t, inp: answer if t == tool and match in inp.values() else None


def _ok(cursor=None, **data):
    return {"text": json.dumps({"status": "ok", "data": data, "error": None, "meta": {"nextCursor": cursor}},
                               ensure_ascii=False)}


def _by_issue_date(*rights):
    """override: như tool thật, chỉ trả dòng có issue_date trong khung 30 ngày; tháng nào cũng có cổ phiếu thưởng."""
    def answer(tool, inp):
        if tool != ISSUE:
            return None
        def day(text):
            return datetime.strptime(text, "%d/%m/%Y")
        to = day(inp["toDate"])
        return _ok(share_issues=[{**DHC, "issue_date": inp["toDate"]}, *(
            r for r in rights if to - timedelta(days=30) <= day(r["issue_date"]) <= to)])
    return answer


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv(hf.ENV_SWITCH, "1")
    monkeypatch.delenv(hf.ENV_SSI, raising=False)
    monkeypatch.setattr(vr, "READ_BACKOFF", 0)


@pytest.fixture()
def clock(monkeypatch):
    """`main()` tự lấy giờ hệ thống; quyền mua mẫu hết hạn 05/01/2027 nên giờ phải đứng yên."""
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW
    monkeypatch.setattr(hf, "datetime", Fixed)


def _lot(ticker, buy="2026-10-02", qty=1000):
    return {"ticker": ticker, "quantity": qty, "buy_price": 20000.0, "buy_date": buy}


def _held(wh, *tickers):
    (wh / "_meta").mkdir(exist_ok=True)
    (wh / "_meta" / "portfolio.json").write_text(json.dumps([_lot(t) for t in tickers]), encoding="utf-8")
    return [_lot(t) for t in tickers]


def _sale(ticker, buy, sell, qty):
    return {"ticker": ticker, "quantity": qty, "buy_date": buy, "sell_date": sell, "price": 1.0}


def _sold(wh, *sales):
    (wh / "_meta" / "sales_history.json").write_text(json.dumps({"schema": 1, "sales": sales}), encoding="utf-8")
    return list(sales)


def _file(wh):
    return wh / "_meta" / "holdings_feed.json"


def _state(wh):
    return json.loads(_file(wh).read_text(encoding="utf-8"))


def _edit(wh, **changes):
    _file(wh).write_text(json.dumps({**_state(wh), **changes}), encoding="utf-8")


@pytest.fixture()
def wh(tmp_path):
    """Kho đã probe đạt, đang giữ MSB và PVS."""
    _held(tmp_path, "MSB", "PVS")
    ok, text = hf.probe(tmp_path, NOW, collect=SSI())
    assert ok, text
    return tmp_path


# ── Lượt gọi ─────────────────────────────────────────────────────────────────

def test_one_turn_with_exactly_the_planned_calls(wh):
    _edit(wh, rights_ok="2026-12-23")                                  # đêm thường, không phải lần đầu
    ssi = SSI()
    hf.refresh(wh, NOW, collect=ssi)
    assert len(ssi.calls) == 1
    assert ssi.calls[0]["allowed"] == sorted([ISSUE, ACTIONS])
    assert ssi.calls[0]["plan"] == [
        (ISSUE, {"range": "1m", "dateType": "IssueDate", "toDate": "24/12/2026"}),
        (ISSUE, {"range": "1m", "dateType": "IssueDate", "toDate": "24/11/2026"}),
        (ACTIONS, {"symbol": "MSB", "range": "3m", "pageSize": 20}),
        (ACTIONS, {"symbol": "PVS", "range": "3m", "pageSize": 20}),
        (ACTIONS, {"symbol": "HPG", "range": "3m", "pageSize": 20})]


def test_call_budget_and_two_tools_reach_the_cli(wh, monkeypatch):
    seen = {}

    def fake(user, **kw):
        seen.update(kw)
        return SSI()(user, kw["system"], kw["allowed_tools"])
    monkeypatch.setattr(hf.cc, "complete_mcp", fake)
    assert hf.refresh(wh, NOW)["status"] == "ok"
    assert (seen["max_turns"], seen["timeout_s"]) == (16, 420)
    assert sorted(seen["allowed_tools"]) == sorted([ISSUE, ACTIONS])
    assert not set('|<>%"\n') & set(seen["system"])                    # shim .cmd trên Windows


def test_held_control_is_not_asked_twice(wh):
    _held(wh, "PVS", "HPG", "PVS")
    ssi = SSI()
    hf.refresh(wh, NOW, collect=ssi)
    assert sorted(ssi.symbols) == ["HPG", "PVS"]


def test_at_most_ten_tickers_and_the_rest_is_listed(wh):
    names = [f"A{i:02d}" for i in range(11)]
    lots = _held(wh, *names, "HPG")
    ssi = SSI()
    st = hf.refresh(wh, NOW, collect=ssi)
    assert sorted(ssi.symbols) == sorted(["HPG", *names[:9]])
    assert st["skipped"] == ["A09", "A10"] and _state(wh)["skipped"] == ["A09", "A10"]
    v = hf.view(wh, lots, [], DAY)
    assert v["skipped"] == ["A09", "A10"] and v["error"] is None      # trần 10 mã không phải là lỗi nguồn


# ── Quyền mua ────────────────────────────────────────────────────────────────

def test_only_paid_rights_are_kept_with_iso_dates(wh):
    st = hf.refresh(wh, NOW, collect=SSI())
    assert st["status"] == "ok" and st["error"] is None and st["rights_ok"] == DAY
    rows = {r["symbol"]: r for r in _state(wh)["rights"]}
    assert set(rows) == {"TCI", "PVC", "MSB"}                          # DHC là cổ phiếu thưởng, SCL đã quá hạn
    assert rows["MSB"] == {
        "symbol": "MSB", "ratio_own": 100.0, "ratio_earn": 25.0, "price": 10000.0, "exright": "2026-12-08",
        "sub_start": "2026-12-14", "sub_end": "2027-01-05", "transfer_end": "2026-12-29",
        "right_code": "MIRMSB261"}


@pytest.mark.parametrize("change", [
    {"issue_price": 0.0}, {"issue_price": None}, {"issue_method_code": 3},
    {"subscription_period_end": None}, {"subscription_period_end": ""}])
def test_rows_that_are_not_a_right_to_buy_are_ignored(wh, change):
    st = hf.refresh(wh, NOW, collect=SSI([TCI, {**MSB, **change}]))
    assert [r["symbol"] for r in st["rights"]] == ["TCI"] and st["rights_ok"] == DAY


def test_book_survives_the_source_window_and_drops_seven_days_after_the_deadline(wh):
    lots = _held(wh, "MSB")
    hf.refresh(wh, NOW, collect=SSI([MSB]))
    for day, stored, shown in ((date(2027, 1, 5), True, True), (date(2027, 1, 6), True, False),
                               (date(2027, 1, 12), True, False), (date(2027, 1, 13), False, False)):
        st = hf.refresh(wh, datetime(day.year, day.month, day.day, 18, 30), collect=SSI([DHC]))
        assert bool(st["rights"]) is stored, day
        assert bool(hf.view(wh, lots, [], day)["rights"]) is shown, day


@pytest.mark.parametrize("first,then", [
    ({"right_code": None}, {}),                                        # mã quyền có sau
    ({}, {"right_code": None}),                                        # nguồn bỏ mất mã quyền
    ({}, {"exright_date": "15/12/2026", "issue_date": "15/12/2026"}),  # lùi ngày GDKHQ
])
def test_a_changed_right_replaces_the_stored_one(wh, first, then):
    hf.refresh(wh, NOW, collect=SSI([{**MSB, **first}]))
    st = hf.refresh(wh, NEXT, collect=SSI([{**MSB, **then, "subscription_period_end": "12/01/2027"}]))
    assert [r["sub_end"] for r in st["rights"]] == ["2027-01-12"]


def test_two_rights_on_the_same_date_are_both_kept(wh):
    two = [MSB, {**MSB, "right_code": "MIRMSB262", "issue_price": 12000.0}]
    for now in (NOW, NEXT):
        st = hf.refresh(wh, now, collect=SSI(two))
        assert [r["price"] for r in st["rights"]] == [10000.0, 12000.0]


@pytest.mark.parametrize("to_date", ["24/12/2026", "24/11/2026"])
@pytest.mark.parametrize("answer,words", [
    ({"text": json.dumps({"status": "ok", "data": {"share_issues": []}, "error": None})}, "không có dòng nào"),
    ({"text": "Error: Needs authentication", "is_error": True}, "Needs authentication"),
    ({"text": '{"status":"error","error":{"code":"SSI_500","message":"timeout"}}'}, "SSI_500"),
    ({"text": json.dumps({"status": "ok", "data": {"share_issues": [DHC]}, "error": {"code": "SSI_504"}})},
     "SSI báo lỗi: SSI_504"),
    ({"text": '{"status":"ok","data":{"share_issues":[{"symbol":"MS'}, "không đọc được"),
    ({"text": '{"status":"ok","data":null,"error":null}'}, "không đọc được"),
    ({"text": None, "is_error": None}, "không gọi"),
    ([], "không gọi"),
])
def test_either_broken_or_empty_share_issue_call_leaves_rights_unchecked(wh, to_date, answer, words):
    hf.refresh(wh, NOW, collect=SSI())
    before = _state(wh)["rights"]
    st = hf.refresh(wh, NEXT, collect=SSI(override=_only(
        ISSUE, to_date.replace("24/", "25/"), answer)))
    assert st["status"] == "partial" and words in st["error"]
    assert st["rights_ok"] == DAY and st["rights"] == before
    assert st["insider_ok"] == {"MSB": "2026-12-25", "PVS": "2026-12-25"}
    v = hf.view(wh, [_lot("MSB")], [], "2026-12-25")
    assert "hạn quyền mua" in v["error"] and words in v["error"] and "MSB" not in v["error"]
    assert [r["symbol"] for r in v["rights"]] == ["MSB"]               # dữ liệu cũ vẫn hiện


@pytest.mark.parametrize("change", [
    {"exright_date": None}, {"subscription_period_end": "sớm 2027"}, {"right_transfer_period_end": "29-12-2026"},
    {"exercise_ratio_earn": None}])
def test_unreadable_right_matters_only_for_a_held_ticker(wh, change):
    st = hf.refresh(wh, NOW, collect=SSI([TCI, {**MSB, **change}]))
    assert st["rights_ok"] is None and "MSB" in st["error"]
    _held(wh, "PVS")
    st = hf.refresh(wh, NOW, collect=SSI([TCI, {**MSB, **change}]))
    assert st["rights_ok"] == DAY and st["error"] is None


def _renamed(rows, field):
    return [{(f"{k}_new" if k == field else k): v for k, v in r.items()} for r in rows]


@pytest.mark.parametrize("rows,word", [
    (_renamed(ISSUES, "issue_method_code"), "issue_method_code"),
    (_renamed(ISSUES, "symbol"), "symbol"),
    (_renamed(ISSUES, "subscription_period_end"), "subscription_period_end"),
    (_renamed(ISSUES, "issue_price"), "issue_price"),
    ([{**r, "issue_price": f"{r['issue_price']:,.0f}"} for r in ISSUES], "10,000"),
    ([{**r, "issue_method_code": "khác"} for r in ISSUES], "issue_method_code"),
])
def test_a_renamed_or_reformatted_field_is_not_a_night_without_rights(wh, rows, word):
    st = hf.refresh(wh, NOW, collect=SSI(rows))
    assert st["rights_ok"] is None and st["status"] == "partial" and word in st["error"]


@pytest.mark.parametrize("ratio", [(None, None), (0.0, 0.0)])
def test_esop_or_private_placement_of_a_held_ticker_is_not_a_broken_right(wh, ratio):
    """Mã phương thức 7 là "còn lại", không riêng quyền mua."""
    esop = _issue("MSB", 7, *ratio, 10000.0, None, "10/12/2026", subscription_period_start="10/12/2026",
                  subscription_period_end="30/12/2026")
    st = hf.refresh(wh, NOW, collect=SSI([TCI, esop]))
    assert st["rights_ok"] == DAY and st["error"] is None and [r["symbol"] for r in st["rights"]] == ["TCI"]


@pytest.mark.parametrize("change", [{"exercise_ratio_own": None, "exercise_ratio_earn": None}, {"right_code": None}])
def test_a_row_with_any_trace_of_a_right_is_still_reported(wh, change):
    row = {**MSB, "exright_date": None, "right_transfer_period_start": None, "right_transfer_period_end": None}
    st = hf.refresh(wh, NOW, collect=SSI([TCI, {**row, **change}]))
    assert st["rights_ok"] is None and "MSB" in st["error"]


def test_a_right_open_for_more_than_sixty_days_is_still_followed(wh):
    """Ngày không hưởng quyền 21/12 rơi khỏi hai khung 30 ngày trong lúc hạn đăng ký còn được dời."""
    lots, seen = _held(wh, "TCI"), []
    for day, sub_end in ((date(2026, 12, 24), "17/02/2027"), (date(2027, 2, 10), "17/03/2027"),
                         (date(2027, 3, 10), "31/03/2027"), (date(2027, 3, 18), "31/03/2027")):
        st = hf.refresh(wh, datetime(day.year, day.month, day.day, 18, 30), collect=SSI(
            override=_by_issue_date({**TCI, "subscription_period_end": sub_end})))
        v = hf.view(wh, lots, [], day)
        assert st["status"] == "ok" and v["error"] is None
        seen += [r["sub_end"] for r in v["rights"]]
    assert seen == ["2027-02-17", "2027-03-17", "2027-03-31", "2027-03-31"]


@pytest.mark.parametrize("last_ok", [None, "2026-12-20"])              # lần đầu, hoặc máy nghỉ hơn 60 ngày
def test_first_run_or_a_long_gap_looks_one_window_further_back(wh, last_ok):
    lots = _held(wh, "TCI")
    _edit(wh, rights_ok=last_ok)
    hf.refresh(wh, datetime(2027, 2, 22, 18, 30), collect=SSI(
        override=_by_issue_date({**TCI, "subscription_period_end": "17/03/2027"})))
    assert [r["sub_end"] for r in hf.view(wh, lots, [], "2027-02-22")["rights"]] == ["2027-03-17"]


def test_the_extra_window_is_only_for_a_right_the_user_has(wh):
    hf.refresh(wh, NOW, collect=SSI([{**TCI, "subscription_period_end": "31/03/2027"}]))
    _edit(wh, rights_ok="2027-02-23")
    ssi = SSI()
    hf.refresh(wh, datetime(2027, 2, 24, 18, 30), collect=ssi)         # giữ MSB, PVS; TCI đã 65 ngày
    assert [i["toDate"] for t, i in ssi.calls[0]["plan"] if t == ISSUE] == ["24/02/2027", "25/01/2027"]


def test_right_without_a_transfer_window_is_kept(wh):
    st = hf.refresh(wh, NOW, collect=SSI([{**MSB, "right_transfer_period_end": None}]))
    assert st["rights"][0]["transfer_end"] is None and st["rights_ok"] == DAY


# ── Người nội bộ đăng ký bán ─────────────────────────────────────────────────

def test_only_open_sale_registrations_are_stored(wh):
    lots = _held(wh, "HPG", "PVS")
    result = _deal("PVS", "24/12/2026", "Trần Hồ Bắc", PVS_CEO, "Bán", 5, "21/12/2026", "15/01/2027", title=RESULT)
    st = hf.refresh(wh, NOW, collect=SSI(actions={"HPG": [HPG_SON, *HPG_ROWS], "PVS": [result, PVS_BUY]}))
    assert st["insiders"] == [{
        "symbol": "HPG", "person": "Trần Vũ Minh", "related": "Trần Đình Long", "relation": "Con",
        "position": "Chủ tịch HĐQT", "quantity": 50000000, "from": "2026-12-28", "to": "2027-01-26",
        "public_date": "2026-12-22", "key": "HPG|Trần Vũ Minh|2026-12-28|2027-01-26|50000000"}]
    assert hf.view(wh, lots, [], DAY)["insiders"] == st["insiders"]
    assert hf.view(wh, [_lot("PVS")], [], DAY)["insiders"] == []       # không giữ HPG
    assert hf.view(wh, lots, [], "2027-01-26")["insiders"] and not hf.view(wh, lots, [], "2027-01-27")["insiders"]


def test_registration_counts_until_its_last_day(wh):
    lots = _held(wh, "HPG")
    for day, n in ((date(2026, 12, 3), 1), (date(2026, 12, 4), 0)):
        published = [r for r in HPG_ROWS if ff._iso(r["public_date"]) <= day.isoformat()]    # kết quả ra 07/12
        st = hf.refresh(wh, datetime(day.year, day.month, day.day, 18, 30), collect=SSI(actions={"HPG": published}))
        assert len(st["insiders"]) == n
        assert len(hf.view(wh, lots, [], day)["insiders"]) == n


@pytest.mark.parametrize("escape", [
    lambda s: s.encode("ascii", "xmlcharrefreplace").decode(),
    html.escape,
    lambda s: html.escape(s.encode("ascii", "xmlcharrefreplace").decode()),
])
def test_escaped_text_reads_the_same(wh, escape):
    row = {**PVS_SELL, "event_title": escape(PVS_SELL["event_title"]),
           "event_description": escape(PVS_SELL["event_description"])}
    plain = hf.refresh(wh, NOW, collect=SSI(actions={"PVS": [PVS_SELL]}))["insiders"]
    _edit(wh, insiders=[])
    assert hf.refresh(wh, NOW, force=True, collect=SSI(actions={"PVS": [row]}))["insiders"] == plain
    assert plain[0]["position"] == "Người đại diện Pháp luật, Thành viên HĐQT, Tổng Giám đốc"


@pytest.mark.parametrize("old,new", [
    ("Số lượng CP đăng ký giao dịch: 1000000 CP", "Số lượng CP đăng ký giao dịch: chưa rõ"),
    ("Loại đăng ký giao dịch: Bán", "Loại đăng ký giao dịch:"),
    ("đến ngày 15/01/2027", "đến khi xong"),
    ("Trần Hồ Bắc", ""),
])
def test_unreadable_registration_is_not_silently_dropped(wh, old, new):
    row = {**PVS_SELL, "event_description": PVS_SELL["event_description"].replace(old, new)}
    assert row != PVS_SELL
    st = hf.refresh(wh, NOW, collect=SSI(actions={"PVS": [row]}))
    assert st["status"] == "partial" and st["insider_ok"] == {"MSB": DAY} and "PVS" in st["error"]


@pytest.mark.parametrize("text", ["1,000,000 CP", "1.000.000 CP", "1 000 000 CP", "1000000.0 CP", "1000000"])
def test_quantity_formats(wh, text):
    row = {**PVS_SELL, "event_description": PVS_SELL["event_description"].replace("1000000 CP", text)}
    st = hf.refresh(wh, NOW, collect=SSI(actions={"PVS": [row]}))
    assert [i["quantity"] for i in st["insiders"]] == [1_000_000]


def test_failed_ticker_keeps_its_old_rows_and_others_move_on(wh):
    lots = _held(wh, "MSB", "PVS")
    hf.refresh(wh, NOW, collect=SSI(actions={"PVS": [PVS_SELL]}))
    st = hf.refresh(wh, NEXT, collect=SSI(override=_only(
        ACTIONS, "PVS", {"text": "Error: upstream", "is_error": True})))
    assert st["insider_ok"] == {"MSB": "2026-12-25", "PVS": DAY} and st["rights_ok"] == "2026-12-25"
    v = hf.view(wh, lots, [], "2026-12-25")
    assert [i["symbol"] for i in v["insiders"]] == ["PVS"]
    assert "PVS" in v["error"] and "upstream" in v["error"] and "MSB" not in v["error"]


def test_only_one_answered_call_out_of_five_is_not_a_healthy_night(wh):
    """complete_mcp không báo lỗi khi có một lượt gọi thành công."""
    st = hf.refresh(wh, NOW, collect=SSI(override=lambda t, i: None if i.get("symbol") == "HPG" else []))
    assert st["status"] == "error"
    assert st["rights_ok"] is None and st["insider_ok"] == {}


@pytest.mark.parametrize("answer", [
    {"text": json.dumps({"status": "ok", "data": {"corporate_actions": []}, "error": None})},
    {"text": "Error: x", "is_error": True},
    [],
])
def test_control_without_rows_means_no_ticker_was_checked(wh, answer):
    st = hf.refresh(wh, NOW, collect=SSI(override=_only(ACTIONS, "HPG", answer)))
    assert st["insider_ok"] == {} and st["rights_ok"] == DAY and st["status"] == "partial"
    assert "HPG" in st["error"]


def test_quiet_ticker_is_checked_when_the_control_has_rows(wh):
    assert hf.refresh(wh, NOW, collect=SSI())["insider_ok"] == {"MSB": DAY, "PVS": DAY}


@pytest.mark.parametrize("extra", [{"eventCode": "DDALL"}, {"range": "6m"}, {"pageSize": 10},
                                   {"toDate": "24/10/2026"}])
def test_a_call_with_other_parameters_does_not_count(wh, extra):
    """Lọc eventCode có thể trả rỗng mà vẫn "ok" (đo 24/12)."""
    st = hf.refresh(wh, NOW, collect=SSI(override=lambda t, i: {"input": {**i, **extra}}
                                         if i.get("symbol") == "PVS" else None))
    assert st["insider_ok"] == {"MSB": DAY} and "PVS" in st["error"]


def test_model_retry_after_an_error_uses_the_good_answer(wh):
    ssi = SSI(actions={"PVS": [PVS_SELL]})
    bad = {"id": "0", "name": ACTIONS, "text": "Error: 502", "is_error": True}
    ssi.override = lambda t, i: ([{**bad, "input": i}, ssi.answer(t, {**i, "pageSize": i["pageSize"]})]
                                 if i.get("symbol") == "PVS" else None)
    st = hf.refresh(wh, NOW, collect=ssi)
    assert st["status"] == "ok" and [i["symbol"] for i in st["insiders"]] == ["PVS"]


def test_an_answer_with_rows_beats_an_empty_one_for_the_same_call(wh):
    empty = {"corporate_actions": []}
    ssi = SSI(actions={"PVS": [PVS_SELL]})
    ssi.override = lambda t, i: ([{**ssi.answer(t, i), **_ok(**empty)}, ssi.answer(t, i)]
                                 if i.get("symbol") == "PVS" else None)
    st = hf.refresh(wh, NOW, collect=ssi)
    assert st["status"] == "ok" and [i["symbol"] for i in st["insiders"]] == ["PVS"]


def test_empty_answer_contradicted_by_a_stored_registration_is_not_believed(wh):
    """Đăng ký công bố 18/12 phải nằm trong 3 tháng gần nhất, nên trả rỗng là nguồn hỏng."""
    hf.refresh(wh, NOW, collect=SSI(actions={"PVS": [PVS_SELL]}))
    st = hf.refresh(wh, NEXT, collect=SSI(actions={"PVS": []}))
    assert st["insider_ok"] == {"MSB": "2026-12-25", "PVS": DAY} and len(st["insiders"]) == 1
    assert "PVS" in hf.view(wh, [_lot("PVS")], [], "2026-12-25")["error"]


@pytest.mark.parametrize("match,data", [
    (ISSUE, {"share_issues": [DHC, MSB]}), (ACTIONS, {"corporate_actions": [PVS_SELL]})])
def test_an_answer_marked_incomplete_keeps_its_rows_but_is_not_a_full_check(wh, match, data):
    st = hf.refresh(wh, NOW, collect=SSI(override=lambda t, i: (
        _ok("abc", **data) if t == match and i.get("symbol", "PVS") == "PVS" else None)))
    assert st["status"] == "partial" and "một phần" in st["error"]
    if match == ISSUE:
        assert st["rights_ok"] is None and [r["symbol"] for r in st["rights"]] == ["MSB"]
    else:
        assert st["insider_ok"] == {"MSB": DAY} and [i["symbol"] for i in st["insiders"]] == ["PVS"]


def test_cursor_on_a_full_page_is_left_to_the_reach_back_rule(wh):
    rows = [{**HPG_BCTC, "symbol": "PVS", "public_date": "01/10/2026"}] * 20
    st = hf.refresh(wh, NOW, collect=SSI(override=_only(ACTIONS, "PVS", _ok("p2", corporate_actions=rows))))
    assert st["insider_ok"]["PVS"] == DAY


@pytest.mark.parametrize("body", [{"data": [{"symbol": "MSB"}]}, {"data": "x"},
                                  {"data": {"corporate_actions": []}, "meta": ["x"]}])
def test_one_answer_of_an_odd_shape_does_not_lose_the_others(wh, body):
    odd = SSI(override=_only(ACTIONS, "MSB", {"text": json.dumps({"status": "ok", **body})}))
    st = hf.refresh(wh, NOW, collect=odd)
    assert st["rights_ok"] == DAY and st["insider_ok"].get("PVS") == DAY
    assert ("MSB" in (st["error"] or "")) is ("meta" not in body)
    ok, text = hf.probe(wh, NOW, collect=SSI(override=_only(ACTIONS, "HPG", {"text": json.dumps(
        {"status": "ok", **body})})))
    assert ok is False and "Chưa đạt" in text


@pytest.mark.parametrize("field", ["event_title", "public_date", "event_list_code"])
def test_a_field_missing_from_every_control_row_stops_all_tickers(wh, field):
    st = hf.refresh(wh, NOW, collect=SSI(actions={"HPG": _renamed(HPG_ROWS, field), "PVS": []}))
    assert st["insider_ok"] == {} and st["rights_ok"] == DAY and field in st["error"]


@pytest.mark.parametrize("title", ["PVS - Insider trading registration", None])
def test_insider_row_with_an_unknown_title_is_not_silently_dropped(wh, title):
    st = hf.refresh(wh, NOW, collect=SSI(actions={"PVS": [{**PVS_SELL, "event_title": title}]}))
    assert st["insider_ok"] == {"MSB": DAY} and "PVS" in st["error"]


@pytest.mark.parametrize("public,start,end,quantity,ok", [
    ("06/10/2026", "09/10/2026", "07/11/2026", 0, True),               # đã xong từ 07/11
    ("06/10/2026", "09/10/2026", "07/11/2026", "", True),
    ("06/10/2026", "chưa rõ", "chưa rõ", 100, True),                   # công bố quá 60 ngày
    ("26/11/2026", "30/11/2026", "23/12/2026", 0, True),
    ("26/11/2026", "30/11/2026", "24/12/2026", 0, False),              # còn hiệu lực đúng phiên này
    ("26/11/2026", "30/11/2026", "chưa rõ", 100, False),
])
def test_unreadable_registration_matters_only_while_it_can_be_open(wh, public, start, end, quantity, ok):
    row = _deal("PVS", public, "Nguyễn A", "Kế toán trưởng", "Bán", quantity, start, end)
    st = hf.refresh(wh, NOW, collect=SSI(actions={"PVS": [PVS_BUY, row]}))
    assert st["insider_ok"].get("PVS") == (DAY if ok else None)
    assert ("PVS" in (st["error"] or "")) is not ok


HPG_SISTER = _deal("HPG", "06/10/2026", "Doãn Thị Bích Ngọc", "Phó Chủ tịch Hội đồng Quản trị", "Bán", 350000,
                   "09/10/2026", "07/11/2026", related="Doãn Gia Cường", relation="Chị")
HPG_SISTER_DONE = _deal("HPG", "15/10/2026", "Doãn Thị Bích Ngọc", "Phó Chủ tịch Hội đồng Quản trị", "Bán", 350000,
                        "09/10/2026", "14/10/2026", title=RESULT, related="Doãn Gia Cường", relation="Chị",
                        done="\r\n- Số lượng CP đã giao dịch: -350000 CP<br />")


@pytest.mark.parametrize("second", [[HPG_SISTER_DONE, HPG_SISTER], [HPG_SISTER_DONE]])
def test_a_sale_reported_as_done_is_no_longer_an_open_registration(wh, second):
    _held(wh, "HPG")
    st = hf.refresh(wh, datetime(2026, 10, 14, 18, 30), collect=SSI(actions={"HPG": [HPG_SISTER]}))
    assert len(st["insiders"]) == 1
    st = hf.refresh(wh, datetime(2026, 10, 20, 18, 30), collect=SSI(actions={"HPG": second}))
    assert st["status"] == "ok" and st["insiders"] == []


@pytest.mark.parametrize("change", [
    ("Doãn Thị Bích Ngọc", "Doãn Gia Cường"), ("09/10/2026", "08/10/2026"), ("350000 CP<br", "350001 CP<br"),
    ("dịch: Bán", "dịch: Mua"), ("Từ ngày", "")])
def test_the_result_of_another_deal_closes_nothing(wh, change):
    _held(wh, "HPG")
    done = {**HPG_SISTER_DONE, "event_description": HPG_SISTER_DONE["event_description"].replace(*change)}
    if change[0] == "Từ ngày":                                         # kết quả không đọc được: không phải lỗi
        done["event_description"] = "không có gì"
    st = hf.refresh(wh, datetime(2026, 10, 20, 18, 30), collect=SSI(actions={"HPG": [done, HPG_SISTER]}))
    assert st["status"] == "ok" and [i["person"] for i in st["insiders"]] == ["Doãn Thị Bích Ngọc"]


def test_rows_of_another_ticker_do_not_count(wh):
    st = hf.refresh(wh, NOW, collect=SSI(actions={"PVS": HPG_ROWS}))
    assert st["insider_ok"] == {"MSB": DAY} and "PVS" in st["error"]


@pytest.mark.parametrize("n,oldest,last_ok,ok", [
    (19, "20/12/2026", None, True),              # trang chưa đầy: đã thấy hết
    (20, "20/12/2026", None, False),             # trang đầy, chưa từng kiểm đủ
    (20, "20/12/2026", "2026-12-18", False),     # đẩy mất dòng của 18–20/12
    (20, "20/12/2026", "2026-12-23", True),      # nối được với lần kiểm đủ trước
    (20, "23/12/2026", "2026-12-23", False),     # có thể mất dòng đăng tối 23/12, sau lượt kiểm
    (20, "01/10/2026", None, True),              # xa hơn mọi đăng ký còn hiệu lực
])
def test_full_page_must_reach_back_to_the_last_good_check(wh, n, oldest, last_ok, ok):
    rows = [{**PVS_SELL, "public_date": "24/12/2026"}] + [{**HPG_BCTC, "symbol": "PVS", "public_date": "24/12/2026"}] * (n - 2)
    rows.append({**HPG_BCTC, "symbol": "PVS", "public_date": oldest})
    _edit(wh, insider_ok={"PVS": last_ok} if last_ok else {})
    st = hf.refresh(wh, NOW, collect=SSI(actions={"PVS": rows}))
    assert st["insider_ok"].get("PVS") == (DAY if ok else last_ok)
    assert [i["symbol"] for i in st["insiders"]] == ["PVS"]            # dòng đã thấy vẫn được giữ
    assert ("chưa kiểm hết" in (st["error"] or "")) is not ok


# ── Đáng báo hay không ───────────────────────────────────────────────────────

@pytest.mark.parametrize("position,role", [
    ("Chủ tịch Hội đồng Quản trị", "Chủ tịch HĐQT"),
    ("Phó Chủ tịch Hội đồng Quản trị", ""),
    (PVS_CEO, "Tổng Giám đốc"),
    ("Phó Chủ tịch HĐQT,Tổng Giám đốc", "Tổng Giám đốc"),
    ("Phó Chủ tịch HĐQT kiêm Tổng giám đốc", "Tổng giám đốc"),
    ("Thành viên HĐQT, Phó Tổng Giám đốc", ""),
    ("Chủ tịch H&#7897;i đồng Quản trị", "Chủ tịch HĐQT"),
    ("", ""),
])
def test_top_role(position, role):
    assert hf.top_role(position) == role
    assert hf.notable({"position": position, "quantity": 1}, 1_000_000) is bool(role)


@pytest.mark.parametrize("quantity,adv,want", [
    (99_999, 100_000.0, False), (100_000, 100_000.0, True), (1, None, True), (1, 0, True)])
def test_large_sale_is_notable_and_unknown_volume_is_not_a_reason_to_hide(quantity, adv, want):
    assert hf.notable({"position": "Kế toán trưởng", "quantity": quantity}, adv) is want


# ── Ai có quyền ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("lots,sales,shares", [
    ([_lot("MSB", "2026-12-07")], [], 1000),
    ([_lot("MSB", "2026-12-08")], [], 0),                                     # mua đúng ngày GDKHQ
    ([_lot("MSB", "2026-12-07"), _lot("MSB", "2026-12-09", 500)], [], 1000),
    ([], [_sale("MSB", "2026-10-02", "2026-12-08", 300)], 300),               # bán từ ngày GDKHQ: quyền ở lại
    ([], [_sale("MSB", "2026-10-02", "2026-12-07", 300)], 0),
    ([_lot("MSB", "2026-10-02", 700)], [_sale("MSB", "2026-10-02", "2026-12-20", 300)], 1000),
    ([_lot("PVS")], [_sale("PVS", "2026-10-02", "2026-12-20", 300)], 0),
])
def test_rights_belong_to_shares_bought_before_the_exright_date(wh, lots, sales, shares):
    hf.refresh(wh, NOW, collect=SSI())
    rows = [r for r in hf.view(wh, lots, sales, date(2026, 12, 24))["rights"] if r["symbol"] == "MSB"]
    assert [r["shares"] for r in rows] == ([shares] if shares else [])


def test_right_is_found_after_the_last_holding_is_sold(wh):
    """Bán từ ngày không hưởng quyền thì quyền ở lại với người bán."""
    lots, sales = _held(wh), _sold(wh, _sale("MSB", "2026-10-02", DAY, 1000))
    assert "quyền mua" in hf.view(wh, lots, sales, DAY)["error"]       # chưa kiểm thì không được im
    st = hf.refresh(wh, NOW, collect=SSI())
    assert st["status"] == "ok"
    v = hf.view(wh, lots, sales, DAY)
    assert v["error"] is None and [(r["symbol"], r["shares"]) for r in v["rights"]] == [("MSB", 1000)]


def test_unreadable_right_of_a_ticker_just_sold_is_reported(wh):
    lots, bad = _held(wh, "PVS"), [TCI, {**MSB, "right_transfer_period_end": "29-12-2026"}]
    sales = _sold(wh, _sale("MSB", "2026-10-02", "2026-12-20", 300))
    assert hf.refresh(wh, NOW, collect=SSI(bad))["rights_ok"] is None
    assert "MSB" in hf.view(wh, lots, sales, DAY)["error"]
    _sold(wh, _sale("MSB", "2026-05-02", "2026-10-20", 300))           # bán trước tầm nhìn hai khung
    assert hf.refresh(wh, NOW, collect=SSI(bad))["rights_ok"] == DAY


def test_old_sale_still_counts_while_its_right_is_open(wh):
    lots, sales = _held(wh), _sold(wh, _sale("TCI", "2026-10-02", "2026-12-22", 300))
    for day, sub_end in ((date(2026, 12, 24), "17/03/2027"), (date(2027, 3, 10), "31/03/2027")):
        hf.refresh(wh, datetime(day.year, day.month, day.day, 18, 30), collect=SSI(
            override=_by_issue_date({**TCI, "subscription_period_end": sub_end})))
    assert [r["sub_end"] for r in hf.view(wh, lots, sales, "2027-03-10")["rights"]] == ["2027-03-31"]


# ── Một lượt mỗi phiên ───────────────────────────────────────────────────────

def test_covered_session_is_not_asked_again(wh):
    ssi = SSI()
    hf.refresh(wh, NOW, collect=ssi)
    assert hf.refresh(wh, datetime(2026, 12, 25, 8, 20), collect=ssi)["status"] == "skipped"   # vẫn phiên 24/12
    assert len(ssi.calls) == 1
    hf.refresh(wh, NOW, force=True, collect=ssi)
    assert len(ssi.calls) == 2
    _held(wh, "MSB", "PVS", "FPT")                                     # mã mới chưa được kiểm
    hf.refresh(wh, NOW, collect=ssi)
    assert len(ssi.calls) == 3
    hf.refresh(wh, NEXT, collect=ssi)
    assert len(ssi.calls) == 4


@pytest.mark.parametrize("override", [_only(ISSUE, "24/11/2026", []), _only(ACTIONS, "PVS", [])])
def test_half_checked_session_is_asked_again(wh, override):
    hf.refresh(wh, NOW, collect=SSI(override=override))
    ssi = SSI()
    assert hf.refresh(wh, NOW, collect=ssi)["status"] == "ok" and len(ssi.calls) == 1


def test_no_holding_makes_no_call_and_is_not_an_error(wh):
    _held(wh)
    ssi = SSI()
    assert hf.refresh(wh, NEXT, collect=ssi)["status"] == "skipped" and ssi.calls == []
    assert hf.view(wh, [], [], "2026-12-25")["error"] is None


def test_session_is_the_covered_one_even_when_vnindex_is_late(wh, monkeypatch):
    import vnstock_horizons_state as hs
    monkeypatch.setattr(hs, "load_vnindex", lambda *a, **k: ([date(2026, 12, 23)], [1700.0]))
    assert ff.expected_session(NOW) == date(2026, 12, 23)              # hàm KHÔNG được dùng ở đây
    st = hf.refresh(wh, NOW, collect=SSI())
    assert st["session"] == st["rights_ok"] == DAY
    assert hf.view(wh, [_lot("MSB")], [], DAY)["error"] is None


def test_unreadable_portfolio_is_an_error_and_makes_no_call(wh):
    (wh / "_meta" / "portfolio.json").write_text("{hỏng", encoding="utf-8")
    before, ssi = _state(wh), SSI()
    res = hf.refresh(wh, NOW, collect=ssi)
    assert res["status"] == "error" and "danh mục" in res["error"]
    assert ssi.calls == [] and _state(wh) == before


def test_unreadable_sales_book_is_an_error_and_makes_no_call(wh):
    (wh / "_meta" / "sales_history.json").write_text("{hỏng", encoding="utf-8")
    before, ssi = _state(wh), SSI()
    res = hf.refresh(wh, NOW, collect=ssi)
    assert res["status"] == "error" and "sổ bán" in res["error"]
    assert ssi.calls == [] and _state(wh) == before


def test_invalid_ticker_never_reaches_the_prompt(wh):
    lots = _held(wh, "MSB", "M@N x")
    ssi = SSI()
    st = hf.refresh(wh, NOW, collect=ssi)
    assert ssi.symbols == ["MSB", "HPG"] and "M@N X" in st["error"]
    assert "M@N X" in hf.view(wh, lots, [], DAY)["error"]


def test_machine_without_the_cli_leaves_the_shared_file_alone(wh):
    before = _state(wh)
    res = hf.refresh(wh, NOW, collect=SSI(silent=True, err="không tìm thấy", info={"no_exe": True}))
    assert res["status"] == "skipped" and _state(wh) == before


def test_dead_connector_keeps_everything_and_says_why(wh):
    lots = _held(wh, "MSB", "PVS")
    hf.refresh(wh, NOW, collect=SSI(actions={"PVS": [PVS_SELL]}))
    before = _state(wh)
    st = hf.refresh(wh, NEXT, collect=SSI(silent=True, err="quá 420s"))
    assert st["status"] == "error" and "quá 420s" in st["error"]
    after = _state(wh)
    assert {k: after[k] for k in ("rights", "insiders", "rights_ok", "insider_ok", "probe_ok_at")} == {
        k: before[k] for k in ("rights", "insiders", "rights_ok", "insider_ok", "probe_ok_at")}
    v = hf.view(wh, lots, [], "2026-12-25")
    assert v["active"] is True and "quá 420s" in v["error"] and v["rights"] and v["insiders"]


def test_a_run_finished_elsewhere_during_the_call_is_not_overwritten(wh):
    lots = _held(wh, "PVS")
    hf.refresh(wh, NOW, collect=SSI(actions={"PVS": [PVS_SELL]}))
    chair = _deal("PVS", "25/12/2026", "Lê B", "Chủ tịch HĐQT", "Bán", 9000000, "30/12/2026", "28/01/2027")

    def slow(user, system, allowed):
        assert hf.refresh(wh, NEXT, collect=SSI(actions={"PVS": [chair, PVS_SELL]}))["status"] == "ok"
        return [], "quá 420s", {}
    hf.refresh(wh, NEXT, collect=slow)
    st = _state(wh)
    assert st["rights_ok"] == "2026-12-25" and st["insider_ok"] == {"PVS": "2026-12-25"}
    v = hf.view(wh, lots, [], "2026-12-25")
    assert v["error"] is None and sorted(i["quantity"] for i in v["insiders"]) == [1000000, 9000000]


def test_file_gone_during_the_call_does_not_turn_the_step_off(wh):
    def slow(user, system, allowed):
        _file(wh).unlink()
        return SSI()(user, system, allowed)
    before = _state(wh)["probe_ok_at"]
    assert hf.refresh(wh, NOW, collect=slow)["status"] == "ok" and _state(wh)["probe_ok_at"] == before


def test_file_broken_during_the_call_is_not_overwritten(wh):
    def slow(user, system, allowed):
        _file(wh).write_text("{hỏng", encoding="utf-8")
        return SSI()(user, system, allowed)
    res = hf.refresh(wh, NOW, collect=slow)
    assert res["status"] == "error" and "holdings_feed.json" in res["error"]
    assert _file(wh).read_text(encoding="utf-8") == "{hỏng"


# ── Bật bằng probe · công tắc ────────────────────────────────────────────────

def test_night_step_is_off_until_a_probe_passes(tmp_path, monkeypatch, capsys, clock):
    monkeypatch.setattr(hf, "WAREHOUSE", tmp_path)
    lots = _held(tmp_path, "MSB")
    ssi = SSI()
    monkeypatch.setattr(hf, "_collect", ssi)
    assert hf.main(["--refresh"]) == 0
    out = capsys.readouterr().out
    assert "run.py holdings-feed --probe" in out and "DESKTOP" in out
    assert ssi.calls == [] and not _file(tmp_path).exists()
    assert hf.view(tmp_path, lots, [], DAY)["active"] is False

    assert hf.main(["--probe"]) == 0
    out = capsys.readouterr().out
    assert "claude.ai SSI MCP" in out and "HPG" in out
    assert ssi.symbols == ["HPG"] and len(ssi.calls[0]["plan"]) == 3
    v = hf.view(tmp_path, lots, [], DAY)
    assert v["active"] is True and "24/12" in v["error"]               # probe không thay lượt đêm

    assert hf.main(["--refresh"]) == 0
    assert len(ssi.calls) == 2


@pytest.mark.parametrize("ssi", [
    SSI(silent=True, err="không tìm thấy lệnh", info={"no_exe": True}),
    SSI(silent=True, err="không có lượt gọi tool nào trả kết quả"),
    SSI(issues=[]),
    SSI(actions={"HPG": []}),
])
def test_failed_probe_returns_1_with_a_reason_and_writes_nothing(tmp_path, monkeypatch, capsys, ssi):
    monkeypatch.setattr(hf, "WAREHOUSE", tmp_path)
    monkeypatch.setattr(hf, "_collect", ssi)
    assert hf.main(["--probe"]) == 1
    assert "Chưa đạt" in capsys.readouterr().out and not _file(tmp_path).exists()


def test_probe_keeps_what_is_already_stored(wh):
    hf.refresh(wh, NOW, collect=SSI(actions={"PVS": [PVS_SELL]}))
    before = _state(wh)
    hf.probe(wh, datetime(2026, 12, 29, 9, 0), collect=SSI())
    assert _state(wh) == {**before, "probe_ok_at": "2026-12-29T09:00:00"}


def test_kill_switch_stops_calls_writes_and_the_view(wh, monkeypatch):
    before, ssi = _state(wh), SSI()
    monkeypatch.setenv(hf.ENV_SWITCH, "0")
    assert hf.refresh(wh, NOW, force=True, collect=ssi)["status"] == "disabled"
    assert hf.probe(wh, NOW, collect=ssi)[0] is False
    assert ssi.calls == [] and _state(wh) == before
    v = hf.view(wh, [_lot("MSB")], [], DAY)
    assert v["active"] is False and v["error"] is None


# ── Khung nhìn · file hỏng · CLI ─────────────────────────────────────────────

def test_view_of_a_later_session_says_it_was_not_checked(wh):
    hf.refresh(wh, NOW, collect=SSI())
    v = hf.view(wh, [_lot("MSB")], [], date(2026, 12, 25))
    assert "25/12" in v["error"] and [r["symbol"] for r in v["rights"]] == ["MSB"]


def test_ticker_bought_after_the_run_is_named(wh):
    hf.refresh(wh, NOW, collect=SSI())
    err = hf.view(wh, [_lot("MSB"), _lot("FPT", DAY)], [], DAY)["error"]
    assert "FPT" in err and "MSB" not in err and "quyền mua" not in err


def test_view_lists_every_part_that_was_not_checked(wh):
    lots = [_lot("MSB"), _lot("FPT", DAY)]
    hf.refresh(wh, NOW, collect=SSI())
    v = hf.view(wh, lots, [], DAY)
    assert v["failing"] == ["FPT"] and v["unreadable"] is False
    assert hf.view(wh, lots, [], date(2026, 12, 25))["failing"] == [hf.RIGHTS, "MSB", "FPT"]
    assert hf.view(wh, [_lot("MSB")], [], DAY)["failing"] == []
    _file(wh).write_text("{hỏng", encoding="utf-8")
    v = hf.view(wh, lots, [], DAY)
    assert v["failing"] == [hf.RIGHTS, "MSB", "FPT"] and v["unreadable"] is True


@pytest.mark.parametrize("text", ["{hỏng", "[]", '{"probe_ok_at": "x", "rights": [3]}',
                                  '{"probe_ok_at": "x", "rights": [{"symbol": "MSB"}]}'])
def test_corrupt_file_is_loud_and_only_a_probe_replaces_it(wh, text):
    _file(wh).write_text(text, encoding="utf-8")
    v = hf.view(wh, [_lot("MSB")], [], DAY)
    assert v["active"] is True and "holdings_feed.json" in v["error"]
    ssi = SSI()
    assert hf.refresh(wh, NOW, collect=ssi)["status"] == "error" and ssi.calls == []
    assert _file(wh).read_text(encoding="utf-8") == text
    assert hf.probe(wh, NOW, collect=SSI())[0] is True
    assert hf.refresh(wh, NOW, collect=ssi)["status"] == "ok"


def test_probe_does_not_overwrite_a_file_that_is_only_locked(wh, monkeypatch):
    before = _state(wh)

    def locked(path):
        raise PermissionError("Dropbox đang giữ file")
    monkeypatch.setattr(hf, "_read_state", locked)
    ok, text = hf.probe(wh, NOW, collect=SSI())
    assert ok is False and "holdings_feed.json" in text and _state(wh) == before


def test_show_dry_run_and_exit_codes(wh, monkeypatch, capsys, clock):
    monkeypatch.setattr(hf, "WAREHOUSE", wh)
    monkeypatch.setattr(hf, "_collect", SSI(actions={"PVS": [PVS_SELL]}))
    assert hf.main(["--dry-run"]) == 0
    assert '"symbol": "PVS"' in capsys.readouterr().out
    assert _state(wh)["run_at"] is None                                # dry-run không gọi, không ghi
    assert hf.main(["--force"]) == 0
    out = capsys.readouterr().out
    assert "MSB" in out and "100:25" in out and "Trần Hồ Bắc" in out and "1,000,000" in out
    monkeypatch.setattr(hf, "_collect", SSI(silent=True, err="hỏng"))
    assert hf.main(["--force"]) == 1
    assert "hỏng" in capsys.readouterr().out
    assert hf.main([]) == 0


def test_switch_is_documented_and_the_doctor_names_it_when_off(monkeypatch, tmp_path):
    import vnstock_doctor as doc
    monkeypatch.setattr(doc, "_REPO", tmp_path)
    monkeypatch.setenv(hf.ENV_SWITCH, "0")
    r = doc.check_kill_switches()
    assert r["status"] == "warn" and hf.ENV_SWITCH in r["message"]
    docs = Path(hf.__file__).parent / "docs"
    assert hf.ENV_SWITCH in (docs / "VAN-HANH.md").read_text(encoding="utf-8")
