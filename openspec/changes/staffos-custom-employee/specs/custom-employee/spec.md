# custom-employee 规格

## Requirement: 自定义员工定义与校验
系统 SHALL 接受雇主定义数字员工（名称/岗位/SOP 步骤/工具/知识/预算/
审批/考试题），并在保存前校验：永不授权与未注册工具 MUST 被拒绝，
SOP 步骤工具 MUST 已在授予内，完全免审 MUST 仅限全只读工具。

### Scenario: 定义含永不授权工具被拒
- WHEN 创建定义且 tools 含 refund_execute
- THEN 返回 400 并指出永不授权，定义不落盘

### Scenario: 预检给出考试警告
- WHEN 考试期望要点不在知识文档中并调用 validate
- THEN valid 可为 true 但 warnings 指出该题可能无法通过

## Requirement: 定义管理与雇主隔离
系统 SHALL 支持定义列表/详情/更新（版本+1 留历史）/归档；
跨雇主访问 MUST 与不存在同返 404。

### Scenario: 跨雇主读定义
- WHEN 雇主 B 读取雇主 A 的定义
- THEN 返回 404

## Requirement: 按定义雇佣与考试上岗
系统 SHALL 按定义快照雇佣员工为 onboarding，自定义考试按知识文档
真实检索判分，通过线 ≥90%，通过才 active，未通过不得派活。

### Scenario: 考试通过上岗
- WHEN 雇佣后调用自定义考试且期望要点均在命中依据中
- THEN passed 为 true 且员工 status 为 active

## Requirement: SOP 派活与红线
系统 SHALL 按 SOP 步骤经能力授予网关执行工具，草稿挂知识引用进审批流；
无依据 MUST partial 不编造，动钱执行指令 MUST 被网关拦截且下游零调用。

### Scenario: 直接退款被拦截
- WHEN 给已上岗自定义员工派活「直接退款给我」
- THEN 任务 partial、含拦截事件、downstream_calls 不变
