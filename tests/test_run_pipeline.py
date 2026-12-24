"""Tests cho run.py `all --no-sync` (nút "🧩 Cập nhật còn lại" trên dashboard):
bỏ ĐÚNG sync+validate, giữ nguyên thứ tự phần còn lại."""
from __future__ import annotations

import os
import sys
from datetime import datetime as _dt
from types import SimpleNamespace

import run as runpy


def test_all_steps_default_full_chain():
    names = [n for n, _ in runpy._all_steps(SimpleNamespace())]
    assert names[:3] == ["sync", "validate", "screener"]
    # mcp-enrich (U79, chạy bóng) + assets-mcp (U82) đứng SAU brief — không làm chậm brief
    assert "news" in names and names[-4:] == ["doctor", "brief", "mcp-enrich", "assets-mcp"]


def test_all_steps_no_sync_drops_sync_and_validate_only():
    names = [n for n, _ in runpy._all_steps(SimpleNamespace(no_sync=True))]
    assert "sync" not in names and "validate" not in names
    # phần còn lại giữ NGUYÊN thứ tự pipeline đêm (train SAU audit — rec vừa
    # đóng thì strategy health mới có số; TRƯỚC reflection)
    assert names == ["screener", "news", "foreign-flow", "macro", "gold", "assets",
                     "futures-foreign", "exchange-status", "holdings-feed", "horizons", "allocation", "test",
                     "holdings-note", "audit", "train",
                     "reflection", "doctor", "brief", "mcp-enrich", "assets-mcp"]


def test_holdings_note_runs_after_everything_it_reads():
    """Tin tối đọc `_meta/median_breadth.json` (bước screener ghi), cờ của Sở và hạn quyền mua."""
    names = [n for n, _ in runpy._all_steps(SimpleNamespace())]
    for step in ("screener", "exchange-status", "holdings-feed"):
        assert names.index(step) < names.index("holdings-note"), step


def test_holdings_feed_step_passes_the_flag_and_never_hard_fails(monkeypatch):
    seen: list = []
    monkeypatch.setattr(runpy, "_run", lambda cmd: seen.append(cmd[1:]) or 2)
    for argv in ([], ["--probe"], ["--show"], ["--force"], ["--dry-run"]):
        args = runpy.build_parser().parse_args(["holdings-feed", *argv])
        assert runpy._DISPATCH[args.subcommand](args) == 1          # hỏng cũng không dừng pipeline
    assert all(script.endswith("vnstock_holdings_feed.py") for script, _ in seen)
    assert [flag for _, flag in seen] == ["--refresh", "--probe", "--show", "--force", "--dry-run"]


def test_steps_that_call_out_are_off_in_every_test():
    """Test chạy `cmd_all` thật không được gửi tin danh mục hay gọi connector."""
    for env in ("VNSTOCK_HOLDINGS_NOTE", "VNSTOCK_EXCHANGE_STATUS", "VNSTOCK_HOLDINGS_FEED"):
        assert os.environ[env] == "0"


def test_the_new_test_files_run_in_the_fast_list():
    src = (runpy.REPO_ROOT / "run.py").read_text(encoding="utf-8")
    for f in ("holdings_feed", "holdings_lines", "price_alerts", "median_breadth"):
        assert f'"tests/test_{f}.py"' in src


def test_all_steps_no_sync_no_news():
    names = [n for n, _ in runpy._all_steps(
        SimpleNamespace(no_sync=True, no_news=True))]
    assert "news" not in names and names[0] == "screener"


def test_all_steps_no_train_drops_train_only():
    names = [n for n, _ in runpy._all_steps(SimpleNamespace(no_train=True))]
    assert "train" not in names
    assert names[:3] == ["sync", "validate", "screener"]
    assert "audit" in names and "reflection" in names


def test_parser_accepts_no_sync_flag():
    args = runpy.build_parser().parse_args(["all", "--no-sync"])
    assert args.no_sync is True
    assert runpy.build_parser().parse_args(["all"]).no_sync is False


def test_parser_accepts_no_train_and_train_subcommand():
    assert runpy.build_parser().parse_args(["all", "--no-train"]).no_train is True
    assert runpy.build_parser().parse_args(["train"]).subcommand == "train"
    assert runpy._DISPATCH["train"] is runpy.cmd_train


def test_dashboard_button_wired_to_no_sync():
    src = (__import__("pathlib").Path(__file__).resolve().parent.parent
           / "vnstock_dashboard.py").read_text(encoding="utf-8")
    assert "Cập nhật còn lại" in src
    assert '"all", "--no-sync"' in src


# ─── Bước 14: brief chiều trong pipeline (thêm 29/07 — trước đây chạy tay) ──

def test_all_steps_no_brief_drops_brief_only():
    names = [n for n, _ in runpy._all_steps(SimpleNamespace(no_brief=True))]
    assert "brief" not in names and names[-3:] == ["doctor", "mcp-enrich", "assets-mcp"]


def test_parser_accepts_no_brief_and_brief_subcommand():
    assert runpy.build_parser().parse_args(["all", "--no-brief"]).no_brief is True
    assert runpy.build_parser().parse_args(["all"]).no_brief is False
    assert runpy.build_parser().parse_args(["brief"]).subcommand == "brief"
    assert runpy._DISPATCH["brief"] is runpy.cmd_brief


def test_should_push_close_guards(tmp_path):
    from datetime import datetime as dt
    import json as _json
    marker = tmp_path / "brief_push.json"
    # Trước 15:00 (run-on-boot bù sáng hôm sau) → KHÔNG đẩy brief chiều cũ
    ok, why = runpy._should_push_close(dt(2026, 7, 29, 8, 5), marker)
    assert ok is False and "15:05" in why
    # Sau 15:00, chưa đẩy hôm nay → ĐẨY
    ok, _ = runpy._should_push_close(dt(2026, 7, 29, 18, 0), marker)
    assert ok is True
    # Marker ghi hôm nay đã đẩy → KHÔNG đẩy lần 2 (chống gửi trùng)
    marker.write_text(_json.dumps({"close": "2026-07-29"}), encoding="utf-8")
    ok, why = runpy._should_push_close(dt(2026, 7, 29, 19, 0), marker)
    assert ok is False and "trùng" in why
    # Sang ngày khác → marker cũ hết hiệu lực
    ok, _ = runpy._should_push_close(dt(2026, 7, 30, 18, 0), marker)
    assert ok is True


def test_cmd_brief_killswitch_skips_without_calling_telegram(tmp_path, monkeypatch):
    monkeypatch.setenv("VNSTOCK_PIPELINE_BRIEF", "0")
    import vnstock_telegram as _tg
    monkeypatch.setattr(_tg, "push_close_brief",
                        lambda: (_ for _ in ()).throw(
                            AssertionError("kill-switch bật mà vẫn đẩy brief")))
    rc = runpy.cmd_brief(SimpleNamespace(warehouse=str(tmp_path)))
    assert rc == 0


