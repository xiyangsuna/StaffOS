"""v0.13 可观测性测试：trace/span、指标聚合、告警、本地导出与脱敏。"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.observability import (  # noqa: E402
    AlertRule,
    TraceRecorder,
    aggregate_metrics,
    default_alert_rules,
    evaluate_alerts,
    export_local,
    langfuse_status,
    to_langfuse_payload,
)


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def make_recorder(max_traces=1000):
    clock = FakeClock()
    counter = {"n": 0}

    def id_fn(prefix):
        counter["n"] += 1
        return f"{prefix}-{counter['n']}"

    return TraceRecorder(max_traces=max_traces, time_fn=clock, id_fn=id_fn), clock


def run_task(recorder, clock, employee="emp-1", seconds=1.0, cost=0.0, fail=False):
    with recorder.trace("task", employee_id=employee, task_id="t-1") as handle:
        with handle.span("tool_call", kind="tool", tool="kb_search") as span:
            clock.advance(seconds)
            span.set_cost(cost)
            if fail:
                raise RuntimeError("工具超时")
    return recorder.traces()[-1]


def test_trace_records_spans_cost_and_duration():
    recorder, clock = make_recorder()
    with recorder.trace("task", employee_id="emp-1", task_id="t-9") as handle:
        with handle.span("检索", kind="retrieval") as span:
            clock.advance(0.5)
            span.set_cost(2.5)
        with handle.span("模型", kind="llm") as span:
            clock.advance(1.5)
            span.set_cost(10)
    trace = recorder.traces()[0]
    assert trace.status == "ok"
    assert trace.duration_ms == 2000.0
    assert trace.cost_units == 12.5
    assert [s.kind for s in trace.spans] == ["retrieval", "llm"]
    assert all(s.status == "ok" for s in trace.spans)
    assert trace.spans[0].duration_ms == 500.0


def test_span_exception_marks_error_and_reraises():
    recorder, clock = make_recorder()
    with pytest.raises(RuntimeError, match="工具超时"):
        run_task(recorder, clock, fail=True)
    trace = recorder.traces()[0]
    assert trace.status == "error"
    assert "工具超时" in trace.error
    assert trace.spans[0].status == "error"


def test_child_span_error_without_raise_marks_trace_error():
    recorder, clock = make_recorder()
    with recorder.trace("task") as handle:
        with handle.span("tool", kind="tool") as span:
            span.status = "error"
            span.error = "网关拦截"
    assert recorder.traces()[0].status == "error"


def test_recorder_bounded_drops_oldest_and_counts():
    recorder, clock = make_recorder(max_traces=3)
    for _ in range(5):
        run_task(recorder, clock)
    assert len(recorder.traces()) == 3
    assert recorder.dropped_traces == 2


def test_negative_or_nan_cost_rejected():
    recorder, clock = make_recorder()
    with recorder.trace("task") as handle:
        with handle.span("llm", kind="llm") as span:
            with pytest.raises(ValueError):
                span.set_cost(-1)
            with pytest.raises(ValueError):
                span.set_cost(float("nan"))


def test_metrics_task_count_success_rate_cost_and_percentiles():
    recorder, clock = make_recorder()
    for seconds, cost in [(1, 10), (2, 20), (3, 30), (4, 40)]:
        run_task(recorder, clock, seconds=seconds, cost=cost)
    with pytest.raises(RuntimeError):
        run_task(recorder, clock, seconds=5, cost=50, fail=True)
    metrics = recorder.metrics()
    assert metrics["task_count"] == 5
    assert metrics["success_count"] == 4
    assert metrics["error_count"] == 1
    assert metrics["success_rate"] == 0.8
    assert metrics["error_rate"] == 0.2
    assert metrics["total_cost_units"] == 150.0
    assert metrics["avg_cost_units"] == 30.0
    latency = metrics["latency_ms"]
    assert latency["count"] == 5
    assert latency["p50"] == 3000.0
    assert latency["max"] == 5000.0
    assert latency["p95"] == pytest.approx(4800.0)


def test_metrics_empty_is_honest_none_not_fabricated():
    metrics = aggregate_metrics([])
    assert metrics["task_count"] == 0
    assert metrics["success_rate"] is None
    assert metrics["error_rate"] is None
    assert metrics["latency_ms"]["p95"] is None


def test_metrics_window_and_by_employee():
    recorder, clock = make_recorder()
    run_task(recorder, clock, employee="emp-a", seconds=1, cost=5)
    clock.advance(3600)  # 一小时后
    run_task(recorder, clock, employee="emp-b", seconds=1, cost=7)
    with pytest.raises(RuntimeError):
        run_task(recorder, clock, employee="emp-b", seconds=1, cost=3, fail=True)

    recent = recorder.metrics(window_seconds=60)
    assert recent["task_count"] == 2
    assert recent["total_cost_units"] == 10.0

    all_metrics = recorder.metrics()
    assert all_metrics["by_employee"]["emp-a"]["success_rate"] == 1.0
    assert all_metrics["by_employee"]["emp-b"]["task_count"] == 2
    assert all_metrics["by_employee"]["emp-b"]["success_rate"] == 0.5
    assert all_metrics["by_employee"]["emp-b"]["total_cost_units"] == 10.0


def test_alert_error_rate_requires_min_samples():
    recorder, clock = make_recorder()
    with pytest.raises(RuntimeError):
        run_task(recorder, clock, fail=True)
    # 1/1 错误率 100% 但样本不足，不误报
    assert recorder.evaluate_alerts(default_alert_rules(min_samples=10)) == []
    alerts = recorder.evaluate_alerts(
        [AlertRule("错误率过高", "error_rate", 0.2, "critical", min_samples=1)])
    assert len(alerts) == 1
    assert alerts[0]["value"] == 1.0
    assert alerts[0]["severity"] == "critical"


def test_alert_cost_over_limit_triggers():
    recorder, clock = make_recorder()
    run_task(recorder, clock, cost=600)
    run_task(recorder, clock, cost=600)
    alerts = recorder.evaluate_alerts(default_alert_rules(cost_limit_units=1000))
    cost_alerts = [a for a in alerts if a["metric"] == "total_cost_units"]
    assert len(cost_alerts) == 1
    assert cost_alerts[0]["value"] == 1200.0
    assert "成本超限" in cost_alerts[0]["message"]


def test_alert_no_samples_never_triggers():
    assert evaluate_alerts(aggregate_metrics([]), default_alert_rules()) == []


def test_alert_rule_validation():
    with pytest.raises(ValueError):
        AlertRule("x", "unknown_metric", 1.0)
    with pytest.raises(ValueError):
        AlertRule("x", "error_rate", 0.5, severity="fatal")


def test_export_local_jsonl_redacts_secrets_and_labels_not_sent(tmp_path):
    recorder, clock = make_recorder()
    with recorder.trace("task", employee_id="emp-1", api_key="sk-should-not-leak") as handle:
        with handle.span("llm", kind="llm", authorization="Bearer abc",
                         model="test-model") as span:
            span.set_cost(3)
    target = tmp_path / "traces" / "export.jsonl"
    receipt = recorder.export_local(target)
    assert receipt["sink"] == "local_jsonl"
    assert receipt["trace_count"] == 1
    assert receipt["sent_externally"] is False
    assert receipt["langfuse"]["integrated"] is False

    raw = target.read_text(encoding="utf-8")
    assert "sk-should-not-leak" not in raw
    assert "Bearer abc" not in raw
    row = json.loads(raw.strip())
    assert row["attributes"]["api_key"] == "[已脱敏]"
    assert row["spans"][0]["attributes"]["model"] == "test-model"
    assert row["cost_units"] == 3.0


def test_langfuse_status_never_echoes_keys():
    status = langfuse_status({"LANGFUSE_PUBLIC_KEY": "pk-x",
                              "LANGFUSE_SECRET_KEY": "sk-x"})
    assert status["configured"] is True
    assert status["integrated"] is False  # 配置了也不等于已上报
    assert "pk-x" not in json.dumps(status)
    assert "sk-x" not in json.dumps(status)
    assert langfuse_status({})["configured"] is False


def test_langfuse_payload_shape_and_redaction():
    recorder, clock = make_recorder()
    with recorder.trace("task", employee_id="emp-1", task_id="t-1") as handle:
        with handle.span("tool", kind="tool", token="secret-value") as span:
            span.set_cost(1.5)
    events = to_langfuse_payload(recorder.traces()[0])
    assert events[0]["type"] == "trace-create"
    assert events[0]["body"]["userId"] == "emp-1"
    assert events[1]["type"] == "span-create"
    assert events[1]["body"]["traceId"] == events[0]["body"]["id"]
    assert events[1]["body"]["metadata"]["token"] == "[已脱敏]"
    assert "secret-value" not in json.dumps(events, ensure_ascii=False)


def test_export_local_empty_traces_writes_empty_file(tmp_path):
    target = tmp_path / "empty.jsonl"
    receipt = export_local([], target)
    assert receipt["trace_count"] == 0
    assert target.read_text(encoding="utf-8") == ""
