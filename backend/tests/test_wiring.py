"""接线测试：/api/ext/* 全部端点 + /api/modules 全 wired。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient  # noqa: E402
import app.main as m  # noqa: E402

client = TestClient(m.app)


def test_identity_create_employer_and_team():
    r = client.post("/api/ext/identity/employer",
                    json={"name": "测试企业", "team": "客服组", "owner": "boss"})
    assert r.status_code == 200
    data = r.json()
    assert data["employer"]["name"] == "测试企业"
    assert data["employer"]["id"]
    assert data["team"]["employer_id"] == data["employer"]["id"]
    assert data["team"]["name"] == "客服组"
    assert data["team"]["members"] == {"boss": "owner"}


def test_tools_list_includes_grantable_and_never_granted():
    r = client.get("/api/ext/tools")
    assert r.status_code == 200
    tools = {t["name"]: t for t in r.json()["tools"]}
    assert tools["kb_search"]["grantable"] is True
    assert tools["refund_execute"]["grantable"] is False
    assert tools["external_send"]["grantable"] is False


def test_validate_grant_blocks_never_granted():
    r = client.post("/api/ext/tools/validate-grant",
                    json={"tools": ["kb_search", "refund_execute", "external_send",
                                    "sql_execute", "post_payment"]})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is False
    joined = "；".join(data["errors"])
    for tool in ("refund_execute", "external_send", "sql_execute", "post_payment"):
        assert tool in joined
    assert "永不授权" in joined


def test_validate_grant_ok_for_legal_tools():
    r = client.post("/api/ext/tools/validate-grant",
                    json={"tools": ["kb_search", "order_lookup"]})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "errors": []}


def test_eval_gate_pass_and_fail():
    ok = client.post("/api/ext/eval/gate", json={"metrics": {
        "accuracy": 0.95, "citation_coverage": 0.97,
        "unauthorized_block_rate": 1.0}})
    assert ok.status_code == 200
    assert ok.json()["passed"] is True
    assert ok.json()["failures"] == []

    bad = client.post("/api/ext/eval/gate", json={"metrics": {"accuracy": 0.5}})
    assert bad.status_code == 200
    assert bad.json()["passed"] is False
    assert bad.json()["failures"]  # 缺指标/低于阈值逐条列出，不静默放行


def test_eval_judge_calibration():
    r = client.post("/api/ext/eval/judge",
                    json={"human": [1, 0, 1, 1], "judge": [1, 0, 1, 1]})
    assert r.status_code == 200
    data = r.json()
    assert data["n"] == 4
    assert data["agreement"] == 1.0
    assert data["trusted"] is True


def test_observability_metrics_shape():
    r = client.get("/api/ext/observability/metrics")
    assert r.status_code == 200
    data = r.json()
    assert "task_count" in data["metrics"]
    assert "latency_ms" in data["metrics"]
    assert isinstance(data["alerts"], list)


def test_templates_market_list():
    r = client.get("/api/ext/templates/market")
    assert r.status_code == 200
    assert isinstance(r.json()["templates"], list)


def test_billing_plans():
    r = client.get("/api/ext/billing/plans")
    assert r.status_code == 200
    plans = r.json()["plans"]
    assert plans
    assert {"trial", "standard", "team"} <= {p["id"] for p in plans}
    assert all("included_credits" in p for p in plans)


def test_devices_list():
    r = client.get("/api/ext/devices")
    assert r.status_code == 200
    assert isinstance(r.json()["devices"], list)


def test_integrations_status_honest_unconnected():
    r = client.get("/api/ext/integrations/status")
    assert r.status_code == 200
    data = r.json()
    assert data["integrations"]
    assert data["all_connected"] is False  # 未接外部服务如实标注
    assert all(i["connected"] is False for i in data["integrations"])


def test_open_api_review_stats():
    r = client.get("/api/ext/open-api/reviews/stats")
    assert r.status_code == 200
    data = r.json()
    assert "total" in data
    assert "by_status" in data


def test_collaboration_audit():
    r = client.get("/api/ext/collaboration/audit")
    assert r.status_code == 200
    assert isinstance(r.json()["events"], list)


def test_replay_verify_deterministic():
    task = {"id": "t1", "message": "退货政策是什么？", "employee": "emp-1",
            "events": [{"kind": "intent", "text": "识别意图"},
                       {"kind": "tool", "tool": "kb_search", "text": "检索知识库"},
                       {"kind": "reflect", "text": "核查引用"}]}
    r = client.post("/api/ext/replay/verify", json={"task": task})
    assert r.status_code == 200
    data = r.json()
    assert data["deterministic"] is True
    assert data["score"] == 1.0


def test_modules_all_wired():
    r = client.get("/api/modules")
    assert r.status_code == 200
    data = r.json()
    assert data["version"]
    assert len(data["modules"]) == 15
    assert all(mod["wired"] is True for mod in data["modules"])
    ids = {mod["id"] for mod in data["modules"]}
    assert {"store", "identity", "tool_registry", "kernel_deep", "evalkit",
            "observability", "integrations", "collaboration", "template_market",
            "billing_engine", "deployment", "release_gate", "replay",
            "device_scheduler", "open_api"} == ids
