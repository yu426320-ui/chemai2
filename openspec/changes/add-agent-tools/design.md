# Design

## Context

见 proposal.md。现有 chat.py 负责鉴权、心跳与结束事件，chat_model.py 提供模拟和真实流，前端 chat.ts 只处理 text、done。原 agent-chat 的单轮隔离和离页清空与目标冲突。设计依据为《04-Agent》§4.1–4.4、§4.7 和《05-页面与选型》§4.1 页面 9。

## Goals / Non-Goals

保留只传 message 的请求、现有角色边界和离线体验。范围限于对话页及工具，不扩展考试判分、班级作业、练习页跳转、场景入口、向量检索或评测平台。

## Decisions

1. **运行时**。沿用已锁定的 LangChain、LangGraph、langchain-openai。用 create_agent 组装一个智能体，按身份与范围、普通对话人设、四条红线、输出要求拼提示。工具类型标注生成参数，描述写明使用时机、结果、下一步和禁用场景。中间件按角色裁剪，执行前再次授权。服务端从当前凭证注入用户、角色和任教范围，禁止从模型取得身份。模拟模型也能按固定用例发起工具调用，走同一执行链，无需联网。
2. **循环预算**。用内置循环替代自建状态机。每次流调用显式传 recursion_limit=8，另按请求限制模型调用总数至 8，含生成摘要的调用。图步数会计入工具节点，可能更早停止。用持续请求工具的假模型验证两种计数和失败结束事件。
3. **复用业务查询**。抽取路由里的查询供两端共用，避免内部 HTTP 和直接透传路由响应。工具仅取允许字段。按 D3 B，列表默认 5 条、最多 20 条，专用数量沿用工具规格。每次提问的全部工具结果按送入模型的 UTF-8 序列化字节累计，最多 32 KiB（32768 字节），包含省略标记。并行及连续调用共享本次预算。按完整字段或记录裁剪，保留有效结构并明确提示省略，禁止直接截断字节。验收覆盖中文长题、恰好到限、多次及并行累计超限、下一次提问重置。

| 工具 | 复用点及差异 |
|---|---|
| 搜题 | main.list_questions 的可见性和 practice.choose 的知识点关联，严格筛选已通过题，避免随机降级 |
| 找知识点、看知识地图 | knowledge.tree，补名称和别名匹配，投影相邻节点 |
| 看学生画像、看到期复习 | reports.student_report、reviews.ranked_points、due、due_cutoff，沿用北京时间 |
| 讲错题、看考试结果 | exams.visible_attempts、wrong_questions、question_results、attempt_result，校验已判分和归属。老师保留本人发布且当前任教限制 |
| 布置练习 | reviews.ranked_points、practice.progress、choose，按 next_question 的冷启动规则批量去重 |
| 看班级概况 | auth.require_class、reports.class_report、reviews.point_counts，仅取人数与知识点分布 |
| 加复习 | schedule.next_due 和学生题目唯一键，事务内冲突时只提前日期，避免 enqueue_mistakes 的重置语义 |

4. **手动复习**。默认已出队保持完成，因为 5 级必须无到期日。新任务无历史作答时以 NULL 表示未知，迁移放宽 last_answer、last_correct 的非空限制，复习反馈区分未记录和空答案。保留原考试入队事务。
5. **持久化**。根目录 requirements.txt 增加与现有锁定版本兼容的 langgraph-checkpoint-sqlite 和直接使用的异步 SQLite 依赖。使用异步 SQLite Checkpointer，共用 database 的数据库路径，生命周期内管理连接。Alembic 预建匹配选定版本的存档表。按角色和用户编号派生 thread_id，学生跨入口共用，老师按本人独立分线。对话线程内串行执行，防止并发覆盖。
6. **原文与上下文**。另用按线程和顺序索引的消息表保存可见原文，避免从内部检查点重建历史。接收时保存提问，成功完成后保存回答。仅已完成轮次进入后续上下文，断流恢复时弃用未完成的工具链。按用户和助教可见消息计数，超过 30 条将旧摘要和早期原文合并为新摘要，保留最新 20 条。工具调用与结果仅在当轮成对使用。历史接口只读原文。任教范围变化时隔离旧授权范围的教师上下文与历史，防止重放越权数据。
7. **流与页面**。保留 fetch、心跳、取消和重试。按工具开始事件发送固定名称及提示，过滤参数、工具结果、摘要和中间推理。对可能混合正文和工具调用的模型，区分决策和最终输出阶段，最终阶段关闭工具并逐段流出，计入同一预算。页面进入时加载本人历史，提供历史按钮，切换账号丢弃旧响应。

