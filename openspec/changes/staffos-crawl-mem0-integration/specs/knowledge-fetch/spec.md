# knowledge-fetch 规格

## Requirement: 可选抓取适配与降级标注
URL 导入 SHALL 支持 Crawl4AI/Jina Reader 可选抓取适配（env 配置）；无配置或失败时 MUST 降级本地 HTML 转文本并在响应标注 provider/degraded/errors，不得冒充已用外部抓取。

### Scenario: 无配置自动降级
- WHEN 未配 CRAWL4AI_BASE_URL 与 JINA_READER_BASE_URL 导入 URL
- THEN 走本地抓取，fetch.provider=local、degraded=true、note 说明降级

### Scenario: Crawl4AI 抓取成功
- WHEN 配 CRAWL4AI_BASE_URL 且服务返回 Markdown
- THEN fetch.provider=crawl4ai、degraded=false，正文落库

### Scenario: 已配置适配失败转下一路
- WHEN Crawl4AI 请求失败且 Jina 已配置成功
- THEN fetch.provider=jina，errors 记录 crawl4ai 失败原因

### Scenario: 显式指定未配置 provider
- WHEN fetch_provider=jina 但未配 JINA_READER_BASE_URL
- THEN 返回 400 说明未配置，不偷偷换路

## Requirement: Mem0 可选记忆插件登记
插件注册表 SHALL 登记 Mem0 为 memory 类 planned 插件（Apache-2.0、声明 employee_isolation），默认停用且不可启用；本地记忆仍为 resolve(memory) 生效插件。

### Scenario: Mem0 不冒充已接入
- WHEN 查询 memory 类插件并尝试启用 memory-mem0
- THEN status=planned、enabled=false、启用被拒，active 仍为 memory-guarded
