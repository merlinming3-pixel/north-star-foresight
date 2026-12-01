"""时效(v3 L4.19、L5.8 更新数据、L11.17)的单元测试。运行:python3 -m tests.test_timeliness"""
import json
import re
import tempfile
from pathlib import Path

from tuiyan import cards as K
from tuiyan import orchestrate as O
from tuiyan import registry, report_check, timeliness as T, verify
from tuiyan.common import load_json, save_json

CUT = "2026-11-13"


def _card(**kw):
    c = {"id": "R201-001", "事实": "x", "发生时间": "2026-09", "发布日期": "2026-10-10", "主体": ["甲"], "地区": "美国",
         "数值": "4.3%", "数据期": "2026-09", "发布频率": "月", "最新一期核对": "BLS 官网 2026-11-07 查:最新一期即此",
         "来源": "https://bls.example.gov/a", "来源名称": "BLS", "来源类型": "官方统计", "来源立场": "官方", "事后资料": "否",
         "原文核对": "是", "格子": ["AI 招聘|规模与采用"], "回答": "规模", "链条": ["C人群行为与需求"], "层次": "宏观",
         "可信度初评": "高", "备注": ""}
    c.update(kw)
    return c


def _run(mode="运行", cutoff=CUT):
    base = Path(tempfile.mkdtemp(prefix="tuiyan_tl_"))
    run = base / "t2026"
    registry.create(run, 问题原文="q", 地区="美国", 参照国=["中国"], 截止日=cutoff, 时间窗="2026-11–2030",
                    成败标准=["市场份额"], 档位="标准", 模式=mode)
    for d in ("cards", "reports", "checks", "briefs"):
        (run / d).mkdir(exist_ok=True)
    return run


def test_frequency_staleness():
    a = lambda **kw: T.assess(_card(**kw), CUT)["状态"]
    # 月度:允许 2 个月;季度 4;年度 15(数据期结束月早于截止日超过这些月数算过时)(2025 年度数据在 2026-11 仍算最新,2024 过时)
    assert a(数据期="2026-09") == "最新" and a(数据期="2026-08", 最新一期核对="BLS 2026-11-07 查") == "过时"
    assert a(数据期="2026Q3", 发布频率="季", 最新一期核对="BEA 查") == "最新"
    assert a(数据期="2026Q2", 发布频率="季", 最新一期核对="BEA 查") == "过时"  # 止于 6 月,早 5 个月 > 4
    assert a(数据期="2025", 发布频率="年", 最新一期核对="年报") == "最新"
    assert a(数据期="2024", 发布频率="年", 最新一期核对="年报") == "过时"
    assert a(数据期="2025H2", 发布频率="半年", 最新一期核对="中报") == "过时"  # 2026H1 中报应已发布
    # 年度报告、年度调查按版次:上一版发布超过 12 个月,当年版应已发布
    assert a(数据期="2025 年版", 发布频率="年", 发布日期="2025-07-29", 最新一期核对="官网查") == "过时"
    assert a(数据期="2026 年版", 发布频率="年", 发布日期="2026-07-20", 最新一期核对="官网查") == "最新"
    assert a(数据期="2025 年版", 发布频率="年", 发布日期="2025-07-29", 最新一期核对="2026 年版尚未发布") == "已交代"
    # 日更:按天,超过 7 天算过时
    assert a(数据期="2026-11-12", 发布频率="日") == "最新"
    assert a(数据期="2026-10-30", 发布频率="日", 最新一期核对="外汇交易中心") == "过时"
    # 最新一期核对写了更新的一期 → 过时(历史对照除外);写的就是这一期 / 明确说法 → 已交代
    # 版次只和版次比:数据期写版次时"最新为 2026 年版"算更新一期;数据期写年份时版次名不当数据期(2026 年版常含 2025 年数)
    assert a(数据期="2025 年版", 发布频率="年", 发布日期="2026-03-01", 最新一期核对="官网 2026-11-01 查:最新为 2026 年版") == "过时"
    assert a(数据期="2025", 发布频率="年", 最新一期核对="官网 2026-11-01 查:最新为 2026 年版") == "最新"
    # 发布、提交、查询日期不是数据期(附录 E 第 78 项)
    assert a(数据期="2026Q3", 发布频率="季", 最新一期核对="最新一期为 2026Q3(2026-10-30 提交的 10-Q)") == "最新"
    assert a(数据期="2026-09", 发布频率="月", 最新一期核对="最新为 2026-09,于 2026-10-20 发布;2026-11-18 查") == "最新"
    # 区间取止期;L4.19 列的明确说法都认
    assert a(数据期="2026年1–9月", 发布频率="月") == "最新"
    assert a(数据期="2024", 发布频率="年", 最新一期核对="2025 年数是否发布未能核实") == "已交代"
    assert a(数据期="2024", 发布频率="年", 最新一期核对="只有第三方测算") == "已交代"
    assert a(数据期="2025 年版", 发布频率="年", 发布日期="2026-03-01", 最新一期核对="最新为 2026 年版", 备注="历史对照") == "已交代"
    assert a(数据期="2024", 发布频率="年", 最新一期核对="官网 2026-11-01 查:2025 年版尚未发布") == "已交代"
    assert a(数据期="2024", 发布频率="年", 最新一期核对="官网查:最新为 2024") == "已交代"
    assert a(数据期="2026-02", 发布频率="季", 最新一期核对="最新为 2026 Q1", 发生时间="2026-02") == "已交代"  # 同一季度里的某月不算更新
    # 预测值不是更新的一期
    assert a(数据期="2025", 发布频率="年", 最新一期核对="最新为 2026 年预测") == "最新"
    # 缺字段的旧卡:按发生时间、默认 12 个月
    old = _card(数据期="", 发布频率="", 最新一期核对="", 发生时间="2025-06")
    assert T.assess(old, CUT)["状态"] == "过时" and T.assess(old, CUT)["按发生时间"]
    assert T.assess(dict(old, 发生时间="2025"), CUT)["状态"] == "最新"
    # 年度平均:提醒查高频序列
    assert T.higher_freq_hint(_card(事实="2025 年年均失业率 4.2%", 数据期="2025", 发布频率="年"))
    assert not T.higher_freq_hint(_card())
    # 回测以截止日为准
    assert T.assess(_card(数据期="2014", 发布频率="年", 最新一期核对="年报"), "2016-12-31")["状态"] == "过时"
    assert T.assess(_card(数据期="2015", 发布频率="年", 最新一期核对="年报"), "2016-12-31")["状态"] == "最新"


