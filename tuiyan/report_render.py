"""正式交付版排版(PDF):封面 → 目录(带页码)→ 正文(每章另起一页)→ 附录。

  python3 -m tuiyan.report_render <报告.md> <交付.pdf> --图 <图目录> [--截至 2019-06-30] [--语言 zh|en]
                                  [--出品 "…"] [--客户 "…"] [--另存html <路径>]

输入是 report_tiers 生成的 markdown(章已编号,图为 CHART-PLACEHOLDER-<node id> 占位行,
说明在 <报告.md>.captions.json;图片为 <图目录>/<node id>.png,来自 Claude Docs 的图表截图)。
版本名只取自标题括号(深度研究版 / 定制版 · X),其余版本封面不标版本。
排版统一:正文思源黑体、标题思源宋体;表格一律通栏、同一样式;图统一编号"图 N";
页眉放标识与报告名,正文页脚"第 X 页 / 共 N 页"(封面、目录不编页码)。
目录页码:正文先排一次,按标题在 PDF 里所在页回填,再排第二次;目录条目可点击跳转,另加 PDF 书签。"""
import base64
import html
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pdfplumber
from bs4 import BeautifulSoup
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import Fit

from .report_pdf import key, lines_of

logging.getLogger("pdfminer").setLevel(logging.ERROR)
ROOT = Path(__file__).resolve().parent.parent
BRAND = ROOT / "assets" / "brand"
NAVY, GOLD = "#0E2A47", "#C8A24A"
TXT = {"zh": {"toc": "目录", "fig": "图", "page": "第 <span class='pageNumber'></span> 页 / 共 <span class='totalPages'></span> 页",
              "asof": "截至", "scope": "研究范围", "edition": "版本", "by": "北极星 North Star · 行业前瞻研究",
              "conf": "机密 · 仅供委托方内部使用", "chap": "第 {n} 章", "prep": "委托方"},
       "en": {"toc": "Contents", "fig": "Exhibit", "page": "Page <span class='pageNumber'></span> of <span class='totalPages'></span>",
              "asof": "As of", "scope": "Scope", "edition": "Edition", "by": "North Star · Industry Foresight",
              "conf": "Confidential · for the client's internal use", "chap": "Chapter {n}", "prep": "Prepared for"}}

