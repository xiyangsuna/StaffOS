# 插件化架构：一切可插拔，内核可换

## 为什么
雇主需求：上下文、用户、记忆、工具、技能、模型、内核全部插件化；内核可选 Codex / DeepSeek Harness / Claude Code / Hermes / OpenCode / Pi / 自研。
原则：平台治理（授予网关/考试/绩效/审计）不随内核变化，换内核不换规矩。

## 插件点
| 插件点 | 接口 | 内置 | 可替换为 |
|---|---|---|---|
| 内核 KernelAdapter | run(employee,message,execute)->KernelResult | 自研 kernel.py | Codex、Claude Code、OpenCode、Pi、Hermes、DeepSeek Harness |
| 上下文 ContextProvider | assemble(job,grant,memory,evidence,history) | ContextWindow | 自定义组装/压缩策略 |
| 记忆 MemoryBackend | read/write(employee_id) | MemoryStore 隔离仓 | pgvector、Redis、外部记忆服务 |
| 用户/雇主 UserProvider | 身份、团队、权限 | 本地雇主 | 企业 SSO、飞书/钉钉组织 |
| 工具 ToolPlugin | MCP 注册+schema+成本+等级 | 内置工具 | 任意 MCP 工具 |
| 技能 SkillPack | 工具集+金标+说明书 | 官方技能包 | 用户自定义/市场技能 |
| 模型 ModelAdapter | OpenAI 兼容 | llm.py 降级链 | 任意兼容模型 |
| 评测 EvalPlugin | 金标+Judge | 内置考试 | DeepEval/promptfoo |

## 内核适配规则
1. 配置 STAFFOS_KERNEL=self|codex|claude-code|opencode|pi|hermes|deepseek-harness，默认 self。
2. 外部内核只负责推理循环，工具执行必须回调授予网关，永不授权不因换核失效。
3. 接入前核许可证/活跃度/契合度，落借鉴调研；每个适配器单独 OpenSpec+金标回归。
4. 内核不可用自动降级自研内核并标注来源，禁止静默失败。

## 落地
- 本轮：KernelAdapter 注册表与配置选择（自研默认，外部适配器占位声明能力）。
- v0.8/v0.9 内核深化时逐个接外部内核；v2.0 开放插件 SDK。

## 2026-12-28 落地：统一插件注册表（深度优化4，OpenSpec `staffos-extensibility`）
- `backend/app/extensibility.py`：kernel/context/memory/tool/skill/model/eval
  七类统一清单 PluginManifest + PluginRegistry（注册/审核/热插拔启停/卸载/
  resolve/审计），API `/api/plugins/*`（列表/统计/审计/active/validate/
  登记/审核/启用/停用/卸载）。
- 热插拔立即改变 resolve；core 内置不可停，每类至少留一已启用兜底。
- 版本兼容 min/max 平台 SemVer 双检，不兼容可登记不可启用。
- 第三方红线：永不授权工具/禁止能力/通配权限/分类强制声明
  （内核 gateway_callback、记忆 employee_isolation、模型 data_egress）/
  作者+许可证白名单/危险入口拒绝，作者不可自审，登记强制 third_party。
- 内置种子如实登记现有实现；外部内核 planned 默认停用不冒充。
  边界：进程内注册表不持久化、不执行第三方代码，加载走既有插件点路径。
