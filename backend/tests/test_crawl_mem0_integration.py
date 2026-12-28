"""集成落地：Crawl4AI/Jina 可选抓取适配降级标注 + Mem0 planned 登记。"""
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, "backend")
from app import extensibility as ext  # noqa: E402
from app import knowledge_hub as kh  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)
EMP = "crawl-test-employer"
FETCH_ENV = ("CRAWL4AI_BASE_URL", "CRAWL4AI_API_KEY",
             "JINA_READER_BASE_URL", "JINA_API_KEY")


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for name in FETCH_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(kh, "_guard_url", lambda url: None)
    yield
    for s in c.get(f"/api/knowledge/sources?employer_id={EMP}").json()["sources"]:
        c.delete(f"/api/knowledge/sources/{s['id']}?employer_id={EMP}")


def _import(**kw):
    return c.post("/api/knowledge/import/url",
                  json={"employer_id": EMP, "url": "https://example.com/a", **kw})


def test_auto_no_config_degrades_to_local_labeled(monkeypatch):
    monkeypatch.setattr(kh, "_http_get_text", lambda url, headers=None: (
        "<html><head><title>本地页</title></head>"
        "<body><p>本地正文内容</p></body></html>", "text/html"))
    r = _import()
    assert r.status_code == 200
    body = r.json()
    assert body["fetch"]["provider"] == "local"
    assert body["fetch"]["degraded"] is True
    assert "降级" in body["fetch"]["note"]
    assert body["source"]["fetch_provider"] == "local"
    assert body["source"]["title"] == "本地页"


def test_crawl4ai_configured_success(monkeypatch):
    monkeypatch.setenv("CRAWL4AI_BASE_URL", "http://127.0.0.1:11235")
    seen = {}

    def fake_post(url, payload, headers=None):
        seen.update(url=url, payload=payload)
        return {"markdown": "# 抓取标题\n\nJS 渲染后的正文", "title": ""}

    monkeypatch.setattr(kh, "_http_post", fake_post)
    body = _import().json()
    assert seen["url"].endswith("/md")
    assert body["fetch"] == {"provider": "crawl4ai", "degraded": False,
                              "errors": [], "note": "经 crawl4ai 适配抓取"}
    assert body["source"]["title"] == "抓取标题"
    assert body["source"]["fetch_provider"] == "crawl4ai"


def test_crawl4ai_failure_falls_to_jina(monkeypatch):
    monkeypatch.setenv("CRAWL4AI_BASE_URL", "http://127.0.0.1:11235")
    monkeypatch.setenv("JINA_READER_BASE_URL", "https://r.jina.ai")

    def boom(url, payload, headers=None):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(kh, "_http_post", boom)
    monkeypatch.setattr(kh, "_http_get_text", lambda url, headers=None: (
        "Title: Jina 标题\n\nJina 正文", "text/plain"))
    body = _import().json()
    assert body["fetch"]["provider"] == "jina"
    assert body["fetch"]["degraded"] is False
    assert any("crawl4ai" in e for e in body["fetch"]["errors"])
    assert body["source"]["title"] == "Jina 标题"


def test_explicit_unconfigured_provider_400():
    r = _import(fetch_provider="jina")
    assert r.status_code == 400
    assert "未配置" in r.json()["detail"]


def test_status_fetch_labels(monkeypatch):
    st = c.get("/api/knowledge/status").json()
    assert st["fetch"]["crawl4ai"]["configured"] is False
    assert st["fetch"]["jina"]["configured"] is False
    assert st["fetch"]["local"]["configured"] is True
    monkeypatch.setenv("CRAWL4AI_BASE_URL", "http://127.0.0.1:11235")
    st = c.get("/api/knowledge/status").json()
    assert st["fetch"]["crawl4ai"]["configured"] is True


def test_mem0_planned_seed_not_enableable():
    reg = ext.default_registry()
    rec = reg.get("memory-mem0")
    assert rec.status == "planned" and rec.enabled is False
    assert rec.manifest.category == "memory"
    assert rec.manifest.license == "Apache-2.0"
    assert "employee_isolation" in rec.manifest.capabilities
    assert ext.validate_manifest(rec.manifest)["ok"] is True
    assert reg.resolve("memory").manifest.id == "memory-guarded"
    with pytest.raises(ext.PluginError, match="planned"):
        reg.set_enabled("memory-mem0", True)
    # API 口径一致：active 仍本地、启用被拒
    assert c.get("/api/plugins/active/memory").json()["active"]["id"] == "memory-guarded"
    assert c.post("/api/plugins/memory-mem0/enable", json={}).status_code == 400
