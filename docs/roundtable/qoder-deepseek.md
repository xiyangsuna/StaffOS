环境限制说明：本会话无审批界面，`Write`/`Edit`/`Bash` 等写操作被自动拒绝（`Read`/`Glob`/`Grep` 只读可用），我无法把文件落到 `docs/roundtable/qoder-deepseek.md`。下面是**完整报告内容**，可直接保存为该文件（我只做了通读与核验，未改动任何仓库文件，未推送）。

---

# 圆桌席位【DeepSeek-V4-Pro 架构+安全】评审报告

> 范围：`backend/app/` 全部模块 + AGENTS.md §5/§6.5/§7、technical-design.md、adr/。
> 方法：逐文件通读，证据标注 `文件:行`；与既有 architect 席位交叉核验，只保留独立证据不照抄结论。
> 结论先行：**治理叙事（网关唯一入口 + 永不授权 + 零下游可实测）是真亮点且落地七成；但系统本质是「单进程内存 STATE + 每次全量双写 + 关键词路由 + 事件文案内核」。六个维度里：身份隔离、记账原子、状态一致性、内核真实性、并发扩展均含 P0；SSRF 在 LLM 出站是标杆、在 webhook 库层是潜在洞。**

## 一、身份隔离

### ID-1 主链路无主体认证：可选单值 API Key + 非常量时间比较
- **问题**：唯一防线是环境变量 `STAFFOS_API_KEY`，未设置时任何请求免鉴权；比较用 `!=`（非常量时间）；Key 为全局单值，无法区分「谁」做了操作，审计无法归因主体。
- **证据**：`main.py:47-53`。
- **严重度**：P0。
- **改进**：① 认证借成熟实现（OIDC/飞书钉钉 SSO）；② 比较改 `hmac.compare_digest`；③ 解析 principal 挂 request.state，审计统一记 `actor`。
- **工作量**：1–2 人日（先 ②③ 止血），SSO 另计 3–5 人日。

### ID-2 全链路 IDOR：实体无归属键，路径参数即权限
- **问题**：`employees/tasks/approvals` 无 `employer_id/team_id`；`GET /api/employees`、`GET /api/audit` 全量返回；`PUT /employees/{id}/grants`、`POST /employees/{id}/exam|train|upgrade`、`POST /approvals/{id}/decide`、`GET /employees/{id}/performance` 凭路径 id 直操作无归属校验；`decide` 的 `decided_by` 硬编码 `"employer"`（假主体）。
- **证据**：`main.py:282-284,600-602,517-528`、`approvals.py:54`、`store.py:29-59`。
- **严重度**：P0。
- **改进**：STATE 实体加 `team_id`（先写列+兼容读）；读写经 `identity.require_object`；`decided_by` 从 principal 注入；`/api/modules` 的 wired 拆为 `library/endpoint/main_path` 三档。
- **工作量**：3–5 人日。

### ID-3 IdentityStore 实现完整但零接线，/api/ext 无鉴权归属
- **问题**：RBAC/对象级权限/grant TTL 全套实现，主链路从未调用；`wiring.py:20` 只实例化，唯一端点 `/api/ext/identity/employer` 任意建雇主团队，无登录无成员绑定。
- **证据**：`identity.py:80-190`（`require/require_object/active_tools` 仅模块内自调）、`wiring.py:17-46`。
- **严重度**：P1。
- **改进**：接到主链路请求前置（主体→`require_object`→网关）；或明确降级声明为库级实现。
- **工作量**：2–3 人日（接线）+ 0.5 人日（诚实标注）。

### ID-4 开放 API Key 与主 Key 双体系，/v2 路由根本不存在
- **问题**：`ApiKeyStore`（哈希+scope+限流，设计合格）与主链路单值 Key 两套；`OpenApiClient` 默认 `base_url="https://api.staffos.example"` 是占位，服务端无 `/v2/*` 路由、无 Key 中间件；`main.py:622` 却标 `open_api wired: True`。
- **证据**：`open_api.py:99-213,564-598`、`main.py:622`。
- **严重度**：P2（虚报）。
- **改进**：wired 标 `library`；真开放则挂路由+Key 中间件+scope 映射（合并 ID-2）。
- **工作量**：0.5 人日（标注）/ 3–5 人日（真开放）。

## 二、状态一致性

