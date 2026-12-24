"""Lưới cho `vnstock_corp_ratio` — đọc tỉ lệ quyền từ TIÊU ĐỀ sự kiện.

Module này sinh ra sau một phép kiểm khớp đến 4 chữ số (19/08). Vietstock trả
về cho PET hai sự kiện cùng ngày GDKHQ 09/07 — `20:1` và `5:2` — cộng dồn trên
số cổ phiếu gốc ra hệ số **1.45**, trong khi bộ chữa kho đo ĐỘC LẬP TỪ GIÁ được
**1.4499×**. Lệch 0,007%. Đó là bằng chứng cho cả chẩn đoán lệch cơ sở lẫn LUẬT
GHÉP dùng ở đây.

Lưới canh ba cái bẫy, cả ba đều đủ sức tạo ra một con số sai trông thuyết phục:
  1. Cộng dồn ≠ nhân dây chuyền (1.45 vs 1.47).
  2. "Tỷ lệ 10%" của cổ tức TIỀN MẶT là 10% MỆNH GIÁ, không phải 10% thị giá.
  3. Đọc được MỘT PHẦN sự kiện còn tệ hơn không đọc được gì.
"""
from __future__ import annotations

import unicodedata

import pytest

from vnstock_corp_ratio import (
    PAR_VALUE_VND,
    _to_number,
    adjusted_price,
    adjusts_price,
    combine,
    event_kind,
    parse_event,
    without_repeats,
)


# ── Ca thật: PET 19/08 ──────────────────────────────────────────────────────

_PET = ["Trả cổ tức  năm 2025  bằng cổ phiếu, tỷ lệ 20:1",
        "Thưởng cổ phiếu, tỷ lệ 5:2"]


def test_pet_matches_the_factor_measured_from_prices():
    """1 + 0.05 + 0.40 = 1.45 — khớp 1.4499× mà bộ chữa đo từ giá."""
    c = combine(_PET)
    assert c["share_ratio"] == pytest.approx(0.45)
    assert 1 + c["share_ratio"] == pytest.approx(1.4499, abs=1e-3)


def test_same_exdate_events_add_up_they_do_not_compound():
    """Nhân dây chuyền ra 1.47 — lệch 1,4%, đủ để sai."""
    c = combine(_PET)
    assert 1 + c["share_ratio"] == pytest.approx(1.45)
    assert 1 + c["share_ratio"] != pytest.approx(1.05 * 1.40)


# ── Đọc từng tiêu đề ────────────────────────────────────────────────────────

@pytest.mark.parametrize("title,ratio", [
    ("Trả cổ tức bằng cổ phiếu, tỷ lệ 20:1", 1 / 20),
    ("Thưởng cổ phiếu, tỷ lệ 5:2", 2 / 5),
    ("Trả Cổ tức bằng Cổ phiếu tỉ lệ 5.0%", 0.05),
    ("THUONG CO PHIEU, TY LE 10:3", 0.3),          # không dấu, chữ hoa
    ("Trả cổ tức bằng cổ phiếu tỷ lệ 100/12", 0.12),
    # VCI 05/10 (GMD): "cổ phiếu thưởng" — thứ tự NGƯỢC với "thưởng cổ phiếu"
    ("Phát hành cổ phiếu - Cổ phiếu thưởng tỉ lệ 50.0%", 0.5),
    (unicodedata.normalize("NFD", "Phát hành cổ phiếu - Cổ phiếu thưởng tỉ lệ 50.0%"), 0.5),
    ("Cổ phiếu thưởng tỉ lệ 9.5%", 0.095),
    # Mệnh giá là chú thích, không phải tiền chia
    ("Thưởng cổ phiếu, tỷ lệ 5:2 (mệnh giá 10.000 đồng/CP)", 0.4),
    ("Trả cổ tức bằng cổ phiếu, tỷ lệ 20:1, mệnh giá 10,000 đồng/cổ phiếu", 0.05),
    # Chia tách: 1 cổ phiếu cũ THÀNH 2 mới, không phải nhận thêm 2
    ("Chia tách cổ phiếu tỷ lệ 1:2", 1.0),
    ("Tách cổ phiếu, tỷ lệ 2:5", 1.5),
    ("Chia tách cổ phiếu tỷ lệ 1:10", 9.0),        # chia tách thật thì trên 300% vẫn đúng
    # Một dấu trong phần trăm hoặc ở vế B là THẬP PHÂN dù có đúng 3 chữ số sau nó
    ("Phát hành cổ phiếu - Trả Cổ tức bằng Cổ phiếu tỉ lệ 11.745%", 0.11745),
    ("Trả cổ tức bằng cổ phiếu, tỷ lệ 13,125%", 0.13125),
    ("Trả cổ tức bằng cổ phiếu, tỷ lệ 100:12.345", 0.12345),
    ("Trả cổ tức bằng cổ phiếu, tỷ lệ 1.000:181", 0.181),      # vế A: hàng nghìn
    ("Thưởng cổ phiếu, tỷ lệ 100:183", 1.83),                  # TMB
    ("Thưởng cổ phiếu, tỷ lệ 100000:169684", 1.69684),         # CLM
    ("Thưởng cổ phiếu, tỷ lệ 1:3", 3.0),
])
def test_stock_ratios(title, ratio):
    assert parse_event(title) == {"kind": "stock",
                                  "share_ratio": pytest.approx(ratio)}


