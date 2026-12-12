#!/usr/bin/env bash
# 在 Git Bash 中启动开发服务。只清理本次启动的进程。
set -eu
cd "$(dirname "$0")/.."
export TMPDIR="$PWD/.venv/tmp"
mkdir -p "$TMPDIR"
PY=.venv/bin/python
if command -v cygpath >/dev/null; then
  export TMPDIR="$(cygpath -m "$TMPDIR")"
  PY=.venv/Scripts/python.exe
fi
export TEMP="$TMPDIR" TMP="$TMPDIR" PYTHONUTF8=1

exec "$PY" - <<'PYTHON'
import socket
import subprocess
import sys
import time
from http.client import HTTPConnection

import uvicorn


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(0.2)
        return sock.connect_ex(("127.0.0.1", port)) == 0


if listening(8000):
    sys.exit("8000 端口已占用，请先检查后端服务")

vite = None
try:
    if listening(5173):
        conn = HTTPConnection("127.0.0.1", 5173, timeout=3)
        conn.request("GET", "/")
        html = conn.getresponse().read()
        conn.close()
        if b"<title>ChemAI</title>" not in html or b"/@vite/client" not in html:
            sys.exit("5173 端口已被其他服务占用")
        print("复用现有的 ChemAI 前端 http://localhost:5173", flush=True)
    else:
        vite = subprocess.Popen(
            ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1",
             "--port", "5173", "--strictPort"], cwd="frontend",
        )
        for _ in range(100):
            if vite.poll() is not None:
                sys.exit("前端启动失败")
            if listening(5173):
                break
            time.sleep(0.1)
        else:
            sys.exit("前端启动超时")
    uvicorn.run("app.main:app", app_dir="backend", host="127.0.0.1", port=8000)
finally:
    if vite is not None and vite.poll() is None:
        vite.terminate()
        vite.wait()
PYTHON
