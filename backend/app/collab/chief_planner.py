"""总收口计划生成：优先现成 Agent CLI（Qoder 优先），失败降级规则规划。

为什么：雇主定版计划生成要用 Agent 能力、先接现成 CLI。CLI 只提议
计划（--tools "" 禁工具，总收口零业务工具不变），结构校验通过才采用；
派活仍走 create_task → 网关，高风险开关语义不变。
密钥只经子进程 env 透传，不落盘、不进计划对象/日志。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

# 规划器注册表：qoder 默认优先；codex/claude_code 可选适配；
# openai_cli 无官方 Agent CLI 形态，登记 planned 不假装可调用。
PLANNERS: dict[str, dict[str, Any]] = {
    "qoder": {"engine": "qoder_cli", "label": "Qoder CLI", "model": "旗舰（Ultra）",
              "bin_env": "STAFFOS_QODER_BIN", "bin_default": "~/.local/bin/qodercli",
              "auth_env": "QODER_PERSONAL_ACCESS_TOKEN", "priority": 1},
    "codex": {"engine": "codex_cli", "label": "Codex CLI", "model": "codex 默认",
              "bin_env": "STAFFOS_CODEX_BIN", "bin_default": "codex",
              "auth_env": "OPENAI_API_KEY", "priority": 2},
    "claude_code": {"engine": "claude_code_cli", "label": "Claude Code CLI", "model": "claude 默认",
                    "bin_env": "STAFFOS_CLAUDE_BIN", "bin_default": "claude",
                    "auth_env": "ANTHROPIC_API_KEY", "priority": 3},
    "openai_cli": {"engine": "openai_cli", "label": "OpenAI CLI", "model": "—",
                   "bin_env": "STAFFOS_OPENAI_CLI_BIN", "bin_default": "openai",
                   "auth_env": "OPENAI_API_KEY", "priority": 4, "planned": True},
    "rule": {"engine": "rule", "label": "规则规划（关键词路由）", "model": "—", "priority": 99},
}

Runner = Callable[..., subprocess.CompletedProcess]


def _bin_path(spec: dict[str, Any]) -> str | None:
    raw = os.environ.get(spec["bin_env"]) or spec["bin_default"]
    p = Path(raw).expanduser()
    if p.is_file() and os.access(p, os.X_OK):
        return str(p)
    return shutil.which(raw)


def planner_status() -> list[dict[str, Any]]:
    """注册表状态：密钥只报 env 名与是否已配，不回显值；不冒充已连通。"""
    out = []
    for pid, spec in sorted(PLANNERS.items(), key=lambda kv: kv[1]["priority"]):
        if pid == "rule":
            status = "builtin"
        elif spec.get("planned"):
            status = "planned"
        elif _bin_path(spec) and os.environ.get(spec["auth_env"]):
            status = "configured_unverified"  # 已配≠已连通，实测成功才算数
        elif _bin_path(spec):
            status = "installed_no_auth"
        else:
            status = "not_installed"
        out.append({"id": pid, "engine": spec["engine"], "label": spec["label"],
                    "model": spec["model"], "status": status,
                    "auth_env": spec.get("auth_env"),
                    "auth_configured": bool(spec.get("auth_env") and os.environ.get(spec["auth_env"]))})
    return out


def _prompt(message: str, roles: list[tuple[str, str]], budget: int) -> str:
    role_lines = "\n".join(f"- {tid}（{name}）" for tid, name in roles)
    return (
        "你是数字员工平台的总收口规划器，只做计划不执行任何工具。\n"
        f"可选岗位（template_id 只能从这里选）：\n{role_lines}\n"
        f"雇主交代：{message}\n总预算 {budget} credits。\n"
        "把交代拆成 1-5 个子任务派给合适岗位；闲聊/问候用 mode=direct 且 subtasks 为空；"
        "意图不清无法判定岗位用 mode=clarify 且 subtasks 为空。\n"
        "只输出一个 JSON 对象，不要解释、不要 markdown 代码块："
        '{"mode":"single|multi|direct|clarify","subtasks":'
        '[{"template_id":"岗位id","instruction":"给该员工的具体指令","deliverable":"交付物"}]}'
    )


def _extract_json(text: str) -> dict[str, Any] | None:
    """解析 CLI 输出：先信封 {result:"<json>"}，再裸 JSON/代码块兜底。"""
    text = (text or "").strip()
    if not text:
        return None
    try:
        env = json.loads(text)
        if isinstance(env, dict) and isinstance(env.get("result"), str):
            return _extract_json(env["result"])
        if isinstance(env, dict) and "subtasks" in env:
            return env
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _command(pid: str, bin_path: str, prompt: str) -> list[str]:
    if pid == "qoder":  # 雇主定版：旗舰 xhigh 1M，禁工具
        return [bin_path, "-p", "-o", "json", "--tools", "",
                "-m", "旗舰（Ultra）", "--reasoning-effort", "xhigh",
                "--context-window", "1000000", prompt]
    if pid == "claude_code":
        return [bin_path, "-p", "--output-format", "json", "--tools", "", prompt]
    return [bin_path, "exec", prompt]  # codex


def _validate(raw: dict[str, Any], roles: dict[str, str], message: str,
              budget: int) -> tuple[str, list[dict[str, Any]]] | None:
    """结构校验：岗位白名单、子任务 1-5、mode 由子任务数推导不信自报。"""
    subs = raw.get("subtasks")
    if not isinstance(subs, list):
        return None
    if not subs:
        return (raw.get("mode") if raw.get("mode") in ("direct", "clarify") else "clarify"), []
    if len(subs) > 5:
        return None
    per = max(1, budget // len(subs))
    out = []
    for i, s in enumerate(subs):
        if not isinstance(s, dict) or s.get("template_id") not in roles:
            return None
        instruction = str(s.get("instruction") or "").strip()[:500]
        if not instruction:
            return None
        name = roles[s["template_id"]]
        out.append({
            "id": f"sub-{i+1}", "template_id": s["template_id"], "template_name": name,
            "owner": None, "instruction": instruction, "matched_signals": [],
            "deliverable": str(s.get("deliverable") or f"{name}草稿（带引用，待审批）")[:200],
            "acceptance": "草稿非空且引用≥1，或明确 partial+缺口；越权动作下游零调用",
            "budget_credits": per, "status": "planned",
        })
    return ("single" if len(out) == 1 else "multi"), out


def cli_plan(message: str, roles: list[tuple[str, str]], budget: int,
             planner: str | None = None,
             runner: Runner | None = None) -> dict[str, Any] | None:
    """尝试 CLI 规划；成功返回 {mode,subtasks,planner}，失败返回 None 并在
    返回的失败信息里说明——调用方据此降级标注。显式 rule 直接返回 None。"""
    choice = (planner or os.environ.get("STAFFOS_CHIEF_PLANNER") or "auto").lower()
    if choice in ("rule", "off", "none"):
        return {"failed": False, "explicit_rule": True}
    pid = "qoder" if choice == "auto" else choice
    spec = PLANNERS.get(pid)
    if spec is None or pid == "rule" or spec.get("planned"):
        return {"failed": True, "reason": f"规划器 {pid} 未接入（planned/未知）"}
    bin_path = _bin_path(spec)
    if not bin_path:
        return {"failed": True, "reason": f"{spec['label']} 未安装"}
    if not os.environ.get(spec["auth_env"]):
        return {"failed": True, "reason": f"{spec['label']} 未配 {spec['auth_env']}"}
    timeout = float(os.environ.get("STAFFOS_CHIEF_PLANNER_TIMEOUT", "180"))
    run = runner or subprocess.run
    started = time.time()
    try:
        proc = run(_command(pid, bin_path, _prompt(message, roles, budget)),
                   capture_output=True, text=True, timeout=timeout,
                   env=dict(os.environ), cwd="/tmp")
    except subprocess.TimeoutExpired:
        return {"failed": True, "reason": f"{spec['label']} 规划超时（>{timeout:.0f}s）"}
    except OSError as e:
        return {"failed": True, "reason": f"{spec['label']} 启动失败：{type(e).__name__}"}
    if proc.returncode != 0:
        return {"failed": True, "reason": f"{spec['label']} 退出码 {proc.returncode}"}
    raw = _extract_json(proc.stdout)
    if raw is None:
        return {"failed": True, "reason": f"{spec['label']} 输出非 JSON 计划"}
    checked = _validate(raw, dict(roles), message, budget)
    if checked is None:
        return {"failed": True, "reason": f"{spec['label']} 计划结构不合规（岗位/子任务校验）"}
    mode, subtasks = checked
    return {"failed": False, "mode": mode, "subtasks": subtasks,
            "planner": {"source": spec["engine"], "engine": spec["engine"],
                        "label": spec["label"], "model": spec["model"],
                        "degraded": False, "reason": None,
                        "latency_ms": int((time.time() - started) * 1000)}}