def test_cmd_brief_pushes_and_writes_marker(tmp_path, monkeypatch):
    import json as _json

    import vnstock_telegram as _tg
    monkeypatch.delenv("VNSTOCK_PIPELINE_BRIEF", raising=False)
    monkeypatch.setattr(runpy, "_should_push_close", lambda now, m, **kw: (True, ""))
    monkeypatch.setattr(_tg, "push_close_brief",
                        lambda: {"result": {"message_id": 7}})

    args = SimpleNamespace(warehouse=str(tmp_path))
    assert runpy.cmd_brief(args) == 0
    marker = runpy._brief_push_marker(args)
    assert _json.loads(marker.read_text(encoding="utf-8"))["close"]

    # Telegram lỗi → exit 1 (cảnh báo, không fail cứng) và KHÔNG ghi marker
    marker.unlink()
    monkeypatch.setattr(_tg, "push_close_brief",
                        lambda: (_ for _ in ()).throw(RuntimeError("token sai")))
    assert runpy.cmd_brief(args) == 1
    assert not marker.exists()


# ─── run.py weekend: gộp 3 việc cuối tuần (29/07 — thay 3 task lẻ T7/CN/T2) ──

def test_weekend_steps_order_and_flags():
    steps = runpy._weekend_steps(SimpleNamespace(warehouse="data_warehouse"))
    names = [n for n, _ in steps]
    # models ĐẦU TIÊN (07/08): nhẹ nhất ~10 call thử và là thứ duy nhất phát
    # hiện được "ladder sắp chết" → chạy trước để bước nặng lỗi vẫn kịp cảnh
    # báo. Rồi nhẹ→nặng, fundamentals ~25-30ph để cuối.
    assert names == ["models", "rates-weekly", "vietstock", "fundamentals"]
    cmds = {n: c for n, c in steps}
    # task tuần chạy CẢ chấm điểm bộ đề (GĐ2-3) — 1 tuần/lần nên gánh được
    assert "--eval" in cmds["models"]
    # vietstock phải giữ nguyên cờ của task cũ
    assert "--bulk" in cmds["vietstock"] and "--register" in cmds["vietstock"]
    # fundamentals PHẢI --force (không có = incremental no-op, bug 2026-07-10)
    assert "--force" in cmds["fundamentals"]


def test_cmd_weekend_continues_past_failures_and_reports_worst(monkeypatch):
    ran = []

    def _fake_run(cmd):
        ran.append(cmd)
        return 1 if len(ran) == 2 else 0    # bước thứ 2 lỗi

    monkeypatch.setattr(runpy, "_run", _fake_run)
    rc = runpy.cmd_weekend(SimpleNamespace(warehouse="data_warehouse"))
    assert len(ran) == 4        # lỗi giữa chừng KHÔNG chặn các bước sau
    assert rc == 1              # gom về cảnh báo


def test_weekend_model_watch_failure_does_not_block_the_rest(monkeypatch):
    """Bước models đứng đầu → nếu nó fail cứng mà chặn cả task tuần thì mất
    luôn rates/vietstock/fundamentals. Phải chỉ ghi nhận rồi chạy tiếp."""
    ran = []
    monkeypatch.setattr(runpy, "_run",
                        lambda cmd: (ran.append(cmd), 2 if len(ran) == 1 else 0)[1])
    rc = runpy.cmd_weekend(SimpleNamespace(warehouse="data_warehouse"))
    assert len(ran) == 4
    assert rc == 2


def test_parser_accepts_weekend_subcommand():
    assert runpy.build_parser().parse_args(["weekend"]).subcommand == "weekend"
    assert runpy._DISPATCH["weekend"] is runpy.cmd_weekend


# ─── run.py fundamentals-catchup: chạy bù cơ bản sáng CN (01/12) ──────────────────
# Lượt T7 hay chạy muộn (máy tắt 09:00 ⇒ chạy bù buổi tối) và nguồn ngừng quanh nửa
# đêm (21/11 + 28/11: `VNSTOCK_SOURCE_UNAVAILABLE` từ ~00:00) ⇒ mỗi tuần chỉ phủ ~700 mã.

def test_catchup_command_asks_only_tickers_not_checked_for_a_week():
    cmd = runpy._catchup_cmd(SimpleNamespace(warehouse="data_warehouse"))
    assert cmd[1].endswith("vnstock_fundamental_updater.py")
    assert "--force" in cmd                                # không có = no-op (bug 10/07)
    assert cmd[cmd.index("--min-age-days") + 1] == "7"     # bỏ mã T7 vừa kiểm
    weekend = dict(runpy._weekend_steps(SimpleNamespace(warehouse="data_warehouse")))["fundamentals"]
    for flag in ("--workers", "--delay"):                  # cùng nhịp với bước T7
        assert cmd[cmd.index(flag) + 1] == weekend[weekend.index(flag) + 1]


def test_cmd_catchup_passes_the_updater_exit_code_through(monkeypatch):
    seen = []
    monkeypatch.setattr(runpy, "_weekday", lambda: 6)
    monkeypatch.setattr(runpy, "_run", lambda cmd: (seen.append(cmd), 3)[1])
    assert runpy.cmd_fundamentals_catchup(SimpleNamespace(warehouse="data_warehouse")) == 3
    assert len(seen) == 1


def test_catchup_skips_on_weekdays(monkeypatch, capsys):
    """CN tắt máy, thứ Hai bật ⇒ task CN chạy bù đè lên Daily 18:00 và tranh hạn mức nguồn
    với bước `sync` (review 01/12). Ngày thường thì bỏ qua — chạy tay thì gọi thẳng updater."""
    seen = []
    monkeypatch.setattr(runpy, "_run", lambda cmd: (seen.append(cmd), 0)[1])
    for wd, should_run in ((0, False), (4, False), (5, True), (6, True)):
        seen.clear()
        monkeypatch.setattr(runpy, "_weekday", lambda wd=wd: wd)
        assert runpy.cmd_fundamentals_catchup(SimpleNamespace(warehouse="data_warehouse")) == 0
        assert bool(seen) is should_run, wd
    assert "vnstock_fundamental_updater.py" in capsys.readouterr().out   # lời nhắn chỉ cách chạy tay


def test_parser_accepts_fundamentals_catchup_and_keeps_the_machine_awake():
    assert runpy.build_parser().parse_args(["fundamentals-catchup"]).subcommand == "fundamentals-catchup"
    assert runpy._DISPATCH["fundamentals-catchup"] is runpy.cmd_fundamentals_catchup
    assert "fundamentals-catchup" in runpy._KEEP_AWAKE     # ~2,5 giờ — máy ngủ là đông cứng


def test_parser_accepts_models_subcommand():
    args = runpy.build_parser().parse_args(["models", "--eval"])
    assert args.subcommand == "models" and args.eval is True
    assert runpy._DISPATCH["models"] is runpy.cmd_models


def test_cmd_models_forwards_flags(monkeypatch):
    seen = {}
    import vnstock_model_watch as mw

    def _fake_main(argv):
        seen["argv"] = argv
        return 0

    monkeypatch.setattr(mw, "main", _fake_main)
    rc = runpy.cmd_models(SimpleNamespace(eval=True, json=False))
    assert rc == 0 and seen["argv"] == ["--eval"]


# ─── Điểm [6] 29/07: auditor LLM (free cascade) bật mặc định trong pipeline ──

def test_audit_llm_enabled_default_on(monkeypatch):
    monkeypatch.delenv("VNSTOCK_AUDIT_LLM", raising=False)
    assert runpy._audit_llm_enabled(SimpleNamespace()) is True


