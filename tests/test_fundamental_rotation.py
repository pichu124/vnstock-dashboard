"""Updater cơ bản XOAY VÒNG theo "mã lâu chưa kiểm nhất trước" (14/11).

Vết thật: thứ Bảy 14/11 là lượt Weekend đầu tiên trên vnstock thế hệ 6. Bước
`fundamentals --force` chạy ~5,8 mã/phút (đo 🖥️: 939 mã / 2h42) ⇒ một lượt đủ
1.754 mã cần ~5 giờ, mà trần task là 180′ ⇒ bị cắt ở mã thứ ~850. Danh sách
mã xếp theo bảng chữ cái nên tuần nào cũng cắt ĐÚNG chỗ đó: nửa sau bảng chữ
cái không bao giờ được cập nhật, và không có gì báo lỗi (doctor chỉ nhìn mtime
của file, mà file được ghi theo lô nên luôn "tươi").

Sửa: sổ `fundamentals_checked.json` ghi ngày mỗi mã được NGUỒN TRẢ LỜI lần cuối
(có số HOẶC rỗng); thứ tự chạy = chưa kiểm bao giờ → cũ nhất → mới nhất. Bị cắt
giữa chừng thì lượt sau tự chạy phần còn lại.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pandas as pd
import pytest

import vnstock_fund_checked as fc

TODAY = date(2026, 11, 14)


def _iso(d: date) -> str:
    return d.isoformat()


# ── hàm thuần ────────────────────────────────────────────────────────────────

def test_fetch_order_never_checked_first_then_oldest_then_alphabetical():
    last = {"AAA": "2026-11-14", "BBB": "2026-11-07", "CCC": "2026-11-14"}
    assert fc.fetch_order(["CCC", "AAA", "DDD", "BBB"], last) == ["DDD", "BBB", "AAA", "CCC"]


def test_fetch_order_without_any_history_is_plain_alphabetical():
    # Kho mới / sổ chưa có: hành vi y như trước khi sửa.
    assert fc.fetch_order(["VCB", "FPT", "ACB"], {}) == ["ACB", "FPT", "VCB"]


def test_last_checked_takes_the_newer_of_ledger_and_updated_at():
    existing = pd.DataFrame({
        "ticker":     ["AAA", "BBB", "CCC", "DDD"],
        "updated_at": ["2026-11-14", "2026-11-07", None, float("nan")],
    })
    checked = {"BBB": "2026-11-14", "AAA": "2026-10-01", "EEE": "2026-11-10"}
    assert fc.last_checked(existing, checked) == {
        "AAA": "2026-11-14",     # parquet mới hơn sổ
        "BBB": "2026-11-14",     # sổ mới hơn parquet (mã "giữ data cũ")
        "EEE": "2026-11-10",     # chỉ có trong sổ
    }                            # CCC/DDD: không có ngày nào ⇒ coi như chưa kiểm


def test_last_checked_survives_frame_without_updated_at_column():
    assert fc.last_checked(pd.DataFrame({"ticker": ["AAA"]}), {}) == {}
    assert fc.last_checked(pd.DataFrame(), {"AAA": "2026-11-14"}) == {"AAA": "2026-11-14"}


@pytest.mark.parametrize("min_age, expect", [
    (0, []),                               # tắt: không bỏ mã nào
    (1, ["AAA"]),                          # kiểm HÔM NAY ⇒ bỏ
    (8, ["AAA", "BBB"]),                   # 7 ngày trước < 8 ⇒ bỏ
])
def test_checked_within_skips_only_recent_ones(min_age, expect):
    last = {"AAA": _iso(TODAY), "BBB": _iso(TODAY - timedelta(days=7)), "ZZZ": "rác"}
    got = fc.checked_within(["AAA", "BBB", "CCC", "ZZZ"], last, min_age, TODAY)
    assert sorted(got) == expect           # CCC chưa kiểm + ZZZ ngày hỏng: không bao giờ bỏ


def test_stale_count_counts_old_and_never_checked():
    last = {"AAA": _iso(TODAY), "BBB": _iso(TODAY - timedelta(days=22)),
            "CCC": _iso(TODAY - timedelta(days=21))}
    # > 21 ngày: BBB (22) và DDD (chưa kiểm). CCC đúng 21 ngày chưa tính.
    assert fc.stale_count(["AAA", "BBB", "CCC", "DDD"], last, 21, TODAY) == 2


# ── sổ trên đĩa ──────────────────────────────────────────────────────────────

def test_ledger_roundtrip_and_tolerates_garbage(tmp_path):
    p = tmp_path / fc.LEDGER_NAME
    assert fc.load(p) == {}                                   # chưa có file
    fc.save({"VCB": "2026-11-14"}, p)
    assert fc.load(p) == {"VCB": "2026-11-14"}
    p.write_text("{ cụt giữa chừng", encoding="utf-8")
    assert fc.load(p) == {}                                   # hỏng ⇒ coi như chưa có
    p.write_text(json.dumps(["không", "phải", "dict"]), encoding="utf-8")
    assert fc.load(p) == {}
    p.write_text(json.dumps({"VCB": "2026-11-14", "BAD": 5, "": "x"}), encoding="utf-8")
    assert fc.load(p) == {"VCB": "2026-11-14"}                # lọc mục sai kiểu


# ── update() thật, nguồn giả ─────────────────────────────────────────────────

@pytest.fixture
def fu(tmp_path, monkeypatch):
    """Updater trỏ vào tmp: parquet, ảnh tháng và sổ đều đi theo FUND_PATH."""
    import vnstock_fundamental_updater as mod
    monkeypatch.setattr(mod, "FUND_PATH", tmp_path / "fundamentals.parquet")
    monkeypatch.setattr(mod, "FUND_HISTORY_DIR", tmp_path / "hist")
    monkeypatch.setattr(mod, "_fetch_cash_flow", lambda t: {})
    monkeypatch.setattr(mod, "_fetch_debt_to_equity", lambda t: None)
    mod.seen = []                                             # thứ tự nguồn bị hỏi

    def _ratios(t):
        mod.seen.append(t)
        if t.startswith("EMPTY"):
            return {}
        if t.startswith("BAD"):
            raise RuntimeError("nguồn nổ")
        return {"pe": 10.0, "roe": 15.0}

    monkeypatch.setattr(mod, "_fetch_ratios", _ratios)
    # Lượt `--tickers` (một nhóm mã) mặc định KHÔNG ghi `fundamentals_run.json` — không được
    # xoá cờ DỪNG của lượt toàn kho. Test dùng `tickers=` nên bật ghi như lượt toàn kho.
    import functools
    monkeypatch.setattr(mod, "update", functools.partial(mod.update, write_status=True))
    yield mod
    del mod.seen


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _ledger(fu) -> dict:
    return fc.load(fu.FUND_PATH.parent / fc.LEDGER_NAME)


def test_update_asks_the_stalest_tickers_first(fu):
    fu._save(pd.DataFrame({
        "ticker":     ["AAA", "BBB", "CCC"],
        "pe":         [1.0, 2.0, 3.0],
        "updated_at": [_today(), "2026-01-07", _today()],
    }))
    fu.update(tickers=["CCC", "AAA", "DDD", "BBB"], force=True, delay=0.0, workers=1)
    assert fu.seen == ["DDD", "BBB", "AAA", "CCC"]


def test_every_answered_ticker_is_stamped_but_errors_are_not(fu):
    # KEEP: đã có số, lần này nguồn trả rỗng ⇒ "giữ data cũ" — dòng parquet KHÔNG đổi,
    # nên chỉ có sổ mới biết nó vừa được hỏi.
    fu._save(pd.DataFrame({"ticker": ["EMPTYKEEP"], "pe": [9.0], "updated_at": ["2026-01-07"]}))
    df = fu.update(tickers=["AAA", "EMPTYKEEP", "EMPTYNEW", "BADX"], force=True,
                   delay=0.0, workers=1)
    led = _ledger(fu)
    assert led == {"AAA": _today(), "EMPTYKEEP": _today(), "EMPTYNEW": _today()}
    assert "BADX" not in led                                   # lỗi ⇒ tuần sau thử lại SỚM
    keep = df.loc[df["ticker"] == "EMPTYKEEP"].iloc[0]
    assert keep["pe"] == 9.0 and keep["updated_at"] == "2026-01-07"   # số cũ giữ nguyên


def test_kept_tickers_do_not_jump_the_queue_next_run(fu):
    """160 mã 'giữ data cũ' ngày 14/11 mang `updated_at` cũ mãi mãi. Không có sổ thì
    tuần nào chúng cũng chen lên đầu hàng, ăn ~28′ của trần 180′."""
    fu._save(pd.DataFrame({"ticker": ["EMPTYKEEP", "OLD"], "pe": [9.0, 5.0],
                           "updated_at": ["2026-01-07", "2026-02-01"]}))
    fu.update(tickers=["EMPTYKEEP"], force=True, delay=0.0, workers=1)   # hỏi rồi, vẫn rỗng
    fu.seen.clear()
    fu.update(tickers=["EMPTYKEEP", "OLD"], force=True, delay=0.0, workers=1)
    assert fu.seen[:2] == ["OLD", "EMPTYKEEP"]       # sau đó là 1 lượt hỏi mã đối chứng


class _Killed(BaseException):
    """Task Scheduler giết tiến trình: không phải Exception nên `_fetch_one` không nuốt."""


def test_a_run_cut_short_is_finished_by_the_next_one(fu, monkeypatch):
    tickers = [f"T{i:02d}" for i in range(10)]
    real = fu._fetch_ratios

    def _dies_at_seven(t):
        if len(fu.seen) >= 7:
            raise _Killed()
        return real(t)

    monkeypatch.setattr(fu, "_fetch_ratios", _dies_at_seven)
    with pytest.raises(_Killed):
        fu.update(tickers=tickers, force=True, delay=0.0, workers=1, batch_save=3)
    first = set(_ledger(fu))                # chỉ những lô ĐÃ LƯU mới được tính là xong
    assert first == {"T00", "T01", "T02", "T03", "T04", "T05"}

    monkeypatch.setattr(fu, "_fetch_ratios", real)
    fu.seen.clear()
    fu.update(tickers=tickers, force=True, delay=0.0, workers=1, batch_save=3)
    assert fu.seen[:4] == ["T06", "T07", "T08", "T09"]         # phần bị bỏ dở đi TRƯỚC
    assert set(_ledger(fu)) == set(tickers)


def test_a_run_cut_short_still_records_reporting_periods(fu, monkeypatch):
    """Sổ kỳ BCTC (`fundamentals_periods.json`) từng chỉ được gấp ở lần lưu CUỐI.
    Lượt T7 nay bị cắt MỖI tuần ⇒ lần lưu cuối không bao giờ tới ⇒ dòng "Kỳ BCTC mới"
    của brief lặng lẽ biến mất. Phải gấp ở MỖI lô đã lưu."""
    from vnstock_fund_periods import LEDGER_NAME, read_ledger

    def _ratios(t):
        fu.seen.append(t)
        if len(fu.seen) > 7:
            raise _Killed()
        return {"pe": 10.0, "debt_to_equity": 1.2, "de_period": "2026-Q3"}

    monkeypatch.setattr(fu, "_fetch_ratios", _ratios)
    with pytest.raises(_Killed):
        fu.update(tickers=[f"T{i:02d}" for i in range(10)], force=True, delay=0.0,
                  workers=1, batch_save=3)
    periods = read_ledger(fu.FUND_PATH.parent / LEDGER_NAME).get("tickers") or {}
    assert set(periods) == {"T00", "T01", "T02", "T03", "T04", "T05"}   # 2 lô đã lưu
    assert periods["T00"]["de"]["period"] == "2026-Q3"


def test_min_age_days_fetches_only_what_today_missed(fu):
    fu.update(tickers=["AAA", "BBB"], force=True, delay=0.0, workers=1)
    fu.seen.clear()
    df = fu.update(tickers=["AAA", "BBB", "CCC", "DDD"], force=True, delay=0.0,
                   workers=1, min_age_days=1)
    assert fu.seen == ["CCC", "DDD"]
    assert sorted(df["ticker"]) == ["AAA", "BBB", "CCC", "DDD"]   # dòng cũ không bị rơi


def test_min_age_days_with_nothing_left_is_a_clean_noop(fu, capsys):
    fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1)
    fu.seen.clear()
    assert fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1, min_age_days=1) is None
    assert fu.seen == []
    assert "--min-age-days" in capsys.readouterr().out


def test_corrupt_ledger_does_not_stop_the_update(fu):
    (fu.FUND_PATH.parent / fc.LEDGER_NAME).write_text("{ cụt", encoding="utf-8")
    fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1)
    assert _ledger(fu) == {"AAA": _today()}


def test_parallel_run_stamps_the_same_tickers_as_sequential(fu):
    fu.update(tickers=["AAA", "BBB", "EMPTYX", "BADX", "CCC"], force=True,
              delay=0.0, workers=4, batch_save=2)
    assert set(_ledger(fu)) == {"AAA", "BBB", "EMPTYX", "CCC"}


def test_weekend_step_keeps_force_and_needs_no_new_flag():
    """Xoay vòng nằm trong thứ tự chạy, không nằm ở cờ: lệnh của task T7 không đổi."""
    import run
    import argparse
    cmds = dict(run._weekend_steps(argparse.Namespace(warehouse="data_warehouse")))
    assert "--force" in cmds["fundamentals"] and "--min-age-days" not in cmds["fundamentals"]


# ── Nguồn hỏng giữa lượt (vết T7 21/11) ──────────────────────────────────────
#
# Lượt 21/11 22:33: ~525 mã đầu bình thường, rồi từ khoảng nửa đêm nguồn trả RỖNG cho
# mọi mã còn lại (1.200+ mã, `0 errors` — `_try_statement` coi lỗi nguồn là "không có
# số"). Bản xoay vòng đóng dấu "đã kiểm" cho mọi mã rỗng ⇒ cả kho bị coi là vừa kiểm:
# lượt sau quay về bảng chữ cái, doctor xanh 21 ngày dù 1.200 mã không được làm mới.

def _silent_after(fu, n_ok: int):
    """Nguồn trả số cho `n_ok` lượt hỏi đầu (kể cả mã đối chứng), rồi câm hẳn."""
    def _ratios(t):
        fu.seen.append(t)
        if len(fu.seen) > n_ok:
            fu._note_source_error(Exception("hết hạn mức (giả)"))
            return {}
        return {"pe": 10.0, "roe": 15.0}
    return _ratios


def _status(fu) -> dict:
    p = fu.FUND_PATH.parent / fu.RUN_STATUS_NAME
    return json.loads(p.read_text(encoding="utf-8"))


def test_source_outage_stops_the_run_and_stamps_only_real_answers(fu, monkeypatch):
    monkeypatch.setattr(fu, "_fetch_ratios", _silent_after(fu, 20))
    tickers = [f"T{i:03d}" for i in range(120)]
    fu.update(tickers=tickers, force=True, delay=0.0, workers=1, batch_save=10)

    assert set(_ledger(fu)) == set(tickers[:20])          # chuỗi rỗng KHÔNG được đóng dấu
    asked = {t for t in fu.seen if t in tickers}           # (mã đối chứng = mã vừa có số, hỏi lại)
    # Dừng sau HAI lần đối chứng thất bại liên tiếp (một lần VCB tạm rỗng không được làm mất cả tuần).
    assert len(asked) == 20 + 2 * fu.OUTAGE_STREAK
    assert fu.LAST_RUN["aborted"]
    st = _status(fu)
    assert st["aborted"] and st["ok"] == 20 and st["asked"] == 20 + 2 * fu.OUTAGE_STREAK
    assert st["running"] is False
    assert st["source_errors"]                            # lỗi nguồn không còn bị nuốt im lặng


def test_next_run_resumes_where_the_outage_began(fu, monkeypatch):
    monkeypatch.setattr(fu, "_fetch_ratios", _silent_after(fu, 20))
    tickers = [f"T{i:03d}" for i in range(120)]
    fu.update(tickers=tickers, force=True, delay=0.0, workers=1, batch_save=10)
    real = {"pe": 10.0, "roe": 15.0}
    fu.seen.clear()

    def _ok(t):
        fu.seen.append(t)
        return dict(real)
    monkeypatch.setattr(fu, "_fetch_ratios", _ok)
    fu.update(tickers=tickers, force=True, delay=0.0, workers=1, batch_save=10)
    assert fu.seen[0] == "T020"                            # mã đầu tiên bị câm đi TRƯỚC
    assert not fu.LAST_RUN["aborted"]
    assert not _status(fu)["aborted"]


def test_legit_empty_streak_is_confirmed_and_stamped(fu):
    """Mã nguồn KHÔNG có số (nhóm 'giữ data cũ') đứng đầu hàng thành chuỗi dài — mã
    đối chứng có số ⇒ đó là rỗng thật, đóng dấu như cũ, không dừng lượt."""
    empties = [f"EMPTY{i:02d}" for i in range(50)]
    fu.update(tickers=empties + ["ZZZ1", "ZZZ2"], force=True, delay=0.0, workers=1)
    assert set(_ledger(fu)) == set(empties) | {"ZZZ1", "ZZZ2"}
    assert not fu.LAST_RUN["aborted"]
    assert fu.seen.index("VCB") == fu.OUTAGE_STREAK        # đối chứng hỏi ĐÚNG ở mã rỗng thứ 40
    assert fu.seen.count("ZZZ1") == 1


def test_trailing_empties_are_stamped_only_if_the_source_is_alive(fu, monkeypatch):
    fu.update(tickers=["AAA", "EMPTYA", "EMPTYB"], force=True, delay=0.0, workers=1)
    assert set(_ledger(fu)) == {"AAA", "EMPTYA", "EMPTYB"}

    (fu.FUND_PATH.parent / fc.LEDGER_NAME).unlink()
    fu.seen.clear()
    monkeypatch.setattr(fu, "_fetch_ratios", _silent_after(fu, 1))
    fu.update(tickers=["AAA", "EMPTYA", "EMPTYB"], force=True, delay=0.0, workers=1)
    # Mã hỏi ĐẦU có số (nguồn trả lời đúng 1 lượt), mọi mã sau + mã đối chứng rỗng ⇒
    # chỉ mã đó được đóng dấu; đuôi rỗng KHÔNG.
    assert set(_ledger(fu)) == {fu.seen[0]}
    assert fu.LAST_RUN["aborted"]
    assert _status(fu)["errors"] == 0                      # rỗng thật sự, không phải mã lỗi


def test_outage_with_workers_cancels_the_rest_of_the_queue(fu, monkeypatch):
    monkeypatch.setattr(fu, "_fetch_ratios", _silent_after(fu, 20))
    tickers = [f"T{i:03d}" for i in range(400)]
    # delay>0: nguồn giả trả lời tức thì thì cả 400 việc xong trước khi luồng chính kịp đọc
    # 60 kết quả — không phân biệt được hàng đợi có bị huỷ hay không. 0,1 s (không phải 0,01):
    # runner CI chậm ghi parquet theo lô ⇒ luồng chính trễ, 4 luồng × 100 mã/s đã kịp hỏi 216/400
    # (CI 04/12). 0,1 s ⇒ không huỷ thì ~10 s cho 400 mã, huỷ thì dừng ~60 mã: chịu được vài giây trễ.
    fu.update(tickers=tickers, force=True, delay=0.1, workers=4, batch_save=10)
    asked = {t for t in fu.seen if t in tickers}
    assert len(asked) < 200, f"hàng đợi không bị huỷ: đã hỏi {len(asked)}/400"
    assert set(_ledger(fu)) <= set(tickers[:24])
    assert fu.LAST_RUN["aborted"]


# ── Nguồn từ chối vì quá tần suất (vết CN 27/12) ─────────────────────────────
#
# Lượt chạy bù 27/12: mã nào cũng `429` không kèm thời gian chờ ⇒ mỗi mã chờ 3 × 61 s rồi tính
# là MÃ LỖI. Bộ dừng sớm chỉ đếm mã RỖNG nên lượt cứ thế đi hết 1.754 mã (~22 giờ), log chỉ có
# một dòng ✗ mỗi 3 phút.

class RateLimitError(Exception):
    """Trùng tên lớp của vnstock: CI không cài vnstock, mà doctor in ra tên lớp này."""


@pytest.fixture(autouse=True)
def _no_real_waiting(monkeypatch):
    from types import SimpleNamespace          # thay cả module: `time.sleep` là của chung, test khác cần nó thật
    monkeypatch.setattr("vnstock_ratelimit.time", SimpleNamespace(sleep=lambda s: None))


def _refused(t):
    raise RateLimitError("Rate limit: nguồn báo vượt giới hạn tần suất (429)")


def test_a_source_refusing_every_ticker_stops_the_run(fu, monkeypatch):
    def _ratios(t):
        fu.seen.append(t)
        _refused(t)
    monkeypatch.setattr(fu, "_fetch_ratios", _ratios)
    tickers = [f"T{i:03d}" for i in range(120)]
    fu.update(tickers=tickers, force=True, delay=0.0, workers=1, batch_save=10)

    assert len(set(fu.seen)) == fu.RATE_LIMIT_STREAK       # dừng ngay, không hỏi thêm mã đối chứng
    assert "429" in fu.LAST_RUN["aborted"]
    st = _status(fu)
    assert st["aborted"] and st["errors"] == fu.RATE_LIMIT_STREAK and st["running"] is False
    assert st["source_errors"]["RateLimitError"]["count"] == fu.RATE_LIMIT_STREAK   # doctor in tên này
    assert _ledger(fu) == {}                               # lượt sau hỏi lại từ đầu


@pytest.mark.parametrize("answer", [{"pe": 10.0, "roe": 15.0}, {}])       # rỗng thật cũng là trả lời
def test_refusals_below_the_streak_do_not_stop_the_run(fu, monkeypatch, answer):
    """Chạm trần rồi lại chạy tiếp được là chuyện thường: có mã được trả lời xen giữa thì đếm lại."""
    def _ratios(t):
        fu.seen.append(t)
        if t in fu.CANARY_TICKERS:
            return {"pe": 10.0}
        if int(t[1:]) % 8:                                # 7 mã bị từ chối, 1 mã được trả lời
            _refused(t)
        return dict(answer)
    monkeypatch.setattr(fu, "_fetch_ratios", _ratios)
    tickers = [f"T{i:03d}" for i in range(80)]
    fu.update(tickers=tickers, force=True, delay=0.0, workers=1)
    assert set(tickers) <= set(fu.seen) and not fu.LAST_RUN["aborted"]
    assert fu.LAST_RUN["errors"] == 70
    assert set(_ledger(fu)) == set(tickers[::8])          # mã bị từ chối không được đóng dấu


def test_other_errors_in_a_row_are_not_refusals(fu):
    fu.update(tickers=[f"BAD{i:02d}" for i in range(20)] + ["ZZZ"], force=True, delay=0.0, workers=1)
    assert fu.LAST_RUN["errors"] == 20 and fu.LAST_RUN["ok"] == 1 and not fu.LAST_RUN["aborted"]


def test_one_burst_hitting_every_worker_does_not_stop_the_run(fu, monkeypatch):
    """`--workers 8`: một đợt nghẽn là đủ 8 mã cùng bị từ chối ⇒ ngưỡng phải theo số luồng."""
    import threading
    burst_over, counted, real_print = threading.Event(), [], fu.console.print

    def _print(*a, **kw):                                 # vòng chính in ✗ = nó đã đếm mã đó
        if "✗" in str(a):
            counted.append(a)
            if len(counted) == 10:
                burst_over.set()
        real_print(*a, **kw)

    def _ratios(t):
        if int(t[1:]) < 10:
            _refused(t)
        burst_over.wait(5)
        return {"pe": 10.0, "roe": 15.0}
    monkeypatch.setattr(fu.console, "print", _print)
    monkeypatch.setattr(fu, "_fetch_ratios", _ratios)
    fu.update(tickers=[f"T{i:03d}" for i in range(60)], force=True, delay=0.0, workers=8)
    assert fu.LAST_RUN["ok"] == 50 and not fu.LAST_RUN["aborted"]


@pytest.mark.parametrize("statement", ["_fetch_cash_flow", "_fetch_debt_to_equity"])
def test_a_refused_side_statement_is_a_refusal_not_a_success(fu, monkeypatch, statement):
    """Chỉ số có số mà báo cáo phụ bị 429: trước đây tính là OK, đóng dấu, đi hết kho (~22 giờ)."""
    monkeypatch.setattr(fu, statement, _refused)
    fu.update(tickers=[f"T{i:03d}" for i in range(120)], force=True, delay=0.0, workers=1)
    assert "429" in fu.LAST_RUN["aborted"] and len(fu.seen) == fu.RATE_LIMIT_STREAK
    assert _ledger(fu) == {} and fu.LAST_RUN["ok"] == 0


@pytest.mark.parametrize("statement", ["_fetch_cash_flow", "_fetch_debt_to_equity"])
def test_a_broken_side_statement_still_keeps_the_ratios(fu, monkeypatch, statement):
    """Chỉ 429 mới bỏ cả mã. Báo cáo phụ hỏng kiểu khác thì chỉ số vẫn được lưu như trước."""
    def _broken(t):
        raise ValueError("bảng lạ")
    monkeypatch.setattr(fu, statement, _broken)
    fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1)
    assert fu.LAST_RUN["ok"] == 1 and set(_ledger(fu)) == {"AAA"}


def test_a_live_canary_restarts_the_refusal_count(fu, monkeypatch):
    """Mã đối chứng có số cũng là nguồn đã trả lời."""
    def _ratios(t):
        fu.seen.append(t)
        if t in fu.CANARY_TICKERS:
            return {"pe": 10.0}
        if int(t[1:]) % 8 == 0:
            _refused(t)
        fu._note_source_error(Exception("timeout (giả)"))
        return {}
    monkeypatch.setattr(fu, "_fetch_ratios", _ratios)
    tickers = [f"T{i:03d}" for i in range(120)]
    fu.update(tickers=tickers, force=True, delay=0.0, workers=1)
    assert set(tickers) <= set(fu.seen) and not fu.LAST_RUN["aborted"]


def test_a_short_queue_refused_entirely_is_not_reported_as_done(fu, monkeypatch, capsys):
    monkeypatch.setattr(fu, "_fetch_ratios", _refused)
    assert fu.main(["--tickers", "VCB", "FPT", "--force", "--delay", "0"]) == fu.EXIT_SOURCE_SILENT
    assert "Done!" not in capsys.readouterr().out


def test_ctrl_c_while_the_workers_wind_down_keeps_the_reason(fu, monkeypatch, capsys):
    """Đã quyết dừng nhưng còn đợi luồng đang ngủ ~3′: phải nói ngay, và bấm Ctrl+C không mất lý do."""
    from concurrent.futures import ThreadPoolExecutor
    real = ThreadPoolExecutor.shutdown
    seen_at_shutdown = {}

    def _interrupted(self, *a, **kw):
        real(self, *a, **kw)
        seen_at_shutdown.update(status=_status(fu), out=capsys.readouterr().out)
        raise KeyboardInterrupt
    monkeypatch.setattr(ThreadPoolExecutor, "shutdown", _interrupted)
    monkeypatch.setattr(fu, "_fetch_ratios", _refused)
    with pytest.raises(KeyboardInterrupt):
        fu.update(tickers=[f"T{i:03d}" for i in range(60)], force=True, delay=0.0, workers=4)
    at_stop = seen_at_shutdown["status"]
    assert "429" in at_stop["aborted"] and "429" in seen_at_shutdown["out"]
    assert at_stop["running"] is True                     # chưa ghi kho xong: lượt khác chưa được vào
    st = _status(fu)
    assert "429" in st["aborted"] and st["crashed"] == "KeyboardInterrupt" and st["running"] is False


class _KeyExpired(Exception):
    context = {"source": "fhsc", "http_status": 401, "source_code": "AUTH_KEY_EXPIRED"}


@pytest.mark.parametrize("workers", [1, 4])
def test_an_expired_key_stops_the_run_at_the_first_answer(fu, monkeypatch, workers):
    """🖥️ 27/12: 20 mã `AUTH_KEY_EXPIRED` rồi FHSC chuyển sang 429 suốt 4 giờ. Khoá chết là chết hẳn."""
    def _ratios(t):
        fu.seen.append(t)
        fu._note_source_error(_KeyExpired("API key expired"))
        return {}
    monkeypatch.setattr(fu, "_fetch_ratios", _ratios)
    fu.update(tickers=[f"T{i:03d}" for i in range(400)], force=True, delay=0.5, workers=workers)
    why = fu.LAST_RUN["aborted"]
    assert "hết hạn" in why and "vnstock keys set fhsc" in why and ".env" in why
    assert len(fu.seen) <= 3 * workers and _ledger(fu) == {}


@pytest.mark.parametrize("statement", ["_fetch_cash_flow", "_fetch_debt_to_equity"])
def test_a_key_dying_between_two_statements_does_not_stamp_the_ticker(fu, monkeypatch, statement):
    def _expired(t):
        fu._note_source_error(_KeyExpired("API key expired"))
        return {} if statement == "_fetch_cash_flow" else None
    monkeypatch.setattr(fu, statement, _expired)
    fu.update(tickers=["AAA", "BBB"], force=True, delay=0.0, workers=1)
    assert fu.seen == ["AAA"] and "hết hạn" in fu.LAST_RUN["aborted"]
    assert _ledger(fu) == {} and fu.LAST_RUN["ok"] == 0


def test_refusals_mixed_with_other_source_errors_still_stop(fu, monkeypatch):
    """Lỗi nguồn khác (tính là rỗng) xen với 429: không mã nào được trả lời thật."""
    def _ratios(t):
        fu.seen.append(t)
        if int(t[1:]) % 2:
            _refused(t)
        fu._note_source_error(Exception("timeout (giả)"))
        return {}
    monkeypatch.setattr(fu, "_fetch_ratios", _ratios)
    fu.update(tickers=[f"T{i:03d}" for i in range(120)], force=True, delay=0.0, workers=1)
    assert fu.LAST_RUN["aborted"] and len(set(fu.seen)) == 2 * fu.RATE_LIMIT_STREAK


def test_cli_exits_3_when_the_source_refuses(fu, monkeypatch):
    monkeypatch.setattr(fu, "_fetch_ratios", _refused)
    assert fu.main(["--tickers", *[f"T{i:03d}" for i in range(60)], "--force",
                    "--delay", "0", "--workers", "4"]) == fu.EXIT_SOURCE_SILENT


@pytest.mark.parametrize("alive,dead,shown", [
    ("_fetch_cash_flow", "_fetch_debt_to_equity", "{'operating_cf': 7.0}"),
    ("_fetch_debt_to_equity", "_fetch_cash_flow", "D/E (từ balance sheet): 7.0")])
def test_diag_survives_a_refusing_source(fu, monkeypatch, capsys, alive, dead, shown):
    """Doctor khuyên chạy `--diag VCB` khi lượt bị dừng ⇒ chính nó không được nổ vì 429."""
    from types import SimpleNamespace
    import vnstock_auth
    monkeypatch.setattr(vnstock_auth, "get_vnstock", lambda t: SimpleNamespace(finance=SimpleNamespace()))
    monkeypatch.setattr(fu, "_fetch_ratios", _refused)
    monkeypatch.setattr(fu, alive, lambda t: {"operating_cf": 7.0} if "cash" in alive else 7.0)
    monkeypatch.setattr(fu, dead, _refused)
    fu.diag("VCB")
    out = capsys.readouterr().out
    assert out.count("429") == 2 and shown in out     # lỗi hàm này không che số hàm kia


def test_cli_exits_1_when_the_run_was_stopped(fu, monkeypatch):
    monkeypatch.setattr(fu, "_fetch_ratios", _silent_after(fu, 0))
    # 3 (không phải 1): mã 1 cũng là mã của traceback chưa bắt — phải phân biệt được.
    assert fu.main(["--tickers", *[f"T{i:03d}" for i in range(60)], "--force",
                    "--delay", "0"]) == 3
    monkeypatch.setattr(fu, "_fetch_ratios", lambda t: {"pe": 1.0})
    assert fu.main(["--tickers", "AAA", "--force", "--delay", "0"]) == 0


def test_swallowed_source_errors_are_counted(monkeypatch):
    """`_try_statement` vẫn coi lỗi nguồn là 'rỗng' (một mã nguồn không có BCTC là
    chuyện thường), nhưng nay ĐẾM theo loại để lượt chạy in ra và ghi trạng thái."""
    import sys
    import types

    import vnstock_fundamental_updater as mod
    errors = types.ModuleType("vnstock.errors")

    class VnstockError(Exception):
        def __init__(self, msg, code=None):
            super().__init__(msg)
            self.code = code

    class RateLimitError(VnstockError):
        pass

    class SourceError(VnstockError):
        pass

    errors.VnstockError, errors.RateLimitError, errors.SourceError = VnstockError, RateLimitError, SourceError
    pkg = types.ModuleType("vnstock")
    pkg.errors = errors
    monkeypatch.setitem(sys.modules, "vnstock", pkg)
    monkeypatch.setitem(sys.modules, "vnstock.errors", errors)
    mod._reset_source_errors()

    def _boom(**kw):
        raise SourceError("quota exceeded", code="VNSTOCK_SOURCE_QUOTA")
    assert mod._try_statement(_boom, {}) is None
    assert mod._try_statement(_boom, {}) is None
    got = mod._source_error_summary()
    assert got == {"SourceError/VNSTOCK_SOURCE_QUOTA": {"count": 2, "sample": "quota exceeded"}}


def test_flaky_source_never_stamps_tickers_whose_emptiness_was_a_source_error(fu, monkeypatch):
    """Nguồn chập chờn: cứ 5 lượt gọi 1 lượt có số, 4 lượt kia là lỗi nguồn bị nuốt thành
    'rỗng'. Mã có số xen giữa không được chứng thực cho các mã rỗng-vì-lỗi trước nó."""
    answered = set()

    def _flaky(t):
        fu.seen.append(t)
        if len(fu.seen) % 5 == 0:
            answered.add(t)
            return {"pe": 1.0}
        fu._note_source_error(Exception("timeout (giả)"))
        return {}
    monkeypatch.setattr(fu, "_fetch_ratios", _flaky)
    tickers = [f"T{i:03d}" for i in range(300)]
    fu.update(tickers=tickers, force=True, delay=0.0, workers=1, batch_save=25)
    assert set(_ledger(fu)) == answered
    st = _status(fu)
    assert st["src_err_tickers"] == 300 - len(answered)


class _KilledLater(BaseException):
    pass


def test_status_is_written_as_the_run_goes_so_a_killed_run_clears_an_old_abort(fu, monkeypatch):
    """Lượt T7 luôn bị trần 180′ cắt TRƯỚC khi tới cuối `update()` ⇒ trạng thái phải được ghi
    từ đầu lượt và mỗi lô; không thì một lần bị dừng làm doctor réo mãi với ngày cũ."""
    monkeypatch.setattr(fu, "_fetch_ratios", _silent_after(fu, 0))
    fu.update(tickers=[f"T{i:03d}" for i in range(60)], force=True, delay=0.0, workers=1)
    assert _status(fu)["aborted"]

    fu.seen.clear()

    def _dies(t):
        fu.seen.append(t)
        if len(fu.seen) > 12:
            raise _KilledLater()
        return {"pe": 1.0}
    monkeypatch.setattr(fu, "_fetch_ratios", _dies)
    with pytest.raises(_KilledLater):
        fu.update(tickers=[f"U{i:03d}" for i in range(60)], force=True, delay=0.0,
                  workers=1, batch_save=5)
    st = _status(fu)
    # Lượt hỏng giữa chừng (Ctrl+C / traceback) ghi `running: false` trước khi thoát — không thì
    # lượt chạy lại ngay sau báo nhầm "lượt khác đang chạy" suốt 45′. (Task bị Windows giết
    # bằng TerminateProcess thì không kịp ghi — chỉ còn ngưỡng 45′.)
    assert st["running"] is False and not st["aborted"]
    assert st["asked"] == 12                               # số mã đã xong lúc hỏng, không phải lô 10
    assert st["crashed"] == "_KilledLater"


def test_a_run_with_nothing_left_to_ask_clears_an_old_abort(fu, monkeypatch):
    fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1)
    monkeypatch.setattr(fu, "_fetch_ratios", _silent_after(fu, 0))
    fu.update(tickers=["EMPTYX"], force=True, delay=0.0, workers=1)
    assert _status(fu)["aborted"]
    assert fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1, min_age_days=1) is None
    assert not _status(fu)["aborted"]


def test_a_route_going_silent_keeps_the_old_cash_flow_and_de(fu):
    """Có từ trước (tìm ra 25/11): ratio có số mà route dòng tiền câm ⇒ dòng mới thiếu
    `operating_cf` ⇒ `drop_duplicates(keep="last")` xoá số cũ (123 → NaN) dù mã mang ngày
    hôm nay. Giữ CẶP (số, kỳ) cũ khi lượt này không lấy được — kỳ cũ cho biết số đã cũ."""
    fu._save(pd.DataFrame({"ticker": ["AAA"], "pe": [9.0], "operating_cf": [123.0],
                           "ocf_period": ["2025"], "debt_to_equity": [1.5],
                           "de_period": ["2025"], "updated_at": ["2026-11-14"]}))
    df = fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1)
    row = df.loc[df["ticker"] == "AAA"].iloc[0]
    assert row["pe"] == 10.0                                  # số mới vẫn vào
    assert row["operating_cf"] == 123.0 and row["ocf_period"] == "2025"
    assert row["debt_to_equity"] == 1.5 and row["de_period"] == "2025"


def test_check_survives_placeholders_without_a_date(fu, tmp_path, monkeypatch):
    """Dòng giữ chỗ nay không mang `updated_at`; pandas 2.x ném TypeError khi `.max()`
    trộn chuỗi với None — `--check` không được nổ."""
    prices = tmp_path / "prices"
    for t in ("AAA", "BBB"):
        (prices / f"ticker={t}").mkdir(parents=True)
    monkeypatch.setattr(fu, "PRICES_DIR", prices)
    fu._save(pd.DataFrame({"ticker": ["AAA", "BBB"], "pe": [1.0, None],
                           "updated_at": ["2026-11-21", None]}).astype({"updated_at": object}))
    fu.check()


def test_clean_empty_outage_without_any_error_is_also_stopped(fu, monkeypatch):
    """Nguồn câm kiểu trả bảng RỖNG mà không báo lỗi: chỉ bước đối chứng phân biệt được.
    Mọi mã trong chuỗi đều 'sạch' ⇒ nếu đối chứng không chặn thì cả chuỗi bị đóng dấu."""
    def _quiet(t):
        fu.seen.append(t)
        return {"pe": 1.0} if len(fu.seen) <= 20 else {}
    monkeypatch.setattr(fu, "_fetch_ratios", _quiet)
    tickers = [f"T{i:03d}" for i in range(150)]
    fu.update(tickers=tickers, force=True, delay=0.0, workers=1, batch_save=10)
    assert set(_ledger(fu)) == set(tickers[:20])
    assert fu.LAST_RUN["aborted"] and _status(fu)["src_err_tickers"] == 0


class UnsupportedError(Exception):
    """Như `vnstock.errors.UnsupportedError`: route không đọc được CHO MÃ NÀY."""
    code = "VNSTOCK_ROUTE_UNSUPPORTED"


def test_ticker_scoped_errors_count_as_a_real_empty_answer(fu, monkeypatch):
    """Nguồn có thể báo 'mã này không có dữ liệu' bằng lỗi (route không hỗ trợ cho mã đó)
    thay vì trả bảng rỗng. Coi là lỗi nguồn thì nhóm ~160 mã 'giữ data cũ' không bao giờ
    được đóng dấu, đứng đầu hàng mãi và doctor réo vĩnh viễn (review 25/11)."""
    def _scoped(t):
        fu.seen.append(t)
        if t.startswith("NODATA"):
            fu._note_source_error(UnsupportedError("route không hỗ trợ cho mã này"))
            return {}
        return {"pe": 1.0}
    monkeypatch.setattr(fu, "_fetch_ratios", _scoped)
    nodata = [f"NODATA{i:03d}" for i in range(60)]
    fu.update(tickers=nodata + ["ZZZ"], force=True, delay=0.0, workers=1)
    assert set(_ledger(fu)) == set(nodata) | {"ZZZ"}
    st = _status(fu)
    assert st["src_err_tickers"] == 0 and not st["aborted"]
    assert "UnsupportedError/VNSTOCK_ROUTE_UNSUPPORTED" in st["source_errors"]


def test_source_scoped_errors_are_never_stamped_even_when_the_source_is_alive(fu, monkeypatch):
    class NetworkError(Exception):
        code = "VNSTOCK_SOURCE_NETWORK"

    def _net(t):
        fu.seen.append(t)
        if t.startswith("NET"):
            fu._note_source_error(NetworkError("timeout"))
            return {}
        return {"pe": 1.0}
    monkeypatch.setattr(fu, "_fetch_ratios", _net)
    fu.update(tickers=["AAA", "NET1", "NET2", "ZZZ"], force=True, delay=0.0, workers=1)
    assert set(_ledger(fu)) == {"AAA", "ZZZ"}
    assert _status(fu)["src_err_tickers"] == 2


def test_a_subset_run_does_not_clear_the_store_wide_abort(fu, monkeypatch, tmp_path):
    import vnstock_fundamental_updater as real_mod
    monkeypatch.setattr(fu, "_fetch_ratios", _silent_after(fu, 0))
    fu.update(tickers=[f"T{i:03d}" for i in range(60)], force=True, delay=0.0, workers=1)
    assert _status(fu)["aborted"]
    monkeypatch.setattr(fu, "_fetch_ratios", lambda t: {"pe": 1.0})
    real_mod.update.func(tickers=["VCB"], force=True, delay=0.0, workers=1)   # mặc định: không ghi
    assert _status(fu)["aborted"], "lượt --tickers một nhóm mã không được xoá cờ DỪNG của lượt T7"


# ── Chạy chồng: task T7 + task CN cùng bật lúc mở máy (máy tắt cả cuối tuần) ──────

def _other_run(fu, minutes_ago: int, *, pid=None, machine=None):
    import os
    import socket
    from datetime import datetime, timedelta
    st = {"running": True, "pid": pid if pid is not None else os.getpid() + 1,
          "machine": machine or socket.gethostname(),
          "updated_at": (datetime.now() - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds")}
    (fu.FUND_PATH.parent / fu.RUN_STATUS_NAME).write_text(json.dumps(st), encoding="utf-8")


def test_a_second_run_skips_while_another_process_is_running(fu):
    """Hai tiến trình cùng ghi `fundamentals.parquet` + sổ ⇒ lần ghi sau đè mất kết quả
    lần trước. Lượt đến sau thấy lượt kia đang chạy (trạng thái mới trong 45′) thì BỎ QUA."""
    _other_run(fu, minutes_ago=5)
    assert fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1) is None
    assert fu.seen == []
    assert fu.LAST_RUN["skipped"]
    assert _status(fu)["running"] is True                  # không đè trạng thái của lượt kia


def test_a_stale_running_status_does_not_block(fu):
    """Lượt bị trần 180′ giết để lại `running: true` — quá 45′ không cập nhật là đã chết."""
    _other_run(fu, minutes_ago=fu.CONCURRENT_STALE_MIN + 5)
    fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1)
    assert fu.seen == ["AAA"] and not fu.LAST_RUN.get("skipped")


def test_a_running_status_from_this_very_process_does_not_block(fu):
    import os
    _other_run(fu, minutes_ago=1, pid=os.getpid())
    fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1)
    assert fu.seen == ["AAA"]


def test_status_records_who_is_running(fu):
    import os
    fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1)
    st = _status(fu)
    assert st["pid"] == os.getpid() and st["machine"]


def test_cli_exits_0_when_skipped_for_a_concurrent_run(fu):
    _other_run(fu, minutes_ago=2)
    assert fu.main(["--force", "--delay", "0", "--min-age-days", "7"]) == 0



def test_a_running_status_from_the_future_still_blocks_within_the_window(fu):
    """Đồng hồ máy ghi chạy nhanh hơn máy đọc vài phút ⇒ `updated_at` nằm ở 'tương lai'."""
    _other_run(fu, minutes_ago=-10)
    assert fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1) is None
    _other_run(fu, minutes_ago=-(fu.CONCURRENT_STALE_MIN + 60))   # lệch cả giờ ⇒ không tin
    fu.update(tickers=["AAA"], force=True, delay=0.0, workers=1)
    assert fu.seen == ["AAA"]


def test_status_heartbeat_keeps_a_slow_run_visible_between_batches(fu, monkeypatch):
    """Nguồn bắt chờ hạn mức ⇒ một lô 50 mã có thể > 45′ ⇒ lượt sống bị coi là chết. Luồng nền
    làm mới `updated_at` mỗi HEARTBEAT_S giây, không đợi hết lô."""
    import time as _time
    writes = []
    real = fu._write_run_status
    monkeypatch.setattr(fu, "_write_run_status", lambda st: (writes.append(dict(st)), real(st)))
    monkeypatch.setattr(fu, "HEARTBEAT_S", 0.05)

    def _slow(t):
        fu.seen.append(t)
        _time.sleep(0.3)
        return {"pe": 1.0}
    monkeypatch.setattr(fu, "_fetch_ratios", _slow)
    fu.update(tickers=["AAA", "BBB"], force=True, delay=0.0, workers=1, batch_save=100)
    running = [w for w in writes if w.get("running")]
    assert len(running) >= 3, f"chỉ {len(running)} lần ghi trong lúc chạy — không có nhịp tim"
    assert writes[-1]["running"] is False
