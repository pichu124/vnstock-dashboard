#!/usr/bin/env bash
# Stop hook: agent chưa được kết thúc lượt khi ./scripts/check.sh còn đỏ.
# Chỉ chạy khi có thay đổi (chưa commit, hoặc commit chưa push) ở file không phải tài liệu.
#   AGENT_STOP_GATE=off       tắt gate cho phiên này
#   AGENT_STOP_GATE_MAX=<n>   số lần chặn liên tiếp tối đa trước khi nhả cho người xem (mặc định 3,
#                             không phải số nguyên dương thì cũng là 3)
set -uo pipefail
# shellcheck source=SCRIPTDIR/lib.sh
. "$(dirname "$0")/lib.sh"

[ "${AGENT_STOP_GATE:-on}" = "off" ] && exit 0
input="$(cat)"

dir="$(json_get "$input" cwd)"
if [ -n "$dir" ]; then
  # Có cwd mà không phải thư mục: dừng, không đoán sang thư mục khác (có thể chạy nhầm check của repo khác).
  [ -d "$dir" ] || exit 0
else
  dir="${CLAUDE_PROJECT_DIR:-$PWD}"
fi
cd "$dir" 2>/dev/null || exit 0
root="$(git rev-parse --show-toplevel 2>/dev/null)" || exit 0
cd "$root" || exit 0
[ -f scripts/check.sh ] || exit 0

# Chống đệ quy: repo đang được stop gate chạy check thì không chạy lồng thêm lần nữa
# (check.sh chạy test của hook, test lại gọi stop gate).
case "|${AGENT_STOP_GATE_ACTIVE:-}|" in *"|$root|"*) exit 0 ;; esac
export AGENT_STOP_GATE_ACTIVE="${AGENT_STOP_GATE_ACTIVE:+$AGENT_STOP_GATE_ACTIVE|}$root"

session="$(json_get "$input" session_id)"
# Theo uid: máy nhiều người chung /tmp thì thư mục của người khác không ghi được.
state_dir="${TMPDIR:-/tmp}/agent-stop-gate-$UID"
mkdir -p "$state_dir" 2>/dev/null
state="$state_dir/${session:-unknown}.count"

# Commit đã xét của phiên, chỉ dùng khi repo không có remote: commit từ đó về trước không tính là thay đổi nữa.
seen="$state_dir/${session:-unknown}.head"
# settle: không còn gì phải sửa. Xoá bộ đếm, nhớ HEAD đã xét, cho dừng.
settle() {
  rm -f "$state"
  [ -n "$(git remote)" ] || { git rev-parse -q --verify HEAD > "$seen"; } 2>/dev/null
  exit 0
}

# Thay đổi = chưa commit + commit chưa có trên remote (có upstream thì so với upstream,
# không có thì lấy commit chưa nằm trên remote nào). Repo không có remote thì lấy commit sau commit đã xét; phiên chưa
# xét lần nào thì từ lúc phiên bắt đầu (timestamp đầu trong transcript), không biết thì từ chỗ rẽ khỏi nhánh chính cục bộ.
# -m --first-parent: git log mặc định không in file của merge commit. quotePath=false để tên file có dấu
# không bị in thành "\303\272..." rồi lọt qua bộ lọc đuôi .md.
changed="$(
  {
    git -c core.quotePath=false diff --name-only
    git -c core.quotePath=false diff --cached --name-only
    git -c core.quotePath=false ls-files --others --exclude-standard
    if git rev-parse --verify -q '@{upstream}' >/dev/null; then
      git -c core.quotePath=false diff --name-only '@{upstream}...HEAD'
    elif [ -n "$(git remote)" ]; then
      git -c core.quotePath=false log -m --first-parent --name-only --format= HEAD --not --remotes
    else
      since="$(head -n 50 "$(json_get "$input" transcript_path)" | grep -o '"timestamp":"[0-9T:-]*' | head -n 1 | cut -d '"' -f 4)"
      if base="$(git rev-parse -q --verify "$(cat "$seen")^{commit}")"; then
        set -- "$base..HEAD"
      elif [ -n "$since" ]; then
        set -- --since="$since +0000" HEAD
      else
        base="$(git merge-base HEAD refs/heads/main || git merge-base HEAD refs/heads/master)"
        set -- "${base:-HEAD}..HEAD"
      fi
      git -c core.quotePath=false log -m --first-parent --name-only --format= "$@"
    fi
  } 2>/dev/null
)"
# Tài liệu thì bỏ qua, trừ .txt là đầu vào của công cụ (pip, CMake).
if ! text_grep "$changed" -Eqv '^$|\.(md|mdx|txt|rst)$' \
  && ! text_grep "$changed" -Eq '(^|/)((requirements|constraints)/?[^/]*|CMakeLists)\.txt$'; then
  settle
fi

