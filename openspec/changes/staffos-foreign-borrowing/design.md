# 设计：国外设计借鉴接入

## 借用决策
只借设计模式（岗位说明书 schema、模拟测试组织、渠道优先级、
UI 兜底登记），自研薄模块 collab/foreign_borrowing.py；
不集成 Agentforce/Copilot Studio（闭源生态锁定、自托管不可、
计费口径不合）。复用 intent_guard 拦截、custom_employee
validate_definition 编译校验、STATE extra 落盘、雇主隔离 404。

## 红线
高风险工具不进说明书；护栏至少一条；Computer Use 凭据录入/
最终提交/付款/删改/改权限登记即拒；模拟/计划下游零调用；
状态 planned/rule_simulation 如实标注。

## 回滚
删 main.py 一行 include 即下线；STATE extra 键无害残留。