## Risks / Trade-offs

- [SQLite 并发写] → D4 A 保留同一 chemai.db，检查点和原文存档使用独立于业务的连接与短事务。只在存档连接设置 busy_timeout=250（毫秒），每次写入遇忙最多等锁 250 毫秒，不叠加应用层重试。该值不限制整轮耗时，也不限制存档持锁时间。模型生成、网络发送和等待工具时不持有写事务。业务连接配置不变。存档超时回滚本次存档事务，沿用失败响应，不重放工具，不撤销已提交的复习任务，不把残文当完整回答。
- [旧历史误作当前事实] → 涉及学情必须重新查询，工具失败给短提示，禁止用历史数字补齐。
- [上游中断] → 只展示已收到的片段，失败不记录为完整回答，已成功加入的任务重试不重复。

## Migration Plan

在根目录 .venv 安装并检查依赖，先在项目内临时 SQLite 库验证 Alembic 空库升级及已有复习数据升级，再部署后端和页面。原单轮会话无存档可回填。回退时切回旧应用，保留新增表及可空字段，恢复旧约束前先备份并处理无作答记录，禁止伪造答案。

## Engineering review — add-agent-tools

### Scope Challenge

feature answers: 保留全部功能，无删减。structure: D2 B（用户回复 b）。accepted scope: agent_tools.py 管工具权限、字段和长度，agent.py 管组装、循环和压缩，chat_history.py 管存档及历史，chat.py 保持 HTTP/SSE。pending remedies: 四项技术审查不因 D2 获批。scope accepted as-is。范围问题未发现。按 tasks.md 估计涉及至少 8 个文件。以本地 main 6e13512 为基线，远端 main 无法取得。

### Architecture

静态审查，尚无工具实现。原拆分将压缩与智能体分开，D2 B 让调用预算与压缩共享一个所有者。让每个路由分别筛选会分散权限判断。共用业务查询负责数据归属，工具层负责字段和输出。角色列表和执行校验使用同一份工具定义。检查点和可见消息的恢复以成功完成的轮次为准，避免两套状态各自续写。

1. [CRITICAL] (confidence: 10/10) backend/app/exams.py:251 — question_results 只拼查询，含标准答案，不含身份条件。现有路由在 267 行先校验。落实原规格时按 visible_attempts 与 graded 在查询中过滤，讲错题另限本人错答。验证 A 猜 B 的答卷号、同题不同学生、历史换号都无泄露。用户已要求本人隔离，未发现现有路由越权。
2. [CRITICAL] (confidence: 10/10) backend/app/schemas.py:17 — 条数上限无法限制长文本，见 R1。
3. [INFORMATIONAL] (confidence: 9/10) design.md:12 — 保留图步数和模型请求双上限，摘要与最终回答共用预算。验证并行工具、超限和唯一失败 done，不把图步数当模型次数。
4. [INFORMATIONAL] (confidence: 9/10) backend/app/exams.py:55 — BEGIN IMMEDIATE 与存档争写。单线程串行无法保护不同用户，存档故障或中途断流时可能已提交加复习。共库故障处理仍待审，未实测竞争。

## Decision ledger

### R1: 每次提问的工具结果总量

Finding: 2, CRITICAL, 10/10, backend/app/schemas.py:17, Codex
Plan baseline: specs/agent-tools/spec.md:19 默认 5 条、最多 20 条，无累计字节上限。
Runtime evidence: content、options、analysis 无长度上限，工具尚未实现。
Comparison grid:

| 选择 | 当前 | A | B |
|---|---|---|---|
| R1 每次提问全部工具结果的 UTF-8 序列化总量 | 未规定 | 16 KiB，含截断标记 | 32 KiB，含截断标记 |
| 超限处理与验证 | 未规定 | 保持有效结构，提示省略，测试中文长题及并行累计 | 同 A |
| 模块、权限、条数、循环 | D2 B、原规格 | 不变 | 不变 |
| 共库故障处理 | 待审 | 待审 | 待审 |

