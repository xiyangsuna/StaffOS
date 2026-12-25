# agent-kernel
## ADDED Requirements
### Requirement: 上下文工程
系统 SHALL 按固定顺序组装上下文并隔离证据与指令，历史超限时压缩旧轮次。
#### Scenario: 历史超限压缩
- **WHEN** 会话历史超过上限
- **THEN** 旧轮次被摘要、最近轮次保留、授予边界不丢失
### Requirement: 员工记忆隔离
系统 SHALL 按员工隔离记忆，跨员工不可读。
#### Scenario: 跨员工读取
- **WHEN** 员工 B 读取员工 A 的记忆
- **THEN** 返回空且不泄露内容
### Requirement: 主循环事件流
系统 SHALL 产出意图/拆解/工具/反思/结论结构化事件，工具执行经授予网关。
#### Scenario: 正常任务
- **WHEN** 雇主派活
- **THEN** 事件流完整且结论挂载引用或 partial
