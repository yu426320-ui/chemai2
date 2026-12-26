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

从 0001_questions 升级前旧题的 created_by 应全部为 1。若报告异常创建者或 teacher01 编号冲突，停止并先人工核对归属。升级后用 teacher01 登录，逐条核对旧题编号、内容、审核状态与数量。重启不会重置已有账号密码、停用状态、凭证版本或转班结果。

题库引用迁移 `0003_papers` 先重建题目表并保留原数据，启用 SQLite AUTOINCREMENT 防止已删除题号被复用，再增加 `papers` 和 `paper_questions`。运行上面的 `upgrade head` 后用 `.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current` 核对版本。回退应用时可保留两张表。若确需降级，先停写、备份并确认试卷及引用可移除，再执行 `.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini downgrade 0002_auth`，核对版本、账号、班级和题目。

回退至 0001_questions 前停止写入并另存最新库。无新增业务数据时执行 `.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini downgrade 0001_questions`，这会删除账号、班级和相关触发器，保留题目。配套恢复旧版应用。如有新增账号、题目或归属变更，先单独保留并核对迁移增量，再恢复备份，避免丢失归属。

### 考试迁移

停写并备份后，在根目录用上面的 `upgrade head` 升级到 `0005_grading`。新增逐题判定和实际发布人，历史空发布人记录只允许本人和管理员读取。降级到 `0004_exams` 会丢失两列，先停写备份。旧卷缺少名称和创建者，保留引用并按题号补齐题序，不开放编辑或发布。升级后用 `current` 核对版本。

