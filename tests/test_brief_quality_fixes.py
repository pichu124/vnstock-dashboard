"""Bốn lỗ tìm ra khi user soi brief chiều 13/08 — mỗi lỗ một lưới.

Bốn thứ khác nhau nhưng CÙNG một họ: hệ thống biết sự thật, chỉ là không nói
ra, hoặc nói ra thành thứ khác.

1. **Chiến lược trượt kiểm định vẫn phát khuyến nghị mà không nói.**
   `_recommendation_block` viết trong docstring là "open recommendations from
   VALIDATED strategies" nhưng CHƯA HỀ kiểm. Chiến lược đang hoạt động có
   p=0.974 (Sharpe không hơn ăn may), expectancy −0.58, **0/49 lệnh chạm chốt
   lời** — vẫn vào brief y như một chiến lược đạt.
   Bản đầu (13/08 sáng) chọn cảnh-báo-kèm-theo; user chốt cùng ngày: **trượt
   thì KHÔNG khuyến nghị gì** — block thay danh sách bằng sentinel KHÔNG CÓ,
   guard hạ xuống vai trò hàng rào dự phòng cho đường rec_block tự dựng.
2. **Ký hiệu nội bộ rò ra brief.** Mistral viết "cắt lỗ 77,600 (entry < TP >
   SL)" — nhại ràng buộc trong prompt, và nhại SAI (đúng là SL < entry < TP).
3. **Cùng một con số, ba nhãn khác nhau.** 11% trên MA200 + A/D 1.08: một agent
   gọi "TÍCH CỰC", ba agent gọi "yếu", dashboard gán 🔴 "đa số giảm".
4. **"0%" khi mẫu là 2.** Bảng độ chính xác hiện `0%` cho agent mới chấm được
   1-2 brief → đọc ra thành "agent sai hết", sự thật là "chưa đủ mẫu".

Lỗ 1 và 4 là cùng một bài học đã vấp nhiều lần: **không đo được ≠ đo ra kết
quả xấu** — nhưng ở hai chiều ngược nhau (1: xấu mà im; 4: chưa biết mà kêu).
"""
import json
import sys
import types

import pytest

import vnstock_brief as vb


# ── 1. Chiến lược trượt kiểm định phải NÓI RA ───────────────────────────────

_RECS_TEXT = ("## 💡 Đề xuất giao dịch\n"
              "- GAS MUA entry=80,000 TP=82,400 SL=77,600\n"
              "\n## ⚠️ Rủi ro cần lưu ý\n- ...")


def _ctx(passed, known=True, p=0.974, recs_in_prompt=True):
    return {"strategy_validation": {"known": known, "passed": passed,
                                    "p": p, "reasons": ["p-value 0.974 ≥ 0.1"]},
            "strategy_recs_in_prompt": recs_in_prompt}


def test_failed_validation_adds_a_caveat():
    """Đường dự phòng: rec ĐÃ lọt vào prompt (cờ True) + trượt → phải nói ra."""
    out = vb.enforce_unvalidated_strategy_caveat(_RECS_TEXT, _ctx(passed=False))
    assert "CHƯA QUA kiểm định" in out
    assert "p=0.974" in out


def test_caveat_lands_inside_the_recommendation_section():
    """Phải nằm NGAY DƯỚI khuyến nghị, không trôi xuống cuối brief — người đọc
    lướt qua mục đó phải thấy cảnh báo cùng lúc với ý tưởng mua."""
    out = vb.enforce_unvalidated_strategy_caveat(_RECS_TEXT, _ctx(passed=False))
    lines = out.splitlines()
    i_caveat = next(i for i, l in enumerate(lines) if "CHƯA QUA kiểm định" in l)
    i_risk = next(i for i, l in enumerate(lines) if "Rủi ro cần lưu ý" in l)
    assert i_caveat < i_risk


def test_caveat_silent_when_recs_were_suppressed_at_source():
    """Đường CHÍNH từ 13/08: block đã chặn ở nguồn (cờ False) → setup còn lại
    trong mục Đề xuất đến từ movers ⭐, KHÔNG phải từ chiến lược. Bắn caveat
    lúc này là nói sai nguồn — gắn nhãn "chiến lược chưa kiểm định" lên setup
    không liên quan gì tới chiến lược."""
    ctx = _ctx(passed=False, recs_in_prompt=False)
    assert vb.enforce_unvalidated_strategy_caveat(_RECS_TEXT, ctx) == _RECS_TEXT


def test_passing_strategy_says_nothing():
    assert vb.enforce_unvalidated_strategy_caveat(_RECS_TEXT, _ctx(passed=True)) == _RECS_TEXT


