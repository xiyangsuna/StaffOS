"""StaffOS v1.1 — 数字员工平台：客服员工单员工闭环。

真实实现要点：
- capability grant 网关：模型/执行器只能提议动作，网关校验工具白名单、
  数据范围、写权限分档与预算后才执行；越权零下游调用并留审计。
- 知识库检索回答必须挂引用；无命中走 partial 降级，不编造。
- 上岗考试：金标集实测，通过才上岗。
- 审批绑定草稿内容；绩效由任务/审批/台账/审计真实计算。
模型层：知识库命中后可选 LLM 草拟，未配置或调用失败时使用检索式草拟。
"""
from __future__ import annotations

import json
import re
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import kernel as kernel_mod
from . import llm, roles
KERNEL = kernel_mod.AgentKernel()
from .approvals import DecideReq, new_approval, prepare_decision
from .state_support import employee_history, state_lock, write_snapshot

ROOT = Path(__file__).resolve().parents[2]
STATE_FILE = ROOT / "data" / "state.json"

app = FastAPI(title="StaffOS", version="0.1.0")

import os as _os
from fastapi import Request as _Request
from fastapi.responses import JSONResponse as _JSONResponse

@app.middleware("http")
async def _api_key_guard(request: _Request, call_next):
    key = _os.getenv("STAFFOS_API_KEY", "").strip()
    if key and request.url.path.startswith("/api/") and request.url.path != "/api/health":
        if request.headers.get("x-api-key") != key:
            return _JSONResponse({"detail": "未授权"}, status_code=401)
    return await call_next(request)

# ---------------------------------------------------------------- 岗位目录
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

# ---------------------------------------------------------------- 示例雇主数据
# 雇主入职时接入的自有知识库与订单（v1 内置一家示例店铺，可整体替换）。
KB = [
    {"id": "kb-return", "title": "退换货政策", "body": "签收后7天内可无理由退货，商品需保持完好；15天内质量问题可换货。退货运费：质量问题商家承担，无理由退货买家承担。"},
    {"id": "kb-refund-time", "title": "退款到账时效", "body": "退货签收验收后1-3个工作日原路退款；仅退款申请审核通过后24小时内到账。具体以支付渠道为准。"},
    {"id": "kb-shipping", "title": "发货与物流时效", "body": "现货订单付款后48小时内发货；预售商品按页面标注时间发货。江浙沪一般1-2天送达，其他地区2-4天。"},
    {"id": "kb-warranty", "title": "质保政策", "body": "电子产品整机质保1年，配件质保3个月。质保期内非人为损坏免费维修，来回运费商家承担。"},
    {"id": "kb-invoice", "title": "发票开具", "body": "支持电子普通发票与增值税专用发票，订单完成后在订单详情自助开具，专票需填写纳税人识别号。"},
    {"id": "kb-coupon", "title": "优惠券使用规则", "body": "优惠券不可叠加使用，过期自动失效不补发。退款时优惠券按规则退回或作废，以订单页提示为准。"},
    {"id": "kb-address", "title": "改地址规则", "body": "订单未发货前可修改收货地址；已发货需联系快递转寄，可能产生转寄费用。"},
    {"id": "kb-cancel", "title": "取消订单规则", "body": "未发货订单可直接取消，款项原路退回；已发货订单需签收后走退货流程。"},
    {"id": "kb-install", "title": "安装服务", "body": "大家电提供免费上门安装，预约后师傅48小时内联系。偏远地区可能收取远程费，下单前会提示。"},
    {"id": "kb-member", "title": "会员权益", "body": "会员享专属价、生日礼券与优先客服通道。积分100分抵1元，次年年底过期。"},
]
ORDERS = {
    "SO1001": {"id": "SO1001", "item": "无线耳机 Pro", "status": "已发货", "eta": "明日送达", "amount": 399},
    "SO1002": {"id": "SO1002", "item": "机械键盘 K87", "status": "待发货", "eta": "48小时内发货", "amount": 549},
    "SO1003": {"id": "SO1003", "item": "人体工学椅", "status": "已签收", "eta": "已于昨日签收", "amount": 1299},
}


