"""StaffOS v1.1 技能包确定性复放：任务轨迹录制、复放校验、漂移检测。

为什么：技能包（含中文 App 技能）升级或换内核后，必须能证明「同输入走同
步骤」——否则技能行为悄悄漂移，雇主无从察觉。本模块把一次任务的轨迹
（步骤 / 工具 / 参数摘要）录成可比对的指纹，复放时逐项比对并产出漂移
报告，作为 v1.1 发布门禁「复放成功率」的数据来源。

设计约束：
- 纯标准库、无副作用、不改现有链路；录制是旁路观察，永不阻断任务。
- 参数只存脱敏摘要 + 摘要哈希：敏感键（密码/令牌/密钥等）一律打码，
  长字符串截断，原始参数不落盘。
- 指纹不含时间戳等易变字段：同输入同步骤必然同指纹（确定性）。
- 漂移分级：工具/步骤增删/顺序变化为 major，参数/结果变化为 minor，
  输入本身变化单独标记 input_drift（不算技能漂移，但复放不成立）。
"""
from __future__ import annotations

import difflib
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, Sequence

REPLAY_VERSION = "1"

_SENSITIVE_KEYS = (
    "password", "passwd", "token", "secret", "api_key", "apikey",
    "authorization", "auth", "credential", "cookie", "session",
    "private_key", "access_key", "验证码", "密码", "密钥", "令牌",
)
_MAX_STR = 80
_MAX_ITEMS = 20
_MAX_DEPTH = 4


def _is_sensitive(key: str) -> bool:
    k = key.lower()
    return any(s in k for s in _SENSITIVE_KEYS)


def summarize_value(value: Any, _depth: int = 0) -> Any:
    """把任意参数值压成稳定、可比对、已脱敏的摘要结构。"""
    if _depth > _MAX_DEPTH:
        return "…"
    if isinstance(value, Mapping):
        items = sorted(value.items(), key=lambda kv: str(kv[0]))[:_MAX_ITEMS]
        return {
            str(k): ("***" if _is_sensitive(str(k)) else summarize_value(v, _depth + 1))
            for k, v in items
        }
    if isinstance(value, (list, tuple)):
        return [summarize_value(v, _depth + 1) for v in value[:_MAX_ITEMS]]
    if isinstance(value, (set, frozenset)):
        return sorted((summarize_value(v, _depth + 1) for v in value), key=repr)
    if isinstance(value, str):
        return value if len(value) <= _MAX_STR else value[:_MAX_STR] + f"…({len(value)}字)"
    if isinstance(value, float):
        return round(value, 6)
    if value is None or isinstance(value, (bool, int)):
        return value
    return f"<{type(value).__name__}>"