Question D3:
D3 — 每次提问最多给模型多少工具结果？
Project/branch/task: chemAI2 / ch12-agent-tools / add-agent-tools
ELI10: 一道题的题干就可能很长。多次调用还会叠加，按条数限制仍可能挤掉追问所需的上下文。
Stakes if we pick wrong: 太小会省略有用细节，太大则增加输入成本和超长风险。
Recommendation: A，因为多数工具只需短摘要，先限制累计体积更稳妥。
Note: options differ in kind, not coverage — no completeness score.
Pros / cons:
Header: 工具结果总量
Options:
A) 16 KiB (recommended)
限制更紧，连续查询时给历史和回答留出更多空间。长题可能较早省略，维护一个共享计数器。预计人工半天，CC+gstack 约 20 分钟。
B) 32 KiB
保留更多长题解析和逐题结果，减少追问。允许的输入体积翻倍，维护方式相同。预计人工半天，CC+gstack 约 20 分钟。
Net: 两项均按单次提问累计，保留有效结构并标明省略，包含中文长题和并行累计测试。
State: approved
Actual answer: D3 B（用户回复 b）
Accepted scope: 单次提问全部工具结果累计 32 KiB，按 UTF-8 序列化后计数，包含省略标记。保持有效结构，覆盖中文长题及并行累计测试。条数规则不变，共库策略待审。
History: 初始状态 pending，未作答，未批准。D3 B 确定预算，数值未经负载实测。

### R2: 共库时存档等写锁的策略

Finding: 4, INFORMATIONAL, 9/10, backend/app/exams.py:55、400–421，Codex。独立连接仍共用 SQLite 写锁。按对话串行不能消除跨用户争用。
Plan baseline: design.md 的持久化与风险段规定共用 chemai.db，模型等待期间不占业务写事务，未指定存档争锁策略。
Runtime evidence: backend/app/database.py:10–19 仅显式开启外键。backend/tests/test_reports.py:148 的 WAL 是测试设置。收卷和判分分两次提交，第二次失败可保留原答。backend/app/chat.py:25–39 现有流只处理生成失败。未运行尚未实现的存档并发测试。
Comparison grid:

| 选择 | 当前 | A | B |
|---|---|---|---|
| 存档连接每次写入遇忙的等待策略 | 未规定 | 最多等 250 ms | 不等待，遇忙立即失败 |
| 固定边界 | D2 B、D3 B、现有权限与循环 | 三模块，32 KiB，身份与双上限不变 | 同 A |
| 业务事务 | 原设计单库 | 保留 chemai.db、独立短事务，不改业务连接，不重放工具 | 同 A |
| 验证 | 尚未实测 | 临时库双连接，短锁可恢复、持续锁失败、释放后可写 | 临时库双连接，遇锁失败、释放后可写 |
| 存档失败反馈 | 现有失败协议 | 不报存档成功，不撤销已提交业务操作 | 同 A |

Question D4:
D4 — 聊天存档遇到数据库写锁时，要不要短暂等待？
Project/branch/task: chemAI2 / ch12-agent-tools / add-agent-tools
ELI10: 交卷、判分和保存聊天共用一个数据库。同一时间只有一个写入者。存档碰上判分时，可以短暂等锁，也可以立即提示保存失败。
Stakes if we pick wrong: 等太久会拖慢聊天，完全不等会让短暂冲突也导致保存失败。
Recommendation: A，给短事务留出完成时间，同时限制单次存档写入的等锁时间。
Note: options differ in kind, not coverage — no completeness score.
Pros / cons:
Header: 存档等锁
Options:
A) 等 250 ms (recommended)
仅存档连接每次写入最多等锁 250 毫秒，短锁释放后可继续，持续占锁则失败。维护一个等待参数，多次写入的等待可能累加。预计人工半天，CC+gstack 约 20 分钟。
B) 立即失败
存档连接遇忙不等待，失败反馈更快，策略简单。短暂冲突也会中断存档，用户更可能需要重试。预计人工半天，CC+gstack 约 20 分钟。
Net: 保留单库和独立短事务，不改业务连接，不重放工具。两种方案均用临时库双连接验证失败与恢复。
State: approved
Actual answer: D4 A（用户回复 a）
Accepted scope: 同库独立短事务，仅存档连接每次写入遇忙最多等锁 250 毫秒，业务连接不变。失败不得报成功、重放工具或撤销已提交的业务写入。项目内迁移临时库双连接验证短锁恢复、持续锁失败及释放后可写。保留 D2 B、D3 B 和原有权限及循环约束。
History: 原为 pending，未作答，未批准。D4 A 选定 250 毫秒，尚未实测。