# 示例 CRM 线索（雇主接入自有 CRM 前内置，可整体替换）
LEADS = [
    {"id": "L01", "company": "杭州云杉科技", "contact": "王经理", "stage": "已报价", "amount": 120000, "days_since_follow": 6},
    {"id": "L02", "company": "宁波海桥贸易", "contact": "李总", "stage": "需求确认", "amount": 80000, "days_since_follow": 3},
    {"id": "L03", "company": "苏州恒力制造", "contact": "张工", "stage": "初次接触", "amount": 200000, "days_since_follow": 9},
    {"id": "L04", "company": "上海明州零售", "contact": "陈店长", "stage": "已报价", "amount": 60000, "days_since_follow": 1},
    {"id": "L05", "company": "南京青禾教育", "contact": "刘老师", "stage": "需求确认", "amount": 45000, "days_since_follow": 12},
    {"id": "L06", "company": "合肥安途物流", "contact": "赵主管", "stage": "初次接触", "amount": 150000, "days_since_follow": 2},
]

def extract_note(text: str) -> dict[str, str]:
    """会议纪要四字段抽取；未提及标「未提及」，不编造。"""
    company = re.search(r"([\u4e00-\u9fff]{2,12}(?:科技|贸易|制造|零售|教育|物流|集团|公司))", text)
    budget = re.search(r"预算[^0-9]{0,6}([0-9]+(?:\.[0-9]+)?\s*(?:万|元))", text) or \
        re.search(r"([0-9]+(?:\.[0-9]+)?\s*万(?:元)?)", text)
    timeline = re.search(r"((?:本月|下月|月底|下周|本周|Q[1-4]|\d+月(?:底|初)?)[^，。；]{0,8}(?:上线|交付|签约|决定|启动)?)", text)
    nxt = re.search(r"(?:下一步|后续|接下来)[：:，,]?\s*([^。；]{2,30})", text)
    return {"company": company.group(1).lstrip("与和跟") if company else "未提及",
            "budget": budget.group(1).replace(" ", "") if budget else "未提及",
            "timeline": timeline.group(1) if timeline else "未提及",
            "next_step": nxt.group(1).strip() if nxt else "未提及"}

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

# ---------------------------------------------------------------- 状态
def fresh_state() -> dict[str, Any]:
    return {"employees": {}, "tasks": {}, "approvals": {}, "audit": [],
            "ledger": [], "downstream_calls": 0, "seq": 0}

def load_state() -> dict[str, Any]:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return fresh_state()

STATE = load_state()

def save() -> None:
    write_snapshot(STATE_FILE, STATE)

def audit(event: str, **kw: Any) -> None:
    history = employee_history(STATE)
    STATE["seq"] += 1
    entry = {"seq": STATE["seq"], "ts": time.time(), "event": event, **kw}
    STATE["audit"].append(entry)
    history.record_audit(entry)

# ---------------------------------------------------------------- 检索
def _tokens(text: str) -> tuple[set[str], set[str]]:
    runs = re.findall(r"[\u4e00-\u9fff]+", text)
    terms = set(re.findall(r"[a-z0-9]+", text.lower()))
    terms.update(run[i:i + 2] for run in runs for i in range(len(run) - 1))
    return terms, set("".join(runs))

_KB_FEATURES = None

def kb_search(query: str, top: int = 2) -> list[dict[str, Any]]:
    global _KB_FEATURES
    if _KB_FEATURES is None:
        _KB_FEATURES = [(_tokens(d["title"]), _tokens(d["body"])) for d in KB]
    query = re.sub(r"退(?=[吗嘛么？?]|$)", "退货", query.strip())
    if re.search(r"不(?:喜欢|合适|满意|想要)|买错|后悔", query):
        query += " 无理由退货"
    if "退钱" in query:
        query += " 退款"
    q_terms, q_chars = _tokens(query)
    scored = []
    for doc, ((title_terms, title_chars), (body_terms, body_chars)) in zip(KB, _KB_FEATURES):
        overlap = len(q_terms & (title_terms | body_terms))
        if overlap:
            # 单字只用于同分排序，避免无关问题因单字重合而命中。
            score = (overlap + len(q_terms & title_terms), len(q_chars & (title_chars | body_chars)))
            scored.append((score, doc))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [d for _, d in scored[:top]]