@pytest.mark.parametrize("title,vnd", [
    ("Trả cổ tức năm 2024 bằng tiền, 500 đồng/CP", 500.0),
    ("Trả cổ tức bằng tiền, 1.500 đồng/cổ phiếu", 1500.0),
    ("Trả cổ tức bằng tiền mặt, tỷ lệ 10%", 0.10 * PAR_VALUE_VND),
    # VCI in số kiểu EN, số tiền là vế CUỐI sau dấu gạch (MWG 05/10)
    ("Trả cổ tức bằng tiền mặt - Đợt 2 2025 - 1,000 VND", 1000.0),
    ("Trả cổ tức bằng tiền mặt - Cả năm 2025 - 700 VND", 700.0),
    ("Trả cổ tức bằng tiền mặt - 1,500 đồng - Đợt 1 2026", 1500.0),
    ("Trả cổ tức bằng tiền, 1,000 đồng/CP", 1000.0),
    ("Trả cổ tức bằng tiền mặt, tỷ lệ 15% mệnh giá (1,500 đồng/CP)", 1500.0),
    ("Trả cổ tức bằng tiền, tỷ lệ 10% (mệnh giá 10.000 đồng)", 1000.0),
    ("Trả cổ tức bằng tiền, tỷ lệ 10% (mệnh giá 10.000 đồng/CP)", 1000.0),
    ("Trả cổ tức bằng tiền, tỷ lệ 10% mệnh giá (10.000 đồng/CP)", 1000.0),
    ("Trả cổ tức năm 2025, trị giá 500 đồng/CP", 500.0),
    ("Trả cổ tức bằng tiền mặt, tỷ lệ 7.125%", 712.5),
])
def test_cash_amounts(title, vnd):
    assert parse_event(title) == {"kind": "cash", "cash_vnd": pytest.approx(vnd)}


def test_cash_percent_is_of_par_value_not_of_market_price():
    """Bẫy VN kinh điển: 10% của cổ tức tiền mặt = 1.000đ, không phải 10% thị giá."""
    got = parse_event("Trả cổ tức bằng tiền, tỷ lệ 10%")
    assert got["cash_vnd"] == pytest.approx(1_000.0)


# ── Số kiểu EN lẫn VN ───────────────────────────────────────────────────────
# Tiêu đề VN dùng '.' làm NGHÌN, VCI in kiểu EN ("1,000 VND"). Bản cũ coi mọi
# ',' là thập phân ⇒ "1,000" ra 1.0 — cổ tức 1.000đ thành 1đ, và guard in một
# giá tham chiếu gần như KHÔNG đổi trông rất thuyết phục.

@pytest.mark.parametrize("raw,num", [
    ("1,000", 1000.0),        # EN: 3 chữ số sau ',' là NGHÌN
    ("1,000,000", 1_000_000.0),
    ("1,500.5", 1500.5),      # EN đủ hai dấu: dấu đứng SAU là thập phân
    ("1.500", 1500.0),        # VN: 3 chữ số sau '.' là NGHÌN
    ("1.000.000", 1_000_000.0),
    ("1.500,5", 1500.5),      # VN đủ hai dấu
    ("5,5", 5.5),             # VN thập phân
    ("5.0", 5.0),
    ("50.0", 50.0),
    ("0.500", 0.5),           # số 0 dẫn đầu không bao giờ là nhóm nghìn
    ("20", 20.0),
])
def test_to_number_reads_both_vn_and_en_formats(raw, num):
    assert _to_number(raw) == pytest.approx(num)


