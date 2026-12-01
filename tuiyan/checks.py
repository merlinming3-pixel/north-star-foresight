"""推演的机械核对:可信度计算与概率核对、主依据、关系边(运行架构 v3 附录 E 第 2、3、4 项)。

  python3 -m tuiyan.checks runs/<名> [deduction_A.json]      # 打印各类问题(不改文件)

规则出处:
- 卡的可信度初评按四项打分(L4.8;数值先用 v2 第 20 节原值):来源类型、离事件多近、独立印证、能否验证各 0–3 分,
  利益相关减 1;合计 9–12 高、6–8 中、0–5 低。卡写了"四项打分"就由程序算,没写的沿用检索员自评。
- 联合概率按形态算(L9.15):"依赖共同前提"里各必要的共同前提的窗口末概率相乘;"不成立"一侧(或方向"不利")取 1 − p;
  "相关前提"里同一组只取其中最低的一项,不直接相乘。
- 联合概率 < 0.35 → 可信度封顶为低(L9.16)。
- 默认可信度(L9.17):起点看主依据卡的可信度初评(多数为高 → 中,多数为中 → 中,多数为低 → 低;
  低与其他档并列时取低);依赖格子达标不到一半降一档;再受联合概率封顶和污染自检封顶(L9.20)。偏离写"可信度理由"。
- 主依据卡片(L9.9、L9.10、L10.16):是依据卡片的子集;回测与灰色区里不能有事后资料卡;
  仍是摘要卡(原文核对 = 否)的,该形态可信度不超过低。
- 双分支(L9.23):每支写"分支概率"(该支窗口末概率)。
- 形态级演进(L9.39)、演进推演交叉两条链条与临界值依据(L9.38)、无卡判断(L9.8)、窗口末值(L9.14)、
  起量指标与"监管不变"引卡(L9.12、L9.28)、迁移已开始须写转移测算(L9.40):附录 E 第 28、29、42–45 项。
- 关系边(L9.41、L9.42):顶层"关系边"(兼容旧键"补充关系边"),五项必填,起点终点只用四种名字,
  每个关键驱动至少连出一条或写进"未连驱动",每个形态的"依据关系边"至少一条能回溯到关键驱动或共同前提。
"""
import json
import re
import sys
from pathlib import Path

from .common import is_summary, load_json

TIERS = ("低", "中", "高")
SCORE_ITEMS = ("来源类型", "离事件多近", "独立印证", "能否验证")
CAP = 0.35            # 联合概率封顶线(L9.16)
TOL = 0.015           # 自报联合概率 / 分支概率与程序复算的允许误差(两位小数的舍入)
DIRECTIONS = ("正", "负")
STRENGTHS = ("强", "中", "弱", "定性")
EDGE_FIELDS = ("起点", "终点", "方向", "强度", "依据卡片")


# ---------------------------------------------------------------- 卡的可信度初评(L4.8)

def _tier(x):
    s = str(x or "").strip()
    return s[0] if s and s[0] in TIERS else None


def card_score(card):
    """按四项打分算可信度初评。返回 (档, 总分);卡没写齐四项打分返回 (None, None)。
    "四项打分": {"来源类型": 0–3, "离事件多近": 0–3, "独立印证": 0–3, "能否验证": 0–3, "利益相关": "是/否"}"""
    s = card.get("四项打分")
    if not isinstance(s, dict):
        return None, None
    vals = []
    for k in SCORE_ITEMS:
        try:
            v = int(s.get(k))
        except (TypeError, ValueError):
            return None, None
        vals.append(min(max(v, 0), 3))
    if card.get("事后资料") == "是":  # 离事件多近:回测中的事后资料记 0
        vals[1] = 0
    total = sum(vals) - (1 if str(s.get("利益相关", "")).strip() in ("是", "True", "true", "1") or s.get("利益相关") is True else 0)
    total = max(total, 0)
    return ("高" if total >= 9 else "中" if total >= 6 else "低"), total


def card_tier(card):
    """卡的可信度初评:摘要卡(原文核对 = 否)只能低(L4.9);写了四项打分按程序算;否则沿用自评。"""
    if is_summary(card):
        return "低"
    t, _ = card_score(card)
    return t or _tier(card.get("可信度初评"))


def score_cards(cards):
    """合并卡片时调用:写了四项打分的卡,可信度初评改为程序算的值,自评不同的记进"可信度自评"。返回改动的卡 id。"""
    changed = []
    for c in cards:
        t, total = card_score(c)
        if t is None:
            continue
        c["四项总分"] = total
        if _tier(c.get("可信度初评")) != t:
            c.setdefault("可信度自评", c.get("可信度初评"))
            c["可信度初评"] = t
            changed.append(c.get("id"))
    return changed


# ---------------------------------------------------------------- 共同前提与联合概率(L9.15、L9.16)

def _num(x):
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*(%)?", str(x or ""))
    if not m:
        return None
    v = float(m.group(1))
    return v / 100 if m.group(2) or v > 1 else v


def premises(ded):
    p = ded.get("共同前提") or {}
    p = p.get("前提", []) if isinstance(p, dict) else p
    return [x for x in p if isinstance(x, dict)] if isinstance(p, list) else []


def premise_probs(ded):
    keys = ("概率", "概率(窗口末)", "概率(窗口末)", "窗口末概率")
    return {str(x.get("id")): _num(next((x[k] for k in keys if x.get(k) not in (None, "")), None))
            for x in premises(ded) if x.get("id")}


PID = re.compile(r"P\d+[A-Za-z]?")


def form_deps(f):
    """形态的必要共同前提:[(前提id, 需要成立?)]。读新字段"依赖共同前提",没有时读旧写法"依赖前提"。
    写法:"P1" / "P11不成立" / {"id"或"前提": "P11", "方向": "不利"} / {"id": "P11", "需要": "不成立"}。
    方向"不利"即形态要求该前提不成立,取 1 − p;注明"不计入 / 非必要 / 部分依赖"的跳过。返回 None 表示两个字段都没有。"""
    raw = f.get("依赖共同前提", f.get("依赖前提"))
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = [] if not PID.search(raw) else [raw]
    out = []
    for x in raw if isinstance(raw, list) else []:
        if re.search(r"不计入|非必要|部分依赖", json.dumps(x, ensure_ascii=False)):
            continue  # 旧写法里标明"部分依赖、不计入联合概率"的不是必要前提
        if isinstance(x, dict):
            m = PID.search(str(x.get("id") or x.get("前提") or ""))
            neg = "不利" in str(x.get("方向", "")) or "不成立" in str(x.get("需要", "")) + str(x.get("id", ""))
        else:
            m = PID.search(str(x))
            neg = bool(re.search(r"不成立|^非|^¬", str(x).strip()))
        if m:
            out.append((m.group(0), not neg))
    return out


