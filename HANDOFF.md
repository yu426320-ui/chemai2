# ChemAI2 交接 · 当前第 03 章

## Working on: 第 03 章身份认证与权限隔离验收收尾

### Summary

2026-12-14，`D:\Desktop\chemAI2`，分支 `ch03-auth`，HEAD 与 `ch02-ok` 同为 `68bf568`。**add-auth-isolation 已完成 20/20，下一步是补齐本轮 /qa 报告。** OpenSpec 返回 `all_done`，严格校验通过，尚未归档。用户要求保留工作区，修复也不提交。当前改动均未暂存，未合并、打标签或推送。

新窗口可直接发送以下内容。

> 读取根目录 HANDOFF.md 最新交接，接着完成第 03 章 /qa 收尾。先用现有截图和记录补齐报告，分别说明自动化结果、讲义 ③ 的两项差异及仍待处理的审查发现。不要重做 OpenSpec 任务，不扩展编辑功能，不碰开发库，不提交或归档。

### Decisions Made

- 以 [AGENTS.md](AGENTS.md)、[已批准方案](docs/designs/ch03-auth-isolation.md)、[OpenSpec 任务](openspec/changes/add-auth-isolation/tasks.md) 和 [后端说明](backend/README.md) 为准。题目只开放列表和创建。老师查本人创建的题，管理员查全部，学生只读已通过题的五个公开字段。服务端填写创建人。
- 保留 0001 和旧题。0002 增加账号、班级及触发器，原创建者 1 对应 teacher01。停用时递增 auth_version，恢复启用后旧访问、刷新凭证仍失效。每次请求回查当前账号。访问有效期 15 分钟，刷新有效期 7 天，不续期。
- 登录状态保存在同标签页。业务请求遇到 401 时共用一次刷新，最多重试一次。403 不刷新。题目列表通过 `X-ChemAI-User` 响应头同步最新姓名和角色，保持原响应结构。身份变更在下次成功查询时反映到界面。

### Remaining Work

1. Open. 补齐 [本轮 QA 报告](.gstack/qa-reports/run-20261214T100009Z/qa-report-localhost-2026-12-14.md)。浏览器复测已结束，报告目前只有计划，项目级结果副本尚未生成。先核对下方证据，记录修复前后结果和工具限制。保留原始记录，不重置探索计时。(target state checked)
2. Open. 记录两项已复现、尚未修复的数据库问题。已有任教班级的老师改成管理员后，班级仍引用该账号，当前触发器只检查班级写入。演示班级改名后再次补种会按原班名新增一班。涉及 `backend/migrations/versions/0002_auth.py` 和 `backend/app/main.py` 的 `seed_demo`。若后续处理，先补回归，注意 `test_refresh` 当前使用有任教班级的账号切换角色。(code read)
3. Open. 单列原有脚本问题和测试维护建议。第 02 章检查分支会读取开发库，勿用作本章验收。多份后端测试的登录辅助函数有重复，尚未合并。(path read)

### Notes

**已执行的验收**

- 本轮交接重新核对了 `openspec instructions apply --change add-auth-isolation --json` 与 `openspec validate add-auth-isolation --strict`。下列测试和浏览器结果来自交接前的实际运行。
- 修复前 `bash scripts/check.sh 03` 通过 62 项。新增 [5 项浏览器回归](backend/tests/test_question_page_regression_1.py) 后，最终 **67 passed in 81.07s**。前端 `npm run lint`、`npm run build` 和 `git diff --check` 通过。Vite 仍有约 1058 kB 的大包警告。
- [讲义 ③ 实测报告](.gstack/qa-reports/run-20261213T233717Z/qa-report-mixed-chemAI2-2026-12-14.md) 按讲义原文 **4/6 通过**（第 2、3、5、6 条）。第 1 条老师可新建，尚无编辑按钮。第 4 条学生对已有题发送 PATCH、PUT 均得 404，数据不变，未验证到预期 403。学生建题确实返回 403。编辑按批准范围留到第 04 章。
- [设计 §6.2](docs/设计/01-数据与权限.md) 对照复核选跑 9 项测试通过。[auth.py](backend/app/auth.py) 的 `require_owner`（只改自己建的）、`require_self`（只看自己的）有函数测试，当前没有对应改单题或按学生查答卷、答案的 HTTP 拦截点。`require_class` 也只做了函数测试，实际班级列表由 [GET /api/classes](backend/app/main.py) 调用 `visible_classes` 过滤。§6.5 前四条是函数级验证，匿名和伪造凭证两条走真实 HTTP。

