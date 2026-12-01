import sys
"""总调度端到端测试:用假的子智能体按说明写出最小合法输出,把一次回测从清单走到打分。
运行:python3 -m tests.test_orchestrate"""
import json
import re
import shutil
import tempfile
from pathlib import Path

from tuiyan import orchestrate as O
from tuiyan import registry
from tuiyan.common import load_json, save_json


def echo(reg):
    return {k: reg[k] for k in ("问题原文", "地区", "截止日", "时间窗", "模式")}


class Fake:
    """按任务角色写输出。fail_once 里的任务第一次什么都不写,用来检验补派。"""

    def __init__(self, run, ev, fail_once=(), quota_once=()):
        self.run, self.ev, self.fail_once, self.seen = run, ev, set(fail_once), {}
        self.quota_once = set(quota_once)

    def do(self, job):
        self.seen[job["id"]] = self.seen.get(job["id"], 0) + 1
        if job["id"] in self.fail_once and self.seen[job["id"]] == 1:
            return
        if job["id"] in self.quota_once and self.seen[job["id"]] == 1:  # 共享搜索额度用尽:报告照实写
            st = O.load_state(self.run)["任务"][job["id"]]
            cells = re.findall(r"^- \[[^\]]+\] ([^\n(]+)", Path(st["说明"]).read_text(encoding="utf-8"), re.M)
            save_json(self.run / st["输出"][0], {"格子结果": {c: "额度用尽,未查" for c in cells}, "检索次数": 3,
                                                 "说明": "共享搜索额度用尽", "回显参数": echo(self.reg())})
            return
        assert "补派" in job["提示"] or self.seen[job["id"]] == 1
        st = O.load_state(self.run)["任务"][job["id"]]
        getattr(self, "r_核实" if st.get("类型") == "核实" else "r_" + job["角色"])(st)

    def reg(self):
        return registry.load(self.run)

    def r_封存(self, j):
        items = [{"id": i, "形态": f"形态{i}", "方面": ["零售" if i % 2 else "餐饮"], "起量": "2018",
                  "结局": "成功" if i > 3 else "失败", "截止前苗头": "有" if i % 2 and i < 11 else "无"} for i in range(1, 13)]
        save_json(self.ev / "sealed.json", items)

    def r_基线(self, j):
        save_json(self.ev / "keys" / "baseline.json", {"形态": [{"名称": "形态1", "成败": "成功", "起量": "2018"}]})

    def r_清单(self, j):
        save_json(self.run / "lists.json", {
            "类别": [{"类别名": "便利店连锁", "类型": "类别"}, {"类别名": "餐饮外卖", "类型": "类别"},
                   {"类别名": "夜市摊", "类型": "类别"}, {"类别名": "城镇化", "类型": "力量"}],
            "参照国对照": [{"参照国": "中国", "品类": "无人便利店", "本国有无对应": "没有对应"}],
            "参照国源清单条目": [{"参照国": "中国", "条目": "无人便利店"}], "是否饱和": True,
            "饱和记录": [{"清单": "L1", "新增类别": ["便利店连锁", "餐饮外卖", "夜市摊"], "新增类别数": 3},
                     {"清单": "L2", "新增类别": ["便利店连锁"], "新增类别数": 0}, {"清单": "L3", "新增类别": [], "新增类别数": 0}],
            "驱动反推": [{"驱动": "外卖平台普及", "找到的类别": ["餐饮外卖"], "依据": "L1"}],
            "主体反推": [{"公司或机构": "某便利店集团", "新方向": "社区店", "找到的类别": [], "依据": "L2"}],
            "关键驱动": [{"驱动": "城镇化", "链条": "C人群行为与需求"}, {"驱动": "外卖平台普及", "链条": "A技术与信息"},
                     {"驱动": "老龄化", "链条": "C人群行为与需求"}],
            "大类核对": [{"大类": d, "状态": "无对应" if d == "酒类与烟草" else "已对应", "对应类别": ["便利店连锁"]}
                       for d in O.checklist("消费大类")],
            "回显参数": echo(self.reg())})

    def r_排序(self, j):
        r = int(re.search(r"r(\d+)", j["id"]).group(1))
        g = load_json(self.run / f"gaps_r{r}.json")
        save_json(self.run / f"gap_rank_r{r}.json",
                  [{"序号": x["序号"], "优先级": "低" if x["格子"].endswith("参照国对应") or x["格子"].startswith("夜市摊")
                    else "高", **({"归属": "新类别"} if x["类型"] == "新方向" else {})} for x in g])

    def r_检索(self, j):
        pre = Path(j["输出"][1]).stem
        cells = re.findall(r"^- \[[^\]]+\] ([^\n(]+)", Path(j["说明"]).read_text(encoding="utf-8"), re.M)
        with open(self.run / "cards" / f"{pre}.jsonl", "a", encoding="utf-8") as f:
            for i, cell in enumerate(cells):
                for k, (src, typ) in enumerate([("统计局", "官方统计"), ("某报", "媒体报道")]):
                    # 第 1 轮"餐饮外卖|规模与采用"的官方卡只见检索摘要(摘要卡):不计达标,第 2 轮派核实
                    summ = pre.startswith("R1") and k == 0 and cell == "餐饮外卖|规模与采用"
                    f.write(json.dumps({"id": f"{pre}-{i:02d}{k}", "事实": f"{cell} 事实 {k}", "发生时间": "2016-05",
                                        "发布日期": "2016-06-01", "来源": "https://x", "来源名称": src, "来源类型": typ,
                                        "来源立场": "官方" if k == 0 else "中立", "主体": [src], "地区": "某国",
                                        "回答": f"{cell} 的一个事实",
                                        "事后资料": "否", "原文核对": "否" if summ else "是",
                                        "可信度初评": "中", "格子": [cell], "链条": ["B商业形态"], "层次": "中观",
                                        "子项": "行业结构"}, ensure_ascii=False) + "\n")
        new = [{"方向": "社区团购", "来源": "https://y", "发布日期": "2016-05-01"}] if pre == "R201" else []
        res = {c: "有苗头" if c.startswith(("夜市摊", "酒类与烟草")) else "满足" for c in cells}
        if "便利店连锁|制度" in res:  # 取证阶梯第 ⑦ 级:不计尝试次数
            res["便利店连锁|制度"] = "不可达:example.gov.xx 拒绝程序访问,其他官方入口与转载都没有"
        save_json(self.run / f"reports/{pre}.json", {"格子结果": res, "检索词": ["便利店 2016"], "检索次数": 12,
                                                     "打开原文次数": len(cells), "新方向": new,
                                                     "可用工具": [], "回显参数": echo(self.reg())})

    def r_核实(self, j):
        pre = Path(j["输出"][0]).stem
        brief = Path(j["说明"]).read_text(encoding="utf-8")
        assert all(i in brief for i in j["核实卡"]) and "核实不到" in brief
        save_json(self.run / j["输出"][0], {
            "核实结果": [{"id": i, "结果": "已核实", "来源": "https://stats.example.gov/x", "来源类型": "官方统计",
                        "可信度初评": "高", "说明": "打开原文核对"} for i in j["核实卡"]],
            "检索词": [], "检索次数": 0, "打开原文次数": len(j["核实卡"]), "回显参数": echo(self.reg())})

    def r_内容检查(self, j):
        todo = re.findall(r"^- (.+)$", Path(j["说明"]).read_text(encoding="utf-8").split("其余不看")[1], re.M)
        res = [{"格子": k, "判": "不通过" if i == 0 else "通过"} for i, k in enumerate(todo)]
        save_json(self.run / j["输出"][0], {"结果": res, "回显参数": echo(self.reg())})

    def _ded(self, out):
        c0 = load_json(self.run / "cards_all.json")[0]
        cid = c0["id"]
        # 默认可信度按主依据卡的档(假卡核实后可能从摘要卡"低"变成"中")
        dft = "中" if c0.get("可信度初评") in ("高", "中") else "低"
        cats = [r["类别名"] for r in load_json(self.run / "grid.json")["类别"]]
        evo = {"当前值": f"x({cid})", "力量与趋势": "习惯链:用户使用率上升 × 制度链:监管放开", "临界值及依据": f"y,参照国进度({cid})",
               "越过时间": "2019", "越过后改判": "F01"}
        # v3 附录 E 第 2–4 项:主依据卡片、依赖共同前提与联合概率、默认可信度、关系边(假卡没有可信度初评 → 默认低)
        save_json(self.run / out, {"形态": [{"id": "F01", "名称": "社区便利店加外卖自提", "成败": "成功", "预计起量": "2018",
                                            "可信度": "中", "依据卡片": [cid], "主依据卡片": [cid],
                                            "依赖共同前提": ["P1"], "联合概率": 0.6, "默认可信度": dft,
                                            "可信度理由": "测试:偏离默认档", "依据关系边": ["E02"], "起量指标": "门店数 ≥1,000",
                                            "演进": ["现在:x", "临界值:y", "何时越过:2019,引用 P1 窗口末 0.6"], "来源标注": ["检索证据"]},
                                           {"id": "F02", "名称": "无人便利店", "成败": "失败", "可信度": "低",
                                            "依据卡片": [cid], "主依据卡片": [cid], "依赖共同前提": [], "默认可信度": dft,
                                            "依据关系边": ["E03"], "起量指标": "门店数 ≥100", "来源标注": ["检索证据", "推断"]}], "观察名单": [],
                                  "关系边": [{"id": "E01", "起点": "城镇化", "终点": "P1", "方向": "正", "强度": "中", "依据卡片": [cid]},
                                           {"id": "E02", "起点": "P1", "终点": "F01", "方向": "正", "强度": "中", "依据卡片": [cid]},
                                           {"id": "E03", "起点": "城镇化", "终点": "F02", "方向": "负", "强度": "弱",
                                            "依据卡片": [], "推断": True}],
                                  "冲击条件形态": [{"id": "S01", "冲击": "疫病", "形态名": "居家消费", "成败": "成功", "本国条件及卡": f"x({cid})"},
                                               {"id": "S02", "类型": "金融", "冲击": "信贷收紧", "形态名": "折扣店", "成败": "成功",
                                                "依据卡片": [cid]},
                                               {"id": "S03", "冲击": "自然灾害:洪水", "形态名": "应急配送", "成败": "成功", "推断": True}],
                                  "外部冲击条件判断": [{"类型": t, "分级": {"范围": 2, "持续": 2, "可逆性": 1, "级别": "二级"},
                                                    "作用": [{"链条": "C人群行为与需求", "指标": "到店频次", "方向": "负"}]}
                                                   for t in ("疫病", "金融", "自然灾害")],
                                  "可能押错的判断": [{"判断": x} for x in ("F01", "F02", "核心判断")],
                                  "可能形态": [{"名称": x} for x in ("甲", "乙", "丙")],
                                  "候选去向": [{"候选名称": x, "去向": "观察名单"} for x in ("社区团购自提", "便利店代收", "夜间配送")],
                                  "未连驱动": [{"驱动": "外卖平台普及", "原因": "测试"}, {"驱动": "老龄化", "原因": "测试"}],
                                  "类别去向": [{"类别名": c, "去向": "未纳入"} for c in cats], "回显参数": echo(self.reg()),
                                  "核心判断": {"一句话": "便利店加外卖", "演进推演": evo, "分年份概率": {"2018": 0.4, "2021": 0.5},
                                           "来源标注": ["检索证据"], "依据卡片": [cid]},
                                  "共同前提": {"前提": [{"id": "P1", "驱动类型": "习惯", "概率": 0.6, "依据卡片": [cid],
                                                        "演进推演": evo, "分年份概率": {"2018": 0.4, "2021": 0.6}}]}})

    def r_草稿推演(self, j):
        self._ded("draft_deduction.json")

    def r_正式推演(self, j):
        self._ded(j["输出"][0])

    def r_关键格子(self, j):
        # 旧写法(两个格子拼在一个字符串里)也要被拆开
        save_json(self.run / j["输出"][0], {"关键格子": [{"格子": "便利店连锁|参照国对应 / 餐饮外卖|参照国对应", "重要度": "最高",
                                                       "补什么证据": "毛利率", "依赖形态": ["F01"]}]})

    def r_稳定性(self, j):
        r = int(re.search(r"r(\d+)", j["id"]).group(1))
        first = r == 3
        save_json(self.run / j["输出"][0], {
            "变化数": 1 if first else 0, "新形态数": 0,
            "形态变化": [{"形态": "F01", "变化": "可信度中→高",
                      "依据新卡": load_json(self.run / f"new_cards_r{r}.json")[:1]}] if first else [],
            "改判后形态": [{"id": "F01", "可信度": "高"}] if first else [],
            "新关键格子": [{"格子": ["餐饮外卖|规模与采用"], "依赖形态": ["F01"], "补什么证据": "客单价",
                         "重要度": "高"}] if first else [],
            "关键格子裁决": [{"格子": "便利店连锁|参照国对应", "状态": "仍未裁决" if first else "已裁决", "说明": "缺成本"}]})

    def r_二阶推演(self, j):
        assert (self.run / "missing_scan.json").exists()
        ms = load_json(self.run / "missing_scan.json")
        names = [r["品类"] for r in ms["参照国对照条目"] + ms["参照国外线索"]] + [h["公司"] for h in ms["全球头部"]]
        names += [d.get("方向", "") if isinstance(d, dict) else str(d) for d in ms["未处理的新方向"]]
        names += [c["id"] for c in ms["不属于任何类别的商业形态卡"]]
        cands = [{"名称": n, "交叉类型(平台 / 制度 / 参照国零件)": t, "潜在规模": "大:测试"}
                 for n, t in (("社区团购自提", "平台"), ("便利店代收", "制度"), ("夜间配送", "参照国零件"))]
        save_json(self.run / "second_order.json", {"候选": cands, "遗漏必查交代": [{"条目": "、".join(names), "去向": "已有类别"}],
                                                   "交叉未产出": [], "回显参数": echo(self.reg())})

    def r_反方(self, j):
        save_json(self.run / j["输出"][0], {"逐个形态": [
            {"id": "F01", "建议": ["降可信度"], "意见类型": "违规", "降级依据": {"违反规则": "第 4 条"}},
            {"id": "F02", "建议": ["改为不确定", "收窄"], "意见类型": "判断", "需要补的证据": "x",
             "转入观察名单的部分": ["F02 的子项"]},
            {"id": "S01", "建议": ["改为不确定"], "意见类型": "违规", "降级依据": {"违反规则": "第 7 条"}}],
            "检索次数": 2, "检索词": ["a", "b"]})

    # ---- 第 10 步
    def r_撰稿(self, j):
        meta, cr = j["撰稿"], self.run / "client_reports"
        if meta["类型"] == "标准":
            from tuiyan.report_tiers import STD
            terms = ['商业形态', '把握', '起量', '转移测算', '临界值', '一手来源', '资料编号', '中间价', '成交额', 'GMV', 'TAM',
                     '智能体', '经营者集中审查', '基准情景', '冲击情景', '改判阈值', '更可能的走向', '另一种走向']
            body = {"方法与证据说明": "达标 = (程序填写)\n\n没查清的关键问题:便利店毛利。",
                    "附录": "- 证据库:见北极星证据库 · 某国零售。\n\n名词解释\n\n| 词 | 解释 |\n| --- | --- |\n"
                          + "".join(f"| {t} | 释义 |\n" for t in terms)}
            (cr / "standard_zh.md").write_text("# 北极星行业前瞻报告:某国零售 2017–2021\n\n" + "".join(
                f"## {n}:结论\n\n{body.get(n, f'正文 {n}。')}\n\n" for n in STD), encoding="utf-8")
        elif meta["类型"] == "深度":
            for f, n in O.DEEP_FILES:
                (cr / f).write_text(f"## {n}:结论\n\n正文 {n}。\n", encoding="utf-8")
        elif meta["类型"] == "专题":
            (self.run / j["输出"][0]).write_text(f"## 专题延伸 {meta['专题']}:结论\n\n专题正文。\n", encoding="utf-8")
        elif meta["类型"] == "修改":
            rv = load_json(self.run / meta["复核"])
            for x in rv["问题"]:
                x["处理"] = "已改"
            save_json(self.run / meta["复核"], rv)
        elif meta["类型"] == "同步":
            save_json(self.run / j["输出"][0], {"同步记录": [], "回显参数": echo(self.reg())})

    def r_复核(self, j):
        save_json(self.run / j["输出"][0], {"问题": [{"序号": 1, "严重度": "中", "类型": "矛盾", "位置": "1", "问题": "x",
                                                     "建议改法": "y", "所在分稿": "standard_zh.md", "处理": ""}],
                                            "主依据摘要卡": [], "回显参数": echo(self.reg())})

    def r_翻译(self, j):
        tr = j["翻译"]
        (self.run / tr["译文"]).write_text((self.run / tr["中文"]).read_text(encoding="utf-8"), encoding="utf-8")
        save_json(self.run / j["输出"][0], {"疑问": [], "新词": [], "回显参数": echo(self.reg())})

    def r_母语审读(self, j):
        save_json(self.run / j["输出"][0], {"改动": [], "疑问": [{"位置": "1", "问题": "原句含糊"}],
                                            "回显参数": echo(self.reg())})

    def r_专题推演(self, j):
        cid = load_json(self.run / "cards_all.json")[0]["id"]
        out = {"专题": [{"编号": "M1", "题目": "便利店自有品牌", "细分盘子": {"金额": "100 亿美元", "依据卡片": [cid]}}],
               "共同前提": {"前提": [{"id": "P1", "概率": 0.6, "说明": "沿用主报告"}]},
               "形态": [{"id": "M1-F1", "专题": "M1", "名称": "自有品牌", "对应主形态": "F01", "关系": "细化", "成败": "成功",
                        "可信度": "中", "依据卡片": [cid], "潜在规模": {"窗口末估计": {"中": "8 亿美元"}}},
                       {"id": "M1-F2", "专题": "M1", "名称": "自有品牌直播", "对应主形态": "无", "关系": "新增", "成败": "失败",
                        "可信度": "低", "依据卡片": [cid]}],
               "与主报告冲突": [], "回显参数": echo(self.reg())}
        if j["输出"][0].endswith("_rev.json"):
            out["修订记录"] = [{"形态": "M1-F1", "裁决": "未能裁决"}]
        save_json(self.run / j["输出"][0], out)

    def r_专题反方(self, j):
        save_json(self.run / j["输出"][0], {"逐个形态": [{"id": "M1-F1", "建议": ["改为不确定"], "意见类型": "判断",
                                                          "需要补的证据": "自有品牌毛利"}],
                                            "与主报告冲突": [], "检索次数": 0, "检索词": [], "回显参数": echo(self.reg())})

    def r_盲评(self, j):
        ids = [s["id"] for s in load_json(self.ev / "sealed.json")]
        out = {}
        for letter in load_json(self.ev / "keys" / "mapping.json"):
            out[letter] = [{"id": i, "命中": "命中" if i == 1 else "无", "预计起量": "2018", "成败": "成功",
                            "可信度": "中"} for i in ids]
        save_json(self.ev / "match.json", out)


