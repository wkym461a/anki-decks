"""九州旅客鉄道。手本: ekimeihyo の JR九州の各線（在来線はほとんどの駅が同じ型）。

在来線: 白地に灰色の枠。上に大きなひらがなの駅名（字の間をあける）、その下に大文字のローマ字、
漢字（字の間をあける）。中ほどの左右に赤い細長い三角の旗（外へ向く。隣の駅がある側だけ）、
その下に隣の駅（ひらがなと大文字のローマ字）。駅番号の札は左上（鳥栖・門司などのとおり。
直通する線の番号があれば下に重ねる）。札は上が線の色で白の記号、下が白地に黒の番号の角丸。
写真の中央にある駅ごとの絵（名物の絵）と（都道府県・市）の行は、データが無いので描かない。
九州新幹線・西九州新幹線: 紺の地に白の字。ひらがな・ローマ字（小文字まじり）・漢字、左右に白い三角と隣の駅。
"""
import re

from signs import esc, pick_roma, fit, text_w, split_num, generic_num, TEMPLATE_COLOR

OPS = ["九州旅客鉄道"]
RED = "#e60012"
OWN_T = (None, "", "JR九駅番号")   # ほかの会社（市電など）の番号を借りたものは出さない


def num(n, x, y, w):
    """JR九州の番号の札（Template:JR九駅番号 の色）。ほかの形の番号は汎用の札。"""
    c = TEMPLATE_COLOR["JR九駅番号"].get(n["code"])
    if c:
        return split_num(n["code"], n["num"], c, x, y, w)
    return generic_num(n, x, y, w)


def kana_of(x):
    k = re.split(r"<br\s*/?>", x.get("kana") or "")[0].strip()
    return k or x["name"]


def roma_of(r, upper):
    return re.sub(r"[*＊]", "", pick_roma(r, upper)).strip()


def spread(text, cx, y, fs, maxw, gap, attrs=""):
    """字の間を gap（字の大きさに対する割合）あけて、中央 cx に並べる。"""
    n = len(text)
    w = n * fs + (n - 1) * fs * gap
    if w > maxw:
        fs *= maxw / w
        w = maxw
    x0 = cx - w / 2
    return "".join(f'<text x="{x0 + i * fs * (1 + gap) + fs / 2}" y="{y}" font-size="{fs}" text-anchor="middle" {attrs}>{esc(ch)}</text>'
                   for i, ch in enumerate(text))


def local(d):
    W, H = 1000, 520
    kana = kana_of(d)
    gap = {2: 1.3, 3: 0.6, 4: 0.3, 5: 0.12}.get(len(kana), 0.02)
    top = spread(kana, W / 2, 150, 120, W - 300, gap, 'font-weight="500"')
    ro = roma_of(d["roma"], True)
    nm = d["name"]
    marks = [m for m in [d["num"]] + d.get("extra", []) if m and m.get("t") in OWN_T]
    ms = "".join(num(m, 34, 34 + i * 96, 104) for i, m in enumerate(marks[:2]))

    def side(x, right):
        if not x:
            return ""
        cx = W - 230 if right else 230
        k = kana_of(x)
        r = roma_of(x.get("roma"), True)
        tri = (f'<path d="M{cx-105} 348 L{cx+95} 322 L{cx+95} 374 Z" fill="{RED}"/>' if not right else
               f'<path d="M{cx+105} 348 L{cx-95} 322 L{cx-95} 374 Z" fill="{RED}"/>')
        kg = 0.5 if len(k) <= 3 else 0.05
        return (tri + spread(k, cx, 434, 46, 360, kg, 'font-weight="500"') +
                f'<text x="{cx}" y="466" font-size="{fit(r, 24, 360, 0.66)}" text-anchor="middle">{esc(r)}</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#1a1a1a">
<rect x="3" y="3" width="{W-6}" height="{H-6}" rx="4" fill="#fdfdfb" stroke="#9a9a98" stroke-width="6"/>
{ms}{top}
<text x="{W/2}" y="208" font-size="{fit(ro, 40, 560, 0.66)}" text-anchor="middle" letter-spacing="1">{esc(ro)}</text>
{spread(nm, W/2, 262, 46, 400, 0.6 if len(nm) <= 3 else 0.15, 'font-weight="500"')}
{side(d['left'], False)}{side(d['right'], True)}
</svg>'''


def shinkansen(d):
    W, H = 1100, 380
    kana = kana_of(d)
    ro = roma_of(d["roma"], False)

    def side(x, right):
        if not x:
            return ""
        cx = W - 150 if right else 150
        k, r = kana_of(x), roma_of(x.get("roma"), False)
        tri = (f'<path d="M{cx+70} 150 L{cx-60} 126 L{cx-60} 174 Z" fill="#fff"/>' if right else
               f'<path d="M{cx-70} 150 L{cx+60} 126 L{cx+60} 174 Z" fill="#fff"/>')
        return (tri + spread(k, cx, 246, 40, 230, 0.4 if len(k) <= 3 else 0.02, 'font-weight="500" fill="#fff"') +
                f'<text x="{cx}" y="280" font-size="{fit(r, 24, 230, 0.6)}" text-anchor="middle" fill="#fff">{esc(r)}</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#fff">
<defs><linearGradient id="kb" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1d2a9c"/><stop offset="1" stop-color="#0c1466"/></linearGradient></defs>
<rect x="0" y="0" width="{W}" height="{H}" rx="6" fill="#2b2b2b"/><rect x="14" y="14" width="{W-28}" height="{H-28}" fill="url(#kb)"/>
{spread(kana, W/2, 120, 92, 640, {2: 1.0, 3: 0.5, 4: 0.25}.get(len(kana), 0.02), 'font-weight="600"')}
<text x="{W/2}" y="178" font-size="{fit(ro, 44, 560, 0.6)}" text-anchor="middle">{esc(ro)}</text>
<text x="{W/2}" y="236" font-size="{fit(d['name'], 40, 400)}" text-anchor="middle" letter-spacing="6">{esc(d['name'])}</text>
{side(d['left'], False)}{side(d['right'], True)}
</svg>'''


def sign(d, line):
    return shinkansen(d) if "新幹線" in line else local(d)
