"""按版本拼装报告(对外只有深度研究版、定制版标版本名)(L11.23–L11.27,模板 tuiyan/templates/report.md)。

输入是标准版的报告定稿文本(Claude Docs 读出后用 report_check xml2md 转),图写成 [图 node/<id>:说明];
深度研究版的新增专题、定制版的专题延伸由撰稿人另写成 markdown(每节以 "## 节名:结论" 开头)。

  python3 -m tuiyan.report_tiers free  标准版.md 输出.md
  python3 -m tuiyan.report_tiers quick 标准版.md 输出.md --证据库 <链接>
  python3 -m tuiyan.report_tiers deep  标准版.md 输出.md --证据库 <链接> --专题 a.md b.md ... [--名称 "定制专题总名"]
      (深度研究版 + 定制专题:专题稿里以"## 专题延伸…"开头的节插在战略建议之后、监测信号之前,封面标"深度研究版 · 定制专题:<名称>")
  python3 -m tuiyan.report_tiers custom 标准版.md 输出.md --证据库 <链接> --专题 延伸.md --名称 "宠物医疗保险"
  python3 -m tuiyan.report_tiers toc    报告.md 输出.md [--语言 en]   # 只给已有报告加编号和目录

默认给各章编号(前置的阅读说明、名词解释和附录不编号)、小节写成 N.M,并在第一章前插入目录表和按读者的阅读路径。

输出里图换成占位行 CHART-PLACEHOLDER-<node id>,建文档时按 node id 复制原图;另存 <输出>.captions.json。
内部用的"回测结果"一条一律删去;各节里"见标准版「X」"(旧稿写"见标准档「X」")改成本报告内的引用。"""
import json
import re
import sys
from pathlib import Path

STD = ["阅读说明", "执行摘要", "行业现状", "为什么是现在", "未来三五年怎么变", "未来形态全景", "规模测算", "重点形态", "情景分析",
       "远景", "对各类玩家的启示", "监测信号", "方法与证据说明", "附录"]
OPTIONAL = {"未来三五年怎么变", "远景"}  # L11.4;远景:登记要求时间窗以后单列一章(第三份正式报告);老报告没有也能拼
# 深度研究版:新增专题插在哪一节之后(按节名开头匹配)
DEEP_AFTER = [("行业定义", "执行摘要"), ("宏观环境", "行业现状"), ("竞争格局", "重点形态"), ("客群分层", "竞争格局"),
              ("技术与监管", "客群分层"), ("风险", "情景分析"), ("战略建议", "对各类玩家的启示")]
PAID_TOC = """## 深度研究版与定制版

需要更进一步时,北极星提供两种延伸研究:

| 内容 | 深度研究版 | 定制版 |
| --- | --- | --- |
| 每种商业形态窗口末值多少钱、怎么算的 | ✓ | ✓ |
| 驱动机制、重点商业形态的成败条件、起量年份与领先信号 | ✓ | ✓ |
| 基准与冲击情景、对品牌 / 渠道 / 服务商 / 投资者的启示 | ✓ | ✓ |
| 监测指标的现值与改判阈值 | ✓ | ✓ |
| 产业链全景、宏观环境、竞争格局、客群分层、技术与监管时间线、风险登记、战略路线图 | ✓ | 可选 |
| 按你的关注点深挖某个细分类目或某家公司(含针对性补充研究) | | ✓ |
| 全部资料卡片原文链接,可按编号查证 | ✓ | ✓ |
"""


def split(text):
    parts = re.split(r"(?m)^(?=## )", text)
    return parts[0], {re.split(r"[::(]", p.split("\n", 1)[0][3:])[0].strip(): p for p in parts[1:]}


def pick(secs, prefix):
    return next(v for k, v in secs.items() if k.startswith(prefix))


def tidy(t):
    t = t.replace("****", "")
    t = re.sub(r"(?m)^图表数据[::][ \t]*(.+?)[ \t]*$", r"**\1**", t)  # 不吞行尾换行:表题与表格之间须留空行,否则表格不成表
    t = re.sub(r"见标准[档版]「([^」]+)」(一节)?", r"见「\1」一节", t)
    t = re.sub(r"(见|参见)标准[档版]", r"\1本报告", t).replace("标准档", "本报告")  # 旧稿写"标准档"
    return t.rstrip() + "\n\n"


