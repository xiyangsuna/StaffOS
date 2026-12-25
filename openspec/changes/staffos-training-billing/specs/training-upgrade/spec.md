# training-upgrade

## ADDED Requirements

### Requirement: 培训升级与计费台账（三期）
系统 SHALL 从拒绝/修改/partial 任务归因 Badcase 并给培训建议；升级 SHALL 重跑考试通过才生效并保留旧版本可回滚。

#### Scenario: 正常闭环
- **WHEN** 雇主雇佣并派活
- **THEN** 考试通过上岗，任务草稿经审批交付，越权被网关拦截
