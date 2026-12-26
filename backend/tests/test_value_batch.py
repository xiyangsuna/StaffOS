"""价值批次：知识库导入替换示例 / 定价统一老板语言 / 信任阶梯动钱永不免。"""
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, "backend")
from app import main  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)


@pytest.fixture(autouse=True)
def restore_kb():
    yield
    c.post("/api/value/kb/reset")


def test_kb_import_replaces_sample_with_source_labels():
    before = c.get("/api/value/kb").json()
    assert before["origin"] == "sample" and before["count"] == 10
    r = c.post("/api/value/kb/import", json={
        "employer": "试点店", "source_label": "商家后台政策页导出 2026-12-26",
        "documents": [
            {"title": "本店退货政策", "body": "本店支持签收后 30 天无理由退货，运费商家承担。"},
            {"id": "kb-shop-ship", "title": "本店发货", "body": "本店订单 24 小时内发货。"},
        ]})
    assert r.status_code == 200
    d = r.json()
    assert d["imported"] == 2 and d["total"] == 2 and d["replaced_sample"] is True
    status = c.get("/api/value/kb").json()
    assert status["origin"] == "employer_import" and status["employer"] == "试点店"
    assert all(doc["origin"] == "employer_import" for doc in status["documents"])
    assert all(doc["source"] == "商家后台政策页导出 2026-12-26" for doc in status["documents"])
    # kb_search 立即用雇主政策，不再命中示例
    hits = main.kb_search("退货政策")
    assert hits and hits[0]["title"] == "本店退货政策"


def test_kb_import_validation_and_append_clash():
    dup = c.post("/api/value/kb/import", json={
        "employer": "试点店", "source_label": "手工录入",
        "documents": [{"id": "x", "title": "甲", "body": "一"},
                      {"id": "x", "title": "乙", "body": "二"}]})
    assert dup.status_code == 400
    empty = c.post("/api/value/kb/import", json={
        "employer": "试点店", "source_label": "手工录入",
        "documents": [{"title": " ", "body": "正文"}]})
    assert empty.status_code == 400
    ok = c.post("/api/value/kb/import", json={
        "employer": "试点店", "source_label": "手工录入", "mode": "append",
        "documents": [{"id": "kb-return", "title": "冲突", "body": "与示例 id 冲突"}]})
    assert ok.status_code == 400


def test_pricing_single_boss_language_no_credits():
    r = c.get("/api/value/pricing")
    assert r.status_code == 200
    assert "credit" not in r.text.lower()  # credits 只留内部，不对客户出现
    items = r.json()["items"]
    assert len(items) == 7
    cs = next(i for i in items if i["template_id"] == "customer_service")
    assert cs["monthly_fee_yuan"] == 299
    assert cs["included_consultations_per_month"] == 1000
    assert cs["monthly_cap_consultations"] == 3000
    one = c.get("/api/value/pricing/data_analyst").json()
    assert one["monthly_fee_yuan"] == 499
    assert c.get("/api/value/pricing/nope").status_code == 404


def test_trust_ladder_graduation_and_reset():
    emp = "emp-trust-1"
    for _ in range(3):
        d = c.post(f"/api/value/trust/{emp}/record",
                   json={"decision": "approved", "threshold": 3}).json()
    assert d["clean_streak"] == 3 and d["level"] == "graduated_low_risk"
    check = c.post(f"/api/value/trust/{emp}/check",
                   json={"tool": "draft_write", "risk": "low"}).json()
    assert check["exempt"] is True
    # 改稿清零、毕业撤销
    d = c.post(f"/api/value/trust/{emp}/record", json={"decision": "edited"}).json()
    assert d["clean_streak"] == 0 and d["level"] == "supervised"
    assert c.post(f"/api/value/trust/{emp}/check",
                  json={"tool": "draft_write", "risk": "low"}).json()["exempt"] is False


def test_trust_money_never_exempt_even_graduated():
    emp = "emp-trust-2"
    for _ in range(2):
        c.post(f"/api/value/trust/{emp}/record",
               json={"decision": "approved", "threshold": 2})
    for tool in ("refund_execute", "payment_execute", "external_send", "post_payment"):
        check = c.post(f"/api/value/trust/{emp}/check",
                       json={"tool": tool, "risk": "low"}).json()
        assert check["exempt"] is False and "永不免审" in check["reason"]
    high = c.post(f"/api/value/trust/{emp}/check",
                  json={"tool": "ticket_create", "risk": "high"}).json()
    assert high["exempt"] is False
    status = c.get(f"/api/value/trust/{emp}").json()
    assert status["money_never_exempt"] is True
    assert "refund_execute" in status["never_exempt_tools"]


def test_value_audit_records_events():
    c.get("/api/value/pricing")
    c.post("/api/value/trust/emp-audit/record", json={"decision": "rejected"})
    audit = c.get("/api/value/audit").json()
    assert audit["count"] >= 1
    assert any(i["event"] == "trust_record" and i["employee"] == "emp-audit"
               for i in audit["items"])
