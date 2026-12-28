"""渠道真实闭环：接收 → 草拟 → 审批 → 发送开关 → 回执（圆桌实施2）。

为什么：圆桌 P0「一条渠道打穿」——此前渠道只接收派活、生成审批通知
格式，发送与回执未通，老板仍手动复制。接渠道 ≠ 自动外发：发送须
三者齐——雇主开关开启 external_send（默认关，雇主审核选择）+
员工授予白名单含 external_send + 本条草稿已逐项审批；发送唯一
入口 gateway_call，开关关时网关零下游拦截。

无真实账号（未配 corp secret）transport 如实返回 pending_connection，
绝不冒充 sent；配齐后走企微/微信客服官方 API 薄适配（不引 SDK）。
闭环记录存 STATE extra 键经 SQLite 单写落盘。
"""
from __future__ import annotations

import hashlib
import os
import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/channel-loop", tags=["channel-loop"])


def _main():
    from app import main  # 懒加载避免循环导入；接线只加一行 include
    return main


def _loops(state: dict[str, Any]) -> dict[str, Any]:
    return state.setdefault("channel_loops", {})


def create_loop(channel: str, msg: dict[str, Any], run: dict[str, Any],
                employer_id: str) -> dict[str, Any]:
    """接收钩子：入站消息派活后建闭环单，关联 run/task/员工。"""
    main = _main()
    steps = [s for s in run.get("steps", []) if s.get("task")]
    loop = {
        "id": "loop-" + uuid.uuid4().hex[:10],
        "channel": channel, "employer_id": employer_id,
        "msg_id": msg.get("msg_id", ""), "from_user": msg.get("from_user", ""),
        "inbound": msg.get("content", ""), "run_id": run.get("id"),
        "task_ids": [s["task"]["id"] for s in steps],
        "employee_id": (steps[0].get("employee") or {}).get("id") if steps else None,
        "stage": "drafted" if steps else "received",
        "receipt": None, "created_at": time.time(), "updated_at": time.time(),
        "history": [{"stage": "received", "ts": time.time()},
                    {"stage": "drafted" if steps else "received", "ts": time.time(),
                     "note": f"{len(steps)} 个子任务草稿待审批" if steps else "无子任务，未冒充交付"}],
    }
    _loops(main.STATE)[loop["id"]] = loop
    main.audit("channel_loop_created", loop=loop["id"], channel=channel,
               employer_id=employer_id, run=run.get("id"))
    main.save()
    return loop


def _refresh(loop: dict[str, Any]) -> dict[str, Any]:
    """草稿/审批状态以主 STATE 任务为准刷新（审批在工作台裁决）。"""
    main = _main()
    tasks = [main.STATE["tasks"][tid] for tid in loop["task_ids"]
             if tid in main.STATE["tasks"]]
    loop["tasks"] = [{"id": t["id"], "status": t["status"],
                      "draft": t.get("draft", ""), "citations": t.get("citations", []),
                      "confidence": t.get("confidence"),
                      "approval_id": t.get("approval_id"),
                      "approval_version": t.get("approval_version")} for t in tasks]
    if loop["stage"] in ("drafted", "approved", "rejected", "blocked_switch_off",
                         "blocked_not_granted", "pending_connection", "send_failed",
                         "failed"):  # 平台回执失败可重试发送，不锁死
        if tasks and all(t["status"] == "delivered" for t in tasks):
            loop["stage"] = "approved"
        elif tasks and any(t["status"] == "rejected" for t in tasks):
            loop["stage"] = "rejected"
        elif tasks:
            loop["stage"] = "drafted"
    return loop


def _get(loop_id: str, employer_id: str | None) -> dict[str, Any]:
    loop = _loops(_main().STATE).get(loop_id)
    if not loop or (employer_id is not None and loop["employer_id"] != employer_id):
        raise HTTPException(404, "闭环单不存在")  # 跨雇主与不存在同码防 IDOR
    return _refresh(loop)


def _secret(channel: str) -> tuple[str, str]:
    prefix = "STAFFOS_WECOM" if channel == "wecom" else "STAFFOS_WXKF"
    return (os.getenv(f"{prefix}_CORP_ID", "").strip(),
            os.getenv(f"{prefix}_SECRET", "").strip())


