# ADR-0006 前后端与中间件选型定版
- 状态：已采纳（2026-12-25，雇主确认方向）
- 前端：Vite+React+TypeScript，成熟组件库白底，TanStack Query 按页取数。为什么：JD 全栈高频、生态最全。
- 后端：Python+FastAPI 保留，LangGraph 状态机原语，MCP SDK 工具协议，LLM OpenAI 兼容适配。为什么：Agent 生态与 JD Python 142/189。
- 数据：PostgreSQL+pgvector（业务/记忆/向量一库），Redis（队列/预算原子计数/限流），SQLite 过渡。为什么：少运维、预算并发正确。
- 观测评测：Langfuse + DeepEval 倾向（与 pytest 契合），Docker Compose 部署。
- 备选：Vue（生态略小）、独立向量库（多运维）、Celery 提前重型化（否）。
- 后果：迁移分批 OpenSpec，旧单页 HTML 过渡保留。
