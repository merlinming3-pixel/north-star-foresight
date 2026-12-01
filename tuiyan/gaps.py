"""缺口表与派单:总控不手挑方向,缺口由覆盖表、参照国对照、新方向、关键格子机械生成。"""
import difflib
import json
import re
from pathlib import Path

from .common import framework, load_json, save_json
from . import briefs

TIER_KEEP = {"快速": {"高"}, "标准": {"高", "中"}, "深度": {"高", "中", "低"}, "测试期最高": {"高", "中", "低"}}


def _state(run_dir):
    return load_json(Path(run_dir) / "state.json", {"尝试次数": {}, "格子结局": {}, "重开": {}, "已处理新方向": []})


def check_reference_items(lists):
    """L2.9:清单检索员读过的参照国热点盘点,每一条都必须进参照国对照表;漏记就拦下。"""
    raw = lists.get("参照国源清单条目", [])
    have = {f"{r.get('参照国')}|{r.get('品类')}" for r in lists.get("参照国对照", [])}
    names = {str(r.get(k, "")) for r in lists.get("参照国对照", []) for k in ("品类", "条目")}
    missing = [x for x in raw if f"{x.get('参照国')}|{x.get('条目')}" not in have and x.get("条目") not in names]
    if missing:
        raise ValueError(f"参照国源清单有 {len(missing)} 条没进对照表:{[m.get('条目') for m in missing[:10]]}")


def split_reference_rows(lists, refs):
    """L2.8:参照国对照按"所在国"分开。所在国不是参照国的条目(如别国的创业公司)不生成参照国缺口,
    转为"参照国外线索"交二阶推演;没写所在国的旧数据照旧当参照国条目。"""
    keep, out = [], []
    for r in lists.get("参照国对照", []):
        c = str(r.get("所在国") or "").strip()
        (keep if not c or c in refs or any(c in x or x in c for x in refs) else out).append(r)
    return keep, out


def check_global_heads(lists, cap=5):
    """L2.12:全球头部公司最多 cap 家,每家写明客观选取依据和与本国市场的关系。"""
    heads = lists.get("全球头部") or []
    p = []
    if len(heads) > cap:
        p.append(f"'全球头部'有 {len(heads)} 家,最多 {cap} 家:按选取依据(营收或份额排名)取前 {cap} 家")
    bad = [h.get("公司") for h in heads if not (h.get("选取依据") and h.get("与本国市场的关系"))]
    if bad:
        p.append(f"'全球头部'这些公司缺'选取依据'(行业排名或年报营收,附来源)或'与本国市场的关系':{bad[:5]}")
    return p


def pending_directions(run, st=None):
    """检索员报告里还没处理过的新方向(每轮都要处理,不只第一轮)。"""
    st = st or _state(run)
    out, seen = [], set(st["已处理新方向"])
    for rep in sorted((Path(run) / "reports").glob("*.json")):
        for n in load_json(rep, {}).get("新方向", []):
            tag = json.dumps(n, ensure_ascii=False)
            if tag[:300] not in seen and tag not in seen:
                seen.add(tag[:300])
                name = n.get("方向", n) if isinstance(n, dict) else n
                out.append({"类型": "新方向", "格子": f"{name}|规模与采用", "说明": tag[:300], "来自": rep.name})
    return out


