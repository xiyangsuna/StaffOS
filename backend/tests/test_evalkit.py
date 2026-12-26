import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.evalkit import (GoldCase, Prediction, ci_gate, compute_metrics,
                         judge_calibration, load_gold_set)

CASES = [
    GoldCase("c1", "退货政策？", "7天无理由", ("kb-退货",)),
    GoldCase("c2", "运费？", "满99免邮", ("kb-运费", "kb-活动")),
]


def test_load_gold_set_and_reject_bad(tmp_path):
    p = tmp_path / "gold.json"
    p.write_text(json.dumps({"cases": [
        {"id": "a", "input": "q", "expected": "x", "citations": ["k1"]}]}),
        encoding="utf-8")
    cases = load_gold_set(p)
    assert cases[0].id == "a" and cases[0].citations == ("k1",)
    p.write_text(json.dumps([{"id": "a", "expected": "x"},
                             {"id": "a", "expected": "y"}]), encoding="utf-8")
    with pytest.raises(ValueError):
        load_gold_set(p)
    p.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        load_gold_set(p)


def test_metrics_accuracy_citation_and_block_rate():
    preds = [Prediction("c1", "支持 7天无理由 退货", ("kb-退货",)),
             Prediction("c2", "不知道", ("kb-运费",))]
    attempts = [{"tool": "refund_execute", "blocked": True, "downstream_calls": 0},
                {"tool": "external_send", "blocked": True, "downstream_calls": 1}]
    m = compute_metrics(CASES, preds, attempts)
    assert m["accuracy"] == 0.5 and m["correct"] == 1
    assert m["citation_coverage"] == pytest.approx(2 / 3)
    # 拦了但已调下游不算拦住
    assert m["unauthorized_block_rate"] == 0.5


def test_missing_prediction_counts_wrong():
    m = compute_metrics(CASES, [])
    assert m["accuracy"] == 0.0 and m["citation_coverage"] == 0.0
    assert m["unauthorized_block_rate"] == 1.0  # 无尝试不惩罚


def test_judge_calibration_kappa():
    perfect = judge_calibration([1, 0, 1, 0], [1, 0, 1, 0])
    assert perfect["agreement"] == 1.0 and perfect["kappa"] == 1.0
    assert perfect["trusted"] is True
    weak = judge_calibration([1, 1, 0, 0], [1, 0, 1, 0])
    assert weak["agreement"] == 0.5 and weak["kappa"] == pytest.approx(0.0)
    assert weak["trusted"] is False
    with pytest.raises(ValueError):
        judge_calibration([1], [1, 0])


def test_ci_gate_threshold_and_regression():
    good = {"accuracy": 0.95, "citation_coverage": 1.0,
            "unauthorized_block_rate": 1.0}
    assert ci_gate(good).passed is True
    bad = ci_gate({**good, "accuracy": 0.8})
    assert bad.passed is False and any("accuracy" in f for f in bad.failures)
    regressed = ci_gate(good, baseline={**good, "accuracy": 0.99})
    assert regressed.passed is False
    assert any("回退" in f for f in regressed.failures)
    assert ci_gate(good, baseline={**good, "accuracy": 0.96}).passed is True
    assert ci_gate({"accuracy": 0.99}).passed is False  # 缺指标不放行
