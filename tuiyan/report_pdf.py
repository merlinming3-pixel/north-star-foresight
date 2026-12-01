"""把 Claude Docs 导出的报告 PDF 加工成交付版(L11.26:导出版目录带页码)。

  python3 -m tuiyan.report_pdf 取出 <export 结果文件> <原始.pdf>      # export 结果太大时会存成文件,从中取出 PDF
  python3 -m tuiyan.report_pdf 加工 <原始.pdf> <交付.pdf> [--语言 zh|en]

加工做四件事,不改动正文版面和图表:
1. 找到每个章节标题所在页,在目录每一行后补引导点和页码;
2. 目录每一行可点击跳到该页;
3. 导出文件没有书签时补 PDF 书签(章 → 小节),阅读器侧栏可导航;
4. 中文报告把页脚 "Page X of N" 换成 "第 X 页 / 共 N 页"。
标题按字号识别(比正文大),文字先做 NFKC(导出 PDF 里的中文常带康熙部首字形)。"""
import base64
import io
import json
import logging
import re
import sys
import unicodedata
from collections import Counter

import pdfplumber
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import Fit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

logging.getLogger("pdfminer").setLevel(logging.ERROR)
FONT = "NSCJK"
pdfmetrics.registerFont(TTFont(FONT, "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", subfontIndex=0))


def norm(s):
    return unicodedata.normalize("NFKC", s)


def key(s):
    return re.sub(r"[\s　.:::]", "", norm(s))


def lines_of(page, tol=4.5):
    chars = sorted(page.chars, key=lambda c: (round(c["top"]), c["x0"]))
    out = []
    for c in chars:
        if out and abs(c["top"] - out[-1]["top0"]) <= tol:
            out[-1]["cs"].append(c)
        else:
            out.append({"top0": c["top"], "cs": [c]})
    res = []
    for ln in out:
        cs = sorted(ln["cs"], key=lambda c: c["x0"])
        txt, last = "", None
        for c in cs:
            if last is not None and c["x0"] - last > c["size"] * 0.25:
                txt += " "
            txt += c["text"]
            last = c["x1"]
        res.append({"text": norm(txt).strip(), "size": max(c["size"] for c in cs), "x0": cs[0]["x0"],
                    "x1": max(c["x1"] for c in cs), "top": min(c["top"] for c in cs),
                    "bottom": max(c["bottom"] for c in cs)})
    return res


def analyse(path):
    pdf = pdfplumber.open(path)
    pages = [lines_of(p) for p in pdf.pages]
    body = Counter(round(l["size"], 1) for ls in pages for l in ls if len(l["text"]) > 6).most_common(1)[0][0]
    big = lambda l: l["size"] > body * 1.1
    toc, heads, in_toc, seen_toc = [], [], False, False
    for pi, ls in enumerate(pages):
        for l in ls:
            if l["top"] < 30 or l["top"] > pdf.pages[pi].height - 30:  # 页眉页脚
                continue
            if big(l) and key(l["text"]) in ("目录", "Contents"):
                in_toc, seen_toc = True, True
                continue
            if in_toc:
                if big(l):
                    in_toc = False
                elif "Ctrl" not in l["text"] and l["text"]:
                    toc.append(dict(l, page=pi))
                    continue
            if seen_toc and not in_toc and big(l):
                heads.append(dict(l, page=pi))
    return pdf, pages, toc, heads, body


def match(toc, heads):
    """目录每行 → 标题所在页。按出现顺序向后找,避免同名小节错配。"""
    out, start = [], 0
    for t in toc:
        k = key(t["text"])
        hit = None
        for j in range(start, len(heads)):
            hk = key(heads[j]["text"])
            if hk.startswith(k) or (len(k) > 3 and hk.startswith(re.sub(r"^\d+", "", k))):
                hit = j
                break
        if hit is not None:
            start = hit + 1
            out.append((t, heads[hit]["page"]))
        else:
            out.append((t, None))
    return out


