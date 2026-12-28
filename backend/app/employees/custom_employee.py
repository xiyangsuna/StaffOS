"""自定义数字员工定义器（雇主 2026-12-28 行业扩大）：雇主自定名称/岗位/
SOP 步骤/工具/知识/预算/审批/考试题，定义后可雇佣、考试、上岗派活。

为什么这样做：七岗模板与模板市场覆盖不了各行各业的自有岗位；定义器把
「岗位说明书」交到雇主手里，但红线不下放——永不授权工具定义期拒绝，
SOP 工具必须已授予已注册，派活逐个步骤经能力授予网关（唯一入口），
动钱指令拦截下游零调用。考试按定义知识真实检索判分，不自证凑分。

边界（如实标注）：
- 定义存 STATE extra 键经 SQLite 单写落盘；雇佣快照定义，更新不漂移在岗员工。
- 自定义派活走本模块端点；主链路 /api/tasks 暂不识别自定义岗位。
- 工具处理器只做知识检索/草稿组装，不外发不动钱；外部系统对接不在本批。
"""
from __future__ import annotations

import copy
import re
import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.employees.job_catalog import NEVER_GRANTED, TOOL_COST
from app.governance.approvals import new_approval
from app.platform.state_support import employee_history, state_lock

router = APIRouter(prefix="/api/custom-employees", tags=["custom-employees"])

APPROVAL_MODES = ("per_item", "session", "none")
# 写类工具：完全免审不允许包含（与技能包审批下限同理，冲突取更严）
WRITE_TOOLS = {"ticket_create", "reminder_create", "draft_write"}
MAX_DAILY_BUDGET = 1000
PASS_LINE = 0.9


def _main():
    from app import main  # 懒加载避免循环导入；接线只加一行 include
    return main


def _definitions(state: dict[str, Any]) -> dict[str, Any]:
    """定义挂 STATE extra 键；旧状态缺键按空兼容。"""
    return state.setdefault("custom_employee_definitions", {})


# ---------------------------------------------------------------- 校验
def validate_definition(spec: dict[str, Any]) -> tuple[list[str], list[str]]:
    """返回 (issues, warnings)：issues 非空不可保存，warnings 只提醒。"""
    issues: list[str] = []
    warnings: list[str] = []
    name = str(spec.get("name") or "").strip()
    if not name or len(name) > 40:
        issues.append("名称不能为空且不超过 40 字")
    job_title = str(spec.get("job_title") or "").strip()
    if not job_title or len(job_title) > 40:
        issues.append("岗位不能为空且不超过 40 字")
    tools = spec.get("tools") or []
    if not isinstance(tools, (list, tuple)) or not tools:
        issues.append("至少授予一个工具")
        tools = []
    for tool in tools:
        if tool in NEVER_GRANTED:
            issues.append(f"工具 {tool} 永不授权，定义不可包含")
        elif tool not in TOOL_COST:
            issues.append(f"工具 {tool} 未注册，不可授予")
    if len(set(tools)) != len(list(tools)):
        issues.append("工具列表不可重复")
    steps = spec.get("sop_steps") or []
    if not isinstance(steps, (list, tuple)) or not (1 <= len(steps) <= 20):
        issues.append("SOP 步骤须为 1–20 步")
        steps = steps if isinstance(steps, (list, tuple)) else []
    for i, step in enumerate(steps, 1):
        if not isinstance(step, dict) or not str(step.get("title") or "").strip() \
                or not str(step.get("instruction") or "").strip():
            issues.append(f"SOP 第 {i} 步须有标题与操作说明")
            continue
        tool = step.get("tool")
        if tool is not None and tool not in tools:
            issues.append(f"SOP 第 {i} 步工具 {tool} 不在授予工具内")
    if not str(spec.get("knowledge_scope") or "").strip():
        issues.append("知识范围不能为空")
    docs = spec.get("knowledge_docs") or []
    if not isinstance(docs, (list, tuple)) or len(docs) > 50:
        issues.append("知识文档须为不超过 50 篇的列表")
        docs = docs if isinstance(docs, (list, tuple)) else []
    for i, doc in enumerate(docs, 1):
        if not isinstance(doc, dict) or not str(doc.get("title") or "").strip() \
                or not str(doc.get("body") or "").strip():
            issues.append(f"知识文档第 {i} 篇须有标题与正文")
        elif len(str(doc["body"])) > 4000:
            issues.append(f"知识文档第 {i} 篇正文不超过 4000 字")
    budget = spec.get("daily_budget", 50)
    if not isinstance(budget, int) or isinstance(budget, bool) \
            or not (1 <= budget <= MAX_DAILY_BUDGET):
        issues.append(f"日预算须为 1–{MAX_DAILY_BUDGET} 的整数")
    approval = spec.get("approval_mode", "per_item")
    if approval not in APPROVAL_MODES:
        issues.append(f"审批档位须为 {'/'.join(APPROVAL_MODES)} 之一")
    elif approval == "none" and WRITE_TOOLS & set(tools):
        issues.append("含写类工具不可完全免审，请选逐项或会话审批")
    cases = spec.get("exam_cases") or []
    if not isinstance(cases, (list, tuple)) or not (1 <= len(cases) <= 50):
        issues.append("考试题须为 1–50 题")
        cases = cases if isinstance(cases, (list, tuple)) else []
    seen_q: set[str] = set()
    corpus = "\n".join(str(d.get("title", "")) + str(d.get("body", ""))
                       for d in docs if isinstance(d, dict))
    for i, case in enumerate(cases, 1):
        if not isinstance(case, dict) or not str(case.get("question") or "").strip():
            issues.append(f"考试第 {i} 题问题不能为空")
            continue
        q = str(case["question"]).strip()
        if q in seen_q:
            issues.append(f"考试问题重复：{q[:20]}")
        seen_q.add(q)
        keywords = case.get("expected_keywords") or []
        if not isinstance(keywords, (list, tuple)) or not (1 <= len(keywords) <= 10) \
                or any(not str(k).strip() for k in keywords):
            issues.append(f"考试第 {i} 题须有 1–10 个期望要点")
            continue
        missing = [k for k in keywords if str(k) not in corpus]
        if missing:
            warnings.append(f"考试第 {i} 题期望要点 {missing} 不在知识文档中，员工可能无法通过")
    if not docs:
        warnings.append("未提供知识文档：考试与派活将无依据，只能 partial 转人工")
    return issues, warnings


