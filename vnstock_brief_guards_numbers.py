"""Guard CON SỐ — số trong brief phải khớp số thật, và hướng phải khớp dấu.

Một trong 3 nhóm tách từ `vnstock_brief_guards.py` (12/08, mục ④). Nhóm này lo
phần "brief nói SAI SỐ hoặc SAI CHIỀU": mức rủi ro, pivot, hỗ trợ/kháng cự,
kịch bản, GTGD (tổng, khung so sánh, % theo baseline), hướng so sánh, độ rộng,
tâm lý, đổi điểm VNINDEX, chiều phiên, động từ tăng/giảm so với dấu, vị trí
trong biên độ, và quy ước số EN.

Đặc trưng của nhóm: gần như guard nào cũng đọc số từ `ctx` (dữ liệu THẬT) rồi
so với số LLM viết ra — LLM hay phớt chỉ thị prompt nên chốt bằng code.

Guard trong file này KHÔNG tự chạy: phải được nối vào `apply_brief_guards`
(`vnstock_brief_guards`) mới sống — có lưới `tests/test_brief_split.py` canh.
"""
from __future__ import annotations

import functools
import re as _re

from vnstock_brief_canon import (
    RSI_OVERBOUGHT,
    RSI_OVERSOLD,
    RSI_STRONG,
    RSI_WEAK,
    _FINANCIAL_TICKERS,
    _FUND_KW,
    _SR_MAX_MOVE_PCT,
    _gtgd_close_frame,
)
from vnstock_brief_guards_common import (
    _nn_other_span,
    _PIVOT_LABEL_RE,
    _TA_NEGATION_RE,
    _is_section_start,
    _parse_vn_number,
    ta_rewrite_insight,
    ta_subject,
)


# ── CON SỐ LÀ CỦA AI — dùng chung cho các guard ghi đè bằng số VNINDEX / GTGD ───────────────
# Danh sách "sym"/"other" chỉ cần đủ để KHÔNG đụng; chủ thể lạ ("cà phê") rơi vào "?" nhờ
# `_NEUTRAL_WORDS`, nên thiếu một tên ở đây không làm guard ghi đè nhầm.
_GTGD_SUBJ = ("GTGD", "KLGD", "thanh khoản", "giá trị giao dịch", "giá trị khớp lệnh",
              "khối lượng", "khớp lệnh")
_IDX_SUBJ = ("VN[- ]?Index", "VNI", "HOSE", "chỉ số", "(?<!toàn )thị trường")
_OTHER_INDEX = (r"VN30\w*|VN100|VNMID|VNSML|HNX\w*|UPCOM|(?!VN[- ]?Index)\w+-Index|S&P(?:\s*500)?|"
                r"Dow(?: Jones)?|Nasdaq|Nikkei|Hang Seng|Kospi|Shanghai|FTSE|MSCI|DXY")
_SUBJECT_RE = _re.compile(
    r"(?P<gtgd>\b(?i:" + "|".join(_GTGD_SUBJ) + r")\b)"
    r"|(?P<other>\b(?i:" + _OTHER_INDEX + r"|(?:chứng khoán|thị trường) (?:Mỹ|châu Á|châu Âu|"
    r"thế giới|quốc tế)|vàng|bạc|dầu|Brent|WTI|bitcoin|tỷ giá|lãi suất|lợi suất|trái phiếu|"
    r"phái sinh|hợp đồng|basis|MACD|RSI|ATR|ADX|USD|CPI|PMI|GDP|độ rộng|momentum|động lượng|"
    r"tâm lý|mã|khối ngoại|nước ngoài|tự doanh|NN|dòng tiền|vốn hóa|margin)\b)"
    # Mã / ngành: thứ có thanh khoản RIÊNG
    r"|(?P<sym>\b(?i:nhóm|ngành|cổ phiếu|ngân hàng|bất động sản|thép|(?<!thị trường )chứng khoán|"
    r"bán lẻ|công nghệ|họ VIN)\b"
    r"|\b(?!VNI\b|VND\b|HSX\b|EOD\b|ATC\b|ATO\b|TB\d|MA\d)[A-Z][A-Z0-9]{2}\b)"
    r"|(?P<idx>\b(?i:" + "|".join(_IDX_SUBJ) + r")\b)")
# "thanh khoản (của) thị trường", "độ rộng toàn thị trường": đuôi là bổ nghĩa, không phải chủ ngữ mới.
_SUBJECT_TAIL_RE = _re.compile(
    r"(?:\s+(?:của|trên|toàn|cả|chung|sàn|thị trường|VN[- ]?Index|HOSE)\b)+", _re.IGNORECASE)
_CLAUSE_SEP_RE = _re.compile(
    r"[,;]\s|[(/|—–:]|\s-\s|\b(?:và|nhưng|còn|trong khi|trong đó|khi|dù|song|với)\b", _re.IGNORECASE)
_NEUTRAL_WORDS = frozenset(
    "phiên hôm nay này ngày toàn cả thị trường đóng cửa chốt kết thúc quả sáng chiều cuối đầu điểm "
    "mức tại ở về quanh lên xuống đạt mất ghi nhận vẫn đã đang cũng lại thêm bị có tiếp tục đảo quay "
    "bật hồi phục cải thiện rơi tăng giảm cao thấp hơn nhẹ mạnh sâu tương ứng đương tức chỉ khoảng "
    "sau đó tổng số tldr".split())


def _subjects(clause: str) -> list[tuple[str, int, str]]:
    """[(loại, vị trí, đuôi bổ nghĩa)] của các chủ thể trong một mệnh đề, theo thứ tự."""
    found, pos = [], 0
    while m := _SUBJECT_RE.search(clause, pos):
        tail = _SUBJECT_TAIL_RE.match(clause, m.end()) if m.lastgroup != "idx" else None
        pos = tail.end() if tail else m.end()
        found.append((m.lastgroup, m.start(), tail.group(0).lower() if tail else ""))
    return found


def _clause_heads(text: str) -> list[str]:
    """Chủ ngữ (chủ thể ĐẦU) của từng mệnh đề có nêu ai. "GTGD ngành Thép" là của ngành Thép."""
    heads = []
    for clause in _CLAUSE_SEP_RE.split(text):
        subj = _subjects(clause)
        own = next((x for x in subj if x[0] in ("sym", "other")), None)
        if own and subj[0][0] == "gtgd" and not _re.search(r"\d", clause[:own[1]]):
            subj = [own]
        if subj:
            heads.append(subj[0][0])
    return heads


def _number_owner(before: str) -> "str | None":
    """Chủ nhân của con số đứng ngay sau ``before`` (đoạn từ đầu dòng tới số): "idx" (VNINDEX /
    thị trường), "gtgd" (thanh khoản thị trường), "other" (mã, ngành, vàng, VN30, RSI…), "?" (chủ
    thể lạ — không đoán), None (cả dòng không nêu ai).

    Mệnh đề chứa số có nêu ai thì là người đó. Không thì theo chủ ngữ của câu, rồi của dòng: mở
    bằng VNINDEX/GTGD ⇒ mệnh đề chen giữa ("khối ngoại bán ròng …,") không giành được con số;
    mở bằng mã/ngành ⇒ thanh khoản phía sau là của mã/ngành đó."""
    before = _re.sub(r"\([^()]*\)", " ", before)
    sentence = _re.split(r"[.!?;]\s+", before)[-1]
    clause = _CLAUSE_SEP_RE.split(sentence)[-1]

    subj = _subjects(clause)
    if subj:
        kind, _, tail = subj[-1]
        if kind == "gtgd" and "thị trường" not in tail:
            if len(subj) > 1 and subj[-2][0] in ("sym", "other"):
                return "other"                    # "HPG có khối lượng tăng 45%"
            if any(h[0] == "sym" and "idx" not in h
                   for h in (_clause_heads(sentence), _clause_heads(before))):
                return "other"
        return "other" if kind == "sym" else kind
    for scope in (clause, sentence, before):
        heads = _clause_heads(scope)
        if heads:
            if heads[0] in ("idx", "gtgd"):
                return [h for h in heads if h in ("idx", "gtgd")][-1]
            own_gtgd = heads[-1] == "gtgd" and heads[0] == "sym" and "idx" not in heads
            return "other" if own_gtgd or heads[-1] == "sym" else heads[-1]
        if set(_re.findall(r"[^\W\d_]+", scope.lower())) - _NEUTRAL_WORDS:
            return "?"
    return None


def _line_before(m: "_re.Match") -> str:
    """Đoạn từ đầu dòng tới match."""
    return m.string[m.string.rfind("\n", 0, m.start()) + 1:m.start()]


# Dòng tin 📰/📚 do CODE in ("- 🔴 [2026-12-22] tiêu đề…"): tiêu đề là chữ của báo, không phải
# lời model ⇒ guard số không được sửa.
_PINNED_NEWS_RE = _re.compile(r"^- (?:\S+ )?\[(?:\d{4}-\d{2}-\d{2}|\?)\] .*$", _re.MULTILINE)


def _skip_pinned_news(guard):
    @functools.wraps(guard)
    def wrapper(text: str, ctx: "dict | None" = None) -> str:
        kept = _PINNED_NEWS_RE.findall(text or "")
        if not kept:
            return guard(text, ctx)
        out = guard(_PINNED_NEWS_RE.sub("\x00", text), ctx)
        for line in kept:
            out = out.replace("\x00", line, 1)
        return out
    return wrapper