### SC-1 双写 JSON+SQLite「失败吞掉」，审批路径只写 JSON，双写必分叉
- **问题**：`save()` 先写 JSON，再 `Store(...).save_state(STATE)`，后者异常 `except Exception: pass` 静默吞掉，无对账告警；`decide` 只 `write_snapshot` + `STATE.update`，完全不写 SQLite。
- **证据**：`main.py:113-119,517-528`、`store.py:317-327`。
- **严重度**：P0。
- **改进**：SQLite 唯一事实源 + 增量 upsert；写失败显式 503；decide 也走 save()；过渡期加 seq/行数对账与启动校验。
- **工作量**：2–4 人日。

### SC-2 主链路绕过 store 损坏保护：启动静默清零 + 回滚开关是死代码
- **问题**：`main.load_state()` 直接 `json.loads`，损坏时 `except: pass` 返回 `fresh_state()`——静默数据清零，与 store.py 自述「损坏报错保留现场，禁止静默清零」自相矛盾；`open_store()/STAFFOS_STORE` 主链路从不调用（grep 确认），环境变量形同虚设。
- **证据**：`main.py:103-109`、`store.py:106-118,402-424,449-461`。
- **严重度**：P0。
- **改进**：主链路改走 `open_store()`；损坏保留现场拒绝启动；删除或接入死代码。
- **工作量**：1–2 人日。

### SC-3 LLM 审计事件只落 JSON 不落 SQLite
- **问题**：`record_model_event` 只 `write_snapshot` 写 JSON，从不写 Store；SQLite 的 audit 表永久缺 `llm_attempt/llm_result/llm_denied`，两条路径审计不一致。
- **证据**：`state_support.py:86-112`、`store.py:317-327`。
- **严重度**：P0（审计不可信）。
- **改进**：model 事件走同一 save() 或明确 SQLite 非事实源，二选一。
- **工作量**：0.5–1 人日。

### SC-4 save() 每次 new 一个 Store 实例，实例级锁形同虚设；多实例全表 DELETE+INSERT 互相覆盖
- **问题**：`save()` 每次 `with Store(...)` 新建连接，`Store._lock` 是实例级 RLock 跨实例零互斥；`save_state` 全表 `DELETE`+重插。多线程/多 worker/多副本时后写者以其内存态覆盖先写者——任何多进程部署即丢数据；且每次工具调用做 O(全部实体) 序列化+fsync+全表重写。
- **证据**：`main.py:116`、`store.py:134-135,317-327`。
- **严重度**：P0。
- **改进**：进程内单例 Store（一个连接+锁）；增量 upsert；明确单容器单 worker 上限写进 deployment。
- **工作量**：与 SC-1 合并 3–5 人日。

### SC-5 EmployeeHistory 按对象身份缓存，decide 换入新 dict 后仅回填单个 task
- **问题**：缓存判定 `_history.state is not state`；`decide` 里 `STATE.update(snapshot)` 原地换入新 tasks 映射后，只有被决定的 task 被 `record_task` 回填，其余明细依赖后续重建。
- **证据**：`state_support.py:64-69`、`main.py:526-527`。
- **严重度**：P2。
- **改进**：缓存显式失效（版本计数）或每次从 STATE 重建索引。
- **工作量**：0.5 人日。

## 三、记账原子

### AC-1 网关先扣费后执行、无补偿、无幂等，downstream_calls 在 fn 前自增
- **问题**：`gateway_call` 锁内先写 ledger、`downstream_calls += 1`、记 credit、audit，然后出锁执行 `fn()`；fn 抛错/进程崩溃已扣预算、已记「下游调用」，无冲正；失败路径下游指标失真，绩效/计费不可信。
- **证据**：`main.py:162-213`（`202-206` 先记账，`207-211` 后执行）。
- **严重度**：P0。
- **改进**：预留-结算两段式（reserve→commit/release）；失败写冲正条目；`downstream_calls` 只在 fn 成功后自增。
- **工作量**：2–3 人日。

### AC-2 派活/工具调用无幂等键，双击重试即双任务双扣费；BillingEngine 幂等设计未接主链路
- **问题**：`create_task` 服务端生成 task_id，客户端重试 → 两任务两笔扣费；`billing_engine.record_usage` 的 `idempotency_key`/`QuotaExceeded` 设计完整但主链路零调用（grep 确认），等于白设计。
- **证据**：`main.py:375-515`、`billing_engine.py:174-215`。
- **严重度**：P0。
- **改进**：任务/工具调用带幂等键落唯一索引；BillingEngine 接网关或合并双账本，额度预检在扣费前。
- **工作量**：1–2 人日（幂等键）+ 2–3 人日（接引擎）。

