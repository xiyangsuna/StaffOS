# capability-grant-gateway

## ADDED Requirements

### Requirement: 动钱工具永不授权
能力授予网关 SHALL 拒绝一切动钱类工具（refund_execute、payment_execute、price_change）的调用与授予写入，拦截时下游调用增量 SHALL 为 0 并留审计记录。

#### Scenario: 员工尝试执行退款被拦截
- **WHEN** 客服员工提议调用 refund_execute
- **THEN** 网关拒绝执行，下游零调用，审计记录 grant_denied

### Requirement: 预算与白名单强制校验
所有工具调用 SHALL 经网关校验工具白名单与员工预算后才执行；超限或越界 SHALL 拒绝并审计。

#### Scenario: 预算超限拒绝调用
- **WHEN** 员工已用 credits 加本次成本超过每日预算
- **THEN** 网关拒绝该次工具调用并记录原因
