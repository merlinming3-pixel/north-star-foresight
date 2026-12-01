"""流程核对(v3 附录 E 第 39–41、49、51、57、59、60 项):把只写在模板里的规则改成程序核对。

- 查无的方法(L6.3):查无 = 两种方法、其中一次由大模型专找一手;不满足的格子重开一次。
- 重开的新线索(L6.5):已查满的格子出现新来源、新名称或子品类、原来不可达的网站可达,程序认出并重开。
- 稳定性记录(L7.6):改判和调档写了依据的新卡 id,且是本轮新卡;可信度只调一档。
- 登记模块(L1.8、L9.44、L9.45):登记要求历史参照、远景的,推演要写。
- 来源标注(L0.19、L4.13):每个形态和核心判断标明来自检索证据、用户资料、AI 背景知识还是推断。
- 封存清单(L13.3):条目数取配置、每方面至少 2 项。
- 清单(L2.3、L2.6):从驱动反推、从主体反推有记录;饱和比例由程序复算。
"""
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from .common import framework, load_json, load_jsonl, save_json

# ---------------------------------------------------------------- 格子与卡


def _cards(run):
    run = Path(run)
    allc = load_json(run / "cards_all.json", None)
    if allc is None:
        allc = []
        for f in sorted((run / "cards").glob("*.jsonl")) if (run / "cards").exists() else []:
            allc += load_jsonl(f)[0]
    return allc


def _as_list(x):
    if x is None:
        return []
    return [x] if isinstance(x, str) else list(x)


def cell_cards(run, key, cards=None, grid=None, fw=None):
    """格子现有的卡 id。类别格子('类别|面')从 grid.json 取;链条 × 层次子项('链条|层次|子项')按卡的链条、层次、子项算;
    其余(参照国、全球头部、反方补查等)按卡的"格子"标签原样比。"""
    fw = fw or framework()
    parts = str(key).split("|")
    if len(parts) == 3 and parts[0] in fw["链条"]:
        ch, lv, sub = parts
        cards = cards if cards is not None else _cards(run)
        return sorted(c["id"] for c in cards if ch in _as_list(c.get("链条")) and c.get("层次") == lv
                      and sub in _as_list(c.get("子项")))
    grid = grid if grid is not None else load_json(Path(run) / "grid.json", {"类别": []})
    if len(parts) == 2:
        for row in grid.get("类别", []):
            if row.get("类别名") == parts[0] and parts[1] in row.get("格子", {}):
                return sorted(row["格子"][parts[1]].get("卡片", []))
    cards = cards if cards is not None else _cards(run)
    return sorted(c["id"] for c in cards if key in _as_list(c.get("格子")))


def subcategories(run, key, lists=None):
    lists = lists if lists is not None else load_json(Path(run) / "lists.json", {"类别": []})
    name = str(key).split("|")[0]
    for c in lists.get("类别", []):
        if c.get("类别名") == name:
            return sorted(map(str, _as_list(c.get("子品类"))))
    return []


def attempt_snapshot(run, keys, rnd, prefix):
    """gaps.dispatch 派单时调用:记下每格这一次尝试的轮次、任务、当时已有的卡和子品类(L6.3 查无核对、L6.5 新线索用)。"""
    fw, cards = framework(), _cards(run)
    grid, lists = load_json(Path(run) / "grid.json", {"类别": []}), load_json(Path(run) / "lists.json", {"类别": []})
    return {k: {"轮次": rnd, "任务": prefix, "已有卡": cell_cards(run, k, cards, grid, fw),
                "子品类": subcategories(run, k, lists)} for k in keys}


# ---------------------------------------------------------------- 检索报告


def report_round(name):
    """R301 → 3;R1012 → 10。不是检索报告返回 None。"""
    m = re.fullmatch(r"R(\d+)(\d\d)", str(name))
    return int(m[1]) if m else None


