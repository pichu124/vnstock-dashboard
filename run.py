"""
Unified orchestrator for the vnstock-dashboard pipeline.

Replaces the PowerShell-specific Scheduled Task setup with a single, portable
Python entry point that can be driven from cron, Windows Task Scheduler,
GitHub Actions, or manually.

Subcommands
-----------
    python run.py scan       — collect a HealthSnapshot and print it
    python run.py doctor     — health-check EVERY data source feeding the brief
                               (cache ages + config; --net adds live probes)
    python run.py sync       — incremental daily update (updater + rollup)
    python run.py validate   — re-run data contracts on the warehouse
    python run.py audit      — reconciler + anomaly scan, optionally + LLM
    python run.py test       — pytest
    python run.py dashboard  — launch streamlit dashboard
    python run.py all        — sync → validate → screener → news → test → audit
                               → doctor (in order, stopping on first hard
                               failure) --no-news to skip the sentiment step

Exit codes
----------
0 = success, 1 = non-fatal warning (e.g. some anomalies flagged),
2 = hard failure (a step returned non-zero).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
import sys
import traceback
from datetime import date, datetime as _datetime, timedelta as _timedelta, time as _dt_time
from pathlib import Path


DEFAULT_WAREHOUSE = Path("data_warehouse")
REPO_ROOT = Path(__file__).resolve().parent


# ─────────────────────────────────────────────────────────────────────────────
# Subcommand implementations
# ─────────────────────────────────────────────────────────────────────────────


def cmd_scan(args) -> int:
    from vnstock_health import collect

    snap = collect(
        Path(args.warehouse),
        fast=getattr(args, "fast", False),
        verbose=getattr(args, "verbose", False),
    )
    print(json.dumps(snap.to_dict(), indent=2, default=str, ensure_ascii=False))
    return 1 if snap.warnings else 0


def cmd_doctor(args) -> int:
    """Unified data-source health check (vnstock_doctor).

    Offline by default (cache ages + .env keys, <1s); ``--net`` also probes the
    external sources (RSS feeds, FX API, VBMA PDF, NSO page, foreign-flow API,
    Jina Reader) — run that on a networked machine. Writes
    data_warehouse/_meta/doctor_status.json for the sidebar badge.
    """
    from vnstock_doctor import main as doctor_main

    argv = []
    if getattr(args, "net", False):
        argv.append("--net")
    if getattr(args, "json", False):
        argv.append("--json")
    return doctor_main(argv)


def _print_sync_breakdown(sub: "list[tuple[str, float]]") -> None:
    """Một dòng nói sync tiêu 60 phút VÀO ĐÂU — grep `[sync] ⏱ CHẶNG`.

    Bốn việc trong `sync` có bản chất khác hẳn nhau: updater (gọi mạng theo
    mã), rollup (CPU + đĩa), fix-units (quét TOÀN KHO), auto-heal (gọi mạng
    theo bar cách ly). Biết chặng nào nặng mới chữa đúng chỗ.
    """
    if not sub:
        return
    total = sum(d for _, d in sub)
    ranked = sorted(sub, key=lambda nd: -nd[1])
    parts = " · ".join(f"{n} {d:,.0f}s" for n, d in ranked)
    print(f"[sync] ⏱ CHẶNG [{_stamp()}] {total / 60:,.1f} phút — {parts}")


def cmd_sync(args) -> int:
    """Run incremental daily updater, then roll up any intraday bars.

    After the two sub-pipelines succeed, run three automatic self-heal
    passes in order so the warehouse lands clean without any manual
    intervention:

    1. **fix-units** — rescale any raw-VND bars (close > 1000 on a
       normally thousand-VND-range ticker) by /1000 in place.
       Disable with ``--no-fix-units``.
    2. **quarantine auto-heal** — refetch contract-rejected bars;
       archive after ``MAX_RETRIES_DEFAULT`` failures.
       Disable with ``--no-auto-heal``.
    3. **basis-heal** — rebase tickers in the basis-drift ledger, append their
       bars, report on Telegram (``vnstock_basis_heal``). ``--no-auto-heal``
       or ``VNSTOCK_BASIS_AUTOHEAL=0`` turns it off.
    """
    # updater nay phan biet 1 (canh bao: co ma loi nhung phan lon xong) voi
    # 2 (fail cung: khong ma nao update duoc) — audit 06/08. Truoc day no LUON
    # exit 0 nen cong nay chi bat duoc crash.
    # ⏱ TỪNG CHẶNG (19/08): `sync` là bước nặng nhất pipeline (3.609s = 60'
    # đêm 18/08, chiếm 62% tổng) nhưng nó gộp 4 việc rất khác nhau, nên dòng
    # ⏱ ở cmd_all chỉ nói "sync lâu" chứ không nói LÂU Ở ĐÂU. Không đo được
    # thì tối ưu là đoán mò — đúng cái bẫy đã tránh khi chấm mục ②.
    import time as _time
    _sub: "list[tuple[str, float]]" = []

    def _timed(name, fn):
        _t = _time.time()
        try:
            return fn()
        finally:
            _sub.append((name, _time.time() - _t))
            print(f"[sync] ⏱ {name}: {_sub[-1][1]:,.1f}s")

    # T7/CN: updater tự bỏ qua cuối tuần nếu thiếu --force ⇒ chạy bù T7 (máy
    # tắt tối T6) từng đẩy brief T6 trên bar T5 và bar T6 chờ tới T2 (16/09).
    # Thị trường đóng nên fetch là an toàn và idempotent; marker phủ phiên T6.
    upd_cmd = [sys.executable, "vnstock_updater.py", "--skip-if-done"]
    if _datetime.now().weekday() >= 5:
        upd_cmd.append("--force")
    updater = _timed("updater", lambda: _run(upd_cmd))
    if updater not in (0, 1):
        _print_sync_breakdown(_sub)
        return 2
    rollup = _timed("rollup", lambda: _run(
        [sys.executable, "vnstock_rollup.py", "--skip-if-done"]))
    if rollup not in (0, 1):
        _print_sync_breakdown(_sub)
        return 2
    warned = (updater == 1) or (rollup == 1)

    if not getattr(args, "no_fix_units", False):
        try:
            from vnstock_fix_units import run as fix_units_run
            report = _timed("fix-units", lambda: fix_units_run(
                Path(args.warehouse), dry_run=False))
            # In cả khi KHÔNG có fix: bước này quét TOÀN KHO (mọi mã, mọi năm)
            # mỗi đêm, nên "không tìm thấy gì" vẫn tốn đúng ngần ấy I/O —
            # con số scanned là đầu vào để quyết có thu hẹp cửa sổ quét không.
            print(f"[sync] fix-units: rescaled {len(report.fixes)} bar(s) "
                  f"across {report.ticker_count} ticker(s) "
                  f"— quét {report.scanned_tickers:,} mã / "
                  f"{report.scanned_bars:,} bar")
        except Exception as exc:
            print(f"[sync] fix-units skipped: {exc}", file=sys.stderr)

    _heal_on, _budget = _autoheal_budget()
    if getattr(args, "no_auto_heal", False):
        _heal_on = False
    elif not _heal_on:
        print("[sync] auto-heal TẮT (VNSTOCK_AUTOHEAL_BUDGET_S=0) — hàng đợi "
              "cách ly sẽ KHÔNG được thử lại và KHÔNG được dọn. Chạy tay khi "
              "cần: python run.py heal")
    if _heal_on:
        try:
            from vnstock_quarantine import auto_heal
            stats = _timed("auto-heal", lambda: auto_heal(
                Path(args.warehouse), verbose=False, time_budget_s=_budget))
            if stats.get("scanned", 0):
                print(f"[sync] auto-heal: scanned={stats['scanned']} "
                      f"healed={stats['refetched_ok']} "
                      f"retry_bumped={stats['refetched_fail']} "
                      f"archived={stats['archived']} "
                      f"skipped_accepted={stats['skipped_accepted']}")
            # Bị cắt vì trần thời gian là THÔNG TIN, không phải lỗi — nhưng
            # phải nói ra, nếu không hàng đợi phình mà không ai biết.
            if stats.get("archived_structural"):
                print(f"[sync] auto-heal: {stats['archived_structural']} mục "
                      f"nguồn KHÔNG có bar ngày đó → dọn luôn (vắng cấu trúc, "
                      f"thử lại đêm sau cũng vậy)")
            if stats.get("stopped_early"):
                print(f"[sync] ⏳ auto-heal dừng theo trần thời gian — còn "
                      f"{stats.get('remaining', '?')} mục trong hàng đợi, "
                      f"đêm sau chạy tiếp (nới: VNSTOCK_AUTOHEAL_BUDGET_S)")
        except Exception as exc:
            print(f"[sync] auto-heal skipped: {exc}", file=sys.stderr)
    # Tự chữa SỔ CÁCH LY lệch cơ sở (08/12) — SAU updater để sổ đã gồm mã cửa gác
    # vừa chặn đêm nay. 07/12 sổ dồn 43 mã ~3,5 tuần không ai hay (FPT thiếu 8 phiên).
    # Tắt: VNSTOCK_BASIS_AUTOHEAL=0 hoặc --no-auto-heal (tắt MỌI bước tự chữa) · ngưỡng:
    # VNSTOCK_BASIS_AUTOHEAL_MAX (vnstock_basis_heal).
    if not getattr(args, "no_auto_heal", False):
        try:
            import vnstock_basis_heal as _bh
            _timed("basis-heal", lambda: _bh.run(
                Path(args.warehouse), run_cmd=_run, python=sys.executable,
                force=_datetime.now().weekday() >= 5))
        except Exception as exc:
            print(f"[sync] basis-heal skipped: {exc}", file=sys.stderr)
    _print_sync_breakdown(_sub)
    return 1 if warned else 0


def _autoheal_budget() -> "tuple[bool, float]":
    """(bật?, trần giây) cho auto-heal, đọc từ `VNSTOCK_AUTOHEAL_BUDGET_S`.

    ⚠️ **Bản trước làm NGƯỢC lại lời hứa.** Badge doctor bảo *"0 để tắt hẳn"*,
    nhưng code cũ là::

        _budget = float(os.environ.get("VNSTOCK_AUTOHEAL_BUDGET_S")
                        or AUTO_HEAL_BUDGET_S)
        ... time_budget_s=_budget if _budget > 0 else None

    Chuỗi `"0"` là TRUTHY nên `or` không rơi về mặc định ⇒ `_budget = 0.0` ⇒
    `time_budget_s=None`, mà trong `auto_heal` thì `None` nghĩa là **KHÔNG
    CHẶN GIỜ**. Đặt `=0` theo đúng lời khuyên của badge sẽ cho auto-heal chạy
    **không giới hạn** — mỗi mục hàng đợi là một lần gọi mạng, và task Daily
    có trần cứng 120 phút. Đúng hình dạng đã giết lượt chạy 04/09 (sync một
    mình 179,4 phút).

    Nay: `0`/`off`/`no`/`false` ⇒ **TẮT**; số dương ⇒ trần; rác hoặc rỗng ⇒
    mặc định. **Không còn đường nào bật chế độ không-trần qua biến môi
    trường** — không ai cần nó, và nó là cái bẫy.
    """
    from vnstock_quarantine import AUTO_HEAL_BUDGET_S
    raw = (os.environ.get("VNSTOCK_AUTOHEAL_BUDGET_S") or "").strip()
    if not raw:
        return True, AUTO_HEAL_BUDGET_S
    if raw.lower() in ("0", "off", "no", "false"):
        return False, 0.0
    try:
        v = float(raw)
    except ValueError:
        return True, AUTO_HEAL_BUDGET_S
    return (True, v) if v > 0 else (False, 0.0)


def cmd_heal(args) -> int:
    """Explicit quarantine auto-heal — refetch retries + archive exhausted."""
    from vnstock_quarantine import auto_heal
    stats = auto_heal(
        Path(args.warehouse),
        max_retries=args.max_retries,
        archive_exhausted=not args.no_archive,
        dry_run=args.dry_run,
        verbose=True,
    )
    print(json.dumps(stats, indent=2))
    return 0 if "error" not in stats else 2


def cmd_validate(args) -> int:
    """Walk the warehouse and run the OHLCV contract on every ticker.

    This is heavier than the inline write-time check because it validates
    the full history, not just newly-ingested rows. Useful after a schema
    change to the contracts or after a bulk load.
    """
    from vnstock_contracts import validate_ohlcv
    import pandas as pd

    prices_dir = Path(args.warehouse) / "prices"
    if not prices_dir.exists():
        print(f"[validate] warehouse not found at {prices_dir}")
        return 2

    total_in = total_out = total_dropped = 0
    failing_tickers: list[tuple[str, int]] = []
    unchecked: list[str] = []
    for ticker_dir in sorted(prices_dir.glob("ticker=*")):
        ticker = ticker_dir.name.removeprefix("ticker=")
        frames = []
        for pq_file in ticker_dir.glob("year=*/*.parquet"):
            try:
                frames.append(pd.read_parquet(pq_file))
            except Exception:
                continue
        if not frames:
            continue
        try:
            df = pd.concat(frames, ignore_index=True)
            # Contract requires ticker/year columns
            year = pd.to_datetime(df["time"]).dt.year.astype("int16") if "year" not in df.columns else df["year"]
            df = df.assign(ticker=ticker, year=year)
            _, report = validate_ohlcv(df, drop_invalid=True)
        except Exception as e:      # một mã hỏng = cảnh báo, không chặn cả pipeline (brief) ở cửa này
            unchecked.append(ticker)
            print(f"[validate] ❌ {ticker}: không kiểm được — {type(e).__name__}: {str(e)[:120]}")
            continue
        total_in += report["rows_in"]
        total_out += report["rows_out"]
        total_dropped += report["dropped"]
        if report["dropped"] > 0:
            failing_tickers.append((ticker, report["dropped"]))

    print(f"[validate] {total_in:,} rows → {total_out:,} valid "
          f"({total_dropped:,} invalid)")
    if unchecked and not total_in:
        return 2                    # không mã nào kiểm được: kho hoặc code hỏng thật
    if failing_tickers:
        print(f"[validate] {len(failing_tickers)} ticker(s) with invalid rows:")
        for t, n in sorted(failing_tickers, key=lambda x: -x[1])[:20]:
            print(f"  {t}: {n}")
    return 1 if failing_tickers or unchecked else 0


def _audit_llm_context(days_checked: int) -> str:
    """Chú giải schema cho auditor LLM (điểm [6] 29/07): 2 vòng verify đầu
    (Cerebras rồi Gemini) đều disapprove toàn báo động GIẢ — so 2 lớp kiểm
    ĐỘC LẬP với nhau (reconciler vs anomaly), tưởng payload là 1 ngày, tưởng
    warn≈missing_in_api là double-count (thực ra by design: dòng right_only
    vừa đếm missing_in_api vừa đếm warn — xem vnstock_reconciler). Semantics
    chốt bằng text deterministic ở đây + test giữ, để auditor chỉ bắt lỗi
    THẬT thay vì đêm nào cũng disapprove oan trong pipeline."""
    return (
        f"Daily audit for {date.today().isoformat()}.\n"
        "SCHEMA NOTES — read before judging:\n"
        "- 'reconciler' compares API daily bars vs intraday(WSS)-rolled bars\n"
        f"  per ticker x trading-date ROW over the last {days_checked} trading\n"
        "  day(s), so row totals are several times the ~1,700 listed symbols;\n"
        "  that is expected, not duplication.\n"
        "- 'reconciler' and 'anomalies' are INDEPENDENT checks (source drift\n"
        "  vs per-ticker statistical outliers). Their counts never reconcile;\n"
        "  anomalies.by_severity.fail does NOT propagate to reconciler.fail.\n"
        "- missing_in_rolled = ticker-days the WSS intraday feed did not\n"
        "  capture (it covers only part of the market and may be offline).\n"
        "  By design these rows are EXCLUDED from ok/warn/fail entirely.\n"
        "- missing_in_api rows are ALSO counted as 'warn', so warn being\n"
        "  close to missing_in_api is by design, not double-counting.\n"
        "- Hence ok+warn+fail and missing_in_* never add up to one total.\n"
        "Flag only internal contradictions or impossible values in the\n"
        "numbers themselves."
    )


def cmd_audit(args) -> int:
    """Run reconciler + anomaly scan. If ``--llm`` is passed, also ask the
    Auditor agent for a second opinion on the combined summary."""
    from vnstock_anomaly import scan_warehouse, write_report as write_anomaly
    from vnstock_reconciler import reconcile, write_report as write_recon

    warehouse = Path(args.warehouse)
    recon = reconcile(
        warehouse=warehouse,
        lookback=args.lookback,
        check_volume=getattr(args, "check_volume", False),
    )
    write_recon(recon, warehouse)
    print(f"[audit] reconciler: ok={recon.ok} warn={recon.warn} fail={recon.fail}")

    # Belt-and-suspenders: replace incomplete WSS minute bars with synthetic
    # bars carrying API-authoritative OHLCV. Keeps _live/ consistent with
    # prices/ so dashboards don't show stale intraday ticks on WSS-fail days.
    if not getattr(args, "no_backfill", False):
        from vnstock_wss_backfill import (
            backfill_rolled_bars, extract_partial_miss,
        )
        partial = extract_partial_miss(recon)
        if partial:
            result = backfill_rolled_bars(warehouse, partial)
            if result["fixed"] > 0:
                print(f"[audit] wss_backfill: {result['fixed']} row(s) "
                      f"synthesised from API (skipped={result['skipped']}, "
                      f"no_api_row={result['no_api_row']})")
                recon = reconcile(
                    warehouse=warehouse,
                    lookback=args.lookback,
                    check_volume=getattr(args, "check_volume", False),
                )
                write_recon(recon, warehouse)
                print(f"[audit] reconciler post-backfill: "
                      f"ok={recon.ok} warn={recon.warn} fail={recon.fail}")

    anom = scan_warehouse(
        warehouse=warehouse,
        lookback=args.lookback,
        stocks_only=not getattr(args, "include_non_stocks", False),
    )
    write_anomaly(anom, warehouse)
    total = len(anom.anomalies)
    print(f"[audit] anomalies: {total} flagged across {anom.tickers_scanned} tickers")

    summary = {
        "reconciler": {"ok": recon.ok, "warn": recon.warn, "fail": recon.fail,
                       "missing_in_api": recon.missing_in_api,
                       "missing_in_rolled": recon.missing_in_rolled},
        "anomalies": {
            "total": total,
            "by_kind": {}, "by_severity": {},
        },
    }
    for a in anom.anomalies:
        summary["anomalies"]["by_kind"][a.kind] = \
            summary["anomalies"]["by_kind"].get(a.kind, 0) + 1
        summary["anomalies"]["by_severity"][a.severity] = \
            summary["anomalies"]["by_severity"].get(a.severity, 0) + 1

    if args.llm:
        from vnstock_auditor import make_auditor
        agent = make_auditor(prefer=args.auditor)
        verdict = agent.audit(
            summary,
            context=_audit_llm_context(len(recon.dates_checked)),
        )
        print(f"[audit] auditor={verdict.backend} "
              f"approved={verdict.approved} conf={verdict.confidence:.2f}")
        for i in verdict.issues:
            print(f"  issue: {i}")
        for s in verdict.suggestions:
            print(f"  suggestion: {s}")
        if not verdict.approved:
            return 1

    return 1 if (recon.fail + sum(1 for a in anom.anomalies if a.severity == "fail")) > 0 else 0


def cmd_refresh_metadata(args) -> int:
    """Build/refresh the cheap metadata caches used by the audit pipeline.

    * exchange_map.json  → listing-based HOSE/HNX/UPCOM map (one API call
      per exchange, very fast).
    * corp_actions/{TICKER}.parquet → per-ticker dividend + split events
      for bulk-refresh when ``--events`` is passed. This makes the anomaly
      scanner skip ex-dates and the adjusted-price layer work.
    """
    from vnstock_exchange_map import build_exchange_map

    warehouse = Path(args.warehouse)
    m = build_exchange_map(warehouse, verbose=True)
    print(f"[refresh] exchange_map: {len(m)} tickers")
    if m:
        # Show per-exchange breakdown
        from collections import Counter
        c = Counter(m.values())
        print(f"[refresh]   HOSE={c.get('HOSE', 0)} "
              f"HNX={c.get('HNX', 0)} UPCOM={c.get('UPCOM', 0)}")

    if args.events:
        from vnstock_adjust import refresh_events
        from vnstock_anomaly import _is_stock
        # Only refresh for real stocks
        prices_dir = warehouse / "prices"
        tickers = sorted(
            p.name.removeprefix("ticker=")
            for p in prices_dir.glob("ticker=*")
            if p.is_dir() and _is_stock(p.name.removeprefix("ticker="))
        )
        if args.limit:
            tickers = tickers[: args.limit]
        print(f"[refresh] fetching corp-action events for {len(tickers)} tickers...")
        success = skip = fail = 0
        for i, t in enumerate(tickers, 1):
            try:
                ev = refresh_events(t, warehouse, verbose=args.verbose)
                if ev.empty:
                    skip += 1
                else:
                    success += 1
            except Exception as e:
                fail += 1
                print(f"  [{i}/{len(tickers)}] {t}: {e}", file=sys.stderr)
            if i % 50 == 0:
                print(f"  progress: {i}/{len(tickers)} "
                      f"(ok={success} skip={skip} fail={fail})")
        print(f"[refresh] events: ok={success} skip={skip} fail={fail}")
    return 0


def cmd_remediate(args) -> int:
    """Dispatch to vnstock_remediate with the parsed args."""
    from vnstock_remediate import (
        accept, apply_bulk, archive, attach_note, refetch,
    )

    warehouse = Path(args.warehouse)

    if args.all:
        result = apply_bulk(
            args.action,
            warehouse=warehouse,
            ticker=getattr(args, "ticker", None) or None,
            kind=args.kind,
            severity=args.severity,
            limit=args.limit,
            dry_run=args.dry_run,
        )
        print(json.dumps(result, indent=2))
        return 0 if result.get("status") != "error" else 2

    if not args.ticker or not args.date:
        print("[remediate] single-target mode requires --ticker and --date, "
              "or use --all", file=sys.stderr)
        return 2

    if args.action == "refetch":
        res = refetch(args.ticker, args.date, warehouse=warehouse)
    elif args.action == "accept":
        res = accept(args.ticker, args.date, warehouse=warehouse,
                     kind=args.kind or "*", note=args.note)
    elif args.action == "archive":
        res = archive(args.ticker, args.date, warehouse=warehouse)
    elif args.action == "note":
        if not args.note:
            print("[remediate] --action note requires --note TEXT", file=sys.stderr)
            return 2
        res = attach_note(args.ticker, args.date, args.note, warehouse=warehouse)
    else:
        print(f"[remediate] unknown action {args.action}", file=sys.stderr)
        return 2

    print(json.dumps(res, indent=2))
    return 0 if res.get("status") == "ok" else 1


def cmd_top_offenders(args) -> int:
    """Rank tickers by anomaly count. Answers: is the noise concentrated?"""
    from vnstock_top_offenders import (
        analyze, bulk_suggestions, concentration, render_table,
    )

    stats = analyze(
        warehouse=Path(args.warehouse),
        severity_filter=args.severity,
        kind_filter=args.by_kind,
    )
    if args.json:
        out = {
            "concentration": concentration(stats, top_n=args.limit),
            "top": [s.to_dict() for s in stats[: args.limit]],
            "suggestions": bulk_suggestions(stats, limit=min(10, args.limit)),
        }
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
        return 0 if not stats else 1

    print(f"\n=== Top {args.limit} offenders ===\n")
    print(render_table(stats, limit=args.limit))
    conc = concentration(stats, top_n=args.limit)
    print(f"\nConcentration: {conc['total_anomalies']} anomalies / "
          f"{conc['total_tickers']} tickers — "
          f"top {conc['top_n']} hold {conc['top_n_share']:.1%} "
          f"({conc['pattern'].upper()})")
    if conc["pattern"] == "concentrated":
        print("  → Refetch/accept the top offenders to clear most noise.")
    elif conc["pattern"] == "diffuse":
        print("  → Noise spread evenly — threshold tuning, not per-ticker fix.")
    for s in bulk_suggestions(stats, limit=min(10, args.limit)):
        print(f"  • {s['ticker']:6} ({s['total']:3} anomalies) → {s['cli']}")
    return 0


def cmd_diagnose(args) -> int:
    """Investigate a single (ticker, date) — what flagged it and why."""
    from datetime import date as _date
    from vnstock_diagnose import diagnose, render

    target = _date.fromisoformat(args.date)
    result = diagnose(
        args.ticker, target,
        warehouse=Path(args.warehouse),
        pad_days=args.pad_days,
    )
    if args.json:
        print(json.dumps(result.to_dict(), indent=2,
                          ensure_ascii=False, default=str))
    else:
        print(render(result))
    return 0


def cmd_registry(args) -> int:
    """Manage the corp_actions_registry.parquet."""
    from vnstock_corp_registry import (
        VALID_TYPES, clear_source, get_events_for_ticker,
        import_from_capital_history, register_event, summary,
    )
    warehouse = Path(args.warehouse)

    if args.subcmd == "show":
        if args.ticker:
            df = get_events_for_ticker(args.ticker, warehouse=warehouse)
            print(df.to_string(index=False) if not df.empty else "(empty)")
        else:
            print(json.dumps(summary(warehouse), indent=2,
                              ensure_ascii=False, default=str))
    elif args.subcmd == "add":
        if not args.type or args.type not in VALID_TYPES:
            print(f"--type must be one of {sorted(VALID_TYPES)}",
                  file=sys.stderr)
            return 2
        n = register_event(
            args.ticker, args.date, args.type,
            cash_amount=args.cash, ratio=args.ratio,
            source=args.source, note=args.note, warehouse=warehouse,
        )
        print(f"[registry] registered; total rows = {n}")
    elif args.subcmd == "import-capital-history":
        result = import_from_capital_history(warehouse, verbose=True)
        print(json.dumps(result, indent=2))
    elif args.subcmd == "remove":
        from vnstock_corp_registry import remove_event
        if not (args.ticker and args.date and args.type):
            print("--ticker, --date, and --type are required for remove",
                  file=sys.stderr)
            return 2
        n = remove_event(args.ticker, args.date, args.type, warehouse=warehouse)
        print(f"[registry] removed {n} row(s) for {args.ticker} {args.date} type={args.type}")
    elif args.subcmd == "clear-source":
        n = clear_source(args.source_to_clear, warehouse=warehouse)
        print(f"[registry] removed {n} row(s) from source={args.source_to_clear}")
    return 0


def cmd_vietstock(args) -> int:
    """Scrape Vietstock for corp actions; optionally register."""
    from vnstock_vietstock import fetch_and_register, fetch_corp_events, _make_session
    warehouse = Path(args.warehouse)

    if args.ticker and not args.bulk:
        if args.register:
            res = fetch_and_register(args.ticker, warehouse=warehouse,
                                     fdate=args.fdate, tdate=args.tdate)
            print(json.dumps(res, indent=2))
        else:
            events = fetch_corp_events(args.ticker, fdate=args.fdate, tdate=args.tdate,
                                       verbose=getattr(args, "verbose", False))
            for e in events:
                print(f"  {e['ex_date']}  {e['type_']:8s}  {e['note'][:80]}")
            print(f"\nTotal: {len(events)} events")
        return 0

    if args.bulk:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        from vnstock_anomaly import _is_stock
        from vnstock_vietstock import _bulk_worker

        prices = warehouse / "prices"
        tickers = sorted(
            p.name.removeprefix("ticker=")
            for p in prices.glob("ticker=*")
            if p.is_dir() and _is_stock(p.name.removeprefix("ticker="))
        )
        if args.limit:
            tickers = tickers[: args.limit]

        n_workers = max(1, min(getattr(args, "workers", 4), 8))
        print(f"[vietstock] processing {len(tickers)} tickers with {n_workers} workers...")

        chunks: list[list[str]] = [[] for _ in range(n_workers)]
        for i, t in enumerate(tickers):
            chunks[i % n_workers].append(t)

        ok = empty = fail = 0
        done = 0
        with ThreadPoolExecutor(max_workers=n_workers) as pool:
            futures = {
                pool.submit(
                    _bulk_worker, chunk,
                    warehouse=warehouse,
                    fdate=args.fdate,
                    tdate=args.tdate,
                    do_register=args.register,
                ): idx
                for idx, chunk in enumerate(chunks)
            }
            for fut in as_completed(futures):
                try:
                    w_ok, w_empty, w_fail = fut.result()
                except Exception as e:      # cả luồng chết (không dựng được phiên) = chunk đó lỗi
                    print(f"[vietstock] ❌ luồng {futures[fut]}: {type(e).__name__}: {e}")
                    w_ok, w_empty, w_fail = 0, 0, len(chunks[futures[fut]])
                ok += w_ok
                empty += w_empty
                fail += w_fail
                done += w_ok + w_empty + w_fail
                print(f"  progress: {done}/{len(tickers)} ok={ok} empty={empty} fail={fail}")

        print(f"[vietstock] done: ok={ok} empty={empty} fail={fail}")
        good = ok > 0 and fail <= 0.2 * len(tickers)
        if args.register and not args.limit:
            _note_vietstock_run(warehouse, ok, empty, fail, good)
        if not good:
            print("[vietstock] ⚠️ lượt này coi như HỎNG (không mã nào có dữ liệu hoặc lỗi > 20%)")
        return 0 if good else 1

    print("[vietstock] specify --ticker or --bulk", file=sys.stderr)
    return 2


def _note_vietstock_run(warehouse: Path, ok: int, empty: int, fail: int, good: bool) -> None:
    """Sổ lượt cào tuần `_meta/vietstock_run.json` — `check_exdiv_source` đọc `last_good`
    (chưa lần nào tốt thì `since` = lượt đầu có sổ)."""
    path = warehouse / "_meta" / "vietstock_run.json"
    now = _datetime.now().isoformat(timespec="seconds")
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    out = {"ran_at": now, "ok": ok, "empty": empty, "fail": fail,
           "since": old.get("since") or now}
    if good or old.get("last_good"):
        out["last_good"] = now if good else old["last_good"]
    try:
        from vnstock_parquet_io import write_json_atomic
        write_json_atomic(out, path)
    except OSError as e:
        print(f"[vietstock] ⚠️ không ghi được {path.name}: {e}")


def cmd_fix_units(args) -> int:
    """Rescale unit-mismatch OHLC bars (volume=0 with raw-VND prices)."""
    from vnstock_fix_units import run as fix_run

    warehouse = Path(args.warehouse)
    tickers = [args.ticker] if args.ticker else None
    report = fix_run(warehouse, tickers=tickers, dry_run=args.dry_run)

    if args.json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        return 0

    print(f"[fix-units] scanned {report.scanned_tickers} tickers, "
          f"{report.scanned_bars:,} bars")
    print(f"[fix-units] detected {len(report.fixes)} unit-mismatch bar(s) "
          f"across {report.ticker_count} ticker(s)")
    if args.dry_run:
        print("[fix-units] DRY-RUN — no files modified")
    else:
        print(f"[fix-units] rewrote {len(report.fixes)} bar(s) in place")

    if report.fixes:
        preview = report.fixes[: args.limit] if args.limit else report.fixes[:20]
        print(f"\n=== Preview ({len(preview)}/{len(report.fixes)}) ===")
        print(f"{'Ticker':<8} {'Date':<12} {'Before':>12} {'After':>10} "
              f"{'Median':>10}")
        print("─" * 58)
        for f in preview:
            print(f"{f.ticker:<8} {f.time:<12} {f.close_before:>12.2f} "
                  f"{f.close_after:>10.3f} {f.neighbor_median:>10.3f}")
    if report.errors:
        print(f"\n[fix-units] {len(report.errors)} error(s):")
        for t, msg in report.errors[:10]:
            print(f"  {t}: {msg}")
    return 0


def cmd_test(args) -> int:
    """Run pytest. Writes a status summary to data_warehouse/_meta/test_status.json
    so the dashboard can display test health.

    Modes:
      (default) — full tests/ directory
      --fast    — curated subset covering the core modules (~1,708 tests, ~31s CI)
      --new     — alias for --fast
    """
    import json as _json
    import subprocess as _sp
    import time as _time

    fast = getattr(args, "fast", False) or getattr(args, "new", False)
    if fast:
        test_paths = [
            "tests/test_regime.py",
            "tests/test_brief.py",
            "tests/test_sentiment.py",
            "tests/test_news_dedup.py",
            "tests/test_freshness.py",
            "tests/test_vn30_weights.py",
            "tests/test_telegram.py",
            "tests/test_events.py",
            "tests/test_source_keys.py",      # khoá API FHSC hết hạn sau 30 ngày (U96)
            "tests/test_gtgd_coverage.py",
            "tests/test_hnx_move.py",          # HNX sang HOSE 28/12/2026: ngày nghỉ, biên độ, chỉ số dừng
            "tests/test_brief_pack.py",
            "tests/test_claude_cli.py",
            "tests/test_probe_mcp.py",        # claude -p có gọi được MCP SSI/TCBS/Finhay (U78)
            "tests/test_mcp_enrich.py",       # connector TCBS cho mã giữ + lệnh mở, chạy bóng (U79)
            "tests/test_probe_assets.py",     # P0 đa tài sản: đo nguồn vàng/dầu/USD (U81)
            "tests/test_probe_nowcast.py",    # P0b: ước tính trong ngày cho chuỗi chậm (U81)
            "tests/test_assets.py",           # kho đa tài sản vàng/dầu/USD (U82)
            "tests/test_assets_sources.py",   # nguồn Python của kho tài sản (U82)
            "tests/test_assets_mcp.py",       # MCP Finhay/SSI cho kho tài sản (U82)
            "tests/test_assets_view.py",      # tab 🪙 Hàng hoá & Tiền tệ: số + render thử (U83)
            "tests/test_assets_links.py",     # P4 độ nhạy cổ phiếu ↔ vàng/dầu/USD (U85)
            "tests/test_assets_brief.py",     # P5 mục 🪙 trong brief + cảnh báo Telegram biến động (U86)
            "tests/test_futures_foreign.py",  # vị thế phái sinh khối ngoại: kho/MCP/mục 📑/doctor (U88)
            "tests/test_holdings.py",         # danh mục: mức cắt lỗ, tập trung, sổ bán
            "tests/test_portfolio_panels.py",  # trang Danh mục: kế hoạch thoát, tập trung, bán
            "tests/test_holdings_note.py",    # tin tối danh mục
            "tests/test_exchange_status.py",  # cờ của Sở (connector DNSE)
            "tests/test_holdings_feed.py",    # hạn quyền mua + nội bộ đăng ký bán (connector SSI)
            "tests/test_holdings_lines.py",   # câu chữ hai loại tin đó
            "tests/test_price_alerts.py",     # cảnh báo giá kiểm mỗi tối
            "tests/test_median_breadth.py",   # cổ phiếu ở giữa + tỉ lệ mã thắng VN-Index
            "tests/test_claude_steps.py",
            "tests/test_macro.py",
            "tests/test_news_feeds.py",
            "tests/test_news_analyze_route.py",
            "tests/test_news_alert.py",       # cảnh báo tin mỗi giờ → Telegram (#31)
            "tests/test_news_alert_review.py",  # bước 2 đọc kỹ: giá trị đọc + điểm chính (12/10)
            "tests/test_bsky_make_list.py",   # tạo Bluesky List từ docs/bluesky-macro-list.md
            "tests/test_bsky_eval.py",        # chấm tài khoản Bluesky bằng số liệu 7 ngày
            "tests/test_updater_partial_bar.py",
            "tests/test_doctor.py",
            "tests/test_fred.py",
            "tests/test_ratelimit.py",
            "tests/test_allocation.py",
            "tests/test_allocation_horizon_cap.py",  # kẹp theo trung hạn + 3 vá (P1b-2, #20)
            "tests/test_brief_horizons.py",  # khối 🔭 + TLDR dòng 3 (P1b-3, #21)
            "tests/test_stance_horizon.py",  # Stance theo bảng 3 khung (P1b-4, #22)
            "tests/test_defensive_horizon.py",  # lớp bảo vệ 2 mức (P1b-5, #23)
            "tests/test_horizon_vocab.py",  # từ vựng & nhãn 3 khung (P1b-6, #24)
            "tests/test_telegram_horizons.py",  # header Telegram 3 khung + --legend (P1b-7, #25)
            "tests/test_horizons_rollout.py",  # few-shot sau P1b, công tắc doctor, bản mẫu (P1b-8, #26)
            "tests/test_research_reentry.py",  # #27 nghiên cứu tái nhập sớm (lõi mô phỏng)
            "tests/test_research_pre_tet.py",  # T1 nghiên cứu hiệu ứng trước Tết (docs/research/log.md)
            "tests/test_research_wf_inventory.py",  # T2 bước 0: kiểm kê dữ liệu walk-forward
            "tests/test_research_walk_forward.py",  # T2 walk-forward chọn quy tắc (docs/research/log.md)
            "tests/test_research_fscore_inventory.py",  # T3 bước 0: kiểm kê dữ liệu F-score
            "tests/test_research_fscore.py",  # T3 F-score trong nhóm giá trị (docs/research/log.md)
            "tests/test_reports.py",
            "tests/test_report_vision.py",    # Claude Code đọc ảnh báo cáo không có lớp text
            "tests/test_report_digest.py",
            "tests/test_gold.py",
            "tests/test_scorecard.py",
            "tests/test_allocation_reports_tabs.py",
            "tests/test_reflection.py",
            "tests/test_debate.py",
            "tests/test_strategy_validation.py",
            "tests/test_costs_sizing.py",
            "tests/test_strategy_fills.py",  # luật khớp lệnh: backtest = lệnh thật
            "tests/test_strategy_scan.py",
            "tests/test_stance_track.py",
            "tests/test_preset_score.py",
            "tests/test_candle_patterns.py",
            "tests/test_chop_crsi.py",
            "tests/test_genetic.py",
            "tests/test_psar_db_ha.py",
            "tests/test_llm_hardening.py",
            "tests/test_llm_breaker.py",      # cầu dao tài khoản + OpenRouter tỉa (#13)
            "tests/test_close_1507_review.py",
            "tests/test_hnx_sbv.py",
            "tests/test_market_analyzer.py",
            "tests/test_source_probe.py",
            "tests/test_run_pipeline.py",
            "tests/test_networth.py",
            "tests/test_portfolio_prices.py",
            "tests/test_close_2007_review.py",
            "tests/test_close_2108_review.py",
            # Sổ ĐẾM TRƯỚC QUYẾT SAU: sai ở đây là badge réo khi CHƯA đủ mẫu
            # (trình bày "chưa đo được" thành "đo ra kết quả xấu" — vết 13/08).
            "tests/test_brief_watch.py",
            "tests/test_exdiv_source.py",
            "tests/test_triage_basis_drift.py",
            "tests/test_rebase_level_guard.py",
            # Báo cáo weekend: sai ở đây là (a) đi thay slug trong khi lỗi
            # nằm ở TÀI KHOẢN, (b) đọc số đổi 1 phiên thành đổi cả tuần.
            "tests/test_weekend_2208_review.py",
            # ⚠️ GDKHQ cho sự kiện KHÔNG đổi giá (ĐHĐCĐ) = cảnh báo một cú
            # giảm không bao giờ xảy ra ⇒ người đọc lướt qua cú giảm THẬT.
            "tests/test_close_2408_review.py",
            # Sổ hiệu suất auto-heal: sai ở đây là badge réo khi CHƯA đủ mẫu,
            # hoặc im lặng trong khi mỗi đêm tiêu 600s chữa được số 0.
            "tests/test_autoheal_yield.py",
            # Ba bản vá 26/08. Sai ở đây là: (a) cache chỉ báo làm LỆCH kết
            # quả sàng lọc, (b) lọc footer BỎ SÓT bar sai đơn vị ⇒ ghi số sai
            # vào kho, (c) watchlist bịa mốc hỗ trợ/kháng cự không đo được.
            "tests/test_screener_ind_cache.py",
            "tests/test_fix_units_footer_prune.py",
            "tests/test_watchlist_real_pivots.py",
            # Net BS gọi song song: gỡ bộ nhịp là VƯỢT hạn mức và bị nhà cung
            # cấp chặn — mất nhiều hơn được.
            "tests/test_netbs_parallel.py",
            # Xuất bảng cân đối ngân hàng: sai ở đây là ra một file Excel
            # trông như thật nhưng rỗng/lệch bố cục giữa các sheet.
            "tests/test_bank_balance_export.py",
            "tests/test_bank_bs_sources.py",
            "tests/test_model_ladder.py",
            "tests/test_auditor.py",
            "tests/test_parquet_io.py",
            "tests/test_strategy_sandbox.py",
            "tests/test_sandbox_isolation.py",
            "tests/test_audit_high_fixes.py",
            "tests/test_classifier.py",
            "tests/test_model_watch.py",
            "tests/test_unit_norm_watch.py",
            # Bộ 3 công cụ đơn vị giá (thêm 19/08): sửa script nào trong
            # đó rồi chạy `--fast` mà thiếu 3 file này là chạy KHÔNG có
            # lưới — chúng canh đúng phần phán "kho lệch cơ sở hay nguồn
            # sai", nơi phán nhầm là sửa nhầm chỗ vào kho giá.
            # Sổ lệnh: horizon đếm PHIÊN chứ không phải ngày lịch —
            # sai ở đây là đóng lệnh sớm và đóng VĨNH VIỄN (vết 19/08).
            # Cửa gác lệch cơ sở ở ĐƯỜNG GHI CHÍNH (V1, 19/08): nó có
            # quyền TỪ CHỐI ghi kho, nên sửa updater mà chạy `--fast`
            # thiếu file này là bỏ lưới đúng chỗ nguy hiểm nhất.
            "tests/test_brief_freshness_intraday.py",
            "tests/test_ohlc_repair.py",
            "tests/test_quarantine.py",
            "tests/test_conflicted_copy_reads.py",
            "tests/test_corp_ratio.py",
            "tests/test_brief_exdate_guard.py",
            # Lệnh mở xuyên GDKHQ (06/10, GMD thưởng 50%): sai ở đây là đóng
            # lệnh VĨNH VIỄN bằng "sl" giả và đầu độc kiểm định chiến lược.
            "tests/test_rec_corp_action.py",
            "tests/test_basis_guard.py",
            # Tự chữa sổ cách ly trong sync (08/12): sai ở đây là ghi đè giá kho ban
            # đêm không người trông, hoặc sổ lại dồn im lặng như 43 mã 07/12.
            "tests/test_basis_heal.py",
            # Cửa `--skip-if-done`: sai ở đây là kho ĐỨNG YÊN nguyên đêm mà
            # pipeline vẫn xanh (vết 19/08, kho bị chép giữa hai máy).
            "tests/test_pipeline_status_gate.py",
            # Bộ chấm live mode: `_is_market_open()` chỉ biết 9:00-15:00, nó
            # KHÔNG biết nghỉ trưa — không có lưới này thì một lượt đo lúc
            # 11:40 bị chấm ❌ "feed đổi schema" (báo động giả 20/08).
            "tests/test_verify_wss_live.py",
            # Rổ VN30 đổi 2 lần/năm (HOSE). Chép cứng ở 3 module mà không
            # lưới nào canh = heatmap/brief vẽ rổ cũ âm thầm (vết 20/08).
            "tests/test_vn30_basket.py",
            "tests/test_rec_horizon_sessions.py",
            "tests/test_doctor_kill_switches.py",
            "tests/test_doctor_env_duplicates.py",  # khoá trùng .env (05/10)
            "tests/test_horizons.py",     # lõi brief 3 khung (P0, 05/10)
            "tests/test_horizons_state.py",  # brief 3 khung chạy bóng (P1a)
            "tests/test_ta_score.py",     # thước đo nhận định kỹ thuật + cờ briefs.sent (P0 PTKT)
            "tests/test_ta_score_readability.py",  # thước đo PTKT: nhóm 3 khung, mốc T2, phễu
            "tests/test_ta_card.py",      # thẻ kỹ thuật 3 khung (P2a PTKT)
            "tests/test_brief_ta_card.py",  # thẻ vào brief + guard chữ kỹ thuật (P2c+P3 PTKT)
            "tests/test_replay_ta_brief.py",  # chạy lại lịch sử brief có thẻ (PTKT §14 câu 2)
            "tests/test_setup_scheduled_tasks.py",  # -OnlyNewsAlert: tin mỗi giờ chạy ở laptop
            "tests/test_vnstock_auth_gen6.py",  # vnstock thế hệ 6: nguồn tập trung + mặt tiền get_vnstock
            "tests/test_freefloat.py",  # vnstock thế hệ 6: free-float từ company.listing()/shareholders()
            "tests/test_session_stats.py",  # vnstock thế hệ 6: GTGD chỉ số từ Market().index(s).trade_history
            "tests/test_nn_coverage_brief.py",  # NN ngành thiếu phiên ⇒ nhãn trong brief (guard)
            "tests/test_sector_nn_month_frame.py",  # guard số NN ngành nhận khung THÁNG (1M)
            "tests/test_gen6_check.py",  # scripts/gen6_check.py: so giá kho/nguồn (thế hệ 6)
            "tests/test_gen6_missing_symbols.py",  # scripts/gen6_missing_symbols.py: mã bị nguồn đầu bỏ sót
            "tests/test_news_alert_stats.py",  # scripts/news_alert_stats.py: tin mỗi giờ theo ngày
            "tests/test_rebase_rewrite_frame.py",  # rebase: ghi đè file năm kiểu int64 (SCL/VBB 13/11)
            "tests/test_foreign_flow.py",  # NN ròng cả thị trường + đệm theo ngày (thế hệ 6)
            "tests/test_market_floor.py",    # một nguồn floor/phòng thủ + golden prompt (P1b-1, #19)
            "tests/test_unit_badge_verdict.py",
            "tests/test_unit_continuity.py",
            "tests/test_price_basis_probe.py",
            "tests/test_rebase_history.py",
            "tests/test_memory_cli.py",
            "tests/test_brief_agent_config.py",
            "tests/test_atomic_writes.py",
            "tests/test_health.py",
            "tests/test_unreadable_store_atomic.py",  # file kho khoá/hỏng ⇒ không ghi đè như file trống (23/12)
            "tests/test_dashboard.py",
            "tests/test_dashboard_branches.py",
            "tests/test_brief_split.py",
            # Mục Rủi ro theo phơi nhiễm (06/10): golden 05/10 cả hai chế độ +
            # idempotent toàn chuỗi — đổi template/chuỗi guard mà thiếu nó là mù.
            "tests/test_brief_risk_today.py",
            "tests/test_fund_periods.py",
            "tests/test_market_table_format.py",
            "tests/test_market_tab.py",
            "tests/test_market_commentary.py",
            "tests/test_prompt_sentinels.py",
            "tests/test_loader_breadcrumbs.py",
            "tests/test_tab_render_smoke.py",
            "tests/test_theme_tokens.py",     # màu/chữ một nguồn + ngân sách hex chỉ giảm (giao diện P1)
            "tests/test_pages_registry.py",   # sổ trang st.navigation 5 nhóm (giao diện P2)
            "tests/test_status_strip.py",     # thanh trạng thái: phiên, gộp 3 badge (giao diện P2)
            "tests/test_ops_alerts.py",       # báo Telegram khi vận hành hỏng (23/12)
            "tests/test_streamlit_api_compat.py",  # tham số st.* có thật ở bản ghim (vết wrap=False, P5)
            "tests/test_portfolio_tab.py",
            "tests/test_screener_tab.py",
            "tests/test_screener_stale_visible.py",
            "tests/test_money_flow_tab.py",
            "tests/test_analysis_tab.py",
            "tests/test_custom_sector_drilldown.py",
            "tests/test_brief_quality_fixes.py",
            "tests/test_exit_reachability.py",
            "tests/test_fundamentals_history.py",
            "tests/test_fundamental_rotation.py",   # T7 bị cắt 180′ ⇒ mã lâu chưa kiểm đi trước
            "tests/test_reachability.py",
            "tests/test_strategy_tiers.py",
            "tests/test_div_check.py",
            "tests/test_indicators_shared.py",  # PTKT P1: RSI Wilder/Cutler, ngưỡng canon, alpha ngành
            "tests/test_compare_indicator_quality.py",  # PTKT P1: chất lượng tín hiệu + mẫu số độ rộng
            "tests/test_breadth_universe.py",  # PTKT §16: độ rộng trên tập mã thanh khoản
            "tests/test_sr_methods.py",  # PTKT P2b: các cách tìm S/R + script đo
        ]
    else:
        test_paths = ["tests/"]

    started = _time.time()
    # KHÔNG dùng `-v` (19/08): output bị capture rồi mới echo, nên `-v` KHÔNG
    # cho phản hồi tiến độ nào — nó chỉ đẻ ra 1 dòng/test (đo được: 1.596 dòng
    # với --fast, 2.204 dòng với full). Toàn bộ chảy qua _Tee vào run_daily.log
    # và chính là thứ đẩy log qua ngưỡng 5 MB → `_trim_run_log` cắt còn 1 MB,
    # XOÁ MẤT dấu vết pipeline mấy hôm trước (vấp thật 19/08: mất log 18/08 nên
    # không truy được vì sao brief không gửi). `-q` giữ nguyên phần cần đọc:
    # dòng tổng kết + `short test summary info` liệt kê FAILED (ép bằng -r fE).
    cmd = [sys.executable, "-m", "pytest", *test_paths,
           "-q", "--tb=short", "-r", "fE"]
    if getattr(args, "slow", False):
        # Xếp hạng test chậm nhất. Phần lớn thời gian nằm ở test CHẠM DỮ LIỆU
        # THẬT (kho parquet, gọi mạng) — máy có kho đầy đủ chậm hơn CI nhiều
        # lần, nên chỉ đo trên máy thật mới ra đúng thủ phạm.
        cmd.append("--durations=20")
    # encoding tường minh (15/08): thiếu nó, Windows decode cp1252 → gặp byte
    # UTF-8 tiếng Việt trong output pytest là luồng đọc CHẾT giữa chừng và
    # proc.stdout thành None (anh em sinh đôi của bug đã vá trong _run 13/08
    # — quét sót vì cmd_test có lệnh subprocess riêng).
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    proc = _sp.run(cmd, capture_output=True, text=True,
                   encoding="utf-8", errors="replace", env=env)
    elapsed = _time.time() - started
    out_text = proc.stdout or ""
    err_text = proc.stderr or ""

    # Echo output verbatim so user still sees the regular pytest run
    sys.stdout.write(out_text)
    sys.stderr.write(err_text)

    # Parse the last "==== N passed, M failed in Xs ====" summary line
    summary_line = ""
    n_passed = n_failed = n_skipped = n_error = 0
    for line in reversed(out_text.splitlines()):
        if " passed" in line or " failed" in line or " error" in line:
            summary_line = line.strip()
            break
    import re as _re
    if (m := _re.search(r"(\d+)\s+passed", summary_line)):
        n_passed = int(m.group(1))
    if (m := _re.search(r"(\d+)\s+failed", summary_line)):
        n_failed = int(m.group(1))
    if (m := _re.search(r"(\d+)\s+skipped", summary_line)):
        n_skipped = int(m.group(1))
    if (m := _re.search(r"(\d+)\s+error", summary_line)):
        n_error = int(m.group(1))

    status = {
        "ran_at":   _datetime.now().isoformat(),
        "mode":     "fast" if fast else "full",
        "passed":   n_passed,
        "failed":   n_failed,
        "skipped":  n_skipped,
        "errors":   n_error,
        "elapsed_s": round(elapsed, 1),
        "exit_code": proc.returncode,
        "summary":  summary_line,
    }
    out_path = REPO_ROOT / "data_warehouse" / "_meta" / "test_status.json"
    try:
        from vnstock_parquet_io import write_json_atomic
        write_json_atomic(status, out_path)
        print(f"\n[test] status written → {out_path}")
    except OSError as e:
        print(f"[test] could not write status: {e}")

    # Test ĐỎ = fail CỨNG (audit 06/08). Trước đây trả thẳng exit code pytest,
    # mà pytest dùng 1 cho "có test fail" — trong `run.py all` số 1 nghĩa là
    # "cảnh báo, chạy tiếp", nên pipeline đêm vẫn train chiến lược và ĐẨY
    # BRIEF bằng code đang đỏ. Trái hẳn quy ước repo ("badge đỏ = không
    # merge/deploy"). Các mã pytest khác (2 ngắt, 3 lỗi nội bộ, 4 sai tham số,
    # 5 không thu được test nào) cũng là hỏng, không phải "cảnh báo".
    if proc.returncode != 0:
        print(f"[test] ✗ pytest exit={proc.returncode} → fail cứng "
              f"(dừng pipeline)")
        return 2
    return 0


def cmd_dashboard(args) -> int:
    return _run([sys.executable, "-m", "streamlit", "run", "vnstock_dashboard.py"])


def cmd_freefloat(args) -> int:
    """Fetch shareholders() per ticker → compute real freefloat_pct."""
    from vnstock_freefloat import FreefloatUpdater
    updater = FreefloatUpdater(args.warehouse)
    df = updater.run(
        limit=getattr(args, "limit", 0),
        force=getattr(args, "force", False),
        delay=getattr(args, "delay", 0.15),
    )
    return 0 if not df.empty else 1


def cmd_screener(args) -> int:
    """Run vnstock_runner.py to refresh screener signals."""
    return _run([sys.executable, str(REPO_ROOT / "vnstock_runner.py")])


def cmd_foreign_flow(args) -> int:
    """Refresh the FULL-market foreign net-flow per-date cache (NN ròng 1D).

    The brief reads this (vnstock_foreign_flow.load_market_net_1d) instead of the
    Streamlit-only top-100 cache. Best-effort: a network/API miss is a warning,
    not a hard failure.
    """
    days = str(getattr(args, "days", 5) or 5)
    rc = _run([sys.executable, str(REPO_ROOT / "vnstock_foreign_flow.py"),
               "--refresh", "--days", days])
    return 1 if rc != 0 else 0


def cmd_macro(args) -> int:
    """Refresh the macro cache (lãi suất & tỷ giá) — seed/scaffold + auto-fetch FX.

    The brief reads this (vnstock_macro.load_macro) for its "🌐 Vĩ mô" block and
    the macro-pressure sentiment signal. Best-effort: a blocked/failed FX fetch is
    a warning, not a hard failure (the prior cache stays intact). Rates are
    maintained manually via `python vnstock_macro.py --set <key> <value>`.
    """
    rc = _run([sys.executable, str(REPO_ROOT / "vnstock_macro.py"), "--refresh"])
    return 1 if rc != 0 else 0


def cmd_gold(args) -> int:
    """Refresh the international gold-spot cache (display-only, not in the
    macro registry). Best-effort: a blocked fetch keeps the prior cache —
    the scorecard's Vàng proxy just skips missing dates."""
    rc = _run([sys.executable, str(REPO_ROOT / "vnstock_gold.py"), "--refresh"])
    return 1 if rc != 0 else 0


