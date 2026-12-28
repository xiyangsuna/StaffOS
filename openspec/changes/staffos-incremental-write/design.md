# Design

## 借用决策
SQLite 官方 UPSERT（`INSERT ... ON CONFLICT DO UPDATE`，3.24+）与内容哈希差异写是成熟做法（Litestream/增量同步同理：哈希比对只写变化页/行）；自研仅薄差异层，不引入 ORM/同步框架。哈希比对 DB 现值而非进程内缓存：多 Store 实例/外部写入下仍保持全量快照语义，不会因缓存过期漏写。

## 关键决策
1. `content_hash` = 行元组规范 JSON 的 SHA-256；SELECT id,content_hash 廉价比对，不读大 JSON 列。
2. 删除顺序 approvals→tasks→employees，upsert 反序，守外键。
3. ledger 无业务主键：按行序公共前缀，追加场景只写尾部；中段变化删后缀重插，正确性优先。
4. 旧库无列/NULL 哈希：ALTER 加列 + 视为变化回填，第二次保存即零写。
5. stats 返回值向后兼容（旧调用方忽略）；JsonStore 同步返回 stats 形态。
6. 回滚：STAFFOS_STORE=json 不变；content_hash 为附加列，旧代码读库不受影响。
