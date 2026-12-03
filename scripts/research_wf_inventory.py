"""T2 bước 0 (NGHIÊN CỨU) — kiểm kê dữ liệu cho kiểm định walk-forward chọn quy tắc.

Mục đích: biết kho CÓ GÌ trước khi đăng ký thiết kế T2 (`docs/research/log.md`). Script
CHỈ đếm độ phủ dữ liệu (bao nhiêu mã có giá/thanh khoản/vốn hoá/BCTC theo từng năm), KHÔNG
tính lợi suất của bất kỳ quy tắc nào ⇒ chạy xong vẫn chưa "nhìn trộm" kết quả.

CHỈ ĐỌC kho. `--probe-bs` gọi nguồn hỏi bảng cân đối NĂM của vài mã (giữ trong bộ nhớ) ⇒
cần API key ⇒ 🖥️ DESKTOP, tránh lúc pipeline đang chạy.

    python scripts/research_wf_inventory.py --out wf_inventory.md
    python scripts/research_wf_inventory.py --probe-bs FPT,VCB,HAG,DLG --out wf_inventory.md

Bài gốc (W4318571783, `docs/research/doc-toan-van-trung-dai-han.md` mục 1): mỗi cuối tháng 6
xếp tercile theo BM (vốn CSH năm t−1 / vốn hoá 12/t−1), SIZE (vốn hoá 6/t), MOM (7/t−1→5/t),
BETA (24–60 tháng) ⇒ 66 quy tắc, cửa sổ 5 năm, top-7, giữ 12 tháng.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

LIQ_MIN_VND = 5e9           # GTGD TB 20 phiên ≥ 5 tỷ (ví dụ ở TONG-QUAN §6.4)
LIQ_WIN = 20
STALE_DAYS = 60             # bar cuối cũ hơn 60 ngày ⇒ coi như đã ngừng giao dịch
YEARS = range(2010, 2027)


def _is_stock(sym: str) -> bool:
    return len(sym) == 3 and sym.isalpha() and sym.isupper()


def read_prices(warehouse: Path, sym: str):
    """DataFrame time(date)/close/volume của một mã (rỗng nếu không đọc được)."""
    import pandas as pd
    import pyarrow.parquet as pq
    frames = []
    for pf in sorted((warehouse / "prices" / f"ticker={sym}").glob("year=*/*.parquet")):
        try:
            t = pq.read_table(str(pf))
            cols = [c for c in ("time", "close", "volume") if c in t.column_names]
            frames.append(t.select(cols).to_pandas())
        except Exception:
            continue
    if not frames:
        return pd.DataFrame(columns=["time", "close", "volume"])
    df = pd.concat(frames, ignore_index=True)
    df["time"] = pd.to_datetime(df["time"]).dt.date
    return df.drop_duplicates("time", keep="last").sort_values("time").reset_index(drop=True)


def june_stats(df, year: int) -> "dict | None":
    """Ở phiên cuối tháng 6/year: có giá không, GTGD TB20 (VND), số tháng lịch sử trước đó."""
    if df.empty:
        return None
    cut = date(year, 6, 30)
    sub = df[df["time"] <= cut]
    if sub.empty or sub["time"].iloc[-1] < date(year, 6, 1):
        return None
    tail = sub.tail(LIQ_WIN)
    gtgd = float((tail["close"] * 1000 * tail["volume"]).mean()) if "volume" in tail.columns else 0.0
    first = sub["time"].iloc[0]
    months = (cut.year - first.year) * 12 + (cut.month - first.month)
    return {"gtgd": gtgd, "months": months}


def scan_prices(warehouse: Path, today: date, read=read_prices) -> dict:
    root = warehouse / "prices"
    syms = sorted(p.name.split("=", 1)[1] for p in root.glob("ticker=*")
                  if _is_stock(p.name.split("=", 1)[1]))
    per_year = {y: {"june": 0, "liquid": 0, "liq_mom": 0, "liq_beta24": 0, "liq_beta60": 0}
                for y in YEARS}
    first_year: dict = {}
    stale_by_year: dict = {}
    stale_ever_liquid = 0
    for s in syms:
        df = read(warehouse, s)
        if df.empty:
            continue
        first_year[df["time"].iloc[0].year] = first_year.get(df["time"].iloc[0].year, 0) + 1
        ever_liquid = False
        for y in YEARS:
            st = june_stats(df, y)
            if not st:
                continue
            c = per_year[y]
            c["june"] += 1
            if st["gtgd"] >= LIQ_MIN_VND:
                ever_liquid = True
                c["liquid"] += 1
                c["liq_mom"] += st["months"] >= 12
                c["liq_beta24"] += st["months"] >= 24
                c["liq_beta60"] += st["months"] >= 60
        last = df["time"].iloc[-1]
        if (today - last).days > STALE_DAYS:
            stale_by_year[last.year] = stale_by_year.get(last.year, 0) + 1
            stale_ever_liquid += ever_liquid
    return {"n": len(syms), "per_year": per_year, "first_year": first_year,
            "stale_by_year": stale_by_year, "stale_ever_liquid": stale_ever_liquid}


def scan_meta(warehouse: Path) -> dict:
    import pyarrow.parquet as pq
    out: dict = {}
    ov = 0
    for f in (warehouse / "companies").glob("ticker=*/overview.parquet"):
        try:
            t = pq.read_table(str(f), columns=["issue_share"]).to_pandas()
            ov += bool(len(t)) and t["issue_share"].notna().iloc[0]
        except Exception:
            continue
    out["overview_issue_share"] = int(ov)
    ca = sorted((warehouse / "_meta" / "corp_actions").glob("*.parquet"))
    types: dict = {}
    earliest = None
    for f in ca:
        try:
            t = pq.read_table(str(f)).to_pandas()
        except Exception:
            continue
        for ty in t.get("type", []):
            types[ty] = types.get(ty, 0) + 1
        if "ex_date" in t and len(t):
            d = min(str(x)[:10] for x in t["ex_date"] if x is not None)
            earliest = d if earliest is None or d < earliest else earliest
    out["corp_actions_files"] = len(ca)
    out["corp_actions_types"] = types
    out["corp_actions_earliest"] = earliest
    out["fund_history"] = sorted(p.stem for p in (warehouse / "_meta" / "fundamentals_history").glob("*.parquet"))
    ind = warehouse / "_meta" / "industry_classification.parquet"
    try:
        out["industry_cols"] = pq.read_schema(str(ind)).names
    except Exception:
        out["industry_cols"] = []
    return out


def probe_bs(tickers: list[str]) -> list[str]:
    """Hỏi nguồn bảng cân đối NĂM; in kỳ có sẵn + dòng vốn CSH / vốn góp."""
    from vnstock_auth import get_vnstock
    lines = []
    for t in tickers:
        try:
            df = get_vnstock(t).finance.balance_sheet(period="year", lang="en")
        except Exception as e:
            lines.append(f"- {t}: lỗi {type(e).__name__}: {e}")
            continue
        if df is None or len(df) == 0:
            lines.append(f"- {t}: rỗng")
            continue
        cols = list(df.columns)
        if {"period", "name", "value"} <= set(cols):
            periods = sorted({str(p) for p in df["period"]})
            names = sorted({str(n) for n in df["name"]
                            if any(w in str(n).lower() for w in ("equity", "capital", "vốn", "share"))})
            unit = sorted({str(u) for u in df["unit"].dropna()}) if "unit" in cols else []
            lines.append(f"- {t}: dạng dài, {len(periods)} kỳ ({periods[0]} → {periods[-1]}), "
                         f"đơn vị {unit or '?'}; dòng liên quan: {names[:12]}")
        else:
            lines.append(f"- {t}: dạng rộng {df.shape}, cột đầu {cols[:12]}")
    return lines


def report(prices: dict, meta: dict, probe: list[str]) -> str:
    out = ["# T2 bước 0 — kiểm kê dữ liệu (chưa tính lợi suất nào)", "",
           f"Mã cổ phiếu (3 chữ) trong `prices/`: {prices['n']}", "",
           "## Theo từng tháng 6 (điểm lập danh mục)", "",
           f"Thanh khoản = GTGD TB {LIQ_WIN} phiên ≥ {LIQ_MIN_VND / 1e9:.0f} tỷ. "
           "Cột 'đủ X tháng' = mã thanh khoản có ≥ X tháng giá trước đó (MOM cần 12, BETA cần 24–60).", "",
           "| Tháng 6 | Có giá | Thanh khoản | đủ 12 tháng | đủ 24 tháng | đủ 60 tháng |",
           "|---|---|---|---|---|---|"]
    for y, c in prices["per_year"].items():
        if c["june"]:
            out.append(f"| {y} | {c['june']} | {c['liquid']} | {c['liq_mom']} | "
                       f"{c['liq_beta24']} | {c['liq_beta60']} |")
    out += ["", "Năm của bar đầu tiên: " + " · ".join(f"{y}: {n}" for y, n in sorted(prices["first_year"].items())),
            "", f"Mã đã ngừng giao dịch (bar cuối cũ hơn {STALE_DAYS} ngày), theo năm bar cuối: "
            + (" · ".join(f"{y}: {n}" for y, n in sorted(prices["stale_by_year"].items())) or "không có")
            + f" — trong đó {prices['stale_ever_liquid']} mã từng đạt thanh khoản ở một tháng 6.",
            "", "## Dữ liệu phụ trong kho", "",
            f"- `companies/*/overview.parquet` có `issue_share` (số CP hiện tại): {meta['overview_issue_share']} mã",
            f"- `_meta/corp_actions/`: {meta['corp_actions_files']} mã, sự kiện theo loại {meta['corp_actions_types']}, "
            f"ex_date sớm nhất {meta['corp_actions_earliest']}",
            f"- `_meta/fundamentals_history/`: {len(meta['fund_history'])} ảnh chụp "
            f"({', '.join(meta['fund_history'][:3])}{' …' if len(meta['fund_history']) > 3 else ''})",
            f"- `industry_classification.parquet` cột: {meta['industry_cols']}"]
    if probe:
        out += ["", "## Nguồn: bảng cân đối năm (`--probe-bs`)", ""] + probe
    return "\n".join(out)


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(description="T2 bước 0: kiểm kê dữ liệu (chỉ đọc kho)")
    ap.add_argument("--warehouse", default=str(_REPO / "data_warehouse"))
    ap.add_argument("--probe-bs", default="", help="vd FPT,VCB,HAG — hỏi nguồn bảng cân đối năm")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    wh = Path(a.warehouse)
    if not (wh / "prices").exists():
        print(f"[T2] ❌ không thấy {wh / 'prices'}")
        return 2
    print("[T2] quét giá từng mã (vài phút)…", file=sys.stderr)
    text = report(scan_prices(wh, date.today()), scan_meta(wh),
                  probe_bs([t.strip().upper() for t in a.probe_bs.split(",") if t.strip()]))
    print(text)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
        print(f"[T2] đã ghi {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
