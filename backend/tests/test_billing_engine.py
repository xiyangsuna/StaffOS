import sys

import pytest

sys.path.insert(0, "backend")
from app.billing_engine import (BillingEngine, BillingError, PaymentNotConnected,
                                Plan, QuotaExceeded)

PLANS = {
    "small": Plan("small", "小套餐", 10000, included_credits=100,
                  overage_rate_cents=10, hard_cap_credits=150, employee_limit=2),
    "no_over": Plan("no_over", "不超额", 0, included_credits=50, overage_rate_cents=0),
}


def engine(plan="small"):
    e = BillingEngine(PLANS)
    e.subscribe("acct-1", plan, "2026-12")
    return e


def test_metering_by_employee_and_task():
    e = engine()
    e.record_usage("acct-1", "emp-a", "task-1", 30, tool="kb_search")
    e.record_usage("acct-1", "emp-a", "task-2", 20)
    e.record_usage("acct-1", "emp-b", "task-1", 10)
    s = e.usage_summary("acct-1")
    assert s["total_credits"] == 60
    assert s["by_employee"] == {"emp-a": {"credits": 50, "tasks": 2},
                                "emp-b": {"credits": 10, "tasks": 1}}
    assert s["by_task"] == {"task-1": 40, "task-2": 20}


def test_idempotent_usage_not_double_charged():
    e = engine()
    r1 = e.record_usage("acct-1", "emp-a", "task-1", 30, idempotency_key="k1")
    r2 = e.record_usage("acct-1", "emp-a", "task-1", 30, idempotency_key="k1")
    assert r1.id == r2.id and e.used_credits("acct-1") == 30


def test_overage_blocked_at_hard_cap_atomically():
    e = engine()
    e.record_usage("acct-1", "emp-a", "task-1", 140)
    with pytest.raises(QuotaExceeded) as exc:
        e.record_usage("acct-1", "emp-a", "task-2", 20)  # 140+20 > 硬上限150
    assert exc.value.limit == 150
    assert e.used_credits("acct-1") == 140  # 拦截不落账


def test_no_overage_plan_blocks_beyond_included():
    e = engine("no_over")
    e.record_usage("acct-1", "emp-a", "task-1", 50)
    with pytest.raises(QuotaExceeded):
        e.authorize("acct-1", 1)


def test_authorize_precheck_reports_overage_without_consuming():
    e = engine()
    e.record_usage("acct-1", "emp-a", "task-1", 90)
    snap = e.authorize("acct-1", 30)
    assert snap["allowed"] and snap["remaining_included"] == 10
    assert snap["overage_credits"] == 20
    assert e.used_credits("acct-1") == 90  # 预检不消费


def test_employee_limit_enforced():
    e = engine()
    e.record_usage("acct-1", "emp-a", "task-1", 10)
    e.record_usage("acct-1", "emp-b", "task-1", 10)
    with pytest.raises(BillingError):
        e.record_usage("acct-1", "emp-c", "task-1", 10)


def test_invoice_base_plus_overage_and_idempotent():
    e = engine()
    e.record_usage("acct-1", "emp-a", "task-1", 130)  # 含100，超30*10分
    inv = e.generate_invoice("acct-1")
    assert inv.total_cents == 10000 + 300
    kinds = [line["kind"] for line in inv.lines]
    assert kinds == ["base", "usage", "overage"]
    assert inv.payment_status == "pending_offline"
    assert e.generate_invoice("acct-1").id == inv.id  # 同周期幂等


def test_invoice_within_quota_no_overage_line():
    e = engine()
    e.record_usage("acct-1", "emp-a", "task-1", 40)
    inv = e.generate_invoice("acct-1")
    assert inv.total_cents == 10000
    assert all(line["kind"] != "overage" for line in inv.lines)


def test_refund_recorded_and_capped_at_invoice_total():
    e = engine()
    e.record_usage("acct-1", "emp-a", "task-1", 10)
    inv = e.generate_invoice("acct-1")
    adj = e.record_refund(inv.id, 4000, "服务中断补偿")
    assert adj.kind == "refund" and adj.amount_cents == 4000
    with pytest.raises(BillingError):
        e.record_refund(inv.id, 7000, "超额退款")  # 4000+7000 > 10000


def test_reversal_restores_quota_and_excludes_from_invoice():
    e = engine()
    bad = e.record_usage("acct-1", "emp-a", "task-1", 130)
    adj = e.record_reversal(bad.id, "工具误计费")
    assert adj.kind == "reversal" and adj.credits == 130
    assert e.used_credits("acct-1") == 0
    assert e.generate_invoice("acct-1").total_cents == 10000  # 只剩套餐费
    with pytest.raises(BillingError):
        e.record_reversal(bad.id, "重复冲正")


def test_no_real_payment():
    e = engine()
    inv = e.generate_invoice("acct-1")
    with pytest.raises(PaymentNotConnected):
        e.collect_payment(inv.id)


def test_validation_errors():
    e = BillingEngine(PLANS)
    with pytest.raises(BillingError):
        e.subscribe("acct-x", "nope", "2026-12")
    with pytest.raises(BillingError):
        e.record_usage("acct-x", "emp-a", "task-1", 10)  # 未订阅
    e.subscribe("acct-x", "small", "2026-12")
    with pytest.raises(BillingError):
        e.subscribe("acct-x", "small", "2026-12")  # 重复订阅
    with pytest.raises(BillingError):
        e.record_usage("acct-x", "emp-a", "task-1", 0)
    with pytest.raises(BillingError):
        e.record_usage("acct-x", "emp-a", "task-1", True)
