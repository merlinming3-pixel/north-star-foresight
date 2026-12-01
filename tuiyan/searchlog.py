"""检索词比对:检索员用过的具名词和数字,任务单里没有、其他检索员的截止日前资料里也没提到的,标为检索词嫌疑(回测只标记不阻止)。

只看两类词:
- 具名词:原文首字母大写或全大写的拉丁词(公司、产品、机构、法规编号),以及中文词;
- 数字:带小数或三位以上的数字(不含截止年及以前的年份)。
普通小写词(payment、survey 等)不再标记。比对语料排除检索员自己的卡,
因为"先凭记忆写进检索词、再搜到并收卡"正是要发现的情形。
"""
import json
import re
from pathlib import Path

from .common import load_json, save_json

NAMED = re.compile(r"\b(?:[A-Z][A-Za-z0-9\-/\.]{2,}|[A-Z]{2,}[A-Za-z0-9\-/\.]*)")
NUM = re.compile(r"\d+(?:[.,]\d+)+|\d{3,}")
CJK = re.compile(r"[一-鿿]{2,}")
HANGUL = re.compile(r"[가-힣]{2,}")  # L4.20:韩文词也比对
GENERIC = {"indonesia", "indonesian", "india", "indian", "china", "chinese", "jakarta", "asia", "southeast",
           "sea", "us", "usa", "the", "and", "for", "pdf", "news", "online", "internet", "mobile", "app",
           "market", "report", "survey", "data", "rp", "idr", "usd", "gdp", "ojk", "bi", "bps", "bank", "ministry", "national", "nasional", "states", "united",
           "presidential", "statistics", "bureau", "census", "information", "communication", "communications",
           "transportation", "tourism", "affairs", "payment", "gateway", "browser", "indonesians", "kementerian",
           "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december", "januari", "agustus", "tahun", "sms", "fy2016"}


def _terms(q, cutoff_year):
    q = str(q)
    named = {w.strip(".-/") for w in NAMED.findall(q)}
    named = {w for w in named if w.lower() not in GENERIC and len(w) >= 2}
    nums = set()
    for n in NUM.findall(q):
        if re.fullmatch(r"(19|20)\d\d", n) and int(n) <= cutoff_year:
            continue
        nums.add(n)
    cjk = set(CJK.findall(q)) | set(HANGUL.findall(q))
    return named, nums, cjk


def check(run_dir):
    run = Path(run_dir)
    reg = load_json(run / "registry.json", {})
    cutoff_year = int(str(reg.get("截止日", "2100"))[:4])
    cards = load_json(run / "cards_all.json", [])
    lists_text = json.dumps(load_json(run / "lists.json", {}), ensure_ascii=False).lower()  # L4.20:源清单里的实体不算嫌疑
    flags, summary = [], {}
    for rep in sorted((run / "reports").glob("*.json")):
        prefix = rep.stem
        corpus = " ".join(f"{c.get('事实','')} {c.get('来源名称','')} {c.get('备注','')}"
                          for c in cards if c.get("事后资料") != "是"
                          and not str(c.get("id", "")).startswith(prefix)).lower()
        brief = run / "briefs" / f"{prefix}.md"
        brief_text = brief.read_text(encoding="utf-8").lower() if brief.exists() else ""
        known = lambda w: w.lower() in brief_text or w.lower() in corpus or w.lower() in lists_text
        s = summary.setdefault(prefix, {"检索数": 0, "带嫌疑词的检索": 0, "高嫌疑": 0, "具名词": set(), "数字": set()})
        r = load_json(rep, {})
        # L4.20:检索员写明出处的词——出处是网址或卡片 id 的算"深挖",写"记忆"的算高嫌疑
        src = {str(x.get("词", "")).strip(): str(x.get("出处", "")).strip()
               for x in (r.get("具名词出处") or []) if isinstance(x, dict)}
        s.setdefault("深挖", 0)
        s.setdefault("记忆", 0)
        for q in r.get("检索词", []):
            s["检索数"] += 1
            named, nums, cjk = _terms(q, cutoff_year)
            nn = sorted(w for w in named | cjk if not known(w))
            nu = sorted(n for n in nums if not known(n))
            memo = [w for w in nn + nu if src.get(w, "").startswith("记忆")]
            dug = [w for w in nn + nu if w in src and not src[w].startswith("记忆")]
            nn = [w for w in nn if w not in dug]
            nu = [w for w in nu if w not in dug]
            if dug:
                s["深挖"] += 1
            if memo:
                s["记忆"] += 1
            if nn or nu:
                s["带嫌疑词的检索"] += 1
                s["高嫌疑"] += 1 if nu else 0
                s["具名词"].update(nn)
                s["数字"].update(nu)
                flags.append({"检索员": prefix, "检索词": q, "具名词": nn, "数字": nu,
                              "出处": "记忆" if memo else "未说明",
                              "嫌疑": "高" if (nu or memo) else "一般"})  # 先写具体数字再去搜 = 高嫌疑
    for s in summary.values():
        s["具名词"] = sorted(s["具名词"])
        s["数字"] = sorted(s["数字"])
    out = {"汇总": summary, "明细": flags}
    save_json(run / "checks" / "searchlog_flags.json", out)
    return out