def enforce_risk_numbers(text: str, ctx: dict) -> str:
    """Deterministic guard: every ticker named in the risk section must carry
    its CORRECT number. Two failure modes seen in the wild: (a) tickers cited
    with no figure at all (15:27: "HNG, PET, VTZ có D/E cao") → append a data
    line; (b) tickers cited with a WRONG figure (23:08: "KBC D/E=8.83" — 8.83
    is HNG's; "HPG D/E=1.55" vs real 0.65) → rewrite the number in place to the
    real value from ctx["vn30_fundamentals"]. No-op when clean / data missing.

    Vòng (a) CHỈ xét dòng có từ khoá cơ bản (`_FUND_KW`, 06/10): mục Rủi ro
    theo phơi nhiễm nêu mã danh mục (EIB, SSI…) ở dòng KHÔNG nói chỉ số cơ bản
    — dán '(Số liệu: EIB D/E=9.00)' cho một ngân hàng vào đó là vô nghĩa.
    """
    funds = ctx.get("vn30_fundamentals") or {}
    if not text or not funds:
        return text

    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines)
                  if "rủi ro cần lưu ý" in l.lower()), None)
    if start is None:
        return text
    end = next((i for i in range(start + 1, len(lines))
                if _is_section_start(lines[i])), len(lines))

    # (b) Correct mismatched "TICKER … D/E=x" / "TICKER … Op.CF=y" in place.
    # The bridge [^.;,()]* keeps the match within the ticker's own clause (no
    # jumping across commas/parentheses to a neighbour's figure).
    def _correct_line(line: str) -> str:
        for t, m in funds.items():
            if not _re.search(rf"\b{_re.escape(t)}\b", line):
                continue
            de, ocf = m.get("de"), m.get("ocf")
            if de is not None:
                def _fix_de(mt, _de=de):
                    v = _parse_vn_number(mt.group(2))
                    return (mt.group(1) + f"{_de:.2f}"
                            if v is None or abs(v - _de) > max(0.01, 0.01 * abs(_de))
                            else mt.group(0))
                line = _re.sub(rf"(\b{_re.escape(t)}\b[^.;,()]*?D/E\s*=\s*)(\d[\d.,]*\d|\d)",
                               _fix_de, line)
            if ocf is not None:
                def _fix_ocf(mt, _ocf=ocf):
                    v = _parse_vn_number(mt.group(2))
                    return (mt.group(1) + f"{_ocf:,.0f}"
                            if v is None or abs(v - _ocf) > max(1.0, 0.01 * abs(_ocf))
                            else mt.group(0))
                line = _re.sub(
                    rf"(\b{_re.escape(t)}\b[^;,()]*?Op\.?CF\s*=\s*)(-?\d[\d.,]*\d|-?\d)",
                    _fix_ocf, line)
        return line

    changed = False
    for i in range(start + 1, end):
        new = _correct_line(lines[i])
        if new != lines[i]:
            lines[i] = new
            changed = True

    # (c) Mis-PICK: a ticker flagged for leverage whose real D/E is LOW (< 1.5 →
    # actually safe) while a genuinely high-leverage non-financial exists in the
    # block (observed 09:02: "HPG D/E=0.65 … rủi ro cơ bản" — 0.65 is not a
    # risk; HNG 8.83 was the real top). Swap "LOW D/E=x" → "TOP D/E=y" when the
    # top isn't already cited in the section.
    _fin = set(ctx.get("financial_tickers") or set()) | _FINANCIAL_TICKERS
    _nonfin_de = {t: m["de"] for t, m in funds.items()
                  if t not in _fin and isinstance(m.get("de"), (int, float))}
    if _nonfin_de:
        _top = max(_nonfin_de, key=_nonfin_de.get)
        _topv = _nonfin_de[_top]
        if _topv >= 2.5:
            for i in range(start + 1, end):
                if _re.search(rf"\b{_re.escape(_top)}\b", "\n".join(lines[start + 1:end])):
                    break
                for t, de in sorted(_nonfin_de.items(), key=lambda kv: kv[1]):
                    if de >= 1.5 or t == _top:
                        continue
                    m2 = _re.search(rf"(\b{_re.escape(t)}\b[^.;,()]*?D/E\s*=\s*)([\d.,]+)",
                                    lines[i])
                    if m2:
                        lines[i] = lines[i].replace(
                            m2.group(0), f"{_top}{m2.group(1)[len(t):]}{_topv:.2f}")
                        changed = True
                        break

        # (d) Wrong SUPERLATIVE: the section claims "D/E cao nhất" for a ticker
        # that isn't the real max, and the real max isn't cited (observed 11:19:
        # "PET và VTZ có D/E cao nhất 2.67/2.63" while HNG=8.83 was omitted).
        # Prepend the real top and demote the false "cao nhất" → "cao".
        _section = "\n".join(lines[start + 1:end])
        if (_topv >= 2.5 and "d/e" in _section.lower()
                and not _re.search(rf"\b{_re.escape(_top)}\b", _section)):
            for i in range(start + 1, end):
                low = lines[i].lower()
                if _re.search(r"d/e.{0,25}cao nhất|cao nhất.{0,25}d/e", low):
                    lines[i] = _re.sub(r"cao nhất", "cao", lines[i], count=1,
                                       flags=_re.IGNORECASE)
                    lines[i] = (f"{_top} D/E={_topv:.2f} (đòn bẩy cao nhất); "
                                + lines[i].lstrip())
                    changed = True
                    break

    def _has_value(line: str, v: float, fmt: str) -> bool:
        s = format(v, fmt)
        return s in line or s.replace(",", "X").replace(".", ",").replace("X", ".") in line

    missing: list[str] = []
    seen: set[str] = set()
    for line in lines[start + 1:end]:
        low = line.lower()
        if not any(k in low for k in _FUND_KW):
            continue
        _ocf_kw = ("op.cf", "lưu chuyển tiền", "lưu lượng tiền", "hđkd")

        def _wants_ocf(pos: int) -> bool:
            """Per-ticker metric: pick D/E vs OCF by the keyword in the ticker's
            OWN SENTENCE (bounded by '.'), so "HNG có D/E cao nhất, tiếp theo PET
            và VTZ. KBC có lưu chuyển tiền HĐKD thấp" gives PET/VTZ D/E (their
            sentence has D/E) and KBC OCF — not OCF for PET/VTZ just because the
            next sentence mentions it. Falls back to nearest-after within the
            line when the sentence has both/neither keyword."""
            # Sentence bounds via '.' followed by whitespace/end — so a decimal
            # point ("8.83") doesn't split the sentence and strip its D/E.
            ends = [m.start() for m in _re.finditer(r"\.(?=\s|$)", low)]
            s0 = next((e + 1 for e in reversed(ends) if e < pos), 0)
            s1 = next((e for e in ends if e >= pos), len(low))
            sent = low[s0:s1]
            has_de = "d/e" in sent
            has_ocf = any(w in sent for w in _ocf_kw)
            if has_ocf != has_de:                 # exactly one present in the sentence
                return has_ocf
            rest = low[pos:]                       # ambiguous → nearest keyword after pos
            de_at = rest.find("d/e")
            ocf_at = min((p for p in (rest.find(w) for w in _ocf_kw) if p != -1),
                         default=-1)
            if de_at == -1:
                return ocf_at != -1
            if ocf_at == -1:
                return False
            return ocf_at < de_at

        # ordered by position so each ticker's clause is read left-to-right
        cited = sorted((t for t in funds
                        if t not in seen and (m := _re.search(rf"\b{_re.escape(t)}\b", line))),
                       key=lambda t: _re.search(rf"\b{_re.escape(t)}\b", line).start())
        for t in cited:
            seen.add(t)
            de, ocf = funds[t].get("de"), funds[t].get("ocf")
            # satisfied if EITHER of the ticker's figures already sits on the line
            if (de is not None and _has_value(line, de, ".2f")) or (
                    ocf is not None and _has_value(line, ocf, ",.0f")):
                continue
            pos = _re.search(rf"\b{_re.escape(t)}\b", line).start()
            if _wants_ocf(pos) and ocf is not None:
                missing.append(f"{t} Op.CF={ocf:,.0f} tỷ")
            elif de is not None:
                missing.append(f"{t} D/E={de:.2f}")
            elif ocf is not None:
                missing.append(f"{t} Op.CF={ocf:,.0f} tỷ")
    if not missing:
        return "\n".join(lines) if changed else text
    note = "(Số liệu: " + " · ".join(missing) + " — từ block Cơ bản nhóm theo dõi.)"
    return "\n".join(lines[:end] + [note] + lines[end:])


def enforce_pivot_labels(text: str, ctx: dict) -> str:
    """Deterministic guard: pin every 'S1/S2/R1/R2=<số>' to its canonical
    VNINDEX pivot from ctx (observed 08:55: TLDR wrote 'thủng S1=1,799.18 →
    mục tiêu S2=1,799.18' — S1 collapsed onto S2's value, and contradicted the
    Trigger section's S1=1,802.42). ONLY rewrites numbers in the VNINDEX
    magnitude band (800-2500) so the watchlist's reuse of the same labels for
    per-stock levels (e.g. 'R1=71,500') is left untouched. No-op without pivots.
    """
    vt = ctx.get("vnindex_tech") or {}
    canon = {"S1": vt.get("support_1"), "S2": vt.get("support_2"),
             "R1": vt.get("resistance_1"), "R2": vt.get("resistance_2")}
    canon = {k: v for k, v in canon.items() if isinstance(v, (int, float))}
    if not text or not canon:
        return text

    def _sub(m: "_re.Match") -> str:
        label, num = m.group(1), m.group(2)
        v = canon.get(label)
        parsed = _parse_vn_number(num)
        if v is None or parsed is None or not (800 <= parsed <= 2500):
            return m.group(0)                 # not an index-level token → leave it
        return f"{label}={v:,.2f}"

    return _PIVOT_LABEL_RE.sub(_sub, text)


# Mức VNINDEX "đã biết" (engine tính, không bịa) mà guard giá được phép neo vào.
# MỘT danh sách cho enforce_sr_direction + enforce_scenario_levels (P1b-1, #19):
# P1b thêm `horizon_levels` (MA10w/MA40w, neo 🚨, mức kích hoạt) đúng ở đây.
_KNOWN_INDEX_LEVEL_KEYS = ("ma20", "ma50", "ma200", "support_1", "support_2",
                           "resistance_1", "resistance_2", "week_high", "week_low",
                           "month_high", "month_low", "high_52w", "low_52w")


def _known_index_levels(vt: dict, *, with_close: bool = False,
                        with_horizon: bool = True) -> list[float]:
    """Các mức đã biết trong `vnindex_tech` (lọc dải chỉ số 800–2500), theo thứ tự
    cố định; `with_close` thêm giá đóng cửa ở đầu. Cuối cùng là `horizon_levels`
    (MA10w/MA40w, neo 🚨, mức kích hoạt — P1b-3, chỉ có khi VNSTOCK_HORIZONS bật)
    phòng khi agent tự chép các mức này vào câu của mình. ``with_horizon=False``
    cho guard dùng danh sách làm ĐÍCH ghim (S/R): ngưỡng 🚨 không phải hỗ trợ.
    ``ta_levels`` (biên 1 ATR của thẻ kỹ thuật, chỉ có khi VNSTOCK_TA_CARD bật) đi cùng nhóm
    này: là số đã biết, nhưng không phải hỗ trợ/kháng cự."""
    keys = (("close",) if with_close else ()) + _KNOWN_INDEX_LEVEL_KEYS
    vals = [vt.get(k) for k in keys] + (
        list(vt.get("horizon_levels") or []) + list(vt.get("ta_levels") or [])
        if with_horizon else [])
    return [v for v in vals if isinstance(v, (int, float)) and 800 <= v <= 2500]


def enforce_sr_direction(text: str, ctx: dict) -> str:
    """Sanity CHIỀU cho mức S/R: hỗ trợ (S1/S2) phải NẰM DƯỚI giá đóng cửa,
    kháng cự (R1/R2) phải NẰM TRÊN. Token sai chiều → pin về mức KNOWN hợp lệ
    gần nhất của ctx (không bịa mức mới).

    Close 15/07: setup "thủng S1=1,445.64 → mục tiêu S2=1,782.12" — S2=1,782.12
    ĐÚNG BẰNG giá đóng cửa (hỗ trợ = giá hiện tại, vô nghĩa). Gốc: support_1/
    support_2 trong ctx = None (giá ở đáy range, không có swing-low actionable)
    nên enforce_pivot_labels bỏ qua (canon rỗng) và LLM để lại số bịa. Guard
    này chạy SAU pivot_labels: chỉ đụng token SAI CHIỀU (S ≥ close hoặc R ≤
    close) trong dải chỉ số 800-2500, pin về mức known đúng phía gần nhất
    (close/MA/support/resistance/tuần/tháng/52w). Idempotent (pin xong đúng
    chiều → không tái kích). No-op khi thiếu close / không có mức known đúng phía.
    """
    vt = ctx.get("vnindex_tech") or {}
    close = vt.get("close")
    if not text or not isinstance(close, (int, float)):
        return text
    known = _known_index_levels(vt, with_horizon=False)   # đích ghim: không lấy mức 🔭
    below = [k for k in known if k < close]      # ứng viên hỗ trợ (dưới giá)
    above = [k for k in known if k > close]      # ứng viên kháng cự (trên giá)

    def _sub(m: "_re.Match") -> str:
        label, num = m.group(1), m.group(2)
        v = _parse_vn_number(num)
        if v is None or not (800 <= v <= 2500):
            return m.group(0)
        is_support = label.startswith("S")
        wrong = (is_support and v >= close) or ((not is_support) and v <= close)
        if not wrong:
            return m.group(0)
        cands = below if is_support else above
        if not cands:
            return m.group(0)                    # không có mức đúng phía để pin
        nk = min(cands, key=lambda k: abs(k - v))
        return f"{label}={nk:,.2f}"

    out = _PIVOT_LABEL_RE.sub(_sub, text)
    # XẾP LẠI VAI khi ngược thứ tự (user bắt 17/07, close 15:33): "thủng
    # S1=1,445.64 → mục tiêu S2=1,774.22" — thủng mức SÂU mà mục tiêu CAO HƠN
    # là phi logic. Quy ước: S1 = hỗ trợ GẦN giá nhất (cao hơn S2), R1 = kháng
    # cự gần nhất (thấp hơn R2). Cả 2 vai cùng dải chỉ số + mỗi vai đúng 1 giá
    # trị + thứ tự ngược → HOÁN ĐỔI số giữa 2 vai (mức vẫn là mức THẬT đã pin,
    # chỉ đổi nhãn vai). Idempotent: sau swap thứ tự đúng → không tái kích.
    for one, two, support in (("S1", "S2", True), ("R1", "R2", False)):
        ones = {m.group(1) for m in _re.finditer(rf"\b{one}=([\d.,]+)", out)}
        twos = {m.group(1) for m in _re.finditer(rf"\b{two}=([\d.,]+)", out)}
        if len(ones) != 1 or len(twos) != 1:
            continue                                 # nhiều giá trị/vai → không đoán
        a, b = ones.pop(), twos.pop()
        va, vb = _parse_vn_number(a), _parse_vn_number(b)
        if va is None or vb is None or not all(800 <= v <= 2500 for v in (va, vb)):
            continue
        if (va < vb) if support else (va > vb):      # S1 sâu hơn S2 / R1 xa hơn R2
            out = _re.sub(rf"\b{one}={_re.escape(a)}(?![\d])", f"{one}={b}", out)
            out = _re.sub(rf"\b{two}={_re.escape(b)}(?![\d])", f"{two}={a}", out)
    # VAI 2 = mức known KẾ TIẾP sau vai 1, TRONG TẦM biên độ (user bắt lần 2
    # 17/07: sau swap vẫn còn "thủng S1=1,774.22 → mục tiêu S2=1,445.64" —
    # mục tiêu cách giá ~19% vô nghĩa khi biên độ ngày ~7%, giữa đường còn
    # MA200/đáy tháng là mốc THẬT trong ctx). CHỈ can thiệp khi ctx KHÔNG có
    # canon cho vai 2 (support_2/resistance_2 — có canon thì enforce_pivot_labels
    # là chủ sở hữu). Không còn mức nào trong tầm → CẮT vế mục tiêu thay vì
    # giữ mục tiêu xa. Idempotent (pin xong v2 = expected / cắt xong hết token).
    for one, two, support in (("S1", "S2", True), ("R1", "R2", False)):
        canon2 = vt.get("support_2" if support else "resistance_2")
        if isinstance(canon2, (int, float)) and 800 <= canon2 <= 2500:
            continue
        ones = {m.group(1) for m in _re.finditer(rf"\b{one}=([\d.,]+)", out)}
        twos = {m.group(1) for m in _re.finditer(rf"\b{two}=([\d.,]+)", out)}
        if len(ones) != 1 or len(twos) != 1:
            continue
        a, b = ones.pop(), twos.pop()
        v1, v2 = _parse_vn_number(a), _parse_vn_number(b)
        if v1 is None or v2 is None or not all(800 <= v <= 2500 for v in (v1, v2)):
            continue
        side = below if support else above
        cands = [k for k in side
                 if ((k < v1 - 0.5) if support else (k > v1 + 0.5))]
        reach = [k for k in cands
                 if abs(k - close) / close <= _SR_MAX_MOVE_PCT]
        expected = (max(reach) if support else min(reach)) if reach else None
        if expected is None:
            if abs(v2 - close) / close > _SR_MAX_MOVE_PCT:
                out = _re.sub(                        # mục tiêu ngoài tầm → cắt vế
                    rf"\s*(?:→|->)\s*(?:mục tiêu|về|test|hướng)?\s*{two}={_re.escape(b)}(?![\d])",
                    "", out)
            continue
        if abs(v2 - expected) > 2.7:                  # chưa phải mức kế tiếp → pin
            out = _re.sub(rf"\b{two}={_re.escape(b)}(?![\d])",
                          f"{two}={expected:,.2f}", out)
    # Dedupe VAI TRÙNG MỨC (close 17/07): giá ở đáy 52w → cả S1 lẫn S2 pin về
    # cùng low_52w ra câu vô nghĩa "thủng S1=1,445.64 → mục tiêu S2=1,445.64".
    # Cùng số ở 2 vai → cắt mệnh đề mũi-tên của vai 2 (S2/R2) thừa; cặp khác
    # số không đụng. Idempotent (cắt xong hết token trùng để tái kích).
    for one, two in (("S1", "S2"), ("R1", "R2")):
        vals = {m.group(1) for m in _re.finditer(rf"\b{one}=([\d.,]+)", out)}
        for num in vals:
            out = _re.sub(
                rf"\s*(?:→|->)\s*(?:mục tiêu|về|test|hướng)?\s*{two}={_re.escape(num)}(?![\d])",
                "", out)
    return out


