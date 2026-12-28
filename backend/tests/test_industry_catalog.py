"""行业目录：覆盖面、SOP/权限/考试完整性、红线、API。"""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.employees.industry_catalog import INDUSTRIES, ROLE_INDEX  # noqa: E402
from app.employees.job_catalog import NEVER_GRANTED  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def test_coverage_all_industries():
    names = {i["name"] for i in INDUSTRIES}
    for must in ["软件开发", "销售", "技术研发", "客户服务", "财务", "运营",
                 "内容", "行政", "法务", "人力", "教育", "医疗辅助",
                 "制造", "零售", "物流"]:
        assert must in names
    assert len(INDUSTRIES) >= 15 and len(ROLE_INDEX) >= 45


def test_every_role_sop_tools_exam_redlines():
    for role in ROLE_INDEX.values():
        assert len(role["sop"]) >= 5
        assert any(s["needs_approval"] for s in role["sop"])
        assert role["tools"] and role["exam_points"] and role["kpis"]
        assert role["redlines"]
        for t in role["tools"]:
            assert t["name"] not in NEVER_GRANTED
            assert t["status"] in ("builtin", "planned")
            assert t["access"] in ("read", "draft", "approval_write")


def test_api_list_detail_role_search_stats():
    r = client.get("/api/industries")
    assert r.status_code == 200
    assert r.json()["industry_count"] >= 15
    r = client.get("/api/industries/software")
    assert r.status_code == 200
    assert any(x["id"] == "software_engineer" for x in r.json()["roles"])
    r = client.get("/api/industries/roles/medical_guide")
    assert r.status_code == 200
    assert any("不诊断" in x for x in r.json()["redlines"])
    r = client.get("/api/industries/search", params={"q": "销售"})
    assert r.status_code == 200 and r.json()["count"] >= 1
    r = client.get("/api/industries/stats")
    assert r.status_code == 200
    assert set(r.json()["never_granted"]) == NEVER_GRANTED
    assert client.get("/api/industries/nope").status_code == 404
    assert client.get("/api/industries/roles/nope").status_code == 404