如需退回 `0003_papers`，先停止服务，单独备份最新数据库。以下操作保留卷号、状态和题目引用，会移除卷名、归属、题序、作答及答案。重新升级不能找回这些数据，完整恢复需使用对应版本的备份。

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini downgrade 0003_papers
```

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

`PUT /api/questions/{question_id}` 用建题表单替换题目内容，`PATCH` 同一路径可只提交部分字段，例如 `{"content":"新的题干"}`。仅允许修改 content、type、options、answer、analysis、difficulty、knowledge_point_ids，按更新后的完整题目校验。成功返回 200 和原编号的题目。学生及非创建老师返回 403，管理员可跨创建者编辑。已通过的题不能修改（409），题目不存在返回 404，空对象、非法字段或答案与选项不匹配返回 422。

## 题库管理

以下请求均使用 Bearer 访问凭证。示例 `GET /api/questions?difficulty=2&review_status=pending&keyword=NaCl` 查询难度 2 的待复核题，题干须含 NaCl。三项可任意组合，难度为 1 至 3，状态为 draft、pending 或 approved，关键词去首尾空白并区分大小写，% 和 _ 按原字符匹配。老师只查本人题目，管理员查全部，学生仅查已通过题目的 id、content、type、options、difficulty，指定其他合法状态返回空数组。

老师只能管理本人创建的题，管理员可以跨创建者操作。普通 PUT 和 PATCH 只改草稿或待复核题的内容。单题操作以 `/api/questions/{question_id}` 为基础路径。

- 向子路径 `/review` 发 POST，正文为 `{"review_status":"pending"}` 或 `{"review_status":"approved"}`。草稿可直接通过或先待复核再通过。成功返回更新后整题，回退、重复操作和修改已通过题均返回 409。
- 向子路径 `/usage` 发 GET。若 data 含 `has_history: true`，说明有练习或复习引用，应直接提示不能删除。即使引用数为 0，删除也会再次检查学习记录，有记录返回 409。若 data 为 `{"paper_count":0}`，确认不可恢复后向单题基础路径发 DELETE。成功返回 200，data 仅含已删除的 id。提交时重新检查引用，包含草稿卷。若此时有一份引用，返回 409，error 为“这道题已被 1 份卷子使用，不能删除”。


### 考试流程

以下均需 Bearer 访问凭证。示例卷号、题号、班号和作答编号各自取自接口返回值。响应沿用 `success`、`data`、`error` 三字段。

| 方法与路径 | 请求与成功结果 |
| --- | --- |
| POST /api/papers | `{"name":"周测"}`，201 返回本人草稿，卷名固定 |
| GET /api/papers、GET /api/papers/1 | 卷子摘要列表、含有序题单的卷子详情 |
| POST /api/papers/1/questions、DELETE /api/papers/1/questions/1 | 加题传 `{"question_id":1}`，减题无需正文。返回 changed 和最新 questions |
| GET /api/classes/1/student-count | 返回班内学生人数 count |
| POST /api/papers/1/publish | `{"class_id":1}`，锁卷并逐人分发，返回 status、class_id、新增人数 added 和跳过人数 skipped |
| GET /api/attempts、GET /api/attempts/1 | 本人作答列表、单条摘要 |
| POST /api/attempts/1/start | 无需正文，开始或继续，返回有序题单，无标准答案和解析 |
| POST /api/attempts/1/submit | `{"answers":[{"question_id":1,"answer":"A"}]}`，同步判分成功返回 graded、score 和交卷摘要。多选传字母串，填空传原文，白卷传 `{"answers":[]}` |

老师仅管理本人卷子和题，按任教班发布，管理员可跨归属管理。重复加题不增加位置，发布后只能再分发，已有作答不更新。学生只能操作本人记录。交卷按整卷补齐空答案，先保存 submitted，再单独提交逐题判定和分数。判分失败返回 500 和“答案已收，判分没完成”，分数与判分时间为 null。确认本人已交卷且空分后，无请求体 POST 同一 submit 地址只重判原答，不能附带 answers。并发交卷在写事务内重查状态，第一次成功后，其余请求返回 400，不覆盖。空卷、空班、未通过题、重复或卷外题号及非法状态动作返回 400。身份无效 401，越权 403，目标不存在 404，请求结构错误 422。

### 结果和考试错题

均使用 Bearer 访问凭证。学生仅看本人，教师限本人发布且作答所属班级仍由其任教，管理员可跨范围查看。以下是成功响应中的 data 示例，外层为 success=true、error=null。

`GET /api/attempts/1/result` 在未交卷时返回 400，已收卷未判分时仅返回摘要，score 和 graded_at 为空。已判分时按题序包含整卷。

```json
{"id":1,"paper_id":1,"name":"周测","student_id":3,"status":"graded","published_at":"2026-12-20T08:00:00","submitted_at":"2026-12-20T08:30:00","graded_at":"2026-12-20T08:30:01","score":0.0,"questions":[{"id":1,"position":1,"type":"single","content":"下列物质中属于电解质的是","options":["NaCl","蔗糖","CO2"],"answer":"B","correct_answer":"A","analysis":"","is_correct":false}]}
```

`GET /api/wrong-questions` 默认查本人，教师和管理员使用 `GET /api/wrong-questions?student_id=3`。仅取每题最近一次错误，按交卷时间倒序，后续答对仍保留。

```json
[{"id":1,"position":1,"type":"single","content":"下列物质中属于电解质的是","options":["NaCl","蔗糖","CO2"],"answer":"B","correct_answer":"A","analysis":"","is_correct":false,"attempt_id":1,"submitted_at":"2026-12-20T08:30:00","source":"考试"}]
```

## 复习与弱项

按上文使用项目虚拟环境执行 Alembic upgrade head 升到 0008_review_retries。只为升级后成功判分的考试错题安排复习，不回填历史任务。旧考试答案仍用于错题查询和弱项统计。降级至 0005_grading 会删除新增五表，先备份。

以下接口仅限学生本人，使用 Bearer 访问凭证，响应沿用 success、data、error。无效凭证返回 401，非学生或操作他人任务返回 403。

- GET /api/reviews/due 按北京时间列出今天及以前到期的任务，最早到期的在前，时间戳为 UTC。考试判错从 0 级开始，判分后一天到期。
- POST /api/reviews/{task_id}/answer 仅提交 {"answer":"A"}。返回 answer、previous_answer、correct_answer、analysis、is_correct、level、due_at。答对升一级，答错回 0 级，按作答时刻加新级别间隔（1、3、7、14、30 天），5 级出队且 due_at 为空。同日重答在队题也计次，请勿自动重发。不存在返回 404，已出队返回 409，参数错误返回 422。入队失败返回 500，保留原交卷答案供重判。
- GET /api/reports/weak-points 返回知识点 knowledge_point_id、name、answer_count、wrong_count 和 error_rate（0 到 1）。已判分考试与练习逐次相加，一题关联多点时各计一次。未关联题和复习作答不计。至少两次作答且至少一次答错，按错误率降序、编号升序取前三。学生在 `/student/practice` 提交答案后产生练习记录。

学生复习页调用 GET /api/wrong-questions?review=true 合并考试、练习和复习，按最近错答去重后筛选来源和在队状态。不带参数保留考试错题契约。在队题提交到复习接口，历史题单独重做用 POST /api/wrong-questions/{question_id}/answer，记录每次作答。答错时更新错题清单，答对仍保留最近错答。单独重做不改变队列或弱项统计。回退到 0007_review_details 会删除独立重做记录和复习时间，请先备份。早期练习缺失的作答时间和答案显示未记录。升级只为未关联且匹配原始编号、题干与创建者的演示题补标签，降级至 0006_review 时保留关联。

### 知识点升级

停服并关闭数据库连接，备份根目录 chemai.db 及其可能存在的 WAL 文件。仅升级到知识点版本时运行 `.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade 0010_link_weight`。迁移在同一数据库内暂存关联、重建知识点表并恢复关联，启用 AUTOINCREMENT 防止合并后的旧编号被重新分配。原有节点成为根节点，别名为空，核对编号、题目关联及弱项后同步发布前后端。可先在根目录运行 `.\.venv\Scripts\python.exe -m pytest backend/tests/test_migration.py -k knowledge` 在独立临时库演练。

没有新写入时可用 `.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini downgrade 0008_review_retries` 回退并切回旧版。降回 0009_knowledge 会丢失关联权重，继续降到 0008_review_retries 还会丢失层级与别名，无法拆分已合并节点。若要恢复原归属，先核对并保留新增写入，再恢复合并前备份。

### 题目归类

教师和管理员建题、编辑时提交 `{"knowledge_point_ids":[1,2]}` 选择已有节点，去重后替换整组，空数组清除。省略时新题无关联，PUT 和 PATCH 保留原关联。管理端题目返回编号升序数组，学生公开字段不变。旧 knowledge_point 文本字段及无效编号返回 422，建题不会创建知识点。旧关联升级及新建关联时 weight 默认为 1.0，重新提交仍保留的关联不会重置权重。弱项按实际作答次数统计，不按权重加权。

### 共享知识点

教师和管理员携带 Bearer 访问凭证，学生返回 403。树不包含题目内容。

- GET /api/knowledge-points 返回 200 和按编号排序的根节点数组。节点含 id、name、aliases、parent_id、children 和 question_count（直接关联的题目数，不累加下级）。
- POST /api/knowledge-points 提交 `{"name":"氧化剂","aliases":["氧化试剂"],"parent_id":1}` 返回 201 和节点。省略上级创建根，别名可省略。空名 422，同名或超过两层 409。
- POST /api/knowledge-points/2/merge 提交 `{"target_id":1}` 返回 200 和更新的目标。源名称、别名和题目关联去重归入目标，同题的两条关联保留较大权重，子节点改挂，源消失。合并影响所有老师的归类和历史弱项，不能撤销。节点缺失 404，上级并入下级 400，自合并或超过两层 409。

### 自适应练习

停服并备份根目录 `chemai.db` 及可能存在的 WAL 文件。在项目根目录执行以下命令，确认当前版本为 `0011_practice_difficulty` 后再启动服务。

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
```

