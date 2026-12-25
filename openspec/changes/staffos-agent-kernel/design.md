# Design
- ContextBuilder：系统指令→岗位说明书→授予边界→员工记忆→证据→历史，证据与指令隔离标注。
- Compaction：历史超限时摘要旧轮次保留最近 N 轮（学 Codex compaction）。
- MemoryStore：按 employee_id 隔离，写入需标记来源，跨员工不可读。
- AgentKernel.run：产出结构化事件，工具执行回调走既有 gateway_call，预算/审批钩子不变。
- 回滚：内核为新增层，移除接入点即回旧路径。
