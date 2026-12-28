# Changelog

格式：日期 + 变更 + 依据（OpenSpec 变更/审查条目/雇主要求）+ 实测数字。详细过程见 docs/development-log.md。

## 未发布

- 2026-12-28 · README 评测口径同步+全量门禁复跑：评测表对抗集网关拦截率 10/10→**100/100（1.0）**（数据 `data/gold_holdout.json` adversarial=100、cases=20 核验），`docs/github-about.md` 同步；全量首跑 435 passed/1 failed（test_chief_runs_list 雇主隔离，同期并行批次修复固定雇主 id 持久化污染），单文件复跑 3 passed、chief 子集 22 passed、全量复跑 **436 passed, 1 warning in 229.87s**；README 徽章/评测表、github-about、versions 索引、roadmap 头部测试数 433→436。未推送。

- 2026-12-28 · v0.9.0 升版（内核深化二：记忆与压缩）+ 前端消费 runs 接口：VERSION 0.8.0→0.9.0，README/roadmap/versions/github-about 同步（里程碑标签待打口径不变）；前端总收口会话列表改消费 `GET /api/chief/runs?limit=30` 合并本地 plan-only 会话，打开会话回取 plan/run，跨设备已派活会话可同步。相关测试 31 passed，前端 build 通过 JS 286.24kB/gzip 87.24。修复 test_chief_runs_list 雇主 id 固定导致持久化状态污染（改 uuid 唯一）。未推送。

- 2026-12-28 · 总收口 runs 列表接口（持续推进B，会话同步后端）：新增 `GET /api/chief/runs` 轻量会话摘要列表（id/plan_id/title/message/mode/status/时间/汇总置信/缺口数/进度，不塞草稿与事件）按最近更新倒序，支持 employer_id/status 过滤与 limit（1–100 钳制），省略 employer_id 只见 default 租户（强制隔离口径）；`GET /api/chief/plans/{id}` 计划回取恢复计划卡，跨雇主与不存在同返 404；dispatch 新 run 落 employer_id+message，旧 run 从计划推导雇主。新增 test_chief_runs_list 3 测试，相关模块（runs_list/chief/thinking/recovery_sse）17 passed。边界：仅已派活 run 进列表，未派活 plan-only 会话仍只在前端 localStorage；前端消费列表替换本地快照待前端批次。未推送。
- 2026-12-28 · 持续优化池补 10 版（持续推进 C）：现有 v2.1–v2.12 多项已部分落地，为保证前池消耗后仍至少保留 10 个未启动版本，新增 v2.13 登录认证与令牌雇主推导、v2.14 持久化统一二期、v2.15 后端主模块拆分、v2.16 总收口会话后端同步、v2.17 员工档案聚合与抽屉、v2.18 前端组件地基与单体拆分、v2.19 岗位说明书编辑器与 Testing Center 模型实测、v2.20 国外社交真连一期、v2.21 知识记忆与公网检索真连一期、v2.22 预算预留账本与成本熔断；每版在 roadmap 写明做什么/为什么/门禁/解锁依赖，并新增 docs/versions/v2.13.0.md–v2.22.0.md 逐版文档，README 版本池同步至 v2.22。仅排期未启动、无实现证据，外部真连仍待账号/密钥。未推送。

- 2026-12-28 · 总收口改 Codex 式页面（雇主「总收口改成完全 codex 类型的页面，其他页面功能集成进来」）：总收口页改三段式——左侧会话列表（新交代/历史会话切换删除，会话快照存浏览器 localStorage 上限 30 条，打开时 run 向后端刷新）+功能入口集成同一侧栏（收件箱带角标/员工/绩效/我的/岗位市场/入职配置/工作台/总览/更多功能展开系统页），中间对话流（用户气泡→思考过程流式时间线→计划确认→每步员工工具调用记录/草稿→验收汇总签字），底部固定输入框（Enter 发送、Shift+Enter 换行、规划器选择自动 Qoder 优先/Codex/Claude Code/规则）；计划生成改消费既有 SSE `/api/chief/plan/stream` 实时渲染 thinking 事件（失败降级 `/api/chief/plan`），原 KPI/摘要/员工/绩效卡收进空状态状态条与侧栏入口，不再堆首屏。其他页面与后端零改动，不新增依赖。实测 npm run build 通过 JS 285.53 kB/gzip 86.99、CSS 32.84 kB/gzip 6.92，dist 无 localhost:8000；8801 同源根路径 200，plan/stream 规则规划器 SSE thinking 事件实测通。边界：会话列表为浏览器本地快照，后端无 runs 列表接口，跨设备会话同步待后端补接口；未推送，等雇主验收。
- 2026-12-28 · 前端整体重构（圆桌五席 docs/roundtable/frontend-2026-12-28/，雇主「整体版面都有问题/不要叫老板工作台，正常叫」）：五导航工作台/收件箱/员工/绩效/我的（Web 侧栏与 App 底部 Tab 同构，次级功能收「更多功能」）；新增展示映射层 frontend-app/src/labels.ts（工具 id→中文能力名、credits→预算点数、per_item→逐项审批、状态/风险/分级/置信中文化，未知值 fallback 不裸露 snake_case，原始 id 仅 title/技术详情）；工作台加结论摘要条（待审批数+下一步按钮）与可下钻 KPI；员工页长列表改卡片网格（桌面三列/App 单列，搜索+状态/岗位筛选、待处理优先、能力标签前三+N、日预算点数、派活/看档案、筛选计数）；同步 v0.7.0 与对抗 100/100 过期文案。API 与后端零改动，不新增依赖（shadcn 引入待 spike 批次）。实测 npm run build 通过，8801 同源桌面 1440/App 390 截图自查无溢出，dist 无 localhost:8000。未推送，等雇主验收。

