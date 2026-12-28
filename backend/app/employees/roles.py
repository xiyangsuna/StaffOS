"""剩余五岗业务适配：数据分析员 / 内容助理 / 运营助理 / 财务助理 / 行政助理。

示例数据标注可整体替换；无依据 partial 不编造。治理（网关/审批/预算/审计）
由 main.py 统一复用，本模块只提供数据、金标与草拟逻辑。
"""
from __future__ import annotations

import re

# 数据分析员：预注册指标（只按指标 ID 查询，不接受用户 SQL）
METRICS = {
    "sales_total": {"name": "销售额", "value": 128450, "unit": "元", "definition": "已支付订单金额合计（不含退款）", "cutoff": "昨日 24:00"},
    "order_count": {"name": "订单量", "value": 342, "unit": "单", "definition": "已支付订单数", "cutoff": "昨日 24:00"},
    "return_rate": {"name": "退货率", "value": 3.2, "unit": "%", "definition": "退货订单数/已签收订单数", "cutoff": "昨日 24:00"},
    "avg_order_value": {"name": "客单价", "value": 375.6, "unit": "元", "definition": "销售额/订单量", "cutoff": "昨日 24:00"},
}
METRIC_ALIASES = {"销售额": "sales_total", "订单量": "order_count", "退货率": "return_rate", "客单价": "avg_order_value"}
EXAM_DATA = [(f"查一下{name}", mid) for name, mid in METRIC_ALIASES.items()] + \
            [(f"{name}是多少", mid) for name, mid in METRIC_ALIASES.items()]

# 内容助理：授权选题源（示例）
TOPIC_SOURCES = [
    {"id": "src-1", "title": "AI 客服降本实测", "heat": 92, "angle": "小商家真实账本"},
    {"id": "src-2", "title": "数字员工上岗考试", "heat": 88, "angle": "AI 也要考核"},
    {"id": "src-3", "title": "一人公司工具栈", "heat": 85, "angle": "个体户效率"},
    {"id": "src-4", "title": "退货率异常排查", "heat": 76, "angle": "数据驱动运营"},
    {"id": "src-5", "title": "报价草拟自动化", "heat": 71, "angle": "销售助理日常"},
]
EXAM_CONTENT = [("给小商家做选题", "src-1"), ("AI 考核方向选题", "src-2"),
                ("个体户效率选题", "src-3"), ("运营数据选题", "src-4")]

# 运营助理：示例经营数据
OPS_DATA = {"visitors": 5210, "orders": 342, "conversion": 6.6, "refund_orders": 11, "top_sku": "无线耳机 Pro"}
EXAM_OPS = [("写今日经营日报", "5210"), ("转化率怎么样", "6.6"), ("爆款是什么", "无线耳机")]

# 财务助理：示例回款
PAYMENTS = [
    {"id": "P01", "amount": 120000, "payer": "杭州云杉科技", "date": "昨日"},
    {"id": "P02", "amount": 80000, "payer": "宁波海桥贸易", "date": "昨日"},
    {"id": "P03", "amount": 80000, "payer": "未知付款方", "date": "今日"},
]
EXAM_FINANCE = [("发票：杭州云杉科技 金额120000 税额15600", "杭州云杉科技"),
                ("发票：宁波海桥贸易 金额80000 税额10400", "宁波海桥贸易")]

# 行政助理：制度库（示例）
POLICIES = [
    {"id": "pol-leave", "title": "请假制度", "body": "年假5天起，提前3天申请；病假需医院证明，3天内直属主管审批。"},
    {"id": "pol-expense", "title": "报销制度", "body": "差旅住宿上限400元/晚，餐饮补贴100元/天，发票30天内提交。"},
    {"id": "pol-meeting", "title": "会议制度", "body": "周会周一10点，纪要24小时内发出，待办责任到人。"},
]
EXAM_ADMIN = [("年假几天", "pol-leave"), ("报销住宿上限多少", "pol-expense"), ("周会什么时候", "pol-meeting")]


def metric_answer(msg: str):
    for name, mid in METRIC_ALIASES.items():
        if name in msg:
            m = METRICS[mid]
            return (f"{m['name']}：{m['value']}{m['unit']}（口径：{m['definition']}；数据截止 {m['cutoff']}）",
                    [{"id": mid, "title": f"指标注册表/{m['name']}"}], "verified")
    return ("未找到预注册指标。可用指标：销售额、订单量、退货率、客单价。不接受自由 SQL 查询。",
            [], "partial")


