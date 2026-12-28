# 设计

## 借鉴决策
- 对齐 Muse 连接器目录的覆盖面与「能力/权限/连接状态」呈现口径，
  以及 MCP 工具声明（name/description/input 权限）思路；各厂商官方
  API/OAuth 为真连时的集成路径（借成熟实现，不自研协议）。
- 本批只写薄注册表：登记元数据 + 授予校验 + 状态推导，不引入各厂商
  SDK 重依赖；真连时逐连接器走官方 API/MCP 并回调能力授予网关。

## 权限分档
- read：只读，可授予。
- draft_write：只产草稿（邮件草稿/文档草稿），可授予，生效需审批。
- approval_write：写外部系统，可授予但每次执行须逐项审批。
- never：映射 NEVER_GRANTED（external_send/payment_execute/
  publish_execute/price_change/refund_execute 等），任何员工不可授予。

## 状态与密钥
- env 已配 → configured_unverified（已配≠已连通）；未配 → planned。
- 只报 env 名与是否已配，绝不回显值。

## 回滚
- 纯新增模块 + main.py 一行 include，移除 include 即回滚；无数据迁移。
