# channel-loop 规格

## Requirement: 渠道闭环全链
系统 SHALL 把渠道入站消息建成闭环记录，串联草拟、审批、发送与回执，
每阶段状态可查、留审计。

### Scenario: 接收到草拟
- WHEN 企微文本消息验签通过并派活
- THEN 生成闭环记录，阶段 drafted，关联 run/task/员工与草稿引用

### Scenario: 开关默认关不发送
- WHEN 草稿已审批但 external_send 开关未开启时请求发送
- THEN 回执 blocked_switch_off，下游零调用

### Scenario: 未审批不发送
- WHEN 草稿仍待审批时请求发送
- THEN 拒绝发送（409），下游零调用

### Scenario: 三者齐才发送并记回执
- WHEN 开关开启、员工已授予 external_send、草稿已逐项审批
- THEN 经网关发送，记 sent 回执；重复发送幂等不重发

### Scenario: 无真实账号不冒充
- WHEN 未配置渠道 secret
- THEN 回执 pending_connection，sent=false
