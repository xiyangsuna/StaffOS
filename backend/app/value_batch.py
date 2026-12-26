"""价值批次（圆桌第二轮共识）：知识库导入 / 定价统一口径 / 信任阶梯。

对应共识：RT-02 示例数据无替换入口、RT-06 定价三套打架、
RT-01 审批负担无信任阶梯。接线最小化：独立 router，main.py 只加一行 include。

边界（如实标注）：
- 知识库导入原地替换 main.KB（kb_search 立即生效），来源逐条标注；
  持久化随地基批次（SQLite 单写）收口，本模块状态为进程内。
- 定价为示例口径（默认·待确认，可整体替换）：对外只出
  「每员工月费 + 含咨询量 + 封顶」，credits 只留内部换算，不进响应。
- 信任阶梯只免低风险草稿的逐项审批；NEVER_GRANTED（动钱/外发等）
  永不免审、永不授权，本期不做自动外发（圆桌共识，红线不改）。
"""
from __future__ import annotations

import copy
import hashlib
import re
import threading
import time
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .job_catalog import JOB_INDEX, JOB_TEMPLATES, NEVER_GRANTED

router = APIRouter(prefix="/api/value", tags=["value-batch"])

_lock = threading.Lock()

# ---------------------------------------------------------------- 知识库导入
_sample_snapshot: list[dict[str, Any]] | None = None
_kb_meta: dict[str, Any] = {"origin": "sample", "employer": None,
                            "source_label": "内置示例店铺（可整体替换）",
                            "imported_at": None}


def _main():
    from . import main  # 懒加载避免循环导入；接线只加一行 include
    return main


def _capture_sample() -> None:
    global _sample_snapshot
    if _sample_snapshot is None:
        _sample_snapshot = copy.deepcopy(_main().KB)


class KbDocument(BaseModel):
    id: str | None = None
    title: str = Field(min_length=1)
    body: str = Field(min_length=1)


class KbImportReq(BaseModel):
    employer: str = Field(min_length=1)
    source_label: str = Field(min_length=1)  # 来源标注，如「商家后台政策页导出 2026-12-26」
    documents: list[KbDocument] = Field(min_length=1)
    mode: Literal["replace", "append"] = "replace"


@router.get("/kb")
def kb_status() -> dict[str, Any]:
    """当前知识库与来源：示例还是雇主导入，一眼可辨。"""
    with _lock:
        _capture_sample()
        docs = _main().KB
        return {**_kb_meta, "count": len(docs),
                "documents": [{"id": d["id"], "title": d["title"],
                               "origin": d.get("origin", "sample"),
                               "source": d.get("source", _kb_meta["source_label"])}
                              for d in docs]}


@router.post("/kb/import")
def kb_import(req: KbImportReq) -> dict[str, Any]:
    """雇主导入政策文档替换示例知识库，逐条标注来源，kb_search 立即生效。"""
    seen: set[str] = set()
    docs: list[dict[str, Any]] = []
    for doc in req.documents:
        title, body = doc.title.strip(), doc.body.strip()
        if not title or not body:
            raise HTTPException(400, "知识库文档标题与正文不能为空")
        doc_id = (doc.id or "").strip() or (
            "kb-imp-" + hashlib.sha256(f"{title}\n{body}".encode()).hexdigest()[:12])
        if doc_id in seen:
            raise HTTPException(400, f"知识库文档 id 重复：{doc_id}")
        seen.add(doc_id)
        docs.append({"id": doc_id, "title": title, "body": body,
                     "origin": "employer_import", "employer": req.employer,
                     "source": req.source_label})
    with _lock:
        _capture_sample()
        main = _main()
        replaced_sample = _kb_meta["origin"] == "sample"
        if req.mode == "replace":
            main.KB[:] = docs
        else:
            existing = {d["id"] for d in main.KB}
            clash = seen & existing
            if clash:
                raise HTTPException(400, f"知识库文档 id 与现有冲突：{sorted(clash)}")
            main.KB.extend(docs)
        main._KB_FEATURES = None  # 检索特征缓存失效，下一次 kb_search 重建
        _kb_meta.update(origin="employer_import", employer=req.employer,
                        source_label=req.source_label, imported_at=time.time())
        _audit("kb_import", employer=req.employer, mode=req.mode,
               count=len(docs), source=req.source_label)
        return {"ok": True, "mode": req.mode, "imported": len(docs),
                "total": len(main.KB), "replaced_sample": replaced_sample,
                "employer": req.employer, "source_label": req.source_label,
                "document_ids": [d["id"] for d in docs]}


@router.post("/kb/reset")
def kb_reset() -> dict[str, Any]:
    """恢复内置示例知识库（演示/回滚用，来源标注同步恢复）。"""
    with _lock:
        _capture_sample()
        main = _main()
        main.KB[:] = copy.deepcopy(_sample_snapshot or [])
        main._KB_FEATURES = None
        _kb_meta.update(origin="sample", employer=None,
                        source_label="内置示例店铺（可整体替换）", imported_at=None)
        _audit("kb_reset", count=len(main.KB))
        return {"ok": True, "origin": "sample", "total": len(main.KB)}


# ---------------------------------------------------------------- 定价统一口径
# 示例定价（默认·待确认）：月费沿用岗位目录现价，含咨询量/封顶为老板语言；
# credits 换算只留内部（_internal_credits 不进任何响应）。
_TIER_BY_FEE = {299: (1000, 3000), 399: (1500, 4500), 499: (2000, 6000)}


