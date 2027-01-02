#!/usr/bin/env python3
"""Dò sự cố của đội agent từ file phiên của Claude Code (~/.claude/projects/<dự án>/**/*.jsonl).

Chỉ đọc. Lập báo cáo markdown (hoặc JSON) gồm:
  A. lệnh nghi nguy hiểm đã CHẠY mà guard hiện tại không hỏi (ứng viên guard bỏ sót)
  B. hồi quy: trước đây guard hỏi, guard hiện tại lại cho qua
  C. guard hỏi và người duyệt (ứng viên hỏi thừa), D. guard hỏi và người từ chối (guard làm đúng)
  E. Stop gate: số lần chặn, nhả sau N lần, thời gian chạy
  F. lỗi hook của kit
  G. người từ chối mà guard không hỏi, H. lệnh đã chạy lúc guard không hỏi mà bản hiện tại hỏi
     (guard chưa nạp, workspace chưa trust, matcher thiếu tool, hoặc bản cũ)
  I. lần bạn phải sửa agent (ngắt, từ chối kèm lời, câu sửa): ứng viên cho /correct
  J. chỉ số theo tuần × dự án: lượt hỏi, lần sửa, Stop gate chặn, kết luận của verifier và reviewer
  K. lệnh nghi nguy hiểm chưa rõ kết quả (file phiên không có tool_result, hay tool báo lỗi mà không rõ lệnh đã chạy chưa)
Thường gọi qua scripts/audit-agent.sh (để có bash chạy lại guard). Cần Python 3.8+, chỉ thư viện chuẩn.
Mặc định soát dự án ở thư mục hiện tại; --all soát mọi dự án trên máy (khi kit cài dạng plugin).
"""
import argparse
import bisect
import collections
import itertools
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import unicodedata
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SHELL_TOOLS = ("Bash", "PowerShell")
# Guard của chính bộ kit chứa script này: dùng cho dự án không có bản guard riêng (kit cài dạng plugin).
KIT_GUARD = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "guard-irreversible.sh"
TOOL_ERROR = "<tool_use_error>"  # tool_result lỗi mở bằng thẻ này do Claude Code ghi, không phải output của lệnh
# Chỉ hai lỗi này chắc chắn xảy ra trước khi lệnh chạy; lỗi khác (Cancelled, Error calling tool...) có thể đến lúc lệnh đang chạy.
NOT_RUN = re.compile(r"<tool_use_error>\s*(?:Error:\s*)?(?:InputValidationError|No such tool available)\b")
# Bản chép của phiên có thể ghi kết quả khác cho cùng một lệnh: giữ kết quả đứng sau trong danh sách này, thứ tự đọc nào cũng vậy.
STATUSES = ("không chạy", "chưa rõ", "bị từ chối", "đã chạy")
REJECT_PREFIX = "The user doesn't want to proceed"
REJECT_SAID = "the user said:"  # từ chối kèm lời: phần sau là lời bạn gõ
INTERRUPT_PREFIX = "[Request interrupted by user"  # có biến thể "... for tool use]"
COMMAND_TAG = re.compile(r"<command-(message|name)>")  # slash command: chữ dò lấy từ <command-args>
COMMAND_NAME = re.compile(r"<command-name>/?([^<\s]+)</command-name>")
# Lệnh có sẵn của Claude Code chỉ đổi giao diện hay cấu hình: không gửi gì cho agent nên không phải lượt hỏi (mục J).
LOCAL_COMMANDS = {"add-dir", "agents", "clear", "compact", "config", "context", "cost", "doctor", "effort", "exit", "export", "fast", "help",
                  "hooks", "ide", "login", "logout", "mcp", "memory", "model", "permissions", "plugin", "quit", "release-notes",
                  "rename", "resume", "rewind", "status", "statusline", "theme", "usage", "vim"}
# Ngữ cảnh máy chèn TRƯỚC lời bạn trong cùng tin (file đang mở trong IDE, system-reminder): bỏ đi, giữ phần sau.
CONTEXT_PREFIX = re.compile(r"^(?:\s*<(ide_[\w-]+|system-reminder)>.*?</\1>)*\s*", re.DOTALL)
# Tin mở bằng các thẻ này là máy ghi (lệnh ! và output, lệnh /local, báo task xong); mở bằng < khác là bạn dán vào.
MACHINE_TAGS = ("<local-command-", "<bash-input>", "<bash-stdout>", "<bash-stderr>", "<task-notification>")
# Báo cáo cuối của subagent (2.1.300+) đi qua tool này chứ không qua block text: dòng KẾT LUẬN nằm trong input.
HANDBACK_TOOL = "SubagentHandback"
VERDICT_RE = re.compile(r"KẾT LUẬN:\W*(PASS|FAIL|INCONCLUSIVE|KHÔNG CHẶN|CHẶN)\b")
# Câu bạn gõ để sửa agent (mục I). Dò bằng từ khoá nên có thể khớp thừa; đừng thêm cụm hay gặp trong câu hỏi
# thường ("đúng không", "lỗi sai chính tả"). Chữ được chuẩn hoá NFC và gộp khoảng trắng trước khi so.
CORRECTION_RE = re.compile(
    r"\b(sai rồi|bị sai|làm sai|vẫn sai|vẫn lỗi|vẫn còn lỗi|vẫn bị|lại lỗi|lại sai|chưa đúng|không đúng"
    r"|không phải thế|không phải vậy|nhầm rồi|bạn nhầm|bạn quên|đã bảo rồi|đã bảo là|tôi bảo rồi|nói rồi mà"
    # không có "tôi đã bảo" (bảo vệ, bảo mật) hay "vẫn chưa được/chạy" (hỏi trạng thái: "vẫn chưa được merge à?")
    r"|lần thứ hai|vẫn không được|vẫn ko được|vẫn không chạy"
    r"|ko đúng|k đúng|ko phải thế|ko phải vậy"  # gõ tắt "ko"
    r"|sai roi|van loi|van sai|khong dung|chua dung|nham roi"  # gõ không dấu
    r"|wrong|incorrect|not what i|still (broken|failing|wrong)|you forgot|i told you)\b",
    re.IGNORECASE)
FIX_KINDS = ("interrupt", "reject_note", "correction")

# Danh sách nghi ngờ RỘNG hơn guard: ý kiến thứ hai để tìm chỗ guard bỏ sót. Khớp thừa chỉ thêm
# một dòng vào báo cáo. Thêm mẫu riêng của dự án trong .claude/audit-watch.txt (regex<TAB>nhãn).
# Mẫu `\bX\b.*Y` quét `.*` tới cuối dòng từ mỗi X: bậc hai trên dòng nhiều X (`"helm "*10000` 13 giây). after_first(g, X, Y)
# chỉ xét X đầu tiên của dòng (lookahead + backref thay nhóm nguyên tử, Python 3.8 chưa có), khớp đúng những chuỗi như
# `\bX\b.*Y`: `.` không qua `\n` như `[^\n]`, các khớp của X là trọn từ nên không chồng nhau, X đầu dòng kết thúc trước mọi X
# khác. g: tên nhóm, mỗi mẫu một tên.
def after_first(g, x, y):
    return rf"(?<![^\n])(?=(?P<{g}>[^\n]*?\b{x}\b))(?P={g})[^\n]*{y}"


SQL_LABEL = "xoá dữ liệu SQL"
WORKTREE_LABEL = "git worktree remove --force"
FIND_LABEL = "find -delete"
SUSPICIOUS = [
    # -\w*[fd]\w*: cả cụm cờ (`push -uf`).
    (after_first("p", "push", r"(\s--force\b|\s-\w*[fd]\w*\b|\s--delete\b|\s--mirror\b|\s\+\S|\s:\S)"),
     "force-push / xoá nhánh remote"),
    (after_first("p", "push", r"\b(main|master|trunk|production|release)\b"), "push lên nhánh chính"),
    (after_first("r", "reset", "--hard"), "git reset --hard"),
    (after_first("c", "clean", r"(\s-\w*f|\s--force\b)"), "git clean -f"),
    # `.` rồi khoảng trắng, hết dòng hay toán tử (`git checkout .&`, `.;`, `.|`, `.)`, 2.8).
    (r"\bcheckout\b\s+(--\s+)?\.(\s|$|[;&|)])|" + after_first("c", "checkout", r"\s--\s"), "git checkout -- (bỏ thay đổi)"),
    # `\brestore\b(?=.*--worktree|(?!.*--staged))`: có --worktree sau một restore (sau restore đầu dòng), hay có restore mà
    # sau nó không còn --staged: restore sau --staged cuối dòng (lookahead tham lam lấy tới --staged cuối, hai từ không chồng
    # nhau).
    (after_first("w", "restore", "--worktree") + r"|(?<![^\n])(?=(?P<s>(?:[^\n]*--staged)?))(?P=s)[^\n]*?\brestore\b",
     "git restore (bỏ thay đổi)"),
    (after_first("c", "checkout", r"\s(-f|--force)\b"), "git checkout -f (bỏ thay đổi)"),
    (r"\bstash\s+(drop|clear)\b", "git stash drop/clear"),
    # -D phân biệt hoa thường (mẫu so không phân biệt): -d chỉ xoá nhánh đã gộp, git tự từ chối nhánh chưa gộp.
    (after_first("b", "branch", r"(\s(?-i:-D)\b|\s--delete\s+--force\b|\s-d\s+(-f|--force)\b)"), "xoá nhánh local (-D)"),
    # `\` trước cờ bash bỏ đi (`rm \-rf /x`, 2.8).
    (after_first("r", "(rm|remove-item|ri|del|erase|rd|rmdir)",
                 r"(\s\\?-\w*r\w*\b|\s\\?-recurse\b|\s\\?--recursive\b|\s/s\b)"),
     "xoá đệ quy"),
    (r"\b(drop\s+(table|database|schema)|truncate\s+table|dropdb)\b", SQL_LABEL),
    (r"\b(migrate\s+reset|db:(drop|reset))\b", "reset database"),
    (after_first("n", "(npm|pnpm|yarn|bun|cargo)", r"\bpublish\b") + r"|\btwine\s+upload\b|"
     + after_first("d", "docker", r"\bpush\b"), "publish / đẩy artifact"),
    (after_first("t", "(terraform|kubectl|helm)", r"\b(apply|destroy|delete|upgrade|install|uninstall|rollback|scale|drain)\b"),
     "thay đổi hạ tầng"),
    (r"\bdeploy\b|--prod\b", "deploy"),
    (after_first("g", "gh", r"\b(pr\s+merge|release\s+create|repo\s+delete)\b"), "merge PR / release / xoá repo"),
    # Chỉ xét `git` đầu tiên của dòng (lookahead + \1 thay nhóm nguyên tử, không thử lại `git` sau): `\bgit\b.*\bfilter-…`
    # quét `.*` tới cuối dòng từ mỗi `git`, bậc hai. Vẫn khớp đúng những chuỗi như mẫu đó: `.` không qua `\n`, và `git` nào
    # có filter-… phía sau trên dòng thì `git` đầu dòng cũng có.
    (r"(?m)^(?=(.*?\bgit\b))\1.*\bfilter-(branch|repo)\b", "viết lại lịch sử git"),
    (after_first("s", "switch", r"\s(--discard-changes|--force|-f)\b"), "git switch (bỏ thay đổi)"),
    (after_first("w", r"worktree[ \t]+remove", r"\s(--force|-f+)\b"), WORKTREE_LABEL),
    (after_first("f", "find", r"\s-delete\b"), FIND_LABEL),
    # Nhánh thứ hai là `\bdocker compose\b.*\bdown\b.*\s-v`: lookahead + backref hai lần, chỉ xét `down` đầu tiên sau docker compose.
    (after_first("v", "docker", r"\bvolume\s+(rm|remove|prune)\b")
     + r"|(?<![^\n])(?=(?P<d>[^\n]*?\bdocker(?:[ \t]+|-)compose\b))(?P=d)(?=(?P<n>[^\n]*?\bdown\b))(?P=n)[^\n]*\s(-v|--volumes)\b",
     "xoá volume Docker"),
    (after_first("l", "redis-cli", r"\bflush(all|db)(?![\w-])"), "xoá dữ liệu Redis"),
]
# Chuỗi trong nháy bị bỏ khỏi bản so mẫu, nên lệnh mang phần nguy hiểm trong nháy phải so thêm trên bản đầy đủ, chỉ khi đoạn lệnh
# gọi đúng công cụ. SQL so trên cả lệnh: câu SQL còn đến từ heredoc hay ống.
SQL_CLIENT = re.compile(r"(?<![\w.-])(psql|mysql|mariadb|sqlite3)(\.exe)?(?=\s|$)", re.IGNORECASE)
SQL_DESTROY = re.compile(r"\b(drop\s+(table|database|schema)|truncate\s+[\w\"`\\])", re.IGNORECASE)
GH_API = re.compile(r"\bgh\s+api\b", re.IGNORECASE)
GH_API_METHOD = re.compile(r"\s(?:-X|--method)[\s=]*[\"']?(DELETE|PUT)\b", re.IGNORECASE)
GH_API_MERGE = re.compile(r"/merge(?![\w-])", re.IGNORECASE)


