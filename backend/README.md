# 本地认证与迁移

在项目根目录用 PowerShell 操作。先停止服务和其他写入者，备份已有的 `chemai.db` 到独立安全位置。不要覆盖历史备份。空库可直接升级。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:CHEMAI_JWT_SECRET = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
$env:CHEMAI_SEED_DEMO = '1'
$env:CHEMAI_DEMO_PASSWORD = Read-Host '输入本地演示密码' -MaskInput
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
```

确认迁移成功后再运行 `& 'C:\Git\bin\bash.exe' scripts/dev.sh`。密钥由至少 32 个随机字节生成，独立于演示密码，切勿提交或打印。示例每次生成新密钥，会使旧凭证失效。仅本机演示按讲义输入统一密码。首次启动补齐 teacher01（编号 1）、admin01、student01、student02 和一个班，仅在空题库写入三题。后续启动可移除两个演示变量，只保留签名密钥。非演示模式不创建账号或题目。

升级前旧题的 created_by 应全部为 1。若报告异常创建者或 teacher01 编号冲突，停止并先人工核对归属。升级后用 teacher01 登录，逐条核对旧题编号、内容、审核状态与数量。重启不会重置已有账号密码、停用状态、凭证版本或转班结果。

回退前停止写入并另存最新库。无新增业务数据时执行 `.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini downgrade 0001_questions`，这会删除账号、班级和相关触发器，保留题目。配套恢复旧版应用。如有新增账号、题目或归属变更，先单独保留并核对迁移增量，再恢复备份，避免丢失归属。

## 隔离验证

在根目录执行以下命令。测试夹具先将应用和 Alembic 的共用引擎指向项目 `.venv/tmp` 内独立文件，再执行迁移。不要直接对开发库执行回退测试。

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend/tests/test_migration.py
```

## 接口

`POST /api/auth/login` 接收 JSON 对象，字段为字符串 `username` 和 `password`。成功返回 200，`data` 包含 `access_token`、`refresh_token` 和 `user`（id、name、role）。账号不存在、密码错或停用均返回 401，响应为 `{"success":false,"data":null,"error":"未授权"}`。

业务请求使用 `Authorization: Bearer <access_token>`，访问凭证有效期 15 分钟。仅 `POST /api/auth/refresh` 使用 `Authorization: Bearer <refresh_token>`，无需请求体。成功返回 200，`data` 仅有新的 `access_token` 和最新 `user`，原刷新凭证的 7 天期限不延长。停用账号会撤销所有设备的已有凭证，恢复后须重新登录。

`GET /api/classes` 返回任教班级数组，每项含 id、name、teacher_id。老师无班时返回空数组，管理员可查全部，学生返回 403。

`GET /api/questions` 成功时，响应头 `X-ChemAI-User` 包含当前用户的 JSON 对象（id、name、role），用于在重载或重新查询时同步姓名和操作入口。响应体的 data 仍为题目数组，权限由后端按数据库中的身份判断。

`PUT /api/questions/{question_id}` 用建题表单替换题目内容，`PATCH` 同一路径可只提交部分字段，例如 `{"content":"新的题干"}`。仅允许修改 content、type、options、answer、analysis、difficulty，按更新后的完整题目校验。成功返回 200 和原编号的题目。学生及非创建老师返回 403，管理员可跨创建者编辑。已通过的题不能修改（409），题目不存在返回 404，空对象、非法字段或答案与选项不匹配返回 422。
