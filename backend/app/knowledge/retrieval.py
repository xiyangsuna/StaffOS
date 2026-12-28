"""知识检索纯函数：分词/词法打分/余弦/双路 RRF 融合（优化池 v2.1）。

为什么拆出：knowledge_hub 守单文件 600 行规范；这里全是无状态纯函数，
可独立单测与复用（员工主链路 kb_search 后续接入同一融合口径）。

RRF（Cormack et al. 2009）是 ES/Weaviate/Qdrant 混合检索默认融合方式：
只融名次不融原始分——词法 TF 分与余弦分量纲不同，硬拼加权和必然失真。
"""
from __future__ import annotations

import math
import re

RRF_K_DEFAULT = 60  # 经典默认·待确认（真实留出集调参进优化池）


def tokens(text: str) -> list[str]:
    text = text.lower()
    words = re.findall(r"[a-z0-9]+", text)
    cjk = re.findall(r"[\u4e00-\u9fff]", text)
    grams = ["".join(cjk[i:i + 2]) for i in range(len(cjk) - 1)]
    return words + cjk + grams


def lexical_score(query_tokens: list[str], title: str, body: str) -> float:
    if not query_tokens:
        return 0.0
    body_tokens, title_tokens = tokens(body), set(tokens(title))
    tf: dict[str, int] = {}
    for t in body_tokens:
        tf[t] = tf.get(t, 0) + 1
    score = sum(1 + math.log(tf[t]) for t in set(query_tokens) if t in tf)
    score += 2.0 * sum(1 for t in set(query_tokens) if t in title_tokens)
    return round(score, 4)


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def rrf_fuse(rankings: list[list[str]], weights: list[float] | None = None,
             k: int = RRF_K_DEFAULT) -> dict[str, float]:
    """多路排名 → RRF 融合分 {id: Σ weight/(k+rank)}，rank 从 1 起。

    权重 ≤0 的路不参与；同一路内重复 id 只算首次名次（防刷分）。
    """
    if k < 1:
        raise ValueError("rrf k 须 ≥1")
    weights = weights or [1.0] * len(rankings)
    fused: dict[str, float] = {}
    for ranking, weight in zip(rankings, weights):
        if weight <= 0:
            continue
        seen: set[str] = set()
        for rank, item_id in enumerate(ranking, start=1):
            if item_id in seen:
                continue
            seen.add(item_id)
            fused[item_id] = fused.get(item_id, 0.0) + weight / (k + rank)
    return fused


def ranked(scores: dict[str, float]) -> list[str]:
    """分数降序、id 升序破同分：同输入同排名，融合结果可复算。"""
    return [cid for cid, _ in sorted(scores.items(),
                                      key=lambda kv: (-kv[1], kv[0]))]
