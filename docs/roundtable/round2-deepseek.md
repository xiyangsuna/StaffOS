# 圆桌第二轮 · 席位【DeepSeek-V4-Pro 顶尖架构师】· 模块设计改进专题

> 范围：重读 `final-report.md` 八条 P0 + 第一轮 architect/deepseek 原文，通读 backend 主链路（main/store/state_support/identity/billing_engine/kernel/kernel_deep/wiring/llm/llm_egress/observability）与前端事件消费（`frontend/index.html:292-302`）。
> 结论先行：**四个议题不是四件事，是一条因果链——先定「事件协议」这个契约（便宜、纯接口），再让「真内核」把事件流出来，事件流复用同一套状态收口后的仓储与记账。上一轮我（DeepSeek）列的 SC/AC/ID/KR 全部成立，本轮给出「怎么落、按什么顺序落、每一步的取舍与回滚」。**

---

## 议题一：模块边界重划

### 现状（三个病灶）
1. **`main.py` 635 行上帝模块**（已越 AGENTS §7 的 600 行拆线）：HTTP 路由、状态读写、示例数据（KB/ORDERS/LEADS，`main.py:56-101`）、检索（`kb_search:137-157`）、网关（`gateway_call:162-213`）、岗位 if/elif 路由（`main.py:376-501`）、请求模型、全部端点同文件。
2. **`wiring.py` 是「浅端点坟场」**：实例化 13 个单例（`wiring.py:17-30`）但只挂 13 个 `/api/ext` 浅端点，与主链路零数据关联（identity 建了雇主，STATE 里员工却无 team_id）。
3. **库级模块与主链路两套真相**：`store.py` 有完整仓储+损坏保护，`main.py` 却自己 `load_state/save`；`kernel_deep`/`billing_engine`/`observability` 全库级，主链路零调用，却标 `wired: True`。

### 重划方案（分层，按依赖方向单向）

```
backend/app/
  main.py              # 只做装配：open_store→注册 router→lifespan（目标 <150 行）
  api/                 # 薄 HTTP 层：参数校验、主体解析、调 service，无业务
    employees.py  tasks.py  approvals.py  admin.py
  domain/              # 业务核心（无 FastAPI 依赖，纯可测）
    gateway.py         # 能力授予网关（从 main 抽出，唯一工具入口语义不变）
    kernel.py          # 编排循环（议题三重构后）
    job_router.py      # 岗位→工具映射，替代 if/elif 链
    seed.py            # KB/ORDERS/LEADS 示例数据，标注「示例可整体替换」
  store/               # 唯一事实源
    store.py           # SQLite/Json 仓储（现状保留，接口不变）
    repositories.py    # 员工/任务/审批/台账/审计 五类仓储接口（议题二）
  identity/  billing/  ports/(llm_egress, integrations, open_api)  infra/(observability)
```

### 取舍
- **先抽不重构语义**：第一批只搬 `gateway.py` + `seed.py` + `job_router.py` 三个「纯函数/纯数据」块，行为零变化，每搬一步测试全绿再下一步。**不**动端点签名、不动 STATE 结构，避免「重划」与「身份/状态地基」两场战役互相踩脚。
- **分层接口用 Protocol 而非继承**：`repositories.py` 与 `kernel` 的 `MemoryBackend`/`EventSink` 都定 `typing.Protocol`，给「换 PG / 换外部内核」留缝，但不提前实现（防过度设计）。

### 风险
- **回归面大**：635 行里 25 个端点互相引用 `STATE` 全局。缓解：分 3 个 PR，每个只搬一类；`git mv` 保历史。
- **拆出 domain 层后 `state_lock` 归属**：锁必须留在 store/repository 层，domain 不得再持全局锁——这是议题二「状态收口」的同一件事，两题合并做。

---

## 议题二：状态 / 身份 / 记账地基

### 2.1 状态：SQLite 唯一事实源 + 单例连接 + 增量写 + 失败显式