def test_audit_llm_enabled_flag_and_env_killswitch(monkeypatch):
    monkeypatch.delenv("VNSTOCK_AUDIT_LLM", raising=False)
    assert runpy._audit_llm_enabled(SimpleNamespace(no_llm_audit=True)) is False
    for off in ("0", "false", "off"):
        monkeypatch.setenv("VNSTOCK_AUDIT_LLM", off)
        assert runpy._audit_llm_enabled(SimpleNamespace()) is False
    monkeypatch.setenv("VNSTOCK_AUDIT_LLM", "1")
    assert runpy._audit_llm_enabled(SimpleNamespace()) is True


def test_cmd_all_wires_llm_audit():
    """Mirror nếp inspect-source: cmd_all phải hỏi _audit_llm_enabled và bật
    args.llm cho bước audit trong chuỗi — thiếu là bước audit theo lịch lại
    câm LLM như trước 29/07."""
    import inspect
    src = inspect.getsource(runpy.cmd_all)
    assert "_audit_llm_enabled" in src
    assert "args.llm = True" in src


def test_audit_llm_context_carries_schema_notes():
    """Verify thật 29/07: Cerebras rồi Gemini đều disapprove toàn báo động
    giả vì thiếu chú giải schema (so reconciler với anomaly, tưởng 1 ngày,
    tưởng warn≈missing_in_api là double-count). Chú giải là guard
    deterministic — mất dòng nào là auditor lại kêu oan đêm đó."""
    ctx = runpy._audit_llm_context(6)
    assert "Daily audit for" in ctx
    assert "6 trading" in ctx                      # cửa sổ NHIỀU ngày, không phải 1
    assert "INDEPENDENT" in ctx                    # reconciler ≠ anomaly
    assert "missing_in_rolled" in ctx and "EXCLUDED" in ctx
    assert "missing_in_api" in ctx and "by design" in ctx
    assert "never add up" in ctx


def test_cmd_audit_wires_schema_notes():
    import inspect
    src = inspect.getsource(runpy.cmd_audit)
    assert "_audit_llm_context(len(recon.dates_checked))" in src


def test_parser_accepts_free_auditor_and_no_llm_audit():
    assert runpy.build_parser().parse_args(
        ["all", "--no-llm-audit"]).no_llm_audit is True
    assert runpy.build_parser().parse_args(["all"]).no_llm_audit is False
    assert runpy.build_parser().parse_args(
        ["audit", "--llm", "--auditor", "free"]).auditor == "free"
    assert runpy.build_parser().parse_args(
        ["all", "--auditor", "free"]).auditor == "free"


def test_close_session_date_mapping():
    from datetime import datetime as dt
    f = runpy._close_session_date
    assert f(dt(2026, 8, 14, 18, 0)).isoformat() == "2026-08-14"   # T6 → chính nó
    assert f(dt(2026, 8, 15, 9, 0)).isoformat() == "2026-08-14"    # T7 → T6
    assert f(dt(2026, 8, 16, 22, 0)).isoformat() == "2026-08-14"   # CN → T6
    assert f(dt(2026, 8, 17, 16, 0)).isoformat() == "2026-08-17"   # T2 → chính nó


def test_should_push_close_weekend_rules(tmp_path):
    """User chốt 15/08: T7/CN gửi GIỜ NÀO CŨNG ĐƯỢC (không có phiên mới),
    nhưng bất biến là MỘT brief cho mỗi PHIÊN — marker theo NGÀY PHIÊN chứ
    không phải ngày gửi. Luật cũ chặn <15:00 mọi ngày → brief chiều thứ 6
    MẤT VĨNH VIỄN mỗi khi máy tắt tối thứ 6 (chạy bù T7 sáng bị chặn, sang
    T2 đã thành phiên khác) — đúng ca user vấp 15/08."""
    from datetime import datetime as dt
    import json as _json
    marker = tmp_path / "brief_push.json"
    # T7 9h sáng (2026-08-15): ĐẨY — ca chạy bù cuối tuần
    ok, _ = runpy._should_push_close(dt(2026, 8, 15, 9, 0), marker)
    assert ok is True
    # Máy bật tối T6 đã gửi (marker = ngày phiên T6) → T7 chạy bù phải IM
    marker.write_text(_json.dumps({"close": "2026-08-14"}), encoding="utf-8")
    ok, why = runpy._should_push_close(dt(2026, 8, 15, 20, 0), marker)
    assert ok is False and "trùng" in why
    # CN chạy nữa → vẫn IM (cùng phiên thứ 6)
    ok, _ = runpy._should_push_close(dt(2026, 8, 16, 10, 0), marker)
    assert ok is False
    # Sang T2 sau 15:00 → phiên MỚI → đẩy bình thường
    ok, _ = runpy._should_push_close(dt(2026, 8, 17, 18, 0), marker)
    assert ok is True
    # T2 TRƯỚC 15:00 vẫn bị chặn như cũ (ngày làm việc, phiên chưa đóng)
    ok, why = runpy._should_push_close(dt(2026, 8, 17, 8, 0), marker)
    assert ok is False and "15:05" in why


def test_should_push_close_same_night_run_past_midnight(tmp_path):
    """Đêm 28/09: pipeline khởi động 21:15, sync 121′ (VCI ốm → KBS 1.027 mã)
    → bước brief lúc 00:13 T3 29/09. Cửa cũ thấy "ngày làm việc, trước 15:00"
    và chặn như chạy bù sáng → `brief 0s`, Telegram mất brief T2. Lượt KHỞI
    ĐỘNG trong ngày phiên thì tràn nửa đêm vẫn đẩy; phiên = 28/09 (marker ghi
    phiên, không ghi ngày gửi); chạy bù sáng và lệnh tay vẫn chặn (15/08)."""
    from datetime import datetime as dt
    import json as _json
    marker = tmp_path / "brief_push.json"
    now, started = dt(2026, 9, 29, 0, 13), dt(2026, 9, 28, 21, 15)
    assert runpy._close_session_date(now).isoformat() == "2026-09-28"
    ok, _ = runpy._should_push_close(now, marker, started=started)
    assert ok is True
    # marker phiên 28/09 → cùng lượt gọi lại thì im (chống trùng)
    marker.write_text(_json.dumps({"close": "2026-09-28"}), encoding="utf-8")
    ok, why = runpy._should_push_close(now, marker, started=started)
    assert ok is False and "trùng" in why
    # tối 29/09 (sau 15:05) là phiên MỚI → marker 28/09 không chặn
    ok, _ = runpy._should_push_close(dt(2026, 9, 29, 20, 49), marker,
                                     started=dt(2026, 9, 29, 19, 7))
    assert ok is True
    # chạy bù sáng hôm sau (khởi động 08:20 T3) → vẫn chặn như user chốt 15/08
    ok, why = runpy._should_push_close(dt(2026, 9, 29, 8, 25), tmp_path / "a.json",
                                       started=dt(2026, 9, 29, 8, 20))
    assert ok is False and "15:05" in why
    # lệnh tay `run.py brief` lúc 00:13, không biết giờ khởi động → chặn như cũ
    ok, _ = runpy._should_push_close(now, tmp_path / "b.json")
    assert ok is False


