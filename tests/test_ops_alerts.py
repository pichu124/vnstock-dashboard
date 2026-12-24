"""Báo Telegram khi vận hành hỏng (23/12): pipeline dừng, đèn canh chéo máy, doctor mới xấu đi,
probe Claude đầu phát — cùng các đường từng hỏng IM LẶNG của run.py (r1–r10 đợt rà 23/12)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import run as runpy
import vnstock_claude_cli as vcc
import vnstock_doctor as doc
import vnstock_ops_alerts as ops

REPO = Path(__file__).resolve().parent.parent
_REAL_SEND = ops._default_send          # lấy lúc import, trước khi conftest chặn


@pytest.fixture
def on(monkeypatch):
    """Bật cả 4 công tắc (conftest ghim tắt), hứng tin thay vì gửi."""
    for env in ops.ENVS:
        monkeypatch.setenv(env, "1")
    sent: list = []
    monkeypatch.setattr(ops, "_default_send", sent.append)
    monkeypatch.setenv("COMPUTERNAME", "PICHU")
    return sent


# ── cmd_all: bước nổ ngoại lệ + dừng cứng ────────────────────────────────────

def _steps(monkeypatch, **behaviour):
    """Chuỗi bước giả; behaviour[tên] = mã thoát hoặc ngoại lệ. Trả list bước đã chạy."""
    ran: list = []

    def make(name):
        def fn(args):
            ran.append(name)
            b = behaviour.get(name, 0)
            if isinstance(b, BaseException):
                raise b
            return b
        return name, fn
    monkeypatch.setattr(runpy, "_all_steps", lambda a: [
        make(n) for n in ("sync", "validate", "screener", "news", "test", "train", "doctor", "brief")])
    monkeypatch.setattr(runpy, "cmd_doctor", lambda a: ran.append("doctor(stop)") or 0)
    monkeypatch.setattr(runpy, "_nightly_doctor_alert", lambda *a, **k: None)
    return ran


def _all(**kw):
    return runpy.cmd_all(SimpleNamespace(no_llm_audit=True, **kw))


@pytest.mark.parametrize("step", ["screener", "news", "train", "doctor"])
def test_crash_in_a_soft_step_does_not_cost_the_brief(monkeypatch, on, capsys, step):
    ran = _steps(monkeypatch, **{step: KeyError("time")})
    assert _all() == 0
    assert ran[-1] == "brief" and on == []
    assert "Traceback" in capsys.readouterr().err


@pytest.mark.parametrize("step", ["sync", "validate", "test"])
def test_crash_in_a_gate_step_stops_and_says_which(monkeypatch, on, step):
    ran = _steps(monkeypatch, **{step: KeyError("time")})
    assert _all() == 2
    assert "brief" not in ran and ran[-1] == "doctor(stop)"      # badge vẫn tươi sau khi dừng
    assert len(on) == 1
    assert f"bước {step}" in on[0] and "KeyError" in on[0]
    assert "run_daily.log" in on[0] and "🖥️ DESKTOP" in on[0] and "brief" in on[0]


def test_red_tests_still_stop_the_pipeline_and_now_say_so(monkeypatch, on):
    ran = _steps(monkeypatch, test=2)
    assert _all() == 2
    assert "train" not in ran and "brief" not in ran
    assert len(on) == 1 and "bước test" in on[0] and "FAILED" in on[0]
    assert "python run.py all --no-sync" in on[0]


def test_systemexit_inside_a_step_is_a_crash_but_ctrl_c_is_not_swallowed(monkeypatch, on):
    ran = _steps(monkeypatch, news=SystemExit(2))
    assert _all() == 0 and ran[-1] == "brief"
    _steps(monkeypatch, news=KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        _all()


def test_stop_alert_survives_telegram_down_and_can_be_switched_off(monkeypatch, on):
    _steps(monkeypatch, test=2)

    def down(text):
        raise RuntimeError("mất mạng")
    monkeypatch.setattr(ops, "_default_send", down)
    assert _all() == 2
    monkeypatch.setattr(ops, "_default_send", on.append)
    monkeypatch.setenv(ops.ENV_STOP, "0")
    ran = _steps(monkeypatch, test=2)
    assert _all() == 2 and on == [] and "doctor(stop)" not in ran


# ── updater / rollup: crash ≠ "vài mã lỗi" ───────────────────────────────────

@pytest.mark.parametrize("script", ["vnstock_updater.py", "vnstock_rollup.py"])
def test_child_script_crash_exits_2_with_traceback(tmp_path, script):
    (tmp_path / "pandas.py").write_text("raise RuntimeError('pandas hỏng')\n", encoding="utf-8")
    p = subprocess.run([sys.executable, str(REPO / script), "--check" if "updater" in script else "--dry-run"],
                       capture_output=True, text=True, encoding="utf-8", cwd=tmp_path,
                       env={**os.environ, "PYTHONPATH": str(tmp_path), "PYTHONIOENCODING": "utf-8"})
    assert p.returncode == 2, p.stderr[-400:]
    assert "Traceback" in p.stderr and "pandas hỏng" in p.stderr


def test_rollup_runtime_crash_exits_2_and_argparse_errors_keep_their_code(tmp_path):
    (tmp_path / "data_warehouse" / "_live").mkdir(parents=True)
    pd.DataFrame({"x": [1]}).to_parquet(
        tmp_path / "data_warehouse" / "_live" / "bars_2026-12-22.parquet")     # thiếu cột ticker
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}

    def go(*a):
        return subprocess.run([sys.executable, str(REPO / "vnstock_rollup.py"), *a], cwd=tmp_path,
                              capture_output=True, text=True, encoding="utf-8", env=env)
    p = go("--date", "2026-12-22", "--dry-run")
    assert p.returncode == 2 and "Traceback" in p.stderr
    assert go("--help").returncode == 0
    assert go("--date", "sai").returncode == 1


# ── cmd_news: RSS chạy dù tin theo mã rỗng (thế hệ 6) ────────────────────────

def _news_stubs(monkeypatch, ticker_news):
    import vnstock_news as n
    import vnstock_news_feeds as nf
    import vnstock_sentiment as snt
    calls: list = []
    monkeypatch.setattr(n, "refresh_news", ticker_news)
    monkeypatch.setattr(nf, "refresh", lambda **k: calls.append(k) or [{"_impact": "x"}])
    monkeypatch.setattr(snt, "available_provider", lambda: None)
    monkeypatch.setattr(snt, "cli_engine_label", lambda: None)
    return calls


def test_market_rss_refreshes_even_without_ticker_news(monkeypatch):
    calls = _news_stubs(monkeypatch, lambda: [])
    assert runpy.cmd_news(SimpleNamespace()) == 0
    assert calls == [{"analyze": True}]


def test_market_rss_refreshes_when_scoring_is_off_or_has_no_provider(monkeypatch):
    calls = _news_stubs(monkeypatch, lambda: [{"title": "t"}])
    assert runpy.cmd_news(SimpleNamespace(no_score=True)) == 0
    assert runpy.cmd_news(SimpleNamespace()) == 0
    assert calls == [{"analyze": False}, {"analyze": True}]


def test_ticker_news_crash_does_not_cost_the_rss_section(monkeypatch):
    def boom():
        raise KeyError("time")
    calls = _news_stubs(monkeypatch, boom)
    assert runpy.cmd_news(SimpleNamespace()) == 1 and len(calls) == 1


def test_no_refresh_flag_still_skips_the_rss(monkeypatch):
    import vnstock_news as n
    calls = _news_stubs(monkeypatch, lambda: [])
    monkeypatch.setattr(n, "load_news_cache", lambda: [])
    assert runpy.cmd_news(SimpleNamespace(no_refresh=True)) == 0 and calls == []


def test_failed_rss_refresh_is_a_warning_not_a_clean_exit(monkeypatch):
    import vnstock_news_feeds as nf
    _news_stubs(monkeypatch, lambda: [])

    def boom(**k):
        raise ConnectionError("x")
    monkeypatch.setattr(nf, "refresh", boom)
    assert runpy.cmd_news(SimpleNamespace()) == 1


# ── vietstock hằng tuần ──────────────────────────────────────────────────────

def _vietstock(monkeypatch, tmp_path, counts, n=10, **kw):
    import vnstock_vietstock as v
    for i in range(n):
        (tmp_path / "prices" / f"ticker=A{chr(65 + i)}A").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(v, "_bulk_worker", counts if callable(counts) else lambda chunk, **k: counts)
    a = dict(warehouse=str(tmp_path), ticker=None, bulk=True, register=True, limit=0, workers=1,
             fdate="", tdate="")
    rc = runpy.cmd_vietstock(SimpleNamespace(**{**a, **kw}))
    p = tmp_path / "_meta" / "vietstock_run.json"
    return rc, (json.loads(p.read_text(encoding="utf-8")) if p.exists() else None)


@pytest.mark.parametrize("counts,rc", [
    ((6, 3, 1), 0), ((6, 2, 2), 0), ((5, 2, 3), 1), ((0, 0, 10), 1), ((0, 10, 0), 1)])
def test_vietstock_bulk_exit_code_reflects_the_result(monkeypatch, tmp_path, counts, rc):
    got, run = _vietstock(monkeypatch, tmp_path, counts)
    assert got == rc
    assert (run["ok"], run["empty"], run["fail"]) == counts
    assert bool(run.get("last_good")) is (rc == 0)


def test_vietstock_bad_run_keeps_the_date_of_the_last_good_one(monkeypatch, tmp_path):
    _, good = _vietstock(monkeypatch, tmp_path, (9, 1, 0))
    _, bad = _vietstock(monkeypatch, tmp_path, (0, 0, 10))
    assert bad["last_good"] == good["last_good"] and bad["ok"] == 0


def test_vietstock_worker_crash_counts_as_failure(monkeypatch, tmp_path):
    def boom(chunk, **k):
        raise ConnectionError("x")
    rc, run = _vietstock(monkeypatch, tmp_path, boom)
    assert rc == 1 and run["fail"] == 10


def test_vietstock_partial_or_readonly_run_does_not_claim_the_week(monkeypatch, tmp_path):
    assert _vietstock(monkeypatch, tmp_path, (3, 0, 0), limit=3)[1] is None
    assert _vietstock(monkeypatch, tmp_path, (9, 1, 0), register=False)[1] is None


def _exdiv(monkeypatch, tmp_path, run=None):
    import vnstock_market_analyzer as ma
    monkeypatch.setattr(ma, "exdiv_source_status", lambda days_back=7: {
        "recent": 2, "total_cash": 400, "source": "registry", "days_back": 7})
    monkeypatch.setattr(doc, "_META", tmp_path)
    if run is not None:
        (tmp_path / "vietstock_run.json").write_text(json.dumps(run), encoding="utf-8")
    return doc.check_exdiv_source()


def test_exdiv_warns_when_the_weekly_job_stopped_succeeding(monkeypatch, tmp_path):
    def ago(n):
        return (datetime.now() - timedelta(days=n)).isoformat()
    assert _exdiv(monkeypatch, tmp_path)["status"] == "ok"            # vừa cập nhật code
    assert _exdiv(monkeypatch, tmp_path, {"ran_at": ago(1), "last_good": ago(14)})["status"] == "ok"
    r = _exdiv(monkeypatch, tmp_path, {"ran_at": ago(2), "last_good": ago(16), "ok": 0, "fail": 9})
    assert r["status"] == "warn" and "16 ngày" in r["message"] and "vietstock --bulk" in r["fix"]
    # chưa lần nào tốt: tính từ lượt đầu có sổ
    assert _exdiv(monkeypatch, tmp_path, {"ran_at": ago(0), "since": ago(2)})["status"] == "ok"
    assert _exdiv(monkeypatch, tmp_path, {"ran_at": ago(0), "since": ago(20)})["status"] == "warn"


# ── brief trắng: gửi thông báo nhưng không đóng dấu ──────────────────────────

def _real_close_push(monkeypatch, results):
    import vnstock_brief as vb
    import vnstock_telegram as tg
    sent: list = []
    monkeypatch.delenv("VNSTOCK_PIPELINE_BRIEF", raising=False)
    monkeypatch.setattr(tg, "send_message", lambda t, **k: sent.append(t) or {"result": {"message_id": 1}})
    monkeypatch.setattr(tg, "_load_env", lambda: None)
    for name, val in (("_closed_today_block", ""), ("_market_header_lines", []),
                      ("_open_recs_block", ""), ("_brief_header", "HDR")):
        monkeypatch.setattr(tg, name, lambda *a, _v=val, **k: _v)
    monkeypatch.setattr(runpy, "_should_push_close", lambda *a, **k: (True, ""))

    def gen(**k):
        if isinstance(results, Exception):
            raise results
        return results
    monkeypatch.setattr(vb, "generate_brief", gen)
    return sent


@pytest.mark.parametrize("results", [KeyError("time"), {"Gemini": (None, "503"), "Groq": (None, "429")}])
def test_empty_brief_is_reported_but_the_session_stays_open(tmp_path, monkeypatch, results):
    sent = _real_close_push(monkeypatch, results)
    args = SimpleNamespace(warehouse=str(tmp_path))
    assert runpy.cmd_brief(args) == 1
    assert len(sent) == 1 and "python run.py brief" in sent[0]
    assert not runpy._brief_push_marker(args).exists()
    assert runpy.cmd_telegram(SimpleNamespace(warehouse=str(tmp_path), action="close")) == 1
    assert not runpy._brief_push_marker(args).exists()
    _real_close_push(monkeypatch, {"Gemini": ("## Stance\nTRUNG TÍNH", None)})
    assert runpy.cmd_brief(args) == 0                                  # chạy lại là được
    assert runpy._brief_push_marker(args).exists()


def test_empty_morning_brief_returns_1(tmp_path, monkeypatch):
    sent = _real_close_push(monkeypatch, {"Gemini": (None, "503")})
    a = SimpleNamespace(warehouse=str(tmp_path), action="morning")
    assert runpy.cmd_telegram(a) == 1 and len(sent) == 1
    _real_close_push(monkeypatch, {"Gemini": ("ok rồi", None)})
    assert runpy.cmd_telegram(a) == 0


# ── Claude hỏng: chân brief + chuỗi phiên trong marker ───────────────────────

def test_close_brief_footer_says_claude_failed_and_who_wrote_it(tmp_path, monkeypatch):
    import vnstock_brief_pack as bp
    import vnstock_telegram as tg
    sent = _real_close_push(monkeypatch, {"Gemini": ("TRUNG TÍNH", None)})
    monkeypatch.setenv("VNSTOCK_BRIEF_ENGINE", "claude")
    monkeypatch.setattr(bp, "build_pack", lambda *a: {"prompt": "p", "session": "2026-12-22"})
    monkeypatch.setattr(bp, "write_pack", lambda *a: None)
    monkeypatch.setattr(bp, "run_claude_cli", lambda p: ("", "rc=1: Failed & <b>x</b>\nOAuth expired", {}))
    assert runpy.cmd_brief(SimpleNamespace(warehouse=str(tmp_path))) == 0
    foot = sent[0].splitlines()[-1]
    assert "⚠ Claude lỗi (rc=1: Failed & ‹b›x‹/b› OAuth expired) — bản này do Gemini viết" in foot
    assert "&amp;amp;" not in tg._sanitize_html(foot) and "<b>" not in tg._sanitize_html(foot)
    monkeypatch.setenv("VNSTOCK_BRIEF_ENGINE", "ladder")               # cố ý dùng ladder: không cảnh báo
    assert runpy.cmd_brief(SimpleNamespace(warehouse=str(tmp_path))) == 0
    assert "Claude" not in sent[1].splitlines()[-1]


def test_claude_fail_streak_counts_sessions_not_sends(tmp_path, monkeypatch):
    args = SimpleNamespace(warehouse=str(tmp_path))

    def write(day, **kw):
        monkeypatch.setattr(runpy, "_close_session_date", lambda now: date(2026, 12, day))
        runpy._write_close_marker(args, **kw)
        return json.loads(runpy._brief_push_marker(args).read_text(encoding="utf-8")).get(
            "claude_fail_streak", 0)
    bad = dict(engine="ladder", agent="Gemini", note="Failed to authenticate")
    assert write(16, **bad) == 1
    assert write(16, **bad) == 1                    # gửi lại cùng phiên không tính thêm
    assert write(17, **bad) == 2
    assert write(18, **bad) == 3
    assert write(21, engine="claude", agent="Claude Code") == 0
    assert write(22, **bad) == 1
    assert write(23, engine="ladder", agent="Gemini") == 0             # ladder cố ý


def test_morning_catchup_records_the_skipped_session(tmp_path, monkeypatch):
    class Clock:
        @staticmethod
        def now():
            return datetime(2026, 12, 22, 8, 40)                       # thứ Ba, chạy bù sáng
    monkeypatch.setattr(runpy, "_datetime", Clock)
    monkeypatch.delenv("VNSTOCK_PIPELINE_BRIEF", raising=False)
    args = SimpleNamespace(warehouse=str(tmp_path), pipeline_started=datetime(2026, 12, 22, 8, 20))
    assert runpy.cmd_brief(args) == 0
    m = json.loads(runpy._brief_push_marker(args).read_text(encoding="utf-8"))
    assert m["skipped"]["session"] == "2026-12-21" and "close" not in m
    # lệnh tay trước giờ, nút "Cập nhật còn lại" (--no-sync) không phải chạy bù ⇒ không ghi gì,
    # kẻo xoá dấu vết brief tối qua mất thật
    for extra in ({}, {"pipeline_started": args.pipeline_started, "no_sync": True}):
        runpy._brief_push_marker(args).unlink(missing_ok=True)
        assert runpy.cmd_brief(SimpleNamespace(warehouse=str(tmp_path), **extra)) == 0
        assert not runpy._brief_push_marker(args).exists()


# ── A. đèn canh chéo máy (💻 laptop, mỗi giờ) ────────────────────────────────

def _kho(meta, session, brief=None, ran="19:40:00", running=None, ran_day=None):
    meta.mkdir(parents=True, exist_ok=True)
    (meta / "pipeline_status.json").write_text(json.dumps({"updater": {
        "last_run_at": f"{ran_day or session}T{ran}", "last_machine": "PICHU", "last_result": "success",
        "covered_session": session, "last_success_date": ran_day or session}}), encoding="utf-8")
    (meta / "brief_push.json").write_text(json.dumps({"close": brief or session}), encoding="utf-8")
    if running:
        (meta / "pipeline_running.json").write_text(json.dumps(
            {"machine": "PICHU", "started_at": running, "command": "all"}), encoding="utf-8")


CAUSE = "pipeline không chạy HOẶC Dropbox tắt sync"


@pytest.fixture
def laptop(on, monkeypatch):
    monkeypatch.setenv("COMPUTERNAME", "CFA-BINHLD-LT")
    return on


def test_watchdog_reports_a_missing_sync_once(tmp_path, laptop):
    _kho(tmp_path, "2026-12-21")
    for hh in (7, 8, 9, 13):                                            # thứ Tư 23/12
        ops.run_watchdog(tmp_path, now=datetime(2026, 12, 23, hh, 5))
    assert len(laptop) == 1
    assert "22/12" in laptop[0] and CAUSE in laptop[0] and "nghỉ lễ" in laptop[0]
    assert "💻 LAPTOP" in laptop[0] and "🖥️ DESKTOP" in laptop[0]
    ops.run_watchdog(tmp_path, now=datetime(2026, 12, 24, 8, 5))        # phiên sau vẫn thiếu
    assert len(laptop) == 2 and "23/12" in laptop[1]


def test_watchdog_reports_a_missing_brief(tmp_path, laptop):
    _kho(tmp_path, "2026-12-22", brief="2026-12-21")
    ops.run_watchdog(tmp_path, now=datetime(2026, 12, 23, 8, 5))
    assert len(laptop) == 1 and "Brief chiều 22/12" in laptop[0] and CAUSE in laptop[0]


def test_watchdog_is_quiet_when_last_night_arrived(tmp_path, laptop):
    _kho(tmp_path, "2026-12-22")
    ops.run_watchdog(tmp_path, now=datetime(2026, 12, 23, 8, 5))
    assert laptop == []


def test_watchdog_does_not_ask_for_weekend_sessions(tmp_path, laptop):
    _kho(tmp_path, "2026-12-18")                                        # thứ Sáu đủ cả
    for d in (19, 20, 21):                                              # T7, CN, T2
        ops.run_watchdog(tmp_path, now=datetime(2026, 12, d, 9, 0))
    assert laptop == []
    _kho(tmp_path, "2026-12-17")                                        # thứ Sáu thiếu: báo MỘT lần
    for d in (19, 20, 21):
        ops.run_watchdog(tmp_path, now=datetime(2026, 12, d, 9, 0))
    assert len(laptop) == 1 and "18/12" in laptop[0]


def test_watchdog_waits_while_the_pipeline_is_running(tmp_path, laptop):
    _kho(tmp_path, "2026-12-21", running="2026-12-23T08:20:00")
    ops.run_watchdog(tmp_path, now=datetime(2026, 12, 23, 9, 0))
    assert laptop == []
    ops.run_watchdog(tmp_path, now=datetime(2026, 12, 23, 14, 0))       # marker > 5 giờ = mồ côi
    assert len(laptop) == 1


def test_watchdog_stays_out_of_the_evening_run_and_fixed_holidays(tmp_path, laptop):
    _kho(tmp_path, "2026-12-21")
    ops.run_watchdog(tmp_path, now=datetime(2026, 12, 23, 23, 30))
    _kho(tmp_path, "2026-12-31")
    ops.run_watchdog(tmp_path, now=datetime(2027, 1, 2, 9, 0))          # phiên "01/01" không có thật
    assert laptop == []


def test_watchdog_retries_after_a_failed_send(tmp_path, laptop, monkeypatch):
    _kho(tmp_path, "2026-12-21")

    def down(text):
        raise RuntimeError("mất mạng")
    monkeypatch.setattr(ops, "_default_send", down)
    ops.run_watchdog(tmp_path, now=datetime(2026, 12, 23, 8, 5))
    monkeypatch.setattr(ops, "_default_send", laptop.append)
    ops.run_watchdog(tmp_path, now=datetime(2026, 12, 23, 9, 5))
    assert len(laptop) == 1


def test_watchdog_does_not_repeat_hourly_when_state_cannot_be_saved(tmp_path, laptop, monkeypatch):
    _kho(tmp_path, "2026-12-21")

    def locked(*a, **k):
        raise PermissionError("Dropbox giữ file")
    monkeypatch.setattr(ops, "_save", locked)
    for hh in (8, 9, 10):
        ops.run_watchdog(tmp_path, now=datetime(2026, 12, 23, hh, 5))
    assert laptop == []


def test_watchdog_survives_missing_or_corrupt_markers(tmp_path, laptop):
    ops.run_watchdog(tmp_path / "không có", now=datetime(2026, 12, 23, 8, 5))
    (tmp_path / "pipeline_status.json").write_text("{rác", encoding="utf-8")
    ops.run_watchdog(tmp_path, now=datetime(2026, 12, 23, 8, 5))
    assert laptop == []


def test_news_alert_step_runs_the_watchdog_without_changing_its_rc(tmp_path, monkeypatch, on):
    import vnstock_news_alert as na
    calls: list = []

    def boom(meta, **k):
        calls.append(meta)
        raise KeyError("x")
    monkeypatch.setattr(ops, "run_watchdog", boom)
    monkeypatch.setattr(na, "run", lambda **k: 1)
    monkeypatch.setattr(na, "enabled_sources", lambda only=None: [])
    a = dict(warehouse=str(tmp_path))
    assert runpy.cmd_news_alert(SimpleNamespace(**a)) == 1
    assert calls == [tmp_path / "_meta"]
    runpy.cmd_news_alert(SimpleNamespace(**a, dry_run=True))
    runpy.cmd_news_alert(SimpleNamespace(**a, sources="bsky"))
    assert len(calls) == 1


def test_watchdog_kill_switch(tmp_path, laptop, monkeypatch):
    _kho(tmp_path, "2026-12-21")
    monkeypatch.setenv(ops.ENV_WATCHDOG, "0")
    ops.run_watchdog(tmp_path, now=datetime(2026, 12, 23, 8, 5))
    assert laptop == []


# ── B. doctor sau brief: chỉ báo cái MỚI xấu đi ──────────────────────────────

def _r(key, status="warn", msg="hỏng rồi", fix="python run.py x"):
    return doc._result(key, f"Mục {key}", status, msg, fix)


def _night(meta, on, day, *results, month=12, **kw):
    """Một đêm: trả tin gửi đêm đó (None = im)."""
    n = len(on)
    ops.run_doctor_diff(list(results), meta, now=datetime(2026, month, day, 21, 0), **kw)
    assert len(on) - n <= 1
    return on[-1] if len(on) > n else None


def test_first_run_is_one_summary_then_quiet(tmp_path, on):
    bad = [_r(f"k{i}") for i in range(9)]
    first = _night(tmp_path, on, 22, *bad, _r("fine", "ok"))
    assert "Mục k0" in first and "3 mục nữa" in first and "Mục fine" not in first
    assert _night(tmp_path, on, 23, *bad) is None


def test_only_the_new_check_is_reported_with_message_and_fix(tmp_path, on):
    _night(tmp_path, on, 22, _r("old"))
    text = _night(tmp_path, on, 23, _r("old"), _r("new", "error", "nguồn chết", "python run.py news"))
    assert "Mục new" in text and "nguồn chết" in text and "🖥️ DESKTOP: python run.py news" in text
    assert "Mục old" not in text


def test_flapping_check_is_reported_once(tmp_path, on):
    _night(tmp_path, on, 1, _r("x", "ok"))
    said = [_night(tmp_path, on, d, _r("f", "warn" if d % 2 else "ok")) for d in range(2, 16)]
    assert sum("mục mới" in t for t in said if t) == 1
    assert sum(t is not None for t in said) <= 3            # + nhắc đầu tuần


def test_a_check_that_was_fine_for_over_a_week_is_new_again(tmp_path, on):
    _night(tmp_path, on, 1, _r("f"))
    assert _night(tmp_path, on, 4, _r("f", "ok")) is None
    assert "Mục f" in _night(tmp_path, on, 11, _r("f"))


def test_warn_turning_into_error_is_reported(tmp_path, on):
    _night(tmp_path, on, 22, _r("f"))
    assert "❌" in _night(tmp_path, on, 23, _r("f", "error"))
    assert _night(tmp_path, on, 24, _r("f")) is None
    assert _night(tmp_path, on, 25, _r("f", "error")) is None           # dao động warn↔error


def test_monday_reminds_what_is_still_open(tmp_path, on):
    _night(tmp_path, on, 17, _r("a"), _r("b"))
    assert _night(tmp_path, on, 18, _r("a"), _r("b")) is None
    text = _night(tmp_path, on, 21, _r("a"), _r("b", "ok"), _r("c"))    # thứ Hai
    assert "Mục c" in text and "vẫn chưa xong" in text and "Mục a" in text and "Mục b" not in text
    assert _night(tmp_path, on, 28, _r("z", "ok")) is None              # hết việc thì im


def test_diff_uses_its_own_baseline_not_doctor_status(tmp_path, on):
    _night(tmp_path, on, 22, _r("a", "ok"))
    (tmp_path / "doctor_status.json").write_text(json.dumps({"checks": [_r("a")]}), encoding="utf-8")
    assert "Mục a" in _night(tmp_path, on, 23, _r("a"))                 # chạy tay không nuốt mất


def test_failed_send_is_retried_the_next_night(tmp_path, on, monkeypatch):
    _night(tmp_path, on, 22, _r("a", "ok"))

    def down(text):
        raise RuntimeError("x")
    monkeypatch.setattr(ops, "_default_send", down)
    ops.run_doctor_diff([_r("a")], tmp_path, now=datetime(2026, 12, 23, 21))
    monkeypatch.setattr(ops, "_default_send", on.append)
    assert "Mục a" in _night(tmp_path, on, 24, _r("a"))


def test_claude_fault_is_not_told_twice_the_same_night(tmp_path, on):
    _night(tmp_path, on, 21, _r("x", "ok"))
    led = _r("llm_ledger", msg="hôm nay … Claude Code 0/9 lượt được")
    text = _night(tmp_path, on, 22, _r("brief_engine"), led)
    assert "Mục brief_engine" in text and "Mục llm_ledger" not in text
    other = tmp_path / "b"
    _night(other, on, 21, _r("x", "ok"))
    assert _night(other, on, 22, _r("brief_engine"), led, claude_told=True) is None


def test_long_doctor_text_is_shortened_and_cannot_inject_tags(tmp_path, on):
    import vnstock_telegram as tg
    _night(tmp_path, on, 21, _r("x", "ok"))
    text = _night(tmp_path, on, 22, _r("a", msg="dài " * 200, fix="--ticker <MÃ> <b>"))
    assert len(text) < 700 and "‹MÃ›" in text and "<MÃ>" not in text
    assert tg._sanitize_html(text).count("<b>") == tg._sanitize_html(text).count("</b>")


def test_cmd_all_reports_a_soft_step_crash_after_the_brief(tmp_path, monkeypatch, on):
    meta = tmp_path / "_meta"
    nightly = runpy._nightly_doctor_alert
    ran = _steps(monkeypatch, news=KeyError("time"))
    monkeypatch.setattr(runpy, "_nightly_doctor_alert", nightly)
    monkeypatch.setattr(doc, "_META", meta)
    monkeypatch.setattr(doc, "run_checks", lambda net=False: [_r("a", "ok")])
    assert _all() == 0
    assert ran[-1] == "brief" and len(on) == 1
    assert "Bước news" in on[0] and "KeyError" in on[0]
    assert (meta / "doctor_status.json").exists()                       # badge theo bản sau brief
    assert _all(no_sync=True) == 0 and len(on) == 1                     # nút dashboard: không báo


# Tin danh mục mất là mỗi phiên một sự cố riêng, không phải "mục doctor vẫn còn xấu".

@pytest.fixture
def note(tmp_path, monkeypatch, on):
    """Một lượt `cmd_all` thật với bước holdings-note hỏng; trả các tin gửi trong lượt đó."""
    monkeypatch.setenv("VNSTOCK_HOLDINGS_NOTE", "1")
    monkeypatch.setattr(doc, "_META", tmp_path / "_meta")
    monkeypatch.setattr(doc, "run_checks", lambda net=False: [_r("a", "ok")])
    monkeypatch.setattr(runpy, "cmd_doctor", lambda a: 0)

    def night(day, hour=19, *, news=None, audit=0, **kw):
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, day, hour)

        def step(result):
            def fn(args):
                if isinstance(result, BaseException):
                    raise result
                return result
            return fn
        monkeypatch.setattr(runpy, "_datetime", Clock)
        monkeypatch.setattr(runpy, "_all_steps", lambda a: [
            ("news", step(news or 0)),
            ("holdings-note", step(RuntimeError("không gửi được tin danh mục sau 3 lần"))),
            ("audit", step(audit)), ("brief", step(0))])
        n = len(on)
        _all(warehouse=str(tmp_path), **kw)
        return on[n:]
    return night


def test_a_lost_holdings_note_is_reported_every_session(note):
    for day, kw in ((22, {}), (23, {}), (24, {}), (25, {"no_sync": True})):
        sent = note(day, **kw)
        assert len(sent) == 1, day
        assert f"{day}/12" in sent[0] and "chưa gửi được" in sent[0]
        assert "không gửi được tin danh mục sau 3 lần" in sent[0]
        assert "🖥️ DESKTOP" in sent[0] and "python run.py holdings-note" in sent[0]
        # Danh mục trống mà có cảnh báo giá thì tin này cũng mất: đừng chỉ nói về mã đang giữ.
        assert "Mức cắt lỗ, cảnh báo giá và hạn quyền mua tối nay chưa được báo." in sent[0]


def test_a_lost_holdings_note_is_reported_once_per_session(note):
    assert len(note(24)) == 1
    assert note(24, 21, no_sync=True) == [] and note(25, 9, no_sync=True) == []     # vẫn là phiên 24/12
    assert len(note(25)) == 1


def test_a_lost_holdings_note_leaves_the_quiet_rule_of_other_steps_alone(note):
    crash = KeyError("time")
    first = note(22, news=crash)
    assert len(first) == 2 and sum("Bước news" in t for t in first) == 1
    assert all("holdings-note" not in t for t in first if "Bước news" in t)
    assert len(note(23, news=crash)) == 1                                           # news im, tin danh mục vẫn báo


def test_a_lost_holdings_note_is_reported_when_a_later_step_stops_the_run(note):
    sent = note(24, audit=2)
    assert any("Pipeline dừng ở bước audit" in t for t in sent)
    assert sum("chưa gửi được" in t for t in sent) == 1


def test_a_report_telegram_refused_is_tried_again_in_the_same_session(note, on, monkeypatch):
    def down(text):
        raise ConnectionError("mất mạng")
    monkeypatch.setattr(ops, "_default_send", down)
    note(24)
    monkeypatch.setattr(ops, "_default_send", on.append)
    assert len(note(24, 22, no_sync=True)) == 1


def test_no_report_when_the_holdings_note_is_switched_off(note, monkeypatch):
    monkeypatch.setenv("VNSTOCK_HOLDINGS_NOTE", "0")
    assert note(24) == []


def test_cmd_all_reports_a_brief_that_failed_without_any_message(tmp_path, monkeypatch, on, capsys):
    nightly = runpy._nightly_doctor_alert
    _steps(monkeypatch)
    monkeypatch.setattr(runpy, "_nightly_doctor_alert", nightly)
    monkeypatch.setattr(runpy, "_all_steps", lambda a: [("brief", runpy.cmd_brief)])
    monkeypatch.setattr(runpy, "_should_push_close", lambda *a, **k: (True, ""))
    monkeypatch.delenv("VNSTOCK_PIPELINE_BRIEF", raising=False)
    monkeypatch.setattr(doc, "_META", tmp_path / "_meta")
    monkeypatch.setattr(doc, "run_checks", lambda net=False: [_r("a", "ok")])

    def boom(args):
        raise KeyError("finalize")
    monkeypatch.setattr(runpy, "_send_close_brief", boom)
    assert _all(warehouse=str(tmp_path)) == 0
    assert len(on) == 1 and "Bước brief" in on[0] and "finalize" in on[0]
    assert "python run.py brief" in on[0]                               # lệnh cứu, còn trong tối nay
    assert "Traceback" in capsys.readouterr().err


# ── C. probe Claude đầu phát ─────────────────────────────────────────────────

AUTH = "claude CLI rc=1: Failed to authenticate: OAuth session expired and could not be refreshed"


def _claude(monkeypatch, tmp_path, res, env_token=None):
    monkeypatch.setenv("VNSTOCK_BRIEF_ENGINE", "claude")
    monkeypatch.delenv("VNSTOCK_PIPELINE_BRIEF", raising=False)
    monkeypatch.setenv(ops.TOKEN_ENV, "cu")
    probes: list = []

    def check(**k):
        probes.append(1)
        if not res["ok"]:
            vcc._mark_dead(AUTH)
        return res
    monkeypatch.setattr(vcc, "cli_check", check)
    monkeypatch.setattr(doc, "_REPO", tmp_path)
    if env_token:
        (tmp_path / ".env").write_text(f"A=1\n{ops.TOKEN_ENV}={env_token}\n", encoding="utf-8")
    return probes


BAD = {"ok": False, "exe": "C:/Users/admin/.local/bin/claude.exe", "probe": {"error": AUTH}}


def test_dead_claude_is_announced_before_the_pipeline_with_what_to_do(tmp_path, monkeypatch, on):
    seen: dict = {}
    _steps(monkeypatch)
    monkeypatch.setattr(runpy, "_all_steps", lambda a: [
        ("sync", lambda a: seen.update(msgs=len(on), dead=vcc._DEAD_REASON) or 0),
        ("brief", lambda a: 0)])
    _claude(monkeypatch, tmp_path, BAD)
    assert _all() == 0
    assert seen == {"msgs": 1, "dead": None}          # báo TRƯỚC, không đánh chết Claude cả phát
    assert "OAuth session expired" in on[0] and "setup-token" in on[0]
    assert ops.TOKEN_ENV in on[0] and ".env" in on[0] and "🖥️ DESKTOP" in on[0]
    assert "python run.py brief --force" in on[0]
    assert "C:/Users/admin/.local/bin/claude.exe" in on[0]


def test_transient_claude_error_does_not_ask_for_a_new_token(on):
    on_text = ops.claude_text("API Error: 529 Overloaded", "claude.exe", datetime(2026, 12, 23, 18))
    assert "setup-token" not in on_text and "529" in on_text and "tự thử lại" in on_text
    assert "setup-token" in ops.claude_text(AUTH, "claude.exe", datetime(2026, 12, 23, 18))


@pytest.mark.parametrize("line", ['"moi" # hết hạn 2027', "moi # ghi chú", "'moi'", "moi"])
def test_token_is_read_the_way_dotenv_reads_it(tmp_path, monkeypatch, line):
    monkeypatch.setenv(ops.TOKEN_ENV, "cu")
    monkeypatch.setattr(doc, "_REPO", tmp_path)
    (tmp_path / ".env").write_text(f"{ops.TOKEN_ENV}={line}\n", encoding="utf-8")
    ops.refresh_claude_token()
    assert os.environ[ops.TOKEN_ENV] == "moi"


def test_new_token_in_dotenv_is_used_by_the_brief_step(tmp_path, monkeypatch, on):
    seen: dict = {}

    def brief(a):
        seen.update(token=os.environ[ops.TOKEN_ENV], dead=vcc._DEAD_REASON)
        return 0

    def news(a):                                      # giữa phát: Claude lại chết trong tiến trình
        vcc._mark_dead(AUTH)
        (tmp_path / ".env").write_text(f"{ops.TOKEN_ENV}=moi\n", encoding="utf-8")
        return 0
    _steps(monkeypatch)
    monkeypatch.setattr(runpy, "_all_steps", lambda a: [("news", news), ("brief", brief)])
    _claude(monkeypatch, tmp_path, BAD)
    assert _all() == 0
    assert seen == {"token": "moi", "dead": None}


def test_healthy_claude_sends_nothing_and_env_is_left_alone(tmp_path, monkeypatch, on):
    seen: dict = {}
    _steps(monkeypatch)
    monkeypatch.setattr(runpy, "_all_steps", lambda a: [
        ("brief", lambda a: seen.update(t=os.environ[ops.TOKEN_ENV]) or 0)])
    probes = _claude(monkeypatch, tmp_path, {"ok": True, "probe": {"elapsed_s": 3}}, env_token="khac")
    assert _all() == 0
    assert probes == [1] and on == [] and seen["t"] == "cu"


def test_no_probe_when_ladder_is_configured_or_switched_off(tmp_path, monkeypatch, on):
    _steps(monkeypatch)
    probes = _claude(monkeypatch, tmp_path, BAD)
    monkeypatch.setenv("VNSTOCK_BRIEF_ENGINE", "ladder")
    assert _all() == 0
    monkeypatch.setenv("VNSTOCK_BRIEF_ENGINE", "claude")
    monkeypatch.setenv(ops.ENV_CLAUDE, "0")
    assert _all() == 0
    assert probes == [] and on == []


def test_probe_itself_crashing_never_costs_the_pipeline(tmp_path, monkeypatch, on):
    ran = _steps(monkeypatch)
    _claude(monkeypatch, tmp_path, BAD)

    def boom(**k):
        raise OSError("x")
    monkeypatch.setattr(vcc, "cli_check", boom)
    assert _all() == 0 and ran[-1] == "brief"


# ── nền ──────────────────────────────────────────────────────────────────────

def test_every_switch_is_documented_and_off_under_pytest():
    text = (REPO / "docs" / "VAN-HANH.md").read_text(encoding="utf-8")
    for env in ops.ENVS:
        assert env in text and not ops.enabled(env)


def test_send_falls_back_to_the_news_bot_when_default_is_not_configured(monkeypatch):
    """💻 laptop có thể chỉ khai TELEGRAM_NEWS_* — đèn canh câm là mất luôn ý nghĩa."""
    import vnstock_telegram as tg
    seen: list = []

    def send(text, channel=None, **k):
        if channel is None:
            raise RuntimeError("TELEGRAM_BOT_TOKEN chưa set trong .env")
        seen.append((text, channel))
    monkeypatch.setattr(tg, "send_message", send)
    _REAL_SEND("x")
    assert seen == [("x", "news")]


# ── Một mã hỏng / guard nổ không được làm mất brief cả đêm (23/12) ───────────

def test_validate_skips_a_ticker_it_cannot_check(tmp_path, capsys):
    """Một parquet thiếu cột `time` từng nổ KeyError ⇒ cửa `validate` dừng cả pipeline."""
    import run as rp
    good = pd.DataFrame({"time": pd.to_datetime(["2026-12-21", "2026-12-22"]), "open": 10.0, "high": 11.0,
                         "low": 9.0, "close": 10.5, "volume": 1000})
    for tk, df in (("AAA", good.drop(columns="time")), ("BBB", good)):
        d = tmp_path / "prices" / f"ticker={tk}" / "year=2026"
        d.mkdir(parents=True)
        df.to_parquet(d / "prices.parquet", index=False)
    assert rp.cmd_validate(SimpleNamespace(warehouse=str(tmp_path))) == 1
    out = capsys.readouterr().out
    assert "AAA" in out and "2 rows → 2 valid" in out


@pytest.mark.parametrize("where", ["finalize_brief", "write_final"])
def test_claude_brief_crash_after_writing_falls_back_or_still_sends(monkeypatch, tmp_path, where):
    """Guard nổ ⇒ rơi về ladder kèm lý do; chỉ hỏng bản lưu ⇒ vẫn gửi bản Claude."""
    import run as rp
    import vnstock_brief_pack as bp
    import vnstock_telegram as tg
    sent = []
    monkeypatch.setattr(bp, "build_pack", lambda kind: {"prompt": "p"})
    monkeypatch.setattr(bp, "write_pack", lambda *a: None)
    monkeypatch.setattr(bp, "run_claude_cli", lambda p: ("thân brief", None, {"model": "m"}))
    monkeypatch.setattr(bp, "outcome_line", lambda *a: "")
    monkeypatch.setattr(bp, "write_raw", lambda *a: None)
    monkeypatch.setattr(bp, "finalize_brief", lambda *a, **k: {"text": "thân brief", "brief_id": 7})
    monkeypatch.setattr(bp, "write_final", lambda *a: None)
    monkeypatch.setattr(tg, "push_close_brief", lambda **k: sent.append(k) or {"result": {}})

    def boom(*a, **k):
        raise (OSError if where == "write_final" else RuntimeError)("nổ")
    monkeypatch.setattr(bp, where, boom)
    args = SimpleNamespace(warehouse=str(tmp_path))
    resp = rp._close_brief_via_claude(args)
    if where == "finalize_brief":
        assert resp is None and not sent and "nổ" in args.claude_error
    else:
        assert resp == {"result": {}} and sent[0]["ai_block"] == "thân brief"
