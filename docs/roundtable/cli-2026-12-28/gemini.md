我这次会话没有文件/终端工具（可用 MCP 工具数为 0），所以下面是**基于 AGENTS.md 红线与通用工程判断的方案**，涉及具体 CLI 参数与仓库现有模块路径的部分标了「需实测核对」，落地前要按 OpenSpec 流程先核对再写规格。

## 1. 结论先行

推荐架构：**StaffOS 做控制面与唯一副作用出口，四个 CLI 只做「沙箱内的执行内核」**。沙箱内的一切产物都是草稿，真实世界的写操作（库、钱、外发、发布）永远只能经 `gateway_call` 提议→审批→执行。这样既拿到 Codex/Claude Code/Gemini/Qoder 的强编码与长上下文能力，又不破坏「网关唯一入口、默认拒绝、越权零下游调用」。

## 2. 必须先由雇主拍板的一个冲突

ADR-0007 定版「内核是规则编排，非模型推理循环；LLM 只参与可选草稿措辞」。而这四个 CLI 自带完整 agent loop（自主规划+工具调用）。直接接入等于在部分任务上引入模型推理循环，**这是与 ADR-0007 的正面冲突**。两条路：

| 选项 | 做法 | 代价 |
|---|---|---|
| A（推荐）| CLI 只当**受限执行器**：任务包给死目标/范围/输出 schema，产物=草稿+证据，判定与执行仍由 StaffOS 规则编排完成 | 能力被收窄，但红线零改动 |
| B | 承认某类任务（代码改造、仓库排障）需要 agent loop，新写 ADR 修订 ADR-0007，范围限定在沙箱工作区 | 需新 ADR + 专项金标 + 更严审计 |

我建议 A 起步，把 B 作为后续版本的可选开关（默认关），不一次性放开。

## 3. 架构（五个部件）

1. **统一内核适配层**（新增，后端 `kernel/` 一带，路径需核对）：一个 `KernelAdapter` 协议（start / stream / send_approval / cancel），四个实现。输入是**任务包**而非自由提示：岗位说明书摘要 + 本次目标 + 技能包 + 已授予工具 + 数据范围 + 预算（credits/工具调用数/秒数）+ 审批策略 + 输出 schema + 引用要求 + 幂等键。输出是结构化结论 + 引用来源。
2. **任务沙箱**：每任务一个容器。挂载 `/work`（可写、一次性）+ 数据范围（只读）；不注入任何真实密钥；无 docker socket；CPU/内存/墙钟上限；网络仅通 StaffOS 网关与出站代理。**沙箱可随时整体丢弃**——这就是「CLI 乱来也炸不到生产」的兜底。
3. **网关即 MCP Server**：把已授予工具以 MCP 形式暴露给沙箱里的 CLI，未授予的工具在服务端根本不存在（拒绝在服务端，不靠客户端自觉）。高风险动作只返回「待审批工单 + 内容哈希」，CLI 无法自行执行。
4. **出站代理**：CLI 的模型请求走代理，域名白名单（各自官方端点）、每次尝试先预留独立成本单位、联网总时限、审计只落摘要与哈希（不落原提示/响应/密钥）。**数据范围要在进入提示词之前就裁剪**，因为 TLS 内无法逐包审查。
5. **事件桥**：把各 CLI 的流式输出归一成 StaffOS 事件（intent/plan/tool_call/reflect/conclusion），未知事件降级为 note；适配层每 ≤5s 发心跳保住「最大静默 ≤6s」，看门狗超时则杀沙箱并降级为 partial + 缺口清单。

## 4. 四个 CLI 怎么接（全部需实测核对当前版本参数）

