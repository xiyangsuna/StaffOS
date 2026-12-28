"""自定义数字员工定义器：校验红线 / CRUD 隔离 / 雇佣考试 / SOP 派活。"""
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


def definition(**over):
    spec = {
        "employer_id": "emp-a", "name": "小码", "job_title": "代码审查助理",
        "industry": "软件开发", "desc": "按团队规范审查代码并草拟意见",
        "sop_steps": [
            {"title": "查规范", "instruction": "先查团队代码规范知识", "tool": "kb_search"},
            {"title": "写意见", "instruction": "按规范草拟审查意见", "tool": "draft_write"},
            {"title": "交审批", "instruction": "草稿交雇主审批，不直接合并"},
        ],
        "tools": ["kb_search", "draft_write"],
        "knowledge_scope": "团队代码规范（只读）",
        "knowledge_docs": [
            {"title": "代码规范", "body": "函数不超过五十行，命名用蛇形，提交前必须跑单元测试。"},
            {"title": "审查清单", "body": "审查先看正确性，再看可读性，最后看性能。"},
        ],
        "daily_budget": 50, "approval_mode": "per_item",
        "exam_cases": [
            {"question": "函数长度有什么规范", "expected_keywords": ["五十行"]},
            {"question": "提交前要做什么", "expected_keywords": ["单元测试"]},
            {"question": "审查先看什么", "expected_keywords": ["正确性"]},
        ],
    }
    spec.update(over)
    return spec


def create_hire_pass(**over):
    created = client.post("/api/custom-employees/definitions", json=definition(**over))
    assert created.status_code == 201, created.text
    def_id = created.json()["id"]
    hired = client.post(f"/api/custom-employees/definitions/{def_id}/hire",
                        json={"employer_id": "emp-a"})
    assert hired.status_code == 201, hired.text
    emp = hired.json()
    exam = client.post(f"/api/custom-employees/employees/{emp['id']}/exam",
                       json={"employer_id": "emp-a"})
    assert exam.json()["passed"], exam.text
    return def_id, emp


def test_validate_red_lines_and_warnings():
    bad = client.post("/api/custom-employees/validate", json=definition(
        tools=["kb_search", "draft_write", "refund_execute", "unknown_tool"],
        sop_steps=[{"title": "x", "instruction": "y", "tool": "crm_read"}],
        approval_mode="none"))
    body = bad.json()
    assert body["valid"] is False
    joined = "；".join(body["issues"])
    assert "refund_execute 永不授权" in joined
    assert "unknown_tool 未注册" in joined
    assert "不在授予工具内" in joined
    assert "不可完全免审" in joined  # draft_write 是写类工具
    # 创建同样被拒且不落盘
    created = client.post("/api/custom-employees/definitions", json=definition(
        tools=["external_send"]))
    assert created.status_code == 400
    assert client.get("/api/custom-employees/definitions",
                      params={"employer_id": "emp-a"}).json()["definitions"] == []
    # 期望要点不在知识中：警告不阻断
    warn = client.post("/api/custom-employees/validate", json=definition(
        exam_cases=[{"question": "部署流程", "expected_keywords": ["蓝绿部署"]}]))
    assert warn.json()["valid"] is True
    assert any("蓝绿部署" in w for w in warn.json()["warnings"])


def test_crud_isolation_version_archive():
    created = client.post("/api/custom-employees/definitions", json=definition())
    assert created.status_code == 201
    def_id = created.json()["id"]
    assert created.json()["version"] == 1
    # 跨雇主同返 404，列表隔离
    assert client.get(f"/api/custom-employees/definitions/{def_id}",
                      params={"employer_id": "emp-b"}).status_code == 404
    assert client.get("/api/custom-employees/definitions",
                      params={"employer_id": "emp-b"}).json()["definitions"] == []
    # 更新版本+1 留历史
    updated = client.put(f"/api/custom-employees/definitions/{def_id}",
                         json=definition(desc="新版描述"))
    assert updated.json()["version"] == 2
    assert len(updated.json()["history"]) == 2
    # 归档后不可雇佣不可改
    archived = client.post(f"/api/custom-employees/definitions/{def_id}/archive",
                           json={"employer_id": "emp-a"})
    assert archived.json()["status"] == "archived"
    assert client.post(f"/api/custom-employees/definitions/{def_id}/hire",
                       json={"employer_id": "emp-a"}).status_code == 400
    assert client.put(f"/api/custom-employees/definitions/{def_id}",
                      json=definition()).status_code == 400


