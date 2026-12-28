# 总收口 Agent（Orchestrator）后端落地设计 — 顶尖后端工程师席位

> 说明：本席位在本环境无可用代码读取工具，衔接部分按 AGENTS.md 声明的架构（gateway 唯一入口、7 岗目录、事件流、identity/store 已有）给出**接口契约与约束**，落地时以实际 store/gateway/identity 签名为准，表名与字段仅为建议命名，不改动现有表。

## 1. 定位与三条核心决策（先定调）

**决策 A：总收口是"纯编排者"，不是第 8 个业务员工。**
它的 gateway 白名单只有 5 个编排工具：`task_create / task_dispatch / task_status_read / synthesis_write / clarify_ask`，**零业务工具**。
- 为什么：一旦收口持有业务工具，它就是绕过岗位授予网关的"影子员工"，能力授予网关"唯一工具入口"红线直接失效。
- 代价：连"帮用户查一下订单"都要派给客服岗，多一跳；但换来授予体系闭环，值。

**决策 B：派活本身是受 gateway 管制的动作。**
`task_dispatch` 走 `gateway_call` 校验：白名单 = 岗位目录 job_id；数据范围 = 最小交接包（非全量上下文）；写分档 = 创建子任务；预算 = 派活前原子扣减。默认拒绝，越权零下游调用。这样"收口编排"与"员工执行"统一在同一个授予模型下，没有第二套特权通道。

**决策 C：全程异步 + 事件流，绝不阻塞。**
用户消息进来立即 202，路由/执行/合成全程以 SSE 事件推进，任何阶段心跳 ≤6s。同步阻塞等员工 = 用户 10 分钟无声卡死，违反 UX 红线。

## 2. 数据模型（新增 6 张表，复用现有消息/审计表）

```
conversations
  id uuid PK, identity_id FK, channel, status(active|closed)
  root_task_id, cost_cap_units(总预算), wall_clock_deadline, created_at/updated_at

plan_versions            -- 为什么：审批绑定内容 + 幂等键依赖 plan 版本
  id PK, conversation_id, version_no, plan jsonb(任务图快照),
  status(current|superseded), created_at

tasks                    -- 任务图节点（根任务+子任务统一存这里）
  id uuid PK, conversation_id, plan_version_id,
  parent_id(nullable), kind(root|subtask),
  goal(规范化目标，非原始 prompt), goal_embedding vector(pgvector),
  required_skills text[], assignee_job_id text(snake_case, 必须存在于岗位目录),
  assignee_instance_id text(nullable, 未被认领前为空),
  routing jsonb(candidates/scores/confidence/reason，审计), 
  status, budget_reserved(含重试预留), cost_spent,
  deadline, approval_tier(none|confirm|human_approve),
  content_hash(审批绑定), output_ref(产物引用，不存大对象),
  gap_list jsonb(partial 缺口清单), created_at/updated_at/started_at/completed_at

task_edges                -- DAG 而非纯树
  task_id, depends_on_task_id, dep_type(hard|data), PK(task_id, depends_on_task_id)
  -- 为什么：财务出报表→运营写文案→内容配图需要链式；MVP 限深 ≤3、限节点 ≤12，建图时 DFS 检环

dispatch_records          -- 派活记录（审计 + 幂等核心）
  id PK, task_id FK, idempotency_key text UNIQUE,
  from_agent('orchestrator'), to_job_id, to_instance_id(nullable),
  handoff_packet jsonb(最小交接包), status(queued|accepted|rejected|running|completed|failed),
  attempt, cost_units_this_attempt, created_at/updated_at

routing_evals             -- 路由质量可回放，喂 DeepEval 金标
  conversation_id, task_id, candidates jsonb, scores jsonb,
  confidence float, chosen_job_id, outcome(verified|partial|escalated), created_at
```

**关键取舍**：
- 任务图用 DAG 边表而非纯树：多一层的维护成本，换员工协作闭环；MVP 用"限深+节点上限+建图检环"压住复杂度，全量深度 DAG 放二期。
- `handoff_packet` 只放：goal、约束、数据引用（不存原始数据）、预算、deadline、审批档位、输出契约。**不放原始对话、不放密钥**（红线：模型出站默认拒绝）。
- `idempotency_key = hash(conversation_id, task_id, plan_version_id)`：同一派活重试复用同键（at-most-once）；plan 变更重派生成新键。

## 3. 状态机

```
root(编排): planning → orchestrating → synthesizing → delivered(verified|partial)
            任一阶段 → cancelled(用户幂等取消)
            超预算/超时 → partial(带缺口清单)，不是死胡同

subtask:   pending → dispatched → running → done
           done 终态: verified | partial
           dispatched/running 超时或瞬态失败 → retrying → dispatched(attempt+1)
           重试穷尽 → partial(缺口清单)+审计
           rejected(员工方拒) → 重新路由(新 plan_version，新幂等键)
```

