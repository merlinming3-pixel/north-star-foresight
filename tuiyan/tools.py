"""工具库(v3 L4.28):各运行在取证阶梯第 ⑥ 级查到的开放接口、镜像、下载页,检索员写进检索报告"可用工具";
程序每轮合并后把它们汇总进跨运行的 config/tool_library.json,下次同国运行的检索说明先列出来。

条目:{"工具": 一句话, "国家": [..], "来源": "运行名/报告名", "截止日": 来源运行的截止日}。
"通用"条目由人工整理、不带时点信息,所有运行都列。回测与灰色区只列来源运行截止日不晚于本次截止日的条目,
避免把截止日以后的公司名、文件名带进检索说明。

  python3 -m tuiyan.tools 汇总 runs/<名>        # 把该运行检索报告里的"可用工具"并入工具库
  python3 -m tuiyan.tools 列 runs/<名>          # 按该运行的地区、参照国、模式列出会进说明的条目
"""
import argparse
import json
from pathlib import Path

from .common import ROOT, after, load_json, save_json

LIBRARY = ROOT / "config" / "tool_library.json"
BACKTEST = ("回测", "灰色区")
MAX_LINES = 25


def load(path=None):
    return load_json(path or LIBRARY, {"说明": "", "通用": [], "条目": []}) or {"通用": [], "条目": []}


def _countries(reg):
    refs = reg.get("参照国") or []
    refs = [refs] if isinstance(refs, str) else list(refs)
    return [x for x in [reg.get("地区")] + refs if x]


def _texts(v):
    if isinstance(v, str):
        return [v] if v.strip() else []
    if isinstance(v, dict):
        return [json.dumps(v, ensure_ascii=False)]
    if isinstance(v, list):
        return [t for x in v for t in _texts(x)]
    return []


def collect(run_dir, path=None):
    """把运行目录 reports/*.json 里的"可用工具"并入工具库(按文字去重)。返回新增条数。"""
    run = Path(run_dir)
    reg = load_json(run / "registry.json", {}) or {}
    lib = load(path)
    have = {e.get("工具") for e in lib.get("条目", [])} | {e.get("工具") for e in lib.get("通用", [])}
    added = 0
    for rep in sorted((run / "reports").glob("*.json")) if (run / "reports").exists() else []:
        r = load_json(rep, {})
        if not isinstance(r, dict):
            continue
        for t in _texts(r.get("可用工具")):
            t = t.strip()
            if t in have:
                continue
            have.add(t)
            lib.setdefault("条目", []).append({"工具": t, "国家": _countries(reg), "来源": f"{run.name}/{rep.stem}",
                                             "截止日": reg.get("截止日")})
            added += 1
    if added:
        save_json(path or LIBRARY, lib)
    return added


def for_registry(reg, path=None, limit=MAX_LINES):
    """给检索说明的工具库摘录(文字)。同国条目优先,最近的运行在前。"""
    lib = load(path)
    cs = set(_countries(reg))
    backtest = reg.get("模式") in BACKTEST
    cutoff = reg.get("截止日")
    lines = [f"- [通用] {e['工具']}" for e in lib.get("通用", [])
             if not e.get("国家") or cs & set(e.get("国家") or [])]
    rows = [e for e in lib.get("条目", []) if cs & set(e.get("国家") or [])
            and not (backtest and (not e.get("截止日") or after(e.get("截止日"), cutoff)))]
    rows.sort(key=lambda e: str(e.get("截止日") or ""), reverse=True)
    lines += [f"- [{'、'.join(e.get('国家') or [])};{e.get('来源')}] {e['工具']}" for e in rows]
    if not lines:
        return "(工具库里还没有本次地区和参照国的条目)"
    lines = [x.replace("{", "(").replace("}", ")") for x in lines]  # 不让工具文字被当成说明占位符
    more = len(lines) - limit
    return "\n".join(lines[:limit]) + (f"\n- ……另有 {more} 条未列出" if more > 0 else "")


def main(argv=None):
    p = argparse.ArgumentParser(prog="tuiyan.tools")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("汇总"); a.add_argument("runs", nargs="+")
    b = sub.add_parser("列"); b.add_argument("run")
    x = p.parse_args(argv)
    if x.cmd == "汇总":
        for r in x.runs:
            print(r, "新增", collect(r))
    else:
        print(for_registry(load_json(Path(x.run) / "registry.json", {})))


if __name__ == "__main__":
    main()
