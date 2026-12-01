"""命令行入口。总控(人或主智能体)按流程依次调用;需要判断的步骤由子智能体读生成的说明去做。

  python -m tuiyan.cli init RUN --问题 ... --地区 ... --参照国 美国 --截止日 2016-12-31 --时间窗 2017–2021 --档位 测试期最高
  python -m tuiyan.cli brief RUN <模板> <输出名> [--extra '{"k":"v"}']
  python -m tuiyan.cli merge RUN          # 合并校验卡片,重算两张覆盖表
  python -m tuiyan.cli gaps RUN N [--keycells 文件]
  python -m tuiyan.cli rank RUN N         # 读排序结果,按检索档位筛选;新方向升类别
  python -m tuiyan.cli dispatch RUN N [--cap 12] [--focus 文字]
  python -m tuiyan.cli searchlog RUN
  python -m tuiyan.cli stop RUN N [--stability 文件]
  python -m tuiyan.cli reopen RUN 格子 线索
  python -m tuiyan.cli score sealed.json match.json out.json

init 之后,其余步骤可以交给总调度串起来:python -m tuiyan.orchestrate next RUN(见 tuiyan/orchestrate.py)。
"""
import argparse
import json

from . import briefs, cards, gaps, grid, registry, score, searchlog, stop


def main(argv=None):
    p = argparse.ArgumentParser(prog="tuiyan")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("init")
    a.add_argument("run")
    a.add_argument("--问题", required=True)
    a.add_argument("--地区", required=True)
    a.add_argument("--参照国", required=True, help="只选一个(L1.9);别国头部公司放进清单的全球头部")
    a.add_argument("--截止日", required=True)
    a.add_argument("--时间窗", required=True)
    a.add_argument("--成败标准", default="市场份额,经济价值,其他价值")
    a.add_argument("--档位", default="测试期最高")
    a.add_argument("--任务", default="")
    a.add_argument("--核对表", default="", help="config/checklists/ 下的文件名,或'自动';默认见 framework.json")
    a.add_argument("--报告语言", default="", help="客户要的报告语言,逗号分隔,第一个是主语言(如 en,ja);中文正本总会保留。没填则第 10 步不派发")
    a.add_argument("--货币", default="", help="报告金额用的货币;默认目标国本币,另要换算写如 USD,CNY")
    a.add_argument("--读者", default="", help="管理层 / 投资者 / 业务团队等,决定用词深浅")
    a.add_argument("--报告版本", default="", help="概览版 / 简版 / 标准版 / 深度研究版 / 定制版,逗号分隔;默认标准版。"
                   "定制专题写进登记表'定制专题'(编号、题目),总调度第 10 步据此派专题推演与撰稿")

    b = sub.add_parser("brief")
    b.add_argument("run"); b.add_argument("template"); b.add_argument("out"); b.add_argument("--extra", default="{}")

    m = sub.add_parser("merge"); m.add_argument("run")

    g = sub.add_parser("gaps"); g.add_argument("run"); g.add_argument("rnd", type=int); g.add_argument("--keycells")

    r = sub.add_parser("rank"); r.add_argument("run"); r.add_argument("rnd", type=int)

    d = sub.add_parser("dispatch")
    d.add_argument("run"); d.add_argument("rnd", type=int); d.add_argument("--cap", type=int, default=12)
    d.add_argument("--focus", default=""); d.add_argument("--file")

    s = sub.add_parser("searchlog"); s.add_argument("run")

    t = sub.add_parser("stop"); t.add_argument("run"); t.add_argument("rnd", type=int); t.add_argument("--stability")

    o = sub.add_parser("reopen"); o.add_argument("run"); o.add_argument("key"); o.add_argument("clue")

    c = sub.add_parser("score"); c.add_argument("sealed"); c.add_argument("match"); c.add_argument("out")

    x = p.parse_args(argv)
    show = lambda obj: print(json.dumps(obj, ensure_ascii=False, indent=1)[:3000])

    if x.cmd == "init":
        reg = registry.create(x.run, 问题原文=x.问题, 地区=x.地区, 参照国=x.参照国.split(","), 截止日=x.截止日,
                              时间窗=x.时间窗, 成败标准=x.成败标准.split(","), 档位=x.档位, 任务=x.任务 or x.地区,
                              核对表=x.核对表,
                              **({"报告语言": {"主语言": x.报告语言.split(",")[0], "附加": x.报告语言.split(",")[1:]}}
                                 if x.报告语言 else {}),
                              **({"货币": x.货币.split(",")} if x.货币 else {}), **({"读者": x.读者} if x.读者 else {}),
                              **({"报告版本": x.报告版本.split(",")} if x.报告版本 else {}))
        show(reg)
    elif x.cmd == "brief":
        reg = registry.load(x.run)
        print(briefs.write(x.run, x.template, x.out, reg, json.loads(x.extra)))
    elif x.cmd == "merge":
        reg = registry.load(x.run)
        allc, rep = cards.merge(x.run, reg)
        gr = grid.category_grid(x.run, allc)
        cl = grid.chain_level_grid(x.run, allc)
        show({"卡片": {k: (v if not isinstance(v, list) else len(v)) for k, v in rep.items()},
              "类别×面": gr["统计"], "未匹配格子标签": len(gr["未匹配的格子标签"]), "链条×层次子项": cl["子项统计"]})
    elif x.cmd == "gaps":
        out = gaps.generate(x.run, x.rnd, x.keycells)
        from collections import Counter
        show({"缺口数": len(out), "按类型": Counter(g["类型"] for g in out)})
    elif x.cmd == "rank":
        reg = registry.load(x.run)
        keep, low = gaps.apply_rank(x.run, x.rnd, reg["档位"])
        added = gaps.promote_directions(x.run, x.rnd)
        show({"要补": len(keep), "低相关未补": len(low), "新方向升为类别": added})
    elif x.cmd == "dispatch":
        reg = registry.load(x.run)
        show(gaps.dispatch(x.run, x.rnd, reg, x.cap, x.focus, x.file))
    elif x.cmd == "searchlog":
        f = searchlog.check(x.run)
        show({"带嫌疑词的检索": len(f["明细"]), "汇总": f["汇总"]})
    elif x.cmd == "stop":
        show(stop.decide(x.run, x.rnd, x.stability))
    elif x.cmd == "reopen":
        gaps.reopen(x.run, x.key, x.clue); print("已重开", x.key)
    elif x.cmd == "score":
        out = score.run(x.sealed, x.match, x.out)
        show({k: {"主分": v["主分"], "满分": v["满分"], "校准分": v["校准分"]} for k, v in out.items()})


if __name__ == "__main__":
    main()
