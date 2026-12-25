# 借鉴调研：GitHub 成熟项目与市面平台（实时更新）

> 铁律：有现成实现直接集成，绝不重复造轮子。借用前核许可证、活跃度、契合度；学模式与集成代码分开标注。
> 数据来源：2026-12-25 GitHub search_repositories 实查 star 数；许可证以仓库 LICENSE 为准，集成前逐项核验（下表标「待核」者未在本轮逐仓打开 LICENSE）。

## 平台层（编排 / 治理 / 评测）

| 项目 | Stars（实查） | 借鉴什么 | 方式 | 为什么 |
|---|---|---|---|---|
| langgenius/dify | 163,702 | 应用市场、知识库管理、工作流画布 UX | 学模式 | 岗位市场与入职向导的成熟交互范式；其授权模型不满足能力授予网关，自研治理层 |
| infiniflow/ragflow | 95,881 | 文档解析、引用定位、检索质量 | 集成候选 | 客服知识库引用可核查是核心卖点，RAGFlow 的 chunk 引用定位成熟 |
| langchain-ai/langgraph | 46,786 | 状态机编排、暂停/恢复/重试 | 集成（蓝图已定） | 任务状态机与审批暂停是刚需，自研状态机易漏边界 |
| crewAIInc/crewAI | 62,248 | 角色定义、任务委派模型 | 学模式 | 岗位说明书 schema 参考其 role/goal/backstory 结构 |
| microsoft/autogen | 62,036 | 多 Agent 对话与工具调用 | 学模式 | 员工间结构化交接参考，不用自由闲聊 |
| openai/openai-agents-python | 31,561 | Guardrails、handoff、tracing | 学模式+候选集成 | Guardrail 与我们的网关理念一致，可对照校验设计 |
| langfuse/langfuse | 39,047 | Trace 组织、成本与评测看板 | 集成候选 | 绩效看板与审计的可观测性底座 |
| promptfoo/promptfoo | 28,851 | 评测断言、红队测试 | 集成候选（二选一） | 上岗考试与回归门禁的断言引擎 |
| confident-ai/deepeval | 20,479 | LLM Judge 指标、pytest 集成 | 集成候选（二选一） | 与现有 pytest 体系契合 |
| arc53/DocsGPT | 18,430 | 企业搜索问答、引用展示 | 学模式 | 客服/行政问答的引用 UX |

## 按岗位借鉴

| 岗位 | 参考项目 | Stars | 借鉴点 | 落地方式 |
|---|---|---|---|---|
| 客服员工 | RAGFlow、DocsGPT | 95,881 / 18,430 | 引用定位、知识库版本、未命中转人工 | 检索层集成候选；转人工与审批自研 |
| 销售助理 | twentyhq/twenty（开源 CRM） | 62,701 | 线索/商机数据模型、跟进时间线 | CRM 数据模型对齐 Twenty 字段，接入时走其 API |
| 数据分析员 | Canner/WrenAI | 18,633 | 语义层、受治理 Text2SQL、口径定义 | 指标注册表借鉴其语义模型；只读与行列权限自研网关 |
| 内容助理 | Narcooo/inkos 等创作 Agent | 11,880 | 选题→大纲→脚本流水线 | 学流水线结构；选题源与发布审批自研 |
| 运营助理 | CommercePilot（自有） | — | 选品/客服/复盘闭环 | 作为被雇团队接入，不重写 |
| 财务助理 | PaddlePaddle/PaddleOCR | 94,964 | 票据 OCR 识别 | 集成 OCR 引擎，字段抽取与认领规则自研 |
| 财务/文档 | opendatalab/MinerU | 85,703 | PDF/票据版面解析 | 集成候选，复杂票据解析 |
| 行政助理 | DocsGPT、飞书/钉钉开放平台 | 18,430 | 制度问答、待办同步 | 官方 API 集成待办/日历，问答引用自研 |

## 市面平台观察（学什么、不学什么）

- **Coze / Dify 类平台**：学应用市场与模板生态；不学「搭个 bot 就上线」——StaffOS 的差异是雇佣关系全链路（考试、授予、绩效、培训）。
- **Salesforce Agentforce / Microsoft Copilot Studio**：学企业级权限与审计叙事；不学重型实施，StaffOS 主打中小企业开箱雇佣。
- **国内智能客服（网易七鱼、智齿等）**：学转人工与质检流程；不学单点客服，StaffOS 是多岗位平台。

## 改进点清单（借鉴 → 落地）

1. 客服检索换 RAGFlow 式引用定位（chunk 级），考试金标同步升级到引用片段级。
2. 数据分析员指标注册表按 WrenAI 语义模型扩展（维度/度量/口径版本）。
3. 财务票据接 PaddleOCR/MinerU，抽取字段带置信度，低置信转人工。
4. 评测层 promptfoo 与 DeepEval 二选一定版，进 CI 门禁。
5. Trace 接 Langfuse，绩效看板数据从 trace 聚合而非自研统计。
6. 岗位说明书 schema 对照 CrewAI role 结构补 goal/constraints 字段。

每项落地前先写 OpenSpec 变更，注明借用决策与许可证核验结果。
