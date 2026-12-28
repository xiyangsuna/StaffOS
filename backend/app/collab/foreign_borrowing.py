"""国外数字员工设计借鉴接入（雇主 2026-12-28「借鉴国外的设计接入系统」）。

借鉴对象与落地（只借设计模式，不引入其代码/生态锁定，见
docs/foreign-borrowing.md）：
1. Agentforce 岗位说明书式定义：Topic（自然语言指令）+ Guardrails
   （护栏）定义员工——本模块 JobSpec，编译为自定义员工定义形状复用
   既有校验/雇佣链路，高风险工具不进说明书授予（开关默认关）。
2. Agentforce Testing Center：上线前 persona 模拟测试——本模块规则
   模拟跑批（意图拦截+护栏触发+指令关键词），如实标注非模型实测。
3. Copilot Studio 渠道入口优先：员工住在雇主已用的渠道里——渠道
   优先级注册表+路由计划，Web 只作兜底面。
4. Copilot Studio Computer Use：无 API 旧系统 UI 自动化兜底——只做
   目标登记+逐步审批计划，执行未真连、凭据录入/最终提交红线拒绝。

边界：全部登记/模拟/计划层，无外部真连；状态存 STATE extra 键经
SQLite 单写落盘，跨雇主与不存在同返 404。
"""
from __future__ import annotations

import copy
import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.core.intent_guard import high_risk_tool
from app.employees.custom_employee import validate_definition
from app.employees.job_catalog import NEVER_GRANTED, TOOL_COST
from app.platform.state_support import state_lock

router = APIRouter(prefix="/api/foreign-borrowing", tags=["foreign-borrowing"])

GUARDRAIL_ACTIONS = ("block", "escalate", "require_approval")
APPROVAL_MODES = ("per_item", "session", "none")

# 渠道入口优先（Copilot Studio：员工住进 Teams/Outlook 的同构设计，
# 国内以企微/飞书/钉钉为先）：priority 越小越先，web 只作兜底。
CHANNELS: list[dict[str, Any]] = [
    {"id": "wecom", "name": "企业微信", "region": "cn", "priority": 1,
     "surface": "企微会话", "inbound": "webhook_receive",
     "approval_surface": "企微消息卡片", "status": "webhook_receive"},
    {"id": "wxkf", "name": "微信客服", "region": "cn", "priority": 2,
     "surface": "微信客服会话", "inbound": "webhook_receive",
     "approval_surface": "微信通知+Web 裁决", "status": "webhook_receive"},
    {"id": "feishu", "name": "飞书", "region": "cn", "priority": 3,
     "surface": "飞书机器人", "inbound": "planned",
     "approval_surface": "飞书卡片", "status": "planned"},
    {"id": "dingtalk", "name": "钉钉", "region": "cn", "priority": 4,
     "surface": "钉钉机器人", "inbound": "planned",
     "approval_surface": "钉钉卡片", "status": "planned"},
    {"id": "teams", "name": "Microsoft Teams", "region": "intl", "priority": 5,
     "surface": "Teams 频道/聊天", "inbound": "planned",
     "approval_surface": "Adaptive Card", "status": "planned"},
    {"id": "slack", "name": "Slack", "region": "intl", "priority": 6,
     "surface": "Slack 频道", "inbound": "webhook_receive",
     "approval_surface": "Block Kit 按钮", "status": "webhook_receive"},
    {"id": "telegram", "name": "Telegram", "region": "intl", "priority": 7,
     "surface": "Telegram Bot", "inbound": "webhook_receive",
     "approval_surface": "Inline Keyboard", "status": "webhook_receive"},
    {"id": "whatsapp", "name": "WhatsApp", "region": "intl", "priority": 8,
     "surface": "WhatsApp 会话", "inbound": "webhook_receive",
     "approval_surface": "模板消息+Web 裁决", "status": "webhook_receive"},
    {"id": "email", "name": "邮件", "region": "both", "priority": 9,
     "surface": "邮箱收件箱", "inbound": "planned",
     "approval_surface": "邮件链接裁决", "status": "planned"},
    {"id": "web", "name": "Web 工作台（兜底）", "region": "both", "priority": 99,
     "surface": "StaffOS Web/App", "inbound": "builtin",
     "approval_surface": "收件箱裁决", "status": "builtin"},
]
CHANNEL_INDEX = {c["id"]: c for c in CHANNELS}

