"""把反方意见机械地落到推演上,得到"反方后版本";并把各版本导出成盲评用的统一答案格式。

规则(只降级,不删除):
- 降可信度:每个时段的可信度降一档(高→中→低,低不变);L10.5:只有写了"降级依据"(反面卡或违反的规则)才执行。
  标了"违规 / 新证据"却没写降级依据(或只写"证据不够多")的降级类建议不执行,记进"无依据未执行"并列显示。
- 改为不确定 / 改为先热后冷:改成败,原成败记在"原成败"。
- 改起量年份(L10.9):按反方给的"建议起量年份"(须有卡)改写预计起量,原值记在"原预计起量";
  不删年份,以证据为准。旧记录里的"删起量年份"仍按清空处理。
- 收窄:形态保留,"转入观察名单的部分"进观察名单。
- 观察名单(L10.12、L9.29):推演原有 → 收窄转入 → 反方新增,去重;不按先后截断,超过 10 条时
  记"观察名单待取舍"并进"反方待补写",由推演者在修订里合并或取舍。
- 补反面情景:把建议理由追加到"不确定性"。
- 遗漏的形态:按反方建议的成败和可信度补进来,标"来源:反方"。
- 判断类意见(L10.4)不改结论,列进"反方待补查";L10.10:这些意见补查后由推演者重判(revised=True 时
  推演文件已是修订版,判断类意见不再重复处理)。
"""
import copy
import json
import re

from .common import load_json, save_json

DOWN = {"高": "中", "中": "低", "低": "低"}


def _down(conf):
    if isinstance(conf, dict):
        return {k: DOWN.get(v, v) for k, v in conf.items()}
    if isinstance(conf, str):
        return DOWN.get(conf, conf)
    return conf


NEED = {"转移测算": ("转移测算",), "演进推演": ("演进推演", "演进")}
# 附录 E 第 48 项:反方意见的结构化字段"要求补写的内容"里能对上形态字段的,按字段有没有判断;对不上字段的(自由文字),
# 修订记录里点到该形态才算处理过
FIELDS = {"转移测算": ("转移测算",), "演进推演": ("演进推演", "演进"), "演进": ("演进",), "起量指标": ("起量指标",),
          "算式": ("算式",), "潜在规模": ("潜在规模",), "主依据卡片": ("主依据卡片",), "依赖共同前提": ("依赖共同前提", "依赖前提"),
          "分年份概率": ("分年份概率",), "成败说明": ("成败说明",), "证伪条件": ("证伪条件",), "可观察信号": ("可观察信号",)}


def _asked(c):
    """反方意见里结构化的"要求补写的内容":[(名称, 说明)];没写这个字段返回 None(旧反方意见,按关键词识别)。"""
    raw = c.get("要求补写的内容")
    if raw is None:
        return None
    raw = raw if isinstance(raw, list) else [raw] if raw else []
    out = []
    for x in raw:
        if isinstance(x, dict):
            out.append((str(x.get("内容") or x.get("字段") or x.get("名称") or "").strip(), str(x.get("说明") or "")))
        elif str(x).strip():
            out.append((str(x).strip(), ""))
    return [x for x in out if x[0]]


def _field_of(name):
    for k, fields in FIELDS.items():
        if name == k or name.startswith(k) or name in fields:
            return fields
    return None


def _revised(done, target):
    return target.split("–")[0].split("-")[0] in done


def _rec_target(r):
    """修订记录点到的对象;键名认"形态""形态 id""形态id""id""对象"(aiperson2026 修订记录写成"形态 id")。"""
    return r.get("形态") or r.get("形态 id") or r.get("形态id") or r.get("id") or r.get("对象") or ""


def verdict_gaps(ded, critique):
    """L10.11:判断类意见走补查后由推演者在修订里逐条裁决;违规与新证据类由反方后版本落实(content_todo 查补写)。
    这里查判断类意见——逐个形态的、对核心判断的、对共同前提的——在"修订记录"里有没有点到(aiperson2026 漏答 11 条)。
    返回没点到的对象列表。"""
    recs = [r for r in ded.get("修订记录") or [] if isinstance(r, dict)]
    named = {str(_rec_target(r)).strip() for r in recs}
    text = json.dumps(recs, ensure_ascii=False)
    out = []
    for c in critique.get("逐个形态", []):
        fid = str(c.get("id") or "").strip()
        if fid and (c.get("意见类型") or "判断") == "判断" and fid not in named and not re.search(rf"\b{re.escape(fid)}\b", text):
            out.append(fid)
    for key, label in (("对核心判断的意见", lambda c: "核心判断"),
                       ("对共同前提的意见", lambda c: str(c.get("前提") or c.get("id") or "共同前提"))):
        for c in critique.get(key) or []:
            if isinstance(c, dict) and (c.get("意见类型") or "判断") == "判断" and not _revised(text, label(c)):
                out.append(label(c))
    return list(dict.fromkeys(out))