def test_unknown_validation_stays_silent():
    """Chưa có chiến lược / chưa backtest / DB lỗi = KHÔNG ĐO ĐƯỢC, không phải
    trượt. Cảnh báo oan làm người ta ngừng đọc cảnh báo thật."""
    assert vb.enforce_unvalidated_strategy_caveat(_RECS_TEXT, _ctx(None, known=False)) == _RECS_TEXT
    assert vb.enforce_unvalidated_strategy_caveat(_RECS_TEXT, {}) == _RECS_TEXT


def test_no_recommendation_section_no_caveat():
    text = "## 📊 Tổng kết phiên\nVNINDEX tăng 1.11%."
    assert vb.enforce_unvalidated_strategy_caveat(text, _ctx(passed=False)) == text


def test_empty_recommendation_section_no_caveat():
    text = "## 💡 Đề xuất giao dịch\n\n## ⚠️ Rủi ro\n- x"
    assert vb.enforce_unvalidated_strategy_caveat(text, _ctx(passed=False)) == text


def test_caveat_is_idempotent():
    once = vb.enforce_unvalidated_strategy_caveat(_RECS_TEXT, _ctx(passed=False))
    assert vb.enforce_unvalidated_strategy_caveat(once, _ctx(passed=False)) == once


def test_caveat_follows_recs_in_prompt_not_short_tier():
    """Regression brief #217 (17/08): recs trong prompt là của #32 [vị thế]
    ĐẠT p=0.012, nhưng guard đọc kiểm định của tầng NGẮN active (trượt,
    p=1.000) → dán caveat sai nguồn, tự mâu thuẫn với block "Khuyến nghị
    đang mở". Có `strategy_recs_validation` (kiểm định của CHÍNH recs) thì
    nó phải THẮNG `strategy_validation`."""
    ctx = _ctx(passed=False, p=1.0)                   # tầng ngắn trượt
    ctx["strategy_recs_validation"] = {"known": True, "passed": True,
                                       "p": 0.012, "reasons": []}
    assert vb.enforce_unvalidated_strategy_caveat(_RECS_TEXT, ctx) == _RECS_TEXT


def test_caveat_survives_the_whole_chain():
    """Điểm parity: đi qua CẢ chuỗi thì cảnh báo vẫn còn (guard sau không xoá)."""
    out = vb.apply_brief_guards(_RECS_TEXT, _ctx(passed=False))
    assert "CHƯA QUA kiểm định" in out
    assert vb.apply_brief_guards(out, _ctx(passed=False)) == out


# ── _recommendation_block: gắn cảnh báo vào PROMPT ──────────────────────────

def _fake_memory(monkeypatch, *, validation, recs=None):
    from datetime import datetime
    m = types.ModuleType("vnstock_memory")
    m.open_recommendations = lambda: (recs if recs is not None else [{
        "ticker": "GAS", "action": "buy", "entry_price": 80.0,
        "take_profit": 82.4, "cut_loss": 77.6, "horizon_days": 5,
        "created_at": datetime.now().isoformat(),
    }])
    m.get_active_family = lambda: {"id": 1}
    m.latest_backtest = lambda sid: (
        # n_trades=60: đủ sàn bằng chứng (13/08) — các test ở đây soi hành vi
        # ĐẠT/TRƯỢT của kiểm định, không soi sàn (sàn có test riêng).
        {"n_trades": 60, "metrics_json": json.dumps(
            {"validation": validation, "n_trades": 60})}
        if validation is not None else None)
    monkeypatch.setitem(sys.modules, "vnstock_memory", m)
    return m


def test_block_suppresses_recs_when_strategy_failed(monkeypatch):
    """USER CHỐT 13/08: trượt kiểm định → KHÔNG khuyến nghị gì. Không còn là
    "kèm cảnh báo" — danh sách mã phải BIẾN MẤT khỏi prompt."""
    _fake_memory(monkeypatch, validation={"passed": False, "p_value_sharpe": 0.974,
                                          "reasons": ["p-value 0.974 ≥ 0.1"]})
    ctx = {}
    block = vb._recommendation_block(ctx)
    assert "GAS" not in block                       # mã bị chặn ở nguồn
    assert "KHÔNG CÓ khuyến nghị" in block          # sentinel, không phải im lặng
    assert "p=0.974" in block
    assert ctx["strategy_recs_in_prompt"] is False
    assert ctx["strategy_validation"]["passed"] is False