def joint_prob(f, probs):
    """按形态复算联合概率。返回 (值, 问题列表);不依赖共同前提的为 1.0。"""
    deps = form_deps(f)
    if deps is None:
        return None, []
    bad, factor = [], {}
    for pid, hold in deps:
        p = probs.get(pid)
        if p is None:
            bad.append(f"{pid}{'' if pid in probs else ' 不在共同前提里'}{' 没有窗口末概率' if pid in probs else ''}")
            continue
        factor[pid] = p if hold else 1 - p
    if bad:
        return None, bad
    groups = f.get("相关前提") or []
    if groups and not any(isinstance(g, list) for g in groups):
        groups = [groups]
    used, val = set(), 1.0
    for g in groups:
        ids = [m for x in (g if isinstance(g, list) else []) for m in PID.findall(str(x)) if m in factor]
        if len(ids) > 1:
            val *= min(factor[i] for i in ids)
            used |= set(ids)
    for pid, v in factor.items():
        if pid not in used:
            val *= v
    return round(val, 4), []


def _stated_joint(f):
    for k in ("联合概率", "前提联合概率"):
        if k in f:
            return _num(f[k]) if not isinstance(f[k], str) or re.match(r"\s*\d", f[k]) else None
    return None


def _creds(f):
    """形态写的全部可信度值(含分时段)。"""
    out = []
    for k, v in f.items():
        if k.startswith("可信度") and k not in ("可信度理由",):
            vals = v.values() if isinstance(v, dict) else [v]
            out += [t for t in map(_tier, vals) if t]
    return out


# ---------------------------------------------------------------- 默认可信度(L9.17)

def main_cards(f):
    """主依据卡片;没写这个字段时退回依据卡片(第二个返回值 False 表示是退回的)。"""
    m = f.get("主依据卡片")
    if isinstance(m, list):
        return [x for x in m if isinstance(x, str)], True
    return [x for x in (f.get("依据卡片") or []) if isinstance(x, str)], False


def cell_status(run_dir):
    """覆盖表里每个格子的状态:{"类别|面" 或 "链条|层次": 状态}。"""
    run = Path(run_dir)
    st = {}
    for r in (load_json(run / "grid.json", {}) or {}).get("类别", []):
        for face, c in (r.get("格子") or {}).items():
            st[f"{r.get('类别名')}|{face}"] = c.get("状态")
    for c in (load_json(run / "chain_level.json", {}) or {}).get("格子", []):
        st[c.get("格子")] = c.get("状态")
        for sub, s in (c.get("子项") or {}).items():
            st[f"{c.get('格子')}|{sub}"] = s
    return st


def _cell_ok(cell, status):
    name = re.sub(r"[((][^()()]*[))]\s*$", "", str(cell)).strip()
    s = status.get(name)
    if s:
        return s == "满足"
    note = str(cell)[len(name):]
    if "未达标" in note or "不足" in note or "空" in note:
        return False
    if "达标" in note or "满足" in note:
        return True
    return None


def default_credibility(f, cmap, status, joint=None):
    """按 L9.17 算默认可信度。返回 (档, 说明)。"""
    ids, _ = main_cards(f)
    tiers = [t for t in (card_tier(cmap[i]) for i in ids if i in cmap) if t]
    n = {t: tiers.count(t) for t in TIERS}
    if not tiers:
        tier, why = "低", ["主依据没有写了可信度初评的卡 → 低"]
    else:
        tier = "低" if n["低"] and n["低"] >= max(n["高"], n["中"]) else "中"
        why = [f"主依据卡 高{n['高']}/中{n['中']}/低{n['低']} → 起步{tier}"]
    cells = f.get("依赖格子") or []
    oks = [x for x in (_cell_ok(c, status) for c in (cells if isinstance(cells, list) else [])) if x is not None]
    if oks and sum(oks) * 2 < len(oks):
        tier = TIERS[max(TIERS.index(tier) - 1, 0)]
        why.append(f"依赖格子达标 {sum(oks)}/{len(oks)} 不到一半 → 降一档为{tier}")
    if joint is not None and joint < CAP:
        tier = "低"
        why.append(f"联合概率 {joint} < {CAP} → 封顶低")
    pol = f.get("污染自检") or {}
    lvl = _tier(pol.get("评级") if isinstance(pol, dict) else pol)
    pre = [i for i in ids if i in cmap and cmap[i].get("事后资料") != "是"]
    if lvl == "高" and not pre:
        tier = "低"
        why.append("污染自检为高且主依据缺截止前卡片 → 封顶低")
    return tier, ";".join(why)


# ---------------------------------------------------------------- 概率核对与主依据(附录 E 第 2、3 项)

def _branch_key(f):
    b = f.get("分支")
    if not b:
        return None, None
    m = re.search(r"(P\d+[A-Za-z]?)\s*(不)?成立", str(b))
    # 不是"P?成立 / 不成立"写法的(如把两支写成一个字典),按原文前 40 字分组,只能查有没有分支概率
    return (m.group(1), not m.group(2)) if m else (str(b)[:40], None)


def branch_probs(ded):
    """双分支:{分支组: [(形态id, 名称, 分支概率)]}。分支概率读"分支概率",没写时按前提概率推(成立 p、不成立 1 − p)。"""
    probs = premise_probs(ded)
    groups = {}
    for f in ded.get("形态", []):
        key, hold = _branch_key(f)
        if key is None:
            continue
        p = _num(f.get("分支概率"))
        if p is None and hold is not None and probs.get(key) is not None:
            p = probs[key] if hold else 1 - probs[key]
        groups.setdefault(key, []).append((f.get("id"), f.get("名称", ""), p))
    return groups