- **方案**：主链路 `load_state` 改走 `open_store()`（删掉 `main.py:103-119` 的自研 load/save），进程内持**一个** `Store` 单例（一个连接+一把实例锁，修 SC-4「每次 save new 一个 Store、锁形同虚设」）；`save_state` 由全表 `DELETE+INSERT`（`store.py:317-327`）改**按主键 upsert**（五表各带 `ON CONFLICT DO UPDATE`）；写失败**抛 503 不吞**（删 `except Exception: pass`）；`decide`（`main.py:518-528`）与 `record_model_event`（`state_support.py:86-112`）都改走同一条 save 通道，堵住「只写 JSON 不写 SQLite」两个分叉点。
- **取舍**：过渡期保留 JSON 导出（`export_json`）作回滚，但 JSON 不再是事实源；启动做 `seq/行数` 对账（`store.py:256-264` 的 `_verify_counts` 已有，启动补一次）。**不做**「增量只写变更实体」的 diff 优化（第二优先，先正确），因为 upsert 已把 O(全表重写) 降到 O(变更行数)。
- **风险**：迁移时已有 `staffos.db` 与 `state.json` 双份、可能已分叉——**先跑对账脚本选一份**（以行数多+seq 大者为准，另一份归档备份），不自动合流。

### 2.2 身份：主体 → team_id → 对象级权限（默认拒绝）

- **方案**（对齐 RT-03 / ID-1/2）：
  1. `STATE` 三实体（employees/tasks/approvals）加 `team_id` 列 + 兼容读（旧数据默认单租户 team）；`store._SCHEMA` 加列。
  2. 请求前置：解析 `principal`（先用 `hmac.compare_digest` 比 `STAFFOS_API_KEY` 止血，再换 OIDC/飞书 SSO），挂 `request.state`；每个 `emp_id/task_id/approval_id` 路径参数先 `identity.require_object(obj_id, actor, action)` 再进业务。
  3. `decided_by` 从 principal 注入（修 `approvals.py:54` 硬编码 `"employer"`）；审计统一记 `actor`。
  4. `/api/modules` 的 `wired` 拆 `library/endpoint/main_path` 三档（诚实标注，堵 ID-4/虚报）。
- **取舍**：`team_id` 首版 nullable + 单租户默认，**不**先上完整 RBAC 前端（那是第三批「价值」）；`require_object` 兜底「不存在与无权同码 404」已有（`identity.py:142-148`），直接复用。
- **风险**：**所有现有端点与 20 个测试文件都要加主体/归属**，是四议题中回归面最大的一块；缓解：单租户默认 team 下旧行为等价，先「接线+默认租户」跑绿，再逐步收窄为强制归属。

### 2.3 记账：预留-结算两段式 + 幂等键 + 失败冲正

- **方案**（对齐 RT-04 / AC-1/2）：
  1. `gateway_call` 改 **reserve→execute→commit/release**：锁内做白名单/预算预检并 `reserve`（占用额度、不落最终 ledger），出锁执行 `fn()`，成功 `commit` 落 ledger + `downstream_calls+1`，失败 `release` 并写**冲正条目**（不改历史、只追加）。
  2. 派活/工具调用带 **`Idempotency-Key`**（POST header 或 body），落唯一索引；重试命中返回原 task_id 与既有结果（`billing_engine.py:188-215` 的 `_by_idempotency` 设计直接接过来）。
  3. 考试/`tools/try` 走**影子调用**（校验全跑、不落 ledger、不增 downstream，AC-3）；日界全仓 UTC + 雇主时区（AC-4）；`downstream_calls` 按员工聚合（AC-6）；BillingEngine 持**一本账**，`STATE.ledger` 降为明细来源（AC-5）。
