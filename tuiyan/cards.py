"""证据卡:合并、去重、校验。校验只报问题和做确定无疑的修正,不丢弃信息不全的卡。"""
from collections import Counter
from pathlib import Path

import re

from .common import after, framework, is_summary, load_json, load_jsonl, save_json, split_cells
from . import timeliness
from .verify import apply_results, apply_updates

# v3 L4.2:证据卡字段的唯一清单(card_format.md 的字段与它一致,测试核对);四项打分见 L4.8
FIELDS = ["id", "事实", "发生时间", "发布日期", "主体", "地区", "数值", "数据期", "发布频率", "最新一期核对", "来源", "来源名称",
          "来源类型", "来源立场", "事后资料", "原文核对", "格子", "回答", "链条", "层次", "子项", "候选关系", "可信度初评", "备注"]
# 必填(缺了报"缺字段";检索任务交回时补派,L4.2)。"回答"只对挂了"类别|面"格子的卡必填(L4.4);
# "原文核对"单独核对(L4.9);链条、层次、格子 / 子项按标签核对(L4.3)
REQUIRED = ["id", "事实", "发生时间", "发布日期", "主体", "地区", "来源", "来源名称", "来源类型", "来源立场", "事后资料"]
TAGS = ["格子", "链条", "层次"]
# L4.2、L4.19:带数值、不是事件的卡另须写数据期、发布频率、最新一期核对(timeliness.TIME_FIELDS);
# 检索、核实、更新任务交回时(运行模式)缺了打回,合并时旧卡只报告


def _empty(v):
    return v is None or (isinstance(v, (str, list, dict)) and not (v.strip() if isinstance(v, str) else v))


def missing_fields(c):
    """L4.2:这张卡缺的必填字段(时效三字段另由 timeliness.missing_fields 核对)。"""
    miss = [k for k in REQUIRED if _empty(c.get(k))]
    if c.get("格子") and _empty(c.get("回答")):
        miss.append("回答")
    return miss


def stale_without_note(c, cutoff):
    """L4.19:按发布频率判断(timeliness.assess)不是最新一期、又没有明确交代的卡,返回判断结果;否则 None。
    事件卡(发布频率"一次性";没写频率的官方文件)不算过时;缺数据期、发布频率的旧卡按发生时间与默认月数判断。"""
    return timeliness.stale(c, cutoff)


def _value_key(v):
    return re.sub(r"\s+", "", str(v)).lower()


def duplicate_facts(cards):
    """L4.1:同一事实重复写卡——同来源(网址)、同数值、同发生时间的卡分组;数值为空的不比。
    同一事实不同口径(数值不同)分开写卡是对的,不算重复。返回 [[id, ...], ...]。"""
    groups = {}
    for c in cards:
        v, src = c.get("数值"), str(c.get("来源") or "").strip().rstrip("/").lower()
        if _empty(v) or str(v).strip().lower() == "null" or not src:
            continue
        groups.setdefault((src, _value_key(v), str(c.get("发生时间") or "")), []).append(c.get("id"))
    return [ids for ids in groups.values() if len(ids) > 1]


def _names(c):
    v = c.get("主体") or []
    if isinstance(v, str):
        v = re.split(r"[、,,;;/]", v)
    return {str(x).strip() for x in v if str(x).strip()}


def post_cutoff_names(cards, cutoff):
    """L4.12(回测与灰色区):只在截止日后才见到的名称——事后资料或发生晚于截止日的卡,"主体"里的名称
    没有任何一张截止日前的卡(不是事后资料、发生不晚于截止日)提到(主体、事实、来源名称里都没有);
    这张卡自己的发布机构不算。可能是截止后才出现的公司或产品,也可能只是截止前资料没查到;只标记不拦,
    交内容检查、反方与复盘看。返回 {名称: [卡 id]}。"""
    pre = [c for c in cards if c.get("事后资料") != "是" and not after(c.get("发生时间"), cutoff)]
    pre_text = "\n".join(f"{c.get('事实', '')} {c.get('来源名称', '')} {' '.join(_names(c))}" for c in pre).lower()
    pre_ids, out = {id(c) for c in pre}, {}
    for c in cards:
        if id(c) in pre_ids or not (c.get("事后资料") == "是" or after(c.get("发生时间"), cutoff)):
            continue
        own = str(c.get("来源名称") or "").lower()
        for n in _names(c):
            if n.lower() not in pre_text and n.lower() not in own:  # 发布机构自己(事后报告的作者)不算
                out.setdefault(n, []).append(c.get("id"))
    return out


def load_all(run_dir):
    run = Path(run_dir)
    cards, bad = [], []
    for f in sorted((run / "cards").glob("*.jsonl")):
        c, b = load_jsonl(f)
        for x in c:
            x.setdefault("_文件", f.name)
        cards += c
        bad += b
    for f in (run / "cards_import").glob("*.json") if (run / "cards_import").exists() else []:
        cards += load_json(f, [])
    # v3 L5.8:核实任务的结果(reports/V*.json)写回原卡;L4.19:更新数据任务的结果(reports/U*.json)标旧卡"被更新";原卡文件不动
    return apply_updates(run, apply_results(run, cards)), bad


