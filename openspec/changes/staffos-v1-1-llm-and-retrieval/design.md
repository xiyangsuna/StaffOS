# Design

## 检索改进

- 现状：双字 gram 重叠计数。「买了不喜欢能退吗」与 kb-return（退换货政策）共享 gram 过少。
- 方案：查询同义词扩展（如 不喜欢/后悔/不想要 → 退货/无理由；退钱 → 退款）、标题命中加权、单字+双字混合计分。保持确定性、无外部依赖。
- 验收：金标 20/20，且既有任务流测试不回归。

## LLM 适配层

- 接口：`draft_reply(question, citations) -> {text, source}`，source ∈ {llm, retrieval}。
- 配置：`STAFFOS_LLM_BASE_URL` / `STAFFOS_LLM_API_KEY` / `STAFFOS_LLM_MODEL` 环境变量；缺任一即未配置。
- 约束：LLM 只基于检索引用文档草拟，系统提示明确禁止引用外承诺；引用列表仍由检索结果挂载，不由模型生成。
- 降级：未配置、超时、非 200、响应解析失败 → 检索式草拟，source=retrieval，不抛错给雇主。
- 红线：无检索命中时不调用 LLM（防编造），维持 partial + 转人工；动钱意图路径不变，网关先拦截。

## 测试

- mock HTTP 覆盖 LLM 成功/失败；断言无命中时 LLM 调用次数为 0。
- 最小化：只跑 backend/tests 全量（本仓测试量小，属模块级）。
