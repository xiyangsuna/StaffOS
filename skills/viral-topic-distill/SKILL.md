---
name: viral-topic-distill
description: 爆款选题蒸馏。用 Monid 免费的 YouTube、TikTok、Reddit 接口拆一个赛道的爆款，蒸馏一个对标频道的选题公式，读评论区和 Reddit 找观众需求，最后合成 10 个带依据的选题，并生成一个可视化工作台。当用户说「找选题」「拆爆款」「对标账号」「蒸馏频道」「评论区在问什么」「爆款选题蒸馏」时使用。
---

# 爆款选题蒸馏

一句话：横着看赛道什么火，竖着看一个头部账号怎么持续做火，再听观众在要什么，最后合成能直接拍的选题。

## 硬规矩

1. **先免费，后付费。** YouTube、TikTok、Reddit 走 Monid 免费接口（provider `sft`，每次 $0）。X、小红书等其他平台是按次付费，跑之前先 `monid inspect` 看单价，把预计总价告诉用户，用户说「确认」再跑。
2. **注意免费额度。** 每小时 50 次、每天 200 次，三个平台合计，UTC 0 点重置。字幕接口额度更紧，只读播放最高的几条。一次完整流程约 50 到 60 次。
3. **只用真跑出来的数据。** 每个结论写清楚来自哪个数据、样本多少条。样本少（比如某类只有 4 条）要直说。
4. **出错不重复硬跑。** 接口返回 5xx 或「temporarily unavailable」时记下来，换同类接口试一次，还不行就跳过并告诉用户（出错不扣费）。
5. **不泄露凭证。** 输出和工作台里不放 API key、账号 ID、签名链接。

## Step 0：准备

- 没装 Monid 的，对 Agent 说：`set up https://monid.ai/SKILL.md`，装好后 `monid balance` 确认能用
- 问清三件事，没答的给默认值：赛道关键词（2 到 3 个，英文平台用英文词）、对标频道（YouTube 频道名或 @handle）、要不要加付费平台（默认不加）
- 数据统一存到 `data/`，文件名带平台前缀：`yt-` `tt-` `rd-` `ch-` `x-`

## Step 1：拆赛道（免费）

1. `monid discover -q "youtube search"` / `"tiktok search"` 找到 sft 的搜索接口，`monid inspect` 看参数
2. YouTube 每个关键词搜 10 条，TikTok 每个关键词搜 10 到 20 条，按播放量合并排序
3. 读 TikTok 前 5 到 8 条的字幕，取开头前三句
4. 归纳：标题有哪几种句式、开头第一句是什么类型（冲突 / 提问 / 结论 / 对白），每类举一条原文

## Step 2：蒸馏频道（免费）

1. 拉频道信息和最近视频（channel-videos 只返回最近约 10 条），不够 30 条的，用频道名 + 常用标题词再搜几轮补齐
2. 按时长或内容分类（比如短片 vs 教程），算各类播放**中位数**，不用平均数
3. 读各类播放最高的 3 到 4 条字幕，对比开头怎么说
4. 写成一句公式：什么内容 + 什么时机 + 什么标题句式 + 什么开头

## Step 3：读评论区和 Reddit（免费）

1. 对 Step 1、2 里播放最高的 5 条视频，各拉 20 条热评，按点赞排序
2. 按「提问 / 抱怨 / 求推荐 / 想要更多」归类，每类留 2 条原话和点赞数
3. Reddit 搜赛道相关 subreddit 的热帖，看高赞帖是什么类型

## Step 4：对标付费平台（可选，按次付费）

- X：拉 3 到 5 个对标账号近期原创推文，按浏览量排
- 小红书：搜赛道关键词，用综合排序（「热门」排序返回的多是当天新帖），按点赞排。多家服务商都有搜索接口，`monid discover` 里标 degraded 的容易超时，失败就换一家
- 跑之前报价，跑完把实际花费写进账单

## Step 5：合成选题和工作台

1. 合成 10 个选题，每个一句话依据，依据必须能在前面的数据里找到
2. 导出调用记录：`monid runs list -l 100 -j > data/runs.json`
3. 把结论和选题写进 `data/insights.json`（格式见下）
4. 生成工作台：`python3 <skill 目录>/scripts/build_workbench.py <工作目录>`，然后打开 `<工作目录>/workbench/index.html`。模块：总览、赛道爆款、频道蒸馏、评论区和 Reddit、付费平台对标、选题清单、调用账单。缺哪类数据，对应模块就显示提示

