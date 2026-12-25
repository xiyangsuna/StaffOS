import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier

import pytest

from test_v1 import client, hire_and_pass, isolated_state, m  # noqa: F401


def create_task(employee, message="查一下订单 SO1001"):
    response = client.post("/api/tasks", json={"employee_id": employee["id"], "message": message})
    assert response.status_code == 200
    return response.json()


def decide(task, decision="approve", **fields):
    return client.post(f"/api/approvals/{task['approval_id']}/decide", json={
        "decision": decision, "approval_version": task["approval_version"], **fields,
    })


def performance(employee):
    return client.get(f"/api/employees/{employee['id']}/performance").json()


def test_employee_performance_matches_details_with_reload(monkeypatch):
    first, _ = hire_and_pass()
    second, _ = hire_and_pass()
    assert performance(first)["completion_rate"] == "0/0"
    assert performance(first)["human_edit_rate"] == "0/0"
    blocked = client.post("/api/tools/try", json={"employee_id": first["id"], "tool": "external_send"})
    assert blocked.json()["downstream_delta"] == 0
    edited = create_task(first)
    rejected = create_task(first)
    create_task(second)
    assert performance(first)["completion_rate"] == "0/2"
    edited = decide(edited, "edit", edited_text="请雇主核验后处理").json()["task"]
    assert decide(edited).status_code == 200
    assert decide(rejected, "reject").status_code == 200
    emp_id = first["id"]
    details = [t for t in m.STATE["tasks"].values() if t["employee"] == emp_id]
    used = sum(e["credits"] for e in m.STATE["ledger"] if e["employee"] == emp_id)
    p = performance(first)
    assert p["tasks_total"] == len(details) == 2
    assert p["completion_rate"] == "1/2" and p["human_edit_rate"] == "1/1"
    assert p["credits_used"] == used == 22 and p["grant_blocked"] == 1
    assert performance(second)["completion_rate"] == "0/1"
    monkeypatch.setattr(m, "STATE", m.load_state())
    assert performance(first) == p


def test_warm_perf_reads_no_global_history_and_budget_stays_daily(monkeypatch):
    state = m.fresh_state()
    employee = {"id": "target", "status": "active", "exam": None,
                "grant": {"tools": ["kb_search"], "daily_budget": 1, "approval_mode": "per_item"}}
    state["employees"]["target"] = employee
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    for number in range(1000):
        other = f"other-{number}"
        state["tasks"][other] = {"id": other, "employee": other, "status": "delivered"}
        state["ledger"].append({"employee": other, "credits": 1, "day": date.today().isoformat()})
        state["audit"].append({"event": "grant_denied", "employee": other})
    state["ledger"].append({"employee": "target", "credits": 9, "day": yesterday})
    monkeypatch.setattr(m, "STATE", state)
    assert performance(employee)["credits_used"] == 9

    class NoScanList(list):
        def __iter__(self):
            pytest.fail("不应扫描全局列表")

    class NoScanTasks(dict):
        def values(self):
            pytest.fail("不应扫描全局任务")

    state.update(tasks=NoScanTasks(state["tasks"]), audit=NoScanList(state["audit"]),
                 ledger=NoScanList(state["ledger"]))
    monkeypatch.setattr(m, "save", lambda: None)
    assert m.gateway_call(employee, "kb_search", lambda: "已查询") == "已查询"
    with pytest.raises(m.GrantDenied, match="预算超限"):
        m.gateway_call(employee, "kb_search", lambda: pytest.fail("超预算不应调用"))
    result = performance(employee)
    assert result["completion_rate"] == "0/0" and result["credits_used"] == 10
    assert result["grant_blocked"] == 1 and result["downstream_calls"] == 1


def test_edit_requires_current_approval_and_binds_content(monkeypatch):
    employee, _ = hire_and_pass()
    first = create_task(employee)
    assert first["approval_version"] == 1
    assert client.post(f"/api/approvals/{first['approval_id']}/decide", json={"decision": "approve"}).status_code == 422
    assert decide(first, approval_version=2).status_code == 409
    calls = m.STATE["downstream_calls"]
    result = decide(first, "edit", edited_text="修改后的站内草稿").json()
    assert result["approval"]["status"] == "superseded"
    assert result["approval"]["draft"] == first["draft"]
    assert result["approval"]["decided_by"] == "employer" and result["approval"]["decided_at"] > 0
    second = result["task"]
    assert second["approval_id"] != first["approval_id"] and second["approval_version"] == 2
    assert second["status"] == "awaiting_approval" and second["citations"] == []
    assert performance(employee)["human_edit_rate"] == "0/0"
    assert decide(first).status_code == 409
    monkeypatch.setattr(m, "STATE", m.load_state())
    response = decide(second)
    assert response.status_code == 200 and response.json()["task"]["status"] == "delivered"
    assert response.json()["approval"]["action"] == "deliver_in_workbench"
    assert performance(employee)["human_edit_rate"] == "1/1"
    assert decide(second).status_code == 409 and m.STATE["downstream_calls"] == calls


@pytest.mark.parametrize("field", ["draft", "employee", "action", "digest"])
def test_mismatched_content_cannot_be_approved(field):
    employee, _ = hire_and_pass()
    task = create_task(employee)
    if field in {"action", "digest"}:
        key = "action" if field == "action" else "content_digest"
        m.STATE["approvals"][task["approval_id"]][key] = "已变更"
    else:
        m.STATE["tasks"][task["id"]][field] = "已变更"
    assert decide(task).status_code == 409
    assert not any(a["event"] == "approval_decided" for a in m.STATE["audit"])


def test_legacy_pending_checked_before_initializing(monkeypatch):
    employee, _ = hire_and_pass()
    good, bad = create_task(employee), create_task(employee)
    state = json.loads(m.STATE_FILE.read_text())
    for task in (good, bad):
        del state["tasks"][task["id"]]["approval_version"]
        for key in ("version", "content_digest", "action"):
            del state["approvals"][task["approval_id"]][key]
    state["tasks"][bad["id"]]["draft"] = "与旧快照不一致"
    m.STATE_FILE.write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr(m, "STATE", m.load_state())
    assert decide(bad).status_code == 409
    assert decide(good).json()["approval"]["version"] == 1


def test_parallel_approval_only_one_effect():
    employee, _ = hire_and_pass()
    task = create_task(employee)
    before = m.STATE["downstream_calls"]
    barrier = Barrier(2)

    def concurrent_decide():
        barrier.wait(timeout=5)
        return decide(task).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(concurrent_decide) for _ in range(2)]
        assert sorted(f.result(timeout=10) for f in jobs) == [200, 409]
    assert m.STATE["downstream_calls"] == before
    assert sum(a["event"] == "approval_decided" for a in m.STATE["audit"]) == 1
    assert m.load_state()["tasks"][task["id"]]["status"] == "delivered"


def test_failed_approval_write_does_not_publish_decision(monkeypatch):
    employee, _ = hire_and_pass()
    task = create_task(employee)
    original = m.STATE_FILE.read_bytes()

    def fail(*_):
        raise OSError("test write failure")

    with monkeypatch.context() as context:
        context.setattr(m, "write_snapshot", fail)
        assert decide(task).status_code == 503
    assert m.STATE_FILE.read_bytes() == original
    assert m.STATE["approvals"][task["approval_id"]]["status"] == "pending"
    assert performance(employee)["completion_rate"] == "0/1"
    assert decide(task).status_code == 200
