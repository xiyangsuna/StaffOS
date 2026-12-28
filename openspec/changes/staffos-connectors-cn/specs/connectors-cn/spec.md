# connectors-cn 规格

## Requirement: 国内连接器登记与能力分档
系统 SHALL 登记国内连接器（微信/企业微信/飞书/钉钉/淘宝/京东/拼多多/抖音/
小红书/Boss直聘/高德/百度地图/支付宝/微信支付等），每能力 MUST 标注分档
read/draft_write/approval_write/never；动钱/外发/发布/改价/退款类能力 MUST
为 never 且 grantable=False。

### Scenario: 永不授权能力不可授予
- WHEN 查询支付宝连接器能力
- THEN 付款执行能力 tier=never、grantable=False
- AND 只读查账能力 tier=read、grantable=True

## Requirement: 状态诚实标注
系统 SHALL 以 planned/configured_unverified 标注接入状态，env 已配 MUST NOT
标 connected；密钥 MUST 只报 env 名与是否已配，不回显值。已有 webhook 接收
实现的连接器 SHALL 标 implemented=webhook_receive，其余 registry_only。

### Scenario: 已配未实连
- WHEN 某连接器 auth env 已配置但未做实连验证
- THEN status=configured_unverified 且响应不含密钥值

## Requirement: 自定义登记红线
系统 SHALL 拒绝把永不授权工具标为可授予、声明绕网关/免审批/自动外发、
或通配权限的自定义连接器登记，拒绝 MUST 留审计且不改变注册表。

### Scenario: 红线登记被拒
- WHEN 登记含 external_send 且 grantable=True 的连接器
- THEN 返回 400 且注册表无此连接器
