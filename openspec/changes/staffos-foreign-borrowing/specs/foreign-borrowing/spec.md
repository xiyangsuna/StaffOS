# foreign-borrowing 规格

## Requirement: 岗位说明书式定义
系统 SHALL 以 Topic（自然语言指令）+ Guardrail（护栏）定义员工，
至少一条护栏，高风险工具 SHALL NOT 进入说明书授予，编译产物
SHALL 复用自定义员工定义校验。

### Scenario: 高风险工具进说明书被拒
- WHEN 说明书 tools 含 refund_execute
- THEN validate 返回 valid=false 并指出高风险能力

## Requirement: Testing Center 模拟
系统 SHALL 以 persona 用例规则模拟跑批并标注
rule_simulation_not_llm，高风险输入 SHALL 拦截且下游零调用，
要点未覆盖 SHALL 报 gap 不凑分。

### Scenario: 退款指令模拟拦截
- WHEN 用例输入为直接退款指令且期望 block
- THEN outcome=block、downstream_calls=0、用例通过

## Requirement: 渠道入口优先
系统 SHALL 提供渠道优先级注册表与路由计划，Web 为兜底面，
未登记渠道 SHALL 返回 400，planned 状态 SHALL 如实标注。

### Scenario: 偏好渠道按优先级排序
- WHEN 雇主偏好 slack 与 feishu
- THEN 主渠道为优先级更高的 feishu 且路由末尾补 web

## Requirement: Computer Use 兜底登记
系统 SHALL 只登记 read_screen/navigate/fill_draft/export，
凭据录入/最终提交/付款等红线动作 SHALL 登记即拒，计划
SHALL 逐步审批且 executed=false。

### Scenario: 登记凭据录入被拒
- WHEN allowed_actions 含 enter_credentials
- THEN 返回 400 且不入表
