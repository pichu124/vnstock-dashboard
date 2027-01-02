#!/usr/bin/env bash
# Kiểm tra bộ agent team còn hợp lệ. Chỉ kiểm file CỦA KIT (agents, skills, hooks, scripts của kit),
# không đụng tới skill hay tài liệu riêng của dự án đã cài kit.
#   ./scripts/validate-kit.sh [file.md ...]   kiểm thêm link nội bộ trong các file markdown được nêu
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

KIT_AGENTS="architect implementer verifier reviewer gardener"
KIT_SKILLS="team-lead create-verify-skill correct agent-audit"
KIT_HOOKS="lib.sh guard-irreversible.sh stop-gate.sh post-edit-format.sh"
KIT_SCRIPTS="check.sh validate-kit.sh test-hooks.sh audit-agent.sh test-audit.sh" # installer chép sang repo đích
# Chỉ kiểm ở repo kit: installer không chép, ở repo đích file cùng tên là của dự án.
KIT_REPO_SHELL="scripts/install-kit.sh scripts/test-install.sh scripts/test-plugin.sh plugin/run-hook.sh
  .claude/skills/verify-kit/helpers/sandbox.sh"
KIT_REPO_LOCAL="scripts/check.local.sh examples/vnstock-dashboard/check.local.sh" # chỉ ở repo kit: bash -n
KIT_REPO_SKILLS="verify-kit" # skill kiểm chứng của chính repo kit: installer không chép, plugin không phát

errors=0
err() {
  printf '✘ %s\n' "$*" >&2
  errors=$((errors + 1))
}

# Bỏ \r cuối dòng: clone trên Windows (core.autocrlf=true) cho file .md CRLF, Claude Code vẫn đọc được.
has_frontmatter() {
  awk '{ sub(/\r$/, "") } NR == 1 && $0 != "---" { exit } NR > 1 && $0 == "---" { found = 1; exit } END { exit !found }' "$1"
}

fm_value() {
  awk '{ sub(/\r$/, "") } NR == 1 { next } $0 == "---" { exit } { print }' "$1" \
    | sed -n "s/^$2:[[:space:]]*//p" | head -n 1 | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"
}

in_list() {
  local value="$1" item
  shift
  for item in "$@"; do
    [ "$value" = "$item" ] && return 0
  done
  return 1
}

in_kit_repo() { [ -f .claude-plugin/plugin.json ] && [ -f plugin/run-hook.sh ]; }

md_files=()
for name in $KIT_AGENTS; do
  f=".claude/agents/$name.md"
  if [ ! -f "$f" ]; then
    err "$f: thiếu agent của kit"
    continue
  fi
  md_files+=("$f")
  if ! has_frontmatter "$f"; then
    err "$f: thiếu frontmatter (--- ... ---)"
    continue
  fi
  [ "$(fm_value "$f" name)" = "$name" ] || err "$f: name phải là '$name'"
  [ -n "$(fm_value "$f" description)" ] || err "$f: thiếu 'description'"
  model="$(fm_value "$f" model)"
  if [ -n "$model" ] && ! in_list "$model" sonnet opus haiku fable inherit && [ "${model#claude-}" = "$model" ]; then
    err "$f: model '$model' không hợp lệ (sonnet|opus|haiku|fable|inherit|claude-...)"
  fi
  effort="$(fm_value "$f" effort)"
  if [ -n "$effort" ] && ! in_list "$effort" low medium high xhigh max; then
    err "$f: effort '$effort' không hợp lệ (low|medium|high|xhigh|max)"
  fi
  memory="$(fm_value "$f" memory)"
  if [ -n "$memory" ] && ! in_list "$memory" user project local; then
    err "$f: memory '$memory' không hợp lệ (user|project|local)"
  fi
done

