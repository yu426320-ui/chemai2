# AGENTS.md

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.

## 后端开发契约

后续实现、调用和测试 API 时遵守本节。与旧设计文档（包括《34-API设计》）冲突时，以本节为准。

| 接口 | 成功时的 `data` |
| --- | --- |
| `GET /api/health` | `{"status":"ok"}` |
| `POST /api/auth/login` | 提交 username 和 password，返回 access_token、refresh_token 和 user（id、name、role）。 |
| `POST /api/auth/refresh` | 用 Bearer 刷新凭证换取 access_token 和当前 user，原刷新期限不延长。 |
| `GET /api/classes` | 老师查任教班级，管理员查全部，学生 403。每项包含 id、name、teacher_id。 |
| `GET /api/questions` | 老师查本人创建的题，管理员查全部。学生仅查 approved，且仅返回 id、content、type、options、difficulty。按 created_at、id 双降序，不分页，无可见题目返回 `[]`。 |
| `POST /api/questions` | 仅老师和管理员可建题，201 返回含生成 id 的草稿，created_by 取当前用户编号，客户端提交该字段返回 422。 |
| `PUT /api/questions/{question_id}`、`PATCH /api/questions/{question_id}` | 老师改本人创建的题，管理员可跨创建者编辑。学生和非创建老师返回 403。已通过题禁止修改，返回 409。成功返回 200 和更新后的题目，保留编号、创建者、创建时间和审核状态。 |

健康检查公开。题目与班级接口要求 Bearer 访问凭证。访问和刷新均校验签名、用途、期限、启用状态与 auth_version，按库中当前身份授权。停用递增版本，重新启用不恢复旧凭证。无效身份返回 401，权限不足返回 403。环境与迁移步骤见 [后端说明](backend/README.md)。

题目接口当前提供列表、建题和编辑。所有 API 响应都必须包含且仅包含三个顶层字段 `success`、`data`、`error`，并使用相应的 HTTP 状态码。

- 成功时 `success` 为 `true`，`data` 按上表返回，`error` 为 `null`。
- 失败时 `success` 为 `false`，`data` 为 `null`，`error` 为非空错误说明字符串。请求校验失败、路由错误和服务端异常也使用此格式。

### 存储、迁移与测试

- 使用 SQLite，数据库文件为项目根目录下的 `chemai.db`。从代码文件位置定位项目根目录，应用和 Alembic 迁移共用路径解析逻辑，确保从不同目录启动时访问同一个文件。
- 用 Alembic 初始迁移从空库建立结构，后续结构变更也通过迁移执行。
- 测试使用项目目录内独立的临时数据库，在临时库上执行迁移，禁止读写开发库。验收覆盖空列表、建题后查询、失败响应格式和不同启动目录下的路径一致性。
- 项目内所有 Python 和 pip 命令都使用根目录的 `.venv`（Python 3.12）。在根目录执行 `.\.venv\Scripts\python.exe` 和 `.\.venv\Scripts\python.exe -m pip`，在其他目录使用该解释器的绝对路径。禁止使用系统 Python 或 pip。
- 新增运行、迁移和测试依赖均写入根目录的 `requirements.txt`，在该虚拟环境中安装和运行。

## Skill routing

When the user's request matches an available skill, invoke it via the Skill tool. When in doubt, invoke the skill.

Key routing rules:
- Product ideas/brainstorming → invoke /office-hours
- Strategy/scope → invoke /plan-ceo-review
- Architecture → invoke /plan-eng-review
- Design system/plan review → invoke /design-consultation or /plan-design-review
- Full review pipeline → invoke /autoplan
- Bugs/errors → invoke /investigate
- QA/testing site behavior → invoke /qa or /qa-only
- Code review/diff check → invoke /review
- Visual polish → invoke /design-review
- Ship/deploy/PR → invoke /ship or /land-and-deploy
- Save progress → invoke /context-save
- Resume context → invoke /context-restore
- Author a backlog-ready spec/issue → invoke /spec

## Agent skills

### Issue tracker

Read [the local issue tracker conventions](docs/agents/issue-tracker.md) before reading or writing specs and tickets under `.scratch/` with Matt Pocock's skills.

### Triage labels

Use [the project's triage labels](docs/agents/triage-labels.md) when setting a ticket's status.

### Domain docs

Read [the single-context domain conventions](docs/agents/domain.md) when discussing domain terminology or architecture decisions.

## graphify

- When the user invokes `/graphify`, follow the installed Graphify skill.
- When `graphify-out/graph.json` exists, run `graphify query "<question>"` before searching the repository for architecture or code relationships. Use `graphify path "<A>" "<B>"` to trace a relationship or `graphify explain "<concept>"` for a specific node.
- After changing code in a project with a graph, run `graphify update .` to refresh the code index.
