"""圆桌会议最终报告接口：五席专家评审共识 P0 与改进路线，结构化返回。"""
from fastapi import APIRouter

router = APIRouter(prefix="/api/roundtable", tags=["roundtable"])

REPORT = {
    "title": "StaffOS 圆桌会议最终报告",
    "date": "2026-12-26",
    "seats": [
        {"seat": "付费客户", "expert": "Muse", "file": "docs/roundtable/customer.md"},
        {"seat": "顶尖架构师/安全", "expert": "Muse", "file": "docs/roundtable/architect.md"},
        {"seat": "产品/增长", "expert": "Muse", "file": "docs/roundtable/product.md"},
        {"seat": "AI评测/面试官", "expert": "Muse", "file": "docs/roundtable/eval-interviewer.md"},
        {"seat": "客户+产品", "expert": "Qoder GLM-5.4", "file": "docs/roundtable/qoder-glm.md"},
        {"seat": "架构+安全", "expert": "Qoder DeepSeek-V4-Pro", "file": "docs/roundtable/qoder-deepseek.md"},
        {"seat": "评测+前端", "expert": "Qoder MiniMax-M4", "file": "docs/roundtable/qoder-minimax.md", "note": "报告不完整，如实标注"},
        {"seat": "客户+工程师", "expert": "Qoder 旗舰（Ultra）", "file": None, "note": "写文件被拦截，仅尾部结论"},
    ],
    "consensus_p0": [
        {"id": "RT-01", "title": "草稿机锁死：永不外发+逐条审批，没省人头", "seats": ["客户", "产品", "GLM-5.4"]},
        {"id": "RT-02", "title": "无真实数据：示例写死无替换入口，考试开卷同源", "seats": ["客户", "产品", "评测", "GLM-5.4"]},
        {"id": "RT-03", "title": "身份未进主链路：无租户隔离，IDOR 默认", "seats": ["架构", "DeepSeek-V4-Pro", "GLM-5.4"]},
        {"id": "RT-04", "title": "状态双写必分叉、记账非原子、审计不可信", "seats": ["架构", "DeepSeek-V4-Pro"]},
        {"id": "RT-05", "title": "内核名实不符：事件文案非推理循环，关键词路由", "seats": ["架构", "DeepSeek-V4-Pro", "评测"]},
        {"id": "RT-06", "title": "定价三套打架，credits 算不清总账", "seats": ["客户", "产品", "GLM-5.4"]},
        {"id": "RT-07", "title": "无渠道入口（微信/企微/飞书/钉钉）", "seats": ["产品", "客户"]},
        {"id": "RT-08", "title": "评测是算分器：无留出集/对抗集/Judge 实测/CI 门禁", "seats": ["评测"]},
    ],
    "roadmap": [
        {"batch": 1, "name": "地基", "items": ["状态收口 SQLite 单写", "身份进主链路", "记账原子+幂等"]},
        {"batch": 2, "name": "价值", "items": ["客服岗真实数据导入→考试→影子试用", "信任阶梯免审毕业", "定价统一老板语言"]},
        {"batch": 3, "name": "证据", "items": ["留出集+对抗集+Judge 校准", "非作者验收", "渠道入口一个"]},
    ],
    "verdict": "治理叙事真落地，价值与证据未闭环；约 88%，P0 八条待 sang 拍板批次。",
}

@router.get("/report")
def final_report():
    return REPORT

@router.get("/p0")
def consensus_p0():
    return {"count": len(REPORT["consensus_p0"]), "items": REPORT["consensus_p0"]}
