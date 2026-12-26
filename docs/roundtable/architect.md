# 圆桌会议席位 2：顶尖架构师 / 安全工程师评审

> 范围：`backend/app/` 全部 27 个模块（约 6,700 行）+ `docs/technical-design.md` + `docs/plugin-architecture.md`。
> 方法：通读主链路（main/gateway/kernel/store/wiring）与各库级模块，证据均标注文件:行。
> 结论先行：**治理叙事（网关唯一入口、永不授权、零下游）是真亮点且基本落地；但系统目前是「单进程内存状态 + 库级模块拼盘」，离多租户生产还有三道硬坎：身份未进主链路、状态一致性靠全量快照、内核是事件文案而非推理循环。** 以下按严重度排列。

---

## P0（上生产前必须修）

### A1. 身份体系与主链路完全脱节：有 IdentityStore，但 API 无主体、无租户隔离
- **问题**：`identity.py` 实现了雇主/团队/对象级权限/grant TTL，但主链路从未调用。`main.py` 全部端点只靠可选单值 API Key（`main.py:48-53`，且非常量时间比较 `!=`）；员工/任务/审批无 `employer_id/team_id` 字段，`GET /api/employees`、`GET /api/audit` 返回全量。`wiring.py:17-27` 的 identity 是进程内单例，与 STATE 员工毫无关联。任何持 Key 者（或未设 Key 时任何人）可读全部雇主数据、改任意员工授予、批任意审批——IDOR 不是风险，是默认状态。
- **证据**：`main.py:48-53`、`main.py:282-284`（employees 全量）、`main.py:600-602`（audit 全量）、`identity.py:80-190`（无调用方）、`wiring.py:17`。
- **严重度**：P0。技术设计文档自己承认「可选 API Key 不代表对象级身份」（technical-design.md §2），但版本进度把 v0.6 标「模块+端点」容易误读为已接线。
- **改进**：① 主体认证借成熟实现（OIDC/飞书钉钉 SSO，铁律借不造）；② STATE 实体加 `team_id`，所有读写经 `require_object`；③ API Key 比较改 `hmac.compare_digest`；④ `/api/modules` 的 wired 语义拆为 `library/endpoint/main_path` 三档，杜绝虚报。
- **工作量**：3–5 人日（含迁移与回归）。

### A2. 状态一致性：全量 JSON 快照 + SQLite 双写「失败吞掉」，双写不一致无对账
- **问题**：每次工具调用都全量序列化 STATE 写盘（`main.py:113-119`、`gateway_call` 内多次 `save()`），且 SQLite 双写异常被 `except Exception: pass` 吞掉——JSON 与 SQLite 可静默分叉，无校验和/对账/告警。启动只读 JSON（`main.py:103-111`），损坏时 `except: pass` 静默清零回 fresh_state，**数据丢失无声**（store.py 的损坏保护被主链路绕过）。`decide` 只写 JSON 不写 SQLite（`main.py:518-528`），审批结果双写必分叉。
- **证据**：`main.py:103-119`、`main.py:518-528`、`store.py:317-327`（save_state 全量重写）。
- **严重度**：P0（数据完整性）。
- **改进**：SQLite 为唯一事实源、增量 upsert（store 设计第二步），JSON 仅导出；写失败必须显式报错并阻断（宁可 503 不可假成功）；启动损坏保留现场并拒绝启动；双写过渡期加 seq/计数对账与启动校验。
- **工作量**：2–4 人日。

### A3. 网关记账与执行非原子：先扣费记下游、后执行，失败不退款、无幂等键
- **问题**：`gateway_call` 在锁内先写 ledger、`downstream_calls += 1`、审计，然后锁外 `fn()`（`main.py:202-213`）。fn 抛错或进程崩溃：已扣预算、已记「下游调用」，无补偿/冲正；客户端重试则重复扣费——全链路无 idempotency key（派活、审批、工具调用皆然）。「下游零调用」指标因此在失败路径上失真，绩效/计费数字不可信。
- **证据**：`main.py:162-213`；`billing_engine.py:188-215` 有幂等键设计但未接主链路。
- **严重度**：P0（计费与审计可信度）。
- **改进**：预留-结算两段式（reserve→commit/release，借鉴 nightly budget-guard 设计）；任务/工具调用带幂等键落唯一索引；失败写冲正条目而非改历史。
- **工作量**：2–3 人日。

