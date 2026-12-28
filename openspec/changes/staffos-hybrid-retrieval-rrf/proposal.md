# Proposal: 知识双路检索融合（优化池 v2.1）

## Why
现有 `/api/knowledge/search` 是单路二选一：有查询向量就只按余弦排（无向量的分块被迫用词法分与余弦分混排、量纲不可比），无向量才词法。词法擅长专名/编号精确命中，向量擅长同义改写（如「保修」↔「质保」），单路必然漏一路。路线图 v2.1.0「embedding 混合检索」门禁为留出集 ≥0.90，本批先落地融合机制与可解释证据。

## What
- 词法路与向量路各出独立排名，RRF（Reciprocal Rank Fusion，k=60 默认·待确认）按名次融合，可配两路权重。
- 结果逐条带两路原始分/名次/命中路，融合分可复算，不黑箱。
- 无 embeddings 或查询向量失败时诚实降级 `lexical_fallback`；显式要求 hybrid/vector 而向量不可用时标 `degraded=true` 并说明，不冒充双路。
- 雇主隔离、引用、partial 终态不变；不引入新依赖（RRF 为公开经典算法，薄实现）。

## Non-goals
- 不接真实 embedding 服务（无密钥，mock 向量只进测试）；不改 main.kb_search 员工主链路（后续批次）；不调金标题目。
