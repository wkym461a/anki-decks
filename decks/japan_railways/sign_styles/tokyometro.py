"""東京メトロ。手本: ekimeihyo の東京地下鉄の各線（各線3枚）。

細長い型（丸ノ内線・銀座線・東西線・有楽町線）: 路線の色の枠の中に白い電照の帯。中央に駅番号の丸と駅名、
その下にひらがな（有楽町線はローマ字）。左に通ってきた側の駅（灰色の字）、右に次の駅（黒の字、小さい丸）と右向きの矢印。
案内板の上段の型（千代田線・日比谷線・南北線・半蔵門線）: 白地。中央に大きな駅番号の丸と駅名、右にひらがなと
ローマ字。左の駅は上に小さい丸とひらがな、名前、ローマ字、下に左向きの矢印（右の駅は左右を逆にして同じ形）。
帯の型（副都心線）: 上が白地で3つの駅（名前・ひらがな・ローマ字）、下が路線の色の帯で、その中に駅番号の丸。
駅番号の丸: 白地の丸に路線の色の太い輪、上に記号・下に数字（黒）。
"""
import re
from signs import esc, spaced, pick_roma, num_icon, nb_num, text_w, fit

OPS = ["東京地下鉄"]
COLOR = {"G": "#ff9500", "M": "#f62e36", "Mb": "#f62e36", "H": "#b5b5ac", "T": "#009bbf", "C": "#00bb85",
         "Y": "#c1a470", "Z": "#8f76d6", "N": "#00ac9b", "F": "#9c5e31"}
NARROW = {"丸ノ内線", "銀座線", "東西線", "有楽町線"}
BOARD = {"千代田線", "日比谷線", "南北線", "半蔵門線"}
ROMA_UNDER = {"有楽町線"}


def num(n, x, y, size):
    r = size / 2
    cx, cy = x + r, y + r
    c = COLOR.get(n["code"]) or n.get("color") or "#888"
    return (f'<g><circle cx="{cx}" cy="{cy}" r="{r*0.88}" fill="#fff" stroke="{c}" stroke-width="{r*0.2}"/>'
            f'<text x="{cx}" y="{cy-r*0.12}" font-size="{r*0.56}" text-anchor="middle" font-weight="500" fill="#111">{esc(n["code"])}</text>'
            f'<text x="{cx}" y="{cy+r*0.56}" font-size="{r*0.72}" text-anchor="middle" font-weight="500" fill="#111">{esc(n["num"])}</text></g>')


def roma(r):
    r = [re.sub(r"\{\{.*", "", x).strip() for x in (r or [])]
    return pick_roma([x for x in r if x], False)


def color_of(d):
    n = d["num"] or {}
    return COLOR.get(n.get("code", "")) or n.get("color") or "#888"


def marks(d, x, y, size, gap=6):
    """自駅の丸と、直通する他社線の駅番号（あれば）を横に並べる。幅も返す。"""
    out, w = [], 0
    for n in [d["num"]] + [e for e in d.get("extra", []) if e.get("op") != "東京地下鉄"][:2]:
        if n:
            out.append(num_icon(n, x + w, y, size))
            w += size + gap
    return "".join(out), max(w - gap, 0)


def arrow(x, y, right, s=1.0, c="#111"):
    if right:
        return f'<path d="M{x} {y} H{x+56*s} M{x+34*s} {y-22*s} L{x+58*s} {y} L{x+34*s} {y+22*s}" stroke="{c}" stroke-width="{9*s}" fill="none"/>'
    return f'<path d="M{x} {y} H{x-56*s} M{x-34*s} {y-22*s} L{x-58*s} {y} L{x-34*s} {y+22*s}" stroke="{c}" stroke-width="{9*s}" fill="none"/>'


