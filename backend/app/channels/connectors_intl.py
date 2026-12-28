"""StaffOS 国际连接器注册表（连接器1国际，2026-12-28）。

为什么：雇主要求连接器对齐 Muse 上面所有的对接功能（国内连接器
另批并行）。数字员工要干活必须对接邮件/日历/文档/代码/电商/支付/
出行等外部系统；本模块先把每个连接器的能力、权限分档、认证方式与
诚实状态登记成注册表，真连适配逐个走官方 API/MCP 进优化池。

权限四档（治理不变，执行仍回调能力授予网关）：
- read 只读可授予；draft_write 只产草稿、生效需审批；
- approval_write 写外部系统，每次执行须逐项审批；
- never 映射 NEVER_GRANTED（外发/动钱/发布/改价/退款/入账/自由 SQL），
  任何员工、任何组合不可授予。

诚实状态：env 已配=configured_unverified（已配≠已连通），未配=planned，
本批无任何真连，永不标 connected；密钥只报 env 名与是否已配，不回显值。
进程内状态（自定义登记/审计），持久化随地基批次。
"""
from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, Body, HTTPException

from app.employees.job_catalog import NEVER_GRANTED

CATEGORIES = ("mail", "calendar", "docs_storage", "dev", "communication",
              "commerce", "finance", "media", "travel", "food_delivery",
              "health", "location", "social", "security", "network", "work")
ACCESS_TIERS = ("read", "draft_write", "approval_write", "never")
RISKS = ("low", "medium", "high", "critical")
AUTH_TYPES = ("oauth2", "api_key", "oauth2_or_api_key", "device_sync", "none")
_SLUG = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_FORBIDDEN = frozenset({"bypass_gateway", "disable_approval", "auto_send",
                        "money_execute", "grant_self", "disable_audit", "*"})


class ConnectorError(ValueError):
    """注册表业务错误（API 层映射 400/404）。"""


@dataclass
class Capability:
    id: str
    name: str
    access: str                     # read/draft_write/approval_write/never
    risk: str = "low"
    never_reason: str = ""          # access=never 时映射的 NEVER_GRANTED 工具

    def __post_init__(self):
        if self.access not in ACCESS_TIERS:
            raise ConnectorError(f"未知权限档 {self.access}")
        if self.access == "never" and self.never_reason not in NEVER_GRANTED:
            raise ConnectorError(f"never 能力 {self.id} 必须映射永不授权工具")
        if self.access != "never" and self.never_reason:
            raise ConnectorError(f"能力 {self.id} 非 never 不得带 never_reason")

    @property
    def grantable(self) -> bool:
        return self.access != "never"

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "access": self.access,
                "risk": self.risk, "grantable": self.grantable,
                "requires_approval": self.access in ("draft_write", "approval_write"),
                "never_reason": self.never_reason}


@dataclass
class Connector:
    id: str
    name: str
    vendor: str
    category: str
    auth_type: str = "oauth2"
    auth_envs: list[str] = field(default_factory=list)
    oauth_scopes: list[str] = field(default_factory=list)
    capabilities: list[Capability] = field(default_factory=list)
    region: str = "intl"
    custom: bool = False
    note: str = ""

    def status(self, env: dict | None = None) -> str:
        env = os.environ if env is None else env
        return ("configured_unverified"
                if any(env.get(e) for e in self.auth_envs) else "planned")

    def to_dict(self, env: dict | None = None, detail: bool = False) -> dict:
        env = os.environ if env is None else env
        d = {"id": self.id, "name": self.name, "vendor": self.vendor,
             "category": self.category, "region": self.region,
             "auth_type": self.auth_type, "status": self.status(env),
             "auth_envs": [{"name": e, "configured": bool(env.get(e))}
                           for e in self.auth_envs],
             "oauth_scopes": list(self.oauth_scopes),
             "gateway_callback_required": True, "custom": self.custom,
             "note": self.note or "未真连：登记能力与权限，真连走官方 API/MCP 进优化池",
             "capability_counts": {t: sum(1 for c in self.capabilities
                                          if c.access == t)
                                   for t in ACCESS_TIERS}}
        if detail:
            d["capabilities"] = [c.to_dict() for c in self.capabilities]
        return d


