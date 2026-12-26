# Skill 设计与引用

## 原则
GitHub 上好的 skill 直接装到项目中引用，不重写。装前核许可证/活跃度/契合度，记录来源与版本，更新走单独变更回归金标。

## 已装入项目 skills/
| Skill | 用途 | 对应员工 |
|---|---|---|
| premium-frontend-workbench | 精品前端工作台 | 开发助理/运营 |
| frontend-design | 前端设计 | 开发助理 |
| ui-ux-pro-max | UI/UX 设计智能 | 内容/运营 |
| marketing-copywriting | 营销文案 | 内容助理 |
| marketing-social | 社交内容 | 内容/运营 |
| viral-topic-distill | 爆款选题蒸馏 | 内容助理 |

来源：雇主已审计安装的 custom-skills 复制入仓，版本随仓库走。

## GitHub Skill 生态（实查 2026-12-25）
| 仓库 | Stars | 用法 |
|---|---|---|
| obra/superpowers | 343,552 | 开发方法论 skill 框架，学流程 |
| anthropics/skills | 212,149 | 官方 Agent Skills，优先引用 |
| ComposioHQ/awesome-claude-skills | 82,224 | 精选清单，选型入口 |
| vercel-labs/agent-skills | 36,351 | 前端/React skill |

## 员工技能包映射
技能包 = skill 目录 + 工具授予 + 金标考试。雇佣组合时勾选技能包，组合后合并考试；用户可上传自有 skill（声明工具/数据/金标，过网关审核）。

## 前端设计 skill 选型（2026-12-26，GitHub 实查 + X/社区高热推荐）

| Skill/库 | 来源 | 热度证据 | 许可证 | 用途 |
|---|---|---|---|---|
| frontend-design | anthropics/skills | skills.sh 安装 1,219,056（2026-12-07 查） | 见上游 | 新 UI 设计方向 |
| Web Design Guidelines | Vercel | 安装 960,163 | 见上游 | UI 规则评审 |
| UI UX Pro Max | nextlevelbuilder/ui-ux-pro-max-skill | GitHub 171,970 stars，安装 505,113 | MIT | 设计系统推荐（已装 skills/） |
| Impeccable | 社区 | 安装 469,102 | 见上游 | 现有 UI 批判打磨 |
| Review Animations | Emil Kowalski | 安装 370,651 | 见上游 | 动效评审 |
| taste-skill | Leonxlnx/taste-skill | GitHub 133,642 stars | MIT | 设计品味三旋钮 |
| shadcn/ui Skill | shadcn-ui/ui | 安装 175,142 | MIT | 组件库正确用法 |
| GSAP Skills | greensock/gsap-skills | 官方 | 见上游 | 滚动/时间线动效 |
| Motion for React | motiondivision/motion | GitHub 37,398 stars | MIT | React 动效库 |

已装：premium-frontend-workbench、frontend-design、ui-ux-pro-max（skills/）。
待装（改进批次）：taste-skill、Impeccable、Review Animations、shadcn skill、GSAP skills；动效库 Motion。
