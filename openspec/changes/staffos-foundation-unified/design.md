# Design
- 借用：复用既有 SQLite 单写 + persistence_ext 懒回填模式，不引入 ORM/新存储。
- module_state[namespace] 存 JSON 可序列化快照，关键写立即 save()。
- 隔离口径：scope = employer_id or "default"，单租户旧调用零改动，多租户省略不再泄漏。
- 回滚：module_state 旧状态缺键按空兼容；隔离为行为收紧，回滚即恢复可选校验。
