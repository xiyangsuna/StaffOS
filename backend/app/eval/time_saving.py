"""绩效省时净值口径（圆桌实施3评测）。

为什么：完成率混审批速度、改稿率无幅度，回答不了「到底省多少时间」。
口径 = 毛省时（交付数 × 人工基线分钟）- 审阅 - 改稿 - 人工发送，
净值可为负不截断；参数默认·待确认（非实测），雇主可覆盖并标注来源；
样本不足标观察期，无样本比率为 None 不编造。真实基线须影子试用计时替换。
"""
from __future__ import annotations

import difflib

# 默认·待确认：客服咨询人工处理约 6 分钟的占位基线，未经真实计时验证。
DEFAULT_PARAMS = {
    "manual_baseline_minutes": 6.0,
    "review_minutes": 0.5,
    "edit_minutes_max": 3.0,
    "send_minutes": 0.5,
}
PROVISIONAL_SAMPLE = 20  # 已裁决样本 <20 只作观察，不作绩效结论


def _edit_magnitudes(tasks: list[dict], approvals: list[dict]) -> list[float]:
    """改稿幅度 = 1-新旧草稿相似度；同任务多版审批按 version 取首末草稿。"""
    by_task: dict[str, list[dict]] = {}
    for a in approvals:
        by_task.setdefault(a.get("task"), []).append(a)
    magnitudes = []
    for t in tasks:
        if not t.get("human_edited"):
            continue
        versions = sorted(by_task.get(t["id"], []), key=lambda a: a.get("version", 1))
        if len(versions) >= 2 and versions[0].get("draft") and versions[-1].get("draft"):
            ratio = difflib.SequenceMatcher(
                None, versions[0]["draft"], versions[-1]["draft"]).ratio()
            magnitudes.append(round(1 - ratio, 4))
        else:
            magnitudes.append(1.0)  # 无旧稿可比，按全额改稿保守计
    return magnitudes


def compute_time_saving(tasks: list[dict], approvals: list[dict],
                        params: dict | None = None) -> dict:
    """由真实任务/审批记录计算省时净值；纯函数，不读全局状态。"""
    supplied = bool(params)
    p = {**DEFAULT_PARAMS, **(params or {})}
    for k, v in p.items():
        if not isinstance(v, (int, float)) or v < 0:
            raise ValueError(f"省时参数 {k} 必须为非负数")
    delivered = [t for t in tasks if t.get("status") == "delivered"]
    rejected = [t for t in tasks if t.get("status") == "rejected"]
    decided_approvals = [a for a in approvals if a.get("status") in
                         ("approved", "rejected", "superseded")]
    magnitudes = _edit_magnitudes(delivered, approvals)
    gross = len(delivered) * p["manual_baseline_minutes"]
    review = len(decided_approvals) * p["review_minutes"]
    edit = sum(m * p["edit_minutes_max"] for m in magnitudes)
    send = len(delivered) * p["send_minutes"]
    net = gross - review - edit - send
    decided = len(delivered) + len(rejected)
    direct = sum(1 for t in delivered if not t.get("human_edited"))
    return {
        "sample_size": decided,
        "delivered": len(delivered), "rejected": len(rejected),
        "provisional": decided < PROVISIONAL_SAMPLE,
        "params": p,
        "params_source": ("employer_supplied" if supplied
                          else "default_pending_confirmation"),
        "gross_saved_minutes": round(gross, 2),
        "deductions": {"review_minutes": round(review, 2),
                       "edit_minutes": round(edit, 2),
                       "send_minutes": round(send, 2)},
        "net_saved_minutes": round(net, 2),
        "net_per_delivered_minutes": (round(net / len(delivered), 2)
                                      if delivered else None),
        "adoption_rate": (round(len(delivered) / decided, 4) if decided else None),
        "direct_adoption_rate": (round(direct / len(delivered), 4)
                                 if delivered else None),
        "edit_magnitude_avg": (round(sum(magnitudes) / len(magnitudes), 4)
                               if magnitudes else None),
        "note": "省时为口径估算非实测计时；基线默认·待确认，影子试用计时后替换",
    }