def probability_problems(ded, cards, status=None, mode="运行", post=True):
    """L9.9、L9.10、L9.15–L9.17、L9.19、L9.23、L10.16 的程序核对。返回问题列表(空 = 通过)。
    post=False 时不查主依据里的事后资料卡(总调度 validate 已按依据卡片查过,不重复报)。"""
    cmap = cards if isinstance(cards, dict) else {c.get("id"): c for c in cards}
    status = status or {}
    probs = premise_probs(ded)
    p = []
    noprob = [k for k, v in probs.items() if v is None]
    if noprob:
        p.append(f"共同前提缺窗口末'概率'(0–1 的数):{noprob}")
    for f in ded.get("形态", []):
        fid = f.get("id")
        # 主依据(L9.9、L9.10、L10.16)
        ids, has = main_cards(f)
        if not has:
            p.append(f"{fid} 缺'主依据卡片'(依据卡片里拿掉就不成立的那几张,L9.9)")
        else:
            extra = [i for i in ids if i not in (f.get("依据卡片") or [])]
            if extra:
                p.append(f"{fid} 的主依据卡片不在依据卡片里:{extra[:5]}")
            if not ids:
                p.append(f"{fid} 的主依据卡片是空的:没有卡支撑就写成'推断'并降可信度(L9.8)")
        if post and mode in ("回测", "灰色区"):
            post_ids = [i for i in ids if cmap.get(i, {}).get("事后资料") == "是"]
            if post_ids:
                p.append(f"{fid} 的主依据里有事后资料卡:{post_ids[:5]}(移到'事后资料卡',L9.10)")
        summ = [i for i in ids if i in cmap and is_summary(cmap[i])]
        if summ and any(t != "低" for t in _creds(f)):
            p.append(f"{fid} 的主依据仍有摘要卡 {summ[:5]}(原文核对 = 否),可信度不能超过低(L10.16)")
        # 联合概率(L9.15、L9.16)
        joint, bad = joint_prob(f, probs)
        if form_deps(f) is None:
            p.append(f"{fid} 缺'依赖共同前提'(必要的共同前提 id 列表,不依赖写 [];要求共同前提不成立的写'P?不成立',L9.15)")
        elif bad:
            p.append(f"{fid} 的依赖共同前提读不出概率:{bad}")
        else:
            said = _stated_joint(f)
            if said is not None and abs(said - joint) > TOL:
                p.append(f"{fid} 自报联合概率 {said},按依赖共同前提复算为 {joint}(相关前提写进'相关前提'分组,同组只取最低)")
            if joint < CAP and any(t != "低" for t in _creds(f)):
                p.append(f"{fid} 联合概率 {joint} < {CAP},可信度应封顶为低(L9.16)")
        # 默认可信度(L9.17)
        tier, why = default_credibility(f, cmap, status, joint)
        said = _tier(f.get("默认可信度"))
        if not said:
            p.append(f"{fid} 缺'默认可信度'(程序算得 {tier}:{why})")
        elif said != tier:
            p.append(f"{fid} 默认可信度写{said},按规则应为 {tier}({why})")
        cred = _tier(f.get("可信度") if not isinstance(f.get("可信度"), dict) else None)
        if cred and cred != tier and not str(f.get("可信度理由") or "").strip():
            p.append(f"{fid} 可信度{cred}偏离默认档{tier},缺'可信度理由'(L9.17)")
        # 双分支(L9.23)
        key, hold = _branch_key(f)
        if key is not None:
            bp = _num(f.get("分支概率"))
            if bp is None:
                p.append(f"{fid} 是分支({key}),缺'分支概率'(该支窗口末概率,L9.23;分支写成'P?成立 / P?不成立')")
            elif hold is not None and probs.get(key) is not None:
                want = probs[key] if hold else 1 - probs[key]
                if abs(bp - want) > TOL:
                    p.append(f"{fid} 分支概率 {bp} 与前提 {key} 的概率不符(应为 {round(want, 4)})")
    return p


# ---------------------------------------------------------------- 关系边(附录 E 第 4 项)

def _norm(s):
    s = re.sub(r"\s+", "", str(s or ""))
    s = re.sub(r"[((][^()()]*[))]$", "", s)
    return s.replace("[新方向]", "").replace("新方向·", "")


def edges_of(ded):
    """返回 (关系边列表, 用的键)。新键"关系边",兼容旧键"补充关系边"。"""
    for k in ("关系边", "补充关系边"):
        if isinstance(ded.get(k), list):
            return [e for e in ded[k] if isinstance(e, dict)], k
    return [], None


def node_names(ded, lists):
    """起点终点允许的四种名字:关键驱动(含力量)、类别名、共同前提 id、形态 id。返回 {规范名: 种类}。"""
    out = {}
    for d in (lists or {}).get("关键驱动", []) or []:
        n = d.get("驱动") if isinstance(d, dict) else d
        if n:
            out[_norm(n)] = "关键驱动"
    for c in (lists or {}).get("类别", []) or []:
        n = c.get("类别名")
        if n and _norm(n) not in out:
            out[_norm(n)] = "力量" if c.get("类型") == "力量" else "类别"
    for pid in premise_probs(ded):
        out[_norm(pid)] = "共同前提"
    for f in ded.get("形态", []) + (ded.get("冲击条件形态") or []):
        if f.get("id"):
            out[_norm(f["id"])] = "形态"
    return out


def _node(name, names):
    n = _norm(name)
    m = PID.fullmatch(re.sub(r"(不)?成立$", "", n))
    if m and _norm(m.group(0)) in names:
        return _norm(m.group(0))
    return n if n in names else None


def _edge_ref(e, i):
    return str(e.get("id") or f"#{i + 1}")


