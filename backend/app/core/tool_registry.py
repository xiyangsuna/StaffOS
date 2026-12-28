"""MCP 工具注册表（v0.7.0）：授予不能只是名字。

为什么独立成模块：网关校验「员工授予 ∩ 技能声明 ∩ 注册表」时，
注册表是唯一事实源——工具必须先注册（实现引用/入参 schema/成本/
风险等级/读写分级齐全）才可被授予；未注册、永不授权一律拒绝。
本模块只做注册与校验，不执行工具，执行仍走 gateway_call 唯一入口。
"""
from __future__ import annotations

import re
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

# 与 job_catalog.NEVER_GRANTED / AGENTS.md 红线保持一致；此处独立定义，
# 避免注册表反向依赖岗位目录（岗位目录将来改为从注册表派生）。
NEVER_GRANTED = frozenset({
    "refund_execute", "payment_execute", "price_change", "external_send",
    "sql_execute", "publish_execute", "post_payment",
})

RISK_LEVELS = ("low", "medium", "high", "critical")
# 读写分级：read 只读自动执行；draft_write 只写草稿；approval_write 写操作须审批
ACCESS_TIERS = ("read", "draft_write", "approval_write")
_NAME_RE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)+$")  # snake_case 动词_名词
_JSON_TYPES = {"string": str, "integer": int, "number": (int, float),
               "boolean": bool, "object": dict, "array": list}


class RegistryError(ValueError):
    """注册/校验失败，消息可直接给雇主看（友好中文）。"""


@dataclass(frozen=True)
class ToolSpec:
    """一个可注册工具的完整声明。implementation 为可调用对象或
    'module:attr' 引用字符串（MCP 适配器落地前用引用占位，禁止假实现）。"""
    name: str
    description: str
    implementation: Callable[..., Any] | str
    input_schema: Mapping[str, Any] = field(default_factory=dict)
    cost: int = 1                       # credits/次，预算台账按此扣
    risk_level: str = "low"
    access_tier: str = "read"
    grantable: bool = True              # False = 仅登记备查，永不可授予

    def __post_init__(self) -> None:
        if not _NAME_RE.match(self.name):
            raise RegistryError(f"工具名须为 snake_case 动词_名词：{self.name!r}")
        if not self.description.strip():
            raise RegistryError(f"工具 {self.name} 缺少说明")
        if not (callable(self.implementation)
                or (isinstance(self.implementation, str) and ":" in self.implementation)):
            raise RegistryError(f"工具 {self.name} 实现引用须为可调用对象或 'module:attr'")
        if self.cost < 0:
            raise RegistryError(f"工具 {self.name} 成本不能为负")
        if self.risk_level not in RISK_LEVELS:
            raise RegistryError(f"工具 {self.name} 风险等级非法：{self.risk_level}")
        if self.access_tier not in ACCESS_TIERS:
            raise RegistryError(f"工具 {self.name} 读写分级非法：{self.access_tier}")
        if self.name in NEVER_GRANTED and self.grantable:
            raise RegistryError(f"工具 {self.name} 在永不授权清单，只能以 grantable=False 登记")
        if self.access_tier != "read" and self.risk_level == "low":
            raise RegistryError(f"工具 {self.name} 为写操作，风险等级不得为 low")
        object.__setattr__(self, "input_schema", MappingProxyType(dict(self.input_schema)))

    @property
    def requires_approval(self) -> bool:
        return self.access_tier == "approval_write" or self.risk_level in ("high", "critical")

    def public(self) -> dict[str, Any]:
        """给前端/技能市场的公开视图，不暴露实现引用细节。"""
        return {"name": self.name, "description": self.description,
                "input_schema": dict(self.input_schema), "cost": self.cost,
                "risk_level": self.risk_level, "access_tier": self.access_tier,
                "grantable": self.grantable, "requires_approval": self.requires_approval}


@dataclass(frozen=True)
class CallDecision:
    allowed: bool
    reason: str = ""                    # 拒绝原因（中文，可审计）；允许时为空
    cost: int = 0
    requires_approval: bool = False


