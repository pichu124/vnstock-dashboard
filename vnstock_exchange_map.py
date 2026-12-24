"""
Build / read a lightweight ticker → exchange map.

Why a separate module?
----------------------
vnstock_classifier.py produces `industry_classification.parquet` which
includes `exchange`, but running the full classifier requires AI API calls
per ticker (expensive). For the anomaly scanner we only need to know which
exchange a ticker trades on (HOSE / HNX / UPCOM) to apply the correct
price-band rule. That's cheap: one ``Reference().equity.list()`` call
returns the entire listing with an ``exchange`` column.

This module:
* ``build_exchange_map(warehouse)`` — fetches the listing from vnstock
  and writes `_meta/exchange_map.json` as a simple `{ticker: exchange}`.
* ``load_exchange_map(warehouse)`` — reads both sources (classifier parquet
  + exchange_map.json) and returns the merged dict.

Safe to run many times — each call overwrites atomically.

CLI
---
    python vnstock_exchange_map.py --build
    python vnstock_exchange_map.py --show VCB FPT
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path


DEFAULT_WAREHOUSE = Path("data_warehouse")
META_SUBDIR = "_meta"
MAP_FILE = "exchange_map.json"
EXCHANGES = ("HOSE", "HNX", "UPCOM")

# ── HNX → HOSE ───────────────────────────────────────────────────────────────
# Cổ phiếu niêm yết HNX giao dịch phiên cuối 23/12/2026, nghỉ 24–25/12, sang HOSE từ 28/12: biên độ
# ±7% ngay phiên đầu, giá tham chiếu = đóng cửa 23/12; HNX-Index và HNX30 dừng tính. HNX không còn
# niêm yết cổ phiếu nên danh sách này không đổi nữa. Lấy 24/12/2026 từ SSI (299 mã); Finhay cũng
# đếm 299, 50 mã đầu trùng khớp. Dùng danh sách thay cho nhãn sàn trong kho vì nhãn chỉ cập nhật
# bằng tay (`run.py refresh-metadata`) và nguồn sẽ đổi hết sang HOSE.
HNX_HALT_FROM = date(2026, 12, 24)
HNX_MOVE_DATE = date(2026, 12, 28)
HNX_MOVED = frozenset("""
ADC ALT AMC AME AMV API APS ARM ATS BAB BAX BBS BCC BCF BED BKC BNA BPC BTS BTW BVS BXH C69 CAG CAN
CAP CAR CCR CDN CEO CET CIA CJC CKV CLH CLM CMC CMS CPC CSC CST CTB CTP CTT CX8 D11 DAD DAE DC2 DHP
DHT DIH DL1 DNC DNP DP3 DS3 DST DTD DTG DTK DVM DXP EBS ECI EID EVS FID GDW GIC GKM GLT GMA GMX HAD
HAT HBS HCC HCT HDA HEV HGM HHC HJS HKT HLC HLD HMH HMR HOM HTC HUT HVT ICG IDC IDJ IDV INC INN IPA
ITQ IVS KDM KHS KKC KMT KSD KSF KST KSV KTS L14 L18 L40 LAS LBE LCD LDP LHC LIG MAC MAS MBG MBS MCC
MCF MCO MDC MED MEL MIC MKV MST MVB NAG NAP NBC NBP NBW NDN NDX NET NFC NHC NRC NSH NST NTH NTP NVB
OCH ONE PBP PCE PCH PCT PDB PEN PGN PGS PGT PHN PIA PIC PJC PLC PMB PMC PMP PMS POT PPE PPP PPS PPT
PPY PRC PRE PSC PSD PSE PSI PSW PTD PTI PTS PTX PV2 PVB PVC PVG PVI PVS QHD QST QTC RCL S55 S99 SAF
SCG SCI SD5 SD9 SDC SDG SDN SDU SEB SED SFN SGC SGD SGH SHE SHN SHS SJ1 SJE SLS SMN SMT SPC SRA SSM
STC STP SVN SZB TA9 TD6 TDT TET TFC THB THD THS THT TIG TJC TKU TMB TMC TMX TNG TOT TPP TSB TTC TTH
TTL TTT TV3 TV4 TVC TVD TXM UNI V12 V21 VBC VC1 VC2 VC3 VC6 VC7 VC9 VCC VCM VCS VDL VE1 VE3 VE4 VFS
VGP VGS VHE VHL VIF VIG VIT VLA VMC VMS VNC VNF VNR VNT VSA VSM VTC VTH VTJ VTV VTZ WCS WSS X20
""".split())
_RETIRED_INDICES = frozenset({"HNX", "HNXINDEX", "HNX30"})


def hnx_halted(day: date) -> bool:
    """True trong lúc cổ phiếu HNX nghỉ chuyển sàn (24–27/12/2026)."""
    return HNX_HALT_FROM <= day < HNX_MOVE_DATE


def exchange_on(ticker: str, label: str, day: date) -> str:
    """Sàn của `ticker` vào ngày `day` khi kho ghi nhãn `label` (trước hay sau đợt chuyển đều được).
    "" = không rõ: nhãn HNX cũ của mã không nằm trong đợt chuyển (vd đã xuống UPCoM)."""
    if ticker in HNX_MOVED and label in ("HNX", "HOSE"):
        return "HOSE" if day >= HNX_MOVE_DATE else "HNX"
    return "" if label == "HNX" and day >= HNX_MOVE_DATE else label


def live_indices(names, on: "date | None" = None) -> list:
    """`names` bỏ các chỉ số HNX đã dừng tính (từ 28/12/2026) vào ngày `on` (mặc định hôm nay)."""
    if (on or date.today()) < HNX_MOVE_DATE:
        return list(names)
    return [n for n in names if n not in _RETIRED_INDICES]


def hnx_move_note(today: "date | None" = None) -> str:
    """Dòng báo cho trang Tổng quan quanh ngày chuyển sàn; "" ngoài 24/12/2026–08/01/2027."""
    today = today or date.today()
    if hnx_halted(today):
        return ("Cổ phiếu HNX nghỉ giao dịch 24–25/12 để chuyển sang HOSE, nên không có giá hai phiên "
                "này là đúng, không phải thiếu dữ liệu. Từ 28/12: biên độ ±7%, giá tham chiếu là "
                "giá đóng cửa 23/12.")
    if HNX_MOVE_DATE <= today <= date(2027, 1, 8):
        return ("Từ 28/12 cổ phiếu HNX giao dịch trên HOSE (biên độ ±7%) và được tính vào VN-Index. "
                "HNX-Index và HNX30 đã dừng tính nên không còn trong các bảng.")
    return ""


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────


def load_exchange_map(warehouse: Path = DEFAULT_WAREHOUSE,
                      on: "date | None" = None) -> dict[str, str]:
    """{mã: sàn} vào ngày `on` (mặc định hôm nay), dù nhãn trong kho ghi trước hay sau 28/12/2026."""
    day = on or date.today()
    return {t: ex for t, label in _labels(warehouse).items()
            if (ex := exchange_on(t, label, day))}


def _labels(warehouse: Path) -> dict[str, str]:
    """Merge exchange_map.json with the classifier's parquet, latter wins."""
    out: dict[str, str] = {}

    # 1) Cheap JSON map first
    path = Path(warehouse) / META_SUBDIR / MAP_FILE
    if path.exists():
        try:
            raw = json.loads(path.read_text())
            if isinstance(raw, dict):
                for k, v in raw.items():
                    ex = _normalise_exchange(v)
                    if ex:
                        out[str(k).upper()] = ex
        except Exception:
            pass

    # 2) Classifier parquet — more authoritative when present
    cls_path = Path(warehouse) / META_SUBDIR / "industry_classification.parquet"
    if cls_path.exists():
        try:
            import pandas as pd
            df = pd.read_parquet(cls_path)
            if "ticker" in df.columns and "exchange" in df.columns:
                for _, row in df[["ticker", "exchange"]].dropna().iterrows():
                    ex = _normalise_exchange(row["exchange"])
                    if ex:
                        out[str(row["ticker"]).upper()] = ex
        except Exception:
            pass

    return out


