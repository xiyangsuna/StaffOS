import os
import sys
import time
import uuid

sys.path.insert(0, "backend")
os.environ["STAFFOS_WECOM_TOKEN"] = "test-wecom-token"

from fastapi.testclient import TestClient

from app import main as main_mod
from app.channel import sign
from app.channels import channel_loop as loop_mod
from app.main import app

c = TestClient(app)


def _setup(monkeypatch):
    employer = "emp-loop-" + uuid.uuid4().hex[:8]
    monkeypatch.setenv("STAFFOS_WECOM_EMPLOYER_ID", employer)
    emp = c.post("/api/employees", json={
        "employer_id": employer, "template_id": "customer_service",
        "name": "小客闭环"}).json()
    assert c.post(f"/api/employees/{emp['id']}/exam?employer_id={employer}").status_code == 200
    return employer, emp


def _inbound(content="退货政策是什么"):
    ts, nonce = str(int(time.time())), uuid.uuid4().hex[:8]
    sig = sign("test-wecom-token", ts, nonce, content)
    xml = (f"<xml><ToUserName>corp</ToUserName><FromUserName>cust1</FromUserName>"
           f"<MsgType>text</MsgType><Content>{content}</Content>"
           f"<MsgId>loop-{uuid.uuid4().hex[:10]}</MsgId></xml>")
    r = c.post(f"/api/channel/wecom/callback?msg_signature={sig}&timestamp={ts}&nonce={nonce}",
               content=xml.encode(), headers={"Content-Type": "text/xml"})
    assert r.status_code == 200, r.text
    return r.json()


def _approve(loop_id, employer):
    loop = c.get(f"/api/channel-loop/{loop_id}?employer_id={employer}").json()
    for t in loop["tasks"]:
        r = c.post(f"/api/approvals/{t['approval_id']}/decide", json={
            "decision": "approve", "approval_version": t["approval_version"],
            "employer_id": employer})
        assert r.status_code == 200, r.text
    return c.get(f"/api/channel-loop/{loop_id}?employer_id={employer}").json()


def _enable_switch_and_grant(employer, emp):
    r = c.put("/api/capability-switches/external_send", json={
        "employer_id": employer, "enabled": True, "confirm": True,
        "actor": "boss", "reason": "渠道闭环试用"})
    assert r.status_code == 200, r.text
    tools = list(emp["grant"]["tools"]) + ["external_send"]
    r = c.put(f"/api/employees/{emp['id']}/grants", json={"tools": tools, "employer_id": employer})
    assert r.status_code == 200, r.text


def test_receive_draft_approve_switch_off_blocks_zero_downstream(monkeypatch):
    employer, emp = _setup(monkeypatch)
    d = _inbound("查订单 SO1002 状态")
    assert d["loop_stage"] == "drafted" and d["loop_id"]
    loop = c.get(f"/api/channel-loop/{d['loop_id']}?employer_id={employer}").json()
    assert loop["tasks"] and loop["tasks"][0]["draft"]
    assert loop["tasks"][0]["citations"]  # 草拟带引用
    # 未审批发送被门禁拦截
    r = c.post(f"/api/channel-loop/{d['loop_id']}/send", json={"employer_id": employer})
    assert r.status_code == 409
    loop = _approve(d["loop_id"], employer)
    assert loop["stage"] == "approved"
    # 开关默认关：blocked 回执，下游零调用
    before = main_mod.STATE["downstream_calls"]
    r = c.post(f"/api/channel-loop/{d['loop_id']}/send", json={"employer_id": employer})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["stage"] == "blocked_switch_off"
    assert body["receipt"]["sent"] is False
    assert body["receipt"]["downstream_calls"] == 0
    assert main_mod.STATE["downstream_calls"] == before


