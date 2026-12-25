# customer-service-employee

## ADDED Requirements

### Requirement: 上岗考试满分门禁
客服员工上岗考试 SHALL 使用 20 条金标问题实测检索引用，正确率达到 90% 才上岗；v1.1 检索改进后 SHALL 达到 20/20。

#### Scenario: 口语化退货问题命中退换货政策
- **WHEN** 考试问题为「买了不喜欢能退吗」
- **THEN** 检索首位引用为 kb-return，该题判对

### Requirement: LLM 草拟适配与降级
系统 SHALL 提供 OpenAI 兼容 LLM 草拟适配层，配置只从环境变量读取；未配置或调用失败时 SHALL 自动降级为检索式草拟并标注来源，不向雇主抛错。

#### Scenario: 未配置 LLM 时降级
- **WHEN** 环境变量未配置 LLM 且雇主派知识库问答任务
- **THEN** 草稿由检索式生成，来源标注 retrieval，引用正常挂载

#### Scenario: 无检索命中不调用 LLM
- **WHEN** 知识库无命中
- **THEN** 系统不调用 LLM，草稿为 partial 转人工说明，不编造答案
