# Design

## Context

依据《03-复习与报告》§4.5–4.6 和《05-页面与选型》§4.1 页面 4、8。现有 reviews.ranked_points 在分组后过滤全对项并截取前三。attempts 保存发布班级，practice_records 仅记录学生。App.tsx 已有按角色导航和懒加载页面，前端尚未安装 Recharts。

## Goals / Non-Goals

**Goals**

两次独立的只读查询各自返回一页需要的数据。服务端负责鉴权、统计和时间边界，页面负责选择、展示和下钻。

**Non-Goals**

不新增快照、排名、导出或 AI 解读，不修改判分、复习、原弱项接口或数据库结构。

## Decisions

1. 在 backend/app 新增报告路由并接入 main.py。沿用 get_current_user、require_class 和 visible_classes，先校验班级再在限定班级内查卷。老师下钻按学生当前班级校验后读取个人汇总，不开放原始答案。现有判分详情和错题动作还检查发布人，保持原规则。新报告按任教关系授权，避免漏掉同班由他人发布的考试。
2. 学生动作 GET /api/reports/student?student_id=… 复用弱项筛选前的分组，保留 UNION ALL，分别计算掌握度和前三。has_data 表示有无合格掌握度样本，另用 has_records 表示是否有已判分考试、练习或在队任务。只有后者为假才显示整页空态。recent_scores 用 graded_at、id 双降序取五条再反转。due_review_count 沿用北京时间次日零点之前且 due_at 非空的条件。
3. 班级动作 GET /api/reports/class?class_id=…&paper_id=… 返回考试选项、选中考试、考试次数、提交汇总与名单、逐题统计、知识点分布和当前学生表。缺 class_id 或参数类型错误返回 422。按 attempts.class_id 和 paper_id 分组，按最近发布时间、卷号倒序选默认考试。无考试返回空选项、空明细和未选中状态。先按状态计人数，再按卷内题序关联已判结果，避免多题重复计人。submitted 和 graded 都算已交，只有 graded 进入答题统计。
4. 班级知识点分布汇总所有有作答的点，不截取前三。练习缺少发布班级，排除练习保证转班后历史稳定。学生表从当前班名单关联本班最近一次已判分记录，按该卷题目计算错题数，避免多知识点重复计错。无成绩时按提交状态区分未作答、作答中和待判分。转出学生保留历史提交状态，移除个人下钻入口。
5. 在 App.tsx 接入两页。老师经 GET /api/classes 选择班级，切班清空旧卷并忽略过时响应。下钻到 /student/report?student_id=…，刷新时重新授权。用 Recharts 的 ResponsiveContainer、LineChart 和 BarChart 展示分数、逐题正确率和知识点错误率。比率由服务端返回 0 到 1 的值，掌握度和分数为 0 到 100，显示时才舍入。单点趋势显示圆点，图旁保留可读数值，无分母显示“暂无判分结果”。

## Risks / Trade-offs

- 多表连接放大计数 → 单独聚合提交、题目与知识点，用跨班同卷和多标签用例校验。
- 实时汇总增加读取成本 → 按班级或学生限定范围，批量读取学生表，避免逐人请求。
- 图表增加首屏资源 → 随报告页面懒加载，构建后验证窄屏和空态。

## Migration Plan

更新 frontend/package.json 和 package-lock.json，先部署两个后端查询再发布页面。回滚时先撤页面与依赖，再撤路由，无数据迁移。
