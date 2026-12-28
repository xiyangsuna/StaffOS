"""国外社交平台深接层：登记诚实状态/webhook 验签去重/草稿审批外发红线。"""
import base64
import hashlib
import hmac
import json
import sys
import time

sys.path.insert(0, "backend")

import pytest
from fastapi.testclient import TestClient

from app.channels import social_connectors as sc
from app.main import app

client = TestClient(app)
REQUIRED = {"telegram", "x_twitter", "discord", "whatsapp", "slack",
            "youtube", "reddit", "linkedin", "facebook", "instagram",
            "threads", "messenger"}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for env in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET",
                "SLACK_SIGNING_SECRET", "META_APP_SECRET", "X_API_SECRET",
                "STAFFOS_SOCIAL_VERIFY_TOKEN", "STAFFOS_API_KEY"):
        monkeypatch.delenv(env, raising=False)
    sc.REGISTRY.inbox.clear()
    sc.REGISTRY._seen_events.clear()
    sc.REGISTRY.drafts.clear()
    sc.REGISTRY.audit.clear()
    yield


def test_registry_coverage_and_honest_status(monkeypatch):
    r = client.get("/api/social/platforms")
    assert r.status_code == 200
    items = {p["id"]: p for p in r.json()["platforms"]}
    assert REQUIRED <= set(items) and len(items) == 12
    for p in items.values():
        assert p["status"] == "planned"          # 无 env 不冒充 connected
        assert p["outbound_send"] is False
        assert p["api_base_url"].startswith("https://")
        assert p["capability_counts"]["never"] >= 1
    stats = client.get("/api/social/stats").json()
    assert stats["connected"] == 0 and stats["platforms"] == 12
    # env 已配只标 configured_unverified，密钥值不回显
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "secret-value-123")
    tg = client.get("/api/social/platforms/telegram").json()
    assert tg["status"] == "configured_unverified"
    assert "secret-value-123" not in json.dumps(tg)
    never = [c for c in tg["capabilities"] if c["access"] == "never"]
    assert never and all(not c["grantable"] for c in never)
    assert client.get("/api/social/platforms/nope").status_code == 404


def test_telegram_webhook_verify_and_dedup(monkeypatch):
    payload = {"update_id": 42, "message": {"from": {"id": 7},
               "chat": {"id": 99}, "text": "退货怎么走", "date": 1}}
    # 未配密钥：503 不接收未验签回调
    assert client.post("/api/social/telegram/webhook",
                       json=payload).status_code == 503
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret")
    # 错误 secret：401 且收件箱无新增
    r = client.post("/api/social/telegram/webhook", json=payload,
                    headers={"x-telegram-bot-api-secret-token": "wrong"})
    assert r.status_code == 401
    assert client.get("/api/social/inbox").json()["count"] == 0
    # 正确验签：归一入收件箱；重推幂等去重
    h = {"x-telegram-bot-api-secret-token": "tg-secret"}
    r = client.post("/api/social/telegram/webhook", json=payload, headers=h)
    assert r.status_code == 200 and r.json()["duplicate"] is False
    assert r.json()["message"]["text"] == "退货怎么走"
    assert r.json()["sent"] is False
    r2 = client.post("/api/social/telegram/webhook", json=payload, headers=h)
    assert r2.json()["duplicate"] is True
    assert client.get("/api/social/inbox").json()["count"] == 1


def test_slack_meta_x_webhook_signatures(monkeypatch):
    # Slack HMAC + url_verification
    monkeypatch.setenv("SLACK_SIGNING_SECRET", "slack-secret")
    body = json.dumps({"type": "url_verification", "challenge": "abc"}).encode()
    ts = str(int(time.time()))
    sig = "v0=" + hmac.new(b"slack-secret", f"v0:{ts}:".encode() + body,
                           hashlib.sha256).hexdigest()
    r = client.post("/api/social/slack/webhook", content=body, headers={
        "content-type": "application/json", "x-slack-request-timestamp": ts,
        "x-slack-signature": sig})
    assert r.status_code == 200 and r.json()["challenge"] == "abc"
    bad = client.post("/api/social/slack/webhook", content=body, headers={
        "content-type": "application/json", "x-slack-request-timestamp": ts,
        "x-slack-signature": "v0=deadbeef"})
    assert bad.status_code == 401
    # Meta 家族 hub.challenge + X-Hub-Signature-256
    monkeypatch.setenv("STAFFOS_SOCIAL_VERIFY_TOKEN", "verify-me")
    monkeypatch.setenv("META_APP_SECRET", "meta-secret")
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "meta-secret")
    r = client.get("/api/social/whatsapp/webhook", params={
        "hub.mode": "subscribe", "hub.verify_token": "verify-me",
        "hub.challenge": "chal-1"})
    assert r.status_code == 200 and r.text == "chal-1"
    payload = {"entry": [{"id": "pn1", "messaging": [{
        "sender": {"id": "u1"}, "timestamp": 5,
        "message": {"mid": "m1", "text": "hi"}}]}]}
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(b"meta-secret", raw, hashlib.sha256).hexdigest()
    r = client.post("/api/social/whatsapp/webhook", content=raw, headers={
        "content-type": "application/json", "x-hub-signature-256": sig})
    assert r.status_code == 200
    assert r.json()["message"]["from_user"] == "u1"
    # X CRC 握手
    monkeypatch.setenv("X_API_SECRET", "x-secret")
    r = client.get("/api/social/x_twitter/webhook",
                   params={"crc_token": "crc123"})
    expected = "sha256=" + base64.b64encode(
        hmac.new(b"x-secret", b"crc123", hashlib.sha256).digest()).decode()
    assert r.status_code == 200 and r.json()["response_token"] == expected
    # Discord/YouTube 入站 webhook 明说待接 501，不假装接收
    assert client.post("/api/social/discord/webhook",
                       json={}).status_code == 501
    assert client.post("/api/social/youtube/webhook",
                       json={}).status_code == 501


def test_draft_approval_outbound_redline():
    r = client.post("/api/social/x_twitter/drafts",
                    json={"text": "新品上线啦", "employee_id": "emp1"})
    assert r.status_code == 201
    draft = r.json()
    assert draft["status"] == "awaiting_approval" and draft["sent"] is False
    assert "publish_execute" in draft["outbound_tools_never_granted"]
    # 未审批也好、已批准也好，send 恒 403 零下游
    assert client.post(f"/api/social/drafts/{draft['id']}/send").status_code == 403
    r = client.post(f"/api/social/drafts/{draft['id']}/decide",
                    json={"decision": "approve", "decided_by": "boss"})
    assert r.json()["status"] == "approved_pending_manual_send"
    assert r.json()["sent"] is False
    r = client.post(f"/api/social/drafts/{draft['id']}/send")
    assert r.status_code == 403
    detail = r.json()["detail"]
    assert detail["sent"] is False and detail["downstream_calls"] == 0
    # 重复裁决拒绝；空草稿拒绝；审计留痕
    assert client.post(f"/api/social/drafts/{draft['id']}/decide",
                       json={"decision": "reject"}).status_code == 400
    assert client.post("/api/social/telegram/drafts",
                       json={"text": "  "}).status_code == 400
    actions = [a["action"] for a in client.get("/api/social/audit").json()["audit"]]
    assert "draft_created" in actions and "send_blocked_never_granted" in actions
