"""报告配图:按 client_reports/charts_spec.json 画 PNG(第 10 步;正式交付由 report_render / report_word 引用)。

  python3 -m tuiyan.report_charts runs/<名>/client_reports/charts_spec.json [--出 图目录] [--只 c01,c05]
  python3 -m tuiyan.report_charts 因果图 runs/<名>/deduction_A_report.json [--出 图.png] [--形态 F01,F05]

规格(每张图一项,键为图号 cNN):
  {"类型": 横向柱状 | 柱状 | 堆叠柱状 | 折线 | 矩阵散点 | 表格图 | 时间线,
   "标题": "...", "数据": [ {...}, ... ], "坐标与单位": "...", "来源": "来源:...",
   可选 "标签字段" / "数值字段"(列表)/ "x字段" / "y字段" / "分组字段" / "高亮"(要用金色强调的标签列表)}
不写字段名时:第一个文字字段当标签,其余数字字段当数值系列;散点取前两个数字字段当 x、y。

因果图("为什么是现在",v3 L11.10)由程序从推演的"关系边"(L9.41;旧键"补充关系边"也认)画,撰稿人不从文字重画:
  {"类型": "因果图", "标题": "...", "来源": "...", 可选 "推演": "deduction_A_report.json"(相对运行目录;不写取最新的
   deduction_*_report.json)、"形态": [只画通向这些形态的边]、"标签": {节点原名或 id: 对外名称}、"最多边数": 40}
  四列从左到右:关键驱动与力量 → 类别 → 条件(共同前提)→ 形态;实线正向、橙色负向,线宽按强度,虚线为定性或推断。

配色:单系列用品牌深海军蓝,高亮用品牌金;多系列按固定顺序取经过色盲校验的分类色(最多 6 个,超过就合并或拆图)。
不画双纵轴;数值标注只标在柱端;图下写来源。图宽按 A4 正文通栏(16.5 cm)出 2 倍分辨率。"""
import json
import re
import sys
from pathlib import Path

try:
    import matplotlib
except ImportError:  # 附录 E 第 82 项:缺 matplotlib 时自动安装(新环境常缺;中文字体缺失由 _font 处理)
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "matplotlib"], check=True)
    import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

NAVY, GOLD, INK, MUTED, GRID = "#0E2A47", "#C8A24A", "#1F2A36", "#5B6B7C", "#D5DCE4"
CAT = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#6250d6"]  # 固定顺序,不循环
W_IN = 16.5 / 2.54


def _font():
    for name in ("Noto Sans CJK SC", "Noto Sans CJK JP", "Noto Sans CJK TC"):
        try:
            font_manager.findfont(name, fallback_to_default=False)
            plt.rcParams["font.family"] = [name]
            return
        except Exception:
            continue
    try:  # 缺字体时用排版程序的自动安装
        from .report_render import ensure_fonts
        ensure_fonts()
        font_manager._load_fontmanager(try_read_cache=False)
        plt.rcParams["font.family"] = ["Noto Sans CJK SC"]
    except Exception:
        pass


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.grid(axis="both", color=GRID, linewidth=0.5, alpha=0.7)
    ax.set_axisbelow(True)


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").replace("%", ""))
    except ValueError:
        return None


def _fields(spec):
    rows = spec.get("数据") or []
    keys = list(rows[0].keys()) if rows else []
    lab = spec.get("标签字段") or next((k for k in keys if not isinstance(rows[0].get(k), (int, float))), keys[0] if keys else None)
    vals = spec.get("数值字段") or [k for k in keys if k != lab and all(_num(r.get(k)) is not None for r in rows if r.get(k) not in (None, ""))
                                    and any(isinstance(r.get(k), (int, float)) for r in rows)]
    return rows, lab, vals


def _fmt(x):
    """柱端数字:千分位,不用科学计数法;小数最多保留到有意义的两位。"""
    if x is None:
        return ""
    if abs(x) >= 100:
        return f"{x:,.0f}"
    if abs(x) >= 10:
        return f"{x:,.1f}".rstrip("0").rstrip(".")
    return f"{x:.2f}".rstrip("0").rstrip(".")