def generate(run_dir, rnd, keycells=None):
    fw = framework()
    run = Path(run_dir)
    st = _state(run)
    maxt = fw["每格最多尝试"]
    reopen = st.get("重开", {})
    gaps = []

    def open_ok(key, extra=0):
        return st["尝试次数"].get(key, 0) < maxt + extra or key in reopen

    if keycells:  # 按结论补查:只补关键格子(以及链条 × 层次的空、不足子项)
        for k in load_json(keycells, {}).get("关键格子", []):
            key = k["格子"]
            top = str(k.get("重要度") or k.get("重要性") or "") == "最高"  # L6.6:最高重要度多给一次,须换检索角度
            if st["格子结局"].get(key) == "不可达" and key not in reopen:
                continue  # v3 L6.3:取证阶梯走完仍不可达是终局(不计次);网站可达等新线索用 reopen 重开
            if open_ok(key, 1 if top else 0):
                third = top and st["尝试次数"].get(key, 0) >= maxt
                gaps.append({"类型": "关键格子", "格子": key, "说明": k.get("补什么证据", "") +
                             ("(第三次尝试:必须换检索角度——换语言、换来源类型、换相邻主体或反向查证,并在报告写明换了什么)" if third else ""),
                             "依赖形态": k.get("依赖形态", []), "重要度": k.get("重要度", "")})
        # 第二轮排序后才升为类别的新方向,铺面轮已经过去(只查过"规模与采用");
        # 从没尝试过、也没被排为低相关的格子,在补查轮补上
        grid = load_json(run / "grid.json", {"类别": []})
        # L3.13:探针有苗头的类别,每个补查轮最多重开若干个(按已有卡数排),其余留到下一轮
        cap = fw.get("调度", {}).get("补查轮探针重开类别上限", 8)
        done = set(st.get("探针已重开", []))
        cand = [r for r in grid["类别"] if r["类别名"] in st.get("探针有苗头", []) and r["类别名"] not in done]
        cand.sort(key=lambda r: -sum(len(c.get("卡片", [])) for c in r["格子"].values()))
        reopen_now = {r["类别名"] for r in cand[:cap]}
        st["探针已重开"] = sorted(done | reopen_now)
        save_json(run / "state.json", st)
        for row in grid["类别"]:
            for face, cell in row["格子"].items():
                k = f"{row['类别名']}|{face}"
                if cell["状态"] not in ("空", "不足"):
                    continue
                if st["尝试次数"].get(k, 0) == 0 and k not in st["格子结局"]:
                    gaps.append({"类型": "未查过的新类别", "格子": f"{row['类别名']}|{face}",
                                 "说明": f"新方向升级的新升类别,还没查过。必备内容:{fw['面的必备内容'][face]}"})
                elif row["类别名"] in reopen_now and open_ok(k):
                    # 整类被排低、探针发现苗头:这一类的格子照常补(探针不占尝试次数)
                    gaps.append({"类型": "探针有苗头", "格子": k,
                                 "说明": f"整类曾被排为低,探针找到苗头。必备内容:{fw['面的必备内容'][face]}"})
        # 每一轮报告里的新方向都要处理(以前补查轮不读,回测六有 31 个新方向从未处理)
        gaps += pending_directions(run, st)
    else:
        grid = load_json(run / "grid.json", {"类别": []})
        for row in grid["类别"]:
            for face, cell in row["格子"].items():
                key = f"{row['类别名']}|{face}"
                if cell["状态"] in ("空", "不足") and open_ok(key):
                    hint = "(上一轮探针有苗头)" if row["类别名"] in st.get("探针有苗头", []) else ""
                    gaps.append({"类型": "格子", "格子": key, "状态": cell["状态"], "已有卡": cell["卡片"][:8],
                                 "说明": f"{hint}必备内容:{fw['面的必备内容'][face]}"})
        if rnd == 1:
            lists = load_json(run / "lists.json", {})
            check_reference_items(lists)
            # L2.14、L3.13:核对表里"无对应"的项,放一个探针
            for d in lists.get("大类核对", []):
                if str(d.get("状态", "")).startswith("无对应"):
                    gaps.append({"类型": "大类探针", "格子": f"{d.get('大类')}|规模与采用",
                                 "说明": "清单里没有对应这一核对项的类别。只搜 1 次:截止日以前本国这一大类里有没有"
                                         "新出现或快速增长的商业形态;格子结果写'有苗头'或'无苗头',有苗头时写出是什么形态"})
            refs = load_json(run / "registry.json", {}).get("参照国", []) or []
            keep, out = split_reference_rows(lists, refs)
            st["参照国外线索"] = [{"品类": r.get("品类"), "所在国": r.get("所在国"), "来源清单": r.get("来源清单")}
                                for r in out]
            for h in (lists.get("全球头部") or [])[:5]:
                gaps.append({"类型": "全球头部", "格子": f"全球头部:{h.get('公司')}|主要玩家与格局",
                             "说明": f"这家全球头部公司截止日以前在本国市场的动作与规模(已知关系:{h.get('与本国市场的关系')});"
                                     "进入、收购、供货、模式被本国公司复制都算;优先年报和监管披露"})
            for r in keep:
                rel = str(r.get("本国有无对应", ""))
                if "有" in rel and "没有" not in rel and "部分" not in rel:  # L3.10:有对应的也要查出一张本国卡
                    gaps.append({"类型": "参照国有对应", "格子": f"{r.get('参照国')}:{r.get('品类')}|规模与采用",
                                 "说明": "本国对应的是哪个品类、截止日以前规模如何;至少一张本国卡"})
                if "没有" in rel or "部分" in rel:  # L3.10:部分对应也生成缺口
                    gaps.append({"类型": "参照国无对应" if "没有" in rel else "参照国部分对应",
                                 "格子": f"{r.get('参照国')}:{r.get('品类')}|规模与采用",
                                 "说明": "检查本国截止日以前是否已有此品类(部分对应的:本国已有的是哪一部分、缺哪一部分),有则写规模与采用;同时列出它的子品类"})
        gaps += pending_directions(run, st)
    cl = load_json(run / "chain_level.json", {"格子": []})
    for cell in cl["格子"]:
        for sub, s in cell["子项"].items():
            key = f"{cell['格子']}|{sub}"
            # L5.5:"不足"(来源不够,或内容检查不通过退回)的子项和"空"的一样再派,直到尝试上限
            if s in ("空", "不足") and open_ok(key) and st["格子结局"].get(key) not in ("不可达", "低相关未补"):
                why = "(已有卡但来源不够或内容检查不通过,补一手来源、补答清问题的事实)" if s == "不足" else ""
                gaps.append({"类型": "链条×层次", "格子": key, "状态": s,
                             "说明": f"截止日以前、关于本国这一子项的事实,优先一手{why}"})
    for i, g in enumerate(gaps):
        g["序号"] = i
    save_json(run / f"gaps_r{rnd}.json", gaps)
    return gaps


