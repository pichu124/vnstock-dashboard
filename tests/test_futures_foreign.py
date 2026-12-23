"""U88 (15/10): vị thế ròng khối ngoại HĐTL VN30 — kho + seed + lượt SSI MCP, số vị thế/chuỗi,
mục 📑 trong brief (dòng code + guard qua CẢ chuỗi), badge doctor, bước pipeline.

Kho tạm qua conftest `_futures_foreign_hermetic`; MCP luôn là `collect` giả."""
from __future__ import annotations

import json
from datetime import date, datetime
from types import SimpleNamespace

import pytest

import vnstock_futures_foreign as ff
from tests.conftest import needs
import vnstock_futures_foreign_view as fv


@pytest.fixture()
def seeded():
    ff.seed()
    return ff.load()


# ── Mã hợp đồng · lịch đáo hạn · kế hoạch gọi ───────────────────────────────

@pytest.mark.parametrize("y,m,code", [(2024, 10, "41I1EA000"), (2025, 7, "41I1F7000"),
                                      (2026, 10, "41I1GA000"), (2026, 12, "41I1GC000"),
                                      (2027, 3, "41I1H3000")])
def test_krx_codes_match_the_ones_ssi_returned(y, m, code):
    """Mã đo được 15/10 trong phiên cloud (thư mục raw của seed)."""
    assert ff.krx_symbol(y, m) == code
    assert ff.symbol_contract(code) == ff.contract_name(y, m)


def test_old_names_and_junk_symbols():
    assert ff.symbol_contract("vn30f2412") == "VN30F2412"
    assert ff.symbol_contract("SSI") is None and ff.symbol_contract("41I1GA001") is None


def test_third_thursday_and_candidates():
    assert ff.third_thursday(2026, 10) == date(2026, 10, 15)
    assert ff.third_thursday(2026, 2) == date(2026, 2, 19)        # luật; Tết lùi về 13/02 (dữ liệu)
    assert ff.candidates(date(2026, 10, 16), date(2026, 10, 9)) == [
        "VN30F2610", "VN30F2611", "VN30F2612", "VN30F2703", "VN30F2706"]
    # kho hở từ tháng 7 ⇒ thêm các hợp đồng đã đáo hạn sau mốc đó
    assert ff.candidates(date(2026, 10, 16), date(2026, 7, 1))[:3] == ["VN30F2607", "VN30F2608", "VN30F2609"]


def test_plan_daily_is_small_and_gap_plan_pages():
    plan = ff.plan_refresh(date(2026, 10, 16), date(2026, 10, 15), "P__")
    assert len(plan) == 5 and {p["tool"] for p in plan} == {"P__" + ff.T_DAILY}
    assert {p["input"]["range"] for p in plan} == {"3m"}
    assert all(ff.PAGE_MIN <= p["input"]["pageSize"] <= ff.PAGE_MAX for p in plan)
    big = ff.plan_refresh(date(2026, 10, 16), date(2026, 4, 1), "P__")
    assert max(p["input"]["pageIndex"] for p in big) > 1 and big[0]["input"]["range"] == "1y"
    assert all(p["input"]["pageSize"] == ff.PAGE_MAX for p in big)
    system, user = ff.build_prompt(plan)
    assert not any(ch in system for ch in "\n|<>%")              # shim .cmd trên Windows
    assert "41I1GA000" in user and "select:P__" + ff.T_DAILY in user


# ── Đọc kết quả tool ────────────────────────────────────────────────────────

def _row(d, sym="41I1GA000", buy="10", sell="4", close="1840.5", vol="1000", adj="1840.5"):
    r = {"symbol": sym, "trading_date": d, "close": close, "volume": vol, "close_price_adjusted": adj}
    if buy is not None:
        r["foreign_buy_volume_total"] = buy
    if sell is not None:
        r["foreign_sell_volume_total"] = sell
    return r


def _payload(rows):
    return json.dumps({"status": "ok", "data": {"stocks": rows}, "error": None, "meta": {}})


def test_parse_rows_dedupes_flags_and_skips_other_symbols():
    text = _payload([_row("15/10/2026"), _row("15/10/2026", adj="0", buy="999"),
                     _row("14/10/2026", buy=None), _row("13/10/2026", buy=None, sell=None),
                     _row("12/10/2026", sym="41I1GB000")])
    rows, err = ff.parse_rows(text, "41I1GA000")
    assert err is None and [r["date"] for r in rows] == ["2026-10-15", "2026-10-14", "2026-10-13"]
    assert rows[0] == {"date": "2026-10-15", "contract": "VN30F2610", "symbol": "41I1GA000", "buy": 10,
                       "sell": 4, "close": 1840.5, "volume": 1000, "ff": "ok"}
    assert [r["ff"] for r in rows] == ["ok", "partial", "none"]