Approval readiness: PASS — D2 B 三模块，R1 D3 B 32768 字节，R2 D4 A 250 毫秒。本人数据隔离来自用户明确要求，循环沿用原设计第 2 条。无待定工程选择。

## Code Quality

未发现独立于上述四项的新问题。工具注册与执行共用角色定义。查询阶段先限制可见行、投影和数量，再按实际序列化结果计算累计长度。禁止把完整路由响应传给模型后才裁剪。存档错误与业务提交分开处理，禁止用重跑整轮恢复一次存档失败。

## Tests

以下为计划覆盖。现有 test_chat.py:95 覆盖入口鉴权，不能证明工具内部隔离。test_exams.py:185 的双连接同步方式可复用。新增验证并入 T1–T4，无额外独立决策。

```text
POST /api/chat
  +-- identity --> allowed tools --> scoped query [T1]
  |                  +-- result bytes --> shared cap [T2]
  +-- summary --> model <--> tools --> final --> done [T3]
  +-- checkpoint / visible text --> SQLite [T4]
        +-- busy --> rollback archive only --> failed done
        +-- saved --> GET /api/chat/history [T1,T4]
```

## Affected Pages/Routes
- /student/chat、POST /api/chat、GET /api/chat/history。学生和老师分别验证，管理员不得访问。仅使用项目内执行迁移的临时库，模型调用使用离线可控替身。

## Key Interactions to Verify
- T1 [CRITICAL] 扩展 test_chat.py API 集成测试。学生甲与乙答过同一题，甲提交乙的答卷号、伪造身份或追问历史时，查询结果、工具上下文和流均不含乙的答案、分数或记录存在性提示。甲可讲解本人的已判错题。老师仍须本人发布且当前任教。扩展 test_chat_page.py 的切号测试，防止旧响应回填。
- T2 扩展 test_chat.py 工具单测。授权列表默认 5、最多 20。构造长中文、转义字符、空结果、连续及并行工具，检查传入模型的最终结果 UTF-8 字节总数。32768 字节可完整保留，超出则保留有效结构与省略标记且合计不超限。下次提问从零开始。
- T3 扩展 test_chat.py 模拟模型集成测试。分别触发直答、连续调用、并行工具、压缩后追问及持续请求工具。核对图限制为 8，含摘要及最终回答的模型调用合计不超过 8，耗尽仅一次失败 done，前端恢复输入。核对成功场景 tool 在 text 前且参数不可见。

## Edge Cases
- T4 [CRITICAL] 扩展 test_chat.py 存档集成测试，沿用 test_exams.py 的独立连接同步方法。读回存档连接 busy_timeout=250，业务连接设置前后一致。短锁及时释放时保存成功，持续锁使存档失败，释放后下一次可写。不要仅用秒表判断。反向验证模型暂停时另一连接可以交卷和判分。

## Critical Paths
- T4 让加复习提交后存档失败，检查无自动重放、任务仅一条且等级和到期日正确，已保存问题可恢复，残文不进入下一轮。开流后连接可写时仅一次失败 done，页面保留已收到的文字并恢复输入。

## Tests to Retire
无。仅更新旧单轮隔离预期，保留认证、流式排版、心跳、断流和重试断言。

## Pending Decisions
无。以上均为待实施的断言，未运行。

## Performance

无新增独立发现。#2 限制模型收到的数据量，无法限制数据库全量读取，尤其注意 reports.py:118 的知识点列表与 exams.py:251 的答案字段。#3 图按执行步推进，并行节点可能在同一步，8 步不保证有 8 次模型调用机会。#4 同库仍然只能串行写，250 毫秒是 SQLite 忙处理器的累计等待配置，调度可令实际耗时略超，不能保证交卷延迟。多次写入可累计等待。未做负载测试。