def main():
    base = Path(tempfile.mkdtemp(prefix="tuiyan_orch_"))
    import os
    os.environ["TUIYAN_TRANSCRIPTS"] = str(base / "no_transcripts")
    run = base / "test2016"
    reg = registry.create(run, 问题原文="站在 2016 年 12 月 31 日,某国零售与餐饮会出现哪些新业态?", 地区="某国",
                          参照国=["中国"], 截止日="2016-12-31", 时间窗="2017–2021",
                          成败标准=["市场份额", "经济价值", "其他价值"], 档位="标准", 任务="测试",
                          报告语言={"主语言": "zh", "附加": ["en"]}, 货币=["USD"], 读者="管理层",
                          报告版本=["深度研究版", "概览版"], 定制延伸=[{"编号": "M1", "视角": "品牌方", "题目": "便利店自有品牌"}])
    (run / "cards").mkdir()
    (run / "reports").mkdir()
    ev = base / "test2016_eval"
    (run / "client_reports").mkdir()
    fake = Fake(run, ev, fail_once={"R101"}, quota_once={"R102"})
    done, rounds, seen_jobs = [], 0, []
    while True:
        jobs, info = O.next_jobs(run, done)
        assert len([j for j in O.load_state(run)["任务"].values() if j["状态"] == "已派"]) <= O.conf().get("并发上限", 20)
        if not jobs:
            break
        for j in jobs:
            assert j["模型"] in ("sonnet", "opus") and str(run) in j["提示"] or j["角色"] in ("封存", "基线", "盲评")
            assert "CLAUDE.md" in j["提示"] and "docs/" in j["提示"], "提示要写明不读 CLAUDE.md 与复盘文档(L14.18)"
            fake.do(j)
            seen_jobs.append(j["id"])
        done = [j["id"] for j in jobs]
        rounds += 1
        assert rounds < 200
    st = O.load_state(run)
    print(json.dumps(O.summary(st), ensure_ascii=False, indent=1))
    assert st["阶段"] == "完成", st.get("受阻原因")
    assert fake.seen["R101"] == 2, "R101 第一次没有输出,应补派一次"
    # 附录 E 第 8 项:额度被拒的补派不占补派次数(之后仍可因别的问题再补派一次)
    assert st["任务"]["R102"]["额度补派"] and fake.seen["R102"] >= 2 and st["任务"]["R102"]["派发次数"] == fake.seen["R102"] - 1
    # 附录 E 第 7 项:稳定性改判后生成新一版草稿推演,下一轮和它比;新关键格子进下一轮
    d3 = load_json(run / "draft_deduction_r3.json")
    assert next(f for f in d3["形态"] if f["id"] == "F01")["可信度"] == "高" and d3["版本记录"][0]["基于"] == "draft_deduction.json"
    assert "draft_deduction_r3.json" in (run / "briefs" / "stability_r4.md").read_text(encoding="utf-8")
    assert "餐饮外卖|规模与采用" in [k["格子"] for k in load_json(run / "keycells_r4.json")["关键格子"]]
    assert "关键格子r4" not in seen_jobs, "关键格子检查员只在第一个补查轮前派一次"
    # 附录 E 第 5 项:回测打分后进第 10 步,定制专题走专题补查 → 推演 → 反方 → 修订,再撰稿、复核、拼装、交付检查、翻译、审读
    for jid in ("专题推演", "专题反方", "专题修订", "撰稿主报告", "撰稿深度", "撰稿专题M1", "复核主报告", "复核专题",
                "复核修改主报告", "复核修改专题", "翻译en_deep_custom", "翻译en_free", "母语审读deep_custom_en"):
        assert jid in seen_jobs, jid
    assert seen_jobs.index("盲评") < seen_jobs.index("撰稿主报告"), "回测先打分再出报告"
    cr = run / "client_reports"
    deep = (cr / "deep_custom_zh.md").read_text(encoding="utf-8")
    heads = [l for l in deep.splitlines() if l.startswith("## ")]
    assert any("专题延伸 M1" in h for h in heads) and "## 目录" in deep and "六步" in deep, heads
    assert [i for i, h in enumerate(heads) if "专题延伸" in h][0] == [i for i, h in enumerate(heads) if "战略建议" in h][0] + 1
    assert (cr / "free_zh.md").exists() and (cr / "deep_custom_en.md").exists() and load_json(cr / "method_stats.json")
    assert load_json(cr / "delivery_check.json") == {}
    cu = load_json(run / "deduction_custom_report.json")
    assert next(f for f in cu["形态"] if f["id"] == "M1-F1")["潜在规模档"] == "大", "专题规模档按细分盘子算"
    assert st["报告"]["母语审读疑问"] and st["报告"]["已撰稿"]
    assert any(i.startswith("R4") for i in seen_jobs), "稳定性有变化且关键格子仍未裁决、还有尝试次数,应进入第 4 轮"
    assert "稳定性r5" not in seen_jobs, "第 4 轮结论稳定,应停"
    assert "排序r3" in seen_jobs, "第二轮报告里的新方向应在补查轮排序"
    kc = load_json(run / "keycells_r3.json")
    assert [k["格子"] for k in kc["关键格子"]] == ["便利店连锁|参照国对应", "餐饮外卖|参照国对应"], kc
    ss = load_json(run / "state.json")
    assert "夜市摊" in ss["探针有苗头"] and ss["尝试次数"].get("夜市摊|规模与采用", 0) == 0, "探针有苗头且不占尝试次数"
    assert any(k.startswith("夜市摊|") for k in load_json(run / "gaps_r2.json") and
               [g["格子"] for g in load_json(run / "gaps_r2.json")]), "探针有苗头的类别下一轮应重新出缺口"
    assert "社区团购" in [c["类别名"] for c in load_json(run / "lists.json")["类别"]]
    assert "修订A" in seen_jobs and "修订B" in seen_jobs, "判断类意见应补查并修订"
    assert any(i.startswith("R1") for i in seen_jobs) and len([i for i in seen_jobs if i.startswith("R1")]) > 2
    assert "排序r2" in seen_jobs and "正式推演A" in seen_jobs and "正式推演B" in seen_jobs
    sc = load_json(ev / "scores_named.json")
    assert set(sc) == {"A反方前", "A反方后", "B反方前", "B反方后", "基线"}, sc
    assert all(v["截止前有苗头的项命中"] == "1/5" for v in sc.values()), sc
    post = load_json(run / "deduction_A_post.json")
    f1 = next(f for f in post["形态"] if f["id"] == "F01")
    f2 = next(f for f in post["形态"] if f["id"] == "F02")
    assert f1["可信度"] == "低" and f2["成败"] == "失败" and not post["反方待补查"], "违规生效,判断类已补查修订"
    assert post["冲击条件形态"][0]["成败"] == "不确定", "冲击条件形态的反方意见也要执行"
    assert not any("F02 的子项" in str(w) for w in post["观察名单"]), "判断类收窄不直接进观察名单"
    assert "酒类与烟草" in [c["类别名"] for c in load_json(run / "lists.json")["类别"]], "大类探针有苗头应升为类别"
    for jid in ("反方A", "反方B", "专题反方"):
        assert not [x for x in st["任务"][jid]["问题"] if "检索" in x], st["任务"][jid]["问题"]
    assert (run / "checks" / "uncited_deduction_A.json").exists(), "标了推断的无卡判断写给反方(L9.8)"
    assert [x["位置"] for x in load_json(run / "checks" / "uncited_deduction_A.json")] == ["冲击条件形态 S03"]
    for jid in ("正式推演A", "正式推演B", "修订A", "修订B"):
        bad = [x for x in st["任务"][jid]["问题"]
               if re.search(r"主依据|联合概率|默认可信度|关系边|分支概率|依赖共同前提|演进|起量指标|引卡|窗口末|转移测算|算式|类别去向", x)]
        assert not bad, (jid, bad)
    chk = load_json(run / "state.json")["内容检查"]
    assert "不通过" in chk.values()
    # 附录 E 第 22 项(L5.4):补查轮、反方补查后新变"满足"的格子也做内容检查
    late = [i for i in seen_jobs if re.match(r"内容检查r([3-9]|\d\d)_", i)]
    assert late, [i for i in seen_jobs if i.startswith("内容检查")]
    # v3 L5.8:第 1 轮的摘要卡不计达标,第 2 轮派核实;核实后"原文核对"改是,格子达标;每张卡只派一次
    assert "V201" in seen_jobs and fake.seen["V201"] == 1, seen_jobs
    ss = load_json(run / "state.json")
    assert ss["核实已派"] and set(ss["核实已派"].values()) == {"V201"}, ss["核实已派"]
    vc = next(c for c in load_json(run / "cards_all.json") if c["id"] in ss["核实已派"])
    assert vc["原文核对"] == "是" and vc["可信度初评"] == "高" and vc["来源"].startswith("https://stats"), vc
    r1 = [c for c in load_json(run / "cards_all.json") if c["id"].startswith("R1") and c.get("原文核对") == "否"]
    assert not r1, "核实过的卡不应还是摘要卡"
    assert "V201" in load_json(run / "new_cards_r2.json") or any(i in load_json(run / "new_cards_r2.json")
                                                                   for i in ss["核实已派"])
    # v3 L6.3:取证阶梯第 ⑦ 级"不可达"不计尝试次数,记格子结局
    assert ss["尝试次数"].get("便利店连锁|制度") == 0 and ss["格子结局"].get("便利店连锁|制度") == "不可达", \
        (ss["尝试次数"].get("便利店连锁|制度"), ss["格子结局"].get("便利店连锁|制度"))
    # 封存清单内容不应出现在总控能看到的任何输出里
    assert "形态3" not in json.dumps(st, ensure_ascii=False)
    # 定稿后补查:补查后修订 → 重新打分 → 撰稿同步 → 拼装 → 交付检查 → 翻译 → 审读(L10.14)
    save_json(base / "sup.json", [{"类型": "定稿后补查", "格子": "便利店连锁|单位经济", "说明": "毛利", "序号": 0}])
    jobs, info = O.supplement(run, base / "sup.json", "测试")
    fake.seen = {}  # 盲评、翻译、审读等任务 id 会重用
    while jobs:
        for j in jobs:
            fake.do(j)
            seen_jobs.append(j["id"])
        jobs, info = O.next_jobs(run, [j["id"] for j in jobs])
    st = O.load_state(run)
    assert st["阶段"] == "完成", st.get("受阻原因")
    r = st["轮次"]
    assert f"撰稿同步r{r}" in seen_jobs and load_json(run / "client_reports" / f"sync_r{r}.json")["同步记录"] == []
    # 附录 E 第 8 项:各角色的每份检索上限之和 ≤ 190(检索 12、反方 8、清单 20、二阶推演 12)
    fake_st = {"任务": {**{f"R{i}": {"id": f"R{i}", "角色": "检索", "状态": "待派", "类型": "运行目录"} for i in range(17)},
                       "反方A": {"id": "反方A", "角色": "反方", "状态": "待派", "类型": "运行目录"},
                       "清单": {"id": "清单", "角色": "清单", "状态": "待派", "类型": "运行目录"},
                       "撰稿": {"id": "撰稿", "角色": "撰稿", "状态": "待派", "类型": "运行目录"}}}
    got = [j["id"] for j in O.pick_jobs(fake_st, 20, 190)]
    assert got == [f"R{i}" for i in range(15)] + ["反方A", "撰稿"], got
    fake_st["任务"]["二阶"] = {"id": "二阶", "角色": "二阶推演", "状态": "已派", "类型": "运行目录"}
    assert len([j for j in O.pick_jobs(fake_st, 20, 190) if j["角色"] == "检索"]) == 14
    # 额度用尽、补派后仍没查的格子退回尝试次数(L6.3)
    ss = load_json(run / "state.json")
    ss["尝试次数"]["夜市摊|单位经济"] = 1
    save_json(run / "state.json", ss)
    save_json(run / "reports" / "QZ.json", {"格子结果": {"夜市摊|单位经济": "额度用尽", "便利店连锁|制度": "满足"}})
    qj = {"id": "QZ", "工作目录": str(run), "输出": ["reports/QZ.json", "cards/QZ.jsonl"], "角色": "检索", "类型": "运行目录"}
    assert O.refund_quota_cells(run, qj) == ["夜市摊|单位经济"] and not O.refund_quota_cells(run, qj)
    assert load_json(run / "state.json")["尝试次数"]["夜市摊|单位经济"] == 0
    # 独立性检查(L14.18):输出里出现 CLAUDE.md、eval 目录名等,打回
    save_json(run / "reports" / "QZ.json", {"说明": "参考了 CLAUDE.md 里的回测记录"})
    assert O.independence_problems(run, qj)
    save_json(run / "reports" / "QZ.json", {"说明": "正常"})
    assert not O.independence_problems(run, qj)
    # 受阻后放回任务可以续跑
    st = O.load_state(run)
    st["阶段"], st["受阻阶段"], st["受阻原因"] = "受阻", "盲评", "测试"
    O.save_state(run, st)
    O.requeue(run, ["盲评"])
    jobs, info = O.next_jobs(run)
    assert [j["id"] for j in jobs] == ["盲评"]
    # 失败配额:一组分支算一个形态
    q = O.fail_quota({"形态": [{"成败": "成功"}, {"成败": "成功"}, {"成败": "成功", "分支": "P3成立"},
                              {"成败": "失败", "分支": "P3不成立"}]})
    assert abs(q - 1 / 3) < 1e-9, q
    # 同义新方向合并、非正规业态的学术调查计一手
    from tuiyan import gaps, grid
    save_json(run / "gaps_r9.json", [{"序号": 0, "类型": "新方向", "格子": "社交卖货|规模与采用", "说明": "a"},
                                     {"序号": 1, "类型": "新方向", "格子": "社交平台C2C|规模与采用", "说明": "b"}])
    save_json(run / "gap_rank_r9.json", [{"序号": 1, "优先级": "高", "归属": "合并", "所属类别": "社交卖货"},
                                         {"序号": 0, "优先级": "高", "归属": "新类别"}])
    added = gaps.promote_directions(run, 9)
    assert added == ["社交卖货", "社交平台C2C → 子项:社交卖货"], added
    lists = load_json(run / "lists.json")
    lists["类别"].append({"类别名": "街头摊", "类型": "类别", "非正规": True})
    save_json(run / "lists.json", lists)
    cs = [{"id": f"Z{i}", "事实": "x", "发生时间": "2016", "发布日期": "2016", "来源": "u", "来源名称": n,
           "来源类型": t, "事后资料": "否", "格子": ["街头摊|规模与采用"], "链条": ["B商业形态"], "层次": "微观"}
          for i, (n, t) in enumerate([("某大学", "学术调查"), ("某报", "媒体报道")])]
    g = grid.category_grid(run, cs)
    assert next(r for r in g["类别"] if r["类别名"] == "街头摊")["格子"]["规模与采用"]["状态"] == "满足"
    # 取数工具:按常规发布时滞判断截止日时是否已公布(不联网)
    from datetime import date
    from tuiyan import data
    assert data.published_by("2018-01-01", "annual") == date(2019, 12, 31)
    assert data.published_by("2019-04-01", "monthly") == date(2019, 6, 30)
    assert data.published_by("2019-01-01", "quarterly") == date(2019, 6, 30)
    # L9.38–L9.40:演进推演与转移测算的程序检查
    from tuiyan.orchestrate import evolution_problems as _ev
    assert _ev({"核心判断": {}, "共同前提": {"前提": [{"id": "P1", "驱动类型": "信任"}]},
                "形态": [{"id": "F1", "预计起量": "已在进行"}]}) and len(_ev({"核心判断": {}, "共同前提": {"前提": [{"id": "P1", "驱动类型": "信任"}]},
                "形态": [{"id": "F1", "预计起量": "已在进行"}]})) == 3
    assert not _ev({"核心判断": {"演进推演": 1, "分年份概率": 1}, "共同前提": {"前提": [{"id": "P2", "驱动类型": "制度"}]}, "形态": []})
    # L13.12:双分支只导出主分支(前提概率高的一支),次分支并入情景
    from tuiyan import critique as _cq
    ded = {"共同前提": {"前提": [{"id": "P6", "概率": 0.2}]},
           "形态": [{"id": "F08A", "名称": "甲", "成败": "成功", "分支": "P6成立"},
                    {"id": "F08B", "名称": "乙", "成败": "先热后冷", "分支": "P6不成立", "不确定性": ""},
                    {"id": "F01", "名称": "丙", "成败": "成功"}]}
    ans = _cq.export_answer(ded)
    assert [f["名称"] for f in ans["形态"]] == ["乙", "丙"] and "甲" in ans["形态"][0]["情景"]
    # L10.9:反方"改起量年份"按证据改写,不清空
    post = _cq.apply({"形态": [{"id": "F12", "预计起量": "2021"}]},
                     {"逐个形态": [{"id": "F12", "建议": ["改起量年份"], "建议起量年份": "2019", "意见类型": "新证据",
                                   "降级依据": {"反面卡": ["XA-001"]}}]})
    assert post["形态"][0]["预计起量"] == "2019" and post["形态"][0]["原预计起量"] == "2021"
    # 附录 E 第 23 项(L10.5):标了违规 / 新证据却没写降级依据(或只写"证据不够多")的降级不执行,并列显示
    post = _cq.apply({"形态": [{"id": "F1", "可信度": "中", "成败": "成功"}, {"id": "F2", "可信度": "中"}]},
                     {"逐个形态": [{"id": "F1", "建议": ["降可信度", "改为不确定"], "意见类型": "违规",
                                   "降级依据": {"反面卡": [], "违反规则": "证据不够多"}},
                                  {"id": "F2", "建议": ["降可信度"], "意见类型": "违规", "降级依据": {"违反规则": "L9.16 联合概率封顶"}}]})
    f1, f2 = post["形态"]
    assert f1["可信度"] == "中" and f1["成败"] == "成功" and len(post["无依据未执行"]) == 2 and f1["反方并列意见"][0]["未执行"]
    assert f2["可信度"] == "低" and not post["反方待补查"]
    # 附录 E 第 24 项(L9.24):截止前已失败 / 已退出的写成形态不算失败配额
    ded = {"形态": [{"id": "F1", "名称": "某平台关停", "成败": "失败", "成败说明": {"市场份额": "截止前已关停"}},
                   {"id": "F2", "名称": "低价微任务众包", "成败": "失败"}, {"id": "F3", "名称": "x", "成败": "成功"},
                   {"id": "F4", "名称": "y", "成败": "先热后冷"}],
           "截止前已失败的确认现状": [{"事项": "低价微任务众包", "状态": "已退出"}]}
    assert O.quota_padding(ded) == ["F1", "F2"] and abs(O.fail_quota(ded) - 0.25) < 1e-9
    # 附录 E 第 20 项(L5.5):链条 × 层次"不足"的子项也生成缺口(未到尝试上限、不是不可达)
    g20 = Path(tempfile.mkdtemp(prefix="tuiyan_g20_"))
    save_json(g20 / "state.json", {"尝试次数": {"A技术与信息|宏观|甲": 2}, "格子结局": {"A技术与信息|宏观|丁": "不可达"},
                                   "重开": {}, "已处理新方向": []})
    save_json(g20 / "grid.json", {"类别": []})
    save_json(g20 / "chain_level.json", {"格子": [{"格子": "A技术与信息|宏观", "子项": {"甲": "不足", "乙": "不足", "丙": "满足",
                                                                                  "丁": "空", "戊": "空"}}]})
    save_json(g20 / "kc.json", {"关键格子": []})
    got = sorted(g["格子"] for g in gaps.generate(g20, 3, g20 / "kc.json") if g["类型"] == "链条×层次")
    assert got == ["A技术与信息|宏观|乙", "A技术与信息|宏观|戊"], got
    # 附录 E 第 21 项(L6.2):本轮新增类别超过阈值时范围未封口,先补一轮
    from tuiyan import stop as _stop
    save_json(g20 / "lists.json", {"类别": [{"类别名": n} for n in "甲乙丙丁戊"]})
    save_json(g20 / "state.json", {"新增类别记录": [{"轮次": 3, "新增": ["戊"], "已有": 4}]})
    save_json(g20 / "stab.json", {"变化数": 0, "新形态数": 0, "关键格子裁决": []})
    d = _stop.decide(g20, 3, g20 / "stab.json")
    assert d["决定"] == "继续" and d["范围已封口"] is False and d["本轮新增类别名"] == ["戊"], d
    d = _stop.decide(g20, 4, g20 / "stab.json")
    assert d["决定"] == "停" and d["范围已封口"] is True, d
    # 附录 E 第 26 项:数量与分级
    from tuiyan import checks as _ck
    assert _ck.driver_problems({"关键驱动": [1, 2]}) and not _ck.driver_problems({"关键驱动": [1, 2, 3]})
    bad = _ck.count_problems({"可能押错的判断": [1], "冲击条件形态": [{"id": f"S0{i}", "冲击": "疫病:x"} for i in range(1, 5)],
                              "外部冲击条件判断": [{"类型": "疫病", "分级": {"范围": 3, "持续": 3, "可逆性": 3, "级别": "二级"}}],
                              "可能形态": [1] * 6})
    assert len(bad) == 5 and "三级" in bad[3] and "作用" in bad[3], bad
    # 附录 E 第 25 项(L9.23):最高 / 高的未裁决格子要双分支或观察名单
    unres = [{"格子": "A|制度", "重要度": "最高"}, {"格子": "B|用户行为", "重要度": "高"}, {"格子": "C|制度", "重要度": "中"}]
    ded = {"形态": [{"id": "F1a", "分支": "P1成立", "依赖格子": ["A|制度(未达标:不足)"]}], "观察名单": [{"内容": "b"}],
           "未裁决关键格子处理": [{"格子": "B|用户行为", "处理": "观察名单第 1 条"}]}
    assert not _ck.branch_problems(ded, unres)
    ded["未裁决关键格子处理"] = []
    assert "B|用户行为" in _ck.branch_problems(ded, unres)[0] and "C|制度" not in _ck.branch_problems(ded, unres)[0]
    # 附录 E 第 21 项(L6.8):停止时没有新卡支撑的变化,正式推演写到同一形态时标低
    assert _ck.mark_low_problems({"形态": [{"id": "F1", "名称": "社区团购自提点", "可信度": "中"}]}, [{"形态名": "社区团购自提点"}])
    assert not _ck.mark_low_problems({"形态": [{"id": "F1", "名称": "社区团购自提点", "可信度": "低"}]}, [{"形态名": "社区团购自提点"}])
    # 附录 E 第 27 项(L8.2–L8.4、L9.33):三种交叉、候选数与"大"、遗漏必查逐条、正式推演交代每个候选
    ms = {"参照国对照条目": [{"品类": "无人便利店"}], "全球头部": [{"公司": "Google(Alphabet)"}],
          "未处理的新方向": [{"方向": "夜市数字化:摊主扫码收款普及"}],
          "不属于任何类别的商业形态卡": [{"id": "R101-003"}, {"id": "R101-009"}]}
    so = {"候选": [{"名称": "甲", "交叉类型(平台 / 制度 / 参照国零件)": "平台", "潜在规模": "大:x"}],
          "遗漏必查交代": [{"条目": "参照国对照:无人便利店;全球头部:Google", "去向": "已有类别"},
                       {"条目": "新方向:夜市摊主扫码收款", "去向": "候选"}, {"条目": "卡 R101-001~004", "去向": "已有类别"}]}
    p = _ck.second_order_problems(so, ms)
    assert len(p) == 3 and "制度与外国关系" in p[1] and "R101-009" in p[2] and "无人便利店" not in p[2], p
    assert _ck.candidate_problems({"类别去向": []}, so) and not _ck.candidate_problems({"候选去向": [{"候选名称": "甲"}]}, so)
    # L2.12、L2.8:全球头部最多 5 家;参照国条目按所在国分开
    assert gaps.check_global_heads({"全球头部": [{"公司": str(i), "选取依据": "x", "与本国市场的关系": "y"}
                                                for i in range(6)]})
    keep, out = gaps.split_reference_rows({"参照国对照": [{"品类": "a", "所在国": "英国"}, {"品类": "b", "所在国": "荷兰"},
                                                         {"品类": "c"}]}, ["英国"])
    assert [r["品类"] for r in keep] == ["a", "c"] and [r["品类"] for r in out] == ["b"]
    # L9.37:潜在规模按占盘子比例分档
    d = _cq.size_tiers({"盘子": {"金额": "725.6 亿美元"}, "形态": [
        {"潜在规模": {"窗口末估计": {"中": "40 亿美元"}}}, {"潜在规模": {"窗口末估计": {"中": "$2.5B"}}},
        {"潜在规模": {"窗口末估计": {"中": 3}}}, {"潜在规模": {"窗口末估计": "规模待估"}}]})
    assert [f["潜在规模档"] for f in d["形态"]] == ["大", "中", "小", "规模待估"]
    # L11.35:多语言报告——数字按单位换算核对;客户证据库固定词统一翻
    from tuiyan import report_check as rc
    assert not any(rc.compare("总支出 725.6 亿美元,中 7–36 亿,增 18%,资料 R204-006",
                              "Total spend US$72.56 billion; Mid US$0.7–3.6 billion; up 18% (R204-006)").values())
    assert not any(rc.compare("2019 年 6 月,280 / 350 / 450 万只\n\n| 形态 | 2022(亿美元) |\n| --- | --- |\n| A | 72.6 |",
                              "June 2019: 2.8 / 3.5 / 4.5 million\n\n| Model | 2022 (US$ bn) |\n| --- | --- |\n| A | 7.26 |").values())
    bad = rc.compare("投保 216 万只", "2.6 million insured pets")
    assert bad["译文缺的数字"] == [2160000.0]
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "viewer"))
    import build_client as bc
    data, html, miss, left = bc.localize({"cats": [{"name": "宠物美容", "cells": {"规模与采用": {"s": "满足"}}}],
                                          "cards": [{"g": ["宠物美容|规模与采用"], "k": "官方统计"}]},
                                         '<html lang="zh"><b>关闭</b>', "en", {"宠物美容": "Pet grooming"})
    assert data["cards"][0]["g"] == ["Pet grooming|Scale & adoption"] and data["cats"][0]["cells"]["Scale & adoption"]["s"] == "Covered"
    assert not miss and not left and "Close" in html
    # L11.24:按报告版本拼装(免费版去掉金额与内部回测一条,定制版专题放在重点形态之后)
    from tuiyan import report_tiers as rt
    std = "# 北极星行业前瞻报告:X\n\n" + "".join(f"## {n}:结论\n\n正文 {n}。\n\n" for n in rt.STD[:-1]) + \
        "## 附录:证据库\n\n- 证据库:见北极星证据库 · X。\n- **回测结果**(对外版本删去):40/48。\n\n名词解释\n\n| a | b |\n"
    std = std.replace("正文 未来形态全景。", "**读出了什么**:宠物险(约 29.7 亿)在中。各生意的金额怎么算,见下一节的规模测算。")
    free, _ = rt.build("free", std)
    assert "29.7" not in free and "回测结果" not in free and "## 深度研究版与定制版" in free and "免费" not in free and "付费" not in free and "## 规模测算" not in free
    ext = base / "ext.md"; ext.write_text("## 专题延伸:Y\n\n见标准档「情景分析」。\n")
    cu, _ = rt.build("custom", std, "https://x", [str(ext)], "Y")
    heads = [l for l in cu.splitlines() if l.startswith("## ")]
    assert heads.index("## 专题延伸:Y") == heads.index("## 重点形态:结论") + 1 and "见「情景分析」一节" in cu
    assert "[北极星证据库 · X](https://x)" in cu
    md, ren, toc = rt.number_and_toc(cu)
    assert "## 目录" in md and "## 1. 执行摘要:结论" in md and "## 阅读说明:结论" in md and "**1\u3000执行摘要**" in toc and "|" not in toc
    assert md.index("## 目录") < md.index("## 阅读说明")
    # 导出版目录页码:标题匹配(导出 PDF 里的康熙部首字形先做 NFKC)
    from tuiyan import report_pdf as rp
    assert rp.key("1\u3000执⾏摘要") == rp.key("1. 执行摘要") and rp.key("6.1 处方药") == "61处方药"
    toc = [{"text": "阅读说明"}, {"text": "1 执行摘要"}, {"text": "1.1 渠道"}]
    hs = [{"text": "阅读说明:标签", "page": 0}, {"text": "1. 执行摘要:结论", "page": 1}, {"text": "1.1 渠道:x", "page": 2}]
    assert [p for _, p in rp.match(toc, hs)] == [0, 1, 2]
    # 正式排版:标题里的版本名只取深度研究版 / 定制版;文中自带目录不进正文
    from tuiyan import report_render as rr
    m, ed, tp, lead, ch = rr.parse("# 北极星行业前瞻报告(深度研究版):X 2019\n\n导语\n\n## 目录\n\n**1　A**\n\n## 1. A:结论\n\n正文\n")
    assert (m, ed, tp, lead) == ("北极星行业前瞻报告", "深度研究版", "X 2019", ["导语"]) and len(ch) == 1
    assert rr.parse("# 北极星行业前瞻报告:X\n\n## 1. A:b\n")[1] is None
    # 方法与证据说明:标准写法套用,保留原章"达标"之后的内容;概览版改为一句
    from tuiyan import report_method as rm
    st = {"截止日": "2019-06-30", "参照国": "英国", "核对表": "宠物行业", "类别": 34, "面": 6, "格子": 204, "达标": 100,
          "不足": 48, "未查": 56, "大环境": 52, "大环境达标": 18, "大环境不足": 33, "大环境空": 1, "卡片": 884,
          "来源": 458, "事后": 89, "一手占比": 39.5, "检索任务": 48}
    md = "## 4. 方法与证据说明:旧\n\n旧正文\n\n达标 = 旧定义\n\n没查清:X\n\n## 附录\n"
    new = rm.apply(md, st)
    assert "## 4. 方法与证据说明:884 份资料、458 个独立来源" in new and "**6. 持续回测与修订**" in new
    assert "没查清:X" in new and "## 附录" in new and "旧正文" not in new
    assert "深度研究版逐条列出" in rm.apply(md, st, overview=True) and "Six" not in rm.body(st, "en")[:0]
    test_checks(base)
    test_items_28_48(base)
    # v3 L4.9 / L5.3:摘要卡只能低、不计达标;没写"原文核对"的旧卡按备注推断
    from tuiyan import cards as _cards
    from tuiyan.common import is_summary
    assert is_summary({"备注": "只看了搜索摘要,没打开原文"}) and not is_summary({"备注": "读了 TNW 原文"})
    assert not is_summary({"原文核对": "是", "备注": "只看了搜索摘要"}) and is_summary({"原文核对": "否"})
    cs2 = [dict(c, id=f"Y{i}", 来源名称=f"官方{i}", 来源类型="官方统计", 原文核对="否", 可信度初评="中") for i, c in enumerate(cs)]
    fixed, rep = _cards.validate(cs2, registry.load(run))
    assert rep["摘要卡改低"] == ["Y0", "Y1"] and all(c["可信度初评"] == "低" for c in fixed)
    g = grid.category_grid(run, cs2 + [dict(cs[1], id="Y9")])
    cell = next(r for r in g["类别"] if r["类别名"] == "街头摊")["格子"]["规模与采用"]
    assert cell["状态"] == "不足" and cell["一手数"] == 0 and cell.get("算上摘要卡可达标"), cell
    # v3 L10.16:仍作主依据的摘要卡由程序标出
    from tuiyan import verify
    save_json(run / "cards_all.json", cs2)
    save_json(run / "ded_t.json", {"形态": [{"id": "F1", "可信度": "中", "依据卡片": ["Y0"]}, {"id": "F2", "依据卡片": ["Z9"]}]})
    sm = verify.main_evidence(run, "ded_t.json")
    assert [r["形态"] for r in sm["形态"]] == ["F1"] and sm["可信度超过低的形态"] == ["F1"]
    assert (run / "checks" / "summary_main_ded_t.json").exists()
    # v3 L4.20 / L4.21:记忆边界按模式分写;工具库摘录进检索说明,回测不列截止日以后运行的条目
    from tuiyan import briefs as _b, tools as _t
    lib = base / "lib.json"
    save_json(lib, {"通用": [{"工具": "通用工具 {x}", "国家": []}],
                    "条目": [{"工具": "新工具", "国家": ["美国"], "来源": "r/R1", "截止日": "2026-11-11"},
                           {"工具": "旧工具", "国家": ["美国"], "来源": "r/R2", "截止日": "2015-01-01"}]})
    txt = _t.for_registry({"地区": "某国", "参照国": ["美国"], "模式": "回测", "截止日": "2016-12-31"}, lib)
    assert "旧工具" in txt and "新工具" not in txt and "{" not in txt
    assert "新工具" in _t.for_registry({"地区": "美国", "模式": "运行", "截止日": "2026-11-13"}, lib)
    runreg = dict(registry.load(run), 模式="运行", 截止日="2026-11-13")
    rr, pr = _b.render("retriever.md", runreg, {"轮次": 1, "任务格子": "x", "前缀": "R101", "本轮重点": "无",
                                                 "卡片格式": "文件:card_format.md"})
    assert not pr and "可以凭记忆用公司名" in rr and "具名词(公司" not in rr and "时效(运行模式必守)" in rr, pr
    assert "模型自身知识只到 2026-06-30" in rr and "原文核对" in rr and "⑦" in rr
    br, pb = _b.render("retriever.md", registry.load(run), {"轮次": 1, "任务格子": "x", "前缀": "R101", "本轮重点": "无",
                                                            "卡片格式": "文件:card_format.md"})
    assert not pb and "具名词出处" in br and "可以凭记忆" not in br and "时效(运行模式必守)" not in br
    so_run, p1 = _b.render("second_order.md", runreg, {"禁止读取": "无", "检索上限": 8, "卡片格式": "文件:card_format.md", "草稿推演文件": "draft_deduction.json"})
    so_bt, p2 = _b.render("second_order.md", registry.load(run), {"禁止读取": "无", "检索上限": 8, "卡片格式": "文件:card_format.md", "草稿推演文件": "draft_deduction.json"})
    assert not p1 and not p2 and "候选名可以用真实" in so_run and "不放进检索词" in so_bt and "不放进检索词" not in so_run
    # v3 L4.26:状态码正常但返回拒绝页时不用无头浏览器去读
    from tuiyan import fetch as _f
    calls = []
    _f._direct = lambda u: (200, u, "text/html", b"<html><title>Access Denied</title><body>blocked</body></html>")
    _f._render = lambda u: calls.append(u)
    r = _f.fetch("https://example.gov/x", cache=base / "fc")
    assert r["结果"] == "网站拒绝程序访问" and not calls, r
    _f._direct = lambda u: (200, u, "text/html", b"<html><body><div id=app></div></body></html>")
    _f._render = lambda u: (calls.append(u), (200, u, "text/html", ("<html><body><article>" + "正文" * 300 +
                                                                    "</article></body></html>").encode()))[1]
    r = _f.fetch("https://example.gov/y", cache=base / "fc")
    assert r["结果"] == "成功" and r["取证级别"] == "②" and calls == ["https://example.gov/y"], r
    shutil.rmtree(base)
    print("全部通过")