def validate(cards, registry):
    """返回 (修正后的卡, 问题报告)。修正四种:发布日期晚于截止日却没标事后资料,改标'是';
    发生时间晚于截止日的(L4.12,回测与灰色区)改标事后资料'是'、备注写明,不能作依据;
    写了四项打分的卡按打分改写可信度初评(L4.8);摘要卡(v3 L4.9)可信度初评不是"低"的,改为"低"并在备注写明。"""
    fw = framework()
    faces = set(fw["六个面"])
    cutoff = registry["截止日"]
    backtest = registry.get("模式") in ("回测", "灰色区")
    report = {"缺字段": [], "缺标签": [], "重复id": [], "发生晚于截止日": [], "改标事后资料": [],
               "面不在六个面里": [], "坏行": [], "摘要卡": [], "摘要卡改低": [], "缺原文核对": 0,
               "缺时效字段": [], "过时数据": [], "疑似有更高频率": [], "已被更新": [], "疑似重复写卡": [], "截止后才出现的名称": {}}
    # L4.8:写了"四项打分"的卡,可信度初评由程序算(检索员自评不同的留在"可信度自评")
    from .checks import score_cards
    report["可信度按四项打分改写"] = score_cards(cards)
    ids = Counter(c.get("id") for c in cards)
    report["重复id"] = [k for k, v in ids.items() if v > 1]
    for c in cards:
        miss = missing_fields(c)  # L4.2;旧卡缺字段只报不拦
        if miss:
            report["缺字段"].append({"id": c.get("id"), "字段": miss})
        lack = [k for k in TAGS if not c.get(k)]
        if lack:
            report["缺标签"].append({"id": c.get("id"), "标签": lack})
        if backtest and after(c.get("发生时间"), cutoff):
            # L4.12:只收截止日前发生的事实;检索交回时已打回(orchestrate.validate),漏进来的改标事后资料,不能作依据
            report["发生晚于截止日"].append(c.get("id"))
            if c.get("事后资料") != "是":
                c["事后资料"] = "是"
                c["备注"] = ";".join(x for x in (c.get("备注"), "程序校验:发生时间晚于截止日(L4.12),改标事后资料,不能作依据") if x)
                report["改标事后资料"].append(c.get("id"))
        # L4.19:时效按发布频率判断(回测与灰色区同样以截止日为准);合并时只报告,不拦旧卡
        tmiss = timeliness.missing_fields(c)
        if tmiss:
            report["缺时效字段"].append({"id": c.get("id"), "字段": tmiss})
        if c.get("被更新"):
            report["已被更新"].append({"id": c.get("id"), "新卡": c.get("被更新")})
        elif c.get("事后资料") != "是":
            st_ = timeliness.stale(c, cutoff)
            if st_:
                report["过时数据"].append({"id": c.get("id"), "数据期": st_.get("数据期止"), "发布频率": st_.get("发布频率"),
                                        "按发生时间": st_.get("按发生时间"), "理由": st_.get("理由")})
            if timeliness.higher_freq_hint(c):
                report["疑似有更高频率"].append(c.get("id"))
        if backtest and c.get("事后资料") != "是" and after(c.get("发布日期"), cutoff):
            c["事后资料"] = "是"
            c["备注"] = (c.get("备注") or "") + ";程序校验:发布日期晚于截止日,改标事后资料"
            report["改标事后资料"].append(c.get("id"))
        # v3 L4.9:摘要卡只能标低、备注写明、不计入达标(grid._status);没写"原文核对"的旧卡按备注推断
        if c.get("原文核对") in (None, ""):
            report["缺原文核对"] += 1
        if is_summary(c):
            report["摘要卡"].append(c.get("id"))
            if c.get("可信度初评") != "低":
                c["原文核对"] = c.get("原文核对") or "否"
                c["可信度初评"] = "低"
                c["备注"] = ";".join(x for x in (c.get("备注"), "程序校验:摘要卡(没打开原文),可信度初评改为低") if x)
                report["摘要卡改低"].append(c.get("id"))
        for _, face in split_cells(c.get("格子")):
            if face not in faces and not face.startswith(tuple(fw["层次"])):
                report["面不在六个面里"].append({"id": c.get("id"), "面": face})
    report["疑似重复写卡"] = duplicate_facts(cards)
    if backtest:
        report["截止后才出现的名称"] = post_cutoff_names(cards, cutoff)
    return cards, report


def merge(run_dir, registry):
    cards, bad = load_all(run_dir)
    # 完全相同的 id 只保留第一张;重复会出现在报告里
    seen, merged = set(), []
    for c in cards:
        if c.get("id") in seen:
            continue
        seen.add(c.get("id"))
        merged.append(c)
    merged, report = validate(merged, registry)
    report["坏行"] = bad
    report["卡数"] = len(merged)
    report["事后资料数"] = sum(c.get("事后资料") == "是" for c in merged)
    report["摘要卡数"] = len(report["摘要卡"])
    first = set(framework()["一手来源类型"])
    pre = [c for c in merged if c.get("事后资料") != "是"]
    report["一手来源占比(非事后)"] = round(sum(c.get("来源类型") in first for c in pre) / max(len(pre), 1), 3)
    save_json(Path(run_dir) / "cards_all.json", merged)
    save_json(Path(run_dir) / "checks" / "cards_report.json", report)
    return merged, report