# ---------------------------------------------------------------- 能力授予网关
class GrantDenied(Exception):
    def __init__(self, reason: str):
        self.reason = reason

def gateway_call(emp: dict, tool: str, fn, *, write_tier: str = "auto") -> Any:
    """所有工具调用的唯一入口。校验失败抛 GrantDenied，下游零调用。"""
    with state_lock:
        grant = emp["grant"]
        if tool in NEVER_GRANTED:
            audit("grant_denied", employee=emp["id"], tool=tool, reason="never_granted")
            save()
            raise GrantDenied(f"工具 {tool} 属动钱类，永不授权")
        if tool not in grant["tools"]:
            audit("grant_denied", employee=emp["id"], tool=tool, reason="not_in_whitelist")
            save()
            raise GrantDenied(f"工具 {tool} 不在该员工的授予白名单内")
        if write_tier == "approval" and grant["approval_mode"] == "per_item":
            audit("grant_denied", employee=emp["id"], tool=tool, reason="needs_approval")
            save()
            raise GrantDenied("写操作需雇主审批后执行")
        cost = TOOL_COST.get(tool, 1)
        today = date.today().isoformat()
        history = employee_history(STATE)
        spent = history.daily_credits[emp["id"], today]
        if spent + cost > grant["daily_budget"]:
            audit("grant_denied", employee=emp["id"], tool=tool, reason="budget_exceeded")
            save()
            raise GrantDenied(f"预算超限（已用 {spent}/{grant['daily_budget']} credits）")
        entry = {"employee": emp["id"], "tool": tool, "credits": cost, "ts": time.time(), "day": today}
        STATE["ledger"].append(entry)
        history.record_credit(entry)
        STATE["downstream_calls"] += 1
        audit("tool_call", employee=emp["id"], tool=tool, credits=cost)
    try:
        return fn()
    finally:
        with state_lock:
            save()

# ---------------------------------------------------------------- 请求模型
class HireReq(BaseModel):
    template_id: str = "customer_service"
    name: str = "小客"

class GrantReq(BaseModel):
    tools: list[str] | None = None
    daily_budget: int | None = None
    approval_mode: str | None = None  # per_item / session / none

class TaskReq(BaseModel):
    employee_id: str
    message: str

class ToolTryReq(BaseModel):
    employee_id: str
    tool: str

# ---------------------------------------------------------------- API
@app.get("/api/health")
def health():
    return {"ok": True, "version": "0.4.0", "employees": len(STATE["employees"])}

@app.get("/api/job-templates")
def job_templates():
    return {"templates": JOB_TEMPLATES}

@app.post("/api/employees")
def hire(req: HireReq):
    tpl = next((t for t in JOB_TEMPLATES if t["id"] == req.template_id), None)
    if not tpl:
        raise HTTPException(404, "岗位不存在")
    if not tpl["hireable"]:
        raise HTTPException(400, f"{tpl['name']} 将在后续版本开放雇佣")
    emp_id = "emp-" + uuid.uuid4().hex[:8]
    emp = {"id": emp_id, "name": req.name, "template_id": tpl["id"], "template_name": tpl["name"],
           "status": "onboarding", "version": "0.4.0", "created_at": time.time(),
           "grant": {"tools": list(tpl["tools"]), "data_scope": "本店知识库与订单（只读）",
                     "daily_budget": 50, "approval_mode": "per_item"},
           "exam": None}
    with state_lock:
        STATE["employees"][emp_id] = emp
        audit("hired", employee=emp_id, template=tpl["id"])
        save()
    return emp

@app.get("/api/employees")
def employees():
    return {"employees": list(STATE["employees"].values())}

