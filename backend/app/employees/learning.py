"""考核学习技能深度优化（雇主 2026-12-28）：学习路径 / 题库分级 /
Badcase 转训练题 / 学习后复考升级 / 技能包版本回滚。

为什么这样做：原 train/upgrade 只有 Badcase 列表与重跑考试，员工不会
「根据评分调整自己」。本模块把闭环补全——评分产生 Badcase、Badcase
自动变训练题、学完才许复考、复考通过才升版本、升错可回滚。

边界（如实标注）：
- 题库复用现有七岗金标（示例，可整体替换），只分级不改题；分级规则
  默认·待确认（金标顺序难度递增：前 50% 基础、次 30% 进阶、余精通）。
- 复考走 main.exam 金标链路（网关/预算/90% 通过线不变），不另造考试引擎。
- 学习状态存 emp["learning"] 随员工落 SQLite，旧员工懒初始化兼容。
- 雇主真实题库/知识库对接不在本批（待脱敏授权），不冒充已接。
"""
from __future__ import annotations

import hashlib
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.employees import employee_exam
from app.employees import skill_packs
from app.employees.job_catalog import JOB_INDEX, JOB_TEMPLATES
from app.platform.state_support import state_lock

router = APIRouter(prefix="/api/learning", tags=["learning"])

LEVELS = ("basic", "advanced", "expert")
LEVEL_LABEL = {"basic": "基础", "advanced": "进阶", "expert": "精通"}
# Badcase 难度：依据不足/被改稿是进阶，被拒与复考错题是精通（默认·待确认）
_BAD_LEVEL = {"partial": "advanced", "edited": "advanced",
              "rejected": "expert", "exam_failed": "expert"}
_BAD_GUIDANCE = {
    "rejected": "草稿被雇主拒绝：重写并挂引用依据，提交审批前自查口径",
    "edited": "人工修改稿即金标候选：按修改后口径回答同类问题",
    "partial": "依据不足转人工：先补知识库/引用，再带依据回答，不编造",
    "exam_failed": "复考错题：对照金标期望引用复习后重答",
}


def _main():
    from app import main  # 懒加载避免循环导入；接线只加一行 include
    return main


# ---------------------------------------------------------------- 题库分级
def _gold_cases(template_id: str) -> list[tuple[str, str]]:
    """复用现有金标原文（只读），销售题期望为「公司/预算」。"""
    if template_id == "customer_service":
        return list(employee_exam.EXAM)
    if template_id == "sales_assistant":
        return [(note, f"{company}/{budget}")
                for note, company, budget in employee_exam.EXAM_SALES]
    adapter = employee_exam.role_adapter(template_id)
    return list(adapter[2]) if adapter else []


def _level_of(index: int, total: int) -> str:
    if total <= 1:
        return "basic"
    ratio = index / total
    return "basic" if ratio < 0.5 else "advanced" if ratio < 0.8 else "expert"


