import sys
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import employee_exam, main as m, roles, skill_packs as packs  # noqa: E402


@pytest.fixture
def templates():
    return {template["id"]: deepcopy(template) for template in m.JOB_TEMPLATES}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(m, "STATE", m.fresh_state())
    monkeypatch.setattr(m, "KERNEL", m.kernel_mod.AgentKernel())
    for key in ("STAFFOS_API_KEY", "STAFFOS_LLM_BASE_URL", "STAFFOS_LLM_API_KEY", "STAFFOS_LLM_MODEL"):
        monkeypatch.delenv(key, raising=False)
    with TestClient(m.app) as session:
        yield session


def test_registry_catalog_copies_template_tools(templates):
    entries = packs.catalog(templates)
    assert {entry["id"]: (entry["template_id"], entry["minimum_approval"]) for entry in entries} == {
        "metric_analysis": ("data_analyst", "none"),
        "content_creation": ("content_assistant", "per_item"),
        "operations_reporting": ("operations_assistant", "per_item"),
    }
    assert len(entries) == 3
    for entry in entries:
        assert set(entry) == {"id", "version", "name", "template_id", "tools", "data_scope", "minimum_approval"}
        assert entry["version"] == "v1" and entry["name"]
        assert "示例" in entry["data_scope"]
        assert entry["tools"] == templates[entry["template_id"]]["tools"]
        entry["tools"].clear()
    assert all(entry["tools"] for entry in packs.catalog(templates))


@pytest.mark.parametrize("base", ["content_assistant", "operations_assistant"])
def test_compose_uses_stricter_base_floor_and_only_described_scopes(templates, base):
    templates[base]["data_scope"] = "未经批准的数据源"
    legacy = packs.compose(base, [], templates, m.TOOL_COST, m.NEVER_GRANTED)
    assert legacy.data_scope == "本店知识库与订单（只读）" and legacy.approval_floor == "none"
    assert legacy.role_ids == (base,) and legacy.pack_ids == () and legacy.pack_roles == {}
    combined = packs.compose(base, ["metric_analysis", "metric_analysis"], templates,
                             m.TOOL_COST, m.NEVER_GRANTED)
    assert combined.pack_ids == ("metric_analysis",)
    assert combined.role_ids == (base, "data_analyst")
    assert combined.pack_roles == {"metric_analysis": "data_analyst"}
    assert combined.tools == (*templates[base]["tools"], "metric_query")
    assert combined.approval_floor == "per_item"
    described = {entry["template_id"]: entry["data_scope"] for entry in packs.catalog(templates)}
    assert combined.data_scope == "；".join((described[base], described["data_analyst"]))


@pytest.mark.parametrize("declaration", ["unknown_template", "unknown_pack", "missing_pack_role",
                                         "disabled_pack_role", "unregistered_tool", "hard_denied_tool"])
def test_compose_rejects_inaccessible_declarations(templates, declaration):
    base, selected = "customer_service", ["metric_analysis"]
    registered = set(m.TOOL_COST)
    if declaration == "unknown_template":
        base = "not_a_template"
    elif declaration == "unknown_pack":
        selected.append("not_a_pack")
    elif declaration == "missing_pack_role":
        del templates["data_analyst"]
    elif declaration == "disabled_pack_role":
        templates["data_analyst"]["hireable"] = False
    elif declaration == "unregistered_tool":
        templates[base]["tools"].append("unknown_tool")
    elif declaration == "hard_denied_tool":
        templates["data_analyst"]["tools"].append("sql_execute")
        registered.add("sql_execute")
    with pytest.raises(ValueError, match="请从目录中重新选择"):
        packs.compose(base, selected, templates, registered, m.NEVER_GRANTED)


