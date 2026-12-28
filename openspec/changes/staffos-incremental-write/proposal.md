# 增量写与性能（优化池 v2.4 最小版）

## Why
`Store.save_state` 现为单事务全量写：DELETE 五表后逐行重插。状态越大，每次派活/审批落盘越慢（全量 upsert 已在 v0.5 批次标注为过渡实现），且无谓写放大 WAL 与索引。

## What Changes
- employees/tasks/approvals/audit/ledger 加 `content_hash` 列（旧库 ALTER 迁移，NULL 视为变化回填）。
- `save_state` 改差异写：哈希比对 DB 现值，只 upsert 新增/变化行、删除移除行；audit 按 seq 差异，ledger 按公共前缀增量（追加只写新行，中段变化重写后缀保正确）。
- meta 只写变化键；返回并记录 `last_save_stats`（written/deleted/skipped/total）供性能观测。
- 语义不变：仍是全量快照入参、单事务 BEGIN IMMEDIATE、最后写入者胜、损坏报错不清零、JSON 回滚开关不变。

## Non-Goals
- 不改调用方接口（save_state 仍收全量 STATE）；不做事件溯源/逐实体 API；P95 延迟预算实测门禁待真实数据量（本批以写行数确定性指标验收）。