# KIT_CHECK_ONLY, KIT_CHECK_SKIP, KIT_INSTALL_PART, KIT_HOOKS_PART (chạy một phần, chỉ cho job CI tách đôi) không được tới đây: gate luôn chạy đủ.
# Mất bit chạy thì chạy qua bash, không bỏ qua im lặng.
run=(./scripts/check.sh)
[ -x scripts/check.sh ] || run=(bash ./scripts/check.sh)
out="$(unset KIT_CHECK_ONLY KIT_CHECK_SKIP KIT_INSTALL_PART KIT_HOOKS_PART; "${run[@]}" 2>&1)"
status=$?
[ "$status" -eq 0 ] && settle

max="${AGENT_STOP_GATE_MAX:-3}"
case "$max" in 0* | *[!0-9]* | ??????????*) max=3 ;; esac
count="$(cat "$state" 2>/dev/null)"
case "$count" in '' | *[!0-9]* | ??????????*) count=0 ;; esac
count=$((10#$count + 1))
if [ "$count" -gt "$max" ]; then
  rm -f "$state"
  printf '{"systemMessage":"Stop gate: ./scripts/check.sh vẫn đỏ sau %s lần chặn liên tiếp. Agent được dừng để bạn xem xét."}\n' "$max"
  exit 0
fi
# Đọc lại để biết đã ghi được. Không đếm được thì dựa vào stop_hook_active (true khi lượt này chạy tiếp vì Stop hook đã
# chặn): chặn một lần, lần sau nhả và nói rõ, để khỏi lặp vô hạn.
# Ghi trong subshell: đĩa đầy thì echo của bash 3.2 (macOS) giữ lại chữ chưa ghi được và in nó ra stdout ở lần in sau, làm
# hỏng JSON của hook.
(echo "$count" > "$state") 2>/dev/null
if [ "$(cat "$state" 2>/dev/null)" != "$count" ]; then
  count=1
  max=1
  uncounted=1
fi
if [ -n "${uncounted:-}" ] && [ "$(json_get "$input" stop_hook_active)" = true ]; then
  printf '{"systemMessage":"Stop gate: ./scripts/check.sh đang đỏ (exit %s) nhưng không ghi được bộ đếm lần chặn trong TMPDIR (mặc định /tmp): thư mục hỏng, hết quyền hay đĩa đầy. Agent được dừng sau một lần chặn, để khỏi lặp vô hạn."}\n' "$status"
  exit 0
fi

# Cắt output theo byte: Claude Code cắt output của hook ở 10.000 ký tự. Giữ phần cuối, nơi thường có lỗi; sed bỏ nửa
# ký tự UTF-8 còn lại ở chỗ cắt.
reason="$(
  echo "./scripts/check.sh đang đỏ (exit $status), chưa được kết thúc lượt (lần chặn $count/$max)."
  echo "Sửa nguyên nhân gốc rồi chạy lại ./scripts/check.sh. Không tắt check, không skip test, không nuốt lỗi."
  echo "Nếu lỗi nằm ngoài phạm vi task (đã đỏ sẵn trên nhánh gốc, thiếu môi trường) hoặc mâu thuẫn với yêu cầu của người dùng, nói rõ điều đó trong câu trả lời cuối."
  echo "--- phần cuối của output (tối đa 40 dòng, 8000 byte) ---"
  # Bash cắt, không dùng tail -c: bản Rust của coreutils (Ubuntu mới) có lúc in thừa. LC_ALL=C để đếm theo byte.
  out="$(printf '%s\n' "$out" | tail -n 40)"
  LC_ALL=C
  [ "${#out}" -le 8000 ] || out="${out:$((${#out} - 8000))}"
  printf '%s\n' "$out" | LC_ALL=C sed $'1s/^[\200-\277]*//'
)"

# block_json <lý do>: in {"decision":"block","reason":...}. Lý do đi qua stdin (tham số dài quá thì lệnh không chạy được),
# dựng bằng awk nên không cần jq hay Python. Duyệt từng byte: gsub với \ và & trong chuỗi thay khác nhau giữa các awk.
block_json() {
  printf '%s\n' "$1" | LC_ALL=C awk '
    BEGIN {
      for (i = 1; i < 32; i++) esc[sprintf("%c", i)] = sprintf("\\u%04x", i)
      esc["\\"] = "\\\\"
      esc["\""] = "\\\""
      printf "{\"decision\":\"block\",\"reason\":\""
    }
    {
      if (NR > 1) printf "\\n"
      n = length($0)
      for (i = 1; i <= n; i++) {
        c = substr($0, i, 1)
        printf "%s", (c in esc) ? esc[c] : c
      }
    }
    END { print "\"}" }'
}

# Chỉ exit 0 khi JSON đã in xong. Không thì exit 2 + stderr, không kèm output của check: stderr có "No such file" thì
# Claude Code có thể coi là hook lỗi và không chặn.
json="$(block_json "$reason")" && printf '%s\n' "$json" && exit 0
echo "./scripts/check.sh đang đỏ (exit $status), chưa được kết thúc lượt (lần chặn $count/$max). Chạy lại ./scripts/check.sh để xem lỗi." >&2
exit 2
