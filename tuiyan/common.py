"""共用工具:读写 JSON、配置、日期比较、来源名归一。"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "framework.json"
TEMPLATES = Path(__file__).resolve().parent / "templates"


CHECKLISTS = ROOT / "config" / "checklists"


def checklist(name):
    """核对表:config/checklists/<名>.json 的条目;'自动' 返回 None(由清单检索员按官方行业分类自建)。"""
    if not name or name == "自动":
        return None
    p = CHECKLISTS / f"{name}.json"
    if not p.exists():
        have = sorted(x.stem for x in CHECKLISTS.glob("*.json"))
        raise ValueError(f"没有核对表'{name}';可用的:{have},或写'自动'")
    return json.loads(p.read_text(encoding="utf-8"))["条目"]


def load_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def save_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def load_jsonl(path):
    out, bad = [], []
    for i, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError as e:
            bad.append({"文件": str(path), "行": i, "错误": str(e)})
    return out, bad


def framework():
    return load_json(CONFIG)


_DATE = re.compile(r"(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?")


def date_key(s):
    """把 '2016' '2016-11' '2016-11-08' '2016年11月' 变成可比较的 (年, 月, 日);认不出返回 None。
    只写年或年月时,取该段的最早时刻,用于"是否晚于截止日"的判断。"""
    if s is None:
        return None
    m = _DATE.search(str(s))
    if not m:
        return None
    y, mo, d = m.group(1), m.group(2) or "1", m.group(3) or "1"
    return (int(y), int(mo), int(d))


def after(s, cutoff):
    """s 是否确定晚于截止日。认不出日期时返回 False(交给内容检查与反方判断)。"""
    a, c = date_key(s), date_key(cutoff)
    return bool(a and c and a > c)


def norm_source(name):
    """来源名归一:去括号注记、空白、大小写,用于计算独立来源数。"""
    s = re.sub(r"[（(].*?[)）]", "", str(name or ""))
    return re.sub(r"\s+", "", s).strip().lower()


def split_cells(value):
    """卡片的'格子'字段可能是列表、字符串或用分号连接的字符串,统一拆成 [(类别, 面)]。"""
    if not value:
        return []
    items = [value] if isinstance(value, str) else list(value)
    out = []
    for it in items:
        for part in re.split(r"[;；]", str(it)):
            part = part.strip()
            if "|" not in part:
                continue
            name, face = [x.strip() for x in part.split("|", 1)]
            if name and face:
                out.append((name, face))
    return out


# 摘要卡(v3 L4.9):只看过检索摘要、没打开原文的卡。新卡看"原文核对"字段;旧运行的卡没有这个字段,
# 只有备注里明说"只看了摘要 / 没打开原文"的才认作摘要卡,其余按"是"处理,历史覆盖度不因此塌掉。
_SUMMARY_NOTE = re.compile(r"(只|仅)[^,，。;；]{0,6}(检索|搜索)摘要|(只|仅)(看|见|读)(了|到)?摘要"
                           r"|(未|没|没有|未能)打开原文|未见原文|未开原文")
_OPENED_NOTE = re.compile(r"原文核对了|已打开原文|打开原文核对|全文已打开|读了[^,，。;；]{0,12}原文")


def is_summary(card):
    """是否摘要卡。'原文核对'写了就以它为准;没写的旧卡按备注推断(备注同时说读过原文的不算)。"""
    v = card.get("原文核对")
    if v not in (None, ""):
        return str(v).strip().lower() in ("否", "no", "false", "n")
    note = str(card.get("备注") or "")
    return bool(_SUMMARY_NOTE.search(note)) and not _OPENED_NOTE.search(note)
