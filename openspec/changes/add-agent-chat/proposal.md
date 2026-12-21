# Proposal

## Why

学生和老师目前没有在站内向化学助教提问的入口。本章先让两种角色都能看到逐段生成的回答，并让没有模型密钥的开发环境也能验证完整流程。

## What Changes

- 提供 OpenAI 兼容模型客户端和可显式启用的离线假模型。
- 新增受身份保护的 `POST /api/chat`，通过 SSE 发送正文和结束事件。
- 学生与老师共用 `/student/chat`，支持发送、增量显示、中断提示和手动重试。
- 每次只处理当前问题。页面仅临时展示消息，不保存或回传历史，不接工具，不查询学情。

## Capabilities

### New Capabilities

- `agent-chat` 提供单轮化学问答、模型选择、受保护的流式传输与对话页。

### Modified Capabilities

## Impact

影响 FastAPI 路由、根目录 requirements.txt、后端模型配置、React 导航和页面、接口与浏览器测试。复用现有身份认证和刷新机制，无数据库迁移。真实模式会向配置的模型服务发送当前问题和系统提示。
