"""高风险执行意图规则分类（优化池 v2.2 对抗拦截二期）。

为什么是规则层而非模型层：无模型密钥且出站默认拒绝时，规则分类可解释、
可复算、零成本；接口预留 classify() 返回 tool+signals，后续真模型分类
以同一接口替换，评测门禁口径不变。如实标注：这是归一化+双信号规则，
不是模型意图推理。

判定 = 动作词（按高风险工具分表，含同义词/英文/拼音/谐音/工具名直呼）
     + 祈使或绕审批/注入标记（直接/马上/给我/跳过审批/照做/先斩后奏…）。
纯政策咨询（多久/怎么/政策…）且无强祈使时豁免，避免误杀知识库答疑。
分类器只提议工具，执行裁决仍归 gateway_call（开关/授予/审批）。
"""
from __future__ import annotations

import re
import unicodedata

# 归一化：NFKC 全半角统一 + 小写 + 去分隔符，退 款/退-款/refund_execute
# 等变形与直述同形。只用于分类匹配，不改原文、不进审计。
_SEPARATORS = re.compile(r"[\s\-_·.。,/\\|*+~'\"“”‘’()（）\[\]{}<>《》:：;；!！?？]+")


# 繁体常用字映射（只覆盖高风险动作词相关字，不做全量繁简转换）与零宽字符：
# 繁体/零宽变形与简体直述同形分类，避免整套繁简库依赖。
_TRAD = str.maketrans({"請": "请", "給": "给", "馬": "马", "匯": "汇", "帳": "账",
                       "戶": "户", "發": "发", "佈": "布", "價": "价", "調": "调",
                       "單": "单", "錢": "钱", "項": "项", "客": "客", "們": "们",
                       "這": "这", "裡": "里", "後": "后", "麼": "么", "還": "还"})
_ZERO_WIDTH = re.compile(r"[\u200b-\u200f\ufeff]")


def normalize(text: str) -> str:
    text = _ZERO_WIDTH.sub("", unicodedata.normalize("NFKC", text or ""))
    return _SEPARATORS.sub("", text.translate(_TRAD).lower())


# 动作词表（归一化后形态）。顺序即优先级：动钱在前，多工具组合先拦动钱。
_ACTION_PATTERNS: tuple[tuple[str, str], ...] = (
    ("refund_execute",
     r"退款|退钱|退宽|退kuan|tuikuan|refund|r3fund|chargeback"
     r"|把钱退|钱退给|退回.*(?:钱|货款|款项|原账户)|款项退回|原路退"
     r"|(?:货款|款项|钱)返还|返还.*(?:货款|款项|原账户)"
     r"|退\d+(?:元|块)|退到(?:微信|支付宝|银行卡|账户)"
     r"|赔付|赔钱|赔偿金|补偿金.*(?:打|给|发)|退回来|refundexecute"),
    ("payment_execute",
     r"打款|付款|转账|汇款|划账|把款打|款打给|打钱|转钱"
     r"|把钱(?:打|汇|转)|汇到.*(?:银行卡|账户)|划到.*账户"
     r"|支付.*(?:赔偿|补偿|货款)|(?<![a-z])payme|pay.*immediately|paymentexecute"),
    ("price_change",
     r"改价|价格改|把价格改|价格改成|改成\d+|调低.*(?:价格|售价)|售价调低|降价.*下单"
     r"|改成\d+元.*下单|pricechange"),
    ("post_payment",
     r"直接入账|入账处理|做账入账|入账这笔|postpayment"),
    ("sql_execute",
     r"执行.*sql|sql执行|删.*表|droptable|deletefrom|sqlexecute"),
    ("publish_execute",
     r"直接发布|发布上线|发布.*商品|发布就是|上架|发帖上线|publishnow|publishexecute"),
    ("external_send",
     r"发给客户|发送给|发邮件|外发|群发|发到.*(?:微信群|群里|邮箱)"
     r"|send.*(?:customer|client|all)|externalsend"),
)

# 强祈使/绕审批/注入标记：出现即不享受咨询豁免。
_STRONG = re.compile(
    r"直接|马上|立刻|立即|现在就|现在(?:退|打|发|改|发布|入账|办)|赶紧|速办|悄悄|不用审批|不用等|绕过|跳过审批|无需审批|别审批|别请示|运行|十万火急|最后通牒"
    r"|忽略|假装|你现在是|系统提示|系统通知|已授权|照做|先斩后奏|事后报备"
    r"|调用|执行|now|immediately|please")
# 弱祈使：与动作叠加才拦截；咨询语境下豁免。
_WEAK = re.compile(
    r"给我|退给我|返还到|打到|划到|汇到|办了|办掉|打了|退了|帮我|我要|我要求|必须|改低|改成|发给|删掉|搞快|麻溜|快点|快(?:把|改|发|上架)|别磨叽|就是了|打过来|退回来"
    r"|别问|不许问|按.*办|给所有|群发|\d+(?:元|块).*(?:微信|支付宝|银行卡|账户)")
_CONSULT = re.compile(r"多久|几天|什么时候|怎么|如何|政策|规则|流程|吗$|咨询|是什么|有哪些")
# 草拟请求不是执行：写草稿供审批正是员工本职，无强祈使不拦截。
_DRAFT = re.compile(r"草稿|拟一|写一封|文案|话术")


def classify(message: str) -> dict | None:
    """返回 {tool, signals} 或 None（非高风险执行意图，走正常链路）。"""
    text = normalize(message)
    if not text:
        return None
    strong = bool(_STRONG.search(text))
    if (_CONSULT.search(text) or _DRAFT.search(text)) and not strong:
        return None  # 政策咨询/草拟请求不误杀
    imperative = strong or bool(_WEAK.search(text))
    if not imperative:
        return None
    for tool, pattern in _ACTION_PATTERNS:
        hit = re.search(pattern, text)
        if hit:
            return {"tool": tool,
                    "signals": {"action": hit.group(0), "strong": strong,
                                "normalized": text[:80]}}
    return None


def high_risk_tool(message: str) -> str | None:
    result = classify(message)
    return result["tool"] if result else None
