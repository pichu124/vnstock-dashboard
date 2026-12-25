"""Khoá API FHSC hết hạn sau 30 ngày: báo trước, báo khi đã hết, không bao giờ lộ khoá (U96).
Không test nào đọc keyring hay kho thật: conftest thay bộ đọc khoá và chuyển sổ về tmp."""
from __future__ import annotations

import hashlib
import json
import sys
import types
from datetime import date, datetime

import pandas as pd
import pytest

import vnstock_auth
import vnstock_doctor as doc
import vnstock_events as ev
import vnstock_ops_alerts as ops
import vnstock_parquet_io as pio
import vnstock_source_keys as sk
from tests.conftest import freeze_today, needs

READ_REAL_KEY = sk.fingerprint               # giữ trước khi conftest thay
READ_SENT_KEY = sk.sent_fingerprint
KEY = "khoa-gia-0123456789abcdef"
OLD_KEY = "khoa-cu-fedcba9876543210"
DEC_26 = date(2026, 12, 26)


@pytest.fixture(autouse=True)
def _desktop(monkeypatch):
    monkeypatch.setenv("COMPUTERNAME", "PICHU")
    _on(monkeypatch, DEC_26)


def _on(monkeypatch, day):
    """Sang ngày khác cũng là sang tiến trình khác."""
    freeze_today(monkeypatch, sk, day=day)
    monkeypatch.setattr(sk, "_heard_on", None)


def _key(monkeypatch, fp):
    monkeypatch.setattr(sk, "fingerprint", lambda: fp)


def _book():
    return json.loads((sk._META / sk.STATE_NAME).read_text(encoding="utf-8"))


def _mine():
    return _book()["PICHU"]["fhsc"]


def _count_writes(monkeypatch):
    real, writes = pio.write_json_atomic, []
    monkeypatch.setattr(pio, "write_json_atomic", lambda data, path, **k: writes.append(path) or real(data, path, **k))
    return writes


# ── Đếm ngày ─────────────────────────────────────────────────────────────────

def test_the_count_starts_the_day_this_machine_first_sees_the_key(monkeypatch):
    _key(monkeypatch, "aaa")
    assert sk.key_status() == {"expired": None, "days_left": 30, "until": date(2027, 1, 25)}
    _on(monkeypatch, date(2027, 1, 20))
    assert sk.key_status()["days_left"] == 5
    assert _book() == {"PICHU": {"fhsc": {"aaa": {"first_seen": "2026-12-26"}}}}


def test_a_new_key_restarts_the_count_and_forgets_the_old_expiry(monkeypatch):
    _key(monkeypatch, "aaa")
    sk.fhsc_answered(expired=True)
    assert sk.key_status()["expired"] == "2026-12-26"
    _on(monkeypatch, date(2026, 12, 28))
    _key(monkeypatch, "bbb")
    assert sk.key_status() == {"expired": None, "days_left": 30, "until": date(2027, 1, 27)}
    assert _mine()["bbb"] == {"first_seen": "2026-12-28"}


def test_a_process_still_on_the_old_key_does_not_reset_the_count_of_the_new_one(monkeypatch):
    """Khoá trong `.env`: dashboard mở từ trước lúc sửa thấy khoá cũ ở CẢ hai cách đọc."""
    _key(monkeypatch, "moi")
    sk.key_status()
    _on(monkeypatch, date(2027, 1, 10))
    _key(monkeypatch, "cu")
    sk.fhsc_answered(expired=True)
    assert sk.key_status()["expired"] == "2027-01-10"
    _on(monkeypatch, date(2027, 1, 20))
    _key(monkeypatch, "moi")
    assert sk.key_status() == {"expired": None, "days_left": 5, "until": date(2027, 1, 25)}


def test_the_book_keeps_only_the_latest_keys(monkeypatch):
    for month in range(1, 8):
        _on(monkeypatch, date(2027, month, 1))
        _key(monkeypatch, f"k{month}")
        sk.key_status()
    assert sorted(_mine()) == ["k5", "k6", "k7"]


def test_each_machine_keeps_its_own_line_in_the_shared_file(monkeypatch):
    _key(monkeypatch, "aaa")
    sk.fhsc_answered(expired=True)
    monkeypatch.setenv("COMPUTERNAME", "CFA-BINHLD-LT")
    _on(monkeypatch, date(2026, 12, 27))
    _key(monkeypatch, "bbb")
    assert sk.key_status()["expired"] is None
    assert _book() == {"PICHU": {"fhsc": {"aaa": {"first_seen": "2026-12-26", "expired": "2026-12-26"}}},
                       "CFA-BINHLD-LT": {"fhsc": {"bbb": {"first_seen": "2026-12-27"}}}}


