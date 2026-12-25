---
name: premium-frontend-workbench
description: "精品数据工作台前端：Build premium (精品) data-workbench / dashboard / admin-console frontends — white-background audit-ledger style, single accent, 8px spacing, five-level type scale, KPI formulas with visible numerator/denominator, status triple (text+icon+color), evidence-traceable detail, screenshot-gated acceptance. Use when building or redoing 数据工作台/看板/管理后台/巡检台账/异常中心, KPI+筛选+表格+详情页面, or when user says frontend 太垃圾/粗制滥造/不高级 and wants 精品 quality. Do not use for pure backend, marketing landing pages, or native mobile apps. Stack: React+Vite+TypeScript, Tailwind CSS v4, shadcn/ui+Radix, Lucide, TanStack Query/Table, Recharts. Pairs with frontend-design (aesthetics) and ui-ux-pro-max (density/status/a11y)."
---

# Premium Frontend Workbench（精品数据工作台前端）

把数据工作台做成精品，不是堆特效，是**层级、间距、一致性、口径可见、证据可追**。
对标：Linear 的秩序、Stripe 的数字排版、Vercel 的克制。先读 `frontend-design`（审美方向）与 `ui-ux-pro-max`（数据密度/状态/无障碍），本 skill 是两者落到工作台的执行标准。

## 工作流（按序执行）

1. **信息架构先行**：先定 App Shell、总览 KPI 台账带、筛选+列表、详情分段、异常中心，再写样式；KPI 公式/分母先与数据口径对齐。
2. **Design token**：颜色/字号/间距/圆角/边框/阴影进 `:root` 变量（起步值见 `references/checklist.md`）。
3. **组件**：shadcn/ui 源码进仓 + Radix 原语，四态齐全；Lucide 统一图标。
4. **数据与表格**：TanStack Query 缓存/失效，TanStack Table 列定义/排序/服务端分页。
5. **图表**：只做解释口径的三类图，标题/单位/分母/tooltip 齐，lazy 拆包。
6. **状态呈现**：加载骨架屏、空状态给方向、失败可重试、异常原因+下一步、无裸 JSON。
7. **截图验收**：01 总览 / 02 列表 / 03 详情证据 / 04 异常中心逐张自查（见验收节），先给用户 verdict 再集成/推送。

## 铁律（违反即粗制滥造）

1. **白底单色系统**：`#fafafa` 页底 + 白面板 + 细线 `#e8e8e8` 分隔 + 极轻阴影。黑白灰为主，**一个主色**，颜色只表达状态（绿=完成、红=异常、琥珀=警告、蓝=信息）。禁止彩虹 KPI 卡、深墨侧栏配彩卡、大渐变、玻璃拟态、彩虹条。
2. **一个记忆点**：全站只留一处高饱和点缀（如证据原文荧光黄高亮 `#fde68a`），其余安静。
3. **8px 间距系统**：边距/卡片内边距/行高/间隙全是 4 的倍数，优先 8/12/16/20/28。同一层级间距必须一致。
4. **五级字号固定**：页题 22 / KPI 数字 27 / 正文 13.5–14（底线 ≥13，重要正文 ≥14）/ 次级 12.5 / 注脚 11.5。数字 `tabular-nums` 右对齐或等宽对齐，标签左对齐，长 ID 截断+可复制。
5. **KPI 公式分母可见**：每个指标紧跟口径注一行说清（分子/分母/时间窗），如「提及率 74.44%（99/133，有效完成为分母）」。没口径的数字不许上屏。
6. **状态三件套**：文字+图标/圆点+颜色，异常必须写原因+下一步；详情分段呈现状态/历史 attempt/证据/AI 审计，引用可点回原文高亮。禁止裸 JSON 上屏，错误说人话。
7. **动效克制**：hover/focus 120–200ms，图表入场 ≤700ms 缓动，抽屉/筛选有过渡，骨架屏加载；尊重 `prefers-reduced-motion`。禁止炫酷入场、逐卡 fade-up。

