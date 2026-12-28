# 设计

- 借鉴：VS Code extension manifest / MCP registry 的清单式注册；
  不自研动态加载器，本模块只做注册/审核/启停/解析，代码加载走
  各插件点既有路径，避免任意代码执行面（借用铁律）。
- 热插拔：enable/disable 立即改变 resolve()，core 不可停，
  每类至少保留一个已启用兜底。
- 版本兼容：min/max 平台 SemVer，注册登记、启用双检，
  不兼容可登记不可启用。
- 审核红线：永不授权工具、禁止能力（绕网关/免审批/自动外发）、
  通配权限、内核须 gateway_callback、记忆须 employee_isolation、
  模型须 data_egress、第三方作者+许可证白名单+危险入口拒绝、
  作者不可自审、API 登记强制 third_party 防冒充 builtin。
- 诚实边界：进程内注册表；planned 不冒充已接入；不执行第三方代码。
