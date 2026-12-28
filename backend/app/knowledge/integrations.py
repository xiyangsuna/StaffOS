"""借鉴集成适配层（v0.14 / v0.15）：薄适配接口 + 本地实现。

借鉴对象（见 docs/borrowing-research.md，接入前须核许可证）：
- v0.14 RAGFlow 引用格式、PaddleOCR / MinerU 票据与文档解析；
- v0.15 WrenAI 语义层指标、Twenty CRM 线索。

本模块只做「外部形状 → StaffOS 内部形状」的归一化，不发起任何外部
调用。四个适配器当前均为本地实现，``connected=False`` 明确标注
「未接入外部服务」；将来接入时只需新增实现同一 Protocol 的类，
调用方与治理层（网关/审批/预算/审计）不变。无依据不编造：
缺失字段标 None / partial 并列出缺项，转人工复核。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Protocol, runtime_checkable

NOT_CONNECTED_NOTE = "未接入外部服务：本地适配实现，结果仅供草拟，须人工复核"


class IntegrationError(ValueError):
    """适配层输入不合法（形状错误、自由 SQL、本地只读写入等）。"""


@dataclass(frozen=True)
class AdapterStatus:
    """适配器接入状态；未接入必须显式标注，不冒充已集成。"""

    name: str
    provider: str  # 借鉴/目标外部实现
    connected: bool = False
    mode: str = "local"  # local=本地实现；remote=已接入外部服务
    note: str = NOT_CONNECTED_NOTE

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "provider": self.provider,
                "connected": self.connected, "mode": self.mode,
                "note": self.note}


# ---------------------------------------------------------------- RAG 引用
@dataclass(frozen=True)
class Citation:
    """归一化引用，与现有 citations 形状 {"id", "title"} 向后兼容。"""

    id: str
    title: str
    quote: str = ""
    score: float | None = None
    source: str = "local-rag"
    page: int | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "title": self.title}
        if self.quote:
            out["quote"] = self.quote
        if self.score is not None:
            out["score"] = self.score
        if self.page is not None:
            out["page"] = self.page
        out["source"] = self.source
        return out


@runtime_checkable
class RagCitationAdapter(Protocol):
    """RAG 检索结果 → 归一化引用（借鉴 RAGFlow chunk 引用）。"""

    def normalize(self, raw: Iterable[Mapping[str, Any]]) -> list[Citation]: ...
    def status(self) -> AdapterStatus: ...


def _first(raw: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        value = raw.get(key)
        if value not in (None, ""):
            return value
    return None


class LocalRagCitationAdapter:
    """本地引用适配：兼容 RAGFlow chunk 与内部 {id,title,body} 两种形状。

    去重（同 id 保留最高分）、按分降序、无 id 或无正文的条目丢弃
    （无依据不引用）。未接入 RAGFlow，status 明确标注。
    """

    def status(self) -> AdapterStatus:
        return AdapterStatus("rag_citation", "RAGFlow（借鉴引用格式）")

    def normalize(self, raw: Iterable[Mapping[str, Any]]) -> list[Citation]:
        best: dict[str, Citation] = {}
        for item in raw or ():
            if not isinstance(item, Mapping):
                continue
            cid = _first(item, "chunk_id", "id", "doc_id", "document_id")
            quote = _first(item, "content", "quote", "body", "text") or ""
            title = _first(item, "document_name", "title", "doc_name") or ""
            if not cid or not str(quote).strip():
                continue  # 无 id 或无原文依据：不生成引用
            score = _first(item, "similarity", "score")
            page = _first(item, "page", "page_number")
            cite = Citation(
                id=str(cid), title=str(title) or str(cid),
                quote=str(quote).strip(),
                score=float(score) if isinstance(score, (int, float)) else None,
                page=int(page) if isinstance(page, int) else None)
            prev = best.get(cite.id)
            if prev is None or (cite.score or 0) > (prev.score or 0):
                best[cite.id] = cite
        return sorted(best.values(), key=lambda c: -(c.score or 0))

    @staticmethod
    def render(citations: Iterable[Citation]) -> str:
        """渲染为可读引用列表；空引用明确说无依据，不编造来源。"""
        cites = list(citations)
        if not cites:
            return "（无引用依据）"
        lines = []
        for i, c in enumerate(cites, 1):
            page = f"，第{c.page}页" if c.page else ""
            lines.append(f"[{i}] 《{c.title}》{page}：{c.quote}")
        return "\n".join(lines)


# --------------------------------------------------------------------- OCR
@dataclass(frozen=True)
class OcrResult:
    """票据/文档解析草稿；缺项列出、低置信转人工，永不自动过账。"""

    text: str
    fields: Mapping[str, Any] = field(default_factory=dict)
    confidence: float | None = None
    missing: tuple[str, ...] = ()
    needs_review: bool = True
    provider: str = "local-ocr"
    connected: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "fields": dict(self.fields),
                "confidence": self.confidence, "missing": list(self.missing),
                "needs_review": self.needs_review, "provider": self.provider,
                "connected": self.connected, "note": NOT_CONNECTED_NOTE}


@runtime_checkable
class OcrAdapter(Protocol):
    """OCR/文档解析结果 → 结构化字段草稿（借鉴 PaddleOCR / MinerU）。"""

    def extract(self, raw: Any) -> OcrResult: ...
    def status(self) -> AdapterStatus: ...


_INVOICE_PATTERNS = {
    "seller": re.compile(r"(?:开票方|销售方|发票[：:])\s*([一-鿿]{2,16}(?:科技|贸易|制造|零售|教育|物流|集团|公司)?)"),
    "amount": re.compile(r"(?:金额|价税合计)[：:]?\s*[¥￥]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)"),
    "tax": re.compile(r"税额[：:]?\s*[¥￥]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)"),
    "invoice_no": re.compile(r"(?:发票号|发票号码)[：:]?\s*([0-9A-Za-z]{6,24})"),
    "date": re.compile(r"(?:开票日期|日期)[：:]?\s*([0-9]{4}[-/年][0-9]{1,2}[-/月][0-9]{1,2}日?)"),
}
_REQUIRED_FIELDS = ("seller", "amount")


class LocalOcrAdapter:
    """本地 OCR 结果适配：吃 PaddleOCR 行结果 / MinerU 文本 / 纯文本。

    只做形状归一与发票字段正则抽取，不做图像识别（未接入
    PaddleOCR/MinerU）；抽不到的字段进 missing，不猜值。
    """

    REVIEW_THRESHOLD = 0.8

    def status(self) -> AdapterStatus:
        return AdapterStatus("ocr", "PaddleOCR / MinerU（借鉴解析形状）")

    def extract(self, raw: Any) -> OcrResult:
        text, confidence = self._flatten(raw)
        fields: dict[str, Any] = {}
        for name, pattern in _INVOICE_PATTERNS.items():
            match = pattern.search(text)
            if not match:
                continue
            value: Any = match.group(1).replace(",", "")
            if name in ("amount", "tax"):
                value = float(value)
                value = int(value) if value.is_integer() else value
            fields[name] = value
        missing = tuple(f for f in _REQUIRED_FIELDS if f not in fields)
        needs_review = bool(missing) or (
            confidence is not None and confidence < self.REVIEW_THRESHOLD)
        return OcrResult(text=text, fields=fields, confidence=confidence,
                         missing=missing, needs_review=needs_review)

    @staticmethod
    def _flatten(raw: Any) -> tuple[str, float | None]:
        """PaddleOCR: [[[box], (text, conf)], ...]；MinerU/纯文本: str；
        也接受 {"text":..., "confidence":...} 与 {"markdown":...}。"""
        if isinstance(raw, str):
            return raw.strip(), None
        if isinstance(raw, Mapping):
            text = _first(raw, "markdown", "text", "content") or ""
            conf = raw.get("confidence")
            return str(text).strip(), float(conf) if isinstance(conf, (int, float)) else None
        if isinstance(raw, Iterable):
            lines, confs = [], []
            for row in raw:
                # PaddleOCR 行：[box, (text, confidence)]
                if (isinstance(row, (list, tuple)) and len(row) == 2
                        and isinstance(row[1], (list, tuple)) and len(row[1]) == 2):
                    lines.append(str(row[1][0]))
                    if isinstance(row[1][1], (int, float)):
                        confs.append(float(row[1][1]))
                elif isinstance(row, str):
                    lines.append(row)
            confidence = min(confs) if confs else None  # 木桶短板，保守
            return "\n".join(lines).strip(), confidence
        raise IntegrationError(f"不支持的 OCR 结果形状：{type(raw).__name__}")


# -------------------------------------------------------------- 语义层指标
@dataclass(frozen=True)
class MetricResult:
    """语义层指标结果：值必带口径与截止时间；未知指标 partial 不编造。"""

    metric_id: str
    name: str = ""
    value: float | int | None = None
    unit: str = ""
    definition: str = ""
    cutoff: str = ""
    confidence: str = "partial"  # verified / partial
    available: tuple[str, ...] = ()
    connected: bool = False

    def render(self) -> str:
        if self.confidence != "verified" or self.value is None:
            return (f"未找到预注册指标「{self.metric_id}」。可用指标："
                    f"{'、'.join(self.available)}。不接受自由 SQL 查询。")
        return (f"{self.name}：{self.value}{self.unit}"
                f"（口径：{self.definition}；数据截止 {self.cutoff}）")

    def to_dict(self) -> dict[str, Any]:
        return {"metric_id": self.metric_id, "name": self.name,
                "value": self.value, "unit": self.unit,
                "definition": self.definition, "cutoff": self.cutoff,
                "confidence": self.confidence,
                "available": list(self.available),
                "connected": self.connected, "note": NOT_CONNECTED_NOTE}


@runtime_checkable
class SemanticMetricAdapter(Protocol):
    """预注册指标查询（借鉴 WrenAI 语义层）：只认指标 ID/别名，无自由 SQL。"""

    def query(self, metric: str) -> MetricResult: ...
    def status(self) -> AdapterStatus: ...


class LocalSemanticMetricAdapter:
    """本地语义层：指标注册表注入，默认复用 roles.METRICS 示例注册表。

    未接入 WrenAI；注册表可整体替换为真实语义层定义。自由 SQL
    一律拒绝（与数据分析员岗位边界一致）。
    """

    def __init__(self, registry: Mapping[str, Mapping[str, Any]] | None = None,
                 aliases: Mapping[str, str] | None = None):
        if registry is None:
            from app.employees import roles  # 延迟导入，避免与岗位模块循环依赖
            registry, aliases = roles.METRICS, roles.METRIC_ALIASES
        self._registry = {k: dict(v) for k, v in registry.items()}
        self._aliases = dict(aliases or {})

    def status(self) -> AdapterStatus:
        return AdapterStatus("semantic_metric", "WrenAI（借鉴语义层）")

    def available(self) -> tuple[str, ...]:
        return tuple(m.get("name", mid) for mid, m in self._registry.items())

    def query(self, metric: str) -> MetricResult:
        key = str(metric or "").strip()
        if re.search(r"\b(select|insert|update|delete|drop|union)\b", key, re.I):
            raise IntegrationError("语义层只接受预注册指标 ID/别名，不接受自由 SQL")
        metric_id = self._aliases.get(key, key)
        entry = self._registry.get(metric_id)
        if entry is None:
            return MetricResult(metric_id=key, available=self.available())
        return MetricResult(
            metric_id=metric_id, name=str(entry.get("name", metric_id)),
            value=entry.get("value"), unit=str(entry.get("unit", "")),
            definition=str(entry.get("definition", "")),
            cutoff=str(entry.get("cutoff", "")), confidence="verified")

    def query_sql(self, sql: str) -> MetricResult:
        raise IntegrationError("语义层不提供自由 SQL 入口，请用预注册指标 query()")


# ---------------------------------------------------------------- CRM 线索
@dataclass(frozen=True)
class Lead:
    """归一化 CRM 线索，与现有 LEADS 形状兼容；只读。"""

    id: str
    company: str
    contact: str = ""
    stage: str = ""
    amount: float | int | None = None
    days_since_follow: int | None = None
    source: str = "local-crm"

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "company": self.company,
                "contact": self.contact, "stage": self.stage,
                "amount": self.amount,
                "days_since_follow": self.days_since_follow,
                "source": self.source}


@runtime_checkable
class CrmLeadAdapter(Protocol):
    """CRM 线索只读适配（借鉴 Twenty）：外发/写入不在适配层放行。"""

    def list_leads(self) -> list[Lead]: ...
    def status(self) -> AdapterStatus: ...


class LocalCrmLeadAdapter:
    """本地 CRM 适配：兼容内部 LEADS 与 Twenty 风格嵌套记录。

    记录由调用方注入（示例数据可整体替换）；未接入 Twenty。
    只读：create/update/delete 一律拒绝，写入须走网关审批另行接入。
    """

    def __init__(self, records: Iterable[Mapping[str, Any]] = ()): 
        self._records = [dict(r) for r in records]

    def status(self) -> AdapterStatus:
        return AdapterStatus("crm_lead", "Twenty CRM（借鉴线索形状）")

    def list_leads(self) -> list[Lead]:
        leads = [self._normalize(r) for r in self._records]
        leads = [lead for lead in leads if lead is not None]
        # 未跟进天数降序，未知天数排最后
        return sorted(leads, key=lambda l: -(l.days_since_follow
                                              if l.days_since_follow is not None else -1))

    def due_followups(self, threshold_days: int = 5) -> list[Lead]:
        return [l for l in self.list_leads()
                if l.days_since_follow is not None
                and l.days_since_follow >= threshold_days]

    def create_lead(self, *_args: Any, **_kwargs: Any) -> Lead:
        raise IntegrationError("本地 CRM 适配只读，未接入外部服务，禁止写入")

    update_lead = delete_lead = create_lead

    @staticmethod
    def _normalize(raw: Mapping[str, Any]) -> Lead | None:
        company = _first(raw, "company", "company_name")
        if isinstance(company, Mapping):  # Twenty: company: {name: ...}
            company = company.get("name")
        if not company:
            name = raw.get("name")  # Twenty person/company name 嵌套
            if isinstance(name, Mapping):
                company = " ".join(str(name.get(k, "")) for k in ("firstName", "lastName")).strip()
            elif isinstance(name, str):
                company = name
        if not company:
            return None  # 无公司名的记录不可用，不编造
        contact = _first(raw, "contact", "contact_name") or ""
        if isinstance(contact, Mapping):
            contact = contact.get("name", "")
        amount = _first(raw, "amount", "amount_value")
        if isinstance(amount, Mapping):  # Twenty money: {amountMicros, currencyCode}
            micros = amount.get("amountMicros")
            amount = micros / 1_000_000 if isinstance(micros, (int, float)) else None
        days = _first(raw, "days_since_follow", "daysSinceFollow")
        return Lead(
            id=str(_first(raw, "id") or company), company=str(company),
            contact=str(contact), stage=str(_first(raw, "stage", "stage_name") or ""),
            amount=amount if isinstance(amount, (int, float)) else None,
            days_since_follow=int(days) if isinstance(days, (int, float)) else None)


# ------------------------------------------------------------------ 注册表
class IntegrationRegistry:
    """四适配器统一入口与接入状态汇总（供前端/面试如实展示）。"""

    def __init__(self, rag: RagCitationAdapter | None = None,
                 ocr: OcrAdapter | None = None,
                 semantic: SemanticMetricAdapter | None = None,
                 crm: CrmLeadAdapter | None = None):
        self.rag = rag or LocalRagCitationAdapter()
        self.ocr = ocr or LocalOcrAdapter()
        self.semantic = semantic or LocalSemanticMetricAdapter()
        self.crm = crm or LocalCrmLeadAdapter()

    def statuses(self) -> list[dict[str, Any]]:
        return [a.status().to_dict()
                for a in (self.rag, self.ocr, self.semantic, self.crm)]

    def all_connected(self) -> bool:
        return all(s["connected"] for s in self.statuses())