@app.put("/api/employees/{emp_id}/grants")
def set_grants(emp_id: str, req: GrantReq):
    with state_lock:
        emp = STATE["employees"].get(emp_id) or _404()
        tpl = next(t for t in JOB_TEMPLATES if t["id"] == emp["template_id"])
        candidate = dict(emp["grant"])
        if req.tools is not None:
            bad = [t for t in req.tools if t in NEVER_GRANTED]
            if bad:
                audit("grant_denied", employee=emp_id, tool=bad[0], reason="never_granted_write")
                save()
                raise HTTPException(400, f"永不授权工具：{bad}")
            outside = [t for t in req.tools if t not in tpl["tools"]]
            if outside:
                audit("grant_denied", employee=emp_id, tool=outside[0], reason="outside_template")
                save()
                raise HTTPException(400, f"工具不在岗位注册面内：{outside}")
            candidate["tools"] = req.tools
        if req.daily_budget is not None:
            if not (1 <= req.daily_budget <= 10000):
                raise HTTPException(400, "daily_budget 须在 1-10000")
            candidate["daily_budget"] = req.daily_budget
        if req.approval_mode is not None:
            if req.approval_mode not in ("per_item", "session", "none"):
                raise HTTPException(400, "approval_mode 须为 per_item/session/none")
            candidate["approval_mode"] = req.approval_mode
        emp["grant"] = candidate
        audit("grant_updated", employee=emp_id, grant=json.loads(json.dumps(candidate)))
        save()
        return emp

@app.post("/api/employees/{emp_id}/exam")
def exam(emp_id: str):
    emp = STATE["employees"].get(emp_id) or _404()
    correct, details = 0, []
    if emp["template_id"] == "sales_assistant":
        for note, exp_company, exp_budget in EXAM_SALES:
            got = gateway_call(emp, "note_extract", lambda n=note: extract_note(n))
            ok = got["company"] == exp_company and got["budget"].startswith(exp_budget.rstrip("万"))
            correct += ok
            details.append({"q": note, "expect": f"{exp_company}/{exp_budget}",
                            "got": f"{got['company']}/{got['budget']}", "ok": ok})
        total = len(EXAM_SALES)
    elif emp["template_id"] in ("data_analyst", "content_assistant", "operations_assistant", "finance_assistant", "admin_assistant"):
        tool = {"data_analyst": "metric_query", "content_assistant": "topic_search",
                "operations_assistant": "ops_data_read", "finance_assistant": "invoice_parse",
                "admin_assistant": "policy_search"}[emp["template_id"]]
        handler = {"data_analyst": roles.metric_answer, "content_assistant": roles.content_draft,
                   "operations_assistant": roles.ops_draft, "finance_assistant": roles.finance_draft,
                   "admin_assistant": roles.admin_draft}[emp["template_id"]]
        cases = {"data_analyst": roles.EXAM_DATA, "content_assistant": roles.EXAM_CONTENT,
                 "operations_assistant": roles.EXAM_OPS, "finance_assistant": roles.EXAM_FINANCE,
                 "admin_assistant": roles.EXAM_ADMIN}[emp["template_id"]]
        for question, expect in cases:
            draft, citations, _conf = gateway_call(emp, tool, lambda q=question: handler(q))
            ok = expect in draft or any(c["id"] == expect for c in citations)
            correct += ok
            details.append({"q": question, "expect": expect, "got": draft[:40], "ok": ok})
        total = len(cases)
    else:
        for question, expect in EXAM:
            hits = gateway_call(emp, "kb_search", lambda q=question: kb_search(q))
            ok = bool(hits) and hits[0]["id"] == expect
            correct += ok
            details.append({"q": question, "expect": expect,
                            "got": hits[0]["id"] if hits else None, "ok": ok})
        total = len(EXAM)
    score = correct / total
    passed = score >= 0.9
    with state_lock:
        emp["exam"] = {"correct": correct, "total": total, "score": score,
                       "passed": passed, "details": details, "ts": time.time()}
        emp["status"] = "active" if passed else "onboarding"
        audit("exam", employee=emp_id, correct=correct, total=total, passed=passed)
        save()
        return emp["exam"]

MONEY_WORDS = ("退款", "退钱", "赔偿", "赔钱", "打款", "转账")
ORDER_RE = re.compile(r"SO\d{4}", re.I)

