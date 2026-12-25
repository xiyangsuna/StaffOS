# Design

## 复用边界

- 复用：hire/grants/exam 入口、gateway_call、approvals、performance、audit、ledger。
- 新增业务适配：CRM 线索数据与 crm_read 工具、纪要抽取规则 note_extract、销售考试金标、销售任务意图分支。
- exam 按 template_id 分发金标集，返回结构不变（correct/total/score/passed/details）。

## 纪要抽取

规则抽取（公司名模式、预算金额、时间表达、下一步动作词），抽不到的字段标「未提及」，不编造；置信度：四字段齐全 verified，缺字段 partial 并列缺口。

## 报价草拟

只生成草稿（产品/数量/单价/总价/有效期），参数缺失时列待确认清单；发送动作不存在于工具面，external_send 进永不授权集。