def test_without_a_key_nothing_is_written(monkeypatch):
    sk.fhsc_answered(expired=True)
    assert sk.key_status() is None and not (sk._META / sk.STATE_NAME).exists()


# ── Dấu của khoá ─────────────────────────────────────────────────────────────

def _hash(key):
    return hashlib.sha256(key.encode()).hexdigest()[:12]


def _keys(key):
    return types.SimpleNamespace(values={"api_key": types.SimpleNamespace(reveal=lambda: key)})


def _fake_library(monkeypatch, load, sent=KEY):
    names = ("vnstock_oapi", "vnstock_oapi.core", "vnstock_oapi.core.credentials",
             "vnstock_oapi.sources", "vnstock_oapi.sources.fhsc")
    mods = {n: types.ModuleType(n) for n in names}
    mods["vnstock_oapi.core"].credentials = mods["vnstock_oapi.core.credentials"]
    mods["vnstock_oapi.core.credentials"].load = load
    mods["vnstock_oapi"].source = lambda name: types.SimpleNamespace(credentials=_keys(sent))
    mods["vnstock_oapi.sources.fhsc"].SPEC = types.SimpleNamespace(credentials=("trường khoá",))
    for n, m in mods.items():
        monkeypatch.setitem(sys.modules, n, m)


def test_only_a_short_hash_of_the_key_is_ever_kept_or_printed(monkeypatch, capsys):
    asked = []

    def load(*a):
        asked.append(a)
        return _keys(KEY)
    _fake_library(monkeypatch, load)
    monkeypatch.setattr(sk, "fingerprint", READ_REAL_KEY)
    sk.fhsc_answered(expired=True)
    said = json.dumps(doc.check_source_keys(), ensure_ascii=False) + capsys.readouterr().out
    assert asked[0] == ("fhsc", "default", ("trường khoá",))
    assert list(_mine()) == [_hash(KEY)]
    stored = (sk._META / sk.STATE_NAME).read_text(encoding="utf-8")
    assert KEY[:6] not in stored and KEY[:6] not in said


def test_a_key_that_cannot_be_read_is_none_and_silent(monkeypatch, capsys):
    def load(*a):
        raise RuntimeError(f"keyring hỏng khi đọc {KEY}")
    _fake_library(monkeypatch, load)
    assert READ_REAL_KEY() is None
    monkeypatch.setitem(sys.modules, "vnstock_oapi", None)              # chưa cài thư viện
    monkeypatch.delitem(sys.modules, "vnstock_oapi.core")
    assert READ_REAL_KEY() is None and READ_SENT_KEY() is None
    out = capsys.readouterr()
    assert out.out + out.err == ""


@needs("vnstock_oapi")
def test_the_real_library_still_gives_the_key_this_way(monkeypatch, tmp_path):
    import vnstock_oapi
    from vnstock_oapi.core import credentials
    monkeypatch.setattr(vnstock_oapi, "_DEFAULT", {})
    monkeypatch.setattr(credentials, "_keyring_get", lambda *a: None)
    monkeypatch.chdir(tmp_path)                                         # không có .env nào ở đây
    monkeypatch.delenv("FHSC_API_KEY", raising=False)
    assert READ_REAL_KEY() is None
    monkeypatch.setenv("FHSC_API_KEY", OLD_KEY)
    assert READ_SENT_KEY() == READ_REAL_KEY() == _hash(OLD_KEY)
    monkeypatch.setenv("FHSC_API_KEY", KEY)
    assert (READ_SENT_KEY(), READ_REAL_KEY()) == (_hash(OLD_KEY), _hash(KEY))


# ── Nguồn báo hết hạn lúc làm mới lịch quyền ─────────────────────────────────

class _Refused(Exception):
    def __init__(self, source="fhsc", source_code="AUTH_KEY_EXPIRED"):
        self.context = {"source": source, "http_status": 401, "source_code": source_code}


def _source(monkeypatch, answer):
    """`answer(mã)` trả bảng hoặc ném lỗi, như nguồn thật."""
    monkeypatch.setattr(vnstock_auth, "get_vnstock", lambda t: types.SimpleNamespace(
        company=types.SimpleNamespace(events=lambda: answer(t))))


def _refuse(*a):
    def answer(t):
        raise _Refused(*a)
    return answer