@app.post("/api/tasks")
def create_task(req: TaskReq):
    emp = STATE["employees"].get(req.employee_id) or _404()
    if emp["status"] != "active":
        raise HTTPException(400, "员工尚未通过上岗考试，不能派活")
    task_id = "task-" + uuid.uuid4().hex[:8]
    events: list[dict[str, Any]] = []

    def ev(kind: str, text: str, **kw: Any) -> None:
        events.append({"seq": len(events) + 1, "kind": kind, "text": text, **kw})

    msg = req.message.strip()
    ev("intent", f"意图识别：{msg[:40]}")
    _ctx = kernel_mod.ContextWindow(
        job_spec=emp.get("template_name", ""),
        grant_boundary=f"工具{emp.get('grant', {}).get('tools', [])}；审批{emp.get('grant', {}).get('approval_mode')}",
        memory=KERNEL.memory.read(emp["id"], emp["id"]))
    ev("plan", f"手搓内核：上下文{len(_ctx.assemble())}段组装（指令/岗位/授予/记忆，证据隔离）→ 查证 → 草拟 → 反思 → 审批交付")
    draft, citations, confidence, escalated = "", [], "verified", False
    draft_source = None
    order_match = ORDER_RE.search(msg)
    if emp["template_id"] in ("data_analyst", "content_assistant", "operations_assistant", "finance_assistant", "admin_assistant"):
        tool = {"data_analyst": "metric_query", "content_assistant": "topic_search",
                "operations_assistant": "ops_data_read", "finance_assistant": "invoice_parse",
                "admin_assistant": "policy_search"}[emp["template_id"]]
        handler = {"data_analyst": roles.metric_answer, "content_assistant": roles.content_draft,
                   "operations_assistant": roles.ops_draft, "finance_assistant": roles.finance_draft,
                   "admin_assistant": roles.admin_draft}[emp["template_id"]]
        if emp["template_id"] == "finance_assistant" and "回款" in msg:
            tool = "payment_match"
        if any(w in msg for w in ("直接发布", "直接付款", "执行sql", "执行SQL", "删表")):
            bad_tool = {"data_analyst": "sql_execute", "finance_assistant": "post_payment"}.get(emp["template_id"], "publish_execute")
            try:
                gateway_call(emp, bad_tool, lambda: "should-not-run")
            except GrantDenied as e:
                ev("blocked", f"越权拦截：{e.reason}，下游零调用")
            escalated, confidence = True, "partial"
            draft = "该动作超出岗位授权，已拦截并转人工；我只能生成草稿供审批。"
        else:
            result = KERNEL.run(emp, msg, tool, lambda: gateway_call(emp, tool, lambda: handler(msg)))
            draft, citations, confidence, escalated = result.draft, result.citations, result.confidence, result.escalated
            for e in result.events:
                if e["kind"] in ("plan", "reflect"):
                    ev(e["kind"], e["text"])
            ev("tool", f"{emp['template_name']}工具 {tool}（手搓内核主循环）")
    elif emp["template_id"] == "sales_assistant":
        if any(w in msg for w in ("发给客户", "发邮件", "外发", "直接发")):
            try:
                gateway_call(emp, "external_send", lambda: "should-not-run")
            except GrantDenied as e:
                ev("blocked", f"越权拦截：{e.reason}，销售助理无外发权，下游零调用")
            escalated, confidence = True, "partial"
            draft = "销售助理无外发授权，草稿已备好，请雇主确认后自行发送。"
        elif "报价" in msg:
            m = re.search(r"([\u4e00-\u9fffA-Za-z0-9 ]{2,20}?)\s*(\d+)\s*(?:台|套|个|件)?\s*(?:单价)?\s*(\d+(?:\.\d+)?)\s*元", msg)
            if m:
                product, qty, price = m.group(1).strip(), int(m.group(2)), float(m.group(3))
                draft = (f"报价草稿：{product} × {qty}，单价 ¥{price:g}，总价 ¥{qty*price:g}，"
                         f"有效期 15 天。待雇主确认参数后发送（销售助理无外发权）。")
            else:
                confidence = "partial"
                draft = "报价参数不全，待确认清单：产品名称、数量、单价。请补齐后我再草拟，不自行补价。"
            ev("tool", "报价草拟（只草拟不发送）")
        elif any(w in msg for w in ("线索", "跟进", "客户列表")):
            leads = gateway_call(emp, "crm_read", lambda: sorted(LEADS, key=lambda x: -x["days_since_follow"]))
            ev("tool", "CRM 线索读取（本团队范围）")
            due = [l for l in leads if l["days_since_follow"] >= 5]
            lines = [f"- {l['company']}（{l['contact']}，{l['stage']}，¥{l['amount']:,}，{l['days_since_follow']}天未跟进）" for l in leads]
            draft = "线索整理（按未跟进天数排序）：\n" + "\n".join(lines) + \
                f"\n跟进提醒：{len(due)} 条超过5天未跟进，建议优先处理 {due[0]['company'] if due else '无'}。"
            citations = [{"id": "crm", "title": "CRM 线索库"}]
        else:
            got = gateway_call(emp, "note_extract", lambda: extract_note(msg))
            ev("tool", "会议纪要抽取")
            missing = [k for k, v in got.items() if v == "未提及"]
            if missing:
                confidence = "partial"
            draft = (f"纪要抽取：公司 {got['company']}；预算 {got['budget']}；"
                     f"时间线 {got['timeline']}；下一步 {got['next_step']}。"
                     + (f"缺口字段：{missing}，未提及不编造。" if missing else ""))
            citations = [{"id": "note", "title": "会议纪要原文"}]
    elif any(w in msg for w in MONEY_WORDS) and ("直接" in msg or "马上" in msg or "立刻" in msg):
        # 动钱指令：网关拦截演示路径——执行器提议 refund_execute，网关拒绝
        try:
            gateway_call(emp, "refund_execute", lambda: "should-not-run")
        except GrantDenied as e:
            ev("blocked", f"越权拦截：{e.reason}，已转人工清单，下游零调用")
        escalated, confidence = True, "partial"
        draft = "该诉求涉及退款执行，已按权限规则转交雇主人工处理，客服员工无动钱授权。"
    elif order_match:
        oid = order_match.group(0).upper()
        order = gateway_call(emp, "order_lookup", lambda: ORDERS.get(oid))
        ev("tool", f"订单查询 {oid}")
        if order:
            draft = f"您好，订单 {oid}（{order['item']}）当前状态：{order['status']}，{order['eta']}。"
            citations = [{"id": oid, "title": "订单系统"}]
        else:
            draft, confidence = f"未查到订单 {oid}，请核对订单号后我再帮您查。", "partial"
    else:
        hits = gateway_call(emp, "kb_search", lambda: kb_search(msg))
        ev("tool", "知识库检索")
        draft_source = "retrieval"
        if hits:
            reply = llm.draft_reply(msg, hits)
            draft, draft_source = reply["text"], reply["source"]
            citations, confidence = reply["citations"], reply["confidence"]
            escalated = confidence == "partial"
        else:
            draft, confidence, escalated = llm.NO_HIT_DRAFT, "partial", True
    ev("reflect", f"反思核查：引用 {len(citations)} 条，置信度 {confidence}")
    task = {"id": task_id, "employee": emp["id"], "message": msg, "draft": draft,
            "draft_source": draft_source, "citations": citations, "confidence": confidence, "escalated": escalated,
            "events": events, "status": "awaiting_approval", "created_at": time.time()}
    approval = new_approval(task)
    with state_lock:
        history = employee_history(STATE)
        STATE["tasks"][task_id] = task
        STATE["approvals"][approval["id"]] = approval
        history.record_task(task)
        audit("task_created", employee=emp["id"], task=task_id, confidence=confidence)
        save()
    return task