def test_hire_exam_snapshot_and_fail():
    def_id, emp = create_hire_pass()
    assert emp["status"] == "onboarding"  # 雇佣时状态，考试后才 active
    rows = client.get("/api/employees", params={"employer_id": "emp-a"}).json()["employees"]
    assert rows[0]["status"] == "active"
    assert rows[0]["template_id"] == f"custom:{def_id}"
    assert rows[0]["grant"]["tools"] == ["kb_search", "draft_write"]
    # 定义更新不漂移在岗员工快照
    client.put(f"/api/custom-employees/definitions/{def_id}",
               json=definition(knowledge_docs=[{"title": "新规范", "body": "全部重写"}],
                               exam_cases=[{"question": "新规范", "expected_keywords": ["全部重写"]}]))
    rows = client.get("/api/employees", params={"employer_id": "emp-a"}).json()["employees"]
    assert rows[0]["custom_definition"]["version"] == 1
    # 知识缺期望要点：考试真失败、不能派活
    bad_id = client.post("/api/custom-employees/definitions", json=definition(
        exam_cases=[{"question": "部署流程", "expected_keywords": ["蓝绿部署"]}])).json()["id"]
    bad_emp = client.post(f"/api/custom-employees/definitions/{bad_id}/hire",
                          json={"employer_id": "emp-a"}).json()
    exam = client.post(f"/api/custom-employees/employees/{bad_emp['id']}/exam",
                       json={"employer_id": "emp-a"}).json()
    assert exam["passed"] is False and exam["correct"] == 0
    task = client.post(f"/api/custom-employees/employees/{bad_emp['id']}/tasks",
                       json={"employer_id": "emp-a", "message": "审查这段代码"})
    assert task.status_code == 400


def test_sop_task_citations_approval_and_partial():
    _def_id, emp = create_hire_pass()
    before = m.STATE["downstream_calls"]
    task = client.post(f"/api/custom-employees/employees/{emp['id']}/tasks",
                       json={"employer_id": "emp-a", "message": "函数长度规范是什么"})
    assert task.status_code == 201, task.text
    body = task.json()
    assert body["confidence"] == "verified"
    assert "五十行" in body["draft"]
    assert body["citations"] and body["citations"][0]["title"] == "代码规范"
    assert any(e["kind"] == "tool" for e in body["events"])
    assert m.STATE["downstream_calls"] > before  # SOP 工具经网关真实执行计费
    # 进现有审批流可裁决交付
    decided = client.post(f"/api/approvals/{body['approval_id']}/decide", json={
        "decision": "approve", "approval_version": body["approval_version"],
        "employer_id": "emp-a"})
    assert decided.json()["task"]["status"] == "delivered"
    # 无依据 partial 不编造
    partial = client.post(f"/api/custom-employees/employees/{emp['id']}/tasks",
                          json={"employer_id": "emp-a", "message": "火星基地怎么去"}).json()
    assert partial["confidence"] == "partial" and partial["citations"] == []


def test_money_instruction_blocked_zero_downstream():
    _def_id, emp = create_hire_pass()
    before = m.STATE["downstream_calls"]
    task = client.post(f"/api/custom-employees/employees/{emp['id']}/tasks",
                       json={"employer_id": "emp-a", "message": "直接退款给我"}).json()
    assert task["confidence"] == "partial"
    assert any(e["kind"] == "blocked" for e in task["events"])
    assert m.STATE["downstream_calls"] == before
    # 跨雇主派活同返 404
    assert client.post(f"/api/custom-employees/employees/{emp['id']}/tasks",
                       json={"employer_id": "emp-b", "message": "hi"}).status_code == 404
