"""Cổ phiếu ở giữa và tỉ lệ mã HOSE thắng VN-Index (từ 28/12/2026).

VN-Index do vài mã lớn kéo: chỉ số xanh mà quá nửa số mã đỏ là chuyện thường. Hai số này nói
thị trường của MỘT mã bình thường — nên thiếu số thì nói thiếu, không đoán."""
import ast
import json
import subprocess
import sys
from datetime import date, datetime
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import vnstock_runner as vr

ROOT = Path(__file__).resolve().parent.parent
D21, D22, D23, D24, D25, D28, D29, D30, D31 = (
    date(2026, 12, d) for d in (21, 22, 23, 24, 25, 28, 29, 30, 31))
BEFORE = [d.date() for d in pd.bdate_range(end=D22, periods=8)]
HOSE_DAYS = BEFORE + [D23, D24, D25, D28, D29, D30]
HNX_DAYS = BEFORE + [D23, D28, D29, D30]                # nghỉ 24–25/12 để chuyển sàn


def _bars(pairs):
    return (np.array([d for d, _ in pairs], dtype="datetime64[D]"),
            np.array([c for _, c in pairs], dtype=float))


# ── hàm thuần ───────────────────────────────────────────────────────────────

def test_median_and_share_beating_the_index():
    bars = {"HPG": _bars([(D25, 100), (D28, 103)]),      # +3%
            "FPT": _bars([(D25, 100), (D28, 99)]),       # −1%
            "VCB": _bars([(D25, 100), (D28, 101)]),      # +1% = đúng bằng VN-Index: không thắng
            "VNM": _bars([(D25, 100), (D28, 98)])}       # −2%
    out = vr.median_breadth(bars, set(bars), D28, 1.0)
    assert out == {"median_pct": 0.0, "beat_index_pct": 25.0, "vnindex_pct": 1.0, "n": 4}


def test_moved_hnx_names_are_measured_from_their_own_last_bar():
    """28/12 giá tham chiếu của mã HNX chuyển sang là đóng cửa 23/12, không phải 25/12."""
    bars = {"L14": _bars([(D22, 50), (D23, 40), (D28, 42)]),     # +5%, mã có chữ số
            "SHS": _bars([(D22, 9), (D23, 10), (D28, 9.7)]),     # −3%
            "HPG": _bars([(D24, 25), (D25, 25), (D28, 25.25)])}  # +1%
    out = vr.median_breadth(bars, set(bars), D28, None)
    assert out == {"median_pct": 1.0, "beat_index_pct": None, "vnindex_pct": None, "n": 3}


def test_only_hose_names_with_a_real_bar_and_a_previous_bar_count():
    bars = {"HPG": _bars([(D25, 100), (D28, 102)]),
            "OIL": _bars([(D25, 100), (D28, 150)]),              # UPCoM
            "NEW": _bars([(D28, 20)]),                           # mới lên sàn, chưa có bar trước
            "OLD": _bars([(D24, 20), (D25, 30)]),                # không có bar phiên này
            "BAD": _bars([(D25, 0), (D28, 5)]),
            "NAN": _bars([(D25, 10), (D28, float("nan"))])}
    out = vr.median_breadth(bars, set(bars) - {"OIL"}, D28, 0.5)
    assert out == {"median_pct": 2.0, "beat_index_pct": 100.0, "vnindex_pct": 0.5, "n": 1}
    assert vr.median_breadth(bars, set(), D28, 0.5) is None      # không có bản đồ sàn ⇒ không biết


# ── từ kho ──────────────────────────────────────────────────────────────────

def _warehouse(root, prices, exchanges):
    """`prices` = {mã: {ngày: đóng cửa}} (nghìn đồng; VNINDEX = điểm)."""
    (root / "_meta").mkdir(parents=True)
    (root / "_meta" / "exchange_map.json").write_text(json.dumps(exchanges))
    pd.DataFrame({"ticker": [t for t in prices if t != "VNINDEX"], "primary_industry": "Khác"}
                 ).to_parquet(root / "_meta" / "industry_classification.parquet", index=False)
    for tk, by_day in prices.items():
        p = root / "prices" / f"ticker={tk}" / "year=2026"
        p.mkdir(parents=True)
        c = list(by_day.values())
        pd.DataFrame({"time": list(by_day), "open": c, "high": c, "low": c, "close": c,
                      "volume": 10_000_000}).to_parquet(p / "data.parquet", index=False)
    return root


