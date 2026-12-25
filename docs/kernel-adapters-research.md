# 内核适配器调研（2026-12-25）

> 依据 AGENTS.md 借用铁律与 docs/plugin-architecture.md：换内核不换规矩，外部内核只负责推理循环，工具执行必须回调授予网关，永不授权不失效。
> 数字标注：实查=GitHub search 实查；待核验=公开资料，接入前逐项打开仓库 LICENSE/README 复核。

## 总览

| 内核 | 仓库 | Stars | 许可证 | 接入方式 | 活跃度 |
|---|---|---|---|---|---|
| Codex | openai/codex | 140,022（实查） | Apache-2.0（待核验） | CLI 子进程、app-server 协议、SDK | 极高 |
| Claude Code | anthropics/claude-code | 160,406（实查） | 专有（待核验） | Claude Agent SDK（Python/TS）、CLI stream-json、MCP | 极高 |
| OpenCode | anomalyco/opencode（原 sst/opencode） | 约 21-23 万（待核验） | MIT（待核验） | headless HTTP server + OpenAPI、TS SDK、CLI run、ACP | 极高 |
| Pi | earendil-works/pi（原 badlogic/pi-mono） | 约 8-13 万（待核验） | MIT（待核验） | npm 包 pi-agent-core/pi-coding-agent、扩展 API | 高 |
| Hermes | NousResearch/hermes-agent | 276,129（实查） | MIT（待核验） | Python 框架、插件、技能系统 | 极高 |
| DeepSeek Harness | deepseek-ai/deepseek-harness | 约 25-30 万（待核验） | MIT（待核验） | CLI dsh、Python SDK（JSON-RPC）、ACP、插件 | 极高但 Developer Preview，官方声明有破坏性变更 |

## 逐个分析

### 1. Codex
- 接入：子进程 CLI（exec 非交互）、app-server JSON-RPC、TypeScript SDK；CommercePilot 已有接入经验可复用。
- 契合：审批分级、沙箱、上下文压缩成熟；适合开发助理岗。
- 风险：偏编码场景，业务工具需经 MCP 暴露给它，网关要在 MCP 层拦截；模型绑定 OpenAI 生态。

### 2. Claude Code
- 接入：Claude Agent SDK Python 包（与 FastAPI 同语言，接入成本最低）、hooks 做工具拦截、MCP。
- 契合：hooks 的 PreToolUse 可映射授予网关校验；子代理与技能体系成熟。
- 风险：专有许可、绑定 Claude 模型与计费；商用条款接入前必须核。

### 3. OpenCode
- 接入：headless HTTP server（OpenAPI 契约）+ TS SDK，模型无关（多 provider）。
- 契合：MIT 开源可自托管、服务端权限模型与网关理念接近、模型可换符合「不硬编码」。
- 风险：版本迭代快、配置面变化；需锁版本并做契约测试。

### 4. Pi
- 接入：npm 分层包（pi-ai 模型层、pi-agent-core 运行时、pi-coding-agent CLI），扩展 API。
- 契合：极简可扩展、MIT、模块边界清晰，最适合学内核分层与做薄适配。
- 风险：生态与文档相对小，业务场景需自补。

### 5. Hermes
- 接入：Python 原生框架，技能与记忆系统突出。
- 契合：与后端同语言；自进化技能与培训升级闭环理念相通。
- 风险：体量大、概念多，防与自研治理重复建设；只借技能/记忆模式或做适配器，不整体引入。

### 6. DeepSeek Harness
- 接入：Python SDK（JSON-RPC）、CLI、ACP；「一切皆插件」与 StaffOS 插件化高度同构。
- 契合：插件模型最值得学，中文生态友好。
- 风险：Developer Preview，官方明确破坏性变更；只做原型验证与模式学习，不进生产路径，锁版本。

## 接入优先级

1. **OpenCode**：MIT、模型无关、HTTP 契约清晰，第一适配器验证「换核不换规矩」。
2. **Claude Agent SDK**：Python 同语言、hooks 映射网关，验证拦截链路（先核商用条款）。
3. **Codex**：复用 CommercePilot 经验，支撑开发助理岗。
4. **Pi**：学分层、薄适配原型。
5. **Hermes**：借技能/记忆模式，适配器后置。
6. **DeepSeek Harness**：原型学习，等稳定版再评估生产接入。

## OpenSpec 拆分建议

- `staffos-kernel-adapter-contract`：适配器契约（run/events/降级/审计字段）与契约测试套件，任何内核先过此关。
- `staffos-kernel-opencode`：HTTP 适配器 + 网关拦截 + 金标回归。
- `staffos-kernel-claude-sdk`：SDK 适配器 + hooks 映射（前置：许可核验记录）。
- `staffos-kernel-codex`：子进程/app-server 适配器 + 开发助理岗金标。
- `staffos-kernel-pi-hermes-dsh-prototypes`：三者原型验证与模式借鉴记录，不进生产。
每项门禁：越权零下游、永不授权拦截、金标不降、不可用降级自研并标注来源。
