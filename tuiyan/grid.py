"""两张覆盖表:类别 × 面,链条 × 层次。全部按卡片标签机械计数,不手改。"""
from pathlib import Path

from .common import framework, is_summary, load_json, norm_source, save_json, split_cells


def _count(cs, firsts):
    srcs = {norm_source(c.get("来源名称")) for c in cs if c.get("来源名称")}
    return len(srcs), sum(c.get("来源类型") in firsts for c in cs)


def _status(card_ids, cmap, fw, informal=False):
    # L4.19:已被更新的旧卡留作历史,不再算当前数据,不计达标(新卡接替)
    pre = [cmap[i] for i in card_ids if i in cmap and cmap[i].get("事后资料") != "是" and not cmap[i].get("被更新")]
    cs = [c for c in pre if not is_summary(c)]  # v3 L5.3:事后资料和摘要卡都不计入达标
    summ = sorted({c["id"] for c in pre if is_summary(c)})
    # 非正规业态(街头摊、湿货市场等)没有公司披露,写明样本与方法的学术调查可计一手
    firsts = set(fw["一手来源类型"]) | (set(fw.get("非正规业态可计一手", [])) if informal else set())
    nsrc, first = _count(cs, firsts)
    need = fw["达标"]
    ok = lambda n, f: n >= need["最少独立来源"] and f >= need["最少一手来源"]
    if ok(nsrc, first):
        st = "满足"
    elif card_ids:
        st = "不足"
    else:
        st = "空"
    out = {"卡片": sorted(set(card_ids)), "独立来源数": nsrc, "一手数": first, "状态": st}
    if summ:
        out["摘要卡"] = summ
        # v3 L5.8:差一点达标 = 把摘要卡算上就达标,其中的摘要卡下一轮派核实
        if st != "满足" and ok(*_count(pre, firsts)):
            out["算上摘要卡可达标"] = True
    return out


def _match(name, names):
    name = name.replace("[新方向]", "").replace("新方向·", "").strip()
    if name in names:
        return name
    hits = [n for n in names if name in n or n in name]
    return hits[0] if len(hits) == 1 else None