def _cap(cid, name, access="read", risk="low", never=""):
    return Capability(cid, name, access, risk, never)


def _c(cid, name, vendor, cat, auth, envs, scopes, caps):
    return Connector(cid, name, vendor, cat, auth, envs, scopes, caps)


def seed_connectors() -> list[Connector]:
    """国际连接器种子：对齐 Muse 连接器覆盖面 + 常见国际 SaaS。"""
    R, D, A, N = "read", "draft_write", "approval_write", "never"
    return [
        _c("gmail", "Gmail", "Google", "mail", "oauth2",
           ["GOOGLE_OAUTH_CLIENT_ID", "GMAIL_REFRESH_TOKEN"],
           ["gmail.readonly", "gmail.compose"],
           [_cap("search_messages", "搜索邮件"), _cap("read_message", "读邮件"),
            _cap("count_messages", "统计邮件"), _cap("draft_create", "写邮件草稿", D),
            _cap("label_modify", "改标签/归档", A, "medium"),
            _cap("send_message", "发送邮件", N, "critical", "external_send")]),
        _c("outlook_mail", "Outlook Mail", "Microsoft", "mail", "oauth2",
           ["MICROSOFT_OAUTH_CLIENT_ID", "OUTLOOK_REFRESH_TOKEN"],
           ["Mail.Read", "Mail.ReadWrite"],
           [_cap("search_messages", "搜索邮件"), _cap("read_message", "读邮件"),
            _cap("draft_create", "写邮件草稿", D),
            _cap("move_message", "移动/删除邮件", A, "medium"),
            _cap("send_message", "发送邮件", N, "critical", "external_send")]),
        _c("google_calendar", "Google Calendar", "Google", "calendar", "oauth2",
           ["GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_CALENDAR_REFRESH_TOKEN"],
           ["calendar.readonly", "calendar.events"],
           [_cap("list_calendars", "列日历"), _cap("list_events", "查日程/忙闲"),
            _cap("event_create", "建日程", A, "medium"),
            _cap("event_update", "改/删日程", A, "medium"),
            _cap("invite_send", "发邀请给外部人", N, "high", "external_send")]),
        _c("google_drive", "Google Drive", "Google", "docs_storage", "oauth2",
           ["GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_DRIVE_REFRESH_TOKEN"],
           ["drive.readonly", "drive.file"],
           [_cap("search_files", "搜索文件"), _cap("read_file", "读文件"),
            _cap("upload_file", "上传文件", A, "medium"),
            _cap("share_file", "共享给外部人", N, "high", "external_send")]),
        _c("google_docs", "Google Docs", "Google", "docs_storage", "oauth2",
           ["GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_DOCS_REFRESH_TOKEN"],
           ["documents.readonly", "documents"],
           [_cap("search_docs", "搜索文档"), _cap("read_doc", "读文档"),
            _cap("draft_doc", "起草文档", D),
            _cap("edit_doc", "编辑已有文档", A, "medium")]),
        _c("notion", "Notion", "Notion", "docs_storage", "api_key",
           ["NOTION_API_KEY"], [],
           [_cap("search_pages", "搜索页面"), _cap("read_page", "读页面/块"),
            _cap("draft_page", "起草页面", D),
            _cap("update_page", "更新页面", A, "medium")]),
        _c("dropbox", "Dropbox", "Dropbox", "docs_storage", "oauth2",
           ["DROPBOX_ACCESS_TOKEN"], ["files.metadata.read", "files.content.read"],
           [_cap("search_files", "搜索文件"), _cap("read_file", "读文件"),
            _cap("upload_file", "上传文件", A, "medium"),
            _cap("share_link", "生成外部分享链接", N, "high", "external_send")]),
        _c("github", "GitHub", "GitHub", "dev", "oauth2_or_api_key",
           ["GITHUB_TOKEN"], ["repo", "read:org"],
           [_cap("search_repos", "搜仓库/代码"), _cap("read_issue_pr", "读 Issue/PR"),
            _cap("draft_issue", "起草 Issue", D),
            _cap("create_issue_pr", "建 Issue/PR", A, "medium"),
            _cap("merge_pr", "合并 PR", A, "high"),
            _cap("push_code", "推送代码", A, "high"),
            _cap("delete_repo", "删仓库/改可见性", N, "critical", "publish_execute")]),
        _c("jira", "Jira", "Atlassian", "dev", "oauth2_or_api_key",
           ["JIRA_API_TOKEN"], ["read:jira-work", "write:jira-work"],
           [_cap("search_issues", "搜工单"), _cap("read_issue", "读工单"),
            _cap("draft_issue", "起草工单", D),
            _cap("transition_issue", "流转/评论工单", A, "medium")]),
        _c("linear", "Linear", "Linear", "dev", "api_key",
           ["LINEAR_API_KEY"], [],
           [_cap("search_issues", "搜 Issue"), _cap("read_issue", "读 Issue"),
            _cap("draft_issue", "起草 Issue", D),
            _cap("update_issue", "更新 Issue 状态", A, "medium")]),
        _c("figma", "Figma", "Figma", "dev", "oauth2_or_api_key",
           ["FIGMA_ACCESS_TOKEN"], ["file_read"],
           [_cap("read_file", "读设计稿"), _cap("read_comments", "读评论"),
            _cap("draft_comment", "起草评论", D)]),
        _c("slack", "Slack", "Salesforce", "communication", "oauth2",
           ["SLACK_BOT_TOKEN"], ["channels:read", "channels:history", "chat:write"],
           [_cap("list_channels", "列频道"), _cap("read_history", "读消息历史"),
            _cap("draft_message", "起草消息", D),
            _cap("post_message", "发送消息", N, "critical", "external_send")]),
        _c("discord", "Discord", "Discord", "communication", "api_key",
           ["DISCORD_BOT_TOKEN"], [],
           [_cap("read_channels", "读频道消息"), _cap("draft_message", "起草消息", D),
            _cap("post_message", "发送消息", N, "critical", "external_send")]),
        _c("telegram", "Telegram", "Telegram", "communication", "api_key",
           ["TELEGRAM_BOT_TOKEN"], [],
           [_cap("read_updates", "读 Bot 消息"), _cap("draft_message", "起草消息", D),
            _cap("send_message", "发送消息", N, "critical", "external_send")]),
        _c("whatsapp", "WhatsApp Business", "Meta", "communication", "api_key",
           ["WHATSAPP_ACCESS_TOKEN"], [],
           [_cap("read_conversations", "读会话"), _cap("draft_reply", "起草回复", D),
            _cap("send_message", "发送消息", N, "critical", "external_send")]),
        _c("zoom", "Zoom", "Zoom", "communication", "oauth2",
           ["ZOOM_OAUTH_CLIENT_ID"], ["meeting:read", "meeting:write"],
           [_cap("list_meetings", "查会议"), _cap("read_transcript", "读转写"),
            _cap("schedule_meeting", "约会议", A, "medium")]),
        _c("shopify", "Shopify", "Shopify", "commerce", "oauth2_or_api_key",
           ["SHOPIFY_ACCESS_TOKEN"], ["read_products", "read_orders"],
           [_cap("read_products", "查商品"), _cap("read_orders", "查订单"),
            _cap("draft_product", "起草商品", D),
            _cap("publish_product", "上架商品", N, "critical", "publish_execute"),
            _cap("price_change", "改价", N, "critical", "price_change"),
            _cap("refund_execute", "退款", N, "critical", "refund_execute")]),
        _c("stripe", "Stripe", "Stripe", "finance", "api_key",
           ["STRIPE_SECRET_KEY"], [],
           [_cap("read_customers", "查客户"), _cap("read_payments", "查收款/发票"),
            _cap("draft_invoice", "起草发票", D),
            _cap("payment_execute", "发起收款/付款", N, "critical", "payment_execute"),
            _cap("refund_execute", "退款", N, "critical", "refund_execute")]),
        _c("plaid", "Plaid 银行数据", "Plaid", "finance", "api_key",
           ["PLAID_CLIENT_ID", "PLAID_SECRET"], [],
           [_cap("read_balances", "查余额"), _cap("read_transactions", "查流水"),
            _cap("read_liabilities", "查负债"),
            _cap("payment_execute", "发起转账", N, "critical", "payment_execute")]),
        _c("salesforce", "Salesforce", "Salesforce", "work", "oauth2",
           ["SALESFORCE_OAUTH_CLIENT_ID"], ["api", "refresh_token"],
           [_cap("search_records", "搜客户/商机"), _cap("read_record", "读记录"),
            _cap("draft_note", "起草跟进记录", D),
            _cap("update_record", "更新记录", A, "medium"),
            _cap("sql_execute", "自由 SOQL 写操作", N, "critical", "sql_execute")]),
        _c("hubspot", "HubSpot", "HubSpot", "work", "oauth2_or_api_key",
           ["HUBSPOT_ACCESS_TOKEN"], ["crm.objects.contacts.read"],
           [_cap("search_contacts", "搜联系人"), _cap("read_deals", "查商机"),
            _cap("draft_note", "起草跟进", D),
            _cap("update_contact", "更新联系人", A, "medium")]),
        _c("zendesk", "Zendesk", "Zendesk", "work", "api_key",
           ["ZENDESK_API_TOKEN"], [],
           [_cap("search_tickets", "搜工单"), _cap("read_ticket", "读工单"),
            _cap("draft_reply", "起草回复", D),
            _cap("send_reply", "发送回复", N, "critical", "external_send")]),
        _c("airtable", "Airtable", "Airtable", "work", "api_key",
           ["AIRTABLE_API_KEY"], [],
           [_cap("list_records", "查记录"), _cap("draft_record", "起草记录", D),
            _cap("update_record", "写记录", A, "medium")]),
        _c("spotify", "Spotify", "Spotify", "media", "oauth2",
           ["SPOTIFY_CLIENT_ID"], ["user-library-read", "playlist-modify-private"],
           [_cap("search_music", "搜音乐"), _cap("read_library", "读曲库/歌单"),
            _cap("create_playlist", "建歌单", A, "low"),
            _cap("playback_control", "控制播放", A, "low")]),
        _c("youtube", "YouTube", "Google", "media", "oauth2_or_api_key",
           ["YOUTUBE_API_KEY"], ["youtube.readonly"],
           [_cap("search_videos", "搜视频"), _cap("read_channel", "读频道数据"),
            _cap("draft_metadata", "起草标题/简介", D),
            _cap("publish_video", "发布视频", N, "critical", "publish_execute")]),
        _c("places", "Places 地点", "Google", "location", "api_key",
           ["GOOGLE_PLACES_API_KEY"], [],
           [_cap("search_places", "搜地点"), _cap("place_details", "地点详情/营业时间"),
            _cap("geocode", "地址与坐标互转")]),
        _c("flightaware", "FlightAware 航班", "FlightAware", "travel", "api_key",
           ["FLIGHTAWARE_API_KEY"], [],
           [_cap("flight_status", "查航班状态"), _cap("airport_activity", "查机场动态")]),
        _c("duffel", "Duffel 机票酒店", "Duffel", "travel", "api_key",
           ["DUFFEL_API_KEY"], [],
           [_cap("search_flights", "搜机票"), _cap("search_stays", "搜酒店"),
            _cap("draft_booking", "起草预订方案", D),
            _cap("payment_execute", "付款出票", N, "critical", "payment_execute")]),
        _c("expedia", "Expedia 酒店", "Expedia", "travel", "api_key",
           ["EXPEDIA_API_KEY"], [],
           [_cap("search_hotels", "搜酒店"), _cap("read_rates", "查房价"),
            _cap("payment_execute", "付款预订", N, "critical", "payment_execute")]),
        _c("ticketmaster", "Ticketmaster 票务", "Ticketmaster", "travel", "api_key",
           ["TICKETMASTER_API_KEY"], [],
           [_cap("search_events", "搜演出赛事"), _cap("read_tickets", "查票价座位"),
            _cap("payment_execute", "付款购票", N, "critical", "payment_execute")]),
        _c("doordash", "DoorDash 外卖", "DoorDash", "food_delivery", "oauth2",
           ["DOORDASH_OAUTH_CLIENT_ID"], [],
           [_cap("browse_menus", "看菜单"), _cap("draft_cart", "组购物车草稿", D),
            _cap("payment_execute", "下单付款", N, "critical", "payment_execute")]),
        _c("instacart", "Instacart 买菜", "Instacart", "food_delivery", "oauth2",
           ["INSTACART_OAUTH_CLIENT_ID"], [],
           [_cap("search_products", "搜商品"), _cap("draft_cart", "组购物车草稿", D),
            _cap("payment_execute", "下单付款", N, "critical", "payment_execute")]),
        _c("uber_eats", "Uber Eats", "Uber", "food_delivery", "oauth2",
           ["UBER_EATS_OAUTH_CLIENT_ID"], [],
           [_cap("browse_menus", "看菜单"), _cap("draft_cart", "组购物车草稿", D),
            _cap("payment_execute", "下单付款", N, "critical", "payment_execute")]),
        _c("uber_courier", "Uber Courier 快递", "Uber", "food_delivery", "oauth2",
           ["UBER_COURIER_OAUTH_CLIENT_ID"], [],
           [_cap("estimate_delivery", "估价"), _cap("track_delivery", "查配送"),
            _cap("payment_execute", "下单付款", N, "critical", "payment_execute")]),
        _c("walmart", "Walmart 购物", "Walmart", "commerce", "api_key",
           ["WALMART_API_KEY"], [],
           [_cap("search_products", "搜商品"), _cap("draft_cart", "组购物车草稿", D),
            _cap("payment_execute", "下单付款", N, "critical", "payment_execute")]),
        _c("facebook", "Facebook", "Meta", "social", "oauth2",
           ["META_ACCESS_TOKEN"], ["pages_read_engagement"],
           [_cap("read_pages_posts", "读主页/帖子"), _cap("read_insights", "读数据"),
            _cap("draft_post", "起草帖子", D),
            _cap("publish_post", "发布帖子", N, "critical", "publish_execute")]),
        _c("instagram", "Instagram", "Meta", "social", "oauth2",
           ["META_ACCESS_TOKEN"], ["instagram_basic", "instagram_manage_insights"],
           [_cap("read_profile_posts", "读主页/帖子"), _cap("read_insights", "读数据"),
            _cap("draft_post", "起草帖子", D),
            _cap("publish_post", "发布帖子", N, "critical", "publish_execute")]),
        _c("threads", "Threads", "Meta", "social", "oauth2",
           ["THREADS_ACCESS_TOKEN"], ["threads_basic"],
           [_cap("read_profile_posts", "读帖子"), _cap("draft_post", "起草帖子", D),
            _cap("publish_post", "发布帖子", N, "critical", "publish_execute")]),
        _c("messenger", "Messenger", "Meta", "social", "oauth2",
           ["META_ACCESS_TOKEN"], ["pages_messaging"],
           [_cap("read_conversations", "读会话"), _cap("draft_reply", "起草回复", D),
            _cap("send_message", "发送消息", N, "critical", "external_send")]),
        _c("meta_ads", "Meta Ads 广告", "Meta", "social", "oauth2",
           ["META_ACCESS_TOKEN"], ["ads_read"],
           [_cap("read_campaigns", "查广告活动/花费"), _cap("draft_campaign", "起草广告方案", D),
            _cap("payment_execute", "投放扣费", N, "critical", "payment_execute")]),
        _c("x_twitter", "X (Twitter)", "X", "social", "oauth2_or_api_key",
           ["X_API_KEY"], ["tweet.read", "users.read"],
           [_cap("search_posts", "搜帖子"), _cap("read_profile", "读主页"),
            _cap("draft_post", "起草帖子", D),
            _cap("publish_post", "发布帖子", N, "critical", "publish_execute")]),
        _c("linkedin", "LinkedIn", "Microsoft", "social", "oauth2",
           ["LINKEDIN_OAUTH_CLIENT_ID"], ["r_liteprofile"],
           [_cap("read_profile", "读资料"), _cap("draft_post", "起草帖子", D),
            _cap("publish_post", "发布帖子", N, "critical", "publish_execute")]),
        _c("apple_health", "Apple Health", "Apple", "health", "device_sync",
           ["STAFFOS_APPLE_HEALTH_SYNC"], [],
           [_cap("read_metrics", "读健康指标"), _cap("read_sleep_workouts", "读睡眠/运动")]),
        _c("health_connect", "Health Connect", "Google", "health", "device_sync",
           ["STAFFOS_HEALTH_CONNECT_SYNC"], [],
           [_cap("read_metrics", "读健康指标"), _cap("read_sleep_workouts", "读睡眠/运动")]),
        _c("onepassword", "1Password", "1Password", "security", "api_key",
           ["OP_SERVICE_ACCOUNT_TOKEN"], [],
           [_cap("list_items", "列条目元数据"),
            _cap("read_secret", "读密钥值", N, "critical", "external_send")]),
        _c("tailscale", "Tailscale", "Tailscale", "network", "api_key",
           ["TAILSCALE_API_KEY"], [],
           [_cap("list_devices", "列设备"), _cap("read_status", "读网络状态"),
            _cap("change_acl", "改 ACL/设备授权", A, "high")]),
    ]


