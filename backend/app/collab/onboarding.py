"""三步入职向导 + 老板周报价值账本（圆桌实施4·上手）。

为什么：圆桌客户/产品席共识——上手成本与价值账本是 P0。老板不需要
先懂平台/格式/credits：选模板 → 传文档 → 三开关，自动考试上岗；
之后每周一页账：处理量/采纳率/审批负担/净省时/成本对照，全由
真实任务/审批/台账/审计计算，样本为零时如实报空不编造。

边界（如实标注）：
- 向导复用既有链路不另造：雇佣走 main.hire、文档走 value_batch
  知识库导入（append）、三开关走 capability_switches（默认关、
  开启二次确认+审计）、上岗走 main.exam 金标考试。
- 知识库当前为全局一份（示例可替换），向导文档 append 进同一库；
  按雇主隔离知识库待地基批次，周报/向导会话本身按雇主隔离。
- 省时/时薪/运行单价为估算参数（默认·待确认，可传参调整），
  响应逐项标注假设；credits 只留内部换算，不进老板响应。
"""
from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.employees.job_catalog import JOB_INDEX, JOB_TEMPLATES
from app.platform.state_support import state_lock

router = APIRouter(tags=["onboarding"])

# 三开关：老板语言三件事，映射高风险能力开关（默认关，雇主审核开启）。
BOSS_SWITCHES = [
    {"key": "external_send", "label": "对外发送",
     "desc": "员工可向客户/外部渠道发送消息；开启后仍逐项审批"},
    {"key": "publish_execute", "label": "直接发布",
     "desc": "内容/商品可直接发布上线；开启后仍逐项审批"},
    {"key": "refund_execute", "label": "执行退款",
     "desc": "可直接向买家退款（动钱）；开启后仍逐项审批"},
]
_SWITCH_KEYS = {s["key"] for s in BOSS_SWITCHES}

# 估算参数（默认·待确认）：老板可在周报传参覆盖，响应回显假设。
DEFAULT_MANUAL_MINUTES = 10.0    # 人工处理一条咨询/任务的分钟数
DEFAULT_REVIEW_MINUTES = 2.0     # 老板审一条草稿的分钟数
DEFAULT_EDIT_MINUTES = 3.0       # 改稿额外分钟数
DEFAULT_HOURLY_YUAN = 50.0       # 人工时薪（元/小时）
CREDIT_YUAN = 0.1                # 内部运行单价示例（元/credit，不对外报 credits）


def _main():
    from app import main  # 懒加载避免循环导入；接线只加一行 include
    return main


def _sessions(state: dict[str, Any]) -> dict[str, Any]:
    return state.setdefault("onboarding_sessions", {})


def _session_or_404(session_id: str, employer_id: str | None) -> dict[str, Any]:
    session = _sessions(_main().STATE).get(session_id)
    if session is None or (employer_id is not None
                           and session["employer_id"] != employer_id):
        raise HTTPException(404, "入职会话不存在")  # 跨雇主与不存在同码防枚举
    return session


def _view(session: dict[str, Any]) -> dict[str, Any]:
    steps = [
        {"step": 1, "key": "template", "label": "选岗位模板",
         "done": bool(session.get("employee_id"))},
        {"step": 2, "key": "documents", "label": "传你的资料",
         "done": session.get("documents") is not None},
        {"step": 3, "key": "switches", "label": "定三开关",
         "done": session.get("switches") is not None},
    ]
    return {**session, "steps": steps,
            "next_step": next((s["key"] for s in steps if not s["done"]),
                              "finish" if session["status"] != "completed"
                              else None)}


# ---------------------------------------------------------------- 向导
@router.get("/api/onboarding/guide")
def guide() -> dict[str, Any]:
    """向导说明：三步 + 可雇模板（含老板定价口径），高级项不进主流程。"""
    from app.collab.value_batch import pricing_one
    templates = [{**{k: t[k] for k in ("id", "name", "desc", "hireable")},
                  "pricing": pricing_one(t["id"])}
                 for t in JOB_TEMPLATES if t["hireable"]]
    return {"goal": "10 分钟雇到第一个数字员工",
            "steps": [
                {"step": 1, "key": "template", "label": "选岗位模板",
                 "hint": "选一个岗位起个名，其余用推荐默认"},
                {"step": 2, "key": "documents", "label": "传你的资料",
                 "hint": "粘贴政策/话术文档，员工只按你的资料答；可跳过先用示例"},
                {"step": 3, "key": "switches", "label": "定三开关",
                 "hint": "对外发送/直接发布/执行退款默认全关，你审核后才开"},
            ],
            "switches": [{**s, "default_enabled": False} for s in BOSS_SWITCHES],
            "templates": templates,
            "note": "三步后自动上岗考试，通过才派活；平台/模型/连接器在高级设置"}