def test_event_exempt_and_fields():
    ev = _card(数值="5000 万美元", 数据期="", 发布频率="一次性", 最新一期核对="", 发生时间="2023-03")
    assert T.assess(ev, CUT)["状态"] == "事件" and T.missing_fields(ev) == []
    law = _card(数值="25%", 数据期="", 发布频率="", 最新一期核对="", 来源类型="官方文件", 发生时间="2024-01")
    assert T.assess(law, CUT)["状态"] == "事件" and T.missing_fields(law) == []
    assert T.missing_fields(_card(数值=None, 数据期="", 发布频率="")) == [], "没有数值的卡不要求"
    m = T.missing_fields(_card(数据期="", 最新一期核对=""))
    assert m == ["数据期", "最新一期核对"], m
    assert any("发布频率" in x for x in T.missing_fields(_card(发布频率="偶尔")))
    assert T.freq_of({"发布频率": "季度"}) == "季" and T.freq_of({"发布频率": "不定期"}) == "年"
    # 卡片格式字段与 cards.FIELDS 一致(test_orchestrate 也核对);三字段在 FIELDS 里
    assert all(k in K.FIELDS for k in T.TIME_FIELDS)
    # 检索交回(运行模式):缺字段、过时又没交代的打回;事件卡不打回
    p = T.card_problems([_card(id="R1-1", 数据期=""), _card(id="R1-2", 数据期="2025-01", 最新一期核对="查了"), ev], CUT)
    assert len(p) == 2 and "R1-1" in p[0] and "R1-2" in p[1], p
    assert T.card_problems([_card(), ev], CUT) == []