- **取舍**：两段式引入「reserve 状态」需在 ledger 表加 `state` 列（reserved/committed/released）与超时释放（进程崩溃后的残留 reserve，靠启动时扫描+TTL 释放）。**不**做分布式事务（单机 SQLite + BEGIN IMMEDIATE 足够，PG 迁移时 reserve 走行锁）。
- **风险**：两段式改网关核心路径，是「永不授权/越权零下游」这块真亮点的地基——**必须与金标+网关拦截测试同批**，防止收口把亮点收出回归。

---

## 议题三：内核诚实化路径（不推翻治理，只换「脑子」）

**核心判断**：网关（`gateway_call`）是安全的、正确的，不动；要换的是「谁在提议动作」——从关键词 if/elif 换成模型结构化提议，其余（校验、预算、审批、反思、终止）全部服务端强制。

分四步，每步一个可验收增量：

| 步 | 内容 | 落地 | 门禁 |
|---|---|---|---|
| K0 诚实标注 | `AgentKernel` 改名「编排器」or 保留名但模块注释/`/api/modules` 如实标 `orchestrator`；`kernel_deep` 标 `library` | 0.5 天 | 无行为变化，docs 同步 |
| K1 真上下文进模型 | `ContextWindow.assemble()` 结果**真喂给 LLM**，模型输出**结构化意图分类** `{intent, confidence, tool_proposal}`；低置信转人工 | 1–3 天 | 意图金标集命中率基线落盘 |
| K2 最小推理循环 | ≤3 步：模型提议工具 → 网关校验 → 观察回填 → 反思 → 终止；每步经 `gateway_call`；上下文用 `GuardedMemoryStore`（防投毒）+ `safe_compact`（关键事实不丢，接 KR-3/KR-4） | 5–8 天 | 越权/注入/预算三组金标全绿 |
| K3 真草拟（可选） | 证据结构化分隔 + 注入金标下，模型基于证据草拟措辞（替代现抽取式「引用必须逐字一致」） | 2–4 天 | 30+ 注入金标进 CI |

**取舍**：K1 前先做 K0 的诚实标注——因为 K1/K2 工期 6–11 天，期间对外「内核」仍是文案，标注能立刻消除「面试深挖翻车」（RT-05 的 P0 叙事风险）。**不**走「改名了事」的捷径收尾：K2 最小循环是产品的「信任阶梯自动发」的地基（RT-01 需要真意图判断），值得做。

**风险**：模型结构化输出不稳定（换模型即漂）——**意图 schema 用 Pydantic 严格校验 + 失败降级检索式**（`llm.py:144-166` 的 fallback 思路复用）；模型只提议、不执行，最坏情况回到今天的检索式路径，治理语义不变。

---

## 议题四：与前端动态效果的接口契约（流式事件协议 v1）

### 现状问题
`POST /api/tasks` 同步跑完全链路、一次性返回含 `events` 数组的 JSON（`main.py:395-517`）；前端 `fetch` 后整块渲染（`frontend/index.html:292-302`）。这直接违反 AGENTS §6「最大静默 ≤6s、events 流」——今天不卡是因为**没有流**；一旦 K2 真循环加 LLM 调用（最长 4s×2 次重试），同步等待必然超 6s 静默。

### 契约设计（版本化、可扩展）

**信封 schema（v1，向前兼容）**：
```json
{"seq": 3, "ts": 1767000000000, "kind": "tool_result",
 "text": "知识库检索命中 2 条", "meta": {"tool": "kb_search", "ok": true, "cost_credits": 1, "downstream_delta": 1, "trace_id": "trace-…"}}
```

**kind 注册表（小写单词，AGENTS §7）**，每个都带 `text`（友好中文渲染）+ `meta`（结构化，脱敏后）：

