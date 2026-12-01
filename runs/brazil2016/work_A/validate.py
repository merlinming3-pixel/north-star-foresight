# -*- coding: utf-8 -*-
import json, re, os
from collections import Counter
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cards = {c["id"]: c for c in json.load(open(os.path.join(BASE, "cards_all.json")))}
d = json.load(open(os.path.join(BASE, "deduction_A.json")))
txt = json.dumps(d, ensure_ascii=False)
pat = re.compile(r"\b(?:R\d{3}-\d{3}|S-\d{3})\b")
refs = set(pat.findall(txt))
missing = sorted(r for r in refs if r not in cards)
errs = []
if missing: errs.append(f"不存在的卡片 id: {missing}")
post = lambda i: cards[i]["事后资料"] == "是"
# 主依据不含事后卡
for f in d["形态"]:
    bad = [i for i in f["依据卡片"] if i in cards and post(i)]
    if bad: errs.append(f"{f['id']} 主依据含事后卡 {bad}")
    nonpost = [i for i in f["事后资料卡"] if i in cards and not post(i)]
    if nonpost: errs.append(f"{f['id']} 事后资料卡字段含非事后卡 {nonpost}")
    if f["污染自检"]["评级"] == "高" and f["可信度"] not in ("低",):
        errs.append(f"{f['id']} 污染高但可信度非低")
    j = f["所需前提联合概率"]
    if j is not None and j < 0.35 and f["成败"] == "成功" and f["可信度"] != "低":
        errs.append(f"{f['id']} 低联合概率仍标成功中以上")
    for k in ["四要素"]: pass
    for k in ["假设", "成立前提", "可观察信号", "证伪条件"]:
        if not f[k]: errs.append(f"{f['id']} 缺 {k}")
bad_core = [i for i in d["核心判断"]["依据卡片"] if post(i)]
if bad_core: errs.append(f"核心判断主依据含事后卡 {bad_core}")
for w in d["观察名单"]:
    b = [i for i in w["依据卡片"] if post(i)]
    if b: errs.append(f"观察名单含事后卡 {b}: {w['内容'][:20]}")
for e in d["补充关系边"]:
    b = [i for i in e["依据卡片"] if post(i)]
    if b: errs.append(f"关系边 {e['id']} 含事后卡 {b}")
edge_ids = {e["id"] for e in d["补充关系边"]}
for f in d["形态"]:
    for e in f["依据关系边"]:
        if e not in edge_ids: errs.append(f"{f['id']} 引用不存在的关系边 {e}")
n = len(d["形态"])
res = Counter(f["成败"] for f in d["形态"])
nf = res["失败"] + res["先热后冷"]
if not (12 <= n <= 25): errs.append(f"形态数 {n} 不在 12–25")
if nf < n / 4: errs.append(f"失败/先热后冷 {nf} < 1/4")
if len(d["观察名单"]) > 10: errs.append("观察名单超过 10")
if len(d["可能押错的判断"]) < 3: errs.append("可能押错的判断 < 3")
if len(d["外部冲击条件判断"]) < 3: errs.append("外部冲击 < 3")
print("引用卡片数:", len(refs), "不存在:", missing)
print("形态数:", n, dict(res), "失败或先热后冷:", nf)
print("污染分布:", dict(Counter(f["污染自检"]["评级"] for f in d["形态"])))
print("可信度分布:", dict(Counter(f["可信度"] for f in d["形态"])))
print("偏离默认档:", [(f["id"], f["默认可信度"], f["可信度"]) for f in d["形态"] if f["默认可信度"] != f["可信度"]])
# 主依据中事后卡统计(全文出现的事后卡仅允许在事后资料卡字段/确认现状备注)
print("错误:" if errs else "校验通过", errs)
