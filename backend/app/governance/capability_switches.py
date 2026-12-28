"""高风险能力授权开关（雇主 2026-12-28 定版）。

为什么这样做：雇主明确「不是永不授权了，这个开关还是给用户去选择」——
外发/发布/退款等能力不应平台一刀切禁止，也不应默认放开。改法是
默认关闭（安全）+ 雇主逐项开启（选择权）+ 二次确认（防误触）+
审计（可追责）+ 随时关闭（立即生效）；开启后网关仍要求员工授予
白名单与逐项审批，开关只是第一道门，不是放行证。

状态挂 STATE extra 键经 SQLite 单写落盘；缺键即默认全关，旧状态零迁移。
"""
from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.employees.job_catalog import NEVER_GRANTED
from app.platform.state_support import state_lock

router = APIRouter(prefix="/api/capability-switches", tags=["capability-switches"])

# 高风险能力清单与原 NEVER_GRANTED 同集：清单不变，语义从「永不」改「默认关」。
HIGH_RISK_TOOLS: dict[str, dict[str, str]] = {
    "refund_execute": {"label": "执行退款", "desc": "直接向买家退款（动钱）"},
    "payment_execute": {"label": "执行付款/打款", "desc": "向外部账户付款转账（动钱）"},
    "price_change": {"label": "修改价格", "desc": "改动在售商品价格"},
    "external_send": {"label": "对外发送", "desc": "向客户/外部渠道发送消息或邮件"},
    "sql_execute": {"label": "自由 SQL 执行", "desc": "绕过预注册指标直接执行 SQL"},
    "publish_execute": {"label": "直接发布", "desc": "内容/商品直接发布上线"},
    "post_payment": {"label": "财务入账", "desc": "回款认领后直接入账（动钱）"},
}
assert set(HIGH_RISK_TOOLS) == set(NEVER_GRANTED), "高风险清单须与 NEVER_GRANTED 同集"


def _main():
    from app import main  # 懒加载避免循环导入；接线只加一行 include
    return main


def _store(state: dict[str, Any]) -> dict[str, Any]:
    return state.setdefault("capability_switches", {})


def is_enabled(state: dict[str, Any], employer_id: str, tool: str) -> bool:
    """网关读取口：缺键/未开启一律 False（默认拒绝）。"""
    entry = (state.get("capability_switches") or {}).get(employer_id, {}).get(tool)
    return bool(entry and entry.get("enabled"))


def enabled_tools(state: dict[str, Any], employer_id: str) -> set[str]:
    return {t for t in HIGH_RISK_TOOLS if is_enabled(state, employer_id, t)}


def _view(state: dict[str, Any], employer_id: str) -> dict[str, Any]:
    mine = (state.get("capability_switches") or {}).get(employer_id, {})
    switches = []
    for tool, meta in HIGH_RISK_TOOLS.items():
        entry = mine.get(tool) or {}
        switches.append({
            "tool": tool, "label": meta["label"], "desc": meta["desc"],
            "enabled": bool(entry.get("enabled")),
            "actor": entry.get("actor"), "reason": entry.get("reason"),
            "updated_at": entry.get("updated_at"),
            # 开启后仍走审批档：逐项审批不可被 session/none/信任阶梯豁免
            "approval_required": "per_item",
        })
    return {"employer_id": employer_id, "switches": switches,
            "note": "默认关闭；开启须二次确认并审计，可随时关闭；开启后仍须授予员工并逐项审批"}


class SwitchReq(BaseModel):
    employer_id: str = "default"
    enabled: bool
    confirm: bool = False  # 二次确认：开启时必须为 True（前端弹确认框后回传）
    actor: str = Field(default="employer", max_length=64)
    reason: str | None = Field(default=None, max_length=200)


@router.get("")
def list_switches(employer_id: str = "default"):
    return _view(_main().STATE, employer_id)


@router.get("/audit")
def switch_audit(employer_id: str = "default"):
    rows = [e for e in _main().STATE["audit"]
            if e.get("event", "").startswith("capability_switch")
            and e.get("employer_id", "default") == employer_id]
    return {"employer_id": employer_id, "audit": rows}


@router.put("/{tool}")
def set_switch(tool: str, req: SwitchReq):
    if tool not in HIGH_RISK_TOOLS:
        raise HTTPException(404, f"未知高风险能力：{tool}")
    main = _main()
    with state_lock:
        store = _store(main.STATE)
        mine = store.setdefault(req.employer_id, {})
        current = bool((mine.get(tool) or {}).get("enabled"))
        if req.enabled and not req.confirm:
            main.audit("capability_switch_enable_rejected", employer_id=req.employer_id,
                       tool=tool, actor=req.actor, reason="missing_second_confirmation")
            main.save()
            raise HTTPException(400, "开启高风险能力须二次确认（confirm=true），开关保持关闭")
        changed = current != req.enabled
        mine[tool] = {"enabled": req.enabled, "actor": req.actor,
                      "reason": req.reason, "updated_at": time.time()}
        if changed:
            main.audit("capability_switch_enabled" if req.enabled
                       else "capability_switch_disabled",
                       employer_id=req.employer_id, tool=tool,
                       actor=req.actor, reason=req.reason)
        main.save()
    return {"tool": tool, "enabled": req.enabled, "changed": changed,
            **_view(main.STATE, req.employer_id)}
