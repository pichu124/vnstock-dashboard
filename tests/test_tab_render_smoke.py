"""Render thử tab Thị trường + 5 panel brief bằng Streamlit GIẢ.

Vì sao cần: đợt tách 12/08 kéo ~2.400 dòng UI ra khỏi hai hàm khổng lồ. Suite
cũ chỉ soi được phần THUẦN (định dạng, nhận định, sparkline) — phần render thì
không test nào chạm tới, nên lỗi kiểu "cắt khối ra mà quên truyền một biến"
chỉ lộ khi mở dashboard bằng mắt.

Test này chạy THẲNG `render_market_tab()` / `render_brief_panel()` với một
Streamlit giả. Nó KHÔNG kiểm giao diện đẹp hay số đúng — chỉ trả lời đúng một
câu: **code có chạy hết không, hay nổ giữa chừng**. Đó lại chính là rủi ro của
một đợt refactor.

Giới hạn (nói rõ để không tưởng bở):
* Streamlit giả luôn trả về "không bấm" cho mọi nút → nhánh sau khi bấm không
  chạy (train, scan, sinh brief — những thứ tốn tiền/thời gian thật).
* `vnstock_dashboard` bị thay bằng stub, vì module thật dựng UI ngay khi
  import nên không import nổi trong pytest.
* Chạy được KHÔNG có nghĩa là hiển thị đúng — vẫn cần liếc mắt một lần sau
  khi merge.
"""
import re
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from tests.conftest import needs

ROOT = Path(__file__).resolve().parent.parent
_SECTORS = ["Ngân hàng", "Thép & Kim loại", "Công nghệ"]


