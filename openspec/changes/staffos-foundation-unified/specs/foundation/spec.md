# Foundation Spec
## Requirement: 模块状态重启不丢
系统 SHALL 将已迁移模块状态存入主 STATE 并经 SQLite 单写落盘。
### Scenario: 平台切换后重启
- WHEN 雇主切换供应商后进程重启（STATE 重建）
- THEN 切换选择、路由规则与审计仍可读
## Requirement: 雇主强制隔离
系统 SHALL 在省略 employer_id 时只暴露 default 租户数据，跨租户访问与不存在同返 404。
### Scenario: 省略参数读他人员工
- WHEN 不传 employer_id 读取 emp-a 的员工绩效
- THEN 返回 404
