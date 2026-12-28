"""v0.17 岗位市场与模板生态：自定义员工模板的创建/版本/发布/审核/评分/安装/分享。

设计要点（与 AGENTS.md 红线一致）：
- 模板校验在创建与更新时强制执行：永不授权工具（NEVER_GRANTED）不可包含，
  未知工具不可包含（只允许 TOOL_COST 已注册工具），预算与审批档位有界。
- 状态机：draft → pending_review → published / rejected；published 可 archived。
  rejected 可修改后重新提交；published 内容不可原地修改，须走新版本（revise）。
- 审核人不能是模板作者本人（防自审自发）。
- 评分一人一票可改票；安装仅限已发布模板，返回可直接用于雇佣的 grant 规格，
  安装计数与评分均在锁内更新，并发安全。
- 分享链接为数据（slug + token），resolve 时校验 token，草稿不可分享解析。
本模块为纯内存实现（与现有单机状态一致），持久化由 store 层后续接入。
"""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field

from app.employees.job_catalog import NEVER_GRANTED, TOOL_COST

APPROVAL_MODES = ("per_item", "session", "none")
STATUSES = ("draft", "pending_review", "published", "rejected", "archived")
MAX_DAILY_BUDGET = 1000
CATEGORIES = ("客服", "销售", "运营", "财务", "数据", "内容", "行政", "综合", "其他")


class TemplateMarketError(ValueError):
    """模板市场业务错误（校验失败、状态非法、权限不足等）。"""


def validate_template_spec(spec: dict) -> list[str]:
    """校验模板规格，返回问题清单（空列表=通过）。不抛异常，供前端预检。"""
    issues: list[str] = []
    name = str(spec.get("name") or "").strip()
    if not name:
        issues.append("模板名称不能为空")
    if len(name) > 40:
        issues.append("模板名称不能超过 40 字")
    if not str(spec.get("desc") or "").strip():
        issues.append("模板描述不能为空")
    category = spec.get("category") or "其他"
    if category not in CATEGORIES:
        issues.append(f"分类须为 {'/'.join(CATEGORIES)} 之一")
    tools = spec.get("tools") or []
    if not isinstance(tools, (list, tuple)) or not tools:
        issues.append("至少授予一个工具")
        tools = []
    for tool in tools:
        if tool in NEVER_GRANTED:
            issues.append(f"工具 {tool} 永不授权，模板不可包含")
        elif tool not in TOOL_COST:
            issues.append(f"工具 {tool} 未注册，不可授予")
    if len(set(tools)) != len(list(tools)):
        issues.append("工具列表不可重复")
    if not str(spec.get("data_scope") or "").strip():
        issues.append("数据范围不能为空")
    budget = spec.get("daily_budget", 50)
    if not isinstance(budget, int) or isinstance(budget, bool) or not (1 <= budget <= MAX_DAILY_BUDGET):
        issues.append(f"日预算须为 1–{MAX_DAILY_BUDGET} 的整数")
    if spec.get("approval_mode", "per_item") not in APPROVAL_MODES:
        issues.append(f"审批档位须为 {'/'.join(APPROVAL_MODES)} 之一")
    packs = spec.get("skill_pack_ids") or []
    if not isinstance(packs, (list, tuple)) or any(not isinstance(p, str) or not p for p in packs):
        issues.append("技能包 id 须为非空字符串列表")
    exam = spec.get("exam_cases") or []
    if not isinstance(exam, (list, tuple)):
        issues.append("上岗考试用例须为列表")
    return issues


def _require_valid(spec: dict) -> None:
    issues = validate_template_spec(spec)
    if issues:
        raise TemplateMarketError("；".join(issues))


@dataclass
class EmployeeTemplate:
    id: str
    owner: str
    name: str
    desc: str
    category: str
    tools: tuple
    data_scope: str
    daily_budget: int = 50
    approval_mode: str = "per_item"
    skill_pack_ids: tuple = ()
    exam_cases: tuple = ()
    version: int = 1
    status: str = "draft"
    review_note: str = ""
    reviewer: str = ""
    installs: int = 0
    ratings: dict = field(default_factory=dict)  # user -> 1..5
    share_token: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    history: list = field(default_factory=list)  # 版本快照

    @property
    def rating_avg(self) -> float:
        if not self.ratings:
            return 0.0
        return round(sum(self.ratings.values()) / len(self.ratings), 2)

    @property
    def rating_count(self) -> int:
        return len(self.ratings)

    def snapshot(self) -> dict:
        return {"version": self.version, "name": self.name, "desc": self.desc,
                "category": self.category, "tools": list(self.tools),
                "data_scope": self.data_scope, "daily_budget": self.daily_budget,
                "approval_mode": self.approval_mode,
                "skill_pack_ids": list(self.skill_pack_ids),
                "status": self.status, "at": self.updated_at}

    def to_dict(self, *, include_ratings: bool = False) -> dict:
        data = {"id": self.id, "owner": self.owner, "name": self.name,
                "desc": self.desc, "category": self.category,
                "tools": list(self.tools), "data_scope": self.data_scope,
                "daily_budget": self.daily_budget,
                "approval_mode": self.approval_mode,
                "skill_pack_ids": list(self.skill_pack_ids),
                "exam_case_count": len(self.exam_cases),
                "version": self.version, "status": self.status,
                "review_note": self.review_note, "reviewer": self.reviewer,
                "installs": self.installs, "rating_avg": self.rating_avg,
                "rating_count": self.rating_count,
                "created_at": self.created_at, "updated_at": self.updated_at}
        if include_ratings:
            data["ratings"] = dict(self.ratings)
        return data

    def grant_spec(self) -> dict:
        """安装后用于雇佣的 grant 规格（仍须经网关校验，永不授权不在其中）。"""
        return {"template_id": self.id, "template_version": self.version,
                "tools": list(self.tools), "data_scope": self.data_scope,
                "daily_budget": self.daily_budget,
                "approval_mode": self.approval_mode,
                "skill_pack_ids": list(self.skill_pack_ids)}


