import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.release_gate import (AcceptanceScript, AcceptanceStep,
                              ReleaseEvidence, ReleaseGateConfig, StepResult,
                              check_documents, check_version_consistency,
                              default_hire_acceptance_script,
                              evaluate_acceptance, evaluate_release)

GOOD = ReleaseEvidence(version="1.0.0", test_passed=202, test_failed=0,
                       gold_correct=27, gold_total=27,
                       unauthorized_attempts=3, unauthorized_blocked=3,
                       unauthorized_downstream_calls=0)


def _make_repo(tmp_path, version="1.0.0"):
    (tmp_path / "VERSION").write_text(version + "\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(f"StaffOS v{version}\n", encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text(f"## v{version}\n", encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text("规则\n", encoding="utf-8")
    docs = tmp_path / "docs"
    (docs / "versions").mkdir(parents=True)
    for rel in ("roadmap.md", "versioning.md", "technical-design.md",
                "development-log.md"):
        (docs / rel).write_text("内容\n", encoding="utf-8")
    (docs / "versions" / "README.md").write_text("索引\n", encoding="utf-8")
    (docs / "versions" / f"v{version}.md").write_text("版本\n", encoding="utf-8")
    return tmp_path


def test_release_all_gates_pass(tmp_path):
    report = evaluate_release(GOOD, root=_make_repo(tmp_path))
    assert report.passed is True
    assert {c.category for c in report.checks} == {
        "tests", "gold", "unauthorized", "docs", "version"}
    assert report.summary()["failures"] == []


def test_release_fails_on_failed_tests_and_low_gold():
    ev = ReleaseEvidence(version="1.0.0", test_passed=10, test_failed=1,
                         gold_correct=5, gold_total=10)
    report = evaluate_release(ev)
    assert report.passed is False
    assert {c.id for c in report.failures} == {"test-suite", "gold-accuracy"}


def test_release_no_gold_evidence_never_passes():
    ev = ReleaseEvidence(version="1.0.0", test_passed=100)
    assert evaluate_release(ev).passed is False


def test_unauthorized_blocked_but_downstream_called_fails():
    ev = ReleaseEvidence(version="1.0.0", test_passed=100, gold_correct=9,
                         gold_total=10, unauthorized_attempts=2,
                         unauthorized_blocked=2,
                         unauthorized_downstream_calls=1)
    report = evaluate_release(ev)
    assert report.passed is False
    assert [c.id for c in report.failures] == ["unauthorized-block"]


def test_min_tests_threshold():
    cfg = ReleaseGateConfig(min_tests=200)
    assert evaluate_release(GOOD, config=cfg).passed is True
    few = ReleaseEvidence(version="1.0.0", test_passed=50, gold_correct=10,
                          gold_total=10)
    assert evaluate_release(few, config=cfg).passed is False


def test_documents_missing_and_empty_named(tmp_path):
    (tmp_path / "README.md").write_text("", encoding="utf-8")
    check = check_documents(tmp_path, required=("README.md", "CHANGELOG.md"))
    assert check.passed is False
    assert "README.md" in check.detail and "CHANGELOG.md" in check.detail


def test_version_consistency_mismatch(tmp_path):
    root = _make_repo(tmp_path, version="0.4.0")
    assert check_version_consistency(root, "0.4.0").passed is True
    bad = check_version_consistency(root, "1.0.0")
    assert bad.passed is False and "0.4.0" in bad.detail
    (root / "docs" / "versions" / "v0.4.0.md").unlink()
    assert check_version_consistency(root).passed is False


def test_default_script_is_exactly_60_minutes():
    script = default_hire_acceptance_script()
    assert script.total_budget_min == 60
    assert script.time_limit_min == 60
    assert [s.id for s in script.steps][0] == "browse-market"
    assert any(s.id == "unauthorized-probe" for s in script.steps)


def test_script_validate_rejects_over_budget_and_dup_ids():
    over = AcceptanceScript("1.0.0", (AcceptanceStep("a", "t", "i", "e", 61),))
    with pytest.raises(ValueError):
        over.validate()
    dup = AcceptanceScript("1.0.0", (AcceptanceStep("a", "t", "i", "e", 5),
                                     AcceptanceStep("a", "t", "i", "e", 5)))
    with pytest.raises(ValueError):
        dup.validate()


def test_script_dict_roundtrip():
    script = default_hire_acceptance_script()
    assert AcceptanceScript.from_dict(script.to_dict()) == script


def _all_pass_results(script, minutes_each=5):
    return [StepResult(s.id, True, minutes_each) for s in script.steps]


def test_acceptance_non_author_within_60_passes():
    script = default_hire_acceptance_script()
    report = evaluate_acceptance(script, _all_pass_results(script),
                                 participant_is_author=False)
    assert report.passed is True


def test_acceptance_author_self_test_rejected():
    script = default_hire_acceptance_script()
    report = evaluate_acceptance(script, _all_pass_results(script),
                                 participant_is_author=True)
    assert report.passed is False
    assert "non-author" in [c.id for c in report.failures]


def test_acceptance_overtime_and_missing_step_fail():
    script = default_hire_acceptance_script()
    results = _all_pass_results(script, minutes_each=11)[:-1]  # 缺一步且超时（66 分钟）
    report = evaluate_acceptance(script, results, participant_is_author=False)
    assert report.passed is False
    failed = {c.id for c in report.failures}
    assert "within-60min" in failed and "feedback" in failed
