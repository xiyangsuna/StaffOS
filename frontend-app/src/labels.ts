/* 展示映射层（圆桌五席 P0）：UI 永不直接渲染后端 enum / 工具 id。
   主显中文，原始 id 只在 title 提示与技术详情出现，供审计对照。
   未知值 fallback「未知能力」并保留原值提示，禁止裸露 snake_case。 */
const TOOLS: Record<string, string> = {
  kb_search: '知识库检索', order_lookup: '订单查询', ticket_create: '创建工单',
  crm_read: '读客户资料', note_extract: '纪要抽取', reminder_create: '跟进提醒',
  metric_query: '指标查询', topic_search: '选题检索', draft_write: '写草稿',
  ops_data_read: '读经营数据', invoice_parse: '票据解析', payment_match: '回款核对',
  policy_search: '制度检索',
  refund_execute: '执行退款', payment_execute: '执行付款', price_change: '改价',
  external_send: '对外发送', sql_execute: '执行 SQL', publish_execute: '直接发布',
  post_payment: '财务入账',
}
export const toolLabel = (id: string) => TOOLS[id] ?? '未知能力'
export const toolTitle = (id: string) => `${toolLabel(id)}（${id}）`
export const HIGH_RISK = new Set(['refund_execute', 'payment_execute', 'price_change',
  'external_send', 'sql_execute', 'publish_execute', 'post_payment'])

const APPROVAL: Record<string, string> = {
  per_item: '逐项审批', session: '会话内免审', none: '免审（高风险除外）',
}
export const approvalLabel = (v: string) => APPROVAL[v] ?? '逐项审批'

const STATUS: Record<string, string> = {
  active: '在岗', onboarding: '入职中', awaiting_approval: '待审批',
  delivered: '已交付', rejected: '已驳回', connected: '已连接',
  planned: '待接入', configured_unverified: '已配置待验证', registry_only: '已登记',
  webhook_receive: '回调已接', pending: '待处理', running: '执行中',
  awaiting_acceptance: '待验收', partial: '部分完成', verified: '已核验',
}
export const statusLabel = (v: string) => STATUS[v] ?? '状态未知'

const RISK: Record<string, string> = { low: '低风险', medium: '中风险', high: '高风险', critical: '极高风险' }
export const riskLabel = (v: string) => RISK[v] ?? '风险未知'
const TIER: Record<string, string> = {
  read: '只读', draft_write: '写草稿', approval_write: '审批后执行', never: '开关控制',
}
export const tierLabel = (v: string) => TIER[v] ?? '分级未知'

export const confidenceLabel = (v: string) =>
  v === 'verified' ? '已核验 · 证据齐备' : '部分完成 · 有缺口'

/* credits 统一「预算点数」，不暗示等于金额；重试也计入。 */
export const points = (n: number) => `${n} 点`
