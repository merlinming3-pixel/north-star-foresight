"""附录 E 第 39–41、49–61 项的单元测试。运行:python3 -m tests.test_process_checks"""
import json
import tempfile
from pathlib import Path

from tuiyan import process_checks as P
from tuiyan import readlog, registry, rulecheck
from tuiyan.common import framework, load_json, save_json


def _run():
    base = Path(tempfile.mkdtemp(prefix="tuiyan_pc_"))
    run = base / "t2016"
    (run / "reports").mkdir(parents=True)
    return base, run


def test_registry_one_reference():  # 第 50 项
    base, run = _run()
    kw = dict(问题原文="q", 地区="某国", 截止日="2016-12-31", 时间窗="2017–2021", 成败标准=["x"], 档位="标准")
    try:
        registry.create(run, 参照国=["中国", "美国"], **kw)
        raise AssertionError("两个参照国应报错")
    except ValueError as e:
        assert "只选一个" in str(e)
    assert registry.create(run, 参照国="中国", **kw)["参照国"] == ["中国"]


def test_nothing_found_and_leads():  # 第 39、40 项
    base, run = _run()
    cell = "便利店|单位经济"
    save_json(run / "grid.json", {"类别": [{"类别名": "便利店", "格子": {"单位经济": {"状态": "空", "卡片": ["R301-001"]}}}]})
    save_json(run / "lists.json", {"类别": [{"类别名": "便利店", "子品类": ["社区店", "无人店"]}]})
    save_json(run / "cards_all.json", [{"id": "R301-001", "来源": "https://new.example.org/a", "格子": [cell]}])
    # 两次都由小模型、只写一种角度 → 不合格,重开一次
    save_json(run / "reports" / "R101.json", {"格子结果": {cell: "查无"}, "查无角度": {cell: ["英文"]}})
    save_json(run / "reports" / "R201.json", {"格子结果": {cell: "查无"}, "查无角度": {cell: ["英文"]}})
    st = {"尝试次数": {cell: 2}, "格子结局": {}, "重开": {}, "已处理新方向": [],
          "尝试记录": {cell: [{"轮次": 1, "任务": "R101", "已有卡": [], "子品类": ["社区店"]},
                          {"轮次": 2, "任务": "R201", "已有卡": [], "子品类": ["社区店"]}]}}
    save_json(run / "state.json", st)
    disp = {"任务": {"R101": {"模型": "sonnet"}, "R201": {"模型": "sonnet"}}}
    nf = P.nothing_found_audit(run, disp, apply=True)
    assert nf and set(nf[0]["缺"]) == {"只用了一种方法", "没有一次由大模型专找一手"}, nf
    s = load_json(run / "state.json")
    assert cell in s["重开"] and s["查无复查"] == [cell]
    save_json(run / "reports" / "R201.json", {"格子结果": {cell: "查无"}, "查无角度": {cell: ["本地语言", "官方统计"]}})
    assert not P.nothing_found_audit(run, {"任务": {"R101": {"模型": "sonnet"}, "R201": {"模型": "opus"}}})
    # 报告校验:查无要写两种角度
    assert P.nothing_found_report_problems({"格子结果": {cell: "查无"}, "查无角度": {cell: ["英文"]}})
    assert not P.nothing_found_report_problems({"格子结果": {cell: "查无:x"}, "查无角度": {cell: ["英文", "协会"]}})
    # 新线索:别的任务写进来的新来源卡、新挂的子品类、不可达网站后来取到了
    s["重开"] = {}
    s["格子结局"] = {"便利店|制度": "不可达"}
    s["不可达"] = {"便利店|制度": {"轮次": 2, "说明": "不可达:stats.example.gov 拒绝程序访问"}}
    s["尝试次数"]["便利店|制度"] = 1
    save_json(run / "state.json", s)
    allc = load_json(run / "cards_all.json") + [{"id": "R301-002", "来源": "https://stats.example.gov/t1", "格子": ["x|y"]}]
    save_json(run / "cards_all.json", allc)
    leads = P.reopen_leads(run, apply=True)
    kinds = {(x["格子"], x["线索类型"]) for x in leads}
    assert {(cell, "新来源"), (cell, "新名称或子品类"), ("便利店|制度", "网站可达")} <= kinds, leads
    s = load_json(run / "state.json")
    assert cell in s["重开"] and "便利店|制度" in s["重开"] and s["已用线索"]
    s["重开"] = {}
    save_json(run / "state.json", s)
    P.reopen_leads(run, apply=True)
    assert not load_json(run / "state.json")["重开"], "同一条线索只用一次"


