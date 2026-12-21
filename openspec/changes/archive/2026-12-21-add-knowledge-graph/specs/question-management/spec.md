# Spec Delta

## ADDED Requirements

### Requirement: 题库按正式知识点编号归类
系统 SHALL 在教师和管理员题库表单提供已有知识点多选，用 knowledge_point_ids 数组读写关联，移除 knowledge_point 文本字段和按名称建点行为。继续执行题目归属、审核锁定与学生可见字段限制。

#### Scenario: 多选建题和回填
- **WHEN** 老师选择两个已有节点创建题目并重新打开编辑
- **THEN** 建题、列表、编辑和审核成功响应中的题目按编号升序返回去重后的 knowledge_point_ids，表单按编号回填名称，未归类返回空数组
- **AND** 学生列表仍只含 id、content、type、options、difficulty

#### Scenario: 替换或清除归类
- **WHEN** 建题时省略编号，或对可编辑题以 PUT 或 PATCH 省略编号、显式提交编号数组或提交空数组
- **THEN** 新题默认无关联，编辑省略保留原关联，显式提交替换整组，空数组清除全部关联
- **AND** 新增关联权重默认为 1.0，编辑时仍选中的原关联保留原权重

#### Scenario: 旧客户端或过期选择
- **WHEN** 有权用户对可写题提交旧字段、格式非法的编号或已被合并的编号
- **THEN** 返回 422，不写入题目或关联，不自动创建知识点，表单保留输入并允许重新选择