# Chủ của một mức điểm: VNINDEX, hay chỉ số / hợp đồng khác (mức của nó không có trong ctx).
_LEVEL_OWNER_RE = _re.compile(r"\b(?:(?P<vni>VN[- ]?Index|VNI)|(?P<other>" + _OTHER_INDEX + r"))\b",
                              _re.IGNORECASE)


def _other_index_level(m: "_re.Match") -> bool:
    """Mệnh đề chứa số nêu chỉ số nào thì là của nó; không nêu ⇒ của VNINDEX nếu dòng có VNINDEX."""
    before = _re.sub(r"\([^()]*\)", " ", _line_before(m))
    line = [o.lastgroup for o in _LEVEL_OWNER_RE.finditer(before)]
    clause = [o.lastgroup for o in _LEVEL_OWNER_RE.finditer(_re.split(r"[,;]\s", before)[-1])]
    return clause[-1] == "other" if clause else bool(line) and "vni" not in line


@_skip_pinned_news
def enforce_scenario_levels(text: str, ctx: dict) -> str:
    """Pin a fabricated precise VNINDEX level to the nearest real data level.

    Observed morning 14:28: the recovery scenario cited "đóng cửa trên 1,801.99
    (đáy phiên)" — 1,801.99 matches no pivot/close/MA, and labelling it the
    session LOW is impossible (it's ABOVE the close 1,798.61). The template says
    scenario levels must come from the data block.

    Strict-but-safe: only PRECISE 2-decimal index-band tokens (1,xxx.xx in
    800-2500) are considered, and only when they match NONE of the real ctx
    levels (close, MA20/50/200, S1/S2/R1/R2, week/month/52w hi-lo) within ~2.7pt.
    Pivots/close/MAs are recognised → left as-is; round/approximate targets
    ("dưới 1,790", "quanh 1,795-1,805") have no 2-decimals → never touched. A
    matched fabrication is pinned to the nearest real level; a session-extreme
    label that then contradicts the close (đáy ≥ close / đỉnh ≤ close) is dropped.
    Idempotent; no-op without ctx levels.
    """
    vt = ctx.get("vnindex_tech") or {}
    close = vt.get("close")
    known = _known_index_levels(vt, with_close=True)
    if not text or not known:
        return text

    def _pin(m: "_re.Match") -> str:
        v = _parse_vn_number(m.group(0))
        if v is None or not (800 <= v <= 2500) or _other_index_level(m):
            return m.group(0)
        nk = min(known, key=lambda k: abs(k - v))
        return m.group(0) if abs(v - nk) <= max(2.0, 0.0015 * v) else f"{nk:,.2f}"
    # Có đơn vị tiền theo sau ("bán ròng 1,032.50 tỷ", "vàng 2,450.10 USD") thì không phải điểm
    out = _re.sub(r"\b[12],\d{3}\.\d{2}\b(?!\s*(?:tỷ|triệu|đồng|USD))", _pin, text)

    if isinstance(close, (int, float)):
        def _lbl(m: "_re.Match") -> str:
            v = _parse_vn_number(m.group(1))
            kind = m.group(2).lower()
            if v is None or _other_index_level(m):
                return m.group(0)
            low = "đáy" in kind or "thấp" in kind
            high = "đỉnh" in kind or "cao" in kind
            if (low and v >= close) or (high and v <= close):
                return m.group(1)            # drop the contradictory extreme label
            return m.group(0)
        out = _re.sub(
            r"([12],\d{3}\.\d{2})\s*\((đáy phiên|đỉnh phiên|thấp nhất phiên|cao nhất phiên)\)",
            _lbl, out)
    return out


def enforce_number_format(text: str, ctx: dict | None = None) -> str:
    """Normalise Vietnamese-format numbers to the EN format the data block,
    guards and close brief use (comma = thousands, dot = decimal). The templates'
    examples used VN format ("1.815,42"), so the model reformatted some numbers
    to VN (1.798,61, 9.129,4, 1.858,39, -3,2%) while leaving guard/GTGD numbers EN
    (5,233.3, 1,789.31) — one brief, two conventions (observed morning 13:54).
    Convert only UNAMBIGUOUS VN tokens: thousands+decimal (dot-grouped, comma
    decimal), dot-grouped thousands immediately before tỷ/tỉ, and comma-decimal
    percentages. EN numbers, 3-decimal pp values, ratios (0.87) and ISO dates are
    left untouched; idempotent. No-op when already consistent.
    """
    if not text:
        return text

    def _vn_dec(m: "_re.Match") -> str:        # "1.798,61" → "1,798.61"
        intp, dec = m.group(0).split(",")
        return f"{int(intp.replace('.', '')):,}.{dec}"
    out = _re.sub(r"\d{1,3}(?:\.\d{3})+,\d+", _vn_dec, text)

    def _vn_th(m: "_re.Match") -> str:         # "5.038 tỷ" → "5,038 tỷ"
        return f"{int(m.group(1).replace('.', '')):,}{m.group(2)}"
    out = _re.sub(r"(\d{1,3}(?:\.\d{3})+)(\s*(?:tỷ|tỉ))", _vn_th, out)

    out = _re.sub(r"([+-]?\d+),(\d{1,2})%", r"\1.\2%", out)   # "-3,2%" → "-3.2%"
    return out


def enforce_range_position(text: str, ctx: dict) -> str:
    """Deterministic guard: the close brief's "Vị trí trong range" line must
    carry the computed % (observed 11:03: "Gần đáy range tuần" with no number,
    while 10:53 had "27%"). Insert the % — (close−week_low)/(week_high−week_low)
    — when the line lacks one. No-op without weekly range data or already %-ed.
    """
    vt = ctx.get("vnindex_tech") or {}
    wl, wh, cl = vt.get("week_low"), vt.get("week_high"), vt.get("close")
    if (not text or not all(isinstance(x, (int, float)) for x in (wl, wh, cl))
            or wh <= wl):
        return text
    pos = (cl - wl) / (wh - wl) * 100
    out, done = [], False
    for l in text.splitlines():
        if not done and "vị trí trong range" in l.lower() and "%" not in l:
            l = _re.sub(r"(vị trí trong range\s*:?\s*\**\s*)",
                        lambda m: f"{m.group(1)}{pos:.0f}% — ", l,
                        count=1, flags=_re.IGNORECASE)
            done = True
        out.append(l)
    return "\n".join(out) if done else text


# Keyword-anchored GTGD figure: the thousands-magnitude number (+ optional unit)
# right after a GTGD/turnover phrase — anchored so it never grabs the VNINDEX
# level on the same line. Groups: (1) keyword, (2) filler, (3) number, (4) unit.
_GTGD_CTX_RE = _re.compile(
    r"(GTGD|giá trị giao dịch)(\D{0,15}?)(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?)(\s*tỷ(?:\s*đồng)?)?",
    _re.IGNORECASE,
)


def enforce_gtgd_total(text: str, ctx: dict) -> str:
    """Deterministic guard for the GTGD figure in the brief's headline sections.
    Canonical full-day GTGD = live session capture (9h-15h) if present, else the
    EOD-derived total ctx["full_day_gtgd"] (Σ giá×KLGD) so EOD-only days still
    get a real number. PIN the cited figure to it (observed two runs on the SAME
    10/06 data citing 5,153 vs 14,118 tỷ); STRIP to "chưa có dữ liệu" when no
    canonical exists (observed 9.650,4 leak). Close uses full-day in "Kết quả
    phiên"/"Tổng kết phiên"; morning uses the session 9h-11h30 figure in "Tổng
    quan phiên sáng" (morning split is NOT derivable from EOD). Per-sector GTGD
    numbers elsewhere are never touched.
    """
    ss = ctx.get("session_stats") or {}
    try:
        eod_full = float(ctx["full_day_gtgd"]) if ctx.get("full_day_gtgd") else None
    except (TypeError, ValueError):
        eod_full = None
    if not text or (not ss and not eod_full):
        return text

    def _g(window):
        v = (ss.get(window, {}).get("VNINDEX", {}) or {}).get("gtgd")
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    morn = _g("9h-11h30")
    # Cùng khung với build_prompt/guard % (fix 21/07): capture nửa phiên không
    # còn đóng vai số cả ngày; ưu tiên WSS hợp lệ, fallback EOD.
    close_canon, _, _ = _gtgd_close_frame(ctx)
    intraday = bool((ctx.get("vnindex_tech") or {}).get("intraday"))

    lines = text.splitlines()
    sec = None
    changed = False
    for i, l in enumerate(lines):
        low = l.lower()
        if _is_section_start(l):
            sec = ("close" if "tổng kết phiên" in low
                   else "morning" if "tổng quan phiên sáng" in low else None)
        if sec == "close" or "kết quả phiên" in low:
            canonical, active = close_canon, (not intraday)
        elif sec == "morning":
            canonical, active = morn, True
        else:
            continue
        if not active or not _GTGD_CTX_RE.search(l):
            continue
        if canonical and canonical > 0:
            new = _GTGD_CTX_RE.sub(
                lambda m: f"{m.group(1)}{m.group(2)}{canonical:,.1f}{m.group(4) or ' tỷ'}", l)
        else:                                     # known-zero/missing → strip the fabrication
            new = _GTGD_CTX_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}chưa có dữ liệu", l)
        if new != l:
            lines[i] = new
            changed = True
    return "\n".join(lines) if changed else text


# A GTGD comparison against MORNING baselines (sáng-với-sáng) — a percentage
# tied to "sáng phiên trước"/"TB sáng"/"sáng N phiên". Matches up to the end of
# the sentence, allowing decimals inside numbers (period+space ends it, not the
# decimal point). Group 1 = the leading comma/space to preserve.
_MORNING_CMP_RE = _re.compile(
    # Mệnh đề so sánh phải MỞ ĐẦU bằng động-từ-so-sánh + % HOẶC % + "so/vs"
    # (một trong hai bắt buộc — "so" đơn thuần optional sẽ nuốt nhầm từ
    # "57% GTGD (15,513.6 tỷ)," đứng trước). Close 01:20 15/07: "cao hơn 35%
    # phiên trước (10,294.2 tỷ) và 23% trung bình 5 phiên sáng" — không có
    # "so" nào + baseline sáng dạng mới "trung bình N phiên sáng" (chữ
    # "sáng" đứng CUỐI).
    r"(,?\s*)(?:(?:thấp hơn|cao hơn|giảm|tăng)\s*\d[\d.,]*\s*%"
    r"|\d[\d.,]*\s*%\s*(?:so\b|vs\.?))\s*(?:so\b|vs\.?)?.*?"
    r"(?:sáng phiên trước|TB\s*sáng|sáng\s+\d+\s+phiên"
    r"|trung bình\s+\d+\s+phiên\s+sáng|\d+\s+phiên\s+sáng).*?(?=\.\s|\.$|$)",
    _re.IGNORECASE)


# Dạng NHÃN-TRƯỚC-%-SAU (close 23:18 20/07): "cao hơn TB sáng 5 phiên (+42%)
# nhưng cao hơn TB cả ngày (+53%)" — verb đứng TRƯỚC baseline, % nằm TRONG
# NGOẶC ở cuối → _MORNING_CMP_RE (đòi mở đầu verb+% hoặc %+so/vs) trượt, còn
# enforce_gtgd_baseline_pct Form 2 cố ý bỏ baseline có "sáng" → cả chuỗi sống
# sót nguyên vẹn. Bắt CHUỖI 1-3 mệnh đề "verb + TB/trung bình … (±N%)" nối
# bằng nhưng/và/phẩy để thay TRỌN chuỗi một lần (vế còn lại thường là nhãn mơ
# hồ "TB cả ngày" — cũng về canonical TB5/TB20 luôn).
_MORNING_LABEL_CLAUSE = (
    r"(?:cao hơn|thấp hơn|so với|ngang)\s+(?:TB|trung bình)"
    r"[^,;.()%]{0,30}\(\s*[+-]?[\d.,]+\s*%\s*\)"
)