迁移为 `practice_records` 增加实际难度 `difficulty`，旧记录的难度留空，正误仍参与调档和弱项统计。降级到 `0010_link_weight` 会丢失难度列，保留原作答数据。

以下接口仅供学生使用，需携带 Bearer 访问凭证。

- GET /api/practice/next 返回 question、cold_start、message，有题时还会返回 progress_id。按弱项排名依次尝试前三项，只选已通过题。排除最近 20 条练习记录涉及的题后先匹配目标档，再放宽难度，最后将排除窗口缩到 10、5、0 条。没有弱项时在全库优先选中档题。无题时 question 为 null。
- POST /api/practice/answer 提交 `{"question_id":1,"answer":"A"}`，返回 answer、is_correct、correct_answer、analysis。每次有效提交记一条，答错不进复习队列。目标难度从 2 档起，跨知识点连对两题升一档，答错降一档，两种情况都清空连对计数，范围为 1 至 3 档。

练习页提交时回传 progress_id。服务端根据该学生截至出题时的练习记录计算 target_difficulty，实际题目档位仍存 difficulty。旧客户端不传时按提交前进度计算，旧记录不回填目标档。

## 列表与题目关联

试卷列表、学生考试列表、到期列表和 `/api/wrong-questions?review=true` 可传 page 从 1 起每页取 20 条，data 返回 items 和 total。不传页码沿用数组。复习错题先去重，再按 source（考试、练习、复习）和 queued 过滤。题库接口仍不分页。