def content_todo(ded, critique):
    """反方要求补写、而推演里还没有的内容:[{形态, 缺, 理由}]。只看违规与新证据类(判断类走补查)。
    读意见的"要求补写的内容"(L10.11 结构化字段);旧反方意见没有这个字段时按关键词识别转移测算 / 演进推演。"""
    forms = {f.get("id"): f for f in ded.get("形态", []) + ded.get("冲击条件形态", []) if f.get("id")}
    recs = ded.get("修订记录") or []
    done_forms = {str(_rec_target(r)) for r in recs if isinstance(r, dict)}
    out = []
    for c in critique.get("逐个形态", []):
        f = forms.get(c.get("id"))
        if not f or (c.get("意见类型") or "") == "判断":
            continue
        why = (c.get("建议理由") or "")[:300]
        asked = _asked(c)
        if asked is not None:
            for name, note in asked:
                fields = _field_of(name)
                if fields is not None:
                    if not any(f.get(x) or (f.get("潜在规模") or {}).get(x) for x in fields):
                        out.append({"形态": f["id"], "缺": name, "理由": (note or why)[:300]})
                elif f["id"] not in done_forms:  # 自由文字的补写要求:修订记录里点到该形态才算处理过
                    out.append({"形态": f["id"], "缺": name[:80], "理由": (note or why)[:300]})
            continue
        text = json.dumps({k: c.get(k) for k in ("问题", "建议", "建议理由", "降级依据")}, ensure_ascii=False)
        for need, fields in NEED.items():
            hit = need in text or (need == "演进推演" and "演进栏" in text and "为空" in text)
            if hit and not any(f.get(x) for x in fields):
                out.append({"形态": f["id"], "缺": need, "理由": why})
    # 第三份正式报告 复盘:对核心判断 / 共同前提的违规、新证据类意见,程序不能机械落实,交推演者修订;
    # 修订记录里点到对象(核心判断 / 共同前提 id)才算处理过
    done = json.dumps(recs, ensure_ascii=False)
    for key, target in (("对核心判断的意见", lambda c: "核心判断"),
                        ("对共同前提的意见", lambda c: str(c.get("前提") or "共同前提"))):
        for c in critique.get(key) or []:
            if not isinstance(c, dict) or (c.get("意见类型") or "") not in ("违规", "新证据"):
                continue
            t = target(c)
            if _revised(done, t):
                continue
            asked = _asked(c) or []
            what = "、".join(n for n, _ in asked)
            out.append({"形态": t, "缺": "按反方意见处理(" + c.get("意见类型") + ")" + (f":补写{what}" if what else ""),
                        "理由": (c.get("意见") or "")[:300]})
    return out


WATCH_LIMIT = 10  # 观察名单上限(L9.29)
DOWNGRADES = ("降可信度", "改为不确定", "改为先热后冷", "收窄", "改起量年份", "删起量年份")
WEAK_BASIS = re.compile(r"^(证据|来源|资料)?.{0,4}(不够|不足|太少|偏少|薄弱?)")


def has_basis(c):
    """L10.5:降级依据 = 反面证据的卡 id,或违反的具体规则;"证据不够多"之类不算。"""
    b = c.get("降级依据") or {}
    if not isinstance(b, dict):
        b = {"违反规则": b}
    cards = b.get("反面卡") or []
    cards = [cards] if isinstance(cards, str) else cards
    if any(re.search(r"[A-Z]+\d*-\d+", str(x)) for x in cards):
        return True
    rule = str(b.get("违反规则") or "").strip()
    return bool(rule) and not WEAK_BASIS.search(rule)