def test_parse_rows_errors_and_empty():
    assert ff.parse_rows(_payload([]), "41I1GA000") == ([], None)     # chưa niêm yết: không lỗi
    rows, err = ff.parse_rows(json.dumps({"status": "error", "error": "toDate ngoài khoảng"}), "X")
    assert rows == [] and "toDate ngoài khoảng" in err
    rows, err = ff.parse_rows("Error: result exceeds maximum allowed tokens", "X")
    assert rows == [] and err.startswith("không đọc được kết quả")


def test_rows_from_exchanges_matches_plan_by_symbol_and_page():
    plan = ff.plan_refresh(date(2026, 10, 16), date(2026, 10, 15), "P__")
    ex = [{"name": "P__" + ff.T_DAILY, "input": {"symbol": "41I1GA000", "range": "3m", "pageSize": 14,
                                                  "pageIndex": 1},
           "text": _payload([_row("15/10/2026")]), "is_error": False},
          {"name": "P__" + ff.T_DAILY, "input": {"symbol": "41I1GB000", "pageIndex": 1},
           "text": "MCP error -32000", "is_error": True}]
    rows, errors = ff.rows_from_exchanges(plan, ex)
    assert [r["contract"] for r in rows] == ["VN30F2610"]
    assert errors["VN30F2611"] == "MCP error -32000"
    assert errors["VN30F2612"] == "model không gọi tool này"



def _wrapped_source_error(code, message):
    """Lỗi y dạng connector SSI trả 08/12 (VN30F2706): vỏ HTTP bọc JSON-RPC bọc JSON của nguồn."""
    inner = json.dumps({"status": "error", "data": None, "error": {"code": code, "message": message}})
    return "Error POSTing to endpoint: " + json.dumps({"result": {"content": [{"type": "text", "text": inner}]}})


def test_wrapped_tool_error_keeps_the_source_code_not_the_http_shell():
    """08/12: cắt 160 ký tự đầu chỉ còn vỏ '…"error":{"cod…' — mất đúng phần cần đọc."""
    plan = ff.plan_refresh(date(2026, 12, 8), date(2026, 12, 5), "P__")[:1]
    sym = plan[0]["input"]["symbol"]
    ex = [{"name": "P__" + ff.T_DAILY, "input": {"symbol": sym, "pageIndex": 1}, "is_error": True,
           "text": _wrapped_source_error("ERR_UPSTREAM_TIMEOUT", "upstream timed out after 30s")}]
    _, errors = ff.rows_from_exchanges(plan, ex)
    msg = errors[plan[0]["contract"]]
    assert "ERR_UPSTREAM_TIMEOUT" in msg and "upstream timed out after 30s" in msg
    assert "POSTing" not in msg



def test_real_ssi_rate_limit_error_in_its_sse_shell_is_read():
    """Chuỗi THẬT connector SSI trả 08/12 (phiên cloud, gọi 5 mã liền): vỏ SSE 'event: message /
    data: {jsonrpc…}' — nghi chính là lỗi của VN30F2706 cùng ngày (6 lượt gọi dồn một phiên)."""
    inner = ('{"status":"error","data":null,"error":{"code":"RATE_LIMITED","message":"Rate limit '
             'exceeded","retryAfterSeconds":1},"meta":{"asOfUtc":"2026-12-08T14:40:09.0771000\\u002B00:00",'
             '"nextCursor":null}}')
    text = ("Error POSTing to endpoint: event: message\ndata: "
            + json.dumps({"jsonrpc": "2.0", "id": 8, "result": {"content": [{"type": "text", "text": inner}],
                                                                "isError": True}}))
    assert ff.tool_error_text(text) == "RATE_LIMITED: Rate limit exceeded"

def test_tool_error_text_falls_back_to_the_raw_text_with_a_cap():
    assert ff.tool_error_text("MCP error -32000") == "MCP error -32000"
    assert ff.tool_error_text("Error POSTing to endpoint: {broken") == "Error POSTing to endpoint: {broken"
    long = "x " * 1000
    assert 0 < len(ff.tool_error_text(long)) <= ff.ERR_CAP
    assert ff.tool_error_text(None) == ""


def test_parse_rows_reads_an_object_error_as_code_and_message():
    text = json.dumps({"status": "error", "data": None,
                       "error": {"code": "E404", "message": "symbol not found"}})
    rows, err = ff.parse_rows(text, "41I1GA000")
    assert rows == [] and err == "nguồn báo lỗi: E404: symbol not found"

# ── Kho ─────────────────────────────────────────────────────────────────────

def _r(d, c="VN30F2610", buy=10, sell=4, ff_="ok"):
    return {"date": d, "contract": c, "symbol": "41I1GA000", "buy": buy, "sell": sell,
            "close": 1840.0, "volume": 1000, "ff": ff_}


