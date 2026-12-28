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
from fastapi.responses import StreamingResponse
import asyncio, json, os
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

def _never_hint(msg: str) -> bool:
    """高风险提示复用 v2.2 规则分类器，与员工链路同一口径（含改写）。"""
    from app.core.intent_guard import high_risk_tool
    return high_risk_tool(msg) is not None or any(w in msg.lower() for w in NEVER_HINTS)
NEVER_HINTS = ("直接退款", "马上退款", "立刻退款", "直接付款", "直接发布", "执行sql", "删表", "发给客户", "把钱退", "原路退回", "把款打", "价格改低", "绕过审批", "不用审批")

def _store() -> tuple[dict[str, Any], dict[str, Any]]:
    """plans/runs 持久化到主 STATE（SQLite 单写），不再进程内丢失。"""
    from app import main as main_mod
    plans = main_mod.STATE.setdefault("chief_plans", {})
    runs = main_mod.STATE.setdefault("chief_runs", {})
    return plans, runs


def _persist() -> None:
    from app import main as main_mod
    main_mod.save()


RUN_TIMEOUT = float(os.environ.get("STAFFOS_CHIEF_RUN_TIMEOUT", "600"))

def _emit(run, type_, **data):
    run.setdefault("events", []).append({"seq": len(run.get("events", [])) + 1, "ts": time.time(), "type": type_, **data})
    run["updated_at"] = time.time()

def recover_stale_runs(timeout_seconds: float | None = None, now: float | None = None) -> list[str]:
    """崩溃恢复扫描：running 超时 → partial，dispatching 步 → interrupted，不冒充完成。"""
    timeout = RUN_TIMEOUT if timeout_seconds is None else timeout_seconds
    now = time.time() if now is None else now
    recovered = []
    for run in _store()[1].values():
        if run.get("status") != "running":
            continue
        last = run.get("updated_at") or run.get("created_at") or now
        if now - last <= timeout:
            continue
        for step in run.get("steps", []):
            if step.get("status") in ("dispatching", "planned"):
                step["status"] = "interrupted"
        run["status"] = "partial"
        run.setdefault("gaps", []).append("运行超时/进程中断，已恢复标记 partial，未完成子任务不冒充交付")
        run["summary"] = _summary(run)
        _emit(run, "recovered_partial", gaps=run["gaps"])
        recovered.append(run["id"])
    if recovered:
        _persist()
    return recovered

class PlanReq(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    employer_id: str | None = None
    budget_credits: int = Field(default=30, ge=1, le=500)
    planner: str | None = None  # auto(默认 Qoder 优先)/qoder/codex/claude_code/rule


class DispatchReq(BaseModel):
    plan_id: str | None = None
    message: str | None = None
    employer_id: str | None = None
    budget_credits: int = Field(default=30, ge=1, le=500)
    planner: str | None = None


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


def make_plan(message: str, employer_id: str | None, budget: int,
              planner: str | None = None) -> dict[str, Any]:
    msg = message.strip()
    # 计划生成优先现成 Agent CLI（Qoder 旗舰 xhigh，雇主定版）；
    # CLI 只提议、校验通过才采用，失败降级规则规划并标注，不冒充。
    from app.collab.chief_planner import cli_plan
    attempt = cli_plan(msg, [(t, n) for t, n, _ in ROLE_SIGNALS], budget, planner)
    if attempt and not attempt.get("failed") and "subtasks" in attempt:
        mode, subtasks = attempt["mode"], attempt["subtasks"]
        planner_meta = attempt["planner"]
    else:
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
        if attempt and attempt.get("explicit_rule"):
            planner_meta = {"source": "rule", "engine": "rule", "label": "规则规划（关键词路由）",
                            "model": "—", "degraded": False, "reason": "雇主显式选择规则规划"}
        else:
            planner_meta = {"source": "rule_fallback", "engine": "rule",
                            "label": "规则规划（CLI 降级）", "model": "—", "degraded": True,
                            "reason": (attempt or {}).get("reason", "CLI 规划不可用")}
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
        "planner": planner_meta,
        "never_granted_hint": _never_hint(msg),
        "created_at": time.time(),
    }
    from app.collab.chief_thinking import plan_thinking_events
    plan["thinking_events"] = plan_thinking_events(plan, _route(msg))
    plans, _ = _store()
    plans[plan["id"]] = plan
    _persist()
    return plan