skills="$KIT_SKILLS"
in_kit_repo && skills="$skills $KIT_REPO_SKILLS"
for name in $skills; do
  d=".claude/skills/$name"
  f="$d/SKILL.md"
  if [ ! -f "$f" ]; then
    err "$f: thiếu skill của kit"
    continue
  fi
  while IFS= read -r m; do md_files+=("$m"); done < <(find "$d" -type f -name '*.md' | sort)
  if ! has_frontmatter "$f"; then
    err "$f: thiếu frontmatter"
    continue
  fi
  [ "$(fm_value "$f" name)" = "$name" ] || err "$f: name phải là '$name'"
  desc="$(fm_value "$f" description)"
  [ -n "$desc" ] || err "$f: thiếu 'description'"
  [ "${#desc}" -le 1536 ] || err "$f: description dài hơn 1536 ký tự"
  # Menu / của Claude Code hiện < > thành &lt; &gt; (đã thấy trên Windows 2.1.296).
  case "$desc$(fm_value "$f" argument-hint)" in *'<'* | *'>'*) err "$f: description/argument-hint có dấu < hoặc >, menu sẽ hiện &lt; &gt;" ;; esac
  lines="$(wc -l < "$f")"
  [ "$lines" -le 500 ] || err "$f: $lines dòng (nên dưới 500, tách phần tham khảo ra file riêng)"
done

for extra in "$@"; do
  if [ -f "$extra" ]; then md_files+=("$extra"); else err "không có file: $extra"; fi
done

link_count=0
for md in "${md_files[@]}"; do
  base="$(dirname "$md")"
  while IFS= read -r target; do
    target="${target%%#*}"
    target="${target%% *}"
    case "$target" in '' | http://* | https://* | mailto:*) continue ;; esac
    link_count=$((link_count + 1))
    [ -e "$base/$target" ] || err "$md: link gãy → $target"
  done < <(grep -o '\]([^)]*)' "$md" | sed -e 's/^](//' -e 's/)$//')
done

# In mỗi lỗi một dòng ASCII cho phần bash dịch: "event <hook> <sự kiện>", "timeout <giây>", "deny <file bí mật>". Chỉ xét hook
# của kit trong chính dự án (hook_name y hệt bản trong install-kit.sh, sửa thì sửa cả hai). Luật deny so theo tác
# dụng (dạng gitignore) trên một file mẫu, không so chữ: dự án được viết rộng hơn.
settings_lint='
import json, os, re, sys
def hook_name(cmd, root):
    roots = {p.replace("\\", "/").rstrip("/") for p in (root, os.path.realpath(root))}
    roots |= {"/" + p[0].lower() + p[2:] for p in roots if p[1:2] == ":"}
    own = [r"\./", r"\$\{?(?:env:)?CLAUDE_PROJECT_DIR(?::?-[^}]*)?\}?/", "%CLAUDE_PROJECT_DIR%/", r"\$\(git rev-parse --show-toplevel\)/"] + [re.escape(p + "/") for p in roots]
    cmd = re.sub(r"[\"\x27]", "", cmd or "").replace("\\ ", " ").replace("\\", "/")
    m = re.search(r"(?:^|[\s;&|(])(?:" + "|".join(own) + r")?\.claude/hooks/([\w.-]+)", cmd, re.I if os.name == "nt" else 0)
    return m.group(1) if m else None
raw = open(sys.argv[1], encoding="utf-8-sig").read()
d = json.loads(raw)
hooks = d.get("hooks") or {}
def entries(event, name):
    return [h for g in hooks.get(event) or [] for h in g.get("hooks") or [] if hook_name(h.get("command"), sys.argv[2]) == name]
for name, event in (("guard-irreversible.sh", "PreToolUse"), ("post-edit-format.sh", "PostToolUse"), ("stop-gate.sh", "Stop")):
    if ".claude/hooks/" + name in raw and not entries(event, name):
        print("event", name, event)
for h in entries("PreToolUse", "guard-irreversible.sh"):
    if isinstance(h.get("timeout"), (int, float)) and h["timeout"] < 10:
        print("timeout", h["timeout"])
glob = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
def covers(rule, path):
    m = re.fullmatch(r"Read(?:\((.*)\))?", rule)
    if not m:
        return False
    p = (m.group(1) or "**").rstrip("/")
    if p.startswith(("~", "//")):
        return False
    p = re.sub(r"^\.?/", "", p) if "/" in p else "**/" + p
    rx = re.sub(r"\*\*/|\*\*|\*|\?|[^*?]+", lambda t: glob.get(t.group(), re.escape(t.group())), p)
    return re.fullmatch(rx + "(?:/.*)?", path) is not None
