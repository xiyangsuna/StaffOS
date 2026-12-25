# capability-grant-gateway

## ADDED Requirements

### Requirement: 治理加固（优化审查高优先级）
授予更新 SHALL 先完整校验再原子提交，工具必须是岗位注册子集；每日预算按自然日计算；审计记录不可变快照。

#### Scenario: 正常闭环
- **WHEN** 雇主雇佣并派活
- **THEN** 考试通过上岗，任务草稿经审批交付，越权被网关拦截