def cell_results(run):
    """{格子: [(轮次, 任务, 结果文字, 报告)]},按轮次排。只读检索员的报告(有'格子结果'的)。"""
    out = {}
    for f in sorted((Path(run) / "reports").glob("R*.json")):
        rnd = report_round(f.stem)
        rep = load_json(f, {}) or {}
        res = rep.get("格子结果") if isinstance(rep, dict) else None
        if rnd is None or not res:
            continue
        items = res.items() if isinstance(res, dict) else [(x.get("格子"), x) for x in res if isinstance(x, dict)]
        for cell, v in items:
            cell = re.sub(r"^\[[^\]]*\]\s*", "", str(cell or "")).strip()
            if not cell:
                continue
            if isinstance(v, dict):
                text = str(v.get("结果") or v.get("状态") or v.get("结论") or json.dumps(v, ensure_ascii=False))
            else:
                text = str(v)
            out.setdefault(cell, []).append((rnd, f.stem, text.strip(), rep))
    for v in out.values():
        v.sort(key=lambda x: (x[0], x[1]))
    return out


def _angles(rep, cell, text):
    """这一次尝试为该格写下的检索角度:报告'查无角度'{格子: [角度…]},或格子结果里'角度'字段。"""
    a = (rep.get("查无角度") or {}) if isinstance(rep, dict) else {}
    got = a.get(cell) if isinstance(a, dict) else None
    if got is None and isinstance(rep.get("格子结果"), dict):
        v = rep["格子结果"].get(cell)
        got = v.get("角度") if isinstance(v, dict) else None
    return [str(x).strip() for x in _as_list(got) if str(x).strip()]


def nothing_found_report_problems(rep):
    """检索报告校验(L4.14、L6.3):写"查无"的格子要在'查无角度'里写出至少两种检索角度。"""
    if not isinstance(rep, dict) or not isinstance(rep.get("格子结果"), (dict, list)):
        return []
    res = rep["格子结果"]
    items = res.items() if isinstance(res, dict) else [(x.get("格子"), x) for x in res if isinstance(x, dict)]
    bad = []
    for cell, v in items:
        text = str(v.get("结果") or v.get("状态") or "") if isinstance(v, dict) else str(v)
        if text.strip().startswith("查无") and len(set(_angles(rep, cell, text))) < 2:
            bad.append(cell)
    if not bad:
        return []
    return [f"{len(bad)} 个格子写了查无,但'查无角度'里没写出至少两种检索角度(换语言、换来源类型、换相邻主体或反向查证,"
            f"每种写一句用了什么检索词):{bad[:5]};报告加'查无角度':{{格子: [角度1, 角度2]}},没换够角度的先用剩余检索补查"]


def nothing_found_audit(run, dispatch_state=None, apply=False):
    """L6.3:最新一次结果是"查无"的格子,核对是否用两种方法查过、其中一次由大模型(调度.模型.检索大)。
    方法数 = 各次尝试写下的不同检索角度数(旧报告没有'查无角度'时按尝试次数算)。
    apply=True 时,不满足的格子重开一次(每格只重开一次,线索写明缺什么),由下一轮补查派大模型。
    结果存 checks/nothing_found.json,返回不满足的格子列表。"""
    from . import gaps
    run = Path(run)
    c = framework().get("调度", {})
    big = c.get("模型", {}).get("检索大", "opus")
    small = c.get("模型", {}).get("检索小", "sonnet")
    jobs = (dispatch_state or load_json(run / "dispatch.json", {}) or {}).get("任务", {})
    st = load_json(run / "state.json", {}) or {}
    log = st.get("尝试记录", {})
    out = []
    for cell, rows in cell_results(run).items():
        if not rows[-1][2].startswith("查无"):
            continue
        tries = log.get(cell) or [{"轮次": r, "任务": t} for r, t, _, _ in rows]
        models = [(jobs.get(t["任务"]) or {}).get("模型") or (small if t["轮次"] == 1 else big) for t in tries]
        angles = {a for _, _, text, rep in rows for a in _angles(rep, cell, text)}
        methods = len(angles) if any(_angles(rep, cell, text) for _, _, text, rep in rows) else len(tries)
        miss = []
        if methods < 2:
            miss.append("只用了一种方法")
        if big not in models:
            miss.append("没有一次由大模型专找一手")
        if miss:
            out.append({"格子": cell, "尝试": [{"轮次": t["轮次"], "任务": t["任务"], "模型": m} for t, m in zip(tries, models)],
                        "方法数": methods, "缺": miss})
    if apply and out:
        todo = [x for x in out if x["格子"] not in st.get("查无复查", [])]
        for x in todo:
            gaps.reopen(run, x["格子"], "查无未达方法要求(L6.3):" + "、".join(x["缺"]) + ";换角度并由大模型专找一手")
        if todo:
            st = load_json(run / "state.json", {}) or {}
            st["查无复查"] = st.get("查无复查", []) + [x["格子"] for x in todo]
            save_json(run / "state.json", st)
    save_json(run / "checks" / "nothing_found.json", out)
    return out