def _px(days, base, **last):
    """Giá đứng yên `base`, riêng các phiên trong `last` (d28=…) đặt tay."""
    return {d: last.get(f"d{d.day}" if d.month == 12 else "", base) for d in days}


def _market(root, vnindex_days=HOSE_DAYS, days=HOSE_DAYS, hnx_days=HNX_DAYS):
    ex = {"HPG": "HOSE", "FPT": "HOSE", "FUEVFVND": "HOSE", "OIL": "UPCOM",
          "SHS": "HNX", "L14": "HNX"}                             # nhãn lưu trước đợt chuyển sàn
    return _warehouse(root, {
        "HPG": _px(days, 100.0, d28=99.0, d29=99.0, d30=99.0),    # 28/12 −1%, sau đó đứng
        "FPT": _px(days, 100.0, d30=101.0),
        "SHS": _px(hnx_days, 10.0, d28=10.5, d29=10.5, d30=10.5),
        "L14": _px(hnx_days, 40.0, d28=42.0, d29=42.0, d30=42.0),
        "OIL": _px(days, 15.0, d28=20.0),
        "FUEVFVND": _px(days, 30.0, d28=60.0),                    # quỹ ETF không phải cổ phiếu
        "VNINDEX": _px(vnindex_days, 1700.0, d28=1717.0, d29=1717.0, d30=1717.0)}, ex)


TODAY = date(2027, 1, 4)      # kho giả đứng yên ở 12/2026: chạy theo ngày thật là quá 400 ngày, đỏ từ 01/2028


def _breadth(root):
    return vr.build_market_overview(str(root), today=TODAY)["breadth"]


def test_price_window_is_counted_from_the_given_day(tmp_path):
    root = _market(tmp_path)
    assert vr.build_market_overview(str(root), today=date(2028, 1, 20))["breadth"]["session_n"] == 4
    assert vr.build_market_overview(str(root), today=date(2028, 6, 1))["breadth"] == {}


def test_runner_covers_moved_names_and_leaves_old_breadth_alone(tmp_path):
    b = _breadth(_market(tmp_path))
    assert list(b["median_by_date"]) == ["2026-12-30", "2026-12-29", "2026-12-28"]
    d28 = b["median_by_date"]["2026-12-28"]
    # HPG −1, FPT 0, SHS +5, L14 +5 ⇒ giữa +2.5; VN-Index +1 ⇒ 2/4 mã thắng
    assert d28 == {"median_pct": 2.5, "beat_index_pct": 50.0, "vnindex_pct": 1.0, "n": 4}
    assert b["session_n"] == 4                                    # HPG FPT SHS OIL: số cũ không đổi
    assert not (tmp_path / "_meta" / vr.MEDIAN_FILE).exists()     # trang gọi hàm này: không được ghi


def test_vnindex_one_session_late_is_unknown_tonight_and_filled_next_time(tmp_path):
    root = _market(tmp_path, vnindex_days=[d for d in HOSE_DAYS if d < D30])
    m = _breadth(root)["median_by_date"]
    assert m["2026-12-30"]["beat_index_pct"] is None and m["2026-12-30"]["vnindex_pct"] is None
    assert m["2026-12-30"]["median_pct"] == 0.0
    assert m["2026-12-29"]["beat_index_pct"] == 0.0


