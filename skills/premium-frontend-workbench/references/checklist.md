# 精品前端验收清单

## 设计 token（起步值）
```css
:root{
  --ink:#171717; --ink-2:#525252; --ink-3:#8a8a8a;
  --bg:#fafafa; --panel:#fff; --line:#e8e8e8; --line-2:#f0f0f0; --hover:#f7f7f7;
  --accent:#4f46e5; --highlight:#fde68a;
  --green:#067647; --red:#b42318; --amber:#b54708; --blue:#175cd3;
  --radius:10px; --shadow:0 1px 2px rgba(16,24,40,.04);
}
```

## 逐项勾选
- [ ] 白底、细线、单主色，颜色只表状态，一处记忆点
- [ ] 8px 间距、五级字号、tabular-nums、长 ID 截断可复制
- [ ] KPI 口径注（分子/分母）紧跟数字
- [ ] 状态=文字+图标+颜色，异常有原因+下一步，无裸 JSON
- [ ] shadcn/Radix 四态齐全，Lucide 统一，Query 缓存失效正确，Table 不溢出
- [ ] 图表标题/单位/分母/tooltip 齐，lazy 拆包
- [ ] 骨架屏、空状态给方向、失败态可重试
- [ ] focus 可见、对比度≥4.5:1、reduced-motion
- [ ] 构建无 localhost:8000，测试过，01-04 截图自查后给用户 verdict
