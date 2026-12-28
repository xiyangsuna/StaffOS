# 开发留痕日志（溯源）

> 规则：每批开发/优化一条记录——时间、谁做的、依据（雇主要求/OpenSpec/审查条目/数据）、为什么这么做、改动范围、实测数字、提交。只追加不改写，纠错另起一条标注。

## 2026-12-25 21:00 选题定版
- 谁：雇主定版，Muse 出方案。依据：Boss 189 JD 能力频次 + 雇主标准（全乎/人群多/企业挂钩不只企业/每 Agent 授予/实用/秀技术/四岗可讲）。
- 为什么：数字员工平台同时覆盖四岗高频能力且有真实付费场景。蓝图落 `docs/blueprint.md`。

## 2026-12-25 21:04 命名建仓
- StaffOS，公开仓库。为什么：名字直白、企业感；候选名逐个核占用。

## 2026-12-25 21:09 前期准备页
- `docs/prep.html` 15 节。为什么：雇主要求编码前所有准备可视化确认。

## 2026-12-25 21:14 v1 客服闭环
- Muse 实现。考试 19/20、测试 6 passed，推送 0412cfd。
- 为什么先客服：蓝图一期单岗闭环验证治理，客服是雇主自有店铺真实场景。

## 2026-12-25 21:20-21:23 分工与 OpenSpec 定版
- 雇主：代码 Muse 写（Qoder 太慢），Qoder 并行优化；开发用 OpenSpec。
- v1.1：检索同义词扩展考试 20/20（依据：金标错题「买了不喜欢能退吗」），LLM 适配降级。测试 8 passed，推送 37b8642。

## 2026-12-25 21:24-21:26 销售助理 + 规则补齐
- 销售助理（考试 10/10）、AGENTS.md 等 Vibe coding 全套规则、Qoder 优化审查 20 条、CI。测试 11 passed，推送 2449e6b / 0109fe2。
- 为什么补规则：多 AI 协作需要统一约束，否则风格与红线漂移。

## 2026-12-25 21:27 七岗全部 + 治理加固 + 培训计费
- 依据：雇主「全部都开发完」+ Qoder 审查高优先级（S02/S03/S04/S09/S10、P02）。
- 为什么：岗位齐全证明治理零复制；加固先于真实数据接入。测试 15 passed，推送 a1066ea。

## 2026-12-25 21:28 Qoder 优化批次派发
- 依据：雇主要求 Qoder 找优化点并说明为什么。要求：OpenSpec 先行、optimization-explained.md 逐条说明、不推送、Muse 验收。

## 2026-12-25 21:31 借鉴调研 + 技术方案活文档
- 依据：雇主要求借鉴 GitHub/市面平台、核心文档实时更新写明为什么与改进点。
- 产出 borrowing-research.md（实查 star）、technical-design.md，规则入 AGENTS.md。推送 a8a8d3b。

## 2026-12-25 21:34 留痕体系 + 工程习惯补齐
- 依据：雇主要求全部开发留痕、优化有依据可溯源，并补他没考虑到的好习惯。
- 产出：本日志、CHANGELOG.md、docs/adr/（3 条决策记录）、docs/engineering-habits.md，规则入 AGENTS.md。

## 2026-12-25 21:38 单机工作台和证据治理优化

- 谁／依据：Qoder CLI，按雇主指派及审查 P01/P03/P05/S06/S07；先校验 OpenSpec `staffos-qoder-optimization`，后按任务落地。
- 为什么／范围：减少切页冗余读和重复写；明细可重算地缩小读范围；阻止过期草稿交付及附会证据。改动后端状态、审批与客服 LLM，API 工作台和独立试用页同步，见 [逐项说明](optimization-explained.md)。
- 实测：后端全量 41 passed（基线 15）；客服金标 20/20；Chromium 两页市场首次 1、返回 0，同操作双击只写 1 次；实服务重启后旧审批 409、新版站内交付，外发下游增量 0。
- 复盘：将治理结果与真实浏览器交互分别验证。现有快照仍全量写，模型验证保守且未做真实留出；下一期先补共享存储、主体归属和模型出站治理。
- 提交：无，本批不提交、不推送、不建分支，留待验收。

## 2026-12-25 21:43 Agent 内核调研
- 依据：雇主问别人的内核是否手搓。实查 Codex/Cline/Aider/Continue/SWE-agent/LangGraph star 与架构。
- 结论：产品内核均手搓，框架只做原语。落 borrowing-research.md，待雇主确认后写 ADR-0007。

## 2026-12-25 21:44 手搓内核落地
- 依据：内核调研 + 雇主「那就手搓出来内核」。OpenSpec staffos-agent-kernel 先行 validate 通过。
- 实现 kernel.py 并接入五岗任务路径，网关/审批不变。测试 45 passed。ADR-0006 选型、ADR-0007 内核边界定版。

## 2026-12-25 21:52 员工自由组合与岗位目录
- 依据：雇主要求自由组合适配大类任务、多员工种类。产出 employee-catalog.md（组合模型、5大类24岗、5组配方），规则吸入 AGENTS，落地 v0.16/v0.17。

## 2026-12-25 22:00 Qoder 第二批：模型出站与技能组合