def build(kind, std_md, lib="", extras=(), name=""):
    caps = {}

    def ph(m):
        caps[m[1]] = m[2].strip()
        return f"CHART-PLACEHOLDER-{m[1]}"

    conv = lambda t: re.sub(r"\[图 (?:node/)?([\w-]+)[::](.*)\]", ph, t)  # 也认 [图 c01:…](charts_spec 图号);分稿同样转换
    text = conv(std_md).replace("****", "")
    # 报告定稿已带目录和章节编号时先去掉(拼好后统一重新编号)
    text = re.sub(r"(?ms)^## (?:目录|Contents)\s*\n.*?(?=^## )", "", text)
    text = re.sub(r"(?m)^## \d+[.、]\s*", "## ", text)
    text = re.sub(r"(?m)^### \d+\.\d+\s*", "### ", text)
    head, s = split(text)
    lost = [n for n in STD if n not in OPTIONAL and not any(k.startswith(n) for k in s)]
    if lost:
        raise SystemExit(f"标准版缺这些章(按章名开头匹配):{lost}")
    head = re.sub(r"(?m)^\d{4}-\d{2}-\d{2} · @.*\n", "", head)
    s["附录"] = re.sub(r"(?m)^- (\*\*)?回测结果.*\n", "", pick(s, "附录"))
    m = re.search(r"见(北极星证据库[^。;\n]*?)(。|;|\n)", s["附录"])
    if lib and m:
        s["附录"] = s["附录"].replace(m[1], f"[{m[1]}]({lib})", 1)
    sec = lambda n: pick(s, n)
    # 版本名只在深度研究版、定制版的标题里出现(其余版本对外不标版本名)
    label = {"deep": f"深度研究版 · 定制专题:{name}" if name else "深度研究版", "custom": f"定制版 · {name}"}.get(kind)
    title = re.sub(r"^# 北极星行业前瞻报告[::]", f"# 北极星行业前瞻报告({label}):", head) if label else head
    if kind == "free":
        title += ("本报告回答「会出现哪些新的商业形态、各有多大、把握多大」;各商业形态值多少钱、为什么会出现、何时起量、"
                  "对你意味着什么、该盯哪些信号,见北极星深度研究版与定制版(文末有内容对照)。\n\n")
        # 免费版不给金额(粗体小标题写成 **读出了什么**:…)
        pano = re.sub(r"(?m)^((?:\*\*)?读出了什么(?:\*\*)?[::].*)$", lambda x: re.sub(r"[((]约 [\d.]+ 亿[))]", "", x[1])
                      .replace("各生意的金额怎么算,见下一节的规模测算", "各商业形态的金额测算见深度研究版")
                      .replace("各商业形态的金额怎么算,见下一节的规模测算", "各商业形态的金额测算见深度研究版"), sec("未来形态全景"))
        method = re.split(r"\*\*没查清的关键问题|没查清的关键问题", sec("方法与证据说明"))[0].rstrip()
        method += "\n\n没查清的关键问题和可能的偏差,深度研究版逐条列出。\n\n"
        gloss = "## 名词解释\n" + s["附录"].split("名词解释", 1)[1].split("\n", 1)[1]
        out = title + sec("阅读说明") + sec("执行摘要") + sec("行业现状") + pano + method + PAID_TOC + "\n" + gloss
    elif kind == "quick":
        title += "本报告给出结论、关键数字、规模测算和监测信号。\n\n"
        out = title + "".join(sec(n) for n in ("阅读说明", "执行摘要", "行业现状", "未来三五年怎么变", "未来形态全景", "规模测算",
                                               "监测信号", "方法与证据说明") if any(k.startswith(n) for k in s)) + s["附录"]
    elif kind == "deep":
        add = {}
        for f in extras:
            add.update(split(conv(Path(f).read_text()))[1])
        title += "本深度研究版在完整的行业研判之外,增加行业全景、宏观环境、竞争格局、客群分层、技术与监管时间线、风险和战略路线图等专题。\n\n"
        names = [n for n in STD[:-1] if any(k.startswith(n) for k in s)] + ["附录"]  # 老报告没有"未来三五年怎么变"也能拼
        order = [sec(n) for n in names[:-1]] + [s["附录"]]
        for new, after in DEEP_AFTER:
            hit = [k for k in add if k.startswith(new)]
            if not hit:
                continue
            i = next(j for j, n in enumerate(names) if n.startswith(after)) + 1
            names.insert(i, hit[0])
            order.insert(i, tidy(add[hit[0]]))
        # 深度研究版 + 定制专题(2026-11-12):名字以"专题延伸"开头的稿子按给定顺序插在行业层面分析之后
        # (战略建议之后、监测信号之前;没有战略建议就放在重点形态之后),专题可引用前面的竞争、监管等章
        ext = [k for k in add if k.startswith("专题延伸")]
        if ext:
            anchor = "战略建议" if any(n.startswith("战略建议") for n in names) else "重点形态"
            i = next(j for j, n in enumerate(names) if n.startswith(anchor)) + 1
            for k in reversed(ext):
                names.insert(i, k)
                order.insert(i, tidy(add[k]))
            title += f"另按委托方关注点增加 {len(ext)} 个定制专题(位于行业层面分析之后、监测信号之前);专题与全行业结论按同一套规则研判并逐条对齐。\n\n"
        out = title + "".join(order)
    else:
        ext = "".join(tidy(conv(Path(f).read_text())) for f in extras)
        title += f"本定制版在完整的行业研判之外,按你的关注点增加「专题延伸:{name}」(位于重点形态之后);专题与全行业结论按同一套规则研判,同一形态用同一组数字,专题证据与全行业结论冲突时已回头修订全行业结论。\n\n"
        have = [n for n in STD[:-1] if any(k.startswith(n) for k in s)]
        i = have.index("重点形态") + 1
        out = title + "".join(sec(n) for n in have[:i]) + ext + "".join(sec(n) for n in have[i:]) + s["附录"]
    return out, caps



