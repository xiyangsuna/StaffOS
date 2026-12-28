"""优化池 v2.1：知识双路检索融合（词法+向量 RRF）。

向量用构造值注入（无真实 embedding 密钥），只验证融合机制；
留出集 ≥0.90 门禁需真实 embeddings 实测，不在此冒充。
"""
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, "backend")
from app import knowledge_hub as kh  # noqa: E402
from app import main  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)
EMP = "hybrid-test-employer"


@pytest.fixture(autouse=True)
def cleanup():
    yield
    for s in c.get(f"/api/knowledge/sources?employer_id={EMP}").json()["sources"]:
        c.delete(f"/api/knowledge/sources/{s['id']}?employer_id={EMP}")


def _import(title: str, content: str) -> str:
    r = c.post("/api/knowledge/import/text", json={
        "employer_id": EMP, "title": title, "content": content})
    assert r.status_code == 200
    return r.json()["source"]["id"]


def _set_vector(source_id: str, vector: list[float]) -> None:
    for chunk in main.STATE["knowledge_hub"]["chunks"]:
        if chunk["source_id"] == source_id:
            chunk["vector"] = vector


def test_rrf_fuse_formula_weights_and_dedup():
    fused = kh.rrf_fuse([["a", "b", "a"], ["b", "c"]], [1.0, 2.0], k=60)
    assert fused["a"] == pytest.approx(1 / 61)          # 重复 id 只算首次
    assert fused["b"] == pytest.approx(1 / 62 + 2 / 61)  # 双路累加+权重
    assert fused["c"] == pytest.approx(2 / 62)
    assert kh.rrf_fuse([["a"]], [0.0]) == {}            # 零权重路不参与
    with pytest.raises(ValueError):
        kh.rrf_fuse([["a"]], k=0)


def test_hybrid_complementary_recall_and_explainable(monkeypatch):
    exact = _import("型号手册", "ZX-9000 型号保修两年，凭发票维修。")
    semantic = _import("售后政策", "warranty coverage includes free repair")
    both = _import("保修说明", "保修 warranty 说明以发票为准。")
    _set_vector(exact, [-1.0, 0.0])     # 与查询向量反向：向量路不入榜
    _set_vector(semantic, [1.0, 0.0])   # 词面零命中、语义最接近
    _set_vector(both, [0.8, 0.6])
    monkeypatch.setattr(kh, "embed_texts", lambda texts: [[1.0, 0.0]])

    out = c.post("/api/knowledge/search", json={
        "query": "ZX-9000 保修", "employer_id": EMP, "top": 5}).json()
    assert out["mode"] == "hybrid_rrf" and out["degraded"] is False
    assert out["fusion"] == {"strategy": "rrf", "k": 60,
                              "lexical_weight": 1.0, "vector_weight": 1.0,
                              "lexical_candidates": 2, "vector_candidates": 2}
    by_source = {r["source_id"]: r for r in out["results"]}
    assert set(by_source) == {exact, semantic, both}  # 两路互补召回
    assert by_source[exact]["matched_by"] == ["lexical"]
    assert by_source[semantic]["matched_by"] == ["vector"]
    assert by_source[both]["matched_by"] == ["lexical", "vector"]
    # 双路都命中的融合分最高排第一，且可按公式复算
    assert out["results"][0]["source_id"] == both
    assert by_source[both]["score"] == pytest.approx(
        1 / (60 + by_source[both]["lexical_rank"])
        + 1 / (60 + by_source[both]["vector_rank"]), abs=1e-6)
    assert by_source[semantic]["vector_score"] == 1.0
    assert by_source[semantic]["lexical_score"] is None

    # 雇主隔离不回归
    other = c.post("/api/knowledge/search", json={
        "query": "ZX-9000 保修", "employer_id": "someone-else"}).json()
    assert other["results"] == [] and other["status"] == "partial"


def test_explicit_hybrid_without_embedding_degrades_honestly(monkeypatch):
    _import("配送说明", "同城配送两小时送达，偏远地区次日达。")
    monkeypatch.delenv("STAFFOS_EMBEDDING_BASE_URL", raising=False)
    monkeypatch.delenv("STAFFOS_EMBEDDING_MODEL", raising=False)
    out = c.post("/api/knowledge/search", json={
        "query": "配送多久", "employer_id": EMP,
        "retrieval": "hybrid"}).json()
    assert out["mode"] == "lexical_fallback" and out["degraded"] is True
    assert "不冒充双路" in out["note"]
    assert out["fusion"]["vector_candidates"] == 0
    assert out["results"]  # 降级仍给词法结果，不死胡同


def test_lexical_forced_skips_embedding_call(monkeypatch):
    src = _import("退货政策", "七天无理由退货，运费险自动理赔。")
    _set_vector(src, [1.0, 0.0])

    def _boom(texts):
        raise AssertionError("lexical 单路不应调用 embeddings")

    monkeypatch.setattr(kh, "embed_texts", _boom)
    out = c.post("/api/knowledge/search", json={
        "query": "退货", "employer_id": EMP, "retrieval": "lexical"}).json()
    assert out["mode"] == "lexical" and out["degraded"] is False
    assert out["results"][0]["matched_by"] == ["lexical"]

    bad = c.post("/api/knowledge/search", json={
        "query": "退货", "employer_id": EMP,
        "lexical_weight": 0, "vector_weight": 0})
    assert bad.status_code == 400


def test_status_exposes_retrieval_strategy(monkeypatch):
    monkeypatch.delenv("STAFFOS_EMBEDDING_BASE_URL", raising=False)
    st = c.get("/api/knowledge/status").json()
    assert st["retrieval"]["strategy"] == "hybrid_rrf"
    assert st["retrieval"]["rrf_k"] == 60
    assert "降级词法" in st["retrieval"]["vector"]
    assert st["embedding"]["mode"] == "lexical_fallback"
