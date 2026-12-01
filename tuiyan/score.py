"""打分:主分与校准分。能机械判定的(时间差、成败标签)由程序算;是否命中由盲评员给出。

sealed.json: [{"id":1,"形态":"...","起量":"2017–2019","结局":"成功|先热后冷|失败"}]
match.json:  {"<版本名>": [{"id":1,"命中":"命中|部分|无","预计起量":"2017–2019","成败":"成功|...|不确定",
                            "可信度":"高|中|低","情景含真实结局":true,"扣分":0}]}
"""
import re

from .common import load_json, save_json

NEG = {"失败", "先热后冷"}


def _year(s):
    m = re.search(r"(\d{4})", str(s or ""))
    return int(m.group(1)) if m else None


def _conf(v):
    """可信度可能是"中",也可能按时段写成"1-3年中/3-5年低":取第一个时段(近期)的可信度档;没给按"中"。"""
    m = re.search(r"[高中低]", str(v or ""))
    return m.group(0) if m else "中"


def _norm(pred):
    """L13.9:"部分成功(用户规模成功、不赚钱)"按成功计;去掉括号里的说明。"""
    p = str(pred or "").split("(")[0].split("(")[0].strip()
    return "成功" if p.startswith("部分成功") else p


def _same(pred, truth):
    pred = _norm(pred)
    return pred == truth or (pred in NEG and truth in NEG)


def score_version(sealed, rows):
    truth = {s["id"]: s for s in sealed}
    total, calib, detail = 0, 0.0, []
    for r in rows:
        s = truth[r["id"]]
        hit = {"命中": 2, "部分": 1}.get(r.get("命中"), 0)
        t = o = 0
        c = 0.0
        if r.get("命中来源") in ("观察名单", "可能形态", "冲击条件形态"):  # L13.10:观察名单、可能形态、冲击条件形态最多算部分,不计时间、成败、校准
            hit = min(hit, 1)
        elif hit:
            y1, y2 = _year(r.get("预计起量")), _year(s.get("起量"))
            t = 1 if (y1 and y2 and abs(y1 - y2) <= 1) else 0
            pred = r.get("成败")
            o = 1 if _same(pred, s["结局"]) else 0
            conf = _conf(r.get("可信度"))
            if _norm(pred) == "不确定":
                c = 0.5 if r.get("情景含真实结局") else 0
            elif o:
                c = 1 if conf in ("中", "高") else 0.5
            else:
                c = -1 if conf in ("中", "高") else -0.5
        pts = hit + t + o - r.get("扣分", 0)
        total += pts
        calib += c
        detail.append({"id": r["id"], "形态": s["形态"], "命中": hit, "时间": t, "成败": o, "得分": pts, "校准": c})
    return {"主分": total, "满分": 4 * len(sealed), "校准分": calib, "明细": detail}


def run(sealed_file, match_file, out_file):
    sealed = load_json(sealed_file)
    match = load_json(match_file)
    out = {v: score_version(sealed, rows) for v, rows in match.items()}
    save_json(out_file, out)
    return out
