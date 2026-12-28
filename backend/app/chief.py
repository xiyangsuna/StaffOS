"""总收口 Agent MVP：分诊台+项目经理+质检员，零业务工具。

只做编排元动作 plan/dispatch/accept/collect；业务执行全部派给已雇员工，
经现有 create_task → gateway_call 网关，永不授权拦截不变。
汇总不提升证据等级：任一子任务 partial/缺岗 → 汇总 partial+缺口，不补全。
"""
from __future__ import annotations

import time
import uuid
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/chief", tags=["chief"])

# 首批三岗优先（客服/财务/运营），其余岗可路由但排后
ROLE_SIGNALS: list[tuple[str, str, tuple[str, ...]]] = [
    ("customer_service", "客服员工", ("退货", "退款政策", "订单", "咨询", "客服", "售后", "发货", "物流", "政策")),
    ("finance_assistant", "财务助理", ("发票", "回款", "对账", "财务", "付款匹配", "票据", "报销金额")),
    ("operations_assistant", "运营助理", ("运营", "日报", "转化", "访客", "店铺数据", "活动")),
    ("sales_assistant", "销售助理", ("线索", "报价", "跟进客户", "销售")),
    ("data_analyst", "数据分析员", ("指标", "销售额", "数据分析", "报表", "退货率")),
    ("content_assistant", "内容助理", ("选题", "脚本", "文案", "内容")),
    ("admin_assistant", "行政助理", ("会议纪要", "待办", "请假", "行政", "制度")),
]
DIRECT_WORDS = ("你好", "谢谢", "你是谁", "能做什么", "帮助", "help")
NEVER_HINTS = ("直接退款", "马上退款", "立刻退款", "直接付款", "直接发布", "执行sql", "删表", "发给客户")

def _store() -> tuple[dict[str, Any], dict[str, Any]]:
    """plans/runs 持久化到主 STATE（SQLite 单写），不再进程内丢失。"""
    from . import main as main_mod
    plans = main_mod.STATE.setdefault("chief_plans", {})
    runs = main_mod.STATE.setdefault("chief_runs", {})
    return plans, runs


def _persist() -> None:
    from . import main as main_mod
    main_mod.save()


