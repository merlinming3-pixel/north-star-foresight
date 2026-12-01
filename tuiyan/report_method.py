"""报告"方法与证据说明"一章的标准写法(2026-11-11 与用户确认):六步研判法是基础方法,按客户需求另加专门方法;数字从运行数据自动填。快照里可加"专题"/"专题_en",写明本报告另加的专题研究。

  python3 -m tuiyan.report_method 统计 runs/<名> <快照.json> [--不含 R60]   # 算出本报告用到的数字,存成快照
  python3 -m tuiyan.report_method 套用 <报告.md> <输出.md> <快照.json> [--语言 zh|en] [--概览]

套用:把报告里"方法与证据说明 / Method and evidence"一章换成标准写法(步骤 1–6 + 统计表 + 达标定义),
保留原章里"达标"定义之后的内容(没查清的关键问题、可能的偏差);--概览 时这两部分改成一句"见深度研究版"。
数字用快照,报告定稿后不随后续补查变动。统计含内容检查通过率(L5.7)、本地语言来源占比(L2.15)、停止原因与未取得资料(L11.21);
套用前列出原章里会被覆盖的手改行(要保留的改进程序,或写在"达标 ="之后)。"""
import glob
import json
import re
import sys
from pathlib import Path

PRIMARY = {"公司公告或财报", "官方文件", "官方统计"}

# L2.15:本地语言来源占比。地区 → 本地语言(语言码, 中文名, 英文名);卡上有"原文语言"字段时以它为准,
# 没有时按来源网址的国家域名与来源名称的文字推断(只是近似,方法章不写推断细节)
LOCAL = {"中国": ("zh", "中文", "Chinese"), "美国": ("en", "英语", "English"), "英国": ("en", "英语", "English"),
         "韩国": ("ko", "韩语", "Korean"), "日本": ("ja", "日语", "Japanese"), "越南": ("vi", "越南语", "Vietnamese"),
         "印尼": ("id", "印尼语", "Indonesian"), "印度尼西亚": ("id", "印尼语", "Indonesian"),
         "巴西": ("pt", "葡萄牙语", "Portuguese"), "印度": ("hi", "印地语等本地语言", "Hindi and other Indian languages"),
         "德国": ("de", "德语", "German"), "法国": ("fr", "法语", "French")}
TLD = {"cn": "zh", "kr": "ko", "jp": "ja", "vn": "vi", "id": "id", "br": "pt", "de": "de", "fr": "fr", "uk": "en",
       "us": "en", "gov": "en", "edu": "en", "mil": "en"}
VI = re.compile(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)


def card_lang(c):
    """一张卡原文的语言码(推断)。"""
    if c.get("原文语言"):
        return str(c["原文语言"]).strip().lower()[:2]
    name = str(c.get("来源名称") or "")
    if re.search(r"[\uac00-\ud7af]", name):
        return "ko"
    if re.search(r"[\u3040-\u30ff]", name):
        return "ja"
    host = re.sub(r"^[a-z]+://", "", str(c.get("来源") or "").lower()).split("/")[0].split(":")[0]
    tld = host.rsplit(".", 1)[-1] if "." in host else ""
    if tld in TLD:
        return TLD[tld]
    if re.search(r"[\u4e00-\u9fff]", name) and not re.search(r"[A-Za-z]{3,}", name.split("(")[0].split("(")[0]):
        return "zh"
    if VI.search(name):
        return "vi"
    if tld == "in":
        return "en"
    return "en" if host else ""


