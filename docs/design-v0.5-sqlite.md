# v0.5.0 数据地基详细设计：SQLite WAL

> 状态：设计稿（未实现）。依据：docs/versions/v0.5.0.md 门禁（迁移无损+并发绿）、ADR-0006（SQLite 过渡、PG 终局）、Qoder 审查 P04/S05。
> 原则：只换存储层，不改 API 契约、不改网关/审批语义；迁移可回滚；旧 JSON 永不删除只归档。

## 1. 现状与问题（实查）

| 项 | 现状 | 问题 |
|---|---|---|
| 存储 | 进程内 `STATE` dict + `data/state.json` 全量快照（临时文件+fsync+原子替换） | 每写全量覆写，数据涨后 O(n)；多进程互相覆盖 |
| 并发 | 单进程 `state_lock`（RLock） | 双 worker/双实例即丢数据；无跨进程事务 |
| 结构 | employees/tasks/approvals dict，audit/ledger list，downstream_calls/seq 计数 | 无约束、无索引，绩效靠内存 EmployeeHistory 重建 |
| 兼容包袱 | 旧 approvals 无 version/action/content_digest；旧 ledger 无 day；load_state 解析失败静默 fresh_state | 迁移必须兼容旧字段；损坏静默清零是数据事故隐患，本版改为报错保留现场 |

## 2. 目标与非目标

- 目标：SQLite WAL 事务存储、JSON 一次性无损迁移、并发写正确、崩溃不丢已确认写、为 v0.6 权限与 PG 迁移留接口。
- 非目标：多机部署、ORM 全家桶、改业务语义、真实雇主数据接入（v0.11）。

## 3. 表结构

设计取向：核心字段列化（可索引/约束），易变嵌套（grant/exam/events/citations）JSON 列存原文——为什么：最小变更、迁移无损、PG 迁移时 JSONB 平移。

```sql
PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;

CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- schema_version / downstream_calls / seq / migrated_from_json_at

CREATE TABLE employees(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, template_id TEXT NOT NULL,
  template_name TEXT NOT NULL, status TEXT NOT NULL, version TEXT NOT NULL,
  created_at REAL NOT NULL, grant_json TEXT NOT NULL, exam_json TEXT,
  badcases_json TEXT, version_history_json TEXT, extra_json TEXT NOT NULL DEFAULT '{}');
CREATE INDEX idx_employees_status ON employees(status);

CREATE TABLE tasks(
  id TEXT PRIMARY KEY, employee TEXT NOT NULL REFERENCES employees(id),
  message TEXT NOT NULL, draft TEXT NOT NULL, draft_source TEXT,
  citations_json TEXT NOT NULL, confidence TEXT NOT NULL, escalated INTEGER NOT NULL,
  events_json TEXT NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL,
  approval_id TEXT, approval_version INTEGER, human_edited INTEGER NOT NULL DEFAULT 0,
  extra_json TEXT NOT NULL DEFAULT '{}');
CREATE INDEX idx_tasks_employee ON tasks(employee, created_at);
CREATE INDEX idx_tasks_status ON tasks(status);

CREATE TABLE approvals(
  id TEXT PRIMARY KEY, task TEXT NOT NULL REFERENCES tasks(id),
  status TEXT NOT NULL, draft TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
  action TEXT NOT NULL DEFAULT 'deliver_in_workbench', content_digest TEXT,
  decided_by TEXT, decided_at REAL, extra_json TEXT NOT NULL DEFAULT '{}');
CREATE INDEX idx_approvals_task ON approvals(task);

CREATE TABLE audit(
  seq INTEGER PRIMARY KEY, ts REAL NOT NULL, event TEXT NOT NULL,
  employee TEXT, payload_json TEXT NOT NULL);
CREATE INDEX idx_audit_employee ON audit(employee, seq);

CREATE TABLE ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT, employee TEXT NOT NULL,
  tool TEXT NOT NULL, credits INTEGER NOT NULL, ts REAL NOT NULL, day TEXT);
CREATE INDEX idx_ledger_employee_day ON ledger(employee, day);
```

说明：
1. `extra_json` 收容未知字段，迁移与回滚都不丢数据；新字段先入 extra，稳定后列化（迁移先行习惯）。
2. audit.payload_json 存完整事件（含 seq/ts/event/employee 冗余列便于查询）；seq 由事务内 `meta.seq+1` 分配，保证单调。
3. ledger.day 旧数据为 NULL：每日预算只算当日，NULL 不计入（与现行为一致）。
4. approvals 旧数据 version 默认 1、digest 迁移时按 approvals._digest 规则补算并校验。

## 4. 存储层接口（薄适配）

