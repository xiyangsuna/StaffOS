"""价值批次（圆桌第二轮共识）：知识库导入 / 定价统一口径 / 信任阶梯。

对应共识：RT-02 示例数据无替换入口、RT-06 定价三套打架、
RT-01 审批负担无信任阶梯。接线最小化：独立 router，main.py 只加一行 include。

边界（如实标注）：
- 知识库导入原地替换 main.KB（kb_search 立即生效），来源逐条标注；
  信任/审计/导入状态经 persistence_ext 存主 STATE 落 SQLite，重启可读；
  免审检查审计只更新快照随下一次落盘刷盘（全量 save 较重）。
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

from app.platform import persistence_ext
from app.employees.job_catalog import JOB_INDEX, JOB_TEMPLATES, NEVER_GRANTED

router = APIRouter(prefix="/api/value", tags=["value-batch"])

_lock = threading.Lock()

# ---------------------------------------------------------------- 知识库导入
_sample_snapshot: list[dict[str, Any]] | None = None
_kb_meta: dict[str, Any] = {"origin": "sample", "employer": None,
                            "source_label": "内置示例店铺（可整体替换）",
                            "imported_at": None}


def _main():
    from app import main  # 懒加载避免循环导入；接线只加一行 include
    return main


def _capture_sample() -> None:
    global _sample_snapshot
    if _sample_snapshot is None:
        _sample_snapshot = copy.deepcopy(_main().KB)


# ---------------------------------------------------------------- 持久化收口
def _hydrate_value() -> None:
    """STATE 更换（重启）后首次入口回填信任/审计/知识库；同 STATE 不重复。"""
    global _trust, _audit_log, _kb_meta
    snap = persistence_ext.load_snapshot(
        "value_batch",
        ("trust_states", "value_audit_log", "kb_meta", "kb_documents"))
    if snap is None:
        return
    _capture_sample()
    _trust = snap["trust_states"] or {}
    _audit_log = snap["value_audit_log"] or []
    if snap["kb_meta"]:
        _kb_meta = snap["kb_meta"]
    main = _main()
    if _kb_meta.get("origin") == "employer_import" and snap["kb_documents"]:
        main.KB[:] = copy.deepcopy(snap["kb_documents"])
    else:
        _kb_meta = {"origin": "sample", "employer": None,
                    "source_label": "内置示例店铺（可整体替换）",
                    "imported_at": None}
        main.KB[:] = copy.deepcopy(_sample_snapshot or [])
    main._KB_FEATURES = None  # 恢复后检索特征重建，不沿用旧缓存


def _persist_value(*, save: bool) -> None:
    persistence_ext.write_snapshot("value_batch", {
        "trust_states": _trust,
        "value_audit_log": _audit_log,
        "kb_meta": _kb_meta,
        "kb_documents": (copy.deepcopy(_main().KB)
                         if _kb_meta.get("origin") == "employer_import"
                         else []),
    }, save=save)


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
        _hydrate_value()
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
        _hydrate_value()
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
        _persist_value(save=True)
        return {"ok": True, "mode": req.mode, "imported": len(docs),
                "total": len(main.KB), "replaced_sample": replaced_sample,
                "employer": req.employer, "source_label": req.source_label,
                "document_ids": [d["id"] for d in docs]}


@router.post("/kb/reset")
def kb_reset() -> dict[str, Any]:
    """恢复内置示例知识库（演示/回滚用，来源标注同步恢复）。"""
    with _lock:
        _hydrate_value()
        _capture_sample()
        main = _main()
        main.KB[:] = copy.deepcopy(_sample_snapshot or [])
        main._KB_FEATURES = None
        _kb_meta.update(origin="sample", employer=None,
                        source_label="内置示例店铺（可整体替换）", imported_at=None)
        _audit("kb_reset", count=len(main.KB))
        _persist_value(save=True)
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
        _hydrate_value()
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
        _persist_value(save=True)
        return _trust_view(state)


@router.get("/trust/{employee_id}")
def trust_status(employee_id: str) -> dict[str, Any]:
    with _lock:
        _hydrate_value()
        created = employee_id not in _trust
        view = _trust_view(_trust_state(employee_id))
        if created:  # 新建影子状态进快照，随下一次落盘刷盘
            _persist_value(save=False)
        return view


@router.post("/trust/{employee_id}/check")
def trust_check(employee_id: str, req: TrustCheckReq) -> dict[str, Any]:
    """免审判定：动钱/永不授权永不免，高风险不免，未毕业不免。"""
    with _lock:
        _hydrate_value()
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
        _persist_value(save=False)  # 高频检查审计只进快照，随下次落盘刷盘
        return {"employee_id": employee_id, "tool": req.tool, "risk": req.risk,
                "exempt": exempt, "reason": reason, "level": _level(state)}


@router.get("/audit")
def value_audit() -> dict[str, Any]:
    """价值批次审计（持久化到主 STATE，重启可读）。"""
    with _lock:
        _hydrate_value()
        return {"count": len(_audit_log), "items": list(_audit_log)}