def test_suppression_is_a_sentinel_not_a_vacuum(monkeypatch):
    """Cùng bất biến chống-khoảng-trống của build_prompt: block biến mất âm
    thầm thì template vẫn trỏ tới "block Khuyến nghị" và model tự bịa. Sentinel
    phải CẤM rõ ràng, không chỉ ghi nhận thiếu."""
    _fake_memory(monkeypatch, validation={"passed": False, "p_value_sharpe": 0.974,
                                          "reasons": []})
    block = vb._recommendation_block({})
    assert "KHÔNG viết câu kiểu" in block
    assert "⭐" in block                             # chỉ đường thay thế hợp lệ


def test_block_lists_recs_when_strategy_passed(monkeypatch):
    _fake_memory(monkeypatch, validation={"passed": True, "p_value_sharpe": 0.01})
    ctx = {}
    block = vb._recommendation_block(ctx)
    assert "GAS" in block and "KHÔNG CÓ khuyến nghị" not in block
    assert ctx["strategy_recs_in_prompt"] is True


def test_block_lists_recs_when_no_backtest(monkeypatch):
    """Không đo được ≠ trượt: backtest cũ chưa có validation → vẫn phát."""
    _fake_memory(monkeypatch, validation=None)
    ctx = {}
    block = vb._recommendation_block(ctx)
    assert "GAS" in block and "KHÔNG CÓ khuyến nghị" not in block
    assert ctx["strategy_recs_in_prompt"] is True


def test_brief217_position_rec_not_stamped_with_short_tier_p(monkeypatch):
    """End-to-end regression brief #217 (17/08), đêm ĐẦU TIÊN có chiến lược
    đạt sau nâng sàn 30: active tầng ngắn #1 TRƯỢT (p_adj=1.0), rec mang
    strategy_id=32 [vị thế 20 phiên] ĐẠT (p=0.012, n=94). Block phải phát
    rec #32 vào prompt, và guard caveat KHÔNG được dán "(p=1.000)" của tầng
    ngắn lên nó — trước fix, chuỗi này in đúng dòng lỗi user dán về."""
    from datetime import datetime
    m = _fake_memory(
        monkeypatch,
        validation={"passed": False, "p_value_adj": 1.0, "reasons": ["p quá cao"]},
        recs=[{"ticker": "SBT", "action": "buy", "entry_price": 23.0,
               "take_profit": 26.0, "cut_loss": 22.0, "horizon_days": 20,
               "strategy_id": 32,
               "created_at": datetime.now().isoformat()}])
    _bt = {
        32: {"n_trades": 94, "metrics_json": json.dumps(
            {"validation": {"passed": True, "p_value_adj": 0.012, "reasons": []},
             "n_trades": 94})},
        1: {"n_trades": 60, "metrics_json": json.dumps(
            {"validation": {"passed": False, "p_value_adj": 1.0,
                            "reasons": ["p quá cao"]},
             "n_trades": 60})},
    }
    m.latest_backtest = lambda sid: _bt.get(sid)

    ctx = {}
    block = vb._recommendation_block(ctx)
    assert "SBT" in block and "vị thế" in block       # rec ĐẠT vào prompt đủ nhãn
    assert ctx["strategy_recs_validation"]["passed"] is True
    assert ctx["strategy_validation"]["passed"] is False   # tầng ngắn vẫn trượt

    text = ("## 💡 Đề xuất giao dịch\n"
            "- SBT MUA entry=23 TP=26 SL=22\n"
            "\n## ⚠️ Rủi ro cần lưu ý\n- ...")
    assert vb.enforce_unvalidated_strategy_caveat(text, ctx) == text


def test_block_prefers_selection_adjusted_pvalue(monkeypatch):
    """p hiệu chỉnh chọn-lọc nghiêm hơn p thô — phải ưu tiên nó, giống panel."""
    _fake_memory(monkeypatch, validation={"passed": False, "p_value_sharpe": 0.20,
                                          "p_value_adj": 0.974, "reasons": []})
    ctx = {}
    vb._recommendation_block(ctx)
    assert ctx["strategy_validation"]["p"] == 0.974


def test_validation_reader_never_raises(monkeypatch):
    """Chạy trong đường sinh brief lúc 18:00 — nó mà ném thì mất cả brief."""
    broken = types.ModuleType("vnstock_memory")
    monkeypatch.setitem(sys.modules, "vnstock_memory", broken)
    ctx = {}
    out = vb._active_strategy_validation(ctx)
    assert out["known"] is False
    assert "strategy_validation" in ctx.get("loader_errors", {})


# ── 2. Ký hiệu ràng buộc nội bộ ─────────────────────────────────────────────