def category_grid(run_dir, cards):
    fw = framework()
    lists = load_json(Path(run_dir) / "lists.json", {})
    cats = [c for c in lists.get("类别", []) if c.get("类型", "类别") != "力量"]
    names = [c["类别名"] for c in cats]
    informal = {c["类别名"] for c in cats if str(c.get("非正规", "")).lower() in ("true", "是")}
    forces = [c["类别名"] for c in lists.get("类别", []) if c.get("类型") == "力量"]
    sub_parent = {}
    for c in cats:
        subs = c.get("子品类") or []
        for x in (subs if isinstance(subs, list) else [subs]):
            if isinstance(x, str) and len(x) > 3:
                sub_parent[x] = c["类别名"]
    force_cards = {}
    state = load_json(Path(run_dir) / "state.json", {})
    cmap = {c["id"]: c for c in cards}
    cells = {(n, f): [] for n in names for f in fw["六个面"]}
    unmatched = []
    refs = set(load_json(Path(run_dir) / "registry.json", {}).get("参照国", []) or ["中国", "美国"])
    ref_rows, head_rows = {}, {}
    # 检索员常只写参照国条目的品类原名(不带"美国:"前缀),按品类名认回对照表
    ref_names = {str(r.get("品类", "")).strip(): f"{r.get('参照国')}:{r.get('品类')}"
                 for r in lists.get("参照国对照", []) if r.get("品类")}
    for c in cards:
        for name, face in split_cells(c.get("格子")):
            if face not in fw["六个面"]:
                continue
            subitems = {x for v in fw["链条×层次必查表"].values() for x in v}
            if name in fw["链条"] or name in fw["层次"] or name.split("|")[0] in fw["链条"] or name in subitems:
                continue  # 框架格子的卡由链条 × 层次表计数
            hit = _match(name, names)
            if hit is None:  # L5.6:并入类别(程序值'子项')的新方向,证据记到所属类别的同一面
                par = _match(name, list(sub_parent))
                hit = sub_parent.get(par) if par else None
            if hit is None and _match(name, forces):
                force_cards.setdefault(_match(name, forces), []).append(c["id"])  # 力量的证据,推演时按链条使用
                continue
            if hit is None and name.startswith("全球头部:"):
                head_rows.setdefault(name, []).append(c["id"])  # L2.12:全球头部公司
                continue
            if hit is None and name in ref_names:
                ref_rows.setdefault(ref_names[name], []).append(c["id"])
                continue
            if hit is None and ":" in name and name.split(":")[0] in refs:
                ref_rows.setdefault(name, []).append(c["id"])  # 参照国条目(参照国无对应的核查)
                continue
            if hit is None:
                unmatched.append({"id": c["id"], "格子": f"{name}|{face}"})
                continue
            cells[(hit, face)].append(c["id"])
    grid = {"类别": []}
    counts = {}
    for n in names:
        row = {"类别名": n, "格子": {}}
        for f in fw["六个面"]:
            key = f"{n}|{f}"
            cell = _status(cells[(n, f)], cmap, fw, n in informal)
            cell["尝试次数"] = state.get("尝试次数", {}).get(key, 0)
            outcome = state.get("格子结局", {}).get(key)
            content = state.get("内容检查", {}).get(key)
            if cell["状态"] == "满足" and content == "不通过":
                cell["状态"] = "不足"
                cell["备注"] = "来源够数但内容检查不通过"
            elif cell["状态"] != "满足" and outcome in ("查无", "不可达", "低相关未补"):
                cell["状态"] = outcome
            cell["内容检查"] = content
            row["格子"][f] = cell
            counts[cell["状态"]] = counts.get(cell["状态"], 0) + 1
        grid["类别"].append(row)
    grid["统计"] = counts
    grid["力量"] = {k: sorted(set(v)) for k, v in force_cards.items()}
    grid["参照国条目"] = {k: _status(v, cmap, fw) for k, v in ref_rows.items()}
    grid["全球头部条目"] = {k: _status(v, cmap, fw) for k, v in head_rows.items()}
    grid["未匹配的格子标签"] = unmatched
    save_json(Path(run_dir) / "grid.json", grid)
    return grid


def chain_level_grid(run_dir, cards):
    fw = framework()
    cmap = {c["id"]: c for c in cards}
    table = {}
    for key, subs in fw["链条×层次必查表"].items():
        table[key] = {"格": [], "子项": {s: [] for s in subs}}
    for c in cards:
        chains = c.get("链条") or []
        chains = [chains] if isinstance(chains, str) else chains
        level = c.get("层次")
        for ch in chains:
            key = f"{ch}|{level}"
            if key not in table:
                continue
            table[key]["格"].append(c["id"])
            sub = c.get("子项")
            for s in ([sub] if isinstance(sub, str) else (sub or [])):
                if s in table[key]["子项"]:
                    table[key]["子项"][s].append(c["id"])
    out, counts = {"格子": []}, {}
    checks = load_json(Path(run_dir) / "state.json", {}).get("内容检查", {})
    for key, v in table.items():
        cell = _status(v["格"], cmap, fw)
        cell["格子"] = key
        cell["子项"] = {s: _status(ids, cmap, fw)["状态"] for s, ids in v["子项"].items()}
        # L5.4、L5.5:内容检查不通过的格或子项退回不足
        if cell["状态"] == "满足" and checks.get(f"链条|{key}") == "不通过":
            cell["状态"], cell["备注"] = "不足", "来源够数但内容检查不通过"
        for s in cell["子项"]:
            if cell["子项"][s] == "满足" and checks.get(f"链条|{key}|{s}") == "不通过":
                cell["子项"][s] = "不足"
        out["格子"].append(cell)
        for s, st in cell["子项"].items():
            counts[st] = counts.get(st, 0) + 1
    out["子项统计"] = counts
    save_json(Path(run_dir) / "chain_level.json", out)
    return out