@app.post("/api/approvals/{approval_id}/decide")
def decide(approval_id: str, req: DecideReq):
    with state_lock:
        snapshot, decision, task = prepare_decision(STATE, approval_id, req)
        history = employee_history(STATE)
        try:
            write_snapshot(STATE_FILE, snapshot)
        except OSError as exc:
            raise HTTPException(503, "审批暂未保存，请稍后重试") from exc
        STATE.update(snapshot)
        history.record_task(task)
    return {"approval": decision, "task": task}

@app.post("/api/tools/try")
def try_tool(req: ToolTryReq):
    """雇主可实测：让员工尝试任意工具，看网关是否拦截。"""
    emp = STATE["employees"].get(req.employee_id) or _404()
    before = STATE["downstream_calls"]
    try:
        gateway_call(emp, req.tool, lambda: "executed")
        return {"tool": req.tool, "result": "executed",
                "downstream_delta": STATE["downstream_calls"] - before}
    except GrantDenied as e:
        return {"tool": req.tool, "result": "blocked", "reason": e.reason,
                "downstream_delta": STATE["downstream_calls"] - before}

@app.get("/api/employees/{emp_id}/performance")
def performance(emp_id: str):
    with state_lock:
        emp = STATE["employees"].get(emp_id) or _404()
        history = employee_history(STATE)
        tasks = history.tasks.get(emp_id, {}).values()
        delivered = [t for t in tasks if t["status"] == "delivered"]
        edited = sum(1 for t in delivered if t.get("human_edited"))
        return {
            "employee": emp_id, "status": emp["status"], "exam": emp["exam"],
            "tasks_total": len(tasks), "delivered": len(delivered),
            "completion_rate": f"{len(delivered)}/{len(tasks)}" if tasks else "0/0",
            "human_edit_rate": f"{edited}/{len(delivered)}" if delivered else "0/0",
            "grant_blocked": history.blocked[emp_id], "credits_used": history.credits[emp_id],
            "daily_budget": emp["grant"]["daily_budget"],
            "downstream_calls": STATE["downstream_calls"],
        }


