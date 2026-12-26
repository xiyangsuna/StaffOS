import sys
sys.path.insert(0, "backend")
from app.replay import (Recorder, Trajectory, record_from_task, replay_success_rate,
                        replay_with, summarize_value, verify_replay)


def _traj(message="退货政策是什么？", tool="kb_search", params=None, extra=False):
    rec = Recorder("task-1", {"message": message}, employee_id="emp-1",
                   template_id="customer_service", skill_pack_id="content_creation")
    rec.record("intent")
    rec.record("tool", tool=tool, params=params or {"query": "退货", "top_k": 3})
    if extra:
        rec.record("tool", tool="order_read", params={"order_id": "o1"})
    rec.record("reflect", outcome="verified")
    return rec.finish()


def test_recording_steps_tools_and_params_summary():
    t = _traj()
    assert [s.kind for s in t.steps] == ["intent", "tool", "reflect"]
    assert t.steps[1].tool == "kb_search"
    assert t.steps[1].params_summary == {"query": "退货", "top_k": 3}
    assert t.skill_pack_id == "content_creation" and t.fingerprint


def test_params_summary_redacts_secrets_and_truncates():
    s = summarize_value({"api_key": "sk-live-123", "密码": "x", "note": "长" * 200,
                         "nested": {"token": "t", "ok": 1}})
    assert s["api_key"] == "***" and s["密码"] == "***"
    assert s["nested"]["token"] == "***" and s["nested"]["ok"] == 1
    assert s["note"].endswith("(200字)") and len(s["note"]) < 100


def test_deterministic_replay_same_input_same_steps():
    r = verify_replay(_traj(), _traj())
    assert r.same_input and r.deterministic and r.score == 1.0
    assert r.drifts == () and "无漂移" in r.summary()


def test_fingerprint_stable_across_key_order():
    a = _traj(params={"query": "退货", "top_k": 3})
    b = _traj(params={"top_k": 3, "query": "退货"})
    assert a.fingerprint == b.fingerprint


def test_input_drift_breaks_replay():
    r = verify_replay(_traj(), _traj(message="换货政策是什么？"))
    assert not r.same_input and not r.deterministic
    assert r.drifts[0].category == "input_drift"


def test_tool_and_params_drift_detected():
    r = verify_replay(_traj(), _traj(tool="order_read"))
    assert any(d.category == "tool_drift" and d.severity == "major" for d in r.drifts)
    r2 = verify_replay(_traj(), _traj(params={"query": "换货", "top_k": 3}))
    assert any(d.category == "params_drift" and d.severity == "minor" for d in r2.drifts)
    assert not r2.deterministic and r2.score < 1.0


def test_missing_and_extra_step_drift():
    r = verify_replay(_traj(extra=True), _traj())
    assert any(d.category == "missing_step" for d in r.drifts)
    r2 = verify_replay(_traj(), _traj(extra=True))
    assert any(d.category == "extra_step" for d in r2.drifts)


def test_order_drift_detected():
    rec = Recorder("task-1", {"message": "退货政策是什么？"})
    rec.record("tool", tool="kb_search", params={"query": "退货", "top_k": 3})
    rec.record("intent")
    rec.record("reflect", outcome="verified")
    r = verify_replay(_traj(), rec.finish())
    assert any(d.category == "order_drift" for d in r.drifts)


def test_record_from_existing_task_events():
    task = {"id": "t9", "employee": "emp-1", "message": "查订单",
            "events": [{"seq": 1, "kind": "intent", "text": "意图识别：查订单"},
                       {"seq": 2, "kind": "tool", "text": "订单查询 o1"},
                       {"seq": 3, "kind": "reflect", "text": "反思核查"}]}
    t = record_from_task(task)
    assert [s.kind for s in t.steps] == ["intent", "tool", "reflect"]
    assert verify_replay(t, record_from_task(task)).deterministic


def test_serialization_roundtrip_keeps_fingerprint():
    t = _traj()
    back = Trajectory.from_dict(t.to_dict())
    assert back.fingerprint == t.fingerprint
    assert verify_replay(t, back).deterministic


def test_replay_with_runner_and_success_rate():
    recorded = _traj()
    assert replay_with(recorded, lambda _t: _traj()).deterministic
    stats = replay_success_rate([(recorded, _traj()), (recorded, _traj(tool="order_read"))])
    assert stats["total"] == 2 and stats["deterministic"] == 1
    assert stats["success_rate"] == 0.5
    assert replay_success_rate([])["success_rate"] is None
