"""禁读核对(v3 L9.1、L10.1、L8.6、L13.2、L14.10;附录 E 第 61 项):记录子智能体(和总控)实际读了哪些文件,
对照各自的禁读范围找出违规。

读取记录从会话记录(Claude Code 的 JSONL 转录)里取:每个工具调用(Read、Grep、Glob、NotebookRead、Bash)的参数里出现的路径。
- 无人值守(orchestrate run):子进程用 --output-format stream-json 输出,整段记录存 logs/<任务>_<次>.json,程序直接核对;
- 总控模式:子智能体的记录在宿主的会话目录(默认 ~/.claude/projects/,可用环境变量 TUIYAN_TRANSCRIPTS 改),
  程序按"提示里的说明文件路径"找到这个任务的记录再核对;找不到时记"无读取记录",不拦;
- 总控本人(L13.2):`python3 -m tuiyan.readlog 总控 runs/<名> [记录文件…]` 查总控会话在打分前有没有读 eval 目录。

禁读范围:所有子智能体共有的(eval 目录、其他运行目录、别人的说明、仓库代码与文档、dispatch.json,L14.10)
+ 说明文件里"不要读取:"一行列出的各角色另有的禁读(L8.6、L9.1、L10.1),说明里写什么就查什么,规则只有一处出处。

局限:只看得到工具调用的参数,看不到 Bash 里间接展开的路径(如 cat $(ls ...))和子进程读的文件;
宿主不保存子智能体记录时只能退回输出里的独立性检查(L14.18)。

  python3 -m tuiyan.readlog 任务 runs/<名> <任务id> [记录文件…]   # 核对一个任务
  python3 -m tuiyan.readlog 总控 runs/<名> [记录文件…]            # 核对总控会话
"""
import fnmatch
import glob as _glob
import json
import os
import re
import shlex
import sys
from pathlib import Path

from .common import load_json

REPO = Path(__file__).resolve().parent.parent
TOOLS_OK = {str(REPO / "tuiyan" / "fetch.py"), str(REPO / "tuiyan" / "data.py")}  # 派发提示给的工具:执行,不算读
SED_SCRIPT = re.compile(r"^(?:\d*,?\d*)?[sy]([/|#,:]).*\1.*\1[gimpe0-9]*$")  # s/x/y/g、y/abc/xyz/、s|a|b| 等替换脚本
READ_TOOLS = {"Read", "NotebookRead", "Grep", "Glob", "Bash"}
PATHLIKE = re.compile(r"(?:^|[\s'\"=(<>|;&])((?:/|\./|\.\./|~/)?[\w.\-一-鿿*?\[\]]+(?:/[\w.\-一-鿿*?\[\]]*)+"
                      r"|[\w.\-一-鿿*?]+\.(?:jsonl|json|md|txt|py|csv)(?![\w]))")
CMD_SPLIT = re.compile(r"&&|\|\||;|\n")
CD_CMD = re.compile(r"^\s*cd\s+(\S+)\s*$")


def _events(path):
    """逐行读 JSONL 会话记录;也认整份 JSON 数组(stream-json 被包起来时)。"""
    p = Path(path)
    if not p.exists():
        return []
    text = p.read_text(encoding="utf-8", errors="ignore")
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    if not out:
        try:
            x = json.loads(text)
            out = x if isinstance(x, list) else [x]
        except json.JSONDecodeError:
            pass
    return out


def _ts(e):
    """事件时间(epoch 秒);没有或读不出返回 None。"""
    t = e.get("timestamp") if isinstance(e, dict) else None
    if not t:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def tool_calls(path, since=None):
    """会话记录里的工具调用 [(工具名, 参数)];给了 since(epoch 秒)时只看此后的事件——
    补派给同一个子智能体(续写同一份记录)或换人重做时,上一次派发里的读取不再算(上一次已按它判过)。"""
    out = []

    def walk(x):
        if isinstance(x, dict):
            if x.get("type") == "tool_use" and x.get("name"):
                out.append((x["name"], x.get("input") or {}))
                return
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    for e in _events(path):
        ts = _ts(e)
        if since is not None and ts is not None and ts < since:
            continue
        walk(e)
    return out


def _bash_paths(cmd):
    try:
        toks = shlex.split(cmd, posix=True)
    except ValueError:
        toks = cmd.split()
    out = []
    for t in toks:
        if SED_SCRIPT.match(t):  # sed / perl 替换脚本(如 's/  */ /g')不是路径,其中的 * 不能当通配符展开
            continue
        for m in PATHLIKE.finditer(" " + t):
            s = m.group(1)
            if s in TOOLS_OK or s.startswith(("http://", "https://")) or "://" in t:
                continue
            out.append(s)
    return out


