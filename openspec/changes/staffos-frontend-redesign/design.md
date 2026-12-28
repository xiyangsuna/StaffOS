# 设计

## 审美方向：人事台账
StaffOS 是把 Agent 当员工管的平台，视觉取「人事档案/台账」的秩序感：白纸面、细线分隔、衬线标题、等宽数字；不做 SaaS 彩卡与渐变。
- 色：页底 #fafafa、面板 #fff、墨 #171717、单主色靛蓝 #4f46e5；状态色只表状态；唯一记忆点为证据引用荧光黄 #fde68a。
- 字：标题 Songti/Noto Serif SC 衬线，正文系统无衬线 14px，五级字号 28/20/15/14/12.5，数字 tabular-nums。
- 间距：8px 系统（4/8/12/16/20/24/32），卡片内边距 20–24，圆角 8/12/16 三档，阴影极轻。
- 布局：桌面白侧栏（分组导航+治理底注）+ 主区 max-width 1240；App ≤860px 顶部品牌条+卡片流+底部五 Tab，触控 ≥44px，安全区适配。
- 动效：120–200ms hover/focus、事件入场克制、prefers-reduced-motion 全关；无假进度。
- 状态三件套：文字+圆点+颜色；空状态给下一步；错误说人话。

## 借用决策
参考 skills/premium-frontend-workbench（本仓已装）与 frontend-design；不新增依赖，避免为样式引入 Tailwind/shadcn 的迁移风险，规范以 CSS token 落地，后续组件库迁移另批。