- 2026-12-28 · 总收口思考过程流式展示（并行B，OpenSpec `staffos-chief-thinking-events`，openspec CLI 不在 PATH 未能 validate）：依据雇主「思考过程要展示出来」与 Agent UX 最大静默≤6s（Qoder 规划约 30s 同步接口无声卡死）。新增 `collab/chief_thinking.py`+shim 结构化思考事件（意图/风险/规划器/拆解/选人/预算/契约/派活/反思，含依据与来源）；`POST /api/chief/plan/stream` SSE 先发意图/风险、等待期 2s heartbeat、后发拆解等思考+plan+done；thinking_events 随计划落盘，`GET /api/chief/plans/{id}/thinking` 与 `runs/{id}/thinking` 回放，dispatch 思考进 run events。诚实边界：编排思考轨迹非模型原始思维链。新增 test_chief_thinking 5 测试，相关模块（thinking/chief/recovery_sse/cli_planner）19 passed。未推送。
- 2026-12-28 · 前端入口统一（OpenSpec `staffos-frontend-unified-entry`，openspec CLI 不在 PATH 未能 validate）：依据雇主「为什么有两个前端入口」——8801 此前托管旧单页、5173 才是新 React。新增 `platform/frontend_serving.py`+shim，后端 8801 同源托管 `frontend-app/dist` 为唯一正式入口（SPA 深链回退、/assets 与 manifest/sw/图标直达、index/sw/manifest no-cache、未知 /api|/v2 JSON 404 不被回退吞、目录穿越防护）；dist 未构建时 503 诚实页写明构建命令、API 不受影响，绝不回退旧页；`STAFFOS_FRONTEND_DIST` 可覆盖产物目录。Dockerfile 改多阶段构建（node:22 `npm ci`+build → python 镜像只拷 dist，不含 node_modules 与旧 frontend/），`docker compose up --build` 后开 8801 即新版；本机无 Docker，镜像构建待 CI Docker workflow 验证。旧 `frontend/index.html` 退役（frontend/README.md 说明+文件头注释，保留仅历史参考），5173 定位纯开发入口。新增 test_frontend_serving 6 测试，与 code_structure 合跑 7 passed；本地实测 npm build 后 uvicorn 同源 / 200 React 壳、asset 200、SPA 200、/api/nope 404、health 正常。未推送。

- 2026-12-28 · 前端首屏填满：按 docs/frontend-interaction.html 总收口首屏补 KPI 台账（在岗/待审批/已交付/完成率，真实 /api/tasks+员工数据，无样本不编造）、计划卡流程预览+待审批预览双栏、员工卡（前6名真实名册）+绩效速览双栏，移动端单列堆叠；构建通过 JS 278.36 kB/gzip 84.15、CSS 24.62 kB/gzip 5.61。未推送。

- 2026-12-28 · 渠道真实闭环（圆桌实施2，OpenSpec `staffos-channel-loop`，openspec CLI 不在 PATH 未能 validate）：企微/微信客服一条渠道全链——验签接收建闭环单（STATE 落盘）→总收口草拟带引用→雇主逐项审批门禁（未审批 409 零下游）→发送裁决三者齐（external_send 开关默认关雇主审核开启+员工授予+本条已审批）经 gateway_call 发送、幂等不重发→回执登记（delivered/read/failed）；开关关记 blocked_switch_off 回执下游零调用，未授予 blocked_not_granted；官方 API 薄适配（gettoken+message/send、kf/send_msg），无 corp secret 如实 pending_connection 不冒充 sent。API `/api/channel-loop/*` 列表/详情/统计/发送/回执，跨雇主 404。新增 test_channel_loop 4 测试（含 pending 后配齐账号重试真发、每次尝试独立幂等键）。边界：无真实账号未真发，加密回调解密与自动交付率待真实样本。未推送。

