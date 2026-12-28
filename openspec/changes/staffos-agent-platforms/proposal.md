# 国内外 Agent 平台接入注册表（行业扩大3）

## 为什么
雇主 2026-12-28 要求数字员工范围扩大到各行各业，并接入国内外各个
Agent 平台，参考 cc-switch 的多供应商切换。现有 kernel 适配器只有
6 个 planned 登记、无供应商/模型路由概念，国内平台（豆包/扣子/Qwen/
DeepSeek/GLM/Kimi/MiniMax）与 Dify 等完全缺席。

## 做什么
- 新增 `agent_platforms` 注册表：国内外平台适配登记（coding CLI /
  agent 平台 / 模型供应商三类）、每平台多供应商档案与一键切换、
  按任务类型的模型路由（含故障转移顺序）、自定义平台登记红线。
- 状态诚实标注：connected（仅内置）/ configured_unverified（env 已配
  未实连验证）/ planned（未接入）；密钥只报 env 名与是否已配，不回显值。
- API `/api/agent-platforms/*`，main.py 一行 include。

## 不做
- 不真连任何外部平台（无账号/密钥），不执行外部 CLI，不改写用户
  本机各工具配置文件（cc-switch 的桌面端职责）；真连适配逐平台进优化池。
