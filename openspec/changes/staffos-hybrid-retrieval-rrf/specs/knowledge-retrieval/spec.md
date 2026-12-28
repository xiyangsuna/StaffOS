# knowledge-retrieval

## Requirement: 双路 RRF 融合
系统 SHALL 在词法与向量两路均可用时各出独立排名并以 RRF 按名次融合，结果 MUST 逐条暴露两路原始分、名次与命中路。

### Scenario: 同义改写靠向量召回、专名靠词法召回
- WHEN 查询词面只命中甲分块、语义只接近乙分块
- THEN 两分块都进结果，matched_by 分别标 lexical/vector，双路都命中的分块融合分更高

## Requirement: 降级诚实标注
向量不可用时系统 SHALL 降级词法并标 `lexical_fallback`；显式要求 hybrid/vector 而向量不可用时 MUST 标 degraded 并说明原因，不得冒充双路。

### Scenario: 未配置 embeddings
- WHEN 未配置 STAFFOS_EMBEDDING_* 且 retrieval=hybrid
- THEN mode=lexical_fallback、degraded=true、note 说明未配置，结果仍按词法返回

## Requirement: 隔离与终态不变
融合 SHALL 只在本雇主分块内进行；无命中 MUST 返回 partial 与空结果，不编造。

### Scenario: 跨雇主查询
- WHEN 以他人 employer_id 查询
- THEN results 为空、status=partial