@pytest.mark.parametrize("raw,clean", [
    ("cắt lỗ 77,600 (entry < TP > SL) — tín hiệu tăng",
     "cắt lỗ 77,600 — tín hiệu tăng"),
    ("MUA vùng 32,250 (SL < entry < TP) tiếp", "MUA vùng 32,250 tiếp"),
    ("chốt lời 20,700 (TP > entry)", "chốt lời 20,700"),
])
def test_constraint_notation_is_stripped(raw, clean):
    assert vb.enforce_no_constraint_notation(raw) == clean


@pytest.mark.parametrize("keep", [
    "entry quanh 80,000 là hợp lý (giá tốt)",       # câu tiếng Việt bình thường
    "GAS (Giá 80,000) — MUA vùng 77,600",           # ngoặc chứa giá, không phải ràng buộc
    "Vị trí trong range: 98% (gần đỉnh range)",
])
def test_normal_parentheses_untouched(keep):
    assert vb.enforce_no_constraint_notation(keep) == keep


def test_constraint_notation_idempotent():
    t = "cắt lỗ 77,600 (entry < TP > SL) xong"
    once = vb.enforce_no_constraint_notation(t)
    assert vb.enforce_no_constraint_notation(once) == once


def test_constraint_notation_runs_in_the_chain():
    out = vb.apply_brief_guards("- GAS MUA vùng 80,000 · cắt lỗ 77,600 (entry < TP > SL)", {})
    assert "entry < TP" not in out


# ── 3. Độ rộng: 11% trên MA200 thì không thể "tích cực" ─────────────────────

_BREADTH_TEXT = "Độ rộng thị trường TÍCH CỰC với A/D 1.08, dù chỉ 11% mã trên MA200."


def test_very_weak_breadth_is_softened_even_with_positive_momentum():
    """CA THẬT 13/08: momentum +16 nên guard cũ đứng ngoài, một agent gọi độ
    rộng "TÍCH CỰC" trong khi ba agent kia gọi "yếu" trên CÙNG bộ số."""
    ctx = {"breadth": {"above_ma200_pct": 11.0, "ad_ratio": 1.08},
           "market_sentiment": {"momentum": 16}}
    assert "trái chiều" in vb.enforce_breadth_quality(_BREADTH_TEXT, ctx)


def test_broad_market_is_left_alone():
    """Thị trường rộng thật thì tuyệt đối không được đụng vào."""
    t = "Độ rộng thị trường tích cực với A/D 1.40 và 62% trên MA200."
    ctx = {"breadth": {"above_ma200_pct": 62.0, "ad_ratio": 1.40},
           "market_sentiment": {"momentum": 40}}
    assert vb.enforce_breadth_quality(t, ctx) == t


def test_middle_band_keeps_the_old_momentum_gate():
    """35% trên MA200 + momentum dương = vùng xám, giữ nguyên hành vi cũ."""
    ctx = {"breadth": {"above_ma200_pct": 35.0, "ad_ratio": 1.1},
           "market_sentiment": {"momentum": 20}}
    assert vb.enforce_breadth_quality(_BREADTH_TEXT, ctx) == _BREADTH_TEXT


def test_threshold_matches_the_dashboard_red_band():
    """Brief và dashboard phải gán CÙNG nhãn cho cùng một con số. Ngưỡng 🔴 của
    bảng nhận định và ngưỡng "không thể gọi tích cực" của guard phải bằng nhau
    — trôi khỏi nhau là hai màn hình nói hai kiểu."""
    from dashboard.market_commentary import _MA200_MIXED
    from vnstock_brief_guards_numbers import _MA200_CALL_IT_WEAK
    assert _MA200_CALL_IT_WEAK == _MA200_MIXED


# ── 4. "0%" khi mẫu là 2 ────────────────────────────────────────────────────

@pytest.mark.parametrize("n,acc,expect", [
    (0, None, "—"),                 # chưa chấm được gì
    (1, 1.0, "— (n=1)"),            # 100% với 1 mẫu cũng vô nghĩa
    (2, 0.0, "— (n=2)"),            # CA THẬT: trước đây hiện "0%"
    (4, 0.5, "— (n=4)"),
    (5, 0.4, "40% (n=5)"),          # đủ mẫu → mới hiện số
    (20, 0.65, "65% (n=20)"),
])
def test_accuracy_hides_the_number_until_the_sample_is_enough(n, acc, expect):
    assert vb.format_accuracy({"n_evaluated": n, "accuracy": acc}) == expect


def test_small_sample_never_reads_as_zero_percent():
    """Điểm cốt lõi: 0/2 KHÔNG được hiện ra dưới dạng một con số phần trăm."""
    assert "%" not in vb.format_accuracy({"n_evaluated": 2, "accuracy": 0.0})


