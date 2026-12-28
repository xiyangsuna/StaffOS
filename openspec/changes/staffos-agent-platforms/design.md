# 设计

## 借鉴（cc-switch，farion1231/cc-switch）
- 一处管理多工具：Claude Code/Codex/Gemini CLI/OpenCode/Hermes/Pi 等
  各有配置格式，cc-switch 用供应商预设+一键切换统一；StaffOS 借
  「平台 × 供应商档案 × 切换」模型，不借桌面改配置文件的实现。
- Universal provider：一份供应商配置同步多工具 → 本模块供应商档案
  可跨平台复用（relay/self_hosted 预设）。
- 本地路由做 API 格式转换与故障转移 → 本模块模型路由只做选择与
  转移顺序决策，格式转换留真连适配层。
- 许可证/活跃度：cc-switch 为成熟开源项目（检索实查 2026-12-28，
  多源报道 stars 量级 67k–158k，口径不一如实标注）；本模块只借
  模式自研薄注册表，不引入其代码，无许可证传染问题。

## 决策
- 分类落 `channels/agent_platforms.py`（对外接入），旧路径 shim。
- 状态由 env 存在性推导，configured 不等于 connected，禁止冒充；
  路由只选 connected/configured，皆无则降级内置并标注 degraded。
- 治理不变：外部平台工具调用仍须回调授予网关，登记红线拒
  永不授权/绕网关/通配权限（与 extensibility 同口径）。
- 进程内状态（切换/路由规则/审计），持久化随地基批次；回滚=移除
  include 一行，数据无迁移。
