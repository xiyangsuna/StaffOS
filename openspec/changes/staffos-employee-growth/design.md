# 设计

- 借用：防投毒复用 kernel_deep（scan_poison/来源可信度/隔离复核
  处置一致），审批下限复用 skill_packs composition；不重复造轮子。
- 持久化：STATE["employee_growth"] extra 键，store extra_state_json
  自动落 SQLite，旧状态缺键按空兼容；每次写 main.save()。
- 评级口径：完成率=交付/已裁决，修改率=被改交付/交付，引用覆盖=
  带引用交付/交付，安全=1-min(拦截/任务,1)，成本效率=单交付成本
  占日预算比例（>=20% 记 0）。权重 30/25/20/15/10 默认·待确认。
- 调整有界：预算自动上调封顶 200、下调下限 10；审批放宽不低于
  技能包下限；降级（回入职重考）/停岗（suspended）须人工确认。