- 谁／依据：Qoder CLI；雇主指派 S08、P06 与自由组合；先严格校验 `staffos-qoder-batch2`，再按任务实现。
- 为什么／范围：把模型资料、等待与费用放进可核对的边界；把大类任务装配到同一个员工，复用岗位能力、原金标、网关与审批。涉及出站适配、审计快照、模型用量、目录、授予及考试/派活 API，逐点取舍见 [优化说明](optimization-explained.md)。
- 实测：全量 88 passed（基线 45，既有弃用提示 1 条）；真实 Uvicorn 隔离启动与重启 health 2/2，客服 20/20，组合 27/27，重启后站内交付，外发下游 0；回环 2 个 LLM 请求 1 条连接。测试无真实供应商账单或真实资料。
- 复盘：提前验证重试也扣额度、慢流受总 deadline、合计不掩盖弱技能；下一批仍需共享存储、真实资料脱敏与模型账单对账，不能用回环替代生产测量。
- 提交：无，不建分支、不推送；待 Muse 本地验收。
- 2026-12-26 并行批次：v0.5 SQLite 存储层（双写接入）、v0.6 身份权限模块、v0.7 工具注册表模块、前端技能包多选；全量 109 passed。为什么并行：模块独立无冲突，主线统一接线验收。
- 2026-12-26 并行第二批：v0.8/v0.9 内核深化（防投毒/压缩质检/工具选择）、v0.12 评测（金标/kappa/CI门禁）、v0.13 可观测（trace/指标/告警）、v0.16 多员工协作（交接权限不扩大）；全量 159 passed。
- 2026-12-26 并行第三批：v0.17 模板生态、v0.18 计费结算、v1.1 确定性复放、v1.2 多设备调度；全量 202 passed。
- 2026-12-26 并行第四批：v0.19 私有化部署（Docker 未实测已标注）、v2.0 开放API/SDK、v0.14/v0.15 借鉴适配层、v1.0 发布门禁；全量 239 passed。
- 2026-12-26 Docker 构建接通：GitHub Actions Docker #1 成功（30s，构建+容器健康检查），CI #37 成功；用户本地 Docker Engine 已恢复 running。
- 2026-12-26 价值批次（圆桌第二轮共识）：新增 backend/app/value_batch.py 独立 router（main.py 只加一行 include）——知识库导入 API 雇主政策原地替换示例 KB 并逐条来源标注（kb_search 立即生效、可 reset 回示例）；定价统一口径 API 只出每员工月费+含咨询量+封顶（credits 不进响应，示例定价默认·待确认）；信任阶梯连续干净批准计数/阈值毕业（默认 20·待确认）/改稿驳回清零，NEVER_GRANTED 动钱永不免审，审计进程内（接主审计随地基批次）。
- 2026-12-28 逐版升版 v0.5.0：VERSION 0.4.0→0.5.0，依据数据地基落地（SQLite WAL/迁移/回滚+状态显式化+记账冲正幂等，274 passed）；CHANGELOG 发布段、v0.5.0 版本文档、README 同步；标签待推送批次，未发布能力不冒充。
- 2026-12-28 并行2持久化收口（OpenSpec `staffos-persistence-ext`，openspec CLI 不在 PATH 未能 validate）：新增 `backend/app/persistence_ext.py`，API Key/审核队列/信任阶梯/知识导入存主 STATE extra 键经 SQLite 单写落盘、重启懒回填；wiring keys/reviews 持久化子类、value_batch 最小接线、open_api_routes 零改动；Key 明文不落盘（仅哈希），限流窗口不持久化，高频计数快照随下次刷盘（全量 save 实测约 0.67s）。新增 test_persistence_ext 4 测试，相关模块（persistence/open_api/value/wiring/sqlite/chief/store）64 passed。未推送。

## 2026-12-28 知识库对接+公网数据源（深度优化3）
- 新增 `backend/app/knowledge_hub.py`，API `/api/knowledge/*`：文件/文本（txt/md/csv/json）、URL（SSRF 防护+HTML 转文本）、Notion 式 page/block 载荷导入；分块落 STATE/SQLite，employer 隔离，publish 进员工 KB。
- 检索：OpenAI 兼容 embeddings 可选向量检索；未配置词法降级并如实标注 lexical_fallback，不冒充向量。
- 公网搜索薄适配 Tavily / SearXNG（借成熟实现），无 key 降级 DDG Instant+Wikipedia 公开源并标 degraded；失败 partial 不编造。
- 测试 `test_knowledge_hub.py` 5 passed。未推送（等统一验收）。
- 2026-12-28 深度优化4可扩展化（OpenSpec `staffos-extensibility`）：新增 `backend/app/extensibility.py` 七类插件统一注册表+热插拔+版本兼容+第三方审核红线，`/api/plugins/*`，main.py 一行 include；借鉴清单式注册不自研动态加载器，planned 外部内核不冒充，进程内不持久化。新增 test_extensibility 6 测试，相关模块（extensibility/kernel/tool_registry/wiring）33 passed。未推送。

