# 规格：入职向导与老板周报

## Requirement: 三步入职
系统 SHALL 提供选模板→传文档→三开关三步向导，收尾自动上岗考试，
通过才 active；三步未走完 SHALL 拒绝 finish。

### Scenario: 全流程上岗
- WHEN 雇主选客服模板、传资料、三开关保持默认关并 finish
- THEN 考试实测通过、员工 active、会话 completed

## Requirement: 三开关交雇主审核
对外发送/直接发布/执行退款 SHALL 默认关闭；开启 MUST 二次确认，
无确认 SHALL 拒绝且保持关闭并审计。

### Scenario: 无确认开启被拒
- WHEN 向导提交 external_send=true 且 confirm=false
- THEN 返回 400，开关仍关闭

## Requirement: 周报真实计算
周报 SHALL 由周期内真实任务/审批/台账/审计计算处理量、采纳率、
审批负担、净省时估算与成本对照；无样本的率 SHALL 报 null。

### Scenario: 空样本不编造
- WHEN 雇主本周期无任务
- THEN 采纳率为 null，headline 明说暂无样本
