"""摘要卡核实(v3 L4.9、L5.3、L5.8、L10.16)。

摘要卡 = 只看过检索摘要、没打开原文的卡("原文核对"为"否";旧卡按备注推断,见 common.is_summary)。
它可信度初评只能标"低",不计入达标。每轮合并后,程序挑两类摘要卡,下一轮派核实任务(大模型检索员):
  1. 被关键格子引用的(卡所在的格子是关键格子);
  2. 所在格子差一点达标的(把摘要卡算上就达标)。
核实结果写在 reports/V<轮><序>.json 的"核实结果"里,合并时由 apply_results 写回原卡:
已核实的"原文核对"改"是",按原文改写事实与可信度初评;核实不到的保留为摘要卡、记一次核实,不再重复派。
反方补查、定稿后补查之后没有下一轮,它们的新摘要卡不派核实;推演定稿时仍作主依据的摘要卡由 main_evidence 标出。

  python3 -m tuiyan.verify 候选 runs/<名> [--轮次 N]          # 现在会被挑出的摘要卡(不派发)
  python3 -m tuiyan.verify 主依据 runs/<名> deduction_A_report.json   # 仍作主依据的摘要卡(反方与报告复核用)
  python3 -m tuiyan.verify 更新候选 runs/<名> [--轮次 N]       # 现在会被挑出派"更新数据"的过时卡(不派发;L4.19)
"""
import argparse
import json
from pathlib import Path

from . import briefs
from .common import framework, is_summary, load_json, load_jsonl, save_json
from .gaps import _cell_list

PREFIX = "V"
# 核实后可按原文改写的字段;id、归格、标签不动
EDITABLE = ["事实", "发生时间", "发布日期", "主体", "地区", "数值", "数据期", "发布频率", "最新一期核对", "来源", "来源名称",
            "来源类型", "来源立场", "可信度初评", "候选关系"]
RESULTS = ("已核实", "核实不到")


def _state(run):
    return load_json(Path(run) / "state.json", {}) or {}


def _cell_cards(run, cards):
    """覆盖表里每个格子名 → 卡 id。类别|面、参照国条目|面、全球头部|面、链条|层次、链条|层次|子项。"""
    run = Path(run)
    out = {}
    g = load_json(run / "grid.json", {"类别": []}) or {"类别": []}
    for row in g.get("类别", []):
        for face, cell in row["格子"].items():
            out[f"{row['类别名']}|{face}"] = cell.get("卡片", [])
    for sec, face in (("参照国条目", "规模与采用"), ("全球头部条目", "主要玩家与格局")):
        for k, v in (g.get(sec) or {}).items():
            out[f"{k}|{face}"] = v.get("卡片", [])
    fw = framework()
    for key, subs in fw["链条×层次必查表"].items():
        out.setdefault(key, [])
        for s in subs:
            out.setdefault(f"{key}|{s}", [])
    for c in cards:
        chains = c.get("链条") or []
        chains = [chains] if isinstance(chains, str) else chains
        sub = c.get("子项")
        subs = [sub] if isinstance(sub, str) else (sub or [])
        for ch in chains:
            key = f"{ch}|{c.get('层次')}"
            if key in fw["链条×层次必查表"]:
                out[key].append(c["id"])
                for s in subs:
                    if f"{key}|{s}" in out:
                        out[f"{key}|{s}"].append(c["id"])
    return out


def _keycell_names(run, rnd):
    """到本轮为止所有关键格子(keycells_r*.json,轮次 ≤ rnd)的单个格子名。"""
    names = []
    for f in sorted(Path(run).glob("keycells_r*.json")):
        try:
            n = int(f.stem.split("_r")[-1])
        except ValueError:
            continue
        if n > rnd:
            continue
        for k in (load_json(f, {}) or {}).get("关键格子", []):
            names += [c for c in _cell_list(k.get("格子")) if c not in names]
    return names


