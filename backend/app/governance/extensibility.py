"""StaffOS 可扩展化：七类插件统一注册表 + 热插拔 + 版本兼容 + 第三方审核红线。

为什么（sang 2026-12-28 深度优化4）：数字员工要能持续扩展——内核/上下文/
记忆/工具/技能/模型/评测全部插件化，第三方可提交插件；但平台治理
（授予网关/永不授权/审批/审计）不随插件变化，换插件不换规矩。

设计：
- PluginManifest 统一清单：七类插件同一套字段与校验，借鉴 VS Code
  extension manifest / MCP registry 的清单式注册，不自研动态加载器：
  本模块只做注册/审核/启停/解析，真正的代码加载仍走各插件点既有路径
  （kernel.select_kernel、tool_registry、skill_packs 等），避免任意代码执行面。
- 热插拔：enable/disable 立即改变 resolve() 结果并留审计事件；
  core 内置插件（如自研内核兜底）不可停用，任一类至少保留一个已启用兜底，
  停用最后一个已启用插件被拒绝，禁止把平台停成无内核/无记忆状态。
- 版本兼容：插件声明 min/max 平台版本（SemVer），注册与启用时双检；
  不兼容可登记备查但不可启用，原因如实返回。
- 第三方审核红线（validate_manifest，任一命中即拒）：
  1. 申请永不授权工具（动钱/外发/发布/自由 SQL）直接拒；
  2. 声明绕网关/免审批/自动外发等禁止能力直接拒；
  3. 通配/admin 权限直接拒，权限必须逐项声明；
  4. 内核类必须声明 gateway_callback（工具回调授予网关）；
  5. 记忆类必须声明 employee_isolation（员工隔离）；
  6. 模型类必须声明数据出境口径 data_egress（none/allowlist）；
  7. 第三方必须有作者与开源许可证（白名单），入口点禁止
     subprocess/os.system/eval 等危险引用与 shell 元字符；
  8. 作者不可自审（与模板市场同一口径），审核通过前不可启用。

诚实边界：注册表为进程内状态（重启回内置种子，第三方登记不持久化，
随持久化批次接入 STATE）；外部内核适配器（Codex 等）登记为 planned
且默认停用，不冒充已接入；本模块不执行第三方代码。
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, Body, HTTPException

from app.employees.job_catalog import NEVER_GRANTED

ROOT = Path(__file__).resolve().parents[3]
PLATFORM_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()

CATEGORIES = ("kernel", "context", "memory", "tool", "skill", "model", "eval")
CATEGORY_LABELS = {
    "kernel": "内核", "context": "上下文", "memory": "记忆", "tool": "工具",
    "skill": "技能", "model": "模型", "eval": "评测",
}
SOURCES = ("builtin", "official", "third_party")
STATUSES = ("pending_review", "approved", "rejected", "planned")

# 禁止能力：声明即拒，治理红线不因插件失效
FORBIDDEN_CAPABILITIES = frozenset({
    "bypass_gateway", "disable_approval", "auto_send", "money_execute",
    "grant_self", "disable_audit", "raw_sql", "publish_direct",
})
# 第三方许可证白名单（借鉴铁律：接入前核许可证）
LICENSE_ALLOWLIST = frozenset({
    "MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "MPL-2.0",
})
_DANGEROUS_ENTRYPOINT = re.compile(
    r"(\bsubprocess\b|\bos\.system\b|\bos\.popen\b|(?<![\w.])eval(?![\w])|(?<![\w.])exec(?![\w])|"
    r"__import__|\bsocket\b|\bctypes\b|[;|&$`><\n])", re.IGNORECASE)
_SLUG = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def parse_semver(v: str) -> tuple[int, int, int] | None:
    m = _SEMVER.match((v or "").strip().lstrip("v"))
    return tuple(int(x) for x in m.groups()) if m else None  # type: ignore[return-value]


def check_compat(manifest: "PluginManifest",
                 platform_version: str = PLATFORM_VERSION) -> dict:
    """版本兼容检查：min ≤ 平台 ≤ max（max 可空=不限上界）。"""
    plat = parse_semver(platform_version)
    lo = parse_semver(manifest.min_platform_version) if manifest.min_platform_version else None
    hi = parse_semver(manifest.max_platform_version) if manifest.max_platform_version else None
    reasons: list[str] = []
    if plat is None:
        reasons.append(f"平台版本无法解析：{platform_version}")
    if manifest.min_platform_version and lo is None:
        reasons.append(f"min_platform_version 非 SemVer：{manifest.min_platform_version}")
    if manifest.max_platform_version and hi is None:
        reasons.append(f"max_platform_version 非 SemVer：{manifest.max_platform_version}")
    if plat and lo and plat < lo:
        reasons.append(f"需平台 ≥{manifest.min_platform_version}，当前 {platform_version}")
    if plat and hi and plat > hi:
        reasons.append(f"仅支持平台 ≤{manifest.max_platform_version}，当前 {platform_version}")
    return {"compatible": not reasons, "platform_version": platform_version,
            "reasons": reasons}


@dataclass
class PluginManifest:
    id: str
    name: str
    category: str
    version: str
    author: str = ""
    source: str = "third_party"
    description: str = ""
    entrypoint: str = ""           # module:attr 或 builtin:<name>，仅登记不执行
    capabilities: list[str] = field(default_factory=list)
    requested_tools: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    min_platform_version: str = ""
    max_platform_version: str = ""
    license: str = ""
    data_egress: str = ""          # model 类必填：none / allowlist
    core: bool = False             # core 内置不可停用/卸载
    priority: int = 100            # resolve 排序，越小越优先

    @classmethod
    def from_dict(cls, d: dict) -> "PluginManifest":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in (d or {}).items() if k in known})

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}  # type: ignore[attr-defined]


def validate_manifest(m: PluginManifest,
                      platform_version: str = PLATFORM_VERSION) -> dict:
    """第三方审核红线校验。返回 {ok, violations, warnings, compat}。"""
    v: list[str] = []
    w: list[str] = []
    if not _SLUG.match(m.id or ""):
        v.append("id 须为小写 slug（字母开头，字母/数字/-/_）")
    if not (m.name or "").strip():
        v.append("name 必填")
    if m.category not in CATEGORIES:
        v.append(f"category 须为七类之一：{'/'.join(CATEGORIES)}")
    if parse_semver(m.version) is None:
        v.append(f"version 须为 SemVer：{m.version}")
    if m.source not in SOURCES:
        v.append(f"source 须为 {'/'.join(SOURCES)}")
    # 红线1：永不授权工具
    bad_tools = sorted(set(m.requested_tools) & NEVER_GRANTED)
    if bad_tools:
        v.append(f"申请永不授权工具被拒：{', '.join(bad_tools)}（动钱/外发/发布/自由SQL永不授予）")
    # 红线2：禁止能力
    bad_caps = sorted(set(m.capabilities) & FORBIDDEN_CAPABILITIES)
    if bad_caps:
        v.append(f"声明禁止能力被拒：{', '.join(bad_caps)}（治理红线不因插件失效）")
    # 红线3：通配/admin 权限
    bad_perms = [p for p in m.permissions
                 if p.strip() in ("*", "admin", "root", "all") or p.strip().endswith(":*")]
    if bad_perms:
        v.append(f"通配/管理员权限被拒：{', '.join(bad_perms)}，权限须逐项声明")
    # 红线4/5/6：分类强制声明
    if m.category == "kernel" and "gateway_callback" not in m.capabilities:
        v.append("内核类必须声明 gateway_callback：工具执行回调授予网关")
    if m.category == "memory" and "employee_isolation" not in m.capabilities:
        v.append("记忆类必须声明 employee_isolation：员工记忆隔离")
    if m.category == "model" and m.data_egress not in ("none", "allowlist"):
        v.append("模型类必须声明 data_egress（none/allowlist）：数据出境口径")
    # 红线7：第三方作者/许可证/危险入口
    if m.source == "third_party":
        if not (m.author or "").strip():
            v.append("第三方插件必须声明 author")
        if m.license not in LICENSE_ALLOWLIST:
            v.append(f"第三方许可证须在白名单 {sorted(LICENSE_ALLOWLIST)}，当前：{m.license or '未声明'}")
        if m.entrypoint and _DANGEROUS_ENTRYPOINT.search(m.entrypoint):
            v.append("entrypoint 含危险引用/shell 元字符被拒")
        if m.entrypoint and not re.match(r"^[\w.]+:[\w.]+$", m.entrypoint):
            v.append("第三方 entrypoint 须为 module:attr 形式")
    if m.core and m.source != "builtin":
        v.append("只有 builtin 插件可标记 core")
    compat = check_compat(m, platform_version)
    if not compat["compatible"]:
        w.extend(compat["reasons"])  # 不兼容可登记、不可启用，不算红线拒
    return {"ok": not v, "violations": v, "warnings": w, "compat": compat}


class PluginError(ValueError):
    pass


@dataclass
class PluginRecord:
    manifest: PluginManifest
    status: str = "pending_review"   # pending_review/approved/rejected/planned
    enabled: bool = False
    reviewer: str = ""
    review_note: str = ""
    registered_at: float = field(default_factory=time.time)

    def to_dict(self, platform_version: str = PLATFORM_VERSION) -> dict:
        d = self.manifest.to_dict()
        d.update({
            "category_label": CATEGORY_LABELS.get(self.manifest.category, self.manifest.category),
            "status": self.status, "enabled": self.enabled,
            "reviewer": self.reviewer, "review_note": self.review_note,
            "compat": check_compat(self.manifest, platform_version),
        })
        return d


class PluginRegistry:
    """七类插件统一注册表：注册→审核→热插拔启停→resolve 解析，审计留痕。"""

    def __init__(self, platform_version: str = PLATFORM_VERSION) -> None:
        self.platform_version = platform_version
        self._lock = threading.RLock()
        self._records: dict[str, PluginRecord] = {}
        self._audit: list[dict] = []
        self._listeners: list[Callable[[dict], None]] = []

    # ---------------------------------------------------------- 内部
    def _log(self, action: str, plugin_id: str, actor: str, detail: str = "") -> dict:
        ev = {"seq": len(self._audit) + 1, "ts": time.time(), "action": action,
              "plugin_id": plugin_id, "actor": actor, "detail": detail}
        self._audit.append(ev)
        for fn in list(self._listeners):
            try:
                fn(dict(ev))
            except Exception:
                pass  # 监听者失败不阻断热插拔
        return ev

    def on_change(self, fn: Callable[[dict], None]) -> None:
        self._listeners.append(fn)

    def audit(self) -> list[dict]:
        with self._lock:
            return [dict(e) for e in self._audit]

    # ---------------------------------------------------------- 注册/审核
    def register(self, manifest: PluginManifest, actor: str = "") -> PluginRecord:
        """注册：红线校验不过直接拒；builtin 免审启用，第三方进待审核。"""
        with self._lock:
            result = validate_manifest(manifest, self.platform_version)
            if not result["ok"]:
                raise PluginError("；".join(result["violations"]))
            if manifest.id in self._records:
                raise PluginError(f"插件已注册：{manifest.id}（升级请先卸载或换 id）")
            if manifest.source == "builtin":
                rec = PluginRecord(manifest, status="approved", enabled=True,
                                   reviewer="builtin")
            else:
                rec = PluginRecord(manifest, status="pending_review", enabled=False)
            self._records[manifest.id] = rec
            self._log("register", manifest.id, actor or manifest.author,
                      f"{manifest.category}/{manifest.source} v{manifest.version}")
            return rec

    def _seed_planned(self, manifest: PluginManifest) -> PluginRecord:
        """登记 planned 适配器（未接入、默认停用、不冒充已接入）。"""
        with self._lock:
            rec = PluginRecord(manifest, status="planned", enabled=False)
            self._records[manifest.id] = rec
            return rec

    def review(self, plugin_id: str, reviewer: str, approve: bool,
               note: str = "") -> PluginRecord:
        with self._lock:
            rec = self._get(plugin_id)
            if rec.status != "pending_review":
                raise PluginError(f"插件不在待审核状态：{rec.status}")
            if reviewer and reviewer == rec.manifest.author:
                raise PluginError("作者不可自审")
            if not approve and not note.strip():
                raise PluginError("驳回必须给原因")
            rec.status = "approved" if approve else "rejected"
            rec.reviewer, rec.review_note = reviewer, note
            if not approve:
                rec.enabled = False
            self._log("approve" if approve else "reject", plugin_id, reviewer, note)
            return rec

    # ---------------------------------------------------------- 热插拔
    def set_enabled(self, plugin_id: str, enabled: bool, actor: str = "") -> PluginRecord:
        """热插拔启停：立即生效于 resolve()；core 不可停；每类至少留一启用。"""
        with self._lock:
            rec = self._get(plugin_id)
            if enabled:
                if rec.status == "planned":
                    raise PluginError("planned 适配器未接入，不可启用（不冒充已接入）")
                if rec.status != "approved":
                    raise PluginError(f"未审核通过不可启用：{rec.status}")
                compat = check_compat(rec.manifest, self.platform_version)
                if not compat["compatible"]:
                    raise PluginError("版本不兼容不可启用：" + "；".join(compat["reasons"]))
            else:
                if rec.manifest.core:
                    raise PluginError("core 内置插件不可停用（平台兜底）")
                peers = [r for r in self._records.values()
                         if r.manifest.category == rec.manifest.category
                         and r.enabled and r.manifest.id != plugin_id]
                if rec.enabled and not peers:
                    raise PluginError(
                        f"{CATEGORY_LABELS.get(rec.manifest.category)}类至少保留一个已启用插件")
            rec.enabled = enabled
            self._log("enable" if enabled else "disable", plugin_id, actor)
            return rec

    def unregister(self, plugin_id: str, actor: str = "") -> None:
        with self._lock:
            rec = self._get(plugin_id)
            if rec.manifest.source == "builtin" or rec.manifest.core:
                raise PluginError("内置插件不可卸载（可停用非 core 内置）")
            del self._records[plugin_id]
            self._log("unregister", plugin_id, actor)

    # ---------------------------------------------------------- 查询/解析
    def _get(self, plugin_id: str) -> PluginRecord:
        rec = self._records.get(plugin_id)
        if rec is None:
            raise PluginError(f"插件不存在：{plugin_id}")
        return rec

    def get(self, plugin_id: str) -> PluginRecord:
        with self._lock:
            return self._get(plugin_id)

    def list(self, category: str = "", status: str = "",
             enabled: bool | None = None) -> list[PluginRecord]:
        with self._lock:
            out = list(self._records.values())
        if category:
            out = [r for r in out if r.manifest.category == category]
        if status:
            out = [r for r in out if r.status == status]
        if enabled is not None:
            out = [r for r in out if r.enabled is enabled]
        return sorted(out, key=lambda r: (r.manifest.category,
                                          r.manifest.priority, r.manifest.id))

    def active(self, category: str) -> list[PluginRecord]:
        return self.list(category=category, enabled=True)

    def resolve(self, category: str) -> PluginRecord | None:
        """解析当前生效插件：已启用中 priority 最小者；无则 None（如实）。"""
        act = self.active(category)
        return act[0] if act else None

    def stats(self) -> dict:
        with self._lock:
            recs = list(self._records.values())
        return {
            "platform_version": self.platform_version,
            "total": len(recs),
            "enabled": sum(1 for r in recs if r.enabled),
            "by_category": {c: {"label": CATEGORY_LABELS[c],
                                "total": sum(1 for r in recs if r.manifest.category == c),
                                "enabled": sum(1 for r in recs
                                               if r.manifest.category == c and r.enabled),
                                "active": (self.resolve(c).manifest.id
                                           if self.resolve(c) else None)}
                            for c in CATEGORIES},
            "by_status": {s: sum(1 for r in recs if r.status == s) for s in STATUSES},
            "note": "进程内注册表；planned 为未接入适配器登记，不冒充已接入",
        }


def _builtin(manifest: PluginManifest) -> PluginManifest:
    manifest.source = "builtin"
    manifest.author = manifest.author or "StaffOS"
    manifest.license = manifest.license or "MIT"
    return manifest


def default_registry() -> PluginRegistry:
    """内置种子：如实登记现有实现；外部内核 planned 默认停用。"""
    reg = PluginRegistry()
    seeds = [
        _builtin(PluginManifest(
            id="kernel-self", name="StaffOS 规则编排内核", category="kernel",
            version="1.0.0", entrypoint="builtin:kernel.AgentKernel", core=True,
            priority=10, capabilities=["gateway_callback", "context_assembly"],
            description="规则编排+可选模型草拟（非模型推理循环），平台兜底内核")),
        _builtin(PluginManifest(
            id="context-window", name="上下文组装（固定序+证据隔离）", category="context",
            version="1.0.0", entrypoint="builtin:kernel.ContextWindow", core=True,
            priority=10, capabilities=["evidence_isolation", "grant_boundary_keep"],
            description="system→岗位→授予边界→记忆→证据隔离→历史，授予边界永不压缩")),
        _builtin(PluginManifest(
            id="memory-guarded", name="员工记忆仓（隔离+防投毒）", category="memory",
            version="1.0.0", entrypoint="builtin:kernel_deep.GuardedMemoryStore",
            core=True, priority=10,
            capabilities=["employee_isolation", "poisoning_scan", "quarantine"],
            description="按员工隔离、来源可信度、投毒信号隔离区")),
        _builtin(PluginManifest(
            id="tool-registry-builtin", name="内置工具注册表", category="tool",
            version="1.0.0", entrypoint="builtin:tool_registry.default_registry",
            core=True, priority=10,
            capabilities=["schema_check", "cost_risk_tier"],
            description="13 内置工具同名同价登记，永不授权工具不可授予备查")),
        _builtin(PluginManifest(
            id="skill-metric-analysis", name="数据指标分析技能包", category="skill",
            version="1.0.0", entrypoint="builtin:skill_packs.metric_analysis",
            priority=20, requested_tools=["metric_query"],
            description="预注册指标只读分析")),
        _builtin(PluginManifest(
            id="skill-content-creation", name="内容选题与草拟技能包", category="skill",
            version="1.0.0", entrypoint="builtin:skill_packs.content_creation",
            priority=20, requested_tools=["topic_search", "draft_write"],
            description="授权选题源只读，草拟待审批")),
        _builtin(PluginManifest(
            id="skill-operations-reporting", name="运营日报技能包", category="skill",
            version="1.0.0", entrypoint="builtin:skill_packs.operations_reporting",
            priority=20, requested_tools=["ops_data_read", "draft_write"],
            description="经营数据只读日报草拟")),
        _builtin(PluginManifest(
            id="model-openai-compatible", name="OpenAI 兼容模型适配", category="model",
            version="1.0.0", entrypoint="builtin:llm", priority=10,
            capabilities=["egress_allowlist", "fallback_retrieval"],
            data_egress="allowlist",
            description="env 配置、域名白名单出境、失败降级检索式草拟并标注")),
        _builtin(PluginManifest(
            id="eval-builtin", name="内置评测（金标/留出/对抗/门禁）", category="eval",
            version="1.0.0", entrypoint="builtin:evalkit+eval_run", core=True,
            priority=10, capabilities=["gold_set", "holdout", "adversarial", "ci_gate"],
            description="考试金标、留出集、对抗集、CI 门禁棘轮")),
    ]
    for m in seeds:
        reg.register(m, actor="builtin-seed")
    # Mem0 可选记忆插件：planned 登记（集成分析 2026-12-28；Apache-2.0
    # 可商用，有 key 薄适配、无 key 本地三层记忆兜底，真连进优化池）
    reg._seed_planned(PluginManifest(
        id="memory-mem0", name="Mem0 可选记忆插件", category="memory",
        version="0.1.0", author="StaffOS", source="official", priority=40,
        license="Apache-2.0",
        capabilities=["employee_isolation", "fact_extraction", "semantic_recall"],
        description="可选记忆层（mem0ai/mem0，Apache-2.0）：配 MEM0_API_KEY 或"
                    "自托管后薄适配；未接入前本地三层记忆兜底，不冒充已接入"))
    # 外部内核适配器：planned 登记，默认停用（与 kernel.KERNEL_ADAPTERS 口径一致）
    for pid, name in [("kernel-codex", "Codex"), ("kernel-claude-code", "Claude Code"),
                      ("kernel-opencode", "OpenCode"), ("kernel-pi", "Pi"),
                      ("kernel-hermes", "Hermes"),
                      ("kernel-deepseek-harness", "DeepSeek Harness")]:
        reg._seed_planned(PluginManifest(
            id=pid, name=f"{name} 内核适配器", category="kernel", version="0.1.0",
            author="StaffOS", source="official", priority=50,
            capabilities=["gateway_callback"],
            description="适配器规划中，未接入；接入前核许可证并过金标回归"))
    return reg


registry = default_registry()

router = APIRouter(prefix="/api/plugins", tags=["plugins"])


def _err(e: PluginError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(e))


@router.get("")
def list_plugins(category: str = "", status: str = "",
                 enabled: bool | None = None) -> dict:
    if category and category not in CATEGORIES:
        raise HTTPException(400, f"category 须为七类之一：{'/'.join(CATEGORIES)}")
    return {"plugins": [r.to_dict() for r in registry.list(category, status, enabled)],
            "stats": registry.stats()}


@router.get("/stats")
def plugin_stats() -> dict:
    return registry.stats()


@router.get("/audit")
def plugin_audit() -> dict:
    return {"audit": registry.audit()}


@router.get("/active/{category}")
def active_plugin(category: str) -> dict:
    if category not in CATEGORIES:
        raise HTTPException(400, f"category 须为七类之一：{'/'.join(CATEGORIES)}")
    rec = registry.resolve(category)
    return {"category": category, "label": CATEGORY_LABELS[category],
            "active": rec.to_dict() if rec else None,
            "enabled": [r.manifest.id for r in registry.active(category)]}


@router.post("/validate")
def validate_plugin(payload: dict = Body(...)) -> dict:
    """提交前预检：红线+版本兼容，不登记。"""
    return validate_manifest(PluginManifest.from_dict(payload))


@router.post("", status_code=201)
def register_plugin(payload: dict = Body(...)) -> dict:
    """第三方插件登记：红线不过 400；通过进待审核，不可直接启用。
    payload 里的 source 一律按 third_party 处理，防冒充 builtin 免审。"""
    manifest = PluginManifest.from_dict(payload)
    manifest.source = "third_party"
    manifest.core = False
    try:
        rec = registry.register(manifest, actor=manifest.author)
    except PluginError as e:
        raise _err(e)
    return rec.to_dict()


@router.post("/{plugin_id}/review")
def review_plugin(plugin_id: str, payload: dict = Body(...)) -> dict:
    try:
        rec = registry.review(plugin_id, str(payload.get("reviewer", "")),
                              bool(payload.get("approve")),
                              str(payload.get("note", "")))
    except PluginError as e:
        raise _err(e)
    return rec.to_dict()


@router.post("/{plugin_id}/enable")
def enable_plugin(plugin_id: str, payload: dict = Body(default={})) -> dict:
    try:
        rec = registry.set_enabled(plugin_id, True, str(payload.get("actor", "")))
    except PluginError as e:
        raise _err(e)
    return rec.to_dict()


@router.post("/{plugin_id}/disable")
def disable_plugin(plugin_id: str, payload: dict = Body(default={})) -> dict:
    try:
        rec = registry.set_enabled(plugin_id, False, str(payload.get("actor", "")))
    except PluginError as e:
        raise _err(e)
    return rec.to_dict()


@router.delete("/{plugin_id}")
def unregister_plugin(plugin_id: str) -> dict:
    try:
        registry.unregister(plugin_id)
    except PluginError as e:
        raise _err(e)
    return {"unregistered": plugin_id}
