# 国外社交平台连接器深接层

## 为什么
雇主要求国外平台都要能对接（TG、X 等很重要）。国际连接器注册表只登记
能力，缺官方 API 适配登记、webhook 接收验签与草稿审批外发链路。

## 做什么
- 12 平台（Telegram/X/Discord/WhatsApp/Slack/YouTube/Reddit/LinkedIn/
  Facebook/Instagram/Threads/Messenger）官方 API 适配登记：base_url、
  认证 env、scope、webhook 验签方式、能力四档、限流备注。
- webhook 接收：Telegram secret token、Slack HMAC+防重放、Meta 家族
  X-Hub-Signature-256+hub.challenge、X CRC+HMAC 验签后归一入收件箱，
  事件幂等去重；未配密钥 503、验签失败 401、不支持验签的平台 501 明说。
- 草稿审批外发红线：员工只产草稿，审批通过只标 approved_pending_manual_send，
  send 端点恒 403（external_send/publish_execute 永不授权，下游零调用）。

## 不做什么
不真连任何平台（无账号/密钥），不抓取、不模拟登录、不自动外发；
真连适配逐平台进优化池。状态诚实 planned/configured_unverified。
