"""把 Claude Docs 导出的报告 Word(.docx)加工成交付版(L11.26、L11.27)。

  python3 -m tuiyan.report_docx 加工 <原始.docx> <交付.docx> [--语言 zh|en] [--另存pdf <路径>]

1. 把文中手写的"目录"段落换成 Word 目录域(TOC,收标题 2–3 级,条目可点击跳转;Word 里右键"更新域"可重算);
2. 目录预先填好页码:用 LibreOffice 把这份文件排版一次,按标题文字找到所在页(与 Word 排版可能差一两页,
   交付前在 Word 里"更新域"即可完全一致);
3. 页脚加"第 X 页 / 共 N 页"(英文 Page X of N),用 PAGE / NUMPAGES 域,随排版自动变化。"""
import copy
import os
import re
import subprocess
import sys
import tempfile

import docx
from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from .report_pdf import analyse, key

TOC_HEADS = ("目录", "Contents")


def _fld(par, instr, cached=""):
    """在段落末尾加一个完整的域:begin / instr / separate / 缓存文字 / end。"""
    def r(child):
        run = OxmlElement("w:r")
        run.append(child)
        par._p.append(run)
        return run
    b = OxmlElement("w:fldChar"); b.set(qn("w:fldCharType"), "begin"); r(b)
    t = OxmlElement("w:instrText"); t.set(qn("xml:space"), "preserve"); t.text = f" {instr} "; r(t)
    s = OxmlElement("w:fldChar"); s.set(qn("w:fldCharType"), "separate"); r(s)
    if cached:
        tt = OxmlElement("w:t"); tt.text = cached; r(tt)
    e = OxmlElement("w:fldChar"); e.set(qn("w:fldCharType"), "end"); r(e)


