import json
import sqlite3
import sys
import threading

import pytest

sys.path.insert(0, "backend")
from app.store import JsonStore, Store, StoreError, fresh_state, open_store


def sample_state():
    return {
        "employees": {"emp-1": {
            "id": "emp-1", "name": "小客", "template_id": "customer_service",
            "template_name": "客服员工", "status": "active", "version": "v1.0",
            "created_at": 100.0, "grant": {"tools": ["kb_search"], "daily_budget": 50},
            "exam": {"correct": 20, "total": 20, "passed": True},
            "skill_pack_ids": ["content_creation"]}},
        "tasks": {"task-1": {
            "id": "task-1", "employee": "emp-1", "message": "退货政策？",
            "draft": "7天无理由", "draft_source": None,
            "citations": [{"id": "kb-return"}], "confidence": "verified",
            "escalated": False, "events": [{"seq": 1, "kind": "intent"}],
            "status": "awaiting_approval", "created_at": 101.0,
            "approval_id": "appr-1", "approval_version": 1,
            "skill_pack_id": "content_creation"}},
        "approvals": {"appr-1": {
            "id": "appr-1", "task": "task-1", "status": "pending",
            "draft": "7天无理由", "version": 1, "action": "deliver_in_workbench",
            "content_digest": "abc123"}},
        "audit": [{"seq": 1, "ts": 100.0, "event": "hired", "employee": "emp-1"},
                  {"seq": 2, "ts": 101.0, "event": "tool_call", "employee": "emp-1",
                   "tool": "kb_search", "credits": 1}],
        "ledger": [{"employee": "emp-1", "tool": "kb_search", "credits": 1,
                    "ts": 101.0, "day": "2026-12-26"},
                   {"employee": "emp-1", "tool": "kb_search", "credits": 1,
                    "ts": 99.0}],  # 旧数据无 day
        "downstream_calls": 2, "seq": 2,
    }


def test_roundtrip_lossless(tmp_path):
    with Store(tmp_path / "staffos.db") as store:
        store.save_state(sample_state())
        loaded = store.load_state()
    assert loaded == sample_state()  # extra 字段、缺失字段、day 缺失均无损


def test_wal_and_tables(tmp_path):
    db = tmp_path / "staffos.db"
    with Store(db):
        pass
    conn = sqlite3.connect(db)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"meta", "employees", "tasks", "approvals", "audit", "ledger"} <= tables


def test_fresh_when_nothing_exists(tmp_path):
    with Store(tmp_path / "staffos.db") as store:
        assert store.load_state() == fresh_state()


def test_json_migration_archive_backup_and_idempotent(tmp_path):
    state = sample_state()
    # 旧审批无 version/action/content_digest，迁移须补齐
    state["approvals"]["appr-1"] = {"id": "appr-1", "task": "task-1",
                                    "status": "pending", "draft": "7天无理由"}
    (tmp_path / "state.json").write_text(json.dumps(state, ensure_ascii=False))
    with Store(tmp_path / "staffos.db", tmp_path / "state.json") as store:
        loaded = store.load_state()
    assert loaded["employees"] == state["employees"]
    assert loaded["audit"] == state["audit"] and loaded["seq"] == 2
    appr = loaded["approvals"]["appr-1"]
    assert appr["version"] == 1 and appr["action"] == "deliver_in_workbench"
    assert len(appr["content_digest"]) == 64  # 按 approvals._digest 规则补算
    assert not (tmp_path / "state.json").exists()
    assert list(tmp_path.glob("state.json.migrated-*"))
    assert list(tmp_path.glob("state.json.bak-*"))
    # 二次启动不重复迁移、数据不翻倍
    with Store(tmp_path / "staffos.db", tmp_path / "state.json") as store:
        again = store.load_state()
    assert again == loaded and len(again["audit"]) == 2


def test_corrupt_json_raises_and_preserves_scene(tmp_path):
    bad = tmp_path / "state.json"
    bad.write_text("{损坏的 json")
    with pytest.raises(StoreError, match="已保留现场"):
        Store(tmp_path / "staffos.db", bad)
    assert bad.read_text() == "{损坏的 json"  # 不静默清零、不改现场
    assert not (tmp_path / "staffos.db").exists()  # 不留半成品库


def test_json_rollback_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("STAFFOS_STORE", "json")
    store = open_store(tmp_path)
    assert isinstance(store, JsonStore)
    store.save_state(sample_state())
    assert open_store(tmp_path).load_state() == sample_state()
    (tmp_path / "state.json").write_text("oops")
    with pytest.raises(StoreError):
        open_store(tmp_path).load_state()
    monkeypatch.setenv("STAFFOS_STORE", "bogus")
    with pytest.raises(StoreError):
        open_store(tmp_path)


def test_export_json_rollback_roundtrip(tmp_path):
    with Store(tmp_path / "staffos.db") as store:
        store.save_state(sample_state())
        exported = store.export_json(tmp_path / "state.json")
    assert JsonStore(exported).load_state() == sample_state()


def test_transaction_rollback(tmp_path):
    with Store(tmp_path / "staffos.db") as store:
        store.save_state(sample_state())
        with pytest.raises(RuntimeError):
            with store.transaction() as conn:
                conn.execute("DELETE FROM audit")
                raise RuntimeError("boom")
        assert store.load_state() == sample_state()


def test_concurrent_writers_no_loss(tmp_path):
    db = tmp_path / "staffos.db"
    with Store(db) as store:
        store.save_state(sample_state())

    def writer(n):
        state = sample_state()
        state["seq"] = 100 + n
        with Store(db) as store:
            for _ in range(5):
                store.save_state(state)

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert all(not t.is_alive() for t in threads)
    with Store(db) as store:
        loaded = store.load_state()
    assert loaded["seq"] in {100, 101, 102, 103}  # 任一完整快照，无半写
    assert loaded["employees"] == sample_state()["employees"]