| kind | 语义 | meta 关键字段 |
|---|---|---|
| `intent` | 意图分类结果 | `label`, `confidence` |
| `plan` | 拆解 | `steps`, `selected_tool` |
| `tool_start` | 工具开始（经网关） | `tool`, `idempotency_key` |
| `tool_result` | 工具结果 | `tool`, `ok`, `cost_credits`, `downstream_delta` |
| `reflect` | 反思核查 | `citations_count`, `confidence` |
| `blocked` | 越权/预算拦截 | `reason_code`（枚举，非中文子串）, `tool` |
| `conclusion` | 草拟完成进审批 | `escalated`, `draft_source` |
| `done` | 终态 | `task_id`, `status`, `citations`, `confidence` |
| `error` | 终态失败 | `code`, `message`（友好中文，无原始异常） |

**传输**：SSE。`POST /api/tasks`（带 `Idempotency-Key` 头）返回 `text/event-stream`，逐条 emit；补 `GET /api/tasks/{id}/events` 重放（`Last-Event-ID` 续传）；保留 `?stream=false` 返回整包 JSON 给 `docs/demo.html` 过渡版（AGENTS §7 双前端同步）。

**后端内部契约**：定 `EventSink` Protocol `emit(kind, text, **meta)`，`kernel.run` 从「返回 events 列表」改为「yield 事件」，网关工具执行外层包 `tool_start/tool_result`。同时消掉今天的**双份事件拼装**（`main.py` 的 `ev()` 与 `kernel.py` 的 `ev()` 两套 shape，`main.py:427-430` 还要挑 kind 拷贝）——契约收敛为一处。

### 取舍
- **SSE vs WebSocket**：SSE——单向（前端中途无需反推）、HTTP/1.1 友好、原生 `EventSource` 自动重连、测试好写；WebSocket 留给将来渠道双向（RT-07 企微/飞书）再引入。
- **流式 vs 整包回退**：主链路流式，`?stream=false` 整包只服务 demo.html，避免「改一处不同步另一处」的维护债被流式放大。
- **6s 静默**：LLM 调用（4s 超时）期间 emit `: ping` 注释帧（SSE keepalive，每 ~3s），前端据此显示「进行中」而非卡死。

### 风险
- **反向代理/网关缓冲**：nginx 需 `X-Accel-Buffering: no`；LB 空闲超时需 >LLM 上限。部署文档同轮写明，否则流式在线上退回「整包迟到」。
- **锁与流互斥**：今天 `create_task` 全程持 `state_lock`；流式下**绝不能在持锁期间 emit**（否则一个慢 LLM 卡死全店）。改造顺序：先把锁内只做「reserve + 落任务初始态」，流式循环出锁跑，终态再回锁 commit（正好是议题二 2.3 两段式的自然延伸）。
- **协议漂移**：kind 只增不改；前端对未知 kind **忽略不报错**（特征检测降级），后端加 `kind` 走注册表校验（防拼错进生产）。

---

## 架构师排序（与第一轮共识对齐的落地顺序）

1. **事件协议契约 v1 定稿**（0.5 天，纯接口 + 前后端样例）——四题的「公共语言」，先定不返工。
2. **状态收口**（SC-1/4 + 单例连接 + 增量 upsert，2–4 天）——所有一致性的根，且是流式「锁外 emit」的前提。
3. **身份进主链路**（ID-1/2，3–5 天）——与 2 并行可，但 2 先稳定仓储再挂 team_id 列更稳。
4. **记账两段式 + 幂等**（AC-1/2/3，2–3 天）——网关亮点地基，随金标同批。
5. **内核诚实化 K0→K1→K2**（6–11 天）——真循环把事件流进 1 号协议。
6. **流式接线**（1–2 天）——K2 就绪后最后一米，直接兑现 §6 UX。

**一句话给 sang 拍板**：地基（2/3/4）决定「能不能上生产」，内核与协议（5/1/6）决定「叙事成不成真」——两者共用同一把 `state_lock` 的改造，先做状态收口，其余按依赖自然展开，任何一步都可独立回滚（旧 JSON 导出开关保留）。

（本轮为讨论输出，未改动任何代码/文档；如需我把本报告落 `docs/roundtable/qoder-deepseek-r2.md`，请授予写权限。）
