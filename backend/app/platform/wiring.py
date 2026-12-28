"""路线图模块路由接线：把库级模块挂到主链路 API。

持久化收口（并行2）：keys/reviews 为持久化子类，状态存主 STATE extra 键
经 SQLite 单写落盘，重启懒回填；open_api_routes 复用同一实例自动受益。
其余内存模块（identity/market/billing/scheduler/webhooks）不在本批范围。
"""
from __future__ import annotations
from dataclasses import asdict, is_dataclass
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.platform import persistence_ext
from app.governance.identity import IdentityStore, PermissionDenied, Role
from app.core.tool_registry import default_registry
from app.eval.evalkit import ci_gate, judge_calibration
from app.platform.observability import TraceRecorder, default_alert_rules
from app.collab.template_market import TemplateMarket
from app.governance.billing_engine import BillingEngine
from app.collab.device_scheduler import DeviceScheduler
from app.channels.open_api import ApiKey, ApiKeyStore, ReviewItem, TemplateReviewQueue, WebhookHub
from app.knowledge.integrations import IntegrationRegistry
from app.collab.collaboration import CollaborationAudit
from app.eval.replay import record_from_task, verify_replay


class _PersistentApiKeyStore(ApiKeyStore):
    """Key 持久化：签发/撤销立即落盘，校验计数只更新快照随下次刷盘。

    快照只含 SHA-256 哈希与前缀，明文永不落盘；限流窗口不持久化，
    重启后窗口重置（计数与最后使用时间保留）。
    """

    def _hydrate(self) -> None:
        snap = persistence_ext.load_snapshot(
            "open_api_keys", ("open_api_keys", "open_api_key_audit"))
        if snap is None:
            return
        with self._lock:
            self._keys = {
                key_id: ApiKey(scopes=frozenset(row.pop("scopes")), **row)
                for key_id, row in snap["open_api_keys"].items()}
            self.audit = snap["open_api_key_audit"]

    def _persist(self, *, save: bool) -> None:
        with self._lock:
            rows = {}
            for key_id, key in self._keys.items():
                row = {k: v for k, v in asdict(key).items() if k != "_hits"}
                row["scopes"] = sorted(key.scopes)
                rows[key_id] = row
            audit = list(self.audit)
        persistence_ext.write_snapshot(
            "open_api_keys",
            {"open_api_keys": rows, "open_api_key_audit": audit}, save=save)

    def issue(self, *args, **kwargs):
        self._hydrate()
        result = super().issue(*args, **kwargs)
        self._persist(save=True)
        return result

    def revoke(self, *args, **kwargs):
        self._hydrate()
        result = super().revoke(*args, **kwargs)
        self._persist(save=True)
        return result

    def authenticate(self, *args, **kwargs):
        self._hydrate()
        try:
            return super().authenticate(*args, **kwargs)
        finally:  # 成功更新 last_used、失败留拒绝审计，都进快照
            self._persist(save=False)

    def consume(self, *args, **kwargs):
        self._hydrate()
        try:
            return super().consume(*args, **kwargs)
        finally:  # request_count/限流审计进快照，随下一次落盘刷盘
            self._persist(save=False)

    def list_keys(self, *args, **kwargs):
        self._hydrate()
        return super().list_keys(*args, **kwargs)


class _PersistentReviewQueue(TemplateReviewQueue):
    """审核队列持久化：提交/领取/裁决立即落盘，重启状态不回退。"""

    def _hydrate(self) -> None:
        snap = persistence_ext.load_snapshot(
            "template_reviews", ("template_reviews", "template_review_audit"))
        if snap is None:
            return
        with self._lock:
            self._items = {item_id: ReviewItem(**row) for item_id, row
                           in snap["template_reviews"].items()}
            self.audit = snap["template_review_audit"]

    def _persist(self) -> None:
        with self._lock:
            rows = {item_id: asdict(item)
                    for item_id, item in self._items.items()}
            audit = list(self.audit)
        persistence_ext.write_snapshot(
            "template_reviews",
            {"template_reviews": rows, "template_review_audit": audit},
            save=True)

    def submit(self, *args, **kwargs):
        self._hydrate()
        result = super().submit(*args, **kwargs)
        self._persist()
        return result

    def claim_next(self, *args, **kwargs):
        self._hydrate()
        result = super().claim_next(*args, **kwargs)
        if result is not None:
            self._persist()
        return result

    def decide(self, *args, **kwargs):
        self._hydrate()
        result = super().decide(*args, **kwargs)
        self._persist()
        return result

    def get(self, *args, **kwargs):
        self._hydrate()
        return super().get(*args, **kwargs)

    def queue(self, *args, **kwargs):
        self._hydrate()
        return super().queue(*args, **kwargs)

    def stats(self, *args, **kwargs):
        self._hydrate()
        return super().stats(*args, **kwargs)


router = APIRouter(prefix="/api/ext", tags=["modules"])
identity = IdentityStore()
registry = default_registry()
recorder = TraceRecorder()
market = TemplateMarket()
billing = BillingEngine()
scheduler = DeviceScheduler()
keys = _PersistentApiKeyStore()
reviews = _PersistentReviewQueue()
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
