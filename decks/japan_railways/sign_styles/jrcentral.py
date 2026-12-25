"""JR東海。手本: ekimeihyo の東海旅客鉄道の各線（東海道線・中央線・関西線・武豊線・高山線・紀勢線ほか、東海道新幹線）。

在来線（どの線も同じ型）: 白地。左上にオレンジの JR のマークと「JR東海」、中央に大きなひらがなの駅名、その下に漢字。
右上に駅番号の札（上が路線の色に白の記号、下が白地に黒の数字。路線の色の縁）。中段はオレンジの帯で、白の
ローマ字。下段の左右に隣の駅（ひらがなと、その下にローマ字。駅番号の札は無い）、中央に（所在地）。
新幹線: 白地。左上に JR のマーク、中央に漢字の駅名・ひらがな・ローマ字。その下にオレンジの細い矢印の線
（右端だけ矢印。片側にしか隣の駅が無ければそちら向き）、線の下の左右に隣の駅（ひらがなとローマ字）。
"""
import re
import signs as S
from signs import esc, spaced, pick_roma, text_w, fit, logo, TEMPLATE_COLOR, generic_num

OPS = ["東海旅客鉄道"]
ORANGE = "#f47b20"
JRC = TEMPLATE_COLOR["JR海駅番号"]


def num(n, x, y, w):
    """JR東海の駅番号: 路線の色の縁の四角。上の色地に白の記号、下の白地に黒の数字。"""
    c = JRC.get(n["code"])
    if not c:   # 他社の番号（JR東日本の JT など）は汎用の札
        return generic_num(n, x, y, w)
    h = w * 0.92
    sw = w * 0.07
    top = h * 0.32
    return (f'<g transform="translate({x},{y})"><rect x="{sw/2}" y="{sw/2}" width="{w-sw}" height="{h-sw}" rx="{w*0.04}" fill="{c}"/>'
            f'<rect x="{sw}" y="{top}" width="{w-sw*2}" height="{h-top-sw}" fill="#fff"/>'
            f'<text x="{w/2}" y="{top*0.86}" font-size="{top*0.78}" fill="#fff" text-anchor="middle" font-weight="600" letter-spacing="{w*0.02}">{esc(n["code"])}</text>'
            f'<text x="{w/2}" y="{h-sw-(h-top-sw)*0.14}" font-size="{(h-top)*0.78}" fill="#111" text-anchor="middle" font-weight="600">{esc(n["num"])}</text></g>')


def roma(r):
    r = [re.sub(r"\{\{.*", "", x).strip() for x in (r or [])]
    return pick_roma([x for x in r if x], False)


def place(name, line):
    """所在地（例: 三重県亀山市、名古屋市中村区）。ウィキペディアの駅の記事の「所在地」から。"""
    for st in S.signs().values():
        if st["name"] == name and any(line in s["lines"] for s in st["signs"]):
            b = (S.db().get(st.get("wiki", "")) or {}).get("box") or ""
            m = re.search(r"\n\|\s*所在地\s*=\s*([^\n]*)", b)
            if not m:
                return ""
            t = S.clean(m.group(1))
            t = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", t)
            t = re.sub(r"<[^>]*>", "", t).strip()
            m = re.match(r"[^都道府県]{1,4}?市[^市区]{1,3}?区", t)   # 政令指定都市は市と区だけ（名古屋市中村区）
            if m:
                return m.group(0)
            m = re.match(r"(東京都|北海道|京都府|大阪府|.{2,3}?県)(.*?郡.*?[町村]|.*?市(?:.{1,3}?区)?|.*?[町村])", t)
            if not m:
                return ""
            pref, rest = m.groups()
            return rest if re.search(r"市.+区$", rest) else pref + rest
    return ""


def jr_mark(x, y, h, with_name=True):
    src = logo("JR logo (central).svg")
    if not src:
        return ""
    w = h * 300 / 162
    out = f'<image href="{src}" x="{x}" y="{y}" width="{w}" height="{h}"/>'
    if with_name:
        out += f'<text x="{x+w/2}" y="{y+h+h*0.42}" font-size="{h*0.36}" text-anchor="middle" font-weight="600" fill="{ORANGE}">JR東海</text>'
    return out


