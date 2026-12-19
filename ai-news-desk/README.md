# AI News Desk

**一句话：脚本每小时自动收集 45 个源的资讯，Muse 只负责最后挑出最重要的 5 条。**

## 它解决什么问题

资讯太多，刷不过来；让 AI 全程抓取总结，又慢又烧 token，还容易编。

这个项目把活拆开：

- **收集信息这种苦力活，全部交给脚本。** 每小时自动抓 X、外媒、微博/知乎/抖音热榜、GitHub 趋势、Hugging Face 新模型、arXiv 论文等 45 个源，约 300 条。过滤旧闻和娱乐噪声、合并同事件重复报道、按热度和来源打分，最后留下 50 条候选。这一段不用 AI，零 token，约 17 秒跑完。
- **Muse 只做最核心的判断。** 每小时读精简后的 20 条候选，按「重要不重要、有没有看头」挑出最多 5 条，写中文标题、总结和入选理由；落选的也写明为什么落选。没够格的就不凑数。

## 和 Muse 怎么结合

```
脚本（每小时）          Muse（每小时一次）         你
45 源采集 ──► 50 条候选池 ──► 读精简版 20 条 ──► Top 5 + 入选/落选理由
零 token                  只做判断               在聊天里收到推送
                                              在展示页审计精选过程
```

- 采集、去重、打分、防重复推送：硬编码脚本，确定性运行，不经 AI。
- 精选、总结、写理由：Muse 本体，只读压缩过的候选文件，每轮 token 消耗极低。
- 展示页：只存数据和展示，不抓取、不调用 AI。

精选质量可审计：每条为什么入选、哪条为什么落选，都写出来给你看。选错了改规则，不靠堆算力。

## 快速开始

```bash
./install-dailyhot.sh   # 装本地热榜服务（微博/知乎/抖音/头条），可选
python3 collect.py      # 跑一轮采集，产出 data/candidates.json（50 条候选池）
```

每小时定时跑 `collect.py`，再让 Muse 读 `data/candidates_top.json` 精选 Top 5 即可。

## 说明

- 不需要任何 API Key，全部是公开 RSS/API；X 不登录抓取。
- 改源和账号：编辑 `collect.py` 顶部的 `SOURCES` / `X_ACCOUNTS`。
- 依赖：[DailyHotApi](https://github.com/imsyy/DailyHotApi)（中文热榜，本地自托管）、[RSSHub](https://github.com/DIYgod/RSSHub)（X/YouTube 路由）。

## 协议

[PolyForm Noncommercial License 1.0.0](LICENSE)：个人学习、研究、非营利使用、修改、分发都自由；**禁止商业化使用**（包括售卖、付费服务、商业产品集成）。
