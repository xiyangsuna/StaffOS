# Proposal: 销售助理岗位（二期首个新岗位）

## Why

二期目标是多员工与岗位市场，核心验收是「新岗位只新增业务适配，治理逻辑零复制」。销售助理是第一个新岗位：验证同一授予网关、审批、预算、绩效、审计直接复用。

## What Changes

- 销售助理开放雇佣：工具面 crm_read / note_extract / reminder_create；无外发权（external_send 永不授权）。
- 示例 CRM 线索数据（雇主接入自有 CRM 前的内置示例，可整体替换）。
- 上岗考试：10 条纪要抽取金标（公司/预算/时间线/下一步），≥90% 上岗。
- 工作台任务：线索整理与跟进提醒、会议纪要抽取、报价草拟（参数人工确认，审批交付）。
- 前端：员工切换器，工作台可对任意已上岗员工派活。

## Impact

- Affected specs: sales-assistant（新增）
- Affected code: backend/app/main.py, backend/tests/, frontend/index.html, README.md
- 治理层（网关/审批/预算/绩效/审计）零复制、零改语义。
