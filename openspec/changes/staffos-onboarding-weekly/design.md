# 设计
- 新模块 `collab/onboarding.py`+旧路径 shim，main.py 一行 include；
  会话存 STATE extra 键 `onboarding_sessions` 经 SQLite 单写落盘，
  跨雇主与不存在同返 404。
- 向导只编排不复制逻辑：hire/知识库 append 导入/开关 set_switch/
  exam 金标考试全部复用，红线与口径随既有模块演进自动对齐。
- 周报周期过滤 created_at/decided_at/ledger ts/audit ts；
  无时间戳任务排除并计数标注；无样本的率报 null 不编造；
  credits 只内部换算（0.1 元示例单价），响应老板语言。
- 回滚：摘除 main.py 一行 include 即下线，会话数据留 STATE 无害。
