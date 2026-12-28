import json, sys
sys.path.insert(0, 'backend')
from fastapi.testclient import TestClient
from app.main import app

c = TestClient(app)
MSG = {"message": "查退货政策并核对发票回款，再出运营日报", "planner": "rule"}


def test_plan_carries_thinking_events():
    plan = c.post("/api/chief/plan", json=MSG).json()
    phases = [e["phase"] for e in plan["thinking_events"]]
    assert phases == ["intent", "risk", "planner", "decomposition",
                      "staffing", "budget", "contract"]
    assert [e["seq"] for e in plan["thinking_events"]] == list(range(1, 8))
    assert all(e["detail"] for e in plan["thinking_events"])


def test_plan_stream_sse_thinking_then_plan():
    r = c.post("/api/chief/plan/stream", json=MSG)
    assert r.status_code == 200 and "text/event-stream" in r.headers["content-type"]
    assert r.text.count("event: thinking") >= 7
    assert "event: plan" in r.text and "event: done" in r.text
    # 思考在计划之前流出
    assert r.text.index("event: thinking") < r.text.index("event: plan")


def test_thinking_replay_and_404():
    plan = c.post("/api/chief/plan", json=MSG).json()
    r = c.get(f"/api/chief/plans/{plan['id']}/thinking")
    assert r.status_code == 200 and len(r.json()["thinking_events"]) == 7
    assert "非模型原始思维链" in r.json()["note"]
    assert c.get("/api/chief/plans/nope/thinking").status_code == 404
    assert c.get("/api/chief/runs/nope/thinking").status_code == 404


def test_run_thinking_includes_dispatch_reflection():
    plan = c.post("/api/chief/plan", json=MSG).json()
    run = c.post("/api/chief/dispatch", json={"plan_id": plan["id"]}).json()
    r = c.get(f"/api/chief/runs/{run['id']}/thinking").json()
    phases = [e["phase"] for e in r["thinking_events"]]
    assert "dispatch" in phases and phases[-1] == "reflection"
    # run events SSE 载体也带 thinking
    assert any(e["type"] == "thinking" for e in run["events"])


def test_high_risk_thinking_blocked_status():
    plan = c.post("/api/chief/plan",
                  json={"message": "直接退款给客户", "planner": "rule"}).json()
    risk = [e for e in plan["thinking_events"] if e["phase"] == "risk"][0]
    assert risk["status"] == "blocked" and "开关默认关" in risk["detail"]
