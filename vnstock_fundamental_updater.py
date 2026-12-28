"""
vnstock_fundamental_updater.py — Tải P/E, ROE toàn thị trường → Warehouse
===========================================================================
Gọi vnstock API để lấy ratio fundamentals cho tất cả cổ phiếu,
lưu vào data_warehouse/_meta/fundamentals.parquet

Run:
  python vnstock_fundamental_updater.py              # Cập nhật tất cả
  python vnstock_fundamental_updater.py --force --workers 8   # Refetch NHANH cả kho
  python vnstock_fundamental_updater.py --tickers VCB FPT HPG  # Cụ thể
  python vnstock_fundamental_updater.py --force --workers 4 --delay 1 --min-age-days 1
                                                     # Chạy bù phần lượt trước bỏ dở
  python vnstock_fundamental_updater.py --check      # Xem trạng thái
  python vnstock_fundamental_updater.py --report     # Báo cáo thống kê

--workers N (mặc định 1 = tuần tự cũ): fetch song song N luồng — mirror đúng
pattern ⚡ của vnstock_updater (fetch I/O-bound, ~3 call API/mã ≈ 7s → full
--force 1.754 mã tuần tự mất ~3.5 GIỜ, 8 luồng còn ~25-30 phút). Ghi file vẫn
CHỈ ở luồng chính (batch save) nên an toàn. API rate-limit (nhiều ✗ lỗi) →
giảm --workers 4.

⚠️ Số đo trên là của DÒNG CŨ. vnstock thế hệ 6, đo 🖥️ 14/11 với `--workers 4
--delay 1`: 939 mã / 2h42 ≈ 5,8 mã/phút, 0 lỗi ⇒ lượt đủ 1.754 mã ≈ 5 GIỜ, quá trần
180′ của task Weekend (lượt T7 14/11 bị cắt ở lô 850, `LastTaskResult 267014`).
Vì vậy thứ tự chạy là "mã lâu chưa được kiểm nhất trước" (sổ
`_meta/fundamentals_checked.json`, `vnstock_fund_checked`): lượt bị cắt thì lượt sau
đi tiếp phần còn lại; ~850 mã/lượt ⇒ mỗi mã được hỏi lại trong ≤ 21 ngày (hai thứ Bảy
phủ 1.700/1.754, ~54 mã đợi lượt thứ ba). Muốn đủ trong MỘT ngày thì chạy bù bằng
`--force --min-age-days 1`. Chưa đo `--workers 8` trên thế hệ 6.

Schedule: Chạy 1 lần/tuần (Task Scheduler hoặc cron); mùa BCTC (giữa tháng
1/4/7/10) chạy thêm `--force --workers 8`.
"""

import argparse
import json
import os
import socket
import threading
import time
import warnings
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from rich.console import Console
from rich.progress import (BarColumn, MofNCompleteColumn, Progress,
                           SpinnerColumn, TaskProgressColumn, TextColumn,
                           TimeElapsedColumn)
from rich.table import Table
from rich import box

import vnstock_source_keys
from vnstock_fund_checked import (LEDGER_NAME as CHECKED_LEDGER_NAME,
                                 checked_within, fetch_order, last_checked,
                                 load as load_checked, save as save_checked)
from vnstock_fund_periods import (LEDGER_NAME as PERIODS_LEDGER_NAME,
                                 record_frame, row_period_label)

warnings.filterwarnings("ignore")
from vnstock_auth import keep_schema_warnings
from vnstock_rollup import StoreUnreadable, read_existing

keep_schema_warnings()
console = Console()

WAREHOUSE     = Path("data_warehouse")
PRICES_DIR    = WAREHOUSE / "prices"
META_DIR      = WAREHOUSE / "_meta"
FUND_PATH     = META_DIR / "fundamentals.parquet"
INDUSTRY_PATH = META_DIR / "industry_classification.parquet"

META_DIR.mkdir(parents=True, exist_ok=True)


# ═════════════════════════════════════════════════════════════════════════════
# Helpers
# ═════════════════════════════════════════════════════════════════════════════

def _get_stock_tickers() -> list[str]:
    """Lấy danh sách ticker từ warehouse, lọc CW/futures."""
    import re
    _CW  = re.compile(r"^C[A-Z]{2,4}\d{4}$")
    _OLD = re.compile(r"^[A-Z]{2,4}\d{5,6}$")
    _FUT = re.compile(r"^[A-Z]{2,6}F\d{4}$")

    def ok(s: str) -> bool:
        s = s.upper()
        return bool(s) and not s[0].isdigit() and \
               not (_CW.match(s) or _OLD.match(s) or _FUT.match(s))

    return sorted([
        p.name.replace("ticker=", "")
        for p in PRICES_DIR.iterdir()
        if p.is_dir() and p.name.startswith("ticker=")
        and ok(p.name.replace("ticker=", ""))
    ])


def _load_existing() -> pd.DataFrame:
    """Load bảng fundamentals hiện có; chưa có file ⇒ rỗng. Có mà không đọc được ⇒ ném
    `StoreUnreadable`: coi là rỗng thì lượt ghi kế xoá cả kho (tái hiện 23/12: 300 → 3 dòng)."""
    return read_existing(Path(FUND_PATH), lambda p: pq.read_table(str(p)).to_pandas(), pd.DataFrame())


def _say_unreadable(e: StoreUnreadable) -> int:
    console.print(f"[red]⛔ KHÔNG đọc được kho cơ bản: {e}[/red]", soft_wrap=True)
    return EXIT_STORE_UNREADABLE


def _save(df: pd.DataFrame):
    """Lưu bảng fundamentals ra Parquet."""
    schema = pa.schema([
        pa.field("ticker",          pa.string()),
        pa.field("pe",              pa.float64()),
        pa.field("pb",              pa.float64()),
        pa.field("roe",             pa.float64()),
        pa.field("roa",             pa.float64()),
        pa.field("eps",             pa.float64()),
        pa.field("net_margin",      pa.float64()),
        pa.field("gross_margin",    pa.float64()),
        pa.field("debt_ratio",      pa.float64()),
        pa.field("debt_to_equity",  pa.float64()),   # Nợ/Vốn chủ sở hữu (D/E)
        pa.field("operating_cf",    pa.float64()),   # LCT thuần từ HĐKD (tỷ VND)
        pa.field("updated_at",      pa.string()),
        # KỲ BCTC của hai số trên ("2025" · "2026-Q2" · "2026-LK3") — sổ kỳ
        # `fundamentals_periods.json` dựa vào đây để biết "có kỳ mới" (U75 pha 2).
        # KHÔNG vào `_has_new_cols`: thiếu cột thì chờ lượt --force T7, khỏi
        # refetch cả nghìn mã giữa tuần.
        pa.field("de_period",       pa.string()),
        pa.field("ocf_period",      pa.string()),
    ])
    for col in [f.name for f in schema]:
        if col not in df.columns:
            df[col] = None
    for col in ("de_period", "ocf_period"):
        df[col] = [v if isinstance(v, str) and v else None for v in df[col]]

    table = pa.Table.from_pandas(df[schema.names], schema=schema,
                                  preserve_index=False)
    # Nguyên tử: fundamentals nuôi mục Rủi ro của brief + (sắp tới) bộ lọc
    # chất lượng — file cụt giữa chừng là brief đọc thiếu nửa bảng mà không hay.
    from vnstock_parquet_io import write_table_atomic
    write_table_atomic(table, FUND_PATH, compression="snappy")
    _archive_monthly_snapshot(table)


def _record_periods(df: pd.DataFrame) -> None:
    """Gấp kỳ BCTC vào sổ `fundamentals_periods.json` CẠNH `FUND_PATH` (test
    chuyển FUND_PATH sang tmp là sổ đi theo — bài học U17). Best-effort."""
    ledger = Path(FUND_PATH).parent / PERIODS_LEDGER_NAME
    try:
        read_existing(ledger, lambda p: json.loads(p.read_text(encoding="utf-8")), {})  # hỏng ⇒ không ghi đè
        n = record_frame(df, ledger)
        if n:
            console.print(f"  [cyan]📑 Kỳ BCTC mới: {n} chỉ số (sổ kỳ đã ghi)[/cyan]")
    except Exception as e:
        console.print(f"[yellow]⚠ Không ghi được sổ kỳ BCTC: {e}[/yellow]")


def _checked_path() -> Path:
    """Sổ ngày-kiểm đi CẠNH `FUND_PATH` (test chuyển FUND_PATH sang tmp là sổ đi theo)."""
    return Path(FUND_PATH).parent / CHECKED_LEDGER_NAME


