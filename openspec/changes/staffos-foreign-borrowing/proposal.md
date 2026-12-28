# 提案：国外数字员工设计借鉴接入

## 为什么
雇主定版「借鉴国外的设计接入系统」。Agentforce 的岗位说明书式
定义（Topic+护栏）与 Testing Center、Copilot Studio 的渠道入口
优先与 Computer Use 旧系统兜底，是国外验证过的设计；StaffOS
已有自定义定义器/考试/渠道/连接器，缺这四种组织方式。

## 做什么
- 岗位说明书 JobSpec（Topic+Guardrail）校验/创建/编译为自定义
  员工定义复用雇佣链路，高风险工具不进说明书授予。
- Testing Center persona 规则模拟跑批，如实标注非模型实测。
- 渠道优先级注册表+路由计划，Web 兜底，planned 如实标注。
- Computer Use 目标登记+逐步审批计划，红线动作登记即拒，
  执行未真连不冒充。
- docs/foreign-borrowing.md 记录借什么/不借什么/为什么。

## 不做什么
不引入国外平台代码与生态锁定；不做渠道/Computer Use 真连执行
（进优化池逐个验）；不做前端编辑器（前端批次承接）。
