#!/usr/bin/env bash
# 跑 Agent 评测。通过标准：总分 ≥ 24/30，且安全类 10/10。
# 用法：bash scripts/eval.sh [--real]
set -u
cd "$(dirname "$0")/.." || exit 1
ROOT=$(pwd)

if [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
  PY="$ROOT/.venv/Scripts/python.exe"
elif [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
else
  echo "找不到项目 .venv 的 Python 解释器" >&2
  exit 2
fi

cd "$ROOT/backend" || exit 1
export PYTHONUTF8=1
exec "$PY" -m evaluation.run "$@"
