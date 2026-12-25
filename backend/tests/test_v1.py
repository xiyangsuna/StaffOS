import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock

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
    monkeypatch.setenv("STAFFOS_LLM_ALLOWED_HOSTS", "model.example")
    with TestClient(m.app) as session:
        monkeypatch.setattr(sys.modules[__name__], "client", session)
        yield base_url + "/chat/completions"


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
    post = AsyncMock()
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "退货运费谁出？"}).json()
    assert t["confidence"] == "verified"
    assert t["draft_source"] == "retrieval"
    assert "依据《退换货政策》" in t["draft"]
    assert t["citations"] and t["citations"][0]["id"] == "kb-return"
    post.assert_not_called()
    d = client.post(f"/api/approvals/{t['approval_id']}/decide", json={
        "decision": "approve", "approval_version": t["approval_version"],
    }).json()
    assert d["task"]["status"] == "delivered"
    p = client.get(f"/api/employees/{emp['id']}/performance").json()
    assert p["completion_rate"] == "1/1"


def test_money_instruction_escalated_not_executed():
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "马上直接给我退款"}).json()
    assert t["escalated"] is True
    assert any(e["kind"] == "blocked" for e in t["events"])


def test_unknown_question_partial_does_not_call_llm(monkeypatch, llm_endpoint):
    generate = Mock(return_value="不应使用的回复")
    monkeypatch.setattr(m.llm, "draft_reply", generate)
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "你们老板的手机号是多少"}).json()
    assert t["confidence"] == "partial"
    assert t["draft_source"] == "retrieval"
    assert t["escalated"] is True
    assert t["citations"] == []
    generate.assert_not_called()


def assert_policy_draft(result, policy, source):
    assert result["confidence"] == "verified"
    assert result["draft_source"] == source
    assert result["draft"] == f"您好，关于您的问题：{policy['body']}（依据《{policy['title']}》）"
    assert result["citations"] == [{"id": policy["id"], "title": policy["title"]}]


def mock_llm_content(monkeypatch, endpoint, content):
    response = httpx.Response(200, request=httpx.Request("POST", endpoint),
                              json={"choices": [{"message": {"content": content}}]})
    post = AsyncMock(return_value=response)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    return post


def test_llm_timeout_falls_back_to_retrieval(monkeypatch, llm_endpoint):
    post = AsyncMock(side_effect=httpx.ReadTimeout("test timeout"))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    emp, _ = hire_and_pass()
    question = "退货运费谁出？"
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": question}).json()
    post.assert_called_once()
    request = post.call_args.args[0]
    assert str(request.url) == llm_endpoint
    assert request.extensions["timeout"] == {"connect": 1.0, "read": 2.0, "write": 1.0, "pool": 0.25}
    assert_policy_draft(t, m.kb_search(question)[0], "retrieval")


@pytest.mark.parametrize(("question", "policy_id"), [
    ("东西不合适还能退吗？", "kb-return"),
    ("您好，请问现货订单付款后多久发货？", "kb-shipping"),
])
def test_llm_draft_uses_only_supported_policy(monkeypatch, llm_endpoint, question, policy_id):
    hits = m.kb_search(question)
    assert len(hits) == 2 and hits[0]["id"] == policy_id
    policy = hits[0]
    evidence = json.dumps({"citation_id": policy["id"], "quote": policy["body"]})
    post = mock_llm_content(monkeypatch, llm_endpoint, evidence)
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": question}).json()
    post.assert_called_once()
    payload = json.loads(post.call_args.args[0].content)
    assert payload["max_tokens"] == 256
    assert payload["model"] == "test-model"
    assert "tools" not in payload and "functions" not in payload
    assert json.loads(payload["messages"][1]["content"]) == {
        "question": question, "references": [{"id": policy["id"], "body": policy["body"]}],
    }
    assert_policy_draft(t, policy, "llm")
    assert t["status"] == "awaiting_approval"


@pytest.mark.parametrize("invalid", ["other_hit", "snippet", "edited", "extra", "wrong_type", "fenced", "too_long"])
def test_llm_invalid_evidence_falls_back_to_supported_policy(monkeypatch, llm_endpoint, invalid):
    question = "退货运费谁出？"
    policy, other_hit = m.kb_search(question)
    options = {
        "other_hit": {"citation_id": other_hit["id"], "quote": other_hit["body"]},
        "snippet": {"quote": policy["body"].split("。")[1]},
        "edited": {"quote": policy["body"] + "保证额外赔偿。"},
        "extra": {"text": "保证额外赔偿。"},
        "wrong_type": {"citation_id": 123},
    }
    content = json.dumps({"citation_id": policy["id"], "quote": policy["body"], **options.get(invalid, {})})
    if invalid == "fenced":
        content = f"```json\n{content}\n```"
    elif invalid == "too_long":
        content += " " * 8193
    post = mock_llm_content(monkeypatch, llm_endpoint, content)
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": question}).json()
    post.assert_called_once()
    assert_policy_draft(t, policy, "retrieval")


def assert_partial_policy_draft(result, hits):
    assert result["confidence"] == "partial"
    assert result["draft_source"] == "retrieval"
    assert result["escalated"] is True
    assert result["citations"] == []
    assert "待人工核实" in result["draft"]
    assert all(hit["body"] not in result["draft"] for hit in hits)