def _near_cells(run):
    """差一点达标的格子(grid._status 标了"算上摘要卡可达标")→ 其中的摘要卡。"""
    run = Path(run)
    out = {}
    g = load_json(run / "grid.json", {"类别": []}) or {"类别": []}
    for row in g.get("类别", []):
        for face, cell in row["格子"].items():
            if cell.get("算上摘要卡可达标"):
                out[f"{row['类别名']}|{face}"] = cell.get("摘要卡", [])
    for sec in ("参照国条目", "全球头部条目"):
        for k, v in (g.get(sec) or {}).items():
            if v.get("算上摘要卡可达标"):
                out[k] = v.get("摘要卡", [])
    for cell in (load_json(run / "chain_level.json", {"格子": []}) or {"格子": []}).get("格子", []):
        if cell.get("算上摘要卡可达标"):
            out[cell["格子"]] = cell.get("摘要卡", [])
    return out


def candidates(run, rnd):
    """本轮要派核实的摘要卡:[{id, 理由, 格子}],关键格子引用的在前。已派过核实的、事后资料、
    反方卡(X)与二阶推演卡(S)、核实任务自己新写的卡(V)不再挑。"""
    run = Path(run)
    cards = load_json(run / "cards_all.json", []) or []
    cmap = {c.get("id"): c for c in cards}
    sent = _state(run).get("核实已派", {})

    def ok(cid):
        c = cmap.get(cid)
        return (c is not None and is_summary(c) and c.get("事后资料") != "是" and cid not in sent
                and not str(cid).startswith(("X", "S", PREFIX)))

    picked = {}
    cell_cards = _cell_cards(run, cards)
    for k in _keycell_names(run, rnd):
        for cid in cell_cards.get(k, []):
            if ok(cid):
                picked.setdefault(cid, {"id": cid, "理由": "关键格子引用", "格子": k})
    for k, ids in _near_cells(run).items():
        for cid in ids:
            if ok(cid):
                picked.setdefault(cid, {"id": cid, "理由": "所在格子差一点达标", "格子": k})
    return list(picked.values())


def _card_line(c):
    keep = {k: c.get(k) for k in ("id", "事实", "数值", "数据期", "发布频率", "最新一期核对", "发生时间", "发布日期", "来源",
                                   "来源名称", "来源类型", "格子", "子项", "链条", "层次", "可信度初评", "备注")
            if c.get(k) not in (None, "", [])}
    return json.dumps(keep, ensure_ascii=False)


def dispatch(run, rnd, registry, size=10):
    """挑卡、按每份最多 size 张切成核实任务、写说明,并在 state.json 记"核实已派"(每张卡只派一次)。
    返回 [{前缀, 卡片:[id]}]。"""
    run = Path(run)
    todo = candidates(run, rnd)
    cmap = {c.get("id"): c for c in load_json(run / "cards_all.json", []) or []}
    st = _state(run)
    sent = st.setdefault("核实已派", {})
    plan = []
    for i in range(0, len(todo), max(size, 1)):
        chunk = todo[i:i + size]
        pre = f"{PREFIX}{rnd}{len(plan) + 1:02d}"
        lines = [f"- [{x['理由']}:{x['格子']}] {_card_line(cmap[x['id']])}" for x in chunk]
        briefs.write(run, "verifier.md", f"{pre}.md", registry,
                     {"轮次": rnd, "前缀": pre, "核实卡片": "\n".join(lines),
                      "检索上限": framework().get("调度", {}).get("每份检索最多次数", 12),
                      "卡片格式": "文件:card_format.md"})
        for x in chunk:
            sent[x["id"]] = pre
        plan.append({"前缀": pre, "卡片": [x["id"] for x in chunk], "理由": {x["id"]: x["理由"] for x in chunk}})
    save_json(run / "state.json", st)
    save_json(run / f"verify_r{rnd}.json", plan)
    return plan


