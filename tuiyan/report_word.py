"""正式交付版排版(Word):与 report_render(PDF)同一版式——封面 → 目录(带页码)→ 正文(每章另起一页)→ 附录。

  python3 -m tuiyan.report_word <报告.md> <交付.docx> --图 <图目录> [--截至 …] [--语言 zh|en] [--出品 …] [--客户 …]

做法:pandoc 按样式模板把正文转成 Word(章 = 标题 1、小节 = 标题 2,图统一"图 N",公式转 Word 公式),
再用程序加封面(第 1 节,无页眉页脚)、目录域(条目可点击、页码按 LibreOffice 排版预填)、
统一表格(通栏、深蓝表头、浅色分隔线)、正文节页眉(标识 + 报告名)和页脚页码(正文从第 1 页起)。
Word 与 LibreOffice 排版可能差一两页:发出前在 Word 里右键目录"更新域"。"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import docx
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from .report_docx import _bookmark, _fld, to_pdf
from .report_render import BRAND, GOLD, NAVY, TXT, ensure_fonts, find_pages, parse

SANS, SERIF = "Noto Sans CJK SC", "Noto Serif CJK SC"
NAVY_RGB, GOLD_RGB, GREY = RGBColor(0x0E, 0x2A, 0x47), RGBColor(0xC8, 0xA2, 0x4A), RGBColor(0x5B, 0x6B, 0x7C)


def _font(style_or_run, name, size=None, bold=None, color=None):
    f = style_or_run.font
    f.name = name.replace(" CJK SC", "")
    rpr = (style_or_run.element if hasattr(style_or_run, "element") else style_or_run._r).get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts"); rpr.append(rf)
    latin = name.replace(" CJK SC", "")  # 拉丁字母用 Noto Sans / Serif,中文用思源
    for k in ("w:ascii", "w:hAnsi", "w:cs"):
        rf.set(qn(k), latin)
    rf.set(qn("w:eastAsia"), name)
    for k in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):  # 主题字体会盖过指定字体
        if rf.get(qn(k)) is not None:
            del rf.attrib[qn(k)]
    if size: f.size = Pt(size)
    if bold is not None: f.bold = bold
    if color is not None: f.color.rgb = color


def _st(d, name):
    """按样式显示名找(pandoc 模板里标题样式名是大写开头,python-docx 的按名查找会转成小写而找不到)。"""
    for st in d.styles:
        if st.name == name:
            return st
    raise KeyError(name)


def reference(path):
    subprocess.run(["pandoc", "-o", path, "--print-default-data-file", "reference.docx"], check=True)
    d = docx.Document(path)
    for n in ("Normal", "Body Text", "First Paragraph", "Compact"):
        st = _st(d, n)
        _font(st, SANS, 10, color=RGBColor(0x1F, 0x2A, 0x36))
        st.paragraph_format.space_after = Pt(6)
        st.paragraph_format.line_spacing = 1.45
    h1 = _st(d, "Heading 1")
    _font(h1, SERIF, 20, True, NAVY_RGB)
    h1.paragraph_format.page_break_before = True
    h1.paragraph_format.space_before = Pt(0)
    h1.paragraph_format.space_after = Pt(4)
    h2 = _st(d, "Heading 2")
    _font(h2, SERIF, 12.5, True, NAVY_RGB)
    h2.paragraph_format.space_before = Pt(14)
    h2.paragraph_format.space_after = Pt(6)
    h2.paragraph_format.keep_with_next = True
    lead = d.styles.add_style("Chapter Lead", 1)
    lead.base_style = _st(d, "Normal")
    _font(lead, SERIF, 12, True, RGBColor(0x3C, 0x4B, 0x5C))
    lead.paragraph_format.space_after = Pt(14)
    pbdr = OxmlElement("w:pBdr"); b = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", "10"), ("w:space", "6"), ("w:color", GOLD[1:])):
        b.set(qn(k), v)
    pbdr.append(b); lead.element.get_or_add_pPr().append(pbdr)
    for n in ("Image Caption", "Table Caption", "Caption"):
        try:
            _font(_st(d, n), SANS, 8, False, GREY)
            _st(d, n).font.italic = False
        except KeyError:
            pass
    for name, ind, bold in (("TOC 1", 0, True), ("TOC 2", 0.8, False)):
        st = d.styles.add_style(name, 1) if name not in [x.name for x in d.styles] else _st(d, name)
        st.base_style = _st(d, "Normal")
        _font(st, SANS, 11 if bold else 9.5, bold, NAVY_RGB if bold else RGBColor(0x3C, 0x4B, 0x5C))
        st.paragraph_format.left_indent = Cm(ind)
        st.paragraph_format.space_before = Pt(8 if bold else 1)
        st.paragraph_format.space_after = Pt(1)
        st.paragraph_format.tab_stops.add_tab_stop(Cm(17), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    sec = d.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    sec.top_margin, sec.bottom_margin = Cm(2.4), Cm(2)
    d.save(path)


def prep(md, charts, caps, lang):
    main, edition, topic, lead, chaps = parse(md)
    out, n = [], 0
    T = TXT[lang]
    for c in chaps:
        head, body = (c.split("\n", 1) + [""])[:2]
        h = head[3:].strip()
        m = re.match(r"(\d+)\.\s*(.+)$", h)
        no, rest = (m[1], m[2]) if m else (None, h)
        nm = re.match(r"(.+?)[::]\s*(.+)$", rest)
        name, concl = (nm[1], nm[2]) if nm else (rest, "")
        out.append(f"# {no + chr(0x3000) if no else ''}{name}\n")
        if concl:
            out.append(f'::: {{custom-style="Chapter Lead"}}\n{concl}\n:::\n')

        def fig(mm):
            nonlocal n
            n += 1
            return (f"\n![]({Path(charts) / (mm[1] + '.png')}){{width=17cm}}\n\n"
                    f'::: {{custom-style="Image Caption"}}\n**{T["fig"]} {n}**　{(mm[2] or "").strip() or caps.get(mm[1], "")}\n:::\n')
        body = re.sub(r"(?m)^CHART-PLACEHOLDER-([\w-]+)[ \t]*(?:\n(?:图|Figure|Fig\.)\s*[\w.-]*\s*[::]\s*([^\n]*))?$", fig, body)
        body = re.sub(r"(?m)^### ", "## ", body)
        body = re.sub(r"```latex\n(.*?)\n```", lambda x: "$$\n" + x[1] + "\n$$", body, flags=re.S)
        out.append(body)
    return main, edition, topic, lead, "\n".join(out), n


def _shade(cell, hexcolor):
    tcpr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), hexcolor)
    tcpr.append(sh)


def style_tables(d):
    for t in d.tables:
        tbl = t._tbl
        pr = tbl.tblPr
        for tag in ("w:tblW", "w:tblLayout", "w:tblBorders", "w:tblStyle"):
            for e in pr.findall(qn(tag)):
                pr.remove(e)
        w = OxmlElement("w:tblW"); w.set(qn("w:w"), "5000"); w.set(qn("w:type"), "pct"); pr.append(w)
        bd = OxmlElement("w:tblBorders")
        for side in ("top", "bottom", "insideH"):
            e = OxmlElement(f"w:{side}")
            for k, v in (("w:val", "single"), ("w:sz", "4"), ("w:color", "D5DCE4")):
                e.set(qn(k), v)
            bd.append(e)
        pr.append(bd)
        for ri, row in enumerate(t.rows):
            for cell in row.cells:
                if ri == 0:
                    _shade(cell, NAVY[1:])
                elif ri % 2 == 0:
                    _shade(cell, "F4F6F9")
                for p in cell.paragraphs:
                    p.paragraph_format.space_after = Pt(2)
                    p.paragraph_format.line_spacing = 1.2
                    for r in p.runs:
                        _font(r, SANS, 8.5, True if ri == 0 else None, RGBColor(255, 255, 255) if ri == 0 else None)
        # 列宽按内容长短分配(pandoc 默认平均分),总宽 17cm
        ncol = len(t.columns)
        lens = [max([4] + [min(len(c.text), 60) for c in col.cells]) for col in t.columns]
        lens = [max(4, min(x, 40)) for x in lens]
        total = 9638
        ws = [int(total * x / sum(lens)) for x in lens]
        grid = tbl.find(qn("w:tblGrid"))
        if grid is not None:
            for gc, wv in zip(grid.findall(qn("w:gridCol")), ws):
                gc.set(qn("w:w"), str(wv))
        for row in t.rows:
            for ci, cell in enumerate(row.cells[:ncol]):
                tcpr = cell._tc.get_or_add_tcPr()
                for e in tcpr.findall(qn("w:tcW")):
                    tcpr.remove(e)
                tw = OxmlElement("w:tcW"); tw.set(qn("w:w"), str(ws[ci])); tw.set(qn("w:type"), "dxa"); tcpr.insert(0, tw)
        # 表头重复
        trpr = t.rows[0]._tr.get_or_add_trPr()
        th = OxmlElement("w:tblHeader"); th.set(qn("w:val"), "true"); trpr.append(th)


def _para_before(anchor, text="", style=None):
    p = anchor.insert_paragraph_before(text)
    if style:
        p.style = style
    return p


def build_cover_toc(d, main, edition, topic, lead, meta, lang, maker, entries, pages):
    T = TXT[lang]
    first = d.paragraphs[0]
    # 封面
    p = _para_before(first); p.add_run().add_picture(str(BRAND / ("logo_zh.png" if lang == "zh" else "logo_en.png")), width=Cm(6.5))
    p.paragraph_format.space_after = Pt(60)
    band = first.insert_paragraph_before()  # 占位,下面换成表格
    tbl = d.add_table(rows=1, cols=1)
    c = tbl.rows[0].cells[0]
    _shade(c, NAVY[1:])
    c.paragraphs[0].text = ""
    for txt, size, color, font, bold, after in (
            ("INDUSTRY FORESIGHT REPORT", 9, GOLD_RGB, SANS, True, 6), (main, 26, RGBColor(255, 255, 255), SERIF, True, 4),
            (topic, 14, RGBColor(0xE6, 0xEC, 0xF2), SERIF, False, 10)) + (((edition, 11, GOLD_RGB, SANS, True, 4),) if edition else ()):
        q = c.add_paragraph() if c.paragraphs[0].text or c.paragraphs[0].runs else c.paragraphs[0]
        r = q.add_run(txt); _font(r, font, size, bold, color)
        q.paragraph_format.space_after = Pt(after)
        q.paragraph_format.left_indent = Cm(0.8)
    c.paragraphs[0].paragraph_format.space_before = Pt(40)
    c.paragraphs[-1].paragraph_format.space_after = Pt(40)
    band._p.addnext(tbl._tbl); band._p.getparent().remove(band._p)
    gold = OxmlElement("w:p")
    tbl._tbl.addnext(gold)
    gp = docx.text.paragraph.Paragraph(gold, first._parent)
    pbdr = OxmlElement("w:pBdr"); b = OxmlElement("w:top")
    for k, v in (("w:val", "single"), ("w:sz", "24"), ("w:space", "1"), ("w:color", GOLD[1:])):
        b.set(qn(k), v)
    pbdr.append(b); gp._p.get_or_add_pPr().append(pbdr)
    gp.paragraph_format.space_after = Pt(30)
    for a, bval in meta:
        q = _para_before(first); r = q.add_run(f"{a}　"); _font(r, SANS, 9.5, True, GOLD_RGB)
        r = q.add_run(bval); _font(r, SANS, 9.5, False, RGBColor(0x3C, 0x4B, 0x5C))
        q.paragraph_format.space_after = Pt(2)
    _para_before(first).paragraph_format.space_after = Pt(30)
    for x in lead:
        q = _para_before(first); r = q.add_run(x.replace("*", "")); _font(r, SANS, 8, False, GREY)
        q.paragraph_format.space_after = Pt(3)
    q = _para_before(first); r = q.add_run(f"{maker or T['by']}　·　{T['conf']}"); _font(r, SANS, 8, False, GREY)
    q.paragraph_format.space_before = Pt(40)
    q.add_run().add_break(docx.enum.text.WD_BREAK.PAGE)
    # 目录
    q = _para_before(first); r = q.add_run(T["toc"]); _font(r, SERIF, 22, True, NAVY_RGB)
    q = _para_before(first); r = q.add_run("━━━"); _font(r, SANS, 10, False, GOLD_RGB)
    q.paragraph_format.space_after = Pt(12)
    toc_ps = []
    for (lvl, text, bm), pg in zip(entries, pages):
        q = _para_before(first, style="TOC 1" if lvl == 1 else "TOC 2")
        h = OxmlElement("w:hyperlink"); h.set(qn("w:anchor"), bm); h.set(qn("w:history"), "1")
        for part in (text, "\t", str(pg or "")):
            rr = OxmlElement("w:r")
            if part == "\t":
                rr.append(OxmlElement("w:tab"))
            else:
                t = OxmlElement("w:t"); t.set(qn("xml:space"), "preserve"); t.text = part; rr.append(t)
            h.append(rr)
        q._p.append(h)
        toc_ps.append(q)
    # TOC 域包住条目
    fp, lp = toc_ps[0]._p, toc_ps[-1]._p
    pos = 1 if fp.find(qn("w:pPr")) is not None else 0
    for k, (kind, val) in enumerate((("begin", None), ("instr", 'TOC \\o "1-2" \\h \\z \\u'), ("separate", None))):
        r = OxmlElement("w:r")
        if kind == "instr":
            t = OxmlElement("w:instrText"); t.set(qn("xml:space"), "preserve"); t.text = f" {val} "; r.append(t)
        else:
            cc = OxmlElement("w:fldChar"); cc.set(qn("w:fldCharType"), kind); r.append(cc)
        fp.insert(pos + k, r)
    r = OxmlElement("w:r"); cc = OxmlElement("w:fldChar"); cc.set(qn("w:fldCharType"), "end"); r.append(cc); lp.append(r)
    # 分节:封面 + 目录为第 1 节(无页眉页脚),正文第 2 节从第 1 页编号
    brk = _para_before(first)
    sect = OxmlElement("w:sectPr")
    body_sect = d.sections[-1]._sectPr
    for child in body_sect:
        if child.tag in (qn("w:pgSz"), qn("w:pgMar"), qn("w:cols"), qn("w:docGrid")):
            sect.append(__import__("copy").deepcopy(child))
    typ = OxmlElement("w:type"); typ.set(qn("w:val"), "nextPage"); sect.insert(0, typ)
    brk._p.get_or_add_pPr().append(sect)
    pg = OxmlElement("w:pgNumType"); pg.set(qn("w:start"), "1"); body_sect.append(pg)


def header_footer(d, main, topic, edition, lang):
    T = TXT[lang]
    s0, s1 = d.sections[0], d.sections[-1]
    s1.header.is_linked_to_previous = False
    s1.footer.is_linked_to_previous = False
    for p in s0.header.paragraphs + s0.footer.paragraphs:
        p.text = ""
    hp = s1.header.paragraphs[0]
    hp.text = ""
    hp.add_run().add_picture(str(BRAND / "mark.png"), height=Cm(0.38))
    r = hp.add_run(f"  {main} · {topic}" + (f"　{edition}" if edition else "")); _font(r, SANS, 7, False, GREY)
    fp = s1.footer.paragraphs[0]
    fp.text = ""
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    # 只写"第 X 页":Word 的"本节总页数"域 LibreOffice 不支持,封面和目录又不计页
    if lang == "zh":
        fp.add_run("第 "); _fld(fp, "PAGE", "1"); fp.add_run(" 页")
    else:
        fp.add_run("Page "); _fld(fp, "PAGE", "1")
    for r in fp.runs:
        _font(r, SANS, 7.5, False, GREY)


def assemble(md_path, out, charts, asof, lang, maker, client, pages=None, tmp=None):
    md = Path(md_path).read_text()
    capf = Path(str(md_path) + ".captions.json")
    caps = json.loads(capf.read_text()) if capf.exists() else {}
    main, edition, topic, lead, body_md, nfig = prep(md, charts, caps, lang)
    ref = os.path.join(tmp, "ref.docx")
    reference(ref)
    raw = os.path.join(tmp, "raw.docx")
    subprocess.run(["pandoc", "-f", "markdown-implicit_figures", "-t", "docx", "--reference-doc", ref, "-o", raw],
                   input=body_md, text=True, check=True, capture_output=True)
    d = docx.Document(raw)
    style_tables(d)
    entries, n = [], 0
    for p in d.paragraphs:
        if p.style.name in ("Heading 1", "Heading 2") and p.text.strip():
            bm = f"_Toc{200000 + n}"
            _bookmark(p, bm, 9500 + n)
            lvl = 1 if p.style.name == "Heading 1" else 2
            text = p.text.strip() if lvl == 1 else re.split(r"\s[—–-]\s|[::]", p.text.strip())[0]
            entries.append((lvl, text, bm))
            n += 1
    T = TXT[lang]
    meta = [(T["scope"], topic), (T["asof"], asof)] + ([(T["edition"], edition)] if edition else []) + \
           ([(T["prep"], client)] if client else [])
    build_cover_toc(d, main, edition, topic, lead, [m for m in meta if m[1]], lang, maker, entries,
                    pages or [None] * len(entries))
    header_footer(d, main, topic, edition, lang)
    d.core_properties.title = f"{main}:{topic}"
    d.core_properties.author = maker or T["by"]
    d.save(out)
    return entries, nfig


def build(md_path, out, charts, asof="", lang="zh", maker="", client=""):
    ensure_fonts()
    with tempfile.TemporaryDirectory() as tmp:
        p1 = os.path.join(tmp, "pass1.docx")
        entries, nfig = assemble(md_path, p1, charts, asof, lang, maker, client, None, tmp)
        pdf = to_pdf(p1, tmp)
        found = find_pages(pdf, [(i, t) for i, (_, t, _) in enumerate(entries)])
        first_body = min(found.values()) if found else 1  # 正文第一章所在的绝对页 = 正文第 1 页
        pages = [found[i] - first_body + 1 if i in found else None for i in range(len(entries))]
        assemble(md_path, out, charts, asof, lang, maker, client, pages, tmp)
    return {"章节条目": len(entries), "图": nfig, "未找到页码": [t for (_, t, _), p in zip(entries, pages) if not p]}


if __name__ == "__main__":
    a = sys.argv[1:]
    opt = lambda k, d="": a[a.index(k) + 1] if k in a else d
    from .report_check import gate
    gate(a[0])  # L11.20:时效(运行模式)+ 排版 + 术语,不通过不出文件
    r = build(a[0], a[1], opt("--图"), opt("--截至"), opt("--语言", "zh"), opt("--出品"), opt("--客户"))
    print(json.dumps(r, ensure_ascii=False, indent=1))
    if r["未找到页码"]:
        sys.exit(1)
