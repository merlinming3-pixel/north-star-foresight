import json,re
B="/home/claude/tuiyan-agent/runs/brazil2016"
cards={c["id"]:c for c in json.load(open(f"{B}/cards_all.json"))}
d=json.load(open(f"{B}/draft_deduction.json"))
keys=["核心判断","共同前提","形态","可能押错的判断","外部冲击条件判断","截止前已失败的确认现状","观察名单","未纳入的方向","补充关系边","整体推理","回显参数"]
print("顶层键齐全:", all(k in d for k in keys))
refs=set(re.findall(r"R\d{3}-\d{3}",json.dumps(d,ensure_ascii=False)))
miss=[r for r in refs if r not in cards]
print("引用卡片", len(refs), "不存在", miss)
ph=[(f["id"],i) for f in d["形态"] for i in f["依据卡片"] if cards[i]["事后资料"]=="是"]
ph+=[("核心判断",i) for i in d["核心判断"]["依据卡片"] if cards[i]["事后资料"]=="是"]
print("主依据中的事后卡:", ph)
req=["id","名称","类型","类型原因","假设","成立前提","可观察信号","证伪条件","成败","预计起量","成败说明","依据卡片","依据关系边","可信度","污染自检","依赖格子","不确定性","事后资料卡","默认可信度","可信度理由"]
print("形态字段缺失:", [(f["id"],k) for f in d["形态"] for k in req if k not in f])
print("观察名单", len(d["观察名单"]), "押错", len(d["可能押错的判断"]), "冲击", len(d["外部冲击条件判断"]))
