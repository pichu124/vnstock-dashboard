#!/usr/bin/env bash
# Test hành vi của các hook trong .claude/hooks bằng input JSON giống như Claude Code gửi.
# Guard được test với từng cách đọc JSON: auto (jq), python, sed (KIT_JSON_TOOL).
# Chỉ trên CI (tách job Windows): KIT_HOOKS_PART=1/2 hay 2/2 chạy một nửa số ca của my_half (expect_guard, lệnh dài), xen kẽ theo thứ tự gọi. Hai nửa
# cộng lại đủ mọi ca; các ca khác và sàn số ca "phải hỏi" có ở cả hai nửa.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
hooks_part="${KIT_HOOKS_PART:-}"
unset KIT_HOOKS_PART
case "$hooks_part" in
  "") ;;
  1/2 | 2/2)
    if [ -z "${CI:-}" ]; then
      printf '✘ hooks: KIT_HOOKS_PART chỉ dùng trên CI; ở máy thường test chạy đủ\n' >&2
      exit 2
    fi
    ;;
  *)
    printf '✘ hooks: KIT_HOOKS_PART phải là 1/2 hoặc 2/2, không phải %s\n' "$hooks_part" >&2
    exit 2
    ;;
esac
root="$PWD"
hooks="$root/.claude/hooks"
# shellcheck source=SCRIPTDIR/../.claude/hooks/lib.sh
. "$hooks/lib.sh"
py="$(hook_python)"

fails=0
pass=0
ok() { pass=$((pass + 1)); }
bad() {
  printf '✘ %s\n' "$*" >&2
  fails=$((fails + 1))
}
assert() {
  local msg="$1"
  shift
  if "$@"; then ok; else bad "$msg"; fi
}
# in_range <số> <thấp> <cao>: cho assert một điều kiện duy nhất. `assert "…" [ a ] && [ b ]` chỉ đưa `[ a ]` cho assert,
# `[ b ]` chạy ngoài nên sai cũng không báo (cận trên của các ca đếm việc từng không được kiểm).
in_range() {
  [ "$1" -ge "$2" ] && [ "$1" -le "$3" ]
}

# bash_input <lệnh> [cwd]: JSON PreToolUse cho tool $TOOL (mặc định Bash). Không có jq/Python thì tự escape.
bash_input() {
  local c="$1" d="${2:-$root}"
  if [ -n "$py" ]; then
    "$py" -c 'import json, sys; print(json.dumps({"hook_event_name": "PreToolUse", "cwd": sys.argv[2], "tool_name": sys.argv[3], "tool_input": {"command": sys.argv[1], "description": "test"}}))' "$c" "$d" "${TOOL:-Bash}"
  elif command -v jq >/dev/null 2>&1; then
    jq -cn --arg c "$c" --arg d "$d" --arg t "${TOOL:-Bash}" '{hook_event_name: "PreToolUse", cwd: $d, tool_name: $t, tool_input: {command: $c, description: "test"}}'
  else
    c="$(printf '%s' "$c" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')"
    printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"%s","tool_input":{"command":"%s","description":"test"}}' "$d" "${TOOL:-Bash}" "$c"
  fi
}

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
# cd rồi mới gọi git, không dùng git -C: Git Bash không đổi đường /tmp/... có [ ] sang đường Windows cho
# git.exe, nên git -C "$tmp/a[x]b" báo "cannot change to" và repo không được tạo.
gitc() { (cd "$1" && git -c user.email=t@t -c user.name=t -c commit.gpgsign=false -c core.autocrlf=false "${@:2}"); }
# new_repo <thư mục> <nhánh>
new_repo() {
  mkdir -p "$1"
  gitc "$1" init -q
  gitc "$1" checkout -q -b "$2"
  gitc "$1" commit -q --allow-empty -m init
}
# Mặc định chạy guard trong repo tạm trên nhánh feature, để kết quả không phụ thuộc nhánh của repo kit.
work="$tmp/work"
new_repo "$work" feat/x
on_main="$tmp/main repo"
new_repo "$on_main" main
# Repo ở nhánh chính có \ trong tên (x\m; Windows đọc là x/m).
new_repo "$tmp/x\\m" main
# Repo ở nhánh chính, đường dẫn có hai dấu cách.
sp2="$tmp/sp ace plain/x"
new_repo "$sp2" main
# Repo ở nhánh chính, đường dẫn có chữ git và push.
odd="$tmp/my git/github/pushy-main"
new_repo "$odd" main
# Repo ở nhánh chính có tên kết thúc bằng \ (giả lập C:\vnstock\ của PowerShell trên Linux).
bsm="$tmp/w\\"
new_repo "$bsm" main
# Repo ở nhánh chính có tên là mẫu glob khớp một repo ở nhánh feature (a[x]b khớp axb).
globm="$tmp/a[x]b"
new_repo "$globm" main
new_repo "$tmp/axb" feat/x
# Repo ở nhánh feature có symlink trỏ vào thư mục con của repo ở main: git -C link/.. chdir theo đường vật lý,
# tức chạy trong repo ở main. Windows (Git Bash) thường không tạo được symlink thật thì bỏ các ca này.
symf="$tmp/sym feat"
new_repo "$symf" feat/x
mkdir -p "$on_main/sub"
ln -s "$on_main/sub" "$symf/link" 2>/dev/null && [ -L "$symf/link" ] || symf=""
# Chiều ngược lại: repo ở main có symlink trỏ vào thư mục con của repo ở feature. cd của shell đi theo đường
# logic, nên cd "$symm/link/.." vào repo ở main dù đường vật lý là repo ở feature.
symm="$tmp/sym main"
new_repo "$symm" main
mkdir -p "$work/sub"
ln -s "$work/sub" "$symm/link" 2>/dev/null && [ -L "$symm/link" ] || symm=""

modes="auto sed"
[ -n "$py" ] && modes="auto python sed"
mode=auto
ask_count=0
guard_no=0
guard_skip=0
nl=$'\n'
# bash 3.2 (macOS) tới 4.2 giữ dấu nháy của chuỗi thay trong "${x//a/"b"}" (ra "b" kèm nháy). BASH_COMPAT=42
# bắt bash 4.3+ làm y như vậy, để máy Linux/Windows cũng bắt được lỗi chỉ lộ ra trên macOS.
bash42=""
# shellcheck disable=SC2016  # biểu thức được bash con mở rộng
[ "$(BASH_COMPAT=42 bash -c 'x=a; printf %s "${x/a/"b"}"' 2>/dev/null)" = '"b"' ] && bash42=42
# Đếm việc trong bash của guard (vòng cd, lần gọi hàm đọc đường, cd của vòng đọc nhánh: builtin, không fork nên không đếm
# được bằng wrapper trên PATH) qua xtrace: guard_trace <file input> <locale> chạy guard với bash -x, giữ output trong gt_out
# và vết trong $tmp/gtrace.txt; gt_count <ERE> đếm dòng vết khớp. Số đếm không phụ thuộc tốc độ máy. Git Bash bỏ qua: xtrace
# làm guard chậm vài lần, runner Windows có thể chạm ngân sách thời gian (lý do khác, ca đỏ không vì đếm việc).
win=""
case "$(uname -s)" in MINGW* | MSYS* | CYGWIN*) win=1 ;; esac
guard_trace() {
  gt_out="$(LC_ALL="$2" KIT_JSON_TOOL="$mode" bash -x "$hooks/guard-irreversible.sh" < "$1" 2> "$tmp/gtrace.txt")"
}
gt_count() {
  grep -cE -- "$1" "$tmp/gtrace.txt"
}
# my_half: ca này có thuộc nửa đang chạy không (KIT_HOOKS_PART; không đặt thì mọi ca). 1/2 lấy ca lẻ, 2/2 lấy ca chẵn. Gọi đúng
# một lần cho mỗi ca, ở cả hai nửa: đặt sau một điều kiện phụ thuộc tốc độ máy thì hai nửa lệch nhau và sót ca.
my_half() {
  guard_no=$((guard_no + 1))
  [ -z "$hooks_part" ] || [ $((guard_no % 2)) -eq $((${hooks_part%/2} % 2)) ] || {
    guard_skip=$((guard_skip + 1))
    return 1
  }
}
# RUN=<hàm>: chạy guard qua hàm đó (nofile, nofile50: xem khối "không tạo được file tạm").
expect_guard() {
  local want="$1" cmd="$2" dir="${3:-$work}" inp
  [ "$want" = ask ] && [ "$mode" = auto ] && ask_count=$((ask_count + 1))
  my_half || return 0
  inp="$(bash_input "$cmd" "$dir")"
  check_guard "$want" "$cmd" "$inp" ""
  # Lệnh có dấu nối dòng: guard nối dòng bằng ${x//a/b}, chạy thêm như bash 3.2-4.2.
  case "$mode:$bash42:$cmd" in auto:42:*"\\$nl"* | auto:42:*"\`$nl"*) check_guard "$want" "$cmd" "$inp" 42 ;; esac
}
# check_guard <ask|allow> <lệnh> <input JSON> <BASH_COMPAT cho guard, rỗng là mặc định>
check_guard() {
  local out tag=" [$mode${RUN:+ $RUN}${4:+, BASH_COMPAT=$4}]"
  out="$(printf '%s\n' "$3" | BASH_COMPAT="$4" KIT_JSON_TOOL="$mode" ${RUN:+"$RUN"} "$hooks/guard-irreversible.sh")"
  if [ "$1" = ask ]; then
    case "$out" in *'"permissionDecision":"ask"'*) ok ;; *) bad "guard phải hỏi$tag: $2 → [$out], input: $3" ;; esac
  else
    assert "guard không được chặn$tag: $2 → $out" [ -z "$out" ]
  fi
}

for mode in $modes; do
  while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c"; done <<'EOF'
git push --force origin feat/x
git push origin :feat/x
git push -f
git push --force-with-lease origin feat/x
git push origin +feat/x
git push origin main
git push -u origin HEAD:main
git push origin refs/heads/main
git push origin --delete feat/x
git -C /repo push --force origin feat/x
git -c x=y push -f origin x
git commit -m "wip" && git push --force
git reset --hard HEAD~1
git clean -fd
git clean -d -f
git clean --force -d
git clean -x -d -f
rm -rf /
rm -rf ~
rm -rf .
rm -rf *
rm -r ../
rm -rf "$HOME"
rm -rf $HOME/
cd /tmp && rm -Rf $HOME
bash -c "rm -rf /"
if [ -d x ]; then rm -rf ~; fi
time rm -rf ~
wsl rm -rf ~
psql -c "DROP TABLE users;"
npm publish
terraform apply -auto-approve
terraform -chdir=infra apply -auto-approve
kubectl delete pod web-1
kubectl -n prod delete deployment web
kubectl --context prod apply -f k8s/
helm -n prod upgrade web ./chart
vercel deploy --prod
npm run deploy
gh pr merge 12 --squash
EOF

  while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "$c"; done <<'EOF'
git push -u origin feat/x
git push origin feature/main-thing
git push --dry-run origin feat/x
git -C /repo push origin feat/x
git reset --soft HEAD~1
git clean -n
git rm -r --cached .
rm -rf node_modules
rm -rf ./dist build
git commit -m "fix deploy script and drop table support"
kubectl get pods -n prod
terraform plan
npm test
ls -la
EOF

  # Đang ở nhánh chính: mọi `git push` đều phải hỏi, kể cả có redirect, option hay đường dẫn có dấu cách.
  while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c" "$on_main"; done <<'EOF'
git push
git push -u origin HEAD
git push origin 2>&1
git push -u origin 2>&1 | tail -3
git push origin > /dev/null
git push -o ci.skip origin
git commit -m "Đổi tên" && git push origin
EOF
  expect_guard ask "git -C \"$on_main\" push origin"
  expect_guard ask "cd \"$on_main\" && git push"
  # Từ khoá và tiền tố trước cd mà CDA chưa nhận, option -e/-@ của cd (4.10).
  expect_guard ask "time cd \"$on_main\" && git push"
  expect_guard ask "! cd \"$on_main\" || git push"
  expect_guard ask "while cd \"$on_main\"; do git push; break; done"
  expect_guard ask "until cd \"$on_main\"; do sleep 1; done; git push"
  expect_guard ask "eval cd \"'$on_main'\" && git push"
  expect_guard ask "x=1 cd \"$on_main\" && git push"
  expect_guard ask "A=1 B=2 cd \"$on_main\" && git push"
  expect_guard ask "if true; then :; elif cd \"$on_main\"; then git push; fi"
  expect_guard ask "cd -e \"$on_main\" && git push"
  expect_guard ask "cd -@ \"$on_main\" && git push"
  expect_guard allow "x=1 cd \"$work\" && git push"
  # Phép gán có nháy và dấu cách trước cd; `;&|` trong nháy không ngắt luật force-push (4.10).
  expect_guard ask "x=\"a b\" cd \"$on_main\" && git push"
  expect_guard ask "A='1 2' B=3 cd \"$on_main\" && git push"
  expect_guard ask "git push origin \"x;y\" --force"
  expect_guard ask "git push -o 'ci.skip|x' origin feat --force"
  expect_guard ask "git push origin 'a&b' +feat"
  expect_guard allow "git push origin \"x;y\""
  # Thân lệnh trong nháy (có dấu cách) giữ `;&|` thật: không được nối hai lệnh để luật khớp xuyên qua (reviewer PR #53).
  expect_guard allow "timeout 60 bash -c \"git push -u origin feat && gh pr create --draft --base main\""
  expect_guard allow "bash -c 'git push -u origin feat && gh pr create -d --title x'"
  expect_guard allow "ssh host 'git push origin feat; git branch -d old'"
  expect_guard allow "git commit -m \"docs: git push; never -f\""
  # cd giả trong chuỗi (chỉ khớp nhờ tiền tố mới) không được đổi chỗ đứng của cd thật phía sau (reviewer 4.10).
  expect_guard ask "git commit -m \"doc; x=1 cd work\"; cd \"main repo\" && git push" "$tmp"
  expect_guard ask "echo \"doc: run time cd work\"; cd \"main repo\" && git push" "$tmp"
  expect_guard ask "echo \"x ! cd work\"; cd \"main repo\" && git push" "$tmp"
  # cd thật có tiền tố mới đổi chỗ đứng (bash chạy cd với phép gán tạm, sau time, eval): cd và -C tương đối sau nó tính từ
  # đó. Lượt riêng W đọc lại, các lượt trên giữ dạng N như hai ca ngay trên.
  expect_guard ask "X=1 cd '$tmp' && cd 'main repo' && git push"
  expect_guard ask "X=1 cd '$tmp' && git -C 'main repo' push"
  expect_guard ask "time cd '$tmp' && cd 'main repo' && git push"
  expect_guard ask "eval cd '$tmp' && cd 'main repo' && git push"
  expect_guard allow "X=1 cd '$tmp' && cd work && git push"
  # cd tới thư mục không có thì lỗi, shell ở lại chỗ cũ: cd tương đối sau đó tính từ chỗ cũ (4.3).
  expect_guard ask "cd \"$tmp/nope\"; cd \"main repo\"; git push" "$tmp"
  expect_guard allow "git push"
  expect_guard allow "git push -u origin HEAD 2>&1"

  # PowerShell tool (Windows): cùng tool_input.command, nhưng lệnh xoá và đổi thư mục viết khác.
  while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c"; done <<'EOF'
Remove-Item -Recurse -Force C:\
Remove-Item C:\ -Recurse -Force
Remove-Item -Path "C:\" -Recurse
Remove-Item -Recurse -Force C:\*
Remove-Item -Recurse -Force $env:USERPROFILE
Remove-Item -Recurse -Force .\*
Remove-Item -Recurse -Force ..\
rm -r -fo $HOME
ri -r ~\
rd /s /q C:\
rmdir /s /q .
del /s /q *
cd C:\x; Remove-Item -Recurse -Force *
git push --force origin feat/x 2>&1 | Out-String
Remove-Item -Recurse -Force 'C:\'
Remove-Item -Recurse -Force -LiteralPath 'C:\'
Remove-Item -Recurse -Force '.'
Remove-Item -Recurse -Force '*'
Remove-Item -Recurse -Force ..\*
Remove-Item -Recurse -Force $HOME\*
Remove-Item -Recurse -Force "$HOME\*"
Remove-Item -Recurse -Force $HOME/*
Remove-Item -Recurse -Force $env:USERPROFILE\*
Remove-Item -Recurse -Force $env:SystemDrive\*
Remove-Item -Recurse -Force \
Remove-Item -Recurse -Force /
Remove-Item -Recurse:$true -Force C:\
cmd /c rd /s /q C:\
cmd.exe /c rd /s /q C:\
cmd /c del /s /q *
del /s /q C:\*.*
del /S /Q *.*
Remove-Item -Recurse -Force \*
Remove-Item -Recurse -Force /*
Remove-Item \* -Recurse
ri -r -fo /*
del /s /q \*
Remove-Item -Recurse -Force '\*'
cmd /c del /s /q \*
cmd /d /c rd /s /q C:\
Remove-Item -Recurse -Force ${env:USERPROFILE}\*
rmdir /s /q %USERPROFILE%
rd /s /q %USERPROFILE%\*
EOF
  while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "$c"; done <<'EOF'
Remove-Item -Recurse -Force .\dist
Remove-Item -Recurse node_modules
Remove-Item .\build\out.txt
Remove-Item C:\temp\x.txt
Get-ChildItem -Recurse
Remove-Item -Recurse -Force "$env:TEMP\x"
rd /s /q build
del /s /q *.pyc
cmd /c rd /s /q build
EOF
  expect_guard ask "Set-Location \"$on_main\"; git push"
  expect_guard ask "Set-Location -Path \"$on_main\"; git push origin"
  expect_guard ask "Set-Location -PATH \"$on_main\"; git push"
  expect_guard ask "Push-Location \"$on_main\"; git push"
  # popd quay về thư mục cũ, hoặc đường dẫn không resolve được: xét cả thư mục của phiên.
  expect_guard ask "Push-Location \"$work\"; Pop-Location; git push" "$on_main"
  expect_guard ask "pushd \"$work\"; popd; git push" "$on_main"
  # shellcheck disable=SC2016  # $env:REPO là chữ của lệnh PowerShell
  expect_guard ask 'Set-Location $env:REPO; git push' "$on_main"
  # Phiên đang ở nhánh chính: mọi git push đều hỏi, kể cả cd/-C sang repo khác.
  expect_guard ask "cd \"$work\" && git push" "$on_main"
  # Lệnh xuống dòng bằng \ (bash) hoặc ` (PowerShell): nối dòng trước khi so mẫu.
  expect_guard allow $'rm -rf build \\\n  dist'
  expect_guard allow $'rm -rf /tmp/a \\\n  /tmp/b'
  TOOL=PowerShell expect_guard ask $'Remove-Item -Recurse -Force `\n  C:\\'
  expect_guard ask $'rm -rf \\\n  ~'
  # \ cuối dòng trong PowerShell/cmd là đường dẫn, ` cuối dòng trong bash là đóng `...`:
  # lệnh ở dòng sau vẫn phải được xét như một lệnh mới.
  TOOL=PowerShell expect_guard ask $'Set-Location C:\\\nRemove-Item -Recurse -Force *'
  TOOL=PowerShell expect_guard ask $'Set-Location $env:TEMP\\build\\\nRemove-Item -Recurse -Force .\\*'
  TOOL=PowerShell expect_guard ask $'cd /d C:\\\nrd /s /q .'
  TOOL=PowerShell expect_guard ask $'dir C:\\\ndel /s /q *'
  TOOL=PowerShell expect_guard ask $'cd C:\\\r\nRemove-Item -Recurse -Force *'
  expect_guard ask $'cd `mktemp -d`\nrm -rf *'
  expect_guard ask $'x=`pwd`\nrm -rf ~'
  TOOL=PowerShell expect_guard ask $'Write-Host done `\nRemove-Item -Recurse -Force C:\\'
  TOOL=PowerShell expect_guard ask $'Get-ChildItem C:\\\ndropdb prod'
  TOOL=PowerShell expect_guard ask $'Get-ChildItem C:\\\nnpm run deploy'
  TOOL=PowerShell expect_guard ask $'Remove-Item -Recurse -Force \\\nWrite-Host done'
  TOOL=PowerShell expect_guard ask $'rd /s /q \\\necho done'
  expect_guard ask $'echo hi\nrm -rf /'
  TOOL=PowerShell expect_guard ask "$(printf 'Get-ChildItem C:\\\nSet-Location "%s"\ngit push' "$on_main")"
  # cd đứng SAU git push không được đổi thư mục mà push được xét, kể cả khi lệnh có dấu nối dòng.
  expect_guard ask "$(printf 'git push\ncd "%s" && ls \\\n  -la' "$work")" "$on_main"
  expect_guard ask "$(printf 'git push origin \\\n  HEAD\ncd "%s"' "$work")" "$on_main"
  TOOL=PowerShell expect_guard ask "$(printf 'git push\nSet-Location "%s"\nGet-ChildItem `\n  -Force' "$work")" "$on_main"
  TOOL=Unknown expect_guard ask "$(printf 'git push\ncd "%s" && ls \\\n  -la' "$work")" "$on_main"
  # Dấu nối nằm giữa cd/git -C và đường dẫn: vẫn phải tìm ra thư mục.
  expect_guard ask "$(printf 'cd \\\n  "%s" && git push' "$on_main")"
  expect_guard ask "$(printf 'git -C \\\n  "%s" push' "$on_main")"
  expect_guard ask "$(printf 'pushd \\\n "%s"; git push' "$on_main")"
  TOOL=PowerShell expect_guard ask "$(printf 'git -C `\n "%s" push' "$on_main")"
  TOOL=PowerShell expect_guard ask "$(printf 'Set-Location `\n "%s"\ngit push' "$on_main")"
  # -C của lệnh git KHÁC không đổi thư mục của git push.
  expect_guard ask "git -C \"$work\" fetch && git push" "$on_main"
  expect_guard ask "$(printf 'git -C "%s" status\ngit push' "$work")" "$on_main"
  expect_guard ask "git push && git -C \"$work\" log -1" "$on_main"
  expect_guard ask "git -C \"$work\" push" "$on_main"
  # Nhiều -C tương đối nối nhau: git chdir lần lượt, `-C a -C b` chạy ở a/b (reviewer PR #169). Trước đây mỗi -C chỉ nối
  # vào thư mục cd, nên <cwd>/main repo bị `gone` bỏ và push lên main cho qua.
  expect_guard ask "git -C \"$tmp\" -C \"main repo\" push"
  expect_guard ask "git -C \"${tmp%/*}\" -C \"${tmp##*/}\" -C \"main repo\" push"
  expect_guard ask "git -C \"$tmp\" -C . -C \"main repo\" push"
  expect_guard ask "cd \"$tmp\" && git -C . -C \"main repo\" push"
  # `-C ""` là đứng yên (git bỏ qua): chuỗi không được dừng ở đó (reviewer PR #171).
  expect_guard ask "git -C \"$tmp\" -C \"\" -C \"main repo\" push"
  # Chuỗi tới repo nhánh feature thì cho qua (không hỏi thừa).
  expect_guard allow "git -C \"$tmp\" -C work push"
  # Đường dẫn chứa chữ git/push, nhiều lệnh push, git log --grep=push: không được đánh lừa.
  expect_guard ask "git -C \"$odd\" push"
  expect_guard ask "git -C \"$on_main\" push && git -C \"$work\" push"
  expect_guard ask "git -C \"$on_main\" push; git push"
  expect_guard ask "git -C \"$on_main\" push && git log --grep=push"
  expect_guard ask "git push && cd \"$work\" && git push" "$on_main"
  expect_guard ask "cd \"$odd\" && git push"
  # Đường dẫn không được bị glob thành thư mục khác.
  expect_guard ask "cd \"$globm\" && git push"
  expect_guard ask "git -C \"$globm\" push"
  if [ -n "$symf" ]; then
    expect_guard ask "git -C link/.. push" "$symf"
    expect_guard ask "git --git-dir=link/../.git push" "$symf"
    expect_guard ask "GIT_DIR=link/../.git git push" "$symf"
  fi
  if [ -n "$symm" ]; then
    expect_guard ask "cd \"$symm/link/..\" && git push"
    expect_guard ask "pushd \"$symm/link/..\"; git push"
    # `..` có nháy hay `\` giữa từ: bash bỏ nháy rồi vẫn đi đường logic về repo ở main (mục 4.10 cũ của docs/viec-can-lam.md).
    expect_guard ask "cd \"$symm/link/\"'..' && git push"
    expect_guard ask "cd \"$symm/link\"/'..' && git push"
    expect_guard ask "cd \"$symm/link/\".. && git push"
    expect_guard ask "cd \"$symm/link/\"\\.\\. && git push"
    expect_guard ask "pushd '$symm/link'/..; git push"
    expect_guard ask "sh -c 'cd '\\''$symm/link'\\''/.. && git push'"
  fi
  # Thân của bash -c / sh -c: shell con đọc lại chuỗi sau khi shell ngoài bỏ một lớp nháy, nên '\'' trong thân là một
  # dấu nháy của lệnh con (mục 4.10 cũ của docs/viec-can-lam.md).
  expect_guard ask "bash -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -c 'cd \"$tmp/sp ace plain/\"'\\''x'\\'' && git push'"
  expect_guard ask "bash -c \"cd \\\"$on_main\\\" && git push\""
  expect_guard ask "bash -lc 'git -C '\\''$on_main'\\'' push'"
  expect_guard ask "sh -c 'git --git-dir='\\''$sp2/.git'\\'' push'"
  expect_guard ask "/bin/bash -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -o pipefail -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash --norc -c -- 'cd '\\''$on_main'\\'' && git push'"
  # Chữ lệnh bị nháy hay \ xé đôi: bash bỏ nháy giữa từ rồi chạy y như bản không nháy (4.10 của docs/viec-can-lam.md).
  expect_guard ask "git pu'sh' --force origin feat/x"
  expect_guard ask "git \"push\" --for\"ce\" origin feat/x"
  expect_guard ask "git pu\\sh -f"
  expect_guard ask "r'm' -rf /"
  expect_guard ask "\"rm\" -rf ~"
  expect_guard ask "git reset --ha''rd"
  expect_guard ask "git cl\"ea\"n -fd"
  expect_guard ask "npm run dep'loy'"
  expect_guard ask "git pu'sh'" "$on_main"
  expect_guard ask "git -C '$on_main' pu\"sh\""
  expect_guard ask "c'd' '$on_main' && git push"
  # Lệnh con có nháy sau giá trị option có `\"` và dấu cách (reviewer PR #75): dạng dq ghép `"\"` thành `\`, giá trị bị tách
  # đôi, nên `"push"` không còn đứng ngay sau option.
  expect_guard ask 'git -c user.name="\"a b\"" "push" -f origin feat/x'
  expect_guard ask 'git -c user.name="\"a b\"" p"u"sh --force origin feat/x'
  expect_guard ask 'git -c user.name="\"a b\"" "push" origin main'
  expect_guard ask 'git -c user.name="\"a b\"" "reset" --hard'
  expect_guard ask 'git -c core.sshCommand="ssh -o \"User x\"" "push" -f origin feat/x'
  expect_guard allow 'git -c user.name="\"a b\"" "push" origin HEAD'
  # `\\` trong nháy kép là một `\` đã thoát (reviewer PR #78): `"\"a b\\"` là `"a b\`, nháy cuối đóng chuỗi. Thay `\"` mà
  # không biết `\\` thì `\\"` thành `\` + \002, nháy đóng bị nuốt.
  expect_guard ask 'git -c user.name="\"a b\\" "push" -f origin feat/x'
  expect_guard ask 'git -c "main\\" -c u="\"a b\"" "push" -f origin feat/x'
  expect_guard ask 'git -c u="\"a b\\\"" "push" -f origin feat/x'
  expect_guard allow 'git -c user.name="\"a b\\" "push" origin HEAD'
  # Như trên nhưng chữ lệnh con xé bằng mở rộng rỗng (verifier PR #87): chỉ dạng dz ghép lại được `pu``sh`, mà dz xoá hết
  # nháy nên `"\"a b\""` thành `a b`, `b` thành lệnh con.
  expect_guard ask 'git -c user.name="\"a b\"" pu``sh -f origin feat/x'
  expect_guard ask 'git -c user.name="\"a b\"" "pu$()sh" -f origin feat/x'
  expect_guard ask 'git -c user.name="\"a b\"" pu${X}sh --force origin feat/x'
  expect_guard ask 'git -c user.name="\"a b\"" re``set --hard'
  expect_guard ask 'git -c user.name="\"a b\"" pu`true`sh -f origin feat/x'
  expect_guard ask 'git -c user.name="\"a b\\" pu``sh -f origin feat/x'
  expect_guard allow 'git -c user.name="\"a b\"" pu``sh origin HEAD'
  # Không riêng `\"` (reviewer PR #88): dz xoá mọi nháy, nên mọi giá trị có dấu cách trong nháy hay sau `\` bị tách đôi.
  expect_guard ask 'git -C "x y" pu``sh -f origin feat/x'
  expect_guard ask "git -C 'x y' pu\$()sh -f origin feat/x"
  expect_guard ask "git -c user.name='a b' pu\`\`sh -f origin feat/x"
  expect_guard ask 'git -c "user.name=a b" pu``sh -f origin feat/x'
  expect_guard ask "git -c 'user.name=\"a b\"' pu\`\`sh -f origin feat/x"
  expect_guard ask 'git -c user.name=a\ b pu``sh -f origin feat/x'
  # Backtick lẻ trong nháy đơn ở lệnh trước: chỉ dạng dzc (không qua dzc2) ghép được chữ push ở dòng nối.
  expect_guard ask $'echo \'`\'; git \\\npu``sh -f'
  expect_guard ask "npm --otp 'a b' pub\`\`lish"
  expect_guard ask "git -c user.name='a b' pu\`\`sh origin HEAD" "$on_main"
  # Backtick lẻ trong nháy đơn: dz2 bỏ cả `…` có nội dung nên ghép nó với backtick của `re``set` và nuốt mất lệnh; dz chỉ
  # bỏ cặp rỗng nên còn đọc được (reset, không phải push: cổng push đã hỏi vì backtick).
  expect_guard ask "echo '\`'; git -c user.name='a b' re\`\`set --hard"
  expect_guard allow "git -c user.name='a b' commit -m 'x \`y\` z'"
  # Mỗi `-C` tốn một lần last_arg + expand_dir mà GC_MAX chỉ đếm lần ghép: `git -C q status; `×5000 rồi push (ngay dưới
  # GC_MAX) mất 7,3 giây với bash 3.2 ở UTF-8 mà không hỏi, Git Bash chậm gấp đôi thì quá timeout (4.3, reviewer PR #75).
  # Nay quá GCX_MAX lần -C thì hỏi. Lệnh dưới ~32 KB: bash_input truyền lệnh qua đối số của python, mà Windows giới hạn dòng
  # lệnh 32767 ký tự (2000 `git -C q status; ` là 34 KB: "Argument list too long", input rỗng, guard cho qua; CI PR #82).
  expect_guard ask "$(printf 'git -C q; %.0s' $(seq 2000))git push origin HEAD"
  # Gộp nhiều trần (reviewer PR #83): 45 cd × 60 đoạn nháy, 249 `cd .`, 2 `git -C "a×600"` rồi push, dưới UQW_MAX, CD_MAX,
  # GC_MAX và BYTE_MAX, mà mất 6,5 giây với bash 3.2 (runner macOS chậm hơn thì sát timeout): công ghép đường (nb_add)
  # chưa tính vào ngân sách. Nay mỗi byte ghép cộng 2 vào uqw, quá UQW_MAX thì hỏi.
  sg="$(printf '"a"'"'b'"'%.0s' $(seq 30))"
  expect_guard ask "$(printf "cd $sg; %.0s" $(seq 45))$(printf 'cd .; %.0s' $(seq 249))$(printf 'git -C "%s" status; ' "$(printf 'a%.0s' $(seq 600))" "$(printf 'a%.0s' $(seq 600))")git push origin HEAD"
  # Đường có dấu (reviewer PR #84): BYTE_MAX đếm cận 4 byte mỗi ký tự ngoài ASCII, nhưng công ghép tính theo ký tự. Nhân 4
  # vào ngân sách thì monorepo ở thư mục tiếng Việt (15 cd, 15 `git -C` có nháy) bị hỏi thừa, main cho qua.
  vnr="$tmp/vn/Người dùng Nguyễn Văn Ấn/Tài liệu dự án/Ứng dụng tài chính"
  [ -d "$vnr/gói-số-15/src" ] || { new_repo "$vnr" feat/x && for i in $(seq 15); do mkdir -p "$vnr/gói-số-$i/src"; done; }
  vc="cd \"gói-số-1\" && npm test; "
  for i in $(seq 2 15); do vc="${vc}cd \"../gói-số-$i\" && npm test; "; done
  for i in $(seq 15); do vc="${vc}git -C \"../gói-số-$i/src\" add -A; "; done
  expect_guard allow "${vc}git push origin HEAD" "$vnr"
  # Cho qua mà nặng (sau #183): ~0,45 giây trên Linux ở main, runner Windows chậm ~10 lần (ngân sách 6 giây; quá thì hỏi
  # "không kiểm kịp", ca này đỏ). 16 thư mục cd × 15 `git -C` là 240 lần ghép mỗi lượt, mỗi lần resolve_dir quét lại đường
  # dài (480 lần gọi); vòng đọc nhánh cd -P rồi `cd -P .` rồi về chỗ cũ, cả với -L: 6 lần cd mỗi đường (~1500 cho 256 đường).
  # Đếm bằng xtrace (không phụ thuộc locale: đường tắt đọc từ có dấu chỉ ở UTF-8).
  if [ -z "$win" ]; then
    bash_input "${vc}git push origin HEAD" "$vnr" > "$tmp/vn15.json"
    guard_trace "$tmp/vn15.json" "${LC_ALL-}"
    n4="$(gt_count '^\+ resolve_dir ')"
    n3="$(gt_count '^\+\+ cd ')"
    assert "monorepo tiếng Việt: cho qua [$mode] → [$gt_out]" [ -z "$gt_out" ]
    assert "monorepo tiếng Việt: vòng -C khỏi resolve_dir [$mode] → $n4 lần gọi" [ "$n4" -le 16 ]
    assert "monorepo tiếng Việt: đọc nhánh ít cd hơn [$mode] → $n3 lần cd" in_range "$n3" 256 1100
  fi
  # Lý do khi vượt ngân sách đếm thành phần trên các đường đã bỏ trùng, như bước kiểm PART_MAX sau vòng lặp (reviewer
  # PR #84): monorepo 62 cd rồi 62 `git -C` tới cùng các đường tuyệt đối ~100 ký tự không có đường nối dồn nào, mà
  # đếm cả bản trùng (dl, cl, RD) thì lý do thành "hơn 60000 thành phần". Đường đệm tới ~100 ký tự để ngân sách
  # chạm như nhau dù $tmp dài ngắn.
  if [ "$mode" = auto ]; then
    mpad=""; while [ $((${#tmp} + ${#mpad})) -lt 70 ]; do mpad="${mpad}p"; done
    mor="$tmp/mo${mpad}/services/backend/platform-core/modules"
    [ -d "$mor/pkg-62/src" ] || { new_repo "$tmp/mo$mpad" feat/x && for i in $(seq -w 62); do mkdir -p "$mor/pkg-$i/src"; done; }
    mc=""
    for i in $(seq -w 62); do mc="${mc}cd $mor/pkg-$i/src && npm test; "; done
    for i in $(seq -w 62); do mc="${mc}git -C $mor/pkg-$i/src add -A; "; done
    out="$(bash_input "${mc}git push origin HEAD" "$tmp/mo$mpad" | KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
    case "$out" in
      *'thành phần'*) bad "guard không được báo PART_MAX khi các đường đã bỏ trùng dưới trần: 62 cd + 62 git -C tuyệt đối → [$out]" ;;
      *) ok ;;
    esac
  fi
  # Dưới trần thì vẫn đọc như trước (GCX_MAX đếm mỗi -C ở mỗi cách đọc: hỏi từ ~1501 -C không nháy, ~751 có nháy).
  expect_guard allow "$(printf "git -C 'q' status; %.0s" $(seq 300))git push origin HEAD"
  # Từ cuối là một đoạn nháy đơn giản (`'q'`, `"a b"`): đường tắt đọc thẳng, khỏi last_arg, expand_dir (1200 lần gọi,
  # ~0,5 giây trên Linux ở main; ca cho qua, chậm thì hỏi thừa). Đếm bằng xtrace.
  if [ -z "$win" ]; then
    bash_input "$(printf "git -C 'q' status; %.0s" $(seq 300))git push origin HEAD" "$work" > "$tmp/gitcq.json"
    guard_trace "$tmp/gitcq.json" "${LC_ALL-}"
    n2="$(gt_count '^\+ (last_arg|expand_dir) ')"
    n5="$(gt_count '^\+ ngx=[0-9]+$')"
    assert "300 git -C 'q': cho qua [$mode] → [$gt_out]" [ -z "$gt_out" ]
    assert "300 git -C 'q': vết xtrace có đủ lần đọc -C [$mode] → $n5" [ "$n5" -ge 300 ]
    assert "300 git -C 'q': khỏi last_arg, expand_dir [$mode] → $n2 lần gọi" [ "$n2" -le 16 ]
  fi
  # `\\` trong nháy đơn là hai ký tự thường (reviewer PR #79): thay mọi `\\` bằng \003 thì `"` sau nó không còn bị che,
  # ghép với nháy kép phía sau và tách đôi giá trị. Dạng dq2 cũ vẫn bắt được, nên dạng mới phải thêm, không thay.
  expect_guard ask "git -c u='x\\\\\"'\"y z\" \"push\" -f origin feat/x"
  expect_guard ask "git -c u='\\\\\"'\"\\\"a b\\\"\" \"push\" -f origin feat/x"
  expect_guard ask "git -c u='x\\\\\"'\"\\\"y z\\\"\" \"push\" -f origin feat/x"
  expect_guard ask "bash -c 'git -C '\\''$on_main'\\'' pu'\\''sh'\\'''"
  # Reviewer của PR sửa nháy xé chữ: biến đổi bù nhau làm danh sách từ khoá như cũ, option của cd bị xé, $'…', \ trước
  # ký tự không phải chữ cái.
  expect_guard ask "cd;c'd' '$on_main' && git push"
  expect_guard ask "echo -C;c'd' '$on_main' && git push"
  expect_guard ask "cd -'P' '$on_main' && git push"
  expect_guard ask "cd '--' '$on_main' && git push"
  expect_guard ask "git \$'p'ush --force origin feat/x"
  expect_guard ask "git push -\\-force origin feat/x"
  # 4.10 còn lại (reviewer, bash thật): tên shell xé, \ nối dòng giữa chữ, ANSI-C, mở rộng rỗng, ngoặc nhọn, "$@",
  # backtick của PowerShell.
  expect_guard ask "ba'sh' -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "\"bash\" -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -'c' 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "git pu\\${nl}sh --force origin feat/x"
  expect_guard ask "r\\${nl}m -rf /"
  # Nối dòng thường (` \` cuối dòng) rồi dòng sau có chữ xé (reviewer PR #88): dz, dz2 chỉ nối khi `\` dính chữ, dạng
  # nối của join_lines thì không bỏ mở rộng rỗng, nên không dạng nào thấy `git push -f`.
  expect_guard ask "git \\${nl}pu\`\`sh -f origin feat/x"
  expect_guard ask "r\`\`m -rf \\${nl}~"
  expect_guard ask "git \\${nl}re\`\`set --hard"
  expect_guard ask "npm \\${nl}pub\`\`lish"
  expect_guard ask "git \\${nl}-c x=1 \\${nl}pu\$()sh -f origin feat/x"
  expect_guard ask "git -c user.name='a b' \\${nl}pu\`\`sh -f origin feat/x"
  expect_guard ask "git \\${nl}pu\`\`sh origin HEAD" "$on_main"
  expect_guard allow "git \\${nl}pu\`\`sh origin HEAD"
  expect_guard allow "echo a \\${nl}\`date\` b"
  expect_guard ask "git \\${nl}\\${nl}pu\`\`sh -f origin feat/x"
  # Dấu xé duy nhất là `\` dính chữ trong chuỗi nối thường (reviewer PR #89 lần 2): dz, dz2 chỉ ghép nửa từ.
  expect_guard ask "git \\${nl}pu\\${nl}sh -f origin feat/x"
  expect_guard ask "git pu\\${nl}sh \\${nl}-f origin feat/x"
  expect_guard ask "npm \\${nl}pub\\${nl}lish"
  expect_guard ask "git re\\${nl}set \\${nl}--hard"
  expect_guard ask "git \\${nl}pu\\${nl}sh origin HEAD" "$on_main"
  # Cần dạng dz2 (backtick có nội dung, $(…) lồng, biến dính chữ) và giải $'…' trên chuỗi nối.
  expect_guard ask "git \\${nl}pu\`true\`sh -f origin feat/x"
  expect_guard ask "git \\${nl}pu\$(echo \$(true))sh -f origin feat/x"
  expect_guard ask "git \\${nl}pu\$X''sh -f origin feat/x"
  expect_guard ask "git \\${nl}pu\$'\\x73'h -f origin feat/x"
  expect_guard ask "git -C \"x y\" \\${nl}pu\`true\`sh -f origin feat/x"
  # Chuỗi nối chưa đóng ở cuối lệnh (bộ đọc JSON cắt xuống dòng cuối).
  expect_guard ask "git \\${nl}pu\`\`sh -f origin feat/x \\${nl}"
  # Gộp chuỗi nối thay cho dòng cũ thì mất dòng mà main vẫn đọc (reviewer PR #89): `rm` không còn ở đầu dòng sau
  # `timeout 60`, dòng gộp quá 4096 ký tự thì không mở ngoặc nhọn, quá 16384 thì không giải $'…'.
  expect_guard ask "timeout 60 \\${nl}r\`\`m -rf ~"
  expect_guard ask "sudo -n \\${nl}r\`\`m -rf /"
  expect_guard ask "echo \\${nl}$(printf 'a%.0s' $(seq 4100)) \\${nl}; git {,pu\`\`sh} -f origin feat/x"
  expect_guard ask "echo $(printf 'a%.0s' $(seq 16400)) \\${nl}; git \$'\\x70'ush -f origin feat/x"
  expect_guard ask "git \$'\\x70'ush --force origin feat/x"
  expect_guard ask "git \$'pu\\163h' --force origin feat/x"
  # Octal một hai chữ số như bash (reviewer PR #60).
  expect_guard ask "git push \$'\\55\\55'force origin feat/x"
  expect_guard ask "rm -rf \$'\\57'"
  expect_guard ask "git \$'p'ush --force origin feat/x"
  # Bộ tách nhận nhầm '$' thường là mở $'…': \0 không được cắt phần còn lại, ký tự giải ra không được là dấu ngắt lệnh
  # (reviewer PR #60, bash thật chạy push --force và rm).
  expect_guard ask "echo '\$' \\0; r\$()m -rf /; echo ''"
  expect_guard ask "echo '\$' \\400; git pu\$()sh --force origin feat/x; echo ''"
  expect_guard ask "echo \"\$'\\0\" ; git pu\$()sh --force origin feat/x; echo \"'\""
  expect_guard ask "echo '\$'; git pu\$()sh \\73 --force origin feat/x; echo ''"
  expect_guard ask "echo '\$'; git pu\$()sh \\12 --force origin feat/x; echo ''"
  # Nhưng $'…' thật thì bash cắt ở \0, và ; xuống dòng & | giải ra ngắt lệnh trong bash -c, eval: giữ cả cách đọc đó.
  expect_guard ask "r\$'m\\0x' -rf /"
  expect_guard ask "git push \$'--force\\0x' origin feat/x"
  expect_guard ask "bash -c \$'echo\\x3brm -rf /'"
  expect_guard ask "eval \$'echo\\73rm -rf /'"
  expect_guard ask "bash -c \$'echo\\12rm -rf /'"
  expect_guard ask "bash -c \$'true\\x26\\x26rm -rf /'"
  expect_guard ask "bash -c \$'true\\174rm -rf /'"
  expect_guard ask "git pu\$()sh --force origin feat/x"
  expect_guard ask "git pu\`\`sh --force origin feat/x"
  expect_guard ask "git pu\${X}sh --force origin feat/x"
  expect_guard ask "git {push,} --force origin feat/x"
  expect_guard ask "r{m,} -rf ~"
  # 4.10 Luật: nhánh đầu rỗng hay ngoặc lồng, lệnh con hay biến có nội dung, dòng chỉ có \ trong chữ lệnh.
  expect_guard ask "git {,push} --force origin feat/x"
  expect_guard ask "git {{push,},} --force origin feat/x"
  expect_guard ask "git {{,push},} --force origin feat/x"
  expect_guard ask "rm -rf {,~}"
  expect_guard ask "git pu\`true\`sh --force origin feat/x"
  expect_guard ask "git pu\$(echo \$(true))sh --force origin feat/x"
  expect_guard ask "git pu\${X:-\${Y}}sh --force origin feat/x"
  expect_guard ask "git pu\$@sh --force origin feat/x"
  expect_guard ask "git pu\$9sh --force origin feat/x"
  expect_guard ask "git pu\$!sh --force origin feat/x"
  expect_guard ask "git pu\$X''sh --force origin feat/x"
  expect_guard ask "git pu\\${nl}\\${nl}sh --force origin feat/x"
  # Reviewer PR #64: dz2 chỉ bỏ biến dính sau chữ (`pu$X''sh`), không bỏ biến đầu đường dẫn (main không hỏi).
  expect_guard allow "rm -rf \"\$dir\"/*"
  expect_guard allow "rm -rf \$OUT/*"
  expect_guard allow "rm -rf \"\$TMP_DIR\"/*"
  expect_guard allow "rm -rf \"\$WORKDIR/\$name\""
  expect_guard ask "git pu\$X\$(true)sh --force origin feat/x"
  expect_guard ask "git pu\$X\`true\`sh --force origin feat/x"
  expect_guard ask "{cd,} '$on_main' && git push"
  expect_guard ask "bash -c 'cd '\\''$on_main'\\'' && git \"\$@\"' _ push"
  # 4.10, reviewer PR #60 (bash thật): cổng push với cd hay -C bị xé bằng \ nối dòng, mở rộng rỗng, ANSI-C; ngoặc nhọn ở
  # đối số của cd; thân -c dùng $0.
  expect_guard ask "c\\${nl}d '$on_main' && git push"
  expect_guard ask "c\$()d '$on_main' && git push"
  expect_guard ask "c\`\`d '$on_main' && git push"
  expect_guard ask "\$'\\x63'd '$on_main' && git push"
  expect_guard ask "git -\$'\\x43' '$on_main' push"
  expect_guard ask "git -\\${nl}C '$on_main' push"
  expect_guard ask "cd {'$on_main',} && git push"
  expect_guard ask "git -C {'$on_main',} push"
  expect_guard ask "bash -c 'cd '\\''$on_main'\\'' && git \"\$0\"' push"
  # Reviewer PR #62 (bash thật): cùng cơ chế nhưng lệnh lồng hay biến có nội dung (token bị cắt trước khi bỏ phần mở rộng),
  # tham số vị trí, dòng chỉ có \, $'…' không có \ hay có \u \U, ngoặc nhọn dạng dãy, eval bị xé.
  expect_guard ask "c\$(:)d '$on_main' && git push"
  expect_guard ask "c\$( )d '$on_main' && git push"
  expect_guard ask "c\`:\`d '$on_main' && git push"
  expect_guard ask "c\${X:-}d '$on_main' && git push"
  expect_guard ask "c\$@d '$on_main' && git push"
  expect_guard ask "c\\${nl}\\${nl}d '$on_main' && git push"
  expect_guard ask "git -\\${nl}\\${nl}C '$on_main' push"
  expect_guard ask "\$'c'd '$on_main' && git push"
  expect_guard ask "\$'\\U00000063'd '$on_main' && git push"
  expect_guard ask "git -\$'\\u0043' '$on_main' push"
  expect_guard ask "git -\$'C' '$on_main' push"
  expect_guard ask "c{d..d} '$on_main' && git push"
  expect_guard ask "git -{C..C} '$on_main' push"
  expect_guard ask "ev'a'l cd '$on_main' && git push"
  expect_guard ask "ev\$()al cd '$on_main' && git push"
  # Reviewer PR #62 lần 2: dấu mở trong nháy hay đã thoát ghép với dấu thật phía sau (thay trước khi tách token thì nuốt
  # token xé ở giữa), lệnh lồng, biến dính nháy hay \, dãy ngoặc nhọn có bước.
  expect_guard ask "echo '\`'; c\`\`d '$on_main' && git push"
  expect_guard ask "echo \\\`; c\`\`d '$on_main' && git push"
  expect_guard ask "echo '\`' && git -\`\`C '$on_main' push"
  expect_guard ask "echo '\${'; c\$'\\x64' '$on_main' && git push; echo '}'"
  expect_guard ask "echo '\$('; c\\${nl}d '$on_main' && git push; echo ')'"
  expect_guard ask "c\$(\$(true))d '$on_main' && git push"
  expect_guard ask "c\${X:-\${Y}}d '$on_main' && git push"
  expect_guard ask "git -\$(\$(:))C '$on_main' push"
  expect_guard ask "ev\$(\$(:))al cd '$on_main' && git push"
  expect_guard ask "c\`echo \\\`:\\\`\`d '$on_main' && git push"
  expect_guard ask "c\$X'd' '$on_main' && git push"
  expect_guard ask "c\$X\"d\" '$on_main' && git push"
  expect_guard ask "c\$X\\d '$on_main' && git push"
  expect_guard ask "git -\$X'C' '$on_main' push"
  expect_guard ask "c{d..d..1} '$on_main' && git push"
  expect_guard ask "git -{C..C..1} '$on_main' push"
  # Reviewer PR #62 lần 3: backtick trong nháy đơn ghép với backtick thật (cd`:` là cd), dấu xé mới sau dấu mở trong nháy,
  # $! (rỗng khi chưa có job nền), bước có dấu +, nháy đơn trong nháy kép hay trong comment không mở nháy.
  expect_guard ask "echo '\`'; cd\`:\` '$on_main' && git push"
  expect_guard ask "echo '\`'; cd\` \` '$on_main' && git push"
  expect_guard ask "echo '\`' && git -C\`:\` '$on_main' push"
  expect_guard ask "echo '\`' && git \`:\`-C '$on_main' push; echo '\`'"
  expect_guard ask "# don't use \`\`${nl}echo '\`'; cd\`:\` '$on_main' && git push"
  expect_guard ask "echo '\$('; c\$X'd' '$on_main' && git push; echo ')'"
  expect_guard ask "echo '\${'; c\$1d '$on_main' && git push; echo '}'"
  expect_guard ask "echo '\`'; git -\$X'C' '$on_main' push; echo '\`'"
  expect_guard ask "echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "echo '\`'; ev\`:\`al cd '$on_main' && git push"
  expect_guard ask "echo \"don't\"; c\`\`d '$on_main' && git push"
  expect_guard ask "c\$!d '$on_main' && git push"
  expect_guard ask "c{d..d..+1} '$on_main' && git push"
  # Reviewer PR #62 lần 4: lex đọc sai trạng thái sau <<<, <<, $'..' giả, nháy lồng trong $(..), # sau ), dấu phân cách
  # dài: phần sau bị bỏ, dạng xé mà bản không lex vẫn bắt thì lọt.
  expect_guard ask "cat <<< hi${nl}c\$(: x)d '$on_main' && git push"
  expect_guard ask "read -r a <<< \"\$HOME\"${nl}c\$(: x)d '$on_main' && git push"
  expect_guard ask "echo \$((1<<2))${nl}c\$(: x)d '$on_main' && git push"
  expect_guard ask "(( x = 1<<2 ))${nl}c\$(: x)d '$on_main' && git push"
  expect_guard ask "echo \\\$'\\'' x'; c\$(: x)d '$on_main' && git push"
  expect_guard ask "echo \$\$'\\'' x'; c\$(: x)d '$on_main' && git push"
  expect_guard ask "echo \\\$'\\'' x'; git \`:\`-C '$on_main' push"
  expect_guard ask "echo \"\$(echo \"it's\")\"${nl}c\$(: x)d '$on_main' && git push"
  expect_guard ask "echo \`echo '\`; c\$(: x)d '$on_main' && git push"
  expect_guard ask "(true)#it's${nl}c\$(: x)d '$on_main' && git push"
  expect_guard ask "echo \${x:- #}; c\$(: x)d '$on_main' && git push"
  expect_guard ask "git commit -m \"\$(cat <<'EOF'${nl}Fix 5\" display${nl}don't${nl}EOF${nl})\"${nl}c\$(: x)d '$on_main' && git push"
  long_delim=EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE
  long_delim=$long_delim$long_delim$long_delim
  expect_guard ask "cat <<$long_delim${nl}x${nl}$long_delim${nl}c\$(: x)d '$on_main' && git push"
  # Reviewer PR #62 lần 5: bỏ backtick cuối không được xoá dấu xé của cd`/-C` (tên do lệnh con sinh ra); # sau ) của $(…)
  # không mở comment; (( của lệnh con lồng không giữ cờ số học qua dòng.
  expect_guard ask "\`echo cd\` '$on_main' && git push"
  expect_guard ask "\`printf cd\` '$on_main'${nl}git push"
  expect_guard ask "git \`echo -C\` '$on_main' push"
  expect_guard ask "echo \$[1<<2]${nl}echo '\`'; cd\` \` '$on_main' && git push"
  expect_guard ask "echo \$[1<<2]${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "echo \"\$(case x in x) echo '\"' ;; esac)\"${nl}echo '\`'; cd\` \` '$on_main' && git push"
  expect_guard ask "echo \$(date)#x; echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "echo \$(date)#x; echo '\`'; cd\`:\` '$on_main' && git push"
  # Tên lệnh do mở rộng sinh ra ở vị trí lệnh (4.10, cùng lớp với eval): `$(echo cd) M`, `` `echo${IFS}cd` M ``, `X=cd; $X M`,
  # `c$( (:) )d M` (ngoặc trong $(…)), `c$(:` ⏎ `)d M` ($(…) trải nhiều dòng), comment kết thúc bằng `\` (bash không nối dòng
  # trong comment): thư mục của push chưa biết, phải hỏi (main lọt cả sáu). Phép gán `V=$(cat V)`, chuỗi trong nháy kép hay
  # thân here-doc có `$`, backtick ở đầu dòng thì không.
  expect_guard ask "\$(echo cd) '$on_main' && git push origin HEAD"
  expect_guard ask "\`echo\${IFS}cd\` '$on_main' && git push origin HEAD"
  expect_guard ask "X=cd; \$X '$on_main' && git push origin HEAD"
  expect_guard ask "X=cd; \${X} '$on_main' && git push origin HEAD"
  expect_guard ask "c\$( (:) )d '$on_main' && git push origin HEAD"
  expect_guard ask "c\$(:${nl})d '$on_main' && git push origin HEAD"
  expect_guard ask "# x\\${nl}c\$()d '$on_main' && git push origin HEAD"
  expect_guard ask "echo a # x\\${nl}\$X '$on_main' && git push origin HEAD"
  expect_guard allow "echo a \\${nl}\$X && git push origin HEAD"
  # Reviewer PR #101: `{` là vị trí lệnh; `"` trong thân here-doc của `"$(cat <<'EOF' …)"`, mảng, số học thì không hỏi.
  expect_guard ask "X=cd; { \$X '$on_main' && git push origin HEAD; }"
  expect_guard ask "f() { \$X '$on_main'; }; f; git push origin HEAD"
  expect_guard allow "git commit -m \"\$(cat <<'EOF'${nl}fix: 5\" display${nl}\`make test\` passes${nl}EOF${nl})\" && git push origin HEAD"
  expect_guard allow "git commit -m \"\$(printf '%s\\n' \"line; \$USER\" b)\" && git push origin HEAD"
  expect_guard allow "files=(\$(git diff --name-only)); git push origin HEAD"
  expect_guard allow "n=\$(( \$n + 1 )); echo \$(( \$(date +%s) - n ))s && git push origin HEAD"
  # Reviewer PR #101 lần hai: `((` không khớp `))` là hai subshell; here-doc đóng ở `EOF)` trong $(…) hay $(…) đóng cùng
  # dòng mở here-doc (bash 3.2, zsh, bash 5 đọc khác nhau); `$$(` trong nháy kép không mở $(…). Đều phải hỏi.
  expect_guard ask "X=cd; (( \$X '$on_main' && git push origin HEAD) )"
  expect_guard ask "X=cd; true &&(( \$X '$on_main' && git push origin HEAD) )"
  expect_guard ask "gh pr create --body \"\$(cat <<'EOF'${nl}## Summary${nl}EOF)\"${nl}X=cd; \$X '$on_main' && git push origin HEAD"
  expect_guard ask "x=\"\$(cat <<EOF${nl}hi${nl}EOF )\"${nl}X=cd; \$X '$on_main' && git push origin HEAD"
  expect_guard ask "echo \"\$(cat <<E)\"${nl}X=cd; \$X '$on_main' && git push origin HEAD"
  expect_guard ask "X=cd; echo \"\$\$(\"${nl}\$X '$on_main' && git push origin HEAD"
  expect_guard allow "git commit -m \"feat: x${nl}${nl}\$(git log --oneline -3)\" && git push origin HEAD"
  expect_guard allow "git commit -m \"Build time \$(date +%F), do \$(echo x)\" && git push origin HEAD"
  expect_guard allow "V=\$(cat VERSION) && git push origin HEAD"
  expect_guard allow "echo \"a; \$(date)\" && git push origin HEAD"
  expect_guard allow "git commit -m \"\$(cat <<'EOF'${nl}\$ npm test${nl}\`make test\` ok${nl}EOF${nl})\" && git push origin HEAD"
  expect_guard ask "((true); true)${nl}cat <<EOF${nl}don't${nl}EOF${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  # Reviewer PR #62 lần 6: cờ số học theo độ sâu ngoặc (không theo dòng), $[ tắt ở ]; cờ shell do lệnh con sinh ra.
  expect_guard ask "((1${nl}<<2))${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "x=\$((1${nl}<<2))${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "echo \$[1]; cat <<EOF${nl}don't${nl}EOF${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask ": \$[1${nl}<<2]${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "((true); true); cat <<EOF${nl}don't${nl}EOF${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "bash \`echo -c\` 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "sh \`printf -- -c\` 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash \`echo -c\` \$'\\x63d '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  # Reviewer PR #62 lần 7: (( trong ${…} không bật cờ số học; $[ theo độ sâu [ ]; cờ của shell trước lệnh con, nháy, nối dòng.
  expect_guard ask "echo \${x//((/y}${nl}cat <<EOF${nl}don't${nl}EOF${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "echo \${x:-((}${nl}cat <<EOF${nl}don't${nl}EOF${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "echo \$[a[1]<<2]${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask ": \$[a[0]<<1]${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "bash -e \`echo -c\` 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -o errexit \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash \"\$(echo -c)\" 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash \\${nl}\`echo -c\` 'cd '\\''$on_main'\\'' && git push'"
  # Reviewer PR #62 lần 8: $ thứ hai của $$ không mở ${ hay $[; [ và ${ trong $(…) không tính vào $[ hay ${ bên ngoài.
  expect_guard ask "echo \$\$[; [[ -n a ]]${nl}cat <<EOF${nl}don't${nl}EOF${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "echo \$[ \$(: [; echo 1) ]${nl}cat <<EOF${nl}don't${nl}EOF${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "echo \$\${; ((x=1<<2))${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "echo \$\${x; ((x=1<<2))${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  # Reviewer PR #63: cờ có nháy hay \ trước lệnh con chỉ khớp ở dạng bỏ nháy (dq); tên shell rồi $( chỉ thấy trong thân -c.
  expect_guard ask "bash '-e' \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash \"-e\" \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -e\"\" \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash \\-e \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash \$'-e' \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -o 'errexit' \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash '-o' errexit \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -o \"errexit\" \`echo -c\` 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -O 'extglob' \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash \\${nl}'-e' \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -c \"bash \\\$(echo -c) 'cd '\\\\''$on_main'\\\\'' && git push'\""
  # Reviewer PR #63 lần 2: cờ bị xé bởi $(…), ${…}, backtick, \ nối dòng, $'…', {a,} trước lệnh con lồng: main đọc dz nên hỏi.
  expect_guard ask "bash -e\$(true) \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -\\${nl}e \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -e\`\` \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -e\${X} \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash \$'\\x2de' \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash {-e,} \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -e\$(:) \$( (echo -c) ) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -e\"\$(:)\" \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -o err\$()exit \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -O ext\${X}glob \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard allow "gh pr create --title \"fix zsh\" --body \"\$(cat <<'EOF'${nl}body${nl}EOF${nl})\" && git push origin feat/x"
  # Reviewer PR #63 lần 3: cờ xé bởi cả nháy lẫn $(…), ${…}, \ nối dòng, $'…', {a,}: luật đọc dzq đã bỏ nháy như dq.
  expect_guard ask "bash -\"e\"\$() \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash '-o'\$() errexit \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -o \"err\"\$()exit \$( (echo -c) ) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash \"-e\$()\" \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -\"e\"\${X:-} \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash \$'\\x2d'\"e\" \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -\\${nl}\"e\" \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash {\"-e\",} \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "sh -\"e\"\$() \$(echo \$(echo -c)) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -c \"bash -\\\"e\\\"\\\$() \\\$(echo \\\$(echo -c)) 'cd '\\\\''$on_main'\\\\'' && git push'\""
  # Reviewer PR #63 lần 4: đường dẫn shell có khoảng trắng trong nháy, đối số --rcfile có nháy lẻ hay khoảng trắng: main đọc dx nên hỏi.
  expect_guard ask "\"/c/Program Files/Git/usr/bin/bash\" \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "\"C:/Program Files/Git/bin/bash.exe\" \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "'/opt/sp dir/bash' -e \`echo -c\` 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash --rcfile '-x -y' \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash --init-file '- -' \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash --rcfile \\' \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash --rcfile \"'\" \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash --rcfile \\  \$(echo -c) 'cd '\\''$on_main'\\'' && git push'"
  # Reviewer PR #63 lần 5: ) trong ${…} trong $(…) làm bộ đọc đóng $( sớm hay muộn; bản đọc như main vẫn chạy (hợp hai đường).
  expect_guard ask "echo \$(echo \${x:-) #}; echo '\`'; c\`:\`d '$on_main' && git push)"
  expect_guard ask "echo \$[ \$(echo \${x:+(}1) << 2 ]${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  expect_guard ask "y=\$[ \$(echo \${x:+(}1) << 2 ]${nl}echo '\`'; c\`:\`d '$on_main' && git push"
  # Tên shell nằm trong chuỗi có nháy (tiêu đề PR, commit message) rồi tới cờ "$(…)": hỏi thừa có chủ ý, vì luật tên shell
  # đọc dx/dz (bỏ hết nháy) để không lọt các ca ở trên (docs/viec-can-lam.md 4.10).
  expect_guard allow "git push -u origin feat/x && gh pr create --title \"fix(guard): support zsh\" --body \"\$(cat <<'EOF'${nl}## Summary${nl}- x${nl}EOF${nl})\""
  # (nội dung git commit -m thì không xét nữa: nới lỏng có chủ ý, 25/12)
  expect_guard allow "git commit -m \"fix: support fish\" -m \"\$(cat <<'EOF'${nl}body${nl}EOF${nl})\" && git push origin feat/x"
  expect_guard ask "echo \"using zsh\" \"\$(git rev-parse HEAD)\" && git push origin feat/x"
  # Code inline trong commit message / thân PR kết thúc bằng cờ: không hỏi.
  expect_guard allow "git commit -m \"\$(cat <<'EOF'${nl}use \`mkdir -p\` here, \`ls -l\` too${nl}EOF${nl})\" && git push origin feat/x"
  expect_guard allow "git commit -F - <<'EOF'${nl}see \`bash -c\` and \`python -c\`${nl}EOF${nl}git push origin feat/x"
  expect_guard allow "gh pr create --draft --body \"\$(cat <<'EOF'${nl}Run \`exec bash\`, \`npm test --\`, \`run.sh -l\`.${nl}EOF${nl})\""
  expect_guard allow "git commit -m 'docs: mention \`bash\`' && git push origin feat/x"
  expect_guard allow "gh pr create --draft --body \"\$(cat <<'EOF'${nl}Run \`bash\` scripts, \`cd\` first.${nl}EOF${nl})\""
  expect_guard allow "echo \$HOME \"\$PWD\" && git push origin feat/x"
  expect_guard allow "git commit -m \"\$(cat <<'EOF'${nl}cd: fix${nl}EOF${nl})\" && git push origin feat/x"
  expect_guard allow "echo \"use \`command -v git\`\" && git push origin feat/x"
  TOOL=PowerShell expect_guard ask "git pu\`sh --force origin feat/x"
  TOOL=PowerShell expect_guard ask "r\`m -r -fo C:\\"
  expect_guard ask "git push origin \\+feat/x"
  expect_guard ask "git push origin \\:feat/x"
  expect_guard ask "rm -rf \\/*"
  # Reviewer vòng hai: `$` trước nháy làm mất một từ khoá ở dạng bỏ nháy (bù cho c'd'); nháy đã thoát làm sed ghép nhầm cặp.
  expect_guard ask "echo cd\$'x'; c'd' '$on_main' && git push"
  expect_guard ask "echo -C\$'y'; git -'C' '$on_main' push"
  expect_guard ask "printf %s cd\$\"x\"; c\\d '$on_main' && git push"
  expect_guard ask "echo \\';c'd' '$on_main' && git push"
  expect_guard ask "echo \\\";c\"d\" '$on_main' && git push"
  expect_guard ask "echo \\';n'pm' run deploy"
  expect_guard ask "echo \\';r'm' -rf /"
  expect_guard ask "echo \"it's\";r'm' -rf ~"
  # Reviewer vòng ba: token dừng ở `=` nên chỉ còn một nháy lẻ, và builtin/command bị xé.
  expect_guard ask "git --git-dir'='\"$on_main/.git\" push"
  expect_guard ask "git '--git-dir='\"$on_main/.git\" push"
  expect_guard ask "export GIT_DIR'='\"$on_main/.git\"; git push"
  expect_guard ask "export \"GIT_DIR=$on_main/.git\"; git push"
  expect_guard ask "env 'GIT_DIR=$on_main/.git' git push"
  expect_guard ask "buil'ti'n cd '$on_main' && git push"
  expect_guard ask "comm\\and cd '$on_main' && git push"
  # PowerShell tách token ở mọi khoảng trắng Unicode (nhóm Zs), coi nháy cong là nháy và en dash là dấu -: luật chạy grep ở
  # locale C (reviewer vòng bốn). Byte dựng bằng printf: bash 3.2 không có $'\u…'.
  em="$(printf '\342\200\203')" ideo="$(printf '\343\200\200')" lq="$(printf '\342\200\230')" rq="$(printf '\342\200\231')"
  ndash="$(printf '\342\200\223')"
  TOOL=PowerShell expect_guard ask "git push${em}--force origin feat/x"
  TOOL=PowerShell expect_guard ask "git push origin${ideo}+feat/x"
  TOOL=PowerShell expect_guard ask "git reset${em}--hard"
  TOOL=PowerShell expect_guard ask "npm${ideo}publish"
  TOOL=PowerShell expect_guard ask "git pu${lq}sh${rq} --force origin feat/x"
  TOOL=PowerShell expect_guard ask "Remove-Item ${ndash}Recurse C:\\"
  # Cổng push cũng đọc dạng đã đổi (reviewer vòng năm): thư mục sau khoảng trắng Unicode, trong nháy cong, sau en dash.
  nbsp="$(printf '\302\240')"
  TOOL=PowerShell expect_guard ask "git -C ${lq}$on_main${rq} push"
  TOOL=PowerShell expect_guard ask "Push-Location${ideo}'$on_main'; git push"
  TOOL=PowerShell expect_guard ask "Set-Location ${ndash}Path '$on_main'; git push"
  TOOL=PowerShell expect_guard ask "cd${nbsp}'$on_main'; git push"
  # Thân -c sau khoảng trắng mà glibc không xếp vào [[:space:]] (NBSP, U+202F, U+2007, U+0085; reviewer PR #86): grep SHC
  # trên dạng gốc không thấy `bash -c`, dạng đã đổi (un) dựng sau khi giải thân nên thân không được đọc, push lên main
  # được cho qua. PowerShell tách token ở các ký tự này.
  # U+3000 thì grep ở locale UTF-8 thấy, nhưng mode sed không giải \u3000 nên cũng lọt.
  for sp in "$nbsp" "$(printf '\342\200\257')" "$(printf '\342\200\207')" "$(printf '\302\205')" "$ideo"; do
    TOOL=PowerShell expect_guard ask "bash${sp}-c${sp}'git -C '\\''$on_main'\\'' pu'\\''sh'\\'''"
  done
  # Thư mục tên có en dash: dạng đổi sang ASCII trỏ tới `proj-x` (không có), nên dạng gốc phải khớp cd sau khoảng trắng
  # Unicode, ſ hay ı, kể cả khi grep của vòng cd chạy ở locale C cho nhanh (reviewer PR #74).
  # Chỉ grep ở locale UTF-8 mới coi U+3000 là [[:space:]] (main cũng chỉ hỏi khi đó): chạy ở locale UTF-8 đầu tiên mà
  # grep của máy khớp như vậy, không có thì bỏ qua. Bộ đọc sed không giải \uXXXX (input dựng bằng json.dumps) nên tên
  # thư mục còn nguyên chữ –: main cũng không đọc được, bỏ mode sed.
  pdx="$tmp/proj${ndash}x"
  [ -d "$pdx" ] || new_repo "$pdx" main
  ul=""
  for l in C.UTF-8 C.utf8 en_US.UTF-8 en_US.utf8 UTF-8; do
    n="$(printf '%s' "$ideo" | LC_ALL="$l" grep -c '[[:space:]]' 2>/dev/null)"
    [ "$n" = 1 ] && ul="$l" && break
  done
  if [ -n "$ul" ] && [ "$mode" != sed ]; then
    LC_ALL="$ul" TOOL=PowerShell expect_guard ask "Set-Location${ideo}'$pdx'; git push"
    LC_ALL="$ul" TOOL=PowerShell expect_guard ask "Push-Location${ideo}-Path${ideo}'$pdx'; git push"
    # Dạng dài hơn SHU_MAX có byte ≥ 0x80 thì grep SHC ở locale C (cho nhanh), U+3000 không còn là [[:space:]]: thân -c sau
    # khoảng trắng Unicode không đọc được, nên phải coi là chưa biết (push hỏi), không bỏ trong im lặng. Một `é` cộng đệm
    # ASCII: lệnh đi qua argv (bash_input), Windows báo "Argument list too long" với 17000 `é` (CI PR #86).
    LC_ALL="$ul" TOOL=PowerShell expect_guard ask "echo é $(printf 'a%.0s' $(seq 17000)); bash${ideo}-c${ideo}'git -C '\\''$on_main'\\'' pu'\\''sh'\\'''"
    # ſ, ı: chỉ khi grep -i của máy gập chúng thành s, i (GNU grep; main cũng chỉ hỏi khi đó).
    n="$(printf '\305\277\n\304\261\n' | LC_ALL="$ul" grep -ci '^[si]$' 2>/dev/null)"
    if [ "$n" = 2 ]; then
      LC_ALL="$ul" TOOL=PowerShell expect_guard ask "$(printf '\305\277')l '$pdx'; git push"
      LC_ALL="$ul" TOOL=PowerShell expect_guard ask "Set-Locat$(printf '\304\261')on '$pdx'; git push"
    fi
    LC_ALL="$ul" TOOL=Other expect_guard ask "Set-Location${ideo}'$pdx'; git push"
  fi
  # Dạng không có khoảng trắng Unicode, ſ hay ı thì vòng cd grep ở locale C: byte ≥ 0x80 của tên thư mục vẫn phải khớp như
  # ký tự thường (reviewer PR 4.3 vòng cd). Bỏ mode sed như trên.
  if [ "$mode" != sed ]; then
    expect_guard ask "cd '$pdx' && git push"
    expect_guard ask "x=é cd \"$pdx\"; git push"
    TOOL=PowerShell expect_guard ask "Set-Location -LiteralPath '$pdx'; git push"
  fi
  # Thông điệp commit dài có ı hay khoảng trắng Unicode mà không có cd: vòng cd không cần locale gốc, push lên nhánh feature
  # không được hỏi thừa vì trần độ dài của locale gốc (main cho qua; reviewer 4.3 lần 3).
  m=""; for _ in $(seq 150); do m="${m}Bu de$(printf '\304\237')i$(printf '\305\237')iklik hatay$(printf '\304\261') d$(printf '\303\274')zeltir. "; done
  expect_guard allow "git commit -am \"$m\" && git push origin HEAD"
  m=""; for _ in $(seq 1200); do m="${m}x${ideo}y "; done
  expect_guard allow "git commit -am \"$m\" && git push origin HEAD"
  # GNU grep ở locale UTF-8 gập ſ thành s: main hỏi, luật ở locale C thì không.
  expect_guard ask "git pu$(printf '\305\277')h -f"
  # Thân bash -c vô hại có đủ chữ p, u, s, h chiếm hết chỗ của các dạng: thân thật phía sau không được bỏ trong im lặng.
  c=""; for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16; do c="${c}bash -c 'npm run build && ls dist/*.sh'; "; done
  expect_guard ask "${c}bash -c 'cd '\\''$on_main'\\'' && git push'"
  # PowerShell: \ là ký tự thường, "…\x\"m là …\x\m (reviewer của PR giải thân bash -c).
  TOOL=PowerShell expect_guard ask "Set-Location \"$tmp/x\\\"m; git push"
  TOOL=PowerShell expect_guard ask "git -C \"$tmp/x\\\"m push"
  # Giá trị trong nháy có từ hai dấu cách, hay từ ghép nhiều đoạn nháy (`"a b"/'x'`, `"a b/"x`): bash ghép thành một
  # đường; regex option của git và đối số của cd/-C/--git-dir phải vượt qua cả từ (mục 4.10 cũ của docs/viec-can-lam.md).
  expect_guard ask "git --git-dir=\"$sp2/.git\" push"
  expect_guard ask "git -c x.y=1 --git-dir=\"$sp2/.git\" push"
  expect_guard ask "git --git-dir \"$sp2\"/'.git' push"
  expect_guard ask "GIT_DIR=\"$sp2/.g\"it git push"
  expect_guard ask "git -C \"$sp2\"/ push"
  expect_guard ask "cd \"$tmp/sp ace plain/\"x && git push"
  expect_guard ask "cd -- '$tmp/sp ace plain/'x; git push"
  expect_guard ask "git --git-dir=\"$on_main/\".git push"
  expect_guard ask "cd \"$on_main\"/ && git push"
  # Nháy đóng của một chuỗi đứng trước cd/-C thật: cách đọc từ ghép không được nuốt cd/-C đó (reviewer của PR sửa
  # nháy giữa từ; cách đọc cũ vẫn chạy riêng).
  expect_guard ask "echo \"cd x\"; cd \"$on_main\" && git push; echo \"ok\""
  expect_guard ask "echo 'cd x'; cd \"$on_main\" && git push; echo 'ok'"
  expect_guard ask "printf 'cd sub\\n'; cd \"$on_main\" && git push origin HEAD; printf 'ok\\n'"
  expect_guard ask "echo \"git -C x\"; git -C \"$on_main\" push; echo \"y\""
  # Trong nháy kép, bash chỉ coi \ trước \ $ ` " là escape: đường Windows trong nháy kép đọc được, không hỏi thừa.
  expect_guard allow 'cd "C:\Users\me\proj" && git push origin feat/x'
  expect_guard allow 'git -C "C:\Users\me\proj" push origin feat/x'
  TOOL=PowerShell expect_guard allow 'cd "D:\a b"; git push origin feat/x'
  expect_guard allow "cd \"$work\" && git push origin HEAD"
  expect_guard allow "git -C \"$work\" push -u origin feat/x"
  # Trần CD_MAX (300) cd mỗi cách đọc (4.3): dưới trần vẫn đọc đúng thư mục, quá trần thì hỏi.
  cds="$(printf 'cd "a b"; %.0s' $(seq 299))"
  expect_guard allow "${cds}cd \"$work\" && git push origin HEAD"
  if [ -z "$win" ]; then
    bash_input "${cds}cd \"$work\" && git push origin HEAD" "$work" > "$tmp/cdab.json"
    guard_trace "$tmp/cdab.json" "${LC_ALL-}"
    n1="$(gt_count '^\+ ncd=[0-9]+$')"
    n2="$(gt_count '^\+ (last_arg|expand_dir) ')"
    assert "299 cd \"a b\": cho qua [$mode] → [$gt_out]" [ -z "$gt_out" ]
    assert "299 cd \"a b\": vết xtrace có đủ vòng cd [$mode] → $n1" [ "$n1" -ge 299 ]
    assert "299 cd \"a b\": khỏi last_arg, expand_dir [$mode] → $n2 lần gọi" [ "$n2" -le 16 ]
  fi
  expect_guard ask "${cds}cd \"$on_main\" && git push origin HEAD"
  expect_guard ask "${cds}cd x; cd \"$work\" && git push origin HEAD"
  # Trần GC_MAX (git -C × thư mục cd) và SUB_MAX (subshell đọc nhánh): lệnh thường ngày dưới trần vẫn đọc đúng.
  gcs="$(printf 'git -C x status; %.0s' $(seq 100))"
  expect_guard allow "cd \"$work\"; ${gcs}git push origin HEAD"
  expect_guard ask "cd \"$work\"; ${gcs}git -C \"$on_main\" push origin HEAD"
  ups="$(printf 'cd ..; %.0s' $(seq 20))"
  expect_guard allow "${ups}cd \"$work\" && git push origin HEAD"
  expect_guard ask "${ups}cd \"$on_main\" && git push origin HEAD"
  # Nhiều cách viết cùng về một thư mục thật (299 `cd ..` qua gốc): guard chạy git một lần cho mỗi thư mục thật, không phải
  # cho mỗi cách viết. Trước đây mỗi đường có `..` tốn hai subshell chạy git, tới SUB_MAX (64) mới thôi: ~10 giây trên Git
  # Bash, ca long-manydotdot của test-install đỏ chập chờn trên Windows. git giả ghi lại mỗi lần đọc nhánh.
  if [ ! -x "$tmp/gitlog/git" ]; then
    mkdir -p "$tmp/gitlog"
    printf '#!/bin/sh\necho "$*" >> "%s"\nexec "%s" "$@"\n' "$tmp/gitlog.txt" "$(command -v git)" > "$tmp/gitlog/git"
    chmod +x "$tmp/gitlog/git"
  fi
  : > "$tmp/gitlog.txt"
  dd="$(printf 'cd ..; %.0s' $(seq 299))"
  out="$(bash_input "${dd}cd \"$on_main\" && git push origin HEAD" "$work" |
    PATH="$tmp/gitlog:$PATH" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
  nrev="$(grep -cE 'rev-parse --abbrev-ref|symbolic-ref' "$tmp/gitlog.txt")"
  depth="$(cd "$work" && pwd -P | awk -F/ '{ print NF }')"
  assert "guard chỉ được đọc nhánh mỗi thư mục thật một lần [$mode]: 299 cd .. rồi cd nhánh chính → $nrev lần (sâu $depth)" \
    in_range "$nrev" 1 $((depth + 2))
  case "$out" in
    *'nhánh main'*) ok ;;
    *) bad "guard phải hỏi vì nhánh main [$mode], không vì trần số thư mục: 299 cd .. rồi cd nhánh chính → $out" ;;
  esac
  # Trần DIR_MAX, PART_MAX xét sớm (sau lượt đọc) chỉ một lần mỗi lệnh: ca này có dl quá DIR_MAX (đường trùng qua các lượt)
  # và nb quá PART_MAX mà không chạm trần, xét lại sau mỗi lượt từng thêm 4 rồi 9 lần awk bỏ trùng (#181, PR PART_MAX),
  # ca này đỏ chập chờn trên CI Windows (không kiểm kịp 6 giây). Đếm awk chạy chương trình bỏ trùng: 3 như trước #181
  # (bỏ dòng trùng của lệnh, các thư mục ở cuối…), thêm tối đa một lần xét sớm.
  if [ ! -x "$tmp/awkcnt/awk" ]; then
    mkdir -p "$tmp/awkcnt"
    printf '#!/bin/sh\necho "awk $*" >> "%s"\nexec "%s" "$@"\n' "$tmp/awkcnt.log" "$(command -v awk)" > "$tmp/awkcnt/awk"
    chmod +x "$tmp/awkcnt/awk"
  fi
  : > "$tmp/awkcnt.log"
  # `: rm`: seg cũng bỏ trùng bằng awk, chạy thêm khi lệnh có chữ rm. Tên thư mục tạm ngẫu nhiên có chữ đó (tmp.xRMq) từng làm
  # ca này đỏ khoảng 1% số lần chạy; phép đếm không được tính awk của seg.
  out="$(bash_input "${dd}cd \"$on_main\" && git push origin HEAD; : rm" "$work" |
    PATH="$tmp/awkcnt:$PATH" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
  nak="$(grep -cF '!s[$0]++' "$tmp/awkcnt.log")"
  # Guard phải đọc tới nhánh (lý do nhánh main) và wrapper phải ghi được: không thì 0 lần awk cũng qua mà không kiểm gì.
  case "$out" in
    *'nhánh main'*) assert "xét trần sớm chỉ một lần [$mode]: 299 cd .. rồi cd nhánh chính → $nak lần awk bỏ trùng" \
      in_range "$nak" 1 4 ;;
    *) bad "guard phải hỏi vì nhánh main (có bọc awk) [$mode]: 299 cd .. rồi cd nhánh chính → $out" ;;
  esac
  # Lượt trùng, đọc lại từng cd và vòng đọc nhánh (bước 2 của PR #182): ca này từng ~0,9 giây trên Linux (gấp ~10 lần trên
  # runner Windows, ngân sách 6 giây). Lệnh không có `\`: lượt ARG_PS (ARG_PSQ) gom đúng như ARG_BS (ARG_BSQ), cộng lại bộ đếm
  # mà không đọc lại (1204 → 602 vòng cd); `cd ..` là từ thường, khỏi last_arg, expand_dir (2400 lần gọi); `<cwd>/..`×k
  # tính bằng chuỗi, khỏi cd (610 lần cd -P, -L). Đếm bằng xtrace.
  if [ -z "$win" ]; then
    # cwd vật lý: đường tắt chỉ dùng khi cd -P tới cwd ra đúng chữ của nó (macOS: $tmp dưới /var/folders hay /tmp, symlink
    # sang /private; cwd qua symlink thì guard đọc như main, đúng mà chậm).
    bash_input "${dd}cd \"$on_main\" && git push origin HEAD" "$(cd "$work" && pwd -P)" > "$tmp/dd299.json"
    guard_trace "$tmp/dd299.json" "${LC_ALL-}"
    case "$gt_out" in
      *'nhánh main'*)
        n1="$(gt_count '^\+ ncd=[0-9]+$')"
        n2="$(gt_count '^\+ (last_arg|expand_dir) ')"
        n3="$(gt_count '^\+\+ cd -[PL] -- ')"
        # Cận dưới: vết rỗng hay khác dạng (BASH_XTRACEFD, PS4 trong môi trường) thì số đếm là 0, test không kiểm gì.
        assert "299 cd ..: lượt trùng không đọc lại [$mode] → $n1 vòng cd" in_range "$n1" 299 610
        assert "299 cd ..: cd .. khỏi last_arg, expand_dir [$mode] → $n2 lần gọi" [ "$n2" -le 16 ]
        assert "299 cd ..: <cwd>/..×k khỏi cd khi đọc nhánh [$mode] → $n3 lần cd" in_range "$n3" 1 24 ;;
      *) bad "guard phải hỏi vì nhánh main (xtrace) [$mode]: 299 cd .. rồi cd nhánh chính → $gt_out" ;;
    esac
  fi
  # Monorepo (reviewer PR #55): cd packages/p1 rồi cd ../p2 … ../p40, mỗi đường có `..` khác chữ nhau nhưng là 40 thư mục
  # thật: dưới SUB_MAX nên đọc đủ, không hỏi thừa; cuối cùng cd vào repo ở nhánh chính thì phải hỏi.
  mono="$tmp/mono"
  [ -d "$mono/packages/p40" ] || { new_repo "$mono" feat/x && for i in $(seq 40); do mkdir -p "$mono/packages/p$i"; done; }
  mc="cd packages/p1 && make"
  for i in $(seq 2 40); do mc="$mc && cd ../p$i && make"; done
  expect_guard allow "$mc && git push origin HEAD" "$mono"
  expect_guard ask "$mc && cd \"$on_main\" && git push origin HEAD" "$mono"
  # 40 thư mục của cùng một repo: đọc nhánh một lần cho mỗi repo (`.git` gần nhất), không phải mỗi thư mục. 42 lần git
  # tốn 5–6 giây trên Git Bash, chạm ngân sách thời gian 6 giây nên push bị hỏi thừa (reviewer ngân sách thời gian).
  : > "$tmp/gitlog.txt"
  out="$(bash_input "$mc && git push origin HEAD" "$mono" |
    PATH="$tmp/gitlog:$PATH" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
  nrev="$(grep -cE 'rev-parse --abbrev-ref|symbolic-ref' "$tmp/gitlog.txt")"
  assert "guard chỉ được đọc nhánh mỗi repo một lần (cộng lần đọc thư mục của phiên) [$mode]: 40 cd trong monorepo → $nrev lần" [ "$nrev" -le 2 ]
  assert "monorepo 40 cd rồi push lên nhánh feature phải cho qua [$mode] → $out" [ -z "$out" ]
  # Repo chỉ được nhớ khi đọc được nhánh: GIT_CEILING_DIRECTORIES chặn git tìm repo từ thư mục con, gốc repo ở main đọc sau.
  mkdir -p "$on_main/sub"
  out="$(bash_input "cd \"$on_main/sub\" && make && cd \"$on_main\" && git push origin HEAD" "$work" |
    GIT_CEILING_DIRECTORIES="$on_main" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
  # Thư mục con bị chặn có .git ở tầng trên mà git không đọc ra nhánh: từ khi có git_unread, push hỏi ngay ở đó.
  case "$out" in
    *'nhánh main'* | *'git không đọc được nhánh'*) ok ;;
    *) bad "thư mục con bị GIT_CEILING_DIRECTORIES chặn rồi gốc repo ở main phải hỏi [$mode] → $out" ;;
  esac
  # Hỏi thừa phụ thuộc thứ tự (4.3): thư mục con mà git không tìm ra repo (volume mount riêng như node_modules của
  # devcontainer, ở đây giả lập bằng GIT_CEILING_DIRECTORIES) đọc trước gốc repo ở nhánh feature thì hỏi. Git ở thư mục đó
  # không thấy repo nên push từ đó lỗi; gốc repo (tầng có .git) đọc ra nhánh feature thì phải cho qua.
  mkdir -p "$work/nm"
  out="$(bash_input "cd \"$work/nm\" && npm ci && cd \"$work\" && git push origin HEAD" "$work" |
    GIT_CEILING_DIRECTORIES="$work" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
  assert "thư mục con git không đọc được rồi gốc repo ở nhánh feature phải cho qua [$mode] → $out" [ -z "$out" ]
  # Lệnh tự đặt GIT_DIR theo cách GDRE không đọc (printf -v, read) thì git ở thư mục con thấy repo khác: không đọc lại ở
  # tầng có .git, hỏi như trước (reviewer PR #98; không ceiling thì main vẫn lọt, lỗ cũ).
  out="$(bash_input "printf -v GIT_DIR %s \"$on_main/.git\"; export GIT_DIR; cd \"$work/nm\" && git push origin HEAD" "$work" |
    GIT_CEILING_DIRECTORIES="$work" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
  case "$out" in
    *'"permissionDecision":"ask"'*) ok ;;
    *) bad "GIT_DIR đặt bằng printf -v rồi push ở thư mục con git không đọc được phải hỏi [$mode] → $out" ;;
  esac
  # Git còn dừng ở thư mục là git dir (có HEAD), không chỉ ở `.git`: repo bare lồng trong repo nhánh feature, và
  # `.git/worktrees/x` của worktree ở main, có cùng `.git` gần nhất với repo ngoài mà đọc ra main (reviewer).
  if [ ! -d "$tmp/nestb/bare.git" ]; then
    new_repo "$tmp/nestb" feat/x
    git clone -q --bare "$on_main" "$tmp/nestb/bare.git" 2>/dev/null
  fi
  expect_guard ask "cd bare.git && git push origin HEAD" "$tmp/nestb"
  if [ ! -d "$tmp/wtb/.git/worktrees/wtb2" ]; then
    new_repo "$tmp/wtb" feat/x
    git -C "$tmp/wtb" worktree add -q -b main "$tmp/wtb2" 2>/dev/null
  fi
  expect_guard ask "cd .git/worktrees/wtb2 && git push origin HEAD" "$tmp/wtb"
  # GIT_DIR tương đối trong môi trường: git ghép nó với từng cwd, không dò theo `.git`, nên hai thư mục cùng tầng dừng
  # đọc ra hai repo khác nhau (a/meta ở feature, b/meta ở main). Không gom khi có GIT_DIR (reviewer).
  if [ ! -d "$tmp/gdr/b/meta" ]; then
    new_repo "$tmp/gdr" feat/x
    mkdir -p "$tmp/gdr/a" "$tmp/gdr/b"
    git clone -q --bare "$work" "$tmp/gdr/a/meta" 2>/dev/null
    git clone -q --bare "$on_main" "$tmp/gdr/b/meta" 2>/dev/null
  fi
  out="$(bash_input "make && cd \"$tmp/gdr/b\" && git push origin HEAD" "$tmp/gdr/a" |
    (cd "$tmp/gdr/a" && GIT_DIR=meta KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh"))"
  case "$out" in
    *'nhánh main'*) ok ;;
    *) bad "GIT_DIR=meta, cd từ a (meta ở feature) sang b (meta ở main) rồi push phải hỏi [$mode] → $out" ;;
  esac
  # Git từ chối đọc repo (safe.directory khi chủ sở hữu khác, repo hỏng) thì nhánh đọc ra rỗng như thư mục ngoài repo, và
  # push lọt dù repo có thể ở nhánh chính. Thư mục có `.git` hay HEAD mà git không đọc ra nhánh thì phải hỏi. git giả từ
  # chối ở $tmp/refu (nhánh feature: guard không biết nhánh thật nên vẫn phải hỏi).
  if [ ! -x "$tmp/gitref/git" ]; then
    mkdir -p "$tmp/gitref" "$tmp/nogit"
    [ -d "$tmp/refu/.git" ] || new_repo "$tmp/refu" feat/x
    printf '#!/bin/sh\n[ "$(pwd -P)" = "%s" ] && { echo "fatal: detected dubious ownership" >&2; exit 128; }\nexec "%s" "$@"\n' \
      "$(cd "$tmp/refu" && pwd -P)" "$(command -v git)" > "$tmp/gitref/git"
    chmod +x "$tmp/gitref/git"
  fi
  for c in "cd \"$tmp/refu\" && git push origin HEAD|$work" "git push origin HEAD|$tmp/refu"; do
    out="$(bash_input "${c%|*}" "${c##*|}" | PATH="$tmp/gitref:$PATH" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
    case "$out" in
      *'"ask"'*) ok ;;
      *) bad "git từ chối đọc repo thì push phải hỏi [$mode]: ${c%|*} (cwd ${c##*|}) → $out" ;;
    esac
  done
  out="$(bash_input "cd \"$tmp/nogit\" && make && cd \"$work\" && git push origin HEAD" "$work" |
    PATH="$tmp/gitref:$PATH" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
  assert "thư mục ngoài repo (git không đọc được nhánh, không có .git) không làm push hỏi thừa [$mode] → $out" [ -z "$out" ]
  # Mỗi thư mục một lần gọi git, cả ở thư mục ngoài repo hay HEAD detached: symbolic-ref lỗi rồi gọi thêm rev-parse là hai
  # lần, quá luật "tối đa một lần gọi git sau mốc cuối" (git chậm 2,6 giây: main hỏi sau 7,9 giây, bản hai lần quá 10 giây).
  : > "$tmp/gitlog.txt"
  out="$(bash_input "cd \"$work\" && git push origin HEAD" "$tmp/nogit" |
    PATH="$tmp/gitlog:$PATH" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
  ngit="$(grep -c . "$tmp/gitlog.txt")"
  # 3 lần: thư mục của phiên (ngoài repo, nhánh rỗng nên không nhớ) được đọc lại trong vòng đọc nhánh, như main.
  assert "cwd ngoài repo rồi cd vào repo nhánh feature: một lần gọi git mỗi lần đọc nhánh [$mode] → $ngit lần" [ "$ngit" -le 3 ]
  # HEAD detached: symbolic-ref mã 1, coi là HEAD, không gọi thêm rev-parse (bản gọi thêm: 4 lần).
  if [ ! -d "$tmp/detr/.git" ]; then new_repo "$tmp/detr" feat/x; git -C "$tmp/detr" checkout -q --detach 2>/dev/null; fi
  : > "$tmp/gitlog.txt"
  out="$(bash_input "git push origin HEAD" "$tmp/detr" |
    PATH="$tmp/gitlog:$PATH" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
  ngit="$(grep -c . "$tmp/gitlog.txt")"
  assert "HEAD detached: một lần gọi git mỗi lần đọc nhánh [$mode] → $ngit lần" [ "$ngit" -le 2 ]
  assert "HEAD detached ở repo nhánh feature rồi push cho qua như main [$mode] → $out" [ -z "$out" ]
  # Repo ở nhánh chính chưa có commit: `rev-parse --abbrev-ref HEAD` in "HEAD", nên lệnh tạo commit đầu rồi push lên main
  # lọt (main cũng lọt; reviewer PR #93). Chưa có commit ở nhánh feature thì vẫn cho qua.
  [ -d "$tmp/unbm/.git" ] || git init -q -b main "$tmp/unbm"
  [ -d "$tmp/unbf/.git" ] || git init -q -b feat/x "$tmp/unbf"
  expect_guard ask "git add -A && git commit -m init && git push -u origin HEAD" "$tmp/unbm"
  expect_guard ask "cd \"$tmp/unbm\" && git add -A && git commit -m init && git push -u origin HEAD" "$work"
  expect_guard allow "git add -A && git commit -m init && git push -u origin HEAD" "$tmp/unbf"
  # Repo có cả tag lẫn nhánh tên main: symbolic-ref --short (như rev-parse --abbrev-ref) in "heads/main" cho khỏi nhập
  # nhằng, regex nhánh chính so -x không khớp nên push lọt (main cũng lọt). Tag trùng tên nhánh feature vẫn cho qua.
  if [ ! -d "$tmp/tagm/.git" ]; then new_repo "$tmp/tagm" main; gitc "$tmp/tagm" tag main; fi
  if [ ! -d "$tmp/tagf/.git" ]; then new_repo "$tmp/tagf" feat/x; gitc "$tmp/tagf" tag feat/x; fi
  expect_guard ask "git push origin HEAD" "$tmp/tagm"
  expect_guard ask "cd \"$tmp/tagm\" && git push origin HEAD" "$work"
  expect_guard allow "git push origin HEAD" "$tmp/tagf"
  # Thêm ref $GIT_DIR/heads/main (`git update-ref heads/main HEAD`, gõ thiếu refs/; git nhận) thì in "refs/heads/main"
  # (reviewer PR #96).
  if [ ! -d "$tmp/tagr/.git" ]; then new_repo "$tmp/tagr" main; gitc "$tmp/tagr" tag main; gitc "$tmp/tagr" update-ref heads/main HEAD; fi
  expect_guard ask "git push origin HEAD" "$tmp/tagr"
  expect_guard ask "git -C \"$tmp/tagr\" push origin HEAD" "$work"
  # Lệnh push không cd: đọc nhánh của thư mục của phiên một lần, trước các bước nặng (awk). Đọc muộn (sau các dạng, rồi đọc
  # lại trong vòng đọc nhánh) tốn thêm một lần git muộn, gần hạn chót của git_branch trên máy chậm (CI macOS PR #95:
  # `\"` ngoài nháy kép, ~70 KB, từng bị hỏi thừa với một mốc bắt đầu git cố định). Ghi thứ tự các lần gọi git và awk.
  if [ ! -x "$tmp/gitawk/git" ]; then
    mkdir -p "$tmp/gitawk"
    printf '#!/bin/sh\necho git >> "%s"\nexec "%s" "$@"\n' "$tmp/gitawk.log" "$(command -v git)" > "$tmp/gitawk/git"
    printf '#!/bin/sh\necho awk >> "%s"\nexec "%s" "$@"\n' "$tmp/gitawk.log" "$(command -v awk)" > "$tmp/gitawk/awk"
    chmod +x "$tmp/gitawk/git" "$tmp/gitawk/awk"
  fi
  : > "$tmp/gitawk.log"
  out="$(bash_input "echo hi && git push origin feat/x" "$work" |
    PATH="$tmp/gitawk:$PATH" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
  ngit="$(grep -c '^git$' "$tmp/gitawk.log")"
  assert "push không cd: một lần gọi git (không đọc lại thư mục của phiên) [$mode] → $ngit lần" [ "$ngit" -eq 1 ]
  case "$mode" in
    sed) ;; # đọc JSON bằng awk: awk đứng trước git
    auto) # không có Python hay jq thì mode auto cũng đọc JSON bằng awk (reviewer)
      if [ -n "$py" ] || command -v jq >/dev/null 2>&1; then
        first="$(awk 'NR == 1' "$tmp/gitawk.log")"
        assert "push không cd: đọc nhánh trước mọi lần gọi awk [$mode] → $first" [ "$first" = git ]
      fi ;;
    *) first="$(awk 'NR == 1' "$tmp/gitawk.log")"
       assert "push không cd: đọc nhánh trước mọi lần gọi awk [$mode] → $first" [ "$first" = git ] ;;
  esac
  assert "push không cd ở repo nhánh feature cho qua [$mode] → $out" [ -z "$out" ]
  # cwd có xuống dòng: vòng phys đọc dirs theo dòng nên base bị cắt; đoạn đầu không có thì dòng đầu của phys là thư mục
  # khác (đích thật của lệnh), không được bỏ qua như thư mục của phiên (reviewer). Cần Python hay jq để dựng JSON.
  if [ -n "$py" ] || command -v jq >/dev/null 2>&1; then
    nlc="$work/x$nl$on_main"
    mkdir -p "$nlc"
    expect_guard ask "cd \"$on_main\" && git push origin HEAD" "$nlc"
    expect_guard ask "git -C \"$on_main\" push origin HEAD" "$nlc"
  fi
  # Quá nhiều thư mục cần đọc (DIR_MAX) thì hỏi, không cd từng cái: 600 `git -C xN/..` sau một cd.
  gx="$(for i in $(seq 600); do printf 'git -C x%s/.. status; ' "$i"; done)"
  expect_guard ask "cd \"$work\"; ${gx}git push origin HEAD"
  case "$(bash_input "cd \"$work\"; ${gx}git push origin HEAD" "$work" | KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")" in
    *'hơn 512 đường'*) ok ;;
    *) bad "guard phải hỏi vì trần DIR_MAX [$mode]: 600 git -C xN/.." ;;
  esac
  # Chạm DIR_MAX ngay sau lượt đọc đầu thì thôi đọc: các lượt sau (ARG_PS, dạng từ ghép…) chỉ thêm đường, không bớt được.
  # Đọc đủ 4 lượt rồi mới xét trần từng mất ~2 giây trên Linux, runner Windows chạm ngân sách thời gian trước và hỏi với lý
  # do khác (ca trên đỏ chập chờn trên main). Đếm số lần grep vòng -C (GDRE, có `--chdir`): đúng một lượt.
  if [ ! -x "$tmp/grepcnt/grep" ]; then
    mkdir -p "$tmp/grepcnt"
    printf '#!/bin/sh\necho "grep $*" >> "%s"\nexec "%s" "$@"\n' "$tmp/grepcnt.log" "$(command -v grep)" > "$tmp/grepcnt/grep"
    chmod +x "$tmp/grepcnt/grep"
  fi
  : > "$tmp/grepcnt.log"
  out="$(bash_input "cd \"$work\"; ${gx}git push origin HEAD" "$work" |
    PATH="$tmp/grepcnt:$PATH" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
  ngd="$(grep -c -e '--chdir' "$tmp/grepcnt.log")"
  case "$out" in
    *'hơn 512 đường'*) assert "DIR_MAX: thôi đọc sau lượt đầu chạm trần [$mode] → $ngd lần grep vòng -C" [ "$ngd" -eq 1 ] ;;
    *) bad "guard phải hỏi vì trần DIR_MAX (có bọc grep) [$mode]: 600 git -C xN/.. → $out" ;;
  esac
  # `git -C xN/..` là từ thường: khỏi last_arg, expand_dir (1202 lần gọi trên main, ~0,4 giây trên Linux).
  if [ -z "$win" ]; then
    bash_input "cd \"$work\"; ${gx}git push origin HEAD" "$work" > "$tmp/gitc600.json"
    guard_trace "$tmp/gitc600.json" "${LC_ALL-}"
    case "$gt_out" in
      *'hơn 512 đường'*)
        n2="$(gt_count '^\+ (last_arg|expand_dir) ')"
        n5="$(gt_count '^\+ ncd=[0-9]+$')"
        assert "600 git -C xN/..: vết xtrace có vòng cd [$mode] → $n5" [ "$n5" -ge 1 ]
        assert "600 git -C xN/..: khỏi last_arg, expand_dir [$mode] → $n2 lần gọi" [ "$n2" -le 16 ] ;;
      *) bad "guard phải hỏi vì trần DIR_MAX (xtrace) [$mode]: 600 git -C xN/.. → $gt_out" ;;
    esac
  fi
  # Đường thật có xuống dòng (qua symlink, reviewer PR #68): pwd -P in ra hai dòng, vòng đọc theo dòng cắt đôi đường và
  # repo ở nhánh chính không được đọc. Hệ không tạo được tên có xuống dòng (Windows) thì bỏ qua.
  if [ ! -e "$tmp/nl" ] && mkdir -p "$tmp/a$nl/b" 2>/dev/null && ln -s "$tmp/a$nl/b" "$tmp/nl" 2>/dev/null; then
    new_repo "$tmp/a$nl/b" main
  fi
  if [ -L "$tmp/nl" ] && [ -d "$tmp/a$nl/b/.git" ]; then
    expect_guard ask "cd \"$tmp/nl\" && git push origin HEAD"
  fi
  # cwd dạng C:/… (Python của Windows nhận đường POSIX đã được Git Bash đổi): cd vào thư mục chưa có vẫn phải bỏ qua, không
  # tốn subshell (299 cd từng chạm SUB_MAX và hỏi thừa trên Windows). Hệ không tạo được thư mục tên `C:` thì bỏ qua ca này.
  # Trên Git Bash, `C:/w` là ổ C dù tạo được thư mục tên `C:`: chỉ chạy khi `C:/w` tính từ $tmp đúng là repo vừa tạo.
  mkdir -p "$tmp/C:" 2>/dev/null && { [ -d "$tmp/C:/w" ] || new_repo "$tmp/C:/w" feat/x; }
  if (cd "$tmp" 2>/dev/null && [ -d C:/w/.git ] && [ "$(git -C C:/w rev-parse --abbrev-ref HEAD 2>/dev/null)" = feat/x ]); then
    out="$(cd "$tmp" && bash_input "${cds}cd \"C:/w\" && git push origin HEAD" "C:/w" | KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
    case "$out" in
      *'"ask"'*) bad "guard không được hỏi [$mode]: 299 cd với cwd dạng C:/ → $out" ;;
      *) ok ;;
    esac
    # Chiều ngược (reviewer PR #55): C:/m có thật và ở nhánh chính thì vẫn phải hỏi.
    [ -d "$tmp/C:/m" ] || new_repo "$tmp/C:/m" main
    out="$(cd "$tmp" && bash_input "${cds}cd \"C:/m\" && git push origin HEAD" "C:/w" | KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh")"
    case "$out" in
      *'"ask"'*) ok ;;
      *) bad "guard phải hỏi [$mode]: 299 cd rồi cd C:/m (nhánh chính) với cwd dạng C:/ → $out" ;;
    esac
  fi
  # cd ở đầu lệnh kiểu khác, cd có option, --git-dir/--work-tree/GIT_DIR, đích chưa xác định.
  expect_guard ask "bash -c 'cd \"$on_main\" && git push'"
  expect_guard ask "{ cd \"$on_main\" && git push; }"
  expect_guard ask "if cd \"$on_main\"; then git push; fi"
  expect_guard ask "cd -- \"$on_main\" && git push"
  expect_guard ask "cd -P \"$on_main\" && git push"
  expect_guard ask "$(printf 'cd %s && git push' "${on_main// /\\ }")"
  expect_guard ask "git --git-dir=\"$on_main/.git\" --work-tree=\"$on_main\" push"
  expect_guard ask "git --git-dir \"$on_main/.git\" push"
  expect_guard ask "GIT_DIR=\"$on_main/.git\" git push"
  expect_guard ask "env --chdir=\"$on_main\" git push"
  expect_guard ask "$(printf 'git -C %s push' "${on_main// /\\ }")"
  expect_guard ask "$(printf 'git -C %s push --force origin x' "${work// /\\ }")"
  # shellcheck disable=SC2016  # $X, `...` là chữ của lệnh được xét
  expect_guard ask 'X=/somewhere; cd $X && git push'
  # shellcheck disable=SC2016
  expect_guard ask 'cd `cat /tmp/dir` && git push'
  # shellcheck disable=SC2016
  expect_guard ask 'git -C "$REPO" push'
  TOOL=PowerShell expect_guard ask "Set-Location -Path:\"$on_main\"; git push"
  TOOL=PowerShell expect_guard ask "Set-Location -PassThru \"$on_main\"; git push"
  # PowerShell không escape bằng \: C:\x\; và C:\x\ push là đường dẫn rồi tới lệnh khác.
  TOOL=PowerShell expect_guard ask "Set-Location $bsm; git push"
  TOOL=PowerShell expect_guard ask "cd $bsm ; git push"
  TOOL=PowerShell expect_guard ask "cd $bsm&& git push"
  TOOL=PowerShell expect_guard ask "git -C $bsm push"
  TOOL=PowerShell expect_guard ask "git -C $bsm push origin HEAD"
  TOOL=Unknown expect_guard ask "Set-Location $bsm; git push"
  TOOL=PowerShell expect_guard ask 'git -C \ push -f'
  expect_guard allow "cd -- \"$work\" && git push"
  expect_guard allow "bash -c 'cd \"$work\" && git push'"
  # Biến quen thuộc thì biết thư mục: $PWD là thư mục của phiên, $CLAUDE_PROJECT_DIR có trong môi trường hook.
  # shellcheck disable=SC2016
  expect_guard allow 'git -C "$PWD" push'
  # shellcheck disable=SC2016
  CLAUDE_PROJECT_DIR="$work" expect_guard allow 'cd "$CLAUDE_PROJECT_DIR" && git push'
  # shellcheck disable=SC2016
  CLAUDE_PROJECT_DIR="$on_main" expect_guard ask 'cd "$CLAUDE_PROJECT_DIR" && git push'
  # Biến quen thuộc bị gán lại trong chính lệnh (HOME=, export, read…) không còn giá trị của môi trường hook; $PWD sau
  # một cd là thư mục sau cd, không phải thư mục của phiên (reviewer PR #170). Từng thay bằng giá trị cũ, `gone` bỏ
  # đường, push lên main cho qua.
  expect_guard ask "HOME='$on_main'; cd \"\$HOME\" && git push"
  expect_guard ask "export HOME='$on_main' && git -C \"\$HOME\" push"
  expect_guard ask "HOME='$on_main'; cd ~ && git push"
  CLAUDE_PROJECT_DIR="$work" expect_guard ask "CLAUDE_PROJECT_DIR='$on_main'; cd \"\$CLAUDE_PROJECT_DIR\" && git push"
  expect_guard ask "cd '$tmp' && cd \"\$PWD/main repo\" && git push"
  expect_guard ask "cd '$tmp' && git -C \"\$PWD/main repo\" push"
  # Cd không đổi thư mục của shell (trong subshell, trong chuỗi, popd, cd -) cũng làm $PWD không còn là thư mục sau cd
  # cuối: sau mọi cd thì $PWD là chưa biết (hỏi), không đi theo chỗ đứng của guard (reviewer PR #172).
  expect_guard ask "(cd '$work' && true) && cd \"\$PWD/main repo\" && git push" "$tmp"
  expect_guard ask "echo \"cd $work\" && cd \"\$PWD/main repo\" && git push" "$tmp"
  # `cd` không đối số tới $HOME: HOME gán lại thì hỏi; không gán lại thì đọc nhánh ở $HOME (dotfiles ở main).
  expect_guard ask "HOME='$on_main'; cd && git push"
  HOME="$on_main" expect_guard ask 'cd && git push'
  # cd trần cũng đổi $PWD; cd có option hay redirect mà không có thư mục vẫn tới $HOME (reviewer PR #172).
  # shellcheck disable=SC2016
  HOME="$tmp" expect_guard ask 'cd; git -C "$PWD/main repo" push'
  HOME="$on_main" expect_guard ask 'cd -- && git push'
  HOME="$on_main" expect_guard ask 'cd -P && git push'
  HOME="$on_main" expect_guard ask 'cd 2>/dev/null && git push'
  expect_guard ask "HOME='$on_main'; cd -- && git push"
  # cd trần rồi xuống dòng, và cd trần có `\` nối dòng (reviewer PR #172).
  HOME="$on_main" expect_guard ask $'cd\ngit push'
  HOME="$on_main" expect_guard ask $'cd \\\n  && git push'
  # Dạng cd trần còn lọt (reviewer PR #172, có sẵn từ trước): redirect có dấu cách trước đích, comment sau cd. Hai
  # redirect dính liền (đích của redirect đầu chứa `<>` của redirect sau) vẫn là cd trần.
  HOME="$on_main" expect_guard ask 'cd 2> /dev/null && git push'
  HOME="$on_main" expect_guard ask 'cd > /dev/null && git push'
  HOME="$on_main" expect_guard ask $'cd # về nhà\ngit push'
  HOME="$on_main" expect_guard ask 'cd </dev/null>/dev/null && git push'
  HOME="$on_main" expect_guard ask 'cd 2>>err>out && git push'
  # Redirect dính liền tên lệnh: bash tách `cd>x` thành cd và redirect (reviewer).
  HOME="$on_main" expect_guard ask 'cd>/dev/null && git push'
  HOME="$on_main" expect_guard ask 'cd</dev/null && git push'
  HOME="$on_main" expect_guard allow 'cd2>x && git push'
  HOME="$on_main" expect_guard ask 'cd -P>/dev/null && git push'
  # Giữ hành vi đúng (bắt qua đường khác, không qua regex cd trần): `bash -c` lồng trong lệnh PowerShell có `\` nối
  # dòng, \cd và tên cd trong nháy.
  HOME="$on_main" TOOL=PowerShell expect_guard ask $'bash -c \'cd \\\n&& git push\''
  HOME="$on_main" expect_guard ask '\cd && git push'
  HOME="$on_main" expect_guard ask '"cd" && git push'
  HOME="$on_main" expect_guard ask "'cd' && git push"
  # `cd 2 >x`: 2 là đối số (thư mục), không phải cd trần; `cd#x` là một từ, không có comment.
  HOME="$on_main" expect_guard allow 'cd 2 >x && git push'
  HOME="$on_main" expect_guard allow $'cd#x\ngit push'
  # Redirect đứng trước thư mục thật: vòng cd từng lấy redirect làm thư mục (không có thật, bỏ) và không đọc thư mục sau
  # (reviewer PR #173).
  expect_guard ask "cd >/dev/null '$on_main' && git push"
  expect_guard ask "cd 2> /dev/null '$on_main' && git push"
  expect_guard ask "cd > out '$on_main' && git push"
  expect_guard ask "cd </dev/null>/dev/null '$on_main' && git push"
  expect_guard ask "cd -P >/dev/null '$on_main' && git push"
  expect_guard ask "cd 2>&1 >/dev/null '$on_main' && git push"
  expect_guard ask "cd 100>/dev/null '$on_main' && git push"
  # Đích trong nháy (có dấu cách hay không) và fd có tên (`{fd}>x`): lượt riêng Q, cạnh lượt R. Lượt R giữ đích không có
  # nháy: với cd có redirect nó là cách đọc duy nhất thấy thư mục, nháy đích nối nhầm sang chuỗi sau thì nuốt cd thật mà R
  # của main vẫn đọc (reviewer).
  expect_guard ask "echo \"cd >\"; cd 2>/dev/null '$on_main' && git push; echo \"all done\""
  expect_guard ask "echo 'cd 2>\"'; cd 2>/dev/null '$on_main' && git push; echo \"a b\""
  TOOL=PowerShell expect_guard ask "Write-Output \"cd >\"; Set-Location 2>err.txt '$on_main'; git push; echo \"a b\""
  expect_guard ask "cd >\"a b\" '$on_main' && git push"
  expect_guard ask "cd 2>\"/dev/null\" '$on_main' && git push"
  expect_guard ask "cd 2>'/tmp/a b' '$on_main' && git push"
  expect_guard ask "cd >/tmp/\"a b\" '$on_main' && git push"
  expect_guard ask "cd {fd}>/dev/null '$on_main' && git push"
  TOOL=PowerShell expect_guard ask "Set-Location 2>\"err.txt\" '$on_main'; git push"
  # -C tương đối sau cd có redirect: lượt R, Q cũng chạy vòng -C với thư mục chúng đọc ra (chỉ thêm thư mục).
  expect_guard ask "cd 2>/dev/null '$tmp' && git -C 'main repo' push"
  expect_guard ask "cd >\"a b\" '$tmp' && git -C 'main repo' push"
  expect_guard allow "cd 2>/dev/null '$tmp' && git -C work push" "$work"
  # Riêng vòng -C của lượt R: lượt Q bị chuỗi nuốt cd thật (như ca `echo 'cd 2>"'` ở trên). Và qua ARG_PS (PowerShell).
  expect_guard ask "echo 'cd 2>\"'; cd 2>/dev/null '$tmp' && git -C 'main repo' push; echo \"a b\""
  TOOL=PowerShell expect_guard ask "Set-Location 2>err.txt '$tmp'; git -C 'main repo' push"
  # Redirect đứng trước tên lệnh (`>/dev/null cd M`): lượt R, Q nhận redirect trong tiền tố như phép gán (`X=1 cd M`):
  # chỉ thêm thư mục, không đổi chỗ đứng cho các cd sau.
  expect_guard ask ">/dev/null cd '$on_main' && git push"
  expect_guard ask "2>/dev/null cd '$on_main' && git push"
  expect_guard ask ">/dev/null 2>&1 cd '$on_main' && git push"
  expect_guard ask "X=1 2> /dev/null cd '$on_main' && git push"
  expect_guard ask "true && >\"a b\" cd '$on_main' && git push"
  expect_guard allow ">/dev/null cd '$work' && git push" "$tmp"
  # Lượt R, Q giữ tiền tố CDA như main; redirect trong tiền tố đọc ở lượt riêng P: đổi tiền tố của R thì lần khớp giả
  # sớm hơn (`">x cd "`) có đối số trong nháy nuốt cd có redirect thật mà R của main vẫn đọc (reviewer).
  expect_guard ask "echo \">x cd \"; cd 2>/dev/null '$on_main' && git push; echo \"y\""
  # Lượt D (cd có redirect trước tên lệnh, như P): đích có `$` (không có `(`, `{`, nháy), cd đổi chỗ đứng cho cd sau và
  # cho -C tương đối (lượt riêng, chỉ thêm thư mục; P và các lượt cũ giữ nguyên).
  expect_guard ask "2>\$LOG cd '$on_main' && git push"
  expect_guard ask ">/dev/null cd '$tmp' && cd 'main repo' && git push"
  expect_guard ask ">/dev/null cd '$tmp' && git -C 'main repo' push"
  expect_guard allow ">/dev/null cd '$tmp' && cd work && git push"
  # Redirect dính liền tên lệnh hay option (`cd>x M`, `cd -P>x M`), `&>`, đích `${LOG}` trước tên lệnh: lượt riêng A.
  expect_guard ask "cd>/dev/null '$on_main' && git push"
  # HOME: `cd &` cũng là cd trần (cdbare đọc $HOME), HOME thật là repo ở main thì ca xanh mà không cần lượt A (reviewer).
  HOME="$tmp" expect_guard ask "cd &>/dev/null '$on_main' && git push"
  HOME="$tmp" expect_guard ask "cd&>/dev/null '$on_main' && git push"
  expect_guard ask "cd -P>/dev/null '$on_main' && git push"
  expect_guard ask "pushd>/dev/null '$on_main' && git push"
  TOOL=PowerShell expect_guard ask "Set-Location>x '$on_main'; git push"
  expect_guard ask "2>\${LOG} cd '$on_main' && git push"
  expect_guard ask "cd>/dev/null '$tmp' && cd 'main repo' && git push"
  expect_guard ask "cd>/dev/null '$tmp' && git -C 'main repo' push"
  expect_guard allow "cd>/dev/null '$work' && git push"
  # HOME: `cd &` cũng là cd trần (cdbare đọc thêm $HOME), HOME thật có thể là repo ở nhánh chính (reviewer).
  HOME="$tmp" expect_guard allow "cd &>/dev/null '$tmp' && cd work && git push"
  # Redirect trước tên lệnh cộng redirect dính liền, không có `$` (reviewer).
  expect_guard ask "2>/dev/null cd>/dev/null '$on_main' && git push"
  # Đích dính liền có biến, option nhiều chữ dính redirect (reviewer).
  expect_guard ask "cd>\$LOG '$on_main' && git push"
  expect_guard ask "cd>\${LOG} '$on_main' && git push"
  expect_guard ask "cd &>\$LOG '$on_main' && git push"
  TOOL=PowerShell expect_guard ask "Set-Location -PassThru>x '$on_main'; git push"
  # Chưa đọc: lần khớp giả có nháy (`echo "cd>x "; cd>/dev/null M … echo "ok"`), cùng loại với lượt thường (`echo "cd ";
  # cd M …`) và R (`echo "cd >x "; cd 2>/dev/null M …`).
  # Đích có `$` đọc ở lượt riêng A2: lần khớp giả sớm hơn (đích, tiền tố có biến trong chuỗi) không nuốt cd thật mà A
  # đọc (reviewer).
  expect_guard ask "echo \"cd>\$LOG \"; cd>/dev/null '$on_main' && git push && echo \"ok\""
  expect_guard ask "echo \">\${x} cd \"; cd>/dev/null '$on_main' && git push; echo \"y\""
  # Sát trần 4096 ký tự (đo trên lệnh đã nở: dạng bỏ nháy nhân ba lệnh có nháy): `cd>&` lặp (mẫu của A bậc hai trên nó)
  # rồi cd chỉ A đọc, vẫn phải đọc kịp. Đường tương đối với cwd `$tmp`: độ dài không phụ thuộc thư mục tạm (macOS dài).
  # Ca cho qua đối xứng: A chậm quá ngân sách thì guard hỏi và ca này đỏ.
  HOME="$tmp" expect_guard ask "$(printf 'cd>&%.0s' $(seq 1 325)) .; cd>/dev/null 'main repo' && git push" "$tmp"
  HOME="$tmp" expect_guard allow "$(printf 'cd>&%.0s' $(seq 1 325)) .; cd>/dev/null 'work' && git push" "$tmp"
  # Ca xấu nhất thật: không nháy nên lệnh không nở, một dạng dài sát 4096 (`cd>` lặp, nặng nhất cho A và A2), và có `$`
  # ở ~2048 (lệnh nở gấp đôi). Chậm quá ngân sách thì guard hỏi và ca đỏ (reviewer).
  HOME="$tmp" expect_guard allow "$(printf 'cd>%.0s' $(seq 1 1350)) .; cd>/dev/null work && git push" "$tmp"
  # Byte UTF-8 hỏng trong đối số có nháy (reviewer): ở locale UTF-8 regex của last_arg không khớp qua byte đó nên đọc ra
  # `../ffm"` (repo ở nhánh chính) và hỏi; đường tắt đọc đúng đoạn nháy như bash rồi cho qua. Bộ đọc JSON bằng sed giữ byte
  # thô. Đường tắt phải đọc như last_arg ở đó (giữ: bản mới không cho qua thứ main hỏi).
  [ -d "$tmp/ffm/.git" ] || new_repo "$tmp/ffm" main
  # Chữ Việt, emoji hợp lệ thì không phải byte hỏng (Git Bash dùng wchar 16 bit, emoji thành hai nửa).
  expect_guard allow "echo 'Sửa lỗi 🎉 ệ' && git push origin feat/x"
  # tr của macOS dừng ở byte hỏng khi locale là UTF-8 ("Illegal byte sequence"): json_get từng cắt cụt lệnh ở đó, mất
  # `git push` phía sau và guard cho qua (CI macOS PR #184). mactr là tr giả cư xử như vậy. Bash nào mà regex khớp qua byte
  # hỏng thì đọc đúng cả chuỗi, không cần hỏi: bỏ ca.
  if [ ! -x "$tmp/mactr/tr" ]; then
    mkdir -p "$tmp/mactr"
    # Chỉ giữ phần trước byte hỏng, như tr của macOS.
    printf '#!/bin/sh\nif [ "$LC_ALL" = C ]; then exec "%s" "$@"; fi\nLC_ALL=C sed "/[^ -~]/{s/[^ -~].*//;q;}" | "%s" "$@"\necho "tr: Illegal byte sequence" >&2\nexit 1\n' \
      "$(command -v tr)" "$(command -v tr)" > "$tmp/mactr/tr"
    chmod +x "$tmp/mactr/tr"
  fi
  # shellcheck disable=SC2016
  if ! LC_ALL=C.UTF-8 bash -c 're="^.*\$"; [[ $1 =~ $re ]]' _ "$(printf 'a\377b')" 2>/dev/null; then
    # Không dính tới thư mục nào ở nhánh chính: chỉ byte hỏng làm hỏi. grep của macOS có thể bỏ cả dòng có byte hỏng, nên
    # token bị nháy xé (`b'as'h`) không được dựa vào grep.
    for c in "echo $(printf '\377'); git push" "echo $(printf '\377'); b'as'h -c 'git push'"; do
      printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"%s"}}\n' "$work" "$c" > "$tmp/ff.json"
      case "$(LC_ALL=C.UTF-8 KIT_JSON_TOOL=sed "$hooks/guard-irreversible.sh" < "$tmp/ff.json" 2>/dev/null)" in
        *'"ask"'*) ok ;;
        *) bad "guard phải hỏi lệnh push có byte UTF-8 hỏng: $c" ;;
      esac
    done
    for qq in '\"' "'"; do
      printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"cd %s\377../ffm%s; git push"}}\n' "$work" "$qq" "$qq" > "$tmp/ff.json"
      for pa in "$PATH" "$tmp/mactr:$PATH"; do
        out="$(PATH="$pa" LC_ALL=C.UTF-8 KIT_JSON_TOOL=sed "$hooks/guard-irreversible.sh" < "$tmp/ff.json" 2>/dev/null)"
        case "$out" in
          *'"ask"'*) ok ;;
          *) bad "guard phải hỏi khi lệnh push có byte UTF-8 hỏng [nháy $qq${pa%%":$PATH"}] → [$out]" ;;
        esac
      done
    done
  fi
  # Đoạn khớp ~4 KB (`cd>`×1350 rồi ` .`) không có nháy: đối số là từ cuối, khỏi regex `($re)$` của last_arg (bậc hai,
  # ~0,12 giây mỗi lần, 4 lần trên main). Đếm bằng xtrace.
  if [ -z "$win" ]; then
    bash_input "$(printf 'cd>%.0s' $(seq 1 1350)) .; cd>/dev/null work && git push" "$tmp" > "$tmp/cdgt.json"
    gt_out="$(HOME="$tmp" LC_ALL="${LC_ALL-}" KIT_JSON_TOOL="$mode" bash -x "$hooks/guard-irreversible.sh" < "$tmp/cdgt.json" 2> "$tmp/gtrace.txt")"
    n2="$(gt_count '^\+ last_arg ')"
    n1="$(gt_count '^\+ ncd=[0-9]+$')"
    assert "cd>×1350: cho qua [$mode] → [$gt_out]" [ -z "$gt_out" ]
    assert "cd>×1350: vết xtrace có vòng cd [$mode] → $n1" [ "$n1" -ge 2 ]
    assert "cd>×1350: khỏi last_arg trên đoạn dài [$mode] → $n2 lần gọi" [ "$n2" -le 1 ]
  fi
  HOME="$tmp" expect_guard allow "$(printf 'cd>&%.0s' $(seq 1 495)) .; cd>\$X work && git push" "$tmp"
  # Lượt đổi chỗ đứng (D) là lượt riêng: P giữ dạng N và tiền tố không có `$`, nên cd không đổi thư mục của shell (trong
  # `( … )`, chữ trong chuỗi) hay lần khớp giả sớm hơn (`">$x cd "`) không làm P bỏ sót cd thật sau nó (reviewer).
  expect_guard ask "(>/dev/null cd work && make); >/dev/null cd 'main repo' && git push" "$tmp"
  expect_guard ask "echo \"x; >/dev/null cd work now\"; >/dev/null cd 'main repo' && git push" "$tmp"
  expect_guard ask "echo \">\$x cd \"; >/dev/null cd '$on_main' && git push; echo \"y\""
  expect_guard allow "cd >\"a b\" '$work' && git push" "$tmp"
  # Đích không có `$` (biến làm thư mục chưa biết, hỏi vì lý do khác) để ca khoá được bản sửa.
  TOOL=PowerShell expect_guard ask "Set-Location 2>err.txt '$on_main'; git push"
  TOOL=PowerShell expect_guard ask "Set-Location *>out.txt '$on_main'; git push"
  expect_guard ask "cd >|out '$on_main' && git push"
  # Lượt R: đích redirect không đi qua nháy: nháy đóng của một chuỗi ngay sau đích từng nối tới nháy mở của chuỗi sau,
  # nuốt cả cd thật ở giữa (reviewer PR #173). Đích trong nháy (`cd >"a b" M`) đọc ở lượt riêng Q.
  expect_guard ask "git commit -m \"chore: quiet (cd >/dev/null)\" && cd '$on_main' && git push && echo \"pushed to main\""
  expect_guard ask "bash -c 'cd >/dev/null' && cd '$on_main' && git push && echo 'all done'"
  expect_guard ask "git commit -m \"x (cd>/dev/null)\" && cd '$on_main' && git push && echo \"pushed to main\""
  # `cd &>x M`, redirect dính liền tên lệnh hay option (`cd>x M`, `cd -P>x M`) không đọc ở R (bậc hai trên chuỗi lặp,
  # reviewer PR #173, long-cdredirb..d): lượt riêng A đọc, chỉ với lệnh không quá 4096 ký tự.
  # Không thu hẹp so với main (reviewer PR #173): đọc redirect như option ở mọi lượt thì đối số đọc theo nháy sau nó nuốt
  # được cd thật mà cách đọc cũ vẫn thấy. Redirect vì vậy đọc trong lượt riêng R, các lượt cũ giữ nguyên; các ca dưới
  # (chuỗi có khoảng trắng trước nháy đóng, nhóm PowerShell, phép gán tiền tố, đích có mở rộng, neo nháy) main đều hỏi.
  expect_guard ask "echo \"cd >x \"; cd '$on_main'; git push; echo \"ok\""
  expect_guard ask "echo 'cd >/dev/null 2>&1 '; cd '$on_main'; git push; echo 'y'"
  # PowerShell: biểu thức nhóm `( … )` chạy trong phạm vi hiện tại, Set-Location trong đó đổi thư mục thật (reviewer).
  TOOL=PowerShell expect_guard ask "Write-Output \"cd >x \" (Set-Location \"$on_main\"); git push"
  TOOL=PowerShell expect_guard ask "Write-Output 'cd >x ' (Set-Location '$on_main'); git push"
  # Vị trí lệnh có sẵn trước chuỗi (phép gán, redirect đứng trước, builtin): cd thật đứng ngay sau nháy đóng (reviewer).
  expect_guard ask "X=\"cd >x \" cd \"$on_main\" && git push"
  expect_guard ask "X='cd >x ' cd '$on_main' && git push"
  expect_guard ask "2>\"cd >x \" cd \"$on_main\" && git push"
  expect_guard ask "X=\"cd >x \" builtin cd \"$on_main\" && git push"
  # Đích redirect có mở rộng chứa khoảng trắng (`$(…)`, backtick, `${…}`, nháy có `$`): đích bị cắt đôi, phần còn lại đọc
  # thành thư mục (không có thật, bỏ) và thư mục thật không được đọc; main thấy `$` trong token đầu nên hỏi (reviewer).
  expect_guard ask "cd 2>/tmp/cd-\$(date +%s).log '$on_main' && git push"
  expect_guard ask "cd 2>\"\$(mktemp -t cd)\" '$on_main' && git push"
  expect_guard ask "cd 2>\`mktemp -t x\` '$on_main' && git push"
  expect_guard ask "cd 2>\"\$TMPDIR/cd log\" '$on_main' && git push"
  expect_guard ask "cd >\${LOG:-/tmp/a b} '$on_main' && git push"
  # Neo nháy của cách đọc cũ nằm trong đối số sau redirect, không có khoảng trắng: cd M đứng sau neo đó (reviewer). Từ đây
  # redirect được đọc trong lượt riêng (R), cách đọc cũ giữ nguyên.
  expect_guard ask "X='cd >/dev/null x\\''\"'\\\" cd '$on_main' && git push"
  # Redirect sau thư mục, hay thư mục ở nhánh khác: không hỏi.
  expect_guard allow "cd >/dev/null '$work' && git push" "$tmp"
  expect_guard allow "cd '$work' >/dev/null && git push" "$tmp"
  # PowerShell gán biến môi trường qua Set-Item hay trong khối.
  TOOL=PowerShell expect_guard ask "Set-Item Env:HOME '$on_main'; Set-Location \$env:HOME; git push"
  TOOL=PowerShell expect_guard ask "if (1) {\$env:HOME='$on_main'}; Set-Location \$env:HOME; git push"
  # $PWD trước mọi cd là thư mục của phiên: không hỏi thừa.
  # shellcheck disable=SC2016
  expect_guard allow 'cd "$PWD/." && git push'
  # Tên biến khác chỉ trùng phần đầu ($HOMEDIR, $PWDX, $HOME_X, $CLAUDE_PROJECT_DIRS, $env:HOMEPATH của Windows) là biến
  # chưa biết: từng bị thay như $HOME, $PWD… rồi ghép phần đuôi (`/home/uDIR`), `gone` bỏ đường, push cho qua (reviewer
  # PR #169). Phải hỏi như mọi biến chưa biết.
  expect_guard ask "HOMEDIR='$on_main'; cd \"\$HOMEDIR\" && git push"
  expect_guard ask "PWDX='$on_main'; cd \$PWDX && git push"
  expect_guard ask "HOME_X='$on_main'; git -C \"\$HOME_X\" push"
  CLAUDE_PROJECT_DIR="$work" expect_guard ask "CLAUDE_PROJECT_DIRS='$on_main'; cd \"\$CLAUDE_PROJECT_DIRS\" && git push"
  TOOL=PowerShell expect_guard ask "\$env:HOMEPATH = '$on_main'; Set-Location \$env:HOMEPATH; git push"
  # shellcheck disable=SC2016
  TOOL=PowerShell expect_guard ask 'Set-Location $env:HOMEPATH; git push'
  # shellcheck disable=SC2016
  TOOL=PowerShell expect_guard ask 'Set-Location ${env:HOMEX}; git push'
  # shellcheck disable=SC2016
  TOOL=PowerShell expect_guard ask 'Set-Location $env:USERPROFILEX; git push'
  # shellcheck disable=SC2016
  USERPROFILE="$work" TOOL=PowerShell expect_guard allow 'Set-Location "${env:USERPROFILE}\x"; git push'
  # shellcheck disable=SC2016
  USERPROFILE="$work" TOOL=PowerShell expect_guard allow 'Set-Location $env:USERPROFILE\x; git push'
  # shellcheck disable=SC2016
  HOME="$work" expect_guard allow 'cd $HOME/x && git push'
  # Dạng đọc theo bash của `$HOME\x` là `$HOMEx` (mất ranh giới tên): không được hỏi thừa vì thế.
  # shellcheck disable=SC2016
  HOME="$work" TOOL=PowerShell expect_guard allow 'Set-Location $HOME\x; git push'
  # Tên biến PowerShell có cả `?` và chữ Unicode (`${a}?.b` từ 7.1): chỉ biết thư mục khi sau tên là hết chuỗi hay một
  # dấu phân cách (reviewer).
  TOOL=PowerShell expect_guard ask "\$HOME?X = '$on_main'; Set-Location \$HOME?X; git push"
  TOOL=PowerShell expect_guard ask "\$HOMEé = '$on_main'; Set-Location \$HOMEé; git push"
  # Biến quen thuộc theo sau là dấu phân cách vẫn biết thư mục (không hỏi thừa).
  # shellcheck disable=SC2016
  expect_guard allow 'cd "$PWD/." && git push'
  # shellcheck disable=SC2016
  expect_guard allow 'cd "${PWD}" && git push'
  # \\ cuối dòng là dấu \ thật, không phải dấu nối; PowerShell lồng trong Bash vẫn nối bằng `.
  expect_guard ask $'echo \\\\\nrm -rf \\\n  ~'
  expect_guard ask $'echo \\\\\nnpm \\\n run deploy'
  expect_guard ask $'pwsh -c \'Remove-Item -Recurse -Force `\n C:\\\''
  # Không rõ tool: so trên mọi dạng, thà hỏi thừa.
  TOOL=Unknown expect_guard ask $'Remove-Item -Recurse -Force \\\nWrite-Host done'
  TOOL=Unknown expect_guard ask $'Set-Location C:\\\nRemove-Item -Recurse -Force *'
  TOOL=Unknown expect_guard ask $'Remove-Item -Recurse -Force `\n  C:\\'
  # Thân -c nhiều dòng (grep đọc từng dòng nên không giải được) và shell là biến (mục 4.11 cũ của docs/viec-can-lam.md).
  expect_guard ask "bash -c 'true$nl cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -c 'echo a'\\''b$nl cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "sh -c \"true$nl git -C '$on_main' push\""
  # shellcheck disable=SC2016
  expect_guard ask '$SHELL -c '"'cd '\\''$on_main'\\'' && git push'"
  # shellcheck disable=SC2016
  expect_guard ask '"$SHELL" -c '"\"cd '$on_main' && git push\""
  # shellcheck disable=SC2016
  expect_guard ask '${SHELL} -lc '"'git -C '\\''$on_main'\\'' push'"
  # shellcheck disable=SC2016
  expect_guard ask '${SHELL:-bash} -c '"'cd '\\''$on_main'\\'' && git push'"
  # Thân -c lấy từ biến hay lệnh lồng: guard không biết thân, lệnh có chữ push thì thư mục của push là chưa biết (4.11).
  expect_guard ask "X='cd \"$on_main\" && git push'; bash -c \"\$X\""
  expect_guard ask "X='cd \"$on_main\" && git push'; bash -c \$X"
  expect_guard ask "X='cd \"$on_main\" && git push'; sh -c \"\${X}\""
  expect_guard ask "bash -c \"\$(printf 'cd %s && git push' \"$on_main\")\""
  expect_guard ask "bash -c \"\`printf 'cd %s && git push' \"$on_main\"\`\""
  # shellcheck disable=SC2016
  expect_guard allow 'X=ls; bash -c "$X"'
  # Shell có option kèm đối số, option sau -c, tên ngoài danh sách cũ, tên từ lệnh lồng, thân ANSI-C (4.11).
  expect_guard ask "bash -O extglob -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash +O extglob -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash --rcfile /dev/null -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -c -x 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -c -o pipefail 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash.exe -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "sh.exe -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "ash -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "mksh -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash5 -c 'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "fish -c 'cd '\\''$on_main'\\'' && git push'"
  # shellcheck disable=SC2016
  expect_guard ask '$(command -v bash) -c '"'cd '\\''$on_main'\\'' && git push'"
  # shellcheck disable=SC2016
  expect_guard ask '`which bash` -c '"'cd '\\''$on_main'\\'' && git push'"
  expect_guard ask "bash -c \$'true\\ncd \\'$on_main\\' && git push'"
  # Thân là lệnh lồng chưa trong nháy: shell ngoài chạy $(…) trước, nên shell con bên trong phải được giải (reviewer PR #47).
  expect_guard ask "bash -c -x \$(bash -c 'cd '\\''$on_main'\\'' && git pu''sh')"
  expect_guard ask "bash -c -o pipefail \$(bash -c 'cd '\\''$on_main'\\'' && git pu''sh')"
  expect_guard ask "sh -c -e \$(bash -c 'cd '\\''$on_main'\\'' && git pu''sh')"
  expect_guard ask "fish -c \$(bash -c 'cd '\\''$on_main'\\'' && git pu''sh')"
  expect_guard ask "bash.exe -c \$(bash -c 'cd '\\''$on_main'\\'' && git pu''sh')"
  expect_guard ask "bash -O extglob -c \$(bash -c 'cd '\\''$on_main'\\'' && git pu''sh')"
  expect_guard ask "bash -c \$(bash -c 'cd '\\''$on_main'\\'' && git pu''sh')"
  expect_guard ask "bash -c -x \`bash -c 'git -C '\\''$on_main'\\'' push'\`"
  expect_guard allow "bash.exe -c 'echo hi'"
  expect_guard allow "bash -O extglob -c -x 'echo hi'"
  # Thân đóng trên cùng dòng thì vẫn đọc như cũ; shell là biến mà lệnh không có chữ push thì không hỏi.
  expect_guard allow "bash -c 'echo hi'$nl git push origin feat/x"
  # shellcheck disable=SC2016
  expect_guard allow '$SHELL -c "echo hi"'
done
# Lệnh dài hơn pipe buffer (64 KiB), phần nguy hiểm ở dòng đầu: grep -q thoát ở dòng khớp đầu
# tiên, printf còn ghi dở thì chết vì SIGPIPE, pipefail từng biến "khớp" thành "không khớp".
# Lệnh ~180 KiB, hơn hai lần pipe buffer: grep đọc một lần (tối đa 64 KiB) rồi thoát, printf chỉ
# kịp ghi thêm 64 KiB nữa, nên chắc chắn còn ghi dở. Dưới 128 KiB thì bỏ sót chỉ là may rủi.
# JSON dựng thẳng bằng printf vào file: lệnh dài quá giới hạn đối số (Windows ~32K ký tự).
# long_input <dòng đầu> <cwd> [cuối mỗi dòng, viết dạng JSON] [số dòng, mặc định 12000]: dòng đầu, rồi các dòng `echo line-N`.
long_input() {
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"%s' "$2" "$1"
  # shellcheck disable=SC2059  # phần cuối dòng ghép vào định dạng
  printf "${3:-}"'\\necho line-%s' $(seq "${4:-12000}")
  printf '","description":"test"}}\n'
}
long_input 'npm run deploy' "$work" > "$tmp/long-deploy.json"
long_input 'git push' "$on_main" > "$tmp/long-push.json"
# Mọi dòng kết thúc bằng \ nối dòng: guard nối dòng trên cả lệnh (bash 3.2 từng mất ~50 giây với lệnh 15 KB).
long_input 'npm run deploy' "$work" ' \\\\' > "$tmp/long-cont.json"
# Từ ghép nháy rất dài ngay sau cd (hay sau "cd nằm trong một chuỗi): cách đọc từ ghép đọc trọn cả từ ~188 KB và
# từng chép nó nhiều lần, 11 giây ở locale UTF-8 trong khi trước đó 0,4 giây (reviewer của PR sửa nháy giữa từ).
long_qinput() {
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"%s' "$2" "$1"
  printf 'a b %.0s' {1..47000}
  printf '\\" ; git push","description":"test"}}\n'
}
long_qinput 'cd x\"' "$on_main" > "$tmp/long-qcd.json"
# Rất nhiều cd (4.3 của docs/viec-can-lam.md), thư mục của phiên ở nhánh khác nên không có đường tắt: 1500 `cd "a b"` rồi
# cd tới repo ở main. Mỗi cd tương đối thành một thư mục khác chữ (không tồn tại), mỗi thư mục từng tốn một subshell (17 giây).
many_cd() {
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  for _ in $(seq "${2:-1500}"); do printf '%s' "$1"; done
  printf 'cd \\"%s\\" && git push","description":"test"}}\n' "$on_main"
}
many_cd 'cd \"a b\"; ' > "$tmp/long-manycd.json"
many_cd 'cd . && ls && ' > "$tmp/long-manydot.json"
# Thời gian mỗi cd là phần thông dịch bash (không fork), Git Bash chậm gấp đôi Linux: 1500 cd mất ~7 giây trên runner
# Windows, sát timeout khi máy bận (ca A của test-install đỏ chập chờn). 6000 cd có nháy, và cd xen kẽ hai thư mục.
many_cd 'cd \"a b\"; ' 6000 > "$tmp/long-manycd6k.json"
many_cd 'cd \"a b\"; cd \"/tmp/c d\"'"'x'"' && ' 2000 > "$tmp/long-manycdalt.json"
# Reviewer PR #55: mỗi `git -C` xét với mọi thư mục cd đã gom (299 × 250 × 4 cách đọc từng mất 16–19 giây trên Linux), và
# mỗi thư mục có `..` tốn subshell (299 `cd ..` 4,5 giây trên Linux, fork trên Git Bash đắt hơn nhiều).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  for _ in $(seq 299); do printf '%s' 'cd .; '; done
  printf 'cd \\"%s\\"; ' "$on_main"
  for _ in $(seq 250); do printf '%s' 'git -C x status; '; done
  printf 'git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-manygitc.json"
many_cd 'cd ..; ' 299 > "$tmp/long-manydotdot.json"
# Reviewer PR #75: `git -C '"q"'` (EO có nháy) đọc thêm EN cho mỗi lần ghép -C × thư mục; bash 3.2 nối mảng bậc hai, ~8200
# lần như vậy từng mất 11–12,7 giây (main 8–9 giây); chỉ bash 3.2 (CI macOS) đỏ: mỗi lần đọc thêm cũng tính vào GC_MAX.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  for _ in $(seq 8200); do printf '%s' "git -C '\\\"q\\\"' status; "; done
  printf 'cd \\"%s\\" && git push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-gitcq.json"
# Reviewer PR #173: redirect dính liền tên lệnh (`cd>đích`) không cần khoảng trắng; đích được đi qua nháy hay dấu tách của
# CDA thì mỗi cd trong chuỗi `cd>"'`×6400 (dưới 32 KB: cd_scan chạy thẳng, không có mốc giết) là một lần thử chạy tới cuối
# dòng (bậc hai). Rồi cd tới repo ở main.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"cd x;' "$work"
  for _ in $(seq 6400); do printf '%s' "cd>\\\"'"; done
  printf '\\n cd \\"%s\\" && git push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-cdredir.json"
# Cùng cơ chế với toán tử `&>` cách tên lệnh: không cách đọc đối số nào bắt đầu bằng `&`, đích đi qua dấu tách của CDA thì
# lần thử từ mỗi nháy chạy tới cuối dòng rồi hỏng (reviewer PR #173; 2 giây trên Linux, bản sửa ~0).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"cd x; ' "$work"
  for _ in $(seq 5400); do printf '%s' "'cd &>"; done
  printf '\\n cd \\"%s\\" && git push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-cdredira.json"
# Dấu tách nằm ngay trong toán tử (`>&`, `>|`, `&>&`) rồi tên cd: nhánh dính liền và nhánh `&` không có điểm khớp giữa
# chuỗi, mỗi lần thử chạy tới cuối dòng (reviewer PR #173, 2 giây trên Linux). Hai nhánh đó đã bỏ.
long_redir() {
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"%s' "$work" "$1"
  for _ in $(seq "$3"); do printf '%s' "$2"; done
  printf '%s\\n cd \\"%s\\" && git push origin HEAD","description":"test"}}\n' "${4:-}" "$on_main"
}
long_redir 'cd x;' 'cd>&' 7900 > "$tmp/long-cdredirb.json"
long_redir 'cd x;' 'cd>|' 7900 > "$tmp/long-cdredirc.json"
long_redir 'cd x; echo \"' 'cd &>& ' 4600 '\"' > "$tmp/long-cdredird.json"
# Đích redirect dài không có khoảng trắng, không phải đối số cuối: last_arg (regex `($re)$` của bash) bậc hai theo từ đó,
# `cd >/tmp/<150 KB> x` từng quá 60 giây rồi push cho qua (reviewer PR #173).
long_redir 'cd >/tmp/' 'aaaaaaaaaa' 15000 ' x;' > "$tmp/long-cdredire.json"
# Lượt Q (đích trong nháy, `{fd}>`): luồng trong nháy dừng ở nháy cùng loại kế tiếp. Chuỗi nháy dài lặp lại dưới CD_MAX,
# và `{x}>"'` lặp (grep của cd_scan quét hết dòng dù vòng dừng ở CD_MAX).
long_redir 'cd >x y;' "cd >\\\"$(printf 'a%.0s' $(seq 100))\\\" c;" 250 > "$tmp/long-cdredirf.json"
long_redir 'cd >x y;' "cd {x}>\\\"'" 6000 > "$tmp/long-cdredirg.json"
# Lệnh dày `<>` dưới 4096 ký tự (HTML trong here-doc không nháy, không có tên lệnh cd), thư mục của phiên ở nhánh khác,
# push qua -C tới repo ở main: case dò redirect trước tên lệnh cd chạy trên cả lệnh (đã nở vẫn dưới 4096); mẫu hai `*`
# (`*[<>]*[[:space:]]cd…`) bậc hai trên bash 3.2 (reviewer).
git init -q -b main "$tmp/htmlm"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"cat > page.html <<EOF\\n' "$work"
  for _ in $(seq 900); do printf '%s' '<a>b'; done
  printf '\\nEOF\\ngit -C %s push","description":"test"}}\n' "$tmp/htmlm"
} > "$tmp/long-cdhtml.json"
# 8 dòng giống nhau, mỗi dòng `cd>` lặp ~4 KB rồi push qua -C tới repo ở main: lệnh đã bỏ dòng trùng dưới 4096 nhưng lượt
# A, A2 (mẫu bậc hai trên `cd>` lặp) grep trên lệnh gốc 32 KB, từng 2,4 giây trên Linux, runner chậm quá timeout (reviewer).
# Đường tương đối (cwd $work): độ dài không phụ thuộc thư mục tạm.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  for i in $(seq 8); do
    [ "$i" -gt 1 ] && printf '\\n'
    for _ in $(seq 1320); do printf '%s' 'cd>'; done
    printf ' .; git -C ../htmlm push'
  done
  printf '","description":"test"}}\n'
} > "$tmp/long-cdattdup.json"
# Ngay dưới GC_MAX cũ: 5000 `git -C q status; ` (mỗi -C một lần ghép), rồi push lên main.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  for _ in $(seq 5000); do printf '%s' 'git -C q status; '; done
  printf 'cd \\"%s\\" && git push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-gitcexp.json"
# Công mỗi -C hay cd theo số đoạn nháy (reviewer PR #82): GCX_MAX và CD_MAX đếm số lần, mà unquote_word trên từ 60 đoạn
# tốn ~10 ms mỗi lượt với bash 3.2 ở UTF-8. 740 `git -C "a"'b'…(60 đoạn) status; ` rồi push lên main (145 KB) mất ~25 giây,
# 299 `cd "a"'b'…; ` rồi push ~10 giây, quá timeout nên lệnh chạy không hỏi. Ngân sách công UQW_MAX: quá thì hỏi.
seg60="$(for _ in $(seq 30); do printf '%s' '\"a\"'"'b'"; done)"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  for _ in $(seq 740); do printf 'git -C %s status; ' "$seg60"; done
  printf 'git -C \\"%s\\" push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-gitcuq.json"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  for _ in $(seq 299); do printf 'cd %s; ' "$seg60"; done
  printf 'git -C \\"%s\\" push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-cduq.json"
# Từ hơn 64 đoạn: unquote_word trả 1 ở đoạn thứ 65, expand_dir trả 1 và vòng `continue` mà không kiểm ngân sách (reviewer
# PR #83): 740 `git -C ("a"'b')×33 status; ` rồi push mất 6,9 giây với bash 5, 10,9 với bash 3.2, uqw gấp 4 lần UQW_MAX.
# Đã unknown thì chắc hỏi: thôi đọc. Kiểm riêng với trần 5 giây (bản sửa ~1,4 giây).
seg66="$(for _ in $(seq 33); do printf '%s' '\"a\"'"'b'"; done)"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  for _ in $(seq 740); do printf 'git -C %s status; ' "$seg66"; done
  printf 'git -C \\"%s\\" push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-gitcuq66.json"
# Reviewer PR #68: đọc lại theo thư mục thật cd tới mọi đường, mỗi thành phần một lần stat (-P và -L); một cd dài `a/..`
# (100 cặp: ~100000 thành phần mà tổng độ dài dưới BYTE_MAX) rồi 289 `cd ..` nối dồn (strace: gấp ~10 lần bản cũ, Git Bash stat đắt). Trần
# PART_MAX: hỏi trước khi cd. Chỉ một cd 300 cặp: phần gom thư mục (có từ trước) bậc hai theo độ dài, 3 cd 1000 cặp mất
# ~13,5 giây với bash 3.2 ở UTF-8 cả trên bản cũ (4.3 của docs/viec-can-lam.md).
mkdir -p "$tmp/dz/a"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$tmp/dz"
  printf 'cd %s; ' "$(printf 'a/..%.0s' $(seq 100))"
  for _ in $(seq 289); do printf '%s' 'cd ..; '; done
  printf 'cd \\"%s\\" && git push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-dotparts.json"
# Một cd có từ dài với nhiều `\ ` (4000 `a\ b/..`, 28 KB): expand_dir thay `\ ` bằng ${d//\\ / }, bash 3.2 ở UTF-8 mất
# ~22 giây (reviewer PR #69), quá timeout. Từ dài thì thay bằng awk.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"cd ' "$work"
  for _ in $(seq 4000); do printf '%s' 'a\\ b/..'; done
  printf '; cd \\"%s\\" && git push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-bscd.json"
# Một cd có từ trong nháy dài ~180 KB (26000 `a b/../` rồi `main repo`): ${d#\"} … bỏ nháy trên từ dài chậm bậc hai,
# 9,4 giây với bash 5 và 12,4 giây với bash 3.2 ở UTF-8 (reviewer PR #70), quá timeout. cd thật tới repo ở nhánh chính
# (có thư mục `a b`), nên phải hỏi kịp.
mkdir -p "$tmp/a b"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"cd \\"' "$tmp"
  for _ in $(seq 26000); do printf '%s' 'a b/../'; done
  printf 'main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-qword.json"
# Lệnh push dài ~490 KB (70000 `a b/../` trong nháy rồi `main repo`): mọi bước đã tuyến tính nhưng tổng vẫn ~14 giây với
# bash 3.2 ở UTF-8 (reviewer PR #71), quá timeout. Trần PUSH_CMD_MAX: lệnh có push dài hơn thì hỏi ngay. Nay trên RAW_MAX
# nên trần đó hỏi trước; đường PUSH_CMD_MAX đã có long-colon (ASCII) và long-qwordu (wc) phủ, dưới RAW_MAX.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"cd \\"' "$tmp"
  for _ in $(seq 70000); do printf '%s' 'a b/../'; done
  printf 'main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-qword490.json"
# Lệnh ~4 MB (`echo hello world; `×230000) rồi `git -C <repo ở main> push`: PUSH_CMD_MAX chỉ chặn phần sau cổng push,
# tiền xử lý (đọc JSON, các dạng nối dòng, rule grep) vẫn chạy trên cả lệnh: 2 MB mất 14,8 giây với bash 3.2 ở UTF-8,
# 4 MB 4,3–6 giây với bash 5, quá timeout thì push lên main chạy không hỏi (4.3). Trần RAW_MAX trên input thô, trước mọi
# bước đọc. Kiểm riêng với trần 3 giây (Git Bash đọc 4 MB chậm hơn). Sinh bằng awk: vòng printf của bash chậm trên Git Bash.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$tmp"
  awk 'BEGIN { for (i = 0; i < 230000; i++) printf "echo hello world; " }'
  printf 'git -C \\"%s\\" push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-raw4m.json"
# Lệnh ~300 KB không có hành động nguy (`echo hello world; `×17000): trên trần RAW_MAX thì hỏi luôn (hỏi thừa có chủ ý:
# không đọc kịp thì không biết lệnh có gì).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  awk 'BEGIN { for (i = 0; i < 17000; i++) printf "echo hello world; " }'
  printf 'true","description":"test"}}\n'
} > "$tmp/long-raw300k.json"
# Nhánh đếm byte của RAW_MAX (reviewer PR #85): 100000 `ệ` (3 byte) là ~100 K ký tự nhưng ~300 KB, ${#input} dưới trần
# mà số byte trên trần: phải hỏi qua wc.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo ' "$work"
  awk 'BEGIN { for (i = 0; i < 100000; i++) printf "\341\273\207" }'
  printf '","description":"test"}}\n'
} > "$tmp/long-raw300ku.json"
# `bash -o ` lặp 23000 lần (~184 KB) rồi cd vào repo ở main: mẫu thân -c (SHC) khớp chuỗi option `-o <chữ>` nối nhau rồi
# hỏng ở cuối, grep ở locale UTF-8 thử lại từ mọi vị trí (bậc hai, quá 40 giây; reviewer PR #62 lần 8). Locale C dùng DFA.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$tmp"
  for _ in $(seq 23000); do printf '%s' 'bash -o '; done
  printf '&& cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-basho.json"
# Như long-basho nhưng có một ký tự ngoài ASCII (`é ` ở đầu): dạng có byte ≥ 0x80 vẫn chạy grep SHC ở locale UTF-8 (để
# khớp khoảng trắng Unicode của PowerShell), bậc hai: 96 KB mất 17 giây với bash 5, quá timeout thì push lên main chạy
# không hỏi (reviewer PR #85).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"\303\251 ' "$tmp"
  for _ in $(seq 23000); do printf '%s' 'bash -o '; done
  printf '&& cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-bashou.json"
# Force-push sau `-c user.name="\"a b\""` chỉ dạng dq2 bắt được, và dq2 chỉ dựng khi $src không quá 65536 ký tự. Lệnh
# ~55 KB có en dash (dạng un khác lệnh gốc) và một thân bash -c ~7 KB: lần giải thân thứ hai trên un nối lại bản chép
# của thân vào $src, đẩy $src qua trần nên dq2 bị bỏ và lệnh được cho qua, trong khi main vẫn hỏi (reviewer PR #87).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \\"' "$work"
  awk 'BEGIN { for (i = 0; i < 48000; i++) printf "a" }'
  printf '\\"; echo x\342\200\223y; bash -c '"'"'echo '
  awk 'BEGIN { for (i = 0; i < 7000; i++) printf "x" }'
  printf ' push'"'"'; git -c user.name=\\"\\\\\\"a b\\\\\\"\\" \\"push\\" -f origin feat/x","description":"test"}}\n'
} > "$tmp/long-dq2un.json"
# Chuỗi nối dòng thường dài (5 đoạn × 165 dòng `x×90 \` và một dòng `$(true) \`) rồi `git -C "x y" pu``sh -f` ở dòng
# riêng (~77 KB): dz, dz2 chỉ có 5 dòng `$(true)` nên dzq dựng và hỏi; chép chuỗi gộp vào cùng $dzp thì $dzp quá trần
# 65536, dzq bị bỏ, push được cho qua (reviewer PR #89).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \\\\\\n' "$work"
  awk 'BEGIN { x = sprintf("%90s", ""); gsub(/ /, "x", x)
    for (k = 0; k < 5; k++) { for (i = 0; i < 165; i++) printf "%s \\\\\\n", x; printf "$(true) \\\\\\n" } }'
  printf 'x\\ngit -C \\"x y\\" pu``sh -f origin feat/x","description":"test"}}\n'
} > "$tmp/long-dzcap.json"
# 15 chuỗi nối khác nhau `echo `t` <i> a×3900 \` ⏎ `x` rồi `git -C "x y" \` ⏎ `pu``sh -f` (~59 KB): dzc, dzc2 mỗi dạng
# dưới trần 65536 của dzq, cộng lại thì quá; gọi dzq một lần cho cả hai thì bỏ dzq và push được cho qua (reviewer PR #89 lần 3).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  awk 'BEGIN { x = sprintf("%3900s", ""); gsub(/ /, "a", x)
    for (i = 0; i < 15; i++) printf "echo `t` %d %s \\\\\\nx\\n", i, x }'
  printf 'git -C \\"x y\\" \\\\\\npu``sh -f origin feat/x","description":"test"}}\n'
} > "$tmp/long-dzcjoin.json"
# Cùng lớp với long-basho cho mẫu cd: tiền tố gán biến của CDA (`x= ` lặp 66000 lần, ~198 KB) khớp tới cuối rồi hỏng ở
# mọi vị trí; một cặp nháy làm lượt từ ghép chạy thêm, ~19 giây ở UTF-8.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$tmp"
  for _ in $(seq 66000); do printf '%s' 'x= '; done
  printf '&& cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-xassign.json"
# Như long-xassign nhưng có một ký tự ngoài ASCII ở đâu đó (`echo é; `): vòng cd grep dạng có byte ≥ 0x80 ở locale
# UTF-8 (để khớp khoảng trắng Unicode của PowerShell), tiền tố gán biến của CDA bậc hai ở đó: 14 giây với bash 5, 18 với
# bash 3.2, quá timeout thì push lên main chạy không hỏi (reviewer PR #86, 4.3).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \303\251; ' "$tmp"
  for _ in $(seq 60000); do printf '%s' 'x= '; done
  printf '&& cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-xassignu.json"
# Như long-xassignu nhưng ký tự ngoài ASCII là ı hay ſ: grep -i ở UTF-8 gập chúng thành i, s nên vòng cd phải đọc dạng đó ở
# locale gốc, và tiền tố gán biến của CDA bậc hai ở đó: 15,6 giây với bash 5, quá timeout thì push lên main chạy không hỏi
# (reviewer PR 4.3 vòng cd).
for c in 'i:\304\261' 's:\305\277'; do
  {
    printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo '"${c#*:}"'; ' "$tmp"
    for _ in $(seq 60000); do printf '%s' 'x= '; done
    printf '&& cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
  } > "$tmp/long-xassign${c%%:*}.json"
done
# Dưới SHU_MAX nhưng gán có nháy (`x='' `) và nối dòng: grep vòng cd ở locale gốc bậc hai nặng hơn `x= ` nhiều lần,
# `echo "ı" \` ⏎ `x='' `×1600 `\` ⏎ `x='' `×1600 rồi cd và push (~16 KB) mất 12 giây với bash 5, quá timeout (reviewer 4.3).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \\"\304\261\\" \\\\\\n' "$tmp"
  for _ in $(seq 1600); do printf '%s' "x='' "; done
  printf '\\\\\\n'
  for _ in $(seq 1600); do printf '%s' "x='' "; done
  printf '&& cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-xassigniq.json"
# Dưới 4096 ký tự nhưng giá trị gán dày ı hay ſ (`x=` + ı×20): mỗi lượt grep vòng cd ở locale gốc ~0,3 giây trên 4 K ký tự,
# 5 lượt cộng dạng che `\"` thì quá 10 giây với bash 3.2, push lên main chạy không hỏi (main cũng vậy; reviewer 4.3 lần 3).
for c in "i:Bash:$(printf '\304\261')" "s:Bash:$(printf '\305\277')" "p:PowerShell:$(printf '\304\261')"; do
  n="${c%%:*}"; r="${c#*:}"; t="${r%%:*}"; ch="${r#*:}"
  un="x="; for _ in $(seq 20); do un="$un$ch"; done; un="$un "
  {
    printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"%s","tool_input":{"command":"' "$tmp" "$t"
    printf '%s' 'echo \"\\\"'"$ch"'\" '
    if [ "$t" = Bash ]; then printf '%s' '\\\n'; else printf '%s' '`\n'; fi
    for _ in $(seq 173); do printf '%s' "$un"; done
    if [ "$t" = Bash ]; then printf '%s' '&& cd \"main repo\" && git push origin HEAD'
    else printf '%s' '; Set-Location \"main repo\"; git push origin HEAD'; fi
    printf '","description":"test"}}\n'
  } > "$tmp/long-cdu$n.json"
done
# Nháy kép không đóng trên dòng của nó (`true \`⏎`cd "` + `a`×190000 + ⏎`"`) rồi cd vào repo ở main: mẫu cd ở locale UTF-8
# thử lại từ mọi `a` (bậc hai, ~27 giây với bash 5 trên main), quá timeout. Locale C: ~3 giây.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"true \\\\\\ncd \\"' "$tmp"
  for _ in $(seq 19000); do printf '%s' 'aaaaaaaaaa'; done
  printf '\\n\\" ; cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-uquote.json"
# Reviewer PR #76: một `\"` trong nháy kép làm vòng cd đọc thêm dạng che (lex_awk, dm = 1); hai ca trên kèm `echo "\""`
# từng quá 10 giây với bash 3.2 (main ~7 giây).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \\"\\\\\\"\\"; true \\\\\\ncd \\"' "$tmp"
  for _ in $(seq 18900); do printf '%s' 'aaaaaaaaaa'; done
  printf '\\n\\" ; cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-uquoteq.json"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \\"\\\\\\"\\"; true \\\\\\n' "$tmp"
  for _ in $(seq 65000); do printf '%s' 'x= '; done
  printf '&& cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-xassignq.json"
# Reviewer PR #76 lần 3: DQM_MAX đếm ký tự thì `ệ`×56000 (168 KB, 56000 ký tự) vẫn đi dạng che, grep ở locale UTF-8 bậc
# hai: ~10,7 giây với bash 3.2 (main ~7,8). Nay đếm cận byte (4 byte mỗi ký tự khi có ký tự ngoài ASCII).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \\"\\\\\\"\\"; true \\\\\\ncd \\"' "$tmp"
  for _ in $(seq 5600); do printf '\341\273\207\341\273\207\341\273\207\341\273\207\341\273\207\341\273\207\341\273\207\341\273\207\341\273\207\341\273\207'; done
  printf '\\n\\" ; cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-uquoteqe.json"
# Reviewer PR #76 lần 5: chi phí lượt che theo số cd chứ không theo byte: 230 `cd /nx" "…` (60 đoạn) sau `echo "\""`, chỉ
# 43 KB, từng quá 10 giây với bash 3.2 (main ~7,8). Lượt che có trần số cd riêng (DQM_CD), quá thì hỏi.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \\"\\\\\\"\\"; ' "$tmp"
  for _ in $(seq 230); do
    printf 'cd /nx'
    for _ in $(seq 60); do printf '\\" \\"'; done
    printf '; '
  done
  printf 'cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-cddq.json"
# Phần gom thư mục nối mỗi cd vào đường trước (cur), tổng độ dài bậc hai theo số cd: 3 cd `a/..`×1000 rồi 289 `cd ..`
# là ~3,5 MB mỗi cách đọc, ~13,5 giây với bash 3.2 và 5 ở UTF-8 (verifier PR #68), quá timeout. Trần BYTE_MAX.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$tmp/dz"
  ap="$(printf 'a/..%.0s' $(seq 1000))"
  for _ in 1 2 3; do printf 'cd %s; ' "$ap"; done
  for _ in $(seq 289); do printf '%s' 'cd ..; '; done
  printf 'cd \\"%s\\" && git push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-dotchain.json"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"cd ' "$work"
  w4="$(for _ in $(seq 100); do printf '\341\273\207'; done)"
  for _ in 1 2 3 4; do printf '%s/../' "$w4"; done
  printf '; '
  for _ in $(seq 289); do printf '%s' 'cd ..; '; done
  printf 'cd \\"%s\\" && git push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-dotchain4.json"
# Thư mục tên có nháy kép (`"main repo"`) ở nhánh chính, không có `main repo` cạnh nó: resolve_dir bỏ nháy lần nữa trên
# đường đã đọc theo bash (unquote_word) nên đọc thành `main repo` (không có) và cho qua (verifier PR #71). Ba cách viết.
# NTFS không cho `"` trong tên: không tạo được thư mục thì bỏ ca (trên Windows lỗ này cũng không có).
qd="$tmp/qd"
if mkdir -p "$qd/\"main repo\"" 2>/dev/null && [ -d "$qd/\"main repo\"" ]; then
  new_repo "$qd/\"main repo\"" main
  # Cả `git -C <từ> push` (reviewer PR #73): regex push không hiểu `\"` trong nháy kép của giá trị option, và vòng -C bỏ
  # cách đọc theo bash khi nó trùng chữ cách đọc cũ (cách cũ còn bị bỏ nháy lần nữa trong resolve_dir).
  for t in 'cd %s && git push origin HEAD' 'git -C %s push origin HEAD' 'git -C %s \\"push\\" origin HEAD'; do
    for w in '\"\\\"main repo\\\"\"' "'\\\"main repo\\\"'" '\\\"main\\ repo\\\"'; do
      # shellcheck disable=SC2059  # t là mẫu lệnh có %s
      c="$(printf "$t" "$w")"
      printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"%s","description":"test"}}\n' "$qd" "$c" > "$tmp/qdname.json"
      for mode in $modes; do
        case "$(KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/qdname.json")" in
          *'"permissionDecision":"ask"'*) ok ;;
          *) bad "guard phải hỏi push tới thư mục tên có nháy kép ở nhánh main [$mode]: $c" ;;
        esac
      done
    done
  done
fi
# Nháy kép trong nháy đơn có \" (`echo 'cd "x\"'`) không được nuốt cd thật phía sau: đọc `\"` là escape chỉ ở lượt
# riêng (ARG_BSQE), lượt từ ghép cũ (ARG_BSQ đóng nháy ở `\"`) vẫn bắt `cd "<tmp>/a b"/../main\ repo` (reviewer PR #73).
printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo '"'"'cd \\"x\\\\\\"'"'"'; cd \\"%s/a b\\"/../main\\\\ repo && git push origin HEAD","description":"test"}}\n' "$tmp" "$tmp" > "$tmp/qdswallow.json"
for mode in $modes; do
  case "$(KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/qdswallow.json")" in
    *'"permissionDecision":"ask"'*) ok ;;
    *) bad "guard phải hỏi: nháy kép có \\\" trong nháy đơn không được nuốt cd tới repo ở main [$mode]" ;;
  esac
done
# Bản đối xứng nháy kép (4.3): trong nháy kép `\"` không đóng nháy, nên `cd q` trong chuỗi `"x\" cd q"` không là lệnh; các
# lượt đọc (ARG_BSQ đóng nháy ở `\"`, ARG_BSQE ghép nhầm `"` thứ hai) đều nuốt cd thật phía sau vào từ `q"; cd "<tmp>/a`.
for t in 'main\\ repo' '\"main repo\"'; do
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \\"x\\\\\\" cd q\\"; cd \\"%s/a b\\"/../%s && git push origin HEAD","description":"test"}}\n' "$tmp" "$tmp" "$t" > "$tmp/qdswallow2.json"
  for mode in $modes; do
    case "$(KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/qdswallow2.json")" in
      *'"permissionDecision":"ask"'*) ok ;;
      *) bad "guard phải hỏi: chuỗi nháy kép có \\\" không được nuốt cd tới repo ở main [$mode]: $(cat "$tmp/qdswallow2.json")" ;;
    esac
  done
done
# Reviewer PR #76 lần 4: dạng che (awk với dm = 1) chạy cả khi đã chắc hỏi (thư mục của phiên ở main, quá PUSH_CMD_MAX),
# lệnh ~440 KB có `\"` ngoài nháy kép từng quá 10 giây với bash 3.2 (main ~7,7). awk bọc ghi lại lần chạy dạng che.
mkdir -p "$tmp/dmawk"
realawk="$(command -v awk)"
printf '#!/bin/sh\ncase "$*" in *"dm = 1"*) echo x >> "%s/dmawk.log" ;; esac\nexec "%s" "$@"\n' "$tmp" "$realawk" > "$tmp/dmawk/awk"
chmod +x "$tmp/dmawk/awk"
printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \\\\\\"x\\\\\\"; git push origin HEAD","description":"test"}}\n' "$on_main" > "$tmp/dmskip.json"
# Chỉ hỏi vì DQM_MAX khi dạng che thật sự che `\"` trong nháy kép: lex_awk còn đổi `$` trong nháy đơn, bỏ comment, nên
# `\"` ngoài nháy kép kèm `'$y'` trong lệnh dài trên nhánh feature từng bị hỏi thừa.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \\\\\\"x\\\\\\" '"'"'$y'"'"' ' "$work"
  for _ in $(seq 3500); do printf '%s' 'a a a a a a a a a a '; done
  printf '; git push origin feat/x # note","description":"test"}}\n'
} > "$tmp/dmnoask.json"
for mode in $modes; do
  rm -f "$tmp/dmawk.log"
  out="$(PATH="$tmp/dmawk:$PATH" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/dmskip.json" 2>/dev/null)"
  case "$out" in
    *'"ask"'*) if [ -s "$tmp/dmawk.log" ]; then bad "guard không được chạy dạng che khi đã chắc hỏi [$mode]"; else ok; fi ;;
    *) bad "guard phải hỏi push ở repo nhánh main [$mode] → [$out]" ;;
  esac
  case "$(KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/dmnoask.json")" in
    *'"ask"'*) bad "guard hỏi thừa: \\\" ngoài nháy kép trong lệnh dài trên nhánh feature [$mode]" ;;
    *) ok ;;
  esac
done
# Ca trên phải cho qua, mà runner Windows chậm từng chạm ngân sách 6 giây nên hỏi (CI PR #184): lex_awk đọc từng ký tự, ~8
# lượt trên cả 70 KB. Từ thường nằm giữa hai từ thường không đổi trạng thái nháy và không thể là từ xé, nên lex_awk không
# cần đọc chúng. awk bọc đếm byte lex_awk nhận. Bỏ qua trên Git Bash như các test đếm việc khác.
if [ -z "$win" ]; then
  mkdir -p "$tmp/lexawk"
  printf '#!/bin/sh\ncase "$*" in *"hh <= nh"*) echo x >> "%s/lexawk.n"; tee -a "%s/lexawk.log" | "%s" "$@"; exit ;; esac\nexec "%s" "$@"\n' \
    "$tmp" "$tmp" "$realawk" "$realawk" > "$tmp/lexawk/awk"
  chmod +x "$tmp/lexawk/awk"
  for mode in $modes; do
    : > "$tmp/lexawk.log"
    : > "$tmp/lexawk.n"
    out="$(PATH="$tmp/lexawk:$PATH" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/dmnoask.json" 2>/dev/null)"
    n1="$(($(wc -c < "$tmp/lexawk.log")))"
    n2="$(($(wc -l < "$tmp/lexawk.n")))"
    assert "lệnh 70 KB chữ thường: cho qua khi đếm việc [$mode] → [$out]" [ -z "$out" ]
    assert "lệnh 70 KB chữ thường: lex_awk có chạy [$mode] → $n2 lượt" [ "$n2" -ge 1 ]
    assert "lệnh 70 KB chữ thường: lex_awk không đọc lại chữ thường [$mode] → $n1 byte, $n2 lượt" [ "$n1" -le 8192 ]
  done
fi
# Bỏ chữ thường trước lex_awk không được làm lọt từ xé, tên lệnh do mở rộng sinh ra, here-doc, nháy hay comment nằm giữa
# hai đoạn chữ dài (trên 4 KB).
lw="$(printf 'chữ thường x %.0s' $(seq 400))"
for mode in $modes; do
  expect_guard ask "echo $lw; c\$()d '$on_main' && echo $lw && git push origin HEAD"
  expect_guard ask "echo $lw '\`'; c\`:\`d '$on_main' && git push origin HEAD; echo $lw"
  expect_guard ask "echo \"$lw \\\" cd q\"; cd '$on_main' && git push origin HEAD; echo $lw"
  expect_guard ask "echo $lw; if true; then \$X '$on_main'; fi; git push origin HEAD; echo $lw"
  expect_guard ask "cat << E${nl}$lw don't \` $lw${nl}E${nl}c\`\`d '$on_main' && git push origin HEAD"
  expect_guard ask "echo a # $lw ' \` $lw${nl}c\$X''d '$on_main' && git push origin HEAD"
  expect_guard ask "echo $lw c\\${nl}d; \$'\\x63'd '$on_main' && git push origin HEAD; echo $lw"
  # Từ thường sát một từ không thường phải được giữ (reviewer PR #184): `command` trước $X, dấu phân cách sau `<<` ở cuối
  # dòng, dấu phân cách rồi `-`; bỏ nhầm thì $X nằm trong thân here-doc hay không còn ở vị trí lệnh.
  expect_guard ask "echo $lw; A=1 command \$X '$on_main' && git push origin HEAD"
  expect_guard ask "cat << E${nl}$lw don't $lw${nl}E${nl}\$X '$on_main' && git push origin HEAD"
  expect_guard ask "cat << E - $lw${nl}$lw don't $lw${nl}E${nl}\$X '$on_main' && git push origin HEAD"
  # Đường tắt của dạng che `\"`: bản đã bỏ chữ thường vẫn phải thấy `\"` trong nháy kép.
  expect_guard ask "echo $lw \"x\\\" cd q\"; cd \"$tmp/a b\"/../main\\ repo && git push origin HEAD"
  expect_guard allow "echo $lw '\$y' \"\$x\" $lw; git push origin HEAD"
done
# Dạng viết thường gặp (review toàn bộ code 24/12): guard từng chỉ nhận một cách viết của mỗi luật. Chạy ở một mode: bộ đọc
# JSON không đổi cách so mẫu, và mỗi ca tốn một lần gọi guard.
mode=auto
# Lệnh bắt đầu bằng `/` không đưa qua khối trên: MSYS đổi tham số đó thành đường Windows.
[ -n "$win" ] || expect_guard ask "/bin/rm -rf ~"
# Dấu nối lệnh nằm trong nháy (`MSG="a & b" npm run release`) không được cắt đôi lệnh khi lọc đoạn (reviewer PR #189).
while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c"; done <<'EOF'
DATABASE_URL="postgres://h/db?a=1&b=2" ./deploy.sh
URL='https://x/?a=1&b=2' ./deploy.sh prod
MSG="build & ship" npm run release
MSG="build & ship" npx wrangler deploy
A='say "' MSG="it's a & b; c" npm run release
X="a | b" npx lerna publish
X="a | b" gcloud projects delete x
npm --prefix "R & D/app" run deploy
docker --context "R & D" volume rm pg
pulumi --cwd "R & D" destroy
aws --profile "R & D" s3 rm s3://x --recursive
supabase --workdir "R & D" db reset
gh -H "Accept: a;b" api -X DELETE /repos/x/y
MONGOSH app --eval "db.dropDatabase()"
echo flushall | REDIS-CLI
git push -uf origin feat/x
git push -fu origin feat/x
git push -qf
git push -vd origin feat/x
git push --force-with-lease=feat/x:abc123 origin feat/x
git push --force-with-lease="$BR" origin "$BR"
git push origin feat/x --force>/dev/null
git push origin main>/dev/null 2>&1
git push origin HEAD:main>push.log
git push --all origin
git push --mirror
git push --force-if-includes origin feat/x
git push origin -d feat/x
git push origin master
git push origin HEAD:trunk
git push origin production
git push origin release
git.exe push -f origin feat/x
git checkout main && git merge feat/x && git push
git checkout main && git merge --no-ff feat/x && git push origin HEAD
git switch master && git push
git checkout -q main; git pull; git push
git checkout "main" && git push
git checkout -B main feat/x && git push
git branch -M main && git push -u origin HEAD
bash -c 'git checkout main && git push'
git checkout -b x && git checkout main && git push
rm -r --force ~
rm --recursive --force ~
rm -rf ~>/dev/null
sudo -E rm -rf ~
sudo -n rm -rf /
sudo -u root rm -rf /
timeout 60 rm -rf ~
timeout -k 5 1m rm -rf ~
FOO=1 rm -rf ~
FOO="a b" rm -rf ~
env FOO=1 rm -rf ~
command rm -rf ~
nice -n 10 rm -rf ~
! rm -rf ~
if ! rm -rf ~; then echo x; fi
true; /bin/rm -rf ~
sudo /usr/bin/rm -rf /
rm -rf ../..
rm -rf ../../*
rm -rf $PWD
rm -rf "$PWD"
rm -rf "$PWD"/*
rm -rf "$(pwd)"
rm -rf "$CLAUDE_PROJECT_DIR"
rm -rf .git
rm -rf ./.git/
rm -rf /home
rm -rf /home/user
rm -rf /home/user/*
rm -rf /etc
rm -rf /usr/local
rm -rf /data
rm -rf /srv/data
rm -rf ~/Documents
rm -rf $HOME/projects
find . -delete
find ~ -delete
find . -type f -delete
find . -mindepth 1 -delete
find / -exec rm -rf {} +
CI=1 npm run deploy
NODE_ENV=production npm run deploy
npm run deploy>log
npm run deploy:prod
npm --prefix app run deploy
pnpm --filter web deploy
pnpm deploy
yarn deploy
bun run deploy
make deploy
make -C infra deploy
make deploy-prod
./deploy.sh
bash scripts/deploy.sh prod
wrangler deploy
npx wrangler deploy
pnpm dlx wrangler deploy
npx -y wrangler@latest deploy
firebase deploy --only hosting
serverless deploy
cdk deploy --all
cdk destroy
npx cdk deploy
pulumi up --yes
pulumi destroy
tofu apply
terragrunt apply
gcloud run deploy web --image x
sam deploy
supabase functions deploy hello
netlify deploy --prod
netlify deploy -p
vercel --prod
vercel --target=production
vercel promote https://x.vercel.app
fly deploy
flyctl deploy
railway up
terraform destroy
kubectl replace -f x.yaml
kubectl rollout restart deployment/web
kubectl scale deployment/web --replicas=0
kubectl drain node-1
helm install web ./chart
helm uninstall web
helm delete web
helm rollback web 1
pnpm publish
yarn publish
yarn npm publish
bun publish
cargo publish
npm unpublish x@1.0.0
npm run release
npx changeset publish
npx lerna publish
poetry publish --build
uv publish
gem push x-1.0.gem
npx vsce publish
mvn deploy
mvn -B clean deploy
goreleaser release
twine upload dist/*
docker push x/y:1
docker image push x/y:1
docker compose push
docker buildx build --push -t x/y .
podman push x/y
gh release create v1
gh release delete v1 --yes
gh repo delete o/r --yes
gh api -X PUT repos/o/r/pulls/12/merge
gh api repos/o/r/pulls/12/merge -X PUT -f merge_method=squash
gh api --method PUT /repos/o/r/pulls/12/merge
gh api --method=PUT repos/o/r/pulls/12/merge
gh api -X PATCH repos/o/r/git/refs/heads/main -F force=true
gh api -X DELETE repos/o/r
gh api -XDELETE repos/o/r/git/refs/heads/x
gh api -X POST repos/o/r/merges -f base=main -f head=x
glab mr merge 5
dropdb prod
PGPASSWORD=x dropdb prod
sudo -u postgres dropdb prod
mysql -e "DROP TABLE users"
mariadb -e "drop database x"
sqlite3 a.db "DROP TABLE users"
psql -c "DROP SCHEMA public CASCADE"
psql -c "TRUNCATE users"
psql -c "DELETE FROM users"
echo "DROP TABLE users;" | psql
docker exec db psql -c "DROP TABLE users"
npx prisma migrate reset
npx prisma db push --force-reset
npx prisma db push --accept-data-loss
rails db:drop
rake db:reset
rails db:migrate:reset
php artisan migrate:fresh
python manage.py flush
supabase db reset
redis-cli FLUSHALL
redis-cli -h x flushdb
mongosh --eval "db.dropDatabase()"
docker compose down -v
docker-compose down --volumes
docker volume rm pgdata
docker volume prune -f
docker system prune -a --volumes
aws s3 rm s3://b --recursive
aws s3 rb s3://b --force
git checkout main 2>/dev/null && git push
git checkout main 2>&1 | tail -1 && git push
git checkout main 2>&1 | tail -1; git merge feat/x 2>&1 | tail -3; git push 2>&1 | tail -3
git switch main 2>/dev/null; git push
git checkout main 1>/dev/null && git push
bash -c 'git checkout main 2>/dev/null && git push'
git checkout -t origin/main && git push
git checkout --track origin/main && git push
git checkout main -- && git push
git checkout -bmain && git push
git switch --create=main && git push
git checkout main && git checkout -b x && git checkout - && git push
git push origin HEAD:heads/main
git push --prune origin
rm -rf "$HOME"/projects
bash -x deploy.sh
bash "scripts/deploy.sh" prod
source ./deploy.sh
python -u scripts/deploy.py
npx tsx scripts/deploy.ts
./bin/deploy prod
netlify deploy -dp
gh api "repos/o/r/pulls/1/merge?x=1&y=2" --method PUT
npm run -s deploy
npm run -w web deploy
yarn workspace web deploy
npx turbo run deploy
pnpm wrangler deploy
npx firebase-tools deploy
pnpm changeset publish
./gradlew :app:publish
docker buildx build --push=true .
vercel remove x
npx wrangler delete
gcloud sql instances delete x
aws s3 sync . s3://b --delete
podman volume rm x
npx prisma@5 migrate reset
npx prisma --schema x migrate reset
echo FLUSHALL | redis-cli
git checkout main && git merge feat/x -m "Merge #12" && git push
git checkout main && git merge --squash feat/x && git commit -m "feat: x, closes #12" && git push
git checkout main && echo "# xong" && git push
bash -c "wrangler deploy"
bash -lc 'npm run release'
docker exec web sh -c "npm run release"
timeout 60 bash -c "npm run release"
sudo -u app bash -c "wrangler deploy"
ssh host "wrangler deploy"
ssh -p 22 host './deploy.sh'
su app -c "wrangler deploy"
pwsh -Command "wrangler deploy"
cmd /c "npm run release"
concurrently "npm run release" "ls"
"./deploy.sh" prod
"$DIR/deploy.sh"
"${ROOT}/scripts/deploy.sh" prod
"$(dirname "$0")/deploy.sh"
node scripts/deploy.cjs
kubectl exec p -- sh -c "./deploy.sh prod"
pwsh -NoProfile -Command "./deploy.sh prod"
npm exec -c "./deploy.sh prod"
out=$(ssh h "wrangler deploy")
out=$(ssh h "./deploy.sh prod")
bash -ce "wrangler deploy"
bash -c -- "npm run release"
EOF
# Nhiều dòng: SQL ở heredoc hay chuỗi nhiều dòng; chuyển nhánh ở dòng trước.
expect_guard ask $'psql prod <<\'SQL\'\nDROP TABLE users;\nSQL'
expect_guard ask $'psql -c "\nDROP TABLE users;\n"'
expect_guard ask $'git checkout main\ngit merge feat/x\ngit push'
expect_guard ask $'git push \\\n  --force-with-lease="$BR" \\\n  origin "$BR"'
expect_guard ask $'git checkout main 2>&1\ngit merge x\ngit push'
expect_guard ask $'git checkout main # ghi chú\ngit push'
expect_guard ask $'gh api graphql -f query=\'\nmutation {\n  mergePullRequest(input: {pullRequestId: "x"}) { clientMutationId }\n}\''
expect_guard ask $'git checkout main && git merge -m "x\n\ncloses #12" feat/x && git push'
expect_guard allow $'cat > .gitignore <<EOF\nbuild/deploy\n/deploy\nEOF'
expect_guard allow $'cat > a.json <<EOF\n[\n  "scripts/deploy.sh",\n  "x"\n]\nEOF'
# Tệp tên giống nhánh thì checkout nó không rời nhánh chính.
echo x > "$work/Makefile"
expect_guard ask "git checkout main && git checkout Makefile && git push"
expect_guard allow $'git add \\\n  scripts/deploy.sh \\\n  README.md'
expect_guard allow $'files=(\n  src/deploy.ts\n)'
# Lệnh thường ngày gần giống các dạng trên: không được hỏi.
# Tài liệu mà dòng nào cũng có từ khoá: các dạng đọc của lệnh lặp lại cùng dòng, trần của seg không được tính lặp.
expect_guard allow "cat > docs/x.md <<'EOF'
$(for i in $(seq 60); do printf -- '- Step %s: the docker image `app` is built with "build args" and the container starts on port 80%s after health check\n' "$i" "$i"; done)
EOF"
while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "$c"; done <<'EOF'
bash -lc 'rm -rf build && cmake -S . -B build'
bash -c "rm -rf dist && npm run build && cp -r out ."
cmd /c "rd /s /q dist && cd .."
powershell -c "Remove-Item -Recurse dist; Set-Location .."
ssh h "docker compose down && docker compose up -d -v"
bash -c "make build && ls deploy"
git push -u origin feat/x>/dev/null
git push -q origin feat/x
git push -nv origin feat/x
git push -o ci.skip origin feat/x
git push --follow-tags origin feat/x
git push --set-upstream origin feat/deploy-fix
git checkout main && git pull && git checkout -b feat/y && git push -u origin feat/y
git switch main && git pull && git switch -c feat/y && git push -u origin feat/y
git checkout main -- src/a.py && git push origin feat/x
git push origin feat/x && git checkout main
git checkout main && git pull
git checkout feat/x && git push origin feat/x
git stash push -m x
rm -rf dist
rm -rf ./dist/* build/
rm -rf /tmp/x
rm -rf /tmp/*
rm -rf ../old-build
rm -rf "$TMPDIR/x"
rm -rf "${OUT:?}/x"
rm -rf "${BUILD_DIR}/dist"
rm -rf "$(mktemp -d)/x"
find "${OUT}/x" -delete
rm -rf ~/.cache/pip/http
rm -rf /home/user/app/dist
rm -f .git/index.lock
rm -rf packages/a/node_modules
sudo rm -rf /var/cache/apt/archives
timeout 60 npm test
CI=1 npm test
FOO=1 rm -rf dist
find . -name '*.pyc' -delete
find . -type d -name __pycache__ -exec rm -rf {} +
find . -name '*.log' -mtime +7
npm run build
make build
make release
cat deploy.sh
bash -n scripts/deploy.sh
vim docs/deploy.md
wrangler dev
vercel deploy
netlify deploy
firebase emulators:start
cdk diff
pulumi preview
gcloud run services list
supabase start
supabase functions serve
docker compose up -d
docker compose down
docker volume ls
docker build -t x/y .
docker buildx build -t x/y .
helm list
helm template web ./chart
kubectl logs web-1
gh api repos/o/r/pulls/12
gh api repos/o/r/pulls/12/merge
gh api -X POST repos/o/r/issues/1/comments -f body=x
gh api -X POST repos/o/r/git/refs -f ref=refs/heads/x -f sha=abc
gh api -X PATCH repos/o/r/pulls/12 -f title=x
gh pr create --draft --title x
gh release list
gh repo view o/r
psql -c "SELECT * FROM users"
psql -c "select deleted from t"
sqlite3 a.db .tables
truncate -s 0 a.log
truncate -s 0 a.log; psql -c "select 1"
echo "drop table la gi"
redis-cli get x
aws s3 ls s3://b
aws s3 cp a s3://b/a
aws s3 rm s3://b/a
python manage.py migrate
rails db:migrate
npx prisma migrate dev
npx prisma db push
cargo build --release
npm version patch
poetry build
mvn -B test
goreleaser release --snapshot --clean
git checkout main && git pull && git checkout feat/y 2>/dev/null && git push -u origin feat/y
git checkout main && git pull && git checkout feat/v1.2 && git push origin feat/v1.2
git checkout main && git pull && git checkout -qb feat/y origin/main && git push -u origin feat/y
git checkout main && git pull && git checkout -bfeat/y && git push -u origin feat/y
git switch main && git switch --create=feat/y && git push -u origin feat/y
cat "scripts/deploy.sh"
git add "scripts/deploy.sh"
git diff -- "src/deploy.ts"
bash -n "scripts/deploy.sh"
shellcheck "scripts/deploy.sh"
npx vitest run "src/deploy.test.ts"
pytest "tests/deploy_test.py" -q
netlify dev -p 8888
npx netlify dev -p 3999
git commit -m "make the deploy script robust"
git commit -m "just publish the docs"
git commit -m "yarn release notes"
git commit -m "fix(sqlite3): delete from cache when expired"
echo "make sure to publish"
gcloud run services describe deploy
docker compose logs push
./gradlew publishToMavenLocal
git checkout main # xong thì git push
git commit -m 'guard hỏi `make deploy`'
gh pr create --draft --body 'Chạy `npm run deploy` sau merge'
EOF
bt_main="$tmp/btmain"
new_repo "$bt_main" main
# Lệnh nguy đứng sát backtick đóng: E không có backtick, nên guard đọc riêng thân `…` mà bash chạy (BTICK).
for mode in $modes; do
  while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c"; done <<'EOF'
echo "`npm run deploy`"
y=`rm -rf ~`
echo "it's `make deploy`"
echo "${x:-`make deploy`}"
echo $'a\'b' `make deploy`
echo "a `echo \`make deploy\``"
bash -c 'echo `make deploy`'
bash -c "echo \`make deploy\`"
ssh host 'echo `make deploy`'
ssh "$HOST" 'x=`make deploy`'
ssh -p 22 deploy@$H 'cd /srv && echo `make deploy`'
bash <<< 'x=`make deploy`'
echo 'x=`make deploy`' | bash
bash -c $'x=`make deploy`'
trap 'x=`make deploy`' EXIT
ssh h >out.log 2>&1 'x=`make deploy`'
echo 'x=`make deploy`' | sudo -E bash
echo "$(case a in a) echo "it's `make deploy` isn't";; esac)"
echo ${x:-a #b} `make deploy`
echo 'chưa đóng `make deploy`
EOF
  while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "$c"; done <<'EOF'
gh pr create --body 'Chạy `make deploy`'
echo ok # `make deploy`
echo "$(date)" 'it `make deploy`' "`date`"
grep -c '`npm run deploy`' README.md
n=$((1<<4)); echo 'Chạy `npm run deploy`'
find . -name \*.md # rồi `npm run deploy`
EOF
  expect_guard ask $'# don\'t\necho `make deploy`'
  expect_guard ask $'cat <<\'E\'\nit\'s\nE\necho `make deploy`'
  expect_guard ask $'bash <<\'E\'\necho `make deploy`\nE'
  expect_guard ask $'echo "`cd app\nmake deploy`"'
  expect_guard ask $'# ghi chú \\\necho `make deploy`'
  expect_guard ask $'echo `make \\\n deploy`'
  expect_guard ask $'ssh h "$(cat <<\'EOF\'\nx=`make deploy`\nEOF\n)"'
  # Từ bash, source trên dòng mở heredoc mà không phải lệnh nhận heredoc.
  expect_guard allow $'bash scripts/check.sh && gh pr create --draft --body "$(cat <<\'EOF\'\nSau merge chạy `npm run deploy` nhé\nEOF\n)"'
  expect_guard allow $'source .venv/bin/activate && cat > README.md <<\'EOF\'\nChạy `npm run deploy` để lên\nEOF'
  expect_guard allow $'cat > docs/source/deploy.md <<\'EOF\'\nChạy `npm run deploy` để lên bản mới\nEOF'
  expect_guard allow $'case $x in a) echo;; esac\ngh pr create --draft --body \'Chạy `npm run deploy` sau\''
  # Thân backtick dài không được làm các trần theo độ dài của guard tắt sớm: push lên main và force-push từng lọt (reviewer).
  bt_a="$(printf 'a%.0s' $(seq 600))"
  expect_guard ask "echo \"\`ls $bt_a\`\"$nl>/dev/null cd $bt_main && git push"
  expect_guard ask "echo \"\`ls $bt_a\`\"; cd &>/dev/null $bt_main && git push"
  bt_a="$(printf 'a %.0s' $(seq 15000))"
  expect_guard ask "x=\`echo $bt_a\`${nl}git -c user.name=\"\\\"a b\\\"\" \"push\" -f"
done
mode=auto
# Đứng ở nhánh chính thì mọi push vẫn hỏi, kể cả sau khi chuyển nhánh.
expect_guard allow "git checkout -b x && git push -u origin x" "$on_main" # nới lỏng có chủ ý, 25/12
expect_guard ask "git checkout -b x; git push -u origin x" "$on_main"
# Không đọc được lệnh từ JSON (JSON cụt): so mẫu trên input thô, thà hỏi thừa.
for mode in $modes; do
  out="$(printf '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"git push --force origin x' |
    KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" 2>/dev/null)"
  case "$out" in *'"ask"'*) ok ;; *) bad "guard phải hỏi khi JSON cụt [$mode] → [$out]" ;; esac
done
mode=auto
# Thiếu HOME (container, service): từng chết vì `HOME: unbound variable`, và Claude Code cho lệnh chạy.
for c in 'cd ~/x && git push' 'git -C ~/r push' 'cd $HOME/x && git push' 'cd ~ && git push'; do
  out="$(bash_input "$c" "$work" | env -u HOME KIT_JSON_TOOL=auto "$hooks/guard-irreversible.sh" 2>/dev/null)"
  case "$out" in *'"ask"'*) ok ;; *) bad "guard phải hỏi khi không có HOME: $c → [$out]" ;; esac
done
out="$(bash_input 'cd sub/a:b && ls' "$work" | env -u HOME KIT_JSON_TOOL=auto "$hooks/guard-irreversible.sh" 2>&1)"
assert "không có HOME, lệnh thường: guard im lặng → [$out]" [ -z "$out" ]
# Thiếu công cụ hay lib.sh (cài dở): hỏi, không im lặng cho qua. PATH chỉ có các công cụ còn lại.
if [ -z "$win" ]; then
  for t in grep awk cat sed tr; do
    mkdir -p "$tmp/no-$t"
    for u in bash env dirname git jq python3 sleep wc grep awk cat sed tr; do
      [ "$u" = "$t" ] || { p="$(command -v "$u")" && ln -sf "$p" "$tmp/no-$t/$u"; }
    done
    out="$(bash_input 'git push --force origin x' "$work" | PATH="$tmp/no-$t" KIT_JSON_TOOL=auto "$hooks/guard-irreversible.sh" 2>/dev/null)"
    case "$out" in *'"ask"'*) ok ;; *) bad "guard phải hỏi khi máy thiếu $t → [$out]" ;; esac
  done
fi
mkdir -p "$tmp/nolib"
cp "$hooks/guard-irreversible.sh" "$tmp/nolib/"
out="$(bash_input 'git push --force origin x' "$work" | KIT_JSON_TOOL=auto "$tmp/nolib/guard-irreversible.sh" 2>/dev/null)"
case "$out" in *'"ask"'*) ok ;; *) bad "guard phải hỏi khi thiếu lib.sh → [$out]" ;; esac
# Quyết định của người dùng 25/12: merge vào nhánh chính ngay trên máy cũng hỏi (trừ --ff-only, --abort, --quit: chỉ cập nhật
# hay bỏ merge), và lệnh bỏ mọi thay đổi chưa commit của cả thư mục thì hỏi như git reset --hard. Bỏ từng tệp thì cho qua.
new_repo "$tmp/dec main" main
mkdir -p "$tmp/dec main/sub"
new_repo "$tmp/dec feat" feat/z
new_repo "$tmp/decb" feat/z
new_repo "$tmp/decb2" main
git -C "$tmp/dec main" branch feat/x
git -C "$tmp/dec main" branch feat/q
while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c" "$tmp/dec main"; done <<'EOF'
git merge feat/x
git merge --no-ff feat/x -m "gộp feat/x"
git fetch && git merge origin/feat/x
git merge --squash feat/x
git merge --continue
git merge origin/main
git -c user.name=x merge feat/x
git checkout feat/x && git checkout main && git merge feat/x
git checkout feat/x && git checkout - && git merge feat/x
cd . && git merge feat/x
cd sub/.. && git merge feat/x
timeout 60 git merge feat/x
GIT_EDITOR=true git merge feat/x
npm test && git merge feat/x
bash -c 'git merge feat/x'
(cd "../dec feat" && git log -1) && git merge feat/x
cd "../dec feat" && git log -1 && cd - && git merge feat/x
pushd "../dec feat" && popd && git merge feat/x
bash -c 'cd "../dec feat"' && git merge feat/x
bash -c 'true; cd "../dec feat"' && git merge feat/x
git -C "../dec feat" merge main && git merge feat/x
git -C "../dec feat" fetch && git merge feat/x
git -C "../dec feat" checkout -b feat/q && git merge feat/x
git -C "../dec feat" switch feat/z; git merge feat/x
cd "../dec feat" && git -C "../dec main" merge feat/x
cd "../dec feat" && cd "../dec main" && git merge feat/x
git checkout nope/x || git merge feat/x
npm test && cd "../dec feat"; git merge feat/x
test -d nodir && cd "../dec feat" ; git merge --no-ff feat/x
git switch feat/khongco; git merge feat/x
git switch feat/khongco && git merge feat/x
git checkout nosuch; git merge feat/x
git checkout -b feat/q; git merge feat/x
git checkout feat/q; git merge feat/x
npm test && git checkout feat/q; git merge feat/x
echo "da git checkout feat/q" && git merge feat/x
echo da git checkout feat/q && git merge feat/x
git commit -qm "bo git checkout feat/q" && git merge feat/x
git checkout src/gone.js && git merge feat/x
git checkout HEAD && git merge feat/x
git checkout -b main2 && git checkout main && git merge feat/x
GIT_DIR="../dec feat/.git" git checkout feat/q && git merge feat/x
git --git-dir="../dec feat/.git" --work-tree="../dec feat" checkout feat/q && git merge feat/x
git checkout feat/q && git branch -M main && git merge feat/x
git checkout feat/q && git co main && git merge feat/x
git checkout feat/q | cat && git merge feat/x
git checkout feat/q & git merge feat/x
git merge --ff-only --no-ff feat/x
git merge feat/x -m "sau git merge --abort x"
git merge feat/x # --ff-only không được nên merge thường
git merge --no-edit feat/x  # thay cho git merge --abort
cd ../decb2>/dev/null && git merge feat/x
cd ../decb2>&1 && git merge feat/x
git checkout feat/x && cd "../dec main" && git merge feat/x
echo "a; cd ../dec\ feat ; b" && git merge feat/x
echo 'a; cd .. ; b' && git merge feat/x
cd "../dec nope"; git merge feat/x
cd "../dec feat" && git merge main && cd "../dec main" && git merge feat/x
cd "../dec feat" && git checkout main && git merge feat/x
true # x; cd ../feat && git merge
git --git-dir="../dec main/.git" merge feat/x
EOF
while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c" "$tmp/dec feat"; done <<'EOF'
git checkout main && git merge feat/x
git switch main; git merge feat/x
git checkout main && git pull && git merge --no-ff feat/x
cd "../dec main" && git merge feat/x
git -C "../dec main" merge feat/x
git checkout -- .
git checkout .
git checkout HEAD -- .
git checkout main -- .
git checkout -- ./
git checkout -- "."
git checkout -- *
git checkout -- :/
git -C sub checkout -- .
git checkout -f
git checkout -f main
git checkout --force feat/x
git checkout -qf
git checkout -fq main
git checkout -- ./.
CI=1 git restore .
git switch --discard-changes feat/x
git switch -f feat/x
git restore .
git restore ./
git restore :/
git restore --source=HEAD~1 .
git restore --staged --worktree .
git restore -SW .
git stash clear
npm test; git stash clear
bash -c "git restore ."
EOF
while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "$c" "$tmp/dec main"; done <<'EOF'
git merge --ff-only origin/main
git fetch -q origin main && git merge --ff-only -q origin/main
git merge --abort
git merge --quit
git merge-base HEAD origin/feat
git merge-tree --write-tree origin/main feat/x
git merge --help
git log --merges
git pull
git checkout -b feat/y && git commit -m "merge x"
git checkout feat/x && git merge main
git switch feat/x && git merge --no-ff origin/main
git checkout -b feat/y && git merge feat/x
git fetch -q origin 2>/dev/null && git checkout feat/q && git pull && git merge main 2>&1 | tail -3
git checkout -b feat/y && git checkout feat/q && git checkout feat/y && git merge main
git merge --ff-only "origin/main"
cd "../dec feat" && git merge origin/main
cd "../dec feat" && git merge main; git status
cd "../dec feat" && git fetch origin && git merge main 2>&1 | tail -5
git -C "../dec feat" merge main
grep -rn "git merge" docs
grep -rn 'git merge feat/x' docs | head
gh pr create --title x --body "sau đó git merge main"
git branch --no-merged
EOF
while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "$c" "$tmp/dec feat"; done <<'EOF'
git merge main
git merge --no-ff origin/main -m "gộp main"
git checkout main && git merge --ff-only origin/main
git checkout main && git checkout -b feat/y && git merge feat/x
cd "$REPO" && git merge main
cd $(git rev-parse --show-toplevel) && git merge origin/main
git checkout -- src/app.js
git checkout HEAD -- ./src/app.js
git checkout -- .env.example
git checkout feat/x
git checkout -b feat/y
git restore src/app.js
git restore ./src
git restore --staged .
git restore -S .
git restore --staged src/app.js
git stash
git stash pop
git stash drop
git stash list
git switch feat/x
grep -r "stash clear" docs
grep -rn "git checkout ." docs
echo "đừng chạy git stash clear"
grep -rn 'git restore .' docs
EOF

# NỚI LỎNG có chủ ý (quyết định của người dùng 25/12), chỉ với tool Bash và khi đọc hiểu trọn cả lệnh: chữ trong nội dung commit,
# lệnh --dry-run, tạo nhánh mới từ nhánh chính rồi push nối bằng &&. Khối "phải hỏi" ở dưới canh các cách lách.
while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "$c" "$tmp/dec feat"; done <<'EOF'
git commit -m "docs: explain git push --force"
git commit -am "docs: rm -rf / is asked"
git commit -m 'chore: npm publish is manual'
git commit -q -m "x" -m "terraform destroy; kubectl delete ns"
git commit --message="docs: git reset --hard" && git push origin feat/z
git add -A && git commit -m "fix: ask on git push --force" && git push origin HEAD
git add -A && git commit -m "fix: git checkout main && git push" | tail -1
git -C "../dec feat" commit -m "npm run deploy"
git commit --amend -m "git merge main; git push origin main"
# ghi chú
npm publish --dry-run
npm publish --access public --dry-run
npm publish --dry-run --tag next
pnpm publish --dry-run
cargo publish --dry-run
git push --dry-run --force origin feat/z
git push --force --dry-run origin feat/z
git push -n origin main
git push --dry-run origin main
git clean -nfd
git clean -fd --dry-run
kubectl apply --dry-run=client -f k.yml
kubectl apply -f k.yml --dry-run=server
kubectl delete pod x --dry-run=client
helm upgrade app ./c --dry-run
helm uninstall app --dry-run
npx wrangler deploy --dry-run
npm test && npm publish --dry-run 2>&1 | tail -5
npm publish --dry-run &>/dev/null
npm publish --dry-run &>/dev/null; ls
pnpm publish --no-git-checks --access public --dry-run
cargo publish -p core --allow-dirty --dry-run
kubectl delete -n prod pod x --dry-run=client
kubectl apply -f k.yml --server-side --dry-run=server
kubectl create ns x --dry-run=client -o yaml
helm upgrade --install app ./c -f v.yml -n prod --dry-run
git push --dry-run --force-with-lease -u origin feat/z
git commit -m "costs $5, ${HOME} and $USER; git push --force"
EOF
expect_guard allow "git commit -m \"\$(cat <<'EOF'
docs: explain git push --force

- npm publish; rm -rf /
EOF
)\"" "$tmp/dec feat"
expect_guard allow "git add -A && git commit -q -m \"fix: git reset --hard

git push origin main\" && git push -u origin feat/z" "$tmp/dec feat"
# Comment không nằm trong ba nhóm được nới: vẫn hỏi như trước.
expect_guard ask "# git push --force
git status" "$tmp/dec feat"
while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "$c" "$tmp/dec main"; done <<'EOF'
git checkout -b feat/y && git push -u origin feat/y
git checkout -b feat/y && git add -A && git commit -m "x" && git push -u origin feat/y
git switch -c feat/y && git push
git switch -c feat/y && git add . && git commit -qm "y" | tail -2 && git push origin HEAD
git pull && git checkout -b feat/y && npm test && git push -u origin HEAD
git checkout -q -b feat/y origin/main && git push -u origin feat/y
git checkout -b feat/y && git merge feat/z
git checkout -b feat/y && ./scripts/check.sh && git push --set-upstream origin feat/y 2>&1 | tail -3
git checkout -b feat/y && npm test 2>&1 | tail -5 && git add -A && git commit -m "a || b" && git push -q -u origin HEAD
EOF
# Vẫn phải hỏi.
while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c" "$tmp/dec feat"; done <<'EOF'
git commit -m "x" && git push --force
git commit -m "x"; git push --force; echo "y"
echo "git commit -m "; git push --force; echo " z"
echo 'git commit -m '; git push --force; echo ' z'
git commit -m "x $(git push --force)"
git commit -m "x `git push --force`"
git commit -m x git push --force; git push --force
git commit -m "a\" ; git push --force ; echo \"" ; git push --force
git commit -m 'a\' ; git push --force ; echo 'b'
git commit -m "x" $(git push --force)
git commit -m "x" | bash -c 'git push --force'
git commit -m $'x\'; git push --force; echo \'y'
bash -c "git push --force" -m "git commit"
git commit -F <(git push --force) -m "x"
npm publish
npm publish --dry-run=false
npm publish --dry-run false
npm publish --dry-run --no-dry-run
npm publish --tag --dry-run
npm publish -- --dry-run
npm publish; echo --dry-run
npm publish # --dry-run
echo --dry-run && npm publish
npm publish "--dry-run x"
npm publish $X --dry-run
npm publish --dry-run && npm publish
yarn publish --dry-run
npm run deploy -- --dry-run
make deploy --dry-run=x
git push --force origin feat/z -- --dry-run
git push -o --dry-run --force origin feat/z
git push --force --dry-run --no-dry-run origin feat/z
git push --force --dry-run --no-dry origin feat/z
git push --dry-run && git push --force
git push --dry-run; git push --force
git push --dry-run --force $(git push --force)
git clean -fd -e --dry-run
git clean -fden
kubectl apply -f k.yml --dry-run=none
kubectl apply -f k.yml --dry-run
kubectl apply -f k.yml --dry-run=client --dry-run=none
terraform destroy --dry-run
helm upgrade app ./c --dry-run=false
bash -c "npm publish --dry-run; npm publish"
npm publish --dry-run | xargs npm publish
npm publish --dry-run --no-dry
npm publish --dry-run --no-dry-r
npm publish --dry-run --dry=false
npm publish --dry-run --DRY-RUN=0
npm publish --dry-run null
npm publish --dry-run --access
npm publish --access --dry-run
npm publish &>/dev/null --tag --dry-run
npm publish --tag &>log --dry-run
npm publish --tag&>log --dry-run
kubectl --cache-dir --dry-run=client delete pod x
kubectl delete pod x --cache-dir --dry-run=client
kubectl delete pod x -f --dry-run=client
helm uninstall app --kubeconfig --dry-run
git push --receive-pack --dry-run --force origin feat/z
git push --exec --dry-run --force origin feat/z
git push --repo --dry-run --force
git push --push-option --dry-run --force origin feat/z
git push --force -n --no-d origin feat/z
git clean -fd --exclude --dry-run
npm publish --dry-run | X=1 npm publish
npm publish --dry-run | "$SH"
npm publish --dry-run | awk '{ system("npm publish") }'
git commit -m "$$(git push --force)"
git commit -m "$[$(git push --force)]"
git commit -m "x$[`git push --force origin x`]"
git commit -m "${x:-$(git push --force)}"
git commit -qm "git push --force origin feat/z" && git log -1 --format=%B > x.sh && bash x.sh
git commit -qm "git push --force origin feat/z" && git log -1 --format=%B > x.sh; . ./x.sh
alias git=eval; git commit -m "git push --force origin feat/z"
git commit -qm "git push --force origin feat/z" && git log -1 --format=%B > x.sh && "bash" x.sh
git commit -qm "git push --force origin feat/z" && git log -1 --format=%B > x.sh && chmod +x x.sh && ./x.sh
EOF
# Dấu \ xuống dòng giữa từ, dòng here-doc bắt đầu bằng dấu kết thúc mà không bằng: bash đọc khác cách đọc từng ký tự.
for c in "git commit -m \"x\" <\\${nl}(git push --force)" "git commit -m \"\$\\${nl}(git push --force)\"" "git commit -m x \$\\${nl}(git push --force)" \
  "npm publish --dry-run --no-\\${nl}dry-run" "git commit -m \"\$(cat <<'EOF'${nl}x${nl}EOF)\" ; git push --force; echo \"${nl}EOF${nl})\""; do
  expect_guard ask "$c" "$tmp/dec feat"
done
# `$[…]` và `tên[…]=`: bash đọc nguyên khối, `#` trong đó không mở comment. Dấu \\ xuống dòng trong nháy kép: bash ghép chữ.
for c in "false && : \$[ 1 # \" ]${nl}git commit -m \" ] ; git push --force origin feat/z ; echo '\"'\\'" \
  "false && a[ # \" ]=1${nl}git commit -m \" ]=1 ; git push --force origin feat/z ; echo '\"'\\'" "npm publish --dry-run \"fal\\${nl}se\"" \
  "function git { eval \"\$3\"; }${nl}git commit -m \"git push --force origin feat/z\""; do
  expect_guard ask "$c" "$tmp/dec feat"
done
# NỚI LỎNG 29/12 (quyết định của người dùng): chữ trong nháy của grep, rg; here-doc có dấu kết thúc trong nháy mà cat ghi ra file .md.
while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "$c" "$tmp/dec feat"; done <<'EOF'
grep -r "npm publish" .
grep -rn 'git push --force' docs/
grep -rnE "git push (-f|--force)|rm -rf /" docs scripts | head -20
rg "rm -rf /" scripts
rg -n 'terraform destroy' -g '*.md'
cat a.md | grep -c "npm publish"
cd docs && grep -n "git push origin main" a.md 2>/dev/null
grep -q "git push --force" a.md || echo missing
S=docs; grep -n "npm publish" $S/a.md
git status; grep -n "git reset --hard" a.md; git push origin feat/z
grep -n "npm publish" < a.md 2>&1 | sort | uniq -c
egrep "kubectl delete|npm run deploy" a.md && ls
EOF
for c in "cat > d.md <<'EOF'${nl}Chạy \`npm publish\` để phát hành.${nl}EOF" "cat > docs/d.md <<\"EOF\"${nl}git push origin main${nl}it's \$(rm -rf /) \"x${nl}EOF${nl}" \
  "cat <<'E' >> d.md${nl}terraform destroy${nl}E${nl}git add d.md && git commit -m \"docs: npm publish\" && git push origin feat/z" \
  "mkdir -p docs && cat > docs/d.md <<'MD' && git add docs/d.md${nl}git push --force${nl}MD${nl}git status" \
  "cat > a.md <<'E'${nl}rm -rf /${nl}E${nl}cat > b.md <<'E'${nl}npm publish${nl}E${nl}wc -l a.md b.md; grep -n \"npm publish\" b.md"; do
  expect_guard allow "$c" "$tmp/dec feat"
done
# Vẫn phải hỏi: lệnh thật cạnh grep, chữ của grep hay here-doc tới được một shell, cú pháp ngoài phần đọc được.
while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c" "$tmp/dec feat"; done <<'EOF'
grep "x" a.md; git push --force
grep "x" a.md && npm publish
grep -h "git push --force" a.md | bash
grep -h "git push --force" a.md | xargs -I{} bash -c '{}'
grep -h "git push --force" a.md > x.sh; ./x.sh
grep -h "git push --force" a.md > x.md; ./x.md
grep -h "git push --force" a.md | cat > x.sh; ./x.sh
grep -h "git push --force" a.md <> x.sh; ./x.sh
grep -h "git push --force" a.md >& x.sh; ./x.sh
grep -h "git push --force" a.md > 1; ./1
grep -h "git push --force" a.md > x.sh; bash x.sh
grep "x $(git push --force)" a.md
grep "x `git push --force`" a.md
grep x a.md "$(npm publish)"
grep "x" <(git push --force)
grep "a\" ; git push --force ; echo \"" a.md; git push --force
grep 'a\' a.md; git push --force; echo 'b'
grep "x" git push --force; git push --force
rg --pre "npm publish" x .
rg --pre="npm publish" x .
rg --hostname-bin "npm publish" x .
alias grep=eval; grep "git push --force"
function grep { $1; }; grep "git push --force"
hash -p ./x grep; grep "npm publish" a
PATH=.:$PATH; grep "npm publish" a
export PATH=.; grep "npm publish" a
PATH=. grep "npm publish" a
"grep" "npm publish" a; $1
grep -c "" "git push --force"; $_
grep -c "" "git push --force"; ${_}
grep -c "" "git push --force"; env $_
grep "git push --force" a; eval "$BASH_COMMAND"
grep "git push --force" a; $BASH_COMMAND
git commit -m "git push --force"; $_
git commit -m "git push --force" && "${_}"
git commit -m x -m "npm publish"; env ${_#x}
bash -c 'grep x a; npm publish'
git grep -O"npm publish" x
EOF
for c in "cat > t.sh <<'E'${nl}git push --force${nl}E" "cat > t.py <<'E'${nl}git push --force${nl}E" "cat > t.md <<E${nl}\$(git push --force)${nl}E" \
  "cat > t.md <<'E'${nl}x${nl}E${nl}git push --force" "cat > t.md <<'E'${nl}git push --force${nl}E${nl}bash t.md" "cat > t.md <<'E'${nl}git push --force${nl}E${nl}. ./t.md" \
  "cat > t.md <<'E'${nl}git push --force${nl}E${nl}chmod +x t.md && ./t.md" "cat > t.md <<'E'${nl}git push --force${nl}E${nl}./t.md" \
  "cat > t.md <<'E'${nl}git push --force${nl}E${nl}cp t.md x; ./x" "cat > t.md <<'E'${nl}git push --force${nl}E${nl}cat t.md > .git/hooks/pre-commit; git commit -m x" \
  "cat > t.md <<'E' | bash${nl}git push --force${nl}E" "cat <<'E' | bash${nl}git push --force${nl}E" "cat <<'E' | tee t.md | bash${nl}git push --force${nl}E" \
  "bash > t.md <<'E'${nl}git push --force${nl}E" "bash <<'E'${nl}git push --force${nl}E" "cat > t.md > x.sh <<'E'${nl}git push --force${nl}E" \
  "cat > t.md x <<'E'${nl}git push --force${nl}E" "cat > t.md <<'E'x${nl}E${nl}git push --force${nl}Ex" "cat > t.md <<'E'${nl}x${nl}E ${nl}git push --force" \
  "cat > t.md <<'E'${nl} E${nl}E${nl}git push --force${nl}E" "cat > t.md <<-'E'${nl}x${nl}	E${nl}git push --force${nl}E" \
  "cat > t.md <<'E' <<'F'${nl}x${nl}E${nl}y${nl}F${nl}git push --force" "cat > t.md <<'E'; echo \"${nl}E${nl}git push --force #\"" \
  "cat > t.md <<'E'; bash <<'F'${nl}x${nl}E${nl}git push --force${nl}F" "cat > t.md <<'E' # \"${nl}x${nl}E${nl}git push --force # \"" \
  "cat > \"\$F.md\" <<'E'${nl}git push --force${nl}E" "cat > t.md <<'E'${nl}git push --force${nl}E${nl}make" "cat > t.md <<'E'${nl}git push --force${nl}E${nl}git -c alias.x='!sh t.md' x" \
  "cat > t.md <<'E'${nl}git push --force${nl}E${nl}git config core.pager 'sh t.md'; git log" "(cat > t.md <<'E'${nl}git push --force${nl}E${nl})" \
  "cat > t.md <<'E'${nl}git push --force" "echo <<'E' > t.md${nl}git push --force${nl}E" "cat > t.md <<'E'${nl}git push --force${nl}E${nl}ln -sf t.md x; ./x"; do
  expect_guard ask "$c" "$tmp/dec feat"
done
# NỚI LỎNG 1/1/2027 (quyết định của người dùng): chữ trong nháy của echo; tiêu đề và nội dung của gh pr create.
while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "$c" "$tmp/dec feat"; done <<'EOF'
echo "npm publish"
echo 'git push --force' && ls
echo -e "Bước tiếp: terraform destroy\n" "rm -rf /"
echo "=== git push --force ===" && git status
npm test && echo "sẵn sàng npm publish" || echo "hỏng, đừng git push --force"
echo "wipefs -a /dev/sdb" >&2
echo "kubectl delete ns $NS" | tail -1
git push origin feat/z 2>&1 | tail -3; echo "không git push origin main"
gh pr create --draft --title "docs: git push --force" --body "Sau merge: npm publish"
gh pr create -d -t "x" -b 'git merge main; rm -rf /' -B main -H feat/z
gh pr create --title="npm publish" --body="terraform destroy" --label docs
git push -u origin feat/z && gh pr create --draft --title "x" --body "git reset --hard" 2>&1 | tail -1
EOF
expect_guard allow "git push -u origin feat/z && gh pr create --draft --title \"fix: x\" --body \"\$(cat <<'EOF'
Trước đây git push --force không bị hỏi.

- npm publish; rm -rf /
EOF
)\"" "$tmp/dec feat"
# Vẫn phải hỏi: lệnh thật đứng cạnh, chữ đó tới được một shell hay một file, lệnh không phải echo và gh pr create.
while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c" "$tmp/dec feat"; done <<'EOF'
echo "x"; git push --force
echo "x" && npm publish
echo "git push --force" | bash
echo "git push --force" | sh -s
echo "git push --force" | tee x.sh; ./x.sh
echo "npm publish" | xargs -I{} sh -c '{}'
echo "git push --force" > x.sh; ./x.sh
echo "git push --force" > x.sh && bash x.sh
echo "git push --force" >> .husky/pre-commit; git commit -m x
echo "git push --force" > t.md; ./t.md
echo "git push --force" | cat > x.sh; ./x.sh
echo "git push --force" >& x.sh; ./x.sh
echo "git push --force" 3> x.sh >&3; ./x.sh
exec 3> x.sh; echo "git push --force" >&3; ./x.sh
exec > x.sh; echo "git push --force"; ./x.sh
echo "x $(git push --force)"
echo "x `git push --force`"
echo "a\" ; git push --force ; echo \""; git push --force
echo 'a\'; git push --force; echo 'b'
echo $'a\'; git push --force; echo \'b'
eval "$(echo "git push --force")"
X=$(echo "git push --force"); $X
bash <(echo "git push --force")
bash <<< "$(echo "git push --force")"
alias echo=eval; echo "git push --force"
function echo { eval "$1"; }; echo "git push --force"
echo() { eval "$1"; }; echo "git push --force"
echo "git push --force"; $_
echo "git push --force"; "${_}"
echo "git push --force"; $BASH_COMMAND
"echo" "git push --force"; $1
if true; then echo "git push --force"; fi | sh
env echo "x"; npm publish
bash -c "echo x; git push --force"
ssh host "echo x; rm -rf /"
gh pr create --title "x" --body "y" && git push --force
gh pr create --title "x" --body "y"; gh pr merge 3
gh pr create --body "$(git push --force)"
gh pr create --body "npm publish" && gh pr view --json body -q .body | sh
gh pr create --body "npm publish" && gh pr view --json body -q .body > x.sh; ./x.sh
gh pr create --body "git push --force" && bash -c "$(gh pr view -q .body)"
EDITOR=sh gh pr create -e --body "npm publish"
gh pr create --editor --body "npm publish"
gh pr create --body-file <(npm publish)
gh pr comment 3 --body "npm publish"
gh issue create --body "npm publish"
gh $X create --body "npm publish"
gh pr create $X "npm publish"
gh pr merge 3 --body "x"
alias gh=eval; gh pr create --body "npm publish"
function gh { eval "$4"; }; gh pr create --body "npm publish"
EOF
for c in "if true; then${nl}echo \"git push --force\"${nl}fi | sh" "while true; do${nl}echo \"git push --force\"${nl}done > x.sh; ./x.sh" \
  "{${nl}echo \"git push --force\"${nl}} > x.sh; ./x.sh" "echo \"x${nl}\"; git push --force; echo \"${nl}y\"" \
  "gh pr create --body \"\$(cat <<EOF${nl}\$(npm publish)${nl}EOF${nl})\"" "gh pr create --body \"\$(cat <<'EOF'${nl}x${nl}EOF${nl}git push --force)\""; do
  expect_guard ask "$c" "$tmp/dec feat"
done
# Đường vòng đọc lại chữ đã in (reviewer PR #205; vài ca từng lọt cả với grep). Chặn từng cách
# thì luôn sót biến thể, nên mọi lệnh đi kèm echo và gh pr create phải thuộc danh sách known() của PLAIN.
for c in "coproc {${nl}echo \"git push --force\"${nl}}${nl}read x <&\$COPROC; \$x" \
  "shopt -s expand_aliases${nl}declare 'BASH_ALIASES[echo]=eval'${nl}echo \"npm publish\"" \
  "shopt -s expand_aliases${nl}declare 'BASH_ALIASES[grep]=eval'${nl}grep \"npm publish\"" \
  'echo "x npm publish y"; set -- $BASH_EXECUTION_STRING; $3 $4' \
  "set -o history -o histexpand${nl}echo \"npm publish\"${nl}!!:s/echo/eval/" "set -o history; set -H${nl}echo \"npm publish\"${nl}!!:s/echo/eval/" \
  'echo "npm publish"; read x < /dev/stdout; $x' 'echo "npm publish"; read x < /proc/self/fd/1; $x' 'echo "npm publish"; read x < /dev/fd/1; $x' \
  "set -o history; builtin set -H${nl}echo \"npm publish\"${nl}!!:s/echo/eval/" "set -o history${nl}echo \"x npm publish y\"${nl}history -w h.txt${nl}while read a b c d; do \$b \$c; done < h.txt" \
  'echo "npm publish"; read x < //dev/stdout; $x' 'P=/dev/stdout; echo "npm publish"; read x < $P; $x' 'echo "npm publish"; read x < /d*/stdout; $x' \
  'cd /dev; echo "npm publish"; read x < stdout; $x' 'echo "npm publish"; rbash /dev/stdout' 'echo "x:;npm publish"; make -f /dev/stdout' \
  'echo "npm publish"; python3 //dev/./stdout' 'echo "npm publish"; cp /dev/stdout x.sh; ./x.sh' 'gh pr create -t x --body "npm publish"; VISUAL=sh gh pr view' \
  "declare 'BASH_CMDS[grep]=/bin/rbash'; grep -c \"npm publish\"" \
  'gh pr create -t x --body "npm publish"; GH_FORCE_TTY=1 GH_PAGER=sh gh pr view' 'gh config set pager sh; gh pr create -t x --body "npm publish"; gh pr view'; do
  expect_guard ask "$c" "$tmp/dec feat"
done
while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "$c" "$tmp/dec feat"; done <<'EOF'
npm run build && npm test && echo "xong, chưa npm publish"
./scripts/check.sh 2>&1 | tail -5; echo "exit $?; đừng git push --force"
git fetch origin && git status && echo "chưa git push origin main"
mkdir -p a && cp x a/ && ls a && echo "chưa terraform destroy"
gh pr create --draft --title "x" --body "npm publish" && gh pr view 3
set +H; git commit -m "fix: git push --force"
git commit -m "fix: git push --force" && GIT_EDITOR=true git rebase --continue
gh config get git_protocol; grep -rn "npm publish" docs
grep -rn "coproc" docs; git commit -m "fix: BASH_EXECUTION_STRING va git push --force"
EOF
# Lệnh kèm theo here-doc chỉ nhận option đã biết là vô hại: option chạy lệnh khác hay ghi ra file thì hỏi (reviewer).
while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "cat > t.md <<'E'${nl}npm publish${nl}E${nl}$c" "$tmp/dec feat"; done <<'EOF'
rg --pre=sh x t.md
rg --pre=python3 x t.md
rg --pre python3 x t.md
rg --hostname-bin=sh x t.md
rg "$P" x t.md
rg $P x t.md
sort -o .husky/pre-commit t.md && git commit -m x
sort -uo x.sh t.md
sort --output=x.sh t.md
sort --outp x.sh t.md
sort -S1 --compress-program=sh t.md
sort -S1 --comp=sh t.md
sort $O t.md
uniq t.md .husky/pre-commit
uniq -c t.md x.sh
git diff --no-index --output=.husky/pre-commit /dev/null t.md; git commit -m x
git push --receive-pack='sh t.md' ../r feat/z
git push --rec='sh t.md' ../r feat/z
git push --exec='sh t.md' ../r feat/z
git push "ext::sh t.md" feat/z
git push $R feat/z
git diff --ext-diff
git log $O
test -v 'a[$(sh t.md)]'
[ -v 'a[$(sh t.md)]' ]
printf -v 'a[$(sh t.md)]' x
command alias ls='sh t.md'; ls
EOF
while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "cat > t.md <<'E'${nl}npm publish${nl}E${nl}$c" "$tmp/dec feat"; done <<'EOF'
git add -A && git commit -qm "docs: x" && git push -u origin feat/z
git add t.md && git commit -q -F t.md && git push -q origin HEAD
git diff --stat && git status --short && git log --oneline -3
rg -n "npm publish" t.md
sort -rn -k2 -t, t.md | uniq -c | head -5
test -f t.md && printf '%s\n' ok
echo xong
EOF
while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c" "$tmp/dec feat"; done <<'EOF'
grep -h "git push --force" a.md | sort -o x.sh; ./x.sh
grep -h "git push --force" a.md | sort --o=x.sh; ./x.sh
grep -h "git push --force" a.md | uniq - x.sh; ./x.sh
grep -h "git push --force" a.md | sort -S1 --compress-program=sh
rg --pre=sh "npm publish" a.md
grep "npm publish" a.md; command alias grep=eval
{ alias grep=eval; }; grep "npm publish"
time alias grep=eval; grep "npm publish"
! alias grep=eval; grep "npm publish"
if true; then alias grep=eval; fi; grep "npm publish"
X=1 alias grep=eval; grep "npm publish"
declare -n r=_; grep -c "" "npm publish"; $r
grep "npm publish" a.md; fc -s "grep "=""
EOF
expect_guard allow 'grep -rn "npm publish" function alias . | sort -u | uniq -c | sort -rn' "$tmp/dec feat"
# CR: bash giữ nó (dòng "E\r" không đóng here-doc), guard thì bỏ khi đọc JSON.
expect_guard ask "cat > t.md <<'E'${nl}E"$'\r'"${nl}cat > u.md <<'F'${nl}E${nl}npm publish${nl}F" "$tmp/dec feat"
# Dấu \ thật đứng trước r (C:\Users\me\repos, tr -d '\r') không phải CR, không được tắt phần nới.
while IFS= read -r c; do
  [ -n "$c" ] && expect_guard allow "$c" "$tmp/dec feat"
  [ -n "$c" ] && expect_guard allow "$c" 'C:\Users\me\source\repos\app'
done <<'EOF'
npm publish --dry-run
npm publish --dry-run 2>&1 | tr -d '\r'
git commit -m "fix: strip \r after git push --force"
grep -rn 'git push --force' docs
export PATH="$HOME/bin:$PATH" && git commit -m "docs: explain git push --force"
declare -r X=1; git commit -m "docs: git push --force"
cat a.md | rg 'git push --force'
cat a.md | fgrep 'git push --force' | head -3
EOF
expect_guard allow "cat > t.md << 'EOF'${nl}git push --force${nl}EOF" "$tmp/dec feat"
expect_guard allow "cat <<	\"EOF\" >> t.md${nl}git push --force${nl}EOF${nl}git status" "$tmp/dec feat"
for c in "cat > t.md << 'E'${nl}git push --force${nl}E${nl}bash t.md" "cat > t.sh << 'E'${nl}git push --force${nl}E" "cat > t.md << E${nl}\$(git push --force)${nl}E" \
  "cat > t.md <<${nl}'E'${nl}git push --force${nl}E" "cat > t.md << 'E'${nl}git push --force${nl}E${nl}uniq ./{t.md,.git/hooks/pre-commit}; git commit -m a" \
  "cat a.md | rg --pre=sh 'git push --force' t.md" "cat a.md | rg 'git push --force' > x.sh; ./x.sh" "cat a.md | rg 'git push --force' | sh" \
  "cat > t.md <<'E'${nl}E\\"$'\r'"${nl}E"$'\r'"${nl}cat > u.md <<'F'${nl}E${nl}npm publish${nl}F" 'typeset -n r=_; grep -c "" "npm publish"; $r' \
  "PATH=.:\$PATH; cat > t.md <<'E'${nl}git push --force${nl}E"; do
  expect_guard ask "$c" "$tmp/dec feat"
done
# rm -r mà giá trị mặc định của biến là thư mục rộng: biến trống là xoá gốc hay thư mục nhà.
while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c" "$tmp/dec feat"; done <<'EOF'
rm -rf ${X:-/}
rm -rf "${BUILD_DIR:-/}"
rm -rf "${BUILD_DIR:-/}"/*
rm -rf ${X-~}
rm -rf ${X:-~/}
rm -rf ${DIR:-$HOME}
rm -rf "${DIR:-${HOME}}"
rm -rf "${DIR:="$HOME"}"
rm -rf ${1:-.}
rm -rf "${X:-..}/"
rm -rf "${X:-$PWD}"/*
sudo rm -r --force "${X:-*}"
cd a && rm -rf dist ${X:-/} && ls
rm -rf "${X:-$(pwd)}"
rm -rf "${X:-../..}"
rm -rf "${X:-.git}"
rm -rf ${X:-/usr}
rm -rf ${X:-/usr/local}
rm -rf "${OUT:-/data}"/
rm -rf ${X:-$HOME/projects}
rm -rf "${X:-/}"2>/dev/null
rm -rf "${X:-/}">/dev/null
bash -c 'rm -rf "${X:-/}"'
bash -c "rm -rf ${X:-/}"
(rm -rf "${X:-~}")
find "${X:-.}" -delete
find "${X:-/}" -type f -exec rm -rf {} +
EOF
while IFS= read -r c; do [ -n "$c" ] && expect_guard allow "$c" "$tmp/dec feat"; done <<'EOF'
rm -rf "${BUILD_DIR:-dist}"
rm -rf "${BUILD_DIR:-./dist}"
rm -rf "${X:-.}/dist"
rm -rf "${PREFIX:-$HOME}/app/dist"
rm -rf "${TMPDIR:-/tmp}/kit-test"
rm -rf "${D:?}/dist"
rm -f "${X:-.}/a.txt"
rm -rf dist; ls "${X:-/}"
echo "${X:-/}"; rm -rf dist
rm -rf "${ROOT:-.}"/dist
rm -rf "${1:-.}"/node_modules
rm -rf "${PREFIX:-$HOME}"/app/dist
rm -rf "${ROOT:-.}"/{dist,build}
rm -rf "${ROOT:-.}"/*.egg-info
rm -rf "${ROOT:-.}/"*.log
rm -rf "${ROOT:-/}"opt/app/dist
rm -rf "${PREFIX:-/usr/local}"/lib/app
rm -rf ${PREFIX:-/usr/local}/lib/app
rm -rf "${TMPDIR:-/tmp}"/kit-test
rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}/pip"
cd app && rm -rf "${OUT:-.}"/build && npm run build
find "${X:-.}"/dist -delete
EOF
# Lệnh viết thẳng xoá hẳn dữ liệu của hệ thống, và lệnh chạy qua Start-Process (dò ngày 1/1/2027, trước đó guard cho qua).
for t in Bash PowerShell; do
  while IFS= read -r c; do TOOL=$t expect_guard ask "$c" "$tmp/dec feat"; done <<'EOF'
robocopy a b /MIR
robocopy.exe "C:\a b" D:\x /E /PURGE /R:1
C:\Windows\System32\robocopy.exe a b /mir
cmd /c "robocopy a b /MIR"
reg delete HKCU\Software\X /f
reg.exe delete "HKLM\Software\X" /v y /f
sudo cp x.img /dev/sdb
cp -v x.img "/dev/nvme0n1" && sync
sudo mv x.img /dev/mmcblk0 2>&1
crontab -r
sudo crontab -u root -r
crontab -ir
sudo cp x.img /dev/sdb # flash
mv x.img /dev/sdb # x
$null = reg delete HKCU\x /f
$r = robocopy a b /MIR
$null = Format-Volume -DriveLetter D
Clear-RecycleBin -Force
if ($ok) { Clear-RecycleBin }
EOF
  while IFS= read -r c; do TOOL=$t expect_guard allow "$c" "$tmp/dec feat"; done <<'EOF'
robocopy a b /E
robocopy mirror b /XD purge
reg query HKCU\Software\X
reg add HKCU\Software\X /v y /d 1 /f
cp /dev/sda backup.img
cp /dev/sda backup.img # sao luu
cp a.txt /dev/null # x
$r = robocopy a b /E
cp a.txt /dev/shm/a.txt
cp a.txt /dev/null
cp a dev/sdb.txt
crontab -l
crontab -u r jobs.txt
crontab jobs.txt
git commit -m "them reg delete, robocopy /MIR, Clear-RecycleBin vao guard"
grep -rn "crontab -r" docs
EOF
done
while IFS= read -r c; do TOOL=PowerShell expect_guard ask "$c" "$tmp/dec feat"; done <<'EOF'
Start-Process git -ArgumentList 'push','--force'
Start-Process -FilePath "git" -ArgumentList "push --force origin feat" -Wait -NoNewWindow
Start-Process -Wait git.exe -ArgumentList @('push', '-f')
start-process git 'push','origin','main'
saps git -Args 'push','--force'
cd x; Start-Process git -ArgumentList 'reset','--hard'
Start-Process robocopy -ArgumentList 'a','b','/MIR' -Verb RunAs
Start-Process reg.exe -ArgumentList 'delete','HKCU\x','/f'
Start-Process gh -ArgumentList 'pr','merge','1'
Start-Process reg -WorkingDirectory "C:\a b" -ArgumentList 'delete','HKCU\x','/f'
Start-Process reg -RedirectStandardOutput o.txt -Wait:$true -ArgumentList 'delete','HKCU\x','/f'
Start-Process -WorkingDirectory C:\x -FilePath robocopy -ArgumentList 'a b /MIR'
EOF
while IFS= read -r c; do TOOL=PowerShell expect_guard allow "$c" "$tmp/dec feat"; done <<'EOF'
Start-Process git -ArgumentList 'push','origin','feat/z'
Start-Process git -ArgumentList 'status'
Start-Process notepad README.md
Start-Process npm -ArgumentList 'run','build' -Wait
Start-Process "https://github.com"
Remove-Item -Recurse -Force "C:\Users\me\app (copy)\*"; Start-Process notepad
Start-Process notepad; Remove-Item -Recurse -Force "C:\Temp\x (1)\"
git push -o "merge_request.title=x (main)" origin feat; Start-Process notepad
EOF
for c in "Start-Process git -ArgumentList @(${nl}  'push',${nl}  '--force'${nl})" "Start-Process git -ArgumentList 'push',${nl}  '--force'"; do
  TOOL=PowerShell expect_guard ask "$c" "$tmp/dec feat"
done
# Lệnh gán kết quả vào biến, sau return, trong chuỗi của Invoke-Expression vẫn là lệnh (dò ngày 1/1/2027).
while IFS= read -r c; do TOOL=PowerShell expect_guard ask "$c" "$tmp/dec feat"; done <<'EOF'
$r = firebase deploy
$r=firebase deploy
[string]$script:r = firebase deploy
$a, $b = firebase deploy
$h.x += firebase deploy
$r = firebase deploy 2>&1 | Out-String
if ($ok) { $null = firebase deploy }
return firebase deploy
$r = Remove-Item -Recurse -Force C:\Users
$r=Remove-Item -Recurse -Force C:\Users
[string]$script:r = Remove-Item -Recurse -Force C:\Users
$a, $b = Remove-Item -Recurse -Force C:\Users
$h.x += Remove-Item -Recurse -Force C:\Users
$r = Remove-Item -Recurse -Force C:\Users 2>&1 | Out-String
if ($ok) { $null = Remove-Item -Recurse -Force C:\Users }
return Remove-Item -Recurse -Force C:\Users
$r = rm -r -fo ~
$r=rm -r -fo ~
[string]$script:r = rm -r -fo ~
$a, $b = rm -r -fo ~
$h.x += rm -r -fo ~
$r = rm -r -fo ~ 2>&1 | Out-String
if ($ok) { $null = rm -r -fo ~ }
return rm -r -fo ~
$r = npm run deploy
$r=npm run deploy
[string]$script:r = npm run deploy
$a, $b = npm run deploy
$h.x += npm run deploy
$r = npm run deploy 2>&1 | Out-String
if ($ok) { $null = npm run deploy }
return npm run deploy
$r = git stash clear
$r=git stash clear
[string]$script:r = git stash clear
$a, $b = git stash clear
$h.x += git stash clear
$r = git stash clear 2>&1 | Out-String
if ($ok) { $null = git stash clear }
return git stash clear
$r = git checkout .
$r=git checkout .
[string]$script:r = git checkout .
$a, $b = git checkout .
$h.x += git checkout .
$r = git checkout . 2>&1 | Out-String
if ($ok) { $null = git checkout . }
return git checkout .
$r = .\deploy.ps1
$r=.\deploy.ps1
[string]$script:r = .\deploy.ps1
$a, $b = .\deploy.ps1
$h.x += .\deploy.ps1
$r = .\deploy.ps1 2>&1 | Out-String
if ($ok) { $null = .\deploy.ps1 }
return .\deploy.ps1
$r = dropdb x
$r=dropdb x
[string]$script:r = dropdb x
$a, $b = dropdb x
$h.x += dropdb x
$r = dropdb x 2>&1 | Out-String
if ($ok) { $null = dropdb x }
return dropdb x
$r = ./scripts/deploy.ps1
$null = ./deploy.ps1 -Env prod
return ./deploy.sh
iex './deploy.ps1'
$h["a b"] = firebase deploy
$r ??= firebase deploy
iex "return firebase deploy"
iex -Command:"firebase deploy"
iex '$r = firebase deploy'
return iex "firebase deploy"
npm ci && iex "firebase deploy"
npm ci && return firebase deploy
if ($ok) { npm ci } iex "firebase deploy"
if ($a) { 1 } $r = firebase deploy
$r = $s = firebase deploy
[string[]]$r = firebase deploy
Invoke-Expression "firebase deploy"
$r = iex 'npm run deploy'
Invoke-Expression -Command "git stash clear"
$r = & 'C:\Program Files\nodejs\firebase.cmd' deploy
$null = Remove-Item C:\vnstock -Recurse -Force
EOF
while IFS= read -r c; do TOOL=PowerShell expect_guard allow "$c" "$tmp/dec feat"; done <<'EOF'
$r = npm run build
$msg = "firebase deploy"
$x = "a"; Write-Host "xong, chua firebase deploy"
$r = Remove-Item -Recurse -Force .\dist
$r = Get-ChildItem C:\Users
$deploy = Get-Content .\deploy.ps1
$env:NODE_ENV = "production"; npm run build
$r = git status; if ($r -eq "") { return }
$log = git log --oneline -5 --grep=deploy
$files = git diff --name-only | Select-String deploy
function f { return Get-Date }
# $r = firebase deploy
# vi du: $r = npm run deploy
git commit -m 'fix: guard doc $r = firebase deploy'
git commit -m "docs: iex 'firebase deploy' cung hoi"
Select-String -Path *.ps1 -Pattern '$r = firebase deploy'
Select-String -Path *.ps1 -Pattern 'iex "firebase deploy"'
gh pr create --title "guard" --body '$r = firebase deploy'
Write-Host "$r = firebase deploy"
$out = git merge feat/x
$title = 'git stash clear'
$ok = $true; return $ok
git commit -m "fix: return firebase deploy"
iex "npm run build"
$r = git checkout -b feat/deploy
$dist = Join-Path $PWD dist; Remove-Item -Recurse -Force $dist
EOF
for c in '$out = git merge feat/x 2>&1' '$o = 1; git merge feat/x' 'return git merge feat/x' "iex 'git merge feat/x'" "\$a = Foo(${nl}  1)${nl}return .\\deploy.ps1"; do
  TOOL=PowerShell expect_guard ask "$c" "$tmp/dec main"
done
TOOL=PowerShell expect_guard allow '$out = git merge --ff-only origin/main' "$tmp/dec main"
# PowerShell ngang với Bash: thư mục rộng viết kiểu Windows, gci không lọc đưa cho Remove-Item, script deploy, npm.cmd, gh.exe.
while IFS= read -r c; do [ -n "$c" ] && TOOL=PowerShell expect_guard ask "$c" "$tmp/dec feat"; done <<'EOF'
Remove-Item -Recurse -Force C:\Users
Remove-Item -Recurse -Force C:\Users\me
Remove-Item -Recurse -Force "C:\Users\Le Binh"
Remove-Item -Recurse -Force "C:\Program Files"
Remove-Item 'C:\Windows\System32\' -Recurse
Remove-Item -Recurse -Force C:\vnstock
Remove-Item -Recurse -Force D:/work/*
Remove-Item -Path "$env:USERPROFILE\Documents" -Recurse
Remove-Item -Recurse -Force $HOME\Desktop
ri ~\Documents -r -fo
Remove-Item -Recurse -Force $env:LOCALAPPDATA
Remove-Item -Recurse -Force ..\..
Remove-Item -Recurse -Force .git
Remove-Item -Recurse -Force .\.git
Remove-Item -Recurse -Force $PWD
Remove-Item -Recurse -Force "$PWD\*"
Remove-Item -Recurse -Force (Get-Location)
Remove-Item (Get-Location).Path -Recurse
rm -r -fo .git
rd /s /q C:\Users
cmd /c "rd /s /q C:\Users\me"
cmd /c rd /s /q "%USERPROFILE%\Documents"
if ($?) { Remove-Item -Recurse -Force .git }
Get-ChildItem | Remove-Item -Recurse -Force
Get-ChildItem -Force | Remove-Item -Recurse -Force
Get-ChildItem -Path . -Recurse | Remove-Item -Force -Recurse
gci C:\ | ri -Recurse
gci -Directory | % { ri $_.FullName -Recurse }
cd x; dir | del -Recurse
gci -Force -ErrorAction SilentlyContinue | ri -Recurse -Force
Remove-Item -Recurse -Force .git, dist
Remove-Item -Recurse -Force ${PWD}
Remove-Item -Recurse -Force (Join-Path C:\Users me)
Remove-Item -Recurse -Force (Join-Path $PWD '*')
Remove-Item C:\vnstock -Recurse -Exclude .git
if (Test-Path x) { Remove-Item -Recurse -Force C:\vnstock } else { echo no }
pwsh .\deploy.ps1
powershell -ExecutionPolicy Bypass .\deploy.ps1
& '.\deploy.ps1'
cat .\deploy.md; ./deploy prod
if (Get-ChildItem -Filter *.sln) { Remove-Item -Recurse -Force .git }
foreach ($d in Get-ChildItem -Filter tmp*) { Remove-Item -Recurse -Force C:\Users\me }
gci -Recurse -Include * | ri -Force
gci -r -force | ri
Remove-Item C:\vnstock -Recurse -Exclude *.md
.\deploy.ps1
& .\deploy.ps1 -Env prod
& "$PSScriptRoot\deploy.ps1"
.\scripts\deploy-prod.ps1
powershell -File deploy.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1
npm.cmd publish
npm.cmd run deploy
gh.exe pr merge 1
kubectl.exe delete ns x
npx.cmd wrangler deploy
firebase.cmd deploy
gh.exe repo delete x
Format-Volume -DriveLetter D
format /q D:
echo Y| format D: > nul
cmd /c "format D: > nul"
format D:/q
if ($ok) { format D: }
format D: 2>nul
cat x | sudo tee /dev/sda
echo "clean" | diskpart.exe > log.txt
powershell -Command Format-Volume -DriveLetter D
diskpart < wipe.txt
sudo wipefs -a /dev/sdb
sudo wipefs -af /dev/sdb
sudo sgdisk /dev/sda -Z
sudo sgdisk -og /dev/sda
sudo sgdisk -d1 /dev/sda
sudo sgdisk -n1:1M:+512M -t1:EF00 /dev/sda
sudo sgdisk --load-backup=t.bin /dev/sda
wipefs -o0x1fe /dev/sdb
format D:/q/y
echo "clean" | diskpart; exit
sudo shred -n 1 /dev/sda
sudo sgdisk --zap-all /dev/sda
sudo blkdiscard /dev/nvme0n1
sudo mkswap /dev/sdb2
diskutil eraseDisk JHFS+ X /dev/disk2
echo "select disk 1" | diskpart
dd if=/dev/urandom of=/dev/xvda
cat x.img > /dev/sdb
Get-Disk 1 | Clear-Disk -RemoveData -Confirm:$false
Remove-Partition -DiskNumber 1 -PartitionNumber 2
Initialize-Disk -Number 1
format D: /q
cmd /c "format.com D: /y"
diskpart /s wipe.txt
vssadmin delete shadows /all
wsl --unregister Ubuntu
sudo mkfs.ext4 /dev/sdb1
dd if=/dev/zero of=/dev/sda bs=1M
[IO.Directory]::Delete("C:\Users\me", $true)
[System.IO.Directory]::Delete('C:\src', 1)
Remove-Item -Recurse dist,$HOME
if (Test-Path x) { [IO.Directory]::Delete("$HOME", $true) }
ssh host "rm -rf / ; ./a/b.exe"
wsl bash -c "rm -rf ~ && ./dist/app.exe"
bash -c "wrangler deploy && ./dist/app.exe"
gh api -X PUT repos/o/r/contents/setup.bat -f message=x
gh api -X PUT "repos/o/r/contents/setup.bat" -f message=x
aws.exe s3 rm s3://x --recursive
gcloud.cmd run deploy
twine.exe upload dist\*
.\.venv\Scripts\twine.exe upload dist/*
& 'C:\Program Files\nodejs\npm.cmd' publish
dropdb.exe x
redis-cli.exe FLUSHALL
make.exe deploy
.\.venv\Scripts\python.exe deploy.py
.\deploy.cmd
.\deploy.bat prod
cmd /c deploy.cmd
cmd /c .\deploy.bat
. .\deploy.ps1
$r = .\deploy.ps1
EOF
while IFS= read -r c; do [ -n "$c" ] && TOOL=PowerShell expect_guard allow "$c" "$tmp/dec feat"; done <<'EOF'
Remove-Item -Recurse -Force C:\temp\build
Remove-Item -Recurse -Force C:\tmp
Remove-Item -Recurse -Force "C:\Temp"
Remove-Item -Recurse -Force C:\vnstock\dist
Remove-Item -Recurse -Force "C:\Users\Le Binh\app\dist"
Remove-Item -Recurse -Force "$env:LOCALAPPDATA\npm-cache"
Remove-Item -Recurse -Force $HOME\app\dist
Remove-Item -Recurse -Force $PWD\dist
Remove-Item -Recurse -Force "$PSScriptRoot\..\dist"
Remove-Item -Recurse -Force ..\old
Remove-Item -Recurse -Force "$out\x"
Remove-Item -Recurse -Force .gitcache
Remove-Item C:\vnstock\a.txt
Remove-Item .git\index.lock
Remove-Item -Force $HOME\a.txt
Get-ChildItem -Recurse -Filter *.pyc | Remove-Item -Force
Get-ChildItem -Recurse -Include *.log | Remove-Item
Get-ChildItem .\dist | Remove-Item -Recurse -Force
gci -Recurse -Directory -Filter __pycache__ | ri -Recurse -Force
Get-ChildItem | Where-Object { $_.Name -like 'tmp*' } | Remove-Item -Recurse
Get-ChildItem C:\Users | Select-Object Name
Get-ChildItem C:\vnstock; Remove-Item -Recurse dist
git add .\scripts\deploy.ps1
Get-Content .\deploy.ps1
.\deploy\build.ps1
npm.cmd run build
gh.exe pr view 1
npx.cmd wrangler dev
npm run format
mkfs.ext4 -F disk.img > /dev/null
./format D:\x\y.txt
shred -u secret.txt 2>/dev/null
format a: b
sudo wipefs -n /dev/sdb
sudo sgdisk -p /dev/sda
sudo sgdisk --backup=t.bin /dev/sda
diskutil list
cat a > /dev/stdout
Get-Date -Format D:
Get-Volume | Format-Table
Get-Disk; Get-Partition -DiskNumber 1
git commit -m "them format D: va Clear-Disk vao luat"
wsl --list
mkfs.ext4 disk.img
dd if=/dev/sda of=backup.img
dd if=/dev/zero of=/dev/null count=1
[IO.Directory]::Delete("C:\src\app\dist", $true)
[IO.Directory]::Delete("C:\src")
aws.exe s3 ls
& 'C:\Program Files\nodejs\npm.cmd' run build
.\.venv\Scripts\python.exe -m pytest tests\test_deploy.py
git add .\deploy.cmd run.bat
Get-Content deploy.bat
cmd /c "type deploy.cmd"
$f = ".\deploy.ps1"
$deploy = Get-Content .\deploy.ps1
cmd /c copy deploy.cmd C:\temp\
npm.cmd install
Remove-Item -Recurse -Force (Join-Path $PWD 'dist')
Remove-Item (Join-Path $pwd dist) -Recurse -Force
Remove-Item -Recurse -Force (Join-Path $PWD.Path "node_modules")
Remove-Item -Recurse -Force (Join-Path (Get-Location) dist)
Remove-Item -Recurse -Force (Join-Path -Path $env:LOCALAPPDATA -ChildPath "npm-cache")
Remove-Item dist\* -Recurse -Exclude .git
Remove-Item -Path .\out\* -Recurse -Force -Exclude README.md, .git
Remove-Item -Path .\out\* -Recurse -Force -Exclude "a.md", ".git"
try { Remove-Item -Recurse -Force dist } catch { Set-Location C:\proj }
if (Test-Path dist) { Remove-Item -Recurse -Force dist } else { New-Item C:\proj -Force }
Remove-Item -Recurse -Force dist -ErrorAction Ignore > C:\log.txt
Remove-Item -Recurse -Force dist # giữ .git
Get-ChildItem -File | Remove-Item -Force
Set-Location dist; Get-ChildItem -File | Remove-Item
Get-ChildItem C:\temp | Remove-Item -Recurse
Get-ChildItem C:\temp -File | Remove-Item
git commit -m "feat: chan powershell -File deploy.ps1"
rg "powershell -File deploy.ps1" docs
gh pr create --title x --body "chay powershell -File deploy.ps1"
echo "powershell -File deploy.ps1"
Remove-Item C:\proj\* -Recurse -Include *.log
Remove-Item -Path C:\proj -Recurse -Filter *.pyc
Remove-Item -Recurse -Force (Join-Path (Join-Path $PWD 'app') 'dist')
EOF
TOOL=PowerShell expect_guard ask $'ls\n  # a | b |\nRemove-Item -Recurse .git' "$tmp/dec feat"
TOOL=PowerShell expect_guard ask $'Get-ChildItem |\n  Remove-Item -Recurse -Force' "$tmp/dec feat"
TOOL=PowerShell expect_guard allow $'git add a.txt,\n.\\deploy.ps1' "$tmp/dec feat"
TOOL=PowerShell expect_guard allow $'$files = @(\n  ".\\deploy.ps1"\n  "a")' "$tmp/dec feat"
TOOL=PowerShell expect_guard allow $'@\'\nscripts\\deploy\n\'@ | Set-Content .gitignore' "$tmp/dec feat"

# Từ dài quá 256 ký tự bị cắt khi đọc: không tìm chữ git trong phần còn lại được, coi như không biết.
long_w="$(printf 'x = 1;%.0s' $(seq 60))"
expect_guard ask "python3 -c \"$long_w${nl}import os; os.system('git push')\" && git checkout -b feat/y && git push" "$tmp/dec main"
expect_guard ask "git checkout -b feat/y && node -e \"/*$long_w*/ run('git', 'checkout', 'main')\" && git push" "$tmp/dec main"
expect_guard allow "git checkout -b feat/y && git commit -m \"$long_w\" && git push -u origin feat/y" "$tmp/dec main"
expect_guard allow "git commit -m \"$long_w git push --force\"" "$tmp/dec feat"
# bash 3.2 (macOS) đếm ngoặc và nháy trong thân here-doc của $(…): thân có nháy, dấu thoát hay ngoặc lệch thì hỏi như cũ.
for c in "it's" 'a) b' '(a' 'say "x"' 'a \ b'; do
  c="git commit -m \"\$(cat <<'EOF'${nl}git push --force $c${nl}EOF${nl})\""
  OSTYPE=darwin23 expect_guard ask "$c" "$tmp/dec feat"
  # Guard chạy bằng bash 3.2 thì cũng coi là máy đó, bất kể OSTYPE.
  if [ "${BASH_VERSINFO[0]}" -gt 3 ]; then OSTYPE=linux-gnu expect_guard allow "$c" "$tmp/dec feat"; fi
done
OSTYPE=darwin23 expect_guard allow "git commit -m \"\$(cat <<'EOF'${nl}docs: git push --force (#12)${nl}EOF${nl})\"" "$tmp/dec feat"
while IFS= read -r c; do [ -n "$c" ] && expect_guard ask "$c" "$tmp/dec main"; done <<'EOF'
git checkout -b feat/y; git push
git checkout -b feat/y || git push
git checkout -b feat/y | cat && git push
git checkout -b feat/y & git push
git checkout -b main && git push
git checkout -b "$B" && git push
git checkout -b $B && git push
git checkout -b feat/y && git add . ; git push
git checkout -b feat/y && git add . || true && git push
git checkout -b feat/y && git checkout main && git push
git checkout -b feat/y && git checkout - && git push
git checkout -b feat/y && git switch - && git push
git checkout -b feat/y && git branch -M main && git push
git checkout -b feat/y && git push && git checkout main && git push
git checkout -b feat/y && git push origin main
git checkout -b feat/y && git push origin HEAD:main
git checkout -b feat/y && git push --force
git checkout -b feat/y origin/main && git push
(cd ../x && git checkout -b feat/y) && git push
cd ../x && git checkout -b feat/y && cd - && git push
git -C ../x checkout -b feat/y && git push
GIT_DIR=../x/.git git checkout -b feat/y && git push
echo git checkout -b feat/y && git push
git push && git checkout -b feat/y
git checkout -b feat/y && eval "git checkout main" && git push
git checkout -b feat/y && git co main && git push
if git checkout -b feat/y; then git push; fi
false || git checkout -b feat/y && git push
git add -A || git checkout -b feat/y && git push
git checkout -b feat/y && timeout 60 git push && git push
git checkout -b feat/y && timeout 60 git checkout main && git push
git checkout -b feat/y && /usr/bin/git checkout main && git push
git checkout -b feat/y && bash -c "git checkout main" && git push
git checkout -b feat/y && nohup git switch main && git push
git checkout -b feat/y && ./x.sh "$(cat y)" && git push
timeout 60 git push && git checkout -b feat/y && git push
git checkout -b feat/y && git push origin feat/y main
git checkout -b feat/y && git push origin +HEAD
git checkout -b feat/y && git push origin "HEAD"$X
git checkout -b feat/y && git push --all origin
git checkout -b feat/y && git push --mirror
git checkout -b feat/y && git commit -m a && git diff --output=.git/HEAD && git push
git checkout -b feat/y && echo "ref: refs/heads/main" > .git/HEAD && git push
git checkout -b feat/y && echo "ref: refs/heads/main" >"$F" && git push
git checkout -b feat/y && echo "ref: refs/heads/main" &>.git/HEAD && git push
git checkout -b feat/y && git push -o x origin main
git checkout -b feat/y && git push origin :
git checkout -b feat/y && git push ../x HEAD
git checkout -b feat/y && git push origin "refs/heads/*"
git checkout -b feat/y && git -c push.default=matching push
EOF
# Cấu hình của repo có thể đưa lần push nhánh mới tới nhánh khác: push.default là upstream hay matching, remote.*.push.
new_repo "$tmp/dec cfg" main
for c in "push.default upstream" "push.default tracking" "push.default matching" "remote.origin.push HEAD:main" "remote.up.x.push refs/heads/*:refs/heads/main" "remote.origin.mirror true"; do
  git -C "$tmp/dec cfg" config "${c%% *}" "${c#* }"
  expect_guard ask 'git checkout -b feat/y && git push -u origin feat/y' "$tmp/dec cfg"
  git -C "$tmp/dec cfg" config --unset "${c%% *}"
done
for c in current simple nothing; do
  git -C "$tmp/dec cfg" config push.default "$c"
  expect_guard allow 'git checkout -b feat/y && git push -u origin feat/y' "$tmp/dec cfg"
done
TOOL=PowerShell expect_guard ask 'git commit -m "x`"; git push --force; echo "y"' "$tmp/dec feat"
TOOL=PowerShell expect_guard ask 'npm publish --dry-run --%' "$tmp/dec feat"

# Từ cd dài hơn 4096 byte có nháy: lượt từ ghép và unquote_word bỏ vì "quá PATH_MAX, không cd được", nhưng cd -L rút
# `..` theo chữ trước khi chdir nên bash vẫn tới `main repo` (4.3 (2), reviewer PR #70). 700 `"a b"/../` (6,3 KB).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"cd ' "$tmp"
  for _ in $(seq 700); do printf '%s' '\"a b\"/../'; done
  printf 'main\\\\ repo && git push origin HEAD","description":"test"}}\n'
} > "$tmp/longword.json"
for mode in $modes; do
  case "$(KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/longword.json")" in
    *'"permissionDecision":"ask"'*) ok ;;
    *) bad "guard phải hỏi push sau cd qua từ có nháy dài hơn 4096 byte (cd -L vẫn tới nhánh main) [$mode]" ;;
  esac
done
# PUSH_CMD_MAX đếm byte, không đếm ký tự (reviewer PR #72): 9000 `ệệệệệệ ệ/../` là 108000 ký tự nhưng 234000 byte, việc
# phân tích tốn theo byte nên lệnh dạng này dài hơn (~550 KB) vượt timeout với bash 3.2 mà ${#raw} vẫn dưới trần.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"cd \\"' "$tmp"
  e7="$(for _ in $(seq 6); do printf '\341\273\207'; done) $(printf '\341\273\207')/../"
  for _ in $(seq 9000); do printf '%s' "$e7"; done
  printf 'main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-qwordu.json"
# wc in số kèm ký tự lạ (wc.exe Windows in CRLF): `$((rawb))` lỗi cú pháp số học thì bash bỏ cả khối cổng push,
# guard không in gì và push lên main chạy không hỏi (reviewer PR #72). Lệnh 60000 ký tự có `ệ`, cwd trên main.
mkdir -p "$tmp/crwc"
printf '#!/bin/sh\nprintf '"'"'60032\\r\\n'"'"'\n' > "$tmp/crwc/wc"
chmod +x "$tmp/crwc/wc"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \341\273\207' "$on_main"
  for _ in $(seq 600); do printf '%s' aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; done
  printf ' && git push origin HEAD","description":"test"}}\n'
} > "$tmp/crwc.json"
for mode in $modes; do
  out="$(PATH="$tmp/crwc:$PATH" LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/crwc.json" 2>/dev/null)"
  case "$out" in
    *'"ask"'*) ok ;;
    *) bad "guard phải hỏi khi wc in số kèm \\r (push lên main) [$mode] → [$out]" ;;
  esac
  out="$(LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/long-qwordu.json")"
  case "$out" in
    *'push trong lệnh quá dài'*) ok ;;
    *) bad "guard phải đếm PUSH_CMD_MAX theo byte [$mode]: lệnh 108000 ký tự 3 byte → [$out]" ;;
  esac
  # Lệnh gốc quá PUSH_CMD_MAX mà có sẵn `git … push`: hỏi trước khi dựng các dạng (nối dòng, bỏ nháy, Unicode, thân bash -c),
  # mỗi bước một lần grep, sed, awk hay tr trên ~230 KB (24–27 lần trên main, ~0,6 giây trên Linux). Đếm qua wrapper.
  if [ ! -x "$tmp/fkcnt/grep" ]; then
    mkdir -p "$tmp/fkcnt"
    for t in grep sed awk tr; do
      printf '#!/bin/sh\necho %s >> "%s"\nexec "%s" "$@"\n' "$t" "$tmp/fkcnt.log" "$(command -v "$t")" > "$tmp/fkcnt/$t"
      chmod +x "$tmp/fkcnt/$t"
    done
  fi
  : > "$tmp/fkcnt.log"
  out="$(PATH="$tmp/fkcnt:$PATH" LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/long-qwordu.json")"
  nfk="$(grep -c . "$tmp/fkcnt.log")"
  case "$out" in
    *'push trong lệnh quá dài'*) assert "PUSH_CMD_MAX hỏi trước khi dựng các dạng [$mode] → $nfk lần grep/sed/awk/tr" in_range "$nfk" 1 10 ;;
    *) bad "guard phải hỏi vì PUSH_CMD_MAX (có bọc grep/sed/awk/tr) [$mode] → [$out]" ;;
  esac
  out="$(KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/long-dotparts.json" 2>&1)"
  case "$out" in
    *'hơn 60000 thành phần'*) ok ;;
    *) bad "guard phải hỏi vì trần PART_MAX trước khi cd tới hàng trăm nghìn thành phần [$mode] (cwd $tmp/dz) → [$out]" ;;
  esac
  # Chạm PART_MAX ngay sau lượt đọc đầu thì thôi đọc (như DIR_MAX): đọc thêm các lượt rồi mới chạm trần (qua ngân sách
  # UQW_MAX ở lượt thứ 4) mất ~0,7 giây trên Linux, runner Windows chậm chạm ngân sách thời gian trước và hỏi với lý do
  # khác (ca PART_MAX "mọi độ dài cwd" bên dưới đỏ chập chờn trên main, CI 7d9c0a0). Đếm số lần grep vòng -C: đúng một.
  if [ ! -x "$tmp/grepcnt/grep" ]; then
    mkdir -p "$tmp/grepcnt"
    printf '#!/bin/sh\necho "grep $*" >> "%s"\nexec "%s" "$@"\n' "$tmp/grepcnt.log" "$(command -v grep)" > "$tmp/grepcnt/grep"
    chmod +x "$tmp/grepcnt/grep"
  fi
  : > "$tmp/grepcnt.log"
  out="$(PATH="$tmp/grepcnt:$PATH" KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/long-dotparts.json" 2>&1)"
  ngd="$(grep -c -e '--chdir' "$tmp/grepcnt.log")"
  case "$out" in
    *'hơn 60000 thành phần'*) assert "PART_MAX: thôi đọc sau lượt đầu chạm trần [$mode] → $ngd lần grep vòng -C" [ "$ngd" -eq 1 ] ;;
    *) bad "guard phải hỏi vì trần PART_MAX (có bọc grep) [$mode] (cwd $tmp/dz) → [$out]" ;;
  esac
  # Lý do không được phụ thuộc chỗ nào làm ngân sách công vượt trước (CI macOS PR #84: cwd /var/folders/… thì bước kiểm
  # sau expand_dir vượt trước nb_add, lý do mất "thành phần"). Chạy lại với cwd dài thêm 1..40 ký tự (chỉ lượt auto).
  if [ "$mode" = auto ]; then
    pad=""
    dpok=1
    for _ in $(seq 40); do
      pad="${pad}d"
      mkdir -p "$tmp/dp/$pad/dz/a"
      out="$(sed "s|\"cwd\":\"[^\"]*\"|\"cwd\":\"$tmp/dp/$pad/dz\"|" "$tmp/long-dotparts.json" | "$hooks/guard-irreversible.sh" 2>&1)"
      case "$out" in
        *'hơn 60000 thành phần'*) ;;
        *) bad "guard phải hỏi vì trần PART_MAX với mọi độ dài cwd (cwd $tmp/dp/$pad/dz) → [$out]"; dpok=""; break ;;
      esac
    done
    [ -n "$dpok" ] && ok
  fi
  # BYTE_MAX đếm cận trên byte (reviewer PR #69): tên toàn ký tự 3 byte (ệ, U+1EC7): đếm ký tự thì dưới trần (đọc tới
  # nhánh main), đếm byte thì quá trần. Không dùng ký tự ngoài BMP (U+1D538): trên Git Bash guard
  # vẫn đọc tới nhánh main dù bash ở đó khớp mẫu ngoài ASCII (CI Windows PR #70), nguyên nhân chưa rõ (4.3).
  # LC_ALL=C.UTF-8: ở locale C bản đếm ký tự cũng đếm byte, ca này mất tác dụng (reviewer PR #70).
  out="$(LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/long-dotchain4.json")"
  # Lý do đúng của BYTE_MAX, không chỉ "nối dồn quá dài": từ PR #84 ngân sách UQW_MAX cũng ra chữ đó, bỏ phép nhân 4
  # trong nb_add vẫn hỏi qua ngân sách mà ca này không còn bắt được (reviewer PR #84).
  case "$out" in
    *'hơn 2000000 byte'*) ok ;;
    *) bad "guard phải đếm BYTE_MAX theo byte [$mode]: chuỗi cd nối dồn tên ký tự 3 byte → [$out]" ;;
  esac
  # Lượt ARG_PS trùng ARG_BS (lệnh không có `\`): cộng lại bộ đếm sau lượt đầu là quá BYTE_MAX, khỏi đọc lại (567 → ≤ 300
  # vòng cd); `cd ..` nối vào cur khỏi resolve_dir (quét lại đường dài: ~0,8 giây trên Linux ở UTF-8 trên main).
  if [ -z "$win" ]; then
    guard_trace "$tmp/long-dotchain4.json" C.UTF-8
    case "$gt_out" in
      *'hơn 2000000 byte'*)
        n1="$(gt_count '^\+ ncd=[0-9]+$')"
        n4="$(gt_count '^\+ resolve_dir ')"
        assert "dotchain4: chạm BYTE_MAX sau một lượt [$mode] → $n1 vòng cd" in_range "$n1" 200 300
        assert "dotchain4: cd .. khỏi resolve_dir [$mode] → $n4 lần gọi" [ "$n4" -le 8 ] ;;
      *) bad "guard phải đếm BYTE_MAX theo byte (xtrace) [$mode] → [$gt_out]" ;;
    esac
  fi
  case "$(KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/long-dotchain.json")" in
    *'nối dồn quá dài'*) ok ;;
    *) bad "guard phải hỏi vì trần BYTE_MAX trước khi gom hết chuỗi cd nối dồn [$mode]" ;;
  esac
done
# Phép gán ~190 KB trước cd: last_arg chạy regex bậc hai theo độ dài từ không có dấu cách (reviewer 4.10).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"x=' "$work"
  for _ in $(seq 1900); do printf '%s' aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; done
  printf ' cd \\"%s\\" && git push","description":"test"}}\n' "$on_main"
} > "$tmp/long-assign.json"
# Mỗi dòng một $'…' gần 16 KB (dưới ngưỡng bỏ qua của từng dòng), 17 dòng: phép giải $'…' của dạng xé chữ đọc từng ký tự
# bằng length/substr, bậc hai theo độ dài, 278 KB mất 18 giây với bash 3.2 và awk BWK (main 1,3 giây; reviewer PR #60).
# Nay 15 và 12 dòng (~246 KB): dưới RAW_MAX, để ca vẫn đi qua phép giải thay vì bị trần hỏi trước (reviewer PR #85).
# Bộ đọc thân backtick: một regex trên cả dòng nhiều `${` từng chậm bậc hai trên mawk (54 KB mất 10 giây; reviewer).
printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo `x`; echo %s; git push --force"}}\n' "$work" "'$(printf '${%.0s' $(seq 27000))'" > "$tmp/long-btbrace.json"
long_input 'npm run deploy' "$work" " \$'$(printf 'A%.0s' $(seq 16370))'" 15 > "$tmp/long-ansi.json"
long_input 'npm run deploy' "$work" " \$'$(printf '\\\\\\\\x41%.0s' $(seq 4090))'" 12 > "$tmp/long-ansiesc.json"
# Glob ba chữ *{*,*}* của case chạy bậc ba trên bash 3.2: 4000 `{,` (8 KB) mất 22 giây, here-doc CSV 190 KB sau
# awk '{…}' mất 6 giây (main 1 giây; reviewer PR #60). long-brace là ca canh glob dưới timeout 10 giây (bản bậc ba 18
# giây); long-csv chỉ canh thêm đường here-doc dài (bản bậc ba ~8–10 giây, dưới timeout; reviewer PR #85).
printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo %s; git push --force origin x","description":"test"}}\n' \
  "$work" "$(printf '{,%.0s' $(seq 4000))" > "$tmp/long-brace.json"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"awk -F, '"'"'{print $1}'"'"' <<EOF' "$work"
  printf '\\na,b,c,d,%s' $(seq 17000) # dưới RAW_MAX (reviewer PR #85)
  printf '\\nEOF\\ngit push --force origin x","description":"test"}}\n'
} > "$tmp/long-csv.json"
# Reviewer PR #64: dòng mở ngoặc nhọn của dz2 phình theo tích (`{a,…×3000}{b,…×3000}` thành 9 triệu từ), và tìm biên từ
# bằng substr từng ký tự là bậc hai trên awk BWK (dòng JSON 60 KB có `{…,…}`, 2000 `{a,b}` liền nhau).
printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo {%s}{%s}; git push --force origin x","description":"test"}}\n' \
  "$work" "$(printf 'a,%.0s' $(seq 3000))a" "$(printf 'b,%.0s' $(seq 3000))b" > "$tmp/long-braceprod.json"
printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo %s; git push --force origin x","description":"test"}}\n' \
  "$work" "$(printf '{a,b}%.0s' $(seq 2000))" > "$tmp/long-bracewords.json"
printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"curl -d '"'"'{\\"m\\":{\\"w\\":1,\\"h\\":2},\\"i\\":\\"%s\\"}'"'"' https://example.com; git push --force origin x","description":"test"}}\n' \
  "$work" "$(printf 'QUJD%.0s' $(seq 15000))" > "$tmp/long-bracejson.json"
# Reviewer PR #64 lần 2: trần từng dòng không đủ, 950 dòng ngắn mỗi dòng mở ra ~9 KB làm $cmd thành 7,5 MB, bash 3.2 quét
# lại ba lần quá 10 giây (main 1,8 giây). Đuôi force-push, và đuôi cd vào repo ở main rồi push.
bl="echo $(printf 'p%.0s' $(seq 30)){$(printf 'a,%.0s' $(seq 31))a}$(printf '{b,b,b,b,b,b,b,b}%.0s' $(seq 8))"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  printf "$bl"'\\n%.0s' $(seq 950)
  printf 'git push --force origin x","description":"test"}}\n'
} > "$tmp/long-bracelines.json"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  printf "$bl"'\\n%.0s' $(seq 843)
  printf 'cd \\"%s\\" \\u0026\\u0026 git push","description":"test"}}\n' "$on_main"
} > "$tmp/long-bracelinesm.json"
# Reviewer PR #64 lần 3: match(h, /[^[:space:]]*$/) bậc hai trên awk BWK và mawk (không neo được regex kết bằng $). 17 dòng
# `echo A×4059 {,}×8` (mỗi dòng 4096 ký tự) rồi `rm -rf ~`: 69 KB mà quá 10 giây (main 0,3 giây với mawk).
bq="echo $(printf 'A%.0s' $(seq 4059))$(printf ' {,}%.0s' $(seq 8))"
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  printf "$bq"'\\n%.0s' $(seq 17)
  printf 'rm -rf ~","description":"test"}}\n'
} > "$tmp/long-bracepre.json"
# Dưới mọi trần mà chạm hầu hết các dạng (dz, dz2, dzq, dq2, vòng cd): 3444 dòng có $@, biến, $(…), ngoặc nhọn, \" và
# backtick rồi cd vào repo ở main, ~199 KB mất 6,9–7,8 giây với bash 3.2 và awk BWK khi chưa có ngân sách, sát timeout (ngân sách thời gian, 4.3).
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$work"
  # shellcheck disable=SC2016  # $@, $OUT, $(d) là chữ của lệnh
  printf 'echo $@ $OUT \\"$dir\\" $(d) {a,b}{c,d} \\\\\\"q\\\\\\" %s `x`\\n' $(seq 3444)
  printf 'cd \\"%s\\" && git push origin HEAD","description":"test"}}\n' "$on_main"
} > "$tmp/long-umix.json"
# Như long-qcd và long-push nhưng thư mục của phiên ở nhánh khác: guard không hỏi ngay được, phải duyệt mọi cd tới repo ở main.
long_qinput "cd \\\"$on_main\\\"; cd x\\\"" "$work" > "$tmp/long-qcdw.json"
long_input "cd \\\"$on_main\\\" && git push" "$work" > "$tmp/long-pushw.json"
# Dòng nối rất dài có nháy và `:` sau git push: luật refspec `:` chậm bậc hai với grep -Ei ở locale UTF-8, và dạng bỏ nháy
# làm cmd dài gấp ba (reviewer của PR sửa nháy xé chữ: 253 KB mất 13,5 giây).
long_colon() {
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"cd \\"%s\\" && git push origin feat/x \\\\' "$work" "$on_main"
  printf "\\\\n'a'\\\\\"b\\\\\" line-%s \\\\\\\\" {1..11000}
  printf '\\nx:y","description":"test"}}\n'
}
long_colon > "$tmp/long-colon.json"
# Mỗi dòng có é, U+2003 và nháy cong, nối dòng bằng \: guard so thêm dạng đã đổi Unicode sang ASCII và hai dạng bỏ nháy.
u_e="$(printf '\303\251')" u_em="$(printf '\342\200\203')" u_lq="$(printf '\342\200\230')" u_rq="$(printf '\342\200\231')"
# Phần cuối dòng là định dạng của printf rồi thành chuỗi JSON: \\" là nháy kép, \\\\ là một dấu \ nối dòng.
long_input 'npm run deploy' "$work" " echo '$u_e' "'\\"x\\"'" a${u_em}b ${u_lq}c${u_rq} "'\\\\' 4000 > "$tmp/long-uni.json"
# Mọi dòng chỉ khớp luật cuối (gh pr merge): xét thứ tự luật trên cả các dòng khớp từng chậm gấp đôi main (reviewer vòng sáu).
long_input 'true' "$work" " echo '$u_e' a${u_em}b gh pr merge I "'\\\\' 4000 > "$tmp/long-ghm.json"
# Thân bash -c có pu…s… dài nhưng không có h: glob *[Pp]*[Uu]*[Ss]*[Hh]* chạy bậc bốn trên bash 3.2 (775 byte mất 17,7 giây
# trên /bin/bash của macOS; Linux không thấy). Chạy guard bằng /bin/bash ở job portable của macOS.
printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"bash -c '"'"'echo %s%s'"'"'; git push --force origin x","description":"test"}}\n' \
  "$work" "$(printf 'pu%.0s' {1..180})" "$(printf 's%.0s' {1..180})" > "$tmp/long-pushc.json"
# Thân 40 KB toàn chữ p: regex không neo [Pp].*[Uu].*[Ss].*[Hh] của glibc thử lại từ mọi chữ p, bậc hai (11 giây; reviewer
# vòng bảy).
printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"bash -c %s; git push --force origin x","description":"test"}}\n' \
  "$work" "$(printf 'p%.0s' $(seq 40000))" > "$tmp/long-pppp.json"
# Thân quá ngân sách (hỏi vì thư mục chưa biết), rồi `g\it -x` ×6000: dạng bỏ nháy thành `git -x git -x …`, grep cổng push ở
# locale UTF-8 chậm bậc hai trên dòng đó (11 giây; main 0,2 giây; reviewer vòng tám).
printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"bash -c '"'"'echo push %s'"'"'; %s-xpush","description":"test"}}\n' \
  "$work" "$(printf 'a%.0s' $(seq 9000))" "$(printf 'g\\\\it -x %.0s' $(seq 6000))" > "$tmp/long-gitx.json"
long_qinput 'echo \"cd x' "$on_main" > "$tmp/long-qecho.json"
# 250 dòng `bash -c '<259 đoạn>' \` sau `npm run deploy \`: mỗi thân giải riêng thì dưới giới hạn, nhưng cộng lại (và
# lặp ở ba dạng nối dòng) từng mất 23 giây (reviewer của PR giải thân bash -c). Guard phải hỏi deploy kịp, cả khi
# thân có chữ push (thân được giải tới hết ngân sách).
long_shc() {
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"npm run deploy \\\\\\n' "$work"
  for _ in {1..250}; do
    printf "bash -c 'c"
    printf "'\\\\\\\\''c%.0s" {1..130}
    printf '%s' "$1"
    printf "' \\\\\\\\\\\\n"
  done
  printf 'true","description":"test"}}\n'
}
long_shc '' > "$tmp/long-shc.json"
long_shc ' push' > "$tmp/long-shcp.json"
# Claude Code dừng hook chạy quá timeout trong settings.json rồi cho lệnh chạy mà KHÔNG hỏi, nên guard
# chạy với đúng giới hạn đó (cần perl; không có thì không giới hạn). macOS từng mất hàng phút ở đây.
guard_timeout="$(awk '/guard-irreversible\.sh/ { f = 1 } f && match($0, /"timeout"[ \t]*:[ \t]*[0-9]+/) {
  t = substr($0, RSTART, RLENGTH); gsub(/[^0-9]/, "", t); print t; exit }' "$root/.claude/settings.json" 2>/dev/null)"
guard_timeout="${guard_timeout:-10}"
# Dừng cả nhóm tiến trình: grep hay sed con còn chạy sẽ giữ stdout, $(...) phải đợi nó.
hook_limit() {
  command -v perl >/dev/null 2>&1 || { "$@"; return; }
  perl -e '$t = shift; $p = fork; defined $p or die "fork: $!";
    if (!$p) { setpgrp(0, 0); exec @ARGV or exit 127 }
    $SIG{ALRM} = sub { kill "KILL", -$p; waitpid $p, 0; exit 142 };
    alarm $t; waitpid $p, 0; exit($? & 127 ? 128 + ($? & 127) : $? >> 8)' "$guard_timeout" "$@"
}
# guard_gaps <json> <mode> [biến=giá trị…]: chẩn đoán khi một ca canh thời gian đỏ. Chạy lại guard với dấu thời gian ở mỗi
# mốc budget (EPOCHREALTIME, bash ≥ 5; không có thì không đo), trần 30 giây, in tổng và ba khoảng dài nhất giữa hai mốc
# (số dòng của guard). Đặt ở đầu thông báo đỏ: test-install chỉ in 300 ký tự đầu mỗi dòng đỏ của lần chạy trong repo đích
# (long-xassign đỏ ở đó trên CI Linux mà lần chạy chính cùng job xanh; PR #91–#94). Thêm dấu ở đầu và sau `wait` của mỗi
# lần git_branch (thư mục, mã thoát) và ở ask_exit, in ngay sau "sau mốc cuối": long-manydotdot của test-install trên CI
# Windows mất 5,5 giây sau mốc cuối (PR #164, main 0967b48) mà T-j cho thấy git treo vẫn bị giết, nên cần biết bước nào.
guard_gaps() {
  local j="$1" m="$2" d="$tmp/gprof" t0 t1
  shift 2
  [ -n "${EPOCHREALTIME:-}" ] || { printf 'không đo được (bash %s)' "$BASH_VERSION"; return; }
  mkdir -p "$d"
  cp "$hooks/lib.sh" "$d/lib.sh"
  sed 's/^budget() { /budget() { printf "B %s %s\\n" "$EPOCHREALTIME" "${BASH_LINENO[0]}" >\&2; /' \
    "$hooks/guard-irreversible.sh" |
    awk '/^git_branch\(\) \{/ { print; ig = 1; next }
      ig && /^  if \[ "\$t" -lt 1 \]/ { print "  [ \"$t\" -ge 1 ] || printf \"GQ %s\\n\" \"$EPOCHREALTIME\" >&2"; print
        print "  printf \"G0 %s %s\\n\" \"$EPOCHREALTIME\" \"$PWD\" >&2"; next }
      ig && /^  rc=\$\?$/ { print; print "  printf \"G1 %s %s\\n\" \"$EPOCHREALTIME\" \"$rc\" >&2"; next }
      ig && /^}/ { ig = 0 }
      /^ask_exit\(\) \{/ { print; print "  printf \"A %s\\n\" \"$EPOCHREALTIME\" >&2"; next }
      { print }' > "$d/g.sh"
  chmod +x "$d/g.sh"
  t0="$EPOCHREALTIME"
  env LC_ALL=C.UTF-8 KIT_JSON_TOOL="$m" "$@" bash -c 'guard_timeout=30; '"$(declare -f hook_limit)"'; hook_limit "$0"' \
    "$d/g.sh" < "$j" > "$d/out" 2> "$d/log"
  t1="$EPOCHREALTIME"
  awk -v s="$t0" -v e="$t1" '$1 == "B" { g = $2 - (pt == "" ? s : pt); k = (pl == "" ? "đầu" : pl) "->" $3
      n++; gap[n] = g; key[n] = k; pt = $2; pl = $3 }
    $1 == "G0" { g0 = $2; gd = $0; sub(/^G0 [^ ]* /, "", gd); g0b = pt }
    $1 == "G1" && g0 != "" { d = $2 - g0; if (d > gmax) { gmax = d; gdir = gd; grc = $3 } lg0 = g0; lg1 = $2; lgb = g0b; g0 = "" }
    $1 == "GQ" { gq++ }
    $1 == "A" { at = $2 }
    END { printf "tổng %.2fs", e - s
      if (pt != "") printf "; sau mốc cuối %.2fs", e - pt
      if (gmax != "") printf "; git dài nhất %.2fs (rc %s, …%s)", gmax, grc, substr(gdir, length(gdir) > 24 ? length(gdir) - 23 : 1)
      if (gq) printf "; %d lần hết hạn trước khi gọi git", gq
      if (pt != "") {
        if (g0 != "") printf "; git cuối chưa xong (bắt đầu %.2fs sau mốc cuối)", g0 - pt
        else if (lg0 != "" && lgb == pt) printf "; git cuối %.2f→%.2fs sau mốc cuối", lg0 - pt, lg1 - pt
        if (at != "") printf "; ask %.2fs sau mốc cuối", at - pt
      } else if (at != "") printf "; ask %.2fs sau đầu", at - s
      printf "; %d mốc", n
      for (r = 0; r < 3; r++) { b = 0; for (i = 1; i <= n; i++) if (!(i in used) && (b == 0 || gap[i] > gap[b])) b = i
        if (b) { used[b] = 1; printf "; %s %.2fs", key[b], gap[b] } } }' "$d/log"
}
# Fixture canh thời gian phải nằm dưới RAW_MAX, không thì trần hỏi trước và ca không còn đi qua đường code nó canh
# (reviewer PR #85: long-ansi, long-ansiesc, long-csv từng vượt). long-qword490 cố ý trên trần.
raw_max="$(awk -F= '/^RAW_MAX=/ { print $2; exit }' "$hooks/guard-irreversible.sh")"
for f in long-deploy long-push long-cont long-qcd long-qecho long-shc long-shcp long-qcdw long-pushw long-colon long-uni long-ghm long-pushc long-pppp long-gitx long-manycd long-manydot long-manycd6k long-manycdalt long-manygitc long-gitcq long-gitcexp long-gitcuq long-cduq long-manydotdot long-dotparts long-dotchain long-bscd long-qword long-basho long-bashou long-xassign long-xassignu long-xassigni long-xassigns long-xassigniq long-cdui long-cdus long-cdup long-uquote long-uquoteq long-xassignq long-uquoteqe long-cddq long-qwordu long-assign long-btbrace long-ansi long-ansiesc long-brace long-csv long-braceprod long-bracewords long-bracejson long-bracelines long-bracelinesm long-bracepre long-umix long-gitcuq66 long-dq2un long-dzcap long-dzcjoin long-cdredir long-cdredira long-cdredirb long-cdredirc long-cdredird long-cdredire long-cdredirf long-cdredirg long-cdhtml long-cdattdup; do
  sz="$(wc -c < "$tmp/$f.json" | tr -d ' \t\r')"
  assert "fixture $f ($sz byte) phải dưới RAW_MAX ($raw_max)" [ "$sz" -le "$raw_max" ]
done
for mode in $modes; do
  for f in long-deploy long-push long-cont long-qcd long-qecho long-shc long-shcp long-qcdw long-pushw long-colon long-uni long-ghm long-pushc long-pppp long-gitx long-manycd long-manydot long-manycd6k long-manycdalt long-manygitc long-gitcq long-gitcexp long-gitcuq long-cduq long-manydotdot long-dotparts long-dotchain long-bscd long-qword long-qword490 long-basho long-bashou long-xassign long-xassignu long-xassigni long-xassigns long-xassigniq long-cdui long-cdus long-cdup long-uquote long-uquoteq long-xassignq long-uquoteqe long-cddq long-qwordu long-assign long-btbrace long-ansi long-ansiesc long-brace long-csv long-braceprod long-bracewords long-bracejson long-bracelines long-bracelinesm long-bracepre long-umix long-cdredir long-cdredira long-cdredirb long-cdredirc long-cdredird long-cdredire long-cdredirf long-cdredirg long-cdhtml long-cdattdup; do
    my_half || continue
    # Locale UTF-8 (mặc định trên macOS và đa số Linux): phép cắt chuỗi của bash chậm hơn ở locale C nhiều lần.
    out="$(LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" hook_limit "$hooks/guard-irreversible.sh" < "$tmp/$f.json" 2>/dev/null)"
    case "$out" in
      *'"permissionDecision":"ask"'*) ok ;;
      *) bad "guard phải hỏi trong ${guard_timeout} giây [$mode] $f [$(guard_gaps "$tmp/$f.json" "$mode")]: lệnh dài hơn pipe buffer ($(wc -c < "$tmp/$f.json") byte, input: $(head -c 160 "$tmp/$f.json")...) → [$out]" ;;
    esac
  done
done
for mode in $modes; do
  out="$(LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" guard_timeout=5 hook_limit "$hooks/guard-irreversible.sh" < "$tmp/long-gitcuq66.json" 2>/dev/null)"
  case "$out" in
    *'"permissionDecision":"ask"'*) ok ;;
    *) bad "guard phải hỏi trong 5 giây [$mode]: 740 git -C có 66 đoạn nháy (từ quá 64 đoạn không được bỏ qua ngân sách) → [$out]" ;;
  esac
  out="$(LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" hook_limit "$hooks/guard-irreversible.sh" < "$tmp/long-dzcjoin.json" 2>/dev/null)"
  case "$out" in
    *'"permissionDecision":"ask"'*) ok ;;
    *) bad "guard phải hỏi [$mode]: 15 chuỗi nối ~3,9 KB rồi git -C có dấu cách và push xé bằng backtick (dzq của dzc, dzc2 tính riêng) → [$out]" ;;
  esac
  out="$(LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" hook_limit "$hooks/guard-irreversible.sh" < "$tmp/long-dzcap.json" 2>/dev/null)"
  case "$out" in
    *'"permissionDecision":"ask"'*) ok ;;
    *) bad "guard phải hỏi [$mode]: chuỗi nối dòng ~77 KB rồi git -C có dấu cách và push xé bằng backtick (dzq không được bỏ vì chuỗi gộp) → [$out]" ;;
  esac
  out="$(LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" hook_limit "$hooks/guard-irreversible.sh" < "$tmp/long-dq2un.json" 2>/dev/null)"
  case "$out" in
    *'"permissionDecision":"ask"'*) ok ;;
    *) bad "guard phải hỏi [$mode]: lệnh ~55 KB có en dash và thân bash -c ~7 KB rồi force-push sau user.name có nháy thoát (dq2 không được bỏ vì thân giải lần hai) → [$out]" ;;
  esac
  out="$(LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" guard_timeout=3 hook_limit "$hooks/guard-irreversible.sh" < "$tmp/long-raw4m.json" 2>/dev/null)"
  case "$out" in
    *'lệnh quá dài để kiểm kịp'*) ok ;;
    *) bad "guard phải hỏi trong 3 giây vì RAW_MAX [$mode]: lệnh ~4 MB rồi git -C <repo ở main> push → [$out]" ;;
  esac
  out="$(KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/long-raw300k.json" 2>/dev/null)"
  case "$out" in
    *'lệnh quá dài để kiểm kịp'*) ok ;;
    *) bad "guard phải hỏi vì RAW_MAX [$mode]: lệnh ~300 KB → [$out]" ;;
  esac
  out="$(LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" "$hooks/guard-irreversible.sh" < "$tmp/long-raw300ku.json" 2>/dev/null)"
  case "$out" in
    *'lệnh quá dài để kiểm kịp'*) ok ;;
    *) bad "guard phải đếm RAW_MAX theo byte [$mode]: 100000 ký tự 3 byte → [$out]" ;;
  esac
done
git -C "$tmp/dec main" update-ref refs/remotes/origin/HEAD HEAD
expect_guard ask 'git checkout HEAD && git merge feat/x' "$tmp/dec main"
git -C "$tmp/dec main" update-ref -d refs/remotes/origin/HEAD
# Xuống dòng sau && là cùng một chuỗi; nối dòng giữa git và merge thì không đếm được số lần merge.
expect_guard allow "cd \"../dec feat\" && \\${nl}  git merge main" "$tmp/dec main"
expect_guard allow "cd \"../dec feat\" &&${nl}git merge main" "$tmp/dec main"
expect_guard ask "git checkout feat/q && git merge main && git checkout main && git -c user.name=x \\${nl}  merge --no-ff feat/q" "$tmp/dec main"
# Lệnh cd, checkout có điều kiện, chữ trong comment: merge vẫn chạy trên nhánh chính.
for c in "if [ -f nofile ]; then${nl}  cd \"../dec feat\"${nl}fi${nl}git merge feat/x" "npm test && cd \"../dec feat\"${nl}git merge feat/x" \
  "if true; then${nl}git checkout feat/q${nl}fi${nl}git merge feat/x" "# sau khi git checkout feat/q${nl}git merge feat/x"; do
  expect_guard ask "$c" "$tmp/dec main"
done
# Bộ đọc chỗ merge chạy có vài bước bậc hai (`git git git …`, dãy dấu cách dài): không được chạy trên lệnh dài, quá timeout thì
# merge vào main lọt.
for c in "$(printf 'git %.0s' $(seq 24000))" "echo $(printf '%120000s' x)"; do
  # printf của shell, không qua bash_input: đối số dòng lệnh trên Windows tối đa 32 KB.
  out="$(printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"%s; git merge feat/x"}}\n' "$tmp/dec main" "$c" |
    LC_ALL=C.UTF-8 KIT_JSON_TOOL=auto guard_timeout=5 hook_limit "$hooks/guard-irreversible.sh" 2>/dev/null)"
  case "$out" in
    *'"permissionDecision":"ask"'*'nhánh chính'*) ok ;;
    *) bad "guard phải hỏi vì merge vào nhánh chính trong 5 giây: ${#c} byte trước git merge, $(printf '%.20s' "$c")… → [$out]" ;;
  esac
done
# Ngân sách thời gian (4.3): các trần trên đếm việc chứ không đếm giây, máy chậm (runner CI, bash 3.2 + awk BWK) vẫn có thể
# quá timeout của hook dưới mọi trần, và Claude Code cho lệnh chạy mà không hỏi. Guard quá 6 giây thì hỏi; KIT_GUARD_SECS
# (0–5) chỉ hạ ngưỡng, SECONDS từ môi trường bị đặt lại. Chỉ mode auto; git, tr giả chậm để ca tất định.
# tb_guard <ask|allow> <ca> <lệnh> [biến=giá trị…]: guard trong hook_limit, cwd $work; ask thì stdout đúng một dòng JSON có
# lý do ngân sách, allow thì stdout rỗng; stderr luôn rỗng.
tb_guard() {
  local want="$1" name="$2" c="$3" out
  shift 3
  out="$(bash_input "$c" "$work" | hook_limit env "$@" KIT_JSON_TOOL=auto "$hooks/guard-irreversible.sh" 2>"$tmp/tb.err")"
  assert "guard không được in ra stderr (ngân sách $name): $c → $(cat "$tmp/tb.err")" [ ! -s "$tmp/tb.err" ]
  if [ "$want" = allow ]; then
    assert "guard không được chặn (ngân sách $name): $c → $out" [ -z "$out" ]
    return
  fi
  case "$out" in
    *"$nl"*) bad "guard phải in đúng một dòng JSON (ngân sách $name): $c → [$out]" ;;
    '{"hookSpecificOutput":{'*'"permissionDecision":"ask"'*'không kiểm kịp trong'*'}}') ok ;;
    *) bad "guard phải hỏi vì ngân sách thời gian (ngân sách $name): $c → [$out]" ;;
  esac
}
real_git="$(command -v git)"
real_tr="$(command -v tr)"
work_p="$(cd "$work" && pwd -P)"
# Repo riêng (nhánh feature) cho T-d: thư mục con của $work cùng repo với $work nên vòng đọc nhánh khỏi gọi git lại.
[ -d "$tmp/tbslow/.git" ] || new_repo "$tmp/tbslow" feat/x
slow_p="$(cd "$tmp/tbslow" && pwd -P)"
mkdir -p "$tmp/tbtr" "$tmp/tbgit3" "$tmp/tbgit4" "$tmp/tbgit7"
printf '#!/bin/sh\nsleep 2\nexec "%s" "$@"\n' "$real_tr" > "$tmp/tbtr/tr"
printf '#!/bin/sh\nsleep 2\nexec "%s" "$@"\n' "$real_git" > "$tmp/tbgit3/git"
printf '#!/bin/sh\nsleep 7\nexec "%s" "$@"\n' "$real_git" > "$tmp/tbgit7/git"
# Chậm ở mọi thư mục trừ $work, ghi lại thư mục mỗi lần chậm.
printf '#!/bin/sh\nd="$(pwd -P)"\n[ "$d" = "%s" ] || { echo "$d" >> "%s"; sleep 6; }\nexec "%s" "$@"\n' \
  "$work_p" "$tmp/tbgit4.log" "$real_git" > "$tmp/tbgit4/git"
chmod +x "$tmp/tbtr/tr" "$tmp/tbgit3/git" "$tmp/tbgit4/git" "$tmp/tbgit7/git"
# Lần gọi git đầu chậm 4 giây (một lần cho mỗi ca), ở $tmp/tbslow chậm 6 giây.
mkdir -p "$tmp/tbgit46"
printf '#!/bin/sh
[ -e "%s" ] || { : > "%s"; sleep 4; }
[ "$(pwd -P)" = "%s" ] && sleep 6
exec "%s" "$@"
' \
  "$tmp/tbgit46.once" "$tmp/tbgit46.once" "$slow_p" "$real_git" > "$tmp/tbgit46/git"
chmod +x "$tmp/tbgit46/git"
tb_guard ask 'T-a: ngưỡng 0' 'git status' KIT_GUARD_SECS=0
tb_guard ask 'T-b: SECONDS âm từ môi trường' 'git status' SECONDS=-999999 KIT_GUARD_SECS=0
tb_guard ask 'T-c: tr chậm' "echo 'hi'" PATH="$tmp/tbtr:$PATH" KIT_GUARD_SECS=1
# Mốc ở đầu vòng đọc nhánh: đọc $tmp/tbslow (6 giây) thì quá ngưỡng 5, không đọc tiếp $tmp/axb. SECONDS nguyên giây nên
# ngưỡng 5 bật trong (4, 5]: guard phải tới vòng đọc nhánh trong 4 giây (biên cho Git Bash), tổng ~6 giây dưới hook_limit.
: > "$tmp/tbgit4.log"
tb_guard ask 'T-d: vòng đọc nhánh' "cd \"$tmp/tbslow\"; cd \"$tmp/axb\"; cd \"$work\" && git push origin HEAD" \
  PATH="$tmp/tbgit4:$PATH" KIT_GUARD_SECS=5
assert "guard phải đọc nhánh ở $slow_p trước khi chạm ngân sách → $(cat "$tmp/tbgit4.log")" \
  grep -qx -- "$slow_p" "$tmp/tbgit4.log"
if grep -q -- axb "$tmp/tbgit4.log"; then
  bad "guard phải dừng đọc nhánh khi chạm ngân sách, không đọc $tmp/axb → $(cat "$tmp/tbgit4.log")"
else
  ok
fi
# KIT_GUARD_SECS chỉ hạ ngưỡng: 9 bị bỏ qua, git 7 giây thì vẫn hỏi trước timeout 10 giây.
tb_guard ask 'T-e: KIT_GUARD_SECS=9 bị bỏ qua' "cd \"$work\" && git push origin HEAD" PATH="$tmp/tbgit7:$PATH" KIT_GUARD_SECS=9
# Ngưỡng không quá chặt: hai lần git 2 giây (thư mục của phiên và $tmp/axb, hai repo nhánh feature) vẫn cho qua.
tb_guard allow 'T-f: hai lần git 2 giây vẫn cho qua' "cd \"$tmp/axb\" && git push origin HEAD" PATH="$tmp/tbgit3:$PATH"
# Một lần git không ngắt được bằng mốc: bắt đầu một lần git chậm khi đã dùng ~4 giây thì quá timeout 10 giây (CI
# Windows: một lần git 5,6 giây ở vòng đọc nhánh, guard_gaps PR #95). git_branch giết git chưa xong ở giây TMAX + 2: hỏi
# sau ~8 giây. git giả là script có sleep con: phải giết cả nhóm tiến trình, không thì $(…) đợi sleep.
rm -f "$tmp/tbgit46.once"
tb_guard ask 'T-g: không bắt đầu git chậm sau mốc' "cd \"$tmp/tbslow\" && git push origin HEAD" PATH="$tmp/tbgit46:$PATH"
# T-i: hạn chót GDEAD tính theo giây thật. SECONDS đếm ranh giới giây đồng hồ, nên có thể kém giây thật gần một giây:
# git_branch gọi lúc 0,95 giây thấy SECONDS=0 và ngủ GDEAD giây trọn, nên giết git ở giây ~8,95 chứ không phải 8. Cộng khởi động và thoát trên Windows là quá timeout
# 10 giây (long-manydotdot của test-install trên CI Windows của PR #158: tổng 10,1–10,2 giây, 5,5 giây sau mốc cuối). tr giả ngủ
# 0,6 giây (ba lần gọi ở bước đếm byte và đọc JSON, input trên RAW_MAX/6) trước lần đọc nhánh đầu: git bắt đầu ở ~1,85
# giây, SECONDS=1. git giả không bao giờ xong. Bản sai trả lời ở ~GDEAD + 0,85 giây, bản đúng ở ~GDEAD − 0,15. SECONDS của
# bash đếm ranh giới giây đồng hồ (time() trừ lúc đặt), nên perl đợi tới đầu một giây đồng hồ rồi mới chạy guard: bản đúng
# giết git trước giây GDEAD tính từ lúc đó dù git bắt đầu lúc nào. Ca chỉ đỏ oan nếu env + bash khởi động lâu hơn ~0,9 giây
# hay phần sau khi giết (wait, ask_exit, thoát) lâu hơn ~0,5 giây. Đo bằng perl (bash 3.2 không có EPOCHREALTIME); perl không
# có Time::HiRes thì bỏ qua. Trên Git Bash chỉ kiểm guard hỏi, không kiểm số giây: mỗi lần gọi tr giả tốn thêm 0,1–0,2 giây
# nên lúc git bắt đầu gần như ngẫu nhiên trong giây, và fork, thoát tiến trình trên Cygwin có thể quá 0,5 giây (reviewer).
# Linux và macOS vẫn bắt bản sai (~8,85 so với ~7,85).
mkdir -p "$tmp/tbtr09" "$tmp/tbgitinf"
printf '#!/bin/sh\nsleep 0.6\nexec "%s" "$@"\n' "$real_tr" > "$tmp/tbtr09/tr"
printf '#!/bin/sh\nsleep 30\n' > "$tmp/tbgitinf/git"
chmod +x "$tmp/tbtr09/tr" "$tmp/tbgitinf/git"
# JSON dựng bằng printf vào file: lệnh ~45 KB quá giới hạn đối số của python.exe trên Windows (~32K ký tự, như long-blob).
# perl chuyển stdout của guard vào $tmp/ti.out, stderr vào $tmp/ti.err, và chỉ in số giây ra stdout của nó.
if perl -MTime::HiRes -e 1 >/dev/null 2>&1; then
  {
    printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo ' "$work"
    printf 'x%.0s' $(seq 45000)
    printf '; git push origin HEAD","description":"test"}}\n'
  } > "$tmp/ti.json"
  el="$(TI_OUT="$tmp/ti.out" TI_ERR="$tmp/ti.err" \
    perl -MTime::HiRes=time,sleep -e 'open(my $o, ">&", \*STDOUT) or die; open(STDOUT, ">", $ENV{TI_OUT}) or die;
      open(STDERR, ">", $ENV{TI_ERR}) or die; sleep(0.01) while time - int(time) > 0.05; $t0 = time; system @ARGV;
      printf $o "%.2f", time - $t0' \
      env PATH="$tmp/tbtr09:$tmp/tbgitinf:$PATH" KIT_JSON_TOOL=auto "$hooks/guard-irreversible.sh" < "$tmp/ti.json")"
  case "$(cat "$tmp/ti.out")" in
    '{"hookSpecificOutput":{'*'"permissionDecision":"ask"'*'không kiểm kịp trong'*'}}') ok ;;
    *) bad "T-i: guard phải hỏi vì ngân sách khi git treo → [$(cat "$tmp/ti.out")] $(cat "$tmp/ti.err")" ;;
  esac
  gdead="$(awk -F= '/^TMAX=/ { t = $2 } /^GDEAD=/ { match($0, /\+ *[0-9]+/); print t + substr($0, RSTART + 1, RLENGTH - 1); exit }' \
    "$hooks/guard-irreversible.sh")"
  case "$(uname -s)" in
    MINGW* | MSYS* | CYGWIN*) ;;
    *) assert "T-i: git treo được giết trước giây GDEAD thật ($gdead) dù SECONDS kém giây thật: guard trả lời sau ${el} giây" \
         awk -v e="$el" -v g="$gdead" 'BEGIN { exit !(e != "" && e + 0 <= g + 0.5) }' ;;
  esac
fi
# T-j (chỉ Git Bash/Cygwin): git thật trên Windows là git.exe, tiến trình Windows thuần, khác git giả bằng sh của T-g, T-h, T-i.
# Git giả ở đây exec PING.EXE (Windows thuần, giữ stdout ~19 giây): lần giết của git_branch phải dừng được nó để guard hỏi
# trong timeout. CI Windows của PR #165 cho thấy kill của MSYS dừng được (giả thuyết kill không dừng git.exe sai), nên
# long-manydotdot quá 10 giây (5,5 giây sau mốc cuối, PR #164, main 0967b48) có nguyên nhân khác; guard_gaps in thêm từng
# lần git_branch để tìm. Ca này giữ lại để canh hồi quy.
case "$OSTYPE" in
  msys* | cygwin*)
    # PING.EXE của Windows theo SYSTEMROOT, không theo PATH: MSYS2/Cygwin có inetutils thì `ping` trong PATH là bản MSYS.
    winping="$(cygpath -u "${SYSTEMROOT:-C:/Windows}/System32/PING.EXE" 2>/dev/null)"
    case "$winping" in
      /*)
        mkdir -p "$tmp/tbgitwin"
        printf '#!/bin/sh\nexec "%s" -n 20 127.0.0.1\n' "$winping" > "$tmp/tbgitwin/git"
        chmod +x "$tmp/tbgitwin/git"
        tb_guard ask 'T-j: git là tiến trình Windows thuần treo' "cd \"$tmp/tbslow\" && git push origin HEAD" \
          PATH="$tmp/tbgitwin:$PATH"
        ;;
      *) bad "T-j: không đổi được đường PING.EXE của Windows (SYSTEMROOT=${SYSTEMROOT-})" ;;
    esac
    ;;
esac
# T-k: ở thư mục gốc `/`, "$gr/.git" thành "//.git". Cygwin/MSYS đọc `//tên` là máy chủ mạng (UNC) và tra tên mạng, có khi
# vài giây: long-manydotdot (299 `cd ..` qua gốc) của CI Windows PR #165, guard_gaps đo 5,59 giây giữa mốc cuối và lần
# git_branch kế, rồi hỏi ở giây 10,3 (quá timeout). Guard không được tự ghép ra đường bắt đầu bằng `//`. Bản sao guard
# với `[` và `test` là hàm ghi lại mọi đối số bắt đầu bằng `//` (builtin [ vẫn chạy như cũ), mọi hệ điều hành. Tự kiểm
# hàm bằng `-n` (không chạm filesystem: `-e //tên` trên Windows là tra tên mạng thật). Lệnh là `cd / && cd <repo main>`:
# đi qua gốc bằng 3 thư mục, xong dưới 1 giây. Bản đầu dùng long-manydotdot (299 `cd ..`): hàm `[` cộng 299 thư mục làm
# macOS chậm (push run main 09d8855) hết ngân sách 6 giây trước khi tới gốc, guard hỏi vì ngân sách và ca đỏ dù không có
# đường // nào. Dạng ngắn vẫn đỏ với guard trước PR #165 (//.git một lần, //HEAD hai lần).
unc="$tmp/uncg"
mkdir -p "$unc"
cp "$hooks/lib.sh" "$unc/lib.sh"
unc_fn='function [ { local a; for a in "$@"; do case "$a" in //*) printf "UNC %s\n" "$a" >&2 ;; esac; done; builtin [ "$@"; }
function test { [ "$@" ]; }'
{
  printf '%s\n' '#!/usr/bin/env bash' "$unc_fn"
  sed 1d "$hooks/guard-irreversible.sh"
} > "$unc/g.sh"
chmod +x "$unc/g.sh"
out="$(bash -c "$unc_fn"'
[ -n //kit-unc-probe/.git ]' 2>&1)"
assert "T-k: hàm [ của bản sao ghi được đường // (tự kiểm) [$out]" text_grep "$out" -q '^UNC //kit-unc-probe/.git$'
for mode in $modes; do
  out="$(bash_input "cd / && cd \"$on_main\" && git push" "$work" |
    LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" "$unc/g.sh" 2> "$unc/err")"
  # Hỏi vì nhánh main (không vì ngân sách): guard đi hết vòng đọc nhánh, qua thư mục gốc, nên ca không xanh suông (reviewer).
  assert "T-k [$mode]: bản sao guard hỏi vì nhánh main sau cd / [$out]" text_grep "$out" -q 'push khi đang ở nhánh main'
  assert "T-k [$mode]: guard không tự ghép đường // ở thư mục gốc (UNC trên Windows) [$(head -c 300 "$unc/err")]" \
    eval '! grep -q "^UNC " "$unc/err"'
done
# T-l: cd hay `git -C` tương đối từ thư mục gốc (sau `cd /` hay khi cwd là `/`) cũng không được thành `//đường`: bash nối
# thành `/đường`, còn resolve_dir từng nối "/" + "/" + đường. Trên Git Bash, `cd / && cd c/repo && git push` thành
# `//c/repo`: tra tên mạng `c`, rồi `gone` thấy thư mục không có nên bỏ đường, không đọc nhánh của /c/repo (reviewer PR
# #165, #168). `~/x` khi HOME=/ và "$PWD/x" khi đang ở `/` thì bash ghép đúng chữ thành `//x`, guard giữ như bash nên không
# có ở đây (reviewer). Cùng bản sao guard của T-k; lệnh ngắn để máy chậm không hết ngân sách; guard phải hỏi vì nhánh main.
rel="${on_main#/}"
for mode in $modes; do
  for c in "/|cd \"$rel\" && git push" "$work|cd / && cd \"$rel\" && git push" "$work|cd / && git -C \"$rel\" push"; do
    # MSYS đổi đối số `/` truyền cho python.exe thành `C:/Program Files/Git/` (cwd của JSON thành đường Windows không đi
    # qua mount /tmp, `gone` bỏ đường, guard cho qua; reviewer): tắt đổi đường khi dựng JSON, mọi nơi không phải MSYS bỏ qua.
    out="$( (export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'; bash_input "${c#*|}" "${c%%|*}") |
      LC_ALL=C.UTF-8 KIT_JSON_TOOL="$mode" "$unc/g.sh" 2> "$unc/err")"
    assert "T-l [$mode] cwd ${c%%|*}: ${c#*|}: guard hỏi vì nhánh main [$out]" \
      text_grep "$out" -q 'push khi đang ở nhánh main'
    assert "T-l [$mode] cwd ${c%%|*}: ${c#*|}: guard không tự ghép đường // [$(head -c 300 "$unc/err")]" \
      eval '! grep -q "^UNC " "$unc/err"'
  done
done
# Một lần grep của vòng quét cd cũng không ngắt được: tiền tố gán biến của CDA (`x= `×66000, long-xassign) làm nó bậc hai,
# 0,4 giây ở máy 4 CPU nhưng 5,1 giây ở một runner CI Linux (hai dạng là quá 10 giây; PR #96); máy chậm hơn thì một lần là
# quá. grep giả ngủ 11 giây khi mẫu là mẫu quét cd: cd_scan giết nó ở giây TMAX + 2, guard hỏi trước timeout.
mkdir -p "$tmp/tbgrep"
printf '#!/bin/sh\ncase "$*" in *"[A-Za-z_][A-Za-z0-9_]*=[^[:space:];&|]*"*) sleep 11 ;; esac\nexec "%s" "$@"\n' \
  "$(command -v grep)" > "$tmp/tbgrep/grep"
chmod +x "$tmp/tbgrep/grep"
# Lần grep so mọi luật trên cả lệnh cũng vậy: bước dài nhất của guard với lệnh ~199 KB, từng đẩy long-umix quá 10 giây ở một
# runner macOS chậm (PR #192). dead_grep giết nó đúng hạn.
mkdir -p "$tmp/rulegrep"
printf '#!/bin/sh\ncase "$*" in *" -m 1 -e "*) sleep 11 ;; esac\nexec "%s" "$@"\n' "$(command -v grep)" > "$tmp/rulegrep/grep"
chmod +x "$tmp/rulegrep/grep"
out="$(hook_limit env PATH="$tmp/rulegrep:$PATH" KIT_JSON_TOOL=auto "$hooks/guard-irreversible.sh" < "$tmp/long-umix.json" 2>"$tmp/tb.err")"
case "$out" in
  *'"ask"'*'không kiểm kịp'*) assert "grep so luật bị giết đúng hạn: stderr rỗng" [ ! -s "$tmp/tb.err" ] ;;
  *) bad "guard phải hỏi trong ${guard_timeout} giây khi lần grep so luật chậm: long-umix → [$out]" ;;
esac
# Phép gán ngăn bằng \f (hay \v, \r) cũng là [[:space:]] của CDA nhưng awk tách field mặc định không nhận (reviewer PR #97):
# long-xassignf như long-xassign với \f thay khoảng trắng.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"' "$tmp"
  for _ in $(seq 60000); do printf '%s' 'x=\f'; done
  printf '&& cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-xassignf.json"
# Chuỗi định danh dài không có = cũng làm lần grep đó chậm như long-xassign (blob base64 trong echo; reviewer PR #97): đếm
# phép gán không bắt, nên lần grep phải có hạn chót.
{
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"echo \\"' "$tmp"
  for _ in $(seq 47500); do printf '%s' QUJD; done
  printf '\\" > f && cd \\"main repo\\" && git push origin HEAD","description":"test"}}\n'
} > "$tmp/long-blob.json"
for f in long-xassign long-xassignf long-blob; do
  out="$(hook_limit env PATH="$tmp/tbgrep:$PATH" KIT_JSON_TOOL=auto "$hooks/guard-irreversible.sh" < "$tmp/$f.json" 2>"$tmp/tb.err")"
  case "$out" in
    '{"hookSpecificOutput":{'*'"permissionDecision":"ask"'*'}}') ok ;;
    *) bad "T-h: guard phải hỏi trước timeout khi grep quét cd chậm ($f) → [$out] $(cat "$tmp/tb.err")" ;;
  esac
done
# Mẫu lọc nhanh của script deploy từng là `*[pP][wWoO]*[dD]eploy*.ps1*`: bash 3.2 (macOS) dò bậc ba, 11 giây với file JS 120 KB
# toàn `export … port`, quá 40 giây với 50 KB `cmd deploy` (reviewer PR #202). Quá timeout thì DROP TABLE phía sau chạy không hỏi.
long_deploy_glob() { # <đầu lệnh> <dòng> <số dòng>
  printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"Bash","tool_input":{"command":"%s\\n' "$work" "$1"
  awk -v l="$2" -v n="$3" 'BEGIN { for (i = 0; i < n; i++) printf "%s%d\\n", l, i }'
  printf 'EOF\\npsql mydb <<\047SQL\047\\nDROP TABLE users;\\nSQL","description":"test"}}\n'
}
long_deploy_glob "cat > a.js <<'EOF'" 'export const port = import(1); //' 3600 > "$tmp/long-globjs.json"
long_deploy_glob "cat > a.bat <<'EOF'" 'cmd deploy ' 3400 > "$tmp/long-globcmd.json"
# Bước che `((` từng gọi substr trên cả dòng cho từng ký tự: awk BWK (macOS) mất 3 giây mỗi lượt với 40 KB, quá 40 giây với 190 KB.
printf '{"hook_event_name":"PreToolUse","cwd":"%s","tool_name":"PowerShell","tool_input":{"command":"%s ri -r $a; git push --force"}}\n' \
  "$work" "$(printf '$a = (Join-Path $PWD x);%.0s' $(seq 7000))" > "$tmp/long-joinpath.json"
# Mẫu lọc nhanh `*'git push '*-*n*` từng là bậc ba trên bash 3.2: 12 giây với 32 KB (reviewer PR #205).
awk -v w="$work" 'BEGIN { printf "{\"hook_event_name\":\"PreToolUse\",\"cwd\":\"%s\",\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"", w
  for (i = 0; i < 1650; i++) printf "git push --force x\\n"; printf "\"}}\n" }' > "$tmp/long-gitpush.json"
for f in long-globjs long-globcmd long-joinpath long-gitpush; do
  out="$(LC_ALL=C.UTF-8 KIT_JSON_TOOL=auto hook_limit "$hooks/guard-irreversible.sh" < "$tmp/$f.json" 2>/dev/null)"
  case "$out" in
    '{"hookSpecificOutput":{'*'"permissionDecision":"ask"'*'}}') ok ;;
    *) bad "guard phải hỏi trước timeout khi heredoc dài có nhiều chữ po, cmd, deploy ($f) → [$out]" ;;
  esac
done
# Chuỗi gán dài mà grep thật xong kịp vẫn đọc như thường: 250 phép gán liền nhau rồi push ở nhánh feature cho qua.
xs="$(printf 'x= %.0s' $(seq 250))"
out="$(bash_input "${xs}git push origin feat/x" "$work" | KIT_JSON_TOOL=auto "$hooks/guard-irreversible.sh")"
assert "250 phép gán liền nhau rồi push ở nhánh feature phải cho qua → $out" [ -z "$out" ]
# Mốc đủ dày: ngưỡng 1 giây thì các ca nặng nhất (đo với bash 3.2 + awk BWK) hỏi trong 5 giây, tức không bước nào giữa hai
# mốc chạy quá ~4 giây. Chỉ các ca này, không phải mọi ca long-*, để giữ thời gian CI Windows.
for f in long-umix long-gitcq long-uquoteq long-ghm long-ansi long-assign long-xassignq long-uquote long-xassign long-xassignu long-colon long-uni long-gitcexp long-ansiesc long-shcp long-gitcuq; do
  out="$(LC_ALL=C.UTF-8 KIT_JSON_TOOL=auto KIT_GUARD_SECS=1 guard_timeout=5 hook_limit "$hooks/guard-irreversible.sh" < "$tmp/$f.json" 2>/dev/null)"
  case "$out" in
    *'"permissionDecision":"ask"'*) ok ;;
    *) bad "guard phải hỏi trong 5 giây với KIT_GUARD_SECS=1: $f [$(guard_gaps "$tmp/$f.json" auto KIT_GUARD_SECS=1)] ($(wc -c < "$tmp/$f.json") byte) → [$out]" ;;
  esac
done
# Tiến trình cha bỏ qua SIGPIPE (trap '' PIPE, kế thừa sang con): printf không chết mà báo lỗi ghi
# ra stderr. Kết quả đã theo mã của grep, nên vẫn phải hỏi và stderr phải sạch.
for mode in $modes; do
  out="$( (trap '' PIPE; KIT_JSON_TOOL="$mode" hook_limit "$hooks/guard-irreversible.sh" < "$tmp/long-deploy.json") 2>"$tmp/sigpipe.err")"
  case "$out" in
    *'"permissionDecision":"ask"'*) ok ;;
    *) bad "guard phải hỏi [$mode] khi SIGPIPE bị bỏ qua: lệnh dài hơn pipe buffer → [$out]" ;;
  esac
  assert "guard không được in ra stderr [$mode] khi SIGPIPE bị bỏ qua → $(cat "$tmp/sigpipe.err")" [ ! -s "$tmp/sigpipe.err" ]
done
# Bash không tạo được file tạm (đĩa đầy, TMPDIR không ghi được): here-doc báo "cannot create temp
# file", vòng đọc nó không chạy lần nào, git push trên nhánh chính từng lọt qua im lặng. Bash < 5.1
# luôn ghi here-doc ra file tạm, bash ≥ 5.1 khi here-doc lớn hơn pipe buffer (64 KiB trên Linux)
# hoặc BASH_COMPAT=50 (nofile50).
# Giả lập bằng ulimit -f 0, bỏ qua SIGXFSZ để write báo EFBIG thay vì giết tiến trình. Không có
# ulimit -f (Git Bash) thì guard chạy như thường, ca vẫn phải đúng.
nofile() { (trap '' XFSZ; ulimit -f 0 2>/dev/null; "$@"); }
nofile50() { nofile env BASH_COMPAT=50 "$@"; }
# 30 lần cd vào thư mục con tên 200 ký tự: mỗi cd nối dài đường dẫn, danh sách thư mục ~94 KB.
long_cd="$(printf "cd $(printf '%0200d' 0) ; %.0s" {1..30})"
for mode in $modes; do
  RUN=nofile50 expect_guard ask "git push" "$on_main"
  RUN=nofile50 expect_guard ask "cd \"$on_main\" && git push"
  RUN=nofile50 expect_guard ask "git -C \"$on_main\" push"
  RUN=nofile expect_guard ask "${long_cd}git push" "$on_main"
  RUN=nofile50 expect_guard allow "cd \"$work\" && git push origin HEAD"
done
if [ -n "$py" ]; then
  # Windows: Python đọc stdin theo cp1252, chữ "Đ" từng làm hỏng việc đọc lệnh.
  out="$(bash_input 'git commit -m "Đổi tên" && git push origin' "$on_main" \
    | PYTHONIOENCODING=cp1252 KIT_JSON_TOOL=python "$hooks/guard-irreversible.sh")"
  case "$out" in *'"permissionDecision":"ask"'*) ok ;; *) bad "guard phải hỏi khi Python đọc stdin bằng cp1252" ;; esac
fi
mode=auto
# Thư mục của chính tiến trình hook (ở đây: repo đang ở main) không được xen vào việc xét push.
out="$(cd "$on_main" && bash_input "git push" "$work" | "$hooks/guard-irreversible.sh")"
assert "guard không được xét thư mục của tiến trình hook → $out" [ -z "$out" ]

# Stop gate: repo tạm có check.sh giả (xanh khi có file GREEN).
# Bộ đếm lần chặn nằm trong TMPDIR: đặt vào thư mục tạm của lần chạy này để lần chạy trước không ảnh hưởng.
export TMPDIR="$tmp"
make_repo() {
  mkdir -p "$1/scripts"
  gitc "$1" init -q
  gitc "$1" commit -q --allow-empty -m init
  # shellcheck disable=SC2016
  printf '#!/usr/bin/env bash\n[ -f "$(dirname "$0")/../GREEN" ]\n' > "$1/scripts/check.sh"
  chmod +x "$1/scripts/check.sh"
  gitc "$1" add scripts
  gitc "$1" commit -q -m check
}
repo="$tmp/stop"
make_repo "$repo"
# Đếm, không dùng $RANDOM: vài chục phiên trong 32768 số thì có lúc trùng, bộ đếm lần chặn cộng dồn.
sessions=0
new_session() {
  sessions=$((sessions + 1))
  session="test-$$-$sessions"
}
new_session
stop_input() { printf '{"hook_event_name":"Stop","session_id":"%s","cwd":"%s","transcript_path":"%s","stop_hook_active":%s}' "$session" "$1" "${TRANSCRIPT:-}" "${STOP_ACTIVE:-false}"; }
run_stop() { stop_input "${1:-$repo}" | AGENT_STOP_GATE_MAX=2 "$hooks/stop-gate.sh" 2>/dev/null; }
# Chặn = JSON {"decision":"block"} với exit 0, hoặc exit 2 khi không có jq/Python.
blocked() {
  [ "$code" -eq 2 ] || { [ "$code" -eq 0 ] && text_grep "$out" -q '"decision": *"block"'; }
}

out="$(run_stop)"; code=$?
assert "stop-gate: không có thay đổi thì phải cho dừng (exit $code)" [ "$code" -eq 0 ]
assert "stop-gate: không có thay đổi thì không in gì" [ -z "$out" ]

echo "ghi chú" > "$repo/NOTES.md"
echo "ghi chú" > "$repo/ghi-chú.md"
out="$(run_stop)"; code=$?
assert "stop-gate: chỉ đổi file .md (kể cả tên có dấu) thì không chạy check (exit $code)" [ "$code" -eq 0 ]
assert "stop-gate: chỉ đổi file .md thì không in gì" [ -z "$out" ]

echo "x" > "$repo/app.js"
out="$(run_stop)"; code=$?
assert "stop-gate: check đỏ thì phải chặn (exit $code)" blocked
case "$out" in *"1/2)"*) ok ;; *) bad "stop-gate: lý do chặn phải ghi số lần chặn → $out" ;; esac
out="$(run_stop)"; code=$?
assert "stop-gate: lần chặn thứ 2 vẫn phải chặn (exit $code)" blocked
out="$(run_stop)"; code=$?
if [ "$code" -eq 0 ] && text_grep "$out" -q systemMessage; then ok; else bad "stop-gate: quá giới hạn thì nhả kèm systemMessage (exit $code)"; fi

# Bộ đếm phải về 0 khi không còn thay đổi: chặn 1 lần, bỏ thay đổi, rồi đỏ lại → bắt đầu từ 1.
run_stop >/dev/null
rm "$repo/app.js"
run_stop >/dev/null
echo "x" > "$repo/app.js"
out="$(run_stop)"; code=$?
case "$out" in *"1/2)"*) ok ;; *) bad "stop-gate: hết thay đổi thì bộ đếm phải về 0 → $out" ;; esac

touch "$repo/GREEN"
out="$(run_stop)"; code=$?
assert "stop-gate: check xanh thì cho dừng (exit $code)" [ "$code" -eq 0 ]
assert "stop-gate: check xanh thì không in gì" [ -z "$out" ]
rm "$repo/GREEN"

out="$(stop_input "$repo" | AGENT_STOP_GATE=off "$hooks/stop-gate.sh")"; code=$?
assert "stop-gate: AGENT_STOP_GATE=off phải cho dừng" [ "$code" -eq 0 ]

# cwd không tồn tại: dừng ngay, không đoán sang thư mục hiện tại (từng gây đệ quy vào check của repo kit).
out="$(stop_input "$tmp/khong-ton-tai" | AGENT_STOP_GATE_MAX=2 "$hooks/stop-gate.sh" 2>&1)"; code=$?
assert "stop-gate: cwd không tồn tại thì cho dừng (exit $code)" [ "$code" -eq 0 ]
assert "stop-gate: cwd không tồn tại thì không chạy check → $out" [ -z "$out" ]

# check.sh gọi lại stop gate trên chính repo đó: lần lồng phải bỏ qua, không đệ quy.
rec="$tmp/rec repo"
make_repo "$rec"
cat > "$rec/scripts/check.sh" <<EOF
#!/usr/bin/env bash
n=\$(( \$(cat "$rec/.count" 2>/dev/null || echo 0) + 1 ))
echo "\$n" > "$rec/.count"
if [ "\$n" -lt 5 ]; then
  printf '{"session_id":"rec-inner","cwd":"%s"}' "$rec" | "$hooks/stop-gate.sh" >/dev/null 2>&1
fi
exit 1
EOF
out="$(printf '{"session_id":"rec-%s","cwd":"%s"}' "$$" "$rec" | AGENT_STOP_GATE_MAX=9 "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
assert "stop-gate: check.sh gọi lại stop gate thì chỉ chạy check 1 lần → $(cat "$rec/.count")" [ "$(cat "$rec/.count")" = 1 ]
assert "stop-gate: lần ngoài vẫn phải chặn (exit $code)" blocked
# Biến chạy một phần của check.sh (KIT_CHECK_ONLY, KIT_CHECK_SKIP, KIT_INSTALL_PART, KIT_HOOKS_PART, chỉ cho job CI tách đôi) có trong môi trường của
# Claude Code (Claude chạy trong GitHub Action có CI=true) không được tới check.sh của Stop gate: gate luôn chạy đủ.
envr="$tmp/env repo"
make_repo "$envr"
# shellcheck disable=SC2016
printf '#!/usr/bin/env bash\n[ -z "${KIT_CHECK_ONLY:-}${KIT_CHECK_SKIP:-}${KIT_INSTALL_PART:-}${KIT_HOOKS_PART:-}" ]\n' > "$envr/scripts/check.sh"
out="$(stop_input "$envr" | CI=1 KIT_CHECK_SKIP=hooks KIT_CHECK_ONLY=kit KIT_INSTALL_PART=hooks KIT_HOOKS_PART=1/2 AGENT_STOP_GATE_MAX=9 "$hooks/stop-gate.sh" 2>/dev/null)"
code=$?
assert "stop-gate: KIT_CHECK_ONLY/SKIP, KIT_INSTALL_PART, KIT_HOOKS_PART từ môi trường không được tới check.sh (exit $code) → $out" [ "$code" -eq 0 ]
assert "stop-gate: KIT_CHECK_ONLY/SKIP, KIT_INSTALL_PART, KIT_HOOKS_PART từ môi trường không được tới check.sh → $out" [ -z "$out" ]

new_session
out="$(stop_input "$repo" | KIT_JSON_TOOL=sed AGENT_STOP_GATE_MAX=9 "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
# Không chặn bằng exit 2 ở đây: stderr mang output của check, có "No such file" thì Claude Code có thể coi là hook lỗi
# (không chặn).
if [ "$code" -eq 0 ] && blocked; then ok; else bad "stop-gate: không có jq/Python thì vẫn chặn bằng JSON (exit $code) → $out"; fi
# Không có cách nào dựng JSON (awk cũng hỏng): vẫn chặn, bằng exit 2, stderr không mang output của check.
mkdir -p "$tmp/bad awk"
printf '#!/usr/bin/env bash\nexit 1\n' > "$tmp/bad awk/awk"
chmod +x "$tmp/bad awk/awk"
err2="$tmp/err2 repo"
make_repo "$err2"
printf '#!/usr/bin/env bash\necho "cat: x: No such file or directory"\nexit 1\n' > "$err2/scripts/check.sh"
new_session
out="$(stop_input "$err2" | KIT_JSON_TOOL=sed PATH="$tmp/bad awk:$PATH" CLAUDE_PROJECT_DIR="$err2" "$hooks/stop-gate.sh" 2>"$tmp/stop.err")"; code=$?
assert "stop-gate: không dựng được JSON thì vẫn chặn bằng exit 2 (exit $code) → $out" [ "$code" -eq 2 ]
case "$(cat "$tmp/stop.err")" in
  *"No such file"* | '') bad "stop-gate: stderr của exit 2 phải có lý do, không mang output của check → $(cat "$tmp/stop.err")" ;;
  *) ok ;;
esac

if [ -n "$py" ]; then
  # Máy không có jq (Windows): JSON chặn do Python in, phải parse được và giữ đủ lý do.
  new_session
  out="$(stop_input "$repo" | KIT_JSON_TOOL=python AGENT_STOP_GATE_MAX=9 "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
  reason="$(printf '%s' "$out" | "$py" -c 'import json, sys; d = json.loads(sys.stdin.buffer.read().decode("utf-8")); sys.stdout.buffer.write((d["decision"] + "|" + d["reason"]).encode("utf-8"))' 2>/dev/null)"
  case "$reason" in "block|"*"lần chặn 1/9"*) ok ;; *) bad "stop-gate qua Python: JSON chặn phải parse được, có lý do → $out" ;; esac

  # Output của check dài hay có ký tự lạ: vẫn phải chặn bằng JSON hợp lệ (UTF-8 chặt), lý do giữ phần cuối của output và
  # ngắn hơn 10.000 ký tự. Từng đưa cả lý do vào tham số của jq/Python: "Argument list too long", in rỗng rồi exit 0.
  longr="$tmp/long repo"
  make_repo "$longr"
  # long_check <tên ca> <thân check.sh> <chuỗi phải có trong lý do>
  long_check() {
    local m
    printf '#!/usr/bin/env bash\n%s\nexit 1\n' "$2" > "$longr/scripts/check.sh"
    for m in $modes; do
      new_session
      out="$(stop_input "$longr" | KIT_JSON_TOOL="$m" "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
      reason="$(printf '%s' "$out" | "$py" -c '
import json, sys
d = json.loads(sys.stdin.buffer.read().decode("utf-8"))
assert d["decision"] == "block" and len(d["reason"]) < 10000
sys.stdout.buffer.write(d["reason"].encode("utf-8"))' 2>/dev/null)"
      case "$code:$reason" in 0:*"$3"*) ok ;; *) bad "stop-gate [$m]: $1 thì vẫn phải chặn, giữ phần cuối output (exit $code, ${#out} ký tự) → $(printf '%s' "$out" | head -c 200)" ;; esac
    done
  }
  long_check "output một dòng 200.000 ký tự" "printf '%0200000d loi-cuoi\\n' 0" "000 loi-cuoi"
  long_check "output 45 dòng × 3.500 ký tự" "for i in {1..45}; do printf '%03500d dong-%s\\n' 0 \"\$i\"; done" "0 dong-45"
  # tail -c của coreutils viết bằng Rust (Ubuntu 25.10 trở lên) có lúc in thừa khi pipe ghi ngắt quãng, lý do vượt 10.000 ký
  # tự (CI PR #188). tail giả: -c in cả input.
  mkdir -p "$tmp/uutail"
  printf '#!/bin/sh\ncase "$1" in -c*) exec cat ;; esac\nexec "%s" "$@"\n' "$(command -v tail)" > "$tmp/uutail/tail"
  chmod +x "$tmp/uutail/tail"
  real_path="$PATH"
  PATH="$tmp/uutail:$PATH"
  long_check "output 45 dòng × 3.500 ký tự, tail -c in thừa" "for i in {1..45}; do printf '%03500d dong-%s\\n' 0 \"\$i\"; done" "0 dong-45"
  PATH="$real_path"
  # Ba độ dài đuôi: chỗ cắt theo byte rơi vào từng vị trí trong ký tự 3 byte.
  for t in x xx xxx; do
    long_check "chỗ cắt nằm giữa ký tự UTF-8 (đuôi $t)" "printf 'ệ%.0s' {1..9000}; echo $t" "ệệệ$t"
  done
  # shellcheck disable=SC1003
  long_check "output có nháy, \\, tab, ký tự điều khiển" "printf 'a\"b\\\\c\\td\\033[31me\\001f\\nNo such file & \\\\n\\n'" $'a"b\\c\td\033[31me\001f\nNo such file & \\n'
fi

# Bộ đếm lần chặn. Không đặt AGENT_STOP_GATE_MAX: chặn 3 lần rồi nhả.
new_session
for n in 1 2 3; do
  out="$(stop_input "$repo" | env -u AGENT_STOP_GATE_MAX "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
  if blocked && text_grep "$out" -qF "(lần chặn $n/3)"; then ok; else bad "stop-gate: mặc định phải chặn lần $n/3 (exit $code) → $out"; fi
done
out="$(stop_input "$repo" | env -u AGENT_STOP_GATE_MAX "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
if [ "$code" -eq 0 ] && text_grep "$out" -q systemMessage; then ok; else bad "stop-gate: mặc định phải nhả sau 3 lần chặn (exit $code) → $out"; fi
# Không phải số nguyên dương (hay dài quá số của bash): dùng 3. Từng so sánh lỗi rồi chặn mãi, hoặc nhả ngay.
for v in abc 0 -1 1.5 '2 ' 99999999999999999999; do
  new_session
  out="$(stop_input "$repo" | AGENT_STOP_GATE_MAX="$v" "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
  if blocked && text_grep "$out" -qF "(lần chặn 1/3)"; then ok; else bad "stop-gate: AGENT_STOP_GATE_MAX='$v' phải dùng 3 (exit $code) → $out"; fi
done
# Không ghi được bộ đếm (TMPDIR hỏng, đĩa đầy): vẫn chặn một lần, rồi nhả kèm lý do khi Claude Code báo lượt này đã bị
# chặn (stop_hook_active). Từng chặn mãi ở "1/3"; nhả ngay lần đầu thì đĩa đầy là hết gate.
released_no_state() {
  if [ "$code" -eq 0 ] && text_grep "$out" -q '^{"systemMessage":".*không ghi được bộ đếm.*"}$'; then ok; else bad "stop-gate: $1 thì phải nhả kèm lý do (exit $code) → $out"; fi
}
echo x > "$tmp/notdir"
new_session
out="$(stop_input "$repo" | TMPDIR="$tmp/notdir" "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
assert "stop-gate: TMPDIR không phải thư mục thì vẫn chặn lần đầu (exit $code) → $out" blocked
out="$(STOP_ACTIVE=true stop_input "$repo" | TMPDIR="$tmp/notdir" "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
released_no_state "TMPDIR không phải thư mục"
# Git Bash không có ulimit -f (ghi vẫn được) thì bỏ ca này. State đã có số 1: ghi lỗi làm file rỗng, đọc lại thành 0.
nofile bash -c 'echo x > "$0"' "$tmp/ulimit-probe" 2>/dev/null
if [ ! -s "$tmp/ulimit-probe" ]; then
  new_session
  run_stop >/dev/null
  out="$(stop_input "$repo" | nofile "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
  assert "stop-gate: đĩa đầy thì vẫn chặn lần đầu (exit $code) → $out" blocked
  out="$(STOP_ACTIVE=true stop_input "$repo" | nofile "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
  released_no_state "đĩa đầy"
fi
# File đếm còn số cũ mà không ghi được nữa (ổ thành chỉ đọc): từng đọc ra số 1 cũ, tưởng ghi được và chặn mãi. Thư mục ở
# chỗ của file đếm thì echo > lỗi với mọi người dùng (root bỏ qua chmod); cat giả in số cũ.
mkdir -p "$tmp/oldcount" "$tmp/oldstate"
new_session
mkdir -p "$tmp/oldstate/agent-stop-gate-$UID/$session.count"
printf '#!/bin/sh\ncase "$*" in *.count) echo 1 ;; *) exec "%s" "$@" ;; esac\n' "$(command -v cat)" > "$tmp/oldcount/cat"
chmod +x "$tmp/oldcount/cat"
out="$(STOP_ACTIVE=true stop_input "$repo" | PATH="$tmp/oldcount:$PATH" TMPDIR="$tmp/oldstate" "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
released_no_state "file đếm còn số cũ, không ghi được"
# check.sh mất bit chạy (chmod, giải nén zip): từng im lặng cho dừng dù check đỏ.
make_repo "$tmp/noexec"
echo x >> "$tmp/noexec/app.js"
chmod -x "$tmp/noexec/scripts/check.sh"
new_session
out="$(run_stop "$tmp/noexec")"; code=$?
assert "stop-gate: check.sh mất bit chạy thì vẫn phải chạy và chặn khi đỏ (exit $code) → $out" blocked
# Máy nhiều người dùng chung /tmp: thư mục agent-stop-gate của người khác (không ghi được) không làm hỏng bộ đếm.
mkdir -p "$tmp/shared"
echo x > "$tmp/shared/agent-stop-gate"
new_session
stop_input "$repo" | TMPDIR="$tmp/shared" "$hooks/stop-gate.sh" >/dev/null 2>&1
out="$(stop_input "$repo" | TMPDIR="$tmp/shared" "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
if blocked && text_grep "$out" -qF "(lần chặn 2/3)"; then ok; else bad "stop-gate: thư mục state phải riêng theo người dùng (exit $code) → $out"; fi

# Commit cục bộ trên nhánh chưa có upstream vẫn là thay đổi chưa push → phải chạy check.
remote="$tmp/remote.git"
git init -q --bare "$remote"
feat="$tmp/feat"
make_repo "$feat"
gitc "$feat" remote add origin "$remote"
gitc "$feat" push -q origin HEAD:refs/heads/main >/dev/null 2>&1
gitc "$feat" checkout -q -b feat/x
echo "x" > "$feat/app.js"
gitc "$feat" add app.js
gitc "$feat" commit -q -m "feat: app"
new_session
out="$(run_stop "$feat")"; code=$?
assert "stop-gate: commit chưa push trên nhánh không có upstream phải bị chặn khi check đỏ (exit $code)" blocked
gitc "$feat" push -q -u origin feat/x >/dev/null 2>&1
new_session
out="$(run_stop "$feat")"; code=$?
assert "stop-gate: đã push hết thì cho dừng (exit $code)" [ "$code" -eq 0 ]

# gate_case <chặn|cho dừng> <repo> <tên ca>: một lần Stop ở phiên mới (KEEP=1: giữ phiên).
gate_case() {
  [ -n "${KEEP:-}" ] || new_session
  out="$(stop_input "$2" | "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
  if [ "$1" = chặn ]; then
    assert "stop-gate: $3 thì phải chặn khi check đỏ (exit $code) → $out" blocked
  else
    assert "stop-gate: $3 thì phải cho dừng, không chạy check (exit $code) → $out" [ "$code:$out" = 0: ]
  fi
}
commit_file() { # <repo> <file>
  mkdir -p "$(dirname "$1/$2")"
  echo "$RANDOM" >> "$1/$2"
  gitc "$1" add "$2"
  gitc "$1" commit -q -m "$2"
}
# Nhánh đã có upstream, đã push hết (repo feat ở trên): từng loại thay đổi một.
commit_file "$feat" lib.js
gate_case chặn "$feat" "commit mới chưa push trên nhánh có upstream"
gitc "$feat" push -q >/dev/null 2>&1
echo y >> "$feat/app.js"
gate_case chặn "$feat" "sửa file đã theo dõi, chưa git add"
gitc "$feat" checkout -q -- app.js
echo y > "$feat/new.js"
gitc "$feat" add new.js
gate_case chặn "$feat" "file mới chỉ git add"
gitc "$feat" rm -q -f new.js
# .txt là file cấu hình của công cụ thì không phải tài liệu.
for f in requirements.txt sub/requirements-dev.txt requirements/base.txt constraints.txt CMakeLists.txt; do
  mkdir -p "$(dirname "$feat/$f")"
  echo x > "$feat/$f"
  gate_case chặn "$feat" "chỉ đổi $f"
  gitc "$feat" clean -fdq
done
echo x > "$feat/notes.txt"
echo x > "$feat/requirements.md"
gate_case "cho dừng" "$feat" "chỉ đổi notes.txt, requirements.md"
gitc "$feat" clean -fdq
# Merge cục bộ hai nhánh đã push: kết quả merge chưa nằm trên remote.
gitc "$feat" checkout -q -b side HEAD~1
commit_file "$feat" side.js
gitc "$feat" push -q origin side >/dev/null 2>&1
gitc "$feat" checkout -q -b docs HEAD~1
commit_file "$feat" docs.md
gitc "$feat" push -q origin docs >/dev/null 2>&1
gitc "$feat" checkout -q --no-track -b merged origin/feat/x
gate_case "cho dừng" "$feat" "nhánh mới trỏ vào commit đã push"
gitc "$feat" merge -q --no-ff -m merge side
gate_case chặn "$feat" "merge commit cục bộ của hai nhánh đã push"
gitc "$feat" checkout -q --no-track -b merged-docs origin/feat/x
gitc "$feat" merge -q --no-ff -m merge docs
gate_case "cho dừng" "$feat" "merge commit cục bộ chỉ mang vào tài liệu"

# Repo không có remote: commit từ lúc phiên bắt đầu (dòng đầu có timestamp của transcript), không biết thì so với nhánh
# chính cục bộ. Check đã xanh (hay chưa có gì mới) thì các lượt sau chỉ hỏi đáp không chạy check lại.
solo="$tmp/solo"
export GIT_COMMITTER_DATE='1577836800 +0000' # 2020-01-01: có trước phiên
new_repo "$solo" main
make_repo "$solo"
unset GIT_COMMITTER_DATE
echo GREEN >> "$solo/.git/info/exclude"
printf '%s\n' '{"type":"summary"}' '{"type":"user","timestamp":"2021-01-01T00:00:00.123Z"}' '{"type":"user","timestamp":"2099-01-01T00:00:00.123Z"}' > "$tmp/transcript.jsonl"
gate_case "cho dừng" "$solo" "không remote, nhánh chính, không biết lúc bắt đầu phiên"
export TRANSCRIPT="$tmp/transcript.jsonl"
gate_case "cho dừng" "$solo" "không remote, phiên chưa commit gì"
commit_file "$solo" a.js
gate_case chặn "$solo" "không remote, commit trên nhánh chính ngay lượt đầu của phiên"
touch "$solo/GREEN"
KEEP=1 gate_case "cho dừng" "$solo" "không remote, check xanh"
rm "$solo/GREEN"
KEEP=1 gate_case "cho dừng" "$solo" "không remote, lượt hỏi đáp sau khi check đã xanh"
echo y > "$solo/b.js"
KEEP=1 gate_case chặn "$solo" "không remote, file chưa commit"
commit_file "$solo" b.js
KEEP=1 gate_case chặn "$solo" "không remote, commit luôn phần đang bị chặn"
unset TRANSCRIPT
gitc "$solo" checkout -q -b feat/y
gate_case "cho dừng" "$solo" "không remote, nhánh mới bằng nhánh chính"
commit_file "$solo" c.js
gate_case chặn "$solo" "không remote, nhánh khác có commit chưa vào nhánh chính"

# Sàn số ca "phải hỏi": được thêm, không được bớt. Bớt ca để guard dễ dãi hơn phải là quyết định
# của người, sửa scripts/guard-ask-floor trong cùng thay đổi để người review thấy. Sàn sát số ca của máy có ít ca nhất
# (Windows bỏ ~12 ca so với Linux); thêm ca thì nâng sàn theo, không thì xoá cả một danh sách ca vẫn xanh.
floor_file="$root/scripts/guard-ask-floor"
if [ -f "$floor_file" ]; then
  floor="$(tr -dc '0-9' < "$floor_file")"
  if [ -z "$floor" ]; then
    bad "scripts/guard-ask-floor không có số: sàn số ca 'phải hỏi' không còn canh gì"
  elif [ "$ask_count" -lt "$floor" ]; then
    bad "số ca 'phải hỏi' giảm còn $ask_count, dưới sàn ${floor} trong scripts/guard-ask-floor"
  else
    ok
    [ "$ask_count" -gt "$((floor + 20))" ] && printf '• guard: %s ca phải hỏi, nên nâng scripts/guard-ask-floor lên %s\n' "$ask_count" "$((ask_count - 16))"
  fi
fi

# Đọc JSON bằng Python: mỗi lần json_get từng chạy Python hai lần (hook_python dò `import json`, rồi mới đọc), guard gọi ba
# lần: 6 lần khởi động Python cho mỗi lệnh (~0,15 giây trên Linux, chậm hơn nhiều trên Windows, nơi không có jq thì auto
# cũng đi đường này). Nay mỗi lần đọc chạy thẳng script, chỉ dò khi script lỗi: 3 lần. Đếm qua wrapper trên PATH.
if [ -n "$py" ]; then
  realpy="$(command -v "$py")"
  mkdir -p "$tmp/pycnt" "$tmp/pyfake"
  for n in python3 python py; do
    printf '#!/bin/sh\necho %s >> "%s"\nexec "%s" "$@"\n' "$n" "$tmp/pycnt.log" "$realpy" > "$tmp/pycnt/$n"
    chmod +x "$tmp/pycnt/$n"
  done
  : > "$tmp/pycnt.log"
  out="$(bash_input "git -C \"$on_main\" push origin HEAD" "$work" | PATH="$tmp/pycnt:$PATH" KIT_JSON_TOOL=python "$hooks/guard-irreversible.sh")"
  npy="$(grep -c . "$tmp/pycnt.log")"
  case "$out" in
    *'nhánh main'*)
      assert "guard đọc JSON bằng Python: wrapper ghi được → $npy lần" [ "$npy" -ge 1 ]
      assert "guard đọc JSON bằng Python: mỗi khoá một lần chạy → $npy lần" [ "$npy" -le 3 ] ;;
    *) bad "guard phải hỏi vì nhánh main khi đọc JSON bằng Python (có bọc python) → [$out]" ;;
  esac
  # python3 giả (bản Microsoft Store trên Windows: có trong PATH mà không chạy được, in lỗi, mã khác 0): bỏ qua, đọc bằng
  # ứng viên kế (python), như trước.
  printf '#!/bin/sh\necho x >> "%s"\necho "Python was not found" >&2\nexit 49\n' "$tmp/pyfake.log" > "$tmp/pyfake/python3"
  printf '#!/bin/sh\nexec "%s" "$@"\n' "$realpy" > "$tmp/pyfake/python"
  chmod +x "$tmp/pyfake/python3" "$tmp/pyfake/python"
  out="$(bash_input "git -C \"$on_main\" push origin HEAD" "$work" | PATH="$tmp/pyfake:$PATH" KIT_JSON_TOOL=python "$hooks/guard-irreversible.sh")"
  case "$out" in
    *'nhánh main'*) ok ;;
    *) bad "guard phải bỏ python3 giả và đọc JSON bằng python → [$out]" ;;
  esac
  # Bản giả cũng chỉ bị gọi một lần mỗi khoá (Windows chưa cài Python: mọi lệnh đều qua bản giả).
  nfake="$(grep -c . "$tmp/pyfake.log")"
  assert "python3 giả: wrapper ghi được → $nfake lần" [ "$nfake" -ge 1 ]
  assert "python3 giả: mỗi khoá một lần gọi → $nfake lần" [ "$nfake" -le 3 ]
fi

# json.py trong thư mục hiện tại (repo lạ) không được chạy khi hook đọc JSON hay dò Python: `python -c` đưa thư mục hiện tại
# vào sys.path, -I thì không.
if [ -n "$py" ]; then
  mkdir -p "$tmp/pyinj"
  printf 'open("da-chay", "w").close()\n' > "$tmp/pyinj/json.py"
  bash_input "git push --force origin feat/x" "$work" > "$tmp/pyinj.json"
  out="$(cd "$tmp/pyinj" && KIT_JSON_TOOL=python "$hooks/guard-irreversible.sh" < "$tmp/pyinj.json")"
  case "$out" in
    *'"ask"'*) ok ;;
    *) bad "guard phải hỏi force-push khi thư mục hiện tại có json.py → [$out]" ;;
  esac
  assert "guard không được chạy json.py của thư mục hiện tại" [ ! -e "$tmp/pyinj/da-chay" ]
  rm -f "$tmp/pyinj/da-chay"
  out="$(cd "$tmp/pyinj" && KIT_JSON_TOOL=python hook_python)"
  assert "hook_python vẫn tìm được Python khi thư mục hiện tại có json.py → [$out]" [ -n "$out" ]
  assert "hook_python không được chạy json.py của thư mục hiện tại" [ ! -e "$tmp/pyinj/da-chay" ]
  # json.py hỏng ở gốc repo: Stop gate từng in rỗng rồi exit 0, tức im lặng cho qua khi check đỏ (review nhánh audit).
  make_repo "$tmp/badjson"
  printf 'raise ImportError("x")\n' > "$tmp/badjson/json.py"
  new_session
  out="$(stop_input "$tmp/badjson" | KIT_JSON_TOOL=python "$hooks/stop-gate.sh" 2>/dev/null)"; code=$?
  assert "stop-gate: repo có json.py hỏng thì check đỏ vẫn phải chặn (exit $code) → $out" blocked
fi

# Post-edit format: không bao giờ chặn, kể cả khi file không tồn tại.
for f in "$tmp/khong-ton-tai.ts" "$repo/app.js" "$repo/NOTES.md"; do
  printf '{"tool_name":"Write","tool_input":{"file_path":"%s"}}' "$f" | "$hooks/post-edit-format.sh"
  code=$?
  assert "post-edit-format phải luôn exit 0 ($f)" [ "$code" -eq 0 ]
done
# fake_fmt <đường dẫn> <điều kiện bỏ qua>: formatter giả, thêm dòng "formatted" vào file ở tham số cuối. Điều kiện là lệnh
# bash dùng $f (đường dẫn) và ${f##*/} (tên file), chạy ở thư mục mà hook gọi formatter.
fake_fmt() {
  mkdir -p "$(dirname "$1")"
  printf '#!/usr/bin/env bash\nf="${!#}"\n%s && exit 0\necho formatted >> "$f"\n' "$2" > "$1"
  chmod +x "$1"
}
# fmt_case <1|0> <dự án> <file> <tên ca>: gọi hook cho file (tạo mới), đếm số lần file được format. File bên cạnh không
# được đụng tới. Chạy từ thư mục của repo kit: formatter không được dựa vào cwd của hook. JSON_PATH: file_path đã escape.
fmt_case() {
  local n side
  mkdir -p "$(dirname "$3")"
  side="$(dirname "$3")/side.${3##*.}"
  echo x > "$3"
  echo x > "$side"
  printf '{"tool_name":"Edit","tool_input":{"file_path":"%s"}}' "${JSON_PATH:-$3}" | CLAUDE_PROJECT_DIR="$2" "$hooks/post-edit-format.sh"
  code=$?
  n="$(grep -c formatted "$3")"
  assert "post-edit-format: $4 (exit $code, format $n lần, cần $1)" [ "$code:$n:$(cat "$side")" = "0:$1:x" ]
}
fmt="$tmp/fmt proj"
# prettier đọc .prettierignore, biome tìm biome.json theo cwd.
prettier_skip='grep -qsxF "${f##*/}" .prettierignore .gitignore'
fake_fmt "$fmt/node_modules/.bin/prettier" "$prettier_skip"
fmt_case 0 "$fmt" "$fmt/src/a.ts" "không có cấu hình prettier thì không được gọi prettier"
echo '{}' > "$fmt/.prettierrc"
fmt_case 1 "$fmt" "$fmt/src/a.ts" "có .prettierrc thì phải format đúng file"
fmt_case 0 "$fmt" "$fmt/src/a.md" "loại file không format"
echo gen.ts > "$fmt/.prettierignore"
fmt_case 0 "$fmt" "$fmt/src/gen.ts" "file trong .prettierignore không được format"
mkdir -p "$fmt/pkg"
echo '{}' > "$fmt/pkg/.prettierrc"
fmt_case 0 "$fmt" "$fmt/pkg/src/gen.ts" ".prettierignore ở gốc, .prettierrc ở gói con"
fmt_case 1 "$fmt" "$fmt/pkg/src/a.ts" "gói con có .prettierrc riêng"
# .prettierignore ở gói con không được che .prettierignore, .gitignore ở gốc dự án (prettier 3 đọc cả .gitignore).
: > "$fmt/pkg/.prettierignore"
fmt_case 0 "$fmt" "$fmt/pkg/src/gen.ts" ".prettierignore ở cả gốc và gói con"
echo built.ts > "$fmt/.gitignore"
echo x > "$fmt/pkg/src/built.ts"
fmt_case 0 "$fmt" "$fmt/pkg/src/built.ts" ".gitignore ở gốc, cấu hình ở gói con"
# Worktree của chính repo nằm ngoài thư mục dự án thì vẫn format, bằng công cụ của worktree đó; repo khác thì không.
make_repo "$tmp/fmtwt"
gitc "$tmp/fmtwt" worktree add -q "$tmp/fmtwt-ngoài" -b fmtwt >/dev/null 2>&1
fake_fmt "$tmp/fmtwt-ngoài/node_modules/.bin/prettier" "$prettier_skip"
echo '{}' > "$tmp/fmtwt-ngoài/.prettierrc"
echo x > "$tmp/fmtwt-ngoài/a.ts"
fmt_case 1 "$tmp/fmtwt" "$tmp/fmtwt-ngoài/a.ts" "worktree của repo nằm ngoài thư mục dự án"
# File ngoài dự án (tên thư mục có tên dự án làm tiền tố): không chạy công cụ trong node_modules của repo đó.
fake_fmt "$fmt 2/node_modules/.bin/prettier" "$prettier_skip"
echo '{}' > "$fmt 2/.prettierrc"
fmt_case 0 "$fmt" "$fmt 2/a.ts" "file ngoài CLAUDE_PROJECT_DIR thì không được chạy formatter của repo khác"
fmt_case 0 "$fmt" "$fmt/../fmt proj 2/a.ts" "đường dẫn có .. ra ngoài CLAUDE_PROJECT_DIR"
# CLAUDE_PROJECT_DIR là symlink (macOS: /tmp → /private/tmp) thì file trong dự án vẫn là trong dự án.
if ln -s "$fmt" "$tmp/fmt link" 2>/dev/null && [ -L "$tmp/fmt link" ]; then
  fmt_case 1 "$tmp/fmt link" "$fmt/src/a.ts" "CLAUDE_PROJECT_DIR là symlink tới dự án"
fi
# Windows: Claude Code gửi đường dẫn dạng C:\...
if [ -n "$win" ]; then
  JSON_PATH="$(cygpath -w "$fmt/src/a.ts" | sed 's/\\/\\\\/g')" fmt_case 1 "$(cygpath -w "$fmt")" "$fmt/src/a.ts" "đường dẫn C:\\... của Windows"
fi
bio="$tmp/fmt biome"
fake_fmt "$bio/node_modules/.bin/biome" '{ [ ! -f biome.json ] || grep -qF "${f##*/}" biome.json; }'
echo '{"files":{"ignore":["gen.ts"]}}' > "$bio/biome.json"
fmt_case 1 "$bio" "$bio/src/a.ts" "có biome.json thì phải format đúng file"
fmt_case 0 "$bio" "$bio/src/gen.ts" "file biome.json loại trừ không được format"
# ruff chỉ xét exclude với file truyền thẳng khi có --force-exclude.
rf="$tmp/fmt ruff"
fake_fmt "$rf/.venv/bin/ruff" '[ "${f##*/}" = gen.py ] && case " $* " in *" --force-exclude "*) ;; *) false ;; esac'
fmt_case 0 "$rf" "$rf/src/a.py" "không có cấu hình ruff thì không được gọi ruff"
echo 'exclude = ["gen.py"]' > "$rf/ruff.toml"
fmt_case 1 "$rf" "$rf/src/a.py" "có ruff.toml thì phải format đúng file"
fmt_case 0 "$rf" "$rf/src/gen.py" "file ruff.toml loại trừ không được format"

# find_up phải dừng với đường tương đối và C:\... (dirname dừng ở ".", từng lặp vô hạn tới timeout của hook).
for d in src . 'C:\khong\co'; do
  # shellcheck disable=SC2016  # bash con mở rộng
  CLAUDE_PROJECT_DIR="$fmt" guard_timeout=5 hook_limit bash -c '. "$0/lib.sh"; find_up "$1" khong-co-file' "$hooks" "$d" >/dev/null 2>&1
  code=$?
  assert "find_up phải dừng với '$d' (exit $code, 142 là quá 5 giây)" [ "$code" -eq 1 ]
done

if [ "$fails" -gt 0 ]; then
  printf '✘ hooks: %s/%s test đỏ\n' "$fails" "$((fails + pass))" >&2
  exit 1
fi
[ -z "$hooks_part" ] || printf '• hooks: phần %s, bỏ qua %s/%s ca chia đôi của phần kia\n' "$hooks_part" "$guard_skip" "$guard_no"
printf '✔ hooks: %s test xanh\n' "$pass"