def build_exchange_map(
    warehouse: Path = DEFAULT_WAREHOUSE,
    *,
    verbose: bool = False,
) -> dict[str, str]:
    """Fetch ticker → exchange from vnstock listing API and persist.

    One call: ``vnstock.Reference().equity.list()`` (thế hệ 6) returns ALL
    tickers with an ``exchange`` column. Source is chosen once in
    ``vnstock_auth.configure_sources`` (``VNSTOCK_SOURCE`` in ``.env``).

    On a vnstock error (no source, rate limit, network…) or an empty listing,
    returns ``{}`` and leaves the existing file untouched.
    """
    from vnstock.errors import VnstockError

    try:
        mapping = _fetch_via_reference()
    except VnstockError as e:
        if verbose:
            print(f"[exchange_map] Reference.equity.list failed "
                  f"({getattr(e, 'code', None) or type(e).__name__}): {e}")
        return {}

    if not mapping:
        if verbose:
            print("[exchange_map] Reference.equity.list: empty result — file unchanged")
        return mapping

    _atomic_write(Path(warehouse) / META_SUBDIR / MAP_FILE, mapping)
    if verbose:
        print(f"[exchange_map] wrote {len(mapping)} tickers → "
              f"{Path(warehouse) / META_SUBDIR / MAP_FILE}")
    return mapping