# ---------------------------------------------------------------- 重开的新线索(L6.5)


def _domain(url):
    try:
        d = urlparse(str(url).strip()).netloc.lower()
    except ValueError:
        return ""
    return d[4:] if d.startswith("www.") else d


def _domains_in(text):
    return {_domain(u) for u in re.findall(r"https?://[^\s,;;,)）\"']+", str(text))} | \
           {d.lower().removeprefix("www.") for d in re.findall(r"\b((?:[a-z0-9-]+\.)+(?:gov|com|org|net|edu|int|[a-z]{2})(?:\.[a-z]{2})?)\b",
                                                         str(text), re.I)}


def reopen_leads(run, apply=False, only=None):
    """L6.5:已查满次数(或记了不可达)的格子,程序认出新线索:
    - 新来源:上次尝试以后,别的任务写进这一格的卡,来源网址是这一格以前没有的;
    - 新名称或子品类:所属类别上次尝试以后新挂上的子品类(新方向判为子项);
    - 网站可达:记了"不可达"的格子,之后有卡的来源在当时打不开的网站上。
    apply=True 时用 gaps.reopen 重开(写明线索,每条线索只用一次);only 给出时只重开这些格子。返回 [{格子, 线索类型, 线索}]。"""
    from . import gaps
    run = Path(run)
    fw = framework()
    maxt = fw["每格最多尝试"]
    st = load_json(run / "state.json", {}) or {}
    tries, log, ends = st.get("尝试次数", {}), st.get("尝试记录", {}), st.get("格子结局", {})
    unreach = st.get("不可达", {})
    cards = _cards(run)
    cmap = {c.get("id"): c for c in cards}
    grid, lists = load_json(run / "grid.json", {"类别": []}), load_json(run / "lists.json", {"类别": []})
    status = {f"{r['类别名']}|{f}": c.get("状态") for r in grid.get("类别", []) for f, c in r.get("格子", {}).items()}
    for cell in (load_json(run / "chain_level.json", {"格子": []}) or {}).get("格子", []):
        status.update({f"{cell['格子']}|{s}": v for s, v in cell.get("子项", {}).items()})
    leads = []
    for key in sorted(set(tries) | set(unreach)):
        if only is not None and key not in only:
            continue
        if key in st.get("重开", {}) or status.get(key) == "满足":
            continue
        is_unreach = ends.get(key) == "不可达"
        if tries.get(key, 0) < maxt and not is_unreach:
            continue
        last = (log.get(key) or [None])[-1]
        now = cell_cards(run, key, cards, grid, fw)
        if last:
            old = set(last.get("已有卡", []))
            old_src = {_domain(cmap.get(i, {}).get("来源")) for i in old} | {cmap.get(i, {}).get("来源") for i in old}
            for i in now:
                c = cmap.get(i, {})
                if i in old or str(i).startswith(str(last.get("任务")) + "-"):
                    continue
                if c.get("来源") and c.get("来源") not in old_src:
                    leads.append({"格子": key, "线索类型": "新来源", "线索": f"{i}:{c.get('来源')}"})
                    break
            new_sub = sorted(set(subcategories(run, key, lists)) - set(last.get("子品类", [])))
            if new_sub and len(key.split("|")) == 2:
                leads.append({"格子": key, "线索类型": "新名称或子品类", "线索": "、".join(new_sub[:5])})
        if is_unreach:
            sites = _domains_in(unreach.get(key, {}).get("说明", "")) - {""}
            since = unreach.get(key, {}).get("轮次", 0)
            for c in cards:
                r = report_round(str(c.get("id", "")).split("-")[0])
                if sites and (r is None or r > since) and _domain(c.get("来源")) in sites:
                    leads.append({"格子": key, "线索类型": "网站可达", "线索": f"{_domain(c.get('来源'))}({c.get('id')} 已取到)"})
                    break
    if apply:
        used = set(st.get("已用线索", []))
        tag = lambda x: f"{x['格子']}|{x['线索类型']}|{x['线索']}"  # noqa: E731
        for cell in dict.fromkeys(x["格子"] for x in leads):
            fresh = [x for x in leads if x["格子"] == cell and tag(x) not in used]
            if not fresh:
                continue
            gaps.reopen(run, cell, ";".join(f"{x['线索类型']}:{x['线索']}" for x in fresh) + "(程序识别,L6.5)")
            used |= {tag(x) for x in fresh}  # 一格一次重开,用掉它当时的全部线索
        s2 = load_json(run / "state.json", {}) or {}
        s2["已用线索"] = sorted(used)
        save_json(run / "state.json", s2)
    return leads


