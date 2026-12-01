"""报告多语言(L11.35)与交付检查(L11.17–L11.20)的机械核对。

  python3 -m tuiyan.report_check ready runs/<名>              # 第 10 步前:报告语言、货币登记了没有,译名表有没有这种语言
  python3 -m tuiyan.report_check compare 中文.md 译文.md       # 中文正本与译文的数字、年份、资料编号是否一致
  python3 -m tuiyan.report_check 时效 runs/<名> 报告.md         # 运行模式:引用的卡按发布频率是否最新一期、没交代的列出;汇率是否取截止日当天(L11.17)
  python3 -m tuiyan.report_check 排版 报告.md                   # 大段正文、一段里挤多条编号论据(L11.18)
  python3 -m tuiyan.report_check 术语 报告.md [核对表名]         # 报告术语表里出现在正文的词是否有解释(L11.19)
  python3 -m tuiyan.report_check 补报告术语表 报告.md [核对表名] # 名词解释表里有、报告术语表没有的词(提醒补进 config/report_glossary.json)
  python3 -m tuiyan.report_check 交付 报告.md                   # 出 PDF / Word 前的总检查:时效(运行模式)+ 排版 + 术语 + 双分支"各约一半"写法(L11.14);report_render / report_word 自动调用
数字按单位换算后比较(725.6 亿 = 72.56 billion);对不上的列出来,退回翻译员。"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

TERMS = json.loads((Path(__file__).resolve().parent.parent / "config" / "report_terms.json").read_text())
UNIT = {"亿": 1e8, "万": 1e4, "trillion": 1e12, "billion": 1e9, "bn": 1e9, "million": 1e6, "mn": 1e6,
        "thousand": 1e3, "万亿": 1e12}
NUM = r"\d[\d,]*(?:\.\d+)?"
UNITS = r"(万亿|亿|万|trillion|billion|bn|million|mn|thousand)?"
RANGE = re.compile(rf"({NUM})\s*(?:[–\-~至到]|to)\s*(?:US\$|\$|£|€)?\s*({NUM})\s*{UNITS}", re.I)
ONE = re.compile(rf"({NUM})\s*{UNITS}", re.I)
ID = re.compile(r"\b(?:[A-Z]{1,3}\d{2,4}(?:-\d{2,4})?)\b")


def ready(run):
    reg = json.loads((Path(run) / "registry.json").read_text())
    errs = []
    lang = reg.get("报告语言")
    if not lang or not lang.get("主语言"):
        errs.append("没登记报告语言(init --报告语言,主语言跟客户走)")
    else:
        for l in [lang["主语言"], *lang.get("附加", [])]:
            if l != "zh" and l not in TERMS:
                errs.append(f"译名表 config/report_terms.json 没有 {l},先补固定译名")
    if not reg.get("货币"):
        errs.append("没登记货币(默认目标国本币,客户另要换算时写明)")
    return errs


def _val(x, unit):
    v = float(x.replace(",", ""))
    return round(v * UNIT.get((unit or "").lower(), UNIT.get(unit or "", 1)), 6)


MONTHS = r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\b"


HEAD_UNIT = [(re.compile(r"亿"), "亿"), (re.compile(r"\bbn\b|billion", re.I), "billion"),
             (re.compile(r"万"), "万"), (re.compile(r"\bmn\b|million", re.I), "million")]


def _table_units(text):
    """表头写了单位的列(如"(亿美元)""(US$ bn)"),把单位补到该列每个裸数字后面。"""
    lines, out, head = text.split("\n"), [], None
    for ln in lines:
        if not ln.startswith("|"):
            head = None
            out.append(ln)
            continue
        cells = ln.strip().strip("|").split("|")
        if head is None:
            head = [next((u for rx, u in HEAD_UNIT if rx.search(c)), None) for c in cells]
        elif not set(ln) <= set("|- :"):
            cells = [re.sub(rf"(?<![\d.])({NUM})(?!\s*(?:%|万亿|亿|万|billion|bn|million|mn|thousand|[\d.]))",
                            rf"\1 {head[i]}", c) if i < len(head) and head[i] else c for i, c in enumerate(cells)]
            ln = "|" + "|".join(cells) + "|"
        out.append(ln)
    return "\n".join(out)


def numbers(text):
    text = _table_units(text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"\\[ ,;]|\\text\{|\}", " ", text)          # LaTeX 里的间隔和 \text{}
    text = re.sub(r"(?<!\d)\d{1,2} ?月(份)?", " ", text)  # 中文月份;英文写月份名
    text = re.sub(MONTHS, " ", text)
    # "280 / 350 / 450 万只":单位只写在最后一个,补到前面各项
    text = re.sub(rf"((?:{NUM}\s*/\s*)+)({NUM})\s*(万亿|亿|万|trillion|billion|bn|million|mn|thousand)",
                  lambda m: " ".join(f"{x.strip()} {m.group(3)}" for x in m.group(1).split("/") if x.strip())
                  + f" {m.group(2)} {m.group(3)}", text)
    text = ID.sub(" ", text)
    out = Counter()
    for m in RANGE.finditer(text):
        out[_val(m.group(1), m.group(3))] += 1
        out[_val(m.group(2), m.group(3))] += 1
    text = RANGE.sub(" ", text)
    for m in ONE.finditer(text):
        out[_val(m.group(1), m.group(2))] += 1
    return out


def compare(zh, tr):
    a, b = numbers(zh), numbers(tr)
    ia, ib = Counter(ID.findall(zh)), Counter(ID.findall(tr))
    key = lambda v: float(f"{v:.4g}")
    na = Counter({}); nb = Counter({})
    for v, n in a.items():
        na[key(v)] += n
    for v, n in b.items():
        nb[key(v)] += n
    return {"译文缺的数字": sorted((na - nb).elements()), "译文多出的数字": sorted((nb - na).elements()),
            "译文缺的资料编号": sorted(set(ia) - set(ib)), "译文多出的资料编号": sorted(set(ib) - set(ia))}


CARD_ID = re.compile(r"\b(?:[A-Z]{1,3}\d{0,4}-\d{2,4}|S-\d{3})\b")
YM = re.compile(r"(20\d\d)(?:\s*[-年./]\s*(\d{1,2}))?")
QTR = re.compile(r"(20\d\d)\s*[QＱ]\s*([1-4])")
# L11.17:只认明确的交代说法;"此前""曾""历史""对照"这类泛词不算
EXPLAIN = re.compile(r"历史对照|最新一期即此|即(?:为)?最新一期|最新(?:公布|发布|一期)(?:为|是)|尚未(?:公布|发布)|"
                     r"停止(?:单独)?(?:发布|披露|更新)|不再(?:单独)?(?:公布|披露|发布)|时效[::]")
FX = re.compile(r"汇率|兑美元|1 美元 ?= ?|USD/CNY|美元兑")
DATE = re.compile(r"(20\d\d)\s*年\s*(\d{1,2})\s*月(?:\s*(\d{1,2})\s*日)?|(20\d\d)-(\d{1,2})(?:-(\d{1,2}))?")


def _months(ym, cut):
    return (cut[0] - ym[0]) * 12 + (cut[1] - ym[1])


def _when(text):
    """读卡片的发生时间,取最晚的年月;只有年份按 12 月算(年度数据)。读不出返回 None。"""
    t = str(text or "")
    q = [(int(y), int(n) * 3) for y, n in QTR.findall(t)]
    m = [(int(y), int(mo) if mo else 12) for y, mo in YM.findall(t) if not mo or 1 <= int(mo) <= 12]
    xs = q + m
    return max(xs) if xs else None


def _note_rows(lines):
    """"数据时点说明"一节(标题含"数据时点说明",到下一个同级或更高标题为止)里的表格行。"""
    out, on, level = [], False, 0
    for l in lines:
        h = re.match(r"(#+)\s", l)
        if h and "数据时点说明" in l:
            on, level = True, len(h.group(1))
            continue
        if on and h and len(h.group(1)) <= level:
            on = False
        if on and l.startswith("|"):
            out.append(l)
    return out


def _report_cards(run):
    """报告引用的卡:合并结果(含核实、更新写回);没有时读 cards/*.jsonl。"""
    try:
        from . import cards as K
        return {c.get("id"): c for c in K.load_all(run)[0]}
    except Exception:
        out = {}
        for f in sorted((Path(run) / "cards").glob("*.jsonl")):
            for l in open(f):
                if l.strip():
                    c = json.loads(l)
                    out[c["id"]] = c
        return out


def timeliness(run, report, months=None, fx_days=None):
    """L11.17:运行模式的报告,引用的卡按发布频率判断是不是截止日时的最新一期(timeliness.assess:看卡的数据期、
    发布频率、最新一期核对;缺字段的旧卡按发生时间早于截止日 months 个月以上算,默认 framework"时效.缺字段时默认月数");
    不是最新一期、又没在所在行或"数据时点说明"表里用明确说法交代的(EXPLAIN),不放行;引了已被更新的旧卡同样要交代。
    汇率须取截止日前 fx_days 天以内的数。返回 {"未交代的旧数据": [...], "已交代的旧数据": n, "汇率": [...],
    "读不出时间的卡": [...], "缺时效字段的卡": n}。"""
    from datetime import date
    from . import timeliness as T
    run = Path(run)
    reg = json.loads((run / "registry.json").read_text())
    if reg.get("模式") != "运行":
        return {"说明": "不是运行模式,不查时效"}
    cf = T.conf()
    if months is not None:
        cf = {**cf, "缺字段时默认月数": months}
    fx_days = fx_days if fx_days is not None else cf.get("日更数据最多早于截止日天数", 7)
    cutoff = reg["截止日"]
    cy, cm, cd = (int(x) for x in cutoff.split("-"))
    cards = _report_cards(run)
    text = Path(report).read_text()
    lines = text.splitlines()
    note = "\n".join(_note_rows(lines))
    stale, ok, unread, nofield = [], 0, set(), set()
    for i, l in enumerate(lines):
        for cid in sorted(set(CARD_ID.findall(l))):
            c = cards.get(cid)
            if not c:
                continue
            a = T.assess(c, cutoff, cf)
            if a["状态"] == "读不出":
                unread.add(cid)
                continue
            if T.missing_fields(c):
                nofield.add(cid)
            if a["状态"] not in ("过时", "已被更新"):
                ok += a["状态"] == "已交代"
                continue
            if EXPLAIN.search(l) or (cid in note and any(cid in r and (EXPLAIN.search(r) or re.search(
                    r"发布节奏|停止|不再|只有第三方|不可达|尚未|最新", r)) for r in note.splitlines())):
                ok += 1
            else:
                stale.append({"行": i + 1, "卡": cid, "状态": a["状态"], "数据期": a.get("数据期止") or c.get("发生时间"),
                              "发布频率": a.get("发布频率") or "未写", "按发生时间": a.get("按发生时间"),
                              "理由": a.get("理由", ""), "原文": l.strip()[:80]})
    fx = []
    cut = date(cy, cm, cd)
    for i, l in enumerate(lines):
        if not FX.search(l):
            continue
        ds = []
        for g in DATE.findall(l):
            y, mo, d = (g[0], g[1], g[2]) if g[0] else (g[3], g[4], g[5])
            try:
                ds.append(date(int(y), int(mo), int(d) if d else 28))
            except ValueError:
                pass
        if not ds:
            fx.append({"行": i + 1, "问题": "汇率没写取数日期", "原文": l.strip()[:80]})
        elif (cut - max(ds)).days > fx_days or any(k in l for k in ("月均", "年均")):
            fx.append({"行": i + 1, "问题": f"汇率日期 {max(ds)} 距截止日超过 {fx_days} 天或用了月均/年均", "原文": l.strip()[:80]})
    return {"未交代的旧数据": stale, "已交代的旧数据": ok, "汇率": fx, "读不出时间的卡": sorted(unread),
            "缺时效字段的卡": len(nofield)}


def _long_limit(fw=None):
    """正文段落字数上限:config/framework.json "调度.报告段落字数上限"(L11.18;经验值 250 ≈ PDF 正文 6 行,用户可调)。"""
    try:
        if fw is None:
            fw = json.loads((Path(__file__).resolve().parent.parent / "config" / "framework.json").read_text())
        return int((fw.get("调度") or {}).get("报告段落字数上限", 250))
    except Exception:
        return 250


ENUM = re.compile(r"第[一二三四五六七八九十]\s*[,,、::是]|[①②③④⑤⑥⑦⑧⑨]|(?:^|[。;;\s])[1-9][)）](?!\d)|其[一二三四]\s*[,,::]|一方面|另一方面|前半(?:部分|段)|后半(?:部分|段)")
def layout(report, long=None):
    """L11.18:正文段落(不含表格、标题、图占位、代码块)超过 long 字,或一段里有 2 个以上并列论据标记,
    应拆成"加粗结论 + 分点论据"。返回问题列表。"""
    long = long or _long_limit()
    out, code, prev = [], False, ""
    for i, l in enumerate(Path(report).read_text().splitlines()):
        if l.startswith("```"):
            code = not code
        t = l.strip()
        last, prev = prev, t
        if not code and t.startswith("|") and last and not last.startswith("|"):
            # aiperson2026:表题行紧贴表格(中间没有空行)时,PDF / Word 把整张表当普通文字排出
            out.append({"行": i + 1, "问题": "表格前一行不是空行:表格会被当成普通文字,在表格前加一个空行", "原文": t[:60]})
            continue
        if code or not t or t.startswith(("|", "#", "CHART-PLACEHOLDER", ">", "<", "资料编号", "来源", "Source")):
            continue
        body = re.sub(r"\((?:[A-Z]{1,3}\d{0,4}-\d{2,4}|S-\d{3})(?:[、,,]\s*(?:[A-Z]{1,3}\d{0,4}-\d{2,4}|S-\d{3}))*\)", "", t)
        n_enum = len(ENUM.findall(body))
        if len(body) > long:
            out.append({"行": i + 1, "问题": f"段落 {len(body)} 字(上限 {long}):拆成结论 + 分点", "原文": t[:60]})
        elif n_enum >= 2:
            out.append({"行": i + 1, "问题": f"一段里 {n_enum} 条并列论据:改成分点或小标题", "原文": t[:60]})
    return out


def glossary_check(report, checklist=None):
    """L11.19:config/report_glossary.json 里"通用"与本行业的词,出现在正文的必须在名词解释表(或任一表格第一列)里有解释。"""
    g = json.loads((Path(__file__).resolve().parent.parent / "config" / "report_glossary.json").read_text())
    terms = list(g.get("通用", []))
    if checklist:
        terms += g.get(checklist, [])
    else:
        terms += [t for k, v in g.items() if k not in ("说明", "通用") for t in v]
    text = Path(report).read_text()
    defined = " ".join(r.split("|")[1] for r in text.splitlines() if r.startswith("|") and r.count("|") >= 3)
    body = "\n".join(r for r in text.splitlines() if not r.startswith("|"))
    return [t for t in dict.fromkeys(terms) if t in body and t not in defined]


def _glossary_terms(checklist=None):
    g = json.loads((Path(__file__).resolve().parent.parent / "config" / "report_glossary.json").read_text())
    if checklist:
        return list(g.get("通用", [])) + list(g.get(checklist, []))
    return [t for k, v in g.items() if k != "说明" for t in v]


def explained_terms(report):
    """报告里'名词解释'表(标题或加粗行写'名词解释',下面紧跟的表格)第一列的词。"""
    lines = Path(report).read_text().splitlines()
    out = []
    for i, l in enumerate(lines):
        s = l.strip()
        if "名词解释" not in s or len(s) > 40 or "见" in s or not re.match(r"(#+\s|\*\*|名词解释)", s):
            continue
        j, started = i + 1, False
        while j < len(lines):
            r = lines[j].strip()
            if r.startswith("|"):
                started = True
                cells = [c.strip() for c in r.strip("|").split("|")]
                if cells and cells[0] and not re.fullmatch(r":?-{2,}:?", cells[0]) and cells[0] not in ("名词", "词", "术语"):
                    out.append(cells[0])
            elif started or (r and not r.startswith(">")):
                break
            j += 1
    return list(dict.fromkeys(out))


def glossary_unlisted(report, checklist=None):
    """L11.19(附录 E 第 54 项):名词解释表里有、报告术语表(通用 + 本行业组)没有的词,提醒补进 config/report_glossary.json
    (下一份同行业报告据此检查)。名词解释里的词与报告术语表某词互相包含就算已收(如'把握(中 / 低)'与'把握')。只提醒,不拦。"""
    terms = _glossary_terms(checklist)
    out = []
    for t in explained_terms(report):
        bare = re.sub(r"[((][^))]*[))]", "", t).strip()
        if not any(g in t or (bare and bare in g) for g in terms):
            out.append(t)
    return out


DONE = re.compile(r"完成(收购|合并|并购)|已(完成)?(收购|合并|并购|上市)|(收购|合并|并购)已完成|正式上市|已在[^。;]{0,12}(交易|上市)")
TENTATIVE = re.compile(r"签约|签署(收购|合并)?协议|宣布|拟|预计|待(监管)?批准|尚待|有待|将于|计划|expected|pending|agreed to|to acquire|announce", re.I)
CARD_ID = re.compile(r"\b[A-Z]{1,3}\d*-\d{1,3}\b")


def deal_status(run, report):
    """L11.16:正文写"已完成收购 / 已上市"等,而所引卡片原文只说"签约 / 宣布 / 预计 / 待批准"的,列出来请撰稿人确认。"""
    cards = {c.get("id"): c for c in json.loads((run / "cards_all.json").read_text())} if (run / "cards_all.json").exists() else {}
    out = []
    for sent in re.split(r"[。;\n]", Path(report).read_text()):
        if not DONE.search(sent):
            continue
        for cid in CARD_ID.findall(sent):
            c = cards.get(cid)
            if not c:
                continue
            fact = f"{c.get('事实', '')} {c.get('备注', '')}"
            if TENTATIVE.search(fact) and not DONE.search(fact):
                out.append(f"{cid}:正文「{sent.strip()[:60]}」写成已完成,卡片原文是「{fact.strip()[:80]}」")
    return out


def _grams(s, n=4):
    """连续 n 个汉字的片段,用来在正文里认出形态(报告用描述性名称,不写 id)。"""
    out = set()
    for seg in re.findall(r"[一-鿿]+", str(s)):
        out |= {seg[i:i + n] for i in range(len(seg) - n + 1)}
    return out


def report_deduction(run):
    """报告所据版本:deduction_*_report.json 里最新的一份;没有返回 None。"""
    fs = sorted(Path(run).glob("deduction_*_report.json"), key=lambda p: p.stat().st_mtime)
    return json.loads(fs[-1].read_text()) if fs else None


def branch_wording(run, report, ded=None):
    """L11.14:两支窗口末概率相差不超过 0.1 的双分支,正文要写"两种走向各约一半"(两支都写)。
    按推演的分支概率(L9.23)找出这样的分支组,再看写了"各约一半"的段落里有没有认出这一组(id、前提 id,
    或与两支名称、前提原文共有至少 2 个四字片段)。返回问题列表。"""
    from .checks import branch_probs, premises
    ded = ded if ded is not None else report_deduction(run)
    if not ded:
        return []
    text = Path(report).read_text()
    paras = [p for p in re.split(r"\n\s*\n|\n(?=[-|#*])", text) if "各约一半" in p]
    ptext = {str(x.get("id")): str(x.get("前提", "")) for x in premises(ded)}
    out = []
    for key, rows in branch_probs(ded).items():
        ps = [p for _, _, p in rows]
        if len(rows) != 2 or None in ps or abs(ps[0] - ps[1]) > 0.1 + 1e-9:
            continue
        ids = [key] + [r[0] for r in rows if r[0]]
        g = set().union(*(_grams(r[1]) for r in rows)) | _grams(ptext.get(key, ""))
        hit = any(any(re.search(rf"(?<![A-Za-z0-9]){re.escape(i)}(?![0-9])", p) for i in ids) or len(_grams(p) & g) >= 2
                  for p in paras)
        if not hit:
            names = "' / '".join(str(r[1])[:24] for r in rows)
            out.append(f"{key} 两支概率 {ps[0]:.2f} / {ps[1]:.2f} 相差不超过 0.1:正文要写'两种走向各约一半'并两支都写"
                       f"('{names}')")
    return out


def _run_of(report):
    for d in Path(report).resolve().parents:
        if (d / "registry.json").exists():
            return d
    return None


def deliver(report):
    """出 PDF / Word 前的总检查。返回 {问题类: [...]},全空才放行。"""
    run = _run_of(report)
    r = {}
    if run:
        reg = json.loads((run / "registry.json").read_text())
        t = timeliness(run, report)
        r["时效:未交代的旧数据"] = t.get("未交代的旧数据", [])
        r["时效:汇率"] = t.get("汇率", [])
        r["术语未解释"] = glossary_check(report, reg.get("核对表"))
        r["双分支写法"] = branch_wording(run, report)
        r["提醒:交易状态"] = deal_status(run, report)  # 只提醒,不拦
        r["提醒:报告术语表未收"] = glossary_unlisted(report, reg.get("核对表"))  # L11.19:名词解释有、报告术语表没有;只提醒
    else:
        r["术语未解释"] = glossary_check(report)
    r["排版"] = layout(report) + [  # 拼装后的交付文件里不该再有未转换的图占位(aiperson2026 专题分稿漏转)
        {"行": i + 1, "问题": "图占位没有转换成配图(写成 [图 cNN:说明],由拼装程序转换)", "原文": l.strip()[:60]}
        for i, l in enumerate(Path(report).read_text().splitlines()) if re.match(r"\s*\[图 ", l)]
    from .terms import external_hits
    r["提醒:内部用语"] = external_hits(report)  # L11.7:流程用语不进正文,按附录 D 对外说法改;只提醒,不拦
    return r


def gate(report):
    """report_render / report_word 调用:不通过就停,打印问题;--不检查 只用于重排历史报告。"""
    if "--不检查" in sys.argv:
        print("警告:跳过交付检查(只允许用于重排历史报告)", file=sys.stderr)
        return
    r = deliver(report)
    for k in [k for k in r if k.startswith("提醒") and r[k]]:
        print(json.dumps({k: r.pop(k)}, ensure_ascii=False, indent=1), file=sys.stderr)
    bad = {k: v for k, v in r.items() if v and not k.startswith("提醒")}
    if bad:
        print(json.dumps(bad, ensure_ascii=False, indent=1), file=sys.stderr)
        raise SystemExit(f"交付检查没通过({', '.join(f'{k} {len(v)} 处' for k, v in bad.items())}):先改报告,"
                         f"再出 PDF / Word。单项查看:python3 -m tuiyan.report_check 交付 {report}")


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    if cmd == "ready":
        e = ready(args[0])
        print("可以派发第 10 步" if not e else "\n".join(e))
        sys.exit(1 if e else 0)
    if cmd == "compare":
        r = compare(Path(args[0]).read_text(), Path(args[1]).read_text())
        print(json.dumps(r, ensure_ascii=False, indent=1))
        sys.exit(1 if any(r.values()) else 0)
    if cmd in ("排版", "术语", "交付", "补报告术语表"):
        r = {"排版": lambda: layout(args[0]), "术语": lambda: glossary_check(args[0], args[1] if len(args) > 1 else None),
             "补报告术语表": lambda: glossary_unlisted(args[0], args[1] if len(args) > 1 else None),
             "交付": lambda: deliver(args[0])}[cmd]()
        print(json.dumps(r, ensure_ascii=False, indent=1))
        sys.exit(1 if (any(r.values()) if isinstance(r, dict) else r) else 0)
    if cmd == "时效":
        r = timeliness(args[0], args[1])
        print(json.dumps(r, ensure_ascii=False, indent=1))
        sys.exit(1 if r.get("未交代的旧数据") or r.get("汇率") else 0)


def xml2md(xml):
    """Claude Docs 读出的 XML(read 无 payload 的结果)转成 markdown,供 compare 用;图表写成 [图 node/<id>:说明]。"""
    import html as H
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml)

    def inline(e):
        s = ""
        for c in e.iter():
            if c.tag == "text":
                s += c.text or ""
                for k in c:
                    t = "".join(k.itertext())
                    s += f"**{t}**" if k.tag == "bold" and t.strip() else t
                    s += k.tail or ""
            elif c.tag == "date":
                s += c.get("value", "")
            elif c.tag == "mention":
                s += "@" + c.get("name", "")
        return s

    out = []

    def block(e, depth=0, num=None):
        t = e.tag
        if t == "paragraph":
            h = e.get("heading")
            out.append(("#" * int(h) + " " if h else "") + inline(e))
        elif t == "codeBlock":
            out.append("```" + e.get("language", "") + "\n" + "".join(e.itertext()) + "\n```")
        elif t == "embed":
            out.append(f"[图 {e.get('ref')}:{e.get('caption', '')}]")
        elif t == "list":
            for i, li in enumerate(e, 1):
                mark = f"{i}." if e.get("kind") == "ordered" else "-"
                for j, b in enumerate(li):
                    if b.tag == "paragraph":
                        out.append("  " * depth + (mark + " " if j == 0 else "  ") + inline(b))
                    else:
                        block(b, depth + 1)
        elif t == "table":
            rows = [[" ".join(inline(p) for p in cell) for cell in row] for row in e]
            for i, r in enumerate(rows):
                out.append("| " + " | ".join(r) + " |")
                if i == 0:
                    out.append("|" + " --- |" * len(r))
        out.append("")

    for e in root:
        block(e)
    return H.unescape("\n".join(out)).replace("****", "")  # 相邻粗体段合并


if __name__ == "__main__" and sys.argv[1] == "xml2md":
    src = Path(sys.argv[2]).read_text().splitlines()[0]
    x = json.loads(src)["data"]["xml"] if src.startswith("{") else src
    Path(sys.argv[3]).write_text(xml2md(x))
    print(sys.argv[3])
