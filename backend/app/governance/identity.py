"""StaffOS v0.6.0 身份与权限：雇主/团队/成员、对象级权限、授予有效期与撤销。

为什么自研薄层：身份认证（登录/令牌）后续借成熟实现，本模块只做无成熟
产品覆盖的业务授权语义——数字员工归属、团队角色、能力授予有效期。
默认拒绝：任何未显式授予的访问一律拒绝并留审计，越权零下游。
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum


class Role(str, Enum):
    OWNER = "owner"      # 雇主本人：全部权限，含撤销授予与成员管理
    ADMIN = "admin"      # 团队管理员：雇佣/派活/审批，不可转让所有权
    MEMBER = "member"    # 成员：派活与查看，不可改授予
    VIEWER = "viewer"    # 只读：仅查看


# 角色能力矩阵：动作 -> 允许的最低角色集合（显式列举，未列即拒绝）
_ROLE_ACTIONS: dict[Role, frozenset[str]] = {
    Role.OWNER: frozenset({"view", "dispatch", "approve", "hire", "grant", "revoke", "manage_members", "transfer"}),
    Role.ADMIN: frozenset({"view", "dispatch", "approve", "hire", "grant", "revoke"}),
    Role.MEMBER: frozenset({"view", "dispatch"}),
    Role.VIEWER: frozenset({"view"}),
}


class PermissionDenied(Exception):
    """越权拒绝：携带原因码，供网关审计与前端友好提示。"""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Employer:
    id: str
    name: str


@dataclass
class Team:
    id: str
    employer_id: str
    name: str
    members: dict[str, Role] = field(default_factory=dict)  # member_id -> role


@dataclass
class Grant:
    """能力授予记录：工具白名单 + 有效期 + 撤销标记。"""
    id: str
    employee_id: str
    tools: frozenset[str]
    issued_by: str
    issued_at: float
    expires_at: float | None = None   # None = 长期有效（仍可撤销）
    revoked_at: float | None = None
    revoked_by: str | None = None

    def is_active(self, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        if self.revoked_at is not None:
            return False
        return self.expires_at is None or now < self.expires_at


@dataclass
class OwnedObject:
    """对象级权限载体：员工/任务/知识库等资源归属团队。"""
    id: str
    kind: str          # employee / task / knowledge / ...
    team_id: str


class IdentityStore:
    """内存身份仓（v0.5 数据地基落地后换 SQLite 适配，接口不变）。"""

    def __init__(self) -> None:
        self.employers: dict[str, Employer] = {}
        self.teams: dict[str, Team] = {}
        self.objects: dict[str, OwnedObject] = {}
        self.grants: dict[str, Grant] = {}
        self.audit: list[dict] = []

    def _audit(self, event: str, **kw) -> None:
        self.audit.append({"event": event, "ts": time.time(), **kw})

    # ---- 雇主 / 团队 / 成员 ----
    def create_employer(self, name: str) -> Employer:
        emp = Employer(id="employer-" + uuid.uuid4().hex[:8], name=name)
        self.employers[emp.id] = emp
        return emp

    def create_team(self, employer_id: str, name: str, owner_member_id: str) -> Team:
        if employer_id not in self.employers:
            raise PermissionDenied("employer_not_found")
        team = Team(id="team-" + uuid.uuid4().hex[:8], employer_id=employer_id,
                    name=name, members={owner_member_id: Role.OWNER})
        self.teams[team.id] = team
        self._audit("team_created", team=team.id, employer=employer_id)
        return team

    def add_member(self, team_id: str, actor_id: str, member_id: str, role: Role) -> None:
        self.require(team_id, actor_id, "manage_members")
        self.teams[team_id].members[member_id] = role
        self._audit("member_added", team=team_id, member=member_id, role=role.value, by=actor_id)

    def remove_member(self, team_id: str, actor_id: str, member_id: str) -> None:
        self.require(team_id, actor_id, "manage_members")
        team = self.teams[team_id]
        if team.members.get(member_id) is Role.OWNER:
            raise PermissionDenied("cannot_remove_owner")
        team.members.pop(member_id, None)
        self._audit("member_removed", team=team_id, member=member_id, by=actor_id)

    def role_of(self, team_id: str, member_id: str) -> Role | None:
        team = self.teams.get(team_id)
        return team.members.get(member_id) if team else None

    # ---- 对象级权限 ----
    def register_object(self, kind: str, team_id: str, object_id: str | None = None) -> OwnedObject:
        if team_id not in self.teams:
            raise PermissionDenied("team_not_found")
        obj = OwnedObject(id=object_id or f"{kind}-" + uuid.uuid4().hex[:8], kind=kind, team_id=team_id)
        self.objects[obj.id] = obj
        return obj

    def can(self, team_id: str, member_id: str, action: str) -> bool:
        role = self.role_of(team_id, member_id)
        return role is not None and action in _ROLE_ACTIONS[role]

    def require(self, team_id: str, member_id: str, action: str) -> None:
        if not self.can(team_id, member_id, action):
            self._audit("permission_denied", team=team_id, member=member_id, action=action)
            raise PermissionDenied(f"denied:{action}")

    def require_object(self, object_id: str, member_id: str, action: str) -> OwnedObject:
        """对象级校验：跨团队访问默认拒绝（防 IDOR），不存在与无权同码不泄漏。"""
        obj = self.objects.get(object_id)
        if obj is None or not self.can(obj.team_id, member_id, action):
            self._audit("object_denied", object=object_id, member=member_id, action=action)
            raise PermissionDenied("object_denied")
        return obj

    # ---- 授予有效期与撤销 ----
    def issue_grant(self, team_id: str, actor_id: str, employee_id: str,
                    tools: list[str], ttl_seconds: float | None = None,
                    never_granted: frozenset[str] = frozenset()) -> Grant:
        self.require(team_id, actor_id, "grant")
        bad = [t for t in tools if t in never_granted]
        if bad:  # 永不授权在授予层先拦一道，网关再拦一道
            self._audit("grant_denied_never", employee=employee_id, tools=bad, by=actor_id)
            raise PermissionDenied("never_granted:" + ",".join(sorted(bad)))
        now = time.time()
        grant = Grant(id="grant-" + uuid.uuid4().hex[:8], employee_id=employee_id,
                      tools=frozenset(tools), issued_by=actor_id, issued_at=now,
                      expires_at=None if ttl_seconds is None else now + ttl_seconds)
        self.grants[grant.id] = grant
        self._audit("grant_issued", grant=grant.id, employee=employee_id, by=actor_id,
                    expires_at=grant.expires_at)
        return grant

    def revoke_grant(self, team_id: str, actor_id: str, grant_id: str) -> Grant:
        self.require(team_id, actor_id, "revoke")
        grant = self.grants.get(grant_id)
        if grant is None:
            raise PermissionDenied("grant_not_found")
        if grant.revoked_at is None:  # 幂等：重复撤销不改首次撤销记录
            grant.revoked_at = time.time()
            grant.revoked_by = actor_id
            self._audit("grant_revoked", grant=grant_id, by=actor_id)
        return grant

    def active_tools(self, employee_id: str, now: float | None = None) -> frozenset[str]:
        """员工当前有效工具集：未过期且未撤销的授予并集；无授予 = 空集（默认拒绝）。"""
        tools: set[str] = set()
        for g in self.grants.values():
            if g.employee_id == employee_id and g.is_active(now):
                tools |= g.tools
        return frozenset(tools)

    def check_tool(self, employee_id: str, tool: str, now: float | None = None) -> None:
        if tool not in self.active_tools(employee_id, now):
            self._audit("tool_denied", employee=employee_id, tool=tool)
            raise PermissionDenied(f"tool_not_granted:{tool}")
