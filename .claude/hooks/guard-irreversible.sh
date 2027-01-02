#!/usr/bin/env bash
# PreToolUse(Bash|PowerShell): buộc hỏi người trước hành động không đảo ngược được.
# Trên Windows, Claude Code chạy lệnh qua PowerShell tool là chính, nên matcher phải gồm cả PowerShell.
# Khớp mẫu thì in permissionDecision "ask". Không khớp thì im lặng cho qua.
# Khớp thừa chỉ tốn một câu hỏi, bỏ sót thì mất dữ liệu, nên các mẫu cố ý bắt rộng.
# Thêm mẫu: gọi thêm một dòng `rule '<regex ERE>' '<lý do>'` ở dưới, và thêm ca vào scripts/test-hooks.sh.
set -uo pipefail
# Ngân sách thời gian (4.3): các trần bên dưới đếm việc, không đếm giây, nên máy chậm (bash 3.2 + awk BWK, runner CI bận) vẫn
# có thể quá timeout 10 giây của hook dưới mọi trần, và Claude Code cho lệnh chạy mà không hỏi. Quá TMAX giây thì hỏi (budget,
# gọi ở đầu từng bước của shell chính, không trong $(…)). SECONDS từ môi trường bị đặt lại (giá trị âm sẽ tắt ngân sách);
# KIT_GUARD_SECS (một chữ số 0–5) chỉ hạ được ngưỡng, cho test.
SECONDS=0
TMAX=6
case "${KIT_GUARD_SECS-}" in [0-5]) TMAX="$KIT_GUARD_SECS" ;; esac
# Một lần git không ngắt được bằng mốc (mốc chỉ ở giữa các bước): CI Windows từng có một lần git 5,6 giây bắt đầu ở ~4,6
# giây, tổng 10,2 giây (guard_gaps, PR #95). git_branch giết lần đọc nhánh nào chưa xong ở giây GDEAD = TMAX + 2.
# Giây thật: SECONDS đếm ranh giới giây đồng hồ, nên lúc gọi giây thật nằm trong (SECONDS - 1, SECONDS + 1). Ngủ
# GDEAD - SECONDS - 1 giây thì git bị giết trong (GDEAD - 2, GDEAD) giây thật, lúc SECONDS >= TMAX + 1 nên vẫn hỏi vì ngân
# sách. Ngủ GDEAD - SECONDS thì giết muộn tới gần một giây (long-manydotdot của test-install trên CI Windows của PR #158:
# tổng 10,1–10,2 giây).
GDEAD=$((TMAX + 2))
reason=""
# ask_exit <lý do>: hỏi người rồi thoát.
ask_exit() {
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":"Hành động không đảo ngược được (%s). Cần người xác nhận, xem mục Quyền tự chủ trong CLAUDE.md."}}\n' "$1"
  exit 0
}
# Cài dở (thiếu lib.sh) hay máy thiếu công cụ thì mọi phép so ở dưới ra "không khớp" và lệnh chạy không hỏi: hỏi luôn.
# hash nhớ luôn đường của từng công cụ, các lần gọi sau khỏi tìm lại.
# shellcheck source=SCRIPTDIR/lib.sh
. "$(dirname "$0")/lib.sh" || ask_exit "guard thiếu lib.sh cạnh nó nên không kiểm được lệnh: cài lại kit"
hash grep awk sed tr cat 2>/dev/null || ask_exit "máy thiếu grep, awk, sed, tr hoặc cat nên guard không kiểm được lệnh"
# HOME không đặt (container, service) từng làm guard chết giữa chừng vì set -u. Rỗng thì ~ và $HOME là chưa biết (k_var).
: "${HOME=}"
# Giữ lý do cụ thể đã có (luật đã khớp, thư mục ở main): vẫn hỏi, chỉ thôi đọc tiếp.
budget() { [ "$SECONDS" -lt "$TMAX" ] || ask_exit "${reason:-không kiểm kịp trong $TMAX giây (máy chậm hay lệnh dài)}"; }
# git_branch: in nhánh ở thư mục hiện tại (chạy trong $(…) sau cd); git chưa xong ở giây GDEAD thì bị giết và in `?` (không
# là tên nhánh hợp lệ), người gọi hỏi với lý do ngân sách. symbolic-ref, không rev-parse --abbrev-ref: repo chưa có commit
# thì rev-parse in "HEAD", không ra tên nhánh (reviewer PR #93). Mã 1 chỉ khi HEAD detached (rev-parse vốn in "HEAD"): in
# HEAD. Mã khác (ngoài repo, git từ chối, repo hỏng) không in gì, như rev-parse, để git_unread/gm xét. Job nền là chính git
# (không bọc subshell: thêm một fork, và giết nhóm hỏng thì kill pid chỉ giết subshell, git mồ côi giữ pipe của $(…);
# reviewer), nên git bị giết (mã ≥ 129) ra `?`. Mỗi thư mục đúng một lần gọi git. Không dùng lệnh timeout
# (macOS không có, Windows có thể gặp timeout.exe khác cú pháp) hay file tạm: git chạy nền, một subshell ngủ rồi giết nó;
# subshell đó ghi ra /dev/null nên $(…) không đợi nó, bị giết khi git xong (sleep con của nó tự hết sau ≤ GDEAD giây).
git_branch() { # git_branch [đối số git…]: mặc định là tên nhánh hiện tại; có đối số thì in kết quả của lệnh git đó
  local t=$((GDEAD - SECONDS - 1)) gp wp rc one="$#"
  if [ "$t" -lt 1 ]; then printf '?'; return 0; fi
  # set -m (chỉ trong $(…) này): job nền có nhóm tiến trình riêng, giết cả nhóm để tiến trình con của git (hay của wrapper)
  # không giữ pipe của $(…). Giết nhóm không được thì giết git.
  set -m
  [ "$one" -gt 0 ] || set -- symbolic-ref --short -q HEAD
  git "$@" 2>/dev/null &
  gp=$!
  { sleep "$t"; kill -- -"$gp" 2>/dev/null || kill "$gp"; } >/dev/null 2>&1 &
  wp=$!
  wait "$gp"
  rc=$?
  kill "$wp" 2>/dev/null
  [ "$rc$one" != 10 ] || printf 'HEAD\n'
  [ "$rc" -lt 129 ] || printf '?'
  return 0
}
# dead_grep <chuỗi> <đối số grep…>: như text_grep, nhưng với chuỗi dài thì grep chưa xong ở giây GDEAD bị giết và mã trả về
# là 129 trở lên, người gọi hỏi với lý do ngân sách. Một lần so mọi luật trên lệnh 199 KB là bước dài nhất của guard (1,2
# giây với grep BSD ở máy 4 CPU, chiếm một phần năm thời gian); runner macOS chậm từng đẩy cả lượt quá 10 giây.
dead_grep() {
  local t=$((GDEAD - SECONDS - 1)) gp wp rc
  if [ "${#1}" -le 32768 ]; then
    text_grep "$@"
    return
  fi
  [ "$t" -ge 1 ] || return 143
  set -m
  text_grep "$@" &
  gp=$!
  { sleep "$t"; kill -- -"$gp" 2>/dev/null || kill "$gp"; } >/dev/null 2>&1 &
  wp=$!
  wait "$gp"
  rc=$?
  kill "$wp" 2>/dev/null
  return "$rc"
}
# grep_rc <mã>: mã trên 1 là grep hỏng (mẫu, bộ nhớ, thiếu tệp) hay bị giết vì hết giờ, không phải "không khớp".
grep_rc() {
  [ "$1" -lt 129 ] || ask_exit "không kiểm kịp trong $TMAX giây (máy chậm hay lệnh dài)"
  [ "$1" -le 1 ] || ask_exit "grep lỗi nên guard không so được mẫu"
}
# cd_scan <dạng> <locale> <mẫu>: in các cd của một dạng lệnh (grep quét cd rồi CDCUT), mỗi dòng một, như cách gọi thẳng;
# chưa xong ở giây GDEAD thì cả pipeline bị giết và in thêm dòng `?` (CDCUT không bao giờ in dòng đó), người gọi hỏi với
# lý do ngân sách. Một lần grep không ngắt được bằng mốc mà có thể bậc hai theo độ dài lệnh (tiền tố gán biến của CDA với
# `x= `×66000, chuỗi định danh dài như blob base64 trong echo: 0,4 giây ở máy 4 CPU, 5,1 giây ở một runner CI Linux; PR #96,
# reviewer PR #97). Cùng cách với git_branch (set -m chỉ trong $(…), giết cả nhóm); pipeline cần một subshell nên giết nhóm
# hỏng thì kill pid chỉ giết subshell. Dạng ngắn (≤ 32 KB) chạy thẳng, không fork thêm: bậc hai ở 32 KB là ~0,15 giây
# trên runner chậm đó, còn ba fork mỗi lần gọi làm Git Bash chậm thêm (CI Windows PR #97).
cd_scan() {
  local t=$((GDEAD - SECONDS - 1)) gp wp rc
  if [ "$t" -lt 1 ]; then printf '?\n'; return 0; fi
  if [ "${#1}" -le 32768 ]; then
    printf '%s' "$1" | LC_ALL="$2" grep -Eio -- "$3" | LC_ALL=C awk "$CDCUT"
    return 0
  fi
  set -m
  { printf '%s' "$1" | LC_ALL="$2" grep -Eio -- "$3" | LC_ALL=C awk "$CDCUT"; } &
  gp=$!
  { sleep "$t"; kill -- -"$gp" 2>/dev/null || kill "$gp"; } >/dev/null 2>&1 &
  wp=$!
  wait "$gp"
  rc=$?
  kill "$wp" 2>/dev/null
  [ "$rc" -lt 129 ] || printf '\n?\n'
  return 0
}

input="$(cat)"
# Trần RAW_MAX trên input thô, trước mọi bước đọc: đọc JSON, các dạng nối dòng và rule grep chạy trên cả lệnh, lệnh ~2 MB
# mất 14,8 giây với bash 3.2 ở UTF-8, quá timeout của hook, và Claude Code cho lệnh chạy mà không hỏi (4.3). Dài hơn thì
# hỏi luôn (hỏi thừa: lệnh dài hơn 256 KiB, hiếm). ${#input} đếm ký tự (≤ số byte); có thể vượt theo cận 6 byte mỗi ký
# tự (glibc đếm cả dãy 5–6 byte không hợp lệ là một ký tự; reviewer PR #85) thì đếm byte bằng wc, so bằng `[` (bỏ `\r` của wc.exe; số vẫn hỏng thì `[` lỗi, coi như quá trần như PUSH_CMD_MAX).
RAW_MAX=262144
if [ "${#input}" -gt "$RAW_MAX" ]; then
  ask_exit "lệnh quá dài để kiểm kịp: hơn $RAW_MAX byte"