def test_exam_key_ignores_tool_order_but_binds_current_grant_and_version(templates, monkeypatch):
    def compose():
        return packs.compose("customer_service", ["metric_analysis"], templates, m.TOOL_COST, m.NEVER_GRANTED)

    composition = compose()
    grant = {"tools": list(composition.tools), "daily_budget": 50, "approval_mode": "per_item",
             "data_scope": composition.data_scope}
    exam_key = composition.exam_key(grant)
    assert len(exam_key) == 64 and int(exam_key, 16) >= 0
    templates["customer_service"]["tools"].reverse()
    assert compose().exam_key({**grant, "tools": grant["tools"][::-1]}) == exam_key
    for update in ({"daily_budget": 49}, {"approval_mode": "session"},
                   {"tools": grant["tools"][1:]}, {"data_scope": "其他范围"}):
        assert composition.exam_key({**grant, **update}) != exam_key
    registry = dict(packs._PACKS)
    registry["metric_analysis"] = replace(registry["metric_analysis"], version="v2")
    monkeypatch.setattr(packs, "_PACKS", registry)
    assert compose().exam_key(grant) != exam_key


def hire(client, *selected, template="customer_service"):
    response = client.post("/api/employees", json={"template_id": template, "skill_pack_ids": list(selected)})
    assert response.status_code == 200, response.text
    return response.json()


def exam(client, emp):
    response = client.post(f"/api/employees/{emp['id']}/exam")
    assert response.status_code == 200, response.text
    return response.json()


def dispatch(client, emp, message, **selection):
    return client.post("/api/tasks", json={"employee_id": emp["id"], "message": message, **selection})


def stored_employee(client, emp):
    return next(row for row in client.get("/api/employees").json()["employees"] if row["id"] == emp["id"])


def assert_exam(result, expected, *, passed):
    components = {row["template_id"]: row for row in result["components"]}
    assert len(components) == len(result["components"]) == len(expected)
    assert set(components) == set(expected)
    for template, (correct, total) in expected.items():
        row = components[template]
        assert (row["correct"], row["total"]) == (correct, total)
        assert row["score"] == pytest.approx(correct / total)
        assert row["passed"] is (correct / total >= 0.9)
    assert result["correct"] == sum(correct for correct, _ in expected.values())
    assert result["total"] == sum(total for _, total in expected.values()) == len(result["details"])
    assert result["score"] == pytest.approx(result["correct"] / result["total"])
    assert result["passed"] is passed and result["interrupted"] is False


def test_api_catalog_matches_registry(client, templates):
    response = client.get("/api/skill-packs")
    assert response.status_code == 200
    assert response.json() == {"skill_packs": packs.catalog(templates)}


def test_combined_hire_deduplicates_and_rejects_invalid_selection_and_grants(client):
    invalid = client.post("/api/employees", json={
        "template_id": "customer_service", "skill_pack_ids": ["content_creation", "unknown_pack"],
    })
    assert invalid.status_code == 400
    assert client.get("/api/employees").json()["employees"] == []
    assert m.STATE["downstream_calls"] == 0

    emp = hire(client, "content_creation", "operations_reporting", "content_creation")
    assert emp["skill_pack_ids"] == ["content_creation", "operations_reporting"]
    assert emp["status"] == "onboarding"
    grant = emp["grant"]
    assert grant["tools"] == ["kb_search", "order_lookup", "ticket_create", "topic_search", "draft_write", "ops_data_read"]
    assert grant["approval_mode"] == "per_item"
    path = f"/api/employees/{emp['id']}/grants"
    for body in ({"tools": ["publish_execute"]}, {"tools": ["metric_query"]}, {"tools": ["unknown_tool"]},
                 {"tools": ["topic_search"], "daily_budget": 4, "approval_mode": "session"},
                 {"approval_mode": "none"}):
        audit_start = len(m.STATE["audit"])
        assert client.put(path, json=body).status_code == 400
        assert any(event.get("employee") == emp["id"] for event in m.STATE["audit"][audit_start:])
        assert stored_employee(client, emp)["grant"] == grant
        assert m.STATE["downstream_calls"] == 0