def test_merge_newer_wins_but_never_drops_foreign_fields():
    df = ff.merge(ff._empty(), [_r("2026-10-15")], source="a", fetched_at="2026-10-15T18:00:00")
    df = ff.merge(df, [_r("2026-10-15", buy=None, sell=None, ff_="none"), _r("2026-10-14", buy=7)],
                  source="b", fetched_at="2026-10-16T18:00:00")
    got = df.set_index("date")
    assert got.at["2026-10-15", "buy"] == 10 and got.at["2026-10-15", "source"] == "a"
    df = ff.merge(df, [_r("2026-10-15", buy=12)], source="c", fetched_at="2026-10-17T18:00:00")
    assert df.set_index("date").at["2026-10-15", "buy"] == 12


def test_load_merges_dropbox_conflicted_copy(tmp_path):
    ff.save(ff.merge(ff._empty(), [_r("2026-10-15")], source="a", fetched_at="2026-10-15T18:00:00"), tmp_path)
    other = ff.merge(ff._empty(), [_r("2026-10-15", buy=50), _r("2026-10-16")], source="b",
                     fetched_at="2026-10-16T18:00:00")
    other.to_parquet(tmp_path / "foreign_contracts (PICHU's conflicted copy).parquet", index=False)
    df = ff.load(tmp_path)
    assert list(df["date"]) == ["2026-10-15", "2026-10-16"] and df["buy"].iloc[0] == 50
    assert ff.conflicted_files(tmp_path) == ["foreign_contracts (PICHU's conflicted copy).parquet"]


def test_seed_file_loads_28_contracts_and_is_idempotent(seeded):
    assert len(seeded) == 2230 and seeded["contract"].nunique() == 28
    assert seeded["date"].max() == "2026-10-15" and set(seeded["source"]) == {"ssi-seed"}
    assert ff.seed()["rows"] == 0


# ── Lượt refresh (MCP giả) ──────────────────────────────────────────────────

def _fake_collect(calls, day="16/10/2026"):
    def collect(user, system, allowed):
        calls.append(user)
        ex = []
        for line in user.splitlines()[2:]:
            tool, _, args = line.split(" ", 1)[1].partition(" ")
            inp = json.loads(args)
            ex.append({"name": tool, "input": inp, "is_error": False,
                       "text": _payload([_row(day, sym=inp["symbol"], buy="100", sell="40")])})
        return ex, None, {"model": "m", "cost_usd": 0.05, "elapsed_s": 30}
    return collect


def test_refresh_seeds_empty_store_then_fetches_the_missing_session():
    calls = []
    res = ff.refresh(datetime(2026, 10, 16, 18, 30), collect=_fake_collect(calls),
                     expect=date(2026, 10, 16))
    assert res["seeded"]["rows"] == 2230 and res["status"] == "ok" and len(calls) == 1
    df = ff.load()
    assert df["date"].max() == "2026-10-16" and len(df[df["date"] == "2026-10-16"]) == 5
    st = ff.read_status()
    assert st["status"] == "ok" and st["last_date"] == "2026-10-16" and st["machine"]
    # đã có phiên phủ ⇒ không gọi lại; --force thì gọi
    assert ff.refresh(datetime(2026, 10, 16, 19), collect=_fake_collect(calls),
                      expect=date(2026, 10, 16))["status"] == "skipped" and len(calls) == 1
    ff.refresh(datetime(2026, 10, 16, 19), collect=_fake_collect(calls), expect=date(2026, 10, 16), force=True)
    assert len(calls) == 2


def test_refresh_no_cli_kill_switch_and_stale_source(monkeypatch):
    def no_exe(u, s, a):
        return [], "không tìm thấy lệnh claude", {"no_exe": True}
    res = ff.refresh(datetime(2026, 10, 16, 18), collect=no_exe, expect=date(2026, 10, 16))
    assert res["status"] == "skipped" and "Claude Code" in res["reason"]
    old = ff.refresh(datetime(2026, 10, 16, 18), collect=_fake_collect([], day="15/10/2026"),
                     expect=date(2026, 10, 16))
    assert old["status"] == "partial"                    # nguồn chưa có phiên 16/10
    monkeypatch.setenv("VNSTOCK_FUTURES_FOREIGN", "0")
    assert ff.refresh(collect=no_exe)["status"] == "disabled"