def edge_problems(ded, lists, cards):
    """L9.41、L9.42 的程序核对。返回问题列表(空 = 通过)。"""
    cmap = cards if isinstance(cards, dict) else {c.get("id"): c for c in cards}
    edges, key = edges_of(ded)
    names = node_names(ded, lists)
    p = []
    if not edges:
        return ["缺顶层'关系边'(起点、终点、方向、强度、依据卡片五项必填,L9.41)"]
    if key == "补充关系边":
        p.append("关系边写在旧键'补充关系边'里,改用新键'关系边'(程序暂按旧键读)")
    starts, back = set(), {}
    by_id, by_pair = {}, {}
    for i, e in enumerate(edges):
        ref = _edge_ref(e, i)
        lack = [k for k in EDGE_FIELDS if e.get(k) in (None, "") or (k != "依据卡片" and e.get(k) == [])]
        if lack:
            p.append(f"关系边 {ref}({e.get('起点')} → {e.get('终点')})缺 {lack}")
        if e.get("方向") and str(e.get("方向")) not in DIRECTIONS:
            p.append(f"关系边 {ref} 方向写'{e.get('方向')}',只能是 正 / 负")
        if e.get("强度") and str(e.get("强度")) not in STRENGTHS:
            p.append(f"关系边 {ref} 强度写'{e.get('强度')}',只能是 强 / 中 / 弱 / 定性")
        a, b = _node(e.get("起点"), names), _node(e.get("终点"), names)
        for end, v in (("起点", a), ("终点", b)):
            if e.get(end) and v is None:
                p.append(f"关系边 {ref} 的{end}'{e.get(end)}'对不上关键驱动 / 类别名 / 共同前提 id / 形态 id")
        cs = [x for x in (e.get("依据卡片") or []) if isinstance(x, str)]
        miss = [x for x in cs if x not in cmap]
        if miss:
            p.append(f"关系边 {ref} 引用了不存在的卡片:{miss[:5]}")
        if not cs:
            infer = e.get("推断") is True or "推断" in str(e.get("依据类型", "")) + str(e.get("备注", ""))
            if str(e.get("强度")) not in ("弱", "定性") or not infer:
                p.append(f"关系边 {ref} 没有依据卡片:强度只能写弱或定性,并标'推断'(L9.41)")
        if a:
            starts.add(a)
        if a and b:
            back.setdefault(b, set()).add(a)
        if e.get("id"):
            by_id[str(e["id"])] = (a, b)
        by_pair[(_norm(e.get("起点")), _norm(e.get("终点")))] = (a, b)
    # 每个关键驱动至少连出一条(L9.42)
    drivers = {n for n, k in names.items() if k == "关键驱动"}
    unlinked = {_norm(x.get("驱动") if isinstance(x, dict) else x) for x in (ded.get("未连驱动") or [])
                if (x.get("原因") if isinstance(x, dict) else True)}
    for d in sorted(drivers - starts - unlinked):
        p.append(f"关键驱动'{d}'不是任何关系边的起点:连出去,或写进'未连驱动'(驱动、原因)")
    roots = drivers | {n for n, k in names.items() if k == "共同前提"}

    def traced(node):
        seen, todo = set(), [node]
        while todo:
            x = todo.pop()
            if x in roots:
                return True
            if x in seen:
                continue
            seen.add(x)
            todo += back.get(x, ())
        return False

    # 每个形态的依据关系边至少一条能回溯到关键驱动或共同前提(L9.42)
    for f in ded.get("形态", []):
        refs = f.get("依据关系边") or []
        got, unknown = [], []
        for r in refs if isinstance(refs, list) else [refs]:
            if isinstance(r, dict):
                hit = by_pair.get((_norm(r.get("起点")), _norm(r.get("终点"))))
            else:
                s = str(r).strip()
                hit = by_id.get(s)
                if hit is None and re.search(r"→|->", s):
                    a, b = re.split(r"\s*(?:→|->)\s*", s, maxsplit=1)
                    hit = by_pair.get((_norm(a), _norm(b)))
            (got if hit else unknown).append(hit or r)
        if not refs:
            p.append(f"{f.get('id')} 缺'依据关系边'(写关系边 id 或'起点 → 终点')")
            continue
        if not got:
            p.append(f"{f.get('id')} 的依据关系边都不在'关系边'里:{[str(x)[:40] for x in unknown[:3]]}")
            continue
        if not any(a and traced(a) for a, _ in got):
            p.append(f"{f.get('id')} 的依据关系边回溯不到任何关键驱动或共同前提(L9.42)")
    return p


# ---------------------------------------------------------------- 数量、分级、双分支、二阶推演(附录 E 第 21、25–27 项)

def _plain(x):
    """比对用:去掉空白和标点(中文字、字母、数字保留)。"""
    return re.sub(r"[\W_]+", "", str(x or ""))


def _cnt(x):
    return len(x) if isinstance(x, (list, dict)) else 0


def driver_problems(lists):
    """L2.13:关键驱动 3–8 个。"""
    n = _cnt((lists or {}).get("关键驱动"))
    return [] if 3 <= n <= 8 else [f"'关键驱动'有 {n} 个,应为 3–8 个(按变化幅度 × 速度 × 波及面排序取前几个)"]


GRADE = ((3, 4, "一级"), (5, 7, "二级"), (8, 9, "三级"))


def shock_type(x):
    """冲击条件形态 / 外部冲击条件判断的冲击类型:优先"类型",否则取"冲击"冒号前的部分。"""
    t = str(x.get("类型") or x.get("冲击类型") or "").strip()
    if not t:
        t = re.split(r"[::]", str(x.get("冲击") or ""), maxsplit=1)[0].strip()
    return t


def _int(x):
    try:
        v = int(float(str(x).strip()))
    except (TypeError, ValueError):
        return None
    return v


def count_problems(ded):
    """L9.21 可能押错 ≥ 3;L9.26 冲击类型 ≥ 3、每种 ≤ 3 个冲击条件形态;L9.27 每种冲击按范围、持续、可逆性
    各 1–3 分合成三级(3–4 一级、5–7 二级、8–9 三级),标明作用的链条、指标和方向;L9.30 可能形态 3–5 条。"""
    p = []
    n = _cnt(ded.get("可能押错的判断") or ded.get("可能押错"))
    if n < 3:
        p.append(f"'可能押错的判断'只有 {n} 条,至少 3 条(为什么可能错、错了会怎样)(L9.21)")
    types = {}
    for x in ded.get("冲击条件形态") or []:
        if isinstance(x, dict):
            types.setdefault(shock_type(x) or "(没写类型)", []).append(x.get("id"))
    if len(types) < 3:
        p.append(f"冲击条件形态只有 {len(types)} 种冲击类型({'、'.join(types) or '无'}),至少 3 种(L9.26;"
                 f"每个冲击条件形态写'类型')")
    over = {t: ids for t, ids in types.items() if len(ids) > 3}
    if over:
        p.append(f"这些冲击类型的冲击条件形态超过 3 个(L9.26):{ {t: ids for t, ids in over.items()} }")
    ungraded = []
    for x in ded.get("外部冲击条件判断") or []:
        if not isinstance(x, dict):
            continue
        name = shock_type(x) or str(x.get("冲击", ""))[:20]
        g = x.get("分级") if isinstance(x.get("分级"), dict) else {}
        sc = [_int(g.get(k)) for k in ("范围", "持续", "可逆性")]
        eff = x.get("作用")
        eff = [eff] if isinstance(eff, dict) else eff if isinstance(eff, list) else []
        why = []
        if any(v is None or not 1 <= v <= 3 for v in sc):
            why.append("分级(范围、持续、可逆性各 1–3 分)")
        else:
            want = next(lvl for lo, hi, lvl in GRADE if lo <= sum(sc) <= hi)
            if str(g.get("级别") or "").strip() != want:
                why.append(f"级别(合计 {sum(sc)} 应为'{want}')")
        if not eff or not all(isinstance(e, dict) and e.get("链条") and e.get("指标") and e.get("方向") for e in eff):
            why.append("作用(链条、指标、方向)")
        if why:
            ungraded.append(f"{name}:缺{'、'.join(why)}")
    if ungraded:
        p.append(f"外部冲击条件判断要逐种分级(L9.27;'分级'{{范围,持续,可逆性,级别}},3–4 一级、5–7 二级、8–9 三级;"
                 f"'作用'[{{链条,指标,方向}}]):{ungraded[:6]}")
    n = _cnt(ded.get("可能形态"))
    if not 3 <= n <= 5:
        p.append(f"'可能形态'有 {n} 条,应为 3–5 条(截止前尚无苗头、由关键驱动和本地条件推得出)(L9.30)")
    return p


