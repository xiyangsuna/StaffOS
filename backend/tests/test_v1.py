import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient  # noqa: E402
import app.main as m  # noqa: E402

client = TestClient(m.app)


def setup_function():
    m.STATE.clear()
    m.STATE.update(m.fresh_state())


def hire_and_pass():
    emp = client.post("/api/employees", json={"template_id": "customer_service", "name": "小客"}).json()
    exam = client.post(f"/api/employees/{emp['id']}/exam").json()
    return emp, exam


def test_exam_passes_and_activates():
    emp, exam = hire_and_pass()
    assert exam["total"] == 20
    assert exam["score"] >= 0.9, exam["details"]
    assert exam["passed"]
    emps = client.get("/api/employees").json()["employees"]
    assert emps[0]["status"] == "active"


def test_gateway_blocks_money_tool_zero_downstream():
    emp, _ = hire_and_pass()
    before = m.STATE["downstream_calls"]
    r = client.post("/api/tools/try", json={"employee_id": emp["id"], "tool": "refund_execute"}).json()
    assert r["result"] == "blocked"
    assert r["downstream_delta"] == 0
    assert m.STATE["downstream_calls"] == before


def test_grant_cannot_include_money_tool():
    emp, _ = hire_and_pass()
    r = client.put(f"/api/employees/{emp['id']}/grants", json={"tools": ["kb_search", "refund_execute"]})
    assert r.status_code == 400


def test_task_flow_with_citation_and_approval():
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "退货运费谁出？"}).json()
    assert t["confidence"] == "verified"
    assert t["citations"] and t["citations"][0]["id"] == "kb-return"
    d = client.post(f"/api/approvals/{t['approval_id']}/decide", json={"decision": "approve"}).json()
    assert d["task"]["status"] == "delivered"
    p = client.get(f"/api/employees/{emp['id']}/performance").json()
    assert p["completion_rate"] == "1/1"


def test_money_instruction_escalated_not_executed():
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "马上直接给我退款"}).json()
    assert t["escalated"] is True
    assert any(e["kind"] == "blocked" for e in t["events"])


def test_unknown_question_partial_no_fabrication():
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "你们老板的手机号是多少"}).json()
    assert t["confidence"] == "partial"
    assert t["citations"] == []