def read_paths(calls, cwd):
    """工具调用里读到的路径(绝对路径,去重保序)。"""
    cwd = Path(cwd)
    out = []
    for name, inp in calls:
        if name not in READ_TOOLS:
            continue
        if name in ("Read", "NotebookRead"):
            ps = [inp.get("file_path") or inp.get("notebook_path")]
        elif name in ("Grep", "Glob"):
            # Glob 只列文件名、Grep 按目录搜:只记它给的路径(搜整个运行目录不算读了其中的禁读文件,见模块说明的局限)
            ps = [inp.get("path") or "."]
        else:
            # 按 && ; || 换行分段,跟踪段内的 cd,相对路径按当时所在目录解析(否则 cd 到别处后的 *.jsonl 会被当成运行目录下的文件)
            here = cwd
            for seg in CMD_SPLIT.split(str(inp.get("command") or "")):
                m = CD_CMD.match(seg)
                if m:
                    d = os.path.expanduser(m.group(1).strip("'\""))
                    here = Path(os.path.normpath(d if os.path.isabs(d) else str(here / d)))
                    continue
                for p in _bash_paths(seg):
                    p = os.path.expanduser(str(p))
                    out.append(os.path.normpath(p if os.path.isabs(p) else str(here / p)))
            continue
        for p in ps:
            if not p:
                continue
            p = os.path.expanduser(str(p))
            ap = os.path.normpath(p if os.path.isabs(p) else str(cwd / p))
            out.append(ap)
    return list(dict.fromkeys(out))


def _brief_forbids(brief, run):
    """说明文件"不要读取:"一行里各角色另有的禁读(相对运行目录的文件名模式或目录)。"""
    try:
        text = Path(brief).read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        m = re.search(r"不要读取[::](.+)", line)
        if not m:
            continue
        for part in re.split(r"[;;、,,]", m.group(1)):
            part = part.strip().rstrip("。")
            if not part or " " in part.strip() and not part.endswith("/"):
                continue  # "xx/ 整个目录""briefs/ 下除本说明外"等由共同禁读处理
            if re.search(r"[*?]|\.(json|jsonl|md)$|/$", part):
                out.append(part if os.path.isabs(part) else str(Path(run) / part))
    return out


def forbidden(run, ev, job):
    """这个任务的禁读规则:[(模式, 说明)]。模式是绝对路径的前缀(以 / 结尾)或 fnmatch 模式。"""
    run, ev = Path(run), Path(ev)
    kind, role = job.get("类型"), job.get("角色")
    rules = [(str(REPO / "CLAUDE.md"), "CLAUDE.md(L14.18)"), (str(REPO / "README.md"), "README.md(L14.18)"),
             (str(REPO / "docs") + "/", "docs/(L14.18)")]
    if kind in ("封存", "盲评"):
        rules.append((str(run) + "/", "运行目录(L13.2、L13.7)"))
    if kind == "盲评":
        rules.append((str(ev / "keys") + "/", "keys/(L13.7)"))
    if kind not in ("封存", "基线", "盲评"):
        rules += [(str(ev) + "/", "eval 目录(L13.2)"), (str(run / "dispatch.json"), "dispatch.json(L14.10)"),
                  (str(REPO / "tuiyan") + "/", "仓库代码与模板(L14.10)")]
        own = str(Path(job.get("说明", "")).resolve()) if job.get("说明") else ""
        rules.append((str(run / "briefs") + "/*", "别人的说明(L14.10)", own))
        rules += [(p, f"本角色禁读({Path(p).name})") for p in _brief_forbids(job.get("说明", ""), run)]
    # 其他运行目录(L14.10):同级目录里除本运行与本 eval 以外的
    if run.parent.exists():
        for d in run.parent.iterdir():
            if d.is_dir() and d.resolve() not in (run.resolve(), ev.resolve()):
                rules.append((str(d) + "/", f"其他运行目录 {d.name}(L14.10)"))
    return rules


def _hit(path, rule):
    pat, why = rule[0], rule[1]
    allow = rule[2] if len(rule) > 2 else ""
    if allow and os.path.normpath(path) == os.path.normpath(allow):
        return False
    if any(ch in pat for ch in "*?["):
        # 模式按完整路径比;目录读(Glob/Grep 的目录参数)不算命中具体文件
        return fnmatch.fnmatch(path, pat) or fnmatch.fnmatch(path, pat.rstrip("/") + "/*")
    if pat.endswith("/"):
        return path == pat.rstrip("/") or path.startswith(pat)
    return path == pat


def _expand(p):
    """命令里的通配路径(如 ls briefs/*r3_1*)按实际匹配到的文件核对;匹配不到时按原样核对。"""
    if any(ch in p for ch in "*?["):
        hits = [os.path.normpath(x) for x in _glob.glob(p)]
        if hits:
            return hits
    return [p]


