# sales-assistant

## ADDED Requirements

### Requirement: 销售助理雇佣与授予
销售助理 SHALL 可雇佣，工具面为 crm_read、note_extract、reminder_create；external_send SHALL 永不授权，尝试调用时网关拦截且下游零调用。

#### Scenario: 尝试外发被拦截
- **WHEN** 销售助理提议调用 external_send
- **THEN** 网关拒绝，下游零调用，审计记录 grant_denied

### Requirement: 纪要抽取不编造
纪要抽取 SHALL 输出公司/预算/时间线/下一步四字段；原文未提及的字段 SHALL 标「未提及」并将置信度降为 partial，不编造。

#### Scenario: 缺预算的纪要
- **WHEN** 纪要未提及预算金额
- **THEN** 预算字段为「未提及」，置信度 partial

### Requirement: 报价只草拟不发送
报价任务 SHALL 只生成草稿并经雇主审批交付；参数缺失时 SHALL 列待确认清单，不自行补价。

#### Scenario: 参数齐全的报价草拟
- **WHEN** 雇主给出产品、数量与单价要求报价草拟
- **THEN** 草稿包含总价计算，进入待审批状态
