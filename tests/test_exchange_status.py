"""Cờ của Sở qua connector DNSE: đọc câu trả lời, mã đối chứng, một lượt mỗi tối, khung nhìn cho trang và
tin tối. Câu trả lời mẫu chép từ lượt gọi thật 24/12/2026; `collect` luôn là bản giả, mọi file ở tmp_path."""
from __future__ import annotations

import json
from datetime import date, datetime

import pytest

import vnstock_exchange_status as es
import vnstock_rollup as vr

NOW = datetime(2026, 12, 24, 18, 30)
DAY = "2026-12-24"
TOOL = "mcp__claude_ai_DNSE_MCP__price_get_session_detail"

WARNED = "Bị cảnh báo do vi phạm báo cáo tài chính"
LIMITED = "Bị hạn chế giao dịch"
HALTED = "Tạm ngưng giao dịch"


def _item(symbol, market="HOSE", at="2026-12-24T09:24:05+07:00", **flags):
    return {"boardId": "G1 (Lô chẵn)", "marketId": market, "referencePrice": 18.9, "symbol": symbol,
            "tradingTime": at, **flags}


ITEMS = [
    _item("DGC", symbolAdminStatusCode=WARNED),
    _item("HVN", symbolAdminStatusCode=WARNED),
    _item("DRH", symbolAdminStatusCode=LIMITED, symbolTradingSanctionStatusCode=HALTED,
          symbolTradingMethodStatusCode="Giao dịch đặc biệt sau thời gian bị ngừng giao dịch"),
    _item("POM", "UPCoM", symbolAdminStatusCode=LIMITED,
          symbolTradingSanctionStatusCode="Ngưng giao dịch do bị hạn chế",
          warning="Chỉ giao dịch vào thứ 6 hàng tuần"),
    _item("HPG"),
    _item("SHS", "HNX", symbolTradingSanctionStatusCode=HALTED),
    _item("PSH", "UPCoM", at="2026-10-29T00:33:57+07:00", symbolTradingSanctionStatusCode=HALTED),
    _item("E1VFVN30"),
]


class DNSE:
    """Connector giả: trả đúng các mã được hỏi, mã không có thì vào `not_found`."""

    def __init__(self, items=ITEMS, *, text=None, is_error=False, err=None, info=None, silent=False):
        self.items = {i["symbol"]: i for i in items}
        self.text, self.is_error, self.err = text, is_error, err
        self.info, self.silent = info or {}, silent
        self.calls: list = []

    def __call__(self, user, system, allowed):
        name, _, args = user.splitlines()[-1].partition(" ")
        symbols = json.loads(args)["symbols"]
        self.calls.append({"tool": name, "symbols": symbols, "allowed": allowed})
        if self.silent:
            return [], self.err, self.info
        text = self.text or json.dumps({"data": {
            "items": [self.items[s] for s in symbols if s in self.items],
            "not_found": [s for s in symbols if s not in self.items]}}, ensure_ascii=False)
        return ([{"id": "1", "name": name, "input": {"symbols": symbols}, "text": text,
                  "is_error": self.is_error}], self.err, self.info)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv(es.ENV_SWITCH, "1")
    monkeypatch.delenv(es.ENV_SERVER, raising=False)
    monkeypatch.setattr(vr, "READ_BACKOFF", 0)


