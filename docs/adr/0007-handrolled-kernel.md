# ADR-0007 手搓 Agent 内核，地基借原语
- 状态：已采纳（2026-12-25，雇主「那就手搓出来内核」）
- 背景：实查 Codex/Cline/Aider/Continue/SWE-agent 内核均手搓，框架只做原语。
- 决策：主循环、上下文工程、记忆隔离、考试培训自研（backend/app/kernel.py）；LangGraph/MCP/pgvector 集成做地基；Codex 学上下文压缩与审批分级并作可选内核适配器；CrewAI/AutoGen 全家桶不用。
- 为什么：循环决定行为与安全边界，授予网关须嵌进每一步；内核是面试核心考点。
- 后果：内核质量自担，金标与回归门禁兜底。