def narrow(d, line):
    W, H = 1100, 200
    c = color_of(d)
    nm = d["name"]
    under_roma = line.split("/")[1] in ROMA_UNDER
    sub = roma(d["roma"]) if under_roma else d["kana"]
    t = spaced(nm) if len(nm) == 2 else nm
    fs = fit(t, 58, 380)
    nw = max(text_w(t, fs), text_w(sub, 24))
    mk, mw = marks(d, 0, 0, 80)
    total = mw + 16 + nw
    x0 = W / 2 - total / 2 - 20
    out = []
    if d["num"]:
        out.append(marks(d, x0, 58, 80)[0])
    cx = x0 + mw + 16 + nw / 2
    out.append(f'<text x="{cx}" y="{110}" font-size="{fs}" text-anchor="middle" font-weight="600">{esc(t)}</text>'
               f'<text x="{cx}" y="146" font-size="24" text-anchor="middle" font-weight="500">{esc(sub)}</text>')
    L, R = d["left"], d["right"]
    if L:   # 通ってきた側（灰色、札なし）
        s2 = roma(L.get("roma")) if under_roma else (L.get("kana") or "")
        f1 = fit(L["name"], 32, 200)
        out.append(f'<text x="44" y="96" font-size="{f1}" font-weight="500" fill="#a5a5a5">{esc(L["name"])}</text>'
                   f'<text x="44" y="122" font-size="16" fill="#a5a5a5">{esc(s2)}</text>')
    if R:   # 次の駅（黒、小さい丸、矢印）
        s2 = roma(R.get("roma")) if under_roma else (R.get("kana") or "")
        f1 = fit(R["name"], 32, 190)
        bw = max(text_w(R["name"], f1), text_w(s2, 16))
        xr = W - 128
        out.append(f'<text x="{xr}" y="96" font-size="{f1}" text-anchor="end" font-weight="500">{esc(R["name"])}</text>'
                   f'<text x="{xr}" y="122" font-size="16" text-anchor="end">{esc(s2)}</text>')
        if R.get("num"):
            out.append(num_icon(nb_num(R), xr - bw / 2 - 19, 130, 38))
        out.append(arrow(W - 108, 92, True))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#111">'
            f'<rect x="0" y="0" width="{W}" height="{H}" fill="{c}"/><rect x="18" y="22" width="{W-36}" height="{H-44}" fill="#fdfdfd"/>'
            + "".join(out) + "</svg>")


def board(d, line):
    W, H = 1200, 220
    nm = d["name"]
    fs = fit(nm, 76, 330)
    nw = text_w(nm, fs)
    ro = roma(d["roma"])
    f2 = fit(ro, 44, 300)
    rw = max(text_w(ro, f2, 0.6), text_w(d["kana"], 24))
    ms = 104
    mk, mw = marks(d, 0, 0, ms)
    total = mw + 20 + nw + 24 + rw
    room = W - 2 * 250   # 左右の隣の駅に重ならないように
    if total > room:
        k = room / total
        fs, f2, ms = fs * k, f2 * k, ms * max(k, 0.8)
        nw, rw = text_w(nm, fs), max(text_w(ro, f2, 0.6), text_w(d["kana"], 24 * k))
        mk, mw = marks(d, 0, 0, ms)
        total = mw + 20 + nw + 24 + rw
    x0 = W / 2 - total / 2
    out = [marks(d, x0, 90 - ms / 2, ms)[0] if d["num"] else ""]
    xn = x0 + mw + 20
    out.append(f'<text x="{xn}" y="122" font-size="{fs}" font-weight="600">{esc(nm)}</text>')
    xr = xn + nw + 24
    out.append(f'<text x="{xr}" y="68" font-size="{min(24, f2*0.6)}" font-weight="500">{esc(d["kana"])}</text>'
               f'<text x="{xr}" y="120" font-size="{f2}" font-weight="600">{esc(ro)}</text>')

    def side(x, right):
        if not x:
            return ""
        k = x.get("kana") or ""
        r2 = roma(x.get("roma"))
        f1 = fit(x["name"], 34, 220)
        b = num_icon(nb_num(x), 0, 0, 40) if x.get("num") else ""
        if not right:
            g = f'<g transform="translate(34,20)">{b}</g>' if b else ""
            return (g + f'<text x="{82 if b else 34}" y="48" font-size="16" font-weight="500">{esc(k)}</text>'
                    f'<text x="34" y="96" font-size="{f1}" font-weight="600">{esc(x["name"])}</text>'
                    f'<text x="34" y="122" font-size="16">{esc(r2)}</text>' + arrow(94, 168, False, 0.9))
        g = f'<g transform="translate({W-74},20)">{b}</g>' if b else ""
        return (g + f'<text x="{W-82 if b else W-34}" y="48" font-size="16" font-weight="500" text-anchor="end">{esc(k)}</text>'
                f'<text x="{W-34}" y="96" font-size="{f1}" font-weight="600" text-anchor="end">{esc(x["name"])}</text>'
                f'<text x="{W-34}" y="122" font-size="16" text-anchor="end">{esc(r2)}</text>' + arrow(W - 94, 168, True, 0.9))

    out.append(side(d["left"], False))
    out.append(side(d["right"], True))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#222">'
            f'<rect x="0" y="0" width="{W}" height="{H}" fill="#8a8a8a"/><rect x="8" y="8" width="{W-16}" height="{H-16}" fill="#fafafa"/>'
            f'<rect x="8" y="{H-14}" width="{W-16}" height="6" fill="#bdbdbd"/>'
            + "".join(out) + "</svg>")


