# 设计

- 借用：企微/微信客服官方 API（gettoken + message/send、kf/send_msg），
  只写薄适配，不引入 SDK；签名规则沿用 channel.py 已借官方协议。
- 闭环记录存 STATE["channel_loops"] 经 SQLite 单写落盘，阶段机：
  received → drafted(awaiting_approval) → approved/rejected →
  blocked_switch_off/blocked_not_granted/pending_connection/sent/send_failed
  → receipt(delivered/read/failed)。
- 发送唯一入口 gateway_call(external_send, approved=True)：开关默认关
  网关零下游拦截；幂等键 loop+草稿摘要，重复发送不重发不重扣。
- 无 corp secret 时 transport 返回 pending_connection，不假装 sent；
  配置后真实调用官方 API，errcode 非 0 记 send_failed 回执。
- 回滚：关开关即停发（立即生效）；删 router include 即下线闭环端点，
  接收/草拟/审批原链路不受影响。