def test_reader_still_sees_the_share_when_the_index_is_always_one_session_late(tmp_path):
    """VNINDEX về trễ một phiên là chuyện TỐI NÀO CŨNG THẾ: chỉ hỏi phiên tối nay thì không bao giờ
    thấy tỉ lệ thắng, dù file đã được điền bù ở lượt sau."""
    meta = tmp_path / "wh" / "_meta"
    said = []
    for i, day in enumerate((D28, D29, D30)):
        root = _market(tmp_path / f"toi{i}", days=[d for d in HOSE_DAYS if d <= day],
                       hnx_days=[d for d in HNX_DAYS if d <= day],
                       vnindex_days=[d for d in HOSE_DAYS if d < day])
        vr.save_median_breadth({"breadth": _breadth(root)}, str(meta.parent),
                               now=datetime(2026, 12, day.day, 18, 30))
        said.append(vr.median_breadth_line(meta.parent, day))
    assert said == ["Cổ phiếu ở giữa +2.5% (VN-Index chưa có số).",
                    "Cổ phiếu ở giữa 0.0%; phiên 28/12: 50% số mã HOSE thắng VN-Index.",
                    "Cổ phiếu ở giữa 0.0%; phiên 29/12: 0% số mã HOSE thắng VN-Index."]


def test_index_hole_does_not_turn_two_sessions_into_one(tmp_path):
    """VNINDEX thiếu bar 28/12: % ngày 29/12 tính từ 25/12 là % của hai phiên ⇒ coi như chưa có."""
    root = _market(tmp_path, vnindex_days=[d for d in HOSE_DAYS if d != D28])
    m = _breadth(root)["median_by_date"]
    assert m["2026-12-29"]["beat_index_pct"] is None
    assert m["2026-12-28"]["beat_index_pct"] is None
    assert m["2026-12-30"]["beat_index_pct"] == 25.0              # 29→30/12 đủ hai bar: chỉ FPT thắng


def test_nothing_before_28_12(tmp_path):
    early = [d for d in HOSE_DAYS if d <= D25]
    root = _market(tmp_path, vnindex_days=early, days=early, hnx_days=[d for d in early if d <= D23])
    b = _breadth(root)
    assert b["session_date"] == "2026-12-25" and "median_by_date" not in b
    assert vr.save_median_breadth({"breadth": b}, str(root)) is None
    assert not (root / "_meta" / vr.MEDIAN_FILE).exists()


def test_first_sessions_after_the_move_do_not_reach_back(tmp_path):
    days = [d for d in HOSE_DAYS if d <= D28]
    root = _market(tmp_path, vnindex_days=days, days=days,
                   hnx_days=[d for d in HNX_DAYS if d <= D28])
    b = _breadth(root)
    assert list(b["median_by_date"]) == ["2026-12-28"]


# ── ghi chuỗi ───────────────────────────────────────────────────────────────

def _rec(pct, beat=None):
    return {"median_pct": pct, "beat_index_pct": beat, "vnindex_pct": None, "n": 600}


def _overview(**by_day):
    return {"breadth": {"median_by_date": {f"2026-12-{k[1:]}": v for k, v in by_day.items()}}}


def _stored(root):
    return json.loads((root / "_meta" / vr.MEDIAN_FILE).read_text(encoding="utf-8"))


def test_half_day_figures_are_not_stored_but_finished_sessions_are(tmp_path):
    ov = _overview(d29=_rec(1.0), d28=_rec(-0.4))
    vr.save_median_breadth(ov, str(tmp_path), now=datetime(2026, 12, 29, 11, 0))
    assert list(_stored(tmp_path)) == ["2026-12-28"]
    vr.save_median_breadth(ov, str(tmp_path), now=datetime(2026, 12, 29, 15, 5))
    assert list(_stored(tmp_path)) == ["2026-12-28", "2026-12-29"]


def _updater_marker(root, **updater):
    (root / "_meta").mkdir(exist_ok=True)
    (root / "_meta" / "pipeline_status.json").write_text(json.dumps({"updater": updater}))


