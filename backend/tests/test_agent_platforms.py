"""国内外 Agent 平台注册表：种子/诚实状态/供应商切换/模型路由/红线/API。"""
import sys
import uuid

import pytest

sys.path.insert(0, "backend")

from fastapi.testclient import TestClient

from app.agent_platforms import AgentPlatformRegistry, PlatformError
from app.main import app

c = TestClient(app)
EMPTY: dict = {}


def test_seeds_cover_intl_and_cn_honest_status():
    reg = AgentPlatformRegistry()
    ids = {p["id"] for p in reg.list(env=EMPTY)}
    assert {"claude-code", "codex", "gemini-cli", "opencode", "pi", "hermes",
            "dify", "coze", "deepseek", "qwen", "doubao", "coze-cn",
            "glm", "kimi", "minimax", "qoder", "staffos-self"} <= ids
    stats = reg.stats(env=EMPTY)
    assert stats["by_status"]["connected"] == 1          # 仅内置
    assert stats["by_status"]["planned"] == stats["total"] - 1
    assert stats["by_region"]["cn"] >= 7 and stats["by_region"]["intl"] >= 7
    # 密钥只报 env 名与是否已配，不回显值
    ds = reg.get("deepseek").to_dict(env={"DEEPSEEK_API_KEY": "sk-secret"})
    assert ds["status"] == "configured_unverified"       # 已配≠已连通
    assert "sk-secret" not in str(ds)


def test_switch_provider_and_unknown_rejected():
    reg = AgentPlatformRegistry()
    r = reg.switch_provider("claude-code", "relay", actor="boss")
    assert r["from"] == "official" and r["to"] == "relay"
    assert reg.get("claude-code").active_provider == "relay"
    assert reg.audit()[-1]["action"] == "switch_provider"
    with pytest.raises(PlatformError, match="供应商不存在"):
        reg.switch_provider("claude-code", "nope")
    assert reg.get("claude-code").active_provider == "relay"  # 失败不改变
    with pytest.raises(PlatformError, match="平台不存在"):
        reg.switch_provider("nope", "official")


def test_route_failover_and_degraded_fallback():
    reg = AgentPlatformRegistry()
    r = reg.route("coding", env=EMPTY)                   # 无配置全 planned
    assert r["degraded"] is True
    assert r["selected"]["platform"] == "staffos-self"
    assert r["failover_chain"][0]["platform"] == "claude-code"
    r2 = reg.route("chinese", env={"ARK_API_KEY": "x"})  # 豆包已配未验证
    assert r2["degraded"] is False
    assert r2["selected"]["platform"] == "doubao"
    assert r2["selected"]["status"] == "configured_unverified"
    with pytest.raises(PlatformError):
        reg.route("unknown-task", env=EMPTY)
    reg.set_routing_rule("fast", ["doubao", "glm"])
    assert reg.route("fast", env={"ARK_API_KEY": "x"})["selected"]["platform"] == "doubao"
    with pytest.raises(PlatformError, match="未知平台"):
        reg.set_routing_rule("fast", ["ghost"])


def test_register_custom_red_lines():
    reg = AgentPlatformRegistry()
    base = {"id": f"custom-{uuid.uuid4().hex[:6]}", "name": "自定义平台",
            "region": "cn", "kind": "agent_platform", "access": "http_api",
            "capabilities": ["gateway_callback"]}
    ok = reg.register_custom(base)
    assert ok["status"] == "planned" and ok["gateway_callback_required"] is True
    for bad in ({**base, "id": "bad-1", "requested_tools": ["refund_execute"]},
                {**base, "id": "bad-2", "capabilities": ["gateway_callback", "bypass_gateway"]},
                {**base, "id": "bad-3", "permissions": ["*"]},
                {**base, "id": "bad-4", "capabilities": []},
                {**base, "id": "deepseek"}):
        with pytest.raises(PlatformError, match="登记被拒"):
            reg.register_custom(bad)


def test_api_endpoints():
    r = c.get("/api/agent-platforms", params={"region": "cn"})
    assert r.status_code == 200 and len(r.json()["platforms"]) >= 7
    assert all(p["region"] == "cn" for p in r.json()["platforms"])
    assert c.get("/api/agent-platforms/stats").json()["total"] >= 17
    assert c.get("/api/agent-platforms/deepseek").json()["vendor"] == "深度求索"
    assert c.get("/api/agent-platforms/ghost").status_code == 404
    sw = c.post("/api/agent-platforms/qwen/switch-provider",
                json={"provider_id": "self-hosted"})
    assert sw.status_code == 200 and sw.json()["to"] == "self-hosted"
    c.post("/api/agent-platforms/qwen/switch-provider", json={"provider_id": "official"})
    assert c.post("/api/agent-platforms/qwen/switch-provider",
                  json={"provider_id": "ghost"}).status_code == 400
    route = c.post("/api/agent-platforms/route", json={"task_type": "coding"})
    assert route.status_code == 200 and "failover_chain" in route.json()
    assert c.get("/api/agent-platforms/routing-rules").status_code == 200
    assert c.get("/api/agent-platforms/audit").status_code == 200