CSS = """
@page { size: A4; margin: 24mm 20mm 20mm 20mm; }
* { -webkit-print-color-adjust: exact; print-color-adjust: exact; box-sizing: border-box; }
html { font-family: 'Noto Sans', 'Noto Sans CJK SC', sans-serif; font-size: 10pt; color: #1F2A36; line-height: 1.72; }
body { margin: 0; }
h1, h2, h3, .chap-name, .cover-title { font-family: 'Noto Serif', 'Noto Serif CJK SC', serif; color: NAVY; }
p { margin: 0 0 7pt; text-align: justify; }
strong { color: NAVY; font-weight: 700; }
a { color: NAVY; text-decoration: none; border-bottom: 0.5pt solid GOLD; }
.chapter { break-before: page; }
.chapter:first-of-type { break-before: auto; }
.chap-head { margin: 0 0 16pt; padding-bottom: 10pt; border-bottom: 1.2pt solid GOLD; }
.chap-no { font-family: 'Noto Sans CJK SC'; font-size: 9pt; letter-spacing: 2pt; color: GOLD; font-weight: 700; }
.chap-name { font-size: 20pt; font-weight: 700; margin: 2pt 0 4pt; line-height: 1.3; }
.chap-head h2 { font-size: 12.5pt; font-weight: 600; color: #3C4B5C; margin: 0; line-height: 1.5; }
h3 { font-size: 12.5pt; margin: 18pt 0 8pt; padding-left: 8pt; border-left: 3pt solid GOLD; line-height: 1.45; break-after: avoid; }
ul, ol { margin: 0 0 8pt; padding-left: 18pt; }
li { margin: 0 0 4pt; text-align: justify; }
table { width: 100%; border-collapse: collapse; margin: 6pt 0 12pt; font-size: 8.6pt; line-height: 1.5; break-inside: auto; }
thead { display: table-header-group; }
th { background: NAVY; color: #fff; font-weight: 700; text-align: left; padding: 5pt 6pt; vertical-align: bottom; }
th, td { min-width: 5.4em; }
td { padding: 4.5pt 6pt; border-bottom: 0.5pt solid #D5DCE4; vertical-align: top; }
tbody tr:nth-child(even) td { background: #F4F6F9; }
tr { break-inside: avoid; }
figure { margin: 8pt 0 14pt; break-inside: avoid; }
figure img { width: 100%; display: block; border: 0.5pt solid #E3E8EE; }
figcaption { font-size: 8pt; color: #5B6B7C; margin-top: 4pt; line-height: 1.45; }
figcaption b { color: NAVY; }
pre { background: #F4F6F9; padding: 8pt; font-size: 8.5pt; white-space: pre-wrap; border-left: 2pt solid GOLD; }
math[display=block] { margin: 8pt 0 12pt; font-size: 11pt; }
.mk { font-size: 1px; color: #fff; letter-spacing: 0; font-variant-ligatures: none; font-feature-settings: "liga" 0; }
.lead { font-size: 9.5pt; color: #3C4B5C; }
/* 封面 */
.cover { height: 253mm; position: relative; }
.cover .logo { width: 62mm; }
.cover .band { position: absolute; left: -20mm; right: -20mm; top: 62mm; height: 112mm; background: NAVY; }
.cover .star { position: absolute; right: -6mm; top: 50mm; width: 120mm; opacity: 0.16; }
.cover .inner { position: absolute; left: 0; right: 0; top: 78mm; color: #fff; }
.cover .kicker { font-size: 10pt; letter-spacing: 3pt; color: GOLD; font-weight: 700; }
.cover-title { color: #fff !important; font-size: 30pt; font-weight: 700; line-height: 1.25; margin: 6pt 0 10pt; }
.cover .topic { font-size: 16pt; color: #E6ECF2; font-family: 'Noto Serif CJK SC'; }
.cover .edition { display: inline-block; margin-top: 14pt; padding: 3pt 10pt; border: 1pt solid GOLD; color: GOLD;
                  font-size: 10.5pt; letter-spacing: 1pt; font-weight: 700; }
.cover .meta { position: absolute; left: 0; top: 186mm; width: 100%; font-size: 9pt; color: #3C4B5C; }
.cover .meta td { border: none; padding: 2pt 10pt 2pt 0; background: none !important; vertical-align: top; }
.cover .meta td:first-child { color: GOLD; font-weight: 700; width: 22mm; }
.cover .foot { position: absolute; left: 0; right: 0; bottom: 0; font-size: 8pt; color: #5B6B7C;
               border-top: 0.6pt solid #D5DCE4; padding-top: 6pt; display: flex; justify-content: space-between; }
.cover .note { position: absolute; left: 0; right: 0; top: 214mm; font-size: 8.5pt; color: #5B6B7C; }
/* 目录 */
.toc h1 { font-size: 22pt; margin: 0 0 4pt; }
.toc .rule { width: 18mm; height: 2pt; background: GOLD; margin: 0 0 18pt; }
.toc .e { display: flex; align-items: baseline; margin: 0; }
.toc .e .t { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.toc .e .d { flex: 1; border-bottom: 0.8pt dotted #9AA7B4; margin: 0 6pt; transform: translateY(-3pt); }
.toc .e .p { min-width: 16pt; text-align: right; }
.toc .l1 { font-weight: 700; color: NAVY; font-size: 11pt; margin-top: 9pt; }
.toc .l1 .no { display: inline-block; width: 22pt; color: GOLD; }
.toc .l2 { font-size: 9.5pt; color: #3C4B5C; padding-left: 22pt; margin-top: 3pt; }
.toc .paths { margin-top: 22pt; padding: 10pt 12pt; background: #F4F6F9; font-size: 9pt; border-left: 2pt solid GOLD; }
""".replace("NAVY", NAVY).replace("GOLD", GOLD)