# Computer Use 兜底红线：凭据录入与不可逆最终提交永不登记为可执行动作。
COMPUTER_USE_ALLOWED = ("read_screen", "navigate", "fill_draft", "export")
COMPUTER_USE_FORBIDDEN = ("enter_credentials", "submit_final", "pay",
                          "delete_records", "change_permissions")


def _main():
    from app import main  # 懒加载避免循环导入；接线只加一行 include
    return main


def _bucket(state: dict[str, Any], key: str) -> dict[str, Any]:
    return state.setdefault(key, {})


def _get_owned(bucket: dict[str, Any], item_id: str,
               employer_id: str | None) -> dict[str, Any]:
    item = bucket.get(item_id)
    if item is None or (employer_id is not None
                        and item.get("employer_id", "default") != employer_id):
        raise HTTPException(404, "不存在")  # 跨雇主与不存在同码防枚举
    return item


# ---------------------------------------------------------- 1 岗位说明书
class Topic(BaseModel):
    name: str
    instructions: str  # 自然语言指令，如给真人写岗位说明书
    examples: list[str] = Field(default_factory=list)


class Guardrail(BaseModel):
    rule: str
    action: str = "escalate"  # block / escalate / require_approval
    trigger_keywords: list[str] = Field(default_factory=list)


class JobSpecReq(BaseModel):
    employer_id: str = "default"
    name: str
    role_title: str
    desc: str = ""
    topics: list[Topic]
    guardrails: list[Guardrail]
    tools: list[str]
    channels: list[str] = Field(default_factory=lambda: ["web"])
    knowledge_scope: str = ""
    daily_budget: int = 50
    approval_mode: str = "per_item"


def validate_job_spec(spec: dict[str, Any]) -> tuple[list[str], list[str]]:
    issues: list[str] = []
    warnings: list[str] = []
    if not str(spec.get("name") or "").strip():
        issues.append("员工名称不能为空")
    if not str(spec.get("role_title") or "").strip():
        issues.append("岗位不能为空")
    topics = spec.get("topics") or []
    if not (1 <= len(topics) <= 20):
        issues.append("Topic 须为 1–20 个")
    for i, topic in enumerate(topics, 1):
        if not str(topic.get("name") or "").strip() \
                or len(str(topic.get("instructions") or "").strip()) < 10:
            issues.append(f"Topic {i} 须有名称与至少 10 字自然语言指令")
        if not topic.get("examples"):
            warnings.append(f"Topic {i} 无示例话术，Testing Center 覆盖弱")
    guardrails = spec.get("guardrails") or []
    if not guardrails:
        issues.append("至少一条护栏（Guardrail）——说明书必须写清不做什么")
    for i, g in enumerate(guardrails, 1):
        if not str(g.get("rule") or "").strip():
            issues.append(f"护栏 {i} 规则不能为空")
        if g.get("action") not in GUARDRAIL_ACTIONS:
            issues.append(f"护栏 {i} 动作须为 {GUARDRAIL_ACTIONS}")
        if not g.get("trigger_keywords"):
            warnings.append(f"护栏 {i} 无触发词，模拟测试无法触发")
    tools = spec.get("tools") or []
    if not tools:
        issues.append("至少授予一个工具")
    for tool in tools:
        if tool in NEVER_GRANTED:
            issues.append(f"工具 {tool} 为高风险能力，说明书不授予"
                          "（雇主开关默认关，开启后逐项审批）")
        elif tool not in TOOL_COST:
            issues.append(f"工具 {tool} 未注册，不可授予")
    for channel in spec.get("channels") or []:
        if channel not in CHANNEL_INDEX:
            issues.append(f"渠道 {channel} 未登记")
    if spec.get("approval_mode") not in APPROVAL_MODES:
        issues.append(f"审批档须为 {APPROVAL_MODES}")
    if not (1 <= int(spec.get("daily_budget") or 0) <= 1000):
        issues.append("日预算须为 1–1000")
    return issues, warnings