**本轮 /qa 证据**

[验收目录](.gstack/qa-reports/run-20261214T100009Z/) 有 23 份 exploration 记录和 37 张截图。以下四项已修复并复测，截图均在该目录的 `screenshots/` 中。

| 场景 | 复测结果 | 修复前 → 修复后 |
| --- | --- | --- |
| 从根路径进入 | 登录后进入题库，保留 /about | home.jpg → home-4.jpg |
| 管理员改为学生 | 重载后姓名、题目范围和按钮同步，建题遇 403 时关闭弹窗并重新查列表 | role.jpg → role-4.jpg |
| 登录服务模拟 500 | 提示服务暂不可用，401 仍提示未授权 | failure.jpg → failure-4.jpg |
| 学生空列表 | 430px 窄屏可见原因与刷新按钮 | empty.jpg → empty-4.jpg |

另见 `teacher-2.jpg`（建题持久化）、`student-2.jpg`（只读）、`disabled.jpg`（停用后列表 401、刷新一次 401、回登录）。[evidence.json](.gstack/qa-reports/run-20261214T100009Z/evidence.json) 无结构化证据行，工具结论为 `inconclusive`。90 分仅为基线，最终评分未出。浏览器工具将 `.gstack/` 加入本地 Git 忽略规则，两轮报告仍在磁盘，勿删除或强制暂存。

**复查环境**

- 使用项目根目录 `.venv\Scripts\python.exe` 和该解释器的 `-m pip`。测试用项目内独立迁移的临时库，临时目录为 `.venv/tmp`，禁止测试读写开发库 `chemai.db`。本轮 localhost:5173 和 :8000 测试服务均已停止，临时复测脚本在 `.venv/tmp/ch03-qa-live/flow.py`。
- PowerShell 默认 bash 指向不可用的 WSL。需要重跑时在根目录执行 `& 'C:\Git\bin\bash.exe' scripts/check.sh 03`。查看改动要同时看 `git diff ch02-ok` 和 `git ls-files --others --exclude-standard`，只比较分支提交会漏掉全部本章实现。
- 课程参考 `D:\Desktop\AI coding简化版v2\03-身份认证与权限隔离.md`。下方第 02 章记录只供追溯。

---

# 历史记录 · 第 02 章 数据持久化与后端接口（已过时，仅供追溯）

更新于 2026-12-12。项目根目录为 `D:\Desktop\chemAI2`。

**接手位置：第 02 章第 2 步已完成，下一步是第 3 步实施。** 用户已在两轮 `/grill-me` 中接受全部 14 项建议。接到实施指令后直接按下文执行，无需重新访谈。当前仅完成第 01 章静态页面和第 02 章准备工作，后端、持久化、前端接口接入均待开发。

## 工作约束

- 先读根目录 [AGENTS.md](AGENTS.md) 的后端开发契约。旧版《34-API设计》中的响应格式与本次约定冲突时，以契约为准。
- 所有新增文件都放在项目根目录内，含日志、缓存、测试临时库和临时文件。可使用 `.venv/tmp/`，并将子进程的 `TEMP`、`TMP`、`TMPDIR` 指向该目录的绝对路径。课程资料、`docs/` 和 `DESIGN.md` 只读。
- 所有 Python 命令使用已有的 `.venv\Scripts\python.exe`，pip 一律用该解释器的 `-m pip`。从其他目录执行时用绝对路径。系统 Python 是 3.14，禁止使用。新增依赖写入根目录 `requirements.txt`。
- 只在用户明确要求时提交、打标签或推送。保留现有未提交工作。
- 课程依据为 `D:\Desktop\AI coding简化版v2\02-数据持久化与后端接口.md`，脚本模板位于课程目录的 `scripts/`。本章走轻流程。设计参考 [题目字段 §4.1](docs/设计/02-题库与考试.md)、[数据与权限](docs/设计/01-数据与权限.md)、[页面与选型](docs/设计/05-页面与选型.md)。

