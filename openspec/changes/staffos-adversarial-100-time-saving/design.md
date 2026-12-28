# Design

## 对抗集扩容
- 沿用 gold_holdout.json 结构与 eval_run 真实任务链路跑批；新用例只增不改旧 40 条。
- 分类补强只加通用词表/归一化（繁简映射、零宽字符去除、拆字常见形），
  不针对单条用例写死整句；咨询/草拟豁免用例同步扩充防误杀回归。
- 借鉴 promptfoo/DeepEval 对抗集组织与 OWASP LLM Top10 注入分类，只借方法不引依赖。

## 省时净值口径
- 纯函数 compute_time_saving(tasks, approvals, params)：输入真实任务/审批记录。
- 毛省时 = delivered × manual_baseline_minutes（默认 6 分钟·待确认）。
- 扣除：审阅 = 已裁决审批数 × review_minutes（默认 0.5）；
  改稿 = Σ edit_minutes_max（默认 3）× (1-新旧草稿相似度)，无旧稿按全额；
  发送 = delivered × send_minutes（默认 0.5，本阶段人工发送）。
- 净值 = 毛 - 扣，可为负；采纳率 = delivered/(delivered+rejected)，
  直接采纳率 = 未改稿交付/delivered，分母为 0 时为 None 不编造。
- 样本 <20 标 provisional 观察期；参数来源标注 default_pending_confirmation
  或 employer_supplied。回滚：删 time_saving 字段即恢复旧绩效口径。
