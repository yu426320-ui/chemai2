# agent-chat Specification

## Purpose

让学生与老师在同一页面向化学助教发起独立的文字提问，逐段阅读回答，并在网络中断时保留已收到的内容。没有模型密钥时也能离线验证完整交互。

## Requirements

### Requirement: 选择模型
系统 SHALL 支持服务端切换假模型和 OpenAI 兼容模型，前端使用相同协议。

#### Scenario: 离线运行
- **WHEN** 显式开启假模型或未配置密钥
- **THEN** 不访问外部服务，分多段返回可重复且标明模拟的回答

#### Scenario: 使用真实模型
- **WHEN** 假模型关闭且模型配置完整
- **THEN** 使用配置的地址、模型名和密钥请求流式生成，失败时不得以模拟回答冒充成功

### Requirement: 访问和输入校验
系统 SHALL 仅允许持有效 Bearer 访问凭证的学生和老师向 `POST /api/chat` 提交仅含非空字符串 `message` 的 JSON 对象。

#### Scenario: 拒绝未授权请求
- **WHEN** 凭证无效或当前用户是管理员
- **THEN** 分别返回 401 或 403，使用三字段 JSON 失败响应，不调用模型

#### Scenario: 拒绝无效输入
- **WHEN** 学生提交空白消息、缺少 message 或附加历史消息字段
- **THEN** 返回 422，success 为 false、data 为 null、error 为非空说明，不开始流

### Requirement: 增量传输
系统 SHALL 以 200 和 text/event-stream 逐段发送正文，每个业务事件的 data 行仅含 success、data、error 三个顶层字段。

#### Scenario: 正常完成
- **WHEN** 模型分段生成有效回答
- **THEN** 每段可见正文立即发为 text，载荷为 `{"success":true,"data":{"text":"片段"},"error":null}`，最后仅发一次 done，载荷为 `{"success":true,"data":{},"error":null}`，不发送参数、工具原始结果或内部元数据

#### Scenario: 等待生成
- **WHEN** 流已建立且连续 15 秒没有正文
- **THEN** 响应带有 `Cache-Control: no-cache` 和 `X-Accel-Buffering: no`，等待期间每 15 秒发送 SSE 注释心跳，不产生气泡

#### Scenario: 上游失败
- **WHEN** 开流后模型异常、真实模型缺少正常结束标记（包括提前断流、长度限制或内容过滤），或未生成任何有效正文
- **THEN** 连接可写时发送一次失败 done，success 为 false、data 为 null、error 为不含密钥和上游原文的非空提示，随后关闭流

### Requirement: 共用对话页
页面 SHALL 在 `/student/chat` 为学生和老师提供消息列表、输入框和发送操作，加载本人历史，提供历史入口。

#### Scenario: 发送和阅读
- **WHEN** 学生或老师从导航进入页面并提交有效问题
- **THEN** 立即显示问题并禁用输入和重复发送，正文按顺序追加到同一回答，成功结束后恢复输入

#### Scenario: 流式排版
- **WHEN** 回答包含 Markdown 标题、加粗、列表、表格、化学式或代码
- **THEN** 生成期间逐段渲染格式和化学式，保留代码原文，不执行原始 HTML 或加载外部图片

#### Scenario: 失败与重试
- **WHEN** 请求失败、收到失败 done 或未收到 done 就断流
- **THEN** 保留已收到的文字，显示错误并恢复输入，手动重试只重发该问题，重新生成的回答不拼接到残文后

#### Scenario: 离开页面
- **WHEN** 刷新、离开页面或切换账号
- **THEN** 取消进行中的请求，清空本地状态，重新进入只恢复当前身份可见的消息，忽略旧请求回调

### Requirement: 多轮存档与压缩
系统 SHALL 按当前角色及用户编号持久化独立对话，保持同一学生一条线，按需重新查询学情。

#### Scenario: 接续追问
- **WHEN** 学生关闭页面、服务重启后再次追问上次讨论的知识点
- **THEN** 助教能接续本人话题，涉及分数和弱项时查询最新数据，其他账号无法取得该上下文

#### Scenario: 压缩阈值
- **WHEN** 可见问答消息累计到 30 条后再增加一条
- **THEN** 30 条时不压缩，31 条时将早期 11 条并入摘要，最近 20 条原样保留，原文历史仍可读

### Requirement: 本人历史查询
系统 SHALL 提供 GET /api/chat/history，仅允许已登录学生和老师读取自己当前权限范围内的问答，响应只有 success、data、error 三字段。

#### Scenario: 读取历史
- **WHEN** 当前用户查看历史
- **THEN** 200 的 data 按时间正序列出 role 为 user 或 assistant 的 content 文本，无记录为 []，不含系统提示、摘要、工具参数和结果
- **AND** 已接收的问题可恢复，失败残文不作为完整回答保存

#### Scenario: 访问隔离
- **WHEN** 凭证无效、管理员访问或客户端指定他人线程
- **THEN** 分别返回 401、403、422，data 为空值且 error 非空，不泄露消息

### Requirement: 工具调用提示
系统 SHALL 对每次实际调用先发送 tool 事件，全部 tool 先于第一段 text，页面仅显示浅色提示。

#### Scenario: 连续查询
- **WHEN** 先找知识点再搜题
- **THEN** 按顺序发送两次 tool，成功信封内 data 只有稳定工具名 name 和提示 text，随后逐段正文和唯一 done
- **AND** 纯知识回答无需工具时直接发送 text，摘要和工具参数分片不进入正文

#### Scenario: 历史入口
- **WHEN** 用户进入对话页或点击历史按钮
- **THEN** 按顺序展示本人问答，不重复追加，空记录显示空对话，读取失败可重试