def test_checks(base):
    """v3 附录 E 第 2–4 项:卡的四项打分、联合概率与封顶、默认可信度、主依据、分支概率、关系边、"各约一半"写法。"""
    from tuiyan import checks as C
    from tuiyan import report_check as rc
    # L4.8 四项打分(数值先用 v2 第 20 节原值):9–12 高、6–8 中、0–5 低;利益相关减 1;摘要卡只能低
    assert C.card_score({"四项打分": {"来源类型": 3, "离事件多近": 3, "独立印证": 2, "能否验证": 1}}) == ("高", 9)
    assert C.card_score({"四项打分": {"来源类型": 3, "离事件多近": 3, "独立印证": 2, "能否验证": 1, "利益相关": "是"}}) == ("中", 8)
    assert C.card_score({"四项打分": {"来源类型": 3, "离事件多近": 3, "独立印证": 2, "能否验证": 1}, "事后资料": "是"}) == ("中", 6)
    assert C.card_score({"可信度初评": "高"}) == (None, None) and C.card_tier({"可信度初评": "高"}) == "高"
    assert C.card_tier({"可信度初评": "中", "原文核对": "否"}) == "低"
    cs = [{"id": "a", "可信度初评": "低", "四项打分": {"来源类型": 3, "离事件多近": 3, "独立印证": 3, "能否验证": 3}}]
    assert C.score_cards(cs) == ["a"] and cs[0]["可信度初评"] == "高" and cs[0]["可信度自评"] == "低"
    # 联合概率:必要前提相乘,"不成立"取 1 − p,相关前提同组取最低
    probs = {"P1": 0.8, "P2": 0.6, "P3": 0.5}
    assert C.joint_prob({"依赖共同前提": ["P1", "P2"]}, probs) == (0.48, [])
    assert C.joint_prob({"依赖共同前提": ["P1", "P3不成立"]}, probs) == (0.4, [])
    assert C.joint_prob({"依赖前提": [{"前提": "P2", "方向": "不利"}]}, probs) == (0.4, [])  # 旧写法
    assert C.joint_prob({"依赖共同前提": ["P1", "P2", "P3"], "相关前提": [["P1", "P2"]]}, probs) == (0.3, [])
    assert C.joint_prob({"依赖共同前提": []}, probs) == (1.0, []) and C.joint_prob({}, probs) == (None, [])
    assert C.joint_prob({"依赖共同前提": ["P9"]}, probs)[1]
    cards = {f"c{i}": {"id": f"c{i}", "可信度初评": t} for i, t in enumerate(["高", "高", "中", "低", "低"])}
    cards["s"] = {"id": "s", "可信度初评": "中", "原文核对": "否"}
    cards["x"] = {"id": "x", "可信度初评": "高", "事后资料": "是"}
    prem = {"前提": [{"id": "P1", "概率": 0.8}, {"id": "P2", "概率": 0.4}]}

    def form(**kw):
        f = {"id": "F01", "依据卡片": ["c0", "c1", "c2", "c3", "c4", "s", "x"], "主依据卡片": ["c0", "c1", "c2"],
             "依赖共同前提": ["P1"], "联合概率": 0.8, "可信度": "中", "默认可信度": "中"}
        f.update(kw)
        return f

    def probs_of(*fs, mode="运行", status=None):
        return C.probability_problems({"共同前提": prem, "形态": list(fs)}, cards, status, mode)

    assert probs_of(form()) == []
    assert any("缺'主依据卡片'" in x for x in probs_of({k: v for k, v in form().items() if k != "主依据卡片"}))
    assert any("不在依据卡片里" in x for x in probs_of(form(主依据卡片=["c0", "zz"])))
    assert any("事后资料卡" in x for x in probs_of(form(主依据卡片=["c0", "x"]), mode="回测"))
    assert not any("事后资料卡" in x for x in probs_of(form(主依据卡片=["c0", "x"])))
    assert any("摘要卡" in x for x in probs_of(form(主依据卡片=["c0", "s"])))
    assert any("复算为 0.32" in x for x in probs_of(form(依赖共同前提=["P1", "P2"], 联合概率=0.5)))
    capped = probs_of(form(依赖共同前提=["P1", "P2"], 联合概率=0.32))
    assert any("封顶为低" in x for x in capped) and any("应为 低" in x for x in capped)
    assert probs_of(form(依赖共同前提=["P1", "P2"], 联合概率=0.32, 可信度="低", 默认可信度="低")) == []
    assert any("缺'依赖共同前提'" in x for x in probs_of({k: v for k, v in form().items() if k != "依赖共同前提"}))
    # 默认可信度:主依据多数为低 → 低(并列取低);依赖格子达标不到一半降一档;偏离写理由
    assert any("应为 低" in x for x in probs_of(form(主依据卡片=["c2", "c3"])))
    status = {"甲|规模与采用": "满足", "甲|单位经济": "不足", "甲|制度": "空"}
    f = form(依赖格子=["甲|规模与采用(达标)", "甲|单位经济", "甲|制度"])
    assert any("不到一半" in x for x in probs_of(f, status=status))
    assert probs_of(form(依赖格子=["甲|规模与采用", "乙|用户行为(达标)"]), status=status) == []
    assert any("缺'可信度理由'" in x for x in probs_of(form(可信度="低")))
    assert probs_of(form(可信度="低", 可信度理由="单一来源")) == []
    # 双分支:分支概率要写,且与前提概率一致
    fa = form(id="F02a", 分支="P2成立", 依赖共同前提=["P2"], 联合概率=0.4, 分支概率=0.4)
    fb = form(id="F02b", 分支="P2不成立", 依赖共同前提=["P2不成立"], 联合概率=0.6, 分支概率=0.6)
    assert probs_of(fa, fb) == []
    assert any("缺'分支概率'" in x for x in probs_of(form(id="F02a", 分支="P2成立", 依赖共同前提=["P2"], 联合概率=0.4)))
    assert any("不符" in x for x in probs_of(dict(fb, 分支概率=0.4)))
    # 关系边
    lists = {"关键驱动": [{"驱动": "城镇化(人口进城)"}, {"驱动": "老龄化"}], "类别": [{"类别名": "便利店"}]}
    edges = [{"id": "E01", "起点": "城镇化", "终点": "P1", "方向": "正", "强度": "中", "依据卡片": ["c0"]},
             {"id": "E02", "起点": "P1", "终点": "便利店", "方向": "正", "强度": "强", "依据卡片": ["c1"]},
             {"id": "E03", "起点": "便利店", "终点": "F01", "方向": "正", "强度": "中", "依据卡片": ["c2"]},
             {"id": "E04", "起点": "老龄化", "终点": "F02", "方向": "负", "强度": "定性", "依据卡片": [], "推断": True}]
    ded = {"共同前提": prem, "关系边": edges, "形态": [{"id": "F01", "依据关系边": ["E03"]},
                                                     {"id": "F02", "依据关系边": ["老龄化 → F02"]}]}
    assert C.edge_problems(ded, lists, cards) == []
    old = dict({k: v for k, v in ded.items() if k != "关系边"}, 补充关系边=edges)
    assert C.edge_problems(old, lists, cards) == ["关系边写在旧键'补充关系边'里,改用新键'关系边'(程序暂按旧键读)"]
    bad = [dict(edges[0], 方向="加强", 依据卡片=["zz"]), {"id": "E09", "起点": "某个新名字", "终点": "F01", "依据卡片": []}]
    pr = C.edge_problems(dict(ded, 关系边=bad + edges[1:]), lists, cards)
    assert any("方向写'加强'" in x for x in pr) and any("不存在的卡片" in x for x in pr)
    assert any("缺 ['方向', '强度']" in x for x in pr) and any("对不上" in x for x in pr) and any("只能写弱或定性" in x for x in pr)
    pr = C.edge_problems(dict(ded, 关系边=edges[1:]), lists, cards)  # 拿掉 E01:城镇化没连出,F01 也回溯不到驱动
    assert any("关键驱动'城镇化'" in x for x in pr) and not any("F01" in x for x in pr)  # F01 仍可回溯到 P1
    pr = C.edge_problems(dict(ded, 关系边=[edges[2], edges[3]], 未连驱动=[{"驱动": "城镇化", "原因": "测试"}]), lists, cards)
    assert pr == ["F01 的依据关系边回溯不到任何关键驱动或共同前提(L9.42)"], pr
    assert any("缺'依据关系边'" in x for x in C.edge_problems(dict(ded, 形态=[{"id": "F01"}]), lists, cards))
    assert C.edge_problems({"形态": []}, lists, cards)[0].startswith("缺顶层'关系边'")
    # 交付检查:两支概率相差 ≤0.1 要写"各约一半"
    bded = {"共同前提": {"前提": [{"id": "P9", "概率": 0.45, "前提": "外国仓储机器人新型号继续获得授权"}]},
            "形态": [{"id": "F19a", "名称": "仓储机器人按月租用成为主流", "分支": "P9成立", "分支概率": 0.45},
                     {"id": "F19b", "名称": "外国新型号受限、租用放缓", "分支": "P9不成立", "分支概率": 0.55}]}
    rep = base / "branch.md"
    rep.write_text("## 9.1 仓储机器人按月租用两种走向各约一半\n\n外国新型号能否进入决定成败。\n")
    assert rc.branch_wording(base, rep, bded) == []
    rep.write_text("## 9.1 仓储机器人按月租用会成功\n\n别处:两种走向各约一半的是另一件事。\n")
    assert rc.branch_wording(base, rep, bded) and "P9" in rc.branch_wording(base, rep, bded)[0]
    bded["形态"][1]["分支概率"] = 0.75
    assert rc.branch_wording(base, rep, bded) == []
    test_rules_and_terms(base)
    test_cards_and_echo(base)