class ToolRegistry:
    """线程安全的工具注册表。默认拒绝：查不到即不可授予、不可调用。"""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self._lock = threading.RLock()

    # ---------- 注册 ----------
    def register(self, spec: ToolSpec, *, replace: bool = False) -> ToolSpec:
        with self._lock:
            if spec.name in self._tools and not replace:
                raise RegistryError(f"工具已注册：{spec.name}（覆盖须显式 replace=True）")
            self._tools[spec.name] = spec
            return spec

    def unregister(self, name: str) -> bool:
        with self._lock:
            return self._tools.pop(name, None) is not None

    # ---------- 查询 ----------
    def get(self, name: str) -> ToolSpec | None:
        with self._lock:
            return self._tools.get(name)

    def __contains__(self, name: str) -> bool:
        return self.get(name) is not None

    def __len__(self) -> int:
        with self._lock:
            return len(self._tools)

    def list(self, *, risk_level: str | None = None,
             access_tier: str | None = None, grantable_only: bool = False) -> list[ToolSpec]:
        with self._lock:
            specs = list(self._tools.values())
        return [s for s in specs
                if (risk_level is None or s.risk_level == risk_level)
                and (access_tier is None or s.access_tier == access_tier)
                and (not grantable_only or s.grantable)]

    def cost_of(self, name: str) -> int:
        spec = self.get(name)
        if spec is None:
            raise RegistryError(f"工具未注册：{name}")
        return spec.cost

    # ---------- 授予校验与求交 ----------
    def validate_grant(self, tools: Iterable[str]) -> list[str]:
        """返回授予清单的问题列表（空 = 可授予）。未注册不可授予（v0.7 门禁）。"""
        problems = []
        for name in dict.fromkeys(tools):  # 去重保序
            if name in NEVER_GRANTED:
                problems.append(f"{name}：永不授权")
            elif (spec := self.get(name)) is None:
                problems.append(f"{name}：未注册")
            elif not spec.grantable:
                problems.append(f"{name}：已登记但不可授予")
        return problems

    def intersect(self, grant_tools: Iterable[str],
                  skill_declared: Iterable[str] | None = None) -> list[str]:
        """有效工具 = 员工授予 ∩ 技能声明（给了才交）∩ 注册表可授予。
        保持授予清单顺序；永不授权/未注册静默剔除（网关拦截时另行审计）。"""
        declared = None if skill_declared is None else set(skill_declared)
        effective = []
        for name in dict.fromkeys(grant_tools):
            spec = self.get(name)
            if spec is None or not spec.grantable or name in NEVER_GRANTED:
                continue
            if declared is not None and name not in declared:
                continue
            effective.append(name)
        return effective

    # ---------- 调用前校验（网关执行前调用，不执行工具本身） ----------
    def validate_call(self, name: str, args: Mapping[str, Any] | None = None,
                      *, grant_tools: Iterable[str],
                      skill_declared: Iterable[str] | None = None,
                      approval_mode: str = "per_item",
                      enabled_high_risk: Iterable[str] = ()) -> CallDecision:
        # 高风险开关由雇主开启的工具放行到后续授予校验；默认空集=旧语义全拒
        if name in NEVER_GRANTED and name not in set(enabled_high_risk):
            return CallDecision(False, f"{name} 在高风险清单且雇主开关未开启，系统级拒绝")
        spec = self.get(name)
        if spec is None:
            return CallDecision(False, f"工具未注册：{name}")
        if not spec.grantable and name not in set(enabled_high_risk):
            return CallDecision(False, f"工具不可授予：{name}")
        if name not in set(grant_tools):
            return CallDecision(False, f"员工未被授予工具：{name}")
        if skill_declared is not None and name not in set(skill_declared):
            return CallDecision(False, f"技能包未声明工具：{name}")
        problem = _validate_args(spec, dict(args or {}))
        if problem:
            return CallDecision(False, problem)
        needs = spec.requires_approval and approval_mode == "per_item"
        return CallDecision(True, "", spec.cost, needs)


def _validate_args(spec: ToolSpec, args: dict[str, Any]) -> str:
    """JSON-Schema-lite：required / type / additionalProperties=False。
    完整 schema 校验将来借 jsonschema（借用铁律），此处只覆盖注册表自有字段。"""
    schema = spec.input_schema
    props: Mapping[str, Any] = schema.get("properties", {})
    for key in schema.get("required", []):
        if key not in args:
            return f"工具 {spec.name} 缺少必填参数：{key}"
    if schema.get("additionalProperties") is False:
        extra = sorted(set(args) - set(props))
        if extra:
            return f"工具 {spec.name} 不接受参数：{', '.join(extra)}"
    for key, value in args.items():
        expected = (props.get(key) or {}).get("type")
        py_type = _JSON_TYPES.get(expected or "")
        # bool 是 int 子类，integer/number 须排除 bool
        if py_type and (not isinstance(value, py_type)
                        or (expected in ("integer", "number") and isinstance(value, bool))):
            return f"工具 {spec.name} 参数 {key} 类型应为 {expected}"
    return ""


def _schema(**props: str) -> dict[str, Any]:
    return {"type": "object", "additionalProperties": False,
            "required": list(props),
            "properties": {k: {"type": v} for k, v in props.items()}}


def default_registry() -> ToolRegistry:
    """内置工具种子：与 job_catalog.TOOL_COST 同名同价，实现引用指向现有
    执行路径（builtin:<tool>，由网关分发）；永不授权工具以不可授予登记备查。"""
    reg = ToolRegistry()
    seeds = [
        # name, 说明, schema, cost, risk, tier
        ("kb_search", "检索本店知识库", _schema(query="string"), 1, "low", "read"),
        ("order_lookup", "查询订单", _schema(order_id="string"), 1, "low", "read"),
        ("ticket_create", "创建工单草稿", _schema(title="string"), 2, "medium", "draft_write"),
        ("crm_read", "只读本团队 CRM 线索", _schema(query="string"), 1, "low", "read"),
        ("note_extract", "会议纪要抽取", _schema(text="string"), 1, "low", "read"),
        ("reminder_create", "创建跟进提醒", _schema(text="string"), 1, "medium", "draft_write"),
        ("metric_query", "预注册指标只读查询", _schema(metric="string"), 1, "low", "read"),
        ("topic_search", "授权选题源检索", _schema(query="string"), 1, "low", "read"),
        ("draft_write", "写草稿（不发布）", _schema(text="string"), 1, "medium", "draft_write"),
        ("ops_data_read", "只读经营数据", _schema(query="string"), 1, "low", "read"),
        ("invoice_parse", "票据解析", _schema(text="string"), 1, "low", "read"),
        ("payment_match", "回款认领候选匹配", _schema(text="string"), 1, "medium", "draft_write"),
        ("policy_search", "制度库检索", _schema(query="string"), 1, "low", "read"),
    ]
    for name, desc, schema, cost, risk, tier in seeds:
        reg.register(ToolSpec(name, desc, f"builtin:{name}", schema, cost, risk, tier))
    for name in sorted(NEVER_GRANTED):
        reg.register(ToolSpec(name, "永不授权（动钱/外发/发布/自由 SQL）",
                              f"builtin:{name}", {}, 0, "critical",
                              "approval_write", grantable=False))
    return reg
