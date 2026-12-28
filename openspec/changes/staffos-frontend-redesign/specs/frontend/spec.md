# Frontend

## Requirement: 精品工作台视觉规范
前端 SHALL 使用统一设计 token（颜色/字号/间距/圆角/阴影），白底单主色，状态以文字+圆点+颜色呈现，数字 tabular-nums 且 KPI 口径可见。

### Scenario: 桌面与 App 双端
- WHEN 视口 >860px THEN 显示侧栏分组导航与台账式主区
- WHEN 视口 ≤860px THEN 显示顶部品牌条、卡片流与底部五 Tab，触控目标 ≥44px

## Requirement: API 契约不变
重构 SHALL NOT 改变任何真实 API 路径、请求体与状态逻辑。

### Scenario: 构建验收
- WHEN 执行 npm run build THEN 构建通过且 dist 不含 localhost:8000
