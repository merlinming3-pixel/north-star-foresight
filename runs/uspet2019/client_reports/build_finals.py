"""回测七各版本的最终正文(2026-11-11):版本名、方法与证据说明(标准写法)、常规目录、图占位(node id)。
在仓库根目录运行:python3 runs/uspet2019/client_reports/build_finals.py <中间稿目录>
中间稿:report_zh.md(标准档中文定稿,含 [图 node/…])、report_en_doc.md(英文,CHART-PLACEHOLDER-<key>)、
quick_zh.md / deep_zh.md / custom_zh.md(拼装并经复核的中文稿,CHART-PLACEHOLDER-<key>)、w/captions.json(英文图说)。"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tuiyan import report_method as rm  # noqa: E402
from tuiyan import report_tiers as rt  # noqa: E402

S = Path(sys.argv[1])
OUT = Path(__file__).resolve().parent
KEY = {"spend": "56da5375-8893", "causal": "4f52e8f0-c173", "matrix": "b99a49dd-425d", "sizing": "bf9d4ad2-29e3",
       "buyers": "e6c32cf8-523c", "vet": "2282988d-87ba", "premises": "006bd997-4b2c"}
LIB = "https://claude.ai/artifact/28k1xj8whuxx2TsE1YoVUp"
base = json.loads((OUT / "method_stats_base.json").read_text())
cust = json.loads((OUT / "method_stats_custom.json").read_text())

std = (S / "report_zh.md").read_text()
caps_zh = {m[1]: m[2].strip() for m in re.finditer(r"\[图 node/([\w-]+):(.*)\]", std)}
caps_zh["dfde7a82-ccf7"] = "来源:NAPHIA 2018、2019 年报告,Packaged Facts 2018 年 10 月预测 · 资料编号 R601-005、R601-006、R602-004、R601-001、R601-002、R601-009"
caps_zh["7c49e4c2-55f2"] = "来源:FTC 转引行业数据、ABI、行业媒体与 APPA 调查(分口径)· 资料编号 R213-013、R602-023、R602-020、R212-021、R205-009、R601-002、R210-012"


def keys_to_ids(md):
    return re.sub(r"CHART-PLACEHOLDER-(\w+)\b", lambda m: "CHART-PLACEHOLDER-" + KEY.get(m[1], m[1]), md)


def strip_toc(md):
    return re.sub(r"(?ms)^## (目录|Contents)\n.*?(?=^## )", "", md)


def unnumber(md):
    md = re.sub(r"(?m)^## \d+\.\s*", "## ", md)
    return re.sub(r"(?m)^### \d+\.\d+\s+", "### ", md)


def finish(md, st, name, lang="zh", overview=False, caps=None):
    md = rm.apply(md, st, lang, overview)
    md = rt.number_and_toc(md, lang)[0]
    (OUT / name).write_text(md)
    ids = set(re.findall(r"CHART-PLACEHOLDER-([\w-]+)", md))
    caps = caps or caps_zh
    (OUT / (name + ".captions.json")).write_text(json.dumps({i: caps.get(i, "") for i in ids}, ensure_ascii=False, indent=1))
    print(name, len(md), "字符", len(ids), "张图", "缺图说:", [i for i in ids if not caps.get(i)])


# 标准档(中文):从定稿走一遍 standard 拼装(删内部回测一条、证据库加链接)
std_clean = re.sub(r"\[图 node/([\w-]+):(.*)\]", lambda m: f"CHART-PLACEHOLDER-{m[1]}", std)
std_clean = re.sub(r"(?m)^\d{4}-\d{2}-\d{2} · @.*\n", "", std_clean)
std_clean = re.sub(r"(?m)^- (\*\*)?回测结果.*\n", "", std_clean)
lib = "北极星证据库 · 美国宠物行业 2019H2–2022"
std_clean = std_clean.replace(f"见{lib}", f"见[{lib}]({LIB})", 1).replace("****", "")
finish(std_clean, base, "standard_zh.md")

# 概览
free, _ = rt.build("free", std, LIB)
finish(unnumber(strip_toc(free)), base, "free_zh.md", overview=True)

# 快速、深度、定制:用经复核的中文稿,改版本名与导语
def relabel(md, title_from, title_to, lead_new):
    md = md.replace(title_from, title_to, 1)
    lines = md.split("\n")
    i = next(k for k, l in enumerate(lines) if l.strip() and not l.startswith("#") and not l.startswith("回测样稿"))
    lines[i] = lead_new
    return "\n".join(lines)

quick = relabel(keys_to_ids((S / "quick_zh.md").read_text()), "北极星行业前瞻报告(快速档):", "北极星行业前瞻报告:",
                "本报告给出结论、关键数字、规模测算和监测信号。")
finish(unnumber(strip_toc(quick)), base, "quick_zh.md")
deep = relabel(keys_to_ids((S / "deep_zh.md").read_text()), "北极星行业前瞻报告(深度档):", "北极星行业前瞻报告(深度研究版):",
               "本深度研究版在完整的行业研判之外,增加行业全景、宏观环境、竞争格局、客群分层、技术与监管时间线、风险和战略路线图等专题。")
finish(unnumber(strip_toc(deep)), base, "deep_zh.md")
custom = relabel(keys_to_ids((S / "custom_zh.md").read_text()), "北极星行业前瞻报告(定制版 · 宠物医疗保险):",
                 "北极星行业前瞻报告(定制版 · 宠物医疗保险):",
                 "本定制版在完整的行业研判之外,按你的关注点增加「专题延伸:美国宠物医疗保险」(位于重点形态之后);专题只增不改全行业的结论。")
# 专题里两张新图:放在各自的数据表之后
for title, nid in (("**美国宠物医疗保险保费与投保宠物", "dfde7a82-ccf7"), ("**宠物医疗保险渗透率的国际对比", "7c49e4c2-55f2")):
    i = custom.index(title)
    j = custom.index("\n\n", custom.index("\n|", i) + 1)  # 表格结束处
    while custom[j + 2:j + 3] == "|":
        j = custom.index("\n\n", j + 2)
    custom = custom[:j] + f"\n\nCHART-PLACEHOLDER-{nid}" + custom[j:]
finish(unnumber(strip_toc(custom)), cust, "custom_zh.md")

# 标准档英文
en = (S / "report_en_doc.md").read_text()
caps_en = {KEY[k]: v for k, v in json.loads((S / "w" / "captions.json").read_text()).items()}
en = re.sub(r"(?m)^As of [^\n]*\n\n", "", keys_to_ids(en), count=1)
en = re.sub(r"(?m)^- (\*\*)?Backtest results.*\n", "", en)
finish(unnumber(strip_toc(en)), base, "standard_en.md", "en", caps=caps_en)