def test_orchestrate_validate_sends_back():
    run = _run()
    e = {k: registry.load(run)[k] for k in ("问题原文", "地区", "截止日", "时间窗", "模式")}
    job = {"id": "R201", "工作目录": str(run), "输出": ["reports/R201.json", "cards/R201.jsonl"], "角色": "检索", "类型": "运行目录"}

    def put(cs, **rep):
        (run / "cards" / "R201.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cs))
        save_json(run / "reports" / "R201.json", {"格子结果": {"AI 招聘|规模与采用": "满足"}, "检索次数": 12,
                                                  "打开原文次数": 3, "回显参数": e, **rep})
        return O.validate(run, job)[0]

    assert put([_card()], 需协助=[]) == []
    p = " ".join(put([_card(数据期=""), _card(id="R201-002", 数据期="2025-03", 最新一期核对="查过")]))
    assert "缺时效字段" in p and "不是最新一期" in p, p
    p = " ".join(put([_card()], 需协助=[{"来源": "Gartner"}]))
    assert "需协助" in p, p
    # 回测:不打回时效(只在合并时报告)
    save_json(run / "registry.json", dict(registry.load(run), 模式="回测", 截止日="2026-11-13"))
    e["模式"] = "回测"
    assert not any("时效" in x for x in put([_card(数据期="")]))


def test_report_check_strict():
    run = _run()
    cs = [_card(id="R101-001", 数据期="2024", 发布频率="年", 最新一期核对="年报查"),          # 过时
          _card(id="R101-002", 数据期="2026-09"),                                          # 最新
          _card(id="R101-003", 数值="1 亿美元", 发布频率="一次性", 数据期="", 发生时间="2023-05"),  # 事件
          _card(id="R101-004", 数据期="2024", 发布频率="年", 最新一期核对="年报查"),          # 过时,数据时点说明里交代
          _card(id="R101-005", 数据期="", 发布频率="", 最新一期核对="", 发生时间="2025-03")]  # 旧卡缺字段,按 12 个月
    (run / "cards" / "R101.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cs))
    rp = run / "client_reports" / "r.md"
    rp.parent.mkdir()
    rp.write_text("\n".join([
        "## 数据时点说明", "", "| 数据 | 取哪一期 | 原因 |", "|---|---|---|", "| 收入 | 2024(R101-004) | 2025 年报尚未发布 |", "",
        "## 正文",
        "此前收入为 10 亿(R101-001)。",              # "此前"不再算交代
        "失业率 4.3%(R101-002)。",
        "公司融资 1 亿美元(R101-003)。",
        "收入 12 亿(R101-004)。",
        "用户 3 亿(R101-005),历史上曾更高。",         # "历史""曾"不算
        "用户 3 亿(R101-005,历史对照)。",             # 明确说法算
    ]), encoding="utf-8")
    t = report_check.timeliness(run, rp)
    got = sorted((x["卡"], x["行"]) for x in t["未交代的旧数据"])
    assert got == [("R101-001", 8), ("R101-005", 12)], t
    assert t["已交代的旧数据"] == 3, t  # 数据时点说明表里一处 + 正文 R101-004 + 写了"历史对照"的 R101-005
    # 已被更新的旧卡:引用要交代
    save_json(run / "reports" / "U301.json", {"更新结果": [{"id": "R101-002", "结果": "已更新", "新卡": "U301-001"}]})
    (run / "cards" / "U301.jsonl").write_text(json.dumps(_card(id="U301-001", 数据期="2026-10"), ensure_ascii=False) + "\n")
    t = report_check.timeliness(run, rp)
    assert ("R101-002", "已被更新") in {(x["卡"], x["状态"]) for x in t["未交代的旧数据"]}, t


def test_update_selection_and_writeback():
    run = _run()
    cs = [_card(id="R101-001", 数据期="2024", 发布频率="年", 最新一期核对="年报"),            # 主依据、过时
          _card(id="R101-002", 数据期="2025-01", 最新一期核对="查过", 格子=["甲|单位经济"]),  # 不足格子里、过时
          _card(id="R101-003"),                                                         # 最新
          _card(id="R101-004", 数值="1 亿", 发布频率="一次性", 数据期="", 发生时间="2022"),   # 事件
          _card(id="R101-005", 数据期="2023", 发布频率="年", 最新一期核对="x", 事后资料="是"),  # 事后资料不挑
          _card(id="R101-006", 数据期="2023", 发布频率="年", 最新一期核对="x")]               # 其他过时
    save_json(run / "cards_all.json", cs)
    save_json(run / "grid.json", {"类别": [{"类别名": "甲", "格子": {"单位经济": {"状态": "不足", "卡片": ["R101-002"]}}}]})
    save_json(run / "deduction_A.json", {"形态": [{"id": "F01", "主依据卡片": ["R101-001", "R101-003"]}]})
    got = verify.update_candidates(run, 2)
    assert [(x["id"], x["理由"]) for x in got] == [("R101-001", "推演主依据"), ("R101-002", "所在格子差一点达标"),
                                                 ("R101-006", "其他过时卡")], got
    assert [x["id"] for x in verify.update_candidates(run, 2, limit=1)] == ["R101-001"]
    plan = verify.dispatch_updates(run, 2, registry.load(run), size=2)
    assert [p["前缀"] for p in plan] == ["U201", "U202"] and plan[0]["卡片"] == ["R101-001", "R101-002"]
    brief = (run / "briefs" / "U201.md").read_text(encoding="utf-8")
    assert "R101-001" in brief and "推演主依据" in brief and "已是最新" in brief and not re.search(r"\{(更新卡片|记忆边界|可用工具|卡片格式|前缀)\}", brief)
    assert verify.update_candidates(run, 3) == [], "每张卡只派一次"
    # 写回:已更新 → 旧卡被更新、新卡更新自;已是最新 → 最新一期核对写明;不计达标
    (run / "cards").mkdir(exist_ok=True)
    for c in cs:
        with open(run / "cards" / "R101.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    new = _card(id="U201-001", 数据期="2025", 发布频率="年", 最新一期核对="年报 2026-03 发布:最新一期即此", 备注="更新 R101-001")
    (run / "cards" / "U201.jsonl").write_text(json.dumps(new, ensure_ascii=False) + "\n")
    rep = {"更新结果": [{"id": "R101-001", "结果": "已更新", "新卡": "U201-001", "最新一期": "2025"},
                     {"id": "R101-002", "结果": "已是最新", "最新一期核对": "官网 2026-11-10 查:2025-01 后停止发布"}],
           "需协助": [], "检索次数": 4, "回显参数": {k: registry.load(run)[k] for k in ("问题原文", "地区", "截止日", "时间窗", "模式")}}
    save_json(run / "reports" / "U201.json", rep)
    allc = {c["id"]: c for c in K.load_all(run)[0]}
    assert allc["R101-001"]["被更新"] == "U201-001" and allc["U201-001"]["更新自"] == "R101-001"
    assert T.assess(allc["R101-001"], CUT)["状态"] == "已被更新"
    assert T.assess(allc["R101-002"], CUT)["状态"] == "已交代", allc["R101-002"]
    from tuiyan import grid
    from tuiyan.common import framework
    st = grid._status(["R101-001", "U201-001"], allc, framework())
    assert st["独立来源数"] == 1, "被更新的旧卡不计达标,新卡接替"
    # 更新任务校验
    job = {"id": "U201", "工作目录": str(run), "输出": ["reports/U201.json", "cards/U201.jsonl"], "角色": "检索",
           "类型": "更新", "更新卡": ["R101-001", "R101-002"]}
    assert O.validate(run, job)[0] == [], O.validate(run, job)
    save_json(run / "reports" / "U201.json", {**rep, "更新结果": [{"id": "R101-001", "结果": "已更新", "新卡": "U201-009"},
                                                              {"id": "R101-002", "结果": "已是最新"}]})
    p = " ".join(O.validate(run, job)[0])
    assert "新卡 id" in p and "最新一期核对" in p, p


def test_supplement_update():
    """L10.14 + L4.19:推演定稿后只更新数据(supplement --更新),优先报告所据版本的主依据,走补查后修订。"""
    run = _run()
    cs = [_card(id="R101-001", 数据期="2024", 发布频率="年", 最新一期核对="年报")]
    (run / "cards" / "R101.jsonl").write_text(json.dumps(cs[0], ensure_ascii=False) + "\n")
    save_json(run / "cards_all.json", cs)
    save_json(run / "deduction_A_report.json", {"形态": [{"id": "F01", "主依据卡片": ["R101-001"]}]})
    O.save_state(run, {"阶段": "完成", "轮次": 6, "已开始": True, "任务": {}, "版本": ["A"], "记录": []})
    try:
        O.supplement(run)
        raise AssertionError("没给缺口也没 --更新 应报错")
    except SystemExit:
        pass
    jobs, info = O.supplement(run, None, "", update=True)
    st = O.load_state(run)
    assert [j["id"] for j in jobs] == ["U701"] and st["任务"]["U701"]["类型"] == "更新", jobs
    assert st["任务"]["U701"]["更新卡"] == ["R101-001"] and st["补查前缀"] == ["U701"]
    assert "推演主依据" in (run / "briefs" / "U701.md").read_text(encoding="utf-8")


def test_assist_list():
    run = _run()
    save_json(run / "reports" / "R201.json", {"需协助": [
        {"来源": "Gartner HR Survey 2026", "网址": "https://gartner.example.com/x", "为什么需要": "2026 版员工 AI 使用率",
         "格子或卡": "AI 招聘|用户行为", "阻碍": "付费报告", "建议": "提供报告 PDF 放进 user_docs/"}]})
    save_json(run / "reports" / "U301.json", {"需协助": [
        {"来源": "Gartner HR Survey 2026", "阻碍": "付费报告", "格子或卡": "R101-001", "建议": "提供 PDF"},
        {"来源": "LinkedIn Economic Graph API", "阻碍": "需要密钥", "建议": "用环境密钥功能提供 API 密钥"}]})
    assert T.collect_assist(run) == 2
    j = load_json(run / "checks" / "assist_list.json")
    g = j["清单"][0]
    assert g["任务"] == ["R201", "U301"] and "R101-001" in g["格子或卡"], g
    md = (run / "需协助数据清单.md").read_text(encoding="utf-8")
    assert "LinkedIn Economic Graph API" in md and "需要密钥" in md
    st = {"需协助数": 0, "记录": []}
    O._assist(run, st)
    assert st["需协助数"] == 2 and "需协助" in O.summary({**st, "阶段": "检索", "轮次": 2, "任务": {}})["需协助数据"]
    assert T.assist_problems({"需协助": [{"来源": "x"}]}) and not T.assist_problems({"需协助": []})


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("通过", name)
    print("全部通过")
