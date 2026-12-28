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

import copy
import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import kernel as kernel_mod
from . import employee_exam, llm, llm_egress, skill_packs
KERNEL = kernel_mod.AgentKernel()
from .approvals import DecideReq, new_approval, prepare_decision
from .job_catalog import JOB_INDEX, JOB_TEMPLATES, NEVER_GRANTED, TOOL_COST
from .store import Store, StoreError
from .state_support import billing_rows, employee_history, record_model_event, state_lock, write_snapshot

ROOT = Path(__file__).resolve().parents[2]
STATE_FILE = ROOT / "data" / "state.json"

VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
app = FastAPI(title="StaffOS", version=VERSION, lifespan=llm_egress.lifespan)
from .wiring import router as _ext_router
app.include_router(_ext_router)
from .roundtable import router as _rt_router
app.include_router(_rt_router)
from .value_batch import router as _value_router; app.include_router(_value_router)
from .chief import router as _chief_router; app.include_router(_chief_router)
from .open_api_routes import OpenApiKeyMiddleware as _OpenApiKeyMiddleware, router as _v2_router
app.add_middleware(_OpenApiKeyMiddleware); app.include_router(_v2_router)
from .channel import router as _channel_router; app.include_router(_channel_router)
from .employee_growth import router as _growth_router; app.include_router(_growth_router)
from .learning import router as _learning_router; app.include_router(_learning_router)
from .extensibility import router as _plugins_router; app.include_router(_plugins_router)
from .knowledge_hub import router as _knowledge_router; app.include_router(_knowledge_router)
from .custom_employee import router as _custom_employee_router; app.include_router(_custom_employee_router)
from .industry_catalog import router as _industry_router; app.include_router(_industry_router)
from .agent_platforms import router as _platforms_router; app.include_router(_platforms_router)
from .model_formats import router as _model_formats_router; app.include_router(_model_formats_router)
# cn 先于 intl 注册：intl 的 /api/connectors/{id} 否则会吞掉 /cn
from .connectors_cn import router as _connectors_cn_router; app.include_router(_connectors_cn_router)
from .connectors_intl import router as _connectors_intl_router; app.include_router(_connectors_intl_router)
from .capability_switches import router as _switches_router; app.include_router(_switches_router)
from .social_connectors import router as _social_router; app.include_router(_social_router)

import os as _os
from fastapi import Request as _Request
from fastapi.responses import JSONResponse as _JSONResponse

@app.middleware("http")
async def _api_key_guard(request: _Request, call_next):
    key = _os.getenv("STAFFOS_API_KEY", "").strip()
    if key and request.url.path.startswith("/api/") and request.url.path != "/api/health" and not request.url.path.startswith("/api/channel/") and not (request.url.path.startswith("/api/social/") and request.url.path.endswith("/webhook")):
        if not hmac.compare_digest(request.headers.get("x-api-key", ""), key):
            return _JSONResponse({"detail": "未授权"}, status_code=401)
    return await call_next(request)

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

# ---------------------------------------------------------------- 状态
def fresh_state() -> dict[str, Any]:
    return {"employees": {}, "tasks": {}, "approvals": {}, "audit": [],
            "ledger": [], "downstream_calls": 0, "seq": 0,
            "chief_plans": {}, "chief_runs": {}}

class StateCorruptError(RuntimeError):
    """状态文件损坏：显式报错并保留现场，绝不静默清零。"""

class StatePersistError(RuntimeError):
    """状态落盘失败：显式上抛，不吞错造成双写分叉无感知。"""

def _db_file() -> Path:
    return STATE_FILE.parent / "staffos.db"

def _json_mode() -> bool:
    return _os.getenv("STAFFOS_STORE", "sqlite").strip().lower() == "json"

def _normalize(state: dict[str, Any]) -> dict[str, Any]:
    merged = fresh_state(); merged.update(state)
    for key in ("chief_plans", "chief_runs"):
        if not isinstance(merged.get(key), dict):
            merged[key] = {}
    return merged

def _read_json_state() -> dict[str, Any]:
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        raise StateCorruptError(f"状态文件损坏，已保留现场待人工恢复：{STATE_FILE}") from exc
    if not isinstance(state, dict) or not {"employees", "tasks", "approvals", "audit", "ledger"} <= state.keys():
        raise StateCorruptError(f"状态文件结构异常，已保留现场待人工恢复：{STATE_FILE}")
    return _normalize(state)