def test_prices_that_are_not_final_yet_are_not_stored(tmp_path):
    """Bấm 📥 lúc 14:00 rồi 🧩 sau 15:05: đã qua giờ đóng cửa nhưng bar trong kho vẫn là bar dở. Marker
    cập nhật giá mới nói được; cùng cửa với tin tối."""
    ov, after_close = _overview(d29=_rec(1.0), d28=_rec(-0.4)), datetime(2026, 12, 29, 15, 10)
    _updater_marker(tmp_path, covered_session="2026-12-28")
    vr.save_median_breadth(ov, str(tmp_path), now=after_close)
    assert list(_stored(tmp_path)) == ["2026-12-28"]
    _updater_marker(tmp_path, covered_session="2026-12-29", failed_tickers=["HPG"],
                    tickers_updated=0, tickers_up_to_date=0)
    vr.save_median_breadth(ov, str(tmp_path), now=after_close)
    assert list(_stored(tmp_path)) == ["2026-12-28"]
    _updater_marker(tmp_path, covered_session="2026-12-29", tickers_updated=1700)
    vr.save_median_breadth(ov, str(tmp_path), now=after_close)
    assert list(_stored(tmp_path)) == ["2026-12-28", "2026-12-29"]


def test_later_run_fills_the_late_index_and_keeps_older_sessions(tmp_path):
    vr.save_median_breadth(_overview(d28=_rec(-0.4), d29=_rec(0.2)), str(tmp_path),
                           now=datetime(2026, 12, 29, 18, 0))
    vr.save_median_breadth(_overview(d29=_rec(0.2, 31.0), d30=_rec(0.1)), str(tmp_path),
                           now=datetime(2026, 12, 30, 18, 0))
    assert _stored(tmp_path) == {"2026-12-28": _rec(-0.4), "2026-12-29": _rec(0.2, 31.0),
                                 "2026-12-30": _rec(0.1)}


def test_a_night_without_the_index_does_not_erase_known_shares(tmp_path):
    """VNINDEX bị Dropbox khoá một tối ⇒ lượt đó không biết số nào; ghi đè là mất hẳn, vì phiên cũ
    rời cửa sổ tính lại rồi thì không lượt nào điền nữa."""
    vr.save_median_breadth(_overview(d28=_rec(-0.4, 31.0), d29=_rec(0.2, 40.0), d30=_rec(0.1)),
                           str(tmp_path), now=datetime(2026, 12, 30, 18, 0))
    vr.save_median_breadth(_overview(d29=_rec(0.2), d30=_rec(0.3), d31=_rec(-0.1)),
                           str(tmp_path), now=datetime(2026, 12, 31, 18, 0))
    assert _stored(tmp_path) == {"2026-12-28": _rec(-0.4, 31.0), "2026-12-29": _rec(0.2, 40.0),
                                 "2026-12-30": _rec(0.3), "2026-12-31": _rec(-0.1)}
    vr.save_median_breadth(_overview(d29=_rec(0.2, 41.0)), str(tmp_path),       # đo lại được ⇒ số mới thắng
                           now=datetime(2026, 12, 31, 19, 0))
    assert _stored(tmp_path)["2026-12-29"] == _rec(0.2, 41.0)


def test_broken_series_file_is_set_aside_not_overwritten(tmp_path):
    p = tmp_path / "_meta" / vr.MEDIAN_FILE
    p.parent.mkdir()
    p.write_text('{"2026-12-28": {"median', encoding="utf-8")
    vr.save_median_breadth(_overview(d29=_rec(0.2)), str(tmp_path), now=datetime(2026, 12, 29, 18, 0))
    assert list(_stored(tmp_path)) == ["2026-12-29"]
    assert p.with_name(p.name + ".corrupt").read_text(encoding="utf-8").startswith('{"2026-12-28"')


def test_locked_series_file_is_not_overwritten(tmp_path, monkeypatch):
    """Dropbox đang giữ file: chưa đọc được bản cũ thì không ghi (lượt sau tính lại 3 phiên)."""
    vr.save_median_breadth(_overview(d28=_rec(-0.4)), str(tmp_path), now=datetime(2026, 12, 28, 18, 0))
    p = tmp_path / "_meta" / vr.MEDIAN_FILE
    before, real = p.read_bytes(), Path.read_text

    def _locked(self, *a, **k):
        if self == p:
            raise PermissionError("WinError 32")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", _locked)
    with pytest.raises(OSError):
        vr.save_median_breadth(_overview(d29=_rec(0.2)), str(tmp_path), now=datetime(2026, 12, 29, 18, 0))
    assert p.read_bytes() == before