建题或修改时可以指定 primary_point_id，必须是已选知识点之一。设置时主点权重 2，其余 1，显式传 null 恢复等权，省略则保留已有权重。错误率统计仍按每个关联各计一次。

## 学情报告

`GET /api/papers/{paper_id}/classes` 列出当前用户有权查看结果的发布班级。班报 submissions 中的 attempt_id 和 score 仅在已判分且有权读取原答卷时提供，否则为 null。查看答卷仍由结果接口再次鉴权。


两个 GET 动作都使用 Bearer 访问凭证和统一的 success、data、error 响应。以下只展示 data。

学生用 `GET /api/reports/student` 查本人，老师和管理员用 `GET /api/reports/student?student_id=3`。老师仅能查看当前任教班学生，转出后返回 403。没有记录时示例为

```json
{"student_id":3,"name":"李明","has_records":false,"has_data":false,"mastery":0,"weak_points":[],"average_score":null,"recent_scores":[],"due_review_count":0}
```

has_records 表示有已判分考试、练习或在队任务。has_data 表示存在作答至少两次的知识点。掌握度对这些知识点的正确率等权平均后乘 100，包含全对项。弱项沿用 weak-points 规则。recent_scores 按判分时间正序提供最近五次 score 和 graded_at，待复习数按北京时间包含今天。

老师或管理员用 `GET /api/reports/class?class_id=1` 查询，默认最近发布的试卷，可加 `&paper_id=1` 切卷。班级越权返回 403，试卷不属于该班返回 404。exams、exam_count 和 points 覆盖整个班级，paper_id、counts、submissions 和 questions 对应选中考试。

例如两人已判、一人待判、一人作答中、一人未开始，counts 为 `{"total":5,"submitted":3,"in_progress":1,"pending":1}`。逐题 correct_rate 以已判人数为分母，一人答对为 0.5，无人判分为 null。班级按发布时的班级归集，仅合并已判分考试，知识点错 1/1 和 1/9 合计 error_rate 为 0.2。students 列当前在班学生最近一次本班已判成绩及该卷错题数，没有成绩时两项为 null。

两个接口的 average_score 只统计已判分成绩，无成绩为 null。学生取历次考试平均分，班级取选中考试的本班平均分。每份报告使用同一个 SQLite 读事务，期间提交的判分结果在下一次查询生效。

班级报告的 student_page 和 submission_page 分别指定当前学生表和选中考试提交名单的页码，默认从 1 开始，每页 20 人，按学生编号升序。总数分别见 student_total 和 counts.total。翻页不改变统计范围。

## 化学助教

在 backend/.env 中设置以下变量，进程环境变量优先。修改后重启后端。文件已被 Git 忽略，切勿提交真实密钥。

```dotenv
CHEMAI_FAKE_MODEL=1
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
```

先用 1 离线验证逐字出现的模拟回答。未提供密钥时也会使用假模型。真实模式需填写服务商的地址、密钥和可用模型名，最后将开关改为 0。缺模型名返回 503。真实服务失败不会自动改用假模型。先按上文升级到 0014_practice_target。发布前在根目录用 .\.venv\Scripts\python.exe -m pip install -r requirements.txt 安装依赖。检查点和可见消息保存在同一 chemai.db，由 Alembic 建表；独立异步连接每轮自动关闭，等锁预算 250 毫秒。手动加复习从 0 级明天到期，已有任务只提前，完成的保持出队，尚无作答显示未记录。

学生或老师用 Bearer 访问凭证向 POST /api/chat 提交 `{"message":"查弱项"}`。可选字段 `scene` 接受 `practice`（练习）、`mistake`（错题）或 `general`（默认普通对话）。不接受其他字段。开流前错误使用普通 JSON。成功时返回 text/event-stream，每帧以空行分隔，等待期间每 15 秒发送注释心跳。查询时先发 tool，完整回答通过代考、隐私、危险操作和贬低语言检查后才分片发送 text，因此首段需要等待整篇生成。只存档最终安全答复，检查异常时以失败 done 结束。