def question_bank(template_id: str | None = None,
                  level: str | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for tpl in JOB_TEMPLATES:
        tid = tpl["id"]
        if template_id and tid != template_id:
            continue
        cases = _gold_cases(tid)
        for i, (question, expect) in enumerate(cases):
            lv = _level_of(i, len(cases))
            if level and lv != level:
                continue
            items.append({
                "id": f"{tid}-{i + 1}", "template_id": tid,
                "template_name": tpl["name"], "level": lv,
                "level_label": LEVEL_LABEL[lv], "question": question,
                "expect": expect, "source": "gold_exam",
                "origin": "内置示例金标（可整体替换）",
            })
    return items


@router.get("/bank")
def bank(template_id: str | None = None, level: str | None = None):
    if template_id and template_id not in JOB_INDEX:
        raise HTTPException(404, "岗位不存在")
    if level and level not in LEVELS:
        raise HTTPException(400, f"级别须为 {'/'.join(LEVELS)}")
    items = question_bank(template_id, level)
    counts = {lv: len(question_bank(template_id, lv)) for lv in LEVELS}
    return {"items": items, "total": len(items), "counts_by_level": counts,
            "level_rule": "金标顺序难度递增：前50%基础、次30%进阶、余精通（默认·待确认）",
            "note": "示例金标可整体替换为雇主题库；题目本身不改动"}


# ---------------------------------------------------------------- 学习路径
def learning_path(template_id: str, pack_ids: list[str]) -> list[dict[str, Any]]:
    tpl = JOB_INDEX[template_id]
    pack_modules = []
    catalog = {p["id"]: p for p in skill_packs.catalog(JOB_INDEX)}
    for pid in pack_ids:
        pack = catalog.get(pid)
        if pack:
            pack_modules.append({
                "id": f"pack-{pid}", "name": f"技能包：{pack['name']}",
                "detail": f"工具 {', '.join(pack['tools'])}；数据范围 {pack['data_scope']}"})
    return [
        {"stage": "L1", "name": "上岗基础", "level": "basic",
         "modules": [
             {"id": "gold-basic", "name": f"{tpl['name']}基础金标",
              "detail": "基础级题库全过，回答必须挂引用"},
             {"id": "grant-boundary", "name": "能力授予边界",
              "detail": "只用授予工具，永不授权（动钱/外发等）一律拦截转人工"}],
         "gate": "上岗考试金标 ≥90% 才上岗"},
        {"stage": "L2", "name": "进阶实战", "level": "advanced",
         "modules": [
             {"id": "gold-advanced", "name": f"{tpl['name']}进阶金标",
              "detail": "进阶级题库 + 同义问法泛化"},
             {"id": "badcase-training", "name": "Badcase 训练",
              "detail": "被拒/改稿/依据不足自动生成训练题，学完才许复考"},
             *pack_modules],
         "gate": "Badcase 训练题全部学完"},
        {"stage": "L3", "name": "精通升级", "level": "expert",
         "modules": [
             {"id": "gold-expert", "name": f"{tpl['name']}精通金标",
              "detail": "精通级题库 + 复考错题清零"},
             {"id": "version-upgrade", "name": "技能包版本升级",
              "detail": "复考通过升员工与技能包版本，升错可回滚"}],
         "gate": "学习后复考金标 ≥90% 才升级"},
    ]


@router.get("/paths/{template_id}")
def path_of(template_id: str):
    if template_id not in JOB_INDEX:
        raise HTTPException(404, "岗位不存在")
    return {"template_id": template_id,
            "template_name": JOB_INDEX[template_id]["name"],
            "stages": learning_path(template_id, [])}


# ---------------------------------------------------------------- 员工学习状态
def _emp_or_404(emp_id: str, employer_id: str | None) -> dict[str, Any]:
    emp = _main().STATE["employees"].get(emp_id)
    if emp is None or (employer_id is not None
                       and emp.get("employer_id", "default") != employer_id):
        raise HTTPException(404, "员工不存在")  # 跨雇主与不存在同码防枚举
    return emp


def _state(emp: dict[str, Any]) -> dict[str, Any]:
    """懒初始化：旧员工无 learning 键按空兼容，技能包版本取目录现版。"""
    st = emp.get("learning")
    if not isinstance(st, dict):
        catalog = {p["id"]: p["version"]
                   for p in skill_packs.catalog(JOB_INDEX)}
        st = {"training": [], "learned_modules": [], "history": [],
              "skill_versions": {pid: catalog.get(pid, "v1")
                                 for pid in emp.get("skill_pack_ids", [])},
              "version_stack": []}
        emp["learning"] = st
    if not st["version_stack"]:
        st["version_stack"].append({
            "version": emp["version"],
            "skill_versions": dict(st["skill_versions"]),
            "ts": emp.get("created_at", time.time()), "reason": "initial"})
    return st


def _pending(st: dict[str, Any]) -> list[dict[str, Any]]:
    return [t for t in st["training"] if t["status"] == "pending"]


def _progress(emp: dict[str, Any], st: dict[str, Any]) -> list[dict[str, Any]]:
    exam = emp.get("exam") or {}
    minor = int(emp["version"].lstrip("v").split(".")[1]) \
        if "." in emp["version"] else 0
    done = {"L1": bool(exam.get("passed")),
            "L2": bool(st["training"]) and not _pending(st),
            "L3": minor >= 1}
    stages = learning_path(emp["template_id"], emp.get("skill_pack_ids", []))
    for stage in stages:
        stage["status"] = "done" if done[stage["stage"]] else \
            "in_progress" if stage["stage"] == "L1" or done["L1"] else "locked"
        stage["learned_modules"] = [m["id"] for m in stage["modules"]
                                    if m["id"] in st["learned_modules"]]
    return stages


@router.get("/employees/{emp_id}/path")
def employee_path(emp_id: str, employer_id: str | None = None):
    with state_lock:
        emp = _emp_or_404(emp_id, employer_id)
        st = _state(emp)
        return {"employee": emp_id, "template_id": emp["template_id"],
                "version": emp["version"],
                "skill_versions": dict(st["skill_versions"]),
                "stages": _progress(emp, st),
                "training_total": len(st["training"]),
                "training_pending": len(_pending(st)),
                "note": "进度由真实考试/Badcase训练/版本记录推导"}


# ---------------------------------------------------------------- Badcase 训练题
def _add_training(st: dict[str, Any], *, tid: str, kind: str, question: str,
                  expect: str, source_task: str | None) -> bool:
    if any(t["id"] == tid for t in st["training"]):
        return False  # 按任务/错题去重，重复生成不重复出题
    st["training"].append({
        "id": tid, "kind": kind, "level": _BAD_LEVEL[kind],
        "level_label": LEVEL_LABEL[_BAD_LEVEL[kind]],
        "question": question, "expect": expect,
        "guidance": _BAD_GUIDANCE[kind], "source_task": source_task,
        "status": "pending", "created_at": time.time(), "learned_at": None})
    return True


def _generate_from_tasks(emp: dict[str, Any], st: dict[str, Any]) -> int:
    created = 0
    for task in _main().STATE["tasks"].values():
        if task["employee"] != emp["id"]:
            continue
        if task["status"] == "rejected":
            kind, expect = "rejected", "重写草稿并挂引用依据后重新提交审批"
        elif task.get("human_edited"):
            kind, expect = "edited", task["draft"]  # 人工修改稿即金标候选
        elif task.get("confidence") == "partial":
            cites = "、".join(c["title"] for c in task.get("citations", []))
            kind = "partial"
            expect = f"带引用依据回答（{cites}）" if cites else "补知识库后带引用回答"
        else:
            continue
        created += _add_training(
            st, tid=f"bad-{task['id']}", kind=kind,
            question=task["message"], expect=expect, source_task=task["id"])
    return created


@router.post("/employees/{emp_id}/badcase-training")
def badcase_training(emp_id: str, employer_id: str | None = None):
    with state_lock:
        emp = _emp_or_404(emp_id, employer_id)
        st = _state(emp)
        created = _generate_from_tasks(emp, st)
        if created:
            _main().audit("learning_training_generated", employee=emp_id,
                          created=created)
            _main().save()
        return {"employee": emp_id, "created": created,
                "training": st["training"],
                "pending": len(_pending(st))}


class LearnReq(BaseModel):
    training_ids: list[str] = Field(default_factory=list)
    module_ids: list[str] = Field(default_factory=list)
    employer_id: str | None = None


@router.post("/employees/{emp_id}/learn")
def learn(emp_id: str, req: LearnReq):
    with state_lock:
        emp = _emp_or_404(emp_id, req.employer_id)
        st = _state(emp)
        known = {t["id"] for t in st["training"]}
        unknown = [i for i in req.training_ids if i not in known]
        if unknown:
            raise HTTPException(400, f"训练题不存在：{', '.join(unknown)}")
        module_ids = {m["id"] for s in learning_path(
            emp["template_id"], emp.get("skill_pack_ids", []))
            for m in s["modules"]}
        bad_modules = [i for i in req.module_ids if i not in module_ids]
        if bad_modules:
            raise HTTPException(400, f"学习模块不存在：{', '.join(bad_modules)}")
        learned = 0
        for item in st["training"]:
            if item["id"] in req.training_ids and item["status"] == "pending":
                item["status"] = "learned"
                item["learned_at"] = time.time()
                learned += 1
        for mid in req.module_ids:
            if mid not in st["learned_modules"]:
                st["learned_modules"].append(mid)
        st["history"].append({"event": "learned", "ts": time.time(),
                              "training": learned,
                              "modules": list(req.module_ids)})
        _main().audit("learning_learned", employee=emp_id, training=learned)
        _main().save()
        return {"employee": emp_id, "learned_training": learned,
                "pending": len(_pending(st)),
                "learned_modules": list(st["learned_modules"])}


# ---------------------------------------------------------------- 复考升级与回滚
def _bump(version: str) -> str:
    major, minor = version.lstrip("v").split(".")
    return f"v{major}.{int(minor) + 1}"


def _bump_pack(version: str) -> str:
    return f"v{int(version.lstrip('v')) + 1}"


class ReexamReq(BaseModel):
    employer_id: str | None = None


@router.post("/employees/{emp_id}/reexam")
def reexam(emp_id: str, req: ReexamReq | None = None):
    employer_id = req.employer_id if req else None
    with state_lock:
        emp = _emp_or_404(emp_id, employer_id)
        st = _state(emp)
        # 先从真实任务补生成训练题，未学完不许复考（不跑考试不扣预算）
        _generate_from_tasks(emp, st)
        pending = _pending(st)
        if pending:
            _main().save()
            raise HTTPException(
                400, f"还有 {len(pending)} 道 Badcase 训练题未学，学完再复考")
        old_version = emp["version"]
        old_packs = dict(st["skill_versions"])
    result = _main().exam(emp_id, emp.get("employer_id", "default"))  # 金标链路含网关/预算，自带锁与落盘
    with state_lock:
        emp = _emp_or_404(emp_id, employer_id)
        st = _state(emp)
        if not result["passed"]:
            created = 0
            for detail in result.get("details", []):
                if detail.get("ok"):
                    continue
                digest = hashlib.sha256(
                    detail["q"].encode("utf-8")).hexdigest()[:8]
                created += _add_training(
                    st, tid=f"exam-{digest}", kind="exam_failed",
                    question=detail["q"], expect=str(detail["expect"]),
                    source_task=None)
            st["history"].append({"event": "reexam_failed", "ts": time.time(),
                                  "score": result["score"],
                                  "training_created": created})
            _main().audit("learning_reexam_failed", employee=emp_id,
                          score=result["score"], training_created=created)
            _main().save()
            return {"employee": emp_id, "passed": False,
                    "version": emp["version"], "exam": result,
                    "training_created": created,
                    "suggestion": "错题已生成训练题，学完再复考"}
        emp["version"] = _bump(old_version)
        st["skill_versions"] = {pid: _bump_pack(v)
                                for pid, v in old_packs.items()}
        st["version_stack"].append({
            "version": emp["version"],
            "skill_versions": dict(st["skill_versions"]),
            "ts": time.time(), "reason": "reexam_passed"})
        st["history"].append({"event": "upgraded", "ts": time.time(),
                              "from": old_version, "to": emp["version"],
                              "score": result["score"]})
        _main().audit("learning_upgraded", employee=emp_id,
                      **{"from": old_version, "to": emp["version"]})
        _main().save()
        return {"employee": emp_id, "passed": True, "from": old_version,
                "to": emp["version"], "skill_versions": st["skill_versions"],
                "exam": result}


@router.get("/employees/{emp_id}/versions")
def versions(emp_id: str, employer_id: str | None = None):
    with state_lock:
        emp = _emp_or_404(emp_id, employer_id)
        st = _state(emp)
        return {"employee": emp_id, "version": emp["version"],
                "skill_versions": dict(st["skill_versions"]),
                "version_stack": st["version_stack"],
                "history": st["history"]}


class RollbackReq(BaseModel):
    to_version: str | None = None
    employer_id: str | None = None


@router.post("/employees/{emp_id}/rollback")
def rollback(emp_id: str, req: RollbackReq | None = None):
    req = req or RollbackReq()
    with state_lock:
        emp = _emp_or_404(emp_id, req.employer_id)
        st = _state(emp)
        stack = st["version_stack"]
        if req.to_version:
            target = next((s for s in reversed(stack)
                           if s["version"] == req.to_version), None)
            if target is None or target["version"] == emp["version"]:
                raise HTTPException(400, "目标版本不在版本栈或即当前版本")
        elif len(stack) >= 2:
            target = stack[-2]
        else:
            raise HTTPException(400, "无可回滚的上一版本")
        old_version = emp["version"]
        emp["version"] = target["version"]
        st["skill_versions"] = dict(target["skill_versions"])
        # 版本栈截到目标版，历史只追加（回滚本身留痕，不删记录）
        st["version_stack"] = stack[:stack.index(target) + 1]
        st["history"].append({"event": "rollback", "ts": time.time(),
                              "from": old_version, "to": emp["version"]})
        _main().audit("learning_rollback", employee=emp_id,
                      **{"from": old_version, "to": emp["version"]})
        _main().save()
        return {"employee": emp_id, "from": old_version,
                "to": emp["version"],
                "skill_versions": dict(st["skill_versions"])}
