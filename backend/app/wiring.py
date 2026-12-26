"""路线图模块路由接线：把库级模块挂到主链路 API。"""
from __future__ import annotations
from dataclasses import asdict, is_dataclass
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .identity import IdentityStore, PermissionDenied, Role
from .tool_registry import default_registry
from .evalkit import ci_gate, judge_calibration
from .observability import TraceRecorder, default_alert_rules
from .template_market import TemplateMarket
from .billing_engine import BillingEngine
from .device_scheduler import DeviceScheduler
from .open_api import ApiKeyStore, TemplateReviewQueue, WebhookHub
from .integrations import IntegrationRegistry
from .collaboration import CollaborationAudit
from .replay import record_from_task, verify_replay

router = APIRouter(prefix="/api/ext", tags=["modules"])
identity = IdentityStore()
registry = default_registry()
recorder = TraceRecorder()
market = TemplateMarket()
billing = BillingEngine()
scheduler = DeviceScheduler()
keys = ApiKeyStore()
reviews = TemplateReviewQueue()
webhooks = WebhookHub()
integrations = IntegrationRegistry()
collab_audit = CollaborationAudit()

def _d(obj):
    if is_dataclass(obj):
        return asdict(obj)
    return obj

class EmployerReq(BaseModel):
    name: str
    team: str = "默认团队"
    owner: str = "owner"

@router.post("/identity/employer")
def create_employer(req: EmployerReq):
    emp = identity.create_employer(req.name)
    team = identity.create_team(emp.id, req.team, req.owner)
    return {"employer": _d(emp), "team": _d(team)}

@router.get("/tools")
def list_tools():
    return {"tools": [t.public() for t in registry.list()]}

class GrantCheckReq(BaseModel):
    tools: list[str]

@router.post("/tools/validate-grant")
def validate_grant(req: GrantCheckReq):
    errors = registry.validate_grant(req.tools)
    return {"ok": not errors, "errors": errors}

class GateReq(BaseModel):
    metrics: dict
    baseline: dict | None = None

@router.post("/eval/gate")
def eval_gate(req: GateReq):
    result = ci_gate(req.metrics, baseline=req.baseline)
    return _d(result)

class JudgeReq(BaseModel):
    human: list
    judge: list

@router.post("/eval/judge")
def eval_judge(req: JudgeReq):
    return judge_calibration(req.human, req.judge)

@router.get("/observability/metrics")
def obs_metrics():
    return {"metrics": recorder.metrics(), "alerts": recorder.evaluate_alerts(default_alert_rules())}

@router.get("/templates/market")
def market_list():
    return {"templates": market.list_market()}

@router.get("/billing/plans")
def billing_plans():
    return {"plans": [_d(p) for p in billing.plans.values()] if hasattr(billing, "plans") else []}

@router.get("/devices")
def devices():
    return {"devices": scheduler.devices() if hasattr(scheduler, "devices") else []}

@router.get("/integrations/status")
def integrations_status():
    return {"integrations": integrations.statuses(), "all_connected": integrations.all_connected()}

@router.get("/open-api/reviews/stats")
def review_stats():
    return reviews.stats()

@router.get("/collaboration/audit")
def collab_log():
    return {"events": collab_audit.entries()}

class ReplayReq(BaseModel):
    task: dict

@router.post("/replay/verify")
def replay_verify(req: ReplayReq):
    trace = record_from_task(req.task)
    report = verify_replay(trace, trace)
    return {"deterministic": report.deterministic, "score": report.score, "summary": report.summary}