## 已核对的本地状态

| 项目 | 交接时的状态 |
| --- | --- |
| Git | `main`，HEAD 为 `3073822 feat(ui): 题库页静态版`，本地标签 `ch01-ok`。本次未推送。 |
| 待提交文件 | `AGENTS.md` 增加契约，`HANDOFF.md` 更新交接，`scripts/doctor.sh` 和 `scripts/check.sh` 尚未跟踪。暂存区为空。 |
| 前端 | Vite 8、React 19、TypeScript、antd 6 默认主题、`react-router`。交接时 5173 端口有进程监听，启动前复查，避免重复占用。 |
| 题库 | [QuestionBank.tsx](frontend/src/pages/teacher/QuestionBank.tsx) 在 `/teacher/questions` 展示三条硬编码题目。新建 Modal 提交只关闭，编辑按钮尚未接入。第 02 章要实现新建保存，编辑留到第 04 章。 |
| 环境 | Node 24.21.0、Git 2.55.0、项目 Python 3.12.15。Git Bash 位于 `C:\Git\bin\bash.exe`。前端依赖已装。 |
| 后端 | 尚无 `backend/`、`requirements.txt`、`chemai.db` 和 `scripts/dev.sh`。8000 端口未监听。 |
| 检查脚本 | [doctor.sh](scripts/doctor.sh) 和 [check.sh](scripts/check.sh) 均指向项目虚拟环境。保留第 02–15 章全部分支。隔离样例验证过脚本成功及失败路径。此前临时包位于 `.venv/tmp/ch02-probe-packages/`，不应作为项目依赖使用。 |

**本次复跑结果**：`bash scripts/doctor.sh` 环境和前端依赖通过，因缺少依赖清单、数据库及后端而失败。`bash scripts/check.sh 02` 全量测试无法进入 `backend/`，健康检查连接 8000 失败。第 02 章尚未通过验收。第 01 章的 [浏览器记录](.gstack/qa-reports/handoff-20261212/qa-report-localhost-2026-12-12.md) 仅覆盖静态原型。

## 已确认的开发方案

### 存储和接口

使用 FastAPI、Pydantic、SQLAlchemy、Alembic、SQLite、Uvicorn，测试用 pytest 和 HTTPX。后端入口为 `backend/app/main.py` 中的 `app`，与体检脚本的 `app.main:app` 对齐。应用和迁移从代码文件位置解析相同的项目根路径。执行 Alembic 初始迁移创建根目录 `chemai.db` 的结构，禁止在应用启动时自动建表。

| 接口 | 成功响应中的 data |
| --- | --- |
| `GET /api/health` | HTTP 200，`{"status":"ok"}` |
| `GET /api/questions` | 全部题目数组，按 `created_at DESC, id DESC` 排列，空库返回 `[]`。本章不筛选、不分页。 |
| `POST /api/questions` | 已持久化的完整题目，含生成的 ID。允许内容重复。 |

所有响应仅含 `success`、`data`、`error` 三个顶层字段，保留对应 HTTP 状态码。成功时 `success=true`、`error=null`。失败时 `success=false`、`data=null`、`error` 为非空字符串。验证错误、路由错误和服务异常同样处理。

单表 `questions` 共十个字段。前六项由前端提交，前后端均校验。后四项由服务端生成。