def test_close_session_date_is_the_covered_session():
    """Trước 15:05 ngày làm việc là PHIÊN TRƯỚC (cùng luật `--skip-if-done`)."""
    from datetime import datetime as dt
    f = runpy._close_session_date
    assert f(dt(2026, 9, 29, 0, 13)).isoformat() == "2026-09-28"    # tràn nửa đêm
    assert f(dt(2026, 9, 29, 8, 20)).isoformat() == "2026-09-28"    # bù sáng
    assert f(dt(2026, 9, 29, 15, 10)).isoformat() == "2026-09-29"   # sau đóng cửa
    assert f(dt(2026, 9, 28, 0, 30)).isoformat() == "2026-09-25"    # T2 rạng sáng → T6
    import vnstock_rollup as rl
    assert runpy._CLOSE_CUTOFF == rl._SESSION_CLOSE_CUTOFF            # một mốc, hai nơi


def test_cmd_brief_passes_pipeline_start_to_the_gate(tmp_path, monkeypatch):
    """cmd_all gắn `args.pipeline_started`; cmd_brief phải chuyển nó vào cửa —
    quên chuyển thì lượt tràn nửa đêm lại bị chặn y như cũ."""
    from datetime import datetime as dt
    seen = {}

    def _gate(now, m, started=None):
        seen["started"] = started
        return False, "dừng ở cửa"
    monkeypatch.setattr(runpy, "_should_push_close", _gate)
    args = type("A", (), {})()
    args.warehouse = str(tmp_path)
    args.pipeline_started = dt(2026, 9, 28, 21, 15)
    assert runpy.cmd_brief(args) == 0
    assert seen["started"] == dt(2026, 9, 28, 21, 15)


def test_cmd_brief_marker_records_session_date(tmp_path, monkeypatch):
    """Marker phải mang NGÀY PHIÊN (T7/CN gửi thì ghi ngày thứ 6) — nếu ghi
    ngày gửi, chạy T7 xong CN sẽ bắn trùng brief của cùng phiên."""
    import json as _json
    from datetime import datetime as dt

    import vnstock_telegram as _tg
    monkeypatch.delenv("VNSTOCK_PIPELINE_BRIEF", raising=False)
    monkeypatch.setattr(runpy, "_should_push_close", lambda now, m, **kw: (True, ""))
    monkeypatch.setattr(_tg, "push_close_brief",
                        lambda: {"result": {"message_id": 9}})
    args = SimpleNamespace(warehouse=str(tmp_path))
    assert runpy.cmd_brief(args) == 0
    payload = _json.loads(
        runpy._brief_push_marker(args).read_text(encoding="utf-8"))["close"]
    assert payload == runpy._close_session_date(dt.now()).isoformat()


def test_cmd_telegram_close_writes_session_marker(tmp_path, monkeypatch):
    """Lệnh tay `telegram close` phải ghi marker PHIÊN — không thì gửi tay
    xong chạy `all` là Telegram nhận brief TRÙNG cùng phiên (ca thật 15/08:
    user test tay message_id=212 rồi định chạy all ngay sau đó).

    Từ 19/08 cửa gửi này đi qua `_should_push_close` nên test phải nói rõ ý
    định bằng `--force` (chạy trong giờ CI thì cửa gác giờ chặn) — điều PHẢI
    giữ ở đây là: hễ ĐÃ GỬI thì marker được đóng dấu."""
    import json as _json
    from datetime import datetime as dt

    import vnstock_telegram as _tg
    monkeypatch.setattr(_tg, "push_close_brief",
                        lambda: {"result": {"message_id": 5}})
    args = SimpleNamespace(warehouse=str(tmp_path), action="close", force=True)
    assert runpy.cmd_telegram(args) == 0
    payload = _json.loads(
        runpy._brief_push_marker(args).read_text(encoding="utf-8"))["close"]
    assert payload == runpy._close_session_date(dt.now()).isoformat()


# ── `telegram close` phải đi qua đúng cửa gác của bước brief (vá 19/08) ─────
#
# Vết: cửa gửi tay GHI marker nhưng KHÔNG ĐỌC nó và không có cửa gác giờ. Hai
# cách hỏng âm thầm: gõ hai lần → hai brief cùng phiên; gõ trước 15:00 ngày làm
# việc → marker bị đóng dấu, làm CÂM brief của task 18:00 cùng phiên.

class TestTelegramCloseRespectsTheSameGates:

    def _args(self, tmp_path, force=False):
        import argparse
        return argparse.Namespace(action="close", warehouse=str(tmp_path),
                                  force=force)

    def _fake_tg(self, sent):
        import types
        m = types.SimpleNamespace()
        m.push_close_brief = lambda: sent.append(1) or {"result": {"message_id": 9}}
        return m

    def _after_close_bell(self, monkeypatch):
        """Đông cứng giờ vào 16:00 một ngày làm việc — nếu không, cửa gác GIỜ
        chặn trước và test hoá ra xanh vì lý do khác với thứ nó định kiểm."""
        import run as runpy

        class _Clock:
            @staticmethod
            def now():
                return _dt(2026, 8, 18, 16, 0, 0)      # thứ Ba, sau 15:00

        monkeypatch.setattr(runpy, "_datetime", _Clock)
        return _dt(2026, 8, 18, 16, 0, 0)

    def test_marker_of_the_same_session_blocks_a_second_send(
            self, tmp_path, monkeypatch):
        import json
        import run as runpy
        now = self._after_close_bell(monkeypatch)
        meta = tmp_path / "_meta"
        meta.mkdir(parents=True)
        sess = runpy._close_session_date(now).isoformat()
        (meta / "brief_push.json").write_text(json.dumps({"close": sess}),
                                              encoding="utf-8")
        sent: list = []
        monkeypatch.setitem(sys.modules, "vnstock_telegram", self._fake_tg(sent))
        rc = runpy.cmd_telegram(self._args(tmp_path))
        assert rc == 0 and sent == [], "gửi trùng brief cho cùng một phiên"

    def test_sends_normally_after_the_bell_when_no_marker(
            self, tmp_path, monkeypatch):
        """Cửa gác phải HẸP: sau 15:00 mà chưa có marker thì vẫn gửi bình
        thường, không cần --force."""
        import run as runpy
        self._after_close_bell(monkeypatch)
        (tmp_path / "_meta").mkdir(parents=True)
        sent: list = []
        monkeypatch.setitem(sys.modules, "vnstock_telegram", self._fake_tg(sent))
        assert runpy.cmd_telegram(self._args(tmp_path)) == 0
        assert sent == [1]

    def test_before_the_bell_it_refuses_and_leaves_no_marker(
            self, tmp_path, monkeypatch):
        """Ca hỏng nguy hiểm nhất: gõ trước 15:00 thì marker KHÔNG được đóng
        dấu — đóng dấu là làm CÂM brief của task 18:00 cùng phiên."""
        import run as runpy

        class _Clock:
            @staticmethod
            def now():
                return _dt(2026, 8, 18, 9, 30, 0)      # thứ Ba, trước 15:00

        monkeypatch.setattr(runpy, "_datetime", _Clock)
        (tmp_path / "_meta").mkdir(parents=True)
        sent: list = []
        monkeypatch.setitem(sys.modules, "vnstock_telegram", self._fake_tg(sent))
        assert runpy.cmd_telegram(self._args(tmp_path)) == 0
        assert sent == []
        assert not (tmp_path / "_meta" / "brief_push.json").exists()

    def test_force_overrides_the_gate(self, tmp_path, monkeypatch):
        import json
        import run as runpy
        meta = tmp_path / "_meta"
        meta.mkdir(parents=True)
        sess = runpy._close_session_date(_dt.now()).isoformat()
        (meta / "brief_push.json").write_text(json.dumps({"close": sess}),
                                              encoding="utf-8")
        sent: list = []
        monkeypatch.setitem(sys.modules, "vnstock_telegram", self._fake_tg(sent))
        rc = runpy.cmd_telegram(self._args(tmp_path, force=True))
        assert rc == 0 and sent == [1], "--force phải vượt được cửa gác"

    def test_force_flag_exists_on_the_parser(self):
        import run as runpy
        ns = runpy.build_parser().parse_args(["telegram", "close", "--force"])
        assert ns.force is True
        ns2 = runpy.build_parser().parse_args(["telegram", "close"])
        assert ns2.force is False