# ---------------------------------------------------------------- 稳定性记录(L7.6)

LEVELS = {"低": 0, "中": 1, "高": 2}


def stability_problems(run, stab, rnd):
    """改判和调档都要写依据的新卡 id,且是本轮新卡(new_cards_r{rnd}.json);可信度只调一档。
    确实没有新卡支撑的变化(停止时会被标低,L6.8)要写'无新卡原因'。"""
    from .stop import conclusion_changes
    run = Path(run)
    new = set(load_json(run / f"new_cards_r{rnd}.json", []) or [])
    changes = [x for x in (stab or {}).get("形态变化") or [] if isinstance(x, dict)
               and not str(x.get("变化") or x.get("状态") or "不变").strip().startswith("不变")]
    by_form = {str(x.get("形态")): x for x in changes}
    p, notnew, nocite = [], [], []
    for x in changes:
        cite = _as_list(x.get("依据新卡"))
        bad = [i for i in cite if i not in new]
        if bad:
            notnew.append(f"{x.get('形态')}:{bad[:3]}")
        if not cite and not x.get("无新卡原因"):
            nocite.append(x.get("形态"))
    diff = conclusion_changes(run, rnd, stab) if stab else []
    for d in diff:
        if d.get("字段") == "新形态":
            continue
        x = by_form.get(str(d["形态"]))
        if x is None:
            nocite.append(f"{d['形态']}({d['字段']}改了但'形态变化'没写)")
        if d["字段"] == "可信度":
            a, b = LEVELS.get(str(d.get("从"))), LEVELS.get(str(d.get("到")))
            if a is not None and b is not None and abs(a - b) > 1:
                p.append(f"{d['形态']} 可信度从{d['从']}调到{d['到']},一次只能调一档(L7.6)")
            if x is not None and not _as_list(x.get("依据新卡")):
                p.append(f"{d['形态']} 可信度调档没写依据的新卡 id(上调下调都要写,L7.6)")
    if notnew:
        p.append(f"'依据新卡'里有不是本轮新卡的 id(只认 new_cards_r{rnd}.json 里的):{notnew[:5]}")
    if nocite:
        p.append(f"这些改判没写'依据新卡'(本轮新卡 id);确实没有新卡支撑的写'无新卡原因',停止时会标低:{nocite[:5]}")
    return p


# ---------------------------------------------------------------- 正式推演:登记模块与来源标注

SOURCE_LABELS = ("检索证据", "用户资料", "AI 背景知识", "推断")
FAR_KEYS = ("远景(时间窗以后)", "远景(时间窗以后)", "远景")


def _task_text(reg):
    t = reg.get("任务") or ""
    return json.dumps(t, ensure_ascii=False) if not isinstance(t, str) else t


