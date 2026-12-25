# Proposal: StaffOS v1.1 — LLM 草拟适配与检索修复

## Why

v1 已实现客服员工闭环（雇佣、授予、上岗考试 19/20、派活审批、授予网关、绩效审计，6 测试通过）。两个缺口：

1. 上岗考试唯一错题「买了不喜欢能退吗」检索未命中 kb-return，考试未满分。
2. 草拟为检索式拼装，未接大模型生成，回复自然度不足。

## What Changes

- 改进 `kb_search` 检索（同义词扩展/标题加权/混合分词），考试目标 20/20；禁止改金标、禁止硬编码问题原文。
- 新增 LLM 草拟适配层 `backend/app/llm.py`：OpenAI 兼容接口，配置只从环境变量读；未配置或失败自动降级检索式草拟并标注来源；无检索命中不调用 LLM，维持 partial 转人工。
- 同步 `docs/demo.html` 检索规则。
- 补测试：考试满分、LLM 未配置降级、LLM 失败降级、无命中不调用 LLM。

## Impact

- Affected specs: customer-service-employee, capability-grant-gateway
- Affected code: backend/app/main.py, backend/app/llm.py（新增）, backend/tests/, docs/demo.html, README.md
- 不改岗位/授予/审批语义；不推送由验收方决定。
