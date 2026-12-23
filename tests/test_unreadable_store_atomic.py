"""File kho CÓ mà KHÔNG ĐỌC ĐƯỢC ≠ file chưa có (23/12).

Kho đi Dropbox trên Windows: một `PermissionError` thoáng qua từng được đọc thành "rỗng" rồi bị GHI
ĐÈ — fundamentals 300 → 3 dòng, PMI nhập tay mất sạch, một năm của một chuỗi tài sản còn 1 dòng.
Lỗi thoáng qua ⇒ thử lại; vẫn không đọc được ⇒ KHÔNG ghi, nói rõ lối ra."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

import vnstock_assets as va
import vnstock_futures_foreign as ff
import vnstock_macro as mac
import vnstock_rollup as vr


@pytest.fixture(autouse=True)
def _fast_retry(monkeypatch):
    monkeypatch.setattr(vr, "READ_BACKOFF", 0)


def _lock(monkeypatch, owner, name, target: Path, times: int) -> dict:
    """`owner.name(target)` ném PermissionError `times` lần đầu — như Dropbox đang giữ file."""
    real = getattr(owner, name)
    seen = {"n": 0}

    def flaky(p, *a, **k):
        if str(p) == str(target) and seen["n"] < times:
            seen["n"] += 1
            raise PermissionError(13, "Access is denied")
        return real(p, *a, **k)
    monkeypatch.setattr(owner, name, flaky)
    return seen


FOREVER = 10_000


# ── helper chung ─────────────────────────────────────────────────────────────

def test_read_existing_missing_retry_and_giving_up(tmp_path):
    p = tmp_path / "a.json"
    calls = []

    def read(path):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(13, "x")
        return path.read_text(encoding="utf-8")
    assert vr.read_existing(p, read, missing="trống") == "trống" and calls == []
    p.write_text("ok", encoding="utf-8")
    assert vr.read_existing(p, read, missing="trống") == "ok" and len(calls) == 3
    with pytest.raises(vr.StoreUnreadable, match="a.json.*PermissionError"):
        vr.read_existing(p, lambda _: (_ for _ in ()).throw(PermissionError(13, "x")), missing="")


# ── 1. fundamentals ──────────────────────────────────────────────────────────

@pytest.fixture
def fu(tmp_path, monkeypatch):
    import vnstock_fundamental_updater as mod
    monkeypatch.setattr(mod, "FUND_PATH", tmp_path / "fundamentals.parquet")
    monkeypatch.setattr(mod, "FUND_HISTORY_DIR", tmp_path / "hist")
    asked = []
    monkeypatch.setattr(mod, "_fetch_one",
                        lambda t, d: (asked.append(t), (t, {"pe": 11.0, "roe": 16.0}, None))[1])
    mod._save(pd.DataFrame({"ticker": [f"A{i:02d}" for i in range(30)], "pe": 10.0, "roe": 15.0,
                            "updated_at": "2026-12-19"}))
    for f in (tmp_path / "hist").glob("*"):
        f.unlink()                                   # đầu tháng mới: chưa có ảnh chụp
    return mod, asked, tmp_path


def _marker(tmp_path) -> dict:
    return json.loads((tmp_path / "fundamentals_run.json").read_text(encoding="utf-8"))


def test_fundamentals_transient_lock_keeps_every_row(fu, monkeypatch):
    mod, _, tmp = fu
    _lock(monkeypatch, mod.pq, "read_table", mod.FUND_PATH, 1)
    mod.update(tickers=["A00", "A01", "A02"], force=True, delay=0)
    df = pd.read_parquet(mod.FUND_PATH)
    assert len(df) == 30 and sorted(df.loc[df["pe"] == 11.0, "ticker"]) == ["A00", "A01", "A02"]
    assert [len(pd.read_parquet(p)) for p in (tmp / "hist").glob("*.parquet")] == [30]


@pytest.mark.parametrize("argv", [["--force", "--delay", "0"],
                                  ["--tickers", "A00", "--force", "--delay", "0"]])
def test_fundamentals_unreadable_stops_before_fetching_and_doctor_sees_it(fu, monkeypatch, capsys, argv):
    import vnstock_doctor as doc
    mod, asked, tmp = fu
    before = mod.FUND_PATH.read_bytes()
    monkeypatch.setattr(mod, "_get_stock_tickers", lambda: ["A00", "A01"])
    _lock(monkeypatch, mod.pq, "read_table", mod.FUND_PATH, FOREVER)
    rc = mod.main(argv)
    assert rc not in (0, 1, mod.EXIT_SOURCE_SILENT) and asked == []
    assert mod.FUND_PATH.read_bytes() == before and not list((tmp / "hist").glob("*"))
    assert "KHÔNG đọc được" in capsys.readouterr().out
    st = _marker(tmp)
    assert st["running"] is False and "fundamentals.parquet" in st["aborted"]
    monkeypatch.setattr(doc, "_META", tmp)
    r = doc.check_fundamentals()
    assert r["status"] != "ok" and "fundamentals.parquet" in json.dumps(r, ensure_ascii=False)


@pytest.mark.parametrize("flag", ["--check", "--report"])
def test_fundamentals_read_only_commands_say_so_without_a_traceback(fu, monkeypatch, capsys, flag):
    mod, _, _ = fu
    monkeypatch.setattr(mod, "_get_stock_tickers", lambda: ["A00"])
    mod.FUND_PATH.write_bytes(b"cut")
    assert mod.main([flag]) == mod.EXIT_STORE_UNREADABLE
    out = capsys.readouterr().out
    assert "KHÔNG đọc được" in out and "Version history" in out


def test_fundamentals_missing_file_is_still_a_fresh_start(fu):
    mod, asked, _ = fu
    mod.FUND_PATH.unlink()
    mod.update(tickers=["A00"], delay=0)
    assert asked == ["A00"] and len(pd.read_parquet(mod.FUND_PATH)) == 1


def test_fundamentals_locked_period_ledger_is_not_overwritten(fu, monkeypatch):
    mod, _, tmp = fu
    led = tmp / mod.PERIODS_LEDGER_NAME
    led.write_text(json.dumps({"tickers": {"ZZZ": {}}}), encoding="utf-8")
    _lock(monkeypatch, Path, "read_text", led, FOREVER)
    mod._record_periods(pd.DataFrame({"ticker": ["A00"], "operating_cf": [1.0], "ocf_period": ["2025"]}))
    assert "ZZZ" in led.read_bytes().decode("utf-8")


# ── 2. vĩ mô ─────────────────────────────────────────────────────────────────

@pytest.fixture
def macro(tmp_path, monkeypatch):
    p = tmp_path / "macro_indicators.json"
    monkeypatch.setattr(mac, "_CACHE", p)
    for f in ("_fetch_nso", "_fetch_fred", "_pmi_from_news", "_fetch_vbma", "_fetch_hnx", "_fetch_sbv",
              "_fetch_sbv_daily", "_fetch_sbv_policy"):
        monkeypatch.setattr(mac, f, lambda *a, **k: None)
    monkeypatch.setattr(mac, "fetch_usdvnd", lambda: 26300.0)
    for i in range(1, 13):
        mac.set_value("pmi", 50 + i / 10, as_of=f"2026-{i:02d}-01")
    return p


def _pmi_n(p) -> int:
    return len(json.loads(p.read_bytes())["indicators"]["pmi"]["history"])


def test_macro_transient_lock_does_not_lose_hand_entered_pmi(macro, monkeypatch):
    _lock(monkeypatch, Path, "read_text", macro, 1)
    mac.refresh()
    assert _pmi_n(macro) == 12
    assert json.loads(macro.read_bytes())["indicators"]["usdvnd"]["history"]


def test_macro_corrupt_file_is_never_overwritten_and_says_the_way_out(macro, capsys):
    cut = macro.read_bytes()[:200]
    macro.write_bytes(cut)
    mac.refresh()
    assert macro.read_bytes() == cut
    assert "Version history" in capsys.readouterr().out
    assert mac.main(["--refresh"]) == 1 and capsys.readouterr()
    assert mac.main(["--set", "pmi", "52.8"]) != 0
    out = capsys.readouterr().out
    assert macro.read_bytes() == cut and "Version history" in out and "đã ghi" not in out
    assert mac.main(["--drop", "pmi", "2026-01-01"]) != 0
    assert mac.load_macro() == []                    # đường ĐỌC để hiển thị vẫn không ném


def test_macro_display_read_does_not_wait_through_every_retry(macro, monkeypatch):
    """Một lượt vẽ trang đọc file này hàng chục lần — chờ đủ 1,5s mỗi lần là treo trang."""
    import vnstock_rollup
    waits: list = []
    monkeypatch.setattr(vnstock_rollup.time, "sleep", waits.append)
    macro.write_text("{cụt", encoding="utf-8")
    assert mac._load_cache() == {}
    assert sum(waits) <= 0.1


def test_macro_set_reports_a_failed_write(macro, monkeypatch, capsys):
    import vnstock_parquet_io as pio

    def locked(*a, **k):
        raise PermissionError(13, "Access is denied")
    monkeypatch.setattr(pio, "_replace_with_retry", locked)
    assert mac.main(["--set", "pmi", "52.8"]) != 0
    assert "đã ghi" not in capsys.readouterr().out and _pmi_n(macro) == 12


# ── 3. kho tài sản ───────────────────────────────────────────────────────────

TODAY = date(2026, 12, 23)


@pytest.fixture
def brent():
    d0 = date(2026, 1, 1)
    va.write("BRENT", [{"date": (d0 + timedelta(days=i)).isoformat(), "close": 80.0, "source": "yahoo"}
                       for i in range(350)], today=TODAY)
    return va.key_dir("BRENT") / "2026.parquet", len(va.load("BRENT"))


_NEW = [{"date": "2026-12-23", "close": 84.0, "source": "yahoo"}]


def test_assets_transient_lock_keeps_the_year(brent, monkeypatch):
    f, n = brent
    _lock(monkeypatch, pd, "read_parquet", f, 1)
    assert va.write("BRENT", _NEW, today=TODAY) == []
    assert len(va.load("BRENT")) == n + 1


def test_assets_unreadable_year_is_skipped_and_reported(brent, monkeypatch):
    f, n = brent
    before = f.read_bytes()
    _lock(monkeypatch, pd, "read_parquet", f, FOREVER)
    res = va.refresh_python(datetime(2026, 12, 23, 10), tasks=[
        ("yahoo-brent", lambda: {"BRENT": _NEW + [{"date": "2025-12-31", "close": 70.0, "source": "yahoo"}]}),
        ("gold-api", lambda: {"XAU": [{"date": "2026-12-23", "close": 4000.0, "source": "gold-api"}]})])
    assert f.read_bytes() == before
    assert va.series("XAU") == {"2026-12-23": 4000.0}            # chuỗi khác vẫn ghi
    assert (va.key_dir("BRENT") / "2025.parquet").exists()       # năm khác của chuỗi vẫn ghi
    st = va.read_status()["python"]
    bad = {k: v for k, v in st["tasks"].items() if not v["ok"]}
    assert res["status"] == st["status"] == "partial" and st["fail"] == 1
    assert len(bad) == 1 and "BRENT" in next(iter(bad)) and "2026.parquet" in next(iter(bad.values()))["error"]
    assert "2026.parquet" in va.show(today=TODAY)


def test_assets_unreadable_conflicted_copy_is_not_deleted(brent):
    f, n = brent
    extra = f.with_name("2026 (PICHU's conflicted copy).parquet")
    extra.write_bytes(b"cut")
    va.write("BRENT", _NEW, today=TODAY)
    assert extra.exists() and len(va.load("BRENT")) == n


# ── phái sinh khối ngoại: cùng họ (kho đọc hỏng ⇒ ghép vào bảng rỗng) ────────

def test_futures_unreadable_store_is_not_replaced(monkeypatch):
    ff.seed()
    f = ff.store_files()[0]
    before = f.read_bytes()
    _lock(monkeypatch, pd, "read_parquet", f, FOREVER)
    calls = []
    res = ff.refresh(datetime(2026, 10, 16, 18, 30), expect=date(2026, 10, 16),
                     collect=lambda *a: (calls.append(1), ([], None, {}))[1])
    assert res["status"] == "error" and "foreign_contracts" in res["error"] and calls == []
    assert f.read_bytes() == before and ff.read_status()["status"] == "error"
    assert ff.seed()["status"] == "error" and f.read_bytes() == before


# ── 9. pipeline_status ───────────────────────────────────────────────────────

@pytest.fixture
def status(tmp_path, monkeypatch):
    p = tmp_path / "pipeline_status.json"
    monkeypatch.setattr(vr, "PIPELINE_STATUS_PATH", p)
    vr.write_pipeline_status("updater", {"last_result": "success"})
    return p


@pytest.mark.parametrize("times, jobs", [(1, {"updater", "rollup"}), (FOREVER, {"updater"})])
def test_rollup_marker_write_never_drops_other_jobs(status, monkeypatch, times, jobs):
    _lock(monkeypatch, Path, "read_text", status, times)
    vr.write_pipeline_status("rollup", {"last_result": "success"})
    assert set(json.loads(status.read_bytes())) == jobs


def test_rollup_marker_corrupt_file_heals_itself(status):
    """Marker dựng lại được mỗi tối ⇒ file cụt thì viết mới, không kẹt vĩnh viễn."""
    status.write_text("{ cụt", encoding="utf-8")
    vr.write_pipeline_status("rollup", {"last_result": "success"})
    assert set(json.loads(status.read_bytes())) == {"rollup"}