class ConnectorRegistry:
    """线程安全注册表：种子 + 自定义登记 + 授予校验 + 审计。"""

    def __init__(self, seeds: list[Connector] | None = None):
        self._lock = threading.RLock()
        self._items: dict[str, Connector] = {}
        self._audit: list[dict] = []
        for c in (seed_connectors() if seeds is None else seeds):
            self._items[c.id] = c

    def _log(self, action: str, detail: dict):
        self._audit.append({"seq": len(self._audit) + 1, "ts": time.time(),
                            "action": action, **detail})

    def list(self, category: str = "", status: str = "", q: str = "",
             env: dict | None = None) -> list[dict]:
        with self._lock:
            out = []
            for c in self._items.values():
                if category and c.category != category:
                    continue
                if status and c.status(env) != status:
                    continue
                if q and q.lower() not in f"{c.id} {c.name} {c.vendor}".lower():
                    continue
                out.append(c.to_dict(env))
            return out

    def get(self, cid: str) -> Connector:
        with self._lock:
            c = self._items.get(cid)
            if c is None:
                raise ConnectorError(f"连接器不存在: {cid}")
            return c

    def stats(self, env: dict | None = None) -> dict:
        with self._lock:
            items = list(self._items.values())
            return {"region": "intl", "total": len(items),
                    "by_category": {cat: sum(1 for c in items if c.category == cat)
                                    for cat in CATEGORIES
                                    if any(c.category == cat for c in items)},
                    "by_status": {s: sum(1 for c in items if c.status(env) == s)
                                  for s in ("planned", "configured_unverified")},
                    "capabilities": sum(len(c.capabilities) for c in items),
                    "never_capabilities": sum(
                        1 for c in items for cap in c.capabilities
                        if cap.access == "never"),
                    "connected": 0,
                    "note": "本批无真连，connected 恒为 0，不冒充已接入"}

    def validate_grant(self, cid: str, capability_ids: list[str]) -> dict:
        """授予校验：never/未知拒绝；approval/draft 标注须审批。"""
        c = self.get(cid)
        caps = {cap.id: cap for cap in c.capabilities}
        granted, rejected, approval = [], [], []
        for cap_id in capability_ids or []:
            cap = caps.get(cap_id)
            if cap is None:
                rejected.append({"capability": cap_id, "reason": "能力未登记，默认拒绝"})
            elif cap.access == "never":
                rejected.append({"capability": cap_id,
                                 "reason": f"永不授权（{cap.never_reason}），不可授予"})
            else:
                granted.append(cap_id)
                if cap.access in ("draft_write", "approval_write"):
                    approval.append(cap_id)
        return {"connector_id": cid, "ok": not rejected,
                "granted": granted, "rejected": rejected,
                "requires_approval": approval,
                "gateway_callback_required": True}

    def register(self, payload: dict) -> Connector:
        """自定义登记：红线同 extensibility，永不授权不可声明为可授予。"""
        cid = str(payload.get("id", "")).strip()
        if not _SLUG.match(cid):
            raise ConnectorError("id 须为小写 slug")
        caps_raw = payload.get("capabilities") or []
        if not caps_raw:
            raise ConnectorError("capabilities 不能为空")
        caps = []
        for raw in caps_raw:
            if not isinstance(raw, dict):
                raise ConnectorError("capabilities 每项须为对象")
            cap_id = str(raw.get("id", ""))
            if cap_id in _FORBIDDEN or raw.get("access") in _FORBIDDEN:
                raise ConnectorError("通配/绕网关权限禁止登记")
            access = str(raw.get("access", "read"))
            if cap_id in NEVER_GRANTED and access != "never":
                raise ConnectorError(f"永不授权工具 {cap_id} 不可声明为可授予")
            caps.append(Capability(
                cap_id, str(raw.get("name", cap_id)), access,
                str(raw.get("risk", "low")), str(raw.get("never_reason", ""))))
        if payload.get("gateway_callback_required") is False:
            raise ConnectorError("连接器必须声明回调能力授予网关")
        category = str(payload.get("category", "work"))
        if category not in CATEGORIES:
            raise ConnectorError(f"未知分类 {category}")
        auth = str(payload.get("auth_type", "api_key"))
        if auth not in AUTH_TYPES:
            raise ConnectorError(f"未知认证方式 {auth}")
        with self._lock:
            if cid in self._items:
                raise ConnectorError(f"连接器已存在: {cid}")
            conn = Connector(cid, str(payload.get("name", cid)),
                             str(payload.get("vendor", "custom")), category,
                             auth, list(payload.get("auth_envs") or []),
                             list(payload.get("oauth_scopes") or []),
                             caps, custom=True)
            self._items[cid] = conn
            self._log("register", {"connector_id": cid, "custom": True})
            return conn

    def audit(self) -> list[dict]:
        with self._lock:
            return [dict(a) for a in self._audit]


