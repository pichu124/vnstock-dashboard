"""Trang Danh mục: kế hoạch thoát, kiểm tra tập trung, bán, đã bán.

Vẽ CẢ trang (`render_portfolio_tab`) bằng Streamlit giả có trạng thái, bấm như người dùng, rồi đọc
bảng trên màn hình và file trong kho tạm. Bài cuối chạy lại các luồng chính bằng Streamlit thật."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

import vnstock_events as ev
import vnstock_holdings as h
import vnstock_parquet_io as pio
import vnstock_strategy as vs
from tests.conftest import needs
from tests.test_tab_render_smoke import _fake_memory, _fake_streamlit

pd = pytest.importorskip("pandas")
pytest.importorskip("pyarrow")

NOW = datetime(2026, 12, 24, 19, 0)
SESSION = date(2026, 12, 24)
BONUS = "Phát hành cổ phiếu - Cổ phiếu thưởng tỉ lệ 50.0%"
DAYS = [d.date() for d in pd.bdate_range("2026-09-01", "2026-12-24")]


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    import dashboard.portfolio_panels as panels
    monkeypatch.setattr(panels, "_now", lambda: NOW)
    monkeypatch.setattr(h, "_READ_PAUSE", 0)
    monkeypatch.setattr(pio, "_REPLACE_BACKOFF", 0)
    monkeypatch.setattr(vs, "_SIZING_CONFIG", tmp_path / "_meta" / "sizing_config.json")
    for env in ("VNSTOCK_EXCHANGE_STATUS", "VNSTOCK_HOLDINGS_FEED"):
        monkeypatch.delenv(env, raising=False)
    (tmp_path / "_meta").mkdir()


class App:
    """Streamlit giả: ô nhập giữ giá trị theo key và MẤT trạng thái khi không được vẽ nữa;
    `on_click` chạy ở đầu lượt kế, trước script; `st.rerun` mở lượt mới không bấm gì."""

    class _Rerun(Exception):
        pass

    def __init__(self, monkeypatch, warehouse: Path):
        self.wh, self.state, self._clicked = warehouse, {}, None
        self.st = st = _fake_streamlit()
        st.session_state = self.state
        st.number_input = lambda label, min_value=None, max_value=None, value=0.0, key=None, **k: (
            self._widget(label, key, value))
        st.text_input = lambda label, value="", key=None, **k: self._widget(label, key, value)
        st.checkbox = lambda label, value=False, key=None, **k: self._widget(label, key, value)
        st.date_input = lambda label, value="today", key=None, **k: self._widget(
            label, key, SESSION if value == "today" else value)
        st.selectbox, st.button, st.rerun = self._select, self._button, self._rerun
        st.dataframe = lambda data, **k: self.tables.append(getattr(data, "data", data))
        for name in ("error", "warning", "success", "info", "caption"):
            setattr(st, name, lambda text, _n=name, **k: self.said.append((_n, str(text))))
        monkeypatch.setitem(sys.modules, "streamlit", st)

    def _widget(self, label, key, default):
        self.labels[key] = label
        return self.state.setdefault(key, default)

    def _select(self, label, options=(), index=0, format_func=str, key=None, **k):
        options = list(options)
        self.options[key] = [format_func(o) for o in options]
        default = options[index] if options and index is not None else None
        if self.state.get(key, default) not in options:
            self.state.pop(key, None)
        return self._widget(label, key, default)

    def _button(self, label, key=None, on_click=None, args=(), kwargs=None, disabled=False, **k):
        if not disabled:
            self.buttons[key] = (on_click, args, kwargs or {})
        return key == self._clicked

    def _rerun(self):
        raise self._Rerun

    def run(self, click=None):
        """Một lượt chạy; `click` = key nút đang hiện."""
        from dashboard.portfolio_tab import render_portfolio_tab
        callback = self.buttons[click] if click else None
        self.said: list = []
        self._clicked = click
        if callback and callback[0]:
            callback[0](*callback[1], **callback[2])
        while True:
            self.labels, self.options, self.buttons, self.tables = {}, {}, {}, []
            try:
                render_portfolio_tab(self.wh)
                break
            except self._Rerun:
                self._clicked = None
        for key in [k for k in self.state if k not in self.labels and not k.startswith("pf_msg")]:
            if key in getattr(self, "_seen", ()):
                del self.state[key]
        self._seen = set(self.labels)
        return self

    def key(self, pattern: str) -> str:
        found = [k for k in self.labels if k and re.fullmatch(pattern, k)]
        assert len(found) == 1, (pattern, sorted(k for k in self.labels if k))
        return found[0]

    def has(self, pattern: str) -> bool:
        return any(k and re.fullmatch(pattern, k) for k in self.labels)

    def value(self, pattern: str):
        return self.state[self.key(pattern)]

    def set(self, **values):
        """`set(pf_ticker="SSI")`: người dùng sửa ô, Streamlit chạy lại trang."""
        for key, v in values.items():
            self.state[key] = v
        return self.run()

    def fill(self, prefix: str, **values):
        """Sửa các ô `<prefix>…_<tên>` của khối đang mở."""
        return self.set(**{self.key(f"{prefix}.*_{name}"): v for name, v in values.items()})

    def text(self, *levels) -> str:
        return "\n".join(t for n, t in self.said if not levels or n in levels)

    def rows(self, column: str) -> list[dict]:
        """Bảng có cột `column`; [] khi trang không vẽ bảng đó."""
        found = [t for t in self.tables if column in t.columns]
        assert len(found) <= 1
        return found[0].to_dict("records") if found else []

    def plan_row(self, ticker: str) -> dict:
        (row,) = [r for r in self.rows("Tình trạng") if r["Mã"] == ticker]
        return row

    def checks(self) -> dict:
        return {r["Kiểm tra"]: r for r in self.rows("Kết quả")}


def _prices(wh, ticker, close, volume=1_000_000, days=None, tail=None):
    """Bar mỗi ngày trong `days` ở giá `close` (số, hoặc hàm của ngày); `tail` = giá bar cuối."""
    days = days or DAYS
    c = [float(close(d) if callable(close) else close) for d in days]
    if tail is not None:
        c[-1] = float(tail)
    d = wh / "prices" / f"ticker={ticker}" / "year=2026"
    d.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"time": pd.to_datetime(days), "open": c, "high": c, "low": c, "close": c,
                  "volume": float(volume)}).to_parquet(d / "prices.parquet", index=False)


def _sectors(wh, **industries):
    pd.DataFrame({"ticker": list(industries), "primary_industry": list(industries.values())}
                 ).to_parquet(wh / "_meta" / "industry_classification.parquet", index=False)


def _events(*rows):
    (ev._META / ev._LEDGER_NAME).write_text(json.dumps(
        {"events": [{"ticker": t, "ex_date": d, "title": x} for t, d, x in rows]}), encoding="utf-8")


def _lot(ticker="SSI", qty=1000, price=26_000.0, day="2026-10-02"):
    return {"ticker": ticker, "quantity": qty, "buy_price": price, "buy_date": day}


def _plan(stop=24_500.0, set_on="2026-12-02", anchor=("2026-12-01", 25.6), **kw):
    return {"stop": stop, "set_on": set_on,
            "anchor": {"date": anchor[0], "close": anchor[1]} if anchor else None,
            "reason": "", "order_placed": False, "order_on": None, "order_expires": None, **kw}


def _seed(wh, *lots, plans=None):
    h.save_positions(wh, list(lots))
    for t, p in (plans or {}).items():
        h.save_plan(wh, t, p, None)


def _read(wh, name):
    return json.loads((wh / "_meta" / f"{name}.json").read_text(encoding="utf-8"))


# ── Bảng Kế hoạch thoát ──────────────────────────────────────────────────────

def test_plan_table_says_what_each_ticker_needs(tmp_path, monkeypatch):
    for t, tail in (("SSI", 23.9), ("VCB", 25.6), ("FPT", 25.6), ("HPG", 25.6), ("MWG", 25.6)):
        _prices(tmp_path, t, 25.6, tail=tail)
    _seed(tmp_path, *(_lot(t) for t in ("VCB", "SSI", "FPT", "HPG", "MWG")), plans={
        "SSI": _plan(reason="thủng nền", order_placed=True, order_on="2026-12-02",
                     order_expires="2027-01-15"),
        "VCB": _plan(order_placed=True, order_on="2026-12-02", order_expires="2026-12-25"),
        "FPT": _plan(stop=None, anchor=None, reason="giữ dài hạn"),
        "MWG": _plan(order_placed=True, order_on="2026-12-02", order_expires="2026-12-20")})
    app = App(monkeypatch, tmp_path).run()

    assert [r["Mã"] for r in app.rows("Tình trạng")][0] == "SSI"            # thủng mức đứng đầu
    ssi = app.plan_row("SSI")
    assert ssi["Tình trạng"] == "Đóng cửa 23.90, dưới mức cắt lỗ 24.50 bạn đặt ngày 02/12"
    assert (ssi["Mức cắt (nghìn)"], ssi["Đặt ngày"], ssi["Lý do"], ssi["Lệnh ở CTCK"],
            ssi["Hết hạn"]) == ("24.50", "02/12/2026", "thủng nền", "Đã đặt 02/12", "15/01/2027")
    assert app.plan_row("VCB")["Tình trạng"] == (
        "Đóng cửa 25.60, không dưới mức cắt; lệnh sắp hết hạn 25/12")
    assert app.plan_row("FPT")["Tình trạng"] == "Không đặt mức"
    assert app.plan_row("HPG")["Tình trạng"] == "Chưa đặt mức cắt"
    mwg = app.plan_row("MWG")
    assert "lệnh hết hạn 20/12" in mwg["Tình trạng"] and mwg["Lệnh ở CTCK"] == "Hết hạn"
    assert "phiên 24/12" in app.text("caption")


def test_ticker_without_a_bar_is_not_called_safe(tmp_path, monkeypatch):
    """VCB có bar 24/12, SSI đứng ở 22/12 (cách ly): SSI phải ghi là chưa so được."""
    _prices(tmp_path, "VCB", 25.6)
    _prices(tmp_path, "SSI", 25.6, days=DAYS[:-2])
    _seed(tmp_path, _lot("SSI"), _lot("VCB"), plans={"SSI": _plan(), "VCB": _plan()})
    app = App(monkeypatch, tmp_path).run()
    assert app.plan_row("SSI")["Tình trạng"] == (
        "Chưa so được mức cắt: giá mới nhất trong kho là ngày 22/12; chưa có lệnh")
    assert "không dưới mức cắt" in app.plan_row("VCB")["Tình trạng"]


def test_quarantined_only_holding_is_compared_with_the_market_session(tmp_path, monkeypatch):
    """Chỉ giữ đúng mã bị đứng giá: phiên lấy theo rổ VN30, không lùi theo mã đó."""
    import vnstock_vn30
    monkeypatch.setattr(vnstock_vn30, "status", lambda **k: {"members": ["VCB"]})
    _prices(tmp_path, "VCB", 60.0)
    _prices(tmp_path, "SSI", 25.6, days=DAYS[:-2])
    _seed(tmp_path, _lot("SSI"), plans={"SSI": _plan()})
    app = App(monkeypatch, tmp_path).run()
    assert "giá mới nhất trong kho là ngày 22/12" in app.plan_row("SSI")["Tình trạng"]


def test_before_the_nightly_sync_the_page_uses_the_last_session_and_says_so(tmp_path, monkeypatch):
    """19:00 kho chưa có bar 24/12 của mã nào: so với phiên 23/12 và nói rõ, không báo từng mã thiếu."""
    _prices(tmp_path, "SSI", 25.6, days=DAYS[:-1], tail=23.9)
    _seed(tmp_path, _lot("SSI"), plans={"SSI": _plan()})
    app = App(monkeypatch, tmp_path).run()
    assert "Đóng cửa 23.90, dưới mức cắt lỗ 24.50" in app.plan_row("SSI")["Tình trạng"]
    assert "Kho chưa có giá phiên 24/12" in app.text("caption")
    assert "phiên 23/12" in app.text("caption")


def test_restated_stop_is_shown_with_its_note(tmp_path, monkeypatch):
    """Thưởng 50%, kho đã chia lại giá cũ: 78,000 áp dụng thành 52,000 và nói vì sao."""
    _prices(tmp_path, "GMD", 60.0)
    _events(("GMD", "2026-12-10", BONUS))
    _seed(tmp_path, _lot("GMD"), plans={"GMD": _plan(stop=78_000.0, anchor=("2026-12-01", 90.0))})
    app = App(monkeypatch, tmp_path).run()
    assert app.plan_row("GMD")["Mức cắt (nghìn)"] == "52.00"
    assert "GMD: mức gốc 78.00, đã quy đổi theo quyền 10/12" in app.text("caption")


def _rebased_without_an_event(wh, stop, **plan):
    """Kho chia lại giá cũ 90 → 60 mà sổ sự kiện không có ngày quyền nào."""
    _prices(wh, "GMD", 60.0)
    _seed(wh, _lot("GMD"), plans={"GMD": _plan(stop=stop, anchor=("2026-12-01", 90.0), **plan)})


def test_doubtful_level_shows_both_numbers_until_it_is_saved_again(tmp_path, monkeypatch):
    """Giá 60.00 trên cả hai mức có thể đúng: ô Tình trạng vẫn phải nhắc xem lại, không được ghi yên."""
    _rebased_without_an_event(tmp_path, 57_000.0, order_placed=True, order_on="2026-12-20")
    app = App(monkeypatch, tmp_path).run()
    row = app.plan_row("GMD")
    assert (row["Mức cắt (nghìn)"], row["Lệnh ở CTCK"]) == ("57.00", "Đã đặt 20/12")
    assert row["Tình trạng"] == "Đóng cửa 60.00, không dưới mức cắt; cần xem lại mức cắt"
    note = "chưa rõ mức đúng là 57.00 hay 38.00"
    assert app.text("caption").count(note) == 1 and "mức gốc" not in app.text("caption")

    app.set(pf_plan_select="GMD")
    assert app.text("caption").count(note) == 2 and app.value("pf_plan_GMD_.*_stop") == 57_000.0
    app.run(click="pf_plan_save")
    assert note not in app.text() and "xem lại" not in app.plan_row("GMD")["Tình trạng"]
    plan = h.load_plans(tmp_path)["GMD"]
    assert (plan["stop"], plan["set_on"]) == (57_000.0, "2026-12-24")
    assert plan["anchor"] == {"date": "2026-12-23", "close": 60.0}


def test_partly_explained_level_names_both_numbers(tmp_path, monkeypatch):
    """Quyền mua 10/12 không đọc được tỉ lệ, kho đã đổi: so với mức cao hơn, nêu cả hai."""
    _rebased_without_an_event(tmp_path, 78_000.0)
    _events(("GMD", "2026-12-10", "Phát hành quyền mua cho cổ đông hiện hữu"))
    app = App(monkeypatch, tmp_path).run()
    assert "GMD: chưa rõ mức đúng là 78.00 hay 52.00" in app.text("caption")
    row = app.plan_row("GMD")
    assert row["Mức cắt (nghìn)"] == "78.00" and "dưới mức cắt lỗ 78.00" in row["Tình trạng"]
    assert "Cần xem lại mức cắt" in row["Tình trạng"]


def test_typing_the_doubtful_level_in_the_add_form_confirms_it(tmp_path, monkeypatch):
    _rebased_without_an_event(tmp_path, 57_000.0)
    app = App(monkeypatch, tmp_path).run().set(pf_ticker="GMD")
    note = "chưa rõ mức đúng là 57.00 hay 38.00"
    assert app.text("caption").count(note) == 2                   # dưới bảng và ngay ở form
    _add(app, pf_ticker="GMD", pf_price=60_000.0)                 # không gõ mức: chưa xác nhận gì
    assert note in app.text("caption") and h.load_plans(tmp_path)["GMD"]["set_on"] == "2026-12-02"
    _add(app, pf_ticker="GMD", pf_price=60_000.0, pf_stop=57_000.0)
    app.run()                                                     # bỏ chữ của lượt vẽ trước st.rerun
    assert note not in app.text() and len(h.load_positions(tmp_path)) == 3
    assert h.load_plans(tmp_path)["GMD"]["set_on"] == "2026-12-24"


def test_exchange_flag_column_never_turns_unknown_into_clean(tmp_path, monkeypatch):
    for t in ("SSI", "HPG", "DGC"):
        _prices(tmp_path, t, 25.6)
    _seed(tmp_path, _lot("SSI"), _lot("HPG"), _lot("DGC"))
    app = App(monkeypatch, tmp_path).run()
    rows = app.rows("Tình trạng")
    assert not any("Cờ của Sở" in r for r in rows)                 # chưa bật: không có cột, câu dưới bảng nói rõ
    assert list(rows[0])[:3] == ["Mã", "Mức cắt (nghìn)", "Tình trạng"]     # điện thoại chỉ thấy vài cột đầu
    assert "exchange-status --probe" in app.text("caption")

    def row(admin):
        return {"admin": admin, "sanction": None, "method": None, "warning": None, "market": "HOSE",
                "as_of": "2026-12-24", "session": "2026-12-24"}
    (tmp_path / "_meta" / "exchange_status.json").write_text(json.dumps({
        "schema": 1, "probe_ok_at": "2026-12-24T18:00:00", "run_at": "2026-12-24T18:50:00",
        "session": "2026-12-24", "status": "partial", "error": None,
        "tickers": {"SSI": row(None), "DGC": row("Bị kiểm soát")},
        "unknown": {"HPG": "nguồn không trả mã này"}, "skipped": []}), encoding="utf-8")
    app.run()
    assert app.plan_row("SSI")["Cờ của Sở"] == "không có cờ (24/12/2026)"
    assert app.plan_row("DGC")["Cờ của Sở"] == "Bị kiểm soát (24/12/2026)"
    assert app.plan_row("HPG")["Cờ của Sở"] == "chưa kiểm được: nguồn không trả mã này"


# ── Quyền mua, người nội bộ đăng ký bán ─────────────────────────────────────

def _right(symbol="SSI", **kw):
    return {"symbol": symbol, "ratio_own": 100.0, "ratio_earn": 25.0, "price": 10_000.0,
            "exright": "2026-12-10", "sub_start": "2026-12-20", "sub_end": "2027-01-05",
            "transfer_end": "2026-12-29", "right_code": None, **kw}


def _insider(symbol="SSI", person="Nguyễn Văn A", quantity=10_000, to="2027-01-20", **kw):
    return {"symbol": symbol, "person": person, "related": "", "position": "Kế toán trưởng", "relation": "",
            "quantity": quantity, "from": "2026-12-22", "to": to, "public_date": "2026-12-18",
            "key": f"{symbol}|{person}|2026-12-22|{to}|{quantity}", **kw}


def _feed(wh, *held, rights=(), insiders=(), session="2026-12-24", **kw):
    (wh / "_meta" / "holdings_feed.json").write_text(json.dumps({
        "schema": 1, "probe_ok_at": "2026-12-20T18:00:00", "run_at": "2026-12-24T18:50:00", "session": session,
        "error": None, "rights": list(rights), "insiders": list(insiders), "rights_ok": session,
        "insider_ok": dict.fromkeys(held, session), "unknown": {}, "skipped": [], **kw}), encoding="utf-8")


def test_rights_table_says_what_to_pay_and_by_when(tmp_path, monkeypatch):
    for t in ("SSI", "HPG"):
        _prices(tmp_path, t, 25.6)
    # 1,250 cp mua trước ngày GDKHQ, 500 cp mua sau đó: lô sau không có quyền
    _seed(tmp_path, _lot(qty=1250), _lot(qty=500, day="2026-12-11"), _lot("HPG", qty=100, day="2026-12-11"))
    _feed(tmp_path, "SSI", "HPG", rights=[
        _right(), _right("HPG", ratio_own=1.0, ratio_earn=0.29, exright="2026-12-15", sub_end="2026-12-28",
                         transfer_end=None)])
    app = App(monkeypatch, tmp_path).run()
    hpg, ssi = app.rows("Hạn đăng ký")                                      # hạn gần đứng đầu
    assert list(ssi) == ["Mã", "Hạn đăng ký", "Hạn bán quyền", "Số tiền cần (đồng)", "Số cp được mua",
                         "Giá mua (đồng)", "Tỉ lệ"]                         # điện thoại chỉ thấy vài cột đầu
    assert list(ssi.values()) == ["SSI", "05/01/2027", "29/12/2026", "3,120,000", "312", "10,000", "100:25"]
    assert (hpg["Hạn bán quyền"], hpg["Số cp được mua"], hpg["Tỉ lệ"]) == ("chưa rõ", "29", "1:0.29")
    assert "khoá sớm hơn 1–2 ngày" in app.text("caption")


def test_passed_deadlines_are_marked_or_gone_by_the_calendar(tmp_path, monkeypatch):
    """Mở trang sáng 24/12 trước lượt cập nhật: giá mới nhất là phiên 23/12, hạn thì theo ngày hôm nay."""
    _prices(tmp_path, "SSI", 25.6, days=DAYS[:-1])
    _seed(tmp_path, _lot())
    _feed(tmp_path, "SSI", session="2026-12-23", rights=[
        _right(transfer_end="2026-12-23", sub_end="2026-12-24"), _right(exright="2026-11-10", sub_end="2026-12-23")],
        insiders=[_insider(to="2026-12-23"), _insider(person="Trần B", to="2026-12-24")])
    app = App(monkeypatch, tmp_path).run()
    row, = app.rows("Hạn đăng ký")
    assert (row["Hạn đăng ký"], row["Hạn bán quyền"]) == ("24/12/2026", "đã hết (23/12/2026)")
    assert [r["Người đăng ký bán"] for r in app.rows("Người đăng ký bán")] == ["Trần B (Kế toán trưởng)"]
    assert "chưa kiểm được" not in app.text().casefold()


def test_every_insider_sale_is_listed_with_who_they_are(tmp_path, monkeypatch):
    """Trang không lọc cỡ như tin tối: 10,000 cp ở mã giao dịch một triệu cp mỗi phiên vẫn hiện."""
    _prices(tmp_path, "SSI", 25.6)
    _seed(tmp_path, _lot())
    _feed(tmp_path, "SSI", insiders=[
        _insider(), _insider(person="Lê C", quantity=2_000_000, to="2027-01-06", related="Lê D", relation="Con",
                             position="Chủ tịch HĐQT"), _insider("VCB")])
    app = App(monkeypatch, tmp_path).run()
    first, second = app.rows("Người đăng ký bán")                            # hết hạn trước đứng trước
    assert list(first)[:3] == ["Mã", "Người đăng ký bán", "Số lượng (cp)"]
    assert first["Người đăng ký bán"] == "Lê C (con của Lê D, Chủ tịch HĐQT)"
    assert (first["Số lượng (cp)"], first["Từ ngày"], first["Đến ngày"]) == ("2,000,000", "22/12/2026", "06/01/2027")
    assert second["Người đăng ký bán"] == "Nguyễn Văn A (Kế toán trưởng)" and not app.rows("Hạn đăng ký")


def test_rights_block_never_passes_the_unknown_off_as_clean(tmp_path, monkeypatch):
    _prices(tmp_path, "SSI", 25.6)
    _seed(tmp_path, _lot())
    app = App(monkeypatch, tmp_path).run()
    assert "holdings-feed --probe" in app.text("caption")                    # chưa bật
    monkeypatch.setenv("VNSTOCK_HOLDINGS_FEED", "0")
    said = app.run().text("caption")
    assert "VNSTOCK_HOLDINGS_FEED=0" in said and "holdings-feed --probe" not in said
    monkeypatch.delenv("VNSTOCK_HOLDINGS_FEED")

    _feed(tmp_path, "SSI", rights=[_right()], rights_ok="2026-12-23", unknown={"hạn quyền mua": "hết giờ"},
          insider_ok={}, skipped=["SSI"])
    app.run()
    assert len(app.rows("Hạn đăng ký")) == 1                                 # số cũ vẫn bày, kèm câu cảnh báo
    assert "Chưa kiểm được hạn quyền mua (hết giờ)" in app.text("warning")
    assert "Chưa hỏi người nội bộ đăng ký bán của SSI" in app.text("caption")
    (tmp_path / "_meta" / "holdings_feed.json").write_text("{hỏng", encoding="utf-8")
    assert "không đọc được holdings_feed.json" in app.run().text("warning").casefold()


def test_rights_survive_a_broken_plan_file_and_a_sold_out_portfolio(tmp_path, monkeypatch):
    """Bán hết sau ngày GDKHQ vẫn còn quyền; file kế hoạch hỏng không được giấu hạn đăng ký."""
    _prices(tmp_path, "SSI", 25.6)
    _seed(tmp_path, _lot())
    _feed(tmp_path, "SSI", rights=[_right()])
    (tmp_path / "_meta" / "holding_plans.json").write_text("{hỏng", encoding="utf-8")
    app = App(monkeypatch, tmp_path).run()
    assert app.rows("Hạn đăng ký")[0]["Số cp được mua"] == "250"

    (tmp_path / "_meta" / "holding_plans.json").unlink()
    h.save_positions(tmp_path, [])
    sale = {**_lot(), "sell_date": "2026-12-15", "price": 25_000.0, "pnl_vnd": -1e6, "pnl_pct": -3.8}
    sales = tmp_path / "_meta" / "sales_history.json"
    sales.write_text(json.dumps({"schema": 1, "sales": [sale]}), encoding="utf-8")
    assert app.run().rows("Hạn đăng ký")[0]["Số cp được mua"] == "250"
    sales.write_text("{hỏng", encoding="utf-8")
    assert not app.run().rows("Hạn đăng ký") and "quyền mua của cổ phiếu đã bán" in app.text("caption")


def test_empty_portfolio_is_not_told_to_switch_the_feed_on(tmp_path, monkeypatch):
    _seed(tmp_path)
    assert "quyền mua" not in App(monkeypatch, tmp_path).run().text()


# ── Thêm vị thế kèm mức cắt ─────────────────────────────────────────────────

def _add(app, **fields):
    app.set(**{"pf_ticker": "SSI", "pf_qty": 1000, "pf_price": 26_000.0, "pf_date": SESSION, **fields})
    return app.run(click="pf_add")


def test_add_with_stop_writes_plan_and_position(tmp_path, monkeypatch):
    _prices(tmp_path, "SSI", 25.6)
    _seed(tmp_path)
    app = App(monkeypatch, tmp_path).run()
    _add(app, pf_stop=24_500.0, pf_reason=" thủng  nền ")

    assert h.load_positions(tmp_path) == [_lot(day="2026-12-24")]
    assert h.load_plans(tmp_path) == {"SSI": _plan(
        set_on="2026-12-24", anchor=("2026-12-23", 25.6), reason="thủng nền")}
    assert "không dưới mức cắt" in app.plan_row("SSI")["Tình trạng"]
    # Ô mức cắt về trống: mã kế tiếp không thừa hưởng mức của SSI.
    assert (app.state["pf_stop"], app.state["pf_reason"]) == (0.0, "")


def test_live_line_shows_the_money_at_risk(tmp_path, monkeypatch):
    _prices(tmp_path, "SSI", 25.6)
    vs._SIZING_CONFIG.write_text('{"nav_million": 300}')
    app = App(monkeypatch, tmp_path).run()
    app.set(pf_ticker="SSI", pf_qty=1000, pf_price=26_000.0, pf_stop=23_000.0)
    assert "Chạm cắt lỗ mất 3.0 triệu = 1.0% vốn" in app.text("caption")
    app.set(pf_price=0.0)
    assert "cắt lỗ mất" not in app.text("caption")


@pytest.mark.parametrize("nav,held,qty,said", [
    (300, 2800, 2000, "Lô này chạm cắt lỗ mất 1.0 triệu = 0.3% vốn; vượt tối đa 200 cp theo ngưỡng mã lớn "
                      "nhất 25.0%, đã trừ phần đang giữ"),
    (1000, 9000, 8000, "Lô này chạm cắt lỗ mất 4.0 triệu = 0.4% vốn; vượt tối đa 1,000 cp theo ngưỡng mã "
                       "lớn nhất 25.0%, đã trừ phần đang giữ"),
])
def test_live_line_counts_the_shares_already_held(tmp_path, monkeypatch, nav, held, qty, said):
    """SSI 70 triệu trên vốn 300 triệu; 225 triệu trên 1,000 triệu: chỉ còn chỗ cho 200 và 1,000 cp."""
    _prices(tmp_path, "SSI", 25.0, volume=100_000_000)
    _seed(tmp_path, _lot(qty=held, price=25_000.0))
    vs._SIZING_CONFIG.write_text(json.dumps({"nav_million": nav}))
    app = App(monkeypatch, tmp_path).run()
    app.set(pf_ticker="SSI", pf_qty=qty, pf_price=25_000.0, pf_stop=24_500.0)
    assert said in app.text("caption")


def test_add_refuses_a_buy_date_after_today(tmp_path, monkeypatch):
    """Ngày mua sau ngày đặt mức thì mức vừa gõ bị coi là của lần giữ trước và không được canh."""
    _prices(tmp_path, "SSI", 25.6, tail=20.0)
    app = App(monkeypatch, tmp_path).run()
    _add(app, pf_stop=24_500.0, pf_date=date(2026, 12, 25))
    assert "Chưa lưu: ngày mua ở tương lai" in app.text("warning")
    assert h.load_positions(tmp_path) == [] and h.load_plans(tmp_path) == {}
    _add(app, pf_stop=24_500.0)
    assert "dưới mức cắt lỗ 24.50" in app.plan_row("SSI")["Tình trạng"]


@pytest.mark.parametrize("typed,meant", [(24.5, "24,500"), (24_500_000.0, "24,500")])
def test_stop_is_checked_against_the_buy_price_when_the_warehouse_has_none(
        tmp_path, monkeypatch, typed, meant):
    app = App(monkeypatch, tmp_path).run()
    _add(app, pf_ticker="XYZ", pf_price=25_000.0, pf_stop=typed)
    said = app.text("warning")
    assert "giá cắt lỗ" in said and "giá mua 25,000 đồng" in said and meant in said
    assert h.load_positions(tmp_path) == [] and h.load_plans(tmp_path) == {}
    _add(app, pf_ticker="XYZ", pf_price=25_000.0, pf_stop=24_500.0)
    assert h.load_plans(tmp_path)["XYZ"]["stop"] == 24_500.0


def test_add_refuses_stop_in_the_wrong_unit(tmp_path, monkeypatch):
    _prices(tmp_path, "SSI", 25.6)
    app = App(monkeypatch, tmp_path).run()
    _add(app, pf_stop=24.5)
    assert "giá cắt lỗ 24.50 đồng lệch khoảng 1,000 lần" in app.text("warning")
    assert "24,500" in app.text("warning")
    assert h.load_positions(tmp_path) == [] and h.load_plans(tmp_path) == {}


def _lock(monkeypatch, name):
    real = h.write_json_atomic

    def locked(obj, path, *a, **k):
        if name in str(path):
            raise OSError("file đang bị khoá")
        return real(obj, path, *a, **k)
    monkeypatch.setattr(h, "write_json_atomic", locked)
    return lambda: monkeypatch.setattr(h, "write_json_atomic", real)


def test_plan_write_failure_stops_the_add(tmp_path, monkeypatch):
    """Vị thế vào sổ mà mức cắt rơi mất thì người dùng tưởng đã được canh."""
    _prices(tmp_path, "SSI", 25.6)
    app = App(monkeypatch, tmp_path).run()
    _lock(monkeypatch, "holding_plans")
    _add(app, pf_stop=24_500.0)
    assert "file đang bị khoá" in app.text("error") and "chưa thêm vị thế" in app.text("error")
    assert h.load_positions(tmp_path) == []


def test_add_can_be_retried_after_the_position_write_failed(tmp_path, monkeypatch):
    """Kế hoạch đã ghi, vị thế chưa: bấm Thêm lần nữa phải xong, không đòi "Thay kế hoạch"."""
    _prices(tmp_path, "SSI", 25.6)
    app = App(monkeypatch, tmp_path).run()
    unlock = _lock(monkeypatch, "portfolio.json")
    _add(app, pf_stop=24_500.0, pf_reason="thủng nền")
    assert "file đang bị khoá" in app.text("error") and h.load_positions(tmp_path) == []
    unlock()
    app.run(click="pf_add")
    assert len(h.load_positions(tmp_path)) == 1 and h.load_plans(tmp_path)["SSI"]["stop"] == 24_500.0


def test_reason_typed_for_a_ticker_with_a_plan_is_not_dropped_silently(tmp_path, monkeypatch):
    _prices(tmp_path, "SSI", 25.6)
    _seed(tmp_path, _lot(), plans={"SSI": _plan()})
    app = App(monkeypatch, tmp_path).run()
    _add(app, pf_reason="thủng nền")
    assert "Sửa kế hoạch" in app.text("warning") and len(h.load_positions(tmp_path)) == 1


def test_add_keeps_an_active_plan_unless_told_to_replace(tmp_path, monkeypatch):
    _prices(tmp_path, "SSI", 25.6)
    plan = _plan(reason="thủng nền", order_placed=True, order_on="2026-12-02")
    _seed(tmp_path, _lot(), plans={"SSI": plan})
    app = App(monkeypatch, tmp_path).run()

    _add(app)                                                    # không nhập mức: thêm lô, giữ kế hoạch
    assert len(h.load_positions(tmp_path)) == 2 and h.load_plans(tmp_path) == {"SSI": plan}
    app.set(pf_ticker="SSI")
    assert "mức cắt 24.50 đặt 02/12/2026 (thủng nền)" in app.text("caption")
    assert "áp dụng cho cả mã" in app.text("caption")

    _add(app, pf_stop=23_000.0)                                  # mức mới, chưa tick thay
    assert "Thay kế hoạch đang có" in app.text("warning")
    assert len(h.load_positions(tmp_path)) == 2 and h.load_plans(tmp_path) == {"SSI": plan}

    app.set(pf_replace_SSI=True)
    app.run(click="pf_add")
    new = h.load_plans(tmp_path)["SSI"]
    assert len(h.load_positions(tmp_path)) == 3
    assert (new["stop"], new["set_on"], new["reason"]) == (23_000.0, "2026-12-24", "thủng nền")
    # Lệnh cũ ở công ty chứng khoán vẫn theo mức cũ ⇒ không được coi là đã kiểm.
    assert (new["order_placed"], new["order_on"]) == (True, None)
    assert "kiểm lại lệnh" in app.plan_row("SSI")["Tình trạng"]


def test_replacing_twice_from_the_sidebar_does_not_confirm_the_order(tmp_path, monkeypatch):
    _prices(tmp_path, "SSI", 25.6)
    _seed(tmp_path, _lot(), plans={"SSI": _plan(order_placed=True, order_on=None)})
    app = App(monkeypatch, tmp_path).run()
    app.set(pf_ticker="SSI", pf_stop=23_000.0)
    app.set(pf_replace_SSI=True)
    _add(app, pf_stop=23_000.0)
    assert h.load_plans(tmp_path)["SSI"]["stop"] == 23_000.0
    assert h.load_plans(tmp_path)["SSI"]["order_on"] is None


def test_plan_of_an_earlier_holding_is_not_applied_silently(tmp_path, monkeypatch):
    """Đã bán hết rồi mua lại hôm nay: mức cũ được nêu ra, không tự canh."""
    _prices(tmp_path, "SSI", 25.6, tail=23.9)
    _seed(tmp_path, plans={"SSI": _plan()})
    app = App(monkeypatch, tmp_path).run()
    app.set(pf_ticker="SSI", pf_date=SESSION)
    assert "lần giữ trước" in app.text("caption") and "24.50" in app.text("caption")
    _add(app)
    row = app.plan_row("SSI")
    assert row["Mức cắt (nghìn)"] == "—" and "dưới mức cắt" not in row["Tình trạng"]
    assert row["Tình trạng"].startswith("Chưa đặt mức cắt")
    assert "24.50" in row["Tình trạng"] and "lần giữ trước" in row["Tình trạng"]

    app.set(pf_plan_select="SSI")
    assert app.value("pf_plan_SSI_.*_stop") == 0.0
    app.set(pf_plan_reuse_SSI=True)
    assert app.value("pf_plan_SSI_.*_stop") == 24_500.0
    app.run(click="pf_plan_save")
    assert h.load_plans(tmp_path)["SSI"]["set_on"] == "2026-12-24"
    assert "dưới mức cắt lỗ 24.50" in app.plan_row("SSI")["Tình trạng"]


# ── Sửa kế hoạch ─────────────────────────────────────────────────────────────

def _editing(monkeypatch, wh, plan=None, **price):
    _prices(wh, "SSI", 25.6, **price)
    _seed(wh, _lot(), plans={"SSI": plan} if plan else None)
    return App(monkeypatch, wh).run().set(pf_plan_select="SSI")


def test_no_ticker_is_preselected(tmp_path, monkeypatch):
    _prices(tmp_path, "SSI", 25.6)
    _seed(tmp_path, _lot())
    app = App(monkeypatch, tmp_path).run()
    assert app.state["pf_plan_select"] is None and app.state["pf_sell_select"] is None
    assert not {"pf_plan_save", "pf_plan_drop", "pf_sell_btn"} & set(app.buttons)


def test_changing_the_level_reminds_about_the_broker_order(tmp_path, monkeypatch):
    app = _editing(monkeypatch, tmp_path, _plan(order_placed=True, order_on="2026-12-02"))
    assert app.value("pf_plan_SSI_.*_placed") is True
    app.fill("pf_plan_SSI_", stop=24_000.0)
    app.run(click="pf_plan_save")
    assert "Mức cắt vừa đổi, lệnh ở công ty chứng khoán cũng phải sửa" in app.text("warning")
    plan = h.load_plans(tmp_path)["SSI"]
    assert (plan["stop"], plan["set_on"], plan["order_on"]) == (24_000.0, "2026-12-24", None)
    # Ô tick hiện lại CHƯA tick kèm lý do; tick lại là đã kiểm.
    assert app.value("pf_plan_SSI_.*_placed") is False
    assert "mức cắt đã đổi sau khi đặt lệnh" in app.text("caption")
    app.fill("pf_plan_SSI_", placed=True)
    app.run(click="pf_plan_save")
    assert h.load_plans(tmp_path)["SSI"]["order_on"] == "2026-12-24"
    assert app.text("warning") == ""
    assert "kiểm lại lệnh" not in app.plan_row("SSI")["Tình trạng"]


def test_expired_order_needs_a_fresh_tick(tmp_path, monkeypatch):
    app = _editing(monkeypatch, tmp_path, _plan(order_placed=True, order_on="2026-12-02",
                                                order_expires="2026-12-20"))
    assert app.value("pf_plan_SSI_.*_placed") is False
    app.fill("pf_plan_SSI_", placed=True)
    app.fill("pf_plan_SSI_", expires=date(2026, 12, 21))
    app.run(click="pf_plan_save")
    assert "Ngày hết hạn 21/12/2026 đã qua" in app.text("warning")
    app.fill("pf_plan_SSI_", expires=date(2027, 1, 15))
    app.run(click="pf_plan_save")
    plan = h.load_plans(tmp_path)["SSI"]
    assert (plan["order_on"], plan["order_expires"]) == ("2026-12-24", "2027-01-15")


def test_saving_a_restated_level_does_not_restate_it_again(tmp_path, monkeypatch):
    """Ô hiện 52,000 (gốc 78,000). Chỉ sửa lý do rồi lưu: vẫn là 52,000, không thành 34,667."""
    _prices(tmp_path, "GMD", 60.0)
    _events(("GMD", "2026-12-10", BONUS))
    _seed(tmp_path, _lot("GMD"), plans={"GMD": _plan(stop=78_000.0, anchor=("2026-12-01", 90.0))})
    app = App(monkeypatch, tmp_path).run().set(pf_plan_select="GMD")
    assert app.value("pf_plan_GMD_.*_stop") == 52_000.0
    app.fill("pf_plan_GMD_", reason="hỗ trợ cũ")
    app.run(click="pf_plan_save")
    assert app.plan_row("GMD")["Mức cắt (nghìn)"] == "52.00"
    plan = h.load_plans(tmp_path)["GMD"]
    assert (plan["reason"], plan["stop"], plan["set_on"]) == ("hỗ trợ cũ", 78_000.0, "2026-12-02")


def test_level_that_needs_review_is_confirmed_by_saving_it(tmp_path, monkeypatch):
    app = _editing(monkeypatch, tmp_path, _plan())
    _events(("SSI", "2026-12-10", "Phát hành cổ phiếu cho cán bộ công nhân viên"))
    app.run()
    assert "10/12 app không đọc được tỉ lệ, xem lại mức này" in app.text("caption")
    app.run(click="pf_plan_save")
    assert "xem lại mức này" not in app.text()
    assert h.load_plans(tmp_path)["SSI"]["set_on"] == "2026-12-24"


def test_plan_changed_on_the_other_machine_is_not_overwritten(tmp_path, monkeypatch):
    app = _editing(monkeypatch, tmp_path, _plan())
    app.fill("pf_plan_SSI_", stop=24_000.0)
    other = _plan(stop=25_000.0, reason="máy kia")
    h.save_plan(tmp_path, "SSI", other, _plan())
    app.run(click="pf_plan_save")
    assert h.load_plans(tmp_path) == {"SSI": other}
    assert "vừa thay đổi" in app.text("error")
    # Form phải hiện số MỚI: giữ 24,000 cũ thì bấm Lưu lần nữa là đè im lặng.
    assert app.value("pf_plan_SSI_.*_stop") == 25_000.0


def test_edit_refuses_stop_in_the_wrong_unit(tmp_path, monkeypatch):
    app = _editing(monkeypatch, tmp_path, _plan())
    app.fill("pf_plan_SSI_", stop=24.0)
    app.run(click="pf_plan_save")
    assert "giá cắt lỗ" in app.text("warning") and "24,000" in app.text("warning")
    assert h.load_plans(tmp_path) == {"SSI": _plan()}


def test_edit_checks_the_stop_against_the_lots_when_the_warehouse_has_no_price(tmp_path, monkeypatch):
    """Một lô ghi nhầm theo nghìn không được chặn mức đúng của lô còn lại."""
    _seed(tmp_path, _lot("XYZ", price=26.0), _lot("XYZ", price=26_000.0))
    app = App(monkeypatch, tmp_path).run().set(pf_plan_select="XYZ")
    app.fill("pf_plan_XYZ_", stop=24.5)
    app.run(click="pf_plan_save")
    assert "giá mua 26,000 đồng" in app.text("warning") and "24,500" in app.text("warning")
    assert h.load_plans(tmp_path) == {}
    app.fill("pf_plan_XYZ_", stop=24_500.0)
    app.run(click="pf_plan_save")
    assert h.load_plans(tmp_path)["XYZ"]["stop"] == 24_500.0


def test_order_is_rechecked_when_the_share_count_changes(tmp_path, monkeypatch):
    """Lệnh ở công ty chứng khoán đặt cho 1,000 cp: bán bớt hay thêm lô ghi ngày lùi đều phải nhắc."""
    app = _editing(monkeypatch, tmp_path, _plan())
    app.fill("pf_plan_SSI_", placed=True)
    app.run(click="pf_plan_save")
    assert h.load_plans(tmp_path)["SSI"]["order_qty"] == 1000
    assert app.plan_row("SSI")["Lệnh ở CTCK"] == "Đã đặt 24/12"

    app.set(pf_sell_select=0)
    app.fill("pf_sell_0_", qty=400, price=24_800.0, reason="cắt lỗ")
    app.run(click="pf_sell_btn")
    why = "số lượng đang giữ đã khác lúc đặt lệnh"
    assert app.plan_row("SSI")["Lệnh ở CTCK"] == "Cần kiểm lại"
    assert f"kiểm lại lệnh: {why}" in app.plan_row("SSI")["Tình trạng"]
    assert app.value("pf_plan_SSI_.*_placed") is False and why in app.text("caption")

    app.fill("pf_plan_SSI_", placed=True)
    app.run(click="pf_plan_save")
    assert h.load_plans(tmp_path)["SSI"]["order_qty"] == 600
    assert app.plan_row("SSI")["Lệnh ở CTCK"] == "Đã đặt 24/12"
    _add(app, pf_qty=5000, pf_date=date(2026, 12, 1))
    assert why in app.plan_row("SSI")["Tình trạng"]

    _add(app, pf_stop=23_000.0)                                   # đổi mức ở form Thêm
    app.set(pf_replace_SSI=True)
    app.run(click="pf_add")
    plan = h.load_plans(tmp_path)["SSI"]
    assert plan["order_on"] is None and "order_qty" not in plan   # lệnh theo mức cũ, chưa ai kiểm


def test_drop_plan(tmp_path, monkeypatch):
    app = _editing(monkeypatch, tmp_path, _plan())
    app.run(click="pf_plan_drop")
    assert h.load_plans(tmp_path) == {}
    assert app.plan_row("SSI")["Tình trạng"] == "Chưa đặt mức cắt"
    assert "pf_plan_drop" not in app.buttons


def test_stop_typed_on_an_ex_date_is_told_which_price_basis(tmp_path, monkeypatch):
    app = _editing(monkeypatch, tmp_path)
    assert "SAU điều chỉnh" not in app.text("caption")
    _events(("SSI", "2026-12-24", BONUS))
    app.run()
    assert "24/12" in app.text("caption") and "SAU điều chỉnh" in app.text("caption")


def test_stop_typed_before_a_known_ex_date_is_told_to_use_todays_price(tmp_path, monkeypatch):
    """Tối trước ngày thưởng 50%, gõ sẵn mức của ngày mai thì app chia thêm lần nữa và cảnh báo câm."""
    def said(*events):
        _events(*events)
        return [t for _, t in app.run().said if "SSI" in t and ("quyền" in t or "sự kiện" in t)]
    app = _editing(monkeypatch, tmp_path)
    assert said() == [] and said(("SSI", "2027-01-04", BONUS)) == []        # 11 ngày nữa: chưa cần nhắc
    assert said(("SSI", "2026-12-28", BONUS), ("SSI", "2027-01-03", "Trả cổ tức bằng tiền, 500 đồng/CP")) == [
        "SSI không hưởng quyền 28/12, 03/01: gõ mức theo giá hôm nay, app tự quy đổi sau ngày đó."]
    # Không đọc được tỉ lệ thì app không quy đổi được, đừng hứa
    assert said(("SSI", "2026-12-28", "Quyền mua cổ phiếu, tỷ lệ 5:1")) == [
        "SSI có sự kiện 28/12, app chưa đọc được tỉ lệ: gõ mức theo giá hôm nay, qua ngày đó xem lại mức."]
    assert said(("SSI", "2026-12-28", "Niêm yết thêm 5,000,000 cổ phiếu")) == []


# ── Kiểm tra tập trung + ngưỡng ─────────────────────────────────────────────

def _book_of_three(wh, **kw):
    """SSI 60 triệu + VCB 30 triệu + XYZ 10 triệu (không rõ ngành)."""
    for t in ("SSI", "VCB", "XYZ"):
        _prices(wh, t, 10.0, **kw)
    _sectors(wh, SSI="Chứng khoán & Đầu tư tài chính", VCB="Ngân hàng")
    _seed(wh, _lot("SSI", 6000), _lot("VCB", 3000), _lot("XYZ", 1000))


def test_concentration_without_cash_says_unknown_not_zero(tmp_path, monkeypatch):
    _book_of_three(tmp_path)
    app = App(monkeypatch, tmp_path).run()
    checks = app.checks()
    assert list(checks) == ["Mã lớn nhất", "Ngành lớn nhất", "Tiền mặt"]     # thanh khoản đạt ⇒ ẩn
    assert checks["Mã lớn nhất"] == {"Kiểm tra": "Mã lớn nhất", "Hiện tại": "SSI 60.0%",
                                     "Ngưỡng bạn đặt": "25.0% (mặc định)", "Kết quả": "Vượt"}
    assert checks["Tiền mặt"]["Hiện tại"] == "chưa biết"
    assert checks["Tiền mặt"]["Kết quả"] == "Chưa đủ dữ liệu"
    said = app.text("caption")
    assert "riêng phần cổ phiếu 100.0 triệu" in said and "Chưa ghi tiền mặt." in said
    assert "Chưa rõ ngành của XYZ" in said


def test_concentration_with_cash_and_thin_ticker(tmp_path, monkeypatch):
    _book_of_three(tmp_path, volume=20_000)                      # 10% × 20,000 = 2,000 cp mỗi phiên
    vs._SIZING_CONFIG.write_text('{"nav_million": 500, "max_position_pct": 80}')
    h.save_limits(tmp_path, positions=h.load_positions(tmp_path), now=NOW, cash_million=1.0)
    app = App(monkeypatch, tmp_path).run()
    checks = app.checks()
    assert checks["Mã lớn nhất"]["Kết quả"] == "Đạt"
    assert (checks["Tiền mặt"]["Hiện tại"], checks["Tiền mặt"]["Kết quả"]) == (
        "1.0%", "Thấp hơn ngưỡng")
    assert checks["Thanh khoản"]["Hiện tại"] == "SSI 3.0 phiên"
    assert checks["Thanh khoản"]["Kết quả"] == "Vượt"
    said = app.text("caption")
    assert "cổ phiếu + tiền mặt: 101.0 triệu" in said
    assert "Vốn đã ghi 500.0 triệu" in said and "lệch hơn 10%" in said


def test_stale_cash_is_named_and_confirmed_only_on_request(tmp_path, monkeypatch):
    _book_of_three(tmp_path)
    h.save_limits(tmp_path, positions=[_lot("SSI", 1)], now=datetime(2026, 12, 20, 9), cash_million=45.0)
    app = App(monkeypatch, tmp_path).run()
    stale = "Tiền mặt ghi ngày 20/12, sau đó danh mục đã đổi"
    assert stale in app.text("caption")

    app.fill("pf_lim_", max_sector_pct=50.0)                     # chỉ đổi ngưỡng ngành
    app.run(click="pf_lim_save")
    assert h.load_limits(tmp_path)["max_sector_pct"] == 50.0
    assert stale in app.text("caption")                          # không lén xác nhận tiền

    app.fill("pf_lim_", cash_ok=True)
    app.run(click="pf_lim_save")
    assert stale not in app.text("caption")
    assert h.load_limits(tmp_path)["cash_million"] == 45.0
    assert app.checks()["Tiền mặt"]["Hiện tại"] == "31.0%"
    assert not app.has("pf_lim_.*_cash_ok")


def test_limits_are_saved_with_a_dated_history(tmp_path, monkeypatch):
    _book_of_three(tmp_path)
    app = App(monkeypatch, tmp_path).run()
    assert app.value("pf_lim_.*_cash_million") is None
    app.fill("pf_lim_", max_position_pct=70.0, nav_million=100.0, cash_million=0.0)
    app.run(click="pf_lim_save")
    assert json.loads(vs._SIZING_CONFIG.read_text())["max_position_pct"] == 70.0
    assert h.load_limits(tmp_path)["cash_million"] == 0.0         # 0 = có ghi, khác "chưa ghi"
    assert app.checks()["Mã lớn nhất"]["Ngưỡng bạn đặt"] == "70.0%"
    assert (app.checks()["Tiền mặt"]["Hiện tại"], app.checks()["Tiền mặt"]["Kết quả"]) == (
        "0.0%", "Thấp hơn ngưỡng")
    assert app.rows("Ngưỡng") == [
        {"Ngày": "24/12/2026", "Ngưỡng": "Mã lớn nhất (%)", "Cũ": "25.0", "Mới": "70.0"},
        {"Ngày": "24/12/2026", "Ngưỡng": "Vốn (triệu)", "Cũ": "chưa ghi", "Mới": "100.0"}]

    app.run(click="pf_lim_cash_clear")
    assert h.load_limits(tmp_path)["cash_million"] is None
    assert app.checks()["Tiền mặt"]["Hiện tại"] == "chưa biết"
    assert "pf_lim_cash_clear" not in app.buttons


def test_bad_limit_is_refused_and_nothing_is_written(tmp_path, monkeypatch):
    _book_of_three(tmp_path)
    app = App(monkeypatch, tmp_path).run()
    app.fill("pf_lim_", risk_pct=0.0, max_sector_pct=30.0)
    app.run(click="pf_lim_save")
    assert "Rủi ro mỗi lệnh (%) phải lớn hơn 0" in app.text("error")
    assert not (tmp_path / "_meta" / "holding_limits.json").exists()
    assert app.value("pf_lim_.*_max_sector_pct") == 30.0          # không bắt gõ lại


def test_saving_one_limit_keeps_what_the_other_machine_just_changed(tmp_path, monkeypatch):
    _book_of_three(tmp_path)
    app = App(monkeypatch, tmp_path).run()
    app.fill("pf_lim_", max_sector_pct=30.0)
    h.save_limits(tmp_path, positions=[], now=NOW, sizing={"risk_pct": 2.0}, min_cash_pct=10.0)
    app.run(click="pf_lim_save")
    assert h.load_sizing()["risk_pct"] == 2.0
    assert (h.load_limits(tmp_path)["max_sector_pct"], h.load_limits(tmp_path)["min_cash_pct"]) == (30.0, 10.0)


# ── Bán / Đã bán ─────────────────────────────────────────────────────────────

def _selling(monkeypatch, wh, *lots, pick=0, plans=None):
    _prices(wh, "SSI", 25.6)
    _seed(wh, *(lots or (_lot(),)), plans=plans)
    return App(monkeypatch, wh).run().set(pf_sell_select=pick)


def test_partial_sale_moves_shares_into_the_sales_book(tmp_path, monkeypatch):
    app = _selling(monkeypatch, tmp_path, _lot(), _lot(qty=300, day="2026-11-02"))
    assert app.value("pf_sell_0_.*_qty") == 1000                  # mặc định cả lô
    app.fill("pf_sell_0_", qty=400, price=24_800.0, reason="cắt lỗ")
    app.run(click="pf_sell_btn")
    assert [p["quantity"] for p in h.load_positions(tmp_path)] == [600, 300]
    (row,) = app.rows("Lãi/lỗ trước phí")
    assert row == {"Ngày bán": "24/12/2026", "Mã": "SSI", "Số lượng": "400", "Giá mua": "26,000",
                   "Giá bán": "24,800", "Lãi/lỗ trước phí": "-480,000", "%": "-4.62%",
                   "Lý do": "cắt lỗ"}
    assert "Đã ghi bán 400 cp SSI" in app.text("success")
    assert app.state["pf_sell_select"] is None and "pf_sell_btn" not in app.buttons
    assert "phần đã bán không còn trong đó" in app.text("caption")


def test_selling_everything_still_shows_the_result_and_drops_the_plan(tmp_path, monkeypatch):
    app = _selling(monkeypatch, tmp_path, plans={"SSI": _plan()})
    app.fill("pf_sell_0_", price=27_000.0, reason="chốt lời")
    app.run(click="pf_sell_btn")
    assert h.load_positions(tmp_path) == [] and h.load_plans(tmp_path) == {}
    assert "Đã ghi bán 1,000 cp SSI" in app.text("success")
    assert [r["Mã"] for r in app.rows("Lãi/lỗ trước phí")] == ["SSI"]
    assert "Chưa có vị thế nào" in app.text("info")
    assert app.has("pf_lim_.*_nav_million")                       # vẫn sửa được ngưỡng


@pytest.mark.parametrize("fields,said", [
    ({"price": 24_800.0}, "lý do"),
    ({"reason": "khác"}, "giá bán"),
    ({"price": 24.8, "reason": "khác"}, "giá bán 24.80 đồng lệch khoảng 1,000 lần"),
    ({"price": 24_800.0, "reason": "khác", "qty": 1001}, "từ 1 đến 1,000"),
    ({"price": 24_800.0, "reason": "khác", "date": date(2026, 12, 25)}, "tương lai"),
])
def test_sale_with_bad_input_writes_nothing(tmp_path, monkeypatch, fields, said):
    app = _selling(monkeypatch, tmp_path)
    app.fill("pf_sell_0_", **fields)
    app.run(click="pf_sell_btn")
    assert said in app.text("warning")
    assert h.load_positions(tmp_path) == [_lot()] and h.load_sales(tmp_path) == []
    assert app.state["pf_sell_select"] == 0


def test_sale_price_is_checked_against_the_lot_when_the_warehouse_has_no_price(tmp_path, monkeypatch):
    _seed(tmp_path, _lot("XYZ"))
    app = App(monkeypatch, tmp_path).run().set(pf_sell_select=0)
    app.fill("pf_sell_0_", price=24.8, reason="khác")
    app.run(click="pf_sell_btn")
    assert "giá bán 24.80 đồng" in app.text("warning") and "giá mua 26,000 đồng" in app.text("warning")
    assert h.load_sales(tmp_path) == []
    app.fill("pf_sell_0_", price=24_800.0)
    app.run(click="pf_sell_btn")
    assert [s["price"] for s in h.load_sales(tmp_path)] == [24_800.0]


def test_double_click_sells_once(tmp_path, monkeypatch):
    """Hai lô giống hệt: Streamlit gọi lại callback cũ thì lô thứ hai không được bán theo."""
    app = _selling(monkeypatch, tmp_path, _lot(), _lot())
    app.fill("pf_sell_0_", price=24_800.0, reason="cắt lỗ")
    callback, args, kwargs = app.buttons["pf_sell_btn"]
    values = dict(app.state)
    callback(*args, **kwargs)
    app.state.update({k: v for k, v in values.items() if k.startswith("pf_sell")})
    callback(*args, **kwargs)
    app.run()
    assert h.load_positions(tmp_path) == [_lot()] and len(h.load_sales(tmp_path)) == 1
    assert "xem bảng Đã bán" in app.text("error")
    callback(*args, **kwargs)                                     # ô nhập của lô cũ đã bị dọn
    assert h.load_positions(tmp_path) == [_lot()]


def test_sale_refuses_when_portfolio_changed_elsewhere(tmp_path, monkeypatch):
    app = _selling(monkeypatch, tmp_path)
    app.fill("pf_sell_0_", price=24_800.0, reason="cắt lỗ")
    h.save_positions(tmp_path, [_lot(qty=500)])
    app.run(click="pf_sell_btn")
    assert "vừa thay đổi" in app.text("error") and h.load_sales(tmp_path) == []
    assert app.state["pf_sell_select"] is None


def test_other_lot_starts_with_its_own_numbers(tmp_path, monkeypatch):
    app = _selling(monkeypatch, tmp_path, _lot(), _lot("SSI", 300, day="2026-11-02"))
    app.fill("pf_sell_0_", qty=400, price=24_800.0)
    app.set(pf_sell_select=1)
    assert app.value("pf_sell_1_.*_qty") == 300 and app.value("pf_sell_1_.*_price") == 0.0


def test_sale_across_a_bonus_issue_is_marked(tmp_path, monkeypatch):
    _events(("GMD", "2026-10-07", BONUS))
    _seed(tmp_path)
    h.save_sales(tmp_path, [
        h.make_sale(_lot("GMD", day="2026-09-23"), quantity=100, price=20_000.0, sell_date=d,
                    reason="khác", now=NOW) for d in ("2026-10-06", "2026-12-01")])
    app = App(monkeypatch, tmp_path).run()
    rows = app.rows("Lãi/lỗ trước phí")
    assert [r["Ngày bán"] for r in rows] == ["01/12/2026", "06/10/2026"]     # mới nhất trước
    assert [r["%"].startswith("⚠") for r in rows] == [True, False]
    assert "GMD (07/10)" in app.text("caption")


# ── Xoá vị thế: mức cắt của mã còn giữ phải được canh tiếp ───────────────────

def _deleting(monkeypatch, wh):
    """Lô 01/12 và lô 10/12, mức đặt 05/12, đóng cửa đã dưới mức; chọn xoá lô cũ."""
    _prices(wh, "SSI", 25.6, tail=23.0)
    _seed(wh, _lot(day="2026-12-01"), _lot(qty=500, day="2026-12-10"),
          plans={"SSI": _plan(set_on="2026-12-05", anchor=("2026-12-04", 25.6))})
    return App(monkeypatch, wh).run().set(pf_del_select=0)


def test_deleting_the_older_lot_keeps_the_stop_watched(tmp_path, monkeypatch):
    app = _deleting(monkeypatch, tmp_path)
    app.run(click="pf_del_btn")
    assert h.load_positions(tmp_path) == [_lot(qty=500, day="2026-12-10")]
    assert "dưới mức cắt lỗ 24.50" in app.plan_row("SSI")["Tình trạng"]
    assert app.text("warning", "error") == ""
    app.set(pf_del_select=0)
    app.run(click="pf_del_btn")                                   # hết lô: giữ kế hoạch để nhập lại
    assert h.load_positions(tmp_path) == [] and h.load_plans(tmp_path)["SSI"]["stop"] == 24_500.0


def test_delete_says_when_the_plan_could_not_follow(tmp_path, monkeypatch):
    app = _deleting(monkeypatch, tmp_path)
    _lock(monkeypatch, "holding_plans")
    app.run(click="pf_del_btn")
    assert len(h.load_positions(tmp_path)) == 1 and app.state["pf_del_select"] is None
    assert "chưa cập nhật được kế hoạch của SSI" in app.text("warning")


# ── File hỏng: khoá đúng khối đó, khối khác vẫn vẽ ───────────────────────────

@pytest.mark.parametrize("name", ["holding_plans", "holding_limits", "sizing_config", "sales_history"])
def test_corrupt_file_locks_only_its_own_block(tmp_path, monkeypatch, name):
    _prices(tmp_path, "SSI", 25.6)
    _seed(tmp_path, _lot())
    bad = tmp_path / "_meta" / f"{name}.json"
    bad.write_text("{hỏng", encoding="utf-8")
    app = App(monkeypatch, tmp_path).run()
    app.set(pf_plan_select="SSI", pf_sell_select=0)

    errors = [t for n, t in app.said if n == "error"]
    assert len(errors) == 1 and f"{name}.json" in errors[0]
    blocks = {"holding_plans": bool(app.rows("Tình trạng")) and "pf_plan_save" in app.buttons,
              "holding_limits": bool(app.rows("Kết quả")) and "pf_lim_save" in app.buttons,
              "sales_history": "pf_sell_btn" in app.buttons}
    broken = "holding_limits" if name == "sizing_config" else name
    assert blocks == {k: k != broken for k in blocks}
    assert app.has("pf_del_select")
    assert bad.read_text(encoding="utf-8") == "{hỏng"


def test_hand_edited_sale_row_does_not_break_the_page(tmp_path, monkeypatch):
    _prices(tmp_path, "SSI", 25.6)
    _seed(tmp_path, _lot())
    h.save_sales(tmp_path, [{"id": "x", "ticker": "SSI", "sell_date": "2026-12-01"}])
    app = App(monkeypatch, tmp_path).run()
    assert "sales_history.json" in app.text("error") and app.has("pf_del_select")


def test_add_with_a_stop_is_refused_while_the_plan_file_is_corrupt(tmp_path, monkeypatch):
    _prices(tmp_path, "SSI", 25.6)
    (tmp_path / "_meta" / "holding_plans.json").write_text("{hỏng", encoding="utf-8")
    app = App(monkeypatch, tmp_path).run()
    _add(app, pf_stop=24_500.0)
    assert h.load_positions(tmp_path) == [] and "file kế hoạch" in app.text("error")
    _add(app, pf_stop=0.0)                                        # không kèm mức thì vẫn thêm được
    assert len(h.load_positions(tmp_path)) == 1


def test_conflicted_copy_is_named(tmp_path, monkeypatch):
    app = App(monkeypatch, tmp_path).run()
    assert app.text("warning") == ""
    name = "holding_plans (PICHU's conflicted copy 2026-12-24).json"
    (tmp_path / "_meta" / name).write_text("{}")
    app.run()
    assert name in app.text("warning")


# ── Panel chiến lược: chỉ còn chỉ đường ─────────────────────────────────────

def test_strategy_panel_points_to_the_portfolio_page_for_limits(tmp_path, monkeypatch):
    import types

    import importlib
    st = _fake_streamlit()
    mem = _fake_memory()
    mem.open_recommendations = lambda *a, **k: [{
        "ticker": "SSI", "action": "buy", "entry_price": 25.0, "take_profit": 28.0, "cut_loss": 23.0,
        "horizon_days": 5, "created_at": "2026-12-23T18:00:00"}]
    monkeypatch.setitem(sys.modules, "streamlit", st)
    monkeypatch.setitem(sys.modules, "streamlit.components", types.ModuleType("c"))
    monkeypatch.setitem(sys.modules, "vnstock_memory", mem)
    monkeypatch.setattr(vs, "_load_history", lambda *a, **k: pd.DataFrame())
    vs._SIZING_CONFIG.write_text('{"nav_million": 500}')
    captions, keys, frames = [], [], []
    st.caption = lambda t, **k: captions.append(str(t))
    st.dataframe = lambda df, **k: frames.append(df)
    st.number_input = lambda label, value=0, key=None, **k: keys.append(key) or value
    st.button = lambda label, key=None, **k: keys.append(key) and False

    importlib.import_module("dashboard.brief_strategy_panel").render_strategy_panel()

    assert [c for c in captions if "Danh mục" in c and "ngưỡng" in c]
    assert not [k for k in keys if k and "sizing" in k]
    assert any("KL gợi ý" in f.columns for f in frames)           # phần gợi ý giữ nguyên


# ── Streamlit THẬT ───────────────────────────────────────────────────────────

_REAL_FLOWS = """
import json, sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0, sys.argv[1])
wh = Path(sys.argv[2])
from streamlit.testing.v1 import AppTest

