import os
import sys
import time
import uuid

sys.path.insert(0, "backend")
os.environ["STAFFOS_WECOM_TOKEN"] = "test-wecom-token"
os.environ["STAFFOS_WXKF_TOKEN"] = "test-wxkf-token"

from fastapi.testclient import TestClient

from app.channel import sign, verify_signature
from app.main import app

c = TestClient(app)


def _hire_active(template_id, name):
    emp = c.post("/api/employees", json={"template_id": template_id, "name": name}).json()
    c.post(f"/api/employees/{emp['id']}/exam")
    return emp


def _signed_url(path, token, material):
    ts, nonce = str(int(time.time())), uuid.uuid4().hex[:8]
    sig = sign(token, ts, nonce, material)
    return f"{path}?msg_signature={sig}&timestamp={ts}&nonce={nonce}"


def test_signature_official_rule():
    assert verify_signature("tok", "123", "abc", "hello", sign("tok", "123", "abc", "hello"))
    assert not verify_signature("tok", "123", "abc", "hello", "bad")
    assert not verify_signature("", "123", "abc", "hello", sign("tok", "123", "abc", "hello"))


def test_status_pending_connection_labeled(monkeypatch):
    monkeypatch.delenv("STAFFOS_WECOM_CORP_ID", raising=False)
    d = c.get("/api/channel/status").json()
    assert d["channels"]["wecom"]["connected"] is False
    assert d["channels"]["wecom"]["mode"] == "pending_connection"
    assert d["channels"]["wxkf"]["outbound_send"] is False


def test_wecom_url_verify_and_bad_signature():
    url = _signed_url("/api/channel/wecom/callback", "test-wecom-token", "echo123")
    r = c.get(url + "&echostr=echo123")
    assert r.status_code == 200 and r.text == "echo123"
    bad = c.get("/api/channel/wecom/callback?msg_signature=bad&timestamp=1&nonce=2&echostr=echo123")
    assert bad.status_code == 401


def test_wecom_text_dispatches_to_chief_and_notice():
    _hire_active("customer_service", "小客渠道")
    content = "查订单 SO1002 状态"
    msg_id = "msg-" + uuid.uuid4().hex[:8]
    xml = (f"<xml><ToUserName>corp</ToUserName><FromUserName>zhangsan</FromUserName>"
           f"<CreateTime>1700000000</CreateTime><MsgType>text</MsgType>"
           f"<Content>{content}</Content><MsgId>{msg_id}</MsgId></xml>")
    url = _signed_url("/api/channel/wecom/callback", "test-wecom-token", content)
    r = c.post(url, content=xml.encode(), headers={"Content-Type": "text/xml"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ack"] == "dispatched" and d["run_id"]
    assert d["outbound_send"] is False  # 不自动外发
    notice = d["approval_notice"]
    assert notice and notice["sent"] is False
    assert notice["payload"]["msgtype"] == "markdown"
    assert "待审批" in notice["payload"]["markdown"]["content"]
    # 重推幂等
    again = c.post(url, content=xml.encode(), headers={"Content-Type": "text/xml"}).json()
    assert again["ack"] == "duplicate"
    # 通知格式预览端点
    prev = c.post("/api/channel/notify/approval",
                  json={"channel": "wxkf", "run_id": d["run_id"]}).json()
    assert prev["notice"]["payload"]["msgtype"] == "text"


def test_wxkf_json_and_bad_signature_rejected():
    content = "退货政策是什么"
    url = _signed_url("/api/channel/wxkf/callback", "test-wxkf-token", content)
    r = c.post(url, json={"msgid": "kf-" + uuid.uuid4().hex[:8], "msgtype": "text",
                          "external_userid": "wm123", "text": {"content": content}})
    assert r.status_code == 200 and r.json()["ack"] == "dispatched"
    bad = c.post("/api/channel/wxkf/callback?msg_signature=bad&timestamp=1&nonce=2",
                 json={"msgid": "x", "msgtype": "text", "text": {"content": content}})
    assert bad.status_code == 401


def test_encrypted_callback_pending_not_faked():
    enc = "ciphertext-abc"
    url = _signed_url("/api/channel/wecom/callback", "test-wecom-token", enc)
    xml = f"<xml><Encrypt>{enc}</Encrypt></xml>"
    r = c.post(url, content=xml.encode(), headers={"Content-Type": "text/xml"})
    assert r.status_code == 501
    assert "待接" in r.text


def test_not_connected_without_token(monkeypatch):
    monkeypatch.delenv("STAFFOS_WXKF_TOKEN", raising=False)
    r = c.post("/api/channel/wxkf/callback?msg_signature=x&timestamp=1&nonce=2",
               json={"msgid": "y", "msgtype": "text", "text": {"content": "hi"}})
    assert r.status_code == 503