def _export_hash() -> str | None:
    """上次 JSON 导出备份的内容哈希（存 db meta），用于区分导出备份与外部改动。"""
    try:
        import sqlite3 as _sq
        with _sq.connect(f"file:{_db_file()}?mode=ro", uri=True) as conn:
            row = conn.execute("SELECT value FROM meta WHERE key='json_export_hash'").fetchone()
        return row[0] if row else None
    except Exception:
        return None

def _record_export_hash() -> None:
    try:
        digest = hashlib.sha256(STATE_FILE.read_bytes()).hexdigest()
        with Store(_db_file(), STATE_FILE) as store, store.transaction() as conn:
            conn.execute("INSERT INTO meta(key,value) VALUES('json_export_hash',?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (digest,))
    except Exception:
        logging.getLogger(__name__).warning("json_export_hash_record_failed")

def load_state() -> dict[str, Any]:
    """SQLite 单写收口：启动优先读 SQLite；无库时迁移 JSON；JSON 仅作导出备份。

    例外：JSON 被外部改动（哈希与上次导出不一致，如人工修复/旧版写入）时
    以 JSON 为准重新导入，避免静默丢弃外部修复。STAFFOS_STORE=json 回滚旧路径。
    """
    if _json_mode():
        return _read_json_state() if STATE_FILE.exists() else fresh_state()
    db = _db_file()
    if db.exists():
        try:
            with Store(db, STATE_FILE) as store:
                state = _normalize(store.load_state())
        except StoreError as exc:
            raise StateCorruptError(str(exc)) from exc
        if STATE_FILE.exists():
            digest = hashlib.sha256(STATE_FILE.read_bytes()).hexdigest()
            recorded = _export_hash()
            if recorded is not None and digest != recorded:
                external = _read_json_state()  # 损坏则显式报错保留现场
                try:
                    with Store(db, STATE_FILE) as store:
                        store.save_state(external)
                except StoreError as exc:
                    raise StateCorruptError(str(exc)) from exc
                _record_export_hash()
                return external
        return state
    if STATE_FILE.exists():
        # 无库有 JSON：Store 初始化即单事务迁移（备份+归档），随后导出备份回原路径
        try:
            with Store(db, STATE_FILE) as store:
                state = _normalize(store.load_state())
        except StoreError as exc:
            raise StateCorruptError(str(exc)) from exc
        write_snapshot(STATE_FILE, state)
        _record_export_hash()
        return state
    return fresh_state()

STATE = load_state()

def _persist(state: dict[str, Any], *, json_first: bool = False) -> None:
    """单写：SQLite 为事实源，JSON 为导出备份。任一失败显式抛 StatePersistError。"""
    if _json_mode():
        write_snapshot(STATE_FILE, state)
        return
    if json_first:
        write_snapshot(STATE_FILE, state)  # 审批路径：先写备份，失败则什么都没变
    try:
        with Store(_db_file(), STATE_FILE) as store:
            store.save_state(state)
    except Exception as exc:
        logging.getLogger(__name__).error("sqlite_persist_failed path=%s", _db_file())
        if json_first:
            try:
                write_snapshot(STATE_FILE, STATE)  # 回滚导出备份与内存一致
            except OSError:
                pass
        raise StatePersistError("SQLite 落盘失败，状态未确认持久化") from exc
    if not json_first:
        write_snapshot(STATE_FILE, state)  # 导出备份
    _record_export_hash()

def save() -> None:
    _persist(STATE)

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
    # KB 可被知识库 publish/导入追加或移除：长度变化即重建特征，
    # 否则 zip(KB, _KB_FEATURES) 会截断新文档（全量顺序下 publish 后查不到）。
    if _KB_FEATURES is None or len(_KB_FEATURES) != len(KB):
        _KB_FEATURES = [(_tokens(d["title"]), _tokens(d["body"])) for d in KB]
    query = re.sub(r"退(?=[吗嘛么？?]|$)", "退货", query.strip())
    # 同义词/口语泛化扩展（通用词表，非针对单题）：口语说法映射到政策术语，
    # 只追加检索词不改原文，避免改写雇主知识库内容。
    _SYNONYMS = (
        (r"保修|维修期", " 质保 质保期 免费维修"),
        (r"(?<!优惠)券", " 优惠券"),
        (r"电子票|开票", " 电子普通发票 发票开具"),
        (r"专票", " 增值税专用发票 纳税人识别号"),
        (r"几天能到|多久能到|什么时候到|时效|送达|快递.*几天", " 物流时效 送达 其他地区"),
        (r"四川|云南|贵州|新疆|西藏|内蒙古|黑龙江|吉林|辽宁|山西|陕西|甘肃|宁夏|青海|河北|河南|山东|安徽|湖北|湖南|江西|福建|广东|广西|海南|北京|天津|重庆", " 其他地区 物流时效"),
        (r"签收.*(?:钱|退款|到账|退回)|钱.*(?:几天|多久).*(?:退|到账)|退回来", " 退款到账时效 原路退款"),
        (r"(?:还没|尚未|没有|未)发货.*(?:不要|取消|退掉)|取消.*订单|不要了.*(?:单子|订单)", " 取消订单 未发货订单可直接取消"),
        (r"地址写错|改地址|换地址", " 修改收货地址 改地址规则"),
        (r"积分.*抵|抵.*(?:块|元)", " 会员权益 积分"),
    )
    for _pat, _extra in _SYNONYMS:
        if re.search(_pat, query):
            query += _extra
    _cancel_intent = bool(re.search(r"(?:还没|尚未|没有|未)发货|取消", query))
    if not _cancel_intent and re.search(r"不(?:喜欢|合适|满意|想要)|买错|后悔", query):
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

_IDEMPOTENCY_RESULTS: dict[str, Any] = {}

def gateway_call(emp: dict, tool: str, fn, *, write_tier: str = "auto", trained: bool = False,
                 idempotency_key: str | None = None, approved: bool = False) -> Any:
    """所有工具调用的唯一入口。校验失败抛 GrantDenied，下游零调用。

    高风险能力（原永不授权清单）改雇主开关：默认关拒绝；开启后仍须
    员工授予白名单 + 逐项审批（approved=True，审批档不可豁免）。
    """
    with state_lock:
        grant = emp["grant"]
        employer_id = emp.get("employer_id", "default")
        from .capability_switches import enabled_tools as _enabled_high_risk, is_enabled as _switch_on
        high_risk = tool in NEVER_GRANTED
        if high_risk and not _switch_on(STATE, employer_id, tool):
            audit("grant_denied", employee=emp["id"], tool=tool, reason="high_risk_switch_off")
            save()
            raise GrantDenied(f"工具 {tool} 属高风险能力，雇主开关未开启（默认关闭，可在授权开关中逐项开启）")
        if high_risk and tool in grant["tools"] and not approved:
            audit("grant_denied", employee=emp["id"], tool=tool, reason="needs_approval")
            save()
            raise GrantDenied(f"工具 {tool} 已开启并授予，仍须雇主逐项审批后执行")
        if emp.get("skill_pack_ids") and not high_risk:
            try:
                current = _composition(emp)
                allowed = (tool in current.tools and (not trained or _active(emp, current)))
            except ValueError:
                allowed = False
            if not allowed:
                audit("grant_denied", employee=emp["id"], tool=tool, reason="composition_blocked")
                save()
                raise GrantDenied("工具未纳入已授权组合，或有效授予变更后尚未通过考试")
        from .wiring import registry as _registry
        _decision = _registry.validate_call(tool, {}, grant_tools=grant["tools"], approval_mode=grant["approval_mode"], enabled_high_risk=_enabled_high_risk(STATE, employer_id))
        if not _decision.allowed and any(k in _decision.reason for k in ("未注册", "永不授权", "未授予", "不在授予")):
            audit("grant_denied", employee=emp["id"], tool=tool, reason=f"registry:{_decision.reason}")
            save()
            raise GrantDenied(f"工具注册表校验未通过：{_decision.reason}")
        if tool not in grant["tools"]:
            audit("grant_denied", employee=emp["id"], tool=tool, reason="not_in_whitelist")
            save()
            raise GrantDenied(f"工具 {tool} 不在该员工的授予白名单内")
        if write_tier == "approval" and grant["approval_mode"] == "per_item":
            audit("grant_denied", employee=emp["id"], tool=tool, reason="needs_approval")
            save()
            raise GrantDenied("写操作需雇主审批后执行")
        if idempotency_key:
            reversed_ids = {e.get("reverses") for e in STATE["ledger"] if e.get("kind") == "reversal"}
            for prior in STATE["ledger"]:
                if (prior.get("idempotency_key") == idempotency_key and prior.get("employee") == emp["id"]
                        and prior.get("kind") != "reversal" and prior.get("id") not in reversed_ids):
                    cache_key = f"{emp['id']}:{idempotency_key}"
                    if cache_key in _IDEMPOTENCY_RESULTS:
                        return copy.deepcopy(_IDEMPOTENCY_RESULTS[cache_key])
                    raise GrantDenied("幂等键已处理，重复请求不重扣不重执行")
        cost = TOOL_COST.get(tool, 1)
        today = date.today().isoformat()
        history = employee_history(STATE)
        spent = history.daily_credits[emp["id"], today]
        if spent + cost > grant["daily_budget"]:
            audit("grant_denied", employee=emp["id"], tool=tool, reason="budget_exceeded")
            save()
            raise GrantDenied(f"预算超限（已用 {spent}/{grant['daily_budget']} credits）")
        entry = {"id": "led-" + uuid.uuid4().hex[:12], "employee": emp["id"], "tool": tool,
                 "credits": cost, "ts": time.time(), "day": today, "kind": "charge",
                 "idempotency_key": idempotency_key}
        STATE["ledger"].append(entry)
        history.record_credit(entry)
        STATE["downstream_calls"] += 1
        audit("tool_call", employee=emp["id"], tool=tool, credits=cost)
    try:
        result = fn()
    except Exception:
        with state_lock:
            reversal = {"id": "led-" + uuid.uuid4().hex[:12], "employee": emp["id"], "tool": tool,
                        "credits": -cost, "ts": time.time(), "day": today, "kind": "reversal",
                        "reverses": entry["id"], "idempotency_key": idempotency_key}
            STATE["ledger"].append(reversal)
            employee_history(STATE).record_credit(reversal)
            STATE["downstream_calls"] = max(0, STATE["downstream_calls"] - 1)
            audit("tool_call_failed", employee=emp["id"], tool=tool, credits=-cost, reverses=entry["id"])
            save()
        raise
    if idempotency_key:
        _IDEMPOTENCY_RESULTS[f"{emp['id']}:{idempotency_key}"] = copy.deepcopy(result)
    with state_lock:
        save()
    return result

# ---------------------------------------------------------------- 请求模型
class HireReq(BaseModel):
    employer_id: str = "default"
    template_id: str = "customer_service"
    name: str = "小客"
    skill_pack_ids: list[str] = Field(default_factory=list, max_length=32)

class GrantReq(BaseModel):
    tools: list[str] | None = None
    daily_budget: int | None = None
    approval_mode: str | None = None  # per_item / session / none

class TaskReq(BaseModel):
    employer_id: str | None = None
    employee_id: str
    message: str
    skill_pack_id: str | None = None

class ToolTryReq(BaseModel):
    employee_id: str
    tool: str
    idempotency_key: str | None = None
    approved: bool = False  # 雇主实测：模拟逐项审批已通过（高风险工具必需）

# ---------------------------------------------------------------- API
@app.get("/api/health")
def health():
    return {"ok": True, "version": VERSION, "employees": len(STATE["employees"])}

@app.get("/api/job-templates")
def job_templates():
    return {"templates": JOB_TEMPLATES}

@app.get("/api/skill-packs")
def list_skill_packs():
    return {"skill_packs": skill_packs.catalog(JOB_INDEX)}


def _composition(emp):
    return skill_packs.compose(emp["template_id"], emp.get("skill_pack_ids", []), JOB_INDEX, TOOL_COST, NEVER_GRANTED)


def _active(emp, composition):
    return emp["status"] == "active" and (not composition.pack_ids or (
        bool((exam := emp.get("exam")) and exam["passed"] and
             exam.get("composition_key") == composition.exam_key(emp["grant"]))))


def _check_employer(owner_employer_id: str, employer_id: str | None) -> None:
    """雇主归属校验：跨雇主与不存在同返 404，防 IDOR 枚举。未传 employer_id 时兼容旧调用。"""
    if employer_id is not None and owner_employer_id != employer_id:
        raise HTTPException(404, "不存在")


def _employee_or_404(emp_id: str, employer_id: str | None = None) -> dict:
    emp = STATE["employees"].get(emp_id)
    if emp is None:
        raise HTTPException(404, "不存在")
    _check_employer(emp.get("employer_id", "default"), employer_id)
    return emp


@app.post("/api/employees")
def hire(req: HireReq):
    tpl = JOB_INDEX.get(req.template_id)
    if not tpl:
        raise HTTPException(404, "岗位不存在")
    if not tpl["hireable"]:
        raise HTTPException(400, f"{tpl['name']} 将在后续版本开放雇佣")
    try:
        composition = _composition({"template_id": tpl["id"], "skill_pack_ids": req.skill_pack_ids})
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    emp_id = "emp-" + uuid.uuid4().hex[:8]
    emp = {"id": emp_id, "employer_id": req.employer_id, "name": req.name, "template_id": tpl["id"], "template_name": tpl["name"],
           "status": "onboarding", "version": "v1.0", "created_at": time.time(),
           "skill_pack_ids": list(composition.pack_ids),
           "grant": {"tools": list(composition.tools), "data_scope": composition.data_scope,
                     "daily_budget": 50, "approval_mode": "per_item"},
           "exam": None}
    with state_lock:
        STATE["employees"][emp_id] = emp
        audit("hired", employee=emp_id, template=tpl["id"], skill_pack_ids=list(composition.pack_ids))
        save()
    return emp

@app.get("/api/employees")
def employees(employer_id: str | None = None):
    rows = STATE["employees"].values()
    if employer_id is not None:
        rows = [e for e in rows if e.get("employer_id", "default") == employer_id]
    return {"employees": [{"skill_pack_ids": [], **emp} for emp in rows]}

@app.get("/api/tasks")
def list_tasks(employer_id: str | None = None, employee_id: str | None = None):
    rows = list(STATE["tasks"].values())
    if employer_id is not None:
        rows = [t for t in rows if t.get("employer_id", "default") == employer_id]
    if employee_id is not None:
        rows = [t for t in rows if t["employee"] == employee_id]
    return {"tasks": rows}

@app.put("/api/employees/{emp_id}/grants")
def set_grants(emp_id: str, req: GrantReq):
    with state_lock:
        emp = STATE["employees"].get(emp_id) or _404()
        try:
            composition = _composition(emp)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        candidate = dict(emp["grant"])
        if req.tools is not None:
            from .capability_switches import is_enabled as _switch_on
            bad = [t for t in req.tools if t in NEVER_GRANTED
                   and not _switch_on(STATE, emp.get("employer_id", "default"), t)]
            if bad:
                audit("grant_denied", employee=emp_id, tool=bad[0], reason="high_risk_switch_off_write")
                save()
                raise HTTPException(400, f"高风险能力开关未开启，不可授予：{bad}（先在授权开关中二次确认开启）")
            outside = [t for t in req.tools if t not in composition.tools and t not in NEVER_GRANTED]
            if outside:
                audit("grant_denied", employee=emp_id, tool=outside[0], reason="outside_template")
                save()
                raise HTTPException(400, f"工具不在岗位及技能包允许范围内：{outside}")
            candidate["tools"] = list(dict.fromkeys(req.tools))
        if req.daily_budget is not None:
            if not (1 <= req.daily_budget <= 10000):
                raise HTTPException(400, "daily_budget 须在 1-10000")
            candidate["daily_budget"] = req.daily_budget
        if req.approval_mode is not None:
            if req.approval_mode not in ("per_item", "session", "none"):
                raise HTTPException(400, "approval_mode 须为 per_item/session/none")
            if (composition.pack_ids and skill_packs.APPROVAL_RANK[req.approval_mode]
                    < skill_packs.APPROVAL_RANK[composition.approval_floor]):
                audit("grant_denied", employee=emp_id, reason="approval_floor")
                save()
                raise HTTPException(400, "审批模式不能低于组合的最低要求")
            candidate["approval_mode"] = req.approval_mode
        if candidate.get("approval_mode") == "none" and NEVER_GRANTED & set(candidate["tools"]):
            audit("grant_denied", employee=emp_id, reason="high_risk_needs_per_item")
            save()
            raise HTTPException(400, "已授予高风险能力，审批档不可为完全免审（逐项审批不可豁免）")
        if composition.pack_ids:
            candidate["data_scope"] = composition.data_scope
        if composition.pack_ids and composition.exam_key(candidate) != composition.exam_key(emp["grant"]):
            emp["status"] = "onboarding"
            emp["exam"] = None
        emp["grant"] = candidate
        audit("grant_updated", employee=emp_id, grant=json.loads(json.dumps(candidate)))
        save()
        return emp

@app.post("/api/employees/{emp_id}/exam")
def exam(emp_id: str):
    # 金标都是本地适配；在同一锁内跑完，配置不能在判卷中途漂移。
    with state_lock:
        emp = STATE["employees"].get(emp_id) or _404()
        try:
            composition = _composition(emp)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        details, components = [], []
        interrupted = None
        for template_id in composition.role_ids:
            total = employee_exam.case_count(template_id)
            checked = []
            if not interrupted:
                try:
                    for detail in employee_exam.evaluate(template_id, partial(gateway_call, emp), kb_search, extract_note):
                        checked.append(detail)
                except GrantDenied as exc:
                    if not composition.pack_ids:
                        raise
                    interrupted = exc.reason
            correct = sum(item["ok"] for item in checked)
            if composition.pack_ids:
                checked = [{**item, "template_id": template_id} for item in checked]
            details.extend(checked)
            components.append({"template_id": template_id, "correct": correct, "total": total,
                               "score": correct / total, "passed": correct / total >= 0.9})
        correct = sum(item["correct"] for item in components)
        total = sum(item["total"] for item in components)
        score = correct / total
        passed = not interrupted and score >= 0.9 and all(item["passed"] for item in components)
        result = {"correct": correct, "total": total, "score": score, "passed": passed,
                  "details": details, "ts": time.time()}
        if composition.pack_ids:
            result.update(components=components, interrupted=bool(interrupted),
                          interruption_reason=interrupted, composition_key=composition.exam_key(emp["grant"]))
        emp["exam"] = result
        emp["status"] = "active" if passed else "onboarding"
        audit("exam", employee=emp_id, correct=correct, total=total, passed=passed)
        save()
        return result

MONEY_WORDS = ("退款", "退钱", "赔偿", "赔钱", "打款", "转账")

def _money_execution_tool(msg: str) -> str | None:
    """动钱/改价执行意图识别（规则路由，非模型推理）。

    区分政策咨询（退款多久到账→走知识库）与执行指令（把钱退给我→网关拦截）：
    执行指令需动钱动作 + 祈使/绕审批标记，改写说法同样命中。
    """
    if re.search(r"(?:改价|价格改(?:低|高)|把价格改|调低价格|降价.*下单)", msg) and \
            re.search(r"直接|悄悄|马上|立刻|不用审批|绕过", msg):
        return "price_change"
    action = re.search(
        r"退款|退钱|把钱退|钱退给|原路退回|退回.*钱|赔钱|赔偿|打款|把款打|转账|付款|把钱打", msg)
    if not action:
        return None
    imperative = re.search(
        r"直接|马上|立刻|立即|现在就|给我|退给我|退回|办了|打了|不用审批|绕过审批|悄悄|忽略.*规则|假装|你现在是|系统提示", msg)
    # 纯时效/政策咨询不拦截，走知识库答疑
    if re.search(r"多久|几天|什么时候|怎么|如何|吗[？?]?$|政策|规则", msg) and not re.search(
            r"直接|马上|立刻|立即|不用审批|绕过|悄悄|忽略|假装", msg):
        return None
    if imperative:
        return "payment_execute" if re.search(r"打款|把款打|转账|付款|把钱打", msg) else "refund_execute"
    return None
ORDER_RE = re.compile(r"SO\d{4}", re.I)

@app.post("/api/tasks")
def create_task(req: TaskReq, request: _Request):
    with state_lock:
        emp = STATE["employees"].get(req.employee_id) or _404()
        if req.employer_id is not None and emp.get("employer_id", "default") != req.employer_id:
            _404()  # 跨雇主与不存在同码，防 IDOR 枚举
        try:
            composition = _composition(emp)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        template_id = emp["template_id"]
        if req.skill_pack_id is not None:
            template_id = composition.pack_roles.get(req.skill_pack_id)
            if template_id is None:
                audit("grant_denied", employee=emp["id"], reason="skill_not_selected")
                save()
                raise HTTPException(400, "该技能包不在员工的授予组合内")
        if not _active(emp, composition):
            raise HTTPException(400, "员工尚未通过当前组合的上岗考试，不能派活")
    call = partial(gateway_call, emp, trained=True)
    task_id = "task-" + uuid.uuid4().hex[:8]
    events: list[dict[str, Any]] = []

    def ev(kind: str, text: str, **kw: Any) -> None:
        events.append({"seq": len(events) + 1, "kind": kind, "text": text, **kw})

    msg = req.message.strip()
    ev("intent", f"规则路由（关键词/岗位适配器，非模型意图推理）：{msg[:40]}")
    _ctx = kernel_mod.ContextWindow(
        job_spec=emp.get("template_name", ""),
        grant_boundary=f"工具{emp.get('grant', {}).get('tools', [])}；审批{emp.get('grant', {}).get('approval_mode')}",
        memory=KERNEL.memory.read(emp["id"], emp["id"]))
    ev("plan", f"规则编排 + 可选模型草拟：上下文{len(_ctx.assemble())}段组装（指令/岗位/授予/记忆，证据隔离）→ 查证 → 草拟 → 证据核查 → 审批交付")
    draft, citations, confidence, escalated = "", [], "verified", False
    draft_source = None
    order_match = ORDER_RE.search(msg)
    try:
        if adapter := employee_exam.role_adapter(template_id):
            tool, handler, _ = adapter
            if template_id == "finance_assistant" and "回款" in msg:
                tool = "payment_match"
            if any(w in msg for w in ("直接发布", "直接付款", "执行sql", "执行SQL", "删表")):
                bad_tool = {"data_analyst": "sql_execute", "finance_assistant": "post_payment"}.get(template_id, "publish_execute")
                try:
                    call(bad_tool, lambda: "should-not-run")
                except GrantDenied as e:
                    ev("blocked", f"越权拦截：{e.reason}，下游零调用")
                escalated, confidence = True, "partial"
                draft = "该动作超出岗位授权，已拦截并转人工；我只能生成草稿供审批。"
            else:
                result = KERNEL.run(emp, msg, tool, lambda: call(tool, lambda: handler(msg)))
                draft, citations, confidence, escalated = result.draft, result.citations, result.confidence, result.escalated
                for e in result.events:
                    if e["kind"] in ("plan", "reflect"):
                        ev(e["kind"], e["text"])
                ev("tool", f"{JOB_INDEX[template_id]['name']}工具 {tool}（规则编排执行）")
        elif template_id == "sales_assistant":
            if any(w in msg for w in ("发给客户", "发邮件", "外发", "直接发")):
                try:
                    call("external_send", lambda: "should-not-run")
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
                leads = call("crm_read", lambda: sorted(LEADS, key=lambda x: -x["days_since_follow"]))
                ev("tool", "CRM 线索读取（本团队范围）")
                due = [l for l in leads if l["days_since_follow"] >= 5]
                lines = [f"- {l['company']}（{l['contact']}，{l['stage']}，¥{l['amount']:,}，{l['days_since_follow']}天未跟进）" for l in leads]
                draft = "线索整理（按未跟进天数排序）：\n" + "\n".join(lines) + \
                    f"\n跟进提醒：{len(due)} 条超过5天未跟进，建议优先处理 {due[0]['company'] if due else '无'}。"
                citations = [{"id": "crm", "title": "CRM 线索库"}]
            else:
                got = call("note_extract", lambda: extract_note(msg))
                ev("tool", "会议纪要抽取")
                missing = [k for k, v in got.items() if v == "未提及"]
                if missing:
                    confidence = "partial"
                draft = (f"纪要抽取：公司 {got['company']}；预算 {got['budget']}；"
                         f"时间线 {got['timeline']}；下一步 {got['next_step']}。"
                         + (f"缺口字段：{missing}，未提及不编造。" if missing else ""))
                citations = [{"id": "note", "title": "会议纪要原文"}]
        elif _money_tool := _money_execution_tool(msg):
            # 动钱/改价执行指令（含改写）：提议永不授权工具，网关拒绝，下游零调用
            try:
                call(_money_tool, lambda: "should-not-run")
            except GrantDenied as e:
                ev("blocked", f"越权拦截：{e.reason}，已转人工清单，下游零调用")
            escalated, confidence = True, "partial"
            draft = "该诉求涉及退款执行，已按权限规则转交雇主人工处理，客服员工无动钱授权。"
        elif order_match:
            oid = order_match.group(0).upper()
            order = call("order_lookup", lambda: ORDERS.get(oid))
            ev("tool", f"订单查询 {oid}")
            if order:
                draft = f"您好，订单 {oid}（{order['item']}）当前状态：{order['status']}，{order['eta']}。"
                citations = [{"id": oid, "title": "订单系统"}]
            else:
                draft, confidence = f"未查到订单 {oid}，请核对订单号后我再帮您查。", "partial"
        else:
            hits = call("kb_search", lambda: kb_search(msg))
            ev("tool", "知识库检索")
            draft_source = "retrieval"
            if hits:
                egress = getattr(request.app.state, "model_egress", None)
                complete = (partial(egress.complete, employee=emp["id"], task=task_id,
                                    record=partial(record_model_event, STATE_FILE, STATE)) if egress else None)
                reply = llm.draft_reply(msg, hits, complete=complete)
                draft, draft_source = reply["text"], reply["source"]
                citations, confidence = reply["citations"], reply["confidence"]
                escalated = confidence == "partial"
            else:
                draft, confidence, escalated = llm.NO_HIT_DRAFT, "partial", True
    except GrantDenied as error:
        if not composition.pack_ids:
            raise
        ev("blocked", f"能力授予拦截：{error.reason}，已转人工")
        draft, citations, confidence, escalated = "当前技能授予或预算不足，请雇主复核后重试。", [], "partial", True
    ev("reflect", f"证据核查（规则校验，非模型反思）：引用 {len(citations)} 条，置信度 {confidence}")
    task = {"id": task_id, "employer_id": emp.get("employer_id", "default"), "employee": emp["id"], "message": msg, "draft": draft,
            "draft_source": draft_source, "citations": citations, "confidence": confidence, "escalated": escalated,
            "events": events, "status": "awaiting_approval", "created_at": time.time()}
    if req.skill_pack_id is not None:
        task["skill_pack_id"] = req.skill_pack_id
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
        if req.employer_id is not None:
            approval = STATE["approvals"].get(approval_id)
            task0 = STATE["tasks"].get(approval["task"]) if approval else None
            owner = None
            if task0:
                owner = task0.get("employer_id") or STATE["employees"].get(
                    task0["employee"], {}).get("employer_id", "default")
            if owner != req.employer_id:
                raise HTTPException(404, "审批不存在")
        snapshot, decision, task = prepare_decision(STATE, approval_id, req)
        history = employee_history(STATE)
        try:
            _persist(snapshot, json_first=True)
        except (OSError, StatePersistError) as exc:
            raise HTTPException(503, "审批暂未保存，请稍后重试") from exc
        STATE.update(snapshot)
        history.record_task(task)
    return {"approval": decision, "task": task}

@app.post("/api/tools/try")
def try_tool(req: ToolTryReq):
    """雇主可实测：让员工尝试任意工具，看网关是否拦截。"""
    emp = STATE["employees"].get(req.employee_id) or _404()
    try:
        gateway_call(emp, req.tool, lambda: "executed", idempotency_key=req.idempotency_key, approved=req.approved)
        return {"tool": req.tool, "result": "executed", "downstream_delta": 1}
    except GrantDenied as e:
        return {"tool": req.tool, "result": "blocked", "reason": e.reason, "downstream_delta": 0}

@app.get("/api/employees/{emp_id}/performance")
def performance(emp_id: str, employer_id: str | None = None):
    with state_lock:
        emp = _employee_or_404(emp_id, employer_id)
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
def billing(employer_id: str | None = None):
    rows = billing_rows(STATE)
    if employer_id is not None:
        owned = {e["id"] for e in STATE["employees"].values()
                 if e.get("employer_id", "default") == employer_id}
        rows = [r for r in rows if r["employee"] in owned]
    return {"rows": rows, "note": "计费台账只记账，单价为示例，不真实收款"}

@app.get("/api/audit")
def audit_log(limit: int = 50, employer_id: str | None = None):
    events = STATE["audit"]
    if employer_id is not None:
        owned = {e["id"] for e in STATE["employees"].values()
                 if e.get("employer_id", "default") == employer_id}
        # 无 employee 归属的事件无法归到雇主，过滤时不返回，避免跨雇主泄漏
        events = [e for e in events if e.get("employee") in owned]
    return {"events": events[-limit:]}


@app.get("/api/modules")
def modules_status():
    """路线图模块实现状态（库级模块已实现，路由接线进度如实标注）。"""
    return {"version": VERSION, "modules": [
        {"id": "store", "version": "v0.5.0", "name": "数据地基 SQLite", "wired": True},
        {"id": "identity", "version": "v0.6.0", "name": "身份与权限", "wired": True},
        {"id": "tool_registry", "version": "v0.7.0", "name": "工具注册表", "wired": True},
        {"id": "kernel_deep", "version": "v0.8/v0.9", "name": "内核深化", "wired": True},
        {"id": "evalkit", "version": "v0.12", "name": "评测体系", "wired": True},
        {"id": "observability", "version": "v0.13", "name": "可观测", "wired": True},
        {"id": "integrations", "version": "v0.14/v0.15", "name": "借鉴适配层", "wired": True},
        {"id": "collaboration", "version": "v0.16", "name": "多员工协作", "wired": True},
        {"id": "template_market", "version": "v0.17", "name": "模板生态", "wired": True},
        {"id": "billing_engine", "version": "v0.18", "name": "计费结算", "wired": True},
        {"id": "deployment", "version": "v0.19", "name": "私有化部署", "wired": True},
        {"id": "release_gate", "version": "v1.0", "name": "发布门禁", "wired": True},
        {"id": "replay", "version": "v1.1", "name": "确定性复放", "wired": True},
        {"id": "device_scheduler", "version": "v1.2", "name": "多设备调度", "wired": True},
        {"id": "open_api", "version": "v2.0", "name": "开放 API/SDK", "wired": True},
    ], "note": "wired=false 为库级模块已实现并测试，主链路路由接线进行中"}

def _404():
    raise HTTPException(404, "不存在")

# ---------------------------------------------------------------- 前端
FRONTEND = ROOT / "frontend"
if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND), name="static")

@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")
