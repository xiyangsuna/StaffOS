# agent-platforms 规格

## Requirement: 平台登记与诚实状态
系统 SHALL 登记国内外 Agent 平台（coding CLI/agent 平台/模型供应商），
状态 MUST 区分 connected / configured_unverified / planned，
未实连验证 MUST NOT 标 connected，密钥 MUST NOT 回显值。

### Scenario: 无 env 配置
- WHEN 查询平台列表且相关 env 均未配置
- THEN 外部平台状态为 planned，内置为 connected

## Requirement: 供应商切换
系统 SHALL 支持每平台多供应商档案与切换，切换 MUST 留审计，
未知供应商 MUST 拒绝且不改变当前供应商。

### Scenario: 切换到中转供应商
- WHEN POST switch-provider 指定已登记供应商
- THEN 当前供应商更新且审计含 from/to

## Requirement: 模型路由
系统 SHALL 按任务类型给出有序候选并选择首个可用者，
皆不可用 MUST 降级内置并标注 degraded 与原因。

### Scenario: 无外部配置时路由编码任务
- WHEN POST route task_type=coding
- THEN 返回内置平台且 degraded=true