def cmd_horizons(args) -> int:
    """Brief 3 khung — CHẠY BÓNG (P1a, docs/THIET-KE-BRIEF-3-KHUNG.md §3.10).

    Trong pipeline (sau gold, trước allocation): ghi `_meta/horizon_state.json`
    cho phiên phủ — đã có bản live thì no-op (máy chạy sau / laptop "Cập nhật
    còn lại"). Brief CHƯA đọc file này (P1b). Không bao giờ trả 2: lỗi ở đây
    không được chặn brief. Kill-switch: VNSTOCK_HORIZONS_STEP=0.
    Tay: `run.py horizons --show | --backfill [--days N] | --replay | --force |
    --legend [--dry-run]` (1 tin Telegram giải thích từ vựng, P1b-7)."""
    script = str(REPO_ROOT / "vnstock_horizons_state.py")
    if getattr(args, "backfill", False):
        return _run([sys.executable, script, "--backfill",
                     "--days", str(getattr(args, "days", 120) or 120)])
    if getattr(args, "show", False):
        return _run([sys.executable, script, "--show"])
    if getattr(args, "replay", False):
        return _run([sys.executable, script, "--replay"])
    if getattr(args, "legend", False):
        return _run([sys.executable, script, "--legend"]
                    + (["--dry-run"] if getattr(args, "dry_run", False) else []))
    if getattr(args, "dry_run", False):
        print("[horizons] --dry-run chỉ đi với --legend (bước ghi state không có chạy thử)")
        return 2
    cmd = [sys.executable, script, "--update"]
    if getattr(args, "force", False):
        cmd.append("--force")
    return 1 if _run(cmd) != 0 else 0