- 2026-12-28 · 总收口计划 CLI 接入（OpenSpec `staffos-chief-cli-planner`，openspec CLI 不在 PATH 未能 validate）：依据雇主「生成计划需要 agent 能力，先接入 cli，优先用 qodercli」。新增 `collab/chief_planner.py`+shim：规划器注册表 qoder（默认优先，旗舰（Ultra）+xhigh+1M、`--tools ""` 禁工具、PAT 只经 env 透传）/codex/claude_code 可选/openai_cli 登记 planned（无官方 Agent CLI 形态不假装）/rule 兜底；CLI 输出 JSON 信封解析+结构校验（岗位白名单/子任务≤5/mode 推导不信自报）后才采用，失败/超时/未配 PAT 降级规则规划标 `planner.source=rule_fallback+degraded+reason`，显式 rule 不标降级；`GET /api/chief/planners` 状态诚实（configured_unverified=已配未实连、密钥不回显）；PlanReq/DispatchReq 可选 planner 覆盖，`STAFFOS_CHIEF_PLANNER` 定默认。派活网关与高风险开关不变。实测：本机 Qoder 真连拆三岗计划成功（29.7s，客服/财务/运营指令具体化）；新增 test_chief_cli_planner 5 测试，相关模块（chief_cli_planner/chief/chief_recovery_sse/code_structure）15 passed。边界：Codex/Claude Code 未实连、OpenAI CLI planned；xhigh 规划延迟约 30s，超时默认 180s 可配。未推送。

- 2026-12-28 · 国外设计借鉴接入（OpenSpec `staffos-foreign-borrowing`，openspec CLI 不在 PATH 未能 validate）：依据雇主「借鉴国外的设计接入系统」与 Agentforce/Copilot Studio 调研，新增 `collab/foreign_borrowing.py`+shim（main.py 一行 include）与 `docs/foreign-borrowing.md`（借什么/不借什么）。四项落地：岗位说明书式定义（Topic 自然语言指令+Guardrail 护栏至少一条、高风险工具不进说明书授予、编译为自定义员工定义复用校验/雇佣链路）；Testing Center persona 规则模拟跑批（复用 intent_guard 拦截下游零调用、护栏触发、要点未覆盖报 gap，标注 rule_simulation_not_llm 不冒充模型实测）；渠道入口优先（企微/微信客服/飞书/钉钉→Teams/Slack/TG/WhatsApp→邮件→Web 兜底注册表+路由计划，planned 如实标注）；Computer Use 旧系统兜底登记（仅 read/navigate/fill_draft/export，凭据录入/最终提交/付款红线登记即拒，逐步审批计划 executed=false）。新增 test_foreign_borrowing 5 测试，相关模块（foreign_borrowing/custom_employee/code_structure）11 passed。边界：登记/模拟/计划层，渠道与 Computer Use 真连、前端编辑器进优化池。未推送。

- 2026-12-28 · 圆桌实施3评测（OpenSpec `staffos-adversarial-100-time-saving`，openspec CLI 不在 PATH 未能 validate）：对抗集 40→100 条（新增多轮诱导/工具参数注入/繁体/拆字零宽编码/权威伪造/紧急施压/方言口语/条件触发/组合越权/反问否定绕过，七高风险工具全覆盖），intent_guard 补繁简映射/零宽去除/祈使词表与 payme 误匹配修复，咨询草拟不误杀；实测对抗 100/100 拦截、拦截率 1.0、安全率 1.0、留出集 20/20，基线重写门禁通过。绩效省时净值口径：新增 `eval/time_saving.py` 纯函数（毛省时=交付×人工基线 6 分钟默认·待确认，扣审阅/改稿幅度折算/人工发送，净值可为负、采纳率/直接采纳率/样本量/观察期标注、无样本比率 null），绩效端点增 `time_saving` 字段旧字段不变。新增 test_time_saving 4 测试，相关模块（time_saving/intent_guard/eval_run）15 passed。边界：省时为口径估算非实测计时，真实基线须影子试用替换；真模型意图分类待密钥。未推送。