## 技术栈（借成熟开源，不自研轮子）

| 层 | 选型 | 用法 |
|---|---|---|
| 框架 | React + Vite + TypeScript | 生产构建 API 同源相对路径，构建后 grep `localhost:8000` 必须为空 |
| 样式 | Tailwind CSS v4（`@tailwindcss/vite`） | utilities 与 CSS token 共存；已有排版时不引 preflight 避免重置。Token 先行：颜色/字号/间距/圆角/边框/阴影进 `:root` 变量 |
| 组件 | shadcn/ui 源码进仓 + Radix 原语 | Button/Card/Badge/Select/Tabs/Drawer/Skeleton/Tooltip/Progress/Separator；cva+clsx+tailwind-merge；hover/focus/disabled/loading 四态齐全，键盘可达 |
| 图标 | Lucide | 统一 15–16px、同一线宽，不混套、不用 emoji 当图标 |
| 数据 | TanStack Query v5 | 请求缓存/重试、筛选变化自动重取、写操作后 invalidate、骨架屏 |
| 表格 | TanStack Table v8 | 列定义、排序、筛选、服务端分页、列宽；紧凑行高、斑马/hover、状态小药丸、不横滚溢出 |
| 图表 | Recharts（或 ECharts） | 只做解释口径的三类：状态分布、漏斗/完成率、分组对比；标题+单位+分母+tooltip 分子分母齐；`React.lazy` 拆包 |

安装顺序：design token → shadcn/Radix 组件 → Lucide → Query/Table → 图表。不为补库改 API 契约与状态逻辑。

## 信息架构（工作台默认版式）

- **App Shell**：白侧栏细线（图标导航+异常计数徽标+底线原则+后端状态）+ 白底主区，内容 max-width ~1440 居中。
- **总览**：KPI 一条台账带（竖线分隔，非独立彩卡）→ 漏斗（应有→执行→采集→分析→有效完成）+ 分组对比细条（8px，带分子/分母）→ 异常入口。
- **列表**：左/上筛选（Radix Select）+ 任务表（状态药丸、关键字段不折行）+ 分页。
- **详情**：抽屉或详情页分段——三维状态 / attempt 时间线 / 证据纸面底+荧光高亮 / AI 解析审计；空状态写清下一步点什么。
- **异常中心**：异常优先排序，原因人话化，修复动作明确，修复后指标变化可见且持久化。

## 验收（截图门禁，不过不交付）

1. 构建通过，dist 无 `localhost:8000`；后端测试全过；联调真实数据数字不变。
2. 固定截图集 01 总览 / 02 列表 / 03 详情证据 / 04 异常中心（+筛选/空/失败态），逐张自查：
   - 第一眼懂 KPI 口径（3 秒说清分母）
   - 3 秒找到异常入口，详情能追到证据原文
   - 无重叠、无截断、无横滚、无裸 JSON、无灰字看不清（对比度 ≥4.5:1）
   - focus 可见、键盘可达、图标有 aria-label
3. 截图先给用户 verdict，再集成/推送。用户说粗制滥造时先认、砍装饰来源（深侧栏/彩卡/渐变粗条/重阴影），再谈加东西。

## 反模式清单

彩虹 KPI、渐变粗条、卡片堆叠同阴影、深色侧栏+白主区强对比抢戏、emoji 图标、裸 JSON、口径藏 tooltip、图表无单位分母、表格横滚、12px 以下正文、灰底灰字、动效炫技、只装依赖不真接入。

## 参考实现

AI 数据采集与分析工作台（144 任务/完成率/提及率/异常巡检）：`xiyangsuna/ai-data-workbench`，`frontend/src/components/ui.tsx`（shadcn 风格组件）、`charts.tsx`（Recharts 漏斗+对比）、`styles.css`（台账 token）。
