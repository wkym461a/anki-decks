"""西日本旅客鉄道。手本: ekimeihyo の JR西日本の各線（どの線も同じ型で、帯の色だけが線で違う）。

白地に薄い灰色の枠。上は駅名（太い黒の漢字。2文字は大きくあける）、その左上に青い JR のマーク、
下にひらがなと小文字まじりのローマ字を1行に。下の路線の色の帯に、白で隣の駅（ひらがなと
その下にローマ字。漢字は出さない）と白い矢印（左の駅は ←、右の駅は →）。
駅番号は上の右の隅（米原の CA83・下関の JA53 の札と同じ所）。
大阪環状線だけは黒地に白い字の型（天満などのリニューアルした駅の型）。新幹線も在来線と同じ型で青い帯。
"""
import re

from signs import esc, spaced, pick_roma, logo, fit, text_w, split_num, generic_num, TEMPLATE_COLOR

OPS = ["西日本旅客鉄道"]

# 帯の色: 手本の写真で一番よく見る色（線ごとに1つ）
BAND = {
    "JR東西線": "#e2457a", "片町線": "#e2457a", "おおさか東線": "#27368e", "大阪環状線": "#e60f1e",
    "桜島線": "#1d2fc4", "東海道線": "#0d5fc6", "山陽線": "#0d5fc6", "湖西線": "#2aa6e2",
    "草津線": "#3aa83c", "奈良線": "#a07c3c", "山陰線": "#6a58b4", "福知山線": "#f2c300",
    "舞鶴線": "#f2c300", "関西線": "#169a5c", "阪和線": "#f07c1a", "関西空港線": "#0d5fc6",
    "和歌山線": "#e04d76", "桜井線": "#d8344a", "紀勢線": "#0d5fc6", "播但線": "#d8283a",
    "加古川線": "#14a38c", "赤穂線": "#d8202e", "姫新線": "#1f6fd0", "因美線": "#e8742a",
    "津山線": "#f2a01a", "吉備線": "#1f6fd0", "宇野線": "#2f86d0", "本四備讃線": "#1f6fd0",
    "伯備線": "#18913a", "福塩線": "#5a3cbc", "芸備線": "#1f6fd0", "呉線": "#f39a1e",
    "可部線": "#22a7bf", "木次線": "#f0b020", "境線": "#1f6fd0",
}
DEFAULT_BAND = "#1f6fd0"
# 駅番号の色（関西の線の記号。広島・岡山の線は帯の色を使う）
CODE = {"A": "#0072bc", "B": "#00b2e5", "C": "#73b839", "D": "#a07c3c", "E": "#6a58b4", "F": "#27368e",
        "G": "#f6ab00", "H": "#e2457a", "O": "#e60f1e", "P": "#1d2fc4", "Q": "#00a55a", "R": "#f07c1a",
        "S": "#0072bc", "T": "#c9b96c", "U": "#d8344a"}
KANSAI = {"JR東西線", "片町線", "おおさか東線", "大阪環状線", "桜島線", "東海道線", "湖西線", "草津線", "奈良線",
          "山陰線", "福知山線", "関西線", "阪和線", "関西空港線", "和歌山線", "桜井線"}


def num(n, x, y, w):
    """路線の色の角丸の札。上に白の路線記号、下は白地に黒の番号。JR東海・JR九州の番号はその会社の札。"""
    if n["code"] in TEMPLATE_COLOR.get(n.get("t", ""), {}):
        return generic_num(n, x, y, w)
    ln = (n.get("line") or "").split("/")[-1]
    c = n.get("color") or (CODE.get(n["code"]) if ln in KANSAI or not ln or ln == "山陽線" and n["code"] == "A"
                           else BAND.get(ln)) or CODE.get(n["code"], "#0072bc")
    return split_num(n["code"], n["num"], c, x, y, w)


def own(d):
    """自駅の番号。ほかの会社（南海・京阪・路面電車など）の番号を借りたものは出さない。"""
    n = d["num"]
    return n if n and n.get("t") in (None, "", "JR海駅番号", "JR九駅番号") else None


def kana_of(x):
    """記事のよみがな（会社ごとに <br> で並ぶことがある）の最初のもの。"""
    k = re.split(r"<br\s*/?>|&lt;br", x.get("kana") or "")[0].strip()
    return k or x["name"]


def roma_of(r, upper=False):
    return re.sub(r"[*＊]|<br\s*/?>.*$", "", pick_roma(r, upper)).strip()


def roma(r):
    return esc(roma_of(r))


