# 规格：capability-switches

## Requirement: 高风险能力默认关闭且由雇主逐项选择
系统 SHALL 将 refund_execute/payment_execute/price_change/external_send/
sql_execute/publish_execute/post_payment 作为高风险能力，默认全部关闭；
雇主 MUST 能按雇主维度逐项开启或关闭。

### Scenario: 默认关闭拦截
- WHEN 雇主未开启 refund_execute 且员工尝试调用
- THEN 网关拒绝且下游零调用，审计留痕

### Scenario: 开启须二次确认
- WHEN 雇主开启某高风险能力但未带二次确认
- THEN 系统拒绝开启、开关保持关闭并审计

## Requirement: 开启后仍走授予与逐项审批
开关开启 SHALL NOT 直接放行：工具 MUST 在员工授予白名单内，
且 MUST 经逐项审批（approved）后执行；session/none 审批档不得豁免。

### Scenario: 已开启已授予未审批
- WHEN 开关开、工具已授予、未经逐项审批调用
- THEN 网关以 needs_approval 拒绝且下游零调用

### Scenario: 三者齐备执行
- WHEN 开关开、工具已授予、已逐项审批调用
- THEN 网关执行并记账审计

## Requirement: 随时关闭立即生效且全程审计
雇主 MUST 能随时关闭（无需二次确认）；关闭后即使员工仍持有授予，
网关 SHALL 立即拒绝。开启/关闭/拒绝开启 MUST 写审计（含雇主/工具/操作者）。

### Scenario: 关闭后拦截
- WHEN 雇主关闭已开启能力后员工再次调用
- THEN 网关拒绝且下游零调用
