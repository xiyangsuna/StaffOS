"""总收口思考过程事件：可审计的编排决策轨迹，流式展示给雇主。

诚实边界：展示的是意图判定/风险扫描/规划器选择/拆解/选人/预算/契约等
编排决策与依据，不是模型原始思维链（CoT 不外显、不编造）。
"""
from __future__ import annotations

import time
from typing import Any

PHASES = ("intent", "risk", "planner", "decomposition", "staffing",
          "budget", "contract", "dispatch", "reflection")


def _ev(seq: int, phase: str, title: str, detail: str,
        status: str = "done", source: str = "orchestration") -> dict[str, Any]:
    return {"seq": seq, "ts": time.time(), "phase": phase, "title": title,
            "detail": detail, "status": status, "source": source}


def pre_plan_events(message: str, never_hint: bool,
                    hits: list[tuple[str, str, list[str]]]) -> list[dict[str, Any]]:
    """规划器运行前即可确定的思考：意图信号 + 风险扫描。"""
    signals = "、".join(f"{name}({'/'.join(m)})" for _, name, m in hits) or "未命中岗位信号"
    return [
        _ev(1, "intent", "理解交代", f"收到一句话交代，岗位信号：{signals}"),
        _ev(2, "risk", "风险扫描",
            "命中高风险动作提示：开关默认关、须雇主审核开启+逐项审批，计划中只标注不执行"
            if never_hint else "未命中高风险动作，按常规草稿+审批链路规划",
            status="blocked" if never_hint else "done"),
    ]


def plan_thinking_events(plan: dict[str, Any],
                         hits: list[tuple[str, str, list[str]]] | None = None
                         ) -> list[dict[str, Any]]:
    """由已生成计划构建完整思考轨迹（落盘与回放共用，旧计划可现场构建）。"""
    hits = hits if hits is not None else [
        (s["template_id"], s["template_name"], s.get("matched_signals", []))
        for s in plan.get("subtasks", [])]
    events = pre_plan_events(plan.get("message", ""),
                             bool(plan.get("never_granted_hint")), hits)
    planner = plan.get("planner") or {}
    events.append(_ev(
        3, "planner", "选择规划器",
        f"{planner.get('label', '规则规划')}"
        + (f"；降级原因：{planner['reason']}" if planner.get("degraded") else ""),
        source=planner.get("source", "rule")))
    mode = plan.get("mode")
    subs = plan.get("subtasks", [])
    if mode == "direct":
        decomp = "判定为直答：不拆任务、不派员工"
    elif mode == "clarify":
        decomp = "意图无法判定岗位：不硬拆，给候选点选（澄清≤2轮）"
    else:
        decomp = "拆为 %d 个子任务：%s" % (
            len(subs), "；".join(f"{s['template_name']}—{s['deliverable']}" for s in subs))
    events.append(_ev(4, "decomposition", "拆解任务", decomp))
    events.append(_ev(
        5, "staffing", "选员工",
        "派活时按岗位选最新上岗员工，缺岗记缺口不冒充交付" if subs
        else "无需选员工"))
    budget = (plan.get("contract") or {}).get("budget_credits")
    per = "、".join(f"{s['template_name']} {s.get('budget_credits')}" for s in subs)
    events.append(_ev(6, "budget", "预算拆分",
                      f"总预算 {budget} credits" + (f"，子任务：{per}" if per else "")))
    events.append(_ev(
        7, "contract", "定契约",
        "先定交付再选人：汇总引用齐备才 verified，任一 partial 则汇总 partial+缺口，不补全；"
        "总收口零业务工具"))
    return events


def run_thinking_events(run: dict[str, Any],
                        plan: dict[str, Any] | None) -> list[dict[str, Any]]:
    """运行思考轨迹：计划思考 + 派活/反思事件映射，seq 重新连续编号。"""
    events: list[dict[str, Any]] = []
    if plan:
        events += plan.get("thinking_events") or plan_thinking_events(plan)
    seq = len(events)
    for step in run.get("steps", []):
        seq += 1
        who = (step.get("employee") or {}).get("name") or "无已上岗员工"
        events.append(_ev(seq, "dispatch", f"派活·{step['template_name']}",
                          f"负责人 {who}，状态 {step['status']}"))
    summary = run.get("summary") or {}
    if summary:
        seq += 1
        events.append(_ev(
            seq, "reflection", "验收反思",
            f"汇总 {summary.get('confidence', 'partial')}，引用 {len(summary.get('citations', []))} 条，"
            f"缺口 {len(summary.get('gaps', []))} 项；不提升证据等级、不补全"))
    return events