def page(repo, warehouse):
    import sys
    from datetime import datetime
    from pathlib import Path
    if repo not in sys.path:
        sys.path.insert(0, repo)
    import vnstock_events, vnstock_strategy
    import dashboard.portfolio_panels as panels
    from dashboard.portfolio_tab import render_portfolio_tab
    panels._now = lambda: datetime(2026, 12, 24, 19, 0)
    vnstock_events._META = Path(warehouse)
    vnstock_strategy._SIZING_CONFIG = Path(warehouse) / "_meta" / "sizing_config.json"
    render_portfolio_tab(Path(warehouse))

at = AppTest.from_function(page, args=(sys.argv[1], str(wh)), default_timeout=120)

def run():
    at.run()
    assert not at.exception, at.exception
    return at

def one(kind, *parts):
    (w,) = [w for w in getattr(at, kind) if w.key and all(p in w.key for p in parts)]
    return w

def tables(col):
    return [d.value for d in at.dataframe if col in d.value.columns]

read = lambda name: json.loads((wh / "_meta" / f"{name}.json").read_text(encoding="utf-8"))
run()
# Thêm + mức cắt
one("text_input", "pf_ticker").set_value("SSI"); one("number_input", "pf_price").set_value(26000.0)
one("number_input", "pf_qty").set_value(1000); one("number_input", "pf_stop").set_value(24500.0)
one("text_input", "pf_reason").set_value("thung nen")
one("date_input", "pf_date").set_value(datetime(2026, 12, 1).date()); run()
one("button", "pf_add").click(); run()
assert read("portfolio")[0]["ticker"] == "SSI" and read("holding_plans")["plans"]["SSI"]["stop"] == 24500.0
assert one("number_input", "pf_stop").value == 0.0 and one("text_input", "pf_reason").value == ""
# Sửa kế hoạch
one("selectbox", "pf_plan_select").set_value("SSI"); run()
one("number_input", "pf_plan_SSI", "stop").set_value(24000.0)
one("checkbox", "pf_plan_SSI", "placed").check(); run()
one("button", "pf_plan_save").click(); run()
plan = read("holding_plans")["plans"]["SSI"]
assert (plan["stop"], plan["order_placed"], plan["order_on"]) == (24000.0, True, "2026-12-24"), plan
assert one("checkbox", "pf_plan_SSI", "placed").value is True
one("number_input", "pf_plan_SSI", "stop").set_value(23500.0); run()
one("button", "pf_plan_save").click(); run()
assert any("cũng phải sửa" in w.value for w in at.warning)
assert one("checkbox", "pf_plan_SSI", "placed").value is False
one("checkbox", "pf_plan_SSI", "placed").check(); run()
one("button", "pf_plan_save").click(); run()
assert read("holding_plans")["plans"]["SSI"]["order_qty"] == 1000
# Ngày mua ở tương lai bị từ chối; thêm lô thứ hai rồi xoá lô đầu thì mức cắt vẫn được canh
one("text_input", "pf_ticker").set_value("SSI"); one("number_input", "pf_price").set_value(26000.0)
one("number_input", "pf_qty").set_value(1500)
one("date_input", "pf_date").set_value(datetime(2026, 12, 25).date()); run()
one("button", "pf_add").click(); run()
assert any("ngày mua ở tương lai" in w.value for w in at.warning) and len(read("portfolio")) == 1
one("date_input", "pf_date").set_value(datetime(2026, 12, 24).date()); run()
one("button", "pf_add").click(); run()
plans = read("holding_plans"); plans["plans"]["SSI"]["set_on"] = "2026-12-23"
(wh / "_meta" / "holding_plans.json").write_text(json.dumps(plans), encoding="utf-8")
one("selectbox", "pf_del_select").set_value(0); run()
one("button", "pf_del_btn").click(); run()
(row,) = tables("Tình trạng")[0].to_dict("records")
assert len(read("portfolio")) == 1 and row["Mức cắt (nghìn)"] == "23.50", row
assert row["Lệnh ở CTCK"] == "Cần kiểm lại" and "số lượng đang giữ đã khác" in row["Tình trạng"], row
# Lưu ngưỡng, tiền mặt
assert one("number_input", "pf_lim", "cash_million").value is None
one("number_input", "pf_lim", "cash_million").set_value(5.0)
one("number_input", "pf_lim", "max_sector_pct").set_value(45.0); run()
one("button", "pf_lim_save").click(); run()
lim = read("holding_limits")
assert (lim["cash_million"], lim["max_sector_pct"], len(lim["changes"])) == (5.0, 45.0, 1), lim
assert tables("Kết quả") and tables("Ngưỡng")
one("button", "pf_lim_cash_clear").click(); run()
assert read("holding_limits")["cash_million"] is None
# Ghi bán hai lần cho hết
for qty in (400, 1100):
    one("selectbox", "pf_sell_select").set_value(0); run()
    one("number_input", "pf_sell_0", "qty").set_value(qty)
    one("number_input", "pf_sell_0", "price").set_value(24800.0)
    one("selectbox", "pf_sell_0", "reason").set_value("cắt lỗ"); run()
    one("button", "pf_sell_btn").click(); run()
    assert any("Đã ghi bán" in s.value for s in at.success)
assert read("portfolio") == [] and len(read("sales_history")["sales"]) == 2
assert read("holding_plans")["plans"] == {} and len(tables("Lãi/lỗ trước phí")[0]) == 2
print("OK")
"""


@needs("streamlit")
def test_main_flows_on_real_streamlit(tmp_path):
    """Tiến trình riêng: `test_dashboard.py` gắn MagicMock vào sys.modules["streamlit"]."""
    _prices(tmp_path, "SSI", 25.6)
    run = subprocess.run([sys.executable, "-c", _REAL_FLOWS, str(Path(__file__).resolve().parents[1]),
                          str(tmp_path)], capture_output=True, text=True, timeout=300, cwd=tmp_path)
    assert run.returncode == 0 and run.stdout.strip().endswith("OK"), run.stderr[-3000:]
