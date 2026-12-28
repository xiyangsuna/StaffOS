"""知识库对接 + 公网数据源搜索（深度优化3）。

借鉴（铁律：借成熟实现、不重造）：
- 公网搜索适配 Tavily（AI 搜索 API，https://docs.tavily.com）与
  SearXNG（开源自托管元搜索，https://docs.searxng.org，/search?format=json），
  本模块只写薄适配层：归一结果、去重、引用、降级标注。
- 无 key/无自托管实例时降级到公开源 DuckDuckGo Instant Answer +
  Wikipedia OpenSearch（免 key），结果如实标 degraded，不冒充全网搜索。
- 向量检索走 OpenAI 兼容 embeddings 接口（与 llm.py 同口径 env 配置）；
  未配置时词法检索（分词 TF + 标题加权），status 如实标 lexical_fallback，
  不假装向量已接通。
- Notion 对接为「Notion 式导入接口」：接受 Notion API 的 page/block
  结构载荷落库检索；实时同步需 NOTION_API_KEY + integration 授权，
  未配置时 status 标 not_connected，不假装已同步。
- URL 抓取可选适配（集成分析 2026-12-28）：Crawl4AI（Apache-2.0，
  自托管服务 HTTP）→ Jina Reader（Apache-2.0，env 配置才启用）→
  本地 HTML 转文本；无配置/失败降级并标注 provider/degraded/errors，
  Firecrawl 为 AGPL 只借鉴接口形态不引入。

边界：
- URL 导入有 SSRF 防护（私网/回环默认拒绝）、体积与超时上限。
- 知识按 employer_id 隔离；publish 才进员工 main.KB，未发布只在本库检索。
- 状态存主 STATE["knowledge_hub"]，经 SQLite 单写落盘，重启可读。
- 搜索失败返回 partial + 原因，不编造结果。
"""
from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import math
import os
import re
import socket
import threading
import time
import uuid
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/knowledge", tags=["knowledge-hub"])
_lock = threading.Lock()
_MAX_IMPORT_CHARS = 200_000
_CHUNK, _OVERLAP = 500, 80


def _main():
    from app import main  # 懒加载避免循环导入；接线只加一行 include
    return main


def _store() -> dict[str, Any]:
    state = _main().STATE
    hub = state.setdefault("knowledge_hub", {"sources": {}, "chunks": []})
    hub.setdefault("sources", {})
    hub.setdefault("chunks", [])
    return hub


def _save() -> None:
    _main().save()


# ---------------------------------------------------------------- 分块/检索
def chunk_text(text: str) -> list[str]:
    text = re.sub(r"\n{3,}", "\n\n", text.strip())
    if len(text) <= _CHUNK:
        return [text] if text else []
    out, i = [], 0
    while i < len(text):
        out.append(text[i:i + _CHUNK])
        i += _CHUNK - _OVERLAP
    return out


def _tokens(text: str) -> list[str]:
    text = text.lower()
    words = re.findall(r"[a-z0-9]+", text)
    cjk = re.findall(r"[\u4e00-\u9fff]", text)
    grams = ["".join(cjk[i:i + 2]) for i in range(len(cjk) - 1)]
    return words + cjk + grams


def _lexical_score(query_tokens: list[str], title: str, body: str) -> float:
    if not query_tokens:
        return 0.0
    body_tokens, title_tokens = _tokens(body), set(_tokens(title))
    tf: dict[str, int] = {}
    for t in body_tokens:
        tf[t] = tf.get(t, 0) + 1
    score = sum(1 + math.log(tf[t]) for t in set(query_tokens) if t in tf)
    score += 2.0 * sum(1 for t in set(query_tokens) if t in title_tokens)
    return round(score, 4)


# ---------------------------------------------------------------- 向量适配
def embedding_config() -> dict[str, Any]:
    base = os.getenv("STAFFOS_EMBEDDING_BASE_URL", "").strip()
    key = os.getenv("STAFFOS_EMBEDDING_API_KEY", "").strip()
    model = os.getenv("STAFFOS_EMBEDDING_MODEL", "").strip()
    return {"configured": bool(base and model), "base_url": base or None,
            "model": model or None, "has_key": bool(key)}