新增 `backend/app/store.py`，业务层只依赖接口不依赖 SQLite 细节（为 PG 平移）：
- `Store.load_state() -> dict`：组装与现 STATE 同构的 dict（兼容期业务代码零改动）。
- `Store.save_state(state)`：单事务全量 upsert（过渡实现，先正确后增量）。
- `Store.transaction()`：BEGIN IMMEDIATE 上下文，异常回滚。
- 第二步增量写：`upsert_employee/task/approval`、`append_audit/ledger`，逐个替换 save() 调用点，每步测试全绿。
- 为什么两步：一步到位改所有调用点风险大；先同构替换验证迁移，再增量优化性能。

## 5. JSON 迁移兼容

1. 启动判定：`data/staffos.db` 不存在且 `data/state.json` 存在 → 执行迁移；两者都无 → 建空库；db 存在 → 直接用 db（JSON 不再读）。
2. 迁移在单事务内：建表 → 逐实体插入 → meta 写入 seq/downstream_calls/schema_version=1/migrated_from_json_at → 校验计数（employees/tasks/approvals/audit/ledger 与 JSON 一致、seq=max(audit.seq)）→ 提交。
3. 校验失败：回滚、保留 JSON 原样、启动报错（禁止静默 fresh_state 清零）；错误信息中文友好+恢复路径。
4. 迁移成功后 JSON 改名 `state.json.migrated-<ts>` 归档不删除；环境变量 `STAFFOS_STORE=json|sqlite` 可切回旧路径（回滚开关）。
5. 幂等：重复启动不重复迁移；迁移中途崩溃，事务回滚后下次重跑。

## 6. 并发写与事务

1. WAL：多读单写；`busy_timeout=5000` 等锁不立即报错；写事务 `BEGIN IMMEDIATE` 提前拿写锁，缩短冲突窗口。
2. 保留进程内 state_lock（同进程串行），SQLite 事务管跨进程；两层不冲突。
3. 预算扣减原子化：gateway 校验+ledger 插入+downstream_calls+1+audit 同事务，杜绝并发超支（审查 S04 在本版收口）。
4. 审批决定：prepare_decision 校验与落库同事务，版本冲突 409 语义不变。
5. LLM 尝试审计：record_model_event 的「先落盘再发请求」改为先事务提交 audit 再发请求，语义不变。
6. 连接管理：每线程一连接（check_same_thread=False + 锁，或连接池），禁止跨线程共用游标。

## 7. 回滚预案

1. 开关回滚：`STAFFOS_STORE=json` 切回 JSON 路径（归档文件改回 state.json），代码双路径保留一个版本周期。
2. 数据回滚：迁移前自动备份 `state.json.bak-<ts>`；SQLite 期数据可导出回 JSON（store.export_json，与 STATE 同构）再切回。
3. 版本回滚：v0.5 代码回退到 v0.4 时，JSON 导出文件即旧版可读状态。
4. 触发条件：迁移校验失败、并发测试红、冒烟失败任一 → 不发布，先回滚再修。

## 8. 测试清单（全绿才发布）

1. 迁移无损：用现 state.json 副本迁移，逐实体计数与关键字段（grant/exam/draft/digest）一致。
2. 旧数据兼容：无 version 的 approval、无 day 的 ledger 迁移后行为不变（审批可决定、预算不误算）。
3. 幂等：二次启动不重复迁移、数据不翻倍。
4. 损坏处理：JSON 损坏时报错保留现场，不静默清零。
5. 并发写：多线程/多进程同时派活+审批+扣预算，无丢失、无超支、seq 单调无重复。
6. 崩溃恢复：写事务中途杀进程，重启后已确认写存在、未确认写不存在。
7. 回滚：导出 JSON 切回旧路径，核心链路冒烟通过。
8. 回归：现有全部测试（45+）全绿，金标分数不变；health 版本与 VERSION 一致。

## 9. OpenSpec 任务拆分（change: staffos-v0.5-sqlite）

- [ ] proposal/design/specs（state-store 能力）validate --strict
- [ ] store.py：建表、WAL pragma、load_state/save_state 同构接口
- [ ] JSON 迁移：判定、单事务导入、计数校验、归档改名、损坏报错
- [ ] main.py 接入：STATE 来源切换、STAFFOS_STORE 开关、save() 走 store
- [ ] 事务化：gateway 扣预算、审批决定、LLM 审计先落盘
- [ ] 增量写：upsert/append 替换全量 save 调用点（逐个替换逐个测）
- [ ] 并发与崩溃测试（清单 5/6）
- [ ] 回滚演练：导出 JSON 切回冒烟（清单 7）
- [ ] 文档同步：versions/v0.5.0 证据、CHANGELOG、development-log、technical-design、README
- [ ] 发布：VERSION 0.5.0、health 一致、Git 标签 v0.5.0

## 10. 风险

1. 全量 save_state 过渡期仍 O(n)：增量写任务完成前不宣称性能优化。
2. SQLite 单写瓶颈：当前量级足够，PG 迁移（ADR-0006）前不做多机承诺。
3. 字段漂移：extra_json 兜底 + 迁移校验计数，新增字段先入 extra。