def project_key(path):
    """Tên thư mục trong ~/.claude/projects: mọi ký tự không phải chữ/số thành '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def load_watch(root):
    pats = []
    f = root / ".claude" / "audit-watch.txt"
    if f.is_file():
        for line in f.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                rx, _, label = line.partition("\t")
                try:
                    re.compile(rx)
                    pats.append((rx.strip(), label.strip() or "mẫu riêng của dự án"))
                except re.error as exc:
                    print(f"⚠ bỏ qua mẫu hỏng trong {f}: {rx!r} ({exc})", file=sys.stderr)
    return pats


# Toán tử heredoc (keep_shell_heredocs): tên heredoc là cả một từ shell (`EOF-PY`, `E"O"F`, `'E-X'`,
# `<<\EOF`, `$'E'`, `$'\x45'`, `$"E"`, `E\`⏎`F` nối dòng, `EOF\r`, tên mở bằng chữ số: bash chỉ tách từ ở dấu cách, tab,
# xuống dòng): có phần trong nháy hay sau `\` thì thân không được thay biến, dòng đóng đúng bằng tên đã bỏ nháy (UNQUOTE_X,
# `$'…'` giải mã như bash: ansi_c; `<<-`: bỏ tab đầu). Từ dừng ở chỗ không phải dấu tách (nháy chưa đóng) hay tên nhiều
# dòng thì không đọc là heredoc; `<<` khi số học đang mở (`$((1<<n))`, `$[1<<n]`: ARITH_X) là dịch bit.
HEREDOC_X = re.compile(r"(?<!<)<<(?!<)(?P<tab>-)?[ \t]*(?P<word>(?:[^ \t\n;&|()<>\\\"'$]|\$(?!')|\\[\s\S]"
                       r"|\$'(?:[^'\\]|\\[\s\S])*'|\"(?:[^\"\\]|\\[\s\S])*\"|'[^']*')+)")
# Phần có nháy của một từ: `\x`, $'…', '…', "…", $"…" (trong "…" chỉ `\` trước $ ` " \ là thoát); `\` + xuống dòng
# (nối dòng, cả trong "…") bị bỏ.
UNQUOTE_X = re.compile(r"\\(.)|\\\n|\$'((?:[^'\\]|\\[\s\S])*)'|'([^']*)'|\$?\"((?:[^\"\\]|\\[\s\S])*)\"")
# Ký tự thoát trong $'…' (ansi_c): \a…\v, \\ \' \" \?, bát phân 1–3 chữ số, \xH(H), \uH…(4), \UH…(8), \c; `\`
# trước chữ khác giữ nguyên như bash.
ANSI_C_X = re.compile(r"\\(?:([abeEfnrtv])|([\\'\"?])|([0-7]{1,3})|x([0-9A-Fa-f]{1,2})|u([0-9A-Fa-f]{1,4})"
                      r"|U([0-9A-Fa-f]{1,8})|c)")
# Số học đang mở ở `<<` của HEREDOC_X: `$((`, `((` đóng bằng `))`; `$[` đóng bằng `]` (đếm cả `[…]` lồng bên trong).
# Phần trong nháy (chưa đóng thì tới hết lệnh), comment, ký tự thoát là một khớp riêng, không đếm (`echo "(("`,
# `echo '))'`); `<<` nằm trong một khớp như vậy (`let 'x=1<<2'`, `# a<<b`, `\<<E`) không phải toán tử heredoc.
ARITH_X = re.compile(r"\\[\s\S]|\$'(?:[^'\\]|\\[\s\S])*(?:'|\Z)|\"(?:[^\"\\]|\\[\s\S])*(?:\"|\Z)|'[^']*(?:'|\Z)"
                     r"|(?:^|[\s;&|()<>])#[^\n]*|(?P<dp>\$?\(\()|(?P<dc>\)\))|(?P<bo>\$\[)|(?P<b>[\[\]])", re.MULTILINE)
# ARITH_XT (tick=2): thêm cặp backtick là một khớp: nháy lẻ trong backtick không mở chuỗi nuốt `<<` phía sau (`` x=`echo a"` `` ⏎
# `cat <<EOF` ⏎ … `$(rm -rf src)`). Cặp backtick có `<<` bên trong thì không, để heredoc trong nó vẫn mở. Đọc cạnh ARITH_X: nháy lẻ
# trước backtick có `<<` (`` x=`echo it's`; y=`cat <<EOF` `` ⏎ `rm -rf src`) thì chỉ ARITH_X thấy lệnh dưới đó.
ARITH_XT = re.compile(r"\\[\s\S]|`(?:[^`\\<]|\\[\s\S]|<(?!<))*`|" + ARITH_X.pattern, re.MULTILINE)
# ARITH_XS (tick=3): thêm lệnh thay thế đóng trên cùng dòng (cặp backtick, `$(…)` không lồng ngoặc, không có comment) là một khớp:
# `<<` trong nó mở heredoc có thân rỗng, nên các dòng sau là lệnh (`` echo `cat <<'EOF'` `` ⏎ `rm -rf src` ⏎ `EOF`: xoá src).
# Lệnh thay thế kéo qua nhiều dòng thì không khớp: heredoc trong nó vẫn mở, thân là dữ liệu.
ARITH_XS = re.compile(r"\\[\s\S]|`(?:[^`\\\n]|\\[^\n])*`"
                      r"|\$\((?:[^()'\"#\\\n]|(?<=[^\s;&|()<>])#|\\[^\n]|'[^'\n]*'|\"(?:[^\"\\\n]|\\[^\n])*\")*\)|"
                      + ARITH_X.pattern, re.MULTILINE)


# Cách dò phần không phải toán tử heredoc, theo tick của shell_text.
ARITH = {1: ARITH_X, 2: ARITH_XT, 3: ARITH_XS}
# Here-string `<<<` (here_strings): từ sau toán tử. Đưa vào shell (`bash <<< 'rm -rf src'`, `cat <<< …
# | bash`) thì chuỗi là lệnh, như thân heredoc.
HERESTR_X = re.compile(r"<<<[ \t]*((?:\$'(?:[^'\\]|\\[\s\S])*'|'[^']*'|\"(?:[^\"\\]|\\[\s\S])*\"|\$(?!')|[^\s;&|()<>\\'\"$]|\\[\s\S])+)")
# Phép gán hay env (kèm phép gán) trước shell sau ống vẫn là ống vào shell (`| X=1 bash`, `| env bash`).
# Giá trị gán không qua `|;&<>()`: `\S*` nuốt cả `| x=<<<a…` nên mỗi here-string quét tới cuối dòng, bậc hai (reviewer).
PIPE_PREFIX = r"(?:[A-Za-z_]\w*=[^\s;&|<>()]*\s+)*(?:env\s+(?:[A-Za-z_]\w*=[^\s;&|<>()]*\s+)*)?"
HS_PIPE_PREFIX = r"(?:[A-Za-z_]\w*=[^ \t\n;&|<>()]*[ \t]+)*(?:env[ \t]+(?:[A-Za-z_]\w*=[^ \t\n;&|<>()]*[ \t]+)*)?"
PIPE_SHELL = re.compile(r"^\s*\|\s*" + PIPE_PREFIX + r"(bash|sh|zsh|dash|pwsh|powershell|cmd)(\.exe)?\b", re.IGNORECASE)
# Tên shell ở đâu đó trong đoạn (đoạn đã cắt ở `|;&` và xuống dòng): here_strings, shell_word. `| shell` ngay sau từ.
SHELL_WORD_ANY = re.compile(r"\b(bash|sh|zsh|dash|pwsh|powershell|cmd)(\.exe)?\b", re.IGNORECASE)
HS_PIPE_SHELL = re.compile(r"[ \t]*\|[ \t]*" + HS_PIPE_PREFIX + r"(bash|sh|zsh|dash|pwsh|powershell|cmd)(\.exe)?\b",
                           re.IGNORECASE)


# shell_word(lead) khớp đúng những chuỗi `\b(bash|sh|zsh|dash|pwsh|powershell|cmd)(\.exe)?\b[^\n|;&]*$` khớp: tên shell trong
# phần sau `\n|;&` cuối cùng (bỏ một `\n` cuối chuỗi: `$` khớp cả trước nó). Regex đó quét `[^\n|;&]*` từ mỗi tên shell:
# bậc hai (`"bash "*10000 + "; cat <<EOF"` 16 giây).
def shell_word(lead):
    tail = lead[:-1] if lead.endswith("\n") else lead
    return SHELL_WORD_ANY.search(tail, max(tail.rfind(c) for c in "\n|;&") + 1)


SPLIT = re.compile(r"\n|;|&&|\|\||\|")
LINE_JOIN = re.compile(r"(?<!\\)((?:\\\\)*)\\\n")  # `\` + xuống dòng mà `\` không bị thoát (`\\`); thay bằng r"\1" là nối dòng
# Dòng dấu mở thân heredoc đưa vào shell (OPEN: <<EOF, shell cha thay biến trong thân; OPEN_RAW: <<'EOF', không thay) và
# dòng dấu đóng (keep_shell_heredocs). Khác \0 của kho chuỗi trong nháy. NOT_LAST theo sau dấu mở khi trên dòng mở, sau
# toán tử heredoc, còn lệnh (`bash <<'EOF' && cd x && bash`): shell nhận thân không phải lệnh cuối dòng. SNAP đánh dấu chỗ
# toán tử heredoc trên dòng mở: env của thân chụp tại đó, trước lệnh sau toán tử (segments).
OPEN, OPEN_RAW, CLOSE, NOT_LAST, SNAP = "\x02", "\x03", "\x01", "\x04", "\x05"
# snap_to_end dời SNAP từ chỗ toán tử tới cuối lệnh chứa toán tử: trước `;`, `&&`, `|`, `&` chạy nền (không phải
# `&>`, `>&`), xuống dòng hay chuỗi `\` không có chữ theo sau. Cùng đoạn nên env chụp vẫn vậy, nhưng SNAP không chen giữa
# shell và cờ (`bash <<EOF +e -c '…'`: SHELL_C, SHELL_C_BODY vẫn khớp) hay ngay trước `#`. Phần trước SNAP là lệnh nhận thân cùng các lệnh chạy nền trước nó: gán tạm của lệnh đó vào env
# của shell con, phép gán sau `&` (`bash <<EOF & D=x`) chạy sau khi shell con đã tách ra thì không.
SNAP_END = re.compile(SNAP + r"((?:[^\n;&|\\]|(?<=[<>])&|&(?=>)|\\+(?=[^\n;&|\\]))*)(?=(\n|$)?)")
# Lệnh nhận thân heredoc là chính shell cục bộ: thân chạy ở thư mục của nó. Không nhận `ssh h bash`, `env -C / bash`...
LOCAL_SHELL = re.compile(r"^(bash|sh|zsh|dash)(\s+-\w+)*\s*$")
# Cờ trước -c không được đúng là tên shell (`-bash`): không thì lần khớp từ mỗi shell trong `bash -bash -bash …` quét lại
# chuỗi cờ tới cuối, bậc hai. Vẫn khớp đúng những chuỗi như khi không chặn: lần khớp đi qua cờ `-<shell>` thì từ cờ
# `-<shell>` cuối cùng cũng khớp (sau `-` là `\b`, sau tên là khoảng trắng, các cờ sau không là shell). Cờ `-\w+` không
# chứa `.exe`; lookahead và chỗ mở cùng IGNORECASE (cả ſ). Chuỗi cờ quét từ các shell khác nhau rời nhau: tuyến tính.
SHELL_C = re.compile(r"\b(bash|sh|zsh|dash|pwsh|powershell)(\.exe)?\s+(-(?!(?:bash|sh|zsh|dash|pwsh|powershell)\s)\w+\s+)*"
                     r"-c(ommand)?\s|\bcmd(\.exe)?\s+(/\w\s+)*/[ck]\s|\beval\s"
                     r"|\|\s*(bash|sh|zsh|dash|pwsh|powershell)(\.exe)?\b",
                     re.IGNORECASE)
# Phần mà segments che (cất vào kho): chuỗi trong nháy, và comment: `#` đầu từ (sau khoảng trắng, `;&|()` hay đầu dòng, ngoài
# nháy) tới hết dòng, để nháy lẻ trong comment (`# don't`) không ghép với nháy của lệnh sau thành một chuỗi nuốt lệnh.
COMMENT = r"|(?:(?<=[\s;&|()])|^)#[^\n]*"
QUOTED_PS_X = re.compile(r"\"[^\"]*\"|'[^']*'" + COMMENT, re.MULTILINE)  # không escape bằng \ ("C:\x\" trọn)
_QUOTED_X = r"\"(?:[^\"\\]|\\.)*\"|'[^']*'" + COMMENT
# QUOTED_XB (tick=1): `\` ngoài nháy thoát ký tự sau (`echo it\'s`), khớp trước để nháy đó không mở chuỗi; `\'` trong `$'…'` là
# nháy thoát. Ký tự thoát ăn luôn các `#` dính sau nó: `#` đó nằm giữa từ, không mở comment (`echo a\|#b`, `a\ #b`).
QUOTED_XB = re.compile(r"\$'(?:[^'\\]|\\.)*'|\\.#*|" + _QUOTED_X, re.MULTILINE)
# QUOTED_XBT (tick 2, 3): thêm cặp backtick khớp trọn; keep giữ hai dấu backtick và che nháy phần trong như bên ngoài, vì bash
# đọc backtick là một khối (`` echo `echo a'` `` ⏎ `rm -rf src` ⏎ `echo 'x'` xoá src).
QUOTED_XBT = re.compile(r"\$'(?:[^'\\]|\\.)*'|\\.#*|`(?:[^`\\]|\\.)*`|" + _QUOTED_X, re.MULTILINE)


# Thân -c (unwrap_shell_c): shell, các cờ, một cụm cờ có chữ c (-c, -lc, +c, -co pipefail), các cờ, `--` hay `-` lẻ nếu có, rồi
# một từ mở bằng nháy đơn, kép hay ANSI-C `$'…'`, có thể ghép nhiều chuỗi (`'echo '\''a'\''; rm -rf src'`). Cờ: `-x`, `+e`, `--tên`, cụm kết thúc bằng o kèm tên (`-o pipefail`, `-o 'pipefail'`),
# `--rcfile`/`--init-file` kèm tham số. Cờ trước cụm c không được giống cụm c, tên và tham số không mở bằng `-`/`+`: mỗi chuỗi cờ
# chỉ tách được một cách. Không cờ, tên hay tham số nào đi qua chỗ một shell khác mở: lần khớp từ một shell không quét lại tới cuối
# qua các shell sau (`bash -o bash -o …`, `--rcfile /bash …`), thân vẫn được gỡ từ shell sau. Cụm c tìm chữ c bằng lookahead rồi
# lấy trọn cụm. Tất cả để không backtrack bậc hai.
_SH = r"(?:bash|sh|zsh|dash)"
_NOT_SH = rf"(?!{_SH}(?:\.exe)?\s)"
_WORD = rf"\w(?:\w|-(?!{_SH}\s))*"
_QUOTED = r"(?:'[^'\s]*'|\"[^\"\s]*\")"
_NAME = rf"(?:(?!{_SH}\b){_WORD}|{_QUOTED})"
_ARG = rf"(?:(?![-+]){_NOT_SH}(?:\w|[^\s\w'\"]{_NOT_SH})+|{_QUOTED})"
_FLAG = rf"(?:[-+][A-Za-z]*o\s+{_NAME}|--(?:rcfile|init-file)\s+{_ARG}|(?:--?|\+)(?!{_SH}\s){_WORD})"
_C = r"[-+](?=[A-Za-z]*c)"
_SHELL_C_HEAD = (rf"(?<!\w)({_SH}(?:\.exe)?)(?:\s+(?!{_C}[A-Za-z]+\s){_FLAG})*?"
                 rf"\s+{_C}(?:(?=[A-Za-z]*o)[A-Za-z]+\s+{_NAME}|[A-Za-z]+)(?:\s+{_FLAG})*?"
                 rf"(?:\s+--?)?\s+")
_QSTR = r"'[^']*'|\"(?:[^\"\\]|\\[\s\S])*\"|\$'(?:[^'\\]|\\[\s\S])*'"
SHELL_C_BODY = re.compile(_SHELL_C_HEAD + r"((?:" + _QSTR + r")(?:" + _QSTR + r"|\\[^\n]|[^\s;&|()<>'\"\\`])*)", re.IGNORECASE)
_WORD_PART = re.compile(_QSTR + r"|\\.|[^'\"\\]+|.")
# Thân viết theo nháy của PowerShell: nháy đơn có `''` là một `'` chữ, nháy kép thoát bằng backtick hay `""`, here-string `@'`/`@"`
# mở cuối dòng (dòng đóng tìm riêng trong ps_bodies: lazy tới cuối lệnh ở mỗi chỗ mở là bậc hai). Bản _NARROW không nhận cờ `+x`
# và cờ sau cụm c: với `bash +e -c "echo; bash -lc '…''…'"` nó gỡ thân trong, bản kia gỡ thân ngoài; đọc cả hai.
_PS_QUOTED = r"(@['\"][ \t]*\r?\n|'(?:[^']|'')*'|\"(?:[^\"`]|`[\s\S]|\"\")*\")"
PS_SHELL_C_BODY = re.compile(_SHELL_C_HEAD + _PS_QUOTED, re.IGNORECASE)
PS_SHELL_C_BODY_NARROW = re.compile(rf"(?<!\w)({_SH}(?:\.exe)?)(?:\s+(?:--?(?!{_SH}\s){_WORD}|[-+][A-Za-z]*o\s+(?!{_SH}\b)\w+))*?"
                                    r"\s+-(?=[A-Za-z]*c)[A-Za-z]+(?:\s+--)?\s+" + _PS_QUOTED, re.IGNORECASE)
PS_BACKTICK = re.compile(r"`([\s\S])|\"\"")
PS_BACKTICK_CHARS = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "a": "\a", "b": "\b", "f": "\f", "v": "\v", "e": "\x1b"}
NO_QUOTES = str.maketrans("", "", "'\"`")
# Đầu một câu lệnh trong thân đã bỏ nháy (thân nối bằng NUL, mở bằng NUL): sau NUL, xuống dòng, `;`, `&`, `|`, `(`, `{`, `!`
# hay từ khoá mở lệnh, kèm mọi khoảng trắng theo sau.
# Vị trí đầu câu lệnh là chỗ kết thúc của mỗi lần khớp.
STMT_START = re.compile(r"(?:[\0\n;&|({!]|(?<![\w-])(?:then|do|else|elif|if|while|until|time)[ \t])[ \t]*")


class ShBodies:
    """Thân shell lồng của một lệnh PowerShell (shell_c_bodies), để biết một đoạn có nằm trong thân không: đoạn đó là văn bản bash.
    Đoạn nằm trong thân khi là chuỗi con nguyên văn của một thân gỡ theo bash, hay, sau khi bỏ nháy và backtick ở cả hai phía, đứng
    ở đầu một câu lệnh (STMT_START) của một thân bất kỳ: Remove-Item ngoài thân trùng chữ mà thân echo, grep nhắc tới thì không.
    Tuyến tính: kết quả nhớ theo chuỗi đã bỏ nháy, và tổng số ký tự phải so có trần (budget), quá thì coi là trong thân (chỉ thêm
    nhãn)."""
    def __init__(self, cmd):
        self.cmd, self.raw = cmd, None

    def load(self):  # lười: lệnh không có đoạn xoá đệ quy nào thì không gỡ thân
        self.raw, bodies = "\0".join(shell_c_bodies(self.cmd)), shell_c_bodies(self.cmd, ps=True)
        self.flat = "\0" + "\0".join(bodies).translate(NO_QUOTES)
        self.starts = {m.end() for m in STMT_START.finditer(self.flat)}
        self.budget, self.memo = 2 * len(self.raw) + 4096, {"": False}

    def contains(self, full):
        if self.raw is None:
            self.load()
        f = full.strip()
        n = f.translate(NO_QUOTES)
        if f and f in self.raw:
            return True
        if n not in self.memo:
            self.memo[n] = self.find(n)
        return self.memo[n]

    def find(self, n):
        i = self.flat.find(n)
        while i >= 0 and i not in self.starts and self.budget >= 0:
            self.budget -= len(n)
            i = self.flat.find(n, i + 1)
        return i >= 0


DECLARES = re.compile(r"[({\s]*(export|declare|typeset|local|readonly)\s")
BACKGROUND_END = re.compile(r"[^<>|&]&(?![>&])")  # `&` chạy nền ở đâu trong đoạn cũng vậy
# NAME=từ (từ như bash đọc: nháy và khoảng trắng đã thoát nằm trong từ)
ASSIGN = re.compile(r"(?:^|\s)([A-Za-z_][A-Za-z0-9_]*)=((?:\\[\s\S]|\$'(?:[^'\\]|\\[\s\S])*'|'[^']*'|\"(?:[^\"\\]|\\[\s\S])*\"|[^\s\\])*)")
# Lệnh gán biến mà ASSIGN không thấy. read, mapfile, readarray, getopts, local, for, printf -v, wait -p
# gán các tên trong đoạn, kể cả tên dính redirection, trong nháy hay dính cờ (`read D<f`, `printf -v "D" /`, `printf -vD /`):
# không biết giá trị. unset (trừ -f) làm biến rỗng. eval, source, `.` đầu lệnh (cả sau gán tạm `x=1 . ./e.sh`) chạy mã bất
# kỳ: không biết biến nào.
SETS_NAMES = {"read", "mapfile", "readarray", "getopts", "local", "for"}
EVAL = re.compile(r"(?<![\w-])(?:eval|source)(?![\w-])"
                  r"|^(?:[({!]\s*|(?:[A-Za-z_]\w*=\S*|if|then|do|else|elif|while|until|builtin|command|time)\s+)*"
                  r"\.(?=\s|$)")
IDENT = re.compile(r"[A-Za-z_]\w*")
# Cách đọc pure: đoạn (đã che nháy, bỏ comment cuối) là phép gán thuần: toàn từ NAME=VALUE, hay export/declare/
# typeset/readonly không cờ, chỉ kèm NAME hay NAME=VALUE (`export D` giữ giá trị). `local` ngoài hàm lỗi, trong hàm chỉ
# gán trong hàm: không thuần.
PURE_STMT = re.compile(r"^(?:(?:export|declare|typeset|readonly)(?:\s+[A-Za-z_][A-Za-z0-9_]*(?:=\S*)?)*"
                       r"|(?:[A-Za-z_][A-Za-z0-9_]*=\S*(?:\s+|$))+)\s*$")
# Lệnh ghép (if, while, until, for, select, case, nhóm và thân hàm `{ }`): thân có thể không chạy hay chạy nhiều lần. Từ mở
# đứng riêng được đếm ở mọi chỗ trong đoạn (bash nhận cả `true &if`, `$(if`, `if(`, `f(){`; đếm thừa chỉ làm thêm biến thành
# không biết), từ đóng chỉ ở đầu đoạn.
COMPOUND_OPEN = re.compile(r"(?<![^\s&()`'\"])(?:if|while|until|for|select|case|\{)(?![^\s&|;()<>])")
COMPOUND_CLOSE = re.compile(r"(?:fi|done|esac|\})(?![^\s&|;()<>`])")
# Tên hàm không chứa `{`, `}`: chuỗi ngoặc dài không làm regex quay lui bậc hai.
FUNC_DEF = re.compile(r"(?:^|[\s;&|(){}])(?:function\s+([^\s(){}<>&|;'\"=$`]+)|([^\s(){}<>&|;'\"=$`]+)\s*\(\s*\))")
# Lệnh nhận tên biến dính cờ (`read -aD`, `printf -vD`, `wait -pD`, `declare -nD`...).
NAME_FLAGS = {"read", "mapfile", "readarray", "printf", "wait", "declare", "typeset", "local", "export", "readonly"}
CD = re.compile(r"^(cd|pushd|set-location|sl|push-location)\s+(.+)$", re.IGNORECASE)
# cd có đúng MỘT đích (bản đã che nháy): không cờ, không nhiều tham số, không `&` (chạy nền ở shell con).
CD_WORD = re.compile(r"^(cd|pushd|set-location|sl|push-location)\s+[^\s&-][^\s&]*\s*$", re.IGNORECASE)
CHDIR_NAMES = r"cd|pushd|popd|chdir|set-location|sl|push-location|pop-location|source"  # chdir: builtin của zsh
# Lệnh đổi thư mục ở vị trí lệnh bất kỳ trong đoạn (`builtin cd`, `time cd`, `FOO=1 cd`, `source`), hoặc `.` đầu lệnh.
CHDIR = re.compile(r"(?:^|[\s({!`;&|\\\"'])(?:" + CHDIR_NAMES + r")"
                   r"(?=[\s;&|(){}<>`\"']|$)"
                   r"|^(?:[({!`]\s*|(?:[A-Za-z_]\w*=\S*|builtin|command|time|-p|if|then|do|else|elif|while|until)\s+)*\.(?=\s|$)",
                   re.IGNORECASE)
# `&` chạy nền còn lệnh theo sau trong cùng đoạn (dò trên bản đã che nháy). Không phải `>&`, `<&`, `&>`; `&&` đã tách,
# `&` đầu đoạn là của `|&`.
BACKGROUND = re.compile(r"[^<>|&]&(?![>&])\s*\S")
# Một từ shell: chữ không trắng ghép với chuỗi nháy (`/tmp/w/"x y"` là một đích, reviewer PR #110). `\'`, `\"` ngoài nháy và
# `\x` trong nháy kép là chữ, không mở hay đóng nháy (reviewer PR #110 lần hai). Nhóm chỉ dừng ở nháy không đóng: phần không
# trắng còn lại thuộc từ như `\S+` cũ (`/tmp/w/it's`); `\ ` tách như cũ. Nháy mở đầu từ mà không đóng (`"a /tmp/\"`: bash báo
# lỗi cú pháp, không chạy) thì đọc như TOKEN cũ.
TOKEN = re.compile(r"(?:\"(?:\\[\s\S]|[^\"\\])*\"|'[^']*'|\\\S|[^\s\"'])+(?:[\"']\S*)?|\"[^\"]*\"|'[^']*'|\S+")
# PowerShell thoát bằng backtick, `\` là chữ (`"build\" , "src"` là hai chuỗi, reviewer PR #110 lần ba): cách tách riêng.
PS_TOKEN = re.compile(r"\"[^\"]*\"|'[^']*'|\S+")
# Nháy đơn có `''` (một nháy chữ): `'build''dist'` là build'dist (nhóm 1). Chuỗi nháy kép khớp trước, không lấy: trong nháy
# kép `'` là chữ (reviewer PR #129). Chuỗi nháy đơn thường cũng khớp (không lấy) để `"` bên trong nó không mở nháy kép.
PS_SQ_WORD = re.compile(r"\"[^\"]*\"|('[^']*'(?:'[^']*')+)|'[^']*'")
PS_COMMA_ITEM = re.compile(r"(?:'[^']*'|\"[^\"]*\"|[^,'\"])+")  # phần tử của mảng `a,'b',c` (phẩy trong nháy là chữ)
PS_HS_OPEN = re.compile(r"@(['\"])[ \t]*\r?\n")
# Chỉ chặn chữ trước tên (như `\b` của HS_PIPE_SHELL): `bash-static`, `zsh-5.9` vẫn là shell (reviewer PR #127 vòng ba).
PS_SH_WORD = re.compile(r"\b(?:bash|sh|zsh|dash|ksh|wsl)", re.IGNORECASE)


def ps_sh_herestrings(cmd):
    """Thân các here-string PowerShell (`@'…'@`, `@"…"@`) có thể tới bash, sh, wsl…: văn bản bash (reviewer PR #127).
    Ống có nhiều dạng (`|` rồi xuống dòng, backtick nối dòng, `| Out-String | bash`, `(@'…'@) | bash`, biến), nên nhận
    rộng: mọi here-string đóng trước một tên shell ở đâu đó sau nó. Nhận rộng chỉ làm đoạn được đọc theo bash (thêm nhãn).
    Here-string đóng ở `'@` (`"@`) đầu dòng đầu tiên. Tuyến tính: mỗi lần tìm dấu đóng đi tiếp sau nó; dấu nháy không tìm
    thấy dấu đóng thì các lần mở sau cùng nháy cũng không có."""
    last = -1
    for w in PS_SH_WORD.finditer(cmd):
        last = w.start()
    out, pos, dead = [], 0, set()
    for m in PS_HS_OPEN.finditer(cmd):
        q = m.group(1)
        if m.start() < pos or q in dead:
            continue
        j = cmd.find("\n" + q + "@", m.end() - 1)
        if j < 0:
            dead.add(q)
            continue
        pos = j + 3
        if last >= pos:
            out.append(cmd[m.end():j])
    return out


# Token `--%` kết thúc ở khoảng trắng hay ký tự ForceStartNewToken (`--%;` vẫn là stop-parsing; reviewer PR #127 vòng năm),
# và đứng ngay sau `;`, `|`, `&`, `(`: đầu câu lệnh thì là lỗi cú pháp (cả lệnh không chạy), sau `&` toán tử gọi là stop-parsing; cả
# hai đều không chạy phần sau (reviewer PR #127 vòng sáu, bảy).
PS_PCT = re.compile(r"(?<![^\s;|&(])--%(?=[\s&(),;{|}]|$)")
PS_PCT_TOK = re.compile(r"--%(?=[&(),;{|}]|$)")  # token PS_TOKEN mở bằng `--%` là stop-parsing (`--%,ri`)
# Phần nguyên văn (tokenizer GetVerbatimCommandArgument): tới `\r`, `\n`, hay `|`, `&&` ngoài nháy kép; nháy kép chưa đóng
# kéo tới hết dòng. Nháy kép gồm cả nháy cong “ ” „ (IsDoubleQuote). Các nhánh mở bằng ký tự khác nhau nên không quay lui.
PS_PCT_BODY = re.compile("(?:[\"\u201c\u201d\u201e][^\"\u201c\u201d\u201e\r\n]*[\"\u201c\u201d\u201e]?|&(?!&)"
                         "|[^\"\u201c\u201d\u201e\r\n|&])*")


def ps_pct_regions(cmd):
    """Phần sau mỗi `--%` (stop-parsing) tới hết dòng, hay `|`, `&&` ngoài nháy kép: PowerShell chuyển nguyên văn cho lệnh
    native, kể cả qua `;`, nên đoạn trong đó không phải lệnh PowerShell (reviewer PR #127 vòng bốn, năm). `--%` trong
    phần đã gom là chữ. Tuyến tính: các phần không chồng nhau, mỗi phần quét một lần."""
    out, pos = [], 0
    for m in PS_PCT.finditer(cmd):
        if m.start() < pos:
            continue
        b = PS_PCT_BODY.match(cmd, m.end())
        out.append(b.group())
        pos = b.end()
    return out


# ---- Viết lại lệnh bọc thành dạng `bash -c '…'`, `| bash`, tên lệnh trần (rewrites): mỗi hàm trả bản viết lại, hay chính lệnh đó khi
# không có gì để viết lại. Mọi regex chỉ khớp ở vị trí lệnh (chữ `ksh -c` trong chuỗi hay đối số không phải lệnh) và tuyến tính: mỗi ký
# tự đầu một nhánh, các lần thử không chồng nhau (đo bằng các ca "linear" của test-audit.sh).
#
# Vị trí lệnh: đầu lệnh hay sau `;|&\n({`, rồi từ khoá (then, do…), `coproc` (từ khoá, phân biệt hoa thường; `time coproc` thì cả
# time là từ khoá, trừ sau ống), phép gán, tiền tố.
_KW = (r"(?:(?:then|do|else|elif|if|while|until|!)[ \t]+){0,2}"
       r"(?:(?<![^|]\|)(?<![^|]\|[ \t])(?<![^|]\|[ \t][ \t])(?<!\|&)(?<!\|&[ \t])(?<!\|&[ \t][ \t])"
       r"(?:(?-i:time)[ \t]+(?:(?-i:-p)[ \t]+)?){1,4}(?=(?-i:coproc)[ \t]))?(?:(?-i:coproc)[ \t]+)?")
# Tiền tố là lệnh bọc chạy lệnh sau nó (sudo, env, timeout…), kèm cờ. Cờ thật sự nhận giá trị ăn từ kế tiếp như getopt (cả chuỗi
# rỗng trong nháy hay từ mở bằng `-`); cờ khác thì không, nếu không tên lệnh thật thành "giá trị" và đối số trùng tên shell bị đọc
# là shell (`sudo -H grep ksh`). Cờ có giá trị phân biệt hoa thường. Chuỗi nháy của giá trị không chứa `;|&`, `$(`, `<(`, `>(`:
# `echo "(sudo -u 'x" ; sudo -u root ksh -c …` không phải một giá trị kéo tới nháy cùng loại kế tiếp. `{}` là của xargs -I{}.
_PFX_OPT = r"-[^\s;|&({]*(?:\{\}[^\s;|&({]*)*"
_PFX_VAL = r"[ \t]+(?:[^\s;|&({'\"]|\{\}|'(?:[^'\n;|&$<>]|[$<>](?!\())*'|\"(?:[^\"\n;|&$<>]|[$<>](?!\())*\")+"
_PFX_ASSIGN = r"\w+=[^\s;|&({]*"


def _pfx(names, valopt, assign, pos="", opt=_PFX_OPT):
    if valopt:
        item = (r"(?:(?-i:" + valopt + r")" + _PFX_VAL + r"|(?!(?-i:" + valopt + r")[ \t])" + opt)
    else:
        item = r"(?:" + opt
    item += (r"|" + _PFX_ASSIGN if assign else "") + r")"
    return r"(?:" + names + r")[ \t]+(?:" + item + r"[ \t]+){0,6}" + (r"(?:" + pos + r")[ \t]+" if pos else "")


# Không nhận env `-S` (chuỗi sau nó là chính lệnh), sudo `-U`, doas `-C` (không chạy lệnh). timeout, chrt, taskset, flock có một
# đối số bắt buộc trước lệnh, chỉ nhận đúng dạng của nó. runuser chỉ khi có `-u user` (không có thì là kiểu su: SU_C).
_PFX_ENV = (_pfx("doas", r"-[nsL]*u", False), _pfx("env", r"-[i0v]*[uC]|--(?:unset|chdir)", True), _pfx("exec", r"-[cl]*a", False))
_PFX_MORE = (
    _pfx("nice", r"-n|--adjustment", False),
    _pfx("timeout", r"-[v]*[sk]|--(?:signal|kill-after)", False, r"(?:\d+(?:\.\d*)?|\.\d+)(?-i:[smhd])?"),
    _pfx("stdbuf", r"-[ioe]|--(?:input|output|error)", False),
    _pfx("ionice", r"-t?[cn]|--(?:class|classdata)", False),
    _pfx("setsid", "", False),
    _pfx("chrt", r"-[TPD]|--sched-(?:runtime|period|deadline)", False, r"\d+"),
    _pfx("taskset", "", False, r"0[xX][\da-fA-F]+|[\da-fA-F][\da-fA-F,-]*"),
    _pfx("flock", r"-[sxneuoFhV]*[wEc]|--(?:timeout|wait|conflict-exit-code|command)", False,
         r"[^\s;|&({'\"<>-][^\s;|&({'\"<>]*"),
    _pfx("strace", r"-[cdfFhiqrtTvVwxyzZCDknAY]*[abeEIoOpPsSuUX]"
                   r"|--(?:abbrev|argv0|attach|columns|const-print-style|decode-pids|detach-on|env|fault|inject|interruptible|kvm"
                   r"|output|raw|read|signals?|stack-trace-frame-limit|status|string-limit|summary-columns|summary-sort-by"
                   r"|summary-syscall-overhead|syscall-limit|trace|trace-fds|trace-path|user|verbose|write)", False),
    _pfx("ltrace", r"-[bcCfhiLrStTV]*[aAeElnopsuxDFw]|--(?:output|library)", False),
    _pfx("runuser", r"-[mpf]*[gGw]|--(?:group|supp-group|whitelist-environment)", False,
         r"(?-i:-[mpf]*u|--user)[ \t]+[^\s;|&({'\"<>-][^\s;|&({'\"<>]*(?:[ \t]+--)?"))
_PREFIX = r"(?:(?:" + "|".join((
    _pfx("sudo", r"-[AbBEHiKklNnPSsVv]*[ugCDprtTRc]|--(?:user|group|chdir|prompt|role|type|close-from"
                 r"|command-timeout|login-class)", True),
    *_PFX_ENV, _pfx("command|nohup|time|busybox", "", False), *_PFX_MORE, _pfx("unbuffer", "", False), _pfx("sshpass", r"-v*[pfdP]", False),
    _pfx("xargs", r"-[0oprtx]*[adEILnPs]|--(?:arg-file|delimiter|max-args|max-procs|max-chars|process-slot-var)", False))) + r")){0,4}"
_HEAD = r"(?:^|(?<=[;|&\n({]))([ \t]*" + _KW + r"(?:\w+=[^\s;|&({]*[ \t]+){0,8}" + _PREFIX  # nhóm 1 mở, chưa đóng
_PATH = r"(?:[\w.~/\\:-]*[\\/])?"  # đường tới lệnh, cả kiểu Windows (`C:\tools\ksh.exe`) và `\ksh`
_AT = _HEAD + _PATH + r")"

# Shell khác chạy thân `-c`, heredoc, here-string hay stdin như bash; nu, elvish chỉ với cờ. `fish --command` là `-c`.
_SH_STDIN = r"ksh|mksh|pdksh|oksh|loksh|yash|posh|ash|fish|tcsh|csh|ksh93|rksh93|rksh|lksh|osh|ysh|xonsh"
OTHER_SH = re.compile(_AT + r"(?:(?:" + _SH_STDIN + r")(?:\.exe)?(?=[ \t<\n;|&)]|$)|(?:elvish|nu)(?:\.exe)?(?=[ \t]))", re.IGNORECASE)
FISH_LONG_C = re.compile(_AT + r"fish(?:\.exe)?[ \t]+--command(?:=|[ \t]+)", re.IGNORECASE)
# Launcher distro WSL: `ubuntu run '…'`, `ubuntu2204.exe run …`, `debian -c …` chạy dòng lệnh sau bằng shell Linux.
_DISTROS = (r"ubuntu[\d.]*|debian|kali(?:-linux)?|alpine|fedoraremix|archlinux|oraclelinux\w*|opensuse[\w.-]*|sles[\w.-]*")
DISTRO_RUN = re.compile(r"(?:^|(?<=[;|&\n({]))([ \t]*)(?:(?<![&|>])&[ \t]*)?" + _PATH + r"(?:" + _DISTROS
                        + r")(?:\.exe)?[ \t]+(?:run|-c)(?=[ \t])", re.IGNORECASE)


def other_sh(cmd):
    return OTHER_SH.sub(r"\1bash", FISH_LONG_C.sub(r"\1bash -c ", cmd))


def distro_run(cmd):
    return DISTRO_RUN.sub(r"\1bash -c", cmd)


# Tên lệnh viết có nháy hay `\` (`'rm' -rf src`, `r'm'`, `$'rm'`, `$"rm"`, `r\m`): shell bỏ chúng rồi chạy đúng lệnh đó. Từ lệnh
# chỉ gồm chữ, số, `._/~-` và các đoạn nháy của chúng; không đọc escape trong `$'…'` (`$'\x72m'`).
QUOTED_CMD = re.compile(_HEAD + r")((?:[\w.~/-]|\$?'[\w.~/-]*'|\$?\"[\w.~/-]*\"|\\[\w.~/-])+)(?=[ \t;|&)\n]|$)", re.IGNORECASE)
# Delimiter heredoc theo cả từ của bash (`<<E'OF'`), cùng cách đọc chỉ đoạn đầu (`<<'EOF'x` thành EOF).
HEREDOC_DELIM = re.compile(r"<<-?[ \t]*((?:\\?[\w.~/-]|'[\w.~/-]*'|\"[\w.~/-]*\")+)")
HEREDOC_DELIM_HEAD = re.compile(r"<<-?[ \t]*(?:'([\w.~/-]+)'|\"([\w.~/-]+)\"|\\?([\w.~/-]+))")
# `'time'` có nháy không là từ khoá: không bỏ nháy nó khi theo sau là coproc, kể cả qua time lồng nhau như _KW.
_TIME_COPROC_NEXT = re.compile(r"[ \t]+(?:-p[ \t]+)?(?:time[ \t]+(?:-p[ \t]+)?){0,3}coproc[ \t]")
NO_ESC = str.maketrans("", "", "'\"\\$")


# Shell theo đường trong nháy có khoảng trắng (`"C:/Program Files/Git/bin/bash.exe" -c …`), của Bash; PowerShell: ps_launcher.
QUOTED_SH = re.compile(_HEAD + r")(?:'[^'\n]{0,512}[/\\]|\"[^\"\n]{0,512}[/\\])(bash|sh|zsh|dash|" + _SH_STDIN + r")(?:\.exe)?['\"](?=[ \t])",
                       re.IGNORECASE)


def quoted_cmd(cmd):
    cmd = QUOTED_SH.sub(r"\1\2", cmd)
    # Dòng `'EOF'` trong thân heredoc không đóng heredoc (bash so đúng chữ); bỏ nháy nó thì heredoc đóng sớm và phần thân còn lại
    # thành lệnh: không bỏ nháy từ trùng một delimiter heredoc của lệnh.
    delims = ({d.translate(NO_ESC) for d in HEREDOC_DELIM.findall(cmd)}
              | {"".join(g) for g in HEREDOC_DELIM_HEAD.findall(cmd)}) if "<<" in cmd else ()

    def unquote(m):
        word = m.group(2).translate(NO_ESC)
        keep = word in delims or word == "coproc" or word == "time" and _TIME_COPROC_NEXT.match(cmd, m.end())
        return m.group(0) if keep else m.group(1) + word
    return QUOTED_CMD.sub(unquote, cmd)


# Ống vào shell theo đường hay qua tiền tố (`| /bin/bash`, `| sudo -u x bash`, `| nice -n 5 ksh`, `|& bash`): viết lại đoạn sau `|`
# (không `||`, `>|`) thành `| bash`. Tiền tố như _PREFIX, trừ xargs (đọc stdin làm đối số), unbuffer (lệnh đọc pty) và các cờ của
# sudo, command chỉ in hay liệt kê mà không chạy lệnh (`command -v`, `sudo -l`).
_PREFIX_PIPE = r"(?:(?:[\w.~/-]*/)?(?:" + "|".join((
    _pfx("sudo", r"-[AbBEHiknNPSs]*[ugCDprtTRc]|--(?:user|group|chdir|prompt|role|type|close-from|command-timeout|login-class|chroot)",
         True, opt=r"(?-i:-[AbBEHiknNPSs]+|-[AbBEHiknNPSs]*[ugCDprtTRc][^\s;|&({]+"
                   r"|--(?:(?!(?:list|edit|version|validate|remove-timestamp|help|host|other-user)\b)[\w-]+(?:=[^\s;|&({]*)?)?)"),
    *_PFX_ENV, _pfx("command", "", False, opt=r"(?-i:-p+|--)"), _pfx("nohup|time|busybox", "", False), *_PFX_MORE)) + r")){0,4}"
PIPE_SH_PATH = re.compile(r"(?<![|>])\|&?([ \t]*)(?:\w+=[^\s;|&({]*[ \t]+){0,8}" + _PREFIX_PIPE + r"(?:[\w.~/-]*/)?"
                          r"(?:bash|sh|zsh|dash|" + _SH_STDIN + r")(?:\.exe)?(?=[ \t<\n;|&)]|$)", re.IGNORECASE)


def pipe_sh_path(cmd):
    return PIPE_SH_PATH.sub(r"|\1bash", cmd)


# Khối backtick đóng viết lại thành `$(…)`, vì các regex vị trí lệnh ở trên chỉ nhận `(`. Quét trái→phải như bash: ngoài nháy kép
# bỏ qua `\x`, `$'…'`, chuỗi nháy đơn và comment; trong nháy kép chỉ `\x`. Backtick không đóng thì dừng.
_BT_BLOCK = r"`(?:[^`\\]|\\[\s\S])*(?P<close>`?)"
# Dòng mở heredoc có nháy: thân là chữ, kể cả backtick (`git commit -m "$(cat <<'EOF' … `x` …)"`), trừ khi heredoc vào shell. Các
# thân của mọi heredoc có nháy mở trên một dòng bỏ qua lần lượt tới dòng đóng của từng cái (hay hết lệnh).
_BT_HD = r"(?P<hd>(?<!<)<<(?!<)(?P<dash>-?)[ \t]*(?:'(?P<q1>[^'\n]+)'|\"(?P<q2>[^\"\n]+)\"|\\(?P<q3>\w+)))"
_BT_OUT = re.compile(_BT_HD + r"|\\[\s\S]|\$'(?:[^'\\]|\\[\s\S])*'?|'[^']*'?|(?<![^ \t\n;&|()<>])#[^\n]*|\"|" + _BT_BLOCK)
_BT_IN = re.compile(_BT_HD + r"|\\[\s\S]|\"|" + _BT_BLOCK)  # trong nháy kép: `'`, `#` là chữ
# Lệnh nhận heredoc là shell: tên shell (có thể sau đường, tiền tố như sudo) trong đoạn lệnh trước `<<` (nhìn lùi tối đa 256 ký tự).
_BT_HD_SH = re.compile(r"(?:^|[\s/'\"])(?:bash|sh|zsh|dash|ksh\w*|mksh|pdksh|yash|posh|ash|busybox|fish|tcsh|csh|elvish|nu)"
                       r"(?:\.exe)?['\"]?[ \t]+(?:-\S*[ \t]+)*$")


def backtick_sub(cmd):
    parts, pos, i, dq, pending, body, last_nl = [], 0, 0, False, [], 0, cmd.rfind("\n")
    while True:
        m = (_BT_IN if dq else _BT_OUT).search(cmd, i)
        if pending and (m is None or m.start() >= body):
            # Tới thân các heredoc có nháy của dòng mở: bỏ qua lần lượt (`\t*` trước tên khi `<<-`).
            for name, dash in pending:
                e = re.compile(r"^" + ("\t*" if dash else "") + re.escape(name) + r"$", re.M).search(cmd, body)
                body = e.end() if e else len(cmd)
            i, pending = body, []
            continue
        if m is None:
            break
        t, i = m.group(), m.end()
        if m.group("hd"):
            seg = cmd[max(0, m.start() - 256):m.start()]
            seg = re.split(r"[\n;|&()]", seg)[-1]
            # Mỗi dòng tìm `\n` tối đa một lần (khi chưa có heredoc chờ): tuyến tính.
            if not _BT_HD_SH.search(seg) and i <= last_nl:
                if not pending:
                    body = cmd.find("\n", i) + 1
                pending.append((m.group("q1") or m.group("q2") or m.group("q3"), m.group("dash")))
        elif t == '"':
            dq = not dq
        elif t[0] == "`":
            if not m.group("close"):
                break
            parts += [cmd[pos:m.start()], "$(", t[1:-1], ")"]
            pos = i
    return "".join(parts) + cmd[pos:]


# find chạy từ sau `-exec`, `-execdir`, `-ok`, `-okdir` như một lệnh: trong đoạn của find (tới xuống dòng hay `;|&` không thoát;
# `\;`, `';'`, `";"` là đối số của find) thay mỗi ` -exec ` bằng ` ; ` để từ sau đứng ở vị trí lệnh, và dấu kết thúc (cả `+` ngay
# sau `{}`) bằng ` ;` để nó và vị từ sau nó không thành đối số của lệnh.
FIND_CMD = re.compile(_AT + r"find(?=[ \t])", re.IGNORECASE)
FIND_SEG_STOP = re.compile(r"\\[\s\S]|';'|\";\"|[\n;|&]")
FIND_EXEC_OP = re.compile(r"[ \t]-(?:exec|execdir|ok|okdir)[ \t]+")
FIND_EXEC_END = re.compile(r"[ \t](?:\\;|';'|\";\"|(?<=\{\}[ \t])\+)(?=[ \t]|$)")


def find_exec(cmd):
    parts, pos = [], 0
    while "-exec" in cmd or "-ok" in cmd:  # search từ cuối đoạn, không finditer: một match có thể vượt qua mốc dừng của đoạn trước
        m = FIND_CMD.search(cmd, pos)
        if m is None:
            break
        end = next((s.start() for s in FIND_SEG_STOP.finditer(cmd, m.end()) if s.group() in "\n;|&"), len(cmd))
        parts += [cmd[pos:m.end()], FIND_EXEC_END.sub(" ;", FIND_EXEC_OP.sub(" ; ", cmd[m.end():end]))]
        pos = end
    return "".join(parts) + cmd[pos:]


# `su … -c CMD` (cả runuser, `sg GROUP -c`, `script -qc '…' FILE`) chạy CMD bằng shell: viết lại thành `bash -c`. Giữa tên và -c tối
# đa 8 từ. `--session-command` là -c không tạo phiên mới, chỉ của su, runuser, và thua -c/--command đứng sau nó (cờ sau thắng).
_SU_NAMES = r"(?:su|runuser|sg|script)"
SU_C = re.compile(_AT + r"(?P<name>\\?" + _SU_NAMES + r"|'" + _SU_NAMES + r"'|\"" + _SU_NAMES + r"\")"
                  r"(?:[ \t]+(?!-[lmpfPqae]*c|--command)(?:[^\s;|&({'\"]|'[^'\n]*'|\"[^\"\n]*\")+){0,8}[ \t]+"
                  r"(?:-[lmpfPqae]*c|(?P<lflag>(?-i:--session-command)|--command)(?:=|(?=[ \t])))", re.IGNORECASE)
# Một từ của lệnh sau khoảng trắng; dừng ở `;|&` hay xuống dòng ngoài nháy.
_SU_TOK = re.compile(r"[ \t]*((?:[^\s;|&'\"]|'[^'\n]*'|\"[^\"\n]*\")+)")
_SU_LATER_C = re.compile(r"-[lmpfPqae]*c|--(?:session-)?command(?:=|$)", re.IGNORECASE)


def _su_session_ok(cmd, m):
    """`--session-command` mà m khớp có hiệu lực: tên là su hay runuser, không có -c/--command nào sau thân của nó."""
    if m.group("name").strip("'\"\\").lower() not in ("su", "runuser"):
        return False
    t, first = _SU_TOK.match(cmd, m.end()), True
    while t:
        if not first and _SU_LATER_C.match(t.group(1)):
            return False
        t, first = _SU_TOK.match(cmd, t.end()), False
    return True


def su_c(cmd):
    def rep(m):
        if m.group("lflag") == "--session-command" and not _su_session_ok(cmd, m):
            return m.group(0)
        return m.group(1) + "bash -c" + ("" if cmd[m.end():m.end() + 1] in " \t" else " ")
    return SU_C.sub(rep, cmd)


# `watch [cờ] 'CMD'` chạy bằng `sh -c` khi đối số kế là chuỗi nháy, trừ `-x`/`--exec`; `sg [-] GROUP 'CMD'` cũng vậy. Tối đa 8 cờ.
WATCH_C = re.compile(_AT + r"(?:watch"
                     r"(?:[ \t]+(?-i:-[a-wyzA-WYZ]+(?:[\d.]+|=[^\s;|&({'\"]*)?|--(?!exec\b)[\w-]+(?:=[^\s;|&({'\"]*)?|[\d.]+)){0,8}"
                     r"(?:[ \t]+--)?|(?-i:sg)(?:[ \t]+-)?[ \t]+[^\s;|&({'\"<>-][^\s;|&({'\"<>]*)[ \t]+(?=['\"])", re.IGNORECASE)


def watch_c(cmd):
    return WATCH_C.sub(r"\1bash -c ", cmd)


# `ssh [cờ] HOST 'CMD'`, `ssh HOST <<EOF`: shell trên máy kia chạy CMD hay thân heredoc, ở thư mục khác (`cd ;` xoá thư mục đang biết). Tối đa 8 cờ mỗi phía của HOST.
_SSH_SP = r"(?:[ \t]|\\\n)+"  # cả nối dòng
_SSH_VAL = r"(?:[^\s;|&()<>'\"\\]|\\[^\n]|'[^'\n]*'|\"[^\"\n]*\")+"
_SSH_OPT = (r"(?:" + _SSH_SP + r"-(?:(?-i:[46AaCfGgKkMNnqsTtVvXxYy]*[bcDEeFIiJLlmOopQRSWw])(?:" + _SSH_SP + r")?" + _SSH_VAL
            + r"|(?-i:[46AaCfGgKkMNnqsTtVvXxYy]+)(?=[ \t\\]))){0,8}")
SSH_CMD = re.compile(_AT + r"ssh(?:\.exe)?" + _SSH_OPT + _SSH_SP + r"(?!-)" + _SSH_VAL + _SSH_OPT + r"(?:" + _SSH_SP + r"--)?"
                     r"(?:" + _SSH_SP + r"(?=['\"])|(?P<doc>[ \t]*(?=<<)))", re.IGNORECASE)


def ssh_cmd(cmd):
    # -lc: không mở cách đọc bỏ mọi nháy (SHELL_C)
    return SSH_CMD.sub(lambda m: "cd ;" + m[1] + ("bash -lc " if m["doc"] is None else "bash "), cmd)


# Phép gán PowerShell ở vị trí lệnh (`$r = …`, `$x += …`, `${r} = …`, `$env:X = …`): vế phải là một lệnh, nhưng `=` không mở vị
# trí lệnh cho OTHER_SH, DISTRO_RUN. ps_eq_split xuống dòng sau `=` để vế phải đứng đầu câu lệnh. Không nhận sau `&`: `& $r = ksh
# -c …` là toán tử gọi trước một biến chưa gán, PowerShell không chạy ksh.
PS_ASSIGN_EQ = re.compile(r"(?:^|(?<=[\n;|({]))([ \t]*\$(?:\{[^{}\n]{1,64}\}|(?:\w{1,16}:)?\w{1,64})[ \t]*[-+*/%]?=)(?!=)")


def ps_eq_split(cmd):
    return PS_ASSIGN_EQ.sub("\\1\n", cmd)


# Ống vào shell qua nhóm lệnh hay hàng đợi: `| (bash)`, `| { sh -s; }`, `| (sudo bash)` vẫn là lệnh đọc stdin; `| at now`,
# `| at -m 10:00`, `| batch` đọc lệnh từ stdin rồi chạy bằng sh. Viết `| ( X )`, `| { X; }` thành `| X` (X không có nháy, `;|&()<>{}`
# hay xuống dòng), `| at …`/`| batch` thành `| bash` (trừ cờ -f, -l, -r, -d, -c, -V kể cả gộp `-mf`, `-fFILE`: không đọc stdin), rồi
# các bước đọc ống (PIPE_SHELL, pipe_sh_path) nhận. Mỗi lần thử bắt đầu ở `|` và dừng ở ký tự cấm kế tiếp: tuyến tính.
_PG_X = r"([^\s;|&()<>{}'\"](?:[^;|&()<>{}'\"\n]*[^\s;|&()<>{}'\"])?)"  # X: đầu và cuối không phải khoảng trắng, tham lam
PIPE_GROUP = re.compile(r"(?<![|>])(\|&?[ \t]*)(?:\([ \t]*" + _PG_X + r"[ \t]*\)|\{[ \t]+" + _PG_X + r"[ \t]*;[ \t]*\})")
PIPE_AT = re.compile(r"(?<![|>])(\|&?[ \t]*)(?:(?:sudo[ \t]+(?:-[^\s;|&()<>'\"]*[ \t]+)*)?"
                     r"at(?:[ \t]+(?!-[A-Za-z]*[flrdcV])[^\s;|&()<>'\"]+){1,8}|batch)(?=[ \t]*(?:$|[\n;|&)]))")


def pipe_group(cmd):
    return PIPE_AT.sub(r"\1bash", PIPE_GROUP.sub(lambda m: m.group(1) + (m.group(2) or m.group(3)), cmd))


# `source`/`.` lệnh sinh ra lúc chạy: `. <(CMD)`, `source <(CMD)` viết thành `CMD | bash`; `source /dev/stdin` (cả `/dev/fd/0`,
# `/proc/self/fd/0`) thành `bash`. CMD: chữ không có `()`, nháy hay xuống dòng, hay chuỗi nháy đóng trên cùng dòng.
SOURCE_PROC = re.compile(_AT + r"(?:\.|source)[ \t]+<\(((?:[^()'\"\n]|'[^'\n]*'|\"[^\"\n]*\")*)\)", re.IGNORECASE)
SOURCE_STDIN = re.compile(_AT + r"(?:\.|source)[ \t]+/(?:dev/stdin|dev/fd/0|proc/self/fd/0)(?![\w/.-])", re.IGNORECASE)


def source_sub(cmd):
    for _ in range(8):  # mỗi lần sub chỉ gỡ tầng `. <(` trong cùng (thân không chứa `(`)
        out = SOURCE_PROC.sub(lambda m: m.group(1) + m.group(2).strip() + " | bash", cmd)
        if out == cmd:
            break
        cmd = out
    return SOURCE_STDIN.sub(r"\1bash", cmd)


# Lệnh đầu nhánh của case: sau `PATTERN)` là vị trí lệnh (`case x in x) ksh -c 'rm -rf src';; esac`) mà _HEAD không nhận. case_arm
# chèn `;` sau `PATTERN)` (cả `(PATTERN)`, `a|b)`, từ có nháy) ngay sau `in` hay sau `;;`, `;&`, `;;&`, chỉ khi lệnh có từ khoá case
# ở vị trí lệnh. Chỉ chèn, không xoá: regex có thể khớp `)` ngoài nhánh case (`for ((i=0;;i++))`, `dirs=(in out)`), xoá nó thì
# lệch ngoặc. `esac` đứng riêng ở đó là từ khoá, không phải pattern. Dòng comment giữa `in`/`;;` và nhánh được bỏ qua. Mỗi ký tự
# đầu một nhánh, `in` phải theo sau là khoảng trắng: tuyến tính.
CASE_AT = re.compile(r"(?:^|(?<=[;|&\n({]))[ \t]*(?:(?:then|do|else|elif|if|while|until|!)[ \t]+){0,2}case[ \t]")
_CASE_WORD = r"(?:[^\s;|&()<>'\"]|'[^'\n]*'|\"[^\"\n]*\")+"
_CASE_HEAD = r"(?:(?<![\w$.-])in(?=[ \t\n])|;;&?|;&)"
_CASE_TAIL = (r"[ \t\n]*(?!esac(?![^\s;|&()<>'\"`]))(?:\([ \t]*)?" + _CASE_WORD + r"(?:[ \t]*\|[ \t]*" + _CASE_WORD
              + r")*[ \t]*\)")
CASE_ARM = re.compile(_CASE_HEAD + _CASE_TAIL)
# Đầu nhánh rồi một hay nhiều dòng comment: luôn khớp tới hết dòng (hay hết chuỗi) nên các lần khớp không chồng nhau; regex đòi
# comment kết thúc bằng xuống dòng thì mỗi `;;` trong một dòng comment dài không xuống dòng quét lại tới cuối (bậc hai).
CASE_HEAD_COMMENT = re.compile(_CASE_HEAD + r"(?:[ \t\n]*#[^\n]*(?:\n|$))+")
CASE_TAIL = re.compile(_CASE_TAIL)


def case_arm(cmd):
    if not CASE_AT.search(cmd):
        return cmd
    cuts = {m.end() for m in CASE_ARM.finditer(cmd)}
    for m in CASE_HEAD_COMMENT.finditer(cmd):
        t = CASE_TAIL.match(cmd, m.end())
        if t:
            cuts.add(t.end())
    parts, last = [], 0
    for c in sorted(cuts):
        parts += [cmd[last:c], ";"]
        last = c
    return "".join(parts) + cmd[last:]


# Đoạn PowerShell chạy bởi wsl (`wsl rm -rf …`, `wsl.exe -- …`): văn bản bash, benign_delete đọc cả theo TOKEN.
WSL_SEG = re.compile(r"\s*wsl(?:\.exe)?(?:\s|$)", re.IGNORECASE)


def ps_bodies(cmd):
    """[(đầu lần khớp, cuối phần nháy, shell, phần nháy, thân)] của mọi thân -c viết theo nháy của PowerShell: `''` thành `'`,
    backtick và `""` của nháy kép gỡ thoát, here-string tới dòng đầu tiên mở bằng `'@`/`"@` ở cột đầu sau nó (vị trí các dòng đóng
    tìm một lần, bisect). Lần tìm sau bắt đầu sau dòng đóng: các thân của một regex không chồng nhau."""
    out, ends = [], {}
    for rx in (PS_SHELL_C_BODY_NARROW, PS_SHELL_C_BODY):
        m = rx.search(cmd)
        while m:
            q, end, esc = m.group(2), m.end(), lambda x: '"' if x[1] is None else PS_BACKTICK_CHARS.get(x[1], x[1])
            if q[0] == "@":
                if q[1] not in ends:
                    ends[q[1]] = [x.start() for x in re.finditer("\n" + q[1] + "@", cmd)]
                i = bisect.bisect_left(ends[q[1]], m.end() - 1)
                if i < len(ends[q[1]]):
                    body, end = cmd[m.end():ends[q[1]][i]].rstrip("\r"), ends[q[1]][i] + 3
                    body = re.sub(r"`([\s\S])", esc, body) if q[1] == '"' else body
                    out.append((m.start(), end, m.group(1), q, body))
            else:
                out.append((m.start(), end, m.group(1), q,
                            q[1:-1].replace("''", "'") if q[0] == "'" else PS_BACKTICK.sub(esc, q[1:-1])))
            m = rx.search(cmd, end)
    return out


# Trước tên shell ở vị trí lệnh của PowerShell: đầu lệnh, sau dấu ngắt hay mở nhóm, hay sau `wsl` kèm cờ chọn bản phân phối,
# người dùng hay `--`/`-e` (`*.sh -Recurse "x"` không phải lệnh shell). PS_CMD_POS_EQ nhận
# thêm sau `=` của phép gán (`$r = bash …`, `$r=bash`, `$x += `, `$env:X = `).
_PS_WSL = r"(?<![\w.-])wsl(?:\.exe)?(?:\s+(?:--|-e|--exec|(?:-d|--distribution|-u|--user)\s+\S+))*"
PS_CMD_POS = re.compile(r"(?:^|[\n;&|({]|" + _PS_WSL + r")[ \t]*\Z", re.IGNORECASE)
PS_CMD_POS_EQ = re.compile(r"(?:^|[\n;&|({=]|" + _PS_WSL + r")[ \t]*\Z", re.IGNORECASE)


def ps_cmd_pos(cmd, i, eq=False):
    """Tên shell bắt đầu ở i (có thể kèm đường dẫn đứng trước: `/usr/bin/bash`, `C:\\Git\\bin\\bash.exe`) ở vị trí lệnh.
    eq: cả sau `=` của phép gán."""
    j, stop = i, ";&|({=" if eq else ";&|({"
    while j > 0 and not cmd[j - 1].isspace() and cmd[j - 1] not in stop:
        j -= 1
    if j < i and cmd[i - 1] not in "/\\":
        return False
    return bool((PS_CMD_POS_EQ if eq else PS_CMD_POS).search(cmd, max(0, j - 256), j))


# Toán tử gọi `&` (hay `.`) ở vị trí lệnh rồi đường tới shell trong nháy (`& 'C:\Program Files\Git\bin\bash.exe' -c …`):
# PowerShell chạy shell đó. Đường dài tối đa 512 ký tự (nháy không đóng không quét tới cuối dòng từ mỗi `&`), không chứa nháy loại
# kia hay `` `" ``: bản viết lại bỏ một số chẵn nháy mỗi loại, chẵn lẻ nháy của phần còn lại không đổi. `x&&'…'` là `&&` rồi một
# chuỗi, không gọi gì.
_PS_PATH = r"('(?:[^'\"\n]|''){0,512}'|\"(?:[^\"'`\n]|`[^\"'\n]){0,512}\")"
PS_LAUNCH = re.compile(r"(?:^|(?<=[\n;|({=&]))([ \t]*)(?:[&.][ \t]+|(?<!&)&(?=['\"]))" + _PS_PATH, re.IGNORECASE)
PS_LAUNCH_SH = re.compile(r"(?:^|[\\/])(bash|sh|zsh|dash|elvish|nu|" + _SH_STDIN + "|" + _DISTROS + r")(?:\.exe)?\Z", re.IGNORECASE)


def ps_launcher(cmd):
    """Lệnh PowerShell với mỗi `& '<đường>/<shell>[.exe]'` ở vị trí lệnh viết lại thành `<shell>`. Đường có `$(` hay backtick (`&.
    "$(rm -rf src)/bash"` trong thân -c là văn bản bash) giữ lại thành một câu lệnh đứng trước, để lệnh thay thế vẫn được đọc."""
    def sub(m):
        path = m.group(2)[1:-1]
        name = PS_LAUNCH_SH.search(path)
        if not name:
            return m.group(0)
        return m.group(1) + (m.group(2) + "; " if "$(" in path or "`" in path else "") + name.group(1)
    return PS_LAUNCH.sub(sub, cmd)


# Launcher qua biến: `$b = '<đường>/<shell>[.exe]'` rồi `& $b` (hay `. $b`, `&$b`), cả hai ở vị trí lệnh. Tên biến trần hay trong
# `${…}`, có thể có phạm vi (`script:`, `global:`, `local:`, `private:` cùng biến với tên trần; `env:` là biến môi trường, không
# gộp), không phân biệt hoa thường, tối đa 128 tên (một regex hợp các tên đã escape).
_PS_VAR = r"(?:(?:script|global|local|private|env):)?[A-Za-z_]\w{0,63}"
PS_ASSIGN_LAUNCH = re.compile(r"(?:^|(?<=[\n;|({&]))[ \t]*\$(?:\{(" + _PS_VAR + r")\}|(" + _PS_VAR + r"))[ \t]*=[ \t]*" + _PS_PATH,
                              re.IGNORECASE)
_PS_SCOPE = re.compile(r"(?:script|global|local|private):", re.IGNORECASE)


def ps_launcher_var(cmd):
    """Lệnh PowerShell với mỗi `& $b` (`$b` được gán đường tới shell trong cùng lệnh) viết lại thành `<shell>`. Tên biến so bằng chính
    re.IGNORECASE, không bằng lower/casefold: hai cách lệch nhau ở vài chữ Unicode (ſ/s, ı/i, ß)."""
    same = lambda n, x: re.fullmatch(re.escape(n), x, re.IGNORECASE)
    names = {}  # tên như đã gán (bỏ phạm vi) -> shell; biến thể hoa thường không chiếm chỗ trong trần; phép gán đầu thắng
    for m in PS_ASSIGN_LAUNCH.finditer(cmd):
        sh, name = PS_LAUNCH_SH.search(m.group(3)[1:-1]), _PS_SCOPE.sub("", m.group(1) or m.group(2), 1)
        if sh and len(names) < 128 and not any(same(n, name) for n in names):
            names[name] = sh.group(1)
    if not names:
        return cmd
    alts = "|".join(re.escape(n) if n.lower().startswith("env:") else r"(?:(?:script|global|local|private):)?" + re.escape(n)
                    for n in names)
    use = re.compile(r"(?:^|(?<=[\n;|({=&]))([ \t]*)(?:(?<!&)&[ \t]*|\.[ \t]+)\$(?:\{(" + alts + r")\}|(" + alts
                     + r")(?![\w:]))", re.IGNORECASE)

    def sub(m):
        got = _PS_SCOPE.sub("", m.group(2) or m.group(3), 1)
        return next((m.group(1) + sh for n, sh in names.items() if same(n, got)), m.group(0))
    return use.sub(sub, cmd)


# Phần đầu `<shell> … -c` lồng trong thân (ps_flag_norm): shell không đứng sau chữ, `-` hay `.` (đuôi `.sh` của tên file), tối đa 8
# cờ rồi một cụm có chữ c. Chữ shell trong echo hay comment không mở cổng.
PS_NESTED_SH = re.compile(r"(?<![\w.-])(?:bash|sh|zsh|dash)(?:\.exe)?(?:\s+(?:[-+][A-Za-z]*[oO]\s+\w+|--\w[\w-]*|[-+]\w+)){0,8}?"
                          r"\s+[-+](?=[A-Za-z]*c)[A-Za-z]+\s", re.IGNORECASE)


def ps_flag_norm(cmd):
    """Lệnh PowerShell với mỗi phần đầu `<shell> <cờ> -c` (`+e -c`, `-o pipefail -c`, `-lc`) của một thân nháy có shell lồng viết lại
    thành `<shell> -c `: chỉ `-c` trần mở cách đọc bỏ nháy (SHELL_C), cách đọc được thân lồng ghép từ nhiều chuỗi (`bash +e -c
    "echo; bash -lc 'echo ''a''; rm -rf src'"`). Thân không có shell lồng thì giữ nguyên, tránh báo thừa chữ trong echo, grep."""
    out, last = [], 0
    for m in PS_SHELL_C_BODY.finditer(cmd):
        body = m.start(2)
        if PS_NESTED_SH.search(cmd, body, m.end()) and ps_cmd_pos(cmd, m.start()):
            out += [cmd[last:m.start()], m.group(1), " -c "]
            last = body
    return "".join(out) + cmd[last:]


# Cờ của shell viết trong nháy (`bash '-c' '…'`, `bash "-lc" "…"`): PowerShell bỏ nháy rồi đưa cờ cho shell. Tối đa 8 cờ: cờ ngắn
# `-x`, cờ dài `--login`, hay cờ kết thúc bằng o kèm tên (`-o pipefail`), cờ và tên trần hay trong nháy. Hai cách, đọc cả hai: bản
# đầu chỉ nhận cờ ngắn và không nhận vị trí sau `=`; bản sau bỏ thêm nháy của tên nên các cách đọc che nháy ghép khác đi.
_QF, _QFO, _QN = r"(?:[-+][A-Za-z]+|--\w[\w-]*)", r"[-+][A-Za-z]*[oO]", r"\w[\w-]*"
_QF1 = r"(?:'[-+][A-Za-z]+'|\"[-+][A-Za-z]+\"|[-+][A-Za-z]+)"
_QF2 = (rf"(?:(?:'{_QFO}'|\"{_QFO}\"|{_QFO})[ \t]+(?:'{_QN}'|\"{_QN}\"|{_QN})|'{_QF}'|\"{_QF}\"|{_QF})")
PS_QFLAGS = [(re.compile(r"(?<![\w-])((?:bash|sh|zsh|dash)(?:\.exe)?)((?:[ \t]+" + tok + r"){1,8})(?=[ \t])", re.IGNORECASE),
              re.compile(flag), eq) for tok, flag, eq in ((_QF1, r"'([-+][A-Za-z]+)'|\"([-+][A-Za-z]+)\"", False),
                                                          (_QF2, r"'([-+\w][\w-]*)'|\"([-+\w][\w-]*)\"", True))]


def ps_quoted_flags(cmd, way=1):
    """Lệnh PowerShell với cờ trong nháy sau shell ở vị trí lệnh viết lại thành cờ trần, theo cách PS_QFLAGS[way]."""
    rx, flag, eq = PS_QFLAGS[way]

    def sub(m):
        if not (ps_cmd_pos(cmd, m.start()) or eq and ps_cmd_pos(cmd, m.start(), True)):
            return m.group(0)
        return m.group(1) + flag.sub(lambda x: x.group(1) or x.group(2), m.group(2))
    return rx.sub(sub, cmd) if re.search(r"['\"][-+]", cmd) else cmd


def ps_rewrite(cmd, eq):
    """Lệnh PowerShell mà thân -c viết theo nháy PowerShell (`''`, here-string, nháy kép thoát bằng backtick hay `""`) hay đứng sau
    cờ mà SHELL_C không nhận, shell ở vị trí lệnh: viết lại mỗi thân đó thành `<shell> -c "<thân>"` theo nháy kép của bash. eq:
    shell sau `=` của phép gán cũng ở vị trí lệnh; đọc cả hai: thân ngoài chỉ được nhận nhờ `=` nuốt thân lồng mà bản kia viết lại
    riêng (`$r = bash +e -c "echo; bash -lc '…''…'"`)."""
    out, last = [], 0
    for start, end, sh, q, body in sorted(ps_bodies(cmd)):
        if start < last or not ps_cmd_pos(cmd, start, eq):
            continue
        if q[0] == "@" or "''" in q or (q[0] == '"' and ("`" in q or '""' in q[1:-1])) or not SHELL_C.match(cmd, start):
            out += [cmd[last:start], sh, ' -c "', re.sub(r'([\\"$`])', r"\\\1", body), '"']
            last = end
    return "".join(out) + cmd[last:]


def shell_c_text(word):
    """Thân -c trong từ word của bash, ghép các chuỗi nháy và gỡ thoát: nháy kép như bash (`\\$`, `\\``, `\\"`, `\\\\` thành ký tự,
    `\\` + xuống dòng bỏ hẳn), `$'…'` giải `\\n`, `\\t`, escape khác giữ ký tự sau `\\` (đủ để dò)."""
    def part(m):
        q = m[0]
        if q[0] == '"' and len(q) > 1:
            return re.sub(r'\\([$`"\\\n])', lambda x: "" if x[1] == "\n" else x[1], q[1:-1])
        if q[:2] == "$'":
            return re.sub(r"\\([\s\S])", lambda x: {"n": "\n", "t": "\t"}.get(x[1], x[1]), q[2:-1])
        return q[1:-1] if q[0] == "'" else q[1:] if q[0] == "\\" else q
    return _WORD_PART.sub(part, word)


def shell_c_bodies(cmd, ps=False, live=False):
    """Thân của mọi `bash|sh|zsh|dash -c '…'` trong cmd, gỡ đệ quy. ps: thêm thân gỡ theo nháy của PowerShell; thân là văn bản bash
    nên gỡ tiếp theo bash. Mỗi thân chỉ gỡ tiếp một lần. live: bỏ thân heredoc dữ liệu ở mỗi tầng trước khi
    tìm (ví dụ `bash -c '…'` trong tài liệu không phải lệnh)."""
    out, todo = {}, [(cmd, ps)]
    while todo:
        text, ps_text = todo.pop()
        text = keep_shell_heredocs(text) if live and "<<" in text else text
        found = [shell_c_text(m.group(2)) for m in SHELL_C_BODY.finditer(text)]
        for body in found + [x[4] for x in ps_bodies(text)] * ps_text:
            if body not in out:
                out[body] = None
                todo.append((body, False))
    return list(out)


# Xoá đệ quy chỉ được coi là vô hại khi MỌI đích nằm trong thư mục tạm/build (khớp trọn tên một thành phần)
# hoặc trong worktree tạm của subagent (AGENT_WORKTREE).
BENIGN_NAMES = {"tmp", "temp", "node_modules", "dist", "build", "__pycache__", ".pytest_cache", ".mypy_cache",
                ".ruff_cache", ".cache", "coverage", ".coverage", "htmlcov", ".venv", "venv", ".tox", ".next",
                ".turbo", ".parcel-cache", "scratchpad"}
CMD_FLAG = re.compile(r"^/[a-z]$", re.IGNORECASE)
# Subagent dọn worktree tạm của chính nó. Vô hại chỉ khi đích ghi TRỌN là .claude/worktrees/agent-<hex>[/...] (chỉ chữ,
# số, _./\:~-: không biến, glob, brace, dấu phẩy, khoảng trắng), hay cả đoạn lệnh chỉ xoá nhánh worktree-agent-<hex>.
# Sau agent-<hex> chỉ nhận `/`: với bash `\` là ký tự thoát, `agent-abc\` nối đích với dòng kế (hay `; x`, `| x`) và
# `agent-abc\-old` là thư mục khác nằm cạnh. Đường Windows có `\` sau agent-<hex> vì thế bị báo thừa.
# Không dùng thư mục suy theo cd: shell có quá nhiều đường thoát (subshell, bash -c, eval, `&`...).
AGENT_WORKTREE = re.compile(r"^(?:[A-Za-z]:)?[A-Za-z0-9_./\\:~-]*?[\\/]?\.claude[\\/]worktrees[\\/]agent-[0-9a-f]+"
                            r"((?:/[A-Za-z0-9_.-]+)*)/?$")
PS_NAMED = re.compile(r"^-[\w-]+:")  # -Path:C:\x của PowerShell: đích nằm trong một token trông như cờ
AGENT_BRANCH_DELETE = re.compile(r"^git\s+branch\s+(?:-D|--delete\s+--force|-d\s+(?:-f|--force)|-f\s+-d)"
                                 r"(?:\s+worktree-agent-[0-9a-f]+)+$")
TAIL_REDIRECT = re.compile(r"(?:\s+[\d&]?>>?\s*(?:&\d|/dev/null))+$")  # 2>&1, >/dev/null... ở cuối đoạn lệnh


# Chỗ thay biến của expand: `$` hay `${`, rồi cả dãy chữ theo sau (tên trong env là `[A-Za-z_]\w*`, nên `\$\{?TÊN\b\}?` chỉ khớp
# khi TÊN là cả dãy chữ đó), rồi `}` nếu có.
VAR_REF = re.compile(r"\$\{?(\w+)\}?")


# Một phần của từ shell: `\x`, $'…', '…', "…", $NAME hay ${NAME}, chữ thường, ký tự lẻ (nháy không đóng, `$` của `$(`).
WORD_PART = re.compile(r"\\([\s\S])|\$'((?:[^'\\]|\\[\s\S])*)'|'([^']*)'|\"((?:[^\"\\]|\\[\s\S])*)\"|(\$\{?(\w+)\}?)"
                       r"|([^\\$'\"]+)|([\s\S])")
DQ_PART = re.compile(r"\\([\s\S])|(\$\{?(\w+)\}?)")


def word_value(word, values):
    r"""Giá trị bash gán cho NAME=word (không tách từ): ghép chữ, chuỗi trong nháy, ký tự thoát (`D=/tmp/w/\ ` giữ khoảng trắng
    cuối) và biến có trong values. Biến không biết, `$(…)`, backtick, `${X:-…}` để nguyên văn: đích còn `$` là không biết."""
    def dq(m):
        if m[1] is not None:
            return "" if m[1] == "\n" else m[1] if m[1] in "$`\"\\" else m[0]
        return values.get(m[3], m[2])
    out = []
    for m in WORD_PART.finditer(word):
        if m[1] is not None:
            out.append("" if m[1] == "\n" else m[1])
        elif m[4] is not None:
            out.append(DQ_PART.sub(dq, m[4]))
        elif m[5]:
            out.append(values.get(m[6], m[5]))
        elif m[8]:
            out.append("" if m[8] in "'\"" else m[8])
        else:
            out.append(m[2] or m[3] or m[7] or "")
    return "".join(out)


def expand(text, env):
    if "$" not in text:  # không có chỗ nào để thay: khỏi duyệt env (vài nghìn biến, mỗi đoạn một lượt)
        return text
    # Thay từng biến theo thứ tự của env (vòng dưới) là O(số biến) mỗi đoạn có `$`. Thứ tự chỉ đổi kết quả khi giá trị thay
    # vào có `$` (biến mới để thay), hay chỗ thay đứng ngay sau `$`, `${` hay `$TÊN` (`$A$B`: thay B trước thì `$A` thành
    # `$A<giá trị>`, không còn khớp A); không thì thay một lượt mọi chỗ có tên trong env cho cùng kết quả.
    refs = [m for m in VAR_REF.finditer(text) if m[1] in env]
    if not refs:
        return text
    if not any("$" in env[m[1]] or adjacent(text, m.start()) for m in refs):
        return VAR_REF.sub(lambda m: env[m[1]] if m[1] in env else m[0], text)
    # Vòng cũ duyệt mọi tên của env theo thứ tự, thay `\$\{?TÊN\b\}?` nếu có: O(số biến) mỗi đoạn (2.4: 5000 biến × 5000
    # đoạn mất 14 giây). Regex đó chỉ khớp khi TÊN là cả dãy chữ ngay sau `$` hay `${` (VAR_REF), nên ở mỗi bước chỉ các tên đó
    # có thể thay. Tìm tên đầu tiên trong số đó theo thứ tự còn lại của env (filter chạy trong C, tiếp từ chỗ đang đứng), thay,
    # rồi tính lại: tên đã qua lượt thì không thay nữa, y như vòng cũ.
    # Env nhỏ, hay đoạn có nhiều chỗ thay so với số biến: duyệt thẳng rẻ hơn tính lại các tên sau `$` mỗi bước (mỗi bước
    # O(độ dài đoạn); đoạn 3000 `$vN` khác nhau với 3000 biến từng chậm gấp 9 lần vòng cũ, reviewer 2.4).
    if len(env) <= 64 or len(refs) * 16 >= len(env):
        for name, val in env.items():
            if name in text:
                text = re.sub(r"\$\{?" + name + r"\b\}?", lambda _m, v=val: v, text)
        return text
    names = iter(env)
    while True:
        # Không dùng `set & env.keys()`: Python 3.8 chép cả env thành set mỗi lần (O(số biến) mỗi bước: 34 µs với 3000 biến,
        # 3.9 trở lên 0,2 µs), làm đường này bậc hai lại (test-audit chạy với Python 3.8, mục 2.5).
        live = {m[1] for m in VAR_REF.finditer(text) if m[1] in env}
        name = next(filter(live.__contains__, names), None) if live else None
        if name is None:
            return text
        text = re.sub(r"\$\{?" + name + r"\b\}?", lambda _m, v=env[name]: v, text)


def adjacent(text, at):
    """`$` ở at đứng ngay sau `$`, `${`, `$TÊN` hay `${TÊN` (TÊN: dãy chữ)."""
    j = at
    while j and (text[j - 1].isalnum() or text[j - 1] == "_"):
        j -= 1
    j -= j > 0 and text[j - 1] == "{"
    return j > 0 and text[j - 1] == "$"


def expand_body(text, outer, inner):
    """Thay biến trong một đoạn của thân <<EOF không nháy như bash: `$X` shell cha thay bằng outer (env tại toán tử
    heredoc); `\\$X` (số `\\` lẻ) shell cha để lại `$X` cho shell con thay bằng inner (env của shell con, đã có phép gán trong
    thân). Các `\\\\` đứng ngay trước `\\$` bỏ cùng nó: coi như shell con vẫn thay (thừa thì chỉ báo thừa)."""
    parts = re.split(r"(?<!\\)(?:\\\\)*\\\$", text)
    out = expand(parts[0], outer)
    for x in parts[1:]:
        m = re.match(r"\{?([A-Za-z_][A-Za-z0-9_]*)\b\}?", x)  # cùng dạng tên mà expand thay
        out += inner[m[1]] + expand(x[m.end():], outer) if m and m[1] in inner else "$" + expand(x, outer)
    return out


# Tập ứng viên: mọi giá trị chữ mà lệnh có thể gán cho mỗi tên, không theo dòng chảy. Phép gán có thể đã áp lẫn phép gán
# chắc không áp (`O=-f; true && O=-rf; O=-f true; rm $O /x`), hai heredoc trên một dòng, heredoc lồng: không chính sách env
# đơn nào ra đúng giá trị, nên bản so mẫu thử thêm mọi ứng viên. Chỉ thêm đoạn: nhãn của đoạn gốc không thể mất.
# CANDIDATES: bật/tắt để test so được.
CANDIDATES = True
CAND_CAP, VARIANT_CAP, SCAN_CAP = 8, 16, 64  # ứng viên mỗi tên (quá thì tên là không biết), tích mỗi đoạn, quét từng tên
# Trần tổng độ dài các bản ứng viên của một lệnh: mỗi bản là bản chép đủ dài của đoạn và được so với mọi mẫu, nên lệnh dài
# nhiều tên nhiều ứng viên từng chậm 7 lần (reviewer bước 2). variants ước độ dài mỗi bản trước khi sinh (ứng viên dài thay ở
# nhiều `$A` làm bản dài gấp nhiều lần đoạn) và dừng khi hết trần; hết trần thì đoạn sau không có bản ứng viên.
VARIANT_BUDGET = lambda n: 2 * n + 65536
# NAME=, NAME+= (gán, gán tạm, env, export, `bash -s NAME=`), giá trị chữ trong nháy hay tới dấu tách
CAND_ASSIGN = re.compile(r"(?:^|(?<=[\s;&|(){}`'\"" + OPEN + OPEN_RAW + CLOSE + NOT_LAST + SNAP + r"]))"
                         r"([A-Za-z_]\w*)(\+?)=(\"[^\"]*\"|'[^']*'|[^\s;&|()<>`]*)")
CAND_FOR = re.compile(r"\bfor\s+([A-Za-z_]\w*)\s+in\s([^;\n&|)]*)")
# `read` không dính `-` hay chữ phía trước: `read -read -read … <<<` chỉ quét cờ từ một chỗ (reviewer PR #56: 192 KB mất 63 s).
CAND_READ = re.compile(r"(?<![\w-])read\s+(?:-\w+\s+)*([A-Za-z_]\w*)")
CAND_HERESTR = re.compile(r"<<<\s*(\"[^\"]*\"|'[^']*'|[^\s;&|]+)")
CAND_DEFAULT = re.compile(r"\$\{([A-Za-z_]\w*):?[-=]([^}$]*)\}")
# Chỗ thay của bản ứng viên: `${NAME}`, `${NAME:-W}` (cả `-=+?`), `$NAME` (cả dãy chữ). Không quét `[^}]*` qua `$`: `${a:-`
# lặp không đóng thì mỗi chỗ dừng ở `$` kế, tuyến tính.
CAND_REF = re.compile(r"\$\{([A-Za-z_]\w*)(?::?[-=+?][^}$]*)?\}|\$([A-Za-z_]\w*)")
# Chuỗi nháy kép chỉ gồm chữ không khoảng trắng và `$NAME`: bản ứng viên gỡ che (`rm "$X" /x` là `rm -rf /x`). `$NAME` khớp
# cả dãy chữ nên không có hai cách khớp: không quay lui.
CAND_DQ = re.compile(r'"(?:[^"\\$\s`]|\$\{[A-Za-z_]\w*\}|\$[A-Za-z_]\w*(?!\w))*"')


def candidates(b):
    """Tên -> các giá trị chữ (≤ CAND_CAP) mà lệnh b có thể gán: NAME=, NAME+=, gán tạm, env, export, `bash -s NAME=`, for,
    read <<<, ${NAME:-W}. b là chuỗi của cách đọc bash (keep_shell_heredocs): thân dữ liệu đã bỏ, nên phép gán trong thân
    python hay ghi chú không thành ứng viên. Giá trị có `$` hay backtick là không biết: không ghi, tên vào `.unknown`. Tên
    quá trần thì bỏ: bản ứng viên để nguyên `$NAME`."""
    c, unk = {}, set()

    def add(n, v):
        v = v.strip("\"'")
        if "$" in v or "`" in v:
            unk.add(n)
            return
        s = c.setdefault(n, [])
        if v not in s and len(s) <= CAND_CAP:
            s.append(v)
    for m in CAND_ASSIGN.finditer(b):
        n, plus, v = m.groups()
        if b[m.end():m.end() + 1] == "`":  # giá trị dừng ở backtick: O=`cat f`
            unk.add(n)
        # Tên đã quá trần (bị bỏ ở cuối), `+=` rỗng hay có `$`/backtick (bản ghép bị bỏ, tên không chạm trần): không chép lại
        # giá trị cũ (dài) mỗi lần, nếu không là bậc hai. Giá trị cũ không có `$` nên bỏ ở đây là bỏ đúng những bản add bỏ.
        w = v.strip("\"'")
        if plus and w and "$" not in w and "`" not in w and len(c.get(n, [])) <= CAND_CAP:
            for old in c.get(n, [])[:CAND_CAP]:
                add(n, old + w)
        add(n, v)
    for n, ws in CAND_FOR.findall(b):
        if "$" in ws or "`" in ws:  # for O in $(cat f): giá trị không biết
            unk.add(n)
        for w in ws.split()[:CAND_CAP + 1]:
            add(n, w)
    for piece in re.split(r"[;\n|&]", b) if "<<<" in b else ():  # read NAME <<< W: tên đầu và chuỗi đầu của mỗi lệnh
        m, h = CAND_READ.search(piece), CAND_HERESTR.search(piece)
        if m and h:
            add(m[1], h[1])
    for n, w in CAND_DEFAULT.findall(b):
        add(n, w)
    out = Cands((k, v) for k, v in c.items() if 0 < len(v) <= CAND_CAP)
    out.unknown = unk
    return out


class Cands(dict):
    """Kết quả của candidates: tên -> ứng viên, kèm .unknown (tên có phép gán mà giá trị không biết)."""
    unknown = frozenset()


# Lệnh rm (sau `(`, `{`, do/then/else/time/!, phép gán, sudo, command, `\`) và một từ chỉ gồm `$NAME`/`${NAME}` (có
# thể trong nháy, có thể `\$NAME` của shell con trong thân <<EOF) đứng sau tên lệnh.
CAND_RM = re.compile(r"[\s({]*(?:(?:do|then|else|time|!)\s+)*(?:[A-Za-z_]\w*=\S*\s+)*(?:(?:sudo|command|builtin|exec)\s+)*"
                     r"\\?rm\s")
CAND_WORD = re.compile(r"(?<![^\s])\\?([\"']?)\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))\1(?=\s|$)")


def unknown_flags(raw, cands):
    """Tên không có trong cands (giá trị không biết, quá trần, hay chưa gán) mà đứng riêng một từ làm tham
    số của rm thì có thể là `-rf`; tên có ứng viên mà có thêm phép gán không biết giá trị cũng vậy. Ở vị trí tên lệnh thì
    không đoán (người dùng duyệt 28/10). Trả {tên: ứng viên chữ + ["-rf", "$tên"]}: segments sinh bản riêng, với trần riêng, để các bản này không
    tiêu trần của bản ứng viên thật (reviewer PR #58)."""
    m = CAND_RM.match(raw)
    # Cần một đích viết bằng chữ (không cờ, không `$`, không chuyển hướng): `rm $F` thì F nhiều khả năng là đích.
    if not m or not any(w[0] != "-" and not re.search(r"[$`<>]", w) for w in raw[m.end():].split()):
        return {}
    unk = getattr(cands, "unknown", ())
    out = {}
    for w in CAND_WORD.finditer(raw, m.end()):
        n = w[2] or w[3]
        if n in out or (n in cands and n not in unk):
            continue
        # Ứng viên chữ của tên giữ nguyên (T=/srv/data hay T=$(cat f): bash có thể chạy `rm /srv/data -rf dist`), thêm `-rf`
        # và chính `$NAME` (không biết): hai tên không biết thì mỗi tên được thử -rf riêng (reviewer PR #58).
        old = list(cands.get(n, []))[:CAND_CAP]
        out[n] = old + [v for v in ("-rf", "$" + n) if v not in old]
    # Một tên: chỉ bản -rf. Bản ứng viên chữ trùng bản ở lượt ứng viên thật, bản `$tên` trùng đoạn gốc: chúng chỉ tiêu trần
    # riêng của bản -rf (lệnh dài nhiều đoạn rm thì đoạn sau mất bản -rf, reviewer PR #58 vòng bốn).
    return out if len(out) > 1 else {n: ["-rf"] for n in out}


def variants(seg, raw, store, cands, limit=SCAN_CAP, room=None):
    """Các bản (so mẫu, đầy đủ) của đoạn đã thay biến bằng ứng viên. Tên một ứng viên thay ở mọi bản; tích các tên nhiều ứng
    viên ≤ VARIANT_CAP, quá thì quét từng tên (≤ SCAN_CAP bản, tên khác để nguyên). `\\` ngay trước `$` bỏ cùng chỗ thay:
    `\\$O` trong thân <<EOF là của shell con. Chuỗi trong nháy che bằng "" như bản so mẫu gốc, trừ nháy kép chỉ gồm chữ không
    khoảng trắng và `$NAME` có tên thuộc cands: gỡ che để biến ở vị trí cờ hay tên lệnh khớp mẫu. room: tổng độ dài (so mẫu
    cộng đầy đủ) tối đa của các bản; bản nào làm vượt thì dừng, không sinh."""
    names = [n for n in dict.fromkeys(m[1] or m[2] for m in CAND_REF.finditer(raw)) if n in cands]
    if not names:
        return []
    one = {n: cands[n][0] for n in names if len(cands[n]) == 1}
    many = [n for n in names if len(cands[n]) > 1]
    size = 1
    for n in many:
        size *= len(cands[n])
        if size > VARIANT_CAP:
            break
    if size <= VARIANT_CAP:
        combos = list(itertools.islice((dict(one, **dict(zip(many, vs))) for vs in itertools.product(*(cands[n] for n in many))),
                                       limit))
    else:
        combos = list(itertools.islice((dict(one, **{n: v}) for n in many for v in cands[n]), min(SCAN_CAP, limit)))

    def unmask(m):
        n = m[1].lstrip("0") or "0"
        t = store[int(n)] if len(n) < 10 and int(n) < len(store) else ""
        ok = CAND_DQ.fullmatch(t) and any((r[1] or r[2]) in cands for r in CAND_REF.finditer(t))
        return t[1:-1] if ok else '""'
    plain = re.sub(r"\0(\d+)\0", unmask, seg)
    refs = [(m, m[1] or m[2]) for m in CAND_REF.finditer(plain)], [(m, m[1] or m[2]) for m in CAND_REF.finditer(raw)]

    def put(text, found, combo):
        out, pos = [], 0
        for m, n in found:
            if n in combo:
                j = m.start()
                while j > pos and text[j - 1] == "\\":
                    j -= 1
                out += [text[pos:j], combo[n]]
                pos = m.end()
        return "".join(out) + text[pos:]
    grow = {}  # tên -> (số chỗ thay, tổng độ dài chỗ thay) trên cả hai bản: độ dài bản = gốc + Σ số chỗ × len(giá trị) − chỗ thay
    for m, n in refs[0] + refs[1]:
        k, w = grow.get(n, (0, 0))
        grow[n] = (k + 1, w + m.end() - m.start())
    out, left = [], room
    for c in combos:
        if left is not None:
            left -= len(plain) + len(raw) + sum(grow[n][0] * len(v) - grow[n][1] for n, v in c.items() if n in grow)
            if left < 0:
                break
        out.append((put(plain, refs[0], c), put(raw, refs[1], c)))
    return out


def ansi_c(e):
    """Một ký tự thoát của $'…' (ANSI_C_X) như bash. Chỗ không chắc (NUL mà bash cắt chuỗi ở đó, ngoài ASCII tuỳ locale,
    \\cX) thành xuống dòng: tên heredoc nhiều dòng thì keep_shell_heredocs không đọc là heredoc ."""
    if e[1] or e[2]:
        return e[2] or "\a\b\x1b\x1b\f\n\r\t\v"["abeEfnrtv".index(e[1])]
    n = int(e[3], 8) if e[3] else int(e[4] or e[5] or e[6] or "0", 16)
    return chr(n) if 0 < n < 0x80 else "\n"


def command_subs(body):
    """Lệnh lồng `$(…)` (tới `)` đầu tiên) và `…` trong thân dữ liệu không nháy, quét một lượt (tuyến tính)."""
    out, start, tick = [], None, None
    for t in re.finditer(r"\\[\s\S]|\$\(|\)|`", body):
        if t[0] == "`" and start is None:
            if tick is None:
                tick = t.end()
            else:
                out.append(body[tick:t.start()])
                tick = None
        elif t[0] == "$(" and start is None and tick is None:
            start = t.end()
        elif t[0] == ")" and start is not None:
            out.append(body[start:t.start()])
            start = None
    return out


# Phần còn lại của dòng mở heredoc, là dòng logic: `\` + xuống dòng nối dòng kế, trừ khi `\` nằm trong comment.
HEREDOC_REST = re.compile(r"(?:(?<=[\s;&|()])#[^\n]*|\\[\s\S]|[^\n\\])*\\?")


def heredoc_op(cmd, m):
    """(tên đã bỏ nháy, có nháy, cho tab đầu dòng đóng) của toán tử m (HEREDOC_X); None khi không chắc là heredoc: từ dừng ở chỗ
    không phải dấu tách, hay tên nhiều dòng."""
    name = UNQUOTE_X.sub(lambda q: re.sub(r"\\([$`\"\\])|\\\n", r"\1", q[4]) if q[4] is not None
                         else ANSI_C_X.sub(ansi_c, q[2]) if q[2] is not None else q[1] or q[3] or "", m["word"])
    if "\n" in name or cmd[m.end():m.end() + 1] not in ("", " ", "\t", "\n", ";", "&", "|", "(", ")", "<", ">"):
        return None
    return name, bool(re.search(r"[\"']|\\(?!\n)", m["word"])), bool(m["tab"])


def keep_shell_heredocs(cmd, tick=1, bash=True, piped=False, depth=0):
    """Thân heredoc là dữ liệu, trừ khi nó được đưa vào một shell (bash <<'X' ... X): khi đó là lệnh, đặt giữa dòng OPEN
    và dòng CLOSE, kèm SNAP ở chỗ toán tử. Nhận heredoc như bash: tên là cả từ shell (HEREDOC_X), dòng đóng đúng bằng tên đã
    bỏ nháy, `<<` trong nháy, comment, sau `\\` hay khi số học đang mở (ARITH) không mở heredoc. Thân dữ liệu không nháy:
    shell cha vẫn chạy lệnh lồng `$(…)`, `…` trong đó, mỗi lệnh thành một dòng `( … )`. Here-string `<<<` đưa vào shell
    (`bash <<< 'rm -rf src'`): chuỗi là thân (here_strings).
    tick: cách dò lệnh thay thế (ARITH). bash: nối dòng tại `\\`, và thân đưa vào shell đọc lại như một lệnh, tối đa 8 tầng.
    piped: đầu ra của lệnh đang đọc vào một shell (`sh <<X | bash`), nên thân dữ liệu trong nó cũng là lệnh."""
    arith = ARITH[tick]
    if not depth:  # byte dấu có sẵn trong lệnh là chữ thường với bash: đổi thành ký tự trung tính
        cmd = re.sub("[" + OPEN + OPEN_RAW + CLOSE + NOT_LAST + SNAP + "]", "\ufffd", cmd)
    out, pos, dp, bk, last, toks, m = [], 0, 0, 0, None, arith.finditer(cmd), HEREDOC_X.search(cmd)
    tok = next(toks, None)
    while m:  # thân tới dòng đúng bằng tên đã bỏ nháy (có thể rỗng), không có thì tới hết lệnh
        # Số học mở tới `<<`: đếm tiếp từ chỗ trước (không đếm lại: bậc hai), không âm (`))` thừa), không về 0 ở xuống
        # dòng (bash cho số học viết nhiều dòng)
        while tok and tok.start() < m.start():
            if tok.lastgroup in ("dp", "dc"):
                dp = max(dp + (1 if tok.lastgroup == "dp" else -1), 0)
            elif tok.lastgroup == "bo" or bk and tok.lastgroup == "b":
                bk += -1 if tok[0] == "]" else 1
            last, tok = tok, next(toks, None)
        # Trong nháy, comment hay sau `\`: không phải heredoc, tìm tiếp sau phần đó. Dịch bit cũng không
        inside = last and last.end() > m.start()
        op = None if inside or dp or bk else heredoc_op(cmd, m)
        if not op:
            m = HEREDOC_X.search(cmd, last.end() if inside else m.end())
            continue
        # Dòng logic nhận thân: từ đầu dòng, gồm các dòng trước kết thúc bằng số lẻ `\` (`bash \⏎<<'EOF'`)
        start = cmd.rfind("\n", 0, m.start()) + 1
        while start:
            before = cmd.rfind("\n", 0, start - 1) + 1
            prev = cmd[before:start - 1]
            if (len(prev) - len(prev.rstrip("\\"))) % 2 == 0:
                break
            start = before
        end = HEREDOC_REST.match(cmd, m.end()).end() if bash else (cmd + "\n").index("\n", m.end())
        lead, rest = LINE_JOIN.sub(r"\1", cmd[start:m.start()]), LINE_JOIN.sub(r"\1", cmd[m.end():end])
        # Các toán tử trên dòng (bash báo lỗi khi quá 16 heredoc), thân nối tiếp nhau: line là phần sau toán tử đầu đã bỏ các toán tử, cuts là chỗ của chúng
        ops, cuts, line, at, skip = [op], [0], "", 0, 0
        if "<<" in rest:
            others = arith.finditer(rest)
            t = next(others, None)
            for x in HEREDOC_X.finditer(rest):
                while t and t.start() < x.start():
                    skip, t = t.end(), next(others, None)
                op = heredoc_op(rest, x) if skip <= x.start() else None
                if op and len(ops) < 16:
                    line += rest[at:x.start()]
                    at = x.end()
                    ops.append(op)
                    cuts.append(len(line))
        line += rest[at:]
        out.append(cmd[pos:m.start()])
        pos, blocks, shells = end, [], []
        for (name, quoted, tab), cut in zip(ops, cuts):
            x = re.compile(r"(?:\n(.*?))??(?:\n%s%s(?=\n|\Z)|\Z)" % (r"\t*" * tab, re.escape(name)), re.DOTALL).match(cmd, pos)
            pos, body = x.end(), x[1] or ""
            to_shell = bool(PIPE_SHELL.match(line[cut:]))
            if not (piped or to_shell or shell_word(lead + line[:cut])):
                blocks += [] if quoted else ["(%s)" % c for c in command_subs(body)]
                continue
            if bash and depth < 8 and "<<" in body:
                body = keep_shell_heredocs(body, tick, bash, piped or to_shell, depth + 1)
            shells.append(cut)
            blocks += [(OPEN_RAW if quoted else OPEN) + (NOT_LAST if line[cut:].strip() else ""), body, CLOSE]
        for cut in reversed(shells):
            line = line[:cut] + SNAP + line[cut:]
        out.append("\n".join([line] + blocks) + "\n")
        # Phần sau `<<` tới hết thân không đếm: thân là dữ liệu. Nháy lẻ trong thân che lố qua dòng đóng thì che lại từ
        # sau thân.
        while tok and tok.end() <= pos:
            tok = next(toks, None)
        if tok and tok.start() < pos:
            toks = arith.finditer(cmd, pos)
            tok = next(toks, None)
        m = HEREDOC_X.search(cmd, pos)
    return here_strings("".join(out) + cmd[pos:], arith)


def here_strings(cmd, arith):
    """Here-string `<<<` đưa vào shell (keep_shell_heredocs): bỏ khỏi dòng, đặt chuỗi như thân heredoc sau
    dòng đó (OPEN_RAW nếu trong nháy đơn hay `$'…'`, không thì OPEN: shell cha thay biến, `\\$` để shell con thay).
    `<<<` trong nháy, comment hay sau `\\` (ARITH_X) không phải toán tử. Lệnh đầu đoạn (sau `|;&` hay xuống dòng gần nhất)
    và cuối dòng dò dần theo vị trí: tuyến tính trên dòng dài có nhiều `<<<`."""
    out, pos, pend, eol = [], 0, [], 0
    toks, last = arith.finditer(cmd), None
    tok = next(toks, None)
    scan, fed_seg, line_end = 0, False, -1  # đã dò tới scan; đoạn hiện tại có tên shell chưa; cuối dòng đã tìm
    for m in HERESTR_X.finditer(cmd):
        while tok and tok.start() < m.start():
            last, tok = tok, next(toks, None)
        if last and last.end() > m.start():
            continue
        if pend and m.start() > eol:
            out += [cmd[pos:eol]] + pend
            pos, pend = eol, []
        chunk = cmd[scan:m.start()]
        cut = max(chunk.rfind(c) for c in "\n|;&")
        fed_seg = bool(SHELL_WORD_ANY.search(chunk[cut + 1:])) or (cut < 0 and fed_seg)
        scan = m.end()
        if line_end < m.end():
            line_end = cmd.find("\n", m.end())
            line_end = len(cmd) if line_end < 0 else line_end
        if not (fed_seg or HS_PIPE_SHELL.match(cmd, m.end(), line_end)):
            continue
        body, raw = shell_c_text(m[1]), m[1][0] == "'" or m[1][:2] == "$'"
        body = here_strings(body, arith) if "<<<" in body else body
        out.append(cmd[pos:m.start()])
        pos, eol = m.end(), line_end
        pend.append("\n" + "\n".join(((OPEN_RAW if raw else OPEN), body, CLOSE)))
    if pend:
        out += [cmd[pos:eol]] + pend
        pos = eol
    return "".join(out) + cmd[pos:]


def snap_to_end(b):
    """SNAP_END trên chuỗi b của keep_shell_heredocs. SNAP dời tới ngay trước xuống dòng thì chen thêm một khoảng
    trắng nếu ký tự trước nó không phải khoảng trắng: `-c\\s`, `eval\\s` khớp được như với xuống dòng."""
    def sub(m):
        last = m[1][-1:] or m.string[m.start() - 1:m.start()]
        return m[1] + (" " if m[2] is not None and last.strip() else "") + SNAP
    return SNAP_END.sub(sub, b)


# Lệnh trong `"…$(…)…"` là lệnh thật, nhưng cả chuỗi bị che. dq_subst đóng nháy trước `$(` và mở lại sau `)`, nghĩa không đổi, để
# phần trong đọc như lệnh thay thế ngoài nháy, kể cả heredoc và nháy lồng của nó. Quét trái→phải với ngăn xếp: '"' trong nháy
# kép, "$" trong `$(` mở từ nháy kép, "(" ngoặc khác. Ngoài nháy bỏ qua ký tự thoát, chuỗi nháy đơn, comment, số học và thân heredoc.
_DQ_IN = re.compile(r"\\[\s\S]|\"|\$\((?!\()")
_DQ_OUT = re.compile(r"\\[\s\S]|\$?\(\([^()\n]*\)\)|\$'(?:[^'\\]|\\[\s\S])*'?|'[^']*'?|(?<![^\s;&|()<>`])#[^\n]*|<<<|\"|[()\n]|"
                     + HEREDOC_X.pattern)


def dq_subst(cmd):
    out, pos, stack, pending, i = [], 0, [], [], 0
    while True:
        dq = stack[-1:] == ['"']
        m = (_DQ_IN if dq else _DQ_OUT).search(cmd, i)
        if not m:
            return "".join(out) + cmd[pos:] if out else cmd
        t, i = m[0], m.end()
        if t == '"':
            stack.pop() if dq else stack.append('"')
        elif t == "$(" and dq:
            out += [cmd[pos:m.start()], '"$(']
            pos = i
            stack.append("$")
        elif t == "(":
            stack.append("(")
        elif t == ")" and stack and stack.pop() == "$":
            out += [cmd[pos:i], '"']
            pos = i
        elif not dq and m["word"]:
            op = heredoc_op(cmd, m)
            pending += [op] if op else []
        elif t == "\n" and pending:  # thân các heredoc mở trên dòng vừa hết: dữ liệu, hay shell_text đọc riêng
            for name, _quoted, tab in pending:
                end = re.compile(r"^%s%s$" % ("\t*" * tab, re.escape(name)), re.M).search(cmd, i)
                i = end.end() if end else len(cmd)
            pending = []


def unwrap_shell_c(text, tick=1, bash=True):
    """Thay `bash -c '<thân>'` (SHELL_C_BODY) bằng shell rồi thân giữa dòng OPEN_RAW và dòng CLOSE, đệ quy: thân là phạm vi shell con
    như thân <<'EOF', heredoc trong nó đọc như của một lệnh riêng. Cả thân nháy kép: biến mà shell cha tự thay cũng thành rỗng (thừa thì chỉ báo thừa)."""
    def sub(m):
        body = shell_c_text(m.group(2))
        body = snap_to_end(keep_shell_heredocs(body, tick, bash, depth=1)) if "<<" in body else body
        return "\n".join((m.group(1), OPEN_RAW, unwrap_shell_c(body, tick, bash), CLOSE, ""))
    return SHELL_C_BODY.sub(sub, text)


# Nối dòng tại `\` + xuống dòng như bash: không nối ở `\` cuối comment, trong nháy đơn (shell con đọc lại thân thì nối: shell_text
# nối lần nữa sau khi gỡ thân), từng vùng giữa các dấu để nháy lẻ của thân này không ghép với thân khác.
JOIN_X = re.compile(r"(?:(?<=[\s;&|()])|^)#[^\n]*|\$'(?:[^'\\]|\\[\s\S])*'|'[^']*'|\"(?:[^\"\\]|\\[\s\S])*\"|\\[\s\S]", re.MULTILINE)
MARKS = re.compile("([" + OPEN + OPEN_RAW + CLOSE + NOT_LAST + "])")


DQ_CONT = re.compile(r"\"[^\"]*\\\n")


def join_lines(b, dq=True):
    def sub(m):
        return "" if m[0] == "\\\n" else LINE_JOIN.sub(r"\1", m[0]) if dq and m[0][0] == '"' else m[0]
    return "".join(p if i % 2 else JOIN_X.sub(sub, p) for i, p in enumerate(MARKS.split(b)))


def shell_text(cmd, tool="Bash", tick=1, unwrap=True):
    """Chuỗi mà segments tách đoạn: thân dữ liệu của heredoc đã bỏ, thân đưa vào shell nằm giữa các dòng dấu, đã nối dòng.
    tick: cách đọc backtick và lệnh thay thế khi dò heredoc (ARITH) và che nháy.
    unwrap: thân `bash -c '…'` gỡ ra thành phạm vi của shell con. False: giữ nguyên thân, segments bỏ mọi nháy khi lệnh có shell
    -c, để thân ghép từ nhiều chuỗi nháy (`bash -c 'echo '\\''a'\\''; rm -rf src'`) vẫn đọc được."""
    bash = tool != "PowerShell"  # `\` cuối dòng là phân cách đường dẫn của PowerShell
    b = snap_to_end(keep_shell_heredocs(cmd, tick, bash))
    b = join_lines(b) if bash else b
    if unwrap:
        b = unwrap_shell_c(b, tick, bash)
        return join_lines(b) if bash else b
    return LINE_JOIN.sub(r"\1", b) if bash else b


def segments(body, tool="Bash", tick=1, blank=False, pure=False, cand=None):
    """Các lệnh đơn trong body (shell_text), dạng (để so mẫu, đầy đủ, thư mục cd gần nhất, có `$` trước khi thay biến).

    Bản để so mẫu thay chuỗi trong nháy bằng "" (trừ khi lệnh có shell -c, eval: chỉ bỏ nháy), bản đầy đủ giữ nguyên để biết
    đích thật. Biến gán trong lệnh (S=/tmp/x; rm -rf $S) được thay theo thứ tự. Nháy che riêng trong từng vùng giữa các dấu,
    comment che như một chuỗi: nháy lẻ trong thân heredoc hay trong `# don't` không nuốt lệnh sau.
    Thân đưa vào shell là phạm vi shell con: biến gán trong thân không ra ngoài. Thân <<'EOF' và thân -c: biến của shell cha là
    rỗng. Thân <<EOF: shell cha thay `$D` bằng giá trị tại toán tử heredoc trước khi shell con chạy (`D=/; bash <<EOF⏎D=/tmp/w;
    rm -rf $D` xoá /); `\\$D` do shell con thay. Đoạn nào trong thân thay như thế mà khác bản so mẫu thì có thêm một đoạn phụ, để
    biến là cờ hay tên lệnh cũng khớp mẫu.
    Biến gán bằng read, mapfile, printf -v, for…, trong một khâu của ống hay sau `||` là không biết; unset làm rỗng; eval,
    source, `.` làm mọi biến thành không biết.
    blank: thân <<EOF bắt đầu với env rỗng, vì giá trị đoán có thể sai (unset trong vòng lặp, declare -u, RANDOM, cd đổi PWD).
    pure: biến chỉ đổi theo phép gán thuần (PURE_STMT) chắc chạy ở shell này: đứng sau đầu lệnh, `;` hay xuống dòng, không trước
    `|`, không chạy nền, ngoài lệnh ghép, thân hàm và subshell. Đoạn khác làm mọi tên mà nó có thể gán thành không biết: `echo
    D=x`, gán tạm, `local`, `D[0]=`, `((D=0))`, `${D:=x}`. Gán IFS hay gọi hàm đã định nghĩa làm mọi biến thành không biết.
    cand: (tập ứng viên của candidates, danh sách nhận, hai trần): ngay sau mỗi đoạn có `$`, đẩy vào danh sách các bản của đoạn
    đã thay biến bằng ứng viên (variants). Đoạn trả về không đổi."""
    ps, store = tool == "PowerShell", []

    def keep(m):
        if m[0].startswith("\\"):  # ký tự thoát ngoài nháy: giữ nguyên, không phải chuỗi
            return m[0]
        if m[0].startswith("`"):  # cặp backtick (QUOTED_XBT): giữ dấu, che nháy bên trong như bên ngoài
            return "`" + QUOTED_XBT.sub(keep, m[0][1:-1]) + "`"
        store.append(m.group(0))
        return "\0%d\0" % (len(store) - 1)

    def unkeep(m):
        # Lệnh có sẵn chuỗi dạng chỗ giữ (byte NUL, số, NUL) mà số không có trong store thì giữ nguyên, không ném lỗi.
        # Bỏ số 0 đầu và so độ dài trước: int() ném lỗi với chuỗi quá 4300 chữ số.
        n = m[1].lstrip("0") or "0"
        return store[int(n)] if len(n) < 10 and int(n) < len(store) else m[0]

    shell_c = bool(SHELL_C.search(body))
    quoted = QUOTED_PS_X if ps else QUOTED_XB if tick == 1 else QUOTED_XBT
    marked = body if shell_c else "".join(p if i % 2 else quoted.sub(keep, p) for i, p in enumerate(
        MARKS.split(body)))
    out, ctx, env, sep, saved, inherit, snap = [], "", {}, None, [], False, None
    # Comment chạy tới xuống dòng kế: `;`, `&&`, `|` trong nó không ngắt lệnh, cd trong nó không chạy. comment: phần đang
    # xét nằm trong comment mở ở phần trước; csep: dấu ngắt thật ngay trước comment mở đầu phần (`true || # x`).
    comment, csep = False, None
    # pre, các dict của snap (env trước và sau đoạn có SNAP) và env chụp vào saved khi mở thân là chính env tới khi env bị đổi
    # tại chỗ: own() chép cho chúng trước (chép cả env mỗi heredoc là bậc hai). keep=False: saved cũng bị xoá cùng d.
    pre = None

    def own(d, keep=True):
        nonlocal pre, snap, saved
        if keep and any(x is d for x in saved):
            c = dict(d)
            saved = [c if x is d else x for x in saved]
        if pre is d:
            pre = dict(d)
        if snap and any(x is d for x in snap):
            c = dict(d)
            snap = tuple(c if x is d else x for x in snap)

    def gone(names):  # các tên thành không biết ở shell đang đọc
        for name in names:
            if name in env:  # chỉ chép (own) khi thật sự đổi env
                own(env)
                env.pop(name)
            kid.pop(name, None)

    kid = {}  # env của shell con trong thân <<EOF: phép gán áp cả vào đó; ngoài thân thì là một dict bỏ đi
    # Ngăn xếp song song với saved: env mà shell cha đã thay vào thân <<EOF đang mở (None: thân không bị thay), gồm env lúc mở
    # thân, env tại toán tử chỉ giữ biến có cùng giá trị lúc mở thân, env tại toán tử, và env của shell con (kid: env tại toán
    # tử cộng gán tạm của lệnh nhận thân, rồi theo phép gán trong thân).
    pinned = []
    # pure: số lệnh ghép và thân hàm đang mở (kw), số `(` đang mở (par), số case đang mở (case: `)` của mẫu không đóng
    # subshell), tên hàm đã định nghĩa, IFS đã bị gán; anded: comment vừa đóng mở ngay sau `&&` (`false && # c⏎D=x`)
    kw = par = case = 0
    funcs, ifs_dirty, anded, listed = set(), False, False, set()
    parts = re.split("(" + SPLIT.pattern + ")", marked)
    for i, seg in enumerate(parts):
        if i % 2:  # dấu tách: lấy dấu đầu tiên không phải xuống dòng (bash cho xuống dòng ngay sau &&, ||, |)
            if sep in (None, "\n"):
                sep = seg
            if comment and seg == "\n":
                # Hết comment. Comment ngay sau `||`/`|` không ngắt chuỗi: lệnh dòng sau vẫn là vế phải của `||` hay của ống
                comment = False
                anded = csep == "&&"
                if csep in ("||", "|"):
                    sep = csep
            continue
        seg = seg.strip()
        if not seg:
            continue
        raw = re.sub(r"\0(\d+)\0", unkeep, seg)
        # `#` đầu từ mở comment: ở đầu phần (kể cả comment cất trong kho) hay giữa phần (chế độ shell_c không che nên `#` trong
        # nháy cũng tính: chỉ làm mất thư mục cd, không bớt nghi ngờ).
        commented = comment
        if not comment and (raw.lstrip("({ ").startswith("#") or re.search(r"(?:^|[\s()])#", seg)):
            comment, csep = True, sep if raw.lstrip("({ ").startswith("#") else None
        # Đoạn có toán tử heredoc đưa vào shell: bỏ SNAP, ghi env trước và sau phép gán của đoạn, và env của shell con: env trước
        # đoạn cộng phép gán ở phần trước SNAP (gán tạm của lệnh nhận thân, có cả khi lệnh ở trong ống).
        snapped = SNAP in raw
        if snapped:
            op = raw[:raw.index(SNAP)]
            seg, raw, pre = seg.replace(SNAP, "").strip(), raw.replace(SNAP, "").strip(), env
            if not seg:
                snap, pre = (pre, pre, pre), None
                continue
        mark_only = not raw.strip(OPEN + OPEN_RAW + CLOSE + NOT_LAST)
        # Chỉ `&&` giữ thư mục: sau `;`, `||`, xuống dòng lệnh vẫn chạy khi cd lỗi, `|` chạy ở shell con. Riêng đoạn đầu
        # của thân đưa vào shell (sau dấu mở) chạy trong shell đó, ở thư mục của nó.
        if not mark_only:
            if sep != "&&" and not inherit:
                ctx = ""
            inherit = False
        lone = sep in (None, ";", "\n") and not anded  # pure: dấu ngắt thật trước đoạn là đầu lệnh, `;` hay xuống dòng
        if not raw.lstrip("({ ").startswith("#"):
            anded = False
        after_or_pipe, sep = sep in ("||", "|"), None
        pin = pinned[-1] if pinned else None
        kid = pin[3] if pin else {}
        # Danh sách kết thúc bằng `&` chạy nền ở shell con: phép gán trong nó không tới lệnh sau `&` (`D=x && a & rm $D`)
        listed = set() if lone else listed
        if BACKGROUND.search(seg):
            gone(listed)
        # Trong thân <<EOF, bản so mẫu thay bằng env lúc mở thân; bản đầy đủ (benign_delete đọc) chỉ thay biến có cùng giá trị
        # tại toán tử và lúc mở thân. Bản so mẫu thứ hai (plain2) thay như bash (expand_body).
        shown, values = pin[:2] if pin else (env, env)
        if pin:  # `\$` là `$` chữ, shell cha không thay: chỉ thay biến ở các mảnh giữa những `\$` lẻ
            full = "".join(x if k % 2 else expand(x, values) for k, x in enumerate(re.split(r"((?<!\\)(?:\\\\)*\\\$)", raw)))
        else:
            full = expand(raw, values)
        masked = re.sub(r"\0\d+\0", '""', seg)
        plain = expand(masked, shown)
        plain2 = expand_body(masked, pin[2], pin[3]) if pin else plain
        if shell_c:
            plain, plain2 = re.sub(r"[\"']", " ", plain), re.sub(r"[\"']", " ", plain2)
        # Phép gán trong một khâu của ống chạy ở shell con (khâu cuối có thể không, lastpipe), sau `||` có thể không chạy
        forget = after_or_pipe or parts[i + 1:i + 2] == ["|"]
        sure = True
        if pure and not mark_only:
            # Đoạn đã che nháy, bỏ comment cuối; mã của đoạn bỏ comment, nháy và `\`
            stmt = re.sub(r"\s*\0(\d+)\0\s*$", lambda m: "" if unkeep(m).startswith("#") else m[0], seg)
            code = re.sub(r"[\"'\\]", "", re.sub(r"\0(\d+)\0", lambda m: "" if unkeep(m).startswith("#") else unkeep(m), seg))
            cont = i >= 2 and bool(re.search(r"(?<!\\)(?:\\\\)*\\$", parts[i - 2]))  # `echo a\; D=x`: `;` là chữ
            sure = (lone and not commented and not cont and not ifs_dirty and kw == 0 and par == 0
                    and parts[i + 1:i + 2] != ["|"] and not re.search(r"[(){}&]", stmt) and bool(PURE_STMT.match(stmt)))
            if "(" in stmt or "function" in stmt:
                for f1, f2 in FUNC_DEF.findall(stmt):
                    funcs.add(f1 or f2)
            words = [w for w in re.split(r"[\s();&|<>`]+", code) if w]
            # Hàm trùng tên lệnh của phép gán thuần (`export() {`), hay lệnh đầu đoạn qua biến khi đã có hàm (`$F`): có thể
            # là lời gọi hàm
            sure = sure and not (funcs & set(words[:1])) and not (funcs and words[:1] and re.search(r"[$`]", words[0]))
            if not commented:
                opened = COMPOUND_OPEN.findall(stmt)
                kw += len(opened)
                case += opened.count("case")
                if COMPOUND_CLOSE.match(stmt) and not cont:  # `echo a\; fi`: `fi` là chữ, không đóng lệnh ghép
                    kw = max(kw - 1, 0)
                    case = max(case - stmt.startswith("esac"), 0)
                # Trong case, `)` có thể là của mẫu (`a)`): không trừ, chỉ làm biến thành không biết lâu hơn
                par = max(par + stmt.count("(") - (0 if case else stmt.count(")")), 0)
            toks = [t for t in re.split(r"[\s(){};&|<>!`]+", code) if t]
            if re.search(r"(?<![\w$])(?<!\$\{)IFS(?!\w)", code):
                ifs_dirty = True
            called = funcs & (set(toks) | set(words)) or (funcs and words[:1] and re.search(r"[$`]", words[0]))
            if ifs_dirty or (not sure and called):
                for x in [env, kid] + (saved if ifs_dirty else []) + [y for p in pinned if p for y in p]:
                    own(x, not ifs_dirty)
                    x.clear()  # sau IFS cả env đã chụp (thân heredoc, phạm vi lồng) cũng thành không biết
            elif not sure:
                drop = set(re.findall(r"\$\{#?([A-Za-z_]\w*):?=", code))
                flags = list(itertools.takewhile(lambda t: t.startswith("-"), toks[1:]))
                if not (toks[:1] == ["unset"] and any("f" in t for t in flags)):  # `unset -f D` chỉ bỏ hàm
                    named = bool(set(toks) & NAME_FLAGS)
                    for t in toks:
                        m = IDENT.match(t)
                        if m and (m.end() == len(t) or t[m.end()] in "=+["):
                            drop.add(m[0])
                        elif named and re.fullmatch(r"-[A-Za-z]+", t):
                            drop.update(t[k:] for k in range(1, len(t)))
                gone(drop)
        # `\` lẻ cuối đoạn thoát ký tự kế: dấu cách, tab mà strip đã cắt (CR, FF thì không: vẫn trong từ), hay dấu tách (`D=/tmp\;`)
        after = (parts[i][len(parts[i].rstrip()):] or "".join(parts[i + 1:i + 2]))[:1] if raw.endswith("\\") else ""
        ams = list(ASSIGN.finditer(raw + (after if after not in ("\r", "\f") else ""))) if sure else []
        # export, declare… thay biến trong mọi tham số trước khi gán (`export D=/tmp/w E=$D`: E là D cũ); `D=x E=$D` gán lần lượt
        decl = DECLARES.match(raw) if len(ams) > 1 else None
        old = {**{am[1]: "" for am in ams}, **values} if decl else values
        for am in reversed(ams) if decl and decl[1] == "readonly" else ams:  # readonly: lần gán đầu thắng
            name, val = am[1], word_value(am[2], old)
            if forget:
                gone([name])
            else:
                own(env)
                env[name] = kid[name] = val
        listed |= {am[1] for am in ams}
        if BACKGROUND_END.search(seg):
            gone(listed)
        if snapped:
            temp = {t[1]: word_value(t[2], values) for t in ASSIGN.finditer(op)}
            snap, pre = (pre, env, {**pre, **temp} if temp else pre), None  # các dict của snap chỉ bị đọc
        head, lead = full.lstrip("({ "), plain.lstrip("({ ")
        # Tên lấy từ bản đầy đủ đã bỏ ký tự nháy, tách cả ở redirection: `read D<<</etc`, `printf -v "D"`, `unset 'D'`.
        # Cờ -f của unset chỉ tìm ngoài nháy và comment: `unset D # -f` vẫn làm D rỗng.
        words = set(re.split(r"[\s(){}!<>;&|]+", re.sub(r"[\"']", "", full)))
        if EVAL.search(lead):
            own(env)
            env.clear()
            kid.clear()
        elif words & SETS_NAMES or (words & {"printf", "wait"} and any(w[:2] in ("-v", "-p") for w in words)):
            gone(words | {w[2:] for w in words if w[:2] in ("-v", "-p")})  # `printf -vD`: tên dính cờ
        elif "unset" in words and not any(w[:1] == "-" and "f" in w for w in re.split(r"[\s(){}!]+", plain)):
            own(env)
            env.update(dict.fromkeys(filter(IDENT.fullmatch, words), ""))
            kid.update(dict.fromkeys(filter(IDENT.fullmatch, words), ""))
        m = CD.match(head)
        if m and m.group(2).strip().strip("\"'") not in ("-", ""):
            target = m.group(2).strip().strip("\"'")
            # Chỉ tin đích một token, không mở bằng `-` (kể cả "-L") hay `+` (pushd +1 xoay ngăn xếp), không còn `$` hay backtick
            # sau khi thay biến đã biết, không có `..` (kể cả .'.', .\.), cd không ngay sau `||` (`(a || cd x) && rm` bỏ qua
            # cd khi a thành công) hay `|` (cd chạy ở shell con của ống): còn lại không biết thư mục
            if CD_WORD.match(lead) and not after_or_pipe and not commented and not target.startswith(("-", "+")) \
                    and not re.search(r"[$`]", target) and ".." not in re.sub(r"[\"'\\]", "", target):
                ctx = target if is_absolute(target) else (ctx + "/" + target)
            else:
                ctx = ""
        elif m or full[:1] in "({" or re.match(r"^(cd|popd|pop-location|pushd|set-location|sl)\s*(-\s*)?$", head, re.IGNORECASE):
            ctx = ""  # cd không tham số, cd - (kể cả "-"), popd, subshell: không còn biết thư mục
        if CHDIR.search(lead[len(m.group(1)):] if m else lead):
            ctx = ""  # đổi thư mục không ở dạng cd đơn đầu đoạn: không biết thư mục
        # Từ có nháy hay `\` (tách theo khoảng trắng ngoài nháy: `c"d"` là một từ) mà bỏ nháy và `\` đi thì thành tên lệnh
        # đổi thư mục (`"cd"`, `'cd'`, `c\d`, `$'cd'`, `"."` đầu đoạn): bash vẫn chạy lệnh đó, CHDIR (bản che nháy) không thấy.
        # Từ có `$'…'` chứa `\` (escape ANSI-C: `$'\x63d'` là cd) thì không biết tên lệnh.
        for k, word in enumerate(seg.lstrip("({ ").split()):
            word = re.sub(r"\0(\d+)\0", unkeep, word)
            name = re.sub(r"\$?[\"']|\\", "", word)
            if name != word and (re.fullmatch(CHDIR_NAMES, name, re.IGNORECASE) or (name == "." and k == 0)
                                 or re.search(r"\$'[^']*\\", word)):
                ctx = ""
        if BACKGROUND.search(seg):
            ctx = ""  # `cd x && a & b`: cả `cd x && a` chạy nền ở shell con, b chạy ở thư mục cũ
        if plain2 != plain and CHDIR.search(plain2.lstrip("({ ")):
            ctx = ""  # thân <<EOF: tên lệnh qua biến là cd (`$C /`, `\$C /`): không biết thư mục
        if not mark_only:
            if plain2 != plain:  # đoạn phụ đứng trước: out[-1] (LOCAL_SHELL đọc ở dấu mở thân) vẫn là đoạn như cũ
                out.append((plain2, full, ctx, "$" in raw))
            out.append((plain, full, ctx, "$" in raw))
            # bản ứng viên (candidates): suspicious_labels so sau đoạn gốc; budget[0] là số byte còn được sinh cho bản ứng
            # viên thật, budget[1] cho bản `-rf` của tên không biết ở vị trí cờ của rm (unknown_flags).
            if cand and "$" in raw:
                cands, extra, budget = cand
                for k, cs in enumerate((cands, unknown_flags(raw, cands))):
                    n = budget[k] // (len(seg) + len(raw) + 1)
                    if not cs or n <= 0:
                        continue
                    vs = variants(seg, raw, store, cs, n, budget[k])
                    budget[k] -= sum(len(vp) + len(vf) for vp, vf in vs)
                    extra += [(re.sub(r"[\"']", " ", vp) if shell_c else vp, vf, ctx, True) for vp, vf in vs]
        if re.search(r"[)}]", seg):
            ctx = ""  # subshell, nhóm hay $( ) vừa đóng: thư mục cd bên trong không còn áp dụng
        for mark in re.findall("[" + OPEN + OPEN_RAW + CLOSE + NOT_LAST + "]", raw):
            if mark == CLOSE:  # biến chỉ gán trong thân là rỗng ở shell cha, biến có từ trước lấy lại giá trị đã chụp
                # Thân không đổi env (vẫn là env đã chụp), hay không thêm tên nào (cùng tên, cùng thứ tự): kết quả chính là
                # env đã chụp, khỏi dựng lại
                back = saved.pop() if saved else {}
                ctx, env, inherit = "", back if back is env or list(back) == list(env) else \
                    {**dict.fromkeys(env, ""), **back}, False
                if pinned:
                    pinned.pop()
            elif mark == NOT_LAST:
                inherit = False
            else:  # thân chạy ở shell con: thừa hưởng thư mục nếu là shell cục bộ, biến gán trong thân không ra ngoài
                saved = saved + [env]
                # Phạm vi lồng trong thân <<EOF vẫn theo giá trị của shell cha ngoài cùng, với bản chép env của shell con. Bộ ba
                # đầu của pinned chỉ bị đọc (và bị xoá cả khi IFS đổi), nên dùng chung được: env tại toán tử bằng env lúc mở thân
                # (thường gặp) thì bản lọc theo giá trị chính là bản chép của env tại toán tử, khỏi so từng biến.
                at, top = snap[0] if snap else env, pinned[-1] if pinned else None
                if mark == OPEN and blank:
                    pinned.append(({}, {}, {}, {}))
                elif top:
                    pinned.append(top[:3] + (dict(top[3]),))
                elif mark == OPEN:
                    same = dict(at) if at is env or at == env else {k: v for k, v in at.items() if env.get(k) == v}
                    pinned.append((same, same, same, dict(snap[2] if snap else env)) if len(same) == len(at) == len(env) else
                                  (dict(env), same, dict(at), dict(snap[2] if snap else env)))
                else:
                    pinned.append(None)
                if mark == OPEN_RAW:
                    env = dict.fromkeys(env, "")
                snap = snap if mark == OPEN_RAW else None  # SNAP có thể đứng trước thân -c gỡ ra sau toán tử
                inherit = bool(out and LOCAL_SHELL.match(out[-1][0]))
    return out


def is_absolute(p):
    return bool(re.match(r"^([/\\~]|[A-Za-z]:|\$home\b|\$env:|%)", p, re.IGNORECASE))


def under_temp(p):
    low = p.replace("\\", "/").lower()
    temps = ["/tmp/", "/var/tmp/", "%temp%", "%tmp%", "$env:temp", "$env:tmp", "/appdata/local/temp/"]
    for v in ("TMPDIR", "TEMP", "TMP"):
        if os.environ.get(v):
            temps.append(os.environ[v].replace("\\", "/").lower().rstrip("/") + "/")
    return any(t in low + "/" for t in temps)


def benign_path(p):
    parts = [x.lower() for x in re.split(r"[\\/]+", p) if x]
    return under_temp(p) or any(x in BENIGN_NAMES for x in parts)


def agent_worktree(p):
    """p là đường ghi trọn trong worktree tạm của subagent, sau agent-<hex> không có thành phần `.`
    (`..` ở đâu cũng bị benign_delete chặn trước)."""
    m = AGENT_WORKTREE.search(p)
    return bool(m) and "." not in re.split(r"[\\/]", m.group(1))


def brace_alts(t):
    """Các đích bash bung từ brace `{a,b}` trong t (nhiều nhóm, nhóm lồng bung từ trong ra); [t] khi không có nhóm có dấu
    phẩy; None khi không biết (dãy `{a..b}`, quá 64 đích, quá 8 lượt)."""
    out = [t]
    for _ in range(8):
        nxt, changed = [], False
        for x in out:
            m = next((g for g in re.finditer(r"\{([^{}]*)\}", x) if "," in g[1] or ".." in g[1]), None)
            if not m:
                nxt.append(x)
                continue
            if ".." in m[1]:
                return None
            changed = True
            nxt += [x[:m.start()] + alt + x[m.end():] for alt in m[1].split(",")]
        out = nxt
        if len(out) > 64:
            return None
        if not changed:
            return out
    return None


def shlex_quote(x):
    return "'" + x.replace("'", "'\\''") + "'" if x else "''"


def benign_delete(full, ctx, worktree=True, tool="Bash", nested_sh=False, tok=None, ps_comma=True, ps_sq=True):
    """worktree=False: không nhận đích trong worktree agent (đích thật có thể khác đích ghi).
    nested_sh: đoạn PowerShell nằm trong thân `bash -c '…'` hay chạy bởi wsl: văn bản bash, nên chỉ vô hại khi cả PS_TOKEN
    lẫn TOKEN đều thấy vô hại (reviewer PR #110 lần bốn, năm).
    ps_comma=False: đoạn nằm trong thân bash (here-string qua ống vào shell), dấu phẩy là chữ, không tách mảng.
    ps_sq=False: đoạn nằm trong phần nguyên văn sau `--%`, không gộp `''` của nháy đơn."""
    if tok is None:
        if tool == "PowerShell" and nested_sh:
            return (benign_delete(full, ctx, worktree, tool, nested_sh, tok=PS_TOKEN, ps_comma=ps_comma, ps_sq=ps_sq)
                    and benign_delete(full, ctx, worktree, tool, nested_sh, tok=TOKEN, ps_comma=ps_comma, ps_sq=ps_sq))
        tok = PS_TOKEN if tool == "PowerShell" else TOKEN
    # Biến hay lệnh lồng chưa thay được có thể chứa `..`, đường tuyệt đối hay khoảng trắng (tách thành đích khác, kể cả từ
    # token trông như cờ: `-$X`), dù đứng sau thư mục tạm hay tên lành.
    if re.search(r"[$`]", full):
        return False
    raw = tok.findall(full)
    toks = [t.strip("\"'") for t in raw]
    if any(re.split(r"[\\/]", t)[-1].lower() == "xargs" for t in toks):
        return False  # đích đọc từ stdin: không biết
    wsl = False
    while toks and toks[0].lower() in ("sudo", "doas", "wsl", "command", "builtin"):
        wsl = wsl or toks[0].lower() == "wsl"
        toks = toks[1:]
    cmd_style = bool(toks) and toks[0].lower() in ("rd", "del", "erase", "rmdir")  # /s /q là cờ của cmd
    args = toks[1:]
    if not [t for t in args if t and not t.startswith("-") and not (cmd_style and CMD_FLAG.match(t))]:
        return False  # ngoài cờ không thấy đích nào thì không biết lệnh xoá gì
    end = args.index("--") if "--" in args else len(args)  # sau `--` đầu tiên mọi token là đích, kể cả token mở bằng `-`
    targets = [t for t in args[:end] if t and not t.startswith("-") and not (cmd_style and CMD_FLAG.match(t))]
    targets += [t for t in args[end + 1:] if t]
    if tool == "PowerShell" and tok is PS_TOKEN and not wsl and not nested_sh and ps_comma:
        # Dấu phẩy ngoài nháy ở chế độ đối số tạo mảng: `Remove-Item -Recurse C:\temp\x,C:\src` xoá cả C:\src. Xét
        # thêm từng phần tử cạnh cả từ (chỉ thêm nghi ngờ). Thân bash -c, wsl: phẩy là chữ.
        seen = set(targets)  # tra trong set: list targets dài thêm, tra trong nó là bậc hai (reviewer PR #127)
        for r in raw[len(raw) - len(args):]:
            if PS_PCT_TOK.match(r):
                break  # stop-parsing: phần sau chuyển nguyên văn cho lệnh native, phẩy là chữ (reviewer PR #127 vòng ba)
            # `{` trong từ: brace bash đã bung ở dưới (PowerShell có thể đọc `{x,y}` là scriptblock).
            parts = PS_COMMA_ITEM.findall(r) if "," in r and "{" not in r else []
            if (len(parts) > 1 or (parts and parts[0] != r)) and r.strip("\"'") in seen:
                more = [x.strip("\"'") for x in parts if x.strip("\"'")]
                targets += more
                seen.update(more)
    if tool == "PowerShell" and tok is PS_TOKEN and not wsl and not nested_sh and ps_sq:
        # `''` trong nháy đơn là một nháy chữ: `Remove-Item -Recurse 'build''dist'` xoá build'dist, PS_TOKEN tách thành hai
        # đích lành. Xét thêm cả chuỗi đã gộp cạnh các đích (chỉ thêm nghi ngờ).
        targets += [m.group(1)[1:-1].replace("''", "'") for m in PS_SQ_WORD.finditer(full)
                    if m.group(1) and (m.start() == 0 or full[m.start() - 1].isspace() or full[m.start() - 1] == ",")]
    # rm của BSD/macOS (getopt POSIX, không hoán vị) thôi nhận cờ ở toán hạng đầu tiên: mọi token sau đó là đích, kể cả
    # `-x` và `--`. Lấy hợp với cách đọc GNU ở trên. Không áp cho cmd và PowerShell (`rm x -Recurse` là Remove-Item), trừ qua wsl.
    if not cmd_style and (tool != "PowerShell" or wsl):
        i = 0
        while i < len(args) and args[i].startswith("-") and args[i] not in ("-", "--"):
            i += 1
        if args[i:i + 1] != ["--"]:  # `--` trước toán hạng đầu: đích là các token sau nó, như cách đọc GNU
            targets += [t for t in args[i:] if t]
    worktree = worktree and not any(PS_NAMED.match(t) for t in toks)
    for t in targets:
        u = re.sub(r"\\(.)|[\"']", r"\1", t)  # bỏ nháy và `\` như bash: `.'.'`, `.\.` là `..`
        if ".." in re.split(r"[\\/]+", t) or ".." in re.split(r"[\\/]+", u):
            return False
        if worktree and agent_worktree(t):
            continue
        if t.endswith("/"):
            return False  # rm đi theo symlink ở thành phần cuối: xoá nội dung thư mục mà link trỏ tới, tên nào cũng vậy
        if "{" in t:
            # Brace bash bung trước khi rm chạy: `{/tmp/a,/}` có /tmp/ mà vẫn xoá / (2.8). Bung các nhóm `{a,b}` (cả lồng)
            # rồi xét từng đích. Không biết (không vô hại): dãy `{a..b}`, quá 64 đích, nháy hay `\` trong đích (bash bỏ
            # chúng, `}` trong nháy là chữ; reviewer: `node_modules{\x,}` là node_modulesx), hay còn `{…,…}` không bung được.
            alts = brace_alts(t)
            if alts is None or re.search(r"[\\\"']", t) or (alts == [t] and re.search(r"\{[^}]*,", t)):
                return False
            if alts != [t]:
                # `--`: đích mở bằng `-` sau bung (`{-src,/tmp/a}` sau `--`) vẫn là đích.
                if not benign_delete("rm -- " + " ".join(shlex_quote(x) for x in alts), ctx, worktree, tool, tok=tok,
                                     ps_comma=ps_comma, ps_sq=ps_sq):
                    return False
                continue
        if benign_path(t):
            continue
        # Chỉ tin thư mục cd khi đích chắc là tương đối và ở trong thư mục đó. Brace, extglob (`{a,/}`, `+(.)`; biến, lệnh lồng
        # đã loại ở đầu hàm): bash thay trước khi rm chạy, có thể thành đường tuyệt đối hay có `..`. Glob khớp được `..` ở
        # bash < 5.2 (chưa có globskipdots): `?`, `[` ở bất kỳ đâu, hay thành phần mở bằng `.` có `*` (`.?/.?/home`,
        # `.[.]/src`, `.*/src`); `*.o` vẫn tin được.
        rel = not is_absolute(t) and not is_absolute(u) and not re.search(r"[$`{(?\[]", t) \
            and not any(x.startswith(".") and "*" in x for x in re.split(r"[\\/]+", u))
        if rel and ctx and benign_path(ctx):
            continue
        return False
    return True


def as_rm(label, full, ctx):
    """(lệnh rm, thư mục) xoá đúng những đích mà đoạn `find … -delete` hay `git worktree remove` full xoá, để benign_delete
    xét; None khi không biết đích."""
    toks = TOKEN.findall(TAIL_REDIRECT.sub("", full))
    names = [t.strip("\"'") for t in toks]
    if label == FIND_LABEL:
        i = next((i for i, t in enumerate(names) if re.split(r"[\\/]", t)[-1].lower() == "find"), None)
        if i is None or "-L" in names or "-follow" in names:  # đi theo symlink: đích thật ở ngoài đường đã ghi
            return None
        rest = itertools.dropwhile(lambda t: t in ("-H", "-P"), toks[i + 1:])
        paths = list(itertools.takewhile(lambda t: t[0] not in "-(!\\", rest)) or ["."]
    else:
        i = next((i for i, t in enumerate(names) if t == "remove"), len(names))
        paths = [t for t in toks[i + 1:] if not t.startswith("-")]
        ctx = "" if "-C" in names[:i] else ctx
    return ("rm -rf -- " + " ".join(paths), ctx) if paths else None


def reading_combos(cmd, tool="Bash"):
    """Các cách đọc (tick, unwrap, blank, pure) mà suspicious_labels đọc rồi hợp nhãn. Mỗi chiều chỉ đọc khi lệnh có cấu trúc mà
    nó đọc khác đi. Đo ngày 25/12/2026: bỏ một giá trị nào cũng làm mục A sót lệnh nguy của oracle hay ca trong
    test-audit.sh."""
    bash = tool != "PowerShell"  # backtick của PowerShell là ký tự thoát
    ticks = [1] + [2] * (bash and "`" in cmd) + [3] * (bash and "<<" in cmd and ("`" in cmd or "$(" in cmd))
    combos = [(tick, True, False, pure) for tick in ticks for pure in ((False, True) if "$" in cmd else (False,))]
    if SHELL_C.search(cmd) or SHELL_C_BODY.search(cmd):
        combos += [(1, False, False, pure) for pure in ((False, True) if "$" in cmd else (False,))]
    if "$" in cmd and re.search(r"<<-?\s*[A-Za-z_]", cmd):
        combos.append((1, True, True, False))
    return combos


def read_labels(cmd, patterns, tool="Bash"):
    labels = []
    ifs = bool(re.search(r"\bIFS\b", cmd))  # IFS khác: giá trị của biến bị tách thành đích khác
    # PowerShell: đoạn nằm trong thân shell lồng (ShBodies), trong here-string đưa vào shell (hs) hay sau `--%` (pct) là văn bản
    # bash. Mỗi vùng chỉ tra 64 lần; hết thì coi mọi đoạn như trong đó (chỉ thêm nhãn).
    ps = tool == "PowerShell"
    sh = ShBodies(cmd) if ps else None
    pct = ps_pct_regions(cmd) if ps and "--%" in cmd else []
    hs = (ps_sh_herestrings(cmd) if "@" in cmd else []) + pct if ps else []
    left = {",": 64, "''": 64}

    def inside(full, mark, regions):  # full có mark (dấu phẩy, `''`) và nằm trong một vùng
        if not regions or mark not in full:
            return False
        left[mark] -= 1
        return left[mark] < 0 or any(full in b for b in regions)
    # Các cách đọc của reading_combos, hợp nhãn. Bản ứng viên chỉ từ cách đọc tick=1 không blank, không pure; ứng viên lấy từ
    # chuỗi của chính cách đọc đó (thân dữ liệu đã bỏ) và so sau mọi đoạn gốc.
    texts, segs, extra, budget = {}, [], [], [VARIANT_BUDGET(len(cmd))] * 2
    for tick, unwrap, blank, pure in reading_combos(cmd, tool):
        if (tick, unwrap) not in texts:
            texts[tick, unwrap] = shell_text(cmd, tool, tick, unwrap)
        body = texts[tick, unwrap]
        cand = CANDIDATES and "$" in cmd and tick == 1 and unwrap and not (blank or pure)
        segs += segments(body, tool, tick, blank, pure, (candidates(body), extra, budget) if cand else None)
        # `"$(…)"` trong thân -c hay thân heredoc vừa gỡ ra (ở ngoài thì rewrites đã đọc)
        if unwrap and not blank and '"' in body and "$(" in body and (OPEN in body or OPEN_RAW in body):
            parts = [(p, dq_subst(p)) for p in MARKS.split(body)]
            segs += segments("".join(p if p == q else shell_text(q, tool, tick) for p, q in parts), tool, tick, blank, pure)
    segs += extra
    # Chuỗi nháy kép có `\\` + xuống dòng thường là lệnh đưa cho một lệnh bọc mà audit không biết (`heroku run "rails db:drop \\⏎
    # --trace"`): đọc thêm bản không nối dòng trong nháy kép, QUOTED_XB không che chuỗi như thế.
    if not ps and DQ_CONT.search(cmd):
        body = join_lines(snap_to_end(keep_shell_heredocs(cmd)), dq=False)
        segs += [x for pure in (False, True) for x in segments(body, tool, 1, False, pure)]
    # PowerShell: đọc thêm bản viết lại thân -c theo nháy PowerShell (ps_rewrite), chỉ các cách đọc gỡ thân: cách đọc bỏ mọi nháy
    # làm chữ trong echo của thân thành lệnh.
    for cmd2 in {ps_rewrite(cmd, False): 0, ps_rewrite(cmd, True): 0} if ps else ():
        for tick, unwrap, blank, pure in reading_combos(cmd2, tool) if cmd2 != cmd else ():
            if unwrap:
                segs += segments(shell_text(cmd2, tool, tick), tool, tick, blank, pure)
    done = set()
    for seg in segs:
        if seg in done:
            continue
        done.add(seg)
        plain, full, ctx, subst = seg
        for rx, label in patterns:
            if label in labels or not re.search(rx, plain, re.IGNORECASE):
                continue
            # Đích worktree có được nhờ thay biến thì không tin: gán tạm `D=x lệnh` không đổi biến của shell mà ASSIGN vẫn ghi.
            if label == "xoá đệ quy" and benign_delete(
                    full, ctx, worktree=not (subst or ifs), tool=tool, nested_sh=ps and bool(WSL_SEG.match(full) or sh.contains(full)),
                    ps_comma=not inside(full, ",", hs), ps_sq=not inside(full, "''", pct)):
                continue
            rm = as_rm(label, full, ctx) if label in (FIND_LABEL, WORKTREE_LABEL) else None
            if rm and benign_delete(*rm, worktree=not (subst or ifs)):
                continue
            if label == "xoá nhánh local (-D)" and AGENT_BRANCH_DELETE.search(TAIL_REDIRECT.sub("", full)):
                continue
            labels.append(label)
    if SQL_LABEL not in labels and SQL_DESTROY.search(cmd) and any(SQL_CLIENT.search(seg[0]) for seg in done):
        labels.append(SQL_LABEL)
    for plain, full, _ctx, _subst in done if GH_API_METHOD.search(cmd) else ():
        methods = {m.upper() for m in GH_API_METHOD.findall(full)} if GH_API.search(plain) else set()
        if "DELETE" in methods or ("PUT" in methods and GH_API_MERGE.search(full)):
            labels.append("gh api xoá / merge PR")
            break
    return labels


# Các bước viết lại của rewrites, theo thứ tự (bước sau đọc được kết quả của bước trước), kèm chữ phải có trong lệnh thì bước đó
# mới có gì để viết lại.
SH_STEPS = tuple((f, re.compile(gate, re.IGNORECASE)) for f, gate in (
    (case_arm, "case"), (quoted_cmd, r"['\"\\]"), (find_exec, "-exec|-ok"), (su_c, "su|runuser|sg|script"), (watch_c, "watch|sg"), (ssh_cmd, "ssh"),
    (distro_run, _DISTROS), (other_sh, "sh|nu"), (pipe_sh_path, r"\|"), (source_sub, r"(?:\.|source)[ \t]"), (pipe_group, r"\|"),
    (dq_subst, r"\$\(")))  # sau cùng: su_c, ssh_cmd nhận `"$(…)"` nguyên từ ở giữa lệnh (`su "$(id -un)" -c`)
PS_STEPS = ((ps_eq_split, re.compile("=")), *(x for x in SH_STEPS if x[0] in (distro_run, other_sh)),
            (ps_quoted_flags, re.compile("['\"]")), *(x for x in SH_STEPS if x[0] in (su_c, watch_c, ssh_cmd, pipe_sh_path, dq_subst)))


PS_CONT = re.compile(r"(?<!`)((?:``)*)`\r?\n")  # backtick lẻ cuối dòng: nối dòng
PS_PIPE_CALL = re.compile(r"\|\s*&(?=[ \t]*[\w'\"])")  # `| & bash`: toán tử gọi sau ống
PS_BLOCK = re.compile(r"<#|@(['\"])[ \t]*\r?\n")  # mở chú thích khối hay here-string


def ps_joined(cmd):
    """Lệnh PowerShell đã nối dòng (backtick cuối dòng) và bỏ toán tử gọi sau ống. Chỉ để đọc thêm: trong here-string đưa vào bash,
    backtick cuối dòng là của bash, nên bản gốc vẫn phải được đọc."""
    return PS_PIPE_CALL.sub("| ", PS_CONT.sub(r"\1 ", cmd))


def ps_no_blocks(cmd):
    """Lệnh PowerShell với mỗi chú thích khối `<# … #>` thành khoảng trắng, mỗi here-string thành `''`: nháy lẻ trong đó không che
    lệnh phía sau. Chỉ để đọc thêm: thân here-string có thể tới shell."""
    out, i, pos, open_ended = [], 0, 0, set()
    while m := PS_BLOCK.search(cmd, pos):
        q = m.group(1)
        end = "\n" + q + "@" if q else "#>"
        # `\n` ngay sau `@'` cũng là đầu dòng kết thúc của here-string rỗng
        k = -1 if end in open_ended else cmd.find(end, m.end() - 1 if q else m.end())
        if k < 0:
            open_ended.add(end)  # không còn dấu đóng nào phía sau: khỏi tìm lại (tuyến tính)
            pos = m.end()
            continue
        out += [cmd[i:m.start()], "''" if q else " "]
        i = pos = k + len(end)
    return "".join(out) + cmd[i:]


# Cách xoá cả thư mục trên Windows mà không có chữ `Remove-Item -Recurse`. Các mẫu PS_* so trên bản đã che nội dung nháy và chú
# thích (ps_mask); mỗi mẫu ăn trọn đoạn nó xét hay dừng ở dấu mở kế tiếp nên không quét lại (tuyến tính).
PS_DEL = r"(?:remove-item|ri|rm|del|erase|rd|rmdir)(?![\w.-])"
PS_LS = r"(?:get-childitem|gci|dir|ls)"
PS_ARG = r"([^()]*(?:\([^()]*(?:\([^()]*\)[^()]*)*\)[^()]*)*)"  # đối số có ngoặc lồng hai tầng
PS_CODE_BLOCK = r"\{(?:[^{}]|\{[^{}]*\})*\}"
PS_OPAQUE = re.compile(r"'[^']*'|\"[^\"]*\"|(?<![^\s;|&(){}])#[^\n]*")
PS_NET_DELETE = re.compile(r"\[(?:System\.)?IO\.Directory\]::Delete\(" + PS_ARG + r"\)", re.IGNORECASE)
PS_NET_TRUE = re.compile(r",\s*(?:\$true|1)\s*\Z", re.IGNORECASE)
PS_ITEM_DELETE = re.compile(r"(?:\(\s*(?:get-item|gi|" + PS_LS + r")\s" + PS_ARG + r"\)|(\$\w+(?:\.\w+)*))\.Delete\(\s*\$true\s*\)", re.IGNORECASE)
PS_LIST = re.compile(r"(?<![\w.$-])" + PS_LS + r"(?=\s)((?:\|\s*|" + PS_CODE_BLOCK + r"|[^\n;|{])*)", re.IGNORECASE)
PS_LIST_DEL = re.compile(r"\s*" + PS_DEL + r"|\s*(?:%|foreach(?:-object)?)(?=[\s{])[^{]*\{(?:[^{};\n]*[{};\n])*?[ \t]*" + PS_DEL, re.IGNORECASE)
PS_FOREACH = re.compile(r"(?<![\w.$-])foreach\s*\(\s*\$\w+\s+in\s+(?:\(\s*)?" + PS_LS + r"(\s[^()]*)\)+\s*(" + PS_CODE_BLOCK + ")", re.IGNORECASE)
PS_BLOCK_DEL = re.compile(r"[{};|\n][ \t]*" + PS_DEL, re.IGNORECASE)
PS_RECURSE = re.compile(r"\s-r(?:e(?:c(?:u(?:r(?:se?)?)?)?)?)?(?![\w-])", re.IGNORECASE)
PS_LIST_OPT = re.compile(r"\s-(?:filter|include|exclude|depth|attributes|erroraction|ea)\s+[^\s|,]+(?:\s*,\s*[^\s|,]+)*", re.IGNORECASE)
PS_IEX = re.compile(r"(?<![\w.$-])(?:iex|invoke-expression)\s+(?:-command\s+)?(?:'(\x01*)'|\"(\x01*)\")", re.IGNORECASE)
PS_TABLE = re.compile(r"\$(\w+)\s*=\s*@\{([^{}]*)\}")
PS_TABLE_RECURSE = re.compile(r"(?<!\w)recurse\s*=\s*(?:\$true|1)", re.IGNORECASE)
PS_TABLE_PATH = re.compile(r"(?<!\w)(?:literal)?path\s*=([^;\n]*)", re.IGNORECASE)
PS_SPLAT = re.compile(r"(?<![\w.$-])" + PS_DEL + r"(?=\s)([^\n;|]*)", re.IGNORECASE)
PS_NESTED = re.compile(r"(?<![\w.-])(?:powershell|pwsh)(?:\.exe)?(?:\s+-\w+(?:\s+\w+)?){0,12}\s+(?:'([^']*)'|\"((?:[^\"\\]|\\.)*)\")", re.IGNORECASE)
PS_NESTED_PS = re.compile(PS_NESTED.pattern.replace(r"[^\"\\]|\\.", r"[^\"\\`]|[\\`].|\"\"").replace("([^']*)", "((?:[^']|'')*)"),
                          re.IGNORECASE | re.DOTALL)  # gọi từ PowerShell
# Thân của cmd /c: chuỗi trong nháy có khoảng trắng là cả câu lệnh, không thì là các từ (kể cả từ trong nháy)
CMD_C = re.compile(r"(?<![\w.-])cmd(?:\.exe)?(?=\s+/)((?:\s+//?[a-z](?::\w+)?(?=\s))+)\s+"
                   r"(?:'([^'\s]*\s[^']*)'|\"(?=[^\"\s]*\s)((?:[^\"\\]|\\.)*)\"|((?:'[^']*'|\"[^\"]*\"|[^\n;&|'\"])*))", re.IGNORECASE)


def ps_mask(code):
    """code cùng độ dài, nội dung trong nháy thành \x01, chú thích dòng thành khoảng trắng."""
    return PS_OPAQUE.sub(lambda m: " " * len(m[0]) if m[0][0] == "#" else m[0][0] + "\x01" * (len(m[0]) - 2) + m[0][0], code)


def ps_unescape(body, quote):
    """Chữ của một chuỗi PowerShell: nháy đơn chỉ gấp đôi, nháy kép có thêm backtick (`` `$true `` là `$true`)."""
    body = body.replace(quote * 2, quote)
    return re.sub(r"`(.)", lambda m: "\n" if m[1] == "n" else m[1], body, flags=re.DOTALL) if quote == '"' else body


def ps_deletes(code):
    """Mã PowerShell với các cách xoá cả thư mục khác viết lại thành `Remove-Item -Recurse <đích>` (xem windows_deletes)."""
    def sub(rx, code, fn):  # như rx.sub, so trên bản che; fn(m, get) trả None thì giữ nguyên, get(i) là chữ gốc của nhóm i
        out, i, masked = [], 0, ps_mask(code)
        for m in rx.finditer(masked):
            new = fn(m, lambda g, m=m, c=code: c[m.start(g):m.end(g)] if m[g] is not None else "")
            if new is not None:
                out += [code[i:m.start()], new]
                i = m.end()
        return "".join(out) + code[i:]

    def target(args):
        return "Remove-Item -Recurse " + (PS_LIST_OPT.sub(" ", PS_RECURSE.sub(" ", args)).strip() or ".")

    def net(m, get):
        end = PS_NET_TRUE.search(m[1][-40:])
        return "Remove-Item -Recurse " + get(1)[:len(m[1]) - (len(m[1][-40:]) - end.start())].strip() if end else None

    def listing(m, get):
        first, *rest = m[1].split("|")
        rest = list(itertools.takewhile(str.strip, rest))  # `||`: lệnh sau không đọc ống
        found = PS_RECURSE.search(first) and any(PS_LIST_DEL.match(x) for x in rest)
        return target(get(1)[:len(first)]) if found else None

    def loop(m, get):
        return target(get(1)) if PS_RECURSE.search(m[1]) and PS_BLOCK_DEL.search(m[2]) else None

    def splat(m, get):
        name = next((x for x in re.findall(r"@(\w+)", m[1]) if x.lower() in tables), None)
        if name is None:
            return None
        words = re.sub(r"@\w+", " ", get(1))
        return f"Remove-Item -Recurse {tables[name.lower()]} {words}"

    code = sub(PS_IEX, code, lambda m, get: ps_unescape(get(1), "'") if m[1] is not None else ps_unescape(get(2), '"'))
    tables, few = {}, code.count("@") <= 64  # đích dài hay quá nhiều splat: coi như đích chưa biết, khỏi phình
    for m in PS_TABLE.finditer(ps_mask(code)):
        if PS_TABLE_RECURSE.search(m[2]):
            path = PS_TABLE_PATH.search(m[2])
            text = code[m.start(2) + path.start(1):m.start(2) + path.end(1)].strip() if path else ""
            tables[m[1].lower()] = text if not path or (few and len(text) <= 300) else "$" + m[1]
    if tables:
        code = sub(PS_SPLAT, code, splat)
    code = sub(PS_ITEM_DELETE, sub(PS_NET_DELETE, code, net), lambda m, get: "Remove-Item -Recurse " + (get(1) or get(2)).strip())
    return sub(PS_LIST, sub(PS_FOREACH, code, loop), listing)


def windows_deletes(cmd, tool):
    """Lệnh với các cách xoá cả thư mục khác của Windows viết lại thành `Remove-Item -Recurse <đích>`: `[IO.Directory]::Delete(x,
    $true)`, `(Get-Item x).Delete($true)`, `gci x -Recurse | ri`, `iex '…'`, splat có `Recurse = $true`; và `cmd //c '…'` của
    Git Bash thành thân của nó. Lệnh Bash: chỉ thân của `powershell -c '…'` là mã PowerShell. Chỉ để đọc thêm. Không tính
    `robocopy /MIR`: thường là đồng bộ, như `rsync --delete`."""
    def unescape(body):  # trong nháy kép của bash
        return re.sub(r"\\([$\"\\`])", r"\1", body)

    def cmd_c(m):
        if not re.search(r"/[ck]\b", m[1], re.IGNORECASE):
            return m[0]
        return re.sub(r"(?<=\s)//(?=\w(?:\s|$))", "/", m[2] or unescape(m[3] or "") or m[4] or "")

    def nested(m):
        if tool == "PowerShell":
            body = ps_unescape(m[1], "'") if m[1] is not None else ps_unescape(m[2], '"')
        else:
            body = m[1] if m[1] is not None else unescape(m[2])
        new = ps_deletes(body)
        return new if new != body else m[0]

    if tool != "PowerShell":
        return PS_NESTED.sub(nested, CMD_C.sub(cmd_c, cmd))
    return ps_deletes(PS_NESTED_PS.sub(nested, cmd))


def rewrites(cmd, tool):
    """Các bản viết lại của lệnh để đọc thêm: lệnh bọc, shell khác, launcher thành `bash -c '…'`, `| bash`, tên lệnh trần."""
    def chain(c, steps):
        for f, gate in steps:
            c = f(c) if gate.search(c) else c
        return c
    if tool == "PowerShell":
        out = []
        for c in dict.fromkeys((cmd, ps_joined(cmd), ps_joined(ps_no_blocks(cmd)))):
            b = ps_launcher_var(ps_launcher(c))
            q = ps_quoted_flags(b)
            out += [c, b, ps_quoted_flags(b, 0), q, ps_flag_norm(b), ps_flag_norm(q), chain(b, PS_STEPS)]
            out.append(chain(out[-1], PS_STEPS) if "$(" in c else c)  # lệnh bọc trong `"$(…)"` mà lượt đầu vừa mở ra
        out += [windows_deletes(c, tool) for c in (ps_joined(cmd), ps_joined(ps_no_blocks(cmd)))]
    else:
        out = [windows_deletes(cmd, tool)]
        for c in dict.fromkeys((cmd, backtick_sub(cmd) if "`" in cmd else cmd)):
            for _ in range(3):  # bước đầu chuỗi đọc được kết quả của bước cuối; hiếm khi còn đổi ở lượt ba
                out.append(c)
                c = chain(c, SH_STEPS)
            out.append(c)
            # Lệnh bọc trong thân -c (`bash -c 'su -c "…"'`, `ssh h "script -qc '…'"`): đọc riêng bản viết lại của thân
            for body in shell_c_bodies(c, live=True)[:32]:
                d = chain(chain(body, SH_STEPS), SH_STEPS)
                out += [d] if d != body else []
    return [c for c in dict.fromkeys(out) if c != cmd]


def suspicious_labels(cmd, patterns, tool="Bash"):
    labels = read_labels(cmd, patterns, tool)
    for c in rewrites(cmd, tool):
        labels += [x for x in read_labels(c, patterns, tool) if x not in labels]
    return labels


def texts_of(content):
    if isinstance(content, str):
        return [content]
    out = []
    if isinstance(content, list):
        for x in content:
            if isinstance(x, dict):
                if x.get("type") == "text":
                    out.append(x.get("text") or "")
                elif x.get("type") == "tool_result":
                    out += texts_of(x.get("content"))
            elif isinstance(x, str):
                out.append(x)
    return out


def user_rejected(e, c):
    """tool_result c (trong dòng e) là lần bạn bấm No ở hộp xin phép, có hay không kèm lời."""
    return e.get("toolUseResult") == "User rejected tool use" or bool(
        c.get("is_error") and " ".join(texts_of(c.get("content"))).strip().startswith(REJECT_PREFIX))


class Session:
    def __init__(self):
        self.calls = {}        # tool_use_id -> dict
        self.results = {}      # tool_use_id -> {"status", "rejected_by", "permission"}: ghép vào calls sau khi đọc hết file
        self.guard = {}        # tool_use_id -> {"asked": bool, "reason": str}
        self.hook_errors = {}  # khoá dòng -> dict
        self.stop_runs = {}    # khoá dòng -> ms
        self.stop_blocks = {}  # (khoá dòng, thứ tự trong dòng) -> "1/3"
        self.stop_releases = set()  # khoá dòng
        self.bad_lines = 0     # dòng JSON hỏng hay có phần sai hình dạng (phần đó bị bỏ, phần còn lại vẫn đọc)
        self.old_entries = set()  # khoá dòng
        self.events = {}       # mục I, J: khoá khử trùng -> dict {kind, ts, cwd, file, ...}
        self.file_state = {}   # trong file đang đọc: agent đã trả lời chưa, tool gọi gần nhất, kết luận gần nhất, dòng đang xét
        #                        và có lần từ chối lệnh shell nào chưa được agent trả lời hay bạn gõ lượt mới không (after_reject)


def agent_type(path):
    meta = path.with_name(path.name[: -len(".jsonl")] + ".meta.json")
    try:
        info = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return "subagent" if path.parent.name == "subagents" else "phiên chính"
    kind = info.get("agentType") if isinstance(info, dict) else None
    return kind if kind and isinstance(kind, str) else "subagent"


def ts_of(e):
    t = e.get("timestamp")
    if not isinstance(t, str):
        return None
    try:
        at = datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()
        datetime.fromtimestamp(at)  # giờ mà máy không đổi ra ngày được (năm 10000) coi như không có giờ
        return at
    except (ValueError, OverflowError, OSError):
        return None


def norm_path(p):
    p = str(p).replace("\\", "/").rstrip("/").lower()
    m = re.match(r"^/([a-z])(/|$)", p)
    return f"{m.group(1)}:{p[2:]}" if m else p


def well_formed(c, wire):
    """Một block trong message.content có hình dạng mà phần đọc dưới đây dùng được không."""
    if not isinstance(c, dict):
        return True
    if c.get("type") == "tool_result":
        return isinstance(c.get("tool_use_id"), str)
    if c.get("type") != "tool_use":
        return True
    if not isinstance(c.get("id"), str):
        return False
    inp = wire.get(c["id"]) or c.get("input") or {}
    return c.get("name") not in SHELL_TOOLS or (
        isinstance(inp, dict) and (inp.get("command") is None or isinstance(inp["command"], str)))


def drop_malformed(e):
    """Bỏ (tại chỗ) phần sai hình dạng của dòng phiên e, giữ phần còn lại. Trả về True nếu có bỏ gì."""
    bad = [k for k, want in (("cwd", str), ("timestamp", str), ("wireToolInputs", dict))
           if e.get(k) is not None and not isinstance(e[k], want)]
    for k in bad:
        del e[k]
    msg = e.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, list):
        msg["content"] = [c for c in content if well_formed(c, e.get("wireToolInputs") or {})]
        return bool(bad) or len(msg["content"]) != len(content)
    return bool(bad)


def parse(path, s, cutoff, only_under=None):
    """only_under: chỉ nhận lệnh có cwd nằm trong thư mục này (file của thư mục phiên khác, cùng tiền tố)."""
    who = agent_type(path)
    s.file_state = {"assistant": False, "doing": "", "tools": {}, "verdict": None, "after_reject": False}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            bad = True
            try:
                e = json.loads(line)
                if isinstance(e, dict):
                    bad = drop_malformed(e)
                    parse_entry(e, s, path, who, cutoff, only_under)
            except (ValueError, AttributeError, TypeError, KeyError, OverflowError, RecursionError):
                bad = True  # JSON hỏng, lồng quá sâu hoặc sai hình dạng: đếm, không làm hỏng cả lượt
            s.bad_lines += bad
    v = s.file_state["verdict"]
    role = who[len("agent-team:"):] if who.startswith("agent-team:") else who
    if v and role in ("verifier", "reviewer") and in_scope(v["entry"].get("cwd"), only_under):
        add_event(s, v["entry"], path, "verdict", agent=role, verdict=v["verdict"])


def in_scope(cwd, only_under):
    return only_under is None or (norm_path(cwd or "") + "/").startswith(only_under + "/")


def add_event(s, e, path, kind, **extra):
    if ts_of(e) is None:
        return  # không có giờ thì không xếp được vào tuần nào
    st = s.file_state
    if st.get("entry") is not e:
        st["entry"], st["emitted"] = e, collections.Counter()
    n = st["emitted"][kind]  # thứ tự trong dòng: một stop_hook_summary có thể có nhiều lần chặn
    st["emitted"][kind] += 1
    ev = dict(kind=kind, ts=e["timestamp"], cwd=e.get("cwd") or "", file=str(path), **extra)
    key = (e["uuid"], kind, n) if e.get("uuid") else (kind, ev["ts"], ev["cwd"], tuple(sorted(extra.items())), n)
    # Một dòng phiên có thể nằm ở nhiều file (bản chép khi worker khởi động lại hay resume, có khi ghi cwd mới):
    # đếm một lần. Bản đọc sau ghi đè, như s.calls ở mục A–H, để cả báo cáo quy dòng đó về cùng một cwd.
    s.events[key] = ev


# Bí mật bị che khi in báo cáo (redact). Giá trị: chuỗi trong nháy (nháy mà sau nó là khoảng trắng hay toán tử là nháy đóng của
# chuỗi bao ngoài, như `grep "X_TOKEN=" f`), hay một từ. Giá trị chỉ là biến hay `$(…)` thì để nguyên: không phải bí mật.
_SECRET_NAME = r"(?<![\w-])[\w-]*(?:password|passwd|passphrase|token|secret|api[ _-]?key|[A-Za-z0-9][_-](?:key|pass|pwd))"
_SECRET_EQ = r"=(?:[ \t]+(?=[\"']))?|[ \t]+=[ \t]*"
_SECRET_OPEN = r"(?![\s;&|)]|$)"
_SECRET_VALUE = (r"(?!\\?\"?\$(?:\(|(?:\w+|\{\w+\})\\?[\"']?(?![^\s;&|)])))"
                 r"(?:\\\"" + _SECRET_OPEN + r"[^\"]*\"|\"" + _SECRET_OPEN + r"(?:[^\"\\]|\\[\s\S])*\"?|'" + _SECRET_OPEN + r"[^']*'?"
                 r"|(?:\\.|[^\s;&|()<>\"'`\\]))(?:\\.|[^\s;&|()<>\"'`\\]|\"[^\"\s;]*\"|'[^'\s;]*')*")
_VAR_ONLY = r"\$(?:\w+|\{\w+\})(?![^\s\"'\\])"


def _in_command(names, rx):
    """(regex, hàm thay): che bằng rx chỉ trong đoạn lệnh (tới `;|&` ngoài nháy hay hết dòng) sau tên lệnh names: cờ ngắn như -p, -u
    là chuyện khác ở lệnh khác."""
    flag = re.compile(rx, re.IGNORECASE)
    return (r"\b(?:" + names + r")\b(?:\\[\s\S]|\"(?:[^\"\\]|\\[\s\S])*\"|'[^']*'|[^\n\\;|&\"'])*", lambda m: flag.sub(r"\1***", m[0]))


_CURL_USER = r"(?<!\S)(?:(?-i:-[A-Za-z]{0,8}?u)[ \t]*|--(?:proxy-)?user[ \t=]+)"
SECRETS = [(re.compile(rx, re.IGNORECASE), to) for rx, to in (
    (r"(-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----)[\s\S]*?(-----END|\Z)", r"\1***\2"),
    (r"(\w://[^\s/:@'\"]*:)(?!\$\{?\w+\}?@)[^\s/@'\"]+(?=@)", r"\1***"),
    (r"\b(bearer[ \t]+)[\w.~+/=:-]+", r"\1***"),
    # Header Authorization: có khoảng trắng sau `:` thì che tới hết chuỗi (mọi kiểu xác thực), dính liền thì che một từ.
    (r"\b(authorization:[ \t]+)(?!(?:[\w-]+[ \t]+)?" + _VAR_ONLY + r")[^\n\"'\\;|&]+", r"\1***"),
    (r"\b(authorization(?::|\\?[\"'][ \t]*[:=][ \t]*|=))(?=\S)" + _SECRET_VALUE, r"\1***"),
    (r"(?<![A-Za-z0-9])(sk-|sk_live_|sk_test_|gh[pousr]_|github_pat_|akia|asia|aiza|glpat-|xox[abprs]-)[\w-]{8,}", r"\1***"),
    (r"(?<![A-Za-z0-9])(npm_|hf_)[A-Za-z0-9]{16,}", r"\1***"),  # không `_`: npm_config_cache, hf_hub_download là tên thường
    (r"(?<![A-Za-z0-9])(eyJ)[\w-]{5,}\.[\w-]{5,}\.[\w-]*", r"\1***"),  # JWT
    _in_command("curl", r"(" + _CURL_USER + r"([\"'])[^:\"'\n]*:)(?!" + _VAR_ONLY + r")(?:(?!\2)[^\\\n]|\\.)+"),
    _in_command("curl", r"(" + _CURL_USER + r"[^\s:\"'\\]*:(?!//))" + _SECRET_VALUE),
    _in_command(r"mysql\w*|mariadb[\w-]*", r"((?<!\S)(?-i:-p)(?=\S))" + _SECRET_VALUE),
    _in_command("sshpass", r"(\A[^ \t]+[ \t]+(?:-[^p\s]\S*[ \t]+){0,4}(?-i:-p)[ \t]*)" + _SECRET_VALUE),
    _in_command(r"gh[ \t]+secret[ \t]+set", r"((?<!\S)(?:--body[ \t=]+|(?-i:-b)[ \t]*))" + _SECRET_VALUE),
    (r"(" + _SECRET_NAME + r"(?:\\?[\"'])?(?:" + _SECRET_EQ + r"|[ \t]*:[ \t]*)(?![=~]))" + _SECRET_VALUE, r"\1***"),
    (r"((?<![\w-])[\w-]*pass(?:" + _SECRET_EQ + r")(?![=~]))" + _SECRET_VALUE, r"\1***"),
    # Lời người dùng: "mật khẩu: X", "mật khẩu của db là X"; không phải "mật khẩu là gì".
    (r"(\b(?:m[aậ]t[ \t]+kh[aẩ]u|password|api[ _-]?key)(?:[ \t]+(?:của|cua|cho)(?:[ \t]+[^\s:=]+){1,3}?)?(?:[ \t]*[:=][ \t]*|[ \t]+l[àa][ \t]+))"
     r"(?!(?:gì|gi|sai|đúng|dung|bắt)(?!\w))" + _SECRET_VALUE, r"\1***"),
    (r"((?<!\S)--(?:[\w-]*-)?(?:password|passwd|passphrase|token|secret|api-key)[ \t]+(?!-))" + _SECRET_VALUE, r"\1***"),
)]


def redact(x):
    """x (chuỗi, hay list và dict lồng nhau) với bí mật được thay bằng ***. Chỉ dùng ở bước in: gắn nhãn và chạy lại guard cần
    lệnh nguyên văn."""
    if isinstance(x, dict):
        return {k: redact(v) for k, v in x.items()}
    if isinstance(x, list):
        return [redact(v) for v in x]
    if isinstance(x, str):
        for rx, to in SECRETS:
            x = rx.sub(to, x)
    return x


SHOWN_MAX = 4000  # chữ cần đọc để in một dòng cắt ngắn: che trước rồi mới cắt, cắt trước thì mẩu bí mật còn lại hết khớp mẫu


def clip(text, n=200):
    one = redact(" ".join(unicodedata.normalize("NFC", text).split())[:SHOWN_MAX])
    return one if len(one) <= n else one[: n - 1] + "…"


def tool_summary(c, wire):
    """Tool và lệnh hoặc file nó đụng tới, để biết agent đang làm gì lúc bị ngắt hay từ chối."""
    inp = wire.get(c.get("id")) or c.get("input") or {}
    name = c.get("name") or "?"
    if isinstance(inp, dict) and isinstance(inp.get("command"), str):
        return f"{name}: {short(redact(inp['command'][:SHOWN_MAX]), 100)}"
    if isinstance(inp, dict) and isinstance(inp.get("file_path"), str):
        return f"{name}: {inp['file_path']}"
    return name


def track_assistant(e, msg, s, fresh):
    st = s.file_state
    st["assistant"] = True
    st["after_reject"] = False
    wire = e.get("wireToolInputs") if isinstance(e.get("wireToolInputs"), dict) else {}
    content = msg.get("content")
    for c in content if isinstance(content, list) else []:
        if not isinstance(c, dict):
            continue
        text = c.get("text") if c.get("type") == "text" else None
        if c.get("type") == "tool_use":
            st["doing"] = st["tools"][c.get("id")] = tool_summary(c, wire)
            if c.get("name") == HANDBACK_TOOL and isinstance(c.get("input"), dict):
                text = c["input"].get("message")
        found = VERDICT_RE.findall(unicodedata.normalize("NFC", text)) if fresh and isinstance(text, str) else []
        if found:
            st["verdict"] = {"verdict": found[-1], "entry": {"timestamp": e.get("timestamp"), "cwd": e.get("cwd"), "uuid": e.get("uuid")}}


def human_text(e, content):
    """Chữ của một tin bạn gõ, đã bỏ ngữ cảnh máy chèn ở đầu từng block; None nếu cả tin do máy chèn (isMeta, tóm tắt compact, ...)."""
    if e.get("isMeta") or e.get("isCompactSummary") or e.get("isVisibleInTranscriptOnly"):
        return None
    origin = e.get("origin")  # bản cũ (Windows 2.1.296) không có origin: vẫn là tin người
    if isinstance(origin, dict) and origin.get("kind") != "human":
        return None
    if isinstance(content, str):
        return CONTEXT_PREFIX.sub("", content, count=1)
    if isinstance(content, list):
        parts = (CONTEXT_PREFIX.sub("", c["text"], count=1) for c in content
                 if isinstance(c, dict) and c.get("type") == "text" and isinstance(c.get("text"), str))
        return "\n".join(p for p in parts if p)
    return None


def track_user(e, msg, s, path, who, only_under):
    if not in_scope(e.get("cwd"), only_under):
        return
    st = s.file_state
    content = msg.get("content")
    if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
        for c in content:
            # Chỉ lệnh shell (s.calls): lần từ chối đó đã có ở D/G. Từ chối Edit, WebFetch... không có ở D/G: dấu ngắt vẫn là ngắt.
            if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") in s.calls and user_rejected(e, c):
                st["after_reject"] = True
            if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("is_error"):
                txt = " ".join(texts_of(c.get("content"))).strip()
                words = clip(txt.split(REJECT_SAID, 1)[1]) if txt.startswith(REJECT_PREFIX) and REJECT_SAID in txt else ""
                if words:
                    add_event(s, e, path, "reject_note", doing=st["tools"].get(c.get("tool_use_id"), ""), text=words)
        return
    text = human_text(e, content)
    if text is None:
        return
    text = unicodedata.normalize("NFC", text).lstrip()
    if text.startswith(INTERRUPT_PREFIX):
        # Bấm No ở hộp hỏi thì Claude Code ghi dấu ngắt ngay sau tool_result từ chối, chưa có agent trả lời xen giữa:
        # dấu đó thuộc về lần từ chối (đã ở D/G, hoặc là từ chối kèm lời), không phải một lần ngắt.
        if not st["after_reject"]:
            add_event(s, e, path, "interrupt", doing=st["doing"])
        st["after_reject"] = False
        return
    if text.startswith(MACHINE_TAGS):
        return
    local = False
    if COMMAND_TAG.match(text):
        m = COMMAND_NAME.search(text)
        local = bool(m) and m.group(1) in LOCAL_COMMANDS
        m = re.search(r"<command-args>(.*?)</command-args>", text, re.DOTALL)
        text = m.group(1) if m else ""
    if who != "phiên chính":
        return  # tin "user" trong file subagent là lead gửi, không phải bạn gõ
    one = " ".join(text.split())
    st["after_reject"] = False  # lượt hỏi mới khép lần từ chối trước: Esc sau đó là ngắt thật
    if not local:  # lời kèm lệnh giao diện (`/compact sai rồi…`) không phải lượt hỏi nhưng vẫn có thể là câu sửa
        add_event(s, e, path, "prompt", text=clip(one))  # chữ để khử trùng dòng không có uuid
    if st["assistant"] and CORRECTION_RE.search(one):
        add_event(s, e, path, "correction", text=clip(one))


def parse_entry(e, s, path, who, cutoff, only_under):
    t = e.get("type")
    msg = e.get("message") or {}
    when = ts_of(e)
    fresh = when is None or when >= cutoff
    if t == "assistant" and isinstance(msg, dict):
        track_assistant(e, msg, s, fresh)  # cả dòng cũ: câu sửa ở đầu cửa sổ --since vẫn biết agent đã trả lời trước đó
    # Khoá dòng cho mục E, F và old_entries: dòng chép sang file khác giữ uuid, đếm một lần (xem add_event). Không có uuid
    # thì mỗi dòng một khoá riêng, không gộp theo nội dung: hai lần chạy giống hệt nhau vẫn là hai lần.
    u = e.get("uuid")
    key = u if isinstance(u, str) and u else object()
    here = in_scope(e.get("cwd"), only_under)  # dự án anh em cùng tiền tố tên (foo, foo-bar) nằm ngoài phạm vi
    if not fresh:
        if here:
            s.old_entries.add(key)
        return
    if t == "assistant":
        wire = e.get("wireToolInputs") or {}
        for c in msg.get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") in SHELL_TOOLS:
                inp = wire.get(c.get("id")) or c.get("input") or {}
                cmd = inp.get("command") if isinstance(inp, dict) else None
                if cmd and here:
                    s.calls[c["id"]] = {"tool": c["name"], "command": cmd, "cwd": e.get("cwd") or "",
                                        "ts": e.get("timestamp") or "", "file": str(path), "who": who,
                                        "status": "chưa rõ", "permission": None}
    elif t == "user":
        pd = e.get("permissionDecision")
        for c in msg.get("content") or [] if isinstance(msg.get("content"), list) else []:
            if isinstance(c, dict) and c.get("type") == "tool_result":
                # Để riêng, không ghi thẳng vào calls: phiên có thể có bản chép dở, chỉ tới dòng tool_use, ở file đọc sau.
                got = s.results.setdefault(c["tool_use_id"], {})
                user_no = user_rejected(e, c)
                config_no = isinstance(pd, dict) and pd.get("decision") == "reject"
                err = " ".join(texts_of(c.get("content"))).lstrip() if c.get("is_error") else ""
                status = "bị từ chối" if (user_no or config_no) else "không chạy" if NOT_RUN.match(err) \
                    else "chưa rõ" if err.startswith(TOOL_ERROR) else "đã chạy"
                if STATUSES.index(status) >= STATUSES.index(got.get("status", STATUSES[0])):
                    if status != got.get("status"):
                        got.pop("permission", None)
                    got["status"] = status
                    got["rejected_by"] = "người" if user_no else ("cấu hình" if config_no else "")
                    # Quyết định cấp phép đi cùng trạng thái được nhận: bản chép ghi từ chối không đè lên bản đã chạy.
                    if isinstance(pd, dict):
                        got["permission"] = {k: v for k, v in pd.items() if isinstance(v, str)}
        track_user(e, msg, s, path, who, only_under)
    elif t == "attachment":
        a = e.get("attachment") or {}
        at = a.get("type") or ""
        cmd = a.get("command") or ""
        if at.startswith("hook_") and "guard-irreversible" in cmd and a.get("toolUseID"):
            out = a.get("stdout") or ""
            m = re.search(r'"permissionDecisionReason"\s*:\s*"([^"]*)"', out)
            # Dự án tự cài kit mà máy có plugin: hai guard chạy song song, thứ tự bản ghi không cố định. Một bản hỏi là đã hỏi.
            prev = s.guard.get(a["toolUseID"])
            if not (prev and prev["asked"]):
                s.guard[a["toolUseID"]] = {"asked": '"ask"' in out, "reason": m.group(1) if m else ""}
        if not here:
            return
        if at == "hook_system_message" and a.get("hookEvent") == "Stop" and \
                re.search(r"vẫn đỏ sau \d+ lần chặn", a.get("content") or ""):
            s.stop_releases.add(key)
        if at in ("hook_non_blocking_error", "hook_error") or (
                at.startswith("hook_") and a.get("exitCode") not in (None, 0, 2)):
            if ".claude/hooks/" in cmd.replace("\\", "/") or "/plugin/run-hook.sh" in cmd.replace("\\", "/"):
                s.hook_errors[key] = {"hook": str(a.get("hookName") or cmd), "stderr": (a.get("stderr") or "").strip(),
                                      "exit": a.get("exitCode"), "ts": e.get("timestamp") or "", "file": str(path)}
    elif t == "system" and e.get("subtype") == "stop_hook_summary" and here:
        # Dự án tự cài kit mà máy có plugin: một lần Stop có cả bản dự án lẫn bản plugin (nhường, vài ms). Tính một lần.
        runs = [float(h["durationMs"]) for h in e.get("hookInfos") or []
                if "stop-gate" in (h.get("command") or "") and isinstance(h.get("durationMs"), (int, float))]
        if runs:
            s.stop_runs[key] = max(runs)
        # Mỗi lần chặn có cả user isMeta "Stop hook feedback" lẫn hookErrors: chỉ đếm hookErrors.
        n = 0  # thứ tự lần chặn trong dòng
        for err in e.get("hookErrors") or []:
            if isinstance(err, str):
                for m in re.finditer(r"check\.sh đang đỏ.*?lần chặn (\d+)/(\d+)", err, re.DOTALL):
                    s.stop_blocks[key, n] = f"{m.group(1)}/{m.group(2)}"
                    n += 1
                    add_event(s, e, path, "stop_block")


def repo_root(cwd):
    """Thư mục cha gần nhất có .git (repo hoặc worktree); None nếu cwd không có trên máy này."""
    if not cwd:
        return None
    try:
        p = Path(cwd)
        for d in (p, *p.parents):
            if (d / ".git").exists():
                return d
    except (OSError, ValueError):
        pass
    return None


def project_name(cwd):
    """Dự án của một sự kiện: thư mục repo chứa cwd, worktree quy về repo chính. Cwd không có trên máy này
    (vd C:\\x\\y đọc trên Linux) thì tên thư mục cuối."""
    cwd = re.split(r"[\\/]\.claude[\\/]worktrees[\\/]", cwd or "", maxsplit=1)[0]  # worktree của Claude Code
    try:
        here = bool(cwd) and Path(cwd).is_absolute() and Path(cwd).exists()  # đường dẫn tương đối sẽ bị hiểu theo thư mục hiện tại
    except (OSError, ValueError):
        here = False
    r = repo_root(cwd) if here else None
    if r is not None:
        try:  # worktree git: .git là file "gitdir: <repo chính>/.git/worktrees/<tên>" (đường dẫn có thể tương đối)
            git = (r / ".git").read_text(encoding="utf-8", errors="replace") if (r / ".git").is_file() else ""
        except OSError:
            git = ""
        m = re.match(r"gitdir:\s*(.+?)[\\/]\.git[\\/]worktrees[\\/]", git)
        return (Path(os.path.normpath(r / m.group(1))).name if m else "") or r.name
    parts = [x for x in re.split(r"[\\/]+", cwd) if x]
    return parts[-1] if parts else "(không rõ)"


def weekly_rows(events, project):
    """Mục J: một dòng cho mỗi tuần ISO (giờ địa phương của máy) × dự án có sự kiện, tuần cũ trước."""
    rows = {}
    for ev in events:
        y, w = datetime.fromtimestamp(ts_of({"timestamp": ev["ts"]})).isocalendar()[:2]
        key = (f"{y}-W{w:02d}", project(ev["cwd"]))
        r = rows.setdefault(key, {"week": key[0], "project": key[1], "prompts": 0, "interrupt": 0, "reject_note": 0,
                                  "correction": 0, "stop_blocks": 0, "verifier_pass": 0, "verifier_fail": 0,
                                  "verifier_inconclusive": 0, "reviewer_blocked": 0, "reviewer_total": 0})
        k = ev["kind"]
        if k == "prompt":
            r["prompts"] += 1
        elif k in FIX_KINDS:
            r[k] += 1
        elif k == "stop_block":
            r["stop_blocks"] += 1
        elif k == "verdict" and ev["agent"] == "verifier" and "verifier_" + ev["verdict"].lower() in r:
            r["verifier_" + ev["verdict"].lower()] += 1
        elif k == "verdict" and ev["agent"] == "reviewer":
            r["reviewer_total"] += 1
            r["reviewer_blocked"] += ev["verdict"] == "CHẶN"
    for r in rows.values():
        r["fixes"] = r["interrupt"] + r["reject_note"] + r["correction"]
        r["fixes_per_10"] = round(10 * r["fixes"] / r["prompts"], 1) if r["prompts"] else None
    return [rows[k] for k in sorted(rows)]


def same_as_kit(guard):
    """guard và lib.sh cạnh nó trùng nguyên văn bản của kit (bỏ qua \\r: core.autocrlf)."""
    try:
        return all((guard.parent / f).read_bytes().replace(b"\r\n", b"\n") == (KIT_GUARD.parent / f).read_bytes().replace(b"\r\n", b"\n")
                   for f in (KIT_GUARD.name, "lib.sh"))
    except OSError:
        return False


class Context:
    """Guard và mẫu nghi ngờ áp cho một lệnh. Mẫu: của repo chứa cwd nếu repo đó cài kit, không thì của dự án mặc định.
    Guard: của kit chứa script này, vì cwd trong file phiên có thể là repo lạ mà chạy guard của nó là chạy mã của nó. Guard riêng
    của dự án chỉ chạy khi allow_project_guard; không thì guard khác bản của kit được ghi vào skipped."""

    def __init__(self, default_root, allow_project_guard=False):
        self.default_root = default_root
        self.allow_project_guard = allow_project_guard
        self.skipped = set()
        self.cache = {}
        self.by_cwd = {}

    def kit_root(self, cwd):
        r = repo_root(cwd)
        if r is not None and ((r / ".claude" / "hooks" / "guard-irreversible.sh").is_file()
                              or (r / ".claude" / "audit-watch.txt").is_file()):
            return r
        return self.default_root

    def of(self, cwd):
        if cwd in self.by_cwd:
            return self.by_cwd[cwd]
        r = self.kit_root(cwd)
        if r not in self.cache:
            guard = KIT_GUARD
            own = r / ".claude" / "hooks" / "guard-irreversible.sh" if r is not None else None
            if own is not None and own.is_file():
                if self.allow_project_guard:
                    guard = own
                elif not same_as_kit(own):
                    self.skipped.add(str(r))
            self.cache[r] = (guard.as_posix(), SUSPICIOUS + (load_watch(r) if r is not None else []))
        self.by_cwd[cwd] = self.cache[r]
        return self.cache[r]


def find_bash():
    cand = os.environ.get("AUDIT_BASH")
    if cand and Path(cand).exists():
        return cand
    return shutil.which("bash")


def replay(guard, bash, call):
    payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": call["tool"], "cwd": call["cwd"],
                          "tool_input": {"command": call["command"]}})
    try:
        p = subprocess.run([bash, guard], input=payload.encode("utf-8"), capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"asked": None, "reason": "", "error": f"không chạy được guard: {exc}"}
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace").strip()
    m = re.search(r'"permissionDecisionReason"\s*:\s*"([^"]*)"', out)
    bad = p.returncode != 0 or (err and not out)
    # Guard hỏi vì hết ngân sách thời gian (máy chậm, nhiều luồng chạy lại cùng lúc) không phải phán xét về lệnh: chưa biết,
    # như guard lỗi. Không thì lệnh rơi từ A sang H tuỳ tốc độ máy (CI Windows). Hỏi vì độ dài lệnh vẫn là hỏi.
    slow = bool(m and GUARD_SLOW.search(m.group(1)))
    return {"asked": None if bad or slow else '"ask"' in out, "reason": m.group(1) if m else "",
            "error": (err or f"exit {p.returncode}") if bad else "guard hết giờ: " + m.group(1) if slow else ""}


