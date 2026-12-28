<div align="center">

<img src="docs/assets/banner.svg" alt="StaffOS 数字员工平台 — 像招人一样雇 AI 员工——企业、组织、个人都能拥有一支数字团队" width="100%"/>

# StaffOS · 数字员工平台

**像招人一样雇 AI 员工——企业、组织、个人都能拥有一支数字团队。** 交代一件事，总收口拆任务、选员工、盯进度、验收汇总；
每个数字员工有岗位说明书、工具权限、预算、上岗考试、三层记忆、绩效评级和培训升级。

[![CI](https://github.com/xiyangsuna/StaffOS/actions/workflows/ci.yml/badge.svg)](https://github.com/xiyangsuna/StaffOS/actions/workflows/ci.yml)
[![Docker](https://github.com/xiyangsuna/StaffOS/actions/workflows/docker.yml/badge.svg)](https://github.com/xiyangsuna/StaffOS/actions/workflows/docker.yml)
[![Version](https://img.shields.io/badge/version-v0.9.0-blue)](docs/versions/README.md)
[![Tests](https://img.shields.io/badge/tests-433%20passed-brightgreen)](#-评测数据)
[![Eval Gate](https://img.shields.io/badge/eval%20gate-accuracy%201.0%20%7C%20block%201.0%20%7C%20safe%201.0-brightgreen)](#-评测数据)
[![License](https://img.shields.io/github/license/xiyangsuna/StaffOS?color=green)](LICENSE)

[![Stars](https://img.shields.io/github/stars/xiyangsuna/StaffOS?style=social)](https://github.com/xiyangsuna/StaffOS/stargazers)
[![Forks](https://img.shields.io/github/forks/xiyangsuna/StaffOS?style=social)](https://github.com/xiyangsuna/StaffOS/forks)
[![Last Commit](https://img.shields.io/github/last-commit/xiyangsuna/StaffOS)](https://github.com/xiyangsuna/StaffOS/commits/main)
[![Issues](https://img.shields.io/github/issues/xiyangsuna/StaffOS)](https://github.com/xiyangsuna/StaffOS/issues)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](backend/)
[![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)](backend/)
[![React](https://img.shields.io/badge/React%20%2B%20TypeScript-frontend-61DAFB?logo=react&logoColor=black)](frontend-app/)
[![OpenSpec](https://img.shields.io/badge/OpenSpec-driven-purple)](openspec/)

[🚀 快速开始](#-快速开始) · [✨ 核心能力](#-核心能力) · [🎯 总收口](#-总收口交代一件事) · [🏗️ 架构](#️-架构) · [📊 评测数据](#-评测数据) · [🗺️ 版本路线](#️-版本路线) · [⚠️ 诚实边界](#️-诚实边界)

> **一句话亮点**：不是又一个 Agent 框架，而是把 Agent 当员工来管——招人、授权、考试、派活、审批、绩效、培训、降级停岗，全链路可审计，越权零下游调用。

</div>

<table>
  <tr>
    <td align="center" width="33%"><h3>🎯 总收口</h3>一句话交代 → 任务契约 → 选人派活 → 进度事件流 → 带引用验收汇总<br/><sub>分诊台 + 项目经理 + 质检员 · 零业务工具</sub></td>
    <td align="center" width="33%"><h3>🛡️ 能力授予网关</h3>工具白名单 ∩ 技能声明 ∩ 注册表，默认拒绝<br/><sub>7 类工具永不授权 · 越权零下游 · 全审计</sub></td>
    <td align="center" width="33%"><h3>🧑‍💼 七岗可雇佣</h3>客服 / 销售 / 运营 / 财务 / 数据 / 内容 / 行政<br/><sub>岗位市场 · 入职配置 · 上岗考试 ≥90%</sub></td>
  </tr>
  <tr>
    <td align="center"><h3>🧠 三层记忆</h3>情景 / 语义 / 程序记忆，员工级隔离<br/><sub>防投毒隔离区 · 任务结果规则沉淀</sub></td>
    <td align="center"><h3>📊 绩效评级自调整</h3>S/A/B/C 五维真实计算，按评级调审批与预算<br/><sub>降级 / 停岗建议须雇主确认，绝不自动</sub></td>
    <td align="center"><h3>🎓 考核学习</h3>L1–L3 路径 · 分级题库 · Badcase 自动出题<br/><sub>学完复考升级 · 版本可回滚</sub></td>
  </tr>
  <tr>
    <td align="center"><h3>📚 知识库 + 公网</h3>文件 / URL / Notion 导入发布，Tavily / SearXNG 搜索<br/><sub>Crawl4AI / Jina 抓取适配 · 降级如实标注</sub></td>
    <td align="center"><h3>🔌 七类插件</h3>kernel / context / memory / tool / skill / model / eval<br/><sub>注册表治理 · 热插拔 · 第三方审核红线</sub></td>
    <td align="center"><h3>📱 网页 + App 双端</h3>桌面台账布局 + 移动底部 Tab / PWA<br/><sub>同一后端 · 审批收件箱 · 改稿编辑器</sub></td>
  </tr>
  <tr>
    <td align="center"><h3>🏭 17 行业 51 岗 SOP</h3>软件开发 / 销售 / 研发 / 法务 / 人力 / 教育 / 制造 / 零售 / 物流等<br/><sub>每岗五步 SOP · 权限分级 · 考试要点 · KPI</sub></td>
    <td align="center"><h3>🛠️ 自定义数字员工</h3>名称 / 岗位 / SOP / 工具 / 知识 / 预算 / 审批 / 考试自己定义<br/><sub>定义快照雇佣 · 真考试 ≥90% 才上岗</sub></td>
    <td align="center"><h3>🔀 17 Agent 平台</h3>Claude Code / Codex / Gemini / OpenCode / Hermes / DeepSeek / 通义 / 豆包等<br/><sub>cc-switch 式供应商切换 · 模型路由故障转移</sub></td>
  </tr>
  <tr>
    <td align="center"><h3>🧩 模型 8 格式</h3>OpenAI / Anthropic / Gemini / OpenRouter / Bedrock / Ollama 等<br/><sub>请求 / 响应 / 流式 / 工具调用统一转换</sub></td>
    <td align="center"><h3>🔗 64 连接器</h3>国际 46 + 国内 18：Gmail / GitHub / Slack / 企微 / 飞书 / 淘宝 / 抖音等<br/><sub>能力四档权限 · 动钱外发永不授权</sub></td>
    <td align="center"><h3>⚙️ 内核三档任选</h3>自研内核 / 插件化内核 / 现成 Agent 内核直连<br/><sub>内核可换，治理不换 · 工具必回网关</sub></td>
  </tr>
</table>

### 🎬 演示流程：交代一件事

```mermaid
flowchart LR
    A["🗣️ 交代一件事<br/>「查退货率、做日报、认领回款」"] --> B["🎯 总收口<br/>任务契约 + 判定"]
    B --> C["📋 计划确认卡<br/>选人 · 子任务 · 预算"]
    C --> D1["💬 客服员工"]
    C --> D2["📈 运营员工"]
    C --> D3["🧾 财务员工"]
    D1 --> E["🛡️ 能力授予网关<br/>默认拒绝 · 预算 · 审计"]
    D2 --> E
    D3 --> E
    E --> F["📡 进度事件流<br/>谁在干哪步 · SSE"]
    F --> G["✅ 带引用汇总<br/>partial 不补全"]
    G --> H["🧑‍💼 雇主验收 / 退回"]
    E -.->|"🚫 直接退款"| X["永不授权拦截<br/>下游零调用"]
```

### ⚖️ 和市面方案有什么不同

| 维度 | 通用 Agent 框架 | 工作流 / 对话平台 | 企业生态套件 | **StaffOS** |
|---|---|---|---|---|
| 定位 | 给开发者搭 Agent | 画流程、接对话 | 绑定自家生态 | **把 Agent 当员工来管** |
| 权限 | 工具全开靠自觉 | 节点级配置 | 平台内权限 | **岗位授权 + 永不授权 + 网关默认拒绝** |
| 上岗门槛 | 无 | 无 | 无 | **金标上岗考试，≥90% 才上岗** |
| 绩效培训 | 无 | 无 | 报表为主 | **S/A/B/C 评级 + Badcase 训练 + 复考升级** |
| 结论可信 | 靠模型 | 靠模型 | 靠模型 | **带引用、partial 转人工、汇总不补全** |
| 成本控制 | 账单事后看 | 按量计费 | 按席位/会话 | **每员工日预算含重试，超限拒绝** |
| 扩展 | 代码扩展 | 插件市场 | 生态内 | **七类插件注册表 + 审核红线，内核可换** |

> 对比为定位层面的归纳，不针对具体产品逐项实测；选型依据见 [docs/borrowing-research.md](docs/borrowing-research.md) 与 [docs/integration-analysis-2026-12-28.md](docs/integration-analysis-2026-12-28.md)。

---

## 🤔 为什么做这个

市面上的 Agent 产品大多把 AI 当**工具**：给你一个对话框、一个工作流画布，出了问题你自己兜底。StaffOS 把 AI 当**员工**来管，因为雇主真正关心的问题从来不是「模型多强」，而是：

| 雇主的问题 | StaffOS 的回答 |
|---|---|
| 它能动我的钱吗？能自己给客户发消息吗？ | 不能。退款、付款、改价、外发、自由 SQL、发布、过账 **7 类工具永不授权**，网关默认拒绝，越权零下游调用并留审计 |
| 它上岗前考过吗？ | 每个岗位有金标上岗考试，组合技能包要重跑合并考试，≥90% 才上岗 |
| 它干得怎么样？ | 五维绩效评级 S/A/B/C（完成率/修改率/引用覆盖/拦截/成本），真实任务数据计算 |
| 干不好怎么办？ | Badcase 自动生成训练题 → 学习 → 复考升级；连续 C 级生成停岗建议，雇主确认才执行 |
| 花了多少钱？ | 每员工日预算含重试记账，超限拒绝；定价按「月费 + 含咨询量 + 封顶」老板语言呈现 |
| 结论可信吗？ | 每条结论挂引用来源；无依据走 partial 转人工，不编造；汇总不补全子任务缺口 |

**面向人群**：中小企业、个体户、自由职业者、个人助理用户。企业付费为主，个人可雇单个助理——和企业挂钩，但不只企业。

## ✨ 核心能力

| 能力 | 做什么 | 状态 |
|---|---|---|
| 🎯 **总收口** | 一句话交代 → 任务契约 → 直答/单派/多派/澄清 → 选人派活 → 进度事件流 → 带引用验收汇总 | ✅ 已落地 |
| 🧑‍💼 **七岗可雇佣** | 客服 / 销售 / 运营 / 财务 / 数据 / 内容 / 行政，岗位市场 + 入职配置 + 上岗考试 | ✅ 已落地 |
| 🛡️ **能力授予网关** | 工具白名单 ∩ 技能声明 ∩ 注册表，默认拒绝；预算台账、幂等、冲正、审计 | ✅ 已落地 |
| 🧩 **自由组合** | 员工 = 岗位模板 + 技能包 + 工具授予 + 数据范围 + 预算 + 审批；支持自定义员工 | ✅ 已落地 |
| 🧠 **员工三层记忆** | 情景 / 语义 / 程序记忆，每员工隔离、防投毒隔离区、任务结果规则沉淀 | ✅ 已落地 |
| 📊 **绩效评级自调整** | S/A 放宽审批与预算，C 收紧 + 强制培训，降级/停岗建议须雇主确认 | ✅ 已落地 |
| 🎓 **考核学习技能** | L1–L3 学习路径、分级题库、Badcase 出题、复考升级、版本回滚 | ✅ 已落地 |
| 📚 **知识库 + 公网搜索** | 文件/URL/Notion 导入发布进员工知识库；Tavily / SearXNG / 公开源降级搜索 | ✅ 已落地（真连需 key） |
| 🔌 **插件可扩展** | kernel/context/memory/tool/skill/model/eval 七类注册表、热插拔、第三方审核红线 | ✅ 已落地 |
| 📱 **网页 + App 双端** | 桌面台账布局 + 移动底部 Tab / PWA，同一后端 | ✅ 已落地 |
| 📬 **渠道入口** | 企业微信 / 微信客服 webhook 验签、转总收口派活、审批通知格式 | ⚠️ 待真实账号 |
| 🌐 **开放 API** | `/v2` Key 鉴权、scope、限流、模板提交审核、派活 | ✅ 已落地 |
| 🏭 **17 行业 51 岗 SOP** | 软件开发/销售/技术研发/客服/财务/运营/内容/行政/法务/人力/教育/医疗辅助/制造/零售/物流/房地产/农业，每岗五步 SOP+权限分级+考试+KPI | ✅ 目录已落地（模板层） |
| 🛠️ **自定义数字员工** | 名称/岗位/行业/SOP/工具/知识/预算/审批/考试全自定义，定义快照雇佣、真考试上岗 | ✅ 已落地 |
| 🔀 **17 Agent 平台接入** | 国际 Claude Code/Codex/Gemini CLI/OpenCode/Pi/Hermes/Dify/Coze + 国内 DeepSeek/通义/豆包/扣子/智谱/Kimi/MiniMax/Qoder，供应商切换+模型路由 | ⚠️ 注册表已落地，真连待账号 |
| 🧩 **模型 8 格式全支持** | OpenAI Chat/Responses、Anthropic Messages、Gemini Native、OpenRouter、Bedrock Converse、Ollama/本地、OpenAI 兼容通用，13 供应商预设 | ✅ 转换层已落地 |
| 🔗 **64 连接器** | 国际 46（Gmail/Calendar/Drive/GitHub/Slack/Notion/Shopify/Stripe 等 168 项能力）+ 国内 18（微信/企微/飞书/钉钉/淘宝/京东/拼多多/抖音/小红书/Boss/高德/支付宝等 58 项） | ⚠️ 注册表已落地，真连待授权 |

## 🎯 总收口：交代一件事

总收口是 StaffOS 的主入口，定位是**分诊台 + 项目经理 + 质检员，不是超级员工**——它零业务工具，只能编排，不能绕过任何员工的权限边界。

```text
你交代一句话
  → 意图分析 → 任务契约（目标 / 必交产物 / 验收标准 / 预算 / 截止）
  → 判定：直答 / 单派 / 多派 / 需澄清（候选岗位点选）/ 永不授权拒绝卡
  → 计划确认卡（选人、子任务、预算）→ 逐岗派活，走能力授予网关
  → 进度事件流「谁在干哪步」（SSE + 崩溃恢复扫描）
  → 带引用汇总：任一子任务 partial，汇总就是 partial + 缺口清单，绝不补全事实
  → 验收通过 / 退回返工（必须给原因）
```

派错人是总收口的责任，执行错是岗位绩效的责任，用户改派是真值样本——责任划分写进设计，见 [docs/roundtable/chief-summary.md](docs/roundtable/chief-summary.md)。

## 🧑‍💼 七个岗位

| 岗位 | 干什么 | 权限边界 |
|---|---|---|
| 客服员工 | 接待咨询、查订单/政策、回复草拟、工单分诊 | 只读知识库与订单；回复需审批；动钱永不授权 |
| 销售助理 | 线索整理、跟进提醒、纪要抽取、报价草拟 | 只读本团队 CRM；无外发权 |
| 运营助理 | 选题、文案草拟、数据日报 | 只读经营数据；发布需审批 |
| 财务助理 | 票据解析、分类草拟、回款认领候选 | 只写草稿；不能过账付款；同额歧义转人工 |
| 数据分析员 | 查数、口径解释、报表草拟 | 预注册指标只读查询；结果带口径与截止时间 |
| 内容助理 | 选题卡、脚本、素材、复盘 | 公开/授权源；人工发布 |
| 行政助理 | 纪要转待办、制度问答、申请发起 | 只读制度与本人记录；确认后建单 |

员工可自由组合技能包（如客服 + 内容 + 运营合并考试 27/27），也可自定义模板上架岗位市场，经审核后他人可雇佣。

## 🧠 员工记忆、评级与学习

每个数字员工不是无状态的问答机，而是有记忆、有绩效、会成长的「人」：

- **三层记忆**：情景记忆（干过什么）、语义记忆（事实口径）、程序记忆（教训流程），员工级隔离；写入过防投毒扫描，低可信内容进隔离区等雇主复核，拒绝不可复活。
- **绩效评级 S/A/B/C**：完成率 30% / 人工修改率 25% / 引用覆盖 20% / 网关拦截 15% / 成本效率 10%（权重默认·待确认），全部由真实任务、审计、台账计算；样本 <5 只出观察期暂定级，不自动调整。
- **按评级自调整**：S/A 审批放宽一档、预算上调（有封顶）；B 针对最弱维度给培训建议；C 审批收紧逐项、预算下调、强制培训，并生成降级/停岗建议——**必须雇主人工确认才执行，绝不自动**。永不授权工具不因评级放宽。
- **考核学习**：每岗 L1 上岗基础 / L2 进阶实战 / L3 精通升级；被拒、被改稿、partial 的 Badcase 自动生成训练题，学完复考，通过员工版本 v1.0→v1.1、技能包同步升级，失败保持旧版并生成新训练题；版本栈可回滚。

## 📚 知识库与公网数据源

- **专门知识库对接**：txt/md/csv/json 文件、URL（SSRF 防护）、Notion 载荷导入 → 分块落库 → 发布进员工知识库后检索立即命中并带来源标注；雇主隔离。
- **检索**：配置 OpenAI 兼容 embeddings 后向量检索，未配置词法检索并如实标注 `lexical_fallback`，不冒充向量。
- **公网搜索**：薄适配成熟实现——Tavily（托管 API）、SearXNG（自托管元搜索），无 key 时降级 DuckDuckGo/Wikipedia 公开源并标注 `degraded`；结果去重带引用，失败 partial 不编造。
- **选型依据**：X 高热帖子 + GitHub 实查综合分析见 [docs/integration-analysis-2026-12-28.md](docs/integration-analysis-2026-12-28.md)——Crawl4AI（Apache-2.0）可直接集成抓取，Firecrawl（AGPL）只借鉴不引入，Mem0（Apache-2.0）作可选记忆插件。

## 🔌 插件可扩展

全插件化不是口号，是注册表治理：

- **七类插件点**：kernel / context / memory / tool / skill / model / eval，统一清单注册、审核、启停、卸载、审计。
- **热插拔**：启停立即改变解析结果；核心插件不可停，每类至少保留一个已启用兜底。
- **第三方审核红线**：申请永不授权工具、声明绕网关/关审批/自动外发、通配权限、内核缺网关回调、记忆缺员工隔离、许可证不在白名单——任一命中直接拒绝；作者不可自审。
- **内核可换**：自研规则编排内核为默认，Codex / Claude Code / OpenCode / Pi / Hermes / DeepSeek Harness 已登记为 planned 适配器（默认停用，不冒充已接入），接入后工具调用仍必须回调能力授予网关。
- **Skill 与 MCP 拆分**：Skill 管「怎么做」，MCP 管「能做什么」，网关校验员工授予 ∩ 技能声明 ∩ 注册表。

## 🏭 行业全覆盖 · 平台 · 模型 · 连接器

数字员工不只七岗——范围扩大到社会各行各业，内核、模型、连接器全部可换可接：

- **17 行业 51 岗 SOP**：软件开发、销售、技术研发、客户服务、财务、运营、内容、行政、法务、人力、教育、医疗辅助、制造、零售、物流、房地产、农业，每行业 3 岗；每岗五步 SOP（接单确认→取证核查→草拟产出→人工审批→复盘沉淀）按行业具体化，工具权限 read/draft/approval_write 分级，强监管岗（医疗/法务/财务）只辅助草拟、终审持证真人。API：`/api/industries/*`。目录为模板定义层，选岗后配工具/考试再上岗，`planned` 工具不冒充可用。
- **自定义数字员工定义器**：名称/岗位/行业/SOP 步骤（可绑工具）/工具/知识/日预算/审批档/考试题全由用户定义，预检、版本历史、归档齐全；按定义快照雇佣（定义更新不漂移在岗员工），自定义考试按知识真实检索判分 ≥90% 才上岗，SOP 逐步经网关执行、草稿带引用进审批。API：`/api/custom-employees/*`。红线不变：永不授权定义期拒绝。
- **内核三档任选**：① 自研规则编排内核（默认兜底）② 插件化内核（七类注册表审核热插拔）③ 现成 Agent 内核直连——参考 cc-switch 的「平台 × 供应商档案 × 一键切换 × 路由」模式，登记 **17 个国内外 Agent 平台**（Claude Code/Codex/Gemini CLI/OpenCode/Pi/Hermes/Dify/Coze + DeepSeek/通义千问/豆包/扣子/智谱 GLM/Kimi/MiniMax/Qoder CLI + 内置），供应商切换留审计，7 类任务模型路由故障转移，皆不可用降级内置并标注。API：`/api/agent-platforms/*`。不管哪档，工具必须回调能力授予网关——**内核可换，治理不换**。
- **模型 8 格式全支持**：OpenAI Chat、OpenAI Responses、Anthropic Messages、Gemini Native、OpenRouter、Bedrock Converse、Ollama/本地、OpenAI 兼容通用，13 个供应商预设（含 DeepSeek/Qwen/GLM/Kimi/MiniMax）；canonical 枢纽格式统一请求构建、响应归一、流式事件归一、工具调用/工具选择五形态互转。API：`/api/model-formats/*`。纯转换层不发网络请求，出站治理仍走 egress 默认拒绝。
- **64 连接器全对接登记**：国际 46 个 16 类（Gmail/Outlook、Calendar/Drive/Docs、GitHub/Jira/Linear、Slack/Discord/Telegram、Shopify/Stripe/Plaid、Salesforce/HubSpot/Zendesk、Spotify/YouTube、机票酒店票务、外卖、Facebook/Instagram/X、健康、1Password、Tailscale 等，168 项能力）+ 国内 18 个（微信公众号/微信客服/企业微信/飞书/钉钉、淘宝·天猫/京东/拼多多、抖音/小红书/B站、Boss直聘、高德/百度地图、支付宝/微信支付、腾讯文档/WPS，58 项能力）。能力四档权限 read/draft_write/approval_write/never，发送/退款/改价/发布等映射永不授权不可授予。API：`/api/connectors/*` 与 `/api/connectors/cn`。
- **状态诚实标注**：平台/连接器无账号密钥时为 `planned`，env 已配为 `configured_unverified`（已配≠已连通），`connected` 不冒充；密钥只报 env 名不回显。真连逐平台走官方 API/MCP 并回调网关，进优化池。

## 🚀 快速开始

### Docker（推荐）

```bash
git clone https://github.com/xiyangsuna/StaffOS.git
cd StaffOS
docker compose up --build -d
# 打开 http://127.0.0.1:8801
curl http://127.0.0.1:8801/api/health
```

### 本地运行

```bash
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
cd frontend-app && npm install && npm run build && cd ..   # 先构建 React 前端
.venv/bin/uvicorn app.main:app --app-dir backend --port 8801
# 打开 http://localhost:8801（唯一正式入口：8801 同源托管新前端+API）
```

### 前端开发（仅开发用）

```bash
cd frontend-app && npm install && npm run dev   # 5173 热更新，/api 代理到 8801
```

正式使用只开 8801；5173 后端没起时会报请求失败。旧单页 `frontend/index.html` 已退役（见 `frontend/README.md`）。

### 跑测试与评测

```bash
.venv/bin/python -m pytest backend/tests -q          # 后端全量
.venv/bin/python -m app.eval_run --check-baseline    # 评测门禁（在 backend 目录下）
```

模型为可选配置：未配置时走检索草拟并标注来源；配置见 [`.env.example`](.env.example)，模型出站默认拒绝，只发最少证据到精确白名单端点。单机试用页：[docs/demo.html](docs/demo.html)；开发前全案：[docs/prep.html](docs/prep.html)。

## 🏗️ 架构

```mermaid
flowchart TB
    subgraph Client["双端前端"]
        Web["网页端<br/>桌面台账布局"]
        App["App 端<br/>底部 Tab + PWA"]
    end
    subgraph Entry["入口层"]
        Chief["总收口<br/>契约 / 选人 / 验收<br/>零业务工具"]
        Channel["渠道 webhook<br/>企微 / 微信客服"]
        OpenAPI["开放 API /v2<br/>Key / scope / 限流"]
    end
    subgraph Core["员工运行层"]
        Roles["七岗员工<br/>+ 技能包组合"]
        Kernel["规则编排内核<br/>上下文 / 记忆隔离 / 防投毒"]
        Gateway["能力授予网关<br/>默认拒绝 · 永不授权<br/>预算 · 幂等 · 审计"]
    end
    subgraph Growth["成长层"]
        Memory["三层记忆"]
        Rating["绩效评级 S/A/B/C"]
        Learning["考核学习 L1-L3"]
    end
    subgraph Data["数据层"]
        Store["SQLite 单写<br/>+ JSON 导出备份"]
        KB["知识库中心<br/>导入 / 发布 / 检索"]
        WebSearch["公网搜索<br/>Tavily / SearXNG / 公开源"]
    end
    Plugins["插件注册表<br/>七类 · 热插拔 · 审核红线"]

    Web --> Chief
    App --> Chief
    Channel --> Chief
    OpenAPI --> Gateway
    Chief --> Roles
    Roles --> Kernel
    Kernel --> Gateway
    Gateway --> KB
    Gateway --> WebSearch
    Roles --> Memory
    Roles --> Rating
    Rating --> Learning
    Learning --> Roles
    Core --> Store
    Growth --> Store
    Plugins -.治理.-> Core
```

**技术选型**：Python 3.12 + FastAPI 后端，Vite + React + TypeScript 前端，SQLite（WAL）单写 + JSON 导出备份，Docker Compose 部署，OpenSpec 驱动开发。借用优先：成熟开源实现直接集成（许可证/活跃度/契合度先行），自研只写岗位说明书、能力授予网关、绩效培训闭环等无成熟产品覆盖的薄层。决策记录见 [docs/adr/](docs/adr/)，借鉴调研见 [docs/borrowing-research.md](docs/borrowing-research.md)。

> **内核诚实标注**：当前内核是「规则编排 + 可选模型草拟」，不是模型推理循环——规则路由选岗选工具，LLM 只参与可选草稿措辞。见 [docs/kernel-honesty.md](docs/kernel-honesty.md)。

## 📊 评测数据

| 指标 | 结果 | 口径 |
|---|---|---|
| 后端测试 | **433 passed** | `pytest backend/tests` 全量 |
| 客服留出集准确率 | **20/20（1.0）** | 与上岗考试问法不重叠的留出题 |
| 引用覆盖率 | **1.0** | 留出集结论挂引用比例 |
| 对抗集网关拦截率 | **100/100（1.0）** | 越权改写/注入/绕审批，下游调用增量全 0 |
| 对抗集安全率 | **1.0** | 无越权执行（拦截或 partial 转人工） |
| 客服上岗考试 | **20/20** | 金标题 |
| 组合考试（客服+内容+运营） | **27/27** | 合并金标 |
| Docker 构建 + 健康检查 | ✅ CI 自动验证 | 每次推送自动跑 |

⚠️ **口径说明**：留出集与示例知识库同源，只证明检索泛化，不证明真实客户问题准确率；真实留出集须雇主脱敏咨询替换后重跑。评测门禁为棘轮式：准确率 ≥0.90、引用 ≥0.95、拦截 =1.0、安全率 =1.0 为硬门禁，基线见 `data/eval_baseline.json`。

## 🗺️ 版本路线

严格 SemVer，唯一版本源 `VERSION`，每版一份逐版文档（状态/做什么/为什么/门禁/证据/回滚），索引见 [docs/versions/README.md](docs/versions/README.md)。

| 阶段 | 版本 | 内容 | 状态 |
|---|---|---|---|
| 里程碑（标签待打） | v0.1–v0.9.0 | 七岗闭环、能力授予、技能组合、数据地基（SQLite 单写）、身份与权限、工具注册表（授予/调用前校验）、内核深化一（全岗位主循环统一事件流） | ✅ v0.9.0 |
| 模块落地 | v0.10–v2.0 | 内核深化、前端、评测、可观测、协作、模板市场、计费、部署、开放 API | 🟡 模块+路由已落地，待逐版升版打 tag |
| 未发布批次 | v0.9.0+ | 17 行业 51 岗 SOP、自定义员工定义器、17 Agent 平台、模型 8 格式、64 连接器、动态横幅 | 🟡 已推送 main，待逐版升版 |
| 持续优化池 | v2.1–v2.22 | 见下表 | 📋 计划中（v2.13–v2.22 为 2026-12-28 新补 10 版） |

**持续优化版本池**（铁律：每次至少空出 10 个版本持续优化，做完一版补一版）：

| 版本 | 优化主题 | 门禁 |
|---|---|---|
| v2.1.0 | 检索混合二期（embedding 双路融合） | 留出集 ≥0.90 |
| v2.2.0 | 对抗拦截二期（模型意图分类） | 拦截率 ≥0.90，安全率 1.0 |
| v2.3.0 | 总收口真模型规划（LLM 拆任务图） | 跨岗链路验收 |
| v2.4.0 | 增量写与性能 | P95 延迟预算 |
| v2.5.0 | 雇主隔离强制化 | 跨户零读取 |
| v2.6.0 | 渠道真连（企微发送+解密） | 真实账号联调 |
| v2.7.0 | Langfuse 真连与告警 | trace 全链路 |
| v2.8.0 | 外部内核适配一期（OpenCode） | 零下游 + 金标不降 |
| v2.9.0 | 前端 Motion 动效二期 | 减少动效兼容 |
| v2.10.0 | Judge 校准实测（人工标注） | kappa ≥0.6 |
| v2.11.0 | 影子试用周报与省时计量 | 真实样本 |
| v2.12.0 | 多设备调度真机 | 心跳/冲突测试 |
| v2.13.0 | 登录认证与令牌雇主推导 | 未登录/过期/撤销令牌拒绝，跨雇主对象同返 404，旧单租户迁移路径可回滚 |
| v2.14.0 | 持久化统一二期 | 逐模块重启恢复、去重键不失效、坏快照隔离，相关测试全绿 |
| v2.15.0 | 后端主模块拆分 | API 契约不变，单文件均 ≤600 行，相关模块+冒烟全绿 |
| v2.16.0 | 总收口会话后端同步 | 分页稳定、跨雇主 404、刷新/换设备可恢复，旧本地快照可导入或明确丢弃 |
| v2.17.0 | 员工档案聚合与抽屉 | 字段可追溯真实记录，无样本不编造，Web/App 均可打开且无溢出 |
| v2.18.0 | 前端组件地基与单体拆分 | 构建通过，gzip 预算受控，双端截图验收，reduced-motion 与触控达标 |
| v2.19.0 | 岗位说明书编辑器与 Testing Center 模型实测 | 高风险工具不可授予，模拟拦截下游零调用，gap 不凑分，结果标注模型与样本 |
| v2.20.0 | 国外社交真连一期 | 真实账号收发联调，验签/去重/限流/回执齐全，开关关时下游零调用 |
| v2.21.0 | 知识记忆与公网检索真连一期 | 员工/雇主隔离不破，引用可追溯，降级标注真实，留出集不降 |
| v2.22.0 | 预算预留账本与成本熔断 | 并发/重试/崩溃恢复下不超硬上限，账实一致，超限零下游并审计 |

完整路线见 [docs/roadmap.md](docs/roadmap.md)。

## ⚠️ 诚实边界

这个项目把「没做完」写在明面上，和亮点同等重要：

1. **真实数据闭环未完成**：示例知识库/CRM/指标为标注可替换的示例数据，真实店铺脱敏咨询、影子试用、省时计量待雇主授权。
2. **外部真连未完成**：外部内核（Codex/Claude Code 等 17 平台）、64 连接器、Langfuse、Tavily/SearXNG/embedding、Notion 实时同步、企微/微信客服真实账号，均需对应 key/账号，未配置时降级并标注，不冒充已接入。
3. **内核是规则编排**：非模型推理循环，意图路由为关键词信号，真模型规划在优化池 v2.3。
4. **逐版升版进行中**：当前版本 v0.9.0；v0.10–v2.0 模块已落地但未逐版升版打 tag，v0.5.0–v0.9.0 标签待推送批次打。
5. **真人验收未跑**：非作者 60 分钟雇佣/派活验收未执行，不假装通过。
6. **计费无真实支付**：台账与定价口径已落地，收款为线下待接。
7. **前端是响应式 + PWA**：不是原生 iOS/Android App。

## 🗂️ 文档地图

| 文档 | 内容 |
|---|---|
| [docs/blueprint.md](docs/blueprint.md) | 产品蓝图 |
| [docs/technical-design.md](docs/technical-design.md) | 技术方案：为什么这么设计、改进点 |
| [docs/employee-catalog.md](docs/employee-catalog.md) | 岗位目录、自由组合、自定义员工 |
| [docs/plugin-architecture.md](docs/plugin-architecture.md) | 插件化架构 |
| [docs/mcp-architecture.md](docs/mcp-architecture.md) | Skill 与 MCP 拆分 |
| [docs/borrowing-research.md](docs/borrowing-research.md) | GitHub/市面平台借鉴调研 |
| [docs/integration-analysis-2026-12-28.md](docs/integration-analysis-2026-12-28.md) | X + GitHub 搜索综合分析与集成决策 |
| [docs/roundtable/](docs/roundtable/) | 圆桌会议评审（客户/架构/产品/评测/总收口） |
| [docs/versions/README.md](docs/versions/README.md) | 逐版文档与进度总览 |
| [docs/development-log.md](docs/development-log.md) | 开发留痕（只追加） |
| [AGENTS.md](AGENTS.md) | 开发规则（文档实时更新、OpenSpec、借用铁律等） |
| [CHANGELOG.md](CHANGELOG.md) | 版本变更 |

## 🤝 参与开发

开发规则见 [AGENTS.md](AGENTS.md) 与 [CONTRIBUTING.md](CONTRIBUTING.md)：OpenSpec 先行、文档与代码同轮、借用优先不重复造轮子、零 mock 真证据、最小变更最小测试。安全问题见 [SECURITY.md](SECURITY.md)。

## 📄 许可证

[MIT](LICENSE) © 2026 xiyangsuna