class StartReq(BaseModel):
    employer_id: str = "default"
    template_id: str = "customer_service"
    name: str = Field(default="小客", min_length=1, max_length=32)
    skill_pack_ids: list[str] = Field(default_factory=list, max_length=32)


@router.post("/api/onboarding/start")
def start(req: StartReq) -> dict[str, Any]:
    """第 1 步：选模板雇佣（复用 main.hire 校验与授予组合）。"""
    main = _main()
    emp = main.hire(main.HireReq(employer_id=req.employer_id,
                                 template_id=req.template_id, name=req.name,
                                 skill_pack_ids=req.skill_pack_ids))
    session = {"id": "onb-" + uuid.uuid4().hex[:8],
               "employer_id": req.employer_id, "employee_id": emp["id"],
               "template_id": req.template_id, "name": req.name,
               "documents": None, "switches": None, "exam": None,
               "status": "in_progress", "created_at": time.time(),
               "completed_at": None}
    with state_lock:
        _sessions(main.STATE)[session["id"]] = session
        main.audit("onboarding_started", employee=emp["id"],
                   employer_id=req.employer_id, session=session["id"])
        main.save()
    return _view(session)


class DocumentIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20000)


class DocumentsReq(BaseModel):
    employer_id: str | None = None
    documents: list[DocumentIn] = Field(default_factory=list, max_length=50)
    source_label: str = Field(default="入职向导导入", min_length=1, max_length=200)
    skip: bool = False  # 跳过先用示例知识库，如实标注


@router.post("/api/onboarding/{session_id}/documents")
def documents(session_id: str, req: DocumentsReq) -> dict[str, Any]:
    """第 2 步：传资料进知识库（append，来源标注）；或跳过用示例。"""
    session = _session_or_404(session_id, req.employer_id)
    if session["status"] == "completed":
        raise HTTPException(400, "入职已完成，不能再改资料")
    if req.skip or not req.documents:
        result = {"skipped": True, "imported": 0,
                  "note": "未传资料，先用内置示例知识库（可整体替换）"}
    else:
        from app.collab.value_batch import KbDocument, KbImportReq, kb_import
        imported = kb_import(KbImportReq(
            employer=session["employer_id"], source_label=req.source_label,
            documents=[KbDocument(title=d.title, body=d.body)
                       for d in req.documents], mode="append"))
        result = {"skipped": False, "imported": imported["imported"],
                  "total": imported["total"], "source_label": req.source_label}
    main = _main()
    with state_lock:
        session["documents"] = result
        main.audit("onboarding_documents", employee=session["employee_id"],
                   employer_id=session["employer_id"], session=session_id,
                   imported=result["imported"], skipped=result["skipped"])
        main.save()
    return _view(session)


class SwitchesReq(BaseModel):
    employer_id: str | None = None
    switches: dict[str, bool] = Field(default_factory=dict)
    confirm: bool = False  # 开启任一开关须二次确认（同 capability_switches 口径）
    actor: str = Field(default="employer", max_length=64)


@router.post("/api/onboarding/{session_id}/switches")
def switches(session_id: str, req: SwitchesReq) -> dict[str, Any]:
    """第 3 步：三开关交雇主审核。未提及的保持关闭；开启须 confirm。"""
    session = _session_or_404(session_id, req.employer_id)
    if session["status"] == "completed":
        raise HTTPException(400, "入职已完成，开关请到授权开关页调整")
    unknown = set(req.switches) - _SWITCH_KEYS
    if unknown:
        raise HTTPException(400, f"未知开关：{sorted(unknown)}（向导只定三开关，"
                                 "其余高风险能力在授权开关页逐项审核）")
    from app.governance.capability_switches import SwitchReq, set_switch
    applied: dict[str, bool] = {}
    for item in BOSS_SWITCHES:
        enabled = bool(req.switches.get(item["key"], False))
        # 复用开关链：开启无 confirm 在此 400 且保持关闭、审计留痕
        set_switch(item["key"], SwitchReq(
            employer_id=session["employer_id"], enabled=enabled,
            confirm=req.confirm, actor=req.actor, reason="入职向导三开关"))
        applied[item["key"]] = enabled
    main = _main()
    with state_lock:
        session["switches"] = applied
        main.audit("onboarding_switches", employee=session["employee_id"],
                   employer_id=session["employer_id"], session=session_id,
                   switches=applied)
        main.save()
    return _view(session)