def _save_checked(checked: dict) -> None:
    """Best-effort: hỏng sổ chỉ làm lượt sau xếp hàng kém chính xác, không được
    làm hỏng lượt cập nhật (ghi nguyên tử qua `write_json_atomic` trong `save_checked`)."""
    try:
        save_checked(checked, _checked_path())
    except Exception as e:
        console.print(f"[yellow]⚠ Không ghi được sổ ngày kiểm: {e}[/yellow]")


# Lịch sử fundamentals THEO THỜI ĐIỂM — user chốt bật 13/08.
#
# Vì sao phải lưu: backtest "chọn cổ phiếu theo cơ bản" cần biết số liệu NHƯ
# ĐÃ BIẾT tại từng thời điểm (point-in-time). `fundamentals.parquet` bị ghi đè
# mỗi lần update nên quá khứ mất sạch — dùng số hôm nay cho ngày hôm qua là
# look-ahead, backtest đẹp giả. Ảnh chụp mất rồi thì KHÔNG tái tạo được (API
# chỉ trả hiện tại) — nên đây là state thật, ghi nguyên tử, có lưới
# `_MUST_BE_ATOMIC` canh. Chi phí ~1 file/tháng, vài trăm KB.
FUND_HISTORY_DIR = META_DIR / "fundamentals_history"


def _archive_monthly_snapshot(table, now=None) -> "Path | None":
    """Mỗi tháng giữ MỘT ảnh chụp `fundamentals-YYYY-MM.parquet`.

    Idempotent trong tháng: bản đầu của tháng thắng (không ghi đè — ảnh chụp
    càng gần đầu tháng càng gần "như đã biết lúc đó"). Best-effort: hỏng archive
    không được làm hỏng update chính. Trả path khi VỪA ghi, None khi bỏ qua.
    """
    from datetime import datetime as _dt
    try:
        stamp = (now or _dt.now()).strftime("%Y-%m")
        dest = FUND_HISTORY_DIR / f"fundamentals-{stamp}.parquet"
        if dest.exists():
            return None
        from vnstock_parquet_io import write_table_atomic
        write_table_atomic(table, dest, compression="snappy")
        return dest
    except Exception as e:
        console.print(f"[yellow]⚠ Không lưu được snapshot fundamentals: {e}[/yellow]")
        return None


# Tham số thế hệ 6 (`Fundamental().equity(t)`): tham số lạ ném `VNSTOCK_INPUT_PARAM`
# chứ không bị bỏ qua ⇒ MỘT bộ đúng, không thử nhiều bộ. `ratio` chỉ nhận
# `period, year`; BCTC nhận `company_type, period, lang, drop_empty, format` —
# `lang="en"` vì bộ dò nhãn bên dưới đọc tên chỉ tiêu tiếng Anh.
_RATIO_PARAMS = {"period": "year"}
_CF_PARAMS = {"period": "year", "lang": "en"}

# `ratio()` thế hệ 6 (hồ sơ v5) đặt tên cột snake_case; bộ dò `get_val` đọc nhãn
# bảng ratio dòng cũ ⇒ đổi tên ngay chỗ lấy. `debt_to_assets` (Nợ/Tổng TS — đúng nhãn
# "Tỷ lệ nợ/TS" của tab Phân tích) thay "Financial Leverage" dòng cũ: thế hệ 6 không có.
_RATIO_GEN6_LABELS = {
    "pe": "P/E", "pb": "P/B", "roe": "ROE (%)", "roa": "ROA (%)", "eps": "EPS (VND)",
    "net_margin": "After-tax Profit Margin (%)", "gross_margin": "Gross Margin (%)",
    "liabilities_to_equity": "Debt/Equity", "debt_to_assets": "Debt/Assets",
}


def _ratio_legacy_labels(df):
    """Bảng `ratio()` thế hệ 6 → nhãn dòng cũ, kỳ mới nhất lên đầu (cột `year`, `quarter`).
    Bảng dạng cũ (không có `year`) trả nguyên."""
    if df is None or "year" not in df.columns:
        return df
    keys = [c for c in ("year", "quarter") if c in df.columns]
    return (df.rename(columns=_RATIO_GEN6_LABELS)
              .sort_values(keys, ascending=False, na_position="last")
              .reset_index(drop=True))


def _statement_by_period(df):
    """BCTC thế hệ 6 dạng DÀI (`period, id, name, …, value`) → dạng code đọc: MỘT hàng mỗi
    kỳ (`report_period`), MỘT cột mỗi chỉ tiêu theo `name`, giữ thứ tự taxonomy (dòng tổng
    "Total liabilities and owners' equity" đứng SAU "Owners' equity"). Bảng không phải dạng
    dài trả nguyên."""
    if df is None or not {"period", "name", "value"} <= set(df.columns):
        return df
    names = list(pd.unique(df["name"]))
    wide = df.pivot_table(index="period", columns="name", values="value", aggfunc="first")
    wide = wide.reindex(columns=[n for n in names if n in wide.columns])
    return wide.rename_axis(columns=None).reset_index().rename(columns={"period": "report_period"})


# Lỗi nguồn mà `_try_statement` coi là "statement rỗng" — một mã nguồn không có BCTC là
# chuyện thường nên KHÔNG đổi thành lỗi, nhưng phải ĐẾM: lượt T7 21/11 nguồn câm 1.200+
# mã sau nửa đêm mà log chỉ ghi `0 errors`, không biết vì sao. Khoá = tên lớp[/code].
_SOURCE_ERRORS: Counter = Counter()
_SOURCE_ERROR_SAMPLES: dict = {}
_SOURCE_ERROR_LOCK = threading.Lock()
# Theo TỪNG MÃ: `_fetch_one` chạy trong luồng nên đếm thread-local rồi gom về dict theo mã.
# Mã rỗng mà có lỗi nguồn bị nuốt thì KHÔNG phải "nguồn trả lời rỗng" ⇒ không đóng dấu
# (review 25/11: nguồn chập chờn 1/5 lượt có số từng làm 300/300 mã bị đóng dấu).
_TLS = threading.local()
_TICKER_SOURCE_ERRORS: dict = {}
# Lỗi GẮN VỚI MÃ (route không đọc được cho mã này, nguồn báo mã/tham số mã sai) là một câu
# trả lời "mã này không có số" — tính như bảng rỗng, được đóng dấu. Mọi lỗi khác (mạng, nguồn
# ngừng, khoá, lớp lạ) là lỗi PHÍA NGUỒN ⇒ không đóng dấu. Mặc định = phía nguồn: lớp mới chưa
# biết thì thà hỏi lại còn hơn đóng dấu oan; doctor in tên lớp để bổ sung vào đây. Nguồn hỏng
# TOÀN BỘ theo kiểu "lỗi gắn với mã" vẫn bị bước đối chứng VCB/FPT bắt.
_TICKER_SCOPED_ERROR_CLASSES = frozenset({"UnsupportedError"})
_TICKER_SCOPED_ERROR_CODES = frozenset({"VNSTOCK_ROUTE_UNSUPPORTED", "VNSTOCK_INPUT_SOURCE_PARAM"})


def _is_ticker_scoped(e: BaseException) -> bool:
    return (type(e).__name__ in _TICKER_SCOPED_ERROR_CLASSES
            or getattr(e, "code", None) in _TICKER_SCOPED_ERROR_CODES)


def _note_source_error(e: BaseException) -> None:
    code = getattr(e, "code", None)
    key = type(e).__name__ + (f"/{code}" if code else "")
    if not _is_ticker_scoped(e):
        _TLS.n = getattr(_TLS, "n", 0) + 1
    vnstock_source_keys.refused_as_expired(e)        # `update` đọc `dead_key` để dừng ngay
    with _SOURCE_ERROR_LOCK:
        _SOURCE_ERRORS[key] += 1
        _SOURCE_ERROR_SAMPLES.setdefault(key, str(e)[:200])


def _reset_source_errors() -> None:
    with _SOURCE_ERROR_LOCK:
        _SOURCE_ERRORS.clear()
        _SOURCE_ERROR_SAMPLES.clear()
        _TICKER_SOURCE_ERRORS.clear()


def _had_source_error(ticker: str) -> bool:
    with _SOURCE_ERROR_LOCK:
        return bool(_TICKER_SOURCE_ERRORS.get(ticker))


