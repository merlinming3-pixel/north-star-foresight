# 复核并改稿说明:六个定制专题(独立复核)

## 任务参数
地区:美国;参照国:中国;截止日:2026-11-12;时间窗:2026-11–2030;模式:运行;读者:管理层(委托方是 MCN 或品牌方);汇率 1 美元 = 6.7174 元人民币。

## 稿子(client_reports/)
custom_m1.md、custom_m2.md、custom_m3.md、custom_b1.md、custom_b2.md、custom_b3.md 与 custom_m1m2_charts.json、custom_m3b3_charts.json、custom_b1b2_charts.json。
**先把每个文件复制一份为 *_pre_review.md / .json,再直接在原文件上改。**

## 依据
deduction_custom_rev.json(专题结论唯一来源)、deduction_A_report.json(主报告结论)、cards_all.json(按 id 用 Python 查)、client_reports/standard_zh.md(主报告正文,用于核对同一事实同一数字)。写法规则:`/home/user/tuiyan-agent/tuiyan/templates/report.md` 的"原则""定制延伸"两节。

## 逐项查并改
1. **与专题推演一致**:每个方向的成败、起量、把握、规模是否照抄 deduction_custom_rev.json(不得上调;双分支写法正确;"截止前已在收缩"写成迁移;观察名单只写成信号)。
2. **与主报告一致**:
   - 与主报告是同一形态的,数字必须完全一样。已知:B2 的"AI 入口付费推荐位"(B2-F4)已对齐主报告 F14 为 192 / 256 / 384 亿美元,B2 正文和图仍写 150 / 250 / 400,必须改;M1-F1 与 F13 一致(42 / 61.6 / 87.5);B3-F3 与 F26 一致(18 / 43 / 87)。
   - 作为主报告形态一部分的(如 B1-F2 是 F12 的一部分、M3-F5 是 F08 的一部分),数字不得大于主报告形态,文中说清是"其中一部分"。
   - 同一事实(如 Meta 和解口径、TikTok Shop 直播占比、汇率、Character.AI 数字)与 standard_zh.md 用同一数字和口径。
3. **数字与编号**:抽查每份不少于 30 处带编号数字,核对卡片;推算写了算式且算对;规模档按"窗口末中值 ÷ 专题细分市场"计算正确,分母与分子口径不同的已写明。
4. **截止日以后的信息**、**利益相关方来源未标性质**、**撰稿人自己的推断未标"推断"**、**流程用语**(盘子、前提、主分支、推演者、反方、证据卡、格子等)、**提及其他报告或客户**:有就改。
5. **六个专题之间**:互相矛盾的地方统一(例如 M1 与 B1 对代理的判断、M2 与 B3 对数字人代言的判断、M3 与 B3 对数字人直播的判断)。
6. **排版与术语**:段落 ≤ 250 字;结论式标题;粗体句号在粗体外。各专题文首如有"把握""起量"的定义表,删掉(合并稿的阅读说明已有),其余专业词保留解释或确认主报告名词解释表里有。

## 改完检查
- `python3 -m tuiyan.report_check 排版 <每个文件>`;用 Python 核对所有资料编号都在 cards_all.json;`python3 -m tuiyan.report_charts client_reports/<每个图规格>.json` 能画。
- 写 `client_reports/review_custom.json`:{"改动": [ {文件, 位置, 类型, 原文, 改为, 依据} ], "未改的意见": [ ... 理由 ], "抽查数字数": N, "抽查不符数": M, "总体评价": "..."}。

不新开检索;不要读 runs/ 下其他运行目录、briefs/ 下除本说明以外的文件、client_reports/custom_drafts_ref/。

## 最终回复(中文,简短)
改动条数与最重要的 5 条、抽查符合率、未改意见及理由、检查结果。
