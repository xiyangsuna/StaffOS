# 设计

## 借用决策
开关+二次确认+审计是成熟产品模式（云控制台高风险操作确认、GitHub
危险区设置）；无可直接集成的库覆盖本平台网关语义，自研薄模块
`governance/capability_switches.py`，复用现有 STATE/SQLite 单写与审计。

## 状态
`STATE["capability_switches"][employer_id][tool] = {enabled, actor, reason, updated_at}`；
缺键=默认关闭（旧状态兼容，零迁移）。关闭不删员工授予，网关即时拒绝。

## 网关判定顺序（高风险工具）
1. 开关关 → grant_denied/high_risk_switch_off，零下游。
2. 开关开但未授予员工 → not_in_whitelist，零下游。
3. 开关开+已授予但未逐项审批（approved=False）→ needs_approval，零下游；
   approval_mode session/none 不豁免。
4. 三者齐 → 执行，记账+审计同普通工具。
注册表 validate_call 新增 enabled_high_risk 参数，默认空集保持旧语义。

## 授予写入
PUT grants 含高风险工具时：对应雇主开关未开 → 400 提示先开启；
已开 → 允许写入白名单（豁免岗位组合范围检查）；含高风险且
approval_mode=none → 400（防误以为可免审）。

## 回滚
关开关即回滚到旧拦截行为；删 STATE 键即全关。无数据迁移。
