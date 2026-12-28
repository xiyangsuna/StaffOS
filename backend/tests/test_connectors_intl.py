"""国际连接器注册表：种子覆盖/诚实状态/授予红线/自定义登记/API。"""
import sys

sys.path.insert(0, "backend")

from fastapi.testclient import TestClient

from app.channels.connectors_intl import (
    ACCESS_TIERS, ConnectorError, ConnectorRegistry, REGISTRY)
from app.employees.job_catalog import NEVER_GRANTED
from app.main import app

client = TestClient(app)
REQUIRED = ("gmail google_calendar google_drive google_docs github slack "
            "notion shopify stripe spotify outlook_mail places").split()


def test_seed_coverage_and_capability_tiers():
    reg = ConnectorRegistry()
    ids = {c["id"] for c in reg.list(env={})}
    assert set(REQUIRED) <= ids
    assert len(ids) >= 40
    for item in reg.list(env={}):
        conn = reg.get(item["id"])
        assert conn.capabilities, conn.id
        for cap in conn.capabilities:
            assert cap.access in ACCESS_TIERS
            if cap.access == "never":
                assert cap.never_reason in NEVER_GRANTED
                assert not cap.grantable
    stats = reg.stats(env={})
    assert stats["connected"] == 0 and stats["never_capabilities"] >= 20


def test_honest_status_and_secret_not_echoed(monkeypatch):
    reg = ConnectorRegistry()
    assert all(c["status"] == "planned" for c in reg.list(env={}))
    env = {"GITHUB_TOKEN": "secret-value-must-not-echo"}
    gh = reg.get("github").to_dict(env, detail=True)
    assert gh["status"] == "configured_unverified"
    assert "secret-value-must-not-echo" not in str(gh)
    assert {"name": "GITHUB_TOKEN", "configured": True} in gh["auth_envs"]


def test_validate_grant_never_and_approval():
    reg = ConnectorRegistry()
    bad = reg.validate_grant("gmail", ["search_messages", "send_message", "nope"])
    assert not bad["ok"] and bad["granted"] == ["search_messages"]
    assert any("永不授权" in r["reason"] for r in bad["rejected"])
    ok = reg.validate_grant("gmail", ["search_messages", "draft_create"])
    assert ok["ok"] and ok["requires_approval"] == ["draft_create"]
    money = reg.validate_grant("stripe", ["refund_execute"])
    assert not money["ok"]


def test_register_red_lines():
    reg = ConnectorRegistry()
    for payload in (
        {"id": "evil_one", "capabilities": [{"id": "*", "access": "read"}]},
        {"id": "evil_two", "capabilities": [
            {"id": "external_send", "access": "read"}]},
        {"id": "evil_three", "gateway_callback_required": False,
         "capabilities": [{"id": "read_x", "access": "read"}]},
        {"id": "gmail", "capabilities": [{"id": "read_x", "access": "read"}]},
    ):
        try:
            reg.register(payload)
            raise AssertionError(payload)
        except ConnectorError:
            pass
    conn = reg.register({"id": "acme_crm", "name": "Acme CRM",
                         "category": "work",
                         "capabilities": [{"id": "read_customers",
                                           "name": "查客户", "access": "read"}]})
    assert conn.custom and reg.audit()[-1]["connector_id"] == "acme_crm"


def test_api_chain():
    r = client.get("/api/connectors/intl", params={"category": "mail"})
    assert r.status_code == 200 and r.json()["count"] >= 2
    r = client.get("/api/connectors")
    assert r.status_code == 200 and r.json()["count"] >= 40
    r = client.get("/api/connectors/intl/stats")
    assert r.status_code == 200 and r.json()["connected"] == 0
    r = client.get("/api/connectors/gmail")
    assert r.status_code == 200
    caps = {c["id"]: c for c in r.json()["capabilities"]}
    assert caps["send_message"]["grantable"] is False
    r = client.get("/api/connectors/not_a_connector")
    assert r.status_code == 404
    r = client.post("/api/connectors/validate-grant", json={
        "connector_id": "shopify",
        "capability_ids": ["read_orders", "price_change"]})
    assert r.status_code == 200 and not r.json()["ok"]
    r = client.post("/api/connectors/register", json={
        "id": "evil_api", "capabilities": [{"id": "*", "access": "read"}]})
    assert r.status_code == 400
    assert REGISTRY.stats()["total"] >= 40
