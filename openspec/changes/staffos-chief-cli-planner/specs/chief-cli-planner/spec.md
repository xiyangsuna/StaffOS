# chief-cli-planner 规格

## Requirement: 计划生成优先 Qoder CLI
总收口 SHALL 优先用 Qoder CLI（旗舰 xhigh、禁工具）生成计划，
CLI 只提议、结构校验通过才采用。

### Scenario: CLI 成功
- WHEN Qoder CLI 已装且 PAT 已配、输出合规 JSON 计划
- THEN 计划采用 CLI 子任务，planner.source=qoder_cli

### Scenario: CLI 失败降级
- WHEN CLI 未装/未登录/超时/输出不合规
- THEN 降级规则规划，planner.source=rule_fallback 且 degraded=true 带原因

## Requirement: 可选规划器登记
系统 SHALL 登记 codex/claude_code/openai_cli 为可选规划器，
未实连者状态诚实标注 planned/configured_unverified。

### Scenario: 查询注册表
- WHEN GET /api/chief/planners
- THEN 返回各规划器引擎/模型/状态，密钥只报 env 名不回显值
