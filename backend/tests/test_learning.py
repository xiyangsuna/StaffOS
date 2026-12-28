"""考核学习技能：题库分级 / 学习路径 / Badcase 训练题 / 复考升级 / 回滚。"""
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


def hire_pass(packs=None, employer_id="default"):
    emp = client.post("/api/employees", json={
        "template_id": "customer_service", "name": "小客",
        "employer_id": employer_id,
        "skill_pack_ids": packs or []}).json()
    # 日预算默认 50，两次金标考试（组合 24 题/次）会耗尽，先调高再考
    client.put(f"/api/employees/{emp['id']}/grants",
               json={"daily_budget": 500, "employer_id": employer_id})
    exam = client.post(f"/api/employees/{emp['id']}/exam",
                       params={"employer_id": employer_id}).json()
    assert exam["passed"], exam
    return emp


def make_badcases(emp_id):
    """真实任务链路造三类 Badcase：partial / 人工修改 / 被拒。"""
    partial = client.post("/api/tasks", json={
        "employee_id": emp_id, "message": "火星基地怎么去"}).json()
    assert partial["confidence"] == "partial"
    edited = client.post("/api/tasks", json={
        "employee_id": emp_id, "message": "退货运费谁出？"}).json()
    client.post(f"/api/approvals/{edited['approval_id']}/decide", json={
        "decision": "edit", "approval_version": edited["approval_version"],
        "edited_text": "质量问题运费商家承担，无理由退货买家承担。"})
    rejected = client.post("/api/tasks", json={
        "employee_id": emp_id, "message": "质保多久？"}).json()
    client.post(f"/api/approvals/{rejected['approval_id']}/decide", json={
        "decision": "reject",
        "approval_version": rejected["approval_version"]})


def test_bank_grading_and_filters():
    bank = client.get("/api/learning/bank",
                      params={"template_id": "customer_service"}).json()
    assert bank["total"] == 20
    assert bank["counts_by_level"] == {"basic": 10, "advanced": 6, "expert": 4}
    basic = client.get("/api/learning/bank", params={
        "template_id": "customer_service", "level": "basic"}).json()
    assert basic["total"] == 10
    assert all(i["level"] == "basic" and i["expect"] for i in basic["items"])
    assert client.get("/api/learning/bank",
                      params={"level": "hard"}).status_code == 400
    assert client.get("/api/learning/bank",
                      params={"template_id": "nope"}).status_code == 404
    assert client.get("/api/learning/bank").json()["total"] == 50  # 七岗金标


def test_learning_path_and_employee_progress():
    path = client.get("/api/learning/paths/customer_service").json()
    assert [s["stage"] for s in path["stages"]] == ["L1", "L2", "L3"]
    assert client.get("/api/learning/paths/nope").status_code == 404
    emp = hire_pass(packs=["content_creation"])
    mine = client.get(f"/api/learning/employees/{emp['id']}/path").json()
    assert mine["version"] == "v1.0"
    assert mine["skill_versions"] == {"content_creation": "v1"}
    assert mine["stages"][0]["status"] == "done"  # 上岗考试已过
    modules = [mod["id"] for s in mine["stages"] for mod in s["modules"]]
    assert "pack-content_creation" in modules


def test_badcase_training_generated_and_deduped():
    emp = hire_pass()
    make_badcases(emp["id"])
    first = client.post(
        f"/api/learning/employees/{emp['id']}/badcase-training").json()
    assert first["created"] == 3 and first["pending"] == 3
    kinds = {t["kind"]: t for t in first["training"]}
    assert set(kinds) == {"partial", "edited", "rejected"}
    assert kinds["edited"]["expect"] == "质量问题运费商家承担，无理由退货买家承担。"
    assert kinds["rejected"]["level"] == "expert"
    second = client.post(
        f"/api/learning/employees/{emp['id']}/badcase-training").json()
    assert second["created"] == 0 and len(second["training"]) == 3


def test_reexam_gate_learn_upgrade_and_rollback():
    emp = hire_pass(packs=["content_creation"])
    make_badcases(emp["id"])
    blocked = client.post(f"/api/learning/employees/{emp['id']}/reexam",
                          json={})
    assert blocked.status_code == 400  # 未学训练题不许复考
    assert client.get(
        f"/api/learning/employees/{emp['id']}/versions").json()["version"] \
        == "v1.0"
    training = client.post(
        f"/api/learning/employees/{emp['id']}/badcase-training").json()
    bad = client.post(f"/api/learning/employees/{emp['id']}/learn",
                      json={"training_ids": ["nope"]})
    assert bad.status_code == 400
    learned = client.post(f"/api/learning/employees/{emp['id']}/learn", json={
        "training_ids": [t["id"] for t in training["training"]],
        "module_ids": ["badcase-training"]}).json()
    assert learned["learned_training"] == 3 and learned["pending"] == 0
    upgraded = client.post(f"/api/learning/employees/{emp['id']}/reexam",
                           json={}).json()
    assert upgraded["passed"] and upgraded["from"] == "v1.0"
    assert upgraded["to"] == "v1.1"
    assert upgraded["skill_versions"] == {"content_creation": "v2"}
    versions = client.get(
        f"/api/learning/employees/{emp['id']}/versions").json()
    assert len(versions["version_stack"]) == 2
    rolled = client.post(f"/api/learning/employees/{emp['id']}/rollback",
                         json={}).json()
    assert rolled["from"] == "v1.1" and rolled["to"] == "v1.0"
    assert rolled["skill_versions"] == {"content_creation": "v1"}
    history = client.get(
        f"/api/learning/employees/{emp['id']}/versions").json()["history"]
    assert history[-1]["event"] == "rollback"  # 历史只追加
    again = client.post(f"/api/learning/employees/{emp['id']}/rollback",
                        json={})
    assert again.status_code == 400  # 无上一版可回滚


def test_reexam_failure_keeps_version_and_creates_training():
    emp = hire_pass()
    m.KB[:] = []  # 知识库被清空：复考真实答不出，不改题凑分
    m._KB_FEATURES = None
    result = client.post(f"/api/learning/employees/{emp['id']}/reexam",
                         json={}).json()
    assert result["passed"] is False and result["version"] == "v1.0"
    assert result["training_created"] > 0
    path = client.get(f"/api/learning/employees/{emp['id']}/path").json()
    assert path["training_pending"] == result["training_created"]


def test_cross_employer_is_404():
    emp = hire_pass(employer_id="shop-a")
    assert client.get(f"/api/learning/employees/{emp['id']}/path",
                      params={"employer_id": "shop-b"}).status_code == 404
    assert client.post(f"/api/learning/employees/{emp['id']}/reexam",
                       json={"employer_id": "shop-b"}).status_code == 404
    assert client.get(f"/api/learning/employees/{emp['id']}/path",
                      params={"employer_id": "shop-a"}).status_code == 200
