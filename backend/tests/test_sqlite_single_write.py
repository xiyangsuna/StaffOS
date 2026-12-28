"""批次A地基收口：SQLite 单写、JSON 迁移/导出备份、chief 持久化。"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient  # noqa: E402
import app.main as m  # noqa: E402

client = TestClient(m.app)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "STATE", m.fresh_state())
    monkeypatch.setattr(m, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.delenv("STAFFOS_STORE", raising=False)
    monkeypatch.delenv("STAFFOS_API_KEY", raising=False)
    return tmp_path


def test_save_writes_sqlite_and_json_export(isolated):
    m.STATE["seq"] = 7
    m.save()
    assert (isolated / "staffos.db").exists()
    exported = json.loads((isolated / "state.json").read_text(encoding="utf-8"))
    assert exported["seq"] == 7 and exported["chief_plans"] == {}
    # 删掉导出备份后仍从 SQLite 读回（单写事实源）
    (isolated / "state.json").unlink()
    assert m.load_state()["seq"] == 7


def test_startup_migrates_json_when_no_db(isolated):
    legacy = m.fresh_state()
    legacy["seq"] = 42
    (isolated / "state.json").write_text(json.dumps(legacy), encoding="utf-8")
    loaded = m.load_state()
    assert loaded["seq"] == 42
    assert (isolated / "staffos.db").exists()
    # 迁移后 JSON 导出备份回到原路径，再次加载以库为准
    assert json.loads((isolated / "state.json").read_text(encoding="utf-8"))["seq"] == 42
    assert m.load_state()["seq"] == 42


def test_external_json_edit_reimported(isolated):
    m.STATE["seq"] = 1
    m.save()
    edited = json.loads((isolated / "state.json").read_text(encoding="utf-8"))
    edited["seq"] = 99
    (isolated / "state.json").write_text(json.dumps(edited), encoding="utf-8")
    assert m.load_state()["seq"] == 99
    (isolated / "state.json").unlink()
    assert m.load_state()["seq"] == 99  # 已导入库


def test_chief_plans_runs_persist_to_state(isolated):
    plan = client.post("/api/chief/plan", json={"message": "退货政策是什么"}).json()
    assert plan["id"] in m.STATE["chief_plans"]
    run = client.post("/api/chief/dispatch", json={"message": "你好"}).json()
    assert run["id"] in m.STATE["chief_runs"]
    ok = client.post("/api/chief/accept",
                     json={"run_id": run["id"], "decision": "accept"}).json()
    assert ok["status"] == "delivered"
    # 模拟重启：从 SQLite 重读，plans/runs 与验收状态都在
    reloaded = m.load_state()
    assert plan["id"] in reloaded["chief_plans"]
    assert reloaded["chief_runs"][run["id"]]["status"] == "delivered"
    got = client.get(f"/api/chief/runs/{run['id']}").json()
    assert got["status"] == "delivered"