def branch_problems(ded, unresolved):
    """L9.23:仍未裁决的关键格子里重要度最高、高的,必须写成双分支或放进观察名单。
    认法:某个写了"分支"的形态的"依赖格子"里有这一格;或"未裁决关键格子处理"里这一格写了观察名单,
    或点名的形态 id 是双分支形态。"""
    forms = ded.get("形态", []) + (ded.get("冲击条件形态") or [])
    branch = [f for f in forms if isinstance(f, dict) and f.get("分支")]
    bids = {f.get("id") for f in branch}
    handled = {}
    for x in ded.get("未裁决关键格子处理") or []:
        if isinstance(x, dict) and x.get("格子"):
            handled[str(x["格子"]).strip()] = json.dumps({k: v for k, v in x.items() if k != "格子"}, ensure_ascii=False)
    bad = []
    for k in unresolved or []:
        if str(k.get("重要度") or "") not in ("最高", "高"):
            continue
        cell = str(k.get("格子") or "").strip()
        if any(str(d).strip().startswith(cell) for f in branch for d in (f.get("依赖格子") or [])):
            continue
        h = handled.get(cell, "")
        ids = set(re.findall(r"[FS]\d+[a-z]?", h))
        if (h and "观察名单" in h and ded.get("观察名单")) or (ids & bids):
            continue
        bad.append(cell)
    if bad:
        return [f"仍未裁决、重要度最高或高的关键格子 {len(bad)} 个既没有写成双分支(分支形态的'依赖格子'写上这一格),"
                f"也没有放进观察名单(在'未裁决关键格子处理'里逐格写处理:双分支写形态 id,观察名单写哪一条)(L9.23):{bad[:8]}"]
    return []


def mark_low_problems(ded, marks):
    """L6.8:停止时仍在变、没有新卡支撑的变化,正式推演写到同一形态时可信度标低。
    marks:[{形态名, ...}](程序从停止判定和草稿取名称)。只认名称基本相同的形态。"""
    import difflib
    bad = []
    for m in marks or []:
        name = _plain(m.get("形态名") or "")
        if len(name) < 4:
            continue
        for f in ded.get("形态", []):
            fn = _plain(f.get("名称") or "")
            if not fn or not (name in fn or fn in name or difflib.SequenceMatcher(None, name, fn).ratio() >= 0.8):
                continue
            tiers = set(_creds(f))
            if tiers - {"低"} and not re.search(r"L6\.8|没有新卡|无新卡|停止时", str(f.get("可信度理由") or "")):
                bad.append(f.get("id"))
    if bad:
        return [f"这些形态对应停止判定时仍在变、没有新卡支撑的变化,可信度应标低,或在'可信度理由'里写明已有新卡支撑(L6.8):{bad[:8]}"]
    return []


CROSS = {"平台": ("平台",), "制度与外国关系": ("制度", "外国关系"), "参照国零件": ("参照国",)}


def _field(d, *keys):
    """按键名包含关系取字段(二阶推演的键名常带括号说明,如"交叉类型(平台 / 制度 / 参照国零件)")。"""
    for k in keys:
        if k in d:
            return d[k]
    for k in keys:
        for kk in d:
            if kk.startswith(k):
                return d[kk]
    return None


def size_class(x):
    if isinstance(x, dict):
        x = x.get("档") or x.get("规模档") or x.get("潜在规模") or ""
    m = re.match(r"\s*([大中小])", str(x or ""))
    return m.group(1) if m else None


ID_RANGE = re.compile(r"([A-Z]+[A-Z0-9]*)-(\d+)(?:\s*[~～]\s*(?:\1-)?(\d+))?")


def _ids_in(text):
    """文本里提到的卡 id,展开"R107-013~017"这样的号段。"""
    out = set()
    for m in ID_RANGE.finditer(text):
        a = int(m.group(2))
        b = int(m.group(3)) if m.group(3) else a
        w = len(m.group(2))
        out.update(f"{m.group(1)}-{i:0{w}d}" for i in range(a, max(a, b) + 1) if b - a < 500)
    return out


def _bigram_hit(a, b, need=0.6):
    """a 的字二元组有 need 以上出现在 b 里(交代里的转述与原文对得上)。"""
    a, b = _plain(a), _plain(b)
    grams = {a[i:i + 2] for i in range(len(a) - 1)}
    return bool(grams) and sum(g in b for g in grams) / len(grams) >= need


