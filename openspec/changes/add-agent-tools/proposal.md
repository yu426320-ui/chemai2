## Why

当前助教只回答单轮问题，无法核实学情或接续追问。学生需要基于真实错题和弱项得到帮助，老师需要在同一页查询任教班级。

## What Changes

- **BREAKING** 取消单轮隔离，服务端按身份存档并压缩上下文，提供本人历史查询和页面入口。
- 单智能体按角色调用十个工具，每次请求限制循环。仅学生明确要求加复习时可写本人任务。
- 保留原提问格式、离线模拟和流式正文，增加先于正文的工具提示，隐藏内部参数和结果。

## Capabilities

### New Capabilities

- `agent-tools`：工具选择、角色授权、查询范围和有界执行。

### Modified Capabilities

- `agent-chat`：多轮存档、历史读取、压缩、流式工具事件及共用对话页。
- `spaced-review`：学生通过对话手动加入复习的去重和排期规则。

## Impact

涉及 backend/app 的聊天、业务查询与排期、SQLite 存档迁移、frontend/src 的流解析及 Chat 页面、后端和浏览器测试。新增 GET /api/chat/history，POST /api/chat 增加 tool 事件。所有新增依赖写入根目录 requirements.txt。