_MORNING_LABEL_CMP_RE = _re.compile(
    _MORNING_LABEL_CLAUSE
    + r"(?:\s*(?:nhưng|và|,)\s*" + _MORNING_LABEL_CLAUSE + r"){0,2}",
    _re.IGNORECASE)


# Chủ ngữ hợp lệ của chuỗi so sánh GTGD dạng nhãn-trước-%-sau: câu về chủ
# thể KHÁC (khối ngoại, tự doanh…) có cùng bề mặt "cao hơn TB sáng … (+N%)"
# KHÔNG được viết lại bằng số GTGD (review 21/07 — _MORNING_LABEL_CMP_RE
# không tự anchor chủ ngữ). Soi trong phạm vi CÂU chứa chuỗi (sau ". "/"; ").
_GTGD_SUBJECT_RE = _re.compile(
    r"GTGD|giá trị giao dịch|thanh khoản|khớp lệnh", _re.IGNORECASE)


def enforce_gtgd_compare_frame(text: str, ctx: dict) -> str:
    """In the CLOSE 'Tổng kết phiên', the full-day GTGD figure must be compared
    full-day-vs-full-day, never against morning baselines (the Session Timing
    block hands the close BOTH frames and warns against mixing). Observed 13:00:
    "GTGD (11,929.2 tỷ), thấp hơn 43% so sáng phiên trước (9,129.4 tỷ) và 34% so
    TB sáng 5 phiên (7,959.6 tỷ)" — a full-day number against morning baselines,
    with an impossible direction (11,929 > 9,129). Replace the morning-baseline
    comparison in the close summary with the canonical full-day comparison
    (TB5/TB20 phiên) from ctx. No-op without the full-day cmp or the bad pattern.
    """
    # F + baselines CÙNG KHUNG qua _gtgd_close_frame (fix 21/07 — trước đây
    # luôn lấy khung EOD kể cả khi số hiển thị là capture WSS).
    F, cmp, _frame = _gtgd_close_frame(ctx)
    if not text or not F or not (cmp.get("avg5") or cmp.get("avg20")):
        return text
    p5 = (F / cmp["avg5"] - 1) * 100 if cmp.get("avg5") else None
    p20 = (F / cmp["avg20"] - 1) * 100 if cmp.get("avg20") else None
    parts = [f"{lbl} ({p:+.0f}%)" for lbl, p in
             (("TB5 phiên", p5), ("TB20 phiên", p20)) if p is not None]
    if not parts:
        return text
    pcts = [p for p in (p5, p20) if p is not None]
    verb = ("thấp hơn" if all(p < 0 for p in pcts)
            else "cao hơn" if all(p > 0 for p in pcts) else "so với")
    canonical = f"{verb} {' và '.join(parts)}"

    lines = text.splitlines()
    sec = None
    changed = False
    for i, l in enumerate(lines):
        if _is_section_start(l):
            sec = "close" if "tổng kết phiên" in l.lower() else None
            continue
        if sec != "close":
            continue
        new = _MORNING_CMP_RE.sub(lambda m: f"{m.group(1)}{canonical}", l, count=1)
        if new == l:
            # Dạng nhãn-trước-%-sau (20/07 23:18) — thay CẢ CHUỖI mệnh đề
            # khi có ≥1 baseline "sáng" (chuỗi +42% vs TB sáng và +53% vs
            # TB cả ngày còn VÔ LÝ NỘI TẠI: TB sáng > TB cả ngày là bất
            # khả — sáng là tập con của cả ngày). Chủ ngữ là GTGD SÁNG
            # (chữ "sáng" đứng TRƯỚC chuỗi trên dòng) → so sáng-với-sáng
            # HỢP LỆ, không đụng. CÂU chứa chuỗi phải nói về GTGD/thanh
            # khoản — chủ ngữ khác (khối ngoại, tự doanh…) cùng bề mặt thì
            # không thay (review 21/07). Canonical không chứa "sáng" và
            # câu đã thay vẫn giữ chủ ngữ GTGD → idempotent.
            def _lbl_repl(m: "_re.Match", _line: str = l) -> str:
                seg = m.group(0)
                if "sáng" not in seg.lower():
                    return seg
                prefix = _line[: m.start()]
                if "sáng" in prefix.lower():
                    return seg
                if not _GTGD_SUBJECT_RE.search(_re.split(r"[.;]\s", prefix)[-1]):
                    return seg
                return canonical
            new = _MORNING_LABEL_CMP_RE.sub(_lbl_repl, l)
        if new != l:
            lines[i] = new
            changed = True
    return "\n".join(lines) if changed else text


@_skip_pinned_news
def enforce_gtgd_baseline_pct(text: str, ctx: dict) -> str:
    """In the CLOSE GTGD comparison, each % must match ITS baseline, in BOTH
    surface forms. Observed 12/06:
      • Form 1 "±N% vs/so <baseline>" (Tổng kết) — "(+4% vs TB5 phiên, +43% vs
        phiên trước)" had the % shifted onto the wrong baselines.
      • Form 2 "<baseline> (±N%)" (TLDR) — "cao hơn trung bình 5 phiên (+43%)"
        kept a stale/fabricated % while the pinned Tổng kết said +21% → the SAME
        brief contradicted itself on the TB5 figure.
    Pin every "% ↔ baseline" pairing (both orders) to the value computed from ctx
    full_day_gtgd_cmp (avg5/avg20/prev) so the TLDR and Tổng kết agree. Close-only
    (gated on "Tổng kết phiên"); morning sáng baselines are skipped; idempotent;
    no-op without cmp. A baseline with no cmp value (e.g. TB20 when <15 prior
    days) is left untouched here — it has no figure to pin to.
    """
    if not text or "tổng kết phiên" not in text.lower():
        return text
    # F + baselines CÙNG KHUNG qua _gtgd_close_frame (fix 21/07 — % pin phải
    # cùng khung với số GTGD mà enforce_gtgd_total đã chốt).
    F, cmp, _frame = _gtgd_close_frame(ctx)
    if not F or not cmp:
        # Form 3 (tự-chứa, không cần ctx): "N% so <base> (A tỷ vs B tỷ)" —
        # model tự ghi CẢ 2 vế thì % phải khớp (A/B − 1)×100. Close 14/07:
        # "giảm 29% so phiên trước (15,513.6 tỷ vs 19,751.0 tỷ)" trong khi
        # 15,513.6/19,751 − 1 = −21% — ctx thiếu F/cmp nên Form 1 bó tay.
        # CHỈ chạy khi ctx thiếu (ctx là nguồn chân lý khi có — tránh operand
        # bịa trong ngoặc override số đã pin từ ctx).
        def _fix3(m: "_re.Match") -> str:
            a = _parse_vn_number(m.group(3))
            b = _parse_vn_number(m.group(4))
            cur = _parse_vn_number(m.group(1))
            if not a or not b or b <= 0 or cur is None:
                return m.group(0)
            correct = (a / b - 1) * 100
            return (m.group(0) if abs(cur - correct) <= 1
                    else f"{correct:+.0f}{m.group(2)}")
        return _re.sub(
            r"([+-]?\d[\d.,]*)(\s*%\s*(?:vs|so với|so)\s+[^(,.\n]{0,30}"
            r"\(\s*([\d.,]+)\s*tỷ\s+vs\.?\s+([\d.,]+)\s*tỷ\s*\))",
            _fix3, text)

    def _not_gtgd(m: "_re.Match", bv: float) -> bool:
        """% này KHÔNG phải của GTGD thị trường ⇒ để yên. "phiên trước" là vế so sánh của mọi thứ
        (close 12/11/2026 #948: "VNINDEX mất 0.70% so với phiên trước" bị đè thành +34%; "RSI thấp
        hơn phiên trước") ⇒ chỉ sửa khi chủ ngữ gần nhất là GTGD. "TB N phiên" hầu như luôn là
        GTGD ⇒ chỉ chừa khi câu nêu rõ chủ thể khác ("khối lượng HPG +45% so với TB20")."""
        owner = _number_owner(_line_before(m))
        return owner != "gtgd" if bv == cmp.get("prev") else owner in ("idx", "other")

    def _base_v(base_low: str) -> "float | None":
        # Require an explicit GTGD-baseline phrase ("TB"/"trung bình"/"phiên
        # trước"). Matching bare substrings "20"/"5"/"trước" mis-read a DATE on
        # the tỷ giá line ("…% so với 2026-06-15" — "2026-06-15" contains "20")
        # as TB20 and overwrote the FX change with the GTGD-vs-TB20 % (close
        # 16/06: -0.07% → -3%). Skip morning baselines.
        if "sáng" in base_low:
            return None
        if "tb" in base_low or "trung bình" in base_low:
            return (cmp.get("avg20") if "20" in base_low
                    else cmp.get("avg5") if "5" in base_low else None)
        if "phiên trước" in base_low:
            return cmp.get("prev")
        return None

    # Form 1: "±N% vs/so <baseline>"  (number precedes the baseline)
    def _fix1(m: "_re.Match") -> str:
        bv = _base_v(m.group(3).lower())
        if not bv or _not_gtgd(m, bv):
            return m.group(0)
        correct = (F / bv - 1) * 100
        cur = _parse_vn_number(m.group(1))
        # "thấp hơn 11%" = −11%: chữ đã mang dấu, đừng chèn thêm "-"
        if (correct < 0 and m.group(1)[0] not in "+-"
                and _re.search(r"(?:thấp hơn|giảm)" + _ADVERB + r"(?:\s+(?:khoảng|gần|hơn|tới|chừng))?\s*$",
                               _line_before(m), _re.IGNORECASE)):
            return (m.group(0) if cur is not None and abs(cur + correct) <= 1
                    else f"{-correct:.0f}{m.group(2)}{m.group(3)}")
        return (m.group(0) if cur is not None and abs(cur - correct) <= 1
                else f"{correct:+.0f}{m.group(2)}{m.group(3)}")
    # Stop the baseline capture at a clause boundary ("và"/"nhưng"), not just at
    # ,.) — else a 2nd comparison joined by "và" WITHOUT a comma is swallowed into
    # group 3 and mis-classified (close 01/07: "tăng 0.39% so với phiên trước và
    # tăng 42% so với TB5" → group 3 = "phiên trước và … trung bình 5 phiên" → the
    # 'trung bình'/'5' hit made _base_v read it as TB5, so the 'phiên trước' % was
    # never checked against prev).
    out = _re.sub(
        r"([+-]?\d[\d.,]*)(\s*%\s*(?:vs|so với|so)\s+)([^,.)]+?)"
        r"(?=\s+(?:và|nhưng)\b|[,.)]|$)",
        _fix1, text)

    # Form 2: "<baseline> (±N%)"  (baseline precedes the parenthetical %)
    def _fix2(m: "_re.Match") -> str:
        bv = _base_v(m.group(1).lower())
        if not bv or _not_gtgd(m, bv):
            return m.group(0)
        correct = (F / bv - 1) * 100
        cur = _parse_vn_number(m.group(2))
        return (m.group(0) if cur is not None and abs(cur - correct) <= 1
                else f"{m.group(1)} ({correct:+.0f}%)")
    out = _re.sub(
        r"((?:trung bình|TB)\s*\d+\s*phiên|phiên trước(?:\s+đó)?)\s*\(\s*([+-]?\d[\d.,]*)\s*%\s*\)",
        _fix2, out)

    # Form 4: "±N% <baseline>" — % CÓ DẤU đứng NGAY TRƯỚC baseline, không
    # connector (close 01:26 15/07: "(-21% phiên trước, +2% TB5 phiên)" —
    # vế prev đúng nhưng +2% lệch, TB5 thật -8%; Form 1 cần "so/vs", Form 2
    # cần baseline đứng trước → cả 2 trượt). DẤU BẮT BUỘC: quy ước signed →
    # pin signed an toàn; "thấp hơn 21% phiên trước" (verb mang chiều,
    # magnitude KHÔNG dấu) không bị đụng. Baseline phải mở đầu group ngay
    # sau % nên "±N% vs TB5" (đã qua Form 1) không bị xử lần 2.
    def _fix4(m: "_re.Match") -> str:
        bv = _base_v(m.group(3).lower())
        if not bv or _not_gtgd(m, bv):
            return m.group(0)
        correct = (F / bv - 1) * 100
        cur = _parse_vn_number(m.group(1))
        return (m.group(0) if cur is not None and abs(cur - correct) <= 1
                else f"{correct:+.0f}{m.group(2)}{m.group(3)}")
    out = _re.sub(
        r"([+-]\d[\d.,]*)(\s*%\s+)((?:TB|trung bình|phiên trước)[^,).\n]{0,12})",
        _fix4, out)

    # Form 5 (bare-direction): "(cao hơn|thấp hơn) (trung bình N phiên|phiên
    # trước)" KHÔNG kèm %. Close 15/07: "GTGD 16,523.1 tỷ, cao hơn trung bình 5
    # phiên gần nhất" — mệnh đề định tính không số, không guard nào đối chiếu
    # chiều với F vs baseline. Lật từ cho khớp dấu(F/base−1); gate |p|>1% tránh
    # nhiễu quanh mốc bằng; idempotent (khớp → no-op); bỏ mệnh đề "sáng".
    def _fix5(m: "_re.Match") -> str:
        bv = _base_v(m.group(3).lower())
        if not bv or _not_gtgd(m, bv):
            return m.group(0)
        p = (F / bv - 1) * 100
        if abs(p) <= 1:
            return m.group(0)
        want = "cao hơn" if p > 0 else "thấp hơn"
        if want == m.group(1).lower():
            return m.group(0)
        return want + m.group(2) + m.group(3)
    out = _re.sub(
        r"(cao hơn|thấp hơn)(\s+)((?:trung bình|TB)\s*\d+\s*phiên(?:\s*gần nhất)?"
        r"|phiên trước(?:\s*đó)?)",
        _fix5, out, flags=_re.IGNORECASE)
    return out