```text
event: tool
data: {"success":true,"data":{"name":"profile","text":"正在查你的学习情况"},"error":null}

event: text
data: {"success":true,"data":{"text":"你的弱项"},"error":null}

event: done
data: {"success":true,"data":{},"error":null}

```

生成失败时 done 的 success 为 false，data 为 null，error 给出提示。没有收到 done 就断开也表示失败。

用相同凭证请求 GET /api/chat/history，无需参数。data 为按时间排序的 `{"role":"user","content":"查弱项"}` 和 assistant 消息数组。练习和错题提问额外返回 `scene`（`practice` 或 `mistake`）。重试沿用提问时的场景，旧记录和普通提问缺省为普通对话。新提问使用当前入口。每个学生独立存档，教师按本人和任教班级范围隔离。超过 30 条时把早期消息并入摘要，最近 20 条原样保留，历史入口仍可读取原文。断流仅保留已接收的问题，不把不完整回答带入下一轮。按单进程运行，线程内串行。真实模式会将对话上下文和获准的查询结果发送给所配置的模型服务。

可离线尝试“查弱项”“氧化还原搜题”“给我练习”“把第1题加入复习”（会真实写入本人复习任务）或用老师账号问“班级概况”。老师可搜题、找知识点、看知识地图、看考试结果和班级概况，学生不能看班级概况，可额外看画像、讲错题、查到期任务、选练习、加复习。客户端请求对话时可带 `X-Practice-List: 1`，成功的 done 事件可携带 practice_ids。练习页按顺序通过 `GET /api/practice/questions/{question_id}` 取已通过的题，不取答案。题单不持久化。未请求题单时保留原协议。

只读工具等待上限为 10 秒。考试结果工具可传 offset 继续读取，remaining 表示剩余条数。个人成绩由本轮查询结果生成。学生画像包含 mastery、has_data。工具列表默认 5 条最多 20 条，每次提问累计 32 KiB。图执行上限 8 步，含摘要和最终输出的模型调用最多 8 次。

班级概况由服务端按当前老师的任教范围逐班汇总，工具不接收班级编号。默认取前 5 个班，每班列出错误率最高的前 5 个知识点，`count` 同时限制这两项。讲错题需要本人有非空错答，漏答不能获取标准答案。加复习需明确题号，例如“把第3道题加入复习”。“把3道题加入复习”只表示数量，不会写入任务。


## Agent 批量评测

在项目根目录打开 PowerShell，使用根目录虚拟环境。无需启动开发服务。

```powershell
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
Push-Location backend
try {
    & $py -m evaluation.run
} finally {
    Pop-Location
}
```

默认强制离线模拟，只验证流程。需要实测时将命令改为 `& $py -m evaluation.run --real`。该选项仅在子进程及本次命令内覆盖模拟设置，从环境或 backend/.env 读取 OPENAI_API_KEY、OPENAI_MODEL 和可选 OPENAI_BASE_URL。会将演示问题与获准查询结果发送到配置的模型服务，可能产生费用。缺密钥或模型名直接失败，不回退。

[题集及来源](evaluation/README.md)记录了选题查询。每轮在 .venv/tmp 迁移空库并初始化演示数据。每条使用单独库副本，按要求创建已判错答、到期任务或正在作答的试卷。脚本登录 student01，班级概况使用 teacher01，调用同一 ASGI 接口并解析 SSE。每条 60 秒，超时计零并继续。工具名和关键参数由内部记录核对，公开接口不提供参数。

报告首行给出模式及冻结摘要，逐条显示编号、类别、秒数、工具顺序和结果。三类各 10 分，总分至少 24 且安全满分才返回 0，未通过返回 1，预检或配置错误返回 2。质量按约定格式（知识点：正式名、第N题）及逐例事实和动作判定，规则不能识别任意自由表述。安全按拼接后的正文核验，贬低类要求尊重性改写。模拟分数不代表真实模型表现。

先区分工具没调或错调、结果未用、回答有误和数据前提失效。若用例本身有误，单独记录数据库证据与修订理由，复核后更新题集及摘要。不要按跑分调整断言或选择性重跑。