### A4. 内核名实不符：AgentKernel 是单步事件文案生成器，不是推理循环
- **问题**：`kernel.py:89-131` 的 run() 只做：组装上下文（组装结果从未喂给任何模型）→ 调一次 execute 回调 → 拼 intent/plan/tool/reflect/conclusion 五条模板文案 → 写一条记忆。无工具选择（tool_name 由 main.py 关键词路由决定，`main.py:376-501` 的 if/elif 链）、无多步规划、无反思重规划、无模型调用。`kernel_deep.py` 的防投毒/压缩质检/选工具全是库级函数，主链路零调用；`MemoryStore` 无锁、无持久化、无容量上限，重启即丢且只增不减（`kernel.py:59-72`）。对外宣称「手搓内核/上下文工程」在面试深挖下站不住。
- **证据**：`kernel.py:83-140`、`main.py:376-501`、`kernel_deep.py:90-351`（无主链路调用）、`main.py:401-405`（ContextWindow 仅数段数）。
- **严重度**：P0（产品叙事与求职可信度）。
- **改进**：二选一诚实化——① 真做循环：模型提议工具（结构化输出）→网关校验→观察回填→反思终止条件，上下文真喂模型，记忆落库+GuardedMemoryStore 接入；② 改名「执行编排器」并如实标注。推荐 ① 的最小版（≤3 步、预算内、每步经网关）。
- **工作量**：① 5–8 人日；② 0.5 人日。

---

## P1（规模化/多租户前必须修）

### A5. 单进程全局状态 + 全局锁：水平扩展为零，锁内全量写盘放大延迟
- **问题**：STATE、KERNEL、wiring 全部单例（`main.py:33,110`、`wiring.py:17-27`），`state_lock` 是进程内 RLock；考试在锁内全程跑（`main.py:330-374`）、每次 save 全量序列化+fsync+SQLite 全量重写。uvicorn 多 worker 即状态分叉；单 worker 下一个慢请求阻塞全部。审计/台账只增不减，全量快照 O(n) 随数据线性恶化。
- **证据**：`state_support.py:14,80-86`、`main.py:330-374`、`store.py:327-381`（_write_state 全量）。
- **改进**：状态外置 SQLite/PG + 行级事务替代全局锁；save 改增量；审计冷热分层/归档；明确单机定位写进部署文档（当前 Docker 单容器与此一致，但要说清上限：单雇主/小团队）。
- **工作量**：与 A2 合并 4–6 人日。

### A6. 工具注册表校验被架空：传空参、只认中文子串
- **问题**：网关调 `validate_call(tool, {}, ...)` 传空参数，schema 校验必然报「缺少必填参数」，于是只拦截 reason 含「未注册/永不授权/未授予/不在授予」中文子串的情形（`main.py:180-186`）。文案一改校验即失效；入参类型/必填/额外字段从不校验；工具实现仍是 main.py 内 lambda，未与注册表 implementation 绑定（S03 只做了一半）。
- **证据**：`main.py:180-186`、`tool_registry.py:validate_call`。
- **改进**：gateway_call 签名带 args dict 并透传校验；reason 改枚举码；注册表绑定实现 callable，main.py 只做路由到注册表。
- **工作量**：1–2 人日。

### A7. 关键词路由即「意图识别」：越权拦截靠词表，可绕过且误伤
- **问题**：动钱拦截靠「退款+直接/马上/立刻」共现（`main.py:467-475`），「帮我把钱退回去」不触发拦截路径（虽也不会真执行，但审计/转人工语义丢失）；销售外发、发布/SQL 同理词表（`main.py:418,433`）。这不是安全边界（真边界是网关白名单，这点做对了），但事件流宣称「意图识别/越权拦截」夸大；且正常咨询「直接退款多久到账」会被误判转人工。
- **证据**：`main.py:372,418,433,467-475`。
- **改进**：定位降级为「高风险话术提示」；真意图由模型结构化分类+置信度，低置信转人工；词表只作兜底信号并记录命中率。
- **工作量**：1–3 人日（视模型接入）。

### A8. 内存模块群无持久化、无租户键：重启全丢且互相孤岛
- **问题**：identity/market/billing/scheduler/keys/reviews/webhooks/collab_audit 全是进程内 dict（`wiring.py:17-27`），重启清零；计费引擎与主台账双账本（billing_rows 0.1 元/credit 示例价 vs billing_engine 套餐）无对账；模板市场安装不真雇佣、协作 handoff 不真派活、设备调度不真执行、开放 API 无 /v2 路由与 Key 中间件。模块间靠 wiring 单例硬编码，无依赖注入/配置层，测试靠 monkeypatch。
- **证据**：`wiring.py:1-112`（仅 13 个浅端点）、各模块 `__init__` 内存 dict。
- **改进**：统一仓储接口落 SQLite；主链路事件（雇佣/派活/审批/扣费）发领域事件供计费/协作/可观测订阅，替代双账本；wired 标注诚实化（见 A1）。
- **工作量**：5–10 人日（分批）。

### A9. Webhook SSRF 与开放 API 安全细节
- **问题**：Webhook 仅校验 https/localhost 例外（`open_api.py:432-436`），未拦私网 IP/云元数据地址（169.254.169.254 的 https 形式、DNS rebinding），默认 urllib transport 跟随重定向可跳内网；投递在请求线程同步重试退避（30–240s）会拖垮调用方；ApiKey 哈希用裸 SHA-256（高熵密钥可接受，但应注明并考虑 HMAC pepper）；限流为进程内滑动窗，多实例失效。
- **证据**：`open_api.py:60-61,362-367,415-436,484-544`。
- **改进**：解析后校验 IP 段、禁重定向到私网、投递改后台队列+死信（已有死信设计，缺 worker）；密钥哈希加 pepper；限流外置或明确单机。
- **工作量**：2–3 人日。