def apply(deduction, critique, revised=False):
    post = copy.deepcopy(deduction)
    # L10.8:冲击条件形态也有 id(S 开头),反方意见按同一套规则处理
    forms = {f["id"]: f for f in post.get("形态", []) + post.get("冲击条件形态", []) if f.get("id")}
    watch = list(post.get("观察名单", []))
    log = []
    followups = []
    unbased = []
    for c in critique.get("逐个形态", []):
        f = forms.get(c.get("id"))
        if not f:
            continue
        sug = c.get("建议", [])
        sug = sug if isinstance(sug, list) else [sug]
        narrowed_done = False
        for s in sug:
            # L10.4:意见按类型处理。新证据(反方新卡)和违规直接生效;判断类不改结论,转成补查并并列显示
            basis = c.get("降级依据") or {}
            kind = c.get("意见类型") or ("违规" if basis.get("违反规则") else
                                         "新证据" if any(str(x).startswith("X") for x in basis.get("反面卡", [])) else "判断")
            if s in DOWNGRADES and kind in ("违规", "新证据") and not has_basis(c):
                # L10.5:标了违规 / 新证据却没写降级依据,不执行;并列显示,交修订时看
                unbased.append({"形态": f["id"], "建议": s, "意见类型": kind, "理由": c.get("建议理由", "")})
                f.setdefault("反方并列意见", []).append({"建议": s, "理由": c.get("建议理由", ""),
                                                   "未执行": "缺降级依据(反面卡或违反的规则,L10.5)"})
                continue
            if s in DOWNGRADES and kind == "判断":
                if revised:  # 已经补查并由推演者重判过
                    continue
                followups.append({"形态": f["id"], "建议": s, "理由": c.get("建议理由", ""),
                                  "需要补的证据": c.get("需要补的证据", "")})
                f.setdefault("反方并列意见", []).append({"建议": s, "理由": c.get("建议理由", "")})
                continue
            if s == "降可信度":
                f["可信度"] = _down(f.get("可信度"))
            elif s in ("改为不确定", "改为先热后冷"):
                f.setdefault("原成败", f.get("成败"))
                f["成败"] = "不确定" if s == "改为不确定" else "先热后冷"
            elif s == "改起量年份" and c.get("建议起量年份"):
                f.setdefault("原预计起量", f.get("预计起量"))
                f["预计起量"] = c["建议起量年份"]
            elif s == "删起量年份":
                f.setdefault("原预计起量", f.get("预计起量"))
                f["预计起量"] = ""
            elif s == "补反面情景":
                f["不确定性"] = f"{f.get('不确定性', '')}\n[反方补充] {c.get('建议理由', '')}".strip()
            elif s == "收窄":
                narrowed_done = True
        # L10.3:只有收窄真的执行了(新证据或违规类),移出的部分才进观察名单;
        # 判断类收窄交补查和修订,由推演者决定写不写进观察名单
        if narrowed_done:
            parts = c.get("转入观察名单的部分") or []
            for part in ([parts] if isinstance(parts, str) else parts):
                watch.append({"来自形态": f["id"], "内容": part})
        log.append({"id": f["id"], "建议": sug})
    for i, m in enumerate(critique.get("遗漏的形态", []), 1):
        post["形态"].append({"id": f"C{i:02d}", "名称": m.get("形态") or m.get("形态名") or m.get("名称"), "成败": m.get("建议成败", "不确定"),
                            "预计起量": "", "可信度": m.get("建议可信度", "低"), "依据卡片": m.get("依据卡片", []),
                            "不确定性": m.get("说明", ""), "来源": "反方补充"})
    # L10.12 合并顺序:推演原有 → 收窄转入 → 反方新增,去重。不按先后截断(L9.29):
    # 超过上限时整份留着,交修订阶段由推演者合并或按证据强弱 × 潜在规模取舍(删掉的进"未纳入的方向")
    narrowed = watch[len(post.get("观察名单", [])):]
    original = watch[:len(post.get("观察名单", []))]
    extra = [{"内容": w} if isinstance(w, str) else w for w in critique.get("观察名单", [])]
    done = json.dumps([x.get("形态") for x in post.get("修订记录") or [] if isinstance(x, dict)], ensure_ascii=False)
    if revised and "观察名单" in done:
        candidates = original  # 推演者在修订里已取舍过观察名单:以修订版为准,不再补回
    else:
        dropped = json.dumps(post.get("未纳入的方向") or [], ensure_ascii=False) if revised else ""
        candidates = original + [w for w in narrowed + extra
                                 if not (dropped and _wkey(w)[:20] in dropped)]
    allw, seen = [], set()
    for w in candidates:  # 去重:同一内容只留第一次出现的
        key = _wkey(w)
        if key and key not in seen:
            seen.add(key)
            allw.append(w)
    post["观察名单"] = allw
    post.pop("观察名单_超出上限未列", None)
    post.pop("观察名单待取舍", None)
    post["反方处理记录"] = log
    post["反方待补查"] = followups
    post["无依据未执行"] = unbased
    # L10.11:违规 / 新证据类意见要求"补转移测算""补演进推演"时,程序无法代写,记进"反方待补写",
    # 由总调度派修订任务补写,修订交回时程序逐条核对(revised=True 时只保留仍未补上的)
    post["反方待补写"] = content_todo(post, critique)
    if len(allw) > WATCH_LIMIT:
        items = "；".join(_wkey(w)[:30] for w in allw)
        post["观察名单待取舍"] = {"条数": len(allw), "上限": WATCH_LIMIT}
        post["反方待补写"].append({
            "形态": "观察名单", "缺": "观察名单取舍",
            "理由": (f"反方后观察名单 {len(allw)} 条(推演原有 → 收窄转入 → 反方新增,已去重),超过 {WATCH_LIMIT} 条:"
                   f"合并相近条目,或按证据强弱 × 潜在规模取舍,删掉的写进'未纳入的方向'(L9.29、L10.12)。现有条目:{items}")[:1200]})
    return post


