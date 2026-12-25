"""名古屋鉄道。手本: ekimeihyo の名鉄の各線（どの線も同じ型）。

白地に灰色の縁。左上に名鉄のマーク、中央に駅名・ひらがな・大文字のローマ字、右上に駅番号の札。
その下に青緑・赤・紺の3色の斜めの帯、下の左右に隣の駅（名前の横に小さい札、下に大文字のローマ字）。
"""
from signs import esc, spaced, pick_roma, num_icon, nb_num, logo

OPS = ["名古屋鉄道"]
COLOR = {"NH": "#ce1929", "TK": "#ce1929", "GN": "#6558a5", "MU": "#6558a5", "MY": "#9aab43", "TT": "#9aab43",
         "TA": "#0072bc", "KC": "#00aeef", "TB": "#f15921", "BS": "#f15921", "TH": "#d09927", "IY": "#07914b",
         "KG": "#07914b", "HM": "#07914b", "KM": "#ef59a1", "ST": "#802990", "CH": "#6c6d70"}


def num(n, x, y, w):
    """路線の色の角丸の札。上に白の記号、下は白地に黒の数字。"""
    c = COLOR.get(n["code"], "#888")
    h = w * 0.9
    r = w * 0.12
    sw = w * 0.06
    return (f'<g transform="translate({x},{y})"><rect x="{sw/2}" y="{sw/2}" width="{w-sw}" height="{h-sw}" rx="{r}" fill="{c}"/>'
            f'<rect x="{sw*1.6}" y="{h*0.47}" width="{w-sw*3.2}" height="{h*0.53-sw*1.6}" rx="{r*0.5}" fill="#fff"/>'
            f'<text x="{w/2}" y="{h*0.4}" font-size="{w*0.4}" fill="#fff" text-anchor="middle" font-weight="700">{esc(n["code"])}</text>'
            f'<text x="{w/2}" y="{h*0.88}" font-size="{w*0.42}" fill="#111" text-anchor="middle" font-weight="700">{esc(n["num"])}</text></g>')


def sign(d, line):
    W, H = 960, 400
    mark = logo("Meitetsu logomark 2.svg")

    def side(x, right):
        if not x:
            return ""
        nm = esc(x["name"])
        ro = esc(pick_roma(x.get("roma"), True))
        fs = 34
        tw = fs * len(x["name"])
        if not right:
            b = num_icon(nb_num(x), 46 + tw + 10, 293, 40) if x["num"] else ""
            return (f'<text x="46" y="328" font-size="{fs}" font-weight="500">{nm}</text>{b}'
                    f'<text x="46" y="364" font-size="22" letter-spacing="1">{ro}</text>')
        b = num_icon(nb_num(x), W - 46 - tw - 50, 293, 40) if x["num"] else ""
        return (f'<text x="{W-46}" y="328" font-size="{fs}" text-anchor="end" font-weight="500">{nm}</text>{b}'
                f'<text x="{W-46}" y="364" font-size="22" text-anchor="end" letter-spacing="1">{ro}</text>')

    n = d["num"]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#1b1b1b">
<rect x="4" y="4" width="{W-8}" height="{H-8}" rx="6" fill="#fff" stroke="#c9c9c4" stroke-width="8"/>
{f'<image href="{mark}" x="40" y="34" width="64" height="64"/>' if mark else ''}
<text x="{W/2}" y="128" font-size="104" text-anchor="middle" font-weight="600" letter-spacing="6">{esc(spaced(d['name']))}</text>
<text x="{W/2}" y="176" font-size="36" text-anchor="middle" font-weight="500">{esc(d['kana'])}</text>
<text x="{W/2}" y="224" font-size="40" text-anchor="middle" font-weight="500" letter-spacing="2">{esc(pick_roma(d['roma'], True))}</text>
{num_icon(n, W-150, 30, 104) if n else ''}
<path d="M30 270 L62 248 H360 L345 270 Z" fill="#00a29a"/><path d="M345 270 L360 248 H560 L545 270 Z" fill="#e60012"/><path d="M545 270 L560 248 H{W-30} L{W-62} 270 Z" fill="#1d2088"/>
{side(d['left'], False)}{side(d['right'], True)}
</svg>'''