def send_via_channel(channel: str, to_user: str, content: str) -> dict[str, Any]:
    """官方 API 薄适配。无 secret 如实 pending_connection，不冒充已发送。"""
    corp_id, secret = _secret(channel)
    if not corp_id or not secret:
        return {"sent": False, "delivery": "pending_connection",
                "note": "待接：未配置渠道 corp_id/secret，未发送"}
    import httpx  # 已有依赖；超时+显式错误，不静默失败
    base = "https://qyapi.weixin.qq.com/cgi-bin"
    with httpx.Client(timeout=8.0) as client:
        tok = client.get(f"{base}/gettoken",
                         params={"corpid": corp_id, "corpsecret": secret}).json()
        if not tok.get("access_token"):
            return {"sent": False, "delivery": "send_failed",
                    "note": f"gettoken 失败 errcode={tok.get('errcode')}"}
        if channel == "wecom":
            agent_id = os.getenv("STAFFOS_WECOM_AGENT_ID", "").strip()
            resp = client.post(f"{base}/message/send",
                               params={"access_token": tok["access_token"]},
                               json={"touser": to_user, "msgtype": "text",
                                     "agentid": int(agent_id) if agent_id.isdigit() else agent_id,
                                     "text": {"content": content}}).json()
        else:
            resp = client.post(f"{base}/kf/send_msg",
                               params={"access_token": tok["access_token"]},
                               json={"touser": to_user, "msgtype": "text",
                                     "text": {"content": content}}).json()
    if resp.get("errcode") not in (0, None):
        return {"sent": False, "delivery": "send_failed",
                "note": f"官方 API errcode={resp.get('errcode')} {resp.get('errmsg', '')}"}
    return {"sent": True, "delivery": "sent",
            "provider_msg_id": str(resp.get("msgid") or resp.get("msg_id") or "")}


class SendReq(BaseModel):
    employer_id: str | None = None
    actor: str = Field(default="employer", max_length=64)


class ReceiptReq(BaseModel):
    employer_id: str | None = None
    status: str  # delivered / read / failed（平台回执）
    provider_msg_id: str = ""
    note: str | None = Field(default=None, max_length=200)


@router.get("")
def list_loops(employer_id: str | None = None):
    rows = [_refresh(dict(v)) for v in _loops(_main().STATE).values()
            if employer_id is None or v["employer_id"] == employer_id]
    rows.sort(key=lambda r: r["created_at"], reverse=True)
    return {"loops": rows}


@router.get("/stats")
def loop_stats(employer_id: str | None = None):
    rows = [v for v in _loops(_main().STATE).values()
            if employer_id is None or v["employer_id"] == employer_id]
    by_stage: dict[str, int] = {}
    for r in rows:
        _refresh(r)
        by_stage[r["stage"]] = by_stage.get(r["stage"], 0) + 1
    sent = by_stage.get("sent", 0) + by_stage.get("delivered", 0)
    return {"total": len(rows), "by_stage": by_stage,
            "sent": sent,
            "note": "自动交付率/采纳率须真实样本后计算，此处只报阶段计数不编造比率"}


@router.get("/{loop_id}")
def get_loop(loop_id: str, employer_id: str | None = None):
    return _get(loop_id, employer_id)


