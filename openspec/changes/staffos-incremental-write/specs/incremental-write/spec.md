# incremental-write Specification

## Requirement: 差异写只写变化行
系统 SHALL 在 save_state 时按 content_hash 比对数据库现值，只 upsert 新增/变化行、删除移除行，未变化行零写入。

### Scenario: 状态未变化重复保存
- WHEN 同一状态连续保存两次
- THEN 第二次 written_rows 为 0，load_state 与入参一致

### Scenario: 大状态单行变化
- WHEN 千行级状态只改一个任务
- THEN 写入行数个位数，skipped_rows 千级，读回正确

## Requirement: 语义与回滚不变
系统 SHALL 保持全量快照入参、单事务、最后写入者胜与 STAFFOS_STORE=json 回滚；旧库无 content_hash 列时 SHALL 自动迁移回填不丢数据。

### Scenario: 旧库升级
- WHEN 打开无 content_hash 列的旧库并保存
- THEN 自动加列回填、数据无损，第二次保存零写