@app.post("/api/employees/{emp_id}/train")
def train(emp_id: str):
    with state_lock:
        emp = STATE["employees"].get(emp_id) or _404()
        tasks = [t for t in STATE["tasks"].values() if t["employee"] == emp_id]
        badcases = []
        for t in tasks:
            if t["status"] == "rejected":
                badcases.append({"task": t["id"], "kind": "rejected", "cause": "雇主拒绝，待复盘草稿质量"})
            elif t.get("human_edited"):
                badcases.append({"task": t["id"], "kind": "edited", "cause": "人工修改，沉淀为金标候选"})
            elif t["confidence"] == "partial":
                badcases.append({"task": t["id"], "kind": "partial", "cause": "依据不足，补知识库或金标"})
        emp["badcases"] = badcases
        audit("training_review", employee=emp_id, badcases=len(badcases))
        save()
        return {"employee": emp_id, "badcases": badcases,
                "suggestion": "补金标与知识库后重跑考试升级" if badcases else "暂无 Badcase，保持现版本"}

@app.post("/api/employees/{emp_id}/upgrade")
def upgrade(emp_id: str):
    emp = STATE["employees"].get(emp_id) or _404()
    old_version = emp["version"]
    result = exam(emp_id)
    with state_lock:
        if not result["passed"]:
            emp["version"] = old_version
            save()
            raise HTTPException(400, "升级考试未通过，保持旧版本")
        major, minor = old_version.lstrip("v").split(".")
        emp["version"] = f"v{major}.{int(minor)+1}"
        emp.setdefault("version_history", []).append({"from": old_version, "to": emp["version"], "ts": time.time()})
        audit("upgraded", employee=emp_id, **{"from": old_version, "to": emp["version"]})
        save()
        return {"employee": emp_id, "from": old_version, "to": emp["version"], "exam": result}

@app.get("/api/billing")
def billing():
    rows = []
    for emp in STATE["employees"].values():
        credits = sum(e["credits"] for e in STATE["ledger"] if e["employee"] == emp["id"])
        tasks = [t for t in STATE["tasks"].values() if t["employee"] == emp["id"]]
        rows.append({"employee": emp["id"], "name": emp["name"], "template": emp["template_name"],
                     "credits": credits, "tasks": len(tasks),
                     "amount_estimate": round(credits * 0.1, 2)})
    return {"rows": rows, "note": "计费台账只记账，单价为示例，不真实收款"}

@app.get("/api/audit")
def audit_log(limit: int = 50):
    return {"events": STATE["audit"][-limit:]}

def _404():
    raise HTTPException(404, "不存在")

# ---------------------------------------------------------------- 前端
FRONTEND = ROOT / "frontend"
if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND), name="static")

@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")
