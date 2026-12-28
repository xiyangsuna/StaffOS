import json
import subprocess
import sys

sys.path.insert(0, "backend")
from fastapi.testclient import TestClient

from app.collab import chief_planner
from app.main import app

c = TestClient(app)
ROLES = [("customer_service", "客服员工"), ("finance_assistant", "财务助理"),
         ("operations_assistant", "运营助理")]


def _fake_qoder_bin(monkeypatch):
    # CI 无 qodercli：指向现存可执行文件，只验规划逻辑不依赖本机安装
    monkeypatch.setenv("STAFFOS_QODER_BIN", sys.executable)


def _fake_runner(stdout, returncode=0):
    def run(cmd, **kw):
        run.cmd = cmd
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr="")
    return run


def test_qoder_success_adopted(monkeypatch):
    _fake_qoder_bin(monkeypatch)
    monkeypatch.setenv("QODER_PERSONAL_ACCESS_TOKEN", "test-pat-not-real")
    envelope = json.dumps({"type": "result", "result": json.dumps({
        "mode": "multi", "subtasks": [
            {"template_id": "customer_service", "instruction": "查退货政策并引用", "deliverable": "政策答复草稿"},
            {"template_id": "finance_assistant", "instruction": "核对发票回款", "deliverable": "回款核对草稿"}]})})
    runner = _fake_runner(envelope)
    out = chief_planner.cli_plan("查退货并核对回款", ROLES, 30, "qoder", runner=runner)
    assert not out["failed"] and out["mode"] == "multi" and len(out["subtasks"]) == 2
    assert out["planner"]["source"] == "qoder_cli" and out["planner"]["degraded"] is False
    # 雇主定版参数：旗舰 xhigh 1M 且禁工具
    assert "旗舰（Ultra）" in runner.cmd and "xhigh" in runner.cmd
    assert runner.cmd[runner.cmd.index("--tools") + 1] == ""


def test_qoder_invalid_plan_rejected(monkeypatch):
    _fake_qoder_bin(monkeypatch)
    monkeypatch.setenv("QODER_PERSONAL_ACCESS_TOKEN", "test-pat-not-real")
    bad = json.dumps({"result": json.dumps({"mode": "single", "subtasks": [
        {"template_id": "hacker_role", "instruction": "x"}]})})
    out = chief_planner.cli_plan("x", ROLES, 30, "qoder", runner=_fake_runner(bad))
    assert out["failed"] and "不合规" in out["reason"]


def test_no_auth_fast_fallback_label(monkeypatch):
    _fake_qoder_bin(monkeypatch)
    monkeypatch.delenv("QODER_PERSONAL_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("STAFFOS_CHIEF_PLANNER", raising=False)
    plan = c.post("/api/chief/plan", json={"message": "退货政策是什么"}).json()
    assert plan["mode"] == "single"  # 规则规划兜底照常工作
    assert plan["planner"]["source"] == "rule_fallback"
    assert plan["planner"]["degraded"] is True and "未配" in plan["planner"]["reason"]


def test_explicit_rule_not_degraded():
    plan = c.post("/api/chief/plan", json={"message": "退货政策是什么", "planner": "rule"}).json()
    assert plan["planner"]["source"] == "rule" and plan["planner"]["degraded"] is False


def test_planners_registry_honest(monkeypatch):
    _fake_qoder_bin(monkeypatch)
    monkeypatch.setenv("QODER_PERSONAL_ACCESS_TOKEN", "test-pat-not-real")
    body = c.get("/api/chief/planners").json()
    by_id = {p["id"]: p for p in body["planners"]}
    assert by_id["qoder"]["status"] == "configured_unverified"  # 已配≠已连通
    assert by_id["openai_cli"]["status"] == "planned"
    assert "codex" in by_id and "claude_code" in by_id and by_id["rule"]["status"] == "builtin"
    assert "test-pat-not-real" not in json.dumps(body)  # 密钥不回显