def apply_results(run, cards):
    """把 reports/V*.json 的核实结果写回原卡(在 cards.load_all 里调用;原卡文件不动,改的是合并结果)。"""
    rep_dir = Path(run) / "reports"
    if not rep_dir.exists():
        return cards
    cmap = {}
    for c in cards:
        cmap.setdefault(c.get("id"), c)
    for rep in sorted(rep_dir.glob(f"{PREFIX}[0-9]*.json")):
        for r in (load_json(rep, {}) or {}).get("核实结果", []) or []:
            c = cmap.get(r.get("id")) if isinstance(r, dict) else None
            if c is None:
                continue
            res = str(r.get("结果", ""))
            if res.startswith("已核实"):
                if r.get("事实") and r["事实"] != c.get("事实"):
                    c.setdefault("核实前事实", c.get("事实"))
                for k in EDITABLE:
                    if r.get(k) not in (None, ""):
                        c[k] = r[k]
                if r.get("原文网址") and not r.get("来源"):
                    c["来源"] = r["原文网址"]
                c["原文核对"] = "是"
                c["核实"] = f"已核实({rep.stem})"
                note = f"程序:{rep.stem} 核实,原文核对改是" + (f";{r['说明']}" if r.get("说明") else "")
                c["备注"] = f"{c.get('备注') or ''};{note}".strip(";")
            elif res.startswith("核实不到"):
                c["原文核对"] = "否"
                c["核实"] = f"核实不到({rep.stem})"
                if r.get("说明"):
                    c["备注"] = f"{c.get('备注') or ''};核实不到:{r['说明']}".strip(";")
    return cards


def verified_ids(run, rnd):
    """本轮核实任务改过的卡(给稳定性检查当"本轮新卡"看)。"""
    out = []
    for rep in sorted((Path(run) / "reports").glob(f"{PREFIX}{rnd}[0-9][0-9].json")):
        out += [r.get("id") for r in (load_json(rep, {}) or {}).get("核实结果", []) or []
                if isinstance(r, dict) and str(r.get("结果", "")).startswith("已核实")]
    return out


def validate(run, job, echo_check):
    """核实任务的输出校验。返回 (问题列表, 能否凑合用)。"""
    run = Path(run)
    wd = Path(job["工作目录"])
    p = wd / job["输出"][0]
    if not p.exists():
        return [f"缺文件 {p.name}"], False
    try:
        rep = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [f"{p.name} 不是合法 JSON:{e}"], False
    res = rep.get("核实结果") if isinstance(rep, dict) else None
    if not isinstance(res, list):
        return ["报告缺'核实结果'数组"], False
    probs = []
    got = {r.get("id") for r in res if isinstance(r, dict)}
    miss = [i for i in job.get("核实卡", []) if i not in got]
    if miss:
        probs.append(f"这些卡没有核实结果(每张都要写'已核实'或'核实不到'):{miss[:8]}")
    bad = [r.get("id") for r in res if isinstance(r, dict) and not str(r.get("结果", "")).startswith(RESULTS)]
    if bad:
        probs.append(f"'结果'只能是 已核实 / 核实不到:{bad[:5]}")
    nosrc = [r.get("id") for r in res if isinstance(r, dict) and str(r.get("结果", "")).startswith("已核实")
             and not (r.get("来源") or r.get("原文网址"))]
    if nosrc:
        probs.append(f"已核实的要写'来源'(实际打开的原文网址):{nosrc[:5]}")
    cf = wd / job["输出"][1]
    if cf.exists():
        cs, badl = load_jsonl(cf)
        if badl:
            probs.append(f"{cf.name} 有 {len(badl)} 行不是合法 JSON")
        pre = Path(job["输出"][1]).stem
        wrong = [c.get("id") for c in cs if not str(c.get("id", "")).startswith(pre)]
        if wrong:
            probs.append(f"新卡 id 应以 {pre} 开头:{wrong[:3]}")
        notag = [c.get("id") for c in cs if not (c.get("链条") and c.get("层次") and (c.get("格子") or c.get("子项")))]
        if notag:
            probs.append(f"{len(notag)} 张新卡缺链条、层次,或格子和子项都没有:{notag[:5]}")
    return probs + echo_check(rep), True


# ---------------------------------------------------------------- 更新数据(v3 L4.19、L5.8)
# 每轮合并后,程序挑出不是最新一期的带数值卡(timeliness.stale),下一轮随检索派"更新数据"任务(大模型检索员,
# 说明 updater.md,任务 id U<轮><序>):按取证阶梯找截止日前已公布的最新一期,写成新卡(cards/U<轮><序>.jsonl);
# 旧卡不删,合并时由 apply_updates 标"被更新"并指向新卡,此后不再算当前数据(不计达标,报告引用要交代)。
# 推演定稿后也可追加(orchestrate supplement --更新,L10.14)。

UPREFIX = "U"
UPDATE_RESULTS = ("已更新", "已是最新", "更新不到")


