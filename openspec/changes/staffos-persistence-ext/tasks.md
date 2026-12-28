# Tasks

## 1. 持久化收口

- [x] 1.1 新增 `persistence_ext.py`：STATE extra 键快照读写、懒回填标记、落盘/仅快照两档。
- [x] 1.2 `wiring.py` keys/reviews 持久化子类：签发/撤销/提交/领取/裁决落盘，校验计数快照，重启回填。
- [x] 1.3 `value_batch.py` 信任/审计/知识导入持久化：记录/导入/重置落盘，重启恢复 KB 与信任状态。
- [x] 1.4 新增 `test_persistence_ext.py`：Key/审核/信任/知识库模拟重启读回、明文不落盘、撤销后重启仍拒。
- [x] 1.5 文档同步：development-log、CHANGELOG 未发布段、模块 docstring 边界更新；报告测试范围与数字，不推送。
