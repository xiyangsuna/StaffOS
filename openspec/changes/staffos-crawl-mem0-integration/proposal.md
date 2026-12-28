# Crawl4AI/Jina 抓取适配 + Mem0 可选记忆插件登记

依据：`docs/integration-analysis-2026-12-28.md` 集成顺序第 1、3 项（sang 要求搜索后综合分析、能直接用的集成进来）。

## 为什么
- 公网抓取：Crawl4AI（~89k stars，Apache-2.0 可商用）、Jina Reader（Apache-2.0）可直接集成；Firecrawl AGPL 只借鉴不引入。当前 URL 导入只有本地 HTML 转文本，JS 渲染页抓不到正文。
- 员工记忆：X 最高热主张 SQLite 长期记忆别过度复杂化，当前三层记忆与之致；Mem0（~69k，Apache-2.0）作可选 memory 插件登记，有 key 薄适配、无 key 本地兜底，不引入全栈框架。

## 范围
1. knowledge_hub URL 导入加可选抓取适配：Crawl4AI（自托管服务 HTTP）→ Jina Reader → 本地 HTML 转文本，env 配置，无配置/失败降级并如实标注 provider/degraded/errors。
2. extensibility 种子登记 Mem0 memory 插件（planned、默认停用、不可启用冒充）。
3. .env.example、status 接口、测试、文档同步。

## 非范围
- 不引入 Crawl4AI/Mem0 代码依赖（薄适配 HTTP 调用）；Mem0 真连（employee_growth 召回对接）进优化池。
- 双路检索融合、WeKnora/RAGFlow 对接进优化池。

## 后续项
- Mem0 真连适配（MEM0_API_KEY/自托管）与 employee_growth 召回接口对接，门禁：员工隔离+金标不降。
