import json
import os
import tempfile
from collections import Counter, defaultdict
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
