"""StaffOS 可观测性（v0.13）：Trace/Span 记录、指标聚合、告警规则与本地导出。

设计口径：
- 本模块只做记录与聚合，不改变任何业务路径；接入方在任务/工具/模型调用
  外层包一层 span 即可，治理网关与预算台账仍是唯一事实来源。
- 成本单位沿用 StaffOS 配置的模型成本单位，不是供应商实付金额。
- Langfuse 尚未接入（无 SDK 依赖、无密钥时默认关闭）：此时导出为本地
  JSONL，并可生成 Langfuse ingestion 形状的 payload 供后续薄适配层复用；
  绝不谎称已上报。密钥只检测是否存在，永不读取或导出其值。
- 导出时对疑似密钥类属性脱敏（key/token/secret/password/authorization）。
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
import uuid
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

_SENSITIVE_MARKERS = ("key", "token", "secret", "password", "authorization", "credential")
REDACTED = "[已脱敏]"


def _redact(value: Any) -> Any:
    """递归脱敏：键名含敏感标记的值一律替换，结构保留便于排查。"""
    if isinstance(value, dict):
        return {
            k: (REDACTED if any(m in str(k).lower() for m in _SENSITIVE_MARKERS) else _redact(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(v) for v in value]
    return value


def _check_cost(units: float) -> float:
    units = float(units)
    if not math.isfinite(units) or units < 0:
        raise ValueError("成本单位须为有限非负数")
    return units


@dataclass
class Span:
    """一次可观测操作：工具调用、模型调用、检索、审批等。"""

    span_id: str
    trace_id: str
    name: str
    kind: str = "internal"  # tool / llm / retrieval / approval / internal
    parent_id: str | None = None
    start_ts: float = 0.0
    end_ts: float | None = None
    status: str = "running"  # running / ok / error
    cost_units: float = 0.0
    error: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    @property
    def duration_ms(self) -> float | None:
        if self.end_ts is None:
            return None
        return max(0.0, (self.end_ts - self.start_ts) * 1000.0)

    def set_cost(self, units: float) -> None:
        self.cost_units = _check_cost(units)

    def add_event(self, name: str, ts: float, **attributes: Any) -> None:
        self.events.append({"name": name, "ts": ts, "attributes": attributes})

    def to_dict(self) -> dict[str, Any]:
        return {
            "span_id": self.span_id,
            "trace_id": self.trace_id,
            "parent_id": self.parent_id,
            "name": self.name,
            "kind": self.kind,
            "start_ts": self.start_ts,
            "end_ts": self.end_ts,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "cost_units": self.cost_units,
            "error": self.error,
            "attributes": _redact(self.attributes),
            "events": _redact(self.events),
        }


@dataclass
class Trace:
    """一次任务的完整链路：根 span 之下挂全部子 span。"""

    trace_id: str
    name: str
    start_ts: float
    employee_id: str | None = None
    task_id: str | None = None
    end_ts: float | None = None
    status: str = "running"  # running / ok / error
    error: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    spans: list[Span] = field(default_factory=list)

    @property
    def duration_ms(self) -> float | None:
        if self.end_ts is None:
            return None
        return max(0.0, (self.end_ts - self.start_ts) * 1000.0)

    @property
    def cost_units(self) -> float:
        return sum(s.cost_units for s in self.spans)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "name": self.name,
            "employee_id": self.employee_id,
            "task_id": self.task_id,
            "start_ts": self.start_ts,
            "end_ts": self.end_ts,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "error": self.error,
            "cost_units": self.cost_units,
            "attributes": _redact(self.attributes),
            "spans": [s.to_dict() for s in self.spans],
        }


class TraceHandle:
    """trace 上下文内的操作句柄：在其下开 span、记事件。"""

    def __init__(self, recorder: "TraceRecorder", trace: Trace) -> None:
        self._recorder = recorder
        self.trace = trace

    @contextmanager
    def span(
        self,
        name: str,
        kind: str = "internal",
        parent_id: str | None = None,
        **attributes: Any,
    ) -> Iterator[Span]:
        span = Span(
            span_id=self._recorder._new_id("span"),
            trace_id=self.trace.trace_id,
            name=name,
            kind=kind,
            parent_id=parent_id,
            start_ts=self._recorder._now(),
            attributes=dict(attributes),
        )
        with self._recorder._lock:
            self.trace.spans.append(span)
        try:
            yield span
        except BaseException as exc:  # 记录后原样抛出，不吞异常
            span.status = "error"
            span.error = f"{type(exc).__name__}: {exc}"
            raise
        else:
            if span.status == "running":
                span.status = "ok"
        finally:
            span.end_ts = self._recorder._now()

    def event(self, name: str, **attributes: Any) -> None:
        """在 trace 根上记一个瞬时事件（以零时长 span 承载，便于统一导出）。"""
        with self.span(name, kind="event", **attributes):
            pass


class TraceRecorder:
    """线程安全的有界 trace 记录器：超限丢弃最旧并计数，永不无限增长。"""

    def __init__(
        self,
        max_traces: int = 1000,
        time_fn: Callable[[], float] = time.time,
        id_fn: Callable[[str], str] | None = None,
    ) -> None:
        if max_traces < 1:
            raise ValueError("max_traces 须 >= 1")
        self._traces: deque[Trace] = deque(maxlen=max_traces)
        self._lock = threading.RLock()
        self._now = time_fn
        self._id_fn = id_fn
        self.dropped_traces = 0

    def _new_id(self, prefix: str) -> str:
        if self._id_fn is not None:
            return self._id_fn(prefix)
        return f"{prefix}-{uuid.uuid4().hex[:16]}"

    @contextmanager
    def trace(
        self,
        name: str,
        employee_id: str | None = None,
        task_id: str | None = None,
        **attributes: Any,
    ) -> Iterator[TraceHandle]:
        trace = Trace(
            trace_id=self._new_id("trace"),
            name=name,
            start_ts=self._now(),
            employee_id=employee_id,
            task_id=task_id,
            attributes=dict(attributes),
        )
        try:
            yield TraceHandle(self, trace)
        except BaseException as exc:
            trace.status = "error"
            trace.error = f"{type(exc).__name__}: {exc}"
            raise
        else:
            if trace.status == "running":
                # 任一子 span 出错则整条 trace 记 error，避免成功率虚高。
                trace.status = "error" if any(s.status == "error" for s in trace.spans) else "ok"
        finally:
            trace.end_ts = self._now()
            with self._lock:
                if len(self._traces) == self._traces.maxlen:
                    self.dropped_traces += 1
                self._traces.append(trace)

    def traces(self) -> list[Trace]:
        with self._lock:
            return list(self._traces)

    def get(self, trace_id: str) -> Trace | None:
        with self._lock:
            return next((t for t in self._traces if t.trace_id == trace_id), None)

    def metrics(self, window_seconds: float | None = None, now: float | None = None) -> dict[str, Any]:
        return aggregate_metrics(self.traces(), window_seconds=window_seconds,
                                 now=self._now() if now is None else now)

    def evaluate_alerts(
        self, rules: list["AlertRule"], window_seconds: float | None = None,
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        now = self._now() if now is None else now
        return evaluate_alerts(self.metrics(window_seconds=window_seconds, now=now),
                               rules, now=now)

    def export_local(self, path: str | Path) -> dict[str, Any]:
        return export_local(self.traces(), path)


def _percentile(sorted_values: list[float], pct: float) -> float | None:
    """线性插值分位（与 numpy 默认一致口径）；空样本返回 None 不编造。"""
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return sorted_values[int(rank)]
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (rank - low)


def aggregate_metrics(
    traces: list[Trace],
    window_seconds: float | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """指标聚合：任务量、成功率、成本、延迟分位，并按员工拆分。

    只统计已结束（ok/error）的 trace；running 不计入成功率分母。
    window_seconds 给定时仅统计窗口内结束的 trace。
    """
    finished = [t for t in traces if t.status in ("ok", "error") and t.end_ts is not None]
    if window_seconds is not None:
        if window_seconds <= 0:
            raise ValueError("window_seconds 须为正数")
        cutoff = (time.time() if now is None else now) - window_seconds
        finished = [t for t in finished if t.end_ts >= cutoff]

    total = len(finished)
    errors = sum(1 for t in finished if t.status == "error")
    successes = total - errors
    latencies = sorted(t.duration_ms for t in finished if t.duration_ms is not None)
    total_cost = sum(t.cost_units for t in finished)

    by_employee: dict[str, dict[str, Any]] = {}
    for t in finished:
        bucket = by_employee.setdefault(
            t.employee_id or "(未归属)",
            {"task_count": 0, "error_count": 0, "total_cost_units": 0.0},
        )
        bucket["task_count"] += 1
        bucket["error_count"] += 1 if t.status == "error" else 0
        bucket["total_cost_units"] += t.cost_units
    for bucket in by_employee.values():
        n = bucket["task_count"]
        bucket["success_rate"] = (n - bucket["error_count"]) / n if n else None

    return {
        "task_count": total,
        "success_count": successes,
        "error_count": errors,
        "success_rate": successes / total if total else None,
        "error_rate": errors / total if total else None,
        "total_cost_units": total_cost,
        "avg_cost_units": total_cost / total if total else None,
        "latency_ms": {
            "count": len(latencies),
            "mean": sum(latencies) / len(latencies) if latencies else None,
            "p50": _percentile(latencies, 50),
            "p90": _percentile(latencies, 90),
            "p95": _percentile(latencies, 95),
            "p99": _percentile(latencies, 99),
            "max": latencies[-1] if latencies else None,
        },
        "by_employee": by_employee,
        "window_seconds": window_seconds,
    }


@dataclass(frozen=True)
class AlertRule:
    """告警规则：指标越过阈值且样本量达标才触发，避免小样本误报。"""

    name: str
    metric: str  # error_rate / total_cost_units / p95_latency_ms / avg_cost_units
    threshold: float
    severity: str = "warning"  # warning / critical
    min_samples: int = 1

    def __post_init__(self) -> None:
        if self.metric not in ("error_rate", "total_cost_units", "p95_latency_ms", "avg_cost_units"):
            raise ValueError(f"未知告警指标: {self.metric}")
        if self.severity not in ("warning", "critical"):
            raise ValueError("severity 须为 warning/critical")
        if self.min_samples < 1:
            raise ValueError("min_samples 须 >= 1")


def default_alert_rules(
    error_rate_threshold: float = 0.2,
    cost_limit_units: float = 1000.0,
    p95_latency_ms_threshold: float = 30_000.0,
    min_samples: int = 10,
) -> list[AlertRule]:
    """默认规则：错误率、成本超限、P95 延迟；阈值均为可调默认·待确认。"""
    return [
        AlertRule("错误率过高", "error_rate", error_rate_threshold, "critical", min_samples),
        AlertRule("成本超限", "total_cost_units", cost_limit_units, "critical", 1),
        AlertRule("P95延迟过高", "p95_latency_ms", p95_latency_ms_threshold, "warning", min_samples),
    ]


def _metric_value(metrics: dict[str, Any], metric: str) -> float | None:
    if metric == "p95_latency_ms":
        return metrics.get("latency_ms", {}).get("p95")
    value = metrics.get(metric)
    return float(value) if isinstance(value, (int, float)) else None


def evaluate_alerts(
    metrics: dict[str, Any], rules: list[AlertRule], now: float | None = None
) -> list[dict[str, Any]]:
    """对聚合指标求值告警；指标为 None（无样本）永不触发。"""
    triggered: list[dict[str, Any]] = []
    sample_count = int(metrics.get("task_count") or 0)
    for rule in rules:
        value = _metric_value(metrics, rule.metric)
        if value is None or sample_count < rule.min_samples:
            continue
        if value > rule.threshold:
            triggered.append({
                "rule": rule.name,
                "metric": rule.metric,
                "value": value,
                "threshold": rule.threshold,
                "severity": rule.severity,
                "sample_count": sample_count,
                "triggered_at": time.time() if now is None else now,
                "message": f"{rule.name}：{rule.metric}={value:.4g} 超过阈值 {rule.threshold:.4g}"
                           f"（样本 {sample_count}）",
            })
    return triggered


def langfuse_status(env: dict[str, str] | None = None) -> dict[str, Any]:
    """Langfuse 接入状态：只报是否配置，永不回显密钥值。"""
    env = os.environ if env is None else env
    configured = bool(env.get("LANGFUSE_PUBLIC_KEY") and env.get("LANGFUSE_SECRET_KEY"))
    return {
        "configured": configured,
        "integrated": False,  # SDK 尚未接入，配置了也不等于已上报
        "host": env.get("LANGFUSE_HOST") or "https://cloud.langfuse.com",
        "note": "Langfuse 未接入：导出走本地 JSONL，未向任何外部服务发送数据",
    }


def to_langfuse_payload(trace: Trace) -> list[dict[str, Any]]:
    """生成 Langfuse ingestion 形状的事件列表，供后续接入时薄适配复用。"""
    events: list[dict[str, Any]] = [{
        "type": "trace-create",
        "body": {
            "id": trace.trace_id,
            "name": trace.name,
            "userId": trace.employee_id,
            "metadata": _redact({**trace.attributes, "task_id": trace.task_id,
                                 "status": trace.status, "cost_units": trace.cost_units}),
        },
    }]
    for span in trace.spans:
        events.append({
            "type": "span-create",
            "body": {
                "id": span.span_id,
                "traceId": trace.trace_id,
                "parentObservationId": span.parent_id,
                "name": span.name,
                "startTime": span.start_ts,
                "endTime": span.end_ts,
                "level": "ERROR" if span.status == "error" else "DEFAULT",
                "statusMessage": span.error,
                "metadata": _redact({**span.attributes, "kind": span.kind,
                                     "cost_units": span.cost_units}),
            },
        })
    return events


def export_local(traces: list[Trace], path: str | Path) -> dict[str, Any]:
    """本地导出 JSONL（一行一条 trace，含全部 span，已脱敏）。

    Langfuse 未接入时的默认出口；返回回执明确标注未外发。
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as fh:
        for trace in traces:
            fh.write(json.dumps(trace.to_dict(), ensure_ascii=False) + "\n")
    return {
        "sink": "local_jsonl",
        "path": str(target),
        "trace_count": len(traces),
        "langfuse": langfuse_status(),
        "sent_externally": False,
    }