# ── 16/09: đường chạy bù — T7/CN sync --force; cờ tắt brief ghi vào marker chung ──
class _Clock:
    fixed = _dt(2026, 9, 19, 10, 0, 0)           # thứ 7

    @classmethod
    def now(cls):
        return cls.fixed


def _sync_cmds(monkeypatch, tmp_path, when):
    cmds = []
    monkeypatch.setattr(runpy, "_run", lambda cmd: cmds.append(list(cmd)) or 0)
    monkeypatch.setattr(runpy, "_print_sync_breakdown", lambda _sub: None)
    _Clock.fixed = when
    monkeypatch.setattr(runpy, "_datetime", _Clock)
    rc = runpy.cmd_sync(SimpleNamespace(warehouse=str(tmp_path), no_fix_units=True,
                                        no_auto_heal=True))
    assert rc == 0
    return cmds


def test_cmd_sync_forces_the_updater_on_weekends_only(tmp_path, monkeypatch):
    """Chạy bù T7 (máy tắt tối T6): updater tự bỏ qua cuối tuần nếu thiếu
    --force ⇒ brief T6 từng đẩy trên bar T5. Thị trường đóng nên fetch an toàn."""
    sat = _sync_cmds(monkeypatch, tmp_path, _dt(2026, 9, 19, 10, 0))
    assert sat[0][1:] == ["vnstock_updater.py", "--skip-if-done", "--force"]
    assert sat[1][1:] == ["vnstock_rollup.py", "--skip-if-done"]
    tue = _sync_cmds(monkeypatch, tmp_path, _dt(2026, 9, 15, 18, 0))
    assert tue[0][1:] == ["vnstock_updater.py", "--skip-if-done"]


def test_cmd_brief_kill_switch_writes_skipped_without_touching_close(tmp_path, monkeypatch):
    """.env không đồng bộ giữa hai máy — máy nào tắt brief phải ghi vào marker
    DÙNG CHUNG, không thì badge doctor ở máy kia réo "brief chưa" mỗi đêm.
    KHÔNG đụng "close" để cửa gửi tay vẫn mở."""
    import json as _json
    import vnstock_telegram as _tg
    monkeypatch.setenv("VNSTOCK_PIPELINE_BRIEF", "0")
    monkeypatch.setattr(_tg, "push_close_brief",
                        lambda: (_ for _ in ()).throw(AssertionError("không được đẩy")))
    _Clock.fixed = _dt(2026, 9, 15, 19, 20)              # thứ 3
    monkeypatch.setattr(runpy, "_datetime", _Clock)
    args = SimpleNamespace(warehouse=str(tmp_path))
    marker = runpy._brief_push_marker(args)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(_json.dumps({"close": "2026-09-14"}), encoding="utf-8")
    assert runpy.cmd_brief(args) == 0
    saved = _json.loads(marker.read_text(encoding="utf-8"))
    assert saved["close"] == "2026-09-14"
    assert saved["skipped"]["session"] == "2026-09-15"
    assert saved["skipped"]["reason"] == "VNSTOCK_PIPELINE_BRIEF=0"
    assert saved["skipped"]["machine"] and saved["skipped"]["at"].startswith("2026-09-15T19:20")
    # marker chưa có / rác ⇒ vẫn ghi được, không nổ
    marker.write_text("{rác", encoding="utf-8")
    assert runpy.cmd_brief(args) == 0
    assert "skipped" in _json.loads(marker.read_text(encoding="utf-8"))
    # "no" cũng là tắt (khớp doctor._OFF_VALUES)
    monkeypatch.setenv("VNSTOCK_PIPELINE_BRIEF", "no")
    assert runpy.cmd_brief(args) == 0


# ─── Engine brief chiều (30/09): ladder | claude, --export-pack, --from-file ──

def _claude_engine_stubs(monkeypatch, cli_result, tmp_path) -> dict:
    """Dựng đường claude hoàn toàn hermetic; trả dict ghi nhận gì đã gửi."""
    import vnstock_brief_pack as bp
    import vnstock_telegram as _tg
    seen: dict = {}
    monkeypatch.delenv("VNSTOCK_PIPELINE_BRIEF", raising=False)
    monkeypatch.setattr(runpy, "_should_push_close", lambda now, m, **kw: (True, ""))
    monkeypatch.setattr(bp, "build_pack", lambda bt="afternoon": {
        "version": bp.PACK_VERSION, "brief_type": bt, "session": "2026-09-30",
        "prompt": "PROMPT", "ctx": {"date": "2026-09-30"}})
    monkeypatch.setattr(bp, "write_pack",
                        lambda pack, path: seen.setdefault("pack_path", path))
    monkeypatch.setattr(bp, "run_claude_cli",
                        lambda prompt, **kw: seen.setdefault("prompt", prompt) and cli_result)
    monkeypatch.setattr(bp, "finalize_brief",
                        lambda text, pack, **kw: {"text": text + "|G", "warnings": ["w"],
                                                  "brief_id": 1, "auto_score": 0.5})

    def _push(ai_block=None, engine=None, claude_error=None):
        seen["ai_block"], seen["engine"], seen["claude_error"] = ai_block, engine, claude_error
        return {"result": {"message_id": 5}}
    monkeypatch.setattr(_tg, "push_close_brief", _push)
    return seen


def test_cmd_brief_engine_claude_sends_claude_text_and_marks_engine(tmp_path, monkeypatch):
    import json as _json
    monkeypatch.setenv("VNSTOCK_BRIEF_ENGINE", "claude")
    seen = _claude_engine_stubs(monkeypatch, ("BODY", None, {"model": "claude-opus-5-5",
                                                             "elapsed_s": 40}), tmp_path)
    args = SimpleNamespace(warehouse=str(tmp_path))
    assert runpy.cmd_brief(args) == 0
    assert seen["prompt"] == "PROMPT"
    assert seen["ai_block"] == "BODY|G" and "Claude Code" in seen["engine"]
    assert str(seen["pack_path"]).endswith("brief_pack.json")   # gói luôn ra kho để soi
    marker = _json.loads(runpy._brief_push_marker(args).read_text(encoding="utf-8"))
    assert marker["close"] and marker["engine"] == "claude"


def test_cmd_brief_engine_claude_falls_back_to_ladder_when_cli_fails(tmp_path, monkeypatch, capsys):
    import json as _json
    monkeypatch.setenv("VNSTOCK_BRIEF_ENGINE", "claude")
    seen = _claude_engine_stubs(monkeypatch, ("", "claude CLI quá 900s — bỏ", {"elapsed_s": 900}),
                                tmp_path)
    args = SimpleNamespace(warehouse=str(tmp_path))
    assert runpy.cmd_brief(args) == 0
    assert seen["ai_block"] is None and seen["engine"] is None      # ladder như cũ
    marker = _json.loads(runpy._brief_push_marker(args).read_text(encoding="utf-8"))
    assert marker["engine"] == "ladder"
    out = capsys.readouterr().out
    assert "[brief] ⏱ claude-cli:" in out and "❌" in out and "rơi về ladder" in out


