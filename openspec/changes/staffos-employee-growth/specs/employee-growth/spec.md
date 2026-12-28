# employee-growth

## Requirement: 三层记忆隔离与防投毒
每员工 SHALL 有情景/语义/程序三层独立记忆；跨员工与跨雇主 MUST
读不到；写入 MUST 过 kernel_deep 防投毒，隔离/拒绝记忆 MUST NOT
进入召回。

### Scenario: 外部注入被拒
- WHEN 低可信来源写入含投毒信号的记忆
- THEN 状态 rejected，召回为空，复核提升返回 400

## Requirement: 绩效评级真实计算
评级 SHALL 由任务/审计/台账计算完成率/修改率/引用/拦截/成本五维；
已裁决样本不足时 MUST 只出观察期暂定级且不自动调整。

### Scenario: 样本不足
- WHEN 已裁决任务少于 5
- THEN provisional 为真，evaluate 不改审批与预算

## Requirement: 按评级自调整且人事决定人工确认
S/A SHALL 放宽审批一档并上调预算（有界）；C SHALL 收紧审批并下调
预算；降级与停岗 MUST 只生成建议，雇主确认后才执行；永不授权工具
MUST NOT 因评级放宽。

### Scenario: C 级降级建议
- WHEN 员工评级 C
- THEN 生成 downgrade 建议且状态不变，雇主确认后回入职重考
