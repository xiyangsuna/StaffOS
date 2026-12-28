# 设计

## 借用决策
- 借 Muse 连接器目录与 MCP server 注册表模式：连接器登记能力/权限/状态，
  员工按能力授予；不引入第三方代码。国内平台均走官方开放平台 API/webhook，
  真连时逐个核官方文档与资质，薄适配层自研。
- 与 agent_platforms 同口径：状态 planned/configured_unverified，密钥只报
  env 名；与 extensibility 同红线：永不授权/绕网关/通配权限登记即拒。

## 数据模型
- Connector：id/name/vendor/category/access/auth_envs/scopes/implemented/
  capabilities[]/note。
- Capability：id/name/tier(read|draft_write|approval_write|never)/tool/
  scope/grantable（tier=never 或 tool∈NEVER_GRANTED 时 False，构造期断言）。
- 状态由 env 推导；implemented 区分 webhook_receive（channel.py 已有企微/
  微信客服回调接收）与 registry_only。

## API
- GET /api/connectors/cn?category=&status=
- GET /api/connectors/cn/stats
- GET /api/connectors/cn/audit
- GET /api/connectors/cn/{id}
- POST /api/connectors/cn/register（自定义登记，红线校验，留审计）

## 回滚
- 纯新增模块 + main.py 一行 include；移除 include 即下线，无数据迁移。
- 进程内状态（自定义登记/审计），持久化随地基批次。
