"""v2.0 平台开放：API Key 签发/校验/限流、第三方模板审核队列、Webhook 签名与重试。

为什么自研薄层：开放平台的业务语义（scope 与岗位/模板审核、永不授权工具
拦截、雇主归属）无成熟产品直接覆盖；地基只用标准库原语——secrets 生成
密钥、hashlib 存哈希、hmac 做 Webhook 签名，不引入新依赖。

安全约定（与 AGENTS.md 红线一致）：
- API Key 明文只在签发时返回一次，仓内只存 SHA-256 哈希与前缀，
  校验走 compare_digest；审计不记录明文密钥。
- 默认拒绝：未知/过期/已撤销 Key、无 scope 一律拒绝并给原因码。
- 限流按 Key 滑动窗口，超限拒绝并给出 retry_after，不静默丢弃。
- 第三方模板进审核队列前先过模板规格校验（永不授权工具不可包含），
  作者不可自审，驳回须填理由。
- Webhook 每条带 HMAC-SHA256 签名与时间戳，验签含防重放窗口；
  投递失败指数退避重试，超上限进死信并留记录，不无限重试。
本模块为纯内存实现（与现有单机状态一致），持久化由 store 层后续接入；
真实网络投递经 transport 注入（默认 urllib），测试注入假 transport 不出网。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
import urllib.request
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlparse

from app.collab.template_market import validate_template_spec

KEY_PREFIX = "sos_live"
SCOPES = ("templates:read", "templates:submit", "employees:read",
          "employees:hire", "tasks:dispatch", "tasks:read",
          "webhooks:manage")
REVIEW_STATUSES = ("pending", "in_review", "approved", "rejected")
WEBHOOK_EVENTS = ("template.approved", "template.rejected",
                  "task.delivered", "task.escalated",
                  "employee.qualified", "billing.settled")
DEFAULT_RATE_LIMIT = 120          # 每窗口请求数
DEFAULT_RATE_WINDOW = 60.0        # 窗口秒数
SIGNATURE_TOLERANCE = 300.0       # 验签时间戳容忍秒数（防重放）
MAX_WEBHOOK_ATTEMPTS = 5
WEBHOOK_BACKOFF_BASE = 30.0       # 退避基数秒：30/60/120/240


class OpenApiError(ValueError):
    """开放平台业务错误：携带原因码，供 API 层映射状态码与前端友好提示。"""

    def __init__(self, reason: str, retry_after: float | None = None):
        super().__init__(reason)
        self.reason = reason
        self.retry_after = retry_after


def _hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


# ---------------------------------------------------------------- API Key

@dataclass
class ApiKey:
    id: str
    owner: str
    name: str
    scopes: frozenset
    secret_hash: str
    prefix: str                     # 展示用前缀，如 sos_live_ab12cd34
    rate_limit: int = DEFAULT_RATE_LIMIT
    rate_window: float = DEFAULT_RATE_WINDOW
    created_at: float = 0.0
    expires_at: float | None = None
    revoked_at: float | None = None
    last_used_at: float | None = None
    request_count: int = 0
    _hits: deque = field(default_factory=deque, repr=False)

    def is_active(self, now: float) -> bool:
        if self.revoked_at is not None:
            return False
        return self.expires_at is None or now < self.expires_at

    def to_dict(self) -> dict:
        """对外视图：永不包含明文与哈希。"""
        return {"id": self.id, "owner": self.owner, "name": self.name,
                "scopes": sorted(self.scopes), "prefix": self.prefix,
                "rate_limit": self.rate_limit, "rate_window": self.rate_window,
                "created_at": self.created_at, "expires_at": self.expires_at,
                "revoked_at": self.revoked_at,
                "last_used_at": self.last_used_at,
                "request_count": self.request_count}


class ApiKeyStore:
    """API Key 签发/校验/限流（线程安全，时钟可注入便于测试）。"""

    def __init__(self, now_fn: Callable[[], float] = time.time) -> None:
        self._now = now_fn
        self._lock = threading.RLock()
        self._keys: dict[str, ApiKey] = {}
        self.audit: list[dict] = []

    def _audit(self, event: str, **kw) -> None:
        self.audit.append({"event": event, "ts": self._now(), **kw})

    def issue(self, owner: str, name: str, scopes, *,
              ttl_seconds: float | None = None,
              rate_limit: int = DEFAULT_RATE_LIMIT,
              rate_window: float = DEFAULT_RATE_WINDOW) -> dict:
        """签发 Key：明文只在此返回一次，仓内只存哈希。"""
        if not str(owner or "").strip():
            raise OpenApiError("owner_required")
        scopes = frozenset(scopes or ())
        unknown = scopes - set(SCOPES)
        if unknown:
            raise OpenApiError("unknown_scope:" + ",".join(sorted(unknown)))
        if not scopes:
            raise OpenApiError("scope_required")
        if not isinstance(rate_limit, int) or isinstance(rate_limit, bool) \
                or rate_limit < 1:
            raise OpenApiError("rate_limit_invalid")
        if rate_window <= 0:
            raise OpenApiError("rate_window_invalid")
        now = self._now()
        key_id = uuid.uuid4().hex[:12]
        secret = secrets.token_urlsafe(32)
        key = ApiKey(id=key_id, owner=owner, name=str(name or "未命名"),
                     scopes=scopes, secret_hash=_hash_secret(secret),
                     prefix=f"{KEY_PREFIX}_{key_id[:8]}",
                     rate_limit=rate_limit, rate_window=rate_window,
                     created_at=now,
                     expires_at=None if ttl_seconds is None else now + ttl_seconds)
        with self._lock:
            self._keys[key_id] = key
            self._audit("api_key_issued", key=key_id, owner=owner,
                        scopes=sorted(scopes))
        return {"api_key": f"{KEY_PREFIX}_{key_id}_{secret}",
                "key": key.to_dict(),
                "notice": "明文仅显示一次，请妥善保存；遗失须撤销重签"}

    @staticmethod
    def _parse(presented: str) -> tuple[str, str]:
        parts = str(presented or "").split("_", 3)
        # sos_live_<key_id>_<secret>；secret 本身可含下划线，只切前三段
        if len(parts) != 4 or f"{parts[0]}_{parts[1]}" != KEY_PREFIX \
                or not parts[2] or not parts[3]:
            raise OpenApiError("api_key_malformed")
        return parts[2], parts[3]

    def authenticate(self, presented: str,
                     required_scope: str | None = None) -> ApiKey:
        """校验 Key 与 scope（不计限流）；失败抛 OpenApiError 并审计。"""
        key_id, secret = self._parse(presented)
        now = self._now()
        with self._lock:
            key = self._keys.get(key_id)
            # 不存在与密钥错同码，不泄漏 Key 是否存在
            if key is None or not secrets.compare_digest(
                    _hash_secret(secret), key.secret_hash):
                self._audit("api_key_denied", key=key_id, reason="invalid")
                raise OpenApiError("api_key_invalid")
            if key.revoked_at is not None:
                self._audit("api_key_denied", key=key_id, reason="revoked")
                raise OpenApiError("api_key_revoked")
            if key.expires_at is not None and now >= key.expires_at:
                self._audit("api_key_denied", key=key_id, reason="expired")
                raise OpenApiError("api_key_expired")
            if required_scope is not None and required_scope not in key.scopes:
                self._audit("api_key_denied", key=key_id,
                            reason=f"scope:{required_scope}")
                raise OpenApiError(f"scope_denied:{required_scope}")
            key.last_used_at = now
            return key

    def consume(self, presented: str,
                required_scope: str | None = None) -> ApiKey:
        """校验 + 滑动窗口限流计数：超限拒绝并给 retry_after 秒数。"""
        key = self.authenticate(presented, required_scope)
        now = self._now()
        with self._lock:
            hits = key._hits
            cutoff = now - key.rate_window
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= key.rate_limit:
                retry_after = max(0.0, hits[0] + key.rate_window - now)
                self._audit("api_key_rate_limited", key=key.id,
                            retry_after=retry_after)
                raise OpenApiError("rate_limited", retry_after=retry_after)
            hits.append(now)
            key.request_count += 1
            return key

    def revoke(self, key_id: str, owner: str) -> ApiKey:
        """撤销 Key（幂等）；只有归属者可撤销，跨户同码拒绝不泄漏。"""
        with self._lock:
            key = self._keys.get(key_id)
            if key is None or key.owner != owner:
                raise OpenApiError("api_key_not_found")
            if key.revoked_at is None:
                key.revoked_at = self._now()
                self._audit("api_key_revoked", key=key_id, owner=owner)
            return key

    def list_keys(self, owner: str) -> list[dict]:
        with self._lock:
            return [k.to_dict() for k in self._keys.values()
                    if k.owner == owner]


# ------------------------------------------------------- 第三方模板审核队列

@dataclass
class ReviewItem:
    id: str
    submitter: str
    spec: dict
    status: str = "pending"
    reviewer: str = ""
    note: str = ""
    submitted_at: float = 0.0
    claimed_at: float | None = None
    decided_at: float | None = None

    def to_dict(self, now: float | None = None) -> dict:
        data = {"id": self.id, "submitter": self.submitter,
                "spec": self.spec, "status": self.status,
                "reviewer": self.reviewer, "note": self.note,
                "submitted_at": self.submitted_at,
                "claimed_at": self.claimed_at,
                "decided_at": self.decided_at}
        if now is not None and self.status in ("pending", "in_review"):
            data["waiting_seconds"] = round(now - self.submitted_at, 1)
        return data


class TemplateReviewQueue:
    """第三方模板审核队列：FIFO 领取、防自审、驳回须理由、SLA 可见。"""

    def __init__(self, now_fn: Callable[[], float] = time.time) -> None:
        self._now = now_fn
        self._lock = threading.RLock()
        self._items: dict[str, ReviewItem] = {}
        self.audit: list[dict] = []

    def _audit(self, event: str, **kw) -> None:
        self.audit.append({"event": event, "ts": self._now(), **kw})

    def submit(self, submitter: str, spec: dict) -> ReviewItem:
        """提交前先过模板规格校验（含永不授权拦截），不合规不进队列。"""
        if not str(submitter or "").strip():
            raise OpenApiError("submitter_required")
        issues = validate_template_spec(spec or {})
        if issues:
            raise OpenApiError("template_invalid:" + "；".join(issues))
        item = ReviewItem(id="rev-" + uuid.uuid4().hex[:10],
                          submitter=submitter, spec=dict(spec),
                          submitted_at=self._now())
        with self._lock:
            self._items[item.id] = item
            self._audit("template_submitted", item=item.id,
                        submitter=submitter)
        return item

    def queue(self) -> list[dict]:
        """待处理队列（pending + in_review），按提交时间 FIFO。"""
        now = self._now()
        with self._lock:
            items = [i for i in self._items.values()
                     if i.status in ("pending", "in_review")]
        return [i.to_dict(now) for i in
                sorted(items, key=lambda i: i.submitted_at)]

    def claim_next(self, reviewer: str) -> ReviewItem | None:
        """领取队首待审项（跳过自己提交的，防自审）；无可领返回 None。"""
        with self._lock:
            pending = sorted(
                (i for i in self._items.values()
                 if i.status == "pending" and i.submitter != reviewer),
                key=lambda i: i.submitted_at)
            if not pending:
                return None
            item = pending[0]
            item.status = "in_review"
            item.reviewer = reviewer
            item.claimed_at = self._now()
            self._audit("template_claimed", item=item.id, reviewer=reviewer)
            return item

    def decide(self, item_id: str, reviewer: str, approve: bool,
               note: str = "") -> ReviewItem:
        """审核裁决：须先领取且为领取人；驳回须理由；裁决后不可再改。"""
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                raise OpenApiError("review_item_not_found")
            if item.status != "in_review":
                raise OpenApiError(f"review_not_claimed:{item.status}")
            if item.reviewer != reviewer:
                raise OpenApiError("reviewer_mismatch")
            if reviewer == item.submitter:
                raise OpenApiError("self_review_denied")
            if not approve and not str(note).strip():
                raise OpenApiError("reject_note_required")
            item.status = "approved" if approve else "rejected"
            item.note = str(note).strip()
            item.decided_at = self._now()
            self._audit("template_decided", item=item.id, reviewer=reviewer,
                        decision=item.status)
            return item

    def get(self, item_id: str) -> ReviewItem:
        with self._lock:
            item = self._items.get(item_id)
        if item is None:
            raise OpenApiError("review_item_not_found")
        return item

    def stats(self) -> dict:
        with self._lock:
            items = list(self._items.values())
        by_status = {s: sum(1 for i in items if i.status == s)
                     for s in REVIEW_STATUSES}
        decided = [i for i in items if i.decided_at is not None]
        avg = (round(sum(i.decided_at - i.submitted_at for i in decided)
                     / len(decided), 1) if decided else None)
        return {"total": len(items), "by_status": by_status,
                "avg_decision_seconds": avg}


# ---------------------------------------------------------------- Webhook

def sign_webhook(secret: str, body: bytes, timestamp: int) -> str:
    """签名格式 t=<ts>,v1=<hmac_sha256(ts.body)>，与主流开放平台一致。"""
    signed = f"{timestamp}.".encode() + body
    digest = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def verify_webhook(secret: str, body: bytes, signature: str,
                   now: float | None = None,
                   tolerance: float = SIGNATURE_TOLERANCE) -> bool:
    """验签：格式、时间戳防重放窗口、常量时间比较，任一不符返回 False。"""
    now = time.time() if now is None else now
    try:
        parts = dict(p.split("=", 1) for p in str(signature).split(","))
        timestamp = int(parts["t"])
        presented = parts["v1"]
    except (ValueError, KeyError):
        return False
    if abs(now - timestamp) > tolerance:
        return False
    expected = sign_webhook(secret, body, timestamp).split("v1=", 1)[1]
    return secrets.compare_digest(presented, expected)


def _urllib_transport(url: str, body: bytes, headers: dict,
                      timeout: float = 5.0) -> int:
    """默认真实投递：POST JSON，返回 HTTP 状态码；网络错误抛异常走重试。"""
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status


@dataclass
class WebhookEndpoint:
    id: str
    owner: str
    url: str
    events: frozenset
    secret: str                     # 签名密钥，仓内保存、对外只在注册时给一次
    active: bool = True
    created_at: float = 0.0

    def to_dict(self) -> dict:
        return {"id": self.id, "owner": self.owner, "url": self.url,
                "events": sorted(self.events), "active": self.active,
                "created_at": self.created_at}


@dataclass
class WebhookDelivery:
    id: str
    endpoint_id: str
    event: str
    payload: dict
    status: str = "pending"         # pending / delivered / dead
    attempts: int = 0
    next_retry_at: float = 0.0
    last_status_code: int | None = None
    last_error: str = ""
    created_at: float = 0.0
    delivered_at: float | None = None

    def to_dict(self) -> dict:
        return {"id": self.id, "endpoint_id": self.endpoint_id,
                "event": self.event, "payload": self.payload,
                "status": self.status, "attempts": self.attempts,
                "next_retry_at": self.next_retry_at,
                "last_status_code": self.last_status_code,
                "last_error": self.last_error,
                "created_at": self.created_at,
                "delivered_at": self.delivered_at}


class WebhookHub:
    """Webhook 注册/签名投递/退避重试/死信（transport 可注入，时钟可注入）。"""

    def __init__(self, transport: Callable = _urllib_transport,
                 now_fn: Callable[[], float] = time.time,
                 max_attempts: int = MAX_WEBHOOK_ATTEMPTS,
                 backoff_base: float = WEBHOOK_BACKOFF_BASE) -> None:
        self._transport = transport
        self._now = now_fn
        self._max_attempts = max_attempts
        self._backoff_base = backoff_base
        self._lock = threading.RLock()
        self._endpoints: dict[str, WebhookEndpoint] = {}
        self._deliveries: dict[str, WebhookDelivery] = {}
        self.audit: list[dict] = []

    def _audit(self, event: str, **kw) -> None:
        self.audit.append({"event": event, "ts": self._now(), **kw})

    def register(self, owner: str, url: str, events) -> dict:
        """注册端点：仅 https（localhost 开发例外），事件须在目录内。"""
        parsed = urlparse(str(url or ""))
        local = parsed.hostname in ("localhost", "127.0.0.1")
        if parsed.scheme != "https" and not (local and parsed.scheme == "http"):
            raise OpenApiError("webhook_url_must_be_https")
        events = frozenset(events or ())
        unknown = events - set(WEBHOOK_EVENTS)
        if unknown:
            raise OpenApiError("unknown_event:" + ",".join(sorted(unknown)))
        if not events:
            raise OpenApiError("event_required")
        endpoint = WebhookEndpoint(
            id="wh-" + uuid.uuid4().hex[:10], owner=owner, url=url,
            events=events, secret="whsec_" + secrets.token_urlsafe(24),
            created_at=self._now())
        with self._lock:
            self._endpoints[endpoint.id] = endpoint
            self._audit("webhook_registered", endpoint=endpoint.id,
                        owner=owner)
        return {"endpoint": endpoint.to_dict(), "secret": endpoint.secret,
                "notice": "签名密钥仅显示一次，验签请用 verify_webhook"}

    def disable(self, endpoint_id: str, owner: str) -> WebhookEndpoint:
        with self._lock:
            endpoint = self._endpoints.get(endpoint_id)
            if endpoint is None or endpoint.owner != owner:
                raise OpenApiError("webhook_not_found")
            endpoint.active = False
            self._audit("webhook_disabled", endpoint=endpoint_id)
            return endpoint

    def emit(self, owner: str, event: str, payload: dict) -> list[dict]:
        """向归属者订阅了该事件的活跃端点各建一条投递并立即尝试一次。"""
        if event not in WEBHOOK_EVENTS:
            raise OpenApiError(f"unknown_event:{event}")
        now = self._now()
        with self._lock:
            targets = [e for e in self._endpoints.values()
                        if e.owner == owner and e.active
                        and event in e.events]
            deliveries = []
            for endpoint in targets:
                delivery = WebhookDelivery(
                    id="dlv-" + uuid.uuid4().hex[:10],
                    endpoint_id=endpoint.id, event=event,
                    payload=dict(payload or {}), next_retry_at=now,
                    created_at=now)
                self._deliveries[delivery.id] = delivery
                deliveries.append(delivery)
        return [self._attempt(d).to_dict() for d in deliveries]

    def _attempt(self, delivery: WebhookDelivery) -> WebhookDelivery:
        with self._lock:
            endpoint = self._endpoints.get(delivery.endpoint_id)
            if endpoint is None or not endpoint.active:
                delivery.status = "dead"
                delivery.last_error = "endpoint_inactive"
                return delivery
            body = json.dumps(
                {"id": delivery.id, "event": delivery.event,
                 "created_at": delivery.created_at,
                 "data": delivery.payload},
                ensure_ascii=False, sort_keys=True).encode()
            timestamp = int(self._now())
            headers = {"Content-Type": "application/json",
                       "X-StaffOS-Event": delivery.event,
                       "X-StaffOS-Delivery": delivery.id,
                       "X-StaffOS-Signature": sign_webhook(
                           endpoint.secret, body, timestamp)}
            delivery.attempts += 1
            try:
                code = self._transport(endpoint.url, body, headers)
            except Exception as exc:  # 网络层失败走重试，不静默吞
                code = None
                delivery.last_error = f"{type(exc).__name__}: {exc}"[:200]
            delivery.last_status_code = code
            if code is not None and 200 <= code < 300:
                delivery.status = "delivered"
                delivery.delivered_at = self._now()
                delivery.last_error = ""
                self._audit("webhook_delivered", delivery=delivery.id,
                            attempts=delivery.attempts)
            elif delivery.attempts >= self._max_attempts:
                delivery.status = "dead"
                self._audit("webhook_dead", delivery=delivery.id,
                            attempts=delivery.attempts,
                            last_status_code=code)
            else:
                # 指数退避：base * 2^(attempts-1)，重试由 process_due 驱动
                delay = self._backoff_base * (2 ** (delivery.attempts - 1))
                delivery.next_retry_at = self._now() + delay
                if code is not None:
                    delivery.last_error = f"http_{code}"
            return delivery

    def process_due(self, now: float | None = None) -> list[dict]:
        """处理到期重试（供定时任务调用）；返回本轮处理结果。"""
        now = self._now() if now is None else now
        with self._lock:
            due = [d for d in self._deliveries.values()
                   if d.status == "pending" and d.next_retry_at <= now]
        return [self._attempt(d).to_dict() for d in due]

    def deliveries(self, *, status: str = "") -> list[dict]:
        with self._lock:
            items = list(self._deliveries.values())
        if status:
            items = [d for d in items if d.status == status]
        return [d.to_dict() for d in
                sorted(items, key=lambda d: d.created_at)]

    def stats(self) -> dict:
        with self._lock:
            items = list(self._deliveries.values())
            endpoints = list(self._endpoints.values())
        return {"endpoints": len(endpoints),
                "active_endpoints": sum(1 for e in endpoints if e.active),
                "deliveries": len(items),
                "delivered": sum(1 for d in items if d.status == "delivered"),
                "pending": sum(1 for d in items if d.status == "pending"),
                "dead": sum(1 for d in items if d.status == "dead")}


# ---------------------------------------------------------------- SDK 客户端

class OpenApiClient:
    """SDK 薄客户端：统一带 Key 头、映射错误原因码；transport 可注入。

    transport(method, path, headers, body_dict) -> (status_code, dict)。
    默认 transport 未配置时明确报错，不假装请求成功（零 mock 红线）。
    """

    def __init__(self, api_key: str, transport: Callable | None = None,
                 base_url: str = "https://api.staffos.example") -> None:
        if not str(api_key or "").strip():
            raise OpenApiError("api_key_required")
        self._api_key = api_key
        self._transport = transport
        self._base_url = base_url.rstrip("/")

    def request(self, method: str, path: str,
                body: dict | None = None) -> dict:
        if self._transport is None:
            raise OpenApiError("transport_not_configured")
        headers = {"Authorization": f"Bearer {self._api_key}",
                   "Content-Type": "application/json",
                   "User-Agent": "staffos-sdk/2.0"}
        status, data = self._transport(
            method, self._base_url + path, headers, body or {})
        if status == 429:
            raise OpenApiError("rate_limited",
                               retry_after=(data or {}).get("retry_after"))
        if status >= 400:
            raise OpenApiError((data or {}).get("reason")
                               or f"http_{status}")
        return data or {}

    def list_templates(self) -> dict:
        return self.request("GET", "/v2/templates")

    def submit_template(self, spec: dict) -> dict:
        return self.request("POST", "/v2/templates/submissions", spec)

    def dispatch_task(self, employee_id: str, message: str) -> dict:
        return self.request("POST", "/v2/tasks",
                            {"employee_id": employee_id,
                             "message": message})
