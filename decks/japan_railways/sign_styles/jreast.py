"""JR東日本。手本: ekimeihyo の JR東日本の各線（東京駅の東北線・東海道線・中央線・総武線・京葉線、山手線ほか）。

在来線（ほぼ全線）: 白地の電照の駅名標。上段の中央に太い駅名（2字は大きくあける）、その下にひらがな。
駅名の左に駅番号の札（大きな駅は上に黒地に白の3文字の略号）。中段は JR の緑の帯で、右端だけが矢印
（片側にしか隣の駅が無い駅では、そちら向き）。帯の中央に路線の色の四角、帯の上に白で隣の駅の名前。
下段の中央に駅名のローマ字（太字）、左右に隣の駅のローマ字と、その外側に小さい駅番号の札。
（中国語・韓国語の表記と「山区」などの特定都区市内の印はデータが無いので描かない。）
新幹線: 同じ型で帯がやや明るい緑、中央の四角と駅番号が無い。
八戸線・釜石線・日光線・小海線は、手本の3枚の多くがその線だけの絵入りの駅名標なので、絵を除いた形で描く。
"""
import re
from signs import esc, spaced, pick_roma, num_icon, nb_num, text_w, fit

OPS = ["東日本旅客鉄道"]
GREEN = "#13893f"
SHINKANSEN_GREEN = "#4fb648"
# 駅番号の無い線の、帯の中央の四角の色（手本の写真で見えた色。分からない線は四角を描かない）
LINE_COLOR = {
    "東北線": "#f0742a", "奥羽線": "#f0742a", "両毛線": "#f5c200", "烏山線": "#ec6a2c", "鹿島線": "#ec6a2c",
    "東金線": "#ec6a2c", "大船渡線": "#ec6a2c", "久留里線": "#38b4b0", "内房線": "#00a0de", "外房線": "#e60033",
    "川越線": "#00ac9a", "八高線": "#a8a39d", "相模線": "#009793", "仙石線": "#1a9ad6", "石巻線": "#1d6fb8",
    "弥彦線": "#a0328c", "米坂線": "#ef8fb8", "越後線": "#ef6fa0", "白新線": "#ef6fa0", "大糸線": "#a05aa0",
    "田沢湖線": "#b1408e", "北上線": "#8c3c96", "飯山線": "#1d6fb8", "水戸線": "#1d6fb8", "左沢線": "#1d6fb8",
    "花輪線": "#e60033", "磐越西線": "#e5004f", "磐越東線": "#d8457a",
}


def num(n, x, y, size, tlc=None):
    """角丸の四角に路線の色の太い縁、上に記号・下に数字（黒）。tlc があれば上に黒地に白の3文字の札。"""
    c = n.get("color") or "#888"
    s = size
    body = (f'<rect x="{x+s*0.05}" y="{{y0}}" width="{s*0.9}" height="{s*0.9}" rx="{s*0.14}" fill="#fff" stroke="{c}" stroke-width="{s*0.1}"/>'
            f'<text x="{x+s/2}" y="{{y1}}" font-size="{s*0.3}" text-anchor="middle" font-weight="500" fill="#111">{esc(n["code"])}</text>'
            f'<text x="{x+s/2}" y="{{y2}}" font-size="{s*0.42}" text-anchor="middle" font-weight="500" fill="#111">{esc(n["num"])}</text>')
    if not tlc:
        return "<g>" + body.format(y0=y + s * 0.05, y1=y + s * 0.4, y2=y + s * 0.8) + "</g>"
    t = s * 0.3   # 略号の札の高さ
    return (f'<g><rect x="{x}" y="{y}" width="{s}" height="{s+t}" rx="{s*0.16}" fill="#111"/>'
            f'<text x="{x+s/2}" y="{y+t*0.86}" font-size="{t*0.86}" text-anchor="middle" font-weight="700" fill="#fff">{esc(tlc)}</text>'
            f'<rect x="{x+s*0.06}" y="{y+t}" width="{s*0.88}" height="{s*0.94}" rx="{s*0.12}" fill="#fff"/>'
            + body.format(y0=y + t + s * 0.08, y1=y + t + s * 0.42, y2=y + t + s * 0.82) + "</g>")


def roma(r, upper=False):
    r = [re.sub(r"\{\{.*", "", x).strip() for x in (r or [])]
    return pick_roma([x for x in r if x], upper)


def name_text(nm):
    return spaced(nm, "　") if len(nm) == 2 else nm