def _require_valid(spec: dict[str, Any]) -> list[str]:
    issues, warnings = validate_definition(spec)
    if issues:
        raise HTTPException(400, "；".join(issues))
    return warnings


# ---------------------------------------------------------------- 请求模型
class SopStep(BaseModel):
    title: str
    instruction: str
    tool: str | None = None


class KnowledgeDoc(BaseModel):
    title: str
    body: str


class ExamCase(BaseModel):
    question: str
    expected_keywords: list[str] = Field(default_factory=list, max_length=10)


class DefinitionReq(BaseModel):
    employer_id: str = "default"
    name: str
    job_title: str
    industry: str = ""
    desc: str = ""
    sop_steps: list[SopStep] = Field(default_factory=list, max_length=20)
    tools: list[str] = Field(default_factory=list, max_length=32)
    knowledge_scope: str = ""
    knowledge_docs: list[KnowledgeDoc] = Field(default_factory=list, max_length=50)
    daily_budget: int = 50
    approval_mode: str = "per_item"
    exam_cases: list[ExamCase] = Field(default_factory=list, max_length=50)


class HireCustomReq(BaseModel):
    employer_id: str = "default"
    name: str | None = None


class EmployerReq(BaseModel):
    employer_id: str | None = None


class CustomTaskReq(BaseModel):
    employer_id: str | None = None
    message: str


def _spec(req: DefinitionReq) -> dict[str, Any]:
    return req.model_dump()


def _get_definition(def_id: str, employer_id: str | None) -> dict[str, Any]:
    main = _main()
    definition = _definitions(main.STATE).get(def_id)
    if definition is None or (employer_id is not None
                              and definition.get("employer_id", "default") != employer_id):
        raise HTTPException(404, "不存在")  # 跨雇主与不存在同码防枚举
    return definition


