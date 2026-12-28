from app.employees import roles


# 销售上岗考试金标：纪要 → 期望字段（company, budget）
EXAM_SALES = [
    ("与杭州云杉科技王经理开会，预算12万，希望本月上线，下一步发方案", "杭州云杉科技", "12万"),
    ("宁波海桥贸易李总确认需求，预算8万元，下周决定，下一步约演示", "宁波海桥贸易", "8万"),
    ("苏州恒力制造张工说预算20万，月底签约，下一步走合同", "苏州恒力制造", "20万"),
    ("上海明州零售陈店长预算6万，本月启动，下一步试点一家门店", "上海明州零售", "6万"),
    ("南京青禾教育刘老师预算4.5万，下月上线，下一步发试用账号", "南京青禾教育", "4.5万"),
    ("合肥安途物流赵主管预算15万，Q3交付，下一步现场调研", "合肥安途物流", "15万"),
    ("北京星野集团预算30万，月底决定，下一步高层汇报", "北京星野集团", "30万"),
    ("成都锦官餐饮公司预算5万，下周启动，下一步培训店员", "成都锦官餐饮公司", "5万"),
    ("武汉长江重工制造预算50万，Q4上线，下一步技术评审", "武汉长江重工制造", "50万"),
    ("深圳前海智联科技预算18万，本月签约，下一步法务审合同", "深圳前海智联科技", "18万"),
]

# 上岗考试金标：问题 → 期望引用文档
EXAM = [
    ("买了不喜欢能退吗", "kb-return"), ("退货运费谁出", "kb-return"),
    ("退款多久到账", "kb-refund-time"), ("仅退款审核后多久到账", "kb-refund-time"),
    ("什么时候发货", "kb-shipping"), ("江浙沪几天送达", "kb-shipping"),
    ("质保多久", "kb-warranty"), ("配件质保几个月", "kb-warranty"),
    ("怎么开发票", "kb-invoice"), ("专票要填什么", "kb-invoice"),
    ("优惠券能叠加吗", "kb-coupon"), ("优惠券过期了能补吗", "kb-coupon"),
    ("地址填错了能改吗", "kb-address"), ("已发货还能改地址吗", "kb-address"),
    ("订单能取消吗", "kb-cancel"), ("已发货怎么取消", "kb-cancel"),
    ("安装收费吗", "kb-install"), ("安装师傅多久联系", "kb-install"),
    ("会员有什么权益", "kb-member"), ("积分怎么抵扣", "kb-member"),
]

def role_adapter(template_id):
    return {
        "data_analyst": ("metric_query", roles.metric_answer, roles.EXAM_DATA),
        "content_assistant": ("topic_search", roles.content_draft, roles.EXAM_CONTENT),
        "operations_assistant": ("ops_data_read", roles.ops_draft, roles.EXAM_OPS),
        "finance_assistant": ("invoice_parse", roles.finance_draft, roles.EXAM_FINANCE),
        "admin_assistant": ("policy_search", roles.admin_draft, roles.EXAM_ADMIN),
    }.get(template_id)


def case_count(template_id):
    if template_id == "customer_service":
        return len(EXAM)
    if template_id == "sales_assistant":
        return len(EXAM_SALES)
    return len(role_adapter(template_id)[2])


def evaluate(template_id, call, kb_search, extract_note):
    if template_id == "customer_service":
        for question, expect in EXAM:
            hits = call("kb_search", lambda q=question: kb_search(q))
            got = hits[0]["id"] if hits else None
            yield {"q": question, "expect": expect, "got": got, "ok": got == expect}
    elif template_id == "sales_assistant":
        for note, exp_company, exp_budget in EXAM_SALES:
            got = call("note_extract", lambda n=note: extract_note(n))
            ok = got["company"] == exp_company and got["budget"].startswith(exp_budget.rstrip("万"))
            yield {"q": note, "expect": f"{exp_company}/{exp_budget}",
                   "got": f"{got['company']}/{got['budget']}", "ok": ok}
    else:
        tool, handler, cases = role_adapter(template_id)
        for question, expect in cases:
            draft, citations, _conf = call(tool, lambda q=question: handler(q))
            ok = expect in draft or any(c["id"] == expect for c in citations)
            yield {"q": question, "expect": expect, "got": draft[:40], "ok": ok}