deny = [r for r in (d.get("permissions") or {}).get("deny") or [] if isinstance(r, str)]
for label, path in ((".env", "a/b/.env"), (".env.local", "a/b/.env.local"), ("*.pem", "a/b/x.pem"), ("*.key", "a/b/x.key"), ("secrets/", "secrets/x")):
    if not any(covers(r, path) for r in deny):
        print("deny", label)
'
settings=.claude/settings.json
hook_count=0
if [ -f "$settings" ]; then
  py=""
  for c in python3 python py; do
    if "$c" -c 'import json' >/dev/null 2>&1; then
      py="$c"
      break
    fi
  done
  if [ -n "$py" ]; then
    "$py" -c 'import json, sys; json.load(open(sys.argv[1], encoding="utf-8-sig"))' "$settings" 2>/dev/null \
      || err "$settings: JSON không hợp lệ"
  elif command -v jq >/dev/null 2>&1; then
    jq empty "$settings" 2>/dev/null || err "$settings: JSON không hợp lệ"
  elif command -v node >/dev/null 2>&1; then
    node -e 'JSON.parse(require("fs").readFileSync(process.argv[1], "utf8").replace(/^﻿/, ""))' "$settings" 2>/dev/null \
      || err "$settings: JSON không hợp lệ"
  else
    printf '⚠ không có jq/python/node để kiểm tra JSON của %s\n' "$settings"
  fi
  # Chỉ kiểm hook của kit; hook riêng của dự án (python ..., ~/.claude/...) không thuộc phạm vi.
  for h in guard-irreversible.sh stop-gate.sh post-edit-format.sh; do
    hook=".claude/hooks/$h"
    hook_count=$((hook_count + 1))
    grep -Eq "\.claude[\\/]+hooks[\\/]+$h" "$settings" || err "$settings: chưa đăng ký hook của kit $h"
    [ -f "$hook" ] || { err "$hook: không tồn tại"; continue; }
    [ -x "$hook" ] || err "$hook: chưa có quyền chạy (chmod +x)"
  done
  # Windows: Claude Code chạy lệnh qua PowerShell tool là chính, matcher chỉ có Bash thì guard không bao giờ chạy.
  if [ -n "$py" ]; then
    "$py" - "$settings" <<'PYEOF' || err "$settings: matcher của guard-irreversible.sh phải khớp cả Bash và PowerShell (\"Bash|PowerShell\")"
import json, re, sys
d = json.load(open(sys.argv[1], encoding="utf-8-sig"))
need = {"Bash", "PowerShell"}
covered = set()
for g in d.get("hooks", {}).get("PreToolUse", []):
    if any("guard-irreversible.sh" in (h.get("command") or "") for h in g.get("hooks", [])):
        m = g.get("matcher") or "*"
        for t in need:
            try:
                if m == "*" or re.fullmatch(m, t):
                    covered.add(t)
            except re.error:
                pass
sys.exit(0 if covered == need else 1)
PYEOF
    found="$("$py" -c "$settings_lint" "$settings" "$PWD" 2>/dev/null)" || err "$settings: không đọc được phần hooks, permissions"
    while read -r kind a b; do
      case "$kind" in
        event) err "$settings: $a phải đăng ký ở sự kiện $b" ;;
        timeout) err "$settings: timeout của guard-irreversible.sh là $a giây, cần ít nhất 10 (quá timeout thì lệnh chạy mà không hỏi)" ;;
        deny) err "$settings: permissions.deny chưa chặn đọc $a" ;;
      esac
    done < <(printf '%s\n' "$found" | tr -d '\r')
  else
    grep -Eq '"matcher": *"[^"]*PowerShell' "$settings" \
      || err "$settings: matcher của guard-irreversible.sh phải khớp cả Bash và PowerShell (\"Bash|PowerShell\")"
  fi
else
  err "$settings: không tồn tại (hook của kit chưa được đăng ký)"
fi

shell_files=()
for h in $KIT_HOOKS; do
  [ -f ".claude/hooks/$h" ] && shell_files+=(".claude/hooks/$h")
