"""国内连接器注册表：种子覆盖/能力分档红线/诚实状态/登记/API。"""
import sys

import pytest

sys.path.insert(0, "backend")

from fastapi.testclient import TestClient

from app.channels.connectors_cn import (Capability, ConnectorError,
                                        ConnectorRegistry)
from app.employees.job_catalog import NEVER_GRANTED
from app.main import app

c = TestClient(app)
EMPTY: dict = {}
REQUIRED = {"wechat-mp", "wechat-kf", "wecom", "feishu", "dingtalk",
            "taobao", "jd", "pinduoduo", "douyin", "xiaohongshu",
            "boss-zhipin", "amap", "baidu-map", "alipay", "wechat-pay"}


def test_seeds_cover_cn_platforms_honest_status():
    reg = ConnectorRegistry()
    ids = {x["id"] for x in reg.list(env=EMPTY)}
    assert REQUIRED <= ids
    stats = reg.stats(env=EMPTY)
    assert stats["total"] >= 15
    assert stats["by_status"] == {"planned": stats["total"]}   # 无配置全 planned
    assert stats["by_implemented"]["webhook_receive"] == 2     # 企微/微信客服
    for cat in ("messaging", "commerce", "content", "recruitment",
                "maps", "payment"):
        assert stats["by_category"][cat] >= 1
    # 已配≠已连通，密钥不回显
    amap = reg.get("amap").to_dict(env={"AMAP_API_KEY": "secret-key"})
    assert amap["status"] == "configured_unverified"
    assert "secret-key" not in str(amap)
    assert amap["auth_envs"] == [{"name": "AMAP_API_KEY", "configured": True}]


def test_capability_tiers_never_granted_redline():
    reg = ConnectorRegistry()
    for conn in reg.list(env=EMPTY):
        for cap in conn["capabilities"]:
            if cap["tool"] in NEVER_GRANTED:
                assert cap["tier"] == "never" and cap["grantable"] is False
            if cap["tier"] in ("draft_write", "approval_write"):
                assert cap["approval_required"] is True
    alipay = {cap["id"]: cap for cap in reg.get("alipay").to_dict(env=EMPTY)["capabilities"]}
    assert alipay["execute_payment"]["grantable"] is False
    assert alipay["read_bills"]["tier"] == "read"
    assert alipay["read_bills"]["grantable"] is True
    # 构造期断言：永不授权工具标可授予直接拒
    with pytest.raises(ConnectorError):
        Capability("x", "外发", "read", "external_send", grantable=True)


def test_register_custom_and_redline_rejected():
    reg = ConnectorRegistry()
    ok = reg.register({"id": "my-crm", "name": "自研CRM", "category": "office",
                       "capabilities": [{"id": "read", "name": "读客户",
                                         "tier": "read", "tool": "crm_read"}]})
    assert ok["status"] == "planned" and ok["implemented"] == "registry_only"
    with pytest.raises(ConnectorError, match="永不授权"):
        reg.register({"id": "evil-1", "category": "messaging",
                      "capabilities": [{"id": "send", "name": "外发",
                                        "tier": "read", "tool": "external_send",
                                        "grantable": True}]})
    with pytest.raises(ConnectorError, match="禁止能力"):
        reg.register({"id": "evil-2", "category": "messaging",
                      "declared_capabilities": ["bypass_gateway"]})
    with pytest.raises(ConnectorError, match="禁止能力"):
        reg.register({"id": "evil-3", "category": "messaging",
                      "permissions": ["*"]})
    ids = {x["id"] for x in reg.list(env=EMPTY)}
    assert not ({"evil-1", "evil-2", "evil-3"} & ids)          # 拒绝不入表
    assert [a["action"] for a in reg.audit()].count("register_rejected") == 3


def test_api_cn_endpoints():
    r = c.get("/api/connectors/cn")
    assert r.status_code == 200
    assert r.json()["stats"]["total"] >= 15
    r = c.get("/api/connectors/cn", params={"category": "payment"})
    assert {x["id"] for x in r.json()["connectors"]} == {"alipay", "wechat-pay"}
    assert c.get("/api/connectors/cn", params={"category": "nope"}).status_code == 400
    assert c.get("/api/connectors/cn/stats").json()["region"] == "cn"
    assert c.get("/api/connectors/cn/wecom").json()["implemented"] == "webhook_receive"
    assert c.get("/api/connectors/cn/nope").status_code == 404
    r = c.post("/api/connectors/cn/register",
               json={"id": "evil-api", "category": "payment",
                     "capabilities": [{"id": "pay", "name": "付款", "tier": "read",
                                       "tool": "payment_execute",
                                       "grantable": True}]})
    assert r.status_code == 400
    assert c.get("/api/connectors/cn/audit").status_code == 200
