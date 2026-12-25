"""阪急電鉄。手本: ekimeihyo の阪急の各線（どの線も同じ型）。

紺の地に銀色の角の丸い縁。上に大きな白のひらがな、その下に漢字、ローマ字。右に駅番号の丸
（白地に路線の色の輪、「HK」と数字も路線の色）。白い細い線の下に隣の駅（左は赤い矢印・札・名前、
右は札・名前・赤い矢印。名前はひらがな、その下に小さいローマ字）。
ローマ字は多くの線で小文字まじり。箕面線は古い型の大文字が多い。
"""
from signs import esc, pick_roma, num_icon, nb_num, text_w, fit, generic_num

OPS = ["阪急電鉄"]
LINE_COLOR = {"神戸線": "#007ac4", "今津線": "#007ac4", "伊丹線": "#007ac4", "甲陽線": "#007ac4", "神戸高速線": "#007ac4",
              "宝塚線": "#f26627", "箕面線": "#f26627", "京都線": "#31b781", "千里線": "#31b781", "嵐山線": "#31b781"}
UPPER = {"阪急電鉄/箕面線"}


def num(n, x, y, size):
    """白地の丸に路線の色の輪。上に小さい「HK」、下に大きい数字（どちらも路線の色）。"""
    if n["code"] != "HK":
        return generic_num(n, x, y, size)
    c = n.get("color") or by_number(n["num"])
    r = size / 2
    cx, cy = x + r, y + r
    return (f'<g><circle cx="{cx}" cy="{cy}" r="{r*0.92}" fill="#fff" stroke="{c}" stroke-width="{r*0.13}"/>'
            f'<text x="{cx}" y="{cy-r*0.2}" font-size="{r*0.5}" text-anchor="middle" font-weight="500" fill="{c}">HK</text>'
            f'<text x="{cx}" y="{cy+r*0.58}" font-size="{r*0.86}" text-anchor="middle" font-weight="500" fill="{c}">{esc(n["num"])}</text></g>')


def by_number(num):
    """色の分からない隣の駅の札: 番号の範囲で線の色を決める（41〜59 宝塚線・箕面線、60〜 京都線系統、ほかは神戸線系統）。"""
    k = int("".join(c for c in num if c.isdigit()) or 0)
    return "#f26627" if 41 <= k <= 59 else "#31b781" if k >= 60 else "#007ac4"


def kana(x):
    return (x.get("kana") or "").split("<br")[0]


def arrow(x, y, right, s=26):
    """赤い矢じり（白い細い縁）。"""
    k = 1 if right else -1
    return (f'<path d="M{x+k*s} {y} L{x-k*s*0.9} {y-s*0.85} L{x-k*s*0.35} {y} L{x-k*s*0.9} {y+s*0.85} Z" '
            f'fill="#e8292f" stroke="#fff" stroke-width="2"/>')


def sign(d, line):
    W, H = 940, 470
    up = line in UPPER
    n = d["num"]
    if n and not n.get("color"):
        n = dict(n, color=LINE_COLOR.get(line.split("/")[1], "#007ac4"))
    k = kana(d)
    fk = fit(k, 84, W - 260)
    ro = pick_roma(d["roma"], up)
    if not up:
        ro = ro[:1].upper() + ro[1:]
    fr = fit(ro, 40, W - 300)
    nm = d["name"]
    tn = " ".join(nm) if len(nm) <= 4 else nm
    fn = fit(tn, 50, W - 300)
    bw = max(text_w(tn, fn), text_w(ro, fr, 0.55))
    mx = min(W / 2 + bw / 2 + 36, W - 140)

    def side(x, right):
        if not x:
            return ""
        t = kana(x) or x["name"]
        r2 = pick_roma(x.get("roma"), up)
        f1 = fit(t, 34, 260)
        f2 = fit(r2, 18, 260)
        m = 54
        if not right:
            s = arrow(64, 362, False)
            nx = 104
            if x["num"]:
                s += num_icon(nb_num(x), nx, 335, m)
                nx += m + 10
            return (s + f'<text x="{nx}" y="364" font-size="{f1}" fill="#fff" font-weight="500">{esc(t)}</text>'
                    f'<text x="{nx}" y="390" font-size="{f2}" fill="#fff">{esc(r2)}</text>')
        s = arrow(W - 64, 362, True)
        ex = W - 104
        w = max(text_w(t, f1), text_w(r2, f2, 0.55))
        if x["num"]:
            s += num_icon(nb_num(x), ex - w - 10 - m, 335, m)
        return (s + f'<text x="{ex}" y="364" font-size="{f1}" fill="#fff" text-anchor="end" font-weight="500">{esc(t)}</text>'
                f'<text x="{ex}" y="390" font-size="{f2}" fill="#fff" text-anchor="end">{esc(r2)}</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#fff">
<defs><linearGradient id="hkbg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2b3366"/><stop offset="1" stop-color="#181d45"/></linearGradient>
<linearGradient id="hkfr" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#e4e4e2"/><stop offset="1" stop-color="#a9aaa6"/></linearGradient></defs>
<rect x="0" y="0" width="{W}" height="{H}" rx="46" fill="url(#hkfr)"/>
<rect x="16" y="16" width="{W-32}" height="{H-32}" rx="34" fill="url(#hkbg)"/>
<text x="{W/2}" y="118" font-size="{fk}" text-anchor="middle" font-weight="500" letter-spacing="4">{esc(k)}</text>
<text x="{W/2}" y="186" font-size="{fn}" text-anchor="middle" font-weight="700">{esc(tn)}</text>
<text x="{W/2}" y="240" font-size="{fr}" text-anchor="middle" letter-spacing="1">{esc(ro)}</text>
{num(n, mx, 150, 96) if n else ''}
<rect x="80" y="270" width="{W-160}" height="3" fill="#fff"/>
{side(d['left'], False)}{side(d['right'], True)}
</svg>'''