class _Ctx(MagicMock):
    """Widget vừa là giá trị vừa là context manager (`with st.expander(...)`)."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _fake_streamlit():
    st = MagicMock()
    st.columns = lambda spec=2, **k: [
        _Ctx() for _ in (range(spec) if isinstance(spec, int) else spec)]
    st.tabs = lambda labels, **k: [_Ctx() for _ in labels]
    for name in ("expander", "container", "form", "spinner", "status", "empty", "popover"):
        setattr(st, name, lambda *a, **k: _Ctx())
    st.sidebar = _Ctx()
    st.session_state = {}
    st.cache_data = lambda *a, **k: (lambda f: f)
    st.cache_resource = lambda *a, **k: (lambda f: f)
    st.fragment = lambda *a, **k: (lambda f: f)
    # Không bấm gì cả — nhánh "sau khi bấm" là việc thật (train/scan/gọi LLM).
    st.button = lambda *a, **k: False
    st.checkbox = lambda *a, **k: False
    st.toggle = lambda *a, **k: False
    st.radio = lambda label, options=(), **k: (list(options)[0] if len(options) else None)
    st.selectbox = lambda label, options=(), **k: (list(options)[0] if len(options) else None)
    st.multiselect = lambda *a, **k: []
    st.text_input = lambda *a, **k: ""
    st.text_area = lambda *a, **k: ""
    st.slider = lambda label, *a, **k: (a[0] if a else 0)
    # Widget nào QUÊN khai ở đây sẽ trả về MagicMock, và dòng `if giá_trị > 0`
    # ngay sau đó ném TypeError → panel rơi vào `except` rồi tự tắt. Test vẫn
    # XANH mà không soi gì cả (đúng ca `select_slider` bị sót, phát hiện 13/08).
    # `test_no_panel_silently_disables_itself` bên dưới là lưới chặn ca đó.
    st.select_slider = lambda label, options=(), value=None, **k: (
        value if value is not None else (list(options)[0] if len(options) else 0))
    st.number_input = lambda label, min_value=0, max_value=None, value=0, **k: value
    st.date_input = lambda *a, **k: __import__("datetime").date(2026, 8, 12)
    st.color_picker = lambda *a, **k: "#000000"
    st.file_uploader = lambda *a, **k: None
    st.feedback = lambda *a, **k: None
    st.data_editor = lambda df=None, *a, **k: df
    return st


def _stateful_tabs(open_idx):
    """`st.tabs` của streamlit có tab lười (1.56: `on_change` + `.open`): chỉ tab `open_idx` mở."""
    def tabs(labels, *, key=None, on_change="ignore"):
        out = [_Ctx() for _ in labels]
        for i, t in enumerate(out):
            t.open = (i == open_idx) if on_change != "ignore" else None
        return out
    return tabs


def _sector_df():
    n = len(_SECTORS)
    cols = {"Ngành": _SECTORS, "Số mã": [10, 5, 3]}
    for c, base in (("Vốn hoá (tỷ)", 1e6), ("Freefloat (tỷ)", 3e5), ("GTGD TB (tỷ)", 500),
                    ("Vol Avg 5", 10.0), ("Vol Avg 10", 9.0), ("Vol Avg 20", 8.0),
                    ("AVG 5-10 %", 5.0), ("AVG 10-20 %", 2.0),
                    ("Vol 5/Free %", 0.5), ("Vol 10/Free %", 0.4), ("Vol 20/Free %", 0.6),
                    ("Vol 5/20 %", 120.0),
                    ("Net BS 1T", 10.0), ("Net BS 1M", 20.0),
                    ("Net BS 3M", 30.0), ("Net BS 6M", 40.0),
                    ("NN 1T (tỷ)", 100.0), ("NN 1M (tỷ)", 200.0), ("NN 3M (tỷ)", 300.0),
                    ("Biên 1T (%)", 2.0), ("Biên 1M (%)", 3.0), ("Biên 3M (%)", 4.0),
                    ("Giá 1T %", 1.5), ("Giá 1M %", 3.0), ("Giá 3M %", 5.0)):
        # dấu xen kẽ để chạm cả nhánh xanh lẫn đỏ của bảng màu
        cols[c] = [base * s for s in (1, -0.5, 0.2)][:n]
    return pd.DataFrame(cols)


def _ticker_df():
    df = _sector_df().rename(columns={"Ngành": "_x"})
    df.insert(0, "Mã", ["VCB", "HPG", "FPT"])
    df.insert(1, "Ngành", _SECTORS)
    return df.drop(columns=["_x", "Số mã"])


def _index_df():
    return pd.DataFrame({
        "time": pd.bdate_range(end="2026-08-12", periods=90),
        "VNINDEX": np.linspace(1200, 1300, 90),
        "VNINDEX_chg": np.linspace(-1, 1, 90),
    })


def _stub_dashboard(sector_df=None, index_df=None):
    """`vnstock_dashboard` thật dựng UI ngay khi import → phải stub."""
    m = types.ModuleType("vnstock_dashboard")
    m.INDEX_SYMBOLS = ["VNINDEX"]
    m.VN30_SYMBOLS = ["VCB"]
    m.WSS_AVAILABLE = False
    m.load_market_overview = lambda *a, **k: (
        sector_df if sector_df is not None else pd.DataFrame())
    m.load_index_overview = lambda days=90: (
        index_df if index_df is not None else pd.DataFrame())
    m.load_live_quote = lambda *a, **k: {}
    m.load_price_history = lambda *a, **k: pd.DataFrame()
    m.load_screener_results = lambda *a, **k: None
    m.PRICES_DIR = ROOT / "data_warehouse" / "prices"
    return m


def _fake_analyzer():
    """Lớp chấm điểm quant — thay bằng bản giả.

    KHÔNG phải để test chạy được (bản thật chạy được), mà để test chạy NHANH và
    ỔN ĐỊNH: bản thật đọc quarantine, ex-div, session stats, foreign flow từ đĩa.
    Đo trên máy user 13/08: ba test render này ngốn 20.5s = 19% cả vòng lặp
    `--fast`, gần hết là I/O của lớp này. Test ở đây soi CODE RENDER của mình,
    không soi thuật toán chấm điểm (đã có test riêng).
    """
    m = types.ModuleType("vnstock_market_analyzer")
    m.compute_scores = lambda df, presets=None, index_returns=None, exdiv_map=None: {"n": len(df)}
    m.market_regime = lambda scores, breadth: {
        "regime": "RISK-ON", "conviction": 0.42, "detail": "smoke"}
    m.format_row = lambda row, name_col="Ngành": [
        f"{row[name_col]} `{row['composite']:+.2f}`", "  dòng phụ"]
    m.build_preset_sets = lambda x: None
    m.compute_index_returns = lambda df, index_col="VNINDEX": {"1T": 1.2, "1M": -0.4, "3M": 5.6}
    m.load_quarantine_tickers = lambda: set()
    m.load_recent_exdiv = lambda days_back=7: {}
    m.session_timing_signal = lambda t, h, index_name="VNINDEX": {"signal": "N/A", "detail": ""}

    def _rank(df, scores, n_top=5, n_bot=5, name_col="Ngành", quarantined=None):
        names = list(df[name_col])
        rows = [{name_col: n, "composite": round(1.5 - i, 2)} for i, n in enumerate(names)]
        return {"top": rows[:n_top], "avoid": list(reversed(rows))[:n_bot],
                "stealth": rows[1:2], "distribution": rows[:1], "rotation": rows[:2]}
    m.rank = _rank
    return m


def _fake_memory():
    """Bộ nhớ brief (SQLite) — bản giả TRẢ RỖNG, không phải MagicMock.

    Cố ý: MagicMock sẽ làm panel rơi vào nhánh `except` rồi in "panel disabled",
    tức test không còn soi thân panel nữa — nhanh hơn mà mất tác dụng. Trả rỗng
    thì panel chạy hết nhánh "chưa có dữ liệu", đúng cảnh máy vừa dựng lại.
    """
    m = types.ModuleType("vnstock_memory")
    m.init_db = lambda *a, **k: None
    m.get_active_family = lambda *a, **k: None
    m.best_strategies = lambda *a, **k: []
    m.open_recommendations = lambda *a, **k: []
    m.recommendation_performance = lambda *a, **k: {}
    m.recent_closed_recommendations = lambda *a, **k: []
    m.outcome_distribution = lambda *a, **k: {}
    m.family_history = lambda *a, **k: []
    m.latest_backtest = lambda *a, **k: None
    m.update_rating = lambda *a, **k: None
    m.top_rated_briefs = lambda *a, **k: []
    m.recent_briefs = lambda *a, **k: []
    m._conn = lambda *a, **k: None
    return m


@pytest.fixture
def render_env(monkeypatch):
    """Cài Streamlit giả + stub các module ĐỌC ĐĨA, rồi nạp lại module tab."""
    st = _fake_streamlit()
    monkeypatch.setitem(sys.modules, "streamlit", st)
    monkeypatch.setitem(sys.modules, "streamlit.components", MagicMock())
    monkeypatch.setitem(sys.modules, "streamlit.components.v1", MagicMock())

    monkeypatch.setitem(sys.modules, "vnstock_market_analyzer", _fake_analyzer())
    monkeypatch.setitem(sys.modules, "vnstock_memory", _fake_memory())
    sess = types.ModuleType("vnstock_session_stats")
    sess.load_session_stats_history = lambda *a, **k: {}
    sess.load_session_stats = lambda *a, **k: {}
    monkeypatch.setitem(sys.modules, "vnstock_session_stats", sess)
    return st


def _load(name):
    import importlib
    mod = importlib.import_module(name)
    return importlib.reload(mod)


def test_market_tab_renders_with_no_data(render_env, monkeypatch):
    """Kho trống / loader chết — đường đi hay gặp nhất khi máy vừa dựng lại."""
    monkeypatch.setitem(sys.modules, "vnstock_dashboard", _stub_dashboard())
    _load("dashboard.market_tab").render_market_tab()


def test_market_tab_renders_with_data(render_env, monkeypatch):
    """Có data thì bảng ngành, thang màu, sparkline, treemap, nhận định đều
    chạy — đúng những chỗ vừa bị kéo ra module khác."""
    monkeypatch.setitem(sys.modules, "vnstock_dashboard",
                        _stub_dashboard(_sector_df(), _index_df()))
    render_env.session_state["_mkt_ticker_data"] = _ticker_df()
    _load("dashboard.market_tab").render_market_tab()


@pytest.mark.parametrize("direction", ["↓ Giảm", "↑ Tăng"])
def test_sector_table_sorts_by_composite(render_env, monkeypatch, direction):
    """"Composite" là lựa chọn sắp xếp MẶC ĐỊNH nhưng không phải cột của bảng ngành ⇒ từng bị
    bỏ qua im lặng. Điểm phải dính đúng ngành dù bộ chấm trả dòng theo thứ tự khác."""
    scores = {"Ngân hàng": 0.1, "Thép & Kim loại": 0.9, "Công nghệ": -0.5}

    def _scores(df, presets=None, index_returns=None, exdiv_map=None):
        assert index_returns == {"1T": 1.2, "1M": -0.4, "3M": 5.6}     # cùng benchmark với nhận định
        out = pd.DataFrame({"composite": df["Ngành"].map(scores)}, index=df.index)
        return out.iloc[::-1]
    sys.modules["vnstock_market_analyzer"].compute_scores = _scores
    monkeypatch.setitem(sys.modules, "vnstock_dashboard",
                        _stub_dashboard(_sector_df(), _index_df()))
    st = render_env
    st.session_state["_mkt_ticker_data"] = _ticker_df()
    st.selectbox = lambda label, options=(), key=None, **k: (
        direction if key == "mkt_sort_dir" else list(options)[0])

    _load("dashboard.market_tab").render_market_tab()

    table = next(s for s in (str(c.args[0]) for c in st.markdown.call_args_list if c.args)
                 if "<table" in s and "Freefloat" in s)
    rows = [next(n for n in _SECTORS if n in r) for r in table.split("<tr")[2:]]
    want = sorted(_SECTORS, key=scores.get, reverse=direction == "↓ Giảm")
    assert rows == want


def test_market_tab_renders_when_drilldown_sector_selected(render_env, monkeypatch):
    """Drill-down dùng THANG MÀU RIÊNG (`_dd_amp_color`) — chính chỗ trước đây
    là bản chép của thang bảng tổng."""
    monkeypatch.setitem(sys.modules, "vnstock_dashboard",
                        _stub_dashboard(_sector_df(), _index_df()))
    st = render_env
    st.session_state["_mkt_ticker_data"] = _ticker_df()
    st.selectbox = lambda label, options=(), **k: (
        "Ngân hàng" if "ngành" in str(label).lower() and "Ngân hàng" in list(options)
        else (list(options)[0] if len(options) else None))
    _load("dashboard.market_tab").render_market_tab()


def test_custom_sector_drilldown_is_not_empty(render_env, monkeypatch):
    """Ca user báo 13/08: bấm vào "Họ VIN" ra "Không có dữ liệu ticker".

    Bảng MÃ giữ `Ngành` = ngành GỐC (VIC/VHM = Bất động sản), nên lọc theo nhãn
    nhóm luôn rỗng. Đây là test đi ĐÚNG đường user bấm, khác với test đơn vị ở
    `test_custom_sector_drilldown.py` chỉ soi hàm lọc."""
    sectors = _sector_df()
    sectors.loc[0, "Ngành"] = "Họ VIN"          # nhóm tuỳ biến xuất hiện ở bảng ngành
    monkeypatch.setitem(sys.modules, "vnstock_dashboard",
                        _stub_dashboard(sectors, _index_df()))

    ticks = _ticker_df()
    ticks["Mã"] = ["VIC", "VHM", "FPT"]
    ticks["Ngành"] = ["Bất động sản", "Bất động sản", "Công nghệ"]  # KHÔNG mã nào là "Họ VIN"

    st = render_env
    st.session_state["_mkt_ticker_data"] = ticks
    st.selectbox = lambda label, options=(), **k: (
        "Họ VIN" if "Họ VIN" in list(options)
        else (list(options)[0] if len(options) else None))
    said = []
    st.info = lambda *a, **k: said.append(str(a[0]) if a else "")

    _load("dashboard.market_tab").render_market_tab()

    assert not [s for s in said if "Không có dữ liệu ticker" in s], (
        "Drill-down nhóm tuỳ biến vẫn rỗng — dùng vnstock_sectors.rows_for_sector")


def test_brief_panel_renders(render_env):
    """5 panel con vừa tách — nổ ở đây nghĩa là cắt khối mà rơi mất biến."""
    _load("dashboard.market_brief_panel").render_brief_panel()


@pytest.mark.parametrize("mod,fn", [
    ("dashboard.brief_agent_settings", "render_agent_settings"),
    ("dashboard.brief_run_panel", "render_brief_runner"),
    ("dashboard.brief_accuracy_panel", "render_accuracy_widget"),
    ("dashboard.brief_history_panel", "render_brief_history"),
    ("dashboard.brief_strategy_panel", "render_strategy_panel"),
])
def test_each_brief_subpanel_renders_on_its_own(render_env, mod, fn):
    """Gọi lẻ từng panel: panel phải tự đứng được, không dựa vào biến mà panel
    trước tình cờ để lại."""
    getattr(_load(mod), fn)()


def test_no_panel_silently_disables_itself(render_env):
    """Panel nào cũng bọc `try/except` rộng để một panel hỏng không kéo sập cả
    tab — rất đúng cho production, nhưng nó cũng NUỐT luôn giá trị của smoke
    test: panel rơi vào `except` thì test vẫn xanh mà chẳng soi gì.

    Đã dính thật (13/08): Streamlit giả sót `select_slider` → panel Lịch sử
    tự tắt, mà test vẫn báo PASS. Lưới này bắt đúng ca đó."""
    st = render_env
    said = []
    for name in ("caption", "warning", "error", "info"):
        setattr(st, name, lambda *a, _s=said, **k: _s.append(str(a[0]) if a else ""))

    _load("dashboard.market_brief_panel").render_brief_panel()

    disabled = [s for s in said
                if "disabled" in s.lower() or "Không tìm thấy" in s]
    assert not disabled, "Panel tự tắt thay vì chạy thân:\n  " + "\n  ".join(disabled)


class TestAllocationBriefButtonBranch:
    """Nhánh SAU KHI BẤM nút "📝 Tạo brief phân bổ" — chỗ smoke thường né.

    Bug user bắt 13/08, ngay lần bấm nút THẬT đầu tiên: generate_brief trả
    kèm metadata `_brief_ids` (list N id) / `_warnings` (dict); vòng for cũ
    mổ `(text, err)` NGAY TRONG câu for — trước cả dòng lọc key "_" — nên
    brief càng THÀNH CÔNG (4 agent → _brief_ids 4 phần tử) càng chắc nổ
    "too many values to unpack (expected 2)". Panel bọc try/except nên chỉ
    hiện hộp đỏ "Không render được sub tab Phân bổ" SAU khi đã vẽ đủ brief.
    """

    def _st_pressed(self, monkeypatch):
        st = _fake_streamlit()
        st.button = lambda label, *a, key=None, **k: key == "_al_brief"
        monkeypatch.setitem(sys.modules, "streamlit", st)   # `ui.section` tự import streamlit
        return st

    def test_brief_button_survives_metadata_keys(self, monkeypatch):
        import vnstock_brief as vb
        import vnstock_memory as mem
        from dashboard.allocation_tab import _render_brief

        realistic = {
            "Gemini 3.5 Flash": ("brief A", None),
            "Mistral Small": ("brief B", None),
            "Cerebras GPT-OSS-120B": ("", "429 rate limit"),
            "_brief_ids": [101, 102, 103, 104],   # thủ phạm: 4 phần tử ≠ 2
            "_warnings": {"Gemini 3.5 Flash": ["1 câu bị guard sửa"]},
        }
        monkeypatch.setattr(vb, "generate_brief", lambda *a, **k: dict(realistic))
        monkeypatch.setattr(mem, "recent_briefs", lambda *a, **k: [])

        st = self._st_pressed(monkeypatch)
        _render_brief(st)          # trước fix: ValueError ngay dòng for

        rendered = " | ".join(str(c.args[0]) if c.args else ""
                              for c in st.markdown.call_args_list)
        assert "brief A" in rendered and "brief B" in rendered
        assert "_brief_ids" not in rendered   # metadata không hiện như agent

    def test_all_agents_failed_shows_error_not_crash(self, monkeypatch):
        import vnstock_brief as vb
        import vnstock_memory as mem
        from dashboard.allocation_tab import _render_brief

        monkeypatch.setattr(vb, "generate_brief", lambda *a, **k: {
            "Gemini 3.5 Flash": ("", "hết quota"),
            "_no_available": ("", "3 key đều thiếu"),
            "_brief_ids": [],                  # list rỗng: unpack cũng nổ
        })
        monkeypatch.setattr(mem, "recent_briefs", lambda *a, **k: [])

        st = self._st_pressed(monkeypatch)
        _render_brief(st)
        assert st.error.called                # báo lỗi tử tế, không crash


def test_agent_settings_two_rows_same_type_have_unique_keys(render_env, monkeypatch):
    """Nút "➕ Thêm agent" luôn tạo type TRÙNG (defaults đã đủ mọi type). Key
    widget đặt theo type ⇒ lượt rerun kế nổ StreamlitDuplicateElementKey, mất
    cả khối brief — và lỗi dính mãi vì file cấu hình nằm trong kho dùng chung."""
    import vnstock_brief as vb
    monkeypatch.setattr(vb, "load_agent_configs", lambda: [
        {"type": "gemini", "name": "Gemini A", "model": "m-a", "enabled": True},
        {"type": "gemini", "name": "Gemini B", "model": "m-b", "enabled": False},
    ])
    st = render_env
    seen: set = set()

    def _unique(fn):
        def wrapped(*a, key=None, **k):
            if key is not None:
                if key in seen:
                    raise RuntimeError(f"StreamlitDuplicateElementKey: {key}")
                seen.add(key)
            return fn(*a, key=key, **k)
        return wrapped

    for name in ("checkbox", "text_input", "button", "selectbox"):
        setattr(st, name, _unique(getattr(st, name)))

    _load("dashboard.brief_agent_settings").render_agent_settings()


def test_accuracy_widget_does_not_rank_tiny_sample_first(render_env, monkeypatch):
    """Lỗi họ 13/08 ("0/2 hiện 0%"): widget in thẳng accuracy thô và trao 🥇
    cho agent mới chấm 1 brief. Agent 1/1 không được hiện "100%" và không được
    đứng trên agent đã chấm 12/20."""
    import vnstock_brief as vb
    monkeypatch.setattr(sys.modules["vnstock_memory"], "recent_briefs",
                        lambda *a, **k: [{"agent_name": "x"}])

    def _slot(n_match, n_eval):
        return {"n_total": n_eval, "n_evaluated": n_eval, "n_match": n_match,
                "accuracy": n_match / n_eval, "stance_dist": {},
                "reliable": n_eval >= vb._ACCURACY_MIN_SAMPLE}
    monkeypatch.setattr(vb, "agent_accuracy_summary", lambda *a, **k: {
        "Lucky": _slot(1, 1), "Steady": _slot(12, 20)})

    st = render_env
    _load("dashboard.brief_accuracy_panel").render_accuracy_widget()

    cards = [str(c.args[0]) for c in st.markdown.call_args_list
             if c.args and "<div" in str(c.args[0])]
    assert len(cards) == 2, cards
    assert "Steady" in cards[0] and "🥇" in cards[0]
    assert "100%" not in cards[1] and "🥇" not in cards[1]


def test_brief_panels_read_vnindex_once_per_rerun(render_env, monkeypatch):
    """Widget accuracy + Lịch sử brief từng đọc parquet VNINDEX 3 lần MỖI lượt
    rerun tab Thị trường (widget qua `agent_accuracy_summary`; Lịch sử qua
    `_load_vnindex_closes` rồi `agent_accuracy_summary` đọc LẠI), không cache,
    chạy cả khi expander đóng."""
    import functools
    from datetime import date
    import vnstock_brief as vb
    calls = []
    closes = pd.Series([1200.0, 1210.0], index=[date(2026, 10, 14), date(2026, 10, 15)])
    monkeypatch.setattr(vb, "_load_vnindex_closes", lambda: calls.append(1) or closes)
    monkeypatch.setattr(sys.modules["vnstock_memory"], "recent_briefs", lambda *a, **k: [
        {"agent_name": "A", "brief_date": "2026-10-14",
         "output": "## TLDR\nStance ngày mai: TĂNG."}])
    st = render_env
    memo = {}   # như Streamlit thật: cache theo HÀM, sống qua các lần bọc lại
    st.cache_data = lambda *a, **k: (lambda f: memo.setdefault(f, functools.cache(f)))
    said = _said_captions(st)

    _load("dashboard.brief_accuracy_panel").render_accuracy_widget()
    _load("dashboard.brief_history_panel").render_brief_history()

    assert not [s for s in said if "disabled" in s.lower()], said
    assert len(calls) == 1
    cards = [str(c.args[0]) for c in st.markdown.call_args_list
             if c.args and "matched" in str(c.args[0])]
    assert cards and "1 / 1 matched" in cards[0]    # chuỗi nạp sẵn tới được phép chấm


def _fake_brief_db(rows_by_id):
    """`vnstock_memory._conn()` giả: chỉ trả hàng khi truy vấn ĐÚNG id."""
    from contextlib import contextmanager

    class _Cur:
        def __init__(self, row):
            self._row = row

        def fetchone(self):
            return self._row

    class _Conn:
        def execute(self, sql, params=()):
            return _Cur(next((rows_by_id[p] for p in params if p in rows_by_id), None))

    @contextmanager
    def _conn():
        yield _Conn()
    return _conn


def test_brief_runner_rating_uses_returned_brief_id(render_env, monkeypatch):
    """Brief lưu theo ngày PHIÊN, ô ⭐ cũ dò theo `now().date()` ⇒ T7/CN (hay
    sau nửa đêm) ô chấm sao im lặng biến mất. Id đã có sẵn ở `_brief_ids`."""
    import vnstock_stance_track
    monkeypatch.setattr(vnstock_stance_track, "summary_line", lambda *a, **k: None)
    monkeypatch.setattr(sys.modules["vnstock_memory"], "_conn",
                        _fake_brief_db({7: {"id": 7, "user_rating": None}}))
    st = render_env
    st.session_state["_brief_results"] = {"A": ("brief text", None),
                                          "_brief_ids": {"A": 7}}
    st.session_state["_brief_type"] = "afternoon"
    keys = []
    st.select_slider = lambda label, options=(), value=None, key=None, **k: (
        keys.append(key) or value)

    _load("dashboard.brief_run_panel").render_brief_runner()

    assert "_rate_7_v" in keys


def _said_captions(st):
    said = []
    st.caption = lambda *a, **k: said.append(str(a[0]) if a else "")
    return said


def test_strategy_panel_reports_broken_block_instead_of_hiding(render_env, monkeypatch):
    """Khối con lỗi từng `except: pass` ⇒ kiểm định / tầng vị thế biến mất
    không dấu vết. Phải hạ xuống caption "disabled" kèm lỗi."""
    import vnstock_strategy
    monkeypatch.setattr(vnstock_strategy, "strategy_health",
                        lambda *a, **k: {"state": "insufficient"})
    mem = sys.modules["vnstock_memory"]
    monkeypatch.setattr(mem, "get_active_family", lambda *a, **k: {
        "id": 1, "name": "S1", "family_id": "f1", "params_json": "{}"})

    def _boom(*a, **k):
        raise RuntimeError("db hỏng")
    monkeypatch.setattr(mem, "latest_backtest", _boom)
    said = _said_captions(render_env)

    _load("dashboard.brief_strategy_panel").render_strategy_panel()

    assert [s for s in said if "disabled" in s and "db hỏng" in s], said


@pytest.mark.parametrize("rule,old", [(None, True), (2, False)])
def test_strategy_panel_flags_verdicts_graded_by_the_old_fill_rule(
        render_env, monkeypatch, rule, old):
    """Backtest trước 23/12 coi mọi lệnh là khớp ở entry ⇒ "ĐẠT" cũ phải được nói
    rõ là chấm theo luật cũ, ở CẢ hai tầng; không tự hạ chiến lược."""
    import json

    import vnstock_strategy
    monkeypatch.setattr(vnstock_strategy, "strategy_health",
                        lambda *a, **k: {"state": "insufficient"})
    mem = sys.modules["vnstock_memory"]
    monkeypatch.setattr(mem, "get_active_family", lambda *a, **k: {
        "id": 1, "name": "S1", "family_id": "f1", "params_json": "{}"})
    val = {"passed": True, "p_value_sharpe": 0.01, "reasons": [],
           **({"fill_rule": rule} if rule else {})}
    monkeypatch.setattr(mem, "latest_backtest", lambda *a, **k: {
        "n_trades": 50, "metrics_json": json.dumps({"validation": val, "n_no_fill": 7})})
    monkeypatch.setattr(mem, "outcome_distribution", lambda *a, **k: {"tp": 1, "no_fill": 3})
    st = render_env
    said = _said_captions(st)

    _load("dashboard.brief_strategy_panel").render_strategy_panel()

    warned = [str(c.args[0]) for c in st.warning.call_args_list if c.args]
    assert any("luật cũ" in w for w in warned) is old
    assert any("Tầng vị thế" in s and "luật cũ" in s for s in said) is old
    assert any("Kiểm định chống-ăn-may: ĐẠT" in s for s in said)
    assert any("Không khớp (backtest): 7" in s for s in said)
    assert any("Không khớp: 3" in s for s in said)
    assert not [s for s in said if "disabled" in s], said


def test_brief_runner_reports_broken_stance_track(render_env, monkeypatch):
    import vnstock_stance_track

    def _boom(*a, **k):
        raise RuntimeError("sổ stance hỏng")
    monkeypatch.setattr(vnstock_stance_track, "summary_line", _boom)
    st = render_env
    st.session_state["_brief_results"] = {"A": ("brief text", None)}
    said = _said_captions(st)

    _load("dashboard.brief_run_panel").render_brief_runner()

    assert [s for s in said if "disabled" in s and "sổ stance hỏng" in s], said


def _markdowns(st):
    return [str(c.args[0]) for c in st.markdown.call_args_list if c.args]


def test_top_volume_card_picks_the_highest_vol20_sector(render_env, monkeypatch):
    """Bảng ngành sắp theo VỐN HOÁ, nên `iloc[0]` là ngành vốn hoá lớn nhất chứ
    không phải ngành KLGD cao nhất. Thẻ phải chọn theo "Vol Avg 20"."""
    sectors = _sector_df()
    sectors["Vol Avg 20"] = [1.0, 50.0, 3.0]          # max ở dòng 2, không phải dòng đầu
    monkeypatch.setitem(sys.modules, "vnstock_dashboard",
                        _stub_dashboard(sectors, _index_df()))
    st = render_env
    _load("dashboard.market_tab").render_market_tab()

    card = [m for m in _markdowns(st) if "Ngành KLGD cao nhất" in m]
    assert card and "Thép & Kim" in card[0] and "Vol 20: 50M cp" in card[0], card


@needs("plotly")  # chart ngành chỉ vẽ khi có plotly (market_tab ~1182)
def test_sector_price_chart_does_not_clip_large_moves(render_env, monkeypatch):
    """Trục x cố định [-30, 30] cắt mất ngành chạy ±42% khỏi khung."""
    sectors = _sector_df()
    sectors["Giá 1M %"] = [42.0, -5.0, 3.0]
    monkeypatch.setitem(sys.modules, "vnstock_dashboard",
                        _stub_dashboard(sectors, _index_df()))
    st = render_env
    _load("dashboard.market_tab").render_market_tab()

    bars = [c.args[0] for c in st.plotly_chart.call_args_list
            if c.args and any(getattr(t, "orientation", None) == "h" for t in c.args[0].data)]
    assert bars, "Không thấy chart biến động giá theo ngành"
    lo, hi = bars[0].layout.xaxis.range
    assert lo <= -42 and hi >= 42


def test_index_table_title_matches_rows_shown(render_env, monkeypatch):
    """Tiêu đề ghi "(30 phiên)" trong khi bảng chỉ in 20 dòng."""
    monkeypatch.setitem(sys.modules, "vnstock_dashboard", _stub_dashboard(None, _index_df()))
    st = render_env
    _load("dashboard.market_tab").render_market_tab()

    title = [m for m in _markdowns(st) if "Diễn biến chỉ số thị trường" in m]
    assert len(title) == 1 and "Diễn biến chỉ số thị trường (20 phiên)" in title[0], title


def test_regime_failure_is_visible_not_silent(render_env, monkeypatch):
    """`except Exception: pass` làm khối regime biến mất im lặng — user không
    phân biệt được "không có regime" với "regime hỏng"."""
    reg = types.ModuleType("vnstock_regime")

    def _boom():
        raise RuntimeError("boom")
    reg.load_regime = _boom
    monkeypatch.setitem(sys.modules, "vnstock_regime", reg)
    monkeypatch.setitem(sys.modules, "vnstock_dashboard", _stub_dashboard())
    st = render_env
    said = []
    st.caption = lambda *a, **k: said.append(str(a[0]) if a else "")
    _load("dashboard.market_tab").render_market_tab()

    assert "⚠️ Market regime lỗi: RuntimeError: boom" in said, said


@pytest.mark.parametrize("fresh,expect", [
    ({"reason": "intraday", "overview_time": "11:02", "overview_date": "2026-10-16"},
     "chốt giữa phiên 11:02"),
    ({"reason": "prev_session", "overview_time": "15:30", "overview_date": "2026-10-15"},
     "phiên trước (2026-10-15)"),
])
def test_freshness_badge_flags_intraday_and_previous_session(render_env, monkeypatch,
                                                             fresh, expect):
    """Bất biến CLAUDE.md: overview cùng phiên mà chốt trước 15:05 là GIỮA PHIÊN
    ⇒ stale. Badge cũ chỉ so mtime với 24h nên file ghi lúc 11:00 trông "tươi"."""
    import vnstock_brief as vb
    monkeypatch.setattr(vb, "market_data_freshness", lambda *a, **k: {
        "stale": True, "data_date": "2026-10-16", "stale_blocks": [], **fresh})
    monkeypatch.setitem(sys.modules, "vnstock_dashboard", _stub_dashboard())
    st = render_env
    said = []
    st.caption = lambda *a, **k: said.append(str(a[0]) if a else "")
    _load("dashboard.market_tab").render_market_tab()

    assert [s for s in said if expect in s], said


def test_custom_group_row_gets_a_sparkline(render_env, monkeypatch):
    """Sparkline gom mã theo cột `Ngành` GỐC nên dòng nhóm tuỳ biến ("Họ VIN")
    luôn hiện "—" dù có đủ giá VIC/VHM."""
    sectors = _sector_df()
    sectors.loc[0, "Ngành"] = "Họ VIN"
    idx = _index_df()
    stub = _stub_dashboard(sectors, idx)
    stub.load_price_history = lambda tk, days=0: pd.DataFrame(
        {"time": idx["time"], "close": np.linspace(100, 130, len(idx))})
    monkeypatch.setitem(sys.modules, "vnstock_dashboard", stub)

    ticks = _ticker_df()
    ticks["Mã"] = ["VIC", "VHM", "FPT"]
    ticks["Ngành"] = ["Bất động sản", "Bất động sản", "Công nghệ"]
    ticks["Vốn hoá (tỷ)"] = [400_000.0, 300_000.0, 200_000.0]
    st = render_env
    st.session_state["_mkt_ticker_data"] = ticks
    _load("dashboard.market_tab").render_market_tab()

    tbl = [m for m in _markdowns(st) if "α 30d vs VNINDEX" in m]
    assert tbl, "Bảng ngành không có cột sparkline"
    row = [r for r in tbl[0].split("<tr") if "Họ VIN" in r]
    assert row and "<svg" in row[0], "Dòng Họ VIN không có sparkline"


def test_quant_filters_load_once_per_render_with_drilldown_open(render_env, monkeypatch):
    """Drill-down + nhận định từng đọc sổ cách ly / sổ cổ tức MỖI BÊN một lần
    (2 lượt đọc đĩa mỗi rerun). Nạp một lần trong render rồi truyền xuống."""
    from collections import Counter
    calls = Counter()
    ma = sys.modules["vnstock_market_analyzer"]
    monkeypatch.setattr(ma, "load_quarantine_tickers",
                        lambda: calls.update(["quarantine"]) or set(), raising=False)
    monkeypatch.setattr(ma, "load_recent_exdiv",
                        lambda days_back=7: calls.update(["exdiv"]) or {}, raising=False)
    monkeypatch.setattr(sys.modules["vnstock_session_stats"], "load_session_stats_history",
                        lambda *a, **k: calls.update(["session"]) or {}, raising=False)
    # Fake analyzer thiếu hàm này + trả dict ⇒ drill-down ném TRƯỚC khi tới loader.
    monkeypatch.setattr(ma, "_sector_technical_summary", lambda df, presets: "", raising=False)
    monkeypatch.setattr(ma, "compute_scores", lambda df, **k: pd.DataFrame(
        {"composite": np.linspace(1, -1, len(df))}, index=df.index))
    import vnstock_brief as vb   # badge độ tươi đọc session stats khi kho trống — tách ra
    monkeypatch.setattr(vb, "market_data_freshness", lambda *a, **k: {"stale": False})
    monkeypatch.setitem(sys.modules, "vnstock_dashboard",
                        _stub_dashboard(_sector_df(), _index_df()))
    st = render_env
    st.session_state["_mkt_ticker_data"] = _ticker_df()
    st.selectbox = lambda label, options=(), **k: (
        "Ngân hàng" if "ngành" in str(label).lower() and "Ngân hàng" in list(options)
        else (list(options)[0] if len(options) else None))
    _load("dashboard.market_tab").render_market_tab()

    assert calls == {"quarantine": 1, "exdiv": 1, "session": 1}, calls


# ── P3 thiết kế lại giao diện: tiêu đề + màu bảng điện (docs/THIET-KE-GIAO-DIEN.md §3, §6) ──

_BREADTH = {"above_ma200_pct": 42.0, "above_ma200": 42, "total": 100,
            "rsi_oversold_pct": 5.0, "rsi_oversold": 5,
            "rsi_overbought_pct": 8.0, "rsi_overbought": 8,
            "ad_ratio": 1.0, "advances": 40, "declines": 40, "unchanged": 20,
            "net_new_highs": 0, "new_highs": 3, "new_lows": 3}


def _regime_off(monkeypatch):
    """Khối regime tô màu theo `vnstock_regime` (ngoài trang này) — tắt cho gọn."""
    reg = types.ModuleType("vnstock_regime")

    def _off():
        raise RuntimeError("regime tắt trong test")
    reg.load_regime = _off
    monkeypatch.setitem(sys.modules, "vnstock_regime", reg)


def _record_headings(monkeypatch):
    """Bọc `ui.page_header`/`ui.section` thật — vẫn vẽ, chỉ ghi lại tiêu đề."""
    from dashboard import ui
    seen = []

    def spy(name):
        real = getattr(ui, name)

        def wrapped(title, *a, **k):
            seen.append((name, title))
            return real(title, *a, **k)
        return wrapped

    for name in ("page_header", "section"):
        monkeypatch.setattr(ui, name, spy(name))
    return seen


def test_overview_has_one_page_title_and_plain_section_titles(render_env, monkeypatch):
    """Ba cấp chữ cố định: MỘT tiêu đề trang, mục không emoji, không còn
    `###`/`####` markdown tự chế (trước P3: 7 kiểu tiêu đề, emoji lẫn tiếng Anh)."""
    _regime_off(monkeypatch)
    monkeypatch.setitem(sys.modules, "vnstock_dashboard",
                        _stub_dashboard(_sector_df(), _index_df()))
    st = render_env
    st.session_state["_mkt_ticker_data"] = _ticker_df()
    st.session_state["_mkt_breadth"] = dict(_BREADTH)
    seen = _record_headings(monkeypatch)

    _load("dashboard.market_tab").render_market_tab()

    assert [t for n, t in seen if n == "page_header"] == ["Tổng quan thị trường"]
    sections = [t for n, t in seen if n == "section"]
    for want in ("Diễn biến chỉ số thị trường (20 phiên)", "Độ rộng thị trường",
                 "Nhận định tổng quan thị trường", "Brief AI"):
        assert want in sections, sections
    assert not [t for t in sections if any(ord(c) >= 0x2600 for c in t)], sections
    assert not [m for m in _markdowns(st) if m.lstrip().startswith("#")]


def test_index_table_day_change_zero_is_reference_yellow(render_env, monkeypatch):
    """%D của chỉ số là đổi 1 PHIÊN so tham chiếu ⇒ đứng giá tô vàng như bảng điện,
    không phải xám."""
    from dashboard.theme import TOKENS
    idx = _index_df()
    idx.loc[0, "VNINDEX_chg"] = 0.0
    monkeypatch.setitem(sys.modules, "vnstock_dashboard", _stub_dashboard(None, idx))
    st = render_env
    _load("dashboard.market_tab").render_market_tab()

    dump = " | ".join(_markdowns(st))
    assert f'color:{TOKENS["ref"]};text-align:right">0.0%' in dump
    assert f'color:{TOKENS["down"]};text-align:right">-' in dump   # 20 dòng đầu đều âm


def test_vn30_heatmap_uses_board_colors(render_env, monkeypatch):
    """Heatmap VN30 live: xanh tăng · đỏ giảm · VÀNG đứng giá (trước P3 đứng giá
    là ô xám). Chỉ số đứng giá cũng vàng; đếm `=` trong độ rộng VN30 cũng vàng."""
    from dashboard.theme import TOKENS, rgba
    chg = {"AAA": 1.5, "BBB": -2.0, "CCC": 0.0}
    stub = _stub_dashboard()
    stub.WSS_AVAILABLE = True
    stub.VN30_SYMBOLS = list(chg)
    stub.load_live_quote = lambda s: {"ticker": s, "price": 100.0,
                                      "chg_pct": chg.get(s, 0.0), "volume": 1}
    monkeypatch.setitem(sys.modules, "vnstock_dashboard", stub)
    st = render_env
    st.session_state["live_mode"] = True

    _load("dashboard.market_tab").render_market_tab()

    dump = " | ".join(_markdowns(st))
    bg = dict((tk, b) for b, tk in re.findall(
        r"<div style='background:(rgba\([^)]*\));[^']*'><div style='[^']*'>([A-Z]+)</div>", dump))
    assert bg["CCC"] == rgba(TOKENS["ref"], 0.3), bg
    assert bg["AAA"].startswith(rgba(TOKENS["up"], 1)[:-2]), bg
    assert bg["BBB"].startswith(rgba(TOKENS["down"], 1)[:-2]), bg
    assert f"color:{TOKENS['ref']};font-size:13px;font-weight:600'>+0.00%" in dump  # VNINDEX
    assert f"<span style='color:{TOKENS['ref']}'>=1</span>" in dump


_TRACE = "Traceback (most recent call last):\n  File \"vnstock_train.py\", line 1"


@pytest.mark.parametrize("diag", [False, True])
def test_strategy_panel_keeps_raw_internals_behind_diag_mode(render_env, monkeypatch, diag):
    """Người dùng thấy MỘT dòng lỗi; traceback training/quét và JSON params của
    chiến lược chỉ hiện khi bật Chế độ chẩn đoán (trang Hệ thống)."""
    import vnstock_strategy
    from dashboard.ui import DIAG_FLAG
    # vnstock_strategy nạp trước trong cả bộ test giữ vnstock_memory THẬT ⇒ không patch thì
    # nó mở data_warehouse/_meta/brief_memory.db (đường tương đối) và đẻ file rỗng.
    monkeypatch.setattr(vnstock_strategy, "strategy_health",
                        lambda *a, **k: {"state": "insufficient"})
    monkeypatch.setattr(sys.modules["vnstock_memory"], "get_active_family", lambda *a, **k: {
        "id": 1, "name": "S1", "family_id": "f1", "params_json": '{"rsi_len": 14}'})
    st = render_env
    st.session_state[DIAG_FLAG] = diag
    st.session_state["_train_result"] = {"error": f"RuntimeError: train hỏng\n{_TRACE}"}
    st.session_state["_scan_result"] = {"error": f"ValueError: scan hỏng\n{_TRACE}"}

    _load("dashboard.brief_strategy_panel").render_strategy_panel()

    errors = [str(c.args[0]) for c in st.error.call_args_list if c.args]
    codes = " | ".join(str(c.args[0]) for c in st.code.call_args_list if c.args)
    assert "❌ RuntimeError: train hỏng" in errors and "❌ ValueError: scan hỏng" in errors
    assert not [e for e in errors if "Traceback" in e], errors
    assert ("Traceback" in codes) is diag
    assert ('"rsi_len": 14' in codes) is diag


@pytest.mark.parametrize("diag", [False, True])
def test_scan_error_samples_only_in_diag_mode(render_env, diag):
    """Số mã lỗi luôn hiện; MẪU exception của code chiến lược chỉ ở chế độ chẩn đoán."""
    from dashboard.ui import DIAG_FLAG
    st = render_env
    st.session_state[DIAG_FLAG] = diag
    st.session_state["_scan_result"] = {"n_scanned": 5, "n_recs": 0, "diag": {
        "n_errors": 2, "n_executed": 0,
        "errors_sample": [{"example_ticker": "AAA", "error": "NameError: x"}]}}
    said = _said_captions(st)

    _load("dashboard.brief_strategy_panel").render_strategy_panel()

    codes = " | ".join(str(c.args[0]) for c in st.code.call_args_list if c.args)
    assert [s for s in said if "Errors: **2**" in s], said
    assert ("NameError: x" in codes) is diag


def test_consensus_title_is_a_section_and_the_line_stays_markdown(render_env, monkeypatch):
    """Tiêu đề mục không emoji; dòng đồng thuận (sinh từ brief) vẫn là markdown
    nguyên văn — `**bullish**` phải còn được in đậm, không bị escape."""
    import vnstock_brief as vb
    import vnstock_stance_track
    monkeypatch.setattr(vnstock_stance_track, "summary_line", lambda *a, **k: None)
    monkeypatch.setattr(vb, "derive_consensus", lambda res: {
        "n_agents": 2, "consensus_line": "2/2 agents: **bullish**", "stance": {"bullish": 2},
        "per_agent": {"A": {"stance": "bullish"}, "B": {"stance": "bullish"}},
        "top_sectors": [], "top_tickers": []})
    st = render_env
    st.session_state["_brief_results"] = {"A": ("a", None), "B": ("b", None)}
    seen = _record_headings(monkeypatch)

    _load("dashboard.brief_run_panel").render_brief_runner()

    assert ("section", "Đồng thuận các agent") in seen
    md = _markdowns(st)
    assert "🟢 2/2 agents: **bullish**" in md
    assert not [m for m in md if m.lstrip().startswith("#")]


def test_market_tab_warns_when_sector_nn_is_missing_sessions(render_env, monkeypatch):
    """Bảng ngành có cột NN nhưng lượt tải NN thiếu phiên ⇒ tab Tổng quan BÁO, không vẽ như đủ."""
    stub = _stub_dashboard(_sector_df(), _index_df())
    monkeypatch.setitem(sys.modules, "vnstock_dashboard", stub)
    render_env.session_state["_mkt_ticker_data"] = _ticker_df()
    render_env.session_state["_mkt_nn_coverage"] = {"sessions": 12, "asked": 20, "missing_1t": 0,
                                                     "missing_1m": 8}
    _load("dashboard.market_tab").render_market_tab()
    warns = [str(c.args[0]) for c in render_env.warning.call_args_list if c.args]
    assert any("8/20 phiên" in w for w in warns), warns


def test_market_tab_shows_the_median_stock_of_the_breadth_session(render_env, monkeypatch, tmp_path):
    """Dòng "cổ phiếu ở giữa" đọc file chuỗi theo ĐÚNG phiên của khối độ rộng; phiên khác ⇒ không hiện."""
    import json
    meta = tmp_path / "data_warehouse" / "_meta"
    meta.mkdir(parents=True)
    (meta / "median_breadth.json").write_text(json.dumps({"2026-12-28": {
        "median_pct": -0.4, "beat_index_pct": 31.0, "vnindex_pct": 0.6, "n": 690}}))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, "vnstock_dashboard", _stub_dashboard(_sector_df(), _index_df()))
    want = "Cổ phiếu ở giữa −0.4%, 31% số mã HOSE thắng VN-Index."
    for day, shown in (("2026-12-28", True), ("2026-12-29", False)):
        render_env.session_state.update(_mkt_ticker_data=_ticker_df(),
                                        _mkt_breadth={**_BREADTH, "session_date": day})
        render_env.caption.reset_mock()
        _load("dashboard.market_tab").render_market_tab()
        said = [str(c.args[0]) for c in render_env.caption.call_args_list if c.args]
        assert (want in said) is shown, (day, said)
        assert any("ở giữa" in s for s in said) is shown