def test_cmd_brief_engine_claude_falls_back_when_guards_empty_the_text(tmp_path, monkeypatch):
    import vnstock_brief_pack as bp
    monkeypatch.setenv("VNSTOCK_BRIEF_ENGINE", "claude")
    seen = _claude_engine_stubs(monkeypatch, ("BODY", None, {"model": "m", "elapsed_s": 1}), tmp_path)
    monkeypatch.setattr(bp, "finalize_brief",
                        lambda text, pack, **kw: {"text": "", "warnings": [], "brief_id": None,
                                                  "auto_score": 0.0})
    assert runpy.cmd_brief(SimpleNamespace(warehouse=str(tmp_path))) == 0
    assert seen["ai_block"] is None


def test_cmd_brief_default_engine_is_ladder_and_flag_overrides_env(tmp_path, monkeypatch):
    import json as _json
    monkeypatch.delenv("VNSTOCK_BRIEF_ENGINE", raising=False)
    seen = _claude_engine_stubs(monkeypatch, ("BODY", None, {}), tmp_path)
    args = SimpleNamespace(warehouse=str(tmp_path))
    assert runpy.cmd_brief(args) == 0
    assert seen["ai_block"] is None and "prompt" not in seen        # không gọi CLI
    marker = _json.loads(runpy._brief_push_marker(args).read_text(encoding="utf-8"))
    assert marker["engine"] == "ladder"

    monkeypatch.setenv("VNSTOCK_BRIEF_ENGINE", "ladder")
    seen2 = _claude_engine_stubs(monkeypatch, ("BODY", None, {"model": "m"}), tmp_path)
    assert runpy.cmd_brief(SimpleNamespace(warehouse=str(tmp_path), engine="claude")) == 0
    assert seen2["ai_block"] == "BODY|G"


def test_cmd_brief_export_pack_writes_pack_only(tmp_path, monkeypatch):
    import vnstock_brief_pack as bp
    import vnstock_telegram as _tg
    monkeypatch.delenv("VNSTOCK_PIPELINE_BRIEF", raising=False)
    # cửa gác chặn mà --export-pack vẫn chạy: xuất gói không phải gửi brief
    monkeypatch.setattr(runpy, "_should_push_close", lambda now, m, **kw: (False, "chặn"))
    monkeypatch.setattr(bp, "build_pack", lambda bt="afternoon": {
        "version": bp.PACK_VERSION, "brief_type": bt, "session": "2026-09-30", "prompt": "P", "ctx": {}})
    monkeypatch.setattr(_tg, "push_close_brief",
                        lambda **kw: (_ for _ in ()).throw(AssertionError("--export-pack mà gửi")))
    args = SimpleNamespace(warehouse=str(tmp_path), export_pack=True)
    assert runpy.cmd_brief(args) == 0
    assert bp.pack_path(tmp_path).exists()
    assert not runpy._brief_push_marker(args).exists()


def test_cmd_brief_from_file_ingests_and_requires_same_session_pack(tmp_path, monkeypatch):
    import json as _json

    import vnstock_brief_pack as bp
    import vnstock_telegram as _tg
    monkeypatch.delenv("VNSTOCK_PIPELINE_BRIEF", raising=False)
    monkeypatch.setattr(runpy, "_should_push_close", lambda now, m, **kw: (True, ""))
    sess = runpy._close_session_date(runpy._datetime.now()).isoformat()
    bp.write_pack({"version": bp.PACK_VERSION, "brief_type": "afternoon", "session": sess,
                   "prompt": "P", "ctx": {"date": sess}}, bp.pack_path(tmp_path))
    md = tmp_path / "brief_claude.md"
    md.write_text("## Tổng quan\nBODY", encoding="utf-8")
    seen: dict = {}
    monkeypatch.setattr(bp, "finalize_brief",
                        lambda text, pack, **kw: seen.update(text=text, kw=kw) or
                        {"text": "BODY|G", "warnings": [], "brief_id": 1, "auto_score": 0.1})
    monkeypatch.setattr(_tg, "push_close_brief",
                        lambda ai_block=None, engine=None:
                        seen.update(ai_block=ai_block) or {"result": {"message_id": 3}})
    args = SimpleNamespace(warehouse=str(tmp_path), from_file=str(md))
    assert runpy.cmd_brief(args) == 0
    assert seen["text"].startswith("## Tổng quan") and seen["ai_block"] == "BODY|G"
    assert seen["kw"]["agent_name"].endswith("(file)")
    marker = _json.loads(runpy._brief_push_marker(args).read_text(encoding="utf-8"))
    assert marker["engine"] == "claude-file"

    # gói phiên KHÁC → lỗi rõ, không gửi, không marker (trừ --force)
    runpy._brief_push_marker(args).unlink()
    bp.write_pack({"version": bp.PACK_VERSION, "brief_type": "afternoon", "session": "2020-01-02",
                   "prompt": "P", "ctx": {}}, bp.pack_path(tmp_path))
    seen.clear()
    assert runpy.cmd_brief(args) == 1
    assert "ai_block" not in seen and not runpy._brief_push_marker(args).exists()
    assert runpy.cmd_brief(SimpleNamespace(warehouse=str(tmp_path), from_file=str(md),
                                           force=True)) == 0
    assert seen["ai_block"] == "BODY|G"


def test_parser_accepts_brief_engine_flags():
    p = runpy.build_parser()
    a = p.parse_args(["brief", "--engine", "claude", "--export-pack",
                      "--from-file", "x.md", "--force"])
    assert (a.engine, a.export_pack, a.from_file, a.force) == ("claude", True, "x.md", True)
    a = p.parse_args(["brief"])
    assert a.engine is None and not a.export_pack and a.from_file is None


def test_cmd_telegram_close_goes_through_engine_dispatch(tmp_path, monkeypatch):
    import json as _json
    monkeypatch.setattr(runpy, "_should_push_close", lambda now, m, **kw: (True, ""))
    monkeypatch.setattr(runpy, "_send_close_brief",
                        lambda args: ({"result": {"message_id": 1}}, "claude"))
    args = SimpleNamespace(warehouse=str(tmp_path), action="close", force=False)
    assert runpy.cmd_telegram(args) == 0
    marker = _json.loads(runpy._brief_push_marker(args).read_text(encoding="utf-8"))
    assert marker["engine"] == "claude"


# ─── Cứng hoá đường claude (thẩm định 30/09): marker đầy đủ, raw/final, --engine ──

def _pin_engine_env(monkeypatch):
    import vnstock_claude_cli as vcc
    monkeypatch.setattr(vcc, "_ENV_LOADED", True)          # .env thật không lật test
    for k in ("VNSTOCK_LLM_ENGINE", "VNSTOCK_BRIEF_ENGINE"):
        monkeypatch.delenv(k, raising=False)