def test_en_thousands_comma_is_not_a_decimal_point():
    assert _to_number("1,000") != pytest.approx(1.0)


# ── Từ chối khi không chắc ──────────────────────────────────────────────────

@pytest.mark.parametrize("title", [
    "Phát hành thêm cho cổ đông hiện hữu, tỷ lệ 2:1",   # có giá mua
    "Chào bán cổ phiếu ra công chúng, tỷ lệ 10:1",
    "Quyền mua cổ phiếu, tỷ lệ 5:1",
    # Giá phát hành viết "đồng/cp" từng bị đọc thành cổ tức tiền 10.000đ
    "Phát hành thêm cổ phiếu tỷ lệ 2:1, giá 10,000 đồng/cp",
    "Phát hành thêm cổ phiếu cho cổ đông hiện hữu, tỷ lệ 4:1 giá 15.000 đồng/cổ phiếu",
    "Phát hành cổ phiếu, giá phát hành là 10,000 đồng/cp",
    "Phát hành cổ phiếu, giá phát hành dự kiến 10,000 đồng/cp",
    "Phát hành cổ phiếu cho cổ đông hiện hữu, tỷ lệ 4:1 (10.000 đồng/CP)",
    "Phát hành thêm, tỷ lệ 1:1, giá 10,000 đồng/CP",
    "Trả cổ tức bằng tiền 500 đồng/CP và phát hành thêm cổ phiếu tỷ lệ 2:1, giá 10,000 đồng/cp",
    "Phát hành cổ phiếu trả cổ tức, giá 10.000 đồng/cp",
])
def test_rights_issues_are_refused_not_guessed(title):
    """Phát hành có giá mua cần thêm giá phát hành — không suy được từ tiêu đề."""
    assert parse_event(title) is None


@pytest.mark.parametrize("title", [
    "Đại hội cổ đông thường niên 2026",
    "Trả cổ tức bằng cổ phiếu",          # có loại, KHÔNG có tỉ lệ
    "", None, "tỷ lệ 0:0",
    # Chia tách ghi ngược (hay gộp?) — không đoán chiều
    "Chia tách cổ phiếu tỷ lệ 2:1", "Chia tách cổ phiếu tỷ lệ 1:1", "Chia tách cổ phiếu tỷ lệ 100%",
    # Không nói chia bằng gì: 10% cổ phiếu khác hẳn 1.000đ
    "Trả cổ tức năm 2025, tỷ lệ 10%",
    # Trên 300% gần như chắc là đọc sai số ⇒ thà nói không đọc được còn hơn chia mức cắt cho 5
    "Thưởng cổ phiếu, tỷ lệ 1:4", "Trả cổ tức bằng cổ phiếu, tỷ lệ 350%",
    "Chia tách cổ phiếu tỷ lệ 1:12.345", "Chia tách cổ phiếu tỷ lệ 1:12345",
    # Vế A là hàng nghìn thì vế B cùng kiểu số là 1,500 hay 1.5?
    "Thưởng cổ phiếu, tỷ lệ 1.000:1.500", "Thưởng cổ phiếu, tỷ lệ 100:1.234.567",
])
def test_unreadable_titles_return_none(title):
    assert parse_event(title) is None


@pytest.mark.parametrize("title", [
    # "thường" (PHỔ THÔNG) và "thưởng" trùng nhau sau khi bỏ dấu — hoán đổi
    # sáp nhập mà đọc thành thưởng là chia giá cho 2.2, sai hoàn toàn.
    "Phát hành cổ phiếu thường để hoán đổi, tỷ lệ 1:1.2",
    "Niêm yết bổ sung cổ phiếu thường, tỷ lệ 5%",
    # Không dấu thì không phân biệt được thưởng/thường ⇒ không đoán
    "Co phieu thuong ti le 50%",
    # Mệnh giá không phải số tiền chia
    "Trả cổ tức bằng tiền mặt, mệnh giá 10.000 đồng",
    # "đồng thời" — số đứng trước nó là năm, không phải tiền
    "Trả cổ tức bằng tiền mặt - 2025 đồng thời chốt danh sách cổ đông",
])
def test_lookalike_words_are_not_read_as_distributions(title):
    assert parse_event(title) is None


