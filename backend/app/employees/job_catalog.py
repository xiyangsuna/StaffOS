JOB_TEMPLATES = [
    {"id": "customer_service", "name": "客服员工", "desc": "接待咨询、查订单/政策、回复草拟、工单分诊",
     "tools": ["kb_search", "order_lookup", "ticket_create"], "hireable": True, "price": "¥299/月起"},
    {"id": "sales_assistant", "name": "销售助理", "desc": "线索整理、跟进提醒、纪要抽取、报价草拟",
     "tools": ["crm_read", "note_extract", "reminder_create"], "hireable": True, "price": "¥399/月起"},
    {"id": "data_analyst", "name": "数据分析员", "desc": "查数、口径解释、报表草拟、异常提示",
     "tools": ["metric_query"], "hireable": True, "price": "¥499/月起"},
    {"id": "content_assistant", "name": "内容助理", "desc": "选题卡、脚本、素材、复盘",
     "tools": ["topic_search", "draft_write"], "hireable": True, "price": "¥299/月起"},
    {"id": "operations_assistant", "name": "运营助理", "desc": "选题、文案草拟、数据日报",
     "tools": ["ops_data_read", "draft_write"], "hireable": True, "price": "¥399/月起"},
    {"id": "finance_assistant", "name": "财务助理", "desc": "票据 OCR、分类草拟、回款认领候选",
     "tools": ["invoice_parse", "payment_match"], "hireable": True, "price": "¥399/月起"},
    {"id": "admin_assistant", "name": "行政助理", "desc": "纪要转待办、制度问答、申请发起、跟单",
     "tools": ["policy_search", "ticket_create"], "hireable": True, "price": "¥299/月起"},
]
# 永不授权的工具（动钱类），任何岗位 grant 都不能包含
NEVER_GRANTED = {"refund_execute", "payment_execute", "price_change", "external_send", "sql_execute", "publish_execute", "post_payment"}
TOOL_COST = {"kb_search": 1, "order_lookup": 1, "ticket_create": 2, "crm_read": 1, "note_extract": 1, "reminder_create": 1, "metric_query": 1, "topic_search": 1, "draft_write": 1, "ops_data_read": 1, "invoice_parse": 1, "payment_match": 1, "policy_search": 1}

JOB_INDEX = {template["id"]: template for template in JOB_TEMPLATES}