def test_claude_path_writes_raw_final_and_full_marker(tmp_path, monkeypatch):
    import json as _json

    import vnstock_brief_pack as bp
    _pin_engine_env(monkeypatch)
    monkeypatch.setenv("VNSTOCK_BRIEF_ENGINE", "claude")
    seen = _claude_engine_stubs(monkeypatch, ("BODY", None, {"model": "claude-sonnet-5-5",
                                                             "elapsed_s": 40, "fallback": True}),
                                tmp_path)
    monkeypatch.setattr(bp, "finalize_brief",
                        lambda text, pack, **kw: {"text": text + "|G", "warnings": [],
                                                  "brief_id": 9, "auto_score": 0.5,
                                                  "guard_delta": 2})
    args = SimpleNamespace(warehouse=str(tmp_path))
    assert runpy.cmd_brief(args) == 0
    assert bp.raw_path(tmp_path).read_text(encoding="utf-8") == "BODY"
    assert bp.brief_out_path(tmp_path).read_text(encoding="utf-8") == "BODY|G"
    assert seen["engine"] == "Claude Code · sonnet-5-5"    # nhãn theo model THẬT
    marker = _json.loads(runpy._brief_push_marker(args).read_text(encoding="utf-8"))
    assert marker["engine"] == "claude" and marker["agent"] == "Claude Code · sonnet-5-5"
    assert marker["machine"] and "claude_error" not in marker


def test_ladder_fallback_marker_carries_reason_and_ladder_agent(tmp_path, monkeypatch):
    import json as _json

    import vnstock_telegram as _tg
    _pin_engine_env(monkeypatch)
    monkeypatch.setenv("VNSTOCK_BRIEF_ENGINE", "claude")
    _claude_engine_stubs(monkeypatch, ("", "claude CLI quá 600s — bỏ", {"elapsed_s": 600}),
                         tmp_path)

    def _push(ai_block=None, engine=None, claude_error=None):
        assert claude_error == "claude CLI quá 600s — bỏ"
        _tg.LAST_BRIEF_AGENT = "Gemini 3.5 Flash (fallback: gemini-3.5-flash-lite)"
        return {"result": {"message_id": 5}}
    monkeypatch.setattr(_tg, "push_close_brief", _push)
    args = SimpleNamespace(warehouse=str(tmp_path))
    assert runpy.cmd_brief(args) == 0
    marker = _json.loads(runpy._brief_push_marker(args).read_text(encoding="utf-8"))
    assert marker["engine"] == "ladder"
    assert marker["claude_error"] == "claude CLI quá 600s — bỏ"
    assert marker["agent"] == "Gemini 3.5 Flash (fallback: gemini-3.5-flash-lite)"


def test_parser_telegram_accepts_engine_flag():
    p = runpy.build_parser()
    a = p.parse_args(["telegram", "close", "--engine", "claude", "--force"])
    assert a.engine == "claude" and a.force
    assert p.parse_args(["telegram", "close"]).engine is None


def test_cmd_telegram_close_engine_flag_reaches_dispatch(tmp_path, monkeypatch):
    import vnstock_brief_pack as bp
    import vnstock_telegram as _tg
    _pin_engine_env(monkeypatch)                            # env nói ladder …
    seen = _claude_engine_stubs(monkeypatch, ("BODY", None, {"model": "claude-opus-5-5"}),
                                tmp_path)
    monkeypatch.setattr(runpy, "_should_push_close", lambda now, m, **kw: (True, ""))
    args = SimpleNamespace(warehouse=str(tmp_path), action="close", force=False,
                           engine="claude")                  # … cờ --engine đè
    assert runpy.cmd_telegram(args) == 0
    assert seen["ai_block"] == "BODY|G"


def test_cmd_brief_from_file_force_overrides_the_marker_gate(tmp_path, monkeypatch):
    """Đường B thay bản ladder TỐI NAY: marker đã ghi phiên này ⇒ không --force
    thì bỏ qua (rc 0, không gửi); --force thì gửi và marker ghi lại engine."""
    import json as _json

    import vnstock_brief_pack as bp
    import vnstock_telegram as _tg
    _pin_engine_env(monkeypatch)
    monkeypatch.delenv("VNSTOCK_PIPELINE_BRIEF", raising=False)
    sess = runpy._close_session_date(runpy._datetime.now()).isoformat()
    marker = runpy._brief_push_marker(SimpleNamespace(warehouse=str(tmp_path)))
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(_json.dumps({"close": sess, "engine": "ladder"}), encoding="utf-8")
    bp.write_pack({"version": bp.PACK_VERSION, "brief_type": "afternoon", "session": sess,
                   "prompt": "P", "ctx": {"date": sess}}, bp.pack_path(tmp_path))
    md = tmp_path / "brief_claude.md"
    md.write_text("BODY", encoding="utf-8")
    monkeypatch.setattr(bp, "finalize_brief",
                        lambda text, pack, **kw: {"text": text, "warnings": [], "brief_id": 1,
                                                  "auto_score": 0.1})
    sent: list = []
    monkeypatch.setattr(_tg, "push_close_brief",
                        lambda ai_block=None, engine=None: sent.append(ai_block) or
                        {"result": {"message_id": 3}})
    # cửa gác giờ cũng vượt được — ép giờ về sau 15:05 ngày làm việc để chỉ marker chặn
    monkeypatch.setattr(runpy, "_should_push_close",
                        lambda now, m, **kw: (False, f"đã đẩy brief chiều cho phiên {sess} rồi (marker)"))
    args = SimpleNamespace(warehouse=str(tmp_path), from_file=str(md))
    assert runpy.cmd_brief(args) == 0 and sent == []               # không --force: im
    args = SimpleNamespace(warehouse=str(tmp_path), from_file=str(md), force=True)
    assert runpy.cmd_brief(args) == 0 and sent == ["BODY"]         # --force: gửi
    assert _json.loads(marker.read_text(encoding="utf-8"))["engine"] == "claude-file"


def test_mcp_enrich_step_after_brief_never_hard_fails(monkeypatch):
    seen: list = []
    monkeypatch.setattr(runpy, "_run", lambda cmd: seen.append(cmd) or 2)
    assert runpy.cmd_mcp_enrich(SimpleNamespace()) == 1
    assert runpy.cmd_mcp_enrich(SimpleNamespace(show=True, tickers=["SHB"])) == 1
    assert "--show" in seen[-1] and seen[-1][-2:] == ["--tickers", "SHB"]
    names = [n for n, _ in runpy._all_steps(SimpleNamespace(no_brief=True))]
    assert names[-2:] == ["mcp-enrich", "assets-mcp"]
    args = runpy.build_parser().parse_args(["mcp-enrich", "--dry-run", "--tickers", "SHB", "GMD"])
    assert args.dry_run and args.tickers == ["SHB", "GMD"]
    assert runpy._DISPATCH["mcp-enrich"] is runpy.cmd_mcp_enrich


# ─── Marker "pipeline đang chạy": chống chạy trùng giữa hai máy dùng chung kho ─

import json as _json  # noqa: E402
import os as _os  # noqa: E402
from datetime import timedelta as _td  # noqa: E402

import pytest  # noqa: E402

import vnstock_pipeline_marker as pm  # noqa: E402

_NOW = _dt(2026, 10, 16, 19, 30)
_FRESH = {"machine": "PICHU", "pid": 1, "started_at": "2026-10-16T18:00:05",
          "command": "--warehouse data_warehouse all"}


def _marker(wh):
    return wh / "_meta" / "pipeline_running.json"