def test_stability():  # 第 41 项
    base, run = _run()
    save_json(run / "draft_deduction.json", {"形态": [{"id": "F01", "可信度": "低", "成败": "成功"}]})
    save_json(run / "new_cards_r3.json", ["R301-001"])
    ok = {"形态变化": [{"形态": "F01", "变化": "可信度低→中", "依据新卡": ["R301-001"]}], "改判后形态": [{"id": "F01", "可信度": "中"}]}
    assert not P.stability_problems(run, ok, 3)
    bad = {"形态变化": [{"形态": "F01", "变化": "可信度低→高", "依据新卡": ["R101-001"]}], "改判后形态": [{"id": "F01", "可信度": "高"}]}
    p = " ".join(P.stability_problems(run, bad, 3))
    assert "一档" in p and "不是本轮新卡" in p, p
    nocite = {"形态变化": [{"形态": "F01", "变化": "成败改失败"}], "改判后形态": [{"id": "F01", "成败": "失败"}]}
    assert P.stability_problems(run, nocite, 3)
    nocite["形态变化"][0]["无新卡原因"] = "按已有卡重读"
    assert not P.stability_problems(run, nocite, 3)


def test_deduction_modules_and_labels():  # 第 49、57 项
    reg = {"任务": "启示分读者;历史参照只作旁证;2030 年以后单列远景"}
    ded = {"形态": [{"id": "F1", "来源标注": ["检索证据"], "依据卡片": ["R1-1"], "可信度": "中"}],
           "核心判断": {"来源标注": ["推断"], "可信度": "高"}}
    p = " ".join(P.deduction_problems(reg, ded))
    assert "历史参照" in p and "远景" in p and "不能标'高'" in p, p
    ded["历史参照"] = [{"时代": "电气化", "标注": "历史常识,非卡片"}]
    ded["远景(时间窗以后)"] = {"标注": "远景,非窗口内可证伪判断", "主线": [{"分叉": "x"}]}
    ded["核心判断"]["可信度"] = "中"
    assert not P.deduction_problems(reg, ded), P.deduction_problems(reg, ded)
    ded["远景(时间窗以后)"]["主线"][0]["成败"] = "成功"
    assert P.module_problems(reg, ded)
    assert P.source_label_problems({"形态": [{"id": "F2"}]}) and P.source_label_problems(
        {"形态": [{"id": "F3", "来源标注": ["记忆"]}]})


def test_sealed():  # 第 51 项
    reg = {"问题原文": "某国零售与餐饮会出现哪些新业态?"}
    n = framework()["调度"]["封存清单条目数"]
    items = [{"id": i, "形态": "x", "起量": "2018", "结局": "失败" if i < 3 else "成功", "方面": ["零售" if i % 2 else "餐饮"]}
             for i in range(n)]
    assert P.sealed_problems(items, reg) == ([], True)
    assert not P.sealed_problems(items[:8], reg)[1], "少于配置的条目数不能用"
    items[0]["方面"] = ["观念"]
    p, ok = P.sealed_problems(items, reg)
    assert ok and any("照抄问题原文" in x for x in p) and any("至少 2 项" in x for x in p), p


def test_lists():  # 第 59、60 项
    lists = {"是否饱和": True, "驱动反推": [{"驱动": "a"}], "主体反推": [{"公司或机构": "b"}],
             "饱和记录": [{"清单": "L1", "新增类别": [f"c{i}" for i in range(30)]},
                      {"清单": "L2", "新增类别": ["c1"], "新增类别数": 1},  # 与 L1 重名,复算为 0
                      {"清单": "L3", "新增类别": ["d1"]}]}
    s = P.saturation(lists)
    assert [x["新增"] for x in s["逐份"]] == [30, 0, 1] and s["饱和"] and s["问题"], s
    assert P.list_problems(lists) == s["问题"]
    lists["饱和记录"][2]["新增类别"] = ["d1", "d2", "d3"]
    p = " ".join(P.list_problems(lists))
    assert "复算清单饱和不成立" in p, p
    assert any("驱动反推" in x for x in P.list_problems({"是否饱和": False, "饱和记录": []}))


def test_subitem_sources():  # 第 56 项
    fw = framework()
    assert not rulecheck.subitem_source_problems(fw)
    assert "回测四" in fw["链条×层次子项出处"]["E制度|宏观|制度变化候选(监管者已露头、窗口内可能推出的制度)"]
    bad = json.loads(json.dumps(fw))
    bad["链条×层次必查表"]["E制度|中观"].append("新子项")
    assert rulecheck.subitem_source_problems(bad)


def test_glossary_reminder():  # 第 54 项
    from tuiyan import report_check as R
    base, run = _run()
    f = run / "r.md"
    f.write_text("正文 GMV。其余用语见附录「名词解释」。\n\n**名词解释**\n\n| 名词 | 解释 |\n| --- | --- |\n"
                 "| GMV | 成交总额 |\n| 把握(中 / 低) | x |\n| 某新词 | y |\n\n后文\n", encoding="utf-8")
    assert R.explained_terms(f) == ["GMV", "把握(中 / 低)", "某新词"]
    assert R.glossary_unlisted(f, "线上交易与零售") == ["某新词"]


def test_stale_hint():  # 第 55 项(不联网)
    from tuiyan import data
    out = data._stale({"观测值": [["2023-01-01", 1]], "频率": "monthly"}, "2026-11-13")
    assert "FRED" in out.get("提示", "")
    assert "提示" not in data._stale({"观测值": [["2026-08-01", 1]], "频率": "monthly"}, "2026-11-13")