def test_rules_and_terms(base):
    # 附录 E 第 11 项(L0.10):framework.json 的值与 v3 正文一致;v3 改了值而配置没改要报出来
    from tuiyan import rulecheck
    assert rulecheck.check() == [], rulecheck.check()
    v3 = rulecheck.V3.read_text()
    bad = rulecheck.check(v3.replace('framework"调度.并发上限"(现 20)', 'framework"调度.并发上限"(现 12)'))
    assert any("调度.并发上限" in x for x in bad), bad
    bad = rulecheck.check(v3.replace("不超过 72", "不超过 60"))
    assert any("72" in x and "EXTRA" in x for x in bad), bad
    fw = json.loads(rulecheck.FW.read_text())
    fw["调度"]["各角色每份检索上限"]["反方"] = 10
    assert any("反方" in x for x in rulecheck.check(fw=fw))
    # 附录 E 第 12 项:说明模板与程序文字只用标准名(JSON 键名、兼容旧数据的值除外)
    from tuiyan import terms
    hits = terms.scan(["tuiyan/templates", "tuiyan", "viewer", "README.md", "docs/使用说明.md"])
    assert hits == [], hits[:10]
    t = base / "terms_probe.md"
    t.write_text('# 审核员任务说明\n把握程度照抄;读"补充关系边"(旧键)也认\n顶层"补充关系边"兼容\n快速档\n')
    got = [(h["行"], h["写法"]) for h in terms.scan([str(t)])]
    assert got == [(1, "审核员"), (2, "把握程度"), (4, "快速档")], got
    # 附录 E 第 13 项(L11.7、L11.30):报告正文里的内部用语列成提醒;名词解释一节不算
    t.write_text("## 1. 结论\n\n反方认为盘子偏小,观察名单另列;违反方法规则的直接修正。\n\n## 名词解释\n\n| 盘子 | 不该出现 |\n")
    ext = terms.external_hits(t)
    assert len(ext) == 3 and all(x.startswith("第 3 行") for x in ext), ext
    from tuiyan import report_check as rc
    assert rc.deliver(t)["提醒:内部用语"] == ext
    test_items_15_19(base)