def cmd_ta_score(args) -> int:
    """Thước đo nhận định kỹ thuật (P0 PTKT, docs/THIET-KE-PHAN-TICH-KY-THUAT.md §14a):
    chấm S1/R1, trigger, Stance, trạng thái horizons, S/R từng mã từ brief_memory.db +
    kho giá ⇒ `_meta/ta_score.json` + bảng. Chạy tay (○, ngoài giờ pipeline); KHÔNG nằm
    trong `all`. `--show` in bản đã ghi; `--backfill` dựng lại ngắn hạn horizons toàn
    lịch sử (đọc mọi mã)."""
    import vnstock_ta_score_io as _io
    argv = ["--warehouse", str(REPO_ROOT / getattr(args, "warehouse", "data_warehouse"))]
    argv += [f for f in ("--show", "--backfill") if getattr(args, f[2:], False)]
    return _io.main(argv)


def cmd_mcp_enrich(args) -> int:
    """Connector MCP (TCBS) cho mã đang giữ + lệnh mở — CHẠY BÓNG (U79 pha 1).

    Trong pipeline: SAU brief (không thể làm chậm/chặn brief), một lượt
    `claude -p` bộ cờ gọn ghi `_meta/mcp_enrich.json` (cp lưu hành vs niêm yết,
    công bố gần nhất). Brief CHƯA đọc file này. Cùng ngày đã có bản ok ⇒ no-op;
    máy không có Claude Code ⇒ bỏ qua. Không bao giờ trả 2.
    Kill-switch: VNSTOCK_MCP_ENRICH=0. Tay: `run.py mcp-enrich --show | --force
    | --dry-run | --tickers SHB GMD`."""
    cmd = [sys.executable, str(REPO_ROOT / "vnstock_mcp_enrich.py")]
    for flag in ("show", "force", "dry_run"):
        if getattr(args, flag, False):
            cmd.append("--" + flag.replace("_", "-"))
    if getattr(args, "tickers", None):
        cmd += ["--tickers", *args.tickers]
    return 1 if _run(cmd) != 0 else 0