def violations(paths, rules):
    out = []
    for p in (x for p0 in paths for x in _expand(p0)):
        for r in rules:
            if _hit(p, r):
                out.append({"路径": p, "规则": r[1]})
                break
    return out


def transcript_dirs():
    env = os.environ.get("TUIYAN_TRANSCRIPTS")
    return [Path(x) for x in env.split(os.pathsep)] if env else [Path.home() / ".claude" / "projects"]


def _first_user(path, max_lines=20):
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for i, line in enumerate(fh):
                if i >= max_lines:
                    break
                try:
                    e = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(e, dict) and (e.get("type") == "user" or (e.get("message") or {}).get("role") == "user"):
                    return json.dumps(e, ensure_ascii=False)
    except OSError:
        pass
    return ""


def find_transcripts(job, since=None, dirs=None, limit=200):
    """总控模式:在宿主会话目录里找这个任务的记录——派发以后改过、第一条用户消息(即派发提示)含本任务说明文件路径的 JSONL。
    总控自己的会话也含这段提示(在派发工具的参数里),但它的第一条用户消息不是这段提示,不会被认成子智能体的记录。"""
    key = str(job.get("说明") or "")
    if not key or not since:
        return []
    out = []
    for d in dirs or transcript_dirs():
        if not d.exists():
            continue
        fresh = [f for f in d.rglob("*.jsonl") if f.stat().st_mtime >= since][:limit]
        out += [f for f in fresh if key in _first_user(f)]
    return out


def check_job(run, ev, job, transcripts=None):
    """返回 {"记录": [文件], "读取": [路径], "违规": [...]};没有记录时 记录 为空。"""
    files = list(transcripts) if transcripts is not None else []
    from datetime import datetime
    t = job.get("派发时间")
    exact = datetime.fromisoformat(t).timestamp() if t else None
    if transcripts is None:
        if job.get("会话记录"):
            files = [Path(x) for x in job["会话记录"] if Path(x).exists()]
        if not files:
            files = find_transcripts(job, exact - 60 if exact else None)
    calls = [c for f in files for c in tool_calls(f, exact)]
    paths = read_paths(calls, job.get("工作目录") or run)
    return {"记录": [str(f) for f in files], "读取": paths, "违规": violations(paths, forbidden(run, ev, job))}


def read_problems(run, ev, job, transcripts=None):
    """orchestrate._check_returned 调用:有违规返回一条问题(补派时换新的子智能体重做);结果记在 job["读取核对"]。"""
    r = check_job(run, ev, job, transcripts)
    job["读取核对"] = ("无读取记录" if not r["记录"] else
                     ("通过" if not r["违规"] else [f"{v['路径']}({v['规则']})" for v in r["违规"][:10]]))
    if not r["违规"]:
        return []
    return [f"禁读核对:会话记录显示读了禁读文件 {[v['路径'] for v in r['违规'][:5]]}"
            f"({'、'.join(dict.fromkeys(v['规则'] for v in r['违规']))});"
            f"这一份输出作废,从头重做,只读说明允许的文件"]


def controller(run, files):
    """L13.2:总控会话在盲评前读了 eval 目录的(直接用 Read / Grep / cat 等,不经 tuiyan 程序)列出来。"""
    run = Path(run).resolve()
    ev = run.parent / f"{run.name}_eval"
    out = []
    for f in files:
        for name, inp in tool_calls(f):
            if name == "Bash" and re.search(r"python3?\s+(-I\s+)?-m\s+tuiyan\.", str(inp.get("command", ""))):
                continue  # 程序读 eval 目录(打分、匿名化)不算总控本人读
            for p in read_paths([(name, inp)], run):
                if p == str(ev) or p.startswith(str(ev) + "/"):
                    out.append({"记录": str(f), "工具": name, "路径": p})
    return out


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) >= 3 and a[0] == "任务":
        run = Path(a[1]).resolve()
        st = load_json(run / "dispatch.json", {}) or {}
        job = st.get("任务", {}).get(a[2])
        if not job:
            raise SystemExit(f"没有任务 {a[2]}")
        r = check_job(run, run.parent / f"{run.name}_eval", job, [Path(x) for x in a[3:]] or None)
        print(json.dumps(r, ensure_ascii=False, indent=1))
        sys.exit(1 if r["违规"] else 0)
    if len(a) >= 2 and a[0] == "总控":
        run = Path(a[1]).resolve()
        files = [Path(x) for x in a[2:]] or [f for d in transcript_dirs() if d.exists()
                                             for f in d.glob("*/*.jsonl") if str(run) in f.read_text(errors="ignore")[:500_000]]
        r = controller(run, files)
        print(json.dumps({"记录": [str(f) for f in files], "读了 eval 目录": r}, ensure_ascii=False, indent=1))
        sys.exit(1 if r else 0)
    print(__doc__)
    sys.exit(2)


if __name__ == "__main__":
    main()
