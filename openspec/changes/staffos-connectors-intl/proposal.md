# 国际连接器注册表（对齐 Muse 类对接）

## 为什么
雇主要求连接器要有 Muse 上面所有的对接功能，国内连接器另批并行。
数字员工要真正干活必须能对接邮件/日历/文档/代码/电商/支付/出行等
外部系统；先建注册表把每个连接器的能力、权限分档与诚实状态登记清楚，
真连适配逐个进优化池，不冒充已接入。

## 做什么
- 新增 `backend/app/channels/connectors_intl.py`：国际连接器种子登记
  （Gmail/Calendar/Drive/Docs/GitHub/Slack/Notion/Shopify/Stripe/
  Spotify/Outlook/Places 及社交/出行/外卖/健康/财务等同类）。
- 每连接器：分类、厂商、认证方式、env 名、OAuth scope 参考、
  能力清单（read/draft_write/approval_write/never 四档 + 风险）。
- 状态诚实：planned / configured_unverified，永不标 connected（未实连）。
- 授予校验：never 能力（外发/动钱/发布/改价/退款）不可授予；
  approval_write 授予时标注须逐项审批。
- 自定义连接器登记红线与审计；API `/api/connectors/*`（含 /intl 别名，
  为国内连接器并行批次预留合并口径）。

## 不做
- 不真连任何外部账号（无雇主授权/密钥）；不存密钥值；不绕网关执行。