ALWAYS_KEEP = {"链条×层次", "关键格子", "未查过的新类别", "探针有苗头", "大类探针"}


def apply_rank(run_dir, rnd, tier):
    """读取排序员的 gap_rank_rN.json,按检索档位保留要补的缺口;未补的写进 state 的格子结局。
    整个类别都被排为低时,保留它"规模与采用"一格作探针(只搜 1 次,不占尝试次数)。"""
    run = Path(run_dir)
    gaps = load_json(run / f"gaps_r{rnd}.json", [])
    ranks = {r["序号"]: r for r in load_json(run / f"gap_rank_r{rnd}.json", [])}
    keep_levels = TIER_KEEP[tier]
    st = _state(run)
    keep, low = [], []
    unranked = []
    for g in gaps:
        lvl = ranks.get(g["序号"], {}).get("优先级")
        if lvl not in ("高", "中", "低"):
            # v3 L3.5:没排到的不再默认按"高"(排序任务已打回补排);补派用完仍没排的记"未排",
            # 按"中"决定补不补、排在已排的高、中之后,序号记进 state 交复盘
            lvl = "未排"
            unranked.append(g["序号"])
        g["优先级"] = lvl
        # L3.7:链条 × 层次是必查表,不受检索档位过滤;关键格子等补查轮缺口也不过滤;排序只决定先后
        if g["类型"] in ALWAYS_KEEP or (lvl if lvl != "未排" else "中") in keep_levels:
            keep.append(g)
            st["格子结局"].pop(g["格子"], None)
        else:
            low.append(g)
    order = {"高": 0, "中": 1, "未排": 1.5, "低": 2}
    keep.sort(key=lambda g: order.get(g["优先级"], 0))
    if unranked:
        st.setdefault("未排序缺口", {})[str(rnd)] = unranked
    for g in low:
        if g["类型"] in ("格子", "链条×层次"):
            st["格子结局"][g["格子"]] = "低相关未补"
    # L3.13:整类被排低的类别放一个探针
    kept_cats = {g["格子"].split("|")[0] for g in keep}
    grid = {r["类别名"]: r for r in load_json(run / "grid.json", {"类别": []})["类别"]}
    probed = set()
    for g in low:
        cat = g["格子"].split("|")[0]
        row = grid.get(cat)
        if g["类型"] != "格子" or cat in kept_cats or cat in probed or not row or row.get("类型") == "力量":
            continue
        if row["格子"].get("规模与采用", {}).get("状态") == "满足":
            continue
        probed.add(cat)
        keep.append({"类型": "探针", "格子": f"{cat}|规模与采用", "优先级": "探针",
                     "说明": "整类被排为低。只搜 1 次:截止日以前有没有规模、增速或新玩家的苗头。"
                             "报告的格子结果写'有苗头'或'无苗头'加一句话;有苗头的,程序会在后面照常补这一类"})
    probed |= {g["格子"].split("|")[0] for g in keep if g["类型"] == "大类探针"}
    st.setdefault("探针", {}).update({c: rnd for c in probed})
    for c in probed:
        st["格子结局"].pop(f"{c}|规模与采用", None)
    save_json(run / "state.json", st)
    save_json(run / f"gaps_r{rnd}_keep.json", keep)
    return keep, low