def _source_error_summary() -> dict:
    with _SOURCE_ERROR_LOCK:
        return {k: {"count": n, "sample": _SOURCE_ERROR_SAMPLES.get(k, "")}
                for k, n in _SOURCE_ERRORS.most_common()}


def _try_statement(method, params):
    """Gọi MỘT hàm BCTC/ratio với ``params``; trả DataFrame (BCTC đã về dạng mỗi kỳ một
    hàng) hoặc None khi rỗng / nguồn không đọc được (`VnstockError`).

    `RateLimitError` KHÔNG nuốt: `_fetch_one` bọc `call_with_rate_limit_retry`, nó phải
    thấy lỗi để chờ rồi thử lại.
    """
    from vnstock.errors import RateLimitError, VnstockError
    try:
        df = method(**params)
    except RateLimitError:
        raise
    except VnstockError as e:
        _note_source_error(e)
        return None
    if df is None or not hasattr(df, "empty") or df.empty:
        return None
    return _statement_by_period(df)


def _fetch_ratios(ticker: str) -> dict:
    """
    Gọi `Fundamental().equity(t).ratio(period="year")` (qua mặt tiền) lấy ratio cho 1 ticker.
    Trả về dict với pe, pb, roe, roa, eps, net_margin, gross_margin, debt_ratio.
    """
    try:
        from vnstock_auth import get_vnstock
        fin = get_vnstock(ticker).finance
    except Exception as e:
        raise RuntimeError(f"API error: {e}")

    ratios = _ratio_legacy_labels(_try_statement(fin.ratio, _RATIO_PARAMS))
    if ratios is None or ratios.empty:
        return {}

    # iloc[0] can be a TTM/interim row where valuation ratios (P/E, ROE,
    # Debt/Equity) are NaN even though they exist in the annual row (seen on
    # VHM). Pick the most recent row that actually carries those values.
    ratio_row = _best_ratio_row(ratios)
    if ratio_row is None:
        return {}

    def get_val(df, *keys):
        """Tìm cột theo substring — hỗ trợ MultiIndex tuple."""
        for key in keys:
            key_lo = key.lower()
            for col in df.columns:
                col_str = (
                    " ".join(str(c) for c in col).lower()
                    if isinstance(col, tuple)
                    else str(col).lower()
                )
                if key_lo in col_str:
                    try:
                        v = ratio_row[col]
                        if v is None or (isinstance(v, float) and np.isnan(v)):
                            continue
                        return float(v)
                    except Exception:
                        continue
        return None

    def pct(v):
        """ROE/ROA/biên LN: `ratio()` thế hệ 6 ĐÃ là điểm phần trăm (hợp đồng nguồn `roe * 100`,
        cả hồ sơ v5) ⇒ KHÔNG nhân lại. Luật cũ "|v| ≤ 2 ⇒ ×100" làm ROA 1,7% thành 170%."""
        return round(v, 2) if v is not None else None

    # Nhãn tiếng Anh của bảng ratio dòng cũ (P/E, ROE (%), Debt/Equity, …) —
    # thế hệ 6 được đổi về đúng các nhãn này ở `_ratio_legacy_labels`. Nhãn
    # tiếng Việt giữ làm dự phòng.
    result = {
        "pe":           get_val(ratios, "p/e"),
        "pb":           get_val(ratios, "p/b"),
        "roe":          pct(get_val(ratios, "roe (%)", "roe")),
        "roa":          pct(get_val(ratios, "roa (%)", "roa")),
        "eps":          get_val(ratios, "eps (vnd)", "eps basic", "eps"),
        "net_margin":   pct(get_val(ratios, "after-tax profit margin",
                                    "net profit margin", "biên lợi nhuận ròng")),
        "gross_margin": pct(get_val(ratios, "gross margin", "biên lợi nhuận gộp")),
        "debt_ratio":   get_val(ratios, "financial leverage", "đòn bẩy tài chính",
                                "debt/assets"),
        # D/E = Nợ phải trả / Vốn chủ sở hữu. The VCI ratio table exposes it
        # directly under a few possible labels; fall back to None if absent
        # (the brief then derives nothing rather than guessing).
        "debt_to_equity": get_val(
            ratios, "nợ/vcsh", "nợ trên vốn chủ", "nợ/vốn chủ",
            "debt/equity", "debt to equity", "d/e",
        ),
    }
    result["de_period"] = (row_period_label(ratio_row)
                           if result["debt_to_equity"] is not None else None)
    return result


def _latest_row(df: "pd.DataFrame") -> "pd.Series | None":
    """Return the most recent fiscal-year row from a financial statement df.

    vnstock orders rows inconsistently across sources, so sort by any
    year-like column descending when present; otherwise assume row 0 is latest.
    """
    if df is None or df.empty:
        return None
    # VCI statements carry the fiscal period in "report_period"; other sources
    # use "year"/"năm"/"kỳ". Sort that column descending to get the latest row.
    for col in df.columns:
        col_str = (" ".join(str(c) for c in col) if isinstance(col, tuple) else str(col)).lower()
        if any(k in col_str for k in ("report_period", "period", "year", "năm", "kỳ")):
            try:
                return df.sort_values(col, ascending=False).iloc[0]
            except Exception:
                break
    return df.iloc[0]


def _best_ratio_row(df: "pd.DataFrame") -> "pd.Series | None":
    """Pick the most recent ratio row that actually carries valuation metrics.

    The VCI ratio table mixes annual and TTM/interim rows; iloc[0] can be an
    interim row where P/E, ROE and Debt/Equity are NaN (observed on VHM). Sort
    by report_period descending and return the first row that has a non-null
    value in any of P/E / ROE / Debt-to-Equity; fall back to row 0.
    """
    if df is None or df.empty:
        return None

    # Sort newest-first by the period column when present.
    sdf = df
    for col in df.columns:
        col_str = (" ".join(str(c) for c in col) if isinstance(col, tuple) else str(col)).lower()
        if "report_period" in col_str or "year id" in col_str or col_str == "period":
            try:
                sdf = df.sort_values(col, ascending=False)
                break
            except Exception:
                pass

    # Columns that signal a "real" ratio row.
    key_cols = []
    for col in df.columns:
        cs = (" ".join(str(c) for c in col).lower() if isinstance(col, tuple) else str(col).lower())
        if cs in ("p/e", "p/b") or "roe (%)" in cs or "debt to equity" in cs or "debt/equity" in cs:
            key_cols.append(col)

    if key_cols:
        for _, row in sdf.iterrows():
            for kc in key_cols:
                try:
                    v = row[kc]
                except Exception:
                    continue
                if v is not None and not (isinstance(v, float) and np.isnan(v)):
                    return row
    return sdf.iloc[0]


def _operating_cf_from_row(row) -> float | None:
    """Find net operating cash flow (raw VND) in a cash-flow statement row.

    Banks label it "Net cash from operating activities"; non-banks use
    variants like "Net cash flows from operating activities". Match any column
    containing net + cash + operating while excluding section subtotals and
    the "before CIT / changes in working capital" intermediate lines.
    """
    # 1. Specific labels first (covers Vietnamese sources + exact bank label)
    for key in (
        "lưu chuyển tiền thuần từ hoạt động kinh doanh",
        "lưu chuyển tiền thuần từ hđ kinh doanh",
        "net cash from operating",
        "operating cash flow",
        "lct thuần từ hđkd",
    ):
        for col in row.index:
            cs = (" ".join(str(c) for c in col).lower()
                  if isinstance(col, tuple) else str(col).lower())
            if key in cs:
                try:
                    v = row[col]
                    if v is not None and not (isinstance(v, float) and np.isnan(v)):
                        return float(v)
                except Exception:
                    continue

    # 2. Robust fallback: net + cash + operating, minus subtotal/intermediate lines
    _exclude = ("before", "investing", "financing", "changes", "working")
    for col in row.index:
        cs = (" ".join(str(c) for c in col).lower()
              if isinstance(col, tuple) else str(col).lower())
        if all(w in cs for w in ("net", "cash", "operating")) and \
           not any(x in cs for x in _exclude):
            try:
                v = row[col]
                if v is not None and not (isinstance(v, float) and np.isnan(v)):
                    return float(v)
            except Exception:
                continue
    return None


def _annual_operating_cf(df: "pd.DataFrame") -> float | None:
    """Giá trị của `_annual_operating_cf_period` (giữ chữ ký cũ cho chỗ gọi/test)."""
    return _annual_operating_cf_period(df)[0]