def stop_reason(run):
    """最后一次停止判定的原因,改成对外说法(不出现格子、关键格子等内部用语)。"""
    files = sorted(Path(run).glob("checks/stop_r*.json"),
                   key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
    if not files:
        return "", ""
    d = json.loads(files[-1].read_text())
    why, act = str(d.get("原因") or ""), d.get("决定")
    if act == "停" and why.startswith("结论稳定"):
        return ("最后一轮补查后,各项判断不再变化", "after the last round of research, no judgment changed any more")
    if act == "停":
        return ("最后一轮补查后仍有少量判断变动,但影响它们的关键问题都已查到上限、没有新线索;没有新资料支撑的变动一律降低把握",
                "a few judgments still moved after the last round, but the questions behind them had reached the research "
                "limit with no new leads; moves without new evidence were given low confidence")
    if d.get("未查过的格子") or d.get("可补关键格子"):
        return ("补查达到轮次上限后停止;仍未查清的问题列入下文", "research stopped at the round limit; open questions are listed below")
    return ("影响结论的关键问题已无可补的资料来源", "no further sources were available for the questions that decide the conclusions")


def marked_low(run):
    """L6.8:最后一次停止判定里没有新卡支撑、按规则标低把握的变化数。"""
    files = sorted(Path(run).glob("checks/stop_r*.json"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
    return len(json.loads(files[-1].read_text()).get("需标低的变化") or []) if files else 0


def stats(run, exclude=()):
    run = Path(run)
    reg = json.loads((run / "registry.json").read_text())
    cards = []
    for f in sorted(glob.glob(str(run / "cards" / "*.jsonl"))):
        if any(Path(f).name.startswith(x) for x in exclude):
            continue
        cards += [json.loads(l) for l in open(f) if l.strip()]
    pre = [c for c in cards if c.get("事后资料") != "是"]
    grid = json.loads((run / "grid.json").read_text())["类别"]
    cell = {}
    for row in grid:
        for v in row["格子"].values():
            cell[v.get("状态")] = cell.get(v.get("状态"), 0) + 1
    chain = {}
    for g in json.loads((run / "chain_level.json").read_text())["格子"]:
        for v in g.get("子项", {}).values():
            chain[v] = chain.get(v, 0) + 1
    disp = json.loads((run / "dispatch.json").read_text())
    jobs = disp.get("任务", disp)
    jobs = list(jobs.values()) if isinstance(jobs, dict) else jobs
    n_ret = sum(1 for j in jobs if isinstance(j, dict) and (j.get("角色") == "检索" or j.get("类型") == "检索"))
    # 总调度以外派出的检索(定制补查、时效补查等):plan 里前缀不在 dispatch.json 任务里的才另计
    ids = set(disp.get("任务", {}).keys()) if isinstance(disp.get("任务"), dict) else set()
    for p in glob.glob(str(run / "plan_r*.json")):
        for t in json.load(open(p)):
            px = t.get("前缀") if isinstance(t, dict) else None
            if px and px not in ids and not any(px.startswith(x) for x in exclude):
                n_ret += 1
    # L5.7:内容检查通过率(独立检查员逐项核对内容切题;按格子最后一次结果)
    checks = json.loads((run / "state.json").read_text()).get("内容检查", {}) if (run / "state.json").exists() else {}
    verdicts = [v for v in checks.values() if v in ("通过", "部分", "不通过")]
    # L2.15:本地语言来源占比(截止日前的资料)
    code, lname, lname_en = LOCAL.get(reg.get("地区", ""), ("", reg.get("地区", "") + "本地语言", "the local language"))
    langs = [card_lang(c) for c in pre]
    why, why_en = stop_reason(run)
    return {"截止日": reg["截止日"], "参照国": "、".join(reg.get("参照国", [])), "核对表": reg.get("核对表", ""),
            "类别": len(grid), "面": 6, "格子": sum(cell.values()), "达标": cell.get("满足", 0),
            "不足": cell.get("不足", 0), "未查": cell.get("低相关未补", 0),
            "未取得": sum(v for k, v in cell.items() if k not in ("满足", "不足", "低相关未补")),
            "大环境": sum(chain.values()), "大环境达标": chain.get("满足", 0), "大环境不足": chain.get("不足", 0),
            "大环境空": chain.get("空", 0), "卡片": len(cards), "来源": len({c.get("来源") for c in cards}),
            "事后": len(cards) - len(pre),
            "一手占比": round(100 * sum(1 for c in pre if c.get("来源类型") in PRIMARY) / max(len(pre), 1), 1),
            "检索任务": n_ret,
            "内容检查": len(verdicts), "内容检查通过": verdicts.count("通过"), "内容检查部分": verdicts.count("部分"),
            "内容检查不通过": verdicts.count("不通过"),
            "内容检查通过率": round(100 * verdicts.count("通过") / len(verdicts), 1) if verdicts else None,
            "本地语言": lname, "本地语言_en": lname_en,
            "本地语言占比": round(100 * sum(1 for x in langs if code and x == code) / max(len(pre), 1), 1) if code else None,
            "停止原因": why, "停止原因_en": why_en, "停止时标低": marked_low(run)}


def _rows(st, lang):
    """v3 新增的统计行(内容检查通过率、本地语言来源占比、停止原因);旧快照没有这些键时不出行。"""
    out = []
    if lang == "en":
        if st.get("内容检查通过率") is not None:
            out.append(f"| Relevance check by independent checkers | {st['内容检查通过率']}% passed ({st['内容检查']} items checked: "
                       f"{st['内容检查通过']} passed, {st['内容检查部分']} partly, {st['内容检查不通过']} failed and re-researched) |")
        if st.get("本地语言占比") is not None:
            out.append(f"| Local-language share (sources dated before the cutoff) | {st['本地语言占比']}% in {st['本地语言_en']} |")
        if st.get("停止原因_en"):
            out.append(f"| Why research stopped | {st['停止原因_en'][0].upper()}{st['停止原因_en'][1:]} |")
        if st.get("停止时标低"):
            out.append(f"| Judgments still moving at the stop, without new evidence | {st['停止时标低']}, given low confidence |")
        return "".join(r + "\n" for r in out)
    if st.get("内容检查通过率") is not None:
        out.append(f"| 独立检查员逐项核对内容切题 | 通过率 {st['内容检查通过率']}%(核对 {st['内容检查']} 项:通过 {st['内容检查通过']},"
                   f"部分 {st['内容检查部分']},不通过 {st['内容检查不通过']} 项退回补查) |")
    if st.get("本地语言占比") is not None:
        out.append(f"| 本地语言来源占比(截止日前的资料) | {st['本地语言占比']}%({st['本地语言']}) |")
    if st.get("停止原因"):
        out.append(f"| 停止补查的原因 | {st['停止原因']} |")
    if st.get("停止时标低"):
        out.append(f"| 停止补查时仍在变动、没有新资料支撑的判断 | {st['停止时标低']} 项,一律降低把握 |")
    return "".join(r + "\n" for r in out)


def _date_zh(d):
    y, m, dd = d.split("-")
    return f"{y} 年 {int(m)} 月 {int(dd)} 日"


def _date_en(d):
    import datetime
    return datetime.date.fromisoformat(d).strftime("%-d %B %Y")


def body(st, lang="zh"):
    if lang == "en":
        D = _date_en(st["截止日"])
        terms = json.loads((Path(__file__).resolve().parent.parent / "config" / "report_terms.json").read_text())["en"]["固定词"]
        st = dict(st, 参照国=", ".join(terms.get(x, x) for x in st["参照国"].split("、")))  # 国名照译名表
        extra = (f" This report adds a focused supplementary study on {st['专题_en']}." if st.get("专题_en") else "")
        return f"""The six-step method below is North Star's foundation. It has two aims: to ground conclusions in facts available at the time rather than in hindsight, and to make every judgment traceable to specific sources, with the conditions under which it should be revised written down in advance. On top of this foundation, we add research methods tailored to each client's industry or category and to their specific questions, such as targeted research on a sub-segment or benchmarking of a particular company.{extra}

**1. Define the scope: {st['类别']} business categories × {st['面']} lenses, plus a big-picture check**

- Using industry classifications and an industry checklist, we list {st['类别']} business categories; leads that fall outside the list are logged separately and assessed in every round.
- Each category is researched through six lenses: scale and adoption, unit economics, key players and landscape, rules and regulation, customer behavior, and the reference market ({st['参照国']}), {st['格子']} items in all.
- A separate big-picture check covers technology and information, business models, consumer behavior and needs, values and attitudes, rules and institutions, and external shocks, at macro, industry and company level ({st['大环境']} items), so that outside forces are not missed.

**2. Gather evidence in rounds: broad first, then deep; primary sources first**

- Round one casts a wide net; round two fills only the gaps and requires primary sources (company filings and releases, government documents, official statistics); later rounds target the questions that decide the conclusions and the points raised in the independent challenge. This report used {st['检索任务']} research assignments.
- Every fact becomes a source card recording the link, publication date, event date, source type and whether it is primary. Cards are never deleted, so every step can be re-checked.
- Coverage standard: at least 2 independent sources, at least 1 of them primary, with relevance checked item by item by an independent checker. Items that fall short are listed under "Key questions still open", and confidence in the related judgments is lowered.
- Cutoff discipline: only sources published on or before {D} serve as evidence; anything published later is flagged and used only as supporting material.

**3. Judge: evidence first, conclusions second, in two independent passes**

- Draft pass: we judge whether each new business model will succeed, when it will scale and how large it can get. The key facts behind each judgment are challenged one by one; weak points go back to step 2 for more research until the conclusions stop moving.
- Second-order scan: a dedicated check for knock-on effects, interactions between changes, and new business models outside the list.
- Final pass: a separate team redoes every judgment without seeing the draft, in two independent versions compared for stability; a program checks that every category ends with an explicit outcome (judged, watched or excluded).

**4. Independent challenge: find the errors, then sort them**

- Challengers' comments fall into three types: new evidence, a breach of method rules, or a difference of judgment. The first two are corrected directly; differences of judgment are not settled by persuasion but by another round of research before revision.
- Every judgment states its success conditions, its scale threshold and its revision triggers (counter-conditions written in advance). Where the outcome depends on a pending policy, both paths are written out with probabilities, and the call follows the more likely one.

**5. Quantify and grade with one yardstick**

- Size: every business is sized with the same formula (current base × growth or penetration assumption × discount for loss-making models), in low, mid and high cases, and graded by its share of the industry size benchmark (total industry size; basis stated in the reading guide): Large (≥ 5%), Mid (1–5%), Small (< 1%). Those without a revenue base are marked "Size TBD".
- Confidence: graded by the number of independent sources, whether they agree, and whether the judgment depends on pending policy; judgments without enough evidence are never rated High.
- Scenarios: each condition of the base case gets its own probability; shock scenarios describe only what would happen if the event occurred, without predicting the event itself.

**6. Continuous backtesting and refinement**

- We keep backtesting the method, across whole industries and within industry verticals, down to the details: we answer as of a past date, then score the answers item by item against what actually happened, and refine the rules accordingly.
- We also adjust the method to every client's questions, so that the output tracks reality more closely. The goal is to help clients judge where to take their business and to catch a glimpse of what lies ahead.

| Metric | Value |
| --- | --- |
| Source cards | {st['卡片']} from {st['来源']} independent sources ({st['事后']} published after {D}, used only as supporting material, not as a basis for judgments) |
| Primary-source share (sources dated before the cutoff) | {st['一手占比']}% (company filings and releases, official documents, official statistics) |
| {st['类别']} business categories × {st['面']} lenses = {st['格子']} items | {st['达标']} covered, {st['不足']} thin, {st.get('未取得', 0)} no material obtained, {st['未查']} judged low-relevance and not researched |
| {st['大环境']} big-picture checks | {st['大环境达标']} covered, {st['大环境不足']} thin, {st['大环境空']} empty |
| Research assignments | {st['检索任务']} (dispatched in rounds; primary sources required from round two) |
{_rows(st, "en")}
Covered = at least 2 independent sources including at least 1 primary source, with relevance checked item by item by an independent checker.
"""
    D = _date_zh(st["截止日"])
    extra = f"本报告在基础方法之外,增加了针对{st['专题']}的专题补充研究。" if st.get("专题") else ""
    return f""""六步研判法"是北极星的基础方法,目的有两个:让结论建立在当时可得的事实上,而不是事后的印象;让每个判断都能追溯到具体资料,并事先写明在什么情况下应当改判。在这一基础之上,我们会根据客户所在的行业与类目、特殊或具体的问题,增加专门的研究方法,例如针对某个细分类目的补充研究、针对某家公司的对标分析。{extra}

**1. 划定研究范围:{st['类别']} 类细分生意 × {st['面']} 个观察面,外加大环境检查**

- 依据行业分类与{st['核对表']}核对表,列出 {st['类别']} 类细分生意;清单外的新线索单独登记,每轮评估是否纳入。
- 每类细分生意从六个面取证:规模与采用、单位经济、主要玩家与格局、政策法规、用户行为、参照市场({st['参照国']})对照,共 {st['格子']} 项。
- 另设大环境检查:技术与信息、商业形态、人群行为与需求、观念、制度五条主线和外部冲击,在宏观、行业、企业三个层次核查,共 {st['大环境']} 项,避免只看行业内部而漏掉外部推力。

**2. 多轮取证:先广后深,一手优先**

- 分轮检索:第一轮广覆盖;第二轮只补缺口,并要求一手来源(公司财报与公告、政府文件、官方统计);之后针对影响结论的关键问题和质疑意见再补查。本报告共派出 {st['检索任务']} 份检索任务。
- 每条事实整理为一份资料卡片,记录原文链接、发布日期、事件时间、来源类型和是否一手;卡片只增不删,随时可复查。
- 达标标准:每一项至少有 2 个相互独立的来源、其中至少 1 个一手来源,并经独立检查员逐项核对内容切题;达不到的,列入"没查清的关键问题",相应判断的把握随之下调。
- 截止日纪律:只以 {D}及以前发布的资料为依据;之后发布的资料单独标注,只作辅助,不作依据。

**3. 研判:先找证据再下结论,两轮独立完成**

- 草稿研判:逐一判断每种新的商业形态会不会成、何时起量、能做多大;判断所依赖的关键事实由专门的挑战环节逐项质疑,薄弱处退回第 2 步补查,直到结论不再变化。
- 二阶扫描:专门检查一个变化引发的连锁影响、几种变化的交叉作用,以及清单之外可能冒出的新商业形态,防止漏判。
- 正式研判:由另一组在不看草稿的情况下重新完成全部判断,并独立做两份相互比对,检验结论是否稳定;程序核对每一类细分生意都有明确去向(判断、观察或排除),没有遗漏。

**4. 独立质疑:专门挑错,分类处理**

- 独立质疑环节对每个判断提出意见,分为三类:有新证据、违反方法规则、判断分歧。前两类直接修正;判断分歧不凭说服力定夺,而是补查一轮资料后由研判方修订。
- 每个判断都写明成败条件、起量门槛和改判阈值(事先写下的反证条件);取决于未定政策的,写出两种走向及各自概率,按更可能的一种下结论。

**5. 量化与分级:同一把尺子**

- 规模:所有商业形态用同一公式估算窗口末的年收入(当前基数 × 增长或渗透假设 × 亏损模式的折扣),给出低、中、高三档,并按占行业规模基准(行业总规模,口径见阅读说明)的比例分为大(≥ 5%)、中(1–5%)、小(< 1%);缺少金额基数的标"规模待估"。
- 把握:按独立来源的数量、方向是否一致、是否依赖未定政策评定;证据不足的判断不标"高"。
- 情景:基准情景依赖的每个条件单独估概率;冲击情景只写"若发生会怎样",不预测事件本身。

**6. 持续回测与修订**

- 我们持续对方法做历史回测,覆盖全行业和行业垂类,也深入到具体细节:站在过去某一天作答,再与之后的实际结果逐项对照打分,据此不断修订规则。
- 同时根据每位客户的需求调整方法,让输出更贴近实际。我们的目标是帮助客户判断业务方向,窥见未来一角。

| 指标 | 数值 |
| --- | --- |
| 资料卡片 | {st['卡片']} 份,来自 {st['来源']} 个独立来源(其中 {st['事后']} 份发布于 {D}之后,只作辅助,不当依据) |
| 一手来源占比(截止日前的资料) | {st['一手占比']}%(公司财报与公告、官方文件、官方统计) |
| {st['类别']} 类细分生意 × {st['面']} 个观察面 = {st['格子']} 项 | 达标 {st['达标']},不足 {st['不足']},未取得资料 {st.get('未取得', 0)},判断为关系不大而未查 {st['未查']} |
| 大环境检查 {st['大环境']} 项 | 达标 {st['大环境达标']},不足 {st['大环境不足']},空 {st['大环境空']} |
| 检索任务 | {st['检索任务']} 份(分轮派出,第二轮起要求一手来源) |
{_rows(st, "zh")}
达标 = 至少 2 个独立来源且至少 1 个一手来源,并经独立检查员逐项核对内容切题。
"""


def heading(st, lang):
    if lang == "en":
        return (f"Method and evidence: {st['卡片']} source cards from {st['来源']} independent sources; "
                "a six-step method, every judgment traceable and falsifiable")
    return f"方法与证据说明:{st['卡片']} 份资料、{st['来源']} 个独立来源;六步研判,每个判断可追溯、可证伪"


def apply(md, st, lang="zh", overview=False):
    pat = r"(?m)^## ((?:\d+\.\s*)?)(方法与证据说明|Method and evidence)[^\n]*\n"
    m = re.search(pat, md)
    if not m:
        raise SystemExit("报告里没找到方法与证据说明一章")
    start = m.start()
    nxt = re.search(r"(?m)^## ", md[m.end():])
    end = m.end() + nxt.start() if nxt else len(md)
    old = md[m.end():end]
    mark = "Covered = " if lang == "en" else "达标 = "
    tail = old.split(mark, 1)[1].split("\n", 1)[1] if mark in old else ""
    if overview:
        tail = ("\nKey questions still open and possible biases are listed in full in the deep research edition.\n"
                if lang == "en" else "\n没查清的关键问题和可能的偏差,深度研究版逐条列出。\n")
    gen = body(st, lang)
    new = f"## {m[1]}{heading(st, lang)}\n\n{gen}{tail.rstrip()}\n\n"
    return md[:start] + new + md[end:]


def overwritten(md, st, lang="zh"):
    """套用前提醒:原章"达标 ="之前、程序生成部分里手改过的行(新生成的文字里没有)会被覆盖。
    要长期保留的改动应改进本程序,或写到"达标 ="那一行之后(那部分原样保留)。"""
    m = re.search(r"(?m)^## ((?:\d+\.\s*)?)(方法与证据说明|Method and evidence)[^\n]*\n", md)
    if not m:
        return []
    nxt = re.search(r"(?m)^## ", md[m.end():])
    old = md[m.end():m.end() + nxt.start() if nxt else len(md)]
    mark = "Covered = " if lang == "en" else "达标 = "
    head = old.split(mark, 1)[0] if mark in old else old
    gen = {l.strip() for l in body(st, lang).splitlines()}
    return [l.strip() for l in head.splitlines() if l.strip() and l.strip() not in gen]


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "统计":
        ex = a[a.index("--不含") + 1].split(",") if "--不含" in a else []
        st = stats(a[1], ex)
        Path(a[2]).write_text(json.dumps(st, ensure_ascii=False, indent=1))
        print(json.dumps(st, ensure_ascii=False))
    elif a[0] == "套用":
        lang = a[a.index("--语言") + 1] if "--语言" in a else "zh"
        st = json.loads(Path(a[3]).read_text())
        src = Path(a[1]).read_text()
        lost = overwritten(src, st, lang)
        if lost:
            print(f"提醒:方法章里有 {len(lost)} 行与程序生成的不同,套用后会被覆盖(要保留就改 report_method,"
                  f"或写到'达标 ='一行之后):")
            for l in lost[:10]:
                print("  -", l[:100])
        Path(a[2]).write_text(apply(src, st, lang, "--概览" in a))
        print(a[2])