def band(d, line):
    W, H = 1100, 270
    c = color_of(d)
    out = []

    nm = d["name"]
    t = spaced(nm) if len(nm) == 2 else nm
    out.append(f'<text x="{W/2}" y="84" font-size="{fit(t, 50, 340)}" text-anchor="middle" font-weight="600">{esc(t)}</text>'
               f'<text x="{W/2}" y="112" font-size="20" text-anchor="middle">{esc(d["kana"])}</text>'
               f'<text x="{W/2}" y="138" font-size="22" text-anchor="middle" font-weight="600">{esc(roma(d["roma"]))}</text>')
    mk, mw = marks(d, 0, 0, 62)
    if d["num"]:
        out.append(marks(d, W / 2 - mw / 2, 172, 62)[0])
    L, R = d["left"], d["right"]
    if L:
        out.append(f'<text x="60" y="88" font-size="{fit(L["name"], 32, 250)}" font-weight="500" fill="#555">{esc(L["name"])}</text>'
                   f'<text x="60" y="112" font-size="16" fill="#555">{esc(L.get("kana") or "")}</text>'
                   f'<text x="60" y="136" font-size="17" font-weight="600" fill="#555">{esc(roma(L.get("roma")))}</text>')
    if R:
        f1 = fit(R["name"], 32, 230)
        cx = W - 210
        out.append(f'<text x="{cx}" y="88" font-size="{f1}" text-anchor="middle" font-weight="500">{esc(R["name"])}</text>'
                   f'<text x="{cx}" y="112" font-size="16" text-anchor="middle">{esc(R.get("kana") or "")}</text>'
                   f'<text x="{cx}" y="136" font-size="17" text-anchor="middle" font-weight="600">{esc(roma(R.get("roma")))}</text>'
                   + arrow(W - 104, 90, True, 0.8))
        if R.get("num"):
            out.append(num_icon(nb_num(R), cx - 24, 180, 48))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#111">'
            f'<rect x="0" y="0" width="{W}" height="{H}" rx="4" fill="#c8c6c0"/><rect x="16" y="16" width="{W-32}" height="{H-32}" fill="#fbfbfb"/>'
            f'<rect x="16" y="158" width="{W-32}" height="{H-174}" fill="{c}"/>'
            + "".join(out) + "</svg>")


def sign(d, line):
    ln = line.split("/")[1]
    if ln in NARROW:
        return narrow(d, line)
    if ln in BOARD:
        return board(d, line)
    return band(d, line)
