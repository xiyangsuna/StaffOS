# 搜索综合分析与集成方案（2026-12-28）

来源：X 高热帖子实搜 + GitHub/网页检索。结论先行：能直接用的集成，许可证不合的只借鉴不引入。

## 1 员工记忆
- X 最高热（2293赞）主张 SQLite 长期记忆别过度复杂化，LLM 自主记/忘、相关性检索、定期整理。
- GitHub：Mem0 约69k Apache-2.0 最易接入；Graphiti 约33k 时序图；Letta 自管理运行时。
- 决策：当前三层记忆+SQLite 单写与 X 结论一致，不引入全栈记忆框架；Mem0 作为可选 memory 插件登记（Apache 可商用），有 key 时薄适配，无 key 本地三层兜底。集成点：extensibility memory 类 + employee_growth 召回接口不变。

## 2 知识库 RAG
- X：GraphRAG 双路检索（1193赞）、腾讯 WeKnora 企业知识库、RAGFlow/LightRAG 盘点。
- 决策：当前知识中心词法+可选向量；下一步双路检索（词法+向量融合）进持续优化池；WeKnora/RAGFlow 作为可选知识库对接插件，不替换本地发布链路。

## 3 公网获取数据
| 项目 | Stars | 许可证 | 决策 |
|---|---|---|---|
| Firecrawl | ~220k | AGPL-3.0 | 只借鉴接口形态，不引入代码（AGPL 传染） |
| Crawl4AI | ~89k | Apache-2.0 | 直接集成可选抓取适配（可商用） |
| SearXNG | ~40k | AGPL-3.0 | 自托管服务对接（不引入代码，HTTP 调用） |
| Tavily | 托管 | 商业 | API 薄适配，免费额度起步 |
| Jina Reader | ~12k | Apache-2.0 | URL 转文本可选适配 |
集成：knowledge_hub 搜索双路（Tavily/SearXNG）已落地；抓取加 Crawl4AI/Jina 可选适配，无配置降级本地 HTML 转文本并标注。

## 4 数字员工平台
- X 中文热度低，英文 AI employee 与 agent skills 堆栈更热；大厂把 AI 当工具非员工是差异化叙事。
- 决策：坚持雇佣全链路差异化，技能包堆栈对齐 agent skills 生态，插件市场审核红线不变。

## 集成顺序
1. Crawl4AI/Jina 抓取适配（本批）
2. 双路检索融合（优化池 v2.1）
3. Mem0 可选记忆插件（优化池）
4. WeKnora/RAGFlow 知识库对接插件（优化池）
