# ADR-0002 OpenSpec 先行

- 状态：已采纳（2026-12-25，雇主要求）
- 背景：Vibe coding 速度快但易跑偏、难溯源。
- 决策：每批开发先写变更 proposal/design/tasks/specs，validate --strict 通过后编码，按 tasks 勾选。
- 为什么：规格可验证、范围可审计、优化有依据。
- 备选：直接写代码后补文档（文档必然滞后失真）。
- 后果：小改动也有固定成本；用最小变更模板对冲。
