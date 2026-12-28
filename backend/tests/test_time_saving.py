"""圆桌实施3：绩效省时净值口径（毛省时扣审/改/发，样本与参数来源标注）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.eval.time_saving import compute_time_saving  # noqa: E402


def _task(tid, status, edited=False):
    return {"id": tid, "status": status, "human_edited": edited}


def test_net_saving_deducts_review_edit_send():
    tasks = [_task("t1", "delivered"), _task("t2", "delivered", edited=True),
             _task("t3", "rejected")]
    approvals = [
        {"task": "t1", "status": "approved", "version": 1, "draft": "答复一"},
        {"task": "t2", "status": "superseded", "version": 1, "draft": "原草稿内容"},
        {"task": "t2", "status": "approved", "version": 2, "draft": "原草稿内容改"},
        {"task": "t3", "status": "rejected", "version": 1, "draft": "答复三"},
    ]
    r = compute_time_saving(tasks, approvals)
    assert r["gross_saved_minutes"] == 12.0          # 2 交付 × 6 分钟基线
    assert r["deductions"]["review_minutes"] == 2.0  # 4 次裁决 × 0.5
    assert r["deductions"]["send_minutes"] == 1.0    # 2 交付 × 0.5 人工发送
    assert 0 < r["deductions"]["edit_minutes"] < 3.0  # 小改幅度折算非全额
    assert r["net_saved_minutes"] == round(
        12 - 2 - 1 - r["deductions"]["edit_minutes"], 2)
    assert r["adoption_rate"] == round(2 / 3, 4)
    assert r["direct_adoption_rate"] == 0.5
    assert r["sample_size"] == 3 and r["provisional"] is True
    assert r["params_source"] == "default_pending_confirmation"


def test_no_sample_no_fabricated_rates():
    r = compute_time_saving([], [])
    assert r["net_saved_minutes"] == 0
    assert r["adoption_rate"] is None and r["direct_adoption_rate"] is None
    assert r["net_per_delivered_minutes"] is None and r["provisional"] is True


def test_negative_net_not_clamped_and_employer_params():
    tasks = [_task("t1", "rejected")]
    approvals = [{"task": "t1", "status": "rejected", "version": 1, "draft": "x"}]
    r = compute_time_saving(tasks, approvals, {"review_minutes": 2.0})
    assert r["net_saved_minutes"] == -2.0  # 只审未交付，净值为负如实报
    assert r["params_source"] == "employer_supplied"
    assert r["adoption_rate"] == 0.0


def test_performance_endpoint_includes_time_saving():
    from fastapi.testclient import TestClient
    from app import main as m
    client = TestClient(m.app)
    emp = client.post("/api/employees", json={
        "template_id": "customer_service", "name": "省时口径客服"}).json()
    client.post(f"/api/employees/{emp['id']}/exam")
    task = client.post("/api/tasks", json={
        "employee_id": emp["id"], "message": "退货运费谁承担"}).json()
    client.post(f"/api/approvals/{task['approval_id']}/decide", json={
        "decision": "approve", "approval_version": task["approval_version"]})
    perf = client.get(f"/api/employees/{emp['id']}/performance").json()
    ts = perf["time_saving"]
    assert ts["delivered"] >= 1 and ts["gross_saved_minutes"] >= 6.0
    assert ts["params_source"] == "default_pending_confirmation"
    assert perf["completion_rate"]  # 旧字段不变
