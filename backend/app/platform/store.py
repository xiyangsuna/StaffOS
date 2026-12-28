"""v0.5.0 数据地基：SQLite WAL 存储层（薄适配，见 docs/design-v0.5-sqlite.md）。

为什么这样设计：
- 业务层只依赖 load_state/save_state 同构接口（与现 STATE dict 同形），
  换存储不改 API 契约与网关/审批语义，PG 迁移时接口平移。
- 核心字段列化可索引，易变嵌套（grant/exam/events/citations）JSON 列存原文，
  未知字段进 extra_json，迁移与回滚都不丢数据。
- JSON 迁移单事务 + 计数校验；损坏报错保留现场，禁止静默清零（审查 S05）。
- STAFFOS_STORE=json 回滚开关：open_store 按环境变量选 JsonStore/SQLite Store。
- v2.4 增量写：content_hash 比对 DB 现值，只 upsert 变化行/删移除行（audit 按
  seq、ledger 按公共前缀），语义仍为全量快照单事务；stats 供写放大观测。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[3]
SCHEMA_VERSION = 1
_APPROVAL_ACTION = "deliver_in_workbench"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS employees(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, template_id TEXT NOT NULL,
  template_name TEXT NOT NULL, status TEXT NOT NULL, version TEXT NOT NULL,
  created_at REAL NOT NULL, grant_json TEXT NOT NULL, exam_json TEXT,
  badcases_json TEXT, version_history_json TEXT, extra_json TEXT NOT NULL DEFAULT '{}',
  content_hash TEXT);
CREATE INDEX IF NOT EXISTS idx_employees_status ON employees(status);
CREATE TABLE IF NOT EXISTS tasks(
  id TEXT PRIMARY KEY, employee TEXT NOT NULL REFERENCES employees(id),
  message TEXT NOT NULL, draft TEXT NOT NULL, draft_source TEXT,
  citations_json TEXT NOT NULL, confidence TEXT NOT NULL, escalated INTEGER NOT NULL,
  events_json TEXT NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL,
  approval_id TEXT, approval_version INTEGER, human_edited INTEGER NOT NULL DEFAULT 0,
  extra_json TEXT NOT NULL DEFAULT '{}', content_hash TEXT);
CREATE INDEX IF NOT EXISTS idx_tasks_employee ON tasks(employee, created_at);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE TABLE IF NOT EXISTS approvals(
  id TEXT PRIMARY KEY, task TEXT NOT NULL REFERENCES tasks(id),
  status TEXT NOT NULL, draft TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
  action TEXT NOT NULL DEFAULT 'deliver_in_workbench', content_digest TEXT,
  decided_by TEXT, decided_at REAL, extra_json TEXT NOT NULL DEFAULT '{}', content_hash TEXT);
CREATE INDEX IF NOT EXISTS idx_approvals_task ON approvals(task);
CREATE TABLE IF NOT EXISTS audit(
  seq INTEGER PRIMARY KEY, ts REAL NOT NULL, event TEXT NOT NULL,
  employee TEXT, payload_json TEXT NOT NULL, content_hash TEXT);
CREATE INDEX IF NOT EXISTS idx_audit_employee ON audit(employee, seq);
CREATE TABLE IF NOT EXISTS ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT, employee TEXT NOT NULL,
  tool TEXT NOT NULL, credits INTEGER NOT NULL, ts REAL NOT NULL, day TEXT,
  extra_json TEXT NOT NULL DEFAULT '{}', content_hash TEXT);
CREATE INDEX IF NOT EXISTS idx_ledger_employee_day ON ledger(employee, day);
"""

_EMP_KEYS = ("id", "name", "template_id", "template_name", "status", "version",
             "created_at", "grant", "exam", "badcases", "version_history")
_TASK_KEYS = ("id", "employee", "message", "draft", "draft_source", "citations",
              "confidence", "escalated", "events", "status", "created_at",
              "approval_id", "approval_version", "human_edited")
_APPR_KEYS = ("id", "task", "status", "draft", "version", "action",
              "content_digest", "decided_by", "decided_at")
