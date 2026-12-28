"""渠道入口：企业微信 / 微信客服 webhook 接收（批次F）。

圆桌结论：渠道先解「真实咨询流进来 + 手机上审批」，接渠道 ≠ 能自动外发。
本模块只做接收侧：签名校验 → 消息归一 → 转总收口派活 → 生成审批通知格式。
无真实账号时如实标注待接：不配置 token 时回调返回 503 not_connected，
通知只生成 payload 不发送（sent=False），绝不冒充已送达。

签名规则借企业微信官方回调协议：sha1(sort([token, timestamp, nonce, encrypt]))。
加密回调（EncodingAESKey 解密）与主动发送（access_token 调 API）需真实
corp_id/secret，属待接项，收到 Encrypt 密文时明确返回 501，不假装处理。
明文 JSON/XML 仅在配置 token 且验签通过时处理（联调/自建应用明文模式）。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import xml.etree.ElementTree as ET
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/channel", tags=["channel"])

CHANNELS = ("wecom", "wxkf")  # 企业微信自建应用 / 微信客服


def _cfg(channel: str) -> dict[str, str]:
    prefix = "STAFFOS_WECOM" if channel == "wecom" else "STAFFOS_WXKF"
    return {
        "token": os.getenv(f"{prefix}_TOKEN", "").strip(),
        "encoding_aes_key": os.getenv(f"{prefix}_ENCODING_AES_KEY", "").strip(),
        "corp_id": os.getenv(f"{prefix}_CORP_ID", "").strip(),
        "employer_id": os.getenv(f"{prefix}_EMPLOYER_ID", "").strip(),
    }


def channel_status() -> dict[str, Any]:
    out = {}
    for ch in CHANNELS:
        cfg = _cfg(ch)
        connected = bool(cfg["token"] and cfg["corp_id"])
        out[ch] = {
            "connected": connected,
            "mode": "live" if connected else "pending_connection",
            "note": "已配置 token/corp_id，可验签接收" if connected
                    else "待接：无真实账号，配置 STAFFOS_%s_TOKEN/CORP_ID 后启用"
                         % ("WECOM" if ch == "wecom" else "WXKF"),
            "encrypted_callback": bool(cfg["encoding_aes_key"]),
            "outbound_send": False,  # 主动发送需 access_token，待接，不冒充
        }
    return out


def verify_signature(token: str, timestamp: str, nonce: str,
                     encrypt: str, msg_signature: str) -> bool:
    """企业微信官方验签：sha1(字典序拼接 token/timestamp/nonce/encrypt)。"""
    if not token or not msg_signature:
        return False
    joined = "".join(sorted([token, timestamp or "", nonce or "", encrypt or ""]))
    expected = hashlib.sha1(joined.encode("utf-8")).hexdigest()
    return hmac.compare_digest(expected, msg_signature)


def sign(token: str, timestamp: str, nonce: str, encrypt: str) -> str:
    """生成签名（联调/测试用，与官方规则同源）。"""
    joined = "".join(sorted([token, timestamp, nonce, encrypt]))
    return hashlib.sha1(joined.encode("utf-8")).hexdigest()


def _parse_xml(body: bytes) -> dict[str, str]:
    try:
        root = ET.fromstring(body.decode("utf-8"))
    except Exception as e:
        raise HTTPException(400, f"XML 解析失败：{e}")
    return {child.tag: (child.text or "") for child in root}


def normalize(channel: str, payload: dict[str, Any]) -> dict[str, Any]:
    """企微 XML 字段 / 微信客服 JSON 字段 → 统一消息。"""
    def pick(*keys: str) -> str:
        for k in keys:
            v = payload.get(k)
            if v not in (None, ""):
                return str(v)
        return ""
    text = payload.get("text") if isinstance(payload.get("text"), dict) else {}
    return {
        "channel": channel,
        "msg_id": pick("MsgId", "msgid", "msg_id"),
        "from_user": pick("FromUserName", "external_userid", "open_kfid", "from_user"),
        "to_user": pick("ToUserName", "to_user"),
        "msg_type": pick("MsgType", "msgtype", "msg_type") or "text",
        "content": pick("Content", "content") or str(text.get("content", "")),
        "event": pick("Event", "event"),
        "create_time": pick("CreateTime", "send_time", "create_time"),
    }


def _seen(msg_id: str) -> bool:
    """渠道重推幂等：同一 MsgId 只派活一次（持久化到主 STATE）。"""
    if not msg_id:
        return False
    from app import main as main_mod
    seen = main_mod.STATE.setdefault("channel_seen_msg_ids", [])
    if msg_id in seen:
        return True
    seen.append(msg_id)
    del seen[:-1000]  # 只保留最近 1000 条，防无界增长
    main_mod.save()
    return False


def build_approval_notice(channel: str, run: dict[str, Any]) -> dict[str, Any] | None:
    """审批通知格式：有待审批子任务时生成企微 markdown / 微信客服文本 payload。

    只生成不发送（sent=False，待真实账号 access_token 接入后发送）。
    """
    pending = [s for s in run.get("steps", []) if s.get("status") == "awaiting_approval"]
    if not pending:
        return None
    lines = [f"**StaffOS 待审批**（总收口 {run.get('id')}）"]
    for s in pending:
        task = s.get("task") or {}
        draft = (task.get("draft") or "")[:200]
        cites = "、".join(c.get("title", c.get("id", "")) for c in task.get("citations", []))
        lines.append(f"- {s.get('template_name')}：{draft}"
                     + (f"（引用：{cites}）" if cites else "（无引用，partial）"))
    lines.append("请在 StaffOS 工作台批准/驳回；渠道内不自动外发给客户。")
    content = "\n".join(lines)
    if channel == "wecom":
        payload = {"msgtype": "markdown", "markdown": {"content": content}}
    else:
        payload = {"msgtype": "text", "text": {"content": content}}
    return {"channel": channel, "payload": payload, "sent": False,
            "delivery": "pending_connection",
            "note": "待接：无真实账号 access_token，通知未发送"}


async def _handle(channel: str, request: Request) -> dict[str, Any]:
    cfg = _cfg(channel)
    if not cfg["token"]:
        raise HTTPException(503, {"error": "not_connected",
                                  "note": f"{channel} 待接：未配置 token，不接收消息"})
    body = await request.body()
    q = request.query_params
    timestamp, nonce = q.get("timestamp", ""), q.get("nonce", "")
    msg_signature = q.get("msg_signature", "")
    # 解析 payload：JSON 或 XML
    payload: dict[str, Any]
    try:
        payload = json.loads(body) if body.strip().startswith(b"{") else _parse_xml(body)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"消息体解析失败：{e}")
    encrypt = str(payload.get("Encrypt") or payload.get("encrypt") or "")
    if encrypt:
        if not verify_signature(cfg["token"], timestamp, nonce, encrypt, msg_signature):
            raise HTTPException(401, "签名校验失败")
        # 加密回调需 EncodingAESKey 解密 + 真实 corp 校验，待接不假装处理
        raise HTTPException(501, {"error": "encrypted_callback_pending",
                                  "note": "待接：加密回调解密需真实 EncodingAESKey/corp_id"})
    # 明文模式：以消息内容为签名材料验签
    msg = normalize(channel, payload)
    material = msg["content"] or msg["msg_id"]
    if not verify_signature(cfg["token"], timestamp, nonce, material, msg_signature):
        raise HTTPException(401, "签名校验失败")
    if msg["msg_type"] != "text" or not msg["content"].strip():
        return {"errcode": 0, "ack": "ignored", "reason": f"非文本消息 {msg['msg_type']} 不派活",
                "channel": channel}
    if _seen(msg["msg_id"]):
        return {"errcode": 0, "ack": "duplicate", "msg_id": msg["msg_id"],
                "note": "渠道重推幂等：已处理，不重复派活"}
    from app.collab.chief import DispatchReq, dispatch as chief_dispatch
    run = chief_dispatch(DispatchReq(
        message=msg["content"],
        employer_id=cfg["employer_id"] or None))
    from app.channels.channel_loop import create_loop
    loop = create_loop(channel, msg, run, cfg["employer_id"] or "default")
    return {"errcode": 0, "ack": "dispatched", "channel": channel,
            "loop_id": loop["id"], "loop_stage": loop["stage"],
            "msg_id": msg["msg_id"], "from_user": msg["from_user"],
            "run_id": run["id"], "run_status": run["status"],
            "summary_confidence": run.get("summary", {}).get("confidence"),
            "approval_notice": build_approval_notice(channel, run),
            "outbound_send": False,
            "note": "已转总收口派活；回复客户需真实账号发送接口，待接不自动外发"}


def _verify_url(channel: str, request: Request) -> PlainTextResponse:
    cfg = _cfg(channel)
    if not cfg["token"]:
        raise HTTPException(503, f"{channel} 待接：未配置 token")
    q = request.query_params
    echostr = q.get("echostr", "")
    if not verify_signature(cfg["token"], q.get("timestamp", ""), q.get("nonce", ""),
                            echostr, q.get("msg_signature", "")):
        raise HTTPException(401, "签名校验失败")
    if cfg["encoding_aes_key"]:
        raise HTTPException(501, "待接：加密 echostr 解密需真实 EncodingAESKey")
    return PlainTextResponse(echostr)


@router.get("/status")
def status():
    return {"channels": channel_status(),
            "note": "无真实账号标注待接；接收验签与派活已就绪，主动发送未接"}


@router.get("/wecom/callback")
def wecom_verify(request: Request):
    return _verify_url("wecom", request)


@router.post("/wecom/callback")
async def wecom_callback(request: Request):
    return await _handle("wecom", request)


@router.get("/wxkf/callback")
def wxkf_verify(request: Request):
    return _verify_url("wxkf", request)


@router.post("/wxkf/callback")
async def wxkf_callback(request: Request):
    return await _handle("wxkf", request)


class NoticeReq(BaseModel):
    channel: str = Field(default="wecom")
    run_id: str


@router.post("/notify/approval")
def approval_notice(req: NoticeReq):
    """按 run 生成审批通知 payload（预览格式，不发送）。"""
    if req.channel not in CHANNELS:
        raise HTTPException(400, f"channel 只能 {'/'.join(CHANNELS)}")
    from app.collab.chief import _store
    run = _store()[1].get(req.run_id)
    if not run:
        raise HTTPException(404, "运行不存在")
    notice = build_approval_notice(req.channel, run)
    return {"run_id": req.run_id, "notice": notice,
            "note": "无待审批子任务" if notice is None else "格式预览，未发送（待接）"}