def sign(d, line):
    W, H = 1240, 400
    ln = line.split("/")[1]
    dark = ln == "大阪環状線"
    c = BAND.get(ln, DEFAULT_BAND)
    fg = "#fff" if dark else "#1a1a1a"
    mark = logo("JR logo (west).svg")
    nm = d["name"]
    n = own(d)
    # 駅名: 2文字は大きくあけ、3文字は少しあける
    fs = 128
    ls = {2: fs * 1.05, 3: fs * 0.22}.get(len(nm), fs * 0.05)
    maxw = W - 2 * 250
    nw = len(nm) * fs + (len(nm) - 1) * ls
    if nw > maxw:
        fs *= maxw / nw
        ls *= maxw / nw
        nw = maxw
    # 下の行: ひらがなとローマ字
    kana = d["kana"]
    kls = 18 if len(kana) <= 3 else 2
    ro = roma(d["roma"])
    kfs = 50
    kw = text_w(kana, kfs) + kls * (len(kana) - 1) + 40 + text_w(roma_of(d["roma"]), kfs, 0.6)
    if kw > W - 160:
        kfs *= (W - 160) / kw
        kw = W - 160
    kx = W / 2 - kw / 2
    rx = kx + text_w(kana, kfs) + kls * (len(kana) - 1) + 40 * kfs / 50

    def side(x, right):
        if not x:
            return ""
        k = kana_of(x)
        r = roma_of(x.get("roma"))
        sp = 14 if len(k) <= 2 else 0
        f1 = fit(k, 38, 400 - sp * len(k))
        f2 = fit(r, 30, 400, 0.56)
        if not right:
            return (f'<path d="M52 336 H128 M76 312 L50 336 L76 360" stroke="#fff" stroke-width="9" fill="none" stroke-linejoin="round"/>'
                    f'<text x="152" y="332" font-size="{f1}" font-weight="500" fill="#fff" letter-spacing="{sp}">{esc(k)}</text>'
                    f'<text x="152" y="368" font-size="{f2}" fill="#fff">{esc(r)}</text>')
        return (f'<path d="M{W-52} 336 H{W-128} M{W-76} 312 L{W-50} 336 L{W-76} 360" stroke="#fff" stroke-width="9" fill="none" stroke-linejoin="round"/>'
                f'<text x="{W-152}" y="332" font-size="{f1}" font-weight="500" fill="#fff" text-anchor="end" letter-spacing="{sp}">{esc(k)}</text>'
                f'<text x="{W-152}" y="368" font-size="{f2}" fill="#fff" text-anchor="end">{esc(r)}</text>')

    nx = W / 2 - nw / 2
    bg = ('<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3a3a3a"/>'
          '<stop offset="1" stop-color="#1c1c1c"/></linearGradient></defs>'
          f'<rect x="0" y="0" width="{W}" height="{H}" rx="6" fill="#111"/><rect x="12" y="12" width="{W-24}" height="{H-24}" fill="url(#g)"/>'
          if dark else
          f'<rect x="3" y="3" width="{W-6}" height="{H-6}" rx="6" fill="#fbfbf8" stroke="#b9b9b4" stroke-width="6"/>')
    nm_svg = "".join(f'<text x="{nx + i * (fs + ls) + fs / 2}" y="{40 + fs * 0.92}" font-size="{fs}" font-weight="700" '
                     f'text-anchor="middle" fill="{fg}">{esc(ch)}</text>' for i, ch in enumerate(nm))
    # 黒地の型では JR のマークが明るい水色になっている
    flt = ('<filter id="lb"><feColorMatrix type="matrix" values="0 0 0 0 0.62 0 0 0 0 0.82 0 0 0 0 0.96 0 0 0 1 0"/></filter>'
           if dark else "")
    lg = (f'{flt}<image href="{mark}" x="{nx - 150}" y="58" width="96" height="52"{' filter="url(#lb)"' if dark else ''}/>'
          if mark else "")
    nb = num(dict(n, line=line), W - 128, 34, 96) if n else ""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="NJP">
{bg}{lg}{nm_svg}{nb}
<text x="{kx}" y="246" font-size="{kfs}" font-weight="600" fill="{fg}" letter-spacing="{kls}">{esc(kana)}</text>
<text x="{rx}" y="246" font-size="{kfs}" font-weight="600" fill="{fg}">{ro}</text>
<rect x="{12 if dark else 18}" y="282" width="{W - (24 if dark else 36)}" height="{100 if dark else 98}" fill="{c}"/>
{side(d['left'], False)}{side(d['right'], True)}
</svg>'''
