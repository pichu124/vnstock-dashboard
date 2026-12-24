"""
Anomaly Agent — flag "phi logic" data points for manual review.

Scope
-----
The contracts layer (vnstock_contracts) rejects structurally impossible rows
(price<=0, high<low, bad ticker format). This module goes one step further
and flags statistically or regulatorially suspicious rows:

* **Price band breach** — daily % change exceeding the exchange's fluctuation
  limit. HOSE allows ±7% on a regular session (±20% on first-day IPO, ±10%
  after halts); HNX allows ±10%; UPCOM allows ±15%. We tolerate a small
  overshoot (`BAND_TOLERANCE_PCT`) because the vnstock data sometimes rounds.
* **OHLC outside band** — high or low exceeds the band; catches print errors.
* **Calendar gap** — >10 consecutive trading days missing between two bars.
  Often a halt, delisting, or a data hole we should backfill.
* **Volume spike** — volume > mean20 * `VOL_SPIKE_FACTOR` (default 5x) AND
  > mean20 + `VOL_SIGMA_GATE` * std20 (default 4σ). The dual-gate avoids
  false positives on illiquid tickers where std is dominated by zero-volume
  days, and tolerates the fat-tailed nature of VN trading volume.
* **Zero-volume price move** — volume == 0 but |chg| > 0. Usually a bad
  corporate-action ex-date that vnstock didn't clean.

Exchanges are looked up from the classifier's cache
(`_meta/industry_classification.parquet`). If that cache is missing, all
tickers are scanned with the most lenient (UPCOM 15%) band.

Usage
-----
    # Scan the whole warehouse for the last 60 trading days
    python vnstock_anomaly.py --lookback 60

    # One ticker, full history
    python vnstock_anomaly.py --ticker VCB --full

    # As a library
    from vnstock_anomaly import scan_ticker, scan_warehouse
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, asdict, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterable

import pandas as pd

from vnstock_exchange_map import exchange_on


DEFAULT_WAREHOUSE = Path("data_warehouse")
PRICES_SUBDIR = "prices"
META_SUBDIR = "_meta"

# ── Non-stock ticker filters (mirrors vnstock_updater._is_stock) ────────────
# Covered warrants:         CVRE2410, CVNM2101
_CW_VN = re.compile(r"^C[A-Z]{2,4}\d{4}$")
# Old bonds:                HDB124001, VBA121033
_CW_OLD = re.compile(r"^[A-Z]{2,4}\d{5,6}$")
# Futures (single-letter F):  BVBF2404
_FUT = re.compile(r"^[A-Z]{2,6}F\d{4}$")
# Index futures:            VN30F2404
_FUT2 = re.compile(r"^[A-Z]{2}\d{2}F\d{4}$")
# Index symbols to skip
_INDEX_SYMBOLS = {"VNINDEX", "VN30", "HNXINDEX", "HNX30", "UPCOM",
                  "UPINDEX", "UPCOM-INDEX"}


def _is_stock(symbol: str) -> bool:
    """True iff ``symbol`` looks like a real equity (not CW, bond, futures, index)."""
    if not symbol:
        return False
    s = symbol.strip().upper()
    if not s or not s[0].isalpha():
        # HNX internal derivatives start with digits (41I1F7000, 41I1G2000)
        return False
    if s in _INDEX_SYMBOLS:
        return False
    return not (
        _CW_VN.match(s) or _CW_OLD.match(s)
        or _FUT.match(s) or _FUT2.match(s)
    )

# Regulatory price bands by exchange (% of previous close)
BAND_PCT = {
    "HOSE": 7.0,
    "HNX": 10.0,
    "UPCOM": 15.0,
    # Unknown → use the loosest band so we don't spam false positives.
    "_UNKNOWN": 15.0,
}
BAND_TOLERANCE_PCT = 0.5          # allow 0.5pp overshoot — giá tham chiếu UPCOM
                                  # đôi khi lệch nhẹ so với previous close
MAX_GAP_DAYS = 10                 # > N trading days missing → flag
VOL_SPIKE_FACTOR = 5.0            # volume > mean20 * 5
VOL_SIGMA_GATE = 4.0              # and volume > mean20 + 4*std20 (fat-tailed)


# ─────────────────────────────────────────────────────────────────────────────
# Data model
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class Anomaly:
    ticker: str
    trading_date: str
    kind: str                     # "band", "ohlc", "gap", "vol_spike", "zero_vol_move"
    severity: str                 # "warn" | "fail"
    detail: str
    metrics: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class AnomalyReport:
    run_at: str
    tickers_scanned: int
    anomalies: list[Anomaly]

    def to_dict(self) -> dict:
        return {
            "run_at": self.run_at,
            "tickers_scanned": self.tickers_scanned,
            "total": len(self.anomalies),
            "by_kind": _count_by(self.anomalies, "kind"),
            "by_severity": _count_by(self.anomalies, "severity"),
            "anomalies": [a.to_dict() for a in self.anomalies],
        }


def _count_by(items: list[Anomaly], attr: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for it in items:
        k = getattr(it, attr)
        out[k] = out.get(k, 0) + 1
    return out


# ─────────────────────────────────────────────────────────────────────────────
# Exchange lookup
# ─────────────────────────────────────────────────────────────────────────────


def _load_exchange_map(warehouse: Path) -> dict[str, str]:
    """{mã: sàn TRƯỚC đợt HNX → HOSE}; `scan_ticker` tự đổi biên độ theo ngày từng nến."""
    try:
        from vnstock_exchange_map import HNX_HALT_FROM, load_exchange_map as _load
        return _load(warehouse, on=HNX_HALT_FROM)
    except Exception:
        return {}


def band_for(ticker: str, exchange_map: dict[str, str]) -> tuple[str, float]:
    ex = exchange_map.get(ticker.upper(), "_UNKNOWN")
    return ex, BAND_PCT[ex]


# ─────────────────────────────────────────────────────────────────────────────
# Core scan — per ticker
# ─────────────────────────────────────────────────────────────────────────────


def scan_ticker(
    df: pd.DataFrame,
    ticker: str,
    *,
    exchange: str = "_UNKNOWN",
    lookback: int | None = None,
    events: pd.DataFrame | None = None,
) -> list[Anomaly]:
    """
    Run all anomaly checks on a single ticker's daily OHLCV.

    ``df`` must have: time, open, high, low, close, volume. Sorted by time.
    ``lookback`` restricts the scan window to the last N **calendar days**
    (measured from the most recent bar in ``df``). Using calendar days
    instead of rows matters for illiquid tickers with sparse data: if we
    took the last N rows, we would silently scan bars from years ago and
    miss recent corp-action ex-dates that would otherwise suppress false
    positives.
    ``events`` is an optional DataFrame of corp-action events (from
    vnstock_adjust.load_events). When provided, bars whose trading date
    matches an ex-date are exempted from ``zero_vol_move`` (cash-div
    mechanical adjustment) and, for splits/bonuses, from the ``band`` and
    ``ohlc`` checks (price legitimately jumps by the split ratio).
    """
    if df is None or df.empty:
        return []
    df = df.copy()
    df["time"] = pd.to_datetime(df["time"])
    df = df.sort_values("time").reset_index(drop=True)

    # Build ex-date lookups {date: {type}} from events
    cash_ex: set[pd.Timestamp] = set()
    split_ex: set[pd.Timestamp] = set()
    if events is not None and not events.empty and "ex_date" in events.columns:
        evs = events.copy()
        evs["ex_date"] = pd.to_datetime(evs["ex_date"]).dt.normalize()
        for _, r in evs.iterrows():
            d = r["ex_date"]
            if pd.isna(d):
                continue
            t = str(r.get("type", "")).lower()
            if t == "cash":
                cash_ex.add(d)
            elif t in ("split", "bonus"):
                split_ex.add(d)
                cash_ex.add(d)  # any ex-date dampens zero-vol-move too

    out: list[Anomaly] = []
    listed = exchange

    # Compute derived columns once
    df["prev_close"] = df["close"].shift(1)
    df["chg_pct"] = (df["close"] - df["prev_close"]) / df["prev_close"] * 100
    df["hi_pct"] = (df["high"] - df["prev_close"]) / df["prev_close"] * 100
    df["lo_pct"] = (df["low"] - df["prev_close"]) / df["prev_close"] * 100
    df["vol_mean20"] = df["volume"].rolling(20, min_periods=5).mean()
    df["vol_std20"] = df["volume"].rolling(20, min_periods=5).std()
    df["gap_days"] = df["time"].diff().dt.days

    # Restrict to the last ``lookback`` calendar days from TODAY (not from
    # the ticker's last bar). For zombie tickers that stopped trading years
    # ago, this means zero bars in the window → zero anomalies, which is the
    # correct answer: we're not interested in dead-stock noise.
    if lookback:
        cutoff = pd.Timestamp(date.today()) - pd.Timedelta(days=lookback)
        scan = df[df["time"] >= cutoff]
    else:
        scan = df

    for _, row in scan.iterrows():
        prev_c = row.get("prev_close")
        chg = row.get("chg_pct")
        gap = row.get("gap_days")
        ts_norm = row["time"].normalize()
        ts = str(row["time"].date())
        exchange = exchange_on(ticker, listed, row["time"].date())      # HNX → HOSE từ 28/12/2026
        band = BAND_PCT.get(exchange, BAND_PCT["_UNKNOWN"]) + BAND_TOLERANCE_PCT

        on_cash_ex = ts_norm in cash_ex
        on_split_ex = ts_norm in split_ex
        # If the previous bar is more than MAX_GAP_DAYS behind, its close is
        # not a meaningful baseline — we emit the `gap` anomaly below and skip
        # price-change checks to avoid double-flagging (a 75% chg over a 4-year
        # gap is not a band breach, it's a stale baseline).
        stale_baseline = pd.notna(gap) and gap > MAX_GAP_DAYS

        # 1) close breaches the band
        #    Skip on split/bonus ex-date: price legitimately rescales.
        #    Skip when the baseline is stale.
        if (not on_split_ex and not stale_baseline
                and pd.notna(prev_c) and pd.notna(chg)
                and abs(chg) > band):
            sev = "fail" if abs(chg) > band * 1.5 else "warn"
            out.append(Anomaly(
                ticker=ticker, trading_date=ts, kind="band", severity=sev,
                detail=f"close chg {chg:+.2f}% exceeds {exchange} band ±{band:.2f}%",
                metrics={"chg_pct": round(float(chg), 3),
                         "exchange": exchange,
                         "prev_close": float(prev_c)},
            ))

        # 2) high/low outside the band (print errors)
        #    Also skipped on split ex-date or after a long gap.
        hi = row.get("hi_pct"); lo = row.get("lo_pct")
        if (not on_split_ex and not stale_baseline
                and pd.notna(hi) and hi > band * 1.05):
            out.append(Anomaly(
                ticker=ticker, trading_date=ts, kind="ohlc", severity="warn",
                detail=f"high {hi:+.2f}% > band +{band:.2f}%",
                metrics={"hi_pct": round(float(hi), 3)},
            ))
        if (not on_split_ex and not stale_baseline
                and pd.notna(lo) and lo < -band * 1.05):
            out.append(Anomaly(
                ticker=ticker, trading_date=ts, kind="ohlc", severity="warn",
                detail=f"low {lo:+.2f}% < band -{band:.2f}%",
                metrics={"lo_pct": round(float(lo), 3)},
            ))

        # 3) calendar gap
        gap = row.get("gap_days")
        if pd.notna(gap) and gap > MAX_GAP_DAYS:
            out.append(Anomaly(
                ticker=ticker, trading_date=ts, kind="gap", severity="warn",
                detail=f"{int(gap)}-day gap since previous bar",
                metrics={"gap_days": int(gap)},
            ))

        # 4) volume spike
        vm = row.get("vol_mean20"); vs = row.get("vol_std20")
        v = row.get("volume")
        if (pd.notna(vm) and pd.notna(vs) and vm > 0
                and v > vm * VOL_SPIKE_FACTOR
                and v > vm + VOL_SIGMA_GATE * vs):
            out.append(Anomaly(
                ticker=ticker, trading_date=ts, kind="vol_spike", severity="warn",
                detail=f"volume {int(v):,} vs mean20 {int(vm):,} "
                       f"(factor {v/vm:.1f}x)",
                metrics={"volume": int(v),
                         "mean20": float(vm),
                         "factor": round(float(v / vm), 2)},
            ))

        # 5) zero volume but price changed
        #    Skipped on any cash/split/bonus ex-date — price moved due to the
        #    mechanical corp-action adjustment, not a real print error.
        #    Also skipped when the baseline is stale (long gap), since `chg`
        #    is then meaningless.
        if (not on_cash_ex and not stale_baseline
                and pd.notna(v) and v == 0
                and pd.notna(chg) and abs(chg) > 0.5):
            out.append(Anomaly(
                ticker=ticker, trading_date=ts, kind="zero_vol_move",
                severity="fail",
                detail=f"volume=0 but close moved {chg:+.2f}%",
                metrics={"chg_pct": round(float(chg), 3)},
            ))

    return out


# ─────────────────────────────────────────────────────────────────────────────
# Warehouse scan
# ─────────────────────────────────────────────────────────────────────────────


def _iter_warehouse_tickers(warehouse: Path) -> Iterable[tuple[str, pd.DataFrame]]:
    prices_dir = warehouse / PRICES_SUBDIR
    if not prices_dir.exists():
        return
    for ticker_dir in sorted(prices_dir.glob("ticker=*")):
        if not ticker_dir.is_dir():
            continue
        ticker = ticker_dir.name.removeprefix("ticker=")
        frames: list[pd.DataFrame] = []
        for pq_file in sorted(ticker_dir.glob("year=*/*.parquet")):
            try:
                frames.append(pd.read_parquet(pq_file))
            except Exception:
                continue
        if not frames:
            continue
        df = pd.concat(frames, ignore_index=True)
        yield ticker, df


def scan_warehouse(
    warehouse: Path = DEFAULT_WAREHOUSE,
    *,
    lookback: int | None = 60,
    tickers: list[str] | None = None,
    stocks_only: bool = True,
) -> AnomalyReport:
    """
    Scan every ticker in the warehouse for anomalies.

    ``stocks_only=True`` (default) skips covered warrants, old-format bonds,
    futures, and market indices — these have legitimately wild OHLCV
    behaviour that would otherwise dominate the output. Disable it when
    you explicitly want to audit the full warehouse.

    Respects ``_meta/anomaly_whitelist.json`` — any (ticker, date, kind)
    tuple listed there is filtered from the output. Populate the whitelist
    via ``vnstock_remediate.add_to_whitelist`` or the ``remediate --action
    accept`` CLI.
    """
    exchange_map = _load_exchange_map(warehouse)

    # Load user-accepted anomalies
    try:
        from vnstock_remediate import load_whitelist
        whitelist = load_whitelist(warehouse)
    except Exception:
        whitelist = set()

    anomalies: list[Anomaly] = []
    scanned = 0
    skipped_non_stock = 0
    skipped_whitelisted = 0

    # Lazy import to avoid hard dep when vnstock_adjust isn't needed
    try:
        from vnstock_adjust import load_events
    except ImportError:
        load_events = None  # type: ignore
    try:
        from vnstock_corp_registry import get_events_for_ticker as _registry_get
    except ImportError:
        _registry_get = None  # type: ignore

    for ticker, df in _iter_warehouse_tickers(warehouse):
        if tickers and ticker not in tickers:
            continue
        if stocks_only and not _is_stock(ticker):
            skipped_non_stock += 1
            continue
        scanned += 1
        ex, _band = band_for(ticker, exchange_map)

        # Merge events from BOTH sources:
        #   1) Per-ticker capital_history cache (vnstock_adjust)
        #   2) Central corp_actions_registry (manual/cafef/etc.)
        # The registry wins on dedup (higher confidence by default).
        events = load_events(ticker, warehouse) if load_events else None
        if _registry_get is not None:
            try:
                reg_events = _registry_get(ticker, warehouse=warehouse)
            except Exception:
                reg_events = None
            if reg_events is not None and not reg_events.empty:
                if events is None or events.empty:
                    events = reg_events
                else:
                    # Concatenate, normalise schema for downstream scan_ticker.
                    # Drop all-NA columns before concat to silence the pandas
                    # 3.0 FutureWarning on deprecated empty-column dtype rules.
                    events = pd.concat(
                        [events.dropna(axis=1, how="all"),
                         reg_events.dropna(axis=1, how="all")],
                        ignore_index=True, sort=False,
                    )

        try:
            ticker_anomalies = scan_ticker(
                df, ticker, exchange=ex, lookback=lookback, events=events,
            )
        except Exception as e:
            print(f"[anomaly] {ticker}: {e}", file=sys.stderr)
            continue

        # Filter out user-accepted (whitelisted) entries
        if whitelist:
            kept = []
            for a in ticker_anomalies:
                key_specific = (a.ticker, a.trading_date, a.kind)
                key_any_kind = (a.ticker, a.trading_date, "*")
                if key_specific in whitelist or key_any_kind in whitelist:
                    skipped_whitelisted += 1
                    continue
                kept.append(a)
            ticker_anomalies = kept
        anomalies.extend(ticker_anomalies)

    if skipped_non_stock:
        print(f"[anomaly] skipped {skipped_non_stock} non-stock ticker(s) "
              f"(CW/bonds/futures/indices) — pass --include-non-stocks to override",
              file=sys.stderr)
    if skipped_whitelisted:
        print(f"[anomaly] skipped {skipped_whitelisted} whitelisted anomaly "
              f"entry(ies) — see _meta/anomaly_whitelist.json",
              file=sys.stderr)

    return AnomalyReport(
        run_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        tickers_scanned=scanned,
        anomalies=sorted(
            anomalies,
            key=lambda a: (a.severity != "fail", a.trading_date, a.ticker),
        ),
    )


def write_report(report: AnomalyReport, warehouse: Path = DEFAULT_WAREHOUSE) -> Path:
    meta_dir = warehouse / META_SUBDIR
    meta_dir.mkdir(parents=True, exist_ok=True)
    out = meta_dir / "anomalies.json"
    out.write_text(json.dumps(report.to_dict(), indent=2, default=str))
    return out


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--warehouse", default=str(DEFAULT_WAREHOUSE))
    ap.add_argument("--lookback", type=int, default=60,
                    help="Trailing rows to scan per ticker (0 = full history).")
    ap.add_argument("--ticker", action="append",
                    help="Limit scan to these ticker(s). Default: all.")
    ap.add_argument("--full", action="store_true",
                    help="Shortcut for --lookback 0 (scan entire history).")
    ap.add_argument("--include-non-stocks", action="store_true",
                    help="Include CW / bonds / futures / indices "
                         "(default: skip — they have legitimately wild OHLCV).")
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()

    lookback = None if args.full or args.lookback == 0 else args.lookback
    report = scan_warehouse(
        warehouse=Path(args.warehouse),
        lookback=lookback,
        tickers=args.ticker,
        stocks_only=not args.include_non_stocks,
    )
    summary = report.to_dict()
    print(f"[anomaly] scanned {summary['tickers_scanned']} tickers — "
          f"{summary['total']} anomalies "
          f"(by_kind={summary['by_kind']}, by_severity={summary['by_severity']})")
    for a in report.anomalies[:20]:
        print(f"  [{a.severity:4}] {a.kind:13} {a.ticker} {a.trading_date}: {a.detail}")

    if not args.no_write:
        out = write_report(report, Path(args.warehouse))
        print(f"[anomaly] wrote {out}")


if __name__ == "__main__":
    main()


__all__ = [
    "BAND_PCT", "BAND_TOLERANCE_PCT", "MAX_GAP_DAYS",
    "VOL_SPIKE_FACTOR", "VOL_SIGMA_GATE",
    "Anomaly", "AnomalyReport",
    "band_for", "scan_ticker", "scan_warehouse", "write_report",
]