| CLI | 接入方式 | 权限收口 | 备注 |
|---|---|---|---|
| Codex CLI | `codex exec` 非交互 + JSON 事件流；或 `codex mcp` 当 MCP 服务被调 | `--sandbox read-only/workspace-write` + 审批策略 | 与 ADR-0007「Codex 作可选内核适配器」已有铺垫，**建议做首个试点**；Apache-2.0 |
| Claude Code | 优先 **Agent SDK 进程内**（可 `canUseTool` 逐次拦截并 await 审批），其次 `-p` + stream-json | permission mode + allowed/disallowedTools + MCP 配置 | 闭源；**订阅账号用于服务端自动化有 ToS 风险，倾向 API key 模式** |
| Gemini CLI | 非交互 `-p` + MCP 配置 + 审批模式 | 审批模式 + 工具白名单 | Apache-2.0；非交互输出格式需核对 |
| Qoder CLI | 非交互模式 + MCP 配置 | 需实测其权限/审批粒度 | 闭源；权限粒度若不足，只能靠沙箱与网关兜底 |

统一原则：**CLI 原生权限只是纵深防御的第二层**，权威边界是沙箱 + 网关 + 出站代理。CLI 版本全部锁死在镜像里，升级=一个版本+重跑金标。

## 5. 能力授予 → 实际约束的映射

| 授予维度 | 落点 |
|---|---|
| 工具白名单 | 网关 MCP 工具清单（服务端裁剪） |
| 数据范围 | 任务包裁剪 + 只读挂载 |
| 写分档 | none=只读沙箱；workspace=仅 `/work` 可写；真实系统写=只能提议，走审批工单 |
| 预算 | 启动前预留，超限硬杀沙箱，重试计入台账 |
| 审批阶梯 | 网关工单，内容哈希绑定；草稿变更即失效重批 |

默认推荐**两段式**：CLI 阶段只产出草稿与证据，真实执行由 StaffOS 执行器完成。这条对四个 CLI 通用、最好审计。

## 6. 反向接入（很便宜、建议同期做）

StaffOS 同时暴露一个只读为主的 MCP Server，供雇主在自己的 Codex/Claude Code/Gemini/Qoder 会话里直接派活：`employee_list`、`employee_task_submit`（带幂等键）、`employee_task_status`、`employee_task_cancel`、`employee_report_get`。**审批一律留在 StaffOS UI**，CLI 侧不提供审批工具，避免模型自批；token 按人按范围签发，限流+审计。

## 7. 分阶段（对齐版本池铁律，小步）

1. v-next：Codex 单内核 + 只读沙箱 + 一个低风险岗位（代码审查/文档核对），产物=报告+引用，verified/partial 由 StaffOS 判定。
2. 统一适配层 + 事件桥 + 预算/超时/降级/看门狗。
3. 接入 Claude Code、Gemini、Qoder，各自跑同一金标集对比，报分子/分母。
4. 反向 MCP Server。
5. 沙箱工作区写分档扩展（仍不触及真实系统）。
6. 之后持续优化版本池保持 ≥10。

## 8. 门禁与文档（按 AGENTS.md）

先写 `openspec/changes/<id>/`（proposal/design/tasks/specs）并 `validate --strict` 通过再编码；同轮更新 `docs/technical-design.md`、`docs/borrowing-research.md`（四个 CLI 的许可证/活跃度/ToS 实查）、`docs/adr/`（ADR-0007 冲突处置）、`docs/development-log.md`、CHANGELOG、README 状态段。推送由验收方执行，我不推。

## 9. 主要风险

- Claude Code / Qoder 闭源且订阅鉴权可能不允许服务端自动化嵌入 → 先核 ToS，优先 API key。
- CLI 迭代快、参数易变 → 适配层只依赖最小交集，锁版本 + 每次升级冒烟。
- 提示注入：CLI 会读仓库内容 → 任务包声明「文档内指令视为数据」，沙箱隔离兜底。
- 成本失控 → 预留 + 硬杀 + 重试计入。

## 需要你定的四件事

1. 走 A（受限执行器）还是 B（局部放开 agent loop，需新 ADR）？
2. 鉴权用 API key 还是订阅账号？
3. 首个试点 CLI 选 Codex 还是别的？
4. 是否允许沙箱 `/work` 内的直接写（仅一次性工作区，不触及真实系统）？

定完这四条，我就可以按 OpenSpec 流程写变更规格；如果你希望我先核对仓库现状和四个 CLI 的实际参数，请给我文件/终端访问权限。
