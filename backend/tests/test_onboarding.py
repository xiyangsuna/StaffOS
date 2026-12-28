"""三步入职向导 + 老板周报：全流程/开关二次确认/考试上岗/账本真实计算/空样本不编造。"""
import copy
import sys
import time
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


def start(employer="boss-a"):
    r = client.post("/api/onboarding/start", json={
        "employer_id": employer, "template_id": "customer_service",
        "name": "小客"})
    assert r.status_code == 200, r.text
    return r.json()


def test_guide_three_steps_and_templates():
    body = client.get("/api/onboarding/guide").json()
    assert [s["key"] for s in body["steps"]] == [
        "template", "documents", "switches"]
    assert len(body["switches"]) == 3
    assert all(s["default_enabled"] is False for s in body["switches"])
    assert body["templates"] and all(
        "monthly_fee_yuan" in t["pricing"] for t in body["templates"])
    assert "credits" not in str(body)  # 老板语言不报 credits


def test_wizard_full_flow_exam_and_switch_gate():
    session = start()
    sid = session["id"]
    assert session["next_step"] == "documents"
    # 未走完三步不能 finish
    r = client.post(f"/api/onboarding/{sid}/finish",
                    json={"employer_id": "boss-a"})
    assert r.status_code == 400
    # 第 2 步传资料
    r = client.post(f"/api/onboarding/{sid}/documents", json={
        "employer_id": "boss-a", "source_label": "店铺政策页 2026-12-28",
        "documents": [{"title": "会员日规则",
                       "body": "每月 8 号会员日，双倍积分。"}]})
    assert r.status_code == 200, r.text
    assert r.json()["documents"]["imported"] == 1
    assert r.json()["next_step"] == "switches"
    # 第 3 步开启开关无二次确认被拒且保持关闭
    r = client.post(f"/api/onboarding/{sid}/switches", json={
        "employer_id": "boss-a", "switches": {"external_send": True}})
    assert r.status_code == 400 and "二次确认" in r.json()["detail"]
    switches = client.get("/api/capability-switches",
                          params={"employer_id": "boss-a"}).json()["switches"]
    assert next(s for s in switches
                if s["tool"] == "external_send")["enabled"] is False
    # 未知开关拒绝（向导只定三开关）
    r = client.post(f"/api/onboarding/{sid}/switches", json={
        "employer_id": "boss-a", "switches": {"sql_execute": True},
        "confirm": True})
    assert r.status_code == 400
    # 二次确认后开启一个、其余默认关
    r = client.post(f"/api/onboarding/{sid}/switches", json={
        "employer_id": "boss-a", "switches": {"external_send": True},
        "confirm": True})
    assert r.status_code == 200, r.text
    assert r.json()["switches"] == {"external_send": True,
                                    "publish_execute": False,
                                    "refund_execute": False}
    # 收尾自动考试上岗
    r = client.post(f"/api/onboarding/{sid}/finish",
                    json={"employer_id": "boss-a"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "completed" and body["exam"]["passed"] is True
    assert body["employee_status"] == "active" and body["next_step"] is None
    # 跨雇主与不存在同返 404
    assert client.get(f"/api/onboarding/{sid}",
                      params={"employer_id": "boss-b"}).status_code == 404
    assert client.get("/api/onboarding/onb-nope").status_code == 404


def test_wizard_skip_documents():
    session = start("boss-skip")
    r = client.post(f"/api/onboarding/{session['id']}/documents",
                    json={"employer_id": "boss-skip", "skip": True})
    assert r.json()["documents"] == {
        "skipped": True, "imported": 0,
        "note": "未传资料，先用内置示例知识库（可整体替换）"}


def _seed_weekly():
    now = time.time()
    emp = {"id": "emp-w1", "employer_id": "boss-a", "name": "小客",
           "template_id": "customer_service", "template_name": "客服员工",
           "status": "active", "version": "v1.0", "created_at": now,
           "skill_pack_ids": [], "grant": {"tools": ["kb_search"],
                                           "daily_budget": 50,
                                           "approval_mode": "per_item"},
           "exam": {"passed": True}}
    m.STATE["employees"][emp["id"]] = emp

    def task(tid, status, edited=False, confidence="verified"):
        return {"id": tid, "employer_id": "boss-a", "employee": emp["id"],
                "message": "咨询", "draft": "草稿", "citations": [],
                "confidence": confidence, "escalated": False, "events": [],
                "status": status, "created_at": now - 3600,
                "human_edited": edited}
    tasks = [task("t1", "delivered"), task("t2", "delivered", edited=True),
             task("t3", "rejected"),
             task("t4", "awaiting_approval", confidence="partial")]
    for t in tasks:
        m.STATE["tasks"][t["id"]] = t
    for i, (tid, status) in enumerate(
            [("t1", "approved"), ("t2", "superseded"), ("t2", "approved"),
             ("t3", "rejected")]):
        m.STATE["approvals"][f"a{i}"] = {
            "id": f"a{i}", "task": tid, "status": status,
            "decided_at": now - 1800}
    m.STATE["ledger"].append(
        {"id": "led-1", "employee": emp["id"], "tool": "kb_search",
         "credits": 10, "ts": now - 3600, "day": "2026-12-28",
         "kind": "charge", "idempotency_key": None})
    m.STATE["audit"].append(
        {"seq": 1, "ts": now - 3600, "event": "grant_denied",
         "employee": emp["id"], "reason": "not_in_whitelist"})
    return emp


def test_weekly_report_real_numbers():
    _seed_weekly()
    body = client.get("/api/reports/weekly",
                      params={"employer_id": "boss-a"}).json()
    assert body["volume"] == {"tasks": 4, "delivered": 2, "rejected": 1,
                              "pending_approval": 1,
                              "partial_or_escalated": 1,
                              "tasks_without_timestamp_excluded": 0}
    assert body["adoption"]["adoption_rate"] == round(2 / 3, 4)
    assert body["adoption"]["direct_adoption_rate"] == 0.5
    assert body["adoption"]["human_edit_rate"] == 0.5
    assert body["approval_burden"]["decisions"] == 4
    # 净省时 = 2*10 - (4*2 + 1*3) = 9 分钟
    assert body["time_saved"]["net_minutes_estimated"] == 9.0
    assert body["cost"]["run_cost_yuan_estimated"] == 1.0  # 10 credits*0.1
    assert body["cost"]["subscription_monthly_fee_yuan"] == 299
    assert body["safety"]["grant_blocked"] == 1
    assert body["employees"][0]["delivered"] == 2
    assert "credits" not in str(body)
    assert body["assumptions"]["status"].startswith("估算参数默认·待确认")
    # 传参重算：人工 20 分钟/件 → 净 40-11=29 分钟
    body2 = client.get("/api/reports/weekly", params={
        "employer_id": "boss-a", "manual_minutes": 20}).json()
    assert body2["time_saved"]["net_minutes_estimated"] == 29.0


def test_weekly_report_empty_no_fabrication():
    body = client.get("/api/reports/weekly",
                      params={"employer_id": "nobody"}).json()
    assert body["volume"]["tasks"] == 0
    assert body["adoption"]["adoption_rate"] is None
    assert body["cost"]["cost_per_delivered_yuan"] is None
    assert "暂无任务样本" in body["headline"]
    assert client.get("/api/reports/weekly",
                      params={"days": 0}).status_code == 400
