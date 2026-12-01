"""取数工具:从开源数据聚合平台 DBnomics(db.nomics.world,免密钥)取官方统计序列。

  python3 -I <仓库>/tuiyan/data.py 搜 "korea retail" [--来源 OECD,IMF,WB] [--条数 8]
  python3 -I <仓库>/tuiyan/data.py 列 OECD/某数据集 "korea retail" [--条数 10]
  python3 -I <仓库>/tuiyan/data.py 取 OECD/某数据集/某序列 [--截止日 2019-06-30]
  python3 -I <仓库>/tuiyan/data.py 取 FRED/UNRATE [--截止日 2026-11-13]     # 美国数据第二来源(免密钥)

搜:找含这些词的数据集(带匹配的序列数),并列出前 3 个数据集里最匹配的序列;
列:在一个数据集里按词找序列;
取:取一个序列的观测值。给了截止日时,只保留"截止日以前按常规发布时滞已经公布"的期数
   (年度数据期末 + 12 个月、季度 + 3 个月、月度 + 2 个月、更高频 + 7 天),其余丢弃。

收录 90 多家来源:IMF、世界银行、OECD、国际清算银行、联合国、各国统计局与央行(中国国家统计局、日本统计局、
日本央行、印尼央行、巴西央行、印度统计部等)。没有收录的国家用取原文工具查本国官网或替代来源。
数据是平台上的当前版本,可能含截止日以后的修订;写卡时照工具给的"写卡建议"填。
检索词用英文 + 国家名。常用数据集:OECD/MEI(零售、物价、消费者信心等月度指标)、IMF/IFS、WB/WDI(年度发展指标)、
BIS(信贷、汇率)、各国统计局与央行;不知道用哪个就先"搜"再"列"。
"""
import argparse
import calendar
import json
import sys
from datetime import date, timedelta

import requests

API = "https://api.db.nomics.world/v22"
UA = "tuiyan-research-data/1.0 (python-requests; public statistics for research)"
LAG_MONTHS = {"annual": 12, "semi-annual": 4, "quarterly": 3, "bi-monthly": 2, "monthly": 2}


def _get(path, **params):
    last = None
    for _ in range(3):
        try:
            r = requests.get(f"{API}/{path}", params=params, timeout=60, headers={"User-Agent": UA})
            d = r.json()
            if r.status_code >= 400:
                raise RuntimeError(d.get("message") or r.status_code)
            return d
        except (requests.RequestException, ValueError) as e:
            last = e
    raise RuntimeError(f"DBnomics 连不上:{last}")


# 双边贸易明细(按 HS 品目)数据集序列极多,检索词一宽就把其他结果淹没;默认排除,要用时 --来源 CEPII
NOISY = {"CEPII"}


def search(q, n=8, per=5, providers=None):
    docs = _get("search", q=q, limit=60)["results"]["docs"]
    keep = {x.strip().upper() for x in providers} if providers else None
    docs = [d for d in docs if (d["provider_code"].upper() in keep if keep else d["provider_code"] not in NOISY)][:n]
    out = [{"数据集": f"{d['provider_code']}/{d['code']}", "名称": d.get("name", "")[:160],
            "来源": d.get("provider_name", ""), "匹配序列数": d.get("nb_matching_series")} for d in docs]
    for d in out[:3]:
        try:
            d["最匹配的序列"] = list_series(d["数据集"], q, per)["序列"]
        except RuntimeError as e:
            d["最匹配的序列"] = str(e)
    return {"检索词": q, "数据集": out}


def list_series(dataset, q="", n=10):
    d = _get(f"series/{dataset}", q=q, limit=n, observations=0)
    s = d["series"]
    return {"数据集": dataset, "名称": (d.get("dataset") or {}).get("name", ""), "匹配数": s.get("num_found"),
            "序列": [{"序列": f"{dataset}/{x['series_code']}", "名称": x.get("series_name", "")[:200],
                     "频率": x.get("@frequency")} for x in s["docs"]]}


def _add_months(d, m):
    y, mo = divmod(d.month - 1 + m, 12)
    y, mo = d.year + y, mo + 1
    return date(y, mo, min(d.day, calendar.monthrange(y, mo)[1]))


def _period_end(start, freq):
    s = date.fromisoformat(start[:10])
    step = {"annual": 12, "semi-annual": 6, "quarterly": 3, "bi-monthly": 2, "monthly": 1}.get(freq)
    if step:
        return _add_months(s, step) - timedelta(days=1)
    return s + timedelta(days=6 if freq == "weekly" else 0)


def published_by(start, freq):
    """按常规发布时滞估计这一期最晚何时已公布。"""
    end = _period_end(start, freq)
    lag = LAG_MONTHS.get(freq)
    return _add_months(end, lag) if lag else end + timedelta(days=7)


FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv"


