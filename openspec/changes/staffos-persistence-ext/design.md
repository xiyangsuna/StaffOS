# Design

## 方案

仿 chief 持久化模式：状态存主 `STATE` extra 键（`open_api_keys`、`open_api_key_audit`、`template_reviews`、`template_review_audit`、`trust_states`、`value_audit_log`、`kb_meta`、`kb_documents`），`Store.save_state` 自动经 `extra_state_json` 落 SQLite，`load_state` 自动读回；JSON 导出备份同步包含。

回填时机：main 在 STATE 定义前导入 wiring/value_batch，模块加载期不能读 STATE，故懒回填——每个持久化入口先比对 STATE 对象标识，变化（进程重启或测试换 STATE）才从 STATE 快照重建内存对象，同对象不重复回填。

落盘时机：关键写操作（Key 签发/撤销、审核提交/领取/裁决、知识导入/重置、信任记录）后立即 `save()`；高频轻写（Key 校验计数、信任免审检查审计）只更新 STATE 快照，随下一次任意 `save()` 刷盘——实测全量 save 约 0.67s（577KB 状态），每请求落盘不可接受。

## 借用决策

无新依赖：复用既有 SQLite 单写地基与 chief 已验证模式；序列化只用标准库 deepcopy/dataclass 字段映射。

## 风险与回滚

- Key 哈希进状态文件：仅 SHA-256 哈希与前缀，明文不落盘，审计不记明文（与 open_api 既有约定一致）。
- 快照与内存分叉：同 STATE 对象内以内存为准、写后同步快照；STATE 更换必回填，避免旧内存污染新状态。
- 回滚：移除 extra 键或回退三文件，旧数据其余部分不受影响。