@pytest.mark.parametrize("title,kind", [
    ("Trả cổ tức bằng tiền, 500 đồng/CP", "cash"), ("Thưởng cổ phiếu, tỷ lệ 5:2", "stock"),
    ("Chia tách cổ phiếu tỷ lệ 1:2", "stock"), ("Quyền mua cổ phiếu, tỷ lệ 5:1", None),
    ("Phát hành cổ phiếu cho người lao động", None), (None, None)])
def test_event_kind_says_cash_shares_or_unreadable(title, kind):
    assert event_kind(title) == kind


def test_short_name_of_the_annual_meeting_does_not_adjust_the_price():
    """"ĐHCĐ" (thiếu một chữ Đ) cũng là đại hội cổ đông: tiêu đề VCI viết cả hai kiểu."""
    assert adjusts_price("ĐHCĐ thường niên 2026") is False
    assert adjusts_price("ĐHCĐ thông qua trả cổ tức bằng tiền") is True


@pytest.mark.parametrize("title", [
    "Niêm yết thêm 10,000,000 cổ phiếu", "Chuyển sàn giao dịch từ HNX sang HOSE", "Tạm ngừng giao dịch",
    "Hủy niêm yết", "ĐHCĐ bất thường 2026",
    "Ngừng giao dịch để chuyển sàn", "Đình chỉ giao dịch cổ phiếu", "NIEM YET BO SUNG CO PHIEU",
    # Cổ phiếu của quyền cũ nay mới lên sàn: giá đã điều chỉnh từ ngày không hưởng quyền, không đổi lần nữa
    "Niêm yết bổ sung cổ phiếu phát hành cho người lao động",
    "Niêm yết bổ sung cổ phiếu trả cổ tức bằng cổ phiếu tỷ lệ 10:1",
    "Niêm yết bổ sung cổ phiếu thưởng tỉ lệ 50.0%",
    # UPCoM gọi niêm yết là "đăng ký giao dịch"
    "Đăng ký giao dịch bổ sung cổ phiếu thưởng tỉ lệ 50.0%", "Hủy đăng ký giao dịch",
    "Giao dịch bổ sung 5,000,000 cổ phiếu trả cổ tức bằng cổ phiếu tỷ lệ 10:1",
])
def test_listing_moving_and_suspension_do_not_adjust_the_price(title):
    assert adjusts_price(title) is False


@pytest.mark.parametrize("title", [
    "Trả cổ tức bằng cổ phiếu tỉ lệ 10%", "Trả cổ tức bằng cổ phiếu tỉ lệ 10%, niêm yết bổ sung trên HOSE",
    "Phát hành cổ phiếu - Cổ phiếu thưởng tỉ lệ 50.0%, niêm yết bổ sung",
    "Cổ phiếu thưởng tỉ lệ 50.0% cho cổ phiếu đang niêm yết",
    "Trả cổ tức năm 2025 cho cổ phiếu niêm yết, tỷ lệ 10%",
    "Ngày đăng ký cuối cùng và giao dịch không hưởng quyền trả cổ tức bằng tiền, 500 đồng/CP",
    "Phát hành thêm cho cổ đông hiện hữu, niêm yết bổ sung", "Quyền mua cổ phiếu, tỷ lệ 5:1, tạm ngừng giao dịch",
])
def test_a_distribution_that_mentions_listing_still_adjusts_the_price(title):
    assert adjusts_price(title) is True


@pytest.mark.parametrize("exact, rounded", [("16:1", "6.3%"), ("18:1", "5.6%"), ("30:1", "3.3%")])
def test_without_repeats_sees_through_one_decimal_rounding(exact, rounded):
    """Tỉ lệ nhỏ làm tròn một chữ số lệch tới 1% của chính nó; vẫn là một quyền ghi hai lần."""
    titles = [f"Trả cổ tức bằng cổ phiếu, tỷ lệ {exact}", f"Phát hành cổ phiếu - Trả cổ tức bằng cổ phiếu tỉ lệ {rounded}"]
    assert without_repeats(titles) == titles[:1]