def _flaky_collect(calls, fail: set, *, day="16/10/2026", fail_times=1):
    """Như `_fake_collect` nhưng mã trong `fail` báo lỗi nguồn `fail_times` lần đầu."""
    seen = {}

    def collect(user, system, allowed):
        calls.append(user)
        ex = []
        for line in user.splitlines()[2:]:
            tool, _, args = line.split(" ", 1)[1].partition(" ")
            inp = json.loads(args)
            n = seen[inp["symbol"]] = seen.get(inp["symbol"], 0) + 1
            if inp["symbol"] in fail and n <= fail_times:
                ex.append({"name": tool, "input": inp, "is_error": True,
                           "text": _wrapped_source_error("E503", "service busy")})
            else:
                ex.append({"name": tool, "input": inp, "is_error": False,
                           "text": _payload([_row(day, sym=inp["symbol"], buy="100", sell="40")])})
        return ex, None, {"model": "m", "cost_usd": 0.05, "elapsed_s": 30}
    return collect


def test_a_transient_contract_error_is_retried_once_and_heals(seeded):
    """08/12: VN30F2706 lỗi tạm thời, gọi tay y hệt thì qua ⇒ gọi lại MỘT lần chỉ hợp đồng lỗi."""
    sym = ff.krx_symbol(2027, 6)
    calls = []
    res = ff.refresh(datetime(2026, 10, 16, 18, 30), collect=_flaky_collect(calls, {sym}),
                     expect=date(2026, 10, 16))
    assert res["status"] == "ok" and res["errors"] == {} and res["retried"] == ["VN30F2706"]
    assert len(calls) == 2 and sym in calls[1] and ff.krx_symbol(2026, 10) not in calls[1]
    assert res["calls"] == 5 + 1 and res["rows"] == 5
    assert res["cost_usd"] == pytest.approx(0.10)
    assert len(ff.load().query("date == '2026-10-16'")) == 5


def test_a_contract_still_failing_after_the_retry_keeps_its_error(seeded):
    sym = ff.krx_symbol(2027, 6)
    calls = []
    res = ff.refresh(datetime(2026, 10, 16, 18, 30), collect=_flaky_collect(calls, {sym}, fail_times=9),
                     expect=date(2026, 10, 16))
    assert len(calls) == 2                                   # đúng MỘT lần gọi lại, không lặp
    assert res["status"] == "partial" and res["retried"] == ["VN30F2706"]
    assert "E503" in res["errors"]["VN30F2706"] and set(res["errors"]) == {"VN30F2706"}


def test_no_retry_when_nothing_came_back_at_all(seeded):
    """Kênh chết hẳn (không một lượt nào thành) ⇒ gọi lại chỉ tốn thêm một phiên timeout."""
    calls = []

    def dead(user, system, allowed):
        calls.append(user)
        return [], "claude CLI rc=1: timeout", {"cost_usd": 0.0}
    res = ff.refresh(datetime(2026, 10, 16, 18, 30), collect=dead, expect=date(2026, 10, 16))
    assert len(calls) == 1 and res["status"] == "error" and res["retried"] == []


def test_no_retry_when_the_failures_need_more_than_one_session(seeded):
    syms = {ff.krx_symbol(y, m) for y, m in ((2026, 10), (2026, 11), (2026, 12), (2027, 3))}
    calls = []
    orig = ff.CALLS_PER_SESSION
    try:
        ff.CALLS_PER_SESSION = 3
        res = ff.refresh(datetime(2026, 10, 16, 18, 30), collect=_flaky_collect(calls, syms),
                         expect=date(2026, 10, 16))
    finally:
        ff.CALLS_PER_SESSION = orig
    assert len(calls) == 2 and res["retried"] == []          # 5 lượt / 3 = 2 phiên, không gọi lại

