"""近畿日本鉄道。手本: ekimeihyo の近鉄の各線（けいはんな線のほかはどの線も同じ型）。

ふつうの型: 白地に濃い灰色の縁。上に太い黒の駅名（「近鉄」「大阪」「大和」は小さく）、その右に
路線の色の四角に白の駅番号。下にひらがな。黒に近い帯に白のローマ字（小文字まじり）と、隣の駅の
ある側に白の矢印。下の左右に隣の駅（左は番号・名前、右は名前・番号。名前の下に小さいローマ字）。
けいはんな線: 白地。中央に駅名、右上に小さい緑の札、下にひらがな。左右の上に矢印と札、その下に
隣の駅。下に濃い緑の帯（大文字のローマ字。隣の駅のローマ字は帯の両端）と明るい緑の細い帯。
"""
from signs import esc, spaced, pick_roma, num_icon, nb_num, text_w, fit, generic_num, TEMPLATE_COLOR

OPS = ["近畿日本鉄道"]
COLOR = TEMPLATE_COLOR["近鉄駅番号"]
PREFIX = ("近鉄", "大阪", "大和")
DARK = "#2a2725"


def num(n, x, y, w):
    """路線の色の四角（角は少し丸い）に白の記号と数字（細長い字）。"""
    c = COLOR.get(n["code"])
    if not c:
        return generic_num(n, x, y, w)
    t = f'{n["code"]}{n["num"]}'
    h = w * 0.72
    return (f'<g><rect x="{x}" y="{y+(w-h)/2}" width="{w}" height="{h}" rx="{w*0.05}" fill="{c}"/>'
            f'<text x="{x+w/2}" y="{y+w/2+h*0.33}" font-size="{h*0.92}" fill="#fff" text-anchor="middle" '
            f'font-weight="500" textLength="{w*0.88}" lengthAdjust="spacingAndGlyphs">{esc(t)}</text></g>')


def kana(d):
    return (d.get("kana") or "").split("<br")[0]


def name_parts(nm):
    """（小さい前置き, 本体）。"""
    for p in PREFIX:
        if nm.startswith(p) and len(nm) > len(p) + 1:
            return p, nm[len(p):]
    return "", nm


def arrow(x, y, right, s=22, c="#fff"):
    k = 1 if right else -1
    return (f'<path d="M{x-k*s} {y} H{x+k*s*0.9} M{x+k*s*0.2} {y-s*0.7} L{x+k*s} {y} L{x+k*s*0.2} {y+s*0.7}" '
            f'stroke="{c}" stroke-width="{s*0.28}" fill="none"/>')


