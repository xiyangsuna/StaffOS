"""v0.18 计费结算引擎：计量、套餐额度、账单、超额拦截、退款/冲正。

边界（与现有 /api/billing 台账一致）：
- 只记账，不接真实支付：collect_payment 明确抛 PaymentNotConnected，
  账单 payment_status 恒为 pending_offline（线下/人工结算）。
- 金额一律整数分（cents），credits 为整数，避免浮点误差。
- 示例定价可整体替换（DEFAULT_PLANS 标注示例），引擎不硬编码业务价格逻辑，
  调用方也可注入自己的套餐表。
- 与 main.py 解耦：本模块不 import 现有状态，接入时由调用方把
  gateway 的 ledger 条目喂给 record_usage，或在执行前先 authorize。
"""
from __future__ import annotations

import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from threading import RLock


class BillingError(ValueError):
    """计费参数/状态错误（未知套餐、重复订阅、退款超额等）。"""


class QuotaExceeded(BillingError):
    """超额拦截：本次计量会突破套餐额度/硬上限，执行前应拒绝。"""

    def __init__(self, account_id: str, used: int, requested: int, limit: int):
        super().__init__(
            f"额度超限（账户 {account_id} 已用 {used} + 本次 {requested} > 上限 {limit} credits）")
        self.account_id, self.used, self.requested, self.limit = account_id, used, requested, limit


class PaymentNotConnected(BillingError):
    """真实支付未接入：只记账，不收款。"""


@dataclass(frozen=True)
class Plan:
    id: str
    name: str
    monthly_fee_cents: int          # 套餐月费（分）
    included_credits: int           # 套餐内含 credits
    overage_rate_cents: int = 0     # 超额每 credit 单价（分）；0=不允许超额计费
    hard_cap_credits: int | None = None  # 硬上限（防失控）；None=仅受 allow_overage 约束
    employee_limit: int | None = None    # 可计量员工数上限；None=不限

    @property
    def allow_overage(self) -> bool:
        return self.overage_rate_cents > 0

    @property
    def limit(self) -> int | None:
        """可计量的 credits 上限；None 表示可无限超额（按单价计费）。"""
        if self.hard_cap_credits is not None:
            return self.hard_cap_credits
        return None if self.allow_overage else self.included_credits


# 示例定价（可整体替换）：单价与现有台账 amount_estimate=credits*0.1 元对齐。
DEFAULT_PLANS: dict[str, Plan] = {
    "trial": Plan("trial", "试用版（示例）", 0, included_credits=100,
                  overage_rate_cents=0, employee_limit=1),
    "standard": Plan("standard", "标准版（示例）", 29900, included_credits=3000,
                     overage_rate_cents=10, hard_cap_credits=10000, employee_limit=10),
    "team": Plan("team", "团队版（示例）", 99900, included_credits=15000,
                 overage_rate_cents=8, hard_cap_credits=50000),
}


@dataclass
class Subscription:
    account_id: str
    plan_id: str
    period: str                     # 计费周期，如 "2026-12"
    created_at: float = field(default_factory=time.time)


@dataclass
class UsageRecord:
    id: str
    account_id: str
    employee_id: str
    task_id: str
    credits: int
    tool: str = ""
    period: str = ""
    idempotency_key: str | None = None
    reversed: bool = False
    ts: float = field(default_factory=time.time)


@dataclass
class Adjustment:
    """退款（refund，退钱）或冲正（reversal，冲掉一笔计量）。只记账。"""
    id: str
    account_id: str
    kind: str                       # refund / reversal
    amount_cents: int               # 正数表示冲减金额
    reason: str
    invoice_id: str | None = None
    usage_id: str | None = None
    credits: int = 0                # 冲正时恢复的额度
    ts: float = field(default_factory=time.time)


@dataclass
class Invoice:
    id: str
    account_id: str
    period: str
    plan_id: str
    lines: list[dict]               # 明细行：base/usage/overage/adjustment
    total_cents: int
    status: str = "issued"          # issued（已出账）；无真实支付，不进入 paid
    payment_status: str = "pending_offline"
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {"id": self.id, "account_id": self.account_id, "period": self.period,
                "plan_id": self.plan_id, "lines": self.lines,
                "total_cents": self.total_cents, "status": self.status,
                "payment_status": self.payment_status,
                "note": "只记账，示例定价，不真实收款"}


