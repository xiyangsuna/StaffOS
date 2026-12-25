# Changelog

格式：日期 + 变更 + 依据（OpenSpec 变更/审查条目/雇主要求）+ 实测数字。详细过程见 docs/development-log.md。

## 未发布

## v0.4.0 — 2026-12-25
- 手搓 Agent 内核 kernel.py（上下文工程/压缩/记忆隔离/主循环，OpenSpec: staffos-agent-kernel；依据内核调研与雇主定版）+ 选型 ADR-0006/0007。测试 45 passed。
- Qoder 优化批次 5 项（按页取数/防重复/索引/审批版本/证据校验）。测试 41 passed。
- 单机优化（OpenSpec: `staffos-qoder-optimization`；审查 P01/P03/P05/S06/S07）：工作台按页加载和防重，绩效按员工索引；编辑草稿须重新批准，决定调用方必须带 `approval_version`；客服仅采纳可核验的政策证据。后端 41 passed，客服检索金标 20/20；Chromium 实测市场首次 1 次读取、返回 0 次；服务重启后新版可站内交付、旧版冲突，外发下游调用 0 次。
- 七岗全部开放 + 治理加固 + 培训升级/计费台账（OpenSpec: staffos-remaining-roles / staffos-governance-hardening / staffos-training-billing；依据雇主「全部都开发完」与 Qoder 审查高优先级条目）。测试 15 passed。
- 销售助理 + Vibe coding 全套规则 + CI（OpenSpec: staffos-sales-assistant）。测试 11 passed。
- v1.1 检索同义词扩展（考试 19/20→20/20）+ LLM 草拟适配降级（OpenSpec: staffos-v1-1-llm-and-retrieval）。测试 8 passed。
- v1 客服员工闭环（考试 19/20）。测试 6 passed。
- 仓库创建、蓝图与 prep.html 前期准备。