def test_items_15_19(base):
    from tuiyan import critique, stop, report_check as rc, report_method as rm
    # 附录 E 第 15 项(L11.18):段落字数上限读 framework"调度.报告段落字数上限"
    assert rc._long_limit({"调度": {"报告段落字数上限": 120}, "报告段落字数上限": 999}) == 120
    assert rc._long_limit({}) == 250
    assert rc._long_limit() == load_json(Path(__file__).resolve().parent.parent / "config" / "framework.json")["调度"]["报告段落字数上限"]
    # 附录 E 第 16 项(L10.12、L9.29):反方后观察名单不按先后截断,超限交修订由推演者取舍
    ded = {"形态": [{"id": "F01", "名称": "甲", "成败": "成功", "可信度": "中"}],
           "观察名单": [{"内容": f"原有{i}"} for i in range(8)]}
    crit = {"逐个形态": [{"id": "F01", "建议": ["收窄"], "意见类型": "新证据", "降级依据": {"反面卡": ["X1-001"]},
                       "转入观察名单的部分": ["收窄甲"]}],
            "观察名单": ["反方新增1", "反方新增2", "原有0"]}
    post = critique.apply(ded, crit)
    names = [w["内容"] for w in post["观察名单"]]
    assert names == [f"原有{i}" for i in range(8)] + ["收窄甲", "反方新增1", "反方新增2"], names
    assert "观察名单_超出上限未列" not in post and post["观察名单待取舍"]["条数"] == 11
    todo = [x for x in post["反方待补写"] if x["形态"] == "观察名单"]
    assert todo and "反方新增2" in todo[0]["理由"], post["反方待补写"]
    # 修订里推演者取舍过(修订记录点到"观察名单"):以修订版为准,不再补回
    rev = dict(ded, 观察名单=[{"内容": f"原有{i}"} for i in range(7)] + [{"内容": "收窄甲"}],
               修订记录=[{"形态": "观察名单", "改了什么": "合并原有7,删反方新增1、2"}])
    post2 = critique.apply(rev, crit, revised=True)
    assert len(post2["观察名单"]) == 8 and "观察名单待取舍" not in post2
    assert not [x for x in post2["反方待补写"] if x["形态"] == "观察名单"]
    # 没超限:不进待补写
    assert not critique.apply({"形态": ded["形态"], "观察名单": []}, crit)["反方待补写"]
    # 附录 E 第 17 项(L6.11):改判后形态的起量年份变了也算结论变化,即使检查员写"变化数"0
    run = base / "stop17"
    run.mkdir()
    save_json(run / "lists.json", {"类别": []})
    save_json(run / "grid.json", {"类别": []})
    save_json(run / "draft_deduction.json", {"形态": [{"id": "F01", "成败": "成功", "可信度": "中", "预计起量": "2018"}]})
    stab = {"形态变化": [{"形态": "F01", "变化": "不变"}], "变化数": 0, "新形态数": 0,
            "改判后形态": [{"id": "F01", "成败": "成功", "可信度": "中", "预计起量": "2019"}], "关键格子裁决": []}
    save_json(run / "stability_r3.json", stab)
    d = stop.decide(run, 3, run / "stability_r3.json")
    assert d["程序比出的结论变化"] == [{"形态": "F01", "字段": "预计起量", "从": "2018", "到": "2019"}], d
    assert not d["原因"].startswith("结论稳定"), d
    stab["改判后形态"][0]["预计起量"] = "2018"
    save_json(run / "stability_r3.json", stab)
    d = stop.decide(run, 3, run / "stability_r3.json")
    assert d["决定"] == "停" and d["原因"].startswith("结论稳定") and not d["程序比出的结论变化"], d
    # 附录 E 第 19 项(L11.21、L5.7、L2.15):停止原因改成对外说法;本地语言按来源推断
    assert "格子" not in rm.stop_reason(run)[0]
    assert rm.card_lang({"来源": "https://www.federalreserve.gov/x", "来源名称": "美联储"}) == "en"
    assert rm.card_lang({"来源": "https://www.yicai.com/news/1", "来源名称": "第一财经"}) == "zh"
    assert rm.card_lang({"来源": "https://x.co.kr/a", "来源名称": "Maeil"}) == "ko"


