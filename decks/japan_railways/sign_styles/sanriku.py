"""三陸鉄道。手本: ekimeihyo の三陸鉄道 リアス線（盛・津軽石・久慈。どの駅も同じ型）。

白い板に細い灰色の縁。中央に大きな太い黒の駅名、その下の左にひらがな、右に大文字のローマ字。
横の細い線と中央の縦の線で下を左右に分け、それぞれに隣の駅の名前と大文字のローマ字、外側の端に
黒い矢印。駅番号は無い。
実物の左上の会社のロゴ（Commons に無い）、駅の愛称・写真・QR コードは載せない。
"""
from signs import esc, pick_roma, fit

OPS = ["三陸鉄道"]


def num(n, x, y, size):
    """三陸鉄道に駅番号は無い（呼ばれたときのための控えめな丸）。"""
    r = size / 2
    return (f'<g><circle cx="{x+r}" cy="{y+r}" r="{r*0.9}" fill="#fff" stroke="#333" stroke-width="{r*0.12}"/>'
            f'<text x="{x+r}" y="{y+r*1.3}" font-size="{r*0.8}" text-anchor="middle" font-weight="700">{esc(n["num"])}</text></g>')


def kana(x):
    return (x.get("kana") or "").split("<br")[0]


def arrow(x, y, right):
    k = 1 if right else -1
    return (f'<path d="M{x-k*20} {y} H{x+k*6} M{x+k*6} {y-11} L{x+k*22} {y} L{x+k*6} {y+11} Z" '
            f'stroke="#1a1a1a" stroke-width="7" fill="#1a1a1a" stroke-linejoin="miter"/>')


def sign(d, line):
    W, H = 900, 620
    nm = d["name"]
    t = " ".join(nm) if len(nm) == 2 else nm
    fs = fit(t, 170, W - 160)
    k = kana(d)
    ro = pick_roma(d["roma"], True)
    fk = fit(k, 46, 330)
    fr = fit(ro, 46, 330, 0.66)

    def side(x, right):
        if not x:
            return ""
        cx = W * 0.73 if right else W * 0.27
        n2 = x["name"]
        t2 = "　".join(n2) if len(n2) == 2 else n2
        r2 = pick_roma(x.get("roma"), True)
        return (f'<text x="{cx}" y="500" font-size="{fit(t2, 42, 330)}" text-anchor="middle" font-weight="500">{esc(t2)}</text>'
                f'<text x="{cx}" y="546" font-size="{fit(r2, 21, 330, 0.66)}" text-anchor="middle">{esc(r2)}</text>'
                + arrow(W - 62 if right else 62, 522, right))

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#1a1a1a">
<rect x="2" y="2" width="{W-4}" height="{H-4}" rx="6" fill="#fbfbfa" stroke="#c4c4c0" stroke-width="4"/>
<text x="{W/2}" y="300" font-size="{fs}" text-anchor="middle" font-weight="800" letter-spacing="4">{esc(t)}</text>
<text x="{W*0.32}" y="392" font-size="{fk}" text-anchor="middle" font-weight="500">{esc(k)}</text>
<text x="{W*0.70}" y="392" font-size="{fr}" text-anchor="middle" font-weight="500" letter-spacing="1">{esc(ro)}</text>
<path d="M70 440 H{W-70}" stroke="#333" stroke-width="3"/>
<path d="M{W/2} 440 V575" stroke="#333" stroke-width="3"/>
{side(d['left'], False)}{side(d['right'], True)}
</svg>'''
