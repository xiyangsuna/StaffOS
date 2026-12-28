import sys, time; sys.path.insert(0, 'backend')
from fastapi.testclient import TestClient
from app.main import app, STATE
from app.chief import recover_stale_runs
c = TestClient(app)

def _mk_run(status="running", age=9999):
    rid = "run-test-" + str(int(time.time()*1000))
    STATE.setdefault("chief_runs", {})[rid] = {
        "id": rid, "plan_id": "p", "mode": "single", "status": status,
        "steps": [{"id": "sub-1", "template_name": "客服员工", "status": "dispatching", "employee": None, "task": None}],
        "gaps": [], "created_at": time.time()-age, "updated_at": time.time()-age, "events": []}
    return rid

def test_recovery_marks_partial():
    rid = _mk_run()
    assert rid in recover_stale_runs(timeout_seconds=60)
    run = STATE["chief_runs"][rid]
    assert run["status"] == "partial" and run["steps"][0]["status"] == "interrupted"
    assert run["summary"]["confidence"] == "partial" and run["events"][-1]["type"] == "recovered_partial"

def test_fresh_running_not_recovered():
    rid = _mk_run(age=1)
    assert rid not in recover_stale_runs(timeout_seconds=60)
    assert STATE["chief_runs"][rid]["status"] == "running"

def test_sse_events_terminal():
    rid = _mk_run()
    recover_stale_runs(timeout_seconds=60)
    r = c.get(f"/api/chief/runs/{rid}/events")
    assert r.status_code == 200 and "text/event-stream" in r.headers["content-type"]
    assert "recovered_partial" in r.text and "event: done" in r.text

def test_sse_404_and_recover_endpoint():
    assert c.get("/api/chief/runs/nope/events").status_code == 404
    assert c.post("/api/chief/recover").status_code == 200