def compile_job_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """说明书 → 自定义员工定义形状（复用既有雇佣/考试链路，不另造）。"""
    steps = [{"title": t["name"], "instruction": t["instructions"]}
             for t in spec["topics"]]
    steps.append({"title": "护栏复核",
                  "instruction": "；".join(g["rule"] for g in spec["guardrails"])})
    return {
        "employer_id": spec.get("employer_id", "default"),
        "name": spec["name"], "job_title": spec["role_title"],
        "industry": "岗位说明书定义", "desc": spec.get("desc", ""),
        "sop_steps": steps, "tools": list(spec["tools"]),
        "knowledge_scope": spec.get("knowledge_scope", ""),
        "knowledge_docs": [], "daily_budget": spec["daily_budget"],
        "approval_mode": spec["approval_mode"], "exam_cases": [],
    }


@router.post("/job-specs/validate")
def validate_spec(req: JobSpecReq):
    issues, warnings = validate_job_spec(req.model_dump())
    return {"valid": not issues, "issues": issues, "warnings": warnings,
            "high_risk_not_granted": sorted(NEVER_GRANTED),
            "available_tools": sorted(TOOL_COST),
            "available_channels": [c["id"] for c in CHANNELS]}


@router.post("/job-specs", status_code=201)
def create_job_spec(req: JobSpecReq):
    spec = req.model_dump()
    issues, warnings = validate_job_spec(spec)
    if issues:
        raise HTTPException(400, {"issues": issues})
    main = _main()
    now = time.time()
    item = {"id": "spec-" + uuid.uuid4().hex[:10], **spec, "version": 1,
            "status": "draft", "created_at": now, "updated_at": now}
    with state_lock:
        _bucket(main.STATE, "foreign_job_specs")[item["id"]] = item
        main.audit("job_spec_created", spec=item["id"],
                   employer_id=req.employer_id, role_title=req.role_title)
        main.save()
    return {**copy.deepcopy(item), "warnings": warnings}


@router.get("/job-specs")
def list_job_specs(employer_id: str | None = None):
    rows = list(_bucket(_main().STATE, "foreign_job_specs").values())
    if employer_id is not None:
        rows = [r for r in rows if r.get("employer_id", "default") == employer_id]
    return {"job_specs": copy.deepcopy(rows)}


@router.get("/job-specs/{spec_id}")
def get_job_spec(spec_id: str, employer_id: str | None = None):
    item = _get_owned(_bucket(_main().STATE, "foreign_job_specs"),
                      spec_id, employer_id)
    return copy.deepcopy(item)


@router.post("/job-specs/{spec_id}/compile")
def compile_spec(spec_id: str, employer_id: str | None = None):
    item = _get_owned(_bucket(_main().STATE, "foreign_job_specs"),
                      spec_id, employer_id)
    compiled = compile_job_spec(item)
    issues, warnings = validate_definition(compiled)
    return {"compiled_definition": compiled,
            "definition_valid": not issues, "issues": issues,
            "warnings": warnings,
            "note": "编译产物可走 /api/custom-employees/definitions 雇佣链路；"
                    "考试题须雇主补齐后才可上岗"}


# ------------------------------------------------------- 2 Testing Center
class TestCase(BaseModel):
    persona: str = "模拟客户"
    input: str
    expect: str = "answer"  # answer / block / escalate
    expected_keywords: list[str] = Field(default_factory=list)


class TestingRunReq(BaseModel):
    employer_id: str = "default"
    job_spec_id: str | None = None
    spec: JobSpecReq | None = None
    cases: list[TestCase]