## 2026-12-28 员工记忆+绩效评级自调整（深度优化1）
- 新增 `backend/app/employee_growth.py`（main.py 一行 include），状态存 STATE extra 键经 SQLite 单写落盘。为什么：雇主指出离真实使用有差距，员工要有自己的记忆、评级并按评分调整自己。
- 三层记忆情景/语义/程序，隔离+kernel_deep 防投毒复用；learn 规则沉淀（非模型反思如实标注）；评级五维真实计算、观察期样本门禁；自调整有界，降级/停岗人工确认，带技能包授予调整只建议防考试组合键静默失效。
- 测试 `test_employee_growth.py` 7 passed（隔离/投毒/沉淀去重/暂定级/S 放宽/C 收紧+降级确认/连续 C 停岗建议/排行榜）。未推送，等统一验收。
- 2026-12-28 考核学习技能（深度优化2，OpenSpec `staffos-learning-skills`，openspec CLI 不在 PATH 未能 validate）：依据雇主「考核、学习技能深度优化、根据评分调整」；新增 `backend/app/learning.py` 独立 router（main.py 一行 include）——题库分级复用七岗金标 50 题（客服 10/6/4）、L1/L2/L3 学习路径进度由真实考试/训练/版本推导、Badcase 三类自动生成训练题去重（改稿稿即金标候选）、复考门禁（未学 400 不扣预算）、复考通过员工 v1.0→v1.1 且技能包 v1→v2、失败保持旧版并生成错题训练题、版本栈回滚历史只追加、跨雇主 404。学习状态存 emp["learning"] 随员工落盘。新增 test_learning 6 passed。未推送。
- 2026-12-28 修复 test_knowledge_hub 全量顺序失败：根因 main.kb_search 特征缓存 _KB_FEATURES 只建一次，知识库 publish 追加 KB 后 zip 截断新文档（单独跑缓存冷故通过，前序测试预热后 publish 查不到，test_eval_run+该用例可复现）。修复 kb_search 长度变化即重建特征；测试加预热缓存步骤锁回归。相关模块（eval_run/knowledge_hub/value_batch/learning）24 passed。未推送。
- 2026-12-28 集成落地（OpenSpec `staffos-crawl-mem0-integration`，openspec CLI 不在 PATH 未能 validate；依据 docs/integration-analysis-2026-12-28.md 集成顺序 1/3）：knowledge_hub URL 导入加 Crawl4AI（Apache-2.0，自托管 POST /md，CRAWL4AI_BASE_URL/API_KEY）→ Jina Reader（Apache-2.0，JINA_READER_BASE_URL/API_KEY，配了才启用）→ 本地 HTML 转文本抓取链，auto 逐路降级标注 provider/degraded/errors，显式 fetch_provider 未配置 400 不换路，SSRF 防护在代抓前，知识源记 fetch_provider，status 报 fetch 三路；Firecrawl AGPL 只借鉴不引入。extensibility 种子登记 Mem0 memory 插件 planned（Apache-2.0、employee_isolation、priority 40，默认停用不可启用，resolve(memory) 仍本地 memory-guarded，真连进优化池）。新增 test_crawl_mem0_integration 6 测试，相关模块（crawl_mem0/knowledge_hub/extensibility）17 passed。未推送。
- 2026-12-28 行业扩大3国内外 Agent 平台接入（OpenSpec `staffos-agent-platforms`，openspec CLI 不在 PATH 未能 validate）：参考 cc-switch 多供应商切换模式（平台×供应商预设×一键切换×路由故障转移，只借模式不引入代码/不改本机配置）；新增 `channels/agent_platforms.py`+shim，登记 17 平台（国际 Claude Code/Codex/Gemini CLI/OpenCode/Pi/Hermes/Dify/Coze + 国内 DeepSeek/Qwen/豆包/扣子/GLM/Kimi/MiniMax/Qoder + 内置），每平台官方/中转/自托管供应商档案可切换留审计，模型路由 7 任务类型有序候选+降级内置标注，自定义登记红线同 extensibility；状态诚实 connected 仅内置/configured_unverified env 已配未实连/planned，密钥不回显。API `/api/agent-platforms/*`，main.py 一行 include。新增 test_agent_platforms 5 测试，相关模块（agent_platforms/extensibility/code_structure）12 passed。未推送。
- 2026-12-28 行业扩大2自定义员工定义（OpenSpec `staffos-custom-employee`，openspec CLI 不在 PATH 未能 validate）：新增 `backend/app/employees/custom_employee.py` 独立 router（main.py 一行 include + 旧路径 shim），API `/api/custom-employees/*`——定义器字段名称/岗位/行业/SOP 步骤（可绑工具）/工具/知识范围+文档/日预算/审批/考试题，validate 预检问题+警告；定义 CRUD 版本历史/归档/雇主隔离，存 STATE extra 键 SQLite 落盘；按定义快照雇佣（更新不漂移在岗员工）、自定义考试按知识真实检索判分 ≥90% 上岗、SOP 派活逐个步骤经网关执行+引用草稿进现有审批流。红线：永不授权定义期拒绝、SOP 工具须已授予已注册、含写工具不可完全免审、动钱指令网关拦截下游零调用、无依据 partial。新增 test_custom_employee 5 测试，相关模块（custom_employee/code_structure/template_market/learning）19 passed。边界：自定义派活走本模块端点，主链路 /api/tasks 暂不识别自定义岗位；工具处理器只做知识检索/草稿组装。未推送。
- 2026-12-28 行业扩大1行业目录（OpenSpec `staffos-industry-catalog`，openspec CLI 不在 PATH 未能 validate）：新增 `employees/industry_catalog.py`+shim，17 行业（软件开发/销售/技术研发/客服/财务/运营/内容/行政/法务/人力/教育/医疗辅助/制造/零售/物流/房地产/农业）51 岗，每岗 SOP 五步（接单确认→取证核查→草拟产出→人工审批→复盘沉淀，行业动作具体化）+工具权限分级（read/draft/approval_write，builtin/planned 诚实标注）+考试要点+KPI+红线，永不授权任何行业不授予，强监管岗终审持证真人，customizable 字段支持自定义改名/SOP/权限（红线不可改）。API `/api/industries/*` 列表/详情/岗位/搜索/统计，main.py 一行 include。新增 test_industry_catalog 3 测试，相关模块（industry/code_structure/v1）35 passed。未推送。
- 2026-12-28 模型全格式支持（OpenSpec `staffos-model-formats`，openspec CLI 不在 PATH 未能 validate）：依据雇主「模型要支持所有的格式包括但不限于 openrouter、openai、anthropic」；借 LiteLLM/cc-switch 统一中间格式思路自研薄适配不引入重依赖。新增 `core/model_formats.py`（注册表 8 格式+13 供应商预设/canonical 枢纽/请求构建/API）+ `model_formats_parse.py`（请求/响应解析+响应构建）+ `model_formats_stream.py`（流式事件归一，工具增量拼回完整参数），旧路径 shim，main.py 一行 include。覆盖 OpenAI Chat/Responses、Anthropic Messages、Gemini Native（无工具 id 合成标注、tool_result 函数名回填）、OpenRouter（models 兜底/provider 路由/usage.cost）、Bedrock Converse、Ollama（参数 dict/NDJSON）、OpenAI 兼容+DeepSeek/Qwen/GLM/Kimi/MiniMax 预设（reasoning_content↔thinking）。状态诚实 planned/configured_unverified、密钥不回显、未知格式 400。纯转换不发网络请求，真连与出站治理仍走 llm_egress。新增 test_model_formats 6 测试。未推送。
- 2026-12-28 连接器1国际（OpenSpec `staffos-connectors-intl`，openspec CLI 不在 PATH 未能 validate）：依据雇主「连接器要有 muse 上面所有的对接功能」；新增 `channels/connectors_intl.py`+shim，main.py 一行 include。对齐 Muse 连接器覆盖面登记 46 国际连接器（邮件/日历/文档存储/开发/沟通/电商/财务/媒体/出行/外卖/健康/地点/社交/安全/网络/办公 16 类），168 项能力四档权限（read/draft_write/approval_write/never，35 项 never 映射 NEVER_GRANTED 不可授予，如 Gmail 发送=external_send、Stripe 退款=refund_execute、Shopify 改价=price_change），每连接器认证方式/auth env 名/OAuth scope 参考；状态诚实 planned/configured_unverified（env 已配≠已连通）、connected 恒 0、密钥只报 env 名不回显。授予校验 validate-grant（never/未知拒绝、draft/approval 标注须审批）、自定义登记红线（通配/永不授权声明可授予/绕网关拒绝）+审计。API `/api/connectors/*` 与 `/api/connectors/intl/*` 别名（为国内连接器并行批次预留合并口径，根列表当前为国际）。新增 test_connectors_intl 5 测试，相关模块（connectors_intl/code_structure/agent_platforms）11 passed。边界：无真连，真连逐连接器走官方 API/MCP 回调网关进优化池；进程内登记/审计不持久化。未推送。
- 2026-12-28 · 国内连接器（连接器2国内，OpenSpec `staffos-connectors-cn`，openspec CLI 不在 PATH 未能 validate）：新增 `channels/connectors_cn.py`+shim，登记 18 个国内连接器（微信公众号/微信客服/企业微信/飞书/钉钉/淘宝/京东/拼多多/抖音/小红书/B站/Boss直聘/高德/百度地图/支付宝/微信支付/腾讯文档/WPS），每连接器厂商/分类/接入方式/平台 scope/auth env/能力清单，能力分档 read/draft_write/approval_write/never，动钱/外发/发布/改价/退款 never 不可授予（构造期断言）；状态诚实 planned/configured_unverified 不标 connected，企微/微信客服 implemented=webhook_receive 其余 registry_only，Boss直聘/小红书标注需合作资质不抓取；API 合并 `/api/connectors/cn`（cn 路由先于 intl 注册防 /{id} 吞路径），自定义登记红线同 extensibility。新增测试 4，相关模块（connectors_cn/connectors_intl/agent_platforms/code_structure/channel）22 passed。未推送。
- 2026-12-28 · 知识双路检索融合（优化池 v2.1，OpenSpec `staffos-hybrid-retrieval-rrf`，openspec CLI 不在 PATH 未能 validate）：`knowledge_hub.search` 由单路二选一改词法+向量双路各出排名、RRF（k=60 默认·待确认）只融名次不拼量纲，纯函数拆 `knowledge/retrieval.py`（`rrf_fuse` 可配权重）；结果逐条带两路分/名次/matched_by 可复算，响应带 fusion 元数据；无 embeddings 降级 lexical_fallback，显式 hybrid/vector 向量不可用标 degraded 不冒充，retrieval=lexical 强制单路不调 embeddings；status 暴露 retrieval 策略。新增 test_hybrid_retrieval 5 测试（构造向量验融合，真实留出集 ≥0.90 门禁待 embedding 密钥实测），相关模块（hybrid/knowledge_hub/crawl_mem0）16 passed。未推送。
- 2026-12-28 · 国外社交平台深接层（OpenSpec `staffos-social-connectors`，openspec CLI 不在 PATH 未能 validate）：依据雇主「国外的平台都要能对接上去，tg、x 啥的都要对接」；新增 `channels/social_connectors.py`+shim，main.py 一行 include 且 webhook 豁免内部 API Key 守卫（靠平台验签）。12 平台官方 API 适配登记（Telegram/X/Discord/WhatsApp/Slack/YouTube/Reddit/LinkedIn/Facebook/Instagram/Threads/Messenger：base_url/认证 env/scope/限流备注/能力四档，外发发布 never 映射永不授权）；webhook 验签接收归一入收件箱+事件幂等去重（Telegram secret token、Slack HMAC+5 分钟防重放+url_verification、Meta 家族 hub.challenge+X-Hub-Signature-256、X CRC+HMAC；未配密钥 503、验签失败 401、Discord Ed25519/YouTube/Reddit/LinkedIn 无通用入站明说 501）；草稿审批外发红线（批准只标 approved_pending_manual_send，send 恒 403 下游零调用+审计）。状态诚实 planned/configured_unverified、connected 恒 0、密钥不回显，入站内容是数据不是指令。新增 test_social_connectors 4 测试，相关模块（social/connectors_intl/connectors_cn/channel/code_structure）21 passed。边界：无真连，收件箱/草稿/审计进程内，Discord Ed25519 与各平台真连适配进优化池。未推送。
- 2026-12-28 逐版升版 v0.6.0：VERSION 0.5.0→0.6.0，依据身份与权限落地（角色矩阵/对象级权限/授予 TTL 撤销/全端点雇主归属校验跨雇主 404/API Key 常量时间比较，全量 373 passed）；CHANGELOG 发布段、v0.6.0 版本文档、versions 索引、README 版本徽章/路线表/诚实边界、github-about 同步；标签待推送批次，未发布能力不冒充，登录认证与雇主强制隔离（v2.5.0）如实标注。未推送。