def _wrap(s, n):
    """按显示宽度折行:中文算 1、西文与数字算 0.55,不在数字和英文单词中间断开。"""
    import re
    s, lines, cur, w = str(s), [], "", 0.0
    for tok in re.findall(r"[A-Za-z0-9.,%$+\-/:()]+|\s+|.", s):
        tw = sum(0.6 if ord(ch) < 0x2E80 else 1 for ch in tok)
        if w + tw > n and cur.strip():
            lines.append(cur.rstrip())
            cur, w = tok.lstrip(), tw
        else:
            cur, w = cur + tok, w + tw
    if cur.strip():
        lines.append(cur.rstrip())
    return "\n".join(lines) or s


def _title(fig, spec):
    t = _wrap(spec.get("标题", ""), 42)
    fig.suptitle(t, x=0.01, ha="left", fontsize=10.5, color=INK, fontweight="bold")
    return t.count("\n") + 1


def _foot(fig, spec):
    txt = "\n".join(_wrap(x, 72) for x in (spec.get("坐标与单位", ""), spec.get("来源", "")) if x)
    fig.text(0.01, 0.005, txt, fontsize=6.5, color=MUTED, ha="left", va="bottom")
    return txt.count("\n") + 1 if txt else 0


def _colors(n, labels, hi):
    return [GOLD if l in hi else NAVY for l in labels] if n == 1 else None


def bar(spec, horizontal=True, stacked=False):
    rows, lab, vals = _fields(spec)
    labels = [str(r.get(lab, "")) for r in rows]
    hi = set(spec.get("高亮") or [])
    n = len(vals)
    if n > len(CAT):
        raise ValueError(f"系列 {n} 个,超过 {len(CAT)};请合并为'其他'或拆图")
    h = max(2.6, 0.38 * len(rows) * (1 if stacked or n == 1 else 0.7 * n) + 1.4) if horizontal else 3.8
    fig, ax = plt.subplots(figsize=(W_IN, h))
    _style(ax)
    import numpy as np
    idx = np.arange(len(rows))
    width = 0.7 if (stacked or n == 1) else 0.8 / n
    base = np.zeros(len(rows))
    for i, k in enumerate(vals):
        v = np.array([_num(r.get(k)) or 0 for r in rows])
        col = _colors(n, labels, hi) or CAT[i]
        pos = idx if (stacked or n == 1) else idx - 0.4 + width * (i + 0.5)
        if horizontal:
            bars = ax.barh(pos, v, height=width, left=base if stacked else None, color=col, label=k, edgecolor="white", linewidth=1)
        else:
            bars = ax.bar(pos, v, width=width, bottom=base if stacked else None, color=col, label=k, edgecolor="white", linewidth=1)
        if not stacked and len(rows) <= 16:
            ax.bar_label(bars, labels=[_fmt(x) for x in v], fontsize=7, color=INK, padding=2)
        if stacked:
            base = base + v
    if stacked and len(rows) <= 16:
        for p, t in zip(idx, base):
            (ax.text(t, p, f" {_fmt(t)}", va="center", fontsize=7, color=INK) if horizontal
             else ax.text(p, t, _fmt(t), ha="center", va="bottom", fontsize=7, color=INK))
    if horizontal:
        ax.set_yticks(idx, [_wrap(l, 22) for l in labels], fontsize=8, color=INK)
        ax.invert_yaxis()
        ax.grid(axis="y", visible=False)
    else:
        ax.set_xticks(idx, [_wrap(l, 8) for l in labels], fontsize=7.5, color=INK)
        ax.grid(axis="x", visible=False)
    if n > 1:
        ax.legend(fontsize=7.5, frameon=False, loc="best")
    return fig


def line(spec):
    rows, lab, vals = _fields(spec)
    if len(vals) > len(CAT):
        raise ValueError("折线超过 6 条;请拆图")
    xs = [str(r.get(lab, "")) for r in rows]
    fig, ax = plt.subplots(figsize=(W_IN, 3.6))
    _style(ax)
    for i, k in enumerate(vals):
        pts = [(x, _num(r.get(k))) for x, r in zip(xs, rows) if _num(r.get(k)) is not None]
        if not pts:
            continue
        col = NAVY if len(vals) == 1 else CAT[i]
        ax.plot([p[0] for p in pts], [p[1] for p in pts], color=col, linewidth=2, marker="o", markersize=4.5, label=k)
        ax.annotate(_fmt(pts[-1][1]), pts[-1], textcoords="offset points", xytext=(4, 0), fontsize=7, color=INK, va="center")
    ax.grid(axis="x", visible=False)
    if len(vals) > 1:
        ax.legend(fontsize=7.5, frameon=False, loc="best")
    ax.tick_params(axis="x", labelsize=7.5)
    return fig