def embed_texts(texts: list[str]) -> list[list[float]] | None:
    """OpenAI 兼容 /embeddings；未配置或失败返回 None（调用方降级词法）。"""
    cfg = embedding_config()
    if not cfg["configured"] or not texts:
        return None
    headers = {"Content-Type": "application/json"}
    key = os.getenv("STAFFOS_EMBEDDING_API_KEY", "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        r = _http_post(f"{cfg['base_url'].rstrip('/')}/embeddings",
                       {"model": cfg["model"], "input": texts}, headers)
        data = r["data"]
        return [row["embedding"] for row in sorted(data, key=lambda d: d["index"])]
    except Exception:
        return None


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


# ---------------------------------------------------------------- HTTP 薄层（可注入测试）
def _http_post(url: str, payload: dict[str, Any],
               headers: dict[str, str] | None = None) -> dict[str, Any]:
    with httpx.Client(timeout=15) as client:
        r = client.post(url, json=payload, headers=headers or {})
        r.raise_for_status()
        return r.json()


def _http_get_json(url: str, params: dict[str, Any] | None = None,
                   headers: dict[str, str] | None = None) -> Any:
    with httpx.Client(timeout=15) as client:
        r = client.get(url, params=params or {}, headers=headers or {})
        r.raise_for_status()
        return r.json()


def _http_get_text(url: str,
                   headers: dict[str, str] | None = None) -> tuple[str, str]:
    merged = {"User-Agent": "StaffOS-KnowledgeHub/1.0", **(headers or {})}
    with httpx.Client(timeout=15, follow_redirects=True) as client:
        r = client.get(url, headers=merged)
        r.raise_for_status()
        return r.text[:_MAX_IMPORT_CHARS * 2], r.headers.get("content-type", "")


# ---------------------------------------------------------------- 导入
def _add_source(employer_id: str, kind: str, title: str, text: str,
                origin: str, fetch_provider: str | None = None) -> dict[str, Any]:
    text = text.strip()[:_MAX_IMPORT_CHARS]
    if not title.strip() or not text:
        raise HTTPException(400, "标题与正文不能为空")
    chunks = chunk_text(text)
    vectors = embed_texts(chunks)
    source_id = f"ks-{uuid.uuid4().hex[:12]}"
    source = {"id": source_id, "employer_id": employer_id, "kind": kind,
              "title": title.strip(), "origin": origin,
              "chars": len(text), "chunk_count": len(chunks),
              "vectorized": bool(vectors), "published": False,
              "fetch_provider": fetch_provider,
              "created_at": int(time.time()),
              "content_hash": hashlib.sha256(text.encode()).hexdigest()[:16]}
    with _lock:
        hub = _store()
        hub["sources"][source_id] = source
        for i, body in enumerate(chunks):
            hub["chunks"].append({
                "id": f"{source_id}#{i}", "source_id": source_id,
                "employer_id": employer_id, "title": source["title"],
                "body": body, "origin": origin,
                "vector": vectors[i] if vectors else None})
        _save()
    return source


class TextImportReq(BaseModel):
    employer_id: str = "default"
    title: str
    content: str
    format: str = Field(default="text", pattern="^(text|markdown|csv|json)$")
    source_label: str = "文件/文本导入"


@router.post("/import/text")
def import_text(req: TextImportReq) -> dict[str, Any]:
    content = req.content
    if req.format == "json":
        try:
            content = json.dumps(json.loads(content), ensure_ascii=False, indent=1)
        except json.JSONDecodeError:
            raise HTTPException(400, "JSON 格式不合法")
    src = _add_source(req.employer_id, f"file:{req.format}", req.title,
                      content, req.source_label)
    return {"source": src, "note": "已落库分块；publish 后员工知识库才可见"}


def _guard_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(400, "只允许 http/https URL")
    if os.getenv("STAFFOS_KNOWLEDGE_ALLOW_PRIVATE_URL") == "1":
        return
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror:
        raise HTTPException(400, "域名无法解析")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise HTTPException(400, "拒绝私网/回环地址（SSRF 防护）")