elif [ $((6 * ${#input})) -gt "$RAW_MAX" ]; then
  rawb="$(printf '%s' "$input" | wc -c | tr -d ' \t\r')"
  [ "$rawb" -le "$RAW_MAX" ] 2>/dev/null || ask_exit "lệnh quá dài để kiểm kịp: hơn $RAW_MAX byte"
fi
cwd="$(json_get "$input" cwd)"
cmd="$(json_get "$input" tool_input.command)"
# Không đọc được lệnh: so mẫu trên toàn bộ input thô (thà hỏi thừa).
[ -n "$cmd" ] || cmd="$input"
raw="$cmd" # lệnh như nhận, trước khi nối dòng: dạng dz bên dưới cần `\` + xuống dòng còn nguyên
# Đọc nhánh của thư mục của phiên sớm, trước các dạng và các bước nặng, khi lệnh có chữ push: lần git đầu xong sớm thì phần
# còn lại của ngân sách cho các bước sau, và vòng đọc nhánh khỏi đọc lại nó (một lần git ít hơn; 1,5 → 0,16 giây với bash
# 3.2 + BWK trên lệnh ~70 KB). Lệnh chỉ có push bị xé (`pu\sh`) thì đọc ở cổng push như trước.
base_branch=""
base_read=""
case "$raw" in
  *[pP][uU][sS][hH]*)
    base_branch="$(CDPATH='' cd -P -- "${cwd:-.}" 2>/dev/null && git_branch)"
    [ "$base_branch" = '?' ] && ask_exit "không kiểm kịp trong $TMAX giây (máy chậm hay lệnh dài)"
    base_read=1
    ;;
esac
S='[[:space:]]'
# Kết thúc một từ: khoảng trắng, dấu nối lệnh, redirect dính liền (`main>/dev/null`), dấu nháy hoặc hết chuỗi.
# shellcheck disable=SC1003  # dấu \ trong bracket là ký tự cần khớp
E='([[:space:];&|)<>"\'"'"']|$)'
# Option chen giữa tên tool và subcommand: git -C dir, kubectl -n prod, terraform -chdir=infra...
# Giá trị option có thể nằm trong nháy và chứa dấu cách: git -C "C:/my repo" push.
# Giá trị không nháy: đọc theo cả hai cách, \ là ký tự thường (PowerShell: C:\x\) hoặc là escape
# (bash: my\ repo). Regex được chọn cách nào khớp, nên hỏi thừa chứ không bỏ sót.
# Một từ của shell có thể ghép nhiều đoạn nháy ("a b"/'x', --git-dir="a b/".git): QW là một đoạn. Option và giá
# trị của nó đọc thêm theo cách đó (hợp với cách cũ), để giá trị có nhiều dấu cách trong nháy không chặn regex.
# Đoạn nháy kép đọc thêm theo bash (DQE: `\"` không đóng nháy, `git -C "\"main repo\"" push`; reviewer PR #73), hợp với
# cách cũ `"[^"]*"` (đóng ở `\"`): regex chỉ khớp nhiều hơn.
DQE='"([^"\\]|\\.)*"'
QW='("[^"]*"|'"$DQE"'|'"'"'[^'"'"']*'"'"'|[^[:space:]"'"'"'\\]|\\.)'
OA='("[^"]*"|'"$DQE"'|'"'"'[^'"'"']*'"'"'|[^-[:space:]"'"'"'][^[:space:]]*|([^-[:space:]"'"'"'\\]|\\.)([^[:space:]\\]|\\.)*\\?)'
OQ='("[^"]*"|'"$DQE"'|'"'"'[^'"'"']*'"'"'|[^-[:space:]"'"'"'\\]|\\.)'"$QW"'*\\?'
# Đầu O: đuôi của lệnh trên Windows (`npm.cmd`, `gh.exe`).
O='(\.(exe|cmd|bat))?([[:space:]]+-([^[:space:]"'"'"']|"[^"]*"|'"'"'[^'"'"']*'"'"'|["'"'"'])+([[:space:]]+('"$OA|$OQ"'))?)*'
# Vị trí bắt đầu một lệnh (để `git rm` không bị coi là `rm`). B dùng cho các luật quét cả lệnh nên phải rẻ: grep của BSD tốn
# thời gian theo độ dài dòng nhân số trạng thái của mẫu, và một lần grep quá timeout của hook thì Claude Code cho lệnh chạy.
B='(^|[;&|(`"'"'"'{]|\$\(|(^|[[:space:]])(then|do|else|time|xargs|exec|nohup|env)[[:space:]])[[:space:]]*((sudo|doas|wsl)[[:space:]]+)?'
# BX: B có thêm tiền tố (BP): phép gán (`CI=1 npm run deploy`), từ khoá hay lệnh chạy lệnh khác kèm option, giá trị option, số
# (`sudo -u root rm`, `timeout -k 5 1m rm`, `! rm`, `command rm`), rồi đường dẫn tới lệnh (`/bin/rm`). Mẫu này đắt: chỉ so trên
# các đoạn đã lọc theo từ khoá (seg), không so trên cả lệnh.
BA='[A-Za-z_][A-Za-z0-9_]*=([^[:space:];&|"'"'"']|"[^"]*"|'"'"'[^'"'"']*'"'"')*'
BP='(then|do|else|elif|if|while|until|time|xargs|exec|eval|nohup|env|command|builtin|sudo|doas|wsl|nice|ionice|setsid|stdbuf|timeout|!)'
B0='(^|[;&|(`"'"'"'{]|\$\(|(^|[[:space:]])(then|do|else|time|xargs|exec|nohup|env)[[:space:]])[[:space:]]*'
B1='(('"$BA|$BP"'([[:space:]]+(-[^[:space:];&|]*([[:space:]]+[^-[:space:];&|][^[:space:];&|]*)?|[0-9][0-9.]*[smhd]?))*)[[:space:]]+)*([^[:space:];&|"'"'"']*/)?'
BX="$B0$B1"
# BN: như BX, nhưng dấu nháy mở chỉ là đầu lệnh khi nó mở chuỗi lệnh của một lệnh khác (`bash -c "…"`, `ssh host "…"`,
# `cmd /c "…"`). Cho các tên công cụ hay gặp trong chữ thường: `git commit -m "make the deploy…"`, `cat "scripts/deploy.sh"`.
# BQ: dấu nháy mở của một chuỗi lệnh.
BQ='[[:space:]](-[a-z]*c[a-z]*|/[ck]|--run)([[:space:]]+-[^[:space:]]*)*[[:space:]]+["'"'"']|(^|[;&|(`[:space:]])(ssh|su|eval|concurrently)[[:space:]][^;&|]*["'"'"']'
BN='(^|[;&|(`{]|'"$BQ"'|\$\(|(^|[[:space:]])(then|do|else|time|xargs|exec|nohup|env)[[:space:]])[[:space:]]*'"$B1"
G="git(\.exe)?${O}${S}+"
MAIN='(main|master|trunk|production|release)'
# Nhánh hiện tại là nhánh chính: repo có cả tag lẫn nhánh tên main thì symbolic-ref --short in "heads/main" (khỏi nhập
# nhằng), thêm ref $GIT_DIR/heads/main thì in "refs/heads/main" (reviewer PR #96); so -x với MAIN không khớp và push lọt.
# MAIN còn dùng cho luật push thẳng nên không đổi nó.
MAIN_BR="((refs/)?heads/)?$MAIN"
tool="$(json_get "$input" tool_name)"
# NỚI LỎNG có chủ ý (quyết định của người dùng 25/12), chỉ với tool Bash: nội dung `git commit -m` không phải lệnh, lệnh có
# --dry-run không đổi gì, tạo nhánh mới rồi push nối bằng && thì push nhánh mới. Quyết định 29/12: chữ trong nháy của grep, rg và
# here-doc mà cat ghi ra file .md cũng không phải lệnh. Quyết định 1/1/2027: chữ trong nháy của echo, tiêu đề và nội dung của
# `gh pr create`. PLAIN đọc cả lệnh như bash, chỉ nhận phần cú pháp
# thường: gặp gì ngoài đó (ngoặc, backtick, $(…) trừ lệnh cat một here-doc có dấu kết thúc trong nháy, đặt trong nháy kép, $'…', here-doc khác `cat > x.md <<'EOF'`, ống vào shell hay
# xargs, nháy không đóng) thì không in gì và guard hỏi như cũ. In: dòng đầu là tên nhánh mới (hay `-`), sau đó là lệnh với nội dung
# commit, mẫu grep, thân here-doc thay bằng `_`, lệnh --dry-run thay bằng `:`. Mọi luật chạy trên bản đó. Sửa ở đây thì thêm ca lách vào khối "Vẫn phải hỏi".
PLAIN='
  function bail() { bad = 1; exit }
  function add(y) { if (length(w) < 256) w = w y; else x = 1 } # từ bị cắt thì coi như có phần chưa biết
  function endw() {
    if (!inw) return
    if (rd) {
      if (rd == 1) odd = 1
      if (x || tolower(w) ~ /git/) ok = 0 # ghi vào .git/HEAD hay đích chưa biết: có thể đổi nhánh
      if (rd == 2 && !(rfd && w ~ /^([0-9]|-)$/) && (x || w != "/dev/null")) { # ghi ra file
        if (!x && w ~ /\.md$/) md++
        else out = 1
      }
      rd = 0
    }
    else { k++; W[k] = w; Q[k] = q; X[k] = x; A[k] = ws; Z[k] = i - 1 }
    inw = 0; w = ""; q = 0; x = 0
  }
  function begin() { if (!inw) { inw = 1; ws = i } }
  # cm: 1 là che trừ khi có lệnh chạy lại được chữ đó (nomask), 2 là như 1 và lệnh cũng không ghi ra file nào, 3 là như 2 và
  # mọi lệnh đi kèm đều thuộc danh sách của known().
  function mask(a, z, t, cm) { M[a] = t; Mz[a] = z; Mc[a] = cm }
  # dry: lệnh k từ W có chắc là chạy thử không. Chỉ nhận option trong danh sách của công cụ (bo: không giá trị; va: có giá
  # trị), nên --dry-run không thể là giá trị của option đứng trước, và không có dạng viết tắt hay phủ định của nó.
  function dry(  n, j, p, t, v, y, bo, va) {
    for (j = 1; j <= k; j++) {
      if (X[j] || W[j] == "--" || W[j] ~ /^(true|null)$/ || W[j] ~ /false/) return 0
      if (W[j] ~ /^--dry-run/) { n++; p = j }
    }
    t = (W[1] == "npx") ? 2 : 1
    for (j = 1; j <= t + 1; j++) if (Q[j]) return 0
    v = W[t + 1]
    if (W[1] == "git" && !n && (v == "push" || v == "clean")) {
      for (j = 3; j <= k; j++) if (W[j] ~ (v == "push" ? "^-[fnquvd]*n[fnquvd]*$" : "^-[dfqxXn]*n[dfqxXn]*$")) { n++; p = j }
    }
    if (n != 1 || p <= t + 1 || Q[p]) return 0
    y = W[p]
    va = "^$"
    if (W[1] == "git" && v == "push") bo = "^(-[fuqvd]+|--(force|force-with-lease|set-upstream|quiet|verbose|delete|all|tags|mirror|no-verify|porcelain|atomic|prune)|--force-with-lease=.*)$"
    else if (W[1] == "git" && v == "clean") bo = "^(-[dfqxX]+|--force|--quiet)$"
    else if (W[1] ~ /^(npm|pnpm|bun)$/ && v ~ /^(un)?publish$/) { bo = "^--(force|provenance|no-git-checks|ignore-scripts|json|quiet|silent|workspaces)$|^-f$"; va = "^--(access|tag|registry|otp|workspace|filter)$|^-w$" }
    else if (W[1] == "cargo" && v == "publish") { bo = "^--(allow-dirty|no-verify|quiet|verbose|locked|all-features|workspace)$|^-[qv]+$"; va = "^--(package|registry|features|manifest-path)$|^-p$" }
    else if (W[1] ~ /^(poetry|uv)$/ && v == "publish") { bo = "^--build$"; va = "^--repository$|^-r$" }
    else if (W[1] == "kubectl" && v ~ /^(apply|create|delete|replace|patch|scale|set|label|annotate|expose|autoscale|taint|cordon|uncordon|drain|run)$/) {
      bo = "^--(recursive|force|server-side|prune|all|wait|now|overwrite|ignore-not-found|all-namespaces)$|^-[RA]$|^-o(yaml|json|name|wide)$"
      va = "^--(filename|namespace|kustomize|selector|output|context|cluster|field-manager|patch|type|image|replicas)$|^-[fnklop]$"
      if (y !~ /^--dry-run=(client|server)$/) return 0
      y = "--dry-run"
    } else if (W[1] == "helm" && v ~ /^(upgrade|install|uninstall|delete|rollback)$/) {
      bo = "^--(install|wait|atomic|debug|create-namespace|reuse-values|reset-values|force)$|^-i$"
      va = "^--(values|namespace|set|set-string|version|timeout|kube-context)$|^-[fn]$"
      sub(/=(client|server)$/, "", y)
    } else if (W[t] == "wrangler" && v == "deploy") { bo = "^--minify$"; va = "^--(outdir|env|config|name)$|^-[ec]$" }
    else return 0
    if (y != "--dry-run" && W[1] != "git") return 0
    for (j = t + 2; j <= k; j++) {
      if (j == p || W[j] !~ /^-/ || W[j] ~ bo) continue
      y = W[j]
      if (y ~ /=/) { sub(/=.*/, "", y); if (y ~ va) continue; return 0 }
      j++
      if (y !~ va || j > k || j == p || W[j] ~ /^-/) return 0
    }
    return 1
  }
  # Lệnh k từ W (tên c) có option hay đối số có thể chạy lệnh khác, hay tự ghi ra file không. Chỉ nhận option đã biết là vô hại;
  # từ mở đầu bằng biến hay glob có thể thành một option.
  function risky(c,  j, m, xs) {
    if (c !~ /^(rg|sort|uniq|git|test|\[|printf)$/) return 0
    for (j = 2; j <= k; j++) {
      if (c == "test" || c == "[") { if (W[j] == "-v") return 1; continue }
      if (c == "printf") return W[2] ~ /^-/ || X[2]
      if (c == "git" && W[2] == "commit" && W[j - 1] ~ /^(-[aqsvn]*m|--message)$/) continue
      xs += X[j]
      if (X[j] && W[j] !~ /^[A-Za-z0-9_.\/]/) return 1
      if (W[j] !~ /^-./) { m++; if (c == "git" && W[2] == "push" && W[j] ~ /[: ]/) return 1; continue }
      if (c == "rg" && W[j] ~ /^--(pre|hostname-bin)/) return 1
      if (c == "sort" && W[j] !~ /^-([bdfghiMnRrsuVz]+[0-9]*|k[0-9.,bdfghiMnRrV]*|t.?)$/) return 1
      if (c == "uniq" && W[j] !~ /^-[cdiuz]+$/) return 1
      if (c == "git" && W[j] !~ /^(-[aAqsvnufF]*m?|-[0-9]+|--(all|amend|no-edit|quiet|verbose|signoff|message(=.*)?|stat|shortstat|short|branch|porcelain|cached|staged|name-only|name-status|oneline|graph|decorate|format=.*|pretty=.*|check|set-upstream|force|force-with-lease|tags|delete|no-verify|dry-run)?)$/) return 1
    }
    return c == "uniq" && (m > 1 || xs)
  }
  # Lệnh k từ W (tên c) có chắc là không đọc lại được chữ mà echo đã in không. Shell có quá nhiều đường đọc lại (read, history,
  # coproc, VISUAL=…, `make -f /dev/stdout`) nên chỉ nhận tên đã biết; phép gán, if, for, `<` đều là chưa biết.
  function known(c,  j) {
    if (Q[1] || X[1]) return 0
    for (j = 2; j <= k; j++) if (W[j] ~ /^\/+(\.\/+)*(dev|proc)(\/|$)/ && W[j] != "/dev/null" || X[j] && W[j] ~ /^\//) return 0
    if (c == "git") return !Q[2] && !X[2] && W[2] ~ /^(add|commit|status|diff|log|show|push|pull|fetch|branch|checkout|switch|merge|rev-parse|stash|ls-files)$/
    if (c == "gh") return !Q[2] && !Q[3] && W[2] == "pr" && W[3] ~ /^(create|view|list|checks|status|ready|diff)$/
    return c ~ /^(echo|printf|true|false|test|\[|exit|cd|pwd|ls|cat|head|tail|wc|grep|egrep|fgrep|rg|sort|uniq|cut|tr|jq|mkdir|touch|cp|mv|rm|sleep|date|which|npm|npx|pnpm|yarn|bun|node|tsc|eslint|prettier|vitest|jest|make|cargo|go|pytest|python3?|ruff|mypy|(\.\.?\/)?([A-Za-z0-9_-]+\/)+[A-Za-z0-9_.-]+)$/
  }
  # `gh pr create`: che giá trị của --title, --body. Chỉ khi mọi option đều trong danh sách (--editor, --web mở chương trình khác).
  function ghpr(  j, p, v) {
    if (Q[2] || Q[3] || W[2] != "pr" || W[3] != "create") return
    for (p = 0; p < 2; p++) for (j = 4; j <= k; j++) {
      v = W[j]
      if (v ~ /^--(title|body)=/) { if (p && Q[j]) mask(A[j], Z[j], (v ~ /^--t/ ? "--title=_" : "--body=_"), 3); continue }
      if (Q[j] || X[j]) return
      if (v ~ /^(-[dfh]|--(draft|fill|fill-first|fill-verbose|no-maintainer-edit|dry-run))$/) continue
      if (v ~ /^--(base|head|label|assignee|reviewer|milestone|project|repo)=/) continue
      if (v !~ /^(-[tbBHlarmpR]|--(title|body|base|head|label|assignee|reviewer|milestone|project|repo))$/ || ++j > k) return
      if (p && Q[j] && v ~ /^(-[tb]|--(title|body))$/) mask(A[j], Z[j], "_", 3)
    }
  }
  function endc(o,  j, c, sub1, m, b) {
    endw()
    if (rd) bail()
    if (!k) { if (o != "\n" && o != "") bail(); return }
    nc++
    c = W[1]
    # Sau ống chỉ nhận các lệnh chỉ đọc chữ: shell, xargs, awk, biến… có thể chạy chữ nhận được.
    if (piped && (Q[1] || X[1] || c !~ /^(tail|head|grep|egrep|fgrep|rg|cat|wc|sort|uniq|jq|tr|cut)$/)) bail()
    # Có lệnh chạy lại được nội dung commit (`git log -1 --format=%B > x.sh && bash x.sh`, `function git { eval "$3"; }`) thì không che.
    for (j = 1; j < k && W[j] ~ /^(command|builtin|time|!|\{|if|then|elif|else|while|until|do|-p|--|[A-Za-z_][A-Za-z0-9_]*\+?=.*)$/; j++);
    if (W[j] ~ /^(source|\.|eval|function|alias|hash|trap|enable|exec|chmod|fc)$/ || W[j] ~ /^(declare|typeset)$/ && W[j + 1] ~ /^[-+$]/ && W[j + 1] !~ /^-[aAirx]+$/) nomask = 1
    for (j = 1; j <= k; j++) if (W[j] ~ /^(.*\/)?((ba|z|da|k|a|fi)?sh|eval|source|xargs)$/) nomask = 1
      else if (W[j] == "coproc" && !Q[j] || W[j] ~ /BASH_(ALIASES|CMDS)\[/) nomask = 1
      else if (W[j] ~ /^(PATH|BASH_ENV|LD_[A-Z_]+|DYLD_[A-Z_]+)\+?=/) out = 1 # grep có thể là file khác
    if (risky(c)) out = other = 1
    # Mẫu của grep, rg chỉ là chữ để tìm.
    if (c ~ /^([ef]?grep|rg)$/ && !Q[1]) for (j = 2; j <= k; j++) if (Q[j]) mask(A[j], Z[j], "_", 2)
    # echo chỉ in chữ ra.
    if (c == "echo" && !Q[1]) for (j = 2; j <= k; j++) if (Q[j]) mask(A[j], Z[j], "_", 3)
    if (c == "gh" && !Q[1]) ghpr()
    if (!known(c)) odd = 1
    # Here-doc: chỉ `cat` trơn ghi ra đúng một file .md. File đó không được chạy lại: mọi lệnh khác phải nằm trong danh sách plainc.
    if (hs) { if (c != "cat" || Q[1] || k != 1 || md != 1 || piped || o == "|") bail(); hs = 0; hdoc = 1 }
    if (Q[1] || X[1] || c !~ /^(cat|cd|echo|printf|ls|grep|egrep|fgrep|rg|head|tail|wc|sort|uniq|cut|tr|mkdir|true|test|\[|git)$/ ||
      c == "git" && (Q[2] || X[2] || W[2] !~ /^(add|commit|status|diff|log|show|push)$/)) other = 1
    mdall += md; md = 0
    if (c == "git" && !Q[1]) {
      j = 2
      while ((W[j] == "-C" || W[j] == "-c") && !Q[j]) j += 2
      if (W[j] == "commit" && !Q[j])
        for (j++; j <= k; j++) {
          if (W[j] == "--") break
          if (W[j] ~ /^(-[A-Za-z]*m|--message)$/ && !Q[j]) { if (Q[j + 1]) mask(A[j + 1], Z[j + 1], "_", 1); j++ }
          else if (Q[j] && W[j] ~ /^--message=/) mask(A[j], Z[j], "--message=_", 1)
          else if (Q[j] && W[j] ~ /^-m/) mask(A[j], Z[j], "-m_", 1)
        }
    }
    if (dry()) mask(A[1], Z[k], ":")
    # Nhánh mới: sw là số thứ tự lệnh tạo nhánh; ok còn đúng khi mọi lệnh tới lần push hay merge cuối cùng không đổi được nhánh
    # hay thư mục, và nối bằng && (hay ống, sau lệnh tạo nhánh). Lệnh khác git phải có tên trong danh sách và không có chữ git
    # ở từ nào (`timeout 60 git push`, `bash -c "git checkout main"`).
    b = 0
    if (Q[1] || X[1] || c !~ /^(git|npm|npx|pnpm|yarn|bun|node|make|cargo|go|pytest|python3?|ruff|tsc|eslint|prettier|echo|printf|cat|head|tail|grep|ls|wc|true|test|\[|mkdir|cp|touch|sort|uniq|jq|tr|cut|(\.\.?\/)?([A-Za-z0-9_-]+\/)+[A-Za-z0-9_.-]+)$/) ok = 0
    if (c != "git") for (j = 1; j <= k; j++) if (X[j] || tolower(W[j]) ~ /git/) ok = 0
    if (c == "git") {
      sub1 = W[2]
      if (X[2] || Q[2]) ok = 0
      for (j = 3; j <= k; j++) if (W[j] ~ /^--output/) ok = 0 # `git diff --output=.git/HEAD`
      if (sub1 ~ /^(checkout|switch)$/) {
        j = 3
        if (W[j] ~ /^(-q|--quiet)$/) j++
        if (!sw && ok && W[j] ~ (sub1 == "checkout" ? "^-[bB]$" : "^(-[cC]|--create|--force-create)$") &&
          W[j + 1] ~ /^[A-Za-z0-9_][A-Za-z0-9_.\/-]*$/ && !X[j + 1] && tolower(W[j + 1]) !~ main && k <= j + 2 && !piped) {
          sw = nc; name = W[j + 1]; start = (k == j + 2); b = 1
          if (o != "&&") ok = 0
        } else ok = 0
      } else if (sub1 ~ /^(push|merge)$/) {
        if (!sw) ok = 0
        if (sub1 == "push") {
          # Chỉ `push [-u…] [remote [HEAD hay tên nhánh mới]]`: refspec khác có thể đẩy nhánh khác. Nhánh tạo từ một điểm cho
          # trước có thể theo dõi nhánh chính nên phải ghi rõ ref.
          m = 0
          for (j = 3; j <= k; j++) {
            if (Q[j] || X[j]) ok = 0
            if (W[j] ~ /^(-[uqv]+|--(set-upstream|quiet|verbose|no-verify|porcelain))$/) continue
            m++
            if (m == 1 ? W[j] !~ /^[A-Za-z0-9][A-Za-z0-9_-]*$/ : (m > 2 || W[j] != "HEAD" && W[j] != name)) ok = 0
          }
          if (start && m < 2) ok = 0
        }
        if (ok) last = nc
        else dead = 1
      } else if (sub1 !~ (sw ? "^(add|commit|status|diff|log|show|fetch|rm|mv|tag|rev-parse|ls-files)$" : "^(add|commit|status|diff|log|show|fetch|pull|stash|rev-parse|ls-files)$")) ok = 0
    }
    if (sw && !b && o != "&&" && o != "|") ok = 0
    piped = (o == "|")
    k = 0; split("", W); split("", Q); split("", X)
  }
  { t = t (NR > 1 ? "\n" : "") $0 }
  END {
    if (bad) exit
    ok = 1
    n = split(t, c1, "")
    for (i = 1; i <= n; i++) {
      c = c1[i]; d = c1[i + 1]
      if (c == " " || c == "\t") { endw(); continue }
      if (c == "#" && !inw) { while (i < n && c1[i + 1] != "\n") i++; continue }
      if (c == "\n" || c == ";") {
        if (c == ";" && d == ";") bail()
        endc(c); if (bad) exit
        if (c == "\n" && hd != "") { # thân here-doc: tới dòng bằng đúng dấu kết thúc
          a = i + 1; e = ""; f = 0
          for (i++; i <= n + 1; i++) {
            if (i > n || c1[i] == "\n") { if (e == hd) { f = 1; break } if (i > n) break; e = ""; z = i; continue }
            if (length(e) <= length(hd)) e = e c1[i]
          }
          if (!f) bail()
          if (z > a) mask(a, z - 1, "_", 1)
          hd = ""; z = 0
        }
        continue
      }
      if (c == "&" && d == ">") { endw(); if (rd) bail(); i++; if (c1[i + 1] == ">") i++; if (c1[i + 1] ~ /[(<&|>]/) bail(); rd = 2; rfd = 0; continue }
      if (c == "&" || c == "|") {
        a = i; o = c
        if (c == "|" && d == c) orop = 1 # A || git checkout -b x && git push: push chạy cả khi chưa tạo nhánh
        if (d == c) { o = c c; i++ } else if (c == "|" && d == "&") i++
        j = i; i = a; endc(o); if (bad) exit; i = j
        continue
      }
      if (c == ">" || c == "<") {
        if (c == "<" && d == "<") {
          # Dấu kết thúc phải nằm trong nháy (bash không bung gì trong thân), và phần còn lại của dòng không có nháy, ngoặc, comment, `<`.
          endw()
          while (c1[i + 2] ~ /[ \t]/) i++
          if (rd || hd != "" || c1[i + 2] !~ /[\047"]/) bail()
          for (j = i + 3; c1[j] ~ /[A-Za-z0-9_]/ && j < i + 40; j++) hd = hd c1[j]
          if (hd == "" || c1[j] != c1[i + 2] || c1[j + 1] !~ /[ \t\n;&>]/) bail()
          for (a = j + 1; a <= n && c1[a] != "\n"; a++) if (c1[a] !~ /[A-Za-z0-9_.\/ \t>&;-]/) bail()
          i = j; hs = 1; continue
        }
        if (c == "<" && d == "(" || c == ">" && d == "(") bail()
        if (inw && w ~ /^[0-9]+$/ && !q) { inw = 0; w = "" } else endw()
        if (rd) bail()
        rd = (c == ">" || d == ">") ? 2 : 1; rfd = 0
        while (c1[i + 1] ~ /[>&|]/) { i++; rfd = (c1[i] == "&") }
        if (c1[i + 1] == "(") bail()
        continue
      }
      if (c == "(" || c == ")" || c == "`") bail()
      begin()
      if (c == "\\") {
        # Dấu \ xuống dòng chỉ nhận sau dấu cách: giữa hai ký tự thì bash ghép chúng lại (`$\`, `<\`, `--no-\`).
        if (d == "\n") { if (c1[i - 1] !~ /[ \t]/) bail(); i++; if (w == "" && !q) inw = 0; continue }
        if (i == n) bail()
        q = 1; i++; add(d); continue
      }
      if (c == "\047") {
        q = 1
        for (i++; i <= n && c1[i] != "\047"; i++) add(c1[i])
        if (i > n) bail()
        continue
      }
      if (c == "\"") {
        q = 1
        for (i++; i <= n && c1[i] != "\""; i++) {
          c = c1[i]
          if (c == "\\") { i++; if (c1[i] == "\n") bail(); add(c1[i]); continue }
          # Trong nháy kép: chỉ $tên, ${tên}, $1, $?…, dấu $ đứng riêng, và $(cat here-doc) bên dưới.
          if (c == "$") {
            d = c1[i + 1]
            if (d == "{") { for (j = i + 2; c1[j] ~ /[A-Za-z0-9_]/; j++); if (c1[j] != "}" || j == i + 2) bail() }
            else if (d !~ /[A-Za-z0-9_?#*@!(" \t\n.,;:\/%)-]/) bail()
          }
          if (c == "`") bail()
          if (c == "$") {
            x = 1
            if (c1[i + 1] == "(") {
              # Chỉ $(cat here-doc) mà dấu kết thúc nằm trong nháy: cat in lại chữ của here-doc có dấu kết thúc trong nháy, không chạy gì.
              h = ""
              for (j = i; j <= n && c1[j] != "\n" && j < i + 40; j++) h = h c1[j]
              if (h !~ /^[$]\(cat <[<](\047[A-Za-z_][A-Za-z_]*\047|"[A-Za-z_][A-Za-z_]*")$/) bail()
              gsub(/^[$]\(cat <[<].|.$/, "", h)
              e = ""; f = 0
              for (j++; j <= n; j++) {
                if (c1[j] == "\n") { if (e == h) { f = 1; break } e = ""; continue }
                if (length(e) <= length(h)) e = e c1[j]
                # `EOF)`: bash mới kết thúc here-doc ở đó.
                if (length(e) > length(h) && substr(e, 1, length(h)) == h) bail()
                # bash 3.2 đếm ngoặc và nháy trong thân.
                if (b32) { if (c1[j] ~ /["\047`\\]/) bail(); if (c1[j] == "(") np++; if (c1[j] == ")" && --np < 0) bail() }
              }
              if (!f || np) bail()
              while (c1[j] ~ /[ \t\n]/) j++
              if (c1[j] != ")") bail()
              i = j; add("_"); continue
            }
          }
          add(c)
        }
        if (i > n) bail()
        continue
      }
      # `$[…]` và `tên[…]=`: bash đọc nguyên khối tới `]`, dấu # hay nháy trong đó không như ngoài.
      if (c == "$" && d == "[" || c == "[" && !q && w ~ /^[A-Za-z_][A-Za-z0-9_]*$/) bail()
      if (c == "$") { if (d !~ /[A-Za-z_0-9?#*@{!-]/) { if (d ~ /[(\047"]/) bail() } x = 1 }
      if (c == "{" && c1[i - 1] == "$") { for (j = i + 1; c1[j] ~ /[A-Za-z0-9_]/; j++); if (c1[j] != "}") bail() }
      if (c ~ /[*?\[{~]/) x = 1
      add(c)
    }
    i = n + 1
    endc("")
    if (bad) exit
    if (hd != "" || hdoc && (nomask || out || other)) exit
    # $_ là từ cuối của lệnh trước, $BASH_COMMAND là chữ của lệnh đang chạy, $BASH_EXECUTION_STRING là cả lệnh.
    if (t ~ /[$][{]?[!#]?_([^A-Za-z0-9_]|$)/ || t ~ /BASH_COMMAND|[$][{]?[!#]?BASH_EXECUTION_STRING/) { if (hdoc) exit; nomask = 1 }
    if (out || mdall && !hdoc) noout = 1
    print (sw && !dead && !orop && last > sw ? name : "-")
    for (i = 1; i <= n; i++) {
      if ((i in M) && !(Mc[i] && nomask) && !(Mc[i] >= 2 && noout) && !(Mc[i] == 3 && odd)) { printf "%s", M[i]; i = Mz[i]; continue }
      printf "%s", c1[i]
    }
    print ""
  }'
nl=$'\n'
if [ "$tool" = Bash ] && [ "${#raw}" -le 32768 ]; then
  plain=""
  case "$raw" in
    # `*'git push '*-*n*` từng là bậc ba trên bash 3.2, 32 KB `git push --force x` mất 12 giây.
    *dry-run* | *git*[cC]ommit* | *'git push '* | *'git clean '*) plain=1 ;;
    *grep* | *'rg '* | *cat*.md* | *echo* | *'pr create'*) plain=1 ;;
    *'git checkout '* | *'git switch '*) case "$raw" in *push* | *merge*) plain=1 ;; esac ;;
  esac
  # raw đã mất CR mà bash thì giữ: dấu kết thúc here-doc có CR không phải dấu kết thúc. \\r (dấu \ thật rồi r, như
  # C:\\repos) không phải CR: số dấu \ đứng trước phải chẵn.
  case "$plain$input" in
    1*'\r'* | 1*'\u000'[dD]*) text_grep "$input" -qE '(^|[^\])(\\\\)*\\(r|u000[dD])' && plain="" ;;
  esac
  if [ -n "$plain" ]; then
    budget
    b32=""
    # Shell chạy lệnh có thể là bash 3.2 của macOS dù guard chạy bằng bash khác.
    case "${OSTYPE:-}${BASH_VERSINFO[0]}" in darwin* | *3) b32=1 ;; esac
    plain="$(printf '%s\n' "$raw" | LC_ALL=C awk -v main="^$MAIN_BR\$" -v b32="$b32" "$PLAIN")"
    nb="${plain%%"$nl"*}"
    if [ -n "$plain" ] && [ "$nb" != "$plain" ]; then
      cmd="${plain#*"$nl"}"
      raw="$cmd"
      if [ "$nb" != - ]; then
        [ -n "$base_read" ] || base_branch="$(CDPATH='' cd -P -- "${cwd:-.}" 2>/dev/null && git_branch)"
        [ "$base_branch" = '?' ] && ask_exit "không kiểm kịp trong $TMAX giây (máy chậm hay lệnh dài)"
        # Chỉ thay khi đọc được nhánh và đó là nhánh chính: nhánh lúc push là nhánh mới.
        # push.default là upstream hay matching, hay remote.*.push, thì push nhánh mới có thể tới nhánh khác.
        pcfg="$(CDPATH='' cd -P -- "${cwd:-.}" 2>/dev/null && git_branch config --get-regexp '^(push\.default|remote\..*\.(push|mirror))$')"
        [ "$pcfg" = '?' ] && ask_exit "không kiểm kịp trong $TMAX giây (máy chậm hay lệnh dài)"
        if ! printf '%s\n' "$pcfg" | LC_ALL=C grep -Eiv '^(push\.default (simple|current|nothing))?$' >/dev/null &&
          text_grep "$base_branch" -Eqx -- "$MAIN_BR"; then
          base_branch="$nb"
          base_read=1
        fi
      fi
    fi
  fi
fi
# rule <mẫu> <lý do>: gom luật; sau luật cuối, một lần grep với mọi mẫu lấy dòng khớp đầu tiên, rồi mới xét từng luật theo
# thứ tự trên dòng đó (cmd gồm nhiều dạng của lệnh, 24 lần quét cả cmd từng mất vài giây với lệnh dài). LC_ALL=C: mọi mẫu là
# ASCII, và grep -Ei ở locale UTF-8 chậm bậc hai trên dòng nối rất dài (luật refspec `:` trên 253 KB mất 10 giây).
rule_e=()
seg_e=()
rule_re=()
rule_why=()
rule() {
  rule_e+=(-e "$1")
  rule_re+=("$1")
  rule_why+=("$2")
}
# srule: luật chỉ so trên các đoạn của seg.
srule() {
  seg_e+=(-e "$1")
  rule_re+=("$1")
  rule_why+=("$2")
}
# seg <chuỗi> <từ khoá>: SG là các đoạn (tách ở xuống dòng và `;`, `&`, `|`) có từ khoá, bỏ đoạn trùng. Dòng có dấu nối trong
# nháy thì thêm một bản che cả phần trong nháy bằng `_` (chỉ che dấu nối thì các câu lệnh trong `bash -c` dính thành một và bị
# hỏi oan): `MSG="a & b" npm run release` là một lệnh, còn `bash -c "cd x && npm run deploy"`
# phải tách trong nháy. Dòng quá 4 KB chỉ có bản tách (thay từng cặp nháy là bậc hai).
# Các đoạn cộng lại quá SEG_MAX byte thì hỏi: grep của BSD không kịp so mẫu đắt trên nó.
SEG_MAX=65536
seg() {
  local n
  budget
  SG="$(printf '%s\n' "$1" | LC_ALL=C grep -Ei -- "$2" | LC_ALL=C awk '
      { print }
      length($0) <= 4096 && /[;&|]/ && /["\047]/ {
        l = $0; o = ""
        while (match(l, /"[^"]*"|\047[^\047]*\047/)) {
          q = substr(l, RSTART, RLENGTH); if (q ~ /[;&|]/) q = substr(q, 1, 1) "_" substr(q, 1, 1)
          o = o substr(l, 1, RSTART - 1) q; l = substr(l, RSTART + RLENGTH) }
        if (o l != $0) print o l }' |
    LC_ALL=C tr ';&|' '\n\n\n' | LC_ALL=C grep -Ei -- "$2" | LC_ALL=C awk '!seen[$0]++')"
  # Dưới pipefail, mã 1 là grep không thấy từ khoá.
  [ "$?" -le 1 ] || ask_exit "grep lỗi nên guard không so được mẫu"
  n=${#SG}
  [ "$n" -le $((SEG_MAX / 4)) ] || n="$(printf '%s' "$SG" | wc -c | tr -d ' \t\r')"
  [ "$n" -le "$SEG_MAX" ] 2>/dev/null || ask_exit "lệnh quá dài để kiểm kịp"
}

# shellcheck disable=SC2016  # $HOME ở đây là ký tự cần khớp, không phải biến
# Ngoài gốc, thư mục nhà, . và ..: nhiều tầng .., thư mục đang đứng viết bằng biến, .git, một cấp dưới gốc (trừ /tmp) hay dưới
# thư mục nhà, hai cấp dưới các thư mục hệ thống và /home, /srv… Sâu hơn (`/home/u/app/dist`, `~/.cache/pip`) thì cho qua. RMT2
# chỉ so trên cmd0 (các dạng trước khi bỏ ${…}, $(…)): ở dạng dz, `rm -rf "${D}/x"` thành `rm -rf /x`, hỏi oan.
RMX='[^/[:space:];&|"'"'"'*<>]'
RMT='"?(/|/\*|~/?|~/\*|\$HOME/?|\$\{HOME\}/?|\.|\./|\.\.|\.\./|\*|\./\*)"?'
RMT2="(\"?("'(\.\./)+(\.\./?)?\*?|(\$PWD|\$\{PWD\}|\$\(pwd\)|`pwd`|\$CLAUDE_PROJECT_DIR|\$\{CLAUDE_PROJECT_DIR\})"?(/\*?)?|(\./)?\.git/?'"\
|(~|\\\$HOME|\\\$\\{HOME\\})\"?/$RMX+(/\\*?)?|/([^/t[:space:];&|\"'*<>]$RMX*|t|tm|t[^/m]$RMX*|tm[^/p]$RMX*|tmp$RMX+)(/\\*?)?\
|/(home|users|root|etc|usr|opt|srv|mnt|media|boot|lib|bin|sbin|volumes|library)/$RMX+(/\\*?)?"')"?)'

# Giá trị mặc định rộng: `${X:-/}`, `"${X:-$HOME}"/*`. Biến trống thì đích là gốc hay thư mục nhà. E nhận cả nháy đóng làm hết
# từ, nên mẫu này có đuôi riêng: `"${X:-.}"/dist` là thư mục con, cho qua.
RMD='"?\$\{[A-Za-z0-9_]+:?[-=]'"($RMT|$RMT2)"'\}"?(/\*?)?'
RMDE="$RMD"'["'"'"']*([[:space:]()<>`]|[0-9]+[<>]|$)'

rule "${G}push[^;&|]*${S}((-[46nquv]*[fd][46nqufdv]*|--force|--force-with-lease|--force-if-includes|--mirror|--delete|--prune)${E}|--force-with-lease=)" "force-push hoặc xoá nhánh remote"
rule "${G}push[^;&|]*${S}(--all|--branches)${E}" "push mọi nhánh, có thể gồm nhánh chính"
rule "${G}push[^;&|]*${S}\+[^[:space:]]" "force-push bằng refspec +"
rule "${G}push[^;&|]*${S}:[^[:space:]]" "xoá nhánh remote bằng refspec :nhánh"
rule "${G}push[^;&|]*([[:space:]:]|(refs/)?heads/)${MAIN}${E}" "push thẳng lên nhánh chính"
rule "${G}reset[^;&|]*${S}--hard" "git reset --hard làm mất thay đổi chưa commit"
rule "${G}clean[^;&|]*${S}(-[a-z]*f[a-z]*|--force)${E}" "git clean -f xoá file chưa track"
rule "${B}rm${S}+[^;&|]*(-[a-z]*r[a-z]*|--recursive)[^;&|]*${S}${RMT}${E}" "rm -r trên thư mục rộng"
# PowerShell/cmd: Remove-Item và alias (cả qua `cmd /c`), cờ -r(ecurse) hoặc /s, đích là ổ đĩa,
# gốc ổ hiện tại, thư mục nhà, . .. * (kể cả \* và *.*), trong nháy đơn hoặc kép.
# Dấu \ là dấu phân cách đường dẫn ở đây nên không coi là hết từ (.\dist không phải .).
PSE='([[:space:];&|)<>"'"'"']|$)'
Q='["'"'"']?'
W='(\*(\.\*)?)?'
PST="${Q}"'([a-z]:[\\/]?'"$W"'|[\\/]'"$W"'|~[\\/]?\*?|\$home[\\/]?\*?|\$\{?env:(userprofile|home|homedrive|systemdrive)\}?[\\/]?\*?|%(userprofile|homepath|homedrive|systemdrive)%[\\/]?\*?|\.\.?[\\/]?\*?|\*(\.\*)?)'"${Q}"
PSF='(-r[a-z]*(:\$true)?|/s)'
PSC="(${B}|cmd(\.exe)?(${S}+/[a-z])*${S}+/[ck]${S}+)(rm|ri|del|erase|rd|rmdir|remove-item)${S}+([^;&|]*${S})?"
rule "${PSC}(${PSF}${S}+([^;&|]*${S})?${PST}|${PST}${S}+([^;&|]*${S})?${PSF})${PSE}" "xoá đệ quy thư mục rộng (PowerShell/cmd)"
# Ổ đĩa: DK là thiết bị khối. Các lệnh xoá ổ đĩa khác ở dưới (so trên đoạn).
DK="[\"']?/dev/([hsv]d|xvd|nvme|md[0-9]|r?disk|mmcblk|mapper)"
rule "(^|[^|])[|]${S}+diskpart(\.exe)?${S}*(\$|[|>;&})]|[0-9]>)|>${S}*${DK}" "xoá hoặc định dạng ổ đĩa"
rule "(psql|mysql|mariadb|sqlite3|sqlcmd|duckdb|clickhouse)[^|&]*(drop${S}+(table|database|schema)|truncate${S})|(psql|mysql|mariadb|sqlite3|sqlcmd|duckdb|clickhouse(-client)?)${S}[^|&]*delete${S}+from${S}" "lệnh SQL xoá dữ liệu"
rule "${B}dropdb${S}|prisma(@[^[:space:];&|]*)?${O}${S}+migrate${S}+reset|db:(drop|reset)${E}" "xoá hoặc reset database"
rule "(npm|pnpm|yarn|bun|cargo)${O}${S}+publish" "publish package"
rule "twine${S}+upload|docker${O}${S}+push" "đẩy artifact lên registry"
rule "terraform${O}${S}+(apply|destroy)|kubectl${O}${S}+(apply|delete|replace|rollout|scale|drain)|helm${O}${S}+(install|upgrade|uninstall|delete|rollback)" "thay đổi hạ tầng"
rule "(vercel|netlify)[^;&|]*--prod|fly(ctl)?${O}${S}+deploy|${B}((npm|pnpm|yarn|bun)(\.cmd)?${S}+(run${S}+)?deploy|make${S}+deploy)${E}" "deploy"
rule "gh${O}${S}+pr${S}+merge|gh${O}${S}+release${S}+create" "merge PR hoặc tạo release (quyết định của người)"
# Lệnh push quá dài thì hỏi ngay, khỏi gom thư mục: mọi bước đã tuyến tính (PR #68–#71) nhưng lệnh ~490 KB vẫn mất
# ~14 giây với bash 3.2 ở UTF-8 (reviewer PR #71), quá timeout thì push chạy không hỏi. Lệnh push thật không dài
# tới vậy; các ca ~190 KiB của test-hooks vẫn đi hết đường phân tích (dưới trần).
PUSH_CMD_MAX=200000
# push_long: 0 khi lệnh như nhận (raw) quá PUSH_CMD_MAX byte. Đo raw: cmd đã nối thêm các dạng đọc khác nên dài gấp mấy
# lần. Đếm byte (việc phân tích tốn theo byte; reviewer PR #72): ${#raw} đếm ký tự ở UTF-8, nên lệnh có ký tự ngoài ASCII
# mà cận 4 byte mỗi ký tự vượt trần thì đếm byte thật bằng wc (một pipe, không file tạm).
push_long() {
  local rawb
  [ "${#raw}" -gt "$PUSH_CMD_MAX" ] && return 0
  case "$raw" in
    *[![:ascii:]]*)
      if [ $((4 * ${#raw})) -gt "$PUSH_CMD_MAX" ]; then
        rawb="$(printf '%s' "$raw" | LC_ALL=C wc -c)"
        # So bằng [ (nhận dấu cách đầu của BSD wc), không bằng $((...)): output lạ (số kèm \r của wc.exe) làm
        # $((...)) lỗi cú pháp và bash bỏ cả khối cổng push (reviewer PR #72). [ lỗi thì coi như quá trần.
        [ "$rawb" -le "$PUSH_CMD_MAX" ] 2>/dev/null || return 0
      fi
      ;;
  esac
  return 1
}
# Lệnh gốc quá PUSH_CMD_MAX mà có sẵn `git … push` (mẫu của cổng push, trên lệnh như nhận) và không khớp luật nào: cổng
# push chắc chắn hỏi (cmd gồm mọi dòng của raw, bỏ dấu nối ở cuối dòng không làm mất chỗ khớp; luật chỉ khớp ở dạng đọc lại
# thì vẫn hỏi, với lý do khác). Lệnh gốc khớp luật thì đi đường cũ, để lý do là của luật (`git push --force` dài).
# Hỏi ngay, trước khi dựng các dạng (nối dòng, bỏ nháy, thân bash -c, Unicode…): trên lệnh ~230 KB ký tự 3 byte các bước
# đó mất ~0,5 giây trên Linux, runner Windows chậm ~10 lần (long-qwordu). Thư mục của phiên ở nhánh chính thì lý do là
# nhánh, như cổng push. Lệnh chỉ có push ở dạng đọc lại (`pu'sh'`, thân bash -c) thì đi đường cũ.
if [ -n "$base_read" ] && push_long && LC_ALL=C text_grep "$raw" -Eiq -- "${G}push" &&
  ! LC_ALL=C text_grep "$raw" -Eiq "${rule_e[@]}"; then
  text_grep "$base_branch" -Eqx -- "$MAIN_BR" && ask_exit "push khi đang ở nhánh $base_branch"
  ask_exit "push trong lệnh quá dài: hơn $PUSH_CMD_MAX byte"
fi
# Nối dòng: bash dùng \ cuối dòng, PowerShell dùng `. Ở tool kia, ký tự đó cuối dòng là thứ
# khác (C:\ trong PowerShell, dấu đóng `...` trong bash), còn \\ là dấu \ thật. grep so từng
# dòng, nên so trên nhiều dạng: nối theo tool (đích nằm ở dòng sau), giữ dòng nhưng bỏ dấu
# nối (lệnh ở dòng sau vẫn là đầu lệnh), nối cả hai kiểu (PowerShell lồng trong bash). Không
# rõ tool thì so thêm bản gốc. Kiểm tra push trên nhánh chính đọc từng dạng riêng ($forms).
soh=$'\001'
# Locale gốc và lớp byte ≥ 0x80: grep thân -c và grep của vòng cd chạy ở locale C (tuyến tính) khi dạng chỉ có byte ASCII,
# còn dạng có byte ≥ 0x80 thì chạy ở locale gốc như trước (khoảng trắng Unicode khớp [[:space:]], -i gập ſ và ı).
LC0="${LC_ALL-}"
HIB="$(printf '[\200-\377]')"
# grep_lc <chuỗi>: đặt GL thành locale cho grep trên chuỗi đó.
grep_lc() {
  GL=C
  LC_ALL=C text_grep "$1" -q -- "$HIB" && GL="$LC0"
  return 0
}
# join_lines <lệnh> <dấu nối> <join|keep>: dòng có dòng sau mà kết thúc bằng dấu nối (xét lần lượt từng ký
# tự của <dấu nối>) thì bỏ dấu đó cùng xuống dòng, thay bằng dấu cách (join), hoặc chỉ bỏ dấu và giữ xuống
# dòng (keep, khi đó dấu kế tiếp cũng được bỏ). \\ là dấu \ thật, không phải dấu nối. Dùng awk, không dùng
# ${x//a/b}: bash 3.2 (macOS) thay chuỗi mất thời gian bậc hai, lệnh 15 KB tốn ~50 giây, quá timeout 10 giây
# của hook, và Claude Code cho lệnh chạy mà không hỏi.
join_lines() {
  # Dấu nối đi qua ENVIRON: -v xử lý escape, \ sẽ mất.
  printf '%s\n' "$1" | MARKS="$2" LC_ALL=C awk -v how="$3" '
    BEGIN { marks = ENVIRON["MARKS"] }
    function emit(line, more,   i, n, part, sep) {
      gsub(/\\\\/, "\001", line)
      sep = more ? "\n" : ""
      for (i = 1; more && i <= length(marks); i++) {
        if (substr(line, length(line), 1) != substr(marks, i, 1)) continue
        line = substr(line, 1, length(line) - 1)
        if (how == "join") { sep = " "; break }
      }
      n = split(line, part, /\001/)
      printf "%s", part[1]
      for (i = 2; i <= n; i++) printf "\\\\%s", part[i]
      printf "%s", sep
    }
    NR > 1 { emit(prev, 1) }
    { prev = $0 }
    END { emit(prev, 0) }'
}
# Thân `…` mà bash chạy, mỗi thân một dòng trong bt: dấu ` đóng không nằm trong E, nên "`npm run deploy`" và y=`rm -rf ~`
# từng lọt; thêm ` vào E thì hỏi oan mô tả PR có `npm run deploy` trong nháy đơn. Bỏ qua thân trong nháy đơn, sau `\`, trong
# chú thích và heredoc có dấu kết thúc trong nháy, trừ khi chuỗi đó tới một shell (ks = 2: `bash -c '…'`, `ssh h '…'`, `eval`,
# `trap`, `bash <<'E'`, `… | bash`). Đọc xong mà nháy, ngoặc hay heredoc còn mở (cú pháp không đọc được) thì in mọi đoạn giữa
# hai dấu `: hỏi thừa, không bỏ sót. Tách sẵn theo ký tự đặc biệt (gsub, split), mỗi mảnh xét một lần: tuyến tính trên lệnh dài.
# bt chỉ ghép vào cmd lúc so luật: ghép sớm hơn thì các trần theo độ dài của cmd tắt sớm và push lên main lọt (reviewer).
# shellcheck disable=SC2016
BTICK='
  function put(s) { gsub(/\\`/, ";", s); if (s ~ /[A-Za-z]/ && !(s in had)) { had[s] = 1; out[++no] = s } }
  function lit(s,   a, k, i) { k = split(s, a, "`"); for (i = 2; i < k; i++) put(a[i]) } # chuỗi đưa cho shell: mọi đoạn
  # `ssh h "$(cat <<\047E\047 …)"`: chuỗi đang đưa cho shell thì lệnh con trong nó giữ ks.
  function push(t) { sv[sp] = ks; if (t == "N" && !(st[sp] == "D" && ks == 2)) ks = 0; st[++sp] = t; ar[sp] = 0 }
  function pop() { if (st[sp] == "N") ks = sv[sp - 1]; sp-- }
  # ks: lệnh đang đọc có tên shell (1), đưa chuỗi kế tiếp cho shell chạy (2).
  function word(c) {
    gsub(/>&|&>/, " ", c) # `2>&1` không phải dấu nối lệnh
    if (c ~ /[;&|]/) { ks = 0; sub(/^.*[;&|]/, "", c) }
    if (c ~ /(^|[ \t\/])((ba|z|k|da|a)?sh|su|source|[{]?SHELL[}]?)([ \t]|$)/ && !ks) ks = 1
    if (ks && c ~ /(^|[ \t])-[A-Za-z]*c([ \t]|$)/ || c ~ /(^|[ \t])(ssh|eval|trap)([ \t]|$)/) ks = 2
    if (c ~ /(^|[ \t])case([ \t]|$)/) { cs = 1; if (sp) odd = 1 }
  }
  BEGIN { q = ""; sp = 0; nh = 0; hi = 1; sq = "\047"; st[0] = "N" }
  {
    line = $0; sub(/\r$/, "", line)
    all = all line "\n"
    if (q == "" && hi <= nh) {
      t = line; if (hd[hi]) sub(/^\t+/, "", t)
      if (t == hw[hi]) { hi++; next }
      if (hq[hi]) { if (hs[hi]) lit(line); next }
      here = 1
    } else here = 0
    if (q == "#") q = ""
    if (line ~ /(^|[^A-Za-z0-9_.-])((ba|z|k|da|a)?sh|eval|ssh)([^A-Za-z0-9_.-]|$)/) shany = 1
    pb = (line ~ /\|&?[ \t]*((sudo|env)[ \t]+(-[^ \t]*[ \t]+)*)?([^ \t|]*\/)?(ba|z|k|da|a)?sh([ \t;&|)"]|$)/)
    gsub(/[\\\047"`$()#<]/, "\n&\n", line)
    n = split(line, T, "\n"); prev = " "
    if (cont) cont = 0
    else if (q == "" && !here && st[sp] == "N") ks = 0
    for (i = 1; i <= n; i++) {
      c = T[i]
      if (c == "") continue
      if (esc) {
        esc = 0
        if (q == "`") { b = b c; continue }
        if (q == sq) { sb = sb c; continue }
        # Chỉ ký tự đầu bị thoát, phần còn lại của mảnh đọc như thường.
        c = substr(c, 2); prev = "x"
        if (c == "") continue
      }
      if (q == "`") {
        if (c == "`") { put(b); q = "" } else { b = b c; if (c == "\\") esc = 1 }
        prev = "x"; continue
      }
      if (q == sq) {
        if (c == sq) { if (sx) lit(sb); q = "" } else { sb = sb c; if (ansi && c == "\\") esc = 1 }
        prev = "x"; continue
      }
      if (c == "\\") { esc = 1; prev = c; continue }
      if (c == "`") { q = "`"; b = ""; prev = c; continue }
      if (here) { prev = c; continue }
      if (st[sp] == "D") {
        if (c == "\"") pop()
        else if (c == "(" && prev == "$") push("N")
        prev = c; continue
      }
      if (c == sq) {
        q = sq; sb = ""; ansi = (prev == "$"); sx = (ks == 2 || pb)
      } else if (c == "\"") push("D")
      else if (c == "(") { push("N"); if (prev == "(") ar[sp] = 1 }
      else if (c == ")") { if (sp) pop(); else if (!cs) odd = 1 }
      else if (c == "#" && prev ~ /[ \t;&|(]$/) {
        # Trong ${…} thì # không mở chú thích; coi như không đọc được.
        if (br) odd = 1
        q = "#"; break
      } else if (c == "<" && prev == "<") {
        if (br) odd = 1
        # T: `<`, "", `<`, rồi phần còn lại. Ba dấu `<` là here-string.
        r = ""; for (j = i + 1; j <= n && j < i + 40; j++) r = r T[j]
        if (r ~ /^</) { if (ks) ks = 2; i++; while (i <= n && T[i] != "<") i++; prev = "x"; continue }
        if (ar[sp] && r ~ /^[ \t]*[A-Za-z0-9_]+[ \t]*\)\)/) { prev = "x"; continue } # phép dịch bit trong $((…))
        dash = sub(/^-/, "", r); sub(/^[ \t]+/, "", r)
        if (match(r, /^[^ \t;&|()<>]+/)) {
          w = substr(r, 1, RLENGTH)
          hq[++nh] = (w ~ /["\\\047]/); gsub(/["\\\047]/, "", w); hw[nh] = w; hd[nh] = dash; hs[nh] = (ks || pb)
        } else odd = 1
        prev = "x"; continue
      } else if (length(c) > 1 || c !~ /[$<]/) {
        word(c)
        if (prev == "$" && c ~ /^[{]/) br++
        if (br) { t = c; k = gsub(/[}]/, "", t); br = k < br ? br - k : 0 }
      }
      prev = c
    }
    # Xuống dòng: trong thân thì giữ, trừ khi có `\` nối dòng.
    if (esc && q != "#") {
      esc = 0; cont = 1
      if (q == "`") b = substr(b, 1, length(b) - 1) " "
      if (q == sq) sb = sb "\n"
    } else {
      if (q == "`") b = b "\n"
      if (q == sq) sb = sb "\n"
    }
  }
  END {
    if ((q != "" && q != "#") || sp || hi <= nh || odd) lit(all)
    # `\`` trong lệnh có tên shell: bash -c "… \`x\`" đưa `x` cho shell trong chạy.
    if (shany && index(all, "\\`")) { gsub(/\\`/, "\001", all); k = split(all, T, "\001"); for (i = 2; i < k; i++) put(T[i]) }
    for (i = 1; i <= no; i++) print out[i]
  }'
bt=""
case "$tool:$cmd" in
  PowerShell:*) ;;
  *'`'*'`'*)
    budget
    bt="$(printf '%s\n' "$cmd" | LC_ALL=C awk "$BTICK")" || ask_exit "awk lỗi nên guard không đọc được lệnh trong backtick"
    # Kèm bản bỏ nháy: `r'm' -rf ~`.
    [ -z "$bt" ] || bt="$bt$nl$(printf '%s\n' "$bt" | LC_ALL=C tr -d "\"'\\\\")"
    ;;
esac
kept="$cmd"
joined=""
forms=("$cmd")
case "$cmd" in
  *"\\$nl"* | *"\`$nl"*)
    case "$tool" in
      Bash) marks='\' ;;
      PowerShell) marks='`' ;;
      *) marks='\`' ;;
    esac
    joined="$(join_lines "$cmd" "$marks" join)"
    kept="$(join_lines "$cmd" "$marks" keep)"
    both="$(join_lines "$cmd" '\`' join)"
    forms=("$kept" "$joined" "$both")
    case "$tool" in
      Bash | PowerShell) cmd="$joined$nl$kept$nl$both" ;;
      *) cmd="$joined$nl$kept$nl$both$nl$cmd" ;;
    esac
    ;;
esac

# unquote_word <từ> <bash|ps>: bỏ nháy như shell đọc một từ ghép nhiều đoạn ("a b"/'..' là a b/..), kết quả
# trong UQ. bash: \<ký tự> ngoài nháy là ký tự đó, trong nháy kép chỉ \\ \" \$ \` là escape ("C:\Users" giữ \);
# ps: \ là ký tự thường. Trả 1 khi quá <tối đa đoạn> (mặc định 64): guard hỏi. Trả 2 khi từ không đọc được (nháy lẻ): chỉ dùng cách
# đọc cũ. Không dùng ${x//a/b} (xem join_lines), mỗi đoạn một phép so regex.
unquote_word() {
  local w="$1" n=0 max="${3:-64}" re_pl re_dqe='^"(([^"\\]|\\.)*)"(.*)$' re_dq='^"([^"]*)"()(.*)$' re_sq="^'([^']*)'(.*)\$" re_bs='^\\(.)(.*)$' c rest
  local re_dqbs='^([^\\]*)\\(.?)(.*)$'
  UQ=""
  UQN=0
  if [ "$2" = ps ]; then re_pl='^([^"'"'"']+)(.*)$'; else re_pl='^([^"'"'"'\\]+)(.*)$'; fi
  while [ -n "$w" ]; do
    n=$((n + 1))
    UQN="$n"
    [ "$n" -le "$max" ] || return 1
    if [[ $w =~ $re_pl ]]; then
      UQ="$UQ${BASH_REMATCH[1]}"
    elif { [ "$2" != ps ] && [[ $w =~ $re_dqe ]]; } || [[ $w =~ $re_dq ]]; then
      # bash: nháy kép có \" bên trong; không khớp (nháy lẻ) thì đọc như PowerShell, tới " đầu tiên.
      c="${BASH_REMATCH[1]}"
      rest="${BASH_REMATCH[3]}"
      # Trong nháy kép, \ chỉ thoát \ $ ` " (bash); \ trước ký tự khác giữ nguyên.
      while [ "$2" != ps ] && [[ $c =~ $re_dqbs ]]; do
        n=$((n + 1))
        UQN="$n"
        [ "$n" -le "$max" ] || return 1
        case "${BASH_REMATCH[2]}" in
          \\ | '$' | '`' | '"') UQ="$UQ${BASH_REMATCH[1]}${BASH_REMATCH[2]}" ;;
          *) UQ="$UQ${BASH_REMATCH[1]}\\${BASH_REMATCH[2]}" ;;
        esac
        c="${BASH_REMATCH[3]}"
      done
      UQ="$UQ$c"
      w="$rest"
      continue
    elif [[ $w =~ $re_sq ]]; then
      UQ="$UQ${BASH_REMATCH[1]}"
    elif [ "$w" = '\' ]; then
      UQ="$UQ\\"
      return 0
    elif [ "$2" != ps ] && [[ $w =~ $re_bs ]]; then
      UQ="$UQ${BASH_REMATCH[1]}"
    else
      return 2
    fi
    w="${BASH_REMATCH[2]}"
  done
  return 0
}

# Thân của bash -c / sh -c '…': shell con đọc lại chuỗi sau khi shell ngoài bỏ một lớp nháy ('…'\''…', "…\"…"),
# nên `bash -c 'git -C '\''M'\'' push'` không khớp mẫu nào trên văn bản gốc. Thân đã bỏ nháy được nối vào cmd (mọi
# luật) và thêm vào forms (cổng push). Chỉ giải thân có các chữ của push; thân lồng thì giải tiếp, tối đa 16 dạng. Mỗi đoạn
# chép phần còn lại của từ (60 KB, 330 đoạn mất 6,5 giây ở UTF-8; Git Bash chậm hơn nhiều lần), nên thân quá 16 KB
# hay 256 đoạn thì bỏ, tổng các thân quá 8 KB hay quá 256 thân thì dừng: lệnh có chữ push khi đó vào cổng push và
# không biết thư mục, tức hỏi. Thân nhiều dòng (grep đọc từng dòng) chưa được đọc.
# Tên shell (cả bash.exe, ash, mksh, bash5, fish), option trước -c (cả -O/+O và --rcfile có đối số), option sau -c (bash -c -x
# '…': bash vẫn đọc option rồi lấy từ đầu tiên không phải option làm thân).
SHN='((ba|da|z|k|a|mk|y)?sh|bash[0-9][0-9.]*|fish)(\.exe)?'
SHOPT='[-+]o[[:space:]]+[A-Za-z]+|[-+]O[[:space:]]+[A-Za-z_]+|--(rcfile|init-file)[[:space:]]+[^[:space:]]+|--[A-Za-z-]+|[-+][A-Za-z]+'
SHC='(^|[;&|(`{[:space:]"'"'"'/])'"$SHN"'([[:space:]]+('"$SHOPT"'))*[[:space:]]+-[A-Za-z]*c[A-Za-z]*([[:space:]]+(--|'"$SHOPT"'))*[[:space:]]+'
# Thân chưa trong nháy dừng ở ( và `: thân $(bash -c '…') thì shell ngoài chạy lệnh lồng trước, lượt khớp sau phải bắt đầu
# được ở (bash để giải shell con đó (reviewer PR #47).
SHW='('"'"'[^'"'"']*'"'"'|"([^"\\]|\\.)*"|[^[:space:];&|"'"'"'\\(`]|\\.)+'
shc_unknown=""
SHU_MAX=16384
# Khoảng trắng Unicode theo UTF-8 mà glibc xếp vào [[:space:]] (cộng các khoảng trắng không ngắt cho chắc): U+0085, U+00A0,
# U+1680, U+2000–U+200A, U+2028, U+2029, U+202F, U+205F, U+3000.
USP="$(printf '\302[\205\240]|\341\232\200|\342\200[\200-\212\250\251\257]|\342\201\237|\343\200\200')"
# Neo đầu chuỗi và dùng lớp phủ định: regex không neo [Pp].*[Uu].*[Ss].*[Hh] của glibc thử lại từ mọi chữ p, bậc hai (thân
# 40 KB toàn chữ p mất 11 giây).
PUSH_LETTERS='^[^Pp]*[Pp][^Uu]*[Uu][^Ss]*[Ss][^Hh]*[Hh]'
# decode_shell_c [chỉ số dạng đầu tiên]: giải thân trên forms từ chỉ số đó (mặc định 0). Thân giải được nối vào cmd, forms và
# shc_new (để dạng un, giải sau, đưa thân của nó vào src).
shc_new=""
decode_shell_c() {
  local i="${1:-0}" m w budget=8192 count=0
  set -f
  IFS="$nl"
  while [ "$i" -lt "${#forms[@]}" ] && [ "${#forms[@]}" -lt 16 ]; do
    # LC_ALL=C: ở locale UTF-8 grep không dùng DFA, chuỗi option nối nhau (`bash -o `×23000, ~184 KB) khớp tới cuối rồi hỏng,
    # thử lại từ mọi vị trí: bậc hai, quá 40 giây (reviewer PR #62 lần 8). Chỉ dạng toàn ASCII: dạng có byte ≥ 0x80 chạy ở
    # locale gốc như trước, vì ở locale C [[:space:]] không khớp khoảng trắng Unicode (`bash<U+3000>-c` của PowerShell;
    # reviewer PR #74). Lệnh dài có ký tự không phải ASCII vẫn chậm như trước.
    budget
    grep_lc "${forms[$i]}"
    # Dạng dài có byte ≥ 0x80 (một `é ` trước `bash -o `×23000, 184 KB) thì grep ở locale gốc cũng bậc hai: quá 60 giây với
    # bash 5, quá timeout thì push lên main chạy không hỏi (reviewer PR #85). Dạng dài hơn SHU_MAX ký tự thì grep ở locale C;
    # khoảng trắng Unicode (PowerShell `bash<U+3000>-c`) khi đó không khớp [[:space:]], nên dạng có khoảng trắng Unicode thì
    # thân là chưa biết (push hỏi). Bash chỉ tách từ ở khoảng trắng ASCII, nên với bash không mất gì.
    if [ "$GL" != C ] && [ "${#forms[$i]}" -gt "$SHU_MAX" ]; then
      GL=C
      LC_ALL=C text_grep "${forms[$i]}" -Eq -- "$USP" && shc_unknown=1
    fi
    for m in $(printf '%s' "${forms[$i]}" | LC_ALL="$GL" grep -Eo -- "$SHC$SHW"); do
      [[ $m =~ ($SHW)$ ]] || continue
      budget
      w="${BASH_REMATCH[1]}"
      # Chỉ cổng push cần đọc thân: thân không có chữ p, u, s, h theo thứ tự thì khỏi bỏ nháy (Git Bash chậm hơn Linux
      # nhiều lần). Không đòi bốn chữ liền nhau: nháy có thể xé đôi chữ (pu'\''sh'\''). Regex, không dùng glob
      # *[Pp]*[Uu]*[Ss]*[Hh]*: bash 3.2 khớp glob đó bậc bốn (thân 775 byte không có h mất 17 giây trên macOS).
      [[ $w =~ $PUSH_LETTERS ]] || continue
      budget=$((budget - ${#w}))
      count=$((count + 1))
      [ "$budget" -ge 0 ] && [ "$count" -le 256 ] || { shc_unknown=1; break 2; }
      [ "${#w}" -le 16384 ] || { shc_unknown=1; continue; }
      unquote_word "$w" bash 256
      case $? in
        # Hết chỗ cho dạng mới thì thân không được đọc: thư mục của push là chưa biết, không bỏ trong im lặng.
        0) if [ "${#forms[@]}" -lt 16 ]; then forms+=("$UQ"); cmd="$cmd$nl$UQ"; shc_new="$shc_new$nl$UQ"; else shc_unknown=1; fi ;;
        1) shc_unknown=1 ;;
      esac
    done
    i=$((i + 1))
  done
  [ "$i" -ge "${#forms[@]}" ] || shc_unknown=1
  IFS=$' \t\n'
  set +f
}

decode_shell_c
# Thân -c guard không giải được thì thư mục của push là chưa biết, tức hỏi (4.11 cũ): thân nhiều dòng (dòng mở thân bằng nháy
# mà không đóng; grep đọc từng dòng) và shell là biến ($SHELL -c, "${SHELL}" -lc, ${SHELL:-bash} -c). Chỉ một lần grep ở locale C mỗi dạng.
# Shell từ lệnh lồng ($(command -v bash) -c, `which bash` -c) cũng vậy.
SHV='(^|[;&|(`{[:space:]])"?([$][{]?[A-Za-z_][A-Za-z0-9_]*([:]?[-=?+][^}[:space:]]*)?[}]?|[$][(][^)]*[)]|`[^`]*`)"?([[:space:]]+('"$SHOPT"'))*[[:space:]]+-[A-Za-z]*c'
# Từ của thân đi qua các đoạn đã đóng ('…', "…", \x, chữ thường) rồi gặp nháy mở chưa đóng ở cuối dòng.
SHO='([^'"'"'"[:space:]\\]|\\.|'"'"'[^'"'"']*'"'"'|"([^"\\]|\\.)*")*('"'"'[^'"'"']*|"([^"\\]|\\.)*)$'
# Thân ANSI-C ($'…\n…') thì chưa giải: \n là xuống dòng thật trong thân. Thân lấy từ biến hay lệnh lồng ("$X", $X,
# "$(printf …)", `…`) thì guard không biết thân.
budget
if LC_ALL=C text_grep "$cmd" -Eq -- "$SHC($SHO|\"?[$\`])" || LC_ALL=C text_grep "$cmd" -Eq -- "$SHV"; then
  shc_unknown=1
fi
# Bỏ dòng trùng (dạng nối cả hai kiểu thường y hệt dạng nối theo tool): mọi luật và các dạng dưới chạy trên cmd, chi phí theo
# độ dài của nó.
budget
cmd="$(printf '%s\n' "$cmd" | LC_ALL=C awk '!s[$0]++')"

# PowerShell tách token ở mọi khoảng trắng Unicode (nhóm Zs, NBSP, U+0085), coi nháy cong là nháy và en/em dash là dấu -,
# còn luật chạy grep ở locale C (rule) nên [[:space:]] chỉ khớp khoảng trắng ASCII. Lệnh có byte ≥ 0x80 thì so thêm một
# dạng đã đổi các ký tự đó sang ASCII; dạng bỏ nháy dưới đây làm trên dạng này thay cho lệnh gốc (nó đã gồm lệnh gốc). Byte dựng bằng printf (BSD sed không
# hiểu \x), sed ở locale C chạy tuyến tính trên byte. ſ và ı đổi thành s và i: GNU grep ở locale UTF-8 gập chúng khi -i,
# nên trước khi luật chạy ở locale C, `git puſh -f` vẫn được hỏi. Bộ đọc JSON bằng sed (KIT_JSON_TOOL=sed) không giải
# \uXXXX, nên đổi cả các escape đó (lệnh thật có đúng chuỗi \u2003 thì chỉ bị hỏi thừa).
src="$cmd"
src_extra=0
budget
if LC_ALL=C text_grep "$cmd" -q -- "$HIB" || case "$cmd" in *'\u'*) true ;; *) false ;; esac; then
  uni="$(printf 's/\302[\205\240]/ /g;s/\341\232\200/ /g;s/\342\200[\200-\212\250\251\257]/ /g;s/\342\201\237/ /g;s/\343\200\200/ /g;s/\342\200[\223-\225]/-/g;s/\342\200[\230-\233]/'"'"'/g;s/\342\200[\234-\236]/"/g;s/\305\277/s/g;s/\304\261/i/g')"
  uesc='s/\\u00[aA]0/ /g;s/\\u0085/ /g;s/\\u1680/ /g;s/\\u200[0-9aA]/ /g;s/\\u202[89fF]/ /g;s/\\u205[fF]/ /g;s/\\u3000/ /g'
  uesc="$uesc;"'s/\\u201[3-5]/-/g;s/\\u201[89abAB]/'"'"'/g;s/\\u201[c-eC-E]/"/g;s/\\u017[fF]/s/g;s/\\u0131/i/g'
  un="$(printf '%s\n' "$cmd" | LC_ALL=C sed -e "$uni" -e "$uesc")"
  # Cổng push đọc cả dạng này: `git -C ‘M’ push`, `Push-Location<U+3000>M`, `Set-Location –Path M`.
  if [ "$un" != "$cmd" ]; then
    src="$un"; cmd="$cmd$nl$un"; forms+=("$un")
    # Thân -c sau khoảng trắng mà glibc không xếp vào [[:space:]] (PowerShell `bash<NBSP>-c '…'`, cả U+202F, U+2007, U+0085,
    # và \uXXXX khi đọc JSON bằng sed; reviewer PR #86): grep SHC trên dạng gốc không thấy `bash -c`, nên giải thân và kiểm
    # thân chưa biết (SHO, SHV) thêm một lần trên dạng này. Thân mới nối vào $src nhưng không tính vào trần 65536 của dq2,
    # dq3 (src_extra): phần lớn là bản chép của thân đã giải ở lượt đầu, tính vào thì lệnh ~55 KB có en dash mất dq2 mà
    # main vẫn có (reviewer PR #87). Độ dài thêm có trần là ngân sách của một lần decode_shell_c.
    shc_new=""
    decode_shell_c $((${#forms[@]} - 1))
    src="$src$shc_new"; src_extra=${#shc_new}
    budget
    if LC_ALL=C text_grep "$un" -Eq -- "$SHC($SHO|\"?[$\`])" || LC_ALL=C text_grep "$un" -Eq -- "$SHV"; then
      shc_unknown=1
    fi
  fi
fi

# Chữ lệnh bị nháy hay \ xé đôi (`git pu'sh'`, `r'm' -rf /`, `--for"ce"`, `--ha''rd`, `$'p'ush`): bash bỏ nháy giữa từ rồi
# chạy y như bản không nháy, còn mọi luật so trên chữ liền nhau. Mọi luật so thêm hai dạng:
# - dq: bỏ `$` trước nháy, nháy quanh đoạn không có khoảng trắng và \ trước ký tự không phải khoảng trắng;
# - dx: xoá hết ' " \ (sed ghép cặp nháy từ trái sang, không biết \' là nháy đã thoát: `echo \';r'm'` thành `rm'`).
# Hai dạng chỉ thêm chữ để khớp: hỏi thừa (echo 'pu'sh) chứ không bỏ sót những lệnh này. sed, tr chạy tuyến tính, không
# dùng ${x//a/b} (xem join_lines). Cổng push không đọc thư mục từ hai dạng này (dx tách đường "a b", dq ghép nhầm nháy).
# Thay vào đó, một token của lệnh gốc mà bỏ ' " \ $ thì thành từ khoá thư mục hay option của cd (c'd', -'C', '--', c\d,
# "cd", buil'ti'n, --git-dir'=', "GIT_DIR=) làm thư mục của push thành chưa biết, tức hỏi. Riêng tên lệnh cd, một nháy lẻ
# ở đầu hay cuối token ('cd, "cd của thân bash -c) không xé gì; token của option dừng ở `=` nên không có ngoại lệ đó. Xét
# từng token của chính lệnh, nên không có phép so hai dạng nào để biến đổi bù nhau (cd$'x'; c'd') vượt qua.
# kw_awk: in x khi một token (mỗi dòng một token) bỏ ' " \ $ thì thành từ khoá thư mục, option của cd hay tên shell; dùng
# cho token bị nháy xé (torn) và token bị xé theo cách của dạng dz (tk, bên dưới).
kw_awk='
  BEGIN { cd = "^(cd|chdir|pushd|sl|set-location|push-location)$"; q = "\047"
          kw = "^(builtin|command|-c|--chdir|--git-dir|--work-tree|git_dir|git_work_tree"
          kw = kw "|-p|-l|--|-passthru|-path|-literalpath|eval)$"
  cd = cd "|^((ba|da|z|k|a|mk|y)?sh|bash[0-9.]*|fish)(\\.exe)?$" }
  { s = $0; gsub(/["\047\\$]/, "", s); s = tolower(s)
    if (s ~ kw || (s ~ cd && $0 != q s && $0 != s q && $0 != "\"" s && $0 != s "\"")) { print "x"; exit } }'
DQS="s/\\$\\(['\"]\\)/\\1/g;s/'\\([^'[:space:]]*\\)'/\\1/g;"'s/"\([^"[:space:]]*\)"/\1/g;s/\\\([^[:space:]\\]\)/\1/g'
# dq_add <chuỗi> [số ký tự không tính vào trần]: nối vào cmd dạng dq2 (và dq3) của chuỗi.
dq_add() {
  case "$1" in *[\"\'\\]*) ;; *) return 0 ;; esac
  [ $((${#1} - ${2:-0})) -le 65536 ] || return 0
  budget
  cmd="$cmd$nl$(printf '%s\n' "$1" | LC_ALL=C sed -e "s/\\\\\"/$(printf '\002')/g" -e "$DQS")"
  case "$1" in *'\\"'*) ;; *) return 0 ;; esac
  budget
  cmd="$cmd$nl$(printf '%s\n' "$1" | LC_ALL=C sed -e "s/\\\\\\\\/$(printf '\003')/g" -e "s/\\\\\"/$(printf '\002')/g" -e "$DQS")"
}
budget
case "$src" in
  *[\"\'\\]*)
    dq="$(printf '%s\n' "$src" | LC_ALL=C sed -e "$DQS")"
    budget
    dx="$(printf '%s\n' "$src" | LC_ALL=C tr -d "\"'\\\\")"
    budget
    torn="$(printf '%s\n' "$cmd" | grep -Eo -- "[[:alnum:]_'\"\\\\\$-]+" | grep -E -- "[\"'\\\\\$]" | LC_ALL=C awk "$kw_awk")"
    [ -z "$torn" ] || shc_unknown=1
    cmd="$cmd$nl$dq$nl$dx"
    # dq ghép cặp nháy từ trái sang: `"\"a b\""` thành `\a b\`, giá trị option bị tách đôi nên `"push"` sau nó không còn là
    # lệnh con (`git -c user.name="\"a b\"" "push" -f`, reviewer PR #75). Dạng dq2 thay `\"` bằng \002 trước khi ghép: giá trị
    # thành `"\002a b\002"` (một từ có nháy, OA/OQ khớp), `"push"` thành push. Lệnh có `\\"` thêm dạng dq3: `\\` (một `\`
    # đã thoát trong nháy kép) thay bằng \003 trước, để `"\"a b\\"` không thành `\` + \002 nuốt nháy đóng (reviewer PR #78).
    # dq3 thêm bên cạnh dq2, không thay: trong nháy đơn `\\` là hai ký tự thường, `'x\\"'"y z"` chỉ dq2 bắt được (reviewer
    # PR #79). $src quá 65536 ký tự (đếm ký tự, sau khi gom các dạng joined/kept/`bash -c`) thì bỏ (luật chạy trên cả $cmd,
    # mỗi dạng thêm một lượt).
    case "$src" in *'\"'*) dq_add "$src" "$src_extra" ;; esac
    # `;&|` trong nháy không ngắt lệnh, mà luật dừng ở chúng (`push[^;&|]*--force`): `git push origin "x;y" --force`,
    # `git push -o 'a|b' --force`. Thêm một dạng thay chúng bằng _ trong đoạn nháy không có khoảng trắng (chỉ thêm chữ để
    # khớp, lệnh gốc vẫn được so). Đoạn có khoảng trắng thường là thân lệnh (`bash -c "git push … && gh pr create --base
    # main"`, `ssh h 'a; b'`): nối các lệnh trong đó lại thì luật khớp xuyên qua chúng (reviewer PR #53). Dòng quá 16 KB
    # bỏ qua: substr của onetrue-awk 2 chép cả dòng, vòng match bậc hai theo độ dài.
    budget
    if LC_ALL=C text_grep "$src" -Eq -- '"[^"[:space:]]*[;&|][^"[:space:]]*"|'"'"'[^'"'"'[:space:]]*[;&|][^'"'"'[:space:]]*'"'"''; then
      qm="$(printf '%s\n' "$src" | LC_ALL=C awk 'length($0) > 16384 { print ""; next }
        { s = $0; out = ""
          while (match(s, /"[^" \t\\]*"|\047[^\047 \t]*\047/)) {
            seg = substr(s, RSTART, RLENGTH); gsub(/[;&|]/, "_", seg)
            out = out substr(s, 1, RSTART - 1) seg; s = substr(s, RSTART + RLENGTH) }
          print out s }')"
      cmd="$cmd$nl$qm"
    fi
    ;;
esac

# Chữ lệnh bị xé theo cách khác (4.10, reviewer thử bằng bash thật): `\` nối dòng giữa chữ (`git pu\` ⏎ `sh`: bash bỏ cả `\`
# lẫn xuống dòng, còn join_lines chèn dấu cách), mở rộng rỗng (`pu$()sh`, ``pu``sh``, `pu${X}sh`), ANSI-C (`$'\x70'ush`,
# `$'pu\163h'`), ngoặc nhọn (`git {push,}`, `r{m,} -rf`), backtick thoát của PowerShell (``pu`sh``). Mọi luật so thêm dạng dz:
# nối các dòng đó không chèn gì, bỏ $(…), ${…}, cặp backtick, lấy nhánh đầu của {a,b}, giải \xHH và \NNN trong $'…', rồi xoá
# ' " \ `. Chỉ thêm chữ để khớp: hỏi thừa chứ không bỏ sót. awk, sed, tr tuyến tính; bước $'…' bỏ qua dòng quá 16 KB
# (substr của onetrue-awk 2 chép cả dòng). Cổng push không đọc thư mục từ dạng này; ngoặc nhọn, hay thân -c dùng tham số vị
# trí (`bash -c 'cd M && git "$@"' _ push`), thì thư mục của push là chưa biết, tức hỏi.
# Chỉ `\` dính chữ trước nó (`pu\`) mới nối không chèn gì: ` \` cuối dòng là nối dòng thường, dạng nối của join_lines đã đủ,
# và nối cả lệnh dài (long-uni, long-colon của test-hooks) thành thêm một dòng ~230 KB làm luật chậm gấp đôi (macOS quá 10 giây).
# lex_awk: cho đường thay-trước-khi-tách của tk. Trong '…' và $'…' (kể cả trải nhiều dòng), ` $ ( ) { } thành _ (trong '…'
# cả \): chữ, không mở gì, nên `echo '`'; cd`:` M` không ghép backtick trong nháy với backtick thật. \` và \$ ngoài nháy
# đơn thành \_; comment (# đầu từ ngoài nháy) bỏ tới hết dòng. Ký tự lấy bằng split(s, a, ""): substr từng ký tự là bậc
# hai trên awk BWK. Thân here-doc (<<W, <<-W, <<'W', cả nhiều here-doc một dòng) tới dòng đúng bằng W: ` $ ( ) { } \
# thành _, không đổi trạng thái nháy (nháy đơn trong `don't` không mở nháy).
# $( mở tầng mới (nháy trong đó tính riêng, `"$(echo "it's")"`), ) cùng tầng đóng; trong backtick chỉ tìm backtick đóng.
# Không nhận here-doc ở <<< hay trong ((…)) hay $[…] (`1<<2`; (( tắt khi ) đưa độ sâu ngoặc về mức lúc mở, (( trong ${…} không tính; $[ tắt ở ] khớp, đếm [ ]), dấu phân cách quá 256 ký tự; $' chỉ khi $
# chưa thoát, không thuộc $$; # sau ) mở comment, trừ ) đóng $(…) (`$(x)#y` là một từ) và trong ${…}. Bộ đọc này vẫn có thể đọc sai, nên tk chạy thêm một lượt không qua nó.
lex_awk='BEGIN { hh = 1 }
{
  if (hh <= nh) {
    l = $0; if (ht[hh]) sub(/^\t+/, "", l)
    if (l == hq[hh]) { hh++; print; next }
    if (dqm && hs[hh] && index(l, hq[hh]) == 1 && substr(l, length(hq[hh]) + 1) ~ /^[ \t]*\)/) { hh++; print "$_"; next }
    gsub(/[`$(){}\\]/, "_"); print; next
  }
  nh = 0; hh = 1; pd = 0; bd = 0; pp = 0
  n = split($0, ch, "")
  if (st == 4) st = 0
  for (i = 1; i <= n; i++) {
    c = ch[i]
    if (st == 1) { if (c == "\047") st = 0; else if (index("`$(){}\\", c)) c = "_" }
    else if (st == 3) {
      if (c == "\\" && i < n) { i++; d = ch[i]; if (index("`$(){}", d)) d = "_"; c = c d }
      else if (c == "\047") st = 0
      else if (index("`$(){}", c)) c = "_"
    }
    else if (c == "\\" && i < n) { i++; d = ch[i]; if (d == "`" || d == "$") d = "_"; else if (dm && st == 2 && d == "\"") d = "\002"; c = c d }
    else if (dqm && st == 2 && c == "$" && ch[i + 1] == "$") { i++; c = "__" }
    else if (dqm && st == 2 && !(c == "$" && ch[i + 1] == "(")) { if (c == "\"") st = 0; else if (index("$`;&|(", c)) c = "_" }
    else if (st == 5) { if (c == "`") st = bq }
    else if (c == "$" && ch[i + 1] == "(") {
      sp++; sk[sp] = st; pc[sp] = 0; if (!ov) { sv[sp] = sb; bv[sp] = bd; sb = 0; bd = 0 }; st = 0; if (ch[i + 2] == "(" && !ar) { ar = 1; ad = gd }; gd++
      printf "%s", (dqm && sk[sp] == 2) ? "\"$(" : "$("; i++; continue
    }
    else if (c == "`") { bq = st; st = 5 }
    else if (st == 2) { if (c == "\"") st = 0 }
    else if (c == "$") {
      pd = (pd && pd == i - 1) ? 0 : i
      if ((pd || ov) && ch[i + 1] == "{") bd++
      else if ((pd || ov) && ch[i + 1] == "[") { sb++; printf "%s", "$["; i++; continue }
    }
    else if (c == "[" && sb) sb++
    else if (c == "]" && sb) sb--
    else if (c == "\047") st = (pd && pd == i - 1) ? 3 : 1
    else if (c == "\"") st = 2
    else if (c == "}" && bd) bd--
    else if (c == "(") { if (ch[i + 1] == "(" && !ar && !bd) { ar = 1; ad = gd }; gd++; if (sp) pc[sp]++ }
    else if (c == ")") { if (gd > 0) gd--; if (ar && gd <= ad) ar = 0; if (sp && pc[sp]) pc[sp]--; else if (sp) { if (dqm && nh && hs[nh] >= sp) hz = 1; st = sk[sp]; if (!ov) { sb = sv[sp]; bd = bv[sp] }; sp--; pp = i } }
    else if (c == "#" && !bd && (pp != i - 1 || (dqm && i == 1)) && (i == 1 || index(" \t;&|()", ch[i - 1]))) { st = 4; break }
    else if (c == "<" && !ar && !sb && i + 1 < n && ch[i + 1] == "<" && ch[i + 2] != "<" && (i == 1 || ch[i - 1] != "<")) {
      j = i + 2; t = 0; w = ""
      if (ch[j] == "-") { t = 1; j++ }
      while (j <= n && (ch[j] == " " || ch[j] == "\t")) j++
      for (; j <= n && !index(" \t;&|\074\076()", ch[j]); j++) if (!index("\047\"\\", ch[j]) && length(w) <= 256) w = w ch[j]
      if (w != "" && length(w) <= 256) { nh++; hq[nh] = w; ht[nh] = t; hs[nh] = sp }
      for (; i < j; i++) printf "%s", ch[i]
      i--; continue
    }
    printf "%s", c
  }
  print ""
  if (hz) { print "$_"; hz = 0 }
}'
# slim <chuỗi>: SL = chuỗi bỏ các từ thường nằm giữa hai từ thường khác, cho lex_awk (đọc từng ký tự: lệnh 70 KB chữ thường
# từng bị đọc lại 4 lượt, chạm ngân sách thời gian trên runner Windows chậm; CI PR #184). Từ thường không có ký tự nào lex_awk
# xét; từ đầu dòng, cuối dòng và từ sát một từ không thường luôn được giữ (dấu phân cách của `<< E`, `then $X`), nên trạng
# thái nháy, here-doc, comment y như trên chuỗi đủ. Từ thường không có dấu xé hay $, backtick, nên tk và cw cũng không cần nó.
# Chỉ dùng để tìm dấu hiệu, không để so luật. Chuỗi ngắn giữ nguyên, khỏi fork.
slim_awk='{ n = split($0, w, / /); p = 0; c = (w[1] != "" && w[1] !~ /[][`$(){}\\"#<>;&|\001-\037\047]/)
  for (i = 1; i <= n; i++) {
    q = (i < n && w[i + 1] != "" && w[i + 1] !~ /[][`$(){}\\"#<>;&|\001-\037\047]/)
    if (!(p && c && q)) printf "%s%s", (i > 1 ? " " : ""), w[i]
    p = c; c = q }
  print "" }'
slim() {
  SL="$1"
  [ "${#1}" -le 4096 ] || SL="$(printf '%s\n' "$1" | LC_ALL=C awk "$slim_awk")"
}
# Cờ dqm = 1: trong "…" cũng che $ (trừ `$(`, vẫn mở tầng như ngoài nháy và in thành `"$(`; `$$` che cả hai), backtick
# và `;&|(` thành _, `#` ở cột 1 cũng mở comment; here-doc mở trong $(…) mà đóng ở `EOF)` hay $(…) đóng cùng dòng mở
# here-doc (bash 3.2, zsh, bash 5 đọc khác nhau) thì in dòng `$_` để đường cw hỏi; cho đường tìm tên lệnh do mở rộng sinh ra (cw, cổng push): chỉ từ ở vị trí lệnh ngoài mọi nháy mới tính.
# cj_awk: sau lex_awk (comment đã bỏ, `\` trong nháy đơn và thân here-doc đã che), nối dòng kết thúc bằng số lẻ `\` như bash
# (`git \` ⏎ ``pu``sh`` là một lệnh); `# x\` ⏎ `c$()d M` thì không nối (bash không nối dòng trong comment).
cj_awk='{ k = length($0); while (k > 0 && substr($0, k, 1) == "\\") k--
  if ((length($0) - k) % 2) { b = b substr($0, 1, length($0) - 1); next }
  print b $0; b = "" }
END { if (b != "") print b }'
# ar_awk: che `((` (cả trong `$((`) thành __ khi nó mở số học thật (hai `)` khớp nằm liền nhau trên cùng dòng). Đọc và in
# theo khối 256 ký tự: substr trên cả dòng từng ký tự là bậc hai với awk BWK (40 KB `(Join-Path a b)` mất 3 giây mỗi lượt).
ar_awk='function ch(i) { if (i <= lo || i > lo + 256) { lo = i - 1 - (i - 1) % 256; blk = substr($0, lo + 1, 256) }
    return substr(blk, i - lo, 1) }
  !/[(][(]/ || !/[)][)]/ { print; next }
  { n = length($0); q = 0; split("", cl); lo = -256
  for (i = 1; i <= n; i++) { c = ch(i); if (c == "(") ps[++q] = i; else if (c == ")" && q) cl[ps[q--]] = i }
  o = ""; w = 0
  for (i = 1; i <= n; i++) {
    if ((i in cl) && ((i + 1) in cl) && cl[i] == cl[i + 1] + 1) { o = o "__"; i++ } else o = o ch(i)
    if (++w == 256) { printf "%s", o; o = ""; w = 0 } }
  print o }'
# CWA: vị trí lệnh (đầu dòng, sau ; & | (, sau từ khoá hay lệnh đứng trước lệnh khác); CWW: từ có $ hay backtick ở đó.
CWK='(then|do|else|elif|if|while|until|time|!|exec|eval|command|builtin|nohup|sudo|xargs|[{])'
CWA="(^|[;&|(]|(^|[[:space:]])${CWK}[[:space:]])[[:space:]]*"
CWW='[^[:space:];&|()"<>]*[$`][^[:space:];&|()<>]*'
# tb_awk: bỏ backtick đơn ở cuối token (`` `mkdir -p` `` trong commit message), trừ khi phần còn lại là từ khoá thư mục:
# `` `echo cd` M ``, `` git `echo -C` M push `` là cd, -C do lệnh con sinh ra.
tb_awk='/^[^`]*`$/ { s = substr($0, 1, length($0) - 1); t = tolower(s)
    if (s != "-C" && t !~ /^(cd|chdir|pushd|sl|set-location|push-location|--chdir|--git-dir|--work-tree|git_dir|git_work_tree|eval|builtin|command)$/) $0 = s }
  { print }'
# dec_awk: giải $'…' của từng dòng như bash (dùng cho dạng dz và cho token bị xé, tk).
# Cắt theo \ và theo nháy rồi in từng mảnh: đọc từng ký tự bằng length/substr hay ghép chuỗi dần là bậc hai
# (awk BWK của macOS: 17 dòng \x41 ×4090 mất 21 giây).
# \xH hay \xHH, \N tới \NNN lấy 8 bit thấp; \uHHHH, \UHHHHHHHH dưới 128 ra ký tự đó, còn lại thành _ (không là chữ
# của luật nào). Mỗi dòng in hai lần: m = 0 như bash ($'…' thật: \0 cắt phần còn lại,
# ; & | xuống dòng giải ra ngắt lệnh trong bash -c, eval), m = 1 cho khi bộ tách nhận nhầm '$' thường là mở $'…'
# (\0 chỉ bỏ ký tự đó, ; & | xuống dòng thành _ để không ngắt luật). Không dùng match với ? liền nhau (mawk 1.3.4
# cho \101 thành \10 rồi 1). Dòng m = 1 chỉ in khi khác dòng m = 0 (gặp \0 hay dấu ngắt giải ra: f).
dec_awk='
        function hv(c) { return index("0123456789abcdef", tolower(c)) - 1 }
        function dec(t, m,   p, n, k, v, i, l, mx) {
          n = split(t, p, "\\")
          printf "%s", p[1]
          for (k = 2; k <= n; k++) {
            if (p[k] ~ /^x[0-9A-Fa-f]/) {
              l = p[k] ~ /^x[0-9A-Fa-f][0-9A-Fa-f]/ ? 3 : 2
              v = 0; for (i = 2; i <= l; i++) v = v * 16 + hv(substr(p[k], i, 1)) }
            else if (p[k] ~ /^[uU][0-9A-Fa-f]/) {
              mx = p[k] ~ /^u/ ? 5 : 9; l = 2
              while (l < mx && substr(p[k], l + 1, 1) ~ /[0-9A-Fa-f]/) l++
              v = 0; for (i = 2; i <= l; i++) v = v * 16 + hv(substr(p[k], i, 1))
              if (v >= 128) v = 95 }
            else if (p[k] ~ /^[0-7]/) {
              l = p[k] ~ /^[0-7][0-7][0-7]/ ? 3 : p[k] ~ /^[0-7][0-7]/ ? 2 : 1
              v = 0; for (i = 1; i <= l; i++) v = v * 8 + substr(p[k], i, 1); v %= 256 }
            else { printf "\\%s", p[k]; continue }
            if (v == 0 || v == 10 || v == 13 || v == 38 || v == 59 || v == 124) f = 1
            if (v == 0 && !m) return
            if (v == 0) { printf "%s", substr(p[k], l + 1); continue }
            if (m && (v == 10 || v == 13 || v == 38 || v == 59 || v == 124)) v = 95
            printf "%c%s", v, substr(p[k], l + 1) } }
        length($0) > 16384 { print; next }
        { n = split($0, q, "\047"); f = 0
          for (m = 0; m < 1 + f; m++) {
            k = 1
            while (k <= n) {
              if (k < n - 1 && q[k] ~ /[$]$/) { printf "%s", substr(q[k], 1, length(q[k]) - 1); dec(q[k + 1], m); k += 2; continue }
              printf "%s%s", q[k], (k < n ? "\047" : ""); k++ }
            print "" } }'
cmd0="$cmd"
budget
case "$raw" in
  *[!\ \	\\]"\\$nl"* | *'$('* | *'`'* | *'${'* | *"\$'"* | *'{'* | *'$@'* | *'$*'* | *'$'[0-9]* | *'$'[A-Za-z_]* | *'$!'*)
    # Chỉ giữ dòng được nối hay có dấu xé ($(, ${, $', `, {a,b}): dòng khác đã có ở các dạng sẵn có, chép lại chỉ làm luật chậm.
    dz="$(printf '%s\n' "$raw" | LC_ALL=C awk '
        $0 ~ /[^ \t\\]\\$/ { printf "%s", substr($0, 1, length($0) - 1); j = 1; next }
        j || /[$][({\047]|`|[{][^{}]*,/ { print; j = 0 }' |
      LC_ALL=C sed -e 's/[$](\([^()]*\))//g' -e 's/[$]{[^{}]*}//g' -e 's/``//g' \
        -e 's/{\([^,{}[:space:]]*\),[^{}[:space:]]*}/\1/g' |
      LC_ALL=C awk "$dec_awk")"
    dzp="$dz"
    budget
    dz="$(printf '%s\n' "$dz" | LC_ALL=C tr -d "\"'\\\\\`")"
    cmd="$cmd$nl$dz"
    # dz2 (4.10, Luật): như dz, thêm dòng chỉ có \ sau dòng nối (`git pu\` ⏎ `\` ⏎ `sh`), $(…) và ${…} lồng (8 lượt:
    # `pu$(echo $(true))sh`, `pu${X:-${Y}}sh`), backtick có nội dung (``pu`true`sh``), biến (`pu$@sh`, `pu$9sh`, `pu$!sh`,
    # `pu$X''sh`), ngoặc nhọn lồng (nhánh đầu, 4 lượt) và một dòng mở ngoặc nhọn như bash, mỗi nhánh một từ có kèm tiền tố, hậu tố
    # (`git {,push}` thành `git push`, `rm -rf {,~}` thành `rm -rf ~`, `{/,}src` thành `/src src`; 8 lượt, trong cùng trước).
    # dz giữ nguyên (backtick có nội dung có thể ghép nhầm với backtick trong nháy), dz2 chỉ thêm dòng.
    # Biến chỉ bỏ khi dính sau chữ (`pu$X''sh`); `rm -rf "$dir"/*`, `$OUT/*` giữ nguyên như main. Dòng mở ngoặc nhọn bỏ qua dòng
    # quá 4 KB, dừng khi dòng ra quá 4 lần dòng vào cộng 256 (`{a,…×3000}{b,…×3000}` là 9 triệu từ) và ngừng mở khi
    # tổng đã ra quá 64 KB (950 dòng ngắn làm $cmd thành 7,5 MB, bash 3.2 quét lại quá 10 giây), biên từ tìm bằng match bắt đầu ở khoảng trắng (substr từng ký tự,
    # hay match kết bằng $ không neo, là bậc hai trên awk BWK và mawk; reviewer PR #64).
    xz='s/[$](\([^()]*\))//g;s/[$]{[^{}]*}//g;s/`[^`]*`//g'
    bz='s/{\([^,{}[:space:]]*\),[^{}[:space:]]*}/\1/g'
    vz='s/\([[:alnum:]_]\)[$][@*0-9!]/\1/g;s/\([[:alnum:]_]\)[$][A-Za-z_][A-Za-z0-9_]*/\1/g'
    budget
    dz2="$(printf '%s\n' "$raw" | LC_ALL=C awk '
        $0 ~ /[^ \t\\]\\$/ || (j && $0 == "\\") { printf "%s", substr($0, 1, length($0) - 1); j = 1; next }
        j || /[$][({\047@*!0-9A-Za-z_]|`|[{][^{}]*,/ { print; j = 0 }' |
      LC_ALL=C sed -e "$vz" -e "$xz" -e "$xz" -e "$xz" -e "$xz" -e "$xz" -e "$xz" -e "$xz" -e "$xz" -e "$vz")"
    budget
    dz2="$(printf '%s\n' "$dz2" | LC_ALL=C sed -e "$bz" -e "$bz" -e "$bz" -e "$bz"
      printf '%s\n' "$dz2" | LC_ALL=C awk 'tot <= 65536 && length($0) <= 4096 && /[{][^{}]*,/ {
        l = $0; cap = 4 * length($0) + 256
        for (it = 0; it < 8 && match(l, /[{][^{}[:space:]]*,[^{}[:space:]]*[}]/); it++) {
          st = RSTART; ln = RLENGTH; h = substr(l, 1, st - 1); t = substr(l, st + ln)
          a = match(h, /[[:space:]][^[:space:]]*$/) ? RSTART + 1 : 1; pre = substr(h, a)
          match(t, /^[^[:space:]]*/); suf = substr(t, 1, RLENGTH); t = substr(t, RLENGTH + 1)
          n = split(substr(l, st + 1, ln - 2), br, ","); out = ""
          for (k = 1; k <= n && length(out) <= cap; k++) out = out (k > 1 ? " " : "") pre br[k] suf
          l = substr(h, 1, a - 1) out t
          if (length(l) > cap) break }
        tot += length(l); print l }')"
    budget
    dz2="$(printf '%s\n' "$dz2" | LC_ALL=C awk "$dec_awk")"
    budget
    dzp="$(printf '%s\n' "$dzp" "$dz2" | LC_ALL=C awk '!s[$0]++')"
    budget
    dz2="$(printf '%s\n' "$dz2" | LC_ALL=C tr -d "\"'\\\\\`")"
    cmd="$cmd$nl$dz2"
    # dz, dz2 xoá hết nháy nên giá trị option có dấu cách trong nháy hay sau `\` bị tách đôi: `git -C "x y" pu``sh -f`,
    # `user.name='a b'`, `a\ b`, `user.name="\"a b\""` thành `x y push`, `b` là lệnh con (verifier PR #87, reviewer PR #88;
    # dq, dq2 không ghép `pu``sh`). Dạng dzq: các dòng của dz, dz2 trước khi xoá nháy, đọc như dq2 (và dq3 khi có `\\"`),
    # để giá trị thành một từ có nháy và `push` đứng sau nó. `$'a b'` vẫn lọt: dec_awk đã bỏ nháy của nó.
    # Chỉ các dòng có dấu xé (bỏ dòng trùng giữa dz và dz2), cùng trần 65536 ký tự như dq2.
    budget
    dq_add "$dzp"
    # Nối dòng thường (` \` cuối dòng) rồi dòng sau có chữ xé (`git \` ⏎ `pu``sh -f`, `npm \` ⏎ `pub``lish`, reviewer PR #88):
    # awk của dz, dz2 chỉ nối khi `\` dính chữ, dạng nối của join_lines không bỏ mở rộng rỗng. Dạng dzc: mỗi chuỗi nối có ít
    # nhất một ` \` (cả `\` dính chữ và dòng chỉ có `\` trong chuỗi) nối thành một dòng, chỉ giữ chuỗi có dấu xé, rồi đọc như
    # dz, dz2 (bỏ mở rộng rỗng, nhánh đầu của ngoặc nhọn, giải $'…', xoá nháy) và dzq. Chỉ thêm dòng: dz, dz2, dzq ở trên
    # giữ nguyên như trước, vì gộp thay cho dòng cũ làm `timeout 60 \` ⏎ `r``m -rf ~` mất `rm` ở đầu dòng (reviewer PR #89).
    # Chuỗi dài hơn 4096 ký tự bỏ qua (dec_awk và bước mở ngoặc nhọn bỏ dòng dài), tổng dừng ở 65536.
    # `\` dính chữ cũng mở hay nối tiếp chuỗi và tự là dấu xé (`git \` ⏎ `pu\` ⏎ `sh -f`, `git pu\` ⏎ `sh \` ⏎ `-f`: dz, dz2
    # chỉ ghép nửa từ; reviewer PR #89 lần 2). Chuỗi chưa đóng ở cuối lệnh cũng in (bộ đọc JSON cắt xuống dòng cuối).
    budget
    cj="$(printf '%s\n' "$raw" | LC_ALL=C awk '
        function pr(l) { if (o && length(l) <= 4096 && tot <= 65536 && (s || l ~ /[$][({\047@*!0-9A-Za-z_]|`|[{][^{}]*,/)) {
            tot += length(l); print l } }
        { l = $0
          if (l ~ /[ \t]\\$/ || l ~ /[^ \t\\]\\$/ || (c && l ~ /\\$/)) {
            if (l ~ /[ \t]\\$/) o = 1; if (l ~ /[^ \t\\]\\$/) s = 1
            c = 1; if (length(b) <= 4096) b = b substr(l, 1, length(l) - 1); next }
          if (c) pr(b l)
          b = ""; c = 0; o = 0; s = 0 }
        END { if (c) pr(b) }')"
    budget
    if [ -n "$cj" ]; then
      dzc="$(printf '%s\n' "$cj" | LC_ALL=C sed -e 's/[$](\([^()]*\))//g' -e 's/[$]{[^{}]*}//g' -e 's/``//g' -e "$bz" |
        LC_ALL=C awk "$dec_awk")"
      budget
      dzc2="$(printf '%s\n' "$cj" | LC_ALL=C sed -e "$vz" -e "$xz" -e "$xz" -e "$xz" -e "$xz" -e "$xz" -e "$xz" -e "$xz" -e "$xz" \
        -e "$vz" -e "$bz" -e "$bz" -e "$bz" -e "$bz" | LC_ALL=C awk "$dec_awk")"
      dzcp="$(printf '%s\n' "$dzc" "$dzc2" | LC_ALL=C awk '!s[$0]++')"
      budget
      cmd="$cmd$nl$(printf '%s\n' "$dzcp" | LC_ALL=C tr -d "\"'\\\\\`")"
      # Riêng từng dạng: gộp dzc với dzc2 thì trần 65536 của dq_add đầy ở ~35 KB chuỗi nối (reviewer PR #89 lần 2).
      budget
      dq_add "$dzc"
      budget
      dq_add "$dzc2"
    fi
    # Cổng push không đọc dz. Một token của lệnh có dấu xé ($(, ${, $', backtick, {, hay \ nối dòng dính chữ) mà xé xong
    # thành từ khoá thư mục (`c$()d M`, ``c``d M``, `$'\x63'd M`, `git -$'\x43' M push`, `c\` ⏎ `d M`, `c{d..d} M`) làm thư
    # mục của push thành chưa biết, tức hỏi. Nối dòng (kể cả dòng chỉ có \ sau nó), $(…), ${…}, cặp backtick và $@ $* $0-9
    # được thay bằng \001 TRƯỚC khi tách token: nội dung của chúng (`c$(: x)d`, `c${X:-}d`, ``c` `d``) không cắt đôi token,
    # và token vẫn mang dấu xé. Token không có dấu xé (cd thường) không qua bước này.
    # Thay trước khi tách không biết nháy: dấu mở trong nháy hay đã thoát (`echo '`'; c``d M`) ghép với dấu thật phía sau và
    # nuốt token xé ở giữa. Nên chạy thêm đường cũ (tách token trước, rồi bỏ phần mở rộng trong token), đường nào ra từ khoá
    # cũng hỏi; đường cũ bỏ backtick đơn ở đầu token (mở lệnh con, `echo "`command -v git`"`) và token là trọn một lệnh con
    # (``bash`` trong commit message), xoá $X $@ $1 $!. Đường mới qua lex_awk (nháy, here-doc, comment) rồi mới ghép cặp
    # (``c`echo \`:\``d``, `echo '`'; cd`:` M`), và thêm một lượt không qua lex_awk (chỉ \` thành \001, như trước) để lex đọc
# sai không làm lọt thứ đã bắt; đường cũ bỏ cả backtick đơn ở cuối token trừ từ khoá thư mục (tb_awk); $(…) ${…} `…` thay 8 lượt cho
    # dạng lồng (`c$($(true))d`, `c${X:-${Y}}d`); $X, $! thành \001 (`c$X'd'`, `c$!d`); dãy có bước (`c{d..d..1}`, `..+1`). Còn lọt: lồng quá
    # 8 tầng, ngoặc trong $(…) (`c$( (:) )d`), $(…) hay backtick trải nhiều dòng (4.10 của docs/viec-can-lam.md).
    budget
    slim "$raw"
    rs="$SL"
    budget
    jn="$(printf '%s\n' "$rs" | LC_ALL=C awk '$0 ~ /[^ \t\\]\\$/ || (j && $0 == "\\") {
          printf "%s\001", substr($0, 1, length($0) - 1); j = 1; next }
        { j = 0; print }')"
    ex="s/[$](\([^()]*\))/$soh/g;s/[$]{[^{}]*}/$soh/g;s/\`[^\`]*\`/$soh/g"
    # lex_awk chạy hai lần: bản mới, và bản ov = 1 đọc $$, $( như main (không lưu/xoá sb, bd ở $(; $$[, $${ vẫn mở $[, ${).
    # Bộ đếm ngoặc không biết ) trong ${…} (`$(echo ${x:-) #})`), nên mỗi bản đọc sai một kiểu; đường nào ra từ khoá cũng hỏi.
    # Không có $( hay $$ thì ov không đổi gì: khỏi lượt thứ hai.
    for lx in "$lex_awk" "BEGIN { ov = 1 }$lex_awk" '{ gsub(/\\`/, "\001"); print }'; do
    case "$lx" in
      *'ov = 1'*) case "$jn" in *'$('* | *'$$'*) ;; *) continue ;; esac ;;
    esac
    budget
    tk="$(printf '%s\n' "$jn" | LC_ALL=C awk "$lx" |
      LC_ALL=C sed -e "$ex" -e "$ex" -e "$ex" -e "$ex" -e "$ex" -e "$ex" -e "$ex" -e "$ex" \
        -e "s/[$][@*0-9!]/$soh/g" -e "s/[$][A-Za-z_][A-Za-z0-9_]*/$soh/g" |
      LC_ALL=C grep -Eo -- "[[:alnum:]_'\"\\\\\$(){}\`,.+$soh-]+" | LC_ALL=C grep -E -- "[\$][({']|\`|[{]|$soh" |
      LC_ALL=C sed -e 's/{\([^,{}[:space:]]*\),[^{}[:space:]]*}/\1/g' -e 's/{\([[:alpha:]]\)[.][.]\1}/\1/g' \
        -e 's/{\([[:alpha:]]\)[.][.]\1[.][.][-+]*[0-9][0-9]*}/\1/g' |
      LC_ALL=C awk "$dec_awk" | LC_ALL=C tr -d "\"'\\\\\`$soh" | LC_ALL=C awk "$kw_awk")"
    [ -z "$tk" ] || shc_unknown=1
    done
    budget
    tk="$(printf '%s\n' "$jn" | LC_ALL=C grep -Eo -- "[[:alnum:]_'\"\\\\\$(){}\`,.+@*!$soh-]+" |
      LC_ALL=C sed -e 's/^`\([^`]*\)$/\1/' -e '/^["'"'"']*`[^`]*`["'"'"']*$/d' | LC_ALL=C awk "$tb_awk" | LC_ALL=C grep -E -- "[\$][({'A-Za-z_@*0-9!]|\`|[{]|$soh" |
      LC_ALL=C sed -e 's/[$](\([^()]*\))//g' -e 's/[$]{[^{}]*}//g' -e 's/[$][A-Za-z_][A-Za-z0-9_]*//g' -e 's/[$][@*0-9!]//g' \
        -e 's/``//g' \
        -e 's/{\([^,{}[:space:]]*\),[^{}[:space:]]*}/\1/g' -e 's/{\([[:alpha:]]\)[.][.]\1}/\1/g' \
        -e 's/{\([[:alpha:]]\)[.][.]\1[.][.][-+]*[0-9][0-9]*}/\1/g' |
      LC_ALL=C awk "$dec_awk" | LC_ALL=C tr -d "\"'\\\\\`$soh" | LC_ALL=C awk "$kw_awk")"
    [ -z "$tk" ] || shc_unknown=1
    # Tên shell rồi một từ do lệnh con sinh ra (`bash `echo -c` 'cd M && git push'`, `sh $(echo -c) …`): cờ và thân là chưa
    # biết, thư mục của push cũng vậy. Có thể có cờ xen giữa (`bash -e`, `bash -o errexit`) hay nháy kép (`bash "$(…)"`); đọc
    # trên $cmd để thấy dạng đã nối dòng (`bash \⏎`…``).
    # Đọc mọi dạng của $cmd (cả dx, dz đã bỏ hết nháy): bỏ dạng nào cũng làm lọt lệnh main vẫn hỏi (đường dẫn shell có
    # khoảng trắng trong nháy, đối số --rcfile có nháy lẻ, cờ xé cả nháy lẫn $(…); reviewer PR #63), nên chịu hỏi thừa
    # `--title "fix zsh" --body "$(…)"`.
    budget
    if LC_ALL=C text_grep "$cmd" -Eiq -- '(^|[^[:alnum:]_.-])((ba|da|z|k|a|mk|y)?sh|bash[0-9.]*|fish)(\.exe)?([[:space:]]+([-+][oO][[:space:]]+[[:alnum:]_]+|[-+][^[:space:]`$"]*))*[[:space:]]+"?(`|[$][(])'; then
      shc_unknown=1
    fi
    # Tên lệnh do mở rộng sinh ra ở vị trí lệnh (`$(echo cd) M`, `` `echo${IFS}cd` M ``, `X=cd; $X M`, `c$( (:) )d M`, `c$(:` ⏎
    # `)d M`; cùng lớp với eval, 4.10): thư mục của push chưa biết. Đọc $raw qua lex_awk với dqm (nháy, thân here-doc che,
    # comment bỏ) rồi cj_awk (nối dòng như bash), che `((`, `$((`, `=(` (số học, mảng) và tìm từ ở vị trí lệnh (cả sau `{`)
    # có $ hay backtick; phép gán
    # (`V=$(cat V)`) không tính. Còn lọt: tên lệnh trong nháy kép (`"$X" M`), sau phép gán tạm (`A=1 $X M`).
    budget
    cw="$(printf '%s\n' "$rs" | LC_ALL=C awk "BEGIN { dqm = 1 }$lex_awk" | LC_ALL=C awk "$cj_awk" |
      LC_ALL=C awk "$ar_awk" | LC_ALL=C sed -e 's/\([[:alnum:]_]\)=[(]/\1=_/g' | LC_ALL=C grep -Eo -- "$CWA$CWW" | LC_ALL=C sed -E -e 's/^[;&|([:space:]]+//' -e "s/^${CWK}[[:space:]]+//" |
      LC_ALL=C grep -Ev -- '^[A-Za-z_][A-Za-z0-9_]*(\[[^]]*\])?[+]?=')"
    [ -z "$cw" ] || shc_unknown=1
    # Ngoặc nhọn ra từ khoá thư mục (`{cd,} M`, `git {-C,} M push`), hay ở đối số của chúng (`cd {M,}`, `git -C {M,} push`):
    # thư mục chưa biết. `mkdir -p src/{a,b}` thì không.
    budget
    if LC_ALL=C text_grep "$raw" -Eiq -- '[{](cd|chdir|pushd|sl|set-location|push-location|builtin|command|-C|--chdir|--git-dir|--work-tree|git_dir|git_work_tree)[=,]|(^|[^[:alnum:]_-])(cd|chdir|pushd|sl|set-location|push-location|-C|--chdir|--git-dir|--work-tree|git_dir|git_work_tree)([[:space:]=]+-[^[:space:]]*)*[[:space:]=]+[^[:space:];&|]*[{][^}]*,'; then
      shc_unknown=1
    fi
    ;;
esac
budget
case "$raw" in
  *'$@'* | *'$*'* | *'${@'* | *'${*'* | *'$'[0-9]* | *'${'[0-9]*)
    if LC_ALL=C text_grep "$cmd" -Eq -- "$SHC"; then
      shc_unknown=1
    fi
    ;;
esac

# Chỉ lấy dòng khớp đầu tiên (-m 1): xét thứ tự luật trên mọi dòng khớp từng chậm gấp đôi main khi mọi dòng chỉ khớp luật
# cuối. Lý do có thể khác bản cũ ở lệnh nhiều dòng, nhưng vẫn hỏi; không luật nào khớp riêng dòng đó thì vẫn hỏi.
budget
cmd_all="$cmd"
[ -z "$bt" ] || { cmd="$cmd$nl$bt"; cmd0="$cmd0$nl$bt"; }
# PowerShell: lệnh sau `$r =`, `return` và trong chuỗi của Invoke-Expression cũng chạy. ps_run <chuỗi> in các dòng có chúng, với
# `;` trước lệnh để các luật dưới coi là đầu lệnh. Cả ba phải đứng ở đầu câu lệnh: trong commit message hay chú thích thì chỉ là
# chữ. Sau `=` là nháy, `$`, số thì chỉ là giá trị.
ps_run() {
  [ "$tool" = PowerShell ] || return 0
  case "$1" in
    *=* | *[rR][eE][tT][uU][rR][nN]* | *[iI][eE][xX]* | *-[eE][xX][pP][rR][eE][sS][sS][iI][oO][nN]*) ;;
    *) return 0 ;;
  esac
  local h='(^|[;{}(&|=])[[:space:]]*' r='[rR][eE][tT][uU][rR][nN][[:space:]]+' v c='([A-Za-z.&\\])'
  v='(\[[^]]*\]?\][[:space:]]*)*[$][{]?[A-Za-z_][A-Za-z0-9_:.{}]*(\[[^]]*\][A-Za-z0-9_.]*)*[[:space:]]*'
  v="(${v},[[:space:]]*)*${v}[+?]*=[[:space:]]*"
  printf '%s\n' "$1" | LC_ALL=C sed -E \
    -e "s/${h}($r|$v)?([iI][eE][xX]|[iI][nN][vV][oO][kK][eE]-[eE][xX][pP][rR][eE][sS][sS][iI][oO][nN])[[:space:]]+(-[cC][oO][mM][mM][aA][nN][dD][[:space:]:]+)?[(]?[\"']/\\1;/g" \
    -e "s/$h$v$c/\\1;\\7/g" -e "s/$h$r$c/\\1;\\2/g" -e t -e d
}
# Lấy từ lệnh gốc: các dạng đã bỏ nháy trong cmd, cmd0 làm `$msg = "firebase deploy"` thành lệnh.
PSA="$(ps_run "${joined:-$raw}")"
[ -z "$PSA" ] || { cmd="$cmd$nl$PSA"; cmd0="$cmd0$nl$PSA"; }
# Windows: `firebase.cmd`, `.\x\twine.exe`, `'C:\Program Files\nodejs\npm.cmd'` thành tên trần, để các luật dưới khỏi kể từng đuôi.
# Thêm dạng này chứ không thay: đường dẫn trong nháy có thể là cả một lệnh (`ssh host "rm -rf / ; ./a/b.exe"`).
case "$cmd" in
  *.[eE][xX][eE]* | *.[cC][mM][dD]* | *.[bB][aA][tT]*)
    cmd="$cmd$nl$(printf '%s\n' "$cmd" | LC_ALL=C sed -E \
      -e "s/[\"'][^\"']*[\\\\/]([A-Za-z0-9_-]+)\.([eE][xX][eE]|[cC][mM][dD]|[bB][aA][tT])[\"']/\\1/g" \
      -e "s/(^|[[:space:];&|(\"'])([^[:space:];&|(\"']*[\\\\/])?([A-Za-z0-9_-]+)\.([eE][xX][eE]|[cC][mM][dD]|[bB][aA][tT])([[:space:];&|)\"']|\$)/\\1\\3\\5/g")"
    ;;
esac
# `Start-Process git -ArgumentList 'push','--force'`: thêm dòng `git push --force` để các luật dưới đọc như lệnh thường. Chỉ lấy
# đoạn của chính Start-Process (tới dấu nối lệnh ngoài nháy; mảng viết nhiều dòng thì nối lại): bỏ nháy ở phần khác thì hỏi oan.
case "$cmd" in
  *[sS][tT][aA][rR][tT]-[pP][rR][oO][cC][eE][sS][sS]* | *[sS][aA][pP][sS][[:space:]]*)
    cmd="$cmd$nl$(printf '%s\n' "$cmd" | LC_ALL=C awk '
      function ci(s,  i, r, c) {
        for (i = 1; i <= length(s); i++) { c = substr(s, i, 1); r = r (c ~ /[a-z]/ ? "[" c toupper(c) "]" : c) }
        return r
      }
      function put(l,  n, i, a) {
        n = split(l, a, SP)
        for (i = 2; i <= n; i++) {
          if (match(a[i], /^([^;&|"\047]|"[^"]*"|\047[^\047]*\047)+/)) a[i] = substr(a[i], 1, RLENGTH)
          gsub(OV, " ", a[i]); gsub(OF, " ", a[i]); gsub(/[][@(),"\047]/, " ", a[i]); sub(/^[[:space:]]+/, "", a[i])
          print a[i]
        }
      }
      BEGIN {
        SP = "(^|[^A-Za-z0-9_-])(" ci("start-process") "|" ci("saps") ")[[:space:]]+"
        OV = "-(" ci("windowstyle") "|" ci("verb") "|" ci("workingdirectory") "|" ci("redirectstandard") "[A-Za-z]+)[[:space:]:]+(\"[^\"]*\"|\047[^\047]*\047|[^[:space:]]+)"
        OF = "-(" ci("filepath") "|" ci("argumentlist") "|" ci("args") "|(" ci("wait") "|" ci("nonewwindow") "|" ci("passthru") ")(:[$][A-Za-z]+)?)([[:space:]:]|$)"
      }
      {
        on = on ? 1 : $0 ~ SP
        buf = buf " " $0
        if (on && $0 ~ /[,(][[:space:]]*$/ && length(buf) < 20000) next
        if (on) put(buf)
        on = 0; buf = ""
      }
      END { if (on) put(buf) }')"
    ;;
esac
# Các công cụ deploy, publish, cơ sở dữ liệu, API khác. Chỉ thêm luật khi lệnh có một chữ khoá của chúng.
shopt -s nocasematch
case "$cmd" in
  *deploy* | *publish* | *release* | *promote* | *rollback* | *destroy* | *remove* | *delete* | *pulumi* | *tofu* | *terragrunt* | \
    *railway* | *vercel* | *netlify* | *docker* | *podman* | *nerdctl* | *gem* | *merge* | *' api '* | *prisma* | *artisan* | \
    *manage.py* | *supabase* | *db:* | *redis-cli* | *mongo* | *' s3 '* | *gsutil* | *gcloud* | *turbo* | *dropdb* | *checkout* | *switch* | *restore* | *stash*) more=1 ;;
  *) more="" ;;
esac
shopt -u nocasematch
if [ -n "$more" ]; then
  # RN: chạy công cụ qua npx, pnpm dlx, poetry run…; AT: phiên bản dính sau tên (`wrangler@latest`); W1: từ con có hậu tố
  # (`deploy:prod`, `deploy-staging`).
  RN="((npx|bunx|pnpx|uvx|(npm|pnpm|yarn|bun)(${S}+(exec|dlx|x))?|(poetry|uv|pipenv|bundle)${S}+(run|exec))(${S}+-[^[:space:]]*)*${S}+)?"
  AT='(@[^[:space:];&|]*)?'
  W1='([:_-][^[:space:];&|"'"'"']*)?'
  M='(-X|--method)[[:space:]=]*["'"'"']?'
  API="gh${O}${S}+api${S}[^;&|]*"
  # Chạy script deploy: đường dẫn ở đầu lệnh (`./deploy.sh`, `bin/deploy`) hay sau trình thông dịch (trừ `bash -n`). Tên có thêm
  # dấu chấm (`deploy.test.ts`) thì không.
  srule "${BN}((ba|z|da)?sh|source|\.|python[0-9.]*|node|ruby|pwsh|bun|(npx${S}+)?(tsx|ts-node))(${S}+-[^n[:space:]][^[:space:]]*)*${S}+[\"']?([^[:space:];&|\"']*/)?deploy[^./[:space:];&|\"']*(\.(sh|bash|py|js|cjs|mjs|ts|ps1|rb))?${E}" "chạy script deploy"
  srule "${BN}(wrangler|firebase(-tools)?|supabase|convex|amplify|eb|kamal|sst|cdk|serverless|sls|sam|copilot)${AT}${S}([^;&|]*${S})?(deploy|destroy|delete|remove|publish|rollback)${E}" "deploy"
  srule "${BN}${RN}(wrangler|firebase(-tools)?|supabase|convex|amplify|sst|cdk|serverless|sls)${AT}${S}([^;&|]*${S})?(deploy|destroy|delete|remove|publish|rollback)${E}" "deploy"
  srule "${BN}gcloud${S}([^;&|]*${S})?((run|app|functions|scheduler)${S}+(jobs${S}+)?deploy|delete)${E}" "deploy hoặc xoá tài nguyên trên gcloud"
  srule "${BN}${RN}(pulumi${O}${S}+(up|update|destroy)|(tofu|terragrunt)${O}${S}+([^;&|]*${S})?(apply|destroy))${E}" "thay đổi hạ tầng"
  srule "${BN}${RN}(railway${O}${S}+(up|redeploy|down)|netlify${AT}${S}([^;&|]*${S})?deploy${S}([^;&|]*${S})?-[a-z]*p[a-z]*|vercel${AT}${S}([^;&|]*${S})?(promote|rollback|remove|rm|--target[=[:space:]]+production))${E}" "deploy"
  srule "${BN}(npm|pnpm|yarn|bun)${O}${S}+(workspace${S}+[^[:space:]]+${S}+)?(run(-script)?${O}${S}+)?(deploy|release|publish)${W1}${E}|${BN}${RN}(turbo|nx)${O}${S}+(run${O}${S}+)?([^[:space:]]*:)?deploy${W1}${E}" "script deploy hoặc publish của dự án"
  srule "${BN}(make|gmake|just|task|rake)${S}+([^;&|]*${S})?(deploy|publish)${W1}${E}" "deploy"
  srule "${BN}${RN}((npm|pnpm|yarn|bun|cargo|poetry|uv|lerna|changeset|vsce|ovsx|hatch|flit|jsr|deno)${AT}${O}${S}+(npm${S}+)?(un)?publish|gem${S}+push)${E}|${BN}(mvnw?|gradlew?)${S}([^;&|]*${S})?([^[:space:]]*:)?(deploy|publish(ToMavenCentral|ToSonatype|Plugins|AllPublications[a-z]*)?)${E}" "publish package"
  srule "${BN}goreleaser${S}+release(${S}+--(clean|rm-dist))*[[:space:]]*([;&|<>)\"']|\$)" "publish bản phát hành"
  srule "${BN}((docker|podman|nerdctl)${O}${S}+((image|compose|manifest)${O}${S}+)?|docker-compose${O}${S}+)push${E}|(docker|podman)${S}[^;&|]*build${S}([^;&|]*${S})?--push(=true)?${E}" "đẩy artifact lên registry"
  # Bỏ mọi thay đổi chưa commit của cả thư mục (quyết định của người dùng 25/12). Bỏ từng tệp thì cho qua. git restore ở dưới.
  srule "${BN}${G}(checkout(${S}[^;&|]*)?${S}[\"']?(\.(/\.)*/?|:/|\*)[\"']?${E}|(checkout|switch)(${S}[^;&|]*)?${S}(-[qfl]*f[qfl]*|--force|--discard-changes)${E}|stash${S}+clear${E})" "bỏ mọi thay đổi chưa commit của cả thư mục"
  srule "gh${O}${S}+(repo|release)${S}+delete|glab${O}${S}+mr${S}+merge" "xoá repo, xoá release hoặc merge (quyết định của người)"
  srule "${API}${M}delete" "gh api xoá tài nguyên trên GitHub"
  srule "${API}(${M}(put|post)[^;&|]*/(auto_)?merges?(\?|${E})|/(auto_)?merges?([?\"']|${S})[^;&|]*${M}(put|post))" "merge qua gh api (quyết định của người)"
  srule "${API}(${M}patch[^;&|]*/git/refs|/git/refs[^;&|]*${M}patch|${M}put[^;&|]*/contents/|/contents/[^;&|]*${M}put)" "ghi thẳng vào nhánh qua gh api"
  srule "prisma${AT}${O}${S}+db${S}+push[^;&|]*--(force-reset|accept-data-loss)|artisan${S}+(migrate:(fresh|reset|refresh)|db:wipe)|manage\.py${S}+(flush|reset_db)${E}|supabase${AT}${O}${S}+db${S}+reset|db:migrate:reset" "xoá hoặc reset database"
  srule "redis-cli${S}[^;&|]*flush(all|db)${E}" "xoá dữ liệu trong database"
  srule "${BX}(dropdb${S}|make${S}+deploy${E})" "xoá database hoặc deploy"
  srule "(docker|podman)${O}${S}+volume${S}+(rm|remove|prune)|((docker|podman)${O}${S}+compose|docker-compose)${S}[^;&|]*down${S}([^;&|]*${S})?(-v|--volumes)${E}|docker${O}${S}+system${S}+prune[^;&|]*--volumes" "xoá volume của docker"
  srule "aws${O}${S}+s3${S}+(rb|rm${S}[^;&|]*--recursive|sync${S}[^;&|]*--delete)|gsutil${S}[^;&|]*rm${S}+([^;&|]*${S})?-[a-z]*r" "xoá dữ liệu trên kho lưu trữ"
fi
hits="$(LC_ALL=C dead_grep "$cmd" -Ei -m 1 "${rule_e[@]}")"
grep_rc "$?"
# Xoá hay định dạng ổ đĩa, và lệnh xoá hẳn dữ liệu của hệ thống. DN là mọi thứ trong /dev trừ null. `format a: b` (YAML, văn xuôi) không phải lệnh format.
if [ -z "$hits" ]; then
  shopt -s nocasematch
  case "$cmd" in
    *format-volume* | *clear-disk* | *remove-partition* | *initialize-disk* | *format[[:space:]]* | *format.com* | *diskpart* | *vssadmin* | *wsl* | *mkfs* | *mkswap* | \
      *wipefs* | *shred* | *blkdiscard* | *sgdisk* | *tee[[:space:]]* | *diskutil* | *of=/dev/* | *of=[\"\']/dev/* | \
      *robocopy* | *clear-recyclebin* | *crontab* | *reg[[:space:]]* | *reg.exe* | *[[:space:]\"\']/dev/*) dk=1 ;;
    *) dk="" ;;
  esac
  shopt -u nocasematch
  if [ -n "$dk" ]; then
    DN='/dev/([^n]|n[^u])'
    DC="(${BN}|(cmd(\.exe)?(${S}+/[a-z])*${S}+/[ck]|(powershell|pwsh)(\.exe)?${S}([^;&|]*${S})?-c[a-z]*)${S}+[\"']?|[\$][a-z_][a-z0-9_:]*[[:space:]]*=[[:space:]]*)"
    seg "$cmd" 'format-volume|clear-disk|remove-partition|initialize-disk|format(\.com)?[[:space:]]+(/|[a-z]:)|diskpart|vssadmin.*delete|wsl.*--unregister|(mkfs|mkswap|wipefs|shred|blkdiscard|sgdisk|dd|tee|cp|mv)[.[:space:]].*/dev/|diskutil.*(erase|partition)|robocopy.*/(mir|purge)|clear-recyclebin|crontab.*-|reg(\.exe)?[[:space:]]+delete'
    if [ -n "$SG" ] && LC_ALL=C text_grep "$SG" -Eiq -- "${DC}(format-volume|clear-disk|remove-partition|initialize-disk|format(\.com)?(${S}+/[^[:space:];&|]+)*${S}+[a-z]:(${S}*([\"';&|)}<>]|[0-9]>|\$|/(fs:|[qyvp]([^a-z0-9_.-]|\$)))|${S}+/)|diskpart(\.exe)?(${S}+/s|${S}*<)|vssadmin(\.exe)?${S}+delete|wsl(\.exe)?${S}+--unregister|(mkfs(\.[a-z0-9]+)?|mkswap|shred|blkdiscard|wipefs${S}([^;&|]*${S})?(-[a-z]*[ao][^[:space:];&|]*|--all|--offset)|sgdisk${S}([^;&|]*${S})?(-[a-z]*[zogdnlrmt][^[:space:];&|]*|--(zap|clear|delete|new|load|replicate|mbrtogpt)))([^a-z0-9][^;&|]*)?${DN}|wipefs${S}+${DN}[^;&|]*${S}(-[a-z]*[ao]|--all|--offset)|sgdisk${S}+${DN}[^;&|]*${S}(-[a-z]*[zogdnlrmt][^[:space:];&|]*|--(zap|clear|delete|new|load|replicate|mbrtogpt))|tee${S}[^;&|]*${DK}|diskutil${S}+(erase|partition)|dd${S}[^;&|]*of=${DK})"; then
      ask_exit "xoá hoặc định dạng ổ đĩa"
    fi
    # cp, mv: chỉ khi ổ đĩa là đích (từ cuối), `cp /dev/sda x.img` là sao lưu.
    if [ -n "$SG" ] && LC_ALL=C text_grep "$SG" -Eiq -- "${DC}((cp|mv)${S}([^;&|]*${S})?${DK}[^[:space:];&|<>]*[[:space:]]*([;&|<>)#]|[0-9]>|\$)|robocopy(\.exe)?${S}[^;&|]*${S}[\"']?/+(mir|purge)${E}|clear-recyclebin${E}|crontab${S}([^;&|]*${S})?-[a-z]*r[a-z]*${E}|reg(\.exe)?${S}+delete${E})"; then
      ask_exit "ghi đè ổ đĩa hoặc xoá hẳn dữ liệu (robocopy /MIR, registry, thùng rác, crontab)"
    fi
  fi
fi
if [ -z "$hits" ] && [ -n "$more" ]; then
  seg "$cmd" 'deploy|publish|release|gcloud|wrangler|firebase|supabase|convex|amplify|serverless|pulumi|tofu|terragrunt|railway|netlify|vercel|turbo|docker|podman|nerdctl|prisma|artisan|manage\.py|db:|redis-cli|gsutil|dropdb|checkout|switch|stash|(^|[^a-z0-9_])(eb|kamal|sst|cdk|sls|sam|copilot|gh|glab|aws|gem)[[:space:]@]'
  if [ -n "$SG" ]; then
    budget
    hits="$(LC_ALL=C dead_grep "$SG" -Ei -m 1 "${seg_e[@]}")"
    grep_rc "$?"
  fi
  # Hai dạng đi qua pipe hay nhiều câu lệnh trong một chuỗi: so trên cả lệnh, mẫu ngắn.
  if [ -z "$hits" ]; then
    shopt -s nocasematch
    case "$cmd" in
      *redis-cli* | *mongo*)
        if LC_ALL=C text_grep "$cmd" -Eiq -- "flush(all|db)[^;&|]*\|[^;&|]*redis-cli|mongo(sh)?${S}[^|]*(dropDatabase|\.drop\(|deleteMany\([[:space:]]*\{[[:space:]]*\})"; then
          hits=1
          reason="xoá dữ liệu trong database"
        fi
        ;;
    esac
    shopt -u nocasematch
  fi
fi
# git restore cả thư mục; chỉ --staged (không kèm --worktree) thì chỉ bỏ khỏi index, không mất gì.
if [ -z "$hits" ]; then
  case "$cmd" in
    *[rR][eE][sS][tT][oO][rR][eE]*)
      seg "$cmd" restore
      SG="$(printf '%s\n' "$SG" | LC_ALL=C awk '/[ \t](--staged|-[A-Za-z]*S)/ && !/[ \t](--worktree|-[A-Za-z]*W)/ { next } { print }')"
      if LC_ALL=C text_grep "$SG" -Eiq -- "${BN}${G}restore(${S}[^;&|]*)?${S}[\"']?(\.(/\.)*/?|:/|\*)[\"']?${E}"; then
        hits=1
        reason="bỏ mọi thay đổi chưa commit của cả thư mục"
      fi
      ;;
  esac
fi
# rm -r và Remove-Item sau tiền tố (`sudo -E`, `timeout 60`, `/bin/`) trên cmd; đích rộng thêm (RMT2) và find xoá cả cây trên cmd0
# (find có bộ lọc tên, `-name '*.pyc' -delete`, thì cho qua).
if [ -z "$hits" ]; then
  RMK='(rm|ri|del|erase|rd|rmdir|remove-item)[[:space:]].*(-[a-z]*r|/s)'
  shopt -s nocasematch
  case "$cmd" in
    *rm* | *ri\ * | *ri | *del* | *erase* | *rd* | *remove-item*)
      seg "$cmd" "$RMK"
      if [ -n "$SG" ] && LC_ALL=C text_grep "$SG" -Eiq -e "${BX}rm${S}+[^;&|]*(-[a-z]*r[a-z]*|--recursive)[^;&|]*${S}${RMT}${E}" \
        -e "${BX}(rm|ri|del|erase|rd|rmdir|remove-item)${S}+([^;&|]*${S})?(${PSF}${S}+([^;&|]*${S})?${PST}|${PST}${S}+([^;&|]*${S})?${PSF})${PSE}"; then
        hits=1
        reason="rm -r trên thư mục rộng"
      fi
      # Đích rộng viết kiểu Windows, ngang RMT2 của Bash: một cấp dưới ổ đĩa (trừ C:\temp, C:\tmp) hay dưới thư mục nhà, hai
      # cấp dưới thư mục hệ thống, .git, thư mục đang đứng, nhiều tầng .. . Trong nháy thì tên có dấu cách. Chỉ so trên cmd0:
      # ở dạng đã bỏ biến thì `"$out\x"` thành `\x`.
      PSN='[^][:space:];&|"'"'"'*<>){(}\\/]'
      PSH='(~|\$home|\$\{?env:(userprofile|home)\}?|%userprofile%)'
      PSY='[a-z]:[\\/]+(users|windows|program files( \(x86\))?|programdata)'
      PSR="\\\$\\{?env:(appdata|localappdata|programfiles|programdata|windir|systemroot|onedrive)\\}?|%(appdata|localappdata|programfiles|programdata|windir|systemroot)%\
|\\\$pwd(\\.path)?|\\((get-location|gl|pwd)\\)(\\.path)?|(\\.\\.[\\\\/])+\\.\\.|(\\.[\\\\/])?\\.git"
      PSW="(([a-z]:[\\\\/]+|${PSY}[\\\\/]+|${PSH}[\\\\/]+)$PSN+|$PSR)([\\\\/]+\\*?)?"
      PSW="($PSW|[\"']${PSW}[\"']|[\"'](([a-z]:[\\\\/]+|${PSY}[\\\\/]+|${PSH}[\\\\/]+)[^\\\\/\"'*;&|]+)([\\\\/]+\\*?)?[\"'])"
      if [ -z "$hits" ]; then
        # Chữ không phải đích: thư mục tạm, giá trị của -Exclude/-Filter/-ErrorAction, đích của `>`, chú thích. `(Join-Path a b)`
        # thành a\b (hai lượt cho dạng lồng), dấu phẩy thành dấu cách, `}` đóng khối thành `;`, dòng kết thúc bằng ống nối với dòng sau.
        PV="(\"[^\"]*\"|'[^']*'|[^[:space:],;&|\"'{}()]+)"
        SP="$(printf '%s\n' "$cmd0" | LC_ALL=C sed -E "s/(^|[[:space:]])#[^\"']*\$//" | LC_ALL=C awk '{ printf "%s%s", $0, ($0 ~ /\|[ \t\r]*$/ ? " " : "\n") }' | LC_ALL=C sed -E \
          -e 's/\$\{([A-Za-z_:]+)\}/$\1/g' \
          -e 's/\[([Ss]ystem\.)?[Ii][Oo]\.[Dd]irectory\]::[Dd]elete\(([^(),]*),[[:space:]]*(\$[Tt]rue|1)[[:space:]]*\)/;remove-item -recurse \2;/g' \
          -e 's/[A-Za-z]:[\\/]+[tT]([eE][mM])?[mM]?[pP]([^A-Za-z0-9_.-]|$)/_\2/g' \
          -e "s/\\([Jj]oin-[Pp]ath[[:space:]]+(-[Pp]ath[[:space:]]+)?[\"']?(\\([^()]*\\)[^[:space:]()\"']*|[^[:space:]()\"']+)[\"']?[[:space:]]+(-[Cc]hild[Pp]ath[[:space:]]+)?[\"']?([^()\"']+)[\"']?\\)/\\2\\\\\\4/g" \
          -e "s/\\([Jj]oin-[Pp]ath[[:space:]]+(-[Pp]ath[[:space:]]+)?[\"']?(\\([^()]*\\)[^[:space:]()\"']*|[^[:space:]()\"']+)[\"']?[[:space:]]+(-[Cc]hild[Pp]ath[[:space:]]+)?[\"']?([^()\"']+)[\"']?\\)/\\2\\\\\\4/g" \
          -e "s/-([Ee]rror[Aa]ction|[Ee][Aa])[[:space:]]+[A-Za-z]+//g" \
          -e "s/-[Ee]xclude[[:space:]]+$PV([[:space:]]*,[[:space:]]*$PV)*//g" \
          -e "s/-([Ii]nclude|[Ff]ilter)[[:space:]]+[\"']?\*(\.\*)?[\"']?([[:space:]]|\$)/ /g" \
          -e "s/-([Ii]nclude|[Ff]ilter)[[:space:]]+$PV([[:space:]]*,[[:space:]]*$PV)*/-_/g" \
          -e "s/>+[[:space:]]*$PV/ /g" \
          -e 's/}/;/g' -e 's/,/ /g')"
        seg "$SP" "$RMK"
        # Ở SP dấu phẩy là dấu cách: `dist,$HOME` lộ ra thư mục nhà. Chỉ với PowerShell, vì `{.,.}./x` của Bash cũng lộ ra `.`.
        PSD="$PSW"
        [ "$tool" != PowerShell ] || PSD="($PSW|$PST)"
        # Có lọc tên (-Include, -Filter) thì không phải xoá cả cây.
        SG="$(printf '%s\n' "$SG" | LC_ALL=C sed -E 's/(^|[;&|{])[^;&|{]* -_[^;&|{]*/\1/g')"
        if [ -n "$SG" ] && LC_ALL=C text_grep "$SG" -Eiq -- "(${BX}(rm|ri|del|erase|rd|rmdir|remove-item)${S}+([^;&|]*${S})?|${PSC})(${PSF}${S}+([^;&|]*${S})?${PSD}|${PSD}${S}+([^;&|]*${S})?${PSF})${PSE}"; then
          hits=1
          reason="xoá đệ quy thư mục rộng (PowerShell/cmd)"
        fi
      fi
      # `gci | ri`: liệt kê cả thư mục rộng, không lọc tên, rồi xoá hết, có -Recurse ở một trong hai lệnh. Lấy trước các dòng có ống vào lệnh xoá: mẫu dài chậm
      # trên grep của BSD.
      SG=""
      [ -n "$hits" ] || SG="$(LC_ALL=C text_grep "$SP" -Ei "\\|${S}*((%|foreach(-object)?)${S}*\\{${S}*)?(rm|ri|del|erase|rd|rmdir|remove-item)(${S}|[;&|)}\"']|\$)")"
      [ -z "$SG" ] || SG="$(LC_ALL=C text_grep "$SG" -Eio -- "(^|[;&|({\"'])${S}*(gci|get-childitem|dir|ls)(${S}+(-(force|recurse|file|directory|hidden|path|literalpath|fo|r)(:\\\$true)?|${PST}|${PSW}))*${S}*\\|${S}*((%|foreach(-object)?)${S}*\\{${S}*)?(rm|ri|del|erase|rd|rmdir|remove-item)(${S}[^;&|]*|[;&|)}\"']|\$)")"
      if [ -n "$SG" ] && LC_ALL=C text_grep "$SG" -Eiq -- "${S}-r(e[a-z]*)?(:\\\$true)?${PSE}"; then
        hits=1
        reason="xoá đệ quy thư mục rộng (PowerShell/cmd)"
      fi
      ;;
  esac
  case "$cmd0" in
    *rm* | *find*)
      [ -n "$hits" ] || seg "$cmd0" 'rm[[:space:]].*(-[a-z]*r|--recursive)|find.*[[:space:]]-(delete|exec)'
      if [ -z "$hits" ] && [ -n "$SG" ]; then
        if LC_ALL=C text_grep "$SG" -Eiq -- "${BX}rm${S}+[^;&|]*(-[a-z]*r[a-z]*|--recursive)[^;&|]*${S}(${RMT2}${E}|${RMDE})"; then
          hits=1
          reason="rm -r trên thư mục rộng"
        elif LC_ALL=C text_grep "$SG" -Eiq -- "${BX}find(${S}+-[HLP])*(${S}+(${RMT}|${RMT2}|${RMD}))*(${S}+(-depth|-xdev|-mount|-(type|mindepth|maxdepth)${S}+[^[:space:]]+))*${S}+(-delete${E}|-exec(dir)?${S}+([^[:space:]]*/)?rm${S}[^;&|]*-[a-z]*r)"; then
          hits=1
          reason="find xoá cả cây thư mục rộng"
        fi
      fi
      ;;
  esac
  shopt -u nocasematch
fi
# Chạy thẳng script deploy của dự án (`./deploy.sh`, `bin/deploy prod`, `.\deploy.ps1`, `powershell -File deploy.ps1`).
# So trên lệnh đã nối dòng: ở dạng giữ dòng, tham số của `git add \` ⏎ `scripts/deploy.sh` đứng đầu dòng như một lệnh.
if [ -z "$hits" ]; then
  dps=""
  case "$tool:$raw" in
    PowerShell:*\\[dD]eploy*)
      # Đổi \ thành / thì chữ trong danh sách file cũng thành lệnh: đòi đuôi .ps1…, bỏ dòng nối sau `,` hay `(`. `& '` thành `& "`,
      # `. .\x.ps1` và `$r = .\x.ps1` thành `.\x.ps1`.
      dps="$(printf '%s\n' "${joined:-$raw}" | LC_ALL=C tr '\\' / | LC_ALL=C sed -E -e "s/&[[:space:]]*'/\& \"/g" \
        -e 's/(^|[;&|{(])[[:space:]]*[.][[:space:]]+/\1 /g' \
        -e "s/(^|[;&|{(])[[:space:]]*[$][A-Za-z_]+[[:space:]]*=[[:space:]]*([^\"'[:space:]])/\\1 \\2/g" | LC_ALL=C awk '!c { print } { c = /[,(][ \t\r]*$/ }')"
      [ -z "$PSA" ] || dps="$dps$nl$(printf '%s\n' "$PSA" | LC_ALL=C tr '\\' /)"
      ;;
  esac
  for dpl in "${joined:-$raw}${PSA:+$nl$PSA}" "$dps"; do
    dx1='?'
    [ "$dpl" != "$dps" ] || dx1=""
    [ -n "$dpl" ] && [ -z "$hits" ] || continue
    case "$dpl" in
      *[dD]eploy*.ps1* | *[dD]eploy*.[cCbB]*)
        seg "$dpl" 'deploy'
        if LC_ALL=C text_grep "$SG" -Eiq -e "${BN}(powershell|pwsh)(\.exe)?(${S}+-[a-z]+(${S}+[^-[:space:];&|\"'][^[:space:];&|\"']*)?)*${S}+[\"']?([^[:space:]\"']*/)?deploy([_-][^[:space:]\"'/]*)?\.ps1${E}" -e "${BN}cmd(\.exe)?(${S}+/[a-z])+${S}+[\"']?([^[:space:]\"']*[/\\\\])?deploy([_-][^[:space:]\"'/]*)?\.(cmd|bat)${E}"; then
          hits=1
          reason="chạy script deploy"
        fi
        ;;
    esac
    case "$dpl" in
      */[dD]eploy*)
        # Có heredoc thì đòi đuôi .sh…: dòng `build/deploy` khi tạo .gitignore không phải lệnh.
        lt='<'
        case "$raw" in *"$lt$lt"*) dx1="" ;; esac
        seg "$dpl" '/deploy'
        if [ -n "$SG" ] && LC_ALL=C text_grep "$SG" -Eiq -- "(^|[;&|(\`{]|${BQ})[[:space:]]*((${BA}|${BP})([[:space:]]+-[^[:space:];&|]*)*[[:space:]]+)*\"?(\\\$\\(dirname \"?\\\$[^)]*\\))?[^[:space:];&|\"'=()]*/deploy([_-][^./[:space:];&|\"']*)?(\\.(sh|bash|ps1|cmd|bat))${dx1}[\"']?([[:space:];&|)<>]|\$)"; then
          hits=1
          reason="chạy script deploy"
        fi
        ;;
    esac
  done
fi
# gh api graphql: mutation thường viết nhiều dòng, xét cả lệnh.
if [ -z "$hits" ]; then
  case "$cmd" in
    *graphql*)
      if LC_ALL=C text_grep "$cmd" -Eiq -- 'mergePullRequest|enablePullRequestAutoMerge|updateRefs?[^a-z]|deleteRef|deleteRepository|createCommitOnBranch' &&
        LC_ALL=C text_grep "$cmd" -Eiq -- "gh${O}${S}+api${S}+([^;&|]*${S})?graphql"; then
        hits=1
        reason="ghi vào GitHub qua gh api graphql"
      fi
      ;;
  esac
fi
# SQL nằm khác dòng với client (heredoc, chuỗi nhiều dòng) hay đưa qua pipe: xét cả lệnh, client phải ở vị trí lệnh.
if [ -z "$hits" ]; then
  SQC='(psql|mysql|mariadb|sqlite3|sqlcmd|duckdb|clickhouse(-client)?)'
  SQD="(drop${S}+(table|database|schema)|truncate${S}+(table${S}+)?[a-z_\"\`]|delete${S}+from)${S}*"
  shopt -s nocasematch
  case "$cmd" in
    *sql* | *mariadb* | *duckdb* | *clickhouse*)
      if LC_ALL=C text_grep "$cmd" -Eiq -- "$SQD" &&
        seg "$cmd" "$SQC" &&
        LC_ALL=C text_grep "$SG" -Eiq -- "${BX}${SQC}([[:space:]]|\$)|(docker|podman|kubectl)${S}[^;&|]*(exec|run)${S}[^;&|]*${SQC}([[:space:]]|\$)"; then
        hits="$SQD"
        reason="lệnh SQL xoá dữ liệu"
      fi
      ;;
  esac
  shopt -u nocasematch
fi
if [ -n "$hits" ] && [ -z "$reason" ]; then
  reason="lệnh khớp một mẫu hành động không đảo ngược được"
  i=0
  while [ "$i" -lt "${#rule_re[@]}" ]; do
    budget
    if LC_ALL=C text_grep "$hits" -Eiq -- "${rule_re[$i]}"; then
      reason="${rule_why[$i]}"
      break
    fi
    i=$((i + 1))
  done
fi
cmd="$cmd_all"

# Các hàm dưới ghi kết quả vào biến (RD, LA, UQ, EN, EO, SD) thay vì in ra: gọi qua $(...) là một lần fork cho mỗi
# cd ở mỗi cách đọc (4.3).
# gone <đường>: đường tuyệt đối (POSIX hay C:/…), không có .. hay \, mà không phải thư mục (lúc này cd tới đó lỗi). [ -d ]
# là builtin, không fork. Dạng C:/… là cwd mà Python của Windows nhận khi Git Bash đổi đường POSIX: không kết luận được thì
# mỗi cd vào thư mục chưa có tốn một subshell (PR #55). Trên Linux đường đó vốn không cd được. Đường có .. (cd -L khác -P),
# có \ hay chỉ `C:` thì không kết luận: coi như có. Hệ nào bỏ `..` theo
# chữ (/nope/.. vào được) thì cd ../M sau cd /nope vẫn tới được M: cũng coi như có.
gone() {
  case "$1" in
    *..* | *\\*) return 1 ;;
    /* | [A-Za-z]:/*) [ ! -d "$1" ] && [ ! -d "$1/.." ] ;;
    *) return 1 ;;
  esac
}
# git_unread <thư mục>: gọi khi git đọc nhánh ở thư mục ra rỗng. 0 nếu thư mục (đường vật lý) hay một tầng trên có `.git`
# hay HEAD, tức git có repo để đọc mà không đọc được: safe.directory khi chủ sở hữu khác, repo hỏng, git không chạy. Khi
# đó nhánh thật có thể là nhánh chính, nên push phải hỏi (main cho qua như thư mục ngoài repo; reviewer PR #92). Thư mục
# ngoài repo (không có gì ở mọi tầng) thì 1. Chỉ chạy khi nhánh rỗng: một subshell cho đường vật lý, còn lại là builtin.
git_unread() {
  local g
  g="$(CDPATH='' cd -P -- "$1" 2>/dev/null && printf '%s' "$PWD")" || return 1
  # Gốc `/` thành rỗng: "//.git" là đường mạng (UNC) trên Cygwin/MSYS, tra tên có khi vài giây (T-k).
  g="${g%/}"
  while :; do
    if [ -e "$g/.git" ] || [ -e "$g/HEAD" ] || [ -L "$g/HEAD" ]; then return 0; fi
    [ -n "$g" ] || return 1
    g="${g%/*}"
  done
}
# strip_q <từ>: bỏ một " ở đầu, một " ở cuối, rồi một ' ở đầu, một ' ở cuối, như ${d#\"} ${d%\"} ${d#\'} ${d%\'}, kết quả
# trong SQ. Xét ký tự đầu/cuối bằng case rồi mới cắt một ký tự: ${d#\"} trên từ dài mà không khớp chậm bậc hai
# (~180 KB: 2,6 giây cho bốn phép, reviewer PR #70).
strip_q() {
  SQ="$1"
  case "$SQ" in \"*) SQ="${SQ#?}" ;; esac
  case "$SQ" in *\") SQ="${SQ%?}" ;; esac
  case "$SQ" in \'*) SQ="${SQ#?}" ;; esac
  case "$SQ" in *\') SQ="${SQ%?}" ;; esac
}
# resolve_dir <gốc> <đường dẫn>: đường dẫn tuyệt đối giữ nguyên, tương đối thì nối vào gốc. Kết quả trong RD.
resolve_dir() {
  local d="$2"
  # Đường đã đọc theo bash (EN của expand_dir, đối số thứ ba là n) thì không bỏ nháy lần nữa: thư mục tên có nháy kép
  # (`cd "\"main repo\""` tới `"main repo"`) từng bị đọc thành `main repo` (verifier PR #71).
  if [ "${3:-}" != n ]; then
    strip_q "$d"
    d="$SQ"
  fi
  case "$d" in
    . | ./) RD="$1" ;; # cd . ở lại thư mục đó: không nối /. (1500 lần `cd .` thành 1500 thư mục khác chữ, 4.3)
    \~ | \~/*) RD="$HOME${d#\~}" ;;
    /* | [A-Za-z]:*) RD="$d" ;;
    # Đường tương đối từ gốc `/` (cd hay git -C sau `cd /`): bash nối thành `/đường` (không thêm `/` khi gốc đã có), không
    # phải `//đường` mà Cygwin/MSYS đọc là máy chủ mạng (tra tên vài giây, `gone` bỏ đường, nhánh của đường thật không được
    # đọc; T-l). `~/x` khi HOME=/ và "$HOME/x" thì bash ghép đúng chữ thành `//x` (cd thất bại trên MSYS), nên giữ như cũ.
    *) trim_slash "$1" && RD="$TS/$d" ;;
  esac
}
# trim_slash <đường>: bỏ một `/` cuối (nếu có), kết quả trong TS. Xét bằng case rồi cắt một ký tự: ${x%/} trên đường dài
# không có `/` cuối quét cả chuỗi (180 KB: ~0,5 giây mỗi lần ở bash 5.2 UTF-8, như strip_q).
trim_slash() {
  case "$1" in */) TS="${1%?}" ;; *) TS="$1" ;; esac
}
# nb_add: cộng độ dài RD (byte) vào nb (tổng độ dài các đường đã gom); quá BYTE_MAX thì đặt reason, trả 1 để người gọi thôi duyệt.
nb_add() {
  # Cận trên số byte, không phụ thuộc locale: tên toàn ký tự 4 byte có số byte gấp 4 số ký tự (reviewer PR #69), mà
  # LC_ALL=C không giúp được trên Git Bash (Cygwin coi locale C là UTF-8, ${#RD} vẫn đếm ký tự: CI Windows PR #70).
  # Đường có ký tự ngoài ASCII thì tính 4 byte mỗi ký tự (UTF-8 dài nhất).
  # Đối số (tuỳ chọn) 1/0: người gọi đã biết RD có/không có ký tự ngoài ASCII (vòng cd suy từ cur và từ nối vào), khỏi quét
  # lại đường dài (một phép so mẫu trên ~1000 ký tự UTF-8 ~50 µs, mỗi cd nhiều lần).
  local n="${#RD}" b
  b="$n"
  case "${1:-}" in
    1) b=$((4 * n)) ;;
    0) ;;
    *) case "$RD" in *[![:ascii:]]*) b=$((4 * n)) ;; esac ;;
  esac
  nb=$((nb + b))
  # Công ghép (resolve_dir, nối mảng) cũng tính vào ngân sách UQW_MAX, ~2 µs mỗi ký tự với bash 3.2: lệnh gộp nhiều trần
  # (cd nhiều đoạn nháy, nhiều `cd .`, -C đường dài) dưới mọi trần từng mất 6,5 giây (reviewer PR #83). Theo ký tự, không
  # theo cận byte: nhân 4 thì đường tiếng Việt bị hỏi thừa (reviewer PR #84).
  uqw=$((uqw + 2 * n))
  if [ "$nb" -gt "$BYTE_MAX" ]; then
    reason="push sau cd qua đường nối dồn quá dài: hơn $BYTE_MAX byte"
    return 1
  fi
  [ "$uqw" -le "$UQW_MAX" ] && return 0
  uqw_reason
  return 1
}
# uqw_reason: lý do khi vượt ngân sách công UQW_MAX, như nhau dù chỗ nào (nb_add hay bước kiểm sau expand_dir) làm vượt
# trước: thứ tự đó tuỳ độ dài các đường, tức tuỳ cwd (CI macOS PR #84). Các đường đã gom quá PART_MAX thành phần thì nói
# thêm (như sau vòng lặp, trên các đường đã bỏ trùng: cl nằm cả trong dl, RD có thể là đường đã gom; reviewer PR #84):
# một lần awk, chỉ khi vượt ngân sách.
uqw_reason() {
  local np
  reason="push sau cd hay git -C qua đường nối dồn quá dài hay quá nhiều đoạn nháy: không đọc hết các thư mục"
  np="$(printf '%s\n' "${dl[@]}" "${cl[@]}" "$RD" | awk '!s[$0]++ { n += gsub("/", "/") } END { print n + 0 }')"
  [ "$np" -gt "$PART_MAX" ] && reason="push sau cd qua đường nối dồn quá dài: hơn $PART_MAX thành phần"
}
# read_c <đoạn khớp>: đọc một -C (LA, EO, EN; en là EN khi phải đọc thêm nó). 1: đã có lý do hỏi, 2: bỏ qua từ này.
read_c() {
  budget
  ngx=$((ngx + 1))
  if [ "$ngx" -gt "$GCX_MAX" ]; then
    reason="push sau quá nhiều git -C: không đọc hết các thư mục"
    return 1
  fi
  arg_read "$1" "$a"
  [ -n "$q" ] && [ "${#LA}" -gt 4096 ] && { longw=1; return 2; }
  arg_expand "$LA" "$um" || { unknown=1; return 1; }
  if [ "$uqw" -gt "$UQW_MAX" ]; then
    uqw_reason
    return 1
  fi
  en="$EN"
  case "$EO" in *[\"\'\\]*) ;; *) [ "$EN" != "$EO" ] || en="" ;; esac
}
# EN trùng chữ EO vẫn phải đọc khi EO có nháy hay \: resolve_dir bỏ nháy EO lần nữa (`git -C '"main repo"'` cho EO = EN =
# `"main repo"`, đọc thành `main repo`; reviewer PR #73). Lần đọc thêm cũng tính vào GC_MAX: bash 3.2 nối mảng bậc hai,
# `git -C '"q"' status; `×8200 từng mất ~12,7 giây.
# gc_join <đích> <cờ n của resolve_dir> [<đích tương đối> <có ký tự ngoài ASCII>]: ghép đích của một -C vào c. 1: quá trần.
gc_join() {
  ngc=$((ngc + 1))
  if [ "$ngc" -gt "$GC_MAX" ]; then
    reason="push sau quá nhiều git -C và cd: không đọc hết các thư mục"
    return 1
  fi
  if [ -n "${3:-}" ]; then
    if [ -n "${cl_se[$ci]}" ]; then RD="${c%?}/$3"; else RD="$c/$3"; fi
    if [ -n "${cl_na[$ci]}" ]; then nb_add 1; else nb_add "$4"; fi || return 1
  else
    resolve_dir "$c" "$1" "$2"
    nb_add || return 1
  fi
  dl+=("$RD")
}
# dir_caps <n>: đặt gd là các đường đã gom (bỏ trùng, bỏ `gone`; chỉ khi có hơn <n> đường), hỏi khi quá PART_MAX hay DIR_MAX.
# Không quá <n> thì khỏi xét `gone` từng đường (một phép so mẫu trên mỗi đường dài: ~0,09 giây với 290 đường nối dồn ~1000
# ký tự UTF-8, long-dotchain4). Mỗi thành phần của đường là một lần stat khi cd (-P và -L), đường nối dồn (`cd a/..` dài rồi
# 289 `cd ..`) thành hàng triệu thành phần: quá timeout (reviewer PR #68), nên đếm `/` của mọi đường bằng một lần awk.
dir_caps() {
  local d np=0
  budget
  gd=()
  for d in $(printf '%s\n' "${dl[@]}" | awk -v dm="$1" '!s[$0]++ { u[++k] = $0; n += gsub("/", "/") }
      END { if (k > dm) for (i = 1; i <= k; i++) print u[i]; printf "\001%d\n", n }'); do
    budget
    case "$d" in $'\001'*) np="${d#?}"; continue ;; esac
    [ -z "$d" ] || gone "$d" || gd+=("$d")
  done
  if [ "$np" -gt "$PART_MAX" ]; then
    reason="push sau cd qua đường quá dài: hơn $PART_MAX thành phần"
  elif [ "${#gd[@]}" -gt "$DIR_MAX" ]; then
    reason="push sau quá nhiều thư mục cần đọc nhánh: hơn $DIR_MAX đường"
  fi
}
# cur_props: tính chất của cur cho vòng cd (c_na: có ký tự ngoài ASCII, c_dd: có `..` hay `\`, c_se: có `/` cuối), quét
# cur một lần; vòng cd cập nhật chúng khi nối từ tương đối mà khỏi quét lại.
cur_props() {
  c_na=""
  c_dd=""
  c_se=""
  case "$cur" in *[![:ascii:]]*) c_na=1 ;; esac
  case "$cur" in *..* | *\\*) c_dd=1 ;; esac
  case "$cur" in */) c_se=1 ;; esac
}
# Đối số: trong nháy, hoặc chuỗi không có khoảng trắng. ARG_BS cho \<ký tự> là escape (bash:
# main\ repo); ARG_PS coi \ là ký tự thường (PowerShell: C:\vnstock\; git push). Xét cả hai.
ARG_BS='("[^"]*"|'"'"'[^'"'"']*'"'"'|([^[:space:];&|\\]|\\.)+\\?|\\)'
ARG_PS='("[^"]*"|'"'"'[^'"'"']*'"'"'|[^[:space:];&|]+)'
# Từ ghép nhiều đoạn nháy ("a b"/'..', "a b/"x, "x/"\.\.) là một đường với bash. Đọc thành lượt RIÊNG, thêm vào hai
# lượt trên: nháy đóng của một chuỗi đứng trước (echo "cd x"; cd M) làm cách đọc này nuốt cả cd thật phía sau, nên
# không được thay cách đọc cũ.
ARG_BSQ='("[^"]*"|'"'"'[^'"'"']*'"'"'|[^[:space:];&|"'"'"'\\]|\\.)+\\?'
ARG_PSQ='("[^"]*"|'"'"'[^'"'"']*'"'"'|[^[:space:];&|"'"'"'])+'
# Lượt từ ghép thứ ba: trong nháy kép của bash, \" không đóng nháy (`cd "\"main repo\""` tới thư mục `"main repo"`). Lượt
# RIÊNG, không thay ARG_BSQ: nháy kép đứng trong nháy đơn (`echo 'cd "x\"'; cd M`) thì cách đọc này nuốt cd thật phía sau,
# còn ARG_BSQ đóng nháy ở `\"` nên vẫn bắt (reviewer PR #73). Chỉ chạy trên dạng có `\"`.
ARG_BSQE='("([^"\\]|\\.)*"|'"'"'[^'"'"']*'"'"'|[^[:space:];&|"'"'"'\\]|\\.)+\\?'

# last_arg <đoạn khớp> <regex đối số>: đối số cuối của đoạn, bỏ tiền tố -Path:, --git-dir=, GIT_DIR=... Kết quả trong LA.
last_arg() {
  local t="" re="$2"
  [[ $1 =~ ($re)$ ]] && t="${BASH_REMATCH[1]}"
  la_tail "$t"
}
# la_tail <đối số>: bỏ tiền tố -Path:, --git-dir=… như last_arg, kết quả trong LA.
la_tail() {
  local t="$1"
  shopt -s nocasematch
  [[ $t =~ ^(-(literal)?path:|--chdir=|--git-dir=|--work-tree=|git_dir=|git_work_tree=)(.+)$ ]] && t="${BASH_REMATCH[3]}"
  shopt -u nocasematch
  LA="$t"
}


# expand_dir <đích> <bash|ps>: bỏ nháy, thay $HOME, $PWD, $CLAUDE_PROJECT_DIR, $env:USERPROFILE, %USERPROFILE%.
# Còn biến, lệnh lồng hay %VAR% thì không biết thư mục: trả mã 1. EO: đường theo cách cũ (chỉ bỏ nháy hai đầu,
# `\ ` là dấu cách); EN: đường đọc theo unquote_word, rỗng khi từ không đọc được (nháy lẻ). Cả hai đều được xét.
expand_dir() {
  local d="$1" rc
  EN=""
  # Công ước lượng (xem UQW_MAX): mỗi lần đọc tốn theo độ dài từ, unquote_word thêm mỗi đoạn một lần chép phần còn lại.
  uqw=$((uqw + 12 * ${#1}))
  strip_q "$d"
  d="$SQ"
  # `\ ` thành dấu cách. ${d//\\ / } trên từ dài chậm bậc hai trở lên với bash 3.2 (4000 `a\ b/..`, 28 KB: ~22 giây ở
  # UTF-8, reviewer PR #69): từ dài thì thay bằng awk (một fork, tuyến tính). RS là \001 để giữ nguyên xuống dòng, chữ x
  # cuối để $(...) không bỏ xuống dòng cuối; từ có \001 thì vẫn thay bằng bash.
  if [ "$tool" != PowerShell ]; then
    case "$d" in
      *'\ '*)
        if [ "${#d}" -gt 1024 ] && case "$d" in *$'\001'*) false ;; *) true ;; esac; then
          d="$(printf '%s' "$d" | LC_ALL=C awk 'BEGIN { RS = "\001" } { gsub(/\\ /, " "); printf "%s", $0 }'; printf x)"
          d="${d%x}"
        else
          d="${d//\\ / }"
        fi
        ;;
    esac
  fi
  subst_dir "$d" || return 1
  EO="$SD"
  # Đường quá PATH_MAX (4096) không cd được: khỏi đọc thêm (mỗi đoạn một lần chép phần còn lại của từ).
  [ "${#1}" -le 4096 ] || return 0
  unquote_word "$1" "$2"
  rc=$?
  uqw=$((uqw + UQN * (${#1} + 64) / 2))
  [ "$rc" = 1 ] && return 1
  if [ "$rc" = 0 ]; then
    # n: tên biến đã được xét ở dạng gốc ($d ở trên): dạng đọc theo bash mất ranh giới tên (`$HOME\x` thành `$HOMEx`).
    subst_dir "$UQ" n || return 1
    EN="$SD"
  fi
  return 0
}

# Đường tắt của last_arg và expand_dir (đoạn khớp không quá 4096 ký tự, bỏ một dấu tách `;&|(` đầu của GDRE). Khoảng
# trắng của mọi regex đối số là [[:space:]]; chỉ nháy và `\` cho một lần khớp vượt qua nó.
# - Đoạn không có nháy, `\`, ký tự ngoài ASCII (khoảng trắng Unicode ở UTF-8) hay `\r\v\f`, không kết thúc bằng khoảng trắng, từ
#   cuối (sau dấu cách hay tab cuối) không có `;&|`: không lần khớp nào vượt qua khoảng trắng, từ cuối khớp trọn, nên đối số
#   là từ cuối (rồi bỏ tiền tố như last_arg). Regex `($re)$` của last_arg bậc hai theo độ dài đoạn: `cd>`×1350 rồi ` .`
#   (4 KB) mất ~0,12 giây mỗi lần đọc, ba lần mỗi lệnh.
# - Từ cuối là một đoạn nháy `"S"` hay `'S'` (S không có `\`), đứng sau dấu cách hay tab, phần trước nó không có nháy hay
#   `\`: mọi regex đối số khớp trọn đoạn nháy từ nháy mở, không lần khớp nào bắt đầu sớm hơn (khoảng trắng chặn), nên đối số
#   là `"S"` (không có tiền tố để bỏ).
# Khi đối số là từ thường hay đoạn nháy mà S chỉ gồm chữ thường (chữ, số: không chữ nào là khoảng trắng hay dấu đặc biệt
# của các bước đọc; `-_./+@,`; trong nháy thêm dấu cách) thì expand_dir cũng khỏi đọc: không nháy (ngoài cặp ở hai đầu),
# `\`, `$`, backtick, `%`, `~` nên strip_q bỏ đúng cặp nháy, subst_dir, unquote_word (một đoạn) giữ nguyên, EO = EN = S
# (EN rỗng khi đối số quá 4096 ký tự), công cộng vào uqw như expand_dir (AF = 1, giá trị trong AFV). Mỗi cd từng qua hai
# regex, hai lần subst_dir (bảy phép thay, nocasematch) và unquote_word: phần lớn thời gian của 299 `cd ..`, 300
# `git -C 'q'`, 299 `cd "a b"` (runner Windows chậm ~10 lần Linux). Mẫu case, không regex: bash biên dịch lại regex mỗi lần
# `=~` (~50 µs).
AFS=" $(printf '\t')"
AFX="$(printf '\r\v\f')"
AF=""
AFV=""
AFU='^.*$'
# arg_read <đoạn khớp> <regex đối số>: như last_arg (kết quả trong LA); AF = 1 khi expand_dir đi đường tắt.
arg_read() {
  local w="$1" p t c
  AF=""
  if [ "${#w}" -le 4096 ]; then
    # Byte UTF-8 hỏng (bộ đọc JSON bằng sed giữ byte thô): regex của last_arg không khớp qua byte đó, nên đọc ra đối số khác
    # (`cd "<0xff>../m"` thành `../m"`). Đường tắt thì đọc như bash, có thể cho qua thứ last_arg làm hỏi (reviewer): đọc như
    # last_arg. `.` của regex không khớp byte hỏng ở locale nhiều byte; chỉ xét khi có ký tự ngoài ASCII.
    case "$w" in *[![:ascii:]]*) [[ $w =~ $AFU ]] || { last_arg "$1" "$2"; return 0; } ;; esac
    case "$w" in [\;\&\|\(]*) w="${w#?}" ;; esac
    c=""
    case "$w" in *\") c='"' ;; *\') c="'" ;; esac
    if [ -n "$c" ]; then
      t="${w%?}"
      case "$t" in *"$c"*) ;; *) last_arg "$1" "$2"; return 0 ;; esac
      p="${t%"$c"*}"
      t="${t:${#p}+1}"
      case "$p" in *[$AFS]) ;; *) last_arg "$1" "$2"; return 0 ;; esac
      case "$p$t" in *[\"\'\\]*) last_arg "$1" "$2"; return 0 ;; esac
      case "$p" in *[\"\']*) last_arg "$1" "$2"; return 0 ;; esac
      LA="$c$t$c"
      # $AFS trong nhóm ký tự: shellcheck tưởng [:alnum:] thiếu ngoặc ngoài. Không dùng [:blank:]: ở UTF-8 nó gồm khoảng
      # trắng Unicode, mà last_arg tách từ ở đó.
      # shellcheck disable=SC2101
      case "$t" in *[![:alnum:]_./+@,\ -]* | '') ;; *) AF=1; AFV="$t" ;; esac
      return 0
    fi
    case "$w" in *[\"\'\\]* | *[$AFX]* | *[![:ascii:]]* | *[$AFS] | '') last_arg "$1" "$2"; return 0 ;; esac
    case "$w" in *[$AFS]*) ;; *) last_arg "$1" "$2"; return 0 ;; esac
    p="${w%[$AFS]*}"
    t="${w:${#p}+1}"
    case "$t" in *[\;\&\|]*) last_arg "$1" "$2"; return 0 ;; esac
    # shellcheck disable=SC2101
    case "$t" in
      *[![:alnum:]_./+@,-]*) la_tail "$t" ;;
      *) LA="$t"; AF=1; AFV="$t" ;;
    esac
    return 0
  fi
  last_arg "$1" "$2"
}
# arg_expand <LA> <bash|ps>: như expand_dir; sau arg_read đi đường tắt thì khỏi đọc lại.
arg_expand() {
  if [ -n "$AF" ]; then
    EO="$AFV"
    EN=""
    uqw=$((uqw + 12 * ${#1}))
    [ "${#1}" -le 4096 ] || return 0
    uqw=$((uqw + (${#1} + 64) / 2))
    EN="$AFV"
    return 0
  fi
  expand_dir "$1" "$2"
}

# k_var <HOME|PWD|CLAUDE_PROJECT_DIR|USERPROFILE>: 0 khi lệnh không gán lại biến đó. Biến bị gán lại trong chính lệnh (tên
# đứng riêng, không sau `$`, `${`, `:` hay `%`: `HOME=x`, `export HOME=x`, `read HOME`, `unset PWD`; PowerShell
# `Set-Item Env:HOME`, `$env:HOME = …` ở mọi chỗ) không còn giá trị của môi trường hook (reviewer PR #170, #172). Đếm cả chữ
# trong chuỗi (`echo HOME`): chỉ hỏi thừa khi lệnh còn dùng biến đó làm thư mục. Tính một lần cho mỗi biến và chỉ khi
# subst_dir gặp nó (cờ kh, kp, kc, ku: rỗng là chưa tính, 0 là không gán lại): mỗi grep là một fork, ~0,1 giây trên Git Bash.
k_var() {
  local f="" re
  # shellcheck disable=SC2016
  local vre='(^|[^$A-Za-z0-9_{:%])' envset='(^|[^$A-Za-z0-9_{])env:NAME([^A-Za-z0-9_]|$)|[$][{]?env:NAME[}]?[[:space:]]*=([^=]|$)'
  case "$1" in HOME) f="$kh" ;; PWD) f="$kp" ;; CLAUDE_PROJECT_DIR) f="$kc" ;; USERPROFILE) f="$ku" ;; esac
  if [ -z "$f" ]; then
    f=0
    case "$1" in
      HOME) [ -n "$HOME" ] || f=1 ;;
      USERPROFILE) [ -n "${USERPROFILE:-$HOME}" ] || f=1 ;;
    esac
    re="${vre}$1([^A-Za-z0-9_]|\$)"
    case "$1" in
      HOME) { LC_ALL=C text_grep "$cmd" -Eq -- "$re" || LC_ALL=C text_grep "$cmd" -Eiq -- "${envset//NAME/HOME}"; } && f=1 ;;
      USERPROFILE) LC_ALL=C text_grep "$cmd" -Eiq -- "$re|${envset//NAME/USERPROFILE}" && f=1 ;;
      *) LC_ALL=C text_grep "$cmd" -Eq -- "$re" && f=1 ;;
    esac
    case "$1" in HOME) kh="$f" ;; PWD) kp="$f" ;; CLAUDE_PROJECT_DIR) kc="$f" ;; USERPROFILE) ku="$f" ;; esac
  fi
  [ "$f" = 0 ]
}

# subst_dir <đường> [n]: thay biến đã biết ở đầu đường (xem expand_dir), kết quả trong SD; còn biến thì trả 1.
subst_dir() {
  local d="$1" r
  # Tên dài hơn chỉ trùng phần đầu ($HOMEDIR, $PWDX, $HOME_X, $CLAUDE_PROJECT_DIRS; PowerShell còn cho `?` và chữ Unicode
  # vào tên: $HOME?X, $HOMEé) là biến chưa biết: từng bị thay như $HOME rồi ghép đuôi (`/home/uDIR`), `gone` bỏ đường,
  # push cho qua (reviewer PR #169). Chỉ biết tên khi sau nó là hết từ hay một dấu phân cách. Dạng đã đọc theo bash (n)
  # thì không xét lại: `$HOME\x` (PowerShell) thành `$HOMEx` ở đó, dạng gốc đã xét.
  if [ "${2:-}" != n ]; then
    for r in HOME PWD CLAUDE_PROJECT_DIR; do
      case "$d" in "\$$r"?*) case "${d#"\$$r"}" in [/\\.:\"\'-]*) ;; *) return 1 ;; esac ;; esac
    done
  fi
  # Biến bị gán lại trong lệnh (kh, kp, kc, ku, xem cổng push) hay $PWD sau một cd (kpc): không biết giá trị.
  case "$d" in
    '$HOME'* | '${HOME}'* | \~ | \~/*) k_var HOME || return 1 ;;
    '$PWD'* | '${PWD}'*) [ -z "${kpc:-}" ] && k_var PWD || return 1 ;;
    '$CLAUDE_PROJECT_DIR'* | '${CLAUDE_PROJECT_DIR}'*) k_var CLAUDE_PROJECT_DIR || return 1 ;;
    '%USERPROFILE%'*) k_var USERPROFILE || return 1 ;;
  esac
  d="${d/#\$HOME/$HOME}"
  d="${d/#\$\{HOME\}/$HOME}"
  d="${d/#\$PWD/${cwd:-.}}"
  d="${d/#\$\{PWD\}/${cwd:-.}}"
  [ -n "${CLAUDE_PROJECT_DIR:-}" ] && d="${d/#\$CLAUDE_PROJECT_DIR/$CLAUDE_PROJECT_DIR}"
  [ -n "${CLAUDE_PROJECT_DIR:-}" ] && d="${d/#\$\{CLAUDE_PROJECT_DIR\}/$CLAUDE_PROJECT_DIR}"
  d="${d/#%USERPROFILE%/${USERPROFILE:-$HOME}}"
  shopt -s nocasematch
  # Cùng lý do cho $env:… ($env:HOMEPATH là biến có thật trên Windows): có ngoặc thì sau tên phải là `}`, không ngoặc thì
  # phần sau tên rỗng hay bắt đầu bằng / hoặc \; khác thì là biến chưa biết (r chứa `$`, hỏi ở dưới).
  if [[ $d =~ ^\$(\{?)env:(userprofile|home)(.*)$ ]]; then
    r="${BASH_REMATCH[3]}"
    if [ -n "${BASH_REMATCH[1]}" ]; then
      case "$r" in '}'*) r="${r#?}" ;; *) r='$' ;; esac
    elif [ "${2:-}" != n ]; then
      case "$r" in '' | /* | \\*) ;; *) r='$' ;; esac
    fi
    case "${BASH_REMATCH[2]}" in h*) k_var HOME || r='$' ;; *) k_var USERPROFILE || r='$' ;; esac
    d="${USERPROFILE:-$HOME}$r"
  fi
  shopt -u nocasematch
  case "$d" in *'$'* | *'`'* | *%*%*) return 1 ;; esac
  SD="$d"
}

# Push khi có dính tới nhánh chính thì hỏi. Không đoán refspec hay lệnh nào chạy ở đâu (redirect,
# option, đường dẫn chứa chữ git/push, nhiều lệnh push, popd... đều làm việc đoán sai), mà gom
# MỌI thư mục lệnh có thể chạm tới: thư mục của phiên, đích của mọi cd/pushd/Set-Location (nối
# tiếp nhau), đích của mọi -C, --git-dir, --work-tree, GIT_DIR= (tính từ từng thư mục trên).
# Có một thư mục ở nhánh chính là hỏi; đích là biến hay lệnh lồng (không biết trước) cũng hỏi.
# LC_ALL=C như rule(): cmd gồm các dạng bỏ nháy, mà grep -Ei ở locale UTF-8 chậm bậc hai trên dòng dài có nhiều chữ git
# (`g\it -x` ×6000 thành `git -x git -x …` mất 11 giây). Mẫu là ASCII, dạng đã đổi Unicode sang ASCII nằm trong cmd.
# Byte UTF-8 hỏng (chỉ có khi đọc JSON bằng sed): grep, regex của từng hệ đọc qua nó một kiểu, nên token bị nháy xé (torn)
# và thư mục đọc ra không tin được. Hỏi mọi lệnh có chữ push. `.` của regex không khớp byte hỏng ở locale nhiều byte; chỉ
# xét khi có ký tự ngoài ASCII.
case "$raw" in *[![:ascii:]]*) [[ $raw =~ $AFU ]] || shc_unknown=1 ;; esac
budget
# Merge vào nhánh chính ngay trên máy cũng hỏi (quyết định của người dùng 25/12), trừ --ff-only, --abort, --quit. Dùng chung cách
# tìm thư mục, nhánh của push; chỉ có merge thì chỉ giữ lý do "đang ở nhánh chính", không hỏi vì thư mục chưa biết (cuối khối).
gate=""
if [ -z "$reason" ]; then
  if LC_ALL=C text_grep "$cmd" -Eiq -- "${G}push" || { [ -n "$shc_unknown" ] && LC_ALL=C text_grep "$cmd" -iq -- push; }; then
    gate=push
  else
    case "$cmd" in
      *[mM][eE][rR][gG][eE]*)
        seg "$cmd${PSA:+$nl$PSA}" merge
        printf '%s\n' "$SG" | LC_ALL=C grep -Eio -- "${BN}${G}merge(${S}[^;&|]*|\$)" |
          LC_ALL=C awk '{ # bỏ các lần merge chỉ tua nhanh hay huỷ; chữ trong nháy (-m "… --abort") hay comment không tính
              l = tolower($0); match(l, /merge/); l = substr(l, RSTART + 5); sub(/["\047].*|[ \t]#.*/, "", l)
              if (l !~ /[ \t]--(ff-only|abort|quit|help)([ \t]|$)/ || l ~ /[ \t]--(no-)?ff([ \t]|$)/) f = 1
            } END { exit !f }'
        if [ "${PIPESTATUS[2]}" -eq 0 ]; then
          gate=merge
          if [ -z "$base_read" ]; then
            base_branch="$(CDPATH='' cd -P -- "${cwd:-.}" 2>/dev/null && git_branch)"
            [ "$base_branch" = '?' ] && ask_exit "không kiểm kịp trong $TMAX giây (máy chậm hay lệnh dài)"
            base_read=1
          fi
          # Phiên ở nhánh chính mà merge chạy trên nhánh khác (`git checkout feat/x && git merge main`, `cd ../feat && git
          # merge main`, `git -C ../feat merge main`): cho qua khi đọc được chắc. Chỉ tin chuỗi mà mọi dấu nối từ đầu lệnh tới
          # merge là `&&` (nối bằng `;` hay xuống dòng thì cd, checkout lỗi mà merge vẫn chạy), mỗi lệnh có dạng dưới đây,
          # và cả lệnh có một lần merge. In: L<đích cd>, P<đích -C>, N<nhánh mới>, B<nhánh có sẵn>. Dạng khác thì duyệt như push.
          # Lệnh dài quá 4096 ký tự cũng vậy: vài bước dưới đây bậc hai theo độ dài.
          mt=""
          [ "${#raw}" -gt 4096 ] || mt="$(printf '%s\n' "$raw" | LC_ALL=C tr '\n' ';' | LC_ALL=C awk '
            function tgt(t) { # đích của cd hay -C: bỏ nháy; rỗng khi không đọc chắc được
              sub(/^[ \t]+/, "", t); sub(/[ \t]+$/, "", t)
              if (t ~ /^"[^"\\$`!]+"$/ || t ~ /^\047[^\047]+\047$/) t = substr(t, 2, length(t) - 2)
              else if (t !~ /^[A-Za-z0-9_.\/:@%+,=-]+$/) return ""
              return t ~ /^[-~]/ ? "" : t
            }
            {
              # Tách lệnh rồi mới tìm chữ, không dùng một regex trải qua cả dòng: `git git git …` dài thành bậc hai.
              if (tolower($0) ~ /git_|--git-dir|--work-tree/) exit 1
              gsub(/&&[ \t]*\\?;[ \t]*/, "\\&\\& ") # xuống dòng (đã đổi thành `;`) ngay sau && là cùng một chuỗi
              if (/\\/) exit 1
              # Số dính liền chữ trước nó là của tên (`cd ../feat2>/dev/null`), không phải của phép chuyển hướng.
              gsub(/[ \t][0-9&]?>[ \t]*\/dev\/null/, ""); gsub(/[ \t]2>&1/, "")
              k = split(tolower($0), c, /[;&|]+/)
              for (i = 1; i <= k; i++) if (c[i] ~ /merge/ && c[i] ~ /git/) m++
              if (m != 1) exit 1
              k = split($0, p, "&&")
              for (n = 1; n <= k; n++) if (p[n] ~ /merge/ && p[n] ~ /git/) break
              if (n > k) exit 1
              for (i = 1; i <= n; i++) {
                x = p[i]; sub(/^[ \t]+/, "", x); sub(/[ \t]+$/, "", x)
                if (i == n) break
                if (x ~ /^(cd|pushd)[ \t]/) {
                  sub(/^(cd|pushd)/, "", x); t = tgt(x)
                  if (t == "" || sw) exit 1
                  o = o "L" t "\n"
                  continue
                }
                if (x !~ /^[A-Za-z0-9_.\/:@%+,= \t-]+$/) exit 1
                l = split(x, w, /[ \t]+/)
                if (w[1] == "git" && w[2] ~ /^(checkout|switch)$/) {
                  j = 3
                  if (w[j] ~ /^(-q|--quiet)$/) j++
                  t = "B"
                  if (w[j] ~ (w[2] == "checkout" ? "^-[bB]$" : "^-[cC]$")) { t = "N"; j++ }
                  if (w[j] !~ /^[A-Za-z0-9_]/ || toupper(w[j]) == "HEAD" || l > j + (t == "N")) exit 1
                  sw = 1; o = o t w[j] "\n"
                } else if (w[1] == "git") {
                  if (w[2] !~ /^(fetch|pull|status|log|diff|show|add|rev-parse)$/) exit 1
                } else if (tolower(x) ~ /git/ || w[1] !~ /^(npm|npx|pnpm|yarn|make|cargo|go|pytest|echo|ls|pwd|cat|true|test|mkdir)$/) exit 1
              }
              if (x !~ /^git[ \t]+merge([ \t;|&]|$)/) {
                if (sw || !match(x, /^git[ \t]+-C[ \t]+("[^"]*"|\047[^\047]*\047|[^ \t"\047]+)[ \t]+merge([ \t;|&]|$)/)) exit 1
                x = substr(x, 1, RLENGTH)
                sub(/^git[ \t]+-C/, "", x); sub(/merge.?$/, "", x); t = tgt(x)
                if (t == "") exit 1
                o = o "P" t "\n"
              }
              if (o == "") exit 1
              printf "%s", o
            }')" || mt=""
          if [ -n "$mt" ] && [ -z "${CDPATH:-}${GIT_DIR+x}${GIT_WORK_TREE+x}" ]; then
            # Nhánh lúc merge chạy; rỗng khi không chắc (cd lỗi, tên không phải nhánh: `git checkout src/tệp-đã-xoá`, HEAD).
            mb="$(set -f
              IFS="$nl"
              nb=""
              sb=""
              cd -- "${cwd:-.}" 2>/dev/null || exit 0
              for d in $mt; do
                v="${d#?}"
                case "$d" in
                  (L*) cd -L -- "$v" >/dev/null 2>&1 || exit 0 ;;
                  (P*) cd -P -- "$v" >/dev/null 2>&1 || exit 0 ;;
                  (N*) sb="$v" nb="$nb$nl$v$nl" ;;
                  (B*)
                    sb="$v"
                    case "$nb" in (*"$nl$v$nl"*) continue ;; esac
                    r="$(git_branch for-each-ref '--format=%(refname)' "refs/heads/$v" "refs/remotes/origin/$v")"
                    case "$nl$r$nl" in
                      (*"$nl?$nl"*) printf '?'; exit 0 ;;
                      (*"${nl}refs/heads/$v$nl"* | *"${nl}refs/remotes/origin/$v$nl"*) ;;
                      (*) exit 0 ;;
                    esac ;;
                esac
              done
              if [ -n "$sb" ]; then printf '%s\n' "$sb"; else git_branch; fi)"
            [ "$mb" = '?' ] && ask_exit "không kiểm kịp trong $TMAX giây (máy chậm hay lệnh dài)"
            [ -z "$mb" ] || text_grep "$mb" -Eqx -- "$MAIN_BR" || exit 0
          fi
        fi
        ;;
    esac
  fi
fi
if [ -n "$gate" ]; then
  base="${cwd:-.}"
  # Lệnh push quá dài thì hỏi ngay, khỏi gom thư mục (push_long, PUSH_CMD_MAX ở trên): lệnh gốc có sẵn `git … push` thì đã
  # hỏi trước khi dựng các dạng; tới đây là push chỉ thấy ở dạng đã đọc lại (nháy xé, thân bash -c…).
  push_long && reason="push trong lệnh quá dài: hơn $PUSH_CMD_MAX byte"
  # Nhánh đọc được là nhánh lúc hook chạy: `git checkout main && git merge x && git push` từ nhánh feature thì push xảy ra trên
  # main. Đi qua các lệnh đổi nhánh và push theo thứ tự của từng dạng; push khi lần đổi gần nhất là sang nhánh chính thì hỏi.
  # `git checkout main -- tệp`, `git checkout main tệp` chỉ lấy tệp; `git checkout -b x` sau đó thì đã rời nhánh chính.
  if [ -z "$reason" ]; then
    case "$cmd" in
      *[cC]heckout* | *[sS]witch* | *branch*)
        # awk in mỗi lệnh một dòng: M (sang nhánh chính), O (sang nhánh khác), "? tên" (checkout một tên: nhánh hay tệp thì xem
        # có tệp đó không), "-" (về nhánh trước), P (push). Bỏ nháy và redirect (`2>/dev/null`) trước khi đọc; từ bắt đầu bằng `#` là
        # comment. Không cắt comment bằng sed: nháy đã bỏ nên `-m "Merge #12" && git push` mất luôn phần push.
        for f in "${forms[@]}"; do
          budget
          sw="$(printf '%s\n' "$f" | LC_ALL=C tr -d "\"'\r" |
            LC_ALL=C sed -E -e 's/[0-9]*[<>]+&?[[:space:]]*[^[:space:];&|()<>]*/ /g' |
            LC_ALL=C grep -Eio -- "${G}(push|(checkout|switch|branch|merge)(${S}+[^[:space:];&|()<>]+)*)" |
            LC_ALL=C awk -v main="^$MAIN\$" '
              function out(x) { if (x != last) print x; last = x }
              function to(t) { sub(/^(refs\/)?heads\//, "", t); out(tolower(t) ~ main ? "M" : "O") }
              {
                for (i = 2; i <= NF; i++) if (tolower($i) ~ /^(push|checkout|switch|branch|merge)$/) break
                v = tolower($i)
                if (v == "push") { out("P"); next }
                if (v == "merge") { if (tolower($0) !~ /[ \t]--(ff-only|abort|quit|help)([ \t]|$)/) out("P"); next }
                t = ""; n = 0; mv = 0; tr = 0; done = 0
                for (i++; i <= NF; i++) {
                  a = $i
                  if (a ~ /^#/) break
                  if (v == "branch") { if (a ~ /^(-m|-M|--move)$/) mv = 1; else if (a !~ /^-/) t = a; continue }
                  if (a == "--") { if (i < NF) done = 1; break }
                  if (a ~ /^--(orphan|create|force-create)$/) { to($(i + 1)); done = 1; break }
                  if (a ~ /^--(orphan|create|force-create)=/) { sub(/^[^=]*=/, "", a); to(a); done = 1; break }
                  if (a ~ /^-[qfmpldtg]*[bBcC]/) { sub(/^-[qfmpldtg]*[bBcC]/, "", a); to(a == "" ? $(i + 1) : a); done = 1; break }
                  if (a ~ /^(-t|--track)/) { tr = 1; continue }
                  if (a == "-" || a !~ /^-/) { n++; if (n == 1) t = a }
                }
                if (v == "branch") { if (mv && tolower(t) ~ main) out("M"); next }
                if (done || n != 1) next
                if (tr) sub(/^[^\/]*\//, "", t)
                if (t == "-" || t == "@{-1}") out("-")
                else if (tolower(t) ~ main || v == "switch" || tr) to(t)
                else out("? " t)
              }')"
          on=""
          was=""
          IFS="$nl"
          set -f
          for m in $sw; do
            budget
            case "$m" in
              M) on=1; was=1 ;;
              O) on="" ;;
              -) on="$was" ;;
              P) [ -n "$on" ] && reason="push hay merge sau khi chuyển sang nhánh chính trong cùng lệnh" ;;
              *) [ -e "${cwd:-.}/${m#??}" ] || on="" ;;
            esac
            [ -n "$reason" ] && break
          done
          set +f
          IFS=$' \t\n'
          [ -n "$reason" ] && break
        done
        ;;
    esac
  fi
  # cd của bash (kể cả trong bash -c '...', { }, if/then, có --, -P, -L), Set-Location/
  # Push-Location của PowerShell (kể cả -Path x, -Path:x, -PassThru).
  CDS='(cd|chdir|pushd|sl|set-location|push-location)'
  CD_MAX=300 # số cd tối đa được đọc trong một cách đọc của lệnh push (4.3)
  # Số lần ghép (git -C × thư mục cd đã gom) tối đa của cả lệnh, và số subshell đọc nhánh tối đa: 299 cd và 250 git -C từng
  # mất 15 giây (bash 3.2 quá 60), mỗi thư mục có `..` tốn tới hai subshell chạy git (reviewer PR #55). Quá thì hỏi.
  GC_MAX=10000
  # Số -C (cả --git-dir, --work-tree…) tối đa được đọc (last_arg + expand_dir) của cả lệnh: GC_MAX chỉ đếm lần ghép, mà mỗi
  # -C tốn một lần đọc dù không ghép, nên `git -C q status; `×5000 rồi push (ngay dưới GC_MAX) mất 7,3 giây với bash 3.2
  # ở UTF-8, Git Bash quá timeout (4.3). Đếm ở mỗi cách đọc (2 lượt với -C không nháy, 4 với -C có nháy, thêm lượt khi
  # lệnh nối dòng hay có \", thêm lượt R, Q, D, A, A2 khi có cd có redirect, W khi có cd dạng N: ngưỡng thực tế khi đó thấp hơn, chạm thì hỏi). Chỉ
  # đếm số -C, không đếm công mỗi -C: đối số nhiều đoạn nháy (`"a"'b'…`) vẫn quá timeout
  # dưới trần (còn lại của 4.3). Không hạ ngưỡng này: 600 `git -C xN/..` sau một cd phải tới được DIR_MAX (trần DIR_MAX
  # nay xét sau mỗi lượt, nên ca đó dừng sau lượt đầu). Quá thì hỏi.
  GCX_MAX=3000
  # Ngân sách công của mọi lần đọc đường (expand_dir) trong vòng cd và vòng -C: CD_MAX và GCX_MAX đếm số lần, mà một lần
  # đọc từ 60 đoạn nháy tốn ~8 ms với bash 3.2 ở UTF-8 (đường 1 đoạn ~1 ms): 740 `git -C "a"'b'…(60 đoạn)` rồi push từng
  # mất 25 giây, 299 cd như vậy 10,6 giây (reviewer PR #82). Đơn vị xấp xỉ µs với bash 3.2 ở UTF-8 (đo trong guard):
  # 12 mỗi ký tự của từ (last_arg, strip_q, subst_dir, regex), cộng mỗi đoạn (độ dài + 64)/2. Quá ~2 giây thì hỏi. Chỉ
  # tính expand_dir và nb_add (2 mỗi ký tự ghép): trước đó gộp nhiều trần (cd nhiều đoạn, cd ., -C đường dài ghép tới gần
  # BYTE_MAX) dưới mọi trần từng mất 6,5 giây (4.3).
  UQW_MAX=2000000
  # Tổng độ dài các đường gom được: mỗi cd nối vào đường trước (cur), nên chuỗi cd dài nối dồn (3 cd `a/..`×1000 rồi 289
  # `cd ..`) là ~3,5 MB mỗi cách đọc, 13,5 giây với bash ở UTF-8 (verifier PR #68). Quá thì hỏi.
  BYTE_MAX=2000000
  SUB_MAX=64
  PART_MAX=60000 # tổng thành phần (dấu /) của các đường cần cd: 299 `cd ..` từ thư mục sâu 8 là ~46000
  DIR_MAX=512 # số đường (chưa bỏ trùng thư mục thật) tối đa được cd để đọc lại: mỗi cd là một lần stat trên Git Bash
  # Trước cd: dấu tách, từ khoá (cả time, !, while/until, elif, eval) và phép gán đứng trước lệnh (x=1 cd M).
  # CDCUT cắt phần trước cd của mỗi kết quả grep, tuyến tính: last_arg chạy regex ($re)$ bậc hai theo độ dài từ không có
  # dấu cách, nên phép gán dài trước cd (x=<190 KB> cd M) từng quá timeout (reviewer 4.10). Kết quả bắt đầu bằng N khi cd
  # chỉ khớp nhờ tiền tố mới (phép gán, time, !, while, until, elif, eval), O khi không.
  # Redirect trong tiền tố (chỉ lượt P, D khớp được, CDA_R, CDA_D): bỏ qua như phép gán, kể cả đích tách bằng khoảng trắng.
  CDCUT='{ s = $0; n = length(s); p = 1; nw = 0; rt = 0
    while (p <= n) {
      c = substr(s, p, 1)
      if (index(";&|(`\"\047{$ \t", c)) { p++; continue }
      q = p
      while (q <= n && (c = substr(s, q, 1)) != " " && c != "\t") q++
      t = tolower(substr(s, p, q - p))
      if (rt) { rt = 0; p = q; continue }
      if (t ~ /^[0-9]*[<>]+[&|]?$/) { nw = 1; rt = 1; p = q; continue }
      if (t ~ /^[0-9]*[<>]/) { nw = 1; p = q; continue }
      if (t ~ /^(then|do|else|if|builtin|command|exec)$/) { p = q; continue }
      if (t ~ /^(elif|while|until|time|eval|!)$/ || t ~ /^[a-z_][a-z0-9_]*=/) { nw = 1; p = q; continue }
      break
    }
    print (nw ? "N" : "O") substr(s, p) }'
  CDA='(^|[;&|(`"'"'"'{]|\$\(|(^|[[:space:]])(then|do|else|elif|if|while|until|time|eval|builtin|command|exec|!)[[:space:]])[[:space:]]*([A-Za-z_][A-Za-z0-9_]*=[^[:space:];&|]*[[:space:]]+)*'
  # Lượt P: tiền tố còn nhận redirect (`>/dev/null cd M`, `2> err cd M`), như phép gán (dạng N: chỉ thêm thư mục).
  # Đích không rỗng, không chứa dấu tách của CDA: lần thử từ mỗi dấu tách dừng ở dấu tách kế tiếp (không bậc hai), và
  # `> cd M` (chạy M, ghi ra tệp cd) không đọc thành cd.
  CDA_R='(^|[;&|(`"'"'"'{]|\$\(|(^|[[:space:]])(then|do|else|elif|if|while|until|time|eval|builtin|command|exec|!)[[:space:]])[[:space:]]*(([A-Za-z_][A-Za-z0-9_]*=[^[:space:];&|]*|[0-9]*[<>]+[&|]?[[:space:]]*[^[:space:];&|"'"'"'(`{$]+)[[:space:]]+)*'
  # Lượt D: như CDA_R mà đích được có `$` (`2>$LOG cd M`; `${LOG}`, `"$LOG"` thì chưa đọc: `{`, nháy là dấu tách của
  # CDA). `$` đứng riêng không phải dấu tách của CDA, `$(` có `(` nên
  # vẫn dừng: không bậc hai. Riêng lượt D, không đổi CDA_R của P: lần khớp giả sớm hơn (`echo ">$x cd "; >/dev/null cd M`)
  # có đối số trong nháy nuốt cd thật mà P đọc (reviewer).
  CDA_D='(^|[;&|(`"'"'"'{]|\$\(|(^|[[:space:]])(then|do|else|elif|if|while|until|time|eval|builtin|command|exec|!)[[:space:]])[[:space:]]*(([A-Za-z_][A-Za-z0-9_]*=[^[:space:];&|]*|[0-9]*[<>]+[&|]?[[:space:]]*[^[:space:];&|"'"'"'(`{]+)[[:space:]]+)*'
  # Lượt A2: như CDA_D mà đích còn được có `${LOG}` (tên biến trong ngoặc nhọn, không gì khác: `{` là dấu tách của CDA, lần
  # thử từ `{` của nó không tới được tên lệnh cd). Riêng lượt A2, không đổi CDA_D của D: lần khớp giả sớm hơn
  # (`echo ">${x} cd "; 2>$LOG cd M`) có đối số trong nháy nuốt cd thật mà D đọc.
  CDA_A='(^|[;&|(`"'"'"'{]|\$\(|(^|[[:space:]])(then|do|else|elif|if|while|until|time|eval|builtin|command|exec|!)[[:space:]])[[:space:]]*(([A-Za-z_][A-Za-z0-9_]*=[^[:space:];&|]*|[0-9]*[<>]+[&|]?[[:space:]]*([^[:space:];&|"'"'"'(`{]|\$\{[A-Za-z_][A-Za-z0-9_]*\})+)[[:space:]]+)*'
  # Thư mục gom vào mảng: nối chuỗi chép lại cả chuỗi mỗi lần, bậc hai theo số cd (4.3). Mảng không rỗng (bash < 4.4
  # với set -u báo lỗi khi mở rộng mảng rỗng).
  dl=("$base")
  unknown="$shc_unknown"
  longw=""
  # Thư mục của phiên ở nhánh chính thì hỏi ngay, khỏi duyệt mọi cd: lệnh có rất nhiều cd có thể quá timeout (4.3), và
  # mỗi dạng thêm (nháy xé từ khoá thư mục, thân bash -c) là thêm một lượt duyệt.
  budget
  if [ -n "$base_read" ]; then
    branch="$base_branch"
  else
    branch="$(CDPATH='' cd -P -- "$base" 2>/dev/null && git_branch)"
  fi
  [ "$branch" = '?' ] && ask_exit "${reason:-không kiểm kịp trong $TMAX giây (máy chậm hay lệnh dài)}"
  # Đọc được nhánh thì thư mục của phiên có mặt, nên dòng đầu của phys (đường vật lý của gd, bắt đầu bằng base) là nó:
  # vòng đọc nhánh khỏi gọi git lại ở đó (cùng thư mục, cùng env, cùng kết quả).
  skip_base=""
  # base có xuống dòng thì vòng phys (đọc gd theo dòng) cắt nó, dòng đầu có thể là thư mục khác: không bỏ (reviewer).
  case "$base" in *"$nl"*) ;; *) [ -n "$branch" ] && skip_base=1 ;; esac
  text_grep "$branch" -Eqx -- "$MAIN_BR" && reason="push khi đang ở nhánh $branch"
  if [ -z "$reason" ] && [ -z "$branch" ] && git_unread "$base"; then
    reason="push trong repo mà git không đọc được nhánh (safe.directory, repo hỏng): có thể là nhánh chính"
  fi
  # Duyệt dòng trong bộ nhớ (IFS là xuống dòng, set -f để đường dẫn không bị glob), không dùng
  # here-doc, cùng lý do text_grep (lib.sh) tránh <<<: here-doc lớn (và mọi here-doc trên bash
  # < 5.1) đi qua file tạm, đĩa đầy hay TMPDIR không ghi được thì vòng không chạy lần nào và push
  # lọt qua.
  set -f
  IFS="$nl"
  ngc=0
  ngx=0
  uqw=0
  RD="" # uqw_reason đọc RD, có thể trước lần resolve_dir đầu tiên (set -u)
  nb=0
  # Dạng che `\"` trong nháy kép (lex_awk với dm = 1: `\"` thành `\<002>`, đọc nháy như bash): `echo "x\" cd q"; cd M` thì mọi
  # lượt trên dạng gốc đều thấy `cd q"; cd "…` (ARG_BSQ đóng chuỗi ở `\"`, ARG_BSQE bắt đầu khớp ở `"` thứ hai) và nuốt cd
  # thật phía sau (4.3). Thêm cho vòng cd, không thay dạng gốc; chỉ dạng có `\"` trong nháy kép, và chỉ ở lượt ARG_BSQ (dạng che
  # đã đọc nháy như bash). Mỗi dạng che là một lượt grep trên cả lệnh: `echo "\""` trước long-uquote hay long-xassign từng
  # đẩy bash 3.2 quá 10 giây (main ~7, reviewer PR #76), nên dạng dài hơn DQM_MAX mà có `\"` trong nháy kép thì hỏi.
  DQM_MAX=65536
  DQM_CD=32
  nf="${#forms[@]}"
  cforms=("${forms[@]}")
  # Đã chắc hỏi (thư mục của phiên ở main, quá PUSH_CMD_MAX) thì vòng cd không chạy: khỏi dựng dạng che (lệnh ~440 KB có
  # `\"` từng quá 10 giây với bash 3.2, reviewer PR #76 lần 4). Chỉ tính dạng che khi awk thật sự che `\"` trong nháy kép
  # (có \002): lex_awk còn đổi `$` trong nháy đơn, bỏ comment, mà các đổi đó không cần đọc lại.
  stx="$(printf '\002')"
  budget
  [ -n "$reason$unknown" ] || case "$cmd" in
    *'\"'*)
      for f in "${forms[@]}"; do
        budget
        case "$f" in *'\"'*) ;; *) continue ;; esac
        # Dạng dài: xem có `\"` trong nháy kép không trên bản đã bỏ chữ thường, có mới che cả dạng.
        slim "$f"
        if [ "${#SL}" -lt "${#f}" ]; then
          mf="$(printf '%s\n' "$SL" | LC_ALL=C awk "BEGIN { dm = 1 }$lex_awk")"
          case "$mf" in *"$stx"*) ;; *) continue ;; esac
          budget
        fi
        mf="$(printf '%s\n' "$f" | LC_ALL=C awk "BEGIN { dm = 1 }$lex_awk")"
        case "$mf" in *"$stx"*) ;; *) continue ;; esac
        # Cận byte như nb_add: dạng có ký tự ngoài ASCII giữ locale UTF-8 cho grep (chậm hơn), `ệ`×56000 (56000 ký tự,
        # 168 KB) từng quá 10 giây với bash 3.2 khi trần đếm ký tự (reviewer PR #76 lần 3).
        fl="${#f}"
        case "$f" in *[![:ascii:]]*) fl=$((4 * fl)) ;; esac
        if [ "$fl" -gt "$DQM_MAX" ]; then
          reason="push trong lệnh dài hơn $DQM_MAX byte có \\\" trong nháy kép: không đọc được nháy như bash"
          break
        fi
        # Dạng che trùng nhau (joined và both khi tool là Bash) chỉ đọc một lần.
        dup=""
        for g in "${cforms[@]}"; do [ "$g" = "$mf" ] && { dup=1; break; }; done
        [ -n "$dup" ] || cforms+=("$mf")
      done
      ;;
  esac
  # Locale cho grep của vòng cd theo từng dạng, tính một lần cho mọi lượt. Locale gốc chỉ khi dạng có khoảng trắng Unicode
  # (USP: PowerShell `Set-Location<U+3000>M`) hay ſ, ı (grep -i gập thành s, i: `ſl M`, `Set-Locatıon M`): chỉ ở đó UTF-8
  # khớp khác C. Còn lại locale C (byte ≥ 0x80 vẫn là ký tự không phải khoảng trắng): tiền tố gán biến của CDA bậc hai ở
  # UTF-8, `echo é; ` rồi `x= `×60000 và cd từng mất 14 giây với bash 5 (4.3, reviewer PR #86). Chỉ cần locale gốc khi dạng
  # còn có từ khoá cd (CDS, cả bản viết bằng ſ, ı) theo sau là khoảng trắng hay USP, lọc ở locale C: không có thì grep ở UTF-8
  # cũng không khớp gì, nên thông điệp commit dài có ı hay U+3000 không bị hỏi thừa. Dạng cần locale gốc mà dài hơn CDU_MAX
  # thì hỏi: chi phí bậc hai theo độ dài và theo mật độ ký tự ngoài ASCII, `echo "\"ı" \` ⏎ (`x=` + ı×20 + ` `)×173 rồi cd
  # (4 K ký tự) mất 11,5 giây với bash 3.2, `x='' `×3200 nối dòng (16 K) 12 giây với bash 5. Không ghi đè lý do đã có;
  # locale gốc là C thì grep đã nhanh, khỏi hỏi.
  # Biến quen thuộc bị gán lại trong chính lệnh: k_var (tính lười, chỉ khi lệnh dùng biến đó làm thư mục).
  kh=""
  kp=""
  kc=""
  ku=""
  # `cd` không đối số tới $HOME: vòng cd không thấy nó (CDRE cần đối số). Có thì đọc thêm nhánh ở $HOME, HOME bị gán lại
  # thì hỏi (reviewer PR #172). Đếm cả chữ trong chuỗi (`-m "cd #1"`): đọc thêm một thư mục,
  # và $PWD sau đó thành chưa biết (kpc) nên có thể hỏi.
  cdbare=""
  # Kể cả khi chỉ có option hay redirect (`cd --`, `cd -P`, `cd 2>/dev/null`), trừ `cd -` (tới OLDPWD). Xét trên lệnh gốc
  # (raw): các dạng trong cmd bỏ phần mở rộng (`pu${X}sh`), nên `cd "${PWD}"` ở đó thành `cd` trần (hỏi thừa). Nháy đứng
  # trước cũng tính: thân `bash -c 'cd && git push'`. Mỗi grep là một fork (~0,1 giây trên Git Bash, ca T-f của CI Windows
  # PR #172 từng quá ngân sách vì thêm fork): lọc trước bằng case, chỉ grep khi sau tên lệnh là hết chuỗi, dấu tách, khoảng
  # trắng rồi `-`, số, `<>` hay dấu tách. Lệnh rất dài thì grep luôn (case trên chuỗi dài chậm ở bash 3.2 UTF-8).
  # Thêm dạng đã nối dòng (joined của join_lines): `cd \` xuống dòng `&& git push` là cd trần (reviewer PR #172).
  cdsrc="$raw"
  [ -n "${joined:-}" ] && cdsrc="$raw$nl$joined"
  cdq=""
  if [ "${#cdsrc}" -gt 4096 ]; then
    cdq=1
  else
    shopt -s nocasematch
    # Xuống dòng ngay sau tên lệnh cũng là hết lệnh (grep đọc theo dòng nên vẫn khớp): `cd⏎git push`.
    case "$cdsrc" in
      *cd"$nl"* | *chdir"$nl"* | *sl"$nl"* | *set-location"$nl"* | \
        *cd | *chdir | *sl | *set-location | *cd[\;\&\|\)\}\<\>]* | *chdir[\;\&\|\)\}\<\>]* | *sl[\;\&\|\)\}\<\>]* | \
        *set-location[\;\&\|\)\}\<\>]* | *cd[[:space:]] | *chdir[[:space:]] | *sl[[:space:]] | *set-location[[:space:]] | \
        *cd[[:space:]][-0-9\<\>\;\&\|\)\}\#[:space:]]* | *chdir[[:space:]][-0-9\<\>\;\&\|\)\}\#[:space:]]* | \
        *sl[[:space:]][-0-9\<\>\;\&\|\)\}\#[:space:]]* | *set-location[[:space:]][-0-9\<\>\;\&\|\)\}\#[:space:]]*) cdq=1 ;;
    esac
    shopt -u nocasematch
  fi
  # Đích của redirect có thể cách toán tử (`cd 2> /dev/null`); comment sau khoảng trắng là hết lệnh (`cd # x`), còn
  # `cd#x` là một từ. Đích giữ cả `<>`: `cd </dev/null>/dev/null` là hai redirect dính liền, vẫn là cd trần (reviewer).
  # Redirect dính liền tên lệnh cũng tách được (`cd>/dev/null`), còn `cd2>x` là lệnh khác (số cần khoảng trắng trước).
  if [ -n "$cdq" ]; then
    LC_ALL=C text_grep "$cdsrc" -Eiq -- \
      "(^|[;&|({[:space:]'\"])(cd|chdir|set-location|sl)([[:space:]]+(-[-A-Za-z@]+|[0-9]*[<>]+&?[[:space:]]*[^[:space:];&|]*)|[<>]+&?[[:space:]]*[^[:space:];&|]*)*([[:space:]]*(\$|[;&|)}])|[[:space:]]+#)" &&
      cdbare=1
  fi
  kpc=""
  CDU="$USP|$(printf '\305\277|\304\261')"
  CDK_I="(i|$(printf '\304\261'))"
  CDK_S="(s|$(printf '\305\277'))"
  CDK="(cd|chd${CDK_I}r|pu${CDK_S}hd|${CDK_S}l|${CDK_S}et-locat${CDK_I}on|pu${CDK_S}h-locat${CDK_I}on)([[:space:]]|$USP)"
  CDU_MAX=1024
  flc=()
  for f in "${cforms[@]}"; do
    budget
    GL=C
    if LC_ALL=C text_grep "$f" -Eq -- "$CDU" && LC_ALL=C text_grep "$f" -Eiq -- "$CDK"; then
      case "$LC0" in
        C | POSIX) ;;
        *)
          if [ "${#f}" -le "$CDU_MAX" ]; then
            GL="$LC0"
          elif [ -z "$reason" ]; then
            reason="push sau cd trong lệnh dài hơn $CDU_MAX ký tự có ſ, ı hay khoảng trắng Unicode: không kịp đọc thư mục"
          fi
          ;;
      esac
    fi
    flc+=("$GL")
  done
  # Lượt R (redirect đứng trước thư mục, reviewer PR #173): `cd >/dev/null M`, `cd 2> err M`. Các lượt trên đọc như cũ,
  # lấy token redirect làm thư mục (không có thật, bỏ) nên M không được đọc. Lượt R là lượt RIÊNG, chỉ thêm thư mục, không
  # thay cách đọc cũ (xem ARG_BSQ): đọc redirect như option thì đối số đọc theo nháy sau nó nuốt được cd thật mà cách đọc
  # cũ vẫn thấy (`echo "cd >x "; cd M; …; echo "ok"`, `X="cd >x " cd M`, đích có `$(…)` bị cắt đôi: sáu lần reviewer).
  # Chỉ chạy khi một lượt trên lấy phải token redirect làm thư mục (rdir): lệnh thường không tốn thêm fork.
  rdir=""
  # Trần PART_MAX, DIR_MAX đã xét sớm chưa (xem cuối vòng các lượt).
  ekd=""
  # Lượt W chỉ chạy khi một lượt trên gặp cd dạng N (hadn).
  hadn=""
  # Redirect đứng trước tên lệnh cd (`>/dev/null cd M`): các lượt trên không khớp cd này nên không bật rdir. Lệnh không quá
  # 4096 ký tự có `<>` và có tên lệnh cd giữa khoảng trắng thì lượt P chạy (case, không fork; rộng hơn cần chỉ tốn thêm
  # lượt). Hai case lồng nhau, mỗi mẫu chỉ một `*` đầu: mẫu `*[<>]*[[:space:]]cd…` thử lớp ký tự ở mọi cặp vị trí, bậc hai
  # với lệnh dày `<>` (HTML trong here-doc) trên bash 3.2 (reviewer). 4096 đo trên cmd đã nở (nối dòng, dạng bỏ nháy…):
  # lệnh gốc có nháy chỉ tới khoảng 1/3 số đó. Lệnh dài hơn 4096 ký tự: chưa đọc (case trên chuỗi
  # dài chậm ở bash 3.2 UTF-8; trong lượt P đoạn khớp m vì vậy không quá 4096, last_arg không bậc hai).
  rpre=""
  if [ -z "$reason" ] && [ "${#cmd}" -le 4096 ]; then
    case "$cmd" in
      *[\<\>]*)
        shopt -s nocasematch
        case "$cmd" in
          *[[:space:]]cd[[:space:]]* | *[[:space:]]chdir[[:space:]]* | *[[:space:]]pushd[[:space:]]* | *[[:space:]]sl[[:space:]]* | \
            *[[:space:]]set-location[[:space:]]* | *[[:space:]]push-location[[:space:]]*) rpre=1 ;;
        esac
        shopt -u nocasematch
        ;;
    esac
  fi
  # Redirect dính liền tên lệnh hay option (`cd>x M`, `cd -P>x M`, `Set-Location>x M`) hay `&>` (`cd &>x M`): các lượt
  # trên không khớp. Lệnh không quá 4096 ký tự có `<>` và có dạng như vậy thì lượt A, A2 chạy (case, không fork, mỗi mẫu một
  # `*` đầu như rpre; rộng hơn cần chỉ tốn thêm lượt). Option nhiều chữ: chỉ những tên trong nhóm option của CDRE
  # (`-PassThru>x`, `-->x`); mẫu `-[[:alpha:]]*[<>&]` có hai `*`, bậc hai trên bash 3.2.
  # Lượt A, A2 grep trên các dạng (forms, đủ mọi dòng), không trên cmd đã bỏ dòng trùng: 8 dòng giống nhau mỗi dòng ~4 KB
  # qua được trần trên cmd mà mẫu bậc hai chạy trên 32 KB (2,4 giây trên Linux, long-cdattdup; reviewer). Trần thêm trên
  # tổng độ dài các dạng.
  rlen=0
  for f in "${forms[@]}"; do rlen=$((rlen + ${#f})); done
  ratt=""
  if [ -z "$reason" ] && [ "${#cmd}" -le 4096 ] && [ "$rlen" -le 4096 ]; then
    case "$cmd" in
      *[\<\>]*)
        shopt -s nocasematch
        case "$cmd" in
          *cd[\<\>\&]* | *chdir[\<\>\&]* | *pushd[\<\>\&]* | *sl[\<\>\&]* | *location[\<\>\&]* | \
            *[[:space:]]\&[\<\>]* | *[[:space:]]-[[:alpha:]@][\<\>\&]* | *passthru[\<\>\&]* | *--[\<\>\&]*) ratt=1 ;;
        esac
        shopt -u nocasematch
        ;;
    esac
  fi
  # Lượt Q, cũng chỉ khi có rdir: như R mà đích được có đoạn trong nháy (`>"a b"`, `2>'x'`) và fd có tên (`{fd}>`). Lượt
  # RIÊNG, không thay R: với cd có redirect R là cách đọc duy nhất thấy thư mục, nháy đích nối nhầm sang chuỗi sau
  # (`echo "cd >"; cd 2>/dev/null M; …; echo "a b"`) thì nuốt cd thật mà R vẫn đọc (reviewer).
  # Lượt P (chỉ khi có rpre): như R mà tiền tố CDA_R nhận redirect trước tên lệnh. Lượt RIÊNG, R và Q giữ CDA: tiền tố
  # mới cho lần khớp giả sớm hơn (`echo ">x cd "; cd 2>/dev/null M; …; echo "y"`), đối số trong nháy của nó nuốt cd có
  # redirect thật mà R vẫn đọc (reviewer). P chỉ thêm thư mục (dạng N), không chạy vòng -C.
  # Lượt D (cũng chỉ khi có rpre): như P với tiền tố CDA_D, mọi cd khớp đổi chỗ đứng (bỏ dạng N) và chạy vòng -C: cd sau
  # (`>/dev/null cd D && cd sub`) và -C tương đối (`>/dev/null cd D && git -C sub push`) đọc từ D. Lượt RIÊNG, P giữ
  # dạng N: cd không đổi thư mục của shell (`(>/dev/null cd w && make); >/dev/null cd M`, chữ trong chuỗi) đổi chỗ
  # đứng của D nên cd thật sau nối sai chỗ, P vẫn đọc đúng (reviewer). Lần khớp giả trong D (cả chữ có tiền tố N trong
  # chuỗi, `echo "time cd .." >x; cd sub`) chỉ làm hỏi thêm.
  # Lượt W (chỉ khi có hadn): như lượt ARG_BS (ARG_PS với PowerShell), mà cd dạng N (`X=1 cd D`, `time cd D`, `eval cd D`:
  # bash đổi thư mục thật) cũng đổi chỗ đứng, và chạy vòng -C: `X=1 cd D && cd sub`, `X=1 cd D && git -C sub push` đọc
  # từ D. Lượt RIÊNG, các lượt trên giữ dạng N: chữ trong chuỗi (`echo "x=1 cd w"; cd M`) đổi chỗ đứng của W nên cd thật
  # sau nối sai chỗ, các lượt trên vẫn đọc đúng (reviewer 4.10). Lần khớp giả trong W chỉ làm hỏi thêm. Chưa đọc dạng
  # từ ghép (ARG_BSQ…) của cd dạng N.
  # Lượt A (chỉ khi có ratt): tiền tố CDA như lượt thường, nhóm option nhận thêm redirect dính liền tên lệnh hay option,
  # `&>` (`cd>x M`, `cd -P>x M`, `cd &>x M`); mọi cd khớp đổi chỗ đứng, chạy vòng -C. Lượt RIÊNG, R, P, D giữ mẫu cũ:
  # lần khớp giả mới có thể nuốt cd thật mà các lượt đó đọc. Lệnh không quá 4096 ký tự: mẫu này bậc hai với `cd>&` lặp
  # lại (long-cdredir*), trần giữ nó trong ngân sách.
  # Lượt A2 (chỉ khi có ratt, hay có rpre và lệnh có `$`): như A với tiền tố CDA_A (redirect trước tên lệnh, đích có `$`,
  # `${tên}`) và đích redirect sau tên lệnh có `$`, `${tên}` (`2>${LOG} cd M`, `cd>$LOG M`). Lượt RIÊNG, A giữ tiền tố
  # CDA và đích không có `$`: lần khớp giả sớm hơn (`echo "cd>$LOG "; cd>/dev/null M`, `echo ">${x} cd "; cd>x M`) có
  # đối số trong nháy nuốt cd thật mà A đọc (reviewer).
  # rv_close: ghi phần dạng rv_fx (lượt nguồn) đã cộng vào các bộ đếm, khi dạng đó đọc xong (vòng sang dạng sau hay hết vòng;
  # các lối `continue` giữa chừng đều qua đây, lối `break` thì đã có lý do hỏi).
  rv_close() {
    [ -n "$rv_fx" ] || return 0
    rv_nb[rv_fx]=$((nb - rv_s[0]))
    rv_uq[rv_fx]=$((uqw - rv_s[1]))
    rv_gx[rv_fx]=$((ngx - rv_s[2]))
    rv_gc[rv_fx]=$((ngc - rv_s[3]))
    rv_dl[rv_fx]=$((${#dl[@]} - rv_s[4]))
    rv_ok[rv_fx]=1
    rv_fx=""
  }
  dlv=0
  rv_ok=()
  rv_fx=""
  for a in "$ARG_BS" "$ARG_PS" "$ARG_BSQ" "$ARG_PSQ" "$ARG_BSQE" R Q P D W A A2; do
    # Đã hỏi chắc (thư mục của phiên ở nhánh chính, hay thư mục chưa biết): khỏi duyệt cd.
    [ -n "$reason$unknown" ] && break
    rp=""
    if [ "$a" = R ] || [ "$a" = Q ] || [ "$a" = P ] || [ "$a" = D ] || [ "$a" = W ] || [ "$a" = A ] || [ "$a" = A2 ]; then
      if [ "$a" = P ] || [ "$a" = D ]; then
        [ -n "$rpre" ] || continue
      elif [ "$a" = A ]; then
        [ -n "$ratt" ] || continue
      elif [ "$a" = A2 ]; then
        [ -n "$rpre$ratt" ] && [ "$rlen" -le 4096 ] || continue
        # Không có `$`: A2 chỉ còn đọc thêm redirect trước tên lệnh cộng redirect dính liền (`2>x cd>y M`: rpre không bật vì
        # sau cd không có khoảng trắng), cần ratt.
        case "$cmd" in *\$*) ;; *) [ -n "$ratt" ] || continue ;; esac
      elif [ "$a" = W ]; then
        [ -n "$hadn" ] || continue
      else
        [ -n "$rdir" ] || continue
      fi
      rp="$a"
      a="$ARG_BS"
      [ "$tool" = PowerShell ] && a="$ARG_PS"
    fi
    um="bash"
    q=""
    [ "$a" = "$ARG_PS" ] && um="ps"
    [ "$a" = "$ARG_BSQ" ] && q=1
    [ "$a" = "$ARG_PSQ" ] && um="ps" && q=1
    [ "$a" = "$ARG_BSQE" ] && q=e
    CDRE="${CDS}((${S}+(--|-p|-l|-e|-@|-passthru))*)(${S}+-(literal)?path(:|${S}+)|${S}+)${a}"
    # Lượt R: redirect trong nhóm option. Toán tử `2>&`, `>|`, PowerShell `*>`; đích cách toán tử bằng khoảng trắng cũng
    # là đích. Đích chỉ gồm ký tự thường (chữ, số, `-_./~+@%:,=<>`): đích có nháy, `$`, backtick, `\` thì nhánh này không
    # khớp. Chỉ redirect cách tên lệnh hay option và mở đầu bằng số, `*` hay `<>`: token như vậy cũng là một đối số hợp lệ,
    # nên lần thử nào cũng có điểm khớp và grep đi tuyến tính; redirect dính liền tên lệnh (`cd>x M`) hay `&>` thì không
    # (`cd>&`×7900: bậc hai, long-cdredir*): lượt A, A2 đọc, chỉ với lệnh không quá 4096 ký tự.
    if [ "$rp" = R ] || [ "$rp" = P ] || [ "$rp" = D ]; then
      CDRT="${S}*[-A-Za-z0-9_./~+@%:,=<>]+"
      CDRE="${CDS}((${S}+(--|-p|-l|-e|-@|-passthru|[0-9*]*[<>]+[&|]?${CDRT}))*)(${S}+-(literal)?path(:|${S}+)|${S}+)${a}"
    elif [ "$rp" = A ] || [ "$rp" = A2 ]; then
      # Redirect cách hay dính liền (`${S}*`) tên lệnh hay option, toán tử có thể mở đầu bằng `&` (`&>`, `&>>`). Lượt A2:
      # đích được có `$` và `${tên}` (`cd>$LOG M`, `cd>${LOG} M`; reviewer), `$(` dừng ở `(`, không cắt đôi đích.
      CDRT="${S}*[-A-Za-z0-9_./~+@%:,=<>]+"
      [ "$rp" = A2 ] && CDRT="${S}*([-A-Za-z0-9_./~+@%:,=<>\$]|\\\$\{[A-Za-z_][A-Za-z0-9_]*\})+"
      CDRE="${CDS}((${S}*(&|[0-9*]*)[<>]+[&|]?${CDRT}|${S}+(--|-p|-l|-e|-@|-passthru))*)(${S}+-(literal)?path(:|${S}+)|${S}+)${a}"
    elif [ "$rp" = Q ]; then
      # Luồng trong nháy dừng ở nháy cùng loại kế tiếp (các khoảng rời nhau), token `{` cũng là đối số hợp lệ: tuyến tính.
      CDRT="${S}*(\"[^\"]*\"|'[^']*'|[-A-Za-z0-9_./~+@%:,=<>])+"
      CDRE="${CDS}((${S}+(--|-p|-l|-e|-@|-passthru|(\{[A-Za-z_][A-Za-z0-9_]*\}|[0-9*]*)[<>]+[&|]?${CDRT}))*)(${S}+-(literal)?path(:|${S}+)|${S}+)${a}"
    fi
    CDAX="$CDA"
    [ "$rp" = P ] && CDAX="$CDA_R"
    [ "$rp" = D ] && CDAX="$CDA_D"
    [ "$rp" = A2 ] && CDAX="$CDA_A"
    # Thư mục git chạy trong đó mà không cần cd.
    GDRE="(^|[[:space:];&|(])(-C${S}+|--chdir(=|${S}+)|--git-dir(=|${S}+)|--work-tree(=|${S}+)|GIT_DIR=|GIT_WORK_TREE=)${a}"
    # Chuỗi hai -C trở lên liền nhau (chỉ khoảng trắng ở giữa): các -C của cùng một lệnh git, xem vòng chuỗi bên dưới.
    GCRE="(^|[[:space:];&|(])-C${S}+${a}(${S}+-C${S}+${a})+"
    # Lượt ARG_PS (ARG_PSQ) trên dạng không có `\`: ARG_PS khớp đúng như ARG_BS (ARG_PSQ như ARG_BSQ), bỏ nháy kiểu PowerShell
    # ra đúng như kiểu bash, nên lượt đó gom lại đúng các đường lượt trước đã gom và cộng đúng chừng ấy vào các bộ đếm. Lượt
    # trùng từng là nửa thời gian của 299 `cd ..` (~0,3 giây trên Linux, runner Windows chậm ~10 lần). Lượt nguồn (ARG_BS,
    # ARG_BSQ) ghi phần mỗi dạng cộng vào nb, uqw, ngx, ngc và số đường thêm vào dl (rv_*); lượt trùng cộng lại y như vậy
    # (dlv: số đường lẽ ra đã thêm, cho mốc xét trần sớm bên dưới) mà không đọc lại. Cộng xong mà quá đúng một trong
    # BYTE_MAX, GCX_MAX, GC_MAX (uqw dưới trần) thì đó là trần lượt thật chạm (mọi bộ đếm chỉ tăng, các lần kiểm khác ra như
    # lượt nguồn): hỏi với lý do của nó. Quá UQW_MAX (lý do tuỳ chỗ dừng) hay nhiều trần thì đọc thật như trước.
    rv_src=""
    rv_rep=""
    if [ -z "$rp" ] && [ "$um" = bash ] && [ "$q" != e ]; then
      rv_src=1
      rv_ok=()
    fi
    [ -z "$rp" ] && [ "$um" = ps ] && rv_rep=1
    rv_fx=""
    for fx in "${!cforms[@]}"; do
      budget
      rv_close
      f="${cforms[$fx]}"
      [ "$fx" -ge "$nf" ] && [ "$a" != "$ARG_BSQ" ] && continue
      # Không có nháy hay \ thì lượt từ ghép khớp đúng như lượt cũ: khỏi chạy lại (chuỗi gd dài bậc hai theo số cd).
      if [ -n "$q" ]; then
        case "$f" in *[\"\'\\]*) ;; *) continue ;; esac
      fi
      if [ "$q" = e ]; then
        case "$f" in *'\"'*) ;; *) continue ;; esac
      fi
      if [ -n "$rv_rep" ] && [ -n "${rv_ok[$fx]:-}" ]; then
        case "$f" in
          *\\*) ;;
          *)
            rv_n=$((nb + rv_nb[fx]))
            rv_u=$((uqw + rv_uq[fx]))
            rv_x=$((ngx + rv_gx[fx]))
            rv_c=$((ngc + rv_gc[fx]))
            if [ "$rv_u" -le "$UQW_MAX" ]; then
              rv_o=""
              [ "$rv_n" -gt "$BYTE_MAX" ] && rv_o="${rv_o}b"
              [ "$rv_x" -gt "$GCX_MAX" ] && rv_o="${rv_o}x"
              [ "$rv_c" -gt "$GC_MAX" ] && rv_o="${rv_o}c"
              case "$rv_o" in
                '')
                  nb="$rv_n"
                  uqw="$rv_u"
                  ngx="$rv_x"
                  ngc="$rv_c"
                  dlv=$((dlv + rv_dl[fx]))
                  continue
                  ;;
                b) reason="push sau cd qua đường nối dồn quá dài: hơn $BYTE_MAX byte"; break ;;
                x) reason="push sau quá nhiều git -C: không đọc hết các thư mục"; break ;;
                c) reason="push sau quá nhiều git -C và cd: không đọc hết các thư mục"; break ;;
              esac
            fi
            ;;
        esac
      fi
      if [ -n "$rv_src" ]; then
        rv_fx="$fx"
        rv_s=("$nb" "$uqw" "$ngx" "$ngc" "${#dl[@]}")
      fi
      cur="$base"
      cl=("$base")
      cur_props
      # Tính chất của từng thư mục trong cl (như c_na, c_se), cho vòng -C nối từ tương đối vào mà khỏi quét lại.
      cl_na=("$c_na")
      cl_se=("$c_se")
      # $PWD là thư mục của phiên tới cd có thật đầu tiên. Sau đó không biết (kpc, subst_dir trả 1): chỗ đứng của guard (cur)
      # còn đổi theo cd không đổi thư mục của shell (trong `( … )`, trong chuỗi, popd, `cd -`; reviewer PR #172).
      # cd trần (cdbare, vòng cd không thấy nó) cũng đổi $PWD (reviewer PR #172).
      kpc="$cdbare"
      ncd=0
      # Locale theo flc (ở trên): tiền tố gán biến của CDA (`x= `×66000) bậc hai ở locale UTF-8. Dạng có khoảng trắng Unicode
      # hay ſ, ı giữ locale gốc: dạng đổi sang ASCII (un) đổi cả chữ trong tên thư mục (en dash, nháy cong), nên dạng gốc vẫn
      # phải khớp `Set-Location<U+3000>'proj–x'` hay `ſl 'proj–x'` (reviewer PR #74).
      for m in $(cd_scan "$f" "${flc[$fx]}" "${CDAX}${CDRE}"); do
        [ "$m" = '?' ] && ask_exit "${reason:-không kiểm kịp trong $TMAX giây (máy chậm hay lệnh dài)}"
        # Mỗi cd tốn một lượt thông dịch bash (không fork), Git Bash chậm gấp đôi Linux: 1500 cd từng mất ~7 giây trên runner
        # Windows, 6000 quá timeout trên Linux (4.3). Quá CD_MAX cd thì thôi đọc và hỏi: lệnh thật ít khi cd nhiều như vậy.
        budget
        ncd=$((ncd + 1))
        if [ "$ncd" -gt "$CD_MAX" ]; then
          reason="push sau hơn $CD_MAX lần cd: không đọc hết các thư mục"
          break 2
        fi
        # Lượt che (dạng che `\"` ở ARG_BSQ) là lượt thêm so với main, tốn theo số cd chứ không theo byte: 230 cd nhiều đoạn
        # nháy sau `echo "\""` (43 KB) từng quá 10 giây với bash 3.2 (main ~7,8, reviewer PR #76 lần 5). Trần riêng, quá thì hỏi.
        if [ "$fx" -ge "$nf" ] && [ "$ncd" -gt "$DQM_CD" ]; then
          reason="push sau hơn $DQM_CD lần cd trong lệnh có \\\" trong nháy kép: không đọc hết các thư mục"
          break 2
        fi
        nw=""
        # Lượt D: bỏ dạng N (xem trên vòng các lượt).
        # Lượt W, A, A2: bỏ dạng N như D (xem trên vòng các lượt); lượt thường gặp dạng N thì bật W.
        case "$m" in N*)
          [ -z "$rp" ] && hadn=1
          [ "$rp" != D ] && [ "$rp" != W ] && [ "$rp" != A ] && [ "$rp" != A2 ] && nw=1
          ;;
        esac
        m="${m#?}"
        [ -n "$m" ] || continue
        # Lượt R: đoạn khớp có thể chứa một từ dài không phải đối số cuối, last_arg (regex `($re)$` của bash, không ngắt
        # được) bậc hai theo từ đó: `cd >/tmp/<150 KB> x` từng mất 60 giây (long-cdredire). Đoạn dài có `<>` thì hỏi.
        # Lượt W dùng đúng CDA, CDRE của lượt ARG_BS: đoạn khớp như lượt đó, không cần trần này.
        if [ -n "$rp" ] && [ "$rp" != W ] && [ "${#m}" -gt 4096 ] && LC_ALL=C text_grep "$m" -q -- '[<>]'; then
          reason="cd có redirect trong đoạn lệnh quá dài: không đọc kịp thư mục"
          break 2
        fi
        arg_read "$m" "$a"
        # Token redirect bị lấy làm thư mục: lượt R đọc lại cd này.
        if [ -z "$rp" ]; then
          # Số fd tuỳ ý (`100>x`): mẫu rộng chỉ làm lượt R chạy thừa đôi khi, không hỏi thừa.
          case "$LA" in [\<\>]* | [0-9\*][\<\>]* | [0-9]*[\<\>]* | \{*\}[\<\>]*) rdir=1 ;; esac
        fi
        # Lượt từ ghép: từ quá PATH_MAX (4096) thì không đọc (trước mọi phép cắt chuỗi, bậc hai theo độ dài) mà hỏi: cd -L
        # rút `..` theo chữ trước khi chdir nên bash vẫn tới được (`cd "a b"/../`×700 rồi `main\ repo`, 4.3 (2)).
        [ -n "$q" ] && [ "${#LA}" -gt 4096 ] && { longw=1; continue; }
        # Đã unknown thì chắc hỏi: thôi đọc. continue thì từ hơn 64 đoạn (unquote_word trả 1 ở đoạn 65, lần đọc đắt nhất)
        # bỏ qua ngân sách bên dưới: 740 `git -C ("a"'b')×33` rồi push từng mất 10,9 giây với bash 3.2 (reviewer PR #83).
        arg_expand "$LA" "$um" || { unknown=1; break 2; }
        if [ "$uqw" -gt "$UQW_MAX" ]; then
          uqw_reason
          break 2
        fi
        # Từ cd này trở đi $PWD là chưa biết, kể cả cd tới thư mục chưa có (lệnh có thể mkdir trước khi cd).
        kpc=1
        # Lượt ARG_BS/ARG_PS nối cd sau theo cách đọc cũ (gom đúng các thư mục như trước) và xét thêm cách mới; lượt từ
        # ghép thì ngược lại.
        t="$EO"
        x="$EN"
        tn=""
        xn=n
        [ -n "$q" ] && [ -n "$EN" ] && t="$EN" && x="$EO" && tn=n && xn=""
        if [ -n "$x" ] && [ "$x" != "$t" ]; then
          resolve_dir "$cur" "$x" "$xn"
          nb_add || break 2
          gone "$RD" || dl+=("$RD")
        fi
        # Từ tương đối (nhánh `*)` của resolve_dir): RD là cur (bỏ một `/` cuối) + `/` + từ, nên RD có ký tự ngoài ASCII, có
        # `..` hay `\` (gone trả 1) khi cur hay từ có, cur có `/` cuối khi từ có hay từ rỗng (`/` ở giữa không ghép được `..` hay ký tự
        # nhiều byte với hai bên). Các tính chất của cur giữ trong c_na, c_dd, c_se: chuỗi `cd ..` nối dồn khỏi quét lại
        # đường dài mỗi cd (trim_slash, nb_add, gone hai lần), mỗi lần ~50 µs trên ~1000 ký tự UTF-8 (long-dotchain4).
        rq="$t"
        if [ "$tn" != n ]; then
          strip_q "$rq"
          rq="$SQ"
        fi
        rf=1
        case "$rq" in . | ./ | \~ | \~/* | /* | [A-Za-z]:*) rf="" ;; esac
        if [ -n "$rf" ]; then
          if [ -n "$c_se" ]; then RD="${cur%?}/$rq"; else RD="$cur/$rq"; fi
          r_na="$c_na"
          r_dd="$c_dd"
          case "$rq" in *[![:ascii:]]*) r_na=1 ;; esac
          case "$rq" in *..* | *\\*) r_dd=1 ;; esac
          nb_add "${r_na:-0}" || break 2
        else
          resolve_dir "$cur" "$t" "$tn"
          nb_add || break 2
        fi
        # cd chỉ khớp nhờ tiền tố mới (time, x=1, ...) có thể là chữ trong chuỗi (echo "x=1 cd W"): chỉ thêm thư mục,
        # không đổi chỗ đứng cho các cd sau, nên cd thật phía sau vẫn được đọc như trước (reviewer 4.10).
        if [ -n "$nw" ]; then
          gone "$RD" || dl+=("$RD")
          continue
        fi
        # cd tới thư mục không có thì lỗi và shell ở lại chỗ cũ, như bash: không nối các cd sau vào nó (đường dài dần,
        # bậc hai theo số cd, 4.3), và `cd nope; cd sub` được đọc đúng là <chỗ cũ>/sub. Thư mục lệnh tạo trước khi cd
        # (mkdir a && cd a && cd ../m) thì lúc hook chạy cd -L/-P qua nó cũng lỗi, nên nối vào cũng không hỏi thêm được.
        if [ -z "$rf" ] || [ -z "$r_dd" ]; then
          gone "$RD" && continue
        fi
        cur="$RD"
        cl+=("$cur")
        if [ -n "$rf" ]; then
          c_na="$r_na"
          c_dd="$r_dd"
          c_se=""
          case "$rq" in */ | '') c_se=1 ;; esac
        else
          cur_props
        fi
        cl_na+=("$c_na")
        cl_se+=("$c_se")
      done
      dl+=("${cl[@]}")
      # Lượt P chỉ thêm thư mục dạng N (cl không đổi): vòng -C không có gì mới.
      [ "$rp" = P ] && continue
      # Lượt R, Q, D, W, A, A2 cũng chạy vòng -C với thư mục chúng đọc ra: -C tương đối sau cd có redirect
      # (`cd 2>/dev/null D && git -C repo push`). Chỉ thêm thư mục; lần ghép, lần đọc -C tính chung GC_MAX, GCX_MAX nên
      # chạm trần thì hỏi.
      # Dạng che không giúp vòng -C (GDRE nhận -C sau mọi khoảng trắng, `echo "x\" -C q"` vẫn nuốt), mà tiêu chung GC_MAX:
      # `git -C . status; `×1800 sau `echo "\""` từng hỏi thừa sau 9,4 giây (reviewer PR #76 lần 5). Bỏ qua.
      [ "$fx" -ge "$nf" ] && continue
      budget
      ngm=0
      for m in $(printf '%s' "$f" | grep -Eo -- "$GDRE"); do
        [ -n "$m" ] || continue
        ngm=$((ngm + 1))
        read_c "$m"
        case $? in 1) break 3 ;; 2) continue ;; esac
        # EO tương đối (nhánh `*)` của resolve_dir, sau strip_q): RD là c (bỏ một `/` cuối) + `/` + EO, có ký tự ngoài ASCII
        # khi c hay EO có (cl_na, cl_se giữ tính chất của c, như vòng cd), khỏi quét lại từng đường dài trong trim_slash và
        # nb_add: monorepo 16 thư mục cd × 15 `git -C` là 240 lần mỗi lượt.
        strip_q "$EO"
        go="$SQ"
        case "$go" in '' | . | ./ | \~ | \~/* | /* | [A-Za-z]:*) go="" ;; esac
        g_na=0
        case "$go" in *[![:ascii:]]*) g_na=1 ;; esac
        # EN (đọc thêm, cờ n của resolve_dir: không strip_q) cũng vậy.
        gn="$en"
        case "$en" in . | ./ | \~ | \~/* | /* | [A-Za-z]:*) gn="" ;; esac
        gn_na=0
        case "$en" in *[![:ascii:]]*) gn_na=1 ;; esac
        for ci in "${!cl[@]}"; do
          c="${cl[$ci]}"
          [ -n "$c" ] || continue
          gc_join "$EO" "" "$go" "$g_na" || break 4
          [ -z "$en" ] || gc_join "$en" n "$gn" "$gn_na" || break 4
        done
      done
      # Chuỗi -C liền nhau của một lệnh git: git đổi thư mục lần lượt, `git -C a -C b push` chạy ở a/b, còn vòng trên nối
      # mỗi -C riêng vào thư mục cd (<cwd>/b, `gone` bỏ, push lên main ở a/b lọt; reviewer PR #169). Chỉ nối trong chuỗi
      # (giữa các -C chỉ có khoảng trắng): -C của các lệnh git khác nhau (`git -C a add; git -C b add`) không nối vào nhau.
      # Mỗi bước giữ các thư mục có thật của bước trước (không quá số thư mục cd), lần ghép tính vào GC_MAX như trên.
      # Chỉ khi dạng này có từ hai -C trở lên: một lần fork grep cho mỗi (lượt, dạng) là ~0,1 giây trên Git Bash, đủ đẩy
      # lệnh vốn sát ngân sách qua mốc (`git commit -F - <<'EOF'` của test-install trên CI Windows PR #171).
      [ "$ngm" -ge 2 ] || continue
      for ch in $(printf '%s' "$f" | grep -Eo -- "$GCRE"); do
        [ -n "$ch" ] || continue
        budget
        gb=("${cl[@]}")
        for m in $(printf '%s' "$ch" | grep -Eo -- "$GDRE"); do
          [ -n "$m" ] || continue
          read_c "$m"
          case $? in 1) break 4 ;; 2) continue 2 ;; esac
          # `-C ""`: git đứng yên, chuỗi đi tiếp từ gb (reviewer PR #171).
          [ -n "$EO$EN" ] || continue
          gcn=()
          gcs="$nl"
          for c in "${gb[@]}"; do
            for xa in "" n; do
              x="$EO"
              [ -z "$xa" ] || x="$en"
              [ -n "$x" ] || continue
              gc_join "$x" "$xa" || break 6
              # Bỏ trùng: EO và EN (hay `-C .`) thường ra cùng thư mục, không thì gb nhân đôi mỗi bước.
              if ! gone "$RD"; then
                case "$gcs" in *"$nl$RD$nl"*) ;; *) gcn+=("$RD") && gcs="$gcs$RD$nl" ;; esac
              fi
            done
          done
          [ "${#gcn[@]}" -gt 0 ] || continue 2
          gb=("${gcn[@]}")
        done
      done
    done
    rv_close
    # Trần PART_MAX và DIR_MAX xét sớm (sau lượt đọc), như ở cuối mà không đợi đọc hết: các lượt sau chỉ thêm đường (dl
    # không bớt), nên đã quá trần thì thôi đọc. Đợi tới cuối thì 600 `git -C xN/..` đọc đủ 4 lượt (~2 giây trên Linux), và
    # long-dotparts chỉ chạm PART_MAX qua ngân sách UQW_MAX ở lượt thứ 4 (~0,7 giây): runner chậm chạm ngân sách thời gian
    # trước và hỏi với lý do khác (CI chập chờn, #181, main 7d9c0a0).
    # Chỉ xét MỘT lần mỗi lệnh (ekd), ở lượt đầu dl quá DIR_MAX đường hay nb + độ dài base quá PART_MAX (số thành phần không
    # quá số byte, nb cộng mọi đường đã gom: dưới mốc đó chắc dưới trần): lệnh thường không tốn thêm fork. Xét lại sau mỗi
    # lượt thì lệnh vượt mốc mà không chạm trần (299 `cd ..`: dl toàn đường trùng) tốn thêm awk mỗi lượt, đỏ chập chờn trên
    # CI Windows. Lần xét không chạm trần thì để bước ở cuối lo, như trước. Một lần awk: bỏ trùng, in các đường rồi số thành
    # phần (dòng mở đầu bằng \001), đường không `gone` đếm như ở cuối. Vòng không break khi nd quá DIR_MAX: dòng số thành
    # phần là dòng cuối, break sớm thì mất np.
    if [ -z "$reason" ] && [ -z "$ekd" ] && { [ "$((${#dl[@]} + dlv))" -gt "$DIR_MAX" ] || [ "$((nb + ${#base}))" -gt "$PART_MAX" ]; }; then
      ekd=1
      dir_caps "$DIR_MAX"
      [ -z "$reason" ] || break
    fi
  done
  if [ -n "$cdbare" ] && [ -z "$reason" ]; then
    if ! k_var HOME; then unknown=1; elif [ -n "${HOME:-}" ]; then dl+=("$HOME"); fi
  fi
  # Không đè lý do đã có: với merge, "thư mục chưa biết" bị bỏ ở cuối nên `$o = 1; git merge x` trên main từng được cho qua.
  [ -n "$unknown" ] && [ -z "$reason" ] && reason="push vào thư mục chưa biết trước (biến hoặc lệnh lồng)"
  [ -n "$longw" ] && [ -z "$reason" ] && reason="push sau cd qua từ có nháy hay dấu thoát dài hơn 4096 ký tự: không đọc được thư mục"
  # Đã có lý do thì các bước dưới không đọc gd: khỏi bỏ trùng (một awk trên mọi đường đã gom, ~0,07 giây với chuỗi cd nối
  # dồn chạm BYTE_MAX, long-dotchain4).
  gd=()
  [ -n "$reason" ] || dir_caps 0
  # Đọc nhánh theo thư mục THẬT, không theo cách viết: 299 `cd ..` là 299 đường khác chữ mà chỉ vài thư mục thật, mỗi đường
  # có `..` từng tốn hai subshell chạy git (tới SUB_MAX: ~10 giây trên Git Bash, ca long-manydotdot đỏ chập chờn). Một
  # subshell cd lần lượt tới mọi đường (builtin, không fork) theo cả hai cách: -P (vật lý, như git -C) và -L (logic, như cd
  # của shell; chỉ khác -P khi đường có .. đi lùi ra từ một symlink), in pwd -P, bỏ trùng; rồi mới chạy git, mỗi thư mục
  # thật một lần (git chạy ở đó thấy đúng repo như sau cd). Thư mục `gone` (cd tới đó lỗi) không tính, không cd.
  phys=""
  budget
  if [ -z "$reason" ] && [ "${#gd[@]}" -gt 0 ]; then
    # Mỗi đường tính từ chỗ đứng của hook: cd về đó sau mỗi lần; không về được thì in dòng không bắt đầu bằng / và thôi.
    # Đường chuẩn A (tuyệt đối, cd -P tới đó ra đúng A: không symlink, không `.`, `..`) rồi chỉ `/..` lặp lại (299 `cd ..`):
    # cha của A là cha vật lý, nên cd -P và cd -L (rút `..` theo chữ) cùng tới A bỏ k thành phần cuối (gốc thì ở gốc), và
    # tới được (cd tới A đã đi qua mọi tầng trên). Tính bằng chuỗi, khỏi cd: mỗi cd như vậy duyệt lại k thành phần, 300
    # đường là ~90000 lần tra (~0,13 giây trên Linux, Git Bash chậm hơn nhiều).
    # Không về được chỗ đứng của hook thì hỏi ngay, như khi lần về đầu tiên lỗi.
    phys="$(here="$PWD"
      CDPATH='' cd -- "$here" 2>/dev/null || { echo '?'; exit 0; }
      ca=""
      for d in "${gd[@]}"; do
        [ "$SECONDS" -lt "$TMAX" ] || { echo '?'; exit 0; }
        # Đường tương đối (cả `C:/…` trên Linux) tính từ chỗ đứng của hook: về đó trước.
        case "$d" in
          (/*) ;;
          (*) CDPATH='' cd -- "$here" 2>/dev/null || { echo '?'; exit 0; } ;;
        esac
        if [ -n "$ca" ]; then
          case "$d" in
            ("$ca"/..*)
              # cr (bắt đầu bằng `/..`) chỉ gồm `/` và `.`, không `//`, `...`, `/./`, `/.` cuối: các thành phần đều là `..`
              # (có thể thêm một `/` cuối). Mẫu case, không regex: ~60 µs mỗi đường dài với regex.
              cr="${d#"$ca"}"
              if case "$cr" in (*[!/.]* | *//* | *...* | */./* | */.) false ;; (*) true ;; esac; then
                ck=$((${#cr} / 3))
                cp="$ca"
                while [ "$ck" -gt 0 ] && [ -n "$cp" ]; do
                  cp="${cp%/*}"
                  ck=$((ck - 1))
                done
                printf '%s\n' "${cp:-/}"
                continue
              fi
              ;;
          esac
        fi
        for o in -P -L; do
          # Mẫu có `(` mở: bash 3.2 đọc `)` của mẫu case trong $(...) là dấu đóng $(...) (lỗi cú pháp, hook exit 1).
          case "$o:$d" in (-L:*..*) ;; (-L:*) continue ;; esac
          # Đường tương đối tính từ chỗ đứng của hook: về đó trước. Đường tuyệt đối thì khỏi về (mỗi đường một lần cd ít
          # hơn: 256 đường tiếng Việt ~200 ký tự của monorepo 15 cd + 15 `git -C`, mỗi lần cd ~0,1 ms trên Linux).
          case "$d" in
            (/*) ;;
            (*) CDPATH='' cd -- "$here" 2>/dev/null || { echo '?'; exit 0; } ;;
          esac
          # Đường thật có xuống dòng (qua symlink) bị vòng đọc theo dòng cắt đôi (reviewer PR #68): in ? để hỏi. cd -P .
          # đặt PWD thành đường vật lý, không fork như $(pwd -P); cd -P tự đặt PWD như vậy (getcwd), nên chỉ -L cần nó.
          if CDPATH='' cd "$o" -- "$d" 2>/dev/null && { [ "$o" = -P ] || CDPATH='' cd -P . 2>/dev/null; }; then
            case "$PWD" in (*"$nl"*) echo '?' ;; (*) printf '%s\n' "$PWD" ;; esac
            case "$o:$d" in (-P:/*) [ "$PWD" = "$d" ] && [ "$d" != / ] && ca="$d" ;; esac
          fi
        done
      done | awk '!s[$0]++')"
  fi
  budget
  nsub=0
  seen_git=""
  # rr: được đọc lại nhánh ở tầng có `.git` (bên dưới). Lệnh có chữ GIT_ (mọi hoa thường: biến env của Windows không phân
  # biệt) thì không: có thể tự đặt GIT_DIR theo cách GDRE không đọc (`printf -v GIT_DIR …; export GIT_DIR`), git ở thư mục
  # con thấy repo khác (reviewer PR #98). GIT_DIR đặt qua file được source hay tên ghép thì vẫn lọt ở mọi thư mục như trước
  # (lỗ cũ, 4.10).
  rr=1
  case "$raw" in *[Gg][Ii][Tt]_*) rr="" ;; esac
  for p in $phys; do
    budget
    [ -n "$reason" ] && break
    case "$p" in
      /*) ;;
      *) reason="push sau cd mà guard không đọc lại được thư mục"; break ;;
    esac
    nsub=$((nsub + 1))
    if [ "$nsub" -gt "$SUB_MAX" ]; then
      reason="push sau quá nhiều thư mục cần đọc nhánh: hơn $SUB_MAX lần"
      break
    fi
    if [ -n "$skip_base" ]; then
      skip_base=""
      continue
    fi
    # Thư mục nằm trong repo đã đọc nhánh thì khỏi gọi git lại (tìm bằng builtin, không fork). Git đi lên từ thư mục, ở mỗi
    # tầng dừng khi có `.git` hay khi chính tầng đó là git dir (có HEAD: repo bare lồng, `.git/worktrees/x`,
    # `.git/modules/x`, reviewer). Vòng dưới dừng ở tầng đầu tiên có `.git` hoặc HEAD (kể cả HEAD là symlink gãy); chỉ gom
    # khi dừng vì `.git` mà tầng đó không có HEAD: khi đó mọi tầng dưới không có gì git dừng lại được, nên git đọc ra
    # cùng một repo từ mọi thư mục cùng tầng dừng. Monorepo 40 cd từng gọi git 42 lần, 5–6 giây trên Git Bash, chạm ngân
    # sách thời gian. Không gom được thì vẫn gọi git. nsub vẫn đếm mọi thư mục. Gom giả định git dò repo chỉ theo nội dung
    # các tầng, không theo cwd: GIT_DIR hay GIT_COMMON_DIR trong env (tương đối thì git ghép với từng cwd: `GIT_DIR=meta`,
    # a/meta ở feature, b/meta ở main) phá giả định đó, nên khi có thì không gom (reviewer). GIT_CEILING_DIRECTORIES và
    # ranh giới filesystem chỉ làm git đọc lỗi (nhánh rỗng, không nhớ), không đổi repo. Gốc `/` là gr rỗng (như mọi đường
    # đi hết lên gốc), không ghép "//.git": Cygwin/MSYS đọc `//tên` là máy chủ mạng và tra tên mạng, có khi vài giây
    # (long-manydotdot quá timeout trên CI Windows, T-k).
    gr="${p%/}"
    while [ ! -e "$gr/.git" ] && [ ! -e "$gr/HEAD" ] && [ ! -L "$gr/HEAD" ] && [ -n "$gr" ]; do gr="${gr%/*}"; done
    # Có `.git` hay HEAD ở một tầng (p là đường vật lý): dùng cho nhánh rỗng ở dưới, thay git_unread (khỏi một subshell).
    gm=""
    if [ -e "$gr/.git" ] || [ -e "$gr/HEAD" ] || [ -L "$gr/HEAD" ]; then gm=1; fi
    if [ -z "${GIT_DIR+x}${GIT_COMMON_DIR+x}" ] && [ -e "$gr/.git" ] && [ ! -e "$gr/HEAD" ] && [ ! -L "$gr/HEAD" ]; then
      case "$seen_git$nl" in *"${nl}r:$gr$nl"*) continue ;; esac
    else
      gr=""
    fi
    # cd (trong $(...)) rồi mới gọi git, không dùng git -C: Git Bash không đổi đường /c/... có [ ] sang
    # đường Windows cho git.exe, git -C báo lỗi, không đọc được nhánh và push lọt qua.
    branch="$(CDPATH='' cd -P -- "$p" 2>/dev/null && git_branch)"
    [ "$branch" = '?' ] && ask_exit "${reason:-không kiểm kịp trong $TMAX giây (máy chậm hay lệnh dài)}"
    # Git không tìm ra repo từ thư mục này mà tầng trên có `.git` (gom được, gr khác p): volume mount riêng (node_modules
    # của devcontainer, git dừng ở ranh giới filesystem) hay GIT_CEILING_DIRECTORIES. Push từ đây lỗi vì git không thấy
    # repo, nên đọc nhánh ở tầng có `.git`: ra nhánh feature thì cho qua, ra nhánh chính hay rỗng (safe.directory, repo
    # hỏng) thì hỏi như trước. Trước đây hỏi khi thư mục này đọc trước gốc repo (hỏi thừa phụ thuộc thứ tự, 4.3).
    if [ -n "$rr" ] && [ -z "$branch" ] && [ -n "$gr" ] && [ "$gr" != "$p" ]; then
      budget
      branch="$(CDPATH='' cd -P -- "$gr" 2>/dev/null && git_branch)"
      [ "$branch" = '?' ] && ask_exit "${reason:-không kiểm kịp trong $TMAX giây (máy chậm hay lệnh dài)}"
    fi
    if text_grep "$branch" -Eqx -- "$MAIN_BR"; then
      reason="push khi đang ở nhánh $branch"
      break
    fi
    if [ -z "$branch" ] && [ -n "$gm" ]; then
      reason="push sau cd vào repo mà git không đọc được nhánh (safe.directory, repo hỏng): có thể là nhánh chính"
      break
    fi
    # Chỉ nhớ repo khi đọc được nhánh: GIT_CEILING_DIRECTORIES hay safe.directory có thể làm git không thấy repo từ thư
    # mục này mà vẫn thấy từ thư mục khác cùng `.git` (gốc repo ở nhánh main sau một thư mục con bị chặn).
    if [ -n "$gr" ] && [ -n "$branch" ]; then seen_git="$seen_git${nl}r:$gr"; fi
  done
  IFS=$' \t\n'
  set +f
  if [ "$gate" = merge ]; then
    case "$reason" in
      "push khi đang ở nhánh "* | "push hay merge sau khi "*) reason="git merge vào nhánh chính" ;;
      *) reason="" ;;
    esac
  fi
fi

[ -n "$reason" ] && ask_exit "$reason"
exit 0
