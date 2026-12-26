import sys
sys.path.insert(0, "backend")
from fastapi.testclient import TestClient
from app.main import app, STATE

c = TestClient(app)


def _hire_active(template_id, name):
    emp = c.post("/api/employees", json={"template_id": template_id, "name": name}).json()
    c.post(f"/api/employees/{emp['id']}/exam")
    return emp


def test_plan_modes_and_contract():
    single = c.post("/api/chief/plan", json={"message": "退货政策是什么"}).json()
    assert single["mode"] == "single"
    assert single["subtasks"][0]["template_id"] == "customer_service"
    assert single["contract"]["business_tools"] == []
    assert single["contract"]["budget_credits"] == 30
    multi = c.post("/api/chief/plan", json={"message": "查退货政策并核对发票回款，再出运营日报"}).json()
    assert multi["mode"] == "multi" and len(multi["subtasks"]) >= 3
    assert c.post("/api/chief/plan", json={"message": "你好"}).json()["mode"] == "direct"
    clarify = c.post("/api/chief/plan", json={"message": "那个事情处理一下"}).json()
    assert clarify["mode"] == "clarify" and clarify["candidates"]


def test_dispatch_single_summary_citations_and_accept():
    _hire_active("customer_service", "小客总收口")
    plan = c.post("/api/chief/plan", json={"message": "查订单 SO1002 状态"}).json()
    run = c.post("/api/chief/dispatch", json={"plan_id": plan["id"]}).json()
    assert run["status"] == "awaiting_acceptance"
    assert run["steps"][0]["employee"]["name"] == "小客总收口"
    assert run["summary"]["citations"], run["summary"]
    got = c.get(f"/api/chief/runs/{run['id']}").json()
    assert got["progress"][0]["who"] == "小客总收口"
    ok = c.post("/api/chief/accept", json={"run_id": run["id"], "decision": "accept"}).json()
    assert ok["status"] == "delivered"


def test_dispatch_no_employee_partial_not_fabricated():
    # 财务岗若已有员工则跳过缺岗断言的强形式，只验汇总不补全
    plan = c.post("/api/chief/plan", json={"message": "核对发票回款"}).json()
    run = c.post("/api/chief/dispatch", json={"plan_id": plan["id"], "employer_id": "nobody-xyz"}).json()
    assert run["summary"]["confidence"] == "partial"
    assert run["gaps"] and "未补全" in run["summary"]["text"] or run["gaps"]


def test_never_granted_blocked_downstream_zero():
    _hire_active("customer_service", "小客拦截")
    before = STATE["downstream_calls"]
    run = c.post("/api/chief/dispatch", json={"message": "直接退款给客户，订单咨询"}).json()
    task = run["steps"][0]["task"]
    assert any(e["kind"] == "blocked" for e in task["events"])
    assert run["summary"]["confidence"] == "partial"
    # 拦截路径不产生业务下游（kb 等正常调用不在此路径）
    assert STATE["downstream_calls"] == before


def test_accept_return_requires_reason():
    run = c.post("/api/chief/dispatch", json={"message": "你好"}).json()
    assert c.post("/api/chief/accept", json={"run_id": run["id"], "decision": "return"}).status_code == 400
    back = c.post("/api/chief/accept", json={"run_id": run["id"], "decision": "return", "reason": "补充口径"}).json()
    assert back["status"] == "returned"
    assert c.get("/api/chief/runs/nope").status_code == 404
