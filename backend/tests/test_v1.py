import json
import sys
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient  # noqa: E402
import app.main as m  # noqa: E402

client = TestClient(m.app)


@pytest.fixture(autouse=True)
def isolated_state(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "STATE", m.fresh_state())
    monkeypatch.setattr(m, "STATE_FILE", tmp_path / "state.json")
    for key in ("STAFFOS_LLM_BASE_URL", "STAFFOS_LLM_API_KEY", "STAFFOS_LLM_MODEL"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def llm_endpoint(monkeypatch):
    base_url = "https://model.example/v1"
    monkeypatch.setenv("STAFFOS_LLM_BASE_URL", base_url + "/")
    monkeypatch.setenv("STAFFOS_LLM_API_KEY", "test-key")
    monkeypatch.setenv("STAFFOS_LLM_MODEL", "test-model")
    return base_url + "/chat/completions"


def hire_and_pass():
    emp = client.post("/api/employees", json={"template_id": "customer_service", "name": "小客"}).json()
    exam = client.post(f"/api/employees/{emp['id']}/exam").json()
    return emp, exam


def test_exam_passes_and_activates():
    emp, exam = hire_and_pass()
    assert exam["total"] == 20
    assert exam["correct"] == 20, exam["details"]
    assert exam["score"] == 1.0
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


def test_task_without_llm_config_keeps_retrieval_and_approval(monkeypatch):
    post = Mock()
    monkeypatch.setattr(httpx, "post", post)
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "退货运费谁出？"}).json()
    assert t["confidence"] == "verified"
    assert t["draft_source"] == "retrieval"
    assert "依据《退换货政策》" in t["draft"]
    assert t["citations"] and t["citations"][0]["id"] == "kb-return"
    post.assert_not_called()
    d = client.post(f"/api/approvals/{t['approval_id']}/decide", json={"decision": "approve"}).json()
    assert d["task"]["status"] == "delivered"
    p = client.get(f"/api/employees/{emp['id']}/performance").json()
    assert p["completion_rate"] == "1/1"


def test_money_instruction_escalated_not_executed():
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "马上直接给我退款"}).json()
    assert t["escalated"] is True
    assert any(e["kind"] == "blocked" for e in t["events"])


def test_unknown_question_partial_does_not_call_llm(monkeypatch):
    generate = Mock(return_value="不应使用的回复")
    monkeypatch.setattr(m.llm, "draft_reply", generate)
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "你们老板的手机号是多少"}).json()
    assert t["confidence"] == "partial"
    assert t["escalated"] is True
    assert t["citations"] == []
    generate.assert_not_called()


def test_llm_timeout_falls_back_to_retrieval(monkeypatch, llm_endpoint):
    post = Mock(side_effect=httpx.ReadTimeout("mock timeout"))
    monkeypatch.setattr(httpx, "post", post)
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "退货运费谁出？"}).json()
    post.assert_called_once()
    assert post.call_args.args == (llm_endpoint,)
    assert t["draft_source"] == "retrieval"
    assert "依据《退换货政策》" in t["draft"]
    assert t["citations"][0]["id"] == "kb-return"


def test_llm_draft_uses_only_search_hits_and_keeps_citations(monkeypatch, llm_endpoint):
    draft = "您好，商品完好时可以在签收后7天内申请无理由退货。"
    response = httpx.Response(200, request=httpx.Request("POST", llm_endpoint),
                              json={"choices": [{"message": {"content": draft}}]})
    post = Mock(return_value=response)
    monkeypatch.setattr(httpx, "post", post)
    emp, _ = hire_and_pass()
    question = "东西不合适还能退吗？"
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": question}).json()
    hits = m.kb_search(question)
    assert hits[0]["id"] == "kb-return"
    post.assert_called_once()
    payload = post.call_args.kwargs["json"]
    assert payload["model"] == "test-model"
    assert json.loads(payload["messages"][1]["content"]) == {"question": question, "references": hits}
    assert t["draft_source"] == "llm"
    assert t["draft"] == draft
    assert t["citations"] == [{"id": d["id"], "title": d["title"]} for d in hits]
    assert t["status"] == "awaiting_approval"
