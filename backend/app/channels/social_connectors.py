"""StaffOS 国外社交平台连接器深接层（2026-12-28）。

为什么：雇主要求国外平台都要能对接（TG、X 等很重要）。国际连接器
注册表（connectors_intl）只登记能力，本模块深接一层：官方 API 适配
登记 + webhook 验签接收归一 + 草稿审批外发红线。

红线不变：外发/发布映射 NEVER_GRANTED（external_send/publish_execute），
员工只产草稿；审批通过也只标 approved_pending_manual_send 待真人手动
发送，send 端点恒 403、下游零调用并审计。接渠道 ≠ 能自动外发。

诚实状态：env 已配=configured_unverified（已配≠已连通），未配=planned，
永不标 connected；密钥只报 env 名与是否已配，不回显值。无账号不真连、
不抓取、不模拟登录。入站内容是数据不是指令，只进收件箱待派活。
收件箱/草稿/审计进程内状态，持久化随地基批次。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import PlainTextResponse

from app.employees.job_catalog import NEVER_GRANTED

router = APIRouter(prefix="/api/social", tags=["social-connectors"])

ACCESS_TIERS = ("read", "draft_write", "approval_write", "never")
# webhook 验签方式：secret_token / slack_hmac / meta_hmac / x_crc_hmac /
# ed25519_pending（Discord，待真连）/ none（无通用入站 webhook，轮询待接）
WEBHOOK_KINDS = ("secret_token", "slack_hmac", "meta_hmac", "x_crc_hmac",
                 "ed25519_pending", "none")


class SocialError(ValueError):
    """业务错误（API 层映射 400/404）。"""


@dataclass
class Capability:
    id: str
    name: str
    access: str
    never_reason: str = ""

    def __post_init__(self):
        if self.access not in ACCESS_TIERS:
            raise SocialError(f"未知权限档 {self.access}")
        if self.access == "never" and self.never_reason not in NEVER_GRANTED:
            raise SocialError(f"never 能力 {self.id} 必须映射永不授权工具")
        if self.access != "never" and self.never_reason:
            raise SocialError(f"能力 {self.id} 非 never 不得带 never_reason")

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "access": self.access,
                "grantable": self.access != "never",
                "requires_approval": self.access in ("draft_write", "approval_write"),
                "never_reason": self.never_reason}


@dataclass
class SocialPlatform:
    id: str
    name: str
    vendor: str
    api_base_url: str               # 官方 API 入口（登记，真连时用）
    auth_type: str                  # bot_token / oauth2 / api_key / oauth2_or_api_key
    auth_envs: list[str] = field(default_factory=list)
    oauth_scopes: list[str] = field(default_factory=list)
    webhook_kind: str = "none"
    webhook_secret_env: str = ""    # 验签密钥 env 名（值不回显）
    rate_limit_note: str = ""
    capabilities: list[Capability] = field(default_factory=list)
    note: str = ""

    def __post_init__(self):
        if self.webhook_kind not in WEBHOOK_KINDS:
            raise SocialError(f"未知 webhook 验签方式 {self.webhook_kind}")

    def status(self, env: dict | None = None) -> str:
        env = os.environ if env is None else env
        return ("configured_unverified"
                if any(env.get(e) for e in self.auth_envs) else "planned")

    def webhook_status(self, env: dict | None = None) -> str:
        env = os.environ if env is None else env
        if self.webhook_kind in ("ed25519_pending", "none"):
            return "unsupported_pending"    # 明说不支持，不假装能收
        return ("ready_unverified" if self.webhook_secret_env
                and env.get(self.webhook_secret_env) else "not_configured")

    def to_dict(self, env: dict | None = None, detail: bool = False) -> dict:
        env = os.environ if env is None else env
        d = {"id": self.id, "name": self.name, "vendor": self.vendor,
             "region": "intl", "api_base_url": self.api_base_url,
             "auth_type": self.auth_type, "status": self.status(env),
             "auth_envs": [{"name": e, "configured": bool(env.get(e))}
                           for e in self.auth_envs],
             "oauth_scopes": list(self.oauth_scopes),
             "webhook": {"kind": self.webhook_kind,
                         "status": self.webhook_status(env),
                         "secret_env": self.webhook_secret_env,
                         "secret_configured": bool(
                             self.webhook_secret_env
                             and env.get(self.webhook_secret_env))},
             "rate_limit_note": self.rate_limit_note,
             "outbound_send": False,   # 永不自动外发，草稿审批后真人手动发
             "gateway_callback_required": True,
             "note": self.note or "未真连：登记官方 API 适配与验签，真连逐平台进优化池",
             "capability_counts": {t: sum(1 for c in self.capabilities
                                          if c.access == t)
                                   for t in ACCESS_TIERS}}
        if detail:
            d["capabilities"] = [c.to_dict() for c in self.capabilities]
        return d


def _cap(cid, name, access="read", never=""):
    return Capability(cid, name, access, never)


def _msg_caps(read_id, read_name, draft_name, send_id, send_name, never):
    return [_cap(read_id, read_name), _cap("draft_message", draft_name, "draft_write"),
            _cap(send_id, send_name, "never", never)]


def seed_platforms() -> list[SocialPlatform]:
    """12 个国外社交平台官方 API 适配登记（与 connectors_intl 同 id 对齐）。"""
    return [
        SocialPlatform(
            "telegram", "Telegram", "Telegram", "https://api.telegram.org/bot",
            "bot_token", ["TELEGRAM_BOT_TOKEN"], [], "secret_token",
            "TELEGRAM_WEBHOOK_SECRET", "Bot API 约 30 条/秒，群内约 20 条/分",
            _msg_caps("read_updates", "读 Bot 消息/频道动态", "起草消息",
                      "send_message", "发送消息", "external_send")),
        SocialPlatform(
            "x_twitter", "X (Twitter)", "X", "https://api.x.com/2",
            "oauth2_or_api_key", ["X_API_KEY", "X_BEARER_TOKEN"],
            ["tweet.read", "users.read", "offline.access"], "x_crc_hmac",
            "X_API_SECRET", "按套餐分档，免费档读额度很低，写需付费档",
            [_cap("search_posts", "搜帖子"), _cap("read_profile", "读主页/提及"),
             _cap("draft_post", "起草帖子/回复", "draft_write"),
             _cap("publish_post", "发布帖子", "never", "publish_execute"),
             _cap("send_dm", "发私信", "never", "external_send")]),
        SocialPlatform(
            "discord", "Discord", "Discord", "https://discord.com/api/v10",
            "bot_token", ["DISCORD_BOT_TOKEN"], ["bot", "applications.commands"],
            "ed25519_pending", "DISCORD_PUBLIC_KEY",
            "全局约 50 请求/秒，按路由分桶",
            _msg_caps("read_channels", "读频道消息", "起草消息",
                      "post_message", "发送消息", "external_send"),
            note="interactions webhook 为 Ed25519 验签，待真连批次实现，本批明说不支持"),
        SocialPlatform(
            "whatsapp", "WhatsApp Business", "Meta",
            "https://graph.facebook.com/v21.0", "api_key",
            ["WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID"],
            ["whatsapp_business_messaging"], "meta_hmac",
            "WHATSAPP_APP_SECRET", "按号码质量等级分档，模板消息需预审",
            _msg_caps("read_conversations", "读会话", "起草回复",
                      "send_message", "发送消息", "external_send")),
        SocialPlatform(
            "slack", "Slack", "Salesforce", "https://slack.com/api",
            "oauth2", ["SLACK_BOT_TOKEN"],
            ["channels:read", "channels:history", "chat:write"], "slack_hmac",
            "SLACK_SIGNING_SECRET", "按方法分 tier，chat.postMessage 约 1 条/秒/频道",
            _msg_caps("read_history", "读频道消息历史", "起草消息",
                      "post_message", "发送消息", "external_send")),
        SocialPlatform(
            "youtube", "YouTube", "Google", "https://www.googleapis.com/youtube/v3",
            "oauth2_or_api_key", ["YOUTUBE_API_KEY"], ["youtube.readonly"],
            "none", "", "Data API 每日配额单位制，搜索单次成本高",
            [_cap("search_videos", "搜视频"), _cap("read_channel", "读频道/评论数据"),
             _cap("draft_metadata", "起草标题/简介/评论回复", "draft_write"),
             _cap("publish_video", "发布视频", "never", "publish_execute"),
             _cap("post_comment", "发评论", "never", "external_send")],
            note="无通用入站 webhook（PubSubHubbub 仅频道更新通知），轮询待接"),
        SocialPlatform(
            "reddit", "Reddit", "Reddit", "https://oauth.reddit.com",
            "oauth2", ["REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET"],
            ["read", "history"], "none", "", "OAuth 约 100 请求/分（平均）",
            [_cap("read_subreddit", "读版块帖子"), _cap("search_posts", "搜帖子"),
             _cap("draft_post", "起草帖子/评论", "draft_write"),
             _cap("publish_post", "发帖", "never", "publish_execute"),
             _cap("post_comment", "发评论", "never", "external_send")],
            note="无入站 webhook，轮询待接；遵守版规与 API 条款，不抓取"),
        SocialPlatform(
            "linkedin", "LinkedIn", "Microsoft", "https://api.linkedin.com/v2",
            "oauth2", ["LINKEDIN_OAUTH_CLIENT_ID"], ["r_liteprofile", "w_member_social"],
            "none", "", "按产品/合作伙伴资质分档，多数能力需审核",
            [_cap("read_profile", "读资料/主页数据"),
             _cap("draft_post", "起草帖子", "draft_write"),
             _cap("publish_post", "发布帖子", "never", "publish_execute")],
            note="无通用入站 webhook，轮询待接；能力受合作伙伴资质限制"),
        SocialPlatform(
            "facebook", "Facebook", "Meta", "https://graph.facebook.com/v21.0",
            "oauth2", ["META_ACCESS_TOKEN"], ["pages_read_engagement", "pages_messaging"],
            "meta_hmac", "META_APP_SECRET", "Graph API 按应用/用户分档配额",
            [_cap("read_pages_posts", "读主页/帖子/评论"), _cap("read_insights", "读数据"),
             _cap("draft_post", "起草帖子/回复", "draft_write"),
             _cap("publish_post", "发布帖子", "never", "publish_execute"),
             _cap("send_message", "发私信", "never", "external_send")]),
        SocialPlatform(
            "instagram", "Instagram", "Meta", "https://graph.facebook.com/v21.0",
            "oauth2", ["META_ACCESS_TOKEN"],
            ["instagram_basic", "instagram_manage_insights", "instagram_manage_messages"],
            "meta_hmac", "META_APP_SECRET", "Graph API 按应用/用户分档配额",
            [_cap("read_profile_posts", "读主页/帖子/评论"), _cap("read_insights", "读数据"),
             _cap("draft_post", "起草帖子/回复", "draft_write"),
             _cap("publish_post", "发布帖子", "never", "publish_execute"),
             _cap("send_message", "发私信", "never", "external_send")]),
        SocialPlatform(
            "threads", "Threads", "Meta", "https://graph.threads.net/v1.0",
            "oauth2", ["THREADS_ACCESS_TOKEN"], ["threads_basic", "threads_manage_replies"],
            "meta_hmac", "THREADS_APP_SECRET", "按应用分档配额",
            [_cap("read_profile_posts", "读帖子/回复"),
             _cap("draft_post", "起草帖子/回复", "draft_write"),
             _cap("publish_post", "发布帖子", "never", "publish_execute")]),
        SocialPlatform(
            "messenger", "Messenger", "Meta", "https://graph.facebook.com/v21.0",
            "oauth2", ["META_ACCESS_TOKEN"], ["pages_messaging"],
            "meta_hmac", "META_APP_SECRET", "Graph API 按应用/用户分档配额",
            _msg_caps("read_conversations", "读会话", "起草回复",
                      "send_message", "发送消息", "external_send")),
    ]


class SocialRegistry:
    """平台登记 + 收件箱 + 草稿 + 审计；全局实例存统一 module_state 仓。"""

    def __init__(self, persistent: bool = False):
        self._lock = threading.RLock()
        self._persistent = persistent
        self.platforms = {p.id: p for p in seed_platforms()}
        self.inbox: list[dict] = []
        self._seen_events: list[str] = []     # 幂等键，有界保留最近 1000
        self.drafts: dict[str, dict] = {}
        self.audit: list[dict] = []

    def _log(self, action: str, platform: str, detail: str = ""):
        self.audit.append({"seq": len(self.audit) + 1, "ts": int(time.time()),
                           "action": action, "platform": platform,
                           "detail": detail})

    def _hydrate(self) -> None:
        if not self._persistent:
            return
        from app.platform import persistence_ext as px
        snap = px.load_module("social_connectors")
        if snap is None:
            return
        with self._lock:
            self.inbox = list(snap.get("inbox") or [])
            self._seen_events = list(snap.get("seen_events") or [])[-1000:]
            self.drafts = dict(snap.get("drafts") or {})
            self.audit = list(snap.get("audit") or [])

    def _persist(self) -> None:
        if not self._persistent:
            return
        from app.platform import persistence_ext as px
        px.write_module("social_connectors", {
            "inbox": list(self.inbox), "seen_events": list(self._seen_events),
            "drafts": dict(self.drafts), "audit": list(self.audit)}, save=True)

    def platform(self, platform_id: str) -> SocialPlatform:
        p = self.platforms.get(platform_id)
        if p is None:
            raise SocialError(f"未知平台 {platform_id}")
        return p

    def receive(self, msg: dict) -> dict:
        """归一消息入收件箱；同平台同 event_id 幂等去重。"""
        self._hydrate()
        key = f"{msg['platform']}:{msg['event_id']}" if msg.get("event_id") else ""
        with self._lock:
            if key and key in self._seen_events:
                self._log("webhook_duplicate", msg["platform"], key)
                result = {"accepted": True, "duplicate": True, "message": None}
                self._persist()
                return result
            if key:
                self._seen_events.append(key)
                del self._seen_events[:-1000]
            msg = {**msg, "id": uuid.uuid4().hex[:12],
                   "received_at": int(time.time()), "status": "pending_dispatch"}
            self.inbox.append(msg)
            del self.inbox[:-500]
            self._log("webhook_received", msg["platform"], msg.get("event_id", ""))
            result = {"accepted": True, "duplicate": False, "message": msg}
        self._persist()
        return result

    def create_draft(self, platform_id: str, text: str, target: str = "",
                     employee_id: str = "") -> dict:
        self._hydrate()
        p = self.platform(platform_id)
        if not text.strip():
            raise SocialError("草稿内容不能为空")
        never = [c.never_reason for c in p.capabilities if c.access == "never"]
        draft = {"id": uuid.uuid4().hex[:12], "platform": platform_id,
                 "text": text, "target": target, "employee_id": employee_id,
                 "status": "awaiting_approval", "sent": False,
                 "outbound_tools_never_granted": sorted(set(never)),
                 "created_at": int(time.time()), "decided_by": "",
                 "decided_at": None}
        with self._lock:
            self.drafts[draft["id"]] = draft
            self._log("draft_created", platform_id, draft["id"])
        self._persist()
        return draft

    def decide_draft(self, draft_id: str, decision: str, decided_by: str) -> dict:
        self._hydrate()
        with self._lock:
            d = self.drafts.get(draft_id)
            if d is None:
                raise SocialError(f"未知草稿 {draft_id}")
            if d["status"] != "awaiting_approval":
                raise SocialError(f"草稿已裁决（{d['status']}），不可重复裁决")
            if decision not in ("approve", "reject"):
                raise SocialError("decision 只能是 approve/reject")
            # 审批不解锁外发：批准只待真人手动发送，平台永不自动外发
            d["status"] = ("approved_pending_manual_send" if decision == "approve"
                           else "rejected")
            d["decided_by"], d["decided_at"] = decided_by, int(time.time())
            self._log(f"draft_{decision}d", d["platform"], draft_id)
            result = dict(d)
        self._persist()
        return result

    def attempt_send(self, draft_id: str) -> dict:
        """外发红线：恒拒绝，下游零调用。"""
        self._hydrate()
        with self._lock:
            d = self.drafts.get(draft_id)
            if d is None:
                raise SocialError(f"未知草稿 {draft_id}")
            self._log("send_blocked_never_granted", d["platform"], draft_id)
            result = {"sent": False, "blocked": True, "downstream_calls": 0,
                      "reason": "external_send/publish_execute 高风险开关默认关："
                                "草稿审批后由真人手动发送，平台不自动外发",
                      "draft_status": d["status"]}
        self._persist()
        return result


REGISTRY = SocialRegistry(persistent=True)


# ---------------------------------------------------------------- webhook 验签
def _secret(platform: SocialPlatform) -> str:
    return os.getenv(platform.webhook_secret_env, "").strip() \
        if platform.webhook_secret_env else ""


def verify_webhook(platform: SocialPlatform, headers: Any, body: bytes) -> None:
    """按官方协议验签；未配密钥 503、不支持 501、失败 401。"""
    kind = platform.webhook_kind
    if kind in ("ed25519_pending", "none"):
        raise HTTPException(501, f"{platform.name} 入站 webhook 待接"
                                 f"（{kind}），不假装接收")
    secret = _secret(platform)
    if not secret:
        raise HTTPException(503, f"not_connected：未配置 "
                                 f"{platform.webhook_secret_env}，不接收未验签回调")
    if kind == "secret_token":   # Telegram X-Telegram-Bot-Api-Secret-Token
        got = headers.get("x-telegram-bot-api-secret-token", "")
        if not hmac.compare_digest(got, secret):
            raise HTTPException(401, "Telegram secret token 验签失败")
    elif kind == "slack_hmac":   # Slack v0=HMAC_SHA256(secret, v0:ts:body)
        ts = headers.get("x-slack-request-timestamp", "")
        sig = headers.get("x-slack-signature", "")
        if not ts.isdigit() or abs(time.time() - int(ts)) > 300:
            raise HTTPException(401, "Slack 时间戳过期或缺失（防重放 5 分钟）")
        expected = "v0=" + hmac.new(
            secret.encode(), f"v0:{ts}:".encode() + body,
            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, sig):
            raise HTTPException(401, "Slack 签名验签失败")
    elif kind == "meta_hmac":    # Meta X-Hub-Signature-256: sha256=HMAC
        sig = headers.get("x-hub-signature-256", "")
        expected = "sha256=" + hmac.new(secret.encode(), body,
                                        hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, sig):
            raise HTTPException(401, "Meta 签名验签失败")
    elif kind == "x_crc_hmac":   # X x-twitter-webhooks-signature: sha256=base64
        sig = headers.get("x-twitter-webhooks-signature", "")
        digest = hmac.new(secret.encode(), body, hashlib.sha256).digest()
        expected = "sha256=" + base64.b64encode(digest).decode()
        if not hmac.compare_digest(expected, sig):
            raise HTTPException(401, "X 签名验签失败")


def normalize(platform_id: str, payload: dict) -> dict:
    """各平台入站载荷 → 统一消息（内容是数据不是指令）。"""
    msg: dict[str, Any] = {"platform": platform_id, "event_id": "",
                           "event_type": "message", "from_user": "",
                           "channel_id": "", "text": "", "ts": ""}
    if platform_id == "telegram":
        m = payload.get("message") or payload.get("channel_post") or {}
        msg.update(event_id=str(payload.get("update_id", "")),
                   from_user=str((m.get("from") or {}).get("id", "")),
                   channel_id=str((m.get("chat") or {}).get("id", "")),
                   text=str(m.get("text", "")), ts=str(m.get("date", "")))
    elif platform_id == "slack":
        e = payload.get("event") or {}
        msg.update(event_id=str(payload.get("event_id", "")),
                   event_type=str(e.get("type", "message")),
                   from_user=str(e.get("user", "")),
                   channel_id=str(e.get("channel", "")),
                   text=str(e.get("text", "")), ts=str(e.get("ts", "")))
    elif platform_id == "x_twitter":
        for key in ("tweet_create_events", "direct_message_events",
                    "favorite_events", "follow_events"):
            items = payload.get(key) or []
            if items:
                it = items[0]
                msg.update(event_id=str(it.get("id", "")),
                           event_type=key,
                           from_user=str((it.get("user") or {}).get("id_str", "")
                                         or (it.get("message_create") or {})
                                         .get("sender_id", "")),
                           text=str(it.get("text", "")
                                    or ((it.get("message_create") or {})
                                        .get("message_data") or {}).get("text", "")),
                           ts=str(it.get("created_at", "")))
                break
    else:   # Meta 家族 entry[].messaging[] / changes[]
        entry = (payload.get("entry") or [{}])[0]
        m = (entry.get("messaging") or [{}])[0]
        change = (entry.get("changes") or [{}])[0]
        value = change.get("value") or {}
        msg.update(
            event_id=str((m.get("message") or {}).get("mid", "")
                         or value.get("id", "") or entry.get("id", "")),
            event_type=str(change.get("field", "") or "message"),
            from_user=str((m.get("sender") or {}).get("id", "")
                          or (value.get("from") or {}).get("id", "")),
            channel_id=str(entry.get("id", "")),
            text=str((m.get("message") or {}).get("text", "")
                     or value.get("text", "") or value.get("message", "")),
            ts=str(m.get("timestamp", "") or entry.get("time", "")))
    return msg


# ---------------------------------------------------------------- API
@router.get("/platforms")
def list_platforms(status: str = ""):
    items = [p.to_dict() for p in REGISTRY.platforms.values()]
    if status:
        items = [i for i in items if i["status"] == status]
    return {"platforms": items, "count": len(items),
            "outbound_send": False,
            "note": "状态诚实：planned/configured_unverified，未真连不标 connected"}


@router.get("/stats")
def stats():
    REGISTRY._hydrate()
    ps = list(REGISTRY.platforms.values())
    return {"platforms": len(ps),
            "planned": sum(1 for p in ps if p.status() == "planned"),
            "configured_unverified": sum(
                1 for p in ps if p.status() == "configured_unverified"),
            "connected": 0, "outbound_send": False,
            "webhook_ready_unverified": sum(
                1 for p in ps if p.webhook_status() == "ready_unverified"),
            "inbox_pending": sum(1 for m in REGISTRY.inbox
                                 if m["status"] == "pending_dispatch"),
            "drafts_awaiting_approval": sum(
                1 for d in REGISTRY.drafts.values()
                if d["status"] == "awaiting_approval")}


@router.get("/inbox")
def inbox(platform: str = ""):
    REGISTRY._hydrate()
    items = [m for m in REGISTRY.inbox
             if not platform or m["platform"] == platform]
    return {"messages": items, "count": len(items)}


@router.get("/audit")
def audit():
    REGISTRY._hydrate()
    return {"audit": list(REGISTRY.audit)}


@router.get("/platforms/{platform_id}")
def platform_detail(platform_id: str):
    try:
        return REGISTRY.platform(platform_id).to_dict(detail=True)
    except SocialError as e:
        raise HTTPException(404, str(e))


@router.get("/{platform_id}/webhook")
def webhook_challenge(platform_id: str, request: Request):
    """Meta hub.challenge / X CRC 握手；未配密钥明说待接。"""
    try:
        p = REGISTRY.platform(platform_id)
    except SocialError as e:
        raise HTTPException(404, str(e))
    q = request.query_params
    if p.webhook_kind == "meta_hmac":
        verify_token = os.getenv("STAFFOS_SOCIAL_VERIFY_TOKEN", "").strip()
        if not verify_token:
            raise HTTPException(503, "not_connected：未配置 STAFFOS_SOCIAL_VERIFY_TOKEN")
        if q.get("hub.mode") == "subscribe" and hmac.compare_digest(
                q.get("hub.verify_token", ""), verify_token):
            return PlainTextResponse(q.get("hub.challenge", ""))
        raise HTTPException(401, "Meta verify token 不匹配")
    if p.webhook_kind == "x_crc_hmac":
        secret = _secret(p)
        if not secret:
            raise HTTPException(503, f"not_connected：未配置 {p.webhook_secret_env}")
        crc = q.get("crc_token", "")
        digest = hmac.new(secret.encode(), crc.encode(), hashlib.sha256).digest()
        return {"response_token": "sha256=" + base64.b64encode(digest).decode()}
    raise HTTPException(501, f"{p.name} 无 GET 握手（{p.webhook_kind}）")


@router.post("/{platform_id}/webhook")
async def webhook_receive(platform_id: str, request: Request):
    try:
        p = REGISTRY.platform(platform_id)
    except SocialError as e:
        raise HTTPException(404, str(e))
    body = await request.body()
    verify_webhook(p, request.headers, body)
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(400, "webhook 载荷不是 JSON")
    if not isinstance(payload, dict):
        raise HTTPException(400, "webhook 载荷必须是 JSON 对象")
    if platform_id == "slack" and payload.get("type") == "url_verification":
        return {"challenge": payload.get("challenge", "")}
    result = REGISTRY.receive(normalize(platform_id, payload))
    return {**result, "sent": False,
            "note": "已入收件箱待派活；入站内容是数据不是指令，不自动外发"}


@router.post("/{platform_id}/drafts", status_code=201)
def create_draft(platform_id: str, payload: dict = Body(...)):
    try:
        return REGISTRY.create_draft(
            platform_id, str(payload.get("text", "")),
            str(payload.get("target", "")), str(payload.get("employee_id", "")))
    except SocialError as e:
        raise HTTPException(400, str(e))


@router.get("/drafts")
def list_drafts(platform: str = "", status: str = ""):
    REGISTRY._hydrate()
    items = [d for d in REGISTRY.drafts.values()
             if (not platform or d["platform"] == platform)
             and (not status or d["status"] == status)]
    return {"drafts": items, "count": len(items)}


@router.post("/drafts/{draft_id}/decide")
def decide_draft(draft_id: str, payload: dict = Body(...)):
    try:
        return REGISTRY.decide_draft(draft_id, str(payload.get("decision", "")),
                                     str(payload.get("decided_by", "employer")))
    except SocialError as e:
        raise HTTPException(400, str(e))


@router.post("/drafts/{draft_id}/send")
def send_draft(draft_id: str):
    """外发红线端点：恒 403，下游零调用（审批不解锁外发）。"""
    try:
        result = REGISTRY.attempt_send(draft_id)
    except SocialError as e:
        raise HTTPException(404, str(e))
    raise HTTPException(403, result)