# ---- 目录与章节编号(2026-11-11 用户要求:长报告要能从目录快速定位) ----
FRONT = {"阅读说明", "How to read this report", "名词解释", "Glossary"}
APPX = {"附录", "Appendix"}
PATHS = {
    "zh": [("管理层", ["执行摘要", "未来三五年怎么变", "未来形态全景", "对各类玩家的启示", "战略建议", "专题延伸"]),
           ("投资者", ["执行摘要", "未来三五年怎么变", "规模测算", "竞争格局", "情景分析", "风险", "专题延伸"]),
           ("业务团队", ["重点形态", "客群分层", "监测信号", "战略建议", "专题延伸"])],
    "en": [("Executives", ["Executive summary", "The landscape", "Implications", "Strategy"]),
           ("Investors", ["Executive summary", "Sizing", "Competitive", "Scenarios", "Risk"]),
           ("Operating teams", ["Key business models", "Customer", "Signals to monitor", "Strategy"])],
}


def _sep(t):
    m = re.match(r"(.+?)[::]\s*(.*)$", t)
    return (m[1].strip(), m[2].strip()) if m else (t.strip(), "")


def number_and_toc(md, lang="zh"):
    """给 ## / ### 编号(前置的阅读说明、名词解释和附录不编号),在第一个 ## 前插入目录。
    返回 (新文本, [(旧标题行, 新标题行)])。已编号的不重复编号。"""
    lines, renames, toc, n, sub = md.split("\n"), [], [], 0, 0
    cur = None
    for i, l in enumerate(lines):
        if l.startswith("## ") and not re.match(r"## (\d+\.|目录|Contents)", l):
            name, concl = _sep(l[3:])
            base = re.split(r"[((]", name)[0].strip()
            if base in FRONT or base in APPX:
                cur = None
                toc.append(["", name, concl, []])
                continue
            n += 1
            sub = 0
            new = f"## {n}. {l[3:]}"
            renames.append((l[3:], new[3:]))
            lines[i] = new
            cur = [str(n), name, concl, []]
            toc.append(cur)
        elif l.startswith("### ") and cur is not None:
            sub += 1
            body = re.sub(r"^\d+[.、]\s*", "", l[4:])
            new = f"### {cur[0]}.{sub} {body}"
            renames.append((l[4:], new[4:]))
            lines[i] = new
            cur[3].append(f"{cur[0]}.{sub} " + re.split(r"[::—]| — ", body)[0].strip())
    zh = lang == "zh"
    sp = "\u3000\u3000" if zh else "\u2003\u2003"
    head = ["## 目录" if zh else "## Contents", "",
            ("在线阅读时,按 Ctrl/⌘ + F 搜索章号(如「5.」)可跳到该章;导出的 Word / PDF 版目录带页码。" if zh else
             "Online, press Ctrl/⌘ + F and search a chapter number (e.g. \"5.\") to jump to it; "
             "exported Word / PDF versions carry page numbers."), ""]
    for num, name, concl, subs in toc:
        head += [f"**{num}{chr(0x3000) if zh else '  '}{name}**" if num else f"**{name}**", ""]
        head += [x for sub in subs for x in (sp + sub.replace(" ", "\u3000" if zh else " ", 1), "")]
    names = {t[1]: t[0] for t in toc if t[0]}
    rows = []
    for who, wants in PATHS["zh" if zh else "en"]:
        got = [f"{v} {k}" for w in wants for k, v in names.items() if k.startswith(w)]
        got = list(dict.fromkeys(got))
        if got:
            rows.append(f"- **{who}**:" + "、".join(got) if zh else f"- **{who}**: " + ", ".join(got))
    if rows and len(names) >= 8:  # 短报告不附阅读路径
        head += ["", "**按读者的阅读路径**" if zh else "**Reading paths**", ""] + rows
    first = next(i for i, l in enumerate(lines) if l.startswith("## "))
    out = "\n".join(lines[:first] + head + [""] + lines[first:])
    return out, renames, "\n".join(head)


if __name__ == "__main__":
    a = sys.argv[1:]
    kind, src, dst = a[:3]
    if kind == "toc":
        lang = a[a.index("--语言") + 1] if "--语言" in a else "zh"
        Path(dst).write_text(number_and_toc(Path(src).read_text(), lang)[0])
        print(dst)
        sys.exit(0)
    opt = lambda k: a[a.index(k) + 1] if k in a else ""
    extras = []
    if "--专题" in a:
        for x in a[a.index("--专题") + 1:]:
            if x.startswith("--"):
                break
            extras.append(x)
    out, caps = build(kind, Path(src).read_text(), opt("--证据库"), extras, opt("--名称"))
    if "--不加目录" not in a:
        out = number_and_toc(out, opt("--语言") or "zh")[0]
    Path(dst).write_text(out)
    Path(dst + ".captions.json").write_text(json.dumps(caps, ensure_ascii=False, indent=1))
    print(dst, len(out), "字符", out.count("\n## "), "节", len(re.findall("CHART-PLACEHOLDER", out)), "张图")
