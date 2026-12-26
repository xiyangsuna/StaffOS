import sys

import pytest

sys.path.insert(0, "backend")
from app.job_catalog import NEVER_GRANTED as CATALOG_NEVER
from app.job_catalog import TOOL_COST
from app.tool_registry import (
    NEVER_GRANTED, RegistryError, ToolRegistry, ToolSpec, default_registry,
)


def _spec(name="demo_read", **kw):
    return ToolSpec(name, "演示工具", "builtin:demo_read", **kw)


def test_register_query_and_duplicate_guard():
    reg = ToolRegistry()
    reg.register(_spec())
    assert "demo_read" in reg and len(reg) == 1
    assert reg.get("demo_read").cost == 1 and reg.cost_of("demo_read") == 1
    assert reg.get("nope_read") is None
    with pytest.raises(RegistryError):
        reg.register(_spec())
    reg.register(_spec(cost=3), replace=True)
    assert reg.cost_of("demo_read") == 3
    assert reg.unregister("demo_read") and len(reg) == 0
    with pytest.raises(RegistryError):
        reg.cost_of("demo_read")


def test_spec_validation_rejects_bad_declarations():
    with pytest.raises(RegistryError):
        _spec("BadName")                                  # 非 snake_case
    with pytest.raises(RegistryError):
        ToolSpec("demo_read", " ", "builtin:x")           # 无说明
    with pytest.raises(RegistryError):
        ToolSpec("demo_read", "x", "no-colon-ref")        # 实现引用非法
    with pytest.raises(RegistryError):
        _spec(cost=-1)
    with pytest.raises(RegistryError):
        _spec(risk_level="extreme")
    with pytest.raises(RegistryError):
        _spec(access_tier="write")                        # 分级非法
    with pytest.raises(RegistryError):
        _spec(access_tier="draft_write")                  # 写操作风险不得 low
    with pytest.raises(RegistryError):
        ToolSpec("refund_execute", "退款", "builtin:x")   # 永不授权不可授予
    ok = ToolSpec("refund_execute", "退款", "builtin:x",
                  risk_level="critical", access_tier="approval_write", grantable=False)
    assert not ok.grantable and ok.requires_approval


def test_default_registry_matches_catalog():
    reg = default_registry()
    # 与现有岗位目录同名同价，避免双事实源漂移
    for name, cost in TOOL_COST.items():
        spec = reg.get(name)
        assert spec is not None and spec.grantable and spec.cost == cost
    assert NEVER_GRANTED == CATALOG_NEVER
    for name in NEVER_GRANTED:
        spec = reg.get(name)
        assert spec is not None and not spec.grantable and spec.risk_level == "critical"
    assert len(reg.list(grantable_only=True)) == len(TOOL_COST)
    assert {s.name for s in reg.list(access_tier="draft_write")} == {
        "ticket_create", "reminder_create", "draft_write", "payment_match"}
    assert reg.get("kb_search").public()["requires_approval"] is False
    assert "implementation" not in reg.get("kb_search").public()


def test_validate_grant_unregistered_and_never():
    reg = default_registry()
    assert reg.validate_grant(["kb_search", "order_lookup"]) == []
    problems = reg.validate_grant(["kb_search", "ghost_tool", "refund_execute", "ghost_tool"])
    assert problems == ["ghost_tool：未注册", "refund_execute：永不授权"]


def test_intersect_grant_skill_registry():
    reg = default_registry()
    grant = ["kb_search", "ticket_create", "refund_execute", "ghost_tool", "kb_search"]
    assert reg.intersect(grant) == ["kb_search", "ticket_create"]
    assert reg.intersect(grant, skill_declared=["ticket_create", "order_lookup"]) == ["ticket_create"]
    assert reg.intersect(grant, skill_declared=[]) == []
    assert reg.intersect([]) == []


def test_validate_call_paths():
    reg = default_registry()
    grant = ["kb_search", "ticket_create"]
    ok = reg.validate_call("kb_search", {"query": "退货"}, grant_tools=grant)
    assert ok.allowed and ok.cost == 1 and not ok.requires_approval
    draft = reg.validate_call("ticket_create", {"title": "跟进"}, grant_tools=grant)
    assert draft.allowed and draft.cost == 2 and not draft.requires_approval

    denied = [
        reg.validate_call("refund_execute", {}, grant_tools=["refund_execute"]),
        reg.validate_call("ghost_tool", {}, grant_tools=["ghost_tool"]),
        reg.validate_call("order_lookup", {"order_id": "1"}, grant_tools=grant),
        reg.validate_call("kb_search", {"query": "x"}, grant_tools=grant, skill_declared=[]),
        reg.validate_call("kb_search", {}, grant_tools=grant),                     # 缺必填
        reg.validate_call("kb_search", {"query": 1}, grant_tools=grant),          # 类型错
        reg.validate_call("kb_search", {"query": "x", "evil": 1}, grant_tools=grant),
    ]
    assert all(not d.allowed and d.reason for d in denied)


def test_validate_call_approval_tier_and_mode():
    reg = ToolRegistry()
    reg.register(ToolSpec("price_update", "改价草稿审批", "builtin:price_update",
                          {"type": "object", "required": ["price"],
                           "properties": {"price": {"type": "number"}}},
                          cost=5, risk_level="high", access_tier="approval_write"))
    per_item = reg.validate_call("price_update", {"price": 9.9}, grant_tools=["price_update"])
    assert per_item.allowed and per_item.requires_approval and per_item.cost == 5
    none_mode = reg.validate_call("price_update", {"price": 9.9},
                                  grant_tools=["price_update"], approval_mode="none")
    assert none_mode.allowed and not none_mode.requires_approval
    bad_bool = reg.validate_call("price_update", {"price": True}, grant_tools=["price_update"])
    assert not bad_bool.allowed  # bool 不得冒充 number
