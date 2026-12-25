"""伊予鉄道（鉄道線）。手本: ekimeihyo の伊予鉄道 高浜線・横河原線・郡中線。

高浜線は新しい型が多い: 白地。上に小さいひらがな、大きい太い黒の駅名、ローマ字（小文字まじり）、
その下に路線の色の丸の駅番号（白の「IY」と数字。松山市駅 IY10 は黒）。長い黒い線（片方の端が矢じり、
隣の駅の無い側は点線）の下に左右の隣の駅（小さいひらがな・太い名前・小さいローマ字）。
下に朱色の帯と白の「IYOTETSU」のロゴ。
横河原線・郡中線は古い型が多い: 白地に青い細い枠。中央に縦書きの青い太い駅名とその右に縦のひらがな、
左右の端に縦書きの隣の駅。下に青い矢印の線と大文字のローマ字（隣の駅のローマ字は線の両端の下）。
古い型には駅番号の札が無い（実物どおり載せない）。
"""
from signs import esc, pick_roma, text_w, fit, LOGOS

OPS = ["伊予鉄道"]
OLD = {"伊予鉄道/横河原線", "伊予鉄道/郡中線"}
BLUE = "#1f3f9a"
_LOGO = None


def logo_white():
    """IYOTETSU のロゴ（Commons「IYOTETSU logo.svg」、CC BY-SA 4.0）を白にした data URI。"""
    global _LOGO
    if _LOGO is None:
        import base64
        p = LOGOS / "IYOTETSU logo.svg"
        _LOGO = ""
        if p.exists():
            s = p.read_text(encoding="utf-8").replace("#eb6100", "#ffffff")
            _LOGO = "data:image/svg+xml;base64," + base64.b64encode(s.encode()).decode()
    return _LOGO


def num(n, x, y, size):
    """路線の色の丸に白の「IY」と数字（松山市駅は黒の丸）。"""
    c = "#231815" if n["num"] == "10" else (n.get("color") or "#80c241")
    if len(c) == 4:
        c = "#" + "".join(ch * 2 for ch in c[1:])
    r = size / 2
    cx, cy = x + r, y + r
    return (f'<g><circle cx="{cx}" cy="{cy}" r="{r*0.95}" fill="{c}"/>'
            f'<text x="{cx}" y="{cy-r*0.15}" font-size="{r*0.52}" text-anchor="middle" font-weight="500" fill="#fff">{esc(n["code"])}</text>'
            f'<text x="{cx}" y="{cy+r*0.62}" font-size="{r*0.84}" text-anchor="middle" font-weight="700" fill="#fff">{esc(n["num"])}</text></g>')


def kana(x):
    return (x.get("kana") or "").split("<br")[0]


def new(d, line):
    W, H = 900, 640
    n = d["num"]
    nm = d["name"]
    t = nm[0] + "　" + nm[1] if len(nm) == 2 else nm
    fs = fit(t, 150, W - 120)
    ls = 14 if len(nm) == 3 else 0
    ro = pick_roma(d["roma"], False)
    out = [f'<text x="{W/2}" y="74" font-size="30" text-anchor="middle" font-weight="700" letter-spacing="8">{esc(kana(d))}</text>',
           f'<text x="{W/2}" y="236" font-size="{fs}" text-anchor="middle" font-weight="800" letter-spacing="{ls}">{esc(t)}</text>',
           f'<text x="{W/2}" y="300" font-size="{fit(ro, 40, W-160, 0.6)}" text-anchor="middle" font-weight="700">{esc(ro)}</text>']
    if n:
        out.append(num(n, W / 2 - 38, 318, 76))
    ly = 410
    L, R = d["left"], d["right"]
    seg = []
    seg.append(f'<path d="M60 {ly} H{W/2}" stroke="#1a1a1a" stroke-width="8"{"" if L else " stroke-dasharray=\"30 22\""}/>')
    seg.append(f'<path d="M{W/2} {ly} H{W-60}" stroke="#1a1a1a" stroke-width="8"{"" if R else " stroke-dasharray=\"30 22\""}/>')
    if L or not R:
        seg.append(f'<path d="M84 {ly-18} L58 {ly} L84 {ly+18}" stroke="#1a1a1a" stroke-width="8" fill="none"/>')
    else:
        seg.append(f'<path d="M{W-84} {ly-18} L{W-58} {ly} L{W-84} {ly+18}" stroke="#1a1a1a" stroke-width="8" fill="none"/>')
    out += seg

    def side(x, right):
        if not x:
            return ""
        xx, a = (W - 60, "end") if right else (60, "start")
        k = kana(x)
        f1 = fit(x["name"], 44, 330)
        w = text_w(x["name"], f1)
        kx = xx - w / 2 if right else xx + w / 2
        r2 = pick_roma(x.get("roma"), False)
        return (f'<text x="{kx}" y="450" font-size="{fit(k, 15, w+40)}" text-anchor="middle" letter-spacing="2">{esc(k)}</text>'
                f'<text x="{xx}" y="496" font-size="{f1}" text-anchor="{a}" font-weight="700">{esc(x["name"])}</text>'
                f'<text x="{kx}" y="524" font-size="{fit(r2, 17, 330)}" text-anchor="middle" font-weight="500">{esc(r2)}</text>')

    lg = logo_white()
    lgo = f'<image href="{lg}" x="{W/2-110}" y="562" width="220" height="44"/>' if lg else ""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#1a1a1a">
