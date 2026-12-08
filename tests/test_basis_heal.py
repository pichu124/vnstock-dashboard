"""Tự chữa sổ cách ly lệch cơ sở trong pipeline đêm (`vnstock_basis_heal`, 08/12).

Vì sao: 07/12 sổ cách ly dồn 43 mã trong ~3,5 tuần mà không ai hay — FPT thiếu 8
phiên, brief đọc GTGD thấp. Nguồn DNSE điều chỉnh lùi sau MỖI sự kiện quyền nên
sổ sẽ lại đầy mỗi tháng. User chốt 08/12: pipeline tự chữa những mã công cụ
`rebase_ticker_history.py --whole-series` nhận chữa (nó tự từ chối ca không an
toàn và tự kiểm sau khi ghi), rồi báo Telegram một dòng. Mã không chữa được vẫn
nằm sổ như cũ. Nhiều mã cùng lúc (> ngưỡng) thì KHÔNG tự chữa: đó thường là
nguồn đổi cơ sở hàng loạt, phải soi tay trước (CLAUDE.md, `probe_price_basis`).
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pytest

import vnstock_basis_guard as bg
import vnstock_basis_heal as bh


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in list(__import__("os").environ):
        if k.startswith("VNSTOCK_BASIS_AUTOHEAL"):
            monkeypatch.delenv(k, raising=False)


def _quarantine(wh: Path, **ratios):
    for tk, r in ratios.items():
        bg.record_drift(wh, tk, {"ratio": r, "n": 20}, today=date(2026, 12, 7))


class _Fake:
    """`run_cmd` giả: ghi lệnh; lệnh rebase xoá khỏi sổ các mã trong `heals`."""

    def __init__(self, wh: Path, heals=(), rebase_rc=0, updater_rc=0, boom=False):
        self.wh, self.heals = wh, set(heals)
        self.rebase_rc, self.updater_rc, self.boom = rebase_rc, updater_rc, boom
        self.cmds: list[list[str]] = []

    def __call__(self, cmd):
        self.cmds.append(list(cmd))
        if self.boom:
            raise RuntimeError("tiến trình con chết")
        if any("rebase_ticker_history.py" in c for c in cmd):
            for tk in self.heals:
                bg.clear_drift(self.wh, tk)
            return self.rebase_rc
        return self.updater_rc


def _run(wh, fake, sent, **kw):
    return bh.run(wh, run_cmd=fake, python="py", send=sent.append,
                  now=datetime(2026, 12, 8, 19, 40), **kw)


# ── Quyết định ──────────────────────────────────────────────────────────────

def test_decide_covers_every_case():
    assert bh.decide({}, None, 30) == ("empty", [])
    assert bh.decide({}, "JSON hỏng", 30) == ("unreadable", [])
    many = {f"M{i:02d}": {} for i in range(31)}
    assert bh.decide(many, None, 30)[0] == "over_cap"
    assert bh.decide({"FPT": {}, "BID": {}}, None, 30) == ("heal", ["BID", "FPT"])


def test_cap_reads_env_and_falls_back_on_garbage(monkeypatch):
    assert bh.max_tickers() == bh.DEFAULT_MAX
    monkeypatch.setenv("VNSTOCK_BASIS_AUTOHEAL_MAX", "5")
    assert bh.max_tickers() == 5
    monkeypatch.setenv("VNSTOCK_BASIS_AUTOHEAL_MAX", "rác")
    assert bh.max_tickers() == bh.DEFAULT_MAX


# ── Đường chạy ─────────────────────────────────────────────────────────────

def test_heals_then_appends_only_what_was_healed_then_reports(tmp_path):
    _quarantine(tmp_path, FPT=1.0230, BID=1.1796, XYZ=1.31)
    fake, sent = _Fake(tmp_path, heals={"FPT", "BID"}, rebase_rc=1), []
    res = _run(tmp_path, fake, sent)

    rebase, updater = fake.cmds
    assert rebase[:2] == ["py", "scripts/rebase_ticker_history.py"]
    assert "--whole-series" in rebase and "--apply" in rebase
    assert [rebase[i + 1] for i, a in enumerate(rebase) if a == "--ticker"] == \
        ["BID", "FPT", "XYZ"]                   # đúng tập đã đo, không đọc lại sổ
    assert updater == ["py", "vnstock_updater.py", "--tickers", "BID", "FPT"]
    assert "--skip-if-done" not in updater      # không đụng marker pipeline

    assert res["healed"] == {"BID": 1.1796, "FPT": 1.023}
    assert res["left"] == ["XYZ"]
    assert len(sent) == 1
    assert "BID 1.1796×" in sent[0] and "FPT 1.0230×" in sent[0]
    assert "XYZ" in sent[0]                     # mã KHÔNG chữa được phải được gọi tên
    saved = json.loads((tmp_path / "_meta" / "basis_autoheal.json").read_text("utf-8"))
    assert saved["left"] == ["XYZ"] and saved["action"] == "heal"


def test_weekend_run_forces_the_appending_updater(tmp_path):
    _quarantine(tmp_path, FPT=1.023)
    fake = _Fake(tmp_path, heals={"FPT"})
    _run(tmp_path, fake, [], force=True)
    assert fake.cmds[1][-1] == "--force"


def test_empty_ledger_does_nothing_and_says_nothing(tmp_path):
    fake, sent = _Fake(tmp_path), []
    res = _run(tmp_path, fake, sent)
    assert res["action"] == "empty" and fake.cmds == [] and sent == []


def test_over_cap_touches_nothing_but_warns(tmp_path, monkeypatch):
    monkeypatch.setenv("VNSTOCK_BASIS_AUTOHEAL_MAX", "2")
    _quarantine(tmp_path, AAA=1.1, BBB=1.2, CCC=1.3)
    fake, sent = _Fake(tmp_path), []
    res = _run(tmp_path, fake, sent)
    assert res["action"] == "over_cap" and fake.cmds == []
    assert len(sent) == 1 and "3 mã" in sent[0] and "probe_price_basis" in sent[0]


def test_unreadable_ledger_touches_nothing(tmp_path):
    p = bg.pending_path(tmp_path)
    p.parent.mkdir(parents=True)
    p.write_text("{ hỏng", encoding="utf-8")
    fake, sent = _Fake(tmp_path), []
    res = _run(tmp_path, fake, sent)
    assert res["action"] == "unreadable" and fake.cmds == []


def test_kill_switch_skips_everything(tmp_path, monkeypatch):
    monkeypatch.setenv("VNSTOCK_BASIS_AUTOHEAL", "0")
    _quarantine(tmp_path, FPT=1.023)
    fake, sent = _Fake(tmp_path, heals={"FPT"}), []
    res = _run(tmp_path, fake, sent)
    assert res["action"] == "disabled" and fake.cmds == [] and sent == []
    assert "FPT" in bg.load_pending(tmp_path)


def test_nothing_healed_means_no_updater_call(tmp_path):
    _quarantine(tmp_path, XYZ=1.31)
    fake, sent = _Fake(tmp_path, heals=(), rebase_rc=1), []
    res = _run(tmp_path, fake, sent)
    assert len(fake.cmds) == 1 and res["healed"] == {}
    assert len(sent) == 1 and "XYZ" in sent[0]


def test_a_ticker_that_stays_refused_is_announced_once_not_nightly(tmp_path):
    """Mã công cụ từ chối sẽ bị thử lại MỖI đêm. Réo mỗi đêm = dạy người tắt tiếng."""
    _quarantine(tmp_path, XYZ=1.31)
    sent: list[str] = []
    _run(tmp_path, _Fake(tmp_path, rebase_rc=1), sent)
    _run(tmp_path, _Fake(tmp_path, rebase_rc=1), sent)
    assert len(sent) == 1
    _quarantine(tmp_path, ABC=1.05)             # mã MỚI bị từ chối ⇒ réo lại
    _run(tmp_path, _Fake(tmp_path, rebase_rc=1), sent)
    assert len(sent) == 2 and "ABC" in sent[1]


def test_appending_failure_is_reported_not_hidden(tmp_path):
    _quarantine(tmp_path, FPT=1.023)
    fake, sent = _Fake(tmp_path, heals={"FPT"}, updater_rc=2), []
    res = _run(tmp_path, fake, sent)
    assert res["updater_rc"] == 2
    assert "nối bar" in sent[0] and "rc=2" in sent[0]


def test_never_raises_into_the_pipeline(tmp_path):
    _quarantine(tmp_path, FPT=1.023)
    sent: list[str] = []
    res = _run(tmp_path, _Fake(tmp_path, boom=True), sent)
    assert res["action"] == "error" and "tiến trình con chết" in res["error"]


def test_a_broken_telegram_does_not_break_the_step(tmp_path):
    _quarantine(tmp_path, FPT=1.023)

    def _send(_text):
        raise RuntimeError("TELEGRAM_BOT_TOKEN chưa set")

    res = bh.run(tmp_path, run_cmd=_Fake(tmp_path, heals={"FPT"}), python="py",
                 send=_send, now=datetime(2026, 12, 8, 19, 40))
    assert res["healed"] == {"FPT": 1.023}



# ── Chống réo trùng: "đã báo" chỉ khi ĐÃ báo được (review 08/12) ───────────

def test_over_cap_tickers_are_not_counted_as_already_refused(tmp_path, monkeypatch):
    """Kịch bản A: đêm 1 sổ quá ngưỡng (chưa thử chữa mã nào); user nâng ngưỡng; đêm 2 có mã
    bị từ chối ⇒ PHẢI được gọi tên — chưa thử thì chưa phải 'đã từ chối'."""
    monkeypatch.setenv("VNSTOCK_BASIS_AUTOHEAL_MAX", "2")
    _quarantine(tmp_path, AAA=1.1, BBB=1.2, CCC=1.3)
    sent: list[str] = []
    _run(tmp_path, _Fake(tmp_path), sent)
    monkeypatch.setenv("VNSTOCK_BASIS_AUTOHEAL_MAX", "50")
    _run(tmp_path, _Fake(tmp_path, heals={"AAA"}, rebase_rc=1), sent)
    assert len(sent) == 2
    assert "KHÔNG tự chữa được" in sent[1] and "BBB" in sent[1] and "CCC" in sent[1]


def test_a_refusal_that_could_not_be_sent_is_announced_again(tmp_path):
    """Kịch bản B: Telegram hỏng đúng đêm mã bị từ chối lần đầu ⇒ đêm sau réo lại."""
    _quarantine(tmp_path, XYZ=1.31)

    def _down(_text):
        raise TimeoutError("Telegram timeout")

    bh.run(tmp_path, run_cmd=_Fake(tmp_path, rebase_rc=1), python="py", send=_down,
           now=datetime(2026, 12, 8, 19, 40))
    sent: list[str] = []
    _run(tmp_path, _Fake(tmp_path, rebase_rc=1), sent)
    assert len(sent) == 1 and "XYZ" in sent[0]
    _run(tmp_path, _Fake(tmp_path, rebase_rc=1), sent)
    assert len(sent) == 1                       # đã báo được rồi thì thôi


class _UpdaterBoom(_Fake):
    def __call__(self, cmd):
        if "vnstock_updater.py" in cmd:
            raise RuntimeError("updater chết")
        return super().__call__(cmd)


def test_a_crash_after_the_rebase_does_not_swallow_the_refusal(tmp_path):
    """Lỗi giữa chừng (lệnh nối bar ném) ⇒ không tin nào đi ⇒ mã bị từ chối chưa được báo."""
    _quarantine(tmp_path, FPT=1.023, XYZ=1.31)
    sent: list[str] = []
    res = _run(tmp_path, _UpdaterBoom(tmp_path, heals={"FPT"}, rebase_rc=1), sent)
    assert res["action"] == "error"
    _run(tmp_path, _Fake(tmp_path, rebase_rc=1), sent)
    assert any("XYZ" in t and "KHÔNG tự chữa được" in t for t in sent)


def test_over_cap_warning_is_sent_once_per_new_ticker_set(tmp_path, monkeypatch):
    """Sổ nằm quá ngưỡng nhiều đêm (07/12: 43 mã ~3,5 tuần) ⇒ réo một lần, mã MỚI thì réo lại."""
    monkeypatch.setenv("VNSTOCK_BASIS_AUTOHEAL_MAX", "2")
    _quarantine(tmp_path, AAA=1.1, BBB=1.2, CCC=1.3)
    sent: list[str] = []
    _run(tmp_path, _Fake(tmp_path), sent)
    _run(tmp_path, _Fake(tmp_path), sent)
    assert len(sent) == 1
    _quarantine(tmp_path, DDD=1.4)
    _run(tmp_path, _Fake(tmp_path), sent)
    assert len(sent) == 2 and "4 mã" in sent[1]



def test_a_second_over_cap_episode_with_familiar_tickers_is_announced(tmp_path, monkeypatch):
    """Review 08/12 (lượt 2): đợt quá ngưỡng 1 ghi {S,A,B}; chữa tay A,B; S bị từ chối nằm sổ
    nên sổ KHÔNG rỗng; vài tuần sau A,B quay lại (DNSE điều chỉnh lùi sau mỗi sự kiện quyền)
    ⇒ đợt 2 PHẢI có tin, không được coi là 'đã réo' từ đợt 1."""
    monkeypatch.setenv("VNSTOCK_BASIS_AUTOHEAL_MAX", "2")
    _quarantine(tmp_path, SSS=1.5, AAA=1.1, BBB=1.2)
    sent: list[str] = []
    _run(tmp_path, _Fake(tmp_path), sent)                       # đợt 1: quá ngưỡng
    bg.clear_drift(tmp_path, "AAA")
    bg.clear_drift(tmp_path, "BBB")                             # chữa tay
    _run(tmp_path, _Fake(tmp_path, rebase_rc=1), sent)          # SSS bị từ chối ⇒ réo
    assert len(sent) == 2 and "SSS" in sent[1]
    _quarantine(tmp_path, AAA=1.1, BBB=1.2)                     # đợt 2
    _run(tmp_path, _Fake(tmp_path), sent)
    assert len(sent) == 3 and "3 mã" in sent[2]


def test_a_refused_ticker_that_left_during_over_cap_is_announced_when_it_returns(tmp_path,
                                                                                 monkeypatch):
    monkeypatch.setenv("VNSTOCK_BASIS_AUTOHEAL_MAX", "2")
    _quarantine(tmp_path, RRR=1.3)
    sent: list[str] = []
    _run(tmp_path, _Fake(tmp_path, rebase_rc=1), sent)          # RRR bị từ chối ⇒ réo
    _quarantine(tmp_path, AAA=1.1, BBB=1.2, CCC=1.3)
    _run(tmp_path, _Fake(tmp_path), sent)                       # quá ngưỡng ⇒ réo
    bg.clear_drift(tmp_path, "RRR")                             # chữa tay RRR
    _run(tmp_path, _Fake(tmp_path), sent)                       # vẫn quá ngưỡng, không mã mới
    assert len(sent) == 2
    for t in ("AAA", "BBB", "CCC"):
        bg.clear_drift(tmp_path, t)
    _quarantine(tmp_path, RRR=1.4)                              # sự kiện quyền mới ⇒ RRR quay lại
    _run(tmp_path, _Fake(tmp_path, rebase_rc=1), sent)
    assert len(sent) == 3 and "RRR" in sent[2] and "KHÔNG tự chữa được" in sent[2]

class _Corrupts(_Fake):
    """Rebase chạy xong thì file sổ đọc không được (Dropbox đang giữ / ghi dở)."""

    def __call__(self, cmd):
        rc = super().__call__(cmd)
        if any("rebase_ticker_history.py" in c for c in cmd):
            bg.pending_path(self.wh).write_text("{ dở", encoding="utf-8")
        return rc


def test_unreadable_ledger_after_rebase_is_unknown_not_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(bh, "_SLEEP", lambda s: None)
    _quarantine(tmp_path, FPT=1.023, XYZ=1.31)
    sent: list[str] = []
    res = _run(tmp_path, _Corrupts(tmp_path, heals={"FPT"}), sent)
    assert "đọc lại sổ" in res["error"]
    assert not any("KHÔNG tự chữa được" in t for t in sent)   # không biết thì không kết tội
    assert res.get("announced", []) == []


def test_reread_retries_before_giving_up(tmp_path, monkeypatch):
    _quarantine(tmp_path, FPT=1.023, XYZ=1.31)
    good = {}

    def _sleep(_s):                             # lần đọc đầu hỏng; Dropbox nhả file ⇒ đọc lại được
        bg.pending_path(tmp_path).write_text(json.dumps(good), encoding="utf-8")

    monkeypatch.setattr(bh, "_SLEEP", _sleep)

    class _Snap(_Corrupts):
        def __call__(self, cmd):
            rc = _Fake.__call__(self, cmd)
            if any("rebase_ticker_history.py" in c for c in cmd):
                good.update(json.loads(bg.pending_path(self.wh).read_text("utf-8")))
                bg.pending_path(self.wh).write_text("{ dở", encoding="utf-8")
            return rc

    sent: list[str] = []
    res = _run(tmp_path, _Snap(tmp_path, heals={"FPT"}, rebase_rc=1), sent)
    assert res["healed"] == {"FPT": 1.023} and res["left"] == ["XYZ"] and "error" not in res

# ── Nối dây vào pipeline ───────────────────────────────────────────────────

def test_cmd_sync_runs_the_heal_after_the_updater(tmp_path, monkeypatch):
    import run as runpy
    order: list[str] = []
    monkeypatch.setattr(runpy, "_run", lambda cmd: order.append(cmd[1]) or 0)
    monkeypatch.setattr(runpy, "_print_sync_breakdown", lambda _sub: None)
    monkeypatch.setattr(bh, "run", lambda wh, **kw: order.append("basis-heal") or
                        {"action": "empty"})
    from types import SimpleNamespace
    rc = runpy.cmd_sync(SimpleNamespace(warehouse=str(tmp_path), no_fix_units=True,
                                        no_auto_heal=False))
    assert rc == 0
    assert order == ["vnstock_updater.py", "vnstock_rollup.py", "basis-heal"]


def test_no_auto_heal_flag_also_skips_the_basis_heal(tmp_path, monkeypatch):
    """`run.py sync --no-auto-heal` tắt MỌI bước tự chữa. Vết 08/12: test cũ của cmd_sync truyền cờ
    này với warehouse="data_warehouse" (TƯƠNG ĐỐI) — bước mới vẫn chạy và ghi
    `_meta/basis_autoheal.json` vào kho THẬT của máy chạy test (Dropbox), có thể gửi Telegram thật."""
    import run as runpy
    order: list[str] = []
    monkeypatch.setattr(runpy, "_run", lambda cmd: order.append(cmd[1]) or 0)
    monkeypatch.setattr(runpy, "_print_sync_breakdown", lambda _sub: None)
    monkeypatch.setattr(bh, "run", lambda wh, **kw: order.append("basis-heal") or
                        {"action": "empty"})
    from types import SimpleNamespace
    rc = runpy.cmd_sync(SimpleNamespace(warehouse=str(tmp_path), no_fix_units=True,
                                        no_auto_heal=True))
    assert rc == 0 and "basis-heal" not in order
