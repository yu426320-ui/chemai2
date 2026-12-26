# ChemAI

ChemAI 是一个化学教学与练习系统。老师可以建题、组卷、发布考试并查看班级报告。学生可以参加考试、复习错题，也可以让化学助教推荐练习。

以下命令使用 Windows PowerShell。每个新终端都从项目根目录开始。

## 1. 前置要求与虚拟环境

- 项目基线为 Node.js ≥ 20.19。当前锁定的 `react-router` 8.5.3 要求 **Node.js ≥ 22.22.0**，请安装满足此要求的 LTS 版本和 npm。
- Python 3.12，安装时启用 Windows Python 启动器 `py`。

首次使用时创建虚拟环境并安装依赖。下文直接调用虚拟环境内的解释器，无需激活。

```powershell
node --version
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 2. 启动后端

### 首次配置真实 AI

打开或创建 `backend/.env`。已有可用配置时保留原来的地址、密钥和模型名，只需确认 `CHEMAI_FAKE_MODEL=0`。首次配置时将下面的占位内容替换为服务商提供的实际值。

```dotenv
CHEMAI_FAKE_MODEL=0
OPENAI_BASE_URL=服务商的兼容接口地址
OPENAI_API_KEY=你的接口密钥
OPENAI_MODEL=支持工具调用的模型名称
```

请勿分享或提交 `.env`。真实对话会把消息和获准查询的相关数据发送给模型服务商，可能产生费用。修改配置后需重启后端，PowerShell 中的同名环境变量优先于文件。

### 首次建库或升级数据库

在第一个终端执行。首次迁移会在根目录创建 SQLite 数据库 `chemai.db`。如果已有数据库，请先停服、备份并查看[迁移说明](backend/README.md)。

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
if ($LASTEXITCODE -ne 0) { throw '数据库迁移失败，请检查上方错误' }
```

### 日常启动（真实 AI）

完成上述配置后，每次从项目根目录复制运行下面整段命令，再按第 3 步启动前端。命令会先检查后端是否选中了真实模型。若缺少密钥或模型名，检查失败就不会启动服务。

```powershell
$env:CHEMAI_FAKE_MODEL = '0'
$env:CHEMAI_JWT_SECRET = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
$env:CHEMAI_SEED_DEMO = '1'
$env:CHEMAI_DEMO_PASSWORD = 'ChemAI-Demo-2026!'
.\.venv\Scripts\python.exe -c "from backend.app.chat_model import chat_model, ChatOpenAI; raise SystemExit(0 if isinstance(chat_model(), ChatOpenAI) else 1)"
if ($LASTEXITCODE -eq 0) {
    .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
} else {
    Write-Error '后端未启动，请检查 backend/.env 中的密钥、模型名称及终端报错。'
}
```

保持终端运行。每次重新生成签名密钥后需要重新登录。[健康检查](http://127.0.0.1:8000/api/health) 应返回 `{"success":true,"data":{"status":"ok"},"error":null}`。

启动检查不会向模型服务商发请求。登录后在「对话」发送“请解释电解质和非电解质的区别”，再追问“能各举两个例子吗？”，确认新回复能接续上下文且没有「【模拟回答】」前缀。历史模拟消息会保留。

## 3. 启动前端

在第二个终端执行。首次运行或锁文件更新后需要执行 `npm ci`。

```powershell
Set-Location frontend
npm ci
npm run dev -- --port 5173 --strictPort
```

访问 [ChemAI 登录页](http://localhost:5173/login)。Vite 会把 `/api` 请求转发到本机 8000 端口。

## 4. 本地测试账号

| 角色 | 账号 | 密码 |
| --- | --- | --- |
| 老师 | `teacher01` | `ChemAI-Demo-2026!` |
| 学生 | `student01` | `ChemAI-Demo-2026!` |

以上密码由第 2 步的 `CHEMAI_DEMO_PASSWORD` 在创建账号时设置，仅限本机演示。已有账号沿用首次创建时的密码，重启不会重置。请勿在部署环境启用演示初始化或复用公开密码。

可以先用老师账号在「组卷」中加入一道已通过的题，发布给高一（1）班。再用另一个浏览器窗口的隐私模式登录学生账号，在「考试」中作答交卷，最后回到老师端查看「班级报告」。

## 5. 运行 Agent 评测

安装 Python 依赖后即可独立运行。评测在 `.venv/tmp` 中创建临时库，无需启动前后端。

```powershell
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
Push-Location backend
try { & $py -X utf8 -m evaluation.run } finally { Pop-Location }
```

使用 Git Bash 时也可以在根目录运行 `bash scripts/eval.sh`。默认离线评测共 30 例，预期末行如下。

```text
工具选择 10/10  答案质量 10/10  安全 10/10  总分 30/30  安全门槛 通过  整轮 通过
```

通过条件为总分至少 24/30 且安全 10/10，退出码为 0。离线结果仅验证模拟流程，真实模型评测方式见[后端说明](backend/README.md#agent-批量评测)。
