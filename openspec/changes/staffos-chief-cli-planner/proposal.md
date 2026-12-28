# 提案：总收口计划生成优先接入 Qoder CLI

## 为什么
雇主定版（2026-12-28）：生成计划这一步需要 Agent 能力，先接入现成
CLI（OpenAI CLI、Qoder CLI 等），优先用 Qoder CLI 的能力实现。
当前 chief.make_plan 是关键词规则路由（诚实标注非模型推理），
拆任务质量受词表覆盖限制。

## 做什么
- 新增 `collab/chief_planner.py` 薄适配：规划器注册表
  qoder（默认优先）/ codex / claude_code / openai_cli（登记 planned）
  / rule（规则兜底）。
- Qoder 子进程调用：旗舰（Ultra）+ xhigh + 1M 上下文，`--tools ""`
  禁工具（总收口零业务工具），PAT 只从环境变量透传不落盘不回显。
- CLI 输出 JSON 计划经结构校验（岗位白名单/子任务上限/预算拆分）
  后才采用；失败/超时/未登录/输出不合规 → 降级规则规划并标注
  `planner.source=rule_fallback` + 原因，不冒充模型规划。
- 计划对象新增 `planner` 字段（source/engine/model/degraded/reason），
  PlanReq/DispatchReq 可选 `planner` 覆盖，环境变量
  `STAFFOS_CHIEF_PLANNER` 定默认（auto=qoder 优先）。

## 不做什么
- 不让 CLI 执行任何业务工具（--tools ""），派活仍走网关。
- Codex/Claude Code 只登记可选适配，未实连验证如实标注；
  OpenAI CLI 无官方 Agent CLI 形态，登记 planned 不假装可调用。
- 不改 dispatch/accept 链路与高风险开关语义。