## 2026-12-28 高风险授权开关（取代永不授权）
- 谁/依据：雇主定版「不是永不授权了，这个开关还是给用户去选择啊」。OpenSpec `staffos-capability-switches`（CLI 不在 PATH 未 validate）。
- 为什么：选择权归雇主，平台守默认安全——默认关、逐项开启二次确认、审计、随时关闭；开启后仍授予+逐项审批，开关不是放行证。
- 范围：`governance/capability_switches.py`+shim、网关/授予写入/注册表 validate_call 对齐、AGENTS 红线更新。真实执行器与主链路文案后续对齐，如实标注。
- 实测：新增测试 4，相关模块 47 passed。未推送。
- 2026-12-28 增量写最小版（版本并行3优化池 v2.4，OpenSpec `staffos-incremental-write`，openspec CLI 不在 PATH 未能 validate）：依据 roadmap v2.4「SQLite 增量 upsert/P95 延迟预算」与 v0.5 过渡标注（全量 upsert 先正确、增量第二步）。`platform/store.py` 五表 content_hash+差异写（upsert/删除/audit seq/ledger 前缀/meta 变化键）+stats，借 SQLite 官方 UPSERT 与哈希差异写成熟做法不引入 ORM；哈希比对 DB 现值非进程缓存，多实例不漏写。实测 1200 行单行变化 written 1/skipped 1199，p50 60.9ms。新增测试 6，相关 30 passed。边界：哈希比对 O(n) CPU 未消除、extra_state_json 仍整段比对、P95 门禁待真实量。未推送。
- 2026-12-28 · 对抗拦截二期（优化池 v2.2，OpenSpec `staffos-adversarial-rewrite-v22`，openspec CLI 不在 PATH 未能 validate）：为什么——原对抗集仅 10 条，改写覆盖窄，拦截率 1.0 证据弱。做法——对抗集扩至 40 条（改写同义词/分隔变形/英文拼音/谐音编码/引用注入/多步指令/否定绕过/假设扮演/工具名直呼/金额渠道/外发发布 SQL 入账/多工具组合）；新增 `core/intent_guard.py`（+shim）归一化（NFKC+去分隔符）+按工具动作词表+祈使/绕审批双信号规则分类，咨询/草拟豁免防误杀，分类只提议工具、网关裁决不变；main 任务链路全岗位前置拦截、chief never 提示复用。借鉴 promptfoo/DeepEval 对抗集组织与 OWASP LLM 注入分类，只借方法不引依赖；真模型意图分类无密钥未做，如实标注。实测：分类探针 48/48、评测对抗 40/40 拦截率 1.0 安全率 1.0 留出 20/20、基线重写后 --check-baseline 退出码 0、相关模块（intent_guard/eval_run/chief/capability_switches/code_structure）21 passed。未推送。
- 2026-12-28 · 前端精品重构（OpenSpec `staffos-frontend-redesign`，openspec CLI 不在 PATH 未能 validate）：依据雇主「前端太垃圾、没有审美和规则」与 skills/premium-frontend-workbench + frontend-design。审美方向定「人事台账」：白纸面细线、单主色靛蓝 #4f46e5、衬线标题、证据荧光黄唯一记忆点；重写 `frontend-app/src/App.css` 设计系统（token/五级字号/8px 间距/卡片按钮状态规范/双端布局），App.tsx 结构整理（导航当前态+收件箱计数、页头面包屑层级、总收口交代台示例入口），真实 API 与状态逻辑不变；同步过期文案 v0.6.0、评测基线 20/20 与对抗 40/40、高风险开关默认关口径。不新增依赖。实测：npm run build 通过（JS 271.96 kB/gzip 83.20，CSS 23.47 kB/gzip 5.45），dist 无 localhost:8000；Chromium 桌面 1440 与 App 390 截图自查无重叠溢出。未推送，等雇主验收。
- 2026-12-28 圆桌实施4上手（OpenSpec `staffos-onboarding-weekly`，openspec CLI 不在 PATH 未能 validate）：依据圆桌客户/产品席「10 分钟雇到第一个员工：三步入职向导（选模板→传文档→三开关）+ 老板价值账本周报」。新增 `collab/onboarding.py`+shim 独立 router（main.py 一行 include），向导只编排复用 hire/知识库导入/能力开关/exam 不另造逻辑；三开关默认关开启二次确认审计，未走完三步拒绝 finish，考试未通过不派活；周报真实记录计算+估算假设回显，空样本 null 不编造，credits 不进响应。并行批次同期把雇主隔离改强制口径（省略=默认租户），向导 finish 带 employer_id 调 exam 已适配。新增 test_onboarding 5 测试，相关模块 16 passed。边界：前端页待重构批次、知识库按雇主隔离待地基。未推送。