def _place_labels(fig, ax, pts, lk, hi):
    """散点标签避让:每个标签依次试 8 个位置,取第一个不与已放标签和点重叠的;都撞就用引线放到更远处。"""
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    from matplotlib.transforms import Bbox
    dots = []  # 每个点在像素坐标里的小方框,标签不能压上去
    for _, x, y in pts:
        px, py = ax.transData.transform((x, y))
        dots.append(Bbox.from_bounds(px - 9, py - 9, 18, 18))
    placed = list(dots)
    offs = [(5, 3), (5, -10), (-5, 3), (-5, -10), (5, 12), (5, -19), (-5, 12), (-5, -19), (14, 22), (14, -30)]
    for r, x, y in sorted(pts, key=lambda t: -t[2]):
        txt = _wrap(r.get(lk, ""), 12)
        best = None
        for dx, dy in offs:
            a = ax.annotate(txt, (x, y), textcoords="offset points", xytext=(dx, dy), fontsize=6.5,
                            ha="left" if dx > 0 else "right", color=GOLD if r.get(lk) in hi else INK)
            bb = a.get_window_extent(rend).expanded(1.05, 1.15)
            own = ax.transData.transform((x, y))
            inside = fig.bbox.contains(bb.x0, bb.y0) and fig.bbox.contains(bb.x1, bb.y1)  # 标签不能超出图幅
            if inside and not any(bb.overlaps(o) for o in placed if not o.contains(*own)):
                best = a
                break
            a.remove()
        if best is None:  # 实在放不下:放到最远的位置并加细引线
            best = ax.annotate(txt, (x, y), textcoords="offset points", xytext=(18, 26), fontsize=6.5, color=INK,
                               arrowprops={"arrowstyle": "-", "color": GRID, "lw": 0.6})
        placed.append(best.get_window_extent(rend))


def scatter(spec):
    rows = spec.get("数据") or []
    keys = list(rows[0].keys()) if rows else []
    nums = [k for k in keys if isinstance(rows[0].get(k), (int, float))]
    xk, yk = spec.get("x字段") or nums[0], spec.get("y字段") or (nums[1] if len(nums) > 1 else nums[0])
    lv = spec.get("x刻度") or ["低", "中", "高"]
    if any(isinstance(r.get(xk), str) for r in rows):  # 把握写成文字时按可信度档映射(同档轻微错开防重叠)
        seen = {}
        for r in rows:
            base = lv.index(r[xk]) if r.get(xk) in lv else 0
            seen[base] = seen.get(base, -1) + 1
            r = r.setdefault("_x", base + ((seen[base] % 5) - 2) * 0.06)
        xk = "_x"
        spec = dict(spec, **{"x刻度": lv})
    lk = spec.get("标签字段") or next(k for k in keys if k not in (xk, yk) and not isinstance(rows[0].get(k), (int, float)))
    gk = spec.get("分组字段")
    groups = list(dict.fromkeys(r.get(gk) for r in rows)) if gk else [None]
    if len(groups) > 3:
        raise ValueError("散点分组超过 3 个(全对色盲校验只到 3 色);请合并分组")
    fig, ax = plt.subplots(figsize=(W_IN, 5.2))
    _style(ax)
    hi = set(spec.get("高亮") or [])
    pending = []
    for i, g in enumerate(groups):
        sub = [r for r in rows if not gk or r.get(gk) == g]
        col = (NAVY if g is None else CAT[i])
        ax.scatter([_num(r[xk]) for r in sub], [_num(r[yk]) for r in sub], s=46, color=col, edgecolor="white",
                   linewidth=1.5, label=g, zorder=3)
        for r in sub:
            pending.append((r, _num(r[xk]), _num(r[yk])))
    fig._labels = (ax, pending, lk, hi)  # 排版(tight_layout)之后再放标签,避免位置漂移
    ax.set_xlabel(spec.get("x字段", xk) if xk != "_x" else spec.get("x字段", "把握"), fontsize=8, color=MUTED)
    ax.set_ylabel(yk, fontsize=8, color=MUTED)
    if spec.get("x刻度"):
        ticks = spec["x刻度"]
        xs = [_num(r.get(xk)) for r in rows if _num(r.get(xk)) is not None]
        start = 1 if xs and min(xs) >= 0.5 and xk != "_x" else 0  # 把握写成数字 1/2/3 时刻度从 1 起
        ax.set_xticks([start + i for i in range(len(ticks))], ticks)
        ax.set_xlim(start - 0.5, start + len(ticks) - 0.5)
    if spec.get("对数纵轴"):
        ax.set_yscale("log")
    for k, v in (spec.get("参考线") or {}).items():
        ax.axhline(v, color=GOLD, linewidth=1, linestyle="--")
        ax.text(ax.get_xlim()[1], v, f" {k}", fontsize=7, color=GOLD, va="bottom", ha="right")
    if gk:
        ax.legend(fontsize=7.5, frameon=False, loc="best")
    return fig