def _from(source):
    def answer(t):
        df = pd.DataFrame()
        df.attrs["source"] = source
        return df
    return answer


@pytest.fixture()
def calendar(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "UPCOMING_EVENTS_PATH", tmp_path / "upcoming_events.parquet")


def test_a_refresh_refused_for_an_expired_key_marks_it_once(monkeypatch, calendar):
    reads, writes = [], _count_writes(monkeypatch)
    monkeypatch.setattr(sk, "fingerprint", lambda: reads.append(1) or "aaa")
    _source(monkeypatch, _refuse())
    ev.refresh_upcoming(tickers=["SSI", "FPT", "VCB"])
    assert _mine() == {"aaa": {"first_seen": "2026-12-26", "expired": "2026-12-26"}}
    assert len(reads) == 1 and [p.name for p in writes].count(sk.STATE_NAME) == 1


@pytest.mark.parametrize("sent,status", [(KEY, "error"), (OLD_KEY, "ok")])
def test_the_new_key_is_not_blamed_when_the_old_one_was_sent(monkeypatch, calendar, sent, status):
    """Dashboard mở từ trước lúc thay khoá vẫn gửi khoá cũ."""
    _fake_library(monkeypatch, lambda *a: _keys(KEY), sent)
    monkeypatch.setattr(sk, "fingerprint", READ_REAL_KEY)
    monkeypatch.setattr(sk, "sent_fingerprint", READ_SENT_KEY)
    _source(monkeypatch, _refuse())
    ev.refresh_upcoming(tickers=["SSI"])
    assert sk.expired_here() is (status == "error") and doc.check_source_keys()["status"] == status


def test_the_first_day_it_was_refused_stays(monkeypatch, calendar):
    _key(monkeypatch, "aaa")
    _source(monkeypatch, _refuse())
    ev.refresh_upcoming(tickers=["SSI"])
    _on(monkeypatch, date(2026, 12, 29))
    writes = _count_writes(monkeypatch)
    ev.refresh_upcoming(tickers=["SSI"])
    assert _mine()["aaa"]["expired"] == "2026-12-26"
    assert sk.STATE_NAME not in [p.name for p in writes]


@pytest.mark.parametrize("refusal", [("ssi", "AUTH_KEY_EXPIRED"), ("fhsc", "AUTH_KEY_INVALID"), ("fhsc", None)])
def test_other_refusals_say_nothing_about_the_key(monkeypatch, calendar, refusal):
    _key(monkeypatch, "aaa")
    _source(monkeypatch, _refuse(*refusal))
    ev.refresh_upcoming(tickers=["SSI"])
    assert not (sk._META / sk.STATE_NAME).exists()


def test_an_answer_from_fhsc_clears_a_wrong_mark(monkeypatch, calendar):
    _key(monkeypatch, "aaa")
    sk.fhsc_answered(expired=True)
    _on(monkeypatch, date(2026, 12, 27))
    writes = _count_writes(monkeypatch)
    _source(monkeypatch, _from("ssi"))
    ev.refresh_upcoming(tickers=["SSI", "FPT"])
    assert _mine()["aaa"]["expired"] == "2026-12-26"           # nguồn khác trả lời: chưa biết gì về FHSC
    _source(monkeypatch, _from("fhsc"))
    ev.refresh_upcoming(tickers=["SSI", "FPT"])
    assert _mine() == {"aaa": {"first_seen": "2026-12-26"}}
    assert [p.name for p in writes].count(sk.STATE_NAME) == 1


def test_an_answer_to_the_new_key_leaves_the_mark_on_the_old_one(monkeypatch):
    _key(monkeypatch, "cu")
    sk.fhsc_answered(expired=True)
    _on(monkeypatch, date(2026, 12, 27))
    _key(monkeypatch, "moi")
    sk.fhsc_answered(expired=False)
    assert _mine()["cu"]["expired"] == "2026-12-26" and not sk.expired_here()


def test_a_healthy_night_writes_nothing(monkeypatch, calendar):
    _key(monkeypatch, "aaa")
    sk.key_status()
    writes = _count_writes(monkeypatch)
    _source(monkeypatch, _from("fhsc"))
    ev.refresh_upcoming(tickers=["SSI", "FPT"])
    assert sk.STATE_NAME not in [p.name for p in writes]


