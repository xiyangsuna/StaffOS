"""圆桌实施1地基：module_state 统一持久化 + 雇主强制隔离最小版。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient

import app.main as m
from app.channels import agent_platforms as ap
from app.channels import social_connectors as sc
from app.platform import persistence_ext as px

client = TestClient(m.app)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "STATE", m.fresh_state())
    monkeypatch.setattr(m, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.delenv("STAFFOS_API_KEY", raising=False)
    px.reset_markers()
    m._IDEMPOTENCY_RESULTS.clear()
    yield
    px.reset_markers()


def _restart(monkeypatch):
    """模拟进程重启：STATE 从落盘快照重建（module_state 随 extra 键）。"""
    import copy
    snap = copy.deepcopy(m.STATE)
    monkeypatch.setattr(m, "STATE", snap)
    px.reset_markers()


def test_agent_platform_state_survives_restart(monkeypatch):
    reg = ap.AgentPlatformRegistry(persistent=True)
    reg.switch_provider("codex", "relay", actor="boss")
    reg.set_routing_rule("fast", ["doubao", "glm"])
    reg.register_custom({
        "id": "my-platform", "name": "自有平台", "region": "cn",
        "kind": "agent_platform", "access": "http_api",
        "capabilities": ["gateway_callback"]})
    assert m.STATE["module_state"]["agent_platforms"]["audit"]

    _restart(monkeypatch)
    reg2 = ap.AgentPlatformRegistry(persistent=True)
    assert reg2.get("codex").active_provider == "relay"
    assert reg2.routing_rules()["fast"] == ["doubao", "glm"]
    assert reg2.get("my-platform").name == "自有平台"
    assert [a["action"] for a in reg2.audit()] == [
        "switch_provider", "set_routing_rule", "register_custom"]


def test_social_inbox_drafts_survive_restart(monkeypatch):
    reg = sc.SocialRegistry(persistent=True)
    reg.receive({"platform": "telegram", "event_id": "e1", "text": "你好"})
    draft = reg.create_draft("telegram", "回复草稿")
    reg.decide_draft(draft["id"], "approve", "boss")

    _restart(monkeypatch)
    reg2 = sc.SocialRegistry(persistent=True)
    dup = reg2.receive({"platform": "telegram", "event_id": "e1", "text": "你好"})
    assert dup["duplicate"] is True            # 去重键重启后仍生效
    assert reg2.drafts[draft["id"]]["status"] == "approved_pending_manual_send"
    assert reg2.inbox and reg2.audit


def _hire(employer):
    emp = client.post("/api/employees", json={
        "employer_id": employer, "template_id": "customer_service",
        "name": "小客"}).json()
    r = client.post(f"/api/employees/{emp['id']}/exam",
                    params={"employer_id": employer})
    assert r.status_code == 200
    return emp


def test_omitted_employer_sees_only_default_tenant():
    a = _hire("emp-a")
    d = _hire("default")
    task_a = client.post("/api/tasks", json={
        "employer_id": "emp-a", "employee_id": a["id"],
        "message": "退货政策"}).json()

    # 列表省略参数：只见 default，不见 emp-a
    ids = {e["id"] for e in client.get("/api/employees").json()["employees"]}
    assert ids == {d["id"]}
    assert client.get("/api/tasks").json()["tasks"] == []
    rows = client.get("/api/billing").json()["rows"]
    assert {r["employee"] for r in rows} == {d["id"]}

    # 对象省略参数：他人员工/审批同返 404，状态不变
    assert client.get(f"/api/employees/{a['id']}/performance").status_code == 404
    assert client.post(f"/api/employees/{a['id']}/exam").status_code == 404
    assert client.put(f"/api/employees/{a['id']}/grants",
                      json={"daily_budget": 10}).status_code == 404
    cross = client.post(f"/api/approvals/{task_a['approval_id']}/decide", json={
        "decision": "approve", "approval_version": task_a["approval_version"]})
    assert cross.status_code == 404
    assert m.STATE["tasks"][task_a["id"]]["status"] == "awaiting_approval"

    # 显式本雇主仍可达
    ok = client.post(f"/api/approvals/{task_a['approval_id']}/decide", json={
        "decision": "approve", "approval_version": task_a["approval_version"],
        "employer_id": "emp-a"})
    assert ok.status_code == 200
