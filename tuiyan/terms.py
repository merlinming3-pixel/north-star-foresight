"""术语扫描(v3 附录 D;附录 E 第 12、13 项):找非标准叫法和对外文字里的内部用语。词表在 config/term_aliases.json。

  python3 -m tuiyan.terms [路径…]            # 内部:说明模板、程序文字、README 里的旧叫法(默认扫 tuiyan/templates、tuiyan/*.py、viewer/*.py、README.md)
  python3 -m tuiyan.terms --全部 [路径…]     # 连"提示"级(一词多义、机械判断不准)也列出
  python3 -m tuiyan.terms --对外 报告.md…    # 对外:报告正文里的内部用语(名词解释一节不算),report_check 交付据此列提醒

输出"文件:行: 写法 → 标准名(级别)";有"改"级命中(或对外模式有任何命中)时退出码为 1。
JSON 键名和兼容旧数据的程序值不改(附录 D 怎么用第 2 条):写进词条的"例外"或全局"例外"(行里带"旧叫法""旧稿"等标记)。"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONF = ROOT / "config" / "term_aliases.json"
DEFAULT = ["tuiyan/templates", "tuiyan", "viewer", "README.md", "docs/使用说明.md"]
SKIP = {"terms.py"}  # 本程序的文档字符串里列着旧写法


def load(conf=CONF):
    return json.loads(Path(conf).read_text())


def _rules(entries, key):
    out = []
    for e in entries:
        pat = re.compile(e.get("正则") or re.escape(e[key]))
        exc = [re.compile(x) for x in e.get("例外", [])]
        out.append((e, pat, exc))
    return out


def _files(paths):
    seen = []
    for p in paths:
        p = Path(p) if Path(p).is_absolute() else ROOT / p
        if p.is_dir():
            fs = sorted(x for x in p.iterdir() if x.suffix in (".md", ".py", ".json", ".html") and x.is_file())
        else:
            fs = [p]
        for f in fs:
            if f.name not in SKIP and f not in seen:
                seen.append(f)
    return seen


def scan_text(text, entries, key="旧", glob_exc=(), external=False):
    """返回 [(行号, 写法, 词条)]。external=True 时跳过"名词解释"一节(那里本来就要列专有名词)。"""
    rules = _rules(entries, key)
    gexc = [re.compile(re.escape(x)) for x in glob_exc]
    hits, in_gloss = [], False
    for i, line in enumerate(text.splitlines(), 1):
        if external and line.startswith("#"):
            in_gloss = "名词解释" in line or "Glossary" in line
        if in_gloss or any(g.search(line) for g in gexc):
            continue
        for e, pat, exc in rules:
            for m in pat.finditer(line):
                if any(x.search(line) for x in exc):
                    break
                hits.append((i, m.group(0), e))
    return hits


def scan(paths=None, external=False, everything=False, conf=CONF):
    """内部模式返回"改"级命中(everything=True 时含"提示"级);对外模式返回全部命中。每项 {文件, 行, 写法, 应为, 级别}。"""
    c = load(conf)
    entries = c["对外"] if external else [e for e in c["内部"] if everything or e.get("级别", "改") == "改"]
    key, std = ("内部", "对外") if external else ("旧", "标准")
    out = []
    for f in _files(paths or DEFAULT):
        try:
            text = f.read_text()
        except (UnicodeDecodeError, OSError):
            continue
        for ln, w, e in scan_text(text, entries, key, c.get("例外", []), external):
            out.append({"文件": str(f.relative_to(ROOT)) if f.is_relative_to(ROOT) else str(f), "行": ln, "写法": w,
                        "应为": e[std], "级别": "对外" if external else e.get("级别", "改")})
    return out


def external_hits(report, conf=CONF):
    """report_check 交付用:报告正文里的内部用语(只提醒,不拦)。"""
    return [f"第 {h['行']} 行:{h['写法']} → {h['应为']}" for h in scan([report], external=True, conf=conf)]


if __name__ == "__main__":
    a = sys.argv[1:]
    ext, allv = "--对外" in a, "--全部" in a
    a = [x for x in a if x not in ("--对外", "--全部")]
    hs = scan(a or None, external=ext, everything=allv)
    for h in hs:
        print(f"{h['文件']}:{h['行']}: {h['写法']} → {h['应为']}({h['级别']})")
    bad = [h for h in hs if h["级别"] in ("改", "对外")]
    print(f"共 {len(hs)} 处" + (f",其中须改 {len(bad)} 处" if not ext else ""), file=sys.stderr)
    sys.exit(1 if bad else 0)
