"""可扩展化：七类插件注册表/热插拔/版本兼容/第三方审核红线。"""
import sys
import uuid

import pytest

sys.path.insert(0, "backend")

from fastapi.testclient import TestClient

from app.extensibility import (
    CATEGORIES, PluginError, PluginManifest, check_compat, default_registry,
    validate_manifest,
)
from app.main import app

c = TestClient(app)


def _third_party(**over):
    base = dict(id=f"tp-{uuid.uuid4().hex[:8]}", name="第三方记忆插件",
                category="memory", version="1.0.0", author="alice",
                source="third_party", entrypoint="my_pkg.memory:Store",
                capabilities=["employee_isolation"], license="MIT")
    base.update(over)
    return PluginManifest(**base)


def test_builtin_seeds_cover_seven_categories():
    reg = default_registry()
    stats = reg.stats()
    assert set(stats["by_category"]) == set(CATEGORIES)
    for cat in CATEGORIES:  # 每类至少一个已启用兜底，resolve 不为空
        assert stats["by_category"][cat]["enabled"] >= 1, cat
        assert reg.resolve(cat) is not None, cat
    # 外部内核 planned 登记、默认停用，不冒充已接入
    codex = reg.get("kernel-codex")
    assert codex.status == "planned" and codex.enabled is False
    with pytest.raises(PluginError, match="planned"):
        reg.set_enabled("kernel-codex", True)


def test_red_lines_reject():
    cases = [
        _third_party(requested_tools=["refund_execute"]),          # 永不授权
        _third_party(capabilities=["employee_isolation", "bypass_gateway"]),
        _third_party(permissions=["*"]),                            # 通配权限
        _third_party(license="GPL-3.0"),                            # 许可证白名单外
        _third_party(author=""),
        _third_party(entrypoint="os.system:run"),                   # 危险入口
        _third_party(category="kernel", capabilities=[]),           # 内核缺网关回调
        _third_party(capabilities=[]),                              # 记忆缺隔离声明
        _third_party(category="model", capabilities=[], data_egress=""),
        _third_party(category="unknown"),
        _third_party(version="v1"),
    ]
    for m in cases:
        r = validate_manifest(m)
        assert not r["ok"] and r["violations"], m
    assert validate_manifest(_third_party())["ok"]


def test_review_flow_and_hot_plug():
    reg = default_registry()
    m = _third_party(priority=5)  # 优先级高于内置，启用后 resolve 切换
    rec = reg.register(m)
    assert rec.status == "pending_review" and not rec.enabled
    with pytest.raises(PluginError, match="未审核"):
        reg.set_enabled(m.id, True)
    with pytest.raises(PluginError, match="自审"):
        reg.review(m.id, reviewer="alice", approve=True)
    reg.review(m.id, reviewer="bob", approve=True)
    assert reg.resolve("memory").manifest.id == "memory-guarded"
    reg.set_enabled(m.id, True, actor="bob")          # 热插拔立即生效
    assert reg.resolve("memory").manifest.id == m.id
    reg.set_enabled(m.id, False, actor="bob")
    assert reg.resolve("memory").manifest.id == "memory-guarded"
    actions = [e["action"] for e in reg.audit()]
    assert actions[-3:] == ["approve", "enable", "disable"]


def test_core_and_last_enabled_protected():
    reg = default_registry()
    with pytest.raises(PluginError, match="core"):
        reg.set_enabled("kernel-self", False)
    with pytest.raises(PluginError, match="内置"):
        reg.unregister("skill-metric-analysis")
    # 停掉两个技能后最后一个已启用不可停（每类至少留一）
    reg.set_enabled("skill-metric-analysis", False)
    reg.set_enabled("skill-content-creation", False)
    with pytest.raises(PluginError, match="至少保留"):
        reg.set_enabled("skill-operations-reporting", False)


def test_version_compat_gate():
    reg = default_registry()
    future = _third_party(min_platform_version="99.0.0")
    assert not check_compat(future)["compatible"]
    reg.register(future)  # 不兼容可登记备查
    reg.review(future.id, reviewer="bob", approve=True)
    with pytest.raises(PluginError, match="版本不兼容"):
        reg.set_enabled(future.id, True)
    old = _third_party(max_platform_version="0.1.0")
    assert not check_compat(old)["compatible"]
    ok = _third_party(min_platform_version="0.5.0", max_platform_version="9.9.9")
    assert check_compat(ok)["compatible"]


def test_api_plugins_flow():
    d = c.get("/api/plugins").json()
    assert d["stats"]["by_category"]["kernel"]["active"] == "kernel-self"
    assert c.get("/api/plugins/active/memory").json()["active"]["id"] == "memory-guarded"
    assert c.get("/api/plugins/active/nope").status_code == 400
    # 预检红线
    bad = {"id": "tp-bad", "name": "x", "category": "tool", "version": "1.0.0",
           "author": "alice", "license": "MIT",
           "requested_tools": ["external_send"]}
    assert not c.post("/api/plugins/validate", json=bad).json()["ok"]
    assert c.post("/api/plugins", json=bad).status_code == 400
    # 登记→审核→启用→停用→卸载全链；source 冒充 builtin 被强制第三方
    pid = f"tp-api-{uuid.uuid4().hex[:8]}"
    payload = {"id": pid, "name": "第三方评测插件", "category": "eval",
               "version": "1.0.0", "author": "alice", "license": "Apache-2.0",
               "source": "builtin", "core": True,
               "entrypoint": "my_pkg.eval:Judge", "priority": 5}
    r = c.post("/api/plugins", json=payload)
    assert r.status_code == 201, r.text
    assert r.json()["source"] == "third_party" and r.json()["core"] is False
    assert r.json()["status"] == "pending_review"
    assert c.post(f"/api/plugins/{pid}/enable", json={}).status_code == 400
    assert c.post(f"/api/plugins/{pid}/review",
                  json={"reviewer": "bob", "approve": True}).status_code == 200
    assert c.post(f"/api/plugins/{pid}/enable", json={"actor": "bob"}).json()["enabled"]
    assert c.get("/api/plugins/active/eval").json()["active"]["id"] == pid
    assert c.post(f"/api/plugins/{pid}/disable", json={}).status_code == 200
    assert c.get("/api/plugins/active/eval").json()["active"]["id"] == "eval-builtin"
    assert c.delete(f"/api/plugins/{pid}").status_code == 200
    assert c.get("/api/plugins/audit").json()["audit"]
