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

def hire(employer="default"):
    return client.post("/api/employees", json={"employer_id": employer, "template_id": "customer_service", "name": "小客"}).json()

def test_corrupt_state_raises_and_preserves(monkeypatch, tmp_path):
    bad = tmp_path / "state.json"; bad.write_text("{损坏", encoding="utf-8")
    monkeypatch.setattr(m, "STATE_FILE", bad)
    with pytest.raises(m.StateCorruptError):
        m.load_state()
    assert bad.read_text(encoding="utf-8") == "{损坏"

def test_sqlite_failure_explicit(monkeypatch, tmp_path):
    blocker = tmp_path / "staffos.db"; blocker.mkdir()  # 目录占位使 SQLite 打开失败
    with pytest.raises(m.StatePersistError):
        m.save()

def test_gateway_failure_reverses_charge():
    emp = hire(); before = m.STATE["downstream_calls"]
    def boom(): raise RuntimeError("downstream down")
    with pytest.raises(RuntimeError):
        m.gateway_call(emp, "kb_search", boom)
    kinds = [e["kind"] for e in m.STATE["ledger"]]
    assert kinds == ["charge", "reversal"]
    assert sum(e["credits"] for e in m.STATE["ledger"]) == 0
    assert m.STATE["downstream_calls"] == before
    assert any(a["event"] == "tool_call_failed" for a in m.STATE["audit"])

def test_idempotency_no_double_charge_or_execute():
    emp = hire(); calls = []
    r1 = m.gateway_call(emp, "kb_search", lambda: calls.append(1) or ["hit"], idempotency_key="k1")
    r2 = m.gateway_call(emp, "kb_search", lambda: calls.append(2) or ["other"], idempotency_key="k1")
    assert r1 == r2 == ["hit"] and calls == [1]
    assert len([e for e in m.STATE["ledger"] if e["kind"] == "charge"]) == 1

def test_idempotency_retry_after_failure_allowed():
    emp = hire()
    with pytest.raises(RuntimeError):
        m.gateway_call(emp, "kb_search", lambda: (_ for _ in ()).throw(RuntimeError("x")), idempotency_key="k2")
    assert m.gateway_call(emp, "kb_search", lambda: "ok", idempotency_key="k2") == "ok"

def test_api_key_guard(monkeypatch):
    monkeypatch.setenv("STAFFOS_API_KEY", "secret-key")
    assert client.get("/api/employees").status_code == 401
    assert client.get("/api/employees", headers={"x-api-key": "wrong"}).status_code == 401
    assert client.get("/api/employees", headers={"x-api-key": "secret-key"}).status_code == 200
    assert client.get("/api/health").status_code == 200

def test_employer_isolation_filter_and_task_404():
    a = hire("emp-a"); hire("emp-b")
    rows = client.get("/api/employees", params={"employer_id": "emp-a"}).json()["employees"]
    assert [r["id"] for r in rows] == [a["id"]]
    client.post(f"/api/employees/{a['id']}/exam", params={"employer_id": "emp-a"})
    cross = client.post("/api/tasks", json={"employer_id": "emp-b", "employee_id": a["id"], "message": "退货政策"})
    assert cross.status_code == 404
    ok = client.post("/api/tasks", json={"employer_id": "emp-a", "employee_id": a["id"], "message": "退货政策"})
    assert ok.status_code == 200 and ok.json()["employer_id"] == "emp-a"
    tasks = client.get("/api/tasks", params={"employer_id": "emp-b"}).json()["tasks"]
    assert tasks == []