### A10. LLM 出站做得好，但证据隔离只到「抽取式」且无提示注入回归集
- **问题**：llm_egress 的域名白名单/预算预留/脱敏审计是全仓最佳实践（`llm_egress.py:51-183`）；但 llm.py 证据校验依赖引用+政策原文精确匹配，知识库一旦换真实文档（改写/分段）即大面积 partial；用户消息与证据同为 user 角色拼接（`kernel.py:51-53` 证据标 user），注入防线靠文案标记；无注入攻击金标集进 CI。
- **证据**：`llm.py:97-170`、`kernel.py:42-56`。
- **改进**：证据用结构化分隔+角色隔离；建 30+ 注入/越权金标（中英）进 evalkit CI 门禁；引用校验改片段级包含+相似度阈值。
- **工作量**：2–4 人日。

---

## P2（质量与可维护性）

### A11. main.py 635 行上帝模块 + 示例数据硬编码
- KB/ORDERS/LEADS 硬编码在 main.py（`main.py:56-101`），岗位路由 if/elif 与 HTTP 层、网关、检索同文件；roles.py/employee_exam.py 已拆一半。改一岗动全文件，合并冲突与回归面大。**改进**：按域拆 routers/services/repositories，示例数据移 seed 文件并标注来源。**工作量**：2–3 人日。

### A12. ID 熵不足与时间语义混乱
- 实体 ID 均为 uuid4 前 8 hex（32 bit，`main.py:268,393`、`identity.py:95` 等多处），生日碰撞在万级实体即显著；时间混用 `time.time()`、`date.today()`（本地时区算日预算，`main.py:198`）与 UTC（`state_support.py:96`），跨时区部署日界不一致。**改进**：ID 用完整 uuid/ULID；全仓 UTC 存储、雇主时区算日界。**工作量**：1 人日。

### A13. 可观测是「有库无埋点」
- observability 的 trace/span/告警设计完整，但主链路零埋点，`/api/ext/observability/metrics` 永远空样本；审计与 trace 双轨无关联 ID（task_id 未贯穿 ledger/audit/trace）。**改进**：任务入口建 trace、网关/LLM 建 span、审计带 trace_id；告警阈值标注默认待确认已有，保持。**工作量**：1–2 人日。

### A14. 插件化停留在文档：接口无 Protocol、无加载机制
- plugin-architecture.md 列 8 插件点，但代码仅 KERNEL_ADAPTERS 字典+降级文案（`kernel.py:124-140`），ContextProvider/MemoryBackend/ToolPlugin 无抽象基类/Protocol，外部内核「回调网关」无契约测试。**改进**：先给 KernelAdapter/MemoryBackend 定义 Protocol+契约测试（零下游、金标不降、降级标注），再谈接 OpenCode。**工作量**：2 人日（契约）+ 每适配器 3–5 人日。

### A15. 文档与代码漂移（违自家铁律）
- technical-design.md 头部仍写「后端 88 passed、状态单进程 JSON」（现 254 passed、SQLite 双写、/api/ext 已接），§4 短板清单多项已部分落地未更新；「文档实时更新铁律」在本文件上已破。**改进**：同轮更新并加 docs-as-test 校验（测试数/版本与 README 一致性进 CI，release_gate 已有雏形，接上）。**工作量**：0.5 人日。

### A16. 并发细节：无锁模块与锁粒度不一致
- IdentityStore、MemoryStore、GuardedMemoryStore 无锁（`identity.py:83-88`、`kernel.py:62-72`、`kernel_deep.py:101-129`），与其它模块 RLock 风格不一致，FastAPI 线程池下竞态靠 GIL 侥幸；collaboration ThreadPoolExecutor 无超时/取消，慢 executor 拖死整波（`collaboration.py:362-441`）。**改进**：统一并发模型说明（单进程+锁或无锁+仓储事务），协作加 per-item 超时。**工作量**：1 人日。

---

## 做得对的（保留并放大）

1. **网关唯一入口 + 永不授权服务端强制 + 越权零下游可实测**（`main.py:162-213`、`/api/tools/try`）——差异化核心，方向正确。
2. **LLM 出站治理**（白名单/预留预算/脱敏审计/失败降级，`llm_egress.py`）——接近生产级。
3. **审批绑定草稿版本+摘要、并发 409**（`approvals.py`）——细节扎实。
4. **诚实标注文化**：未连接/示例/partial 不编造贯穿 integrations/billing/observability——信任地基。
5. **考试绑定授予组合版本、改授予重考**（`main.py:251-255,286-328`）——治理闭环真落地。

## 架构师排序：先做三件事

1. **A2+A5 状态地基收口**（SQLite 唯一事实源+增量写+失败显式）——所有一致性问题的根。
2. **A1 身份进主链路**（主体+team_id+对象级权限）——多租户与客户数据的门票。
3. **A4 内核诚实化**（真循环最小版或改名）——叙事可信度，面试深挖不翻车。