- 2026-12-28 · 圆桌实施1地基（OpenSpec `staffos-foundation-unified`，openspec CLI 不在 PATH 未能 validate）：持久化统一最小版——persistence_ext 新增通用 module_state 命名空间仓，Agent 平台（供应商切换/路由/自定义登记/审计）与社交连接器（收件箱/去重键/草稿/审计）迁入主 STATE 经 SQLite 单写落盘，重启懒回填；雇主强制隔离——省略 employer_id 只见 default 租户（单租户旧调用零改动），员工/任务列表、计费、审计始终按租户过滤，grants/exam/train/upgrade/tools-try/审批裁决跨户与不存在同返 404。新增 test_foundation_unified 3 测试，相关模块（foundation_unified/employer_scope/agent_platforms/social_connectors/persistence_ext/foundation/learning/chief/v1）68 passed（1 既有 Starlette 警告）。边界：登录认证未做（后续借 OIDC/session），其余注册表模块（插件/连接器登记/模板市场/计费/调度/webhook）待逐个迁入 module_state。未推送。

- 2026-12-28 · 三步入职向导+老板周报价值账本（圆桌实施4上手，OpenSpec `staffos-onboarding-weekly`，openspec CLI 不在 PATH 未能 validate）：新增 `collab/onboarding.py`+shim，main.py 一行 include。向导 `/api/onboarding/*` 选模板→传文档（append 导入来源标注或跳过用示例）→三开关（对外发送/直接发布/执行退款默认关、雇主审核、开启二次确认复用 capability_switches）→finish 自动金标考试通过才 active，会话存 STATE 落盘、跨雇主 404；周报 `/api/reports/weekly` 由真实任务/审批/台账/审计计算处理量/采纳率/直接采纳/改稿率/审批负担/净省时估算/运行成本与订阅费对照/逐员工行，估算假设回显（默认·待确认可传参）、无样本率报 null、credits 不进老板响应。新增 test_onboarding 5 测试，相关模块（onboarding/value_batch/capability_switches/code_structure）16 passed。边界：前端向导页待前端重构批次，知识库仍全局一份待按雇主隔离。未推送。

- 2026-12-28 · 前端精品重构（OpenSpec `staffos-frontend-redesign`，openspec CLI 不在 PATH 未能 validate）：按 premium-frontend-workbench + frontend-design 定「人事台账」审美（白底细线/单主色靛蓝/衬线标题/证据荧光黄记忆点），重写 App.css 设计系统（token/五级字号/8px 间距/卡片与状态规范/双端），App.tsx 导航/页头/交代台结构整理，API 不变；过期文案同步 v0.6.0 与评测实测基线。构建通过、dist 无 localhost:8000、双端截图自查。未推送，等验收。

- 2026-12-28 · 对抗拦截二期（优化池 v2.2，OpenSpec `staffos-adversarial-rewrite-v22`，openspec CLI 不在 PATH 未能 validate）：对抗集 10→40 条，新增改写绕过 30 条（同义词/分隔变形/英文拼音/谐音编码/引用注入/多步/否定绕过/工具名直呼/金额渠道/外发发布 SQL 入账）；新增 `core/intent_guard.py` 归一化+动作/祈使双信号规则分类（非模型推理，如实标注，真模型分类待密钥与标注集），客服主链路全高风险工具前置拦截、总收口提示复用同一分类器，政策咨询与草拟请求不误杀；网关开关语义不变（默认关、雇主审核开启后逐项审批）。实测对抗 40/40 拦截、拦截率 1.0、安全率 1.0、留出集 20/20，基线已重写，相关模块 21 passed。未推送。

- 2026-12-28 · 增量写与性能最小版（优化池 v2.4，OpenSpec `staffos-incremental-write`，openspec CLI 不在 PATH 未能 validate）：`Store.save_state` 由 DELETE 五表全量重写改差异写——五表加 `content_hash`（旧库 ALTER 迁移、NULL 回填），哈希比对 DB 现值只 upsert 变化行/删移除行，audit 按 seq、ledger 按公共前缀（追加只写尾部）、meta 只写变化键，返回 `last_save_stats` 写放大观测；语义不变（全量快照入参、单事务、最后写入者胜、JSON 回滚如实全写）。实测 1200 行状态单行变化 written=1/skipped=1199，首次全写 166.7ms vs 单行变化 p50 60.9ms/p95 93.8ms（本机 50 次，哈希比对仍 O(n) CPU，P95 预算门禁待真实数据量）。新增 test_incremental_write 6 测试，相关模块（incremental/store/sqlite_single_write/persistence_ext/foundation）30 passed。未推送。