def cmd_assets(args) -> int:
    """Kho đa tài sản vàng · dầu · USD (U82, `docs/THIET-KE-DA-TAI-SAN.md`).

    Trong pipeline (sau gold): một lượt nguồn Python (FRED, Yahoo, gold-api, er-api, VCB, SJC,
    vnstock_data) + ước tính trong ngày (USD rộng, WTI giao ngay ≤3 phiên). Nhịp CHÍNH là mỗi
    giờ qua task News Alert (`_assets_hourly`); bước này là lưới khi task giờ không chạy.
    Không bao giờ trả 2. Kill-switch: VNSTOCK_ASSETS=0. Tay: `run.py assets --show |
    --backfill [--with-mcp] | --mcp-backfill [--only KHOÁ,…] | --mcp`."""
    cmd = [sys.executable, str(REPO_ROOT / "vnstock_assets.py")]
    if getattr(args, "show", False):
        cmd.append("--show")
    elif getattr(args, "backfill", False):
        cmd.append("--backfill")
        if getattr(args, "with_mcp", False):
            cmd.append("--with-mcp")
        if getattr(args, "vcb_days", None):
            cmd += ["--vcb-days", str(args.vcb_days)]
        if getattr(args, "steps", None):
            cmd += ["--steps", args.steps]
    elif getattr(args, "mcp_backfill", False):
        cmd.append("--mcp-backfill")
        if getattr(args, "only", None):
            cmd += ["--only", args.only]
    elif getattr(args, "mcp", False):
        cmd.append("--mcp")
    else:
        cmd.append("--refresh")
    return 1 if _run(cmd) != 0 else 0


def cmd_assets_mcp(args) -> int:
    """Lượt MCP Finhay/SSI cho kho tài sản — SAU brief, chỉ khi lượt MCP trước cũ hơn 6 giờ
    (task mỗi giờ đã chạy MCP vào giờ đặt; đây là lưới khi máy tắt đúng giờ đó). Không
    bao giờ trả 2. Kill-switch: VNSTOCK_ASSETS_MCP=0."""
    return 1 if _run([sys.executable, str(REPO_ROOT / "vnstock_assets.py"),
                      "--mcp-stale", str(ASSETS_MCP_STALE_H)]) != 0 else 0


def cmd_futures_foreign(args) -> int:
    """Vị thế ròng khối ngoại trên HĐTL VN30 (U88) — SSI MCP, TRƯỚC brief (brief đọc mục 📑).

    Kho trống ⇒ nạp seed lịch sử trong repo (không tốn MCP); kho đã có phiên phủ ⇒ no-op; còn lại
    một lượt `claude -p` (~5 lượt gọi tool, mỗi hợp đồng đang lưu hành một lượt). Máy không có
    Claude Code ⇒ bỏ qua. Không bao giờ trả 2: lỗi ở đây không được chặn brief (brief ghi rõ
    "chưa lấy được số phiên …"). Kill-switch: VNSTOCK_FUTURES_FOREIGN=0.
    Tay: `run.py futures-foreign --show | --seed | --force | --dry-run`."""
    cmd = [sys.executable, str(REPO_ROOT / "vnstock_futures_foreign.py")]
    for flag in ("show", "seed", "dry_run"):
        if getattr(args, flag, False):
            return 1 if _run(cmd + ["--" + flag.replace("_", "-")]) != 0 else 0
    cmd.append("--force" if getattr(args, "force", False) else "--refresh")
    return 1 if _run(cmd) != 0 else 0


def cmd_exchange_status(args) -> int:
    """Cờ của Sở (cảnh báo, hạn chế, tạm ngưng) cho mã đang giữ + theo dõi, một lượt DNSE MCP.

    Trong pipeline: TRƯỚC `holdings-note` (tin tối đọc kết quả). No-op tới khi `--probe` đạt một lần.
    Không bao giờ trả 2. Kill-switch: VNSTOCK_EXCHANGE_STATUS=0.
    Tay: `run.py exchange-status --probe | --show | --force | --dry-run`."""
    return _connector_step(args, "vnstock_exchange_status.py")


def cmd_holdings_feed(args) -> int:
    """Hạn quyền mua và người nội bộ đăng ký BÁN của mã đang giữ, một lượt SSI MCP.

    Trong pipeline: TRƯỚC `holdings-note` (tin tối đọc kết quả). No-op tới khi `--probe` đạt một lần.
    Không bao giờ trả 2. Kill-switch: VNSTOCK_HOLDINGS_FEED=0.
    Tay: `run.py holdings-feed --probe | --show | --force | --dry-run`."""
    return _connector_step(args, "vnstock_holdings_feed.py")


def _connector_step(args, script: str) -> int:
    """Chạy `script` ở tiến trình con với cờ tay người dùng chọn, không chọn thì lượt đêm (`--refresh`)."""
    flag = next((f for f in ("probe", "show", "force", "dry_run") if getattr(args, f, False)), "refresh")
    return 1 if _run([sys.executable, str(REPO_ROOT / script), "--" + flag.replace("_", "-")]) != 0 else 0


ASSETS_MCP_STALE_H = 6
ASSETS_HOURLY_TIMEOUT_S = 360      # task News Alert có trần 15 phút — chừa chỗ cho tin


def _assets_hourly() -> None:
    """Kho tài sản MỖI GIỜ, ghép vào task News Alert (chuẩn user 09/10: số quốc tế phải có
    trong ngày). Tiến trình con có trần riêng: lỗi/treo ở đây không đụng exit code của tin."""
    for env in ("VNSTOCK_ASSETS", "VNSTOCK_ASSETS_HOURLY"):
        if (os.environ.get(env) or "1").strip().lower() in _BRIEF_OFF:
            return
    try:
        subprocess.run([sys.executable, str(REPO_ROOT / "vnstock_assets.py"), "--hourly"],
                       cwd=str(REPO_ROOT), timeout=ASSETS_HOURLY_TIMEOUT_S, check=False)
    except Exception as e:                                        # noqa: BLE001
        print(f"[assets] ⚠ lượt mỗi giờ lỗi: {type(e).__name__}: {e}")


def cmd_rates_weekly(args) -> int:
    """Đẩy tóm tắt tuần lãi suất & tiền tệ lên Telegram (render từ cache sẵn
    có — zero fetch). Cadence TUẦN (chạy tay / lịch riêng sau khi cả 3 nguồn
    LNH publish); KHÔNG vào brief 2×/ngày."""
    try:
        from vnstock_telegram import push_rates_weekly
        res = push_rates_weekly()
    except Exception as e:                                    # noqa
        print(f"❌ {e}")
        return 1
    if res.get("ok"):
        print("✅ Đã đẩy tóm tắt tuần lãi suất lên Telegram.")
        return 0
    print(f"⚠️ Không đẩy được: {res.get('error', res)}")
    return 1


def cmd_allocation(args) -> int:
    """Refresh the asset-allocation band (B0-B4) from existing caches, then
    the retrospective scorecard (both zero LLM).

    vnstock_allocation reads regime/sentiment/breadth/macro caches, applies
    hysteresis + report tilt, persists state + per-day history; the scorecard
    re-marks completed monthly periods + the report-source log. Best-effort:
    missing inputs keep the previous state intact.
    """
    rc = _run([sys.executable, str(REPO_ROOT / "vnstock_allocation.py"),
               "--refresh"])
    _run([sys.executable, str(REPO_ROOT / "vnstock_scorecard.py"), "--refresh"])
    return 1 if rc != 0 else 0


def cmd_train(args) -> int:
    """Vòng train hàng ngày (vnstock_train --once): auto-score brief cũ +
    few-shot pool → strategy loop (tune/revise theo rule, gate validation 🧪
    + Bonferroni, decay check) → reconcile. User chốt 20/07 đưa vào pipeline
    thay vì task riêng (pending #1 từ 27/04 đóng): chạy SAU audit (rec vừa
    đóng → strategy health có số mới) trên kho vừa sync = data tươi nhất.
    Phần nặng là backtest full VN30 (~5-15 phút) + vài call LLM/ngày.
    Best-effort: lỗi → warning, không chặn pipeline.

    `--tier both` (user chốt 13/08 "theo dõi cả ngắn/dài"): đêm nào cũng tune
    CẢ tầng 5 phiên lẫn tầng vị thế 20 phiên. Sau khi nâng sàn bằng chứng lên
    30 lệnh, đây là con đường duy nhất để hai tầng tự tìm ứng viên đạt chuẩn
    và mở lại mục khuyến nghị trong brief. Chi phí thêm ~5-15 phút/đêm
    (backtest lookback 730 ngày của tầng vị thế).
    """
    rc = _run([sys.executable, str(REPO_ROOT / "vnstock_train.py"),
               "--once", "--tier", "both"])
    return 1 if rc != 0 else 0


def cmd_reflection(args) -> int:
    """Rút bài học từ rec vừa đóng / kỳ band vừa khép (vnstock_reflection).

    1 call LLM ngắn mỗi outcome mới (trần 3/lượt) → bài học 2-4 câu được bơm
    vào prompt brief sau. Best-effort: không key/không outcome mới = no-op.
    Chạy SAU audit vì reconciler vừa đóng rec xong là lúc có outcome mới.
    """
    rc = _run([sys.executable, str(REPO_ROOT / "vnstock_reflection.py"),
               "--refresh"])
    return 1 if rc != 0 else 0


def cmd_telegram(args) -> int:
    """Push Telegram notifications (test / morning / close / chats)."""
    try:
        import vnstock_telegram as _tg
    except ImportError as e:
        print(f"[telegram] cannot import vnstock_telegram: {e}")
        return 1

    action = args.action
    try:
        channel = getattr(args, "channel", None)
        if action == "test":
            resp = _tg.push_test(channel=channel)
            print(f"[telegram] test sent{' (kênh ' + channel + ')' if channel else ''} — "
                  f"message_id={resp.get('result',{}).get('message_id')}")
        elif action == "chats":
            print(f"[telegram] bot: {_tg.bot_identity(channel=channel)}"
                  f"{' — kênh ' + channel if channel else ' — kênh mặc định'}")
            chats = _tg.find_chats(channel=channel)
            if not chats:
                print("[telegram] bot chưa thấy chat nào trong 24h qua — thêm bot vào "
                      "group rồi gõ /start@<tên_bot> trong group, chạy lại lệnh này")
            for c in chats:
                print(f"[telegram] {c['type']:<10} {c['id']:>16}  {c['name']}")
            if chats:
                env = ("TELEGRAM_" + channel.upper() + "_CHAT_ID") if channel \
                    else "TELEGRAM_CHAT_ID"
                print(f"[telegram] → chép id (cả dấu -) của group vào {env} trong .env")
        elif action == "morning":
            resp = _tg.push_morning_brief()
            if resp.get("no_brief"):
                print("[telegram] ⚠️ không có brief sáng — chỉ gửi được thông báo")
                return 1
            print(f"[telegram] morning brief sent — message_id={resp.get('result',{}).get('message_id')}")
        elif action == "close":
            # VẾT 19/08 — cửa gửi này GHI marker nhưng KHÔNG ĐỌC nó, và cũng
            # không có cửa gác giờ. Hai cách hỏng, cả hai đều âm thầm:
            #   • gõ hai lần  → hai brief chiều cho cùng một phiên;
            #   • gõ trước 15:00 ngày làm việc → marker được đóng dấu, làm CÂM
            #     brief của task 18:00 cùng phiên (mất hẳn brief hôm đó).
            # Nay đi qua ĐÚNG cửa gác của `cmd_brief` (`_should_push_close`:
            # kill-switch → giờ → marker). Muốn cố tình vượt thì `--force`,
            # có in cảnh báo — ép gửi vẫn phải là hành động CÓ Ý THỨC.
            marker = _brief_push_marker(args)
            ok, why = _should_push_close(_datetime.now(), marker)
            if not ok and not getattr(args, "force", False):
                print(f"[telegram] bỏ qua: {why}")
                print("[telegram]   (chắc chắn muốn gửi thì thêm --force)")
                return 0
            if not ok:
                print(f"[telegram] ⚠️ --force: bỏ qua cửa gác ({why})")
            resp, engine = _send_close_brief(args)
            if resp.get("no_brief"):
                print("[telegram] ⚠️ không có brief — chỉ gửi được thông báo, chưa đóng dấu "
                      "phiên: chạy lại được")
                return 1
            print(f"[telegram] close brief sent — message_id="
                  f"{resp.get('result',{}).get('message_id')} · engine={engine}")
            # Lệnh tay cũng tính "phiên này đã có brief" — pipeline chạy
            # sau đó khỏi bắn trùng (bất biến một-brief-mỗi-phiên, 15/08)
            _write_close_marker(args, engine=engine,
                                agent=getattr(args, "brief_agent", None),
                                note=getattr(args, "claude_error", None))
            _mark_brief_sent(args)
        else:
            print(f"[telegram] unknown action: {action}")
            return 1
        return 0
    except RuntimeError as e:
        print(f"[telegram] ❌ {e}")
        return 1
    except Exception as e:
        print(f"[telegram] ❌ {type(e).__name__}: {e}")
        return 1


def cmd_news(args) -> int:
    """Refresh news cache + score sentiment.

    Populates the news-sentiment cache the brief's "Tâm lý thị trường" block
    reads (the 7th signal). Safe to schedule daily before the close brief.
    Also called internally by cmd_all; uses getattr so extra args are optional.
    """
    try:
        import vnstock_news as _news
        import vnstock_sentiment as _snt
    except ImportError as e:
        print(f"[news] cannot import: {e}")
        return 1

    # Load .env so provider keys (GROQ/CEREBRAS/OPENROUTER) are available.
    try:
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).parent / ".env", override=False)
    except Exception:
        pass

    # Tin theo mã hỏng/rỗng không được kéo theo tin thị trường: thế hệ 6 luôn trả 0 tin theo mã,
    # bản cũ `return` ở đó nên RSS không bao giờ được làm mới trong pipeline.
    rc = 0
    try:
        _score_ticker_news(args, _news, _snt)
    except Exception as e:
        print(f"[news] ⚠ tin theo mã lỗi: {type(e).__name__}: {e}")
        rc = 1

    # Broad economic/political news via RSS (market-moving macro/geopolitics) —
    # separate from the per-ticker news above. Best-effort; the brief's
    # "📰 Tin kinh tế/chính trị" block + LLM impact read this cache.
    if not getattr(args, "no_refresh", False):
        try:
            import vnstock_news_feeds as _nf
            items = _nf.refresh(analyze=not getattr(args, "no_score", False))
            n_an = sum(1 for it in items if it.get("_impact"))
            print(f"[news] market feeds (RSS): {len(items)} tin liên quan, "
                  f"{n_an} đã phân tích tác động")
        except Exception as e:
            print(f"[news] market feeds skipped: {type(e).__name__}: {e}")
            rc = 1
    return rc