def table(spec):
    rows = spec.get("数据") or []
    keys = list(rows[0].keys()) if rows else []
    # 列宽按内容长度分配(每列至少 6 个字宽),总宽约 64 个中文字
    need = [max([len(str(k))] + [len(str(r.get(k, ""))) for r in rows]) for k in keys]
    tot = sum(min(n, 40) for n in need) or 1
    frac = [max(6, min(n, 40)) / max(tot, 1) for n in need]
    frac = [f / sum(frac) for f in frac]
    cols = [max(5, int(64 * f)) for f in frac]
    cells = [[_wrap(r.get(k, ""), w) for k, w in zip(keys, cols)] for r in rows]
    head = [_wrap(k, w) for k, w in zip(keys, cols)]
    lines = [max(c.count("\n") + 1 for c in head)] + [max(c.count("\n") + 1 for c in row) for row in cells]
    L = sum(lines)
    fig, ax = plt.subplots(figsize=(W_IN, max(1.8, 0.75 + 0.2 * L + 0.06 * len(lines))))
    ax.axis("off")
    t = ax.table(cellText=cells, colLabels=head, colWidths=frac, cellLoc="left", colLoc="left", loc="upper left")
    t.auto_set_font_size(False)
    t.set_fontsize(7)
    for (r, c), cell in t.get_celld().items():
        cell.PAD = 0.03  # 默认左右各留 10% 列宽,宽列会把按字数折好的行挤出格外
        cell.set_edgecolor(GRID)
        cell.set_height(lines[r] / L)
        cell.get_text().set_va("center")
        if r == 0:
            cell.set_facecolor(NAVY)
            cell.get_text().set_color("white")
            cell.get_text().set_fontweight("bold")
        elif r % 2 == 0:
            cell.set_facecolor("#F4F6F9")
    return fig