class TemplateMarket:
    """线程安全的模板市场（内存实现）。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._templates: dict[str, EmployeeTemplate] = {}

    # ---- 创建 / 更新 / 版本 ----
    def create_template(self, owner: str, spec: dict) -> EmployeeTemplate:
        if not str(owner or "").strip():
            raise TemplateMarketError("作者不能为空")
        _require_valid(spec)
        tpl = EmployeeTemplate(
            id="tpl-" + uuid.uuid4().hex[:10], owner=owner,
            name=str(spec["name"]).strip(), desc=str(spec["desc"]).strip(),
            category=spec.get("category") or "其他",
            tools=tuple(spec["tools"]), data_scope=str(spec["data_scope"]).strip(),
            daily_budget=spec.get("daily_budget", 50),
            approval_mode=spec.get("approval_mode", "per_item"),
            skill_pack_ids=tuple(spec.get("skill_pack_ids") or ()),
            exam_cases=tuple(spec.get("exam_cases") or ()),
            share_token=secrets.token_urlsafe(16))
        tpl.history.append(tpl.snapshot())
        with self._lock:
            self._templates[tpl.id] = tpl
        return tpl

    def get(self, template_id: str) -> EmployeeTemplate:
        with self._lock:
            tpl = self._templates.get(template_id)
        if tpl is None:
            raise TemplateMarketError("模板不存在")
        return tpl

    def update_template(self, template_id: str, owner: str, spec: dict) -> EmployeeTemplate:
        """修改草稿/被驳回模板；每次修改版本 +1 并留快照。已发布须 revise。"""
        with self._lock:
            tpl = self.get(template_id)
            self._require_owner(tpl, owner)
            if tpl.status not in ("draft", "rejected"):
                raise TemplateMarketError(f"{tpl.status} 状态不可原地修改，请创建新版本")
            merged = {**tpl.to_dict(), **spec}
            _require_valid(merged)
            self._apply(tpl, merged)
            tpl.version += 1
            tpl.status = "draft"
            tpl.review_note = ""
            tpl.updated_at = time.time()
            tpl.history.append(tpl.snapshot())
            return tpl

    def revise(self, template_id: str, owner: str, spec: dict) -> EmployeeTemplate:
        """已发布模板发新版：内容更新、版本 +1、回到待审核（须重新审核发布）。"""
        with self._lock:
            tpl = self.get(template_id)
            self._require_owner(tpl, owner)
            if tpl.status != "published":
                raise TemplateMarketError("只有已发布模板可发新版本")
            merged = {**tpl.to_dict(), **spec}
            _require_valid(merged)
            self._apply(tpl, merged)
            tpl.version += 1
            tpl.status = "pending_review"
            tpl.review_note = ""
            tpl.reviewer = ""
            tpl.updated_at = time.time()
            tpl.history.append(tpl.snapshot())
            return tpl

    @staticmethod
    def _apply(tpl: EmployeeTemplate, spec: dict) -> None:
        tpl.name = str(spec["name"]).strip()
        tpl.desc = str(spec["desc"]).strip()
        tpl.category = spec.get("category") or "其他"
        tpl.tools = tuple(spec["tools"])
        tpl.data_scope = str(spec["data_scope"]).strip()
        tpl.daily_budget = spec.get("daily_budget", 50)
        tpl.approval_mode = spec.get("approval_mode", "per_item")
        tpl.skill_pack_ids = tuple(spec.get("skill_pack_ids") or ())
        if spec.get("exam_cases") is not None:
            tpl.exam_cases = tuple(spec.get("exam_cases") or ())

    @staticmethod
    def _require_owner(tpl: EmployeeTemplate, owner: str) -> None:
        if tpl.owner != owner:
            raise TemplateMarketError("只有模板作者可操作")

    # ---- 审核 / 发布 / 下架 ----
    def submit_for_review(self, template_id: str, owner: str) -> EmployeeTemplate:
        with self._lock:
            tpl = self.get(template_id)
            self._require_owner(tpl, owner)
            if tpl.status not in ("draft", "rejected"):
                raise TemplateMarketError(f"{tpl.status} 状态不可提交审核")
            _require_valid(tpl.to_dict())
            tpl.status = "pending_review"
            tpl.updated_at = time.time()
            return tpl

    def review(self, template_id: str, reviewer: str, approve: bool,
               note: str = "") -> EmployeeTemplate:
        """审核：通过→published，驳回→rejected（须填理由）；作者不可自审。"""
        with self._lock:
            tpl = self.get(template_id)
            if tpl.status != "pending_review":
                raise TemplateMarketError("只有待审核模板可审核")
            if reviewer == tpl.owner:
                raise TemplateMarketError("作者不可审核自己的模板")
            if not approve and not str(note).strip():
                raise TemplateMarketError("驳回须填写理由")
            tpl.status = "published" if approve else "rejected"
            tpl.reviewer = reviewer
            tpl.review_note = str(note).strip()
            tpl.updated_at = time.time()
            tpl.history.append(tpl.snapshot())
            return tpl

    def archive(self, template_id: str, owner: str) -> EmployeeTemplate:
        with self._lock:
            tpl = self.get(template_id)
            self._require_owner(tpl, owner)
            if tpl.status == "archived":
                raise TemplateMarketError("模板已下架")
            tpl.status = "archived"
            tpl.updated_at = time.time()
            return tpl

    # ---- 市场浏览 / 评分 / 安装 ----
    def list_market(self, *, category: str = "", keyword: str = "",
                    sort: str = "installs") -> list[dict]:
        """仅已发布模板；支持分类/关键词过滤，按安装数或评分排序。"""
        with self._lock:
            items = [t for t in self._templates.values() if t.status == "published"]
        if category:
            items = [t for t in items if t.category == category]
        if keyword:
            kw = keyword.lower()
            items = [t for t in items
                     if kw in t.name.lower() or kw in t.desc.lower()]
        key = (lambda t: (t.rating_avg, t.rating_count)) if sort == "rating" \
            else (lambda t: t.installs)
        return [t.to_dict() for t in sorted(items, key=key, reverse=True)]

    def list_mine(self, owner: str) -> list[dict]:
        with self._lock:
            return [t.to_dict() for t in self._templates.values()
                    if t.owner == owner]

    def rate(self, template_id: str, user: str, stars: int) -> EmployeeTemplate:
        with self._lock:
            tpl = self.get(template_id)
            if tpl.status != "published":
                raise TemplateMarketError("只有已发布模板可评分")
            if not isinstance(stars, int) or isinstance(stars, bool) or not (1 <= stars <= 5):
                raise TemplateMarketError("评分须为 1–5 的整数星")
            tpl.ratings[user] = stars  # 一人一票，重复评分覆盖
            tpl.updated_at = time.time()
            return tpl

    def install(self, template_id: str, user: str) -> dict:
        """安装已发布模板：计数 +1，返回雇佣用 grant 规格。"""
        with self._lock:
            tpl = self.get(template_id)
            if tpl.status != "published":
                raise TemplateMarketError("只有已发布模板可安装")
            tpl.installs += 1
            tpl.updated_at = time.time()
            return {"installed_by": user, "installs": tpl.installs,
                    "grant": tpl.grant_spec()}

    # ---- 分享链接数据 ----
    def share_link(self, template_id: str, base_url: str = "") -> dict:
        tpl = self.get(template_id)
        slug = hashlib.sha1(tpl.id.encode()).hexdigest()[:8]
        path = f"/market/templates/{tpl.id}?s={slug}&t={tpl.share_token}"
        return {"template_id": tpl.id, "slug": slug, "token": tpl.share_token,
                "path": path, "url": (base_url.rstrip("/") + path) if base_url else path}

    def resolve_share(self, template_id: str, token: str) -> dict:
        """解析分享链接：token 须匹配且模板已发布，否则拒绝。"""
        tpl = self.get(template_id)
        if not secrets.compare_digest(str(token or ""), tpl.share_token):
            raise TemplateMarketError("分享链接无效")
        if tpl.status != "published":
            raise TemplateMarketError("模板未发布，分享链接不可用")
        return tpl.to_dict()

    def stats(self) -> dict:
        with self._lock:
            items = list(self._templates.values())
        by_status = {s: sum(1 for t in items if t.status == s) for s in STATUSES}
        return {"total": len(items), "by_status": by_status,
                "total_installs": sum(t.installs for t in items),
                "total_ratings": sum(t.rating_count for t in items)}