@_skip_pinned_news
def enforce_compare_direction(text: str, ctx: dict | None = None) -> str:
    """A comparison word must match the sign / magnitude of its percentage.

    Form A (close 12/06: "GTGD … thấp hơn TB5 phiên (+43%)") — 'thấp hơn' with a
    POSITIVE % is a clash; flip the word to match the sign. Consistent pairs are
    left. The % must sit within ~30 chars of the word (same clause). An UNSIGNED %
    ("thấp hơn MA20 (0.8%)") says nothing about direction → left alone.

    Form B (morning 12/06: "8,397 tỷ … thấp hơn 11% TB sáng (7,549.1 tỷ)") — a
    bare % with the BASELINE VALUE in parens. The % carries no sign, so compare
    the subject tỷ value (the last one before the word that is not itself a
    baseline) to the parenthetical baseline: 8,397 > 7,549 → 'cao hơn', not
    'thấp hơn'. Idempotent; no-op when clean.

    Form C (close 30/06: "GTGD … cao hơn -41% so với phiên trước và 37% so với
    TB20") — an INLINE signed % (no parens) after the word. Only acts when the %
    carries an EXPLICIT sign that clashes with the word; flips the word to match
    the sign AND drops the now-redundant sign ("thấp hơn 41% so với phiên trước").
    Gating on an explicit sign keeps it idempotent — a bare magnitude is never
    re-flipped — and leaves the 2nd comparison ("và 37% …") for the reader.
    """
    if not text:
        return text

    def _fix(m: "_re.Match") -> str:
        word, mid, paren, sign = m.group(1), m.group(2), m.group(3), m.group(4)
        positive = sign == "+"
        is_low = word.lower().startswith("thấp")
        if positive and is_low:
            return f"cao hơn{mid}{paren}"
        if not positive and not is_low:
            return f"thấp hơn{mid}{paren}"
        return m.group(0)

    out = _re.sub(
        r"(thấp hơn|cao hơn)([^.()]{0,30}?)(\(\s*([+-])\d[\d.,]*%\s*\))",
        _fix, text)

    # Form C: inline "<word> <sign><n>% so với …" with an EXPLICIT sign — for both
    # comparison words (cao/thấp hơn) and change verbs (tăng/giảm). Drops the now-
    # redundant sign (the word carries the direction). A change verb ALWAYS takes
    # the verb matching the sign (so both "tăng -10%" AND "giảm -10%" normalise to
    # "giảm 10%"); a comparison word only flips on a real clash (leaving a
    # consistent "cao hơn +37%" as-is). Close 01/07: after the baseline guard pins
    # "-10" onto "tăng … so với phiên trước", this yields "giảm 10% so với …".
    def _fixC(m: "_re.Match") -> str:
        word, sp, sign, rest = m.group(1), m.group(2), m.group(3), m.group(4)
        wl = word.lower()
        positive = sign == "+"
        if wl in ("tăng", "giảm"):                 # verb carries direction
            return f"{'tăng' if positive else 'giảm'}{sp}{rest}"
        is_low = wl.startswith("thấp")
        if positive == is_low:                     # clash: (+ & thấp) or (- & cao)
            return f"{'cao hơn' if positive else 'thấp hơn'}{sp}{rest}"
        return m.group(0)                          # consistent → leave (keep sign)

    out = _re.sub(
        r"\b(thấp hơn|cao hơn|tăng|giảm)(\s+)([+-])(\d[\d.,]*\s*%\s*(?:so với|so)\b)",
        _fixC, out)

    # Form B: compare the subject value to a parenthetical baseline value.
    def _fixB(m: "_re.Match") -> str:
        word, pct, mid = m.group(1), _parse_vn_number(m.group(3)), m.group(2)
        base = _parse_vn_number(m.group(4))
        # Bỏ các vế baseline đứng trước ("… 60% phiên sáng trước (5,233.3 tỷ) nhưng …")
        before = _re.sub(r"\b(?:hơn|so|TB|trung bình|phiên (?:sáng )?trước)\b[^(),;]*\([^)]*\)",
                         " ", _line_before(m))
        vals = [v for x in _re.findall(r"(\d[\d.,]*)\s*tỷ", before)
                if (v := _parse_vn_number(x)) is not None]
        if not base or not vals:
            return m.group(0)
        is_low = word.lower().startswith("thấp")
        # Đã khớp với một số nào đó trên dòng ("GTGD 16,000 tỷ, trong đó khối ngoại 380 tỷ, cao hơn …")
        want = -pct if is_low else pct
        if any(abs((v / base - 1) * 100 - want) <= 1 for v in vals):
            return m.group(0)
        if vals[-1] == base or (vals[-1] < base) == is_low:
            return m.group(0)
        return ("cao hơn" if is_low else "thấp hơn") + mid + m.group(4) + m.group(5)

    # word may drop "hơn" ("thấp 11%" — observed 23:56); require a % right
    # after the word so a standalone adjective ("thanh khoản cao, X (Y tỷ)")
    # is never matched. Always re-emit the full "thấp hơn"/"cao hơn".
    return _re.sub(
        r"(thấp|cao)(?:\s+hơn)?(\s*(\d[\d.,]*)\s*%[^()\n]{0,40}?\()(\d[\d.,]*)(\s*tỷ)",
        _fixB, out)


def enforce_breadth_label(text: str, ctx: dict) -> str:
    """The only breadth % the brief has is "% mã trên MA200" (above_ma200_pct) —
    there is NO "% mã tăng giá" (advancing) figure. The model sometimes relabels
    the above-MA200 figure as advancing (observed close 12/06: "chỉ 17% mã cổ
    phiếu tăng giá" — 17% is the above-MA200 stat, while A/D 0.85 implies ~46%
    advancing). When a "<N>% mã [cổ phiếu] tăng giá/điểm" matches above_ma200_pct,
    relabel it "trên MA200". Gated on the value match so a genuine figure isn't
    touched; idempotent; no-op without breadth data.

    ``VNSTOCK_BREADTH_DISPLAY=investable`` (PTKT §18, `display_split`): brief in HAI số —
    tập thanh khoản (gắn "(N mã thanh khoản)") và toàn thị trường (để trơn). Số khớp tập
    thanh khoản thì gắn nhãn; khớp cả hai (cách ≤1 điểm) thì không gắn — không biết số nào.
    """
    b = ctx.get("breadth") or {}
    pct = b.get("above_ma200_pct")
    if not text or not isinstance(pct, (int, float)):
        return text
    from vnstock_breadth_universe import display_split, label_suffix
    disp = display_split(b)
    # tập thanh khoản (PTKT §16) ⇒ " (N mã thanh khoản)", không thì ""
    suffix = disp["label"] if disp else label_suffix(b)
    tag_pct = disp["pct"] if disp else pct

    def _near(raw: str, v: float) -> bool:
        n = _parse_vn_number(raw)
        return n is not None and abs(n - v) <= 1

    def _same(raw: str) -> bool:                     # only the above-MA200 figure(s)
        return _near(raw, pct) or (disp is not None and _near(raw, tag_pct))

    def _tag(raw: str) -> bool:                      # the figure that carries the set label
        return _near(raw, tag_pct) and not (disp is not None and _near(raw, pct))

    def _fix(m: "_re.Match") -> str:
        if not _same(m.group(1)):
            return m.group(0)
        return f"{m.group(1)}% {m.group(2)} trên MA200{suffix if _tag(m.group(1)) else ''}"

    # "số mã cổ phiếu" (cả hai tiền tố ghép lại) — thấy thật close 14/07:
    # "chỉ 13% số mã cổ phiếu tăng giá" lọt qua vì regex cũ chỉ có từng nhánh lẻ.
    out = _re.sub(
        r"(\d[\d.,]*)\s*%\s*((?:số\s+mã(?:\s+cổ phiếu)?|mã\s+cổ phiếu|cổ phiếu|mã))\s+(?:đang\s+)?tăng\s+(?:giá|điểm)",
        _fix, text)
    if not suffix:
        return out
    # Tập thanh khoản: số trên MA200 nêu trơn sẽ bị đọc theo thang cũ (mọi mã, ~11%) ⇒ gắn
    # tập vào ngay sau "MA200" — cả "30% mã trên MA200" lẫn "Trên MA200: 30%". Đã có ⇒ thôi.
    _tagged = r"(?!\s*\(\s*[\d.,]+\s+mã thanh khoản)"
    out = _re.sub(
        r"(\d[\d.,]*)(\s*%\s*(?:số\s+)?(?:mã\s+)?(?:cổ phiếu\s+)?(?:đang\s+)?(?:nằm\s+)?"
        r"trên\s+(?:đường\s+)?MA\s?200)" + _tagged,
        lambda m: m.group(0) + suffix if _tag(m.group(1)) else m.group(0), out)
    # "Trên MA200: 48.6% (317 mã thanh khoản)" — nhãn đứng SAU số cũng là đã gắn.
    out = _re.sub(
        r"([Tt]rên\s+MA\s?200)" + _tagged + r"(\s*:\s*)(\d[\d.,]*)(?=\s*%)"
        r"(?!\s*%\s*\(\s*[\d.,]+\s+mã thanh khoản)",
        lambda m: m.group(1) + suffix + m.group(2) + m.group(3) if _tag(m.group(3)) else m.group(0),
        out)
    return _breadth_fix_swapped(out, disp, _near) if disp else out


_BREADTH_SET_TAG = r"\s*\(\s*[\d.,]+\s+mã thanh khoản\s*\)"
_BREADTH_ALL = " toàn thị trường"


def _breadth_fix_swapped(text: str, disp: dict, near) -> str:
    """`display_split`: model tráo hai số. Số TOÀN THỊ TRƯỜNG mang nhãn "(N mã thanh khoản)" ⇒
    nhãn đổi thành " toàn thị trường"; "toàn thị trường X%" mà X là số tập thanh khoản ⇒ X về
    số toàn thị trường (giữ số lẻ model viết). Hai số cách ≤1 điểm ⇒ không biết số nào, không
    đụng. Chỉ dòng có MA200 (GTGD "toàn thị trường" không phải độ rộng)."""
    liq, alln = disp["pct"], disp["all_pct"]

    def _wrong(raw: str) -> bool:                    # số toàn thị trường, không phải số tập
        return near(raw, alln) and not near(raw, liq)

    def _line(ln: str) -> str:
        if not _re.search(r"MA\s?200", ln):
            return ln
        ln = _re.sub(
            r"(\d[\d.,]*)(\s*%\s*(?:số\s+)?(?:mã\s+)?(?:cổ phiếu\s+)?(?:đang\s+)?(?:nằm\s+)?"
            r"trên\s+(?:đường\s+)?MA\s?200)" + _BREADTH_SET_TAG,
            lambda m: m.group(1) + m.group(2) + _BREADTH_ALL if _wrong(m.group(1)) else m.group(0),
            ln)
        ln = _re.sub(
            r"([Tt]rên\s+MA\s?200)" + _BREADTH_SET_TAG + r"(\s*:\s*)(\d[\d.,]*)(?=\s*%)",
            lambda m: m.group(1) + _BREADTH_ALL + m.group(2) + m.group(3)
            if _wrong(m.group(3)) else m.group(0), ln)
        ln = _re.sub(
            r"(\d[\d.,]*)(\s*%)" + _BREADTH_SET_TAG,
            lambda m: m.group(1) + m.group(2) + _BREADTH_ALL if _wrong(m.group(1)) else m.group(0),
            ln)

        def _all_fig(m: "_re.Match") -> str:
            raw = m.group(2)
            if not (near(raw, liq) and not near(raw, alln)):
                return m.group(0)
            dec = len(_re.split(r"[.,]", raw)[-1]) if _re.search(r"[.,]\d{1,2}$", raw) else 0
            return f"{m.group(1)}{alln:.{dec}f}"
        return _re.sub(r"(toàn thị trường\s*:?\s*)(\d[\d.,]*)(?=\s*%)", _all_fig, ln)
    return "\n".join(_line(ln) for ln in text.split("\n"))


# Composite-mood pieces (vnstock_market_sentiment._MOODS). Matched separately as
# emoji / word so the guard also fixes HYBRIDS the model emits (e.g. "❄️ Tiêu
# cực" — Sợ-hãi emoji + Tiêu-cực word), not just the exact canonical labels.
_MOOD_EMOJIS = ("🔥", "📈", "⚖️", "📉", "❄️")


_MOOD_WORDS = ("hưng phấn", "tích cực", "thận trọng", "tiêu cực", "sợ hãi")