def _wkey(w):
    return str(w.get("内容") if isinstance(w, dict) else w).strip()[:40]


def _branch_side(f, probs):
    """L13.12:双分支按主分支计分。分支写成"P6成立 / P6不成立";共同前提概率 > 0.5 时"成立"一支是主分支。
    返回 True(主分支)/ False(次分支)/ None(不是分支或读不出共同前提概率)。"""
    m = re.search(r"(P\d+)\s*(不)?成立", str(f.get("分支") or ""))
    if not m or m.group(1) not in probs:
        return None
    p = probs[m.group(1)]
    if p == 0.5:
        return None
    return (p > 0.5) != bool(m.group(2))


def _num(x):
    """读金额:数字,或"14.2 亿美元""$1.42B""1420 百万"这类写法,统一成亿(本币)。读不出返回 None。"""
    if isinstance(x, (int, float)):
        return float(x)
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(万亿|亿|百万|million|billion|B|M)?", str(x or ""))
    if not m:
        return None
    v, u = float(m.group(1).replace(",", "")), (m.group(2) or "亿")
    return v * {"万亿": 1e4, "亿": 1, "百万": 0.01, "million": 0.01, "M": 0.01, "billion": 10, "B": 10}[u]


CURRENCIES = (("USD", ("美元", "USD", "US$", "$")), ("CNY", ("人民币", "CNY", "RMB", "¥", "亿元", "万元", "元")),
              ("EUR", ("欧元", "EUR", "€")), ("GBP", ("英镑", "GBP", "£")), ("JPY", ("日元", "JPY")),
              ("KRW", ("韩元", "KRW")), ("INR", ("卢比", "INR")), ("BRL", ("雷亚尔", "BRL")),
              ("IDR", ("印尼盾", "IDR")), ("VND", ("越南盾", "VND")))


def currency(*texts):
    """从单位、金额文字或字段名里认币种(先认"美元"再认"元",以免"亿美元"认成人民币)。认不出返回 None。"""
    t = " ".join(str(x or "") for x in texts)
    for code, words in CURRENCIES:
        if code == "CNY":
            t2 = re.sub(r"美元|欧元|日元|韩元|港元|新元|澳元|加元", "", t)
            if any(w in t2 for w in words):
                return code
        elif any(w in t for w in words):
            return code
    return None


def _plate(pan):
    """盘子金额(亿,本币)与币种。优先数值字段(金额_亿美元 / 金额_亿元),文字金额里的千分位逗号也要读对。"""
    for k, cur in (("金额_亿美元", "USD"), ("金额_亿元", "CNY"), ("金额_亿", None)):
        if pan.get(k) is not None and _num(pan[k]) is not None:
            return _num(pan[k]), cur or currency(pan.get("单位"), pan.get("金额"))
    return _num(pan.get("金额")), currency(pan.get("单位"), pan.get("金额"))


def _rate(pan, frm, to):
    """盘子里写的"汇率":{"USD": 6.7152} 表示 1 USD = 6.7152 盘子币种。没有返回 None。"""
    fx = pan.get("汇率") if isinstance(pan.get("汇率"), dict) else {}
    if frm in fx and _num(fx[frm]):
        return _num(fx[frm])
    if to in fx and _num(fx[to]):  # 反过来写的:1 盘子币种 = x 形态币种
        return 1 / _num(fx[to])
    return None


