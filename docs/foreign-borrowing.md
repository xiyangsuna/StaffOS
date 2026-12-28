# 国外数字员工设计借鉴与接入（2026-12-28）

依据：雇主「去借鉴国外的，有的地方必须要学习他们的设计，接入到我的
系统中来」。调研对象为 Salesforce Agentforce 与 Microsoft Copilot
Studio 两条国外主流路线。只借设计模式，不引入其代码、不接受生态
锁定；借用决策同步 OpenSpec `staffos-foreign-borrowing`。

## 1. 国外怎么做（调研结论）

| 维度 | Agentforce | Copilot Studio |
|---|---|---|
| 定位 | CRM 内的自主专员（Atlas 推理引擎） | 住进 Teams/Outlook 的通用员工 |
| 定义方式 | 自然语言 Topic + 护栏，像写岗位说明书 | 低代码画布 + 生成式编排 |
| 数据 | 须进 Salesforce Data Cloud | Microsoft Graph / Dataverse + 1400+ 连接器 |
| 入口 | Experience Cloud / Slack / 服务组件 | Teams / Outlook / M365 Copilot Chat |
| 旧系统 | MuleSoft API 目录 | Computer Use 点旧 UI（无 API 也能干） |
| 测试治理 | Testing Center persona 模拟、Observability | Purview / ALM 治理 |
| 计费 | 约 $0.10/动作或 $2/会话 | 租户 credits / 按量 |

共同点：数据在自家生态内才好用；治理合规是企业头号阻塞；
都不允许自托管运行时。

## 2. 借什么、怎么接（已落地最小 API）

模块：`backend/app/collab/foreign_borrowing.py`（+旧路径 shim，
main.py 一行 include），API 前缀 `/api/foreign-borrowing`。

### 2.1 岗位说明书式员工定义（Topic + 护栏）← Agentforce

- `POST /job-specs/validate` 预检、`POST /job-specs` 创建、
  `GET /job-specs[/{id}]` 查询（雇主隔离，跨户 404）。
- Topic = 名称 + 自然语言指令 + 示例话术；Guardrail = 规则 +
  动作（block/escalate/require_approval）+ 触发词；至少一条护栏，
  说明书必须写清「不做什么」。
- 高风险工具（退款/付款/改价/外发/SQL/发布/入账）不进说明书授予：
  雇主开关默认关，开启后仍逐项审批（与既有治理一致）。
- `POST /job-specs/{id}/compile` 编译为自定义员工定义形状并复用
  `validate_definition` 校验，可走既有雇佣/考试链路，不另造雇佣逻辑。

### 2.2 Testing Center 模拟测试 ← Agentforce

- `POST /testing-center/runs`：persona 用例（输入/期望
  answer·block·escalate/期望要点）对说明书规则模拟跑批，
  `GET /testing-center/runs` 查历史。
- 模拟顺序：高风险意图拦截（复用 intent_guard，下游零调用）→
  护栏触发词命中按护栏动作 → Topic 指令要点覆盖检查。
- 如实标注 `mode=rule_simulation_not_llm`：只验护栏/拦截/指令
  覆盖，不冒充模型实测；上线前仍须真实留出集盲测（圆桌评测席）。

### 2.3 渠道入口优先 ← Copilot Studio

- `GET /channels` 渠道优先级注册表：企微/微信客服/飞书/钉钉
  （国内优先）→ Teams/Slack/Telegram/WhatsApp → 邮件 → Web 兜底。
- `POST /channels/route` 按雇主偏好出路由计划（主渠道+Web 兜底），
  未登记渠道 400；planned 渠道如实标注待账号密钥。
- 原则：员工住进雇主已用的渠道；渠道 ≠ 自动外发，发送仍走
  权限开关 + 审批。

### 2.4 Computer Use 旧系统兜底登记 ← Copilot Studio

- `POST /computer-use/targets` 登记无 API 旧系统（web/desktop），
  可登记动作仅 read_screen/navigate/fill_draft/export；
  凭据录入/最终提交/付款/删改/改权限红线动作登记即拒，
  目标地址含凭据拒绝。
- `POST /computer-use/targets/{id}/plan` 出逐步审批计划，
  `executed=false`、下游零调用：执行器未真连，不冒充已操作。

## 3. 不借什么（差异即卖点）

1. 生态锁定：数据不必进某家 CRM/租户，知识库与连接器雇主自带。
2. 计费不透明：按员工月费+含量+封顶，credits 不进客户视野。
3. 纯自主无考核：StaffOS 保留上岗考试、绩效评级、培训升级与
   权限开关交雇主审核——国外平台弱、我们强的部分不丢。

## 4. 边界与后续

- 本批为登记/模拟/计划层：渠道真连、Computer Use 执行器、
  说明书前端编辑器、Testing Center 模型实测均进优化池，
  逐个真连逐个验，不冒充全连。
- 状态存 STATE extra 键经 SQLite 单写落盘；审计事件
  job_spec_created / testing_center_run / computer_use_registered。