def test_switch_on_grant_approved_sends_and_receipt_idempotent(monkeypatch):
    employer, emp = _setup(monkeypatch)
    monkeypatch.setattr(loop_mod, "send_via_channel",
                        lambda ch, to, content: {"sent": True, "delivery": "sent",
                                                 "provider_msg_id": "wx-123"})
    d = _inbound()
    _approve(d["loop_id"], employer)
    # 开关开但未授予 → blocked_not_granted 零下游
    c.put("/api/capability-switches/external_send", json={
        "employer_id": employer, "enabled": True, "confirm": True})
    before = main_mod.STATE["downstream_calls"]
    body = c.post(f"/api/channel-loop/{d['loop_id']}/send",
                  json={"employer_id": employer}).json()
    assert body["stage"] == "blocked_not_granted"
    assert main_mod.STATE["downstream_calls"] == before
    # 授予后三者齐 → 经网关发送 + 回执
    tools = list(emp["grant"]["tools"]) + ["external_send"]
    assert c.put(f"/api/employees/{emp['id']}/grants",
                 json={"tools": tools, "employer_id": employer}).status_code == 200
    body = c.post(f"/api/channel-loop/{d['loop_id']}/send",
                  json={"employer_id": employer}).json()
    assert body["stage"] == "sent" and body["receipt"]["sent"] is True
    assert body["receipt"]["provider_msg_id"] == "wx-123"
    assert main_mod.STATE["downstream_calls"] == before + 1
    # 重复发送幂等不重发
    again = c.post(f"/api/channel-loop/{d['loop_id']}/send",
                   json={"employer_id": employer}).json()
    assert again["idempotent"] is True
    assert main_mod.STATE["downstream_calls"] == before + 1
    # 平台回执登记 delivered
    rec = c.post(f"/api/channel-loop/{d['loop_id']}/receipt", json={
        "employer_id": employer, "status": "delivered",
        "provider_msg_id": "wx-123"}).json()
    assert rec["stage"] == "delivered" and rec["receipt"]["receipt_ts"]
    # 跨雇主 404
    assert c.get(f"/api/channel-loop/{d['loop_id']}?employer_id=other").status_code == 404


def test_no_secret_pending_connection_not_faked(monkeypatch):
    employer, emp = _setup(monkeypatch)
    monkeypatch.delenv("STAFFOS_WECOM_SECRET", raising=False)
    monkeypatch.delenv("STAFFOS_WECOM_CORP_ID", raising=False)
    d = _inbound()
    _approve(d["loop_id"], employer)
    _enable_switch_and_grant(employer, emp)
    resp = c.post(f"/api/channel-loop/{d['loop_id']}/send",
                  json={"employer_id": employer})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["stage"] == "pending_connection"
    assert body["receipt"]["sent"] is False  # 无真实账号不冒充已发送
    # 未发送不能登记送达回执
    r = c.post(f"/api/channel-loop/{d['loop_id']}/receipt", json={
        "employer_id": employer, "status": "delivered"})
    assert r.status_code == 409
    stats = c.get(f"/api/channel-loop/stats?employer_id={employer}").json()
    assert stats["total"] >= 1 and stats["sent"] == 0


def test_pending_then_configured_retry_actually_sends(monkeypatch):
    """pending_connection 后配齐账号重试必须真发，不被幂等缓存挡回。"""
    employer, emp = _setup(monkeypatch)
    monkeypatch.delenv("STAFFOS_WECOM_SECRET", raising=False)
    monkeypatch.delenv("STAFFOS_WECOM_CORP_ID", raising=False)
    d = _inbound()
    _approve(d["loop_id"], employer)
    _enable_switch_and_grant(employer, emp)
    body = c.post(f"/api/channel-loop/{d['loop_id']}/send",
                  json={"employer_id": employer}).json()
    assert body["stage"] == "pending_connection" and body["send_attempts"] == 1
    monkeypatch.setattr(loop_mod, "send_via_channel",
                        lambda ch, to, content: {"sent": True, "delivery": "sent",
                                                 "provider_msg_id": "wx-retry"})
    body = c.post(f"/api/channel-loop/{d['loop_id']}/send",
                  json={"employer_id": employer}).json()
    assert body["stage"] == "sent" and body["send_attempts"] == 2
    assert body["receipt"]["provider_msg_id"] == "wx-retry"
