# Proposal

## Why

开放 API Key、模板审核队列、信任阶梯、知识库导入仍为进程内状态，服务重启即丢失：已签发 Key 失效、审核进度清零、信任毕业记录消失、雇主导入知识库回退示例。地基批次已完成 SQLite 单写（chief plans/runs 同法持久化），本批把这四类状态收口到同一事实源。

## What Changes

- 新增独立模块 `backend/app/persistence_ext.py`：四类状态以 extra 键存入主 `STATE`，经现有 `save()` 落 SQLite（`extra_state_json`）+ JSON 导出备份，不改 store 结构、不改 main.py。
- `wiring.py` 的 `keys`/`reviews` 换持久化子类：写操作（签发/撤销/提交/领取/裁决）后落盘；首次使用或 STATE 对象更换（重启）时从 STATE 回填内存。
- `value_batch.py` 信任阶梯/审计/知识库导入状态同法持久化与回填；重启后雇主知识库恢复进 `main.KB` 并失效检索缓存。
- Key 只存 SHA-256 哈希，明文永不落盘；限流窗口（hits）不持久化，重启后窗口重置（可接受，计数与最后使用时间随下一次落盘刷新）。
- 不含：模板市场/身份/计费等其余 wiring 内存模块持久化、增量写优化、多进程共享。

## Capabilities

### New Capabilities

- `persistence-ext`：开放 API 与价值批次状态持久化与重启恢复。

## Impact

- 改动：新增 `persistence_ext.py`；`wiring.py`、`value_batch.py` 最小接线；`open_api_routes.py` 零改动（复用 wiring 同一实例自动受益）。
- 回滚：删除 STATE 中 extra 键即回进程内行为；旧状态文件无这些键时按空状态兼容读。