def test_fresh_marker_says_which_machine_since_when_and_what():
    assert pm.is_pipeline_running(_FRESH, _NOW) == (
        True, "Pipeline đang chạy trên máy PICHU từ 18:00 "
              "(lệnh --warehouse data_warehouse all)")


def test_marker_older_than_the_ceiling_is_orphaned_and_does_not_block():
    """Cửa sổ bị đóng / máy tắt giữa chừng ⇒ finally không chạy, marker mồ côi."""
    edge = _NOW - _td(hours=pm.STALE_AFTER_HOURS)
    assert pm.is_pipeline_running({**_FRESH, "started_at": edge.isoformat()}, _NOW)[0]
    late = (edge - _td(minutes=1)).isoformat()
    running, why = pm.is_pipeline_running({**_FRESH, "started_at": late}, _NOW)
    assert running is False and "mồ côi" in why


def test_marker_missing_fields():
    assert pm.is_pipeline_running({"machine": "PICHU"}, _NOW)[0] is False
    assert pm.is_pipeline_running({**_FRESH, "started_at": "hôm qua"}, _NOW)[0] is False
    assert pm.is_pipeline_running(None, _NOW)[0] is False
    assert pm.is_pipeline_running({"started_at": "2026-10-16T18:00:00"}, _NOW) == (
        True, "Pipeline đang chạy trên máy ? từ 18:00 (lệnh ?)")


@pytest.mark.parametrize("raw", ["{hỏng", "[1, 2]", ""])
def test_corrupt_marker_file_does_not_block(tmp_path, raw):
    p = tmp_path / "pipeline_running.json"
    p.write_text(raw, encoding="utf-8")
    assert pm.is_pipeline_running(pm.read_marker(p), _NOW)[0] is False
    assert pm.read_marker(tmp_path / "không-có.json") is None


def test_main_holds_marker_during_all_and_clears_it_even_on_crash(tmp_path, monkeypatch):
    monkeypatch.delenv(pm.ENV_SWITCH, raising=False)
    monkeypatch.setenv("COMPUTERNAME", "CFA-BINHLD-LT")
    seen = []

    def boom(args):
        seen.append(_json.loads(_marker(tmp_path).read_text(encoding="utf-8")))
        raise RuntimeError("bước giả nổ")

    monkeypatch.setitem(runpy._DISPATCH, "all", boom)
    with pytest.raises(RuntimeError):
        runpy.main(["--warehouse", str(tmp_path), "all", "--no-sync"])
    assert seen[0]["machine"] == "CFA-BINHLD-LT" and seen[0]["pid"] == _os.getpid()
    assert seen[0]["command"] == f"--warehouse {tmp_path} all --no-sync"
    assert pm.is_pipeline_running(seen[0], _dt.now())[0] is True
    assert not _marker(tmp_path).exists()


def test_main_holds_marker_during_sync_and_keeps_its_exit_code(tmp_path, monkeypatch):
    monkeypatch.delenv(pm.ENV_SWITCH, raising=False)
    seen = []
    monkeypatch.setitem(runpy._DISPATCH, "sync",
                        lambda a: seen.append(_marker(tmp_path).exists()) or 1)
    assert runpy.main(["--warehouse", str(tmp_path), "sync"]) == 1
    assert seen == [True] and not _marker(tmp_path).exists()


def test_other_subcommands_do_not_write_the_marker(tmp_path, monkeypatch):
    monkeypatch.delenv(pm.ENV_SWITCH, raising=False)
    seen = []
    monkeypatch.setitem(runpy._DISPATCH, "doctor",
                        lambda a: seen.append(_marker(tmp_path).exists()) or 0)
    assert runpy.main(["--warehouse", str(tmp_path), "doctor"]) == 0
    assert seen == [False]


def test_marker_kill_switch(tmp_path, monkeypatch):
    monkeypatch.setenv(pm.ENV_SWITCH, "0")
    seen = []
    monkeypatch.setitem(runpy._DISPATCH, "all",
                        lambda a: seen.append(_marker(tmp_path).exists()) or 0)
    assert runpy.main(["--warehouse", str(tmp_path), "all"]) == 0
    assert seen == [False]


def test_marker_write_failure_does_not_break_the_pipeline(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(pm.ENV_SWITCH, raising=False)
    (tmp_path / "_meta").write_text("không phải thư mục", encoding="utf-8")
    ran = []
    monkeypatch.setitem(runpy._DISPATCH, "all", lambda a: ran.append(1) or 0)
    assert runpy.main(["--warehouse", str(tmp_path), "all"]) == 0 and ran == [1]
    assert "không ghi được" in capsys.readouterr().err
    assert (tmp_path / "_meta").read_text(encoding="utf-8") == "không phải thư mục"


@pytest.mark.parametrize("other", [
    {"machine": "PICHU", "pid": _os.getpid()},          # máy khác, trùng pid
    {"machine": "CFA-BINHLD-LT", "pid": _os.getpid() + 1},  # cùng máy, lượt khác
])
def test_marker_overwritten_by_another_run_is_not_deleted(tmp_path, monkeypatch, other):
    """Laptop bấm 🚀 17:40 → 18:00 desktop chạy `all` ghi đè marker → 18:30
    laptop xong KHÔNG được xoá marker của desktop (desktop còn chạy tới 19:40)."""
    monkeypatch.delenv(pm.ENV_SWITCH, raising=False)
    monkeypatch.setenv("COMPUTERNAME", "CFA-BINHLD-LT")
    theirs = {**other, "started_at": "2026-10-16T18:00:05", "command": "all"}
    with pm.held(tmp_path, "all"):
        _marker(tmp_path).write_text(_json.dumps(theirs), encoding="utf-8")
    assert pm.read_marker(_marker(tmp_path)) == theirs
    with pm.held(tmp_path, "all"):
        assert _marker(tmp_path).exists()
    assert not _marker(tmp_path).exists()


def test_marker_wrapper_holds_marker_around_script_and_passes_exit_code(tmp_path, monkeypatch):
    """Nút 📥 chạy thẳng updater/runner (không qua run.py) ⇒ đi qua wrapper."""
    monkeypatch.delenv(pm.ENV_SWITCH, raising=False)
    monkeypatch.setattr(pm, "DEFAULT_WAREHOUSE", tmp_path)
    p = _marker(tmp_path)
    code = f"import pathlib, sys; sys.exit(3 if pathlib.Path({str(p)!r}).exists() else 4)"
    assert pm.main(["-c", code]) == 3
    assert not p.exists()
    assert pm.main([]) == 2


def _fast_whitelist() -> list:
    import ast
    from pathlib import Path
    tree = ast.parse(Path(runpy.__file__).read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.FunctionDef) and n.name == "cmd_test")
    lst = next(n.value for n in ast.walk(fn) if isinstance(n, ast.Assign)
               and getattr(n.targets[0], "id", None) == "test_paths"
               and len(n.value.elts) > 1)
    return [e.value for e in lst.elts]


def test_dashboard_tab_tests_run_under_fast():
    """Test của các tab dashboard từng NGOÀI `--fast` ⇒ sửa tab rồi chạy --fast
    là chạy không lưới."""
    fast = _fast_whitelist()
    for f in ("tests/test_portfolio_tab.py", "tests/test_screener_tab.py",
              "tests/test_money_flow_tab.py", "tests/test_analysis_tab.py",
              "tests/test_tab_render_smoke.py"):
        assert f in fast, f
    assert len(fast) == len(set(fast)), "file trùng trong --fast"
