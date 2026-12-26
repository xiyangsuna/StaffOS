import sys
import threading

import pytest

sys.path.insert(0, "backend")
from app.job_catalog import NEVER_GRANTED
from app.template_market import (TemplateMarket, TemplateMarketError,
                                 validate_template_spec)

SPEC = {"name": "小商家客服", "desc": "接待咨询、查订单、草拟回复",
        "category": "客服", "tools": ["kb_search", "order_lookup"],
        "data_scope": "本店知识库与订单（只读）", "daily_budget": 50,
        "approval_mode": "per_item", "skill_pack_ids": ["content_creation"]}


def published(market=None, owner="alice", spec=None):
    market = market or TemplateMarket()
    tpl = market.create_template(owner, spec or dict(SPEC))
    market.submit_for_review(tpl.id, owner)
    market.review(tpl.id, "reviewer", approve=True)
    return market, tpl


def test_validate_rejects_never_granted_and_unknown_tools():
    for tool in sorted(NEVER_GRANTED):
        issues = validate_template_spec({**SPEC, "tools": ["kb_search", tool]})
        assert any("永不授权" in i for i in issues), tool
    assert any("未注册" in i for i in validate_template_spec(
        {**SPEC, "tools": ["made_up_tool"]}))
    assert validate_template_spec(SPEC) == []
    with pytest.raises(TemplateMarketError):
        TemplateMarket().create_template("alice", {**SPEC, "tools": ["external_send"]})


def test_validate_bounds():
    assert validate_template_spec({**SPEC, "name": ""})
    assert validate_template_spec({**SPEC, "tools": []})
    assert validate_template_spec({**SPEC, "daily_budget": 0})
    assert validate_template_spec({**SPEC, "daily_budget": 100000})
    assert validate_template_spec({**SPEC, "approval_mode": "auto"})
    assert validate_template_spec({**SPEC, "category": "不存在"})
    assert validate_template_spec({**SPEC, "tools": ["kb_search", "kb_search"]})


def test_lifecycle_review_flow():
    m = TemplateMarket()
    tpl = m.create_template("alice", dict(SPEC))
    assert tpl.status == "draft" and tpl.version == 1
    assert m.list_market() == []  # 草稿不上架
    with pytest.raises(TemplateMarketError):
        m.install(tpl.id, "bob")  # 未发布不可安装
    m.submit_for_review(tpl.id, "alice")
    with pytest.raises(TemplateMarketError):
        m.review(tpl.id, "alice", approve=True)  # 不可自审
    with pytest.raises(TemplateMarketError):
        m.review(tpl.id, "reviewer", approve=False)  # 驳回须理由
    m.review(tpl.id, "reviewer", approve=False, note="描述太简略")
    assert tpl.status == "rejected" and tpl.review_note == "描述太简略"
    m.update_template(tpl.id, "alice", {"desc": "接待咨询、查订单/政策、草拟回复、工单分诊"})
    assert tpl.version == 2 and tpl.status == "draft" and len(tpl.history) == 3  # 创建+驳回+修改
    m.submit_for_review(tpl.id, "alice")
    m.review(tpl.id, "reviewer", approve=True)
    assert tpl.status == "published"
    assert [t["id"] for t in m.list_market()] == [tpl.id]


def test_owner_only_and_published_immutable_revise():
    m, tpl = published()
    with pytest.raises(TemplateMarketError):
        m.update_template(tpl.id, "alice", {"name": "改名"})  # 已发布不可原地改
    with pytest.raises(TemplateMarketError):
        m.revise(tpl.id, "mallory", {"name": "盗改"})
    m.revise(tpl.id, "alice", {"name": "小商家客服 Pro"})
    assert tpl.version == 2 and tpl.status == "pending_review"
    assert m.list_market() == []  # 新版审核期间下架
    m.review(tpl.id, "reviewer", approve=True)
    assert m.list_market()[0]["name"] == "小商家客服 Pro"


def test_rating_install_and_grant_spec():
    m, tpl = published()
    m.rate(tpl.id, "bob", 5)
    m.rate(tpl.id, "carol", 3)
    m.rate(tpl.id, "bob", 4)  # 改票覆盖
    assert tpl.rating_count == 2 and tpl.rating_avg == 3.5
    with pytest.raises(TemplateMarketError):
        m.rate(tpl.id, "dave", 6)
    result = m.install(tpl.id, "bob")
    assert result["installs"] == 1
    grant = result["grant"]
    assert grant["tools"] == ["kb_search", "order_lookup"]
    assert not (set(grant["tools"]) & NEVER_GRANTED)
    assert grant["approval_mode"] == "per_item" and grant["daily_budget"] == 50


def test_market_filter_sort_and_share_link():
    m, a = published()
    _, b = published(m, owner="bob", spec={**SPEC, "name": "销售跟进助手",
                                           "category": "销售",
                                           "tools": ["crm_read", "reminder_create"],
                                           "data_scope": "本团队 CRM（只读）"})
    m.install(a.id, "u1"); m.install(a.id, "u2"); m.install(b.id, "u3")
    m.rate(b.id, "u1", 5)
    assert [t["id"] for t in m.list_market()] == [a.id, b.id]  # 按安装数
    assert [t["id"] for t in m.list_market(sort="rating")] == [b.id, a.id]
    assert [t["id"] for t in m.list_market(category="销售")] == [b.id]
    assert [t["id"] for t in m.list_market(keyword="客服")] == [a.id]
    link = m.share_link(a.id, base_url="https://staffos.example/")
    assert link["url"].startswith("https://staffos.example/market/templates/")
    assert m.resolve_share(a.id, link["token"])["id"] == a.id
    with pytest.raises(TemplateMarketError):
        m.resolve_share(a.id, "wrong-token")
    m.archive(a.id, "alice")
    with pytest.raises(TemplateMarketError):
        m.resolve_share(a.id, link["token"])  # 下架后分享失效
    stats = m.stats()
    assert stats["total"] == 2 and stats["total_installs"] == 3
    assert stats["by_status"]["published"] == 1
    assert stats["by_status"]["archived"] == 1


def test_concurrent_installs_count_exactly():
    m, tpl = published()
    threads = [threading.Thread(target=m.install, args=(tpl.id, f"u{i}"))
               for i in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert tpl.installs == 50