### data/ 文件名约定

每次 `monid run ... -o <文件>` 直接存成下面的名字，脚本按前缀识别：

| 文件 | 内容 |
| --- | --- |
| `yt-search-<词>.json` | YouTube 搜索结果 |
| `tt-search-<词>.json` | TikTok 搜索结果 |
| `tt-tr-<视频id>.json` | TikTok 字幕 |
| `ch-videos-<任意>.json` | 对标频道视频列表，可以多个（最近视频 + 补搜），按 id 去重；`insights.json` 里写了 handle 的，只保留这个频道自己的视频 |
| `ch-tr-<视频id>.json` | 对标频道字幕 |
| `cmt-<视频id>.json` | YouTube 评论 |
| `rd-<任意>.json` | Reddit 帖子 |
| `x-<用户名>.json` | X 推文（按次付费） |
| `xhs-search-<词>.json` | 小红书笔记搜索（按次付费） |
| `runs.json` | 调用记录 |
| `insights.json` | 结论和选题 |

### insights.json 格式

所有字段都可以省略，省略的部分工作台不显示。每条结论都要带数据。

```json
{
  "track": "AI 工具 / AI 视频",
  "headline": "总览页大标题",
  "findings": [{"h": "一句话结论。", "p": "数据依据"}],
  "trackNotes": {"yt": "YouTube 标题规律", "tt": "TikTok 内容规律"},
  "channel": {
    "name": "频道名", "handle": "@handle", "subs": 204000,
    "splitSeconds": 400, "splitLabels": ["短片", "教程 / 资讯"],
    "note": "时长和播放的结论", "openingNote": "两类视频开头的区别",
    "titlePatterns": [{"match": "You'll See Today", "label": "中文解释"}],
    "keywords": ["标题里常出现的词"]
  },
  "voice": {"groups": [{"tag": "嫌声音假", "quote": "评论原话（中文）"}], "redditNote": "Reddit 高赞规律"},
  "paid": {"note": "付费部分说明和实际花费", "skipped": [{"name": "小红书", "note": "为什么没跑成"}]},
  "topics": [{"h": "选题", "p": "依据"}]
}
```

`splitSeconds` 按频道实际情况定：先看时长分布有没有明显的两堆，再定分界线。

## 汇报格式

1. 跑了哪些接口、多少次、花了多少钱（免费 / 付费分开）
2. 三到四条最重要的发现，每条带数据
3. 10 个选题
4. 哪些接口出错、跳过了什么
5. 工作台文件位置

## 本地环境（Muse，2026-12-12 安装）

- Monid 调用走 REST helper（Key 在 Secure Vault，不落文件）：
  `python3 ~/workspace/custom-connectors/custom.monid/bin/monid_api.py discover|inspect|run|balance|runs ...`
  上文所有 `monid discover/inspect/run/runs list` 命令都换成这个 helper 的对应子命令，参数一致（run 用 `-i '<json>' -o <文件>`）。
- Monid CLI 本体也装了（`~/workspace/.monid/monid`，v0.2.0），但 CLI 需要把 Key 存进本地配置文件，与 Secure Vault 规则冲突，默认不用；只有用户明确同意把 Key 存本地时才用。
- 工作目录：`~/workspace/viral-topic-runs/<日期>-<赛道>/`，内含 `data/` 和生成的 `workbench/`。
- 付费平台（X/小红书/抖音）跑之前必须先 inspect 报价并经用户确认；免费平台（YouTube/TikTok/Reddit，provider sft）可直接跑，注意每小时 50 / 每天 200 次额度。
- 政治/敏感话题不做（用户 2026-12-11 硬规则），选题只限 AI 工具、效率、省钱、娱乐互动等安全方向。

## 调用通道更新（2026-12-12）

- 实际通道是 Monid MCP（OAuth，custom.monid-mcp），不是 REST Key。运行端点用 `python3 ~/workspace/viral-topic-runs/monid_run.py <endpoint> '<body-json>' <outfile>`，它内部走 MCP client 并轮询到终态；发现/检查端点用 `~/workspace/viral-topic-runs/run_tool.py monid_discover|monid_inspect ...`。
- 连接器文档：~/workspace/custom-connectors/custom.monid-mcp/CONNECTOR.md（允许的工具、免费额度、错误恢复都在里面）。