def enforce_sentiment_consistency(text: str, ctx: dict) -> str:
    """Pin the body's cited market-mood label + momentum to the canonical
    ctx["market_sentiment"] (the same value the Telegram header shows and that
    was injected into the prompt).

    The LLM invents a different reading (close 16/06: header "📉 Tiêu cực,
    momentum -33" but body "❄️ Sợ hãi, momentum -24" — -24 doesn't match ❄️ Sợ
    hãi which needs < -50) or a HYBRID ("❄️ Tiêu cực" — wrong emoji + right word).
    Pins every "momentum N/100" to the real value and the mood after a "Tâm lý
    …:" cue (emoji and/or word) to the real label. Idempotent; no-op without data.
    """
    ms = ctx.get("market_sentiment") or {}
    mood = ms.get("mood")
    mom = ms.get("momentum")
    if not text or not mood or mom is None:
        return text
    try:
        mom = int(mom)
    except (TypeError, ValueError):
        return text
    # Dạng trực tiếp "momentum -51/100" (± markdown quanh số).
    out = _re.sub(r"momentum\s*[*_]{0,2}[+-]?\d+[*_]{0,2}\s*/\s*100",
                  f"momentum {mom:+d}/100", text, flags=_re.IGNORECASE)
    # Dạng chen tính từ "momentum tiêu cực (-51/100)" (close 30/07 01:21 —
    # LLM đệm chữ giữa "momentum" và số làm pattern trên trượt, số -51 là
    # VÍ DỤ trong prompt sống sót). Giữ tính từ, chỉ ghim số trong ngoặc;
    # không đụng dạng "(momentum -29/100)" vì '(' đứng TRƯỚC momentum.
    out = _re.sub(r"(momentum[^\d\n()]{0,24}\()\s*[+-]?\d+\s*(/\s*100\s*\))",
                  lambda m: f"{m.group(1)}{mom:+d}{m.group(2)}",
                  out, flags=_re.IGNORECASE)
    e_alt = "|".join(_re.escape(e) for e in _MOOD_EMOJIS)
    w_alt = "|".join(_MOOD_WORDS)
    # Mood word có thể bị model bọc markdown ("**Sợ hãi**") — close 14/07 lộ
    # ra: "Tâm lý: 📉 Tiêu cực **Sợ hãi**" (label đúng + ĐUÔI mood bịa dính
    # kèm) vì token có `**` không khớp pattern cũ. Cho phép [*_] quanh word
    # và nuốt luôn 1 mood word LẶP ngay sau → chỉ còn canonical.
    tok = rf"[*_]{{0,2}}(?:{w_alt})[*_]{{0,2}}"
    # after "Tâm lý …:" — an emoji+word (± duplicate word), a word alone, or
    # an emoji alone
    mood_pat = rf"(?:(?:{e_alt})\s*)?(?:{tok})(?:\s+{tok})?|(?:{e_alt})"
    out = _re.sub(rf"(Tâm lý[^\n]{{0,40}}?[:\-]\s*)(?:{mood_pat})",
                  lambda m: m.group(1) + mood, out, flags=_re.IGNORECASE)
    # Dạng KHÔNG dấu hai chấm "tâm lý sợ hãi (momentum -29/100)" (close 14/07 —
    # mood sai làm tính từ ngay sau "tâm lý"). CHỈ pin khi có "(…momentum" theo
    # sau (= claim trạng thái hiện tại, không đụng văn tường thuật quá khứ kiểu
    # "tâm lý hưng phấn đã biến mất"). Thay bằng CHỮ mood canonical (bỏ emoji,
    # thường-hóa) để hợp văn xuôi; idempotent (canonical → thay bằng chính nó).
    mood_word = mood.split(maxsplit=1)[-1]
    out = _re.sub(
        rf"(tâm lý\s+)[*_]{{0,2}}(?:{w_alt})[*_]{{0,2}}(?=\s*\([^)\n]*momentum)",
        lambda m: m.group(1) + mood_word.lower(), out, flags=_re.IGNORECASE)
    return out


# Dưới ngưỡng này, "độ rộng tích cực" sai bất kể đà giá — trùng đúng biên 🔴 của
# bảng nhận định trên dashboard (`dashboard/market_commentary._MA200_MIXED`), để
# brief và dashboard không gán hai nhãn khác nhau cho cùng một con số.
# `tests/test_breadth_label_parity.py` canh hai hằng số này khỏi trôi khỏi nhau.
_MA200_CALL_IT_WEAK: float = 30.0


# Chữ định tính sau "độ rộng". "mạnh/tốt" đứng sau động từ ("cải thiện mạnh", "thu hẹp mạnh") là
# trạng từ, không phải lời khen độ rộng.
_BREADTH_WORD_RE = _re.compile(
    r"\b(?:(?P<pos>tích cực|khả quan|lành mạnh)|(?P<adv>tốt|mạnh)|(?P<neg>tiêu cực|xấu|yếu)"
    r"|(?P<stop>trái chiều|phân hóa|hẹp|kém)|(?P<verb>giảm|cải thiện|phục hồi|hồi phục|mở rộng))\b",
    _re.IGNORECASE)
_BREADTH_NOT_RE = _re.compile(r"\b(?:không|chưa|chẳng|kém|thiếu|bớt)(?:\s+\w+){0,2}\s*$", _re.IGNORECASE)


@_skip_pinned_news
def enforce_breadth_quality(text: str, ctx: dict) -> str:
    """Soften a positive breadth claim that contradicts a structurally weak tape.

    The only structural breadth metric is "% trên MA200"; when it's low and the
    backdrop is bearish, calling breadth "tích cực" overstates it (observed close
    16/06: "Độ rộng tích cực với A/D 1.33, và 18% trên MA200" — A/D is a 1-day
    advance/decline read, 18% above MA200 is weak → breadth is mixed). Swaps the
    positive adjective in the "độ rộng …" clause for "trái chiều". Gated on weak
    MA200% + bearish momentum so a genuinely broad market is untouched.
    """
    b = ctx.get("breadth") or {}
    pct = b.get("above_ma200_pct")
    ad = b.get("ad_ratio")
    mom = (ctx.get("market_sentiment") or {}).get("momentum")
    if not text or not isinstance(pct, (int, float)):
        return text
    # Hai nấc kích hoạt:
    #  • pct < 40 VÀ momentum âm — nấc gốc, "cấu trúc yếu + đà xuống".
    #  • pct <= _MA200_CALL_IT_WEAK — nấc THÊM 13/08: dưới ngưỡng này thì gọi
    #    độ rộng "tích cực" là sai BẤT KỂ momentum. Ca thật: 11% trên MA200,
    #    A/D 1.08, momentum +16 → guard cũ đứng ngoài (vì mom ≥ 0) và một
    #    agent viết "Độ rộng thị trường TÍCH CỰC" trong khi 3 agent kia viết
    #    "yếu" trên CÙNG bộ số. Chính dashboard cũng gán nhãn 🔴 "đa số cổ
    #    phiếu trong xu hướng giảm" ở mức này — ba nguồn trong nhà không được
    #    nói ba kiểu về một con số.
    if pct > _MA200_CALL_IT_WEAK and (pct >= 40 or (mom is not None and mom >= 0)):
        return text

    # Chiều NGƯỢC (close 23:58 14/07): A/D 1 phiên DƯƠNG (1.26 ≥ 1.05 — nhãn
    # canonical trong data block là "tích cực") mà brief gọi trơn "độ rộng
    # tiêu cực" ngay cạnh con số → người đọc hiểu phiên nhiều mã giảm hơn.
    # Cấu trúc yếu + ngày dương = "trái chiều" theo đúng quy ước của hệ.
    _neg_wrong = isinstance(ad, (int, float)) and ad >= 1.05

    def _fix(m: "_re.Match") -> str:
        clause = m.group(0)
        # Dừng ở chủ thể khác: "độ rộng …, khối ngoại bán ròng mạnh" — "mạnh" là của khối ngoại
        # ("chỉ 26% mã trên MA200" thì vẫn đang nói độ rộng)
        end = next((x.start() for x in _SUBJECT_RE.finditer(clause)
                    if x.lastgroup != "idx"
                    and x.group(0).lower() not in ("mã", "cổ phiếu", "độ rộng")), len(clause))
        verb = False
        for w in _BREADTH_WORD_RE.finditer(clause, 0, end):
            if w["verb"]:
                verb = True
            elif _BREADTH_NOT_RE.search(clause[:w.start()]) or (w["adv"] and verb):
                continue                          # "không còn yếu", "cải thiện mạnh"
            elif w["pos"] or w["adv"] or (w["neg"] and _neg_wrong):
                return clause[:w.start()] + "trái chiều" + clause[w.end():]
            else:
                return clause                     # đã nói yếu / thu hẹp / trái chiều
        return clause

    return _re.sub(r"[ĐđDd]ộ rộng[^\n.]{0,70}", _fix, text)


# TRẠNG TỪ chen giữa động từ và con số. Không có nhóm này thì guard là NO-OP
# với đúng câu mà model hay viết nhất: close 21/08 "VNINDEX đóng cửa tăng
# **mạnh** +51% so với phiên trước" — 51 là % đổi GTGD bị dán sang chỉ số, và
# `tăng\s*\d` không khớp vì có chữ "mạnh" ở giữa. Danh sách ĐÓNG, không dùng
# `\w+` chung chung: bắt bừa một từ bất kỳ là guard tự tay ghi đè số của mệnh
# đề khác.
_ADVERB = (r"(?:\s+(?:mạnh mẽ|mạnh|nhẹ|vọt|nhanh|sâu|đáng kể|ấn tượng|"
           r"khá|tốt|đột biến|kịch trần))?")


# % của VNINDEX nhưng KHÔNG phải đổi 1 phiên: khung tuần/tháng/năm, "N phiên", so với mốc khác.
_COUNT = r"(?:\d+|vài|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười)"
# "5 phiên", "sau 2 tuần" chỉ là khung của % khi ĐỨNG TRỌN; kèm chữ khác ("sau 5 phiên điều chỉnh")
# là bối cảnh của một % trong ngày.
_SPAN_END = r"(?=\s*(?:[.,;:)]|$)|\s+(?:qua|gần|này|giao dịch|và|nhưng)\b)"
_PERIOD = (r"(?:YTD\b|(?:" + _COUNT + r"\s+)?(?:tuần|tháng|quý|năm)\b|"
           + _COUNT + r"\s+phiên\b" + _SPAN_END + ")")
_AFTER_SPAN = r"sau\s+" + _COUNT + r"\s+(?:phiên|tuần|tháng|quý|năm)\b" + _SPAN_END
_PERIOD_AFTER_RE = _re.compile(
    r"\s*\(?\s*(?:so với(?![^,.;\n]{0,25}(?:(?:phiên(?: cuối tuần)?|hôm)\s+(?:trước|qua)|tham chiếu))"
    r"|(?:kể |tính )?từ\s+(?:đầu|đáy|đỉnh)|" + _AFTER_SPAN + r"|(?:trong|qua|cả|tính|lũy kế|theo)?"
    r"(?:\s*(?:vòng|suốt|cả|hơn|gần|đầu))?\s*" + _PERIOD + ")", _re.IGNORECASE)
_PERIOD_BEFORE_RE = _re.compile(
    r"\btừ đầu\s+(?:tuần|tháng|quý|năm)|\b(?:trong|cả|qua|lũy kế|chốt|cửa)\s+" + _PERIOD
    + r"|\b" + _AFTER_SPAN + r"|\b(?:tuần|tháng|quý|năm|" + _COUNT
    + r"\s+phiên)\s+(?:này|nay|qua|gần)\b|\bYTD\b", _re.IGNORECASE)
_THIS_SESSION_RE = _re.compile(
    r"\bhôm nay\b|\bphiên (?:nay|này|hôm nay|(?:thứ|đầu|cuối)(?:\s+\w+)?\s+tuần này)\b"
    r"|\b(?:đóng cửa|chốt phiên|kết phiên)\b(?!\s+tuần)",
    _re.IGNORECASE)
_HYPOTHETICAL_RE = _re.compile(r"\b(?:nếu|có thể|có lúc|có thời điểm)\b", _re.IGNORECASE)


def _not_day_change(before: str, after: str) -> bool:
    """% quanh vị trí này là của khung khác (tuần/tháng/năm/N phiên), giả định hoặc giữa phiên."""
    if _THIS_SESSION_RE.match(_re.sub(r"^\s*(?:(?:trong|ở|tại)\s+)?", "", after)):
        return False
    if _PERIOD_AFTER_RE.match(after):
        return True
    sent = _re.split(r"[.!?;]\s", before)[-1]
    if _HYPOTHETICAL_RE.search(sent):
        return True
    last = max((m.end() for m in _PERIOD_BEFORE_RE.finditer(sent)), default=-1)
    return last > max((m.end() for m in _THIS_SESSION_RE.finditer(sent)), default=-1)