def size_tiers(deduction, cut=None):
    """L9.37:潜在规模按相对规模分档 = 窗口末估计(中值)÷ 盘子;比例阈值取 framework.json。
    读不出数字的记"规模待估"。直接写回每个形态的"潜在规模档"和"占盘子比例"。
    附录 E 第 30 项:形态与盘子币种不同时,按盘子里的"汇率"折算;没写汇率的不硬算,记"规模待估"并写"规模档说明"。"""
    from .common import framework
    cut = cut or framework().get("潜在规模分档", {"大": 0.05, "中": 0.01})
    pan = deduction.get("盘子") or {}
    plate, pcur = _plate(pan)
    for f in deduction.get("形态", []):
        ps = f.get("潜在规模") or {}
        est = ps.get("窗口末估计")
        mid = _num(est.get("中") if isinstance(est, dict) else est)
        f.pop("规模档说明", None)
        if not plate or mid is None:
            f["潜在规模档"] = "规模待估"
            continue
        fcur = currency(est.get("单位") if isinstance(est, dict) else "", est.get("中") if isinstance(est, dict) else est,
                        ps.get("单位"))
        if pcur and fcur and fcur != pcur:
            rate = _rate(pan, fcur, pcur)
            if rate is None:
                f["潜在规模档"] = "规模待估"
                f["规模档说明"] = f"窗口末估计币种 {fcur} 与盘子 {pcur} 不同,盘子没写'汇率',未折算"
                f.pop("占盘子比例", None)
                continue
            mid *= rate
        r = mid / plate
        f["占盘子比例"] = round(r, 4)
        f["潜在规模档"] = "大" if r >= cut["大"] else "中" if r >= cut["中"] else "小"
    return deduction


def export_answer(deduction):
    """导出盲评用答案:只留形态名称、成败、起量、可信度、理由与情景,不带版本信息。
    双分支只导出主分支计分;次分支写进主分支的"情景",不单独匹配(L13.12)。"""
    prem = deduction.get("共同前提") or {}
    prem = prem.get("前提", []) if isinstance(prem, dict) else prem
    probs = {}
    for x in prem if isinstance(prem, list) else []:
        try:
            probs[x["id"]] = float(x.get("概率"))
        except (KeyError, TypeError, ValueError):
            pass
    forms = deduction.get("形态", [])
    side = {id(f): _branch_side(f, probs) for f in forms}
    minor = {}
    for f in forms:
        if side[id(f)] is False:
            key = re.search(r"P\d+", str(f.get("分支"))).group(0)
            minor.setdefault(key, []).append(f"{f.get('名称')}({f.get('成败')})")
    out = []
    for f in forms:
        if side[id(f)] is False:
            continue
        scen = f.get("不确定性", "")
        if side[id(f)]:
            key = re.search(r"P\d+", str(f.get("分支"))).group(0)
            if minor.get(key):
                scen = f"{scen}\n[另一分支,不计分] " + ";".join(minor[key])
        out.append({"名称": f.get("名称"), "成败": f.get("成败"), "起量": f.get("预计起量", ""),
                    "可信度": f.get("可信度"), "理由": f.get("假设", "") or f.get("类型原因", ""),
                    "情景": scen, "分支": f.get("分支", "")})
    watch = [{"内容": w.get("内容") if isinstance(w, dict) else w} for w in deduction.get("观察名单", [])][:10]
    shock = [{"冲击": x.get("冲击"), "形态": x.get("形态名") or x.get("形态"), "成败": x.get("成败")}
             for x in deduction.get("冲击条件形态", [])][:15]
    maybe = [{"内容": x.get("名称") or x.get("内容"), "条件": x.get("需要的条件", "")}
             for x in deduction.get("可能形态", [])][:5]
    return {"形态": out, "观察名单": watch, "可能形态": maybe, "冲击条件形态": shock}


def run(run_dir, ded_file="deduction.json", crit_file="critique.json", out_file="deduction_post.json", revised=False):
    from pathlib import Path
    run = Path(run_dir)
    ded = load_json(run / ded_file)
    post = size_tiers(apply(ded, load_json(run / crit_file), revised))
    save_json(run / out_file, post)
    return post