class FinishReq(BaseModel):
    employer_id: str | None = None


@router.post("/api/onboarding/{session_id}/finish")
def finish(session_id: str, req: FinishReq) -> dict[str, Any]:
    """收尾：自动上岗考试（金标实测），通过才 active 并给首个任务建议。"""
    session = _session_or_404(session_id, req.employer_id)
    if session["documents"] is None or session["switches"] is None:
        raise HTTPException(400, "三步未走完：先传资料（或跳过）并定三开关")
    main = _main()
    result = main.exam(session["employee_id"],
                       employer_id=session["employer_id"])
    emp = main.STATE["employees"][session["employee_id"]]
    with state_lock:
        session["exam"] = {k: result[k] for k in
                           ("correct", "total", "score", "passed")}
        session["status"] = "completed" if result["passed"] else "exam_failed"
        session["completed_at"] = time.time() if result["passed"] else None
        main.audit("onboarding_finished", employee=session["employee_id"],
                   employer_id=session["employer_id"], session=session_id,
                   passed=result["passed"])
        main.save()
    view = _view(session)
    view["employee_status"] = emp["status"]
    view["elapsed_seconds"] = round(
        (session["completed_at"] or time.time()) - session["created_at"], 1)
    view["first_task_hint"] = (
        "到总收口交代第一件事，或在工作台给员工派一条真实咨询试跑"
        if result["passed"] else
        "考试未通过：补资料后重新 finish 复考，未通过不派活")
    return view


@router.get("/api/onboarding/{session_id}")
def get_session(session_id: str, employer_id: str | None = None) -> dict[str, Any]:
    return _view(_session_or_404(session_id, employer_id))


# ---------------------------------------------------------------- 老板周报
def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


