# Design

## Context

现有 FastAPI 的 `list_questions` 按当前身份限定行与字段，`edit_question` 已经在 SQLite 写事务中检查归属、状态和完整题目。前端 `QuestionBank.tsx` 为三种角色共用，建题和编辑共用 Modal。数据库迁移至 `0002_auth`，还没有试卷引用。动机见 [提案](proposal.md)。

## Goals / Non-Goals

**Goals**

让所有筛选共用现有授权查询，让编辑、审核、删除基于事务内最新题目判断，让引用保护可通过临时库上的真实关联验证。

**Non-Goals**

保留当前单体应用、身份刷新、无分页列表和题目格式。无需新权限体系、独立搜索服务、软删除或试卷业务接口。

## Decisions

### 1. 在授权查询上追加筛选

沿用 `GET /api/questions`。无参请求保留原排序、字段、空数组和 X-ChemAI-User 响应头。先按老师本人、管理员全部、学生仅 approved 建立查询，学生始终只选 id、content、type、options、difficulty。再用 AND 叠加可选条件，绝不让请求状态覆盖身份条件。仅在浏览器过滤无法约束直接调用。

采用 `difficulty`（整数 1 至 3）、`review_status`（三态枚举）、`keyword`。关键词去首尾空白，空串忽略，使用 SQLite 参数化 instr 对题干做区分大小写的字面子串匹配。这样化学式大小写得以保留，百分号和下划线也不会扩大匹配。排除答案和解析，防止从命中情况推断隐藏内容。

### 2. 审核与编辑各自校验

按本次确认，《题库与考试》§4.2 的本人审核规则适用于老师，管理员沿用 data-access 的跨创建者权限。复用 get_current_user、require_role 和 require_owner。新操作先验角色，再查题及归属，最后判断状态或引用。拒绝请求沿用现有异常处理和三字段响应。

保留 PUT、PATCH 和 QuestionCreate 的字段限制。新增 `POST /api/questions/{question_id}/review`，以仅含 review_status 的专用请求体表达目标。将 draft 允许的目标限定为 pending 和 approved，pending 只允许 approved，approved 无后继。三态以外为 422，已知但非法的转移为 409。与编辑一样，先 BEGIN IMMEDIATE，再读题、检查并仅更新状态，返回整题。将状态放进普通编辑表单会破坏现有保存契约。

### 3. 用实际关联保护删除

最小结构为 `papers(id, status)` 与 `paper_questions(paper_id, question_id)`。试卷状态非空，限定 draft 和 published。关联两列均非空，联合主键保证同一卷对同一题只计一次，两列分别外键指向试卷和题目，题目外键限制删除。现有连接已启用 SQLite 外键。与在题目上保存冗余计数相比，按关联计数可直接核对来源，无需维护计数同步。

点击删除时请求 `GET /api/questions/{question_id}/usage`，仅返回 data 中的 paper_count，按题号统计所有试卷，包含其他创建者的卷，不暴露卷名或编号。查询失败不弹确认。有引用直接展示份数，零引用才弹不可恢复提示。确认调用 `DELETE /api/questions/{question_id}`，在 BEGIN IMMEDIATE 事务内重新检查归属和引用数。有引用返回 409 并在 error 写明份数，零引用物理删除并以 200 返回 data 中的 id。预查只用于交互，直接调用和并发场景均受事务与外键保护。

### 4. 在现有题库页面统一刷新

按《页面与选型》§4.1 页面 1 和 §4.2 将共用表单放入 Ant Design Drawer，保留回填、答案校验与保存失败时的输入。老师和管理员看到五列表格，操作列按状态显示编辑、标待复核、通过，删除按钮对三态均可见。学生保留只读视图，只显示难度与关键词筛选。

沿用 apiFetch、AbortController 和现有重查机制。通过 URLSearchParams 编码已提交的条件，清空后省略参数。只接受最近查询结果。写入期间禁用重复提交，成功后按当前条件重查，失败重试只重发列表 GET。沿用角色变化时的身份同步，转为学生时清除旧管理视图与状态条件。

## Risks / Trade-offs

- 旧页面提交时题目已通过或已删除 → 展示 409 或 404 的原因并重查，不覆盖已通过内容。
- 浏览器测试目前仅转发 url.path → 同时转发原查询串，用匹配和不匹配题目验证筛选确实到达后端。
- 演示模式启动时会为空库重新填入示例题 → 删除持久性测试关闭演示初始化，保留原有演示行为。

## Migration Plan

1. 在项目内临时库验证空库升级及从 0002_auth 带旧题升级，核对题目、用户和班级不变。插入草稿卷、已发布卷与关联，验证外键及份数。
2. 上线前备份 SQLite 文件，先执行 Alembic 升级，再部署后端和前端。无需回填或伪造引用。
3. 回退时先停止新写入，回退前后端。新增表可保留。需要降级时先备份并核对引用数据，确认可移除后依次降级关联表和试卷表至 0002_auth。
