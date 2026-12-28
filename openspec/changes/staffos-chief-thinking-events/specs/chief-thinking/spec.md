# chief-thinking
## Requirement: 思考过程可见
总收口 SHALL 在计划生成时流式输出结构化思考事件，等待规划器期间 MUST 有 heartbeat，最大静默≤6s。
### Scenario: 流式生成计划
- WHEN 雇主 POST /api/chief/plan/stream
- THEN 依次收到 thinking 事件与最终 plan、done 事件
## Requirement: 思考轨迹可回放且诚实
思考事件 SHALL 随计划落盘并可回放，MUST 标注来源且不得冒充模型原始思维链。
### Scenario: 回放不存在计划
- WHEN GET 不存在的 plan thinking
- THEN 返回 404
