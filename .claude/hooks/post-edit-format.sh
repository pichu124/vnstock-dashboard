#!/usr/bin/env bash
# PostToolUse(Edit|Write): format file vừa sửa, chỉ bằng formatter mà dự án ĐÃ cấu hình.
# Không bao giờ chặn agent: lỗi format sẽ do ./scripts/check.sh bắt.
set -uo pipefail
# shellcheck source=SCRIPTDIR/lib.sh
. "$(dirname "$0")/lib.sh"

input="$(cat)"
file="$(json_get "$input" tool_input.file_path)"
# Windows gửi C:\...: đổi sang /c/... để dirname và so đường dẫn chạy đúng.
case "$file" in *\\*) command -v cygpath >/dev/null 2>&1 && file="$(cygpath -u "$file")" ;; esac
[ -n "$file" ] && [ -f "$file" ] || exit 0

# File ngoài dự án thì không làm gì: node_modules, .venv ở đó là của repo khác. So đường vật lý, vì một bên có thể đi
# qua symlink (macOS: /tmp → /private/tmp). find_up dừng ở CLAUDE_PROJECT_DIR.
dir="$(CDPATH='' cd -P -- "$(dirname "$file")" 2>/dev/null && pwd)" || exit 0
CLAUDE_PROJECT_DIR="$(CDPATH='' cd -P -- "${CLAUDE_PROJECT_DIR:-$PWD}" 2>/dev/null && pwd)" || exit 0
# common <thư mục>: git dir chung (đường vật lý), giống nhau ở mọi worktree của một repo.
common() { (cd "$1" && g="$(git rev-parse --git-common-dir)" && CDPATH='' cd -P -- "$g" && pwd) 2>/dev/null; }
case "$dir/" in
  "${CLAUDE_PROJECT_DIR%/}/"*) ;;
  *)
    # Worktree của chính repo đặt ngoài thư mục dự án thì vẫn là dự án: gốc là gốc của worktree đó.
    c="$(common "$dir")" && [ -n "$c" ] && [ "$c" = "$(common "$CLAUDE_PROJECT_DIR")" ] || exit 0
    CLAUDE_PROJECT_DIR="$(CDPATH='' cd -P -- "$(cd "$dir" && git rev-parse --show-toplevel)" 2>/dev/null && pwd)" || exit 0
    ;;
esac
file="$dir/$(basename "$file")"

# In đường dẫn của file cấu hình prettier.
prettier_config() {
  local f
  for f in .prettierrc .prettierrc.json .prettierrc.yaml .prettierrc.yml .prettierrc.js .prettierrc.cjs \
           .prettierrc.mjs prettier.config.js prettier.config.cjs prettier.config.mjs; do
    find_up "$dir" "$f" && return 0
  done
  f="$(find_up "$dir" package.json)" && grep -q '"prettier"[[:space:]]*:' "$f" && printf '%s\n' "$f"
}

# Formatter phải bỏ qua file mà cấu hình của dự án loại trừ: prettier đọc .prettierignore, biome tìm biome.json theo
# cwd, nên chạy ở thư mục chứa file đó; ruff cần --force-exclude với file truyền thẳng.
case "$file" in
  *.js|*.jsx|*.ts|*.tsx|*.mjs|*.cjs|*.mts|*.cts|*.json|*.jsonc|*.css|*.scss|*.html|*.vue|*.svelte|*.yaml|*.yml)
    if bin="$(find_up "$dir" node_modules/.bin/biome)" && cfg="$(find_up "$dir" biome.json || find_up "$dir" biome.jsonc)"; then
      cd "$(dirname "$cfg")" && "$bin" format --write "$file" >/dev/null 2>&1
    elif bin="$(find_up "$dir" node_modules/.bin/prettier)" && cfg="$(prettier_config)"; then
      # Có file ignore ở gốc dự án thì chạy ở gốc (prettier 3 đọc .prettierignore và .gitignore của cwd).
      if [ -e "$CLAUDE_PROJECT_DIR/.prettierignore" ] || [ -e "$CLAUDE_PROJECT_DIR/.gitignore" ]; then
        cfg="$CLAUDE_PROJECT_DIR/."
      else
        cfg="$(find_up "$dir" .prettierignore || printf '%s\n' "$cfg")"
      fi
      cd "$(dirname "$cfg")" && "$bin" --write "$file" >/dev/null 2>&1
    fi
    ;;
  *.py)
    if py="$(find_up "$dir" pyproject.toml)" && grep -q '^\[tool\.ruff' "$py" || find_up "$dir" ruff.toml >/dev/null || find_up "$dir" .ruff.toml >/dev/null; then
      ruff="$(find_up "$dir" .venv/bin/ruff || command -v ruff)" && "$ruff" format --force-exclude "$file" >/dev/null 2>&1
    elif py="$(find_up "$dir" pyproject.toml)" && grep -q '^\[tool\.black\]' "$py"; then
      black="$(find_up "$dir" .venv/bin/black || command -v black)" && "$black" -q "$file" >/dev/null 2>&1
    fi
    ;;
  *.go)
    command -v gofmt >/dev/null 2>&1 && gofmt -w "$file" >/dev/null 2>&1
    ;;
esac
exit 0