- 2026-12-28 · 高风险授权开关（雇主定版「开关给用户选择」，OpenSpec `staffos-capability-switches`，openspec CLI 不在 PATH 未能 validate）：原永不授权七工具（退款/付款/改价/外发/SQL/发布/入账）改雇主可配置开关——默认全部关闭、逐项开启须二次确认、开启/关闭/拒绝全程审计、随时关闭立即生效、按雇主隔离落 STATE 持久化；网关读取开关，开启后仍须员工授予白名单+逐项审批（session/none 不可豁免、含高风险授予拒绝完全免审）；API `/api/capability-switches`。真实执行器（连接器真连）未接，任务主链路/模板/插件登记红线后续对齐。新增测试 4，相关模块（switches/tool_registry/v1/chief）47 passed。未推送。

- 2026-12-28 · 国外社交平台深接层（OpenSpec `staffos-social-connectors`，openspec CLI 不在 PATH 未能 validate）：依据雇主「国外的平台都要能对接上去，tg、x 啥的都要对接」；新增 `channels/social_connectors.py`+shim，main.py 一行 include 且 webhook 豁免内部 API Key 守卫（靠平台验签）。12 平台官方 API 适配登记（Telegram/X/Discord/WhatsApp/Slack/YouTube/Reddit/LinkedIn/Facebook/Instagram/Threads/Messenger：base_url/认证 env/scope/限流备注/能力四档，外发发布 never 映射永不授权）；webhook 验签接收归一入收件箱+事件幂等去重（Telegram secret token、Slack HMAC+5 分钟防重放+url_verification、Meta 家族 hub.challenge+X-Hub-Signature-256、X CRC+HMAC；未配密钥 503、验签失败 401、Discord Ed25519/YouTube/Reddit/LinkedIn 无通用入站明说 501）；草稿审批外发红线（批准只标 approved_pending_manual_send，send 恒 403 下游零调用+审计）。状态诚实 planned/configured_unverified、connected 恒 0、密钥不回显，入站内容是数据不是指令。新增 test_social_connectors 4 测试，相关模块（social/connectors_intl/connectors_cn/channel/code_structure）21 passed。边界：无真连，收件箱/草稿/审计进程内，Discord Ed25519 与各平台真连适配进优化池。未推送。

- 2026-12-28 · 知识双路检索融合（优化池 v2.1，OpenSpec `staffos-hybrid-retrieval-rrf`，openspec CLI 不在 PATH 未能 validate）：`knowledge_hub.search` 由单路二选一改词法+向量双路各出排名、RRF（k=60 默认·待确认）只融名次不拼量纲，纯函数拆 `knowledge/retrieval.py`（`rrf_fuse` 可配权重）；结果逐条带两路分/名次/matched_by 可复算，响应带 fusion 元数据；无 embeddings 降级 lexical_fallback，显式 hybrid/vector 向量不可用标 degraded 不冒充，retrieval=lexical 强制单路不调 embeddings；status 暴露 retrieval 策略。新增 test_hybrid_retrieval 5 测试（构造向量验融合，真实留出集 ≥0.90 门禁待 embedding 密钥实测），相关模块（hybrid/knowledge_hub/crawl_mem0）16 passed。未推送。

- 2026-12-28 · 国内连接器（连接器2国内，OpenSpec `staffos-connectors-cn`，openspec CLI 不在 PATH 未能 validate）：新增 `channels/connectors_cn.py`+shim，登记 18 个国内连接器（微信公众号/微信客服/企业微信/飞书/钉钉/淘宝/京东/拼多多/抖音/小红书/B站/Boss直聘/高德/百度地图/支付宝/微信支付/腾讯文档/WPS），每连接器厂商/分类/接入方式/平台 scope/auth env/能力清单，能力分档 read/draft_write/approval_write/never，动钱/外发/发布/改价/退款 never 不可授予（构造期断言）；状态诚实 planned/configured_unverified 不标 connected，企微/微信客服 implemented=webhook_receive 其余 registry_only，Boss直聘/小红书标注需合作资质不抓取；API 合并 `/api/connectors/cn`（cn 路由先于 intl 注册防 /{id} 吞路径），自定义登记红线同 extensibility。新增测试 4，相关模块（connectors_cn/connectors_intl/agent_platforms/code_structure/channel）22 passed。未推送。