依据见 [SQLite busy timeout](https://www.sqlite.org/c3ref/busy_timeout.html)、[WAL 并发](https://www.sqlite.org/wal.html)、[LangGraph 图执行](https://docs.langchain.com/oss/python/langgraph/graph-api)。

## NOT in scope

不拆业务库，不调整交卷事务，不引入新的队列或评测平台。本轮仅审查四项工程边界，未编辑业务代码、依赖、主规格或执行测试。

## What already exists

复用 backend/app/auth.py:107 的本人校验、exams.py:240 的答卷范围、reviews.py:111 的前三弱项、chat.py:25 的结束事件及现有重试界面。现有路由不能直接充当模型工具。开发库和测试库路径继续由既有逻辑决定。

## Failure modes

| 场景 | 处理及可见结果 | 验证 |
|---|---|---|
| 他人答卷号或旧账号历史 | 拒绝越权，返回不泄露数据的说明 | T1 |
| 长解析或并行查询超限 | 保留完整结构，提示有省略 | T2 |
| 工具反复调用 | 禁止第九次模型调用，终止并恢复输入 | T3 |
| 存档遇锁，复习已提交 | 保存失败可见，复习仍有效，不自动重放 | T4 |

## Implementation Tasks

按现有测试夹具可用估算，包含实现和对应断言，不含全量测试等待。对应 openspec 任务 2.1–2.4、3.1–3.4、4.1–4.2、5.1。

- [ ] **T1 (P1, human: ~4h / CC: ~20min)** — 个人数据 — 把答卷和错题查询限定到授权范围
  - Surfaced by: Architecture — 权限 #1
  - Files: backend/app/agent_tools.py、backend/app/exams.py、backend/tests/test_chat.py、backend/tests/test_chat_page.py
  - Verify: 按 Tests 的 T1 断言执行对应测试，根目录使用 .\.venv\Scripts\python.exe -m pytest backend/tests/test_chat.py backend/tests/test_chat_page.py -q。
- [ ] **T2 (P1, human: ~4h / CC: ~20min)** — 结果长度 — 按请求共享 32 KiB 结果预算
  - Surfaced by: Architecture — 长度 #2，D3 B
  - Files: backend/app/agent_tools.py、backend/tests/test_chat.py
  - Verify: 按 Tests 的 T2 断言执行对应测试，根目录使用 .\.venv\Scripts\python.exe -m pytest backend/tests/test_chat.py -q。
- [ ] **T3 (P1, human: ~4h / CC: ~20min)** — 循环 — 验证图步数与模型调用双上限
  - Surfaced by: Architecture — 循环 #3
  - Files: backend/app/agent.py、backend/tests/test_chat.py
  - Verify: 按 Tests 的 T3 断言执行对应测试，根目录使用 .\.venv\Scripts\python.exe -m pytest backend/tests/test_chat.py -q。
- [ ] **T4 (P1, human: ~4h / CC: ~20min)** — 存档 — 隔离存档连接并处理争锁与部分成功
  - Surfaced by: Architecture — 共库 #4，D4 A
  - Files: backend/app/chat_history.py、backend/app/chat.py、backend/tests/test_chat.py
  - Verify: 按 Tests 的 T4 断言执行对应测试，根目录使用 .\.venv\Scripts\python.exe -m pytest backend/tests/test_chat.py -q。

## Worktree parallelization

| Step | Modules touched | Depends on |
|---|---|---|
| A：T1 后 T2 | 工具及业务查询 | 已有业务服务 |
| B：T4 | 存档、流 | 依赖与临时库迁移 |
| C：T3 联调 | 智能体与聊天 | A、B |

A、B 可并行设计，合并后进行 C。共享 test_chat.py 的编辑串行合并，最后全量回归。

## Completion summary

Scope Challenge 保留范围。PLAN_REALITY 基础检查 7/7，未验证前提 0，远端 main 不可用，仅核对本地基线 6e13512。架构 4 项，代码质量、测试、性能各 0 项额外发现，测试图已生成。4 组验收待实施。无新增 TODO、无未覆盖且静默的关键失败、无待决事项。Outside Voice 不可用，当前为 Codex 主会话，无 Claude Plan 回退工具。两条并行路径，一条串行联调。Lake Score N/A。仅静态审查。

## Suppressed findings

无。

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| CEO Review | /plan-ceo-review | 范围 | 0 | 未运行 | — |
| Outside Review | Codex | 独立复核 | 0 | unavailable | 同宿主，无 Plan 回退 |
| Eng Review | /plan-eng-review | 架构及测试 | 1 | issues_open | 4 项已落实到计划，待实施验证 |
| Design Review | /plan-design-review | 界面 | 0 | 未运行 | — |
| DX Review | /plan-devex-review | 开发体验 | 0 | 未运行 | — |

**OUTSIDE COVERAGE:** Codex plan-review unavailable，未取得外部意见。
**VERDICT:** ENG CLEAR for planning。四项均有处置方案，未验证实际运行效果。

NO UNRESOLVED DECISIONS