def normal(d):
    W, H = 920, 420
    n = d["num"]
    pre, body = name_parts(d["name"])
    t = spaced(body) if len(body) == 2 and not pre else body
    ls = 18 if len(body) == 3 and not pre else 4
    fs = 106
    mw = 150   # 札の幅
    pw = text_w(pre, fs * 0.5)
    avail = W - 80 - mw - 30 - pw
    fs = min(fs, fit(t, fs, avail - ls * len(t)))
    bw = pw + text_w(t, fs) + ls * (len(t) - 1)
    total = bw + (30 + mw if n else 0)
    x0 = (W - total) / 2
    parts = []
    if pre:
        parts.append(f'<text x="{x0}" y="112" font-size="{fs*0.5}" font-weight="700">{esc(pre)}</text>')
    parts.append(f'<text x="{x0+pw+(4 if pre else 0)}" y="126" font-size="{fs}" font-weight="700" letter-spacing="{ls}">{esc(t)}</text>')
    if n:
        mx = x0 + bw + 30
        parts.append(num(n, mx, 26, mw))
        for i, e in enumerate(d.get("extra", [])[:1]):
            parts.append(num_icon(e, mx + mw / 2 - 26, 150, 52))
    k = kana(d)
    parts.append(f'<text x="{x0+bw/2}" y="184" font-size="31" text-anchor="middle" font-weight="500" letter-spacing="3">{esc(k)}</text>')
    ro = pick_roma(d["roma"], False)
    parts.append(f'<rect x="14" y="204" width="{W-28}" height="56" fill="{DARK}"/>'
                 f'<text x="{W/2}" y="245" font-size="{fit(ro, 38, W-200, 0.6)}" text-anchor="middle" fill="#fff" font-weight="600" letter-spacing="1">{esc(ro)}</text>')
    if d["left"]:
        parts.append(arrow(56, 232, False))
    if d["right"]:
        parts.append(arrow(W - 56, 232, True))

    def side(x, right):
        if not x:
            return ""
        nm = x["name"]
        p2, b2 = name_parts(nm)
        tt = spaced(b2, " ") if len(b2) <= 3 and not p2 else b2
        f1 = fit(p2 + tt, 36, 300)
        r2 = pick_roma(x.get("roma"), False)
        f2 = fit(r2, 17, 300)
        bmark = 64
        has = bool(x["num"])
        w1 = text_w(p2, f1 * 0.55) + text_w(tt, f1)
        out = ""
        if not right:
            bx = 34
            nx = bx + (bmark + 12 if has else 0)
            if has:
                out += num_icon(nb_num(x), bx, 288, bmark)
            if p2:
                out += f'<text x="{nx}" y="322" font-size="{f1*0.55}" font-weight="700">{esc(p2)}</text>'
            out += (f'<text x="{nx+text_w(p2, f1*0.55)}" y="330" font-size="{f1}" font-weight="700">{esc(tt)}</text>'
                    f'<text x="{nx}" y="356" font-size="{f2}" font-weight="500">{esc(r2)}</text>')
            return out
        bx = W - 34 - bmark
        ex = bx - 12 if has else W - 34
        if has:
            out += num_icon(nb_num(x), bx, 288, bmark)
        sx = ex - w1
        if p2:
            out += f'<text x="{sx}" y="322" font-size="{f1*0.55}" font-weight="700">{esc(p2)}</text>'
        out += (f'<text x="{ex}" y="330" font-size="{f1}" font-weight="700" text-anchor="end">{esc(tt)}</text>'
                f'<text x="{ex}" y="356" font-size="{f2}" font-weight="500" text-anchor="end">{esc(r2)}</text>')
        return out

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#1a1a1a">
<rect x="0" y="0" width="{W}" height="{H}" rx="6" fill="#55524e"/>
<rect x="14" y="14" width="{W-28}" height="{H-28}" fill="#fbfbf8"/>
{''.join(parts)}{side(d['left'], False)}{side(d['right'], True)}
</svg>'''


def keihanna(d):
    W, H = 1000, 380
    n = d["num"]
    nm = d["name"]
    pre = "学研" if nm.startswith("学研") and len(nm) > 3 else ""
    body = nm[len(pre):]
    t = spaced(body) if len(body) == 2 and not pre else body
    fs = fit(t, 100, 480)
    bw = text_w(t, fs) + (len(t) - 1) * 6
    x0 = W / 2 - bw / 2
    out = []
    if pre:
        out.append(f'<text x="{x0-8}" y="98" font-size="{fs*0.6}" text-anchor="end" font-weight="500">{esc(pre)}</text>')
    out.append(f'<text x="{W/2}" y="150" font-size="{fs}" text-anchor="middle" font-weight="500" letter-spacing="6">{esc(t)}</text>')
    if n:
        out.append(num(n, x0 + bw + 14, 34, 86))
    out.append(f'<text x="{W/2}" y="208" font-size="34" text-anchor="middle">{esc(kana(d))}</text>')

    def side(x, right):
        if not x:
            return ""
        xx = W - 40 if right else 40
        a = "end" if right else "start"
        s = ""
        ax = W - 60 if right else 60
        s += arrow(ax, 112, right, 20, "#1a1a1a")
        if x["num"]:
            s += num_icon(nb_num(x), (W - 156 if right else 96), 88, 60)
        p2 = "学研" if x["name"].startswith("学研") and len(x["name"]) > 3 else ""
        b2 = x["name"][len(p2):]
        tt = " ".join(b2) if len(b2) <= 3 and not p2 else b2
        f1 = fit(tt, 42, 230)
        if p2:
            pw = text_w(p2, 28)
            if right:
                s += f'<text x="{xx-text_w(tt, f1)-4}" y="192" font-size="28" text-anchor="end">{p2}</text>'
            else:
                s += f'<text x="{xx}" y="192" font-size="28">{p2}</text>'
                xx += pw + 4
        s += f'<text x="{xx}" y="192" font-size="{f1}" text-anchor="{a}" font-weight="500">{esc(tt)}</text>'
        r2 = pick_roma(x.get("roma"), True)
        s += (f'<text x="{W-40 if right else 40}" y="282" font-size="{fit(r2, 18, 230)}" text-anchor="{a}" fill="#fff" '
              f'font-weight="700">{esc(r2)}</text>')
        return s

    ro = pick_roma(d["roma"], True)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#1a1a1a">
<rect x="0" y="0" width="{W}" height="{H}" fill="#b9bab6"/>
<rect x="8" y="8" width="{W-16}" height="{H-16}" fill="#fbfbf9"/>
<rect x="8" y="246" width="{W-16}" height="54" fill="#0f5a36"/>
<rect x="8" y="300" width="{W-16}" height="22" fill="#5cb531"/>
<text x="{W/2}" y="286" font-size="{fit(ro, 36, 480, 0.66)}" text-anchor="middle" fill="#fff" font-weight="700">{esc(ro)}</text>
{''.join(out)}{side(d['left'], False)}{side(d['right'], True)}
</svg>'''


def sign(d, line):
    return keihanna(d) if line.endswith("/けいはんな線") else normal(d)
