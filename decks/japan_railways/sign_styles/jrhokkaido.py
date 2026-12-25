"""北海道旅客鉄道。手本: ekimeihyo の JR北海道の各線（在来線はどの線も同じ型）。

在来線: 灰色の金属の枠に白地。上に大きな太いひらがなの駅名、その下に漢字（字の間をあける）、
右上に駅番号の丸い札。その下に萌黄色の帯（両端がとがり、端の近くに白い丸。とがるのは隣の駅が
ある側だけ）、帯の中に白の小文字まじりのローマ字。帯の下の左右に隣の駅（黒のひらがなとローマ字）。
会社のロゴは在来線の駅名標には無い。
北海道新幹線: 横に長い白地。ひらがな・漢字の下に、左が濃く右が明るい緑の帯と白のローマ字、
隣の駅の方へ向く「＞＞＞」、その下に隣の駅。右上に緑の JR北海道のマーク。
"""
import re

from signs import esc, spaced, pick_roma, logo, fit, text_w

OPS = ["北海道旅客鉄道"]
GREEN = "#6dbf1f"
CODE = {"A": "#e60012", "H": "#0072bc", "S": "#0072bc", "AP": "#0072bc", "G": "#00a54f", "W": "#954a35",
        "B": "#954a35", "K": "#00a5e3", "T": "#e8a200", "F": "#a74ea0", "Y": "#00a5e3"}


def num(n, x, y, size):
    """白い丸に路線の色の輪。上に記号、下に番号（どちらも黒）。札幌は番号だけ。"""
    r = size / 2
    cx, cy = x + r, y + r
    c = n.get("color") or CODE.get(n["code"], "#555")
    ring = f'<circle cx="{cx}" cy="{cy}" r="{r*0.9}" fill="#fff" stroke="{c}" stroke-width="{r*0.16}"/>'
    if not n["code"]:
        return (f'<g>{ring}<text x="{cx}" y="{cy+r*0.3}" font-size="{r*0.86}" text-anchor="middle" '
                f'font-weight="700" fill="#111">{esc(n["num"])}</text></g>')
    cf = r * (0.74 if len(n["code"]) == 1 else 0.6)
    return (f'<g>{ring}<text x="{cx}" y="{cy-r*0.08}" font-size="{cf}" text-anchor="middle" font-weight="700" fill="#111">{esc(n["code"])}</text>'
            f'<text x="{cx}" y="{cy+r*0.62}" font-size="{r*0.74}" text-anchor="middle" font-weight="700" fill="#111">{esc(n["num"])}</text></g>')


def kana_of(x):
    k = re.split(r"<br\s*/?>", x.get("kana") or "")[0].strip()
    return k or x["name"]


def roma_of(r):
    return re.sub(r"[*＊]", "", pick_roma(r, False)).strip()


def local(d):
    W, H = 1000, 500
    n = d["num"] if d["num"] and d["num"].get("t") in (None, "駅番号c") else None
    kana = kana_of(d)
    # ひらがな: 3文字までは大きくあける
    fs = 124
    ls = {1: 0, 2: fs * 1.2, 3: fs * 0.55, 4: fs * 0.25}.get(len(kana), 0)
    kw = len(kana) * fs + (len(kana) - 1) * ls
    maxw = W - 2 * 70 if len(kana) <= 4 else W - 2 * 110
    if kw > maxw:
        fs, ls, kw = fs * maxw / kw, ls * maxw / kw, maxw
    kx = W / 2 - kw / 2
    ktxt = "".join(f'<text x="{kx + i*(fs+ls) + fs/2}" y="{48 + fs*0.9}" font-size="{fs}" font-weight="700" '
                   f'text-anchor="middle">{esc(ch)}</text>' for i, ch in enumerate(kana))
    nm = d["name"]
    nfs = 62
    nls = {2: nfs * 1.0, 3: nfs * 0.45}.get(len(nm), nfs * 0.1)
    nw = len(nm) * nfs + (len(nm) - 1) * nls
    nx = W / 2 - nw / 2
    ntxt = "".join(f'<text x="{nx + i*(nfs+nls) + nfs/2}" y="252" font-size="{nfs}" font-weight="600" '
                   f'text-anchor="middle">{esc(ch)}</text>' for i, ch in enumerate(nm))
    ro = roma_of(d["roma"])
    rf = fit(ro, 52, 620, 0.6)
    # 帯: 隣の駅がある側だけとがる
    y0, y1 = 282, 346
    ym = (y0 + y1) / 2
    xl, xr = 40, W - 40
    lp = f"M{xl+40} {y0} L{xl} {ym} L{xl+40} {y1}" if d["left"] else f"M{xl+40} {y0} L{xl+40} {y1}"
    rp = f"L{xr-40} {y1} L{xr} {ym} L{xr-40} {y0} Z" if d["right"] else f"L{xr-40} {y1} L{xr-40} {y0} Z"
    band = (f'<path d="{lp} {rp}" fill="{GREEN}"/>'
            f'<circle cx="{xl+88}" cy="{ym}" r="22" fill="#fff"/><circle cx="{xr-88}" cy="{ym}" r="22" fill="#fff"/>'
            f'<text x="{W/2}" y="{ym+rf*0.36}" font-size="{rf}" text-anchor="middle" font-weight="500" fill="#fff">{esc(ro)}</text>')

    def side(x, right):
        if not x:
            return ""
        k = kana_of(x)
        r = roma_of(x.get("roma"))
        f1 = fit(k, 50, 420)
        f2 = fit(r, 28, 420, 0.6)
        if right:
            return (f'<text x="{W-58}" y="410" font-size="{f1}" text-anchor="end" font-weight="500">{esc(k)}</text>'
                    f'<text x="{W-58}" y="446" font-size="{f2}" text-anchor="end" fill="#444">{esc(r)}</text>')
        return (f'<text x="58" y="410" font-size="{f1}" font-weight="500">{esc(k)}</text>'
                f'<text x="58" y="446" font-size="{f2}" font-weight="600">{esc(r)}</text>')

    mark = num(n, W - 176, 150, 124) if n else ""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#111">