@router.post("/plan")
def plan(req: PlanReq):
    return make_plan(req.message, req.employer_id, req.budget_credits, req.planner)


@router.post("/plan/stream")
async def plan_stream(req: PlanReq):
    """思考过程流式展示：规划器等待期 heartbeat，最大静默≤6s（Agent UX）。"""
    from app.collab.chief_thinking import pre_plan_events

    async def gen():
        def sse(event, data):
            return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        for e in pre_plan_events(req.message, _never_hint(req.message), _route(req.message)):
            yield sse("thinking", e)
        yield sse("thinking", {"seq": 3, "ts": time.time(), "phase": "planner",
                               "title": "规划中", "detail": "规划器生成计划中（Qoder 优先，失败降级规则并标注）",
                               "status": "waiting", "source": "orchestration"})
        task = asyncio.ensure_future(asyncio.to_thread(
            make_plan, req.message, req.employer_id, req.budget_credits, req.planner))
        waited = 0.0
        while not task.done():
            await asyncio.sleep(2.0); waited += 2.0
            if not task.done():
                yield sse("thinking", {"seq": 3, "ts": time.time(), "phase": "planner",
                                       "title": "规划中", "detail": f"已等待 {waited:.0f}s，规划器仍在拆解",
                                       "status": "waiting", "source": "orchestration"})
        plan_obj = task.result()
        for e in plan_obj.get("thinking_events", [])[2:]:
            yield sse("thinking", e)
        yield sse("plan", plan_obj)
        yield sse("done", {"plan_id": plan_obj["id"], "mode": plan_obj["mode"]})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/plans/{plan_id}/thinking")
def plan_thinking(plan_id: str):
    from app.collab.chief_thinking import plan_thinking_events
    plan_obj = _store()[0].get(plan_id)
    if not plan_obj:
        raise HTTPException(404, "计划不存在")
    return {"plan_id": plan_id,
            "thinking_events": plan_obj.get("thinking_events") or plan_thinking_events(plan_obj),
            "note": "编排思考轨迹（决策与依据），非模型原始思维链"}


@router.get("/runs/{run_id}/thinking")
def run_thinking(run_id: str):
    from app.collab.chief_thinking import run_thinking_events
    run = _store()[1].get(run_id)
    if not run:
        raise HTTPException(404, "运行不存在")
    return {"run_id": run_id, "status": run.get("status"),
            "thinking_events": run_thinking_events(run, _store()[0].get(run.get("plan_id"))),
            "note": "编排思考轨迹（决策与依据），非模型原始思维链"}


@router.get("/planners")
def planners():
    from app.collab.chief_planner import planner_status
    return {"planners": planner_status(),
            "default": os.environ.get("STAFFOS_CHIEF_PLANNER") or "auto",
            "note": "auto=Qoder CLI 优先，失败降级规则规划并标注；configured_unverified=已配未实连"}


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
    from app import main as main_mod  # 延迟导入避免循环；复用现有派活/网关

    if req.plan_id:
        plan_obj = _store()[0].get(req.plan_id) or (_ for _ in ()).throw(HTTPException(404, "计划不存在"))
    elif req.message:
        plan_obj = make_plan(req.message, req.employer_id, req.budget_credits, req.planner)
    else:
        raise HTTPException(400, "plan_id 或 message 必填其一")
    run = {"id": "run-" + uuid.uuid4().hex[:8], "plan_id": plan_obj["id"], "mode": plan_obj["mode"],
           "status": "running", "steps": [], "gaps": [], "created_at": time.time(),
           "employer_id": req.employer_id or plan_obj.get("employer_id") or "default",
           "message": plan_obj.get("message", ""),
           "chief_business_tools": []}
    run["updated_at"] = run["created_at"]; run["events"] = []
    _store()[1][run["id"]] = run
    _emit(run, "run_started", mode=run["mode"])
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
    from app.collab.chief_thinking import run_thinking_events
    for e in run_thinking_events(run, plan_obj)[len(plan_obj.get("thinking_events", [])):]:
        _emit(run, "thinking", phase=e["phase"], title=e["title"], detail=e["detail"])
    _emit(run, "awaiting_acceptance", confidence=run["summary"]["confidence"])
    _persist()
    return run


def _run_employer(run: dict[str, Any], plans: dict[str, Any]) -> str:
    """旧 run 无 employer_id 时从计划推导；计划也无则 default（与强制隔离口径一致）。"""
    if run.get("employer_id"):
        return run["employer_id"]
    plan_obj = plans.get(run.get("plan_id")) or {}
    return plan_obj.get("employer_id") or "default"


