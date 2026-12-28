"""并行2持久化收口：Key/审核队列/信任阶梯/知识导入重启可读。

模拟重启 = 从 SQLite load_state() 换入新 STATE 对象，内存对象懒回填；
与 chief 持久化测试同法。隔离 STATE/STATE_FILE 到 tmp，不碰真实数据。
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient  # noqa: E402
import app.main as m  # noqa: E402
from app import persistence_ext, value_batch  # noqa: E402
from app.wiring import keys, reviews  # noqa: E402

client = TestClient(m.app)
SPEC = {"name": "客服助手", "desc": "接待咨询与回复草拟", "category": "客服",
        "tools": ["kb_search"], "data_scope": "自有知识库",
        "daily_budget": 50, "approval_mode": "per_item"}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "STATE", m.fresh_state())
    monkeypatch.setattr(m, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.delenv("STAFFOS_STORE", raising=False)
    monkeypatch.delenv("STAFFOS_API_KEY", raising=False)
    persistence_ext.reset_markers()
    yield tmp_path
    # 还原全局内存，避免污染同进程其他测试
    client.post("/api/value/kb/reset")
    value_batch._trust.clear()
    value_batch._audit_log.clear()
    keys._keys.clear(); keys.audit.clear()
    reviews._items.clear(); reviews.audit.clear()
    persistence_ext.reset_markers()


def _restart():
    """模拟进程重启：状态从 SQLite 重读，内存对象下一次入口懒回填。"""
    m.STATE = m.load_state()


def test_api_key_survives_restart_and_plaintext_not_on_disk(isolated):
    issued = keys.issue("owner-a", "test", ["templates:read"])
    headers = {"Authorization": f"Bearer {issued['api_key']}"}
    assert client.get("/v2/templates", headers=headers).status_code == 200
    # 明文不落盘：状态文件只有哈希
    on_disk = (isolated / "state.json").read_text(encoding="utf-8")
    assert issued["api_key"] not in on_disk
    assert issued["api_key"].split("_", 3)[3] not in on_disk
    _restart()
    assert client.get("/v2/templates", headers=headers).status_code == 200
    listed = keys.list_keys("owner-a")
    assert len(listed) == 1 and listed[0]["id"] == issued["key"]["id"]
    # 撤销落盘后重启仍拒绝，不复活
    keys.revoke(issued["key"]["id"], "owner-a")
    _restart()
    denied = client.get("/v2/templates", headers=headers)
    assert denied.status_code == 401
    assert denied.json()["reason"] == "api_key_revoked"


def test_review_queue_survives_restart(isolated):
    issued = keys.issue("owner-b", "test", ["templates:read", "templates:submit"])
    headers = {"Authorization": f"Bearer {issued['api_key']}"}
    submitted = client.post("/v2/templates/submissions", json=SPEC,
                            headers=headers)
    assert submitted.status_code == 201
    item_id = submitted.json()["id"]
    claimed = reviews.claim_next("reviewer-1")
    assert claimed is not None and claimed.id == item_id
    reviews.decide(item_id, "reviewer-1", approve=True, note="规格合规")
    _restart()
    got = client.get(f"/v2/templates/submissions/{item_id}", headers=headers)
    assert got.status_code == 200
    assert got.json()["status"] == "approved"
    assert got.json()["reviewer"] == "reviewer-1"
    stats = client.get("/api/ext/open-api/reviews/stats").json()
    assert stats["total"] == 1 and stats["by_status"]["approved"] == 1


def test_trust_and_kb_import_survive_restart(isolated):
    for _ in range(2):
        view = client.post("/api/value/trust/emp-1/record",
                           json={"decision": "approved", "threshold": 2}).json()
    assert view["level"] == "graduated_low_risk"
    imported = client.post("/api/value/kb/import", json={
        "employer": "试点店", "source_label": "商家后台导出 2026-12-28",
        "documents": [{"title": "本店退货政策",
                       "body": "本店支持签收后 30 天无理由退货，运费商家承担。"}]})
    assert imported.status_code == 200
    audit_before = client.get("/api/value/audit").json()["count"]
    assert audit_before >= 3
    _restart()
    trust = client.get("/api/value/trust/emp-1").json()
    assert trust["level"] == "graduated_low_risk"
    assert trust["clean_streak"] == 2 and trust["approved"] == 2
    kb = client.get("/api/value/kb").json()
    assert kb["origin"] == "employer_import" and kb["employer"] == "试点店"
    assert kb["documents"][0]["source"] == "商家后台导出 2026-12-28"
    hits = m.kb_search("退货政策")
    assert hits and hits[0]["title"] == "本店退货政策"
    assert client.get("/api/value/audit").json()["count"] == audit_before
    # 重置回示例后重启保持示例口径
    assert client.post("/api/value/kb/reset").json()["origin"] == "sample"
    _restart()
    kb = client.get("/api/value/kb").json()
    assert kb["origin"] == "sample" and kb["count"] == 10


def test_legacy_state_without_ext_keys_compatible(isolated):
    # 旧状态无 extra 键：入口按空状态兼容，不报错不清零
    assert "open_api_keys" not in m.STATE
    assert keys.list_keys("nobody") == []
    assert reviews.stats()["total"] == 0
    assert client.get("/api/value/kb").json()["origin"] == "sample"
    assert client.get("/api/value/trust/emp-new").json()["level"] == "shadow"