done
for s in $KIT_SCRIPTS; do
  [ -f "scripts/$s" ] && shell_files+=("scripts/$s")
done
if in_kit_repo; then
  for s in $KIT_REPO_SHELL; do
    [ -f "$s" ] && shell_files+=("$s")
  done
  for s in $KIT_REPO_LOCAL; do
    [ -f "$s" ] || continue
    bash -n "$s" 2>/dev/null || err "$s: lỗi cú pháp bash"
  done
fi
# grep có cờ quiet (-q, -Eiq, --quiet, --silent) nhận stdin từ pipe đơn: grep thoát ở dòng khớp đầu,
# lệnh ghi vào pipe chết vì SIGPIPE (141), pipefail biến "khớp" thành "không khớp".
pipe_quiet_grep='(^|[^|])\|[[:space:]]*grep([[:space:]]+(-[^-[:space:]][^[:space:]]*|--[^[:space:]]+))*[[:space:]]+(-[[:alnum:]]*q[[:alnum:]]*|--quiet|--silent)([[:space:]]|$)'
for sh in "${shell_files[@]}"; do
  bash -n "$sh" 2>/dev/null || err "$sh: lỗi cú pháp bash"
  while IFS=: read -r n _; do
    err "$sh:$n: grep -q nhận stdin từ pipe, pipefail đọc SIGPIPE (141) của lệnh trước thành \"không khớp\". Dùng text_grep (lib.sh) hoặc [ -n \"\$(...)\" ]"
  done < <(grep -nE -- "$pipe_quiet_grep" "$sh" | grep -Ev '^[0-9]+:[[:space:]]*#')
done
# $? sau một $(...) trong cùng lệnh (không có ; & | ở giữa) là mã thoát của $(...): `assert "… $(cat err)" [ $? -eq 0 ]`
# luôn pass (reviewer PR #66, ca AP AS AU của test-install). Lưu rc=$? ngay sau lệnh rồi dùng "$rc".
for sh in "${shell_files[@]}"; do
  while IFS=: read -r n _; do
    err "$sh:$n: \$? đứng sau \$(...) trong cùng lệnh là mã thoát của \$(...), không phải của lệnh trước; lưu rc=\$? ngay sau lệnh rồi dùng \"\$rc\""
  done < <(grep -nE -- '\$\([^;&|]*\$\?' "$sh" | grep -Ev '^[0-9]+:[[:space:]]*#')
