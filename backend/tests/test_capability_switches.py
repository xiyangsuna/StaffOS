"""高风险授权开关：默认关/二次确认/审计/授予+逐项审批/随时关闭/雇主隔离。"""
import copy
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app.main as m  # noqa: E402

client = TestClient(m.app)


@pytest.fixture(autouse=True)
def isolated_state(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "STATE", m.fresh_state())
    monkeypatch.setattr(m, "STATE_FILE", tmp_path / "state.json")
    kb_snapshot = copy.deepcopy(m.KB)
    yield
    m.KB[:] = kb_snapshot
    m._KB_FEATURES = None


def hire(employer_id="default"):
    r = client.post("/api/employees", json={
        "employer_id": employer_id, "template_id": "customer_service", "name": "小客"})
    assert r.status_code == 200, r.text
    return r.json()


def try_tool(emp_id, tool="refund_execute", approved=False):
    return client.post("/api/tools/try", json={
        "employee_id": emp_id, "tool": tool, "approved": approved}).json()


def test_default_off_blocks_zero_downstream():
    emp = hire()
    body = client.get("/api/capability-switches").json()
    assert len(body["switches"]) == 7
    assert all(s["enabled"] is False for s in body["switches"])
    assert all(s["approval_required"] == "per_item" for s in body["switches"])
    got = try_tool(emp["id"], approved=True)
    assert got["result"] == "blocked" and got["downstream_delta"] == 0
    assert "开关未开启" in got["reason"]
    assert m.STATE["downstream_calls"] == 0
    # 开关未开时连授予写入也拒绝
    r = client.put(f"/api/employees/{emp['id']}/grants",
                   json={"tools": ["kb_search", "refund_execute"]})
    assert r.status_code == 400 and "开关未开启" in r.json()["detail"]


def test_enable_requires_second_confirmation_and_audits():
    r = client.put("/api/capability-switches/refund_execute",
                   json={"enabled": True, "actor": "boss"})
    assert r.status_code == 400 and "二次确认" in r.json()["detail"]
    body = client.get("/api/capability-switches").json()
    assert next(s for s in body["switches"]
                if s["tool"] == "refund_execute")["enabled"] is False
    r = client.put("/api/capability-switches/refund_execute",
                   json={"enabled": True, "confirm": True, "actor": "boss",
                         "reason": "大促退款提速"})
    assert r.status_code == 200 and r.json()["enabled"] is True
    audit = client.get("/api/capability-switches/audit").json()["audit"]
    events = [e["event"] for e in audit]
    assert "capability_switch_enable_rejected" in events
    enabled = next(e for e in audit if e["event"] == "capability_switch_enabled")
    assert enabled["tool"] == "refund_execute" and enabled["actor"] == "boss"
    # 状态落 STATE（SQLite 单写持久化口径）
    assert m.STATE["capability_switches"]["default"]["refund_execute"]["enabled"] is True
    # 未知能力 404
    assert client.put("/api/capability-switches/nope",
                      json={"enabled": True, "confirm": True}).status_code == 404


def test_enabled_still_needs_grant_and_per_item_approval():
    emp = hire()
    client.put("/api/capability-switches/external_send",
               json={"enabled": True, "confirm": True, "actor": "boss"})
    # 已开启但未授予员工：仍拦截
    got = try_tool(emp["id"], tool="external_send", approved=True)
    assert got["result"] == "blocked" and got["downstream_delta"] == 0
    # 授予写入放行；含高风险不可完全免审
    r = client.put(f"/api/employees/{emp['id']}/grants", json={
        "tools": ["kb_search", "external_send"], "approval_mode": "none"})
    assert r.status_code == 400 and "逐项审批不可豁免" in r.json()["detail"]
    r = client.put(f"/api/employees/{emp['id']}/grants",
                   json={"tools": ["kb_search", "external_send"]})
    assert r.status_code == 200, r.text
    # 已授予未逐项审批：拦截零下游
    got = try_tool(emp["id"], tool="external_send", approved=False)
    assert got["result"] == "blocked" and "逐项审批" in got["reason"]
    assert m.STATE["downstream_calls"] == 0
    # 开关+授予+逐项审批三者齐：执行
    got = try_tool(emp["id"], tool="external_send", approved=True)
    assert got["result"] == "executed" and got["downstream_delta"] == 1


def test_disable_anytime_immediate_and_employer_isolation():
    emp = hire()
    other = hire(employer_id="other-co")
    # 只给 other-co 开启：default 员工不受影响
    client.put("/api/capability-switches/refund_execute",
               json={"employer_id": "other-co", "enabled": True,
                     "confirm": True, "actor": "boss2"})
    assert try_tool(emp["id"], approved=True)["result"] == "blocked"
    body = client.get("/api/capability-switches",
                      params={"employer_id": "other-co"}).json()
    assert next(s for s in body["switches"]
                if s["tool"] == "refund_execute")["enabled"] is True
    # default 开启+授予+审批可执行，随时关闭（无确认）后立即拦截
    client.put("/api/capability-switches/refund_execute",
               json={"enabled": True, "confirm": True, "actor": "boss"})
    client.put(f"/api/employees/{emp['id']}/grants",
               json={"tools": ["kb_search", "refund_execute"]})
    assert try_tool(emp["id"], approved=True)["result"] == "executed"
    r = client.put("/api/capability-switches/refund_execute",
                   json={"enabled": False, "actor": "boss"})
    assert r.status_code == 200 and r.json()["enabled"] is False
    got = try_tool(emp["id"], approved=True)
    assert got["result"] == "blocked" and got["downstream_delta"] == 0
    events = [e["event"] for e in
              client.get("/api/capability-switches/audit").json()["audit"]]
    assert "capability_switch_disabled" in events
    assert other["employer_id"] == "other-co"
