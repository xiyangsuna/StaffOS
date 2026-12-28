"""v2.4 增量写：只写变化行，语义仍全量快照（写行数为确定性性能指标）。"""
import copy
import sqlite3
import sys

sys.path.insert(0, "backend")
from app.store import JsonStore, Store
from test_store import sample_state


def test_unchanged_save_writes_zero(tmp_path):
    with Store(tmp_path / "staffos.db") as store:
        first = store.save_state(sample_state())
        assert first["written_rows"] > 0 and first["skipped_rows"] == 0
        second = store.save_state(sample_state())
        assert second["written_rows"] == 0 and second["deleted_rows"] == 0
        assert second["skipped_rows"] == second["total_rows"] > 0
        assert store.load_state() == sample_state()


def test_single_change_writes_few_rows(tmp_path):
    with Store(tmp_path / "staffos.db") as store:
        store.save_state(sample_state())
        state = sample_state()
        state["tasks"]["task-1"]["status"] = "delivered"
        state["audit"].append({"seq": 3, "ts": 102.0, "event": "approved",
                                "employee": "emp-1"})
        state["ledger"].append({"employee": "emp-1", "tool": "kb_search",
                                 "credits": 1, "ts": 102.0, "day": "2026-12-26"})
        state["seq"] = 3
        stats = store.save_state(state)
        # 变化任务1 + 新审计1 + 新台账1 + meta seq1，员工/审批/旧行全跳过
        assert stats["written_rows"] == 4 and stats["deleted_rows"] == 0
        assert store.load_state() == state


def test_deletion_and_ledger_middle_change(tmp_path):
    with Store(tmp_path / "staffos.db") as store:
        store.save_state(sample_state())
        state = sample_state()
        state["ledger"][0]["credits"] = 9  # 中段变化：后缀重写保正确
        stats = store.save_state(state)
        assert stats["written_rows"] == 2 and stats["deleted_rows"] == 2
        assert store.load_state() == state
        empty = {"employees": {}, "tasks": {}, "approvals": {}, "audit": [],
                 "ledger": [], "downstream_calls": 0, "seq": 0}
        stats = store.save_state(empty)
        assert stats["deleted_rows"] == 7 and store.load_state() == empty


def test_legacy_db_without_hash_column_backfills(tmp_path):
    db = tmp_path / "staffos.db"
    with Store(db) as store:
        store.save_state(sample_state())
    conn = sqlite3.connect(db)
    for table in ("employees", "tasks", "approvals", "audit", "ledger"):
        conn.execute(f"ALTER TABLE {table} DROP COLUMN content_hash")
    conn.commit(); conn.close()
    with Store(db) as store:
        stats = store.save_state(sample_state())  # 加列+回填，数据无损
        assert stats["written_rows"] > 0 and store.load_state() == sample_state()
        assert store.save_state(sample_state())["written_rows"] == 0


def test_large_state_write_amplification(tmp_path):
    state = {"employees": {}, "tasks": {}, "approvals": {}, "audit": [],
             "ledger": [], "downstream_calls": 0, "seq": 300}
    for i in range(300):
        state["employees"][f"emp-{i}"] = {
            "id": f"emp-{i}", "name": f"员工{i}", "template_id": "customer_service",
            "template_name": "客服员工", "status": "active", "version": "v1.0",
            "created_at": 100.0 + i, "grant": {"tools": ["kb_search"]}}
        state["tasks"][f"task-{i}"] = {
            "id": f"task-{i}", "employee": f"emp-{i}", "message": "退货？",
            "draft": "7天", "citations": [], "confidence": "verified",
            "escalated": False, "events": [], "status": "awaiting_approval",
            "created_at": 100.0 + i}
        state["audit"].append({"seq": i + 1, "ts": 100.0 + i, "event": "tool_call",
                                "employee": f"emp-{i}"})
        state["ledger"].append({"employee": f"emp-{i}", "tool": "kb_search",
                                 "credits": 1, "ts": 100.0 + i, "day": "2026-12-26"})
    with Store(tmp_path / "staffos.db") as store:
        store.save_state(copy.deepcopy(state))
        state["tasks"]["task-7"]["status"] = "delivered"
        stats = store.save_state(state)
        assert stats["total_rows"] == 1200 and stats["written_rows"] == 1
        assert stats["skipped_rows"] == 1199
        assert store.load_state()["tasks"]["task-7"]["status"] == "delivered"


def test_json_store_stats_honest_full_write(tmp_path):
    store = JsonStore(tmp_path / "state.json")
    stats = store.save_state(sample_state())
    assert stats["skipped_rows"] == 0 and stats["written_rows"] == stats["total_rows"] == 7