def _pricing_row(template: dict[str, Any]) -> dict[str, Any]:
    fee = int(re.search(r"(\d+)", template["price"]).group(1))
    included, cap = _TIER_BY_FEE.get(fee, (fee * 3, fee * 9))
    return {"template_id": template["id"], "name": template["name"],
            "monthly_fee_yuan": fee,
            "included_consultations_per_month": included,
            "monthly_cap_consultations": cap,
            "billing_note": "每员工月费，含咨询量内不另收费，封顶防失控；超量暂停并通知雇主，不自动扣费",
            "pricing_status": "示例定价·待确认，可整体替换"}


@router.get("/pricing")
def pricing() -> dict[str, Any]:
    """唯一对外定价口径：每员工月费 + 含咨询量 + 封顶。"""
    return {"currency": "CNY", "unit": "每名数字员工每月",
            "items": [_pricing_row(t) for t in JOB_TEMPLATES]}


@router.get("/pricing/{template_id}")
def pricing_one(template_id: str) -> dict[str, Any]:
    template = JOB_INDEX.get(template_id)
    if template is None:
        raise HTTPException(404, f"岗位不存在：{template_id}")
    return _pricing_row(template)


# ---------------------------------------------------------------- 信任阶梯
DEFAULT_THRESHOLD = 20  # 连续干净批准毕业阈值（默认·待确认）
_trust: dict[str, dict[str, Any]] = {}
_audit_log: list[dict[str, Any]] = []


def _audit(event: str, **kw: Any) -> None:
    _audit_log.append({"seq": len(_audit_log) + 1, "ts": time.time(),
                       "event": event, **kw})


def _trust_state(employee_id: str) -> dict[str, Any]:
    return _trust.setdefault(employee_id, {
        "employee_id": employee_id, "clean_streak": 0, "approved": 0,
        "edited": 0, "rejected": 0, "threshold": DEFAULT_THRESHOLD,
        "graduated_at": None})


def _level(state: dict[str, Any]) -> str:
    if state["clean_streak"] >= state["threshold"]:
        return "graduated_low_risk"  # 低风险草稿免逐项审批
    return "supervised" if state["approved"] or state["edited"] or state["rejected"] else "shadow"


def _trust_view(state: dict[str, Any]) -> dict[str, Any]:
    return {**state, "level": _level(state),
            "exempt_scope": "仅低风险草稿免逐项审批" if _level(state) == "graduated_low_risk" else "暂无免审",
            "never_exempt_tools": sorted(NEVER_GRANTED),
            "money_never_exempt": True,
            "threshold_status": "默认·待确认"}


class TrustRecordReq(BaseModel):
    decision: Literal["approved", "edited", "rejected"]
    tool: str | None = None
    threshold: int | None = Field(default=None, ge=1)


class TrustCheckReq(BaseModel):
    tool: str = Field(min_length=1)
    risk: Literal["low", "high"] = "low"


@router.post("/trust/{employee_id}/record")
def trust_record(employee_id: str, req: TrustRecordReq) -> dict[str, Any]:
    """记录一次审批结果：干净批准累连续计数，改稿/驳回清零；达阈值毕业。"""
    with _lock:
        state = _trust_state(employee_id)
        if req.threshold is not None:
            state["threshold"] = req.threshold
        before = _level(state)
        if req.decision == "approved":
            state["approved"] += 1
            state["clean_streak"] += 1
        elif req.decision == "edited":
            state["edited"] += 1
            state["clean_streak"] = 0
        else:
            state["rejected"] += 1
            state["clean_streak"] = 0
        after = _level(state)
        if after == "graduated_low_risk" and before != after:
            state["graduated_at"] = time.time()
        if after != "graduated_low_risk":
            state["graduated_at"] = None
        _audit("trust_record", employee=employee_id, decision=req.decision,
               tool=req.tool, clean_streak=state["clean_streak"], level=after)
        return _trust_view(state)


@router.get("/trust/{employee_id}")
def trust_status(employee_id: str) -> dict[str, Any]:
    with _lock:
        return _trust_view(_trust_state(employee_id))


@router.post("/trust/{employee_id}/check")
def trust_check(employee_id: str, req: TrustCheckReq) -> dict[str, Any]:
    """免审判定：动钱/永不授权永不免，高风险不免，未毕业不免。"""
    with _lock:
        state = _trust_state(employee_id)
        if req.tool in NEVER_GRANTED:
            exempt, reason = False, "永不授权工具（动钱/外发类），永不免审"
        elif req.risk == "high":
            exempt, reason = False, "高风险动作不免审"
        elif _level(state) != "graduated_low_risk":
            exempt, reason = False, f"未毕业（连续干净批准 {state['clean_streak']}/{state['threshold']}）"
        else:
            exempt, reason = True, "已毕业且低风险草稿，免逐项审批"
        _audit("trust_check", employee=employee_id, tool=req.tool,
               risk=req.risk, exempt=exempt, reason=reason)
        return {"employee_id": employee_id, "tool": req.tool, "risk": req.risk,
                "exempt": exempt, "reason": reason, "level": _level(state)}


@router.get("/audit")
def value_audit() -> dict[str, Any]:
    """价值批次审计（进程内；接主审计随地基批次收口）。"""
    with _lock:
        return {"count": len(_audit_log), "items": list(_audit_log)}
