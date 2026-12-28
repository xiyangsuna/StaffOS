"""知识库对接+公网数据源：导入/隔离/发布/检索降级标注/搜索适配。"""
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, "backend")
from app import knowledge_hub as kh  # noqa: E402
from app import main  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)
EMP = "kh-test-employer"


@pytest.fixture(autouse=True)
def cleanup():
    yield
    for s in c.get(f"/api/knowledge/sources?employer_id={EMP}").json()["sources"]:
        c.delete(f"/api/knowledge/sources/{s['id']}?employer_id={EMP}")
    main.KB[:] = [d for d in main.KB if d.get("origin") != "knowledge_hub"]


def test_text_import_search_isolation_and_publish():
    r = c.post("/api/knowledge/import/text", json={
        "employer_id": EMP, "title": "本店保修细则", "format": "markdown",
        "content": "# 保修\n本店电子产品保修两年，碎屏险单独购买。" * 3,
        "source_label": "商家手册.md"})
    assert r.status_code == 200
    src = r.json()["source"]
    assert src["chunk_count"] >= 1 and src["vectorized"] is False

    hit = c.post("/api/knowledge/search", json={
        "query": "保修几年", "employer_id": EMP}).json()
    assert hit["status"] == "verified" and hit["mode"] == "lexical_fallback"
    assert hit["results"][0]["citation"]["title"] == "本店保修细则"
    assert "不冒充向量" in hit["note"]

    other = c.post("/api/knowledge/search", json={
        "query": "保修几年", "employer_id": "someone-else"}).json()
    assert other["results"] == [] and other["status"] == "partial"
    assert c.delete(f"/api/knowledge/sources/{src['id']}"
                    "?employer_id=someone-else").status_code == 404

    main.kb_search("保修")  # 预热检索特征缓存：全量顺序下 publish 新文档也须可见
    pub = c.post(f"/api/knowledge/sources/{src['id']}/publish"
                 f"?employer_id={EMP}").json()
    assert pub["published_chunks"] >= 1
    assert any(d["title"] == "本店保修细则" for d in main.kb_search("保修"))


def test_url_import_ssrf_guard_and_html(monkeypatch):
    assert c.post("/api/knowledge/import/url", json={
        "employer_id": EMP, "url": "http://127.0.0.1/admin"}).status_code == 400
    monkeypatch.setattr(kh, "_guard_url", lambda url: None)
    monkeypatch.setattr(kh, "_http_get_text", lambda url: (
        "<html><head><title>配送说明</title><script>x()</script></head>"
        "<body><p>同城配送两小时送达</p></body></html>", "text/html"))
    r = c.post("/api/knowledge/import/url", json={
        "employer_id": EMP, "url": "https://example.com/delivery"})
    assert r.status_code == 200
    assert r.json()["source"]["title"] == "配送说明"


def test_notion_style_import():
    r = c.post("/api/knowledge/import/notion", json={
        "employer_id": EMP, "pages": [{
            "id": "page-1", "title": "售后 SOP",
            "blocks": [
                {"type": "heading_1", "heading_1": {"rich_text": [
                    {"plain_text": "售后处理"}]}},
                {"type": "paragraph", "text": "先安抚再核单号"}]}]})
    assert r.status_code == 200 and r.json()["imported"] == 1
    hit = c.post("/api/knowledge/search", json={
        "query": "安抚 核单号", "employer_id": EMP}).json()
    assert hit["results"] and hit["results"][0]["origin"] == "notion:page-1"


def test_web_search_adapters_and_degraded_fallback(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    monkeypatch.setattr(kh, "_http_post", lambda url, payload, headers=None: {
        "results": [{"title": "T", "url": "https://a.example/1",
                     "content": "摘要", "score": 0.9},
                    {"title": "dup", "url": "https://a.example/1",
                     "content": "重复"}]})
    out = c.post("/api/knowledge/web-search",
                 json={"query": "最新政策", "provider": "tavily"}).json()
    assert out["provider"] == "tavily" and out["degraded"] is False
    assert len(out["results"]) == 1  # 去重

    monkeypatch.delenv("TAVILY_API_KEY")
    monkeypatch.delenv("SEARXNG_BASE_URL", raising=False)
    monkeypatch.setattr(kh, "search_public_fallback", lambda q, top: [
        kh._norm("维基条目", "https://zh.wikipedia.org/wiki/x", "简介",
                 "wikipedia")])
    # _PROVIDERS 在导入期绑定原函数，替换表项模拟公开源
    monkeypatch.setitem(kh._PROVIDERS, "public",
                        lambda q, top: [kh._norm(
                            "维基条目", "https://zh.wikipedia.org/wiki/x",
                            "简介", "wikipedia")])
    out = c.post("/api/knowledge/web-search", json={"query": "某概念"}).json()
    assert out["provider"] == "public" and out["degraded"] is True
    assert "降级" in out["note"] and out["errors"]  # tavily/searxng 未配置如实


def test_status_honest_labels(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.delenv("STAFFOS_EMBEDDING_BASE_URL", raising=False)
    st = c.get("/api/knowledge/status").json()
    assert st["embedding"]["mode"] == "lexical_fallback"
    assert st["web_search"]["tavily"]["configured"] is False
    assert st["web_search"]["public_fallback"]["configured"] is True
    assert "NOTION_API_KEY" in st["notion"]["note"]