def probe_results(run_dir, rnd):
    """读本轮探针的报告:写了'有苗头'的类别记进 state 的'探针有苗头'。"""
    run = Path(run_dir)
    st = _state(run)
    cats = {c for c, r in st.get("探针", {}).items() if r == rnd}
    hit = []
    for rep in sorted((run / "reports").glob(f"R{rnd}[0-9][0-9].json")):
        res_all = load_json(rep, {}).get("格子结果") or {}
        if isinstance(res_all, list):  # 有的检索员写成 [{"格子":..,"结果":..}]
            res_all = {str(x.get("格子", "")): x for x in res_all if isinstance(x, dict)}
        for cell, res in res_all.items():
            cat = str(cell).split("|")[0].strip()
            text = json.dumps(res, ensure_ascii=False)
            if cat in cats and "有苗头" in text and "无苗头" not in text:
                hit.append(cat)
    lists = load_json(run / "lists.json", {"类别": []})
    names = {c["类别名"] for c in lists["类别"]}
    new = [c for c in set(hit) if c not in names]  # 大类探针有苗头:这一大类升为类别,下一轮照常补
    if new:
        lists["类别"] += [{"类别名": c, "类型": "类别", "出处": ["核对表探针"]} for c in sorted(new)]
        save_json(run / "lists.json", lists)
        record_new_categories(st, rnd, sorted(new), lists)
    st["探针有苗头"] = sorted(set(st.get("探针有苗头", [])) | set(hit))
    # 有苗头的类别重新打开:去掉"低相关未补"的结局,下一轮照常生成缺口
    for k in [k for k in st["格子结局"] if k.split("|")[0] in set(hit)]:
        st["格子结局"].pop(k, None)
    save_json(run / "state.json", st)
    return sorted(set(hit))


def promote_directions(run_dir, rnd):
    """排序为高、中的新方向升为类别(或力量),其余记录在案。"""
    run = Path(run_dir)
    gaps = {g["序号"]: g for g in load_json(run / f"gaps_r{rnd}.json", [])}
    lists = load_json(run / "lists.json", {"类别": []})
    names = {c["类别名"] for c in lists["类别"]}
    st = _state(run)
    added = []
    ranks = load_json(run / f"gap_rank_r{rnd}.json", [])
    # 先处理非"合并"项,再把"合并"项并到它指向的方向(那个方向此时已是类别或子项)
    ranks = sorted(ranks, key=lambda r: r.get("归属") == "合并")
    resolved = {}  # 本轮新方向名 → 它最终归到的类别名
    new_cats = []
    for r in ranks:
        g = gaps.get(r["序号"])
        if not g or g["类型"] != "新方向":
            continue
        st["已处理新方向"].append(g["说明"])
        name = g["格子"].split("|")[0]
        if r.get("优先级") not in ("高", "中") or name in names:
            continue
        # L3.12:先判归属。子项挂到已有类别下,不新增格子;力量不进类别 × 面
        kind = r.get("归属") or ("力量" if r.get("类别或力量") == "力量" else "新类别")
        parent = r.get("所属类别")
        if kind == "合并":  # 并到另一个新方向:跟着那个方向最终归到的类别走
            kind, parent = "子项", resolved.get(parent, parent)
        if kind == "子项" and parent in names:
            resolved[name] = parent
            for c in lists["类别"]:
                if c["类别名"] == parent:
                    c.setdefault("子品类", [])
                    c["子品类"] = (c["子品类"] if isinstance(c["子品类"], list) else [c["子品类"]]) + [name]
            added.append(f"{name} → 子项:{parent}")
        else:
            lists["类别"].append({"类别名": name, "类型": "力量" if kind == "力量" else "类别",
                                 "出处": ["新方向:" + g.get("来自", "")]})
            names.add(name)
            resolved[name] = name
            added.append(name)
            if kind != "力量":
                new_cats.append(name)
    record_new_categories(st, rnd, new_cats, lists)
    save_json(run / "lists.json", lists)
    save_json(run / "state.json", st)
    return added


