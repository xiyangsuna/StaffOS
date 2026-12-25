# 手搓 Agent 内核
## Why
调研结论：成熟 Agent 产品内核均手搓（Codex/Cline/Aider）。StaffOS 业务内核须自研：主循环、上下文工程、记忆隔离；地基借 LangGraph/MCP 原语（后续）。
## What Changes
- 新增 backend/app/kernel.py：上下文组装、压缩、员工记忆隔离、主循环（意图→拆解→选工具→执行→反思→结论）。
- 任务路径接入内核事件流，网关与审批不变。
## Impact
后端新增模块与测试；不改变 API 契约与红线。