def missing_scan_problems(ms, so):
    """L8.4:missing_scan.json 每条(可成组)都要在'遗漏必查交代'里写去向。返回 {组: [没交代的条目]}。"""
    entries = [x for x in (so or {}).get("遗漏必查交代") or [] if isinstance(x, dict)]
    text = json.dumps(entries, ensure_ascii=False)
    plain = _plain(text)
    ids = _ids_in(text)
    heads = [_plain(str(x.get("条目") or "")) for x in entries]
    left = {}

    def named(name):
        n = _plain(name)
        return bool(n) and (n in plain or _plain(re.split(r"[((]", str(name))[0]) in plain)

    for r in ms.get("参照国对照条目") or []:
        if not named(r.get("品类")):
            left.setdefault("参照国对照条目", []).append(r.get("品类"))
    for h in ms.get("全球头部") or []:
        if not named(h.get("公司")):
            left.setdefault("全球头部", []).append(h.get("公司"))
    for r in ms.get("参照国外线索") or []:
        if not named(r.get("品类")):
            left.setdefault("参照国外线索", []).append(r.get("品类"))
    for d in ms.get("未处理的新方向") or []:
        name = str(d.get("方向") or d.get("名称") or json.dumps(d, ensure_ascii=False)) if isinstance(d, dict) else str(d)
        head = re.split(r"[::;;,,。(（]", name)[0]
        if not (named(head) or any(_bigram_hit(re.sub(r"^新方向[::]?", "", h), name) for h in heads if len(h) >= 4)):
            left.setdefault("未处理的新方向", []).append(head[:40])
    for c in ms.get("不属于任何类别的商业形态卡") or []:
        if c.get("id") not in ids:
            left.setdefault("不属于任何类别的商业形态卡", []).append(c.get("id"))
    return left


def second_order_problems(so, ms):
    """L8.2 三种交叉都做(没产出候选的写进'交叉未产出');L8.3 候选不超过 15 个、至少 3 个潜在规模为'大';
    L8.4 遗漏必查逐条交代。"""
    p = []
    cands = [c for c in (so or {}).get("候选") or [] if isinstance(c, dict)]
    if len(cands) > 15:
        p.append(f"候选 {len(cands)} 个,超过 15 个:按潜在规模排序后取前 15 个(L8.3)")
    big = sum(size_class(_field(c, "潜在规模")) == "大" for c in cands)
    if big < 3:
        p.append(f"潜在规模为'大'的候选只有 {big} 个,至少保留 3 个(即使苗头较弱)(L8.3;'潜在规模'写成'大:理由')")
    kinds = " ".join(str(_field(c, "交叉类型") or "") for c in cands)
    none = json.dumps((so or {}).get("交叉未产出") or "", ensure_ascii=False)
    lack = [k for k, words in CROSS.items() if not any(w in kinds or w in none for w in words)]
    if lack:
        p.append(f"这几种交叉没有候选,也没写进'交叉未产出'(写做了哪些交叉点、为什么没有候选)(L8.2):{lack}")
    left = missing_scan_problems(ms or {}, so)
    if left:
        n = sum(len(v) for v in left.values())
        p.append(f"遗漏必查有 {n} 条没在'遗漏必查交代'里找到(条目照抄名称、卡号写全,号段可写成 R107-013~017)(L8.4):"
                 + ";".join(f"{k} {len(v)} 条,如 {v[:4]}" for k, v in left.items()))
    return p


def candidate_problems(ded, so):
    """L9.33:二阶推演的每个候选,正式推演都要在'候选去向'(或'类别去向')里交代(候选名称照抄)。"""
    names = [str(c.get("名称") or c.get("形态") or "").strip() for c in (so or {}).get("候选") or [] if isinstance(c, dict)]
    have = [_plain(x.get("候选名称") or x.get("名称") or x.get("候选") or x.get("类别名") or "")
            for x in (ded.get("候选去向") or []) + (ded.get("类别去向") or []) if isinstance(x, dict)]
    miss = [n for n in names if n and _plain(n) not in have]
    if miss:
        return [f"'候选去向'缺 {len(miss)} 个二阶推演候选(候选名称照抄 second_order.json,去向写 形态 id / 并入 / 观察名单 / "
                f"可能形态 / 未纳入及原因)(L9.33):{[m[:30] for m in miss[:8]]}"]
    return []


def formal_problems(run_dir, ded):
    """正式推演与修订的数量、分级、双分支、停止时标低、二阶候选交代(附录 E 第 21、25、26、27 项)。"""
    run = Path(run_dir)
    unres = load_json(run / "unresolved_keycells.json", {}) or {}
    p = count_problems(ded) + branch_problems(ded, unres.get("仍未裁决") or [])
    p += mark_low_problems(ded, unres.get("需标低的变化") or [])
    if (run / "second_order.json").exists():
        p += candidate_problems(ded, load_json(run / "second_order.json", {}) or {})
    return p


def deduction_problems(run_dir, ded, cards=None, mode=None, post=True):
    """总调度(正式推演 / 修订)调用:概率核对 + 主依据 + 关系边。"""
    run = Path(run_dir)
    if cards is None:
        cards = load_json(run / "cards_all.json", []) or []
    if mode is None:
        mode = (load_json(run / "registry.json", {}) or {}).get("模式", "运行")
    lists = load_json(run / "lists.json", {}) or {}
    return probability_problems(ded, cards, cell_status(run), mode, post) + edge_problems(ded, lists, cards)



# ---------------------------------------------------------------- 演进、引卡、窗口末值、起量指标、迁移(附录 E 第 28、29、42–45 项)

CARD_ID = re.compile(r"\b[A-Z][A-Z0-9]*-\d+\b")
FORM_EVOLVE = ("技术", "信任", "习惯")  # L9.39:受这三类驱动的形态另写三行"演进"
# L9.38:力量与趋势至少交叉两条链条。按 framework 的链条认词(写了"X链"的也认)
CHAIN_WORDS = {
    "A技术与信息": ("技术", "算力", "模型", "算法", "芯片", "能力", "性能", "信息"),
    "B商业形态": ("供给", "厂商", "平台", "商业", "资本", "投资", "上下游", "价格", "定价", "竞争", "并购", "营收", "市场"),
    "C人群行为与需求": ("习惯", "使用率", "需求", "人群", "用户", "员工", "消费者", "行为", "采用", "人口", "年龄"),
    "D意识形态与观念": ("观念", "信任", "舆论", "意识形态", "态度", "焦虑", "抵制", "认知"),
    "E制度": ("制度", "监管", "法规", "立法", "法案", "政策", "州法", "标准", "合规"),
    "外部冲击": ("冲击", "地缘", "关税", "危机", "疫病", "战争", "制裁"),
}
BASIS_WORDS = ("参照国", "普及史", "可比", "历史", "同类技术")


def _text(x):
    return x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) if x not in (None, "") else ""


