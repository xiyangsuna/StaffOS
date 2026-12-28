"""StaffOS 国内连接器注册表（连接器2国内，2026-12-28）。

为什么：雇主要求连接器覆盖全部对接功能，国内连接器同样要有。数字员工进
真实工作流要对接沟通（微信/企微/飞书/钉钉）、电商（淘宝/京东/拼多多）、
内容（抖音/小红书/B站）、招聘（Boss直聘）、地图（高德/百度）、支付
（支付宝/微信支付）。借 Muse 连接器目录/MCP 注册表模式：先登记
「连接器 × 能力 × 权限分档 × 接入状态」，员工授予按能力分档审批，
真连适配逐个进优化池。

诚实状态（禁止冒充已接入）：
- planned：未配置/未接入；configured_unverified：env 已配未实连验证；
  无真实账号验证不标 connected。
- implemented：webhook_receive=已有回调接收实现（channel.py 企微/微信客服），
  registry_only=仅登记，真连未做。
能力分档：read 只读 / draft_write 草稿写审批生效 / approval_write 逐项审批 /
never 永不授权（动钱/外发/发布/改价/退款/入账，grantable=False）。
密钥只报 env 名与是否已配，绝不回显值。不抓 cookie、不绕平台风控；
无公开 API 的平台（Boss直聘/小红书等）如实标注需平台合作/资质。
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

CATEGORIES = ("messaging", "commerce", "content", "recruitment", "maps",
              "payment", "office")
TIERS = ("read", "draft_write", "approval_write", "never")
_SLUG = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_FORBIDDEN = frozenset({"bypass_gateway", "disable_approval", "auto_send",
                        "money_execute", "grant_self", "disable_audit",
                        "*", "admin", "all"})


class ConnectorError(ValueError):
    """注册表业务错误（API 层映射 400/404）。"""


@dataclass
class Capability:
    id: str
    name: str
    tier: str                       # read/draft_write/approval_write/never
    tool: str = ""                  # 对应网关工具名（可空=待注册）
    scope: str = ""                 # 平台侧权限 scope
    grantable: bool = True

    def __post_init__(self) -> None:
        if self.tier not in TIERS:
            raise ConnectorError(f"能力分档非法：{self.tier}")
        # 红线构造期断言：never 或永不授权工具绝不可授予
        if self.tier == "never" or self.tool in NEVER_GRANTED:
            if self.grantable and self.tier != "never":
                raise ConnectorError(f"永不授权工具不可标可授予：{self.tool}")
            self.tier, self.grantable = "never", False

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "tier": self.tier,
                "tool": self.tool, "scope": self.scope,
                "grantable": self.grantable,
                "approval_required": self.tier in ("draft_write", "approval_write")}


@dataclass
class Connector:
    id: str
    name: str
    vendor: str
    category: str
    access: str                     # official_api/webhook/oauth/sdk/partner_only
    auth_envs: list[str] = field(default_factory=list)
    scopes: list[str] = field(default_factory=list)
    capabilities: list[Capability] = field(default_factory=list)
    implemented: str = "registry_only"   # webhook_receive / registry_only
    note: str = ""

    def status(self, env: dict | None = None) -> str:
        env = os.environ if env is None else env
        return ("configured_unverified"
                if any(env.get(e) for e in self.auth_envs) else "planned")

    def to_dict(self, env: dict | None = None) -> dict:
        env = os.environ if env is None else env
        return {
            "id": self.id, "name": self.name, "vendor": self.vendor,
            "category": self.category, "region": "cn", "access": self.access,
            "status": self.status(env), "implemented": self.implemented,
            "auth_envs": [{"name": e, "configured": bool(env.get(e))}
                          for e in self.auth_envs],
            "scopes": list(self.scopes),
            "capabilities": [c.to_dict() for c in self.capabilities],
            "gateway_callback_required": True, "note": self.note,
        }


def _c(cid, name, tier, tool="", scope=""):
    return Capability(cid, name, tier, tool, scope,
                      grantable=(tier != "never"))


def seed_connectors() -> list[Connector]:
    return [
        # ------------------------------------------------ 沟通
        Connector("wecom", "企业微信", "腾讯", "messaging", "webhook",
                  ["STAFFOS_WECOM_CORP_ID", "STAFFOS_WECOM_TOKEN",
                   "STAFFOS_WECOM_ENCODING_AES_KEY"],
                  ["通讯录只读", "客户联系", "应用消息"],
                  [_c("receive_message", "接收员工/客户消息回调", "read", "channel_receive"),
                   _c("read_contacts", "读通讯录与客户列表", "read", "crm_read"),
                   _c("draft_reply", "草拟回复待审批", "draft_write", "draft_write"),
                   _c("send_message", "直接外发消息", "never", "external_send")],
                  implemented="webhook_receive",
                  note="回调接收已实现（channel.py 签名校验+幂等）；主动发送未接，外发永不授权"),
        Connector("wechat-kf", "微信客服", "腾讯", "messaging", "webhook",
                  ["STAFFOS_WXKF_CORP_ID", "STAFFOS_WXKF_TOKEN",
                   "STAFFOS_WXKF_ENCODING_AES_KEY"],
                  ["客服账号", "消息收发"],
                  [_c("receive_message", "接收客户咨询回调", "read", "channel_receive"),
                   _c("draft_reply", "草拟客服回复待审批", "draft_write", "draft_write"),
                   _c("send_message", "直接回复客户", "never", "external_send")],
                  implemented="webhook_receive",
                  note="回调接收已实现；发送未接，回复须雇主审批后人工/受控发送"),
        Connector("wechat-mp", "微信公众号", "腾讯", "messaging", "official_api",
                  ["WECHAT_MP_APP_ID", "WECHAT_MP_APP_SECRET"],
                  ["用户管理", "素材管理", "群发"],
                  [_c("read_followers", "读粉丝与留言", "read", "crm_read"),
                   _c("draft_article", "草拟图文进草稿箱", "draft_write", "draft_write"),
                   _c("publish_article", "直接发布/群发", "never", "publish_execute")],
                  note="发布永不授权，草稿须人工在公众号后台发布"),
        Connector("feishu", "飞书", "字节跳动", "messaging", "official_api",
                  ["FEISHU_APP_ID", "FEISHU_APP_SECRET"],
                  ["im:message", "docx:document", "bitable:app", "calendar:calendar"],
                  [_c("read_messages", "读群消息与文档", "read", "kb_search"),
                   _c("draft_doc", "草拟文档/多维表格行", "draft_write", "draft_write"),
                   _c("create_task", "建任务/日程待确认", "approval_write", "ticket_create"),
                   _c("send_message", "直接发消息", "never", "external_send")],
                  note="飞书开放平台自建应用，需企业管理员授权 scope"),
        Connector("dingtalk", "钉钉", "阿里巴巴", "messaging", "official_api",
                  ["DINGTALK_APP_KEY", "DINGTALK_APP_SECRET"],
                  ["通讯录读", "工作通知", "审批流"],
                  [_c("read_org", "读组织架构与考勤", "read", "policy_search"),
                   _c("draft_approval", "草拟审批单", "draft_write", "draft_write"),
                   _c("initiate_approval", "发起审批流", "approval_write", "ticket_create"),
                   _c("send_notice", "直接发工作通知", "never", "external_send")],
                  note="钉钉开放平台企业内部应用；审批通过动作不授予员工"),
        # ------------------------------------------------ 电商
        Connector("taobao", "淘宝/天猫", "阿里巴巴", "commerce", "official_api",
                  ["TAOBAO_APP_KEY", "TAOBAO_APP_SECRET"],
                  ["订单读", "商品读", "客服消息"],
                  [_c("read_orders", "读订单/物流/售后状态", "read", "order_lookup"),
                   _c("read_products", "读商品与库存", "read", "ops_data_read"),
                   _c("draft_listing", "草拟上架物料", "draft_write", "draft_write"),
                   _c("change_price", "改价", "never", "price_change"),
                   _c("execute_refund", "执行退款", "never", "refund_execute")],
                  note="淘宝开放平台需商家授权；改价/退款永不授权"),
        Connector("jd", "京东", "京东", "commerce", "official_api",
                  ["JD_APP_KEY", "JD_APP_SECRET"],
                  ["订单读", "商品读"],
                  [_c("read_orders", "读订单与售后", "read", "order_lookup"),
                   _c("read_products", "读商品与库存", "read", "ops_data_read"),
                   _c("draft_listing", "草拟上架物料", "draft_write", "draft_write"),
                   _c("execute_refund", "执行退款", "never", "refund_execute")],
                  note="京东宙斯开放平台需商家授权"),
        Connector("pinduoduo", "拼多多", "拼多多", "commerce", "official_api",
                  ["PDD_CLIENT_ID", "PDD_CLIENT_SECRET"],
                  ["订单读", "商品读", "客服"],
                  [_c("read_orders", "读订单与退款状态", "read", "order_lookup"),
                   _c("draft_reply", "草拟客服回复", "draft_write", "draft_write"),
                   _c("execute_refund", "执行退款", "never", "refund_execute")],
                  note="拼多多开放平台需商家授权"),
        # ------------------------------------------------ 内容
        Connector("douyin", "抖音", "字节跳动", "content", "official_api",
                  ["DOUYIN_CLIENT_KEY", "DOUYIN_CLIENT_SECRET"],
                  ["用户数据读", "视频数据读"],
                  [_c("read_metrics", "读账号/视频数据", "read", "ops_data_read"),
                   _c("draft_script", "草拟选题与脚本", "draft_write", "draft_write"),
                   _c("publish_video", "直接发布视频", "never", "publish_execute")],
                  note="抖音开放平台；发布永不授权，人工发布"),
        Connector("xiaohongshu", "小红书", "小红书", "content", "partner_only",
                  ["XHS_APP_ID", "XHS_APP_SECRET"],
                  ["商家/品牌合作接口"],
                  [_c("read_metrics", "读笔记数据（合作接口）", "read", "ops_data_read"),
                   _c("draft_note", "草拟笔记", "draft_write", "draft_write"),
                   _c("publish_note", "直接发布笔记", "never", "publish_execute")],
                  note="无通用公开 API，需品牌/商家合作资质；不抓取不模拟登录"),
        Connector("bilibili", "哔哩哔哩", "哔哩哔哩", "content", "official_api",
                  ["BILIBILI_APP_KEY", "BILIBILI_APP_SECRET"],
                  ["稿件数据读"],
                  [_c("read_metrics", "读稿件播放/互动数据", "read", "ops_data_read"),
                   _c("draft_script", "草拟选题与脚本", "draft_write", "draft_write"),
                   _c("publish_video", "直接投稿发布", "never", "publish_execute")],
                  note="B站开放平台；发布永不授权"),
        # ------------------------------------------------ 招聘
        Connector("boss-zhipin", "Boss直聘", "看准科技", "recruitment", "partner_only",
                  ["BOSS_ZHIPIN_CLIENT_ID", "BOSS_ZHIPIN_CLIENT_SECRET"],
                  ["企业合作接口"],
                  [_c("read_candidates", "读候选人投递（合作接口）", "read", "crm_read"),
                   _c("draft_jd", "草拟岗位 JD 与邀约话术", "draft_write", "draft_write"),
                   _c("send_invite", "直接发邀约消息", "never", "external_send")],
                  note="无通用公开 API，需企业合作；不模拟登录不抓取，外发永不授权"),
        # ------------------------------------------------ 地图
        Connector("amap", "高德地图", "阿里巴巴", "maps", "official_api",
                  ["AMAP_API_KEY"], ["地理编码", "路径规划", "POI搜索"],
                  [_c("geocode", "地址↔坐标/POI 搜索", "read", "map_lookup"),
                   _c("route_plan", "路径与时效估算", "read", "map_lookup")],
                  note="高德开放平台 Web 服务，只读"),
        Connector("baidu-map", "百度地图", "百度", "maps", "official_api",
                  ["BAIDU_MAP_AK"], ["地理编码", "路线规划", "地点检索"],
                  [_c("geocode", "地址↔坐标/地点检索", "read", "map_lookup"),
                   _c("route_plan", "路线与时效估算", "read", "map_lookup")],
                  note="百度地图开放平台，只读"),
        # ------------------------------------------------ 支付
        Connector("alipay", "支付宝", "蚂蚁集团", "payment", "official_api",
                  ["ALIPAY_APP_ID", "ALIPAY_APP_PRIVATE_KEY"],
                  ["账单查询", "当面付"],
                  [_c("read_bills", "读对账单/交易状态", "read", "payment_match"),
                   _c("draft_reconcile", "草拟对账匹配", "draft_write", "draft_write"),
                   _c("execute_payment", "执行付款/转账", "never", "payment_execute"),
                   _c("execute_refund", "执行退款", "never", "refund_execute")],
                  note="只读对账；动钱永不授权，私钥只进 env/保险柜"),
        Connector("wechat-pay", "微信支付", "腾讯", "payment", "official_api",
                  ["WECHAT_PAY_MCH_ID", "WECHAT_PAY_API_V3_KEY"],
                  ["账单查询", "订单查询"],
                  [_c("read_bills", "读交易账单/订单状态", "read", "payment_match"),
                   _c("draft_reconcile", "草拟对账匹配", "draft_write", "draft_write"),
                   _c("execute_payment", "执行付款", "never", "payment_execute"),
                   _c("execute_refund", "执行退款", "never", "refund_execute")],
                  note="只读对账；动钱永不授权"),
        # ------------------------------------------------ 办公
        Connector("tencent-docs", "腾讯文档", "腾讯", "office", "official_api",
                  ["TENCENT_DOCS_CLIENT_ID", "TENCENT_DOCS_CLIENT_SECRET"],
                  ["文档读", "文档写"],
                  [_c("read_docs", "读文档/表格", "read", "kb_search"),
                   _c("draft_doc", "草拟文档内容", "draft_write", "draft_write")],
                  note="腾讯文档开放平台，需用户 OAuth 授权"),
        Connector("wps", "WPS办公", "金山办公", "office", "official_api",
                  ["WPS_APP_ID", "WPS_APP_SECRET"],
                  ["文档读", "云文档"],
                  [_c("read_docs", "读云文档", "read", "kb_search"),
                   _c("draft_doc", "草拟文档内容", "draft_write", "draft_write")],
                  note="WPS 开放平台，需企业授权"),
    ]


class ConnectorRegistry:
    """国内连接器注册表（进程内；自定义登记红线同 extensibility）。"""

    def __init__(self, seeds: list[Connector] | None = None):
        self._lock = threading.Lock()
        self._items: dict[str, Connector] = {
            c.id: c for c in (seeds if seeds is not None else seed_connectors())}
        self._audit: list[dict] = []

    def _log(self, action: str, connector_id: str, actor: str, detail: str = ""):
        self._audit.append({"seq": len(self._audit) + 1, "ts": time.time(),
                            "action": action, "connector": connector_id,
                            "actor": actor, "detail": detail})

    def list(self, category: str = "", status: str = "",
             env: dict | None = None) -> list[dict]:
        out = [c.to_dict(env) for c in self._items.values()]
        if category:
            out = [c for c in out if c["category"] == category]
        if status:
            out = [c for c in out if c["status"] == status]
        return out

    def get(self, connector_id: str) -> Connector:
        c = self._items.get(connector_id)
        if c is None:
            raise ConnectorError(f"连接器不存在：{connector_id}")
        return c

    def stats(self, env: dict | None = None) -> dict:
        items = self.list(env=env)
        by = lambda key: {k: sum(1 for c in items if c[key] == k)
                          for k in sorted({c[key] for c in items})}
        caps = [cap for c in items for cap in c["capabilities"]]
        return {"total": len(items), "region": "cn",
                "by_category": by("category"), "by_status": by("status"),
                "by_implemented": by("implemented"),
                "capabilities": len(caps),
                "capabilities_by_tier": {
                    t: sum(1 for cap in caps if cap["tier"] == t) for t in TIERS},
                "never_grantable": sum(1 for cap in caps if not cap["grantable"])}

    def register(self, spec: dict[str, Any], actor: str = "employer") -> dict:
        cid = str(spec.get("id", ""))
        caps_spec = spec.get("capabilities") or []
        declared = {str(x) for x in (spec.get("declared_capabilities") or [])}
        perms = {str(x) for x in (spec.get("permissions") or [])}
        problems = []
        if not _SLUG.match(cid):
            problems.append("id 须为小写 slug")
        if cid in self._items:
            problems.append("连接器已存在")
        if spec.get("category") not in CATEGORIES:
            problems.append(f"category 须为 {CATEGORIES}")
        if declared & _FORBIDDEN or perms & _FORBIDDEN:
            problems.append("禁止能力/通配权限不可登记")
        caps = []
        for cs in caps_spec:
            tool, tier = str(cs.get("tool", "")), str(cs.get("tier", "read"))
            if tool in NEVER_GRANTED and cs.get("grantable", tier != "never"):
                problems.append(f"永不授权工具不可标可授予：{tool}")
                continue
            if tier not in TIERS:
                problems.append(f"能力分档非法：{tier}")
                continue
            caps.append(_c(str(cs.get("id", "")), str(cs.get("name", "")), tier,
                           tool, str(cs.get("scope", ""))))
        if problems:
            with self._lock:
                self._log("register_rejected", cid, actor, "; ".join(problems))
            raise ConnectorError("；".join(problems))
        conn = Connector(cid, str(spec.get("name", cid)),
                         str(spec.get("vendor", "")), spec["category"],
                         str(spec.get("access", "official_api")),
                         [str(e) for e in (spec.get("auth_envs") or [])],
                         [str(s) for s in (spec.get("scopes") or [])], caps,
                         note=str(spec.get("note", "自定义登记，未实连")))
        with self._lock:
            self._items[cid] = conn
            self._log("register", cid, actor)
        return conn.to_dict()

    def audit(self) -> list[dict]:
        return list(self._audit)


registry = ConnectorRegistry()
router = APIRouter(prefix="/api/connectors/cn", tags=["connectors-cn"])


@router.get("")
def list_connectors(category: str = "", status: str = ""):
    if category and category not in CATEGORIES:
        raise HTTPException(400, f"category 须为 {CATEGORIES}")
    return {"connectors": registry.list(category, status),
            "stats": registry.stats()}


@router.get("/stats")
def connector_stats():
    return registry.stats()


@router.get("/audit")
def connector_audit():
    return {"audit": registry.audit()}


@router.get("/{connector_id}")
def get_connector(connector_id: str):
    try:
        return registry.get(connector_id).to_dict()
    except ConnectorError as e:
        raise HTTPException(404, str(e))


@router.post("/register", status_code=201)
def register_connector(spec: dict = Body(...)):
    try:
        return registry.register(spec, actor=str(spec.get("actor", "employer")))
    except ConnectorError as e:
        raise HTTPException(400, str(e))