def test_summary_marks_reliability(monkeypatch):
    monkeypatch.setattr(vb, "_load_vnindex_closes", lambda *a, **k: {})
    briefs = [{"agent_name": "A", "brief_type": "morning", "content": "x",
               "created_at": "2026-08-12T10:00:00"}]
    out = vb.agent_accuracy_summary(briefs, horizon_days=1)
    assert out["A"]["reliable"] is False


def test_sample_threshold_is_at_least_three():
    """Chốt ngưỡng khỏi bị hạ xuống 1-2 cho 'đỡ trống bảng'."""
    assert vb._ACCURACY_MIN_SAMPLE >= 3


# ═══ Guard số phải biết CON SỐ LÀ CỦA AI (rà 12/2026) ═════════════════════
# Nhiều guard thấy "X% so với phiên trước" / "1,9xx.xx" / "phiên tăng" là ghi đè bằng số
# VNINDEX hay GTGD, kể cả khi câu đang nói HPG, vàng, VN30… ⇒ guard tự tạo lỗi. Hai chiều:
# câu ĐÚNG phải sống sót nguyên văn qua CẢ chuỗi, câu SAI vẫn phải bị sửa.

_OWNER_CTX = {
    "brief_type": "afternoon", "date": "2026-12-22", "today": "2026-12-22",
    "vnindex_tech": {"close": 1734.75, "day_change_pct": -0.70, "ma20": 1748.80,
                     "ma50": 1690.10, "ma200": 1712.40, "support_1": 1712.10,
                     "support_2": 1690.25, "resistance_1": 1752.30, "resistance_2": 1771.90,
                     "week_high": 1760.0, "week_low": 1715.0, "month_high": 1780.5,
                     "month_low": 1680.2, "high_52w": 1902.1, "low_52w": 1445.64},
    "breadth": {"above_ma200_pct": 26, "ad_ratio": 0.8},
    "market_sentiment": {"mood": "📉 Tiêu cực", "momentum": -15, "signals": []},
    "full_day_gtgd": 16000.0,
    "full_day_gtgd_cmp": {"avg5": 14000.0, "avg20": 18000.0, "prev": 12000.0},
}


def _guarded(line: str, **extra) -> str:
    """Một dòng TLDR đi qua đúng chuỗi guard thật; trả lại dòng đó, kiểm luôn idempotent."""
    import copy

    from vnstock_brief_guards import apply_brief_guards
    src = f"## 🎯 TLDR\n{line}\n\n## 📊 Tổng kết phiên\nPhiên bình thường.\n"
    out = apply_brief_guards(src, copy.deepcopy({**_OWNER_CTX, **extra}))
    assert apply_brief_guards(out, copy.deepcopy({**_OWNER_CTX, **extra})) == out
    return out.split("\n")[1]