def _score_ticker_news(args, _news, _snt) -> None:
    """Tin theo mã: làm mới cache → chấm sentiment → in tổng hợp 7 ngày."""
    # 1. Refresh (or load) news
    if getattr(args, "no_refresh", False):
        news = _news.load_news_cache()
        print(f"[news] loaded {len(news)} cached articles")
    else:
        print("[news] refreshing news cache…")
        news = _news.refresh_news()
        print(f"[news] fetched {len(news)} articles")

    if not news:
        print("[news] no articles — nothing to score")
        return

    # 2. Score sentiment
    if getattr(args, "no_score", False):
        print("[news] skip scoring (--no-score)")
        return

    provider = _snt.available_provider() or _snt.cli_engine_label()
    if not provider:
        print("[news] ⚠ chưa có provider key (GEMINI/GROQ) và engine Claude chưa bật "
              "(VNSTOCK_NEWS_ENGINE/VNSTOCK_LLM_ENGINE=claude) — bỏ qua chấm điểm")
        return

    before = _snt.scored_count(news)
    print(f"[news] scoring sentiment via {provider}… ({before}/{len(news)} đã có)")
    _snt.score_news_batch(news)
    after = _snt.scored_count(news)
    print(f"[news] scored {after - before} mới (tổng {after}/{len(news)})")

    # 3. Market-wide aggregate (what the brief will show)
    _snt.attach_sentiments(news)
    agg = _snt.market_news_sentiment(news, days=7)
    if agg:
        print(f"[news] tâm lý 7N: {agg['pos_pct']:.0f}% tích cực / "
              f"{agg['neg_pct']:.0f}% tiêu cực "
              f"(net {agg['net_pct']:+.0f}, {agg['total']} tin)")


def cmd_news_alert(args) -> int:
    """Cảnh báo TIN QUAN TRỌNG theo giờ → Telegram (#31, 02/10). Task
    'VnStock News Alert' gọi mỗi giờ 24/7 trên 💻 laptop (từ 11/11); KHÔNG nằm
    trong `all`. Không tin mới ⇒ im lặng, không gọi LLM. Exit 0/1 — không bao
    giờ 2 (một feed ốm không được làm task báo fail cứng)."""
    try:
        import vnstock_news_alert as _na
    except ImportError as e:
        print(f"[news-alert] cannot import: {e}")
        return 1
    only = [k for k in (getattr(args, "sources", None) or "").split(",") if k.strip()] or None
    if getattr(args, "list_sources", False):
        _na.print_sources(_na.enabled_sources(only))
        return 0
    if getattr(args, "diag_url", None):
        return _na.diag_url(args.diag_url)
    if getattr(args, "diag", False):
        return _na.diag_sources(_na.enabled_sources(only))
    if getattr(args, "recheck_sent", None):
        return _na.recheck_sent(args.recheck_sent)
    rc = _na.run(dry_run=getattr(args, "dry_run", False),
                 force=getattr(args, "force", False),
                 min_score=getattr(args, "min_score", None),
                 window_h=getattr(args, "window_h", None),
                 max_send=getattr(args, "max_send", None),
                 engine=getattr(args, "engine", None),
                 sources=_na.enabled_sources(only) if only else None)
    if not getattr(args, "dry_run", False) and not only:
        _assets_hourly()                    # kho tài sản theo giờ (U82) — không đổi rc của tin
        try:                                # đêm qua sync/brief có tới kho chung không (23/12)
            import vnstock_ops_alerts as _ops
            _ops.run_watchdog(REPO_ROOT / getattr(args, "warehouse", "data_warehouse") / "_meta")
        except Exception as e:
            print(f"[ops-alert] ⚠ đèn canh lỗi: {type(e).__name__}: {e}")
    return rc


def _weekend_steps(args) -> "list[tuple[str, list]]":
    """3 việc cuối tuần gộp 1 task (user chốt 29/07 — trước là 3 task lẻ
    T7/CN/T2 sáng). Thứ tự: nhẹ → nặng; các bước ĐỘC LẬP nhau nên lỗi bước
    nào ghi cảnh báo rồi vẫn chạy tiếp (khác `all` — dừng khi fail cứng).
    LƯU Ý fundamentals PHẢI có --force (không có = incremental skip mã đã
    có → task tuần thành no-op, bug 2026-07-10)."""
    wh = getattr(args, "warehouse", "data_warehouse")
    py = sys.executable
    return [
        # models đứng ĐẦU: nhẹ nhất (~10 call thử) và là thứ duy nhất trong
        # nhóm này có thể phát hiện "ladder sắp chết" — chạy trước để dù các
        # bước nặng phía sau lỗi thì cảnh báo model vẫn kịp gửi.
        ("models",       [py, str(REPO_ROOT / "run.py"), "--warehouse", wh,
                          "models", "--eval"]),
        ("rates-weekly", [py, str(REPO_ROOT / "run.py"), "--warehouse", wh,
                          "rates-weekly"]),
        ("vietstock",    [py, str(REPO_ROOT / "run.py"), "--warehouse", wh,
                          "vietstock", "--bulk", "--register"]),
        ("fundamentals", [py, str(REPO_ROOT / "vnstock_fundamental_updater.py"),
                          "--force", "--workers", "4", "--delay", "1"]),
    ]


def cmd_models(args) -> int:
    """Theo dõi ladder model LLM: probe slug đang dùng + diff danh mục provider
    với tuần trước (vnstock_model_watch). Ghi _meta/model_status.json cho badge
    sidebar. Exit 0 xanh · 1 có model đang dùng biến mất khỏi danh mục · 2 có
    slug chết."""
    from vnstock_model_watch import main as watch_main

    argv = []
    if getattr(args, "eval", False):
        argv.append("--eval")
    if getattr(args, "json", False):
        argv.append("--json")
    return watch_main(argv)


def cmd_weekend(args) -> int:
    """models (model watch + eval, đứng đầu — xem _weekend_steps) →
    rates-weekly (render cache → Telegram) → vietstock corp actions →
    fundamentals (để cuối). Chạy 09:00 T7; máy tắt thì
    StartWhenAvailable chạy lúc mở máy sớm nhất cuối tuần.

    Thế hệ 6 (đo 14/11): fundamentals đủ kho ≈ 5 giờ > trần 180′ ⇒ task bị cắt giữa
    bước này (`LastTaskResult 267014`, không có dòng `weekend → exit`) là BÌNH THƯỜNG:
    updater chạy mã lâu chưa kiểm trước nên tuần sau đi tiếp phần còn lại. Badge
    doctor `fundamentals` réo khi >10% kho bị bỏ quên quá 21 ngày.
    `fundamentals exit 3` = updater DỪNG lượt vì nguồn câm (chuỗi mã rỗng + mã đối chứng VCB/FPT
    rỗng hai lần liền, đuôi lượt một vòng — vết 21/11) hoặc từ chối 429 mọi mã / khoá FHSC hết hạn (27/12); doctor réo kèm loại lỗi nguồn, xem
    `_meta/fundamentals_run.json`."""
    worst = 0
    for name, cmd in _weekend_steps(args):
        print(f"\n=== run.py weekend :: {name} ===")
        rc = _run(cmd)
        if rc != 0:
            worst = max(worst, 1 if rc == 1 else 2)
            print(f"[run.py] weekend :: {name} exit {rc} — ghi nhận, chạy tiếp")
    return worst


def _catchup_cmd(args) -> list:
    """Lệnh chạy bù cơ bản: đúng lệnh bước `fundamentals` của T7 + `--min-age-days 7` ⇒ chỉ
    hỏi mã chưa được kiểm trong tuần (mã T7 vừa kiểm thì bỏ qua). Lấy từ `_weekend_steps`
    để hai nơi luôn cùng nhịp `--workers` / `--delay`."""
    return list(dict(_weekend_steps(args))["fundamentals"]) + ["--min-age-days", "7"]


def cmd_fundamentals_catchup(args) -> int:
    """Chạy bù cơ bản — task 'VnStock Fundamentals Catchup' sáng CN (01/12).

    Vì sao: lượt T7 hay khởi động muộn (máy tắt lúc 09:00 ⇒ chạy bù buổi tối) mà nguồn ngừng
    trả số quanh nửa đêm (21/11 + 28/11: `SourceError/VNSTOCK_SOURCE_UNAVAILABLE` từ ~00:00,
    updater tự dừng lượt — exit 3) ⇒ mỗi tuần chỉ phủ ~700/1.754 mã. Sáng CN làm tiếp phần còn
    lại, ban ngày. T7 đã phủ đủ thì lượt này gần như không có gì để hỏi. Hai lượt bật cùng
    lúc (máy tắt cả cuối tuần) ⇒ updater tự bỏ qua lượt đến sau (`_other_run_active`).
    Mã thoát = mã của updater (0 ok · 3 dừng vì nguồn câm hoặc từ chối 429)."""
    print("\n=== run.py fundamentals-catchup ===")
    if _weekday() < 5:
        # CN tắt máy, thứ Hai bật ⇒ StartWhenAvailable chạy bù task CN đè lên Daily 18:00 và
        # tranh hạn mức nguồn với bước `sync` (review 01/12). Ngày thường: bỏ qua.
        print("[fundamentals-catchup] hôm nay không phải T7/CN — bỏ qua (tránh tranh hạn mức "
              "với pipeline tối). Chạy tay: python vnstock_fundamental_updater.py --force "
              "--workers 4 --delay 1 --min-age-days 7")
        return 0
    return _run(_catchup_cmd(args))


def _weekday() -> int:
    """0 = thứ Hai … 6 = CN (giờ máy). Tách ra để test giả được ngày."""
    return _datetime.now().weekday()


def _brief_push_marker(args) -> Path:
    """File đánh dấu đã đẩy brief chiều cho phiên nào — chống gửi trùng khi
    pipeline chạy lại trong ngày (run_daily.bat tay + task 18:00)."""
    return (REPO_ROOT / getattr(args, "warehouse", "data_warehouse")
            / "_meta" / "brief_push.json")


def _write_close_marker(args, engine: "str | None" = None,
                        agent: "str | None" = None,
                        note: "str | None" = None) -> None:
    """Ghi "phiên này đã có brief chiều" (theo NGÀY PHIÊN, atomic).

    `engine` (30/09): bản đã gửi do engine nào viết — "claude" (Claude Code
    headless), "claude-file" (chữ nạp từ file, skill /brief-close),
    "ladder" (agent free như cũ, kể cả khi rơi về từ claude). `agent` = tên
    agent/model thật đã viết; `note` = lý do Claude rơi về ladder
    (`claude_error`). Marker đi Dropbox ⇒ máy kia (và doctor) đọc được lý do
    mà không cần mở `run_daily.log` của desktop. `machine` như
    `_note_brief_skipped`.

    Dùng chung cho bước pipeline LẪN lệnh tay `telegram close` — bất biến
    một-brief-mỗi-phiên không phân biệt đường gửi (ca thật 15/08: user gửi
    tay thành công, nhưng lệnh tay không ghi marker → chạy `all` ngay sau
    đó là Telegram nhận brief TRÙNG cùng phiên). Best-effort."""
    import os as _os
    marker = _brief_push_marker(args)
    try:
        old = json.loads(marker.read_text(encoding="utf-8"))
        old = old if isinstance(old, dict) else {}
    except (OSError, ValueError):
        old = {}
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        tmp = marker.with_suffix(f".{_os.getpid()}.tmp")
        payload = {"close": _close_session_date(_datetime.now()).isoformat()}
        # Số PHIÊN liền brief rơi về ladder vì Claude lỗi (doctor đỏ ở 3). Đếm ở đây chứ không
        # ở sổ LLM: sổ đó gộp cả lượt của laptop.
        if engine == "ladder" and note:
            streak = int(old.get("claude_fail_streak") or 0)
            payload["claude_fail_streak"] = (max(streak, 1) if old.get("close") == payload["close"]
                                             else streak + 1)
        if engine:
            payload["engine"] = engine
        if agent:
            payload["agent"] = agent
        if note:
            payload["claude_error"] = str(note)[:200]
        try:
            from vnstock_rollup import get_hostname
            payload["machine"] = get_hostname()
        except Exception:
            payload["machine"] = _os.environ.get("COMPUTERNAME") or "?"
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        _os.replace(str(tmp), str(marker))
    except Exception:
        pass


# Giá trị TẮT của cờ brief — PHẢI KHỚP `vnstock_doctor._OFF_VALUES` (có test
# canh): badge Kill-switch và badge Phát-tối đọc cùng một chữ với cmd_brief.
_BRIEF_OFF = ("0", "false", "off", "no")


def _note_brief_skipped(args, reason: str) -> None:
    """Ghi vào marker DÙNG CHUNG rằng máy này ĐÃ CỐ Ý bỏ brief phiên này.

    `.env` không đồng bộ giữa hai máy (CODE đi bằng git, kho đi bằng Dropbox)
    nên badge doctor ở máy kia không thể biết cờ tắt ở đây — chỉ marker trong
    kho nói được. KHÔNG đụng "close" (cửa `_should_push_close` vẫn cho gửi
    tay). Best-effort."""
    import os as _os
    marker = _brief_push_marker(args)
    try:
        try:
            old = json.loads(marker.read_text(encoding="utf-8"))
        except Exception:
            old = {}
        if not isinstance(old, dict):
            old = {}
        try:
            from vnstock_rollup import get_hostname
            machine = get_hostname()
        except Exception:
            machine = _os.environ.get("COMPUTERNAME") or "?"
        now = _datetime.now()
        old["skipped"] = {"session": _close_session_date(now).isoformat(),
                          "reason": reason, "machine": machine,
                          "at": now.isoformat(timespec="seconds")}
        marker.parent.mkdir(parents=True, exist_ok=True)
        tmp = marker.with_suffix(f".{_os.getpid()}.tmp")
        tmp.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
        _os.replace(str(tmp), str(marker))
    except Exception:
        pass


def _close_session_date(now) -> "date":
    """Phiên mà brief chiều tại thời điểm `now` nói về = PHIÊN PHỦ
    (`vnstock_rollup.session_covered_at`, cùng luật với cửa `--skip-if-done`
    từ 16/09): T2-T6 từ 15:05 là hôm nay, TRƯỚC 15:05 là phiên trước, T7/CN
    là thứ 6 vừa rồi. Bản cũ lấy NGÀY LỊCH: đêm 28/09 pipeline khởi động
    21:15, sync 121′ (VCI ốm), tới bước brief lúc 00:13 T3 → tính là "phiên
    29/09", cửa dưới chặn như chạy bù sáng → brief T2 mất (`brief 0s` trong
    `⏱ TỔNG`), và nếu không chặn thì marker ghi 29/09 làm brief T3 tối đó bị
    coi là trùng. Ngày lễ giữa tuần chưa phân biệt được — chấp nhận."""
    try:
        from vnstock_rollup import session_covered_at
        return session_covered_at(now)
    except Exception:                          # rollup hỏng thì giữ luật cũ
        d = now.date()
        if d.weekday() == 5:                   # thứ 7
            return d - _timedelta(days=1)
        if d.weekday() == 6:                   # chủ nhật
            return d - _timedelta(days=2)
        return d


_CLOSE_CUTOFF = _dt_time(15, 5)   # = vnstock_rollup._SESSION_CLOSE_CUTOFF


def _should_push_close(now, marker: Path, started=None) -> "tuple[bool, str]":
    """(có nên đẩy brief chiều không, lý do khi KHÔNG).

    `started` = lúc lượt pipeline này KHỞI ĐỘNG (cmd_all gắn vào
    `args.pipeline_started`). Lượt khởi động TRONG ngày phiên mà tràn qua nửa
    đêm (28/09: 21:15 → brief 00:13) vẫn được đẩy; chạy bù sáng hôm sau
    (StartWhenAvailable 08:20) và lệnh tay không biết giờ khởi động thì chặn
    như cũ — không bắn brief chiều cũ lúc 8h sáng (user chốt 15/08).

    Bất biến (đổi 15/08, user chốt): MỘT brief chiều cho mỗi PHIÊN giao dịch.
    - NGÀY LÀM VIỆC trước 15:00: KHÔNG — phiên hôm nay chưa đóng; đây cũng là
      lưới đỡ cho StartWhenAvailable (máy tắt 18:00 → chạy bù sáng hôm sau
      không được bắn brief chiều CŨ lúc 8h sáng).
    - T7/CN: gửi GIỜ NÀO CŨNG ĐƯỢC — cuối tuần không có phiên mới, brief nói
      về phiên thứ 6 và dữ liệu không thể tươi hơn. (Trước 15/08 chặn cứng
      <15:00 mọi ngày → brief chiều thứ 6 MẤT VĨNH VIỄN mỗi khi máy tắt tối
      thứ 6: chạy bù T7/CN bị chặn, sang T2 đã thành phiên khác.)
    - Marker ghi ĐÃ đẩy cho PHIÊN này (theo ngày phiên, không phải ngày gửi):
      KHÔNG — chống gửi trùng, kể cả chạy cả T7 lẫn CN.
    """
    sess_d = _close_session_date(now)
    if now.weekday() < 5 and now.time() < _CLOSE_CUTOFF:
        same_night = started is not None and started.date() == sess_d
        if not same_night:
            return False, (f"chưa tới 15:05 (hiện {now.strftime('%H:%M')}) — "
                           "không đẩy brief chiều cũ (run-on-boot bù sáng hôm sau)")
    sess = sess_d.isoformat()
    try:
        if json.loads(marker.read_text(encoding="utf-8")).get("close") == sess:
            return False, (f"đã đẩy brief chiều cho phiên {sess} rồi (marker) "
                           "— tránh gửi trùng")
    except Exception:
        pass
    return True, ""