def _eval_formula(expr):
    """把"1,770 × (1+30%)^4 × 55% = 2,780"左边算出来;算不了返回 None。"""
    parts = str(expr).split("=")
    # 连写算式("A × B = 中间值 × C = 结果")取最后一步;没有等号就整句
    left = parts[-2] if len(parts) >= 2 else parts[0]
    unit = parts[-1] if len(parts) >= 2 else ""
    # 去掉带文字的括注(出处、卡号、口径说明),只留算式本身
    for _ in range(3):
        left = re.sub(r"[((][^()()]*[A-Za-z一-鿿][^()()]*[))]", " ", left)
    t = left.replace("×", "*").replace("x", "*").replace("X", "*").replace("÷", "/").replace("^", "**")
    t = t.replace("(", "(").replace(")", ")").replace(",", "").replace(",", "")
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", t)
    if "亿" in unit:  # 单价写"万美元"、结果写"亿美元"
        t = re.sub(r"(\d+(?:\.\d+)?)\s*万", r"(\1*0.0001)", t)
    t = re.sub(r"[^\d.+\-*/() ]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not t or not re.search(r"\d", t):
        return None
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            v = eval(t, {"__builtins__": {}}, {})  # 只剩数字和运算符
    except Exception:
        return None
    return float(v) if isinstance(v, (int, float)) else None


CARD_ID = re.compile(r"\b[A-Z][A-Z0-9]*-\d+\b")


def formula_problems(ded, tol=0.10, card_ids=None):
    """L9.36:有金额的形态(含冲击条件形态)每档要有算式;能算出来的,和窗口末估计偏差超过 tol 就列出。
    附录 E 第 30 项:参数要引卡或标"推断"(算式或"算式说明"里有卡 id 或"推断");给了 card_ids 时引的卡要存在。"""
    out = []
    for f in ded.get("形态", []) + (ded.get("冲击条件形态") or []):
        if not isinstance(f, dict):
            continue
        ps = f.get("潜在规模") or {}
        est = ps.get("窗口末估计")
        if not isinstance(est, dict):
            continue
        vals = {k: _num(est.get(k)) for k in ("低", "中", "高")}
        if all(v is None for v in vals.values()):
            continue
        fm = ps.get("算式") or f.get("算式")
        if not isinstance(fm, dict) or not any(fm.get(k) for k in vals):
            out.append(f"{f.get('id')} 有金额但没有可复算的'算式'(低 / 中 / 高)")
            continue
        note = str(ps.get("算式说明") or f.get("算式说明") or "")
        for k, v in vals.items():
            if v is None or not fm.get(k):
                continue
            got = _eval_formula(fm[k])
            if got is not None and v and abs(got - v) > max(tol * abs(v), 0.05):  # 小数额允许四舍五入
                out.append(f"{f.get('id')} {k}档算式算得 {got:.4g},与窗口末估计 {v:g} 偏差超过 {int(tol * 100)}%")
            text = str(fm[k]) + " " + note
            if not (CARD_ID.search(text) or "推断" in text):
                out.append(f"{f.get('id')} {k}档算式的参数没引卡也没标'推断'(基数、增速、占比引卡;推出来的标推断,L9.36)")
        # 复利年数与基数年份对得上(第六份正式报告 复核:2025 年基数按 4 年复利到 2030 年);写了"年数说明"的不查
        end = re.search(r"(20\d\d)\s*年", str(est.get("单位") or ""))
        base = re.match(r"\s*(20\d\d)\s*年(?!\s*(?:[上下]半年|[1-9]\d?\s*月|第|[QH]\d))", str(ps.get("当前规模") or "")) or \
            re.search(r"基数[^;;。]{0,30}?(?:为|是)\s*(20\d\d)\s*年", note)
        exps = {int(x) for x in re.findall(r"\^\s*\(?(\d+)\)?", " ".join(str(fm.get(k) or "") for k in vals))}
        if end and base and exps and "年数说明" not in note:
            n = int(end[1]) - int(base[1])
            if n > 0 and n not in exps:
                out.append(f"{f.get('id')} 基数是 {base[1]} 年、窗口末 {end[1]} 年,应复利 {n} 年,算式写的是 {sorted(exps)} 年;"
                           f"改算式,或在'算式说明'写'年数说明'讲清为什么不同")
        if card_ids is not None:
            refs = sorted({m for x in list(fm.values()) + [note] for m in CARD_ID.findall(str(x))} - set(card_ids))
            if refs:
                out.append(f"{f.get('id')} 的算式引了不存在的卡:{refs[:5]}")
    return out