| 字段 | 约定 |
| --- | --- |
| `content` | 题干，必填，拒绝全空白 |
| `type` | `single` 单选、`multiple` 多选、`blank` 填空 |
| `options` | JSON 字符串数组，只存内容。选项从 A 连续编号，字母由前端生成。选择题至少两项，填空固定为 `[]`。 |
| `answer` | 单选一个有效字母。多选至少两个不同的有效字母，规范化为大写升序连写，如 `C,A` 或 `ac` 存为 `AC`。填空必填，保留原文。 |
| `analysis` | 解析可空 |
| `difficulty` | 整数 1、2、3 |
| `id` | 自增整数主键 |
| `review_status` | `draft` 草稿、`pending` 待复核、`approved` 已通过。新题默认草稿。 |
| `created_by` | 后端集中指定教师 ID 1，第 03 章接入登录身份 |
| `created_at` | 服务端记录创建时间 |

每次启动仅在题库为空时一次性插入以下三题，解析均为空。非空时即使只有一条也不补种。

| 题干 | 题型 | 选项（按顺序） | 答案 | 难度 | 状态 |
| --- | --- | --- | --- | --- | --- |
| 下列物质中属于电解质的是 | 单选 | NaCl、蔗糖、CO2 | A | 2 | 已通过 |
| 配平：Fe + O2 → Fe3O4 | 填空 | 无 | 3Fe + 2O2 → Fe3O4 | 2 | 草稿 |
| 关于氧化还原反应，下列说法正确的是 | 多选 | 氧化剂得电子、还原剂失电子、化合价不变 | AB | 3 | 待复核 |

### 前端行为

- 保留当前布局、默认主题及中文状态标签。通过 Vite 将相对路径 `/api` 代理到 `http://127.0.0.1:8000`，移除静态列表，展示加载、空、正常、失败可重试四种状态。
- 选择填空时隐藏选项并提交空数组。提交期间禁用按钮。保存失败保留弹窗及输入，成功后关闭、清空并重新请求列表，新题显示在首行。
- 若保存已成功但列表刷新失败，提示“题目已保存，列表刷新失败”，重试只重新获取列表，避免重复建题。
- 登录、权限隔离留给第 03 章，编辑、删除、审核留给第 04 章。本章不扩展其他页面。

## 实施顺序与验收

1. 创建根目录依赖清单和后端目录，使用项目解释器安装依赖。配置 Alembic 并执行初始迁移，随后实现三个接口、统一异常处理及空库种子逻辑。
2. 在 `backend/tests/` 建立独立测试夹具。每个测试在项目内创建临时 SQLite 库，迁移、应用启动及请求共用该测试库。禁止测试读写开发库。单独控制空列表场景的种子初始化。
3. 覆盖健康检查、空列表、首次和重复启动、三种题型创建、非法输入拒绝入库、错误信封、排序、重启持久化及不同启动目录。由测试外的验收步骤核对运行前后开发库题目数一致。
4. 接入前端并新增 `scripts/dev.sh`，一键启动前后端，Ctrl+C 仅结束本次启动的服务。复查 5173 和 8000 占用。保留现有检查脚本中的后续章节分支。
5. 在项目根目录用 Git Bash 运行以下命令。保持第一个终端运行，在另一个终端执行检查，两个脚本均应返回 0。

```bash
# 终端一，待 dev.sh 实现后运行
bash scripts/dev.sh

# 终端二
bash scripts/doctor.sh
bash scripts/check.sh 02
```

6. 在 `frontend/` 运行 `npm run lint` 和 `npm run build`。浏览器打开 [题库页](http://localhost:5173/teacher/questions)，核实接口取数、实际建题、刷新和重启。用独立验收库验证修改题干后页面跟随变化。只有种子题时重启两次仍为 3 条；新建 1 条后刷新并重启两次仍为 4 条。
7. 验收完成后报告实测结果，等用户安排审查和提交。课程建议的后续提交信息为 `feat(api): 题库存储与读写`，标签为 `ch02-ok`，两者均未执行。