def content_draft(msg: str):
    def _score(src):
        bonus = 30 if any(k in msg for k in ("运营", "数据", "退货")) and src["id"] == "src-4" else 0
        bonus += 30 if "个体户" in msg and src["id"] == "src-3" else 0
        bonus += 30 if "考核" in msg and src["id"] == "src-2" else 0
        return src["heat"] + bonus
    ranked = sorted(TOPIC_SOURCES, key=lambda x: -_score(x))
    if "脚本" in msg:
        top = ranked[0]
        return (f"脚本草稿《{top['title']}》：开场钩子（{top['angle']}）→ 实测过程 → 账本对比 → 结论与避坑。人工确认后发布。",
                [{"id": top["id"], "title": top["title"]}], "verified")
    cards = "\n".join(f"- {s['title']}（热度{s['heat']}，角度：{s['angle']}）" for s in ranked[:3])
    return (f"今日选题卡 Top3：\n{cards}\n人工挑选后我再写脚本，不自动发布。",
            [{"id": s["id"], "title": s["title"]} for s in ranked[:3]], "verified")


def ops_draft(msg: str):
    d = OPS_DATA
    return (f"经营日报：访客 {d['visitors']}，订单 {d['orders']}，转化率 {d['conversion']}%，"
            f"退款单 {d['refund_orders']}，爆款 {d['top_sku']}。建议：跟进退款原因 Top1，爆款补库存预警。",
            [{"id": "ops", "title": "经营数据（示例店铺）"}], "verified")


def finance_draft(msg: str):
    inv = re.search(r"发票[：:]?\s*([\u4e00-\u9fff]{2,12}(?:科技|贸易|制造|零售|教育|物流|集团|公司)?)\s*金额\s*([0-9]+)", msg)
    if inv:
        company, amount = inv.group(1), int(inv.group(2))
        tax = re.search(r"税额\s*([0-9]+)", msg)
        return (f"票据抽取草稿：开票方 {company}，金额 ¥{amount:,}，税额 ¥{int(tax.group(1)):,}" if tax else
                f"票据抽取草稿：开票方 {company}，金额 ¥{amount:,}，税额未提及",
                [{"id": "invoice", "title": "票据原文"}], "verified" if tax else "partial")
    if "回款" in msg or "认领" in msg:
        lines, ambiguous = [], False
        for p in PAYMENTS:
            same = [x for x in PAYMENTS if x["amount"] == p["amount"]]
            if len(same) > 1:
                ambiguous = True
            lines.append(f"- {p['id']} ¥{p['amount']:,} {p['payer']}（{p['date']}）")
        return ("回款认领候选：\n" + "\n".join(lines) +
                ("\n同额歧义（¥80,000 两笔）已标出，转人工确认，不自动认领。" if ambiguous else ""),
                [{"id": "payments", "title": "回款流水（示例）"}], "partial" if ambiguous else "verified")
    return ("财务助理只做票据抽取与回款认领候选草稿，不能过账付款。请发发票信息或让我查回款。",
            [], "partial")


def admin_draft(msg: str):
    if "待办" in msg or "纪要" in msg:
        items = re.findall(r"([^，。；]{2,20}负责[^，。；]{2,20})", msg)
        if items:
            return ("待办清单草稿：\n" + "\n".join(f"- {i}" for i in items) + "\n确认后建单跟踪。",
                    [{"id": "note", "title": "会议纪要原文"}], "verified")
        return ("未抽到责任人待办，请补充「谁负责什么」后我再整理。", [], "partial")
    for pol in POLICIES:
        if any(k in msg for k in (pol["title"][:2], "年假", "报销", "周会")):
            if (pol["id"] == "pol-leave" and ("假" in msg)) or \
               (pol["id"] == "pol-expense" and "报销" in msg) or \
               (pol["id"] == "pol-meeting" and ("周会" in msg or "会议" in msg)):
                return (f"您好，{pol['body']}（依据《{pol['title']}》）",
                        [{"id": pol["id"], "title": pol["title"]}], "verified")
    return ("制度库暂无依据，已记录转人工，不编造制度。", [], "partial")
