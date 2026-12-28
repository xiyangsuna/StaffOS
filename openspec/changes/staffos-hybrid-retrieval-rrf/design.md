# Design

## 借用决策
RRF 出自 Cormack et al. 2009《Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods》，是 Elasticsearch/Weaviate/Qdrant 混合检索的默认融合方式（只按名次融合，天然解决词法分与余弦分量纲不可比）。本批按公式 `score = Σ weight/(k+rank)` 薄实现约 20 行，不引入检索中间件依赖；向量路继续走既有 OpenAI 兼容 embeddings 适配。

## 融合口径
1. 候选集 = 本雇主全部分块；词法分 >0 入词法排名，向量分块且余弦 >0 入向量排名（负相关不入榜，避免噪声占名次）。
2. 两路各自按分降序、chunk_id 升序确定性破同分；名次从 1 起。
3. `rrf_fuse(rankings, weights, k)` 纯函数：同 id 多路出现累加；权重 ≤0 的路不参与；k 须 ≥1。
4. 模式：`auto`（默认，双路齐备→`hybrid_rrf`，缺向量→`lexical_fallback`，词法空但向量有→`vector`）；`hybrid`/`vector` 显式要求而向量不可用→降级词法且 `degraded=true`+note 说明；`lexical` 强制单路（不调 embeddings，省成本）。
5. 结果 `score` 为 RRF 融合分（单路时即该路 RRF 分，口径统一），另带 `lexical_score/lexical_rank/vector_score/vector_rank/matched_by`；响应带 `fusion` 元数据（k、权重、两路候选数）。
6. 回滚：请求传 `retrieval=lexical` 即回旧单路行为；无数据结构变更。

## 风险
- 全量分块逐条打分仍是内存扫描（既有口径），大库需倒排/向量索引，进后续优化池；本批只改排序融合不改扫描复杂度。
- 留出集 ≥0.90 门禁需真实 embeddings 才能实测，本批以构造向量验证融合正确性，门禁数字如实标注未测。
