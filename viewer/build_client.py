"""给客户的单份证据库(L11.29、L11.30):只含一个问题的资料卡片、分类汇总和报告结论,
不含回测打分、封存清单和其他问题;界面用报告里的说法。与内部证据库(index.html)分开发布。

  python3 viewer/build_client.py <运行名> "<页面标题>" [结论文件,默认 deduction_A_report.json]
输出 viewer/client/<运行名>/index.html 与 data/<运行名>.json,再把这个目录发布成一个单独的链接。

其他语言(L11.35):
  python3 viewer/build_client.py <运行名> "<标题>" --导出待译 <语言> <输出.json>   # 列出要翻的文字(固定词除外)
  python3 viewer/build_client.py <运行名> "<标题>" --语言 <语言> --译文 <译文.json>  # 生成 viewer/client/<运行名>_<语言>/
译文.json 是 {中文原文: 译文}。状态、六个面、来源类型等固定词取 config/report_terms.json,保证与界面一致;
"类别|面"这类组合键按"|"拆开分别翻。还有中文没翻的会列出来,不生成。"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_data import ROOT, build, cut  # noqa: E402

HERE = Path(__file__).resolve().parent
CJK = re.compile(r"[\u4e00-\u9fff]")
TERMS = json.loads((HERE.parent / "config" / "report_terms.json").read_text())


def _strings(x, out):
    if isinstance(x, str):
        for part in x.split("|"):
            if CJK.search(part):
                out.add(part)
    elif isinstance(x, dict):
        for k, v in x.items():
            _strings(k, out)
            _strings(v, out)
    elif isinstance(x, list):
        for v in x:
            _strings(v, out)
    return out


def _tr(x, T, miss):
    if isinstance(x, str):
        if not CJK.search(x):
            return x
        parts = []
        for part in x.split("|"):
            if CJK.search(part) and part not in T:
                miss.add(part)
            parts.append(T.get(part, part))
        return "|".join(parts)
    if isinstance(x, dict):
        return {_tr(k, T, miss): _tr(v, T, miss) for k, v in x.items()}
    if isinstance(x, list):
        return [_tr(v, T, miss) for v in x]
    return x


# 英文界面里成败的颜色类名不能带空格,单独换掉
OC_EN = [('.o-成功,.o-部分成功{', '.o-s,.o-ps{'), ('.o-失败{', '.o-f{'), ('.o-先热后冷{', '.o-bc{'), ('.o-不确定{', '.o-u{'),
         ('function oc(o){const k=["部分成功","先热后冷","成功","失败","不确定"].find(x=>String(o||"").startsWith(x))||"不确定";return `<span class="pill o-${k}">',
          'function oc(o){const K=[["Partial success","ps"],["Boom then cool-off","bc"],["Success","s"],["Failure","f"],["Uncertain","u"]];const k=(K.find(x=>String(o||"").startsWith(x[0]))||["","u"])[1];return `<span class="pill o-${k}">'),
         ('<html lang="zh', '<html lang="en'),
         ('.join("、")', '.join(", ")')]


def localize(data, html, lang, tr):
    t = TERMS[lang]
    T = {**tr, **t["固定词"]}
    miss = set()
    data = _tr(data, T, miss)
    for a, b in OC_EN if lang == "en" else []:
        html = html.replace(a, b)
    ui = {**t["固定词"], **t["证据库界面"], **{k: v for k, v in tr.items() if len(k) <= 20}}
    for a in sorted(ui, key=len, reverse=True):
        # 脚本里的属性名(如 s[k].主分)不翻,否则脚本出错
        html = re.sub(r"(?<!\.)" + re.escape(a), lambda m: ui[a], html)
    left = sorted({m for m in re.findall(r"(?<![.\u4e00-\u9fff])[\u4e00-\u9fff][^\"'`<>{}$\n.]*", re.sub(r"/\*.*?\*/", "", html, flags=re.S))})
    return data, html, sorted(miss), left


# L11.30:中文客户证据库里格子状态和面名用对外说法(附录 D:满足 → 达标,制度 → 政策法规,参照国对应 → 参照市场对照);
# 其他语言照 report_terms.json 的固定词翻,不经这一步
ZH_EXTERNAL = {"满足": "达标", "低相关未补": "关系不大未查", "制度": "政策法规", "参照国对应": "参照市场对照"}


# 推演正文里夹带的内部用语(自由文本,按短语替换;L11.30)
ZH_PHRASES = [("内容检查判", "资料核查判"), ("内容检查", "资料核查"), ("观察名单", "值得留意的方向"),
              ("冲击条件形态", "冲击情景下的做法"), ("尝试次数", "检索轮次"), ("反方", "独立质疑"), ("盘子", "行业规模基准")]


def _phrases(x):
    if isinstance(x, str):
        for a, b in ZH_PHRASES:
            x = x.replace(a, b)
        return x
    if isinstance(x, dict):
        return {k: _phrases(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_phrases(v) for v in x]
    return x


def zh_external(data, html):
    data = _phrases(_tr(data, ZH_EXTERNAL, set()))
    for a, b in ZH_EXTERNAL.items():
        html = re.sub(r'(?<=["\-])' + re.escape(a) + r'(?=["{])', b, html)  # 只换字符串字面量与 CSS 类名(如 "满足"、.st-满足{)
    return data, html


def main(run, label, ded="deduction_A_report.json", lang="zh", tr=None, export=None):
    data = build(run, label)
    # 反方补查、二阶推演等新增卡不在合并库里,一并收进来
    have = {c["id"] for c in data["cards"]}
    for f in sorted((ROOT / run / "cards").glob("*.jsonl")):
        for line in f.read_text().splitlines():
            if not line.strip():
                continue
            c = json.loads(line)
            if c.get("id") in have:
                continue
            g = c.get("格子")
            data["cards"].append({"id": c.get("id"), "f": cut(c.get("事实"), 600), "t": cut(c.get("发生时间"), 20),
                                  "d": cut(c.get("发布日期"), 20), "u": c.get("来源") if isinstance(c.get("来源"), str) else "",
                                  "n": cut(c.get("来源名称"), 60), "k": c.get("来源类型"), "post": c.get("事后资料") == "是",
                                  "g": g if isinstance(g, list) else ([g] if isinstance(g, str) else []),
                                  "ch": [], "lv": c.get("层次"), "sub": "", "cf": c.get("可信度初评"), "note": cut(c.get("备注"), 300)})
            have.add(c.get("id"))
    # 只留报告所据版本,改名;去掉回测打分与封存清单
    d = json.loads((ROOT / run / ded).read_text())
    keep = data["vers"].get("A 反方后") or next(iter(data["vers"].values()))
    core = d.get("核心判断")
    keep["core"] = cut(core.get("一句话") if isinstance(core, dict) else core, 600)
    data["vers"] = {"本报告结论": keep}
    data["sealed"], data["scores"], data["hits"] = [], {}, {}
    if export:
        fixed = set(TERMS[lang]["固定词"])
        todo = sorted(_strings(data, set()) - fixed, key=len)
        Path(export).write_text(json.dumps(todo, ensure_ascii=False, indent=0))
        print(export, len(todo), "段待译,", sum(map(len, todo)), "字")
        return
    out = HERE / "client" / (run if lang == "zh" else f"{run}_{lang}")
    html = (HERE / "index.html").read_text()
    subs = [(r"<title>[^<]*</title>", f"<title>北极星证据库</title>"),
            (r"<h1>[^<]*</h1>", "<h1>北极星证据库</h1>"),
            (r'<span class="muted">每次回测[^<]*</span>',
             f'<span class="muted">{label}:本报告引用的全部资料卡片、分类汇总与结论依据;点任一项或结论看对应资料</span>'),
            (r"const RUNS=\[.*?\];", f'const RUNS=[["{run}","{label}"]];'),
            (r"const VIEWS=\[.*?\];", 'const VIEWS=[["forms","结论与依据"],["cover","分类汇总"],["chain","大环境检查"],["cards","资料卡片"]];'),
            (r'v\.includes\("反方后"\)', 'v.includes("本报告")'),
            ("类别 × 面达标", "分类汇总达标"),
            ("证据卡 <b", "资料卡片 <b"),
            ("<h2>形态(", "<h2>商业形态("),
            ("可信度 ${esc(f.cf||", "把握 ${esc(f.cf||"),
            ("依据卡 ${f.cards.leng", "依据资料 ${f.cards.leng"),
            ('${f.br?" · 分支 "+esc(f.br):""}', ""),
            ("<dt>可信度</dt>", "<dt>把握</dt>"),
            ('${f.br?`<dt>分支</dt><dd>${esc(f.br)}</dd>`:""}', ""),
            ("依据卡片(${f.cards.l", "依据资料(${f.cards.l"),
            ('aria-label="搜索证据卡"', 'aria-label="搜索资料卡片"'),
            ('placeholder="搜事实、来源、格子、卡片 id"', 'placeholder="搜事实、来源、分类、资料编号"'),
            ('return {run:m&&RUNS.some(r=>r[0]===m[1])?m[1]:RUNS[0][0], v:m&&m[2]&&VIEWS.some(x=>x[0]===m[2])?m[2]:"cover"};',
             'return {run:m&&RUNS.some(r=>r[0]===m[1])?m[1]:RUNS[0][0], v:m&&m[2]&&VIEWS.some(x=>x[0]===m[2])?m[2]:"forms"};'),
            # L11.30:内部用语换成附录 D"对外报告里的说法";尝试次数、内容检查等过程信息不给客户看
            ("<h2>冲击条件形态(", "<h2>冲击情景下的做法("),
            ("<h2>观察名单(", "<h2>值得留意的方向("),
            ("<h2>可能形态(", "<h2>可能出现的商业形态("),
            ('<th class="cat">类别(', '<th class="cat">细分生意('),
            ("数字是卡片数;点格子看卡", "数字是资料卡片数;点任一项看资料"),
            ('<th class="cat">链条 | 层次</th><th>整格</th><th>子项</th>', '<th class="cat">主线 | 层次</th><th>整体</th><th>细项</th>'),
            (" · 尝试 ${x.a??0}", ""),
            ('<dt>尝试次数</dt><dd class="mono">${x.a??0}</dd>', ""),
            ("${x.chk?`<dt>内容检查</dt><dd>${esc(x.chk)}</dd>`:\"\"}", ""),
            ('${f.src?" · "+esc(f.src):""}', ""),
            ("<dt>预计起量</dt>", "<dt>起量</dt>"),
            ("依赖格子</h2>", "相关项</h2>"),
            ("这个格子没有卡片。", "这一项没有资料卡片。"),
            (" 张卡不在合并库里(如反方新增卡)。", " 张资料卡片不在本库里。"),
            ("这次回测没有保存推演结果。", "没有结论数据。")]
    for a, b in subs:
        regex = a.startswith(("<title", "<h1", "<span", "const ", "v\\."))
        html, n = re.subn(a, b, html, count=1, flags=re.S) if regex else (html.replace(a, b), html.count(a))
        if not n:
            raise SystemExit(f"index.html 里没找到要替换的片段:{a[:40]}")
    if lang == "zh":
        data, html = zh_external(data, html)
    if lang != "zh":
        data, html, miss, left = localize(data, html, lang, json.loads(Path(tr).read_text()) if tr else {})
        html = html.replace(f"{label}:", f"{label}: ")
        if miss or left:
            raise SystemExit(f"还有没翻的:数据 {len(miss)} 段(例:{miss[:5]}),界面 {len(left)} 处(例:{left[:10]})")
    (out / "data").mkdir(parents=True, exist_ok=True)
    (out / "data" / f"{run}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    (out / "index.html").write_text(html)
    print(out, len(data["cards"]), "张卡")


if __name__ == "__main__":
    a = sys.argv[1:]
    kw = {}
    for flag, key, n in [("--导出待译", "export", 2), ("--语言", "lang", 1), ("--译文", "tr", 1)]:
        if flag in a:
            i = a.index(flag)
            vals = a[i + 1:i + 1 + n]
            del a[i:i + 1 + n]
            if key == "export":
                kw["lang"], kw["export"] = vals
            else:
                kw[key] = vals[0]
    main(*a, **kw)