@pytest.mark.parametrize("line", [
    # % so với phiên trước của mã / ngành / hàng hoá / chỉ số khác / chỉ báo
    "HPG tăng 3.2% so với phiên trước, khối lượng lớn.",
    "HPG tăng 3.2% so với phiên trước.",
    "HPG đóng cửa 27,500, tăng 3.2% so với phiên trước.",
    "SSI +4.5% so với phiên trước nhờ dòng tiền vào Chứng khoán.",
    "Nhóm Thép tăng 1.8% so với phiên trước, ngược dòng chỉ số.",
    "Dầu Brent tăng 2.1% so với phiên trước, hỗ trợ nhóm dầu khí.",
    "Vàng SJC cao hơn 1.5% so với phiên trước.",
    "S&P 500 giảm 1.2% so với phiên trước.",
    "Lãi suất qua đêm giảm 0.3% so với phiên trước.",
    "VNINDEX giảm 0.70%, cà phê tăng 2.1% so với phiên trước.",
    "RSI thấp hơn phiên trước, động lượng yếu dần.",
    "Độ rộng thấp hơn phiên trước.",
    "HPG có khối lượng tăng 45% so với phiên trước.",
    "Khối lượng HPG +45% so với TB20 phiên.",
    # VNINDEX nhưng khung khác 1 phiên, hoặc % của mã đứng sau VNINDEX
    "VNINDEX giảm 2.5% trong tuần này.",
    "Tuần này VNINDEX giảm 2.5%.",
    "VNINDEX tăng 18.3% từ đầu năm.",
    "Từ đầu năm, VNINDEX tăng 18.3%.",
    "VNINDEX tăng 18.3% YTD.",
    "VNINDEX giảm 1.9% sau 5 phiên.",
    "VNINDEX giảm 8.8% so với đỉnh 52 tuần.",
    "VNINDEX giảm 0.70%, FPT giảm 2.4% là mã kéo lùi mạnh nhất.",
    "VNINDEX đi ngang, FPT tăng 3.2% kéo chỉ số.",
    # % không dấu trong ngoặc không nói chiều
    "VNINDEX đóng cửa 1,734.75, thấp hơn MA20 (0.8%).",
    "Giá đóng cửa thấp hơn đỉnh tháng (2.6%) nhưng cao hơn MA50 (2.6%).",
    # vế trái phép so là số "tỷ" GẦN từ so sánh, không phải số đầu dòng
    "Khối ngoại bán ròng 380 tỷ, GTGD 16,000 tỷ cao hơn 14% so với TB5 phiên (14,000 tỷ).",
    "GTGD 16,000 tỷ, trong đó khối ngoại bán 380 tỷ, cao hơn 14% so với TB5 phiên (14,000 tỷ).",
    # đếm phiên / chuỗi phiên không phải nhãn phiên nay
    "VNINDEX đóng cửa giảm 0.70% sau 3 phiên tăng liên tiếp.",
    "VNINDEX đóng cửa giảm 0.70%, chấm dứt chuỗi 4 phiên tăng điểm.",
    "VNINDEX đóng cửa giảm 0.70%, tuần này có 3 phiên tăng và 2 phiên giảm.",
    "VNINDEX đóng cửa giảm 0.70%, cắt chuỗi phiên tăng.",
    "HPG đóng cửa 27,500, phiên tăng thứ ba liên tiếp.",
    # tính từ của chủ thể khác đứng sau "độ rộng"
    "Độ rộng yếu, khối ngoại bán ròng mạnh ở Ngân hàng.",
    "Độ rộng thu hẹp, chỉ 26% mã trên MA200, dòng tiền tập trung mạnh vào Thép.",
    "Độ rộng yếu, lực cầu mạnh chỉ có ở Thép.",
    "Độ rộng chưa tích cực.",
    # mức của chỉ số khác / hợp đồng tương lai
    "VN30 đóng cửa 1,905.32, giảm mạnh hơn VNINDEX.",
    "VN30-Index đóng cửa tại 1,952.40 điểm.",
    "Hợp đồng VN30F1M chốt 1,948.50, basis -3.90 điểm.",
    "VNINDEX đóng cửa 1,734.75, trong khi VN30 chốt 1,952.40.",
    "Khối ngoại bán ròng 1,032.50 tỷ trong tuần.",
    "Nếu VNINDEX giảm 2% thì hạ tỷ trọng.",
    # thanh khoản của mã / ngành mở đầu dòng, không phải GTGD thị trường
    "HPG tăng 3.2%, khối lượng cao hơn 45% so với TB20 phiên.",
    "HPG (+3.2%), thanh khoản tăng 45% so với phiên trước.",
    "HPG bật mạnh, khối lượng tăng 45% so với phiên trước.",
    "1. **HPG** — Giá 27,500, KLGD +45% so với TB20 phiên.",
    "Nhóm Ngân hàng dẫn dắt với GTGD 5,200 tỷ, tăng 25% so với phiên trước.",
    "GTGD ngành Thép 1,200 tỷ, tăng 50% so với phiên trước.",
    "Khối lượng khớp lệnh HPG đạt 50 triệu cp, gấp đôi, tăng 100% so với phiên trước.",
    "VNINDEX đóng cửa -0.70%. HPG đóng cửa 27,500, phiên tăng thứ ba liên tiếp.",
    # chữ đã mang dấu, có trạng từ chen giữa
    "GTGD 16,000 tỷ, giảm mạnh 11% so với TB20 phiên.",
    "GTGD 16,000 tỷ, giảm khoảng 11% so với TB20 phiên.",
    "GTGD 16,000 tỷ, thấp hơn khoảng 11% so với TB20 phiên.",
    "Trong 5 phiên gần nhất, VNINDEX giảm 1.9%.",
    "Sau 5 phiên, VNINDEX giảm 1.9%.",
    "Độ rộng yếu, lực cầu tích cực ở vài mã.",
])
def test_guards_leave_correct_facts_of_other_subjects_alone(line):
    assert _guarded(line) == line


