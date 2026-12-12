# 本地工单

规格和工单使用本地 Markdown。

- 每项功能使用一个 `.scratch/<feature-slug>/` 目录。
- 规格放在 `.scratch/<feature-slug>/spec.md`。
- 每张工单单独写入 `.scratch/<feature-slug>/issues/<NN>-<slug>.md`，编号从 `01` 开始。
- 在工单开头用 `Status:` 记录 [分流状态](triage-labels.md)，将讨论追加到末尾的 `## Comments` 小节。

发布规格或工单时，在对应目录创建文件。读取工单时，使用用户提供的路径或文件编号。

## Wayfinder

- 规划地图写入 `.scratch/<effort>/map.md`，记录笔记、已做的决策和待解问题。
- 每个问题使用一张独立工单。用 `Type:` 标记 `research`、`prototype`、`grilling` 或 `task`，用 `Blocked by:` 记录依赖的工单编号。
- 从已解除依赖且尚未被认领的工单中选择编号最小的一张，开始工作前写入 `Status: claimed`。
- 解决后追加 `## Answer`，将状态改为 `Status: resolved`，并把结论摘要和工单链接写入规划地图。
