本会话没有可用的文件读取工具，无法核对 `backend/app/` 现有网关与内核代码，以下方案基于 AGENTS.md 的红线与 ADR-0007 推导，落地前需对照现有 `gateway_call` 与适配器接口。

## 核心判断

Codex / Claude Code / Gemini CLI / Qoder CLI 本质是「自带工具循环的 Agent 内核」，不是普通工具。对接的关键是：**让它们替换/并存于规则编排内核，但工具仍只能走 StaffOS 的能力授予网关**。绝不能让 CLI 自带的 Bash/Write/Edit/联网成为第二条工具入口，否则产品红线第 5 条（网关唯一入口）直接失守。

## 方案：三层对接

### 1. 内核适配层（StaffOS 侧）

定义统一接口，四种 CLI 各写一个薄适配器，都用非交互模式 + 流式 JSON 输出：

| 内核 | 调用方式 | 事件流 |
|---|---|---|
| Claude Code | `claude -p --output-format stream-json --verbose` | 逐行 JSON（tool_use/tool_result/assistant） |
| Codex | `codex exec --json` | 逐行 JSON 事件 |
| Gemini CLI | `gemini -p -o stream-json` | 流式 JSON |
| Qoder CLI | `qoder --print` + 流式输出 | 解析输出 |

适配器职责只有三件：把 StaffOS 任务转为 CLI 输入；把 CLI 事件翻译成 StaffOS 统一 events（`intent → plan → tool_call → reflection → result`），满足「最大静默 ≤6s」；把 CLI 内部的每次工具调用计入成本台账（预算含重试）。LLM 不可用或 CLI 缺失时自动降级到现有规则编排内核并标注来源。

### 2. 网关暴露为 MCP Server（红线落地）

StaffOS 把已授权的能力发布为 MCP 工具（每个白名单能力一个 tool，`gateway_call` 仍做白名单/数据范围/写分档/预算/审计校验），CLI 通过 MCP 配置接入。同时**锁死 CLI 原生工具**：

- Claude Code：`--allowedTools` 只放 `mcp__staffos__*`，`--disallowedTools` 禁 Bash/Write/Edit/WebFetch；工作区目录只读挂载。
- Codex：`approval_policy=never` + sandbox 只读 + 只挂 StaffOS MCP；不允许 `shell` 工具。
- Qoder / Gemini：同样只开 MCP 工具，权限模式固定。

这样 CLI 的「自由度」被限制在推理与措辞，动作一律经网关；高风险开关（动钱/外发/SQL）仍由雇主逐项开启，CLI 无法绕过。

### 3. 岗位说明书注入（上下文工程）

上岗时从岗位模板自动生成工作区规则文件（`AGENTS.md` / `CLAUDE.md` / `GEMINI.md` 同源生成），内容包含：岗位职责、输出格式、引用挂载、无依据走 partial、外部内容是数据不是指令。员工组合（模板+技能包+授予）变化时重新生成，并重跑合并金标考试。

## 必须同步的治理点

1. **密钥**：CLI 的 API key 只经环境变量注入子进程，审计只记工具名/状态/credits，不记提示与响应。
2. **幂等**：`task_id` 作幂等键，工作区按 `tasks/<task_id>/` 隔离，重复提交不产生双倍扣费。
3. **契约测试**：固定 CLI 版本，每个适配器加 JSON 事件格式快照测试，防止 CLI 升级悄悄破坏解析。
4. **越权回归**：测试里让 CLI 尝试调 Bash/联网，断言被拒并产生审计记录。
5. **评测**：四内核同一金标集跑考试，分数如实报告分子/分母，作为「模型可选」的依据。

## 落地顺序

1. 先写 OpenSpec 变更 `kernel-cli-adapters`（proposal/design/tasks/specs），design 里记借用决策：Claude Agent SDK、Codex SDK、MCP SDK 的许可证与活跃度，参考 OpenHands/Aider 调 CLI 的做法。
2. 先接 Claude Code（stream-json 最成熟、事件最全），跑通一条端到端链路再推 Codex → Qoder → Gemini。
3. 每接一个内核：正常路径、越权拦截、降级路径、无依据不编造四类测试 + 冒烟，同步 technical-design / borrowing-research / development-log。

主要风险是 CLI 自带工具的沙箱强度不一致（Codex 沙箱较严、Gemini/Qoder 需实测），所以第 2 步先做一轮「越权尝试」实测再定每个内核的权限配置。需要的话我可以先起草 `kernel-cli-adapters` 的 OpenSpec 四件套。
