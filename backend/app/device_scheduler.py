"""StaffOS 多设备调度（v1.2）：设备注册/心跳、能力与负载分配、离线重派、调度审计。

设计口径：
- 本模块是独立调度原语，不改变现有单机任务路径；接入方把任务提交进来，
  拿回 Assignment 后在目标设备执行，完成后回报 complete/fail。
- 能力匹配为子集语义：任务 required_capabilities 必须全部被设备覆盖，
  缺一项即不可分配（默认拒绝，与能力授予网关口径一致）。
- 负载均衡按负载率（在跑任务数 / capacity）最低优先，其次在跑数，
  再按 device_id 字典序，保证同输入同结果（确定性可测）。
- 离线判定：心跳超过 heartbeat_timeout 未更新即离线。sweep_offline()
  显式扫描；每次分配前也会先扫描，避免把任务派给已失联设备。
- 离线重派与冲突防护：设备离线时其在跑任务自动重排并尝试改派；
  每次分配 epoch 递增，旧设备拿旧 epoch 回报完成会被拒绝
  （ConflictError），防止同一任务被两个设备重复交付。
- 调度审计：注册/上下线/分配/排队/重派/完成/失败/冲突拒绝全部留痕，
  seq 单调递增；例行心跳不入审计（量大无信息），心跳恢复上线入审计。
- 线程安全：单 RLock 保护全部状态；时钟可注入便于测试。
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable


class UnknownDevice(KeyError):
    """设备未注册。"""


class UnknownTask(KeyError):
    """任务不存在。"""


class ConflictError(ValueError):
    """回报与当前分配不一致（旧 epoch / 非当前执行设备 / 任务已终态）。"""


@dataclass
class Device:
    device_id: str
    name: str
    capabilities: frozenset[str]
    capacity: int = 1  # 最大并发任务数
    status: str = "online"  # online / offline
    registered_at: float = 0.0
    last_heartbeat: float = 0.0

    def snapshot(self, load: int) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "name": self.name,
            "capabilities": sorted(self.capabilities),
            "capacity": self.capacity,
            "load": load,
            "status": self.status,
            "registered_at": self.registered_at,
            "last_heartbeat": self.last_heartbeat,
        }


@dataclass
class ScheduledTask:
    task_id: str
    required_capabilities: frozenset[str] = frozenset()
    priority: int = 0  # 越大越优先
    status: str = "pending"  # pending / assigned / completed / failed
    assigned_device: str | None = None
    epoch: int = 0  # 每次分配 +1，防旧设备冲突回报
    attempts: int = 0  # 已分配次数（含重派）
    created_at: float = 0.0
    seq: int = 0  # 提交序，优先级相同时 FIFO

    def snapshot(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "required_capabilities": sorted(self.required_capabilities),
            "priority": self.priority,
            "status": self.status,
            "assigned_device": self.assigned_device,
            "epoch": self.epoch,
            "attempts": self.attempts,
            "created_at": self.created_at,
        }


@dataclass(frozen=True)
class Assignment:
    task_id: str
    device_id: str
    epoch: int
    assigned_at: float


class DeviceScheduler:
    """多设备任务调度器：注册/心跳、分配、离线重派、审计。"""

    def __init__(
        self,
        heartbeat_timeout: float = 30.0,
        max_attempts: int = 3,
        time_fn: Callable[[], float] = time.time,
    ) -> None:
        if heartbeat_timeout <= 0:
            raise ValueError("heartbeat_timeout 须为正数")
        if max_attempts < 1:
            raise ValueError("max_attempts 须 >= 1")
        self.heartbeat_timeout = float(heartbeat_timeout)
        self.max_attempts = int(max_attempts)
        self._time = time_fn
        self._lock = threading.RLock()
        self._devices: dict[str, Device] = {}
        self._tasks: dict[str, ScheduledTask] = {}
        self._audit: list[dict[str, Any]] = []
        self._audit_seq = 0
        self._task_seq = 0

    # ---------- 审计 ----------
    def _log(self, event: str, device_id: str | None = None,
             task_id: str | None = None, detail: str = "") -> None:
        self._audit_seq += 1
        self._audit.append({
            "seq": self._audit_seq,
            "ts": self._time(),
            "event": event,
            "device_id": device_id,
            "task_id": task_id,
            "detail": detail,
        })

    def audit_log(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(e) for e in self._audit]

    # ---------- 设备注册 / 心跳 ----------
    def register_device(self, device_id: str, capabilities: Any,
                        capacity: int = 1, name: str = "") -> dict[str, Any]:
        """注册设备；同 id 重注册视为重连，更新能力/容量并保留在跑任务。"""
        if not str(device_id).strip():
            raise ValueError("device_id 不能为空")
        if int(capacity) < 1:
            raise ValueError("capacity 须 >= 1")
        caps = frozenset(str(c) for c in (capabilities or ()))
        with self._lock:
            now = self._time()
            existing = self._devices.get(device_id)
            if existing is None:
                dev = Device(device_id=device_id, name=name or device_id,
                             capabilities=caps, capacity=int(capacity),
                             registered_at=now, last_heartbeat=now)
                self._devices[device_id] = dev
                self._log("device_registered", device_id=device_id,
                          detail=f"capabilities={sorted(caps)} capacity={capacity}")
            else:
                dev = existing
                dev.name = name or dev.name
                dev.capabilities = caps
                dev.capacity = int(capacity)
                dev.status = "online"
                dev.last_heartbeat = now
                self._log("device_reregistered", device_id=device_id,
                          detail=f"capabilities={sorted(caps)} capacity={capacity}")
            self._assign_pending_locked()
            return dev.snapshot(self._load_locked(device_id))

    def heartbeat(self, device_id: str) -> dict[str, Any]:
        with self._lock:
            dev = self._devices.get(device_id)
            if dev is None:
                raise UnknownDevice(device_id)
            dev.last_heartbeat = self._time()
            if dev.status != "online":
                dev.status = "online"
                self._log("device_online", device_id=device_id, detail="心跳恢复")
                self._assign_pending_locked()
            return dev.snapshot(self._load_locked(device_id))

    def mark_offline(self, device_id: str, reason: str = "主动下线") -> list[str]:
        """主动下线并重派其在跑任务，返回被重排的 task_id 列表。"""
        with self._lock:
            dev = self._devices.get(device_id)
            if dev is None:
                raise UnknownDevice(device_id)
            return self._offline_locked(dev, reason)

    def sweep_offline(self) -> list[str]:
        """扫描心跳超时设备并重派其任务，返回新离线的 device_id 列表。"""
        with self._lock:
            return self._sweep_locked()

    def _sweep_locked(self) -> list[str]:
        now = self._time()
        stale = [d for d in self._devices.values()
                 if d.status == "online"
                 and now - d.last_heartbeat > self.heartbeat_timeout]
        for dev in stale:
            self._offline_locked(dev, "心跳超时")
        return [d.device_id for d in stale]

    def _offline_locked(self, dev: Device, reason: str) -> list[str]:
        if dev.status == "offline":
            return []
        dev.status = "offline"
        self._log("device_offline", device_id=dev.device_id, detail=reason)
        requeued: list[str] = []
        for task in self._tasks.values():
            if task.status == "assigned" and task.assigned_device == dev.device_id:
                task.status = "pending"
                task.assigned_device = None
                requeued.append(task.task_id)
                self._log("task_requeued", device_id=dev.device_id,
                          task_id=task.task_id, detail=f"设备离线重派：{reason}")
        if requeued:
            self._assign_pending_locked()
        return requeued

    # ---------- 任务提交 / 分配 ----------
    def submit_task(self, task_id: str, required_capabilities: Any = (),
                    priority: int = 0) -> Assignment | None:
        """提交任务并立即尝试分配；无可用设备时排队返回 None。"""
        if not str(task_id).strip():
            raise ValueError("task_id 不能为空")
        with self._lock:
            if task_id in self._tasks:
                raise ValueError(f"task_id 已存在：{task_id}")
            self._task_seq += 1
            task = ScheduledTask(
                task_id=task_id,
                required_capabilities=frozenset(
                    str(c) for c in (required_capabilities or ())),
                priority=int(priority),
                created_at=self._time(),
                seq=self._task_seq,
            )
            self._tasks[task_id] = task
            self._log("task_submitted", task_id=task_id,
                      detail=f"requires={sorted(task.required_capabilities)} "
                             f"priority={task.priority}")
            self._assign_pending_locked()
            if task.status == "assigned":
                return Assignment(task.task_id, task.assigned_device or "",
                                  task.epoch, self._time())
            self._log("task_queued", task_id=task_id,
                      detail="无能力匹配且有余量的在线设备")
            return None

    def _load_locked(self, device_id: str) -> int:
        return sum(1 for t in self._tasks.values()
                   if t.status == "assigned" and t.assigned_device == device_id)

    def _pick_device_locked(self, task: ScheduledTask) -> Device | None:
        candidates = []
        for dev in self._devices.values():
            if dev.status != "online":
                continue
            if not task.required_capabilities <= dev.capabilities:
                continue
            load = self._load_locked(dev.device_id)
            if load >= dev.capacity:
                continue
            candidates.append((load / dev.capacity, load, dev.device_id, dev))
        if not candidates:
            return None
        candidates.sort(key=lambda x: (x[0], x[1], x[2]))
        return candidates[0][3]

    def _assign_pending_locked(self) -> list[Assignment]:
        self._sweep_locked()
        pending = sorted(
            (t for t in self._tasks.values() if t.status == "pending"),
            key=lambda t: (-t.priority, t.seq),
        )
        made: list[Assignment] = []
        for task in pending:
            if task.attempts >= self.max_attempts:
                task.status = "failed"
                self._log("task_failed", task_id=task.task_id,
                          detail=f"尝试次数达上限 {self.max_attempts}")
                continue
            dev = self._pick_device_locked(task)
            if dev is None:
                continue
            task.status = "assigned"
            task.assigned_device = dev.device_id
            task.epoch += 1
            task.attempts += 1
            self._log("task_assigned", device_id=dev.device_id,
                      task_id=task.task_id,
                      detail=f"epoch={task.epoch} attempt={task.attempts} "
                             f"load={self._load_locked(dev.device_id)}/{dev.capacity}")
            made.append(Assignment(task.task_id, dev.device_id,
                                   task.epoch, self._time()))
        return made

    def assign_pending(self) -> list[Assignment]:
        """手动触发一轮分配（先扫离线），返回本轮新分配。"""
        with self._lock:
            return self._assign_pending_locked()

    # ---------- 任务回报 ----------
    def _check_report_locked(self, task_id: str, device_id: str,
                             epoch: int) -> ScheduledTask:
        task = self._tasks.get(task_id)
        if task is None:
            raise UnknownTask(task_id)
        if (task.status != "assigned" or task.assigned_device != device_id
                or task.epoch != epoch):
            self._log("report_rejected", device_id=device_id, task_id=task_id,
                      detail=f"冲突回报：当前 status={task.status} "
                             f"device={task.assigned_device} epoch={task.epoch}，"
                             f"回报 epoch={epoch}")
            raise ConflictError(
                f"任务 {task_id} 当前分配与回报不一致（可能已被重派）")
        return task

    def complete_task(self, task_id: str, device_id: str, epoch: int) -> dict[str, Any]:
        """执行设备回报完成；epoch 不符拒绝。完成后自动分配排队任务。"""
        with self._lock:
            task = self._check_report_locked(task_id, device_id, epoch)
            task.status = "completed"
            task.assigned_device = None
            self._log("task_completed", device_id=device_id, task_id=task_id,
                      detail=f"epoch={epoch}")
            self._assign_pending_locked()
            return task.snapshot()

    def fail_task(self, task_id: str, device_id: str, epoch: int,
                  reason: str = "") -> dict[str, Any]:
        """执行设备回报失败：重排重试，达 max_attempts 转终态 failed。"""
        with self._lock:
            task = self._check_report_locked(task_id, device_id, epoch)
            task.assigned_device = None
            if task.attempts >= self.max_attempts:
                task.status = "failed"
                self._log("task_failed", device_id=device_id, task_id=task_id,
                          detail=reason or f"尝试次数达上限 {self.max_attempts}")
            else:
                task.status = "pending"
                self._log("task_requeued", device_id=device_id, task_id=task_id,
                          detail=f"执行失败重试：{reason}")
                self._assign_pending_locked()
            return task.snapshot()

    # ---------- 查询 ----------
    def devices(self) -> list[dict[str, Any]]:
        with self._lock:
            return [d.snapshot(self._load_locked(d.device_id))
                    for d in sorted(self._devices.values(),
                                    key=lambda d: d.device_id)]

    def task(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                raise UnknownTask(task_id)
            return task.snapshot()

    def tasks(self, status: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            rows = [t.snapshot() for t in
                    sorted(self._tasks.values(), key=lambda t: t.seq)]
            return [r for r in rows if status is None or r["status"] == status]

    def stats(self) -> dict[str, Any]:
        with self._lock:
            by_status: dict[str, int] = {}
            for t in self._tasks.values():
                by_status[t.status] = by_status.get(t.status, 0) + 1
            return {
                "devices_online": sum(1 for d in self._devices.values()
                                      if d.status == "online"),
                "devices_offline": sum(1 for d in self._devices.values()
                                       if d.status == "offline"),
                "tasks": by_status,
                "audit_events": len(self._audit),
            }