def latest_deduction(run):
    """推演里最新的一份(报告所据版本 > 修订 > 反方后 > 正式推演 > 草稿推演);没有返回 None。"""
    run = Path(run)
    for pat in ("deduction_*_report.json", "deduction_*_rev*.json", "deduction_*_post.json", "deduction_?.json",
                "draft_deduction*.json"):
        fs = sorted(run.glob(pat), key=lambda p: p.stat().st_mtime)
        if fs:
            return fs[-1]
    return None


def _main_refs(ded):
    out = []
    for f in (ded.get("形态") or []) + (ded.get("冲击条件形态") or []):
        refs = f.get("主依据卡片") or f.get("依据卡片") or []
        out += [x for x in ([refs] if isinstance(refs, str) else refs) if isinstance(x, str) and x not in out]
    return out


def update_candidates(run, rnd, ded_file=None, limit=None):
    """本轮要派"更新数据"的卡:[{id, 理由, 格子, 时效}]。优先:推演主依据 → 关键格子 → 差一点达标或不足的格子
    → 其他过时卡(到每轮上限为止)。已派过的、已被更新的、事后资料、更新任务自己写的卡(U)不再挑。"""
    from . import timeliness
    run = Path(run)
    reg = load_json(run / "registry.json", {}) or {}
    cards = load_json(run / "cards_all.json", []) or []
    cmap = {c.get("id"): c for c in cards}
    st = _state(run)
    sent = st.get("更新已派", {})
    vnow = {k for k, v in (st.get("核实已派") or {}).items() if str(v).startswith(f"{PREFIX}{rnd}")}  # 本轮已派核实的不重复派
    cf = timeliness.conf()
    limit = limit if limit is not None else cf.get("更新每轮最多卡数", 60)
    stale = {}

    def ok(cid):
        c = cmap.get(cid)
        if c is None or cid in sent or cid in vnow or c.get("被更新") or c.get("事后资料") == "是" or str(cid).startswith(UPREFIX):
            return False
        if cid not in stale:
            stale[cid] = timeliness.stale(c, reg.get("截止日", ""), cf)
        return bool(stale[cid])

    picked = {}

    def add(cid, why, cell=""):
        if len(picked) < limit and cid not in picked and ok(cid):
            picked[cid] = {"id": cid, "理由": why, "格子": cell, "时效": stale[cid].get("理由", "")}

    ded = ded_file or latest_deduction(run)
    if ded:
        for cid in _main_refs(load_json(Path(run) / Path(ded).name, {}) or {}):
            add(cid, "推演主依据")
    cell_cards = _cell_cards(run, cards)
    for k in _keycell_names(run, rnd):
        for cid in cell_cards.get(k, []):
            add(cid, "关键格子引用", k)
    near = _near_cells(run)
    g = load_json(run / "grid.json", {"类别": []}) or {"类别": []}
    for row in g.get("类别", []):
        for face, cell in row["格子"].items():
            if cell.get("状态") == "不足":
                near.setdefault(f"{row['类别名']}|{face}", cell.get("卡片", []))
    for k, ids in near.items():
        for cid in ids:
            add(cid, "所在格子差一点达标", k)
    for c in cards:
        add(c.get("id"), "其他过时卡")
    return list(picked.values())


def dispatch_updates(run, rnd, registry, size=None, ded_file=None, limit=None):
    """挑卡、按每份最多 size 张切成更新数据任务、写说明,在 state.json 记"更新已派"(每张卡只派一次)。"""
    from . import timeliness
    run = Path(run)
    cf = timeliness.conf()
    size = size or cf.get("更新每份最多卡数", 10)
    todo = update_candidates(run, rnd, ded_file, limit)
    cmap = {c.get("id"): c for c in load_json(run / "cards_all.json", []) or []}
    st = _state(run)
    sent = st.setdefault("更新已派", {})
    plan = []
    for i in range(0, len(todo), max(size, 1)):
        chunk = todo[i:i + size]
        pre = f"{UPREFIX}{rnd}{len(plan) + 1:02d}"
        lines = [f"- [{x['理由']}{(':' + x['格子']) if x['格子'] else ''};{x['时效']}] {_card_line(cmap[x['id']])}"
                 for x in chunk]
        briefs.write(run, "updater.md", f"{pre}.md", registry,
                     {"轮次": rnd, "前缀": pre, "更新卡片": "\n".join(lines),
                      "检索上限": framework().get("调度", {}).get("每份检索最多次数", 12),
                      "卡片格式": "文件:card_format.md"})
        for x in chunk:
            sent[x["id"]] = pre
        plan.append({"前缀": pre, "卡片": [x["id"] for x in chunk], "理由": {x["id"]: x["理由"] for x in chunk}})
    save_json(run / "state.json", st)
    save_json(run / f"update_r{rnd}.json", plan)
    return plan


