"""v0.6.0 身份与权限测试：角色矩阵、对象级隔离、授予有效期/撤销、默认拒绝。"""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.identity import IdentityStore, PermissionDenied, Role  # noqa: E402


@pytest.fixture()
def store():
    s = IdentityStore()
    emp = s.create_employer("示例雇主")
    team = s.create_team(emp.id, "示例团队", owner_member_id="boss")
    s.add_member(team.id, "boss", "admin1", Role.ADMIN)
    s.add_member(team.id, "boss", "member1", Role.MEMBER)
    s.add_member(team.id, "boss", "viewer1", Role.VIEWER)
    s.team_id = team.id
    return s


def test_role_matrix(store):
    t = store.team_id
    assert store.can(t, "boss", "manage_members")
    assert store.can(t, "admin1", "grant") and not store.can(t, "admin1", "manage_members")
    assert store.can(t, "member1", "dispatch") and not store.can(t, "member1", "approve")
    assert store.can(t, "viewer1", "view") and not store.can(t, "viewer1", "dispatch")
    assert not store.can(t, "stranger", "view")  # 非成员默认拒绝


def test_object_isolation(store):
    obj = store.register_object("employee", store.team_id, "emp-1")
    assert store.require_object("emp-1", "member1", "view") is obj
    emp2 = store.create_employer("另一雇主")
    store.create_team(emp2.id, "另一团队", owner_member_id="other_boss")
    with pytest.raises(PermissionDenied):
        store.require_object("emp-1", "other_boss", "view")  # 跨团队 IDOR 拦截
    with pytest.raises(PermissionDenied):
        store.require_object("emp-nonexistent", "boss", "view")


def test_grant_expiry_and_revoke(store):
    t = store.team_id
    g = store.issue_grant(t, "admin1", "emp-1", ["kb_search"], ttl_seconds=60)
    assert store.active_tools("emp-1") == frozenset({"kb_search"})
    assert store.active_tools("emp-1", now=time.time() + 61) == frozenset()  # 过期失效
    store.revoke_grant(t, "boss", g.id)
    assert store.active_tools("emp-1") == frozenset()
    again = store.revoke_grant(t, "boss", g.id)  # 幂等撤销
    assert again.revoked_by == "boss"


def test_never_granted_and_default_deny(store):
    with pytest.raises(PermissionDenied):
        store.issue_grant(store.team_id, "boss", "emp-1", ["refund_execute"],
                          never_granted=frozenset({"refund_execute"}))
    with pytest.raises(PermissionDenied):
        store.check_tool("emp-1", "kb_search")  # 无授予默认拒绝
    with pytest.raises(PermissionDenied):
        store.issue_grant(store.team_id, "member1", "emp-1", ["kb_search"])  # 成员无授予权


def test_member_management_guard(store):
    with pytest.raises(PermissionDenied):
        store.remove_member(store.team_id, "boss", "boss")  # 不可移除 owner
    with pytest.raises(PermissionDenied):
        store.add_member(store.team_id, "admin1", "x", Role.MEMBER)
    assert any(a["event"] == "permission_denied" for a in store.audit)
