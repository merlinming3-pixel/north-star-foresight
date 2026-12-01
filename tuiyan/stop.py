"""三层停止判定:范围(类别饱和)、每格(尝试次数与结局)、结论(稳定性)。"""
from pathlib import Path

import json

from .common import framework, load_json, save_json

# L6.11 "结论变化"的口径:成败、形态类型、可信度、起量年份任一变化,或有新形态,都算变化(与 stability.md 一致)
CONCLUSION_FIELDS = ("成败", "类型", "可信度", "预计起量")


def _base_draft(run, rnd):
    """第 rnd 轮稳定性检查比的那一版草稿(本轮改判前的最新一版)。"""
    vs = sorted((int(p.stem.split("_r")[-1]), p) for p in run.glob("draft_deduction_r*.json")
                if p.stem.split("_r")[-1].isdigit() and int(p.stem.split("_r")[-1]) < rnd)
    return vs[-1][1] if vs else run / "draft_deduction.json"


def _norm(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True).replace(" ", "") if not isinstance(v, str) else v.strip()


def conclusion_changes(run_dir, rnd, stab):
    """程序按 L6.11 自己比:稳定性检查交回的"改判后形态"与本轮比的草稿逐字段比(成败、类型、可信度、起量年份),
    草稿里没有的 id 算新形态。不依赖检查员自报的"变化数"(检查员可能漏算起量年份变化)。"""
    run = Path(run_dir)
    base = load_json(_base_draft(run, rnd), {}) or {}
    old = {f.get("id"): f for f in (base.get("形态") or []) + (base.get("冲击条件形态") or [])
           if isinstance(f, dict) and f.get("id")}
    out = []
    for f in (stab or {}).get("改判后形态") or []:
        if not isinstance(f, dict) or not f.get("id"):
            continue
        o = old.get(f["id"])
        if o is None:
            out.append({"形态": f["id"], "字段": "新形态"})
            continue
        for k in CONCLUSION_FIELDS:
            if k in f and _norm(f.get(k)) != _norm(o.get(k)):
                out.append({"形态": f["id"], "字段": k, "从": o.get(k), "到": f.get(k)})
    return out


def decide(run_dir, rnd, stability_file=None):
    fw = framework()
    run = Path(run_dir)
    st = load_json(run / "state.json", {})
    lists = load_json(run / "lists.json", {"类别": []})
    hist = st.setdefault("类别数历史", [])
    n_now = sum(1 for c in lists["类别"] if c.get("类型", "类别") != "力量")
    hist.append({"轮次": rnd, "类别数": n_now})
    # L6.2 范围层:本轮新增的高、中优先级类别(gaps.record_new_categories 记的)占已有类别的比例低于阈值才封口;
    # 没有记录的旧运行退回按类别数历史比
    rec = [x for x in st.get("新增类别记录", []) if x.get("轮次") == rnd]
    if rec or "新增类别记录" in st or len(hist) < 2:
        new_names = [n for x in rec for n in x.get("新增", [])]
        scope_new = len(new_names)
        base = min((x.get("已有", n_now) for x in rec), default=n_now)
    else:
        new_names, scope_new, base = [], hist[-1]["类别数"] - hist[-2]["类别数"], hist[-2]["类别数"]
    scope_closed = scope_new / max(base, 1) < fw["类别饱和阈值"]

    grid = load_json(run / "grid.json", {"类别": []})
    maxt = fw["每格最多尝试"]
    open_cells = [f"{r['类别名']}|{f}" for r in grid["类别"] for f, c in r["格子"].items()
                  if c["状态"] in ("空", "不足") and (c.get("尝试次数", 0) < maxt or f"{r['类别名']}|{f}" in st.get("重开", {}))]

    # 第三份正式报告 复盘:最后一轮才由新方向升为类别的,除"规模与采用"外的面一次都没查过;
    # 这些格子不算"查过没有",停之前要补一轮(gaps.generate 会把它们列为"未查过的新类别")
    never = [f"{r['类别名']}|{f}" for r in grid["类别"] for f, c in r["格子"].items()
             if c["状态"] == "空" and not c.get("尝试次数") and f"{r['类别名']}|{f}" not in st.get("格子结局", {})]

    stab = load_json(stability_file, None) if stability_file else None
    diff = conclusion_changes(run, rnd, stab) if stab is not None else []
    stable = stab is not None and stab.get("变化数", 1) == 0 and stab.get("新形态数", 0) == 0 and not diff
    key_open = None
    if stab is not None:
        keys = [k["格子"] for k in stab.get("关键格子裁决", [])
                if str(k.get("状态") or k.get("裁决") or "").startswith("仍未裁决")]
        # L7.8:稳定性检查因改判提出的新关键格子,下一轮照常补查
        from .gaps import _cell_list
        keys += [c for k in stab.get("新关键格子") or [] if isinstance(k, dict) for c in _cell_list(k.get("格子"))]
        # L6.6:重要度"最高"的关键格子可以多试一次(与 gaps.generate 一致)
        top = {k.get("格子") for k in load_json(run / f"keycells_r{rnd}.json", {}).get("关键格子", [])
               if str(k.get("重要度") or k.get("重要性") or "") == "最高"}
        key_open = [k for k in keys if st.get("尝试次数", {}).get(k, 0) < maxt + (1 if k in top else 0)
                    or k in st.get("重开", {})]

    if never and stab is not None:
        decision, reason = "继续", f"新升类别还有 {len(never)} 个格子从没查过,先补一轮"
    elif not scope_closed and stab is not None:
        decision, reason = "继续", (f"范围未封口:本轮新增类别 {scope_new} 个(占已有 {base} 个的 "
                                   f"{scope_new / max(base, 1):.0%},阈值 {fw['类别饱和阈值']:.0%}),新类别先补一轮")
    elif stable:
        decision, reason = "停", "结论稳定:没有形态的成败、类型、可信度、起量年份变化,也没有新形态"
    elif key_open is not None and not key_open:
        decision, reason = "停", "结论仍有变化,但它依赖的格子都已到尝试上限且无新线索;只对没有新卡支撑的变化标低可信度"
    elif stab is None:
        decision, reason = "继续", "还没有草稿推演,先做草稿推演找关键格子" if not open_cells else "仍有可补的格子"
    else:
        decision, reason = "继续", f"结论有变化,仍有 {len(key_open)} 个关键格子可补"
    # L6.8:有新卡支撑的变化不强制标低;没有新卡支撑的变化才标低
    # 稳定性检查有时把"变化"写成"状态";两种都认
    changes = [x for x in (stab or {}).get("形态变化", [])
               if not str(x.get("变化") or x.get("状态") or "不变").strip().startswith("不变")]
    mark_low = [x.get("形态") for x in changes if not x.get("依据新卡")]
    out = {"轮次": rnd, "决定": decision, "原因": reason, "需标低的变化": mark_low,
           "有新卡支撑的变化": [x.get("形态") for x in changes if x.get("依据新卡")], "范围已封口": scope_closed, "本轮新增类别": scope_new,
           "本轮新增类别名": new_names,
           "可补格子数": len(open_cells), "可补关键格子": key_open, "未查过的格子": never,
           "程序比出的结论变化": diff}
    save_json(run / "state.json", st)
    save_json(run / "checks" / f"stop_r{rnd}.json", out)
    return out