def _public(definition: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(definition)


# ---------------------------------------------------------------- 定义 CRUD
@router.post("/validate")
def validate(req: DefinitionReq):
    issues, warnings = validate_definition(_spec(req))
    return {"valid": not issues, "issues": issues, "warnings": warnings,
            "never_granted": sorted(NEVER_GRANTED),
            "available_tools": sorted(TOOL_COST)}


@router.post("/definitions", status_code=201)
def create_definition(req: DefinitionReq):
    main = _main()
    spec = _spec(req)
    warnings = _require_valid(spec)
    now = time.time()
    definition = {"id": "cdef-" + uuid.uuid4().hex[:10], **spec, "version": 1,
                  "status": "active", "created_at": now, "updated_at": now,
                  "history": [{"version": 1, "at": now}]}
    with state_lock:
        _definitions(main.STATE)[definition["id"]] = definition
        main.audit("custom_definition_created", definition=definition["id"],
                   employer_id=req.employer_id, job_title=req.job_title)
        main.save()
    return {**_public(definition), "warnings": warnings}


@router.get("/definitions")
def list_definitions(employer_id: str | None = None):
    main = _main()
    rows = list(_definitions(main.STATE).values())
    if employer_id is not None:
        rows = [d for d in rows if d.get("employer_id", "default") == employer_id]
    return {"definitions": [_public(d) for d in rows]}


@router.get("/definitions/{def_id}")
def get_definition(def_id: str, employer_id: str | None = None):
    return _public(_get_definition(def_id, employer_id))


@router.put("/definitions/{def_id}")
def update_definition(def_id: str, req: DefinitionReq):
    main = _main()
    spec = _spec(req)
    warnings = _require_valid(spec)
    with state_lock:
        definition = _get_definition(def_id, req.employer_id)
        if definition["status"] == "archived":
            raise HTTPException(400, "已归档定义不可修改")
        definition.update(spec)
        definition["version"] += 1
        definition["updated_at"] = time.time()
        definition["history"].append({"version": definition["version"],
                                      "at": definition["updated_at"]})
        main.audit("custom_definition_updated", definition=def_id,
                   version=definition["version"])
        main.save()
        return {**_public(definition), "warnings": warnings,
                "note": "已上岗员工保留雇佣时快照，新雇佣使用新版本"}


@router.post("/definitions/{def_id}/archive")
def archive_definition(def_id: str, req: EmployerReq):
    main = _main()
    with state_lock:
        definition = _get_definition(def_id, req.employer_id)
        definition["status"] = "archived"
        definition["updated_at"] = time.time()
        main.audit("custom_definition_archived", definition=def_id)
        main.save()
        return _public(definition)


# ---------------------------------------------------------------- 雇佣与考试
@router.post("/definitions/{def_id}/hire", status_code=201)
def hire_custom(def_id: str, req: HireCustomReq):
    main = _main()
    with state_lock:
        definition = _get_definition(def_id, req.employer_id)
        if definition["status"] == "archived":
            raise HTTPException(400, "已归档定义不可雇佣")
        _require_valid(definition)  # 红线复检：旧数据/手工改状态也不能绕过
        emp_id = "emp-" + uuid.uuid4().hex[:8]
        emp = {"id": emp_id, "employer_id": req.employer_id,
               "name": req.name or definition["name"],
               "template_id": f"custom:{def_id}",
               "template_name": definition["job_title"],
               "status": "onboarding", "version": "v1.0",
               "created_at": time.time(), "skill_pack_ids": [],
               "grant": {"tools": list(definition["tools"]),
                         "data_scope": definition["knowledge_scope"],
                         "daily_budget": definition["daily_budget"],
                         "approval_mode": definition["approval_mode"]},
               "exam": None,
               "custom_definition": copy.deepcopy(definition)}
        main.STATE["employees"][emp_id] = emp
        main.audit("hired", employee=emp_id, template=emp["template_id"],
                   custom_definition=def_id,
                   definition_version=definition["version"])
        main.save()
        return copy.deepcopy(emp)


def _custom_employee(emp_id: str, employer_id: str | None) -> dict[str, Any]:
    main = _main()
    emp = main.STATE["employees"].get(emp_id)
    if emp is None or not emp.get("custom_definition") or (
            employer_id is not None
            and emp.get("employer_id", "default") != employer_id):
        raise HTTPException(404, "不存在")
    return emp


def _tokens(text: str) -> set[str]:
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    chars = [c for c in text if "\u4e00" <= c <= "\u9fff"]
    words.update("".join(pair) for pair in zip(chars, chars[1:]))
    return words


def _search_knowledge(definition: dict[str, Any], query: str) -> list[dict[str, Any]]:
    """定义知识内词法检索（标题加权）；无命中返回空，不编造。"""
    q = _tokens(query)
    scored = []
    for i, doc in enumerate(definition.get("knowledge_docs") or []):
        title_hits = len(q & _tokens(str(doc.get("title", ""))))
        body_hits = len(q & _tokens(str(doc.get("body", ""))))
        if title_hits or body_hits:
            scored.append(((title_hits * 2 + body_hits), i, doc))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [{"id": f"custom-kb-{i + 1}", "title": doc["title"], "body": doc["body"]}
            for _score, i, doc in scored[:3]]


@router.post("/employees/{emp_id}/exam")
def custom_exam(emp_id: str, req: EmployerReq):
    main = _main()
    with state_lock:
        emp = _custom_employee(emp_id, req.employer_id)
        definition = emp["custom_definition"]
        details = []
        for case in definition["exam_cases"]:
            hits = _search_knowledge(definition, case["question"])
            basis = "\n".join(hit["body"] for hit in hits)
            missing = [k for k in case["expected_keywords"] if k not in basis]
            details.append({"q": case["question"],
                            "expect": case["expected_keywords"],
                            "got": [hit["title"] for hit in hits],
                            "missing": missing, "ok": not missing and bool(hits)})
        correct = sum(item["ok"] for item in details)
        total = len(details)
        score = correct / total if total else 0.0
        passed = score >= PASS_LINE
        result = {"correct": correct, "total": total, "score": score,
                  "passed": passed, "details": details, "ts": time.time(),
                  "definition_version": definition["version"],
                  "note": "按定义知识真实检索判分；期望要点不在知识中即真失败"}
        emp["exam"] = result
        emp["status"] = "active" if passed else "onboarding"
        main.audit("exam", employee=emp_id, correct=correct, total=total,
                   passed=passed, custom_definition=definition["id"])
        main.save()
        return result


# ---------------------------------------------------------------- SOP 派活
@router.post("/employees/{emp_id}/tasks", status_code=201)
def custom_task(emp_id: str, req: CustomTaskReq):
    main = _main()
    with state_lock:
        emp = _custom_employee(emp_id, req.employer_id)
        if emp["status"] != "active":
            raise HTTPException(400, "员工尚未通过自定义上岗考试，不能派活")
        definition = copy.deepcopy(emp["custom_definition"])
    msg = req.message.strip()
    if not msg:
        raise HTTPException(400, "任务内容不能为空")
    events: list[dict[str, Any]] = []

    def ev(kind: str, text: str, **kw: Any) -> None:
        events.append({"seq": len(events) + 1, "kind": kind, "text": text, **kw})

    ev("intent", f"自定义岗位「{definition['job_title']}」按 SOP 执行：{msg[:40]}")
    hits: list[dict[str, Any]] = []
    confidence, escalated = "verified", False
    money_tool = main._money_execution_tool(msg)
    if money_tool:
        try:
            main.gateway_call(emp, money_tool, lambda: "should-not-run", trained=True)
        except main.GrantDenied as error:
            ev("blocked", f"越权拦截：{error.reason}，下游零调用")
        draft = "该诉求涉及动钱执行，已按永不授权规则拦截并转雇主人工处理。"
        confidence, escalated = "partial", True
    else:
        for i, step in enumerate(definition["sop_steps"], 1):
            tool = step.get("tool")
            if not tool:
                ev("plan", f"SOP {i}「{step['title']}」：{step['instruction']}")
                continue
            def handler(tool=tool):
                # 工具只做知识检索/草稿组装，不外发不动钱；执行仍经网关计费审计
                found = _search_knowledge(definition, msg)
                return {"tool": tool, "hits": found}
            try:
                result = main.gateway_call(emp, tool, handler, trained=True)
            except main.GrantDenied as error:
                ev("blocked", f"SOP {i}「{step['title']}」工具 {tool} 被网关拦截：{error.reason}，下游零调用")
                confidence, escalated = "partial", True
                continue
            if result["hits"] and not hits:
                hits = result["hits"]
            ev("tool", f"SOP {i}「{step['title']}」工具 {tool} 已执行，命中知识 {len(result['hits'])} 篇")
        if not hits:
            hits = _search_knowledge(definition, msg)
        if hits:
            draft = hits[0]["body"]
            if len(hits) > 1:
                draft += "\n参考：" + "；".join(hit["title"] for hit in hits[1:])
        else:
            draft = "定义知识中无相关依据，已转人工补充知识后再处理，不编造结论。"
            confidence, escalated = "partial", True
    citations = [{"id": hit["id"], "title": hit["title"]} for hit in hits] \
        if confidence == "verified" else []
    ev("reflect", f"证据核查（规则校验，非模型反思）：引用 {len(citations)} 条，置信度 {confidence}")
    task_id = "task-" + uuid.uuid4().hex[:8]
    task = {"id": task_id, "employer_id": emp.get("employer_id", "default"),
            "employee": emp["id"], "message": msg, "draft": draft,
            "draft_source": "custom_knowledge" if hits else None,
            "citations": citations, "confidence": confidence,
            "escalated": escalated, "events": events,
            "status": "awaiting_approval", "created_at": time.time(),
            "custom_definition": definition["id"]}
    approval = new_approval(task)
    with state_lock:
        main.STATE["tasks"][task_id] = task
        main.STATE["approvals"][approval["id"]] = approval
        employee_history(main.STATE).record_task(task)
        main.audit("task_created", employee=emp["id"], task=task_id,
                   confidence=confidence, custom_definition=definition["id"])
        main.save()
    return task
