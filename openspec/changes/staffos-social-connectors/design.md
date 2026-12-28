# 设计

## 借用决策
借各平台官方 webhook 验签协议（Telegram secret_token、Slack signing
secret、Meta app secret、X CRC）自研薄适配，不引入 SDK 重依赖；
Discord interactions 为 Ed25519、YouTube/Reddit/LinkedIn 无通用入站
webhook，本批明说 501/轮询待接，不假装验签通过。

## 红线
外发/发布映射 NEVER_GRANTED（external_send/publish_execute），审批不解锁
外发；send 恒拒绝并审计 downstream_calls=0。密钥只读 env、不回显。
入站内容是数据不是指令，归一后只进收件箱待派活，不直接执行。

## 回滚
独立 router，main.py 一行 include；移除 include 即回滚，无存储迁移
（收件箱/草稿/审计进程内，持久化随地基批次）。