def test_collect_batches_calls_per_claude_session():
    plan = ff.plan_refresh(date(2026, 10, 16), date(2026, 4, 1), "P__")
    sessions = []
    ff._collect(plan, 10, lambda u, s, a: (sessions.append(u) or ([], None, {"cost_usd": 0.1})))
    assert len(sessions) == -(-len(plan) // ff.CALLS_PER_SESSION)


# ── Số vị thế (khớp số đã soát tay 15/10) ───────────────────────────────────

def test_positions_match_the_hand_checked_numbers(seeded):
    pos = fv.positions(seeded)
    last = pos.loc["2026-10-15"]
    assert (last["after"], last["total"], last["expiring"]) == (-1881, -2411, "VN30F2610")
    assert last["n_live"] == 4 and last["next_front"] == "VN30F2611"
    assert pos.loc["2024-10-15", "after"] == 11004
    valid = pos[pos["complete"]]
    assert valid.index[0] == "2024-09-20"                     # từ đây đủ 4 hợp đồng từ phiên niêm yết
    assert (valid["after"].idxmax(), valid["after"].max()) == ("2025-07-10", 34161)
    assert (valid["after"].idxmin(), valid["after"].min()) == ("2026-07-27", -4570)
    assert int((valid["after"] < 0).sum()) == 37


def test_holiday_shifted_expiry_is_recognised(seeded):
    """VN30F2602 đáo hạn 13/02/2026 (Tết) chứ không phải thứ Năm 19/02."""
    pos = fv.positions(seeded)
    assert pos.at["2026-02-13", "expiring"] == "VN30F2602"
    assert pos.at["2026-02-13", "after"] == 4741 and pos.at["2026-02-13", "total"] == 3879


def test_uncertainty_flags_only_the_krx_switch_week(seeded):
    pos = fv.positions(seeded)
    flagged = list(pos.index[pos["complete"] & pos["uncertain"]])
    assert flagged[0] == "2025-05-05" and flagged[-1] == "2025-05-14" and len(flagged) == 8
    assert pos.at["2026-10-15", "err95"] < 50


def test_summary_and_brief_lines_15_10(seeded):
    s = fv.summary(seeded)
    assert s["streak"]["n"] == 14 and s["streak"]["start"] == "2026-09-28"
    assert s["streak_record"]["ties"] == 2 and s["max_short"]["value"] == -4570
    lines = fv.brief_lines(s, expect="2026-10-15")
    assert lines[0] == ("- Vị thế ròng khối ngoại sau phiên 15/10/2026: short 1,881 HĐ (≈ 347 tỷ đ danh nghĩa)"
                        " · tính cả F2610 đáo hạn phiên này: short 2,411 HĐ")
    assert lines[2] == "- Theo kỳ hạn: F2611 -2,142 · F2612 +280 · F2703 -19 · F2610 đáo hạn phiên này -530 (tất toán)"
    assert "short ròng 14 phiên liên tiếp (từ 28/09) — dài nhất phía short từ 20/09/2024 (bằng 1 chuỗi khác)" in lines[3]
    assert not any("Lưu ý dữ liệu" in l for l in lines)
    for l in lines:                                    # né mẫu guard NN cổ phiếu
        assert "mua ròng" not in l and "bán ròng" not in l and "kỷ lục" not in l


def test_brief_lines_say_when_data_is_stale_uncertain_or_incomplete(seeded):
    stale = fv.brief_lines(fv.summary(seeded), expect="2026-10-16")
    assert stale[-1] == "- Lưu ý dữ liệu: chưa lấy được số phiên 16/10/2026 — đang dùng phiên 15/10/2026"
    may = fv.brief_lines(fv.summary(seeded, as_of="2025-05-09"))
    assert "nguồn không có số khối ngoại phiên này" in may[1] and "CHƯA CHẮC" in may[-1]
    part = seeded[~((seeded["date"] == "2026-10-15") & (seeded["contract"] == "VN30F2703"))]
    part = part[~(part["contract"] == "VN30F2703")]
    lines = fv.brief_lines(fv.summary(part))
    assert len(lines) == 1 and "3/4 hợp đồng" in lines[0] and "chưa đủ" in lines[0]
    assert fv.brief_lines(None) == []


def test_dashboard_tables(seeded):
    pos = fv.positions(seeded)
    me = fv.month_end_table(pos).set_index("Tháng")
    assert me.at["09/2026", "Vị thế ròng (HĐ)"] == -1898 and me.at["07/2025", "Vị thế ròng (HĐ)"] == 19023
    st = fv.streak_table(pos)
    assert list(st["Số phiên"][:2]) == [14, 14] and st["Sâu nhất (HĐ)"].min() == -4570
    q = fv.quality_table(seeded)
    assert q.iloc[0]["Hợp đồng"] == "VN30F2505" and q.iloc[0]["% KL thiếu"] == pytest.approx(16.61)


# ── Mục 📑 trong brief ──────────────────────────────────────────────────────

_CLOSE = ("## 🎯 TLDR\n**Kết quả phiên:** VNINDEX giảm 0.80%, GTGD 20,000 tỷ.\n\n"
          "## 💰 Dòng tiền đáng chú ý\nKhối ngoại bán ròng 1,200 tỷ, tập trung Ngân hàng.\n\n"
          "## ⚠️ Rủi ro cần lưu ý\n- Không có rủi ro mới chạm danh mục hay lệnh đang mở trong phiên này.\n\n"
          "## 🌐 Vĩ mô: lãi suất & tỷ giá\n- Lãi suất ổn định\n")
_MORNING = ("## 🎯 TLDR (2 dòng)\nx\n\n## 🔮 Kịch bản phiên chiều\n- y\n\n"
            "## ⚠️ Rủi ro cần lưu ý (phiên chiều)\n- z\n")


def test_guard_places_section_after_money_flow_or_before_risk(seeded):
    import vnstock_brief_guards as g
    lines = fv.brief_lines(fv.summary(seeded))
    out = g.enforce_futures_foreign_section(_CLOSE, {"futures_foreign_lines": lines})
    assert out.index("## 💰") < out.index("## 📑") < out.index("## ⚠️")
    assert g.enforce_futures_foreign_section(out, {"futures_foreign_lines": lines}) == out
    out = g.enforce_futures_foreign_section(_MORNING, {"futures_foreign_lines": lines})
    assert out.index("## 🔮") < out.index("## 📑") < out.index("## ⚠️")


def test_guard_replaces_model_body_removes_when_empty_noop_without_key():
    import vnstock_brief_guards as g
    model = _CLOSE.replace("## ⚠️", "## 📑 Phái sinh: vị thế khối ngoại (VN30F)\nNN short 9,999 HĐ.\n\n## ⚠️")
    out = g.enforce_futures_foreign_section(model, {"futures_foreign_lines": ["- Vị thế ròng: short 1 HĐ"]})
    assert "9,999" not in out and "- Vị thế ròng: short 1 HĐ" in out
    assert "📑" not in g.enforce_futures_foreign_section(model, {"futures_foreign_lines": []})
    assert g.enforce_futures_foreign_section(model, {}) == model


@pytest.mark.parametrize("bt,text", [("afternoon", _CLOSE), ("morning", _MORNING)])
def test_section_survives_the_full_guard_chain(seeded, bt, text):
    """CẢ chuỗi apply_brief_guards với ctx thật (NN ngành, danh mục, lệnh mở…): dòng 📑 ra
    NGUYÊN VẸN — guard NN cổ phiếu / số / động từ không được chạm — và chạy lại vẫn y nguyên.
    (Cả chuỗi chạy lại chưa idempotent ở mục 📌 — một dòng trống, có từ trước U88 — nên so thân 📑.)"""
    import vnstock_brief_guards as g
    from tests.test_brief_risk_today import _ctx_0510

    def body(out):
        sec = out[out.index("## 📑"):]
        return [l for l in sec.split("\n## ")[0].splitlines()[1:] if l.strip()]
    for as_of in ("2026-10-15", "2025-05-09", "2026-08-03"):
        lines = fv.brief_lines(fv.summary(seeded, as_of=as_of), expect=as_of)
        ctx = _ctx_0510(brief_type=bt, futures_foreign_lines=lines,
                        vnindex_tech={"day_change_pct": -0.8, "close": 1650.0})
        out = g.apply_brief_guards(text, ctx)
        assert body(out) == lines, as_of
        again = g.apply_brief_guards(out, ctx)
        assert body(again) == lines and again.count("## 📑") == 1


@pytest.mark.parametrize("bt", ["morning", "afternoon"])
def test_prompt_carries_block_only_when_present(seeded, bt):
    import vnstock_brief as vb
    from tests.test_brief_risk_today import _ctx_0510
    lines = fv.brief_lines(fv.summary(seeded))
    prompt = vb.build_prompt(_ctx_0510(brief_type=bt, futures_foreign_lines=lines), brief_type=bt)
    assert "## 📑 Phái sinh: vị thế khối ngoại (VN30F)\n- Vị thế ròng khối ngoại" in prompt
    assert "KHÔNG cộng hay so với NN ròng cổ phiếu" in prompt
    assert "## 📑" not in vb.build_prompt(_ctx_0510(brief_type=bt), brief_type=bt)


def test_brief_switch_off(monkeypatch):
    monkeypatch.setenv("VNSTOCK_BRIEF_FUTURES_FOREIGN", "0")
    assert fv.brief_enabled() is False


# ── Doctor · run.py ─────────────────────────────────────────────────────────

@pytest.fixture()
def doc(tmp_path, monkeypatch):
    import vnstock_doctor as d
    (tmp_path / "_meta").mkdir()
    monkeypatch.setattr(d, "_META", tmp_path / "_meta")
    return d


def test_doctor_badge_states(doc, monkeypatch):
    now = datetime(2026, 10, 15, 20)
    r = doc.check_futures_foreign(now)
    assert r["status"] == "warn" and "kho trống" in r["message"] and "--seed" in r["fix"]
    ff.seed(doc._META.parent / "futures")
    r = doc.check_futures_foreign(now)
    assert r["status"] == "ok" and r["message"].startswith("short 1,881 HĐ sau phiên 2026-10-15")
    r = doc.check_futures_foreign(datetime(2026, 10, 16, 20))
    assert r["status"] == "warn" and "phiên phủ 2026-10-16" in r["message"] and "🖥️ DESKTOP" in r["fix"]
    monkeypatch.setenv("VNSTOCK_FUTURES_FOREIGN", "0")
    assert doc.check_futures_foreign(now)["status"] == "off"
    assert doc.check_futures_foreign in doc.OFFLINE_CHECKS


def test_run_py_step_parser_and_command(monkeypatch):
    import run as runpy
    names = [n for n, _ in runpy._all_steps(SimpleNamespace())]
    assert names.index("assets") < names.index("futures-foreign") < names.index("brief")
    assert runpy._DISPATCH["futures-foreign"] is runpy.cmd_futures_foreign
    assert runpy.build_parser().parse_args(["futures-foreign", "--seed"]).seed is True
    seen = []
    monkeypatch.setattr(runpy, "_run", lambda cmd: seen.append(cmd[2:]) or 1)
    assert runpy.cmd_futures_foreign(SimpleNamespace()) == 1      # lỗi ⇒ cảnh báo, không bao giờ 2
    runpy.cmd_futures_foreign(SimpleNamespace(show=True))
    runpy.cmd_futures_foreign(SimpleNamespace(force=True))
    assert seen == [["--refresh"], ["--show"], ["--force"]]
    assert "tests/test_futures_foreign.py" in open(runpy.__file__, encoding="utf-8").read()


# ── Tab dashboard 📑 Phái sinh NN (Streamlit giả) ───────────────────────────

@pytest.fixture()
def fake_st(monkeypatch):
    import importlib
    import sys
    from tests.test_tab_render_smoke import _fake_streamlit
    st = _fake_streamlit()
    st.download_button = lambda *a, **k: False
    monkeypatch.setitem(sys.modules, "streamlit", st)
    sys.modules.pop("dashboard.futures_foreign_tab", None)
    return st, importlib.import_module("dashboard.futures_foreign_tab")


@needs("plotly")  # các mục vị thế/giá vẽ bằng plotly (dashboard/futures_foreign_tab.py)
def test_tab_renders_every_section(fake_st, seeded):
    st, mod = fake_st
    mod.render_futures_foreign_tab()
    warned = [c.args for c in st.error.call_args_list] + [
        c.args for c in st.warning.call_args_list if "lỗi khi vẽ" in str(c.args)]
    assert warned == []                                         # không mục nào rơi vào nhánh lỗi
    assert st.plotly_chart.call_count == 4                      # vị thế · giá · dòng lệnh · theo kỳ hạn
    assert st.dataframe.call_count >= 4                         # kỳ hạn · cuối tháng · 2 bảng chuỗi · chất lượng
    labels = [c.args[0] for c in st.metric.call_args_list]
    # Đơn vị nằm ở NHÃN: số headline kèm " HĐ"/" phiên" bị cắt "…" ở màn 1440px.
    assert labels[:4] == ["Vị thế ròng (HĐ)", "Dòng lệnh khối ngoại (HĐ)", "Chuỗi hiện tại (phiên)",
                          "Giá trị danh nghĩa (tỷ đ)"]
    values = [c.args[1] for c in st.metric.call_args_list[:4]]
    assert values[0] == "short 1,881"
    assert not [v for v in values if "HĐ" in v or "phiên" in v or "tỷ" in v], values
    md = [str(c.args[0]) for c in st.markdown.call_args_list if c.args]
    assert any(">Phái sinh NN<" in s and "HĐTL VN30" in s for s in md), md   # tiêu đề trang
    assert any(">Cuối mỗi tháng<" in s for s in md), md                      # tiêu đề mục
    assert not [s for s in md if s.lstrip().startswith("#")], md              # hết "### 📑 …"


def test_tab_empty_store_tells_how_to_fill(fake_st):
    st, mod = fake_st
    mod.render_futures_foreign_tab()
    assert "futures-foreign --seed" in st.info.call_args.args[0]
    assert st.plotly_chart.call_count == 0


def test_tab_is_wired_into_navigation_and_has_no_math_dollar():
    from dashboard.pages import by_url  # nav = st.navigation từ P2 giao diện
    spec = by_url("phai-sinh-nn")
    assert spec is not None and spec.func == "render_futures_foreign_tab" and spec.section == "Thị trường"
    assert "🪙" not in spec.title and spec.icon.startswith(":material/")  # ô vuông Win10 (10/10)
    assert "$" not in open("dashboard/futures_foreign_tab.py", encoding="utf-8").read()


def test_role_frame_rolls_with_expiry(seeded):
    pos = fv.positions(seeded)
    roles = fv.role_frame(pos)
    assert roles.loc["2026-10-15"].tolist() == [-2142, 280, -19, pytest.approx(float("nan"), nan_ok=True)]
    assert roles.loc["2026-10-14"].iloc[0] == pos.at["2026-10-14", "VN30F2610"]
    t = fv.contract_table(fv.summary(seeded, pos=pos))
    assert t.iloc[0]["Mã SSI"] == "41I1GA000" and "(đáo hạn phiên này)" in t.iloc[0]["Hợp đồng"]


def test_collect_context_puts_code_lines_in_ctx(seeded, monkeypatch):
    """Dây nối thật (guard quên nối = code chết): collect_context đọc kho ⇒ khoá ctx có dòng code;
    tắt công tắc brief ⇒ không có khoá (guard no-op)."""
    import vnstock_brief as vb
    ctx = vb.collect_context(brief_type="afternoon", auto_refresh=False)
    lines = ctx["futures_foreign_lines"]
    assert lines and lines[0].startswith("- Vị thế ròng khối ngoại sau phiên ")
    assert "futures_foreign" not in (ctx.get("loader_errors") or {})
    monkeypatch.setenv("VNSTOCK_BRIEF_FUTURES_FOREIGN", "0")
    assert "futures_foreign_lines" not in vb.collect_context(brief_type="afternoon", auto_refresh=False)


# ── Hở phiên của MỘT hợp đồng (23/12) ───────────────────────────────────────
# `since` từng lấy ngày mới nhất của CẢ kho: hợp đồng lỗi > 7 ngày để lại lỗ vĩnh viễn, brief in tổng
# sai mà `complete=True`.

_LIVE = ("VN30F2612", "VN30F2701", "VN30F2703", "VN30F2706")


def _store(skip=lambda c, d: False, contracts=_LIVE, start="2026-08-03", end="2026-12-15"):
    import pandas as pd
    days = [x.date().isoformat() for x in pd.date_range(start, end, freq="B")]
    return ff.merge(ff._empty(), [_r(d, c) for c in contracts for d in days if not skip(c, d)],
                    source="ssi-mcp", fetched_at="2026-12-15T18:00:00")


def _covers(plan, contract, day: str, today=date(2026, 12, 16)) -> bool:
    """Các trang xin cho `contract` có phủ tới phiên `day` không (mỗi phiên 2 dòng, mới nhất trước)."""
    ps = [p["input"] for p in plan if p["contract"] == contract]
    rows = sum(p["pageSize"] for p in ps)
    days = dict(ff._RANGES)[ps[0]["range"]]
    d = date.fromisoformat(day)
    return rows >= 2 * (ff._weekdays_between(d, today) + 1) and (today - d).days <= days


@pytest.mark.parametrize("gap", [("2026-11-25", "2026-12-15"),      # lỗi tới phiên cuối
                                 ("2026-11-25", "2026-12-04")])     # lỗ ĐÃ nằm giữa kho
def test_plan_reaches_back_to_the_first_missing_session_of_each_contract(gap):
    df = _store(lambda c, d: c == "VN30F2706" and gap[0] <= d <= gap[1])
    plan = ff.plan_refresh(date(2026, 12, 16), date(2026, 12, 15), "P__", df)
    assert _covers(plan, "VN30F2706", gap[0])
    size = {p["contract"]: p["input"]["pageSize"] for p in plan}
    assert size["VN30F2701"] < 20                                    # hợp đồng đủ phiên vẫn hỏi ít
    assert len(plan) <= ff.CALLS_PER_SESSION                         # vá lỗ không thêm phiên claude


def test_plan_for_a_brand_new_contract_is_one_page():
    df = _store(contracts=_LIVE[:3])
    plan = ff.plan_refresh(date(2026, 12, 16), date(2026, 12, 15), "P__", df)
    new = [p for p in plan if p["contract"] == "VN30F2706"]
    assert len(new) == 1 and new[0]["input"]["pageSize"] <= ff.PAGE_MAX
    assert len(plan) <= ff.CALLS_PER_SESSION


def test_plan_for_a_contract_dead_for_months_stays_bounded():
    df = _store(lambda c, d: c == "VN30F2706" and d > "2026-02-10", start="2026-02-02")
    plan = ff.plan_refresh(date(2026, 12, 16), date(2026, 12, 15), "P__", df)
    assert len([p for p in plan if p["contract"] == "VN30F2706"]) <= 3
    assert len(plan) <= 2 * ff.CALLS_PER_SESSION


def test_refresh_heals_the_hole_left_by_a_failing_contract():
    gap = ("2026-11-25", "2026-12-04")
    full = _store()
    ff.save(_store(lambda c, d: c == "VN30F2706" and gap[0] <= d <= gap[1]))

    def collect(user, system, allowed):
        ex = []
        for line in user.splitlines()[2:]:
            tool, _, args = line.split(" ", 1)[1].partition(" ")
            inp = json.loads(args)
            c = ff.symbol_contract(inp["symbol"])
            days = sorted(full.loc[full["contract"] == c, "date"], reverse=True) + []
            rows = [_row("/".join(reversed(d.split("-"))), sym=inp["symbol"]) for d in ["2026-12-16"] + days
                    for _ in range(2)]
            k = inp["pageSize"] * (inp["pageIndex"] - 1)
            ex.append({"name": tool, "input": inp, "is_error": False,
                       "text": _payload(rows[k:k + inp["pageSize"]])})
        return ex, None, {"cost_usd": 0.1}
    ff.refresh(datetime(2026, 12, 16, 18, 30), collect=collect, expect=date(2026, 12, 16))
    got = ff.load()
    assert set(got.loc[got["contract"] == "VN30F2706", "date"]) >= set(full["date"])