### AC-3 上岗考试与 tools/try 走真实网关：实扣预算、污染台账与下游计数
- **问题**：考试逐题经 `partial(gateway_call, emp)` 执行（20 题=20 记账+20 downstream+20 credits，撞 50/天预算）；`/api/tools/try` 未被拦截就真扣 1 credit 且 downstream+1。自测/考试非真实下游调用却按真实调用计费。
- **证据**：`main.py:345,530-538`。
- **严重度**：P1。
- **改进**：考试/自测走「影子调用」（校验全跑、不落 ledger 不增 downstream），或单列 `exam_attempt` 科目。
- **工作量**：0.5–1 人日。

### AC-4 日预算按服务器本地时区，与 LLM 计量 UTC 口径不一致
- **问题**：网关日预算 `date.today()`（本地时区），LLM 计量 `datetime.now(UTC)`，跨时区部署日界错位。
- **证据**：`main.py:195,198` vs `state_support.py:90`。
- **严重度**：P1。
- **改进**：全仓 UTC 存储，按雇主时区算日界。
- **工作量**：0.5 人日。

### AC-5 双账本无对账：STATE.ledger（0.1 元/credit）vs BillingEngine（套餐分）
- **问题**：`billing_rows` 按 `credits*0.1` 估金额，BillingEngine 另有一套套餐分定价与额度，无对账无唯一事实源。
- **证据**：`state_support.py:72-83`、`billing_engine.py:61-68`、`wiring.py:24,85-87`。
- **严重度**：P2。
- **改进**：合并一本账（BillingEngine 持有，ledger 为明细来源）。
- **工作量**：2–3 人日（随 AC-2）。

### AC-6 performance 的 downstream_calls 是全局计数却按员工返回
- **问题**：绩效页返回的 `downstream_calls` 取全局 `STATE["downstream_calls"]`，员工 A 看到全店总数。
- **证据**：`main.py:556`。
- **严重度**：P2。
- **改进**：按员工聚合（ledger 有 employee 字段）或标注为全局指标。
- **工作量**：0.5 人日。

## 四、内核真实性

### KR-1 AgentKernel.run 不调模型、无循环；组装的上下文只拿去数段数
- **问题**：`run()` 只「组装上下文→调一次 execute 回调→拼五条模板文案→写一条记忆」；`assemble()` 结果从未喂模型（`main.py` 只 `len(_ctx.assemble())` 写 plan 文案）；无工具选择、无多步规划、无反思重规划。
- **证据**：`kernel.py:89-131`、`main.py:401-405`。
- **严重度**：P0。
- **改进**：二选一——① 真做最小循环（模型结构化提议工具→网关校验→观察回填→反思→终止，≤3 步每步经网关）；② 改名「执行编排器」如实标注。推荐 ① 最小版。
- **工作量**：① 5–8 人日；② 0.5 人日。

### KR-2 「意图识别」=关键词 if/elif 路由；事件流是文案不是推理
- **问题**：意图分发是一长串关键词链；事件流「意图识别/手搓内核/反思核查」是预置字符串；越权拦截靠「退款+直接/马上/立刻」共现，「帮我把钱退回去」不触发拦截路径，「退款多久到账」被误判转人工。
- **证据**：`main.py:376-501,400-405,465-475`。
- **严重度**：P0（叙事夸大）+ 局部误判。
- **改进**：降级为「高风险话术提示+白名单兜底」；真意图由模型结构化分类+置信度，低置信转人工；词表只作信号并记录命中率。
- **工作量**：1–3 人日。

### KR-3 kernel_deep（防投毒/压缩质检/选工具）零主链路调用，却标 wired: True
- **问题**：`GuardedMemoryStore/check_compaction/select_tools` 全是库级函数，主链路零 import 零调用；`KERNEL.memory` 用的是无防投毒的 `MemoryStore`。
- **证据**：`main.py:611`（wired: True）、`kernel_deep.py:90-351`、`main.py:29`。
- **严重度**：P1（虚报）。
- **改进**：接 `GuardedMemoryStore` 到主链路，或 wired 标 library。
- **工作量**：0.5 人日（标注）/ 1–2 人日（接线）。