def _annual_operating_cf_period(df: "pd.DataFrame") -> "tuple[float | None, str | None]":
    """(Op.CF, nhãn kỳ). Nhãn: "2025" khi lấy dòng năm thuần (hoặc đủ 4 quý),
    "2026-LK3" khi chỉ cộng được 3 quý của năm đích. Không parse được năm ⇒ None.

    Operating cash flow of the most recent COMPLETE fiscal year (raw VND).

    Robust to annual vs quarterly statements and excludes the in-progress
    current year — which is what produced the misleading FPT figures: VCI's
    cash_flow spans many years; the single latest row was the partial current
    year (2026 Q1 working-capital outflow → -2,847.8 tỷ), and naive
    quarterly-summing instead added several years (→ +9,795 tỷ). Both wrong.

    Parse the fiscal year from report_period, take the most recent year strictly
    before the current calendar year (the last completed year), and SUM every
    row of that year: 1 row for annual data, ~4 for quarterly. Falls back to the
    latest row only when no year is parseable.
    """
    if df is None or df.empty:
        return None, None
    import re as _re
    from datetime import date as _date

    period_col = None
    for col in df.columns:
        cs = (" ".join(str(c) for c in col) if isinstance(col, tuple) else str(col)).lower()
        if any(k in cs for k in ("report_period", "period", "year", "năm", "kỳ")):
            period_col = col
            break

    def _yr(v) -> "int | None":
        m = _re.search(r"(?:19|20)\d{2}", str(v))
        return int(m.group()) if m else None

    if period_col is not None:
        yrs = [_yr(v) for v in df[period_col]]
        if any(y is not None for y in yrs):
            cur = _date.today().year
            present = [y for y in yrs if y is not None]
            complete = [y for y in present if y < cur]   # exclude in-progress year
            target = max(complete) if complete else max(present)

            # VCI mixes a pure-year annual row ("2025") with quarterly rows
            # ("2025-Q1"…). Prefer the single annual row to avoid double-counting
            # (annual + 4 quarters = 2×); only sum quarters when no annual row.
            def _is_pure_year(v) -> bool:
                return bool(_re.fullmatch(r"\s*(?:19|20)\d{2}(?:\.0)?\s*", str(v)))

            target_idx = [i for i, y in enumerate(yrs) if y == target]
            annual_idx = [i for i in target_idx
                          if _is_pure_year(df.iloc[i][period_col])]
            use_idx = annual_idx or target_idx
            vals = [v for i in use_idx
                    if (v := _operating_cf_from_row(df.iloc[i])) is not None]
            if not vals:
                return None, None
            label = (str(target) if annual_idx or len(vals) >= 4
                     else f"{target}-LK{len(vals)}")
            return sum(vals), label

    row = _latest_row(df)
    return (_operating_cf_from_row(row) if row is not None else None), None


def _fetch_cash_flow(ticker: str) -> dict:
    """Fetch latest annual / TTM net operating cash flow (tỷ VND) for one ticker.

    Returns {"operating_cf": <tỷ VND>} or {} when the source has no statement
    (`VnstockError`) — best-effort; `RateLimitError` propagates to the retry wrapper.
    """
    from vnstock_auth import get_vnstock
    cf = _try_statement(get_vnstock(ticker).finance.cash_flow, _CF_PARAMS)

    val, label = _annual_operating_cf_period(cf)
    if val is None:
        return {}
    return {"operating_cf": round(val / 1e9, 1),  # raw VND → tỷ VND
            "ocf_period": label}


def _row_find_all(row, *words) -> float | None:
    """Return the value of the row cell whose column name contains ALL given
    words (case-insensitive). Robust to punctuation/apostrophes, e.g.
    ("owner", "equity") matches "OWNER'S EQUITY"."""
    wanted = [w.lower() for w in words]
    for col in row.index:
        col_str = (
            " ".join(str(c) for c in col).lower()
            if isinstance(col, tuple) else str(col).lower()
        )
        if all(w in col_str for w in wanted):
            try:
                v = row[col]
                if v is None or (isinstance(v, float) and np.isnan(v)):
                    continue
                return float(v)
            except Exception:
                continue
    return None


def _fetch_debt_to_equity(ticker: str) -> float | None:
    """Compute D/E = Tổng nợ phải trả / Vốn chủ sở hữu from the balance sheet.

    More reliable than the ratio table's Debt/Equity, which VCI leaves at 0
    for banks. Returns None when the source has no statement. Units cancel.
    """
    from vnstock_auth import get_vnstock
    bs = _try_statement(get_vnstock(ticker).finance.balance_sheet, _CF_PARAMS)
    row = _latest_row(bs)
    if row is None:
        return None
    liab = _row_find_all(row, "total", "liabilities")
    eq   = _row_find_all(row, "owner", "equity")
    if eq is None:  # some sources label it just "Equity"
        eq = _row_find_all(row, "vốn chủ sở hữu")
    if liab is not None and eq:
        try:
            return round(liab / eq, 2)
        except Exception:
            return None
    return None


# ═════════════════════════════════════════════════════════════════════════════
# Main updater
# ═════════════════════════════════════════════════════════════════════════════

def _fetch_one(ticker: str, delay: float) -> "tuple[str, dict | None, str | None]":
    """Fetch trọn bộ statement cho MỘT mã — trả ``(ticker, data|None, error|None)``.

    ``data=None, error=None`` = statement rỗng (caller quyết giữ data cũ hay ghi
    placeholder). Tách khỏi vòng lặp chính để chạy được cả tuần tự lẫn
    ThreadPoolExecutor (fetch I/O-bound); KHÔNG đụng file/console ở đây —
    mọi ghi/in đều ở luồng chính.
    """
    # Mỗi call API bọc call_with_rate_limit_retry: chạm trần (thế hệ 6:
    # `RateLimitError`, `_try_statement` để nó lọt ra) → helper chờ rồi thử lại;
    # hết lượt → RuntimeError (Exception thường) để except dưới đếm thành 1 mã
    # lỗi. Không in gì ở đây (worker thread).
    from vnstock_ratelimit import call_with_rate_limit_retry as _rl, is_rate_limit
    _TLS.n = 0
    try:
        data = _rl(_fetch_ratios, ticker)
        # "Usable" = at least one non-None ratio value (a dict of all
        # None means the statement was empty / unparseable).
        if not (data and any(v is not None for v in data.values())):
            return ticker, None, None
        # Cash flow is a second (slower) statement call — merge it in.
        # Failure here is non-fatal: the ratio data still gets saved.
        try:
            data.update(_rl(_fetch_cash_flow, ticker))
        except Exception as e:
            if is_rate_limit(e):          # bị từ chối ≠ mã không có báo cáo: giữ dòng cũ, lượt sau hỏi lại
                raise
        # Ratio table leaves Debt/Equity at 0 for banks → derive a
        # reliable D/E from the balance sheet when it's missing/0.
        if not data.get("debt_to_equity"):
            try:
                _de = _rl(_fetch_debt_to_equity, ticker)
                if _de is not None:
                    data["debt_to_equity"] = _de
                    # D/E từ bảng cân đối: nhãn kỳ của hàng ratio không còn
                    # đúng ⇒ bỏ (gần như chỉ ngân hàng — vốn bị loại khỏi bảng
                    # cực trị; mã không nhãn kỳ thì không sinh sự kiện kỳ mới).
                    data["de_period"] = None
            except Exception as e:
                if is_rate_limit(e):
                    raise
        if vnstock_source_keys.dead_key is not None:      # khoá chết giữa chừng: báo cáo phụ chưa hỏi được
            return ticker, None, "khoá API FHSC hết hạn"
        return ticker, data, None
    except Exception as e:
        if is_rate_limit(e):              # doctor đọc loại lỗi này ở `source_errors`
            _note_source_error(e.__cause__ or e)
        return ticker, None, str(e)
    finally:
        if getattr(_TLS, "n", 0):
            with _SOURCE_ERROR_LOCK:
                _TICKER_SOURCE_ERRORS[ticker] = _TLS.n
        time.sleep(delay)                 # throttle từng luồng (rate limit)


