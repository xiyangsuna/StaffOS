"""各行各业数字员工目录：行业 → 岗位 → SOP 流程模板 + 工具权限 + 考试要点。

为什么：数字员工范围从电商七岗扩大到社会各行各业（软件开发/销售/技术研发/
法务/人力/教育/医疗辅助/制造/零售/物流等）。每岗给出行业最适合的 SOP：
接单确认 → 取证核查 → 草拟产出 → 人工审批 → 复盘沉淀，写动作默认草稿、
审批后才生效，永不授权工具（动钱/外发/发布/直连 SQL）任何行业都不授予。

边界（如实标注）：
- 本目录是岗位模板与 SOP 定义层，不等于每岗已接真实业务系统；工具标注
  status=builtin（现有网关工具）/planned（待接适配器），planned 不冒充可用。
- 医疗/法务/财务等强监管岗只做辅助草拟与信息整理，不做诊断/法律意见/
  记账结论，终审必须持证真人。
- 自定义数字员工可基于本目录模板改名/改 SOP/改权限（customizable 字段），
  红线不可改；自定义定义与雇佣链路的深接在后续批次。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.employees.job_catalog import NEVER_GRANTED, TOOL_COST

router = APIRouter(prefix="/api/industries", tags=["industries"])

# 工具权限分级：read 只读 / draft 草稿写（审批后生效）/ approval_write 审批写
_ACCESS_LABEL = {"read": "只读", "draft": "草稿写·审批生效",
                 "approval_write": "写·逐项审批"}


def _tool(name: str, access: str) -> dict[str, Any]:
    assert name not in NEVER_GRANTED, f"永不授权工具不得授予: {name}"
    return {"name": name, "access": access, "access_label": _ACCESS_LABEL[access],
            "status": "builtin" if name in TOOL_COST else "planned",
            "cost": TOOL_COST.get(name)}


def _sop(steps: list[tuple[str, str, str, bool]]) -> list[dict[str, Any]]:
    """SOP 步骤：(步骤名, 动作, 产出, 是否需人工审批)。"""
    return [{"seq": i + 1, "name": n, "action": a, "output": o,
             "needs_approval": ap} for i, (n, a, o, ap) in enumerate(steps)]


def _role(rid: str, name: str, desc: str, sop: list, tools: list,
          exam: list[str], kpis: list[str], redlines: list[str]) -> dict[str, Any]:
    return {"id": rid, "name": name, "desc": desc, "sop": _sop(sop),
            "tools": [_tool(t, a) for t, a in tools],
            "exam_points": exam, "kpis": kpis, "redlines": redlines,
            "never_granted": sorted(NEVER_GRANTED),
            "customizable": ["name", "desc", "sop", "tools", "exam_points",
                             "budget", "approval_mode"],
            "hireable": False,
            "hireable_note": "目录模板：选岗后按 SOP 配置工具/考试再上岗，"
                             "未接真实业务系统的工具标注 planned"}


def _ind(iid: str, name: str, desc: str, roles: list) -> dict[str, Any]:
    return {"id": iid, "name": name, "desc": desc, "roles": roles}


_S = lambda a, b, c, d, e: [  # noqa: E731 标准五步骨架，各岗填行业动作
    ("接单确认", a, "任务契约（目标/产物/验收/预算）", False),
    ("取证核查", b, "带来源引用的证据清单", False),
    ("草拟产出", c, "草稿产物（未生效）", False),
    ("人工审批", d, "审批结论与修改记录", True),
    ("复盘沉淀", e, "Badcase/经验入员工记忆", False)]

INDUSTRIES: list[dict[str, Any]] = [
    _ind("software", "软件开发", "需求到交付的研发全链路辅助", [
        _role("software_engineer", "软件开发工程师", "读代码、定位问题、草拟补丁与测试",
              _S("复述需求与验收标准，确认改动范围", "读仓库结构与相关代码，定位根因并引用文件行",
                 "草拟最小补丁+单元测试，说明影响面", "真人 review 后合并，禁止直推主干",
                 "沉淀根因与回归用例"),
              [("kb_search", "read"), ("draft_write", "draft"), ("ticket_create", "draft")],
              ["能定位根因而非猜测", "补丁最小化且带测试", "不硬编码密钥/模型"],
              ["一次通过率", "回归缺陷数", "平均修复时长"],
              ["不直推生产", "不删库/不改生产配置", "密钥不入代码"]),
        _role("qa_engineer", "测试工程师", "用例设计、回归执行、缺陷归因",
              _S("确认测试范围与风险等级", "读需求与历史缺陷，列覆盖矩阵",
                 "草拟用例与自动化脚本", "真人确认后纳入回归集", "缺陷归因入题库"),
              [("kb_search", "read"), ("draft_write", "draft"), ("ticket_create", "draft")],
              ["边界/异常覆盖", "缺陷可复现步骤", "评测门禁意识"],
              ["缺陷漏检率", "用例通过率", "回归时长"],
              ["不改生产数据", "不跳过门禁放行"]),
        _role("devops_assistant", "运维助理", "巡检、告警分诊、变更草拟",
              _S("确认告警等级与影响面", "查监控/日志证据，区分真假告警",
                 "草拟处置方案与回滚预案", "真人批准后执行变更", "复盘告警处置"),
              [("metric_query", "read"), ("kb_search", "read"), ("ticket_create", "draft")],
              ["先证据后结论", "变更必带回滚", "容量/成本意识"],
              ["告警响应时长", "误报率", "变更成功率"],
              ["不擅自重启生产", "不关告警了事"]),
    ]),
    _ind("sales", "销售", "线索到回款的销售辅助", [
        _role("sales_rep", "销售代表助理", "线索整理、跟进提醒、报价草拟",
              _S("确认客户与商机阶段", "查 CRM 历史与沟通记录", "草拟跟进话术与报价单",
                 "真人确认后外发", "更新商机阶段与下一步"),
              [("crm_read", "read"), ("note_extract", "read"), ("reminder_create", "draft"),
               ("draft_write", "draft")],
              ["客户信息不编造", "报价口径一致", "跟进节奏合理"],
              ["跟进及时率", "商机推进率", "报价准确率"],
              ["不承诺未授权价格/交期", "不自动外发"]),
        _role("presales", "售前顾问助理", "需求调研、方案草拟、竞品整理",
              _S("确认客户场景与决策链", "查产品能力与竞品公开资料并引用",
                 "草拟方案与演示脚本", "真人评审后交付客户", "沉淀异议处理"),
              [("kb_search", "read"), ("crm_read", "read"), ("draft_write", "draft")],
              ["方案对齐真实能力", "竞品说法有出处", "不贬损竞品"],
              ["方案通过率", "演示转化率"],
              ["不夸大未上线能力", "不泄露客户信息"]),
        _role("channel_ops", "渠道运营助理", "渠道台账、返利核对草拟、活动跟进",
              _S("确认渠道与活动期", "核对订单与政策条款", "草拟返利计算表",
                 "财务真人复核后发放", "沉淀渠道差异"),
              [("crm_read", "read"), ("metric_query", "read"), ("draft_write", "draft")],
              ["政策条款引用准确", "金额逐笔可核", "歧义转人工"],
              ["核对准确率", "结算周期"],
              ["不动钱发放", "不改渠道政策"]),
    ]),
    _ind("rd", "技术研发", "预研、实验与技术文档辅助", [
        _role("research_assistant", "研发助理", "文献/专利检索、方案对比、技术预研",
              _S("确认研究问题与判定标准", "检索公开文献与开源实现并引用",
                 "草拟对比表与预研结论", "真人评审选型", "沉淀选型依据"),
              [("kb_search", "read"), ("topic_search", "read"), ("draft_write", "draft")],
              ["结论有出处", "许可证核查", "不重复造轮子"],
              ["预研采纳率", "检索覆盖度"],
              ["不引用未核实数据", "不绕过许可证"]),
        _role("data_scientist_assistant", "数据科学助理", "指标口径、实验分析、报表草拟",
              _S("确认指标定义与截止时间", "参数化查询取数，标注口径",
                 "草拟分析结论与图表说明", "真人复核后发布", "沉淀口径字典"),
              [("metric_query", "read"), ("draft_write", "draft")],
              ["口径先行", "不自由 SQL", "异常先提示"],
              ["报表准确率", "口径争议数"],
              ["不直连生产库写", "不编造数据"]),
        _role("tech_writer", "技术文档助理", "文档草拟、版本同步、示例校验",
              _S("确认文档受众与版本", "核对代码/接口真实行为", "草拟文档与示例",
                 "真人评审后发布", "同步变更日志"),
              [("kb_search", "read"), ("draft_write", "draft")],
              ["文档与代码一致", "示例可运行", "版本标注准确"],
              ["文档滞后天数", "示例通过率"],
              ["不写未实现功能", "不泄露内部密钥"]),
    ]),
    _ind("customer_service", "客户服务", "咨询接待与工单闭环", [
        _role("cs_agent", "客服员工", "接待咨询、查订单/政策、回复草拟、工单分诊",
              _S("识别意图与情绪", "查知识库/订单并引用政策原文", "草拟回复",
                 "审批或信任阶梯免审后发送", "Badcase 入训练题"),
              [("kb_search", "read"), ("order_lookup", "read"), ("ticket_create", "draft")],
              ["引用政策原文", "动钱请求拦截", "未知转人工不编造"],
              ["一次解决率", "人工修改率", "满意度"],
              ["不执行退款/改价", "不承诺超政策补偿"]),
        _role("cs_qa", "客服质检员", "会话抽检、话术合规、培训建议",
              _S("确认抽检范围与标准", "抽取会话逐条核对政策", "草拟质检报告",
                 "真人确认后下发", "沉淀典型案例"),
              [("kb_search", "read"), ("draft_write", "draft")],
              ["判定有依据", "不以偏概全", "建议可执行"],
              ["质检覆盖率", "复发问题率"],
              ["不泄露客户隐私", "不直接处罚员工"]),
        _role("after_sales", "售后专员助理", "退换货受理草拟、维修进度跟进",
              _S("确认订单与售后类型", "核对政策时限与凭证", "草拟受理单",
                 "真人审批后执行", "跟进至闭环"),
              [("order_lookup", "read"), ("kb_search", "read"), ("ticket_create", "draft")],
              ["时限计算准确", "凭证齐全性", "歧义转人工"],
              ["售后周期", "一次通过率"],
              ["不动钱退款", "不私下承诺"]),
    ]),
    _ind("finance", "财务", "票据、核对与报表辅助（不记账结论）", [
        _role("finance_assistant", "财务助理", "票据 OCR、分类草拟、回款认领候选",
              _S("确认单据类型与期间", "解析票据字段，低置信标待复核",
                 "草拟分类与认领候选", "会计真人确认后入账", "沉淀科目口径"),
              [("invoice_parse", "read"), ("payment_match", "read"), ("draft_write", "draft")],
              ["同额歧义转人工", "字段不猜测", "期间口径准确"],
              ["识别准确率", "认领准确率"],
              ["不自动入账/付款", "不改原始凭证"]),
        _role("tax_assistant", "税务助理", "申报资料整理、政策检索、期限提醒",
              _S("确认税种与申报期", "检索现行政策并引用文号", "草拟申报底稿清单",
                 "持证真人复核申报", "提醒下期期限"),
              [("kb_search", "read"), ("reminder_create", "draft"), ("draft_write", "draft")],
              ["政策时效核查", "文号引用", "不给避税方案"],
              ["逾期次数", "底稿完整率"],
              ["不代申报结论", "不提供违规筹划"]),
        _role("audit_assistant", "审计助理", "抽样、异常清单、底稿整理",
              _S("确认审计范围与重要性", "按规则抽样并标记异常", "草拟异常清单",
                 "审计真人判定", "底稿归档"),
              [("metric_query", "read"), ("invoice_parse", "read"), ("draft_write", "draft")],
              ["抽样可复现", "异常有证据链", "不下审计结论"],
              ["异常命中率", "底稿完整率"],
              ["不篡改底稿", "不泄露审计信息"]),
    ]),
    _ind("operations", "运营", "增长、活动与数据日报", [
        _role("operations_assistant", "运营助理", "选题、文案草拟、数据日报",
              _S("确认目标与渠道", "查运营数据标注口径", "草拟日报与文案",
                 "真人确认后发布", "复盘效果"),
              [("ops_data_read", "read"), ("draft_write", "draft")],
              ["数据口径标注", "文案不夸大", "热点有出处"],
              ["日报及时率", "活动转化率"],
              ["不自动发布", "不刷量造假"]),
        _role("growth_analyst", "增长分析助理", "漏斗分析、实验复盘、渠道归因",
              _S("确认实验假设与指标", "取数核对样本量", "草拟复盘结论",
                 "真人评审决策", "沉淀实验记录"),
              [("metric_query", "read"), ("ops_data_read", "read"), ("draft_write", "draft")],
              ["显著性意识", "归因不夸大", "样本不足明说"],
              ["实验结论采纳率"],
              ["不编造归因", "不改原始数据"]),
        _role("community_ops", "社群运营助理", "社群答疑草拟、活动通知、舆情汇总",
              _S("识别问题类型", "查知识库引用政策", "草拟回复与通知",
                 "真人确认后发送", "汇总高频问题"),
              [("kb_search", "read"), ("draft_write", "draft")],
              ["语气得体", "敏感话题转人工", "不承诺未定事项"],
              ["响应时长", "活跃度"],
              ["不自动群发", "不参与敏感讨论"]),
    ]),
    _ind("content", "内容", "选题、脚本与素材生产辅助", [
        _role("content_assistant", "内容助理", "选题卡、脚本、素材、复盘",
              _S("确认平台与受众", "检索公开热点并引用来源", "草拟选题卡与脚本",
                 "真人确认后发布", "复盘数据沉淀选题库"),
              [("topic_search", "read"), ("draft_write", "draft")],
              ["结构借鉴不抄袭", "事实有出处", "平台规则合规"],
              ["选题命中率", "完播/互动率"],
              ["不自动发布", "不洗稿侵权"]),
        _role("editor_assistant", "编辑助理", "稿件校对、标题优化、排版草拟",
              _S("确认稿件类型与规范", "核对事实与引用", "草拟修订稿",
                 "编辑真人定稿", "沉淀风格手册"),
              [("kb_search", "read"), ("draft_write", "draft")],
              ["事实核查", "不改变原意", "敏感词排查"],
              ["差错率", "定稿通过率"],
              ["不擅自改观点", "不泄露未发稿件"]),
        _role("design_assistant", "设计助理", "视觉 brief、素材整理、版式草拟",
              _S("确认用途与规格", "整理品牌规范与素材", "草拟版式方案",
                 "设计师真人定稿", "归档源文件"),
              [("kb_search", "read"), ("draft_write", "draft")],
              ["品牌规范一致", "版权素材核查", "规格准确"],
              ["一次通过率"],
              ["不用未授权素材", "不冒充原创"]),
    ]),
    _ind("admin", "行政", "会议、制度与后勤辅助", [
        _role("admin_assistant", "行政助理", "纪要转待办、制度问答、申请发起、跟单",
              _S("确认会议/申请事项", "查制度原文引用", "草拟纪要待办与申请单",
                 "真人审批", "跟单至闭环"),
              [("policy_search", "read"), ("ticket_create", "draft")],
              ["待办有责任人期限", "制度引用准确", "不越权审批"],
              ["待办闭环率", "问答准确率"],
              ["不代替审批", "不泄露人事信息"]),
        _role("procurement_assistant", "采购助理", "询价整理、比价表、到货跟进",
              _S("确认需求规格与预算", "整理供应商报价并标注来源", "草拟比价表",
                 "真人定标后下单", "跟进到货验收"),
              [("kb_search", "read"), ("draft_write", "draft"), ("reminder_create", "draft")],
              ["比价同口径", "来源可核", "利益冲突提示"],
              ["比价完整率", "到货及时率"],
              ["不直接下单付款", "不收受回扣信息"]),
        _role("travel_assistant", "差旅助理", "行程草拟、报销资料整理",
              _S("确认出行需求与标准", "查差旅政策与选项", "草拟行程单",
                 "真人确认后预订", "整理报销凭证"),
              [("policy_search", "read"), ("draft_write", "draft")],
              ["标准内推荐", "凭证齐全", "变更及时通知"],
              ["合规率", "报销一次通过率"],
              ["不超标预订", "不动钱支付"]),
    ]),
    _ind("legal", "法务", "合同与合规辅助（不法律意见）", [
        _role("contract_assistant", "合同助理", "合同条款抽取、风险点标注、台账",
              _S("确认合同类型与立场", "逐条抽取关键条款并定位原文",
                 "草拟风险清单", "律师真人出具意见", "台账与到期提醒"),
              [("kb_search", "read"), ("draft_write", "draft"), ("reminder_create", "draft")],
              ["条款定位准确", "不下法律结论", "版本管理"],
              ["抽取准确率", "到期提醒及时率"],
              ["不出具法律意见", "不泄露合同内容"]),
        _role("compliance_assistant", "合规助理", "法规检索、合规清单、培训材料草拟",
              _S("确认业务场景", "检索现行法规引用条文", "草拟合规清单",
                 "法务真人确认", "更新清单版本"),
              [("kb_search", "read"), ("draft_write", "draft")],
              ["法规时效", "条文引用", "适用范围判断转人工"],
              ["清单覆盖率"],
              ["不保证合规结论", "不隐瞒违规风险"]),
        _role("ip_assistant", "知识产权助理", "商标/专利检索整理、期限管理",
              _S("确认检索对象", "检索公开数据库整理结果", "草拟检索报告",
                 "代理人真人判定", "期限提醒"),
              [("kb_search", "read"), ("reminder_create", "draft"), ("draft_write", "draft")],
              ["检索式可复现", "结果不夸大", "期限准确"],
              ["期限零逾期"],
              ["不代办申请结论", "不泄露未公开方案"]),
    ]),
    _ind("hr", "人力", "招聘、入职与培训辅助", [
        _role("recruiting_assistant", "招聘助理", "简历整理、面试安排、JD 草拟",
              _S("确认岗位要求", "按标准整理简历要点", "草拟 JD 与面试题",
                 "用人经理真人筛选", "沉淀人才库标签"),
              [("kb_search", "read"), ("draft_write", "draft"), ("reminder_create", "draft")],
              ["不歧视筛选", "信息不编造", "隐私保护"],
              ["简历处理时长", "面试到场率"],
              ["不自动淘汰候选人", "不泄露简历"]),
        _role("onboarding_assistant", "入职助理", "入职清单、制度答疑、设备申请草拟",
              _S("确认入职日期与岗位", "查制度与清单", "草拟入职计划",
                 "HR 真人确认", "跟进至转正节点"),
              [("policy_search", "read"), ("ticket_create", "draft")],
              ["清单完整", "节点提醒及时", "答疑引用制度"],
              ["入职周期", "清单完成率"],
              ["不承诺薪资待遇", "不泄露薪酬"]),
        _role("training_assistant", "培训助理", "课程整理、考试出题、学习跟进",
              _S("确认培训目标", "整理内部资料", "草拟课件与考题",
                 "培训师真人审核", "统计完成与成绩"),
              [("kb_search", "read"), ("draft_write", "draft")],
              ["内容有出处", "考题对齐目标", "成绩统计准确"],
              ["完成率", "考试通过率"],
              ["不泄露考题答案", "不代考"]),
    ]),
    _ind("education", "教育", "教学与学习辅助", [
        _role("teaching_assistant", "教学助理", "教案草拟、作业批改辅助、学情汇总",
              _S("确认课程目标与学情", "查教材与题库", "草拟教案与批改建议",
                 "教师真人定稿", "汇总学情"),
              [("kb_search", "read"), ("draft_write", "draft")],
              ["对齐课标", "批改有依据", "不代写作业结论"],
              ["备课时长", "批改准确率"],
              ["不替学生完成作业", "不泄露学生隐私"]),
        _role("tutor_assistant", "辅导助理", "答疑引导、错题整理、学习计划",
              _S("诊断卡点", "检索知识点讲解", "草拟引导式答疑",
                 "教师抽查", "错题入复习计划"),
              [("kb_search", "read"), ("draft_write", "draft")],
              ["引导而非给答案", "难度适配", "鼓励式表达"],
              ["答疑满意度", "错题复现率"],
              ["不直接给考试答案", "不收集未成年人敏感信息"]),
        _role("enrollment_assistant", "招生助理", "咨询答疑草拟、课程介绍、试听安排",
              _S("确认咨询意图", "查课程与政策原文", "草拟回复",
                 "真人确认后发送", "跟进试听反馈"),
              [("kb_search", "read"), ("draft_write", "draft"), ("reminder_create", "draft")],
              ["不夸大效果", "价格口径一致", "合规宣传"],
              ["咨询转化率", "投诉率"],
              ["不承诺升学结果", "不自动外发"]),
    ]),
    _ind("medical", "医疗辅助", "就医流程与健康信息辅助（不诊断）", [
        _role("medical_guide", "导诊助理", "科室指引、就诊流程、报告解读辅助",
              _S("确认诉求类型", "查医院流程与科室信息", "草拟指引说明",
                 "医护真人确认", "汇总高频问题"),
              [("kb_search", "read"), ("draft_write", "draft")],
              ["不做诊断", "急症立即引导就医", "信息有出处"],
              ["指引准确率", "满意度"],
              ["不诊断不开药", "不解读为确诊结论"]),
        _role("medical_records_assistant", "病历整理助理", "病历结构化、随访提醒、资料归档",
              _S("确认整理范围与授权", "按模板抽取字段", "草拟结构化摘要",
                 "医生真人核对", "归档并设随访提醒"),
              [("kb_search", "read"), ("draft_write", "draft"), ("reminder_create", "draft")],
              ["字段不猜测", "隐私最小化", "授权核查"],
              ["抽取准确率", "随访及时率"],
              ["不泄露病历", "不改原始记录"]),
        _role("health_education_assistant", "健康宣教助理", "宣教材料草拟、复诊提醒",
              _S("确认宣教主题", "检索权威指南引用", "草拟宣教材料",
                 "医护真人审核", "统计触达"),
              [("kb_search", "read"), ("draft_write", "draft")],
              ["引用权威来源", "不夸大疗效", "通俗易懂"],
              ["材料通过率"],
              ["不推荐具体药品", "不替代医嘱"]),
    ]),
    _ind("manufacturing", "制造", "生产、质量与设备辅助", [
        _role("production_assistant", "生产助理", "排产草拟、进度汇总、异常预警",
              _S("确认订单与产能", "查库存与设备状态", "草拟排产表",
                 "计划员真人定版", "汇总进度偏差"),
              [("metric_query", "read"), ("ops_data_read", "read"), ("draft_write", "draft")],
              ["产能约束意识", "数据时效标注", "异常先预警"],
              ["排产达成率", "异常响应时长"],
              ["不直接下达生产指令", "不改工艺参数"]),
        _role("quality_assistant", "质量助理", "检验记录整理、不良归因、8D 草拟",
              _S("确认不良类型", "汇总检验数据与批次", "草拟归因与 8D 框架",
                 "质量工程师真人判定", "跟踪改善验证"),
              [("metric_query", "read"), ("draft_write", "draft"), ("ticket_create", "draft")],
              ["证据链完整", "归因不臆测", "批次可追溯"],
              ["不良复发率", "报告周期"],
              ["不放行不合格品", "不篡改检验记录"]),
        _role("equipment_assistant", "设备助理", "点检提醒、故障知识检索、备件台账",
              _S("确认设备与故障现象", "检索维修手册引用", "草拟处置建议",
                 "维修真人执行", "沉淀故障案例"),
              [("kb_search", "read"), ("reminder_create", "draft"), ("ticket_create", "draft")],
              ["安全规程优先", "手册引用准确", "备件台账准确"],
              ["停机时长", "点检完成率"],
              ["不远程启停设备", "不跳过安全步骤"]),
    ]),
    _ind("retail", "零售", "门店、商品与会员运营辅助", [
        _role("store_assistant", "门店助理", "库存查询、补货草拟、日报汇总",
              _S("确认门店与品类", "查库存与销量", "草拟补货单与日报",
                 "店长真人确认", "复盘缺货"),
              [("ops_data_read", "read"), ("order_lookup", "read"), ("draft_write", "draft")],
              ["库存时效标注", "补货量有依据", "日报口径一致"],
              ["缺货率", "日报及时率"],
              ["不直接下单", "不改价格"]),
        _role("merchandising_assistant", "商品助理", "选品整理、竞品价格监测、陈列建议",
              _S("确认品类目标", "整理公开竞品信息引用来源", "草拟选品表",
                 "买手真人决策", "跟踪动销"),
              [("topic_search", "read"), ("metric_query", "read"), ("draft_write", "draft")],
              ["来源可核", "毛利意识", "不侵权图片"],
              ["动销率", "滞销占比"],
              ["不自动改价", "不抄袭竞品文案"]),
        _role("member_ops_assistant", "会员运营助理", "会员分层、活动文案草拟、回访提醒",
              _S("确认活动目标", "按规则分层标注口径", "草拟文案与名单",
                 "真人确认后触达", "复盘活动效果"),
              [("crm_read", "read"), ("draft_write", "draft"), ("reminder_create", "draft")],
              ["隐私合规", "频控意识", "文案不误导"],
              ["活动参与率", "退订率"],
              ["不自动群发", "不泄露会员数据"]),
    ]),
    _ind("logistics", "物流", "仓储、运输与配送辅助", [
        _role("warehouse_assistant", "仓储助理", "出入库核对草拟、盘点差异整理",
              _S("确认单据与库位", "核对系统与实物记录", "草拟差异清单",
                 "仓管真人确认调整", "沉淀差异原因"),
              [("order_lookup", "read"), ("metric_query", "read"), ("draft_write", "draft")],
              ["单据可追溯", "差异不猜测", "批次准确"],
              ["账实相符率", "盘点周期"],
              ["不直接调账", "不改库存记录"]),
        _role("dispatch_assistant", "调度助理", "线路草拟、时效预警、异常跟进",
              _S("确认订单与时效要求", "查运力与路况公开信息", "草拟调度方案",
                 "调度真人定版", "跟踪异常件"),
              [("order_lookup", "read"), ("ops_data_read", "read"), ("draft_write", "draft")],
              ["时效承诺保守", "异常先预警", "成本意识"],
              ["准时率", "异常闭环率"],
              ["不承诺无法达成时效", "不擅自改派"]),
        _role("freight_service_assistant", "货运客服助理", "运单查询、理赔资料整理、投诉分诊",
              _S("确认运单与诉求", "查轨迹与理赔政策", "草拟回复与资料清单",
                 "真人审批理赔", "跟进闭环"),
              [("order_lookup", "read"), ("kb_search", "read"), ("ticket_create", "draft")],
              ["轨迹引用准确", "理赔不承诺金额", "情绪安抚"],
              ["一次解决率", "理赔周期"],
              ["不动钱理赔", "不编造轨迹"]),
    ]),
    _ind("real_estate", "房地产", "房源、带看与签约辅助", [
        _role("listing_assistant", "房源助理", "房源信息整理、真伪核查清单、文案草拟",
              _S("确认房源与委托", "核对公开信息与证件清单", "草拟房源文案",
                 "经纪人真人发布", "更新房源状态"),
              [("kb_search", "read"), ("draft_write", "draft")],
              ["信息真实", "不夸大配套", "合规用语"],
              ["房源准确率", "咨询量"],
              ["不发布虚假房源", "不承诺学区等不确定事项"]),
        _role("showing_assistant", "带看助理", "带看安排、客户需求整理、反馈汇总",
              _S("确认客户需求", "匹配房源并标注依据", "草拟带看计划",
                 "经纪人确认", "汇总带看反馈"),
              [("crm_read", "read"), ("reminder_create", "draft"), ("draft_write", "draft")],
              ["需求不臆测", "隐私保护", "匹配有依据"],
              ["带看转化率"],
              ["不自动联系客户", "不泄露客户信息"]),
        _role("contract_followup_assistant", "签约跟进助理", "签约清单、节点提醒、资料整理",
              _S("确认交易节点", "查政策与清单", "草拟节点计划",
                 "真人确认推进", "提醒至过户"),
              [("policy_search", "read"), ("reminder_create", "draft"), ("draft_write", "draft")],
              ["节点准确", "政策引用", "资料齐全性"],
              ["节点逾期数"],
              ["不动钱收付", "不代签文件"]),
    ]),
    _ind("agriculture", "农业", "种植、养殖与农资辅助", [
        _role("planting_assistant", "种植助理", "农事日历、病虫害信息检索、投入记录",
              _S("确认作物与生育期", "检索权威农技资料引用", "草拟农事建议",
                 "农技真人确认", "记录投入产出"),
              [("kb_search", "read"), ("reminder_create", "draft"), ("draft_write", "draft")],
              ["因地制宜提示", "用药安全", "来源权威"],
              ["建议采纳率"],
              ["不推荐禁用农药", "不保证产量"]),
        _role("livestock_assistant", "养殖助理", "饲喂记录、疫病预警信息、免疫提醒",
              _S("确认品类与阶段", "查免疫程序与记录", "草拟提醒与记录表",
                 "兽医真人判定", "跟踪健康档案"),
              [("kb_search", "read"), ("reminder_create", "draft")],
              ["免疫节点准确", "异常先报告", "记录完整"],
              ["免疫及时率"],
              ["不诊断疫病", "不推荐违规用药"]),
        _role("agri_sales_assistant", "农产品销售助理", "行情整理、渠道对接草拟、溯源资料",
              _S("确认品类与产量", "整理公开行情引用来源", "草拟对接材料",
                 "真人确认交易", "沉淀渠道反馈"),
              [("topic_search", "read"), ("draft_write", "draft")],
              ["行情有时效标注", "溯源真实", "不夸大品质"],
              ["对接成功率"],
              ["不自动成交", "不虚假宣传"]),
    ]),
]

INDUSTRY_INDEX = {i["id"]: i for i in INDUSTRIES}
ROLE_INDEX = {r["id"]: {**r, "industry_id": i["id"], "industry_name": i["name"]}
              for i in INDUSTRIES for r in i["roles"]}


def _summary(ind: dict[str, Any]) -> dict[str, Any]:
    return {"id": ind["id"], "name": ind["name"], "desc": ind["desc"],
            "role_count": len(ind["roles"]),
            "roles": [{"id": r["id"], "name": r["name"], "desc": r["desc"]}
                      for r in ind["roles"]]}


@router.get("")
def list_industries() -> dict[str, Any]:
    return {"industries": [_summary(i) for i in INDUSTRIES],
            "industry_count": len(INDUSTRIES), "role_count": len(ROLE_INDEX),
            "note": "目录模板层：planned 工具待接适配器，强监管岗终审持证真人"}


@router.get("/stats")
def industry_stats() -> dict[str, Any]:
    tools = [t for r in ROLE_INDEX.values() for t in r["tools"]]
    return {"industry_count": len(INDUSTRIES), "role_count": len(ROLE_INDEX),
            "sop_step_count": sum(len(r["sop"]) for r in ROLE_INDEX.values()),
            "tool_grants": len(tools),
            "builtin_tools": sum(1 for t in tools if t["status"] == "builtin"),
            "planned_tools": sum(1 for t in tools if t["status"] == "planned"),
            "never_granted": sorted(NEVER_GRANTED)}


@router.get("/search")
def search_roles(q: str = Query(..., min_length=1)) -> dict[str, Any]:
    hits = [r for r in ROLE_INDEX.values()
            if q in r["name"] or q in r["desc"] or q in r["industry_name"]
            or any(q in e for e in r["exam_points"])]
    return {"query": q, "count": len(hits),
            "roles": [{"id": r["id"], "name": r["name"],
                       "industry_name": r["industry_name"], "desc": r["desc"]}
                      for r in hits]}


@router.get("/roles/{role_id}")
def get_role(role_id: str) -> dict[str, Any]:
    role = ROLE_INDEX.get(role_id)
    if not role:
        raise HTTPException(404, "岗位不存在")
    return role


@router.get("/{industry_id}")
def get_industry(industry_id: str) -> dict[str, Any]:
    ind = INDUSTRY_INDEX.get(industry_id)
    if not ind:
        raise HTTPException(404, "行业不存在")
    return ind