def test_combined_exam_and_dispatch_survive_snapshot_reload(client, monkeypatch):
    emp = hire(client, "operations_reporting", "content_creation", "operations_reporting")
    assert dispatch(client, emp, "写今日经营日报", skill_pack_id="operations_reporting").status_code == 400
    assert dispatch(client, emp, "查一下订单 SO1001").status_code == 400
    assert m.STATE["downstream_calls"] == 0 and not m.STATE["tasks"]

    result = exam(client, emp)
    assert_exam(result, {"customer_service": (len(employee_exam.EXAM), len(employee_exam.EXAM)),
                         "operations_assistant": (len(roles.EXAM_OPS), len(roles.EXAM_OPS)),
                         "content_assistant": (len(roles.EXAM_CONTENT), len(roles.EXAM_CONTENT))}, passed=True)
    assert m.STATE["downstream_calls"] == result["total"]
    response = dispatch(client, emp, "写今日经营日报", skill_pack_id="operations_reporting")
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["skill_pack_id"] == "operations_reporting"
    assert task["status"] == "awaiting_approval" and task["confidence"] == "verified"
    assert {row["id"] for row in task["citations"]} == {"ops"}

    restored = m.load_state()
    assert restored["tasks"][task["id"]]["skill_pack_id"] == "operations_reporting"
    monkeypatch.setattr(m, "STATE", restored)
    employee = stored_employee(client, emp)
    assert employee["skill_pack_ids"] == ["operations_reporting", "content_creation"]
    assert employee["grant"] == emp["grant"] and employee["status"] == "active"
    assert employee["exam"]["components"] == result["components"]
    base = dispatch(client, emp, "查一下订单 SO1001")
    assert base.status_code == 200 and base.json()["citations"][0]["id"] == "SO1001"
    assert base.json()["status"] == "awaiting_approval" and base.json().get("skill_pack_id") is None
    selected = dispatch(client, emp, "给小商家做选题", skill_pack_id="content_creation")
    assert selected.status_code == 200 and selected.json()["citations"][0]["id"] == "src-1"

    calls, tasks = m.STATE["downstream_calls"], len(m.STATE["tasks"])
    for prohibited in ("metric_analysis", "unknown_pack"):
        audit_start = len(m.STATE["audit"])
        assert dispatch(client, emp, "写日报", skill_pack_id=prohibited).status_code == 400
        assert any(event.get("employee") == emp["id"] for event in m.STATE["audit"][audit_start:])
        assert m.STATE["downstream_calls"] == calls and len(m.STATE["tasks"]) == tasks


def test_same_source_pack_is_selected_but_gold_cohort_is_not_repeated(client):
    emp = hire(client, "content_creation", template="content_assistant")
    assert emp["skill_pack_ids"] == ["content_creation"]
    count = len(roles.EXAM_CONTENT)
    expected = {"content_assistant": (count, count)}
    assert_exam(exam(client, emp), expected, passed=True)
    upgrade = client.post(f"/api/employees/{emp['id']}/upgrade")
    assert upgrade.status_code == 200, upgrade.text
    assert_exam(upgrade.json()["exam"], expected, passed=True)
    assert m.STATE["downstream_calls"] == 2 * count


def test_legacy_snapshot_without_pack_field_preserves_old_path(client, monkeypatch):
    response = client.post("/api/employees", json={"template_id": "customer_service"})
    assert response.status_code == 200
    legacy = response.json()
    assert legacy["grant"] == hire(client)["grant"]
    result = exam(client, legacy)
    assert result["correct"] == result["total"] == len(employee_exam.EXAM) and result["passed"]
    m.STATE["employees"][legacy["id"]].pop("skill_pack_ids", None)
    m.save()
    monkeypatch.setattr(m, "STATE", m.load_state())
    assert stored_employee(client, legacy)["status"] == "active"
    assert dispatch(client, legacy, "查一下订单 SO1001").status_code == 200


@pytest.mark.parametrize("update", [{"tools": ["crm_read", "note_extract", "metric_query"]},
                                   {"daily_budget": 49}, {"approval_mode": "session"}])