def cmd_holdings_note(args) -> int:
    """Tin tối danh mục (`vnstock_holdings_note`): một tin mỗi PHIÊN PHỦ, theo dấu riêng.

    KHÔNG qua cửa `_should_push_close`: chạy bù sáng hôm sau vẫn gửi (mức cắt lỗ bị thủng thì muộn
    còn hơn không, tin ghi rõ phiên). Giá phiên chưa chốt (🧩 giữa ngày) thì module tự bỏ qua, không
    đóng dấu; lượt CÓ sync của chính phiên đó mà vẫn chưa chốt thì không còn lượt nào gửi hộ ⇒
    `args.note_lost`. Telegram từ chối ⇒ ngoại lệ bay lên `cmd_all`. Cả hai: `_note_lost_alert`.
    Kill-switch: VNSTOCK_HOLDINGS_NOTE=0."""
    import vnstock_holdings_note as _hn
    now, warehouse = _datetime.now(), REPO_ROOT / getattr(args, "warehouse", "data_warehouse")
    session, started = _close_session_date(now), getattr(args, "pipeline_started", None)
    status = _hn.run(warehouse, session, now, dry_run=getattr(args, "dry_run", False),
                     force=getattr(args, "force", False))
    if (status == "not_final" and started and not getattr(args, "no_sync", False)
            and _close_session_date(started) == session):
        from vnstock_rollup import why_prices_not_final
        args.note_lost = why_prices_not_final(warehouse, session)
        return 1
    return 1 if status == "sent_unmarked" else 0


def cmd_brief(args) -> int:
    """Bước CUỐI pipeline đêm (user chốt 29/07 — trước đây chạy brief tay):
    sinh brief CHIỀU + đẩy Telegram (vnstock_telegram.push_close_brief →
    generate_brief với ladder điểm [7], agent chính Gemini). Best-effort:
    lỗi → exit 1 (cảnh báo pipeline), KHÔNG fail cứng — trường hợp mọi agent
    chết đã có alert "LLM ladder DOWN" riêng báo tận Telegram.
    Kill-switch theo nếp repo: VNSTOCK_PIPELINE_BRIEF=0. Brief SÁNG không
    nằm ở đây (pipeline chạy 18:00) — cần thì đặt task riêng ~11:35 gọi
    `run.py telegram morning`."""
    import os as _os
    if (_os.environ.get("VNSTOCK_PIPELINE_BRIEF") or "1").strip().lower() in _BRIEF_OFF:
        print("[brief] VNSTOCK_PIPELINE_BRIEF=0 — bỏ qua bước brief")
        _note_brief_skipped(args, "VNSTOCK_PIPELINE_BRIEF=0")
        return 0
    if getattr(args, "export_pack", False):
        # Chỉ xuất gói (ctx+prompt) cho skill /brief-close hoặc Routine cloud —
        # KHÔNG gửi gì, KHÔNG đụng marker; cửa gác giờ không áp cho việc này.
        try:
            import vnstock_brief_pack as _bp
            pack = _bp.build_pack("afternoon")
            out = _bp.write_pack(pack, _bp.pack_path(
                getattr(args, "warehouse", "data_warehouse")))
            print(f"[brief] 📦 pack phiên {pack['session']} → {out} "
                  f"({len(pack['prompt']):,} ký tự prompt)")
            return 0
        except Exception as e:
            print(f"[brief] ❌ export pack: {type(e).__name__}: {str(e)[:160]}")
            return 1
    marker = _brief_push_marker(args)
    ok, why = _should_push_close(_datetime.now(), marker,
                                 started=getattr(args, "pipeline_started", None))
    if not ok and not getattr(args, "force", False):
        print(f"[brief] bỏ qua: {why}")
        _note_catchup_skip(args, marker)
        if getattr(args, "from_file", None):
            print("[brief]   (đường B: cố ý gửi trùng/gửi lại thì thêm --force)")
        return 0
    if not ok:
        # Đường B thay bản ladder tối nay / gửi lại sau khi Telegram lỗi —
        # cùng nếp `telegram close --force`: vượt cửa là hành động CÓ Ý THỨC.
        print(f"[brief] ⚠️ --force: bỏ qua cửa gác ({why})")
    try:
        resp, engine = _send_close_brief(args)
        if (resp or {}).get("no_brief"):
            print("[brief] ❌ không agent nào viết được brief — đã gửi thông báo, chưa đóng dấu "
                  "phiên: chạy lại `python run.py brief` là gửi được")
            return 1
        mid = (resp or {}).get("result", {}).get("message_id")
        print(f"[brief] close brief sent — message_id={mid} · engine={engine}"
              f" · agent={getattr(args, 'brief_agent', None) or '?'}")
    except Exception as e:
        print(f"[brief] ❌ {type(e).__name__}: {str(e)[:160]}")
        import traceback
        traceback.print_exc()
        args.brief_crash = e                # cmd_all báo cuối phát — không thì tối đó im lặng
        return 1
    _write_close_marker(args, engine=engine,
                        agent=getattr(args, "brief_agent", None),
                        note=getattr(args, "claude_error", None))
    _mark_brief_sent(args)
    return 0


def _note_catchup_skip(args, marker: Path) -> None:
    """Pipeline chạy bù buổi sáng không gửi brief của phiên trước (theo thiết kế) — ghi vào marker
    chung để doctor/đèn canh không kể nó là "brief mất"."""
    now = _datetime.now()
    # --no-sync = nút "Cập nhật còn lại" bấm tay, không phải chạy bù: ghi ở đây sẽ xoá dấu vết
    # brief tối qua mất thật.
    if (getattr(args, "pipeline_started", None) is None or getattr(args, "no_sync", False)
            or now.weekday() >= 5
            or now.time() >= _CLOSE_CUTOFF):
        return
    try:
        if json.loads(marker.read_text(encoding="utf-8")).get("close") \
                == _close_session_date(now).isoformat():
            return
    except (OSError, ValueError, AttributeError):
        pass
    _note_brief_skipped(args, "chạy bù sáng, không gửi brief cũ")


def _mark_brief_sent(args) -> None:
    """Đánh dấu `briefs.sent` cho bản vừa gửi (`args.brief_id`, do `_send_close_brief`
    gắn) — thước đo P0 PTKT chấm riêng "bản đã gửi". Gọi SAU khi gửi + ghi marker;
    lỗi ghi sổ chỉ in cảnh báo, không bao giờ chặn đường gửi. Sổ chưa có ⇒ bỏ (không
    để sqlite đẻ DB rỗng)."""
    bid = getattr(args, "brief_id", None)
    if not bid:
        return
    try:
        import vnstock_memory as _mem
        if Path(_mem.DB_PATH).exists():
            _mem.mark_sent(int(bid))
    except Exception as e:
        print(f"[brief] ⚠️ không ghi được cờ đã gửi cho brief #{bid}: "
              f"{type(e).__name__}: {str(e)[:120]}")


def _brief_engine(args) -> str:
    """Engine viết thân brief: cờ `--engine` > env VNSTOCK_BRIEF_ENGINE >
    ladder. `cmd_all` không có cờ → theo env (.env của máy chạy pipeline)."""
    import vnstock_brief_pack as _bp
    flag = (getattr(args, "engine", None) or "").strip().lower()
    return flag if flag in _bp.ENGINES else _bp.engine_from_env()


def _send_close_brief(args) -> "tuple[dict, str]":
    """Gửi brief chiều theo engine đã chọn; trả (resp Telegram, engine thật
    đã dùng). Đường Claude LỖI ở bất kỳ khâu nào (không CLI, timeout, trắng,
    guard dọn sạch) ⇒ in lý do rồi RƠI VỀ ladder — brief luôn đi, đêm nào
    Claude chết thì đọc `[brief] ⏱ claude-cli` trong log là biết."""
    import vnstock_telegram as _tg
    from_file = getattr(args, "from_file", None)
    if from_file:
        return _close_brief_from_file(args, from_file)
    engine = _brief_engine(args)
    if engine == "claude":
        resp = _close_brief_via_claude(args)
        if resp is not None:
            return resp, "claude"
        print("[brief] ↩ rơi về ladder agent free")
    err = getattr(args, "claude_error", None)
    resp = _tg.push_close_brief(**({"claude_error": err} if err else {}))
    args.brief_agent = getattr(_tg, "LAST_BRIEF_AGENT", None)
    args.brief_id = getattr(_tg, "LAST_BRIEF_ID", None)
    return resp, "ladder"


def _close_brief_via_claude(args) -> "dict | None":
    """Gói → Claude Code headless → hậu kỳ → Telegram. None = không gửi được
    bản Claude (chỗ gọi rơi về ladder). Gói luôn được ghi ra kho để soi lại
    và để laptop chạy skill tay khi cần."""
    import vnstock_brief_pack as _bp
    import vnstock_telegram as _tg
    wh = getattr(args, "warehouse", "data_warehouse")
    try:
        pack = _bp.build_pack("afternoon")
        _bp.write_pack(pack, _bp.pack_path(wh))
    except Exception as e:
        args.claude_error = f"dựng pack: {type(e).__name__}: {str(e)[:120]}"
        print(f"[brief] ⏱ claude-cli: ❌ {args.claude_error}")
        return None
    text, err, info = _bp.run_claude_cli(pack["prompt"])
    print(_bp.outcome_line(info, text, err))
    if err or not text:
        args.claude_error = err or "CLI trả rỗng"
        return None
    model = info.get("model") or _bp.cli_model()
    label = _bp.engine_label(model)
    try:
        _bp.write_raw(text, wh)                   # chữ thô — /brief-review so với bản sau guard
        fin = _bp.finalize_brief(text, pack, agent_name=label, model=model)
    except Exception as e:                        # noqa: BLE001 — ladder vẫn viết được brief
        traceback.print_exc()
        args.claude_error = f"hậu kỳ: {type(e).__name__}: {str(e)[:120]}"
        print(f"[brief] ⏱ claude-cli: ❌ {args.claude_error}")
        return None
    for w in fin.get("warnings") or []:
        print(f"[brief]   ⚠️ {w}")
    print(f"[brief] guard: Δ{fin.get('guard_delta', 0):+,} ký tự · "
          f"{len(fin.get('warnings') or [])} cảnh báo · memory #{fin.get('brief_id')}")
    if not fin.get("text"):
        args.claude_error = "guard dọn sạch thân brief"
        print("[brief] ⏱ claude-cli: ❌ guard dọn sạch thân brief")
        return None
    try:
        _bp.write_final(fin["text"], wh)          # gửi lại bằng --from-file nếu Telegram lỗi
    except OSError as e:
        print(f"[brief]   ⚠️ không lưu được bản cuối: {e}")
    args.brief_agent = label
    args.brief_id = fin.get("brief_id")
    return _tg.push_close_brief(ai_block=fin["text"], engine=label)


def _close_brief_from_file(args, path: str) -> "tuple[dict, str]":
    """Chữ do skill /brief-close (hoặc Routine) viết sẵn → hậu kỳ → Telegram.
    Gói phải là của ĐÚNG phiên đang gửi — gói cũ là brief kể chuyện hôm qua."""
    import vnstock_brief_pack as _bp
    import vnstock_telegram as _tg
    wh = getattr(args, "warehouse", "data_warehouse")
    pack = _bp.read_pack(_bp.pack_path(wh))
    sess = _close_session_date(_datetime.now()).isoformat()
    if pack.get("session") != sess and not getattr(args, "force", False):
        raise RuntimeError(f"pack là phiên {pack.get('session')}, đang gửi phiên "
                           f"{sess} — chạy lại `run.py brief --export-pack` "
                           "(hoặc --force nếu cố ý)")
    text = Path(path).read_text(encoding="utf-8")
    model = _bp.cli_model()
    fin = _bp.finalize_brief(text, pack, agent_name=_bp.engine_label(model) + " (file)",
                             model=model)
    for w in fin.get("warnings") or []:
        print(f"[brief]   ⚠️ {w}")
    if not fin.get("text"):
        raise RuntimeError(f"file {path} không có thân brief sau guard")
    args.brief_agent = _bp.engine_label(model) + " (file)"
    args.brief_id = fin.get("brief_id")
    return _tg.push_close_brief(ai_block=fin["text"],
                                engine=_bp.engine_label(model)), "claude-file"


def _all_steps(args) -> "list[tuple[str, object]]":
    """Danh sách bước của `run.py all` — tách riêng để test được.

    ``--no-sync`` (nút "Cập nhật còn lại" trên dashboard): bỏ bước sync kho
    giá ~1724 mã (nặng nhất, ~18ph/bị VCI outage kéo dài) VÀ validate (gác
    contract cho dữ liệu sync vừa ghi — không sync thì không có gì mới để
    gác); mọi bước còn lại giữ NGUYÊN thứ tự pipeline đêm."""
    steps: list[tuple[str, object]] = [
        ("sync",         cmd_sync),
        ("validate",     cmd_validate),
        ("screener",     cmd_screener),
        ("foreign-flow", cmd_foreign_flow),
        ("macro",        cmd_macro),
        ("gold",         cmd_gold),
        ("assets",       cmd_assets),
        # U88: TRƯỚC brief — mục 📑 đọc kho này; lỗi ở đây chỉ làm brief ghi "chưa lấy được số".
        ("futures-foreign", cmd_futures_foreign),
        ("exchange-status", cmd_exchange_status),
        ("holdings-feed", cmd_holdings_feed),
        ("horizons",     cmd_horizons),
        ("allocation",   cmd_allocation),
        ("test",         cmd_test),
        # Trước brief và không cần brief: đêm brief hỏng thì mức cắt lỗ vẫn tới người đọc.
        ("holdings-note", cmd_holdings_note),
        ("audit",        cmd_audit),
        ("train",        cmd_train),
        ("reflection",   cmd_reflection),
        ("doctor",       cmd_doctor),
        ("brief",        cmd_brief),
        # Chạy bóng U79 — SAU brief: lỗi/chậm ở đây không chạm brief.
        ("mcp-enrich",   cmd_mcp_enrich),
        ("assets-mcp",   cmd_assets_mcp),
    ]
    # Insert news after screener unless the caller opts out
    if not getattr(args, "no_news", False):
        steps.insert(3, ("news", cmd_news))
    if getattr(args, "no_sync", False):
        steps = [s for s in steps if s[0] not in ("sync", "validate")]
    if getattr(args, "no_train", False):
        steps = [s for s in steps if s[0] != "train"]
    if getattr(args, "no_brief", False):
        steps = [s for s in steps if s[0] != "brief"]
    return steps


def _audit_llm_enabled(args) -> bool:
    """Điểm [6] 29/07: auditor (free-cascade, $0) BẬT MẶC ĐỊNH trong pipeline
    đêm — trước đây --llm là opt-in nên bước audit theo lịch CHƯA TỪNG gọi
    LLM, lớp phản biện screener vô hiệu âm thầm. Tắt: cờ --no-llm-audit
    hoặc env VNSTOCK_AUDIT_LLM=0 (nếp kill-switch repo). Subcommand `audit`
    chạy lẻ vẫn opt-in --llm như cũ."""
    import os as _os
    if getattr(args, "no_llm_audit", False):
        return False
    return (_os.environ.get("VNSTOCK_AUDIT_LLM") or "1").strip().lower() \
        not in ("0", "false", "off")


# Bước nổ ngoại lệ ở đây thì DỪNG (kho hoặc code không tin được); bước khác chỉ là cảnh báo để
# brief vẫn đi.
_GATE_STEPS = ("sync", "validate", "test")


def _claude_preflight(args, names: "list[str]") -> "tuple[bool, bool]":
    """(Claude đang chết, đã báo) — chỉ xét khi lượt này có brief và brief cấu hình bằng Claude."""
    try:
        import vnstock_ops_alerts as _ops
        if "brief" not in names or _brief_engine(args) != "claude" \
                or (os.environ.get("VNSTOCK_PIPELINE_BRIEF") or "1").strip().lower() in _BRIEF_OFF:
            return False, False
        return _ops.claude_preflight()
    except Exception as e:
        print(f"[ops-alert] ⚠ probe Claude đầu phát lỗi: {type(e).__name__}: {e}")
        return False, False


def _on_hard_stop(args, step: str, rc: int, crash, skipped: "list[str]") -> None:
    """Pipeline dừng giữa chừng: báo Telegram rồi khám doctor (bước doctor của chuỗi không tới
    lượt) — trước 23/12 chỉ có một dòng trong log và badge giữ màu xanh hôm trước."""
    try:
        import vnstock_ops_alerts as _ops
        if not _ops.enabled(_ops.ENV_STOP):
            return
        _ops.notify_stop(step, rc, crash, skipped)
        cmd_doctor(args)
    except Exception as e:
        print(f"[ops-alert] ⚠ báo dừng lỗi: {type(e).__name__}: {e}")


def _nightly_doctor_alert(args, crashed: "list[tuple[str, BaseException]]",
                          claude_told: bool) -> None:
    """Cuối phát: khám lại (bản bước 13 chụp TRƯỚC brief) và chỉ báo mục mới xấu đi. Nút
    "Cập nhật còn lại" (--no-sync) chạy giữa ngày nên không tính là một đêm."""
    try:
        import vnstock_ops_alerts as _ops
        if getattr(args, "no_sync", False) or not _ops.enabled(_ops.ENV_DOCTOR):
            return
        import vnstock_doctor as _doc
        results = _doc.run_checks()
        _doc.write_status(results, "offline")
        _ops.run_doctor_diff(results + [_ops.step_crash_result(n, e) for n, e in crashed],
                             _doc._META, now=args.pipeline_started, claude_told=claude_told)
    except Exception as e:
        print(f"[ops-alert] ⚠ khám cuối phát lỗi: {type(e).__name__}: {e}")


def _note_lost_alert(args, crashed: "list[tuple[str, BaseException]]") -> None:
    """Bước holdings-note nổ, hoặc sync xong mà giá vẫn chưa chốt: báo riêng MỖI phiên, kể cả lượt
    --no-sync (chỉ khi nổ) và lượt dừng giữa chừng."""
    exc, not_final = dict(crashed).get("holdings-note"), getattr(args, "note_lost", "")
    if exc is None and not not_final:
        return
    try:
        import vnstock_ops_alerts as _ops
        _ops.notify_note_lost(REPO_ROOT / getattr(args, "warehouse", "data_warehouse") / "_meta",
                              _close_session_date(args.pipeline_started), exc, not_final)
    except Exception as e:
        print(f"[ops-alert] ⚠ báo mất tin danh mục lỗi: {type(e).__name__}: {e}")