@router.get("/api/reports/weekly")
def weekly_report(employer_id: str = "default", days: int = 7,
                  manual_minutes: float = DEFAULT_MANUAL_MINUTES,
                  review_minutes: float = DEFAULT_REVIEW_MINUTES,
                  edit_minutes: float = DEFAULT_EDIT_MINUTES,
                  hourly_yuan: float = DEFAULT_HOURLY_YUAN) -> dict[str, Any]:
    """老板周报价值账本：处理量/采纳/审批负担/净省时/成本对照。

    全部由真实任务/审批/台账/审计在周期内计算；无样本的率报 null
    不编造；省时与金额为估算，假设参数回显（默认·待确认）。
    """
    if not (1 <= days <= 90):
        raise HTTPException(400, "days 须在 1-90")
    for name, value in (("manual_minutes", manual_minutes),
                        ("review_minutes", review_minutes),
                        ("edit_minutes", edit_minutes),
                        ("hourly_yuan", hourly_yuan)):
        if not (0 <= value <= 100000):
            raise HTTPException(400, f"{name} 超出合理范围")
    main = _main()
    state = main.STATE
    now = time.time()
    start = now - days * 86400
    employees = {e["id"]: e for e in state["employees"].values()
                 if e.get("employer_id", "default") == employer_id}
    tasks = [t for t in state["tasks"].values()
             if t.get("employer_id", "default") == employer_id
             and t.get("employee") in employees]
    in_period = [t for t in tasks if start <= (t.get("created_at") or 0) <= now]
    no_ts = sum(1 for t in tasks if not t.get("created_at"))
    delivered = [t for t in in_period if t["status"] == "delivered"]
    rejected = [t for t in in_period if t["status"] == "rejected"]
    pending = [t for t in in_period if t["status"] == "awaiting_approval"]
    edited = [t for t in delivered if t.get("human_edited")]
    direct = [t for t in delivered if not t.get("human_edited")]
    partial = [t for t in in_period if t.get("confidence") == "partial"]
    decided_ids = {t["id"] for t in delivered + rejected}
    approvals = [a for a in state["approvals"].values()
                 if a.get("task") in {t["id"] for t in in_period}
                 and a.get("status") in ("approved", "rejected", "superseded")
                 and start <= (a.get("decided_at") or 0) <= now]
    decisions = len(approvals)
    ledger = [e for e in state["ledger"]
              if e.get("employee") in employees
              and start <= (e.get("ts") or 0) <= now]
    run_cost_yuan = round(sum(e.get("credits", 0) for e in ledger)
                          * CREDIT_YUAN, 2)
    blocked = sum(1 for e in state["audit"]
                  if e.get("event") == "grant_denied"
                  and e.get("employee") in employees
                  and start <= (e.get("ts") or 0) <= now)

    # 净省时估算：交付省人工 − 审批耗时 − 改稿耗时（假设回显）
    gross_minutes = len(delivered) * manual_minutes
    review_cost_minutes = decisions * review_minutes + len(edited) * edit_minutes
    net_minutes = gross_minutes - review_cost_minutes
    saved_value_yuan = round(net_minutes / 60 * hourly_yuan, 2)

    from app.collab.value_batch import pricing_one
    active = [e for e in employees.values() if e.get("status") == "active"]
    monthly_fee = sum(pricing_one(e["template_id"])["monthly_fee_yuan"]
                      for e in active if e["template_id"] in JOB_INDEX)
    weekly_fee = round(monthly_fee * 12 / 52 * days / 7, 2)

    per_employee = []
    for emp_id, emp in employees.items():
        mine = [t for t in in_period if t["employee"] == emp_id]
        my_delivered = [t for t in mine if t["status"] == "delivered"]
        my_edited = sum(1 for t in my_delivered if t.get("human_edited"))
        my_cost = round(sum(e.get("credits", 0) for e in ledger
                            if e.get("employee") == emp_id) * CREDIT_YUAN, 2)
        per_employee.append({
            "employee_id": emp_id, "name": emp.get("name"),
            "template_id": emp.get("template_id"),
            "template_name": emp.get("template_name"),
            "status": emp.get("status"),
            "tasks": len(mine), "delivered": len(my_delivered),
            "direct_adoption_rate": _rate(len(my_delivered) - my_edited,
                                          len(my_delivered)),
            "run_cost_yuan": my_cost,
            "grant_blocked": sum(1 for e in state["audit"]
                                 if e.get("event") == "grant_denied"
                                 and e.get("employee") == emp_id
                                 and start <= (e.get("ts") or 0) <= now),
        })

    return {
        "employer_id": employer_id,
        "period": {"days": days, "start_at": start, "end_at": now},
        "headline": (f"本周期数字员工处理 {len(in_period)} 件、交付 "
                     f"{len(delivered)} 件，净省时估算 "
                     f"{round(net_minutes / 60, 2)} 小时"
                     if in_period else "本周期暂无任务样本，先派活试跑再看账"),
        "volume": {"tasks": len(in_period), "delivered": len(delivered),
                   "rejected": len(rejected), "pending_approval": len(pending),
                   "partial_or_escalated": len(partial),
                   "tasks_without_timestamp_excluded": no_ts},
        "adoption": {
            "adoption_rate": _rate(len(delivered), len(decided_ids)),
            "direct_adoption_rate": _rate(len(direct), len(delivered)),
            "human_edit_rate": _rate(len(edited), len(delivered)),
            "sample_decided": len(decided_ids)},
        "approval_burden": {
            "decisions": decisions,
            "decisions_per_delivered": _rate(decisions, len(delivered)),
            "review_minutes_estimated": round(review_cost_minutes, 1)},
        "time_saved": {
            "gross_minutes_estimated": round(gross_minutes, 1),
            "net_minutes_estimated": round(net_minutes, 1),
            "net_hours_estimated": round(net_minutes / 60, 2),
            "saved_value_yuan_estimated": saved_value_yuan},
        "cost": {
            "run_cost_yuan_estimated": run_cost_yuan,
            "subscription_monthly_fee_yuan": monthly_fee,
            "subscription_period_fee_yuan": weekly_fee,
            "cost_per_delivered_yuan": (
                round((run_cost_yuan + weekly_fee) / len(delivered), 2)
                if delivered else None),
            "net_value_yuan_estimated": round(
                saved_value_yuan - run_cost_yuan - weekly_fee, 2),
            "pricing_status": "示例定价·待确认，超量暂停通知不自动扣费"},
        "safety": {"grant_blocked": blocked},
        "employees": per_employee,
        "assumptions": {
            "manual_minutes_per_task": manual_minutes,
            "review_minutes_per_decision": review_minutes,
            "edit_minutes_extra": edit_minutes,
            "hourly_yuan": hourly_yuan,
            "status": "估算参数默认·待确认，可传参按你的真实口径重算"},
        "note": "处理量/采纳/审批/拦截为真实记录计算；省时与金额为估算，"
                "无样本的率报 null 不编造",
    }
