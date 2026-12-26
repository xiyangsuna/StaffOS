import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.integrations import (NOT_CONNECTED_NOTE, IntegrationError,
                              IntegrationRegistry, LocalCrmLeadAdapter,
                              LocalOcrAdapter, LocalRagCitationAdapter,
                              LocalSemanticMetricAdapter)


# ---------------------------------------------------------------- RAG 引用
def test_rag_normalize_ragflow_shape_dedup_sort():
    adapter = LocalRagCitationAdapter()
    cites = adapter.normalize([
        {"chunk_id": "c1", "document_name": "退货政策", "content": "7天无理由",
         "similarity": 0.82, "page": 2},
        {"chunk_id": "c2", "document_name": "运费说明", "content": "满99免邮",
         "similarity": 0.95},
        {"chunk_id": "c1", "document_name": "退货政策", "content": "7天无理由退货",
         "similarity": 0.88},
    ])
    assert [c.id for c in cites] == ["c2", "c1"]  # 按分降序
    assert cites[1].score == 0.88  # 同 id 保留最高分
    assert cites[0].to_dict()["title"] == "运费说明"  # 兼容 {id,title}


def test_rag_normalize_internal_shape_and_drop_no_evidence():
    cites = LocalRagCitationAdapter().normalize([
        {"id": "kb-1", "title": "发票开具", "body": "支持电子普通发票"},
        {"id": "kb-2", "title": "无正文", "body": "  "},   # 无依据丢弃
        {"title": "无 id", "body": "有正文也没用"},        # 无 id 丢弃
        "不是 dict",
    ])
    assert [c.id for c in cites] == ["kb-1"]
    assert LocalRagCitationAdapter.render([]) == "（无引用依据）"
    assert "[1] 《发票开具》" in LocalRagCitationAdapter.render(cites)


# --------------------------------------------------------------------- OCR
def test_ocr_plain_text_invoice_fields():
    result = LocalOcrAdapter().extract("发票：杭州云杉科技 金额120000 税额15600")
    assert result.fields["seller"] == "杭州云杉科技"
    assert result.fields["amount"] == 120000
    assert result.fields["tax"] == 15600
    assert result.missing == () and result.needs_review is False
    assert result.connected is False  # 未接入外部服务，明确标注


def test_ocr_paddleocr_rows_low_confidence_needs_review():
    raw = [[[0, 0], ("发票：宁波海桥贸易", 0.97)],
           [[0, 1], ("金额 80,000 税额 10400", 0.62)]]
    result = LocalOcrAdapter().extract(raw)
    assert result.fields["amount"] == 80000
    assert result.confidence == 0.62  # 木桶短板
    assert result.needs_review is True


def test_ocr_missing_fields_not_fabricated():
    result = LocalOcrAdapter().extract({"markdown": "一张模糊的票据照片"})
    assert result.fields == {}
    assert set(result.missing) == {"seller", "amount"}
    assert result.needs_review is True
    with pytest.raises(IntegrationError):
        LocalOcrAdapter().extract(42)


# -------------------------------------------------------------- 语义层指标
def test_semantic_metric_by_id_and_alias_with_definition():
    adapter = LocalSemanticMetricAdapter()
    by_id = adapter.query("sales_total")
    by_alias = adapter.query("销售额")
    assert by_id.confidence == by_alias.confidence == "verified"
    assert by_id.value == 128450 and by_id.unit == "元"
    assert "口径" in by_id.render() and "昨日 24:00" in by_id.render()
    assert by_id.connected is False


def test_semantic_unknown_metric_partial_and_sql_rejected():
    adapter = LocalSemanticMetricAdapter(
        registry={"m1": {"name": "指标一", "value": 1, "unit": "个",
                         "definition": "定义", "cutoff": "昨日"}},
        aliases={"指标一": "m1"})
    unknown = adapter.query("不存在的指标")
    assert unknown.confidence == "partial" and unknown.value is None
    assert "指标一" in unknown.render()
    with pytest.raises(IntegrationError):
        adapter.query("SELECT * FROM orders")
    with pytest.raises(IntegrationError):
        adapter.query_sql("SELECT 1")


# ---------------------------------------------------------------- CRM 线索
LEADS = [
    {"id": "L01", "company": "杭州云杉科技", "contact": "王经理",
     "stage": "已报价", "amount": 120000, "days_since_follow": 6},
    {"id": "L02", "company": {"name": "宁波海桥贸易"},  # Twenty 嵌套形状
     "contact": {"name": "李总"}, "stage": "需求确认",
     "amount": {"amountMicros": 80_000_000_000, "currencyCode": "CNY"},
     "days_since_follow": 3},
    {"id": "L03", "stage": "无公司名，丢弃"},
]


def test_crm_normalize_sort_and_due():
    adapter = LocalCrmLeadAdapter(LEADS)
    leads = adapter.list_leads()
    assert [l.id for l in leads] == ["L01", "L02"]  # 未跟进天数降序
    assert leads[1].company == "宁波海桥贸易"
    assert leads[1].amount == 80000  # amountMicros 归一
    assert [l.id for l in adapter.due_followups(5)] == ["L01"]


def test_crm_read_only_writes_rejected():
    adapter = LocalCrmLeadAdapter(LEADS)
    for write in (adapter.create_lead, adapter.update_lead, adapter.delete_lead):
        with pytest.raises(IntegrationError):
            write({"company": "新公司"})


# ------------------------------------------------------------------ 注册表
def test_registry_statuses_all_labeled_not_connected():
    registry = IntegrationRegistry(crm=LocalCrmLeadAdapter(LEADS))
    statuses = registry.statuses()
    assert [s["name"] for s in statuses] == [
        "rag_citation", "ocr", "semantic_metric", "crm_lead"]
    assert all(s["connected"] is False and s["mode"] == "local"
               for s in statuses)
    assert all(NOT_CONNECTED_NOTE in s["note"] for s in statuses)
    assert registry.all_connected() is False
