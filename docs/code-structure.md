# 代码结构（2026-12-28 整理）

后端 `backend/app/` 原 35 个模块平铺，现按职责分 8 类；`main.py` 入口不变。
旧路径 `app.<模块>` 保留兼容 shim（别名同一模块对象，旧 import 与
monkeypatch 行为不变）；**新代码请用分类路径** `app.<分类>.<模块>`。
分类内部互相引用已改分类路径；`main.py` 与既有测试仍走旧路径验证兼容。

```
backend/app/
├── main.py            # 入口（不变）：FastAPI 应用、任务主链路、路由接线
├── core/              # 内核与模型
│   ├── kernel.py          规则编排内核（非模型推理循环）
│   ├── kernel_deep.py     防投毒记忆/工具选择/安全压缩
│   ├── llm.py             OpenAI 兼容模型适配
│   ├── llm_egress.py      模型出口治理（白名单/预算预留）
│   ├── tool_registry.py   工具注册表
│   ├── intent_guard.py    高风险执行意图规则分类（改写绕过拦截）
│   ├── model_formats.py   模型全格式适配（注册表/canonical/请求构建/API）
│   ├── model_formats_parse.py 请求/响应解析与响应构建
│   └── model_formats_stream.py 流式事件归一
├── employees/         # 数字员工本体
│   ├── roles.py           五岗角色逻辑
│   ├── job_catalog.py     岗位目录/永不授权清单
│   ├── skill_packs.py     技能包组合
│   ├── employee_exam.py   上岗考试金标
│   ├── employee_growth.py 三层记忆/绩效评级自调整
│   ├── learning.py        考核学习/复考升级回滚
│   └── custom_employee.py 自定义员工定义器/SOP 派活
├── governance/        # 治理与钱
│   ├── identity.py        身份/团队/授予
│   ├── approvals.py       审批版本绑定
│   ├── billing_engine.py  计费引擎（无真实支付）
│   ├── extensibility.py   七类插件注册表/审核红线
│   └── capability_switches.py 高风险能力授权开关（默认关/二次确认/审计）
├── platform/          # 平台地基
│   ├── store.py           SQLite 单写/迁移/回滚
│   ├── persistence_ext.py Key/审核/信任持久化
│   ├── state_support.py   状态快照/台账辅助
│   ├── wiring.py          /api/ext 模块接线
│   ├── observability.py   Trace/指标/告警
│   └── frontend_serving.py 8801 同源托管 React dist（唯一正式入口/旧页退役）
├── channels/          # 对外入口
│   ├── channel.py         企业微信/微信客服 webhook
│   ├── channel_loop.py    渠道闭环 接收→草拟→审批→发送开关→回执
│   ├── open_api.py        开放 API Key/审核队列/Webhook
│   ├── open_api_routes.py /v2 路由与鉴权中间件
│   ├── agent_platforms.py 国内外 Agent 平台注册表/供应商切换/模型路由
│   ├── connectors_intl.py 国际连接器注册表（能力四档/授予校验/诚实状态）
│   └── social_connectors.py 国外社交平台深接层（官方API登记/webhook验签/草稿审批外发红线）
├── knowledge/         # 知识与数据
│   ├── knowledge_hub.py   知识库对接/公网搜索抓取
│   └── integrations.py    RAG/OCR/语义指标/CRM 适配
├── eval/              # 评测与证据
│   ├── evalkit.py         指标/Judge 校准/CI 门禁公式
│   ├── eval_run.py        留出集+对抗集跑批（python -m app.eval_run 仍可用）
│   ├── time_saving.py     绩效省时净值口径（毛省时扣审/改/发）
│   ├── release_gate.py    发布门禁/真人验收脚本
│   ├── replay.py          轨迹记录与确定性回放
│   └── roundtable.py      圆桌报告接口
├── collab/            # 协作与市场
│   ├── chief.py           总收口 Agent
│   ├── chief_planner.py   总收口计划 CLI 接入（Qoder 优先/规则降级）
│   ├── chief_thinking.py  总收口思考过程事件（流式/回放）
│   ├── collaboration.py   多员工结构化交接
│   ├── device_scheduler.py 多设备调度
│   ├── template_market.py 模板市场
│   ├── value_batch.py     知识导入/定价/信任阶梯
│   ├── onboarding.py      三步入职向导/老板周报价值账本
│   └── foreign_borrowing.py 国外设计借鉴（岗位说明书/Testing Center/渠道优先/Computer Use 登记）
└── <模块>.py × 35     # 兼容 shim（别名分类模块，勿在此写新逻辑）
```

## 规则
1. 新模块先定分类再落文件；跨类引用用分类绝对路径，不用相对平铺路径。
2. shim 只做别名，不写逻辑；分类模块是唯一事实源。
3. `__file__` 相对仓库根的模块（store/eval_run/extensibility）已按新深度
   `parents[3]` 修正；再移动时同步检查。
4. 回归：`backend/tests/test_code_structure.py` 锁 35 模块新旧同一对象。