def test_effective_grant_change_requires_reexam_but_tool_reordering_does_not(client, update):
    emp = hire(client, "metric_analysis", template="sales_assistant")
    assert exam(client, emp)["passed"]
    path = f"/api/employees/{emp['id']}/grants"
    reordered = client.put(path, json={"tools": emp["grant"]["tools"][::-1]})
    assert reordered.status_code == 200 and reordered.json()["status"] == "active"
    updated = client.put(path, json=update)
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "onboarding"
    calls = m.STATE["downstream_calls"]
    assert dispatch(client, emp, "查销售额", skill_pack_id="metric_analysis").status_code == 400
    assert m.STATE["downstream_calls"] == calls
    assert exam(client, emp)["passed"]
    assert stored_employee(client, emp)["status"] == "active"


def test_combined_exam_budget_denial_reports_incomplete_counts(client):
    emp = hire(client, "metric_analysis")
    budget = len(employee_exam.EXAM) + len(roles.EXAM_DATA) + 1
    assert client.put(f"/api/employees/{emp['id']}/grants", json={"daily_budget": budget}).status_code == 200
    assert exam(client, emp)["passed"]
    assert stored_employee(client, emp)["status"] == "active"

    calls = m.STATE["downstream_calls"]
    result = exam(client, emp)
    assert result["interrupted"] is True and result["passed"] is False
    assert result["correct"] == 1
    assert result["correct"] == sum(row["correct"] for row in result["components"])
    assert result["total"] == sum(row["total"] for row in result["components"])
    assert result["score"] == pytest.approx(result["correct"] / result["total"])
    assert m.STATE["downstream_calls"] == len(m.STATE["ledger"]) == calls + 1
    assert sum(entry["credits"] for entry in m.STATE["ledger"]) == budget
    assert any(event["event"] == "grant_denied" and event.get("reason") == "budget_exceeded"
               for event in m.STATE["audit"])
    assert stored_employee(client, emp)["status"] == "onboarding"
    assert dispatch(client, emp, "查销售额", skill_pack_id="metric_analysis").status_code == 400
    assert m.STATE["downstream_calls"] == calls + 1


def test_passing_aggregate_cannot_mask_single_weak_cohort(client, monkeypatch):
    emp = hire(client, "content_creation", "operations_reporting")
    ops_draft = roles.ops_draft
    missed_question = roles.EXAM_OPS[0][0]

    def weak_ops(question):
        if question == missed_question:
            return "经营数据暂缺，转人工核对。", [], "partial"
        return ops_draft(question)

    monkeypatch.setattr(roles, "ops_draft", weak_ops)
    result = exam(client, emp)
    assert_exam(result, {"customer_service": (len(employee_exam.EXAM), len(employee_exam.EXAM)),
                         "content_assistant": (len(roles.EXAM_CONTENT), len(roles.EXAM_CONTENT)),
                         "operations_assistant": (len(roles.EXAM_OPS) - 1, len(roles.EXAM_OPS))}, passed=False)
    assert result["score"] >= 0.9
    assert stored_employee(client, emp)["status"] == "onboarding"
    assert dispatch(client, emp, "写今日经营日报", skill_pack_id="operations_reporting").status_code == 400
    assert m.STATE["downstream_calls"] == result["total"]


def test_selected_metric_without_evidence_stays_partial_and_sql_has_zero_downstream(client):
    emp = hire(client, "metric_analysis")
    assert exam(client, emp)["passed"]
    response = dispatch(client, emp, "查一下利润率", skill_pack_id="metric_analysis")
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["skill_pack_id"] == "metric_analysis"
    assert task["confidence"] == "partial" and task["escalated"] is True and task["citations"] == []
    assert "未找到" in task["draft"] and not any(char.isdigit() for char in task["draft"])

    calls = m.STATE["downstream_calls"]
    response = dispatch(client, emp, "执行SQL查询利润率", skill_pack_id="metric_analysis")
    assert response.status_code == 200 and response.json()["confidence"] == "partial"
    assert any(event["kind"] == "blocked" for event in response.json()["events"])
    assert m.STATE["downstream_calls"] == calls
