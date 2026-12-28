# 设计

## 借用决策（许可证/活跃度/契合度）
| 项目 | Stars | 许可证 | 决策 |
|---|---|---|---|
| Crawl4AI | ~89k | Apache-2.0 | 自托管服务 HTTP 薄适配（POST /md），可商用 |
| Jina Reader | ~12k | Apache-2.0 | r.jina.ai 形态 URL 转文本薄适配，env 配置才启用 |
| Firecrawl | ~220k | AGPL-3.0 | 只借鉴接口形态，不引入（AGPL 传染） |
| Mem0 | ~69k | Apache-2.0 | 可选 memory 插件 planned 登记，真连进优化池 |

## 抓取链
- 顺序（auto）：Crawl4AI（配 `CRAWL4AI_BASE_URL`，可选 `CRAWL4AI_API_KEY`）→ Jina（配 `JINA_READER_BASE_URL`，可选 `JINA_API_KEY`）→ 本地 `_http_get_text`+HTML 转文本。
- 任一已配置适配失败：记录 errors 继续下一路；本地为最终降级，`degraded=True` 并标注原因，不静默。
- 显式指定 provider（crawl4ai/jina/local）：未配置直接 400 如实报错，不偷偷换路；失败 502 带原因。
- SSRF 防护在任何抓取（含外部服务代抓）之前执行，私网/回环默认拒绝不变。
- 响应与知识源记录 `fetch_provider`，status 接口报三路 configured 状态。

## Mem0 登记
- extensibility 种子：id `memory-mem0`、category memory、source official、license Apache-2.0、capabilities 含 `employee_isolation`（过记忆类红线）、priority 40（本地 core 10 优先）。
- status planned、enabled False；set_enabled 拒绝（既有 planned 规则），resolve(memory) 仍为本地 memory-guarded。

## 回滚
- 不配 env 即全本地旧行为；删种子登记一行即回滚 Mem0 登记。无存储结构变更（知识源新增可选字段，旧数据兼容）。
