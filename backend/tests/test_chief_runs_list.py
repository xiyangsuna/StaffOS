import sys, uuid
sys.path.insert(0, "backend")
from fastapi.testclient import TestClient
from app.main import app

c = TestClient(app)


def _dispatch(message, employer_id=None):
    body = {"message": message, "planner": "rule"}
    if employer_id:
        body["employer_id"] = employer_id
    r = c.post("/api/chief/dispatch", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_runs_list_session_summary_and_plan_restore():
    run = _dispatch("你好")
    body = c.get("/api/chief/runs").json()
    assert body["employer_id"] == "default" and body["total"] >= 1
    item = next(x for x in body["runs"] if x["id"] == run["id"])
    assert item["message"] == "你好" and item["title"] == "你好"
    assert item["plan_id"] == run["plan_id"] and item["status"] == run["status"]
    assert "steps" not in item  # 轻量摘要不塞草稿/事件
    plan = c.get(f"/api/chief/plans/{run['plan_id']}").json()
    assert plan["id"] == run["plan_id"] and plan["message"] == "你好"


def test_runs_list_employer_isolation_and_filters():
    emp = "emp-runs-" + uuid.uuid4().hex[:8]
    other = _dispatch("谢谢", employer_id=emp)
    default_ids = [x["id"] for x in c.get("/api/chief/runs").json()["runs"]]
    assert other["id"] not in default_ids  # 省略参数只见 default，不泄漏
    mine = c.get("/api/chief/runs", params={"employer_id": emp}).json()
    assert [x["id"] for x in mine["runs"]] == [other["id"]]
    assert mine["runs"][0]["employer_id"] == emp
    # 状态过滤 + limit 上限钳制
    filtered = c.get("/api/chief/runs", params={"employer_id": emp,
                                                 "status": "delivered"}).json()
    assert filtered["runs"] == [] and filtered["total"] == 0
    limited = c.get("/api/chief/runs", params={"limit": 1}).json()
    assert len(limited["runs"]) <= 1
    # 跨雇主取计划与不存在同返 404
    assert c.get(f"/api/chief/plans/{other['plan_id']}").status_code == 404
    assert c.get("/api/chief/plans/nope").status_code == 404
    ok = c.get(f"/api/chief/plans/{other['plan_id']}",
               params={"employer_id": emp})
    assert ok.status_code == 200


def test_runs_list_sorted_recent_first():
    a = _dispatch("你好")
    b = _dispatch("谢谢")
    ids = [x["id"] for x in c.get("/api/chief/runs", params={"limit": 100}).json()["runs"]]
    assert ids.index(b["id"]) < ids.index(a["id"])
