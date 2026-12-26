"""v1.2 多设备调度测试：注册/心跳、能力匹配、负载、离线重派、冲突、审计。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.device_scheduler import (  # noqa: E402
    ConflictError,
    DeviceScheduler,
    UnknownDevice,
    UnknownTask,
)


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def make(timeout=30.0, max_attempts=3):
    clock = FakeClock()
    return DeviceScheduler(heartbeat_timeout=timeout,
                           max_attempts=max_attempts, time_fn=clock), clock


def test_register_and_heartbeat():
    s, clock = make()
    snap = s.register_device("mac-1", ["browser", "ocr"], capacity=2, name="Mac")
    assert snap["status"] == "online" and snap["load"] == 0
    assert snap["capabilities"] == ["browser", "ocr"]
    clock.advance(10)
    assert s.heartbeat("mac-1")["last_heartbeat"] == 1010.0
    with pytest.raises(UnknownDevice):
        s.heartbeat("ghost")
    with pytest.raises(ValueError):
        s.register_device("", ["x"])
    with pytest.raises(ValueError):
        s.register_device("d", ["x"], capacity=0)


def test_reregister_updates_capabilities_keeps_tasks():
    s, _ = make()
    s.register_device("d1", ["ocr"])
    a = s.submit_task("t1", ["ocr"])
    assert a.device_id == "d1"
    snap = s.register_device("d1", ["ocr", "browser"], capacity=3)
    assert snap["capacity"] == 3 and snap["load"] == 1
    assert s.task("t1")["assigned_device"] == "d1"


def test_capability_subset_matching_default_deny():
    s, _ = make()
    s.register_device("d1", ["ocr"])
    s.register_device("d2", ["ocr", "browser"])
    a = s.submit_task("t1", ["ocr", "browser"])
    assert a.device_id == "d2"  # d1 缺 browser 不可派
    assert s.submit_task("t2", ["gpu"]) is None  # 无设备满足则排队
    assert s.task("t2")["status"] == "pending"


def test_load_balancing_and_capacity_queue():
    s, _ = make()
    s.register_device("d1", ["ocr"], capacity=1)
    s.register_device("d2", ["ocr"], capacity=2)
    a1 = s.submit_task("t1", ["ocr"])
    a2 = s.submit_task("t2", ["ocr"])
    a3 = s.submit_task("t3", ["ocr"])
    # 负载率优先：t1 平局取 d1，t2 取空闲 d2，t3 取负载率 0.5 的 d2
    assert (a1.device_id, a2.device_id, a3.device_id) == ("d1", "d2", "d2")
    assert s.submit_task("t4", ["ocr"]) is None  # 全部满载排队
    s.complete_task("t1", "d1", a1.epoch)
    assert s.task("t4")["status"] == "assigned"  # 释放后自动分配
    assert s.task("t4")["assigned_device"] == "d1"


def test_priority_ordering_when_device_frees():
    s, _ = make()
    s.register_device("d1", ["ocr"], capacity=1)
    a = s.submit_task("busy", ["ocr"])
    s.submit_task("low", ["ocr"], priority=1)
    s.submit_task("high", ["ocr"], priority=9)
    s.complete_task("busy", "d1", a.epoch)
    assert s.task("high")["status"] == "assigned"
    assert s.task("low")["status"] == "pending"


def test_offline_sweep_redispatches_to_other_device():
    s, clock = make(timeout=30)
    s.register_device("d1", ["ocr"])
    s.register_device("d2", ["ocr"])
    a = s.submit_task("t1", ["ocr"])
    assert a.device_id == "d1" and a.epoch == 1
    clock.advance(20)
    s.heartbeat("d2")  # d2 保活，d1 失联
    clock.advance(20)
    assert s.sweep_offline() == ["d1"]
    t = s.task("t1")
    assert t["status"] == "assigned" and t["assigned_device"] == "d2"
    assert t["epoch"] == 2 and t["attempts"] == 2


def test_offline_no_alternative_queues_then_new_device_takes_it():
    s, clock = make(timeout=10)
    s.register_device("d1", ["ocr"])
    s.submit_task("t1", ["ocr"])
    clock.advance(11)
    assert s.sweep_offline() == ["d1"]
    assert s.task("t1")["status"] == "pending"
    s.register_device("d2", ["ocr"])  # 注册即触发分配
    assert s.task("t1")["assigned_device"] == "d2"


def test_stale_device_not_assigned_even_without_sweep():
    s, clock = make(timeout=10)
    s.register_device("d1", ["ocr"])
    clock.advance(11)  # 已超时但未显式 sweep
    assert s.submit_task("t1", ["ocr"]) is None
    assert s.devices()[0]["status"] == "offline"


def test_old_device_completion_rejected_after_redispatch():
    s, _ = make()
    s.register_device("d1", ["ocr"])
    s.register_device("d2", ["ocr"])
    a = s.submit_task("t1", ["ocr"])
    s.mark_offline("d1")
    assert s.task("t1")["assigned_device"] == "d2"
    with pytest.raises(ConflictError):  # 旧设备旧 epoch 回报被拒
        s.complete_task("t1", "d1", a.epoch)
    t = s.task("t1")
    done = s.complete_task("t1", "d2", t["epoch"])
    assert done["status"] == "completed"
    with pytest.raises(ConflictError):  # 终态不可重复完成
        s.complete_task("t1", "d2", t["epoch"])
    with pytest.raises(UnknownTask):
        s.complete_task("ghost", "d2", 1)


def test_heartbeat_recovers_offline_device():
    s, clock = make(timeout=10)
    s.register_device("d1", ["ocr"])
    clock.advance(11)
    s.sweep_offline()
    assert s.devices()[0]["status"] == "offline"
    s.heartbeat("d1")
    assert s.devices()[0]["status"] == "online"
    events = [e["event"] for e in s.audit_log()]
    assert "device_offline" in events and "device_online" in events


def test_fail_requeues_until_max_attempts():
    s, _ = make(max_attempts=2)
    s.register_device("d1", ["ocr"])
    a = s.submit_task("t1", ["ocr"])
    s.fail_task("t1", "d1", a.epoch, reason="崩溃")
    t = s.task("t1")  # 自动重试改派回 d1
    assert t["status"] == "assigned" and t["attempts"] == 2
    s.fail_task("t1", "d1", t["epoch"], reason="又崩")
    assert s.task("t1")["status"] == "failed"


def test_duplicate_task_rejected_and_stats():
    s, _ = make()
    s.register_device("d1", ["ocr"])
    s.submit_task("t1", ["ocr"])
    with pytest.raises(ValueError):
        s.submit_task("t1", ["ocr"])
    stats = s.stats()
    assert stats["devices_online"] == 1
    assert stats["tasks"] == {"assigned": 1}
    assert stats["audit_events"] == len(s.audit_log())


def test_audit_trail_complete_and_monotonic():
    s, clock = make(timeout=10)
    s.register_device("d1", ["ocr"])
    s.register_device("d2", ["ocr"])
    s.submit_task("t1", ["ocr"])
    clock.advance(5)
    s.heartbeat("d2")
    clock.advance(10)
    s.sweep_offline()  # d1 离线，t1 重派 d2
    t = s.task("t1")
    s.complete_task("t1", "d2", t["epoch"])
    log = s.audit_log()
    assert [e["seq"] for e in log] == list(range(1, len(log) + 1))
    events = [e["event"] for e in log]
    for expected in ("device_registered", "task_submitted", "task_assigned",
                     "device_offline", "task_requeued", "task_completed"):
        assert expected in events
    assigned = [e for e in log if e["event"] == "task_assigned"]
    assert [e["device_id"] for e in assigned] == ["d1", "d2"]
