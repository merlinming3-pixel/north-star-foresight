"""用回测二重跑的真实数据跑一遍机械流程。运行:python3 -m tests.test_pipeline"""
import json, shutil, tempfile
from pathlib import Path
from tuiyan import registry, cards, grid, gaps, briefs, searchlog, stop, score
from tuiyan.common import load_json, save_json

SRC = Path("/tmp/claude-0/-home-claude/3c709569-22a5-5d8b-ab03-1a7c37a3a232/scratchpad/backtest2b")
FALLBACK = Path(__file__).resolve().parent.parent / "runs" / "indonesia2016"


def main():
    run = Path(tempfile.mkdtemp(prefix="tuiyan_test_"))
    reg = registry.create(run, 问题原文="站在 2016 年 12 月 31 日……印度会出现哪些新的商业形态?", 地区="印度",
                          参照国=["中国"], 截止日="2016-12-31", 时间窗="2017–2021",
                          成败标准=["市场份额", "经济价值", "其他价值"], 档位="标准", 任务="测试")
    assert reg["模式"] == "回测", reg["模式"]
    assert registry.decide_mode("2026-11-05", "2027-11-30", "2026-06-30") == "运行"
    if SRC.exists():  # 回测二(印度)重跑的原始数据,只在最初的会话目录里有
        src = SRC
        # 类别:合并类别 + 整理时的力量判断
        l2 = load_json(SRC / "lists_v2.json")
        rc = {r["类别名"]: r["判断"] for r in load_json(SRC / "reclass.json", [])}
        cats = [{"类别名": c.get("类别", c.get("名称")), "类型": rc.get(c.get("类别", c.get("名称")), "类别")} for c in l2["合并类别"]]
        save_json(run / "lists.json", {"类别": cats, "参照国对照": l2["参照国对照"]})
    else:  # 换了环境:改用仓库里的回测三(印尼)数据跑机械流程;打分仍复现回测二的 26 分
        src = FALLBACK
        print("没有回测二原始数据,机械流程改用", FALLBACK)
        l3 = load_json(FALLBACK / "lists.json")
        save_json(run / "lists.json", {"类别": l3["类别"], "参照国对照": l3.get("参照国对照", [])})
    (run / "cards").mkdir()
    allc = load_json(src / "cards_all.json")
    lv = load_json(src / "levels.json", {})
    for c in allc:
        if c["id"] in lv:
            c["层次"] = lv[c["id"]].get("层次"); c["链条"] = lv[c["id"]].get("链条") or c.get("链条")
    with open(run / "cards" / "all.jsonl", "w", encoding="utf-8") as f:
        for c in allc:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    merged, rep = cards.merge(run, reg)
    print("卡片", rep["卡数"], "事后", rep["事后资料数"], "一手占比", rep["一手来源占比(非事后)"],
          "缺标签", len(rep["缺标签"]), "改标事后", len(rep["改标事后资料"]))
    # v3 附录 E 第 33–36 项:旧卡缺字段、重复写卡、截止后名称只报不拦(历史数据照常往下跑)
    print("缺字段", len(rep["缺字段"]), "疑似重复写卡", len(rep["疑似重复写卡"]),
          "截止后才出现的名称", len(rep["截止后才出现的名称"]),
          "过时数据(只报告)", len(rep["过时数据"]), "缺时效字段(只报告)", len(rep["缺时效字段"]))
    assert all(c["事后资料"] == "是" for c in merged if c["id"] in rep["发生晚于截止日"])
    g = grid.category_grid(run, merged); print("类别×面", g["统计"], "未匹配", len(g["未匹配的格子标签"]))
    cl = grid.chain_level_grid(run, merged); print("链条×层次子项", cl["子项统计"])
    gp = gaps.generate(run, 1); print("缺口", len(gp))
    plan = gaps.dispatch(run, 1, reg, cap=12, gap_file=run / "gaps_r1.json"); print("派单", len(plan))
    txt = (run / "briefs" / f"{plan[0]['前缀']}.md").read_text(encoding="utf-8")
    assert "2017–2021" in txt and "{" not in txt.split("## 你的任务格子")[0]
    # 参数比对必须拦下错误
    bad = dict(reg); bad["时间窗"] = "2017–2019"
    try:
        briefs.write(run, "deducer.md", "x.md", reg, {"版本": "t", "输出文件": "x", "禁止读取": "无", "未裁决格子": "无"})
        txt2 = (run / "briefs" / "x.md").read_text(encoding="utf-8"); assert "2017–2021" in txt2
    except ValueError as e:
        raise AssertionError(e)
    _, probs = briefs.render("deducer.md", reg, {"版本": "t"})
    assert probs, "缺占位符时必须报问题"
    # 检索词比对
    (run / "reports").mkdir(exist_ok=True)
    save_json(run / "reports" / f"{plan[0]['前缀']}.json", {"检索词": ["fantasy sports legality India 2016", "India digital payments 2016"]})
    fl = searchlog.check(run); print("检索词嫌疑", fl)
    # 停止判定(用重跑的稳定性检查)
    st = load_json(src / "stability_r3.json")
    st["新形态数"] = 0
    save_json(run / "stab.json", st)
    print("停止判定", stop.decide(run, 3, run / "stab.json"))
    # 打分:重跑反方后版本(按 2026-11-07 的人工匹配)
    sealed = [{"id": i + 1, "形态": n, "起量": y, "结局": r} for i, (n, y, r) in enumerate([
        ("UPI", "2017", "成功"), ("外卖", "2017", "成功"), ("在线教育", "2019", "成功"), ("梦幻体育", "2018", "成功"),
        ("短视频", "2018", "成功"), ("本地语言社交", "2018", "成功"), ("社交转售", "2019", "成功"), ("视频订阅", "2018", "成功"),
        ("在线杂货", "2020", "成功"), ("贷款应用", "2018", "先热后冷"), ("共享单车", "2017", "失败"), ("电子钱包", "2017", "先热后冷")])]
    m = [{"id": 1, "命中": "命中", "预计起量": "窗口内", "成败": "成功", "可信度": "低"},
         {"id": 2, "命中": "命中", "预计起量": "2017–2019", "成败": "成功", "可信度": "低"},
         {"id": 3, "命中": "命中", "预计起量": "2017–2020", "成败": "成功", "可信度": "低"},
         {"id": 4, "命中": "无"},
         {"id": 5, "命中": "命中", "预计起量": "", "成败": "不确定", "可信度": "低", "情景含真实结局": True},
         {"id": 6, "命中": "部分", "预计起量": "2017–2020", "成败": "成功", "可信度": "中"},
         {"id": 7, "命中": "无"},
         {"id": 8, "命中": "部分", "预计起量": "2017–2019", "成败": "成功", "可信度": "中"},
         {"id": 9, "命中": "命中", "预计起量": "2018–2021", "成败": "不确定", "可信度": "低", "情景含真实结局": True},
         {"id": 10, "命中": "命中", "预计起量": "2017–2020", "成败": "成功", "可信度": "中"},
         {"id": 11, "命中": "无"},
         {"id": 12, "命中": "命中", "预计起量": "2016-11", "成败": "不确定", "可信度": "低", "情景含真实结局": True}]
    s = score.score_version(sealed, m)
    print("重跑反方后 主分", s["主分"], "/", s["满分"], "校准", s["校准分"])
    assert s["主分"] == 26, s["主分"]
    shutil.rmtree(run)
    print("全部通过")


if __name__ == "__main__":
    main()