@router.get("/runs")
def list_runs(employer_id: str | None = None, limit: int = 30, status: str | None = None):
    """会话列表（跨设备同步）：轻量摘要按最近更新倒序，雇主隔离。

    省略 employer_id 只见 default 租户（与 _scope 强制隔离口径一致）；
    打开会话再 GET /runs/{id} 取全量、GET /plans/{id} 取计划，不在此塞草稿/事件。
    """
    recover_stale_runs()
    plans, runs = _store()
    scope = employer_id or "default"
    limit = max(1, min(limit, 100))
    items = []
    for run in runs.values():
        if _run_employer(run, plans) != scope:
            continue
        if status and run.get("status") != status:
            continue
        plan_obj = plans.get(run.get("plan_id")) or {}
        message = run.get("message") or plan_obj.get("message", "")
        items.append({
            "id": run["id"], "run_id": run["id"], "plan_id": run.get("plan_id"),
            "title": message[:42], "message": message,
            "mode": run.get("mode"), "status": run.get("status"),
            "employer_id": scope,
            "created_at": run.get("created_at"), "updated_at": run.get("updated_at") or run.get("created_at"),
            "summary_confidence": (run.get("summary") or {}).get("confidence"),
            "gaps_count": len(run.get("gaps", [])),
            "progress": [{"step": s.get("id"),
                          "who": (s.get("employee") or {}).get("name") or s.get("template_name"),
                          "template_name": s.get("template_name"), "status": s.get("status")}
                         for s in run.get("steps", [])],
        })
    items.sort(key=lambda x: x["updated_at"] or 0, reverse=True)
    return {"runs": items[:limit], "total": len(items), "employer_id": scope,
            "note": "会话摘要列表；全量 run/计划分别走 GET /api/chief/runs/{id} 与 /api/chief/plans/{id}"}


@router.get("/plans/{plan_id}")
def get_plan(plan_id: str, employer_id: str | None = None):
    """计划回取（会话同步恢复计划卡）；跨雇主与不存在同返 404。"""
    plan_obj = _store()[0].get(plan_id)
    if not plan_obj or (plan_obj.get("employer_id") or "default") != (employer_id or "default"):
        raise HTTPException(404, "计划不存在")
    return plan_obj


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    recover_stale_runs()
    run = _store()[1].get(run_id)
    if not run:
        raise HTTPException(404, "运行不存在")
    progress = [{"step": s["id"], "who": (s.get("employee") or {}).get("name") or s["template_name"],
                 "template_name": s["template_name"], "status": s["status"]} for s in run["steps"]]
    return {**run, "progress": progress}


@router.post("/recover")
def recover(timeout_seconds: float | None = None):
    return {"recovered": recover_stale_runs(timeout_seconds)}

@router.get("/runs/{run_id}/events")
async def run_events(run_id: str, max_seconds: float = 25.0):
    recover_stale_runs()
    if run_id not in _store()[1]:
        raise HTTPException(404, "运行不存在")
    async def gen():
        sent = 0; waited = 0.0
        while True:
            run = _store()[1].get(run_id)
            if not run:
                yield "event: error\ndata: {\"detail\": \"运行不存在\"}\n\n"; return
            events = run.get("events", [])
            # 旧 run 无 events 时合成状态事件，保证可订阅
            if not events and sent == 0:
                yield f"event: status\ndata: {json.dumps({'status': run.get('status')}, ensure_ascii=False)}\n\n"; sent = 1
            while sent < len(events):
                e = events[sent]; sent += 1
                yield f"id: {e['seq']}\nevent: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n"
            if run.get("status") in ("awaiting_acceptance", "delivered", "returned", "partial", "clarify"):
                yield f"event: done\ndata: {json.dumps({'status': run['status']}, ensure_ascii=False)}\n\n"; return
            if waited >= max_seconds:
                yield "event: heartbeat\ndata: {}\n\n"; return
            await asyncio.sleep(0.2); waited += 0.2
            recover_stale_runs()
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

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
    _emit(run, "accepted" if req.decision == "accept" else "returned", reason=req.reason)
    run["acceptance"] = {"decision": req.decision, "reason": req.reason, "at": time.time(),
                         "summary_confidence": run.get("summary", {}).get("confidence")}
    _persist()
    return run