def _style(doc, name, indent_pt, width_pt, bold):
    try:
        st = doc.styles[name]
    except KeyError:
        st = doc.styles.add_style(name, 1)
    st.base_style = doc.styles["Normal"]
    pf = st.paragraph_format
    pf.left_indent = Pt(indent_pt)
    pf.space_after = Pt(3)
    pf.tab_stops.add_tab_stop(Pt(width_pt), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    st.font.bold = bold
    return st


def headings(doc):
    out = []
    for p in doc.paragraphs:
        m = re.match(r"Heading (\d)", p.style.name)
        if m and int(m[1]) in (2, 3) and p.text.strip() and key(p.text) not in TOC_HEADS:
            out.append((int(m[1]), p))
    return out


def _bookmark(p, name, bid):
    s = OxmlElement("w:bookmarkStart"); s.set(qn("w:id"), str(bid)); s.set(qn("w:name"), name)
    e = OxmlElement("w:bookmarkEnd"); e.set(qn("w:id"), str(bid))
    p._p.insert(1 if p._p.pPr is not None else 0, s)
    p._p.append(e)


def _short(text):
    return re.split(r"[::]", text, 1)[0].strip()


def rebuild(src, dst, pages=None, lang="zh"):
    doc = docx.Document(src)
    body = doc.element.body
    sec = doc.sections[0]
    width = (sec.page_width - sec.left_margin - sec.right_margin) / 12700  # EMU → pt
    # 1. 找到"目录"标题,删掉它后面直到下一个标题之前的手写目录
    paras = doc.paragraphs
    ti = next(i for i, p in enumerate(paras) if p.style.name.startswith("Heading") and key(p.text) in TOC_HEADS)
    j = ti + 1
    while j < len(paras) and not paras[j].style.name.startswith("Heading"):
        j += 1
    for p in paras[ti + 1:j]:
        p._p.getparent().remove(p._p)
    # 2. 目录条目(缓存结果),标题加书签,条目用 \h 超链接
    hs = headings(doc)
    st2 = _style(doc, "TOC 2", 0, width, True)
    st3 = _style(doc, "TOC 3", 18, width, False)
    anchor = doc.paragraphs[ti]
    entries = []
    for n, (lvl, hp) in enumerate(hs):
        bm = f"_Toc{100000 + n}"
        _bookmark(hp, bm, 9000 + n)
        np_ = copy.deepcopy(anchor._p)
        for ch in list(np_):
            np_.remove(ch)
        anchor._p.addnext(np_) if not entries else entries[-1]._p.addnext(np_)
        par = docx.text.paragraph.Paragraph(np_, anchor._parent)
        par.style = st2 if lvl == 2 else st3
        entries.append(par)
        pg = str(pages[n]) if pages and pages[n] else ""
        h = OxmlElement("w:hyperlink"); h.set(qn("w:anchor"), bm); h.set(qn("w:history"), "1")
        for txt in (_short(hp.text), "\t", pg):
            r = OxmlElement("w:r")
            if txt == "\t":
                r.append(OxmlElement("w:tab"))
            else:
                t = OxmlElement("w:t"); t.set(qn("xml:space"), "preserve"); t.text = txt; r.append(t)
            h.append(r)
        par._p.append(h)
    # 把整段条目包进 TOC 域:begin+instr+separate 放进第一条开头,end 放在最后一条末尾
    first, last = entries[0]._p, entries[-1]._p
    runs = []
    for kind, val in (("begin", None), ("instr", 'TOC \\o "2-3" \\h \\z \\u'), ("separate", None)):
        r = OxmlElement("w:r")
        if kind == "instr":
            t = OxmlElement("w:instrText"); t.set(qn("xml:space"), "preserve"); t.text = f" {val} "; r.append(t)
        else:
            c = OxmlElement("w:fldChar"); c.set(qn("w:fldCharType"), kind); r.append(c)
        runs.append(r)
    pos = 1 if first.find(qn("w:pPr")) is not None else 0
    for k, r in enumerate(runs):
        first.insert(pos + k, r)
    r = OxmlElement("w:r"); c = OxmlElement("w:fldChar"); c.set(qn("w:fldCharType"), "end"); r.append(c)
    last.append(r)
    # 3. 页脚页码
    for s in doc.sections:
        f = s.footer
        p = f.paragraphs[0] if f.paragraphs else f.add_paragraph()
        p.text = ""
        p.alignment = 2
        if lang == "zh":
            p.add_run("第 "); _fld(p, "PAGE", "1"); p.add_run(" 页 / 共 "); _fld(p, "NUMPAGES", "1"); p.add_run(" 页")
        else:
            p.add_run("Page "); _fld(p, "PAGE", "1"); p.add_run(" of "); _fld(p, "NUMPAGES", "1")
        for r in p.runs:
            r.font.size = Pt(8)
    doc.save(dst)
    return [(_short(hp.text), lvl) for lvl, hp in hs]


def to_pdf(path, outdir):
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", outdir, path],
                   check=True, capture_output=True, timeout=180)
    return os.path.join(outdir, os.path.splitext(os.path.basename(path))[0] + ".pdf")


def page_of_headings(pdf_path, names):
    """按顺序在 PDF 的大字号行里找每个标题(跳过目录区),返回页码列表(从 1 起)。"""
    pdf, pages, toc, heads, body = analyse(pdf_path)
    out, start = [], 0
    for nm in names:
        k = key(nm)
        hit = next((j for j in range(start, len(heads)) if key(heads[j]["text"]).startswith(k[:12])), None)
        if hit is None:
            out.append(None)
        else:
            out.append(heads[hit]["page"] + 1)
            start = hit + 1
    return out


def build(src, dst, lang="zh", pdf_out=None):
    with tempfile.TemporaryDirectory() as tmp:
        first = os.path.join(tmp, "pass1.docx")
        hs = rebuild(src, first, None, lang)
        pages = page_of_headings(to_pdf(first, tmp), [h for h, _ in hs])
        rebuild(src, dst, pages, lang)
        if pdf_out:
            out = to_pdf(dst, tmp)
            os.replace(out, pdf_out)
    return {"标题": len(hs), "找到页码": sum(1 for p in pages if p), "页码": list(zip([h for h, _ in hs], pages))}


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "加工":
        lang = a[a.index("--语言") + 1] if "--语言" in a else "zh"
        pdf_out = a[a.index("--另存pdf") + 1] if "--另存pdf" in a else None
        import json
        r = build(a[1], a[2], lang, pdf_out)
        print(json.dumps(r, ensure_ascii=False, indent=1))