def _causal_graph(spec, run):
    """从推演的关系边取出节点与边:(节点 {规范名: (列, 标签)}, 边 [(起, 止, 方向, 强度, 推断)])。"""
    from .checks import _node, edges_of, node_names, premises
    from .common import load_json
    run = Path(run)
    f = spec.get("推演")
    if f:
        ded = load_json(run / f, {})
    else:
        fs = sorted(run.glob("deduction_*_report.json"), key=lambda p: p.stat().st_mtime)
        ded = load_json(fs[-1], {}) if fs else {}
    edges, _ = edges_of(ded or {})
    if not edges:
        raise ValueError("推演里没有'关系边',画不了因果图")
    names = node_names(ded, load_json(run / "lists.json", {}) or {})
    col = {"关键驱动": 0, "力量": 0, "类别": 1, "共同前提": 2, "形态": 3}
    plain = {}
    for x in premises(ded):
        plain[str(x.get("id"))] = str(x.get("前提", ""))
    for x in ded.get("形态", []) + (ded.get("冲击条件形态") or []):
        plain[str(x.get("id"))] = str(x.get("名称") or x.get("形态名") or "")
    lab = spec.get("标签") or {}
    out = []
    for e in edges:
        a, b = _node(e.get("起点"), names), _node(e.get("终点"), names)
        if not (a and b):
            continue
        infer = not e.get("依据卡片") or e.get("推断") is True
        out.append((a, b, str(e.get("方向", "正")), str(e.get("强度", "定性")), infer))
    keep = spec.get("形态")
    if keep:  # 只留能走到这些形态的边
        need, grow = set(keep), True
        while grow:
            grow = False
            for a, b, *_ in out:
                if b in need and a not in need:
                    need.add(a)
                    grow = True
        out = [x for x in out if x[0] in need and x[1] in need]
    rank = {"强": 0, "中": 1, "弱": 2, "定性": 3}
    out = sorted(out, key=lambda x: rank.get(x[3], 4))[: int(spec.get("最多边数", 40))]
    nodes = {}
    for a, b, *_ in out:
        for n in (a, b):
            raw = next((k for k in lab if k == n or k == plain.get(n)), None)
            text = lab[raw] if raw else (re.split(r"[::]", plain[n])[0][:18] if plain.get(n) else n)
            nodes[n] = (col.get(names.get(n), 1), text)
    return nodes, out


def causal(spec):
    """因果图:四列分层,同列按相邻节点的平均位置排两遍,减少交叉。"""
    from matplotlib.lines import Line2D
    from matplotlib.patches import FancyArrowPatch
    nodes, edges = spec["_图"]
    cols = sorted({c for c, _ in nodes.values()})
    xpos = {c: i for i, c in enumerate(cols)}
    order = {c: [n for n, (cc, _) in nodes.items() if cc == c] for c in cols}
    pos = {}

    def place():
        for c in cols:
            k = len(order[c])
            for i, n in enumerate(order[c]):
                pos[n] = (xpos[c], 1 - (i + 0.5) / k)
    place()
    for _ in range(2):
        for c in cols:
            nb = {n: [pos[b if a == n else a][1] for a, b, *_ in edges if n in (a, b)] for n in order[c]}
            order[c].sort(key=lambda n: -(sum(nb[n]) / len(nb[n]) if nb[n] else 0.5))
        place()
    tall = max(len(v) for v in order.values())
    fig, ax = plt.subplots(figsize=(W_IN, max(3.2, 0.42 * tall + 1.2)))
    ax.set_xlim(-0.55, len(cols) - 0.45)
    ax.set_ylim(-0.02, 1.02)
    ax.axis("off")
    width = {"强": 2.2, "中": 1.4, "弱": 0.8, "定性": 0.8}
    hw = 0.47 * (len(cols) + 0.1) / W_IN  # 标签框半宽(约 0.42 英寸,另留箭头空隙)换算成数据单位
    for a, b, d, s, infer in edges:
        (x0, y0), (x1, y1) = pos[a], pos[b]
        if x1 > x0:  # 向右:右边出、左边进
            p0, p1, rad = (x0 + hw, y0), (x1 - hw, y1), 0.0
        elif x1 < x0:  # 回指:左边出、右边进
            p0, p1, rad = (x0 - hw, y0), (x1 + hw, y1), 0.2
        else:  # 同列:都从右边绕
            p0, p1, rad = (x0 + hw, y0), (x1 + hw, y1), -0.6 if y1 < y0 else 0.6
        ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle="-|>", mutation_scale=8,
                                     color=CAT[1] if d.startswith("负") else NAVY, lw=width.get(s, 0.8), alpha=0.75,
                                     linestyle="--" if (infer or s == "定性") else "-",
                                     connectionstyle=f"arc3,rad={rad}", zorder=1))
    heads = {0: "关键驱动", 1: "细分生意", 2: "条件", 3: "商业形态"}
    for c in cols:
        ax.text(xpos[c], 1.02, heads.get(c, ""), ha="center", va="bottom", fontsize=7.5, color=MUTED, fontweight="bold")
    for n, (c, text) in nodes.items():
        x, y = pos[n]
        ax.text(x, y, _wrap(text, 11), ha="center", va="center", fontsize=6.5, color=INK, zorder=3,
                bbox={"boxstyle": "round,pad=0.3", "fc": "#F4F6F9" if c != 3 else "white",
                      "ec": GOLD if c == 3 else GRID, "lw": 0.8})
    ax.legend(handles=[Line2D([], [], color=NAVY, lw=1.6, label="正向"), Line2D([], [], color=CAT[1], lw=1.6, label="负向"),
                       Line2D([], [], color=MUTED, lw=0.8, ls="--", label="定性或推断(线宽 = 强度)")],
              fontsize=6.5, frameon=False, loc="lower center", bbox_to_anchor=(0.5, -0.06), ncol=3)
    return fig