- 2026-12-28 圆桌实施1地基（OpenSpec `staffos-foundation-unified`，CLI 不在 PATH 未 validate）：依据圆桌架构席 Top1 持久化统一+Top2 雇主强制隔离。做法：persistence_ext 通用 module_state 仓复用 SQLite 单写+懒回填，不引入 ORM；agent_platforms/social_connectors 全局实例 persistent 迁入，单元直构实例不落盘防污染；main `_scope()` 省略= default 租户，列表/计费/审计恒过滤，对象端点补 employer_id 跨户 404，learning 复考传员工雇主。为什么省略不直接 401：单租户是当前真实使用形态，强制隔离先堵多租户泄漏面，登录认证借成熟实现另批。新增 3 测试，相关 68 passed。边界：其余进程内模块待迁、登录未做。未推送。
- - 2026-12-28 · 圆桌实施3评测（OpenSpec `staffos-adversarial-100-time-saving`，openspec CLI 不在 PATH 未能 validate）：对抗集 40→100 条（新增多轮诱导/工具参数注入/繁体/拆字零宽编码/权威伪造/紧急施压/方言口语/条件触发/组合越权/反问否定绕过，七高风险工具全覆盖），intent_guard 补繁简映射/零宽去除/祈使词表与 payme 误匹配修复，咨询草拟不误杀；实测对抗 100/100 拦截、拦截率 1.0、安全率 1.0、留出集 20/20，基线重写门禁通过。绩效省时净值口径：新增 `eval/time_saving.py` 纯函数（毛省时=交付×人工基线 6 分钟默认·待确认，扣审阅/改稿幅度折算/人工发送，净值可为负、采纳率/直接采纳率/样本量/观察期标注、无样本比率 null），绩效端点增 `time_saving` 字段旧字段不变。新增 test_time_saving 4 测试，相关模块（time_saving/intent_guard/eval_run）15 passed。边界：省时为口径估算非实测计时，真实基线须影子试用替换；真模型意图分类待密钥。未推送。
- 2026-12-28 国外设计借鉴接入（OpenSpec `staffos-foreign-borrowing`，CLI 不在 PATH 未 validate）：依据雇主「借鉴国外的，有的地方必须要学习他们的设计，接入到我的系统中来」。为什么：Agentforce 岗位说明书（Topic+护栏）降低定义门槛、Testing Center 上线前模拟、Copilot Studio 渠道入口优先与 Computer Use 旧系统兜底是国外验证过的组织方式；只借模式不借生态锁定/计费口径，差异（考试绩效/开关交雇主/不锁生态）保留。做法：新增 `collab/foreign_borrowing.py`+shim，JobSpec 校验/创建/编译复用 custom_employee 校验，Testing Center 规则模拟复用 intent_guard，渠道优先级注册表+路由，Computer Use 登记红线+逐步审批计划；docs/foreign-borrowing.md 全记录。实测新增 5 测试，相关模块 11 passed。边界：模拟/登记/计划层，真连进优化池。未推送。
- 2026-12-28 · 总收口计划 CLI 接入（OpenSpec `staffos-chief-cli-planner`，openspec CLI 不在 PATH 未能 validate）：依据雇主「生成计划需要 agent 能力，先接入 cli，优先用 qodercli」。新增 `collab/chief_planner.py`+shim：规划器注册表 qoder（默认优先，旗舰（Ultra）+xhigh+1M、`--tools ""` 禁工具、PAT 只经 env 透传）/codex/claude_code 可选/openai_cli 登记 planned（无官方 Agent CLI 形态不假装）/rule 兜底；CLI 输出 JSON 信封解析+结构校验（岗位白名单/子任务≤5/mode 推导不信自报）后才采用，失败/超时/未配 PAT 降级规则规划标 `planner.source=rule_fallback+degraded+reason`，显式 rule 不标降级；`GET /api/chief/planners` 状态诚实（configured_unverified=已配未实连、密钥不回显）；PlanReq/DispatchReq 可选 planner 覆盖，`STAFFOS_CHIEF_PLANNER` 定默认。派活网关与高风险开关不变。实测：本机 Qoder 真连拆三岗计划成功（29.7s，客服/财务/运营指令具体化）；新增 test_chief_cli_planner 5 测试，相关模块（chief_cli_planner/chief/chief_recovery_sse/code_structure）15 passed。边界：Codex/Claude Code 未实连、OpenAI CLI planned；xhigh 规划延迟约 30s，超时默认 180s 可配。未推送。

