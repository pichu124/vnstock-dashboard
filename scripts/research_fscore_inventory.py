"""T3 bước 0 (NGHIÊN CỨU) — kiểm kê dữ liệu cho F-score Piotroski trong nhóm giá trị.

Bài gốc: W3189041952 (Ho, Nguyen, Tran & Vo 2022, IJoEM), ghi chú đọc ở
`docs/research/doc-toan-van-trung-dai-han.md` mục 3. Mục đích: biết kho + nguồn CÓ GÌ trước khi
đăng ký thiết kế T3 (`docs/research/log.md`). Script CHỈ đếm độ phủ (bao nhiêu mã phi tài chính
có giá/thanh khoản ở cuối tháng 4 và tháng 5 mỗi năm) và in TÊN DÒNG của ba BCTC năm từ nguồn.
KHÔNG tính F-score, KHÔNG tính lợi suất ⇒ chạy xong vẫn chưa "nhìn trộm" kết quả.

CHỈ ĐỌC kho. `--probe` gọi nguồn (giữ trong bộ nhớ) ⇒ cần API key ⇒ 🖥️ DESKTOP, tránh lúc
pipeline đang chạy.

    python scripts/research_fscore_inventory.py --probe FPT,HPG,NLG,PVS --out fscore_inventory.md
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from datetime import date
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

FINANCIAL = frozenset({"Ngân hàng", "Bảo hiểm", "Chứng khoán & Đầu tư tài chính"})
THRESHOLDS = (0.5e9, 1e9, 2e9, 5e9)     # GTGD TB20 (VND/phiên) — chỉ đếm, chưa chọn
LIQ_WIN = 20
YEARS = range(2016, 2027)
MONTHS = (4, 5)                         # lập danh mục cuối tháng 4 (bài: trễ 4 tháng) hay tháng 5
STATEMENTS = ("income_statement", "cash_flow", "balance_sheet")


def _wf_inventory():
    """Dùng lại `read_prices` / `_is_stock` của T2 bước 0 (scripts/ không phải package)."""
    name = "research_wf_inventory"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def month_gtgd(df, year: int, month: int) -> "float | None":
    """GTGD TB20 (VND) tính tới phiên cuối của tháng; None nếu tháng đó không có bar.
    Phiên thiếu khối lượng bị bỏ qua."""
    if df.empty:
        return None
    end = date(year + (month == 12), month % 12 + 1, 1)
    sub = df[df["time"] < end]
    if sub.empty or sub["time"].iloc[-1] < date(year, month, 1):
        return None
    tail = sub.tail(LIQ_WIN)
    if "volume" not in tail.columns:
        return 0.0
    v = (tail["close"] * 1000 * tail["volume"]).dropna()
    return float(v.mean()) if len(v) else 0.0


def load_industry(warehouse: Path) -> dict:
    import pyarrow.parquet as pq
    p = warehouse / "_meta" / "industry_classification.parquet"
    try:
        t = pq.read_table(str(p), columns=["ticker", "primary_industry"]).to_pandas()
    except Exception:
        return {}
    t = t.dropna(subset=["ticker", "primary_industry"])
    return {str(r.ticker).upper(): str(r.primary_industry) for r in t.itertuples()}


def scan(warehouse: Path, industry: dict, read=None) -> dict:
    inv = _wf_inventory()
    read = read or inv.read_prices
    syms = sorted(p.name.split("=", 1)[1] for p in (warehouse / "prices").glob("ticker=*")
                  if inv._is_stock(p.name.split("=", 1)[1]))
    keys = [(y, m) for y in YEARS for m in MONTHS]
    rows = {k: {"bar": 0, "nonfin": 0, "unclassified": 0, **{t: 0 for t in THRESHOLDS}} for k in keys}
    for s in syms:
        df = read(warehouse, s)
        ind = industry.get(s)
        for k in keys:
            g = month_gtgd(df, *k)
            if g is None:
                continue
            c = rows[k]
            c["bar"] += 1
            if ind in FINANCIAL:
                continue
            c["nonfin"] += 1
            c["unclassified"] += ind is None
            for t in THRESHOLDS:
                c[t] += g >= t
    return {"n": len(syms), "rows": rows,
            "n_fin": sum(1 for s in syms if industry.get(s) in FINANCIAL)}


def _fetch_statement(t: str, stmt: str):
    from vnstock_auth import get_vnstock
    return getattr(get_vnstock(t).finance, stmt)(period="year", lang="en")


def probe_statements(tickers: list[str], fetch=_fetch_statement) -> list[str]:
    """Kỳ có sẵn + TÊN DÒNG của từng BCTC năm. Mã đầu in đủ; mã sau chỉ in dòng KHÁC mã đầu
    (để thấy công ty khác ngành đặt tên khác — vd lưu chuyển tiền trực tiếp/gián tiếp).
    Gốc so sánh của từng BCTC là mã ĐẦU TIÊN tải được BCTC đó."""
    out: list[str] = []
    base: dict = {}          # stmt -> (mã gốc, tập tên dòng)
    for t in tickers:
        out += ["", f"### {t}"]
        for stmt in STATEMENTS:
            try:
                df = fetch(t, stmt)
            except Exception as e:
                out.append(f"- `{stmt}`: lỗi {type(e).__name__}: {e}")
                continue
            if df is None or len(df) == 0:
                out.append(f"- `{stmt}`: rỗng")
                continue
            if not {"period", "name", "value"} <= set(df.columns):
                out.append(f"- `{stmt}`: dạng rộng {df.shape}, cột: {list(df.columns)}")
                continue
            periods = sorted({str(p) for p in df["period"]})
            names = list(dict.fromkeys(str(n) for n in df["name"]))
            unit = sorted({str(u) for u in df["unit"].dropna()}) if "unit" in df.columns else []
            head = f"- `{stmt}`: {len(periods)} kỳ ({periods[0]} → {periods[-1]}), đơn vị {unit or '?'}"
            if stmt not in base:
                base[stmt] = (t, set(names))
                out.append(f"{head}, {len(names)} dòng:")
                out += [f"  - {n}" for n in names]
            else:
                ref, ref_names = base[stmt]
                extra = [n for n in names if n not in ref_names]
                out.append(f"{head}, {len(names)} dòng; thiếu {len(ref_names - set(names))} dòng so với "
                           f"{ref}; dòng riêng ({len(extra)}):")
                out += [f"  - {n}" for n in extra]
    return out


def report(sc: dict, probe: list[str]) -> str:
    th = " | ".join(f"≥ {t / 1e9:g} tỷ" for t in THRESHOLDS)
    out = ["# T3 bước 0 — kiểm kê dữ liệu F-score (chưa tính F-score hay lợi suất nào)", "",
           f"Mã cổ phiếu (3 chữ) trong `prices/`: {sc['n']}; trong đó tài chính (ngân hàng, bảo hiểm, "
           f"chứng khoán — bị loại như bài): {sc['n_fin']}", "",
           "## Số mã phi tài chính có bar ở tháng lập, theo ngưỡng GTGD TB20", "",
           f"| Năm | Tháng | Có bar (mọi ngành) | Phi tài chính | chưa phân ngành | {th} |",
           "|---|---|---|---|---|" + "---|" * len(THRESHOLDS)]
    for (y, m), c in sc["rows"].items():
        if c["bar"]:
            out.append(f"| {y} | {m} | {c['bar']} | {c['nonfin']} | {c['unclassified']} | "
                       + " | ".join(str(c[t]) for t in THRESHOLDS) + " |")
    if probe:
        out += ["", "## Nguồn: tên dòng BCTC năm (`--probe`)"] + probe
    return "\n".join(out)


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(description="T3 bước 0: kiểm kê dữ liệu F-score (chỉ đọc kho)")
    ap.add_argument("--warehouse", default=str(_REPO / "data_warehouse"))
    ap.add_argument("--probe", default="", help="vd FPT,HPG,NLG,PVS — hỏi nguồn ba BCTC năm")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    wh = Path(a.warehouse)
    if not (wh / "prices").exists():
        print(f"[T3] ❌ không thấy {wh / 'prices'}")
        return 2
    industry = load_industry(wh)
    if not industry:
        print("[T3] ⚠ không đọc được _meta/industry_classification.parquet — không loại được mã tài chính",
              file=sys.stderr)
    print("[T3] quét giá từng mã (vài phút)…", file=sys.stderr)
    text = report(scan(wh, industry),
                  probe_statements([t.strip().upper() for t in a.probe.split(",") if t.strip()]))
    print(text)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
        print(f"[T3] đã ghi {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