def test_readlog():  # 第 61 项
    base, run = _run()
    ev = base / "t2016_eval"
    ev.mkdir()
    (base / "other2019").mkdir()
    (run / "briefs").mkdir()
    brief = run / "briefs" / "deducer_formal_A.md"
    brief.write_text(f"- 不要读取:{ev}/ 整个目录;{base}/ 下其他运行目录;briefs/ 下除本说明外的所有文件;"
                     f"draft_deduction*.json、keycells_r*.json\n", encoding="utf-8")
    tr = base / "t.jsonl"
    calls = [{"name": "Read", "input": {"file_path": str(run / "cards_all.json")}},
             {"name": "Read", "input": {"file_path": str(brief)}},
             {"name": "Read", "input": {"file_path": "draft_deduction.json"}},
             {"name": "Bash", "input": {"command": f"cat {ev}/sealed.json | head"}},
             {"name": "Bash", "input": {"command": f"python3 -I {readlog.REPO}/tuiyan/fetch.py https://x.gov/a"}},
             {"name": "Grep", "input": {"pattern": "x", "path": str(base / "other2019")}},
             {"name": "Read", "input": {"file_path": str(run / "briefs" / "R101.md")}}]
    tr.write_text("\n".join(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", **c}]}})
                            for c in calls), encoding="utf-8")
    job = {"id": "正式推演A", "角色": "正式推演", "类型": "运行目录", "工作目录": str(run), "说明": str(brief)}
    r = readlog.check_job(run, ev, job, [tr])
    bad = sorted(Path(v["路径"]).name for v in r["违规"])
    assert bad == ["R101.md", "draft_deduction.json", "other2019", "sealed.json"], r["违规"]
    assert readlog.read_problems(run, ev, job, [tr]) and job["读取核对"] != "通过"
    j2 = {**job, "派发时间": None}
    assert readlog.read_problems(run, ev, j2) == [] and j2["读取核对"] == "无读取记录"
    # 总控(L13.2):直接读 eval 算违规,经 tuiyan 程序读不算
    ctl = base / "c.jsonl"
    ctl.write_text("\n".join(json.dumps({"type": "tool_use", "name": "Bash", "input": {"command": c}})
                             for c in (f"python3 -m tuiyan.cli score {ev}/sealed.json m o", f"cat {ev}/sealed.json")))
    assert [x["路径"] for x in readlog.controller(run, [ctl])] == [f"{ev}/sealed.json"]


def test_report6_fixes():
    """2026-11-24 程序修整(v3 附录 A 末行)的回归用例。"""
    import tempfile
    from datetime import datetime
    from tuiyan import critique, readlog
    from tuiyan.orchestrate import QUOTA_HIT
    # 额度被拒只认写明的说法
    assert QUOTA_HIT.search("本回合额度用尽") and not QUOTA_HIT.search("按动作额度计价")
    # 判断类反方意见逐条有裁决;修订记录键名认"形态 id"
    crit = {"逐个形态": [{"id": "F01", "意见类型": "判断"}, {"id": "F02", "意见类型": "违规"}],
            "对核心判断的意见": [{"意见类型": "判断", "意见": "x"}], "对共同前提的意见": [{"前提": "P1", "意见类型": "判断"}]}
    assert critique.verdict_gaps({"修订记录": []}, crit) == ["F01", "核心判断", "P1"]
    done = {"修订记录": [{"形态 id": "F01", "裁决": "采纳"}, {"对象": "核心判断"}, {"形态": "P1", "裁决": "不采纳"}]}
    assert critique.verdict_gaps(done, crit) == []
    # 复利年数对基数年份
    f = {"id": "F9", "潜在规模": {"当前规模": "2025 年 100 亿美元(R1-001)", "窗口末估计": {"低": 1, "中": 146.41, "高": 2, "单位": "亿美元(2030 年)"},
                               "算式": {"中": "100 × (1+0.1)^4 = 146.41"}, "算式说明": "基数引 R1-001"}}
    assert any("复利 5 年" in x for x in critique.formula_problems({"形态": [f]}))
    f["潜在规模"]["算式"]["中"] = "100 × (1+0.1)^5 = 161.05"
    f["潜在规模"]["窗口末估计"]["中"] = 161.05
    assert not any("复利" in x for x in critique.formula_problems({"形态": [f]}))
    # 禁读核对只看这一次派发以后的调用
    with tempfile.TemporaryDirectory() as d:
        tr = Path(d) / "t.jsonl"
        ev = lambda ts, cmd: json.dumps({"timestamp": ts, "type": "assistant",
                                         "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]}})
        tr.write_text(ev("2026-11-24T10:00:00Z", "ls /x/old") + "\n" + ev("2026-11-24T12:00:00Z", "ls /x/new"))
        since = datetime.fromisoformat("2026-11-24T11:00:00+00:00").timestamp()
        assert len(readlog.tool_calls(tr)) == 2 and len(readlog.tool_calls(tr, since)) == 1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("通过", name)
    print("全部通过")