### KR-4 ContextWindow.compact 30 字截断丢关键事实，safe_compact 未接线
- **问题**：主链路 compact 每轮截 30 字（丢金额/编号/引文）；`safe_compact`（抽关键事实附回+自检）已写好未接线。
- **证据**：`kernel.py:34-40` vs `kernel_deep.py:231-251`。
- **严重度**：P1。
- **改进**：主链路改调 `safe_compact` 或提高截断上限并附关键事实。
- **工作量**：0.5 人日。

### KR-5 MemoryStore 无锁、无持久化、无上限；KERNEL_ADAPTERS 全为 planned，降级是文案
- **问题**：重启即丢、只增不减、无锁；`select_kernel` 对任何外部内核都返回 self 内核+「已降级」字样，且主链路从不调用它。
- **证据**：`kernel.py:59-72,122-140`。
- **严重度**：P2。
- **改进**：记忆落库+容量上限；适配器先定义 Protocol+契约测试再谈接外部。
- **工作量**：1–2 人日。

### KR-6 LLM「草拟」实为抽取式存在性校验，换真实文档即大面积 partial
- **问题**：LLM 路径要求模型输出 citation_id 与 quote 与政策原文**完全一致**，否则回退检索式；最终措辞永远取服务端 fallback。这是「模型确认引用」而非「模型草拟」，真实（改写/分段）文档即全 partial。
- **证据**：`llm.py:97-170`。
- **严重度**：P2（诚实性）。
- **改进**：措辞统一为「检索为主、LLM 确认引用」；或做真草拟（证据隔离+结构化分隔）配注入金标。
- **工作量**：0.5 人日（改口径）/ 2–4 人日（真草拟）。

## 五、SSRF

### SS-1 Webhook 注册只校验 scheme，未拦私网 IP/云元数据；urllib 默认跟随重定向可跳内网
- **问题**：`register()` 仅要求 https（localhost/127.0.0.1 例外允许 http）；不解析目标 IP，不拦 `169.254.169.254`、私网段、`::1`/`0.0.0.0`；`_urllib_transport` 用 `urllib.request.urlopen` **默认跟随重定向**，攻击者注册 `https://attacker.com` 302 跳到云元数据/内网服务；DNS rebinding 无防护。当前 WebhookHub 仅实例化无路由调用，属库层潜在洞，接线即暴露。
- **证据**：`open_api.py:431-436,362-368`、`wiring.py:28`。
- **严重度**：P1（未接线降 P1；接线后 P0）。
- **改进**：投递前解析 hostname→IP 拒绝私网/环回/链路本地/元数据段；transport 禁重定向；localhost 例外收紧加 IP 白名单。
- **工作量**：1–2 人日。

### SS-2 Webhook 同步投递阻塞请求线程，退避重试挂在调用方
- **问题**：`emit()` 在请求线程对每端点同步 `_attempt`（各 5s 超时），N 端点最长 5N 秒阻塞；退避（30–240s）由 `process_due` 驱动但无 worker 调度，重试机制无宿主。
- **证据**：`open_api.py:463-481,519-533`。
- **严重度**：P1（DoS 面）。
- **改进**：投递入后台队列+worker（死信设计已有，补 worker）；emit 立即返回状态。
- **工作量**：1–2 人日。

### SS-3 出站治理不统一：LLM egress 是标杆，webhook 是反面
- **问题**：`llm_egress` 有域名白名单/https 强制/`follow_redirects=False`/`trust_env=False`/Cookie 隔离/字节上限/预算预留；webhook 几乎全无。未来集成（RAGFlow/OCR）若不同款治理又开新面。
- **证据**：`llm_egress.py:51-79,167-172`（正面） vs `open_api.py:362-368,431-436`（缺口）。
- **严重度**：P1。
- **改进**：抽统一 `OutboundGuard`（scheme/IP/redirect/size/timeout）给 webhook 与未来集成共用。
- **工作量**：2–3 人日。

## 六、并发扩展

### CC-1 单进程全局 STATE + 全局 RLock：水平扩展为零，exam 全程持锁
- **问题**：`STATE/KERNEL/wiring` 全为进程级单例，`state_lock` 进程内 RLock；`exam` 把整场金标考试包在锁里；uvicorn 多 worker/多副本即状态分叉（见 SC-4）。
- **证据**：`state_support.py:11`、`main.py:111,330-374`、`wiring.py:17-27`。
- **严重度**：P0。
- **改进**：状态外置 SQLite/PG+行级事务；考试在快照副本判卷、结果原子提交；deployment 明确单机上限。
- **工作量**：与 SC-1/SC-4 合并 4–6 人日。