@pytest.mark.parametrize("line, good, bad", [
    ("VNINDEX đóng cửa 1,734.75, tăng -24% so với phiên trước.",
     "giảm 0.70% so với phiên trước", "24%"),
    ("Chỉ số tăng mạnh +51% so với phiên trước.", "giảm 0.70% so với phiên trước", "51%"),
    ("Thị trường tăng 1.2% so với phiên trước.", "giảm 0.70% so với phiên trước", "1.2%"),
    ("Đóng cửa tăng 1.2% so với phiên trước.", "giảm 0.70% so với phiên trước", "1.2%"),
    ("FPT tăng 3.2%, VNINDEX tăng 1.2% so với phiên trước.",
     "FPT tăng 3.2%, VNINDEX giảm 0.70% so với phiên trước", "1.2%"),
    ("**Kết quả phiên:** VNINDEX đóng cửa giảm 1.36% / GTGD 16,000 tỷ.",
     "VNINDEX đóng cửa giảm 0.70%", "1.36%"),
    ("Từ đầu năm VNINDEX tăng 18.3%, phiên nay giảm 2.5%.",
     "tăng 18.3%, phiên nay giảm 0.70%", "2.5%"),
    ("GTGD 16,000 tỷ, tăng 10% so với phiên trước.", "tăng 33% so với phiên trước", "10%"),
    ("VNINDEX giảm 0.70%, thanh khoản tăng 10% so với phiên trước.",
     "thanh khoản tăng 33% so với phiên trước", "10%"),
    ("Thanh khoản toàn thị trường thấp hơn phiên trước.", "cao hơn phiên trước", "thấp hơn"),
    ("GTGD 16,000 tỷ (+4% vs TB5 phiên, +10% vs phiên trước).",
     "+14% vs TB5 phiên, +33% vs phiên trước", "+10%"),
    ("Thanh khoản thấp hơn TB5 phiên (+14%).", "cao hơn TB5 phiên (+14%)", "thấp hơn"),
    ("Khối ngoại bán ròng 380 tỷ, GTGD 16,000 tỷ thấp hơn 14% so với TB5 phiên (14,000 tỷ).",
     "GTGD 16,000 tỷ cao hơn 14%", "thấp hơn"),
    ("VNINDEX đóng cửa -0.70%, một phiên tăng điểm nhẹ sau 3 phiên giảm.",
     "một phiên giảm điểm nhẹ sau 3 phiên giảm", "tăng"),
    ("Độ rộng thị trường tích cực, khối ngoại bán ròng mạnh.",
     "Độ rộng thị trường trái chiều, khối ngoại bán ròng mạnh", "tích cực"),
    ("Độ rộng, với 26% mã trên MA200, vẫn tích cực.", "vẫn trái chiều", "tích cực"),
    ("Kịch bản chính: VNINDEX đóng cửa trên 1,801.99.", "trên 1,780.50", "1,801.99"),
    ("VN30 chốt 1,952.40, VNINDEX hướng lên 1,801.99.",
     "VN30 chốt 1,952.40, VNINDEX hướng lên 1,780.50", "1,801.99"),
    ("VNINDEX thua VN30, mốc cần giữ 1,801.99.", "mốc cần giữ 1,780.50", "1,801.99"),
    # chủ của mốc "đóng cửa" quyết, không phải chủ thể gần chữ "phiên"
    ("VNINDEX đóng cửa 1,734.75 (-0.70%), GTGD 16,000 tỷ, khối ngoại bán ròng 380 tỷ — phiên "
     "tăng điểm nhẹ.", "— phiên giảm điểm nhẹ", "phiên tăng"),
    ("VNINDEX đóng cửa 1,734.75 (-0.70%) nhờ VCB và VHM — phiên tăng điểm nhẹ.",
     "— phiên giảm điểm nhẹ", "phiên tăng"),
    ("**Kết quả phiên:** VNINDEX 1,734.75 (-0.70%), RSI 48 — phiên tăng điểm.",
     "— phiên giảm điểm", "phiên tăng"),
    # khung tuần / "sau N phiên …" chỉ là bối cảnh của một % trong ngày
    ("Chốt tuần, VNINDEX tăng 1.2% trong phiên hôm nay.", "VNINDEX giảm 0.70%", "1.2%"),
    ("Khép lại tuần này, VNINDEX tăng 1.2% trong phiên hôm nay.", "VNINDEX giảm 0.70%", "1.2%"),
    ("Phiên đầu tuần này VNINDEX tăng 1.2%.", "VNINDEX giảm 0.70%", "1.2%"),
    ("Phiên thứ Ba tuần này, VNINDEX tăng 1.2%.", "VNINDEX giảm 0.70%", "1.2%"),
    ("VNINDEX tăng 1.2% so với phiên cuối tuần trước.", "VNINDEX giảm 0.70%", "1.2%"),
    ("VNINDEX đóng cửa 1,734.75 dù HPG đóng cửa tăng, phiên tăng điểm.",
     "phiên giảm điểm", "phiên tăng"),
    ("Sau 5 phiên điều chỉnh, VNINDEX tăng 1.2%.", "VNINDEX giảm 0.70%", "1.2%"),
    ("Sau hai tuần đi ngang, VNINDEX tăng 1.2%.", "VNINDEX giảm 0.70%", "1.2%"),
    ("VNINDEX tăng 1.2% sau 2 phiên giằng co.", "VNINDEX giảm 0.70%", "1.2%"),
    # chủ thể chen giữa không giành chủ ngữ của VNINDEX / GTGD
    ("VNINDEX, với lực đỡ từ VHM và VIC, tăng 1.2% so với phiên trước.", "giảm 0.70%", "1.2%"),
    ("VNINDEX chịu sức ép từ khối ngoại, tăng 1.2% so với phiên trước.", "giảm 0.70%", "1.2%"),
    ("VNINDEX được nhóm Ngân hàng nâng đỡ, tăng 1.2% so với phiên trước.", "giảm 0.70%", "1.2%"),
    ("Sàn HOSE tăng 1.2% so với phiên trước.", "giảm 0.70%", "1.2%"),
    ("GTGD đạt 16,000 tỷ, trong đó VHM chiếm 9%, thấp hơn 25% so với TB5 phiên.",
     "cao hơn 14% so với TB5 phiên", "25%"),
    ("GTGD 16,000 tỷ, dẫn đầu là nhóm Ngân hàng, thấp hơn trung bình 5 phiên.",
     "cao hơn trung bình 5 phiên", "thấp hơn"),
    ("GTGD 16,000 tỷ, khối ngoại bán ròng 380 tỷ, tăng 10% so với phiên trước.",
     "tăng 33% so với phiên trước", "10%"),
    ("GTGD 16,000 tỷ, cải thiện 10% so với phiên trước.", "33% so với phiên trước", "10%"),
    ("Nhóm Thép dẫn dắt, thanh khoản toàn thị trường tăng 10% so với phiên trước.",
     "tăng 33% so với phiên trước", "10%"),
    ("GTGD 16,000 tỷ, giảm khoảng 20% so với TB20 phiên.", "giảm khoảng 11% so với TB20", "20%"),
    ("Độ rộng hồi phục tích cực dù chỉ 26% mã trên MA200.", "hồi phục trái chiều", "tích cực"),
    ("Độ rộng cải thiện, tích cực với 26% mã trên MA200.", "cải thiện, trái chiều", "tích cực"),
    ("Độ rộng không còn yếu, chuyển sang tích cực.", "chuyển sang trái chiều", "tích cực"),
])
def test_guards_still_correct_wrong_index_and_gtgd_claims(line, good, bad):
    out = _guarded(line)
    assert good in out and bad not in out