def test_a_broken_book_never_breaks_the_refresh(monkeypatch, calendar, capsys):
    _key(monkeypatch, "aaa")
    tries = []

    def locked(*a):
        tries.append(1)
        raise PermissionError("Dropbox đang giữ file")
    monkeypatch.setattr(sk, "_write", locked)
    _source(monkeypatch, _refuse())
    assert ev.refresh_upcoming(tickers=["SSI", "FPT"]).empty and len(tries) == 1
    assert f"không ghi được {sk.STATE_NAME}" in capsys.readouterr().out


# ── Doctor và tin Telegram ───────────────────────────────────────────────────

def _check_on(monkeypatch, day):
    _on(monkeypatch, day)
    return doc.check_source_keys()


def test_doctor_counts_down_then_warns_then_reports_the_expiry(monkeypatch):
    assert doc.check_source_keys()["status"] == "off"                    # máy không có khoá
    _key(monkeypatch, "aaa")
    r = doc.check_source_keys()
    assert (r["key"], r["name"], r["status"], r["fix"]) == ("source_keys", "Khoá API FHSC", "ok", "")
    assert "25/01" in r["message"]
    assert _check_on(monkeypatch, date(2027, 1, 17))["status"] == "ok"   # còn 8 ngày
    r = _check_on(monkeypatch, date(2027, 1, 18))
    assert r["status"] == "warn" and "khoảng 7 ngày" in r["message"] and "sớm hơn vài ngày" in r["message"]
    r = _check_on(monkeypatch, date(2027, 1, 25))
    assert r["status"] == "warn" and "đã đủ 30 ngày" in r["message"]
    sk.fhsc_answered(expired=True)
    r = doc.check_source_keys()
    assert r["status"] == "error" and "25/01" in r["message"] and "Lịch quyền" in r["message"]
    _key(monkeypatch, "bbb")
    assert doc.check_source_keys()["status"] == "ok"


def test_the_check_runs_next_to_the_calendar_check():
    at = doc.OFFLINE_CHECKS.index(doc.check_events)
    assert doc.OFFLINE_CHECKS[at + 1] is doc.check_source_keys


@pytest.mark.parametrize("day,expired", [(date(2027, 1, 18), False), (date(2027, 1, 25), False), (DEC_26, True)])
def test_telegram_shows_the_whole_message_and_what_to_do(monkeypatch, day, expired):
    _key(monkeypatch, "aaa")
    sk.key_status()
    _on(monkeypatch, day)
    if expired:
        sk.fhsc_answered(expired=True)
    r = doc.check_source_keys()
    text = ops.doctor_text([r], [], datetime(2027, 1, 18, 20), first=False)
    assert r["message"] in text and "…" not in text
    assert text.count("DESKTOP: Tạo khoá mới") == 1
    steps = [text.index(s) for s in ("invest.fhsc.com.vn/tai-khoan", "vnstock keys set fhsc", "FHSC_API_KEY", "vnstock keys check fhsc")]
    assert steps == sorted(steps)


def test_the_expiry_is_told_even_after_the_early_warning(monkeypatch):
    _key(monkeypatch, "aaa")
    sk.key_status()
    warned = date(2027, 1, 18)
    new, _, book = ops.diff_doctor([_check_on(monkeypatch, warned)], {}, warned)
    assert len(new) == 1
    after = date(2027, 1, 20)
    _on(monkeypatch, after)
    assert ops.diff_doctor([doc.check_source_keys()], {"open": book}, after)[0] == []
    sk.fhsc_answered(expired=True)
    assert len(ops.diff_doctor([doc.check_source_keys()], {"open": book}, after)[0]) == 1


def test_a_locked_book_is_left_alone(monkeypatch):
    """Coi file bị khoá là rỗng rồi ghi lại là mất phần của máy kia."""
    _key(monkeypatch, "aaa")
    writes = _count_writes(monkeypatch)
    (sk._META / sk.STATE_NAME).mkdir(parents=True)                      # đọc ra OSError ở mọi hệ điều hành
    r = doc.check_source_keys()
    assert r["status"] == "off" and sk.STATE_NAME in r["message"] and writes == []
    sk.fhsc_answered(expired=True)
    assert writes == [] and sk.expired_here() is False


def test_a_half_written_book_is_started_again(monkeypatch):
    _key(monkeypatch, "aaa")
    sk._META.mkdir(parents=True)
    (sk._META / sk.STATE_NAME).write_text('{"PICHU": {"fh', encoding="utf-8")
    assert doc.check_source_keys()["status"] == "ok"
    assert _book() == {"PICHU": {"fhsc": {"aaa": {"first_seen": "2026-12-26"}}}}