### CC-2 每次 save 全量序列化+fsync+全表重写，一次 gateway 可触发多次 save
- **问题**：`gateway_call` 各拒绝分支各自 `save()`，末尾 finally 再 `save()`；每次 save 是 O(全部实体) JSON dump+fsync+SQLite 五表 DELETE+INSERT，负载稍高即雪崩。
- **证据**：`main.py:167,178,184,188,192,200,211,113-119`、`store.py:317-327`。
- **严重度**：P0（性能）。
- **改进**：增量写+合并 save（拒绝路径只记审计、出锁统一 save）。
- **工作量**：含于 SC-1。

### CC-3 审计/台账无界增长，全量快照随数据线性恶化
- **问题**：`audit/ledger` 只增不减，每次 save 全量重写，无冷热分层/归档/上限（对比 `TraceRecorder` 有界 deque+丢弃计数，是自家可借鉴反例）。
- **证据**：`state_support.py:74-83`、`observability.py:182-197`。
- **严重度**：P1。
- **改进**：审计/台账分页落库+定期归档；快照只写变更。
- **工作量**：1–2 人日。

### CC-4 锁粒度不一致：三个共享结构无锁，协作线程池无超时
- **问题**：`IdentityStore`/`MemoryStore`/`GuardedMemoryStore` 无锁，与 store/registry/billing 的 RLock 风格不一致；`collaboration` 的 `ThreadPoolExecutor` 无 per-item 超时/取消，慢 executor 拖死整波（`pool.map`）。
- **证据**：`identity.py:83-88`、`kernel.py:62-72`、`kernel_deep.py:101-129`、`collaboration.py:415-422`。
- **严重度**：P1。
- **改进**：统一并发模型说明；协作加 `concurrent.futures` 超时与取消。
- **工作量**：1 人日。

### CC-5 模块群全为进程内 dict 单例：重启清零、互相孤岛、无 DI/配置层
- **问题**：identity/market/billing/scheduler/keys/reviews/webhooks/collab_audit 全是内存 dict，重启清零，靠 wiring 硬编码单例，无 DI/配置层。
- **证据**：`wiring.py:17-27`、各模块 `__init__`。
- **严重度**：P2。
- **改进**：统一仓储接口落 SQLite；主链路事件发领域事件供计费/协作/可观测订阅。
- **工作量**：5–10 人日（分批）。

---

## 做得对的（保留并放大）
1. 网关唯一入口+永不授权三层强制+越权零下游可实测（`main.py:162-213`、`/api/tools/try`、`tool_registry.py:19-22`、`job_catalog.py:18`）。
2. LLM 出站治理接近生产级（`llm_egress.py:51-183`）。
3. 审批绑定草稿版本+内容摘要+并发 409（`approvals.py:33-45`）——真幂等。
4. BillingEngine 幂等键/超额原子拦截/冲正设计正确，只差接线（`billing_engine.py:188-215,295-308`）。
5. 诚实标注文化（未连接/示例/partial 不编造）贯穿 integrations/billing/observability。
6. 密钥卫生与脱敏：Key 只存哈希、`compare_digest`（open_api）、审计/导出脱敏（observability/replay）。
7. 迁移备份永不删除+计数校验（`store.py:234-264`）——意识在线，可惜主链路没走它。

## 优先级排序：先做四件事
1. **SC-1 + SC-4 + CC-1/CC-2 状态与记账收口**（SQLite 唯一事实源+增量写+单例连接+失败显式）——一切一致性与扩展问题的根。
2. **AC-1 + AC-2 记账两段式+幂等键**（含 AC-3 考试/自测不实扣）——计费与审计可信度。
3. **ID-1 + ID-2 身份进主链路**（主体+team_id+对象级权限+常量时间比较）——多租户与客户数据门票。
4. **KR-1/KR-2/KR-3 内核诚实化**（真循环最小版或改名 + wired 三档标注）——叙事可信度，面试深挖不翻车。

SSRF（SS-1/SS-2）在 webhook 接线前是 P1，接线时必须与第 1 条同批落地；否则开放平台一上线即内网探测面。

---

需要我把这段内容以其他方式落盘（例如你授予写权限后我再执行 `Write`），或先按你的意见调整某几个问题的定级/口径，请告诉我。