def standard(d, line, shinkansen):
    W, H = 1000, 270
    nm = d["name"]
    n = d["num"]
    lname = line.split("/")[1]
    sq = None if shinkansen else ((n or {}).get("color") or LINE_COLOR.get(lname))
    band = SHINKANSEN_GREEN if shinkansen else GREEN
    L, R = d["left"], d["right"]
    out = []
    # 駅名・ひらがな
    t = name_text(nm)
    fs = fit(t, 74, 520)
    ls = 10 if len(nm) == 3 else 2
    nw = text_w(t, fs) + ls * (len(t) - 1)
    out.append(f'<text x="{W/2}" y="98" font-size="{fs}" text-anchor="middle" font-weight="700" letter-spacing="{ls}">{esc(t)}</text>')
    out.append(f'<text x="{W/2}" y="136" font-size="24" text-anchor="middle" font-weight="500">{esc(d["kana"])}</text>')
    if n:   # 駅番号の札は駅名の左
        tlc = (d.get("tlc") or [None])[0]
        s = 74 if tlc else 76
        hh = s * 1.3 if tlc else s
        out.append(num(n, W / 2 - nw / 2 - s - 24, 130 - hh if tlc else 34, s, tlc))
    # 帯（右端だけ矢印。片側しか隣が無ければそちら向き）
    y0, y1 = 150, 200
    ym = (y0 + y1) / 2
    if R or not L:
        out.append(f'<path d="M20 {y0} H{W-72} L{W-40} {ym} L{W-72} {y1} H20 Z" fill="{band}"/>')
    else:
        out.append(f'<path d="M{W-20} {y0} H72 L40 {ym} L72 {y1} H{W-20} Z" fill="{band}"/>')
    if sq:
        out.append(f'<rect x="{W/2-22}" y="{y0}" width="44" height="{y1-y0}" fill="{sq}"/>')
    out.append(f'<text x="{W/2}" y="245" font-size="32" text-anchor="middle" font-weight="700">{esc(roma(d["roma"]))}</text>')

    def side(x, right):
        if not x:
            return ""
        t = name_text(x["name"]) if len(x["name"]) == 2 else x["name"]
        f1 = fit(t, 34, 330)
        ro = roma(x.get("roma"))
        f2 = fit(ro, 23, 250)
        mk = 34 if x.get("num") else 0
        if not right:
            b = num_icon(nb_num(x), 40, 218, mk) if mk else ""
            return (f'<text x="{60 if L and not R else 44}" y="{ym+12}" font-size="{f1}" font-weight="500" fill="#fff" letter-spacing="2">{esc(t)}</text>'
                    f'{b}<text x="{44 + (mk + 6 if mk else 0)}" y="244" font-size="{f2}" fill="#222">{esc(ro)}</text>')
        b = num_icon(nb_num(x), W - 40 - mk, 218, mk) if mk else ""
        return (f'<text x="{W-90}" y="{ym+12}" font-size="{f1}" text-anchor="end" font-weight="500" fill="#fff" letter-spacing="2">{esc(t)}</text>'
                f'{b}<text x="{W - 44 - (mk + 6 if mk else 0)}" y="244" font-size="{f2}" text-anchor="end" fill="#222">{esc(ro)}</text>')

    out.append(side(L, False))
    out.append(side(R, True))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#111">'
            f'<rect x="0" y="0" width="{W}" height="{H}" rx="6" fill="#2b2b2b"/>'
            f'<rect x="8" y="8" width="{W-16}" height="{H-16}" fill="#fbfbf8"/>'
            + "".join(out) + "</svg>")


def picture(d, line):
    """絵入りの駅名標（絵は描かない）。駅名・ひらがな・ローマ字だけ（手本でも隣の駅は無いか小さい）。"""
    lname = line.split("/")[1]
    W, H = 760, 400
    st = {   # 地の色・縁の色・字の色
        "八戸線": ("#ffffff", "#7cc4e4", "#111"),
        "釜石線": ("#ffffff", "#c9a440", "#111"),
        "日光線": ("#7a1f2b", "#d2b25a", "#fff6dd"),
        "小海線": ("#173a8c", "#c8c8c8", "#ffffff"),
    }[lname]
    bg, fr, fg = st
    nm = d["name"]
    t = name_text(nm)
    fs = fit(t, 120, 620)
    out = [f'<rect x="0" y="0" width="{W}" height="{H}" rx="14" fill="{fr}"/>',
           f'<rect x="12" y="12" width="{W-24}" height="{H-24}" rx="8" fill="{bg}"/>']
    if lname == "日光線":
        out.append(f'<rect x="28" y="28" width="{W-56}" height="{H-56}" rx="6" fill="none" stroke="{fr}" stroke-width="3"/>')
        out.append(f'<text x="{W/2}" y="230" font-size="{fs}" text-anchor="middle" font-weight="600" fill="{fg}">{esc(t)}</text>')
        out.append(f'<text x="{W/2}" y="300" font-size="34" text-anchor="middle" font-weight="600" letter-spacing="4" fill="{fg}">{esc(roma(d["roma"]))}</text>')
    else:
        out.append(f'<text x="{W/2}" y="180" font-size="{fs}" text-anchor="middle" font-weight="700" fill="{fg}">{esc(t)}</text>')
        out.append(f'<text x="{W/2}" y="240" font-size="40" text-anchor="middle" font-weight="600" fill="{fg}">{esc(d["kana"])}</text>')
        out.append(f'<text x="{W/2}" y="296" font-size="46" text-anchor="middle" font-weight="700" fill="{fg}">{esc(roma(d["roma"]))}</text>')
        if lname == "小海線":   # 左下に矢印と隣の駅（ひらがな・ローマ字）
            for x, right in ((d["left"], False), (d["right"], True)):
                if not x:
                    continue
                k = esc(x.get("kana") or x["name"])
                ro = esc(roma(x.get("roma")))
                if right:
                    out.append(f'<text x="{W-110}" y="350" font-size="26" text-anchor="end" font-weight="600" fill="{fg}">{k}</text>'
                               f'<text x="{W-110}" y="376" font-size="18" text-anchor="end" fill="{fg}">{ro}</text>'
                               f'<path d="M{W-96} 352 H{W-46} M{W-66} 336 L{W-46} 352 L{W-66} 368" stroke="{fg}" stroke-width="5" fill="none"/>')
                else:
                    out.append(f'<path d="M96 352 H46 M66 336 L46 352 L66 368" stroke="{fg}" stroke-width="5" fill="none"/>'
                               f'<text x="110" y="350" font-size="26" font-weight="600" fill="{fg}">{k}</text>'
                               f'<text x="110" y="376" font-size="18" fill="{fg}">{ro}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP">'
            + "".join(out) + "</svg>")


PICTURE = {"八戸線", "釜石線", "日光線", "小海線"}


def sign(d, line):
    if line.split("/")[1] in PICTURE:
        return picture(d, line)
    return standard(d, line, "新幹線" in line)