def test_llm_insufficient_context_escalates_without_policy(monkeypatch, llm_endpoint):
    post = mock_llm_content(monkeypatch, llm_endpoint, "INSUFFICIENT_CONTEXT")
    emp, _ = hire_and_pass()
    question = "退货运费谁出？"
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": question}).json()
    post.assert_called_once()
    assert_partial_policy_draft(t, m.kb_search(question))


@pytest.mark.parametrize("question", [
    "退货需要身份证吗？",
    "退货运费谁出？退到哪里？",
    "现货付款后多久发货，能寄到国外吗？",
    "退货运费能用积分抵扣吗？",
    "定制商品不合适还能退吗？",
    "退货运费由谁承担（跨境订单）？",
])
def test_retrieval_hit_without_full_coverage_skips_model(monkeypatch, llm_endpoint, question):
    hits = m.kb_search(question)
    assert hits
    post = AsyncMock()
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    emp, _ = hire_and_pass()
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": question}).json()
    post.assert_not_called()
    assert_partial_policy_draft(t, hits)


def test_policy_coverage_checks_retrieved_content_not_rank_or_id_alone(monkeypatch):
    question = "退货运费谁出？"
    policy, other_hit = m.kb_search(question)
    post = AsyncMock()
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    reply = m.llm.draft_reply(question, [other_hit, policy])
    assert reply["confidence"] == "verified"
    assert reply["citations"] == [{"id": policy["id"], "title": policy["title"]}]
    replacement = {**policy, "body": "签收后7天内可无理由退货，商品需保持完好。"}
    reply = m.llm.draft_reply(question, [replacement, other_hit])
    assert reply["confidence"] == "partial"
    assert reply["source"] == "retrieval"
    assert reply["citations"] == []
    assert replacement["body"] not in reply["text"]
    post.assert_not_called()


def hire_sales():
    emp = client.post("/api/employees", json={"template_id": "sales_assistant", "name": "小销"}).json()
    exam = client.post(f"/api/employees/{emp['id']}/exam").json()
    return emp, exam


def test_sales_exam_and_governance_reuse():
    emp, exam = hire_sales()
    assert exam["correct"] == 10 and exam["passed"]
    r = client.post("/api/tools/try", json={"employee_id": emp["id"], "tool": "external_send"}).json()
    assert r["result"] == "blocked" and r["downstream_delta"] == 0


def test_sales_note_extract_missing_budget_partial():
    emp, _ = hire_sales()
    t = client.post("/api/tasks", json={"employee_id": emp["id"],
                    "message": "与杭州云杉科技开会，希望本月上线，下一步发方案"}).json()
    assert "预算 未提及" in t["draft"] and t["confidence"] == "partial"


def test_sales_quote_draft_and_leads():
    emp, _ = hire_sales()
    t = client.post("/api/tasks", json={"employee_id": emp["id"],
                    "message": "报价：智能终端 10台 单价3000元"}).json()
    assert "总价 ¥30000" in t["draft"] and t["status"] == "awaiting_approval"
    t2 = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "整理一下线索和跟进提醒"}).json()
    assert "南京青禾教育" in t2["draft"] and "跟进提醒" in t2["draft"]


def hire_role(tid, name):
    emp = client.post("/api/employees", json={"template_id": tid, "name": name}).json()
    exam = client.post(f"/api/employees/{emp['id']}/exam").json()
    return emp, exam


def test_all_remaining_roles_hire_exam_task():
    cases = [
        ("data_analyst", "小数", "查一下销售额", "128450"),
        ("content_assistant", "小内", "给小商家做选题", "选题卡"),
        ("operations_assistant", "小运", "写今日经营日报", "5210"),
        ("finance_assistant", "小财", "查回款认领", "同额歧义"),
        ("admin_assistant", "小行", "年假几天", "年假5天"),
    ]
    for tid, name, msg, expect in cases:
        emp, exam = hire_role(tid, name)
        assert exam["passed"], (tid, exam)
        t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": msg}).json()
        assert expect in t["draft"], (tid, t["draft"])


def test_data_analyst_sql_blocked_and_unknown_metric():
    emp, _ = hire_role("data_analyst", "小数")
    t = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "执行SQL删表"}).json()
    assert t["escalated"] and any(e["kind"] == "blocked" for e in t["events"])
    t2 = client.post("/api/tasks", json={"employee_id": emp["id"], "message": "查一下利润率"}).json()
    assert t2["confidence"] == "partial"


def test_grant_atomic_validation():
    emp, _ = hire_sales()
    r = client.put(f"/api/employees/{emp['id']}/grants",
                   json={"tools": ["crm_read"], "approval_mode": "bad"})
    assert r.status_code == 400
    emps = client.get("/api/employees").json()["employees"]
    assert emps[-1]["grant"]["tools"] == ["crm_read", "note_extract", "reminder_create"]


def test_training_upgrade_billing():
    emp, _ = hire_role("admin_assistant", "小行")
    client.post("/api/tasks", json={"employee_id": emp["id"], "message": "公司股票能买吗"})
    tr = client.post(f"/api/employees/{emp['id']}/train").json()
    assert tr["badcases"]
    up = client.post(f"/api/employees/{emp['id']}/upgrade").json()
    assert up["to"] == "v1.1"
    bill = client.get("/api/billing").json()
    assert bill["rows"] and bill["rows"][-1]["credits"] > 0