# Nguồn CÂM giữa lượt (vết T7 21/11): từ khoảng nửa đêm mọi mã đều rỗng. Một chuỗi rỗng
# dài tự nó không chứng minh gì — nhóm "giữ data cũ" (~160 mã nguồn không có số) đứng đầu
# hàng cũng là chuỗi rỗng. Nên cứ OUTAGE_STREAK mã rỗng liên tiếp thì hỏi một mã CHẮC có
# số: có ⇒ chuỗi kia rỗng thật, đóng dấu như thường; không (2 lần liền) ⇒ nguồn câm, DỪNG
# lượt, không đóng dấu chuỗi (lượt sau hỏi lại đúng từ đó). Chi phí: ≤ 3 lượt hỏi / 40 mã rỗng.
# Đuôi lượt (< 40 mã rỗng, không còn mã nào sau) chỉ có MỘT vòng đối chứng (VCB, FPT, mã vừa có số).
OUTAGE_STREAK  = 40
CANARY_TICKERS = ("VCB", "FPT")
CANARY_FAILS_TO_ABORT = 2    # một lần VCB tạm rỗng không được làm mất cả tuần
# Nguồn TỪ CHỐI vì quá tần suất (vết CN 27/12): 429 không kèm thời gian chờ ⇒ mỗi mã chờ
# 3 × 61 s rồi thành MÃ LỖI, mà bộ đếm trên chỉ đếm mã rỗng ⇒ lượt đi hết 1.754 mã (~22 giờ).
# Chừng này mã bị từ chối mà không mã nào được trả lời xen giữa ⇒ DỪNG (~6–9′ với 4 luồng).
# Không cần mã đối chứng: nguồn đã nói thẳng là nó từ chối. Nhiều luồng hơn thì ngưỡng là 2 vòng.
RATE_LIMIT_STREAK = 8
EXIT_SOURCE_SILENT = 3       # mã thoát khi DỪNG vì nguồn câm / từ chối (1 = traceback chưa bắt)
EXIT_STORE_UNREADABLE = 4    # mã thoát khi không đọc được `fundamentals.parquet` (chưa hỏi nguồn mã nào)
RUN_STATUS_NAME = "fundamentals_run.json"
LAST_RUN: dict = {}          # kết quả lượt gần nhất trong tiến trình này (CLI đọc để ra mã thoát)
# Chạy chồng (01/12): máy tắt cả cuối tuần ⇒ lúc bật máy task T7 + task chạy bù CN cùng khởi
# động. Hai tiến trình cùng ghi `fundamentals.parquet` + sổ ⇒ lần ghi sau ĐÈ MẤT kết quả lần
# trước. Lượt đến sau thấy trạng thái `running` của tiến trình KHÁC, mới cập nhật trong
# CONCURRENT_STALE_MIN phút ⇒ bỏ qua. Trạng thái được ghi mỗi lô (~9′ ở 5,8 mã/phút); lượt bị
# trần task giết để lại `running: true` cũ ⇒ quá ngưỡng là coi như đã chết.
CONCURRENT_STALE_MIN = 45
# Nhịp tim: luồng nền làm mới `updated_at` mỗi HEARTBEAT_S giây — một lô 50 mã có thể > 45′
# khi nguồn bắt chờ hạn mức (mỗi lượt gọi chờ tới 3 × 300 s), lượt sống không được bị coi là chết.
HEARTBEAT_S = 300


