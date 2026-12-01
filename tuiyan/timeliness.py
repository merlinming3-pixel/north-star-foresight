"""时效(v3 L4.19、L11.17):按发布频率判断卡上的数字是不是截止日时的最新一期;汇总"需协助数据清单"。

卡层(带数值、不是事件的卡)三个字段:
- 数据期:数字所指的那一期(2026-09、2026Q2、2026H1、2025);
- 发布频率:日 / 周 / 月 / 季 / 半年 / 年 / 多年 / 一次性(法规签署、融资、并购公告、产品发布等事件写"一次性",
  只要发生时间,永不算过时);不定期披露的经营数字(用户数、机器人数量等)按"年"写;
- 最新一期核对:在哪里、哪天查的,最新一期是哪一期("BLS 官网 2026-11-07 查:最新为 2026-10";或"最新一期即此")。

判断(framework"时效"):数据期结束月早于"截止日 − 发布时滞月[发布频率]"的算过时;日更数据另按天数
("日更数据最多早于截止日天数")。最新一期核对自己写了更新的一期(比数据期晚)的,也算过时(历史对照除外);
写了"最新一期即此""尚未发布""停止发布"等明确说法、或写的最新一期就是数据期的,算已交代。
缺"数据期""发布频率"的旧卡按发生时间、"缺字段时默认月数"判断,只报告不拦。回测与灰色区同样以截止日为准。

  python3 -m tuiyan.timeliness 卡 runs/<名>            # 列出过时、缺字段的卡
  python3 -m tuiyan.timeliness 需协助 runs/<名>        # 汇总各检索 / 核实 / 更新报告的"需协助",写清单
  python3 -m tuiyan.timeliness 诊断 runs/<名> 报告.md  # 只读:报告引用的旧数据分类,写 checks/stale_data_report.json、过时数据清单.md
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

from .common import framework, load_json, save_json

FREQS = ("日", "周", "月", "季", "半年", "年", "多年", "一次性")
DEFAULT = {"发布时滞月": {"日": 0, "周": 1, "月": 2, "季": 4, "半年": 7, "年": 15, "多年": 36},
           "日更数据最多早于截止日天数": 7, "年度版次最多早于截止日月数": 12, "缺字段时默认月数": 12, "更新每轮最多卡数": 60, "更新每份最多卡数": 10}
TIME_FIELDS = ("数据期", "发布频率", "最新一期核对")
_ALIAS = [(re.compile(r"一次性|事件|单次|不重复"), "一次性"), (re.compile(r"半年"), "半年"),
          (re.compile(r"多年|[二三四五两]年一|普查|每\s*[2-9]\s*年"), "多年"), (re.compile(r"日|实时|每天|交易日"), "日"),
          (re.compile(r"周"), "周"), (re.compile(r"季"), "季"), (re.compile(r"月"), "月"),
          (re.compile(r"年|不定期"), "年")]
# 最新一期核对 / 备注里的明确交代(不认"此前""曾""历史"这类泛词)
CONVINCING = re.compile(r"最新一期即此|即(?:为)?最新一期|最新(?:一期)?即(?:此|本期)|尚未(?:公布|发布)|"
                        r"停止(?:单独)?(?:发布|披露|更新)|不再(?:单独)?(?:公布|披露|发布|更新)|停更|"
                        r"只有第三方(?:测算|估算|估计)|不可达|(?:未能|无法)(?:核实|确认|取得)")  # L4.19 列的明确说法
HISTORY = re.compile(r"历史对照")
EDITION = re.compile(r"版|edition", re.I)
# 最新一期核对里提到的发布、提交、查询日期与报告版次名,不是数据期(附录 E 第 78 项)
_D = r"(?:20\d\d|19\d\d)\s*[-/.年]\s*\d{1,2}(?:\s*[-/.月]\s*\d{1,2}\s*日?)?"
_ACT = r"(?:发布|公布|提交|披露|更新|上线|查询?|核对|检索|访问|released|published|filed|accessed)"
NOT_PERIOD_DATES = re.compile(rf"(?:于\s*)?{_D}\s*{_ACT}|{_ACT}(?:于|日期|时间)?\s*[::]?\s*{_D}", re.I)
NOT_PERIOD = re.compile(rf"{NOT_PERIOD_DATES.pattern}|(?:20\d\d|19\d\d)\s*年?\s*版", re.I)
LATEST = re.compile(r"最新(?:一期|公布|发布|可得|的一期)?\s*(?:为|是|:|:)\s*([^,,;;。)()]{2,30})")


def conf():
    c = dict(DEFAULT)
    c.update(framework().get("时效") or {})
    return c


def _idx(y, m):
    return int(y) * 12 + int(m) - 1


def parse_period(s):
    """数据期或发生时间 → {"起": 月序, "止": 月序, "日": date 或 None, "文字": 原文};认不出返回 None。
    认:2026-09-15、2026年9月15日、2026-09、2026年9月、2026Q2、2026 年第二季度、2026H1、2026 上半年、FY2025、2025、
    2024–2025(取较晚一段)。有多个时取结束最晚的一个。"""
    t = str(s or "")
    if not t.strip():
        return None
    out = []
    t = re.sub(r"(?<![A-Za-z])[Qq]([1-4])\s*(?:of\s*)?(20\d\d)(?!\d)", r"\2Q\1", t)        # "Q2 2026" → "2026Q2"
    t = re.sub(r"(?<![A-Za-z])[Hh]([12])\s*(20\d\d)(?!\d)", r"\2H\1", t)                  # "H1 2026" → "2026H1"
    for m in re.finditer(r"(20\d\d|19\d\d)\s*[-/.年]\s*(\d{1,2})\s*月?\s*[–—~～至到-]\s*(\d{1,2})\s*月", t):  # 2026年1–9月:取止月
        a, b = int(m[2]), int(m[3])
        if 1 <= a <= b <= 12:
            out.append((_idx(m[1], a), _idx(m[1], b), None))
    t = re.sub(r"(20\d\d|19\d\d)\s*[-/.年]\s*(\d{1,2})\s*月?\s*[–—~～至到-]\s*(\d{1,2})\s*月", " ", t)
    for m in re.finditer(r"(20\d\d|19\d\d)\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})(?!\d)", t):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
        if 1 <= mo <= 12 and 1 <= d <= 31:
            try:
                out.append((_idx(y, mo), _idx(y, mo), date(y, mo, d)))
            except ValueError:
                pass
    t2 = re.sub(r"(20\d\d|19\d\d)\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})(?!\d)日?", " ", t)
    for m in re.finditer(r"(20\d\d|19\d\d)\s*(?:[Qq]|年?\s*第)\s*([1-4一二三四])\s*(?:季度?)?", t2):
        n = ("1234".find(m[2]) + 1) or ("一二三四".find(m[2]) + 1)
        out.append((_idx(m[1], n * 3 - 2), _idx(m[1], n * 3), None))
    t2 = re.sub(r"(20\d\d|19\d\d)\s*(?:[Qq]|年?\s*第)\s*([1-4一二三四])\s*(?:季度?)?", " ", t2)
    for m in re.finditer(r"(20\d\d|19\d\d)\s*(?:年\s*)?(?:([Hh])\s*([12])|([上下])\s*半年)", t2):
        h = int(m[3]) if m[2] else (1 if m[4] == "上" else 2)
        out.append((_idx(m[1], h * 6 - 5), _idx(m[1], h * 6), None))
    t2 = re.sub(r"(20\d\d|19\d\d)\s*(?:年\s*)?(?:[Hh]\s*[12]|[上下]\s*半年)", " ", t2)
    for m in re.finditer(r"(20\d\d|19\d\d)\s*[-/.年]\s*(\d{1,2})(?!\d)", t2):
        mo = int(m[2])
        if 1 <= mo <= 12:
            out.append((_idx(m[1], mo), _idx(m[1], mo), None))
    t2 = re.sub(r"(20\d\d|19\d\d)\s*[-/.年]\s*(\d{1,2})(?!\d)", " ", t2)
    for m in re.finditer(r"(?<!\d)(20\d\d|19\d\d)(?!\d)", t2):
        out.append((_idx(m[1], 1), _idx(m[1], 12), None))
    if not out:
        return None
    a, b, d = max(out, key=lambda x: (x[1], x[2] or date.min))
    return {"起": a, "止": b, "日": d, "文字": t.strip()}


def _show(i):
    return f"{i // 12}-{i % 12 + 1:02d}"


def freq_of(c):
    """卡的发布频率(规范名);没写或认不出返回 None。"""
    v = str(c.get("发布频率") or "").strip()
    if not v:
        return None
    if v in FREQS:
        return v
    for rx, name in _ALIAS:
        if rx.search(v):
            return name
    return None


def numeric(c):
    v = c.get("数值")
    return not (v is None or str(v).strip().lower() in ("", "null", "none", "无", "[]"))


def is_event(c):
    """事件卡(法规签署、融资、并购公告、产品发布):发布频率"一次性";没写频率的官方文件也按事件算。"""
    f = freq_of(c)
    return f == "一次性" or (f is None and c.get("来源类型") == "官方文件")


def missing_fields(c):
    """带数值、不是事件的卡缺的时效字段(L4.2、L4.19);事件卡只要发生时间。"""
    if not numeric(c) or is_event(c):
        return []
    miss = [k for k in TIME_FIELDS if not str(c.get(k) or "").strip()]
    if "发布频率" not in miss and freq_of(c) is None:
        miss.append("发布频率(只能写 " + " / ".join(FREQS) + ")")
    return miss


def claimed_latest(text, edition=False):
    """最新一期核对里写的"最新为 X"→ X 的期(parse_period 结果);没写返回 None。
    发布、提交、查询日期不算数据期;版次名("2026 年版")只在卡的数据期也写版次时才拿来比(版次与版次比)。"""
    for m in LATEST.finditer((NOT_PERIOD_DATES if edition else NOT_PERIOD).sub(" ", str(text or ""))):
        if re.search(r"预测|预计|展望|forecast|projection", m.group(1), re.I):  # 预测值不是更新的一期
            continue
        p = parse_period(m.group(1))
        if p:
            return p
    return None


def _cut(cutoff):
    p = parse_period(cutoff)
    return p["止"], p["日"]


def assess(c, cutoff, cf=None):
    """一张卡的时效判断。返回 {"状态", "数据期", "发布频率", "按发生时间", "早于截止日(月)", "允许(月)", "理由"}。
    状态:不适用(没有数值)/ 事件 / 读不出 / 最新 / 已交代(不是最新一期,但写了明确交代)/ 过时 / 已被更新。"""
    cf = cf or conf()
    out = {"id": c.get("id"), "发布频率": freq_of(c), "数据期": c.get("数据期") or "", "按发生时间": False}
    if not numeric(c):
        return {**out, "状态": "不适用"}
    if c.get("被更新"):
        return {**out, "状态": "已被更新", "理由": f"已被 {c['被更新']} 更新"}
    if is_event(c):
        return {**out, "状态": "事件"}
    per = parse_period(c.get("数据期"))
    if per is None:
        per = parse_period(c.get("发生时间"))
        out["按发生时间"] = True
    if per is None:
        return {**out, "状态": "读不出"}
    cm, cday = _cut(cutoff)
    freq = out["发布频率"]
    lag = cf["发布时滞月"].get(freq) if freq and not out["按发生时间"] else None
    if lag is None:
        lag = cf["缺字段时默认月数"] if out["按发生时间"] or not freq else cf["发布时滞月"].get("年", 15)
    age = cm - per["止"]
    out.update({"早于截止日(月)": age, "允许(月)": lag, "数据期止": _show(per["止"])})
    text = f"{c.get('最新一期核对') or ''};{c.get('备注') or ''}"
    stale, why = age > lag, f"数据期止于 {_show(per['止'])},早于截止日 {age} 个月,{freq or '未写频率'}数据允许 {lag} 个月"
    if freq == "日" and per["日"] and cday and not out["按发生时间"]:
        days = (cday - per["日"]).days
        stale = days > cf["日更数据最多早于截止日天数"]
        why = f"日更数据取的是 {per['日']},早于截止日 {days} 天(允许 {cf['日更数据最多早于截止日天数']} 天)"
    pub = parse_period(c.get("发布日期"))
    if freq == "年" and EDITION.search(str(c.get("数据期") or "")) and pub and not out["按发生时间"]:
        # 年度报告、年度调查按版次:上一版发布超过 12 个月,当年版应已发布
        lim = cf.get("年度版次最多早于截止日月数", 12)
        stale = cm - pub["止"] > lim
        why = f"年度版次({c.get('数据期')}){_show(pub['止'])} 发布,早于截止日 {cm - pub['止']} 个月,超过 {lim} 个月当年版应已发布"
    ed = bool(EDITION.search(str(c.get("数据期") or "")))
    new = claimed_latest(c.get("最新一期核对"), ed) or claimed_latest(c.get("备注"), ed)
    if new and new["起"] > per["止"]:  # 写的最新一期整段晚于数据期(同一期里的某月不算)
        stale, why = True, f"最新一期核对写了更新的一期({new['文字'][:20]}),卡仍用 {_show(per['止'])}"
        if HISTORY.search(text):
            return {**out, "状态": "已交代", "理由": "作历史对照用:" + why}
        return {**out, "状态": "过时", "理由": why}
    if not stale:
        return {**out, "状态": "最新"}
    if CONVINCING.search(text) or HISTORY.search(text) or (new and new["起"] <= per["止"] <= new["止"]):
        return {**out, "状态": "已交代", "理由": why}
    return {**out, "状态": "过时", "理由": why}


def stale(c, cutoff, cf=None):
    """过时(含已被更新)返回 assess 结果,否则 None。"""
    a = assess(c, cutoff, cf)
    return a if a["状态"] in ("过时", "已被更新") else None


ANNUAL_AVG = re.compile(r"年均|年平均|全年平均|annual average", re.I)
ONLY_ANNUAL = re.compile(r"只有年度|仅有年度|只有年数据|没有(?:月度|季度|更高频)")


def higher_freq_hint(c):
    """L4.19:同一指标有更高频率时用高频的。官方统计的年度平均数,提醒查有没有月度或季度序列(只提醒)。"""
    return bool(numeric(c) and freq_of(c) in ("年", None) and ANNUAL_AVG.search(f"{c.get('事实', '')}{c.get('数据期', '')}")
                and c.get("来源类型") in ("官方统计", None, "")
                and not ONLY_ANNUAL.search(str(c.get("最新一期核对") or "")))  # 已写明只有年度数的不再提醒


def card_problems(cs, cutoff):
    """检索 / 核实 / 更新任务交回时(运行模式)要打回的时效问题:带数值的非事件卡缺三个字段;过时又没有明确交代。"""
    p = []
    miss = {c.get("id"): missing_fields(c) for c in cs if missing_fields(c)}
    if miss:
        p.append(f"{len(miss)} 张带数值的卡缺时效字段(数据期、发布频率、最新一期核对;事件卡发布频率写'一次性'):"
                 f"{list(miss.items())[:5]};照卡片格式补上——先确认发布节奏,查截止日前已公布的最新一期")
    old = [(c.get("id"), a["理由"]) for c in cs if not missing_fields(c) and (a := stale(c, cutoff))]
    if old:
        p.append(f"{len(old)} 张卡不是最新一期又没有明确交代:{old[:4]};有更新的一期就改用最新一期重写这张卡;"
                 f"确实没有的,'最新一期核对'写明在哪里、哪天查的、最新一期是哪一期(就是这一期写'最新一期即此',"
                 f"还没发布写'尚未发布');只作历史对照的写'历史对照'")
    hint = [c.get("id") for c in cs if higher_freq_hint(c)]
    if hint:
        p.append(f"这些卡用了年度平均,同一指标有月度或季度序列的应改用最新一期的高频数(L4.19):{hint[:5]};"
                 f"确实只有年度数的在'最新一期核对'里写明")
    return p


# ---------------------------------------------------------------- 旧卡推断(诊断用,启发式)

REG_WORDS = re.compile(r"法规|新规|规则|条例|行政令|法案|立法|生效|最终规则|规定")
EVENT_WORDS = re.compile(r"签署|签字|颁布|生效|推出|上线|收购|并购|合并|融资|完成.{0,6}轮|IPO|裁员|起诉|判决|"
                         r"成立|关闭|任命|批准|立法|行政令|法案|提出|acquir|launch|sign", re.I)  # "发布""宣布"只说明怎么公开,不算事件
SURVEY_WORDS = re.compile(r"调查|受访|survey|%|％|占比|比例|份额|渗透|使用率|装机|出货|销量|就业|人数", re.I)
STAT_WORDS = re.compile(r"占|比例|%|％|规模|收入|营收|用户|人数|增长|同比|下降|上升|平均|中位|渗透|份额|调查|受访|数量|台|万|亿|"
                        r"billion|million|percent", re.I)
FREQ_GUESS = [(re.compile(r"月度|每月|月均|monthly|CPS|JOLTS|非农|CES|就业形势|Employment Situation|CPI|PCE", re.I), "月"),
              (re.compile(r"季度|[Qq][1-4]|第.季度|quarter", re.I), "季"),
              (re.compile(r"半年度|半年报|中期报告|interim", re.I), "半年"),
              (re.compile(r"(?<!人口)普查(?!局)|economic census|每[两三五]年", re.I), "多年")]


def infer(c):
    """缺字段的旧卡:按事实、来源、发生时间推断发布频率与类型(启发式,诊断用,不写回卡片)。"""
    if not numeric(c):
        return {"类型": "不适用"}
    if freq_of(c):
        return {"类型": "事件" if is_event(c) else "数据", "发布频率": freq_of(c), "推断": False}
    text = f"{c.get('事实', '')} {c.get('来源名称', '')} {c.get('备注', '')}"
    fact = str(c.get("事实", ""))
    if c.get("来源类型") == "官方文件" or ((REG_WORDS.search(fact) or EVENT_WORDS.search(fact)) and not SURVEY_WORDS.search(fact)):
        return {"类型": "事件", "发布频率": "一次性", "推断": True}
    for rx, f in FREQ_GUESS:
        if rx.search(text):
            return {"类型": "数据", "发布频率": f, "推断": True}
    ed = bool(re.search(r"调查|survey|报告|report|白皮书|指数|index", fact, re.I))
    return {"类型": "数据", "发布频率": "年", "推断": True, "版次": ed}


def assess_inferred(c, cutoff, cf=None):
    """旧卡按推断的发布频率判断(诊断用)。"""
    inf = infer(c)
    if inf["类型"] == "不适用":
        return {"状态": "不适用", **inf}
    if not inf.get("推断"):
        return {**assess(c, cutoff, cf), **inf}
    if inf["类型"] == "事件":
        return {"状态": "事件", **inf}
    per = c.get("数据期") or c.get("发生时间")
    if inf.get("版次"):  # 年度报告、年度调查:按版次与发布日期算
        y = parse_period(per)
        per = f"{y['止'] // 12} 年版" if y else per
    fake = dict(c, 发布频率=inf["发布频率"], 数据期=per)
    return {**assess(fake, cutoff, cf), **inf, "数据期(推断)": fake["数据期"]}


# ---------------------------------------------------------------- 需协助数据清单(L4.26:不绕过,请用户协助)

ASSIST_KEYS = ("来源", "网址", "为什么需要", "格子或卡", "阻碍", "建议")


def collect_assist(run):
    """汇总 reports/*.json 的"需协助"(检索、核实、更新任务写的):取证阶梯走完仍取不到、需要用户协助的最新数据源
    (需要密钥、付费报告、登录、网站屏蔽程序)。写 checks/assist_list.json 和 需协助数据清单.md,返回条数。"""
    run = Path(run)
    rows, seen = [], {}
    for f in sorted((run / "reports").glob("*.json")) if (run / "reports").exists() else []:
        rep = load_json(f, {}) or {}
        items = rep.get("需协助") if isinstance(rep, dict) else None
        for x in items or []:
            if isinstance(x, str):
                x = {"来源": x}
            if not isinstance(x, dict):
                continue
            row = {k: str(x.get(k) or "").strip() for k in ASSIST_KEYS}
            key = (row["来源"] or row["网址"], row["阻碍"])
            if key in seen:
                r = seen[key]
                r["任务"].append(f.stem)
                if row["格子或卡"] and row["格子或卡"] not in r["格子或卡"]:
                    r["格子或卡"] = f"{r['格子或卡']};{row['格子或卡']}".strip(";")
                continue
            row["任务"] = [f.stem]
            seen[key] = row
            rows.append(row)
    save_json(run / "checks" / "assist_list.json", {"说明": "取证阶梯走完仍取不到、需要用户协助的数据源(L4.19、L4.26):"
                                                        "不绕过登录、付费墙或屏蔽,请用户提供密钥、文件或账号", "条数": len(rows),
                                                "清单": rows})
    lines = ["# 需协助数据清单", "",
             "程序汇总各检索、核实、更新任务报告里的\"需协助\":这些最新数据按取证阶梯(L4.25)取不到,需要你协助"
             "(提供接口密钥、付费报告文件、账号,或确认可用的其他官方入口)。程序不绕过登录、付费墙或屏蔽(L4.26)。"
             "接口密钥请用环境密钥功能提供,不要贴在对话里。", ""]
    if rows:
        lines += ["| # | 数据源 | 为什么需要 | 用在哪(格子或卡) | 卡在哪 | 你可以怎么帮 | 任务 |", "|---|---|---|---|---|---|---|"]
        for i, r in enumerate(rows, 1):
            src = r["来源"] + (f"({r['网址']})" if r["网址"] else "")
            cells = [src, r["为什么需要"], r["格子或卡"], r["阻碍"], r["建议"], "、".join(r["任务"])]
            lines.append(f"| {i} | " + " | ".join(x.replace("|", "/") for x in cells) + " |")
    else:
        lines.append("目前没有需要协助的数据源。")
    (run / "需协助数据清单.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(rows)


def assist_problems(rep):
    """报告里"需协助"每条要写来源、阻碍、建议(校验用)。"""
    items = (rep or {}).get("需协助") if isinstance(rep, dict) else None
    if items is None:
        return []
    if not isinstance(items, list):
        return ["'需协助'应是数组(没有写 [])"]
    bad = [i for i, x in enumerate(items) if not (isinstance(x, dict) and (x.get("来源") or x.get("网址"))
                                                    and x.get("阻碍") and x.get("建议"))]
    return [f"'需协助'第 {bad[:5]} 条缺来源(或网址)、阻碍或建议"] if bad else []


# ---------------------------------------------------------------- 报告诊断(只读,写 checks/stale_data_report.json 与 过时数据清单.md)

def diagnose(run, report):
    """对一份报告引用的带数值卡做时效诊断(只读;旧卡缺字段时按启发式推断发布频率与类型):
    范围 = 发生时间早于截止日所在年份的卡 + 新报告时效检查拦下的卡。分四类:可能是最新一期 / 事件 / 确属过时 / 未知。"""
    from . import report_check as R
    run = Path(run)
    reg = load_json(run / "registry.json", {}) or {}
    cutoff = reg["截止日"]
    cy = int(cutoff[:4])
    from . import cards as K
    cmap = {c.get("id"): c for c in K.load_all(run)[0]}
    lines = Path(report).read_text(encoding="utf-8").splitlines()
    heads, where = [], {}
    for l in lines:
        h = re.match(r"(#+)\s+(.*)", l)
        if h:
            heads = heads[:len(h.group(1)) - 1] + [h.group(2).strip()]
            continue
        for cid in set(R.CARD_ID.findall(l)):
            sec = " › ".join(x for x in heads[1:3] if x) or "(文首)"  # 不带一级标题(报告名)
            where.setdefault(cid, [])
            if sec not in where[cid]:
                where[cid].append(sec)
    chk = R.timeliness(run, report) if reg.get("模式") == "运行" else {"未交代的旧数据": []}
    flagged = {x["卡"] for x in chk.get("未交代的旧数据", [])}
    rows = []
    for cid, secs in where.items():
        c = cmap.get(cid)
        if not c or not numeric(c):
            continue
        per = parse_period(c.get("数据期")) or parse_period(c.get("发生时间"))
        early = per is not None and per["止"] // 12 < cy
        if not (early or cid in flagged or per is None):
            continue
        a = assess_inferred(c, cutoff)
        hint = higher_freq_hint(c)
        if a["状态"] == "事件":
            cat = "事件"
        elif a["状态"] in ("过时", "已被更新") or hint:
            cat = "确属过时"
        elif a["状态"] in ("最新", "已交代"):
            cat = "可能是最新一期"
            if a["状态"] == "已交代":
                a["理由"] = f"卡上自称最新一期或已交代原因,但按规则:{a.get('理由', '')};建议更新任务核对"
        else:
            cat = "未知"
        rows.append({"卡": cid, "数字": f"{str(c.get('事实', ''))[:70]}(数值:{c.get('数值')})",
                     "数据期": c.get("数据期") or f"{c.get('发生时间')}(按发生时间推断)",
                     "发布频率": a.get("发布频率") or "未知", "频率是推断": bool(a.get("推断", True)),
                     "分类": cat, "依据": ("同一指标疑有更高频率(年度平均);" if hint else "") + (a.get("理由") or a["状态"]),
                     "卡上原有时效说明": str(c.get("最新一期核对") or "") or "".join(re.findall(r"时效[::][^;;]*", str(c.get("备注") or ""))),
                     "新检查拦下": cid in flagged, "引用位置": secs, "来源": c.get("来源名称")})
    order = {"确属过时": 0, "未知": 1, "可能是最新一期": 2, "事件": 3}
    rows.sort(key=lambda r: (order[r["分类"]], r["卡"]))
    cnt = {k: sum(r["分类"] == k for r in rows) for k in order}
    out = {"说明": "只读诊断(L4.19、L11.17)。旧卡没有数据期、发布频率字段,频率与类型按事实、来源名称、备注里的关键词启发式推断"
                   "(月度 / 季度 / 半年 / 普查词;法规、融资、并购等事件词;其余按年度),可能有误,复核时以原文为准。"
                   "'新检查拦下'是 report_check 时效按缺字段规则(发生时间早于截止日 12 个月以上且没有明确交代)的结果。",
           "报告": str(report), "截止日": cutoff, "范围": f"报告引用的带数值卡中,数据期早于 {cy} 年或被新检查拦下的",
           "分类计数": cnt, "新检查拦下的卡数": len(flagged), "卡": rows}
    save_json(run / "checks" / "stale_data_report.json", out)
    md = [f"# 过时数据清单({run.name})", "",
          f"报告 `{Path(report).name}`,截止日 {cutoff}。范围:报告引用的带数值卡里,数据期早于 {cy} 年、或被新的时效检查拦下的,共 {len(rows)} 张。",
          "", "**分类**:" + ",".join(f"{k} {v} 张" for k, v in cnt.items()) + f";新检查(缺字段时按 12 个月)拦下 {len(flagged)} 张。", "",
          "**注意**:这些是旧卡,没有\"数据期\"\"发布频率\"字段;频率和类型是按事实、来源名称和备注里的关键词推断的(启发式,"
          "可能有误)。\"确属过时\"按推断频率算已有更新一期应已发布(或卡上自己写了有更新一期、或用了年度平均而有高频序列);"
          "\"可能是最新一期\"按推断频率仍在允许期内,仍建议由更新数据任务核对。", "",
          "| 分类 | 卡 | 数字 | 数据期 | 频率(推断) | 依据 | 新检查拦下 | 引用位置 |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        cell = lambda x: str(x).replace("|", "/").replace("\n", " ")
        md.append("| " + " | ".join(cell(x) for x in (
            r["分类"], r["卡"], r["数字"], r["数据期"], r["发布频率"] + ("(推断)" if r["频率是推断"] else ""),
            r["依据"][:80], "是" if r["新检查拦下"] else "否", ";".join(r["引用位置"][:3]) + (" 等" if len(r["引用位置"]) > 3 else ""))) + " |")
    md += ["", "处理建议:\"确属过时\"与\"未知\"的卡用 `python3 -m tuiyan.orchestrate supplement runs/" + run.name +
           " --更新` 派更新数据任务(优先报告所据版本的主依据),新卡接替后由补查后修订与撰稿同步改报告;"
           "确实没有更新一期的,在正文或\"数据时点说明\"里用明确说法交代(最新一期即此 / 尚未发布 / 已停止发布 / 历史对照)。"]
    (run / "checks" / "过时数据清单.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return out


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    if len(a) < 2 or a[0] not in ("卡", "需协助", "诊断"):
        raise SystemExit(__doc__)
    run = Path(a[1])
    if a[0] == "诊断":
        out = diagnose(run, a[2])
        print(json.dumps({"分类计数": out["分类计数"], "新检查拦下的卡数": out["新检查拦下的卡数"]}, ensure_ascii=False))
        return
    if a[0] == "需协助":
        print(f"需协助 {collect_assist(run)} 条,见 {run / '需协助数据清单.md'}")
        return
    from . import cards as K
    reg = load_json(run / "registry.json", {})
    cs = K.load_all(run)[0]
    out = {"过时": [], "缺字段": 0}
    for c in cs:
        s = stale(c, reg["截止日"])
        if s:
            out["过时"].append(s)
        out["缺字段"] += bool(missing_fields(c))
    print(json.dumps({"过时数": len(out["过时"]), "缺字段卡数": out["缺字段"], "过时": out["过时"][:50]},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