def _html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript).*?>.*?</\1>", " ", raw)
    title_m = re.search(r"(?is)<title>(.*?)</title>", raw)
    text = re.sub(r"(?s)<[^>]+>", "\n", raw)
    text = html.unescape(text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    title = html.unescape(title_m.group(1)).strip() if title_m else ""
    return title, "\n".join(lines)


# ---------------------------------------------------------------- URL 抓取适配
# 借成熟实现（集成分析 2026-12-28）：Crawl4AI/Jina Reader 均 Apache-2.0
# 薄适配 HTTP 调用，不引入代码依赖；无配置降级本地并标注，不冒充。
def fetch_config() -> dict[str, Any]:
    return {
        "crawl4ai": {"configured": bool(os.getenv("CRAWL4AI_BASE_URL", "").strip()),
                     "note": "CRAWL4AI_BASE_URL（自托管服务，可选 CRAWL4AI_API_KEY）"},
        "jina": {"configured": bool(os.getenv("JINA_READER_BASE_URL", "").strip()),
                 "note": "JINA_READER_BASE_URL（如 https://r.jina.ai，可选 JINA_API_KEY）"},
        "local": {"configured": True,
                  "note": "本地 HTML 转文本降级（无 JS 渲染）"},
    }


def _md_title(text: str) -> str:
    m = re.search(r"(?m)^#\s+(.+)$", text)
    return m.group(1).strip()[:200] if m else ""


def fetch_crawl4ai(url: str) -> tuple[str, str]:
    """Crawl4AI 自托管服务 POST /md：返回 LLM 就绪 Markdown。"""
    base = os.getenv("CRAWL4AI_BASE_URL", "").strip().rstrip("/")
    if not base:
        raise RuntimeError("CRAWL4AI_BASE_URL 未配置")
    headers = {"Content-Type": "application/json"}
    key = os.getenv("CRAWL4AI_API_KEY", "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = _http_post(f"{base}/md", {"url": url}, headers)
    # 兼容 /md {markdown} 与 /crawl {results:[{markdown|raw_markdown,metadata}]}
    if isinstance(data, dict) and data.get("results"):
        row = data["results"][0] or {}
        md = row.get("markdown") or row.get("raw_markdown") or ""
        if isinstance(md, dict):
            md = md.get("raw_markdown") or md.get("markdown") or ""
        title = (row.get("metadata") or {}).get("title", "")
    elif isinstance(data, dict):
        md = data.get("markdown") or data.get("raw_markdown") or ""
        if isinstance(md, dict):
            md = md.get("raw_markdown") or ""
        title = data.get("title", "")
    else:
        md, title = "", ""
    if not str(md).strip():
        raise RuntimeError("Crawl4AI 返回空 Markdown")
    return title or _md_title(str(md)), str(md)


def fetch_jina(url: str) -> tuple[str, str]:
    """Jina Reader：GET {JINA_READER_BASE_URL}/{url} 返回文本/Markdown。"""
    base = os.getenv("JINA_READER_BASE_URL", "").strip().rstrip("/")
    if not base:
        raise RuntimeError("JINA_READER_BASE_URL 未配置")
    headers = {"Accept": "text/plain"}
    key = os.getenv("JINA_API_KEY", "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    raw, _ = _http_get_text(f"{base}/{url}", headers)
    if not raw.strip():
        raise RuntimeError("Jina Reader 返回空文本")
    m = re.search(r"(?m)^Title:\s*(.+)$", raw)
    return (m.group(1).strip()[:200] if m else _md_title(raw)), raw


def fetch_local(url: str) -> tuple[str, str]:
    raw, ctype = _http_get_text(url)
    if "html" in ctype or raw.lstrip().startswith("<"):
        return _html_to_text(raw)
    return "", raw


_FETCHERS = {"crawl4ai": fetch_crawl4ai, "jina": fetch_jina, "local": fetch_local}


def fetch_url_content(url: str, provider: str = "auto") -> dict[str, Any]:
    """抓取链：auto 时 Crawl4AI→Jina→本地逐路降级并标注；显式指定不换路。"""
    if provider not in ("auto", *_FETCHERS):
        raise HTTPException(400, f"未知抓取 provider：{provider}")
    if provider != "auto":
        if provider != "local" and not fetch_config()[provider]["configured"]:
            raise HTTPException(
                400, f"抓取 provider {provider} 未配置（见 .env.example），不偷偷换路")
        try:
            title, text = _FETCHERS[provider](url)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(502, f"{provider} 抓取失败：{exc}")
        return {"title": title, "text": text, "provider": provider,
                "degraded": provider == "local", "errors": [],
                "note": ("本地 HTML 转文本（无 JS 渲染）" if provider == "local"
                         else f"经 {provider} 适配抓取")}
    errors: list[str] = []
    for name in ("crawl4ai", "jina"):
        if not fetch_config()[name]["configured"]:
            errors.append(f"{name}: 未配置")
            continue
        try:
            title, text = _FETCHERS[name](url)
            return {"title": title, "text": text, "provider": name,
                    "degraded": False, "errors": errors,
                    "note": f"经 {name} 适配抓取"}
        except Exception as exc:
            errors.append(f"{name}: {exc}")
    try:
        title, text = fetch_local(url)
    except Exception as exc:
        raise HTTPException(502, f"URL 抓取失败（各路：{'; '.join(errors)}；"
                                 f"local: {type(exc).__name__}）")
    return {"title": title, "text": text, "provider": "local",
            "degraded": True, "errors": errors,
            "note": "降级本地 HTML 转文本（无 JS 渲染）；配 Crawl4AI/Jina 后自动升级抓取"}


class UrlImportReq(BaseModel):
    employer_id: str = "default"
    url: str
    title: str | None = None
    fetch_provider: str = Field(
        default="auto", pattern="^(auto|crawl4ai|jina|local)$")


@router.post("/import/url")
def import_url(req: UrlImportReq) -> dict[str, Any]:
    _guard_url(req.url)  # SSRF 防护在任何抓取（含外部服务代抓）之前
    got = fetch_url_content(req.url, req.fetch_provider)
    src = _add_source(req.employer_id, "url",
                      req.title or got["title"] or req.url,
                      got["text"], req.url,
                      fetch_provider=got["provider"])
    return {"source": src,
            "fetch": {"provider": got["provider"], "degraded": got["degraded"],
                      "errors": got["errors"], "note": got["note"]},
            "note": "已抓取落库；publish 后员工知识库才可见"}


class NotionPage(BaseModel):
    id: str = ""
    title: str = ""
    blocks: list[dict[str, Any]] = []


class NotionImportReq(BaseModel):
    employer_id: str = "default"
    pages: list[NotionPage]


def _block_text(block: dict[str, Any]) -> str:
    if isinstance(block.get("text"), str):
        return block["text"]
    body = block.get(block.get("type", ""), {})
    rich = body.get("rich_text", []) if isinstance(body, dict) else []
    return "".join(seg.get("plain_text") or seg.get("text", {}).get("content", "")
                   for seg in rich if isinstance(seg, dict))


@router.post("/import/notion")
def import_notion(req: NotionImportReq) -> dict[str, Any]:
    if not req.pages:
        raise HTTPException(400, "pages 不能为空")
    imported = []
    for page in req.pages:
        text = "\n".join(t for t in (_block_text(b) for b in page.blocks) if t)
        if text.strip():
            imported.append(_add_source(
                req.employer_id, "notion", page.title or page.id or "Notion 页面",
                text, f"notion:{page.id}" if page.id else "notion-import"))
    if not imported:
        raise HTTPException(400, "页面无可导入文本块")
    return {"imported": len(imported), "sources": imported,
            "live_sync": bool(os.getenv("NOTION_API_KEY")),
            "note": "Notion 式载荷已落库；实时同步需 NOTION_API_KEY+integration 授权"}


# ---------------------------------------------------------------- 管理/发布
@router.get("/sources")
def list_sources(employer_id: str = "default") -> dict[str, Any]:
    hub = _store()
    rows = [s for s in hub["sources"].values()
            if s["employer_id"] == employer_id]
    return {"sources": sorted(rows, key=lambda s: -s["created_at"]),
            "count": len(rows)}


@router.delete("/sources/{source_id}")
def delete_source(source_id: str, employer_id: str = "default") -> dict[str, Any]:
    with _lock:
        hub = _store()
        src = hub["sources"].get(source_id)
        if not src or src["employer_id"] != employer_id:
            raise HTTPException(404, "知识源不存在")
        del hub["sources"][source_id]
        hub["chunks"] = [c for c in hub["chunks"]
                         if c["source_id"] != source_id]
        _save()
    return {"deleted": source_id}


@router.post("/sources/{source_id}/publish")
def publish_source(source_id: str, employer_id: str = "default") -> dict[str, Any]:
    """发布进员工 main.KB：客服等员工 kb_search 立即命中，带来源标注。"""
    main = _main()
    with _lock:
        hub = _store()
        src = hub["sources"].get(source_id)
        if not src or src["employer_id"] != employer_id:
            raise HTTPException(404, "知识源不存在")
        existing = {d["id"] for d in main.KB}
        added = 0
        for chunk in hub["chunks"]:
            if chunk["source_id"] == source_id and chunk["id"] not in existing:
                main.KB.append({"id": chunk["id"], "title": chunk["title"],
                                "body": chunk["body"],
                                "origin": "knowledge_hub",
                                "source": chunk["origin"]})
                added += 1
        src["published"] = True
        _save()
    return {"source_id": source_id, "published_chunks": added,
            "kb_total": len(main.KB)}


# ---------------------------------------------------------------- 公网搜索适配
def _norm(title: str, url: str, snippet: str, source: str,
          score: float | None = None) -> dict[str, Any]:
    return {"title": title.strip(), "url": url.strip(),
            "snippet": snippet.strip()[:500], "source": source,
            "score": score}


def search_tavily(query: str, top: int) -> list[dict[str, Any]]:
    key = os.getenv("TAVILY_API_KEY", "").strip()
    if not key:
        raise RuntimeError("TAVILY_API_KEY 未配置")
    data = _http_post("https://api.tavily.com/search",
                      {"api_key": key, "query": query, "max_results": top,
                       "search_depth": "basic"})
    return [_norm(r.get("title", ""), r.get("url", ""), r.get("content", ""),
                  "tavily", r.get("score")) for r in data.get("results", [])]


def search_searxng(query: str, top: int) -> list[dict[str, Any]]:
    base = os.getenv("SEARXNG_BASE_URL", "").strip().rstrip("/")
    if not base:
        raise RuntimeError("SEARXNG_BASE_URL 未配置")
    data = _http_get_json(f"{base}/search",
                          {"q": query, "format": "json", "language": "zh-CN"})
    return [_norm(r.get("title", ""), r.get("url", ""), r.get("content", ""),
                  "searxng") for r in data.get("results", [])[:top]]


def search_public_fallback(query: str, top: int) -> list[dict[str, Any]]:
    """免 key 公开源降级：DDG Instant Answer + Wikipedia，如实标 degraded。"""
    out: list[dict[str, Any]] = []
    try:
        ddg = _http_get_json("https://api.duckduckgo.com/",
                             {"q": query, "format": "json", "no_html": 1})
        if ddg.get("AbstractText"):
            out.append(_norm(ddg.get("Heading") or query,
                             ddg.get("AbstractURL") or "", ddg["AbstractText"],
                             "duckduckgo-instant"))
        for topic in ddg.get("RelatedTopics", []):
            if isinstance(topic, dict) and topic.get("FirstURL"):
                out.append(_norm(topic.get("Text", "")[:80], topic["FirstURL"],
                                 topic.get("Text", ""), "duckduckgo-instant"))
    except Exception:
        pass
    try:
        wiki = _http_get_json(
            "https://zh.wikipedia.org/w/api.php",
            {"action": "opensearch", "search": query, "limit": top,
             "namespace": 0, "format": "json"})
        for title, desc, url in zip(wiki[1], wiki[2], wiki[3]):
            out.append(_norm(title, url, desc, "wikipedia"))
    except Exception:
        pass
    return out[:top]


_PROVIDERS = {"tavily": search_tavily, "searxng": search_searxng,
              "public": search_public_fallback}


def web_search(query: str, top: int = 5,
               provider: str | None = None) -> dict[str, Any]:
    order = [provider] if provider else ["tavily", "searxng", "public"]
    errors: list[str] = []
    for name in order:
        fn = _PROVIDERS.get(name or "")
        if fn is None:
            raise HTTPException(400, f"未知搜索 provider：{name}")
        try:
            results = fn(query, top)
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            continue
        seen, deduped = set(), []
        for r in results:
            if r["url"] and r["url"] not in seen:
                seen.add(r["url"])
                deduped.append(r)
        return {"query": query, "provider": name,
                "degraded": name == "public",
                "status": "verified" if deduped else "partial",
                "results": deduped[:top], "errors": errors,
                "note": ("公开源降级（免 key）：覆盖有限，不等于全网搜索"
                         if name == "public" else f"经 {name} 适配层检索")}
    return {"query": query, "provider": None, "degraded": True,
            "status": "partial", "results": [], "errors": errors,
            "note": "所有搜索源不可用，未编造结果"}


class WebSearchReq(BaseModel):
    query: str
    top: int = Field(default=5, ge=1, le=20)
    provider: str | None = None


@router.post("/web-search")
def web_search_api(req: WebSearchReq) -> dict[str, Any]:
    if not req.query.strip():
        raise HTTPException(400, "query 不能为空")
    return web_search(req.query.strip(), req.top, req.provider)


# ---------------------------------------------------------------- 统一检索/状态
class SearchReq(BaseModel):
    query: str
    employer_id: str = "default"
    top: int = Field(default=5, ge=1, le=20)
    include_web: bool = False


@router.post("/search")
def search(req: SearchReq) -> dict[str, Any]:
    if not req.query.strip():
        raise HTTPException(400, "query 不能为空")
    hub = _store()
    chunks = [c for c in hub["chunks"] if c["employer_id"] == req.employer_id]
    qvec = embed_texts([req.query]) if any(c.get("vector") for c in chunks) else None
    mode = "vector" if qvec else "lexical_fallback"
    qtokens = _tokens(req.query)
    scored = []
    for c in chunks:
        if qvec and c.get("vector"):
            score = round(_cosine(qvec[0], c["vector"]), 4)
        else:
            score = _lexical_score(qtokens, c["title"], c["body"])
        if score > 0:
            scored.append({"chunk_id": c["id"], "source_id": c["source_id"],
                           "title": c["title"], "body": c["body"],
                           "origin": c["origin"], "score": score,
                           "citation": {"id": c["id"], "title": c["title"]}})
    scored.sort(key=lambda r: -r["score"])
    out: dict[str, Any] = {
        "query": req.query, "mode": mode,
        "status": "verified" if scored else "partial",
        "results": scored[:req.top],
        "note": ("向量检索" if mode == "vector"
                 else "词法检索降级：未配置 embeddings，不冒充向量检索")}
    if req.include_web:
        out["web"] = web_search(req.query, req.top)
    return out


@router.get("/status")
def status() -> dict[str, Any]:
    hub = _store()
    emb = embedding_config()
    return {
        "knowledge": {"sources": len(hub["sources"]),
                      "chunks": len(hub["chunks"]),
                      "vectorized_chunks": sum(1 for c in hub["chunks"]
                                               if c.get("vector"))},
        "embedding": {**emb, "mode": "vector" if emb["configured"]
                      else "lexical_fallback",
                      "note": "配置 STAFFOS_EMBEDDING_BASE_URL/MODEL 后启用向量"},
        "web_search": {
            "tavily": {"configured": bool(os.getenv("TAVILY_API_KEY")),
                       "note": "TAVILY_API_KEY"},
            "searxng": {"configured": bool(os.getenv("SEARXNG_BASE_URL")),
                        "note": "SEARXNG_BASE_URL（自托管开源元搜索）"},
            "public_fallback": {"configured": True,
                                "note": "DDG Instant+Wikipedia 免 key 降级"}},
        "notion": {"live_sync_configured": bool(os.getenv("NOTION_API_KEY")),
                   "note": "载荷导入可用；实时同步需 NOTION_API_KEY+授权"},
        "fetch": fetch_config(),
    }