def _fetch_via_reference() -> dict[str, str]:
    """``Reference().equity.list()`` — every listed ticker with its ``exchange``."""
    from vnstock import Reference
    from vnstock_auth import ensure_api_key

    ensure_api_key()
    df = Reference().equity.list()
    if df is None or len(df) == 0:
        return {}
    return _dataframe_to_map(df)


def _dataframe_to_map(df) -> dict[str, str]:
    """Extract {ticker: exchange} from any DataFrame with a symbol + exchange col."""
    import pandas as pd

    sym_col = _pick_ticker_column(df.columns)
    if sym_col is None:
        return {}
    ex_col = _pick_exchange_column(df.columns)
    if ex_col is None:
        return {}

    out: dict[str, str] = {}
    sub = df[[sym_col, ex_col]].dropna()
    for _, row in sub.iterrows():
        sym = str(row[sym_col]).strip().upper()
        ex = _normalise_exchange(row[ex_col])
        if sym and ex:
            out[sym] = ex
    return out


def _pick_exchange_column(columns) -> str | None:
    for c in columns:
        lc = str(c).lower()
        if lc in ("exchange", "listing_exchange", "ex",
                  "exchange_code", "board"):
            return c
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Internals
# ─────────────────────────────────────────────────────────────────────────────


def _pick_ticker_column(columns) -> str | None:
    for c in columns:
        if str(c).lower() in ("ticker", "symbol", "code",
                              "stocksymbol", "stock_symbol"):
            return c
    # Last-resort: use the first column
    return columns[0] if len(columns) > 0 else None


def _normalise_exchange(value) -> str:
    if value is None:
        return ""
    v = str(value).strip().upper()
    if v in ("HOSE", "HSX") or "HO" in v or "HSX" in v:
        return "HOSE"
    if v in ("HNX",) or "HN" in v:
        return "HNX"
    if v in ("UPCOM", "UPCOM-INDEX", "UPINDEX") or "UP" in v:
        return "UPCOM"
    return ""


def _atomic_write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True,
                                   ensure_ascii=False))
        os.replace(str(tmp), str(path))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except Exception:
                pass


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--warehouse", default=str(DEFAULT_WAREHOUSE))
    ap.add_argument("--build", action="store_true",
                    help="Fetch listings and write _meta/exchange_map.json")
    ap.add_argument("--show", nargs="*", metavar="TICKER",
                    help="Print the exchange for given tickers")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    if args.build:
        m = build_exchange_map(Path(args.warehouse), verbose=args.verbose)
        print(f"[exchange_map] wrote {len(m)} tickers")
    if args.show:
        mp = load_exchange_map(Path(args.warehouse))
        for t in args.show:
            print(f"{t}: {mp.get(t.upper(), '_UNKNOWN')}")
    if not args.build and not args.show:
        ap.print_help()


if __name__ == "__main__":
    main()


__all__ = ["build_exchange_map", "load_exchange_map", "EXCHANGES"]
