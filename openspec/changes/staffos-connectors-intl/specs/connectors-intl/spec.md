# connectors-intl 规格

## Requirement: 连接器登记与诚实状态
系统 SHALL 登记国际连接器及其能力/权限分档，状态 MUST 区分
planned / configured_unverified，未实连验证 MUST NOT 标 connected，
密钥 MUST NOT 回显值。

### Scenario: 无 env 配置
- WHEN 查询连接器列表且相关 env 均未配置
- THEN 全部连接器状态为 planned

## Requirement: 授予校验红线
系统 SHALL 校验连接器能力授予，never 档能力（外发/动钱/发布/改价/
退款）MUST 拒绝授予，approval_write MUST 标注须逐项审批。

### Scenario: 授予 Gmail 发送能力
- WHEN validate-grant 请求 gmail 的 send_message
- THEN 校验不通过且原因含永不授权

## Requirement: 自定义登记红线
系统 SHALL 允许登记自定义连接器，但含 never 能力声明为可授予、
通配权限或绕网关声明 MUST 拒绝。

### Scenario: 登记含通配权限的连接器
- WHEN POST register 的 capabilities 含 "*"
- THEN 返回 400 且不登记
