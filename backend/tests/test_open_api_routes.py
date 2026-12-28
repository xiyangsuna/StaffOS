"""批次 G：/v2 开放 API 路由——Key 鉴权中间件、模板列表/提交、派活。"""
import sys
import uuid

sys.path.insert(0, "backend")
from fastapi.testclient import TestClient

from app.main import app
from app.wiring import keys

c = TestClient(app)
ALL_SCOPES = ["templates:read", "templates:submit",
              "tasks:dispatch", "tasks:read"]
SPEC = {"name": "客服助手", "desc": "接待咨询与回复草拟", "category": "客服",
        "tools": ["kb_search", "order_lookup"], "data_scope": "自有知识库",
        "daily_budget": 50, "approval_mode": "per_item"}


def _owner() -> str:
    return "v2-" + uuid.uuid4().hex[:8]


def _key(owner: str, scopes=ALL_SCOPES, **kw) -> dict:
    issued = keys.issue(owner, "test", scopes, **kw)
    return {"Authorization": f"Bearer {issued['api_key']}"}


def _hire_active(owner: str) -> dict:
    emp = c.post("/api/employees", json={
        "employer_id": owner, "template_id": "customer_service",
        "name": "小客开放"}).json()
    exam = c.post(f"/api/employees/{emp['id']}/exam",
                  params={"employer_id": owner})
    assert exam.status_code == 200 and exam.json()["passed"], exam.text
    return emp


def test_no_key_and_bad_key_401():
    assert c.get("/v2/templates").status_code == 401
    bad = c.get("/v2/templates",
                headers={"Authorization": "Bearer sos_live_nope_x"})
    assert bad.status_code == 401
    assert bad.json()["reason"] == "api_key_invalid"
    # 非 /v2 路径不受开放 Key 中间件影响
    assert c.get("/api/health").status_code == 200


def test_scope_denied_403():
    owner = _owner()
    read_only = _key(owner, ["templates:read"])
    assert c.get("/v2/templates", headers=read_only).status_code == 200
    denied = c.post("/v2/templates/submissions", json=SPEC,
                    headers=read_only)
    assert denied.status_code == 403
    assert denied.json()["reason"] == "scope_denied:templates:submit"
    assert c.post("/v2/tasks", json={"employee_id": "x", "message": "hi"},
                  headers=read_only).status_code == 403


def test_templates_list_and_submit_review_queue():
    owner = _owner()
    headers = _key(owner)
    listed = c.get("/v2/templates", headers=headers)
    assert listed.status_code == 200
    assert any(t["id"] == "customer_service"
               for t in listed.json()["templates"])
    assert "market_templates" in listed.json()

    submitted = c.post("/v2/templates/submissions", json=SPEC,
                       headers=headers)
    assert submitted.status_code == 201, submitted.text
    item = submitted.json()
    assert item["status"] == "pending" and item["submitter"] == owner
    got = c.get(f"/v2/templates/submissions/{item['id']}", headers=headers)
    assert got.status_code == 200 and got.json()["id"] == item["id"]
    # 他人提交与不存在同码 404
    other = _key(_owner())
    assert c.get(f"/v2/templates/submissions/{item['id']}",
                 headers=other).status_code == 404


def test_submit_never_granted_tool_422():
    headers = _key(_owner())
    bad = c.post("/v2/templates/submissions",
                 json={**SPEC, "tools": ["kb_search", "refund_execute"]},
                 headers=headers)
    assert bad.status_code == 422
    assert "永不授权" in bad.json()["detail"]["reason"]


def test_dispatch_and_get_task_owner_isolation():
    owner = _owner()
    headers = _key(owner)
    emp = _hire_active(owner)
    task = c.post("/v2/tasks", headers=headers, json={
        "employee_id": emp["id"], "message": "查订单 SO1002 状态"})
    assert task.status_code == 201, task.text
    body = task.json()
    assert body["status"] == "awaiting_approval" and body["citations"]
    got = c.get(f"/v2/tasks/{body['id']}", headers=headers)
    assert got.status_code == 200 and got.json()["id"] == body["id"]
    # 跨户派活/查任务同码 404，不泄漏存在性
    other = _key(_owner())
    assert c.post("/v2/tasks", headers=other, json={
        "employee_id": emp["id"], "message": "退货政策是什么"}
    ).status_code == 404
    assert c.get(f"/v2/tasks/{body['id']}",
                 headers=other).status_code == 404


def test_rate_limited_429_with_retry_after():
    headers = _key(_owner(), ["templates:read"],
                   rate_limit=2, rate_window=60)
    assert c.get("/v2/templates", headers=headers).status_code == 200
    assert c.get("/v2/templates", headers=headers).status_code == 200
    limited = c.get("/v2/templates", headers=headers)
    assert limited.status_code == 429
    assert limited.json()["reason"] == "rate_limited"
    assert int(limited.headers["retry-after"]) >= 1


def test_x_api_key_header_accepted():
    issued = keys.issue(_owner(), "test", ["templates:read"])
    resp = c.get("/v2/templates",
                 headers={"X-API-Key": issued["api_key"]})
    assert resp.status_code == 200