_LEDGER_KEYS = ("employee", "tool", "credits", "ts", "day")
_STATE_KEYS = ("employees", "tasks", "approvals", "audit", "ledger",
               "downstream_calls", "seq")
_EMP_COLS = ("id", "name", "template_id", "template_name", "status", "version",
             "created_at", "grant_json", "exam_json", "badcases_json",
             "version_history_json", "extra_json")
_TASK_COLS = ("id", "employee", "message", "draft", "draft_source", "citations_json",
              "confidence", "escalated", "events_json", "status", "created_at",
              "approval_id", "approval_version", "human_edited", "extra_json")
_APPR_COLS = ("id", "task", "status", "draft", "version", "action",
              "content_digest", "decided_by", "decided_at", "extra_json")
_AUDIT_COLS = ("seq", "ts", "event", "employee", "payload_json")
_LEDGER_COLS = ("employee", "tool", "credits", "ts", "day", "extra_json")
_HASH_TABLES = ("employees", "tasks", "approvals", "audit", "ledger")


def _row_hash(row: tuple) -> str:
    # 行元组规范 JSON 哈希：比对 DB 现值决定是否写，避免进程缓存过期漏写。
    return hashlib.sha256(json.dumps(
        list(row), ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


class StoreError(RuntimeError):
    """存储损坏/迁移失败：中文友好信息 + 恢复路径，现场文件原样保留。"""


def fresh_state() -> dict[str, Any]:
    return {"employees": {}, "tasks": {}, "approvals": {}, "audit": [],
            "ledger": [], "downstream_calls": 0, "seq": 0}


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _pack_extra(entity: dict, known: tuple[str, ...]) -> str:
    # absent 记录已知可选字段的缺失，区分「没有」与「None/False」，保证无损往返。
    return _dumps({"extra": {k: v for k, v in entity.items() if k not in known},
                   "absent": [k for k in known if k not in entity]})


def _unpack_extra(entity: dict, extra_json: str | None) -> dict:
    if not extra_json:
        return entity
    packed = json.loads(extra_json)
    if isinstance(packed, dict) and set(packed) <= {"extra", "absent"}:
        entity.update(packed.get("extra") or {})
        for key in packed.get("absent") or []:
            entity.pop(key, None)
    elif isinstance(packed, dict):  # 兼容未来直接写入的未知字段 dict
        entity.update(packed)
    return entity


def _validate_state(state: Any, source: str) -> dict[str, Any]:
    if not isinstance(state, dict):
        raise StoreError(f"{source} 状态不是对象，已保留现场未做修改；请检查文件后重试。")
    for key in ("employees", "tasks", "approvals"):
        if not isinstance(state.get(key, {}), dict):
            raise StoreError(f"{source} 状态字段 {key} 损坏，已保留现场未做修改。")
    for key in ("audit", "ledger"):
        if not isinstance(state.get(key, []), list):
            raise StoreError(f"{source} 状态字段 {key} 损坏，已保留现场未做修改。")
    merged = fresh_state()
    merged.update(state)
    return merged


def _approval_digest(task: dict, approval: dict) -> str:
    # 与 approvals._digest 同规则；此处复制小段逻辑，避免存储层反向依赖审批模块。
    content = [_APPROVAL_ACTION, approval["id"], task["id"], task["employee"],
               int(approval.get("version") or 1), task["draft"]]
    return hashlib.sha256(_dumps(content).encode()).hexdigest()


class Store:
    """SQLite WAL 存储。load/save 与现 STATE 同构；写走 BEGIN IMMEDIATE 单事务。"""

    def __init__(self, db_path: Path | str, json_path: Path | str | None = None):
        self.db_path = Path(db_path)
        self.json_path = Path(json_path) if json_path else self.db_path.parent / "state.json"
        self.migration_warning: str | None = None
        self.last_save_stats: dict[str, int] | None = None
        self._lock = threading.RLock()
        self._depth = 0
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        db_existed = self.db_path.exists()
        self._conn = self._connect()
        try:
            self._initialize(db_existed)
        except BaseException:
            self._conn.close()
            if not db_existed:
                # 迁移失败不留半成品库，否则下次启动会误把空库当事实来源。
                for suffix in ("", "-wal", "-shm"):
                    Path(str(self.db_path) + suffix).unlink(missing_ok=True)
            raise

    # ---------------------------------------------------------------- 连接
    def _connect(self) -> sqlite3.Connection:
        try:
            conn = sqlite3.connect(self.db_path, check_same_thread=False,
                                   isolation_level=None, timeout=5.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=5000")
            return conn
        except sqlite3.Error as exc:
            raise StoreError(
                f"数据库 {self.db_path} 打开失败（{exc}），已保留现场未做修改；"
                "可设 STAFFOS_STORE=json 切回 JSON 路径，或修复后重试。") from exc

    def _schema_ready(self) -> bool:
        row = self._conn.execute(
            "SELECT value FROM meta WHERE key='schema_version'").fetchone() \
            if self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone() else None
        return row is not None

    def _initialize(self, db_existed: bool) -> None:
        try:
            ready = self._schema_ready()
        except sqlite3.Error as exc:
            raise StoreError(
                f"数据库 {self.db_path} 已损坏（{exc}），已保留现场未做修改；"
                "可设 STAFFOS_STORE=json 切回 JSON 路径。") from exc
        if ready:
            return  # db 已是事实来源，JSON 不再读（幂等）
        if self.json_path.exists():
            self._migrate_from_json()
        else:
            with self.transaction():
                self._create_schema()
                self._set_meta("schema_version", str(SCHEMA_VERSION))

    # ---------------------------------------------------------------- 事务
    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """BEGIN IMMEDIATE 写事务；嵌套走 SAVEPOINT，异常整体回滚。"""
        with self._lock:
            if self._depth == 0:
                self._conn.execute("BEGIN IMMEDIATE")
            else:
                self._conn.execute(f"SAVEPOINT staffos_{self._depth}")
            self._depth += 1
            try:
                yield self._conn
            except BaseException:
                self._depth -= 1
                if self._depth == 0:
                    self._conn.execute("ROLLBACK")
                else:
                    self._conn.execute(f"ROLLBACK TO staffos_{self._depth}")
                    self._conn.execute(f"RELEASE staffos_{self._depth}")
                raise
            self._depth -= 1
            if self._depth == 0:
                self._conn.execute("COMMIT")
            else:
                self._conn.execute(f"RELEASE staffos_{self._depth}")

    def _create_schema(self) -> None:
        # executescript 会隐式提交当前事务，逐条执行才能留在 BEGIN IMMEDIATE 内。
        for statement in _SCHEMA.split(";"):
            if statement.strip():
                self._conn.execute(statement)

    def _set_meta(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO meta(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    # ---------------------------------------------------------------- 迁移
    def _migrate_from_json(self) -> None:
        raw = self.json_path.read_bytes()
        try:
            state = _validate_state(json.loads(raw.decode("utf-8")), str(self.json_path))
        except (ValueError, UnicodeDecodeError) as exc:
            raise StoreError(
                f"状态文件 {self.json_path} 已损坏（{exc}），已保留现场未做修改、未清零；"
                "请从备份恢复后重启，或人工修复 JSON。") from exc
        ts = int(time.time())
        backup = self.json_path.with_name(f"{self.json_path.name}.bak-{ts}")
        shutil.copy2(self.json_path, backup)  # 迁移前自动备份，永不删除
        try:
            with self.transaction():
                self._create_schema()
                self._write_state(state)
                self._set_meta("schema_version", str(SCHEMA_VERSION))
                self._set_meta("migrated_from_json_at", str(time.time()))
                self._verify_counts(state)
        except StoreError:
            raise
        except sqlite3.Error as exc:
            raise StoreError(
                f"JSON 迁移失败（{exc}），事务已回滚、{self.json_path} 原样保留；"
                f"备份在 {backup}，修复后重启将自动重试迁移。") from exc
        archive = self.json_path.with_name(f"{self.json_path.name}.migrated-{ts}")
        try:
            self.json_path.replace(archive)  # 归档不删除
        except OSError as exc:  # 库已提交成功，归档失败不阻断启动
            self.migration_warning = f"迁移成功但 JSON 归档失败（{exc}），下次启动以数据库为准。"

    def _verify_counts(self, state: dict) -> None:
        for table in ("employees", "tasks", "approvals", "audit", "ledger"):
            got = self._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            want = len(state[table])
            if got != want:
                raise StoreError(f"迁移校验失败：{table} 应 {want} 条、实 {got} 条，已回滚保留 JSON。")
        max_seq = self._conn.execute("SELECT COALESCE(MAX(seq),0) FROM audit").fetchone()[0]
        if int(state.get("seq") or 0) < max_seq:
            raise StoreError("迁移校验失败：seq 小于审计最大 seq，已回滚保留 JSON。")

    # ---------------------------------------------------------------- 读写
    def load_state(self) -> dict[str, Any]:
        with self._lock:
            try:
                return self._read_state()
            except sqlite3.Error as exc:
                raise StoreError(f"数据库读取失败（{exc}），已保留现场未做修改。") from exc

    def _read_state(self) -> dict[str, Any]:
        conn = self._conn
        state = fresh_state()
        for r in conn.execute("SELECT * FROM employees ORDER BY created_at, id"):
            emp = {"id": r["id"], "name": r["name"], "template_id": r["template_id"],
                   "template_name": r["template_name"], "status": r["status"],
                   "version": r["version"], "created_at": r["created_at"],
                   "grant": json.loads(r["grant_json"])}
            for key, col in (("exam", "exam_json"), ("badcases", "badcases_json"),
                             ("version_history", "version_history_json")):
                emp[key] = json.loads(r[col]) if r[col] is not None else None
            state["employees"][r["id"]] = _unpack_extra(emp, r["extra_json"])
        for r in conn.execute("SELECT * FROM tasks ORDER BY created_at, id"):
            task = {"id": r["id"], "employee": r["employee"], "message": r["message"],
                    "draft": r["draft"], "draft_source": r["draft_source"],
                    "citations": json.loads(r["citations_json"]),
                    "confidence": r["confidence"], "escalated": bool(r["escalated"]),
                    "events": json.loads(r["events_json"]), "status": r["status"],
                    "created_at": r["created_at"], "approval_id": r["approval_id"],
                    "approval_version": r["approval_version"],
                    "human_edited": bool(r["human_edited"])}
            state["tasks"][r["id"]] = _unpack_extra(task, r["extra_json"])
        for r in conn.execute("SELECT * FROM approvals ORDER BY id"):
            appr = {"id": r["id"], "task": r["task"], "status": r["status"],
                    "draft": r["draft"], "version": r["version"], "action": r["action"],
                    "content_digest": r["content_digest"],
                    "decided_by": r["decided_by"], "decided_at": r["decided_at"]}
            state["approvals"][r["id"]] = _unpack_extra(appr, r["extra_json"])
        state["audit"] = [json.loads(r["payload_json"])
                          for r in conn.execute("SELECT payload_json FROM audit ORDER BY seq")]
        ledger = []
        for r in conn.execute("SELECT * FROM ledger ORDER BY id"):
            entry = {"employee": r["employee"], "tool": r["tool"],
                     "credits": r["credits"], "ts": r["ts"], "day": r["day"]}
            ledger.append(_unpack_extra(entry, r["extra_json"]))
        state["ledger"] = ledger
        meta = {r["key"]: r["value"] for r in conn.execute("SELECT key,value FROM meta")}
        state["downstream_calls"] = int(meta.get("downstream_calls") or 0)
        state["seq"] = int(meta.get("seq") or 0)
        if meta.get("extra_state_json"):
            state.update(json.loads(meta["extra_state_json"]))
        return state

    # ---------------------------------------------------------------- 行构建
    @staticmethod
    def _employee_row(emp: dict) -> tuple:
        return (emp["id"], emp.get("name") or "", emp.get("template_id") or "",
                emp.get("template_name") or "", emp.get("status") or "",
                emp.get("version") or "", float(emp.get("created_at") or 0),
                _dumps(emp.get("grant") or {}),
                _dumps(emp["exam"]) if emp.get("exam") is not None else None,
                _dumps(emp["badcases"]) if emp.get("badcases") is not None else None,
                _dumps(emp["version_history"]) if emp.get("version_history") is not None else None,
                _pack_extra(emp, _EMP_KEYS))

    @staticmethod
    def _task_row(task: dict) -> tuple:
        return (task["id"], task["employee"], task.get("message") or "",
                task.get("draft") or "", task.get("draft_source"),
                _dumps(task.get("citations") or []), task.get("confidence") or "partial",
                1 if task.get("escalated") else 0, _dumps(task.get("events") or []),
                task.get("status") or "", float(task.get("created_at") or 0),
                task.get("approval_id"), task.get("approval_version"),
                1 if task.get("human_edited") else 0, _pack_extra(task, _TASK_KEYS))

    @staticmethod
    def _approval_row(state: dict, appr: dict) -> tuple:
        version = int(appr.get("version") or 1)  # 旧数据无 version 默认 1
        digest = appr.get("content_digest")
        if not digest:  # 旧数据迁移时按 approvals._digest 规则补算
            task = state["tasks"].get(appr.get("task"))
            if task is not None:
                digest = _approval_digest(task, {**appr, "version": version})
        return (appr["id"], appr["task"], appr.get("status") or "",
                appr.get("draft") or "", version,
                appr.get("action") or _APPROVAL_ACTION, digest,
                appr.get("decided_by"), appr.get("decided_at"),
                _pack_extra({**appr, "version": version,
                             "action": appr.get("action") or _APPROVAL_ACTION,
                             "content_digest": digest}, _APPR_KEYS))

    @staticmethod
    def _audit_row(index: int, entry: dict) -> tuple:
        return (int(entry.get("seq") or index + 1), float(entry.get("ts") or 0),
                entry.get("event") or "", entry.get("employee"), _dumps(entry))

    @staticmethod
    def _ledger_row(entry: dict) -> tuple:
        return (entry.get("employee") or "", entry.get("tool") or "",
                int(entry.get("credits") or 0), float(entry.get("ts") or 0),
                entry.get("day"), _pack_extra(entry, _LEDGER_KEYS))

    def _ensure_hash_columns(self) -> None:
        # 旧库无 content_hash：ALTER 加列，NULL 哈希在差异写时视为变化回填。
        for table in _HASH_TABLES:
            cols = {r[1] for r in self._conn.execute(f"PRAGMA table_info({table})")}
            if cols and "content_hash" not in cols:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN content_hash TEXT")

    def _upsert(self, table: str, cols: tuple, key: str, row: tuple) -> None:
        names = ",".join((*cols, "content_hash"))
        marks = ",".join("?" * (len(cols) + 1))
        updates = ",".join(f"{c}=excluded.{c}" for c in (*cols, "content_hash") if c != key)
        self._conn.execute(
            f"INSERT INTO {table}({names}) VALUES({marks}) "
            f"ON CONFLICT({key}) DO UPDATE SET {updates}", (*row, _row_hash(row)))

    def save_state(self, state: dict[str, Any]) -> dict[str, int]:
        """增量写（v2.4）：全量快照入参，单事务内只写变化行。

        返回 stats（written/deleted/skipped/total_rows）；旧调用方忽略返回值即可。
        """
        state = _validate_state(state, "save_state")
        stats = {"written_rows": 0, "deleted_rows": 0, "skipped_rows": 0, "total_rows": 0}
        with self.transaction():
            self._create_schema()
            self._ensure_hash_columns()
            desired = {
                "employees": (_EMP_COLS, {e["id"]: self._employee_row(e)
                                          for e in state["employees"].values()}),
                "tasks": (_TASK_COLS, {t["id"]: self._task_row(t)
                                       for t in state["tasks"].values()}),
                "approvals": (_APPR_COLS, {a["id"]: self._approval_row(state, a)
                                           for a in state["approvals"].values()}),
            }
            existing = {t: {r[0]: r[1] for r in self._conn.execute(
                f"SELECT id,content_hash FROM {t}")} for t in desired}
            # 删除反序守外键；upsert 正序（员工→任务→审批）
            for table in ("approvals", "tasks", "employees"):
                for row_id in existing[table].keys() - desired[table][1].keys():
                    self._conn.execute(f"DELETE FROM {table} WHERE id=?", (row_id,))
                    stats["deleted_rows"] += 1
            for table in ("employees", "tasks", "approvals"):
                cols, rows = desired[table]
                stats["total_rows"] += len(rows)
                for row_id, row in rows.items():
                    if existing[table].get(row_id) == _row_hash(row):
                        stats["skipped_rows"] += 1
                    else:
                        self._upsert(table, cols, "id", row)
                        stats["written_rows"] += 1
            # audit 按 seq 差异
            audit_rows = {}
            for i, entry in enumerate(state["audit"]):
                row = self._audit_row(i, entry)
                if row[0] in audit_rows:
                    raise StoreError(f"审计 seq 重复（{row[0]}），已回滚未写入。")
                audit_rows[row[0]] = row
            existing_audit = {r[0]: r[1] for r in self._conn.execute(
                "SELECT seq,content_hash FROM audit")}
            for seq in existing_audit.keys() - audit_rows.keys():
                self._conn.execute("DELETE FROM audit WHERE seq=?", (seq,))
                stats["deleted_rows"] += 1
            stats["total_rows"] += len(audit_rows)
            for seq, row in audit_rows.items():
                if existing_audit.get(seq) == _row_hash(row):
                    stats["skipped_rows"] += 1
                else:
                    self._upsert("audit", _AUDIT_COLS, "seq", row)
                    stats["written_rows"] += 1
            # ledger 无业务主键：公共前缀跳过，追加只写尾部，中段变化重写后缀
            ledger_rows = [self._ledger_row(e) for e in state["ledger"]]
            existing_ledger = [(r[0], r[1]) for r in self._conn.execute(
                "SELECT id,content_hash FROM ledger ORDER BY id")]
            prefix = 0
            while (prefix < min(len(ledger_rows), len(existing_ledger))
                   and existing_ledger[prefix][1] == _row_hash(ledger_rows[prefix])):
                prefix += 1
            stats["total_rows"] += len(ledger_rows)
            stats["skipped_rows"] += prefix
            for row_id, _ in existing_ledger[prefix:]:
                self._conn.execute("DELETE FROM ledger WHERE id=?", (row_id,))
                stats["deleted_rows"] += 1
            for row in ledger_rows[prefix:]:
                names = ",".join((*_LEDGER_COLS, "content_hash"))
                self._conn.execute(
                    f"INSERT INTO ledger({names}) VALUES({','.join('?' * 7)})",
                    (*row, _row_hash(row)))
                stats["written_rows"] += 1
            # meta 只写变化键
            extra = {k: v for k, v in state.items() if k not in _STATE_KEYS}
            wanted_meta = {"schema_version": str(SCHEMA_VERSION),
                           "downstream_calls": str(int(state.get("downstream_calls") or 0)),
                           "seq": str(int(state.get("seq") or 0)),
                           "extra_state_json": _dumps(extra)}
            current_meta = {r[0]: r[1] for r in self._conn.execute(
                "SELECT key,value FROM meta")}
            for key, value in wanted_meta.items():
                if current_meta.get(key) != value:
                    self._set_meta(key, value)
                    stats["written_rows"] += 1
        self.last_save_stats = stats
        return stats

    def _write_state(self, state: dict) -> None:
        """迁移期全量写（空表）：复用行构建，含 content_hash 供后续增量比对。"""
        conn = self._conn
        for emp in state["employees"].values():
            row = self._employee_row(emp)
            conn.execute(f"INSERT INTO employees VALUES({','.join('?' * 13)})",
                         (*row, _row_hash(row)))
        for task in state["tasks"].values():
            row = self._task_row(task)
            conn.execute(f"INSERT INTO tasks VALUES({','.join('?' * 16)})",
                         (*row, _row_hash(row)))
        for appr in state["approvals"].values():
            row = self._approval_row(state, appr)
            conn.execute(f"INSERT INTO approvals VALUES({','.join('?' * 11)})",
                         (*row, _row_hash(row)))
        for i, entry in enumerate(state["audit"]):
            row = self._audit_row(i, entry)
            conn.execute(f"INSERT INTO audit VALUES({','.join('?' * 6)})",
                         (*row, _row_hash(row)))
        for entry in state["ledger"]:
            row = self._ledger_row(entry)
            conn.execute(
                f"INSERT INTO ledger({','.join((*_LEDGER_COLS, 'content_hash'))}) "
                f"VALUES({','.join('?' * 7)})", (*row, _row_hash(row)))
        self._set_meta("downstream_calls", str(int(state.get("downstream_calls") or 0)))
        self._set_meta("seq", str(int(state.get("seq") or 0)))
        extra = {k: v for k, v in state.items() if k not in _STATE_KEYS}
        self._set_meta("extra_state_json", _dumps(extra))

    def export_json(self, path: Path | str | None = None) -> dict[str, Any] | Path:
        """导出与 STATE 同构的 JSON（回滚：导出后 STAFFOS_STORE=json 切回）。"""
        state = self.load_state()
        if path is None:
            return state
        target = Path(path)
        JsonStore(target).save_state(state)
        return target

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


class JsonStore:
    """回滚开关的旧 JSON 路径：原子写快照，损坏报错不清零。"""

    def __init__(self, json_path: Path | str):
        self.json_path = Path(json_path)
        self._lock = threading.RLock()
        self.last_save_stats: dict[str, int] | None = None

    def load_state(self) -> dict[str, Any]:
        with self._lock:
            if not self.json_path.exists():
                return fresh_state()
            try:
                return _validate_state(
                    json.loads(self.json_path.read_text(encoding="utf-8")), str(self.json_path))
            except (ValueError, UnicodeDecodeError) as exc:
                raise StoreError(
                    f"状态文件 {self.json_path} 已损坏（{exc}），已保留现场未做修改、未清零；"
                    "请从备份恢复后重试。") from exc

    def save_state(self, state: dict[str, Any]) -> dict[str, int]:
        from app.platform.state_support import write_snapshot  # 复用既有原子写，不重复造轮子
        state = _validate_state(state, "save_state")
        with self._lock:
            write_snapshot(self.json_path, state)
        total = sum(len(state[k]) for k in
                    ("employees", "tasks", "approvals", "audit", "ledger"))
        # JSON 回滚路径仍全量快照，stats 如实报全写，不冒充增量。
        self.last_save_stats = {"written_rows": total, "deleted_rows": 0,
                                "skipped_rows": 0, "total_rows": total}
        return self.last_save_stats

    @contextmanager
    def transaction(self) -> Iterator["JsonStore"]:
        with self._lock:
            yield self

    def export_json(self, path: Path | str | None = None) -> dict[str, Any] | Path:
        state = self.load_state()
        if path is None:
            return state
        target = Path(path)
        JsonStore(target).save_state(state)
        return target

    def close(self) -> None:
        pass

    def __enter__(self) -> "JsonStore":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def open_store(data_dir: Path | str | None = None,
               mode: str | None = None) -> Store | JsonStore:
    """按 STAFFOS_STORE（sqlite 默认 / json 回滚）打开存储。

    data_dir 默认 <repo>/data，内含 staffos.db 与 state.json。
    """
    directory = Path(data_dir) if data_dir else ROOT / "data"
    selected = (mode or os.getenv("STAFFOS_STORE", "sqlite")).strip().lower()
    if selected == "json":
        return JsonStore(directory / "state.json")
    if selected == "sqlite":
        return Store(directory / "staffos.db", directory / "state.json")
    raise StoreError(f"STAFFOS_STORE={selected!r} 不支持，只接受 sqlite 或 json。")
