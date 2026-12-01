"""生成证据库页面(viewer/index.html)读的数据:在仓库根目录运行 python3 viewer/build_data.py,
输出 viewer/data/<回测>.json。新回测完成后把它加进 RUNS 再跑一次,然后重新发布页面。"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "runs"
OUT = Path(__file__).resolve().parent / "data"
RUNS = [("indonesia2016", "回测三 印尼"), ("brazil2016", "回测四 巴西"), ("vietnam2016", "回测五 越南"),
        ("korea2019", "回测六 韩国"), ("korea2019b", "回测六重跑 韩国"),
        ("uspet2019", "回测七 美国宠物")]


def L(p, d=None):
    p = ROOT / p
    return json.load(open(p)) if p.exists() else d


def cut(s, n):
    s = "" if s is None else (s if isinstance(s, str) else json.dumps(s, ensure_ascii=False))
    return s if len(s) <= n else s[:n] + "…"


def build(r, label):
    reg = L(f"{r}/registry.json", {})
    C = []
    for c in L(f"{r}/cards_all.json", []):
        g = c.get("格子")
        g = [x for x in g if isinstance(x, str)] if isinstance(g, list) else ([g] if isinstance(g, str) else [])
        ch = c.get("链条")
        sub = c.get("子项")
        C.append({"id": c.get("id"), "f": cut(c.get("事实"), 600), "t": cut(c.get("发生时间"), 20), "d": cut(c.get("发布日期"), 20),
                  "u": c.get("来源") if isinstance(c.get("来源"), str) else cut(c.get("来源"), 200), "n": cut(c.get("来源名称"), 60),
                  "k": c.get("来源类型"), "post": c.get("事后资料") == "是", "g": g,
                  "ch": ch if isinstance(ch, list) else ([ch] if ch else []), "lv": c.get("层次"),
                  "sub": sub if isinstance(sub, str) else (cut(sub, 80) if sub else ""), "cf": c.get("可信度初评"),
                  "note": cut(c.get("备注"), 300)})
    cats = [{"name": row["类别名"], "cells": {f: {"s": v.get("状态"), "c": v.get("卡片", []), "src": v.get("独立来源数"),
                                                  "p": v.get("一手数"), "a": v.get("尝试次数", 0), "chk": v.get("内容检查")}
                                              for f, v in row["格子"].items()}} for row in L(f"{r}/grid.json", {"类别": []})["类别"]]
    chains = [{"name": x["格子"], "s": x.get("状态"), "c": x.get("卡片", []), "subs": x.get("子项", {})}
              for x in L(f"{r}/chain_level.json", {"格子": []})["格子"]]
    vers = {}
    for name, fn in [("A 反方前", "deduction_A.json"), ("A 反方后", "deduction_A_post.json"), ("B 反方前", "deduction_B.json"),
                     ("B 反方后", "deduction_B_post.json"), ("反方前", "deduction.json"), ("反方后", "deduction_post.json")]:
        d = L(f"{r}/{fn}")
        if not d:
            continue
        forms = [{"id": f.get("id"), "name": f.get("名称"), "o": cut(f.get("成败"), 30), "y": cut(f.get("预计起量"), 30),
                  "cf": cut(f.get("可信度"), 60), "br": cut(f.get("分支"), 40),
                  "cards": [x for x in (f.get("依据卡片") or []) if isinstance(x, str)],
                  "cells": [x for x in (f.get("依赖格子") or []) if isinstance(x, str)] if isinstance(f.get("依赖格子"), list) else [],
                  "why": cut(f.get("假设") or f.get("类型原因"), 500), "unc": cut(f.get("不确定性"), 400), "src": f.get("来源", "")}
                 for f in d.get("形态", [])]
        shock = [{"id": x.get("id", ""), "name": cut(x.get("形态名") or x.get("形态"), 120), "shock": cut(x.get("冲击"), 60),
                  "o": cut(x.get("成败"), 20)} for x in d.get("冲击条件形态", [])]
        core = d.get("核心判断")
        core = core.get("一句话") if isinstance(core, dict) else core
        vers[name] = {"core": cut(core, 600), "forms": forms, "shock": shock,
                      "watch": [cut(w.get("内容") if isinstance(w, dict) else w, 200) for w in d.get("观察名单", [])],
                      "possible": [cut(x.get("名称") or x.get("内容"), 150) for x in d.get("可能形态", [])]}
    ev = f"{r}_eval"
    mp = L(f"{ev}/keys/mapping.json", {})
    hits = {mp.get(k, k): {str(x["id"]): x.get("命中") for x in res.get("明细", [])} for k, res in (L(f"{ev}/scores.json", {}) or {}).items()}
    sealed = [{"id": s["id"], "form": s.get("形态"), "year": s.get("起量"), "end": s.get("结局"), "sprout": s.get("截止前苗头")}
              for s in L(f"{ev}/sealed.json", [])]
    return {"run": r, "label": label, "q": reg.get("问题原文"), "region": reg.get("地区"), "cutoff": reg.get("截止日"),
            "window": reg.get("时间窗"), "refs": reg.get("参照国"), "cards": C, "cats": cats, "chains": chains,
            "vers": vers, "sealed": sealed, "scores": L(f"{ev}/scores_named.json", {}), "hits": hits}


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for r, label in RUNS:
        data = build(r, label)
        (OUT / f"{r}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
        print(r, len(data["cards"]), "张卡", round(os.path.getsize(OUT / f"{r}.json") / 1e6, 2), "MB")