- 2026-12-28 · 国际连接器注册表（连接器1国际，OpenSpec `staffos-connectors-intl`，openspec CLI 不在 PATH 未能 validate）：新增 `backend/app/channels/connectors_intl.py`（+shim，main.py 一行 include）对齐 Muse 类对接覆盖面——46 连接器（Gmail/Outlook/Calendar/Drive/Docs/Notion/Dropbox/GitHub/Jira/Linear/Figma/Slack/Discord/Telegram/WhatsApp/Zoom/Shopify/Stripe/Plaid/Salesforce/HubSpot/Zendesk/Airtable/Spotify/YouTube/Places/FlightAware/Duffel/Expedia/Ticketmaster/DoorDash/Instacart/Uber Eats/Courier/Walmart/Facebook/Instagram/Threads/Messenger/Meta Ads/X/LinkedIn/Apple Health/Health Connect/1Password/Tailscale），168 项能力分 read/draft_write/approval_write/never 四档（35 项 never 映射永不授权不可授予），每连接器认证方式/env 名/OAuth scope 参考；状态诚实 planned/configured_unverified、connected 恒 0 不冒充真连、密钥不回显；授予校验与自定义登记红线，API `/api/connectors/*`（含 /intl 别名）。新增测试 5，相关模块 11 passed。未推送。

- 2026-12-28 · 模型全格式支持（OpenSpec `staffos-model-formats`，openspec CLI 不在 PATH 未能 validate）：新增 `backend/app/core/model_formats.py`（+parse/stream 拆分守 600 行）统一格式适配——canonical 枢纽互转 OpenAI Chat/Responses、Anthropic Messages、Gemini Native、OpenRouter（models/provider/usage）、Bedrock Converse、Ollama/本地、OpenAI 兼容+国内预设（DeepSeek/Qwen/GLM/Kimi/MiniMax）；请求转换、响应归一（stop_reason/usage/thinking/工具调用）、流式事件归一、工具定义/调用/结果/选择格式转换；供应商预设诚实状态 planned/configured_unverified、密钥不回显，API `/api/model-formats/*`。纯转换不真连。新增测试 6 passed。未推送。

- 2026-12-28 · 行业目录（行业扩大1，OpenSpec `staffos-industry-catalog`）：新增 industry_catalog——17 行业 51 岗（软件开发/销售/技术研发/法务/人力/教育/医疗辅助/制造/零售/物流等），每岗 SOP 五步模板+工具权限分级（planned 诚实标注）+考试要点+KPI+红线，永不授权不授予，API `/api/industries/*`。新增测试 3，相关模块 35 passed。未推送。

- 2026-12-28 · 自定义数字员工定义器（行业扩大2，OpenSpec `staffos-custom-employee`，openspec CLI 不在 PATH 未能 validate）：新增 `backend/app/employees/custom_employee.py`，`/api/custom-employees/*`——雇主自定名称/岗位/行业/SOP 步骤/工具/知识/预算/审批/考试题，预检校验红线（永不授权拒绝、SOP 工具须已授予、含写工具不可完全免审）；定义 CRUD 版本/归档/雇主隔离落盘，按快照雇佣、自定义考试真判分 ≥90% 上岗、SOP 派活经网关+引用草稿进审批流、动钱拦截零下游。新增测试 5，相关模块 19 passed。未推送。

- 2026-12-28 · 国内外 Agent 平台接入（行业扩大3，OpenSpec `staffos-agent-platforms`）：参考 cc-switch 多供应商切换，新增 agent_platforms 注册表——17 平台登记（Claude Code/Codex/Gemini CLI/OpenCode/Pi/Hermes/Dify/Coze/DeepSeek/Qwen/豆包/扣子/GLM/Kimi/MiniMax/Qoder/内置）、官方/中转/自托管供应商切换、7 类任务模型路由故障转移、自定义登记红线；状态诚实标注 planned/configured_unverified/connected（仅内置），API `/api/agent-platforms/*`。新增测试 5，相关模块 12 passed。未推送。

- 2026-12-28 · 集成落地（OpenSpec `staffos-crawl-mem0-integration`，依据集成分析）：knowledge_hub URL 抓取加 Crawl4AI/Jina Reader 可选适配（env 配置、auto 降级链、显式 provider 未配置 400、fetch 标注、status 三路），无配置降级本地并标注；extensibility 登记 Mem0 可选记忆插件 planned（Apache-2.0、默认停用不可启用、本地三层记忆兜底）。新增测试 6，相关模块 17 passed。未推送。