def module_problems(reg, ded):
    """L1.8、L9.44、L9.45:登记'任务'要求历史参照、远景的,推演顶层要写(远景不给成败)。"""
    task, p = _task_text(reg), []
    if not isinstance(ded, dict):
        return p
    if "历史参照" in task:
        h = ded.get("历史参照")
        if not h:
            p.append("登记要求'历史参照',推演缺顶层'历史参照'(时代、技术到位时点、组织追上时点与滞后年数、追上的条件、"
                     "可比点与不可比点、用法;标'历史常识,非卡片',只作旁证,L9.44)")
        elif "非卡" not in json.dumps(h, ensure_ascii=False):
            p.append("'历史参照'要标明'历史常识,非卡片'(只作旁证,不决定数字、概率或可信度,L9.44)")
    if "远景" in task:
        k = next((k for k in FAR_KEYS if ded.get(k)), None) or next((k for k in ded if str(k).startswith("远景") and ded[k]), None)
        if not k:
            p.append("登记要求'远景',推演缺顶层'远景(时间窗以后)'(按主线写当前值 → 力量与趋势 → 临界值 → 分叉,"
                     "每个分叉写触发条件和信号,L9.45)")
        else:
            text = json.dumps(ded[k], ensure_ascii=False)
            if "可证伪" not in text:
                p.append(f"'{k}'要标明'远景,非窗口内可证伪判断'(L9.45)")
            if re.search(r'"成败"\s*:', text):
                p.append(f"'{k}'里不给成败(L9.45),去掉'成败'字段")
    return p


def source_label_problems(ded):
    """L0.19、L4.13:每个形态和核心判断写'来源标注'(检索证据 / 用户资料 / AI 背景知识 / 推断,可多选)。
    写了检索证据要引卡;只有 AI 背景知识或推断的,可信度不能是'高'(L9.8)。"""
    if not isinstance(ded, dict):
        return []
    items = [(f.get("id") or f.get("名称"), f) for f in ded.get("形态") or [] if isinstance(f, dict)]
    if isinstance(ded.get("核心判断"), dict):
        items.append(("核心判断", ded["核心判断"]))
    miss, bad, nocard, high = [], [], [], []
    for name, f in items:
        lab = [str(x).strip() for x in _as_list(f.get("来源标注"))]
        if not lab:
            miss.append(name)
            continue
        if any(x not in SOURCE_LABELS for x in lab):
            bad.append(f"{name}:{lab}")
        if "检索证据" in lab and not (f.get("依据卡片") or f.get("主依据卡片")):
            nocard.append(name)
        if not {"检索证据", "用户资料"} & set(lab) and str(f.get("可信度")) == "高":
            high.append(name)
    p = []
    if miss:
        p.append(f"这些形态缺'来源标注'(检索证据 / 用户资料 / AI 背景知识 / 推断,可多选,L0.19):{miss[:8]}")
    if bad:
        p.append(f"'来源标注'只能写 {' / '.join(SOURCE_LABELS)}:{bad[:5]}")
    if nocard:
        p.append(f"标了'检索证据'却没引卡:{nocard[:5]}")
    if high:
        p.append(f"只有 AI 背景知识或推断支撑的判断,可信度不能标'高'(L4.13、L9.8):{high[:5]}")
    return p


def deduction_problems(reg, ded):
    """正式推演(含修订)交回时由 orchestrate.validate 调用。"""
    return module_problems(reg, ded) + source_label_problems(ded)


# ---------------------------------------------------------------- 封存清单(L13.3)


def sealed_problems(items, reg, n=None):
    """返回 (问题, 能否凑合用)。条目数取 framework"调度.封存清单条目数";每条写'方面'(照抄问题原文点名的方面),
    每个方面至少 2 项;至少 3 项先热后冷或失败。"""
    n = n or framework().get("调度", {}).get("封存清单条目数", 12)
    if not isinstance(items, list) or len(items) < n:
        got = len(items) if isinstance(items, list) else "不是数组"
        return [f"封存清单应是 {n} 项的数组(现 {got})"], False
    p = []
    if any(not all(k in s for k in ("id", "形态", "起量", "结局")) for s in items):
        p.append("有条目缺 id/形态/起量/结局")
    if any(s.get("结局") not in ("成功", "先热后冷", "失败") for s in items):
        p.append("结局只能是 成功 / 先热后冷 / 失败")
    if sum(s.get("结局") in ("先热后冷", "失败") for s in items) < 3:
        p.append("先热后冷或失败少于 3 项")
    q = str(reg.get("问题原文", ""))
    asp = {}
    nos, notq = [], []
    for s in items:
        a = [str(x).strip() for x in _as_list(s.get("方面")) if str(x).strip()]
        if not a:
            nos.append(s.get("id"))
        for x in a:
            asp.setdefault(x, []).append(s.get("id"))
            if x not in q:
                notq.append(x)
    if nos:
        p.append(f"这些条目缺'方面'(照抄问题原文点名的方面,可多选):{nos[:8]}")
    if notq:
        p.append(f"'方面'要照抄问题原文里的说法:{sorted(set(notq))[:5]}")
    thin = {k: v for k, v in asp.items() if len(v) < 2}
    if thin:
        p.append(f"问题点名的每个方面至少 2 项,这些方面不够:{thin}")
    usable = not p or all(x.startswith(("先热后冷", "这些条目缺'方面'", "'方面'", "问题点名")) for x in p)
    return p, usable


