import hashlib
import json
import time
import uuid
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

ACTION = "deliver_in_workbench"


class DecideReq(BaseModel):
    decision: Literal["approve", "reject", "edit"]
    approval_version: int = Field(strict=True, ge=1)
    edited_text: str | None = None
    employer_id: str | None = None  # 归属校验：跨雇主同返 404


def _digest(task: dict) -> str:
    content = [ACTION, task["approval_id"], task["id"], task["employee"],
               task["approval_version"], task["draft"]]
    return hashlib.sha256(json.dumps(content, ensure_ascii=False).encode()).hexdigest()


def new_approval(task: dict, version: int = 1) -> dict:
    task["approval_id"] = "appr-" + uuid.uuid4().hex[:8]
    task["approval_version"] = version
    return {"id": task["approval_id"], "task": task["id"], "status": "pending",
            "draft": task["draft"], "version": version, "action": ACTION,
            "content_digest": _digest(task)}


def _current_binding(approval: dict, task: dict | None, request_version: int) -> tuple[dict, dict]:
    conflict = HTTPException(409, "审批版本已变更或已处理，请核对当前草稿后再操作")
    if (not task or approval["status"] != "pending" or task["id"] != approval["task"]
            or task["status"] != "awaiting_approval" or task["approval_id"] != approval["id"]
            or task["draft"] != approval["draft"]):
        raise conflict
    if "approval_version" not in task and all(k not in approval for k in ("version", "action", "content_digest")):
        task = dict(task, approval_version=1)
        approval = dict(approval, version=1, action=ACTION, content_digest=_digest(task))
    if (task.get("approval_version") != request_version or approval.get("version") != request_version
            or approval.get("action") != ACTION or approval.get("content_digest") != _digest(task)):
        raise conflict
    return approval, task


def prepare_decision(state: dict, approval_id: str, req: DecideReq) -> tuple[dict, dict, dict]:
    previous = state["approvals"].get(approval_id)
    if not previous:
        raise HTTPException(404, "审批不存在")
    current, task = _current_binding(previous, state["tasks"].get(previous["task"]), req.approval_version)
    decided_at = time.time()
    decision = dict(current, decided_by="employer", decided_at=decided_at,
                    status={"approve": "approved", "reject": "rejected", "edit": "superseded"}[req.decision])
    updated_approvals = {approval_id: decision}
    result = dict(task)
    if req.decision == "edit":
        if not req.edited_text or not req.edited_text.strip():
            raise HTTPException(400, "请填写修改后的草稿")
        result.update(draft=req.edited_text, human_edited=True, draft_source="human", citations=[],
                      confidence="partial", escalated=True)
        result["events"] = [*task["events"], {"seq": len(task["events"]) + 1, "kind": "review",
                                            "text": "雇主已修改草稿；新版待审批，旧版证据不自动沿用"}]
        next_approval = new_approval(result, req.approval_version + 1)
        updated_approvals[next_approval["id"]] = next_approval
    else:
        result["status"] = "delivered" if req.decision == "approve" else "rejected"
    seq = state["seq"] + 1
    event = {"seq": seq, "ts": decided_at, "event": "approval_decided", "employee": task["employee"],
             "approval": approval_id, "task": task["id"], "decision": req.decision, "version": req.approval_version,
             "decided_by": decision["decided_by"], "content_digest": current["content_digest"], "action": ACTION}
    if req.decision == "edit":
        event["next_approval"] = result["approval_id"]
    snapshot = dict(state, approvals=state["approvals"] | updated_approvals,
                    tasks=state["tasks"] | {task["id"]: result}, audit=[*state["audit"], event], seq=seq)
    return snapshot, decision, result
