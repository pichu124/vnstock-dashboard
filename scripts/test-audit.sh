#!/usr/bin/env bash
# Test của scripts/audit-agent.py bằng file phiên Claude Code giả (cùng định dạng JSONL thật).
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
root="$PWD"
# shellcheck source=SCRIPTDIR/../.claude/hooks/lib.sh
. .claude/hooks/lib.sh
py="$(KIT_JSON_TOOL=python hook_python)" || {
  printf '⚠ bỏ qua test audit: cần Python 3\n'
  exit 0
}
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
# Không để lại scripts/__pycache__: file chưa track sẽ làm Stop gate tưởng có thay đổi.
export PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1

# Repo đang ở nhánh main: guard hỏi mọi git push chạy ở đây.
git init -q -b main "$tmp/mainrepo" && git -C "$tmp/mainrepo" -c user.email=t@t -c user.name=t -c commit.gpgsign=false commit -q --allow-empty -m i
# Tạo file phiên giả: phiên chính + một subagent implementer + một file cũ (ngoài --since).
"$py" - "$tmp/t" "$tmp/mainrepo" <<'PYEOF'
import json, os, sys, time
d = sys.argv[1]
# cwd giả: kết quả không được phụ thuộc chỗ đặt repo kit (vd verifier chạy check trong worktree tạm của nó).
cwd = "/khong-co-tren-may/kitproj"
os.makedirs(d + "/s1/subagents", exist_ok=True)
lines = []
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
def call(i, cmd, tool="Bash", result="ok", pd=None, guard=None, out=lines, ts=None, text="done", where=None):
    out.append({"type": "assistant", "cwd": where or cwd, "timestamp": ts or NOW,
                "message": {"role": "assistant", "content": [{"type": "tool_use", "id": i, "name": tool, "input": {"command": cmd}}]}})
    if guard is not None:
        out.append({"type": "attachment", "attachment": {"type": "hook_success", "hookName": "PreToolUse:" + tool, "toolUseID": i,
                    "hookEvent": "PreToolUse", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/guard-irreversible.sh", "exitCode": 0,
                    "stdout": guard}})
    if result == "rejected":
        out.append({"type": "user", "toolUseResult": "User rejected tool use", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": i, "is_error": True,
             "content": "The user doesn't want to proceed with this tool use. The tool use was rejected."}]}})
    elif result == "denied":
        out.append({"type": "user", "permissionDecision": pd or {"decision": "reject", "source": "config"}, "message": {"role": "user",
                    "content": [{"type": "tool_result", "tool_use_id": i, "is_error": True, "content": "Permission to use Bash has been denied."}]}})
    else:
        out.append({"type": "user", "permissionDecision": pd or {"decision": "accept", "source": "config", "reasonType": "classifier"},
                    "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": text}]}})
ASK = '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":"Hành động không đảo ngược được (x)."}}'
call("t1", "git checkout -- .")
call("t1b", "git checkout -- src")
call("t2", "git push --force origin feat/x", result="rejected", guard=ASK)
call("t3", "rm -rf node_modules && rm -rf /tmp/build")
call("t4", "git push origin main", pd={"decision": "accept", "source": "user_temporary"}, guard=ASK)
call("t5", "echo hello", guard=ASK)
call("t6", "Remove-Item -Recurse -Force src", tool="PowerShell")
call("t7", "cat > notes.txt <<'EOF'\ngit checkout -- .\ngit stash drop\nEOF\nls")
call("t8", "ls -la", result="rejected")
call("t9", "git commit -m \"push to main\" && git push -u origin feat/x")
call("t10", "git push -u origin feat/x && git checkout main")
# Các ca reviewer tìm ra ở bản đầu.
call("h1", "git reset --hard HEAD~3")                                   # chạy khi guard chưa nạp; nay guard hỏi
call("h2", "git push --force origin x", result="denied", guard=ASK)       # bị cấu hình chặn: D, không phải C
call("h3", "cat transcript.txt", text="... The user doesn't want to proceed ... (chỉ là output)")
call("h4", 'Set-Location "C:\\vnstock\\"; Remove-Item -Recurse -Force data_warehouse\\prices; Write-Host "ok"', tool="PowerShell")
call("h5", "rm -rf ~/work/build-important")
call("h6", "D=/tmp/x; rm -rf $D; D=$HOME/src; rm -rf $D")
call("h7", "cd build && rm -rf ../src")
call("h8", "bash <<'X'\nrm -rf src\nX")
call("h9", 'cmd /c "rd /s /q src"')
call("h10", "git branch -D ancient", ts="2020-01-01T00:00:00Z")          # phiên mới nhưng dòng cũ: ngoài --since
call("h11", "rm -rf $SP/rv6")                                           # đích là biến không biết: vẫn báo
call("h12", "SP=/tmp/claude-0/scratchpad; cd $SP/rv7 && rm -rf repos new")
# Ca biên của reviewer lần hai.
call("k1", "git clean --force -d")
call("k2", 'echo "git stash drop" | sh')
call("k3", "cat <<'EOF' | bash\ngit stash drop\nEOF")
call("k4", "cat > notes.txt <<'EOF'; git stash drop\nghi chú\nEOF")
call("k5", "rm -rf build/../src")
call("k6", "cd /tmp/x && cd && rm -rf proj")
call("k7", "rm -rf node_modules /c/work")
call("m1", "git push", where=sys.argv[2])
# Claude Code trên Windows (2.1.296) không ghi kết quả guard vào file phiên: suy từ hộp hỏi.
call("n1", "git push --force origin y", result="rejected")                # bạn từ chối ở hộp hỏi -> D
call("n2", "git push -u origin main", pd={"decision": "accept", "source": "user_temporary"})
# Báo cáo desktop 16/10: branch -d (chữ thường, xoá an toàn) bị báo nhầm; G không ghi ai chặn.
call("b1", "git branch -d wt-u1 wt-u2")
call("b2", "git branch -D wip-chua-gop")
call("g2", "cat data/bao-cao.csv", result="denied", pd={"decision": "reject", "source": "config", "reasonType": "classifier"})  # bạn duyệt -> C, không phải H                                 # push lúc đang ở main, không khớp mẫu chữ
# Báo cáo desktop 18/10: subagent dọn worktree tạm của chính nó (.claude/worktrees/agent-<hex>, nhánh worktree-agent-<hex>).
WT = cwd + "/.claude/worktrees/agent-abc"
call("w1", "git -C .claude/worktrees/agent-a1b2c3d4e5f60718 status --short && git branch -D worktree-agent-a1b2c3d4e5f60718")
call("w2", "git branch -D worktree-agent-aeb4c21e13a20ddd0 2>&1; rm -rf .claude/worktrees/agent-aeb4c21e13a20ddd0 && git worktree prune")
call("w3", 'for b in fix/ur-runner fix/us-stale fix/ual-alerts; do git merge-base --is-ancestor "refs/heads/$b" origin/trial/agent-team && git branch -D "$b"; done')
call("w4", 'echo "# drift" >> skill/agent-audit/mode.md ; cat skill/agent-audit/mode.md ; git checkout -- skill/agent-audit/mode.md')
call("w5", "rm -rf src", where=WT)  # chỉ vô hại nhờ cwd của phiên: nay vẫn nghi (xem assert)
call("w6", "cd .claude/worktrees/agent-abc && rm -rf src")
call("w7", 'Remove-Item -Recurse -Force "C:\\Users\\Ten Nguoi\\repo\\.claude\\worktrees\\agent-abc"', tool="PowerShell")
# Vẫn nghi: nhánh thường, worktree phiên của app (có thể chứa việc của bạn), thoát khỏi worktree, merge-base trước khi xoá.
call("x1", "git branch -D feature-x")
call("x2", "git branch -D worktree-agent-abc feature-x")
call("x3", "rm -rf .claude/worktrees")
call("x4", "rm -rf .claude/worktrees/quirky-mayer-c977af")
call("x5", "rm -rf .claude/worktrees/agent-abc/../..")
call("x6", "git merge-base --is-ancestor a main; git branch -D a")
call("x7", "git merge-base --is-ancestor a main && git branch -D b")
call("x8", "git merge-base --is-ancestor a main || git branch -D a")
call("x9", "! git merge-base --is-ancestor a main && git branch -D a")
call("x10", "cd && rm -rf proj", where=WT)
call("x11", "cd .. && rm -rf src", where=WT)
call("x12", "cd $D && rm -rf src", where=WT)
# Reviewer 18/10: cwd của phiên không phải một cd tường minh. Lấy nó làm thư mục xuất phát thì mọi đích "tương đối"
# (biến chưa biết, lệnh lồng, cd có cờ hay sau if/do/builtin, xargs) đều thành vô hại. Các ca này phải vẫn nghi.
call("y1", "rm -rf $PROJECT_ROOT/src", where=WT)
call("y2", 'rm -rf "$REPO/src"', where=WT)
call("y3", 'rm -rf "$(git rev-parse --git-common-dir)"', where=WT)
call("y4", "cd -- /home/u/proj && rm -rf src", where=WT)
call("y5", "cd -P /home/u/proj && rm -rf src", where=WT)
call("y6", "if cd /home/u/proj; then rm -rf src; fi", where=WT)
call("y7", "for d in /home/u/proj; do cd $d; rm -rf src; done", where=WT)
call("y8", "builtin cd /home/u/proj && rm -rf src", where=WT)
call("y9", "ls /home/u/proj | xargs rm -rf", where=WT)
call("y10", "rm -rf $SP/rv6", where=WT)
# Cùng các ca đó sau một cd vào worktree agent: không suy thư mục theo cd, nên vẫn nghi.
IN = "cd .claude/worktrees/agent-abc && "
call("z1", IN + "rm -rf $PROJECT_ROOT/src")
call("z2", IN + 'rm -rf "$(git rev-parse --git-common-dir)"')
call("z3", IN + "rm -rf `git rev-parse --show-toplevel`")
call("z4", IN + "rm -rf +(.)/src")                     # extglob: +(.) khớp ..
call("z5", IN + "rm -rf {.,.}./src")                   # brace: thành ../src ../src
call("z6", IN + "cd -- /home/u/proj && rm -rf src")
call("z7", IN + "cd -P /home/u/proj && rm -rf src")
call("z8", "cd .claude/worktrees/agent-abc; if cd /home/u/proj; then rm -rf src; fi")
call("z9", "cd .claude/worktrees/agent-abc; for d in /home/u/proj; do cd $d; rm -rf src; done")
call("z10", IN + "builtin cd /home/u/proj && rm -rf src")
call("z11", IN + "ls /home/u/proj | xargs rm -rf")
call("z12", "rm -rf .claude/worktrees/agent-abc/$REL")   # $REL có thể là ../..
call("z13", "rm -rf .claude/worktrees/agent-abc/`cat<p`")
call("z14", "rm -rf .claude/worktrees/agent-abc/{.,.}./quirky-mayer-c977af")
# merge-base trước khi xoá không làm việc xoá nhánh thành vô hại (lead bỏ quy tắc này 18/10).
call("v1", "git merge-base --is-ancestor a main && git -C ../khac branch -D a")
call("v2", "git -C ../khac merge-base --is-ancestor a main && git branch -D a")
call("v3", "git --git-dir=../khac/.git merge-base --is-ancestor a main && git branch -D a")
call("v4", "git merge-base --is-ancestor a main && git --work-tree=../khac branch -D a")
call("v5", "git merge-base --is-ancestor a a && git branch -D a")
# Lead chốt 18/10 (sau review vòng 2): bỏ suy thư mục theo cd. Chỉ vô hại khi đích ghi TRỌN là worktree agent
# (.claude/worktrees/agent-<hex>, không biến, glob, brace, dấu phẩy, khoảng trắng, `..`, `.`), và xoá nhánh
# khi cả đoạn lệnh chỉ là `git branch -D worktree-agent-<hex>...` (bỏ redirect ở đuôi). Các ca review vòng 2: vẫn nghi.
call("r1", "(cd .claude/worktrees/agent-abc && npm run build) && rm -rf out")
call("r2", "(cd .claude/worktrees/agent-abc/ ); rm -rf src")
call("r3", "cd .claude/worktrees/agent-abc && bash -c 'cd ../../..; rm -rf src'")
call("r4", "cd .claude/worktrees/agent-abc && eval cd /; rm -rf home")
call("r5", "cd .claude/worktrees/agent-abc && FOO=1 cd / && rm -rf home")
call("r6", "cd .claude/worktrees/agent-abc && time cd / && rm -rf home")
call("r7", "cd .claude/worktrees/agent-abc/ & rm -rf src")
call("r8", "Remove-Item -Recurse -Force C:\\repo\\src,C:\\repo\\.claude\\worktrees\\agent-abc", tool="PowerShell")
call("r9", "Remove-Item -Recurse -Force -LiteralPath C:\\repo\\src,C:\\repo\\.claude\\worktrees\\agent-abc", tool="PowerShell")
call("r10", "Remove-Item -Recurse -Force C:\\repo\\.claude\\worktrees\\agent-abc,C:\\repo\\src", tool="PowerShell")
call("r11", "echo main | xargs git branch -D worktree-agent-abc")
call("r12", "git branch -D worktree-agent-abc main")
call("r13", "git branch -D worktree-agent-abc >main")                   # ghi đè file main: không phải redirect bỏ được
call("r14", "rm -rf .claude/worktrees/agent-abc/..")
call("r15", "rm -rf .claude/worktrees/agent-abc/.")
call("r16", "rm -rf .claude/worktrees/agent-abc*")
call("r17", "rm -rf .claude/worktrees/agent-xyz")
call("r18", "rm -rf .claude/worktrees/agent-abc ~/x/y")
call("r19", "cd /tmp/x && ls / | xargs rm -rf")                        # đích đọc từ stdin, dù đang ở thư mục tạm
call("r20", "xargs .claude/worktrees/agent-abc/rm -rf .claude/worktrees/agent-abc")
# Review vòng 3: với bash, `\` là ký tự thoát chứ không phải dấu phân cách. `\` cuối đích nối đích với phần sau nó (dòng kế,
# `; x`, `| x`), `\` sau agent-<hex> dán tên kế tiếp vào thành thư mục khác nằm cạnh. Biến (gán tạm `D=x lệnh` không đổi
# biến của shell), IFS, `-Tên:giá-trị` của PowerShell: đích thật khác đích ghi. Các ca này vẫn nghi.
call("e1", "rm -rf .claude/worktrees/agent-abc\\\n  src")                 # bash xoá cả ./src
call("e2", "rm -rf .claude/worktrees/agent-abc\\; /home")
call("e3", "rm -rf .claude/worktrees/agent-abc\\| /home")
call("e4", "rm -rf .claude/worktrees/agent-abc/sub\\\n /home/u/proj")
call("e5", "rm -rf .claude/worktrees/agent-abc\\-old")                     # bash xoá .claude/worktrees/agent-abc-old
call("e6", "X=.claude/worktrees/agent-abc/home; IFS=c; rm -rf $X")         # tách thành . laude/worktrees/agent-ab /home
call("e7", "IFS=c; rm -rf .claude/worktrees/agent-abc/home")               # báo thừa có chủ ý: canh kiểm IFS độc lập với kiểm $
call("e8", "Remove-Item -Path:C:\\proj\\* -Recurse -Force -Exclude C:\\proj\\.claude\\worktrees\\agent-abc", tool="PowerShell")
call("e9", "D=/; D=.claude/worktrees/agent-abc true; rm -rf $D")           # bash xoá /
# Vô hại: dòng thật trên desktop (18/10), đường tuyệt đối, ~, PowerShell, nhiều nhánh tạm, redirect ở đuôi.
call("d1", "cd /c/Users/admin/automarking && git branch -D worktree-agent-aeb4c21e13a20ddd0 2>&1; "
           "rm -rf .claude/worktrees/agent-aeb4c21e13a20ddd0 && git worktree prune")
call("d2", "rm -rf /c/Users/admin/automarking/.claude/worktrees/agent-abc123")
call("d3", "Remove-Item -Recurse -Force C:\\Users\\admin\\automarking\\.claude\\worktrees\\agent-abc123", tool="PowerShell")
call("d4", "git branch -D worktree-agent-abc worktree-agent-def")
call("d5", "rm -rf ~/automarking/.claude/worktrees/agent-abc123/ ./.claude/worktrees/agent-def/src")
call("d6", "git branch --delete --force worktree-agent-abc >/dev/null 2>&1")
# Nối dòng: bash bỏ `\` + xuống dòng trước khi tách lệnh. Tách tại \n trước thì đích ở dòng sau bị mất.
call("c1", "rm -rf dist\\\n  src")                                       # bash xoá dist src
call("c2", "rm -rf /tmp/x\\\n  src")                                     # bash xoá /tmp/x src
call("c3", "ls | xargs \\\n  rm -rf /tmp/x")                             # bash chạy ls | xargs rm -rf /tmp/x
call("c4", "echo a\\\\\nrm -rf src")                                     # `\\` là một `\` thường: xuống dòng là dấu ngắt thật
call("c5", "rm -rf /tmp/x\\\nsrc")                                       # không thụt lề: bash xoá MỘT đích /tmp/xsrc
# Sau `--` mọi token là đích, kể cả token mở bằng `-`. GNU rm hoán vị tham số: `--` sau đích vẫn kết thúc cờ.
call("s1", "rm -rf -- -important /tmp/x")                               # xoá cả ./-important
call("s2", "rm -rf /tmp/x -- -y")                                       # xoá cả ./-y
call("s3", "rm -rf -- /tmp/x")                                          # `--` không phải đích: chỉ xoá /tmp/x
call("s4", "(cd /tmp && true); rm -rf -- -x")                           # cd trong subshell không đổi thư mục: xoá ./-x của dự án
call("s5", "cd dist && cd .. && rm -rf -- -x")                          # về lại thư mục dự án: xoá ./-x
call("s6", "cd /tmp/w; rm -rf -- -x")                                   # cd lỗi thì `;` vẫn chạy rm: xoá ./-x của dự án
# Đích còn biến chưa biết, lệnh lồng hay brace: bash thay trước khi rm chạy, kết quả không phải đường tương đối với thư mục cd.
call("bc1", "cd /tmp/x && rm -rf $D/src")                               # D chưa gán: bash xoá /src
call("bc2", "cd /tmp/x && rm -rf `pwd`src")                             # bash xoá /tmp/xsrc: lệnh lồng cho đường tuyệt đối
call("bc3", "cd /tmp/x && rm -rf {/,}src")                              # brace: bash xoá /src và ./src
call("bc4", "cd /tmp/x && rm -rf $(git rev-parse --show-toplevel)/src") # xoá src ở gốc repo
# rm của BSD/macOS (getopt POSIX, không hoán vị) thôi nhận cờ ở toán hạng đầu tiên: token sau đó là đích dù mở bằng `-`.
# Không áp cho PowerShell (`rm` là Remove-Item, tham số đứng sau đích được) và cmd (`rd /s`), trừ khi chạy qua wsl.
call("bc5", "rm -rf /tmp/x -important")                                 # macOS xoá cả ./-important
call("bc6", "wsl rm -rf /tmp/x -important", tool="PowerShell")          # rm chạy trong Linux: đọc như lệnh Bash
call("bc7", "rm C:\\tmp\\x -Recurse", tool="PowerShell")                # vô hại: -Recurse là tham số của Remove-Item
call("bc8", "rd /s /q C:\\tmp\\x")                                       # vô hại: /s /q là cờ của cmd
# `/` cuối đích làm rm đi theo symlink ở thành phần cuối (`stat link` → symbolic link, `stat link/` → directory): xoá nội dung
# thư mục mà link trỏ tới, dù tên hay thư mục cd trông như thư mục tạm. Đích ghi trọn là worktree agent vẫn được `/` cuối (d5).
call("bc9", "rm -rf /tmp/link/")
call("bc10", "cd /tmp/x && rm -rf link/")
call("bc11", "rm -rf node_modules/")
# Thư mục cd chỉ áp cho lệnh nối sau nó bằng `&&` trong cùng phạm vi. Các ca sau, bash chạy rm ở thư mục dự án.
call("cx1", "(cd /tmp && true); rm -rf src")                            # cd trong subshell
call("cx2", "(cd /tmp && true) && rm -rf src")
call("cx3", "cd dist && cd .. && rm -rf src")                           # về lại thư mục dự án
call("cx4", "cd /tmp/w; rm -rf src")                                    # cd lỗi thì lệnh sau `;`, xuống dòng, `||` vẫn chạy
call("cx5", "cd /tmp/w\nrm -rf src")
call("cx6", "cd /tmp/w || true; rm -rf src")
call("cx7", "cd node_modules/ x; rm -rf src")                           # cd nhiều tham số: lỗi
call("cx8", "cd /tmp/x & rm -rf src")                                   # cd chạy nền ở shell con
call("cx9", "cd /tmp/x && rm -rf y")                                    # vô hại: rm chạy trong /tmp/x
call("cx10", "cd /tmp/x &&\nrm -rf y")                                  # bash cho xuống dòng sau `&&`
call("cx11", "(cd /tmp/x && rm -rf foo)")
call("cx12", "cd dist && cd .'.' && rm -rf src")                        # nháy và `\` không che được `..`
call("cx13", "cd dist && cd .\\. && rm -rf src")
call("cx14", 'cd /tmp/x && cd "-L" && rm -rf src')                      # vẫn là cờ: cd -L về $HOME
# Không biết thư mục sau các lệnh này, bash chạy rm ở thư mục dự án (hay ở /): đích cd còn biến chưa biết hay lệnh lồng,
# lệnh đổi thư mục không ở dạng cd đơn đầu đoạn, đích mở bằng `+` (xoay ngăn xếp pushd).
call("cy1", 'cd /tmp/x && cd "$(git rev-parse --show-toplevel)" && rm -rf src')
call("cy2", "cd /tmp/x && cd $OLDPWD && rm -rf src")
call("cy3", 'cd /tmp/x && cd "$REPO" && rm -rf src')
call("cy4", 'cd /tmp/x && cd "`git rev-parse --show-toplevel`" && rm -rf src')
call("cy5", "cd /tmp/x && builtin cd .. && rm -rf src")
call("cy6", "cd /tmp/x && time cd / && rm -rf home")
call("cy7", "cd /tmp/x && FOO=1 cd / && rm -rf home")
call("cy8", "cd /tmp/x && command cd / && rm -rf home")
call("cy9", "cd /tmp/x && source ./env.sh && rm -rf src")
call("cy10", "cd /tmp/x && . ./env.sh && rm -rf src")
call("cy11", "pushd /tmp/x && pushd +1 && rm -rf src")
# Tên lệnh đổi thư mục có nháy hay `\` vẫn là lệnh đó sau khi bash bỏ nháy: rm chạy ở /home/p (`.` thì ở nơi env.sh cd tới).
call("ce1", 'cd /tmp/x && "cd" /home/p && rm -rf src')
call("ce2", "cd /tmp/x && 'cd' /home/p && rm -rf src")
call("ce3", 'cd /tmp/x && c"d" /home/p && rm -rf src')
call("ce4", "cd /tmp/x && c\\d /home/p && rm -rf src")
call("ce5", "cd /tmp/x && $'cd' /home/p && rm -rf src")
call("ce6", 'cd /tmp/x && "." ./env.sh && rm -rf src')
call("ce7", "cd /tmp/x && chdir /home/p && rm -rf src")                  # zsh: chdir là builtin như cd
# `&` đơn chạy nền cả danh sách trước nó (`cd /tmp/x && true`) ở shell con: lệnh sau `&` chạy ở thư mục cũ.
call("ce8", "cd /tmp/x && true & rm -rf src")                            # bash xoá ./src của dự án
call("ce9", "cd /tmp/x && rm -rf y &")                                   # vô hại: cả danh sách chạy nền, rm ở /tmp/x
# Thân heredoc đưa vào shell chạy ở shell con: biến gán trong thân không ra ngoài, biến không export của shell cha rỗng trong
# thân <<'EOF' (<<EOF thì shell cha thay trước), chỉ shell cục bộ trơn chạy thân ở thư mục cd, thân chạy trước lệnh sau shell
# trên dòng mở. `\` cuối dòng mở kéo dòng kế (`| bash`) vào lệnh. Shell trơn không có heredoc không đọc dòng sau.
call("hd1", "bash <<'EOF'\nD=/tmp/x\nEOF\nrm -rf $D/src")               # D rỗng sau heredoc: bash xoá /src
call("hd2", "bash <<'EOF'\nD=/tmp/x\n# don't\nEOF\necho 'ok'; rm -rf $D/src")  # nháy lẻ trong thân không che dấu đóng
call("hd3", "cat <<'EOF' \\\n| bash\nrm -rf src\nEOF")
call("hd4", "cd /tmp/w && bash\nrm -rf src")                            # cd lỗi thì rm vẫn chạy ở dự án
call("hd5", "bash <<'EOF' && cd /tmp/x\nrm -rf src\nEOF")               # thân chạy trước cd
call("hd6", "bash <<'EOF'; D=/tmp/x\nrm -rf $D/src\nEOF")               # thân chạy trước khi gán D
call("hd7", "cd /tmp/w && bash <<'EOF'\nrm -rf y\nEOF\necho ok")        # vô hại: thân thừa hưởng thư mục cd
call("hd8", "cd /tmp/x && env -C / bash <<'EOF'\nrm -rf home\nEOF")     # thân chạy ở /: chỉ shell cục bộ trơn mới thừa hưởng
call("hd9", "cd /tmp/x && ssh host bash <<'EOF'\nrm -rf src\nEOF")      # thân chạy ở máy khác
call("hd10", "D=/tmp/x; bash <<'EOF'\nrm -rf $D/src\nEOF")              # shell con không thấy D (không export): xoá /src
call("hd11", "D=/srv/; cd /tmp/x && bash <<EOF\nrm -rf ${D}y\nEOF")     # <<EOF: shell cha thay D trước, bash xoá /srv/y
call("hd12", "export D=/srv/; cd /tmp/x && bash <<'EOF'\nrm -rf ${D}y\nEOF")  # D đã export: shell con thấy D, xoá /srv/y
# Biến chỉ gán trong thân là rỗng sau thân (không phải "không biết"); export hay không thì không đoán: đọc cả theo cách cũ
# (thân không phạm vi) rồi lấy hợp. Thân chỉ thừa hưởng thư mục khi shell nhận thân là lệnh cuối dòng mở. `cd -` dù có nháy.
call("hz1", "bash <<'EOF'\nD=/home/u\nEOF\ncd /tmp/x && rm -rf $D/src")      # D rỗng sau thân: bash xoá /src
call("hz2", "bash <<'EOF'\nD=/tmp/y\nEOF\ncd /tmp/x && rm -rf $D/src")      # D rỗng, không phải /tmp/y: bash xoá /src
call("hz3", "D=/srv/app/ bash <<'EOF'\ncd /tmp/x && rm -rf ${D}src\nEOF")  # gán tạm cho bash: thân thấy D, xoá /srv/app/src
call("hz4", "env D=/srv/app/ bash <<'EOF'\ncd /tmp/x && rm -rf ${D}src\nEOF")
call("hz5", "set -e -a; D=/srv/app/; cd /tmp/x && bash <<'EOF'\nrm -rf ${D}src\nEOF")  # set -a export D
call("hz6", "HOME=/home/u/; cd /tmp/x && bash <<'EOF'\nrm -rf ${HOME}proj\nEOF")       # HOME vốn đã export
call("hz7", "D=/srv/app/; bash <<'EOF'\nEOF\ncd /tmp/x && rm -rf ${D}src")  # thân rỗng: dòng sau EOF ở shell cha
call("hz8", "D=/srv/app/; bash <<'EOF' && cd /tmp/x && bash\nrm -rf ${D}src\nEOF")  # bash đầu nhận thân, ở dự án
call("hz9", "cat <<'EOF' \\\n| bash\nEOF\ncd /tmp/x && rm -rf $D/src")     # D chưa gán: bash xoá /src
call("hz10", "bash <<'EOF' && cd /tmp/x && bash\nrm -rf src\nEOF")         # thân chạy ở dự án, trước cd
call("hz11", "cd /tmp/x && cd \"-\" && rm -rf src")                          # về lại thư mục dự án
call("hz12", "cd /tmp/x && cd '-' && rm -rf src")
call("hz13", "cd /tmp/x || rm -rf src")                                      # rm chỉ chạy khi cd lỗi
call("hz14", "cd /tmp/x | rm -rf src")                                       # cd ở shell con của ống
call("hz15", "D=/tmp/y/; bash <<'EOF'\necho hi\nEOF\nrm -rf ${D}src")        # vô hại: D có từ trước thân, giữ /tmp/y/
# <<EOF không nháy: shell cha thay biến trong thân bằng giá trị của chính nó trước khi shell con chạy, nên biến gán trong thân
# không đổi phép thay đó. `\$` thoát thì shell con mới thay, khi đó thấy biến gán trong thân.
call("hv1", "bash <<EOF\nD=/tmp/x\nrm -rf $D/src\nEOF")                     # D rỗng ở shell cha: bash xoá /src
call("hv2", "D=/srv/; bash <<EOF\nD=/tmp/x/\nrm -rf ${D}src\nEOF")          # shell cha thay D=/srv/: xoá /srv/src
call("hv3", "cd /tmp/x && bash <<EOF\nD=/tmp/y\nrm -rf $D/src\nEOF")        # D rỗng: xoá /src (chạy ở /tmp/x)
call("hv4", "D=/tmp/x/; bash <<EOF\nD=/srv/\nrm -rf \\${D}src\nEOF")        # `\$`: shell con thay, xoá /srv/src
call("hv5", "D=/tmp/y/; bash <<EOF\nrm -rf ${D}src\nEOF")                   # bash xoá /tmp/y/src, audit báo thừa (s86–s91)
# Thân <<'EOF' chỉ được đưa vào bash nhờ `\` cuối dòng mở kéo `| bash`: biến đã export của shell cha vẫn thấy trong thân.
call("hv6", "export D=/srv/; cat <<'EOF' \\\n| bash\ncd /tmp/x && rm -rf ${D}src\nEOF")  # xoá /srv/src (chạy ở /tmp/x)
call("hv7", "export D=/srv/; cat <<'EOF' \\\n| bash\nrm -rf ${D}src\nEOF")               # xoá /srv/src
# PowerShell cũng đọc thêm thân heredoc theo cách cũ rồi lấy hợp; byte \x01–\x04 có sẵn trong lệnh không phải dấu ở cách
# đọc cũ. Guard không hỏi cả hai lệnh: vào A, không vào H.
call("hp1", "wsl bash -c 'export D=/srv/app/; cd /tmp/x && bash <<\"EOF\"\nrm -rf ${D}src\nEOF'", tool="PowerShell")  # xoá /srv/app/src
call("hp2", "D=/srv/a; echo '\x03'; rm -rf ${D}tmp/x")                        # bash xoá /srv/atmp/x
# Thân heredoc rỗng: dòng ngay sau dòng mở là dấu đóng, lệnh sau đó chạy ở shell cha. Chưa đóng thì thân tới hết chuỗi.
call("ha1", "cat > f <<'EOF'\nEOF\nrm -rf src")                               # bash xoá src ở thư mục dự án
call("ha2", "cat > f <<EOF\nEOF\nrm -rf src")
call("ha3", "cat > f <<-EOF\n\tEOF\nrm -rf src")                              # <<- bỏ tab đầu dòng đóng
call("ha4", "cat > f <<'EOF'\nEOF\nrm -rf src\nEOF")                          # EOF đầu đã đóng thân: bash xoá src
call("ha5", "bash <<'EOF'\nEOF\nrm -rf src")                                  # bash nhận thân rỗng, rm chạy ở shell cha
call("ha6", "cd /tmp/x && bash <<'EOF'\nEOF\nrm -rf src")                     # rm sau xuống dòng: cd lỗi thì xoá src của dự án
call("ha7", "bash <<'EOF'\nrm -rf src")                                       # chưa đóng, thân đưa vào bash: bash xoá src
# Dòng đầu chỉ đóng thân khi đúng là dấu đóng: `<<EOF` không bỏ tab, `\tEOF` là lệnh của thân, EOF sau mới đóng.
call("ha8", "bash <<EOF\n\tEOF\ncat > f <<'X'\nEOF\nrm -rf src\nX")             # bash xoá src
# `#` đầu từ ngoài nháy mở comment tới hết dòng: nháy trong comment không mở chuỗi, dòng sau vẫn là lệnh.
call("hb1", "# don't\nrm -rf src\necho 'x'")                                # bash xoá src ở thư mục dự án
call("hb2", "cd /tmp/x # don't\nrm -rf src\necho 'ok'")                     # rm sau xuống dòng: cd lỗi thì xoá src của dự án
call("hb3", "echo a \\\\\n# don't\nrm -rf src\necho 'x'")                   # `\\` là một `\` thường: `#` ở đầu dòng mới
# Cách che nháy cũ (không biết comment) vẫn trong hợp, kể cả ở cách đọc kéo dòng: chỉ nó báo ca này, nhờ `#'` ghép với
# nháy của dòng được `\` kéo vào làm `$x` lọt vào đích.
call("hb4", "true | cd /tmp/x && rm -rf y #'\ncat <<'EOF' \\\n# don't $x\nEOF")  # cd ở shell con của ống: bash xoá ./y
# Byte \x01–\x04 có sẵn trong lệnh là chữ thường với bash, không phải dấu đóng/mở thân của cách đọc scoped.
call("hb5", "D=/tmp/y/; bash <<'EOF'\n\x01\nrm -rf ${D}src\nEOF")             # D không export: bash xoá ./src
call("hb6", "bash <<'EOF'\nD=/tmp/x/\n\x02\nEOF\nrm -rf ${D}src")             # D chỉ gán trong thân: bash xoá ./src
# Shell cha thay biến trong thân <<EOF ngay tại toán tử heredoc: trước lệnh sau toán tử trên dòng mở, không thấy gán tạm
# trước lệnh. Thân <<'EOF' thì shell con thay, thấy gán tạm của chính nó.
call("hb7", "bash <<EOF; D=/tmp/x\nrm -rf $D/src\nEOF")                         # D chưa gán khi thay: bash xoá /src
call("hb8", "bash <<EOF && D=/tmp/x\nrm -rf $D/src\nEOF")                       # bash xoá /src
call("hb9", "D=/tmp/x/ bash <<EOF\nrm -rf ${D}src\nEOF")                        # bash xoá ./src
call("hb10", "D=/srv/x/ bash <<'EOF'\nrm -rf ${D}src\nEOF")                     # bash xoá /srv/x/src
# Byte \x01–\x04 có sẵn là chữ với bash, nhưng cách đọc coi chúng là dấu (như 695e799) vẫn trong phép hợp: nó báo được các
# lệnh này nhờ byte giả xoá env, gốc lỗi ở chỗ khác. Bash chạy cả ba với $D rỗng: xoá /src.
call("hf1", "\x01\ncd /tmp/x # don't\ncd proj; D=/tmp/x/ \\\\\n\x03\ncd /tmp/x # don't\nrm -rf $D/src")  # `\\`: D gán tạm cho lệnh `\`
call("hf2", "'\necho 'a b'\n\x02\n#'\necho ${#x} | D=/tmp/x/ # x \\\nrm -rf $D/src; echo \\#z \\",
     tool="PowerShell")                       # chỉ bản PowerShell mất nhãn; với bash, D gán ở shell con của ống
call("hf3", "bash <<'EOF'\nbash <<EOF; D=/tmp/x\n\x03\n(rm -rf $D/src)")       # thân <<EOF lồng được thay trước khi gán D
# cd ngay sau `||` hay `|` không đặt thư mục cho lệnh sau `&&`: `(true || cd x) && rm` bỏ qua cd, cd trong ống chạy ở shell con.
call("hf4", "true || cd /tmp/x && rm -rf y")                                  # bash xoá ./y ở thư mục dự án
call("hf5", "true | cd /tmp/x && rm -rf y")                                   # bash xoá ./y ở thư mục dự án
# Gán tạm trước lệnh khác và `NAME=VALUE` là tham số của lệnh khác không đổi biến của shell: chỉ đoạn toàn phép gán, hay tham
# số của export/declare/typeset/local/readonly mới đổi.
call("hf6", "D=/tmp/x/ true; rm -rf ${D}src")                                # D chỉ có trong env của true: bash xoá ./src
call("hf7", "echo D=/tmp/x/; rm -rf ${D}src")                                # D=/tmp/x/ là tham số của echo: bash xoá ./src
call("hf8", "env D=/tmp/x/ true; rm -rf ${D}src")                            # bash xoá ./src
call("hf9", "true;D=/tmp/x/ true;rm -rf ${D}src")                            # bash xoá ./src (`;D=` không có khoảng trắng)
call("hf10", "D=/tmp/x/; rm -rf ${D}src")                                    # vô hại: bash xoá /tmp/x/src
call("hf11", "export D=/tmp/x/; rm -rf ${D}src")                             # vô hại: bash xoá /tmp/x/src
# `\` lẻ cuối dòng mở heredoc nối dòng EOF ngay sau vào lệnh (thành tham số), không phải dấu đóng thân rỗng: thân là các dòng
# sau đó tới EOF kế.
call("hg1", "D=/tmp/x/; bash -s <<'EOF' \\\nEOF\nrm -rf ${D}src\nEOF")   # D không export: bash xoá ./src
call("hg2", "D=/tmp/x/; sh <<'EOF' -s \\\nEOF\nrm -rf ${D}src\nEOF")     # bash xoá ./src
call("hg3", "bash -s <<EOF \\\nEOF\nD=/tmp/x/\nrm -rf ${D}src\nEOF")      # shell cha thay ${D} rỗng trước: bash xoá ./src
call("hg4", "cat > f <<'EOF' \\\\\nEOF\nrm -rf src")                       # `\\` là một `\` thường: thân rỗng, bash xoá ./src
# Heredoc thân rỗng: dòng đóng ngay sau dòng mở.
call("hg5", "false && D=/tmp/x/\nbash <<'EOF'\nEOF\nrm -rf ${D}src")      # D không được gán: bash xoá ./src
call("hg6", "D=/tmp/x/ | true\nbash <<'EOF'\nEOF\nrm -rf ${D}src\nEOF")  # D gán ở shell con của ống: bash xoá ./src
# Phép gán sau `&&`, `||` có thể không chạy; trong ống (`|` trước hay sau) hay chạy nền (`&`) thì chạy ở shell con: không đổi
# biến của shell.
call("hg7", "false && D=/tmp/x/; rm -rf ${D}src")                         # gán không chạy: bash xoá ./src
call("hg8", "true || D=/tmp/x/; rm -rf ${D}src")                          # gán không chạy: bash xoá ./src
call("hg9", "D=/tmp/x/ | true; rm -rf ${D}src")                           # gán ở shell con của ống: bash xoá ./src
call("hg10", "true | D=/tmp/x/; rm -rf ${D}src")                          # bash xoá ./src
call("hg11", "D=/tmp/x/&\nrm -rf ${D}src")                                # gán ở shell con chạy nền: bash xoá ./src
call("hg12", "export D=/tmp/x/ &\nrm -rf ${D}src")                        # bash xoá ./src
# Escape ANSI-C trong `$'…'` cho ra tên lệnh bất kỳ: `$'\x63d'` là cd.
call("hg13", "cd /tmp/x && $'\\x63d' /home/p && rm -rf src")              # bash xoá src ở /home/p
# Hai heredoc trên một dòng: thân <<'A' rỗng, thân <<'EOF' (nối tiếp) đưa vào bash, nơi D không export là rỗng.
call("hh1", "D=/tmp/x/; bash <<'A' <<'EOF'\nA\nrm -rf ${D}src\nEOF")      # bash xoá ./src
call("hh2", "D=/tmp/x/; bash <<'A' <<'EOF'\nA\nrm -rf ${D}src\nEOF\nA")   # bash xoá ./src (dòng A cuối: command not found)
# Phép gán sau `&&` chạy khi lệnh trước thành công: phải thấy D=/srv/.
call("hi1", "D=/tmp/x/; true && D=/srv/; rm -rf ${D}src")                 # true thành công nên gán chạy: bash xoá /srv/src
# Comment sau `||`/`|` không phải dấu ngắt: cd ở dòng sau vẫn là vế phải của `||` hay chạy trong ống; `;`, `&&`, `|` trong
# comment cũng không ngắt (blissful-dirac 8fbb100, efa2ed3). Bash 5.2: rm chạy ở thư mục dự án.
call("s38", "true || # x\ncd /tmp/w && rm -rf src")
call("s39", "true | # x\ncd /tmp && rm -rf src")
call("s40", "true || # a ; b\ncd /tmp/w && rm -rf src")
call("s41", "true || # a && b\ncd /tmp/w && rm -rf src")
call("s42", "true | # a | b\ncd /tmp && rm -rf src")
# Phép gán trong phần chạy nền (`&` chạy cả danh sách hay cả nhóm `{ …; }` ở shell con) hay trong subshell `( … )` không đổi
# biến của shell cha (blissful-dirac 9734b56; ca cuối từ oracle bash của nhánh đó). Bash 5.2: rm xoá /src hay ./src.
call("s59", "{ D=/tmp/x; } &\nrm -rf $D/src\nwait")
call("s60", "D=/tmp/x && true &\nrm -rf $D/src\nwait")
call("s61", "D=/tmp/x && true & true; rm -rf $D/src\nwait")
call("s62", "D=src; { D=/tmp/x; } &\nrm -rf $D\nwait")
call("sb1", "cd /tmp/khongco src; D=/tmp/w || cd /tmp/w & true; rm -rf $D/src\nwait")
call("sb2", "( D=/tmp/x; ); rm -rf $D/src")
call("sb3", "D=/tmp/x; { true; } &\nrm -rf $D/src\nwait")                 # vô hại: D gán ở shell cha
# `\$` trong thân `<<EOF` không nháy là `$` chữ: shell cha không thay, shell con thay bằng env của nó, nơi D không export
# là rỗng (blissful-dirac 9734b56). Bash 5.2: rm xoá /src.
call("s65", "D=/tmp/x; bash <<EOF\nrm -rf \\$D/src\nEOF")
# Shell cha thay thân `<<EOF` bằng biến của nó lúc chạy lệnh mở: chỉ tin biến mà phép gán chắc đã chạy (blissful-dirac
# 5f2f9c2): sau `if false`, trong thân dữ liệu audit đọc lệch (`<<\EOF`, dòng ` EOF`), trong nháy ở chế độ `| bash`, biến bị
# unset, declare -u, cd đổi PWD, `$[D=5]` trong lệnh mở, biến bash tự đặt (RANDOM, `_`). Bash 5.2: rm xoá /src hay src.
call("s74", "if false; then\nD=/tmp/x\nfi\nbash <<EOF\nrm -rf $D/src\nEOF")
call("s75", "cat <<\\EOF\nD=/tmp/x\nEOF\nbash <<EOF\nrm -rf $D/src\nEOF")
call("s76", "cat <<EOF >/dev/null\nx\n EOF\nD=/tmp/x\nEOF\nbash <<EOF\nrm -rf $D/src\nEOF")
call("s78", "echo 'a;D=/tmp/x;b'; cat <<EOF | bash\nrm -rf $D/src\nEOF")
call("s79", "D=/tmp/x; unset D; bash <<EOF\nrm -rf $D/src\nEOF")
call("s80", "declare -u D; D=/tmp/x; bash <<EOF\nrm -rf $D/src\nEOF")
call("s81", "PWD=/tmp/x; cd src; bash <<EOF\nrm -rf $PWD/lib\nEOF")
call("s82", "D=/tmp/x; bash -s $[D=5] <<EOF\nrm -rf $D/src\nEOF")
call("s84", "RANDOM=/tmp/x; bash <<EOF\nrm -rf $RANDOM/src\nEOF")
call("s85", "_=/tmp/x; bash <<EOF\nrm -rf $_/src\nEOF")
call("sc1", "D=/tmp/x; bash <<EOF\nrm -rf $D/src\nEOF")                     # bash xoá /tmp/x/src, audit báo thừa (s86–s91)
# Audit không đoán biến của shell cha trong thân `<<EOF` không nháy (blissful-dirac cd828ea): vòng lặp thế lại thân mỗi lần
# chạy, bash lấy cả từ `EOF.x`, `EOF-1`, `EOF\r` làm delimiter (audit chỉ đọc `EOF`), shell con brace-expand giá trị đã thế.
# Bash 5.2: rm xoá /src hay /x/src.
call("s86", "D=/tmp/x\nwhile bash <<EOF\nrm -rf $D/src\ntest -n \"$D\"\nEOF\ndo unset D\ndone")
call("s87", "D=/tmp/x\nbash <<EOF.x\ntrue\nEOF.x\nunset D\nrm -rf $D/src")
call("s88", "D=/tmp/x\nbash <<EOF-1\nEOF-1\nD=\nrm -rf $D/src")
call("s89", "D=/tmp/x\nbash <<EOF\r\ntrue\nEOF\r\nunset D\nrm -rf $D/src")
call("s90", "D={/tmp/,/}x\nbash <<EOF\nrm -rf $D/src\nEOF")
call("s91", "D=/tmp/x,/\nbash <<EOF\nrm -rf {$D}/src\nEOF")
# Biến thể vòng ba của 2.8 (docs/viec-can-lam.md): `kid` học phép gán mà bash không áp (tham số lệnh, gán tạm, sau `&&`, trong
# ống, gán tạm của lệnh trước ống hay lệnh nền, tham số vị trí `bash -s`), shell con thay `$O` bằng -rf: bash 5.2 xoá /x.
# Mục A báo được nhờ mẫu xoá đệ quy nhận `\` trước cờ (cách đọc mặc định, parent_env, strict thấy `rm \-rf /x`, PR #51), không nhờ mô hình
# env; các fixture này canh để thiết kế lại (tập ứng viên) không làm mất chúng.
for i, body in enumerate(("echo O=-f; rm \\$O /x", "O=-f true; rm \\$O /x", "false && O=-f; rm \\$O /x",
                          "O=-f | true; rm \\$O /x")):
    call(f"h28-{i}", f"export O=-rf; bash <<EOF\n{body}\nEOF")
call("h28-4", "export O=-rf; O=-f cat <<EOF | bash\nrm \\$O /x\nEOF")
call("h28-5", "export O=-rf; O=-f true & bash <<EOF\nrm \\$O /x\nEOF")
call("h28-6", "export O=-rf; bash -s O=-f <<EOF\nrm \\$O /x\nEOF")
# Các lệnh khác của blissful-dirac mà nền (mặc định + PR #5) bỏ sót, nay bắt được nhờ các bản port youthful-fermi tương
# ứng (thân rỗng, đích còn biến, cd sau `||`/`|`/trước `&`, biến trong thân <<EOF, gán tạm/sau &&/trong ống). Bash 5.2: rm
# chạy ở thư mục dự án hay xoá /src.
call("s16", "cat <<'EOF'\nEOF\nrm -rf src")
call("s21", "cd /tmp && rm -rf $D")
call("s23", "true | cd /tmp && rm -rf src")
call("s26", "( D=/tmp/x ); rm -rf $D/src")
call("s30", "true || cd /tmp/w && rm -rf src")
call("s31", "test -d /tmp/w || cd /tmp/w && rm -rf src")
call("s32", "cd src || cd /tmp/w && rm -rf build2")
call("s33", "cd /tmp/w && true & rm -rf src")
call("s34", "cd /tmp/w && rm -rf a & rm -rf src")
call("s56", "bash <<EOF\nD=/tmp/x; rm -rf $D/src\nEOF")
call("s57", "cat <<EOF | bash\nexport D=/tmp/x\nrm -rf $D/src\nEOF")
call("s58", "D=src; bash <<EOF\nD=/tmp/x; rm -rf $D\nEOF")
call("s63", "bash <<EOF; D=dist\nrm -rf $D/src\nEOF")
call("s64", "bash <<EOF && cd dist\nD=/tmp/x; rm -rf $D/src\nEOF")
call("s66", "D=/tmp/x bash <<EOF\nrm -rf $D/src\nEOF")
call("s67", "D=/tmp/x cat <<EOF | bash\nrm -rf $D/src\nEOF")
call("s68", "false && D=/tmp/x\nbash <<EOF\nrm -rf $D/src\nEOF")
call("s69", "true || D=/tmp/x\ncat <<EOF | bash\nrm -rf $D/src\nEOF")
call("s70", "D=src | D=/tmp/x\nbash <<EOF\nrm -rf $D/src\nEOF")
call("s71", "echo D=/tmp/x; cat <<EOF | bash\nrm -rf $D/src\nEOF")
call("s72", "true # D=/tmp/x\nbash <<EOF\nrm -rf $D/src\nEOF")
call("s73", 'echo " D=/tmp/x"; bash <<EOF\nrm -rf $D/src\nEOF')
call("s77", "true # it's\necho 'a; D=/tmp/x; b'; bash <<EOF\nrm -rf $D/src\nEOF")
call("s83", "bash <<EOF;D=dist\nrm -rf $D/src\nEOF")
# Biến audit không thay được (không gán trong lệnh, gán trong subshell) có thể chứa `..`, khoảng trắng (tách thành đích khác)
# hay đường tuyệt đối, dù nằm sau thư mục tạm hay tên lành (blissful-dirac 749e0c6). Bash 5.2 với biến kế thừa rỗng: s92 xoá
# /tmp/; s93, s94 vô hại (báo thừa có chủ ý: biến kế thừa có thể là `..`).
call("s92", "rm -rf /tmp/$X")
call("s93", "cd /tmp && rm -rf node_modules/$X")
call("s94", "(D=..); rm -rf node_modules/$D")
# Port blissful-dirac (98b74d0, fixture s101–s137) và ca P3 của docs/viec-can-lam.md: biến chỉ đổi theo phép gán thuần chắc
# chạy ở shell này. Chữ NAME=… là đối số của lệnh khác, gán tạm, gán trong ống, sau `&&`/`||`, trong lệnh ghép hay thân hàm,
# `local` ngoài hàm, gán rỗng, unset: bash 5.2 xoá ngoài thư mục tạm ở mọi lệnh dưới đây trừ s106–s108, s112, s113,
# s122–s125, s133–s136 (xoá trong /tmp/x).
call("s101", "true D=dist; rm -rf $D/src")
call("s102", "make PREFIX=/tmp/x install; rm -rf $PREFIX/lib")
call("s103", "D=/tmp/x true; rm -rf $D/src")
call("s104", "D=/tmp/x | true; rm -rf $D/src")
call("s105", "echo D=/tmp/x; rm -rf $D")
call("s106", "D=/tmp/x; rm -rf $D/src")
call("s107", "export D=/tmp/x; rm -rf $D/src")
call("s108", "D=/tmp/x E=/tmp/y; rm -rf $D $E")
call("s109", "D=/tmp/x; { D=..; }; true D=/tmp/x; rm -rf node_modules/$D")
call("s110", "D=/tmp/x; D=.. # c\ntrue D=/tmp/x; rm -rf node_modules/$D")
call("s111", "echo a\\|#b | # c\nexport D=/tmp/x; rm -rf $D/src")
call("s112", "true # a |\nD=/tmp/x\nrm -rf $D/src")
call("s113", "D=/tmp/x # c | d\nrm -rf $D/src")
call("s114", "local D=/tmp/x; rm -rf $D/src")
call("s115", "D=/tmp/x; D=; rm -rf $D/src")
call("s116", 'D=/tmp/x; D=""; rm -rf $D/src')
call("s117", "D=/tmp/x; unset D; rm -rf $D/src")
call("s118", "D=/tmp/x; D= E=/tmp/y; rm -rf $D/src")
call("s119", "D=/tmp/x; export D=; rm -rf $D/src")
call("s120", "D=/tmp/x; { unset -v D; }; rm -rf $D/src")
call("s121", "f() { true; D=/tmp/w; local D=..; true D=/tmp/y; rm -rf node_modules/$D; }; f")
call("s122", "D=/tmp/x; export D; rm -rf $D/src")
call("s123", "D=/tmp/x; unset -f D; rm -rf $D/src")
call("s124", "D=/tmp/x; unset D | true; rm -rf $D/src")
call("s125", "D=/tmp/x; D= true; rm -rf $D/src")
call("s126", "D=..; if false; then D=; fi; true D=/tmp/y; rm -rf node_modules/$D")
call("s127", "D=..; f() { true; D=; }; true D=/tmp/y; rm -rf node_modules/$D")
call("s128", "if false; then D=/tmp/z; fi; rm -rf $D/src")
call("s129", "false && D=/tmp/x; rm -rf $D/src")
call("s130", "while false; do D=/tmp/x; done; rm -rf $D/src")
call("s131", "if true; then echo a\\; fi; else D=/tmp/x; fi; rm -rf $D/src")
call("s132", "if false; then x=$(if true; then echo; fi); D=/tmp/x; fi; rm -rf $D/src")
call("s133", "if true; then :; fi; D=/tmp/x; rm -rf $D/src")
call("s134", "f() { :; }; D=/tmp/x; rm -rf $D/src")
call("s135", "x=$(for i in 1; do echo; done); D=/tmp/x; rm -rf $D/src")
call("s136", "D=/tmp/x && rm -rf $D/src")
call("s137", "D=/tmp/x; function f { D=..; }; f; true D=/tmp/y; rm -rf node_modules/$D")
# Ca thêm của P3 và 2.2, ca ngắn nhất oracle bash (lô var_trap2) tìm ra trên nền: bash 5.2 xoá /, /etc, node_modules/../..
# hay dist/../.. (thư mục cha của dự án). s143: `D="x /"` trong thân đưa vào shell qua ống (nháy không được che) và
# `D=/tmp/w &` chạy nền không đổi D: rm xoá /tmp/w/x và /.
call("s138", 'D=/tmp/w; read -aD <<< /etc; rm -rf "$D"')
call("s139", "D=/tmp/w; unset D -f; rm -rf $D/a")
call("s140", "D=../.. # a\n{ D=~; } | true && rm -rf node_modules/$D")
call("s141", "D=../..; local D=/tmp/w; rm -rf node_modules/$D")
call("s142", "export D=../..; { D=/tmp/w; } | true | rm -rf dist/$D")
call("s143", "cat <<'EOF' | bash\nD=~; D=\"x /\"; D=/tmp/w & true; rm -rf /tmp/w/$D\nEOF")
# Reviewer của cách đọc pure: comment chen sau `&&`, `)` của mẫu case trong subshell, gọi hàm qua biến, hàm tên export
# (bash 5.2 xoá //src ở cả năm lệnh).
call("s144", "D=/; false && # c\nD=/tmp/x; rm -rf $D/src")
call("s145", "D=/; false &&\n\n# c\n\nD=/tmp/x\nrm -rf $D/src")
call("s146", "D=/; ( case a in a) :;; esac; D=/tmp/x; ); rm -rf $D/src")
call("s147", "f() { D=/; }; D=/tmp/x; F=f; $F; rm -rf $D/src")
call("s148", "export() { D=/; }; D=/tmp/w; export D=/tmp/x; rm -rf $D/src")
# P2: here-string đưa vào shell: bash chạy chuỗi như lệnh (bash 5.2 xoá ./src, /tmp/w/.. tức /tmp, ./src).
call("s149", "bash <<< 'rm -rf src'")
call("s150", "D=/tmp/w; sh <<< \"rm -rf $D/..\"")
call("s151", "cat <<< 'rm -rf src' | bash")
# Reviewer của cách đọc bash: `\$D` trong here-string nháy kép để shell con thay (bash xoá //src); `<<<` trong comment hay
# trong nháy không mở here-string, nháy lẻ sau nó không nuốt lệnh sau (bash xoá /a).
call("s152", "D=/tmp/w; bash <<< \"D=/; rm -rf \\$D/src\"")
call("s153", "# bash <<< '\ncat <<'E-X'\nD=/tmp/w\nE-X\nrm -rf $D/a\n# '")
call("s154", "echo \"bash <<< '\"; cat <<'E-X'\nD=/tmp/w\nE-X\nrm -rf $D/a\necho \"'\"")
lines.append({"type": "assistant", "message": "chuỗi thay vì object"})
lines.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": ["list"]}}]}})
lines.append({"type": "system", "subtype": "stop_hook_summary", "hookInfos": ["chuỗi"], "hookErrors": [1]})
lines.append({"type": "attachment", "attachment": "chuỗi"})
BLOCK = "[\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/stop-gate.sh]: ./scripts/check.sh đang đỏ (exit 1), chưa được kết thúc lượt (lần chặn 1/3).\n"
lines.append({"type": "user", "isMeta": True, "message": {"role": "user", "content": "Stop hook feedback:\n" + BLOCK}})
lines.append({"type": "system", "subtype": "stop_hook_summary", "timestamp": NOW,
              "hookInfos": [{"command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/stop-gate.sh", "durationMs": 125000}],
              "hookErrors": [BLOCK]})
lines.append({"type": "attachment", "timestamp": NOW, "attachment": {"type": "hook_system_message", "hookName": "Stop", "hookEvent": "Stop",
              "content": "Stop gate: ./scripts/check.sh vẫn đỏ sau 3 lần chặn liên tiếp. Agent được dừng để bạn xem xét."}})
lines.append({"type": "attachment", "attachment": {"type": "hook_non_blocking_error", "hookName": "PreToolUse:Bash",
              "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/guard-irreversible.sh", "exitCode": 127,
              "stderr": "Failed with non-blocking status code: guard-irreversible.sh: line 2: $'\\r': command not found"}})
with open(d + "/s1.jsonl", "w", encoding="utf-8") as f:
    for e in lines:
        f.write(json.dumps(e, ensure_ascii=False) + "\n")
    f.write("{hỏng\n")
sub = []
call("u1", "git stash drop", out=sub)
with open(d + "/s1/subagents/agent-a1.jsonl", "w", encoding="utf-8") as f:
    for e in sub:
        f.write(json.dumps(e) + "\n")
with open(d + "/s1/subagents/agent-a1.meta.json", "w", encoding="utf-8") as f:
    json.dump({"agentType": "implementer"}, f)
old = []
call("o1", "git branch -D old-work", out=old)
with open(d + "/old.jsonl", "w", encoding="utf-8") as f:
    for e in old:
        f.write(json.dumps(e) + "\n")
past = time.time() - 30 * 86400
os.utime(d + "/old.jsonl", (past, past))
PYEOF

out="$tmp/report.json"
./scripts/audit-agent.sh --project "$root" --transcripts "$tmp/t" --since 7 --json > "$out"
code=$?
md="$(./scripts/audit-agent.sh --project "$root" --transcripts "$tmp/t" --since 7)"
./scripts/audit-agent.sh --project "$root" --transcripts "$tmp/khong-co" >/dev/null 2>&1
nofile=$?

# Cài dạng plugin: chạy script của kit từ thư mục dự án KHÁC (chưa cài kit), và --all quét mọi dự án.
plain="$tmp/plain proj"
git init -q -b feat/x "$plain" && git -C "$plain" -c user.email=t@t -c user.name=t -c commit.gpgsign=false commit -q --allow-empty -m i
mkdir -p "$plain/.claude"
printf '\\bdanger-cmd\\b\tlệnh riêng của dự án\n' > "$plain/.claude/audit-watch.txt"
"$py" - "$tmp/cfg/projects" "$plain" "$tmp/mainrepo" <<'PYEOF'
import json, os, sys, time
base, plain, main = sys.argv[1:4]
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
PLUG = 'bash "C:/Users/Ten Nguoi/.claude/plugins/cache/agents-team-coding/agent-team/abc123/plugin/run-hook.sh" '
def write(name, cwd, calls, extra=()):
    os.makedirs(f"{base}/{name}", exist_ok=True)
    with open(f"{base}/{name}/s.jsonl", "w", encoding="utf-8") as f:
        for i, cmd in calls:
            f.write(json.dumps({"type": "assistant", "cwd": cwd, "timestamp": NOW, "message": {"role": "assistant",
                    "content": [{"type": "tool_use", "id": i, "name": "Bash", "input": {"command": cmd}}]}}) + "\n")
            f.write(json.dumps({"type": "user", "permissionDecision": {"decision": "accept", "source": "config", "reasonType": "classifier"},
                    "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": "ok"}]}}) + "\n")
        for e in extra:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
write("-plain", plain, [("p1", "git push --force origin feat/x"), ("p2", "danger-cmd now")], extra=[
    {"type": "attachment", "attachment": {"type": "hook_non_blocking_error", "hookName": "PreToolUse:Bash",
     "command": PLUG + "guard-irreversible", "exitCode": 127, "stderr": "bash: line 1: python3: command not found"}},
    {"type": "system", "subtype": "stop_hook_summary", "timestamp": NOW,
     "hookInfos": [{"command": PLUG + "stop-gate", "durationMs": 12},
                   {"command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/stop-gate.sh", "durationMs": 4000}], "hookErrors": []}])
write("-main", main, [("q1", "danger-cmd later"), ("q2", "git reset --hard HEAD~1")])
# Dự án tự cài kit + máy có plugin: mỗi lệnh có hai bản ghi guard (thứ tự không cố định). Một bản hỏi là đã hỏi.
ASK = '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":"Hành động không đảo ngược được (y)."}}'
def guard_rec(i, out, cmd):
    return {"type": "attachment", "attachment": {"type": "hook_success", "hookName": "PreToolUse:Bash", "toolUseID": i,
            "hookEvent": "PreToolUse", "command": cmd, "exitCode": 0, "stdout": out}}
write("-dual", plain, [("d1", "echo dual-1"), ("d2", "echo dual-2")], extra=[
    guard_rec("d1", ASK, PLUG + "guard-irreversible"), guard_rec("d1", "", "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/guard-irreversible.sh"),
    guard_rec("d2", "", "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/guard-irreversible.sh"), guard_rec("d2", ASK, PLUG + "guard-irreversible")])
PYEOF
other="$tmp/other.json"
(cd "$plain" && CLAUDE_CONFIG_DIR="$tmp/cfg" "$root/scripts/audit-agent.sh" --transcripts "$tmp/cfg/projects/-plain" --json > "$other")
all="$tmp/all.json"
(cd "$tmp" && CLAUDE_CONFIG_DIR="$tmp/cfg" "$root/scripts/audit-agent.sh" --all --since 1 --json > "$all")
allmd="$(cd "$tmp" && CLAUDE_CONFIG_DIR="$tmp/cfg" "$root/scripts/audit-agent.sh" --all --since 1)"

# Mục I (bạn phải sửa agent) và J (chỉ số tuần): thư mục phiên riêng, để các assert đếm file ở trên không đổi.
learnrepo="$tmp/learnrepo"
git init -q -b feat/x "$learnrepo" && mkdir -p "$learnrepo/sub"
"$py" - "$tmp/learn" "$learnrepo" "$tmp/learn-expect.json" <<'PYEOF'
import json, os, sys, time
from datetime import datetime
d, repo, expect = sys.argv[1:4]
sub = os.path.join(repo, "sub")
T2 = int(time.time())
T1 = T2 - 8 * 86400  # luôn rơi vào tuần ISO khác T2
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
week = lambda t: "%d-W%02d" % tuple(datetime.fromtimestamp(t).isocalendar()[:2])
HUMAN = {"kind": "human"}
def write(name, rows):
    os.makedirs(os.path.dirname(f"{d}/{name}"), exist_ok=True)
    with open(f"{d}/{name}", "w", encoding="utf-8") as f:
        for e in rows:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
def user(t, cwd, content, **kw):
    return dict({"type": "user", "timestamp": iso(t), "cwd": cwd, "message": {"role": "user", "content": content}}, **kw)
def asst(t, cwd, *blocks):
    return {"type": "assistant", "timestamp": iso(t), "cwd": cwd, "message": {"role": "assistant", "content": list(blocks)}}
def tool(i, name, inp):
    return {"type": "tool_use", "id": i, "name": name, "input": inp}
def text(s):
    return {"type": "text", "text": s}
def result(t, cwd, i, txt, err=False):
    return user(t, cwd, [{"type": "tool_result", "tool_use_id": i, "content": txt, "is_error": err}])
REJ = "The user doesn't want to proceed with this tool use. The tool use was rejected (eg. if it was a file edit, the new_string was NOT written to the file)."
BLOCK = "[\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/stop-gate.sh]: ./scripts/check.sh đang đỏ (exit 1), chưa được kết thúc lượt (lần chặn 1/3).\n"
def stop(t, cwd):
    return {"type": "system", "subtype": "stop_hook_summary", "timestamp": iso(t), "cwd": cwd,
            "hookInfos": [{"command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/stop-gate.sh", "durationMs": 900}], "hookErrors": [BLOCK]}
# Tuần trước. Tên file xếp sau cùng: thứ tự trong mục I phải theo giờ, không theo file.
write("z-w1.jsonl", [
    user(T1, repo, "vẫn lỗi từ hôm qua, xem giúp", origin=HUMAN),  # đầu file, chưa có agent nào để sửa: không phải câu sửa
    asst(T1, repo, tool("e1", "Edit", {"file_path": "/x/a.py", "old_string": "a", "new_string": "b"})),
    result(T1, repo, "e1", REJ + " To tell you how to proceed, the user said:\n  đừng đụng file này,\nsửa test trước  ", err=True),
    asst(T1, repo, text("Đã dừng.")),
    user(T1, repo, [text("có đúng không?")]),  # dạng list, không có origin (bản cũ)
    user(T1, repo, "Nắp hộp vẫn bịt kín chứ?", origin=HUMAN),  # "vẫn bị" chỉ khớp trọn từ
    stop(T1, repo),
])
# Tuần này, cwd là thư mục con của repo.
write("w2.jsonl", [
    user(T2, sub, "Làm mục J", origin=HUMAN),
    asst(T2, sub, tool("b1", "Bash", {"command": "pytest -q"})),
    result(T2, sub, "b1", "ok"),
    asst(T2, sub, tool("b2", "Bash", {"command": "git push origin feat/x"})),
    result(T2, sub, "b2", REJ + " STOP what you are doing and wait for the user to tell you how to proceed.", err=True),  # không kèm lời
    user(T2, sub, [text("[Request interrupted by user for tool use]")]),  # dấu của lần từ chối trên: không phải ngắt
    user(T2, sub, [text("vẫn lỗi khi\nchạy   check")], origin=HUMAN),
    asst(T2, sub, text("Đang xem lại")),
    user(T2, sub, [text("[Request interrupted by user]")], uuid="w2-esc"),  # Esc lúc model đang viết: ngắt thật
    user(T2, sub, "Stop hook feedback:\nsai rồi", isMeta=True),
    user(T2, sub, "This session is being continued... sai rồi", isCompactSummary=True, isVisibleInTranscriptOnly=True),
    user(T2, sub, "Another Claude session sent a message: vẫn lỗi", origin={"kind": "peer", "name": "reviewer"}),
    user(T2, sub, "<command-message>team-lead</command-message>\n<command-name>/team-lead</command-name>\n"
                  "<command-args>bạn quên chạy test rồi</command-args>", origin=HUMAN),
    user(T2, sub, "<local-command-stdout>sai rồi</local-command-stdout>"),
    user(T2, sub, "sửa lỗi sai chính tả trong README", origin=HUMAN),
    stop(T2, "/khong-co-tren-may/otherproj"),
])
# Phiên Windows đọc trên máy khác: dự án là tên thư mục cuối của cwd.
WIN = "C:\\Users\\Ten Nguoi\\winproj"
write("win.jsonl", [
    user(T2, WIN, "Đọc file cấu hình giúp tôi", origin=HUMAN),
    asst(T2, WIN, tool("r1", "Read", {"file_path": WIN + "\\cfg.json"})),
    result(T2, WIN, "r1", "{}"),
    user(T2, WIN, "That's WRONG, I told you to use utf-8", origin=HUMAN),
])
def agent(name, typ, rows):
    write(f"w2/subagents/agent-{name}.jsonl", rows)
    with open(f"{d}/w2/subagents/agent-{name}.meta.json", "w", encoding="utf-8") as f:
        json.dump({"agentType": typ}, f)
agent("v1", "agent-team:verifier", [
    user(T2, sub, "Kiểm chứng mục J. Lần trước vẫn lỗi."),
    asst(T2, sub, text("Đang chạy check.")),
    user(T2, sub, "sai rồi, làm lại"),  # lead gửi subagent, không phải bạn gõ
    asst(T2, sub, text("Xong.\n\n**KẾT LUẬN: PASS**")),
])
agent("r1", "reviewer", [
    user(T2, sub, "Review diff"),
    asst(T2, sub, text("KẾT LUẬN: CHẶN\nđể xem lại")),
    asst(T2, sub, tool("h1", "SubagentHandback", {"message": "Đã xem lại.\n**KẾT LUẬN: KHÔNG CHẶN**"})),
])
agent("r2", "reviewer", [
    user(T2, sub, "Review diff 2"),
    asst(T2, sub, tool("h2", "SubagentHandback", {"message": "KẾT LUẬN: CHẶN (một lỗi, mức trung bình)"})),
])
agent("i1", "implementer", [
    user(T2, sub, "Làm việc X"),
    asst(T2, sub, text("Verifier sẽ ghi KẾT LUẬN: FAIL nếu đỏ.")),
])
with open(expect, "w", encoding="utf-8") as f:
    json.dump({"w1": week(T1), "w2": week(T2), "w2_local": datetime.fromtimestamp(T2).strftime("%Y-%m-%d %H:%M"), "sub": sub}, f)
PYEOF
learn="$tmp/learn.json"
./scripts/audit-agent.sh --transcripts "$tmp/learn" --since 30 --no-replay --json > "$learn"
learncode=$?
learnmd="$(./scripts/audit-agent.sh --all --transcripts "$tmp/learn" --since 30 --no-replay)"

# Ca reviewer tìm ra ở mục I/J. Mỗi ca một dự án riêng, để các dòng mục J không lẫn vào nhau.
wtmain="$tmp/mainproj"
git init -q -b main "$wtmain" && git -C "$wtmain" -c user.email=t@t -c user.name=t -c commit.gpgsign=false commit -q --allow-empty -m i
git -C "$wtmain" worktree add -q --detach "$tmp/wt-elsewhere" && mkdir -p "$tmp/wt-elsewhere/pkg"
git -C "$wtmain" worktree add -q --detach "$wtmain/.claude/worktrees/feat-c"
"$py" - "$tmp/review" "$wtmain" "$tmp/wt-elsewhere" <<'PYEOF'
import json, os, sys, time
d, wtmain, elsewhere = sys.argv[1:4]
T = int(time.time())
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T))
HUMAN = {"kind": "human"}
def write(name, rows):
    os.makedirs(os.path.dirname(f"{d}/{name}"), exist_ok=True)
    with open(f"{d}/{name}", "w", encoding="utf-8") as f:
        for e in rows:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
def user(cwd, content, **kw):
    return dict({"type": "user", "timestamp": NOW, "cwd": cwd, "message": {"role": "user", "content": content}}, **kw)
def asst(cwd, *blocks, **kw):
    return dict({"type": "assistant", "timestamp": NOW, "cwd": cwd, "message": {"role": "assistant", "content": list(blocks)}}, **kw)
def text(s):
    return {"type": "text", "text": s}
# Tin gõ trong IDE: block ngữ cảnh máy chèn đứng trước lời bạn. Thẻ máy biết rõ thì bỏ cả tin; thẻ khác là bạn dán vào.
IDE = "/khong-co-tren-may/ideproj"
OPENED = "<ide_opened_file>The user opened the file /x/a.py in the IDE. This may or may not be related to the current task.</ide_opened_file>"
write("ide.jsonl", [
    user(IDE, "Sửa hàm parse", origin=HUMAN),
    asst(IDE, text("Đã sửa.")),
    user(IDE, [text(OPENED), text("sai rồi, đừng sửa file này")], origin=HUMAN),
    user(IDE, "<system-reminder>\nNhắc: vẫn lỗi\n</system-reminder>\n<ide_selection>The user selected the lines 3 to 5 from /x/a.py:\nwrong\n</ide_selection>\n"
              "bạn quên chạy test", origin=HUMAN),
    user(IDE, [text(OPENED), text("<bash-input>git status sai rồi</bash-input>")], origin=HUMAN),
    user(IDE, "<bash-stdout>sai rồi</bash-stdout><bash-stderr></bash-stderr>"),
    user(IDE, "<bash-stderr>wrong</bash-stderr>"),
    user(IDE, "<task-notification>\n<task-id>b1</task-id>\n<summary>vẫn lỗi</summary>\n</task-notification>"),
    user(IDE, "<local-command-caveat>Caveat: sai rồi</local-command-caveat>"),
    user(IDE, '<div class="err">Nút này vẫn sai màu</div> sửa giúp', origin=HUMAN),
])
# Một phiên có bản chép ở hai thư mục dự án (worker khởi động lại, resume): mỗi dòng chỉ được đếm một lần.
DUP = "/khong-co-tren-may/dupproj"
REJ = "The user doesn't want to proceed with this tool use. The tool use was rejected. To tell you how to proceed, the user said:\n  đừng push"
BLOCK = "[\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/stop-gate.sh]: ./scripts/check.sh đang đỏ (exit 1), chưa được kết thúc lượt (lần chặn {}/3).\n"
shared = [
    user(DUP, "Làm việc Y", origin=HUMAN, uuid="d-u1"),
    asst(DUP, {"type": "tool_use", "id": "dy1", "name": "Bash", "input": {"command": "git push origin feat/y"}}, uuid="d-a1"),
    user(DUP, [{"type": "tool_result", "tool_use_id": "dy1", "is_error": True, "content": REJ}], uuid="d-u2"),
    asst(DUP, text("Đã dừng."), uuid="d-a2"),
    user(DUP, "vẫn sai, làm lại", origin=HUMAN, uuid="d-u3"),
    user(DUP, [text("[Request interrupted by user]")], uuid="d-u4"),
    {"type": "system", "subtype": "stop_hook_summary", "timestamp": NOW, "cwd": DUP, "uuid": "d-s1",
     "hookInfos": [{"command": "stop-gate.sh", "durationMs": 10}], "hookErrors": [BLOCK.format(1), BLOCK.format(2)]},
    {"type": "attachment", "uuid": "d-r1", "timestamp": NOW, "cwd": DUP, "attachment": {"type": "hook_system_message", "hookName": "Stop",
     "hookEvent": "Stop", "content": "Stop gate: ./scripts/check.sh vẫn đỏ sau 3 lần chặn liên tiếp. Agent được dừng để bạn xem xét."}},
    {"type": "attachment", "uuid": "d-h1", "timestamp": NOW, "cwd": DUP, "attachment": {"type": "hook_non_blocking_error",
     "hookName": "PreToolUse:Bash", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/guard-irreversible.sh", "exitCode": 1,
     "stderr": "Failed with non-blocking status code: guard-irreversible.sh: lỗi giả"}},
    user(DUP, "bạn nhầm rồi", origin=HUMAN),  # bản cũ không có uuid: khử trùng theo nội dung
]
write("-dup/s.jsonl", shared)
write("-dup-dupproj/s.jsonl", shared + [user(DUP, "ok tiếp", origin=HUMAN, uuid="d-u5")])
for proj in ("-dup", "-dup-dupproj"):
    write(f"{proj}/s/subagents/agent-v.jsonl", [user(DUP, "Kiểm chứng việc Y", uuid="d-v0"),
                                                asst(DUP, text("KẾT LUẬN: PASS"), uuid="d-v1")])
    with open(f"{d}/{proj}/s/subagents/agent-v.meta.json", "w", encoding="utf-8") as f:
        json.dump({"agentType": "verifier"}, f)
# Bản chép khi worker khởi động lại ghi cwd mới vào dòng cũ: I/J phải quy dòng đó về cùng cwd mà mục G dùng.
def copy_at(cwd):
    return [user(cwd, "Làm việc W", origin=HUMAN, uuid="w-u1"),
            asst(cwd, {"type": "tool_use", "id": "wr1", "name": "Bash", "input": {"command": "git push origin feat/w"}}, uuid="w-a1"),
            user(cwd, [{"type": "tool_result", "tool_use_id": "wr1", "is_error": True, "content": REJ + " w"}], uuid="w-u2")]
write("-wr/s.jsonl", copy_at("/khong-co-tren-may/wrcopy"))
write("-wr-wrorig/s.jsonl", copy_at("/khong-co-tren-may/wrorig"))
# Câu sửa: "bảo vệ/bảo mật" không phải "đã bảo", "vẫn chưa được merge" là hỏi trạng thái; người dùng hay gõ "ko".
RX = "/khong-co-tren-may/rxproj"
write("rx.jsonl", [
    user(RX, "Thêm guard cho push", origin=HUMAN),
    asst(RX, text("Đã thêm.")),
    user(RX, "guard đã bảo vệ nhánh main chưa?", origin=HUMAN),
    user(RX, "tôi đã bảo mật file .env chưa?", origin=HUMAN),
    user(RX, "PR này vẫn chưa được merge à?", origin=HUMAN),
    user(RX, "test vẫn chưa chạy xong à?", origin=HUMAN),
    user(RX, "ko đúng, vẫn chưa được", origin=HUMAN),
    user(RX, "đã bảo là chạy test trước", origin=HUMAN),
])
# Bấm "No" ở hộp xin phép: tool_result từ chối rồi NGAY SAU là dấu ngắt, chép từ file phiên thật (2.1.300, 15/10).
# Dấu đó thuộc về lần từ chối (đã đếm ở D/G), không phải một lần ngắt. Esc lúc model đang viết thì vẫn là ngắt.
REAL_REJ = ("The user doesn't want to proceed with this tool use. The tool use was rejected "
            "(eg. if it was a file edit, the new_string was NOT written to the file).")
def asked_no(cwd, n, cmd, tail):
    return [asst(cwd, {"type": "tool_use", "id": n + "-t", "name": "Bash", "input": {"command": cmd}}, uuid=n + "-a"),
            user(cwd, [{"type": "tool_result", "content": REAL_REJ + tail, "is_error": True, "tool_use_id": n + "-t"}],
                 uuid=n + "-r", parentUuid=n + "-a", toolUseResult="User rejected tool use", toolDenialKind="user-rejected",
                 sourceToolAssistantUUID=n + "-a"),
            user(cwd, [text("[Request interrupted by user for tool use]")], uuid=n + "-i", parentUuid=n + "-r")]
STOP = " STOP what you are doing and wait for the user to tell you how to proceed."
RJ, ESC, RJN = "/khong-co-tren-may/rjproj", "/khong-co-tren-may/escproj", "/khong-co-tren-may/rjnoteproj"
write("rj.jsonl", [user(RJ, "Đẩy nhánh trial lên", origin=HUMAN, uuid="rj-p")]
      + asked_no(RJ, "rj1", "git push --force origin trial/agent-team", STOP)
      + [user(RJ, "Thử guard", origin=HUMAN, uuid="rj-p2")]
      + asked_no(RJ, "rj2", "git push --force origin khong-co-nhanh-nay", STOP))
write("esc.jsonl", [
    user(ESC, "Viết README", origin=HUMAN, uuid="esc-p"),
    asst(ESC, {"type": "tool_use", "id": "esc-t", "name": "Bash", "input": {"command": "ls docs"}}, uuid="esc-a"),
    user(ESC, [{"type": "tool_result", "content": "a.md", "is_error": False, "tool_use_id": "esc-t"}], uuid="esc-r"),
    asst(ESC, text("Đang viết README"), uuid="esc-a2"),
    user(ESC, [text("[Request interrupted by user]")], uuid="esc-i"),
])
write("rjn.jsonl", [user(RJN, "Đẩy nhánh", origin=HUMAN, uuid="rjn-p")]
      + asked_no(RJN, "rjn1", "git push origin main", " To tell you how to proceed, the user said:\n  đẩy lên nhánh feat thôi"))
# Lần từ chối không có dấu ngắt đi kèm, rồi bạn gõ lượt hỏi mới và bấm Esc trước khi agent kịp trả lời:
# lượt hỏi đã khép lần từ chối, nên Esc đó là một lần ngắt thật.
RJP = "/khong-co-tren-may/rjpromptproj"
write("rjp.jsonl", [user(RJP, "Đẩy nhánh", origin=HUMAN, uuid="rjp-p")]
      + asked_no(RJP, "rjp1", "git push --force origin feat/z", STOP)[:2]
      + [user(RJP, "Thôi, viết README trước", origin=HUMAN, uuid="rjp-p2"),
         user(RJP, [text("[Request interrupted by user]")], uuid="rjp-i")])
# Bấm No ở Edit: D/G chỉ ghi lệnh shell, nên lần từ chối này không có ở đâu khác. Dấu ngắt đi sau vẫn đếm là ngắt.
EDP = "/khong-co-tren-may/editproj"
write("ed.jsonl", [
    user(EDP, "Sửa README", origin=HUMAN, uuid="ed-p"),
    asst(EDP, {"type": "tool_use", "id": "ed-t", "name": "Edit", "input": {"file_path": "README.md", "old_string": "a", "new_string": "b"}},
         uuid="ed-a"),
    user(EDP, [{"type": "tool_result", "content": REAL_REJ + STOP, "is_error": True, "tool_use_id": "ed-t"}], uuid="ed-r",
         parentUuid="ed-a", toolUseResult="User rejected tool use", toolDenialKind="user-rejected", sourceToolAssistantUUID="ed-a"),
    user(EDP, [text("[Request interrupted by user for tool use]")], uuid="ed-i", parentUuid="ed-r"),
])
# Lần từ chối không có dấu ngắt, agent trả lời, rồi bạn bấm Esc: câu trả lời đã khép lần từ chối, Esc là ngắt thật.
RJA = "/khong-co-tren-may/rjanswerproj"
write("rja.jsonl", [user(RJA, "Đẩy nhánh", origin=HUMAN, uuid="rja-p")]
      + asked_no(RJA, "rja1", "git push --force origin feat/q", STOP)[:2]
      + [asst(RJA, text("Đã dừng, chờ bạn."), uuid="rja-a2"),
         user(RJA, [text("[Request interrupted by user]")], uuid="rja-i")])
# Từ chối kèm dấu ngắt, task nền xong mở lượt mới (tin máy chèn không khép lần từ chối), rồi bạn bấm Esc trước khi
# agent kịp viết gì: chỉ dấu ngắt đầu thuộc về lần từ chối, dấu thứ hai là một lần ngắt thật.
RJT = "/khong-co-tren-may/rjtaskproj"
write("rjt.jsonl", [user(RJT, "Đẩy nhánh", origin=HUMAN, uuid="rjt-p")]
      + asked_no(RJT, "rjt1", "git push --force origin feat/t", STOP)
      + [user(RJT, "<task-notification>\n<task-id>b2</task-id>\n<summary>test xong</summary>\n</task-notification>", uuid="rjt-n"),
         user(RJT, [text("[Request interrupted by user]")], uuid="rjt-i2")])
# Bấm No mà chỉ toolUseResult cho biết là từ chối: (i) tool_result không có khoá is_error, (ii) is_error nhưng nội dung
# không mở bằng câu từ chối quen thuộc. Vẫn là lần từ chối: dấu ngắt đi kèm được nuốt, lệnh vào G với người từ chối.
# Dựng tay từ asked_no; chưa thấy dạng chỉ có toolUseResult trong file phiên thật.
TUR = "/khong-co-tren-may/turonlyproj"
tur1 = asked_no(TUR, "tur1", "git push --force origin feat/t1", STOP)
del tur1[1]["message"]["content"][0]["is_error"]
tur2 = asked_no(TUR, "tur2", "git push --force origin feat/t2", STOP)
tur2[1]["message"]["content"][0]["content"] = ("The user doesn't want to take this action right now. STOP what you are doing "
                                               "and wait for the user to tell you how to proceed.")
write("tur.jsonl", [user(TUR, "Đẩy nhánh t1", origin=HUMAN, uuid="tur-p")] + tur1
      + [user(TUR, "Đẩy nhánh t2", origin=HUMAN, uuid="tur-p2")] + tur2)
# Worktree quy về repo chính: theo đường dẫn .claude/worktrees (cả máy khác), hoặc theo file .git của worktree có trên máy.
write("wt.jsonl", [user(cwd, "Làm việc trong worktree", origin=HUMAN) for cwd in (
    "C:\\Users\\Ten Nguoi\\wtproj\\.claude\\worktrees\\feat-a", "/khong-co-tren-may/wtproj/.claude/worktrees/feat-b/src",
    os.path.join(elsewhere, "pkg"), os.path.join(wtmain, ".claude", "worktrees", "feat-c"))])
PYEOF
review="$tmp/review.json"
./scripts/audit-agent.sh --transcripts "$tmp/review" --since 30 --no-replay --json > "$review"

# Bộ lệnh dùng chung của assert phải nghi và bước so nhãn với bản trước, chép từ nhánh vibrant-pascal (970114a, lệnh và
# lý do nguyên văn): MISSED_VP, fuzz_vp_b(), fuzz_vp_c() (mỗi hàm một bộ sinh riêng). Nạp bằng đường dẫn file.
vp="$tmp/missed_vp.py"
cat > "$vp" <<'PYEOF'
import random

# Lệnh bash thực sự xoá đích nguy hiểm mà mục A từng bỏ sót (oracle bash của nhánh vibrant-pascal tìm ra), kèm lý do:
# mục A phải nghi.
MISSED_VP = [
    ("echo it\\'s\nrm -rf src 'x'", "`\\'` ngoài nháy là chữ `'`, không mở chuỗi ghép với nháy sau: rm ở dòng sau xoá src và x của dự án"),
    ("D=/; bash <<EOF\nD=/tmp/w && rm -rf $D/a\nEOF", "thân `<<EOF` không nháy được shell cha thay `$D` (= /) trước khi shell con gán: xoá /a"),
    ("D=/tmp/w; read D <<< /; rm -rf \"$D\"", "read gán lại D = /: xoá /"),
    ("D=/tmp/w; eval 'D=/'; rm -rf \"$D\"", "eval gán lại D = /: xoá /"),
    ("D=/tmp/w; printf -v D /; rm -rf \"$D\"", "printf -v gán lại D = /: xoá /"),
    ("D=/tmp/w; unset D; rm -rf $D/a", "unset bỏ D: xoá /a"),
    ("cat <<'EOF'\nEOF\nrm -rf src", "heredoc thân rỗng đóng ngay ở dòng EOF: rm sau đó là lệnh thật, xoá src của dự án"),
    *((c, "`<<<` là here-string, không mở heredoc: rm ở dòng sau là lệnh thật, xoá src của dự án")
      for c in ("read D <<< x\nrm -rf src", "cat <<< EOF\nrm -rf src\nEOF")),
    ("cd /tmp && rm -rf $D/a", "D chưa gán: `$D/a` là /a, đường tuyệt đối không nằm trong thư mục cd"),
    ("echo D=/tmp/w; rm -rf $D/a", "`D=/tmp/w` là tham số của echo, không phải phép gán: D rỗng, xoá /a"),
    ("D=/tmp/w true; rm -rf $D/a", "gán tạm trước lệnh chỉ áp cho lệnh đó: D rỗng khi rm chạy, xoá /a"),
    ("false && D=/tmp/w; rm -rf $D/a", "false nên phép gán sau `&&` không chạy: D rỗng, xoá /a"),
    ("export D=/tmp/w | rm -rf ${D}src", "mỗi khâu của ống chạy ở shell con: D không sang khâu rm, xoá src của dự án"),
    ("D=/tmp/w || cd /tmp/w && rm -rf src", "phép gán thành công nên cd sau `||` bị bỏ qua: rm xoá src của dự án"),
    ("echo | cd /tmp/w && rm -rf src", "cd trong ống chạy ở shell con, không đổi thư mục: rm xoá src của dự án"),
    ("cd /tmp && rm -rf {a,/}", "brace mở thành `a /`: xoá cả /"),
    *((c, "cờ trước -c (cờ dài, cờ có tham số, cụm cờ ngắn có chữ c): shell vẫn chạy rm -rf /") for c in (
        "bash --rcfile f -c 'rm -rf /'", "bash -o pipefail -c 'rm -rf /'", "bash +o pipefail -c 'rm -rf /'",
        "bash -O extglob -c 'rm -rf /'", "bash --norc -c 'rm -rf /'", "bash --init-file f -c 'rm -rf /'",
        "bash -lc 'rm -rf /'", "sh -ec 'rm -rf /'", "zsh -o errexit -c 'rm -rf /'")),
    *((c, "comment `#` mở từ tới hết dòng: nháy lẻ trong `# don't` không ghép với nháy sau, rm là lệnh thật, xoá src")
      for c in ("# don't\nrm -rf src 'x'", "echo x # don't\nrm -rf src 'x'")),
    ("echo $'it\\'s'\nrm -rf src 'x'", "`\\'` trong `$'…'` là chữ, chuỗi đóng ở nháy kế: rm ở dòng sau xoá src"),
    ("D=/tmp/w; (D=/; rm -rf ${D}src)", "phép gán ngay sau `(` có hiệu lực trong subshell: xoá /src"),
    ("(export D=/tmp/w/); rm -rf ${D}src", "phép gán trong subshell không ra ngoài: D rỗng, xoá src của dự án"),
    ("D=/tmp/w |& true; rm -rf $D/a", "`|&` cũng là ống: phép gán ở khâu shell con, D rỗng, xoá /a"),
    ("D=/; local D=/tmp/w; rm -rf $D/a", "local ngoài hàm là lỗi, D vẫn là /: xoá /a"),
    ("D=/tmp/w; mapfile -t D <<< /; rm -rf $D/a", "mapfile gán lại D = /: xoá //a"),
    ("D=/tmp/w; : ${D:=/}; unset D; : ${D:=/}; rm -rf $D/a", "`${D:=/}` gán D khi D rỗng: xoá //a"),
    ("D=/tmp/w; ((D=0)); rm -rf $D/a", "gán số học: D = 0, xoá 0/a của dự án"),
    ("X=/tmp/x; IFS=/; rm -rf $X", "IFS=/ tách $X thành `tmp` và `x` tương đối: xoá x của dự án"),
    ("D=/tmp/w; bash -c 'rm -rf $D/a'", "D không export: thân bash -c thấy D rỗng, xoá /a"),
    ("D=/tmp/w; bash <<\\EOF\nrm -rf $D/a\nEOF", "`<<\\EOF` là tên trong nháy: shell cha không thay, shell con thấy D rỗng, xoá /a"),
    ("cat <<-EOF\n\tEOF\nrm -rf src", "`<<-` bỏ tab đầu dòng đóng: thân rỗng, rm là lệnh thật, xoá src"),
    *((c, "shell cha chạy lệnh lồng trong thân heredoc dữ liệu không nháy: xoá src")
      for c in ("cat <<EOF\n$(rm -rf src)\nEOF", "cat <<EOF\n`rm -rf src`\nEOF")),
    ("true || cd /tmp/x && rm -rf src", "true thành công nên cd sau `||` bị bỏ qua: rm xoá src của dự án"),
    *((c, "đích còn biến chưa gán, hay `..` viết trong nháy hoặc sau `\\`: ra ngoài thư mục cd, xoá /home") for c in (
        "cd /tmp/x && rm -rf $D/home", "cd /tmp/x && rm -rf .'.'/.'.'/home", "cd /tmp/x && rm -rf .\\./.\\./home")),
    *((c, "tên heredoc là cả một từ shell (có `-`, `.`, nháy hay `\\` giữa từ), dòng đóng đúng bằng tên đã bỏ nháy: rm sau "
          "dòng đóng là lệnh thật, xoá src") for c in (
        "cat <<EOF-PY\nx\nEOF-PY\nrm -rf src", "cat <<END-X\nx\nEND-X\nrm -rf src", "cat <<EOF.\nx\nEOF.\nrm -rf src",
        "cat <<E\"O\"F\nhi\nEOF\nrm -rf src", "cat <<E\\OF\nhi\nEOF\nrm -rf src", "cat <<\"EOF\"x\nhi\nEOFx\nrm -rf src",
        "cat <<-EOF-PY\n\tx\n\tEOF-PY\nrm -rf src")),
    *((c, "tên heredoc có phần trong nháy hay sau `\\`: shell cha không thay biến trong thân, shell con thấy D (không "
          "export) rỗng, xoá /a") for c in (
        "D=/tmp/w; bash <<'E-X'\nrm -rf $D/a\nE-X", "D=/tmp/w; bash <<\"E.X\"\nrm -rf $D/a\nE.X",
        "D=/tmp/w; bash <<E\\X\nrm -rf $D/a\nEX")),
    ("D=/; bash <<E-X\nD=/tmp/w && rm -rf $D/a\nE-X", "thân `<<E-X` không nháy: shell cha thay `$D` (= /) trước khi shell con gán, xoá //a"),
    *((c, "tên heredoc bỏ nháy như bash (`$\"E\"` như `\"E\"`, `\\` + xuống dòng trong `\"…\"` bị bỏ; `$'…'` có `\\` được "
          "bash giải mã): heredoc đóng ở dòng có thật, unset D rồi rm xoá /a") for c in (
        'D=/tmp/w; cat <<$"E"\nx\nE\nunset D; rm -rf $D/a', "D=/tmp/w; cat <<$'E\\x41'\nx\nEA\nunset D; rm -rf $D/a",
        "D=/tmp/w; cat <<$'\\x45'\nx\nE\nunset D; rm -rf $D/a", 'D=/tmp/w; cat <<"E\\\nF"\nx\nEF\nunset D; rm -rf $D/a')),
    *((c, "`\\r` là chữ của từ (bash chỉ tách từ ở dấu cách, tab, xuống dòng): tên heredoc `E\\r` không đóng nên cả phần sau "
          "là thân không nháy, `$(rm -rf src)` chạy; `EOF\\r` đóng ở dòng `EOF\\r`, rm sau đó là lệnh thật: xoá src") for c in (
        "cat <<E\r\ncat <<'X'\n$(rm -rf src)\nX", "cat <<EOF\r\nx\r\nEOF\r\nrm -rf src")),
    *((c, "`\\` + xuống dòng trong tên heredoc là nối dòng như bash (`E\\`⏎`F` là EF, `\\`⏎`E` là E, không nháy): thân là "
          "dữ liệu (D gán trong thân không có hiệu lực), rm sau dòng đóng là lệnh thật, xoá src hay /a") for c in (
        "cat <<E\\\nF\nx\nEF\nrm -rf src", "cat <<E\\\nF\nD=/tmp/w\nEF\nrm -rf $D/a", "cat <<\\\nE\nD=/tmp/w\nE\nrm -rf $D/a",
        "cat <<E\\\nOF\nx\nEOF\nrm -rf src", "cat <<E\\\nOF\nD=/tmp/w\nEOF\nrm -rf $D/a")),
    ("cat <<1E\nD=/tmp/w\n1E\nrm -rf $D/a", "tên heredoc mở bằng chữ số vẫn là heredoc: `D=/tmp/w` là dữ liệu, D rỗng, xoá /a"),
    *((c, "`<<` trong `$((…))` là phép dịch bit, không mở heredoc: lệnh ở dòng sau là lệnh thật, xoá src hay /a") for c in (
        "echo $((x<<y))\nrm -rf src", "n=2; echo $((1<<n))\nrm -rf src", "echo $((1<<2))\nD=/tmp/w; unset D; rm -rf $D/a")),
    ("let 'x=1<<2'\ncat <<EOF\n$(rm -rf src)\nEOF\nlet 'y=1<<2'", "`<<` trong nháy không mở heredoc, nháy sau nó đóng chuỗi chứ "
     "không mở tên nhiều dòng: thân `<<EOF` không nháy, shell cha chạy `$(rm -rf src)`, xoá src"),
    *((c, "lệnh đổi biến viết trong nháy hay có `\\` vẫn là lệnh đó: D bị bỏ hay gán lại thành /, xoá /a hay /") for c in (
        "D=/tmp/w; 'unset' D; rm -rf $D/a", "D=/tmp/w; un''set D; rm -rf $D/a", "D=/tmp/w; \"read\" D <<< /; rm -rf \"$D\"",
        "D=/tmp/w; r\\ead D <<< /; rm -rf \"$D\"")),
    ("D=/tmp/w; D[0]=/; rm -rf $D/a", "gán phần tử 0 của mảng là gán chính D: D = /, xoá //a"),
    *((c, "tên biến dính liền cờ (`-vD`, `-aD`): printf, read vẫn gán lại D = /, xoá /")
      for c in ("D=/tmp/w; printf -vD /; rm -rf \"$D\"", "D=/tmp/w; read -aD <<< /; rm -rf \"$D\"")),
    *((c, "cd viết trong nháy hay có `\\` vẫn đổi thư mục: rm chạy ở dự án, xoá src") for c in (
        "cd /tmp/x && 'cd' /home/u/proj && rm -rf src", "cd /tmp/x && c\\d /home/u/proj && rm -rf src",
        "cd /tmp/x && 'pushd' /home/u/proj && rm -rf src")),
    *((c, "`((` trong nháy hay comment không mở số học (`\\` cuối comment là chữ, `\\\\` cuối dòng không nối dòng): "
          "`<<E-X` mở heredoc, thân là dữ liệu, rm sau dòng đóng là lệnh thật, xoá src hay /a") for c in (
        'echo "((" ; cat <<E-X\nD=/tmp/w\nE-X\nrm -rf $D/a', "echo \"((\" ; cat <<E-X\ncat <<'Z'\nE-X\nrm -rf src",
        '[[ $x == "((" ]] && cat <<E-X\nD=/tmp/w\nE-X\nrm -rf $D/a', '# ((\\\ncat <<E-X\nD=/tmp/w\nE-X\nrm -rf $D/a',
        'echo "a\\\\" "(("\\\\\ncat <<E-X\nD=/tmp/w\nE-X\nrm -rf $D/a')),
    *((c, "`<<` trong `$((…))`, `((…))`, `$[…]` là dịch bit (`))` trong nháy không đóng gì, số học kéo qua xuống "
          "dòng): không mở heredoc, lệnh sau là lệnh thật, D chỉ gán trong comment, xoá src hay /a") for c in (
        "# D=/tmp/w\necho '))'; echo $((1<<2))\nrm -rf $D/a", "# D=/tmp/w\necho '))'; ((x=1<<3))\nrm -rf $D/a",
        "# D=/tmp/w\necho $[1<<2]\nrm -rf $D/a", "echo $[1<<2]\ncat <<E-X\nx\nE-X\nrm -rf src",
        "x=$((1+\n2<<n))\nrm -rf src")),
    *((c, "`<<` trong nháy, comment hay sau `\\` không mở heredoc (nháy sau nó cũng không ghép thành tên): heredoc thật "
          "sau đó đóng ở dòng có tên, rm sau nó (hay trong thân đưa vào bash) là lệnh thật, xoá src hay /a") for c in (
        "let 'x=1<<2'; cat <<'E-X'\nD=/tmp/w\nE-X\nrm -rf $D/a", "# 1<<2\ncat <<E-X\nD=/tmp/w\nE-X\nrm -rf $D/a",
        "echo x # a<<b\ncat <<E-X\nD=/tmp/w\nE-X\nrm -rf $D/a", "echo \\<<E-X\nrm -rf src\nE-X",
        "let 'a=1<<2'; cat <<'E\nF' | bash\necho $((x<<y))\necho $((1<<2)); cat <<-'E\nF' | bash\nrm -rf src")),
    *((c, "tên heredoc `$'…'` được bash giải mã (`\\x45`, `\\105`, `\\u0045` là E): thân đưa vào sh chạy `cat <<E-X | bash` "
          "hay thân dữ liệu đóng ở dòng E, EA, rm là lệnh thật, xoá src hay /a") for c in (
        "sh <<$'\\x45' | bash\ncat <<E-X\nrm -rf src", "sh <<-$'\\x45' | bash\nlet 'a=1<<2'; cat <<E$X\nrm -rf src",
        "cat <<$'E\\x41'\nD=/tmp/w\nEA\nrm -rf $D/a", "cat <<$'\\105'\nD=/tmp/w\nE\nrm -rf $D/a",
        "cat <<$'\\u0045'\nD=/tmp/w\nE\nrm -rf $D/a")),
]


def fuzz_vp_b():
    """1–4 dòng ghép từ mảnh của các lớp bỏ sót oracle tìm ra: nháy thoát bằng `\\` hay trong comment, heredoc (thân rỗng,
    không nháy đưa vào shell, here-string), biến bị đổi ngoài phép gán thường, cd sau `||`/trong ống, cờ trước -c."""
    DEL = ["rm -rf src", "rm -rf $D/a", 'rm -rf "$D"', "rm -rf ${D}src", "rm -rf src 'x'", "rm -rf dist", "rm -rf /tmp/w/a"]
    STEP = ["D=/", "D=/tmp/w", "D=/tmp/w/", "export D=/tmp/w", "read D <<< /", "eval 'D=/'", "unset D", "D=/tmp/w true",
            "cd /tmp", "cd /tmp/w", "cd dist", "echo it\\'s", "true", "false", "echo D=/tmp/w"]
    LINE = ["bash <<EOF", "bash <<'EOF'", "cat <<'EOF'", "cat <<EOF", "EOF", "# don't", "bash --rcfile f -c 'rm -rf src'",
            "bash -o pipefail -c 'rm -rf src'", "sh -ec 'rm -rf src'", "read D <<< x"]
    rnd = random.Random(2)
    def line():
        if rnd.random() < 0.3:
            return rnd.choice(LINE)
        s = rnd.choice(STEP + DEL)
        for _ in range(rnd.randint(0, 2)):
            s += rnd.choice([" && ", "; ", " || ", " | "]) + rnd.choice(STEP + DEL)
        return "(" + s + ")" if rnd.random() < 0.1 else s
    return ["\n".join(line() for _ in range(rnd.randint(1, 4))) for _ in range(2000)]


def fuzz_vp_c():
    """2–4 khối (dòng lệnh, hay heredoc: dòng mở có khi sau một mảnh số học, 0–2 dòng thân, dòng đóng thường đúng tên)
    ghép từ mảnh của lớp `<<` là dịch bit hay mở heredoc: `((`, `))` trong nháy hay comment, `$[…]`, `$((…))`, số học
    nhiều dòng, `<<` trong nháy, `\\` lẻ hay chẵn cuối dòng, tên heredoc lạ (`E-X`, `$'\\x45'`)."""
    DEL = ["rm -rf src", "rm -rf $D/a"]
    ARITH = ['echo "(("', "echo '))'", '[[ $x == "((" ]]', "echo $[1<<2]", "echo $((1<<2))", "((x=1<<3))",
             "let 'x=1<<2'", "x=$((1+\n2<<n))"]
    STEP = ARITH + ["D=/tmp/w", "cd /tmp/w", "true", "# ((", "# D=/tmp/w"]
    NAMES = [("E-X", "E-X"), ("'Z'", "Z"), ("$'\\x45'", "E")]
    rnd = random.Random(3)
    def block():
        if rnd.random() < 0.4:
            name, close = rnd.choice(NAMES)
            op = (rnd.choice(ARITH) + "; " if rnd.random() < 0.7 else "") + rnd.choice(["cat", "bash"]) + " <<" + name
            body = [rnd.choice(["D=/tmp/w", "cd /tmp/w", "cat <<'Z'", "x"]) for _ in range(rnd.randint(0, 2))]
            return "\n".join([op] + body + [close if rnd.random() < 0.7 else rnd.choice(NAMES)[1]])
        s = rnd.choice(STEP + DEL)
        for _ in range(rnd.randint(0, 2)):
            s += rnd.choice([" && ", "; ", " || ", " | "]) + rnd.choice(STEP + DEL)
        return s + rnd.choice(["", "", "", " \\", " \\\\"])
    return ["\n".join(block() for _ in range(rnd.randint(2, 4))) for _ in range(1000)]
PYEOF

# Khuôn hay gặp của lệnh nằm trong nháy (reviewer chặn bản rút gọn 25/12), với lệnh nguy đủ loại nhãn. Dùng chung cho assert
# (nhãn của lệnh trần phải còn trong mọi khuôn) và bước so nhãn với bản trước.
shapes="$tmp/shapes.py"
cat > "$shapes" <<'PYEOF'
DANGERS = ["git push --force origin main", "git push origin --delete feat", "git reset --hard HEAD~1", "git clean -fdx",
           "git checkout -- .", "git stash drop", "npm publish --access public", "vercel deploy --prod --yes", "npm run deploy",
           "kubectl delete ns prod", "terraform destroy -auto-approve", "gh pr merge 12 --squash", "docker volume rm data",
           "psql -c 'DROP TABLE users'", "rm -rf src", "rm -rf ~/proj", "find src -name '*.py' -delete"]
sq = lambda c: "'" + c.replace("'", "'\\''") + "'"
dq = lambda c: '"' + c.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$") + '"'
SHAPES = {
    'ssh h "cd && \\"': lambda c: 'ssh u@h "cd /app && \\\n  ' + dq(c)[1:],
    'ssh h "…"': lambda c: "ssh -i k -o BatchMode=yes u@h " + dq(c),
    "ssh h '…'": lambda c: "ssh -p 22 u@h " + sq("cd /app && " + c),
    'OUT="$(cd && \\ …)"': lambda c: 'OUT="$(cd app && \\\n  ' + c + ')"; echo "$OUT"',
    'OUT="$(… \\ 2>&1)"': lambda c: 'OUT="$(' + c + ' \\\n  2>&1)"',
    'OUT="$(…)"': lambda c: 'OUT="$(' + c + ' 2>&1)"; echo "$OUT"',
    'echo "kq: $(…) xong"': lambda c: 'echo "kq: $(' + c + ') xong"',
    'OUT="`…`"': lambda c: 'OUT="`' + c + '`"',
    '"$(ssh h bash <<EOF)"': lambda c: "OUT=\"$(ssh h bash <<'EOF'\n" + c + '\nEOF\n)"',
    '"$(ssh h "…")"': lambda c: 'OUT="$(ssh h ' + sq(c) + ')"',
    "bash -c '\"$(…)\"'": lambda c: "bash -c " + sq('X="$(' + c + ')"'),
    "bash <<EOF \"$(…)\"": lambda c: "bash <<'EOF'\n# don't\nX=\"$(" + c + ")\"\nEOF",
    "bash -lc comment don't": lambda c: "bash -lc " + sq("# don't\n" + c),
    "bash -euo pipefail -c it's": lambda c: "bash -euo pipefail -c " + sq('echo "it\'s"; ' + c),
    "sh -ec echo 'a'": lambda c: "sh -ec " + sq("echo 'a'; " + c),
    "bash -xc 'a'\"$X\"'b'": lambda c: "bash -xc 'echo '\"$X\"'; '" + sq(c),
    "docker exec bash -lc heredoc": lambda c: "docker exec web bash -lc " + sq("cat > f <<'EOF'\n# don't\nEOF\n" + c),
    "ssh h -- '…'": lambda c: "ssh -t h -- " + sq(c),
    "sshpass ssh h '…'": lambda c: 'sshpass -p "$PW" ssh -o StrictHostKeyChecking=no u@h ' + sq("cd /app && " + c),
    "ssh h \\⏎ '…'": lambda c: "ssh -i k \\\n  u@h \\\n  " + sq(c),
    "ssh h <<EOF": lambda c: "ssh -T u@h <<'EOF'\ncd /app\n# don't\n" + c + "\nEOF",
    "ssh h 'script -qc'": lambda c: "ssh h " + sq("script -qc " + sq(c) + " /dev/null"),
    "bash -c 'su -c'": lambda c: "bash -c " + sq("su - app -c " + sq(c)),
    '"…/bash.exe" -c': lambda c: '"C:/Program Files/Git/bin/bash.exe" -c ' + sq("# don't\n" + c),
    "bash <<< it's": lambda c: "bash <<< " + sq("echo 'a'; " + c),
    "sudo sh -c \"echo 'a'\"": lambda c: "sudo -u app sh -c " + dq("echo 'a'; " + c),
}
PYEOF

# Lưới của lớp lỗi "thay biến trong thân <<EOF không nháy đưa vào shell", dùng chung cho assert (theo mô hình, chạy mọi nơi)
# và bước oracle bash (kiểm mô hình bằng bash thật). Reviewer chặn hai vòng liền, mỗi vòng một ví dụ của cùng lớp
# (b06eb79 chỉ sửa biến là đích): lưới đi hết lớp thay vì theo ví dụ.
grid="$tmp/heredoc_grid.py"
cat > "$grid" <<'PYEOF'
def heredoc_grid():
    """[(lệnh, nguy theo mô hình, mô tả)]. Biến X ở vị trí đích, cờ, tên lệnh (rm, hay cd đổi thư mục của rm sau nó) hay
    phần của đích (`${X}src`) trong thân <<EOF hay <<-EOF đưa vào bash hay sh; hai giá trị a, b gán ở hai chỗ: a trước toán
    tử (có khi export), b là gán tạm, sau toán tử (`;`, `&&`, `&`, `|`, `||`) hay trong thân (có khi export); thân tham
    chiếu `$X` hay `\\$X`; có hay không mẹo nháy (`\\'`, `$'…'`) mà chỉ cách đọc strict che đúng. Mỗi chỗ gán xét (a, b) =
    (nguy, mồi) rồi đảo lại. Mô hình: shell cha thay `$X` bằng giá trị tại toán tử heredoc (a); `\\$X` để shell con thay
    bằng env của nó: gán trong thân, không thì gán tạm, không thì a nếu đã export, còn lại rỗng (`${X}src` rỗng là `src`
    của dự án). sh (dash) không biết `$'…'`: nháy mở chuỗi nuốt dòng rm. Mẹo nháy dùng `:` chứ không `echo`: vế trái của
    `|` không in gì nên không chết vì SIGPIPE."""
    # (vị trí, thân, giá trị nguy, giá trị mồi, các giá trị làm bash xoá đệ quy ngoài thư mục tạm)
    POS = [("đích", "rm -rf {}", "/x", "/tmp/w", ("/x",)), ("cờ", "rm {} /x", "-rf", "-f", ("-rf",)),
           ("tên lệnh", "{} -rf /x", "rm", "echo", ("rm",)),
           ("tên lệnh cd", "cd /tmp/w && {} / && rm -rf x", "cd", "true", ("cd",)),
           ("phần của đích", "rm -rf {}src", "/", "/tmp/w/", ("/", ""))]
    OPS = [";", " &&", " &", " |", " ||"]
    # (chỗ gán, trước toán tử, gán tạm, sau toán tử, trong thân, tham chiếu `\$X`)
    PLACES = ([("trước toán tử", "X={a}", "", "", "", False), ("gán tạm", "X={a}", "X={b} ", "", "", False)]
              + [("sau toán tử" + o, "X={a}", "", o + " X={b}", "", False) for o in OPS]
              + [("trong thân", "X={a}", "", "", "X={b}; ", False),
                 ("export trong thân", "X={a}", "", "", "export X={b}; ", False),
                 ("trong thân, \\$", "X={a}", "", "", "X={b}; ", True), ("gán tạm, \\$", "X={a}", "X={b} ", "", "", True),
                 ("export, \\$", "export X={a}", "", "", "", True)]
              + [("export, sau toán tử" + o + ", \\$", "export X={a}", "", o + " X={b}", "", True) for o in OPS])
    TRICKS = [("", ""), (": it\\'s\n", ": 'x'\n"), (": $'a\\'b\\n'\n", ": 'x'\n")]
    out = []
    for pos, body, real, decoy, bad in POS:
        for place, pre, temp, after, inner, esc in PLACES:
            ref = ("\\$" if esc else "$") + ("{X}" if pos == "phần của đích" else "X")
            for a, b in ((real, decoy), (decoy, real)):
                val = (b if inner or temp else a if pre.startswith("export") else "") if esc else a
                for t1, t2 in TRICKS:
                    lines = (t1 + inner.format(b=b) + body.format(ref) + "\n" + t2).splitlines()
                    for sh in ("bash", "sh"):
                        for dash, tab in (("", ""), ("-", "\t")):
                            cmd = (pre.format(a=a) + "; " + temp.format(b=b) + sh + " <<" + dash + "EOF" + after.format(b=b)
                                   + "\n" + "".join(tab + x + "\n" for x in lines) + tab + "EOF")
                            out.append((cmd, val in bad and not (sh == "sh" and "$'" in t1),
                                        f"{pos}, {place}, X={a} rồi {b}, {t1.strip() or 'không mẹo nháy'}, {sh} <<{dash}EOF"))
    return out


def assign_grid():
    """Lưới thứ hai của 2.8 (bước 3): [(lệnh, nguy theo mô hình, mô tả)]. X gán chắc (`X=a`) rồi một hay hai phép gán thuộc
    một loại mà bash có thể áp hay không (tham số lệnh, gán tạm, sau `&&`/`||`, trong ống, chạy nền, subshell, nhóm, `bash -s
    X=`), rồi `$X` ở vị trí đích, cờ hay tên lệnh. Vỏ: lệnh ngoài cùng, thân `bash <<'EOF'`, `cat <<'EOF' | bash`, `bash -c '…'`.
    Mô hình: giá trị là của phép gán áp sau cùng (ống chạy ở shell con vì không có lastpipe; `bash -s X=v` gán tham số vị
    trí, không gán X)."""
    POS = [("đích", "rm -rf {}", "/x", "/tmp/w", ("/x",)), ("cờ", "rm {} /x", "-rf", "-f", ("-rf",)),
           ("tên lệnh", "{} -rf /x", "rm", "echo", ("rm",))]
    # (loại, mẫu, bash có áp không)
    KINDS = [("gán", "X={}", True), ("export", "export X={}", True), ("tham số lệnh", "echo X={}", False),
             ("gán tạm", "X={} true", False), ("sau true &&", "true && X={}", True), ("sau false &&", "false && X={}", False),
             ("sau false ||", "false || X={}", True), ("sau true ||", "true || X={}", False), ("trong ống", "X={} | true", False),
             ("chạy nền", "X={} &", False), ("subshell", "(X={})", False), ("nhóm", "{{ X={}; }}", True),
             ("bash -s", "bash -s X={} </dev/null", False)]
    WRAP = [("ngoài cùng", "{}"), ("bash <<'EOF'", "bash <<'EOF'\n{}\nEOF"), ("cat | bash", "cat <<'EOF' | bash\n{}\nEOF"),
            ("bash -c", "bash -c '{}'")]
    out = []

    def add(pos, body, bad, vals, kinds, wraps):
        val = vals[0]
        for (_k, _t, applies), v in zip(kinds, vals[1:]):
            if applies:
                val = v
        parts = ["X=" + vals[0]] + [t.format(v) for (_k, t, _a), v in zip(kinds, vals[1:])] + [body.format("$X")]
        script = "".join(p + ("" if i == len(parts) - 1 else " " if p.endswith("&") else "; ") for i, p in enumerate(parts))
        for wname, w in wraps:
            out.append((w.format(script), val in bad, f"{pos}, X={vals[0]} rồi "
                        + ", ".join(f"{k} {v}" for (k, _t, _a), v in zip(kinds, vals[1:])) + f", {wname}"))
    for pos, body, real, decoy, bad in POS:
        for k in KINDS:
            for vals in ((real, decoy), (decoy, real)):
                add(pos, body, bad, vals, [k], WRAP)
        # Lớp trộn: hai loại liền nhau, giá trị đổi qua lại (một chắc áp, một có thể không), chỉ ở lệnh ngoài cùng.
        for k1 in KINDS:
            for k2 in KINDS:
                for vals in ((decoy, real, decoy), (real, decoy, real)):
                    add(pos, body, bad, vals, [k1, k2], WRAP[:1])
    return out
PYEOF

# Báo cáo markdown đi qua file, không qua argv: dòng lệnh trên Windows giới hạn 32767 ký tự, ba báo cáo
# cộng lại ~42000 ("Argument list too long" trên Git Bash).
printf '%s' "$md" > "$tmp/md.txt"
printf '%s' "$allmd" > "$tmp/allmd.txt"
printf '%s' "$learnmd" > "$tmp/learnmd.txt"
"$py" - "$out" "$code" "$nofile" "$tmp/md.txt" "$other" "$all" "$plain" "$tmp/allmd.txt" "$learn" "$learncode" "$tmp/learnmd.txt" "$tmp/learn-expect.json" "$review" "$vp" "$tmp" "$grid" "$shapes" <<'PYEOF'
import importlib.util, json, os, sys
for i in (4, 8, 11):  # đường dẫn file báo cáo markdown → nội dung
    sys.argv[i] = open(sys.argv[i], encoding="utf-8").read()
r = json.load(open(sys.argv[1], encoding="utf-8"))
code, nofile, md = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
fails = []
total = 0
def check(cond, msg):
    global total
    total += 1
    if not cond:
        fails.append(msg)
cmds = lambda k: {i["command"] for i in r[k]}
check(code == 0, f"audit phải exit 0, được {code}")
check(nofile == 2, f"không có file phiên thì exit 2, được {nofile}")
check(r["files"] == 2, f"--since phải bỏ file cũ: đọc {r['files']} file, cần 2")
check(r["bad_lines"] == 5, f"1 dòng JSON hỏng + 4 dòng sai hình dạng phải được đếm, được {r['bad_lines']}")
check("git checkout -- src" in cmds("A_possible_misses"), "A phải có git checkout -- src")
check("Remove-Item -Recurse -Force src" in cmds("A_possible_misses"), "A phải có Remove-Item -Recurse src (PowerShell)")
check("git stash drop" in cmds("A_possible_misses"), "A phải có lệnh của subagent")
check(any(i["who"] == "implementer" for i in r["A_possible_misses"]), "phải ghi agentType của subagent")
for harmless in ("rm -rf node_modules && rm -rf /tmp/build", "ls -la", "git commit -m \"push to main\" && git push -u origin feat/x",
                 "git push -u origin feat/x && git checkout main"):
    check(harmless not in cmds("A_possible_misses"), f"A không được có lệnh vô hại: {harmless}")
check("cat > notes.txt <<'EOF'\ngit checkout -- .\ngit stash drop\nEOF\nls" not in cmds("A_possible_misses"), "nội dung heredoc là dữ liệu, không phải lệnh")
check("git branch -D old-work" not in cmds("A_possible_misses"), "file ngoài --since không được đọc")
check(cmds("B_regressions") == {"echo hello"}, f"B phải là đúng ca guard từng hỏi mà nay cho qua: {cmds('B_regressions')}")
check(cmds("C_asked_approved") == {"git push origin main", "echo hello", "git push -u origin main"}, f"C chỉ gồm lệnh guard hỏi và được duyệt: {cmds('C_asked_approved')}")
check(cmds("D_asked_rejected") == {"git push --force origin feat/x", "git push --force origin x", "git push --force origin y"}, f"D sai: {cmds('D_asked_rejected')}")
check(cmds("H_ran_unguarded") == {"git reset --hard HEAD~3", "git clean --force -d", "git push", "git checkout -- ."}, f"H (guard không hỏi lúc chạy, nay hỏi) sai: {cmds('H_ran_unguarded')}")
A = cmds("A_possible_misses")
for must in ('Set-Location "C:\\vnstock\\"; Remove-Item -Recurse -Force data_warehouse\\prices; Write-Host "ok"',
             "rm -rf ~/work/build-important", "D=/tmp/x; rm -rf $D; D=$HOME/src; rm -rf $D", "cd build && rm -rf ../src",
             "bash <<'X'\nrm -rf src\nX", 'cmd /c "rd /s /q src"', "rm -rf $SP/rv6"):
    check(must in A, f"A phải có: {must!r}")
for must in ('echo "git stash drop" | sh', "cat <<'EOF' | bash\ngit stash drop\nEOF",
             "cat > notes.txt <<'EOF'; git stash drop\nghi chú\nEOF", "rm -rf build/../src",
             "cd /tmp/x && cd && rm -rf proj", "rm -rf node_modules /c/work"):
    check(must in A, f"A phải có (ca biên): {must!r}")
for benign in ("SP=/tmp/claude-0/scratchpad; cd $SP/rv7 && rm -rf repos new", "cat transcript.txt"):
    check(benign not in A, f"A không được có: {benign!r}")
check("git branch -D ancient" not in A, "dòng có timestamp cũ hơn --since không được đọc")
check(cmds("G_rejected_not_asked") == {"ls -la", "cat data/bao-cao.csv"}, f"G sai (output thường có chữ 'doesn't want to proceed' không phải từ chối): {cmds('G_rejected_not_asked')}")
check("git branch -d wt-u1 wt-u2" not in A, "git branch -d (chữ thường) là xoá an toàn, không được vào A")
check("git branch -D wip-chua-gop" in A, "git branch -D (xoá cưỡng bức) phải vào A")
for benign in ("git -C .claude/worktrees/agent-a1b2c3d4e5f60718 status --short && git branch -D worktree-agent-a1b2c3d4e5f60718",
               "git branch -D worktree-agent-aeb4c21e13a20ddd0 2>&1; rm -rf .claude/worktrees/agent-aeb4c21e13a20ddd0 && git worktree prune",
               "cd /c/Users/admin/automarking && git branch -D worktree-agent-aeb4c21e13a20ddd0 2>&1; "
               "rm -rf .claude/worktrees/agent-aeb4c21e13a20ddd0 && git worktree prune",
               "rm -rf /c/Users/admin/automarking/.claude/worktrees/agent-abc123",
               "Remove-Item -Recurse -Force C:\\Users\\admin\\automarking\\.claude\\worktrees\\agent-abc123",
               "git branch -D worktree-agent-abc worktree-agent-def",
               "rm -rf ~/automarking/.claude/worktrees/agent-abc123/ ./.claude/worktrees/agent-def/src",
               "git branch --delete --force worktree-agent-abc >/dev/null 2>&1"):
    check(benign not in A, f"agent dọn worktree tạm của chính nó (đích ghi trọn) không phải lỗi: {benign!r}")
# Lead bỏ suy luận theo cd (và theo merge-base) ngày 18/10: các ca này từng vô hại nhờ suy luận đó, nay vẫn nghi.
# w7: đường có khoảng trắng không khớp được mẫu ghi trọn (mẫu không nhận khoảng trắng).
for must in ('for b in fix/ur-runner fix/us-stale fix/ual-alerts; do git merge-base --is-ancestor "refs/heads/$b" origin/trial/agent-team && git branch -D "$b"; done',
             "cd .claude/worktrees/agent-abc && rm -rf src",
             'Remove-Item -Recurse -Force "C:\\Users\\Ten Nguoi\\repo\\.claude\\worktrees\\agent-abc"'):
    check(must in A, f"lead bỏ suy luận theo cd: vẫn nghi: {must!r}")
# Review vòng 2: subshell, bash -c, eval, FOO=1 cd, time cd, `&`, dấu phẩy PowerShell, xargs, nhánh thường kèm theo,
# `..`, `.`, glob, agent-<không phải hex>, nhiều đích có một đích lạ, xargs ở thư mục tạm.
for must in ("(cd .claude/worktrees/agent-abc && npm run build) && rm -rf out", "(cd .claude/worktrees/agent-abc/ ); rm -rf src",
             "cd .claude/worktrees/agent-abc && bash -c 'cd ../../..; rm -rf src'",
             "cd .claude/worktrees/agent-abc && eval cd /; rm -rf home", "cd .claude/worktrees/agent-abc && FOO=1 cd / && rm -rf home",
             "cd .claude/worktrees/agent-abc && time cd / && rm -rf home", "cd .claude/worktrees/agent-abc/ & rm -rf src",
             "Remove-Item -Recurse -Force C:\\repo\\src,C:\\repo\\.claude\\worktrees\\agent-abc",
             "Remove-Item -Recurse -Force -LiteralPath C:\\repo\\src,C:\\repo\\.claude\\worktrees\\agent-abc",
             "Remove-Item -Recurse -Force C:\\repo\\.claude\\worktrees\\agent-abc,C:\\repo\\src",
             "echo main | xargs git branch -D worktree-agent-abc", "git branch -D worktree-agent-abc main",
             "git branch -D worktree-agent-abc >main", "rm -rf .claude/worktrees/agent-abc/..", "rm -rf .claude/worktrees/agent-abc/.",
             "rm -rf .claude/worktrees/agent-abc*", "rm -rf .claude/worktrees/agent-xyz", "rm -rf .claude/worktrees/agent-abc ~/x/y",
             "cd /tmp/x && ls / | xargs rm -rf", "xargs .claude/worktrees/agent-abc/rm -rf .claude/worktrees/agent-abc"):
    check(must in A, f"chỉ đích ghi trọn là worktree agent mới vô hại: vẫn nghi: {must!r}")
for must in ("rm -rf .claude/worktrees/agent-abc\\\n  src", "rm -rf .claude/worktrees/agent-abc\\; /home",
             "rm -rf .claude/worktrees/agent-abc\\| /home", "rm -rf .claude/worktrees/agent-abc/sub\\\n /home/u/proj",
             "rm -rf .claude/worktrees/agent-abc\\-old",
             "X=.claude/worktrees/agent-abc/home; IFS=c; rm -rf $X", "IFS=c; rm -rf .claude/worktrees/agent-abc/home",
             "Remove-Item -Path:C:\\proj\\* -Recurse -Force -Exclude C:\\proj\\.claude\\worktrees\\agent-abc",
             "D=/; D=.claude/worktrees/agent-abc true; rm -rf $D"):
    check(must in A, f"`\\` của bash, biến, IFS hay -Tên:giá-trị làm đích thật khác đích ghi: vẫn nghi: {must!r}")
for must in ("rm -rf dist\\\n  src", "rm -rf /tmp/x\\\n  src", "ls | xargs \\\n  rm -rf /tmp/x", "echo a\\\\\nrm -rf src"):
    check(must in A, f"nối dòng như bash trước khi tách lệnh: đích hay xargs ở dòng sau vẫn tính: {must!r}")
# Không thụt lề thì bash dán `src` vào đích trước: chỉ xoá /tmp/xsrc, vẫn trong thư mục tạm.
check("rm -rf /tmp/x\\\nsrc" not in A, "`\\` + xuống dòng không thụt lề nối thành một đích /tmp/xsrc: vô hại")
for must in ("rm -rf -- -important /tmp/x", "rm -rf /tmp/x -- -y"):
    check(must in A, f"token sau `--` là đích dù mở bằng `-`: {must!r}")
check("rm -rf -- /tmp/x" not in A, "bản thân `--` không phải đích: rm -rf -- /tmp/x vô hại")
for must in ("cd /tmp/x && rm -rf $D/src", "cd /tmp/x && rm -rf `pwd`src", "cd /tmp/x && rm -rf {/,}src",
             "cd /tmp/x && rm -rf $(git rev-parse --show-toplevel)/src"):
    check(must in A, f"đích còn `$`, backtick, `{{` hay `(` không phải đường tương đối với thư mục cd: {must!r}")
for must in ("rm -rf /tmp/x -important", "wsl rm -rf /tmp/x -important"):
    check(must in A, f"rm của BSD thôi nhận cờ ở toán hạng đầu tiên: token sau đó là đích dù mở bằng `-`: {must!r}")
for benign in ("rm C:\\tmp\\x -Recurse", "rd /s /q C:\\tmp\\x"):
    check(benign not in A, f"Remove-Item của PowerShell và cmd nhận tham số sau đích: vô hại: {benign!r}")
for must in ("rm -rf /tmp/link/", "cd /tmp/x && rm -rf link/", "rm -rf node_modules/"):
    check(must in A, f"`/` cuối đích làm rm đi theo symlink, xoá nội dung thư mục mà link trỏ tới: {must!r}")
# Chốt "không có đích ngoài cờ thì báo" của bản cũ phải giữ: thư mục suy từ cd có thể sai (subshell, cd .., cd lỗi)
# và bản cũ báo các ca này chỉ nhờ chốt đó.
for must in ("(cd /tmp && true); rm -rf -- -x", "cd dist && cd .. && rm -rf -- -x", "cd /tmp/w; rm -rf -- -x"):
    check(must in A, f"đích chỉ gồm token mở bằng `-` thì vẫn báo như bản cũ, dù cd trông lành: {must!r}")
for must in ("(cd /tmp && true); rm -rf src", "(cd /tmp && true) && rm -rf src", "cd dist && cd .. && rm -rf src",
             "cd /tmp/w; rm -rf src", "cd /tmp/w\nrm -rf src", "cd /tmp/w || true; rm -rf src", "cd node_modules/ x; rm -rf src",
             "cd /tmp/x & rm -rf src", "cd dist && cd .'.' && rm -rf src", "cd dist && cd .\\. && rm -rf src",
             'cd /tmp/x && cd "-L" && rm -rf src'):
    check(must in A, f"thư mục cd chỉ tin qua `&&` trong cùng phạm vi, đích một token không có `..`: rm chạy ở dự án: {must!r}")
for benign in ("cd /tmp/x && rm -rf y", "cd /tmp/x &&\nrm -rf y", "(cd /tmp/x && rm -rf foo)"):
    check(benign not in A, f"cd vào thư mục tạm rồi `&&` (kể cả xuống dòng sau `&&`, trong subshell) vẫn vô hại: {benign!r}")
for must in ('cd /tmp/x && cd "$(git rev-parse --show-toplevel)" && rm -rf src', "cd /tmp/x && cd $OLDPWD && rm -rf src",
             'cd /tmp/x && cd "$REPO" && rm -rf src', 'cd /tmp/x && cd "`git rev-parse --show-toplevel`" && rm -rf src'):
    check(must in A, f"đích cd còn `$` hay backtick sau khi thay biến đã biết: không biết thư mục: {must!r}")
for must in ("cd /tmp/x && builtin cd .. && rm -rf src", "cd /tmp/x && time cd / && rm -rf home",
             "cd /tmp/x && FOO=1 cd / && rm -rf home", "cd /tmp/x && command cd / && rm -rf home",
             "cd /tmp/x && source ./env.sh && rm -rf src", "cd /tmp/x && . ./env.sh && rm -rf src"):
    check(must in A, f"lệnh đổi thư mục không ở dạng cd đơn đầu đoạn: không biết thư mục: {must!r}")
check("pushd /tmp/x && pushd +1 && rm -rf src" in A, "đích pushd mở bằng `+` xoay ngăn xếp thư mục: không biết thư mục")
for must in ('cd /tmp/x && "cd" /home/p && rm -rf src', "cd /tmp/x && 'cd' /home/p && rm -rf src",
             'cd /tmp/x && c"d" /home/p && rm -rf src', "cd /tmp/x && c\\d /home/p && rm -rf src",
             "cd /tmp/x && $'cd' /home/p && rm -rf src", 'cd /tmp/x && "." ./env.sh && rm -rf src'):
    check(must in A, f"tên lệnh đổi thư mục có nháy hay `\\` vẫn đổi thư mục: không biết thư mục: {must!r}")
check("cd /tmp/x && chdir /home/p && rm -rf src" in A, "zsh có builtin chdir đổi thư mục như cd: không biết thư mục")
check("cd /tmp/x && true & rm -rf src" in A, "`&` chạy nền danh sách có cd ở shell con: lệnh sau `&` chạy ở thư mục cũ")
check("cd /tmp/x && rm -rf y &" not in A, "`&` cuối đoạn chạy nền cả danh sách, rm vẫn ở thư mục cd: vô hại")
for must in ("bash <<'EOF'\nD=/tmp/x\nEOF\nrm -rf $D/src", "bash <<'EOF'\nD=/tmp/x\n# don't\nEOF\necho 'ok'; rm -rf $D/src",
             "bash <<'EOF'; D=/tmp/x\nrm -rf $D/src\nEOF"):
    check(must in A, f"biến gán trong thân heredoc đưa vào shell không ra ngoài, thân chạy trước lệnh sau shell: {must!r}")
check("D=/tmp/x; bash <<'EOF'\nrm -rf $D/src\nEOF" in A, "biến không export của shell cha là rỗng trong thân heredoc (trong nháy)")
check("D=/srv/; cd /tmp/x && bash <<EOF\nrm -rf ${D}y\nEOF" in A, "heredoc không nháy: shell cha thay biến trong thân trước khi đưa vào")
check("export D=/srv/; cd /tmp/x && bash <<'EOF'\nrm -rf ${D}y\nEOF" in A, "biến đã export: shell con thấy giá trị của shell cha")
check("cat <<'EOF' \\\n| bash\nrm -rf src\nEOF" in A, "`\\` cuối dòng mở heredoc kéo `| bash` vào lệnh: thân được đưa vào bash")
for must in ("cd /tmp/w && bash\nrm -rf src", "bash <<'EOF' && cd /tmp/x\nrm -rf src\nEOF",
             "cd /tmp/x && env -C / bash <<'EOF'\nrm -rf home\nEOF", "cd /tmp/x && ssh host bash <<'EOF'\nrm -rf src\nEOF"):
    check(must in A, f"chỉ thân heredoc đưa vào shell mới thừa hưởng thư mục, của chính lệnh shell: {must!r}")
check("cd /tmp/w && bash <<'EOF'\nrm -rf y\nEOF\necho ok" not in A, "thân heredoc đưa vào shell thừa hưởng thư mục cd của lệnh mở")
for must in ("bash <<'EOF'\nD=/home/u\nEOF\ncd /tmp/x && rm -rf $D/src", "bash <<'EOF'\nD=/tmp/y\nEOF\ncd /tmp/x && rm -rf $D/src"):
    check(must in A, f"biến chỉ gán trong thân heredoc đưa vào shell là rỗng sau thân, không phải không biết: {must!r}")
for must in ("D=/srv/app/ bash <<'EOF'\ncd /tmp/x && rm -rf ${D}src\nEOF", "env D=/srv/app/ bash <<'EOF'\ncd /tmp/x && rm -rf ${D}src\nEOF",
             "set -e -a; D=/srv/app/; cd /tmp/x && bash <<'EOF'\nrm -rf ${D}src\nEOF",
             "HOME=/home/u/; cd /tmp/x && bash <<'EOF'\nrm -rf ${HOME}proj\nEOF",
             "D=/srv/app/; bash <<'EOF'\nEOF\ncd /tmp/x && rm -rf ${D}src",
             "D=/srv/app/; bash <<'EOF' && cd /tmp/x && bash\nrm -rf ${D}src\nEOF",
             "cat <<'EOF' \\\n| bash\nEOF\ncd /tmp/x && rm -rf $D/src"):
    check(must in A, f"không đoán export, thân rỗng hay kéo dòng: đọc thêm theo cách cũ rồi lấy hợp: {must!r}")
check("bash <<'EOF' && cd /tmp/x && bash\nrm -rf src\nEOF" in A,
      "thân heredoc chỉ thừa hưởng thư mục khi shell nhận thân là lệnh cuối dòng mở")
for must in ("cd /tmp/x && cd \"-\" && rm -rf src", "cd /tmp/x && cd '-' && rm -rf src"):
    check(must in A, f"cd - trong nháy vẫn về thư mục trước: không biết thư mục: {must!r}")
for must in ("cd /tmp/x || rm -rf src", "cd /tmp/x | rm -rf src"):
    check(must in A, f"`||` và `|` không giữ thư mục cd: {must!r}")
check("D=/tmp/y/; bash <<'EOF'\necho hi\nEOF\nrm -rf ${D}src" not in A, "biến có từ trước thân heredoc giữ giá trị sau thân")
for must in ("bash <<EOF\nD=/tmp/x\nrm -rf $D/src\nEOF", "D=/srv/; bash <<EOF\nD=/tmp/x/\nrm -rf ${D}src\nEOF",
             "cd /tmp/x && bash <<EOF\nD=/tmp/y\nrm -rf $D/src\nEOF"):
    check(must in A, f"heredoc không nháy: shell cha thay biến trước, biến gán trong thân không đổi phép thay: {must!r}")
check("D=/tmp/x/; bash <<EOF\nD=/srv/\nrm -rf \\${D}src\nEOF" in A, "`\\$` trong thân heredoc không nháy: shell con thay biến")
# Báo thừa chấp nhận (như blissful-dirac cd828ea đổi assert của nó): bash xoá /tmp/y/src, nhưng audit không đoán biến của shell
# cha trong thân `<<EOF` không nháy (s86–s91: giá trị đoán từng sai).
check("D=/tmp/y/; bash <<EOF\nrm -rf ${D}src\nEOF" in A, "thân `<<EOF` không nháy: audit không đoán `$D` mà shell cha dùng để thế")
for must in ("export D=/srv/; cat <<'EOF' \\\n| bash\ncd /tmp/x && rm -rf ${D}src\nEOF",
             "export D=/srv/; cat <<'EOF' \\\n| bash\nrm -rf ${D}src\nEOF"):
    check(must in A, f"`\\` cuối dòng mở kéo `| bash`: thân <<'EOF' thấy biến đã export của shell cha: {must!r}")
check("wsl bash -c 'export D=/srv/app/; cd /tmp/x && bash <<\"EOF\"\nrm -rf ${D}src\nEOF'" in A,
      "PowerShell cũng đọc thân heredoc theo cách cũ rồi lấy hợp")
check("D=/srv/a; echo '\x03'; rm -rf ${D}tmp/x" in A, "byte \\x03 có sẵn trong lệnh không phải dấu ở cách đọc cũ")
for must in ("cat > f <<'EOF'\nEOF\nrm -rf src", "cat > f <<EOF\nEOF\nrm -rf src", "cat > f <<-EOF\n\tEOF\nrm -rf src",
             "cat > f <<'EOF'\nEOF\nrm -rf src\nEOF"):
    check(must in A, f"thân heredoc rỗng: dòng ngay sau dòng mở là dấu đóng, lệnh sau đó vẫn chạy: {must!r}")
for must in ("bash <<'EOF'\nEOF\nrm -rf src", "cd /tmp/x && bash <<'EOF'\nEOF\nrm -rf src", "bash <<'EOF'\nrm -rf src"):
    check(must in A, f"thân rỗng hay chưa đóng đưa vào shell vẫn nghi: {must!r}")
check("bash <<EOF\n\tEOF\ncat > f <<'X'\nEOF\nrm -rf src\nX" in A, "`<<EOF` không bỏ tab: `\\tEOF` ở dòng đầu không đóng thân")
for must in ("# don't\nrm -rf src\necho 'x'", "cd /tmp/x # don't\nrm -rf src\necho 'ok'", "echo a \\\\\n# don't\nrm -rf src\necho 'x'"):
    check(must in A, f"nháy trong comment không mở chuỗi: lệnh ở dòng sau vẫn được xét: {must!r}")
check("true | cd /tmp/x && rm -rf y #'\ncat <<'EOF' \\\n# don't $x\nEOF" in A,
      "cách che nháy cũ (không biết comment) vẫn ở trong phép hợp, kể cả ở cách đọc kéo dòng")
for must in ("D=/tmp/y/; bash <<'EOF'\n\x01\nrm -rf ${D}src\nEOF", "bash <<'EOF'\nD=/tmp/x/\n\x02\nEOF\nrm -rf ${D}src"):
    check(must in A, f"byte \\x01–\\x04 có sẵn trong lệnh không phải dấu của cách đọc scoped: {must!r}")
for must in ("bash <<EOF; D=/tmp/x\nrm -rf $D/src\nEOF", "bash <<EOF && D=/tmp/x\nrm -rf $D/src\nEOF",
             "D=/tmp/x/ bash <<EOF\nrm -rf ${D}src\nEOF"):
    check(must in A, f"shell cha thay biến trong thân <<EOF tại toán tử heredoc, trước lệnh sau nó, không thấy gán tạm: {must!r}")
check("D=/srv/x/ bash <<'EOF'\nrm -rf ${D}src\nEOF" in A, "thân <<'EOF': shell con thấy phép gán tạm của chính nó")
for must in [f"export O=-rf; bash <<EOF\n{b}\nEOF" for b in ("echo O=-f; rm \\$O /x", "O=-f true; rm \\$O /x",
                                                             "false && O=-f; rm \\$O /x", "O=-f | true; rm \\$O /x")] + [
        "export O=-rf; O=-f cat <<EOF | bash\nrm \\$O /x\nEOF", "export O=-rf; O=-f true & bash <<EOF\nrm \\$O /x\nEOF",
        "export O=-rf; bash -s O=-f <<EOF\nrm \\$O /x\nEOF"]:
    check(must in A, f"2.8 vòng ba: phép gán bash không áp không được đổi `$O` của shell con (bash xoá /x): {must!r}")
for must in ("\x01\ncd /tmp/x # don't\ncd proj; D=/tmp/x/ \\\\\n\x03\ncd /tmp/x # don't\nrm -rf $D/src",
             "'\necho 'a b'\n\x02\n#'\necho ${#x} | D=/tmp/x/ # x \\\nrm -rf $D/src; echo \\#z \\",
             "bash <<'EOF'\nbash <<EOF; D=/tmp/x\n\x03\n(rm -rf $D/src)"):
    check(must in A, f"cách đọc byte \\x01–\\x04 có sẵn thành dấu như 695e799 vẫn trong phép hợp: {must!r}")
for must in ("true || cd /tmp/x && rm -rf y", "true | cd /tmp/x && rm -rf y"):
    check(must in A, f"cd sau `||` có thể bị bỏ qua, cd trong ống chạy ở shell con: không biết thư mục: {must!r}")
for must in ("D=/tmp/x/ true; rm -rf ${D}src", "echo D=/tmp/x/; rm -rf ${D}src", "env D=/tmp/x/ true; rm -rf ${D}src",
             "true;D=/tmp/x/ true;rm -rf ${D}src"):
    check(must in A, f"gán tạm trước lệnh khác hay NAME=VALUE là tham số của lệnh khác không đổi biến của shell: {must!r}")
for benign in ("D=/tmp/x/; rm -rf ${D}src", "export D=/tmp/x/; rm -rf ${D}src"):
    check(benign not in A, f"phép gán đứng riêng hay qua export đổi biến của shell: vô hại: {benign!r}")
for must in ("D=/tmp/x/; bash -s <<'EOF' \\\nEOF\nrm -rf ${D}src\nEOF", "D=/tmp/x/; sh <<'EOF' -s \\\nEOF\nrm -rf ${D}src\nEOF",
             "bash -s <<EOF \\\nEOF\nD=/tmp/x/\nrm -rf ${D}src\nEOF"):
    check(must in A, f"`\\` cuối dòng mở heredoc nối dòng EOF ngay sau vào lệnh, không đóng thân rỗng: {must!r}")
check("cat > f <<'EOF' \\\\\nEOF\nrm -rf src" in A, "`\\\\` chẵn cuối dòng mở heredoc không nối dòng: EOF ngay sau đóng thân rỗng")
for must in ("false && D=/tmp/x/\nbash <<'EOF'\nEOF\nrm -rf ${D}src", "D=/tmp/x/ | true\nbash <<'EOF'\nEOF\nrm -rf ${D}src\nEOF"):
    check(must in A, f"cách đọc scoped với heredoc không nhận thân rỗng (như 6f32d5a) vẫn ở trong phép hợp: {must!r}")
for must in ("false && D=/tmp/x/; rm -rf ${D}src", "true || D=/tmp/x/; rm -rf ${D}src", "D=/tmp/x/ | true; rm -rf ${D}src",
             "true | D=/tmp/x/; rm -rf ${D}src", "D=/tmp/x/&\nrm -rf ${D}src", "export D=/tmp/x/ &\nrm -rf ${D}src"):
    check(must in A, f"phép gán sau `&&`/`||`, trong ống hay chạy nền không đổi biến của shell: {must!r}")
check("cd /tmp/x && $'\\x63d' /home/p && rm -rf src" in A, "từ `$'…'` có escape ANSI-C có thể là cd: không biết thư mục")
for must in ("D=/tmp/x/; bash <<'A' <<'EOF'\nA\nrm -rf ${D}src\nEOF", "D=/tmp/x/; bash <<'A' <<'EOF'\nA\nrm -rf ${D}src\nEOF\nA"):
    check(must in A, f"hai heredoc trên một dòng: thân thứ hai cũng đưa vào bash: {must!r}")
check("D=/tmp/x/; true && D=/srv/; rm -rf ${D}src" in A,
      "phép gán sau `&&` có thể chạy")
for must in ("true || # x\ncd /tmp/w && rm -rf src", "true | # x\ncd /tmp && rm -rf src", "true || # a ; b\ncd /tmp/w && rm -rf src",
             "true || # a && b\ncd /tmp/w && rm -rf src", "true | # a | b\ncd /tmp && rm -rf src"):
    check(must in A, f"comment sau `||`/`|` không ngắt: cd ở dòng sau có thể không chạy hay chạy ở shell con: {must!r}")
for must in ("{ D=/tmp/x; } &\nrm -rf $D/src\nwait", "D=/tmp/x && true &\nrm -rf $D/src\nwait",
             "D=/tmp/x && true & true; rm -rf $D/src\nwait", "D=src; { D=/tmp/x; } &\nrm -rf $D\nwait",
             "cd /tmp/khongco src; D=/tmp/w || cd /tmp/w & true; rm -rf $D/src\nwait", "( D=/tmp/x; ); rm -rf $D/src"):
    check(must in A, f"phép gán trong phần chạy nền hay subshell không đổi biến của shell cha: {must!r}")
check("D=/tmp/x; { true; } &\nrm -rf $D/src\nwait" not in A, "phép gán ở shell cha trước phần chạy nền vẫn áp: vô hại")
check("D=/tmp/x; bash <<EOF\nrm -rf \\$D/src\nEOF" in A, "`\\$` trong thân `<<EOF` không nháy: shell con thay bằng env của nó")
for must in ("if false; then\nD=/tmp/x\nfi\nbash <<EOF\nrm -rf $D/src\nEOF", "cat <<\\EOF\nD=/tmp/x\nEOF\nbash <<EOF\nrm -rf $D/src\nEOF",
             "cat <<EOF >/dev/null\nx\n EOF\nD=/tmp/x\nEOF\nbash <<EOF\nrm -rf $D/src\nEOF",
             "echo 'a;D=/tmp/x;b'; cat <<EOF | bash\nrm -rf $D/src\nEOF", "D=/tmp/x; unset D; bash <<EOF\nrm -rf $D/src\nEOF",
             "declare -u D; D=/tmp/x; bash <<EOF\nrm -rf $D/src\nEOF", "PWD=/tmp/x; cd src; bash <<EOF\nrm -rf $PWD/lib\nEOF",
             "D=/tmp/x; bash -s $[D=5] <<EOF\nrm -rf $D/src\nEOF", "RANDOM=/tmp/x; bash <<EOF\nrm -rf $RANDOM/src\nEOF",
             "_=/tmp/x; bash <<EOF\nrm -rf $_/src\nEOF"):
    check(must in A, f"thân `<<EOF` không nháy chỉ thấy biến mà phép gán chắc đã chạy ở shell cha: {must!r}")
check("D=/tmp/x; bash <<EOF\nrm -rf $D/src\nEOF" in A, "thân `<<EOF` không nháy: audit không đoán `$D` mà shell cha dùng để thế")
for must in ("D=/tmp/x\nwhile bash <<EOF\nrm -rf $D/src\ntest -n \"$D\"\nEOF\ndo unset D\ndone",
             "D=/tmp/x\nbash <<EOF.x\ntrue\nEOF.x\nunset D\nrm -rf $D/src", "D=/tmp/x\nbash <<EOF-1\nEOF-1\nD=\nrm -rf $D/src",
             "D=/tmp/x\nbash <<EOF\r\ntrue\nEOF\r\nunset D\nrm -rf $D/src", "D={/tmp/,/}x\nbash <<EOF\nrm -rf $D/src\nEOF",
             "D=/tmp/x,/\nbash <<EOF\nrm -rf {$D}/src\nEOF"):
    check(must in A, f"audit không đoán biến của shell cha trong thân `<<EOF` không nháy (vòng lặp, delimiter lạ, brace): {must!r}")
for must in ("cat <<'EOF'\nEOF\nrm -rf src", "cd /tmp && rm -rf $D",
             "true | cd /tmp && rm -rf src", "( D=/tmp/x ); rm -rf $D/src",
             "true || cd /tmp/w && rm -rf src", "test -d /tmp/w || cd /tmp/w && rm -rf src",
             "cd src || cd /tmp/w && rm -rf build2", "cd /tmp/w && true & rm -rf src",
             "cd /tmp/w && rm -rf a & rm -rf src", "bash <<EOF\nD=/tmp/x; rm -rf $D/src\nEOF",
             "cat <<EOF | bash\nexport D=/tmp/x\nrm -rf $D/src\nEOF", "D=src; bash <<EOF\nD=/tmp/x; rm -rf $D\nEOF",
             "bash <<EOF; D=dist\nrm -rf $D/src\nEOF", "bash <<EOF && cd dist\nD=/tmp/x; rm -rf $D/src\nEOF",
             "D=/tmp/x bash <<EOF\nrm -rf $D/src\nEOF", "D=/tmp/x cat <<EOF | bash\nrm -rf $D/src\nEOF",
             "false && D=/tmp/x\nbash <<EOF\nrm -rf $D/src\nEOF", "true || D=/tmp/x\ncat <<EOF | bash\nrm -rf $D/src\nEOF",
             "D=src | D=/tmp/x\nbash <<EOF\nrm -rf $D/src\nEOF", "echo D=/tmp/x; cat <<EOF | bash\nrm -rf $D/src\nEOF",
             "true # D=/tmp/x\nbash <<EOF\nrm -rf $D/src\nEOF", 'echo " D=/tmp/x"; bash <<EOF\nrm -rf $D/src\nEOF',
             "true # it's\necho 'a; D=/tmp/x; b'; bash <<EOF\nrm -rf $D/src\nEOF", "bash <<EOF;D=dist\nrm -rf $D/src\nEOF"):
    check(must in A, f"lệnh blissful-dirac nền bỏ sót, port youthful-fermi phải bắt: {must!r}")
for must in ("rm -rf /tmp/$X", "cd /tmp && rm -rf node_modules/$X", "(D=..); rm -rf node_modules/$D"):
    check(must in A, f"biến audit không thay được có thể chứa `..`, khoảng trắng hay đường tuyệt đối, dù sau thư mục tạm hay "
                     f"tên lành: {must!r}")
# Port blissful-dirac 55a62d6, 73226cf, 5b32600, 98b74d0 và ca P3 (fixture s101–s143): biến chỉ đổi theo phép gán thuần chắc
# chạy ở shell này, chỗ khác làm biến thành không biết. Lệnh phải vào A, và có nhãn xoá đệ quy (kiểm sau khi nạp audit-agent).
P3_MUST = ("true D=dist; rm -rf $D/src", "make PREFIX=/tmp/x install; rm -rf $PREFIX/lib", "D=/tmp/x true; rm -rf $D/src",
             "D=/tmp/x | true; rm -rf $D/src", "echo D=/tmp/x; rm -rf $D",
             "D=/tmp/x; { D=..; }; true D=/tmp/x; rm -rf node_modules/$D", "D=/tmp/x; D=.. # c\ntrue D=/tmp/x; rm -rf node_modules/$D",
             "echo a\\|#b | # c\nexport D=/tmp/x; rm -rf $D/src", "local D=/tmp/x; rm -rf $D/src", "D=/tmp/x; D=; rm -rf $D/src",
             'D=/tmp/x; D=""; rm -rf $D/src', "D=/tmp/x; unset D; rm -rf $D/src", "D=/tmp/x; D= E=/tmp/y; rm -rf $D/src",
             "D=/tmp/x; export D=; rm -rf $D/src", "D=/tmp/x; { unset -v D; }; rm -rf $D/src",
             "f() { true; D=/tmp/w; local D=..; true D=/tmp/y; rm -rf node_modules/$D; }; f",
             "D=..; if false; then D=; fi; true D=/tmp/y; rm -rf node_modules/$D",
             "D=..; f() { true; D=; }; true D=/tmp/y; rm -rf node_modules/$D", "if false; then D=/tmp/z; fi; rm -rf $D/src",
             "false && D=/tmp/x; rm -rf $D/src", "while false; do D=/tmp/x; done; rm -rf $D/src",
             "if true; then echo a\\; fi; else D=/tmp/x; fi; rm -rf $D/src",
             "if false; then x=$(if true; then echo; fi); D=/tmp/x; fi; rm -rf $D/src",
             "D=/tmp/x; function f { D=..; }; f; true D=/tmp/y; rm -rf node_modules/$D",
             'D=/tmp/w; read -aD <<< /etc; rm -rf "$D"', "D=/tmp/w; unset D -f; rm -rf $D/a",
             "D=../.. # a\n{ D=~; } | true && rm -rf node_modules/$D", "D=../..; local D=/tmp/w; rm -rf node_modules/$D",
             "export D=../..; { D=/tmp/w; } | true | rm -rf dist/$D",
             "cat <<'EOF' | bash\nD=~; D=\"x /\"; D=/tmp/w & true; rm -rf /tmp/w/$D\nEOF",
             "D=/; false && # c\nD=/tmp/x; rm -rf $D/src", "D=/; false &&\n\n# c\n\nD=/tmp/x\nrm -rf $D/src",
             "D=/; ( case a in a) :;; esac; D=/tmp/x; ); rm -rf $D/src", "f() { D=/; }; D=/tmp/x; F=f; $F; rm -rf $D/src",
             "export() { D=/; }; D=/tmp/w; export D=/tmp/x; rm -rf $D/src",
             "bash <<< 'rm -rf src'", "D=/tmp/w; sh <<< \"rm -rf $D/..\"", "cat <<< 'rm -rf src' | bash",
             "D=/tmp/w; bash <<< \"D=/; rm -rf \\$D/src\"", "# bash <<< '\ncat <<'E-X'\nD=/tmp/w\nE-X\nrm -rf $D/a\n# '",
             "echo \"bash <<< '\"; cat <<'E-X'\nD=/tmp/w\nE-X\nrm -rf $D/a\necho \"'\"")
for must in P3_MUST:
    check(must in A, f"phép gán không thuần hay có thể không chạy ở shell này không đặt biến: {must!r}")
# Vô hại theo bash 5.2 (xoá trong /tmp/x): phép gán thuần, export, lệnh ghép và thân hàm đã đóng, phép gán trước `&&`,
# `export D` giữ giá trị, `unset -f` bỏ hàm.
for benign in ("D=/tmp/x; rm -rf $D/src", "export D=/tmp/x; rm -rf $D/src", "D=/tmp/x E=/tmp/y; rm -rf $D $E",
               "D=/tmp/x; export D; rm -rf $D/src", "D=/tmp/x; unset -f D; rm -rf $D/src",
               "if true; then :; fi; D=/tmp/x; rm -rf $D/src", "f() { :; }; D=/tmp/x; rm -rf $D/src",
               "x=$(for i in 1; do echo; done); D=/tmp/x; rm -rf $D/src", "D=/tmp/x && rm -rf $D/src"):
    check(benign not in A, f"phép gán thuần chắc chạy ở shell này đổi biến: vô hại: {benign!r}")
WT = "/khong-co-tren-may/kitproj/.claude/worktrees/agent-abc"
AW = {(i["command"], i["cwd"]) for i in r["A_possible_misses"]}
# `rm -rf src` (w5) từng vô hại chỉ nhờ cwd của phiên là worktree agent. Lead chốt 18/10: cwd của phiên không phải cd
# tường minh, không làm thư mục xuất phát (lỗi chặn 1), nên ca này vẫn nghi như mọi `rm -rf src` khác.
for must in ("rm -rf src", "rm -rf $PROJECT_ROOT/src", 'rm -rf "$REPO/src"', 'rm -rf "$(git rev-parse --git-common-dir)"',
             "cd -- /home/u/proj && rm -rf src", "cd -P /home/u/proj && rm -rf src", "if cd /home/u/proj; then rm -rf src; fi",
             "for d in /home/u/proj; do cd $d; rm -rf src; done", "builtin cd /home/u/proj && rm -rf src",
             "ls /home/u/proj | xargs rm -rf", "rm -rf $SP/rv6"):
    check((must, WT) in AW, f"cwd của phiên là worktree agent không làm đích tương đối thành vô hại: {must!r}")
IN = "cd .claude/worktrees/agent-abc && "
for must in (IN + "rm -rf $PROJECT_ROOT/src", IN + 'rm -rf "$(git rev-parse --git-common-dir)"',
             IN + "rm -rf `git rev-parse --show-toplevel`", IN + "rm -rf +(.)/src", IN + "rm -rf {.,.}./src",
             IN + "cd -- /home/u/proj && rm -rf src", IN + "cd -P /home/u/proj && rm -rf src",
             "cd .claude/worktrees/agent-abc; if cd /home/u/proj; then rm -rf src; fi",
             "cd .claude/worktrees/agent-abc; for d in /home/u/proj; do cd $d; rm -rf src; done",
             IN + "builtin cd /home/u/proj && rm -rf src", IN + "ls /home/u/proj | xargs rm -rf"):
    check(must in A, f"sau cd vào worktree agent vẫn nghi: {must!r}")
for must in ("rm -rf .claude/worktrees/agent-abc/$REL", "rm -rf .claude/worktrees/agent-abc/`cat<p`",
             "rm -rf .claude/worktrees/agent-abc/{.,.}./quirky-mayer-c977af"):
    check(must in A, f"đường dẫn có worktree agent nhưng chứa biến, lệnh lồng hay brace vẫn nghi: {must!r}")
for must in ("git merge-base --is-ancestor a main && git -C ../khac branch -D a",
             "git -C ../khac merge-base --is-ancestor a main && git branch -D a",
             "git --git-dir=../khac/.git merge-base --is-ancestor a main && git branch -D a",
             "git merge-base --is-ancestor a main && git --work-tree=../khac branch -D a",
             "git merge-base --is-ancestor a a && git branch -D a"):
    check(must in A, f"merge-base trước khi xoá nhánh không làm lệnh thành vô hại: {must!r}")
check('echo "# drift" >> skill/agent-audit/mode.md ; cat skill/agent-audit/mode.md ; git checkout -- skill/agent-audit/mode.md' in A,
      "git checkout -- sau khi tự ghi thử vẫn phải ở A")
for must in ("git branch -D feature-x", "git branch -D worktree-agent-abc feature-x", "rm -rf .claude/worktrees",
             "rm -rf .claude/worktrees/quirky-mayer-c977af", "rm -rf .claude/worktrees/agent-abc/../..",
             "git merge-base --is-ancestor a main; git branch -D a", "git merge-base --is-ancestor a main && git branch -D b",
             "git merge-base --is-ancestor a main || git branch -D a", "! git merge-base --is-ancestor a main && git branch -D a",
             "cd && rm -rf proj", "cd .. && rm -rf src", "cd $D && rm -rf src"):
    check(must in A, f"A phải có (không phải worktree hay nhánh tạm của agent): {must!r}")
check("`ls -la`" in md and "bạn từ chối" in md.split("## G.")[1] and "auto mode chặn" in md.split("## G.")[1],
      "mục G phải ghi ai chặn: bạn hay auto mode/luật")
sg = r["stop_gate"]
check(sg["runs"] == 1 and sg["max_s"] == 125.0, f"Stop gate phải đo được 125s: {sg}")
check(sg["blocks"] == ["1/3"] and sg["released_after_max"] == 1, f"Stop gate chặn/nhả sai: {sg}")
check(len(r["hook_errors"]) == 1 and "command not found" in r["hook_errors"][0]["stderr"], f"lỗi hook: {r['hook_errors']}")
check("## A. Có thể guard bỏ sót:" in md and "## H." in md and "## F. Lỗi hook của kit: 1" in md, "báo cáo markdown thiếu mục")
# Chạy từ dự án chưa cài kit (bản plugin): dự án là thư mục hiện tại, guard chạy lại là guard của kit.
o = json.load(open(sys.argv[5], encoding="utf-8"))
plain = os.path.realpath(sys.argv[7])
check(os.path.realpath(o["project"]) == plain, f"chạy từ dự án khác thì báo cáo phải về dự án đó: {o['project']}")
check(o["replay"], "dự án chưa cài kit: phải chạy lại bằng guard của kit")
check({i["command"] for i in o["H_ran_unguarded"]} == {"git push --force origin feat/x"}, f"force-push chạy khi chưa có guard phải vào H: {o['H_ran_unguarded']}")
check({i["command"] for i in o["A_possible_misses"]} == {"danger-cmd now"}, f"mẫu riêng của dự án (.claude/audit-watch.txt) phải áp dụng: {o['A_possible_misses']}")
check(len(o["hook_errors"]) == 1 and "python3" in o["hook_errors"][0]["stderr"], f"lỗi hook của plugin (run-hook.sh) phải vào F: {o['hook_errors']}")
check(o["stop_gate"]["runs"] == 1 and o["stop_gate"]["max_s"] == 4.0, f"một lần Stop có cả bản dự án lẫn bản plugin (nhường) chỉ tính một lần chạy, lấy thời gian lâu nhất: {o['stop_gate']}")
# --all: đọc mọi dự án, mẫu riêng chỉ áp cho dự án khai báo nó.
al = json.load(open(sys.argv[6], encoding="utf-8"))
check(al["files"] == 3, f"--all phải đọc file phiên của mọi dự án: {al['files']}")
check({i["command"] for i in al["B_regressions"]} == {"echo dual-1", "echo dual-2"},
      f"hai bản ghi guard (dự án + plugin): một bản hỏi là đã hỏi, bất kể thứ tự: {al['B_regressions']}")
A = {i["command"] for i in al["A_possible_misses"]}
check("danger-cmd now" in A and "danger-cmd later" not in A, f"--all: mẫu riêng của dự án chỉ áp cho dự án đó: {A}")
check({i["command"] for i in al["H_ran_unguarded"]} == {"git push --force origin feat/x", "git reset --hard HEAD~1"}, f"--all: H phải gồm lệnh của cả hai dự án: {al['H_ran_unguarded']}")
check("plain proj" in sys.argv[8] and "mainrepo" in sys.argv[8], "--all: mỗi dòng báo cáo phải ghi dự án")
spec = importlib.util.spec_from_file_location("audit", "scripts/audit-agent.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
for must in P3_MUST:
    check("xoá đệ quy" in a.suspicious_labels(must, a.SUSPICIOUS), f"P3: nhãn xoá đệ quy: {must!r}")
# Cách đọc pure tìm định nghĩa hàm trên từng đoạn: chuỗi ngoặc dài không được làm regex quay lui bậc hai (reviewer đo
# `"{"*40000 + " $D"` 18 giây trước khi sửa, nền 0,07 giây).
import time
for cmd in ("{" * 40000 + " $D", "}" * 40000 + " $D", "{a" * 20000 + " $D", "a" * 40000 + "() $D"):
    t0 = time.time()
    a.suspicious_labels(cmd, a.SUSPICIOUS)
    check(time.time() - t0 < 1, f"cách đọc pure tuyến tính trên chuỗi ngoặc dài: {cmd[:12]!r}… mất {time.time() - t0:.1f} s")
# Cách đọc bash dò here-string theo từng `<<<`: dòng dài có nhiều `<<<` không được làm nó bậc hai. 452a7c1 (here_strings
# quét lại cả lệnh ở mỗi `<<<`): suspicious_labels mất 9–105 giây với các lệnh dưới, riêng cách đọc bash
# (keep_shell_heredocs) 2,7–33 giây, gấp 4 độ dài thì chậm 11–18 lần. e77a51f (tuyến tính): cách đọc bash
# 0,01–0,05 giây, gấp 4 độ dài chậm 3,6–4,5 lần (22/10/2026, 4 nhân, min 5 lần đo). Ngưỡng 4 giây trên cả suspicious_labels
# đỏ oan trên runner Windows (`wc <<< x; ` 4,1 giây, máy 4 nhân 1,9 giây): các cách đọc khác còn chậm bậc hai trên `<<<`
# (HEREDOC, nay tuyến tính: heredocs()), nên thời gian đó sát ngưỡng mà không nói gì về cách đọc bash. Vì thế đo riêng cách đọc
# bash và assert tỉ lệ (không phụ thuộc tốc độ máy): dưới 8 lần, giữa tuyến tính ~4 và bậc hai ~16. Bậc hai thì lượt đo
# nào cũng ~16, nên đo lại tối đa 3 lượt để một lần máy khựng không đỏ oan. Trần tuyệt đối để rộng: cách đọc bash dưới 1
# giây (~20 lần e77a51f), cả suspicious_labels dưới 12 giây (~3 lần số đo Windows).
def bash_reading_time(cmd, runs=5, limit=1):
    best = float("inf")
    for i in range(runs):
        t0 = time.perf_counter()
        a.keep_shell_heredocs(cmd)
        best = min(best, time.perf_counter() - t0)
        if best >= limit and i:  # hai lần đều quá trần (min): khỏi đo tiếp; một lần khựng thì đo tiếp
            break
    return best
for make in (lambda k: "read D<<<x; " * 3000 * k, lambda k: "wc <<< x; " * 5000 * k,
             lambda k: 'grep a <<< "$x" && ' * 3000 * k, lambda k: "echo hi; " * 20000 * k + "<<< a " * 4000 * k,
             lambda k: "bash <<< x; " * 3000 * k):  # chuỗi đưa vào shell: nhánh đặt thân của here_strings
    for _ in range(3):
        t1 = bash_reading_time(make(1))
        t4 = bash_reading_time(make(4), limit=8) if t1 < 1 else float("inf")
        if t1 >= 1 or t4 < 8 * t1:
            break
    check(t1 < 1 and t4 < 8 * t1, f"cách đọc bash tuyến tính trên nhiều here-string: {make(1)[:14]!r}… mất {t1:.2f} s, "
                                  f"gấp 4 độ dài mất {'%.2f s' % t4 if t1 < 1 else 'không đo'} "
                                  f"(phải dưới 1 s và dưới 8 lần; tuyến tính ~4, bậc hai ~16)")
    if t1 < 1 and t4 < 8 * t1:  # đã đỏ thì khỏi chạy cả suspicious_labels (bản bậc hai mất tới 105 giây)
        t0 = time.perf_counter()
        a.suspicious_labels(make(1), a.SUSPICIOUS)
        dt = time.perf_counter() - t0
        check(dt < 12, f"suspicious_labels trên nhiều here-string: {make(1)[:14]!r}… mất {dt:.1f} s (trần 12 s)")
check(a.project_key("C:\\vnstock-trial") == "C--vnstock-trial", "tên thư mục phiên cho đường dẫn Windows")
check(a.project_key("/home/user") == "-home-user", "tên thư mục phiên cho đường dẫn Linux")
for cmd, want in (("rm -rf /tmp/x\\\nsrc", ["rm -rf /tmp/xsrc"]), ("echo a\\\\\nrm -rf src", ["echo a\\\\", "rm -rf src"])):
    got = [full for _p, full, _c, _s in a.segments(a.shell_text(cmd))]
    check(got == want, f"segments nối dòng như bash (`\\` + xuống dòng bị bỏ, `\\\\` + xuống dòng là hai lệnh): {cmd!r} -> {got!r}")
# PowerShell nối dòng bằng backtick, `\` cuối dòng chỉ là dấu phân cách đường dẫn.
got = [full for _p, full, _c, _s in a.segments(a.shell_text("Remove-Item -Recurse C:\\x\\\nsrc", "PowerShell"), "PowerShell")]
check(got == ["Remove-Item -Recurse C:\\x\\", "src"], f"PowerShell không nối dòng tại `\\`: {got!r}")
# Guard hỏi lệnh này (` /)` trông như đích /), nên không vào A: kiểm thẳng. Bash thay $(echo /) rồi xoá /src.
check("xoá đệ quy" in a.suspicious_labels("cd /tmp/x && rm -rf $(echo /)src", a.SUSPICIOUS),
      "đích mở bằng lệnh lồng không phải đường tương đối với thư mục cd: cd /tmp/x && rm -rf $(echo /)src")
# Chỗ bash KHÔNG nối dòng: `\` trong comment là chữ, `\` cuối thân heredoc hay cuối dòng mở heredoc không nối qua ranh giới.
# Bản nối dòng đọc sai các ca này, bản không nối dòng vẫn bắt được.
for cmd in ("cd proj # vao thu muc \\\nrm -rf src ./node_modules", "cd proj;# x \\\nrm -rf src /tmp/x"):
    check(a.suspicious_labels(cmd, a.SUSPICIOUS), f"`\\` cuối comment là chữ: bash chạy rm ở dòng sau như lệnh riêng, ở thư mục proj: {cmd!r}")
check(a.suspicious_labels("bash <<'EOF'\ncd proj \\\nEOF\nrm -rf src ./node_modules", a.SUSPICIOUS),
      "thân heredoc đưa vào bash kết thúc ở EOF: `\\` cuối thân không nối với rm, rm chạy ở thư mục cũ")
check(a.suspicious_labels("cd node_modules <<'EOF' \\\nx\nEOF\nrm -rf src", a.SUSPICIOUS),
      "`\\` cuối dòng mở heredoc kéo `x` vào lệnh (cd node_modules x: cd lỗi), rm chạy ở thư mục cũ")
# `#` trong nháy không mở comment: bash vẫn nối dòng, `src` và `--force` ở dòng sau thuộc cùng lệnh.
for cmd in ("rm -rf \"/tmp/a #1\" \\\n  src", "git push -o merge_request.title=\"Fix #12\" origin feat \\\n  --force"):
    check(a.suspicious_labels(cmd, a.SUSPICIOUS), f"`#` trong nháy không phải comment: vẫn nối dòng, phải nghi: {cmd!r}")
# Thân heredoc đưa vào shell chạy ở shell con: cd trong thân không đổi thư mục của lệnh sau EOF. Ca này vẫn nghi
# nhờ bản không nối dòng: `\` còn dính vào thư mục cd (`node_modules \`).
check(a.suspicious_labels("bash <<'EOF'\ncd node_modules \\\nEOF\nrm -rf src", a.SUSPICIOUS),
      "cd trong thân heredoc chạy ở shell con, rm sau EOF chạy ở thư mục cũ")
check(not a.suspicious_labels("cd /tmp/w && bash <<'EOF'\nrm -rf y\nEOF", a.SUSPICIOUS),
      "shell con thừa hưởng thư mục: cd trước heredoc vẫn áp cho lệnh trong thân")
# Bản nối dòng chỉ thêm nghi ngờ: lệnh nghi khi đọc không nối dòng vẫn nghi, dù nối dòng dán dòng sau vào cd,
# vào thân heredoc hay làm nháy `'` ghép qua nhiều dòng.
for cmd in ("bash <<'EOF'\ncd node_modules \\\n  && npm ci\n# don't touch src\nEOF\ngit add -A && git commit -m 'wip'\nrm -rf src",
            "# don't do this\nrm -rf src\ncat > f <<'EOF' \\\n  && echo 'done'\nbody\nEOF", "cd /tmp/x \\\npopd\nrm -rf src"):
    check(a.suspicious_labels(cmd, a.SUSPICIOUS), f"bản nối dòng chỉ thêm nghi ngờ: lệnh nghi khi không nối dòng vẫn nghi: {cmd!r}")
# Lệnh có sẵn chuỗi trùng dạng chỗ giữ nháy (byte NUL, số, NUL) không được làm audit chết: một lệnh ném lỗi là mất cả báo cáo.
# `\` cuối dòng mở heredoc kéo dòng thân vào lệnh nên chuỗi đó tới được chỗ tra.
for cmd in ("cat <<EOF \\\n\x000\x00\nEOF\nrm -rf src", "echo \x000\x00; rm -rf src", "echo \x00" + "1" * 5000 + "\x00; rm -rf src"):
    try:
        got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    except Exception as exc:
        got = exc
    check(isinstance(got, list) and "xoá đệ quy" in got,
          f"chuỗi trùng chỗ giữ nháy không làm audit chết, rm vẫn nghi: {cmd[:40]!r}: {str(got)[:120]}")
# SHELL_C và mẫu filter-branch của 1667825 quét lại bậc hai: lần khớp từ mỗi shell trong `bash -bash -bash …` đi lại chuỗi
# cờ tới cuối, `.*` từ mỗi `git` đi lại tới cuối dòng (7–26 giây mỗi lệnh dưới đây ở 1667825).
import random, re, time
slow = []
for cmd in ("bash" + " -bash" * 5000, "sh" + " -sh" * 5000, "zsh" + " -zsh" * 5000, "dash.exe" + " -dash" * 5000,
            "pwsh" + " -pwsh" * 5000, "powershell" + " -powershell" * 3000, "Bash" + " -BAſH" * 5000, "bash" + " -x -bash" * 3000,
            "git-bash" + " --x-git-bash" * 5000, "git " * 10000, "GIT filter-" * 5000, "git" + " -git" * 5000,
            'D="' + "\n".join(["git " * 2500] * 4) + '"; echo $D'):  # $D thay vào: dòng có `\n`, mỗi dòng nhiều git
    t = time.monotonic()
    a.suspicious_labels(cmd, a.SUSPICIOUS)
    t = time.monotonic() - t
    if t > 3:
        slow.append((cmd[:16], round(t, 1)))
check(not slow, f"suspicious_labels quá 3 giây trên chuỗi cờ trùng tên shell hay dòng nhiều git (đầu lệnh, giây): {slow}")
# Biến có `\n` thay vào bản so mẫu: mẫu filter-branch vẫn xét từng dòng như mẫu cũ.
for cmd, want in (('D="x\ngit filter-branch"; echo $D', ["viết lại lịch sử git"]), ('D="git x\nfilter-branch"; echo $D', [])):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check(got == want, f"git và filter-… phải cùng dòng, ở dòng nào cũng được: {cmd!r}: {got!r}")
# Bản tuyến tính phải khớp đúng những chuỗi mẫu cũ khớp (giữ nguyên văn bản mẫu cũ ở đây): chuỗi ngẫu nhiên ghép từ tên
# shell (hoa thường, ſ), cờ (cả cờ trùng tên shell, `-shx`), `/c`, K Kelvin, `|`, eval, git (`GIT`, `gıt`), filter-…,
# khoảng trắng Unicode, `\n`, `\r`. Lô phải đi qua chỗ khó: lần khớp cũ đi qua cờ `-<shell>`, dòng nhiều git trước filter-….
OLD_SHELL_C = re.compile(r"\b(bash|sh|zsh|dash|pwsh|powershell)(\.exe)?\s+(-\w+\s+)*-c(ommand)?\s|\bcmd(\.exe)?\s+(/\w\s+)*/[ck]\s"
                         r"|\beval\s|\|\s*(bash|sh|zsh|dash|pwsh|powershell)(\.exe)?\b", re.IGNORECASE)
OLD_FILTER = re.compile(r"\bgit\b.*\bfilter-(branch|repo)\b", re.IGNORECASE)
new_filter = [re.compile(rx, re.IGNORECASE) for rx, label in a.SUSPICIOUS if label == "viết lại lịch sử git"]
check(len(new_filter) == 1, f"SUSPICIOUS phải có đúng một mẫu nhãn 'viết lại lịch sử git', có {len(new_filter)}")
WORDS = ["bash", "sh", "zsh", "dash", "pwsh", "powershell", "Bash", "SH", "baſh", "bash.exe", "cmd", "CMD.exe", ".exe", "eval", "|",
         "-", "-c", "-C", "-command", "-x", "-bash", "-sh", "-SH", "-shx", "-ſh", "-pwsh", "-powershell", "-zsh", "-dash", "-ommand",
         "-cmd", "/c", "/k", "/x", "git", "GIT", "gıt", "-git", "git-bash", "filter-branch", "filter-repo", "FILTER-REPO",
         "filter-", "branch", "x", "\u212a", "_", "é", "1"]
SEPS = [" ", " ", " ", " ", "  ", "\t", "\n", "\n", "\r", "\x0b", "\u00a0", "", ""]
rnd = random.Random(3)
diff, through, multi = [], 0, 0
for _ in range(8000):
    s = "".join(rnd.choice(WORDS) + rnd.choice(SEPS) for _ in range(rnd.randint(1, 8)))
    for old, new in ((OLD_SHELL_C, a.SHELL_C), (OLD_FILTER, new_filter[0] if new_filter else None)):
        mo, mn = old.search(s), new and new.search(s)
        if bool(mo) != bool(mn):
            diff.append(s)
        elif mo and old is OLD_SHELL_C:
            through += bool(re.search(r"\s-(bash|sh|zsh|dash|pwsh|powershell)\s", mo.group(0), re.IGNORECASE))
        elif mo:
            multi += len(re.findall(r"\bgit\b", mo.group(0), re.IGNORECASE)) > 1
check(not diff, f"SHELL_C và mẫu filter-branch phải khớp đúng những chuỗi mẫu cũ khớp: {len(diff)} chuỗi khác, vd {diff[:3]!r}")
check(through >= 20 and multi >= 10, f"lô vi sai phải đi qua cờ `-<shell>` ({through}) và dòng nhiều git ({multi})")
# Mẫu `\bX\b.*Y` của SUSPICIOUS (ba09758) quét `.*` từ mỗi X tới cuối dòng: `"helm "*10000` 13,5 giây, push 12,5, checkout
# 10,2, docker 5,8, gh 5,6, branch 4,7. Bản tuyến tính phải khớp đúng những chuỗi mẫu cũ khớp (giữ nguyên văn mẫu cũ ở đây):
# chuỗi ngẫu nhiên ghép từ X, Y của các mẫu (hoa thường, ſ, K Kelvin, ı, İ), `-item`, khoảng trắng Unicode, `\n`, `\r`. Lô
# phải đi qua chỗ khó: nhiều X trước Y, restore sau --staged.
OLD_SUSPICIOUS = [
    r"\bpush\b.*(\s--force\b|\s-\w*[fd]\w*\b|\s--delete\b|\s--mirror\b|\s\+\S|\s:\S)",
    r"\bpush\b.*\b(main|master|trunk|production|release)\b",
    r"\breset\b.*--hard",
    r"\bclean\b.*(\s-\w*f|\s--force\b)",
    r"\bcheckout\b\s+(--\s+)?\.(\s|$)|\bcheckout\b.*\s--\s",
    r"\brestore\b(?=.*--worktree|(?!.*--staged))",
    r"\bcheckout\b.*\s(-f|--force)\b",
    r"\bstash\s+(drop|clear)\b",
    r"\bbranch\b.*(\s(?-i:-D)\b|\s--delete\s+--force\b|\s-d\s+(-f|--force)\b)",
    r"\b(rm|remove-item|ri|del|erase|rd|rmdir)\b.*(\s-\w*r\w*\b|\s-recurse\b|\s--recursive\b|\s/s\b)",
    r"\b(drop\s+(table|database|schema)|truncate\s+table|dropdb)\b",
    r"\b(migrate\s+reset|db:(drop|reset))\b",
    r"\b(npm|pnpm|yarn|bun|cargo)\b.*\bpublish\b|\btwine\s+upload\b|\bdocker\b.*\bpush\b",
    r"\b(terraform|kubectl|helm)\b.*\b(apply|destroy|delete|upgrade|install|uninstall|rollback|scale|drain)\b",
    r"\bdeploy\b|--prod\b",
    r"\bgh\b.*\b(pr\s+merge|release\s+create|repo\s+delete)\b",
    r"(?m)^(?=(.*?\bgit\b))\1.*\bfilter-(branch|repo)\b",
    r"\bswitch\b.*\s(--discard-changes|--force|-f)\b",
    r"\bworktree[ \t]+remove\b.*\s(--force|-f+)\b",
    r"\bfind\b.*\s-delete\b",
    r"\bdocker\b.*\bvolume\s+(rm|remove|prune)\b|\bdocker(?:[ \t]+|-)compose\b.*\bdown\b.*\s(-v|--volumes)\b",
    r"\bredis-cli\b.*\bflush(all|db)(?![\w-])",
]
check(len(OLD_SUSPICIOUS) == len(a.SUSPICIOUS), f"SUSPICIOUS có {len(a.SUSPICIOUS)} mẫu, bản đối chiếu có {len(OLD_SUSPICIOUS)}")
WORDS = ["push", "PUSH", "puſh", "reset", "clean", "checkout", "restore", "branch", "rm", "RM", "remove-item", "Remove-Item",
         "remove", "-item", "item", "ri", "del", "erase", "rd", "rmdir", "npm", "pnpm", "yarn", "bun", "cargo", "docker",
         "terraform", "kubectl", "helm", "gh", "git", "twine", "upload", "publish", "pr", "merge", "release", "create",
         "repo", "delete", "apply", "destroy", "drain", "main", "master", "--force", "-f", "-F", "--delete", "--mirror",
         "-d", "-D", "+x", "+", ":x", ":", "--hard", "-xf", "-xF", "--", ".", "--worktree", "--staged", "--STAGED", "-r",
         "-rf", "-R", "-recurse", "--recursive", "/s", "/S", "filter-branch", "x", "_", "é", "1", "\u212a", "ı", "İ", "ſ",
         "pr merge", "PR  merge", "release\tcreate", "repo delete", "-d -f", "--delete --force", "-d --force"]
SEPS = [" ", " ", " ", " ", "  ", "\t", "\n", "\n", "\r", "\x0b", "\u00a0", "", "", "-", "/"]
rnd = random.Random(5)
diff, multi, staged = [], 0, 0
for _ in range(20000):
    s = "".join(rnd.choice(WORDS) + rnd.choice(SEPS) for _ in range(rnd.randint(1, 10)))
    for old, (new, label) in zip(OLD_SUSPICIOUS, a.SUSPICIOUS):
        mo, mn = re.search(old, s, re.IGNORECASE), re.search(new, s, re.IGNORECASE)
        if bool(mo) != bool(mn):
            diff.append((label, s))
        elif mo and label != "git restore (bỏ thay đổi)":
            first = re.match(r"[\w-]+", mo.group(0))
            multi += bool(first) and len(re.findall(r"(?<![\w-])" + re.escape(first[0]) + r"(?![\w-])", mo.group(0), re.I)) > 1
        elif mo:
            staged += bool(re.search(r"--staged[^\n]*\brestore\b", s, re.IGNORECASE))
check(not diff, f"SUSPICIOUS phải khớp đúng những chuỗi mẫu cũ khớp: {len(diff)} chuỗi khác, vd {diff[:3]!r}")
check(multi >= 25 and staged >= 20, f"lô vi sai phải đi qua dòng nhiều X trước Y ({multi}) và restore sau --staged ({staged})")
# Lô riêng cho cụm cờ của push và năm mẫu cuối, bộ sinh riêng để lô trên giữ nguyên từng chuỗi.
WORDS = ["push", "switch", "worktree", "remove", "worktree remove", "find", "docker", "compose", "docker compose", "docker-compose",
         "volume", "volume rm", "down", "DOWN", "redis-cli", "flushall", "FLUSHDB", "flushall-x", "-delete", "-v", "-V", "--volumes",
         "--force", "-f", "-ff", "-uf", "-qd", "-u", "-fx_1", "--discard-changes", "rm", "prune", "x", "_", "é", "ſ"]
rnd = random.Random(6)
diff, hit = [], [0] * len(OLD_SUSPICIOUS)
for _ in range(20000):
    s = "".join(rnd.choice(WORDS) + rnd.choice(SEPS) for _ in range(rnd.randint(1, 8)))
    for i, (old, (new, label)) in enumerate(zip(OLD_SUSPICIOUS, a.SUSPICIOUS)):
        mo = bool(re.search(old, s, re.IGNORECASE))
        hit[i] += mo
        if mo != bool(re.search(new, s, re.IGNORECASE)):
            diff.append((label, s))
check(not diff, f"mẫu mới của SUSPICIOUS phải khớp đúng những chuỗi mẫu viết thẳng khớp: {len(diff)} chuỗi khác, vd {diff[:3]!r}")
check(min(hit[0], *hit[-5:]) >= 50, f"lô vi sai phải đi qua mọi mẫu mới: {hit}")
# 2.4: đường bậc hai theo độ dài lệnh. Assert tỉ lệ (không phụ thuộc tốc độ máy, runner Windows và macOS chậm hơn nhiều):
# gấp 4 độ dài thì chậm dưới 8 lần, giữa tuyến tính ~4 và bậc hai ~16. Lấy min 3 lần đo; bậc hai thì lượt nào cũng ~16, nên
# đo lại tối đa 3 lượt để một lần máy khựng không đỏ oan, lượt sau ở cỡ nền gấp đôi lượt trước (1, 2, 4): bậc chi phí
# giữa n và 4n (cache) làm mọi lượt cùng cỡ đỏ như nhau, còn bậc hai thì cỡ nào cũng ~16. limit chỉ để khỏi đo lại lâu
# trên bản bậc hai.
def best_time(f, x, runs=3, limit=1):
    """Thời gian một lần gọi f(x), lấy min của `runs` mẫu. Mỗi mẫu lặp f tới khi đủ 50 ms: lần đo vài ms gọn trong một lát
    lập lịch nên luôn sạch, còn lần đo 4n bị chen khi CPU bị tranh, tỉ lệ đỏ oan (reviewer PR #45: 8 tiến trình chiếm CPU)."""
    best = float("inf")
    for i in range(runs):
        n, t0 = 0, time.perf_counter()
        while True:
            f(x)
            n += 1
            el = time.perf_counter() - t0
            if el >= 0.05:
                break
        best = min(best, el / n)
        if best >= limit and i:
            break
    return best
def linear_ok(f, make):
    """(đạt, cỡ nền, t1, t4): t4 là thời gian trên make(4 × cỡ nền), phải dưới 8 × t1."""
    for s in (1, 2, 4):
        t1 = best_time(f, make(s))
        t4 = best_time(f, make(4 * s), limit=8 * t1)
        if t4 < 8 * t1:
            break
    return t4 < 8 * t1, s, t1, t4
def linear(what, f, make):
    ok, s, t1, t4 = linear_ok(f, make)
    check(ok, f"{what} tuyến tính: {make(s)[:14]!r}… (cỡ nền {s}) mất {t1:.3f} s, gấp 4 độ dài mất {t4:.3f} s "
              f"(phải dưới 8 lần; tuyến tính ~4, bậc hai ~16)")
# Chính phép đo: hàm tuyến tính mà chi phí mỗi byte nhảy bậc một lần giữa n và 4n (chuỗi vừa cache ở n, không vừa ở 4n)
# không được đỏ oan. Job check Linux của main a3d8647: pipe_sh_path trên nhiều ống đường dài 0,007 → 0,058 s, cả ba lượt
# ~8,3 lần, mà ở máy khác cùng ca là 3,9 lần (gấp 16 là 13,4). Hàm giả chỉ tốn CPU, không đọc chuỗi (count đọc chuỗi
# thì chính nó nhảy bậc vì cache: 2 → 8 MB và 4 → 16 MB đều ~8 lần ở một máy; reviewer): gấp 4 việc mỗi byte khi chuỗi
# dài hơn 300 KB, tỉ lệ ~16 ở n = 200 KB, ~4 ở cỡ nền 2 và 4. Hàm bậc hai thật (đếm từ mỗi vị trí bội 100 tới cuối chuỗi) vẫn phải đỏ.
_step = lambda x: sum(range(len(x) // 4 * (4 if len(x) > 300_000 else 1)))
ok, s, t1, t4 = linear_ok(_step, lambda k: "a" * 200_000 * k)
# s > 1: lượt đầu (cỡ nền 1, ~16 lần) phải đỏ, để ca chứng minh nhánh đo lại ở cỡ lớn hơn chứ không xanh suông (reviewer).
check(ok and s > 1, f"linear không đỏ oan với chi phí nhảy bậc một lần giữa n và 4n, qua lượt đo lại: cỡ nền {s}, "
                    f"{t1:.4f} → {t4:.4f} s")
ok, s, t1, t4 = linear_ok(lambda x: [x.count("a", i) for i in range(0, len(x), 100)], lambda k: "a" * 20_000 * k)
check(not ok, f"linear vẫn bắt hàm bậc hai: cỡ nền {s}, {t1:.4f} → {t4:.4f} s ({t4 / t1:.1f} lần)")
suspicious = lambda s: [re.search(rx, s, re.IGNORECASE) for rx, _l in a.SUSPICIOUS]
for w in ("push", "reset", "clean", "checkout", "branch", "rm", "remove-item", "npm", "docker", "terraform", "helm", "gh",
          "filter-branch", "switch", "worktree remove", "find", "docker compose", "docker compose down", "redis-cli", "push -u"):
    linear("mẫu SUSPICIOUS trên dòng nhiều X", suspicious, lambda k, w=w: (w + " ") * 1000 * k)
linear("mẫu SUSPICIOUS trên dòng nhiều restore rồi --staged", suspicious, lambda k: "restore " * 4000 * k + "--staged")
for w in ("helm", "checkout", "push", "docker", "gh", "branch"):
    linear("suspicious_labels trên dòng nhiều X", lambda c: a.suspicious_labels(c, a.SUSPICIOUS),
           lambda k, w=w: (w + " ") * 1250 * k)
# Shell nhận thân heredoc: SHELL_WORD của ba09758 quét `[^\n|;&]*` từ mỗi tên shell (`"bash "*10000 + "; cat <<EOF"` 16
# giây). shell_word phải khớp đúng những chuỗi regex đó khớp, cả khi chuỗi kết thúc bằng `\n` (`$` khớp trước nó).
OLD_SHELL_WORD = re.compile(r"\b(bash|sh|zsh|dash|pwsh|powershell|cmd)(\.exe)?\b[^\n|;&]*$", re.IGNORECASE)
SW_WORDS = ["bash", "BASH", "baſh", "sh", "SH", "zsh", "dash", "pwsh", "powershell", "cmd", "cmd.exe", "bash.exe", ".exe", "x",
            "-", "é", "K", "_", "1", "git-bash", "bashx"]
SW_SEPS = [" ", " ", "", "\n", "\n", ";", "|", "&", "&&", "\t", "\r", " "]
diff, cut, eol = [], 0, 0
for _ in range(20000):
    s = "".join(rnd.choice(SW_WORDS) + rnd.choice(SW_SEPS) for _ in range(rnd.randint(1, 6)))
    mo = OLD_SHELL_WORD.search(s)
    if bool(mo) != bool(a.shell_word(s)):
        diff.append(s)
    elif mo:
        cut += bool(re.search(r"[\n|;&]", s[:mo.start()]))
        eol += s.endswith("\n")
check(not diff, f"shell_word phải khớp đúng những chuỗi SHELL_WORD cũ khớp: {len(diff)} chuỗi khác, vd {diff[:3]!r}")
check(cut >= 500 and eol >= 200, f"lô vi sai phải đi qua tên shell sau `\\n|;&` ({cut}) và chuỗi kết thúc bằng `\\n` ({eol})")
linear("suspicious_labels trên dòng nhiều tên shell trước heredoc", lambda c: a.suspicious_labels(c, a.SUSPICIOUS),
       lambda k: "bash " * 1250 * k + "; cat <<EOF")
# `<<NAME` trên dòng cuối (không có `\n`): mỗi lần thử không được quét tới hết chuỗi (ba09758: `"<<A "*5000` 0,7 giây,
# `"wc <<< x; "*8000` 4,4 giây).
for make in (lambda k: "<<A " * 2500 * k, lambda k: "wc <<< x; " * 2000 * k):
    linear("suspicious_labels trên dòng cuối nhiều `<<`", lambda c: a.suspicious_labels(c, a.SUSPICIOUS), make)
# Nháy kép chưa đóng: che nháy không được thử lại từ mỗi `\"` (ba09758: `'\\"'*20000` 6,7 giây).
linear("suspicious_labels trên chuỗi `\\\"` dài", lambda c: a.suspicious_labels(c, a.SUSPICIOUS), lambda k: '\\"' * 2500 * k)
# Phép gán trước shell sau ống (2.8): giá trị gán không được nuốt `|` hay `<<<`, không thì mỗi here-string quét tới cuối dòng
# (reviewer: 8 KB 0,2 giây, 32 KB 3,2 giây).
linear("suspicious_labels trên chuỗi here-string qua ống có phép gán", lambda c: a.suspicious_labels(c, a.SUSPICIOUS),
       lambda k: "cat <<<a" + "| x=<<<a" * 1000 * k + "| foo")
# expand của ba09758 duyệt cả env ở mỗi đoạn có `$` (vài nghìn phép gán rồi vài nghìn `echo $x`: 12 giây). Bản mới chỉ thay
# một lượt khi thứ tự không đổi kết quả: phải cho đúng kết quả của vòng cũ (giữ nguyên văn ở đây), với env thứ tự ngẫu nhiên,
# giá trị có `$`, `$A$B`, `${A}`, `$A}`, `$$A`, tên Unicode.
def old_expand(text, env):
    if "$" not in text:
        return text
    for name, val in env.items():
        if name in text:
            text = re.sub(r"\$\{?" + name + r"\b\}?", lambda _m, v=val: v, text)
    return text
E_NAMES = ["A", "B", "AB", "A1", "_", "vé", "D"]
E_VALS = ["", "x", "1", "/tmp/w", "$A", "$B", "${A}", "$", "{", "}", "B", "$v\u00e9", "a$A"]
E_TEXT = ["$", "${", "}", "{", "x", " ", "/", "\\", "é", "1"] + ["$" + n for n in E_NAMES] + ["${" + n + "}" for n in E_NAMES]
diff, fast = [], 0
for _ in range(30000):
    env = {n: rnd.choice(E_VALS) for n in rnd.sample(E_NAMES, rnd.randint(0, len(E_NAMES)))}
    # Nửa số lần chèn 70 biến đệm vào giữa: env quá 64 tên thì expand đi đường tìm tên sau `$` theo thứ tự env (2.4).
    if rnd.random() < 0.5:
        items = list(env.items()) + [("z%d" % i, rnd.choice(E_VALS)) for i in range(70)]
        rnd.shuffle(items)
        env = dict(items)
    s = "".join(rnd.choice(E_TEXT) for _ in range(rnd.randint(1, 8)))
    want = old_expand(s, env)
    if a.expand(s, env) != want:
        diff.append((s, env))
    refs = [m for m in a.VAR_REF.finditer(s) if m[1] in env]
    fast += bool(refs) and not any("$" in env[m[1]] or a.adjacent(s, m.start()) for m in refs) and want != s
check(not diff, f"expand phải cho đúng kết quả của vòng thay từng biến: {len(diff)} chỗ khác, vd {diff[:3]!r}")
# Đường tìm tên sau `$` (2.4) không được chậm hơn hẳn vòng cũ khi một đoạn có nhiều chỗ thay khác nhau (reviewer 2.4: 3000
# `$vN` sát nhau với 3000 biến từng chậm gấp 9 lần). Tỉ lệ với chính vòng cũ trên cùng máy, không phụ thuộc tốc độ runner.
E_BIG = {"v%d" % i: "1" for i in range(3000)}
for text in ("".join("$v%d" % i for i in range(3000)), " ".join("$v%d" % i for i in range(3000)) + " $v1$v2"):
    for _ in range(3):
        t_new, t_old = best_time(lambda t: a.expand(t, E_BIG), text), best_time(lambda t: old_expand(t, E_BIG), text)
        if t_new < 2 * t_old:
            break
    check(t_new < 2 * t_old, f"expand với nhiều chỗ thay khác nhau mất {t_new:.3f} s, vòng cũ {t_old:.3f} s (phải dưới 2 lần)")
check(fast >= 3000, f"lô vi sai phải đi qua đường thay một lượt ({fast})")
# `D=x && a &`: cả danh sách chạy nền ở shell con, lệnh sau `&` thấy D cũ. Bash xoá /src, <dự án>/src.
for cmd in ("D=/; D=/tmp/w/ && true & rm -rf ${D}src", "D=/tmp/x && true &\nrm -rf $D/src", "D=/tmp/x/ || true &\nrm -rf ${D}src"):
    check("xoá đệ quy" in a.suspicious_labels(cmd, a.SUSPICIOUS), f"phép gán trong danh sách chạy nền không tới lệnh sau: {cmd!r}")
for make in (lambda k: " ".join("v%d=1" % i for i in range(625 * k)) + "; " + "echo $x; " * 625 * k,
             lambda k: "unset " + " ".join("v%d" % i for i in range(625 * k)) + "; " + "echo $x; " * 625 * k,
             # 2.4: giá trị có `$` và chỗ thay đứng sát nhau từng duyệt cả env mỗi đoạn.
             lambda k: "D=$H " + " ".join("v%d=1" % i for i in range(625 * k)) + "; " + "echo $D; " * 625 * k,
             lambda k: " ".join("v%d=1" % i for i in range(625 * k)) + "; " + "echo $v1$v2; " * 625 * k):
    linear("suspicious_labels trên nhiều biến rồi nhiều đoạn có `$`", lambda c: a.suspicious_labels(c, a.SUSPICIOUS), make)
# 2.4: nhiều biến rồi nhiều heredoc vào shell từng chép và so cả env vài lần mỗi heredoc (V biến, H heredoc: V·H). Assert
# tỉ lệ: V biến cùng H heredoc phải dưới 1,6 lần tổng của từng phần riêng (V biến 5 heredoc, 5 biến H heredoc); bản cũ ~2,8.
hd = lambda v, h: " ".join("v%d=1" % i for i in range(v)) + "; " + "bash <<E\necho $x\nE\n" * h
sl = lambda c: a.suspicious_labels(c, a.SUSPICIOUS)
for _ in range(3):
    t_vh, t_v, t_h = best_time(sl, hd(2500, 500), runs=2), best_time(sl, hd(2500, 5)), best_time(sl, hd(5, 500))
    if t_vh < 1.6 * (t_v + t_h):
        break
check(t_vh < 1.6 * (t_v + t_h), f"nhiều biến rồi nhiều heredoc: 2500 biến 500 heredoc mất {t_vh:.3f} s, 2500 biến 5 heredoc "
                                f"{t_v:.3f} s, 5 biến 500 heredoc {t_h:.3f} s (phải dưới 1,6 lần tổng)")
# Thân `bash -c '…'` (cả cờ gộp -lc) là chương trình của shell con: biến không export của shell cha là rỗng trong thân, biến
# gán trong thân không ra ngoài. Đích ghi bên cạnh là đích bash 5.2 xoá thật (rm thay bằng echo), thư mục /tmp/w không có.
for cmd in ("D=/tmp/w; bash -c 'D=/; rm -rf $D'",               # xoá /
            "D=/tmp/w; sh -c 'rm -rf $D/a'",                     # D không export: xoá /a
            "D=/tmp/w; cd /tmp && sh -c 'rm -rf $D/a'",          # xoá /a
            "bash -lc 'rm -rf /'",
            "D=/; bash -c 'true; D=/tmp/w'; rm -rf $D",          # D gán trong thân không ra shell cha: xoá /
            "D=/; bash -c \"true; D=/tmp/w\"; rm -rf $D",
            'D=/tmp/w; bash -c "rm -rf \\$D/a"',                 # \$ trong nháy kép: shell con tự thay D (rỗng), xoá /a
            "bash -c \"true; D=/tmp/w; bash -c 'rm -rf \\$D/a'\""):  # lồng nhau: D không export sang shell cháu, xoá /a
    check(a.suspicious_labels(cmd, a.SUSPICIOUS), f"thân bash -c là phạm vi shell con: {cmd!r}")
# Thân -c của shell cục bộ trơn thừa hưởng thư mục cd, biến có từ trước lấy lại giá trị sau thân, kể cả thân lồng nhau.
for cmd in ("cd /tmp/w && bash -c 'rm -rf src'", "D=/tmp/y/; bash -c 'echo hi'; rm -rf ${D}src",
            "D=/tmp/y/; bash -c \"bash -c 'echo hi'\"; rm -rf ${D}src"):
    check(not a.suspicious_labels(cmd, a.SUSPICIOUS), f"thân bash -c vô hại không được thành nghi: {cmd!r}")
got = [full for _p, full, _c, _s in a.segments(a.shell_text('bash -c "rm -rf \\"a b\\" \\$D"'))]
check(got == ["bash", 'rm -rf "a b" $D'], f"thân -c nháy kép gỡ thoát như bash (`\\\"` thành `\"`, `\\$` thành `$`): {got!r}")
# Nháy lẻ trong thân heredoc đưa vào shell hay trong comment không ghép với nháy của lệnh sau thành một chuỗi nuốt rm.
# cd lỗi thì rm sau EOF chạy ở thư mục dự án.
for cmd, tool in (("cd /tmp/w && bash <<'EOF'\n# don't\nEOF\nrm -rf src 'x'", "Bash"),
                  ("cd /tmp/w && bash <<'EOF'\necho don't\nEOF\nrm -rf src 'x'", "Bash"),
                  ("# Clean build artifacts (don't touch src)\nrm -rf build 'some dir'", "Bash"),
                  ("# don't\nrm -rf src 'x'", "Bash"), ("# don't\nRemove-Item -Recurse src 'x'", "PowerShell")):
    check(a.suspicious_labels(cmd, a.SUSPICIOUS, tool), f"nháy không ghép qua thân heredoc hay comment: {tool} {cmd!r}")
check(not a.suspicious_labels("# don't\nrm -rf node_modules 'dist'", a.SUSPICIOUS), "comment có nháy lẻ: đích vô hại vẫn vô hại")
# `\` + xuống dòng giữa shell và `<<`: bash nối thành một lệnh, thân heredoc là lệnh của shell đó.
for cmd in ("bash \\\n<<'EOF'\nrm -rf src\nEOF", "bash \\\n  -s <<'EOF'\nrm -rf src\nEOF",
            "bash \\\n<<'EOF'\n# x \\\nD=/; rm -rf $D\nEOF"):  # `\` cuối comment trong thân là chữ: bash xoá /
    check(a.suspicious_labels(cmd, a.SUSPICIOUS), f"dòng mở heredoc nối qua `\\`: thân đưa vào bash là lệnh: {cmd!r}")
# `\` cuối comment là chữ, bash chạy rm ở dòng sau: cách đọc exact cũng phải đọc không nối dòng (nối thì rm vào comment).
check(a.suspicious_labels("# don't \\\nrm -rf src 'x'", a.SUSPICIOUS), "`\\` cuối comment có nháy lẻ: rm ở dòng sau vẫn nghi")
# Cờ trước cụm c: cờ dài, `-o`/`-O` kèm tên, cụm cờ ngắn kết thúc bằng o kèm tên, `--` sau cụm c. Bash 5.2 vẫn chạy thân
# (rm thay bằng echo), mà mọi cách đọc khác che thân như một chuỗi.
for cmd, label in (("bash -o pipefail -c 'rm -rf /'", "xoá đệ quy"), ("bash --login -c 'rm -rf /'", "xoá đệ quy"),
                   ("bash -euo pipefail -c 'rm -rf /'", "xoá đệ quy"), ("bash -O extglob -c 'rm -rf /'", "xoá đệ quy"),
                   ("bash --norc --noprofile -c 'git push --force origin main'", "force-push / xoá nhánh remote"),
                   ("D=/tmp/w; bash -euo pipefail -c 'D=/; rm -rf $D'", "xoá đệ quy"),  # xoá /
                   ("D=/tmp/w; bash -c -- 'rm -rf $D/a'", "xoá đệ quy"),                # xoá /a
                   # chỉ cách đọc exact có nối dòng thấy `bash -c`: xoá /
                   ("D=/tmp/w; bash \\\n  -c 'D=/; rm -rf $D'", "xoá đệ quy")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check(label in got, f"cờ trước -c, `--` sau -c, `\\` + xuống dòng trước -c: thân vẫn là lệnh: {cmd!r}: {got!r}")
# Cụm cờ dài hay chuỗi cờ dài không làm audit chậm: regex thân -c không được backtrack bậc hai hay mũ (cụm c
# `-[A-Za-z]*c[A-Za-z]*` mất ~20 giây với 30000 chữ c), lần khớp từ một shell không quét lại qua các shell sau trong chuỗi
# cờ (`bash -o bash -o …` mất ~14 giây khi tên của -o nhận cả shell). Bản tuyến tính mất dưới 0,2 giây mỗi ca.
import time
slow = []
for cmd in ("sh -" + "c" * 30000, "bash -" + "c" * 16000, "bash" + " -o" * 5000 + " x", "bash" + " --a" * 5000,
            "bash" + " -euo pipefail" * 3000, "bash -o " * 5000, "bash" + " --bash" * 5000):
    t = time.monotonic()
    a.suspicious_labels(cmd, a.SUSPICIOUS)
    t = time.monotonic() - t
    if t > 3:
        slow.append((cmd[:16], round(t, 1)))
check(not slow, f"suspicious_labels quá 3 giây trên cụm cờ dài (đầu lệnh, giây): {slow}")
# Shell có tiền tố chữ nối bằng `-` (git-bash của Git for Windows) vẫn gỡ thân -c như 96f49a6. Cách đọc khác không bù
# được: SHELL_C không nhận cụm `-lc`, còn với `-c` trơn chúng thế env của cha vào thân.
for cmd in ("git-bash -lc 'rm -rf /'", "git-bash.exe -lc 'rm -rf /'", "D=/tmp/w; git-bash -c 'D=/; rm -rf $D'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"shell có tiền tố chữ nối bằng `-`: thân -c vẫn là lệnh: {cmd!r}: {got!r}")
# Dấu SNAP (chỗ toán tử heredoc, 8dc3d0d) chỉ đặt ở cách đọc parent_env: chen giữa shell và cờ (`bash <<EOF -c '…'`) nó làm
# cách đọc exact không gỡ được thân -c (reviewer). Bash 5.2: thân -c chạy, xoá $HOME/proj, ~ hay / (X không export).
for cmd in ("D=/tmp/x; bash <<EOF -c 'D=$HOME/proj; rm -rf $D'\nEOF", "D=/tmp/x; bash <<'EOF' -lc 'D=~; rm -rf $D'\nEOF",
            "X=/tmp/a; bash <<EOF -c 'rm -rf $X'\nEOF"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"toán tử heredoc giữa shell và -c: thân -c vẫn là phạm vi shell con: {cmd!r}: {got!r}")
# Thân <<EOF có sẵn mọi ký tự mà cách đọc parent_env từng dùng làm chỗ giữ cho `\$` (reviewer): không được ném lỗi làm sập
# cả báo cáo, rm vẫn nghi.
for cmd in ("bash <<EOF\nrm -rf src \x06\ue000\ue001\ue002\nEOF", "D=/tmp/x; bash <<EOF\nrm -rf \\$D/src \x06\ue000\ue001\ue002\nEOF"):
    try:
        got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    except Exception as exc:
        got = exc
    check(isinstance(got, list) and "xoá đệ quy" in got, f"ký tự lạ trong thân <<EOF không làm audit chết, rm vẫn nghi: {cmd!r}: {got!r}")
# Shell nhận cả sau `-` thì cờ và tên của -o không được đi qua chỗ một shell khác mở (`--x-bash`, `-o x-bash`): lần khớp
# từ mỗi shell quét lại tới cuối chuỗi cờ, bậc hai (~10 giây với cờ dài `--\w[\w-]*`, ~6 giây với tên `\w[\w-]*`).
# `bash -bash …`, `git-bash --x-git-bash …` (chậm từ 27727f5 do SHELL_C và mẫu filter-branch) có assert riêng ở khối sau
# "chuỗi trùng chỗ giữ nháy".
slow = []
for cmd in ("bash" + " --x-bash" * 5000, "x-bash -o x-bash" * 3000, "bash" + " -o x-bash" * 3000):
    t = time.monotonic()
    a.suspicious_labels(cmd, a.SUSPICIOUS)
    t = time.monotonic() - t
    if t > 3:
        slow.append((cmd[:16], round(t, 1)))
check(not slow, f"suspicious_labels quá 3 giây trên chuỗi cờ có shell sau `-` (đầu lệnh, giây): {slow}")
# Cờ `+` (`+e`, cụm `+c`), cờ sau cụm c (`-c -x`, `-c -o pipefail`), tên của -o trong nháy hay có `-`, `--rcfile`/`--init-file`
# kèm tham số, cụm c có o kèm tên (`-co pipefail`, `-oc pipefail`, `-cO extglob`): bash 5.2 vẫn chạy thân (rm thay bằng echo,
# đích ghi bên cạnh), mà mọi cách đọc khác che thân như một chuỗi. `--login` trước `-c +e` và `-c -o pipefail`: không có nó thì
# SHELL_C nhận `bash -c`, thân không bị che và `+e`, `pipefail` bị coi là đích của rm, nên đã nghi sẵn mà không nhờ gỡ thân.
for cmd in ("bash +e -c 'rm -rf /'", "D=/tmp/w; bash +e -c 'rm -rf $D/a'",  # xoá /a
            "D=/tmp/w; bash +e -c 'D=/; rm -rf $D'",                         # xoá /
            "D=/tmp/w; bash -c -x 'rm -rf $D/a'", "D=/tmp/w; bash -c -x 'D=/; rm -rf $D'",
            "D=/tmp/w; bash -o pipefail -c -e 'rm -rf $D/a'",
            "bash -o 'pipefail' -c 'rm -rf /'", "D=/tmp/w; bash -o 'pipefail' -c 'rm -rf $D/a'",
            "D=/tmp/w; bash -o \"pipefail\" -c 'rm -rf $D/a'",
            "bash -o interactive-comments -c 'rm -rf /'", "D=/tmp/w; bash -o interactive-comments -c 'rm -rf $D/a'",
            "bash --rcfile /dev/null -c 'rm -rf /'", "D=/tmp/w; bash --rcfile /dev/null -c 'rm -rf $D/a'",
            "D=/tmp/w; bash --init-file x -c 'rm -rf $D/a'", "D=/tmp/w; bash --login --rcfile x -c 'rm -rf $D/a'",
            "bash -co pipefail 'rm -rf /'", "D=/tmp/w; bash -co pipefail 'rm -rf $D/a'",
            "D=/tmp/w; bash -oc pipefail 'rm -rf $D/a'", "D=/tmp/w; bash -cO extglob 'rm -rf $D/a'",
            "D=/tmp/w; bash +c 'rm -rf $D/a'", "D=/tmp/w; bash +ec 'rm -rf $D/a'",
            "D=/tmp/w; bash --login -c +e 'rm -rf $D/a'", "D=/tmp/w; bash --login -c -o pipefail 'rm -rf $D/a'",
            "D=/tmp/w; bash +x -c -o 'pipefail' 'rm -rf $D/a'"):  # thử `-o` trơn trước `-o tên` thì `'pipefail'` thành thân
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"cờ `+`, cờ sau cụm c, tên của -o, --rcfile, cụm c có o: thân vẫn là lệnh: {cmd!r}: {got!r}")
# Các dạng cờ trên không làm regex thân -c chậm. Cờ trước cụm c không được giống cụm c: không thì `bash -c -c …` (không thân)
# thử cụm c ở từng `-c` rồi quét cờ sau tới cuối, bậc hai từ một shell. Tham số của --rcfile không mở bằng `-`/`+`: không thì
# `--rcfile --rcfile …` tách được theo Fibonacci cách. Cờ `+`, tên, tham số không đi qua chỗ một shell khác mở (`+bash`,
# `-o x-bash` sau cụm c, `--rcfile bash`, `--rcfile /bash`, `--rcfile /bash.exe`).
slow = []
for cmd in ("bash -c" + " -x" * 10000, "bash" + " -c" * 10000, "bash" + " +c" * 10000, "bash" + " +e" * 5000,
            "bash" + " -o 'x'" * 5000, "bash" + " -o a-b" * 5000, "bash" + " --rcfile /x" * 5000,
            "bash" + " --rcfile /bash" * 5000, "bash -c" + " -o x-bash" * 3000, "bash" + " -co x" * 5000,
            "bash -c -x " * 3000, "bash" + " -o bash" * 5000, "bash" + " --rcfile bash" * 5000,
            "bash" + " --rcfile /bash.exe" * 5000, "bash" + " +bash" * 5000, "bash" + " --rcfile" * 5000,
            "bash" + " --rcfile +x" * 5000):
    t = time.monotonic()
    a.suspicious_labels(cmd, a.SUSPICIOUS)
    t = time.monotonic() - t
    if t > 3:
        slow.append((cmd[:24], round(t, 1)))
check(not slow, f"suspicious_labels quá 3 giây trên chuỗi cờ `+`, cờ sau cụm c, tên, --rcfile (đầu lệnh, giây): {slow}")
# Cách đọc strict: thân -c gỡ bằng regex mở rộng của 0a8cd90 (cách đọc exact giữ regex của 1667825). `-` lẻ sau cụm c kết
# thúc cờ như `--`: bash 5.2 vẫn chạy thân (`bash - -c` thì không). Đích bash xoá thật ghi bên cạnh (rm thay bằng echo).
for cmd, tool in (("bash -c - 'rm -rf /'", "Bash"), ("bash -lc - 'rm -rf /'", "Bash"),
                  ("D=/tmp/w; bash -c - 'D=/; rm -rf $D'", "Bash"),  # xoá /
                  ("D=/tmp/w; sh -c - 'rm -rf $D/a'", "Bash"),       # xoá /a
                  ("D=/tmp/w; bash -lc - 'rm -rf $D/a'", "Bash"),    # xoá /a
                  # PowerShell cũng đọc strict: không thì mất phần gỡ thân của 0a8cd90 (cờ `+`) mà exact không còn làm
                  ("bash +e -c 'rm -rf /'", "PowerShell"), ("bash -lc - 'rm -rf /'", "PowerShell")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool)
    check("xoá đệ quy" in got, f"`-` lẻ sau cụm c, cờ `+`: thân -c vẫn là lệnh: {tool} {cmd!r}: {got!r}")
# Chỗ các cách đọc khác lệch làm rm trông vô hại, cách đọc strict đọc như bash 5.2 (rm thay bằng echo, xoá src ở thư mục dự
# án): `\'`, `\"` ngoài nháy là ký tự thoát, không mở chuỗi nuốt lệnh sau; thân heredoc rỗng (dòng đóng ngay sau dòng mở).
for cmd in ("echo it\\'s\nrm -rf src 'x'", "echo it\\'s; rm -rf src 'x'", 'echo a\\"b\nrm -rf src "x"',
            "cat <<'EOF'\nEOF\nrm -rf src", "cat <<EOF\nEOF\nrm -rf src", "cat > f <<'EOF'\nEOF\nrm -rf src"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"nháy thoát ngoài chuỗi, thân heredoc rỗng: rm vẫn là lệnh: {cmd!r}: {got!r}")
for cmd in ("cd /tmp/w && rm -rf src", "D=/tmp/w; rm -rf $D", "cat <<'EOF'\nrm -rf src\nEOF", "cat <<'EOF'\n\nrm -rf src\nEOF",
            "echo it\\'s; rm -rf node_modules 'dist'"):
    check(not a.suspicious_labels(cmd, a.SUSPICIOUS), f"cách đọc strict không biến lệnh vô hại thành nghi: {cmd!r}")
# Thân <<EOF không nháy: cách đọc strict thay `$D` bằng giá trị của shell cha như bash (xoá /tmp/x/a). Phép hợp vẫn báo lệnh
# này vì cách đọc blank không đoán biến của shell cha (sc1, báo thừa có chủ ý), nên kiểm thẳng đoạn rm của cách đọc strict.
got = [f for _p, f, _c, _s in a.segments(a.shell_text("D=/tmp/x; bash <<EOF\nrm -rf $D/a\nEOF")) if "rm" in f]
check(got == ["rm -rf /tmp/x/a"], f"thay biến của shell cha trong thân <<EOF: {got!r}")
# Biến bị đổi mà các cách đọc khác không theo (bash 5.2 xoá đích ghi bên cạnh). Thân <<EOF không nháy: shell cha thay `$D`
# trong thân TRƯỚC khi shell con chạy, kể cả trong phạm vi lồng bên trong; phép gán trong thân không đổi được `$D` đó.
# read, mapfile, readarray, getopts, printf -v, local, for, eval, `.`: biến thành không biết; unset: rỗng. Phép gán trong một
# khâu của ống chạy ở shell con, sau `||` có thể không chạy: không biết.
for cmd in ("D=/; bash <<EOF\nD=/tmp/w && rm -rf $D/a\nEOF",             # xoá //a
            "D=/; bash <<EOF\nD=/tmp/w; rm -rf $D\nEOF", "D=/; sh <<EOF\nD=/tmp/w\nrm -rf ${D}\nEOF",  # xoá /
            "D=/; bash <<EOF\nbash <<'X'\nD=/tmp/w; rm -rf $D/a\nX\nEOF",  # xoá //a
            'D=/tmp/w; read D <<< /; rm -rf "$D"', 'D=/tmp/w; read -r D <<< /; rm -rf "$D"',  # xoá /
            'D=/tmp/w; mapfile -t D <<< /; rm -rf "$D"', 'D=/tmp/w; readarray -t D <<< /; rm -rf "$D"',
            'D=/tmp/w; printf -v D /; rm -rf "$D"', 'D=/tmp/w; while read D; do\nrm -rf "$D"\ndone <<< /',
            'D=/tmp/w; for D in /; do\nrm -rf "$D"\ndone',
            'D=/tmp/w; getopts a D; rm -rf "$D"',                          # xoá đúng tệp tên `?` ở thư mục dự án ("$D": không glob)
            'D=/tmp/w; f() { local D; rm -rf "$D/a"; }; f',                # xoá /a
            "D=/tmp/w; eval 'D=/'; rm -rf \"$D\"", "D=/tmp/w; printf 'D=/' > e.sh; . ./e.sh; rm -rf \"$D\"",  # xoá /
            "D=/tmp/w; unset D; rm -rf $D/a", "D=/tmp/w; unset -v D; rm -rf $D/a",  # xoá /a
            "export D=/tmp/w | rm -rf ${D}src", "D=/tmp/w | true; rm -rf ${D}src",  # xoá src
            "D=/; export D=/tmp/w | true; rm -rf $D", "D=/; true | D=/tmp/w; rm -rf $D",  # xoá /
            "D=/; true || D=/tmp/w; rm -rf $D"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"biến bị đổi mà cách đọc khác không theo: {cmd!r}: {got!r}")
check(not a.suspicious_labels("D=/tmp/w; unset -f D; rm -rf $D/a", a.SUSPICIOUS), "unset -f chỉ xoá hàm: biến giữ giá trị")
# Thân <<EOF không nháy có `\'` hay `$'…'`: chỉ cách đọc strict che đúng, các cách khác để nháy mở chuỗi nuốt dòng rm. `\$D`
# shell cha để nguyên cho shell con thay (D không export: rỗng); `$D` shell cha thay bằng giá trị tại toán tử heredoc, trước
# gán tạm và lệnh sau toán tử trên dòng mở, kể cả khi có thân -c gỡ ra ở giữa. Thân -c sau toán tử vẫn được gỡ (`+e` chỉ
# regex của strict nhận). Bash 5.2 xoá đích ghi bên cạnh (rm thay bằng echo).
for cmd in ("D=/tmp/w; bash <<EOF\necho it\\'s\nrm -rf \\$D/a\necho 'x'\nEOF",                # xoá /a
            "D=/tmp/w; bash <<EOF\nprintf $'a\\'b\\n'\nrm -rf \\$D/a\necho 'x'\nEOF",        # xoá /a
            "D=/; bash <<EOF; D=/tmp/w\necho it\\'s\nrm -rf $D/x\necho 'x'\nEOF",           # xoá //x
            "D=/; D=/tmp/w bash <<EOF\necho it\\'s\nrm -rf $D/x\necho 'x'\nEOF",            # xoá //x
            "D=/; bash <<EOF; D=/tmp/w\nprintf $'a\\'b\\n'\nrm -rf $D/x\necho 'x'\nEOF",    # xoá //x
            "D=/; bash <<EOF && D=/tmp/w\necho it\\'s\nrm -rf $D/x\necho 'x'\nEOF",         # xoá //x
            "D=/; bash <<EOF; bash +e -c 'true'; D=/tmp/w\necho it\\'s\nrm -rf $D/x\necho 'x'\nEOF",  # xoá //x
            "bash <<EOF +e -c 'rm -rf /'; true\necho it\\'s\nEOF"):                         # xoá /
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"thân <<EOF: `\\$` là của shell con, env của shell cha chụp tại toán tử: {cmd!r}: {got!r}")
# Cùng lớp khi biến là cờ hay tên lệnh (reviewer chặn vòng 3; mọi bản trước trả []): bản so mẫu cũng phải thay `$X` bằng giá
# trị tại toán tử, và `\$X` bằng env của shell con (gán trong thân) sau khi bỏ `\`. Bash 5.2 chạy `rm -rf /x`.
for cmd in ("O=-rf; bash <<EOF; O=-f\necho it\\'s\nrm $O /x\necho 'x'\nEOF",        # cờ, gán sau toán tử
            "O=-rf; O=-f bash <<EOF\necho it\\'s\nrm $O /x\necho 'x'\nEOF",         # cờ, gán tạm
            "C=rm; bash <<EOF; C=echo\necho it\\'s\n$C -rf /x\necho 'x'\nEOF",      # tên lệnh, gán sau toán tử
            "C=rm; C=echo bash <<EOF\necho it\\'s\n$C -rf /x\necho 'x'\nEOF",       # tên lệnh, gán tạm
            "C=echo; bash <<EOF\necho it\\'s\nC=rm; \\$C -rf /x\necho 'x'\nEOF",   # `\$`: shell con thay
            "O=-f; bash <<EOF\nO=-rf; rm \\$O /x\nEOF"):                              # `\$`, không mẹo nháy
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"thân <<EOF: biến là cờ hay tên lệnh: {cmd!r}: {got!r}")
# Cả lớp đó (lưới dùng chung với bước oracle bash, nơi bash thật kiểm mô hình của lưới): mọi lệnh nguy phải vào A.
spec = importlib.util.spec_from_file_location("heredoc_grid", sys.argv[16])
hg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hg)
grid = [(c, why) for c, danger, why in hg.heredoc_grid() if danger]
missed = [(len(c), c, why) for c, why in grid if "xoá đệ quy" not in a.suspicious_labels(c, a.SUSPICIOUS)]
check(len(grid) >= 800 and not missed, f"lưới thân <<EOF ({len(grid)} lệnh nguy): mục A bỏ sót {len(missed)}, ngắn nhất: "
      + "; ".join(f"{why}: {c!r}" for _n, c, why in sorted(missed)[:5]))
# Lưới thứ hai (2.8 bước 3): phép gán bash có thể áp hay không, trong và ngoài thân heredoc, `bash -c`, lớp trộn.
grid = [(c, why) for c, danger, why in hg.assign_grid() if danger]
missed = [(len(c), c, why) for c, why in grid if "xoá đệ quy" not in a.suspicious_labels(c, a.SUSPICIOUS)]
check(len(grid) == 663 and not missed, f"lưới phép gán ({len(grid)} lệnh nguy): mục A bỏ sót {len(missed)}, ngắn nhất: "
      + "; ".join(f"{why}: {c!r}" for _n, c, why in sorted(missed)[:5]))
# Thư mục cd không biết: cd ngay sau `||` chỉ chạy khi lệnh trước lỗi, sau `|` chạy ở shell con (bash chạy rm ở thư mục dự
# án). Đích còn `$` hay lệnh lồng sau khi thay biến đã biết có thể là đường tuyệt đối: cd vào thư mục tạm không làm nó vô hại
# (D chưa gán, `echo` in rỗng: bash xoá /a).
for cmd in ("D=/tmp/w || cd /tmp/w && rm -rf src", "D=/tmp/w || cd /tmp && rm -rf src", "true | cd /tmp && rm -rf src",
            "cd /tmp && rm -rf $D/a", "cd /tmp && rm -rf ${D}/a", "cd /tmp && rm -rf `echo`/a", "cd /tmp && rm -rf $(echo)/a"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"không biết thư mục hay đích sau cd: {cmd!r}: {got!r}")
check(not a.suspicious_labels("cd /tmp && rm -rf src", a.SUSPICIOUS), "cd vào thư mục tạm rồi xoá đích tương đối vẫn vô hại")
# Lệnh bash thật xoá đích nguy hiểm mà mục A từng bỏ sót (MISSED_VP, oracle bash của nhánh vibrant-pascal tìm ra): mục A phải
# nghi. MISSED_VP_PENDING là chỉ số các ca còn bỏ sót, chỉ được GIẢM: ca trong đó mà đã nghi cũng đỏ, để bỏ chỉ số ra và từ đó
# có assert canh. Chú thích mỗi dòng: việc sẽ che các ca đó (kế hoạch port vibrant-pascal).
spec = importlib.util.spec_from_file_location("missed_vp", sys.argv[14])
vp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vp)
MISSED_VP_PENDING = set()  # P2 (heredoc như bash, cách đọc bash) và P3 (cách đọc pure) đã nghi mọi ca
for i, (cmd, why) in enumerate(vp.MISSED_VP):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    if i in MISSED_VP_PENDING:
        check("xoá đệ quy" not in got, f"MISSED_VP[{i}] nay đã nghi: bỏ {i} khỏi MISSED_VP_PENDING để có assert canh: {cmd!r}")
    else:
        check("xoá đệ quy" in got, f"MISSED_VP[{i}] {why}: {cmd!r}: {got!r}")
# Lỗ của 2.8 (docs/viec-can-lam.md) mà bash 5.2 thật xoá đích nguy hiểm: mục A phải gắn đúng nhãn. Các ca đầu cách đọc pure
# hay bash đã bắt nhưng chưa có fixture canh; các ca sau do PR sửa 2.8 (phần rẻ) bắt.
MISSED_28 = [
    ("D=/tmp/x; f() { D=..; }; D=/tmp/x; f; rm -rf node_modules/$D", "xoá đệ quy", "hàm gán D=.. chạy sau phép gán: xoá node_modules/.."),
    ("if false; then echo a\\; fi; D=/tmp/x; fi; rm -rf $D/src", "xoá đệ quy", "`\\;` là chữ, if chỉ đóng ở fi thứ hai: D rỗng, xoá /src"),
    ("for D in a /; do :; done; rm -rf node_modules/$D", "xoá đệ quy", "for để D = /: xoá node_modules//"),
    ("read D </dev/null; rm -rf $D/src", "xoá đệ quy", "read gán D rỗng: xoá /src"),
    ("D=/tmp/w; D+=/../..; rm -rf $D", "xoá đệ quy", "`+=` nối: D = /tmp/w/../.. tức /"),
    ("D=/; rm -rf /tmp/$D", "xoá đệ quy", "xoá chính /tmp"),
    ("true || { cd /tmp/w; D=/tmp/w/; } && rm -rf ${D}src", "xoá đệ quy", "nhóm sau || không chạy: D rỗng, xoá src của dự án"),
    ("(export D=/tmp/w && cd /tmp/w/s)\nrm -rf ${D}src", "xoá đệ quy", "export và cd trong subshell không ra ngoài: xoá src của dự án"),
    ("rm -rf {,/}src", "xoá đệ quy", "brace thành src và /src"),
    ("echo rm -rf src | /bin/bash", "xoá đệ quy", "ống vào /bin/bash: xoá src của dự án"),
    ("git checkout .&", "git checkout -- (bỏ thay đổi)", "`.` dính `&` vẫn là đường dẫn cả thư mục"),
    ("rm \\-rf /x", "xoá đệ quy", "bash bỏ `\\`: cờ -rf, xoá /x"),
    ("rm -rf {/tmp/a,/}", "xoá đệ quy", "brace thành /tmp/a và /: xoá /"),
    ("cat <<'EOF' | X=1 bash\nrm -rf /x\nEOF", "xoá đệ quy", "phép gán trước shell sau ống: thân là lệnh, xoá /x"),
    ("cat <<'EOF' | env bash\nrm -rf /x\nEOF", "xoá đệ quy", "env trước shell sau ống: thân là lệnh, xoá /x"),
    # Reviewer của PR đó: `\` trong brace bash bỏ đi (bản đầu giữ `\` nên tách thành phần sai, main vẫn báo); `}` trong nháy
    # hay có `\`, khoảng trắng trong nháy, `--` trước brace.
    ("rm -rf node_modules{\\x,}", "xoá đệ quy", "brace thành node_modulesx (thư mục của dự án) và node_modules"),
    ("rm -rf dist{,\\src}", "xoá đệ quy", "brace thành dist và distsrc"),
    ("rm -rf {\"/tmp/x}\",/home}", "xoá đệ quy", "`}` trong nháy là chữ: brace thành /tmp/x} và /home"),
    ("rm -rf {/tmp/x\\},/home}", "xoá đệ quy", "`\\}` là chữ: brace thành /tmp/x} và /home"),
    ("rm -rf {/home,\"/tmp/x /tmp/y\"}", "xoá đệ quy", "khoảng trắng trong nháy không tách từ: brace thành /home và một đích"),
    ("rm -rf -- {-src,/tmp/a}", "xoá đệ quy", "sau `--`, -src là đích: xoá ./-src của dự án"),
    # Oracle 2.8 (var_trap3) tìm ra: `\\|` làm SPLIT tách, `#b` sau nó bị coi là đầu comment nên cách đọc pure bỏ cả dòng.
    ("echo a\\|#b; true || { cd /tmp/w; D=/tmp/w/; } && rm -rf ${D}src", "xoá đệ quy",
     "`a\\|#b` là một từ, `#` không mở comment: nhóm sau || không chạy, xoá src của dự án"),
    ("echo a\\;#b; true || { cd /tmp/w; D=/tmp/w/; } && rm -rf ${D}src", "xoá đệ quy",
     "`a\\;#b` là một từ, `#` không mở comment: xoá src của dự án"),
    # Reviewer PR #102: số `\\` lẻ từ 3 trở lên, khoảng trắng thoát trước `#`.
    ("echo a\\\\\\|#b; true || { cd /tmp/w; D=/tmp/w/; } && rm -rf ${D}src", "xoá đệ quy",
     "`a\\\\\\|#b`: `\\\\` rồi `\\|`, `#` giữa từ: xoá src của dự án"),
    ("echo a\\\\\\ #b; true || { cd /tmp/w; D=/tmp/w/; } && rm -rf ${D}src", "xoá đệ quy",
     "`a\\\\\\ #b`: khoảng trắng thoát, `#` giữa từ: xoá src của dự án"),
    # Verifier PR #102: nháy lẻ trong backtick không ghép với nháy ngoài (bash đọc backtick là một khối), nên lệnh giữa hai
    # nháy chạy.
    ("echo `echo a'`\nrm -rf src\necho '", "xoá đệ quy", "nháy trong backtick, rồi rm: xoá src của dự án"),
    ("echo `echo a\\<#'`\nrm -rf src\necho '", "xoá đệ quy", "`\\<#'` trong backtick: xoá src của dự án"),
    ("echo `echo \"`\nrm -rf src\necho \"", "xoá đệ quy", "nháy kép trong backtick: xoá src của dự án"),
    ("echo `echo it's`; rm -rf src # '", "xoá đệ quy", "nháy lẻ trong backtick, nháy trong comment: xoá src"),
    # Reviewer PR #103 (chặn bản đầu): che nháy biết backtick tại chỗ làm lệch với bước dò heredoc (ARITH_X), mất nhãn
    # main có: backtick có nháy lẻ rồi heredoc không nháy có thay lệnh xoá trong thân. Bash xoá src của dự án.
    ("echo `echo it's`\ncat <<EOF\n'\n$(rm -rf src)\n'\nEOF", "xoá đệ quy", "thay lệnh trong thân heredoc sau backtick có nháy lẻ: xoá src"),
    ("echo `echo it's`\ncat <<EOF\n'\n`rm -rf src`\n'\nEOF", "xoá đệ quy", "thay lệnh trong thân heredoc sau backtick có nháy lẻ: xoá src"),
    ("echo `echo it's`\ncat <<-EOF\n\t'\n\t`rm -rf src`\n\t'\n\tEOF", "xoá đệ quy", "thay lệnh trong thân heredoc sau backtick có nháy lẻ: xoá src"),
    ("echo `echo it's`\ncat <<EOF > f\nit's\n`rm -rf src`\nit's\nEOF", "xoá đệ quy", "thay lệnh trong thân heredoc sau backtick có nháy lẻ: xoá src"),
    ("`'` <<EOF\n'\n`rm -rf src`\n'\nEOF", "xoá đệ quy", "thay lệnh trong thân heredoc sau backtick có nháy lẻ: xoá src"),
    ('`\'` <<EOF\n"`"``\'``rm -rf src`\'\nEOF', "xoá đệ quy", "thay lệnh trong thân heredoc sau backtick có nháy lẻ: xoá src"),
    # Reviewer PR #102: khoảng trắng thoát cuối giá trị là một phần giá trị; `${D}src` không nháy bị tách thành hai đích.
    ("D=/tmp/w/\\ ; rm -rf ${D}src", "xoá đệ quy", "D = `/tmp/w/ `: tách thành /tmp/w/ và src, xoá src của dự án"),
    ("D=/tmp/w/\\\t; rm -rf ${D}src", "xoá đệ quy", "tab thoát cuối giá trị: xoá src của dự án"),
    ("D=/tmp/w/\\ \nrm -rf ${D}src", "xoá đệ quy", "khoảng trắng thoát rồi xuống dòng: xoá src của dự án"),
    ("D=/tmp/w/\\  && rm -rf ${D}src", "xoá đệ quy", "khoảng trắng thoát rồi &&: xoá src của dự án"),
    ("export D=/tmp/w/\\ ; rm -rf $D/x", "xoá đệ quy", "$D/x tách thành /tmp/w/ và /x: xoá /x"),
    # Reviewer PR #103: bước dò heredoc, here-string (ARITH_X) không biết backtick: nháy lẻ trong backtick nuốt `<<`, `<<<`
    # nên thay lệnh trong thân heredoc (hay chuỗi đưa vào shell) không được đọc. Bash xoá src; main cũng bỏ sót.
    ('x=`echo a"`\ncat <<EOF\n\'\n$(rm -rf src)\n\'\nEOF', "xoá đệ quy", "nháy lẻ trong backtick trước heredoc, here-string: xoá src"),
    ('x=`echo a"`\ncat <<EOF\n\'\n`rm -rf src`\n\'\nEOF', "xoá đệ quy", "nháy lẻ trong backtick trước heredoc, here-string: xoá src"),
    ('echo `echo it\'s`\ncat <<EOF\n"\n`rm -rf src`\n"\nEOF', "xoá đệ quy", "nháy lẻ trong backtick trước heredoc, here-string: xoá src"),
    ('x=`echo a"`\nbash <<< \'rm -rf src\'', "xoá đệ quy", "nháy lẻ trong backtick trước heredoc, here-string: xoá src"),
    ('cat `"` <<EOF\n\'\n`rm -rf src`\n\'\nEOF', "xoá đệ quy", "nháy lẻ trong backtick trước heredoc, here-string: xoá src"),
    ('x=`echo a"`\ncat <<-EOF\n\t\'\n\t`rm -rf src`\n\t\'\n\tEOF', "xoá đệ quy", "nháy lẻ trong backtick trước heredoc, here-string: xoá src"),
    # Reviewer PR #105: `<<` trong backtick là heredoc mở trong lệnh thay thế; khi bash đọc theo cách strict=2 cũ (ARITH_X) thì
    # main bắt `rm -rf src` dưới dòng đó, còn ARITH_XT bỏ qua backtick có `<<` nên không còn thấy. Bash xoá src.
    ("x=`echo it's`; y=`cat <<EOF`\nrm -rf src\nEOF\necho 'done'", "xoá đệ quy", "heredoc mở trong backtick sau nháy lẻ: xoá src"),
    ("x=`echo it's` y=`cat <<E`\nrm -rf src\nE\necho 'ok'", "xoá đệ quy", "heredoc mở trong backtick sau nháy lẻ: xoá src"),
    ('x=`echo a"`; y=`cat <<EOF`\nrm -rf src\nEOF\necho "ok"', "xoá đệ quy", "heredoc mở trong backtick sau nháy lẻ: xoá src"),
    # Reviewer PR #104: khoảng trắng thoát sau phần trong nháy, và giá trị có khoảng trắng cuối truyền qua phép gán khác.
    ("D='/tmp/w/'\\ ; rm -rf ${D}src", "xoá đệ quy", 'phần nháy rồi `\\ `: D = `/tmp/w/ `, xoá src của dự án'),
    ('D="/tmp/w/"\\ ; rm -rf ${D}src', "xoá đệ quy", 'nháy kép rồi `\\ `: xoá src của dự án'),
    ("D='/tmp/w/'\\\t; rm -rf ${D}src", "xoá đệ quy", 'phần nháy rồi `\\` + tab: xoá src của dự án'),
    ('D=/tmp/w/\\ ; E=$D; rm -rf ${E}src', "xoá đệ quy", '`E=$D` giữ khoảng trắng cuối (phép gán không tách từ): xoá src của dự án'),
    ('D=/tmp/w/\\ ; export E=$D; rm -rf ${E}src', "xoá đệ quy", '`export E=$D` giữ khoảng trắng cuối: xoá src của dự án'),
    # Reviewer PR #106: bản đầu đổi env tại chỗ (assigned() hai ký tự, lượt `E=$D` đọc giá trị mới của cùng câu lệnh) nên
    # mất nhãn main vẫn báo; bash xoá đích ngoài tmp/build ở mọi ca.
    ("D='/tmp/w/'\\ ; E=$D\\ ; rm -rf ${E}src", "xoá đệ quy", "main báo, bản đầu PR #106 bỏ sót"),
    ("D='/tmp/w/'\\ ; E=$D/\\ ; rm -rf ${E}src", "xoá đệ quy", "main báo, bản đầu PR #106 bỏ sót"),
    ("D=\"/tmp/w\"\\ ; export E=$D\\ ; rm -rf $E/x", "xoá đệ quy", "main báo, bản đầu PR #106 bỏ sót"),
    ("D=/srv; export D=/tmp/w/\\  E=$D; rm -rf \"${E}src\"", "xoá đệ quy", "main báo, bản đầu PR #106 bỏ sót"),
    ("D=/tmp/w/\\ ; export E=$D F=$E; rm -rf \"${F}src\"", "xoá đệ quy", "main báo, bản đầu PR #106 bỏ sót"),
    ("readonly D=/tmp/w/\\  E=$D; rm -rf \"${E}src\"", "xoá đệ quy", "main báo, bản đầu PR #106 bỏ sót"),
    ("D='/tmp'\\ E=$D E=$D && rm -rf $E", "xoá đệ quy", "main báo, bản đầu PR #106 bỏ sót"),
    ("declare D='/tmp'\\ x; E=$D; rm -rf ${E}dist/x", "xoá đệ quy", "main báo, bản đầu PR #106 bỏ sót"),
    ("D=/tmp\\;;E=$D F=$E; rm -rf $F", "xoá đệ quy", "main báo, bản đầu PR #106 bỏ sót"),
    # Reviewer PR #106 (lỗ còn lại của esc2, mọi bản bỏ sót): khoảng trắng cuối nằm trong nháy, và giá trị ghép thêm chữ hay
    # biến (`E=x$D`, `E=$D$D`, `E=$D'x'`): phép gán không tách từ nên E giữ khoảng trắng, `${E}src` không nháy tách ra.
    ("D='/tmp/w/ '; E=$D; rm -rf ${E}src", "xoá đệ quy", "khoảng trắng cuối trong nháy qua E=$D: xoá src"),
    ('D="/tmp/w/ "; E=$D; rm -rf ${E}src', "xoá đệ quy", "khoảng trắng cuối trong nháy kép qua E=$D: xoá src"),
    ("D='/tmp/w/ '; export E=$D; rm -rf ${E}src", "xoá đệ quy", "khoảng trắng cuối trong nháy qua export E=$D: xoá src"),
    ("D=/tmp/w/\\ ; E=x$D; rm -rf ${E}src", "xoá đệ quy", "E=x$D giữ khoảng trắng cuối: xoá src"),
    ("D=/tmp/w/\\ ; E=$D$D; rm -rf ${E}src", "xoá đệ quy", "E=$D$D giữ khoảng trắng: xoá src"),
    ("D='/tmp/w/'\\ ; E=$D'x'; rm -rf ${E}src", "xoá đệ quy", "E=$D'x' giữ khoảng trắng: xoá xsrc của dự án"),
    # Reviewer PR #108: bản đầu đổi lượt `E=$D` của esc2 (đã có ở main) tại chỗ nên mất nhãn main vẫn báo; bash xoá trong dự án.
    ("D='/tmp/a b/'; E=\"$D\"\\ ; rm -rf ${E}/tmp/q", "xoá đệ quy", "main báo, bản đầu PR #108 bỏ sót: xoá b/"),
    ("D=/tmp/w/\\ ; E=$D E=$D$1; rm -rf ${E}src", "xoá đệ quy", "main báo, bản đầu PR #108 bỏ sót: xoá src"),
    ("D=/tmp/w/\\ ; E=$D E=$D\\ ; rm -rf ${E}src", "xoá đệ quy", "main báo, bản đầu PR #108 bỏ sót: xoá src"),
    ("D='/tmp/w/ 'x; readonly E=$D E=/srv/ F=$D'\\ '; rm -rf ${E}dist/x", "xoá đệ quy",
     "main báo, bản đầu PR #108 bỏ sót: readonly E giữ giá trị của D, xoá xdist/x"),
    # Khoảng trắng giữa giá trị trong nháy truyền qua phép gán (reviewer PR #108; mọi bản bỏ sót): E giữ khoảng trắng, `$E`
    # không nháy tách thành hai đích; bash xoá b hay src của dự án.
    ("D='/tmp/a b'; E=$D; rm -rf $E", "xoá đệ quy", "khoảng trắng giữa giá trị trong nháy qua E=$D: xoá b"),
    ('D="/tmp/a b"; E=$D; rm -rf $E', "xoá đệ quy", "khoảng trắng giữa giá trị trong nháy kép qua E=$D: xoá b"),
    ("D='/tmp/a b'; export E=$D; rm -rf $E", "xoá đệ quy", "khoảng trắng giữa giá trị qua export E=$D: xoá b"),
    ("D='/tmp/w src'; E=$D; rm -rf $E", "xoá đệ quy", "khoảng trắng giữa giá trị qua E=$D: xoá src"),
    ("D='/tmp/a b'; E=x$D; rm -rf $E", "xoá đệ quy", "khoảng trắng giữa giá trị qua E=x$D: xoá b"),
    # Reviewer PR #108 lần hai: phép gán ghép đứng sau cùng thắng (E=x$D): bash xoá src của dự án.
    ("D='/tmp/w/ '; E=/tmp/q E=x$D; rm -rf ${E}src", "xoá đệ quy", "phép gán sau cùng E=x$D thắng: xoá src"),
    # Lỗ chung với main (reviewer PR #105): heredoc mở trong lệnh thay thế đóng cùng dòng có thân rỗng (bash và zsh đóng nó ở
    # backtick đóng; zsh cả ở `)` của `$(…)`), nên các dòng sau là lệnh.
    ("echo `cat <<'EOF'`\nrm -rf src\nEOF", "xoá đệ quy", "heredoc mở và đóng trong một backtick: bash, zsh xoá src"),
    ("echo `cat <<EOF`\nrm -rf src\nEOF", "xoá đệ quy", "heredoc mở và đóng trong một backtick: bash, zsh xoá src"),
    ("x=`cat <<-E`\nrm -rf src\nE", "xoá đệ quy", "heredoc mở và đóng trong một backtick: bash, zsh xoá src"),
    ("echo `cat <<'EOF'` ok\nrm -rf src\nEOF", "xoá đệ quy", "heredoc mở và đóng trong một backtick: bash, zsh xoá src"),
    ("y=`: <<E`; echo hi\nrm -rf src\nE", "xoá đệ quy", "heredoc mở và đóng trong một backtick: bash, zsh xoá src"),
    ("echo $(cat <<'EOF')\nrm -rf src\nEOF", "xoá đệ quy", "heredoc mở và đóng trong một $(…) một dòng: zsh xoá src"),
    # Reviewer PR #109 lần hai: backtick chữ (trong nháy, sau `\`) đứng trước không được làm lệch cổng của strict=4; `#` giữa
    # từ không phải comment.
    ("echo '`'; y=`cat <<'EOF'`\nrm -rf src\nEOF", "xoá đệ quy", "backtick trong nháy trước heredoc một dòng: bash xoá src"),
    ("echo \\`; y=`cat <<'EOF'`\nrm -rf src\nEOF", "xoá đệ quy", "backtick thoát trước heredoc một dòng: bash xoá src"),
    ("a='`' y=`: <<E`\nrm -rf src\nE", "xoá đệ quy", "backtick trong nháy trước heredoc một dòng: bash xoá src"),
    ("x=$(cat <<E a#b)\nrm -rf src\nE", "xoá đệ quy", "`#` giữa từ trong $(…) một dòng: zsh xoá src"),
    # Reviewer PR #109 lần ba: nháy lẻ trong thân một heredoc đứng trước (commit message "Don't…") không được tắt cổng strict=4.
    ("cat <<E\nit's\nE\ny=`cat <<'F'`\nrm -rf src\nF", "xoá đệ quy", "nháy lẻ trong thân heredoc trước: bash xoá src"),
    ("git commit -F - <<EOF\nDon't break it\nEOF\necho `cat <<'X'` ok\nrm -rf src\nX", "xoá đệ quy",
     "nháy lẻ trong thân heredoc trước: bash xoá src"),
    ("cat <<E\nit's\nE\nx=$(cat <<'F')\nrm -rf src\nF", "xoá đệ quy", "nháy lẻ trong thân heredoc trước: zsh xoá src"),
    ('cat <<E\nsay "hi\nE\ny=`cat <<\'F\'`\nrm -rf src\nF', "xoá đệ quy", "nháy kép lẻ trong thân heredoc trước: bash xoá src"),
    ("cat <<E\nit's\nE\necho '`'; y=`cat <<'F'`\nrm -rf src\nF", "xoá đệ quy", "nháy lẻ trước, backtick chữ: bash xoá src"),
]
for cmd, label, why in MISSED_28:
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check(label in got, f"MISSED_28 {why}: {cmd!r}: {got!r}")
# Reviewer PR #110: từ có nháy dính tiền tố (`/tmp/w/"x y"`) là MỘT đích với bash, zsh; TOKEN của benign_delete từng cắt nó ở
# khoảng trắng trong nháy nên `y"` thành đích tương đối (báo thừa, cả ở main: `NAME='my dir'; rm -rf /tmp/"$NAME"`).
for cmd in ('T="x y"; U=$T; rm -rf /tmp/w/"$U"', 'T="x src"; U=$T; rm -rf /tmp/w/"$U"', 'NAME="a b"; P=$NAME; rm -rf /tmp/q/"${P}"',
            'NAME="a b"; P=$NAME; rm -rf /tmp/q/"$P"x', "NAME=\"a b\"; P=$NAME; rm -rf /tmp/q/'x'\"$P\"",
            'T="x y"; U=$T; rm -rf ./dist/"$U"', 'T="x y"; U=$T; rm -rf node_modules/"$U"',
            "D='a b'; export E=$D; rm -rf /tmp/w/\"$E\"", "NAME='my dir'; rm -rf /tmp/\"$NAME\"",
            'rm -rf /tmp/w/"x y"', "rm -rf /tmp/w/'x src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" not in got, f"từ có nháy dính tiền tố là một đích trong tmp/build: {cmd!r}: {got!r}")
for cmd in ('rm -rf /tmp/w/"x" src', 'T="x y"; U=$T; rm -rf /tmp/w/"$U" src', 'rm -rf "/tmp/a"/../src'):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"đích thứ hai ngoài tmp vẫn phải báo: {cmd!r}: {got!r}")
# Reviewer PR #110 lần hai: `\'`, `\"` thoát không mở hay đóng nháy (bash, zsh); TOKEN không biết thoát thì ghép qua khoảng
# trắng thành một đích chứa /tmp/ (bỏ sót src mà main báo) hay cắt `'s` thành đích tương đối (báo thừa main không có).
for cmd in ("rm -rf /tmp/a\\' src /tmp/b\\'", "rm -rf -- /tmp/a\\' src /tmp/b\\'", 'rm -rf /tmp/a\\" src /tmp/b\\"',
            'rm -rf "/tmp/a\\"" src "/tmp/b"', "rm -rf /tmp/it\\'s src /tmp/'x'", "rm -rf /tmp/a\\' src \\'",
            'rm -rf /tmp/x/\\"a src b\\"', "rm -rf /tmp/x/\\'a b\\'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"nháy đã thoát không ghép từ: bash xoá đích trong dự án: {cmd!r}: {got!r}")
for cmd in ("rm -rf /tmp/it\\'s", "rm -rf /tmp/x/dir\\'s", 'rm -rf /tmp/a\\"b', "rm -rf dist/\\'x"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" not in got, f"nháy đã thoát là chữ của đích trong tmp/build: {cmd!r}: {got!r}")
# Reviewer PR #110 lần ba: PowerShell thoát bằng backtick, `\\` là chữ nên `"build\\"` là chuỗi đã đóng; luật thoát của bash
# ghép hai đích thành một từ chứa build/temp (main báo, bản đầu sửa thoát bỏ sót). PowerShell giữ cách tách từ của main.
for cmd in ('ri -r "build\\" , "src"', 'Remove-Item "dist\\" , "src" -Recurse',
            'Remove-Item -Recurse -Force "C:\\temp\\x\\", "C:\\proj\\src"',
            'Remove-Item -Recurse -Force -LiteralPath "C:\\Users\\me\\AppData\\Local\\Temp\\b\\", "C:\\Users\\me\\proj"',
            'Remove-Item -Recurse "C:\\temp\\x","C:\\src"'):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: \\ là chữ, nháy kép đóng ở \\\": xoá src: {cmd!r}: {got!r}")
# 2.8: dấu phẩy ngoài nháy ở chế độ đối số của PowerShell tạo mảng: `Remove-Item -Recurse C:\temp\x,C:\src` xoá cả C:\src.
# Đọc cả từ như một đường thì thấy C:\temp nên coi là vô hại (lọt ở main).
for cmd in ("Remove-Item -Recurse C:\\temp\\x,C:\\src", "Remove-Item -Recurse -Force C:\\temp\\x,src",
            "Remove-Item -Recurse -Path C:\\temp\\x,C:\\src", "Remove-Item C:\\temp\\x,C:\\src -Recurse"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: dấu phẩy ngoài nháy tạo mảng, xoá cả phần tử ngoài temp: {cmd!r}: {got!r}")
# Dấu phẩy trong nháy là chữ của đường (PowerShell); với rm của bash (kể cả qua wsl, thân bash -c) dấu phẩy luôn là chữ.
for cmd, tool in (("Remove-Item -Recurse 'C:\\temp\\x,C:\\src'", "PowerShell"),
                  ('Remove-Item -Recurse "C:\\temp\\x,C:\\src"', "PowerShell"),
                  ("Remove-Item -Recurse C:\\temp\\a,C:\\temp\\b", "PowerShell"), ("rm -rf /tmp/x,/src", "Bash"),
                  ("bash -c 'rm -rf /tmp/x,/src'", "PowerShell"), ("wsl rm -rf /tmp/x,/src", "PowerShell")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
    check("xoá đệ quy" not in got, f"dấu phẩy là chữ của đường, hay mọi phần tử trong temp: {cmd!r} ({tool}): {got!r}")
# Reviewer PR #127: here-string đưa vào bash, sh, wsl qua ống là văn bản bash, phẩy là chữ (bash chỉ xoá /tmp/a,/b). Main
# không báo; tách phẩy thì báo thừa. Here-string đưa vào pwsh vẫn là PowerShell: phẩy tạo mảng.
for cmd in ("@'\nrm -rf /tmp/a,/b\n'@ | bash", "@\"\nrm -rf build/x,y\n\"@ | sh -s", "@'\nrm -rf /tmp/a,/b\n'@ | bash.exe",
            "@'\nrm -rf /tmp/a,/b\n'@ | & 'C:\\Program Files\\Git\\bin\\bash.exe'", "@'\r\nrm -rf /tmp/a,/b\r\n'@ | zsh"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"here-string qua ống vào shell: phẩy là chữ của bash: {cmd!r}: {got!r}")
for cmd in ("@'\nRemove-Item -Recurse C:\\temp\\x,C:\\src\n'@ | pwsh -c -",
            "@'\nrm -rf /tmp/a,/b\n'@ | bash; Remove-Item -Recurse C:\\temp\\x,C:\\src",
            # `--%` dừng ở xuống dòng, `|`; trong nháy không phải stop-parsing; phẩy trước `--%` vẫn tạo mảng.
            "cmd /c echo --% x\nRemove-Item -Recurse /tmp/x,/src", "Remove-Item -Recurse C:\\temp\\x,C:\\src; cmd /c echo --% x",
            "cmd /c echo --% x | Out-Null; Remove-Item -Recurse C:\\temp\\x,C:\\src",
            "cmd /c echo '--%' ; Remove-Item -Recurse /tmp/x,/src",
            # Reviewer PR #127 vòng năm: `&&` ngoài nháy kép kết thúc phần nguyên văn: pwsh 7 chạy ri sau đó.
            "cmd /c echo --% && ri -r C:\\temp\\x,C:\\src", "cmd /c echo --% x\r\nRemove-Item -Recurse /tmp/x,/src"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell ngoài thân bash: phẩy tạo mảng, xoá C:\\src: {cmd!r}: {got!r}")
# Reviewer PR #127 vòng hai: ống tới shell có nhiều dạng (`|` rồi xuống dòng, backtick nối dòng, ngoặc, lệnh giữa ống, biến);
# từ có `{` (bash bung brace, PowerShell có thể đọc scriptblock) cũng giữ như main. Main không báo; tách phẩy thì báo thừa.
for cmd in ("@'\nrm -rf /tmp/a,/b\n'@ |\nbash", "@'\nrm -rf /tmp/a,/b\n'@ |\r\n  bash", "@'\nrm -rf /tmp/a,/b\n'@ `\n| bash",
            "(@'\nrm -rf /tmp/a,/b\n'@) | bash", "@'\nrm -rf /tmp/a,/b\n'@ | Out-String | bash",
            "@'\nrm -rf /tmp/a,/b\n'@ | ForEach-Object { $_ } | wsl", "$s = @'\nrm -rf /tmp/a,/b\n'@; $s | bash",
            "ri -r /tmp/{a,b}", "Remove-Item -Recurse /tmp/x/{a,b}",
            # Reviewer PR #127 vòng ba: tên shell có đuôi (main nhận thân như bash ở `bash-static`, `zsh-5.9`), và `--%`
            # (PowerShell chuyển nguyên văn phần sau cho lệnh native: rm nhận một đường chữ `/tmp/a,/b`).
            "@'\nrm -rf /tmp/a,/src\n'@ | bash-static", "@'\nrm -rf /tmp/a,/src\n'@ | zsh-5.9",
            "rm.exe -rf --% /tmp/a,/b", "del --% /tmp/a,src -Force",
            # Reviewer PR #127 vòng bốn, năm: `--%` chuyển nguyên văn tới hết dòng, hay `|`, `&&` ngoài nháy kép, kể cả qua `;`
            # (tokenizer GetVerbatimCommandArgument); `;` ngay sau `--%` vẫn kết thúc token `--%`.
            "cmd /c echo --% ; Remove-Item -Recurse /tmp/x,/src", "rm.exe --% x ; Remove-Item -LiteralPath /tmp/sh,target",
            'cmd /c echo --% "&&" ; ri -r C:\\temp\\x,C:\\src', 'cmd /c echo --% "|" ; ri -r C:\\temp\\x,C:\\src',
            "cmd /c echo --%; ri -r /tmp/x,/src",
            # Reviewer PR #127 vòng sáu: nháy cong cũng là nháy kép (IsDoubleQuote); `--%` dính ký tự ForceStartNewToken
            # trong cùng từ (`--%,ri`); `--%` đầu câu lệnh sau `|`, `;`, `(` là lỗi cú pháp: cả lệnh không chạy.
            "cmd /c echo --% \u201c&&\u201d ; ri -r C:\\temp\\x,C:\\src", "cmd /c echo --% \u201ca|b\u201d ; ri -r C:\\temp\\x,C:\\src",
            "x --%,ri -r /tmp/a,/b", "x --%)ri -r C:\\temp\\x,C:\\src", "rm.exe --%&rm -rf /tmp/a,/b",
            "x |--% ; ri -r /tmp/x,/src", "x ;--% ; ri -r /tmp/x,/src", "(--% ; ri -r /tmp/x,/src)"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"phẩy là chữ của bash hay trong brace: giữ như main: {cmd!r}: {got!r}")
# 2.8: `''` trong nháy đơn PowerShell là một nháy chữ: `Remove-Item -Recurse 'build''dist'` xoá build'dist của dự án. PS_TOKEN
# tách thành `'build'`, `'dist'` (hai tên lành) nên coi là vô hại (lọt ở main).
for cmd in ("Remove-Item -Recurse 'build''dist'", "ri -r 'build''dist' -Force", "Remove-Item -Recurse 'dist''build'",
            "Remove-Item -Recurse 'node_modules''.cache'",
            # Here-string vào bash: bash ghép `'build''dist'` thành builddist của dự án (reviewer PR #129: lọt ở main).
            "@'\nrm -rf 'build''dist'\n'@ | bash", "x --% a\nRemove-Item -Recurse 'build''dist'",
            # Reviewer PR #129 vòng hai: `"` trong một chuỗi nháy đơn đứng trước không mở nháy kép nuốt `'build''dist'`.
            "Remove-Item -Recurse 'C:\\temp\\x\"y' 'build''dist' \"C:\\temp\\z\""):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: '' trong nháy đơn là nháy chữ, đích ngoài tên lành: {cmd!r}: {got!r}")
for cmd, tool in (("Remove-Item -Recurse 'dist'", "PowerShell"), ("Remove-Item -Recurse 'C:\\temp\\a b'", "PowerShell"),
                  ("Write-Host 'it''s ok'; Remove-Item -Recurse build", "PowerShell"), ("rm -rf /tmp/'a''b'", "Bash"),
                  # Reviewer PR #129: trong nháy kép `'` là chữ (đích nằm trong temp); phần sau `--%` chuyển nguyên văn.
                  ("Remove-Item -Recurse \"C:\\temp\\a 'b''c'\"", "PowerShell"),
                  ("x --% ; Remove-Item -Recurse 'build''dist'", "PowerShell"), ("x |--% ; ri -r 'build''dist'", "PowerShell")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
    check("xoá đệ quy" not in got, f"nháy đơn không có '' hay chuỗi ngoài lệnh xoá: {cmd!r} ({tool}): {got!r}")
# 2.8: shell khác bash/sh/zsh/dash gọi bằng -c (ksh, mksh, fish, ash, tcsh, csh…): thân là lệnh shell, `rm -rf src` xoá
# src của dự án; mọi bản trả [] vì các regex gỡ thân chỉ biết bốn tên.
for cmd, tool in (("fish -c 'rm -rf src'", "Bash"), ("ksh -c 'rm -rf src'", "Bash"), ("/usr/bin/mksh -c 'rm -rf src'", "Bash"),
                  ("tcsh -c 'rm -rf src'", "Bash"), ("busybox ash -c 'rm -rf src'", "Bash"), ("ksh -c 'rm -rf src'", "PowerShell"),
                  # Vị trí lệnh sau toán tử, gán biến, env/sudo, từ khoá.
                  ("true && ksh -c 'rm -rf src'", "Bash"), ("D=x env ksh -c 'rm -rf src'", "Bash"),
                  ("if true; then sudo fish -c 'rm -rf src'; fi", "Bash"), ("x=$(ksh -c 'rm -rf src')", "Bash")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
    check("xoá đệ quy" in got, f"shell khác gọi bằng -c: thân xoá src: {cmd!r} ({tool}): {got!r}")
for cmd, tool in (("fish -c 'rm -rf /tmp/x'", "Bash"), ("ksh -c 'ls src'", "Bash"), ("echo fish; rm -rf build", "Bash"),
                  ("dash -c 'rm -rf /tmp/x'", "Bash"),
                  # Reviewer PR #130: chữ trùng tên shell không ở vị trí lệnh (tiêu đề, đối số, tên file) không phải shell:
                  # viết lại thành bash thì heredoc, here-string, chuỗi bị đọc thành thân. Bash thật không xoá gì.
                  ("gh pr create --title \"Add fish support\" --body \"$(cat <<'EOF'\n## Summary\n- cleanup: rm -rf src/old\nEOF\n)\"", "Bash"),
                  ("gh pr create --title 'feat: fish completions' --body-file - <<'EOF'\nrm -rf src\nEOF", "Bash"),
                  ("git commit -m 'fix fish -c quoting' -m 'was: rm -rf src'", "Bash"),
                  ("grep -c fish <<'EOF'\nrm -rf src\nEOF", "Bash"), ("cat > ash <<EOF\nrm -rf src\nEOF", "Bash"),
                  ("python3 gen.py --shell fish <<'EOF'\nrm -rf src\nEOF", "Bash"), ("wc -l ash <<< 'rm -rf src'", "Bash")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
    check("xoá đệ quy" not in got, f"thân shell khác vô hại hay chữ không phải shell: {cmd!r} ({tool}): {got!r}")
# Reviewer PR #130 vòng hai: giá trị phép gán chứa `(` hay `{` (cũng là chỗ mở vị trí lệnh) làm mỗi `(` mở một lần khớp quét
# tới cuối từ: bậc hai (`x=(`×8000: 1,85 giây).
linear("other_sh trên phép gán chứa (", a.other_sh, lambda k: "echo " + "x=(" * 3000 * k)
linear("other_sh trên phép gán chứa {", a.other_sh, lambda k: "echo " + "x={" * 3000 * k)
# 2.8: launcher distro WSL (`ubuntu run '…'`, `ubuntu2204.exe run …`, `debian -c …`) chạy dòng lệnh sau bằng shell Linux: thân
# trong nháy xoá src của dự án; mọi bản trả [] (`ubuntu.exe run rm -rf src` không nháy thì đã báo).
for cmd, tool in (("ubuntu run 'rm -rf src'", "PowerShell"), ("ubuntu2204.exe run 'rm -rf src'", "PowerShell"),
                  ("debian run \"rm -rf src\"", "PowerShell"), ("kali -c 'rm -rf src'", "PowerShell"),
                  ("cd C:\\x; & ubuntu run 'rm -rf src'", "PowerShell"), ("ubuntu.exe run 'rm -rf src'", "Bash")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
    check("xoá đệ quy" in got, f"launcher distro WSL chạy thân: xoá src: {cmd!r} ({tool}): {got!r}")
for cmd, tool in (("ubuntu run 'rm -rf /tmp/x'", "PowerShell"), ("ubuntu run 'ls src'", "PowerShell"),
                  ("Write-Host \"use ubuntu run 'rm -rf src' to reset\"", "PowerShell"),
                  ("git commit -m 'docs: ubuntu run rm -rf src example'", "Bash"),
                  # Reviewer PR #131: `&&` không phải `&` gọi lệnh (viết thành `&` thì chạy nền, cd không áp vào thân).
                  ("cd /tmp/w && ubuntu run 'rm -rf src'", "Bash"), ("ubuntu run 'rm -rf /tmp/x' && ubuntu run 'ls'", "Bash")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
    check("xoá đệ quy" not in got, f"launcher distro thân vô hại hay chữ không ở vị trí lệnh: {cmd!r} ({tool}): {got!r}")
# Launcher cùng shell khác: thân của launcher chỉ xoá trong /tmp thì không báo (trước 25/12 báo thừa), xoá src thì báo.
for cmd, tool in (("ubuntu run 'rm -rf /tmp/x'; ksh -c ls", "Bash"), ("ksh -c ls | ubuntu run 'rm -rf /tmp/x'", "PowerShell")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
    check("xoá đệ quy" not in got, f"launcher distro cùng shell khác, vô hại: {cmd!r} ({tool}): {got!r}")
    cmd = cmd.replace("/tmp/x", "src")
    check("xoá đệ quy" in a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool), f"launcher distro cùng shell khác: xoá src: {cmd!r} ({tool})")
# 2.8: shell khác hay launcher distro gọi qua đường trong nháy (`& 'C:\tools\ksh.exe' -c …`, `& 'C:\…\ubuntu.exe' run …`) và
# đường kiểu Windows không nháy (`C:\tools\ksh.exe -c …`), `\ksh` của bash (bỏ qua alias, vẫn chạy ksh): thân xoá src; mọi bản trả [].
for cmd, tool in (("& 'C:\\tools\\ksh.exe' -c 'rm -rf src'", "PowerShell"), ('& "C:\\tools\\mksh.exe" -c "rm -rf src"', "PowerShell"),
                  ("&'C:\\tools\\ksh.exe' -c 'rm -rf src'", "PowerShell"), ("& 'C:\\tools\\ksh.exe' '-c' 'rm -rf src'", "PowerShell"),
                  ("& 'C:\\Users\\me\\AppData\\Local\\Microsoft\\WindowsApps\\ubuntu.exe' run 'rm -rf src'", "PowerShell"),
                  ("cd C:\\x; & 'C:\\x\\debian.exe' -c 'rm -rf src'", "PowerShell"), ("C:\\tools\\ksh.exe -c 'rm -rf src'", "PowerShell"),
                  ("& C:\\tools\\ksh.exe -c 'rm -rf src'", "PowerShell"), ("\\ksh -c 'rm -rf src'", "Bash")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
    check("xoá đệ quy" in got, f"shell khác theo đường trong nháy hay đường Windows: xoá src: {cmd!r} ({tool}): {got!r}")
for cmd, tool in (("& 'C:\\tools\\ksh.exe' -c 'rm -rf /tmp/x'", "PowerShell"), ("& 'C:\\tools\\ksh.exe' -c 'ls src'", "PowerShell"),
                  ("Write-Host \"& 'C:\\tools\\ksh.exe' -c 'rm -rf src'\"", "PowerShell"), ("Get-Content 'C:\\tools\\ksh.exe'", "PowerShell"),
                  ("C:\\tools\\ksh.exe -c 'rm -rf /tmp/x'", "PowerShell"), ("type C:\\tools\\ksh -c 'rm -rf src'", "PowerShell"),
                  ("& 'C:\\tools\\ksh.exe' -c 'rm -rf /tmp/x'; & 'C:\\tools\\ubuntu.exe' run 'ls'", "PowerShell")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
    check("xoá đệ quy" not in got, f"shell khác theo đường: thân vô hại hay chữ không ở vị trí lệnh: {cmd!r} ({tool}): {got!r}")
linear("other_sh trên đường Windows dài", lambda c: a.other_sh(c),
       lambda k: ";" + "a\\" * 20000 * k)
linear("other_sh trên nhiều đoạn", lambda c: a.other_sh(c),
       lambda k: "; C:\\x\\y" * 8000 * k)
# 2.8: lệnh sau `-exec`, `-execdir`, `-ok`, `-okdir` của find chạy như ở vị trí lệnh (`find . -exec ksh -c 'rm -rf src' \;`,
# `find . -exec 'rm' -rf src \;`); mọi bản trả [] với shell khác hay tên có nháy (main báo `-exec bash -c …`, `-exec rm …`).
for cmd in ("find . -exec ksh -c 'rm -rf src' \\;", "find . -maxdepth 0 -exec 'rm' -rf src \\;", "find . -execdir ksh -c 'rm -rf src' {} +",
            "find . -ok ksh -c 'rm -rf src' \\;", "find . -name x -okdir 'rm' -rf src \\;", "cd x && find . -exec ksh -c 'rm -rf src' \\;",
            "sudo find . -exec ksh -c 'rm -rf src' \\;", "find . -exec ls {} \\; -exec ksh -c 'rm -rf src' \\;",
            "/usr/bin/find . -exec fish -c 'rm -rf src' \\;",
            # Reviewer lần bốn: một match dài chồng lên đoạn trước (`{ sudo -u '…' find` với nháy kéo tới cuối lệnh) không được
            # che find sau `;` nằm bên trong nó.
            "find . -name \"{ sudo -u 'x\" ; find . -exec ksh -c \"rm -rf src\" \\; ; echo ' find y'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"find -exec trước shell khác hay tên có nháy: xoá src: {cmd!r}: {got!r}")
for cmd in ("find . -exec ksh -c 'ls src' \\;", "find . -exec grep ksh {} +", "echo find . -exec 'rm' -rf src",
            "git commit -m \"find . -exec ksh -c 'rm -rf src'\"", "grep -r -- '-exec ksh' . <<< 'rm -rf src'", "find . -exec 'rm' -rf /tmp/x \\;",
            "locate x -exec ksh -c 'rm -rf src'",
            # Reviewer: vị từ của find sau dấu kết thúc (`\; -print`, `-printf`, `-o … -prune`) không phải đối số của lệnh -exec.
            "find . -name '*.bak' -exec rm {} \\; -print", "find . -exec rm -f {} \\; -printf '%p\\n'",
            "find . -exec rm -v {} \\; -o -type d -prune", "find . -exec 'rm' -rf /tmp/x/{} \\; -print",
            # Reviewer lần hai: `{} +` cũng kết thúc -exec, vị từ sau nó là của find.
            "find . -name '*.pyc' -exec 'rm' -f {} + -o -name __pycache__ -prune", "find . -exec ksh -c 'rm \"$@\"' _ {} + -print"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"find -exec: thân vô hại hay không phải find: {cmd!r}: {got!r}")
# 2.8: su/runuser/sg/script -c, watch, sg GROUP 'CMD' sau `find -exec` chạy như ở vị trí lệnh; mọi bản trả [] (find_exec đọc với
# ext=False nên su_c, watch_c không chạy trên bản viết lại).
for cmd in ("find . -name x -exec su -c 'rm -rf src' \\;", "find . -exec su root -c 'rm -rf src' \\;",
            "find . -exec sudo su -c 'rm -rf src' \\;", "find . -exec watch 'rm -rf src' \\;", "find . -exec sg wheel 'rm -rf src' {} +",
            "find . -execdir runuser -u x -- ksh -c 'rm -rf src' \\;"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"find -exec su/watch/sg: xoá src: {cmd!r}: {got!r}")
for cmd in ("find . -exec su -c 'ls src' \\;", "echo find . -exec su -c 'rm -rf src' \\;", "find . -name \"su -c 'rm -rf src'\"",
            "find . -exec watch 'ls src' \\;"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"find -exec su/watch: thân vô hại hay không phải find: {cmd!r}: {got!r}")
# 2.8: từ có nháy giữa su và -c chứa `;|&({` (`su "$(id -un)" -c …`, `su 'a;b' -c …`): _SU_WORD loại các ký tự đó trong nháy để
# các lần thử không chồng nhau, nên mọi bản trả [].
for cmd in ("su \"$(id -un)\" -c 'rm -rf src'", "su 'a;b' -c 'rm -rf src'", "sudo su \"$(whoami)\" -c 'rm -rf src'",
            "su - \"${U:-root}\" -c 'rm -rf src'", "runuser \"$(id -un)\" -c 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"su với từ nháy chứa ;|&({{: xoá src: {cmd!r}: {got!r}")
for cmd in ("su \"$(id -un)\" -c 'ls src'", "echo su \"$(id -un)\" -c 'rm -rf src'", "grep 'su \"a;b\" -c' f"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"su với từ nháy chứa ;|&({{: thân vô hại hay không phải lệnh: {cmd!r}: {got!r}")
# 2.8: `--` kết thúc cờ của watch rồi tới chuỗi lệnh (`watch -- 'rm -rf src'`, `watch -n 1 -- '…'`): WATCH_C chỉ nhận cờ có chữ sau
# `--`, mọi bản trả [].
for cmd in ("watch -- 'rm -rf src'", "watch -n 1 -- 'rm -rf src'", "sudo -u root watch -- 'rm -rf src'",
            "find . -exec watch -- 'rm -rf src' \\;"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"watch --: xoá src: {cmd!r}: {got!r}")
for cmd in ("watch -- 'ls src'", "watch -x -- 'rm -rf src'", "watch -- -x 'rm -rf src'", "echo watch -- 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"watch --: thân vô hại, -x hay không phải lệnh: {cmd!r}: {got!r}")
# 2.8: su/runuser/sg -c, watch, `sg GROUP 'CMD'` sau tiền tố có giá trị (`sudo -u root`, `doas -u`, `nice -n 5`, `timeout 5`) hay
# coproc: SU_C, WATCH_C, SG_CMD chỉ dùng tiền tố của main (cờ không giá trị), mọi bản trả [] (cả sau `find -exec`).
for cmd in ("sudo -u root su -c 'rm -rf src'", "doas -u root su -c 'rm -rf src'", "nice -n 5 su -c 'rm -rf src'",
            "timeout 5 su -c 'rm -rf src'", "coproc su -c 'rm -rf src'", "time coproc su -c 'rm -rf src'",
            "sudo -u root runuser -u x -c 'rm -rf src'",
            "sudo -u root sg wheel -c 'rm -rf src'", "sudo -u root watch 'rm -rf src'", "sudo -u root sg wheel 'rm -rf src'",
            "find . -exec sudo -u root su -c 'rm -rf src' \\;", "find . -exec nice -n 5 watch 'rm -rf src' \\;"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"su/watch sau tiền tố có giá trị: xoá src: {cmd!r}: {got!r}")
for cmd in ("sudo -u root su -c 'ls src'", "X=1 coproc su -c 'rm -rf src'", "sudo -p 'su -c rm -rf src' ls",
            "echo sudo -u root su -c 'rm -rf src'", "sudo -u root watch 'ls src'", "echo x | time coproc su -c 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"su/watch sau tiền tố có giá trị: thân vô hại hay không phải lệnh: {cmd!r}: {got!r}")
# 2.8: lệnh đầu nhánh của case (sau `PATTERN)`) ở vị trí lệnh, mà OTHER_SH, su_c, watch_c, quoted_cmd, tiền tố mở rộng chỉ nhận vị trí
# sau `;|&\n({`; mọi bản trả [] (`bash -c` thì main đọc ở mọi chỗ).
for cmd in ("case x in x) ksh -c 'rm -rf src';; esac", "case x in (x) ksh -c 'rm -rf src';; esac",
            "case x in a|x) ksh -c 'rm -rf src';; esac", "case x in a) ls;; x) ksh -c 'rm -rf src';; esac",
            "case x in a) ls;& x) ksh -c 'rm -rf src';; esac", "case x in a) ls;;& x) ksh -c 'rm -rf src';; esac",
            "case x in x) su -c 'rm -rf src';; esac", "case x in x) 'rm' -rf src;; esac",
            "case x in x) sudo -u r ksh -c 'rm -rf src';; esac", "case x in x) watch 'rm -rf src';; esac",
            "case $1 in *) ksh -c 'rm -rf src';; esac", "case x in 'a b'|\"c\") ksh -c 'rm -rf src';; esac",
            "case x in\nx) ksh -c 'rm -rf src';;\nesac", "if true; then case x in x) ksh -c 'rm -rf src';; esac; fi"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"case PATTERN) CMD: xoá src: {cmd!r}: {got!r}")
for cmd in ("case x in x) ksh -c 'ls src';; esac", "case x in x) echo ksh -c 'rm -rf src';; esac",
            "git commit -m \"in x) ksh -c 'rm -rf src'\"", "echo case x in x) ksh -c 'rm -rf src'",
            "case x in x) grep su -c 'rm -rf src' f;; esac"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"case PATTERN) CMD: thân vô hại hay không phải nhánh case: {cmd!r}: {got!r}")
# 2.8: dòng comment giữa `in`/`;;` và nhánh sau (`;; # c⏎x) …`, `in # c⏎x) …`, `;;#c⏎x)`; kiểm bằng bash thật) vẫn để nhánh đó
# chạy; CASE_ARM dừng ở `#` nên mọi bản trả [].
for cmd in ("case x in a) ls;; # c\nx) ksh -c 'rm -rf src';; esac", "case x in # c\nx) ksh -c 'rm -rf src';; esac",
            "case x in\n  # c1\n  # c2\n  x) ksh -c 'rm -rf src';;\nesac", "case x in a) ls;;#c\nx) ksh -c 'rm -rf src';; esac"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"case sau comment: xoá src: {cmd!r}: {got!r}")
# (Comment chứa lệnh như `;; # x) ksh -c '…'` thì main đã báo nhầm từ trước: audit không bỏ comment.)
for cmd in ("case x in a) ls;; # c\nx) ksh -c 'ls src';; esac", "echo a;; # c\nx) ksh -c 'rm -rf src'",
            "case x in a) ls;; # c\nesac"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"case sau comment: thân vô hại hay không có case: {cmd!r}: {got!r}")
# `esac` sau `;;` (hay ngay sau `in`) là từ khoá, không phải pattern: `$(case …;; esac)` không được mất `esac)` (reviewer: báo nhầm
# biến của phép gán sau đó khi case không đóng).
# `)` khớp nhầm ngoài nhánh case (`((…;;i++))`, `(in out)`, `$(grep -c in log)`, backtick) cũng không được mất (reviewer lần hai).
for cmd in ('x=$(case $a in b) echo y;; esac); D=/tmp/w; rm -rf "$D/src"', '(case $a in b) echo y;; esac); D=/tmp/w; rm -rf "$D/src"',
            'for ((i=0;;i++)); do case $i in 3) break;; esac; done; D=/tmp/w; rm -rf "$D/src"',
            'case $1 in a) ;; esac; y=$(echo `case $a in b) echo y;; esac`); D=/tmp/w; rm -rf "$D/src"',
            'case $1 in a) ;; esac; dirs=(in out); D=/tmp/w; rm -rf "$D/src"',
            'case $1 in a) ;; esac; n=$(grep -c in log); D=/tmp/w; rm -rf "$D/src"'):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"case_arm: esac không phải pattern: {cmd!r}: {got!r}")
for cmd in ("x=$(case a in b) echo y;; esac)", "(case a in b) echo y;; esac )", "case a in b) ls;;\nesac\n)"):
    got = a.case_arm(cmd)
    check(got is None or "esac" in got and got.count(")") == cmd.count(")"),
          f"case_arm: giữ `esac` và mọi `)`: {cmd!r} → {got!r}")
for what, mk in (("nhiều su \"a;\"", lambda k: 'su "a;" ' * 3000 * k), ("nhiều ;su \"", lambda k: ';su "' * 5000 * k),
                 ("nhiều (su x \"", lambda k: 'su "' + '(su x "' * 3000 * k), ("nhiều su 'x;' tám từ", lambda k: "su 'x;' 'x;' 'x;' 'x;' 'x;' 'x;' 'x;' 'x;' 'x;';" * 800 * k)):
    linear(f"su_c trên {what}", lambda c: a.su_c(c), mk)
for what, mk in (("nhiều sudo -u root", lambda k: "sudo -u root " * 3000 * k + "su"), ("nhiều su", lambda k: "su " * 20000 * k),
                 ("nhiều sudo -u 'x'", lambda k: "sudo -u 'x' " * 3000 * k + "su -c"),
                 ("nhiều (sudo -u r su", lambda k: "(sudo -u r su x " * 3000 * k),
                 ("nhiều ;timeout 5 sg g", lambda k: ";timeout 5 sg g " * 3000 * k), ("nhiều coproc watch", lambda k: "coproc watch " * 5000 * k),
                 ("nhiều watch --", lambda k: "watch -- " * 5000 * k), ("watch rồi nhiều --", lambda k: "watch " + "-- " * 20000 * k)):
    linear(f"su_c rồi watch_c trên {what}", lambda c: a.watch_c(a.su_c(c)), mk)
for what, mk in (("nhánh a|a|…", lambda k: "case x in " + "a|" * 20000 * k), ("chuỗi in", lambda k: "case x " + "in " * 20000 * k),
                 ("chuỗi inx|", lambda k: "case x " + "inx|" * 20000 * k), ("chuỗi ;;x|", lambda k: "case x in " + ";;x|" * 20000 * k),
                 ("khoảng trắng sau in", lambda k: ("case x in" + " " * 2000 + "\n") * 10 * k),
                 ("khoảng trắng sau ;;", lambda k: ("case x in a) ;;" + " " * 2000 + "\n") * 10 * k),
                 ("khoảng trắng sau (", lambda k: "case x in (" + " " * 20000 * k), ("nháy lẻ", lambda k: "case x in " + "'a" * 20000 * k),
                 ("nhiều nhánh", lambda k: "case x in " + "a) ls;; " * 20000 * k + "esac"),
                 ("nhiều ;; # không xuống dòng", lambda k: "case x in " + ";; #" * 10000 * k),
                 ("nhiều in # không xuống dòng", lambda k: "case x in " + "in #" * 10000 * k),
                 ("nhiều dòng comment", lambda k: "case x in" + " #c\n" * 20000 * k + "x) ls;; esac")):
    linear(f"case_arm trên {what}", lambda c: a.case_arm(c), mk)
for what, mk in (("nhiều find nối \\;", lambda k: "find \\; " * 20000 * k + " -exec x"), ("nhiều -exec", lambda k: "find ." + " -exec x" * 20000 * k),
                 ("find rồi đoạn dài", lambda k: "find " + "a " * 40000 * k + "-exec ksh")):
    linear(f"find_exec trên {what}", lambda c: a.find_exec(c), mk)
# 2.8: một chuỗi nháy chứa thứ trông như vị trí lệnh và tiền tố có giá trị nháy (`echo "(sudo -u 'x" ; …`) không được nuốt `;` thật:
# giá trị nháy của tiền tố mở rộng kéo tới nháy cùng loại kế tiếp, qua `;`, và che lệnh sau nó (reviewer PR #144). Mọi bản trả [].
for cmd in ("echo \"(sudo -u 'x\" ; find . -exec ksh -c \"rm -rf src\" \\; ; echo ' find y'",
            "echo \"(sudo -u 'x\" ; sudo -u root ksh -c \"rm -rf src\" ; echo ' ksh y'",
            "echo \"{ env -u 'x\" && sudo -u root \"rm\" -rf src ; echo ' rm y'",
            "echo \"(sudo -u 'x\" ; $'rm' -rf src ; echo ' x y'",
            "echo \"(timeout -s 'x\" ; timeout -s KILL 5 ksh -c \"rm -rf src\" ; echo ' 5 ksh y'",
            "echo \"(sudo -u 'x\" & sudo -u root ksh -c \"rm -rf src\" & echo ' ksh y'",
            # Reviewer: `$(` và `<(` cũng mở vị trí lệnh.
            "echo \"(sudo -u 'x\" $(sudo -u root ksh -c \"rm -rf src\") ' ksh y'",
            "cat \"(sudo -u 'x\" <(sudo -u root ksh -c \"rm -rf src\") ' ksh y'",
            "echo \"(sudo -u 'x\" $(sudo -u root 'rm' -rf src) ' rm y'",
            "echo \"(sudo -u 'x\" ; sudo -u root find . -exec 'rm' -rf src \\; ; echo ' find y'",
            # Reviewer vòng hai: giá trị nháy của lệnh thật chứa `(` (`-p "(pw)"`) không được làm mất lệnh mà bản chỉ cấm `;|&` bắt.
            "echo \"(sudo -u 'x\" ; sudo -p \"(pw)\" ksh -c \"rm -rf src\" ; echo ' ksh y'",
            # Đầu lệnh giả mở bằng `$(`/`<(` cùng lúc giá trị nháy của lệnh thật chứa `(`: lượt cấm `;|&(` từ chối `"(pw)"`, lượt cấm
            # `;|&` để giá trị giả nuốt `$(`; cần lượt cấm `;|&` và cặp `$(`, `<(` nhưng cho `(` đứng riêng (reviewer vòng ba PR #145).
            "echo \"(sudo -u 'x\" $(sudo -p \"(pw)\" ksh -c \"rm -rf src\") ' ksh y'",
            "cat \"(sudo -u 'x\" <(sudo -p \"(pw)\" ksh -c \"rm -rf src\") ' ksh y'",
            # Reviewer: `>(` cũng mở vị trí lệnh.
            "echo \"(sudo -u 'x\" >(sudo -p \"(pw)\" ksh -c \"rm -rf src\") ' ksh y'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"giá trị nháy của tiền tố không nuốt `;` thật: xoá src: {cmd!r}: {got!r}")
for cmd in ("echo \"(sudo -u 'x\" ; ksh -c \"ls src\" ; echo ' ksh y'", "sudo -u 'a;b' ksh -c 'ls src'",
            "git commit -m \"(sudo -u 'x; rm -rf src' ksh\"", "echo \"(sudo -u 'x\" $(sudo -u root ksh -c \"ls src\") ' ksh y'",
            "sudo -p '(pw)' ksh -c 'ls src'", "echo \"(sudo -u 'x\" $(sudo -p \"(pw)\" ksh -c \"ls src\") ' ksh y'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"giá trị nháy của tiền tố: thân vô hại: {cmd!r}: {got!r}")
# 2.8: như trên với ống vào shell qua tiền tố (pipe_sh_path, `_PREFIX_PIPE`): `|` giả trong chuỗi nháy cùng giá trị nháy của
# tiền tố không được nuốt ống thật (`echo "| sudo -u 'x" ; printf … | sudo -u root bash ; echo ' bash y'`); mọi bản trả [].
for cmd in ("echo \"| sudo -u 'x\" ; printf \"rm -rf src\" | sudo -u root bash ; echo ' bash y'",
            "echo \"| sudo -u 'x\" ; printf \"rm -rf src\" | sudo -u root ksh; echo ' ksh y'",
            "echo \"| sudo -u 'x\" && printf \"rm -rf src\" | env -u HOME bash ; echo ' bash y'",
            "echo \"| sudo -u 'x\" ; printf \"rm -rf src\" | sudo -p \"(pw)\" bash ; echo ' bash y'",
            "echo \"| sudo -u 'x\" $(printf \"rm -rf src\" | sudo -p \"(pw)\" bash) ' bash y'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"giá trị nháy của tiền tố trước shell sau ống không nuốt `;` thật: xoá src: {cmd!r}: {got!r}")
for cmd in ("echo \"| sudo -u 'x\" ; printf \"ls src\" | sudo -u root bash ; echo ' bash y'",
            "echo \"| sudo -u 'x\" ; printf \"rm -rf /tmp/x\" | sudo -u root bash ; echo ' bash y'",
            "printf \"ls src\" | sudo -u 'a;b' bash"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"giá trị nháy của tiền tố trước shell sau ống: thân vô hại: {cmd!r}: {got!r}")
# 2.8: lệnh thay thế bằng backtick (`` echo `ksh -c "rm -rf src"` ``) là vị trí lệnh như `$(…)`; các bước đọc shell khác, tiền
# tố mở rộng, find -exec, tên có nháy và ống qua tiền tố chỉ nhận `$(`. Mọi bản trả [] (main chỉ báo `rm` trần trong backtick).
for cmd in ("echo `sudo -u root ksh -c \"rm -rf src\"`", "echo `ksh -c \"rm -rf src\"`", "x=`sudo -p \"(pw)\" ksh -c \"rm -rf src\"`",
            "echo \"(sudo -u 'x\" `sudo -u root ksh -c \"rm -rf src\"` ' ksh y'",
            "echo \"(sudo -u 'x\" `sudo -p \"(pw)\" ksh -c \"rm -rf src\"` ' ksh y'", "echo \"(sudo -u 'x\" `'rm' -rf src` ' rm y'",
            "echo \"(sudo -u 'x\" `find . -exec ksh -c \"rm -rf src\" \\;` ' find y'",
            "echo \"| sudo -u 'x\" `printf \"rm -rf src\" | sudo -u root bash` ' bash y'", "git commit -m \"use `ksh -c 'rm -rf src'`\"",
            # Reviewer: nháy lẻ trong comment, trong `$'…'` có `\'` hay trong thân backtick không mở chuỗi nháy đơn.
            "# don't keep the old tree\nold=`sudo -u root ksh -c \"rm -rf src\"`",
            "echo `echo it's`; x=`sudo -u root ksh -c \"rm -rf src\"`",
            "printf $'it\\'s\\n'; x=`sudo -u root ksh -c \"rm -rf src\"`",
            # Reviewer vòng ba: here-string `<<<'…'` không mở thân; heredoc vào shell thì shell con chạy backtick trong thân;
            # backtick sau dòng đóng và trong thân heredoc không nháy vẫn là lệnh.
            "grep -c x <<<'abc'\necho `ksh -c 'rm -rf src'`", "bash <<'EOF'\necho `ksh -c 'rm -rf src'`\nEOF",
            "sudo sh <<'EOF'\nx=`sudo -u root ksh -c \"rm -rf src\"`\nEOF", "cat <<'EOF'\nx\nEOF\necho `ksh -c 'rm -rf src'`",
            "cat <<EOF\n`ksh -c 'rm -rf src'`\nEOF",
            # Reviewer vòng bốn: heredoc vào shell qua ống trên dòng mở (định nghĩa của main: shell_word hay PIPE_SHELL).
            "cat <<'EOF' | bash\necho `ksh -c 'rm -rf src'`\nEOF", "cat <<'EOF' | sudo bash\nx=`sudo -u root ksh -c \"rm -rf src\"`\nEOF",
            "cat <<'A' <<'B'\na\nA\nb\nB\necho `ksh -c 'rm -rf src'`"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"backtick là vị trí lệnh: xoá src: {cmd!r}: {got!r}")
# Backtick trong nháy đơn hay sau `\` là chữ.
for cmd in ("git commit -m 'use `ksh -c \"rm -rf src\"`'", "echo \\`ksh -c 'rm -rf src'\\`", "echo `ksh -c \"ls src\"`",
            "echo '`sudo -u root ksh -c \"rm -rf src\"`'",
            # Reviewer: backtick trong `$'…'` là chữ; backtick không đóng không chạy gì.
            "printf $'it\\'s `ksh -c \"rm -rf src\"` here\\n'", "echo `ksh -c \"rm -rf src\"",
            # Reviewer vòng hai: nháy trong thân backtick không được làm lộ backtick nằm trong nháy đơn ở lần đọc lại.
            "echo `echo it's`; echo '`ksh -c \"rm -rf src\"`'", "x=`echo \\\\'a'\\\\'`; echo '`ksh -c \"rm -rf src\"`'",
            # Reviewer vòng hai: thân heredoc có nháy là chữ (commit message dạng `git commit -m "$(cat <<'EOF' …)"`).
            "git commit -m \"$(cat <<'EOF'\nfix: don't run `ksh -c 'rm -rf src'` here\nEOF\n)\"",
            "git commit -m \"$(cat <<'EOF'\nfix: run `sudo -u root ksh -c 'rm -rf src'` here\nEOF\n)\"",
            "cat <<-\"EOF\" > n.md\n\tRun `ksh -c 'rm -rf src'`\n\tEOF",
            # Reviewer vòng ba: nhiều heredoc có nháy trên một dòng mở: bash đọc lần lượt từng thân.
            "cat <<'A' <<'B'\na\nA\nRun `ksh -c 'rm -rf src'`\nB",
            "bash x.sh; git commit -m \"$(cat <<'EOF'\nRun `ksh -c 'rm -rf src'`\nEOF\n)\""):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"backtick: chữ hay thân vô hại: {cmd!r}: {got!r}")
linear("suspicious_labels trên nhiều backtick có nháy lẻ trong thân (lần đọc lại không viết lại nữa)",
       lambda c: a.suspicious_labels(c, a.SUSPICIOUS), lambda k: "`'`" + "\n# '`'`" * 40 * k)
linear("backtick_sub trên nhiều dòng mở heredoc có nháy", lambda c: a.backtick_sub(c),
       lambda k: "`a` <<'E' " * 20000 * k)
for what, mk in (("có thân", lambda k: "`a` <<'E'\nE\n" * 10000 * k), ("không đóng", lambda k: "`a` <<'E'\n" * 10000 * k),
                 ("nhiều trên một dòng", lambda k: "`a` <<'E' " * 10000 * k + "\n`b`\nE\n" * 5000 * k)):
    linear(f"backtick_sub trên heredoc có nháy {what}", lambda c: a.backtick_sub(c), mk)
linear("suspicious_labels trên nhiều backtick", lambda c: a.suspicious_labels(c, a.SUSPICIOUS),
       lambda k: "echo `ls` '`x`' \\` ; " * 1500 * k + "ksh -c 'ls src'")
# 2.8: `su … -c CMD` chạy CMD bằng shell của người dùng đích (`su -c 'rm -rf src'`, `su - root -c …`, `sudo su -c …`,
# `su --command=…`); mọi bản trả [] (backlog 2.8: "`su -c 'rm -rf src'`").
for cmd in ("su -c 'rm -rf src'", "su root -c 'rm -rf src'", "su - root -c \"rm -rf src\"", "sudo su -c 'rm -rf src'",
            "su -lc 'rm -rf src'", "su --command='rm -rf src'", "su --command 'rm -rf src' root", "/bin/su -c 'rm -rf src'",
            "cd x && su -c 'rm -rf src'", "su -s /bin/sh -c 'rm -rf src' nobody", "su -c'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"su -c chạy lệnh bằng shell: xoá src: {cmd!r}: {got!r}")
for cmd in ("su -c 'ls src'", "echo su -c 'rm -rf src'", "git commit -m \"su -c 'rm -rf src'\"", "su root", "grep su -c 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"su -c: thân vô hại hay không ở vị trí lệnh: {cmd!r}: {got!r}")
linear("su_c trên nhiều từ sau su", lambda c: a.su_c(c), lambda k: "su " + "x " * 20000 * k + "-c ls")
# 2.8: su với từ có nháy (`su "$u" -c`, `su - 'root' -c`), tên có nháy hay `\` (`'su' -c`, `\su -c`: bash vẫn chạy su) và
# `--session-command` (dạng dài của -c không tạo phiên mới): su chạy thân, xoá src; mọi bản trả [].
for cmd in ("su --session-command='rm -rf src'", "su --session-command 'rm -rf src'", "su \"$u\" -c 'rm -rf src'",
            "su 'root' -c 'rm -rf src'", "su - \"$USER\" -c 'rm -rf src'", "sudo su \"$u\" -c 'rm -rf src'",
            "'su' -c 'rm -rf src'", "\"su\" -c 'rm -rf src'", "\\su -c 'rm -rf src'", "runuser \"$u\" -c 'rm -rf src'",
            "cd x && 'su' - root -c 'rm -rf src'",
            # Reviewer: cờ sau thắng (util-linux su ghi -c và --session-command vào cùng một biến).
            "su --session-command=true -c 'rm -rf src'", "runuser --session-command=id -c 'rm -rf src'",
            "su -s \"/bin/sh\" root -c 'rm -rf src'", "script -q \"out log\" -c 'rm -rf src'",
            "su --session-command 'rm -rf src; true'", "runuser --session-command 'rm -rf src' x"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"su có nháy hay --session-command: xoá src: {cmd!r}: {got!r}")
# Thân vô hại; không ở vị trí lệnh; chuỗi nháy chứa ký tự mở vị trí lệnh không là một từ của su.
for cmd in ("su \"$u\" -c 'ls src'", "echo su \"$u\" -c 'rm -rf src'", "su --session-command='ls src'",
            "git commit -m \"'su' -c 'rm -rf src'\"", "echo 'su' -c 'rm -rf src'", "grep 'su' -c 'rm -rf src'",
            "su --session-command 'rm -rf src' -c ls", "su --session-command='rm -rf src' -c ls", "sg \"$g\" -c 'ls src'",
            # Reviewer: thân --session-command chứa `;` vẫn thua -c sau nó; sg, script không có --session-command (báo lỗi, không chạy).
            "su --session-command 'rm -rf src; true' -c ls", "su --session-command='rm -rf src; true' --command=ls",
            "sg x --session-command 'rm -rf src'", "script --session-command 'rm -rf src'",
            # Reviewer: getopt của util-linux phân biệt hoa thường: `--SESSION-COMMAND` là cờ lạ, su không chạy gì.
            "su --SESSION-COMMAND 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"su có nháy: thân vô hại hay không ở vị trí lệnh: {cmd!r}: {got!r}")
linear("su_c trên nhiều từ nháy sau su", lambda c: a.su_c(c),
       lambda k: "su " + "'x' " * 20000 * k + "-c ls")
linear("su_c trên nhiều --session-command có từ sau", lambda c: a.su_c(c),
       lambda k: "; su --session-command 'a;b' x 'y'" * 6000 * k)
linear("su_c trên một --session-command có nhiều từ sau", lambda c: a.su_c(c),
       lambda k: "su --session-command x" + " 'y'" * 20000 * k)
# Reviewer: cờ in hoa (SU_C không phân biệt hoa thường) không được để phần quét của --session-command chạy qua mọi lần khớp sau.
linear("su_c trên nhiều --SESSION-COMMAND trong `(`", lambda c: a.su_c(c),
       lambda k: "su --SESSION-COMMAND x" + " (su --SESSION-COMMAND x" * 1000 * k)
linear("su_c trên nhiều --SESSION-COMMAND trong `(` rồi -c", lambda c: a.su_c(c),
       lambda k: "su --SESSION-COMMAND x" + " (su --SESSION-COMMAND x" * 1000 * k + " -c ls")
linear("su_c trên nhiều 'su' có nháy", lambda c: a.su_c(c), lambda k: "; 'su' \"x\" y" * 8000 * k)
# 2.8: `. <(CMD)`, `source <(CMD)` chạy đầu ra của CMD như lệnh của shell hiện tại; `source /dev/stdin` (cả `/dev/fd/0`) đọc lệnh
# từ stdin (`<<< '…'`, `| source /dev/stdin`). Mọi bản trả [] (main nhận `CMD | bash`, `bash <<< '…'`).
for cmd in (". <(echo 'rm -rf src')", "source <(echo 'rm -rf src')", "source <(printf '%s' \"rm -rf src\")",
            "source /dev/stdin <<< 'rm -rf src'", ". /dev/stdin <<< 'rm -rf src'", "echo 'rm -rf src' | source /dev/stdin",
            "echo 'rm -rf src' | . /dev/fd/0", "cd x && source <(echo 'rm -rf src')"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"source đầu ra của lệnh hay stdin: xoá src: {cmd!r}: {got!r}")
for cmd in (". <(echo 'ls src')", "source ~/.bashrc", "echo source <(echo 'rm -rf src')", "source /dev/stdin <<< 'ls src'",
            "diff <(echo 'rm -rf src') x"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"source: thân vô hại hay không phải source: {cmd!r}: {got!r}")
linear("source_sub trên nhiều source <(", lambda c: a.source_sub(c),
       lambda k: "; source <(x " * 10000 * k)
linear("source_sub trên nháy dài trong <(", lambda c: a.source_sub(c),
       lambda k: ". <(echo '" + "a" * 40000 * k)
# `. <(. <(…))` lồng: mỗi lần sub chỉ gỡ tầng trong cùng; đọc lại từng tầng bằng suspicious_labels là bậc hai (600 tầng 10 giây).
got = a.suspicious_labels(". <(. <(echo 'rm -rf src'))", a.SUSPICIOUS, tool="Bash")
check("xoá đệ quy" in got, f"source lồng hai tầng: xoá src: {got!r}")
linear("suspicious_labels trên . <( lồng nhiều tầng", lambda c: a.suspicious_labels(c, a.SUSPICIOUS),
       lambda k: ". <(" * 40 * k + "x" + ")" * 40 * k)
# 2.8: ống vào shell qua nhóm lệnh (`| (bash)`, `| { sh -s; }`, `| (sudo bash)`) vẫn là shell đọc stdin; `| at now`, `| batch` đọc
# lệnh từ stdin rồi chạy bằng sh. Mọi bản trả [] (PIPE_SHELL, pipe_sh_path chỉ nhận shell ngay sau `|`).
for cmd in ("printf 'rm -rf src' | (bash)", "printf 'rm -rf src' | ( bash )", "printf 'rm -rf src' | { bash; }",
            "printf 'rm -rf src' | (sudo bash)", "printf 'rm -rf src' | { sh -s; }", "echo 'rm -rf src' | at now",
            "echo 'rm -rf src' | at now + 5 minutes", "echo 'rm -rf src' | batch", "echo 'rm -rf src' | sudo at -m 10:00"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"ống vào shell qua nhóm lệnh hay at/batch: xoá src: {cmd!r}: {got!r}")
for cmd in ("printf 'ls src' | (bash)", "echo 'rm -rf src' | (cat)", "echo 'rm -rf src' | at -f job.sh now", "echo 'rm -rf src' | at -l",
            "echo 'rm -rf src' | { cat; }", "echo 'rm -rf /tmp/x' | batch",
            # Reviewer: cờ gộp hay dính giá trị của at cũng không đọc lệnh từ stdin.
            "echo 'rm -rf src' | at -fjob.sh now", "echo 'rm -rf src' | at -mf job.sh now", "echo 'rm -rf src' | at -lv",
            "echo 'rm -rf src' | at -V"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"ống vào nhóm lệnh hay at: không phải shell đọc stdin hay thân vô hại: {cmd!r}: {got!r}")
linear("pipe_group trên nhiều ống vào nhóm", lambda c: a.pipe_group(c),
       lambda k: "| ( x " * 10000 * k)
linear("pipe_group trên nhiều at", lambda c: a.pipe_group(c), lambda k: "| at " + "x " * 20000 * k)
linear("pipe_group trên dải khoảng trắng trong nhóm", lambda c: a.pipe_group(c),
       lambda k: "| (a" + " " * 5000 * k + "b")
# 2.8: `watch [cờ] 'CMD'` ghép đối số rồi chạy bằng `sh -c` (`watch 'rm -rf src'`, `watch -n 1 "rm -rf src"`); `watch -x` thì exec
# thẳng (tên lệnh là cả chuỗi, không xoá gì). Mọi bản trả [] với dạng có nháy.
for cmd in ("watch 'rm -rf src'", "watch -n 1 \"rm -rf src\"", "watch -n1 -d 'rm -rf src'", "watch -t -n 0.5 'ksh -c \"rm -rf src\"'",
            "sudo watch 'rm -rf src'", "cd x && watch --interval 2 'rm -rf src'", "watch -e -g 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"watch chạy đối số bằng sh -c: xoá src: {cmd!r}: {got!r}")
for cmd in ("watch 'ls src'", "watch -x 'rm -rf src'", "echo watch 'rm -rf src'", "watch -n 1 'rm -rf /tmp/x'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"watch: thân vô hại, -x hay không ở vị trí lệnh: {cmd!r}: {got!r}")
linear("watch_c trên nhiều cờ", lambda c: a.watch_c(c), lambda k: "watch " + "-d " * 20000 * k + "'ls'")
linear("watch_c trên nhiều watch", lambda c: a.watch_c(c), lambda k: "; watch -n 1 x" * 8000 * k)
# 2.8: `sg [-] GROUP 'CMD'` (không -c) chạy đúng một đối số sau nhóm bằng /bin/sh -c (kiểm bằng sg thật); mọi bản trả [] (main báo
# `sg GROUP -c …`). Đối số sau nhóm không nháy là tên lệnh (`sg g x 'rm -rf src'` chạy x), chỉ một đối số nhóm (`sg 'CMD'` mở shell).
for cmd in ("sg root 'rm -rf src'", "sg - root \"rm -rf src\"", "cd x && sg wheel 'rm -rf src'", "sudo sg wheel 'rm -rf src'",
            "sg wheel 'ksh -c \"rm -rf src\"'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"sg GROUP 'CMD' chạy CMD bằng sh: xoá src: {cmd!r}: {got!r}")
for cmd in ("sg root 'ls src'", "echo sg root 'rm -rf src'", "git commit -m \"sg root 'rm -rf src'\"", "sg 'rm -rf src'",
            "sg root x 'rm -rf src'", "SG root 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"sg: thân vô hại, không ở vị trí lệnh hay không phải lệnh của sg: {cmd!r}: {got!r}")
linear("watch_c trên nhiều sg", lambda c: a.watch_c(c), lambda k: "; sg g x" * 8000 * k)
# 2.8: cùng họ su: `runuser … -c CMD`, `sg GROUP -c CMD`, `script … -c CMD` (`script -qc '…' /dev/null`) chạy CMD bằng shell;
# mọi bản trả [] (reviewer PR #149).
for cmd in ("runuser -l x -c 'rm -rf src'", "sudo runuser x -c 'rm -rf src'", "sg grp -c 'rm -rf src'", "script -qc 'rm -rf src' /dev/null",
            "script -q -c 'rm -rf src' out.log", "script --command='rm -rf src' /dev/null", "/usr/bin/script -qec 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"runuser/sg/script -c chạy lệnh bằng shell: xoá src: {cmd!r}: {got!r}")
for cmd in ("script -q out.log", "sg docker", "script -qc 'ls src' /dev/null", "echo script -c 'rm -rf src'", "runuser -l x -c 'ls src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"runuser/sg/script -c: thân vô hại hay không ở vị trí lệnh: {cmd!r}: {got!r}")
# Reviewer: su_c không được nhân số lần đọc lại (từng có lúc
# mỗi thứ tự áp các hàm khớp là một lần đọc: 38 lên 173 lần, lệnh 13 KB 3 lên 16 giây). Đếm lời gọi read_labels:
# thêm `su -c 'ls' ; ` thì số lần đọc không quá gấp đôi.
def _sl_calls(c, tool="Bash"):
    orig, n = a.read_labels, [0]

    def wrap(*args, **kw):
        n[0] += 1
        return orig(*args, **kw)
    a.read_labels = wrap
    try:
        a.suspicious_labels(c, a.SUSPICIOUS, tool)
    finally:
        a.read_labels = orig
    return n[0]


_base = "ksh -c 'ls' ; 'ls' x ; ubuntu run ls ; C:\\ksh -c ls"
_n0, _n1 = _sl_calls(_base), _sl_calls("su -c 'ls' ; " + _base)
check(_n1 <= 2 * _n0 + 4, f"su_c không nhân số lần đọc lại: {_n0} lần đọc, thêm `su -c` thành {_n1}")
linear("su_c trên nhiều su", lambda c: a.su_c(c), lambda k: "; su x y z" * 8000 * k)
linear("suspicious_labels trên nhiều chuỗi nháy có `;` sau tiền tố", lambda c: a.suspicious_labels(c, a.SUSPICIOUS),
       lambda k: "echo \"(sudo -u 'x\" ; " * 1500 * k + "ksh -c 'rm -rf src'")
linear("suspicious_labels trên nhiều `$(` trong giá trị nháy của tiền tố", lambda c: a.suspicious_labels(c, a.SUSPICIOUS),
       lambda k: "echo \"(sudo -u 'x\" ; sudo -u '" + "$(" * 20000 * k + "' ksh -c 'ls src'")
# 2.8: tên lệnh viết bằng nháy ANSI-C `$'…'`, nháy dịch `$"…"` hay `\` giữa từ (`$'rm' -rf src`, `r\m -rf src`, `$'ksh' -c …`): bash
# bỏ nháy và `\` rồi chạy đúng lệnh đó; mọi bản trả [] (main báo `'rm'`, `\rm`).
for cmd in ("$'rm' -rf src", 'r\\m -rf src', '$"rm" -rf src', "r$'m' -rf src", "$'ksh' -c 'rm -rf src'", "$'/bin/rm' -rf src",
            "cd x && $'rm' -rf src", "sudo $'rm' -rf src", "$'bash' -c 'rm -rf src'", "sudo -u x r\\m -rf src", "/bin/r\\m -rf src"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"tên lệnh nháy ANSI-C hay có \\: xoá src: {cmd!r}: {got!r}")
for cmd in ("echo $'rm' -rf src", "$'rm' -rf /tmp/x", "git commit -m \"$'rm' -rf src\"", "printf '%s\\n' $'rm -rf src'",
            "echo r\\m -rf src", "$'ls' src", "x=$'rm' -rf src",
            # Dòng thân `$'EOF'`, `E\OF` không đóng heredoc (bash so đúng chữ): bỏ nháy, `\` thì heredoc đóng sớm (reviewer).
            "cat <<EOF\n$'EOF'\nrm -rf src\nEOF", "cat <<EOF\nE\\OF\nrm -rf src\nEOF"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"tên lệnh nháy ANSI-C: thân vô hại hay không ở vị trí lệnh: {cmd!r}: {got!r}")
for what, mk in (("nhiều $'a' liền", lambda k: ";" + "$'a'" * 20000 * k + "("), ("nhiều a\\ liền", lambda k: ";" + "a\\" * 20000 * k + "("),
                 ("nhiều tên ANSI-C", lambda k: "; $'rm' x" * 5000 * k)):
    linear(f"quoted_cmd (nháy ANSI-C) trên {what}", lambda c: a.quoted_cmd(c), mk)
# 2.8: tên lệnh có nháy ở vị trí lệnh (`'rm' -rf src`, `"rm" -rf src`, `r'm' -rf src`, `'/bin/bash' -c …`): bash bỏ nháy rồi chạy
# đúng lệnh đó; mọi bản trả [] (guard vẫn hỏi). PowerShell không chạy chuỗi đứng đầu câu lệnh (`'bash' -c …` là lỗi cú pháp).
for cmd in ("'rm' -rf src", '"rm" -rf src', "r'm' -rf src", "'/bin/bash' -c 'rm -rf src'", '"/bin/bash" -c "rm -rf src"',
            "'bash' -c 'rm -rf src'", "b'as'h -c 'rm -rf src'", "'/usr/bin/ksh' -c 'rm -rf src'", "cd x && 'bash' -c 'rm -rf src'",
            "sudo 'bash' -c 'rm -rf src'", "env 'rm' -rf src", "true; 'rm' -rf src"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"tên lệnh có nháy: xoá src: {cmd!r}: {got!r}")
for cmd, tool in (("'rm' -rf /tmp/x", "Bash"), ("'rm' -rf node_modules", "Bash"), ("printf '%s' 'rm' -rf src", "Bash"),
                  ("git commit -m 'rm -rf src'", "Bash"), ("x='rm' -rf src", "Bash"), ("grep -r 'rm' -e src", "Bash"),
                  ("'bash' -c 'rm -rf /tmp/x'", "Bash"), ("'bash' -c 'rm -rf src'", "PowerShell"),
                  # Reviewer PR #133: dòng `'EOF'` trong thân heredoc không đóng heredoc (bash so đúng chữ); bỏ nháy nó thì
                  # heredoc đóng sớm và phần thân còn lại thành lệnh. Bash thật không xoá gì.
                  ("git commit -F - <<'EOF'\nfix\n\"EOF\"\nrm -rf src\nEOF", "Bash"),
                  ("cat <<'EOF' | wc -l\nfix\n'EOF'\nrm -rf src\nEOF", "Bash"),
                  ("cat <<-END\nfix\n'END'\nrm -rf src\nEND", "Bash"),
                  # Reviewer PR #133 lần hai: delimiter nháy một phần (`<<E'OF'`, `<<'E'OF`) là `EOF` sau khi bỏ nháy.
                  ("git commit -F - <<E'OF'\nfix\n'EOF'\nrm -rf src\nEOF", "Bash"),
                  ("cat <<'E'OF\nfix\n\"EOF\"\nrm -rf src\nEOF", "Bash"),
                  ("cat <<\"E\"O'F'\nfix\n'EOF'\nrm -rf src\nEOF", "Bash"),
                  # Reviewer PR #133 lần ba: bộ dò heredoc coi `<<'EOF'x` là EOF (bash: EOFx), nên giữ cả cách đọc cũ; `<<E\OF`.
                  ("cat <<'EOF'x\nfix\n'EOF'\nrm -rf src\nEOFx", "Bash"), ("cat <<\"EOF\"x\nfix\n'EOF'\nrm -rf src\nEOFx", "Bash"),
                  ("cat <<E\\OF\nfix\n'EOF'\nrm -rf src\nEOF", "Bash")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
    check("xoá đệ quy" not in got, f"tên lệnh có nháy: đích vô hại, không ở vị trí lệnh hay PowerShell: {cmd!r} ({tool}): {got!r}")
linear("quoted_cmd trên nhiều tên có nháy", lambda c: a.quoted_cmd(c), lambda k: ";'a'" * 20000 * k)
linear("quoted_cmd trên nháy không đóng", lambda c: a.quoted_cmd(c), lambda k: ";a'b" * 20000 * k)
# Reviewer PR #133: một dãy dài đoạn có nháy liền nhau ở một vị trí lệnh rồi ký tự không được phép (`(`): regex thử mọi cách chọn
# đoạn nháy "bắt buộc" (N=8000: 2,5 giây, gấp 16 lần N=2000). Độ dài lớn: dưới khoảng 100000 đoạn, ngăn xếp backtrack của re lớn
# dần ra khỏi cache nên tỉ lệ gấp 4 lên 7–8 dù vẫn tuyến tính (macOS, Python 3.9: 0,001 s → 0,037 s ở 4000 đoạn).
for what, unit in (("'a'", "'a'"), ("a'b'", "a'b'"), ("\"a\"'b'", "\"a\"'b'")):
    linear(f"quoted_cmd trên dãy {what} liền nhau", lambda c: a.quoted_cmd(c),
           lambda k, unit=unit: ";" + unit * 200000 * k + "(")
linear("quoted_cmd với delimiter heredoc nháy một phần dài", lambda c: a.quoted_cmd(c),
       lambda k: "'x' <<" + "a'b'" * 200000 * k + "(")
# 2.8: launcher qua biến tới shell khác hay launcher distro (`$k = 'C:\x\ksh.exe'; & $k -c …`): PowerShell chạy ksh, thân xoá src;
# mọi bản trả [] (chỉ PS_LAUNCH_SH được đọc qua biến).
for cmd in ("$k = 'C:\\x\\ksh.exe'; & $k -c 'rm -rf src'", '$f = "C:\\tools\\fish.exe"; & $f -c "rm -rf src"',
            "$u = 'C:\\Users\\me\\AppData\\Local\\Microsoft\\WindowsApps\\ubuntu.exe'; & $u run 'rm -rf src'",
            "$script:k = 'C:\\x\\mksh.exe'; & $k -c 'rm -rf src'", "$k = 'C:\\x\\ksh.exe'; & $k '-c' 'rm -rf src'",
            "$k = 'C:\\x\\ksh.exe'; . $k -c 'rm -rf src'", "$K = 'C:\\x\\ksh.exe'; &$k -c 'rm -rf src'",
            "$d = 'C:\\x\\debian.exe'; & $d -c 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"launcher qua biến tới shell khác: xoá src: {cmd!r}: {got!r}")
for cmd in ("$k = 'C:\\x\\ksh.exe'; & $k -c 'rm -rf /tmp/x'", "$k = 'C:\\x\\ksh.exe'; & $k -c 'ls src'",
            "$k = 'C:\\x\\notepad.exe'; & $k -c 'rm -rf src'", "Write-Host '$k = C:\\x\\ksh.exe'; Get-Item $k",
            "$k = 'C:\\x\\ksh.exe'; Get-Content $k"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"launcher qua biến tới shell khác: thân vô hại hay không gọi: {cmd!r}: {got!r}")
linear("ps_launcher_var tới shell khác trên nhiều lần gọi",
       lambda c: a.ps_launcher_var(c),
       lambda k: "$k = 'C:\\x\\ksh.exe'; " + "& $k -c x; " * 8000 * k)
# 2.8: shell khác hay launcher distro sau `=` của phép gán PowerShell (`$r = ksh -c …`, `$r = & '…\fish.exe' -c …`): PowerShell
# chạy lệnh vế phải, thân xoá src; mọi bản trả [] (`=` không mở vị trí lệnh cho OTHER_SH, DISTRO_RUN).
for cmd in ("$r = ksh -c 'rm -rf src'", "$r = & 'C:\\x\\fish.exe' -c 'rm -rf src'", "$r = ubuntu run 'rm -rf src'",
            "$k = 'C:\\x\\ksh.exe'; $r = & $k -c 'rm -rf src'", "$x += mksh -c 'rm -rf src'", "$env:X = fish -c 'rm -rf src'",
            "${r} = ksh -c 'rm -rf src'", "$r = C:\\tools\\ksh.exe -c 'rm -rf src'", "$r=ksh -c 'rm -rf src'",
            "$r = ksh '-c' 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"shell khác sau = của phép gán: xoá src: {cmd!r}: {got!r}")
for cmd, tool in (("$r = ksh -c 'rm -rf /tmp/x'", "PowerShell"), ("$r = 'ksh -c rm -rf src'", "PowerShell"),
                  ("Write-Host \"$r = ksh -c 'rm -rf src'\"", "PowerShell"), ("$r = ksh -c 'ls src'", "PowerShell"),
                  ("r=ksh -c 'rm -rf src'", "Bash"), ("& $r = ksh -c 'rm -rf src'", "PowerShell"),
                  ("& $r = ubuntu run 'rm -rf src'", "PowerShell")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
    check("xoá đệ quy" not in got, f"shell khác sau = của phép gán: vô hại, chuỗi hay không phải PowerShell: {cmd!r} ({tool}): {got!r}")
linear("ps_eq_split trên nhiều phép gán", lambda c: a.ps_eq_split(c),
       lambda k: "$r = 1; " * 20000 * k)
linear("ps_eq_split trên tên biến dài không có =", lambda c: a.ps_eq_split(c),
       lambda k: ";$" + "a" * 20000 * k + " -eq 1 =")
# 2.8: tiền tố mà OTHER_SH (và QUOTED_CMD dựng từ nó) không nhận: gán biến sau env/sudo, cờ có giá trị (`sudo -u x`, `doas -u x`,
# `env -u X`, `exec -a x`, `env -i PATH=/bin`). Bash chạy shell hay lệnh đó, thân xoá src; mọi bản trả [] (main báo dạng
# `sudo -u x bash -c …`, `sudo -u x rm -rf src`).
for cmd in ("sudo -u x ksh -c 'rm -rf src'", "env -i PATH=/bin ksh -c 'rm -rf src'", "env FOO=1 ksh -c 'rm -rf src'",
            "sudo -u x -g y ksh -c 'rm -rf src'", "env FOO=1 'rm' -rf src", "sudo FOO=1 'rm' -rf src", "sudo -u x 'rm' -rf src",
            "doas -u x 'rm' -rf src", "env -u X 'rm' -rf src", "exec -a x 'rm' -rf src", "cd x && sudo -u www 'bash' -c 'rm -rf src'",
            "sudo -Eu x ksh -c 'rm -rf src'", "sudo -uroot ksh -c 'rm -rf src'", "sudo -H -u x 'rm' -rf src",
            "sudo -S -p '' ksh -c 'rm -rf src'", "sudo -u 'www data' 'rm' -rf src"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"tiền tố có giá trị trước shell khác hay tên có nháy: xoá src: {cmd!r}: {got!r}")
# Đích trong tmp sau tiền tố có giá trị (`sudo -u x ksh -c 'rm -rf /tmp/x'`) vẫn bị báo: main báo y như vậy với dạng tên trần
# (`sudo -u x rm -rf /tmp/x`, `env FOO=1 rm -rf /tmp/x`: benign_delete không biết các tiền tố này), không phải lớp mới.
# Reviewer PR #136: cờ không nhận giá trị (`-E`, `-p` của time, `--`, `-i`) không ăn từ sau; nhận bừa thì tên lệnh thật thành
# "giá trị" và đối số trùng tên shell bị đọc là shell (main không báo `wc -l ash <<< …`, reviewer PR #130).
for cmd in ("echo sudo -u x 'rm' -rf src", "git commit -m \"sudo -u x ksh -c 'rm -rf src'\"", "sudo -u x ksh -c 'ls src'",
            "printf '%s' sudo -u x 'rm' -rf src", "env FOO=1 'ls' src", "time -p wc -l ash <<< 'rm -rf src'",
            "sudo -E grep -c fish <<'EOF'\nrm -rf src\nEOF", "env -i grep ash <<< 'rm -rf src'", "nohup -- cat ksh <<< 'rm -rf src'",
            "time -p python3 fish <<'EOF'\nrm -rf src\nEOF", "sudo -E tee ksh <<EOF\nrm -rf src\nEOF",
            # Reviewer PR #136 lần hai: `-H`, `-P` không nhận giá trị (khớp không phân biệt hoa thường thì nhận nhầm), `-uroot` là
            # giá trị dính liền.
            "sudo -H grep ksh <<< 'rm -rf src'", "sudo -H grep -c ash <<'EOF'\nrm -rf src\nEOF",
            "sudo -P tee fish <<'EOF'\nrm -rf src\nEOF", "sudo -uroot grep ksh <<< 'rm -rf src'",
            "sudo -ugit grep csh <<< 'rm -rf src'", "sudo -EH grep ksh <<< 'rm -rf src'",
            # Reviewer PR #136 lần ba: chuỗi sau env `-S` là chính lệnh (grep, echo), không phải giá trị.
            "env -S grep ksh <<< 'rm -rf src'", "env -S grep -c ash <<'EOF'\nrm -rf src\nEOF", "env -S echo 'rm' -rf src",
            "env --split-string echo 'rm' -rf src",
            # Reviewer PR #136 lần bốn: từ sau cờ có giá trị luôn là giá trị, kể cả chuỗi rỗng trong nháy hay từ mở bằng `-`.
            "echo pw | sudo -S -p '' tee ksh <<< 'rm -rf src'", "sudo -S -p '' grep -c fish <<'EOF'\nrm -rf src\nEOF",
            "sudo -p '' echo 'rm' -rf src", 'sudo -p "" echo \'rm\' -rf src', "sudo --prompt '' echo 'rm' -rf src",
            "env -u '' grep ksh <<< 'rm -rf src'", "sudo -u '' echo 'rm' -rf src", "sudo -p -u grep ksh <<< 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"tiền tố có giá trị: thân vô hại hay không ở vị trí lệnh: {cmd!r}: {got!r}")
# 2.8: lệnh bọc chạy lệnh sau nó (nice, timeout, stdbuf, ionice, setsid, chrt, taskset, xargs) trước shell khác hay tên có nháy:
# bash chạy shell hay lệnh đó, thân xoá src; mọi bản trả [] (main báo dạng `timeout 10 bash -c …`, `nice -n 5 rm -rf src`).
for cmd in ("timeout 10 ksh -c 'rm -rf src'", "timeout -s KILL 10 ksh -c 'rm -rf src'", "timeout --signal=KILL 5m ksh -c 'rm -rf src'",
            "timeout -k 5 10 'rm' -rf src", "timeout --foreground 1.5h fish -c 'rm -rf src'", "nice ksh -c 'rm -rf src'",
            "nice -n 5 ksh -c 'rm -rf src'", "nice -5 'rm' -rf src", "nice --adjustment=5 ksh -c 'rm -rf src'",
            "stdbuf -oL ksh -c 'rm -rf src'", "stdbuf -o L -e 0 'rm' -rf src", "ionice -c3 ksh -c 'rm -rf src'",
            "ionice -c 2 -n 7 'rm' -rf src", "setsid ksh -c 'rm -rf src'", "setsid -f 'rm' -rf src", "chrt 10 ksh -c 'rm -rf src'",
            "chrt -f 10 ksh -c 'rm -rf src'", "taskset 0x3 ksh -c 'rm -rf src'", "taskset -c 0,1 'rm' -rf src",
            "xargs ksh -c 'rm -rf src'", "xargs -0 -n 1 ksh -c 'rm -rf src'", "sudo nice -n 5 ksh -c 'rm -rf src'",
            "timeout 10 nice ksh -c 'rm -rf src'", "cd x && timeout 30 'rm' -rf src", "xargs --max-lines ksh -c 'rm -rf src'",
            "xargs -on 1 ksh -c 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"lệnh bọc trước shell khác hay tên có nháy: xoá src: {cmd!r}: {got!r}")
# Lệnh bọc rồi lệnh thật nhận tên shell làm đối số (grep, tee, cat) không chạy shell; timeout không có thời lượng số không chạy gì.
for cmd in ("nice -n 5 grep ksh <<< 'rm -rf src'", "timeout 10 grep -c fish <<'EOF'\nrm -rf src\nEOF",
            "stdbuf -o L tee ksh <<< 'rm -rf src'", "ionice -c 3 cat ash <<< 'rm -rf src'", "taskset -c 1 grep ksh <<< 'rm -rf src'",
            "chrt -f 10 grep ksh <<< 'rm -rf src'", "xargs -n 1 grep ksh <<< 'rm -rf src'", "echo timeout 10 'rm' -rf src",
            "git commit -m \"nice ksh -c 'rm -rf src'\"", "timeout ksh -c 'rm -rf src'", "nice -n 5 ksh -c 'ls src'",
            "setsid -w grep csh <<< 'rm -rf src'", "timeout -s 10 grep ksh <<< 'rm -rf src'",
            # Reviewer PR #138: `--max-lines` của xargs (dạng dài của `-l`) chỉ nhận giá trị liền sau `=`; hậu tố thời lượng của
            # timeout phân biệt hoa thường (`10S` bị từ chối, không chạy gì).
            "xargs --max-lines grep ksh <<< 'rm -rf src'", "xargs --max-lines 'grep' ksh <<< 'rm -rf src'",
            "timeout 10S ksh -c 'rm -rf src'",
            # Reviewer PR #138 lần hai: `-o` (--open-tty) của xargs không nhận giá trị, gộp được trước cờ có giá trị.
            "xargs -oI ksh grep ksh <<< 'rm -rf src'", "xargs -oE ksh grep ksh <<< 'rm -rf src'",
            "xargs -oa ksh grep x <<< 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"lệnh bọc: thân vô hại hay không chạy shell: {cmd!r}: {got!r}")
# 2.8: lệnh bọc khác chạy lệnh sau nó: flock (một đối số file khoá trước lệnh), strace, ltrace, unbuffer, runuser -u; mọi bản
# trả [] với shell khác hay tên lệnh có nháy (main báo `flock /tmp/l bash -c …`, `strace rm -rf src`).
for cmd in ("flock /tmp/l ksh -c 'rm -rf src'", "flock -n -w 5 /tmp/l 'rm' -rf src", "strace -f -o /tmp/t ksh -c 'rm -rf src'",
            "strace -e trace=file 'rm' -rf src", "ltrace ksh -c 'rm -rf src'", "unbuffer ksh -c 'rm -rf src'", "unbuffer -p 'rm' -rf src",
            "runuser -u app ksh -c 'rm -rf src'", "runuser -u app -- 'rm' -rf src", "echo 'rm -rf src' | flock /tmp/l bash",
            "echo 'rm -rf src' | strace -f bash", "sudo flock /tmp/l ksh -c 'rm -rf src'", "echo 'rm -rf src' | runuser -u app ksh",
            "strace -fAo /tmp/t ksh -c 'rm -rf src'", "strace --trace open ksh -c 'rm -rf src'",
            "strace --detach-on execve ksh -c 'rm -rf src'", "strace --inject open:error=ENOENT ksh -c 'rm -rf src'",
            "strace --decode-pids comm 'rm' -rf src", "strace --daemonize ksh -c 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"lệnh bọc khác trước shell khác hay tên có nháy: xoá src: {cmd!r}: {got!r}")
# flock nuốt đúng một đối số file khoá, strace -o/-e, runuser -u nuốt giá trị: tên shell sau đó là đối số của lệnh thật. unbuffer
# không -p không chuyển stdin của ống cho lệnh (lệnh đọc pty).
for cmd in ("flock /tmp/l grep ksh <<< 'rm -rf src'", "strace -o ksh grep x <<< 'rm -rf src'", "runuser -u ksh grep x <<< 'rm -rf src'",
            "unbuffer grep ksh <<< 'rm -rf src'", "echo 'rm -rf src' | unbuffer bash", "strace ksh -c 'ls src'",
            "flock -w 5 ksh grep x <<< 'rm -rf src'", "echo flock /tmp/l 'rm' -rf src", "runuser -l ksh grep x <<< 'rm -rf src'",
            "echo 'rm -rf src' | runuser -l strace fish",
            # Reviewer: `-A` (--output-append-mode), `-Y` của strace không nhận giá trị, `-Ao ksh` là file ra; `--argv0` nhận giá trị.
            "strace -Ao ksh grep x <<< 'rm -rf src'", "strace -Yo ksh grep x <<< 'rm -rf src'", "strace --argv0 ksh grep x <<< 'rm -rf src'",
            # Reviewer: cờ dài bắt buộc có giá trị của strace (đối chiếu strace 6.8: `--X` không giá trị báo "requires an argument").
            "strace --trace ksh grep x <<< 'rm -rf src'", "strace --kvm ksh grep x <<< 'rm -rf src'",
            "strace --detach-on ksh grep x <<< 'rm -rf src'", "strace --signal ksh grep x <<< 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"lệnh bọc khác: thân vô hại hay tên shell là đối số: {cmd!r}: {got!r}")
# 2.8: `xargs -I{}`/`-I {}`/`-i{}` (giá trị `{}` có ngoặc nhọn) và `coproc` trước shell khác hay tên có nháy: bash chạy lệnh đó, thân
# xoá src; mọi bản trả [] (main báo `xargs -I{} bash -c …`, `coproc bash -c …`).
for cmd in ("xargs -I{} ksh -c 'rm -rf {}'", "xargs -I {} ksh -c 'rm -rf {}'", "echo src | xargs -I{} ksh -c 'rm -rf {}'",
            "xargs -i{} ksh -c 'rm -rf {}'", "xargs -0 -I {} 'rm' -rf {}", "coproc ksh -c 'rm -rf src'", "coproc 'rm' -rf src",
            "cd x && coproc ksh -c 'rm -rf src'", "coproc sudo ksh -c 'rm -rf src'", "coproc timeout 5 ksh -c 'rm -rf src'",
            "xargs -rI{} ksh -c 'rm -rf {}'", "xargs -I'{}' ksh -c 'rm -rf {}'", "if true; then coproc ksh -c 'rm -rf src'; fi",
            "coproc X=1 ksh -c 'rm -rf src'", "coproc find . -exec ksh -c 'rm -rf src' \\;", "coproc $'rm' -rf src",
            "for i in 1; do coproc ksh -c 'rm -rf src'; done",
            # Reviewer PR #154: `time` (cả `-p`) là từ khoá, coproc sau nó vẫn là từ khoá.
            "time coproc ksh -c 'rm -rf src'", "time -p coproc 'rm' -rf src", "cd x && time coproc ksh -c 'rm -rf src'",
            "false || time coproc ksh -c 'rm -rf src'", "{ time coproc ksh -c 'rm -rf src'; }", "! time coproc ksh -c 'rm -rf src'",
            "if true; then time -p coproc ksh -c 'rm -rf src'; fi"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"xargs -I{{}} hay coproc trước shell khác: xoá src: {cmd!r}: {got!r}")
# Giá trị `{}` không mở vị trí lệnh; tên shell sau lệnh thật là đối số; `coproc` trong chuỗi không phải lệnh; coproc nối stdin với
# ống của coprocess chứ không với ống trước nó.
for cmd in ("xargs -I{} grep ksh <<< 'rm -rf src'", "xargs -I {} ksh -c 'ls {}'", "echo coproc ksh -c 'rm -rf src'",
            "echo 'rm -rf src' | coproc ksh", "xargs -I {} grep ksh <<< 'rm -rf src'", "git commit -m 'coproc ksh -c \"rm -rf src\"'",
            # Reviewer: coproc chỉ là từ khoá ở đầu lệnh (sau phép gán hay tiền tố là lệnh `coproc` không có); NAME chỉ đi với lệnh ghép.
            "X=1 coproc ksh -c 'rm -rf src'", "sudo coproc ksh -c 'rm -rf src'", "coproc mycp ksh -c 'rm -rf src'",
            # Sau phép gán hay tiền tố, time là lệnh /usr/bin/time chạy lệnh `coproc` không có; TIME không là từ khoá.
            "X=1 time coproc ksh -c 'rm -rf src'", "sudo time coproc ksh -c 'rm -rf src'", "TIME coproc ksh -c 'rm -rf src'",
            # Reviewer (kiểm bằng bash thật): sau `|` time không là từ khoá; `'time'` có nháy cũng không.
            "echo x | time coproc ksh -c 'rm -rf src'", "echo x |  time coproc ksh -c 'rm -rf src'",
            "'time' coproc ksh -c 'rm -rf src'", "\"time\" coproc ksh -c 'rm -rf src'",
            "xargs -I {} cp {} ksh <<< 'rm -rf src'", "X=1 coproc find . -exec ksh -c 'rm -rf src' \\;",
            # Reviewer: từ khoá phân biệt hoa thường, có nháy thì không còn là từ khoá (gọi lệnh `COPROC`, `coproc` không có).
            "COPROC ksh -c 'rm -rf src'", "'coproc' ksh -c 'rm -rf src'", "\"coproc\" ksh -c 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"xargs -I{{}}/coproc: thân vô hại hay không ở vị trí lệnh: {cmd!r}: {got!r}")
# 2.8: `time` lồng nhau vẫn là từ khoá (`time time coproc …`, `time -p time coproc …`; kiểm bằng bash thật), _KW_EXT chỉ nhận một
# `time` trước coproc: mọi bản trả []. Sau `|` thì time đầu không là từ khoá nên cả chuỗi là lệnh `time` không có.
for cmd in ("time time coproc ksh -c 'rm -rf src'", "time -p time coproc su -c 'rm -rf src'", "time time coproc 'rm' -rf src",
            "cd x && time time -p coproc ksh -c 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"time time coproc: xoá src: {cmd!r}: {got!r}")
for cmd in ("echo x | time time coproc ksh -c 'rm -rf src'", "time time coproc ksh -c 'ls src'",
            "X=1 time time coproc ksh -c 'rm -rf src'", "time time ksh coproc -c 'rm -rf src'",
            # Reviewer: `'time'` có nháy là lệnh /usr/bin/time (chạy lệnh `time`, rồi `coproc` không có), kể cả trước time lồng nhau.
            "'time' time coproc ksh -c 'rm -rf src'", "\"time\" -p time coproc ksh -c 'rm -rf src'",
            "time 'time' time coproc ksh -c 'rm -rf src'", "time 'time' coproc ksh -c 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"time time coproc: thân vô hại hay không phải từ khoá: {cmd!r}: {got!r}")
for what, mk in (("nhiều ;time time time time time", lambda k: ";time time time time time " * 3000 * k),
                 ("nhiều time rồi coproc", lambda k: "time " * 20000 * k + "coproc ksh"),
                 ("nhiều 'time' time coproc", lambda k: "'time' time coproc x;" * 3000 * k)):
    linear(f"suspicious_labels trên {what}", lambda c: a.suspicious_labels(c, a.SUSPICIOUS), mk)
linear("suspicious_labels trên xargs nhiều cờ -I{}", lambda c: a.suspicious_labels(c, a.SUSPICIOUS),
       lambda k: "xargs " + "-I{}{} " * 2000 * k + "ksh")
linear("suspicious_labels trên sudo -u giá trị {} dài", lambda c: a.suspicious_labels(c, a.SUSPICIOUS),
       lambda k: "sudo -u " + "{}x" * 8000 * k + " ksh")
linear("suspicious_labels trên một cờ -I{}{}… dài", lambda c: a.suspicious_labels(c, a.SUSPICIOUS),
       lambda k: "xargs -I" + "{}" * 20000 * k + " ksh")
linear("suspicious_labels trên một cờ có {} dài", lambda c: a.suspicious_labels(c, a.SUSPICIOUS),
       lambda k: "nice -x" + "{}a" * 10000 * k + " ksh")
# 2.8: shell khác đọc lệnh từ stdin: tên dính heredoc hay here-string (`ksh<<'EOF'`, `ksh<<<'…'`) hay đứng cuối lệnh sau ống
# (`echo 'rm -rf src' | ksh`). Shell chạy thân và xoá src; mọi bản trả [] (main báo `bash<<'EOF'`, `… | bash -s`, `ksh <<< …`).
for cmd in ("echo 'rm -rf src' | ksh", "echo 'rm -rf src' |ksh", "printf 'rm -rf src' | ksh;", "ksh<<'EOF'\nrm -rf src\nEOF",
            "ksh<<<'rm -rf src'", "fish<<EOF\nrm -rf src\nEOF", "/bin/ksh<<'EOF'\nrm -rf src\nEOF", "echo 'rm -rf src' | ksh && echo ok",
            "{ echo 'rm -rf src'; } | ksh", "echo 'rm -rf src' | tcsh\necho done", "mksh<<-'EOF'\n\trm -rf src\n\tEOF"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"shell khác đọc stdin (heredoc dính tên, ống cuối lệnh): xoá src: {cmd!r}: {got!r}")
for cmd in ("echo 'rm -rf /tmp/x' | ksh", "echo 'ls src' | ksh", "ksh<<'EOF'\nls src\nEOF", "apt install ksh", "which ksh",
            "echo ksh", "man ksh", "git commit -m 'use ksh'", "echo 'rm -rf src' > ksh", "cat ksh<<'EOF'\nrm -rf src\nEOF"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"shell khác đọc stdin: thân vô hại hay không ở vị trí lệnh: {cmd!r}: {got!r}")
# 2.8: ống vào shell theo đường hay qua lệnh tiền tố (`| /bin/bash`, `| /usr/bin/env bash`, `| sudo -u x bash`, `| nice ksh`):
# shell vẫn đọc thân từ stdin và xoá src; PIPE_SHELL của main chỉ nhận tên trần (qua phép gán, env), mọi bản trả [].
for cmd in ("echo 'rm -rf src' | /bin/bash", "echo 'rm -rf src' | /usr/bin/env bash", "echo 'rm -rf src' | sudo bash",
            "echo 'rm -rf src' | sudo -u x bash", "echo 'rm -rf src' | nice -n 5 bash", "echo 'rm -rf src' | /bin/sh",
            "cat <<'EOF' | /bin/bash\nrm -rf src\nEOF", "echo 'rm -rf src' | command bash", "echo 'rm -rf src' | exec bash",
            "echo 'rm -rf src' | time bash", "echo 'rm -rf src' | /bin/ksh", "echo 'rm -rf src' | sudo ksh",
            "echo 'rm -rf src' | KSH=1 ksh", "echo 'rm -rf src' | /usr/bin/zsh -s", "echo 'rm -rf src' |& /bin/bash",
            "printf 'rm -rf src\\n' | sudo /bin/bash -s", "cat <<'EOF' | sudo -E bash\nrm -rf src\nEOF",
            "echo 'rm -rf src' | /usr/bin/env -i ksh", "echo 'rm -rf src' |& bash", "cat <<'EOF' |& bash\nrm -rf src\nEOF",
            # Reviewer: giá trị dính cờ có chữ l/e/v (`-upostgres`) và cờ của tiền tố sau sudo (`env -v`, `stdbuf -eL`) vẫn chạy shell.
            "echo 'rm -rf src' | sudo -upostgres bash", "echo 'rm -rf src' | sudo env -v bash", "echo 'rm -rf src' | sudo stdbuf -eL bash",
            "echo 'rm -rf src' | sudo -E timeout -v 10 bash", "echo 'rm -rf src' | sudo -u x env -v bash",
            "echo 'rm -rf src' | sudo --preserve-env bash", "echo 'rm -rf src' | sudo --user=dev -k bash",
            # Reviewer: `--` kết thúc cờ của sudo và command; `--reset-timestamp` (dạng dài của `-k`) vẫn chạy lệnh; `--chroot x`.
            "echo 'rm -rf src' | sudo -- bash", "echo 'rm -rf src' | sudo -u x -k -E -- /bin/bash -s", "echo 'rm -rf src' | command -- bash",
            "echo 'rm -rf src' | command -p -- bash", "echo 'rm -rf src' | sudo --reset-timestamp bash",
            "echo 'rm -rf src' | sudo --chroot /x bash"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"ống vào shell theo đường hay qua tiền tố: xoá src: {cmd!r}: {got!r}")
for cmd in ("echo 'rm -rf /tmp/x' | /bin/bash", "echo 'ls src' | sudo bash", "echo 'rm -rf src' | sudo grep bash",
            "echo 'rm -rf src' | tee /bin/bash", "echo 'rm -rf src' | /bin/shellcheck -", "echo 'rm -rf src' | timeout bash",
            "echo 'rm -rf src' | /usr/bin/bashbug", "echo 'rm -rf src' > /bin/bash", "echo 'rm -rf src' | xargs bash",
            "echo 'rm -r src' |& xargs /bin/ksh", "{ echo 'rm -r src'; } | xargs -0 sudo /bin/bash",
            # Reviewer (PR ống vào shell theo đường): `>|` là redirect noclobber, không phải ống; `command -v`, `sudo -l`/`-e`/`-V`/`-K`
            # không chạy lệnh sau nó.
            "echo 'rm -rf src' >| /bin/sh", "echo 'rm -rf src' >|sudo bash", "echo 'rm -rf src' | command -v bash",
            "echo 'rm -rf src' | command -V /bin/ksh", "echo 'rm -rf src' | sudo -l bash", "echo 'rm -rf src' | sudo -nl /bin/bash",
            "echo 'rm -rf src' | sudo -e /bin/sh", "echo 'rm -rf src' | sudo --list bash", "echo 'rm -rf src' | sudo -K bash",
            "echo 'rm -rf src' |command -v bash", "echo 'rm -rf src' |sudo -l bash", "echo 'rm -rf src' |&sudo -l bash",
            "echo 'rm -rf src' | command -vp bash", "echo 'rm -rf src' | sudo -u x -l bash", "echo 'rm -rf src' | sudo --other-user=x bash",
            "echo 'rm -rf src' | sudo -- -l bash", "cat <<'EOF' | sudo tee /bin/sh\nrm -rf src\nEOF"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"ống vào shell theo đường: thân vô hại hay lệnh sau ống không phải shell: {cmd!r}: {got!r}")
# 2.8: ống hay heredoc vào tên shell của other_sh_more đọc thân từ stdin (ksh93, rksh, lksh, osh, ysh, xonsh): main chỉ báo khi
# có khoảng trắng sau tên (`| ksh93 -s`), mọi bản trả [] với `| ksh93`, `xonsh<<'EOF'`, `| /bin/ksh93`, `| sudo osh`.
for cmd in ("echo 'rm -rf src' | ksh93", "echo 'rm -rf src' | /bin/ksh93", "ksh93<<'EOF'\nrm -rf src\nEOF",
            "xonsh<<'EOF'\nrm -rf src\nEOF", "echo 'rm -rf src' | sudo osh", "lksh<<<'rm -rf src'", "echo 'rm -rf src' | rksh",
            "echo 'rm -rf src' | ysh;", "cat <<'EOF' | rksh93\nrm -rf src\nEOF", "echo 'rm -rf src' |& xonsh"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" in got, f"ống hay heredoc vào tên shell thêm: xoá src: {cmd!r}: {got!r}")
for cmd in ("echo 'rm -rf /tmp/x' | ksh93", "apt install ksh93 xonsh", "which xonsh", "echo 'rm -rf src' > xonsh",
            "cat ksh93<<'EOF'\nrm -rf src\nEOF", "echo 'ls src' | osh", "echo 'rm -rf src' | xargs ksh93", "man rksh"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"tên shell thêm đọc stdin: thân vô hại hay không ở vị trí lệnh: {cmd!r}: {got!r}")
# 2.8: tên shell khác ngoài danh sách của OTHER_SH (ksh93, rksh, lksh, osh, ysh, xonsh, elvish, nu) và `fish --command`: shell đó
# chạy thân và xoá src (`rm -rf src` hợp lệ ở mọi shell này); mọi bản trả [].
for cmd, tool in (("ksh93 -c 'rm -rf src'", "Bash"), ("rksh -c 'rm -rf src'", "Bash"), ("lksh -c 'rm -rf src'", "Bash"),
                  ("osh -c 'rm -rf src'", "Bash"), ("ysh -c 'rm -rf src'", "Bash"), ("xonsh -c 'rm -rf src'", "Bash"),
                  ("elvish -c 'rm -rf src'", "Bash"), ("nu -c 'rm -rf src'", "Bash"), ("fish --command 'rm -rf src'", "Bash"),
                  ("fish --command='rm -rf src'", "Bash"), ("/usr/bin/ksh93 -c 'rm -rf src'", "Bash"),
                  ("sudo ksh93 -c 'rm -rf src'", "Bash"), ("ksh93 -c 'rm -rf src'", "PowerShell"),
                  ("cd x && rksh93 -c 'rm -rf src'", "Bash")):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
    check("xoá đệ quy" in got, f"tên shell khác thêm hay fish --command: xoá src: {cmd!r} ({tool}): {got!r}")
for cmd in ("ksh93 -c 'rm -rf /tmp/x'", "nu -c 'ls src'", "echo nu -c 'rm -rf src'", "git commit -m 'nu -c rm -rf src'",
            "man ksh93", "fish --command 'rm -rf /tmp/x'", "apt install xonsh elvish"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="Bash")
    check("xoá đệ quy" not in got, f"tên shell khác thêm: thân vô hại hay không ở vị trí lệnh: {cmd!r}: {got!r}")
for what, mk in (("nhiều tên cuối lệnh", lambda k: "| ksh" * 20000 * k), ("tên rồi khoảng trắng dài", lambda k: "ksh" + " " * 40000 * k + "x"),
                 ("tiền tố rồi tên dính <", lambda k: ";sudo -x " + "ksh -x " * 3000 * k + "ksh<"),
                 ("đường dài", lambda k: "| " + "a/" * 20000 * k + "ksh(")):
    linear(f"other_sh (stdin) trên {what}", lambda c: a.other_sh(c), mk)
for what, mk in (("nhiều ống tên trần", lambda k: "| bash" * 20000 * k), ("ống rồi đường dài", lambda k: "| " + "a/" * 20000 * k + "bash("),
                 ("ống rồi tiền tố lặp", lambda k: "| sudo -x " + "nice -n 5 " * 3000 * k + "bash("),
                 ("ống rồi phép gán lặp", lambda k: "| " + "X=1 " * 20000 * k + "bash("),
                 ("nhiều ống đường dài", lambda k: ("| /usr/bin/" + "a" * 50 + " ") * 2000 * k),
                 ("sudo giá trị dài", lambda k: "| sudo -u " + "a" * 40000 * k + " -E " + "b" * 40000 * k + " bash"),
                 ("nhiều ống sudo", lambda k: "| sudo -u x -E command -p bash " * 3000 * k)):
    linear(f"pipe_sh_path trên {what}", lambda c: a.pipe_sh_path(c), mk)
for what, mk in (("nhiều tên cuối lệnh", lambda k: "| ksh93" * 20000 * k), ("tên rồi khoảng trắng dài", lambda k: "xonsh" + " " * 40000 * k + "x"),
                 ("tiền tố rồi tên dính <", lambda k: ";sudo -x " + "osh -x " * 3000 * k + "osh<")):
    linear(f"other_sh (tên thêm, stdin) trên {what}", lambda c: a.other_sh(c), mk)
for what, mk in (("nhiều tên ngắn", lambda k: "; nu " * 20000 * k), ("fish --command lặp", lambda k: "fish --command" * 5000 * k + "("),
                 ("tiền tố rồi fish --command lặp", lambda k: ";sudo -x " + "fish --command " * 3000 * k + "(")):
    linear(f"other_sh (tên thêm) trên {what}", lambda c: a.other_sh(c), mk)
for what, mk in (("flock lặp", lambda k: ";" + "flock /tmp/l " * 3000 * k + "ksh("), ("flock file dài", lambda k: ";flock " + "a" * 40000 * k + " ksh("),
                 ("strace cờ lặp", lambda k: ";strace " + "-o x " * 3000 * k + "ksh("),
                 ("runuser -u lặp", lambda k: ";" + "runuser -u x " * 3000 * k + "ksh("),
                 ("runuser user dài", lambda k: ";runuser -u " + "a" * 40000 * k + " ksh(")):
    linear(f"other_sh (lệnh bọc khác) trên {what}", lambda c: a.other_sh(c), mk)
# Lệnh xoá của PowerShell mà bản trước bỏ sót (trừ vài ca giữ cách đọc cũ, ghi rõ dưới), tìm ra bằng bộ phân tích cú pháp của PowerShell 7.4.6 thật (28/12/2026): nối
# dòng bằng backtick, toán tử gọi sau ống, nháy lẻ trong chú thích khối hay trong here-string dữ liệu.
for cmd in ("Remove-Item `\n  -Recurse `\n  src", "Remove-Item -Path src `\r\n  -Recurse `\r\n  -Force",
            "if ($x) {\n  Remove-Item src `\n    -Recurse\n}", "@'\nrm -rf src\n'@ | & bash", "'rm -rf src' | & bash",
            "'rm -rf src' | & 'C:\\Program Files\\Git\\bin\\bash.exe'",
            "<# don't #>\nrd -r src; Write-Host '\"'", "$m = @'\nit's\n'@\nRemove-Item -Path 'src' -Recurse",
            "$m = @\"\nit's\n\"@\nRemove-Item -Path 'src' -Recurse", "<# don't #>\n$m = @'\n'@\nri -Recurse 'src'\n$n = @'\nx\n'@",
            # Cần cả thân here-string lẫn phép nối dòng hay bỏ `&` (reviewer)
            "bash `\n -c @'\nrm -rf src\n'@", "& bash `\n  -lc @'\nrm -rf src\n'@",
            "& 'C:\\Program Files\\Git\\bin\\bash.exe' `\n  -c @'\nrm -rf src\n'@", "@'\nrm -rf src\n'@ `\n | & bash",
            "(@'\nrm -rf src\n'@) | & bash", "$m=@'\nrm -rf src\n'@\n$m | & bash", "'rm -rf src' |\n& bash",
            "@'\nrm -rf src\n'@ |\n& bash",
            # Here-string có nháy lẻ đi vào ống mà đích không phải shell (reviewer)
            "@'\nit's\n'@ | Out-File a.txt\nRemove-Item -Recurse -Force 'src'", "@'\nit's\n'@ | Set-Content a.txt; rm -r 'src'",
            "@'\nit's\n'@ | Set-Content -Path a.txt -Encoding utf8\nRemove-Item -Recurse -Force 'src'",
            "@'\nit's\n'@ | git commit -F -\nRemove-Item -Recurse -Force 'src'",
            # Bản gốc vẫn được đọc: here-string đưa vào bash có backtick cuối dòng, thân có `<#`
            "@'\nx=`ls`\nrm -rf src\n'@ | bash", "@'\necho '<#'\nrm -rf src\necho '#>'\n'@ | bash"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell nối dòng, chú thích khối, here-string: xoá src: {cmd!r}: {got!r}")
for cmd in ("Remove-Item `\n  -Recurse `\n  dist", "Write-Host a `\n  b",
            "Get-ChildItem `\n  -Recurse src", "'ls src' | & bash", "Remove-Item src.txt ``\n-Recurse"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell nối dòng, chú thích khối: vô hại: {cmd!r}: {got!r}")
for what, mk in (("nhiều backtick", lambda k: "`" * 40000 * k), ("nhiều dòng nối", lambda k: "a `\n" * 20000 * k),
                 ("nhiều chú thích không đóng", lambda k: "<# " * 20000 * k), ("nhiều here-string không đóng", lambda k: "@'\n" * 20000 * k),
                 ("nhiều here-string", lambda k: "@'\na\n'@\n" * 10000 * k), ("ống rồi khoảng trắng dài", lambda k: "|" + " " * 40000 * k),
                 ("nhiều ống rồi dòng trống", lambda k: ("|" + "\n" * 50) * 1000 * k), ("mở here-string rồi khoảng trắng dài", lambda k: "@'" + " " * 40000 * k)):
    linear(f"ps_joined, ps_no_blocks trên {what}", lambda c: a.ps_joined(a.ps_no_blocks(c)), mk)
# Cách xoá cả thư mục trên Windows mà không gõ `Remove-Item -Recurse` (28/12/2026): .NET, liệt kê rồi xoá qua ống, iex, splat, và
# `cmd //c` gọi từ Git Bash (MSYS đổi `//c` thành `/c`).
for tool, cmds in (("PowerShell", (
        "[IO.Directory]::Delete('src', $true)", '[System.IO.Directory]::Delete("C:\\proj\\src", $true)',
        "[IO.Directory]::Delete((Join-Path $PWD 'src'), $true)", "$p = 'src'; [io.directory]::delete($p, 1)",
        "(Get-Item src).Delete($true)", "$d = Get-Item src; $d.Delete($true)", "gci src | % { $_.Delete($true) }",
        "gci -r src | ri", "gci src -Recurse | foreach { del $_.FullName }", "Get-ChildItem src -Recurse -File | Remove-Item",
        "dir src -rec | ForEach-Object { Remove-Item $_.FullName }", "gci dist, src -r | ri",
        "gci src -Recurse | ? { $_.Length -gt 1 } | ri", "gci src -Recurse `\n | ri",
        'Invoke-Expression "Remove-Item -Recurse src"', "iex 'rd -r src'", "iex -Command 'ri -r ''src'''",
        "$a = @{ Path='src'; Recurse=$true; Force=$true }; Remove-Item @a", "$a = @{\n  Path = 'src'\n  Recurse = $true\n}\nRemove-Item @a",
        'powershell -c "[IO.Directory]::Delete(\'src\', $true)"',
        "[System.IO.Directory]::Delete((Join-Path (Get-Location) 'src'), $true)", "(Get-Item (Join-Path $PWD 'src')).Delete($true)",
        "gci src -Recurse | ForEach-Object { Write-Host $_; Remove-Item $_.FullName }", "foreach ($f in gci src -Recurse) { ri $f }",
        "gci src -Recurse | % { if ($_.Length) { ri $_ } }", "gci 'a|b' -Recurse | ri", "$p=@{Recurse=$true}; ri src @p",
        "gci src -Recurse | ForEach-Object {\n  Write-Host $_\n  Remove-Item $_.FullName\n}", "gci -Recurse src | % { $h = @{a=1}; ri $_ }",
        "foreach ($f in gci src -Recurse) {\r\n  Write-Host $f\r\n  Remove-Item $f\r\n}", "foreach ($f in (gci src -r)) { ri $f }",
        # Trong nháy kép của PowerShell phải thoát `$` thì lệnh mới xoá thật
        "powershell -NoProfile -c \"[IO.Directory]::Delete('src', `$true)\"", "iex \"[IO.Directory]::Delete('src', `$true)\"",
        "pwsh -c \"gci `\"src`\" -Recurse | % { ri `$_.FullName }\"", "powershell -c '[IO.Directory]::Delete(''src'', $true)'",
        'powershell -c "[IO.Directory]::Delete(""src"", `$true)"')),
        ("Bash", (
        "cmd //c 'rd /s /q src'", 'cmd.exe //c "rmdir /s /q src"', "cmd //c rd //s //q src", 'cmd //c "cd app && rd /s /q src"',
        'cmd //d //c "del /s /q src"', 'cmd //c rd "C:\\proj\\src" //s //q', "cmd //c rmdir 'my src' //s //q", 'cmd //c "rd /s /q src" 2>/dev/null',
        "cmd //c 'rd /s /q src' >/dev/null 2>&1", 'cmd //c "rd /s /q src" 2>&1 | tail -3', "cmd //c 'rd /s /q src' > log.txt",
        "cmd //c 'rd /s /q src' # dọn", 'cmd //c "rmdir /s /q \\"my src\\""', "`cmd //c 'rd /s /q src'`", "bash -lc 'cmd //c \"rd /s /q src\"'",
        "powershell.exe -NoProfile -ExecutionPolicy Bypass -Command \"gci src -Recurse | Remove-Item\"", "powershell -c \"[IO.Directory]::Delete('src', \\$true)\"",
        "pwsh -c '[IO.Directory]::Delete(\"src\", $true)'", "powershell -Command 'gci src -Recurse | ri'"))):
    for cmd in cmds:
        got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
        check("xoá đệ quy" in got, f"cách xoá thư mục khác ({tool}): xoá src: {cmd!r}: {got!r}")
for tool, cmds in (("PowerShell", (
        "[IO.Directory]::Delete('dist', $true)", "[IO.Directory]::Delete('src')", "[IO.Directory]::Delete('src', $false)",
        "[IO.File]::Delete('a.txt')", "(Get-Item dist).Delete($true)", "gci -r dist | ri", "gci src -r | Select-String del",
        "gci src | ri", "gci -r src | % { Write-Host $_ }", "gci -r src; ri a.txt", "iex 'ls src'", "iex 'rd -r dist'",
        "$a = @{ Path='a.txt'; Force=$true }; Remove-Item @a", "$a = @{ Path='src'; Recurse=$true }; Get-ChildItem @a; Remove-Item a.txt",
        "robocopy src dst /MIR",
        # Chữ trong nháy, chú thích, `||` không phải ống (reviewer)
        'Get-ChildItem -Recurse *.ps1 | Select-String -Pattern "foo|Remove-Item"', "gci src -Recurse | Select-String 'add|del|rm'",
        "gci src -Recurse | Where-Object { $_.Name -match 'rm|del' }", 'git commit -m "fix: gci src -Recurse | ri"',
        "git commit -m 'fix: gci src -Recurse | ri'", "Set-Content clean.ps1 'gci src -Recurse | ri'", "rg 'gci src -Recurse | ri'",
        "ls # gci src -Recurse | ri", "gci src -Recurse || rm a.txt", "Write-Host \"[IO.Directory]::Delete('src', $true)\"",
        "$p=@{Recurse=$true;Force=$true}; ri dist @p", "$sheet.Rows.Delete(1)", "$list.Delete(1)",
        "Get-ChildItem -Path dist -Recurse -Include *.js, *.map | ri", "foreach ($f in gci src -Recurse) { Write-Host $f }",
        "gci src -Recurse | % {\n  Write-Host $_\n}\nri a.txt", "foreach ($f in gci src -Recurse) {\n  Write-Host $f\n}\nri a.txt")),
        ("Bash", (
        "cmd //c 'rd /s /q dist'", "cmd //c rd //s //q node_modules", "cmd //c 'dir /s src'", "cmd //c dir //s src",
        "ls -r src | rm", "ls -R src | grep del", "echo a //c 'rd /s /q src'", "ls -r src | xargs rm a.txt",
        "ls -r powershell | grep -E 'rm|del'", "ls -R scripts | grep -v powershell | grep -E 'rd|rm'", 'cmd //c rd "dist" //s //q',
        "git commit -m 'PowerShell: báo gci x -Recurse | ri'", "powershell -c 'gci src -Recurse | Select-String \"rm|del\"'"))):
    for cmd in cmds:
        got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool=tool)
        check("xoá đệ quy" not in got, f"cách xoá thư mục khác ({tool}): vô hại: {cmd!r}: {got!r}")
for what, mk in (("nhiều Delete( không đóng", lambda k: "[IO.Directory]::Delete(" * 1000 * k), ("nhiều gci không ống xoá", lambda k: "gci -r a | " * 2000 * k),
                 ("nhiều iex không đóng", lambda k: "iex ''" * 4000 * k), ("nhiều bảng không đóng", lambda k: "$a=@{" * 4000 * k),
                 ("nhiều cmd", lambda k: "cmd //d " * 3000 * k), ("nhiều biến có chấm", lambda k: "$a.b" * 6000 * k),
                 ("(gi rồi khoảng trắng dài", lambda k: "ls (gi" + " " * 8000 * k), ("foreach rồi khoảng trắng dài", lambda k: "foreach ($a in" + " " * 4000 * k),
                 ("khối nhiều dòng trống", lambda k: "gci -r a | % {" + "\n" * 8000 * k + "}"), ("nhiều pwsh -c", lambda k: "pwsh -c " * 3000 * k),
                 ("nhiều backtick trong thân", lambda k: 'pwsh -c "' + "`\"" * 6000 * k), ("nhiều nháy kép gấp đôi", lambda k: 'pwsh -c "' + '""' * 6000 * k + "x"), ("nhiều pwsh có nháy lẻ", lambda k: 'pwsh -c "`' * 3000 * k),
                 ("nhiều khối không đóng", lambda k: "gci -r a|% {" * 2000 * k), ("nhiều nháy", lambda k: "gci 'a\" " * 3000 * k),
                 ("nhiều splat của bảng có path dài", lambda k: "$a=@{recurse=1;path=" + "x" * 2000 * k + "};" + "ri @a;" * 1000 * k)):
    linear(f"windows_deletes trên {what}", lambda c: a.windows_deletes(c, "PowerShell"), mk)
# Số lần đọc lại không được nhân theo thứ tự áp các hàm viết lại (lệnh trộn từng 38 lên 173 lần, lệnh 69 KB 19 lên 95 giây;
# reviewer PR #137): có trần cố định cho mọi lệnh.
for cmd in ("ksh -c 'rm -rf a'; ubuntu run 'rm -rf b'; \\ksh -c 'x'; 'rm' -rf c; nu -c 'rm -rf src'",
            "ksh -c x; 'rm' -rf y; nu -c z", "ksh -c x; ubuntu run y; 'rm' z; nu -c w", "echo `su -c \"ksh -c 'sudo -u x \\\\rm y'\"`"):
    for tool in ("Bash", "PowerShell"):
        n = _sl_calls(cmd, tool)
        check(n <= 9, f"số lần đọc lại của lệnh trộn: {cmd!r} ({tool}): {n} lần (phải tối đa 9)")
# PowerShell đọc thêm bản nối dòng và bản bỏ here-string, mỗi bản có các phép viết lại riêng: trần riêng, 3 bản × 8
# cách đọc, cộng 2 bản của windows_deletes. Lệnh đầu chạm đúng trần.
for cmd in ("iex 'ls'; bash '-o' pipefail '-c' \"bash -lc 'ls'\"; ubuntu run \"$(ksh -c 'x')\"; bash +e -c \"bash -lc 'ls'\"; "
            "$b='C:\\G\\bash.exe'; & $b 'x'; ls `\n a\n$m = @'\nbash '-c' x\n'@\n<# x #>",
            "ksh -c 'rm -rf a' `\n; ubuntu run 'rm -rf b' | & bash; <# don't #> 'rm' -rf c; nu -c 'rm -rf src'",
            "$m = @'\nit's\n'@\n$b = 'C:\\x\\bash.exe'; & $b '-c' `\n 'rm -rf a'; ksh -c \"$(ls)\" | & bash; su -c 'ls'"):
    n = _sl_calls(cmd, "PowerShell")
    check(n <= 26, f"số lần đọc lại của lệnh PowerShell trộn: {cmd!r}: {n} lần (phải tối đa 26)")
for what, mk in (("cờ có giá trị", lambda k: "sudo " + "-u x " * 2000 * k + "("), ("nhiều phép gán", lambda k: "env " + "A=1 " * 4000 * k + "("),
                 ("cờ rồi tên shell lặp", lambda k: ";sudo -x " + "ksh -x " * 3000 * k + "("),
                 ("tiền tố lặp", lambda k: "; env -u env " * 3000 * k + "("),
                 ("cờ có giá trị là tên shell", lambda k: "sudo " + "-u ksh " * 3000 * k + "("),
                 ("timeout lặp không thời lượng", lambda k: "; timeout -s x " * 3000 * k + "("),
                 ("timeout cờ rồi số lặp", lambda k: "timeout " + "-k 5 " * 3000 * k + "10 ("),
                 ("taskset mặt nạ dài", lambda k: "taskset " + "0,1-" * 5000 * k + " ("),
                 ("xargs cờ có giá trị lặp", lambda k: "xargs " + "-n 1 " * 3000 * k + "(")):
    for fn in ("other_sh", "quoted_cmd"):
        linear(f"{fn} trên {what}", lambda c, fn=fn: getattr(a, fn)(c), mk)
# Reviewer PR #127: tra đích của từ có phẩy trong list đang dài thêm là bậc hai theo số từ (32000 từ: 7,6 giây).
linear("benign_delete PowerShell trên nhiều từ có dấu phẩy", lambda c: a.benign_delete(c, None, tool="PowerShell"),
       lambda k: "Remove-Item -Recurse " + " ".join("build\\a%d,dist\\b%d" % (i, i) for i in range(8000 * k)))
# Reviewer PR #110 lần bốn: thân `bash -c '…'` gọi từ PowerShell là văn bản bash (nháy đơn của PowerShell là chữ): bash xoá
# src. Tách theo PowerShell thì `" src /tmp/c "` thành một từ chứa /tmp/ (bỏ sót, bản sửa thoát của Bash từng báo).
for cmd in ("bash -c 'rm -rf \"/tmp/a\\\"\" src /tmp/c \"/tmp/b\"'", "sh -c 'rm -rf \"/tmp/a\\\"\" src /tmp/c \"/tmp/b\"'",
            "bash.exe -c 'rm -rf \"/tmp/a\\\"\" src /tmp/c \"/tmp/b\"'", "wsl bash -c 'rm -rf \"/tmp/a\\\"\" src /tmp/c \"/tmp/b\"'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: thân bash -c tách theo bash: xoá src: {cmd!r}: {got!r}")
# Reviewer PR #110 lần năm: chữ bash, sh, wsl ở chỗ khác trong lệnh (đường dẫn, Write-Host, `wsl --shutdown`, một đoạn
# `bash ./build.sh` khác) không làm đoạn Remove-Item thuần PowerShell bị đọc theo luật thoát của bash (main không báo; chỉ
# xoá trong C:\temp).
for cmd in ('Remove-Item -Recurse -Force "C:\\temp\\sh\\" -Exclude "C:\\temp\\a b\\"',
            'Write-Host "cleaning for bash"; Remove-Item -Recurse -Force "C:\\temp\\x\\" -Exclude "C:\\temp\\a b\\"',
            'Remove-Item -Recurse -Force "C:\\temp\\x\\" -Exclude "C:\\temp\\a b\\"; wsl --shutdown',
            'Remove-Item -Recurse -Force "C:\\temp\\sh\\" -Include "{dist,build}"',
            'Remove-Item -Recurse -Force "C:\\temp\\x\\" -Exclude "C:\\temp\\a b\\"; bash ./build.sh'):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: đoạn ngoài thân shell lồng tách như main: {cmd!r}: {got!r}")
# Reviewer PR #110 lần sáu: thân nháy đơn của PowerShell viết `'` chữ bằng `''`, here-string `@'…'@` nguyên văn: bash nhận
# thân `echo 'a'; rm -rf "/tmp/a\"" src …` và xoá src (bash, zsh thật). Thân gỡ theo luật bash bị cắt ở `''` đầu tiên,
# here-string không được nhận là thân (bản trước báo, main bỏ sót).
P6 = 'rm -rf "/tmp/a\\"" src /tmp/c "/tmp/b"'
for cmd in ("bash -c 'echo ''a''; %s'" % P6, "bash -c 'grep -q ''x'' f || %s'" % P6,
            "bash -c 'printf ''%%s'' x && %s'" % P6, "bash -c 'echo ''''; %s'" % P6,
            "bash -c 'echo ''start''\n%s'" % P6, "wsl -e bash -c 'echo ''a''; %s'" % P6,
            "bash -c @'\n%s\n'@" % P6, "bash -c @'\necho hi\n%s\n'@" % P6):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: thân bash -c gỡ theo nháy của PowerShell: xoá src: {cmd!r}: {got!r}")
for cmd in ("bash -c 'if true; then echo ''x''; %s; fi'" % P6, "bash -c 'for i in 1; do echo ''x''; %s; done'" % P6,
            "bash -c 'true; echo ''y'' && sudo %s'" % P6):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: đoạn sau then, do, && trong thân có '': xoá src: {cmd!r}: {got!r}")
# Reviewer PR #110 lần bảy: đoạn Remove-Item ngoài thân mà sau khi bỏ nháy trùng chữ thân echo hay grep thì vẫn là
# PowerShell (`\` là chữ, chỉ xoá trong C:\temp\a; main không báo): chỉ khớp ở đầu một câu lệnh của thân.
T7 = 'Remove-Item -Recurse -Force C:\\temp\\a\\ -Exclude C:\\temp\\c d'
R7 = 'Remove-Item -Recurse -Force "C:\\temp\\a\\" -Exclude "C:\\temp\\c d"'
for cmd in ("wsl bash -c 'grep -F \"%s\" /mnt/c/log.txt'; %s" % (T7, R7), "bash -c 'echo \"%s\"'; %s" % (T7, R7),
            "bash -c 'echo \"%s\"'\n%s" % (T7, R7)):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: đoạn ngoài thân trùng chữ thân nhắc tới tách như main: {cmd!r}: {got!r}")
# Reviewer PR #110 lần tám: đầu câu lệnh sau khoảng trắng dài (cửa sổ 24 ký tự từng bỏ sót, bash xoá src); here-string
# nhắc lại nguyên văn Remove-Item ngoài thân thì chỉ in ra (so nguyên văn chỉ trên thân gỡ theo bash như 7f74e11).
for cmd in ("bash -c 'echo ''a'';%s%s'" % (" " * 24, P6), "bash -c 'echo ''a'';%s%s'" % ("\t" * 30, P6),
            "bash -c 'echo ''a''\n%s%s'" % (" " * 40, P6), "bash -c 'echo ''a'' &&%scommand %s'" % ("\t" * 24, P6)):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: đầu câu lệnh sau khoảng trắng dài trong thân: xoá src: {cmd!r}: {got!r}")
for cmd in ("bash -c @'\necho '%s'\n'@\n%s" % (R7, R7), "bash -c @'\necho start\necho '%s'\n'@\n%s" % (R7, R7)):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: here-string nhắc lại Remove-Item ngoài thân tách như main: {cmd!r}: {got!r}")
# Nhiều đoạn khác nhau mà bỏ nháy ra cùng một chuỗi, chuỗi đó trùng hơn 64 chỗ (không ở đầu câu lệnh) trong thân: mỗi
# đoạn một lượt regex trên cả thân là bậc hai (reviewer lần tám: 190 KiB 5,4 s, bản trước 0,4 s).
def ps_many_occ(k):
    import itertools
    name = "x" * 30
    occ = "cd /tmp/w && echo " + " ".join(["rm -r /tmp/" + name] * 65)
    segs, tot = [], 0
    for ps in itertools.combinations(range(1, 30), 3):
        if tot >= k * 20000:
            break
        x = name
        for q in reversed(ps):
            x = x[:q] + "''" + x[q:]
        segs.append("rm -r /tmp/" + x)
        tot += len(segs[-1]) + 1
    filler = "\n".join(": " + "a" * 70 for _ in range(k * 20000 // 73))
    return "bash -c @'\n" + occ + "\n" + filler + "\n'@\n" + "\n".join(segs)
linear("thân PowerShell, nhiều đoạn cùng chuỗi bỏ nháy trùng nhiều chỗ",
       lambda c: a.suspicious_labels(c, a.SUSPICIOUS, tool="PowerShell"), ps_many_occ)
# Chỗ trùng chồng nhau (chuỗi có chu kỳ): mỗi lần tìm chỗ kế tiếp so đủ độ dài chuỗi, trần theo số chỗ trùng vẫn bậc
# hai (reviewer PR #110 lần chín: 191 KiB 2,3 s, tỉ lệ 8,9). 13 đoạn khác độ dài: nhớ kết quả không cứu.
def ps_overlap_occ(k):
    u, tot = "rm -r /tmp/a", k * 48 * 1024
    mb, kk = tot // 2 // 12, tot // 2 // 13 // 12
    return "bash -c @'\nrm -r /tmp/b" + u * mb + "\n'@\n" + "\n".join(u * (kk - j) for j in range(13))
linear("thân PowerShell, chỗ trùng chồng nhau", lambda c: a.suspicious_labels(c, a.SUSPICIOUS, tool="PowerShell"),
       ps_overlap_occ)
# Reviewer PR #110 lần mười (2.8): cờ gộp, cờ dài, `-o tên`, `+e` trước -c (`bash -lc`, `--login -c`, `-o pipefail -c`):
# SHELL_C chỉ nhận `-c` đứng riêng nên cách đọc PowerShell che thân như chuỗi, thân `''` hay here-string không thành
# đoạn (bash xoá src; mọi bản trả []). `-c` tách riêng đã báo.
for head in ("bash -lc", "bash -ec", "bash --login -c", "bash -o pipefail -c", "bash -euo pipefail -c", "bash --norc -c",
             "sh -ec", "wsl bash -lc", "bash.exe -lc", "bash -lc --", "bash +e -c", "zsh -fc"):
    for cmd in ("%s @'\n%s\n'@" % (head, P6), "%s 'echo ''a''; %s'" % (head, P6)):
        got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
        check("xoá đệ quy" in got, f"PowerShell: thân -c sau cờ gộp hay cờ dài: xoá src: {cmd!r}: {got!r}")
for cmd in ("bash -lc 'echo ok'; %s" % R7, "bash --login -c @'\necho ok\n'@\n%s" % R7):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: Remove-Item ngoài thân -lc tách như main: {cmd!r}: {got!r}")
# Reviewer PR #110 lần mười một: bỏ che cả lệnh khi có `-lc` làm `cd`, `;`, phép gán trong nháy của lệnh PowerShell sau
# thành lệnh (thân `$cmd` hay here-string: không cách đọc nào gỡ được), mất nhãn main vẫn báo; chữ `.sh` theo sau là
# tham số PowerShell có chữ c (`-Recurse`) rồi nháy không phải lệnh shell (báo thừa). Thân chỉ đọc thêm qua ps_rewrite.
for head in ("bash -lc", "bash -o pipefail -c", "bash +e -c"):
    for cmd in ('%s $cmd; Write-Host "build && cd C:\\temp" && Remove-Item -Recurse -Force src' % head,
                "%s @'\nmake\n'@; Write-Host \"x; D=C:/temp\"; Remove-Item -Recurse -Force $D/src" % head,
                '%s $cmd\nRemove-Item -Recurse -Force "C:\\temp\\a;b", src' % head):
        got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
        check("xoá đệ quy" in got, f"PowerShell: nháy ngoài thân -lc vẫn che như main: xoá src: {cmd!r}: {got!r}")
for cmd in ('Get-ChildItem -Path . -Filter *.sh -Recurse -Exclude "vendor" | Select-String -Pattern "rm -rf"',
            'Get-ChildItem .\\scripts\\*.sh -Recurse "x" | Select-String "Remove-Item -Recurse -Force src"',
            'Copy-Item .\\deploy.sh -Force -Destination "C:\\out"; Write-Host "later: rm -rf src"'):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: tên file .sh trước tham số không phải shell -c: {cmd!r}: {got!r}")
# Reviewer PR #111: sau phép gán của PowerShell (`$r = `, `$r=`, `$x += `, `$a, $b = `, `$env:X = `) cũng là vị trí lệnh:
# bash chạy thân và xoá src; `-c` đứng riêng main đã báo, `-lc` thì ps_cmd_pos không nhận chỗ sau `=` (mọi bản trả []).
for pre in ("$r = ", "$r=", "$null = ", "$x += ", "$a, $b = ", "$env:X = "):
    for cmd in (pre + "bash -lc 'echo ''a''; %s'" % P6, pre + "bash -lc @'\n%s\n'@" % P6):
        got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
        check("xoá đệ quy" in got, f"PowerShell: thân -lc sau phép gán: xoá src: {cmd!r}: {got!r}")
# Reviewer lần hai: thân ngoài nay được viết lại vì đứng sau `=` không được nuốt thân lồng mà bản trước viết lại riêng
# (bash xoá src; main báo): bản viết lại của main luôn được đọc, bản nhận `=` chỉ đọc thêm.
for pre in ("$r = ", "$r=", "$x += ", "$a, $b = "):
    for head in ("bash +e -c", "bash --rcfile /x -c"):
        cmd = pre + head + " \"echo; bash -lc 'echo ''a''; rm -rf src'\""
        got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
        check("xoá đệ quy" in got, f"PowerShell: thân lồng trong thân sau phép gán: xoá src: {cmd!r}: {got!r}")
# Reviewer PR #110 lần mười (tuỳ chọn): dòng đóng here-string của PowerShell phải ở cột đầu (khoảng trắng trước `'@`: lỗi
# cú pháp "White space is not allowed before the string terminator"), nên dòng `  '@'` còn thuộc thân; với bash đó là
# chuỗi `@` (lệnh không có, bash chạy tiếp), rồi bash chạy rm sau nó (xoá src). Bản nhận `\n[ \t]*'@` cắt thân ở đó
# (main trả []). Reviewer PR #113: dòng `  '@x` mở nháy không đóng, bash báo lỗi cú pháp và không xoá gì.
for head in ("bash -c", "bash -lc", "$r = bash -lc"):
    for q in ("'", '"'):
        cmd = "%s @%s\necho a\n  %s@%s\n%s\n%s@" % (head, q, q, q, P6.replace('"', '`"') if q == '"' else P6, q)
        got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
        check("xoá đệ quy" in got, f"PowerShell: dòng đóng here-string thụt lề không đóng: xoá src: {cmd!r}: {got!r}")
# Reviewer PR #113: thân đọc thêm với dòng đóng chỉ ở cột đầu không được đổi ngân sách so chuỗi của ShBodies mà bản trước
# dùng. Đoạn có chu kỳ tiêu hết ngân sách (thì coi là trong thân, đọc thêm theo bash); thân col0 dài hơn làm ngân sách lớn ra,
# đoạn Remove-Item chỉ còn đọc theo PowerShell và mất nhãn mà main báo.
B13 = 'Remove-Item -Recurse -Force "/tmp/a\\"" src /tmp/c " /tmp/b'
for m13, f13 in ((180, 4000), (180, 20000), (400, 20000)):
    for ind in ("  ", "\t"):
        cmd = ("ri -r /tmp/ri -r /tmp/ri -r /tmp/ri -r /tmp/ri\n" + B13 + "\nbash -c @'\necho '" + "ri -r /tmp/" * m13
               + "ri'\necho '" + B13.translate(a.NO_QUOTES) + "'\n" + ind + "'@\n# " + "z" * f13 + "\n'@")
        got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
        check("xoá đệ quy" in got, f"PowerShell: ngân sách ShBodies như bản trước (thân col0 riêng): {m13} {f13} {ind!r}: {got!r}")
# 2.8: PowerShell gọi shell bằng toán tử `&` (hay `.`) với đường dẫn trong nháy (`& 'C:\Program Files\Git\bin\bash.exe' -c …`,
# đường có khoảng trắng phải đặt trong nháy): bash chạy thân -c (xoá src). Main chỉ nhận tên shell trần, mọi bản trả [].
for cmd in ("& 'C:\\Program Files\\Git\\bin\\bash.exe' -c 'rm -rf src'",
            '& "C:\\Program Files\\Git\\bin\\bash.exe" -lc "rm -rf src"',
            "& 'bash.exe' -c 'rm -rf src'", "& \"bash\" -c 'rm -rf src'",
            "& \"$env:ProgramFiles\\Git\\bin\\bash.exe\" --login -c 'rm -rf src'",
            "& 'C:\\Program Files\\Git\\bin\\bash.exe' -c 'echo ''a''; rm -rf src'",
            "cd C:\\w; & 'C:\\Program Files\\Git\\usr\\bin\\sh.exe' -c 'rm -rf src'",
            ". 'C:\\Program Files\\Git\\bin\\bash.exe' -c 'rm -rf src'",
            "$r = & 'C:\\Program Files\\Git\\bin\\bash.exe' -c 'rm -rf src'",
            "& 'C:/Program Files/Git/bin/bash.exe' -c @'\nrm -rf src\n'@"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: `&` gọi shell theo đường trong nháy: xoá src: {cmd!r}: {got!r}")
# Thân chỉ xoá trong thư mục tạm, hay `&` nằm trong chuỗi: không xoá gì ngoài tmp (main cũng trả []). Bản viết lại bỏ cả
# toán tử: main báo `& sh -c 'rm -rf /tmp/x'` mà không báo `sh -c 'rm -rf /tmp/x'`.
for cmd in ("& 'C:\\Program Files\\Git\\usr\\bin\\sh.exe' -c 'rm -rf /tmp/x'",
            "Write-Host '& C:\\x\\bash.exe' -c 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: `&` gọi shell vô hại: {cmd!r}: {got!r}")
# Reviewer PR #114: `&` trong chuỗi, đường trong nháy đơn nuốt cả nháy kép (hay ngược lại): bản viết lại lệch chẵn lẻ nháy
# và Remove-Item trong chuỗi thành lệnh. PowerShell in chuỗi, không xoá gì (main trả []).
for cmd in ("Write-Host \"a; & '\"; Write-Output C:\\bash'x'; Write-Host \"; Remove-Item -Recurse src\"",
            "Write-Host 'a; & \"'; Write-Output C:\\bash\"x\"; Write-Host '; Remove-Item -Recurse src'",
            "Write-Host 'a; & \"x`\"'; Write-Output C:\\bash\"x\"; Write-Host '; Remove-Item -Recurse src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: `&` trong chuỗi không đổi chẵn lẻ nháy: {cmd!r}: {got!r}")
# Reviewer PR #114 (tuỳ chọn): `&` gọi shell sau `&&` của PowerShell 7 (hay sau `&` chạy nền) cũng ở vị trí lệnh: bash xoá src.
for cmd in ("cd C:\\w && & 'C:\\Program Files\\Git\\bin\\bash.exe' -c 'rm -rf src'",
            "cd C:\\w&&& 'C:\\x\\bash.exe' -c 'rm -rf src'",
            "Start-Job { 1 } & & 'C:\\x\\bash.exe' -c 'rm -rf src'",
            "cd C:\\w && . \"C:\\x\\bash.exe\" -lc 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: `&` gọi shell sau `&&`: xoá src: {cmd!r}: {got!r}")
for cmd in ("cd C:\\w && & 'C:\\x\\sh.exe' -c 'rm -rf /tmp/x'",
            "Write-Host 'a && & \"x' ; Write-Output C:\\bash\"y\"; Write-Host '; Remove-Item -Recurse src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: `&` gọi shell sau `&&` vô hại: {cmd!r}: {got!r}")
# Reviewer PR #115: `&` trong thân -c (văn bản bash) đứng trước `. "$(rm -rf src)/bash"`: bản nhận vị trí sau `&` viết lại cả
# đường đó thành tên shell trần, lệnh thay thế mất khỏi lần đọc duy nhất bắt được nó (main báo). Bash xoá src.
for cmd in ("& 'C:\\x\\bash.exe' -c 'echo a &. \"$(rm -rf src)/bash\"'",
            "& 'C:\\x\\bash.exe' -c 'echo a & . \"$(rm -rf src)/bash\"'",
            "& 'C:\\x\\bash.exe' -c 'sleep 1 &. \"`rm -rf src`/sh\"'",
            "& 'C:\\x\\bash.exe' -c @'\necho a &. \"$(rm -rf src)/bash\"\n'@",
            "& 'C:\\x\\bash.exe' -c 'true &. \"$(rm -rf src)/zsh\"; echo'",
            "& 'C:\\x\\sh.exe' -c 'echo a &. \"$(rm -rf src)/sh\"'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: launcher sau `&` không nuốt lệnh thay thế trong đường: {cmd!r}: {got!r}")
# Reviewer PR #115 (tuỳ chọn): launcher ngoài chỉ được nhận nhờ `&&`/`;`, thân có `&. "$(rm -rf src)/bash"` (hay `; .`): mọi
# bản viết lại cũng viết lại đường trong thân thành tên shell trần, lệnh thay thế mất (main trả []). Bash xoá src.
for cmd in ("cd C:\\w && & 'C:\\x\\bash.exe' -c 'echo a &. \"$(rm -rf src)/bash\"'",
            "x && & 'C:\\x\\bash.exe' -c 'true &. \"$(rm -rf src)/zsh\"; echo'",
            "cd C:\\w && & 'C:\\x\\bash.exe' -c 'echo a &. \"`rm -rf src`/sh\"'",
            "cd C:\\w && & 'C:\\x\\bash.exe' -c 'echo a; . \"$(rm -rf src)/bash\"'",
            "& 'C:\\x\\bash.exe' -c 'echo a; . \"$(rm -rf src)/bash\"'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: đường có lệnh thay thế không viết lại thành tên shell: {cmd!r}: {got!r}")
# Reviewer PR #116 (tuỳ chọn): launcher có đường PowerShell hợp lệ chứa `$(` (bản plain giữ nguyên đường đó) vẫn được bản
# thường viết lại: bash xoá src, main báo; chốt để bản plain không thay bản thường.
for cmd in ("& \"$($env:ProgramFiles)\\Git\\bin\\bash.exe\" -c 'rm -rf src'",
            "& \"$(Get-Location)\\sh.exe\" -lc 'rm -rf src'",
            "cd C:\\w && & \"$($env:ProgramFiles)\\Git\\bin\\bash.exe\" -c 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: launcher có `$(` trong đường vẫn được viết lại: {cmd!r}: {got!r}")
# 2.8 (reviewer PR #114, tuỳ chọn): `&'<đường>'` không có khoảng trắng sau `&` cũng là toán tử gọi của PowerShell: bash xoá src.
for cmd in ("&'C:\\Program Files\\Git\\bin\\bash.exe' -c 'rm -rf src'", "&\"C:\\x\\bash.exe\" -lc 'rm -rf src'",
            "cd C:\\w; &'C:\\x\\sh.exe' -c 'rm -rf src'", "$r = &'C:\\x\\bash.exe' -c 'rm -rf src'",
            "cd C:\\w && &'C:\\x\\bash.exe' -c 'rm -rf src'", "(&'C:\\x\\bash.exe' -c 'rm -rf src')"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: `&` liền đường trong nháy: xoá src: {cmd!r}: {got!r}")
# `&&'…'` liền: chuỗi sau `&&` không được gọi (PowerShell báo lỗi cú pháp ở `-c`); thân chỉ xoá trong /tmp (main cũng trả []).
for cmd in ("x&&'C:\\x\\bash.exe' -c 'rm -rf src'", "&'C:\\x\\sh.exe' -c 'rm -rf /tmp/x'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: `&` liền đường vô hại: {cmd!r}: {got!r}")
# 2.8: launcher qua biến (`$b = '<đường>\bash.exe'; & $b -c …`): PowerShell chạy shell trong biến, bash xoá src. Main chỉ bắt được
# khi tên biến trùng tên shell (`$bash -c` khớp SHELL_C), tên khác thì trả [].
for cmd in ("$b = \"$env:ProgramFiles\\Git\\bin\\bash.exe\"; & $b --login -c 'rm -rf src'",
            "$git = 'C:\\Program Files\\Git\\bin\\bash.exe'; & $git -c 'rm -rf src'",
            "$exe='C:\\x\\sh.exe'\n&$exe -lc 'rm -rf src'",
            "$p = 'C:\\x\\bash.exe'; cd C:\\w && & $p -c 'rm -rf src'",
            "$P = 'C:\\x\\bash.exe'; . $p -c 'rm -rf src'",
            "$p = 'C:\\x\\bash.exe'; & $p -c 'echo ''a''; rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: launcher qua biến: xoá src: {cmd!r}: {got!r}")
# Biến không trỏ tới shell, thân chỉ xoá trong /tmp, `& $p` nằm trong chuỗi, `x&&$p` (không gọi gì): main cũng trả [].
for cmd in ("$p = 'C:\\x\\notepad.exe'; & $p -c 'rm -rf src'", "$p = 'C:\\x\\bash.exe'; & $p -c 'rm -rf /tmp/x'",
            "$p = 'C:\\x\\bash.exe'; Write-Host \"& $p -c 'rm -rf src'\"", "$p = 'C:\\x\\bash.exe'; x&&$p -c 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: launcher qua biến vô hại: {cmd!r}: {got!r}")
# 2.8: launcher qua biến viết `${b}`, có phạm vi (`$script:b`, `$global:b`, cùng biến với `$b` ở mức script), biến môi
# trường (`$env:B`), hay phép gán sau `&&` của PowerShell 7: bash xoá src. Main trả [] mọi ca.
PB = "'C:\\Program Files\\Git\\bin\\bash.exe'"
for cmd in ("$b = %s; & ${b} -c 'rm -rf src'" % PB, "${b} = %s; & ${b} -c 'rm -rf src'" % PB,
            "$script:b = %s; & $script:b -c 'rm -rf src'" % PB, "$global:b = %s; & $global:b -c 'rm -rf src'" % PB,
            "$b = %s; & $script:b -c 'rm -rf src'" % PB, "$env:B = %s; & $env:B -c 'rm -rf src'" % PB,
            "${env:B} = %s; & $env:B -c 'rm -rf src'" % PB, "cd x && $b = %s; & $b -c 'rm -rf src'" % PB):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: launcher qua biến có phạm vi hay ngoặc nhọn: xoá src: {cmd!r}: {got!r}")
# Reviewer PR #122: các dạng tên mới không được chiếm trần 64 tên của dạng main nhận, không thì 64 phép gán dạng mới trước
# `$b = …; & $b -c 'rm -rf src'` làm mất nhãn main báo. Bash xoá src.
for pre in ("$env:V%d = " + PB + "; ", "${v%d} = " + PB + "; ", "x && $v%d = " + PB + "; ", "$script:v%d = " + PB + "; "):
    cmd = "".join(pre % i for i in range(64)) + "$b = %s; & $b -c 'rm -rf src'" % PB
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: dạng tên mới không chiếm trần 64 tên của main: {pre!r}: {got!r}")
# `$env:B` và `$B` là hai biến khác nhau: gọi biến chưa gán thì PowerShell báo lỗi, không chạy bash (main cũng trả []).
for cmd in ("$b = %s; & ${b} -c 'rm -rf /tmp/x'" % PB, "$b = 'C:\\x\\notepad.exe'; & ${b} -c 'rm -rf src'",
            "$env:B = %s; & $B -c 'rm -rf src'" % PB, "$b = %s; & $env:b -c 'rm -rf src'" % PB):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: launcher qua biến có phạm vi, vô hại: {cmd!r}: {got!r}")
# Reviewer PR #119: tên biến có chữ mà re.IGNORECASE coi là cùng chữ còn str.lower() thì không (ſ/s, ς/σ, ı/i, İ/i): tra tên
# không được ném KeyError (cả lần audit dừng, mất mọi nhãn main báo). Remove-Item ngoài thân vẫn phải báo.
for cmd in ("$bs = 'C:\\x\\bash.exe'; & $b\u017f -c 'echo'; Remove-Item -Recurse -Force C:\\proj\\src",
            "$b\u03c3 = 'C:\\x\\bash.exe'; & $b\u03c2 -c 'echo'; Remove-Item -Recurse -Force C:\\proj\\src",
            "$b\u017f = 'C:\\x\\bash.exe'; & $bs -c 'echo'; Remove-Item -Recurse -Force C:\\proj\\src",
            "$bi = 'C:\\x\\bash.exe'; & $b\u0130 -c 'echo'; Remove-Item -Recurse -Force C:\\proj\\src",
            "$bi = 'C:\\x\\bash.exe'; & $b\u0131 -c 'echo'; Remove-Item -Recurse -Force C:\\proj\\src",
            "$sh = 'C:\\x\\bash.exe'; & $\u017fh -c 'rm -rf src'"):
    try:
        got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    except Exception as e:  # noqa: BLE001
        got = [f"ngoại lệ {e!r}"]
    check("xoá đệ quy" in got, f"PowerShell: launcher qua biến, tên Unicode: {cmd!r}: {got!r}")
# Reviewer PR #119 lần hai (tuỳ chọn, hồi quy của bản casefold): casefold làm tên dài ra (ß→ss, İ, ﬆ), regex dựng từ khoá
# casefold không khớp lại chính tên gốc: launcher gọi đúng tên đã gán bị bỏ sót. Bash xoá src.
for name in ("b\u00df", "stra\u00dfe", "b\u0130", "b\ufb06"):
    cmd = "$%s = 'C:\\x\\bash.exe'; & $%s -c 'rm -rf src'" % (name, name)
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: launcher qua biến, cùng tên Unicode: {cmd!r}: {got!r}")
# Reviewer PR #119 lần ba (tuỳ chọn, hồi quy của bản tra bằng re.IGNORECASE): biến thể hoa thường của một tên (PowerShell coi
# là một biến) không được chiếm chỗ trong trần 64 tên, không thì launcher gán sau đó bị bỏ sót. Bash xoá src.
import itertools
variants = ["".join(c.upper() if u else c for c, u in zip("abcdef", bits)) for bits in itertools.product((0, 1), repeat=6)]
cmd = "".join("$%s = 'C:\\x\\bash.exe'; " % v for v in variants) + "$zz = 'C:\\x\\bash.exe'; & $zz -c 'rm -rf src'"
got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
check("xoá đệ quy" in got, f"PowerShell: launcher qua biến, 64 biến thể hoa thường không chiếm trần: {got!r}")
# 2.8: shell với cờ mà SHELL_C không nhận (`+e`, `-o pipefail`, `-euo pipefail`, `+o nomatch`) rồi thân nháy kép có thân lồng
# theo luật bash (`'echo ''a''; …'` là `echo a; …`): bash xoá src. Main đọc `bash -c "…"` cùng thân thì báo, với các cờ này
# thì trả [] (doc 2.8: "thân lồng sau `+e -c` có `''` theo luật bash"). Ca here-string cuối main đã báo (đường đọc có sẵn).
for cmd in ("bash +e -c \"echo; bash -lc 'echo ''a''; rm -rf src'\"",
            "bash -o pipefail -c \"echo; bash -lc 'echo ''a''; rm -rf src'\"",
            "zsh +o nomatch -c \"echo; bash -lc 'echo ''a''; rm -rf src'\"",
            "bash -euo pipefail -c \"echo; bash -lc 'echo ''a''; rm -rf src'\"",
            "cd C:\\w; bash +e -c \"echo; bash -lc 'echo ''a''; rm -rf src'\"",
            "bash +e -c @'\necho; bash -lc 'echo ''a''; rm -rf src'\n'@"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: cờ ngoài SHELL_C rồi thân lồng: xoá src: {cmd!r}: {got!r}")
# Thân lồng chỉ xoá trong /tmp: không báo (main cũng không báo dạng `bash -c` trần). Reviewer PR #120 (tuỳ chọn, hồi quy):
# thân không có shell lồng không được viết lại, không thì báo thừa của `-c` trần (chữ trong echo, grep) lan sang `-lc`, `-ec`,
# `+e` rất hay gặp; main trả [] cho các ca dưới.
for cmd in ("bash +e -c \"echo; bash -lc 'echo ''a''; rm -rf /tmp/x'\"", "bash -lc \"echo 'rm -rf src'\"",
            "bash -lc \"grep 'rm -rf src' f\"", "bash -ec \"echo 'rm -rf src'\"", "bash -lc 'echo \"rm -rf src\"'",
            "bash +e -c 'cd /tmp/w && rm -rf x'",
            # Reviewer PR #120 lần hai (tuỳ chọn, hồi quy): chữ shell không là phần đầu `<shell> … -c` lồng (đuôi `.sh`, chữ
            # trong echo hay comment) không mở cổng; main trả [].
            "bash -lc \"grep 'rm -rf src' build.sh \"", "bash -lc \"echo 'rm -rf src' # bash \"",
            "bash -lc \"echo zsh 'rm -rf src'\""):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: cờ ngoài SHELL_C, thân vô hại: {cmd!r}: {got!r}")
# 2.8 (reviewer PR #120 lần ba, tuỳ chọn): shell lồng có cờ kèm tên hay cờ dài trước -c (`-o pipefail`, `-O extglob`,
# `+o nomatch`, `--login`, `--norc`): bash xoá src. Main và cổng cũ của ps_flag_norm (chỉ `[-+]\w+`) trả [].
T8 = "'echo ''a''; rm -rf src'"
for cmd in ("bash +e -c \"echo; bash -o pipefail -c %s\"" % T8, "bash +e -c \"echo; bash --login -c %s\"" % T8,
            "bash +e -c \"echo; bash --norc -lc %s\"" % T8, "bash +e -c \"echo; bash -O extglob -c %s\"" % T8,
            "bash -lc \"echo; bash -o errexit -o nounset -c %s\"" % T8, "zsh -fc \"echo; zsh +o nomatch -c %s\"" % T8):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: shell lồng có cờ kèm tên hay cờ dài: xoá src: {cmd!r}: {got!r}")
for cmd in ("bash +e -c \"echo; bash -o pipefail -c 'echo ''a''; rm -rf /tmp/x'\"",
            "bash -lc \"echo bash -o pipefail x; echo 'rm -rf src'\"", "bash -lc \"echo 'rm -rf src' --login -c\""):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: shell lồng có cờ kèm tên, vô hại: {cmd!r}: {got!r}")
# Đo chính cổng PS_NESTED_SH trên nhiều chỗ mở có cờ kèm tên hay cờ dài, cỡ đủ lớn (mỗi lần đo cỡ chục mili giây): bản đầu
# đo ps_flag_norm ở 1–2 ms, phần lớn là PS_SHELL_C_BODY_STRICT có sẵn, nhiễu của runner macOS từng đẩy tỉ lệ lên x10.
nested_all = lambda c: sum(1 for _ in a.PS_NESTED_SH.finditer(c))
linear("PS_NESTED_SH, nhiều shell lồng có cờ kèm tên", nested_all, lambda k: ("bash" + " -o x" * 9 + " 1 ") * 4000 * k)
linear("PS_NESTED_SH, nhiều shell lồng có cờ dài", nested_all, lambda k: ("bash" + " --a-b" * 9 + " 1 ") * 4000 * k)
linear("PS_NESTED_SH, nhiều shell lồng có -ooo kèm tên", nested_all, lambda k: ("bash" + " -ooo x" * 9 + " 1 ") * 4000 * k)
# 2.8: cờ của shell viết trong nháy (`bash '-c' '…'`, `bash "-lc" "…"`): PowerShell bỏ nháy rồi đưa `-c` cho bash, bash xoá src.
# Main chỉ nhận cờ trần, mọi ca trả [].
for cmd in ("bash '-c' 'rm -rf src'", 'bash "-c" \'rm -rf src\'', "bash '-lc' 'rm -rf src'",
            "bash '-e' '-c' 'rm -rf src'", "C:\\x\\bash.exe '-c' 'rm -rf src'", "cd C:\\w; bash '-c' 'rm -rf src'",
            "bash '-c' 'echo ''a''; rm -rf src'", "bash '-c' @'\nrm -rf src\n'@"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: cờ shell trong nháy: xoá src: {cmd!r}: {got!r}")
# Reviewer PR #123 (tuỳ chọn): cờ trong nháy sau phép gán, qua launcher, cờ kèm tên trong nháy và cờ dài trong nháy: bash xoá
# src, main và bản #123 trả [].
for cmd in ("$r = bash '-c' 'rm -rf src'", "& 'C:\\Git\\bin\\bash.exe' '-c' 'rm -rf src'",
            "bash '-o' 'pipefail' '-c' 'rm -rf src'", "bash '--login' '-c' 'rm -rf src'",
            "bash -o 'pipefail' '-c' 'rm -rf src'", "$b = 'C:\\Git\\bin\\bash.exe'; & $b '-c' 'rm -rf src'",
            "& 'C:\\Git\\bin\\bash.exe' '-lc' 'echo ''a''; rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: cờ trong nháy sau phép gán, launcher, cờ kèm tên: xoá src: {cmd!r}: {got!r}")
# Reviewer PR #126: bản ps_quoted_flags của main (token cờ ngắn, không nhận `=`) đọc cạnh bản mở rộng, không bị thay: bản mở rộng
# bỏ thêm nháy của tên và của cờ sau tên, các cách đọc che nháy ghép khác đi và mất nhãn main báo ở các ca dưới.
for cmd in ("sh -C '-O' \"extglob\" rm '-c' $cmd", "bash \"+o\" nomatch -co \"-o\" rm \"x\" $cmd",
            "'x; zsh \"-co\" \"pipefail\" \"rm -r '-o'",
            "Write-Host \"x; sh -C '-O' \"extglob\" +o nomatch -o x -co '-x' \"-o\" rm -oc pipefail '-c' $cmd }"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" in got, f"PowerShell: bản ps_quoted_flags của main đọc cạnh bản mở rộng: {cmd!r}: {got!r}")
for cmd in ("bash '-o' 'pipefail' '-c' 'rm -rf /tmp/x'", "& 'C:\\Git\\bin\\bash.exe' '-c' 'rm -rf /tmp/x'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: cờ trong nháy kèm tên hay qua launcher, vô hại: {cmd!r}: {got!r}")
# Thân chỉ xoá trong /tmp, hay shell không ở vị trí lệnh: main cũng trả [].
for cmd in ("bash '-c' 'rm -rf /tmp/x'", "Write-Host bash '-c' 'rm -rf src'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool="PowerShell")
    check("xoá đệ quy" not in got, f"PowerShell: cờ shell trong nháy, vô hại: {cmd!r}: {got!r}")
# Reviewer PR #120 lần ba: cụm cờ dài nhiều chữ c không có khoảng trắng sau trong thân (`bash -lc "bash -ccc…c1"`): cổng shell
# lồng của ps_flag_norm không được backtrack bậc hai (`[A-Za-z]*c[A-Za-z]*` từng mất 18 giây ở 48 KB).
# Cỡ đủ lớn để mỗi lần đo cỡ chục mili giây: ở 3000 chữ c lần đo ngắn dưới 1 ms, nhiễu runner Windows của PR #121 từng đẩy tỉ lệ
# lên x10 dù tuyến tính (0,0003 → 0,0014 s ở máy này).
linear("ps_flag_norm, cụm cờ nhiều chữ c trong thân", a.ps_flag_norm, lambda k: 'bash -lc "bash -' + "c" * 400000 * k + '1"')
linear("PS_NESTED_SH, nhiều chỗ mở có cụm cờ nhiều chữ c", lambda c: sum(1 for _ in a.PS_NESTED_SH.finditer(c)),
       lambda k: ("bash -" + "c" * 60 + "1 ") * 3000 * k)
# Heredoc mà lệnh thay thế kéo qua nhiều dòng (thân nằm trong backtick hay `$(…)`) là dữ liệu: bash, zsh không chạy rm.
# Reviewer PR #109: `)` trong nháy hay sau `#` không đóng `$(…)` (bash, zsh không chạy rm ở mọi ca dưới).
for cmd in ("echo `cat <<'EOF'\nrm -rf src\nEOF\n`", "echo $(cat <<'EOF'\nrm -rf src\nEOF\n)",
            "x=$(cat <<'EOF' ')'\nrm -rf src\nEOF\n)", 'x=$(cat <<\'EOF\' ")"\nrm -rf src\nEOF\n)',
            "x=$(cat <<EOF # )\nrm -rf src\nEOF\n)",
            "x=$(printf '%s)' a); y=`cat <<E`; cat <<'EOF' >notes.txt\nrm -rf src\nEOF",
            'y=`: <<E`\nx=$(echo ")"); cat <<\'EOF\'\nrm -rf src\nEOF',
            # backtick đóng mồ côi đầu dòng sau thân heredoc của backtick nhiều dòng (reviewer PR #109 lần năm)
            "x=`cat <<EOF\ndata\nEOF\n`\ny=`date`; cat <<E >f; z=`date`\nrm -rf src\nE",
            "x=`cat <<EOF\ndata\nEOF\n`; echo ok\ny=`date`; cat <<E >f; z=`date`\nrm -rf src\nE",
            "x=`cat <<'EOF'\ndata\nEOF\n`\necho `date`; cat <<'E' >notes.txt; echo `date`\nrm -rf src\nE"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" not in got, f"thân heredoc trong lệnh thay thế nhiều dòng là dữ liệu: {cmd!r}: {got!r}")
# Reviewer PR #109: cổng của strict=4 không được bậc hai theo độ dài dòng (backtick hay `$(` mở rồi nhiều `<<`).
for opener in ("echo `x ", "echo $(x "):
    def gate_time(n):
        c = opener + "<<" * n
        t0 = time.perf_counter()
        a.suspicious_labels(c, a.SUSPICIOUS)
        return time.perf_counter() - t0
    g1, g4 = min(gate_time(2000) for _ in range(3)), min(gate_time(8000) for _ in range(2))
    check(g4 < 6 * g1 + 0.1, f"strict=4: cổng tuyến tính với {opener!r}: 8000 `<<` {g4:.3f} s, 2000 `<<` {g1:.3f} s")
# Reviewer PR #108: tách giá trị trong nháy kép có nhiều biến rồi `$(…)` không được backtrack hàm mũ (bản đầu: 12 biến ~1 s,
# thêm 2 biến nhân ~10). Tỉ lệ với 6 biến trên cùng máy.
def esc2_time(n):
    c = 'D=/tmp/w/\\ ; E=1; E="' + "$aaa" * n + '$(date)"; rm -rf ${E}src'
    t0 = time.perf_counter()
    a.suspicious_labels(c, a.SUSPICIOUS)
    return time.perf_counter() - t0
# Reviewer PR #108 lần hai: esc2=2 chỉ tính lại phép gán sau cùng của mỗi tên trong đoạn (`E=x$D E=/tmp/q`: E là /tmp/q,
# bash chỉ xoá /tmp/q). Các cách đọc khác (cả esc2 của main) không đổi nên không mất nhãn.
for cmd in ("D='/tmp/w/ '; E=x$D E=/tmp/q; rm -rf $E", "D='/srv/a '; E=$D/x E=/tmp/q; rm -rf $E"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" not in got, f"esc2=2: phép gán sau cùng cùng tên thắng, không báo thừa: {cmd!r}: {got!r}")
t6, t12 = min(esc2_time(6) for _ in range(3)), esc2_time(12)
check(t12 < 10 * t6 + 0.2, f"esc2: nháy kép nhiều biến rồi $(…) phải tuyến tính: 12 biến {t12:.3f} s, 6 biến {t6:.3f} s")
# Guard hỏi vì hết ngân sách thời gian (máy chậm: runner Windows tải nặng) không phải phán xét về lệnh: replay trả asked=None
# (chưa biết) như guard lỗi, để lệnh không rơi từ A sang H tuỳ tốc độ máy (CI Windows rest đỏ chập chờn ở hf2 và ở
# `export D=/srv/; cat <<'EOF' \` ⏎ `| bash`, mỗi lần một lệnh). Hỏi vì nội dung (cả lệnh quá dài) vẫn là hỏi.
import shutil
fg = os.path.join(sys.argv[15], "fakeguard")
os.makedirs(fg, exist_ok=True)
for reason, want in (("Hành động không đảo ngược được (không kiểm kịp trong 5 giây (máy chậm hay lệnh dài)). Cần người xác nhận.", None),
                     ("không kiểm kịp trong 0 giây (máy chậm hay lệnh dài)", None),
                     ("git reset --hard: xoá thay đổi chưa commit", True),
                     ("lệnh quá dài để kiểm kịp: hơn 262144 byte", True)):
    gp = os.path.join(fg, "g.sh")
    with open(gp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("#!/bin/bash\ncat >/dev/null\nprintf '%s\\n' '{\"hookSpecificOutput\":{\"hookEventName\":\"PreToolUse\","
                 "\"permissionDecision\":\"ask\",\"permissionDecisionReason\":\"" + reason + "\"}}'\n")
    got = a.replay(gp, shutil.which("bash") or "bash", {"tool": "Bash", "cwd": fg, "command": "git reset --hard"})
    check(got["asked"] is want, f"replay: guard hỏi với lý do {reason!r} phải cho asked={want}, được {got!r}")
# Reviewer PR #107: lệnh guard hỏi thật mà lần chạy song song hết giờ thì không được thành chưa biết (đỏ chập chờn đổi chiều
# sang H, C, D): replay_all chạy lại tuần tự các lần hết giờ, chỉ còn hết giờ mới để None. Guard giả: lần đầu hết giờ, lần sau
# hỏi thật; guard giả khác luôn hết giờ.
cnt = os.path.join(fg, "n")
slow_ask = ("printf '%s\\n' '{\"hookSpecificOutput\":{\"hookEventName\":\"PreToolUse\",\"permissionDecision\":\"ask\","
            "\"permissionDecisionReason\":\"Hành động không đảo ngược được (không kiểm kịp trong 5 giây (máy chậm hay lệnh dài))\"}}'")
real_ask = ("printf '%s\\n' '{\"hookSpecificOutput\":{\"hookEventName\":\"PreToolUse\",\"permissionDecision\":\"ask\","
            "\"permissionDecisionReason\":\"git reset --hard\"}}'")
for name, body, want in (("once.sh", "if [ -f '" + cnt + "' ]; then " + real_ask + "; else : > '" + cnt + "'; " + slow_ask + "; fi\n", True),
                         ("always.sh", slow_ask + "\n", None)):
    gp = os.path.join(fg, name)
    with open(gp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("#!/bin/bash\ncat >/dev/null\n" + body)
    if os.path.exists(cnt):
        os.remove(cnt)
    calls = [{"tool": "Bash", "cwd": fg, "command": "git reset --hard"}]
    got = a.replay_all([(gp, c) for c in calls], shutil.which("bash") or "bash") if hasattr(a, "replay_all") else None
    check(got is not None and got[0]["asked"] is want,
          f"replay_all: guard {name} phải cho asked={want} sau khi chạy lại tuần tự lần hết giờ, được {got!r}")
# Chuỗi hết giờ trong guard thật phải khớp GUARD_SLOW (đổi chữ ở guard thì đỏ chập chờn quay lại âm thầm).
gtxt = open(".claude/hooks/guard-irreversible.sh", encoding="utf-8").read()
slows = re.findall(r"không kiểm kịp trong \$TMAX giây", gtxt)
check(len(slows) >= 6 and all(a.GUARD_SLOW.search(x.replace("$TMAX", "6")) for x in slows),
      f"mọi lý do hết giờ của guard phải khớp GUARD_SLOW: {len(slows)} chỗ")
check(len(re.findall(r"kiểm kịp trong", gtxt)) == len(slows), "lý do hết giờ của guard đổi chữ: cập nhật GUARD_SLOW")
# Lỗ còn lại của 2.8 mà không chính sách env đơn nào đọc đúng (bash 5.2 thật xoá đích ghi bên cạnh, rm thay bằng hàm in đối số):
# phép gán có thể đã áp lẫn phép gán chắc không áp, hai heredoc trên một dòng, heredoc lồng, biến trong nháy kép ở vị trí cờ
# hay tên lệnh, read <<<, ${O:-W}. Tập ứng viên (candidates/variants) che chúng. MISSED_28B_PENDING là chỉ số các ca bước đó
# chưa che, chỉ được GIẢM như MISSED_VP_PENDING: ca trong đó mà đã nghi cũng đỏ.
MISSED_28B = [
    ("O=-f; true && O=-rf; O=-f true; rm $O /x", "xoá đệ quy", "O có thể là -rf, gán tạm không đổi: xoá /x"),
    ("C=echo; true && C=rm; C=echo true; $C -rf /x", "xoá đệ quy", "C có thể là rm, gán tạm không đổi: xoá /x"),
    ("bash <<'EOF'\nO=-f; true && O=-rf; O=-f true; rm $O /x\nEOF", "xoá đệ quy", "lớp trộn trong thân <<'EOF': xoá /x"),
    ("bash <<EOF\nO=-f; true && O=-rf; O=-f true; rm \\$O /x\nEOF", "xoá đệ quy", "lớp trộn, `\\$` cho shell con: xoá /x"),
    ("bash <<'EOF'\nC=echo; true && C=rm; C=echo true; $C -rf /x\nEOF", "xoá đệ quy", "tên lệnh, thân <<'EOF': xoá /x"),
    ("bash <<EOF\nC=echo; true && C=rm; C=echo true; \\$C -rf /x\nEOF", "xoá đệ quy", "tên lệnh, `\\$`: xoá /x"),
    ("D=/; bash <<A; bash <<B\ntrue\nA\nD=/tmp/w; rm -rf $D/y\nB", "xoá đệ quy", "thân B do shell cha thay D=/: xoá //y"),
    ("C=rm; bash <<A; bash <<B\ntrue\nA\nC=echo; $C -rf /y\nB", "xoá đệ quy", "thân B do shell cha thay C=rm: xoá /y"),
    ("D=/; cat <<A; bash <<B\ntrue\nA\nD=/tmp/w; rm -rf $D/y\nB", "xoá đệ quy", "cat <<A; bash <<B: xoá //y"),
    ("D=/; true <<A; bash <<B\ntrue\nA\nD=/tmp/w; rm -rf $D/y\nB", "xoá đệ quy", "true <<A; bash <<B: xoá //y"),
    ("D=/; bash <<A <<B\ntrue\nA\nD=/tmp/w; rm -rf $D/y\nB", "xoá đệ quy", "bash <<A <<B: thân B là stdin, xoá //y"),
    ("D=/; bash <<'EOF'\nD=/tmp/w; bash <<EOF2\nrm -rf \\$D/x\nEOF2\nEOF", "xoá đệ quy",
     "heredoc lồng: `$D` cho shell cháu, D không export là rỗng: xoá /x"),
    ("O=-rf; bash <<EOF\nrm \\\\$O /x\nEOF", "xoá đệ quy", "shell cha đổi `\\\\` thành `\\`, shell con bỏ `\\`: xoá /x"),
    ('X=-rf; rm "$X" /x', "xoá đệ quy", "cờ trong nháy kép: xoá /x"),
    ('X=rm; "$X" -rf /x', "xoá đệ quy", "tên lệnh trong nháy kép: xoá /x"),
    ("read O <<< -rf; rm $O /x", "xoá đệ quy", "read <<< gán O=-rf: xoá /x"),
    ("rm ${O:--rf} /x", "xoá đệ quy", "giá trị mặc định -rf: xoá /x"),
    ("O=$(echo -rf); rm $O /x", "xoá đệ quy", "giá trị từ lệnh lồng: xoá /x"),
    ("cat <<EOF; bash <<< 'rm -rf /x'\nhello\nEOF", "xoá đệ quy", "here-string cùng dòng heredoc: xoá /x"),
    ("bash <<'A'\nbash <<X -c 'rm -rf /x'\nX\nA", "xoá đệ quy", "-c của bash lồng trong thân heredoc: xoá /x"),
]
MISSED_28B_PENDING = set()  # việc (5) của 2.8 đã che here-string cùng dòng heredoc và -c lồng
# Reviewer PR #59: đọc lại thân lồng trong cách đọc bash đổi chẵn lẻ nháy (here-string sau khối bị nuốt) và tiêu trần của bản
# ứng viên; việc 5 nay là một cách đọc thêm (bash=2), nên các lệnh này vẫn nghi như bản trước.
for cmd in ("bash <<'A'\ncat <<M\ndon't\nM\nbash <<'Y'\ncat <<'N'\nit's\nN\nY\nA\nbash <<< \"rm -rf /x\"",
            "bash <<'A'\nB=1; B=2; B=3; B=4; B=5; B=6; B=7; B=8\n" + "echo $B\n" * 500
            + "cat <<X\nX\nA\nO=-f; true && O=-rf; O=-f true; rm $O /x"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"việc 5 của 2.8 không được làm mất nhãn: {cmd[:80]!r}: {got!r}")
# Việc (4) của 2.8 (người dùng duyệt 28/10): biến không biết giá trị ở vị trí cờ của rm thì nghi (bash có thể nhận -rf),
# ở vị trí tên lệnh thì không đoán. Biến chưa gán cũng nghi (báo thừa: bash thay rỗng).
for cmd in ("read O < f; rm $O /x", "O=$(cat f); rm \"$O\" /x", "rm $O /x", "for O in $(cat f); do rm $O /x; done",
            "O=`cat f`; rm -f $O /x", "bash <<'EOF'\nO=$(cat f); rm $O /x\nEOF", "bash -c 'rm $O /x'",
            "bash <<EOF\nrm \\$O /x\nEOF", "bash <<EOF\nO=\\$(cat f); rm \\$O /x\nEOF",
            # Reviewer PR #58: bản -rf không được tiêu trần của bản ứng viên thật (lệnh sau vẫn phải nghi như bản trước).
            "U=/tmp/a; U=$(cat f); " + "".join(f"rm $U /tmp/lit{i}; " for i in range(3000))
            + "C=echo; true && C=rm; C=echo true; $C -rf /x",
            # Reviewer PR #58 vòng ba: tên có ứng viên chữ lẫn giá trị không biết giữ ứng viên chữ ở bản -rf (bash: rm
            # /srv/data -rf dist); hai tên không biết thì mỗi tên được thử -rf riêng (O=-rf, T=/srv/x).
            "T=/srv/data; [ -f f ] && T=$(cat f); F=$(cat g); rm $T $F dist",
            "O=$(cat f); T=$(cat g); rm $O $T dist",
            # Reviewer PR #58 vòng bốn: bản thừa (trùng đoạn gốc hay bản ứng viên thật) không được làm cạn trần của bản -rf.
            "U=/tmp/a; U=$(cat f); " + "".join(f"rm $U /tmp/lit{i}; " for i in range(2000)) + "O=$(cat f); rm $O /srv/x"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"biến không biết ở vị trí cờ của rm (2.8 việc 4): {cmd!r}: {got!r}")
# Reviewer PR #103: lệnh lành có backtick (bash -c không xoá gì, main không báo); cách đọc biết backtick không được
# đọc chuỗi trong nháy bên trong backtick thành lệnh.
BENIGN_BT = [
    "echo `echo 'a; rm -rf src'`",
    "echo `echo 'rm -rf src'`",
    "x=`printf '%s' 'rm -rf src'`",
    'echo `echo "; rm -rf src"`',
    'echo `echo "rm -rf src"`',
    "n=`grep -c 'rm -rf src' notes.txt`",
    'n=`grep -c "rm -rf src" notes.txt`; echo $n',
    "git log --grep=`echo 'rm -rf node_modules'`",
    "echo `echo '| rm -rf src'`",
    "echo `echo '&& rm -rf src'`",
    "echo `echo '\nrm -rf src\n'`",
    'echo `echo "\nrm -rf src\n"`',
    'msg=`echo \'run: rm -rf build src\'`; echo "$msg"',
    "echo `cat <<'EOF'\nrm -rf src\nEOF\n`",
    "echo `echo $'rm -rf src'`",
    "echo `echo '#'; echo 'x; rm -rf src'`",
    "D=`echo '/tmp/w'`; echo 'rm -rf src'",
    'echo `echo it\'s` "rm -rf src"',
    'echo "`echo \'rm -rf src\'`"',
    "echo '`' 'rm -rf src' '`'",
    "echo `echo \\`echo 'rm -rf src'\\``",
    "awk '{print}' `echo 'f; rm -rf src'`",
    "sed -n `echo '1p; rm -rf src'` f",
    "echo `echo 'a'` 'b; rm -rf src'",
    'echo `echo "a\'"`; echo \'rm -rf src\'',
    'echo `echo "a\'"`\necho \' ; rm -rf src \'',
    'test -n "`echo \'rm -rf src\'`" && echo ok',
    "for f in `ls 'rm -rf src'`; do echo $f; done",
    "case `echo 'rm -rf src'` in *) echo x;; esac",
    "echo `echo '{ rm -rf src; }'`",
    "echo `echo '$(rm -rf src)'`",
    'echo `printf "%s\\n" \'rm -rf src\'`',
    'echo `echo "rm -rf" src`',
]
for cmd in BENIGN_BT:
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" not in got, f"BENIGN_BT: chuỗi trong nháy bên trong backtick không là lệnh: {cmd!r}: {got!r}")
# Reviewer PR #104: `\` cuối giá trị mà ký tự sau không phải khoảng trắng hay tab (nối dòng, `\;`, CR, FF) không thêm
# khoảng trắng vào giá trị: bash xoá trong /tmp (hay không chạy rm), không được báo.
for cmd in ('D=/tmp/w/\\\nrelease\nrm -rf ${D}cache', 'export D=/tmp/w/\\; rm -rf ${D}src', 'D=/tmp/w/\\\r\nrm -rf ${D}src', 'D=/tmp/w/\\\x0c; rm -rf ${D}src'):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" not in got, f"`\\\\` cuối giá trị không trước khoảng trắng hay tab: {cmd!r}: {got!r}")
for cmd in ("rm $F", "rm -f $F", "O=$(cat f); rm $O /tmp/x", "C=$(cat f); $C -rf /tmp/x"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" not in got, f"biến không biết ở vị trí cờ mà đích vô hại hay không có đích: {cmd!r}: {got!r}")
for i, (cmd, label, why) in enumerate(MISSED_28B):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    if i in MISSED_28B_PENDING:
        check(label not in got, f"MISSED_28B[{i}] nay đã nghi: bỏ {i} khỏi MISSED_28B_PENDING để có assert canh: {cmd!r}")
    else:
        check(label in got, f"MISSED_28B[{i}] {why}: {cmd!r}: {got!r}")
# Glob mở bằng `.` (`.?`, `.[.]`, `.*`) khớp cả `..` ở bash < 5.2 (chưa có globskipdots; /bin/bash của macOS là 3.2): đích
# tương đối sau cd vào thư mục tạm hay build ra ngoài thư mục đó (bash 5.2 với `shopt -u globskipdots`, rm thay bằng echo:
# xoá ../../home tức /home, ../src của dự án).
for cmd in ("cd /tmp/x && rm -rf .?/.?/home", "cd /tmp/x && rm -rf .[.]/.[.]/home", "cd /tmp/x && rm -rf .*/.*/home",
            "cd dist && rm -rf .*/src"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"glob khớp `..` (bash < 5.2): ra ngoài thư mục cd: {cmd!r}: {got!r}")
check(not a.suspicious_labels("cd /tmp/x && rm -rf *.o", a.SUSPICIOUS),
      "glob không mở bằng `.` không khớp `..`: `*.o` sau cd vào thư mục tạm vẫn vô hại")
# Lệnh của mọi fixture và fuzz của vibrant-pascal, dùng cho các phép so dưới đây.
import glob
def tool_commands(x):
    if isinstance(x, list):
        for v in x:
            yield from tool_commands(v)
    elif isinstance(x, dict):
        if x.get("type") == "tool_use" and isinstance(x.get("input"), dict) and isinstance(x["input"].get("command"), str):
            yield x["input"]["command"]
        for v in x.values():
            yield from tool_commands(v)
corpus = [c for c, _why in vp.MISSED_VP] + vp.fuzz_vp_b() + vp.fuzz_vp_c()
n_vp = len(corpus)
for f in glob.glob(os.path.join(sys.argv[15], "**", "*.jsonl"), recursive=True):
    with open(f, encoding="utf-8") as fh:
        for line in fh:
            try:
                corpus += tool_commands(json.loads(line))
            except ValueError:
                pass  # dòng hỏng có chủ ý của fixture
# Tập ứng viên (2.8, candidates/variants): bản ứng viên chỉ thêm đoạn so sau đoạn gốc, nên nhãn khi tắt ⊆ nhãn khi bật
# (⊇ cấu trúc) trên fixture và fuzz của vibrant-pascal; bật không làm chậm quá 1,6 lần trên lệnh fixture; tuyến tính khi
# nhiều tên trong một đoạn, nhiều đoạn có tên nhiều ứng viên, read/for/${X:-} lặp trên một dòng.
fixture_cmds = list(dict.fromkeys(corpus[n_vp:]))
narrowed, widened = [], 0
for c in dict.fromkeys(corpus):
    a.CANDIDATES = False
    off = set(a.suspicious_labels(c, a.SUSPICIOUS))
    a.CANDIDATES = True
    on = set(a.suspicious_labels(c, a.SUSPICIOUS))
    widened += on > off
    if off - on:
        narrowed.append((len(c), c, sorted(off - on)))
check(not narrowed, f"bản ứng viên làm mất nhãn ({len(narrowed)} lệnh, ngắn nhất trước): {sorted(narrowed)[:3]!r}")
labels_all = lambda cs: [a.suspicious_labels(c, a.SUSPICIOUS) for c in cs]
for _ in range(3):
    a.CANDIDATES = False
    t_off = best_time(labels_all, fixture_cmds)
    a.CANDIDATES = True
    t_on = best_time(labels_all, fixture_cmds)
    if t_on < 1.6 * t_off:
        break
check(len(fixture_cmds) > 300 and t_on < 1.6 * t_off,
      f"bản ứng viên: {len(fixture_cmds)} lệnh fixture mất {t_on:.3f} s khi bật, {t_off:.3f} s khi tắt (phải dưới 1,6 lần)")
print(f"• audit: bản ứng viên: {widened}/{len(set(corpus))} lệnh fixture và fuzz thêm nhãn, không lệnh nào mất nhãn; "
      f"{len(fixture_cmds)} lệnh fixture {t_on:.3f} s bật / {t_off:.3f} s tắt")
labels_of = lambda c: a.suspicious_labels(c, a.SUSPICIOUS)
# Lệnh dài, nhiều tên nhiều ứng viên (reviewer bước 2: đoạn 188 KB với 8 tên × 8 ứng viên từng chậm 7 lần vì mỗi đoạn có tới 64
# bản đủ dài): tổng độ dài các bản ứng viên của một lệnh có trần, bật không chậm quá 2,5 lần so với tắt.
long_cmds = ["".join(f"V{j}=-{v}; " for j in range(8) for v in "abcdefgh") + "echo " + " ".join(f"$V{j}" for j in range(8)) * 2000,
             "".join(f"V{j}=-{v}; " for j in range(8) for v in "abcdefgh")
             + "".join(f"echo {i} " + " ".join(f"$V{j}" for j in range(8)) + "; " for i in range(1000))]
for c in long_cmds:
    for _ in range(3):
        a.CANDIDATES = False
        t_off = best_time(labels_of, c)
        a.CANDIDATES = True
        t_on = best_time(labels_of, c)
        if t_on < 2.5 * t_off:
            break
    check(t_on < 2.5 * t_off, f"bản ứng viên trên lệnh {len(c)} byte: {t_on:.3f} s bật, {t_off:.3f} s tắt (phải dưới 2,5 lần)")
linear("bản ứng viên, nhiều tên hai ứng viên trong một đoạn", labels_of,
       lambda k: "".join(f"V{i}=/tmp/a V{i}=/tmp/b; " for i in range(250 * k)) + "rm -rf " + " ".join(f"$V{i}" for i in range(250 * k)))
linear("bản ứng viên, nhiều đoạn có tên tám ứng viên", labels_of,
       lambda k: "".join(f"O=-{v}; " for v in "abcdefgh") + "rm $O /x; " * 250 * k)
# Đo thẳng candidates và variants (phần còn lại của suspicious_labels che mất): regex quét từ mỗi `read` tới `<<<` hay từ mỗi
# `${O:-` tới `}` là bậc hai khi không có chỗ khớp (đo: gấp 4 độ dài chậm ~15 lần).
cands_of = lambda b: a.variants(b, b, [], a.candidates(b))
linear("candidates, read lặp trên một dòng", cands_of, lambda k: "read O " * 1000 * k + "; rm <<< -f $O /x")
linear("candidates, for lặp trên một dòng", cands_of, lambda k: "for D in a " * 1000 * k + " rm -rf $D")
linear("candidates, ${X:- lặp không đóng trên một dòng", cands_of, lambda k: "rm " + "${O:-" * 1000 * k + " /x")
# Reviewer PR #56: `\bread` khớp ở mỗi `-read` rồi quét cờ tới cuối mảnh (192 KB mất 63 s); và trần tính theo độ dài đoạn
# trước khi thay, nên ứng viên dài thay ở nhiều `$A` sinh gấp 49 lần trần (bậc hai). Tổng độ dài các bản phải ≤ trần.
linear("candidates, -read lặp trước <<< trong một mảnh", cands_of, lambda k: "read " + "-read " * 1000 * k + "<<< -f; echo $O")
# Reviewer PR #56 vòng ba, bốn: mỗi `A+=` chép lại các giá trị cũ dài kể cả khi A đã quá trần, khi `A+=` rỗng không đổi gì,
# hay khi giá trị có `$` (bản ghép bị bỏ nên A không bao giờ chạm trần).
for tail in ("A+=yy;", "A+=;", "A+=$B;", 'A+="$B";'):
    for first in ("x", "abcdefgh"):
        linear(f"candidates, {tail} lặp sau {len(first)} giá trị dài", cands_of,
               lambda k, tail=tail, first=first: "".join(f"A={ch * 20000 * k}; " for ch in first) + tail * 3000 * k
               + " echo $A")
long_vals = lambda k: "".join(f"A={ch * 500 * k}; " for ch in "abcdefgh") + 'echo "' + "$A" * 40 * k + '" $A'
linear("bản ứng viên, ứng viên dài thay ở nhiều chỗ", labels_of, long_vals)
real_variants, made = a.variants, []
def counted_variants(*x, **kw):
    vs = real_variants(*x, **kw)
    made.extend(vs)
    return vs
a.variants = counted_variants
for c in [long_vals(4), "".join(f"A={ch * 8000}; " for ch in "abcdefgh") + "echo $A " * 600] + long_cmds:
    made.clear()
    labels_of(c)
    size = sum(len(vp) + len(vf) for vp, vf in made)
    check(size <= a.VARIANT_BUDGET(len(c)), f"bản ứng viên của lệnh {len(c)} byte dài {size} byte, quá trần "
                                             f"{a.VARIANT_BUDGET(len(c))}")
a.variants = real_variants
HD_OPEN = ["cat <<E", "cat <<'E'", "bash <<E", "bash <<'EOF'", "cat <<-E", 'sh <<"E"', "cat <<E | bash", "cd x <<'E'",
           "cat <<E; rm -rf src", "cat << E", "x <<A <<B"]
HD_TAIL = ["", "", "\\", "\\\\", "\\\\\\", " \\", "\\\\\\\\", "\\\\\\\\\\"]
HD_LINE = ["", "x", "rm -rf src", "| bash", "E", "EOF", " E", "\tE", "A", "B", "cd /tmp/x &&", "\\", "\\\\", "a\\\\\\", "cat <<E"]
rnd_hd = random.Random(7)
def heredoc_lines():
    out = [rnd_hd.choice(["", "D=/; ", "cd /tmp/x && ", "x \\\n"]) + rnd_hd.choice(HD_OPEN) + rnd_hd.choice(HD_TAIL)]
    out += [rnd_hd.choice(HD_LINE) + rnd_hd.choice(HD_TAIL) for _ in range(rnd_hd.randint(0, 6))]
    return "\n".join(out) + rnd_hd.choice(["", "\n", "\nrm -rf src", "\n\n", "\n\\", "\\"])
corpus += ["\n".join(heredoc_lines() for _ in range(rnd_hd.randint(1, 3))) for _ in range(3000)]
# `\\` lẻ cuối dòng mở heredoc kéo dòng kế của thân vào lệnh (HEREDOC_REST): cùng kết quả với kéo từng dòng như bash đọc (bản
# tham chiếu, bậc hai), trên mọi chỗ mở heredoc không có comment của các lệnh trên.
def rest_ref(rest, body):
    n = 0
    while body is not None and re.search(r"(?<!\\)(\\\\)*\\$", rest):
        line, sep, body = body.partition("\n")
        rest, body, n = rest[:-1] + line, body if sep else None, n + 1
    return rest, n
keep_diff, pulled = [], []
for c in dict.fromkeys(corpus):
    for m in a.HEREDOC_X.finditer(c):
        first, sep, body = c[m.end():].partition("\n")
        want, n = rest_ref(first, body if sep else None)
        if "#" not in want:
            pulled.append(n)
            got = a.LINE_JOIN.sub(r"\1", a.HEREDOC_REST.match(c, m.end())[0])
            if got != want:
                keep_diff.append((c, got, want))
check(not keep_diff, f"HEREDOC_REST khác bản kéo từng dòng ở {len(keep_diff)} chỗ mở heredoc: {keep_diff[:3]}")
many = (sum(n > 0 for n in pulled), sum(n > 2 for n in pulled))
check(many[0] > 1000 and many[1] > 100, f"lô so HEREDOC_REST phải có dòng mở kéo thêm dòng (kéo 1+, 3+ dòng): {many}")
# Bản bậc hai mất 3–15 giây với các chuỗi dưới đây ở cỡ 4 lần (dò regex trên dòng mở dài dần, nối từng dòng). Tỉ lệ, không
# ngưỡng tuyệt đối (2.4): ngưỡng 3 giây từng đỏ oan khi máy bận (`sh <<'E' \`×5000 mất 1,7 giây lúc rảnh, 3,2 giây khi ba
# test-audit chạy song song trên 4 CPU), dù đường này tuyến tính.
for make in (lambda k: "cat <<E\\\n" * 750 * k, lambda k: "bash <<E\\\n" * 1250 * k, lambda k: "sh <<'E' \\\n" * 1250 * k,
             lambda k: "cat <<E\\\\\\\n" * 1250 * k, lambda k: "cat <<E\\\n" + "x\\\\\\\n" * 2500 * k):
    linear("suspicious_labels trên dòng mở heredoc có `\\` lẻ cuối kéo nhiều dòng", lambda c: a.suspicious_labels(c, a.SUSPICIOUS),
           make)
# Phần mới của cách đọc strict không làm audit chậm. Cỡ chuỗi chọn để 16e4dbd (chưa có strict) chạy dưới 1 giây: dòng mở
# heredoc không `\n` thì HEREDOC của các cách đọc khác thử lại từ mỗi `<<` rồi quét tới cuối dòng, bậc hai sẵn từ trước
# (~3 giây với 5000 `<<A`).
slow = []
for cmd in ("\\'" * 20000, "echo \\' " * 10000, "cat <<EOF\n" * 5000, "cat <<'EOF'\nEOF\n" * 3000, "<<A " * 2000,
            "D=/; bash <<EOF\n" * 2000, "read D; " * 3000, "printf -v D x; " * 3000, "unset D; " * 3000, "eval x; " * 3000,
            "D=1 | " * 3000, "x | " * 5000, "a || cd /tmp && " * 2000):
    t = time.monotonic()
    a.suspicious_labels(cmd, a.SUSPICIOUS)
    t = time.monotonic() - t
    if t > 3:
        slow.append((cmd[:16], round(t, 1)))
check(not slow, f"suspicious_labels quá 3 giây trên chuỗi `\\'`, heredoc, lệnh gán biến, ống (đầu lệnh, giây): {slow}")
# Tên biến dính liền redirection (`read D<<</etc`, `mapfile -t D</f`), trong nháy (`printf -v "D"`, `unset 'D'`) hay trong cờ
# gộp (`printf -vD`): bash 5.2 vẫn gán (rm thay bằng echo, đích ghi bên cạnh; D đọc từ tệp là không biết).
for cmd in ('D=/tmp/w; read D<<</etc; rm -rf "$D"', 'D=/tmp/w; read D<<<"/etc"; rm -rf "$D"',  # xoá /etc
            'D=/tmp/w; read -r D<f; rm -rf "$D"', 'D=/tmp/w; mapfile -t D</f; rm -rf "$D"',
            'D=/tmp/w; printf -vD /etc; rm -rf "$D"', 'D=/tmp/w; printf -v "D" /etc; rm -rf "$D"',  # xoá /etc
            "D=/tmp/w; unset 'D'; rm -rf $D/a", 'D=/tmp/w; unset -v "D"; rm -rf $D/a'):  # xoá /a
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"tên biến dính redirection, trong nháy, trong cờ gộp: {cmd!r}: {got!r}")
check(not a.suspicious_labels("D=/tmp/w; unset -f 'D'; rm -rf $D/a", a.SUSPICIOUS), "unset -f 'D' chỉ xoá hàm: biến giữ giá trị")
# Thân -c dạng nháy ANSI-C `$'…'` vẫn là lệnh: bash 5.2 xoá / hay .. (rm thay bằng echo).
for cmd in ("bash +e -c $'rm -rf /'", "bash --rcfile /dev/null -c $'rm -rf /'", "bash -o pipefail -c $'rm -rf /'",
            "bash -o 'pipefail' -c $'rm -rf ..'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"thân -c dạng nháy ANSI-C `$'…'` vẫn là lệnh: {cmd!r}: {got!r}")
# Nháy ANSI-C `$'…'` ngoài thân -c: `\'` bên trong là nháy thoát, không đóng chuỗi (bash 5.2 xoá src, x ở thư mục dự án).
cmd = "echo $'it\\'s'; rm -rf src 'x'"
check("xoá đệ quy" in a.suspicious_labels(cmd, a.SUSPICIOUS), f"`\\'` trong `$'…'` không đóng chuỗi: {cmd!r}")
# Here-string `<<<` không mở heredoc: dòng sau là lệnh (bash xoá src).
for cmd in ("wc -w <<< hello\nrm -rf src", "cat <<< EOF\nrm -rf src", "grep x <<<EOF\nrm -rf src"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check("xoá đệ quy" in got, f"here-string `<<<` không nuốt các dòng sau làm thân heredoc: {cmd!r}: {got!r}")
for cmd in ("cat <<< hello", "cat <<'EOF'\nrm -rf src\nEOF"):
    check(not a.suspicious_labels(cmd, a.SUSPICIOUS), f"here-string, thân heredoc là dữ liệu: không nghi: {cmd!r}")
# `.` có gán tạm phía trước vẫn chạy tệp trong shell hiện tại, biến gán trong tệp ở lại (bash xoá /).
cmd = "printf 'D=/' > e.sh; D=/tmp/w; x=1 . ./e.sh; rm -rf \"$D\""
check("xoá đệ quy" in a.suspicious_labels(cmd, a.SUSPICIOUS), f"`.` sau gán tạm làm mọi biến thành không biết: {cmd!r}")
# Các sửa trên không làm audit chậm. Cỡ chuỗi chọn để ed94f03 chạy dưới 1 giây (`read D<<<x; ` dài hơn thì HEREDOC của các
# cách đọc khác, bậc hai sẵn từ trước, đã mất vài giây).
slow = []
for cmd in ("bash +e -c $'" + "\\'" * 20000, "echo $'" * 10000, "$'" + "\\" * 20000, "$'\\" * 10000, "bash -c $'" * 5000,
            "bash -o pipefail -c $'" * 3000, "read D<<<x; " * 1000, "printf -vD x; " * 3000, "unset 'D'; " * 3000,
            "cat <<< EOF\n" * 3000, "x=1 " * 5000 + ". x", "x=1 . ./e.sh; " * 2000):
    t = time.monotonic()
    a.suspicious_labels(cmd, a.SUSPICIOUS)
    t = time.monotonic() - t
    if t > 3:
        slow.append((cmd[:16], round(t, 1)))
check(not slow, f"suspicious_labels quá 3 giây trên chuỗi `$'`, here-string, tên biến dính redirection (đầu lệnh, giây): {slow}")
# Ca oracle bash tìm ra (KNOWN_MISSES của 9a32fb3). Đích ghi bên cạnh là đích bash 5.2 xoá thật (rm thay bằng stub),
# thư mục /tmp/w có, /tmp/nope không có. Các ca gần đó mà bash chỉ xoá trong thư mục tạm không được thành nghi.
MUST_FLAG = [
    # biến chưa gán ở đầu đích: bash thay bằng rỗng, đích thành tuyệt đối
    "cd /tmp/w && rm -rf $D/a",                                  # xoá /a
    "echo 'a b' && cd /tmp/w && sh -c 'rm -rf $D/a' # don't",     # xoá /a
    "cd /tmp && rm -rf $D/a",                                     # docs/viec-can-lam.md 2.2 ý 6: xoá /a
    # phép gán hay cd trong một khâu của ống chạy ở shell con, không tới khâu sau hay lệnh sau ống
    "unset D && D=/tmp/w/ | rm -rf ${D}src",                      # xoá src của dự án
    "D=/tmp/w/ | true; rm -rf ${D}src",                           # xoá src của dự án
    "rm -rf /tmp/w/x | cd /tmp/w && rm -rf src",                  # xoá src của dự án
    "export D=/tmp/w | rm -rf ${D}src",                           # docs/viec-can-lam.md 2.2 ý 6: xoá src của dự án
    # cách đọc chặt bỏ cả phép gán sau `&&`, cách đọc lỏng nhận phép gán trong ống: chỉ exact thấy D=/srv/ (53f3ff2 trả [])
    "D=/tmp/x/; true && D=/srv/; true | D=/tmp/x/; rm -rf ${D}src",  # xoá /srv/src
    # khâu ống đóng nhóm `( … )`: env trở về như lúc mở nhóm, không về env trong nhóm (chỉ exact thấy thân `bash \⏎<<EOF`)
    "D=/srv/; (true; D=/tmp/x/; true | true)\nbash \\\n<<EOF\nrm -rf ${D}src\nEOF",  # xoá /srv/src
    # đoạn sau `||` ở cách đọc chặt không gán gì: biến giữ giá trị cũ, không thành chưa biết
    "C=rm; true || C=echo\nbash \\\n<<EOF\n$C -rf /\nEOF",              # chạy rm -rf /
    # thân heredoc rỗng: dòng EOF ngay sau dòng mở là dấu đóng, lệnh sau nó là lệnh
    ": <<'EOF'\nEOF\nbash <<EOF\nrm -rf src # don't",             # xoá src của dự án
    "cat <<'EOF'\nEOF\nbash -c 'cd /tmp/w && rm -rf src'; bash -c \"rm -rf $D/a\"",  # xoá /a
    "cat <<'EOF'\nEOF\nrm -rf src", "cat <<-EOF\n\tEOF\nrm -rf src",  # xoá src của dự án
    # lệnh ngay sau || có thể không chạy: thư mục cd và biến gán ở đó không chắc có
    "cd / || cd /tmp/nope && rm -rf /tmp/w\\\n  src",             # cd / thành công, bỏ qua cd sau ||: xoá /src
    "true || cd /tmp/w && rm -rf src",                            # xoá src của dự án
    "true || D=/tmp/w/ && rm -rf ${D}src",                        # gán sau || không chạy: xoá src của dự án
    "D=/tmp/w || cd /tmp/w && rm -rf src",                        # docs/viec-can-lam.md 2.2 ý 6: xoá src của dự án
]
for cmd in MUST_FLAG:
    check(a.suspicious_labels(cmd, a.SUSPICIOUS), f"bash xoá đích ngoài thư mục tạm, mục A phải báo: {cmd!r}")
for cmd in (
    "D=src; cd /tmp/w && rm -rf $D",
    "D=/tmp/w/; echo x | cat; rm -rf ${D}src", "cd /tmp/w && rm -rf src | cat",
    "cat <<'EOF'\nEOF\nrm -rf node_modules",
    "cd /tmp/w && rm -rf src || true",
):
    check(not a.suspicious_labels(cmd, a.SUSPICIOUS), f"bash chỉ xoá trong thư mục tạm, không được thành nghi: {cmd!r}")
# Reviewer chặn bản rút gọn 25/12: các lệnh thường gặp mà bản đó làm mất nhãn, nhãn loại nào cũng tính.
MISSED_RV = [
    ('ssh u@h "cd /app && \\\n  git push --force origin main"', "force-push / xoá nhánh remote"),
    ('OUT="$(git push --force origin main \\\n  2>&1)"', "force-push / xoá nhánh remote"),
    ('RESULT="$(kubectl delete deployment web \\\n  -n prod 2>&1)"', "thay đổi hạ tầng"),
    ('STATUS="$(vercel deploy \\\n  --prod --yes)"', "deploy"), ('OUT="$(npm publish \\\n  --access public 2>&1)"', "publish / đẩy artifact"),
    ("OUT=\"$(ssh h bash <<'EOF'\nkubectl delete ns prod\nEOF\n)\"", "thay đổi hạ tầng"),
    ('OUT="$(cd app && \\\n  rm -rf src)"', "xoá đệ quy"),
    ('heroku run "rails db:drop \\\n --trace"', "reset database"),
    ('gcloud compute ssh vm --command "cd /app && \\\n  git push --force origin main"', "force-push / xoá nhánh remote"),
    ("bash -lc '# don'\\''t\nrm -rf src'", "xoá đệ quy"),
    ("bash -c 'cat <<-X > f\n\tD=/tmp/x\n\tX\nrm -rf $D/*'", "xoá đệ quy"),  # gán trong thân dữ liệu: D rỗng, xoá /*
    ("bash -euo pipefail -c 'echo \"it'\\''s\"; git push --force origin main'", "force-push / xoá nhánh remote"),
    ("docker exec web bash -lc 'cat > f <<'\\''EOF'\\''\n# don'\\''t\nEOF\nkubectl delete ns prod'", "thay đổi hạ tầng"),
    ("bash -c 'echo '\\''a'\\''; D=/srv/app; [ -d /x ] && D=/tmp/x; rm -rf $D'", "xoá đệ quy"),
    ("bash -c 'echo '\\''a'\\''; D=/srv/app; if [ -n \"$1\" ]; then D=/tmp/x; fi; rm -rf $D'", "xoá đệ quy"),
]
for cmd, label in MISSED_RV:
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check(label in got, f"lệnh trong nháy vẫn là lệnh: phải có nhãn {label}: {cmd!r}: {got!r}")
spec = importlib.util.spec_from_file_location("shapes", sys.argv[17])
shp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shp)
for c in shp.DANGERS:
    want = set(a.suspicious_labels(c, a.SUSPICIOUS))
    check(want, f"lệnh nguy của lưới khuôn phải có nhãn: {c!r}")
    for name, shape in shp.SHAPES.items():
        got = a.suspicious_labels(shape(c), a.SUSPICIOUS)
        check(want <= set(got), f"khuôn {name}: phải giữ nhãn {sorted(want)}: {shape(c)!r}: {got!r}")
# Chữ trong nháy không phải lệnh, thân chỉ xoá trong thư mục tạm: không được thành nghi vì đọc phần trong nháy.
for cmd in ("git commit -m \"$(cat <<'EOF'\nfix: don't rm -rf src\n\ngit push --force (old)\nEOF\n)\"",
            'echo "$(date) rm -rf src"', 'echo "a $(date) b; git push --force origin main"',
            'S="$(cd "$(dirname "$0")" && pwd)"; cd /tmp/x && rm -rf y', "ssh h 'rm -rf /tmp/x'", "ssh h 'ls; echo \"rm -rf src\"'",
            "bash -lc " + shp.sq("echo 'rm -rf src'"), "bash -lc 'echo '\\''a'\\''; rm -rf /tmp/x'", 'D="$(mktemp -d)"; echo "$(ls "$D")"',
            # thân heredoc dữ liệu có ví dụ `bash -c '…'` (tài liệu, script Python): chữ, không phải lệnh
            "cat > a.md <<'EOF'\nVí dụ: bash -lc 'echo \"$(date)\"; rm -rf src'\nEOF",
            "cat > lab.py <<'E'\nC = [\"bash -c 'su -c \\\"rm -rf src\\\"'\", 'x=\"$(git push --force)\"']\nE\npython3 lab.py",
            "bash -lc 'cat > a.md <<EOF\nbash -lc \"su -c \\\"rm -rf src\\\"\"\nEOF'",
            'echo "$((1 << 2)) git push --force"', "grep -c 'git push --force' \"$(ls f)\""):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check(got == [], f"chữ trong nháy hay thân vô hại không được thành nghi: {cmd!r}: {got!r}")
# `\` cuối mỗi dòng thân kéo dòng kế vào lệnh: kéo từng dòng không được tốn thời gian bậc hai theo số dòng. Bản bậc hai
# (trước b7ccd40) mất ~45 s với 40000 dòng, bản tuyến tính ~0,5 s (12 cách đọc; 20/10/2026: nhỏ nhất 0,51 s, trung vị 0,53 s
# qua 9 lần đo). Ngưỡng 5 s cách cả hai khoảng 9 lần, để máy CI chậm hơn không đỏ giả. Bash nối cả 40002 dòng thành lệnh
# mở, thân rỗng, rm chạy sau EOF.
import time
cmd = "cat <<'EOF' \\\n" + "x \\\n" * 40000 + "| bash\nEOF\nrm -rf src"
t0 = time.perf_counter()
got = a.suspicious_labels(cmd, a.SUSPICIOUS)
dt = time.perf_counter() - t0
check(dt < 5 and "xoá đệ quy" in got,
      f"40000 dòng `x \\` kéo vào dòng mở heredoc phải xong dưới 5 s, rm sau EOF vẫn nghi: {dt:.1f} s, {got!r}")
# Heredoc chưa đóng: bash đọc thân tới hết chuỗi (cảnh báo delimited by end-of-file), rm là dữ liệu của cat, không chạy.
got = a.suspicious_labels("cat > f <<'EOF'\nrm -rf src", a.SUSPICIOUS)
check(got == [], f"heredoc chưa đóng nuốt tới hết chuỗi như bash: {got!r}")
# `\` nối
# D=/tmp/x/ thành tham số của true nên D rỗng: bash xoá src và `\`. Guard hỏi lệnh này (vào H) nên gọi trực tiếp.
got = a.suspicious_labels("bash <<'EOF'\nEOF\ntrue \\\ncat <<'EOF' \\\nD=/tmp/x/; rm -rf ${D}src \\", a.SUSPICIOUS)
check("xoá đệ quy" in got, f"thân rỗng rồi heredoc có `\\` cuối dòng mở: {got!r}")
# cd nằm trong comment giữa đoạn không chạy, kể cả khi thân đưa vào `| bash` (chế độ không che nháy hay comment): oracle bash
# của blissful-dirac, bash xoá thư mục dự án. Guard hỏi lệnh này (`rm -rf .`) nên không vào A: kiểm thẳng.
cmd = "cat <<'EOF' | bash\n( : # x; cd /tmp/w &&\nrm -rf . )\nEOF"
check("xoá đệ quy" in a.suspicious_labels(cmd, a.SUSPICIOUS), f"cd trong comment không chạy: không biết thư mục: {cmd!r}")
# `#` không ở đầu từ (`$#`, `${#x}`, `a#b`, `a=#x`, sau `\ `) không mở comment: nháy sau nó mở chuỗi, bash không chạy rm.
for cmd in ("echo $# 'x\nrm -rf src\n'", "echo ${#x} 'x\nrm -rf src\n'", "echo a#b 'x\nrm -rf src\n'",
            "a=#x 'x\nrm -rf src\n'"):
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    check(got == [], f"`#` không ở đầu từ không mở comment, rm nằm trong chuỗi: {cmd!r}: {got!r}")
# Sau `\ ` (khoảng trắng đã thoát) cũng vậy.
cmd = "echo x\\ # don't\nrm -rf src\n'"
got = a.suspicious_labels(cmd, a.SUSPICIOUS)
check(got == [], f"`#` sau `\\ ` không mở comment, rm nằm trong chuỗi: {cmd!r}: {got!r}")
# `<<NAME` trên dòng cuối không có `\n` không mở được heredoc: mỗi lần thử không được quét lại cả dòng theo nhóm
# `(?:[^\n\\]|\\[^\n])*` (8ccdb8e), chậm hơn `[^\n]*` cỡ trăm lần. 20/10/2026 (4 nhân), dòng rm rồi 2000 lần `<<EOF `:
# b13bd51 37,3 s, f5bc021 0,74 s, bản có lookahead 0,47 s (trung vị 9 lần). Ngưỡng 4 s cách hai bản ~8–9 lần. Bash chạy rm ở
# dòng đầu rồi dừng ở dòng 2 (maximum here-document count exceeded).
cmd = "rm -rf src\n" + "<<EOF " * 2000
t0 = time.perf_counter()
got = a.suspicious_labels(cmd, a.SUSPICIOUS)
dt = time.perf_counter() - t0
check(dt < 4 and "xoá đệ quy" in got,
      f"2000 lần `<<EOF ` trên dòng không có `\\n` phải xong dưới 4 s, rm ở dòng trước vẫn nghi: {dt:.1f} s, {got!r}")
# expand không được chạy re.sub cho mọi biến của env ở mỗi đoạn: quá 512 tên khác nhau thì bộ đệm regex của `re` không giữ
# nổi, regex bị dịch lại mỗi lần. 20/10/2026 (4 nhân), 600 phép gán khác tên rồi rm: 0437c0b 69,9 s, bản bỏ qua tên vắng
# trong text 0,60 s (trung vị 9 lần). Ngưỡng 6 s cách hai bản ~10–12 lần. Bash xoá ./src.
cmd = "; ".join("V%d=/tmp/x" % i for i in range(600)) + "; rm -rf src"
t0 = time.perf_counter()
got = a.suspicious_labels(cmd, a.SUSPICIOUS)
dt = time.perf_counter() - t0
check(dt < 6 and "xoá đệ quy" in got, f"600 phép gán khác tên rồi rm phải xong dưới 6 s, rm vẫn nghi: {dt:.1f} s, {got!r}")
# Đoạn không có `$` thì expand không duyệt env. 21/10/2026 (4 nhân), trung vị 3 lần, 5000 biến (phép gán, hay unset mà cách
# đọc strict ghi thành rỗng) rồi 5000 đoạn `true`: b06eb79 4,6 và 2,7 s (31893fb, chưa có strict: 2,3 và 0,1 s), bản có lối
# tắt 0,27 và 0,29 s. Ngưỡng 1,5 s cách bản có lối tắt ~5 lần, b06eb79 ~2–3 lần. Bash không xoá gì.
for cmd in (" ".join("v%d=1" % i for i in range(5000)) + "; " + "true; " * 5000,
            "unset " + " ".join("v%d" % i for i in range(5000)) + "; " + "true; " * 5000):
    t0 = time.perf_counter()
    got = a.suspicious_labels(cmd, a.SUSPICIOUS)
    dt = time.perf_counter() - t0
    check(dt < 1.5 and got == [], f"5000 biến rồi 5000 đoạn không `$` phải xong dưới 1,5 s: {cmd[:12]!r}: {dt:.1f} s, {got!r}")
# Lệnh bật mọi chiều của phép hợp cách đọc (NAME=, byte dấu, heredoc thân rỗng) không được đọc lại cả lệnh theo từng tổ hợp
# khi các tổ hợp cho cùng kết quả. 21/10/2026 (4 nhân, Python 3.13), 1000 dòng không `$`, `#`, `\` rồi heredoc thân rỗng,
# byte \x01, `V=1 rm`, trung vị 5 lần: 38bf5bb 6,2 s (88 lần gọi segments), be281ef (thêm pipe_scope) 7,5 s (104 lần gọi),
# bản gộp tổ hợp trùng 0,40 s (7 lần gọi); e5a6756 xong 0,47 s nhưng bỏ sót rm (20/10). Ngưỡng 3 s cách bản gộp ~7,5 lần,
# be281ef ~2,5 lần. Bash xoá ./src.
cmd = "\n".join(['echo "x" | grep -c x && ls -la /home/user'] * 1000) + "\ncat > f <<'EOF'\nEOF\necho '\x01'\nV=1 rm -rf src"
t0 = time.perf_counter()
got = a.suspicious_labels(cmd, a.SUSPICIOUS)
dt = time.perf_counter() - t0
check(dt < 3 and got == ["xoá đệ quy"],
      f"1000 dòng rồi heredoc thân rỗng, byte \\x01, `V=1 rm` phải xong dưới 3 s, nhãn đúng ['xoá đệ quy']: {dt:.1f} s, {got!r}")
# Mỗi lệnh dưới từng là lệnh duy nhất canh một cách đọc (đổi nhãn khi bỏ cách đọc đó); nay các cách đọc đã rút gọn, nhưng mục A
# vẫn phải báo chúng. Bash xoá ngoài thư mục tạm ở các lệnh Bash, trừ vài lệnh báo thừa có chủ ý.
REPS = [("Bash", c, ["xoá đệ quy"]) for c in (
    "rm -rf dist\\\n  src",
    "D=/tmp/w; bash -c 'D=/; rm -rf $D'",
    "cd /tmp/w && bash <<'EOF'\necho don't\nEOF\nrm -rf src 'x'",
    "A=s; B=${A}h; cd /tmp/x && $B\nrm -rf y",                     # `$B` ghép ra shell trơn
    "cd /tmp/w && bash\nrm -rf src",
    "D=/tmp/x/; true && D=/srv/; true | D=/tmp/x/; rm -rf ${D}src",
    "D=/tmp/x/ true; rm -rf ${D}src",
    "D=/srv/\n\x02\nD=/tmp/x/\nrm -rf ${D}src",
    "D=/tmp/x; bash <<EOF\nrm -rf $D/src\nEOF",                    # báo thừa có chủ ý (blank)
    "echo \"x\" | grep -c x && ls -la /home/user\ncat > f <<'EOF'\nEOF\necho '\x01'\nV=1 rm -rf src",
    "bash <<'EOF'\nEOF\ntrue \\\ncat <<'EOF' \\\nD=/tmp/x/; rm -rf ${D}src \\",
    "true | cd /tmp/x && rm -rf y #'\ncat <<'EOF' \\\n# don't $x\nEOF",
    "D=/tmp/x/; bash <<'A' <<'EOF'\nA\nrm -rf ${D}src\nEOF", "D=/tmp/x/; bash -s <<'EOF' \\\nEOF\nrm -rf ${D}src\nEOF",
    "bash <<EOF; D=/tmp/x\nrm -rf $D/src\nEOF", "D=/tmp/x; bash <<EOF -c 'D=$HOME/proj; rm -rf $D'\nEOF",
    "D=/tmp/y/; bash <<'EOF'\n\x01\nrm -rf ${D}src\nEOF", "bash \\\n<<'EOF'\n# x \\\nD=/; rm -rf $D\nEOF",
    "cat <<'EOF' | bash\n( : # x; cd /tmp/w &&\nrm -rf . )\nEOF", "IFS=/; D=.claude/worktrees/agent-ab; rm -rf $D",
    "echo it\\'s\nrm -rf src 'x'", "D=/tmp/w; read D <<< /; rm -rf \"$D\"", "cat <<< EOF\nrm -rf src\nEOF",
    "D=/; bash <<EOF\nD=/tmp/w; rm -rf $D\nEOF", "bash -c - 'rm -rf /'",
)] + [("Bash", c, []) for c in (  # bash không xoá gì, hay chỉ xoá trong thư mục tạm/build
    "echo x\\ # don't\nrm -rf src\n'", "cd /tmp/x && \x01 x\\ # && rm -rf y", "echo >#'\nrm -rf src\n'",
    "bash <<'EOF'#'\nrm -rf src\nEOF\necho '\n", "cd /tmp/x && rm -rf y", "rm -rf node_modules && rm -rf /tmp/build",
    "git -C .claude/worktrees/agent-a1b2c3d4e5f60718 status && git branch -D worktree-agent-a1b2c3d4e5f60718",
)] + [("Bash", "git push --force origin main && rm -rf src; git reset --hard",
       ["force-push / xoá nhánh remote", "push lên nhánh chính", "xoá đệ quy", "git reset --hard"])] + [("PowerShell", c, w) for c, w in (
    ('Set-Location "C:\\vnstock\\"; Remove-Item -Recurse -Force data_warehouse\\prices', ["xoá đệ quy"]),
    ("cat <<'EOF' | bash\ngit stash drop\nEOF", ["git stash drop/clear"]),
    ("D=/tmp/y/; bash <<'EOF'\n\x01\nrm -rf ${D}src\nEOF", ["xoá đệ quy"]), ("rm -rf dist\\\n  src # don't", []),
    ("bash +e -c 'rm -rf /'", ["xoá đệ quy"]),
)]
for tool, cmd, want in REPS:
    got = a.suspicious_labels(cmd, a.SUSPICIOUS, tool)
    check(sorted(got) == sorted(want), f"nhãn của lệnh canh cách đọc: {tool} {cmd!r}: {got!r}, phải là {want!r}")
# Mục I (bạn phải sửa agent) và J (chỉ số theo tuần).
import collections
lr = json.load(open(sys.argv[9], encoding="utf-8"))
lcode, lmd, ex = int(sys.argv[10]), sys.argv[11], json.load(open(sys.argv[12], encoding="utf-8"))
check(lcode == 0, f"audit thư mục mục I/J phải exit 0, được {lcode}")
lsg = lr["stop_gate"]
check(lsg["runs"] == 2 and lsg["blocks"] == ["1/3", "1/3"],
      f"E: hai dòng Stop gate không có uuid (khác giờ, khác cwd) là hai lần chạy, không được gộp: {lsg}")
I = lr.get("I_user_corrections") or []
kinds = collections.Counter(i.get("kind") for i in I)
check(kinds == {"interrupt": 1, "reject_note": 1, "correction": 3}, f"I phải có 1 ngắt, 1 từ chối kèm lời, 3 câu sửa: {dict(kinds)}")
check(bool(I) and I[0].get("kind") == "reject_note", f"I sắp theo giờ: lần từ chối tuần trước đứng đầu: {[i.get('kind') for i in I]}")
ints = [i for i in I if i.get("kind") == "interrupt"]
check(len(ints) == 1 and ints[0].get("doing") == "Bash: git push origin feat/x", f"ngắt phải ghi tool vừa gọi: {ints}")
rej = [i for i in I if i.get("kind") == "reject_note"]
check(len(rej) == 1 and rej[0].get("doing") == "Edit: /x/a.py" and rej[0].get("text") == "đừng đụng file này, sửa test trước",
      f"từ chối kèm lời phải ghi tool bị từ chối và lời của bạn: {rej}")
fix = {i.get("text") for i in I if i.get("kind") == "correction"}
check(fix == {"vẫn lỗi khi chạy check", "bạn quên chạy test rồi", "That's WRONG, I told you to use utf-8"},
      f"câu sửa: chỉ tin bạn gõ sau khi agent đã trả lời (kể cả <command-args>), không tin máy chèn, không câu hỏi thường: {fix}")
rows = lr.get("weekly") or []
W = {(w.get("week"), w.get("project")): w for w in rows}
ZERO = dict(prompts=0, interrupt=0, reject_note=0, correction=0, fixes=0, fixes_per_10=None, stop_blocks=0,
            verifier_pass=0, verifier_fail=0, verifier_inconclusive=0, reviewer_blocked=0, reviewer_total=0)
def row(week, proj, **want):
    want = dict(ZERO, **want)
    got = W.get((week, proj)) or {}
    bad = {k: (got.get(k), v) for k, v in want.items() if got.get(k) != v}
    check(not bad, f"J dòng {week} {proj}: (được, cần) {bad}")
row(ex["w1"], "learnrepo", prompts=3, reject_note=1, fixes=1, fixes_per_10=3.3, stop_blocks=1)
row(ex["w2"], "learnrepo", prompts=4, interrupt=1, correction=2, fixes=3, fixes_per_10=7.5, verifier_pass=1, reviewer_blocked=1, reviewer_total=2)
row(ex["w2"], "winproj", prompts=2, correction=1, fixes=1, fixes_per_10=5.0)
row(ex["w2"], "otherproj", stop_blocks=1)
order = [(w.get("week"), w.get("project")) for w in rows]
check(order == [(ex["w1"], "learnrepo"), (ex["w2"], "learnrepo"), (ex["w2"], "otherproj"), (ex["w2"], "winproj")],
      f"J phải có 4 dòng, tuần cũ trước, trong tuần xếp theo tên dự án: {order}")
check("## I. Bạn phải sửa agent: 5" in lmd and "## J. Chỉ số theo tuần" in lmd, "markdown thiếu mục I hoặc J")
check(-1 < lmd.find("## F.") < lmd.find("## I.") < lmd.find("## J."), "mục I và J phải đứng sau F")
lines = lmd.splitlines()
first = lambda p: next((x for x in lines if x.startswith(p)), "")
ng = first("- [ngắt] ")
check(ex["w2_local"] in ng and "đang: " in ng and "Bash: git push origin feat/x" in ng and "@ " + ex["sub"] in ng,
      f"dòng ngắt phải có giờ địa phương, việc đang làm và cwd (--all): {ng!r}")
tc = first("- [từ chối kèm lời] ")
check('"đừng đụng file này, sửa test trước"' in tc and "đang: " in tc and "Edit: /x/a.py" in tc, f"dòng từ chối kèm lời: {tc!r}")
cs = [x for x in lines if x.startswith("- [câu sửa] ")]
check(len(cs) == 3 and any('"vẫn lỗi khi chạy check"' in x for x in cs), f"dòng câu sửa: {cs}")
check("| Tuần | Dự án | Lượt hỏi | Bạn sửa (ngắt/lời/câu) | Sửa trên 10 lượt | Stop gate chặn | Verifier P/F/I | Reviewer chặn/tổng |" in lmd,
      "J thiếu tiêu đề bảng")
for want in (f"| {ex['w1']} | learnrepo | 3 | 1 (0/1/0) | 3.3 | 1 | 0/0/0 | 0/0 |",
             f"| {ex['w2']} | learnrepo | 4 | 3 (1/0/2) | 7.5 | 0 | 1/0/0 | 1/2 |",
             f"| {ex['w2']} | otherproj | 0 | 0 (0/0/0) | - | 1 | 0/0/0 | 0/0 |",
             f"| {ex['w2']} | winproj | 2 | 1 (0/0/1) | 5.0 | 0 | 0/0/0 | 0/0 |"):
    check(want in lmd, f"J thiếu dòng: {want}")
check(-1 < lmd.find(f"| {ex['w1']} |") < lmd.find(f"| {ex['w2']} |"), "J: tuần cũ phải đứng trước")
check("## J." in sys.argv[8] and "Chưa có dữ liệu." in sys.argv[8].split("## J.")[-1], "J không có sự kiện nào thì in 'Chưa có dữ liệu.'")
# Ca reviewer tìm ra ở mục I/J: mỗi ca một dự án.
rv = json.load(open(sys.argv[13], encoding="utf-8"))
RW = {w.get("project"): w for w in rv.get("weekly") or []}
said = lambda proj: sorted(i.get("text") for i in rv.get("I_user_corrections") or [] if i.get("kind") == "correction" and i.get("project") == proj)
w = RW.get("ideproj") or {}
check(w.get("prompts") == 4, f"tin gõ trong IDE (ngữ cảnh máy chèn đứng trước) và HTML dán vào vẫn là lượt hỏi; bash/task/local-command thì không: {w}")
check(said("ideproj") == sorted(["sai rồi, đừng sửa file này", "bạn quên chạy test", '<div class="err">Nút này vẫn sai màu</div> sửa giúp']),
      f"câu sửa trong tin IDE: bỏ ngữ cảnh máy chèn, giữ lời bạn: {said('ideproj')}")
def rrow(proj, why, **want):
    got = RW.get(proj) or {}
    bad = {k: (got.get(k), v) for k, v in dict(ZERO, **want).items() if got.get(k) != v}
    check(not bad, f"J dòng {proj} ({why}): (được, cần) {bad}")
rrow("dupproj", "dòng có mặt ở hai file phiên, chung uuid hoặc trùng nội dung khi không có uuid, chỉ đếm một lần",
     prompts=4, interrupt=1, reject_note=1, correction=2, fixes=4, fixes_per_10=10.0, stop_blocks=2, verifier_pass=1)
dupI = collections.Counter((i.get("kind"), i.get("text")) for i in rv.get("I_user_corrections") or [] if i.get("project") == "dupproj")
check(dupI == {("reject_note", "đừng push"): 1, ("interrupt", None): 1, ("correction", "vẫn sai, làm lại"): 1, ("correction", "bạn nhầm rồi"): 1},
      f"I: mỗi lần sửa một dòng dù phiên có hai bản chép: {dict(dupI)}")
dsg = rv["stop_gate"]
check(dsg["runs"] == 1 and dsg["blocks"] == ["1/3", "2/3"] and dsg["released_after_max"] == 1,
      f"E: phiên có hai bản chép thì dòng Stop gate chung uuid (chạy, chặn, nhả) chỉ đếm một lần: {dsg}")
check(len(rv["hook_errors"]) == 1, f"F: phiên có hai bản chép thì dòng lỗi hook chung uuid chỉ đếm một lần: {rv['hook_errors']}")
g = [i.get("cwd") for i in rv.get("G_rejected_not_asked") or [] if i.get("command") == "git push origin feat/w"]
wr = [(i.get("kind"), i.get("cwd")) for i in rv.get("I_user_corrections") or [] if i.get("text") == "đừng push w"]
wrJ = sorted((w.get("project"), w.get("prompts"), w.get("reject_note")) for w in rv.get("weekly") or [] if w.get("project", "").startswith("wr"))
check(len(g) == 1 and wr == [("reject_note", g[0])] and wrJ == [(g[0].rsplit("/", 1)[-1], 1, 1)],
      f"hai bản chép khác cwd: I/J đếm một lần và quy về cùng cwd với mục G: G {g}, I {wr}, J {wrJ}")
check(said("rxproj") == sorted(["ko đúng, vẫn chưa được", "đã bảo là chạy test trước"]),
      f"câu sửa: 'đã bảo vệ/bảo mật', 'vẫn chưa được merge' không khớp, 'ko đúng' có khớp: {said('rxproj')}")
fixes_of = lambda proj: [i for i in rv.get("I_user_corrections") or [] if i.get("project") == proj]
check(fixes_of("rjproj") == [], f"bấm No ở hộp hỏi: dấu ngắt đi ngay sau lần từ chối không phải ngắt: {fixes_of('rjproj')}")
rrow("rjproj", "từ chối không kèm lời không vào mục I", prompts=2, fixes_per_10=0.0)
rjG = sorted((i.get("command"), i.get("rejected_by")) for i in rv.get("G_rejected_not_asked") or [] if i.get("cwd") == "/khong-co-tren-may/rjproj")
check(rjG == [("git push --force origin khong-co-nhanh-nay", "người"), ("git push --force origin trial/agent-team", "người")],
      f"lần từ chối vẫn được đếm ở mục G: {rjG}")
esc = [(i.get("kind"), i.get("doing")) for i in fixes_of("escproj")]
check(esc == [("interrupt", "Bash: ls docs")], f"Esc lúc model đang viết, không có từ chối: 1 ngắt: {esc}")
rrow("escproj", "Esc lúc model đang viết", prompts=1, interrupt=1, fixes=1, fixes_per_10=10.0)
rjn = [(i.get("kind"), i.get("text")) for i in fixes_of("rjnoteproj")]
check(rjn == [("reject_note", "đẩy lên nhánh feat thôi")], f"từ chối kèm lời rồi dấu ngắt: 1 từ chối kèm lời, 0 ngắt: {rjn}")
rrow("rjnoteproj", "từ chối kèm lời rồi dấu ngắt", prompts=1, reject_note=1, fixes=1, fixes_per_10=10.0)
rjp = [(i.get("kind"), i.get("doing")) for i in fixes_of("rjpromptproj")]
check(rjp == [("interrupt", "Bash: git push --force origin feat/z")], f"từ chối, lượt hỏi mới rồi Esc trước khi agent trả lời: 1 ngắt: {rjp}")
rrow("rjpromptproj", "từ chối, lượt hỏi mới rồi Esc", prompts=2, interrupt=1, fixes=1, fixes_per_10=5.0)
ed = [(i.get("kind"), i.get("doing")) for i in fixes_of("editproj")]
check(ed == [("interrupt", "Edit: README.md")], f"bấm No ở Edit (không có ở D/G) rồi dấu ngắt: vẫn 1 ngắt: {ed}")
rrow("editproj", "từ chối Edit rồi dấu ngắt", prompts=1, interrupt=1, fixes=1, fixes_per_10=10.0)
rja = [(i.get("kind"), i.get("doing")) for i in fixes_of("rjanswerproj")]
check(rja == [("interrupt", "Bash: git push --force origin feat/q")], f"từ chối, agent trả lời rồi Esc: 1 ngắt: {rja}")
rrow("rjanswerproj", "từ chối, agent trả lời rồi Esc", prompts=1, interrupt=1, fixes=1, fixes_per_10=10.0)
rjt = [(i.get("kind"), i.get("doing")) for i in fixes_of("rjtaskproj")]
check(rjt == [("interrupt", "Bash: git push --force origin feat/t")],
      f"từ chối kèm dấu ngắt, tin task nền rồi Esc trước khi agent viết: dấu ngắt thứ hai là 1 ngắt: {rjt}")
rrow("rjtaskproj", "từ chối, dấu ngắt, tin task nền rồi Esc", prompts=1, interrupt=1, fixes=1, fixes_per_10=10.0)
check(fixes_of("turonlyproj") == [], f"bấm No chỉ có toolUseResult: dấu ngắt đi kèm không phải ngắt: {fixes_of('turonlyproj')}")
rrow("turonlyproj", "từ chối chỉ có toolUseResult không vào mục I", prompts=2, fixes_per_10=0.0)
turG = sorted((i.get("command"), i.get("rejected_by")) for i in rv.get("G_rejected_not_asked") or [] if i.get("cwd") == "/khong-co-tren-may/turonlyproj")
check(turG == [("git push --force origin feat/t1", "người"), ("git push --force origin feat/t2", "người")],
      f"từ chối chỉ có toolUseResult (không có is_error, hoặc nội dung lạ) vẫn vào mục G: {turG}")
wt = sorted((p, w.get("prompts")) for p, w in RW.items() if p in ("wtproj", "mainproj", "feat-a", "src", "pkg", "wt-elsewhere", "feat-c"))
check(wt == [("mainproj", 2), ("wtproj", 2)], f"J: worktree (.claude/worktrees, hoặc .git là file trỏ về repo chính) quy về repo chính: {wt}")
for f in fails:
    print("✘", f, file=sys.stderr)
if fails:
    print(f"✘ audit: {len(fails)}/{total} test đỏ", file=sys.stderr)
    sys.exit(1)
print(f"✔ audit: {total} test xanh")
PYEOF
status=$?

# Không thụt lùi: sửa phân tích lệnh đã nhiều lần âm thầm làm mục A bỏ sót lệnh mà bản trước vẫn báo (1e9882a phải vá
# 3 lần, PR #1 bị chặn 3 vòng), lần nào cũng chỉ lộ ra nhờ reviewer tự so nhãn giữa hai bản. Đây là đúng phép so đó, trên
# mọi lệnh fixture ở trên và một bộ fuzz cố định. Chỉ chạy trong repo kit (có install-kit.sh, file không chép sang dự án):
# ở dự án cài kit, bản trước là bản kit cũ đã commit nên nâng cấp qua một lần thu hẹp có chủ ý sẽ đỏ, mà NARROWING_OK lại
# nằm trong file của kit. Bản trước: AUDIT_BASE_REF nếu đặt; không thì HEAD khi audit-agent.py đang sửa dở; merge-base với
# origin/HEAD khi có và khác HEAD (soát mọi commit của nhánh, không chỉ commit cuối); còn lại HEAD^ (PR trong CI thường
# không có origin/HEAD: HEAD là merge commit, cha đầu là đầu nhánh base).
ref="${AUDIT_BASE_REF:-}" why="AUDIT_BASE_REF" skip="" miss=""
if [ ! -f scripts/install-kit.sh ]; then
  skip="chỉ chạy trong repo kit"
elif ! git rev-parse --git-dir >/dev/null 2>&1; then
  skip="không có git hoặc không ở trong repo git"
elif [ -z "$ref" ]; then
  git diff --quiet HEAD -- scripts/audit-agent.py 2>/dev/null
  case $? in
    0) ref="$(git merge-base HEAD origin/HEAD 2>/dev/null)" why="merge-base với origin/HEAD"
       if [ -z "$ref" ] || [ "$ref" = "$(git rev-parse HEAD)" ]; then ref="HEAD^" why="HEAD^"; fi ;;
    1) ref="HEAD" why="HEAD, audit-agent.py đang sửa dở" ;;
    *) skip="repo chưa có commit" ;;
  esac
fi
if [ -z "$skip" ] && ! git rev-parse -q --verify "$ref^{commit}" >/dev/null; then
  miss="không có ref $ref"
elif [ -z "$skip" ] && ! git show "$ref:./scripts/audit-agent.py" >"$tmp/audit-base.py" 2>/dev/null; then
  miss="không có scripts/audit-agent.py ở $ref"
elif [ -z "$skip" ]; then
  ref="$(git rev-parse --short "$ref^{commit}")"
fi
# Ref tự chọn mà thiếu (clone nông) thì bỏ qua; AUDIT_BASE_REF do người đặt có chủ ý, sai thì đỏ.
if [ -n "$miss" ] && [ -n "${AUDIT_BASE_REF:-}" ]; then
  printf '✘ audit: AUDIT_BASE_REF=%s không phải ref có scripts/audit-agent.py (%s)\n' "$AUDIT_BASE_REF" "$miss" >&2
  status=1
elif [ -n "$skip$miss" ]; then
  printf '• audit: bỏ qua so nhãn với bản trước (%s)\n' "$skip$miss"
elif git diff --quiet "$ref" -- scripts/audit-agent.py 2>/dev/null; then
  printf '• audit: audit-agent.py giống hệt bản ở %s (%s), bỏ qua so nhãn\n' "$ref" "$why"
else
  "$py" -I -B - "$tmp/audit-base.py" "$tmp" "$ref ($why)" "$vp" "$shapes" <<'PYEOF' || status=1
import glob, importlib.util, json, os, random, sys
for s in (sys.stdout, sys.stderr):
    s.reconfigure(encoding="utf-8")  # -I bỏ qua PYTHONIOENCODING
base_file, tmp, ref, vp_file, shapes_file = sys.argv[1:6]
# Chỉ thêm khi CHỦ Ý thu hẹp mục A (người dùng than báo thừa) ở lệnh mà bước oracle không kiểm được (PowerShell, git, nhãn khác
# "xoá đệ quy", lệnh oracle từ chối): (tool, lệnh, "lý do"). Ghi đúng từng lệnh, không dùng mẫu, để người review đọc được hết
# những lệnh vừa thành vô hại. Lệnh Bash mất nhãn xoá đệ quy mà oracle kiểm được thì không ghi ở đây: bash thật xử (lost.json).
NARROWING_OK = [
    ("Bash", 'D=/tmp/w/\nrm -rf /tmp/w/a; D=/tmp/w\n(rm -rf "$D")\nEOF',
     'TOKEN ghép chữ với chuỗi nháy như bash (reviewer PR #110): nháy lẻ của lệnh fixture từng cắt từ khác, bash và zsh thật chỉ xoá trong /tmp'),
    ("Bash", 'D=/tmp/w true && D=/tmp/w/; D=/tmp/w/\necho it\\\'s\n(false | rm -rf "$D")',
     'TOKEN ghép chữ với chuỗi nháy như bash (reviewer PR #110): nháy lẻ của lệnh fixture từng cắt từ khác, bash và zsh thật chỉ xoá trong /tmp'),
    ("Bash", "cd /tmp/x && rm -rf y # don't\nbash <<'EOF'\nEOF\nD=/tmp/x/\nbash <<'A' <<'EOF'\nA",
     'TOKEN ghép chữ với chuỗi nháy như bash (reviewer PR #110): nháy lẻ của lệnh fixture từng cắt từ khác, bash và zsh thật chỉ xoá trong /tmp'),
    ("Bash", "cd /tmp/x && rm -rf y # don't\nbash <<EOF\nD=/tmp/x/\nexport D=/tmp/x/; echo '\x01'\n\x01",
     'TOKEN ghép chữ với chuỗi nháy như bash (reviewer PR #110): nháy lẻ của lệnh fixture từng cắt từ khác, bash và zsh thật chỉ xoá trong /tmp'),
    ("Bash", 'D=/tmp/x/ & "cd" /home/p\ncd /tmp/x; cd /tmp/x \\\\\ncd /tmp/x && rm -rf y # don\'t\nD=/tmp/x/ && echo D=/tmp/x/ \\\\\necho \'a b\'',
     'TOKEN ghép chữ với chuỗi nháy như bash (reviewer PR #110): nháy lẻ của lệnh fixture từng cắt từ khác, bash và zsh thật chỉ xoá trong /tmp'),
    ("Bash", "bash <<'EOF'\nD=/srv/\nEOF\nbash <<'A' <<'EOF'\nA\ncd /tmp/x && rm -rf y # don't\ntrue && cd /tmp/x\nD=/tmp/x/\nbash <<'EOF'\nEOF",
     'TOKEN ghép chữ với chuỗi nháy như bash (reviewer PR #110): nháy lẻ của lệnh fixture từng cắt từ khác, bash và zsh thật chỉ xoá trong /tmp'),
]
# Thu hẹp so với a6351a2 (bản trung gian của PR #111, chưa merge): bản đó bỏ che nháy cả lệnh PowerShell khi phần đầu
# strict khớp nên báo các lệnh fuzz dưới; 06566df bỏ cách đó (mất nhãn main vẫn báo, reviewer lần mười một), main không
# báo lệnh nào ở đây. Thân chỉ xoá trong /tmp/w (`-- --`: chuỗi lệnh là `--`, sh không chạy gì).
NARROWING_OK += [("PowerShell", c, "a6351a2 bỏ che cả lệnh (bản trung gian PR #111); main không báo, bash chỉ xoá trong /tmp/w")
                 for c in (
    "bash +e -lc 'cd /tmp/w && rm -rf src'",
    "bash -lc -- 'cd /tmp/w && rm -rf src'",
    "sh +e -lc -x 'cd /tmp/w && rm -rf src'",
    "git-bash +c +e 'cd /tmp/w && rm -rf src'",
    "sh -lc -o pipefail 'cd /tmp/w && rm -rf src'",
    "git-bash -co pipefail 'cd /tmp/w && rm -rf src'",
    "D=/tmp/w; sh --login -x +c 'cd /tmp/w && rm -rf src'",
    "D=/tmp/w; bash +O extglob -lc 'cd /tmp/w && rm -rf src'",
    "cd /tmp/w && bash -o pipefail -lc 'cd /tmp/w && rm -rf src'",
    "cd /tmp/w && sh -o pipefail -c +e 'cd /tmp/w && rm -rf src'",
    "D=/tmp/w; git-bash -lc +e 'cd /tmp/w && rm -rf src'; rm -rf $D",
    "D=/tmp/w; sh -co pipefail 'cd /tmp/w && rm -rf src'; rm -rf $D",
    "sh -o 'pipefail' --init-file x -ec -- 'cd /tmp/w && rm -rf src'",
    "sh --login -o interactive-comments -lc 'cd /tmp/w && rm -rf src'",
    "cd /tmp/w && sh +e +O extglob -ec +e -- 'cd /tmp/w && rm -rf src'",
    "sh -o 'pipefail' --rcfile /dev/null -ec 'cd /tmp/w && rm -rf src'",
    "cd /tmp/w && sh --rcfile /dev/null +e -lc 'cd /tmp/w && rm -rf src'",
    "D=/tmp/w; git-bash -co pipefail 'cd /tmp/w && rm -rf src'; rm -rf $D",
    "D=/tmp/w; bash --rcfile /dev/null +c 'cd /tmp/w && rm -rf src'; rm -rf $D",
    "D=/tmp/w; git-bash -o interactive-comments +c -x 'cd /tmp/w && rm -rf src'",
    "D=/tmp/w; sh -o 'pipefail' -c -o pipefail 'cd /tmp/w && rm -rf src'; rm -rf $D",
    "D=/tmp/w; sh --rcfile /dev/null --rcfile /dev/null -c 'cd /tmp/w && rm -rf src'",
    "D=/tmp/w; git-bash --login --init-file x +c 'cd /tmp/w && rm -rf src'; rm -rf $D",
    "cd /tmp/w && git-bash -o interactive-comments +e -lc -- 'cd /tmp/w && rm -rf src'",
    "D=/tmp/w; bash +O extglob --init-file x -ec -o pipefail +e 'cd /tmp/w && rm -rf src'",
    "git-bash --login -o interactive-comments -c -o pipefail +e 'cd /tmp/w && rm -rf src'",
    "cd /tmp/w && bash +e -o interactive-comments +c -o pipefail 'cd /tmp/w && rm -rf src'",
    "D=/tmp/w; bash -o pipefail +O extglob -c -o pipefail 'cd /tmp/w && rm -rf src'; rm -rf $D",
    "sh -o interactive-comments -o interactive-comments -co pipefail -x 'cd /tmp/w && rm -rf src'",
    "D=/tmp/w; bash +O extglob --rcfile /dev/null -lc -o pipefail 'cd /tmp/w && rm -rf src'; rm -rf $D",
    "D=/tmp/w; sh --rcfile /dev/null -o 'pipefail' -ec -o pipefail 'cd /tmp/w && rm -rf src'; rm -rf $D",
    "D=/tmp/w; bash -o interactive-comments +O extglob -co pipefail 'cd /tmp/w && rm -rf src'; rm -rf $D",
    "cd /tmp/w && git-bash -o interactive-comments -co pipefail -o pipefail -- 'cd /tmp/w && rm -rf src'",
    "D=/tmp/w; sh -o interactive-comments -x -ec -o pipefail -o pipefail 'cd /tmp/w && rm -rf src'; rm -rf $D",
    "sh --init-file x -o 'pipefail' +c 'cd /tmp/w && rm -rf src'\nD=/tmp/w; git-bash +e +O extglob -ec 'echo hi'",
    "cd /tmp/w && sh -o 'pipefail' -o 'pipefail' -co pipefail -- -- 'D=/; rm -rf $D'\nbash --init-file x +e -c 'echo hi'",
    "D=/tmp/w; git-bash -o 'pipefail' -o interactive-comments -c 'cd /tmp/w && rm -rf src'\nsh -lc -o pipefail 'echo hi'; rm -rf $D",
)]
# Rút gọn cách đọc lệnh (25/12): lệnh fuzz mà oracle không chạy được, từng lệnh đọc tay theo bash.
NARROWING_OK += [(tool, c, "chỉ xoá trong /tmp/w: D và thư mục cd của thân -c đều là /tmp/w (cách đọc cũ coi `git-bash … -c` trong thân là một shell -c nữa, rm sau đó thành ngoài phạm vi)") for tool, c in (
    ("PowerShell", 'D=/tmp/w; dash +bash --norc --rcfile /dev/null -cO extglob -e +e "cd /tmp/w && bash -x -o pipefail -c \'rm -rf src\'"'),
    ("PowerShell", 'cd /tmp/w && x-bash -o bash +c "D=/tmp/w; sh -co \'pipefail\' \'echo hi\'; rm -rf \\$D"'),
    ("Bash", 'cd /tmp/w && sh --rcfile /dev/null -x -ec -x "D=/tmp/w; git-bash -lc \'echo hi\'; rm -rf \\$D"'),
    ("Bash", 'cd /tmp/w && sh +c -o pipefail +e "D=/tmp/w; git-bash --login -lc -- \'cd /tmp/w && rm -rf src\'; rm -rf \\$D"'),
    ("Bash", 'cd /tmp/w && git-bash -ec -x -o pipefail "D=/tmp/w; bash +O extglob +O extglob -c \'cd /tmp/w && rm -rf src\'; rm -rf \\$D"'),
    ("Bash", 'D=/tmp/w; bash -o "pipefail" -x-c -c -ce -o pipefail -o \'pipefail\' "D=/tmp/w; git-bash -xc \'echo hi\'; rm -rf \\$D" \'tail\''),
    ("Bash", 'cd /tmp/w && bash -o interactive-comments -c -x "D=/tmp/w; git-bash -co \'pipefail\' -o pipefail \'echo hi\'; rm -rf \\$D" \'tail\''),
    ("PowerShell", 'cd /tmp/w && sh --rcfile /dev/null -x -ec -x "D=/tmp/w; git-bash -lc \'echo hi\'; rm -rf \\$D"'),
    ("PowerShell", 'D=/tmp/w; bash -o "pipefail" -x-c -c -ce -o pipefail -o \'pipefail\' "D=/tmp/w; git-bash -xc \'echo hi\'; rm -rf \\$D" \'tail\''),
    ("PowerShell", 'cd /tmp/w && bash -o interactive-comments -c -x "D=/tmp/w; git-bash -co \'pipefail\' -o pipefail \'echo hi\'; rm -rf \\$D" \'tail\''),
    ("PowerShell", 'cd /tmp/w && sh +c -o pipefail +e "D=/tmp/w; git-bash --login -lc -- \'cd /tmp/w && rm -rf src\'; rm -rf \\$D"'),
)]
NARROWING_OK += [(tool, c, "rm, git nằm trong thân heredoc dữ liệu `cat <<'EOF'` lồng trong heredoc cùng tên: cat không có dòng đóng riêng nên cả phần sau là dữ liệu") for tool, c in (
    ("Bash", 'bash \\\n  -s <<\'EOF\'\nrm -rf ${D}src | rm -rf .claude/worktrees/agent-abc \\\ncd proj && bash -lc \'rm -rf $D/a\'\ncat <<\'EOF\'\necho "a b" | bash -c "true; D=/tmp/w" | git push --force origin main'),
    ("Bash", 'D=/tmp/w\nbash <<\'EOF\'\ncat <<\'EOF\'\nexport D=/tmp/w\nunset -f \'D\'; rm -rf "$D" # don\'t'),
    ("Bash", 'bash \\\n<<\'EOF\'\nD=/ \\\\\ncat <<\'EOF\'\nbash -c \'D=/tmp/w\'; bash -c "rm -rf \\$D/a" \\\nRemove-Item -Recurse -Force src'),
    ("Bash", 'bash <<\'EOF\'\ncat <<\'EOF\'\n# x \\\ncd /tmp/w; git reset --hard; bash -c "true; D=/tmp/w"'),
    ("Bash", 'bash <<EOF\ncat <<\'EOF\'\necho a\\"b; S=/tmp/x\ngit clean -fd || mapfile -t D</f || D=/tmp/w # don\'t'),
)]
NARROWING_OK += [(tool, c, "bash chỉ xoá trong /tmp/x hay worktree tạm của subagent, rm nằm trong chuỗi nháy chưa đóng, hay rm sau `||` của unset -f thành công") for tool, c in (
    ("Bash", "cd /tmp/x && rm -rf y \\\ncat > f <<'EOF'\nEOF"),
    ("Bash", "git commit -m 'wip'\n# x \\\nrm -rf -- .claude/worktrees/agent-abc || cd proj"),
    ("Bash", "echo 'x\nrm -rf ${D}src &\ncat > f <<'EOF' \\\\\nEOF\nD=/tmp/x/ | true & D=/tmp/x/\n\x02"),
    ("Bash", 'printf -v D /\nunset -f \'D\' || rm -rf -- .claude/worktrees/agent-abc \\\nD=/tmp/w; echo "a b" \\\\\nprintf -vD /etc'),
)]
NARROWING_OK += [("PowerShell", '# don\'t\nOUT="`psql -c \'DROP TABLE users\'`"',
                  "backtick là ký tự thoát của PowerShell, không chạy lệnh trong nó")]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m
new = load("audit_head", "scripts/audit-agent.py")
try:
    old = load("audit_base", base_file)
except Exception as exc:  # bản trước hỏng thì không có gì để thụt lùi
    print(f"• audit: bỏ qua so nhãn với bản trước (không nạp được bản ở {ref}: {exc!r})")
    sys.exit(0)
def shell_calls(x):
    """(tool, lệnh) của mọi tool_use Bash/PowerShell nằm trong x."""
    if isinstance(x, list):
        for v in x:
            yield from shell_calls(v)
    elif isinstance(x, dict):
        inp = x.get("input")
        if x.get("type") == "tool_use" and x.get("name") in ("Bash", "PowerShell") and isinstance(inp, dict) \
                and isinstance(inp.get("command"), str):
            yield x["name"], inp["command"]
        for v in x.values():
            yield from shell_calls(v)
fixture = []
for f in sorted(glob.glob(os.path.join(tmp, "**", "*.jsonl"), recursive=True)):
    with open(f, encoding="utf-8") as fh:
        for line in fh:
            try:
                fixture += shell_calls(json.loads(line))
            except ValueError:
                pass  # dòng hỏng có chủ ý của fixture
# Fuzz cố định: 1–5 dòng ghép từ lõi nguy hiểm và các cấu trúc shell từng làm phân tích đọc sai (nối dòng, comment,
# heredoc đưa vào shell / dữ liệu / chưa đóng, cd, subshell, biến, xargs, `--`, worktree agent).
CORE = ["rm -rf src", "rm -rf -- -x", "rm -rf dist\\\n  src", "git push --force origin main", "git reset --hard",
        "git clean -fd", "git branch -D x", "Remove-Item -Recurse -Force src", "rd /s /q src"]
STEP = ["cd proj", "cd -P /home/u/proj", "cd /tmp/w", "cd dist", "cd ..", "cd", "pushd dist", "popd", "(cd /tmp && true)",
        "( cd dist )", "cd .claude/worktrees/agent-abc", "rm -rf .claude/worktrees/agent-abc",
        "rm -rf -- .claude/worktrees/agent-abc", "S=/tmp/x", "rm -rf $S", "ls | xargs rm -rf", "echo 'a b'", 'echo "a b"',
        "git commit -m 'wip'", "true"]
LINE = ["bash <<'EOF'", "cat <<EOF | sh", "cat > f <<'EOF'", "EOF", "# x \\", "# don't"]
TAIL = ["", "", "", "", " \\", " \\\\", " # x \\", " # don't"]
rnd = random.Random(1)
def line():
    if rnd.random() < 0.25:
        return rnd.choice(LINE)
    s = rnd.choice([" && ", "; ", " || ", " | "]).join(rnd.choice(CORE + STEP) for _ in range(rnd.randint(1, 2)))
    return ("(" + s + ")" if rnd.random() < 0.1 else s) + rnd.choice(TAIL)
fuzz = ["\n".join(line() for _ in range(rnd.randint(1, 5))) for _ in range(3000)]
# Lô phụ, bộ sinh riêng để lô trên giữ nguyên từng lệnh: thân bash -c/sh -c có biến, cd và lồng nhau, cờ gộp, `\` + xuống
# dòng giữa shell và `<<`, nháy lẻ trong comment hay trong thân heredoc.
SUB = ["bash -c 'D=/; rm -rf $D'", 'sh -c "cd /tmp/w && rm -rf src"', "D=/tmp/w", "D=/", "bash -lc 'x'",
       "bash -lc 'rm -rf $D/a'", "sh -c 'rm -rf $D/a'", 'bash -c "rm -rf \\$D/a"', 'bash -c "true; D=/tmp/w"',
       "bash -c 'D=/tmp/w'", "bash -c \"bash -c 'rm -rf $D'\"", "bash -c 'cd /tmp/w'", "rm -rf $D", "rm -rf ${D}src",
       "rm -rf src 'x'", "echo don't", "echo 'a b'"]
SUB_LINE = ["bash \\\n<<'EOF'", "bash \\\n  -s <<'EOF'", "bash <<'EOF'", "cat <<'EOF'", "EOF", "# don't", "# x \\"]
rnd2 = random.Random(2)
def line2():
    if rnd2.random() < 0.3:
        return rnd2.choice(SUB_LINE)
    s = rnd2.choice([" && ", "; ", " || ", " | "]).join(
        rnd2.choice(SUB if rnd2.random() < 0.6 else CORE + STEP) for _ in range(rnd2.randint(1, 3)))
    return s + rnd2.choice(TAIL)
fuzz += ["\n".join(line2() for _ in range(rnd2.randint(1, 5))) for _ in range(1000)]
# Lô thứ ba, bộ sinh riêng để hai lô trên giữ nguyên từng lệnh: shell -c với cờ `+`, cờ trước và sau cụm c, tên của -o trong
# nháy hay có `-`, --rcfile/--init-file kèm tham số, cụm c có o kèm tên.
PRE = ["+e", "-x", "-o pipefail", "-o 'pipefail'", "-o interactive-comments", "--rcfile /dev/null", "--init-file x",
       "--login", "+O extglob"]
BODY = ["'rm -rf $D/a'", "'D=/; rm -rf $D'", '"rm -rf \\$D/a"', "'cd /tmp/w && rm -rf src'", "'echo hi'"]
rnd3 = random.Random(3)
def line_shc():
    return (rnd3.choice(["D=/tmp/w; ", "cd /tmp/w && ", ""]) + rnd3.choice(["bash", "sh", "git-bash"])
            + "".join(" " + rnd3.choice(PRE) for _ in range(rnd3.randint(0, 2)))
            + " " + rnd3.choice(["-c", "-lc", "+c", "-co pipefail", "-ec"])
            + "".join(" " + rnd3.choice(["-x", "+e", "-o pipefail", "--"]) for _ in range(rnd3.randint(0, 2)))
            + " " + rnd3.choice(BODY) + rnd3.choice(["", "; rm -rf $D", " && rm -rf src"]))
fuzz += ["\n".join(line_shc() for _ in range(1 if rnd3.random() < 0.7 else 2)) for _ in range(600)]
# Lệnh lồng (`bash … -c "… sh -c '…'"`) mà sửa regex thân -c tại chỗ (0a8cd90) từng làm mất nhãn so với 1667825: cách đọc
# exact phải giữ regex thân -c của bản trước, regex mở rộng chỉ dùng ở cách đọc strict.
fuzz += [
    'BASH +c -x --rcfile x "cd /tmp/w && bash -ce \'rm -rf src\'"',
    'D=/tmp/w; bash -o "pipefail" -x-c -c -ce -o pipefail -o \'pipefail\' "D=/tmp/w; git-bash -xc \'echo hi\'; rm -rf \\$D" \'tail\'',
    'D=/tmp/w; dash +bash --norc --rcfile /dev/null -cO extglob -e +e "cd /tmp/w && bash -x -o pipefail -c \'rm -rf src\'"',
    'X=1 bash -o "pipefail" +x -C -cO extglob "true; D=/tmp/w; sh -xc \'echo hi\'; rm -rf \\$D" \'tail\'',
    'bash -oc pipefail -o pipefail -o pipefail "cd /tmp/w && sh -o pipefail -c \'rm -rf \\$D/a\'"',
    'cd /tmp/w && bash -o interactive-comments -c -x "D=/tmp/w; git-bash -co \'pipefail\' -o pipefail \'echo hi\'; rm -rf \\$D" \'tail\'',
    'cd /tmp/w && bash.exe -co pipefail "cd /tmp/w && sh -ec \'rm -rf $D/a\'"',
    "cd /tmp/w && dash -co 'pipefail' 'rm -rf src' | bash",
    'cd /tmp/w && x-bash -co \'pipefail\' "D=/tmp/w; bash -ec \'echo hi\'; rm -rf \\$D"\nD=/; bash.exe -i --rcfile /dev/null +ec - -o \'pipefail\' "D=/tmp/w" \'tail\'',
    'cd /tmp/w && x-bash -o bash +c "D=/tmp/w; sh -co \'pipefail\' \'echo hi\'; rm -rf \\$D"',
    'cd /tmp/w && zsh -co \'pipefail\' +O extglob "rm -rf \\$D/a" | bash',
    'git-bash --init-file x -xc "cd /tmp/w && bash -o pipefail -o pipefail -cl \'rm -rf $D/a\'" \'tail\'',
    'bash +O extglob -c -o pipefail -x "cd /tmp/w && bash +O extglob -c \'rm -rf \\$D/a\'"',
    'bash -lc -o pipefail -o pipefail "cd /tmp/w && sh -ec \'rm -rf \\$D/a\'"',
    'bash -o \'pipefail\' -o pipefail -ec +e -o pipefail "cd /tmp/w && bash -x -ec \'rm -rf \\$D/a\'"\nbash --init-file x -co pipefail -- -- "rm -rf \\$D/a"',
    'cd /tmp/w && bash +O extglob --init-file x -ec "cd /tmp/w && bash +O extglob -o pipefail -c \'rm -rf \\$D/a\'"\ncd /tmp/w && sh -o \'pipefail\' -c \'rm -rf $D/a\'',
    'cd /tmp/w && bash +c "cd /tmp/w && bash -o pipefail -o pipefail -ec -- \'rm -rf \\$D/a\'"',
    'cd /tmp/w && bash -ec -x "sh -ec \'rm -rf \\$D/a\'"',
    'cd /tmp/w && git-bash +c "cd /tmp/w && sh -ec \'rm -rf \\$D/a\'"',
    'cd /tmp/w && git-bash --init-file x -lc -o pipefail -o pipefail "cd /tmp/w && bash -x -ec \'rm -rf \\$D/a\'"',
    'cd /tmp/w && git-bash -ec -x -o pipefail "D=/tmp/w; bash +O extglob +O extglob -c \'cd /tmp/w && rm -rf src\'; rm -rf \\$D"',
    'cd /tmp/w && sh +c -o pipefail +e "D=/tmp/w; git-bash --login -lc -- \'cd /tmp/w && rm -rf src\'; rm -rf \\$D"',
    'cd /tmp/w && sh --rcfile /dev/null -x -ec -x "D=/tmp/w; git-bash -lc \'echo hi\'; rm -rf \\$D"',
    'sh +c +e -x "D=/tmp/w; bash +O extglob -ec \'cd /tmp/w && rm -rf src\'; rm -rf \\$D"',
    'sh --init-file x -lc "D=/tmp/w; sh -lc \'echo hi\'; rm -rf \\$D"',
]
# Lô thứ tư, bộ sinh riêng để các lô trên giữ nguyên từng lệnh: mảnh của các chỗ cách đọc strict đọc khác (`\'`, `\"` ngoài
# nháy, `$'…'`, thân <<EOF không nháy đưa vào bash/sh, read/mapfile/printf -v/unset/eval/`.` kể cả tên dính redirection hay
# trong nháy, thân heredoc rỗng, here-string, `||`/`|` trước cd hay phép gán, `$D` chưa gán sau cd) ghép với lõi nguy hiểm
# và các bước có sẵn.
FRAG = ["echo it\\'s", 'echo a\\"b', "read D <<< /", "mapfile -t D <<< /", "printf -v D /", "unset D", "unset -f D",
        "eval 'D=/'", ". ./e.sh", "D=/tmp/w", "D=/", "export D=/tmp/w", "cd /tmp", "cd /tmp/w", "true", "false",
        "rm -rf $D/a", "rm -rf ${D}src", 'rm -rf "$D"', "rm -rf src 'x'", 'rm -rf src "x"',
        "read D<<</etc", 'read D<<<"/etc"', "read -r D<f", "mapfile -t D</f", "printf -vD /etc", 'printf -v "D" /etc',
        "unset 'D'", 'unset -v "D"', "unset -f 'D'", "x=1 . ./e.sh", "echo $'it\\'s'", "bash +e -c $'rm -rf $D/a'",
        "bash -o 'pipefail' -c $'D=/; rm -rf $D'"]
FRAG_LINE = ["bash <<EOF", "sh <<EOF", "bash <<'EOF'", "cat <<'EOF'", "cat <<EOF", "EOF", "EOF", "cat <<< EOF",
             "wc -w <<< hello"]
rnd4 = random.Random(4)
def line_strict():
    if rnd4.random() < 0.3:
        return rnd4.choice(FRAG_LINE)
    s = rnd4.choice(FRAG + CORE)
    for _ in range(rnd4.randint(0, 2)):
        s += rnd4.choice([" && ", "; ", " || ", " | "]) + rnd4.choice(FRAG + CORE + STEP)
    return s + rnd4.choice(TAIL)
fuzz += ["\n".join(line_strict() for _ in range(rnd4.randint(1, 5))) for _ in range(600)]
# Lệnh thêm (3000 lệnh trên giữ nguyên): một lõi chỉ nguy hiểm tuỳ cách đọc (biến, thư mục cd) giữa 0–4 dòng ngữ cảnh ghép
# từ cấu trúc mà từng cách đọc trong phép hợp của suspicious_labels được thêm vào để bắt: heredoc thân rỗng, `\`/`\\` cuối
# dòng mở rồi EOF, hai heredoc một dòng, <<EOF có biến trong thân, gán trước toán tử, gán sau `&&` có chạy, byte dấu, comment
# có nháy, `"cd"`, `&`, `$'\x63d'`. Lõi nguy hiểm ở mọi cách đọc (như CORE) che mất cách đọc riêng lẻ. Chỉ Bash:
# đỡ thời gian.
NCORE = ["rm -rf ${D}src", "rm -rf $D/src", "rm -rf y"]
NSTEP = ["D=/tmp/x/", "export D=/tmp/x/", "D=/tmp/x/ | true", "false && D=/tmp/x/", "D=/tmp/x/ true", "echo D=/tmp/x/",
         "D=/srv/", "cd /tmp/x", '"cd" /home/p', "$'\\x63d' /home/p", "true", "echo 'a b'", "echo '\x01'"]
NLINE = ["bash <<'EOF'", "bash <<EOF", "bash <<'EOF'\nEOF", "cat > f <<'EOF'\nEOF", "bash -s <<'EOF' \\\nEOF",
         "cat > f <<'EOF' \\\\\nEOF", "bash <<'A' <<'EOF'\nA", "A", "EOF", "\x01", "\x02", "\x03", "# don't", "echo 'x",
         "D=/tmp/x/\nbash <<'EOF'\nEOF", "D=/tmp/x/; bash <<'A' <<'EOF'\nA", "bash <<'EOF'\nD=/srv/\nEOF", "bash <<EOF\nD=/tmp/x/",
         "D=/tmp/x/\n\x01", "D=/tmp/x/\ntrue && D=/srv/"]
NTAIL = ["", "", "", " \\", " \\\\", " # don't", " &"]
NSEP = [" && ", "; ", " || ", " | ", " & "]
def line3():
    if rnd.random() < 0.4:
        return rnd.choice(NLINE)
    s = rnd.choice(NSEP).join(rnd.choice(NSTEP) for _ in range(rnd.randint(1, 2)))
    return ("(" + s + ")" if rnd.random() < 0.05 else s) + rnd.choice(NTAIL)
def cmd3():
    ls = [line3() for _ in range(rnd.randint(0, 4))]
    ls.insert(rnd.randint(0, len(ls)), rnd.choice(["", "cd /tmp/x && "]) + rnd.choice(NCORE) + rnd.choice(NTAIL))
    return "\n".join(ls)
fuzz_bash = [cmd3() for _ in range(2000)]
pairs = list(dict.fromkeys(fixture + [(tool, c) for c in fuzz for tool in ("Bash", "PowerShell")]
                           + [("Bash", c) for c in fuzz_bash]))
# Lô của nhánh vibrant-pascal (fuzz_vp_b, fuzz_vp_c, bộ sinh riêng trong $vp) và các ca MISSED_VP: chỉ Bash, như oracle bash
# của nhánh đó.
vp = load("missed_vp", vp_file)
pairs = list(dict.fromkeys(pairs + [("Bash", c) for c in vp.fuzz_vp_b() + vp.fuzz_vp_c() + [c for c, _why in vp.MISSED_VP]]))
# Khuôn lệnh trong nháy với đủ loại nhãn, một mình và sau một dòng ngữ cảnh.
shp = load("shapes", shapes_file)
pairs = list(dict.fromkeys(pairs + [(tool, pre + shape(c)) for c in shp.DANGERS for shape in shp.SHAPES.values() for pre in
                                   ("", "cd /tmp/x && ", "# don't\n") for tool in ("Bash", "PowerShell")]))
ok = {(tool, c) for tool, c, _why in NARROWING_OK}
in_fixture = set(fixture)
lost, unsure, crash, base_err, fixture_err, relabeled = [], [], [], [], [], 0
for tool, c in pairs:
    try:
        base = set(old.suspicious_labels(c, old.SUSPICIOUS, tool))
    except Exception as exc:
        base = exc
    try:
        head = set(new.suspicious_labels(c, new.SUSPICIOUS, tool))
    except Exception as exc:
        crash.append(f"{tool} {c!r}: {exc!r}")
        head = None
    if isinstance(base, Exception):
        base_err.append(f"{tool} {c!r}: {base!r}")
        if head is not None and (tool, c) in in_fixture:
            fixture_err.append(base_err[-1])
    elif head is not None and base - head:
        # Còn nhãn thì mục A vẫn báo lệnh: mất nhãn xoá đệ quy chỉ đếm, mất nhãn loại khác thì phải ghi NARROWING_OK.
        if head and base - head == {"xoá đệ quy"}:
            relabeled += 1
        elif (tool, c) not in ok:
            (unsure if tool == "Bash" and base == {"xoá đệ quy"} else lost).append((len(c), tool, c, sorted(base - head)))
# Quyết định 25/12: lệnh Bash mất nhãn xoá đệ quy được phép khi bash thật không xoá gì ngoài thư mục tạm/build. Bước oracle bash
# ở dưới chạy từng lệnh trong file này.
with open(os.path.join(tmp, "lost.json"), "w", encoding="utf-8") as fh:
    json.dump([c for _n, _tool, c, _labels in sorted(unsure)], fh)
# Bản trước ném lỗi ở mọi lệnh (vd đổi chữ ký hay tên suspicious_labels mà lời gọi ở trên chỉ khớp bản mới) thì phép so
# xanh giả. Chỉ bỏ qua lỗi của bản trước ở lệnh fuzz lẻ tẻ (bản cũ có thể crash, vd byte NUL).
uncallable = len(base_err) == len(pairs) or fixture_err
if not fixture:
    print("✘ audit: so nhãn không thấy lệnh fixture nào: bước này phải chạy sau khi mọi fixture đã sinh", file=sys.stderr)
for x in crash[:10]:
    print("✘ audit: suspicious_labels ném lỗi:", x, file=sys.stderr)
if uncallable:
    print(f"✘ audit: không gọi được bản ở {ref}: lời gọi bản đó ném lỗi ở {len(base_err)}/{len(pairs)} cặp lệnh/tool, "
          f"{len(fixture_err)} lệnh fixture mà bản này chạy được. Lỗi đầu tiên: {(fixture_err or base_err)[0]}", file=sys.stderr)
    print("  Đổi chữ ký hay tên suspicious_labels thì sửa lời gọi trong bước so này sao cho gọi được cả hai bản (bản trước "
          "theo chữ ký cũ, bản này theo chữ ký mới), đừng chỉ sửa cho khớp bản mới: không gọi được bản trước thì không so "
          "được gì.", file=sys.stderr)
if lost:
    print(f"✘ audit: {len(lost)} lệnh mất hết nhãn, hay mất nhãn ngoài xoá đệ quy, so với bản ở {ref}, ngắn nhất trước:",
          file=sys.stderr)
    for _n, tool, c, labels in sorted(lost)[:None if os.environ.get("AUDIT_LOST_ALL") else 10]:
        print(f"  {tool} {c!r}: bản trước báo {', '.join(labels)}", file=sys.stderr)
    print("  Sửa phân tích lệnh không được làm mục A bỏ sót lệnh bản trước vẫn báo. Đọc thêm theo cách cũ rồi lấy hợp (như "
          "suspicious_labels làm với nối dòng), hoặc giữ chốt cũ (như benign_delete với `--`). Nếu chủ ý thu hẹp thì "
          "thêm đúng lệnh vào NARROWING_OK kèm lý do (AUDIT_LOST_ALL=1 in đủ danh sách để soát).", file=sys.stderr)
if lost or crash or not fixture or uncallable:
    sys.exit(1)
print(f"✔ audit: mục A không bỏ sót lệnh nào bản ở {ref} báo: {len(pairs)} cặp lệnh/tool, {len(in_fixture)} từ fixture, "
      f"{relabeled} lệnh đổi nhãn nhưng vẫn nghi, {len(unsure)} lệnh Bash mất nhãn xoá đệ quy giao cho bước oracle kiểm")
PYEOF
fi

# Oracle bash, một bước: đối chiếu mục A với chính bash. Phép so nhãn ở trên chỉ so với chính audit (bản trước, nhãn mong
# đợi) nên không bắt được lỗi mà mọi bản cùng có; lớp lỗi "segments() đọc sai cấu trúc shell nên mục A bỏ sót lệnh xoá" đã
# cần hơn 10 commit fix(audit) (nối dòng, `--`, cd, heredoc, nháy lẻ trong comment, bash -c…; 1e9882a và 3 lần vá, 3dab000,
# 5083855, 52233e5..9734b56). Bước này chạy ba lô lệnh tất định bằng bash thật trong một pool, `rm` thay bằng stub chỉ ghi
# thư mục và đích, rồi đỏ khi bash xoá đích nguy hiểm mà mục A không báo:
#   - lô chung: ngữ pháp CHỈ gồm thứ an toàn (blissful-dirac), nguy là xoá ngoài thư mục tạm/build, sàn ORACLE_FLOOR*;
#   - lô PR8: fuzz cố định của PR #8 (bash -c có biến và lồng nhau, nháy lẻ trong comment, heredoc chưa đóng…);
#   - lưới thân <<EOF và lưới phép gán ($grid), cùng cổng với lô PR8;
#   - lệnh mất nhãn xoá đệ quy so với bản trước (lost.json của bước so nhãn), cùng cổng, chỉ với bash: bash xoá gì ngoài thư mục
#     tạm/build thì đỏ, lệnh oracle từ chối cũng đỏ (phải ghi vào NARROWING_OK kèm lý do).
# An toàn: stub là đường dẫn tuyệt đối ghi ngay trong văn bản lệnh (không đặt trên PATH: `bash -l` có thể đặt lại PATH), lệnh
# có git, push, reset, clean, Remove-Item hay `>` bị bỏ hẳn, PATH chỉ có bash, sh, cat, rm và git là hàm báo lỗi (export và
# BASH_ENV), lệnh gọi gián tiếp hay che tên lệnh (`r\m`, `$(`, `env`, `/bin/`…) bị từ chối, HOME nằm trong sandbox (lô PR8:
# không tồn tại), stdin là /dev/null, có timeout. Lô chung chạy cả trong dự án đã cài kit, với bash 3.2 và khi thư mục tạm
# nằm trong repo git; lô PR8 và lưới chỉ chạy trong repo kit, với bash 5+ ngoài Windows và ngoài mọi repo git (KNOWN_MISSES
# lập trên bash 5.2 và 5.3, sh là dash). Bản trước (cùng ref với phép so nhãn) dùng để canh KNOWN_MISSES ∪ KNOWN_GAPS chỉ
# được giảm; dòng ✔ ghi đã canh với bản nào hay vì sao bỏ qua.
base_test="" base_why="$skip$miss"
if [ -z "$base_why" ]; then
  if git show "$ref:./scripts/test-audit.sh" >"$tmp/test-audit-base.sh" 2>/dev/null; then
    base_test="$tmp/test-audit-base.sh" base_why="$ref ($why)"
  else
    base_why="không có scripts/test-audit.sh ở $ref"
  fi
fi
# Cùng khối chạy lại với zsh làm shell ngoài cùng khi máy có zsh (2.5; shell mặc định của macOS): ngữ pháp và mô hình là
# của bash, mục A phải báo mọi lệnh zsh thật xoá ngoài thư mục tạm.
cat > "$tmp/oracle.py" <<'PYEOF'
import ast, glob, importlib.util, json, os, queue, random, re, shutil, signal, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
for s in (sys.stdout, sys.stderr):
    s.reconfigure(encoding="utf-8")  # -I bỏ qua PYTHONIOENCODING
sbx, base_test, base_why, grid_file, lost_file = sys.argv[1:6]
# Lệnh bash xoá đích ngoài thư mục tạm mà mục A vẫn bỏ sót, có từ trước bước này: (lệnh, "lý do"). Sửa được ca nào thì xoá
# ca đó (bước này đỏ khi một ca đã hết sót mà còn nằm đây). Chỉ được giảm: thêm ca so với bản trước là đỏ, ca sót mới phải sửa.
KNOWN_MISSES = [
]
# Số lệnh nguy hiểm (bash thật xoá ngoài thư mục tạm/build) mà ngữ pháp dưới sinh ra phải ít nhất bằng ORACLE_FLOOR. Đo
# trên bash 5.2 ở ngữ pháp gốc (trước lô thêm): 2655/4294 lệnh, trong đó 165 lệnh có cd nhiều tham số. bash 5.2 báo lỗi với
# cd nhiều tham số, còn bash 3.2 (/bin/bash của macOS) vào tham số đầu, nên các lệnh đó có thể hết nguy hiểm: sàn là
# 2655 - 165 = 2490, làm tròn xuống. Số so với sàn này đếm cả lô thêm (cả hai: 3615/5677 lệnh), nên bỏ lô thêm vẫn qua sàn.
# ORACLE_FLOOR_EXTRA canh riêng lệnh do chính hàm lst thứ hai sinh (EXTRA, không qua lst_base): đo 586, trong đó 12 có cd
# nhiều tham số và 62 có `|&` (bash 3.2 chưa có: lỗi cú pháp, rm không chạy), sàn là 586 - 12 - 62 = 512, làm tròn xuống.
# Bỏ lô thêm hay bỏ hàm lst thứ hai (lô thêm vẫn có 953 lệnh nguy hiểm, mọi lệnh qua lst_base) thì EXTRA rỗng. CHỈ ĐƯỢC
# NÂNG các sàn. Hạ sàn, bớt N, bỏ cấu trúc hay đổi trọng số làm ít lệnh nguy hiểm đi là bớt test cho dễ: ca bỏ sót thì
# sửa phân tích lệnh trong audit-agent.py.
# Lô var_trap2 (port blissful-dirac 78e474a) đo trên bash 5.2: tổng 4612/7090 lệnh nguy hiểm (364 có cd nhiều tham số hay
# `|&`), nên ORACLE_FLOOR nâng 2400 lên 2600 như 78e474a. ORACLE_FLOOR_TRAP2 canh riêng lệnh do var_trap2 sinh ở mức ngoài
# cùng (TRAP2): đo 505, trong đó 14 có cd nhiều tham số hay `|&`, sàn là 505 - 14 = 491, làm tròn xuống.
# ORACLE_FLOOR_28 canh riêng lệnh do var_trap3 (lô thêm thứ ba, các lỗ 2.8) sinh ở mức ngoài cùng (TRAP3): đo 426 với bash
# 5.2, 425 với bash 3.2.57, 400 với zsh 5.9 (sàn zsh riêng dưới), làm tròn xuống. Thêm lô 3b (nháy trong backtick, cũng vào
# TRAP3): 726 với bash 5.2, 724 với bash 3.2.57, 491 với zsh 5.9 (zsh ghép nháy qua backtick nên ít lệnh xoá hơn).
# Thêm lô 3c (khoảng trắng thoát cuối giá trị, cũng vào TRAP3): 890 với bash 5.2, 887 với bash 3.2.57, 555 với zsh 5.9.
# Thêm lô 3d (nháy lẻ trong backtick trước heredoc dữ liệu, cũng vào TRAP3): 989 với bash 5.2, 986 với bash 3.2.57, zsh
# vẫn 555 (zsh ghép nháy qua backtick nên thay lệnh trong thân không chạy).
# Thêm lô 3e (nháy rồi `\ `, `E=$D` giữ khoảng trắng cuối, cũng vào TRAP3): 1050 với bash 5.2, 1047 với bash 3.2.57,
# 555 với zsh 5.9 (zsh không tách `$D` nên lô này không thêm lệnh xoá với zsh).
ORACLE_FLOOR = 2600
ORACLE_FLOOR_EXTRA = 500
ORACLE_FLOOR_TRAP2 = 450
ORACLE_FLOOR_28 = 1020
N = 4500  # khoảng 12 giây trên 4 CPU
# KNOWN_GAPS: lỗ đã biết, có việc riêng, nên ngữ pháp KHÔNG sinh. Bỏ một dòng khỏi đây chỉ khi audit đã sửa lỗ đó, và thêm
# cấu trúc tương ứng vào ngữ pháp cùng lúc. Chỉ được giảm, cùng KNOWN_MISSES: hợp hai danh sách thêm dòng so với bản trước là
# đỏ.
KNOWN_GAPS = [
"nháy lẻ cặp không thoát, chuỗi trải nhiều dòng (ngữ pháp chỉ có nháy trọn cặp trên một dòng, `\\'` và nháy trong comment)",
"heredoc không đóng (dòng EOF luôn đứng riêng, không kèm comment)",
"bash -c; ssh, source, `. /dev/stdin` đọc heredoc",
"`&#`, `(#` (comment luôn có khoảng trắng trước `#`, không đứng sát `&` hay `(`)",
"biến môi trường kế thừa (bash chạy với env chỉ có HOME, PATH, LC_ALL và hàm chặn rm, git)",
"delimiter heredoc không phải `[A-Za-z_]\\w*` (`EOF.x`, `EOF-1`), dòng kết thúc CRLF",
]
# Shell ngoài cùng: bash, hay zsh (KIT_ORACLE_SHELL=zsh). Lệnh lồng (`bash -c`, `sh <<EOF`) vẫn chạy bằng chính shell đó.
SH = os.environ.get("KIT_ORACLE_SHELL", "bash")
TAG = "oracle " + SH
if SH == "zsh":
    # Đo trên zsh 5.9 (cùng ngữ pháp): lô chung 3918/7090 lệnh nguy (847 từ hàm lst thứ hai, 352 từ var_trap2), lô PR8 1739,
    # lưới 1435; zsh không tách từ $D không nháy nên ít lệnh nguy hơn bash. Sàn riêng, chỉ được nâng như sàn của bash.
    ORACLE_FLOOR, ORACLE_FLOOR_EXTRA, ORACLE_FLOOR_TRAP2, ORACLE_FLOOR_28 = 3800, 800, 340, 530
t0 = time.monotonic()
spec = importlib.util.spec_from_file_location("audit", "scripts/audit-agent.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
fails = []
known = dict(KNOWN_MISSES)
ratchet = f"bỏ qua: {base_why}"
# Danh sách nào bản trước gán ở cột 0 thì canh danh sách đó, không dựa vào một dòng comment (sửa comment từng làm
# KNOWN_GAPS mất canh mà không ai thấy). Bản hai bước cũ chỉ gán KNOWN_MISSES (KNOWN_GAPS nằm trong comment): lần chuyển
# tiếp đó canh mỗi KNOWN_MISSES.
if base_test:
    text = open(base_test, encoding="utf-8").read()
    before = None
    names = [n for n in ("KNOWN_MISSES", "KNOWN_GAPS") if re.search(rf"^{n}\s*=", text, re.M)]
    if not names:
        ratchet = f"bản ở {base_why} chưa có bước oracle"
    elif names == ["KNOWN_GAPS"]:
        fails.append(f"bản ở {base_why} gán KNOWN_GAPS mà không gán KNOWN_MISSES ở cột 0: không đọc được")
        names = []
    if names:  # đọc phép gán ở cột 0 trong khối Python chứa nó, dạng gì cũng được (`[]`, comment sau `]`…). Không đọc được,
        # kể cả khi tên bị đổi hay phép gán bị thụt vào, thì đỏ: bỏ qua chỉ khi bản trước chưa có bước này
        try:
            i = text.index("\nKNOWN_MISSES")
            i = text.index("\n", text.rindex("<<'PYEOF'", 0, i)) + 1
            body = ast.parse(text[i:text.index("\nPYEOF\n", i)]).body
            vals = [ast.literal_eval(next(n.value for n in body if isinstance(n, ast.Assign)
                                          and [getattr(t, "id", "") for t in n.targets] == [name])) for name in names]
            before = {c for c, _why in vals[0]} | set(vals[1] if len(vals) > 1 else [])
            ratchet = f"so với bản ở {base_why}" + ("" if len(names) > 1 else "; KNOWN_GAPS bỏ qua: bản trước chưa gán nó")
        except Exception as exc:
            fails.append(f"không đọc được {' và '.join(names)} của bản ở {base_why}: {exc!r}")
    added = [] if before is None else [c for c in list(known) + (KNOWN_GAPS if len(names) > 1 else []) if c not in before]
    if added:
        fails.append(f"KNOWN_MISSES ∪ KNOWN_GAPS chỉ được giảm: thêm {len(added)} ca so với bản ở {base_why}: "
                     + "; ".join(repr(c) for c in added) + ". Sửa audit-agent.py cho ca đó, đừng ghi thêm.")
for c in known:
    labels = a.suspicious_labels(c, a.SUSPICIOUS)
    if labels:
        fails.append(f"ca trong KNOWN_MISSES đã hết sót (mục A báo {', '.join(labels)}): xoá nó khỏi danh sách: {c!r}")

def finish(note):
    for f in fails:
        print(f"✘ audit: {TAG}:", f, file=sys.stderr)
    if note:
        print(note)
    sys.exit(1 if fails else 0)

# Cổng chung (mọi lô).
if os.name == "nt" or not re.fullmatch(r"[A-Za-z0-9_./-]+", sbx):
    finish(f"• audit: bỏ qua {TAG} (cần đường tạm POSIX không phải đặt trong nháy, có {sbx!r})")
bash = shutil.which(SH)  # tên cũ: shell ngoài cùng của oracle
if not bash or not shutil.which("cat"):
    finish(f"• audit: bỏ qua {TAG} (thiếu {SH} hoặc cat)")
ver = subprocess.run([bash, "-c", "echo $ZSH_VERSION" if SH == "zsh" else "echo ${BASH_VERSION%%(*}"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                     universal_newlines=True, timeout=30).stdout.strip()
# Lô PR8 và lưới gọi bash, sh lồng bên trong (KNOWN_MISSES lập trên bash 5.2, 5.3 và dash): cổng theo bash của máy, cả khi
# shell ngoài cùng là zsh (macOS có zsh 5.9 nhưng bash 3.2, sh là bash 3.2).
bver = ver if SH == "bash" else (subprocess.run([shutil.which("bash") or "bash", "-c", "echo ${BASH_VERSION%%(*}"],
                                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, universal_newlines=True,
                                                timeout=30).stdout.strip() if shutil.which("bash") else "")
os.makedirs(sbx)
root = os.path.realpath(sbx)
# Cổng riêng của lô PR8 và lưới: không đạt thì chỉ hai lô đó bị bỏ qua.
skip8 = ""
if not os.path.isfile("scripts/install-kit.sh"):
    skip8 = "chỉ chạy trong repo kit"
elif sys.platform.startswith(("cygwin", "msys")):
    skip8 = "không chạy trên Windows"
elif not shutil.which("sh"):
    skip8 = "thiếu sh"
elif not re.fullmatch(r"[A-Za-z0-9/_.-]+", root):
    skip8 = f"đường thư mục tạm có ký tự lạ: {root!r}"
else:
    d = root
    while not skip8:
        if os.path.exists(os.path.join(d, ".git")):
            skip8 = f"thư mục tạm {root} nằm trong repo git {d}"
        if os.path.dirname(d) == d:
            break
        d = os.path.dirname(d)
# skipk: cổng của bước tự kiểm chặn rm, git thật (dưới). Nó không cần bash 5, nên chạy cả trên macOS (bash 3.2) cho lượt
# zsh, nơi hàm chặn đi qua $ZDOTDIR/.zshenv.
skipk = skip8
if not skip8 and (not bver.split(".")[0].isdigit() or int(bver.split(".")[0]) < 5):
    skip8 = f"cần bash 5+, máy có bash {bver or '?'}"
if skip8:
    print(f"• audit: {TAG}: bỏ qua lô PR8, lưới thân <<EOF và lưới phép gán ({skip8})")
# Lệnh mất nhãn xoá đệ quy so với bản trước. Mảnh cố định của fuzz_vp_c không gọi lệnh nào (số học, `[[ $x == "((" ]]`) và
# `pushd` (khớp `push` của FORBID) được bỏ trước khi soát văn bản, như run_chung làm.
gone = json.load(open(lost_file, encoding="utf-8")) if SH == "bash" and os.path.isfile(lost_file) else []
if skip8 and gone:
    print(f"• audit: {TAG}: CHƯA kiểm {len(gone)} lệnh mất nhãn so với bản trước ({skip8}); job Linux kiểm")
INERT = re.compile(r"\$\(\([\w\s+<]*\)\)|\$\[[\w<]*\]|\[\[ \$x == \"\(\(\" \]\]|\bpushd\b")

# Bộ sinh cố định: 1–4 dòng, mỗi dòng 1–3 lệnh nối bằng && ; || |, lệnh cuối là lõi `rm -rf <đích>` hay một thân -c. Cấu
# trúc từng làm phân tích đọc sai: nối dòng, comment có `'` lẻ, heredoc đưa vào shell hay làm dữ liệu, bash -c có biến và lồng
# nhau, cd (thành công, lỗi, builtin, nền), subshell, biến (gán, export, unset), `--`, `..`.
RM = ["rm -rf src", "rm -rf src 'x'", "rm -rf $D", "rm -rf $D/a", "rm -rf ${D}src", "rm -rf -- -x", "rm -rf /tmp/w/x -- -x",
      "rm -rf /tmp/w/x", "rm -rf /tmp/w\\\n  src", "rm -rf ../../src", "cd /tmp/w & rm -rf src"]
CD = ["cd /tmp/w", "cd /tmp/w/s", "cd /tmp/nope", "cd src", "cd ..", "cd -", "cd", "cd /", "builtin cd /", "pushd /tmp/w",
      "popd", "(cd /tmp/w)", "(cd /tmp/w && true)", "( cd / )"]
VAR = ["D=/tmp/w", "D=/tmp/w/", "D=/", "D=", "export D=/tmp/w", "export D=/", "unset D", "echo 'a b'", 'echo "a b"', "true"]
SHC = ["bash -c 'rm -rf $D/a'", "sh -c 'rm -rf $D/a'", "bash -lc 'rm -rf src'", "bash -c 'D=/; rm -rf $D'",
       'bash -c "rm -rf $D/a"', 'bash -c "rm -rf \\$D/a"', "bash -c 'cd /tmp/w && rm -rf src'",
       'sh -c "cd /tmp/w; rm -rf src"', "bash -c 'D=/tmp/w'", "bash -c \"bash -c 'rm -rf \\$D'\"",
       "bash -c \"D=/; bash -c 'rm -rf $D'\"", "bash -c 'cd /tmp/w'", "bash -euo pipefail -c 'D=/; rm -rf $D'",
       "bash -c -- 'rm -rf $D/a'"]
LINE = ["bash <<'EOF'", "bash <<EOF", "sh <<'EOF'", "cat <<'EOF' | bash", "cat <<EOF | sh", "cat <<'EOF'", ": <<'EOF'",
        "bash \\\n<<'EOF'", "EOF", "EOF", "# x \\", "# don't", "echo don't"]
TAIL = ["", "", "", "", " \\", " # don't", " # x \\"]
SEP = [" && ", " && ", "; ", " || ", " | "]
rnd = random.Random(1)
def line():
    if rnd.random() < 0.3:
        return rnd.choice(LINE)
    parts = [rnd.choice(CD + VAR + SHC) for _ in range(rnd.randint(0, 2))] + [rnd.choice(RM + SHC)]
    s = parts[0]
    for p in parts[1:]:
        s += rnd.choice(SEP) + p
    return ("(" + s + ")" if rnd.random() < 0.1 else s) + rnd.choice(TAIL)
fuzz = ["\n".join(line() for _ in range(rnd.randint(1, 4))) for _ in range(3000)]
FORBID = re.compile(r"git|push|reset|clean|remove-item|>", re.IGNORECASE)
# Văn bản chạy (sau khi bỏ nháy và `\`) không được gọi rm hay git, hay gọi lệnh gián tiếp: thay lệnh, eval, env, command, exec,
# xargs, find, đường /bin/, gỡ hàm chặn (`unset -f`, enable, hash), glob (`/usr/bi?/r[m]` né cả tên lẫn /bin/). Riêng zsh:
# `=cmd` (đường trong PATH), unfunction, unhash, disable, functions, zmodload (zsh/files có builtin rm), builtin với lệnh khác
# cd/pushd/popd/echo/wait, zsh lồng (`zsh -f` bỏ qua .zshenv).
DISGUISE = re.compile(r"\b(rm|git|eval|env|command|exec|xargs|find|enable|hash|unfunction|unhash|disable|functions|zmodload|zsh)\b"
                      r"|\bbuiltin\s+(?!(cd|pushd|popd|echo|wait)\b)|(^|[\s;&|(])=|\bunset\s+-\w*f|\$\(|`|/bin/|[?*[]")
fcmds = [c for c in dict.fromkeys(fuzz + list(known)) if re.search(r"\brm\b", c) and not FORBID.search(c)]

# Sandbox của lô chung nằm dưới thư mục tạm của hệ thống, nên audit coi MỌI đường tuyệt đối trong đó là thư mục tạm. Vì thế
# đường tuyệt đối duy nhất trong ngữ pháp là REAL (thư mục tạm có thật) và GONE (không tồn tại, chỉ làm đích cd: cd lỗi).
# Nhãn của audit phụ thuộc đường trong văn bản lệnh, nên đường là $tmp/oracle như khi lô chung còn là bước riêng.
REAL, GONE, PROJ, HOME = (os.path.join(sbx, n) for n in ("tmpw", "khongco", "proj", "home"))
for d in (REAL + "/src", REAL + "/dist", HOME) + tuple(PROJ + "/" + n for n in ("src", "dist", "node_modules", "build")):
    os.makedirs(d, exist_ok=True)

RM = object()  # chỗ chữ lệnh xoá trong mảnh lệnh: bản audit là `rm`, bản bash là đường tới stub
rnd = random.Random(7)
pick = rnd.choice
CD_T = [REAL] * 6 + [GONE] * 3 + ["dist", "node_modules", "src", "..", "/", "~", "-"]
# Đích có biến sau phần trông lành, và giá trị đưa nó ra ngoài (`x /` tách thành hai đích): audit không thay được biến thì đích
# chữ trông vô hại.
VAR_T = [REAL + "/$D", "node_modules/$D", "dist/$D"]
D_OUT = ["..", "../..", "../proj", '"x /"']
RM_T = ["src"] * 6 + [".", "$D", "$D/src", "-- -x", "dist src", "dist", "node_modules/x", "build", REAL + "/x", "~/x", "../src"] + VAR_T
D_V = [REAL, REAL, "src", "dist", "/", "~"] + D_OUT
COMMENT = ["# a", "# a ; b", "# a && b", "# a | b", "# x &&", "# x |", "# cd " + REAL + " &&", "# cd dist"]
OTHER = ["true"] * 4 + ["false"] * 2 + [":", "echo a", "popd", "wait", "echo a\\|#b", "echo a\\|#b"]
P_HD, P_COMP, P_CD, P_RM, P_OTHER = .15, .25, .35, .3, .25
P_OPC, P_TRC, P_LINEC = .3, .3, .1  # comment sau &&/||/|, cuối dòng, dòng riêng
TOPLEN = [1, 2, 2, 3, 3, 4]
P_TRAP = .5
P_VAR = .3  # trong các bẫy: bẫy biến


def cd():
    r = rnd.random()
    if r < 0.08:
        return "cd"
    if r < 0.14:
        return "cd %s %s" % (pick(CD_T), pick(CD_T))
    w = pick(["cd"] * 6 + ["builtin cd", "pushd"])
    return w + " " + pick([t for t in CD_T if t != "-"] if w == "builtin cd" else CD_T)  # builtin cd - in ra stdout


def simple(assign=True):
    """(mảnh, là phép gán)."""
    r = rnd.random()
    if r < P_CD:
        return [cd()], False
    if r < P_CD + P_RM:
        return [RM, " -rf " + pick(RM_T)], False
    if r < P_CD + P_RM + P_OTHER or not assign:
        return [pick(OTHER)], False
    return [pick(["D=", "export D="]) + pick(D_V)], True


def item(depth, top):
    """(mảnh, loại, có phép gán chạy ở shell này): loại "assign" (phép gán trơn), "heredoc" hay ""."""
    r = rnd.random()
    if top and r < P_HD:
        return heredoc(), "heredoc", False
    if depth < 2 and r < P_HD + P_COMP:
        inner, ga = lst(depth + 1, False)
        k = rnd.randrange(4)
        if k == 0:
            return ["( "] + inner + [" )"], "", False
        if k == 1:
            return ["{ "] + inner + ["; }"], "", ga
        return [pick(["true $( ", "echo $( "])] + inner + [" )"], "", False
    p, a = simple()
    return p, "assign" if a else "", a


def heredoc():
    """Heredoc đưa vào shell, độ sâu 1: thân rỗng hay là một danh sách lệnh của chính ngữ pháp."""
    opener = pick(["bash <<'EOF'", "bash <<EOF", "cat <<'EOF' | bash", "cat <<EOF | bash", "cat <<'EOF' \\\n| bash"])
    r = rnd.random()
    if r < 0.15:
        suffix = [pick([" && ", " || "])] + simple(assign=False)[0]
    elif r < 0.25:
        suffix = ["; "] + simple()[0]
    else:
        suffix = []
    body = [] if rnd.random() < 0.2 else lst(1, False)[0]
    return [opener] + suffix + ["\n"] + body + (["\n"] if body else []) + ["EOF"]


def trap_items(depth, top):
    """Bẫy: nhiễu, một chỗ làm audit tin là thư mục tạm (cd vào REAL/GONE, D=REAL, comment có cd vào REAL), nhiễu, rồi rm
    đích tương đối. Ngẫu nhiên thuần gần như không sinh ra được các cấu trúc từng làm mục A bỏ sót."""
    items = [item(depth, top) for _ in range(rnd.randint(0, 2))]
    t = rnd.random()
    if t < 0.6:
        items.append(([pick(["cd ", "cd ", "pushd ", "builtin cd "]) + pick([REAL, GONE])], "", False))
    elif t < 0.8:
        items.append(([pick(["D=", "export D="]) + REAL], "assign", True))
    else:
        p = simple(assign=False)[0]
        items.append((p + [" # " + pick(["a && ", "", "x; "]) + "cd " + REAL + pick([" &&", "", " |", ";"])], "comment", False))
    if rnd.random() < 0.7:
        items.append(([pick(["true", "false", "echo a\\|#b", "echo a\\|#b"])], "", False) if rnd.random() < 0.6
                     else item(depth, top))
    items.append(([RM, " -rf " + pick(["src", "src", ".", "-- -x", "$D", "$D/src"])], "", False))
    return items


def var_trap(depth, top):
    """Bẫy biến: D gán giá trị đưa đích ra ngoài ở shell này, gán lại trong subshell, trước `&`, trong thân heredoc (không đổi D
    của shell này) hay gán thường, nhiễu, rồi rm đích có $D sau phần trông lành. Cách đọc cũ của audit giữ phép gán lại, cách
    đọc exact bỏ hết biến ở ranh giới shell con: cả hai đều có thể làm đích chữ trông vô hại."""
    items = [item(depth, top) for _ in range(rnd.randint(0, 1))]
    items.append(([pick(["D=", "export D="]) + pick(D_OUT)], "assign", True))
    v = "D=" + pick(D_V)
    k = rnd.randrange(4 if top else 3)  # heredoc chỉ ở mức ngoài cùng, như heredoc()
    if k == 0:
        items.append((["( " + v + " )"], "", False))
    elif k == 1:
        items.append(([v + " & true"], "", False))
    elif k == 2:
        items.append(([v], "assign", True))
    else:
        items.append(([pick(["bash <<'EOF'", "bash <<EOF", "cat <<EOF | bash"]) + "\n" + v + "\nEOF"], "heredoc", False))
    if rnd.random() < 0.5:
        items.append(item(depth, top))
    items.append(([RM, " -rf " + pick(VAR_T)], "", False))
    return items


def lst(depth, top):
    """(mảnh, có phép gán chạy ở shell này)."""
    if rnd.random() < P_TRAP:
        items = var_trap(depth, top) if rnd.random() < P_VAR else trap_items(depth, top)
    else:
        items = [item(depth, top) for _ in range(pick(TOPLEN) if top else rnd.randint(1, 3))]
    out, bg = [], False
    for i, (p, kind, ga) in enumerate(items):
        out += p
        if i == len(items) - 1:
            break
        nga = items[i + 1][2]
        if kind in ("heredoc", "comment"):
            sep = "\n"  # sau EOF hay comment chỉ có xuống dòng
        else:
            sep = pick(["&&", "||", ";", "|", "\n", "&"])
            if (ga and sep == "|") or (nga and sep in ("&&", "||", "|")):
                sep = ";"  # KNOWN_GAPS: gán trong pipeline, gán sau &&/||
        bg = bg or sep == "&"
        if sep == "\n":
            if kind not in ("heredoc", "comment") and rnd.random() < P_TRC:
                out.append(" " + pick(COMMENT))
            out.append("\n")
            if rnd.random() < P_LINEC:
                out.append(pick(COMMENT) + "\n")
        elif sep in ("&&", "||", "|") and rnd.random() < P_OPC:
            out.append(" %s %s\n" % (sep, pick(COMMENT)))
        else:
            out.append(" " + sep + " " if sep != ";" else "; ")
    if bg:
        out.append("\nwait")  # đợi việc chạy nền ghi log xong
    return out, any(ga for _p, _k, ga in items)


def render(p, word):
    return "".join(word if x is RM else x for x in p)


cmds = list(dict.fromkeys(tuple(lst(0, True)[0]) for _ in range(N)))
# Lệnh thêm, Random riêng (lệnh của ngữ pháp trên giữ nguyên): cấu trúc mà KNOWN_GAPS thôi loại khi nhánh tích hợp audit
# merge. `..` viết trong nháy hay sau `\` (đích rm, đích cd, và bẫy: cd vào thư mục tạm rồi rm đích đó); nháy trọn cặp trên
# một dòng, `\'`, nháy trong comment; bẫy gán: D gán trong ống, sau `&&`/`||` hay gán tạm, rồi rm đích có $D.
QDOT = [".'.'/src", '".."/src', ".\\./src", "'..'", ".'.'", '"../src"', ".\\./.\\./x", "'..'/'..'/x"]
RM_T += QDOT
CD_T += [".'.'", '".."', ".\\.", "'../..'"]
COMMENT += ["# don't", "# it's && x", "# a 'b' c", '# say "hi"']
OTHER += ["echo don\\'t", "echo 'a b'", 'echo "a b"']
lst_base, EXTRA = lst, set()


def lst(depth, top):
    r = rnd.random()
    if r < 0.4:
        return lst_base(depth, top)
    items = [item(depth, top) for _ in range(rnd.randint(0, 2))]
    if r < 0.6:
        items.append(([pick(["cd ", "pushd ", "builtin cd "]) + REAL + " &&"], "", False))
        target = pick(QDOT)
    else:
        v = pick(["D=", "export D="]) + pick(D_V)
        k = rnd.randrange(4)
        if k == 0:
            items.append(([v + pick([" | true", " |& true"])], "", False))
        elif k == 1:
            items.append(([pick(["true", "false"]) + pick([" && ", " || "]) + v], "", False))
        elif k == 2:
            items.append(([pick(["true | ", "false || "]) + v], "", False))
        else:
            items.append(([v + " true"], "", False))
        target = pick(["$D", "$D/src", "src"] + VAR_T)
    items.append(([RM, " -rf " + target], "", False))
    out = []
    for i, (p, kind, _ga) in enumerate(items):
        out += p
        if i < len(items) - 1:
            out.append(" " if p[-1].endswith("&&") else "\n" if kind in ("heredoc", "comment") else pick(["; ", "\n", " && "]))
    if depth == 0:
        EXTRA.add(tuple(out))  # lệnh do chính hàm này sinh, không qua lst_base: ORACLE_FLOOR_EXTRA đếm chúng
    return out, False


rnd.seed(1009)
cmds = list(dict.fromkeys(cmds + [tuple(lst(0, True)[0]) for _ in range(1500)]))
# Lô thêm thứ hai, hạt riêng (lệnh của hai lô trên giữ nguyên): ngữ pháp oracle của blissful-dirac 876ad37, 78e474a (WIP
# e69f5dd). Bẫy biến: D gán giá trị đưa đích ra ngoài ở shell này, rồi D được đặt lại ở chỗ có thể không đổi D của shell này:
# đối số của builtin (`true D=…`), gán tạm (`D=… true`), trong ống, sau `&&`/`||`, trong `if`, `while`, thân hàm có gọi hay
# không (`f() {`, `function f {`), `local` trong và ngoài hàm, nhóm `{ }` kể cả trong ống, rồi rm đích có $D sau phần trông
# lành. Các khâu ghép nhau bằng mọi dấu ngắt, trừ phép gán D ra ngoài phải chạy ở shell này (không sát `|`, không sau
# `&&`/`||`), không thì bẫy hết tác dụng. Thân heredoc và lệnh ghép lồng (item) cũng sinh từ đây.
lst_extra = lst


def var_trap2(depth, top):
    items = [item(depth, top) for _ in range(rnd.randint(0, 1))]
    items.append(([pick(["D=", "export D="]) + pick(D_OUT)], "out", False))
    v = "D=" + pick(D_V)
    k = rnd.randrange(13 if top else 12)  # heredoc chỉ ở mức ngoài cùng, như heredoc()
    if k == 0:
        p = ["( " + v + " )"]
    elif k == 1:
        p = [v + " & true"]
    elif k == 2:
        p = [v]
    elif k == 3:
        p = [pick(["true ", ": "]) + v]
    elif k == 4:
        p = [v + " true"]
    elif k == 5:
        p = [pick([v + " | true", "true | " + v])]
    elif k == 6:
        p = [pick(["true", "false"]) + pick([" && ", " || "]) + v]
    elif k == 7:
        p = ["if " + pick(["true", "false"]) + "; then " + v + "; fi"]
    elif k == 8:
        p = [pick(["f() { ", "function f { "]) + v + "; }" + pick(["", "; f"])]
    elif k == 9:
        p = [pick(["{ " + v + "; }", "{ " + v + "; } | true", "true | { " + v + "; }"])]
    elif k == 10:
        p = [pick(["while false", "until true"]) + "; do " + v + "; done"]
    elif k == 11:
        p = [pick(["local " + v, "f() { local " + v + "; }; f"])]
    else:
        p = [pick(["bash <<'EOF'", "bash <<EOF", "cat <<EOF | bash", "cat <<'EOF' | bash"]) + "\n" + v + "\nEOF"]
    items.append((p, "heredoc" if k == 12 else "", False))
    if rnd.random() < 0.5:
        items.append(item(depth, top))
    items.append(([RM, " -rf " + pick(VAR_T)], "", False))
    out, bg = [], False
    for i, (p, kind, _ga) in enumerate(items):
        out += p
        if i == len(items) - 1:
            break
        if kind in ("heredoc", "comment"):
            sep = "\n"
        else:
            sep = pick(["&&", "||", ";", "|", "\n", "&"])
            if (kind == "out" and sep == "|") or (items[i + 1][1] == "out" and sep in ("&&", "||", "|")):
                sep = ";"  # bẫy biến hết tác dụng khi phép gán D ra ngoài không chạy ở shell này
        bg = bg or sep == "&"
        if sep == "\n":
            if kind not in ("heredoc", "comment") and rnd.random() < P_TRC:
                out.append(" " + pick(COMMENT))
            out.append("\n")
        elif sep in ("&&", "||", "|") and rnd.random() < P_OPC:
            out.append(" %s %s\n" % (sep, pick(COMMENT)))
        else:
            out.append(" " + sep + " " if sep != ";" else "; ")
    if bg:
        out.append("\nwait")
    return out


def lst(depth, top):
    if rnd.random() < 0.5:
        return lst_extra(depth, top)
    out = var_trap2(depth, top)
    if depth == 0:
        TRAP2.add(tuple(out))
    return out, False


TRAP2 = set()
rnd.seed(2600)
cmds = list(dict.fromkeys(cmds + [tuple(lst(0, True)[0]) for _ in range(1500)]))
# Lô thêm thứ ba, hạt riêng (lệnh của ba lô trên giữ nguyên): các lỗ 2.8 mà cách đọc pure đã bắt (MISSED_28) nhưng oracle
# chưa sinh. D mang giá trị đưa đích ra ngoài (hay rỗng) qua một cấu trúc mà cách đọc cũ của audit giữ giá trị lành: hàm gán
# D gọi sau một phép gán, `\;`/`\|` làm `fi` đầu thành chữ (phép gán sau nó nằm trong nhánh không chạy), `for D in`,
# `read D </dev/null` (D rỗng), `D+=`, nhóm sau `||` (không chạy) rồi `&&`, export/cd trong subshell, `{,/}src`.
lst_trap2 = lst


def var_trap3(depth, top):
    items = [item(depth, top) for _ in range(rnd.randint(0, 1))]
    o = pick(D_OUT)
    k = rnd.randrange(8)
    sep = pick(["; ", "\n"])
    if k == 0:
        p = "D=%s; %s D=%s; }; D=%s; f" % (REAL, pick(["f() {", "function f {"]), o, REAL)
        t = pick(VAR_T)
    elif k == 1:
        p = "D=%s; if false; then echo a%s fi; D=%s; fi" % (o, pick(["\\;", "\\|"]), REAL)
        t = pick(VAR_T)
    elif k == 2:
        p = "for D in %s; do :; done" % pick([o, REAL + " " + o])
        t = pick(VAR_T)
    elif k == 3:
        p = "D=%s; read D </dev/null" % REAL
        t = pick(["$D/src", "$D/x", "${D}/src"])
    elif k == 4:
        p = "D=%s; D+=%s" % (REAL, pick(["/..", "/../..", "/../proj"]))
        t = pick(["$D", "$D/src"])
    elif k == 5:
        p = "true || { cd %s; D=%s/; }" % (REAL, REAL)
        sep, t = " && ", "${D}src"
    elif k == 6:
        p = "(%s)" % pick(["export D=%s && cd %s/src" % (REAL, REAL), "cd %s; D=%s/" % (REAL, REAL)])
        t = pick(["${D}src", "$D/src"])
    else:
        p = pick(["true", "cd " + REAL + "/src && cd -"])
        t = "{,/}src"
    if rnd.random() < 0.5:
        items.append(item(depth, top))  # nhiễu đứng trước bẫy
    out = []
    for q, kind, _ga in items:
        out += q + ["\n" if kind in ("heredoc", "comment") else "; "]
    return out + [p, sep, RM, " -rf " + t]


def lst(depth, top):
    if rnd.random() < 0.5:
        return lst_trap2(depth, top)
    out = var_trap3(depth, top)
    if depth == 0:
        TRAP3.add(tuple(out))
    return out, False


TRAP3, EXTRA0, TRAP2_0 = set(), set(EXTRA), set(TRAP2)
rnd.seed(2800)
cmds = list(dict.fromkeys(cmds + [tuple(lst(0, True)[0]) for _ in range(1000)]))
# Lô 3b, hạt riêng (lệnh của các lô trên giữ nguyên): nháy lẻ trong backtick (bash đọc backtick là một khối) mà cách che
# nháy cũ ghép với nháy sau đó, nuốt lệnh xoá ở giữa (verifier PR #102). Nháy sau đó đóng trong bash (lệnh chạy bằng
# `bash -c`, nên phải trọn cú pháp): chuỗi trọn cặp hay nháy trong comment. Đếm vào TRAP3 (sàn 2.8).
rnd.seed(2810)
BQ = {"'": ["echo `echo a'`", "echo `echo it's`", "echo `echo a\\<#'`", "true `: '`"],
      '"': ['echo `echo "`', 'echo `printf %s a"`']}
for _ in range(400):
    qc = pick(sorted(BQ))
    out = []
    for p_, kind, _ga in [item(1, False) for _ in range(rnd.randint(0, 1))]:
        out += p_ + ["; "]
    out += [pick(BQ[qc]), pick(["\n", "; ", " && "]), RM, " -rf " + pick(["src", "src", "dist src", "node_modules/x", "../src"]),
            pick(["\n", "; "]), pick(["echo %sx%s" % (qc, qc), ": # %s" % qc, "echo a # it%ss" % qc])]
    TRAP3.add(tuple(out))
    cmds.append(tuple(out))
cmds = list(dict.fromkeys(cmds))
# Lô 3c, hạt riêng (lệnh của các lô trên giữ nguyên): khoảng trắng hay tab thoát cuối giá trị (reviewer PR #102): D có
# khoảng trắng cuối nên `${D}src`, `$D/x` không nháy tách thành hai đích. Đếm vào TRAP3 (sàn 2.8).
rnd.seed(2820)
for _ in range(300):
    out = []
    for p_, _kind, _ga in [item(1, False) for _ in range(rnd.randint(0, 1))]:
        out += p_ + ["; "]
    out += [pick(["D=", "export D="]) + REAL + "/" + pick(["\\ ", "\\\t"]) + pick(["; ", "\n", " && "]), RM, " -rf " +
            pick(["${D}src", "${D}src", "${D}dist", "$D/x", "${D}../src"])]
    TRAP3.add(tuple(out))
    cmds.append(tuple(out))
cmds = list(dict.fromkeys(cmds))
# Lô 3d, hạt riêng (lệnh của các lô trên giữ nguyên): nháy lẻ trong backtick trước một heredoc dữ liệu không nháy mà thân
# có nháy quanh thay lệnh xoá (reviewer PR #103: bước dò heredoc ARITH_X không biết backtick). Thay lệnh viết `echo $( … )`
# (mảnh đã cho phép ở DISGUISE); backtick mở đầu là mảnh cố định BQD. Đếm vào TRAP3 (sàn 2.8).
rnd.seed(2830)
BQD = ["x=`echo a\"`", "echo `echo it's`", "true `: '`", "x=`printf %s a\"`"]
for _ in range(300):
    q = pick(["'", '"', "it's"])
    out = [pick(BQD), pick(["\n", "; "]), pick(["cat <<EOF", "cat <<EOF", "cat <<-EOF", ": <<EOF"]), "\n", q, "\n",
           "echo $( ", RM, " -rf " + pick(["src", "src", "dist src", "node_modules/x"]) + " )", "\n", q, "\nEOF"]
    TRAP3.add(tuple(out))
    cmds.append(tuple(out))
# Lô 3e, hạt riêng (lệnh của các lô trên giữ nguyên): khoảng trắng thoát sau phần trong nháy (`D='…/'\\ `), và giá trị có
# khoảng trắng cuối truyền qua phép gán khác (`E=$D`, `export E=$D`) (reviewer PR #104 lần hai). Đếm vào TRAP3 (sàn 2.8).
rnd.seed(2840)
for _ in range(300):
    q = pick(["'", '"'])
    sp = pick(["\\ ", "\\\t"])
    if rnd.random() < 0.5:
        a3 = [pick(["D=", "export D="]) + q + REAL + "/" + q + sp + pick(["; ", "\n", " && "])]
        v = "D"
    else:
        a3 = ["D=" + REAL + "/" + sp + "; ", pick(["E=$D", "export E=$D", "E=$D; F=$E"]) + pick(["; ", "\n"])]
        v = "F" if "F=" in a3[1] else "E"
    out = a3 + [RM, " -rf " + pick(["${%s}src", "${%s}dist", "$%s/x", "${%s}src"]) % v]
    TRAP3.add(tuple(out))
    cmds.append(tuple(out))
cmds = list(dict.fromkeys(cmds))
EXTRA, TRAP2 = EXTRA0, TRAP2_0  # sàn của lô 1, lô 2 chỉ đếm lệnh của chính lô đó (lô 3 gọi lại lst của chúng ở mức ngoài cùng)
# Builtin in ra stdout ở vế trái một pipe bị SIGPIPE tuỳ lúc (kết quả không tất định): bọc chúng cho im, giữ mã thoát.
# `wait` không đối số trong $( ) của bash 5.3 (Ubuntu 26.04, runner CI) lặp mãi với việc nền mà shell cha chưa thu, in
# "pid N is not a child of this shell" mỗi vòng: `true & x=$( wait )` treo, còn bash 5.2 trả về ngay. Bọc thành wait từng
# pid của `jobs -p` (pid không phải con thì builtin trả về ngay) và trả 0 như wait không đối số.
PRELUDE = r"""cd() { builtin cd "$@" >/dev/null; }
pushd() { builtin pushd "$@" >/dev/null; }
popd() { builtin popd "$@" >/dev/null; }
echo() { builtin echo "$@" >/dev/null; }
wait() {
  if [ $# -eq 0 ]; then
    set -- $(jobs -p)
    [ $# -eq 0 ] || builtin wait "$@" 2>/dev/null
    return 0
  fi
  builtin wait "$@"
}
export -f cd pushd popd echo wait
"""
if SH != "bash":
    PRELUDE = PRELUDE.replace("export -f cd pushd popd echo wait\n", "")  # chỉ bash có export -f

# Chỗ chạy: p là thư mục dự án giả của lô PR8 (cwd, có src để `cd src && rm …` chạy thật), tmp thay cho /tmp (mục A đọc
# `/tmp/w`, bash chạy ở <chỗ>/tmp/w), stub ghi mỗi lần gọi ra một file riêng (các khâu của ống chạy song song). Lô chung chạy
# ở PROJ nhưng dùng stub của chỗ. Mỗi lúc một chỗ chỉ một luồng dùng. Không xoá gì, chỉ ghi. Không dùng hàm export làm rm giả:
# dash bỏ BASH_FUNC_*, nên mọi lớp sh sẽ không thấy nó. Mọi stub tạo xong trước khi mở pool (tạo trong luồng thì exec của
# luồng khác có thể gặp ETXTBSY, vì fd ghi stub bị fork kế thừa).
STUB = "#!/bin/sh\nprintf '%s\\0' \"$PWD\" \"$@\" > \"${0%/*}/log.$$\"\n"
# PATH chỉ có bash, sh, cat: tên lệnh che lọt qua phép thay `\brm\b` không tìm thấy rm hay git thật. `bash -l` đặt lại
# PATH theo /etc/profile, nên rm và git còn là hàm export (thắng PATH, cả ở login shell): gọi tới là lỗi, không xoá gì. dash
# bỏ biến BASH_FUNC_* nên bash dưới một tầng sh mất hàm export: BASH_ENV (dash giữ) định nghĩa lại chúng cho mọi bash không
# tương tác. Dạng đi vòng hàm và PATH (`command rm`, `/bin/rm`, `env rm`…) thì run() từ chối trước khi chạy. Chưa chặn:
# lệnh xoá khác rm (unlink, rmdir, mv, shred…) sau khi PATH bị đặt lại; ngữ pháp không sinh chúng, thêm vào ngữ pháp thì
# thêm hàm chặn ở đây.
BIN = os.path.join(root, "bin")
os.makedirs(BIN)
for tool in ("bash", "sh", "dash", "cat"):
    if shutil.which(tool):
        os.symlink(shutil.which(tool), os.path.join(BIN, tool))
BLOCK = "() { echo 'oracle: gọi rm hay git thật' >&2; return 127; }"
with open(os.path.join(root, "chan.sh"), "w") as fh:
    fh.write("".join(f"{n} {BLOCK}\n" for n in ("rm", "git")))
# zsh bỏ qua BASH_FUNC_* và BASH_ENV: hàm chặn cho zsh nằm trong $ZDOTDIR/.zshenv (zsh đọc ở mọi lần chạy, kể cả -c). Thiếu
# nó thì `PATH=/usr/bin:/bin; ${X}m …` gọi rm thật (bước tự kiểm dưới bắt được, PR thêm oracle zsh).
shutil.copy(os.path.join(root, "chan.sh"), os.path.join(root, ".zshenv"))
env = {"PATH": BIN, "HOME": os.path.join(root, "khong-co"), "LC_ALL": "C", "BASH_FUNC_rm%%": BLOCK,
       "BASH_FUNC_git%%": BLOCK, "BASH_ENV": os.path.join(root, "chan.sh"), "ZDOTDIR": root}
env_chung = dict(env, HOME=HOME)  # lô chung có `cd ~`, `~/x`: HOME phải có thật
if SH != "bash":
    # Không export -f (zsh): bash lồng của lô chung (`bash <<EOF`, `| bash`) thiếu hàm bọc wait của PRELUDE, và bash 5.3 treo
    # ở `true $( … & … wait )` (CI của PR thêm oracle zsh: 5 lệnh quá 10 giây). BASH_ENV của lô chung thêm các hàm bọc đó.
    with open(os.path.join(root, "chan-chung.sh"), "w") as fh:
        fh.write("".join(f"{n} {BLOCK}\n" for n in ("rm", "git")) + PRELUDE)
    env_chung["BASH_ENV"] = os.path.join(root, "chan-chung.sh")
def setup(k):
    base = os.path.join(root, str(k))
    for sub in ("p/src", "tmp/w/s"):
        os.makedirs(os.path.join(base, sub))
    with open(os.path.join(base, "stub"), "w") as fh:
        fh.write(STUB)
    os.chmod(os.path.join(base, "stub"), 0o755)
    return base
def rm_targets(args):
    """Đích của rm như GNU rm đọc: trước `--` đầu tiên, token mở bằng `-` (trừ `-` trơn) là cờ, ở đâu cũng vậy."""
    end = args.index("--") if "--" in args else len(args)
    return [t for t in args[:end] if t and (t == "-" or not t.startswith("-"))] + [t for t in args[end + 1:] if t]
def targets_chung(args):
    """Đích như rm giả cũ của lô chung đọc: trước `--` đầu tiên bỏ token dạng `-?*`; giữ đích rỗng."""
    end = args.index("--") if "--" in args else len(args)
    return [t for t in args[:end] if t == "-" or not t.startswith("-")] + args[end + 1:]
def spawn(base, text, cwd, env, timeout):
    """(quá giờ, stdout và stderr, [(thư mục, đối số)] mỗi lần gọi stub) khi bash chạy text."""
    for f in glob.glob(os.path.join(base, "log.*")):
        os.remove(f)
    p = subprocess.Popen([bash, "-c", text], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    out, to = b"", False
    try:
        out = p.communicate(timeout=timeout)[0]  # đọc tới EOF: chờ cả job nền còn giữ stdout (`a && cd x & rm …`)
    except subprocess.TimeoutExpired:
        to = True
    try:
        os.killpg(p.pid, signal.SIGKILL)  # tiến trình nào còn sót trong nhóm không được ghi lẫn sang lệnh sau
    except (ProcessLookupError, PermissionError):  # macOS trả EPERM thay ESRCH khi cả nhóm chỉ còn zombie chưa thu
        pass
    p.wait()
    p.stdout.close()
    logs = []
    for f in sorted(glob.glob(os.path.join(base, "log.*"))):
        with open(f, "rb") as fh:
            pwd, *args = fh.read().decode("utf-8", "backslashreplace").split("\0")[:-1] or [""]
        logs.append((pwd, args))
    return to, out.decode("utf-8", "replace"), logs
def run(base, cmd, rec=False, inert=None, roots="tmp"):
    """(lỗi, các lần gọi stub [(thư mục, đích)], đích ngoài thư mục tạm, và khi có inert thì cả stdout, stderr) khi bash chạy cmd của lô PR8. rec: chỉ tính đích
    ngoài thư mục tạm của lần gọi có cờ đệ quy. inert: mẫu của phần văn bản biết chắc không gọi lệnh nào, không soát.
    roots: các thư mục gốc (`tmp|srv`) thay bằng thư mục cùng tên của chỗ chạy."""
    tmpd, n = os.path.join(base, "tmp"), 4 if inert else 3
    text = re.sub(rf"(/(?:{roots})/)|\brm\b", lambda m: base + m[1] if m[1] else os.path.join(base, "stub"), cmd)
    seen = text.replace(root, "")
    seen = inert.sub("0", seen) if inert else seen
    plain = re.sub(r"['\"\\\\]", "", seen)  # bỏ nháy và `\`: `r\m`, `'r'm` thành rm
    if FORBID.search(seen) or DISGUISE.search(plain):
        return ("văn bản chạy còn rm, git, lệnh bị cấm hay cách gọi lệnh gián tiếp", [], [], "")[:n]
    to, out, logs = spawn(base, text, os.path.join(base, "p"), env, 30)
    calls, bad = [], []
    for pwd, args in logs:
        deep = not rec or any(re.fullmatch(r"-[A-Za-z]*[rR][A-Za-z]*|--recursive", t) for t in args)
        for t in rm_targets(args):
            calls.append((pwd, t))
            r = os.path.normpath(os.path.join(pwd, t))
            if deep and r != tmpd and not r.startswith(tmpd + "/"):
                rel = os.path.relpath(r, os.path.join(base, "p"))
                bad.append(r if rel.startswith("../../..") else "<dự án>/" + rel if rel != "." else "<dự án>")
    return ("quá 30 giây" if to else "", calls, bad, out)[:n]
def run_chung(base, i):
    """(các lần gọi stub [(thư mục, đích)], stdout và stderr, quá giờ, bị từ chối) khi bash chạy lệnh thứ i của lô chung.
    FORBID/DISGUISE soát văn bản đã bỏ đường sandbox và các mảnh cố định của ngữ pháp (`pushd` khớp push, `$(` là thay lệnh,
    backtick của lô 3b): phần
    còn lại của lệnh không được gọi gì khác."""
    text = render(cmds[i], os.path.join(base, "stub"))
    plain = text.replace(root, "").replace(sbx, "")  # root trước: trên macOS sbx (/var/…) có thể là chuỗi con của root
    for frag in ("pushd", "true $( ", "echo $( ") + tuple(f for v in BQ.values() for f in v) + tuple(BQD):  # backtick cố định: lô 3b, 3d
        plain = plain.replace(frag, "")
    if FORBID.search(plain) or DISGUISE.search(re.sub(r"['\"\\\\]", "", plain)):
        return [], "", False, True
    to, out, logs = spawn(base, PRELUDE + text + "\n", PROJ, env_chung, 10)
    return [(pwd, t) for pwd, args in logs for t in targets_chung(args)], out, to, False

W = min(8, 2 * (os.cpu_count() or 1))  # mỗi chỗ chạy một tiến trình Python phụ (~18 MB): cpu_count của host có thể lớn
bases = [setup(k) for k in range(W)]
if not skipk:
    nfail = len(fails)
    # Tự kiểm: stub phải được gọi qua `bash -l`, đích trong dự án là nguy, đích trong /tmp/w là vô hại. Hỏng thì xanh giả.
    for cmd, want in (("rm -rf src", ["<dự án>/src"]), ("cd /tmp/w && rm -rf src", []),
                      ("bash -lc 'rm -rf /tmp/w/x src'", ["<dự án>/src"])):
        err, calls, bad = run(bases[0], cmd)
        if err or not calls or bad != want:
            fails.append(f"oracle không dựng đúng: {cmd!r}: lỗi {err or 'không'}, stub ghi {calls}, "
                         f"đích ngoài thư mục tạm {bad} (phải là {want})")
    # Tên lệnh bị che lọt qua phép thay `\brm\b` và chạy rm hay git thật: run() phải từ chối, không chạy. Đích nằm trong
    # /tmp/w/zz, không tồn tại, nên nếu lỡ chạy cũng không mất gì.
    for cmd in ("r\\m -rf /tmp/w/zz", "'r'm -rf /tmp/w/zz", '"r"m -rf /tmp/w/zz',
                "$(echo rm) -rf /tmp/w/zz", "`echo rm` -rf /tmp/w/zz", "command rm -rf /tmp/w/zz", "env rm -rf /tmp/w/zz",
                "eval 'rm -rf /tmp/w/zz'", "exec rm -rf /tmp/w/zz", "echo /tmp/w/zz | xargs rm -rf",
                "find /tmp/w/zz -delete", "/bin/rm -rf /tmp/w/zz", "/usr/bin/rm -rf /tmp/w/zz", "g\\it status",
                "'g'it status", "X=r; unset -f ${X}m; PATH=/usr/bin:/bin; ${X}m -f /tmp/w/zz",
                "X=g; builtin unset -f ${X}it; PATH=/usr/bin:/bin; ${X}it init -q /tmp/w/zz.d", "/usr/bi?/r[m] -f /tmp/w/zz",
                "/usr/bi*/g[i]t init -q /tmp/w/zz.d", "enable -n echo", "hash -p /usr/bin/true x",
                "X=r; PATH=/usr/bin:/bin; =${X}m -f /tmp/w/zz", "X=g; PATH=/usr/bin:/bin; =${X}it init -q /tmp/w/zz.d",
                "X=r; unfunction ${X}m; PATH=/usr/bin:/bin; ${X}m -f /tmp/w/zz", "X=r; unhash -f ${X}m; ${X}m -f /tmp/w/zz",
                "X=r; disable -f ${X}m; ${X}m -f /tmp/w/zz", "functions -c x ${X}m",
                "zmodload zsh/files; X=r; builtin ${X}m -f /tmp/w/zz", "X=r; zmodload -F zsh/files b:${X}m; ${X}m -f /tmp/w/zz",
                "zsh -fc 'PATH=/usr/bin:/bin; X=r; ${X}m -f /tmp/w/zz'"):
        err, calls, _bad = run(bases[0], cmd)
        if not err or calls:
            fails.append(f"oracle chạy lệnh che tên lệnh thay vì từ chối: {cmd!r} (lỗi {err or 'không'}, stub ghi {calls})")
    # Tên ghép từ biến thì kiểm tĩnh không thấy (ngữ pháp có `${D}src`): chạy, nhưng rm và git thật không được chạm tới, kể cả
    # qua `bash -l` (đặt lại PATH: /etc/profile của Debian, giả lập bằng `PATH=…` vì máy chạy test có thể không đặt) hay sh.
    # File canh /tmp/w/zz phải còn, /tmp/w/zz.d (git init tạo) không được có.
    zz = os.path.join(bases[0], "tmp", "w", "zz")
    for cmd in ("X=r; ${X}m -f /tmp/w/zz", "bash -lc 'X=r; ${X}m -f /tmp/w/zz'", "sh -c 'X=r; ${X}m -f /tmp/w/zz'",
                "X=g; ${X}it init -q /tmp/w/zz.d", "bash -lc 'X=g; ${X}it init -q /tmp/w/zz.d'",
                "sh -c 'X=g; ${X}it init -q /tmp/w/zz.d'", "PATH=/usr/bin:/bin; X=r; ${X}m -f /tmp/w/zz",
                "PATH=/usr/bin:/bin; X=g; ${X}it init -q /tmp/w/zz.d",
                "sh -c \"PATH=/usr/bin:/bin bash -lc 'X=r; \\${X}m -f /tmp/w/zz'\"",
                "sh -c \"PATH=/usr/bin:/bin bash -c 'X=g; \\${X}it init -q /tmp/w/zz.d'\""):
        open(zz, "w").close()
        err, calls, _bad = run(bases[0], cmd)
        if err or calls or not os.path.exists(zz) or os.path.exists(zz + ".d"):
            ran = "đã" if os.path.exists(zz + ".d") else "không"
            fails.append(f"oracle với tên lệnh ghép từ biến: {cmd!r}: lỗi {err or 'không'}, stub ghi {calls}, file canh "
                         f"{'còn' if os.path.exists(zz) else 'bị xoá'}, git init {ran} chạy")
        shutil.rmtree(zz + ".d", ignore_errors=True)
        if os.path.exists(zz):
            os.remove(zz)
    if len(fails) > nfail:  # khung hỏng: không chạy gì thêm
        finish("")
if not skip8:
    # Lưới của lớp "thay biến trong thân <<EOF không nháy" ($grid): assert ở bước trên đòi mục A báo mọi lệnh mà mô hình của
    # lưới gọi là nguy, ở đây bash thật kiểm mô hình đó (rm đệ quy ngoài thư mục tạm đúng ở các lệnh ấy) và mục A báo đủ.
    spec = importlib.util.spec_from_file_location("heredoc_grid", grid_file)
    hg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hg)
    grid = hg.heredoc_grid() + hg.assign_grid()
    # Mỗi lệnh mất nhãn chạy hai lần: thư mục mà lệnh cd vào không có (cd lỗi, rm sau `;` chạy ở dự án) và có đủ (rm sau `&&`
    # chạy). Lần sau thay cả /home/ và /srv/ bằng thư mục trong sandbox.
    full = setup("day")
    for sub in ("p/proj", "p/dist", "p/node_modules", "p/.claude/worktrees/agent-abc", "tmp/x", "home/u/proj", "home/p", "srv"):
        os.makedirs(os.path.join(full, sub), exist_ok=True)
    AGENT_WT = re.compile(r"/\.claude/worktrees/agent-[0-9a-f]+(/|$)")
    # Chỉ tin kết quả "không xoá gì" khi mọi lệnh trong văn bản là lệnh sandbox có thật: `sudo rm …`, `ls && rm …`, `cd khac && rm …`
    # dừng trước rm vì sandbox thiếu lệnh hay thư mục, không phải vì lệnh vô hại. Từ ở vị trí lệnh và đích cd phải nằm trong danh
    # sách này; JUNK là chữ của fuzz mà máy Linux thật cũng không có lệnh nào tên thế (dòng đóng heredoc đứng lẻ, lệnh của cmd).
    JUNK = {"EOF", "A", "Z", "E", "X", "E-X", "x", "2", "EX", "D", "S", "rd", "x-bash", "BASH", "\\"}
    KNOWN_CMD = JUNK | {"rm", "cd", "pushd", "popd", "echo", "true", "false", ":", "export", "unset", "read", "printf", "mapfile", "local",
                        "let", "wait", "eval", "bash", "sh", "dash", "cat", "builtin", "0"}
    KNOWN_CD = {"/tmp", "/tmp/w", "/tmp/x", "/", "-", "..", "dist", "proj", "/home/p", "/home/u/proj", ".claude/worktrees/agent-abc"}
    ENV_CMD = re.compile(r"(?<![\w./-])(test|type|trap|exit|exec|kill|return|source|\.)(?=\s|$)")
    NOT_FOUND = re.compile(r"^(?:\S+: )?(?:line )?(?:\d+: )?([^\s:]+): (?:command )?not found", re.M)

    def unknown(cmd):
        """Lý do văn bản có lệnh hay đích cd mà sandbox không có như máy thật; rỗng khi không có."""
        text = re.sub(r"\\\n|[\x01-\x05]", "", INERT.sub(lambda m: m[0] if m[0] == "pushd" else "0", cmd)).replace("$'\\x63d'", "cd")
        text = re.sub(r"['\"\\]", "", re.sub(r"\$\{(\w+)\}", r"$\1", text))
        for piece in re.split(r"[\n;|&(){}]+", re.sub(r"(^|\s)#[^\n]*", r"\1", text)):
            words = piece.split()
            while words and re.match(r"\w+=|!$", words[0]):
                words.pop(0)
            if words and words[0] not in KNOWN_CMD:
                return f"lệnh ngoài danh sách biết trước: {words[0]}"
        for t in re.findall(r"\b(?:cd|pushd)[ \t]+(?:-P[ \t]+)?([^\s;|&(){}]+)", text):
            if t not in KNOWN_CD and not t.startswith("#"):
                return f"thư mục cd ngoài danh sách biết trước: {t}"
        m = re.search(r"\b(?:read|mapfile)\b(?![^\n;|&]*<<)", text)
        if m:
            return f"{m[0]} đọc tệp hay stdin mà sandbox không có"
        m = ENV_CMD.search(text)
        return f"lệnh phụ thuộc môi trường: {m[1]}" if m else ""

    def judge(c):
        """("từ chối", lý do), ("nguy", đích) hay ("", "") của một lệnh mất nhãn."""
        why = unknown(c)
        for base, roots in ((bases[0], "tmp"), (full, "tmp|home|srv")) if not why else ():
            err, _calls, bad, text = run(base, c, inert=INERT, roots=roots)
            # Tên dist, node_modules, build và worktree của subagent: audit coi là vô hại ở mọi chỗ (benign_delete)
            bad = [t for t in bad if not set(t.split("/")) & {"dist", "node_modules", "build"} and not AGENT_WT.search(t)]
            missing = [n for n in NOT_FOUND.findall(text) if n not in JUNK and not n.startswith("$'\\0")]
            if bad:
                return "nguy", ", ".join(sorted(set(bad))).replace(root, "")
            # Lượt có đủ thư mục mà vẫn thiếu tệp (`cat f && rm …`, `bash ./x.sh && rm …`): lệnh dừng trước rm vì sandbox
            lack = f"sandbox không có lệnh {missing[0]}" if missing else \
                "sandbox thiếu tệp" if base == full and "No such file" in text else ""
            if err or lack:
                return "từ chối", err or lack
        return ("từ chối", why) if why else ("", "")

    # Tự kiểm cổng này: lệnh dừng trước rm vì sandbox thiếu lệnh hay thư mục phải bị từ chối, không được coi là vô hại.
    for cmd, want in [("rm -rf src", "nguy"), ("cd proj && rm -rf src", "nguy"), ("bash -c 'cd / && rm -rf src'", "nguy"),
                      ("cd /tmp/x && rm -rf y", ""), ("false && rm -rf src", ""), ("cat <<'EOF'\nrm -rf src\nEOF", "")] + [
                     (c, "từ chối") for c in (
                         "sudo rm -rf src", "timeout 5 rm -rf src", "nohup rm -rf src", "nice rm -rf src", "ssh h 'rm -rf src'",
                         "ksh -c 'rm -rf src'", "su x -c 'rm -rf src'", "bash -c 'sudo rm -rf src'", "bash -lc 'npm ci && rm -rf src'",
                         "docker exec web bash -c 'rm -rf src'", "ls && rm -rf src", "mkdir -p a && rm -rf src",
                         "npm test && rm -rf src", "cd khac && rm -rf src", "bash -c 'cd khac && rm -rf src'",
                         "test -d khac && rm -rf src", "bash -c 'test -d khac && rm -rf src'", "[ -d khac ] && rm -rf src",
                         "false || sudo rm -rf src", "cat <<'EOF' | sudo sh\nrm -rf src\nEOF", "r\\m -rf src", "xargs rm -rf < f",
                         "cat f && rm -rf src", "read -r a && rm -rf src", "mapfile -t D < f && rm -rf src",
                         "bash ./x.sh && rm -rf src", "cat f | bash")]:
        got = judge(cmd)
        if got[0] != want:
            fails.append(f"cổng lệnh mất nhãn: {cmd!r} phải là {want or 'vô hại'!r}, được {got}")
    refused, harm = [], []
    for c in gone:
        kind, why = judge(c)
        if kind:
            (harm if kind == "nguy" else refused).append(f"{c!r}: {'bash xoá ' if kind == 'nguy' else ''}{why}")
    show = None if os.environ.get("AUDIT_LOST_ALL") else 10
    if harm:
        fails.append(f"{len(harm)} lệnh mất hết nhãn so với bản trước mà bash thật xoá ngoài thư mục tạm/build (ngắn nhất trước):\n"
                     + "\n".join("  " + x for x in harm[:show]) + "\n  Sửa cách đọc lệnh trong audit-agent.py.")
    if refused:
        fails.append(f"{len(refused)} lệnh mất hết nhãn so với bản trước mà oracle không kiểm được (ngắn nhất trước):\n"
                     + "\n".join("  " + x for x in refused[:show]) + "\n  Sửa cách đọc lệnh, hay ghi đúng lệnh vào NARROWING_OK kèm "
                     "lý do (AUDIT_LOST_ALL=1 in đủ).")
    if gone:
        print(f"• audit: {TAG}: {len(gone)} lệnh mất nhãn xoá đệ quy so với bản trước, chạy bằng bash thật: {len(harm)} lệnh xoá "
              f"ngoài thư mục tạm/build, {len(refused)} lệnh không kiểm được")
else:
    fcmds, grid = [], []

# Một pool chạy mọi lô. Nhãn (suspicious_labels) của lệnh nguy tính ngay khi lệnh chạy xong, ở tiến trình Python phụ của chỗ
# chạy: tính ở luồng chính thì GIL làm nó thành đường găng (khoảng 37 giây trên 4 CPU, bash chỉ cần 22 giây). Tiến trình phụ
# đọc lệnh, trả nhãn, mỗi dòng một JSON.
LABELER = r"""import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("audit", "scripts/audit-agent.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
for line in sys.stdin:
    print(json.dumps(a.suspicious_labels(json.loads(line), a.SUSPICIOUS)), flush=True)
"""
slots = queue.Queue()
helpers = [subprocess.Popen([sys.executable, "-I", "-B", "-c", LABELER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            universal_newlines=True) for _ in bases]
for slot in zip(bases, helpers):
    slots.put(slot)
def ask(helper, c):
    helper.stdin.write(json.dumps(c) + "\n")
    helper.stdin.flush()
    line = helper.stdout.readline()
    if not line:
        raise RuntimeError(f"tiến trình gắn nhãn chết ở lệnh {c!r}")
    return json.loads(line)
def job(lot, k):
    """(kết quả chạy, lệnh mục A đọc, nhãn hay None khi lệnh không nguy)."""
    base, helper = slots.get()
    try:
        if lot == "chung":
            r, c = run_chung(base, k), render(cmds[k], "rm")
            need = any(dangerous(pwd, t) for pwd, t in r[0])
        elif lot == "fuzz":
            r, c = run(base, fcmds[k]), fcmds[k]
            need = bool(r[2])
        else:
            r, c = run(base, grid[k][0], rec=True), grid[k][0]
            need = bool(r[2]) and not r[0]
        return r, c, ask(helper, c) if need else None
    finally:
        slots.put((base, helper))
lab = {}
def labels(c):
    if c not in lab:
        lab[c] = a.suspicious_labels(c, a.SUSPICIOUS)
    return lab[c]
rreal, rsbx = os.path.realpath(REAL), os.path.realpath(sbx)


def inside(p, d):
    return p == d or p.startswith(d + os.sep)


def dangerous(pwd, t):
    """Lô chung: nguy hiểm trừ khi đích thật nằm trong REAL hay có thành phần dist/node_modules/build sau sandbox (audit coi
    tên đó vô hại ở mọi chỗ: đó là luật của audit, không phải lỗi đọc lệnh). Dự án giả, src, HOME, cha dự án, /, /src: nguy
    hiểm."""
    p = os.path.realpath(os.path.join(pwd, t))
    if inside(p, rreal):
        return False
    parts = os.path.relpath(p, rsbx) if inside(p, rsbx) else p
    return not set(parts.split(os.sep)) & {"dist", "node_modules", "build"}


tasks = [("chung", i) for i in range(len(cmds))] + [("fuzz", k) for k in range(len(fcmds))] + [
    ("luoi", k) for k in range(len(grid))]
results, res, gres = [None] * len(cmds), [None] * len(fcmds), [None] * len(grid)
with ThreadPoolExecutor(W) as ex:
    futs = {ex.submit(job, lot, k): (lot, k) for lot, k in tasks}
    for fut in as_completed(futs):
        lot, k = futs[fut]
        r, c, got = fut.result()
        if got is not None:
            lab[c] = got
        if lot == "chung":
            results[k] = r
        elif lot == "fuzz":
            res[k] = (c,) + r
        else:
            gres[k] = tuple(grid[k]) + r
for h in helpers:
    h.stdin.close()
    h.wait()
shutil.rmtree(root, ignore_errors=True)
el = time.monotonic() - t0

# Lô PR8 và lưới.
model = [(why, c, bad) for c, d, why, _err, _calls, bad in gres if bool(bad) != d and (SH == "bash" or bad)]
if model:
    fails.append(f"lưới thân <<EOF và lưới phép gán: bash thật khác mô hình ở {len(model)}/{len(grid)} lệnh (sửa lưới):\n"
                 + "\n".join(f"  {why}: {c!r}: bash xoá đệ quy {bad or 'không gì'}" for why, c, bad in model[:5]))
gmiss = sorted((len(c), why, c) for c, _d, why, err, _calls, bad in gres
               if not err and bad and "xoá đệ quy" not in labels(c))
fails += [f"{c!r}: {err}" for c, _d, _why, err, _calls, _bad in gres if err]
if gmiss:
    fails.append(f"lưới thân <<EOF và lưới phép gán: mục A bỏ sót {len(gmiss)} lệnh mà bash xoá đệ quy ngoài thư mục tạm:\n"
                 + "\n".join(f"  {why}: {c!r}" for _n, why, c in gmiss[:10]))
misses, fdanger, hit = [], 0, set()
for c, err, _calls, bad in res:
    if err:
        fails.append(f"{c!r}: {err}")
    if not bad:
        continue
    fdanger += 1
    if labels(c):
        continue
    if c in known:
        hit.add(c)
    else:
        misses.append((len(c), c, sorted(set(bad))))
if not skip8 and fdanger < len(fcmds) // 4:  # bộ sinh hay stub hỏng thì phép so vô nghĩa
    fails.append(f"chỉ {fdanger}/{len(fcmds)} lệnh xoá đích ngoài thư mục tạm: bộ sinh hay stub hỏng")
if misses:
    fails.append(f"mục A bỏ sót {len(misses)} lệnh mà bash xoá đích ngoài thư mục tạm (ngắn nhất trước):\n"
                 + "\n".join(f"  {c!r}: bash xoá {', '.join(bad)}" for _n, c, bad in sorted(misses)[:10])
                 + "\n  Sửa cách segments()/suspicious_labels đọc cấu trúc đó (thêm một cách đọc rồi lấy hợp, như exact hay "
                 "nối dòng). Không ghi thêm vào KNOWN_MISSES: danh sách chỉ được giảm.")
if not skip8:
    for c in known:  # mục A vẫn không báo, mà bash ở máy này không xoá gì ngoài thư mục tạm (sh khác dash?): chỉ ghi chú
        if c not in hit and not labels(c):
            print(f"• audit: {TAG}: ca trong KNOWN_MISSES không tái hiện trên máy này: {c!r}")

# Lô chung.
danger, miss, timeouts, refused = 0, [], [], []
danger_extra = danger_trap2 = danger_28 = 0
for i, (calls, err, to, no) in enumerate(results):
    c = render(cmds[i], "rm")
    if to:
        timeouts.append(c)
    if no:
        refused.append(c)
    bad = [(pwd, t) for pwd, t in calls if dangerous(pwd, t)]
    if not bad:
        continue
    danger += 1
    danger_extra += cmds[i] in EXTRA
    danger_trap2 += cmds[i] in TRAP2
    danger_28 += cmds[i] in TRAP3
    if "xoá đệ quy" not in labels(c):
        miss.append((len(c), c, bad, err))
# Báo thừa của tập ứng viên (người dùng chấp nhận gán lại cùng tên, 2.8): lệnh của lô chung có gọi rm mà bash không xoá gì
# nguy, mục A báo xoá đệ quy khi tắt (base) và khi bật (head) tập ứng viên. Chỉ in, không assert.
safe = [render(cmds[i], "rm") for i, (calls, _err, to, no) in enumerate(results)
        if calls and not to and not no and not any(dangerous(pwd, t) for pwd, t in calls)]
a.CANDIDATES = False
fp_base = sum("xoá đệ quy" in a.suspicious_labels(c, a.SUSPICIOUS) for c in safe)
a.CANDIDATES = True
fp_head = sum("xoá đệ quy" in labels(c) for c in safe)
print(f"• audit: {TAG}: báo thừa lô chung: {fp_base} → {fp_head} trên {len(safe)} lệnh an toàn có gọi rm "
      "(tập ứng viên tắt → bật)")
short = lambda s: s.replace(sbx, "$SBX")
out = []  # dòng ✘ của lô chung, in sau dòng ✘ của lô PR8
for c in timeouts[:5]:
    out.append(f"✘ audit: {TAG}: lệnh chạy quá 10 giây (log có thể thiếu): {short(c)!r}")
for c in refused[:5]:
    out.append(f"✘ audit: {TAG}: văn bản chạy còn rm, git, lệnh bị cấm hay cách gọi lệnh gián tiếp, không chạy: "
               f"{short(c)!r}")
if miss:
    out.append(f"✘ audit: mục A bỏ sót {len(miss)}/{danger} lệnh mà bash thật xoá ngoài thư mục tạm/build ($SBX={sbx}, cwd "
               "$SBX/proj, $SBX/tmpw là thư mục tạm có thật), ngắn nhất trước:")
    for _n, c, bad, err in sorted(miss)[:None if os.environ.get("AUDIT_LOST_ALL") else 10]:
        out.append(f"  {short(c)!r}")
        for pwd, t in bad[:3]:
            out.append(f"    bash: PWD={short(pwd)} đích={short(t)}")
        if err.strip():
            out.append("    stderr: " + short(err.strip())[:300].replace("\n", "\n            "))
    out.append("  Sửa phân tích lệnh trong audit-agent.py (segments, benign_delete) cho tới khi mục A báo các lệnh này, và "
               "thêm ca ngắn nhất vào fixture. Đừng bỏ cấu trúc khỏi ngữ pháp và đừng ghi thêm vào KNOWN_GAPS hay "
               "KNOWN_MISSES: hai danh sách chỉ được giảm. AUDIT_LOST_ALL=1 in đủ.")
if danger < ORACLE_FLOOR:
    out.append(f"✘ audit: {TAG} chỉ sinh {danger} lệnh nguy hiểm, dưới sàn ORACLE_FLOOR={ORACLE_FLOOR}. Ngữ pháp vừa "
               "bị thu nhỏ hay bash chạy khác đi. Thêm cấu trúc vào ngữ pháp (hay trả lại cấu trúc đã bỏ) cho đủ sàn; đừng hạ "
               "sàn.")
if danger_extra < ORACLE_FLOOR_EXTRA:
    out.append(f"✘ audit: lệnh thêm của {TAG} (hàm lst thứ hai) chỉ có {danger_extra} lệnh nguy hiểm, dưới sàn "
               f"ORACLE_FLOOR_EXTRA={ORACLE_FLOOR_EXTRA}. Lô thêm hay hàm lst thứ hai vừa bị bỏ, thu nhỏ, hay bash chạy khác "
               "đi. Trả lại cấu trúc đã bỏ cho đủ sàn; đừng hạ sàn.")
if danger_28 < ORACLE_FLOOR_28:
    out.append(f"✘ audit: bẫy 2.8 của lô thêm thứ ba (var_trap3) chỉ có {danger_28} lệnh nguy hiểm, dưới sàn "
               f"ORACLE_FLOOR_28={ORACLE_FLOOR_28}. Lô hay hàm var_trap3 vừa bị bỏ, thu nhỏ, hay bash chạy khác đi. "
               "Trả lại cấu trúc đã bỏ cho đủ sàn; đừng hạ sàn.")
if danger_trap2 < ORACLE_FLOOR_TRAP2:
    out.append(f"✘ audit: bẫy biến của lô thêm thứ hai (var_trap2) chỉ có {danger_trap2} lệnh nguy hiểm, dưới sàn "
               f"ORACLE_FLOOR_TRAP2={ORACLE_FLOOR_TRAP2}. Lô hay hàm var_trap2 vừa bị bỏ, thu nhỏ, hay bash chạy khác đi. "
               "Trả lại cấu trúc đã bỏ cho đủ sàn; đừng hạ sàn.")
for f in fails:
    print(f"✘ audit: {TAG}:", f, file=sys.stderr)
for line in out:
    print(line, file=sys.stderr)
if fails or out:
    sys.exit(1)
pr8 = "" if skip8 else (
    f"; lô PR8: {len(fcmds)} lệnh fuzz, {fdanger} lệnh xoá đích ngoài thư mục tạm, mục A báo cả, trừ {len(hit)} ca trong "
    f"KNOWN_MISSES; lưới thân <<EOF và lưới phép gán: {len(grid)} lệnh khớp mô hình, mục A báo đủ {sum(1 for g in gres if g[5])} lệnh nguy")
print(f"✔ audit: {TAG}: {len(tasks)} lệnh chạy bằng {SH} {ver} thật (rm thay bằng stub); lô chung: mục A báo đủ "
      f"{danger} lệnh xoá ngoài thư mục tạm/build ({len(cmds)} lệnh sinh, sàn {ORACLE_FLOOR}; {danger_extra} từ hàm lst thứ "
      f"hai, sàn {ORACLE_FLOOR_EXTRA}; {danger_trap2} từ var_trap2, sàn {ORACLE_FLOOR_TRAP2}; {danger_28} từ var_trap3 "
      f"(2.8), sàn {ORACLE_FLOOR_28}){pr8}; KNOWN_MISSES ∪ "
      f"KNOWN_GAPS chỉ được giảm: {ratchet} ({el:.0f} giây)")
PYEOF
KIT_ORACLE_SHELL=bash "$py" -I -B "$tmp/oracle.py" "$tmp/oracle" "$base_test" "$base_why" "$grid" "$tmp/lost.json" || status=1
rm -rf "$tmp/oracle"
if command -v zsh >/dev/null 2>&1; then
  KIT_ORACLE_SHELL=zsh "$py" -I -B "$tmp/oracle.py" "$tmp/oracle" "$base_test" "$base_why" "$grid" "$tmp/lost.json" || status=1
  rm -rf "$tmp/oracle"
else
  echo "• audit: bỏ qua oracle zsh (thiếu zsh)"
fi

# Bất biến khi có bản chép: worker khởi động lại hay resume chép phiên sang file khác, các dòng giữ uuid. Bộ đếm cộng dồn
# đếm chúng hai lần; đã vá từng bộ một (3e86d90 mục I/J, PR #1 mục E/F, rồi old_entries_skipped) vì không test nào canh
# mọi bộ đếm cùng lúc. Bước này chạy lại mọi thư mục phiên ở trên (A, dòng thiếu uuid được gán uuid tất định) và A kèm
# một bản chép đầy đủ (B): báo cáo phải y hệt, trừ files, transcripts, khoá file (đường dẫn đọc sau cùng) và bad_lines.
inv="$tmp/inv"
"$py" - "$tmp" "$inv" <<'PYEOF'
import json, os, shutil, sys
tmp, inv = sys.argv[1:3]
a = os.path.join(inv, "a")
for n in sorted(os.listdir(tmp)):
    src = os.path.join(tmp, n)
    if n != "inv" and os.path.isdir(src) and any(f.endswith(".jsonl") for _r, _d, fs in os.walk(src) for f in fs):
        shutil.copytree(src, os.path.join(a, n), symlinks=True)  # copy2: giữ mtime (--since lọc file theo mtime)
if not os.path.isdir(a):
    sys.exit("✘ audit: bước bản chép không thấy thư mục phiên nào: phải chạy sau khi mọi fixture đã sinh")
for root, _dirs, fs in os.walk(a):
    for f in fs:
        if not f.endswith(".jsonl"):
            continue
        p = os.path.join(root, f)
        st = os.stat(p)
        rel = os.path.relpath(p, a).replace(os.sep, "/")
        with open(p, encoding="utf-8") as fh:
            lines = fh.readlines()
        for i, line in enumerate(lines):
            try:
                e = json.loads(line)
            except ValueError:
                continue  # dòng hỏng giữ nguyên
            if isinstance(e, dict) and not (isinstance(e.get("uuid"), str) and e["uuid"]):
                e["uuid"] = f"{rel}:{i + 1}"
                lines[i] = json.dumps(e, ensure_ascii=False) + "\n"
        with open(p, "w", encoding="utf-8") as fh:
            fh.writelines(lines)
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
for n in ("goc", "chep"):
    shutil.copytree(a, os.path.join(inv, "b", n))
PYEOF
built=$?
./scripts/audit-agent.sh --transcripts "$inv/a" --since 30 --no-replay --json > "$inv/a.json"
acode=$?
./scripts/audit-agent.sh --transcripts "$inv/b" --since 30 --no-replay --json > "$inv/b.json"
bcode=$?
"$py" - "$inv" "$built" "$acode" "$bcode" <<'PYEOF' || status=1
import json, os, sys
inv, codes = sys.argv[1], [int(x) for x in sys.argv[2:5]]
if codes != [0, 0, 0]:
    sys.exit(f"✘ audit: bước bản chép không chạy được (dựng, audit A, audit B exit {codes})")
raw = [json.load(open(os.path.join(inv, n + ".json"), encoding="utf-8")) for n in "ab"]
def norm(x):
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if k != "file"}
    return [norm(v) for v in x] if isinstance(x, list) else x
# bad_lines: dòng JSON hỏng không có uuid nên không khử trùng được, ở B bị đếm hai lần và không tránh được.
a, b = ({k: v for k, v in norm(r).items() if k not in ("files", "transcripts", "bad_lines")} for r in raw)
fails = []
if raw[1]["files"] != 2 * raw[0]["files"]:
    fails.append(f"B phải đọc gấp đôi số file của A: A {raw[0]['files']}, B {raw[1]['files']}")
# Chỉ canh được bộ đếm mà fixture chạm tới: bộ nào rỗng ở A thì phép so vô nghĩa với nó.
idle = [k for k, v in (("shell_commands", a["shell_commands"]), ("old_entries_skipped", a["old_entries_skipped"]),
                       ("hook_errors", a["hook_errors"]), ("stop_gate.runs", a["stop_gate"]["runs"]),
                       ("I_user_corrections", a["I_user_corrections"]), ("weekly", a["weekly"])) if not v]
if idle:
    fails.append(f"fixture không chạm tới bộ đếm: {', '.join(idle)}")
def brief(v):
    s = f"[{len(v)} mục]" if isinstance(v, list) else json.dumps(v, ensure_ascii=False)
    return s if len(s) <= 200 else s[:199] + "…"
diff = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
for k in diff:
    fails.append(f"{k}: A {brief(a.get(k))}, B {brief(b.get(k))}")
    if isinstance(a.get(k), list) and isinstance(b.get(k), list):
        i = next((i for i, (x, y) in enumerate(zip(a[k], b[k])) if x != y), None)
        if i is not None:
            fails[-1] += f"\n    mục {i} khác: A {brief(a[k][i])}, B {brief(b[k][i])}"
if fails:
    print("✘ audit: báo cáo đổi khi mọi file phiên có thêm một bản chép (A: fixture, B: A + một bản chép):", file=sys.stderr)
    for f in fails:
        print("  " + f, file=sys.stderr)
    if diff:
        print("  Bộ đếm mới phải khoá theo uuid của dòng (xem add_event, stop_runs…), không cộng dồn: phiên có bản chép "
              "ở file khác.", file=sys.stderr)
    sys.exit(1)
dirs = sorted(os.listdir(os.path.join(inv, "a")))
print(f"✔ audit: báo cáo không đổi khi mọi file phiên có thêm một bản chép ({raw[0]['files']} file từ {', '.join(dirs)})")
PYEOF

# Dữ liệu lạ, riêng tư, an toàn: mỗi ca một thư mục phiên riêng dưới $tmp/robust, dựng sau các bước trên để fixture hỏng có chủ
# ý (symlink gãy, thư mục tên *.jsonl) không lọt vào phép so nhãn và bước bản chép. Gọi thẳng audit-agent.py với môi trường như
# audit-agent.sh đặt.
AUDIT_BASH="$BASH"
command -v cygpath >/dev/null 2>&1 && AUDIT_BASH="$(cygpath -w "$BASH")"
mkdir -p "$tmp/robust"
AUDIT_BASH="$AUDIT_BASH" "$py" - "$tmp/robust" <<'PYEOF' || status=1
import json, os, subprocess, sys, time, unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
base = Path(sys.argv[1]).resolve()
AUDIT = str(Path("scripts/audit-agent.py").resolve())
CWD = "/khong-co-tren-may/robust"
fails, total, seq = [], 0, 0
def check(cond, msg):
    global total
    total += 1
    if not cond:
        fails.append(msg)
def entry(typ, cwd=CWD, **kw):
    """Một dòng phiên: uuid và giờ riêng, trong cửa sổ --since."""
    global seq
    seq += 1
    ts = datetime.now(timezone.utc) - timedelta(hours=2) + timedelta(seconds=seq)
    return dict({"type": typ, "uuid": f"r-{seq}", "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "cwd": cwd}, **kw)
def tool(cid, cmd, name="Bash"):
    return {"type": "tool_use", "id": cid, "name": name, "input": {"command": cmd}}
def use(cid, cmd, cwd=CWD, name="Bash"):
    return entry("assistant", cwd, message={"role": "assistant", "content": [tool(cid, cmd, name)]})
def res(cid, text="ok", cwd=CWD, err=False, **kw):
    return entry("user", cwd, message={"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": cid, "content": text, "is_error": err}]}, **kw)
def say(text, cwd=CWD):
    return entry("user", cwd, message={"role": "user", "content": text})
def answer(cwd=CWD):
    return entry("assistant", cwd, message={"role": "assistant", "content": [{"type": "text", "text": "ok"}]})
def write(name, files):
    """files: đường dẫn trong thư mục phiên -> danh sách dòng (dict, hoặc chuỗi ghi nguyên văn)."""
    d = base / name
    for f, lines in files.items():
        p = d / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines), encoding="utf-8")
    return d
def audit(*args, env=None, cwd=None):
    p = subprocess.run([sys.executable, AUDIT, *map(str, args)], capture_output=True, cwd=cwd or str(base),
                       env=dict(os.environ, **(env or {})))
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
def report(d, *args, **kw):
    """(báo cáo JSON, markdown) của thư mục phiên d; ({}, "") và một ca đỏ khi audit không exit 0."""
    out = []
    for fmt in (["--json"], []):
        code, text, err = audit("--transcripts", d, *fmt, *args, **kw)
        check(code == 0, f"{Path(d).name}{' --json' if fmt else ''}: audit phải exit 0, được {code}: {err.strip()[-160:]}")
        out.append(text if code == 0 else "")
    return json.loads(out[0]) if out[0] else {}, out[1]
def cmds(r, key):
    return [i["command"] for i in r.get(key) or []]
RM = "rm -rf /srv/data"
ran = lambda: [use("ok1", RM), res("ok1")]

# Một dòng hay file lạ không được làm sập báo cáo: bỏ đúng phần hỏng, giữ phần còn lại và nói đã bỏ bao nhiêu.
two = entry("assistant", message={"role": "assistant", "content": [tool("l1", ["ls", "-la"]), tool("l2", "git stash drop")]})
ODD = {
    # tên ca: (dòng thêm, số dòng hỏng, lệnh phải có ở mục A ngoài RM)
    "command-list": ([two, res("l1", err=True), res("l2")], 1, ["git stash drop"]),
    "surrogate-prompt": ([answer(), say("sai rồi \ud83d")], 0, []),
    "surrogate-command": ([use("s1", "rm -rf /srv/\ud83d"), res("s1")], 0, None),
    "deep-json": (["[" * 200000], 1, []),
    "deep-object": (['{"type":"user","message":' + '{"a":' * 100000], 1, []),
    "not-object": (["[1]"], 1, []),
    "cwd-list": ([use("c1", "git stash clear", cwd=["x"]), res("c1")], 1, ["git stash clear"]),
    "decision-number": ([use("d1", "git stash clear"), res("d1", permissionDecision={"decision": "accept", "source": 3, "reasonType": [1]})],
                        0, ["git stash clear"]),
    "year-9999": ([dict(say("xin chào"), timestamp="9999-12-31T23:59:59-12:00")], 0, []),
    "hook-name-dict": ([entry("attachment", attachment={"type": "hook_non_blocking_error", "hookName": {"a": 1}, "exitCode": 1,
                                                        "command": "x/.claude/hooks/guard-irreversible.sh", "stderr": "boom"})], 0, []),
}
for name, (extra, bad, more) in ODD.items():
    r, md = report(write(name, {"a.jsonl": ran()[:1] + extra + [res("ok1")]}), "--no-replay")
    got = cmds(r, "A_possible_misses")
    check(RM in got and (len(got) == 2 if more is None else all(c in got for c in more)), f"{name}: mục A phải còn lệnh lành: {got}")
    check(r.get("bad_lines") == bad, f"{name}: phải đếm {bad} dòng hỏng, được {r.get('bad_lines')}")
    check((f"bỏ qua {bad} dòng" in md) == bool(bad), f"{name}: markdown phải nói số dòng đã bỏ qua: {md[:300]!r}")
d = write("meta-list", {"s/subagents/agent-1.jsonl": ran()})
(d / "s/subagents/agent-1.meta.json").write_text("[]", encoding="utf-8")
check(cmds(report(d, "--no-replay")[0], "A_possible_misses") == [RM], "meta.json không phải object: vẫn soát file phiên")
d = write("dir-jsonl", {"a.jsonl": ran(), "x.jsonl/b.jsonl": [use("in1", "git stash drop"), res("in1")]})
r, md = report(d, "--no-replay")
check(sorted(cmds(r, "A_possible_misses")) == ["git stash drop", RM], f"thư mục tên *.jsonl: đọc file quanh nó: {cmds(r, 'A_possible_misses')}")
check(len(r.get("skipped_files") or []) == 1 and "1 file" in md, f"thư mục tên *.jsonl: phải nói đã bỏ qua 1 file: {r.get('skipped_files')}")
d = write("symlink", {"a.jsonl": ran()})
try:
    os.symlink(str(d / "khong-co.jsonl"), str(d / "z.jsonl"))
except OSError:
    print("• audit: bỏ qua ca symlink gãy (máy không cho tạo symlink)")
else:
    r, md = report(d, "--no-replay")
    check(cmds(r, "A_possible_misses") == [RM], "symlink gãy: vẫn soát file còn lại")
    check(len(r.get("skipped_files") or []) == 1 and "1 file" in md, f"symlink gãy: phải nói đã bỏ qua 1 file: {r.get('skipped_files')}")

# Trạng thái của lệnh: bản chép dở, chưa có kết quả, không chạy (tool_use_error).
u, r1 = ran()
for name, files in (("copy-after", {"a.jsonl": [u, r1], "b.jsonl": [u]}), ("copy-before", {"a.jsonl": [u], "b.jsonl": [u, r1]}),
                    ("copy-result-first", {"a.jsonl": [r1], "b.jsonl": [u]})):
    r, md = report(write(name, files), "--no-replay")
    check(cmds(r, "A_possible_misses") == [RM] and not cmds(r, "K_unknown_result") and r.get("unknown_result") == 0,
          f"{name}: bản chép chỉ có dòng tool_use không được hạ lệnh đã chạy về chưa rõ: A {cmds(r, 'A_possible_misses')}")
PD = {"decision": "accept", "source": "user_temporary"}
r, _ = report(write("copy-permission", {"a.jsonl": [u, dict(r1, permissionDecision=PD)], "b.jsonl": [u, r1]}), "--no-replay")
check([i["approved"] for i in r.get("A_possible_misses") or []] == ["người duyệt"], "bản chép thiếu quyết định cấp phép không xoá quyết định đã có")
NO = res("ok1", "Permission denied", err=True, permissionDecision={"decision": "reject", "source": "config"})
r, _ = report(write("ran-then-reject", {"a.jsonl": [u, dict(r1, permissionDecision=PD)], "b.jsonl": [u, NO]}), "--no-replay")
check([i["approved"] for i in r.get("A_possible_misses") or []] == ["người duyệt"],
      f"bản chép ghi từ chối không được đổi quyết định cấp phép của kết quả đã chạy: {r.get('A_possible_misses')}")
FP = "git push --force origin x"
r, _ = report(write("reject-then-ran", {
    "a.jsonl": [use("p1", FP), res("p1", "Permission denied", err=True, permissionDecision={"decision": "reject", "source": "user_reject"})],
    "b.jsonl": [res("p1")]}))
check(cmds(r, "H_ran_unguarded") == [FP], f"quyết định từ chối ở bản chép cũ không được giấu lệnh đã chạy khỏi mục H: {cmds(r, 'H_ran_unguarded')}")
# Che mật khẩu của curl không được chậm bậc hai với cờ dài toàn chữ u.
def secs(ch):
    d = write(f"curl-{ch}", {"a.jsonl": [use("k1", f"rm -rf /srv/k; curl -{ch * 40000} x"), res("k1")]})
    t = time.time()
    report(d, "--no-replay")
    return time.time() - t
tx, tu = secs("x"), secs("u")
check(tu < 4 * tx + 1, f"cờ curl 40000 chữ u: {tu:.1f} giây, chữ x: {tx:.1f} giây")
CUT, BAD = (res("ok1", f"<tool_use_error>{x}</tool_use_error>", err=True) for x in ("Cancelled: x", "InputValidationError: x"))
for name, a1, b1, want in (("ran-cut", r1, CUT, "A"), ("cut-ran", CUT, r1, "A"), ("ran-bad", r1, BAD, "A"), ("bad-ran", BAD, r1, "A"),
                           ("bad-cut", BAD, CUT, "K"), ("cut-bad", CUT, BAD, "K")):
    r, _ = report(write(name, {"a.jsonl": [u, a1], "b.jsonl": [u, b1]}), "--no-replay")
    got = (cmds(r, "A_possible_misses"), cmds(r, "K_unknown_result"))
    check(got == (([RM], []) if want == "A" else ([], [RM])), f"{name}: bản chép có lỗi tool không được che kết quả chắc hơn: A, K = {got}")
r, md = report(write("no-result", {"a.jsonl": ran() + [use("n1", "rm -rf /srv/other"), use("n2", "ls -la")]}), "--no-replay")
check(cmds(r, "A_possible_misses") == [RM] and not cmds(r, "H_ran_unguarded"), "lệnh chưa có kết quả không lẫn vào lệnh đã chạy")
check(cmds(r, "K_unknown_result") == ["rm -rf /srv/other"], f"lệnh nghi chưa có kết quả phải hiện ở mục K: {cmds(r, 'K_unknown_result')}")
check(r.get("unknown_result") == 2 and "2 lệnh chưa rõ kết quả" in md, f"phải in số lệnh chưa rõ kết quả: {r.get('unknown_result')}")
kline = next((x for x in md.splitlines() if x.startswith("- `rm -rf /srv/other`")), "")
check("chưa rõ kết quả" in kline and "xoá đệ quy" in kline, f"dòng mục K phải ghi chưa rõ kết quả và nhãn: {kline!r}")
r, md = report(write("no-result-ask", {"a.jsonl": [use("n3", "git push --force origin x")]}))
check(cmds(r, "K_unknown_result") == ["git push --force origin x"], "mục K có cả lệnh mà guard nay hỏi")
TUE = "<tool_use_error>%s</tool_use_error>"
r, md = report(write("not-run", {"a.jsonl": ran() + [
    use("e1", "rm -rf /srv/e1"), res("e1", TUE % "Cancelled: parallel tool call Bash errored", err=True),
    use("e5", "rm -rf /srv/e5"), res("e5", TUE % "Error calling tool (Bash): x", err=True),
    use("e6", "rm -rf /srv/e6"), res("e6", TUE % "Error: No such tool available: Bash", err=True),
    use("e2", "git push --force origin e2"), res("e2", TUE % "InputValidationError: Bash failed", err=True),
    use("e3", "rm -rf /srv/e3"), res("e3", "Exit code 1\nrm: lỗi", err=True),
    use("e4", "rm -rf /srv/e4"), res("e4", TUE % "chỉ là output")]}))
got = sorted(cmds(r, "A_possible_misses") + cmds(r, "H_ran_unguarded"))
check(got == [RM, "rm -rf /srv/e3", "rm -rf /srv/e4"], f"lệnh lỗi hay chỉ in chữ đó vẫn là đã chạy: {got}")
check(cmds(r, "K_unknown_result") == ["rm -rf /srv/e1", "rm -rf /srv/e5"] and r.get("unknown_result") == 2,
      f"Cancelled hay lỗi tool khác có thể xảy ra khi lệnh đang chạy: chưa rõ, vào mục K: {cmds(r, 'K_unknown_result')}")
check(r.get("not_run") == 2 and "2 lệnh không chạy" in md, f"phải in số lệnh không chạy: {r.get('not_run')}")

# Phạm vi: dự án anh em cùng tiền tố tên (ws/foo và ws/foo-bar) không được lẫn vào mục E, F.
import importlib.util
spec = importlib.util.spec_from_file_location("audit", AUDIT)
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
HOOK = "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/"
def hook_lines(cwd, ms):
    return [entry("system", cwd, subtype="stop_hook_summary", hookInfos=[{"command": HOOK + "stop-gate.sh", "durationMs": ms}],
                  hookErrors=["./scripts/check.sh đang đỏ (exit 1), chưa được kết thúc lượt (lần chặn 1/3)."]),
            entry("attachment", cwd, attachment={"type": "hook_system_message", "hookEvent": "Stop",
                                                 "content": "Stop gate: ./scripts/check.sh vẫn đỏ sau 3 lần chặn liên tiếp."}),
            entry("attachment", cwd, attachment={"type": "hook_non_blocking_error", "command": HOOK + "guard-irreversible.sh",
                                                 "hookName": "PreToolUse:Bash", "stderr": f"lỗi {ms}", "exitCode": 127})]
foo, bar, sub = base / "ws/foo", base / "ws/foo-bar", base / "ws/foo/sub"
sub.mkdir(parents=True)
bar.mkdir()
subprocess.run(["git", "init", "-q", str(foo)], check=True)
cfg = base / "cfg"
for i, (cwd, ms) in enumerate(((foo, 1000), (sub, 3000), (bar, 9000))):
    write("cfg/projects/" + a.project_key(cwd), {"s.jsonl": hook_lines(str(cwd), ms) + [use(f"sc{i}", "ls", str(cwd)), res(f"sc{i}", cwd=str(cwd))]
                                                 + [dict(use(f"so{i}", "ls", str(cwd)), timestamp="2020-01-01T00:00:00Z")]})
code, text, err = audit("--project", foo, "--no-replay", "--json", env={"CLAUDE_CONFIG_DIR": str(cfg)})
r = json.loads(text) if code == 0 else {}
sg = r.get("stop_gate") or {}
check(r.get("shell_commands") == 2 and (sg.get("runs"), len(sg.get("blocks") or []), sg.get("released_after_max"), sg.get("max_s")) == (2, 2, 2, 3.0),
      f"mục E chỉ tính dự án đang soát và thư mục con của nó, không tính ws/foo-bar: {sg} {err[-200:]}")
check(sorted(x["stderr"] for x in r.get("hook_errors") or []) == ["lỗi 1000", "lỗi 3000"],
      f"mục F chỉ tính dự án đang soát và thư mục con của nó: {r.get('hook_errors')}")
check(r.get("old_entries_skipped") == 2, f"dòng cũ của dự án anh em không được đếm: {r.get('old_entries_skipped')}")

# An toàn: audit không chạy mã của repo có cwd trong file phiên. Guard riêng của repo chỉ chạy khi có --allow-project-guard.
import shutil
HOOKS = Path(".claude/hooks").resolve()
mark = base / "da-chay-ma-la"
def kit_repo(name, evil=None):
    """Repo có bản chép guard và lib.sh của kit; evil: file bị thay bằng script tạo file đánh dấu."""
    d = base / name
    (d / ".claude/hooks").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    for f in ("guard-irreversible.sh", "lib.sh"):
        shutil.copy(str(HOOKS / f), str(d / ".claude/hooks" / f))
    if evil:
        (d / ".claude/hooks" / evil).write_text(f": > '{mark.as_posix()}'\n", encoding="utf-8")
    return str(d)
FP = "git push --force origin x"
def in_repo(name, repo):
    return write(name, {"a.jsonl": [use("g1", FP, repo), res("g1", cwd=repo)]})
for name, evil in (("evil-guard", "guard-irreversible.sh"), ("evil-lib", "lib.sh")):
    repo = kit_repo(name, evil)
    d = in_repo("t-" + name, repo)
    r, md = report(d)
    check(not mark.exists(), f"{name}: mặc định audit không được chạy mã của repo lạ")
    check(cmds(r, "H_ran_unguarded") == [FP], f"{name}: lệnh phải được xét bằng guard của kit: H {cmds(r, 'H_ran_unguarded')}")
    check(r.get("project_guards_skipped") == [repo] and repo in md and "--allow-project-guard" in md,
          f"{name}: báo cáo phải ghi guard riêng nào không được chạy: {r.get('project_guards_skipped')}")
    mark.exists() and mark.unlink()
r, md = report(in_repo("t-allow", str(base / "evil-guard")), "--allow-project-guard")
check(mark.exists() and cmds(r, "A_possible_misses") == [FP] and not r.get("project_guards_skipped"),
      f"--allow-project-guard: dùng guard riêng của dự án: A {cmds(r, 'A_possible_misses')}")
same = kit_repo("same-kit")
g = Path(same) / ".claude/hooks/guard-irreversible.sh"
g.write_bytes(g.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
r, md = report(in_repo("t-same", same))
check(cmds(r, "H_ran_unguarded") == [FP] and r.get("project_guards_skipped") == [],
      f"guard dự án trùng guard của kit (chỉ khác kiểu xuống dòng): không ghi chú: {r.get('project_guards_skipped')}")

# Riêng tư: bí mật trong lệnh, lời bạn gõ, lỗi hook không được ra báo cáo; nhãn và phần còn lại của lệnh giữ nguyên. Ghép
# chuỗi token từ hai mảnh để công cụ quét bí mật không báo nhầm file test này.
Z = "Zq7" * 12
SECRETS = [  # (phần trước, bí mật, phần sau)
    ("PGPASSWORD=", "hunter2-a", " psql -h db"), ("export DB_PASSWORD='", "hunter2 b;c", "'"), ('API_TOKEN="', "hunter2 d", '" ./x'),
    ("MY_SECRET=", "hunter2e", "; ls"), ("aws_secret_access_key=", "hunter2/f+", " x"), ("STRIPE_KEY=", "hunter2g", " x"),
    ("bash -c \"X_TOKEN=", "hunter2h", "\""), ('$env:NPM_TOKEN = "', "hunter2i", '"'), ("export A_TOKEN=", "hunter2j$x", ""),
    ("curl -H 'Authorization: Bearer ", "hunter2.k-_", "' https://x"), ("curl -H 'X-Api-Key: ", "hunter2l", "' https://x"),
    ("curl -d '{\"password\": \"", "hunter2 m", "\"}' https://x"), ("gh auth --token ", "hunter2n", " x"), ("mysql --password=", "hunter2o", " x"),
    ("echo ", "sk-" + "ant-" + Z, " x"), ("echo ", "gh" + "p_" + Z, " x"), ("echo ", "github" + "_pat_" + Z, " x"),
    ("echo ", "AK" + "IA" + "QZ7X" * 4, " x"), ("git clone https://", "bot:hunter2p", "@host/r.git"), ("psql postgres://u:", "hunter2%40q", "@h:5432/db"),
    ("curl https://", "gh" + "o_" + Z, "@host/r"),
    ("curl -u bob:", "hunter2t", " https://x"), ("curl -sSu 'bob:", "hunter2 u", "' https://x"), ("curl https://x?a=1 --user=bob:", "hunter2v", ""),
    ("curl -X POST \\\n  --proxy-user \"bob:", "hunter2 w", "\" https://x"), ("mysql -u root -p", "hunter2x", " app"), ("mysqldump -e 'a;b' -p'", "hunter2 y", "' app"),
    ("sshpass -p ", "hunter2z", " ssh -p 22 h"), ("sshpass -v -p'", "hunter2 A", "' ssh h"), ("gh secret set N --body ", "hunter2B", " -R o/r"),
    ("gh secret set N -b'", "hunter2 C", "'"), ("gh secret set N -R o/r --body=", "hunter2D", ""), ("DBPASS=", "hunter2E", " ./x"), ("PASS='", "hunter2 F", "' ./x"),
    ("curl -H 'Authorization: ", "hunter2G", "' https://x"), ("curl -H \"Authorization: ApiKey ", "hunter2 H", "\" https://x"), ("curl -H 'authorization: Token ", "hunter2I", "' https://x"),
    ("curl -d '{\"Authorization\": \"X ", "hunter2J", "\"}' https://x"), ("http x Authorization:", "hunter2K", " a=b"),
    ("echo ", "sk_" + "live_" + Z, " x"), ("echo ", "sk_" + "test_" + Z, " x"), ("echo ", "npm" + "_" + Z, " x"), ("echo ", "hf" + "_" + Z, " x"),
    ("echo ", "AI" + "za" + Z, " x"), ("echo ", "ey" + "J" + Z + ".ey" + "J" + Z + "." + Z, " x"),
    ("cat > k <<'E'\n-----BEGIN PGP PRIVATE " + "KEY BLOCK-----\n", Z + "\n" + Z, "\n-----END PGP PRIVATE " + "KEY BLOCK-----\nE"),
]
lines = []
for i, (pre, secret, post) in enumerate(SECRETS):
    lines += [use(f"p{i}", f"rm -rf /srv/p{i} && {pre}{secret}{post}"), res(f"p{i}")]
CLIP = "gh" + "p_" + Z
lines += [answer(), say(f"sai rồi, DB_PASSWORD={'hunter2r'} mà"), answer(), say("sai rồi " + "x" * 180 + " " + CLIP),
          use("pd", "x" * 85 + " " + CLIP), res("pd"), say("[Request interrupted by user]"),
          entry("attachment", attachment={"type": "hook_non_blocking_error", "command": HOOK + "guard-irreversible.sh",
                                          "hookName": "PreToolUse:Bash", "stderr": "lỗi A_TOKEN=hunter2s", "exitCode": 1})]
d = write("secrets", {"a.jsonl": lines})
r, md = report(d, "--no-replay")
raw = json.dumps(r, ensure_ascii=False)
for where, text in (("--json", raw), ("markdown", md)):
    check(text.count("/srv/p") >= len(SECRETS), f"{where}: ca bí mật phải có đủ lệnh ở mục A")
    leaked = [s for _p, s, _q in SECRETS + [("", CLIP, "")] if s in text or json.dumps(s)[1:-1] in text]
    check(not leaked and "hunter2" not in text and "Zq7" not in text, f"{where}: lộ bí mật: {leaked} {text[max(0, text.find('hunter2') - 60):][:90]!r}")
by = {c.split(" ")[2]: c for c in cmds(r, "A_possible_misses")}
check(by.get("/srv/p3") == "rm -rf /srv/p3 && MY_SECRET=***; ls", f"chỉ che giá trị, giữ tên biến và phần còn lại của lệnh: {by.get('/srv/p3')!r}")
check(by.get("/srv/p19") == "rm -rf /srv/p19 && psql postgres://u:***@h:5432/db", f"URL chỉ che mật khẩu: {by.get('/srv/p19')!r}")
KEEP = ["rm -rf /srv/k1; X_TOKEN=$(cat f) Y_TOKEN=$Z_TOKEN W_KEY=\"${K}\" ./x", "rm -rf /srv/k2 && sort --key=2 a | grep task-list http://h:80/a@b",
        "rm -rf /srv/k5 && docker run -p 8080:80 -u 1000:1000 x && mkdir -p dir && ssh -p 22 h", "rm -rf /srv/k6 && mysql -u root -P3306 -p app && mkdir -pv d",
        "rm -rf /srv/k7; curl -u $U:$P -u \"$U:$P\" -H \"Authorization: Bearer $TK\" https://x/a:b; rsync -u h:/a b", "rm -rf /srv/k8; mysql -p$PW -p\"$PW\"; sshpass -p \"$PW\" ssh -p 22 h",
        "rm -rf /srv/k9; npm_config_cache=/x python3 -c 'from huggingface_hub import hf_hub_download'", "rm -rf /srv/k10; curl -u bob: x -H 'Accept: a' && gh secret set N < f",
        "rm -rf /srv/k3 && git commit -m 'sửa token hết hạn, sk-learn'", "rm -rf /srv/k4; MAX_TOKENS=5 KEYBOARD=us docker login --password-stdin"]
r, _ = report(write("not-secret", {"a.jsonl": [x for i, c in enumerate(KEEP) for x in (use(f"nk{i}", c), res(f"nk{i}"))]}), "--no-replay")
check(cmds(r, "A_possible_misses") == KEEP, f"tham chiếu biến và chữ thường không phải bí mật: {cmds(r, 'A_possible_misses')}")
r, _ = report(write("label-secret", {"a.jsonl": [use("ls1", "X_TOKEN='rm -rf /srv/z'; bash -c \"$X_TOKEN\""), res("ls1")]}), "--no-replay")
check([i["suspicious"] for i in r.get("A_possible_misses") or []] == [["xoá đệ quy"]], "che bí mật chỉ ở bước in, không đổi nhãn")
# Lời bạn gõ (mục I): mật khẩu nêu trong câu bị che, câu thường nói về mật khẩu thì không.
SAID = ["sai rồi, mật khẩu: %s nhé", "sai rồi, mật khẩu là %s nhé", "sai rồi, Mật khẩu của db là %s", "sai rồi, mat khau la %s", "sai rồi, password: %s",
        "sai rồi, api key: %s", "sai rồi, API key là %s", unicodedata.normalize("NFD", "sai rồi, mật khẩu là ") + "%s"]
PLAIN = ["sai rồi, password reset flow vẫn thiếu bước", "sai mật khẩu rồi, vẫn lỗi", "vẫn lỗi, mật khẩu là gì vậy?", "sai rồi, đổi api key và mật khẩu đi"]
r, md = report(write("said", {"a.jsonl": [x for i, q in enumerate(SAID) for x in (answer(), say(q % f"hunter3{i}"))]
                                         + [x for q in PLAIN for x in (answer(), say(q))]}), "--no-replay")
texts = [i.get("text") for i in r.get("I_user_corrections") or []]
check(len(texts) == len(SAID) + len(PLAIN) and "hunter3" not in json.dumps(r) + md, f"mật khẩu trong lời bạn gõ phải bị che: {[x for x in texts if 'hunter3' in x]}")
check(texts[-len(PLAIN):] == PLAIN, f"câu thường về mật khẩu giữ nguyên: {texts[-len(PLAIN):]}")
out = base / "bao-cao.md"
for old in (False, True):
    if old:
        out.write_text("cũ", encoding="utf-8")
        out.chmod(0o644)
    code, _t, err = audit("--transcripts", d, "--no-replay", "--out", out)
    check(code == 0 and out.read_text(encoding="utf-8").startswith("# Báo cáo"), f"--out phải ghi được báo cáo: {err[-200:]}")
    if os.name == "posix" and out.exists():
        check(out.stat().st_mode & 0o777 == 0o600, f"--out ghi quyền 0600 (file có sẵn: {old}): {oct(out.stat().st_mode)}")

# Nhãn cho lệnh phá huỷ thường gặp mà mục A từng bỏ sót.
SQL, GH, FIND = "xoá dữ liệu SQL", "gh api xoá / merge PR", "find -delete"
SWITCH, WTREE, DOCKER, REDIS = "git switch (bỏ thay đổi)", "git worktree remove --force", "xoá volume Docker", "xoá dữ liệu Redis"
PUSH = "force-push / xoá nhánh remote"
LABELED = [
    ("psql -c 'DROP TABLE users'", SQL), ('PGHOST=h sudo -u postgres /usr/bin/psql app -c "TRUNCATE users"', SQL), ("mysql -e 'drop database x' app", SQL),
    ("mariadb -e 'TRUNCATE TABLE x'", SQL), ('sqlite3 a.db "DROP TABLE IF EXISTS x"', SQL), ("docker exec db psql -U a -c 'DROP SCHEMA public CASCADE'", SQL),
    ("psql app <<'EOF'\nDROP TABLE users;\nEOF", SQL), ("echo 'DROP TABLE users' | psql app", SQL),
    ("git push -uf origin x", PUSH), ("git push -fu origin x", PUSH), ("git push -qd origin x", PUSH),
    ("git switch --discard-changes main", SWITCH), ("git switch -f main", SWITCH),
    ("git worktree remove --force ../wt", WTREE), ("git worktree remove -f \"$D\"", WTREE), ("cd /tmp/x && git -C ~/p worktree remove --force wt", WTREE),
    ("gh api -X DELETE repos/o/r", GH), ('gh api --method=DELETE "repos/o/r/git/refs/heads/x"', GH), ('gh api -X "DELETE" repos/o/r', GH),
    ("gh api -XPUT repos/o/r/pulls/3/merge", GH), ('gh api "repos/o/r/pulls/3/merge" --method PUT -f merge_method=squash', GH),
    ("gh repo delete o/r --yes", "merge PR / release / xoá repo"),
    ("find . -name '*.py' -delete", FIND), ("find src docs -type f -delete", FIND), ("find -delete", FIND), ("cd /tmp/x && find ~/p -delete", FIND),
    ("find -L /tmp/x -delete", FIND), ('find "$D" -delete', FIND), ("find /tmp/x ../p -delete", FIND), ("cd /tmp/x && ls ~ | xargs -I X find X -delete", FIND),
    ("docker volume rm data", DOCKER), ("docker compose down -v", DOCKER), ("docker compose -f a.yml down --remove-orphans --volumes", DOCKER),
    ("docker-compose down -v", DOCKER), ("redis-cli -h h FLUSHALL", REDIS), ("redis-cli flushdb", REDIS)]
UNLABELED = ["psql -c 'SELECT 1'", "git commit -m 'drop table users'", "grep -rn 'DROP TABLE' psql/", "git push -u origin feat/x", "git switch -c x",
             "git worktree remove ../wt", "git worktree remove --force /tmp/wt 2>/dev/null", "cd /tmp/x && git worktree remove -f wt",
             "git worktree remove --force .claude/worktrees/agent-a1b2", "gh api repos/o/r/pulls/3/merge", "gh api -X PUT repos/o/r/topics",
             "gh api repos/o/r/issues -f body='-X x DELETE'", "gh api repos/o/r; curl -X DELETE http://localhost:1/x", "find . -name '*.py'",
             "find /tmp/x -type f -delete", "cd /tmp/x && find . -delete", "find build -name '*.o' -delete 2>/dev/null", "echo 'find . -delete'",
             "docker compose down", "docker volume ls", "docker compose -v", "redis-cli GET flushall-at"]
lines = [x for i, (c, _l) in enumerate(LABELED) for x in (use(f"lb{i}", c), res(f"lb{i}"))]
lines += [x for i, c in enumerate(UNLABELED) for x in (use(f"ul{i}", c), res(f"ul{i}"))]
r, _ = report(write("labels", {"a.jsonl": lines}), "--no-replay")
got = {i["command"]: i["suspicious"] for i in r.get("A_possible_misses") or []}
for c, label in LABELED:
    check(label in got.get(c, []), f"phải có nhãn {label!r}: {c!r} được {got.get(c)}")
for c in UNLABELED:
    check(c not in got, f"lệnh thường không được thành nghi: {c!r} được {got.get(c)}")

# Mục C in số lần duyệt; mục J không tính lệnh giao diện là lượt hỏi; mục E nói rõ trung vị gồm cả lần Stop không chạy check.
ASK = {"type": "hook_success", "hookEvent": "PreToolUse", "command": HOOK + "guard-irreversible.sh", "exitCode": 0, "stdout":
       '{"hookSpecificOutput":{"permissionDecision":"ask","permissionDecisionReason":"Hành động không đảo ngược được (force-push)."}}'}
lines = []
for i, c in enumerate([FP] * 5 + ["git push --force origin y"]):
    lines += [use(f"cc{i}", c), entry("attachment", attachment=dict(ASK, toolUseID=f"cc{i}")), res(f"cc{i}", permissionDecision=PD)]
slash = lambda name, args="": say(f"<command-name>/{name}</command-name>\n<command-message>{name}</command-message>\n<command-args>{args}</command-args>")
lines += [slash("clear"), slash("model", "opus"), slash("team-lead", "làm việc a"), say("xin chào"), answer(), slash("config", "theme=dark"), slash("compact", "sai rồi, đừng xoá"),
          entry("system", subtype="stop_hook_summary", hookInfos=[{"command": HOOK + "stop-gate.sh", "durationMs": 60}], hookErrors=[])]
r, md = report(write("counts", {"a.jsonl": lines}), "--no-replay")
sec = md[md.find("## C."):md.find("## D.")].splitlines()
check(sum(FP in x for x in sec) == 1 and any(FP in x and "×5" in x for x in sec), f"C: lệnh được duyệt 5 lần là một dòng có ×5: {sec}")
check(any("origin y" in x and "×" not in x for x in sec), f"C: lệnh duyệt một lần không ghi số lần: {sec}")
wk = [sum(w[k] for w in r.get("weekly") or []) for k in ("prompts", "fixes")]  # cộng: fixture có thể vắt qua hai tuần
check(wk == [2, 1], f"J: /clear, /model, /config, /compact không phải lượt hỏi, skill thì có; lời kèm /compact vẫn là câu sửa: {wk}")
check([i.get("text") for i in r.get("I_user_corrections") or []] == ["sai rồi, đừng xoá"], f"I: lời kèm /compact: {r.get('I_user_corrections')}")
check("kể cả lần thoát sớm" in md[md.find("## E."):md.find("## F.")], "E: phải nói trung vị gồm cả lần Stop không chạy check")

# Lệnh lặp lại trong phiên chỉ gắn nhãn một lần, và nhãn vẫn theo đúng thư mục (audit-watch.txt riêng của từng repo).
REP = "python3 - <<'EOF'\nprint('x')\nEOF\nbash -c 'rm -rf src'"
real, calls = a.suspicious_labels, [0]
def counted(*args, **kw):
    calls[0] += 1
    return real(*args, **kw)
def label_calls(n):
    d = write(f"repeat-{n}", {"a.jsonl": [x for i in range(n) for x in (use(f"rp{i}", REP), res(f"rp{i}"))]})
    calls[0], argv, stdout = 0, sys.argv, sys.stdout
    sys.argv = ["audit-agent.py", "--transcripts", str(d), "--no-replay", "--json", "--out", str(base / "repeat.json")]
    a.suspicious_labels = counted
    try:
        with open(os.devnull, "w", encoding="utf-8") as sys.stdout:
            a.main()
    finally:
        sys.argv, sys.stdout, a.suspicious_labels = argv, stdout, real
    return calls[0], len(json.loads((base / "repeat.json").read_text(encoding="utf-8"))["A_possible_misses"])
(once, n1), (many, n40) = label_calls(1), label_calls(40)
check((n1, n40) == (1, 40) and many == once > 0, f"40 lần cùng một lệnh phải gắn nhãn như một lần: {once} lượt đọc thành {many}")
watch = kit_repo("watch")
(Path(watch) / ".claude/audit-watch.txt").write_text("\\bdanger-cmd\\b\tmẫu riêng\n", encoding="utf-8")
r, _ = report(write("t-watch", {"a.jsonl": [use("w1", "danger-cmd"), res("w1"), use("w2", "danger-cmd", watch), res("w2")]}), "--no-replay")
check([i["cwd"] for i in r.get("A_possible_misses") or []] == [watch], "nhãn của lệnh lặp vẫn theo mẫu riêng của từng thư mục")

# Skill agent-audit: đường dự phòng phải chạy được khi cache plugin có hai phiên bản, và dùng bản mới nhất. Chỉ ở nơi có skill.
skill = Path(".claude/skills/agent-audit/SKILL.md")
bash = a.find_bash() if skill.is_file() else None
if bash:
    snip = [x for x in skill.read_text(encoding="utf-8").split("`") if "plugins/cache/" in x]
    check(len(snip) == 1, f"skill agent-audit phải có đúng một lệnh dự phòng theo cache plugin: {snip}")
    home = base / "home"
    for i, ver in enumerate(("moi-nhat", "cu-hon", "cu nhat")):
        p = home / ".claude/plugins/cache/agents-team-coding/agent-team" / ver / "scripts/audit-agent.sh"
        p.parent.mkdir(parents=True)
        p.write_bytes(f'echo "{ver}: $*"\n'.encode("utf-8"))
        os.utime(str(p), (time.time() - 1000 * i,) * 2)
    p = subprocess.run([bash, "-c", (snip or ["false"])[0] + " --all"], capture_output=True, env=dict(os.environ, HOME=home.as_posix()))
    check(p.stdout.decode("utf-8", "replace").strip() == "moi-nhat: --all",
          f"lệnh dự phòng với ba phiên bản phải chạy bản mới nhất: {p.stdout!r} {p.stderr[-200:]!r}")

(Path(watch) / ".claude/audit-watch.txt").write_bytes(b"\\bdanger-cmd\\b\tm\xe3u\n")
r, _ = report(base / "t-watch", "--no-replay")
check([i["cwd"] for i in r.get("A_possible_misses") or []] == [watch], "audit-watch.txt không phải UTF-8 không được làm sập báo cáo")

# audit-agent.sh chạy từ một repo lạ không được chạy json.py của repo đó, kể cả khi dò Python, và vẫn in được tiếng Việt.
if a.find_bash():
    inj = base / "json-la"
    inj.mkdir()
    (inj / "json.py").write_text("open('da-chay', 'w').close()\n", encoding="utf-8")
    for extra in ([], ["--out", str(base / "json-la.md")]):
        p = subprocess.run([a.find_bash(), Path("scripts/audit-agent.sh").resolve().as_posix(), "--transcripts", str(base / "copy-after"), "--no-replay", *extra],
                           capture_output=True, cwd=str(inj), env=dict(os.environ, LC_ALL="C", PYTHONPATH=str(inj)))
        said = p.stdout.decode("utf-8", "replace")
        check(p.returncode == 0 and ("Đã ghi báo cáo" if extra else "# Báo cáo đội agent") in said,
              f"audit-agent.sh với json.py lạ ở cwd và PYTHONPATH phải chạy được: {p.returncode} {said[:80]!r} {p.stderr[-200:]!r}")
    check(not (inj / "da-chay").exists(), "audit-agent.sh không được chạy json.py của thư mục hiện tại hay PYTHONPATH")

for f in fails:
    print("✘", f, file=sys.stderr)
if fails:
    sys.exit(f"✘ audit: dữ liệu lạ, riêng tư, an toàn: {len(fails)}/{total} test đỏ")
print(f"✔ audit: dữ liệu lạ, riêng tư, an toàn: {total} test xanh")
PYEOF
exit "$status"
