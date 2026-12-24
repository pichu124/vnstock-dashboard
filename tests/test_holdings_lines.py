"""Câu chữ quyền mua và người nội bộ đăng ký bán của tin tối: mốc nào nói, nói mấy lần, nói gì. Dòng nguồn là
dòng thật của SSI (24/12/2026, chép ở test_holdings_feed), đọc bằng đúng hàm của feed. Ngày luôn là tham số."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

import vnstock_holdings_feed as hf
import vnstock_holdings_lines as hl
from tests.test_holdings_feed import HPG_SELL, MSB, PVC, PVS_CEO, SCL, TCI, _deal

THU_24 = date(2026, 12, 24)


def _right(raw, **changed):
    return {**hf.parse_right(raw), "shares": 12_345, **changed}


def _insider(person="Nguyễn Văn A", position="Chủ tịch Hội đồng Quản trị", quantity=1_000_000,
             start="28/12/2026", end="26/01/2027", **rest):
    return hf.parse_insider(_deal("XYZ", "24/12/2026", person, position, "Bán", quantity, start, end, **rest))


def _evenings(right, first: date, last: date, off=()):
    """Mỗi ngày thứ Hai đến thứ Sáu một tin, tin nào cũng gửi được: [(ngày, nhóm, các khoá rút gọn)]."""
    told, out = {}, []
    for n in range((last - first).days + 1):
        day = first + timedelta(days=n)
        if day.weekday() > 4 or day in off:
            continue
        for line in hl.rights_lines([right], told, day):
            told.update(hl.told_entries(line["keys"]))
            out.append((f"{day:%d/%m}", line["group"],
                        ["{2}|{4}".format(*k.split("|")) for k in line["keys"]]))
    return out


# ── Đếm ngày ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("run,deadline,left", [
    (date(2027, 1, 21), date(2027, 1, 25), 2),          # PVC: thứ Năm → thứ Hai
    (date(2027, 1, 20), date(2027, 1, 25), 3),
    (date(2026, 12, 25), date(2026, 12, 29), 2),        # MSB: thứ Sáu → thứ Ba
    (date(2026, 12, 26), date(2026, 12, 29), 2),        # chạy bù sáng thứ Bảy
    (date(2026, 12, 28), date(2026, 12, 29), 1),
    (date(2026, 12, 29), date(2026, 12, 29), 0),
    (date(2026, 12, 30), date(2026, 12, 29), 0),
    (date(2026, 12, 25), date(2026, 12, 27), 0),        # hạn rơi vào Chủ nhật
    (date(2026, 12, 31), date(2027, 1, 5), 2),          # 01/01 nghỉ, tối đó không có tin
    (date(2026, 12, 30), date(2027, 1, 5), 3),
    (date(2027, 4, 29), date(2027, 5, 3), 1),           # 30/04 thứ Sáu, 01/05 thứ Bảy
])
def test_weekdays_left(run, deadline, left):
    assert hl.weekdays_left(run, deadline) == left


def test_a_deadline_on_a_holiday_is_told_the_last_evening_before_it():
    [line] = hl.rights_lines([_right(MSB, transfer_end=None, sub_end="2027-01-01")], {}, date(2026, 12, 31))
    assert line["group"] == "decide"


# ── Quyền mua: nói tối nào ───────────────────────────────────────────────────

def test_pvc_is_told_once_per_milestone_and_from_thursday_for_a_monday_deadline():
    assert _evenings(_right(PVC), date(2027, 1, 4), date(2027, 2, 5)) == [
        ("14/01", "soon", ["transfer|7"]),
        ("20/01", "soon", ["register|7"]),
        ("21/01", "decide", ["transfer|2"]),
        ("27/01", "decide", ["register|2"]),
    ]


def test_msb_is_told_from_friday_for_a_tuesday_deadline():
    assert _evenings(_right(MSB), date(2026, 12, 9), date(2027, 1, 15)) == [
        ("18/12", "soon", ["transfer|7"]),
        ("24/12", "soon", ["register|7"]),
        ("25/12", "decide", ["transfer|2"]),
        ("31/12", "decide", ["register|2"]),                    # tối 01/01 không có tin
    ]


def test_two_deadlines_reaching_a_milestone_the_same_evening_are_one_line():
    right = _right(MSB, sub_end="2027-01-06")
    assert _evenings(right, date(2026, 12, 18), date(2026, 12, 25)) == [
        ("18/12", "soon", ["transfer|7"]), ("25/12", "decide", ["transfer|2", "register|7"])]


def test_machine_off_on_the_milestone_day_tells_it_the_next_evening():
    off = {date(2027, 1, 14), date(2027, 1, 21), date(2027, 1, 22), date(2027, 1, 27)}
    assert _evenings(_right(PVC), date(2027, 1, 4), date(2027, 2, 5), off) == [
        ("15/01", "soon", ["transfer|7"]),
        ("20/01", "soon", ["register|7"]),
        ("28/01", "decide", ["register|2"]),                    # 25/01 là ngày hạn bán quyền: đã muộn
    ]


def test_both_milestones_at_once_print_only_the_near_one_and_mark_both():
    [line] = hl.rights_lines([_right(MSB, sub_end="2027-02-15")], set(), date(2026, 12, 26))
    assert line["group"] == "decide"
    assert line["keys"] == ["MSB|2026-12-08|transfer|2026-12-29|2", "MSB|2026-12-08|transfer|2026-12-29|7"]


def test_near_milestone_told_does_not_fall_back_to_the_far_one():
    right = _right(MSB, sub_end="2027-02-15")
    assert hl.rights_lines([right], {"MSB|2026-12-08|transfer|2026-12-29|2"}, date(2026, 12, 28)) == []


@pytest.mark.parametrize("run", [date(2027, 1, 5), date(2027, 1, 6)])
def test_nothing_on_or_after_the_last_deadline(run):
    """Tin TỐI: hết giờ nộp tiền rồi."""
    assert hl.rights_lines([_right(MSB)], {}, run, covered=run) == []


@pytest.mark.parametrize("covered,run,said", [
    (date(2027, 1, 4), date(2027, 1, 5), "hạn đăng ký và nộp tiền hôm nay (05/01)"),    # chạy bù 08:20
    (date(2026, 12, 28), date(2026, 12, 29), "hạn bán quyền hôm nay (29/12)"),          # tin tối xong lúc 00:20
])
def test_a_late_note_on_the_deadline_day_itself_is_still_the_last_reminder(covered, run, said):
    [line] = hl.rights_lines([_right(MSB)], {}, run, covered)
    assert line["group"] == "decide" and said in line["text"]
    assert hl.rights_lines([_right(MSB)], hl.told_entries(line["keys"]), run, covered) == []


def test_a_deadline_that_passed_over_the_weekend_is_not_told_on_monday():
    right = _right(MSB, transfer_end=None, sub_end="2027-01-10")                        # Chủ nhật
    assert hl.rights_lines([right], {}, date(2027, 1, 11), covered=date(2027, 1, 8)) == []


def test_weekend_deadline_is_still_told_the_friday_before():
    [line] = hl.rights_lines([_right(MSB, transfer_end=None, sub_end="2027-01-10")], {}, date(2027, 1, 8))
    assert line["group"] == "decide"


def test_a_moved_deadline_is_told_again():
    before, moved = _right(MSB), _right(MSB, sub_end="2027-01-06")
    [line] = hl.rights_lines([before], {}, date(2026, 12, 28))
    told = hl.told_entries(line["keys"])
    assert hl.rights_lines([before], told, date(2026, 12, 28)) == []
    [again] = hl.rights_lines([moved], told, date(2026, 12, 28))
    assert (again["group"], again["keys"]) == ("soon", ["MSB|2026-12-08|register|2027-01-06|7"])


def test_each_right_has_its_own_line_and_far_or_dead_rights_are_silent():
    lines = hl.rights_lines([_right(r) for r in (SCL, MSB, PVC, TCI)], {}, date(2026, 12, 25))
    assert [x["text"][:4] for x in lines] == ["MSB:"]
    assert [x["text"][:4] for x in hl.rights_lines([_right(MSB), _right(PVC)], {}, date(2027, 1, 4))] == ["MSB:"]
    both = [_right(PVC), _right(TCI, transfer_end="2027-01-26")]
    assert [x["text"][:4] for x in hl.rights_lines(both, {}, date(2027, 1, 22))] == ["PVC:", "TCI:"]


# ── Quyền mua: nói gì ────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw,changed,run,text", [
    (MSB, {}, date(2026, 12, 25), "MSB: quyền mua 100:25 giá 10,000 đ, hạn đăng ký và nộp tiền 05/01/2027, "
                                  "hạn bán quyền 29/12. Không làm gì là mất quyền."),
    (MSB, {}, date(2026, 12, 29), "MSB: quyền mua 100:25 giá 10,000 đ, hạn đăng ký và nộp tiền 05/01/2027, "
                                  "hạn bán quyền hôm nay (29/12). Không làm gì là mất quyền."),
    (MSB, {}, date(2027, 1, 4), "MSB: quyền mua 100:25 giá 10,000 đ, hạn đăng ký và nộp tiền 05/01, "
                                "đã hết hạn bán quyền. Không làm gì là mất quyền."),
    (PVC, {}, date(2027, 1, 21), "PVC: quyền mua 100:97.051 giá 10,000 đ, hạn đăng ký và nộp tiền 29/01, "
                                 "hạn bán quyền 25/01. Không làm gì là mất quyền."),
    (MSB, {"transfer_end": None, "price": 12_500.0}, date(2027, 1, 4),
     "MSB: quyền mua 100:25 giá 12,500 đ, hạn đăng ký và nộp tiền 05/01, chưa rõ hạn bán quyền. "
     "Không làm gì là mất quyền."),
])
def test_right_text(raw, changed, run, text):
    assert [x["text"] for x in hl.rights_lines([_right(raw, **changed)], {}, run)] == [text]


# ── Người nội bộ đăng ký bán ─────────────────────────────────────────────────

def test_insider_line_and_told_once():
    row = _insider()
    [line] = hl.insider_lines([row], {"XYZ": 625_000.0}, {}, THU_24)
    assert line == {"group": "changed", "keys": [row["key"]],
                    "text": "XYZ: Nguyễn Văn A (Chủ tịch HĐQT) đăng ký bán 1,000,000 cp từ 28/12 đến 26/01/2027, "
                            "bằng 1.6 phiên giao dịch trung bình."}
    assert hl.insider_lines([row], {"XYZ": 625_000.0}, {row["key"]}, THU_24) == []
    assert hl.insider_lines([_insider(quantity=2_000_000)], {}, {row["key"]}, THU_24)      # đăng ký khác


@pytest.mark.parametrize("related,relation,position,who", [
    ("Trần Đình Long", "Con", "Chủ tịch Hội đồng Quản trị", "con của Trần Đình Long, Chủ tịch HĐQT"),
    ("Doãn Gia Cường", "Chị", "Phó Chủ tịch Hội đồng Quản trị", "chị của Doãn Gia Cường, Phó Chủ tịch HĐQT"),
    ("Trần Hồ Bắc", "Em ruột", PVS_CEO, "em ruột của Trần Hồ Bắc, Tổng Giám đốc"),
    # Không phải họ hàng thì chưa rõ ai là gì của ai: "chủ tịch hđqt của Lê B" là câu sai.
    ("Lê B", "Chủ tịch HĐQT", "Chủ tịch HĐQT", "có liên quan tới Lê B, Chủ tịch HĐQT"),
    ("Lê B", "", "", "có liên quan tới Lê B"),
])
def test_related_person_is_named_with_the_insider(related, relation, position, who):
    row = _insider("Bên C", position, related=related, relation=relation)
    [line] = hl.insider_lines([row], {}, {}, THU_24)
    assert line["text"] == f"XYZ: Bên C ({who}) đăng ký bán 1,000,000 cp từ 28/12 đến 26/01/2027."


@pytest.mark.parametrize("position,who", [
    (PVS_CEO, "Nguyễn Văn A (Tổng Giám đốc) đăng"), ("Kế toán trưởng", "Nguyễn Văn A (Kế toán trưởng) đăng"),
    ("", "Nguyễn Văn A đăng")])
def test_position_shown(position, who):
    assert f"XYZ: {who} ký bán" in hl.insider_lines([_insider(position=position)], {}, {}, THU_24)[0]["text"]


@pytest.mark.parametrize("adv,tail", [
    (None, "đến 26/01/2027."), (0, "đến 26/01/2027."),
    (1_000_000.0, "bằng 1.0 phiên giao dịch trung bình."),
    (500.0, "bằng 2,000.0 phiên giao dịch trung bình."),
    (30_000_000.0, "chưa tới 0.1 phiên giao dịch trung bình."),         # không in "bằng 0.0 phiên"
])
def test_size_against_average_volume(adv, tail):
    assert hl.insider_lines([_insider()], {"XYZ": adv}, {}, THU_24)[0]["text"].endswith(tail)


def test_small_sale_by_an_ordinary_insider_is_not_told():
    row = hf.parse_insider(HPG_SELL)                    # 100,000 cp, Thành viên HĐQT độc lập
    assert hl.insider_lines([row], {"HPG": 30_000_000.0}, {}, date(2026, 11, 2)) == []
    assert [x["text"] for x in hl.insider_lines([row], {}, {}, date(2026, 11, 2))] == [
        "HPG: Đặng Ngọc Khánh (Thành viên HĐQT độc lập) đăng ký bán 100,000 cp từ 04/11 đến 03/12."]


# ── Sổ đã nói ────────────────────────────────────────────────────────────────

def test_told_entries_carry_the_deadline_of_both_kinds_of_key():
    [right] = hl.rights_lines([_right(MSB)], {}, date(2027, 1, 4))
    row = _insider("Công ty A|B")
    assert set(hl.told_entries(right["keys"]).values()) == {"2027-01-05"}
    assert hl.told_entries([row["key"]]) == {row["key"]: "2027-01-26"}


def test_prune_told_keeps_sixty_days_after_the_deadline():
    told = {"a": "2026-10-24", "b": "2026-10-25", "c": "2027-01-05"}
    assert hl.prune_told(told, THU_24) == {"b": "2026-10-25", "c": "2027-01-05"}
    assert len(told) == 3                               # không sửa sổ đưa vào


def test_no_number_of_the_user_in_any_text():
    lines = (hl.rights_lines([_right(MSB)], {}, date(2026, 12, 25))
             + hl.insider_lines([{**_insider(), "shares": 12_345}], {}, {}, THU_24))
    assert len(lines) == 2 and not any("12,345" in x["text"] or "12345" in x["text"] for x in lines)