done
# `assert "…" [ a ] && [ b ]`: bash chỉ đưa `[ a ]` cho assert, `[ b ]` chạy ngoài nên sai cũng không báo test đỏ (cận trên
# của các ca đếm việc trong test-hooks từng không được kiểm, #184). awk nối các dòng của một lệnh (`\`, `&&` hay `||` cuối
# dòng, trừ `\` nằm trong comment), thay phần trong nháy và $(...) bằng _, bỏ comment, rồi tìm assert ở vị trí lệnh có && hay || nối sang một phép kiểm
# ([, [[, test, in_range, grep). In số dòng đầu của lệnh. split(s, a, "") như lex_awk của guard: chạy trên BWK, mawk, gawk.
assert_chain='
  function mask(s,   ch, n, i, c, st, d, o) {
    n = split(s, ch, ""); d = 0; o = ""; cut = 0
    for (i = 1; i <= n; i++) {
      c = ch[i]
      if (st[d] == "q") { if (c == "\047") d--; o = o "_"; continue }
      if (c == "\\") { i++; o = o "__"; continue }
      if (st[d] == "d") {
        if (c == "\"") d--
        else if (c == "$" && ch[i + 1] == "(") { st[++d] = "c"; i++; o = o "_" }
        o = o "_"; continue
      }
      if (c == "\"") { st[++d] = "d"; o = o "_"; continue }
      if (c == "\047") { st[++d] = "q"; o = o "_"; continue }
      if (c == "$" && ch[i + 1] == "(") { st[++d] = "c"; i++; o = o "__"; continue }
      if (d) {
        if (c == "(") st[++d] = "c"
        else if (c == ")") d--
        o = o "_"; continue
      }
      if (c == "#" && (i == 1 || ch[i - 1] ~ /[ \t;&|()]/)) { cut = 1; break }
      o = o c
    }
    return o
  }
  function check(m) {
    if (m ~ /(^|[;&|(){]|(^|[ \t;])(then|do|else))[ \t]*assert[ \t]([^;&|]|>&)*(&&|\|\|)[ \t]*(![ \t]+)?(\[|(test|in_range|grep)[ \t])/) print first
  }
  { sub(/\r$/, "") }
  cmd == "" { first = FNR }
  { cmd = cmd $0 }
  /\\$/ { mask(cmd); if (!cut) { sub(/\\$/, " ", cmd); next } }
  cmd !~ /assert/ { cmd = ""; next }
  { m = mask(cmd) }
  m ~ /(&&|\|\|)[ \t]*$/ { cmd = m " "; next }
  { check(m); cmd = "" }
  END { if (cmd ~ /assert/) check(mask(cmd)) }'
for sh in "${shell_files[@]}"; do
  while read -r n; do
    err "$sh:$n: assert \"…\" [ a ] && [ b ] chỉ đưa [ a ] cho assert, [ b ] sai cũng không báo. Dùng in_range hay một hàm gộp điều kiện, hoặc tách hai assert"
  done < <(LC_ALL=C awk "$assert_chain" "$sh" | tr -d '\r')
done
# `$tên` dính liền ký tự ngoài ASCII (`$msg…`): bash 3.2 của macOS đọc byte đó vào tên biến, `set -u` giết script.
hib="$(printf '[\200-\377]')"
for sh in "${shell_files[@]}"; do
  while IFS=: read -r n _; do
    err "$sh:$n: \$tên dính liền ký tự ngoài ASCII, bash 3.2 (macOS) đọc nó vào tên biến; viết \${tên}"
  done < <(LC_ALL=C grep -nE -- "(^|[^\\])\\\$[A-Za-z_][A-Za-z0-9_]*$hib" "$sh" | LC_ALL=C grep -Ev '^[0-9]+:[[:space:]]*#')
done
# Hook không dùng here-doc, <<<, <(...) hay >(...): bash đi qua file tạm hay /dev/fd, đĩa đầy hay TMPDIR không ghi
# được thì vòng đọc không chạy lần nào và guard cho qua (PR #21), hay hook của plugin không chạy (PR #35). Duyệt
# chuỗi trong bộ nhớ (text_grep của lib.sh). Báo theo dòng: dịch bit $((a << 2)) cũng bị báo, viết bằng phép nhân.
hook_files=()
for h in $KIT_HOOKS; do
  [ -f ".claude/hooks/$h" ] && hook_files+=(".claude/hooks/$h")
done
in_kit_repo && hook_files+=(plugin/run-hook.sh)
for f in "${hook_files[@]}"; do
  while IFS=: read -r n _; do
    err "$f:$n: hook dùng here-doc, <<<, <(...) hay >(...): đĩa đầy hay TMPDIR không ghi được thì bash không đọc được, hook không chạy hay guard cho qua. Duyệt chuỗi trong bộ nhớ (text_grep của lib.sh, for với IFS là xuống dòng), hay pipe"
  done < <(grep -nE -- '<<|[<>]\(' "$f" | grep -Ev '^[0-9]+:[[:space:]]*#')
done
if command -v shellcheck >/dev/null 2>&1; then
  shellcheck -x -S warning "${shell_files[@]}" || err "shellcheck báo lỗi"
fi
if [ -f scripts/audit-agent.py ] && [ -n "${py:-}" ]; then
  "$py" -c 'import ast, sys; ast.parse(open(sys.argv[1], encoding="utf-8").read())' scripts/audit-agent.py 2>/dev/null \
    || err "scripts/audit-agent.py: lỗi cú pháp Python"
fi
# Bản plugin (repo kit): manifest phải khớp agent, hook và settings.json, không thì người cài plugin thiếu đồ.
if in_kit_repo; then
  if [ -n "${py:-}" ]; then
    KIT_SKILLS="$KIT_SKILLS" KIT_REPO_SKILLS="$KIT_REPO_SKILLS" "$py" - <<'PYEOF' || err ".claude-plugin: manifest của plugin lệch với file của kit (xem lỗi ở trên)"
import glob, json, os, re, sys
errs = []
plugin = json.load(open(".claude-plugin/plugin.json", encoding="utf-8"))
market = json.load(open(".claude-plugin/marketplace.json", encoding="utf-8"))
hooks = json.load(open(plugin["hooks"], encoding="utf-8"))["hooks"]
settings = json.load(open(".claude/settings.json", encoding="utf-8"))["hooks"]
# Python trên Windows trả .claude/agents\x.md: đổi về / như trong plugin.json.
agents = sorted("./" + f.replace(os.sep, "/") for f in glob.glob(".claude/agents/*.md"))
if sorted(plugin.get("agents", [])) != agents:
    errs.append(f"plugin.json agents phải liệt kê đủ {agents}")
# Liệt kê từng skill: trỏ cả .claude/skills/ thì skill riêng của repo kit (verify-kit) lọt sang mọi dự án.
skills = plugin.get("skills")
skills = [skills] if isinstance(skills, str) else skills or []
want = sorted("./.claude/skills/" + s for s in os.environ["KIT_SKILLS"].split())
if sorted(s.rstrip("/") for s in skills) != want:
    errs.append(f"plugin.json skills phải liệt kê đúng {want}, không phát {os.environ['KIT_REPO_SKILLS']} (chỉ dùng trong repo kit)")
if [p["name"] for p in market["plugins"]] != [plugin["name"]]:
    errs.append("marketplace.json phải có đúng một plugin trùng tên với plugin.json")
if "version" in plugin or any("version" in p for p in market["plugins"]):
    errs.append("không ghim version: plugin cập nhật theo commit (ghim thì commit mới không tới máy người dùng)")
if set(hooks) != set(settings):
    errs.append(f"hooks.json phải có cùng sự kiện với settings.json: {sorted(hooks)} vs {sorted(settings)}")
for event, groups in hooks.items():
    if len(groups) != len(settings.get(event, [])):
        errs.append(f"{event}: hooks.json có {len(groups)} nhóm hook, settings.json có {len(settings.get(event, []))}")
    for g, sg in zip(groups, settings.get(event, [])):
        if len(g["hooks"]) != len(sg["hooks"]):
            errs.append(f"{event}: nhóm matcher {g.get('matcher')!r} có {len(g['hooks'])} hook, settings.json có {len(sg['hooks'])}")
        if g.get("matcher") != sg.get("matcher"):
            errs.append(f"{event}: matcher {g.get('matcher')!r} khác settings.json {sg.get('matcher')!r}")
        for h, sh in zip(g["hooks"], sg["hooks"]):
            m = re.fullmatch(r'bash "\$\{CLAUDE_PLUGIN_ROOT\}/plugin/run-hook\.sh" ([\w-]+)', h["command"])
            if not m:
                errs.append(f"{event}: lệnh hook phải dạng bash \"${{CLAUDE_PLUGIN_ROOT}}/plugin/run-hook.sh\" <tên>: {h['command']}")
            elif not sh["command"].endswith(f".claude/hooks/{m.group(1)}.sh"):
                errs.append(f"{event}: plugin gọi {m.group(1)} còn settings.json gọi {sh['command']}")
            if h.get("timeout") != sh.get("timeout"):
                errs.append(f"{event}: timeout {h.get('timeout')} khác settings.json {sh.get('timeout')}")
for e in errs:
    print("  " + e, file=sys.stderr)
sys.exit(1 if errs else 0)
PYEOF
  else
    printf '⚠ không có Python để kiểm manifest của plugin\n'
  fi
fi
if [ -f scripts/test-hooks.sh ] && [ ! -f scripts/guard-ask-floor ]; then
  err "scripts/guard-ask-floor: không tồn tại (sàn số ca 'phải hỏi' của guard)"
fi

if [ "$errors" -gt 0 ]; then
  printf '✘ kit: %s lỗi\n' "$errors" >&2
  exit 1
fi
printf '✔ kit hợp lệ: %s agents, %s skills, %s hooks, %s link nội bộ\n' \
  "$(echo "$KIT_AGENTS" | wc -w | tr -d " ")" "$(echo "$skills" | wc -w | tr -d " ")" "$hook_count" "$link_count"