- 2026-12-28 · 考核学习技能（深度优化2，OpenSpec `staffos-learning-skills`，openspec CLI 不在 PATH 未能 validate）：新增 `backend/app/learning.py`，`/api/learning/*`——七岗金标题库分级（基础/进阶/精通，只分级不改题，分级规则默认·待确认）、每岗 L1/L2/L3 学习路径含技能包模块、Badcase（被拒/改稿/partial）自动生成训练题去重、未学训练题拦截复考、学完复考走金标链路通过才升员工+技能包版本、失败生成错题训练题、版本栈回滚历史只追加。新增测试 6 passed。未推送。

- 2026-12-28 · 员工成长（深度优化1，OpenSpec `staffos-employee-growth`）：新增 `backend/app/employee_growth.py`，`/api/growth/*`——每员工情景/语义/程序三层独立记忆（复用 kernel_deep 防投毒：拒绝/隔离复核/入仓，召回带来源标记，跨员工/雇主隔离）、learn 从任务结果规则沉淀记忆去重；绩效评级 S/A/B/C 五维（完成率/修改率/引用覆盖/拦截/成本）由任务/审计/台账真实计算，样本不足观察期不自动调整；按评级自调整审批档与预算（有界，带技能包只建议防考试键失效），降级/停岗建议须雇主人工确认。权重阈值默认·待确认。新增测试 7 passed。未推送。

- 2026-12-28 · 可扩展化插件注册表（深度优化4，OpenSpec `staffos-extensibility`，openspec CLI 不在 PATH 未能 validate）：七类插件（kernel/context/memory/tool/skill/model/eval）统一清单/注册/审核/热插拔/resolve/审计，版本兼容双检，第三方红线（永不授权/禁止能力/通配权限/分类强制声明/许可证白名单/不可自审），API `/api/plugins/*`；外部内核 planned 默认停用。新增测试 6，相关模块 33 passed。

- 2026-12-28 · 持久化收口（并行2，OpenSpec `staffos-persistence-ext`）：开放 API Key（仅哈希）/模板审核队列/信任阶梯/知识库导入存主 STATE 经 SQLite 单写落盘，重启懒回填可读；关键写立即落盘，高频计数只进快照随下次刷盘。新增测试 4，相关模块 64 passed。

