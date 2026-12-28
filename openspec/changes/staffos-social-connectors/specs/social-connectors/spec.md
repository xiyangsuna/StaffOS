# social-connectors 规格

## Requirement: 平台登记与诚实状态
系统 SHALL 登记国外社交平台官方 API 适配信息，状态 MUST 区分
planned / configured_unverified，未实连 MUST NOT 标 connected，
密钥 MUST NOT 回显值。

### Scenario: 无 env 配置
- WHEN 查询平台列表且相关 env 均未配置
- THEN 全部平台状态为 planned 且 outbound_send 为 false

## Requirement: webhook 验签接收
系统 SHALL 按各平台官方协议验签后才接收 webhook，未配密钥 MUST
返回 503，验签失败 MUST 返回 401，重复事件 MUST 幂等去重。

### Scenario: Telegram 错误 secret token
- WHEN POST telegram webhook 且 secret token 不匹配
- THEN 返回 401 且收件箱无新增

## Requirement: 草稿审批外发红线
系统 SHALL 只允许产出草稿并走审批，审批通过 MUST NOT 自动外发，
send MUST 恒拒绝且下游调用为零。

### Scenario: 审批通过后尝试发送
- WHEN 草稿已批准后 POST send
- THEN 返回 403 且 sent=false、downstream_calls=0