@_skip_pinned_news
def enforce_vnindex_change(text: str, ctx: dict) -> str:
    """Pin the VNINDEX day-over-day % change to the real value (day_change_pct).

    The model sometimes drops another figure here (observed close 16/06: "tăng
    -24% so với phiên trước" — -24 is the sentiment momentum; the real change was
    +0.31%, also self-contradictory: "tăng" + a negative %). Only touches the
    "tăng/giảm X% so với phiên trước/hôm qua" day-change phrasing (not sector pp
    or weekly moves); idempotent; no-op without day_change_pct.
    """
    dc = (ctx.get("vnindex_tech") or {}).get("day_change_pct")
    if not text or not isinstance(dc, (int, float)):
        return text
    repl = f"{'tăng' if dc >= 0 else 'giảm'} {abs(dc):.2f}%"

    # CHỦ NGỮ phải là chỉ số: mệnh đề GTGD/thanh khoản cũng viết "X% so với
    # phiên trước" nhưng đó là ĐỔI GTGD — pin về day_change_pct là guard TỰ TẠO
    # lỗi (thấy thật close 14/07: "GTGD ... giảm 1.52% so với phiên trước" —
    # 1.52 là % đổi VNINDEX bị guard này đè vào). Nhìn ~45 ký tự trước match:
    # có từ khóa turnover → không đụng.
    _SUBJ_SKIP = ("gtgd", "thanh khoản", "khối lượng", "giá trị giao dịch")

    def _fix(m: "_re.Match") -> str:
        before = text[max(0, m.start() - 45):m.start()].lower()
        if any(k in before for k in _SUBJ_SKIP):
            return m.group(0)
        # "HPG tăng 3.2% so với phiên trước" là % của HPG; không nêu ai ⇒ hiểu là chỉ số
        if _number_owner(_line_before(m)) not in ("idx", None):
            return m.group(0)
        return repl + m.group(1)

    out = _re.sub(
        r"(?:tăng|giảm)" + _ADVERB + r"\s*[+-]?\d[\d.,]*\s*%(\s*so với\s*"
        r"(?:phiên trước(?:\s*đó)?|hôm qua|phiên hôm qua))",
        _fix, text, flags=_re.IGNORECASE)

    # Nhánh 2 — "(tăng|giảm) X%" KHÔNG kèm hậu tố "so với…" (close 15/07:
    # "VNINDEX đóng cửa giảm 1.36% / GTGD…" và "VNINDEX giảm 1.36% với GTGD…"
    # — bar VNINDEX phẳng → day_change_pct=0.00 mà model bịa "giảm 1.36%",
    # mâu thuẫn mục kỹ thuật "+0.00%"). CHỈ đụng khi CHỦ NGỮ neo là chỉ số
    # (vnindex / chỉ số / kết quả phiên trong ~35 ký tự trước) và KHÔNG phải
    # GTGD/thanh khoản. dc≈0 → "gần như đi ngang (0.00%)" cho tự nhiên.
    _SUBJ_IDX = ("vnindex", "chỉ số", "kết quả phiên")
    flat = abs(dc) < 0.005
    repl2 = "gần như đi ngang (0.00%)" if flat else repl

    def _fix2(m: "_re.Match") -> str:
        # ĐỌC TỪ `out`, KHÔNG phải `text` (audit 06/08): nhánh 1 chạy trước và
        # ĐỔI ĐỘ DÀI chuỗi, nên `m.start()` — vị trí trong `out` — trỏ vào chỗ
        # KHÁC của `text`. Ca thật đã dựng lại: nhánh 1 rút "giảm 111,222.333%"
        # thành "tăng 0.31%" (lệch 7 ký tự) → cửa sổ đọc từ `text` mất chữ
        # "chỉ số" → guard bỏ qua đúng chỗ đáng lẽ phải sửa. Chiều ngược lại
        # còn tệ hơn: cửa sổ lệch có thể VÔ TÌNH thấy "vnindex" ở mệnh đề GTGD
        # rồi guard tự tay ghi đè số GTGD bằng day_change_pct.
        before = out[max(0, m.start() - 35):m.start()].lower()
        if any(k in before for k in _SUBJ_SKIP):
            return m.group(0)
        if not any(k in before for k in _SUBJ_IDX):
            return m.group(0)
        line = _line_before(m)
        if _number_owner(line) not in ("idx", None) or _not_day_change(line, out[m.end():m.end() + 60]):
            return m.group(0)
        return repl2

    return _re.sub(r"(?:tăng|giảm)" + _ADVERB + r"\s*[+-]?\d[\d.,]*\s*%",
                   _fix2, out, flags=_re.IGNORECASE)


# "3 phiên tăng", "chuỗi phiên tăng", "các phiên giảm" là ĐẾM phiên, không phải nhãn phiên nay.
_SESSION_COUNT_RE = _re.compile(
    r"(?:(?<![\d.,])\d{1,2}|\b(?:chuỗi|nhiều|mấy|các|những|số|vài|hai|ba|bốn|năm|sáu|bảy|tám|chín|"
    r"mười))\s*$", _re.IGNORECASE)


@_skip_pinned_news
def enforce_session_direction(text: str, ctx: dict) -> str:
    """Nhãn ĐỊNH TÍNH "phiên tăng/giảm (điểm)" phải khớp DẤU day_change_pct.

    Close 23:58 14/07: TLDR "VNINDEX đóng cửa +0.34% … — phiên GIẢM điểm nhẹ
    sau phiên tăng mạnh trước đó" — close DƯƠNG mà gọi phiên giảm (guard
    enforce_vnindex_change chỉ pin dạng có %, không đụng nhãn chữ). CHỈ sửa
    khi mệnh đề nói về PHIÊN NAY: dòng phải có neo "đóng cửa"/"kết quả
    phiên"; bỏ qua match nói về phiên KHÁC ("sau phiên tăng…", "phiên giảm
    trước đó", "hôm qua") và kịch bản tương lai ("nếu/kỳ vọng phiên tăng",
    "ngày mai"). Idempotent; no-op khi thiếu day_change_pct.
    """
    dc = (ctx.get("vnindex_tech") or {}).get("day_change_pct")
    if not text or not isinstance(dc, (int, float)) or dc == 0:
        return text
    want = "tăng" if dc > 0 else "giảm"

    def _fix_line(ln: str) -> str:
        low = ln.lower()
        if "đóng cửa" not in low and "kết quả phiên" not in low:
            return ln

        def _fix(m: "_re.Match") -> str:
            before = ln[max(0, m.start() - 12):m.start()].lower()
            after = ln[m.end():m.end() + 22].lower()
            sent = max(ln.rfind(". ", 0, m.start()), 0)
            # "sau phiên tăng…", "… trước đó/hôm qua", "nếu/kỳ vọng …",
            # "… ngày mai/tiếp theo" → phiên KHÁC, không đụng
            if (_re.search(r"(?:sau|nếu|kỳ vọng|chờ)\s*$", before)
                    or _SESSION_COUNT_RE.search(before)
                    # "HPG đóng cửa …, phiên tăng": xét chủ của MỐC, không phải chủ thể gần "phiên"
                    or _number_owner(ln[:max(0, low.find("đóng cửa", sent, m.start()))]) == "other"):
                return m.group(0)
            if _re.search(r"^\s*\S*\s*(?:trước|hôm qua|ngày mai|tiếp theo|kế tiếp)",
                          after):
                return m.group(0)
            return m.group(1) + want + (m.group(3) or "")

        return _re.sub(r"(phiên\s+)(tăng|giảm)(\s*điểm)?", _fix, ln,
                       flags=_re.IGNORECASE)

    return "\n".join(_fix_line(ln) for ln in text.splitlines())


def enforce_change_verb_sign(text: str, ctx: dict) -> str:
    """Fix a direction verb that contradicts the sign of its own % — "tăng -1%"
    → "giảm 1%", "giảm +5%" → "tăng 5%". The model writes these for the
    GTGD-vs-average and day-move clauses (observed close 16/06: "GTGD … tăng -1%
    so với TB5", "tăng -24% so với phiên trước"). The number's sign is taken as
    authoritative; flip the verb and drop the now-redundant sign. Consistent
    pairs ("tăng +X%", "giảm -…" ambiguous) are left alone; idempotent.
    """
    if not text:
        return text

    def _fix(m: "_re.Match") -> str:
        verb, sign, rest = m.group(1).lower(), m.group(2), m.group(3)
        if verb == "tăng" and sign == "-":
            return "giảm " + rest
        if verb == "giảm" and sign == "+":
            return "tăng " + rest
        return m.group(0)

    return _re.sub(r"(tăng|giảm)\s*([+-])\s*(\d[\d.,]*\s*%)", _fix, text,
                   flags=_re.IGNORECASE)


# ─── #18: số GTGD cả ngày phải mang chú thích khi mã lớn thiếu bar ─────────────
# Prompt bảo model ghi "(chưa gồm N mã lớn thiếu data)" sau số GTGD; model hay
# bỏ. Guard gắn đúng một lần ngay sau lần đầu số canon xuất hiện (`{:,.1f} tỷ`,
# có thể kèm "đồng"). Không có mã thiếu / không có số canon → no-op.
_GTGD_MISSING_MARK = "chưa gồm"


def enforce_gtgd_missing_note(text: str, ctx: dict) -> str:
    mh = (ctx or {}).get("gtgd_missing_heavy") or []
    full = (ctx or {}).get("full_day_gtgd")
    if not text or not mh or not full:
        return text
    try:
        fig = f"{float(full):,.1f} tỷ"
    except (TypeError, ValueError):
        return text
    m = _re.search(_re.escape(fig) + r"(?:\s+đồng)?", text)
    if not m:
        return text
    if _GTGD_MISSING_MARK in text[m.end():m.end() + 60]:
        return text
    note = f" (chưa gồm {len(mh)} mã lớn thiếu data)"
    return text[:m.end()] + note + text[m.end():]


# ─── NN ròng NGÀNH tính thiếu phiên (vnstock thế hệ 6, 11/11) ───────────────────
# Lượt tải NN có ngày lỗi (nguồn/hạn mức) ⇒ market_overview `nn_coverage` mang số phiên thiếu
# THEO KHUNG: `missing_1t` (trong 5 phiên gần nhất) / `missing_1m` (trong 20). Phiên lỗi CŨ
# không làm NN 1T thiếu ⇒ chỉ khung thật sự thiếu mới có nhãn. Prompt dặn; guard gắn nhãn
# MỘT lần mỗi khung, ngay sau số NN ngành đầu tiên của khung đó (số khớp |NN 1T| hoặc |NN 1M|
# của ngành có tên ĐỨNG SÁT số). Đủ phiên ⇒ no-op.
_NN_COVERAGE_MARK = "thiếu"
_NN_WINDOWS = (("1T", "NN 1T (tỷ)", "missing_1t", 5), ("1M", "NN 1M (tỷ)", "missing_1m", 20))
# Nhãn viết CHỮ ĐẦY ĐỦ: `enforce_no_composite_jargon` (chạy sau) đổi "1M" → "1 tháng" trên dòng
# "dòng tiền" — viết tắt trong nhãn bị đổi ⇒ lượt chạy lại (`--from-file`) không nhận ra, gắn lần 2.
_NN_WINDOW_WORD = {"1T": "1 tuần", "1M": "1 tháng"}


def _nn_label(window: str, miss: int, n: int) -> str:
    return (f"NN {_NN_WINDOW_WORD[window]} {_NN_COVERAGE_MARK} {miss}/{n} phiên"
            + (" gần nhất" if window == "1T" else ""))


def nn_coverage_labels(ctx: dict) -> dict:
    """{"1T": "NN 1T thiếu 2/5 phiên" | None, "1M": …} theo `ctx["nn_coverage"]`."""
    cov = (ctx or {}).get("nn_coverage")
    out = {w: None for w, *_ in _NN_WINDOWS}
    if not isinstance(cov, dict):
        return out
    for w, _col, key, n in _NN_WINDOWS:
        try:
            miss = int(cov.get(key) or 0)
        except (TypeError, ValueError):
            continue
        if miss > 0:
            # "gần nhất": 1T vẫn cộng 5 phiên (phiên cũ thế chỗ) — đừng để đọc thành "chỉ có 4 phiên"
            out[w] = _nn_label(w, min(miss, n), n)
    return out


def nn_coverage_label(ctx: dict) -> "str | None":
    """Gộp nhãn các khung thiếu ('NN 1M thiếu 8/20 phiên'); None khi đủ / không rõ."""
    got = [lb for lb in nn_coverage_labels(ctx).values() if lb]
    return "; ".join(got) or None


def enforce_nn_coverage_note(text: str, ctx: dict) -> str:
    """Tên ngành phải ĐỨNG SÁT số: trong ~40 ký tự TRƯỚC số (cắt tại số "… tỷ" gần nhất phía
    trước), hoặc ngay SAU qua từ nối ("… 120 tỷ trong ngành Thép", "… ở ngành Thép") — "bán ròng
    1,040 tỷ ở Ngân hàng hôm nay" / "…, tập trung ở ngân hàng" là NN toàn thị trường, không gắn.
    Số đứng NGAY sau một số NN của cùng ngành, giữa chỉ có nhãn khung + từ nối ("1,032 tỷ (1T)
    và 2,536 tỷ (1M)"), thuộc cùng ngành đó. Dấu "đã gắn" là CHÍNH nhãn của khung."""
    labels = nn_coverage_labels(ctx)
    if not text or not any(labels.values()):
        return text
    sectors = []
    for s in (ctx or {}).get("sectors") or []:
        nm = s.get("Ngành")
        vals = {w: abs(v) for w, col, *_ in _NN_WINDOWS
                if isinstance(v := s.get(col), (int, float)) and abs(v) >= 1}
        if isinstance(nm, str) and nm and vals:
            sectors.append((
                _re.compile(r"(?<!\w)" + _re.escape(nm) + r"(?!\w)", _re.IGNORECASE),
                _re.compile(r"\s*tỷ(?:\s*đồng)?(?:\s*\((?:1 tuần|1T|1 tháng|1M)\))?\s*"
                            r"(?:(?:trong|của)\s+(?:(?:ngành|nhóm)\s+)?|(?:ở|vào)\s+(?:ngành|nhóm)\s+)"
                            + _re.escape(nm) + r"(?!\w)", _re.IGNORECASE),
                vals))
    if not sectors:
        return text
    out = text
    for w, *_ in _NN_WINDOWS:
        label = labels[w]
        if label and not _re.search(_re.escape(f"NN {_NN_WINDOW_WORD[w]} {_NN_COVERAGE_MARK} ")
                                    + r"\d+/\d+ phiên", out):
            out = _label_first_sector_figure(out, sectors, w, label)
    return out