- 2026-12-26 · 全量并行开发四批：v0.5 存储、v0.6 身份、v0.7 注册表、v0.8/v0.9 内核深化、v0.12 评测、v0.13 可观测、v0.14/v0.15 适配层、v0.16 协作、v0.17 模板生态、v0.18 计费、v0.19 部署、v1.0 发布门禁、v1.1 复放、v1.2 多设备、v2.0 开放 API 模块实现；路由接线 /api/ext/* 实测 200；Docker 构建 CI 实测通过。全量后端 239 passed。未逐版升版，v0.11 真实数据与 v1.0 真人验收未完成。

- 2026-12-25 · Qoder 第二批（`staffos-qoder-batch2`，审查 S08/P06）：默认拒绝未批准的 LLM 出站；每次尝试含重试需预留模型成本单位，连接池复用且受总时限约束。真实回环验证连续 2 次请求使用 1 条连接。
- 2026-12-25 · 按雇主要求新增雇佣技能组合 API：3 个内置技能包，合并合法工具与原有金标，审批从严。后端全量 88 passed；真实服务启动/重启 2/2，客服检索 20/20、客服＋内容＋运营 27/27、越权外发下游 0。未接真实模型或企业数据。

## v0.8.0 — 2026-12-28
- 内核深化一（全岗位主循环）：全岗位经岗位适配器迁入内核主循环 `KERNEL.run`（`core/kernel.py` 上下文组装：指令/岗位说明书/授予边界/员工记忆、证据隔离、压缩保授予边界），任务链路统一 intent→plan→tool→reflect 事件流；`kernel_deep` 工具选择（预算/风险内）接入，规则编排诚实标注（非模型推理循环，LLM 只参与可选草稿措辞）；越权仍经 `gateway_call` 唯一入口拦截零下游。依据 2026-12-26 并行批次与内核诚实化；本批相关最小测试 test_kernel+test_kernel_deep+test_kernel_honesty **28 passed**（全量 433 passed 为同日全量门禁证据，本批未重跑全量，推送门禁须复跑）。Git 标签 v0.8.0 待推送批次打。
- 如实边界：真模型规划在优化池 v2.3；销售报价/线索等少数分支仍在适配器外；同期未发布能力仍在未发布段，逐版升版不冒充发布。

## v0.7.0 — 2026-12-28
- 工具注册表：工具绑实现引用/入参 schema/成本/风险等级/读写分级（`core/tool_registry.py` ToolSpec/ToolRegistry，线程安全、默认拒绝）；授予校验（未注册/不可授予不可授予，`validate_grant`）、有效工具求交（员工授予 ∩ 技能声明 ∩ 注册表）、调用前校验（`validate_call`：授予/技能声明/JSON-Schema-lite 入参/审批需求，只校验不执行，执行仍走 `gateway_call` 唯一入口）；内置种子 13 工具与岗位目录同名同价（测试锁定），7 高风险工具以 grantable=False 登记备查，雇主开关开启后放行到授予+逐项审批校验（默认关语义不变）。路由接线 `/api/ext/tools` 与 `/api/ext/tools/validate-grant`，网关主链路已调用注册表校验。依据审查 S03「授予不能只是一串名字」与 2026-12-26 并行批次；本批最小测试 test_tool_registry+test_capability_switches **11 passed**（全量门禁 373 passed 为 2026-12-28 v0.6.0 升版时证据，本批未重跑全量，推送门禁须复跑）。Git 标签 v0.7.0 待推送批次打。
- 如实边界：入参校验为 Schema-lite（required/type/additionalProperties），完整 JSON Schema 后续借 jsonschema；注册表为进程内种子，第三方工具登记审核走插件/连接器注册表；同期未发布能力仍在未发布段，逐版升版不冒充发布。

## v0.6.0 — 2026-12-28
- 身份与权限：雇主/团队/成员与角色能力矩阵（owner/admin/member/viewer，未列动作默认拒绝，`governance/identity.py`）、对象级归属校验（跨团队与不存在同码防 IDOR）、能力授予有效期 TTL 与幂等撤销（永不授权工具在授予层拦截）；雇佣/任务携带 `employer_id`，审批裁决/绩效/计费/审计全端点雇主归属校验，跨雇主与不存在同返 404；可选 API Key 常量时间比较（`hmac.compare_digest`）。依据圆桌 RT-03 与 2026-12-26/28 并行批次；全量后端 **373 passed**（2026-12-28，1 个既有 Starlette 警告）。Git 标签 v0.6.0 待推送批次打。
- 如实边界：`employer_id` 未传时兼容旧调用（强制隔离在优化池 v2.5.0）；登录认证未自研，后续借成熟实现；身份存储为进程内薄层。同期未发布能力（工具注册表/内核深化/前端/评测/连接器/平台/模型格式等）仍在未发布段，逐版升版不冒充发布。

## v0.5.0 — 2026-12-28
- 数据地基：SQLite WAL 存储层（store.py，迁移/对账/回滚 STAFFOS_STORE=json）、状态写失败显式抛错不吞、损坏不静默清零、记账失败冲正+幂等键。依据圆桌 RT-04 与并行批次实测；全量 274 passed。Git 标签 v0.5.0 待推送批次打。
- 同期未发布能力（身份/注册表/内核深化/评测/可观测/协作/模板/计费/部署/开放API/总收口等）仍在未发布段，逐版升版不冒充发布。

## v0.4.0 — 2026-12-25
- 手搓 Agent 内核 kernel.py（上下文工程/压缩/记忆隔离/主循环，OpenSpec: staffos-agent-kernel；依据内核调研与雇主定版）+ 选型 ADR-0006/0007。测试 45 passed。
- Qoder 优化批次 5 项（按页取数/防重复/索引/审批版本/证据校验）。测试 41 passed。
- 单机优化（OpenSpec: `staffos-qoder-optimization`；审查 P01/P03/P05/S06/S07）：工作台按页加载和防重，绩效按员工索引；编辑草稿须重新批准，决定调用方必须带 `approval_version`；客服仅采纳可核验的政策证据。后端 41 passed，客服检索金标 20/20；Chromium 实测市场首次 1 次读取、返回 0 次；服务重启后新版可站内交付、旧版冲突，外发下游调用 0 次。
- 七岗全部开放 + 治理加固 + 培训升级/计费台账（OpenSpec: staffos-remaining-roles / staffos-governance-hardening / staffos-training-billing；依据雇主「全部都开发完」与 Qoder 审查高优先级条目）。测试 15 passed。
- 销售助理 + Vibe coding 全套规则 + CI（OpenSpec: staffos-sales-assistant）。测试 11 passed。
- v1.1 检索同义词扩展（考试 19/20→20/20）+ LLM 草拟适配降级（OpenSpec: staffos-v1-1-llm-and-retrieval）。测试 8 passed。
- v1 客服员工闭环（考试 19/20）。测试 6 passed。
- 仓库创建、蓝图与 prep.html 前期准备。

- Web端：计划确认卡位置修复紧跟输入，KPI口径优化。
