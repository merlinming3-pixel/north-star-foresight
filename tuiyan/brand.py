"""北极星(North Star)品牌标识:用代码生成 SVG,并用 Chromium 渲染 PNG。

  python3 -m tuiyan.brand            # 输出到 assets/brand/

图形:四芒北极星(向北的光芒最长 = 指向前方),每道光芒分明暗两半;外圈细罗盘环,在北方断开。
配色:深海军蓝 #0E2A47、金 #C8A24A;反白版用于深色底。
文件:mark.svg(图形)、logo_zh.svg(横版中英)、logo_en.svg(横版英文)、logo_zh_white.svg(反白),及同名 PNG。"""
import math
import subprocess
from pathlib import Path

NAVY, GOLD, GOLD_D, WHITE = "#0E2A47", "#C8A24A", "#A9862F", "#FFFFFF"
OUT = Path(__file__).resolve().parent.parent / "assets" / "brand"


def star(cx, cy, s, dark=NAVY, light=GOLD, ring=GOLD, ring_w=None):
    """一颗四芒星:北 1.0、南 0.72、东西 0.5、斜向小芒 0.24(相对 s);每芒左右两半异色。"""
    rays = [(-90, 1.0), (0, 0.5), (90, 0.72), (180, 0.5)]
    small = [(-45, 0.26), (45, 0.26), (135, 0.26), (225, 0.26)]
    inner = 0.105 * s
    parts = []

    def ray(ang, ln, c1, c2, half=1.0):
        a = math.radians(ang)
        tip = (cx + math.cos(a) * ln * s, cy + math.sin(a) * ln * s)
        l = math.radians(ang - 90)
        r = math.radians(ang + 90)
        pl = (cx + math.cos(l) * inner * half, cy + math.sin(l) * inner * half)
        pr = (cx + math.cos(r) * inner * half, cy + math.sin(r) * inner * half)
        f = lambda p: f"{p[0]:.2f},{p[1]:.2f}"
        parts.append(f'<polygon points="{f((cx, cy))} {f(pl)} {f(tip)}" fill="{c1}"/>')
        parts.append(f'<polygon points="{f((cx, cy))} {f(tip)} {f(pr)}" fill="{c2}"/>')

    for ang, ln in small:
        ray(ang, ln, light, GOLD_D if light == GOLD else light, 0.55)
    for ang, ln in rays:
        ray(ang, ln, dark, light)
    rw = ring_w or s * 0.035
    rr = s * 0.62
    # 罗盘环:北方留缺口(约 ±14°)
    a0, a1 = math.radians(-90 + 14), math.radians(-90 - 14 + 360)
    x0, y0 = cx + rr * math.cos(a0), cy + rr * math.sin(a0)
    x1, y1 = cx + rr * math.cos(a1), cy + rr * math.sin(a1)
    ringp = (f'<path d="M{x0:.2f},{y0:.2f} A{rr:.2f},{rr:.2f} 0 1 1 {x1:.2f},{y1:.2f}" fill="none" '
             f'stroke="{ring}" stroke-width="{rw:.2f}" stroke-linecap="round"/>')
    return ringp + "".join(parts)


def svg(w, h, body, bg=None):
    b = f'<rect width="{w}" height="{h}" fill="{bg}"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            f"{b}{body}</svg>")


SERIF = "'Noto Serif CJK SC','Source Han Serif SC','Songti SC',serif"
SANS = "'Noto Sans CJK SC','Source Han Sans SC','Helvetica Neue',Arial,sans-serif"


def lockup(lang="zh", white=False):
    ink = WHITE if white else NAVY
    sub = "#C9D3DE" if white else "#5B6B7C"
    dark = WHITE if white else NAVY
    body = star(70, 74, 62, dark=dark, light=GOLD, ring=GOLD)
    if lang == "zh":
        body += (f'<text x="150" y="80" font-family="{SERIF}" font-weight="700" font-size="50" '
                 f'letter-spacing="6" fill="{ink}">北极星</text>'
                 f'<line x1="152" y1="96" x2="330" y2="96" stroke="{GOLD}" stroke-width="1.6"/>'
                 f'<text x="152" y="118" font-family="{SANS}" font-weight="700" font-size="15" '
                 f'letter-spacing="5.2" fill="{ink}">NORTH STAR</text>'
                 f'<text x="152" y="137" font-family="{SANS}" font-size="10.5" letter-spacing="3.1" '
                 f'fill="{sub}">INDUSTRY FORESIGHT</text>')
    else:
        body += (f'<text x="150" y="86" font-family="{SANS}" font-weight="700" font-size="36" '
                 f'letter-spacing="6" fill="{ink}">NORTH STAR</text>'
                 f'<line x1="152" y1="100" x2="440" y2="100" stroke="{GOLD}" stroke-width="1.6"/>'
                 f'<text x="152" y="122" font-family="{SANS}" font-size="13" letter-spacing="5.5" '
                 f'fill="{sub}">INDUSTRY FORESIGHT</text>')
    return svg(470 if lang == "en" else 350, 150, body, NAVY if white else None)


def write_all():
    OUT.mkdir(parents=True, exist_ok=True)
    files = {"mark.svg": svg(140, 140, star(70, 74, 62)),
             "mark_white.svg": svg(140, 140, star(70, 74, 62, dark=WHITE), NAVY),
             "mark_white_clear.svg": svg(140, 140, star(70, 74, 62, dark=WHITE)),
             "logo_zh.svg": lockup("zh"), "logo_en.svg": lockup("en"),
             "logo_zh_white.svg": lockup("zh", True)}
    for n, s in files.items():
        (OUT / n).write_text(s)
    js = OUT / "_render.js"
    js.write_text("""const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
(async()=>{const b=await chromium.launch();const p=await b.newPage({deviceScaleFactor:4});
for(const f of process.argv.slice(2)){const s=fs.readFileSync(f,'utf8');const m=s.match(/viewBox="0 0 (\\S+) (\\S+)"/);
await p.setViewportSize({width:Math.ceil(+m[1]),height:Math.ceil(+m[2])});
await p.setContent(`<html><body style="margin:0;background:transparent">${s}</body></html>`);await p.waitForTimeout(150);
await p.screenshot({path:f.replace('.svg','.png'),omitBackground:true});}await b.close();})();""")
    subprocess.run(["node", str(js), *[str(OUT / n) for n in files]], check=True)
    js.unlink()
    return sorted(p.name for p in OUT.iterdir())


if __name__ == "__main__":
    print(write_all())