def record_new_categories(st, rnd, names, lists):
    """L6.2:记下本轮新增的类别(排为高、中的新方向升为类别,探针有苗头升为类别),停止判定的范围层据此判封口。"""
    if not names:
        return
    n_now = sum(1 for c in lists.get("类别", []) if c.get("类型", "类别") != "力量")
    st.setdefault("新增类别记录", []).append({"轮次": rnd, "新增": list(names), "已有": n_now - len(names)})


def dispatch(run_dir, rnd, registry, cap=12, focus="", gap_file=None):
    """按类别把缺口切成任务单,每份不超过 cap 个格子;生成说明并记一次尝试。"""
    run = Path(run_dir)
    gaps = load_json(gap_file or (run / f"gaps_r{rnd}_keep.json"), None)
    if gaps is None:
        gaps = load_json(run / f"gaps_r{rnd}.json", [])
    st = _state(run)
    # L4.15:高优先级格子(关键格子重要度最高 / 高同样)每份少装,每格约 2 次检索;其余每份 cap 格
    hcap = framework().get("调度", {}).get("高优先级每份最多格子", max(cap // 2, 1))

    def is_high(g):
        return g.get("优先级") == "高" or str(g.get("重要度", "")) in ("最高", "高")

    def pack(items, size):
        groups, order = {}, []
        for g in items:
            cat = g["格子"].split("|")[0]
            if cat not in groups:
                order.append(cat)
            groups.setdefault(cat, []).append(g)
        out, cur = [], []
        for cat in order:
            if cur and len(cur) + len(groups[cat]) > size:  # 同一类别尽量放在一份里
                out.append(cur)
                cur = []
            for g in groups[cat]:
                if len(cur) >= size:
                    out.append(cur)
                    cur = []
                cur.append(g)
        if cur:
            out.append(cur)
        return out

    chunks = pack([g for g in gaps if is_high(g)], hcap) + pack([g for g in gaps if not is_high(g)], cap)
    plan = []
    # L6.3 查无核对、L6.5 新线索:记下每格这次尝试的轮次、任务、当时已有的卡与子品类
    from .process_checks import attempt_snapshot
    snap = attempt_snapshot(run, [g["格子"] for g in gaps if g["类型"] not in ("探针", "大类探针")], rnd, "")
    for i, ch in enumerate(chunks, 1):
        pre = f"R{rnd}{i:02d}"
        for g in ch:
            if g["格子"] in snap:
                st.setdefault("尝试记录", {}).setdefault(g["格子"], []).append({**snap[g["格子"]], "任务": pre})
        lines = []
        for g in ch:
            s = f"- [{g['类型']}] {g['格子']}"
            if g.get("已有卡"):
                s += f"(已有卡:{', '.join(g['已有卡'])})"
            if g.get("说明"):
                s += f"\n  {g['说明']}"
            before = _last_try(run, st, g["格子"], pre)
            if before:  # L6.3:第二次尝试换方法——附上一次的结果与检索角度,要求换路径、可用替代来源
                s += f"\n  上次已试({before}),不要重复这些路径;换来源类型或用替代来源(L4.14),口径写清"
            lines.append(s)
            if g["类型"] not in ("探针", "大类探针"):  # 探针不占尝试次数
                st["尝试次数"][g["格子"]] = st["尝试次数"].get(g["格子"], 0) + 1
            st["重开"].pop(g["格子"], None)
        extra = {"轮次": rnd, "任务格子": "\n".join(lines), "前缀": pre, "本轮重点": focus or "无",
                 "卡片格式": "文件:card_format.md"}
        briefs.write(run, "retriever.md", f"{pre}.md", registry, extra)
        plan.append({"前缀": pre, "格子数": len(ch)})
    save_json(run / "state.json", st)
    save_json(run / f"plan_r{rnd}.json", plan)
    return plan


def _last_try(run, st, cell, now):
    """这个格子上一次派查的任务里,检索员写的结果与检索角度(一句话);没有返回空串。"""
    recs = [r for r in (st.get("尝试记录") or {}).get(cell, []) if r.get("任务") and r.get("任务") != now]
    if not recs:
        return ""
    task = recs[-1]["任务"]
    rep = load_json(Path(run) / "reports" / f"{task}.json", {}) or {}
    res = rep.get("格子结果")
    got = res.get(cell) if isinstance(res, dict) else next(
        (x for x in res or [] if isinstance(x, dict) and x.get("格子") == cell), None) if isinstance(res, list) else None
    ang = (rep.get("查无角度") or {}).get(cell) if isinstance(rep.get("查无角度"), dict) else None
    text = "；".join(str(x) for x in (got, ang) if x)
    return f"{task}:{text[:240]}" if text else task


def valid_cells(run_dir):
    """覆盖表里真实存在的格子名:类别|面、参照国:品类|规模与采用、链条|层次、链条|层次|子项。"""
    run = Path(run_dir)
    out = set()
    for row in load_json(run / "grid.json", {"类别": []})["类别"]:
        out.update(f"{row['类别名']}|{f}" for f in row["格子"])
    lists = load_json(run / "lists.json", {})
    for r in lists.get("参照国对照", []):
        out.add(f"{r.get('参照国')}:{r.get('品类')}|规模与采用")
    for h in lists.get("全球头部") or []:
        out.add(f"全球头部:{h.get('公司')}|主要玩家与格局")
    for c in load_json(run / "chain_level.json", {"格子": []})["格子"]:
        out.add(c["格子"])
        out.update(f"{c['格子']}|{s}" for s in c["子项"])
    return out


def _cell_list(x):
    """关键格子的"格子"可以是列表;旧写法用 / 或 、拼在一个字符串里的也拆开。"""
    items = x if isinstance(x, list) else re.split(r"\s+/\s+|;|;", str(x or ""))
    return [re.sub(r"^链条\|", "", str(i).strip()) for i in items if str(i).strip()]


def check_keycells(run_dir, data):
    """L7.3:一个形态可以依赖多个格子,但每个格子名都必须是覆盖表里存在的单个格子。返回问题列表。"""
    ok = valid_cells(run_dir)
    bad = []
    for k in (data or {}).get("关键格子", []):
        for c in _cell_list(k.get("格子")):
            if c not in ok:
                near = difflib.get_close_matches(c, list(ok), n=1, cutoff=0.4)
                bad.append(f"{c}" + (f"(最接近的是:{near[0]})" if near else ""))
    return bad


def normalize_keycells(run_dir, path):
    """把关键格子按单个格子展开:同一格子出现多次时合并依赖形态、取最高重要度;不存在的格子丢掉并记下。"""
    data = load_json(path, {}) or {}
    ok = valid_cells(run_dir)
    rank = {"最高": 0, "高": 1, "中": 2}
    merged, dropped = {}, []
    for k in data.get("关键格子", []):
        dep = k.get("依赖形态") or ([k["形态"]] if k.get("形态") else [])
        dep = dep if isinstance(dep, list) else [dep]
        for c in _cell_list(k.get("格子")):
            if c not in ok:
                dropped.append(c)
                continue
            m = merged.setdefault(c, {**{x: y for x, y in k.items() if x != "格子"}, "格子": c, "依赖形态": []})
            m["依赖形态"] = sorted(set(m["依赖形态"]) | set(map(str, dep)))
            imp = str(k.get("重要度") or k.get("重要性") or "中")
            if rank.get(imp, 3) < rank.get(str(m.get("重要度", "中")), 3):
                m["重要度"] = imp
            if k.get("补什么证据") and k["补什么证据"] not in str(m.get("补什么证据", "")):
                m["补什么证据"] = f"{m.get('补什么证据', '')};{k['补什么证据']}".strip(";")
    if "原始条目" not in data:
        data["原始条目"] = data.get("关键格子", [])
    data["关键格子"] = list(merged.values())
    data["丢弃的格子名"] = dropped
    save_json(path, data)
    return data, dropped


def missing_scan_inputs(run_dir, max_cards=150):
    """L8.4:给二阶推演的遗漏必查清单——参照国对照条目、还没处理的新方向、
    不属于任何类别的商业形态卡(B 链)。二阶推演对每条交代去向(可以成组交代)。"""
    run = Path(run_dir)
    lists = load_json(run / "lists.json", {})
    grid = load_json(run / "grid.json", {"类别": [], "参照国条目": {}})
    cats = {r["类别名"] for r in grid["类别"]}
    ref_cards = grid.get("参照国条目", {})
    ref = [{"参照国": r.get("参照国"), "品类": r.get("品类"), "本国有无对应": r.get("本国有无对应"),
            "本国卡数": len(ref_cards.get(f"{r.get('参照国')}:{r.get('品类')}", {}).get("卡片", []))}
           for r in lists.get("参照国对照", [])]
    nocat = []
    for c in load_json(run / "cards_all.json", []):
        chains = c.get("链条") if isinstance(c.get("链条"), list) else [c.get("链条")]
        if any(str(x).split("|")[0] in cats for x in (c.get("格子") or [])) or "B商业形态" not in chains:
            continue
        if c.get("事后资料") == "是":
            continue
        nocat.append({"id": c.get("id"), "事实": str(c.get("事实", ""))[:90]})
    refs = load_json(run / "registry.json", {}).get("参照国", []) or []
    keep, outside = split_reference_rows(lists, refs)
    names = {f"{r.get('参照国')}|{r.get('品类')}" for r in keep}
    ref = [x for x in ref if f"{x['参照国']}|{x['品类']}" in names]
    heads = grid.get("全球头部条目", {})
    glob = [{"公司": h.get("公司"), "与本国市场的关系": h.get("与本国市场的关系"),
             "本国卡数": len(heads.get(f"全球头部:{h.get('公司')}", {}).get("卡片", []))}
            for h in lists.get("全球头部") or []]
    out = {"参照国对照条目": ref, "全球头部": glob,
           "参照国外线索": [{"品类": r.get("品类"), "所在国": r.get("所在国")} for r in outside],
           "未处理的新方向": [json.loads(g["说明"]) if g["说明"].startswith("{") and
                                                   g["说明"].endswith("}") else g["说明"]
                                                   for g in pending_directions(run)],
           "不属于任何类别的商业形态卡": nocat[:max_cards], "未列出的卡数": max(len(nocat) - max_cards, 0)}
    save_json(run / "missing_scan.json", out)
    return out


def reopen(run_dir, key, clue):
    """已查满次数的格子出现新线索时重开,并记录线索。"""
    run = Path(run_dir)
    st = _state(run)
    st["重开"][key] = clue
    st["格子结局"].pop(key, None)
    save_json(run / "state.json", st)


def _result_text(res):
    if isinstance(res, dict):
        return str(res.get("结果") or res.get("状态") or res.get("结论") or json.dumps(res, ensure_ascii=False))
    return str(res)


def unreachable_results(run_dir, rnd):
    """v3 L6.3、L4.25 第 ⑦ 级:本轮检索报告里格子结果写"不可达"的,这次派单不计尝试次数,
    格子结局记"不可达"(写明网站);以后有新线索(如原来打不开的网站可达)用 reopen 重开。返回这些格子。"""
    run = Path(run_dir)
    st = _state(run)
    st.setdefault("不可达", {})
    hit = []
    for rep in sorted((run / "reports").glob(f"R{rnd}[0-9][0-9].json")):
        res_all = load_json(rep, {}).get("格子结果") or {}
        if isinstance(res_all, list):
            res_all = {str(x.get("格子", "")): x for x in res_all if isinstance(x, dict)}
        for cell, res in res_all.items():
            cell = re.sub(r"^\[[^\]]*\]\s*", "", str(cell)).strip()
            text = _result_text(res).strip()
            if not text.startswith("不可达") or cell not in st["尝试次数"]:
                continue
            if st["尝试次数"][cell] > 0:
                st["尝试次数"][cell] -= 1
            st["格子结局"][cell] = "不可达"
            st["不可达"][cell] = {"轮次": rnd, "报告": rep.stem, "说明": json.dumps(res, ensure_ascii=False)[:200]}
            hit.append(cell)
    save_json(run / "state.json", st)
    return hit