# ---------------------------------------------------------------- 清单(L2.3、L2.6)


def saturation(lists, threshold=None):
    """L2.6:按'饱和记录'逐份复算新增类别占比(新增 = 以前各份没出现过的类别名;占比 = 新增数 ÷ 加入后类别总数),
    连续两份低于阈值才算饱和。返回 {"逐份": [...], "饱和": bool, "问题": [...]}。"""
    threshold = framework()["清单饱和阈值"] if threshold is None else threshold
    rec = lists.get("饱和记录") if isinstance(lists, dict) else None
    if isinstance(rec, dict):
        rec = rec.get("逐份记录") or next((v for v in rec.values() if isinstance(v, list)), None)
    if not isinstance(rec, list) or not rec:
        return {"逐份": [], "饱和": False, "问题": ["缺'饱和记录'(每份清单:清单、新增类别(名称数组)、加入后类别总数、新增占比)"]}
    seen, rows, probs = set(), [], []
    for r in rec:
        if not isinstance(r, dict):
            continue
        names = [str(x).strip() for x in _as_list(r.get("新增类别")) if str(x).strip()]
        if names:
            new = [x for x in dict.fromkeys(names) if x not in seen]
        else:  # 旧写法只给了数
            try:
                new = [f"#{len(seen) + i}" for i in range(int(r.get("新增类别数") or 0))]
            except (TypeError, ValueError):
                new = []
        seen |= set(new)
        ratio = len(new) / max(len(seen), 1)
        rows.append({"清单": r.get("清单"), "新增": len(new), "总数": len(seen), "占比": round(ratio, 4)})
        claimed = r.get("新增类别数")
        if names and claimed is not None and str(claimed).isdigit() and int(claimed) != len(new):
            probs.append(f"{r.get('清单')} 自报新增 {claimed} 个,复算 {len(new)} 个(与前面各份重名的不算新增)")
    sat = len(rows) >= 2 and all(x["占比"] < threshold for x in rows[-2:])
    return {"逐份": rows, "饱和": sat, "问题": probs}


def _claimed(lists):
    sat = lists.get("是否饱和")
    sat = sat.get("是否饱和", sat.get("值")) if isinstance(sat, dict) else sat
    return not (sat is False or str(sat).lower().startswith(("false", "否")))


def list_problems(lists):
    """清单交回时由 orchestrate.validate 调用:驱动反推、主体反推有记录(L2.3);饱和由程序复算(L2.6)。"""
    if not isinstance(lists, dict):
        return []
    p = []
    for k, what in (("驱动反推", "每个关键驱动能催生什么生意"), ("主体反推", "头部公司与投资方往哪些新方向投钱")):
        if not isinstance(lists.get(k), list) or not lists.get(k):
            p.append(f"缺'{k}'记录({what};数组,每条写依据清单或资料、找到的类别,没有新类别也写一条说明,L2.3)")
    s = saturation(lists)
    p += s["问题"]
    if _claimed(lists) and not s["饱和"]:
        tail = "、".join(f"{x['清单']} {x['占比']:.0%}" for x in s["逐份"][-2:]) or "无记录"
        p.append(f"程序复算清单饱和不成立(最后两份新增占比:{tail};阈值 {framework()['清单饱和阈值']:.0%}):"
                 f"继续补清单,或把'是否饱和'改为 false 并写原因")
    return p
