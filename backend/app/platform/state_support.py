import json
import logging
import os
import tempfile
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

state_lock = RLock()


def write_snapshot(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            json.dump(state, file, ensure_ascii=False, indent=1)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


class EmployeeHistory:
    def __init__(self, state: dict):
        self.state = state
        self.tasks = defaultdict(dict)
        self.blocked = Counter()
        self.credits = Counter()
        self.daily_credits = Counter()
        self.model_units = Counter()
        self.daily_model_units = Counter()
        for task in state["tasks"].values():
            self.record_task(task)
        for event in state["audit"]:
            self.record_audit(event)
        for entry in state["ledger"]:
            self.record_credit(entry)

    def record_task(self, task: dict) -> None:
        self.tasks[task["employee"]][task["id"]] = task

    def record_audit(self, event: dict) -> None:
        if event["event"] == "grant_denied" and (employee := event.get("employee")):
            self.blocked[employee] += 1
        elif event["event"] == "llm_attempt":
            employee, units = event["employee"], event["cost_units"]
            self.model_units[employee] += units
            self.daily_model_units[employee, event["day"]] += units

    def record_credit(self, entry: dict) -> None:
        employee, credits = entry["employee"], entry["credits"]
        self.credits[employee] += credits
        self.daily_credits[employee, entry.get("day")] += credits


_history: EmployeeHistory | None = None


def employee_history(state: dict) -> EmployeeHistory:
    # 快照才是事实来源；索引在换入状态后从明细恢复，不参与落盘。
    global _history
    if _history is None or _history.state is not state:
        _history = EmployeeHistory(state)
    return _history


def billing_rows(state: dict) -> list[dict]:
    with state_lock:
        history = employee_history(state)
        rows = []
        for emp in state["employees"].values():
            emp_id = emp["id"]
            credits = history.credits[emp_id]
            rows.append({"employee": emp_id, "name": emp["name"], "template": emp["template_name"],
                         "credits": credits, "tasks": len(history.tasks.get(emp_id, {})),
                         "llm_cost_units": history.model_units[emp_id],
                         "amount_estimate": round(credits * 0.1, 2)})
        return rows


def record_model_event(path: Path, state: dict, event: str, *, daily_limit: int | None = None,
                       **fields) -> str | None:
    with state_lock:
        history = employee_history(state)
        day = datetime.now(UTC).date().isoformat()
        if daily_limit is not None:
            used = history.daily_model_units[fields["employee"], day]
            if used + fields["cost_units"] > daily_limit:
                return "employee_budget"
        entry = {"seq": state["seq"] + 1, "ts": time.time(), "day": day, "event": event, **fields}
        if event == "llm_attempt":
            # 落盘后才能发请求；异常退出不能让已发送的尝试绕过重启后的限额。
            try:
                write_snapshot(path, {**state, "seq": entry["seq"], "audit": [*state["audit"], entry]})
            except OSError:
                logging.getLogger(__name__).warning("model_audit_write_failed event=%s", event)
                return "audit_unavailable"
        state["seq"] = entry["seq"]
        state["audit"].append(entry)
        history.record_audit(entry)
        if event != "llm_attempt":
            try:
                write_snapshot(path, state)
            except OSError:
                logging.getLogger(__name__).warning("model_audit_write_failed event=%s", event)
                return "audit_unavailable"
        return None