def digest_of(summary: Any) -> str:
    """规范化 JSON 哈希：键序无关，同摘要同哈希。"""
    raw = json.dumps(summary, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class Step:
    seq: int
    kind: str                      # intent / plan / tool / reflect / conclusion / blocked …
    tool: str | None = None
    params_summary: Any = None     # 已脱敏摘要（见 summarize_value）
    outcome: str | None = None     # verified / partial / blocked / delivered …

    @property
    def params_digest(self) -> str:
        return digest_of(self.params_summary)

    @property
    def signature(self) -> str:
        """步骤签名：复放比对的最小单位。"""
        return f"{self.kind}|{self.tool or ''}|{self.params_digest}|{self.outcome or ''}"

    def to_dict(self) -> dict[str, Any]:
        return {"seq": self.seq, "kind": self.kind, "tool": self.tool,
                "params_summary": self.params_summary, "outcome": self.outcome}

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "Step":
        return cls(seq=int(d["seq"]), kind=str(d["kind"]), tool=d.get("tool"),
                   params_summary=d.get("params_summary"), outcome=d.get("outcome"))


@dataclass(frozen=True)
class Trajectory:
    task_id: str
    input_summary: Any
    steps: tuple[Step, ...]
    employee_id: str | None = None
    template_id: str | None = None
    skill_pack_id: str | None = None
    version: str = REPLAY_VERSION

    @property
    def input_digest(self) -> str:
        return digest_of(self.input_summary)

    @property
    def fingerprint(self) -> str:
        """整条轨迹指纹：输入 + 全部步骤签名。不含时间，同轨迹同指纹。"""
        return digest_of([self.input_digest, [s.signature for s in self.steps]])

    def to_dict(self) -> dict[str, Any]:
        return {"task_id": self.task_id, "input_summary": self.input_summary,
                "input_digest": self.input_digest, "fingerprint": self.fingerprint,
                "employee_id": self.employee_id, "template_id": self.template_id,
                "skill_pack_id": self.skill_pack_id, "version": self.version,
                "steps": [s.to_dict() for s in self.steps]}

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "Trajectory":
        return cls(task_id=str(d["task_id"]), input_summary=d.get("input_summary"),
                   steps=tuple(Step.from_dict(s) for s in d.get("steps", [])),
                   employee_id=d.get("employee_id"), template_id=d.get("template_id"),
                   skill_pack_id=d.get("skill_pack_id"),
                   version=str(d.get("version", REPLAY_VERSION)))


class Recorder:
    """旁路录制器：任务执行时逐个 record，最后 finish 成 Trajectory。

    用法：
        rec = Recorder(task_id, input={"message": msg}, skill_pack_id=pack)
        rec.record("intent"); rec.record("tool", tool="kb_search", params={...})
        trajectory = rec.finish()
    """

    def __init__(self, task_id: str, input: Any, *, employee_id: str | None = None,
                 template_id: str | None = None, skill_pack_id: str | None = None) -> None:
        self._task_id = task_id
        self._input_summary = summarize_value(input)
        self._meta = {"employee_id": employee_id, "template_id": template_id,
                      "skill_pack_id": skill_pack_id}
        self._steps: list[Step] = []

    def record(self, kind: str, *, tool: str | None = None, params: Any = None,
               outcome: str | None = None) -> Step:
        step = Step(seq=len(self._steps) + 1, kind=kind, tool=tool,
                    params_summary=summarize_value(params) if params is not None else None,
                    outcome=outcome)
        self._steps.append(step)
        return step

    def finish(self) -> Trajectory:
        return Trajectory(task_id=self._task_id, input_summary=self._input_summary,
                          steps=tuple(self._steps), **self._meta)


def record_from_task(task: Mapping[str, Any]) -> Trajectory:
    """适配现有任务结构：把 main.py 的 task dict（events 列表）转成轨迹。

    现有事件只有 seq/kind/text，工具名与参数未结构化时以 text 摘要入参，
    保证老任务也能录制复放；新链路应优先用 Recorder 记结构化参数。
    """
    rec = Recorder(
        task_id=str(task.get("id", "")),
        input={"message": task.get("message", "")},
        employee_id=task.get("employee"),
        skill_pack_id=task.get("skill_pack_id"),
    )
    for ev in task.get("events", []):
        rec.record(str(ev.get("kind", "step")), tool=ev.get("tool"),
                   params={"text": ev.get("text", "")} if ev.get("text") else None,
                   outcome=ev.get("outcome"))
    return rec.finish()


@dataclass(frozen=True)
class Drift:
    category: str   # input_drift/missing_step/extra_step/order_drift/tool_drift/params_drift/kind_drift/outcome_drift
    severity: str   # major / minor
    seq: int | None
    expected: str | None
    actual: str | None
    detail: str


@dataclass(frozen=True)
class ReplayReport:
    task_id: str
    same_input: bool
    deterministic: bool          # 同输入且零漂移
    matched_steps: int
    total_steps: int
    drifts: tuple[Drift, ...] = field(default_factory=tuple)

    @property
    def score(self) -> float:
        """步骤匹配率 0~1；无步骤时同输入记 1，否则 0。"""
        if self.total_steps == 0:
            return 1.0 if self.same_input else 0.0
        return round(self.matched_steps / self.total_steps, 4)

    def summary(self) -> str:
        if self.deterministic:
            return f"复放确定性通过：{self.matched_steps}/{self.total_steps} 步一致，无漂移。"
        parts = [f"复放发现 {len(self.drifts)} 处漂移（匹配 {self.matched_steps}/{self.total_steps} 步）"]
        if not self.same_input:
            parts.append("输入已变化，复放前提不成立")
        for d in self.drifts:
            parts.append(f"[{d.severity}] {d.category}@{d.seq}: {d.detail}")
        return "；".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {"task_id": self.task_id, "same_input": self.same_input,
                "deterministic": self.deterministic, "score": self.score,
                "matched_steps": self.matched_steps, "total_steps": self.total_steps,
                "drifts": [vars(d) for d in self.drifts], "summary": self.summary()}


def verify_replay(recorded: Trajectory, replayed: Trajectory) -> ReplayReport:
    """确定性复放校验：同输入应走同步骤；逐项比对并报告漂移。"""
    drifts: list[Drift] = []
    same_input = recorded.input_digest == replayed.input_digest
    if not same_input:
        drifts.append(Drift("input_drift", "major", None,
                            recorded.input_digest, replayed.input_digest,
                            "复放输入与录制输入不一致"))
    exp, act = recorded.steps, replayed.steps
    exp_sig = [s.signature for s in exp]
    act_sig = [s.signature for s in act]

    if exp_sig == act_sig:
        return ReplayReport(recorded.task_id, same_input, same_input,
                            len(exp), len(exp), tuple(drifts))

    # 同集合不同顺序 → 顺序漂移（技能编排变了）
    if sorted(exp_sig) == sorted(act_sig):
        drifts.append(Drift("order_drift", "major", None,
                            "→".join(s.kind for s in exp),
                            "→".join(s.kind for s in act),
                            "步骤集合相同但执行顺序变化"))
        matched = sum(1 for a, b in zip(exp_sig, act_sig) if a == b)
        return ReplayReport(recorded.task_id, same_input, False,
                            matched, len(exp), tuple(drifts))

    # 序列对齐：定位增删步；对齐到的替换步再细分辨工具/参数/结果漂移
    matcher = difflib.SequenceMatcher(a=exp_sig, b=act_sig, autojunk=False)
    matched = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            matched += i2 - i1
        elif tag == "delete":
            for s in exp[i1:i2]:
                drifts.append(Drift("missing_step", "major", s.seq, s.signature, None,
                                    f"复放缺失步骤 {s.kind}/{s.tool or '-'}"))
        elif tag == "insert":
            for s in act[j1:j2]:
                drifts.append(Drift("extra_step", "major", s.seq, None, s.signature,
                                    f"复放多出步骤 {s.kind}/{s.tool or '-'}"))
        else:  # replace：逐对细分
            for k in range(max(i2 - i1, j2 - j1)):
                e = exp[i1 + k] if i1 + k < i2 else None
                a = act[j1 + k] if j1 + k < j2 else None
                if e is None:
                    drifts.append(Drift("extra_step", "major", a.seq, None, a.signature,
                                        f"复放多出步骤 {a.kind}/{a.tool or '-'}"))
                elif a is None:
                    drifts.append(Drift("missing_step", "major", e.seq, e.signature, None,
                                        f"复放缺失步骤 {e.kind}/{e.tool or '-'}"))
                elif e.kind != a.kind:
                    drifts.append(Drift("kind_drift", "major", e.seq, e.kind, a.kind,
                                        f"步骤类型 {e.kind} → {a.kind}"))
                elif e.tool != a.tool:
                    drifts.append(Drift("tool_drift", "major", e.seq,
                                        e.tool, a.tool,
                                        f"工具 {e.tool or '-'} → {a.tool or '-'}"))
                elif e.params_digest != a.params_digest:
                    drifts.append(Drift("params_drift", "minor", e.seq,
                                        e.params_digest, a.params_digest,
                                        f"工具 {e.tool or e.kind} 参数摘要变化"))
                elif e.outcome != a.outcome:
                    drifts.append(Drift("outcome_drift", "minor", e.seq,
                                        e.outcome, a.outcome,
                                        f"步骤结果 {e.outcome or '-'} → {a.outcome or '-'}"))
    return ReplayReport(recorded.task_id, same_input, False,
                        matched, len(exp), tuple(drifts))


def replay_with(recorded: Trajectory,
                runner: Callable[[Trajectory], Trajectory]) -> ReplayReport:
    """执行一次复放：runner 接收录制轨迹、返回新轨迹，随后自动校验。"""
    return verify_replay(recorded, runner(recorded))


def replay_success_rate(pairs: Iterable[tuple[Trajectory, Trajectory]]) -> dict[str, Any]:
    """批量复放成功率——v1.1 发布门禁指标。空集记 None，不冒充 100%。"""
    reports = [verify_replay(r, p) for r, p in pairs]
    if not reports:
        return {"total": 0, "deterministic": 0, "success_rate": None, "reports": []}
    ok = sum(1 for r in reports if r.deterministic)
    return {"total": len(reports), "deterministic": ok,
            "success_rate": round(ok / len(reports), 4),
            "reports": [r.to_dict() for r in reports]}