def test_runner_command_writes_the_series(tmp_path, monkeypatch):
    """Nối dây thật: `python vnstock_runner.py` là chỗ DUY NHẤT ghi file (quên nối = file không có)."""
    import vnstock_rollup
    root = _market(tmp_path)
    for name in ("vnstock", "vnstock_foreign_flow", "vnstock_session_stats"):   # không mạng, không kho thật
        monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.setattr(vnstock_rollup, "session_covered_at", lambda now: D29)
    monkeypatch.setattr(vr, "build_market_overview", partial(vr.build_market_overview, today=TODAY))
    monkeypatch.setattr(sys, "argv", ["vnstock_runner.py", "--warehouse", str(root), "--presets", "khong-co"])
    main = ast.parse((ROOT / "vnstock_runner.py").read_text(encoding="utf-8")).body[-1]
    assert ast.unparse(main.test) == "__name__ == '__main__'"
    exec(compile(ast.Module([main], []), "vnstock_runner.py", "exec"), {**vars(vr), "__name__": "__main__"})
    assert list(_stored(root)) == ["2026-12-28", "2026-12-29"]
    assert vr.median_breadth_line(root, D28) == "Cổ phiếu ở giữa +2.5%, 50% số mã HOSE thắng VN-Index."


# ── câu chữ dùng chung cho trang và tin tối ─────────────────────────────────

@pytest.mark.parametrize("rec,line", [
    (_rec(-0.42, 31.4), "Cổ phiếu ở giữa −0.4%, 31% số mã HOSE thắng VN-Index."),
    (_rec(-0.42), "Cổ phiếu ở giữa −0.4% (VN-Index chưa có số)."),
    (_rec(0.37, 0.0), "Cổ phiếu ở giữa +0.4%, 0% số mã HOSE thắng VN-Index."),
    (_rec(-0.04, 52.0), "Cổ phiếu ở giữa 0.0%, 52% số mã HOSE thắng VN-Index."),
])
def test_line_words(tmp_path, rec, line):
    vr.save_median_breadth(_overview(d28=rec), str(tmp_path), now=datetime(2026, 12, 28, 18, 0))
    assert vr.median_breadth_line(tmp_path, D28) == line
    assert vr.median_breadth_line(str(tmp_path), "2026-12-28") == line


def test_line_is_none_when_the_session_has_no_figure(tmp_path):
    assert vr.median_breadth_line(tmp_path, D28) is None          # chưa có file
    vr.save_median_breadth(_overview(d28=_rec(-0.4)), str(tmp_path), now=datetime(2026, 12, 28, 18, 0))
    assert vr.median_breadth_line(tmp_path, D29) is None          # không lấy số phiên trước thay
    assert vr.median_breadth_line(tmp_path, None) is None
    p = tmp_path / "_meta" / vr.MEDIAN_FILE
    for broken in ('{"2026-12-28": ', "[]", '{"2026-12-28": null}', '{"2026-12-28": {"median_pct": null}}'):
        p.write_text(broken, encoding="utf-8")
        assert vr.median_breadth_line(tmp_path, D28) is None, broken


def test_line_dates_the_latest_known_share_and_never_a_later_one(tmp_path):
    vr.save_median_breadth(_overview(d28=_rec(1.0, 70.0), d29=_rec(0.5, 31.4), d30=_rec(0.2),
                                     d31=_rec(-0.42)), str(tmp_path), now=datetime(2026, 12, 31, 18, 0))
    assert vr.median_breadth_line(tmp_path, D31) == (
        "Cổ phiếu ở giữa −0.4%; phiên 29/12: 31% số mã HOSE thắng VN-Index.")
    vr.save_median_breadth(_overview(d28=_rec(1.0), d29=_rec(0.5), d30=_rec(0.2, 60.0)),
                           str(tmp_path / "b"), now=datetime(2026, 12, 31, 18, 0))
    assert vr.median_breadth_line(tmp_path / "b", D29) == "Cổ phiếu ở giữa +0.5% (VN-Index chưa có số)."


def test_line_needs_no_streamlit():
    code = ("import sys; from vnstock_runner import median_breadth_line; "
            "assert 'streamlit' not in sys.modules")
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, timeout=120)
