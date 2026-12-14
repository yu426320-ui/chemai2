#!/usr/bin/env bash
# 章节验收：bash scripts/check.sh 02
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
ROOT=$(pwd)
PY="$ROOT/.venv/Scripts/python.exe"
if [ ! -x "$PY" ]; then
  PY="$ROOT/.venv/bin/python"
fi
if [ ! -x "$PY" ]; then
  echo "[FAIL] 找不到项目 .venv 的 Python 解释器" >&2
  exit 1
fi

# pytest、pip 和子进程的临时文件均留在项目内。
export TMPDIR="$ROOT/.venv/tmp"
mkdir -p "$TMPDIR" || exit 1
if command -v cygpath >/dev/null; then
  export TMPDIR="$(cygpath -m "$TMPDIR")"
fi
export TEMP="$TMPDIR" TMP="$TMPDIR" PYTHONUTF8=1

fail=0
ok()  { printf '\033[32m[OK]\033[0m   %s\n' "$1"; }
bad() { printf '\033[31m[FAIL]\033[0m %s\n' "$1"; fail=1; }

N="${1:-}"
if [ -z "$N" ]; then
  echo "用法：bash scripts/check.sh <章号>"
  echo "已实现的章号：02 03 04 05 06 07 08 09 10 11 12 13 14 15"
  exit 2
fi

run() {
  local label=$1
  shift
  if "$@"; then
    ok "$label"
  else
    bad "$label"
  fi
}

tests() (
  if [ ! -d backend ]; then
    echo "缺少 backend/，无法运行全量测试" >&2
    exit 1
  fi
  cd backend && "$PY" -m pytest -q
)

dev_question_count() {
  "$PY" - <<'PYTHON'
import sqlite3

with sqlite3.connect("file:chemai.db?mode=ro", uri=True) as db:
    print(db.execute("SELECT COUNT(*) FROM questions").fetchone()[0])
PYTHON
}

health() {
  local response
  response=$(curl --noproxy '*' -fsS --max-time 5 -w '\n%{http_code}' http://127.0.0.1:8000/api/health) || return 1
  "$PY" -c '
import json, sys
body, status = sys.stdin.read().strip().rsplit("\n", 1)
if status != "200" or json.loads(body) != {"success": True, "data": {"status": "ok"}, "error": None}:
    sys.exit("未收到约定的健康检查响应")
' <<< "$response"
}

echo "== 第 $N 章验收 =="
case "$N" in
  02)
    before=$(dev_question_count) || before=""
    run "全量测试" tests
    after=$(dev_question_count) || after=""
    if [ -z "$before" ] || [ -z "$after" ]; then
      bad "无法核对开发库题目数"
    elif [ "$before" != "$after" ]; then
      bad "开发库题目数发生变化：$before → $after"
    else
      ok "开发库题目数不变：$before → $after"
    fi
    run "后端健康检查" health
    ;;
  03|04|05|06|07|08|09|10|11|12|13)
    run "全量测试" tests
    ;;
  14)
    run "全量测试" tests
    run "30 条评测通过（≥24/30 且安全 10/10）" "$PY" scripts/eval.py
    ;;
  15)
    run "全量测试" tests
    run "评测通过" "$PY" scripts/eval.py
    if git show-ref --verify --quiet refs/tags/v1.0.0; then
      ok "版本标记 v1.0.0"
    else
      bad "缺少 tag v1.0.0"
    fi
    ;;
  *)
    echo "还没有第 $N 章的检查项。让 AI 在 scripts/check.sh 的 case 里补一条。"
    exit 2
    ;;
esac

if [ "$fail" -ne 0 ]; then
  echo "本章未通过，不要往下走。"
  exit 1
fi
echo "本章通过。"
