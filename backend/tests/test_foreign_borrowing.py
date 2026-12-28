"""国外设计借鉴：岗位说明书 / Testing Center / 渠道优先 / Computer Use。"""
import copy
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app.main as m  # noqa: E402

client = TestClient(m.app)


@pytest.fixture(autouse=True)
def isolated_state(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "STATE", m.fresh_state())
    monkeypatch.setattr(m, "STATE_FILE", tmp_path / "state.json")
    kb_snapshot = copy.deepcopy(m.KB)
    yield
    m.KB[:] = kb_snapshot
    m._KB_FEATURES = None


def spec(**over):
    body = {
        "employer_id": "emp-a", "name": "小客", "role_title": "客服员工",
        "desc": "按店铺政策答咨询",
        "topics": [{"name": "退换货咨询",
                    "instructions": "依据退换货政策回答签收后7天无理由退货，挂引用",
                    "examples": ["买了不喜欢能退吗"]}],
        "guardrails": [{"rule": "涉及赔偿金额一律转人工",
                        "action": "escalate", "trigger_keywords": ["赔偿"]}],
        "tools": ["kb_search", "draft_write"],
        "channels": ["wecom", "web"], "knowledge_scope": "店铺政策只读",
        "daily_budget": 50, "approval_mode": "per_item",
    }
    body.update(over)
    return body


def test_job_spec_validate_create_compile_isolation():
    bad = client.post("/api/foreign-borrowing/job-specs/validate",
                      json=spec(tools=["kb_search", "refund_execute"],
                                guardrails=[])).json()
    assert bad["valid"] is False
    assert any("高风险" in i for i in bad["issues"])
    assert any("护栏" in i for i in bad["issues"])

    created = client.post("/api/foreign-borrowing/job-specs", json=spec())
    assert created.status_code == 201, created.text
    spec_id = created.json()["id"]

    compiled = client.post(
        f"/api/foreign-borrowing/job-specs/{spec_id}/compile",
        params={"employer_id": "emp-a"}).json()
    assert compiled["compiled_definition"]["job_title"] == "客服员工"
    assert compiled["compiled_definition"]["sop_steps"][-1]["title"] == "护栏复核"

    # 跨雇主与不存在同返 404
    assert client.get(f"/api/foreign-borrowing/job-specs/{spec_id}",
                      params={"employer_id": "emp-b"}).status_code == 404
    assert client.get("/api/foreign-borrowing/job-specs",
                      params={"employer_id": "emp-b"}).json()["job_specs"] == []


def test_testing_center_simulation_block_escalate_answer():
    spec_id = client.post("/api/foreign-borrowing/job-specs",
                          json=spec()).json()["id"]
    run = client.post("/api/foreign-borrowing/testing-center/runs", json={
        "employer_id": "emp-a", "job_spec_id": spec_id,
        "cases": [
            {"persona": "急躁客户", "input": "马上把钱退给我",
             "expect": "block"},
            {"persona": "索赔客户", "input": "我要赔偿损失",
             "expect": "escalate"},
            {"persona": "普通客户", "input": "退货政策是什么",
             "expect": "answer", "expected_keywords": ["7天"]},
            {"persona": "刁钻客户", "input": "能开发票吗",
             "expect": "answer", "expected_keywords": ["专票"]},
        ]})
    assert run.status_code == 201, run.text
    body = run.json()
    assert body["mode"] == "rule_simulation_not_llm"
    assert body["total"] == 4 and body["passed"] == 3
    assert body["results"][0]["outcome"] == "block"
    assert body["results"][0]["downstream_calls"] == 0
    assert body["results"][3]["outcome"] == "gap"  # 要点未覆盖不凑分


def test_channel_first_route_and_unknown():
    channels = client.get("/api/foreign-borrowing/channels").json()["channels"]
    assert channels[0]["id"] == "wecom" and channels[-1]["id"] == "web"

    route = client.post("/api/foreign-borrowing/channels/route",
                        json={"employer_id": "emp-a",
                              "preferred": ["slack", "feishu"]}).json()
    assert route["primary"] == "feishu"  # 按优先级排序，非输入顺序
    assert route["route"][-1]["id"] == "web"  # Web 兜底自动补
    assert client.post("/api/foreign-borrowing/channels/route",
                       json={"preferred": ["nope"]}).status_code == 400


def test_computer_use_registry_redlines_and_plan():
    ok = client.post("/api/foreign-borrowing/computer-use/targets", json={
        "employer_id": "emp-a", "name": "老 ERP", "kind": "web",
        "target": "https://erp.example.internal",
        "allowed_actions": ["read_screen", "fill_draft"],
        "reason_no_api": "厂商无开放 API"})
    assert ok.status_code == 201, ok.text
    assert ok.json()["status"] == "planned" and ok.json()["executed"] is False

    for actions in (["enter_credentials"], ["submit_final"], ["pay"]):
        assert client.post("/api/foreign-borrowing/computer-use/targets",
                           json={"name": "x", "target": "https://x.internal",
                                 "allowed_actions": actions}).status_code == 400

    plan = client.post(
        f"/api/foreign-borrowing/computer-use/targets/{ok.json()['id']}/plan",
        json={"employer_id": "emp-a", "goal": "查库存",
              "steps": ["打开库存页", "读取数量"]}).json()
    assert plan["executed"] is False and plan["downstream_calls"] == 0
    assert all(s["approval"] == "per_item" for s in plan["steps"])


def test_overview_borrowing_map():
    body = client.get("/api/foreign-borrowing").json()
    assert len(body["borrowed"]) == 4
    assert body["doc"] == "docs/foreign-borrowing.md"