def cmd_all(args) -> int:
    """sync → validate → screener → news → foreign-flow → macro → allocation
    → test → audit → train → reflection → doctor → brief (đẩy brief chiều
    lên Telegram — bước 14, thêm 29/07). Stops on first hard failure. The trailing doctor
    pass is offline-only and just refreshes doctor_status.json so the sidebar
    badge stays current."""
    import time as _time
    steps = _all_steps(args)
    # Giờ khởi động lượt này — bước brief dùng để biết lượt tràn nửa đêm
    # (28/09) khác với chạy bù sáng hôm sau (xem _should_push_close).
    args.pipeline_started = _datetime.now()
    if _audit_llm_enabled(args):
        args.llm = True          # bước audit trong chuỗi sẽ gọi auditor LLM
    if getattr(args, "no_sync", False):
        print("[run.py] --no-sync: bỏ bước sync kho giá + validate — chạy "
              f"{len(steps)} bước còn lại")

    # Mục ② (14/08): pipeline TỰ ĐO từng bước mỗi đêm → run_daily.log.
    # Sáng sau: Select-String -Path run_daily.log -Pattern "⏱" — quyết
    # bỏ/sửa ② bằng SỐ ĐO máy thật thay vì đoán (luật quyết ở checklist ②).
    durations: list[tuple[str, float]] = []
    crashed: "list[tuple[str, BaseException]]" = []
    names = [n for n, _ in steps]
    claude_dead, claude_told = _claude_preflight(args, names)
    for i, (name, fn) in enumerate(steps):
        print(f"\n=== run.py all :: {name} ===")
        if name == "brief" and claude_dead:
            from vnstock_ops_alerts import refresh_claude_token
            refresh_claude_token()
        _t0 = _time.time()
        crash = None
        try:
            rc = fn(args)
        except KeyboardInterrupt:
            raise
        except BaseException as e:  # noqa: BLE001 — cả SystemExit lẫn PanicException của gói native
            traceback.print_exc()
            crash = e
            rc = 2 if name in _GATE_STEPS else 1
            crashed.append((name, e))
        if name == "brief" and getattr(args, "brief_crash", None) is not None:
            crashed.append((name, args.brief_crash))
        durations.append((name, _time.time() - _t0))
        print(f"[run.py] ⏱ {name}: {durations[-1][1]:,.1f}s")
        # `rc == 2` (bản cũ) để LỌT mọi mã thoát khác: pytest 3/4/5, mã âm khi
        # tiến trình con bị signal giết, hay bug trả 255 — tất cả bị coi là
        # THÀNH CÔNG im lặng (audit 06/08). Nay chỉ 0 và 1 là hợp lệ.
        if rc not in (0, 1):
            print(f"[run.py] {name} returned hard failure (rc={rc}) → stopping")
            print(_format_step_summary(durations))
            _on_hard_stop(args, name, rc, crash, names[i + 1:])
            _note_lost_alert(args, crashed)
            return 2
        if rc == 1:
            print(f"[run.py] {name} returned warnings → continuing")
    print("\n" + _format_step_summary(durations))
    _nightly_doctor_alert(args, [c for c in crashed if c[0] != "holdings-note"], claude_told)
    _note_lost_alert(args, crashed)
    return 0


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _stamp(now=None) -> str:
    """Dấu thời gian cho dòng đo — KHÔNG có nó thì dòng đo vô dụng khi grep.

    `run_daily.log` xoay vòng và giữ nhiều đêm trong một file, còn các dòng
    `⏱` thì trần trụi không mang ngày. Hệ quả thật (25/08): grep ra 4 dòng
    `⏱` mà không ai — kể cả Claude — biết dòng nào của đêm nào, nên phép đo
    "bản vá có nhanh hơn không" phải chờ thêm một đêm nữa chỉ vì thiếu 16 ký
    tự. Tham số `now` để test cắm giờ cố định.
    """
    from datetime import datetime as _dt
    return (now or _dt.now()).strftime("%Y-%m-%d %H:%M")


def _format_step_summary(durations: "list[tuple[str, float]]", now=None) -> str:
    """Một dòng tổng kết thời lượng các bước `all` — bước NẶNG nhất đứng đầu.

    Mục ② đo hiệu năng: dòng này (grep "⏱ TỔNG") là đầu vào cho quyết định
    bỏ/sửa vụ "warehouse bị quét ~14 lần/đêm" — nếu tổng đêm ngắn và không
    bước nào nghẽn bất thường thì việc tối ưu KHÔNG đáng làm.
    """
    total = sum(d for _, d in durations)
    ranked = sorted(durations, key=lambda nd: -nd[1])
    parts = " · ".join(f"{n} {d:,.0f}s" for n, d in ranked)
    return (f"[run.py] ⏱ TỔNG [{_stamp(now)}] {total / 60:,.1f} phút "
            f"({len(durations)} bước) — {parts}")


# ─────────────────────────────────────────────────────────────────────────────
# Run log — run_daily.log (điểm chặn duy nhất, thêm 13/08)
#
# Sự thật khai quật 11/08 (e): Task Scheduler chạy `run.py all` trực tiếp và
# VỨT stdout — `run_daily.log` mà notes nhắc suốt CHƯA TỪNG TỒN TẠI, mọi mục
# "soi log" đều bất khả thi. Vá tại một chỗ: main() tee stdout/stderr ra file
# (append), _run() bơm output tiến trình con qua pipe để cùng chảy vào tee.
# Best-effort triệt để: hỏng đường ghi file KHÔNG được làm pipeline chết.
# ─────────────────────────────────────────────────────────────────────────────

RUN_LOG_PATH = REPO_ROOT / "run_daily.log"
_RUN_LOG_MAX_BYTES = 5 * 1024 * 1024    # phình quá ~5 MB thì xoay vòng…
_RUN_LOG_KEEP_BYTES = 1 * 1024 * 1024   # …đuôi ~1 MB đi tiếp sang file mới
# Số ĐỜI log cũ giữ lại (`run_daily.1.log` … `.3.log`). Trước 19/08 chính sách
# là CẮT: giữ đuôi 1 MB, vứt 80% còn lại VĨNH VIỄN. Nó đã xoá mất bằng chứng
# phát 18/08 (mục "log đã bị tự cắt → bằng chứng các phát trước MẤT") và cắt
# tiếp một lần nữa ngay tối 19/08 khi log vượt 5 MB giữa lúc đang gỡ. Xoay
# vòng tốn thêm ~15 MB đĩa và không đời nào mất dấu vết nữa.
_RUN_LOG_KEEP_GENERATIONS = 3


class _Tee:
    """Nhân bản mọi write ra console + file log; hai phía đều best-effort.

    Console chết (chạy dưới Task Scheduler không cửa sổ) hay file chết
    (đĩa đầy, bị khoá) đều nuốt im — bên còn lại vẫn nhận đủ.
    """

    def __init__(self, stream, log_handle):
        self._stream = stream
        self._log = log_handle

    def write(self, text) -> int:
        # Tee KHÔNG BAO GIỜ được là thứ giết pipeline — kể cả khi bị đưa
        # None/bytes (bài học 15/08: cmd_test đưa proc.stdout=None vào đây,
        # len(None) nổ NGOÀI try trong khi lời hứa là best-effort trọn vẹn).
        if not isinstance(text, str):
            text = "" if text is None else str(text)
        try:
            self._stream.write(text)
        except Exception:
            pass
        try:
            self._log.write(text)
            self._log.flush()
        except Exception:
            pass
        return len(text)

    def flush(self) -> None:
        for h in (self._stream, self._log):
            try:
                h.flush()
            except Exception:
                pass

    def __getattr__(self, name):    # encoding, isatty… uỷ quyền cho console
        return getattr(self._stream, name)


def _rotate_run_log(p: Path) -> None:
    """Đẩy `x.log` → `x.1.log` → … → `x.N.log`, bỏ đời quá hạn.

    Gọi TRƯỚC khi mở handle (đầu `_install_run_log`) nên file chưa bị chính
    tiến trình này giữ. Máy khác đang giữ file thì `os.replace` ném — caller
    nuốt và quay về đường cắt cũ, thà cắt còn hơn mất log.
    """
    suffix = p.suffix or ".log"
    stem = p.name[: -len(suffix)] if suffix and p.name.endswith(suffix) else p.name

    def _gen(i: int) -> Path:
        return p.with_name(f"{stem}.{i}{suffix}")

    oldest = _gen(_RUN_LOG_KEEP_GENERATIONS)
    if oldest.exists():
        oldest.unlink()
    for i in range(_RUN_LOG_KEEP_GENERATIONS - 1, 0, -1):
        src = _gen(i)
        if src.exists():
            os.replace(str(src), str(_gen(i + 1)))
    os.replace(str(p), str(_gen(1)))


def _trim_run_log(path: Path | None = None) -> None:
    """Giữ log không phình vô hạn — quá MAX thì XOAY VÒNG, không cắt bỏ.

    File mới vẫn được mồi bằng đuôi ~1 MB gần nhất để phát đang chạy còn
    ngữ cảnh liền mạch; toàn bộ phần cũ nằm nguyên ở `<tên>.1.log`.
    Xoay vòng hỏng (file bị khoá) → quay về hành vi cắt cũ: mất lịch sử vẫn
    hơn là để log phình vô hạn rồi mỗi lệnh `run.py` đọc/ghi lại cả file.
    """
    p = path or RUN_LOG_PATH
    try:
        if not (p.exists() and p.stat().st_size > _RUN_LOG_MAX_BYTES):
            return
        tail = p.read_bytes()[-_RUN_LOG_KEEP_BYTES:]
        head = b"[run.py] (log qua dai - da xoay vong, phan cu o *.1.log)\n"
        try:
            _rotate_run_log(p)
        except Exception:
            head = b"[run.py] (log qua dai - da cat, giu duoi ~1MB)\n"
        p.write_bytes(head + tail)
    except Exception:
        pass


def _install_run_log(argv_note: str) -> None:
    """Mở run_daily.log (append) + tee stdout/stderr, ghi header mốc giờ.

    Gọi MỘT lần ở đầu main(); mọi print của run.py lẫn output tiến trình
    con (qua _run) từ đó chảy vào cả console lẫn file.
    """
    # Dưới pytest thì KHÔNG đụng vào log vận hành (19/08). `tests/test_run.py`
    # gọi `orchestrator.main([...])` 10 lần mà RUN_LOG_PATH là hằng số tuyệt
    # đối theo `__file__` → mỗi phát full suite bơm 9 khối header GIẢ vào
    # `run_daily.log` THẬT, và mỗi khối còn gọi `_trim_run_log()` trên chính
    # file đó. Log vận hành phải chỉ chứa dấu vết pipeline thật.
    # Cửa chặn HẸP có chủ ý: chỉ né đúng file log VẬN HÀNH. Test nào cố tình
    # kiểm cơ chế này (trỏ RUN_LOG_PATH sang tmp_path) vẫn chạy đủ đường —
    # chặn rộng hơn là tự tay vô hiệu hoá lưới canh chính nó.
    if (os.environ.get("PYTEST_CURRENT_TEST")
            and RUN_LOG_PATH == REPO_ROOT / "run_daily.log"):
        return
    try:
        _trim_run_log()
        handle = open(RUN_LOG_PATH, "a", encoding="utf-8", errors="replace")
    except Exception:
        return                      # không có log vẫn phải chạy pipeline
    stamp = _datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        handle.write(f"\n{'=' * 66}\n[run.py] {stamp} | {argv_note}\n"
                     f"{'=' * 66}\n")
        handle.flush()
    except Exception:
        pass
    sys.stdout = _Tee(sys.stdout, handle)
    sys.stderr = _Tee(sys.stderr, handle)


