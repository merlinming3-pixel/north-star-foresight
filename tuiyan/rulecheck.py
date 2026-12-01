"""规则单一出处(L0.10;附录 E 第 11 项):核对 config/framework.json 的配置值与 v3 正文写的值一致。

  python3 -m tuiyan.rulecheck [docs/运行架构v3.md] [config/framework.json]

两类核对:
1. 自动:v3 里凡写成 framework"键"(现 值) 或 "调度.键"(现 值) 的,按键的完整路径取配置值比对(百分数按比例比);
   v3 引了 framework"键" 而配置里没有这个键的也列出。
2. 补充表 EXTRA:v3 写了值、但没用"(现 …)"格式的(如搜索上限之和 72、反方 8 次、六个面、模型分工)。
   每条先确认 v3 原文还在(原文改了就提示更新本表),再比对配置。
有不一致时退出码为 1。改值先改 v3 对应条目,再改配置(L0.12、L0.13)。"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
V3 = ROOT / "docs" / "运行架构v3.md"
FW = ROOT / "config" / "framework.json"

# (规则, v3 原文里必须有的一句(照字面), 配置路径, 期望值;期望值是可调用的就把配置值传进去判断)
EXTRA = [
    ("L14.8", r"每份检索上限之和不超过 72", "调度.搜索上限之和", 72),
    ("L14.8", r"按检索预算 12 次算", "调度.每份检索最多次数", 12),
    ("L10.7", r"截止前反面证据卡(最多 8 次检索)", "调度.各角色每份检索上限.反方", 8),
    ("附录 D.7", r"二阶推演 12 次、反方 8 次、清单检索员 20 次", "调度.二阶推演检索上限", 12),
    ("附录 D.7", r"二阶推演 12 次、反方 8 次、清单检索员 20 次", "调度.各角色每份检索上限.清单", 20),
    ("附录 D.7", r"二阶推演 12 次、反方 8 次、清单检索员 20 次", "调度.各角色每份检索上限.反方", 8),
    ("L3.2", r"六个面:规模与采用、单位经济、主要玩家与格局、制度、用户行为、参照国对应", "六个面",
     ["规模与采用", "单位经济", "主要玩家与格局", "制度", "用户行为", "参照国对应"]),
    ("L3.3", r"必查表 18 格(6 条链条 × 宏观、中观、微观)", "层次", ["宏观", "中观", "微观"]),
    ("L3.3", r"必查表 18 格(6 条链条 × 宏观、中观、微观)", "链条", lambda v: len(v) == 6),
    ("L3.3", r"必查表 18 格(6 条链条 × 宏观、中观、微观)", "链条×层次必查表", lambda v: len(v) == 18),
    ("附录 D.2", r"A 技术与信息、B 商业形态、C 人群行为与需求、D 意识形态与观念、E 制度、外部冲击", "链条",
     ["A技术与信息", "B商业形态", "C人群行为与需求", "D意识形态与观念", "E制度", "外部冲击"]),
    ("L4.5", '一手来源 = framework"一手来源类型"(官方文件、官方统计、公司公告或财报)', "一手来源类型",
     ["官方文件", "官方统计", "公司公告或财报"]),
    ("附录 D.2", r"官方文件 / 官方统计 / 公司公告或财报 / 学术调查 / 研究机构 / 媒体报道 / 计划或预测 / 观念信号", "来源类型",
     ["官方文件", "官方统计", "公司公告或财报", "学术调查", "研究机构", "媒体报道", "计划或预测", "观念信号"]),
    ("L4.6", '学术调查可计为一手来源(framework"非正规业态可计一手")', "非正规业态可计一手", ["学术调查"]),
    ("L9.2", r"回测与灰色区 A、B 两版;运行 A 一版", "调度.正式推演版本",
     {"回测": ["A", "B"], "灰色区": ["A", "B"], "运行": ["A"]}),
    ("L14.11", r"第 1 轮检索用小模型铺面", "调度.模型.检索小", "sonnet"),
    ("L14.11", r"第 2 轮、补查轮、反方补查、定稿后补查、核实任务和更新数据任务用大模型", "调度.模型.检索大", "opus"),
    ("L4.19", r"日 0、周 1、月 2、季 4、半年 7、年 15、多年 36 个月", "时效.发布时滞月",
     {"日": 0, "周": 1, "月": 2, "季": 4, "半年": 7, "年": 15, "多年": 36}),
    ("L4.19", r"发布频率(日 / 周 / 月 / 季 / 半年 / 年 / 多年 / 一次性)", "时效.发布频率",
     ["日", "周", "月", "季", "半年", "年", "多年", "一次性"]),
    ("L14.11", r"二阶推演、推演、反方用大模型", "调度.模型.二阶推演", "opus"),
    ("L14.11", r"二阶推演、推演、反方用大模型", "调度.模型.草稿推演", "opus"),
    ("L14.11", r"二阶推演、推演、反方用大模型", "调度.模型.正式推演", "opus"),
    ("L14.11", r"二阶推演、推演、反方用大模型", "调度.模型.反方", "opus"),
]

# v3 里"键"(现 值):键可带 framework 前缀;值取到第一个右括号
NOW = re.compile(r"(?:framework)?[\"“]([^\"”()()]{1,40})[\"”]\s*[((]现\s*([\d\"“][^))]*)[))]")
REF = re.compile(r"framework\s*[\"“]([^\"”]{1,40})[\"”]")
_MISSING = object()


def get(cfg, path):
    """按完整路径取配置值;键名本身带点或"×"时整段优先。"""
    if path in cfg:
        return cfg[path]
    cur = cfg
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return _MISSING
        cur = cur[part]
    return cur


def parse_value(s):
    s = s.strip()
    m = re.match(r"[\"“]([^\"”]+)[\"”]", s)
    if m:
        return m[1]
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    if m:
        return m[1]
    m = re.match(r"(\d+(?:\.\d+)?)\s*(%)?", s)
    if m:
        v = float(m[1])
        return v / 100 if m[2] else v
    return s


def _same(want, have):
    if callable(want):
        return bool(want(have))
    if isinstance(want, (int, float)) and isinstance(have, (int, float)):
        return abs(float(want) - float(have)) < 1e-9
    return want == have


def check(v3_text=None, fw=None):
    """返回不一致的说明列表;空列表 = 一致。"""
    text = v3_text if v3_text is not None else V3.read_text()
    cfg = fw if fw is not None else json.loads(FW.read_text())
    out, seen = [], set()
    for ln, line in enumerate(text.splitlines(), 1):
        rule = (re.search(r"\*\*(L\d+\.\d+)\*\*", line) or [None, f"第 {ln} 行"])[1]
        for key, val in NOW.findall(line):
            if (key, val) in seen:
                continue
            seen.add((key, val))
            have, want = get(cfg, key), parse_value(val)
            if have is _MISSING:
                out.append(f"{rule}:v3 写 \"{key}\"(现 {val}),framework.json 里没有这个键")
            elif not _same(want, have):
                out.append(f"{rule}:v3 写 \"{key}\"(现 {val}),framework.json 是 {json.dumps(have, ensure_ascii=False)}")
        for key in REF.findall(line):
            if get(cfg, key) is _MISSING and ("ref", key) not in seen:
                seen.add(("ref", key))
                out.append(f"{rule}:v3 引了 framework\"{key}\",framework.json 里没有这个键")
    for rule, phrase, path, want in EXTRA:
        if phrase not in text:
            out.append(f"{rule}:v3 原文\"{phrase}\"没找到(规则改了?请同步更新 tuiyan/rulecheck.py 的 EXTRA)")
            continue
        have = get(cfg, path)
        if have is _MISSING:
            out.append(f"{rule}:framework.json 里没有 \"{path}\"")
        elif not _same(want, have):
            shown = "(条件不满足)" if callable(want) else json.dumps(want, ensure_ascii=False)
            out.append(f"{rule}:v3 定 \"{path}\" = {shown},framework.json 是 {json.dumps(have, ensure_ascii=False)}")
    out += subitem_source_problems(cfg)
    return out


def subitem_source_problems(cfg):
    """L3.3(附录 E 第 56 项):必查表每个子项都在"链条×层次子项出处"里写了来自哪个案例,出处表里没有多余的子项。"""
    table, src = cfg.get("链条×层次必查表", {}), cfg.get("链条×层次子项出处")
    if src is None:
        return ["L3.3:framework.json 缺\"链条×层次子项出处\"(每个子项来自哪个案例)"]
    keys = {f"{k}|{x}" for k, subs in table.items() for x in subs}
    have = {k for k, v in src.items() if k != "说明" and str(v).strip()}
    out = [f"L3.3:必查表子项没写出处:{sorted(keys - have)[:5]}"] if keys - have else []
    if have - keys:
        out.append(f"L3.3:出处表里有必查表没有的子项(子项改名或删了?):{sorted(have - keys)[:5]}")
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    v3 = Path(a[0]).read_text() if a else None
    fw = json.loads(Path(a[1]).read_text()) if len(a) > 1 else None
    bad = check(v3, fw)
    print("\n".join(bad) if bad else "framework.json 与 v3 一致")
    sys.exit(1 if bad else 0)