<rect x="0" y="0" width="{W}" height="{H}" rx="6" fill="#8d9298"/><rect x="16" y="16" width="{W-32}" height="{H-32}" fill="#fcfcf8"/>
{ktxt}{ntxt}{mark}{band}{side(d['left'], False)}{side(d['right'], True)}
</svg>'''


def shinkansen(d):
    W, H = 1400, 400
    kana = kana_of(d)
    fs = fit(kana, 96, 800)
    mark = logo("JR logo (hokkaido).svg")
    ro = roma_of(d["roma"])
    y0, y1 = 222, 290
    ym = (y0 + y1) / 2
    to_right = bool(d["right"]) or not d["left"]

    def chev(x0, dirn):
        return "".join(f'<path d="M{x0 + dirn*i*34} {y0+6} L{x0 + dirn*(i*34+30)} {ym} L{x0 + dirn*i*34} {y1-6}" '
                       f'stroke="{GREEN}" stroke-width="12" fill="none" stroke-linejoin="miter"/>' for i in range(3))
    if to_right:
        grad = '<linearGradient id="hg" x1="0" x2="1"><stop offset="0" stop-color="#0b1a05"/><stop offset="0.45" stop-color="#4ea818"/><stop offset="1" stop-color="#7fd22a"/></linearGradient>'
        band = f'<rect x="40" y="{y0}" width="{W-220}" height="{y1-y0}" fill="url(#hg)"/>' + chev(W - 168, 1)
    else:
        grad = '<linearGradient id="hg" x1="1" x2="0"><stop offset="0" stop-color="#0b1a05"/><stop offset="0.45" stop-color="#4ea818"/><stop offset="1" stop-color="#7fd22a"/></linearGradient>'
        band = f'<rect x="180" y="{y0}" width="{W-220}" height="{y1-y0}" fill="url(#hg)"/>' + chev(168, -1)

    def side(x, right):
        if not x:
            return ""
        k, r = kana_of(x), roma_of(x.get("roma"))
        xx, a = (W - 150, "end") if right else (150, "start")
        return (f'<text x="{xx}" y="332" font-size="{fit(k, 40, 420)}" text-anchor="{a}" font-weight="500">{esc(k)}</text>'
                f'<text x="{xx}" y="368" font-size="{fit(r, 28, 420, 0.6)}" text-anchor="{a}">{esc(r)}</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#111">
<defs>{grad}</defs>
<rect x="0" y="0" width="{W}" height="{H}" fill="#1e1e1e"/><rect x="16" y="16" width="{W-32}" height="{H-32}" fill="#fcfcfc"/>
{f'<image href="{mark}" x="{W-150}" y="40" width="100" height="54"/>' if mark else ''}
<text x="{W/2}" y="{36+fs*0.92}" font-size="{fs}" text-anchor="middle" font-weight="600">{esc(kana)}</text>
<text x="{W/2}" y="194" font-size="{fit(d['name'], 50, 700)}" text-anchor="middle" font-weight="500">{esc(d['name'])}</text>
{band}<text x="{W/2 - (40 if to_right else -40)}" y="{ym+20}" font-size="{fit(ro, 54, 800, 0.6)}" text-anchor="middle" fill="#fff">{esc(ro)}</text>
{side(d['left'], False)}{side(d['right'], True)}
</svg>'''


def sign(d, line):
    return shinkansen(d) if "新幹線" in line else local(d)
