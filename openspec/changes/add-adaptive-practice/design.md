# Design

## Context

《复习与报告》§4.3 和《页面与选型》约定单题练习。现有 database.py 已定义 practice_records，部分旧记录缺少作答时间，尚无难度列。reviews.py 的 weak_points 已合并考试和练习，复习通过 grading.correct 判分。前端 App.tsx 已有学生路由和复习页。

## Goals / Non-Goals

**Goals:**

按学生隔离记录，在换设备后恢复调档进度。保留旧统计与现有 API 契约。

**Non-Goals:**

不扩展对话题单、练习历史页、复习调度或弱项排名规则。

## Decisions

### 记录与调档

在 practice_records 增加可空 difficulty，非空时限制为 1 至 3。旧数据保留空值，避免用当前题目难度伪造历史。新记录由服务端写入实际题目档位和 UTC 时间。按本人 answered_at、id 升序回放正误，空时间排最早，同时间按 id 定序。近期窗口取相反顺序，先截取记录再去重题号。

从目标 2 档和零连对开始，跨知识点每两对升一档、每错降一档，两种情况均清零并限制档位。包括旧记录和冷启动作答。完整回放只读取正误，避免维护额外计数器或误用最近 20 条推断进度。放宽时实际题目档位只用于展示和留档，调档仍基于目标，例如目标 2 时临时出 1 档，首次答对后目标仍为 2。

### 选题

提取 reviews.py 的弱项查询供现有接口与练习共用。按排名逐点选，优先保证最弱点有题可练。对每点先限定 approved，依次尝试「20 条排除且匹配目标」「20 条排除不限档」「10、5、0 条排除不限档」，同轮随机一题。所有点都没有题才返回空态。无弱项时范围改为全库，首轮目标固定为 2，其余顺序相同。弱项查询失败应返回错误，不能当作空榜。

### 接口与页面

- GET /api/practice/next 成功时 data 包含 question、cold_start、message。question 只含 id、content、type、options、difficulty，空态用 null。没有作答时不创建记录。
- POST /api/practice/answer 只接收 question_id、answer。在同一事务中读取已通过题、调用 grading.correct、插入记录，成功 data 返回 answer、is_correct、correct_answer、analysis。学生身份取自现有 student 依赖。沿用三字段响应及统一异常处理。
- 在 App.tsx 加学生导航、登录返回路径与路由守卫。练习页复用 request、Chemistry、AnswerField。加载、待答、提交中、反馈、空态分开显示，提交时锁定按钮，反馈后由学生主动换题。

## Risks / Trade-offs

- 排名第一的弱项可能持续有题，其他弱项练得少。先遵循排名，答题后重新计算弱项。
- 仅校验已通过题号，不保存发题会话。允许重复练同一道题，页面防连点，网络结果不明时不自动重发作答。
- 回放成本随个人记录数增长。仅查询本人必要列，暂不引入缓存。

## Migration Plan

先在项目内独立临时 SQLite 库验证空库升级、旧记录升级与降级，再按迁移、后端、前端的顺序发布。回滚先撤页面与新接口，再降级移除难度列，保留原作答数据，已记录的档位将丢失。
