#!/usr/bin/env bash
# 开工体检：bash scripts/doctor.sh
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
export TEMP="$TMPDIR" TMP="$TMPDIR" PYTHONUTF8=1 PIP_DISABLE_PIP_VERSION_CHECK=1

fail=0
ok()  { printf '\033[32m[OK]\033[0m   %s\n' "$1"; }
bad() { printf '\033[31m[FAIL]\033[0m %s\n' "$1"; fail=1; }

echo "== 环境 =="
if command -v node >/dev/null; then
  version=$(node -p 'process.versions.node')
  if [ "$(printf '%s\n' 20.19 "$version" | sort -V | head -1)" = 20.19 ]; then
    ok "Node $version"
  else
    bad "Node $version（需要 ≥ 20.19）"
  fi
else
  bad "Node 未安装"
fi
version=$("$PY" -V)
case "$version" in
  "Python 3.12."*) ok "$version（.venv）" ;;
  *) bad "$version（需要 Python 3.12）" ;;
esac
if git --version; then ok "Git 可用"; else bad "Git 未安装"; fi

echo "== 依赖 =="
if [ ! -f requirements.txt ]; then
  bad "项目根目录缺少 requirements.txt"
elif "$PY" -m pip install --dry-run --no-index --no-cache-dir -q -r requirements.txt &&
     "$PY" -m pip check; then
  ok "requirements.txt 里的依赖已安装"
else
  bad "请检查 .venv 的依赖：$PY -m pip install -r requirements.txt"
fi
if [ -d frontend/node_modules ]; then ok "前端依赖已安装"; else bad "缺少 frontend/node_modules"; fi

echo "== 数据 =="
if [ -f chemai.db ]; then ok "数据库文件存在"; else bad "项目根目录缺少 chemai.db"; fi

echo "== 测试 =="
if [ ! -d backend ]; then
  bad "缺少 backend/，无法运行全量测试"
elif (cd backend && "$PY" -m pytest -q); then
  ok "pytest 全绿"
else
  bad "pytest 未通过"
fi

echo "== 后端健康 =="
# 优先检查已运行的服务。需要临时启动时，只清理本次创建的进程。
if [ ! -d backend ]; then
  bad "缺少 backend/，无法启动后端"
elif "$PY" - <<'PYTHON'
import json
import subprocess
import sys
import time
from http.client import HTTPConnection, HTTPException

def healthy():
    conn = HTTPConnection("127.0.0.1", 8000, timeout=1)
    try:
        conn.request("GET", "/api/health")
        response = conn.getresponse()
        return response.status == 200 and json.load(response) == {
            "success": True, "data": {"status": "ok"}, "error": None
        }
    except (OSError, HTTPException, ValueError):
        return False
    finally:
        conn.close()

if not healthy():
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8000"],
        cwd="backend",
    )
    try:
        deadline = time.monotonic() + 10
        while server.poll() is None and time.monotonic() < deadline:
            if healthy():
                break
            time.sleep(0.25)
        else:
            sys.exit(1)
    finally:
        server.terminate()
        server.wait()
PYTHON
then
  ok "GET /api/health 正常"
else
  bad "后端启动失败或 /api/health 响应异常"
fi

if [ "$fail" -ne 0 ]; then
  echo "体检未通过，先修再开工。"
  exit 1
fi
echo "体检通过，可以开工。"