def ensure_fonts():
    """排版要用思源黑体 / 宋体(Noto CJK);环境里没有就自动安装(apt,需要 root)。"""
    have = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout
    need = {"Noto Sans CJK SC": "fonts-noto-cjk", "Noto Serif CJK SC": "fonts-noto-cjk",
            "Noto Sans\n": "fonts-noto-core", "Noto Serif\n": "fonts-noto-core"}  # 中日韩 + 拉丁 / 希腊 / 西里尔 / 泰 / 阿拉伯等
    pkgs = sorted({pkg for fam, pkg in need.items() if fam not in have + "\n"})
    if not pkgs:
        return True
    cmd = ["apt-get", "install", "-y", "-q"] + pkgs
    if os.geteuid() != 0:
        cmd = ["sudo", "-n"] + cmd
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:  # 软件源索引过旧时先更新再装
        upd = ["apt-get", "update", "-q"]
        subprocess.run(upd if cmd[0] == "apt-get" else ["sudo", "-n"] + upd, capture_output=True)
        r = subprocess.run(cmd, capture_output=True, text=True)
    subprocess.run(["fc-cache", "-f"], capture_output=True)
    if r.returncode != 0:
        raise SystemExit(f"缺少字体且自动安装失败,请手动安装 {' '.join(pkgs)}:" + r.stderr[-300:])
    return True


def b64(path):
    return "data:image/png;base64," + base64.b64encode(Path(path).read_bytes()).decode()


def svg_uri(path):
    return "data:image/svg+xml;base64," + base64.b64encode(Path(path).read_bytes()).decode()


def parse(md):
    """拆出标题、导语、各章(去掉文中自带的目录与阅读路径)。"""
    lines = md.split("\n")
    title = next(l[2:].strip() for l in lines if l.startswith("# "))
    m = re.match(r"(北极星行业前瞻报告|North Star Industry Foresight Report)(?:[((]([^))]+)[))])?\s*[::]\s*(.+)", title)
    main, edition, topic = (m[1], m[2], m[3]) if m else (title, None, "")
    parts = re.split(r"(?m)^(?=## )", md)
    lead = [p for p in re.sub(r"(?m)^# .*$", "", parts[0]).strip().split("\n\n") if p.strip()]
    chaps = [p for p in parts[1:] if not re.match(r"## (目录|Contents)\b", p)]
    return main, edition, topic, lead, chaps


def chapter_html(chap, lang, caps, charts, fig_no):
    head, body = (chap.split("\n", 1) + [""])[:2]
    h = head[3:].strip()
    m = re.match(r"(\d+)\.\s*(.+)$", h)
    no, rest = (m[1], m[2]) if m else (None, h)
    nm = re.match(r"(.+?)[::]\s*(.+)$", rest)
    name, concl = (nm[1], nm[2]) if nm else (rest, "")

    def fig(mm):
        nid = mm[1]
        fig_no[0] += 1
        cap = html.escape((mm[2] or "").strip() or caps.get(nid, ""))  # 撰稿人在占位下一行写的图注优先,去掉其自编图号
        src = Path(charts) / f"{nid}.png"
        if not src.exists():
            raise SystemExit(f"缺图:{src}")
        return (f'\n\n<figure><img src="{b64(src)}"><figcaption><b>{TXT[lang]["fig"]} {fig_no[0]}</b>'
                f'{"　" if lang == "zh" else "  "}{cap}</figcaption></figure>\n\n')

    body = re.sub(r"(?m)^CHART-PLACEHOLDER-([\w-]+)[ \t]*(?:\n(?:图|Figure|Fig\.)\s*[\w.-]*\s*[::]\s*([^\n]*))?$", fig, body)
    # latex 公式块 → 显示公式(pandoc 转 MathML)
    body = re.sub(r"```latex\n(.*?)\n```", lambda x: "$$\n" + x[1] + "\n$$", body, flags=re.S)
    hb = subprocess.run(["pandoc", "-f", "markdown-implicit_figures", "-t", "html", "--mathml"], input=body,
                        capture_output=True, text=True, check=True).stdout
    hb = re.sub(r"<colgroup>.*?</colgroup>", "", hb, flags=re.S)  # 列宽按内容,不按 markdown 分隔线平均
    cid = f"c{no}" if no else "f" + __import__("hashlib").md5(name.encode()).hexdigest()[:6]  # 标记只用 ASCII
    label = TXT[lang]["chap"].format(n=no) if no else ""
    # 隐形标记:排版后按标记找标题所在页(导出 PDF 里常有部首字形,按文字匹配不可靠)
    cnt = iter(range(1000))
    hb = re.sub(r"(<h3[^>]*>)", lambda m: m[1] + f'<span class="mk">ZQ{cid}x{next(cnt)}QZ</span>', hb)
    return cid, no, name, concl, (
        f'<section class="chapter" id="{cid}"><div class="chap-head">'
        f'<div class="chap-no">{label or "&nbsp;"}</div><div class="chap-name"><span class="mk">ZQ{cid}QZ</span>{html.escape(name)}</div>'
        + (f"<h2>{html.escape(concl)}</h2>" if concl else "") + f"</div>{hb}</section>")