class BillingEngine:
    """线程安全的内存计费引擎；持久化由接入层负责（可序列化各记录）。"""

    def __init__(self, plans: dict[str, Plan] | None = None):
        self.plans = dict(plans or DEFAULT_PLANS)
        self._lock = RLock()
        self.subscriptions: dict[str, Subscription] = {}   # account_id -> sub
        self.usage: dict[str, UsageRecord] = {}
        self._by_idempotency: dict[str, str] = {}
        self.adjustments: list[Adjustment] = []
        self.invoices: dict[str, Invoice] = {}
        self._invoice_by_period: dict[tuple[str, str], str] = {}

    # ---------------------------------------------------------- 套餐/订阅
    def subscribe(self, account_id: str, plan_id: str, period: str) -> Subscription:
        with self._lock:
            if plan_id not in self.plans:
                raise BillingError(f"未知套餐 {plan_id}")
            if account_id in self.subscriptions:
                raise BillingError(f"账户 {account_id} 已订阅，先退订/换套餐")
            sub = Subscription(account_id, plan_id, period)
            self.subscriptions[account_id] = sub
            return sub

    def change_plan(self, account_id: str, plan_id: str) -> Subscription:
        with self._lock:
            sub = self._sub(account_id)
            if plan_id not in self.plans:
                raise BillingError(f"未知套餐 {plan_id}")
            sub.plan_id = plan_id
            return sub

    def _sub(self, account_id: str) -> Subscription:
        sub = self.subscriptions.get(account_id)
        if sub is None:
            raise BillingError(f"账户 {account_id} 未订阅套餐")
        return sub

    def _plan(self, account_id: str) -> Plan:
        return self.plans[self._sub(account_id).plan_id]

    # ---------------------------------------------------------- 计量
    def used_credits(self, account_id: str, period: str | None = None) -> int:
        period = period or self._sub(account_id).period
        return sum(u.credits for u in self.usage.values()
                   if u.account_id == account_id and u.period == period and not u.reversed)

    def authorize(self, account_id: str, credits: int) -> dict:
        """执行前超额拦截预检（不消费额度）。返回额度快照，超限抛 QuotaExceeded。"""
        with self._lock:
            self._check_credits(credits)
            plan = self._plan(account_id)
            used = self.used_credits(account_id)
            if plan.limit is not None and used + credits > plan.limit:
                raise QuotaExceeded(account_id, used, credits, plan.limit)
            return {"allowed": True, "used": used, "requested": credits,
                    "included": plan.included_credits,
                    "remaining_included": max(0, plan.included_credits - used),
                    "overage_credits": max(0, used + credits - plan.included_credits),
                    "limit": plan.limit}

    def record_usage(self, account_id: str, employee_id: str, task_id: str,
                     credits: int, *, tool: str = "",
                     idempotency_key: str | None = None) -> UsageRecord:
        """按员工/任务计量一笔；超额原子拦截（不落账）；幂等键防重复计费。"""
        with self._lock:
            self._check_credits(credits)
            sub = self._sub(account_id)
            plan = self.plans[sub.plan_id]
            if idempotency_key and idempotency_key in self._by_idempotency:
                return self.usage[self._by_idempotency[idempotency_key]]
            if plan.employee_limit is not None:
                employees = {u.employee_id for u in self.usage.values()
                             if u.account_id == account_id and u.period == sub.period
                             and not u.reversed}
                if employee_id not in employees and len(employees) >= plan.employee_limit:
                    raise BillingError(
                        f"套餐 {plan.id} 员工数上限 {plan.employee_limit}，新员工 {employee_id} 不可计量")
            used = self.used_credits(account_id)
            if plan.limit is not None and used + credits > plan.limit:
                raise QuotaExceeded(account_id, used, credits, plan.limit)
            rec = UsageRecord(id="use-" + uuid.uuid4().hex[:10], account_id=account_id,
                              employee_id=employee_id, task_id=task_id, credits=credits,
                              tool=tool, period=sub.period, idempotency_key=idempotency_key)
            self.usage[rec.id] = rec
            if idempotency_key:
                self._by_idempotency[idempotency_key] = rec.id
            return rec

    @staticmethod
    def _check_credits(credits: int) -> None:
        if not isinstance(credits, int) or isinstance(credits, bool) or credits <= 0:
            raise BillingError("credits 须为正整数")

    def usage_summary(self, account_id: str, period: str | None = None) -> dict:
        """按员工与按任务双维度汇总（不含已冲正）。"""
        with self._lock:
            period = period or self._sub(account_id).period
            by_emp: dict[str, dict] = defaultdict(lambda: {"credits": 0, "tasks": set()})
            by_task: Counter = Counter()
            for u in self.usage.values():
                if u.account_id != account_id or u.period != period or u.reversed:
                    continue
                by_emp[u.employee_id]["credits"] += u.credits
                by_emp[u.employee_id]["tasks"].add(u.task_id)
                by_task[u.task_id] += u.credits
            return {"account_id": account_id, "period": period,
                    "total_credits": sum(by_task.values()),
                    "by_employee": {e: {"credits": v["credits"], "tasks": len(v["tasks"])}
                                    for e, v in sorted(by_emp.items())},
                    "by_task": dict(sorted(by_task.items()))}

    # ---------------------------------------------------------- 账单
    def generate_invoice(self, account_id: str, period: str | None = None) -> Invoice:
        """生成账单：套餐费 + 超额费 - 退款/冲正调整。同周期幂等返回同一张。"""
        with self._lock:
            sub = self._sub(account_id)
            period = period or sub.period
            key = (account_id, period)
            if key in self._invoice_by_period:
                return self.invoices[self._invoice_by_period[key]]
            plan = self.plans[sub.plan_id]
            summary = self.usage_summary(account_id, period)
            used = summary["total_credits"]
            overage = max(0, used - plan.included_credits)
            lines = [{"kind": "base", "plan": plan.id, "amount_cents": plan.monthly_fee_cents,
                      "included_credits": plan.included_credits}]
            for emp, v in summary["by_employee"].items():
                lines.append({"kind": "usage", "employee": emp, "credits": v["credits"],
                              "tasks": v["tasks"], "amount_cents": 0})
            if overage:
                lines.append({"kind": "overage", "credits": overage,
                              "rate_cents": plan.overage_rate_cents,
                              "amount_cents": overage * plan.overage_rate_cents})
            total = plan.monthly_fee_cents + overage * plan.overage_rate_cents
            for adj in self.adjustments:
                if adj.account_id == account_id and adj.invoice_id is None:
                    lines.append({"kind": "adjustment", "adjustment": adj.id,
                                  "adjustment_kind": adj.kind, "reason": adj.reason,
                                  "amount_cents": -adj.amount_cents})
                    total -= adj.amount_cents
            inv = Invoice(id="inv-" + uuid.uuid4().hex[:10], account_id=account_id,
                          period=period, plan_id=plan.id, lines=lines,
                          total_cents=max(0, total))
            self.invoices[inv.id] = inv
            self._invoice_by_period[key] = inv.id
            return inv

    # ---------------------------------------------------------- 退款/冲正
    def record_refund(self, invoice_id: str, amount_cents: int, reason: str) -> Adjustment:
        """对已出账单记退款（只记账不打款）；累计退款不得超过账单总额。"""
        with self._lock:
            inv = self.invoices.get(invoice_id)
            if inv is None:
                raise BillingError(f"未知账单 {invoice_id}")
            if not isinstance(amount_cents, int) or amount_cents <= 0:
                raise BillingError("退款金额须为正整数分")
            refunded = sum(a.amount_cents for a in self.adjustments
                           if a.invoice_id == invoice_id and a.kind == "refund")
            if refunded + amount_cents > inv.total_cents:
                raise BillingError(
                    f"退款超额（已退 {refunded} + 本次 {amount_cents} > 账单 {inv.total_cents} 分）")
            adj = Adjustment(id="adj-" + uuid.uuid4().hex[:10], account_id=inv.account_id,
                             kind="refund", amount_cents=amount_cents, reason=reason,
                             invoice_id=invoice_id)
            self.adjustments.append(adj)
            return adj

    def record_reversal(self, usage_id: str, reason: str) -> Adjustment:
        """冲正一笔计量：恢复额度，后续账单不再计入；同一笔不可重复冲正。"""
        with self._lock:
            rec = self.usage.get(usage_id)
            if rec is None:
                raise BillingError(f"未知计量记录 {usage_id}")
            if rec.reversed:
                raise BillingError(f"计量 {usage_id} 已冲正，不可重复")
            rec.reversed = True
            adj = Adjustment(id="adj-" + uuid.uuid4().hex[:10], account_id=rec.account_id,
                             kind="reversal", amount_cents=0, reason=reason,
                             usage_id=usage_id, credits=rec.credits)
            self.adjustments.append(adj)
            return adj

    def collect_payment(self, invoice_id: str) -> None:
        """真实支付未接入：明确拒绝，避免误以为已收款。"""
        raise PaymentNotConnected("真实支付未接入：账单只记账，线下/人工结算")