def test_cards_and_echo(base):
    """v3 附录 E 第 32–38 项:回显缺键、时间截断、卡字段必填、同一事实重复写卡、卡层时效备注、新方向链接、排序漏排。"""
    from tuiyan import briefs, cards as K, gaps
    reg = {"问题原文": "q", "地区": "某国", "截止日": "2016-12-31", "时间窗": "2017–2021", "模式": "回测"}
    # 32(L1.5):没写回显参数或缺键都打回
    assert briefs.echo_check({}, reg) == ["缺回显参数"]
    assert briefs.echo_check({"回显参数": {k: reg[k] for k in ("问题原文", "地区", "截止日", "时间窗")}}, reg) == ["缺键:模式"]
    assert briefs.echo_check({"回显参数": dict(reg, 地区="别国")}, reg) == ["地区"]
    assert briefs.echo_check({"回显参数": dict(reg)}, reg) == []
    assert O._echo({"x": 1}, reg) and not O._echo({"回显参数": dict(reg)}, reg)
    # 34(L4.2):card_format.md 的字段表与 cards.FIELDS 一致(再加四项打分);必填缺了报出
    fmt = (Path(K.__file__).parent / "templates" / "card_format.md").read_text(encoding="utf-8")
    keys = re.findall(r'^\s*[{ ]"([^"]+)":', fmt.split("```")[1], re.M)
    assert [k for k in keys if k != "四项打分"] == K.FIELDS, keys
    full = {"id": "R1-001", "事实": "x", "发生时间": "2016-05", "发布日期": "2016-06", "主体": ["甲"], "地区": "某国",
            "来源": "https://a", "来源名称": "甲报", "来源类型": "媒体报道", "来源立场": "中立", "事后资料": "否",
            "格子": ["便利店|规模与采用"], "回答": "规模", "链条": ["B商业形态"], "层次": "中观", "原文核对": "是"}
    assert K.missing_fields(full) == []
    assert K.missing_fields(dict(full, 主体=[], 来源立场="", 回答=None)) == ["主体", "来源立场", "回答"]
    assert K.missing_fields(dict(full, 格子=[], 子项="行业结构", 回答=None)) == [], "只挂子项的卡不要求回答"
    # 33(L4.12):发生晚于截止日的卡改标事后资料;只在截止后才见到的名称标出
    late = dict(full, id="R1-002", 发生时间="2017-03", 发布日期="2017-04", 主体=["新公司乙"], 事实="新公司乙成立")
    post = dict(full, id="R1-003", 发布日期="2018-01", 事后资料="是", 主体=["甲", "丙"], 来源名称="丁研究")
    out, rep = K.validate([dict(full), late, post], reg)
    assert rep["发生晚于截止日"] == ["R1-002"] and "R1-002" in rep["改标事后资料"] and out[1]["事后资料"] == "是"
    assert rep["截止后才出现的名称"] == {"新公司乙": ["R1-002"], "丙": ["R1-003"]}, rep["截止后才出现的名称"]
    # 35(L4.1):同一来源、同一数值、同一发生时间的卡算重复写卡;数值不同(不同口径)不算
    a = dict(full, 数值="3.2 亿")
    assert K.duplicate_facts([a, dict(a, id="R2-001", 数值="3.2亿"), dict(a, id="R2-002", 数值="3.5 亿")]) == [["R1-001", "R2-001"]]
    # 36(L4.19):按发布频率判断是不是最新一期;缺字段的旧卡按发生时间、默认 12 个月(只写年份的按当年 12 月算)
    runreg = dict(reg, 模式="运行", 截止日="2026-11-13")
    old = dict(full, 数值="100", 发生时间="2024")
    assert K.stale_without_note(old, "2026-11-13")["早于截止日(月)"] == 23
    assert K.stale_without_note(dict(old, 发生时间="2025"), "2026-11-13") is None
    assert K.stale_without_note(dict(old, 备注="时效:2025 年数据尚未发布"), "2026-11-13") is None
    assert K.stale_without_note(dict(old, 来源类型="官方文件"), "2026-11-13") is None
    assert K.stale_without_note(dict(old, 发生时间="2025Q2"), "2026-11-13")["早于截止日(月)"] == 17
    _, rep = K.validate([dict(old)], runreg)
    assert [x["id"] for x in rep["过时数据"]] == ["R1-001"] and rep["缺时效字段"][0]["id"] == "R1-001"
    _, rep = K.validate([dict(old)], reg)
    assert rep["过时数据"] == [], "回测以截止日 2016-12-31 为准,2024 的卡不算过时"
    # 检索任务交回时:缺字段、发生晚于截止日、重复写卡、新方向没链接都打回(检索 validate)
    run = base / "cardchk"
    registry.create(run, 问题原文="q", 地区="某国", 参照国=["中国"], 截止日="2016-12-31", 时间窗="2017–2021",
                    成败标准=["市场份额"], 档位="标准")
    (run / "cards").mkdir()
    (run / "reports").mkdir()
    e = echo(registry.load(run))
    job = {"id": "R101", "工作目录": str(run), "输出": ["reports/R101.json", "cards/R101.jsonl"], "角色": "检索",
           "类型": "运行目录"}

    def put(cs, rep):
        (run / "cards" / "R101.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cs))
        save_json(run / "reports" / "R101.json", {"格子结果": {"便利店|规模与采用": "满足"}, "检索次数": 12,
                                                  "打开原文次数": 3, "回显参数": e, **rep})
        return O.validate(run, job)[0]

    c1 = dict(full, id="R101-001")
    assert put([c1], {"新方向": [{"方向": "社区团购", "来源": "https://y", "发布日期": "2016-05-01"}]}) == []
    p = put([dict(c1, 来源立场=""), dict(c1, id="R101-002", 发生时间="2017-02", 数值="5"),
             dict(c1, id="R101-003", 发生时间="2017-02", 数值="5")],
            {"新方向": [{"方向": "社区团购"}, {"方向": "无人店", "来源": "https://z", "发布日期": "2018-01-01"}]})
    txt = "\n".join(p)
    assert "缺必填字段" in txt and "发生时间晚于截止日" in txt and "写了不止一张" in txt and "2 个新方向" in txt, p
    save_json(run / "reports" / "R101.json", {"格子结果": {}})
    assert any("缺回显参数" in x for x in O.validate(run, job)[0])
    # 38(L3.5):漏排的打回补排;补派用完仍没排的记"未排",不再按"高"
    save_json(run / "gaps_r1.json", [{"序号": i, "类型": "格子", "格子": f"便利店|{f}"}
                                     for i, f in enumerate(["规模与采用", "单位经济", "制度"])])
    save_json(run / "grid.json", {"类别": []})
    save_json(run / "gap_rank_r1.json", [{"序号": 0, "优先级": "低"}, {"序号": 1, "优先级": "高"}])
    rj = {"id": "排序r1", "工作目录": str(run), "输出": ["gap_rank_r1.json"], "角色": "排序", "类型": "运行目录"}
    p, ok = O.validate(run, rj)
    assert ok and len(p) == 1 and "[2]" in p[0], p
    keep, low = gaps.apply_rank(run, 1, "快速")
    assert [g["格子"] for g in keep] == ["便利店|单位经济"] and {g["优先级"] for g in low} == {"低", "未排"}
    keep, low = gaps.apply_rank(run, 1, "标准")
    assert [(g["格子"], g["优先级"]) for g in keep] == [("便利店|单位经济", "高"), ("便利店|制度", "未排")]
    assert load_json(run / "state.json")["未排序缺口"] == {"1": [2]}


def test_items_28_48(base):
    """附录 E 第 28–31、42–48 项。"""
    import copy
    from tuiyan import checks as C, critique
    evo = {"当前值": "30%(R1-001)", "力量与趋势": "习惯链:员工使用率上升 × 制度链:州法要求人工复核", "临界值及依据": "50%,参照国进度(R1-002)",
           "越过时间": "2028", "越过后改判": "F01"}
    ded = {"核心判断": {"一句话": "x", "演进推演": evo, "分年份概率": {"2027": 0.3, "2030": 0.6}, "依据卡片": ["R1-001"]},
           "共同前提": {"前提": [{"id": "P1", "前提": "员工经常使用过半", "驱动类型": ["习惯"], "概率": 0.6, "依据卡片": ["R1-001"],
                               "演进推演": evo, "分年份概率": {"2027": {"概率": 0.3}, "2030": {"概率": 0.6}}},
                              {"id": "P2", "前提": "监管框架保持不变", "驱动类型": "制度", "概率": 0.5, "依据卡片": []}]},
           "形态": [{"id": "F01", "名称": "甲", "依据卡片": ["R1-001"], "起量指标": "≥10%", "预计起量": "2028",
                    "依赖共同前提": [{"id": "P1", "方向": "有利", "概率(窗口末)": 0.6}],
                    "演进": ["现在:30%", "临界值:50%", "何时越过:2028,P1 窗口末 0.6"]},
                   {"id": "F02", "名称": "乙", "依据卡片": ["R1-001"], "起量指标": "≥5 家", "预计起量": "2027",
                    "依赖共同前提": [], "类型原因": "关税已于 2025 年生效,订单正在转向海外仓"}]}
    assert C.form_rule_problems(ded) == [
        "这些判断没有引卡(依据卡片为空):['共同前提 P2'];没有卡支撑的删掉,或写成推断(\"推断\": true)并降可信度(L9.8)",
        "共同前提 P2 把'监管不变'当前提却没有依据卡片;无卡只能写成双分支(L9.28)",
        "F02 写明迁移已开始('已于 2025 年生效,订单正在转向'),却没有'转移测算'(预计起量 2027):写基线、转移量与时间、单位经济、"
        "格局、布局建议、缺什么;迁移其实没开始的在'类型原因'写明'迁移未开始'(L9.40)"], C.form_rule_problems(ded)
    ded["共同前提"]["前提"][1]["依据卡片"] = ["R1-003"]
    ded["形态"][1]["转移测算"] = {"基线": "x"}
    assert C.form_rule_problems(ded) == []
    # 第 28 项:依赖习惯驱动前提的形态要有三行"演进"并引用对应前提
    d = copy.deepcopy(ded)
    d["形态"][0]["演进"] = ["现在:30%", "临界值:50%"]
    assert any("缺三行'演进'" in x for x in C.form_rule_problems(d))
    d["形态"][0]["演进"] = ["现在:30%", "临界值:50%", "何时越过:2028"]
    assert any("没引用对应共同前提(P1)" in x for x in C.form_rule_problems(d))
    # 第 29 项:力量与趋势只一条链条、临界值没依据、分年份概率只一段
    d = copy.deepcopy(ded)
    d["核心判断"]["演进推演"] = dict(evo, 力量与趋势="模型能力提升", 临界值及依据="50%")
    d["核心判断"]["分年份概率"] = {"2030": 0.6}
    msgs = C.form_rule_problems(d)
    assert any("只涉及 1 条链条" in x for x in msgs) and any("没写依据" in x for x in msgs) \
        and any("不到两段" in x for x in msgs), msgs
    # 第 42 项:没引卡的判断:没标推断的打回,标了推断的交反方
    d = copy.deepcopy(ded)
    d["形态"][1]["依据卡片"] = []
    assert any("没有引卡" in x and "形态 F02" in x for x in C.form_rule_problems(d))
    d["形态"][1]["推断"] = True
    assert not any("没有引卡" in x for x in C.form_rule_problems(d))
    assert C.uncited_judgments(d) == [{"位置": "形态 F02", "名称": "乙", "已标推断": True}]
    # 第 43 项:引用了中间年份的值、没写方向
    d = copy.deepcopy(ded)
    d["形态"][0]["依赖共同前提"] = [{"id": "P1", "概率(窗口末)": 0.3}]
    msgs = C.form_rule_problems(d)
    assert any("用的是 2027 年的值" in x for x in msgs) and any("没写方向" in x for x in msgs), msgs
    # 第 44 项:起量指标、"监管不变"当成立前提无卡(双分支可以)
    d = copy.deepcopy(ded)
    d["形态"][0]["起量指标"] = ""
    d["形态"][1]["成立前提"] = "联邦监管不变"
    msgs = C.form_rule_problems(d)
    assert any("缺'起量指标'" in x and "F01" in x for x in msgs) and any("F02 把'监管不变'" in x for x in msgs), msgs
    d["形态"][1]["成立前提"] = "联邦监管不变(R1-004)"
    assert not any("F02 把" in x for x in C.form_rule_problems(d))
    # 第 45 项:写明迁移未开始的不报
    d = copy.deepcopy(ded)
    d["形态"][1].pop("转移测算")
    d["形态"][1]["类型原因"] += ";但迁移未开始"
    assert C.form_rule_problems(d) == []
    # 第 30 项:冲击条件形态也核对算式;参数要引卡或标推断;引的卡要存在;规模档认币种
    s = {"id": "S01", "潜在规模": {"窗口末估计": {"低": 10, "中": 20, "高": 30},
                                 "算式": {"低": "10 × 1 = 10", "中": "10(R1-001) × 2 = 20", "高": "10(R9-009) × 3 = 30"}}}
    msgs = critique.formula_problems({"形态": [], "冲击条件形态": [s]}, card_ids={"R1-001"})
    assert msgs == ["S01 低档算式的参数没引卡也没标'推断'(基数、增速、占比引卡;推出来的标推断,L9.36)",
                    "S01 的算式引了不存在的卡:['R9-009']"], msgs
    assert critique.currency("亿美元") == "USD" and critique.currency("亿元") == "CNY" and critique.currency("万亿日元") == "JPY"
    td = {"盘子": {"金额": 1000, "单位": "亿元"},
          "形态": [{"id": "F1", "潜在规模": {"窗口末估计": {"中": 10, "单位": "亿美元"}}},
                  {"id": "F2", "潜在规模": {"窗口末估计": {"中": 20, "单位": "亿元"}}}]}
    critique.size_tiers(td)
    assert td["形态"][0]["潜在规模档"] == "规模待估" and "币种" in td["形态"][0]["规模档说明"]
    assert td["形态"][1]["潜在规模档"] == "中" and td["形态"][1]["占盘子比例"] == 0.02
    td["盘子"]["汇率"] = {"USD": 7}
    critique.size_tiers(td)
    assert td["形态"][0]["潜在规模档"] == "大" and td["形态"][0]["占盘子比例"] == 0.07 and "规模档说明" not in td["形态"][0]
    # 第 31 项:专题细化形态不得大于主形态;同一形态用同一组数字
    main = {"形态": [{"id": "F13", "潜在规模": {"窗口末估计": {"低": 40, "中": 60, "高": 90, "单位": "亿美元"}}}]}
    cu = {"形态": [{"id": "M1-F1", "关系": "细化", "对应主形态": "F13",
                   "潜在规模": {"窗口末估计": {"低": 50, "中": 55, "高": 80, "单位": "亿美元"}}},
                  {"id": "M1-F2", "关系": "细化", "对应主形态": "F13",
                   "潜在规模": {"窗口末估计": {"低": 40, "中": 60, "高": 95, "单位": "亿美元"}}},
                  {"id": "M1-F3", "关系": "延伸", "对应主形态": "F13",
                   "潜在规模": {"窗口末估计": {"低": 400, "中": 600, "高": 900, "单位": "亿美元"}}}]}
    msgs = O.custom_number_problems(cu, main)
    assert len(msgs) == 2 and "M1-F1" in msgs[0] and "低档大于主形态" in msgs[0] and "同一形态" in msgs[1] \
        and "高档数字不一致" in msgs[1], msgs
    from tuiyan import report_tiers
    assert "只增不改" not in Path(report_tiers.__file__).read_text(encoding="utf-8")
    # 第 46 项:修订版也核对类别去向
    run = base / "rev46"
    (run / "cards").mkdir(parents=True)
    registry.create(run, 问题原文="q", 地区="某国", 参照国=["中国"], 截止日="2026-11-13", 时间窗="2026-11–2030",
                    成败标准=["市场份额"], 档位="标准", 任务="t")
    save_json(run / "cards_all.json", [{"id": "R1-001"}])
    save_json(run / "grid.json", {"类别": [{"类别名": "便利店", "格子": {"规模与采用": {"卡片": ["R1-001"]}}}]})
    save_json(run / "deduction_A_rev.json", {"形态": [{"id": "F01", "依据卡片": ["R1-001"]}]})
    job = {"id": "修订A", "工作目录": str(run), "输出": ["deduction_A_rev.json"], "角色": "正式推演", "类型": "运行目录"}
    assert any("类别去向" in x and "便利店" in x for x in O.validate(run, job)[0])
    # 第 47 项:反方检索不超过 8 次
    rj = {"角色": "反方"}
    assert O.critic_search_problems({"检索次数": 3, "检索词": ["a"] * 9}, rj) == ["反方检索 9 次,超过上限 8 次(L10.7)"]
    assert O.critic_search_problems({"检索次数": 8}, rj) == [] and "缺'检索次数'" in O.critic_search_problems({}, rj)[0]
    # 第 48 项:反方意见的结构化字段"要求补写的内容";旧意见仍按关键词识别
    fd = {"形态": [{"id": "F01", "演进": ["a", "b", "c"]}, {"id": "F02"}]}
    cr = {"逐个形态": [{"id": "F01", "意见类型": "违规", "要求补写的内容": [{"内容": "转移测算", "说明": "迁移已开始"}, "演进"]},
                    {"id": "F02", "意见类型": "新证据", "要求补写的内容": ["补一段与参照国的对比"]},
                    {"id": "F02", "意见类型": "违规", "建议理由": "缺转移测算"}],
          "对共同前提的意见": [{"前提": "P3", "意见": "x", "意见类型": "违规", "要求补写的内容": ["分年份概率"]}]}
    todo = critique.content_todo(fd, cr)
    assert [(x["形态"], x["缺"]) for x in todo] == [("F01", "转移测算"), ("F02", "补一段与参照国的对比"), ("F02", "转移测算"),
                                                   ("P3", "按反方意见处理(违规):补写分年份概率")], todo
    fd["修订记录"] = [{"形态": "F02", "改了什么": "补了对比"}, {"形态": "P3"}]
    fd["形态"][1]["转移测算"] = {"基线": "x"}
    fd["形态"][0]["转移测算"] = {"基线": "y"}
    assert critique.content_todo(fd, cr) == []


if __name__ == "__main__":
    main()