def _ids(v):
    return [x for x in ([v] if isinstance(v, str) else (v or [])) if isinstance(x, str) and x.strip()]


def apply_updates(run, cards):
    """把 reports/U*.json 的更新结果写回(在 cards.load_all 里调用;原卡文件不动,改的是合并结果):
    已更新 → 旧卡标"被更新"(指向新卡),新卡记"更新自";已是最新 → 旧卡"最新一期核对"写明;更新不到 → 记一次,不再派。"""
    rep_dir = Path(run) / "reports"
    if not rep_dir.exists():
        return cards
    cmap = {}
    for c in cards:
        cmap.setdefault(c.get("id"), c)
    for rep in sorted(rep_dir.glob(f"{UPREFIX}[0-9]*.json")):
        for r in (load_json(rep, {}) or {}).get("更新结果", []) or []:
            c = cmap.get(r.get("id")) if isinstance(r, dict) else None
            if c is None:
                continue
            res = str(r.get("结果", ""))
            for k in ("数据期", "发布频率"):
                if r.get(k) and not c.get(k):
                    c[k] = r[k]
            if res.startswith("已更新"):
                new = [x for x in _ids(r.get("新卡")) if x in cmap]
                if not new:
                    continue
                c["被更新"] = "、".join(new)
                for x in new:
                    cmap[x].setdefault("更新自", c.get("id"))
                note = f"程序:{rep.stem} 更新为 {c['被更新']}" + (f"(最新一期 {r['最新一期']})" if r.get("最新一期") else "") \
                       + ",旧卡留作历史,不再算当前数据"
                c["备注"] = f"{c.get('备注') or ''};{note}".strip(";")
            elif res.startswith("已是最新"):
                chk = str(r.get("最新一期核对") or "").strip()
                c["最新一期核对"] = f"{chk};最新一期即此({rep.stem} 核对)".strip(";")
                c["更新"] = f"已是最新({rep.stem})"
            elif res.startswith("更新不到"):
                c["更新"] = f"更新不到({rep.stem})"
                if r.get("说明"):
                    c["备注"] = f"{c.get('备注') or ''};更新不到:{r['说明']}".strip(";")
    return cards


def updated_ids(run, rnd):
    """本轮更新任务写的新卡(给稳定性检查当本轮新卡看,已在新卡里,这里只用于日志)。"""
    out = []
    for rep in sorted((Path(run) / "reports").glob(f"{UPREFIX}{rnd}[0-9][0-9].json")):
        for r in (load_json(rep, {}) or {}).get("更新结果", []) or []:
            if isinstance(r, dict) and str(r.get("结果", "")).startswith("已更新"):
                out += _ids(r.get("新卡"))
    return out