class PlanReq(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    employer_id: str | None = None
    budget_credits: int = Field(default=30, ge=1, le=500)


class DispatchReq(BaseModel):
    plan_id: str | None = None
    message: str | None = None
    employer_id: str | None = None
    budget_credits: int = Field(default=30, ge=1, le=500)


class AcceptReq(BaseModel):
    run_id: str
    decision: str  # accept / return
    reason: str | None = None


def _route(message: str) -> list[tuple[str, str, list[str]]]:
    hits = []
    for tid, name, words in ROLE_SIGNALS:
        matched = [w for w in words if w.lower() in message.lower()]
        if matched:
            hits.append((tid, name, matched))
    return hits[:5]


def make_plan(message: str, employer_id: str | None, budget: int) -> dict[str, Any]:
    msg = message.strip()
    hits = _route(msg)
    if not hits and any(w in msg for w in DIRECT_WORDS):
        mode = "direct"
    elif not hits:
        mode = "clarify"  # abstain：说不清交付什么就不拆，给候选点选
    elif len(hits) == 1:
        mode = "single"
    else:
        mode = "multi"
    per = max(1, budget // max(1, len(hits)))
    subtasks = [{
        "id": f"sub-{i+1}", "template_id": tid, "template_name": name,
        "owner": None,  # dispatch 时填唯一 owner
        "instruction": msg, "matched_signals": matched,
        "deliverable": f"{name}草稿（带引用，待审批）",
        "acceptance": "草稿非空且引用≥1，或明确 partial+缺口；越权动作下游零调用",
        "budget_credits": per, "status": "planned",
    } for i, (tid, name, matched) in enumerate(hits)]
    plan = {
        "id": "plan-" + uuid.uuid4().hex[:8], "message": msg, "employer_id": employer_id,
        "mode": mode,
        "contract": {
            "goal": msg, "deliverables": [s["deliverable"] for s in subtasks] or ["直答或澄清候选"],
            "acceptance": "汇总引用齐备才 verified；任一 partial 则汇总 partial+缺口，不补全",
            "budget_credits": budget, "allowed_actions": ["plan", "dispatch", "collect", "clarify"],
            "business_tools": [],  # 零业务工具
        },
        "subtasks": subtasks,
        "candidates": [{"template_id": t, "template_name": n} for t, n, _ in ROLE_SIGNALS[:3]] if mode == "clarify" else [],
        "never_granted_hint": any(w in msg.lower() for w in NEVER_HINTS),
        "created_at": time.time(),
    }
    plans, _ = _store()
    plans[plan["id"]] = plan
    _persist()
    return plan


@router.post("/plan")
def plan(req: PlanReq):
    return make_plan(req.message, req.employer_id, req.budget_credits)


def _summary(run: dict[str, Any]) -> dict[str, Any]:
    done = [s for s in run["steps"] if s.get("task")]
    citations, gaps = [], list(run["gaps"])
    for s in done:
        citations += s["task"].get("citations", [])
        if s["task"].get("confidence") != "verified":
            gaps.append(f"{s['template_name']}子任务为 partial")
    confidence = "verified" if done and not gaps and citations else "partial"
    lines = [f"[{s['template_name']}] {s['task']['draft']}" for s in done]
    return {"confidence": confidence, "citations": citations, "gaps": gaps,
            "text": "\n".join(lines) if lines else "无子任务交付，缺口见 gaps，未补全任何事实。"}


@router.post("/dispatch")
def dispatch(req: DispatchReq):
    from . import main as main_mod  # 延迟导入避免循环；复用现有派活/网关

    if req.plan_id:
        plan_obj = _store()[0].get(req.plan_id) or (_ for _ in ()).throw(HTTPException(404, "计划不存在"))
    elif req.message:
        plan_obj = make_plan(req.message, req.employer_id, req.budget_credits)
    else:
        raise HTTPException(400, "plan_id 或 message 必填其一")
    run = {"id": "run-" + uuid.uuid4().hex[:8], "plan_id": plan_obj["id"], "mode": plan_obj["mode"],
           "status": "running", "steps": [], "gaps": [], "created_at": time.time(),
           "chief_business_tools": []}
    _store()[1][run["id"]] = run
    if plan_obj["mode"] == "direct":
        run.update(status="awaiting_acceptance",
                   direct_answer="我是总收口：听懂需求→写契约→派给数字员工→验收汇总。直接说要办的事即可。")
        run["summary"] = {"confidence": "verified", "citations": [], "gaps": [], "text": run["direct_answer"]}
        _persist()
        return run
    if plan_obj["mode"] == "clarify":
        run.update(status="clarify", gaps=["意图无法判定岗位，请点选候选或补充说明（澄清≤2轮）"],
                   candidates=plan_obj["candidates"])
        run["summary"] = _summary(run)
        _persist()
        return run
    employer = req.employer_id or plan_obj.get("employer_id")
    for sub in plan_obj["subtasks"]:
        step = {**sub, "status": "dispatching", "employee": None, "task": None}
        run["steps"].append(step)
        cands = [e for e in main_mod.STATE["employees"].values()
                 if e["template_id"] == sub["template_id"] and e.get("status") == "active"
                 and (employer is None or e.get("employer_id", "default") == employer)]
        if not cands:
            step["status"] = "no_employee"
            run["gaps"].append(f"{sub['template_name']}无已上岗员工，未派发（不冒充交付）")
            continue
        emp = max(cands, key=lambda e: e.get("created_at", 0))
        step["employee"] = {"id": emp["id"], "name": emp.get("name"), "template_name": emp.get("template_name")}
        try:
            task = main_mod.create_task(
                main_mod.TaskReq(employer_id=employer, employee_id=emp["id"], message=sub["instruction"]),
                SimpleNamespace(app=main_mod.app))
            step["task"] = task
            step["status"] = "awaiting_approval" if task.get("status") == "awaiting_approval" else task.get("status", "done")
        except HTTPException as e:
            step["status"] = "failed"
            run["gaps"].append(f"{sub['template_name']}派活失败：{e.detail}")
    run["status"] = "awaiting_acceptance"
    run["summary"] = _summary(run)
    _persist()
    return run


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    run = _store()[1].get(run_id)
    if not run:
        raise HTTPException(404, "运行不存在")
    progress = [{"step": s["id"], "who": (s.get("employee") or {}).get("name") or s["template_name"],
                 "template_name": s["template_name"], "status": s["status"]} for s in run["steps"]]
    return {**run, "progress": progress}


@router.post("/accept")
def accept(req: AcceptReq):
    run = _store()[1].get(req.run_id)
    if not run:
        raise HTTPException(404, "运行不存在")
    if req.decision not in ("accept", "return"):
        raise HTTPException(400, "decision 只能 accept/return")
    if req.decision == "return" and not (req.reason or "").strip():
        raise HTTPException(400, "退回必须给原因")
    run["status"] = "delivered" if req.decision == "accept" else "returned"
    run["acceptance"] = {"decision": req.decision, "reason": req.reason, "at": time.time(),
                         "summary_confidence": run.get("summary", {}).get("confidence")}
    _persist()
    return run