def _run(cmd: list[str]) -> int:
    """Run a subprocess in the repo root, streaming its output.

    Output con đi qua PIPE rồi được in lại (thay vì cho con ghi thẳng
    console) để MỌI dòng đều chảy qua tee → `run_daily.log` (entry 13/08
    (j): Task Scheduler vứt stdout — file log là bằng chứng duy nhất còn
    lại sau phiên chạy đêm; trước 13/08 file này chưa từng tồn tại).
    Đánh đổi chấp nhận: progress bar dùng ``\\r`` (tqdm) chỉ hiện khi xuống
    dòng — nhìn như đứng im nhưng vẫn chạy.
    """
    print(f"[run.py] $ {' '.join(cmd)}")
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen(cmd, cwd=str(REPO_ROOT), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", env=env)
    assert proc.stdout is not None    # stdout=PIPE ở trên bảo đảm
    try:
        for line in proc.stdout:
            print(line, end="")
    finally:
        proc.stdout.close()
    return proc.wait()


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--warehouse", default=str(DEFAULT_WAREHOUSE))
    sub = p.add_subparsers(dest="subcommand", required=True)

    scan = sub.add_parser("scan", help="Collect and print a HealthSnapshot")
    scan.add_argument("--fast", action="store_true",
                      help="Skip per-file row counting and missing-rate (sub-second)")
    scan.add_argument("--verbose", action="store_true",
                      help="Show tqdm progress bar during warehouse scan")

    doctor = sub.add_parser(
        "doctor",
        help="Khám sức khỏe MỌI nguồn dữ liệu của brief (tuổi cache + key; "
             "--net probe mạng)")
    doctor.add_argument("--net", action="store_true",
                        help="Thêm probe mạng: RSS/FX/VBMA/NSO/foreign-flow/Jina")
    doctor.add_argument("--json", action="store_true",
                        help="In JSON thay vì báo cáo text")

    sync = sub.add_parser("sync", help="Incremental daily updater + rollup")
    sync.add_argument("--no-fix-units", action="store_true",
                       help="Skip the post-sync fix-units pass "
                            "(raw-VND rescale)")
    sync.add_argument("--no-auto-heal", action="store_true",
                       help="Skip the post-sync self-heal passes (quarantine refetch + basis-drift rebase)")
    sub.add_parser("validate", help="Re-run data contracts over full warehouse")

    heal = sub.add_parser("heal",
                           help="Auto-heal quarantine: refetch retries, "
                                "archive after MAX_RETRIES failures")
    heal.add_argument("--max-retries", type=int, default=3,
                      help="Archive after this many failed refetches (default: 3)")
    heal.add_argument("--no-archive", action="store_true",
                      help="Never archive — only bump retry counters")
    heal.add_argument("--dry-run", action="store_true",
                      help="Report what would happen without mutating state")

    audit = sub.add_parser("audit", help="Reconciler + anomaly scan")
    audit.add_argument("--lookback", type=int, default=60)
    audit.add_argument("--llm", action="store_true",
                       help="Also ask the Auditor agent for a second opinion")
    audit.add_argument("--auditor",
                       choices=["auto", "claude", "gpt", "free", "null"],
                       default="auto")
    audit.add_argument("--include-non-stocks", action="store_true",
                       help="Include CW / bonds / futures / indices in anomaly scan")
    audit.add_argument("--check-volume", action="store_true",
                       help="Include WSS rolled-volume drift in reconciler severity "
                            "(off by default — WSS volumes are unreliable)")
    audit.add_argument("--no-backfill", action="store_true",
                       help="Skip the WSS partial-miss auto-backfill step "
                            "(default: backfill enabled)")

    refresh = sub.add_parser("refresh-metadata",
                             help="Rebuild exchange_map.json (and optionally corp-action events)")
    refresh.add_argument("--events", action="store_true",
                         help="Also fetch corp-action events per ticker (slow, uses API)")
    refresh.add_argument("--limit", type=int, default=0,
                         help="With --events, process at most N tickers (for testing)")
    refresh.add_argument("--verbose", action="store_true",
                         help="Log source attempts for each ticker")

    rem = sub.add_parser("remediate",
                         help="Refetch / accept / archive specific bars or bulk by kind")
    rem.add_argument("--ticker", help="Single ticker target")
    rem.add_argument("--date", help="Single date target (YYYY-MM-DD)")
    rem.add_argument("--kind", help="Anomaly kind filter (for --all)")
    rem.add_argument("--severity", choices=["fail", "warn"])
    rem.add_argument("--action", choices=["refetch", "accept", "archive", "note"],
                     required=True)
    rem.add_argument("--note", default=None)
    rem.add_argument("--all", action="store_true",
                     help="Apply action to every anomaly in anomalies.json "
                          "matching the kind/severity filters")
    rem.add_argument("--limit", type=int, default=0)
    rem.add_argument("--dry-run", action="store_true")

    top = sub.add_parser("top-offenders",
                          help="Rank tickers by anomaly count")
    top.add_argument("--severity", choices=["fail", "warn"])
    top.add_argument("--by-kind",
                     choices=["band", "ohlc", "gap", "vol_spike",
                              "zero_vol_move"])
    top.add_argument("--limit", type=int, default=20)
    top.add_argument("--json", action="store_true")

    diag = sub.add_parser("diagnose",
                           help="Investigate why a single (ticker, date) was flagged")
    diag.add_argument("--ticker", required=True)
    diag.add_argument("--date", required=True,
                      help="YYYY-MM-DD")
    diag.add_argument("--pad-days", type=int, default=5,
                      help="Show this many days around the target")
    diag.add_argument("--json", action="store_true")

    reg = sub.add_parser("registry",
                          help="Manage the corp_actions_registry.parquet")
    reg.add_argument("subcmd",
                      choices=["show", "add", "remove",
                               "import-capital-history", "clear-source"])
    reg.add_argument("--ticker")
    reg.add_argument("--date", help="YYYY-MM-DD")
    reg.add_argument("--type", help="cash|split|bonus|rights|unknown")
    reg.add_argument("--cash", type=float)
    reg.add_argument("--ratio", type=float)
    reg.add_argument("--source", default="manual")
    reg.add_argument("--source-to-clear")
    reg.add_argument("--note", default=None)

    vs = sub.add_parser("vietstock", help="Scrape Vietstock for corp actions")
    vs.add_argument("--ticker", help="Single ticker")
    vs.add_argument("--bulk", action="store_true", help="All warehouse tickers")
    vs.add_argument("--limit", type=int, default=0)
    vs.add_argument("--register", action="store_true",
                    help="Push fetched events into corp_actions_registry")
    vs.add_argument("--fdate", default="", help="From date YYYY-MM-DD")
    vs.add_argument("--tdate", default="", help="To date YYYY-MM-DD")
    vs.add_argument("--workers", type=int, default=4,
                    help="Parallel workers for --bulk (default: 4, max: 8)")
    vs.add_argument("--verbose", action="store_true", help="Print HTTP debug info")

    fix = sub.add_parser("fix-units",
                         help="Rescale unit-mismatch OHLC bars (volume=0 + raw-VND price)")
    fix.add_argument("--ticker", help="Restrict to a single ticker")
    fix.add_argument("--dry-run", action="store_true",
                     help="Report what would be fixed without writing files")
    fix.add_argument("--json", action="store_true",
                     help="Machine-readable JSON output")
    fix.add_argument("--limit", type=int, default=0,
                     help="Cap preview rows (default: 20)")

    ff = sub.add_parser("freefloat",
                        help="Fetch shareholders() per ticker → store real freefloat_pct")
    ff.add_argument("--limit", type=int, default=0,
                    help="Process at most N tickers (0 = all)")
    ff.add_argument("--force", action="store_true",
                    help="Re-fetch tickers that already have data")
    ff.add_argument("--delay", type=float, default=0.15,
                    help="Delay between API calls in seconds (default 0.15)")

    test = sub.add_parser("test", help="Run pytest + write status to test_status.json")
    test.add_argument("--fast", action="store_true",
                      help="Only run the 7 test files for new modules (~103 tests, 0.5s)")
    test.add_argument("--slow", action="store_true",
                      help="Liệt kê 20 test chậm nhất (dò vòng lặp --fast bị ì)")
    test.add_argument("--new", action="store_true",
                      help="Alias for --fast")
    models = sub.add_parser(
        "models", help="Theo dõi ladder model LLM (probe + diff danh mục)")
    models.add_argument("--eval", action="store_true",
                        help="Chấm thêm bộ đề chuẩn + sinh đề xuất thay model")
    models.add_argument("--json", action="store_true",
                        help="In JSON thay vì bảng")
    sub.add_parser("screener", help="Refresh screener signals (vnstock_runner.py)")
    ff_nn = sub.add_parser("foreign-flow",
                           help="Refresh full-market foreign net-flow cache (NN ròng 1D)")
    ff_nn.add_argument("--days", type=int, default=5)
    sub.add_parser("macro",
                   help="Refresh macro cache (lãi suất & tỷ giá) — seed + auto-fetch FX")
    sub.add_parser("rates-weekly",
                   help="Đẩy tóm tắt tuần lãi suất lên Telegram (render từ cache)")
    br = sub.add_parser("brief",
                        help="Đẩy brief CHIỀU lên Telegram (bước 14 pipeline; guard "
                             "chống gửi trùng trong ngày + không chạy trước 15:00)")
    br.add_argument("--engine", choices=["ladder", "claude"], default=None,
                    help="engine viết thân brief (mặc định: env "
                         "VNSTOCK_BRIEF_ENGINE, không có = ladder)")
    br.add_argument("--export-pack", action="store_true",
                    help="chỉ xuất gói ctx+prompt ra _meta/brief_pack.json cho "
                         "skill /brief-close — không gửi, không ghi marker")
    br.add_argument("--from-file", metavar="MD", default=None,
                    help="nạp thân brief đã viết sẵn (skill /brief-close) → "
                         "guard → memory → Telegram; gói phải cùng phiên")
    br.add_argument("--force", action="store_true",
                    help="bỏ qua cửa gác giờ/marker (gửi trùng CÓ Ý THỨC — đường B "
                         "thay bản ladder tối nay) và chấp nhận gói khác phiên")
    sub.add_parser("weekend",
                   help="Gộp 3 việc cuối tuần: rates-weekly → vietstock corp "
                        "actions → fundamentals --force (task 09:00 T7)")
    sub.add_parser("fundamentals-catchup",
                   help="Chạy bù cơ bản (task sáng CN): mã chưa được kiểm trong 7 ngày — "
                        "phần lượt T7 bỏ dở vì trần 180′ hoặc nguồn ngừng quanh nửa đêm")
    tsp = sub.add_parser("ta-score",
                         help="Thước đo nhận định kỹ thuật (P0 PTKT): chấm lịch sử brief + "
                              "kho giá ⇒ _meta/ta_score.json (--show / --backfill)")
    tsp.add_argument("--show", action="store_true", help="in bảng đã ghi, không chấm lại")
    tsp.add_argument("--backfill", action="store_true",
                     help="dựng lại ngắn hạn horizons toàn lịch sử (đọc mọi mã, chậm)")
    sub.add_parser("allocation",
                   help="Refresh asset-allocation band B0-B4 + scorecard")
    sub.add_parser("gold",
                   help="Refresh gold-spot cache (display-only, vnstock_gold.py)")
    hp = sub.add_parser("horizons",
                        help="Brief 3 khung chạy bóng: ghi trạng thái phiên phủ "
                             "(mặc định) / --show / --backfill / --replay")
    hg = hp.add_mutually_exclusive_group()
    hg.add_argument("--show", action="store_true", help="in trạng thái + 10 phiên gần nhất")
    hg.add_argument("--backfill", action="store_true",
                    help="một lần sau khi merge: dựng lịch sử từ kho (○, ghi 1 file _meta)")
    hg.add_argument("--replay", action="store_true", help="kiểm F1/F2/revision")
    hg.add_argument("--legend", action="store_true",
                    help="gửi 1 tin Telegram giải thích từ vựng 3 khung (không ghi kho)")
    hp.add_argument("--dry-run", action="store_true", help="--legend: chỉ in, không gửi")
    hp.add_argument("--force", action="store_true", help="ghi đè phiên đã có")
    hp.add_argument("--days", type=int, default=120, help="--backfill: số phiên chấm điểm")
    ap_ = sub.add_parser("assets",
                         help="Kho đa tài sản vàng · dầu · USD: lượt nguồn Python (mặc định) / "
                              "--show / --backfill [--with-mcp] / --mcp-backfill / --mcp")
    ag = ap_.add_mutually_exclusive_group()
    ag.add_argument("--show", action="store_true", help="in giá mới nhất + suy ra, không gọi mạng")
    ag.add_argument("--backfill", action="store_true",
                    help="MỘT LẦN 🖥️ ngoài giờ pipeline: nạp lịch sử dài")
    ag.add_argument("--mcp", action="store_true", help="một lượt MCP Finhay/SSI ngay")
    ag.add_argument("--mcp-backfill", action="store_true",
                    help="chỉ lịch sử MCP (chạy lại phần hỏng) + một lượt Python cuối")
    ap_.add_argument("--only", default=None,
                     help="--mcp-backfill: khoá kho, phẩy (vd GOLD_SJC_BAR,USD_SBV_REF)")
    ap_.add_argument("--with-mcp", action="store_true", help="--backfill: thêm lịch sử Finhay")
    ap_.add_argument("--vcb-days", type=int, default=None, help="--backfill: số ngày lịch VCB (730)")
    ap_.add_argument("--steps", default=None,
                     help="--backfill: chỉ các bước, phẩy (fred,yahoo,vcb,mbk,gold-cache,fx)")
    sub.add_parser("assets-mcp",
                   help=f"Lượt MCP kho tài sản nếu lượt trước cũ hơn {ASSETS_MCP_STALE_H} giờ (pipeline)")
    fp = sub.add_parser("futures-foreign",
                        help="Vị thế ròng khối ngoại HĐTL VN30 (SSI MCP): lượt cập nhật (mặc định) "
                             "/ --show / --seed / --force / --dry-run")
    fg = fp.add_mutually_exclusive_group()
    fg.add_argument("--show", action="store_true", help="in trạng thái kho + các dòng mục 📑 brief")
    fg.add_argument("--seed", action="store_true", help="nạp lịch sử từ file seed trong repo (không gọi MCP)")
    fg.add_argument("--force", action="store_true", help="gọi MCP dù kho đã có phiên phủ")
    fg.add_argument("--dry-run", action="store_true", help="in danh sách lượt gọi MCP, không gọi")
    xs = sub.add_parser("exchange-status",
                        help="Cờ của Sở cho mã đang giữ + theo dõi (DNSE MCP): lượt đêm (mặc định) / "
                             "--probe (🖥️ một lần để bật) / --show / --force / --dry-run")
    hf = sub.add_parser("holdings-feed",
                        help="Hạn quyền mua + nội bộ đăng ký bán của mã đang giữ (SSI MCP): lượt đêm (mặc định) "
                             "/ --probe (🖥️ một lần để bật) / --show / --force / --dry-run")
    for connector in (xs, hf):
        xg = connector.add_mutually_exclusive_group()
        xg.add_argument("--probe", action="store_true", help="gọi thử một lượt; đạt thì bật bước đêm")
        xg.add_argument("--show", action="store_true", help="in bản mới nhất, không gọi")
        xg.add_argument("--force", action="store_true", help="gọi dù phiên này đã kiểm")
        xg.add_argument("--dry-run", action="store_true", help="in lệnh gọi, không gọi")
    hn = sub.add_parser("holdings-note",
                        help="Tin tối danh mục lên Telegram: mức cắt lỗ, lệnh, tập trung, cờ của Sở")
    hn.add_argument("--dry-run", action="store_true", help="in tin, không gửi, không ghi dấu")
    hn.add_argument("--force", action="store_true", help="gửi lại dù phiên này đã gửi")
    mp = sub.add_parser("mcp-enrich",
                        help="Connector MCP (TCBS) cho mã đang giữ + lệnh mở — chạy bóng "
                             "(cp chờ niêm yết, công bố) / --show")
    mp.add_argument("--show", action="store_true", help="in bản mới nhất, không gọi")
    mp.add_argument("--force", action="store_true", help="chạy dù hôm nay đã có bản ok")
    mp.add_argument("--dry-run", action="store_true", help="in prompt, không gọi")
    mp.add_argument("--tickers", nargs="+", help="mã cụ thể thay cho danh mục + lệnh mở")
    sub.add_parser("reflection",
                   help="Rút bài học từ rec/kỳ band đã đóng (vnstock_reflection.py)")
    sub.add_parser("train",
                   help="Vòng train hàng ngày (vnstock_train --once): few-shot "
                        "+ strategy loop + reconcile")
    sub.add_parser("dashboard", help="Launch the Streamlit dashboard")

    tg = sub.add_parser("telegram", help="Push Telegram notifications")
    tg.add_argument(
        "action",
        choices=["test", "morning", "close", "chats"],
        help="test=verify connection, morning=morning brief, close=close brief, "
             "chats=in id các group/chat bot đã vào (24h)",
    )
    tg.add_argument("--channel", choices=["news"], default=None,
                    help="test/chats: dùng bot của kênh này (news = cảnh báo tin "
                         "mỗi giờ, biến TELEGRAM_NEWS_*); bỏ trống = bot mặc định")
    tg.add_argument("--force", action="store_true",
                    help="close: bỏ qua cửa gác giờ/marker (gửi trùng được — "
                         "chỉ dùng khi CỐ Ý)")
    tg.add_argument("--engine", choices=["ladder", "claude"], default=None,
                    help="close: engine viết thân brief (A/B có ý thức: "
                         "`telegram close --engine claude --force`)")

    news_p = sub.add_parser(
        "news", help="Refresh tin + chấm sentiment (cho tín hiệu tâm lý tin tức trong brief)")
    news_p.add_argument("--no-refresh", action="store_true",
                        help="Bỏ qua fetch tin, chỉ chấm điểm cache hiện có")
    news_p.add_argument("--no-score", action="store_true",
                        help="Chỉ refresh tin, không chấm sentiment")

    na = sub.add_parser(
        "news-alert",
        help="Cảnh báo tin QUAN TRỌNG theo giờ → Telegram (task 'VnStock News "
             "Alert' mỗi giờ 24/7; không nằm trong `all`)")
    na.add_argument("--dry-run", action="store_true",
                    help="In tin sẽ gửi, KHÔNG gửi Telegram, KHÔNG ghi sổ/marker")
    na.add_argument("--force", action="store_true",
                    help="Bỏ cửa khung giờ/ngày (VNSTOCK_NEWS_ALERT_HOURS/DAYS)")
    na.add_argument("--min-score", type=int, default=None,
                    help="Ngưỡng điểm 0–100 để gửi (mặc định 75, env VNSTOCK_NEWS_ALERT_MIN_SCORE; 1–5 = thang cũ ⇒ ×20)")
    na.add_argument("--window-h", type=int, default=None,
                    help="Chỉ xét tin đăng trong N giờ qua (mặc định 3)")
    na.add_argument("--max-send", type=int, default=None,
                    help="Tối đa N tin mỗi lượt, dư để lượt sau (mặc định 8)")
    na.add_argument("--sources", default=None,
                    help="Lọc nguồn theo tiền tố key, phẩy (vd rss:cafef,vnstock:)")
    na.add_argument("--engine", choices=["ladder", "claude"], default=None,
                    help="Ép engine chấm (mặc định theo VNSTOCK_NEWS_ALERT_ENGINE/LLM_ENGINE)")
    na.add_argument("--list-sources", action="store_true",
                    help="In registry nguồn đang bật rồi thoát")
    na.add_argument("--diag", action="store_true",
                    help="Thử từng nguồn trên máy có mạng (số tin/feed, mới nhất); "
                         "không gửi, không ghi sổ — chạy sau khi thêm feed")
    na.add_argument("--diag-url", default=None,
                    help="Thử MỘT URL feed ứng viên (tiếng Anh) trước khi thêm vào _ALERT_FEEDS")
    na.add_argument("--recheck-sent", type=int, default=None, metavar="GIỜ",
                    help="Chấm lại tin ĐÃ GỬI trong N giờ bằng bước đọc kỹ — chỉ in giữ/loại, "
                         "không gửi, không ghi sổ (hiệu chỉnh VNSTOCK_NEWS_ALERT_MIN_VALUE)")

    all_ = sub.add_parser(
        "all", help="sync → validate → screener → news → test → audit → "
                    "doctor → brief (14 bước)")
    all_.add_argument("--no-sync", action="store_true",
                      help="Bỏ bước sync kho giá ~1724 mã (+validate) — chạy "
                           "phần còn lại (nút 'Cập nhật còn lại' trên dashboard)")
    all_.add_argument("--no-train", action="store_true",
                      help="Bỏ bước train chiến lược (vnstock_train --once, "
                           "~5-15 phút backtest + vài call LLM)")
    all_.add_argument("--lookback", type=int, default=60)
    all_.add_argument("--llm", action="store_true")
    all_.add_argument("--auditor",
                      choices=["auto", "claude", "gpt", "free", "null"],
                      default="auto")
    all_.add_argument("--no-news", action="store_true",
                      help="Skip the news sentiment refresh step")
    all_.add_argument("--no-llm-audit", action="store_true",
                      help="Tắt auditor LLM trong bước audit (mặc định BẬT "
                           "từ 29/07 — free cascade; env: VNSTOCK_AUDIT_LLM=0)")
    all_.add_argument("--no-brief", action="store_true",
                      help="Bỏ bước cuối đẩy brief chiều lên Telegram "
                           "(kill-switch env: VNSTOCK_PIPELINE_BRIEF=0)")

    return p


_DISPATCH = {
    "brief": cmd_brief,
    "weekend": cmd_weekend,
    "fundamentals-catchup": cmd_fundamentals_catchup,
    "models": cmd_models,
    "scan": cmd_scan,
    "doctor": cmd_doctor,
    "sync": cmd_sync,
    "heal": cmd_heal,
    "validate": cmd_validate,
    "audit": cmd_audit,
    "refresh-metadata": cmd_refresh_metadata,
    "remediate": cmd_remediate,
    "top-offenders": cmd_top_offenders,
    "diagnose": cmd_diagnose,
    "registry": cmd_registry,
    "vietstock": cmd_vietstock,
    "fix-units": cmd_fix_units,
    "freefloat": cmd_freefloat,
    "screener": cmd_screener,
    "foreign-flow": cmd_foreign_flow,
    "macro": cmd_macro,
    "rates-weekly": cmd_rates_weekly,
    "gold": cmd_gold,
    "horizons": cmd_horizons,
    "mcp-enrich": cmd_mcp_enrich,
    "ta-score": cmd_ta_score,
    "assets": cmd_assets,
    "assets-mcp": cmd_assets_mcp,
    "futures-foreign": cmd_futures_foreign,
    "exchange-status": cmd_exchange_status,
    "holdings-feed": cmd_holdings_feed,
    "holdings-note": cmd_holdings_note,
    "allocation": cmd_allocation,
    "reflection": cmd_reflection,
    "train": cmd_train,
    "telegram": cmd_telegram,
    "news": cmd_news,
    "news-alert": cmd_news_alert,
    "test": cmd_test,
    "dashboard": cmd_dashboard,
    "all": cmd_all,
}


# Lệnh ghi kho mà 3 nút pipeline dashboard + task Daily gọi ⇒ giữ marker
# `_meta/pipeline_running.json` để máy kia không bấm chạy trùng (Dropbox).
_PIPELINE_MARKED = ("all", "sync")

# Lệnh chạy LÂU ⇒ giữ máy thức tới khi xong. 05/11: desktop ngủ 18:19→20:58 GIỮA task Daily
# (Windows không coi tiến trình python là "đang bận"), đông cứng 2,5 giờ rồi bị trần 240′ tính
# theo giờ thực giết lúc 22:00 — mất brief tối, phải bấm chạy bù 23:17. Màn hình vẫn được tắt.
_KEEP_AWAKE = ("all", "sync", "weekend", "fundamentals-catchup")
_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


@contextlib.contextmanager
def _keep_awake(subcommand: str):
    """Chặn Windows ngủ do rảnh (SetThreadExecutionState) trong lúc lệnh chạy; ra khỏi thì trả.
    Best-effort: không phải Windows / lỗi ctypes ⇒ no-op. Tắt: VNSTOCK_KEEP_AWAKE=0."""
    on = (subcommand in _KEEP_AWAKE and sys.platform == "win32"
          and os.environ.get("VNSTOCK_KEEP_AWAKE", "1").strip() != "0")
    kernel = None
    if on:
        try:
            import ctypes
            kernel = ctypes.windll.kernel32
            if not kernel.SetThreadExecutionState(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED):
                kernel = None
        except Exception:                        # noqa: BLE001 — giữ thức là phụ, pipeline là chính
            kernel = None
    try:
        yield kernel is not None
    finally:
        if kernel is not None:
            try:
                kernel.SetThreadExecutionState(_ES_CONTINUOUS)
            except Exception:                    # noqa: BLE001
                pass


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    note = " ".join(argv if argv is not None else sys.argv[1:])
    _install_run_log(note)
    handler = _DISPATCH[args.subcommand]
    marker = contextlib.nullcontext()
    if args.subcommand in _PIPELINE_MARKED:
        from vnstock_pipeline_marker import held
        marker = held(REPO_ROOT / args.warehouse, note)
    with marker, _keep_awake(args.subcommand):
        rc = handler(args)
    print(f"[run.py] {args.subcommand} → exit {rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
