# 设计

## 借用决策
现成 Agent CLI 直接子进程集成（借用铁律），自研只写薄适配：
提示词组装、JSON 信封解析、结构校验、降级标注。Qoder CLI
`-p -o json` 输出信封 `{type:result,result:"<json 字符串>"}`，
2026-12-28 本机实测（旗舰 xhigh，PAT 环境变量注入）。

## 校验与安全
- CLI 只提议计划：template_id 必须在 ROLE_SIGNALS 白名单，
  subtasks 1–5，instruction 非空截断 500 字，mode 由子任务数推导
  不信任模型自报；direct/clarify 只接受空子任务形态。
- 高风险提示 never_granted_hint 仍由本地规则分类器判定，
  模型计划不能洗掉拦截提示；派活网关不变。
- PAT 只经子进程 env 透传，日志/计划对象/审计不记录密钥与原提示。
- 超时 `STAFFOS_CHIEF_PLANNER_TIMEOUT`（默认 180s，xhigh 实测
  约 26s）；超时杀子进程降级。

## 降级口径
未装 CLI / 未配 PAT / 非零退出 / 超时 / 输出不合规 → 规则规划，
`planner={source:rule_fallback, degraded:true, reason:...}`；
显式 planner=rule → `source:rule, degraded:false`。
测试环境无 PAT 时自动快速降级，不拖慢既有测试。

## 回滚
`STAFFOS_CHIEF_PLANNER=rule` 即回纯规则规划，零数据迁移
（planner 为计划对象新增字段，旧计划无此字段兼容读）。