def h3_list(section_html):
    section_html = re.sub(r'<span class="mk">.*?</span>', "", section_html)
    return [re.sub(r"\s+", " ", BeautifulSoup(x, "html.parser").get_text()).strip()
            for x in re.findall(r"<h3[^>]*>(.*?)</h3>", section_html, flags=re.S)]


def page_html(body, title, extra=""):
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
            f"<style>{CSS}{extra}</style></head><body>{body}</body></html>")


COVER_CSS = """
@page { size: A4; margin: 0; }
.cover { width: 210mm; height: 297mm; position: relative; overflow: hidden; }
.cover .logo { position: absolute; left: 22mm; top: 22mm; width: 64mm; }
.cover .band { position: absolute; left: 0; right: 0; top: 78mm; height: 118mm; background: NAVY; }
.cover .goldline { position: absolute; left: 0; right: 0; top: 196mm; height: 2.2mm; background: GOLD; }
.cover .star { position: absolute; right: -28mm; top: 64mm; width: 150mm; opacity: 0.13; }
.cover .inner { position: absolute; left: 22mm; right: 40mm; top: 104mm; color: #fff; }
.cover .meta { position: absolute; left: 22mm; top: 212mm; width: 150mm; font-size: 9.5pt; }
.cover .note { position: absolute; left: 22mm; right: 22mm; top: 240mm; font-size: 8.2pt; color: #5B6B7C; line-height: 1.6; }
.cover .note p { margin: 0 0 3pt; }
.cover .foot { position: absolute; left: 22mm; right: 22mm; bottom: 14mm; }
""".replace("NAVY", NAVY).replace("GOLD", GOLD)


RENDER_JS = r"""
const {chromium}=require('playwright');
(async()=>{const [,,src,out,head,foot,top,bottom]=process.argv;const b=await chromium.launch();const p=await b.newPage();
await p.goto('file://'+src,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);
const opt={path:out,format:'A4',printBackground:true,preferCSSPageSize:true};
if(head!=='-'||foot!=='-'){opt.displayHeaderFooter=true;opt.headerTemplate=head==='-'?'<span></span>':head;
 opt.footerTemplate=foot==='-'?'<span></span>':foot;}
await p.pdf(opt);await b.close();})();
"""


def render(html_str, out, tmp, header="-", footer="-"):
    src = Path(tmp) / (Path(out).stem + ".html")
    src.write_text(html_str)
    js = Path(tmp) / "render.js"
    js.write_text(RENDER_JS)
    subprocess.run(["node", str(js), str(src), str(out), header, footer, "", ""], check=True,
                   cwd=str(ROOT), capture_output=True, timeout=300)
    return out


def marker_pages(pdf_path):
    """读排版时埋的隐形标记 ZQ<id>QZ / ZQ<id>x<k>QZ,返回 {标记 id: 页码(从 1 起)}。"""
    out = {}
    for pi, pg in enumerate(pdfplumber.open(pdf_path).pages):
        txt = __import__("unicodedata").normalize("NFKC", "".join(c["text"] for c in pg.chars))  # 连字 ﬀ → ff
        for m in re.finditer(r"ZQ([A-Za-z0-9]+?)(?:x(\d+))?QZ", txt):
            out.setdefault(m[1] if m[2] is None else f"{m[1]}_{m[2]}", pi + 1)
    return out


