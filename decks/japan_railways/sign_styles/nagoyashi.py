"""名古屋市営地下鉄。手本: ekimeihyo の名古屋市交通局の各線。

東山線・名城線・名港線・鶴舞線は黒い吊り下げ型（黒地に白の駅名とローマ字、左に駅番号の丸、
路線の色の帯、下の白地に隣の駅と右向きの矢印。右の駅にだけ小さい丸）。
桜通線・上飯田線は壁の細長い型（白地、上下に路線の色の帯、中央に駅番号の丸と駅名、左右に隣の駅）。
"""
from signs import esc, spaced, pick_roma, num_icon, nb_num, text_w, fit

OPS = ["名古屋市"]
COLOR = {"H": "#FAB123", "M": "#7e57a5", "E": "#B074D6", "T": "#009BBF", "S": "#C92F44", "K": "#E85298"}
WALL = {"名古屋市/桜通線", "名古屋市/上飯田線"}


def num(n, x, y, size):
    """白地の丸に路線の色の輪、上に記号・下に数字（黒）。"""
    r = size / 2
    cx, cy = x + r, y + r
    c = n.get("color") or COLOR.get(n["code"], "#888")
    return (f'<g><circle cx="{cx}" cy="{cy}" r="{r*0.9}" fill="#fff" stroke="{c}" stroke-width="{r*0.18}"/>'
            f'<text x="{cx}" y="{cy-r*0.1}" font-size="{r*0.74}" text-anchor="middle" font-weight="700" fill="#111">{esc(n["code"])}</text>'
            f'<text x="{cx}" y="{cy+r*0.6}" font-size="{r*0.74}" text-anchor="middle" font-weight="700" fill="#111">{esc(n["num"])}</text></g>')


def color_of(d):
    n = d["num"] or {}
    return n.get("color") or COLOR.get(n.get("code", ""), "#888")


def black(d):
    W, H = 900, 540
    n = d["num"]
    c = color_of(d)
    nm = d["name"]

    def side(x, right):
        if not x:
            return ""
        t = spaced(x["name"])
        ro = pick_roma(x.get("roma"), False)
        f1 = fit(t, 40, 300)
        f2 = fit(ro, 24, 300)
        if not right:
            return (f'<text x="56" y="432" font-size="{f1}" font-weight="500">{esc(t)}</text>'
                    f'<text x="56" y="466" font-size="{f2}">{esc(ro)}</text>')
        w = max(text_w(t, f1), text_w(ro, f2))
        b = num_icon(nb_num(x), W - 56 - w - 58, 414, 48) if x["num"] else ""
        return (f'{b}<text x="{W-56}" y="432" font-size="{f1}" text-anchor="end" font-weight="500">{esc(t)}</text>'
                f'<text x="{W-56}" y="466" font-size="{f2}" text-anchor="end">{esc(ro)}</text>')

    fs = 120 if len(nm) <= 3 else 104 if len(nm) == 4 else 88
    txt = esc(" ".join(nm)) if len(nm) <= 3 else esc(nm)
    ex = "".join(num_icon(e, W / 2 + 40 + fs * len(nm) / 2 + (fs * 0.5 if len(nm) <= 3 else 0) + 10, 72, 84)
                 for e in d.get("extra", [])[:1])
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#111">
<rect x="0" y="0" width="{W}" height="{H}" fill="#9a9a96"/><rect x="14" y="14" width="{W-28}" height="{H-28}" fill="#2a2a2a"/>
<rect x="30" y="30" width="{W-60}" height="{H-60}" fill="#1e1e1e"/>
{num_icon(n, 106, 96, 88) if n else ''}
<text x="{W/2+40}" y="190" font-size="{fs}" text-anchor="middle" font-weight="500" fill="#fff">{txt}</text>{ex}
<text x="{W/2+40}" y="262" font-size="62" text-anchor="middle" fill="#fff">{esc(pick_roma(d['roma'], False))}</text>
<rect x="30" y="300" width="{W-60}" height="38" fill="{c}"/>
<rect x="30" y="338" width="{W-60}" height="172" fill="#f4f4f2"/>
<path d="M{W/2-40} 422 H{W/2+30} M{W/2+8} 400 L{W/2+32} 422 L{W/2+8} 444" stroke="#111" stroke-width="8" fill="none"/>
{side(d['left'], False)}{side(d['right'], True)}
</svg>'''


def wall(d):
    W, H = 1100, 230
    n = d["num"]
    c = color_of(d)

    def side(x, right):
        if not x:
            return ""
        t = esc(x["name"])
        ro = esc(pick_roma(x.get("roma"), False))
        w = max(text_w(x["name"], 26), text_w(pick_roma(x.get("roma"), False), 16))
        b = num_icon(nb_num(x), W - 150 - w - 52, 92, 44) if right and x["num"] else ""
        if right:
            return (f'{b}<text x="{W-150}" y="112" font-size="26" text-anchor="end" font-weight="500">{t}</text>'
                    f'<text x="{W-150}" y="136" font-size="16" text-anchor="end">{ro}</text>'
                    f'<path d="M{W-136} 112 H{W-92} M{W-110} 96 L{W-90} 112 L{W-110} 128" stroke="#111" stroke-width="5" fill="none"/>')
        return (f'<text x="60" y="112" font-size="26" font-weight="500" fill="#555">{t}</text>'
                f'<text x="60" y="136" font-size="16" fill="#555">{ro}</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#111">
<rect x="0" y="0" width="{W}" height="{H}" fill="{c}"/>
<rect x="24" y="40" width="{W-48}" height="{H-80}" rx="10" fill="#f6f6f6"/>
{num_icon(n, W/2-210, 62, 104) if n else ''}
<text x="{W/2+40}" y="122" font-size="66" text-anchor="middle" font-weight="500">{esc(d['name'])}</text>
<text x="{W/2+40}" y="160" font-size="28" text-anchor="middle">{esc(pick_roma(d['roma'], False))}</text>
{side(d['left'], False)}{side(d['right'], True)}
</svg>'''


def sign(d, line):
    return wall(d) if line in WALL else black(d)