def _fred(code, cutoff=None):
    """L4.27(附录 E 第 55 项):DBnomics 的美国序列常落后(如 BLS 只到 2024–2025 年初),改从 FRED 公开 CSV(免密钥)取。
    频率按相邻日期间隔判断,截止日规则与 DBnomics 相同。"""
    try:  # FRED 拒绝自定义请求头,用 requests 默认标识(如实的程序标识,不是伪装浏览器)
        r = requests.get(FRED, params={"id": code}, timeout=60)
    except requests.RequestException as e:
        raise RuntimeError(f"FRED 连不上:{e.__class__.__name__}")
    if r.status_code >= 400 or "," not in r.text:
        raise RuntimeError(f"FRED 取不到 {code}({r.status_code})")
    rows = [ln.split(",") for ln in r.text.strip().splitlines()[1:]]
    rows = [(d, v) for d, v in rows if v not in (".", "")]
    if len(rows) >= 2:
        gap = (date.fromisoformat(rows[-1][0]) - date.fromisoformat(rows[-2][0])).days
        freq = "annual" if gap > 300 else "quarterly" if gap > 80 else "monthly" if gap > 25 else "daily"
    else:
        freq = "monthly"
    cut = date.fromisoformat(cutoff) if cutoff else None
    obs, dropped, last_pub = [], 0, None
    for d, v in rows:
        pub = published_by(d, freq)
        if cut and pub > cut:
            dropped += 1
            continue
        obs.append([d, float(v)])
        last_pub = pub
    url = f"https://fred.stlouisfed.org/series/{code}"
    return {"序列": f"FRED/{code}", "名称": code, "数据集": "FRED(圣路易斯联储经济数据库)", "来源机构": "FRED(原始发布机构见序列页)",
            "频率": freq, "观测值": obs, "截止日": cutoff, "丢弃的期数(截止日时尚未公布)": dropped, "网址": url,
            "写卡建议": {"来源": url, "来源名称": "FRED(转载原始官方统计,如 BLS、BEA、普查局)", "来源类型": "官方统计",
                       "发布日期": f"约 {last_pub}(按常规发布时滞估计)" if last_pub else "", "事后资料": "否",
                       "备注": "FRED 当前版本,可能含截止日以后的修订;只用了截止日时已公布的期数"}}


def _stale(out, cutoff):
    """序列最后一期比截止日按发布时滞应有的最新期落后一年以上时提示。"""
    if not cutoff or not out.get("观测值"):
        return out
    try:
        last = date.fromisoformat(str(out["观测值"][-1][0])[:10] if len(str(out["观测值"][-1][0])) >= 10
                                  else f"{str(out['观测值'][-1][0])[:4]}-12-31")
    except ValueError:
        return out
    if (date.fromisoformat(cutoff) - last).days > 400 + 30 * LAG_MONTHS.get(out.get("频率", ""), 0):
        out["提示"] = ("序列最后一期离截止日一年以上,可能已停更或平台未更新;美国数据可试 FRED/<序列代码>"
                     "(如 FRED/UNRATE、FRED/PRS85006092),其他国家查本国官网或新闻稿")
    return out


def get_series(series, cutoff=None):
    if series.upper().startswith("FRED/"):
        return _fred(series.split("/", 1)[1], cutoff)
    provider, dataset, code = series.split("/", 2)
    d = _get(f"series/{provider}/{dataset}/{code}", observations=1)
    x = d["series"]["docs"][0]
    freq = x.get("@frequency", "")
    starts = x.get("period_start_day") or x.get("period") or []
    cut = date.fromisoformat(cutoff) if cutoff else None
    obs, dropped, last_pub = [], 0, None
    for p, s, v in zip(x.get("period", []), starts, x.get("value", [])):
        pub = published_by(str(s), freq)
        if cut and pub > cut:
            dropped += 1
            continue
        obs.append([p, v])
        last_pub = pub
    pname = (d.get("provider") or {}).get("name") or provider
    url = f"https://db.nomics.world/{provider}/{dataset}/{code}"
    return {"序列": series, "名称": x.get("series_name", ""), "数据集": (d.get("dataset") or {}).get("name", ""),
            "来源机构": pname, "频率": freq, "观测值": obs, "截止日": cutoff, "丢弃的期数(截止日时尚未公布)": dropped,
            "网址": url,
            "写卡建议": {"来源": url, "来源名称": f"{pname}(经 DBnomics)", "来源类型": "官方统计",
                       "发布日期": f"约 {last_pub}(按常规发布时滞估计)" if last_pub else "",
                       "事后资料": "否", "备注": "平台当前版本,可能含截止日以后的修订;只用了截止日时已公布的期数"}}


def main(argv=None):
    p = argparse.ArgumentParser(prog="tuiyan.data")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("搜"); a.add_argument("词"); a.add_argument("--条数", type=int, default=8)
    a.add_argument("--来源", default="", help="只看这些来源,逗号分隔,如 OECD,IMF,WB,BIS")
    b = sub.add_parser("列"); b.add_argument("数据集"); b.add_argument("词", nargs="?", default="")
    b.add_argument("--条数", type=int, default=10)
    c = sub.add_parser("取"); c.add_argument("序列"); c.add_argument("--截止日")
    c.add_argument("--最近", type=int, default=40, help="只打印最近若干期")
    x = p.parse_args(argv)
    try:
        if x.cmd == "搜":
            out = search(x.词, x.条数, providers=[v for v in x.来源.split(",") if v] or None)
        elif x.cmd == "列":
            out = list_series(x.数据集, x.词, x.条数)
        else:
            out = _stale(get_series(x.序列, x.截止日), x.截止日)
            out["观测值"] = out["观测值"][-x.最近:]
    except (RuntimeError, KeyError, IndexError) as e:
        print(json.dumps({"结果": "失败", "原因": str(e)}, ensure_ascii=False))
        sys.exit(1)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