def find_pages(pdf_path, targets):
    """targets: [(id, 文字)],按顺序在大字号行里找;返回 {id: 页码(从 1 起)}。"""
    pdf = pdfplumber.open(pdf_path)
    rows = []
    for pi, pg in enumerate(pdf.pages):
        for l in lines_of(pg):
            if 40 < l["top"] < pg.height - 40:
                rows.append((pi, l))
    body = 10.0
    big = [(pi, l) for pi, l in rows if l["size"] > body * 1.15]
    out, start = {}, 0
    for tid, text in targets:
        k = key(text)[:14]
        for j in range(start, len(big)):
            if key(big[j][1]["text"]).startswith(k) or k.startswith(key(big[j][1]["text"])[:10] or "\0"):
                out[tid] = big[j][0] + 1
                start = j + 1
                break
    return out


def build(md_path, out, charts, asof="", lang="zh", maker="", client="", html_out=None):
    ensure_fonts()
    md = Path(md_path).read_text()
    capf = Path(str(md_path) + ".captions.json")
    caps = json.loads(capf.read_text()) if capf.exists() else {}
    main, edition, topic, lead, chaps = parse(md)
    T = TXT[lang]
    fig_no = [0]
    secs = [chapter_html(c, lang, caps, charts, fig_no) for c in chaps]
    body = "".join(s[4] for s in secs)
    # 页眉页脚
    mark = svg_uri(BRAND / "mark.svg")
    hdr = (f"<div style='width:100%;font-size:7pt;color:#5B6B7C;padding:0 20mm;display:flex;align-items:center;"
           f"font-family:Noto Sans CJK SC'><img src='{mark}' style='height:11px;margin-right:6px'>"
           f"<span>{html.escape(main)} · {html.escape(topic)}</span><span style='flex:1'></span>"
           f"<span style='color:{GOLD}'>{html.escape(edition or '')}</span></div>")
    ftr = (f"<div style='width:100%;font-size:7pt;color:#5B6B7C;text-align:center;font-family:Noto Sans CJK SC'>"
           f"{T['page']}</div>")
    targets = []
    for cid, no, name, concl, h in secs:
        targets.append((cid, name))
        for k, t in enumerate(h3_list(h)):
            targets.append((f"{cid}_{k}", t))
    with tempfile.TemporaryDirectory() as tmp:
        body_pdf = render(page_html(body, main), Path(tmp) / "body.pdf", tmp, hdr, ftr)
        pages = marker_pages(body_pdf)
        # 正式排版去掉标记(1px 行内元素,去掉不影响分页),标记不进交付文件
        clean = re.sub(r'<span class="mk">.*?</span>', "", body)
        body_pdf = render(page_html(clean, main), Path(tmp) / "body_final.pdf", tmp, hdr, ftr)
        moved = {k: v for k, v in marker_pages(body_pdf).items()}  # 应为空
        assert not moved, "标记没去干净"
        missing = [t for i, t in targets if i not in pages]
        # 目录
        rows = []
        for cid, no, name, concl, h in secs:
            p = pages.get(cid, "")
            rows.append(f"<div class='e l1' data-id='{cid}'><span class='t'><span class='no'>{no or ''}</span>"
                        f"{html.escape(name)}</span><span class='d'></span><span class='p'>{p}</span></div>")
            for k, t in enumerate(h3_list(h)):
                short = re.split(r"\s[—–-]\s|[::]", t)[0]
                rows.append(f"<div class='e l2' data-id='{cid}_{k}'><span class='t'>{html.escape(short)}</span>"
                            f"<span class='d'></span><span class='p'>{pages.get(f'{cid}_{k}', '')}</span></div>")
        toc = (f"<section class='toc'><h1>{T['toc']}</h1><div class='rule'></div>{''.join(rows)}</section>")
        toc_pdf = render(page_html(toc, main), Path(tmp) / "toc.pdf", tmp, hdr, "-")
        # 封面
        star = svg_uri(BRAND / "mark_white.svg").replace("mark_white", "")
        meta = [(T["scope"], topic), (T["asof"], asof)] + ([(T["edition"], edition)] if edition else []) + \
               ([(T["prep"], client)] if client else [])
        cover = (f"<section class='cover'><img class='logo' src='{svg_uri(BRAND / ('logo_zh.svg' if lang == 'zh' else 'logo_en.svg'))}'>"
                 f"<div class='band'></div><div class='goldline'></div><img class='star' src='{svg_uri(BRAND / 'mark_white_clear.svg')}'>"
                 f"<div class='inner'><div class='kicker'>{'INDUSTRY FORESIGHT REPORT' if lang == 'zh' else 'NORTH STAR'}</div>"
                 f"<div class='cover-title'>{html.escape(main)}</div><div class='topic'>{html.escape(topic)}</div>"
                 + (f"<div class='edition'>{html.escape(edition)}</div>" if edition else "") + "</div>"
                 f"<table class='meta'>{''.join(f'<tr><td>{a}</td><td>{html.escape(b)}</td></tr>' for a, b in meta if b)}</table>"
                 f"<div class='note'>{''.join(f'<p>{html.escape(x.replace(chr(42), ""))}</p>' for x in lead)}</div>"
                 f"<div class='foot'><span>{html.escape(maker or T['by'])}</span><span>{T['conf']}</span></div></section>")
        cover_pdf = render(page_html(cover, main, COVER_CSS), Path(tmp) / "cover.pdf", tmp)
        if html_out:
            Path(html_out).write_text(page_html(cover + toc + clean, main))
        # 合并、目录链接、书签
        w = PdfWriter()
        nc, nt = len(PdfReader(cover_pdf).pages), len(PdfReader(toc_pdf).pages)
        for f in (cover_pdf, toc_pdf, body_pdf):
            w.append(PdfReader(f))
        offset = nc + nt - 1
        tp = pdfplumber.open(toc_pdf)
        order = [i for i, _ in targets]
        hit = 0
        for pi, pg in enumerate(tp.pages):
            for l in lines_of(pg):
                if hit < len(order) and order[hit] in pages and l["x1"] > pg.width * 0.6 and re.search(r"\d+$", l["text"]):
                    tgt = pages[order[hit]] + offset
                    h = float(pg.height)
                    w.add_annotation(nc + pi, Link(rect=(l["x0"], h - l["bottom"] - 2, l["x1"], h - l["top"] + 2),
                                                   target_page_index=tgt, fit=Fit.xyz(left=0, top=None, zoom=None)))
                    hit += 1
        w.add_outline_item(T["toc"], nc)
        parent = None
        for i, t in targets:
            if i not in pages:
                continue
            title = next((f"{no + ' ' if no else ''}{name}" for cid, no, name, _, _ in secs if cid == i), t)
            if "_" in i and parent is not None:
                w.add_outline_item(t, pages[i] + offset, parent=parent)
            else:
                parent = w.add_outline_item(title, pages[i] + offset)
        w.page_mode = "/UseOutlines"
        w.add_metadata({"/Title": f"{main}:{topic}", "/Author": maker or T["by"]})
        with open(out, "wb") as f:
            w.write(f)
    return {"页数": len(PdfReader(out).pages), "章": len(secs), "图": fig_no[0], "目录条目": len(targets),
            "未找到页码": missing}


if __name__ == "__main__":
    a = sys.argv[1:]
    opt = lambda k, d="": a[a.index(k) + 1] if k in a else d
    from .report_check import gate
    gate(a[0])  # L11.20:时效(运行模式)+ 排版 + 术语,不通过不出文件
    r = build(a[0], a[1], opt("--图"), opt("--截至"), opt("--语言", "zh"), opt("--出品"), opt("--客户"),
              opt("--另存html") or None)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    if r["未找到页码"]:
        sys.exit(1)