_NN_FIG_RE = r"[-+]?\d[\d.,]*(?=\s*tỷ)"
_NN_FRAME = r"\s*\((?:1 tuần|1T|1 tháng|1M)\)|, 1 (?:tuần|tháng)(?! qua)"
# Giữa hai số NN CÙNG ngành chỉ được có nhãn khung (kể cả nhãn thiếu phiên guard này vừa gắn)
# + từ nối (", ", " và ", "; ", " / ", " còn ")
_NN_OWN_LABEL = r"NN 1 (?:tuần|tháng) thiếu \d+/\d+ phiên(?: gần nhất)?"
_NN_SAME_SECTOR_GAP = (r"(?:\s*\((?:(?:1 tuần|1T|1 tháng|1M)(?:; " + _NN_OWN_LABEL + r")?|"
                       + _NN_OWN_LABEL + r")\)|, 1 (?:tuần|tháng)(?! qua)(?:; " + _NN_OWN_LABEL
                       + r")?){0,2}\s*(?:,|;|/|và|còn|,\s*và)?\s*")
# Số NỐI TIẾP phải tự đóng mệnh đề: nhãn khung riêng, hoặc dấu câu / hết dòng / "và" ngay sau "tỷ"
# — "…, 2,536 tỷ toàn thị trường" là số khác, không phải NN của ngành trước.
_NN_CARRY_TAIL = r"\s*\((?:1 tuần|1T|1 tháng|1M)\)|, 1 (?:tuần|tháng)\b|\s*(?:[.,;)\n]|$|và\b)"


def _label_first_sector_figure(text: str, sectors: list, window: str, label: str) -> str:
    """Gắn `label` sau số NN đầu tiên khớp |NN `window`| của một ngành đứng sát số."""
    def _close(val, v):
        return abs(abs(val) - v) <= max(1.0, 0.02 * v)

    pos = 0
    for line in text.splitlines(keepends=True):
        if "ròng" in line.lower():
            prev = None                        # (sector, vị trí hết "… tỷ") của số NN trước
            for m in _re.finditer(_NN_FIG_RE, line):
                val = _parse_vn_number(m.group(0))
                ty_end = m.end() + _re.match(r"\s*tỷ(?:\s*đồng)?", line[m.end():]).end()
                if val is None:
                    prev = None
                    continue
                before = line[max(0, m.start() - 40):m.start()]
                before = before[max((b.end() for b in _re.finditer(r"\d[\d.,]*\s*tỷ", before)),
                                    default=0):]
                sector = next((sc for sc in sectors
                               if any(_close(val, v) for v in sc[2].values())
                               and (sc[0].search(before) or sc[1].match(line, m.end()))), None)
                if sector is None and prev and _re.fullmatch(_NN_SAME_SECTOR_GAP, line[prev[1]:m.start()]) \
                        and _re.match(_NN_CARRY_TAIL, line[ty_end:]) \
                        and any(_close(val, v) for w2, v in prev[0][2].items() if w2 not in prev[2]):
                    sector = prev[0]          # cùng ngành, KHUNG KHÁC với số trước
                prev = (sector, ty_end, {w2 for w2, v in sector[2].items() if _close(val, v)}) \
                    if sector else None
                # Số có khoảng thời gian KHÁC ngay sau ("(3 tháng)", "… trong ngành X trong quý") không
                # thuộc khung tuần/tháng nào ⇒ không gắn nhãn thiếu phiên (review 12/11: lượt chạy lại đổi chữ).
                am = sector[1].match(line, m.end()) if sector else None
                if sector and (_nn_other_span(line, ty_end) or (am and _nn_other_span(line, am.end()))):
                    continue
                if sector is None or window not in sector[2] or not _close(val, sector[2][window]):
                    continue
                end = ty_end
                frame = _re.match(_NN_FRAME, line[end:])
                if frame:      # gộp vào ngoặc nhãn khung: "(1 tuần; NN 1T thiếu 1/5 phiên gần nhất)"
                    end += frame.end() - (1 if frame.group(0).endswith(")") else 0)
                note = f"; {label}" if line[end:end + 1] == ")" else f" ({label})"
                at = pos + end
                return text[:at] + note + text[at:]
        pos += len(line)
    return text


# ── Nhận định kỹ thuật phải khớp thẻ (PTKT P3, §6/§10d) ────────────────────────
# Chỉ đụng dòng "**Nhận định:**" của mục 📈; ctx không có thẻ ⇒ no-op (`ta_rewrite_insight`).
_TA_DATE_RE = _re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b")
_TA_GLUED_RE = _re.compile(r"[^\W\d_]+[+(]?\d+\)?")          # MA20, TB20, S1, T+5, RSI(14)
_TA_NUM_RE = _re.compile(r"\d[\d.,]*\d|\d")


_TA_SESSIONS_RE = _re.compile(r"(?<![\d.,])(?:[1-9]|10)\s+phiên\b", _re.IGNORECASE)  # "2 phiên"


def _ta_numbers(text: str) -> list[float]:
    t = _TA_SESSIONS_RE.sub(" ", _TA_GLUED_RE.sub(" ", _TA_DATE_RE.sub(" ", text or "")))
    return [v for m in _TA_NUM_RE.finditer(t) if (v := _parse_vn_number(m.group(0))) is not None]


def _ta_allowed(card: dict, ta: dict) -> list[float]:
    """Số có trong thẻ VN-Index (+ MA20, đóng cửa, % đổi phiên của nhãn thẻ) (+ thẻ mã câu nhắc
    tới — cả bản nghìn đồng) + ngưỡng canon mà nhận định được phép nêu (RSI 30/40/60/70, KL xác
    nhận ×TB20, "1 ATR"). Số phiên ≤10 ("2 phiên liên tiếp") không tính là số (`_ta_numbers`)."""
    nums = _ta_numbers(" ".join(str(l) for l in ta.get("lines") or []))
    nums += [float(v) for k in ("ma20", "close", "day_change_pct")
             if isinstance(v := ta.get(k), (int, float))]
    if card is not ta:
        own = _ta_numbers(str(card.get("line") or ""))
        nums += own + [v / 1000 for v in own if v >= 1000]
    nums += [RSI_OVERBOUGHT, RSI_STRONG, RSI_WEAK, RSI_OVERSOLD, 1.0]
    return nums + ([float(ta["vol_mult"])] if ta.get("vol_mult") else [])


def _ta_known(x: float, allowed: list[float]) -> bool:
    """Dung sai LÀM TRÒN của số model viết: số nguyên ±0,5 ("1,733" cho 1,733.20), số lẻ ±0,05
    ("1.2" cho 1.23). Không dung sai tương đối: ở thang chỉ số 0,1% đã là 1,7 điểm — đủ để một
    mức khác (MA50 1,690.10 cạnh S2 1,690.25) lọt."""
    tol = 0.5 if float(x).is_integer() else 0.051
    return any(abs(x - v) <= tol for v in allowed)


def enforce_ta_numbers(text: str, ctx: dict) -> str:
    """Câu nhận định kỹ thuật có số giá/chỉ số KHÔNG có trong thẻ ⇒ bỏ CẢ câu (§10d: "câu nhận
    định có số không nằm trong thẻ ⇒ bỏ câu đó"). So theo giá trị tuyệt đối, dung sai làm tròn
    (0,5 cho số nguyên, 0,05 cho số lẻ); bỏ qua ngày, số dính chữ (MA20, TB20, S1), số phiên."""
    def _keep(sent: str, card: dict) -> "str | None":
        ta = ctx["ta_card"]
        allowed = _ta_allowed(card, ta)
        return sent if all(_ta_known(abs(x), allowed) for x in _ta_numbers(sent)) else None
    return ta_rewrite_insight(text, ctx, _keep)


# Câu nói khung khác (trung/dài hạn, tuần) — nhãn "Xu hướng MA20" của thẻ không phán được nó.
_TA_OTHER_FRAME_RE = _re.compile(r"trung hạn|dài hạn|\btuần\b|\bkhung\b", _re.IGNORECASE)
_TA_TREND_RE = _re.compile(r"xu hướng(?:\s+(?:MA20|ngắn hạn))?\s+(tăng|giảm|đi ngang)",
                           _re.IGNORECASE)


def enforce_ta_trend_words(text: str, ctx: dict) -> str:
    """"xu hướng tăng/giảm/đi ngang" trong nhận định ngược nhãn "Xu hướng MA20" của thẻ ⇒ BỎ câu
    (không thay từ: thay từ trong câu model viết biến câu đúng thành sai — "trung hạn xu hướng
    giảm" thành "tăng"). Không phán — để nguyên — khi câu nói khung khác (trung/dài hạn, tuần,
    khung), có phủ định (không/chưa/chẳng), hoặc chủ thể không rõ (`ta_subject`: ≥2 mã, mã hay
    chỉ số không có thẻ). Thẻ không có nhãn ⇒ để nguyên."""
    cards = (ctx or {}).get("ta_cards") or {}

    def _fix(sent: str, _card: dict) -> "str | None":
        hits = [m.group(1).lower() for m in _TA_TREND_RE.finditer(sent)]
        if not hits or _TA_OTHER_FRAME_RE.search(sent) or _TA_NEGATION_RE.search(sent):
            return sent
        card = ta_subject(sent, ctx["ta_card"], cards)
        label = (card or {}).get("short")
        if not label:
            return sent
        return sent if all(w == label.lower() for w in hits) else None
    return ta_rewrite_insight(text, ctx, _fix)


_TA_RSI_ZONE_RE = _re.compile(r"quá mua|quá bán", _re.IGNORECASE)
_TA_RSI_ALARM_RE = _re.compile(r"điều chỉnh|đảo chiều|cảnh báo", _re.IGNORECASE)
_TA_NEGATED_TAIL_RE = _re.compile(r"\b(?:không|chưa|chẳng)\b(?:\s+\S+){0,3}\s*$", _re.IGNORECASE)
_TA_RSI_MOMENTUM = "đà mạnh"         # nhãn thẻ RSI > 70 (`vnstock_ta_card.RSI_MOMENTUM`)


def enforce_ta_rsi_words(text: str, ctx: dict) -> str:
    """Vùng RSI ("quá mua/quá bán") trong câu nhận định ngược nhãn RSI của thẻ ⇒ BỎ câu. Vùng bị
    phủ định ngay trước nó ("không phải quá mua", "không có tín hiệu quá mua") là KHẲNG ĐỊNH
    ngược: chỉ sai khi vùng đó chính là nhãn thẻ. Chỉ phán câu nói RSI — trừ khi thẻ "đà mạnh"
    mà câu gọi "quá mua" kèm điều chỉnh/đảo chiều/cảnh báo (§16: mã RSI Wilder > 70 VƯỢT
    VN-Index +1,75% T+20 giai đoạn 05–10/2026 — không phải tín hiệu cảnh báo)."""
    cards = (ctx or {}).get("ta_cards") or {}

    def _fix(sent: str, _card: dict) -> "str | None":
        zones = list(_TA_RSI_ZONE_RE.finditer(sent))
        card = ta_subject(sent, ctx["ta_card"], cards) if zones else None
        label = (card or {}).get("rsi_label")
        if not label:
            return sent
        if "rsi" not in sent.lower() and not (label == _TA_RSI_MOMENTUM
                                               and _TA_RSI_ALARM_RE.search(sent)):
            return sent
        for m in zones:
            negated = bool(_TA_NEGATED_TAIL_RE.search(sent[:m.start()]))
            if negated == (m.group(0).lower() == label):
                return None
        return sent
    return ta_rewrite_insight(text, ctx, _fix)


_TA_BREAK_RE = _re.compile(
    r"\b(?:vượt|thủng|phá vỡ|phá)\s+(?:(?:lên|qua|lại|xuống)\s+)?(?:(?:trên|dưới)\s+)?"
    r"(?:(?:mốc|mức|ngưỡng|hỗ trợ|kháng cự|đỉnh|đáy)\s+)?"
    r"(?:(?:[SR][12]|MA\d{2,3})(?:\s*=?\s*\d[\d.,]*\d)?|\d[\d.,]*\d)", _re.IGNORECASE)
_TA_VOLUME_RE = _re.compile(r"\bKL\b|khối lượng|thanh khoản|volume", _re.IGNORECASE)
_TA_DONE_RE = _re.compile(r"\bđã\b", _re.IGNORECASE)


def enforce_ta_breakout_volume(text: str, ctx: dict) -> str:
    """Kịch bản "vượt/thủng <mức>" trong nhận định mà câu không nói khối lượng ⇒ chèn MỘT lần,
    ngay sau mức đầu tiên: "(cần KL ≥ 1.2× TB20)" — ngưỡng xác nhận của thẻ. Câu kể việc ĐÃ xảy
    ra ("đã vượt MA20") không phải kịch bản ⇒ không chèn."""
    def _fix(sent: str, card: dict) -> str:
        m = _TA_BREAK_RE.search(sent)
        if not m or _TA_DONE_RE.search(sent) or _TA_VOLUME_RE.search(sent):
            return sent
        vm = card.get("vol_mult") or ctx["ta_card"].get("vol_mult")
        if not vm:
            return sent
        mult = f"{float(vm):,.2f}".rstrip("0").rstrip(".")
        return f"{sent[:m.end()]} (cần KL ≥ {mult}× TB20){sent[m.end():]}"
    return ta_rewrite_insight(text, ctx, _fix)