def _drivers(x):
    d = x.get("驱动类型")
    return "、".join(map(str, d)) if isinstance(d, list) else str(d or "")


def chains_in(text):
    """一段文字涉及 framework 的哪几条链条(按认词)。"""
    t = str(text or "")
    return sorted(c for c, ws in CHAIN_WORDS.items() if any(w in t for w in ws))


def _rows(ev):
    if isinstance(ev, dict):
        return [v for v in ev.values() if str(v or "").strip()]
    if isinstance(ev, list):
        return [v for v in ev if str(v or "").strip()]
    if isinstance(ev, str):
        return [r for r in re.split(r"[\n;;]|→", ev) if r.strip()]
    return []


def form_evolution_problems(ded):
    """L9.39(附录 E 第 28 项):依赖驱动类型含技术 / 信任 / 习惯的共同前提(或自己写了这类驱动类型)的形态,
    要有三行"演进"(现在 → 临界值 → 何时越过与概率),并引用对应共同前提。"""
    drv = {str(x.get("id")): _drivers(x) for x in premises(ded) if x.get("id")}
    p = []
    for f in ded.get("形态", []) + (ded.get("冲击条件形态") or []):
        if not isinstance(f, dict):
            continue
        deps = [pid for pid, _ in (form_deps(f) or [])]
        hit = [pid for pid in deps if any(k in drv.get(pid, "") for k in FORM_EVOLVE)]
        own = any(k in _drivers(f) for k in FORM_EVOLVE)
        if not (hit or own):
            continue
        rows = _rows(f.get("演进"))
        if len(rows) < 3:
            why = f"依赖 {'、'.join(hit)}(驱动类型含技术 / 信任 / 习惯)" if hit else "驱动类型含技术 / 信任 / 习惯"
            p.append(f"{f.get('id')} {why},缺三行'演进'(现在 → 临界值 → 何时越过与概率,引用对应共同前提;L9.39)")
        elif hit and not any(pid in _text(f.get("演进")) for pid in hit):
            p.append(f"{f.get('id')} 的'演进'没引用对应共同前提({'、'.join(hit)})的演进推演(L9.39)")
    return p


def _evolution_objects(ded):
    core = ded.get("核心判断")
    if isinstance(core, dict) and core.get("演进推演"):
        yield "核心判断", core
    for x in premises(ded):
        if x.get("演进推演"):
            yield f"共同前提 {x.get('id')}", x


def evolution_quality_problems(ded):
    """L9.38(附录 E 第 29 项)能机械判断的部分:力量与趋势至少交叉两条链条;临界值写了依据(卡、参照国进度、
    本国同类技术普及史或可比数据);分年份概率至少两段。只写方向的(写了'方向'和'信号')不要求数字。
    内容是否站得住交反方逐条看(critic.md 第 8 项)。"""
    p = []
    for name, x in _evolution_objects(ded):
        ev = x["演进推演"]
        if not isinstance(ev, dict):
            p.append(f"{name} 的'演进推演'应写成六环字段(当前值、力量与趋势、临界值及依据、越过时间、越过后改判)(L9.38)")
            continue
        direction_only = "方向" in _text(ev) and "信号" in _text(ev) and not ev.get("临界值及依据")
        force = _text(ev.get("力量与趋势"))
        ch = chains_in(force)
        if len(ch) < 2:
            p.append(f"{name} 的演进推演'力量与趋势'只涉及 {len(ch)} 条链条({'、'.join(ch) or '无'}),"
                     f"至少交叉两条(技术、商业与供给、人群行为、观念与信任、制度、外部冲击,写成因果链;L9.38)")
        thr = _text(ev.get("临界值及依据") or ev.get("临界值"))
        if not direction_only and not (CARD_ID.search(thr) or any(w in thr for w in BASIS_WORDS)):
            p.append(f"{name} 的演进推演'临界值及依据'没写依据(引卡,或写本国同类技术普及史、参照国进度、可比数据;"
                     f"证据只够写方向的写方向和要看的信号;L9.38)")
        yp = x.get("分年份概率")
        if not direction_only and not (isinstance(yp, dict) and len(yp) >= 2 or isinstance(yp, list) and len(yp) >= 2):
            p.append(f"{name} 的'分年份概率'不到两段(至少分 1–3 年、3–5 年两段;L9.38)")
    return p


def _judgments(ded):
    """要引卡的判断:(位置, 对象)。核心判断、共同前提、形态、冲击条件形态。"""
    core = ded.get("核心判断")
    if isinstance(core, dict) and core:
        yield "核心判断", core
    for x in premises(ded):
        yield f"共同前提 {x.get('id')}", x
    for f in ded.get("形态", []):
        if isinstance(f, dict):
            yield f"形态 {f.get('id')}", f
    for f in ded.get("冲击条件形态") or []:
        if isinstance(f, dict):
            yield f"冲击条件形态 {f.get('id')}", f


def _cited(x):
    if [c for c in (x.get("依据卡片") or []) if isinstance(c, str) and c.strip()]:
        return True
    # 冲击条件形态把卡写在"本国条件及卡"里
    return bool(CARD_ID.search(_text(x.get("本国条件及卡")) + _text(x.get("依据卡片"))))


def _inferred(x):
    return x.get("推断") is True or "推断" in str(x.get("推断") or "") or "推断" in _text(x.get("可信度理由")) \
        or "推断" in str(x.get("依据卡片") or "")


def uncited_judgments(ded):
    """L9.8(附录 E 第 42 项):没有引卡的判断。返回 [{位置, 名称, 已标推断}]。
    已标"推断"的交反方逐条标出(写进 checks/uncited_<推演文件>);没标的由 validate 打回。"""
    out = []
    for loc, x in _judgments(ded):
        if not _cited(x):
            out.append({"位置": loc, "名称": str(x.get("名称") or x.get("形态名") or x.get("一句话") or x.get("前提") or "")[:60],
                        "已标推断": _inferred(x)})
    return out


def uncited_problems(ded):
    bad = [x["位置"] for x in uncited_judgments(ded) if not x["已标推断"]]
    return [f"这些判断没有引卡(依据卡片为空):{bad[:8]};没有卡支撑的删掉,或写成推断(\"推断\": true)并降可信度(L9.8)"] if bad else []


WINDOW_KEYS = ("概率(窗口末)", "概率（窗口末）", "窗口末概率", "概率", "值")