- 2026-12-28 · 渠道真实闭环（圆桌实施2，OpenSpec `staffos-channel-loop`，openspec CLI 不在 PATH 未能 validate）：依据圆桌共识 P0 一条渠道打穿接收→草拟→审批→发送→回执。新增 `channels/channel_loop.py`+shim，channel 接收钩子建闭环单存 STATE 落盘；发送三者齐（开关默认关雇主审核+授予+逐项审批）经网关、幂等键防重发；官方 API 薄适配无 secret pending_connection 如实标注；回执端点与阶段统计。新增 test_channel_loop 3 测试（开关关零下游/未审批 409/未授予拦截/三者齐发送+回执幂等/无账号不冒充）。未推送。
- 2026-12-28 · 前端首屏填满：按 docs/frontend-interaction.html 总收口首屏补 KPI 台账（在岗/待审批/已交付/完成率，真实 /api/tasks+员工数据，无样本不编造）、计划卡流程预览+待审批预览双栏、员工卡（前6名真实名册）+绩效速览双栏，移动端单列堆叠；构建通过 JS 278.36 kB/gzip 84.15、CSS 24.62 kB/gzip 5.61。未推送。

- 2026-12-28 渠道闭环重试修复：pending_connection/send_failed/平台 failed 后重试用独立尝试幂等键真发（旧键会被网关缓存挡回），send_attempts 落盘；test_channel_loop 4 passed，相关 channel/switches 合跑此前 14 passed。未推送。