def build(src, dst, lang="zh"):
    pdf, pages, toc, heads, body = analyse(src)
    pairs = match(toc, heads)
    miss = [t["text"] for t, p in pairs if p is None]
    reader = PdfReader(src)
    writer = PdfWriter()
    writer.append(reader)
    n = len(reader.pages)
    # 每页的覆盖层
    overlays = {}

    def cv(pi):
        if pi not in overlays:
            w, h = float(reader.pages[pi].mediabox.width), float(reader.pages[pi].mediabox.height)
            buf = io.BytesIO()
            overlays[pi] = (canvas.Canvas(buf, pagesize=(w, h)), buf, h)
        return overlays[pi]

    right = max(l["x1"] for ls in pages for l in ls if len(l["text"]) > 20)
    for t, p in pairs:
        if p is None:
            continue
        c, _, h = cv(t["page"])
        num = str(p + 1)
        fs = min(t["size"], 11)
        y = h - t["bottom"] + 1.5
        nw = pdfmetrics.stringWidth(num, FONT, fs)
        c.setFont(FONT, fs)
        c.setFillGray(0.2)
        c.drawRightString(right, y, num)
        dot_w = pdfmetrics.stringWidth(".", FONT, fs)
        x = t["x1"] + 8
        c.setFillGray(0.55)
        while x < right - nw - 6:
            c.drawString(x, y, ".")
            x += dot_w * 2.2
        writer.add_annotation(t["page"], Link(rect=(t["x0"] - 2, h - t["bottom"] - 3, right + 2, h - t["top"] + 3),
                                              target_page_index=p, fit=Fit.xyz(left=0, top=None, zoom=None)))
    # 页脚
    for pi, pg in enumerate(pdf.pages):
        words = [w for w in pg.extract_words() if w["top"] > pg.height - 40]
        txt = " ".join(norm(w["text"]) for w in words)
        m = re.search(r"Page (\d+) of (\d+)", txt)
        if not m or lang != "zh":
            continue
        ws = [w for w in words if norm(w["text"]) in ("Page", "of", m[1], m[2])]
        x0, x1 = min(w["x0"] for w in ws), max(w["x1"] for w in ws)
        top, bottom = min(w["top"] for w in ws), max(w["bottom"] for w in ws)
        c, _, h = cv(pi)
        c.setFillColorRGB(1, 1, 1)
        c.rect(x0 - 2, h - bottom - 2, x1 - x0 + 4, bottom - top + 4, stroke=0, fill=1)
        c.setFillGray(0.4)
        c.setFont(FONT, bottom - top + 1)
        c.drawRightString(x1, h - bottom + 0.5, f"第 {m[1]} 页 / 共 {m[2]} 页")
    for pi, (c, buf, _) in overlays.items():
        c.save()
        writer.pages[pi].merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])
    # 书签:导出文件通常已按标题自带书签;没有时才补(章为一级,N.M 小节挂在章下)
    parent = None
    for t, p in (pairs if not reader.outline else []):
        if p is None:
            continue
        title = re.sub(r"\s+", " ", t["text"])
        if re.match(r"^\d+\.\d+", key(t["text"])) and parent is not None:
            writer.add_outline_item(title, p, parent=parent)
        else:
            parent = writer.add_outline_item(title, p)
    writer.page_mode = "/UseOutlines"
    with open(dst, "wb") as f:
        writer.write(f)
    return {"页数": n, "目录条目": len(pairs), "找到页码": len(pairs) - len(miss), "没找到": miss,
            "页码": [(t["text"], p + 1 if p is not None else None) for t, p in pairs]}


def extract(result_file, out):
    d = json.load(open(result_file))
    data = d.get("data", d)
    open(out, "wb").write(base64.b64decode(data["bytes_b64"]))
    return {k: v for k, v in data.items() if k in ("name", "pages", "bytes")}


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "取出":
        print(extract(a[1], a[2]))
    elif a[0] == "加工":
        lang = a[a.index("--语言") + 1] if "--语言" in a else "zh"
        r = build(a[1], a[2], lang)
        print(json.dumps(r, ensure_ascii=False, indent=1))
        if r["没找到"]:
            sys.exit(1)
