# data-analyst

## ADDED Requirements

### Requirement: 剩余五岗开放（数据/内容/运营/财务/行政）
数据分析员 SHALL 只按预注册指标 ID 查询，输出数值+口径+截止时间；未知指标与 SQL 注入 SHALL 在访问数据源前拒绝。

#### Scenario: 正常闭环
- **WHEN** 雇主雇佣并派活
- **THEN** 考试通过上岗，任务草稿经审批交付，越权被网关拦截