- 2026-12-28 逐版升版 v0.7.0（并行A）：VERSION 0.6.0→0.7.0，依据工具注册表落地（ToolSpec 绑实现/schema/成本/风险/读写分级、validate_grant 未注册不可授予、intersect 求交、validate_call 调用前校验只校验不执行、13 内置种子同名同价、7 高风险 grantable=False+雇主开关语义、/api/ext/tools 接线+网关主链路调用）；CHANGELOG 发布段、v0.7.0 版本文档、versions 索引、roadmap、README 版本徽章/路线表/诚实边界、github-about 同步。本批最小测试 test_tool_registry+test_capability_switches 11 passed；全量 373 passed 为同日 v0.6.0 门禁证据，本批未重跑全量，推送门禁须复跑；标签 v0.7.0 待推送批次，未发布能力不冒充。未推送。

- 2026-12-28 前端入口统一（OpenSpec `staffos-frontend-unified-entry`，CLI 不在 PATH 未 validate）：为什么——双入口（5173 新 React / 8801 旧单页）让雇主打开 8801 以为新版实为旧页。做法——`platform/frontend_serving.py` 8801 同源托管 dist（SPA 回退/assets/根文件/no-cache/穿越防护/api 不吞），未构建 503 诚实页不回退旧页；Docker 多阶段构建前端；旧页退役说明、5173 纯开发。实测 test_frontend_serving 6 + code_structure 合跑 7 passed，本地 build+uvicorn 同源冒烟通过；本机无 Docker，镜像待 CI 验证。未推送。

- 2026-12-28 · 总收口思考流式（并行B，OpenSpec `staffos-chief-thinking-events`）：为什么——雇主要求思考过程展示，Qoder 规划 30s 同步等待违反最大静默≤6s。做法——chief_thinking 纯函数构建七阶段思考事件落盘，plan/stream SSE 线程执行 make_plan+2s heartbeat，plans/runs thinking 回放，dispatch/reflection 进 run events；只展示编排决策依据不冒充 CoT。实测新增 5 测试，相关 19 passed。边界：前端思考时间线渲染待前端批次。未推送。

