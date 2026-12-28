# Design
- 新模块 collab/chief_thinking.py 纯函数构建事件，chief.py 只接线，避免上帝模块膨胀。
- POST /api/chief/plan/stream：先发 intent/risk/planner_waiting，make_plan 放线程执行，等待期每 2s heartbeat thinking，完成后发 decomposition/staffing/budget/contract + plan + done。
- plan.thinking_events 随 STATE 落盘；GET plans/{id}/thinking、runs/{id}/thinking 回放（run 合并计划思考+运行事件映射）。
- 不展示模型原始 CoT：只展示可审计的编排决策与依据（信号词、规划器来源、预算拆分），source 字段标注。
- 回滚：删端点与 thinking_events 字段，旧计划无字段时回放端点现场构建。