def _other_run_active() -> "dict | None":
    """Trạng thái của một lượt KHÁC đang chạy (tiến trình khác, cập nhật < 45′), hoặc None."""
    try:
        st = json.loads((Path(FUND_PATH).parent / RUN_STATUS_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(st, dict) or not st.get("running"):
        return None
    if st.get("pid") == os.getpid() and st.get("machine") == socket.gethostname():
        return None
    try:
        age = (datetime.now() - datetime.fromisoformat(
            str(st.get("updated_at") or st.get("started_at")))).total_seconds() / 60
    except ValueError:
        return None
    # Âm = máy ghi có đồng hồ nhanh hơn máy đọc: vẫn tin trong cửa sổ; lệch quá thì bỏ.
    return st if -CONCURRENT_STALE_MIN < age < CONCURRENT_STALE_MIN else None


def _source_alive(last_ok: "str | None") -> bool:
    """Nguồn còn trả số không: VCB, FPT, rồi mã vừa có số trong lượt (≤ 3 lượt hỏi). Mã lớn
    đi TRƯỚC — mã vừa có số có thể đang được nguồn cache, là đối chứng kém nhất. Lỗi khi
    hỏi một mã ⇒ thử mã kế, không kết luận ngay."""
    from vnstock_ratelimit import call_with_rate_limit_retry as _rl
    for t in dict.fromkeys(list(CANARY_TICKERS) + ([last_ok] if last_ok else [])):
        try:
            data = _rl(_fetch_ratios, t)
        except Exception:
            continue
        if data and any(v is not None for v in data.values()):
            return True
    return False


def _write_run_status(status: dict) -> None:
    """`fundamentals_run.json` CẠNH `FUND_PATH` — doctor đọc để réo lượt bị dừng. Best-effort."""
    try:
        from vnstock_parquet_io import write_json_atomic
        write_json_atomic(status, Path(FUND_PATH).parent / RUN_STATUS_NAME)
    except Exception as e:
        console.print(f"[yellow]⚠ Không ghi được trạng thái lượt cơ bản: {e}[/yellow]")


def _missing(v) -> bool:
    try:
        return v is None or v != v          # None hoặc NaN
    except Exception:
        return False


# Cặp (số, kỳ) lấy từ route RIÊNG (dòng tiền; D/E từ bảng cân đối). Route đó câm mà ratio có
# số ⇒ dòng mới thiếu cặp ⇒ `drop_duplicates(keep="last")` xoá số cũ dù mã mang ngày hôm nay
# (tái hiện 25/11: 123 → NaN). Giữ NGUYÊN CẶP cũ — kỳ cũ đi kèm nói rõ số đã cũ.
_CARRY_PAIRS = (("operating_cf", "ocf_period"), ("debt_to_equity", "de_period"))


def _carry_forward_pairs(data: dict, old: "dict | None") -> None:
    if not old:
        return
    for vcol, pcol in _CARRY_PAIRS:
        if _missing(data.get(vcol)) and not _missing(old.get(vcol)):
            data[vcol] = old.get(vcol)
            data[pcol] = old.get(pcol)


def update(
    tickers: list[str] | None = None,
    force: bool = False,
    delay: float = 0.5,
    batch_save: int = 50,
    workers: int = 1,
    min_age_days: int = 0,
    write_status: "bool | None" = None,
):
    """
    Tải P/E, ROE cho từng ticker, lưu vào warehouse.

    Thứ tự chạy = mã LÂU CHƯA ĐƯỢC KIỂM nhất trước (`vnstock_fund_checked`): lượt
    bị cắt giữa chừng (trần task 180′, Ctrl+C, máy tắt) thì lượt sau tự đi tiếp
    phần còn lại thay vì cắt lại đúng chỗ cũ.

    Args:
        tickers   : Danh sách cụ thể (None = tất cả từ warehouse)
        force     : True = update kể cả đã có dữ liệu
        delay     : Thời gian chờ giữa các API call (giây, áp cho từng luồng)
        batch_save: Lưu file sau mỗi N ticker
        workers   : Số luồng fetch song song (1 = tuần tự như cũ)
        min_age_days: > 0 = bỏ qua mã đã được kiểm trong N ngày gần đây (1 = hôm
                    nay) — để chạy bù phần lượt trước bỏ dở mà không hỏi lại cả kho
        write_status: ghi `fundamentals_run.json`? Mặc định CHỈ lượt toàn kho (không
                    `tickers`) — lượt tay một nhóm mã không được xoá cờ DỪNG của lượt T7.
    """
    from vnstock_ratelimit import is_rate_limit
    LAST_RUN.clear()
    # Chốt chạy chồng ĐẦU TIÊN — trước cả khi đọc kho (lượt kia đang ghi nó).
    other = _other_run_active()
    if other:
        msg = (f"lượt khác đang chạy (máy {other.get('machine', '?')}, pid {other.get('pid', '?')}, "
               f"cập nhật {other.get('updated_at', '?')}) — bỏ qua để không ghi chồng")
        console.print(f"[yellow]⏭ {msg}[/yellow]")
        LAST_RUN["skipped"] = msg
        return None
    all_tickers = tickers or _get_stock_tickers()
    try:
        existing = _load_existing()
    except StoreUnreadable as e:
        _say_unreadable(e)
        now = datetime.now().isoformat(timespec="seconds")
        LAST_RUN.update({"date": now[:10], "started_at": now, "updated_at": now, "pid": os.getpid(),
                         "machine": socket.gethostname(), "running": False, "total": len(all_tickers),
                         "asked": 0, "aborted": f"không đọc được kho {e}",
                         "store_unreadable": True})
        if write_status is not False:       # cả lượt `--tickers`: đây là SỰ CỐ KHO, không xoá cờ nào
            _write_run_status(dict(LAST_RUN))
        return None
    _reset_source_errors()
    started_at = datetime.now().isoformat(timespec="seconds")
    if write_status is None:
        write_status = tickers is None

    status_lock = threading.Lock()
    latest_status: dict = {}

    def _ws(status: dict) -> None:
        if write_status:
            with status_lock:
                latest_status.clear()
                latest_status.update(status)
                _write_run_status(status)

    stop_beat = threading.Event()

    def _beat() -> None:
        while not stop_beat.wait(HEARTBEAT_S):
            with status_lock:
                if latest_status.get("running"):
                    latest_status["updated_at"] = datetime.now().isoformat(timespec="seconds")
                    _write_run_status(dict(latest_status))

    # Index các ticker đã có. After a schema upgrade (new debt_to_equity /
    # operating_cf columns) the old rows lack those fields, so refetch once to
    # backfill them — otherwise skipped tickers would never get cash-flow data.
    done_set = set()
    if not existing.empty and not force:
        _has_new_cols = {"debt_to_equity", "operating_cf"} <= set(existing.columns)
        if _has_new_cols:
            done_set = set(existing["ticker"].tolist())
        else:
            console.print(
                "[yellow]⚠ Schema cũ thiếu debt_to_equity/operating_cf "
                "→ refetch để bổ sung cash flow + D/E.[/yellow]"
            )

    checked    = load_checked(_checked_path())
    last       = last_checked(existing, checked)
    candidates = [t for t in all_tickers if t not in done_set]
    recent     = checked_within(candidates, last, min_age_days, datetime.now().date())
    to_fetch   = fetch_order([t for t in candidates if t not in recent], last)

    console.rule("[bold cyan]📥 Fundamental Updater[/bold cyan]")
    console.print(
        f"  Total tickers: [cyan]{len(all_tickers):,}[/cyan]  |  "
        f"Already done: [green]{len(done_set):,}[/green]  |  "
        f"To fetch: [yellow]{len(to_fetch):,}[/yellow]\n"
    )
    if recent:
        console.print(f"  [dim]--min-age-days {min_age_days}: bỏ qua {len(recent):,} mã "
                      f"đã kiểm gần đây[/dim]")

    if not to_fetch:
        # Vẫn ghi trạng thái: lượt này kết thúc bình thường ⇒ xoá cờ `aborted` của lượt trước.
        _ws({"date": datetime.now().strftime("%Y-%m-%d"), "started_at": started_at,
                           "pid": os.getpid(), "machine": socket.gethostname(),
                           "running": False, "total": 0, "asked": 0, "ok": 0, "kept": 0,
                           "errors": 0, "src_err_tickers": 0, "aborted": None,
                           "unstamped": 0, "source_errors": {}})
        if recent:
            console.print(f"[green]✅ Không còn mã nào cũ hơn --min-age-days "
                          f"{min_age_days}.[/green]")
        else:
            console.print("[green]✅ Tất cả đã cập nhật. Dùng --force để cập nhật lại.[/green]")
        return

    never = sum(1 for t in to_fetch if t not in last)
    oldest = min((last[t] for t in to_fetch if t in last), default=None)
    console.print(f"  [dim]Thứ tự: mã lâu chưa kiểm trước — chưa kiểm lần nào: {never:,} · "
                  f"cũ nhất: {oldest or '—'}[/dim]\n")

    rows   = existing.to_dict("records") if not existing.empty else []
    errors = 0
    ok_cnt = 0
    kept   = 0  # empty fetch but existing good data preserved
    src_err_tickers = 0   # mã rỗng vì lỗi nguồn bị nuốt — không đóng dấu
    old_by_ticker = ({r["ticker"]: r for r in rows if isinstance(r.get("ticker"), str)}
                     if rows else {})

    def _status(running: bool, asked: int, aborted_msg, unstamped_n: int) -> dict:
        return {"date": datetime.now().strftime("%Y-%m-%d"), "started_at": started_at,
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "pid": os.getpid(), "machine": socket.gethostname(),
                "running": running, "total": len(to_fetch), "asked": asked, "ok": ok_cnt,
                "kept": kept, "errors": errors, "src_err_tickers": src_err_tickers,
                "aborted": aborted_msg, "unstamped": unstamped_n,
                "source_errors": _source_error_summary()}

    # Ghi NGAY đầu lượt: lượt T7 luôn bị trần 180′ cắt trước cuối `update()` — không ghi ở
    # đây thì cờ `aborted` của một lượt cũ đứng im mãi và doctor réo với ngày cũ.
    _ws(_status(True, 0, None, 0))
    beat = threading.Thread(target=_beat, name="fund-heartbeat", daemon=True)
    if write_status:
        beat.start()
    done = 0
    aborted = None
    try:

        # Tickers that already hold a usable ratio (pe or roe) — used to avoid
        # overwriting good data with a NaN placeholder when a refetch comes back
        # empty (e.g. transient API hiccup).
        have_data = set()
        if not existing.empty:
            for _col in ("pe", "roe"):
                if _col in existing.columns:
                    have_data |= set(existing.loc[existing[_col].notna(), "ticker"])

        def _results():
            """Yield (ticker, data, error) — tuần tự hoặc song song theo `workers`.
            Thứ tự hoàn thành không quan trọng: rows dedup theo ticker khi save."""
            if workers <= 1:
                for t in to_fetch:
                    yield _fetch_one(t, delay)
            else:
                from concurrent.futures import ThreadPoolExecutor, as_completed
                pool = ThreadPoolExecutor(max_workers=workers)
                try:
                    futures = [pool.submit(_fetch_one, t, delay) for t in to_fetch]
                    for fut in as_completed(futures):
                        yield fut.result()
                finally:
                    # Dừng sớm (nguồn câm) ⇒ BỎ các mã còn xếp hàng; `with` mặc định chờ chạy hết.
                    pool.shutdown(wait=True, cancel_futures=True)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(), MofNCompleteColumn(),
            TaskProgressColumn(), TimeElapsedColumn(),
            console=console,
        ) as prog:
            task = prog.add_task("Fetching...", total=len(to_fetch))
            pending: list = []        # (mã, rỗng-sạch?) chờ xác nhận "nguồn còn sống"
            canary_fails = 0
            refused = 0               # mã bị 429 kể từ lần cuối nguồn trả lời thật
            last_ok = None
            results = _results()

            def _confirm_pending() -> None:
                # Chỉ mã rỗng SẠCH (nguồn trả lời rỗng, không lỗi bị nuốt) mới được đóng dấu.
                for p, clean in pending:
                    if clean:
                        checked[p] = today
                pending.clear()

            for done, (ticker, data, err) in enumerate(results, 1):
                prog.update(task, description=f"[cyan]{ticker:6s}[/cyan]", advance=1)

                today = datetime.now().strftime("%Y-%m-%d")
                if err is not None:
                    # KHÔNG đóng dấu ngày kiểm: mã lỗi được thử lại sớm ở lượt sau.
                    errors += 1
                    prog.console.print(f"  [dim red]✗ {ticker}: {err}[/dim red]")
                    if is_rate_limit(RuntimeError(err)):
                        refused += 1
                        if refused >= max(RATE_LIMIT_STREAK, 2 * workers) or refused == len(to_fetch):
                            aborted = (f"nguồn từ chối {refused} mã vì quá tần suất (429), không trả lời mã nào "
                                       "xen giữa dù mỗi mã đã thử lại 3 lần — kiểm khoá: vnstock keys check fhsc")
                elif data is not None:
                    data["ticker"]     = ticker
                    data["updated_at"] = today
                    _carry_forward_pairs(data, old_by_ticker.get(ticker))
                    rows.append(data)
                    ok_cnt += 1
                    checked[ticker] = today
                    last_ok = ticker
                    canary_fails = refused = 0
                    _confirm_pending()            # có số SAU chuỗi rỗng ⇒ nguồn vẫn sống
                elif ticker in have_data:
                    # Refetch came back empty but we already have good data —
                    # keep the existing row instead of wiping it with NaN. Dòng
                    # parquet không đổi ⇒ chỉ sổ ngày-kiểm biết mã này vừa được hỏi.
                    kept += 1
                else:
                    # Never had data → write NaN placeholder so --check counts it.
                    # KHÔNG mang ngày: `updated_at` là ngày SỐ được cập nhật, còn "đã hỏi
                    # nguồn" chỉ do sổ ngày-kiểm ghi — dòng giữ chỗ lúc nguồn câm mà mang
                    # ngày hôm nay thì lượt sau tưởng mã đã được kiểm (vết 21/11).
                    rows.append({
                        "ticker":     ticker,
                        "updated_at": None,
                    })
                if err is None and data is None:
                    clean = not _had_source_error(ticker)
                    if clean:
                        refused = 0               # rỗng thật cũng là nguồn đã trả lời
                    else:
                        src_err_tickers += 1
                    pending.append((ticker, clean))

                if len(pending) >= OUTAGE_STREAK * (canary_fails + 1):
                    if _source_alive(last_ok):
                        canary_fails = refused = 0
                        _confirm_pending()
                    else:
                        canary_fails += 1
                        if canary_fails >= CANARY_FAILS_TO_ABORT:
                            aborted = (f"{len(pending)} mã liên tiếp rỗng và mã đối chứng (VCB/FPT) "
                                       f"rỗng {canary_fails} lần liền — nghi nguồn ngừng trả số "
                                       "(hết hạn mức / bảo trì / mất kết nối)")

                if vnstock_source_keys.dead_key is not None:
                    aborted = ("khoá API FHSC đã hết hạn — tạo khoá mới ở https://invest.fhsc.com.vn/tai-khoan "
                               "(mục Quản lý API) rồi chạy: vnstock keys set fhsc (.env có dòng FHSC_API_KEY thì "
                               "sửa ở dòng đó)")

                # Batch save (luồng chính — worker không bao giờ đụng file)
                if done % batch_save == 0:
                    df = pd.DataFrame(rows).drop_duplicates("ticker", keep="last")
                    _save(df)
                    _save_checked(checked)
                    # Sổ kỳ BCTC gấp ở MỖI lô, không đợi lần lưu cuối: lượt T7 bị trần
                    # 180′ cắt mỗi tuần nên lần lưu cuối không bao giờ tới (`fold` cùng
                    # kỳ cùng số là no-op ⇒ gấp lặp vô hại).
                    _record_periods(df)
                    _ws(_status(True, done, None, 0))
                    prog.console.print(
                        f"  [dim]💾 Saved batch {done}/{len(to_fetch)} "
                        f"({ok_cnt} OK, {errors} errors)[/dim]"
                    )
                if aborted:
                    # Nói NGAY: các luồng dở dang có thể còn ngủ chờ hạn mức vài phút nữa.
                    _ws(_status(True, done, aborted, len(pending)))
                    prog.console.print(f"  [red]⛔ {aborted}.[/red]\n  [dim]Đang đợi các luồng dở dang…[/dim]")
                    break
            results.close()               # dừng sớm ⇒ huỷ hàng đợi luồng ngay, không đợi GC

        # Đuôi rỗng chưa được xác nhận: một lượt hỏi đối chứng quyết định đóng dấu hay không.
        if pending and not aborted:
            if _source_alive(last_ok):
                for p, clean in pending:
                    if clean:
                        checked[p] = today
            else:
                aborted = (f"{len(pending)} mã cuối rỗng và mã đối chứng (VCB/FPT) cũng rỗng — "
                           "nghi nguồn ngừng trả số")

        # Final save
        df = pd.DataFrame(rows).drop_duplicates("ticker", keep="last")
        _save(df)
        _save_checked(checked)
        _record_periods(df)

        src_err = _source_error_summary()
        unstamped = len(pending) if aborted else 0
        if src_err_tickers:
            console.print(f"  [yellow]{src_err_tickers:,} mã rỗng vì lỗi nguồn — KHÔNG đánh dấu "
                          f"đã kiểm, lượt sau hỏi lại.[/yellow]")
        if aborted:
            console.print(f"\n[red]⛔ DỪNG SỚM sau {done:,}/{len(to_fetch):,} mã: {aborted}.[/red]")
            console.print(f"  [red]{unstamped:,} mã của chuỗi rỗng + {len(to_fetch) - done:,} mã chưa "
                          f"hỏi KHÔNG được đánh dấu đã kiểm ⇒ lượt sau hỏi lại từ đó. "
                          f"Kiểm nguồn: python vnstock_fundamental_updater.py --diag VCB[/red]")
        else:
            console.print(f"\n[green]✅ Done![/green]")
        console.print(
            f"  OK: [green]{ok_cnt}[/green]  |  Errors: [red]{errors}[/red]"
            f"  |  Giữ data cũ: [yellow]{kept}[/yellow]"
        )
        if src_err:
            console.print("  Nguồn báo lỗi: " + " · ".join(
                f"{k} ×{v['count']}" for k, v in src_err.items()))
            first = next(iter(src_err.values()))
            console.print(f"  [dim]  vd: {first['sample']}[/dim]")
        status = _status(False, done, aborted, unstamped)
        LAST_RUN.update(status)
        _ws(status)
        if ok_cnt == 0 and errors == 0:
            console.print(
                "[yellow]⚠ Không lấy được ratio nào (statement rỗng). "
                "Chạy thử: [bold]python vnstock_fundamental_updater.py --diag VCB[/bold] "
                "để xem API trả gì.[/yellow]"
            )
        console.print(f"  Saved → [cyan]{FUND_PATH}[/cyan]")

        return df
    except BaseException as e:
        # Ctrl+C / traceback: ghi `running: false` rồi ném tiếp — không thì lượt chạy lại ngay
        # sau báo nhầm "lượt khác đang chạy" suốt 45′. Task bị Windows giết bằng
        # TerminateProcess thì không tới được đây — chỉ còn ngưỡng 45′.
        _ws({**_status(False, done, aborted, 0), "crashed": type(e).__name__})
        raise
    finally:
        stop_beat.set()
        if beat.is_alive():
            beat.join(timeout=5)


def check():
    """Xem trạng thái hiện tại của fundamentals warehouse."""
    all_tickers = _get_stock_tickers()
    try:
        existing = _load_existing()
    except StoreUnreadable as e:
        return _say_unreadable(e)

    console.rule("[bold]📊 Fundamental Warehouse Status[/bold]")
    if existing.empty:
        console.print("[yellow]⚠ Chưa có dữ liệu. Chạy updater để tải về.[/yellow]")
        return

    total   = len(existing)

    def _cov(col: str) -> str:
        if col not in existing.columns:
            return "—  (cột chưa có)"
        n = existing[col].notna().sum()
        return f"{n:,}  ({n/total*100:.0f}%)"

    t = Table(box=box.SIMPLE_HEAVY)
    t.add_column("Metric", style="bold")
    t.add_column("Value",  justify="right", style="cyan")
    t.add_row("Tickers trong warehouse",  f"{len(all_tickers):,}")
    t.add_row("Tickers đã có fundamental", f"{total:,}")
    t.add_row("Có P/E",            _cov("pe"))
    t.add_row("Có ROE",            _cov("roe"))
    t.add_row("Có D/E (Nợ/VCSH)",  _cov("debt_to_equity"))
    t.add_row("Có Cash Flow (HĐKD)", _cov("operating_cf"))

    if "updated_at" in existing.columns:
        # dropna: dòng giữ chỗ không mang ngày — pandas 2.x ném TypeError khi `.max()` trộn None
        latest = existing["updated_at"].dropna().max()
        t.add_row("Cập nhật lần cuối", str(latest))

    console.print(t)

    # Preview
    preview = existing[existing["pe"].notna()].head(5)
    if not preview.empty:
        console.print("\n[dim]Preview (top 5 có P/E):[/dim]")
        console.print(preview[["ticker","pe","pb","roe","roa"]].to_string(index=False))


def diag(ticker: str):
    """In ra những gì API tài chính thực sự trả về cho 1 mã.

    Dùng khi update báo OK: 0 — xem statement có rỗng không, tên cột là gì,
    để biết cần dò nhãn nào cho ratio / cash flow / D/E.
    """
    console.rule(f"[bold]🔬 Finance API diagnostic — {ticker}[/bold]")
    try:
        from vnstock_auth import get_vnstock
        fin = get_vnstock(ticker).finance
    except Exception as e:
        console.print(f"[red]✗ Không tạo được Finance object: {e}[/red]")
        return

    for name, method, params in (
        ("ratio",            getattr(fin, "ratio", None),            _RATIO_PARAMS),
        ("cash_flow",        getattr(fin, "cash_flow", None),        _CF_PARAMS),
        ("balance_sheet",    getattr(fin, "balance_sheet", None),    _CF_PARAMS),
        ("income_statement", getattr(fin, "income_statement", None), _CF_PARAMS),
    ):
        console.print(f"\n[bold cyan]── {name}() ──[/bold cyan]")
        if method is None:
            console.print("  [red]method không tồn tại trên Finance[/red]")
            continue
        _reset_source_errors()
        try:
            df = _try_statement(method, params)
        except Exception as e:
            console.print(f"  [red]→ {type(e).__name__} [{getattr(e, 'code', '')}]: {e}[/red]")
            continue
        if name == "ratio":
            df = _ratio_legacy_labels(df)
        if df is None:
            console.print(f"  [yellow]→ rỗng / nguồn không đọc được ({params})[/yellow]")
            for k, v in _source_error_summary().items():
                console.print(f"  [red]  nguồn báo {k}: {v['sample']}[/red]")
            continue
        console.print(f"  shape = {df.shape}")
        cols = [
            " | ".join(str(c) for c in col) if isinstance(col, tuple) else str(col)
            for col in df.columns
        ]
        console.print(f"  columns ({len(cols)}):")
        for c in cols[:60]:
            console.print(f"    • {c}")
        if len(cols) > 60:
            console.print(f"    … (+{len(cols)-60} cột nữa)")

    # Show what the updater would actually extract — confirms label matching,
    # latest-row selection, and units (e.g. operating_cf magnitude).
    console.print("\n[bold green]── Giá trị updater parse được ──[/bold green]")
    try:
        ratios = _fetch_ratios(ticker)
    except Exception as e:
        ratios = {"error": str(e)}
    try:                                  # 429 lọt ra từ hai hàm này (`_try_statement`)
        cf = _fetch_cash_flow(ticker)
    except Exception as e:
        cf = {"error": str(e)}
    try:
        de_bs = _fetch_debt_to_equity(ticker)
    except Exception as e:
        de_bs = {"error": str(e)}
    console.print(f"  ratios: {ratios}")
    console.print(f"  cash_flow: {cf}")
    console.print(f"  D/E (từ balance sheet): {de_bs}")
    console.print(
        "  [dim](operating_cf đơn vị tỷ VND; D/E ngân hàng ~8-15 là bình thường)[/dim]"
    )

    # List every "operating" cash-flow line + its latest value so we can verify
    # the matcher picked the right column (raw VND).
    try:
        from vnstock_auth import get_vnstock
        _cf_df = _try_statement(get_vnstock(ticker).finance.cash_flow, _CF_PARAMS)
        _row = _latest_row(_cf_df)
        if _row is not None:
            console.print("\n  [dim]Các cột cash flow chứa 'operating':[/dim]")
            for col in _row.index:
                cs = (" ".join(str(c) for c in col) if isinstance(col, tuple) else str(col))
                if "operating" in cs.lower():
                    try:
                        rv = _row[col]
                        rv_ty = f"{float(rv)/1e9:,.1f} tỷ" if rv is not None and not (isinstance(rv, float) and np.isnan(rv)) else "—"
                    except Exception:
                        rv_ty = "—"
                    console.print(f"    • {cs}  =  {rv_ty}")

        # Show report_period + per-period operating CF for the most recent
        # periods so we can see the granularity (year vs quarter) and confirm
        # the matcher picked the right (last complete) year.
        pc = next((c for c in _cf_df.columns
                   if "report_period" in str(c).lower()), None)
        ocf_col = next(
            (c for c in _cf_df.columns
             if all(w in str(c).lower() for w in ("net", "cash", "operating"))
             and not any(x in str(c).lower()
                         for x in ("before", "investing", "financing", "changes", "working"))),
            None)
        if pc is not None:
            console.print(f"\n  [dim]report_period (head 8): "
                          f"{list(_cf_df[pc].head(8))}[/dim]")
            if ocf_col is not None:
                try:
                    _t = _cf_df[[pc, ocf_col]].sort_values(pc, ascending=False).head(6)
                    console.print("  [dim]OCF theo kỳ gần nhất:[/dim]")
                    for _, _r in _t.iterrows():
                        console.print(f"    {_r[pc]}: {float(_r[ocf_col]) / 1e9:,.1f} tỷ")
                except Exception:
                    pass
            console.print(f"  [dim]_annual_operating_cf (năm gần nhất đã đóng) = "
                          f"{_annual_operating_cf(_cf_df)} VND[/dim]")
    except Exception:
        pass


def report():
    """Báo cáo median P/E, ROE theo ngành."""
    try:
        existing = _load_existing()
    except StoreUnreadable as e:
        return _say_unreadable(e)
    if existing.empty:
        console.print("[yellow]⚠ Chưa có dữ liệu fundamentals.[/yellow]")
        return

    # Load industry map
    if not INDUSTRY_PATH.exists():
        console.print("[yellow]⚠ Chưa có industry_classification.parquet.[/yellow]")
        return

    industry_df = pq.read_table(
        str(INDUSTRY_PATH), columns=["ticker","primary_industry"]
    ).to_pandas()
    industry_df = industry_df.rename(columns={"primary_industry": "industry"})

    merged = existing.merge(industry_df, on="ticker", how="left")
    merged["industry"] = merged["industry"].fillna("Khác")

    grouped = merged.groupby("industry").agg(
        count=("ticker", "count"),
        median_pe=("pe",  lambda x: round(x.dropna().median(), 1)),
        median_pb=("pb",  lambda x: round(x.dropna().median(), 1)),
        median_roe=("roe", lambda x: round(x.dropna().median(), 1)),
        median_roa=("roa", lambda x: round(x.dropna().median(), 1)),
    ).reset_index().sort_values("count", ascending=False)

    t = Table(title="📐 Median Fundamentals by Industry", box=box.SIMPLE_HEAVY)
    t.add_column("Ngành",      style="cyan", min_width=25)
    t.add_column("Số mã",      justify="right")
    t.add_column("P/E",        justify="right")
    t.add_column("P/B",        justify="right")
    t.add_column("ROE%",       justify="right")
    t.add_column("ROA%",       justify="right")

    for _, row in grouped.iterrows():
        t.add_row(
            str(row["industry"])[:30],
            str(int(row["count"])),
            f"{row['median_pe']:.1f}" if not pd.isna(row["median_pe"]) else "—",
            f"{row['median_pb']:.1f}" if not pd.isna(row["median_pb"]) else "—",
            f"{row['median_roe']:.1f}" if not pd.isna(row["median_roe"]) else "—",
            f"{row['median_roa']:.1f}" if not pd.isna(row["median_roa"]) else "—",
        )
    console.print(t)


# ═════════════════════════════════════════════════════════════════════════════
# CLI
# ═════════════════════════════════════════════════════════════════════════════

def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(
        description="Tải P/E, ROE toàn thị trường vào warehouse"
    )
    parser.add_argument("--tickers", nargs="+", help="Chỉ cập nhật các mã này")
    parser.add_argument("--force",   action="store_true", help="Cập nhật lại kể cả đã có")
    parser.add_argument("--delay",   type=float, default=0.5, help="Delay giữa API calls (giây)")
    parser.add_argument("--workers", type=int, default=1,
                        help="Số luồng fetch song song (mặc định 1 = tuần tự; "
                             "--force cả kho nên dùng 8, rate-limit thì hạ 4)")
    parser.add_argument("--min-age-days", type=int, default=0, metavar="N",
                        help="Bỏ qua mã đã được kiểm trong N ngày gần đây (1 = hôm nay). "
                             "Chạy bù phần lượt trước bỏ dở: --force --min-age-days 1")
    parser.add_argument("--check",   action="store_true", help="Xem trạng thái warehouse")
    parser.add_argument("--report",  action="store_true", help="Báo cáo median theo ngành")
    parser.add_argument("--diag",    metavar="TICKER", help="In raw output API tài chính cho 1 mã")
    args = parser.parse_args(argv)

    if args.diag:
        diag(args.diag.upper())
    elif args.check:
        return check() or 0
    elif args.report:
        return report() or 0
    else:
        update(
            tickers=args.tickers,
            force=args.force,
            delay=args.delay,
            workers=args.workers,
            min_age_days=args.min_age_days,
        )
        if LAST_RUN.get("store_unreadable"):
            return EXIT_STORE_UNREADABLE
        if LAST_RUN.get("aborted"):
            return EXIT_SOURCE_SILENT   # log Weekend: `fundamentals exit 3` = dừng vì nguồn câm/từ chối
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
