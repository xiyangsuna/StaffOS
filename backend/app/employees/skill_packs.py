"""内置技能包仅复用现有岗位；工具执行和实际授予仍由网关管理。"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Collection
from dataclasses import dataclass
from types import MappingProxyType

APPROVAL_RANK = {"none": 0, "session": 1, "per_item": 2}
_DEFAULT_SCOPE = "本店知识库与订单（只读）"
_UNAVAILABLE = "岗位或技能包不可用，请从目录中重新选择。"


@dataclass(frozen=True)
class SkillPack:
    id: str
    version: str
    name: str
    template_id: str
    data_scope: str
    minimum_approval: str


_PACKS = MappingProxyType({pack.id: pack for pack in (
    SkillPack("metric_analysis", "v1", "数据指标分析", "data_analyst",
              "预注册指标（只读；示例，可整体替换）", "none"),
    SkillPack("content_creation", "v1", "内容选题与草拟", "content_assistant",
              "授权选题源（只读；示例，可整体替换）", "per_item"),
    SkillPack("operations_reporting", "v1", "运营日报", "operations_assistant",
              "经营数据（只读；示例，可整体替换）", "per_item"),
)})
_PACK_BY_ROLE = MappingProxyType({pack.template_id: pack for pack in _PACKS.values()})
_BASE_SCOPES = MappingProxyType({
    "customer_service": f"{_DEFAULT_SCOPE}（示例，可整体替换）",
    "sales_assistant": "本团队 CRM 线索（只读；示例，可整体替换）",
    "finance_assistant": "回款流水（只读；示例，可整体替换）与票据原文",
    "admin_assistant": "制度库（只读；示例，可整体替换）与会议纪要原文",
})


@dataclass(frozen=True)
class Composition:
    pack_ids: tuple[str, ...]
    tools: tuple[str, ...]
    approval_floor: str
    data_scope: str
    role_ids: tuple[str, ...]
    pack_roles: dict[str, str]

    def exam_key(self, grant: dict) -> str:
        # 授予工具按集合生效；只调整排列顺序不应撤销考试资格。
        effective_grant = dict(grant)
        if "tools" in effective_grant:
            effective_grant["tools"] = sorted(set(effective_grant["tools"]))
        payload = {
            "packs": [(pack_id, _PACKS[pack_id].version, self.pack_roles[pack_id]) for pack_id in self.pack_ids],
            "roles": self.role_ids,
            "tools": sorted(set(self.tools)),
            "approval_floor": self.approval_floor,
            "data_scope": self.data_scope,
            "grant": effective_grant,
        }
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _template_tools(template_id: str, templates: dict[str, dict]) -> tuple[str, ...]:
    template = templates.get(template_id)
    if not isinstance(template, dict) or not template.get("hireable", True):
        raise ValueError(_UNAVAILABLE)
    tools = template.get("tools")
    if not isinstance(tools, (list, tuple)) or any(not isinstance(tool, str) or not tool for tool in tools):
        raise ValueError(_UNAVAILABLE)
    return tuple(tools)


def catalog(templates: dict[str, dict]) -> list[dict]:
    return [
        {"id": pack.id, "version": pack.version, "name": pack.name,
         "template_id": pack.template_id, "tools": list(_template_tools(pack.template_id, templates)),
         "data_scope": pack.data_scope, "minimum_approval": pack.minimum_approval}
        for pack in _PACKS.values()
    ]


def compose(
    template_id: str,
    selected_ids: list[str],
    templates: dict[str, dict],
    registered_tools: Collection[str],
    never_granted: Collection[str],
) -> Composition:
    pack_ids = tuple(dict.fromkeys(selected_ids))
    if any(pack_id not in _PACKS for pack_id in pack_ids):
        raise ValueError(_UNAVAILABLE)
    packs = tuple(_PACKS[pack_id] for pack_id in pack_ids)
    pack_roles = {pack.id: pack.template_id for pack in packs}
    role_ids = tuple(dict.fromkeys((template_id, *pack_roles.values())))
    tools = tuple(dict.fromkeys(tool for role in role_ids for tool in _template_tools(role, templates)))
    # 不能静默过滤坏声明，否则会让一份不完整的授予看起来已获准。
    if any(tool in never_granted or tool not in registered_tools for tool in tools):
        raise ValueError(_UNAVAILABLE)
    if not packs:
        return Composition(pack_ids, tools, "none", _DEFAULT_SCOPE, role_ids, pack_roles)

    base_pack = _PACK_BY_ROLE.get(template_id)
    base_scope = base_pack.data_scope if base_pack else _BASE_SCOPES.get(template_id)
    if base_scope is None:
        raise ValueError(_UNAVAILABLE)
    scopes = dict.fromkeys((base_scope, *(pack.data_scope for pack in packs)))
    floors = (base_pack.minimum_approval if base_pack else "none", *(pack.minimum_approval for pack in packs))
    approval_floor = max(floors, key=APPROVAL_RANK.__getitem__)
    return Composition(pack_ids, tools, approval_floor, "；".join(scopes), role_ids, pack_roles)