<rect x="0" y="0" width="{W}" height="{H}" rx="14" fill="#f7f7f5" stroke="#bdbdb8" stroke-width="4"/>
{''.join(out)}{side(L, False)}{side(R, True)}
<path d="M2 550 H{W-2} V{H-16} Q{W-2} {H-2} {W-16} {H-2} H16 Q2 {H-2} 2 {H-16} Z" fill="#e5502b"/>
{lgo}
</svg>'''


def vert(text, x, y0, y1, fs, fill, weight=700, a="middle"):
    """縦書き: y0〜y1 の間に1字ずつ並べる（字が少なければ間をあける）。"""
    n = len(text)
    if not n:
        return ""
    step = (y1 - y0) / n
    fs = min(fs, step * 0.98)
    return "".join(f'<text x="{x}" y="{y0+step*(i+0.5)+fs*0.36}" font-size="{fs}" text-anchor="{a}" font-weight="{weight}" fill="{fill}">{esc(c)}</text>'
                   for i, c in enumerate(text))


def old(d, line):
    W, H = 720, 540
    nm = d["name"]
    top, bot = 50, 400
    span = min(bot - top, 118 * len(nm) + (60 if len(nm) == 2 else 0))
    y0 = top + (bot - top - span) / 2
    out = [vert(nm, W / 2, y0, y0 + span, 118, BLUE, 800)]
    k = kana(d).replace(" ", "").replace("　", "")
    out.append(vert(k, W / 2 + 84, y0, y0 + span, 28, BLUE, 500))

    def side(x, right):
        if not x:
            return ""
        cx = W - 100 if right else 92
        s = len(x["name"])
        sp = min(300, 70 * s + (40 if s == 2 else 0))
        yy = 60
        k2 = kana(x).replace(" ", "")
        r2 = pick_roma(x.get("roma"), False)
        return (vert(x["name"], cx, yy, yy + sp, 66, BLUE, 700) + vert(k2, cx + 46, yy, yy + sp, 18, BLUE, 500)
                + f'<text x="{W-40 if right else 40}" y="{H-62}" font-size="{fit(r2, 15, 200)}" text-anchor="{"end" if right else "start"}" fill="{BLUE}">{esc(r2)}</text>')

    L, R = d["left"], d["right"]
    if R or not L:
        ar = f'<path d="M50 418 H{W-50} M{W-78} 406 L{W-50} 418" stroke="{BLUE}" stroke-width="4" fill="none"/>'
    else:
        ar = f'<path d="M{W-50} 418 H50 M78 406 L50 418" stroke="{BLUE}" stroke-width="4" fill="none"/>'
    ro = pick_roma(d["roma"], True)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP">
<rect x="0" y="0" width="{W}" height="{H}" rx="8" fill="#fbfbf8" stroke="#cfcfca" stroke-width="3"/>
<rect x="18" y="18" width="{W-36}" height="{H-36}" rx="6" fill="none" stroke="{BLUE}" stroke-width="7"/>
{''.join(out)}{side(L, False)}{side(R, True)}{ar}
<text x="{W/2}" y="{H-58}" font-size="{fit(ro, 40, W-300, 0.62)}" text-anchor="middle" fill="{BLUE}" font-weight="500" letter-spacing="1">{esc(ro)}</text>
</svg>'''


def sign(d, line):
    return old(d, line) if line in OLD else new(d, line)