def test_pinned_headlines_are_not_rewritten_by_number_guards():
    from vnstock_brief_guards import apply_brief_guards
    titles = ["Giá vàng tăng 2.1% so với phiên trước, lên đỉnh 3 tháng",
              "Dầu Brent giảm 3.4% so với phiên trước sau quyết định của OPEC+",
              "VN-Index tăng 1.2% trong phiên sáng 21/12, hướng lên 1,801.99",
              "Thanh khoản thấp hơn phiên trước, đóng cửa phiên tăng điểm"]
    ctx = {**_OWNER_CTX, "market_news": [
        {"title": t, "_sentiment": "neutral", "_impact": "", "source_feed": "CafeF",
         "_date_sort": "2026-12-22"} for t in titles]}
    out = apply_brief_guards(
        "## 📊 Tổng kết phiên\nVNINDEX tăng 1.2% so với phiên trước.\n\n"
        "## 📰 Tin kinh tế/chính trị\n- x\n", ctx)
    for t in titles:
        assert t in out
    assert "VNINDEX giảm 0.70% so với phiên trước" in out      # ngoài mục tin vẫn sửa


def test_unsigned_pct_after_lower_word_reads_as_negative():
    """"thấp hơn 11% so với TB20" ĐÚNG từng bị đổi thành "thấp hơn -11%"."""
    good = "GTGD 16,000 tỷ, thấp hơn 11% so với TB20 phiên."
    assert good in _guarded(good)
    assert good in _guarded("GTGD 16,000 tỷ, thấp hơn 30% so với TB20 phiên.")
    assert "cao hơn 14% so với TB5" in _guarded("GTGD 16,000 tỷ, cao hơn 14% so với TB5 phiên.")