def window_end_problems(ded):
    """L9.14(附录 E 第 43 项):形态引用共同前提时用窗口末那一年的值,并写明有利还是不利。
    随"依赖共同前提"一起核对:写了概率的要等于该前提的窗口末概率;对象写法要写方向(有利 / 不利)或需要(成立 / 不成立)。"""
    probs = premise_probs(ded)
    yearly = {str(x.get("id")): x.get("分年份概率") for x in premises(ded) if x.get("id")}
    p = []
    for f in ded.get("形态", []):
        raw = f.get("依赖共同前提", f.get("依赖前提"))
        for x in raw if isinstance(raw, list) else []:
            if not isinstance(x, dict):
                continue
            m = PID.search(str(x.get("id") or x.get("前提") or ""))
            if not m:
                continue
            pid = m.group(0)
            if not (str(x.get("方向") or "").strip() or str(x.get("需要") or "").strip()):
                p.append(f"{f.get('id')} 引用 {pid} 没写方向(有利 / 不利)(L9.14)")
            said = next((_num(x[k]) for k in WINDOW_KEYS if k in x and x[k] not in (None, "")), None)
            want = probs.get(pid)
            if said is None or want is None or abs(said - want) <= TOL:
                continue
            yrs = yearly.get(pid) if isinstance(yearly.get(pid), dict) else {}
            year = next((y for y, v in yrs.items()
                         if _num(v.get("概率") if isinstance(v, dict) else v) is not None
                         and abs(_num(v.get("概率") if isinstance(v, dict) else v) - said) <= TOL), None)
            how = f"用的是 {year} 年的值" if year else "与窗口末概率不一致"
            p.append(f"{f.get('id')} 引用 {pid} 的概率 {said} {how};形态引用共同前提窗口末那一年的值 {want}(L9.14)")
    return p


REG_CONST = re.compile(r"(监管|制度|政策|法规|规则)(框架)?(保持)?(不变|维持现状|不收紧|不出台|无变化|稳定)")


def takeoff_problems(ded):
    """L9.12(附录 E 第 44 项):每个形态写"起量指标"(用什么指标、到多少算起量)。"""
    miss = [f.get("id") for f in ded.get("形态", []) if isinstance(f, dict) and f.get("来源") != "反方补充"
            and not str(f.get("起量指标") or "").strip()]
    return [f"这些形态缺'起量指标'(用什么指标、到多少算起量,如普及度、增速、集中度、企业数;L9.12):{miss[:10]}"] if miss else []


def regulation_problems(ded):
    """L9.28(附录 E 第 44 项):把"监管不变"当共同前提或成立前提也必须引卡;无卡只能写双分支。"""
    p = []
    for x in premises(ded):
        if REG_CONST.search(_text(x.get("前提"))) and not _cited(x):
            p.append(f"共同前提 {x.get('id')} 把'监管不变'当前提却没有依据卡片;无卡只能写成双分支(L9.28)")
    core = ded.get("核心判断")
    objs = ([("核心判断", core)] if isinstance(core, dict) else []) + \
        [(f.get("id"), f) for f in ded.get("形态", []) if isinstance(f, dict)]
    for name, x in objs:
        t = _text(x.get("成立前提")) + _text(x.get("假设"))
        m = REG_CONST.search(t)
        if not m or x.get("分支"):
            continue
        near = t[max(m.start() - 80, 0): m.end() + 80]
        if not CARD_ID.search(near):
            p.append(f"{name} 把'{m.group(0)}'当成立前提,旁边没有引卡;引卡,或写成双分支(L9.28)")
    return p


_ALREADY = r"(已经?|已于[^。;;,,]{0,12}|业已|正在)"
MIGRATION = re.compile(_ALREADY + r"(出台|生效|实施|落地|开征|取消|通过|签署|开始|发生|进行|启动)[^。;;]{0,30}"
                       r"(转向|转移|迁移|搬迁|改用|替代|外流|回流|转单)"
                       r"|(转向|转移|迁移|搬迁|外流|回流|并购整合|整合潮)[^。;;]{0,12}" + _ALREADY +
                       r"(开始|发生|进行|启动)")
NOT_STARTED = re.compile(r"迁移(尚)?未开始|尚未(开始)?迁移|未开始转移")


def migration_problems(ded):
    """L9.40(附录 E 第 45 项):不只看"已在进行"字样;写明政策或冲击已出台、迁移已开始的形态要有"转移测算",
    即使预计起量写成了年份。迁移其实没开始的,在'类型原因'里写明"迁移未开始"。"""
    p = []
    for f in ded.get("形态", []):
        if not isinstance(f, dict) or f.get("转移测算") or "已在进行" in str(f.get("预计起量", "")):
            continue  # 写"已在进行"的由 evolution_problems 核对
        t = " ".join(_text(f.get(k)) for k in ("预计起量", "类型原因", "假设", "成败说明", "不确定性"))
        if MIGRATION.search(t) and not NOT_STARTED.search(t):
            m = MIGRATION.search(t)
            p.append(f"{f.get('id')} 写明迁移已开始('{m.group(0)[:30]}'),却没有'转移测算'(预计起量 {f.get('预计起量')}):"
                     f"写基线、转移量与时间、单位经济、格局、布局建议、缺什么;迁移其实没开始的在'类型原因'写明'迁移未开始'(L9.40)")
    return p


def form_rule_problems(ded):
    """正式推演与修订:附录 E 第 28、29、42–45 项的核对合起来。"""
    return (form_evolution_problems(ded) + evolution_quality_problems(ded) + uncited_problems(ded)
            + window_end_problems(ded) + takeoff_problems(ded) + regulation_problems(ded) + migration_problems(ded))


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        sys.exit(1)
    run = Path(a[0])
    ded = load_json(run / (a[1] if len(a) > 1 else "deduction_A_report.json"), {})
    cards = load_json(run / "cards_all.json", []) or []
    mode = (load_json(run / "registry.json", {}) or {}).get("模式", "运行")
    r = {"概率与可信度": probability_problems(ded, cards, cell_status(run), mode),
         "关系边": edge_problems(ded, load_json(run / "lists.json", {}) or {}, cards),
         "演进、引卡、窗口末值、起量指标、迁移": form_rule_problems(ded),
         "交反方的无卡判断": [x for x in uncited_judgments(ded) if x["已标推断"]]}
    print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(1 if any(r.values()) else 0)