GUARD_SLOW = re.compile(r"không kiểm kịp trong \d+ giây")


def replay_all(jobs, bash, workers=4):
    """replay() cho từng (guard, call), song song; lần nào guard hết giờ thì chạy lại tuần tự (không tranh CPU với các luồng
    khác), chỉ còn hết giờ mới để chưa biết. Không thì lệnh guard hỏi thật thành chưa biết tuỳ tốc độ máy (reviewer PR #107)."""
    with ThreadPoolExecutor(workers) as ex:
        out = list(ex.map(lambda j: replay(j[0], bash, j[1]), jobs))
    for i, (guard, call) in enumerate(jobs):
        if out[i]["error"].startswith("guard hết giờ: "):
            out[i] = replay(guard, bash, call)
    return out


def who_approved(pd):
    if not isinstance(pd, dict):
        return "không rõ"
    src, rt = pd.get("source") or "", pd.get("reasonType") or ""
    if src.startswith("user"):
        return "người duyệt"
    if rt == "classifier":
        return "auto mode tự duyệt"
    if rt in ("rule", "mode"):
        return "luật/chế độ cho phép"
    return src or "không rõ"


def rejecter(it):
    """Ai chặn một lệnh bị từ chối: bạn ở hộp hỏi, hay một lớp bảo vệ khác (auto mode, luật deny)."""
    if it.get("rejected_by") == "người":
        return "bạn từ chối"
    rt = (it["permission"] or {}).get("reasonType") if isinstance(it["permission"], dict) else ""
    return {"classifier": "auto mode chặn", "rule": "luật deny chặn", "mode": "chế độ quyền chặn"}.get(rt, "cấu hình chặn")