DRAW = {"横向柱状": lambda s: bar(s, True), "柱状": lambda s: bar(s, False), "堆叠柱状": lambda s: bar(s, True, True),
        "堆叠竖柱": lambda s: bar(s, False, True), "折线": line, "矩阵散点": scatter, "散点": scatter,
        "表格图": table, "时间线": table, "因果图": causal}


def render(spec_path, out=None, only=None):
    _font()
    spec_path = Path(spec_path)
    out = Path(out) if out else spec_path.parent / "charts"
    out.mkdir(parents=True, exist_ok=True)
    specs = json.loads(spec_path.read_text())
    done, bad = [], {}
    for cid, s in specs.items():
        if only and cid not in only:
            continue
        kind = s.get("类型", "横向柱状")
        if kind == "因果图":  # 从推演的关系边取图(规格文件在 runs/<名>/client_reports/ 下)
            try:
                s = dict(s, _图=_causal_graph(s, spec_path.resolve().parent.parent))
            except Exception as e:
                bad[cid] = f"{type(e).__name__}: {e}"
                continue
        if isinstance(s.get("数据"), dict):  # 嵌套写法:取第一组数据画表格图
            s = dict(s, 数据=next((v for v in s["数据"].values() if isinstance(v, list)), []))
            kind = "表格图"
        s = dict(s, 数据=[{k: ("–".join(map(str, v)) if isinstance(v, list) else v) for k, v in r.items()} for r in s.get("数据") or []])
        fn = DRAW.get(kind) or next((f for k, f in DRAW.items() if k in kind), None)
        if not fn:
            fn, kind = table, "表格图"
            bad[cid + "(已退回表格图)"] = f"不认识的图类型:{s.get('类型')}"
        try:
            fig = fn(s)
            nt, nf = _title(fig, s), _foot(fig, s)
            hgt = fig.get_figheight() * 72  # 以磅计:标题行约 15pt,来源行约 9pt,按实际行数留边
            fig.tight_layout(rect=(0, min(0.45, (nf * 9.5 + 14) / hgt), 1, 1 - min(0.3, (nt * 15 + 8) / hgt)))
            if getattr(fig, "_labels", None):
                _place_labels(fig, *fig._labels)
            fig.savefig(out / f"{cid}.png", dpi=200, facecolor="white")
            plt.close(fig)
            done.append(cid)
        except Exception as e:  # 一张画不出来不影响别的,汇总报出
            bad[cid] = f"{type(e).__name__}: {e}"
            plt.close("all")
    return {"已画": done, "失败": bad, "目录": str(out)}


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        sys.exit(1)
    if a[0] == "因果图":  # 直接从一份推演画因果图
        _font()
        ded = Path(a[1])
        spec = {"类型": "因果图", "推演": ded.name, "标题": "为什么是现在:驱动 → 条件 → 商业形态",
                "来源": f"来源:{ded.name} 的关系边"}
        if "--形态" in a:
            spec["形态"] = a[a.index("--形态") + 1].split(",")
        spec["_图"] = _causal_graph(spec, ded.parent)
        fig = causal(spec)
        _title(fig, spec), _foot(fig, spec)
        fig.tight_layout(rect=(0, 0.04, 1, 0.94))
        dst = Path(a[a.index("--出") + 1]) if "--出" in a else ded.parent / "client_reports" / "charts" / "causal.png"
        dst.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(dst, dpi=200, facecolor="white")
        print(dst)
        sys.exit(0)
    out = a[a.index("--出") + 1] if "--出" in a else None
    only = set(a[a.index("--只") + 1].split(",")) if "--只" in a else None
    r = render(a[0], out, only)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(1 if r["失败"] else 0)
