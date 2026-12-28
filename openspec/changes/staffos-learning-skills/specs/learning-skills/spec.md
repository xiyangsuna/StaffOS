# learning-skills 规格

## Requirement: 考核题库分级
系统 SHALL 提供七岗金标分级题库（基础/进阶/精通），可按岗位与级别过滤，
并标注示例金标可整体替换；金标题目本身 MUST NOT 被改动。

### Scenario: 按岗位级别查题库
- WHEN 请求 GET /api/learning/bank?template_id=customer_service&level=basic
- THEN 只返回客服基础题与各级计数

## Requirement: 技能学习路径
系统 SHALL 为每岗提供 L1/L2/L3 学习路径（含技能包模块与门禁），
员工进度 MUST 由真实考试、训练与版本记录推导。

### Scenario: 查看员工学习路径
- WHEN 请求 GET /api/learning/employees/{id}/path
- THEN 返回三阶段状态、待学训练题数与当前技能包版本

## Requirement: Badcase 自动生成训练题
系统 SHALL 把被拒、人工修改、partial 任务自动生成训练题并按任务去重。

### Scenario: 重复生成不重复
- WHEN 同一员工两次调用生成训练题
- THEN 第二次 created 为 0，训练题总数不变

## Requirement: 学习后复考升级
系统 MUST 在存在未学训练题时拦截复考；学完后复考走金标考试，
通过才升级员工与技能包版本，失败保持旧版并生成错题训练题。

### Scenario: 未学先复考被拦截
- WHEN 员工有未学训练题且调用复考
- THEN 返回 400 且版本不变

### Scenario: 学完复考通过升级
- WHEN 训练题全部学完且复考金标达标
- THEN 员工版本与技能包版本各升一级并留审计

## Requirement: 技能包版本回滚
系统 SHALL 支持回滚到上一版或指定版，恢复员工与技能包版本，
历史只追加；无可回滚版本时 MUST 返回 400。

### Scenario: 升级后回滚
- WHEN 员工升级后调用回滚
- THEN 版本恢复升级前且历史含 rollback 记录