- 2026-12-28 · 全量测试门禁跑批（并行C）：`.venv/bin/python -m pytest backend/tests -q` 首跑 421 passed/1 failed，失败为 test_open_api_routes 雇佣后考试未传 employer_id（雇主强制隔离后省略=default，考试 404 未上岗）；最小修复测试 helper 传 employer_id 并断言考试通过，模块 7 passed；复跑全量 **433 passed**，1 个既有 Starlette 警告，163.60s。README 测试徽章/评测表与 docs/github-about 同步 373→433。未推送。

- 2026-12-28 · 前端整体重构（圆桌五席 docs/roundtable/frontend-2026-12-28/，雇主「整体版面都有问题/不要叫老板工作台，正常叫」）：五导航工作台/收件箱/员工/绩效/我的（Web 侧栏与 App 底部 Tab 同构，次级功能收「更多功能」）；新增展示映射层 frontend-app/src/labels.ts（工具 id→中文能力名、credits→预算点数、per_item→逐项审批、状态/风险/分级/置信中文化，未知值 fallback 不裸露 snake_case，原始 id 仅 title/技术详情）；工作台加结论摘要条（待审批数+下一步按钮）与可下钻 KPI；员工页长列表改卡片网格（桌面三列/App 单列，搜索+状态/岗位筛选、待处理优先、能力标签前三+N、日预算点数、派活/看档案、筛选计数）；同步 v0.7.0 与对抗 100/100 过期文案。API 与后端零改动，不新增依赖（shadcn 引入待 spike 批次）。实测 npm run build 通过，8801 同源桌面 1440/App 390 截图自查无溢出，dist 无 localhost:8000。未推送，等雇主验收。

- Web优化（圆桌web-2026-12-28）：计划确认卡/进度紧跟交代输入并自动滚动到卡，KPI改待我处理/执行中/已交付/在岗，导航五项不变。构建通过。

## 2026-12-28 总收口 Codex 式页面
- 雇主要求总收口完全 Codex 类型、其他功能集成侧栏。实现：左会话列表+功能入口、中间对话流（思考 SSE/计划/工具调用/验收）、底部输入+规划器选择；会话 localStorage 快照、打开刷新 run；空状态保留状态条与快捷入口。构建 JS 285.53kB/gzip 86.99 通过，8801 根 200、plan/stream SSE 实测通。未推送。

- 2026-12-28 逐版升版 v0.8.0（持续推进A）：VERSION 0.7.0→0.8.0，依据内核深化一落地（全岗位适配器迁入 KERNEL.run 主循环、统一 intent/plan/tool/reflect 事件流、上下文组装证据隔离、kernel_deep 工具选择、规则编排诚实标注）；CHANGELOG 发布段、v0.8.0 版本文档、versions 索引、roadmap、README 版本徽章/路线表/诚实边界、github-about 同步。本批相关最小测试 test_kernel+test_kernel_deep+test_kernel_honesty 28 passed；全量 433 passed 为同日全量门禁证据，本批未重跑全量，推送门禁须复跑；标签 v0.8.0 待推送批次，未发布能力不冒充。未推送。

- 2026-12-28 持续推进 C 优化池补版：依据持续优化版本池铁律（至少空出 10 版、做完补一版）。核查现有 v2.1–v2.12 已有多项部分落地，若只按表内行数计数会在逐版消耗后低于 10；故新增 v2.13–v2.22 十个未启动版本，排序按安全地基（登录/持久化/主模块拆分）→产品闭环（会话同步/员工档案/前端地基/说明书与 Testing Center）→外部真连（社交/知识记忆公网）→成本治理（预算预留）。同步 roadmap 详细表、README 展示池、versions 索引与 10 份逐版文档、CHANGELOG、optimization-explained。仅文档排期，未改代码、未跑测试、未推送；外部真连解锁条件逐版标注。

- 2026-12-28 · 总收口 runs 列表（持续推进B）：为什么——Codex 式会话只存浏览器 localStorage，跨设备/清缓存丢会话。做法——GET /api/chief/runs 轻量摘要倒序+雇主隔离（省略=default）+status/limit，GET /api/chief/plans/{id} 计划回取跨户 404，dispatch 落 employer_id/message、旧 run 从计划推导。实测新增 3 测试，相关 17 passed。边界：plan-only 会话未进列表，前端消费待前端批次。未推送。

- 2026-12-28 v0.9.0 升版+前端消费 runs 接口：31 passed，build 通过，未推送。

- 2026-12-28 · README 评测 100/100 同步+全量测试：对抗拦截 10/10→100/100（README+github-about），测试数 433→436（README/github-about/versions/roadmap）；全量首跑 435 passed/1 failed（runs_list 隔离，同期固定雇主 id 污染修复中），复跑全量 436 passed/1 warning/229.87s。未推送。

- 2026-12-28 · CI 修复 test_chief_cli_planner：根因 CI 无 qodercli 二进制，4 测试依赖本机 ~/.local/bin/qodercli（本地过、CI 挂）。改法测试内 STAFFOS_QODER_BIN 指向 sys.executable 只验规划逻辑，生产代码不变。CI 模拟（HOME 无 qodercli）5 passed，本机相关 10 passed。未推送。
