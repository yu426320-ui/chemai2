# Design

## Context

见 proposal.md 和《03-复习与报告》§4.1、§4.2、§4.5。主规格 exam-workflow 尚保留交卷不判分的旧流程。已完成未归档的 add-exam-grading 和 backend/app/exams.py 已将收卷、判分拆成两个事务。以该变更为前置，先归档判分变更再归档本变更。当前数据库已有 attempts、attempt_answers，缺少复习、练习和知识点关联。ExamResult.tsx 已有考试错题视图。

## Goals / Non-Goals

- 保持判分可恢复，队列与成绩一致，学生不能替他人提交或自评。
- 只新增统计所需的数据来源，不构建报告快照、定时任务、练习流程或知识点管理后台。

## Decisions

1. **队列与历史分开**。在 database.py 和 Alembic 中增加 review_tasks，主键 id，外键 student_id、question_id 联合唯一，存 level、due_at、last_answer、last_correct、review_count。约束 0 至 4 级必须有到期时间，5 级必须为空。按学生、到期时间索引。考试错题继续从已判分答卷查询，避免出队影响历史。
2. **在判分事务内入队**。submit_attempt 取同一 UTC 时间作为 graded_at 和入队基准。grade_answers 完成后用当前连接读取该卷错误行，交给复习模块按唯一键插入或重置，更新上次答案和对错，保留计数。事务后异步写入会导致有成绩却无任务。入队异常沿用原有 500 与无请求体重判流程。
3. **按日查询，按时刻排期**。沿用 SQLite 的 UTC 存储约定。默认以 UTC+8 次日零点转换为 UTC 作排他上界，避免漏掉今天稍晚到期的题。GET /api/reviews/due 显式选择公开字段。POST /api/reviews/{task_id}/answer 在写事务内先查归属，任务不存在返回 404。复用 grading.correct，保存前取上次答案，写入新答案、对错、次数和新排期，返回 200。按设计第五节，同日主动重答在队题也有效，因此到期只限制列表。出队后拒绝向该任务提交。非在队错题通过 POST /api/wrong-questions/{question_id}/answer 单独重做，写入 review_retries。答题反馈读取最近作答，错题列表读取最近错答，两者共用错答排序规则。单独重做不改变任务和弱项。
4. **合并逐次作答**。新增 knowledge_points(id, name)、question_knowledge_points(question_id, knowledge_point_id) 联合主键关联表、practice_records(id, student_id, question_id, is_correct)，各引用列设外键，练习允许重复。GET /api/reports/weak-points 对本人 graded 逐题结果与本人练习做 UNION ALL，再关联当前知识点，按点计数，仅保留作答至少两次且至少错一次的知识点。返回 knowledge_point_id、name、answer_count、wrong_count、error_rate（0 至 1 实数）。只在前端格式化百分比。按编号打破平局，避免同率时第三名漂移。实时查询可反映关联变动。
5. **学生页面**。在 App.tsx 增加学生导航、路由和登录返回路径。复习页按需加载今日到期和全部错题，后者合并考试、练习和复习，支持来源和在队筛选。考试结果页保留原有查询及返回路径。作答态仅显示一道题，反馈态展示两次答案及解析。弱项在列表页独立请求，避免任一查询失败阻塞另一项。所有新接口沿用 student 身份依赖与统一响应。

## Risks / Trade-offs

- 同日主动重答与网络重发难以区分 → 提交时禁用按钮，结果未知时重新查询，不自动重发。
- 教师编辑知识点时每行一个，提交替换整组，空白清除，省略字段则保留。练习仍无录入页面。验收在独立临时库中准备真实关联和练习样例。
- 历史考试未产生任务 → 默认从上线后成功判分开始入队，不批量回填旧错题。历史已判分答案仍参与弱项统计并保留在全部错题中。

## Migration Plan

备份后用根目录虚拟环境运行 Alembic 升级，先部署依赖新表的后端，再发布页面。验证旧考试可查、新错题可入队。回滚先退前后端并保留新增表，如需降级数据库，先导出新增记录，再按外键依赖逆序删除新增表，保留原考试数据。
