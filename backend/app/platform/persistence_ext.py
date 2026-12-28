"""持久化收口（并行2）：开放 API / 价值批次状态存主 STATE，重启可读。

为什么这样做：地基批次已把 SQLite 单写收口到 main.save()/load_state()，
chief plans/runs 存 STATE extra 键经 extra_state_json 自动落库。本模块同法
承接四类原进程内状态——API Key、模板审核队列、信任阶梯、知识库导入——
不改 store 结构、不改 main.py，旧状态无这些键按空状态兼容。

接线方式（懒回填）：main 在 STATE 定义前导入 wiring/value_batch，模块
加载期读不到 STATE，故每个持久化入口先比对 STATE 对象标识：变化（进程
重启或测试换 STATE）才从 STATE 快照重建内存，同对象不重复回填，避免
旧内存污染新状态。

落盘两档：关键写（签发/撤销/提交/领取/裁决/导入/重置/信任记录）立即
save()；高频轻写（Key 校验计数、免审检查审计）只更新 STATE 快照，随
下一次任意 save() 刷盘——全量 save 实测约 0.67s，每请求落盘不可接受。

安全：API Key 只存 SHA-256 哈希与前缀，明文永不进快照/审计/状态文件。
"""
from __future__ import annotations

import copy
import threading
from typing import Any

# STATE extra 键与默认值（旧状态缺键按空兼容）
_DEFAULTS: dict[str, Any] = {
    "open_api_keys": {},
    "open_api_key_audit": [],
    "template_reviews": {},
    "template_review_audit": [],
    "trust_states": {},
    "value_audit_log": [],
    "kb_meta": None,
    "kb_documents": [],
    "module_state": {},
}

_lock = threading.Lock()
_hydrated_for: dict[str, int] = {}


def _main():
    from app import main  # 懒加载：main 导入本模块的接线方时 STATE 尚未定义
    return main


def _state() -> dict[str, Any] | None:
    main = _main()
    state = getattr(main, "STATE", None)
    return state if isinstance(state, dict) else None


def ensure_keys(state: dict[str, Any]) -> dict[str, Any]:
    for key, default in _DEFAULTS.items():
        if key not in state or state[key] is None and default is not None:
            state[key] = copy.deepcopy(default)
    return state


def load_snapshot(namespace: str, keys: tuple[str, ...]) -> dict[str, Any] | None:
    """STATE 更换后首次调用返回快照（深拷贝）供回填；同 STATE 返回 None。"""
    state = _state()
    if state is None:
        return None
    with _lock:
        if _hydrated_for.get(namespace) == id(state):
            return None
        ensure_keys(state)
        _hydrated_for[namespace] = id(state)
        return {key: copy.deepcopy(state[key]) for key in keys}


def write_snapshot(namespace: str, values: dict[str, Any],
                   *, save: bool) -> None:
    """把内存状态同步进 STATE 快照；save=True 立即落盘，False 随下次刷盘。"""
    state = _state()
    if state is None:
        return
    with _lock:
        ensure_keys(state)
        for key, value in values.items():
            state[key] = copy.deepcopy(value)
        _hydrated_for[namespace] = id(state)
    if save:
        _main().save()


def reset_markers() -> None:
    """测试隔离用：清回填标记，下一次入口强制从当前 STATE 回填。"""
    with _lock:
        _hydrated_for.clear()


# ---------------------------------------------------------- 通用模块状态仓
# 圆桌 Top1 最小版：新模块不再各写一套进程内状态，统一存
# STATE["module_state"][namespace]（JSON 可序列化快照），经 SQLite 单写落盘。

def load_module(namespace: str) -> dict[str, Any] | None:
    """STATE 更换后首次调用返回该命名空间快照；同 STATE 返回 None。"""
    state = _state()
    if state is None:
        return None
    with _lock:
        if _hydrated_for.get(f"module:{namespace}") == id(state):
            return None
        ensure_keys(state)
        _hydrated_for[f"module:{namespace}"] = id(state)
        snap = state["module_state"].get(namespace)
        return copy.deepcopy(snap) if isinstance(snap, dict) else {}


def write_module(namespace: str, values: dict[str, Any],
                 *, save: bool = True) -> None:
    """写命名空间快照进 STATE；save=True 立即落盘（关键写）。"""
    state = _state()
    if state is None:
        return
    with _lock:
        ensure_keys(state)
        state["module_state"][namespace] = copy.deepcopy(values)
        _hydrated_for[f"module:{namespace}"] = id(state)
    if save:
        _main().save()
