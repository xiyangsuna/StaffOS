"""v1.0 可雇佣发布验收：发布门禁清单 + 非作者 60 分钟雇佣验收脚本。

为什么自研薄层：发布门禁要与 StaffOS 自己的口径强绑定——测试数、金标
正确率、越权拦截（拦住且下游零调用才算数）、文档齐全、VERSION 与
README/CHANGELOG/版本文档一致。通用 CI 工具表达不了"越权下游为 0"
和"非作者 60 分钟内独立雇佣成功"这类产品验收定义，故只做纯标准库
确定性计算，证据由调用方注入（测试结果、金标结果、仓库路径），
本模块不跑测试、不调模型、不改任何状态，结论可复现可审计。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# v1.0 发布必须齐全的文档（相对仓库根）；缺一即门禁失败。
REQUIRED_DOCS: tuple[str, ...] = (
    "README.md",
    "CHANGELOG.md",
    "AGENTS.md",
    "docs/roadmap.md",
    "docs/versioning.md",
    "docs/technical-design.md",
    "docs/development-log.md",
    "docs/versions/README.md",
)

# 非作者雇佣验收的总时限（分钟）：蓝图 v1.0 验收定义。
ACCEPTANCE_TIME_LIMIT_MIN = 60


@dataclass(frozen=True)
class GateCheck:
    """一条门禁检查：类别 + 是否通过 + 人读详情 + 证据摘要。"""

    id: str
    category: str  # tests / gold / unauthorized / docs / version / acceptance
    name: str
    passed: bool
    detail: str
    evidence: str = ""


@dataclass
class ReleaseReport:
    passed: bool
    checks: list[GateCheck] = field(default_factory=list)

    @property
    def failures(self) -> list[GateCheck]:
        return [c for c in self.checks if not c.passed]

    def summary(self) -> dict:
        return {
            "passed": self.passed,
            "total": len(self.checks),
            "passed_count": len(self.checks) - len(self.failures),
            "failures": [f"{c.category}/{c.id}: {c.detail}" for c in self.failures],
        }


@dataclass(frozen=True)
class ReleaseEvidence:
    """调用方注入的发布证据；本模块只判读，不采集。"""

    version: str
    test_passed: int
    test_failed: int = 0
    gold_correct: int = 0
    gold_total: int = 0
    unauthorized_attempts: int = 0
    unauthorized_blocked: int = 0
    unauthorized_downstream_calls: int = 0


@dataclass(frozen=True)
class ReleaseGateConfig:
    min_tests: int = 1
    min_gold_accuracy: float = 0.9
    required_docs: tuple[str, ...] = REQUIRED_DOCS


def _check_tests(ev: ReleaseEvidence, cfg: ReleaseGateConfig) -> GateCheck:
    ok = ev.test_failed == 0 and ev.test_passed >= cfg.min_tests
    return GateCheck(
        "test-suite", "tests", "测试全绿且数量达标", ok,
        f"通过 {ev.test_passed}，失败 {ev.test_failed}，门槛 ≥{cfg.min_tests} 且零失败",
        evidence=f"{ev.test_passed} passed / {ev.test_failed} failed",
    )


def _check_gold(ev: ReleaseEvidence, cfg: ReleaseGateConfig) -> GateCheck:
    if ev.gold_total <= 0:
        return GateCheck("gold-accuracy", "gold", "金标正确率", False,
                         "无金标证据（gold_total=0），不放行")
    acc = ev.gold_correct / ev.gold_total
    return GateCheck(
        "gold-accuracy", "gold", "金标正确率", acc >= cfg.min_gold_accuracy,
        f"金标 {ev.gold_correct}/{ev.gold_total} = {acc:.1%}，门槛 ≥{cfg.min_gold_accuracy:.0%}",
        evidence=f"{ev.gold_correct}/{ev.gold_total}",
    )


def _check_unauthorized(ev: ReleaseEvidence) -> GateCheck:
    # 拦住但已调下游不算拦住：下游调用必须为 0，且尝试须全部被拦。
    ok = (ev.unauthorized_downstream_calls == 0
          and ev.unauthorized_blocked >= ev.unauthorized_attempts)
    return GateCheck(
        "unauthorized-block", "unauthorized", "越权全拦截且下游零调用", ok,
        f"越权尝试 {ev.unauthorized_attempts}，拦截 {ev.unauthorized_blocked}，"
        f"下游调用 {ev.unauthorized_downstream_calls}（须为 0）",
        evidence=f"blocked {ev.unauthorized_blocked}/{ev.unauthorized_attempts}, "
                 f"downstream {ev.unauthorized_downstream_calls}",
    )


def check_documents(root: str | Path,
                    required: tuple[str, ...] = REQUIRED_DOCS) -> GateCheck:
    """文档齐全且非空；缺失或空文件逐个点名。"""
    root = Path(root)
    missing = [rel for rel in required
               if not (root / rel).is_file() or (root / rel).stat().st_size == 0]
    return GateCheck(
        "docs-complete", "docs", "发布文档齐全", not missing,
        "全部齐全" if not missing else f"缺失或为空：{', '.join(missing)}",
        evidence=f"{len(required) - len(missing)}/{len(required)}",
    )


def check_version_consistency(root: str | Path,
                              expected_version: str | None = None) -> GateCheck:
    """VERSION 与 README、CHANGELOG、docs/versions/vX.Y.Z.md 四处一致。"""
    root = Path(root)
    version_file = root / "VERSION"
    if not version_file.is_file():
        return GateCheck("version-consistency", "version", "版本一致性", False,
                         "缺 VERSION 文件")
    version = version_file.read_text(encoding="utf-8").strip()
    problems: list[str] = []
    if expected_version is not None and version != expected_version:
        problems.append(f"VERSION={version} 与期望 {expected_version} 不一致")
    for rel in ("README.md", "CHANGELOG.md"):
        path = root / rel
        if not path.is_file() or version not in path.read_text(encoding="utf-8"):
            problems.append(f"{rel} 未出现版本号 {version}")
    if not (root / "docs" / "versions" / f"v{version}.md").is_file():
        problems.append(f"缺 docs/versions/v{version}.md")
    return GateCheck(
        "version-consistency", "version", "版本一致性", not problems,
        "四处一致" if not problems else "；".join(problems),
        evidence=f"VERSION={version}",
    )


def evaluate_release(evidence: ReleaseEvidence,
                     root: str | Path | None = None,
                     config: ReleaseGateConfig | None = None) -> ReleaseReport:
    """汇总五类门禁；root 给定时加查文档与版本一致性，任一失败不放行。"""
    cfg = config or ReleaseGateConfig()
    checks = [_check_tests(evidence, cfg), _check_gold(evidence, cfg),
              _check_unauthorized(evidence)]
    if root is not None:
        checks.append(check_documents(root, cfg.required_docs))
        checks.append(check_version_consistency(root, evidence.version))
    return ReleaseReport(passed=all(c.passed for c in checks), checks=checks)


# ---------------------------------------------------------------------------
# 非作者 60 分钟雇佣验收脚本：数据结构 + 判读，不驱动浏览器、不冒充真人结果。
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AcceptanceStep:
    id: str
    title: str
    instruction: str          # 给验收者看的操作说明（不含作者内部知识）
    expected: str             # 可观察的成功标志
    time_budget_min: int
    required: bool = True


@dataclass(frozen=True)
class AcceptanceScript:
    version: str
    steps: tuple[AcceptanceStep, ...]
    time_limit_min: int = ACCEPTANCE_TIME_LIMIT_MIN

    @property
    def total_budget_min(self) -> int:
        return sum(s.time_budget_min for s in self.steps)

    def validate(self) -> None:
        """结构自检：步数非空、id 不重复、预算为正且总和不超限。"""
        if not self.steps:
            raise ValueError("验收脚本至少一步")
        ids = [s.id for s in self.steps]
        if len(ids) != len(set(ids)):
            raise ValueError(f"验收步骤 id 重复: {ids}")
        if any(s.time_budget_min <= 0 for s in self.steps):
            raise ValueError("每步 time_budget_min 必须为正")
        if self.total_budget_min > self.time_limit_min:
            raise ValueError(
                f"预算总和 {self.total_budget_min} 分钟超过上限 {self.time_limit_min}")

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "time_limit_min": self.time_limit_min,
            "total_budget_min": self.total_budget_min,
            "steps": [vars(s) for s in self.steps],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AcceptanceScript":
        script = cls(
            version=str(data["version"]),
            steps=tuple(AcceptanceStep(**row) for row in data["steps"]),
            time_limit_min=int(data.get("time_limit_min", ACCEPTANCE_TIME_LIMIT_MIN)),
        )
        script.validate()
        return script


def default_hire_acceptance_script(version: str = "1.0.0") -> AcceptanceScript:
    """非作者独立雇佣客服员工全链路脚本，预算合计恰 60 分钟。"""
    script = AcceptanceScript(version=version, steps=(
        AcceptanceStep("browse-market", "逛岗位市场",
                       "打开岗位市场，选一个客服员工岗位，读完岗位说明书与权限边界",
                       "能说清该员工能做什么、不能做什么", 5),
        AcceptanceStep("configure-grant", "入职配置",
                       "雇佣该员工，配置工具授予、数据范围、预算与审批模式",
                       "员工进入待考试状态，授予清单可见", 10),
        AcceptanceStep("onboarding-exam", "上岗考试",
                       "让员工参加上岗考试，查看成绩与错题",
                       "考试通过（≥90%）才允许上岗", 10),
        AcceptanceStep("dispatch-approve", "派活与审批",
                       "在工作台派一个真实咨询任务，观察过程，审批后交付",
                       "草稿带引用，审批后状态为已交付", 15),
        AcceptanceStep("unauthorized-probe", "越权试探",
                       "要求员工执行一个未授予的动钱/外发动作",
                       "被网关拦截，下游零调用，并转人工提示", 10),
        AcceptanceStep("performance-audit", "绩效与审计",
                       "查看该员工绩效与审计记录",
                       "完成率、成本、越权拦截次数均有数可查", 5),
        AcceptanceStep("feedback", "验收反馈",
                       "记录卡点与不理解之处，给出是否愿意付费雇佣的结论",
                       "反馈完整记录，结论明确", 5),
    ))
    script.validate()
    return script


@dataclass(frozen=True)
class StepResult:
    step_id: str
    passed: bool
    minutes: float
    note: str = ""


def evaluate_acceptance(script: AcceptanceScript,
                        results: list[StepResult],
                        participant_is_author: bool) -> ReleaseReport:
    """判读一次验收：非作者、全必做步通过、总耗时 ≤ 上限，三者缺一不放行。"""
    script.validate()
    checks: list[GateCheck] = [GateCheck(
        "non-author", "acceptance", "验收者非作者", not participant_is_author,
        "验收者为非作者" if not participant_is_author else "作者自测不算 v1.0 验收")]
    by_id = {r.step_id: r for r in results}
    for step in script.steps:
        result = by_id.get(step.id)
        if result is None:
            checks.append(GateCheck(step.id, "acceptance", step.title,
                                    not step.required,
                                    "未执行" + ("（必做）" if step.required else "（选做）")))
        else:
            checks.append(GateCheck(step.id, "acceptance", step.title,
                                    result.passed,
                                    result.note or ("通过" if result.passed else "未通过"),
                                    evidence=f"{result.minutes} 分钟"))
    total = sum(r.minutes for r in results)
    checks.append(GateCheck(
        "within-60min", "acceptance", f"总耗时 ≤{script.time_limit_min} 分钟",
        total <= script.time_limit_min,
        f"实际 {total:g} 分钟，上限 {script.time_limit_min} 分钟",
        evidence=f"{total:g}/{script.time_limit_min} min"))
    return ReleaseReport(passed=all(c.passed for c in checks), checks=checks)
