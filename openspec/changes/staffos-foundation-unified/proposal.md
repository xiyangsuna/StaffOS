# 圆桌实施1地基：持久化统一+雇主强制隔离最小版

## Why
圆桌架构席 Top1/Top2：大量模块进程内状态重启回种子；employer_id 可选、省略即全量可见，是君子隔离。

## What Changes
- persistence_ext 新增通用 module_state 命名空间仓，Agent 平台与社交连接器状态迁入主 STATE/SQLite 单写。
- 主链路雇主隔离强制化：省略 employer_id 只见 default 租户，跨户与不存在同返 404；列表/计费/审计始终按租户过滤。
- grants/exam/train/upgrade/tools-try 补 employer_id 入参。

## Non-goals
登录认证（OIDC/session 后续借成熟实现）、其余注册表模块逐个迁移、真连。