REGISTRY = ConnectorRegistry()
router = APIRouter(prefix="/api/connectors", tags=["connectors-intl"])


def _err(e: ConnectorError):
    code = 404 if "不存在" in str(e) else 400
    raise HTTPException(code, str(e))


@router.get("")
@router.get("/intl")
def list_connectors(category: str = "", status: str = "", q: str = ""):
    items = REGISTRY.list(category, status, q)
    return {"region": "intl", "count": len(items), "connectors": items}


@router.get("/intl/stats")
@router.get("/stats")
def connector_stats():
    return REGISTRY.stats()


@router.get("/intl/audit")
def connector_audit():
    return {"entries": REGISTRY.audit()}


@router.get("/intl/{connector_id}")
@router.get("/{connector_id}")
def get_connector(connector_id: str):
    try:
        return REGISTRY.get(connector_id).to_dict(detail=True)
    except ConnectorError as e:
        _err(e)


@router.get("/intl/{connector_id}/capabilities")
@router.get("/{connector_id}/capabilities")
def get_capabilities(connector_id: str):
    try:
        c = REGISTRY.get(connector_id)
    except ConnectorError as e:
        _err(e)
    return {"connector_id": c.id,
            "capabilities": [cap.to_dict() for cap in c.capabilities]}


@router.post("/intl/validate-grant")
@router.post("/validate-grant")
def validate_grant(payload: dict = Body(...)):
    try:
        return REGISTRY.validate_grant(
            str(payload.get("connector_id", "")),
            list(payload.get("capability_ids") or []))
    except ConnectorError as e:
        _err(e)


@router.post("/intl/register", status_code=201)
@router.post("/register", status_code=201)
def register_connector(payload: dict = Body(...)):
    try:
        return REGISTRY.register(payload).to_dict(detail=True)
    except ConnectorError as e:
        _err(e)
