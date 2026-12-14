# data-access Specification

## Purpose

让题库、班级和学生数据只对有权访问的用户开放。明确单条资源越权时的拒绝结果和批量查询时的可见范围，使前端隐藏操作后，直接请求仍受同样的权限限制。

## Requirements

### Requirement: 业务请求必须有有效身份

系统 SHALL 通过 Authorization 请求头中的 Bearer 访问凭证识别当前启用的账号，按库中当前身份授权。所有 API 仅返回 success、data、error 三个顶层字段。成功时 success 为 true、error 为 null，失败时 success 为 false、data 为 null、error 为非空说明。

#### Scenario: 越权 5 无凭证
- **WHEN** 匿名请求 `GET /api/questions`
- **THEN** 返回 401，无题目数据

#### Scenario: 越权 6 伪造凭证
- **WHEN** 请求题目列表时使用签名被篡改的访问凭证
- **THEN** 返回 401，无题目数据

#### Scenario: 凭证过期、用途错误或账号失效
- **WHEN** 使用已过期的访问凭证、刷新凭证或已停用账号的访问凭证请求业务接口
- **THEN** 返回 401，不读取或更改业务数据

#### Scenario: 服务健康检查
- **WHEN** 匿名请求 `GET /api/health`
- **THEN** 返回 200，data 为 `{"status":"ok"}`

### Requirement: 教师只能更改自己创建的教学资源

系统 SHALL 对老师的题目和试卷变更检查实际创建者。管理员可以跨创建者操作，学生无权更改教师资源。题目只有草稿和待复核状态可编辑。

#### Scenario: 越权 1 老师修改同事的题
- **WHEN** 一位老师请求修改另一位老师创建的题目
- **THEN** 权限判断拒绝，状态为 403，提示“不是这道题的创建者”，题目保持原样

#### Scenario: 同一资源的允许情况
- **WHEN** 创建该题的老师或管理员接受归属检查
- **THEN** 通过归属检查，其他业务约束继续适用

#### Scenario: 学生直接修改老师的题
- **WHEN** 学生向 `/api/questions/{question_id}` 发送 PUT 或 PATCH 请求
- **THEN** 返回 403，题目保持原样，即使题目已通过也优先拒绝越权操作

#### Scenario: 保存题目
- **WHEN** 创建者或管理员在题库点击“编辑”，提交完整表单（PUT）或通过接口更新部分字段（PATCH）
- **THEN** 校验更新后的完整题目，成功返回 200 和更新后的题目，编号、创建者、创建时间和审核状态不变

#### Scenario: 已通过的题目
- **WHEN** 创建者或管理员查看已通过的题目
- **THEN** 不显示编辑入口，直接提交修改返回 409，题目保持原样

### Requirement: 学生只能读写本人数据

系统 SHALL 以资源实际所属学生为准，约束答卷、答案和复习记录的读写。学生不能用客户端指定的用户编号改变自己的身份。

#### Scenario: 越权 2 学生读他人答卷
- **WHEN** student01 请求读取属于 student02 的答卷
- **THEN** 权限判断拒绝，状态为 403，不返回答卷内容

#### Scenario: 越权 3 学生改他人答案
- **WHEN** student01 尝试写入 student02 的答案
- **THEN** 权限判断拒绝，状态为 403，原答案不变

#### Scenario: 本人操作
- **WHEN** 学生读写本人作答或复习记录
- **THEN** 通过本人归属检查

### Requirement: 教师只能访问任教班级

系统 SHALL 依据当前班主任关系限制单班访问和 `GET /api/classes` 的列表范围。老师可以带多个班，管理员可以访问全部班级。

#### Scenario: 越权 4 老师查看别班
- **WHEN** teacher01 尝试访问其他老师负责的班级
- **THEN** 单班权限判断拒绝，状态为 403，不返回班级数据

#### Scenario: 两位老师分别带班
- **WHEN** 测试库另有一位老师和一个班，teacher01 查询班级列表
- **THEN** 返回 200，数组只包含 teacher01 任教班的 id、name、teacher_id，无任教班时为 []

#### Scenario: 其他角色查班级列表
- **WHEN** 管理员和学生分别查询班级列表
- **THEN** 管理员得到全部班级，学生得到 403

### Requirement: 题目列表按身份限定范围

系统 SHALL 让 `GET /api/questions` 返回当前账号可见的全部题目，按创建时间和编号双降序排列，不分页，无可见题目返回空数组。

#### Scenario: 两位老师各有不同状态的题
- **WHEN** 老师、学生和管理员分别查询题库
- **THEN** 老师只得到自己创建的所有状态的题，学生只得到已通过题目的 id、content、type、options、difficulty，管理员得到全部题目
- **AND** 学生题库页面不显示新建或编辑操作，老师和管理员可见新建入口

### Requirement: 建题身份由服务端确定

系统 SHALL 仅允许老师和管理员通过 `POST /api/questions` 建题，新题归当前账号，保持原有题目内容校验。

#### Scenario: 授权建题
- **WHEN** 老师或管理员提交合法题目
- **THEN** 返回 201 和已持久化的草稿题，包含生成的 id 与本人 created_by，再查列表可见

#### Scenario: 学生绕过界面提交
- **WHEN** 学生直接发送合法建题请求
- **THEN** 返回 403 且题目数量不变

#### Scenario: 客户端伪报创建者
- **WHEN** 老师提交包含 created_by 的建题请求
- **THEN** 返回 422 且不写入题目