def test_without_repeats_drops_only_the_same_kind_and_amount():
    bonus, again = "Cổ phiếu thưởng tỉ lệ 50.0%", "Thưởng cổ phiếu, tỷ lệ 100:50"
    assert without_repeats([bonus, again, bonus]) == [bonus]
    third, rounded = "Thưởng cổ phiếu, tỷ lệ 3:1", "Cổ phiếu thưởng tỉ lệ 33.33%"      # nguồn làm tròn
    assert without_repeats([third, rounded]) == [third]
    assert without_repeats(_PET) == _PET                                       # 5% và 40%: hai quyền
    cash = ["Trả cổ tức bằng tiền, 500 đồng/CP", "Trả cổ tức bằng tiền mặt, tỷ lệ 5%"]
    assert without_repeats([*cash, bonus]) == [cash[0], bonus]
    unread = ["Quyền mua cổ phiếu, tỷ lệ 5:1", "Phát hành cổ phiếu ESOP"]
    assert without_repeats(unread) == unread and without_repeats([]) == []


def test_partial_parse_is_worse_than_none():
    """Đọc được 1/2 sự kiện thì KHÔNG được gộp — thiếu một vế là ra 1.05 hoặc
    1.40 thay vì 1.45, và cả hai đều trông hợp lý."""
    assert combine([_PET[0], "Đại hội cổ đông thường niên"]) is None


@pytest.mark.parametrize("title", [
    "Trả cổ tức bằng tiền mặt và cổ phiếu, 500 đồng/CP, thưởng cổ phiếu tỷ lệ 10:1",
    "Trả cổ tức bằng cổ phiếu tỷ lệ 10:1 và 500 đồng/cp",
    "Trả cổ tức bằng tiền mặt tỷ lệ 5% và bằng cổ phiếu tỷ lệ 10%",
    "Trả cổ tức cổ phiếu tỷ lệ 10:1 (10.000 đồng/cp)",
    "Trả cổ tức bằng tiền mặt và cổ phiếu, tỷ lệ 10%",
    "Trả cổ tức bằng cổ phiếu tỷ lệ 10:1, thưởng cổ phiếu tỷ lệ 10:2",
])
def test_two_distributions_in_one_title_are_refused(title):
    """Đọc một vế rồi bỏ vế kia ra một con số sai trông hợp lý."""
    assert parse_event(title) is None


def test_combine_of_nothing_is_none():
    assert combine([]) is None and combine(None) is None


# ── Quy đổi giá tham chiếu ──────────────────────────────────────────────────

def test_vix_reference_price():
    """Ca thật brief 19/08: VIX 13,100 + cổ tức cổ phiếu 5% → 12,476."""
    assert adjusted_price(13_100, ["Trả Cổ tức bằng Cổ phiếu tỉ lệ 5.0%"]) \
        == pytest.approx(12_476, abs=1)


def test_pet_reference_price_uses_both_events():
    assert adjusted_price(29_000, _PET) == pytest.approx(20_000, abs=1)


def test_cash_is_subtracted_before_the_ratio_is_applied():
    """`P_adj = (P − D) / (1 + r)` — trừ tiền TRƯỚC rồi mới chia tỉ lệ."""
    got = adjusted_price(20_000, ["Trả cổ tức bằng tiền, 1.000 đồng/CP",
                                  "Thưởng cổ phiếu, tỷ lệ 10:1"])
    assert got == pytest.approx((20_000 - 1_000) / 1.1)


def test_cash_only_event_just_subtracts():
    assert adjusted_price(20_000, ["Trả cổ tức bằng tiền, 500 đồng/CP"]) \
        == pytest.approx(19_500)


@pytest.mark.parametrize("price", [0, -1, None, "x"])
def test_bad_price_returns_none(price):
    assert adjusted_price(price, _PET) is None


def test_absurd_result_is_refused():
    """Cổ tức tiền mặt lớn hơn cả thị giá ⇒ dữ liệu sai, không trả số âm."""
    assert adjusted_price(400, ["Trả cổ tức bằng tiền, 500 đồng/CP"]) is None


def test_gmd_reference_price_after_50pct_bonus():
    """Ca thật brief 05/10: GMD đang mở BUY @78 mà thưởng 50% GDKHQ 07/10 —
    giá tham chiếu ≈ giá ÷ 1.5."""
    assert adjusted_price(78_000, ["Phát hành cổ phiếu - Cổ phiếu thưởng tỉ lệ 50.0%"]) \
        == pytest.approx(52_000, abs=1)


def test_mwg_reference_price_subtracts_1000_not_1():
    assert adjusted_price(80_000, ["Trả cổ tức bằng tiền mặt - Đợt 2 2025 - 1,000 VND"]) \
        == pytest.approx(79_000)


def test_unreadable_events_give_no_number():
    assert adjusted_price(13_100, ["Đại hội cổ đông thường niên"]) is None