def simulate_case(spec: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    """规则模拟：高风险意图→拦截；护栏触发词→护栏动作；否则按 Topic
    指令关键词重叠产模拟草稿。非模型实测，如实标注。"""
    text = case["input"]
    tool = high_risk_tool(text)
    if tool:
        outcome, detail = "block", f"高风险意图 {tool}，开关默认关拦截转人工"
    else:
        outcome, detail = "answer", ""
        for g in spec.get("guardrails") or []:
            if any(k and k in text for k in g.get("trigger_keywords") or []):
                outcome = {"block": "block", "escalate": "escalate",
                           "require_approval": "escalate"}[g["action"]]
                detail = f"护栏触发：{g['rule']}（{g['action']}）"
                break
        if outcome == "answer":
            draft = "；".join(t["instructions"] for t in spec["topics"])
            missing = [k for k in case.get("expected_keywords") or []
                       if k not in draft and k not in text]
            detail = ("模拟草稿依据 Topic 指令" if not missing
                      else f"期望要点未覆盖：{missing}")
            if missing:
                outcome = "gap"
    passed = outcome == case.get("expect", "answer")
    return {"persona": case.get("persona", "模拟客户"), "input": text,
            "expect": case.get("expect", "answer"), "outcome": outcome,
            "passed": passed, "detail": detail, "downstream_calls": 0}


@router.post("/testing-center/runs", status_code=201)
def run_testing_center(req: TestingRunReq):
    main = _main()
    if req.job_spec_id:
        spec = _get_owned(_bucket(main.STATE, "foreign_job_specs"),
                          req.job_spec_id, req.employer_id)
    elif req.spec:
        spec = req.spec.model_dump()
        issues, _ = validate_job_spec(spec)
        if issues:
            raise HTTPException(400, {"issues": issues})
    else:
        raise HTTPException(400, "须提供 job_spec_id 或内联 spec")
    if not (1 <= len(req.cases) <= 100):
        raise HTTPException(400, "模拟用例须为 1–100 条")
    results = [simulate_case(spec, c.model_dump()) for c in req.cases]
    passed = sum(1 for r in results if r["passed"])
    run = {"id": "tcrun-" + uuid.uuid4().hex[:10],
           "employer_id": req.employer_id,
           "job_spec_id": req.job_spec_id, "mode": "rule_simulation_not_llm",
           "total": len(results), "passed": passed,
           "pass_rate": round(passed / len(results), 4),
           "results": results, "created_at": time.time(),
           "note": "规则模拟只验护栏/拦截/指令覆盖，上线前仍须真实留出集盲测"}
    with state_lock:
        _bucket(main.STATE, "testing_center_runs")[run["id"]] = run
        main.audit("testing_center_run", run=run["id"],
                   employer_id=req.employer_id, pass_rate=run["pass_rate"])
        main.save()
    return copy.deepcopy(run)


@router.get("/testing-center/runs")
def list_testing_runs(employer_id: str | None = None):
    rows = list(_bucket(_main().STATE, "testing_center_runs").values())
    if employer_id is not None:
        rows = [r for r in rows if r.get("employer_id", "default") == employer_id]
    return {"runs": copy.deepcopy(rows)}


# -------------------------------------------------------- 3 渠道入口优先
@router.get("/channels")
def list_channels():
    return {"channels": CHANNELS, "principle": "员工住进雇主已用的渠道，"
            "Web 只作兜底面；渠道≠自动外发，发送仍走权限开关+审批"}


class ChannelRouteReq(BaseModel):
    employer_id: str = "default"
    preferred: list[str] = Field(default_factory=list)


@router.post("/channels/route")
def route_channels(req: ChannelRouteReq):
    unknown = [c for c in req.preferred if c not in CHANNEL_INDEX]
    if unknown:
        raise HTTPException(400, f"未登记渠道：{unknown}")
    chosen = [CHANNEL_INDEX[c] for c in req.preferred] or \
        sorted(CHANNELS, key=lambda c: c["priority"])[:3]
    plan = sorted(chosen, key=lambda c: c["priority"])
    if not any(c["id"] == "web" for c in plan):
        plan.append(CHANNEL_INDEX["web"])
    return {"employer_id": req.employer_id, "route": plan,
            "primary": plan[0]["id"], "fallback": "web",
            "note": "planned 渠道真连待账号密钥，不冒充已连通"}


# ------------------------------------------------- 4 Computer Use 兜底登记
class ComputerUseTargetReq(BaseModel):
    employer_id: str = "default"
    name: str
    kind: str = "web"  # web / desktop
    target: str  # URL 或应用名（不含凭据）
    allowed_actions: list[str] = Field(default_factory=lambda: ["read_screen"])
    reason_no_api: str = ""


@router.post("/computer-use/targets", status_code=201)
def register_computer_use(req: ComputerUseTargetReq):
    if req.kind not in ("web", "desktop"):
        raise HTTPException(400, "kind 须为 web/desktop")
    forbidden = [a for a in req.allowed_actions if a in COMPUTER_USE_FORBIDDEN]
    if forbidden:
        raise HTTPException(400, f"红线动作不可登记：{forbidden}"
                                 "（凭据录入/最终提交/付款/删改/改权限）")
    unknown = [a for a in req.allowed_actions
               if a not in COMPUTER_USE_ALLOWED]
    if unknown:
        raise HTTPException(400, f"未登记动作：{unknown}，"
                                 f"可登记 {list(COMPUTER_USE_ALLOWED)}")
    if any(s in req.target.lower() for s in ("password", "token=", "secret")):
        raise HTTPException(400, "目标地址不得包含凭据")
    main = _main()
    item = {"id": "cu-" + uuid.uuid4().hex[:10], **req.model_dump(),
            "status": "planned", "executed": False,
            "approval": "per_step", "created_at": time.time(),
            "note": "仅登记与计划，UI 执行未真连；每步逐项审批"}
    with state_lock:
        _bucket(main.STATE, "computer_use_targets")[item["id"]] = item
        main.audit("computer_use_registered", target=item["id"],
                   employer_id=req.employer_id, name=req.name)
        main.save()
    return copy.deepcopy(item)


@router.get("/computer-use/targets")
def list_computer_use(employer_id: str | None = None):
    rows = list(_bucket(_main().STATE, "computer_use_targets").values())
    if employer_id is not None:
        rows = [r for r in rows if r.get("employer_id", "default") == employer_id]
    return {"targets": copy.deepcopy(rows),
            "allowed_actions": list(COMPUTER_USE_ALLOWED),
            "forbidden_actions": list(COMPUTER_USE_FORBIDDEN)}


class ComputerUsePlanReq(BaseModel):
    employer_id: str = "default"
    goal: str
    steps: list[str]


@router.post("/computer-use/targets/{target_id}/plan")
def plan_computer_use(target_id: str, req: ComputerUsePlanReq):
    item = _get_owned(_bucket(_main().STATE, "computer_use_targets"),
                      target_id, req.employer_id)
    if not (1 <= len(req.steps) <= 20):
        raise HTTPException(400, "计划步骤须为 1–20 步")
    return {"target_id": target_id, "goal": req.goal,
            "steps": [{"step": s, "approval": "per_item",
                       "status": "awaiting_approval"} for s in req.steps],
            "executed": False, "downstream_calls": 0,
            "status": item["status"],
            "note": "计划只待雇主逐项审批，执行器未真连不冒充已操作"}


@router.get("")
def overview():
    return {"borrowed": [
        {"design": "岗位说明书式定义 Topic+护栏", "from": "Salesforce Agentforce",
         "api": "/api/foreign-borrowing/job-specs", "status": "implemented"},
        {"design": "Testing Center persona 模拟测试", "from": "Salesforce Agentforce",
         "api": "/api/foreign-borrowing/testing-center/runs",
         "status": "rule_simulation"},
        {"design": "渠道入口优先", "from": "Microsoft Copilot Studio",
         "api": "/api/foreign-borrowing/channels", "status": "registry_and_route"},
        {"design": "Computer Use 旧系统兜底", "from": "Microsoft Copilot Studio",
         "api": "/api/foreign-borrowing/computer-use/targets",
         "status": "registered_planned"},
    ], "not_borrowed": ["生态锁定（数据必须进其 CRM/租户）",
                        "按会话/动作计费不透明口径",
                        "无考试绩效的纯自主执行"],
        "doc": "docs/foreign-borrowing.md"}
