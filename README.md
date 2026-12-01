<div align="center">

# 北极星前瞻预测 · North Star Foresight

**把一个模糊的商业问题,变成一份有依据、可证伪的行业前瞻判断。**
**Turning a vague business question into evidence-backed, falsifiable industry foresight.**

**中文** · [English](README_en.md) · [🔎 在线证据库 Online evidence libraries](https://merlinming3-pixel.github.io/north-star-foresight/)

[简介](#简介--overview) · [看看结果](#看看结果它推出了什么) · [它怎么工作](#它怎么工作) · [回测](#回测站在过去推未来再和真实结果对账) · [仓库内容](#仓库里有什么) · [快速开始](#快速开始) · [许可](#许可禁止商业使用) · [联系](#联系与讨论)

</div>

---

## 简介 · Overview

**北极星**是一个由多个 AI 子智能体接力完成的"推演智能体"。你给它一个问题,比如:

> 站在 2026 年 11 月,AI 背景下,2026–2030 年中国的线上交易方式会出现哪些新的商业形态?哪些会成功、哪些会失败,为什么?

它不会直接写一段"看起来很对"的文字,而是按固定流程:**列清单 → 检索证据 → 检查覆盖 → 推演 → 反方挑错 → 修订 → 出报告**。每个结论都会给出成败判断、把握高低、起量年份、潜在规模,并且挂着可以点开核对的证据卡片。

**North Star** is a multi-agent foresight system. Given a question such as *"Which new business models will emerge in China's online commerce in the AI era (2026–2030), and which will succeed or fail?"*, it runs a fixed pipeline — checklist, evidence retrieval, coverage checks, deduction, adversarial critique, revision, reporting — and outputs judgments on success/failure, confidence, take-off timing and potential size, each linked to verifiable evidence cards.

本仓库公开北极星到目前为止的**全部架构**(规则、程序、说明模板、行业核对表)、**历次回测**,以及**四份完整的行业推演**。
This repository publishes the **full architecture**, **the backtests**, and **four complete industry deductions**.

---

## 看看结果:它推出了什么

> 🔎 **不用安装就能看**:四份推演的完整证据库已发布成网页 → **[https://merlinming3-pixel.github.io/north-star-foresight](https://merlinming3-pixel.github.io/north-star-foresight/)**。点开任意一个判断,就能看到它依赖哪些格子、哪些证据卡,以及卡片的原文链接与发布日期。

下面四张"未来形态全景"图,分别来自四次完整运行。每一项都是一种新的商业形态,按**潜在规模**和**把握高低**摆放,颜色表示成败判断。

### AI 时代中国线上交易方式(2026–2030)

1,194 张证据卡 · 25 种形态 · 核心判断:AI 改变的主要是"怎么决定买什么",而不是"谁替你下单"。

![AI 时代中国线上交易方式:未来形态全景](docs/images/landscape_aitrade2026.png)

### AI 时代美国社交媒体与内容产业(2026–2030)

1,285 张证据卡 · 主报告 26 种形态 + 6 个定制专题。

![AI 时代美国社交媒体与内容产业:未来形态全景](docs/images/landscape_aisocial2026.png)

### AI 时代中国个人的工作、学习、社交与娱乐(2026–2030)

2,444 张证据卡 · 38 组形态 · 核心判断:嵌进大入口的 AI 起量,独立新物种多数到 2030 年仍起不来。

![AI 时代中国个人发展:未来形态全景](docs/images/landscape_aiperson2026.png)

### 回测:美国宠物行业(站在 2019 年 6 月,推 2019–2022)

951 张证据卡 · 24 种形态 · 事后盲评得分与"直接问 AI"持平,校准更好。

![美国宠物行业回测:未来形态全景](docs/images/landscape_uspet2019.png)

---

## 它怎么工作

### 一次运行的主线

| 步骤 | 做什么 | 谁来做 |
|---|---|---|
| 1 登记 | 问题、地区、参照国、截止日、时间窗只登记一次,之后所有说明由程序生成 | 总控 + 程序 |
| 2 清单 | 按行业核对表列出要查的类别、力量、参照国对照、关键驱动 | 清单检索员 |
| 3 取证 | 第 1 轮铺开、第 2 轮专补一手来源;每张卡写清来源、数据期、一手 / 二手 | 检索员 |
| 4 按结论补查 | 先推一版草稿,找出"结论最依赖、证据又不够"的关键格子,只补这些 | 推演者、检查员 |
| 5 二阶推演 | 做平台 × 制度 × 参照国的交叉,找清单外的新形态 | 大模型 |
| 6 正式推演 | **换一个新的子智能体**,不读草稿,从完整证据重推 | 正式推演者 |
| 7 反方与修订 | 独立反方挑错,意见分"新证据 / 违规 / 判断"三类,逐条处理 | 反方、推演者 |
| 8 打分(回测) | 匿名化后由盲评员匹配,分数由程序算 | 盲评员 + 程序 |
| 9 报告 | 撰稿、复核、拼装、交付检查,出 PDF / Word 与证据库 | 撰稿人、复核员 |

计数、比对、停止判定、打分、时效检查这类机械的事一律交给程序,判断才交给子智能体。

### 证据先过关:每一格都要"满足"

清单里的每个类别,都要在六个方面(规模与采用、单位经济、主要玩家与格局、制度、用户行为、参照国对应)各自查到证据。**一格至少 2 个独立来源、其中至少 1 个一手来源才算"满足"**;不足的格子由程序自动生成补查任务,每格最多查两次(最关键的格子可以换角度查第三次)。

![证据库:分类汇总,每格显示是否满足与卡片数](docs/images/evidence_grid.png)

### 每个判断都能点开核对

每种形态都写明成败、起量年份、把握高低、假设与不确定性(含反方补充),下面列出依赖的格子和全部依据卡片,卡片带原文链接、发布日期和可信度初评。

![证据库:形态 F08 的判断与依据卡片](docs/images/evidence_form.png)

### 三道隔离,防止"自己说服自己"

- **正式推演不读草稿**:避免把第一印象一路带到结论。
- **反方不读草稿和其他版本**:只看正式推演本身挑错。
- **回测的标准答案对推演一侧全程不可见**:封存清单由独立智能体写好,打分前谁都不读。

### 截止日纪律

- **回测**:站在过去某一天推演,不准使用那天之后的资料和记忆;发布日期晚于截止日的资料由程序自动标为"事后资料",不计入证据。
- **运行模式**:每个数字用最新一期(日更数据取截止日当天),报告导出前必须通过时效检查。

---

## 回测:站在过去推未来,再和真实结果对账

满分 48。"基线"是直接让通用 AI 凭记忆作答,作为对照。

| 回测 | 推演(反方前 / 后) | 基线 |
|---|---|---|
| 印度(2016 → 2017–2021) | 29 / 26 | 33 |
| 印尼(2016) | 30 / 30 | 38 |
| 巴西(2016) | A 21 / 20,B 24 | 43 |
| 越南 零售餐饮(2016) | A 38 / 36,B 35 / 34 | 45 |
| 韩国 消费观念(2019) | A 19 / 19,B 20 / 20 | 33 |
| 韩国 重跑 | A 24 / 24,B 26 / 22 | 33 |
| 美国 宠物行业(2019 → 2019–2022) | A 41 / 40,B 39 / 39 | 41 |

成绩随架构迭代逐步上升,最近一次首次与基线持平、校准高于基线。需要说明:基线凭的是模型对这段历史的"记忆",推演一侧不允许用,所以这个比较对北极星偏严。**每次回测的复盘与由此留下的规则修订都在 `docs/` 里,不好看的数字也照实公开。**

---

## 仓库里有什么

| 路径 | 内容 |
|---|---|
| `docs/运行架构v3.md` | **唯一现行规则**。第一层讲道理(先看总图),第二层 L0–L14 是逐条规则,附录 D 是术语对照表 |
| `docs/使用说明.md` | 命令手册:总调度与手动逐步运行 |
| `docs/回测*.md` | 各次回测复盘 |
| `docs/运行架构v2.md` | 上一版规则(归档,只作来由查证) |
| `tuiyan/` | 流程程序:入口 `cli.py`,总调度 `orchestrate.py`,反方后版本 `critique.py`,报告排版等 |
| `tuiyan/templates/` | 各子智能体的说明模板:检索员、排序员、推演者、反方、盲评员、撰稿人等 |
| `config/` | 框架参数(`framework.json`)、行业核对表(`checklists/`)、报告术语表 |
| `runs/` | 历次运行的全部状态与产出:清单、证据卡、覆盖表、推演、反方、修订、报告正文与图表 |
| `runs/*_eval/` | 回测的封存清单、匿名答案与打分 |
| `viewer/` | 证据库页面及生成程序 |
| `tests/` | 回归测试 |

公开的完整运行:

| 运行目录 | 内容 |
|---|---|
| `runs/aitrade2026` | AI 时代中国线上交易方式(正式报告) |
| `runs/aisocial2026` | AI 时代美国社交媒体与内容产业(正式报告 + 定制专题) |
| `runs/aiperson2026` | AI 时代中国个人的工作、学习、社交与娱乐(正式报告 + 定制专题) |
| `runs/uspet2019` | 回测:美国宠物行业(含报告各档位与英文版) |
| `runs/indonesia2016`、`brazil2016`、`vietnam2016`、`korea2019`、`korea2019b` | 其他回测 |

---

## 快速开始

**需要**:Python 3;[Claude Code](https://claude.com/claude-code)(子智能体目前在 Claude 上运行)。

```bash
# 1. 登记一个问题(参数说明见 docs/使用说明.md)
python3 -m tuiyan.cli init runs/<名> --问题 "…" --地区 … --参照国 … --截止日 … --时间窗 … --档位 标准 --核对表 自动

# 2. 让总调度给出下一批任务,把任务交给子智能体执行
python3 -m tuiyan.orchestrate next runs/<名>

# 3. 每批返回后,报告完成并领下一批;或用 run 无人值守
python3 -m tuiyan.orchestrate next runs/<名> --done <任务id>
```

运行测试:

```bash
python3 -m tests.test_pipeline && python3 -m tests.test_orchestrate
```

在 Claude Code 里打开本仓库时,`CLAUDE.md` 会告诉 AI 怎么接手运行。

---

## 许可:禁止商业使用

本项目采用 **[PolyForm Noncommercial License 1.0.0](LICENSE.md)**。

- ✅ **允许**:个人学习与研究、教学、非营利组织使用,以及修改和非商业分享(须保留许可与版权声明)。
- ❌ **禁止**:任何商业用途,包括但不限于用本项目或其修改版提供付费服务、出售报告、集成进商业产品。
- 如需商业授权,请先联系作者。

> 因为限制了商业使用,本项目严格说属于"源码公开(source-available)",而非 OSI 定义下的"开源"。

**License:** PolyForm Noncommercial 1.0.0 — free for personal, research, educational and non-profit use; **commercial use is prohibited** without the author's written permission.

---

## 联系与讨论

我们公开架构,是希望和更多人一起讨论:**AI 时代各行各业会长出哪些新的商业形态,以及怎样做出更靠谱的前瞻判断。**

- 欢迎在 Issues 里提问、指出规则漏洞、分享你自己的回测或推演结果;
- 也欢迎交流推演方法、证据标准和未来的发展趋势。

📮 **联系作者 / Contact**:18211131052@163.com

---

<details>
<summary><b>English: more details</b></summary>

**What it does.** North Star decomposes a foresight question into many small tasks handled by isolated sub-agents (list retriever, ranker, retrievers, content checker, draft deducer, key-cell critic, stability checker, second-order deducer, formal deducer, critic, writer, reviewer, and — for backtests — sealer, baseline and blind scorer). A central orchestrator (`tuiyan/orchestrate.py`) advances fixed stages; all hand-offs go through files that code can validate.

**Evidence standard.** Each category is checked across six facets (scale & adoption, unit economics, players & structure, regulation, user behaviour, reference-country analogue). A cell counts as covered only with ≥2 independent sources including ≥1 primary source; gaps generate follow-up retrieval tasks automatically.

**Isolation.** The formal deducer never reads the draft; the critic never reads drafts or other versions; in backtests, the sealed answer key is invisible to the deduction side until scoring.

**Backtests.** The system deduces from a past cut-off date without using later information, and its answers are blind-matched against what actually happened (max 48). Results and post-mortems are in `docs/`. The latest backtest (US pet industry, 2019→2022) matched the memory-based baseline with better calibration.

**Documentation** is currently in Chinese; the authoritative rulebook is `docs/运行架构v3.md`.

</details>