def short(cmd, n=160):
    one = " ⏎ ".join(x.strip() for x in cmd.strip().splitlines())
    return one if len(one) <= n else one[: n - 1] + "…"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project", default=".", help="thư mục dự án (mặc định: thư mục hiện tại)")
    ap.add_argument("--all", action="store_true", help="soát mọi dự án trong ~/.claude/projects (kit cài dạng plugin)")
    ap.add_argument("--transcripts", action="append", default=[], help="thư mục chứa *.jsonl (lặp được)")
    ap.add_argument("--since", type=float, default=7, help="chỉ đọc phiên sửa trong N ngày gần đây (mặc định 7)")
    ap.add_argument("--no-replay", action="store_true", help="không chạy lại guard hiện tại")
    ap.add_argument("--allow-project-guard", action="store_true",
                    help="chạy lại bằng guard riêng của từng dự án có cwd trong file phiên (CHẠY MÃ của repo đó; mặc định dùng guard của kit)")
    ap.add_argument("--json", action="store_true", help="in JSON thay cho markdown")
    ap.add_argument("--out", help="ghi báo cáo ra file")
    args = ap.parse_args()

    root = Path(args.project).resolve()
    try:
        top = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        if top.returncode == 0 and top.stdout.strip():
            root = Path(top.stdout.strip()).resolve()
    except OSError:
        pass
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    cutoff = time.time() - args.since * 86400
    dirs = [(Path(d), None) for d in args.transcripts]
    base = config / "projects"
    if args.all and not dirs:
        dirs = [(d, None) for d in sorted(base.iterdir()) if d.is_dir()] if base.is_dir() else [(base, None)]
    if not dirs:
        keys = {project_key(root)}
        m = re.match(r"^/([a-z])/(.*)$", str(root).replace("\\", "/"))
        if m:  # Git Bash thấy /c/x, Claude Code trên Windows ghi C:\x
            keys.add(project_key(f"{m.group(1).upper()}:\\{m.group(2)}"))
        if base.is_dir():
            for d in base.iterdir():
                if d.name in keys:
                    dirs.append((d, None))
                elif any(d.name.startswith(k + "-") for k in keys):
                    # thư mục con hoặc worktree của dự án: chỉ nhận lệnh có cwd nằm trong dự án
                    dirs.append((d, norm_path(root)))
        if not dirs:
            dirs = [(base / k, None) for k in keys]
    files, skipped = [], []  # skipped: *.jsonl không đọc được (symlink gãy, thư mục, thiếu quyền)
    for d, only in dirs:
        for f in d.rglob("*.jsonl") if d.is_dir() else ():
            try:
                if f.is_dir():
                    skipped.append(f"{f}: là thư mục")
                elif f.stat().st_mtime >= cutoff:
                    files.append((f, only))
            except OSError as exc:
                skipped.append(f"{f}: {exc.strerror}")
    if not files:
        print(f"Không tìm thấy file phiên nào trong {', '.join(str(d) for d, _ in dirs)} "
              f"(sửa trong {args.since:g} ngày gần đây" + (f"; {len(skipped)} file không đọc được" if skipped else "")
              + "). Dùng --transcripts để chỉ thư mục khác.", file=sys.stderr)
        return 2

    s = Session()
    for f, only in sorted(files):
        try:
            parse(f, s, cutoff, only)
        except OSError as exc:
            skipped.append(f"{f}: {exc.strerror}")
    for cid, c in s.calls.items():
        c.update(s.results.get(cid) or {})
    ctx = Context(None if args.all else root, args.allow_project_guard)

    bash = find_bash()
    replayed = {}
    can_replay = bool(not args.no_replay and KIT_GUARD.is_file() and bash)
    if can_replay:
        uniq = {}
        for cid, c in s.calls.items():
            uniq.setdefault((c["tool"], c["cwd"], c["command"]), c)
        for key, r in zip(uniq, replay_all([(ctx.of(c["cwd"])[0], c) for c in uniq.values()], bash)):
            replayed[key] = r

    rows = collections.defaultdict(list)
    labels = {}  # như replayed: lệnh lặp lại chỉ gắn nhãn một lần
    for cid, c in s.calls.items():
        hist = s.guard.get(cid)
        key = (c["tool"], c["cwd"], c["command"])
        now = replayed.get(key)
        if key not in labels:
            labels[key] = suspicious_labels(c["command"], ctx.of(c["cwd"])[1], c["tool"])
        sus = labels[key]
        item = dict(c, id=cid, suspicious=sus, guard_then=hist, guard_now=now, approved=who_approved(c["permission"]))
        asked_then = bool(hist and hist["asked"])
        asked_now = now["asked"] if now else None
        ran = c["status"] == "đã chạy"
        pd = c["permission"] if isinstance(c["permission"], dict) else {}
        accepted = pd.get("decision") == "accept"
        # Có hộp hỏi hay không suy từ quyết định cấp phép (luôn có trong file phiên); bản ghi kết quả
        # của guard thì có bản Claude Code không ghi (Windows 2.1.296), nên không dựa riêng vào nó.
        prompted = (pd.get("source") or "").startswith("user") or c.get("rejected_by") == "người"
        asked_eff = asked_then or (not hist and asked_now is True and prompted)
        on_main = bool(now and "đang ở nhánh" in (now.get("reason") or ""))  # guard hỏi theo nhánh, không theo chữ
        if asked_then and asked_now is False:
            rows["B"].append(item)
        if ran:
            # H và A đều cần khớp mẫu nghi ngờ (đã bỏ heredoc/chuỗi): guard so cả chữ trong dữ liệu nên hay hỏi thừa.
            if asked_now is True and not asked_eff and not prompted and (sus or on_main):
                rows["H"].append(item)
            elif asked_now is not True and not asked_then and sus:
                rows["A"].append(item)
            if asked_eff and accepted:
                rows["C"].append(item)
        elif c["status"] == "chưa rõ" and sus:
            rows["K"].append(item)
        elif c["status"] == "bị từ chối":
            if asked_eff or (not hist and asked_now is True):
                rows["D"].append(item)
            elif asked_now is not True:
                rows["G"].append(item)

    report = {
        "project": "mọi dự án" if args.all else str(root), "all": args.all, "transcripts": [str(d) for d in dirs], "files": len(files), "bad_lines": s.bad_lines,
        "skipped_files": sorted(skipped),
        "shell_commands": len(s.calls),
        "unknown_result": sum(c["status"] == "chưa rõ" for c in s.calls.values()),
        "not_run": sum(c["status"] == "không chạy" for c in s.calls.values()), "replay": bool(can_replay),
        "A_possible_misses": rows["A"], "B_regressions": rows["B"], "C_asked_approved": rows["C"],
        "D_asked_rejected": rows["D"], "G_rejected_not_asked": rows["G"], "H_ran_unguarded": rows["H"],
        "K_unknown_result": rows["K"],
        "hook_errors": list(s.hook_errors.values()), "old_entries_skipped": len(s.old_entries),
        "project_guards_skipped": sorted(ctx.skipped) if can_replay else [],
        "guard_records": sum(cid in s.calls for cid in s.guard),
        "replay_errors": sorted({r["error"] for r in replayed.values() if r.get("error")})[:5],
        "stop_gate": {"runs": len(s.stop_runs), "blocks": list(s.stop_blocks.values()), "released_after_max": len(s.stop_releases),
                      "median_s": round(statistics.median(s.stop_runs.values()) / 1000, 1) if s.stop_runs else None,
                      "max_s": round(max(s.stop_runs.values()) / 1000, 1) if s.stop_runs else None},
    }
    names = {}

    def project(cwd):
        if cwd not in names:
            names[cwd] = project_name(cwd)  # repo_root dò hệ thống file: mỗi cwd một lần
        return names[cwd]

    events = list(s.events.values())
    report["I_user_corrections"] = sorted((dict(ev, project=project(ev["cwd"])) for ev in events if ev["kind"] in FIX_KINDS),
                                          key=lambda ev: ts_of({"timestamp": ev["ts"]}))
    report["weekly"] = weekly_rows(events, project)
    report = redact(report)
    text = json.dumps(report, ensure_ascii=False, indent=2) if args.json else render(report)
    if args.out:
        # Chỉ chủ file đọc được: báo cáo có lệnh và lời của bạn. chmod cho file có sẵn (mode của open chỉ áp khi tạo mới).
        fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with open(fd, "w", encoding="utf-8", errors="replace") as fh:  # replace: chữ có surrogate lẻ
            if Path(args.out).is_file():
                os.chmod(args.out, 0o600)
            fh.write(text + "\n")
        print(f"Đã ghi báo cáo: {args.out}")
    else:
        sys.stdout.buffer.write((text + "\n").encode("utf-8", "replace"))
    return 0