def conventional(d, line):
    W, H = 1000, 340
    out = [jr_mark(44, 34, 40)]
    kana = d["kana"] or d["name"]
    fs = fit(kana, 92, 560)
    ls = fs * (0.25 if len(kana) <= 4 else 0.08)
    out.append(f'<text x="{W/2}" y="120" font-size="{fs}" text-anchor="middle" font-weight="700" letter-spacing="{ls}">{esc(kana)}</text>')
    kj = " ".join(d["name"]) if len(d["name"]) <= 4 else d["name"]
    out.append(f'<text x="{W/2}" y="178" font-size="40" text-anchor="middle" font-weight="600">{esc(kj)}</text>')
    ns = [n for n in [d["num"]] + [e for e in d.get("extra", []) if e.get("op") == "東海旅客鉄道"] if n]
    for i, n in enumerate(ns[:2]):
        out.append(num(n, W - 40 - 86 * (len(ns[:2]) - i) - 4 * (len(ns[:2]) - 1 - i), 86, 86))
    out.append(f'<rect x="12" y="196" width="{W-24}" height="44" fill="{ORANGE}"/>')
    out.append(f'<text x="{W/2}" y="229" font-size="30" text-anchor="middle" font-weight="500" fill="#fff">{esc(roma(d["roma"]))}</text>')
    pl = place(d["name"], line)
    if pl:
        out.append(f'<text x="{W/2}" y="284" font-size="{fit("（" + pl + "）", 28, 380)}" text-anchor="middle" font-weight="500">（{esc(pl)}）</text>')
    for x, right in ((d["left"], False), (d["right"], True)):
        if not x:
            continue
        k = x.get("kana") or x["name"]
        k = " ".join(k) if len(k) <= 3 else k
        f1 = fit(k, 32, 230)
        a = 'text-anchor="end"' if right else ""
        xx = W - 44 if right else 44
        out.append(f'<text x="{xx}" y="282" font-size="{f1}" font-weight="600" {a}>{esc(k)}</text>'
                   f'<text x="{xx}" y="310" font-size="{fit(roma(x.get("roma")), 21, 230)}" font-weight="500" {a}>{esc(roma(x.get("roma")))}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#222">'
            f'<rect x="0" y="0" width="{W}" height="{H}" rx="6" fill="#4a4a4a"/><rect x="12" y="12" width="{W-24}" height="{H-24}" fill="#fbfbf9"/>'
            + "".join(out) + "</svg>")


def shinkansen(d, line):
    W, H = 1000, 300
    out = [jr_mark(48, 108, 38)]
    nm = d["name"]
    t = spaced(nm) if len(nm) == 2 else nm
    out.append(f'<text x="{W/2}" y="86" font-size="{fit(t, 66, 520)}" text-anchor="middle" font-weight="700" letter-spacing="6">{esc(t)}</text>'
               f'<text x="{W/2}" y="128" font-size="32" text-anchor="middle" font-weight="500">{esc(d["kana"])}</text>'
               f'<text x="{W/2}" y="170" font-size="34" text-anchor="middle" font-weight="500">{esc(roma(d["roma"]))}</text>')
    L, R = d["left"], d["right"]
    y = 196
    if R or not L:   # 細い線の右端だけ矢印
        out.append(f'<path d="M24 {y} H{W-86} L{W-96} {y-14} H{W-70} L{W-30} {y+7} L{W-30} {y+9} H24 Z" fill="{ORANGE}"/>')
    else:
        out.append(f'<path d="M{W-24} {y} H86 L96 {y-14} H70 L30 {y+7} L30 {y+9} H{W-24} Z" fill="{ORANGE}"/>')
    for x, right in ((L, False), (R, True)):
        if not x:
            continue
        a = 'text-anchor="end"' if right else ""
        xx = W - 44 if right else 44
        k = x.get("kana") or x["name"]
        out.append(f'<text x="{xx}" y="244" font-size="{fit(k, 30, 300)}" font-weight="500" {a}>{esc(k)}</text>'
                   f'<text x="{xx}" y="272" font-size="20" font-weight="500" {a}>{esc(roma(x.get("roma")))}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP" fill="#222">'
            f'<rect x="0" y="0" width="{W}" height="{H}" rx="6" fill="#3a3a3a"/><rect x="10" y="10" width="{W-20}" height="{H-20}" fill="#fcfcfa"/>'
            + "".join(out) + "</svg>")


def sign(d, line):
    return shinkansen(d, line) if "新幹線" in line else conventional(d, line)