def _write(wh, name, payload):
    (wh / "_meta").mkdir(exist_ok=True)
    (wh / "_meta" / name).write_text(
        payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")


def _held(wh, *tickers):
    _write(wh, "portfolio.json", [{"ticker": t, "quantity": 100, "buy_price": 20000.0,
                                   "buy_date": "2026-10-02"} for t in tickers])


def _watch(wh, *tickers):
    _write(wh, "watchlist.json", {"tickers": list(tickers)})


def _state(wh):
    return json.loads((wh / "_meta" / "exchange_status.json").read_text(encoding="utf-8"))


@pytest.fixture()
def wh(tmp_path):
    """Kho đã probe đạt, đang giữ HPG và theo dõi POM."""
    _held(tmp_path, "HPG")
    _watch(tmp_path, "POM")
    ok, _ = es.probe(tmp_path, NOW, collect=DNSE())
    assert ok
    return tmp_path


# ── Lượt gọi ─────────────────────────────────────────────────────────────────

def test_one_call_one_tool_controls_first_then_held_then_watchlist(wh):
    _held(wh, "SHS", "HPG", "SHS")
    _watch(wh, "HPG", "POM", "DGC")
    dnse = DNSE()
    es.refresh(wh, NOW, collect=dnse)
    assert dnse.calls == [{"tool": TOOL, "allowed": [TOOL],
                           "symbols": ["DGC", "HVN", "DRH", "SHS", "HPG", "POM"]}]


def test_server_name_comes_from_env(wh, monkeypatch):
    monkeypatch.setenv(es.ENV_SERVER, "DNSE_MCP")
    dnse = DNSE()
    es.refresh(wh, NOW, collect=dnse)
    assert dnse.calls[0]["allowed"] == ["mcp__DNSE_MCP__price_get_session_detail"]


def test_system_prompt_is_safe_for_the_windows_shim():
    system, user = es.build_prompt(["HPG"], TOOL)
    assert not set('|<>%"\n') & set(system)
    assert TOOL in user and '{"symbols": ["HPG"]}' in user


def test_at_most_twenty_symbols_and_the_rest_is_listed(wh):
    held = [f"A{i:02d}" for i in range(12)]
    watch = [f"B{i:02d}" for i in range(8)]
    _held(wh, *held)
    _watch(wh, *watch)
    dnse = DNSE(ITEMS + [_item(t) for t in held + watch])
    st = es.refresh(wh, NOW, collect=dnse)
    assert len(dnse.calls) == 1 and len(dnse.calls[0]["symbols"]) == 20
    assert set(held) <= set(dnse.calls[0]["symbols"])          # đang giữ được ưu tiên
    assert st["skipped"] == ["B05", "B06", "B07"] and st["status"] == "partial"
    row = es.view(wh, ["B07"], DAY)["rows"]["B07"]
    assert row["known"] is False and "17 mã" in row["why"]


# ── Đọc câu trả lời ──────────────────────────────────────────────────────────

def test_flags_are_copied_word_for_word_and_no_flag_carries_its_date(wh):
    _held(wh, "HPG", "DGC", "DRH", "E1VFVN30")
    st = es.refresh(wh, NOW, collect=DNSE())
    assert st["status"] == "ok" and st["session"] == DAY and st["error"] is None
    assert _state(wh)["tickers"]["DRH"] == {
        "admin": LIMITED, "sanction": HALTED, "warning": None, "market": "HOSE", "session": DAY,
        "method": "Giao dịch đặc biệt sau thời gian bị ngừng giao dịch", "as_of": DAY}
    rows = es.view(wh, ["DGC", "DRH", "HPG", "E1VFVN30"], date(2026, 12, 24))["rows"]
    assert rows["DGC"] == {"known": True, "label": WARNED, "as_of": DAY, "why": ""}
    assert rows["DRH"]["label"] == f"{LIMITED}; {HALTED}"
    assert rows["HPG"] == {"known": True, "label": "", "as_of": DAY, "why": ""}
    assert rows["E1VFVN30"]["known"] is True


def test_suspended_ticker_keeps_its_flag_with_the_old_trading_date(wh):
    _held(wh, "PSH")
    es.refresh(wh, NOW, collect=DNSE())
    assert es.view(wh, ["PSH"], DAY)["rows"]["PSH"] == {
        "known": True, "label": HALTED, "as_of": "2026-10-29", "why": ""}


def test_unknown_ticker_and_dropped_ticker_are_not_clean(wh):
    _held(wh, "ZZZ9", "HPG", "FPT", "M@N")

    class Drops(DNSE):
        def __call__(self, user, system, allowed):
            ex, err, info = super().__call__(user, system, allowed)
            body = json.loads(ex[0]["text"])
            body["data"]["not_found"].remove("FPT")            # không ở items, không ở not_found
            ex[0]["text"] = json.dumps(body)
            return ex, err, info
    dnse = Drops()
    st = es.refresh(wh, NOW, collect=dnse)
    assert "M@N" not in dnse.calls[0]["symbols"]
    assert st["status"] == "partial" and set(st["unknown"]) == {"ZZZ9", "FPT", "M@N"}
    rows = es.view(wh, ["ZZZ9", "FPT", "M@N", "HPG"], DAY)["rows"]
    assert [rows[t]["known"] for t in ("ZZZ9", "FPT", "M@N", "HPG")] == [False, False, False, True]
    assert all(rows[t]["why"] and rows[t]["label"] == "" for t in ("ZZZ9", "FPT", "M@N"))


def test_unflagged_row_without_a_date_is_unknown(wh):
    bare = {"symbol": "HPG", "marketId": "HOSE"}
    st = es.refresh(wh, NOW, collect=DNSE(ITEMS[:4] + [bare]))
    assert "HPG" in st["unknown"] and es.view(wh, ["HPG"], DAY)["rows"]["HPG"]["known"] is False


def test_no_flag_on_any_control_means_nothing_was_checked(wh):
    """Nguồn bỏ trường cảnh báo: DRH còn chữ ở trường khác cũng không cứu được lượt này."""
    clean = [_item("DGC"), _item("HVN"), _item("DRH", symbolTradingSanctionStatusCode=HALTED),
             _item("HPG"), _item("POM")]
    st = es.refresh(wh, NOW, collect=DNSE(clean))
    assert st["status"] == "error" and "DGC, HVN, DRH" in st["error"]
    v = es.view(wh, ["HPG", "POM"], DAY)
    assert v["active"] is True and v["error"] == st["error"]
    assert not any(r["known"] for r in v["rows"].values())


def test_one_flagged_control_is_enough(wh):
    items = [_item("DGC"), _item("HVN", symbolAdminStatusCode=WARNED), _item("HPG"), _item("POM")]
    es.refresh(wh, NOW, collect=DNSE(items))
    assert es.view(wh, ["HPG"], DAY)["rows"]["HPG"]["known"] is True


@pytest.mark.parametrize("dnse,words", [
    (DNSE(silent=True, err="không có lượt gọi tool nào trả kết quả"), "claude.ai DNSE MCP"),
    (DNSE(text="Error: Needs authentication", is_error=True), "Needs authentication"),
    (DNSE(text="xin lỗi, tôi không đọc được"), "xin lỗi"),
    (DNSE(text='{"data": null}'), "không đọc được"),
    (DNSE(items=[]), "DGC, HVN, DRH"),
])
def test_failed_call_keeps_last_known_rows_and_says_why(wh, dnse, words):
    _watch(wh, "DGC")
    es.refresh(wh, NOW, collect=DNSE())
    before = _state(wh)["tickers"]
    st = es.refresh(wh, datetime(2026, 12, 29, 18, 30), collect=dnse)
    assert st["status"] == "error" and words in st["error"]
    saved = _state(wh)
    assert saved["tickers"] == before and saved["session"] == "2026-12-29"
    assert saved["probe_ok_at"]                                 # hỏng một tối không tắt bước đêm
    row = es.view(wh, ["DGC"], "2026-12-29")["rows"]["DGC"]
    assert row["known"] is False and row["label"] == ""
    assert "24/12" in row["why"] and WARNED in row["why"]


# ── Nhãn ─────────────────────────────────────────────────────────────────────

def test_hnx_move_halt_is_not_a_flag_but_is_one_from_the_first_hose_day():
    shs = {"sanction": HALTED}
    assert es.label("SHS", shs, date(2026, 12, 24)) == ""
    assert es.label("SHS", shs, date(2026, 12, 28)) == HALTED
    assert es.label("DRH", shs, date(2026, 12, 24)) == HALTED      # không thuộc đợt chuyển sàn
    assert es.label("SHS", {"admin": WARNED, "sanction": HALTED}, date(2026, 12, 25)) == WARNED


def test_the_hnx_halt_is_judged_by_the_day_of_the_answer_not_of_the_session(wh):
    """10:30 ngày 24/12 phiên phủ còn là 23/12, nhưng câu trả lời đã là của ngày nghỉ chuyển sàn."""
    _held(wh, "SHS")
    es.refresh(wh, datetime(2026, 12, 24, 10, 30), collect=DNSE())
    assert es.view(wh, ["SHS"], "2026-12-23")["rows"]["SHS"] == {
        "known": True, "label": "", "as_of": DAY, "why": ""}
    before = {"sanction": HALTED, "as_of": "2026-10-29"}                # tạm ngưng thật từ trước đợt chuyển
    assert es.label("SHS", before, date(2026, 12, 24)) == HALTED
    assert es.label("SHS", {**before, "as_of": None}, date(2026, 12, 24)) == ""


@pytest.mark.parametrize("seen", ["2026-12-24", "2026-12-25"])
def test_a_ticker_still_halted_after_the_move_is_flagged_even_with_an_old_answer_date(seen):
    """DNSE giữ ngày cũ cho mã đang ngưng (PSH ghi 29/10): từ 28/12 mà còn ngưng thì là ngưng thật."""
    stuck = {"sanction": HALTED, "as_of": seen}
    assert es.label("SHS", stuck, date(2026, 12, 25)) == ""
    assert es.label("SHS", stuck, date(2026, 12, 28)) == HALTED
    assert es.label("SHS", stuck, date(2026, 12, 30)) == HALTED


def test_weekly_trading_schedule_does_not_flip_the_label():
    off_day = {"admin": LIMITED, "sanction": "Ngưng giao dịch do bị hạn chế",
               "warning": "Chỉ giao dịch vào thứ 6 hàng tuần"}
    assert es.label("POM", off_day, date(2026, 12, 24)) == LIMITED
    assert es.label("POM", {"admin": LIMITED}, date(2026, 12, 25)) == LIMITED


# ── Một lượt mỗi tối ─────────────────────────────────────────────────────────

def test_same_session_runs_once_unless_forced_or_a_ticker_is_new(wh):
    dnse = DNSE()
    es.refresh(wh, NOW, collect=dnse)
    # chạy bù sáng hôm sau vẫn là phiên 24/12
    assert es.refresh(wh, datetime(2026, 12, 25, 8, 20), collect=dnse)["status"] == "skipped"
    assert len(dnse.calls) == 1
    es.refresh(wh, NOW, force=True, collect=dnse)
    assert len(dnse.calls) == 2
    _held(wh, "HPG", "PSH")
    es.refresh(wh, NOW, collect=dnse)
    assert len(dnse.calls) == 3
    es.refresh(wh, datetime(2026, 12, 25, 18, 30), collect=dnse)
    assert len(dnse.calls) == 4


def test_failed_session_is_tried_again_and_unknown_ticker_is_not(wh):
    es.refresh(wh, NOW, collect=DNSE(silent=True, err="hỏng"))
    dnse = DNSE()
    assert es.refresh(wh, NOW, collect=dnse)["status"] == "ok"
    _held(wh, "ZZZ9")
    es.refresh(wh, NOW, collect=dnse)
    assert es.refresh(wh, NOW, collect=dnse)["status"] == "skipped" and len(dnse.calls) == 2


def test_only_an_invalid_name_makes_no_call_and_is_unknown(wh):
    _held(wh, "M@N")
    _watch(wh)
    dnse = DNSE()
    assert es.refresh(wh, NOW, collect=dnse)["status"] == "partial" and dnse.calls == []
    assert es.view(wh, ["M@N"], DAY)["rows"]["M@N"]["why"] == "mã không hợp lệ"


def test_no_ticker_makes_no_call(wh):
    _held(wh)
    _watch(wh)
    dnse = DNSE()
    assert es.refresh(wh, NOW, collect=dnse)["status"] == "skipped" and dnse.calls == []


def test_unreadable_portfolio_is_reported_and_watchlist_still_checked(wh):
    _write(wh, "portfolio.json", "{hỏng")
    st = es.refresh(wh, NOW, collect=DNSE())
    assert st["status"] == "partial" and "danh mục" in st["error"]
    v = es.view(wh, ["HPG", "POM"], DAY)
    assert "danh mục" in v["error"]
    assert v["rows"]["POM"]["known"] is True and v["rows"]["HPG"]["known"] is False


def test_unreadable_portfolio_and_empty_watchlist_is_an_error_not_an_empty_list(wh):
    _write(wh, "portfolio.json", "{hỏng")
    _watch(wh)
    res = es.refresh(wh, NOW, collect=DNSE())
    assert res["status"] == "error" and "danh mục" in res["error"]
    assert "danh mục" in es.view(wh, ["HPG"], DAY)["error"]


def test_machine_without_the_cli_leaves_the_shared_file_alone(wh):
    before = _state(wh)
    res = es.refresh(wh, NOW, collect=DNSE(silent=True, err="không tìm thấy", info={"no_exe": True}))
    assert res["status"] == "skipped" and _state(wh) == before


# ── Bật bằng probe · công tắc ────────────────────────────────────────────────

def test_night_step_is_off_until_a_probe_passes(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(es, "WAREHOUSE", tmp_path)
    _held(tmp_path, "HPG")
    dnse = DNSE()
    monkeypatch.setattr(es, "_collect", dnse)
    assert es.main(["--refresh"]) == 0
    out = capsys.readouterr().out
    assert "run.py exchange-status --probe" in out and "DESKTOP" in out
    assert dnse.calls == [] and not (tmp_path / "_meta" / "exchange_status.json").exists()
    v = es.view(tmp_path, ["HPG"], DAY)
    assert v["active"] is False and v["rows"]["HPG"]["known"] is False

    assert es.main(["--probe"]) == 0
    out = capsys.readouterr().out
    assert "claude.ai DNSE MCP" in out and WARNED in out and "HPG" in out
    assert dnse.calls[0]["symbols"] == ["DGC", "HVN", "DRH", "HPG"]
    v = es.view(tmp_path, ["HPG"], DAY)
    assert v["active"] is True and v["rows"]["HPG"]["known"] is False    # probe không thay lượt đêm
    assert "24/12" in v["error"]

    assert es.main(["--refresh"]) == 0
    assert len(dnse.calls) == 2


@pytest.mark.parametrize("dnse", [
    DNSE(silent=True, err="máy này không có lệnh", info={"no_exe": True}),
    DNSE(silent=True, err="không có lượt gọi tool nào trả kết quả"),
    DNSE([_item(t) for t in ("DGC", "HVN", "DRH", "HPG")]),
    DNSE(ITEMS[:3]),                                                     # thiếu HPG
])
def test_failed_probe_returns_1_with_a_reason_and_writes_nothing(tmp_path, monkeypatch, capsys, dnse):
    monkeypatch.setattr(es, "WAREHOUSE", tmp_path)
    monkeypatch.setattr(es, "_collect", dnse)
    assert es.main(["--probe"]) == 1
    assert "Chưa đạt" in capsys.readouterr().out
    assert not (tmp_path / "_meta" / "exchange_status.json").exists()


def test_probe_keeps_the_rows_already_stored(wh):
    es.refresh(wh, NOW, collect=DNSE())
    before = _state(wh)
    es.probe(wh, datetime(2026, 12, 29, 9, 0), collect=DNSE())
    assert _state(wh) == {**before, "probe_ok_at": "2026-12-29T09:00:00"}


def test_kill_switch_stops_calls_writes_and_the_view(wh, monkeypatch):
    before = _state(wh)
    monkeypatch.setenv(es.ENV_SWITCH, "0")
    dnse = DNSE()
    assert es.refresh(wh, NOW, force=True, collect=dnse)["status"] == "disabled"
    assert es.probe(wh, NOW, collect=dnse)[0] is False
    assert dnse.calls == [] and _state(wh) == before
    assert es.view(wh, ["HPG"], DAY)["active"] is False


def test_connector_failure_exits_1_and_never_2(wh, monkeypatch, capsys):
    monkeypatch.setattr(es, "WAREHOUSE", wh)
    monkeypatch.setattr(es, "_collect", DNSE(silent=True, err="hỏng"))
    assert es.main(["--force"]) == 1
    assert "claude.ai DNSE MCP" in capsys.readouterr().out


# ── Khung nhìn · file trạng thái hỏng ────────────────────────────────────────

@pytest.mark.parametrize("text", ["{hỏng", "[]", '{"probe_ok_at": "x", "tickers": {"HPG": 3}}'])
def test_corrupt_state_is_loud_and_only_a_probe_replaces_it(wh, text):
    _write(wh, "exchange_status.json", text)
    v = es.view(wh, ["HPG"], DAY)
    assert v["active"] is True and "exchange_status.json" in v["error"]
    assert v["rows"]["HPG"]["known"] is False and v["rows"]["HPG"]["why"]
    dnse = DNSE()
    assert es.refresh(wh, NOW, collect=dnse)["status"] == "error" and dnse.calls == []
    assert (wh / "_meta" / "exchange_status.json").read_text(encoding="utf-8") == text
    assert es.probe(wh, NOW, collect=DNSE())[0] is True
    assert es.refresh(wh, NOW, collect=dnse)["status"] == "ok"


def test_probe_does_not_overwrite_a_state_file_that_is_only_locked(wh, monkeypatch):
    es.refresh(wh, NOW, collect=DNSE())
    before = _state(wh)

    def locked(path):
        raise PermissionError("Dropbox đang giữ file")
    monkeypatch.setattr(es, "_read_state", locked)
    ok, text = es.probe(wh, NOW, collect=DNSE())
    assert ok is False and "exchange_status.json" in text and _state(wh) == before


def test_view_of_a_later_session_does_not_reuse_the_old_answer(wh):
    _watch(wh, "DGC")
    es.refresh(wh, NOW, collect=DNSE())
    v = es.view(wh, ["DGC", "HPG"], date(2026, 12, 25))
    assert "25/12" in v["error"]
    assert not v["rows"]["DGC"]["known"] and WARNED in v["rows"]["DGC"]["why"]
    assert not v["rows"]["HPG"]["known"] and "không có cờ" in v["rows"]["HPG"]["why"]


def test_ticker_bought_after_the_run_is_unknown(wh):
    es.refresh(wh, NOW, collect=DNSE())
    v = es.view(wh, ["FPT"], DAY)
    assert v["error"] is None and v["rows"]["FPT"]["known"] is False and v["rows"]["FPT"]["why"]


def test_show_prints_flags_and_reasons(wh, monkeypatch, capsys):
    monkeypatch.setattr(es, "WAREHOUSE", wh)
    _held(wh, "HPG", "ZZZ9")
    es.refresh(wh, NOW, collect=DNSE())
    assert es.main(["--show"]) == 0
    out = capsys.readouterr().out
    assert WARNED in out and "Chỉ giao dịch vào thứ 6 hàng tuần" in out
    assert "ZZZ9" in out and "không có cờ" in out


def test_dry_run_prints_the_call_and_makes_none(wh, monkeypatch, capsys):
    monkeypatch.setattr(es, "WAREHOUSE", wh)
    dnse = DNSE()
    monkeypatch.setattr(es, "_collect", dnse)
    assert es.main(["--dry-run"]) == 0
    assert '["DGC", "HVN", "DRH", "HPG", "POM"]' in capsys.readouterr().out and dnse.calls == []