def validate_update(run, job, echo_check, mode="运行"):
    """更新数据任务的输出校验。返回 (问题列表, 能否凑合用)。"""
    from . import timeliness
    run = Path(run)
    wd = Path(job["工作目录"])
    p = wd / job["输出"][0]
    if not p.exists():
        return [f"缺文件 {p.name}"], False
    try:
        rep = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [f"{p.name} 不是合法 JSON:{e}"], False
    res = rep.get("更新结果") if isinstance(rep, dict) else None
    if not isinstance(res, list):
        return ["报告缺'更新结果'数组"], False
    probs = []
    rows = [r for r in res if isinstance(r, dict)]
    miss = [i for i in job.get("更新卡", []) if i not in {r.get("id") for r in rows}]
    if miss:
        probs.append(f"这些卡没有更新结果(每张都要写 已更新 / 已是最新 / 更新不到):{miss[:8]}")
    bad = [r.get("id") for r in rows if not str(r.get("结果", "")).startswith(UPDATE_RESULTS)]
    if bad:
        probs.append(f"'结果'只能是 已更新 / 已是最新 / 更新不到:{bad[:5]}")
    cf = wd / job["输出"][1]
    cs = load_jsonl(cf)[0] if cf.exists() else []
    have = {c.get("id") for c in cs}
    nonew = [r.get("id") for r in rows if str(r.get("结果", "")).startswith("已更新")
             and not [x for x in _ids(r.get("新卡")) if x in have]]
    if nonew:
        probs.append(f"'已更新'的要在'新卡'里写新卡 id,并把新卡写进 {cf.name}:{nonew[:5]}")
    nochk = [r.get("id") for r in rows if str(r.get("结果", "")).startswith("已是最新") and not r.get("最新一期核对")]
    if nochk:
        probs.append(f"'已是最新'的要写'最新一期核对'(在哪里、哪天查的,最新一期是哪一期):{nochk[:5]}")
    if cs:
        if cf.exists() and load_jsonl(cf)[1]:
            probs.append(f"{cf.name} 有坏行")
        pre = Path(job["输出"][1]).stem
        wrong = [c.get("id") for c in cs if not str(c.get("id", "")).startswith(pre)]
        if wrong:
            probs.append(f"新卡 id 应以 {pre} 开头:{wrong[:3]}")
        notag = [c.get("id") for c in cs if not (c.get("链条") and c.get("层次") and (c.get("格子") or c.get("子项")))]
        if notag:
            probs.append(f"{len(notag)} 张新卡缺链条、层次,或格子和子项都没有(照抄旧卡的标签):{notag[:5]}")
        reg = load_json(run / "registry.json", {}) or {}
        probs += timeliness.card_problems(cs, reg.get("截止日", ""))
    probs += timeliness.assist_problems(rep)
    return probs + echo_check(rep), True


def main_evidence(run, ded_file, save=True):
    """v3 L10.16:推演里仍作主依据的摘要卡。主依据取形态的"主依据卡片",没有这个字段时退回"依据卡片"
    (附录 E 第 3 项补字段后自动改用主依据)。结果写 checks/summary_main_<推演文件>,反方与报告复核据此标出,
    相关判断可信度不超过"低"。"""
    run = Path(run)
    ded = load_json(run / ded_file, {}) or {}
    cmap = {c.get("id"): c for c in load_json(run / "cards_all.json", []) or []}
    for f in (run / "cards").glob("[SXV]*.jsonl") if (run / "cards").exists() else []:
        for c in load_jsonl(f)[0]:
            cmap.setdefault(c.get("id"), c)
    rows = []
    for f in (ded.get("形态") or []) + (ded.get("冲击条件形态") or []):
        refs = f.get("主依据卡片") or f.get("依据卡片") or []
        refs = [refs] if isinstance(refs, str) else refs
        summ = [x for x in refs if isinstance(x, str) and x in cmap and is_summary(cmap[x])]
        if summ:
            rows.append({"形态": f.get("id"), "名称": f.get("名称") or f.get("形态名"), "可信度": f.get("可信度"),
                         "摘要卡": summ, "字段": "主依据卡片" if f.get("主依据卡片") else "依据卡片",
                         "超过低": str(f.get("可信度", "")) not in ("", "低")})
    out = {"推演文件": ded_file, "说明": "仍作主依据的摘要卡:反方和报告复核都要标出,相关判断可信度不超过'低'(v3 L10.16)",
           "形态": rows, "可信度超过低的形态": [r["形态"] for r in rows if r["超过低"]]}
    if save:
        save_json(run / "checks" / f"summary_main_{Path(ded_file).name}", out)
    return out


def main(argv=None):
    p = argparse.ArgumentParser(prog="tuiyan.verify")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("候选"); c.add_argument("run"); c.add_argument("--轮次", type=int, default=99)
    m = sub.add_parser("主依据"); m.add_argument("run"); m.add_argument("推演文件")
    u = sub.add_parser("更新候选"); u.add_argument("run"); u.add_argument("--轮次", type=int, default=99)
    x = p.parse_args(argv)
    if x.cmd == "候选":
        out = candidates(x.run, x.轮次)
    elif x.cmd == "更新候选":
        out = update_candidates(x.run, x.轮次)
    else:
        out = main_evidence(x.run, x.推演文件)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