@router.post("/{loop_id}/send")
def send_loop(loop_id: str, req: SendReq):
    """发送裁决：审批门禁 → 开关（默认关）→ 授予 → 网关 → 回执。"""
    main = _main()
    loop = _get(loop_id, req.employer_id)
    if loop["stage"] == "sent" and loop.get("receipt"):
        return {**loop, "idempotent": True, "note": "已发送，重复请求不重发"}
    if loop["stage"] == "rejected":
        raise HTTPException(409, "草稿已被驳回，不发送")
    if loop["stage"] != "approved":
        raise HTTPException(409, "草稿未逐项审批通过，不发送（审批是发送前置门禁）")
    emp = main.STATE["employees"].get(loop.get("employee_id") or "")
    if not emp:
        raise HTTPException(409, "无承办员工，无法经网关发送")
    content = "\n".join(t["draft"] for t in loop["tasks"] if t["draft"])
    digest = hashlib.sha256(content.encode()).hexdigest()[:12]
    from app.governance.capability_switches import is_enabled
    if not is_enabled(main.STATE, loop["employer_id"], "external_send"):
        # 开关默认关：不进网关下游，记 blocked 回执，雇主审核开启后可重发
        loop["stage"] = "blocked_switch_off"
        loop["receipt"] = {"status": "blocked_switch_off", "sent": False,
                           "downstream_calls": 0, "ts": time.time(),
                           "note": "external_send 开关默认关闭，雇主二次确认开启后可发送"}
        loop["history"].append({"stage": "blocked_switch_off", "ts": time.time()})
        loop["updated_at"] = time.time()
        main.audit("channel_loop_send_blocked", loop=loop["id"],
                   employer_id=loop["employer_id"], reason="high_risk_switch_off",
                   actor=req.actor)
        main.save()
        return loop
    if "external_send" not in emp["grant"]["tools"]:
        loop["stage"] = "blocked_not_granted"
        loop["receipt"] = {"status": "blocked_not_granted", "sent": False,
                           "downstream_calls": 0, "ts": time.time(),
                           "note": "开关已开但员工未授予 external_send"}
        loop["history"].append({"stage": "blocked_not_granted", "ts": time.time()})
        loop["updated_at"] = time.time()
        main.audit("channel_loop_send_blocked", loop=loop["id"],
                   employer_id=loop["employer_id"], reason="not_in_whitelist",
                   actor=req.actor)
        main.save()
        return loop
    before = main.STATE["downstream_calls"]
    # 每次真实尝试独立幂等键：pending_connection/send_failed 后配齐账号
    # 重试必须真发，不能被网关幂等缓存挡回旧结果；已 sent 由上方 stage
    # 守卫幂等不重发。attempt 落盘留痕。
    loop["send_attempts"] = int(loop.get("send_attempts") or 0) + 1
    try:
        result = main.gateway_call(
            emp, "external_send",
            lambda: send_via_channel(loop["channel"], loop["from_user"], content),
            approved=True,  # 本条草稿已逐项审批（上方门禁），审批档不豁免
            idempotency_key=f"channel-loop:{loop['id']}:{digest}:a{loop['send_attempts']}")
    except main.GrantDenied as e:
        loop["stage"] = "blocked_switch_off"
        loop["receipt"] = {"status": "blocked", "sent": False,
                           "downstream_calls": main.STATE["downstream_calls"] - before,
                           "ts": time.time(), "note": e.reason}
        main.save()
        return loop
    loop["stage"] = "sent" if result.get("sent") else result.get("delivery", "pending_connection")
    loop["receipt"] = {"status": loop["stage"], "sent": bool(result.get("sent")),
                       "provider_msg_id": result.get("provider_msg_id", ""),
                       "downstream_calls": main.STATE["downstream_calls"] - before,
                       "ts": time.time(), "note": result.get("note", "")}
    loop["history"].append({"stage": loop["stage"], "ts": time.time()})
    loop["updated_at"] = time.time()
    main.audit("channel_loop_sent" if result.get("sent") else "channel_loop_send_pending",
               loop=loop["id"], employer_id=loop["employer_id"], actor=req.actor,
               delivery=loop["stage"])
    main.save()
    return loop


@router.post("/{loop_id}/receipt")
def record_receipt(loop_id: str, req: ReceiptReq):
    """平台回执登记（送达/已读/失败）：只更新已发送单，不伪造发送。"""
    if req.status not in ("delivered", "read", "failed"):
        raise HTTPException(400, "status 只能 delivered/read/failed")
    main = _main()
    loop = _get(loop_id, req.employer_id)
    if loop["stage"] not in ("sent", "delivered", "read"):
        raise HTTPException(409, f"当前阶段 {loop['stage']} 未发送，不能登记送达回执")
    loop["stage"] = req.status
    loop["receipt"] = {**(loop.get("receipt") or {}), "status": req.status,
                       "provider_msg_id": req.provider_msg_id
                       or (loop.get("receipt") or {}).get("provider_msg_id", ""),
                       "receipt_ts": time.time(), "note": req.note or ""}
    loop["history"].append({"stage": req.status, "ts": time.time()})
    loop["updated_at"] = time.time()
    main.audit("channel_loop_receipt", loop=loop["id"],
               employer_id=loop["employer_id"], status=req.status)
    main.save()
    return loop
