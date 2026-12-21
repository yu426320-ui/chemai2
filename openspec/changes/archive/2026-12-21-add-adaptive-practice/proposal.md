# Proposal

## Why

学生已经能看到弱项，但还不能直接练习相关题目。按《复习与报告》§4.3 补齐从选题、作答到调整难度的流程，让题量较少或暂无弱项的学生也能继续练习。

## What Changes

- 从本人前三弱项的已通过题目中出一题，先排除近期练过的题，再匹配难度。题量不足时逐步放宽条件。
- 无弱项时优先随机出中档题，缺题时允许其他档位。
- 每次作答由服务端判分并记录实际难度。按学生跨知识点累计，连对两次升档并清零，答错降档并清零。
- 新增学生练习页，展示三格难度、当题反馈和下一题入口。

## Capabilities

### New Capabilities

- `adaptive-practice`：学生自适应选题、作答记录、难度变化与单题练习体验。

### Modified Capabilities

## Impact

通过 Alembic 扩展 SQLite 的 `practice_records`。后端新增 `GET /api/practice/next` 和 `POST /api/practice/answer`，前端新增 `/student/practice`。沿用弱项排名、考试判分和权限契约，练习错题不进复习队列。无需新增依赖。