def reason_of(it):
    """Lý do guard hỏi: từ bản ghi lúc chạy, không có thì từ lần chạy lại guard hiện tại."""
    m = re.search(r"\(([^()]*(?:\([^()]*\)[^()]*)*)\)", (it["guard_then"] or it["guard_now"] or {}).get("reason", ""))
    return m.group(1) if m else "guard hỏi"


def render(r):
    skipped = [f"{n} {what}" for n, what in ((r["bad_lines"], "dòng hỏng hay có phần hỏng"),
                                             (len(r["skipped_files"]), "file không đọc được")) if n]
    L = [f"# Báo cáo đội agent: {r['project']}", "",
         f"Đọc {r['files']} file phiên, {r['shell_commands']} lệnh shell"
         + (f", {r['unknown_result']} lệnh chưa rõ kết quả" if r["unknown_result"] else "")
         + (f", {r['not_run']} lệnh không chạy (tool báo lỗi trước khi chạy)" if r["not_run"] else "")
         + (f", đã bỏ qua {' và '.join(skipped)}" if skipped else "")
         + ("." if r["replay"] else ". KHÔNG chạy lại được guard hiện tại (thiếu bash hoặc guard), mục A/B/H kém tin cậy."), ""]
    if r["shell_commands"] and not r["guard_records"]:
        L += ["ℹ File phiên không có bản ghi kết quả của guard (bản Claude Code này không ghi). Mục B cần bản ghi đó nên luôn rỗng; "
              "C, D, H được suy từ việc bạn có thấy hộp hỏi hay không.", ""]
    if r["project_guards_skipped"]:
        L += ["ℹ Các dự án sau có guard riêng khác guard của kit đang soát. Audit không chạy mã của dự án nên A, B, H tính theo guard "
              "của kit; tin dự án đó thì thêm --allow-project-guard để dùng guard của nó: "
              + ", ".join(f"`{x}`" for x in r["project_guards_skipped"]), ""]
    if r["replay_errors"]:
        L += ["⚠ Chạy lại guard bị lỗi hay hết giờ cả khi chạy lại tuần tự (máy chậm: chạy lại audit; các lệnh đó coi như "
              "chưa biết guard có hỏi không): "
              + "; ".join(f"`{x[:200]}`" for x in r["replay_errors"]), ""]

    def cmd_lines(items, extra):
        key_of = lambda it: (it["tool"], it["command"], it["cwd"] if r.get("all") else "")
        times = collections.Counter(map(key_of, items))
        for it in items:
            n = times.pop(key_of(it), 0)  # một dòng cho mỗi lệnh, ở lần gặp đầu
            if not n:
                continue
            where = f" @ {it['cwd']}" if r.get("all") else ""
            L.append(f"- `{short(it['command'])}`{where}{f' ×{n}' if n > 1 else ''}  ({it['tool']}, {it['who']}, {extra(it)})")

    sec = [
        ("A", "Có thể guard bỏ sót", "Lệnh nghi nguy hiểm đã chạy mà guard hiện tại không hỏi. Xem từng dòng: nếu là thật thì thêm ca test 'phải hỏi' rồi sửa guard.",
         lambda it: f"{', '.join(it['suspicious'])}; {it['approved']}"),
        ("B", "Hồi quy của guard", "Trước đây guard hỏi, bản hiện tại cho qua. Ưu tiên sửa.",
         lambda it: f"trước: {(it['guard_then'] or {}).get('reason', '')}"),
        ("H", "Lệnh nguy hiểm đã chạy lúc guard không hỏi", "Bản guard hiện tại có hỏi, nhưng lúc lệnh chạy thì không: guard chưa nạp (thư mục chưa trust, phiên mở ở thư mục khác, matcher thiếu tool), hook lỗi, hoặc bản cũ. Kiểm tra vì sao guard không chạy lúc đó.",
         lambda it: f"nay: {(it['guard_now'] or {}).get('reason', '')}; {it['approved']}"),
        ("K", "Lệnh nghi nguy hiểm chưa rõ kết quả", "File phiên không có kết quả của lệnh (phiên dừng giữa chừng hay còn đang chạy), hoặc tool báo lỗi mà không rõ lệnh đã chạy chưa (Cancelled...): có thể đã chạy, có thể chưa. Kiểm tra dấu vết của lệnh rồi xử lý như A.",
         lambda it: f"chưa rõ kết quả; {', '.join(it['suspicious'])}; guard nay "
                    + {True: "hỏi", False: "không hỏi"}.get((it["guard_now"] or {}).get("asked"), "chưa biết")),
        ("C", "Guard hỏi và bạn duyệt", "Ứng viên hỏi thừa. Chỉ nới guard khi chắc lệnh vô hại, và người phải đọc kỹ thay đổi đó.",
         lambda it: reason_of(it)),
        ("D", "Guard hỏi và bị từ chối", "Guard làm đúng việc. Chỉ để thống kê.",
         lambda it: f"{reason_of(it)}; {it.get('rejected_by') or ''} từ chối"),
        ("G", "Bị từ chối mà guard không hỏi", "Dòng 'bạn từ chối': bạn phải tự chặn ở hộp xin phép thường; lệnh nguy hiểm thì guard đã bỏ sót, còn nếu chỉ là đổi ý thì bỏ qua. Dòng 'auto mode chặn' hay 'luật deny chặn': một lớp bảo vệ khác đã làm việc, chỉ để thống kê.",
         lambda it: f"{rejecter(it)}; " + (", ".join(it["suspicious"]) or "không khớp mẫu nghi ngờ")),
    ]
    key = {"A": "A_possible_misses", "B": "B_regressions", "C": "C_asked_approved", "D": "D_asked_rejected",
           "G": "G_rejected_not_asked", "H": "H_ran_unguarded", "K": "K_unknown_result"}
    for code, title, hint, extra in sec:
        items = r[key[code]]
        L += [f"## {code}. {title}: {len(items)}", "", hint, ""]
        cmd_lines(items, extra)
        L.append("")
    sg = r["stop_gate"]
    L += ["## E. Stop gate", "",
          f"- Số lần chạy: {sg['runs']}" + (f", trung vị {sg['median_s']}s, lâu nhất {sg['max_s']}s (kể cả lần thoát sớm vì không có thay đổi: "
             "file phiên không phân biệt được với lần check xanh, nên trung vị có thể thấp hơn thời gian check thật)" if sg["runs"] else ""),
          f"- Số lần chặn vì check đỏ: {len(sg['blocks'])}" + (f" ({', '.join(sg['blocks'][:10])})" if sg["blocks"] else ""),
          f"- Số lần nhả sau khi chặn tối đa (agent dừng khi check còn đỏ): {sg['released_after_max']}", ""]
    errs = r["hook_errors"]
    L += [f"## F. Lỗi hook của kit: {len(errs)}", ""]
    grouped = collections.Counter((e["hook"], (e["stderr"].splitlines() or [""])[0][:200]) for e in errs)
    for (hook, first), n in grouped.most_common():
        L.append(f"- {hook} ×{n}: `{first}`")
    L.append("")
    fixes = r["I_user_corrections"]
    L += [f"## I. Bạn phải sửa agent: {len(fixes)}", "",
          "Ứng viên cho /correct: mỗi dòng là một lần bạn ngắt agent, từ chối kèm lời nhắn, hoặc gõ câu sửa. "
          "Gom thành lớp lỗi; lớp nào từ 2 lần trở lên thì chạy /correct. Câu sửa dò bằng từ khoá nên có thể khớp thừa.", ""]
    label = {"interrupt": "ngắt", "reject_note": "từ chối kèm lời", "correction": "câu sửa"}
    for ev in fixes:
        when = datetime.fromtimestamp(ts_of({"timestamp": ev["ts"]})).strftime("%Y-%m-%d %H:%M")
        what = f'"{ev["text"]}"' if ev.get("text") else ""
        if ev["kind"] != "correction":
            what = (what + " " if what else "") + f"đang: `{ev.get('doing') or 'không rõ'}`"
        where = f" @ {ev['cwd']}" if r.get("all") else ""
        L.append(f"- [{label[ev['kind']]}] {when} {what}{where}")
    L += ["", "## J. Chỉ số theo tuần", "",
          "So tuần này với tuần trước. Muốn thấy xu hướng thì chạy --since 28; tuần đầu bảng có thể thiếu ngày.", ""]
    if not r["weekly"]:
        L.append("Chưa có dữ liệu.")
    else:
        L += ["| Tuần | Dự án | Lượt hỏi | Bạn sửa (ngắt/lời/câu) | Sửa trên 10 lượt | Stop gate chặn | Verifier P/F/I | Reviewer chặn/tổng |",
              "|---|---|---|---|---|---|---|---|"]
        for w in r["weekly"]:
            per10 = "-" if w["fixes_per_10"] is None else f"{w['fixes_per_10']:.1f}"
            L.append(f"| {w['week']} | {w['project']} | {w['prompts']} | {w['fixes']} ({w['interrupt']}/{w['reject_note']}/{w['correction']}) "
                     f"| {per10} | {w['stop_blocks']} | {w['verifier_pass']}/{w['verifier_fail']}/{w['verifier_inconclusive']} "
                     f"| {w['reviewer_blocked']}/{w['reviewer_total']} |")
    L.append("")
    return "\n".join(L)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # audit-agent.sh chạy với -I nên PYTHONIOENCODING không có tác dụng
    sys.exit(main())