三条硬规则：
1. **failed 不是终态**，必须转移到 retrying 或 partial（红线：终态只有 verified/partial，无"证据不足"死胡同）。
2. 所有转移走 CAS：`UPDATE tasks SET status=$new WHERE id=$id AND status IN ($allowed_from)`，受影响行数 = 0 即冲突，拒绝。
3. 合法转移表放代码常量，CI 校验，禁止自由跳转。

## 4. API 与事件

**对外 API（用户侧）**
```
POST /conversations                       → 201 {conversation_id, idempotency_key}
POST /conversations/{id}/messages         → 202 {event_stream_url}（异步，立即返回）
GET  /conversations/{id}/events           → SSE
GET  /conversations/{id}/tasks            → 任务图视图（用户看进度，只读放大）
POST /conversations/{id}/plans/{pid}/approve → body 带 content_hash（审批绑定内容）
POST /conversations/{id}/cancel           → 幂等取消
```

**内部 API（员工侧，一律走 gateway_call）**：`claim_dispatch / submit_result / report_partial`，员工只能改自己被派到的 subtask，且转移受状态机校验。

**事件 kind（小写单词，符合现有规范）**
```
intent_detected → routing_preview → plan_created
→ task_dispatched → task_progress → task_completed | task_partial
→ approval_required → synthesis_ready → conversation_done
heartbeat（≤6s 兜底，覆盖 LLM 路由、等待员工等所有耗时阶段）
```

## 5. 路由打分与置信度（核心）

三段式，前两段确定性可审计，LLM 只做受限排序：

1. **召回（确定性）**：岗位目录 embedding 相似度（pgvector）+ 技能标签覆盖 + 历史成功率过滤 → top-K。不把 7 份岗位说明书整本塞进 prompt（成本/延迟爆表，是反模式）。
2. **排序（LLM 约束输出）**：对 top-K 打分，输出 `{job_id, score, reason}`；**job_id 必须在候选集内**，不在则拒绝并回退澄清——LLM 只能选、不能编岗位。
3. **门控（置信度阈值）**：
   - top1 score ≥ 0.85 且 top1−top2 margin ≥ 0.15 → 自动派单
   - 0.6 ≤ score < 0.85 → 派单但先给用户确认（"判断为 X，置信度 Y，继续？"）
   - score < 0.6 或 top1/top2 接近 → 澄清问题或列候选人让用户选，**绝不静默派错**
   - 超出岗位目录能力 → 不派，明确"暂不支持" + partial 转人工（不编造）

**取舍**：阈值是产品参数不是常数。初值按上表，上线后用 `routing_evals` 离线回放 + DeepEval 金标调优，每轮调优落 `optimization-explained.md`。

**多岗协作**：拆解成子任务各自独立路由 + DAG 依赖；技能冲突取更严审批档位（符合现有"员工自由组合"规则）；同一子任务 MVP 只派一岗（备选岗记在 routing.candidates 供降级用），避免双份成本。

## 6. 幂等 / 重试 / 超时 / 成本预算

- **幂等**：`idempotency_key` 建唯一约束 + Redis SETNX 双保险；用户双击、消息重发、网络重试 → 同键复用，**双倍扣费率为 0**（红线）。
- **重试**：指数退避 + 抖动，上限 3 次；只对超时/网络类瞬态重试，业务拒绝不重试。**每次重试是新的成本单位**，计入台账（红线：预算含重试）。
- **预算**：派活前预留 `budget_reserved = base_cost × (1 + retry_factor)`，用 Redis INCRBY 原子扣减（并发安全）；超限 → 拒绝派活 + 审计 + 转人工。全局 `cost_cap_units` 兜底。
- **超时**：每子任务 `deadline`，超时 → 收口决策：重试 / 换岗 / 标 partial；会话级 wall-clock 上限同设。

## 7. 并发与一致性

- **单会话串行化**：per-conversation 锁（Postgres advisory lock 或 Redis lock）保证同会话消息按序处理，杜绝两个消息竞态改 plan。
- **状态转移 CAS**（见状态机）；**预算 Redis 原子计数**；**幂等键 DB unique**——三条线各自独立防重。
- **派活 outbox**：`dispatch_records` 写入 + 入队同一 DB 事务；worker 凭幂等键 ack。写记录与入队原子 = 不丢派活；幂等 ack = 不重复执行。二者合起来达到"恰好一次"效果。
- 只读放大（任务图视图、事件回放）走普通查询不碰锁。

## 8. 与 store / gateway / identity 衔接（契约）

