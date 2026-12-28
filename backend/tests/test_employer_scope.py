"""批次D：审批/绩效/审计/计费 employer 归属校验，跨雇主同返 404。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient

import app.main as m

client = TestClient(m.app)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "STATE", m.fresh_state())
    monkeypatch.setattr(m, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.delenv("STAFFOS_API_KEY", raising=False)
    m._IDEMPOTENCY_RESULTS.clear()


def hire(employer):
    emp = client.post("/api/employees", json={
        "employer_id": employer, "template_id": "customer_service", "name": "小客"}).json()
    client.post(f"/api/employees/{emp['id']}/exam", params={"employer_id": employer})
    return emp


def task_of(emp, employer):
    return client.post("/api/tasks", json={
        "employer_id": employer, "employee_id": emp["id"], "message": "退货政策"}).json()


def test_approval_decide_cross_employer_404():
    a = hire("emp-a")
    t = task_of(a, "emp-a")
    cross = client.post(f"/api/approvals/{t['approval_id']}/decide", json={
        "decision": "approve", "approval_version": t["approval_version"], "employer_id": "emp-b"})
    assert cross.status_code == 404
    # 跨雇主尝试不得改变审批状态
    assert m.STATE["tasks"][t["id"]]["status"] == "awaiting_approval"
    ok = client.post(f"/api/approvals/{t['approval_id']}/decide", json={
        "decision": "approve", "approval_version": t["approval_version"], "employer_id": "emp-a"})
    assert ok.status_code == 200 and ok.json()["task"]["status"] == "delivered"
    # 不存在与跨雇主同为 404，防枚举
    missing = client.post("/api/approvals/appr-nope/decide", json={
        "decision": "approve", "approval_version": 1, "employer_id": "emp-a"})
    assert missing.status_code == 404


def test_performance_cross_employer_404():
    a = hire("emp-a")
    assert client.get(f"/api/employees/{a['id']}/performance",
                      params={"employer_id": "emp-b"}).status_code == 404
    ok = client.get(f"/api/employees/{a['id']}/performance", params={"employer_id": "emp-a"})
    assert ok.status_code == 200 and ok.json()["employee"] == a["id"]
    # 强制隔离：不传 employer_id 只见 default 租户，他人员工同返 404
    assert client.get(f"/api/employees/{a['id']}/performance").status_code == 404


def test_billing_and_audit_scoped_by_employer():
    a = hire("emp-a")
    b = hire("emp-b")
    task_of(a, "emp-a")
    task_of(b, "emp-b")

    rows_a = client.get("/api/billing", params={"employer_id": "emp-a"}).json()["rows"]
    assert [r["employee"] for r in rows_a] == [a["id"]]
    rows_all = client.get("/api/billing").json()["rows"]
    assert rows_all == []  # 省略只见 default 租户，不再全量泄漏
    assert client.get("/api/billing", params={"employer_id": "nobody"}).json()["rows"] == []

    events_a = client.get("/api/audit", params={"employer_id": "emp-a", "limit": 200}).json()["events"]
    assert events_a and all(e.get("employee") == a["id"] for e in events_a)
    events_b = client.get("/api/audit", params={"employer_id": "emp-b", "limit": 200}).json()["events"]
    assert events_b and all(e.get("employee") == b["id"] for e in events_b)