- **identity**：`conversations.identity_id` 挂用户；收口自身是独立 principal，其 grant 只含编排 5 工具；**派给财务的任务携带财务岗 grant scope，不是收口的 grant**——越权时网关按目标岗位 scope 拦截，收口不传染特权。
- **gateway**：`task_dispatch` 作为受管动作进 `gateway_call` 白名单；员工执行仍走原 gateway 路径，收口零直连下游。NEVER_GRANTED 清单（refund_execute 等）对员工和收口**同样生效**，收口无豁免。
- **store**：新增表全部进现有迁移体系，`goal_embedding` 用 pgvector 列；审计日志复用现有表，派活/重试/审批各留一条；产物存引用不存大对象。

## 9. 反模式清单（设计红线，逐条对应上面决策）

1. 自由文本"员工名"匹配 → 必须 job_id 白名单校验（§5）。
2. 收口持有业务工具 → 影子员工，授予网关失效（§1）。
3. 每次路由塞全量岗位说明书 → 成本/延迟爆表，两段式召回+排序（§5）。
4. 同步阻塞等员工 → 异步 + 事件流 + heartbeat（§1/§4）。
5. 派活 payload 塞全量对话历史 → 泄露 + 成本，只发最小交接包（§2）。
6. 无幂等键派活 → 重试=双倍扣费（§6）。
7. failed 当终态 → 违反"终态只有 verified/partial"（§3）。
8. 状态自由写 → 并发丢更新，CAS 守卫（§7）。
9. 直接答不落地 → 编造；只允许检索支撑的直接答，否则派单/partial（§5）。
10. 无 heartbeat → 6s 静默红线被破（§4）。

## 10. MVP 范围与取舍

**MVP 做**：单轮任务收口、一层分解（root→subtask，深度≤2）、每子任务单岗、DAG 建图检环、置信度三档门控、人工审批绑定 content_hash、幂等/重试/预算/超时、事件流全链路、routing_evals 回放。
**MVP 不做（写进 proposal 后续项）**：深度 DAG 链式协作（限深放宽）、员工间消息转发/多轮协商、执行中动态重规划（仅保留超时换岗）、跨租户 RBAC 细化。

## 11. 验收指标（全部可实测，目标标"目标"）

- 路由准确率（金标集）：目标 ≥90%，分子/分母如实报
- 路由决策 p95 延迟 ≤3s；事件心跳间隔 ≤6s，超时次数 = 0
- 双倍扣费率 = 0（幂等）；预算超支率 = 0（超限全拦截 + 审计）
- 终态合规率 = 100%（无 failed、无"证据不足"死胡同）
- 派活审计完整率 = 100%（派活/重试/审批各留痕）

## 12. 可直接进 OpenSpec 的规格要点（Requirement + Scenario）

> 规格中文、结构标题与 SHALL/MUST 英文，每条至少一个 Scenario（符合 §3 铁律）。

1. **The orchestrator SHALL be tool-restricted to orchestration actions.** 场景：收口试图调用客服业务工具，gateway 拒绝并留审计，零下游调用。
2. **The system MUST validate every dispatch target against the job catalog.** 场景：LLM 输出不在候选集的 job_id，路由回退为澄清，不派单。
3. **The system SHALL gate routing by confidence thresholds.** 场景：置信度 0.5，系统向用户澄清或列候选人，不静默派错。
4. **The system MUST treat failed as non-terminal.** 场景：子任务执行失败，自动重试；重试穷尽转入 partial 并附缺口清单。
5. **Dispatch SHALL be idempotent per plan version.** 场景：同一消息重发两次，只产生一次派活与一次扣费。
6. **The budget MUST include retry cost and be deducted atomically.** 场景：重试 2 次后每笔计入台账；超限拒绝派活并审计。
7. **Approval SHALL be bound to plan content.** 场景：审批后修改 plan，系统要求重新审批，decided_by 与时间重新记录。
8. **The orchestrator SHALL emit progress events with heartbeat ≤6s.** 场景：等待员工完成期间每 5s 一次 heartbeat，不出现静默。
9. **Handoff payload MUST be minimal and key-free.** 场景：派活包不含原始对话与密钥，只含 goal/约束/数据引用/预算/输出契约。

## 13. 测试清单（映射正常/越权/降级/无依据四条测试规则）

正常路径：单岗派单闭环；多岗 DAG 分解执行；检索支撑的直接答；合成汇总交付。
越权拦截：收口调业务工具被拒；派单 job_id 不在目录被拒；NEVER_GRANTED 工具员工提出仍被拒；员工改他人子任务被拒。
降级路径：员工超时→重试→换岗；重试穷尽→partial+缺口清单；超预算→拒绝+审计+转人工；LLM 未配置→降级路由（标注 llm/retrieval 来源）。
无依据不编造：目录外请求→明确不支持+partial；直接答无检索支撑→改派单不编造。
专项：幂等双击只派一次；审批后改 plan 强制重审；同会话并发消息串行化；事件心跳 ≤6s；路由金标集回归（DeepEval，只增不减）。

——以上为后端席位报告正文，未改动任何文件。
