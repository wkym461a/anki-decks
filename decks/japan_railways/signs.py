"""駅名標と駅番号の札を、会社・路線ごとの図案で SVG に描き、PNG にする。

図案は sign_styles/<会社>.py に1社ずつ書く。各ファイルが持つもの:
- OPS: その図案を使う会社（lines.tsv の id の「/」より前、N02 の会社名）のリスト
- sign(d, line) -> SVG の文字列: 駅名標。d は sign_data() の結果、line は路線の id。
  同じ路線では同じ図案にする（路線ごとに手本の写真で最もよく見る型）。
- num(n, x, y, size) -> SVG の断片: その会社の駅番号の札（左上が x,y、幅が size）。

駅の情報は sign_data.py が作る cache/japan_railways/signs.json。手本の写真は
cache/japan_railways/ekimeihyo/img/（見て図案を決めるためだけに使う。カードには入れない）。
"""
import base64
import html
import importlib.util
import json
import re
from pathlib import Path

DECK = Path(__file__).resolve().parent
ROOT = DECK.parent.parent
CACHE = ROOT / "cache" / "japan_railways"
FONT = ROOT / "cache" / "fonts" / "NotoSansJP-VF.ttf"
LOGOS = CACHE / "logos"

_DB = _SIGNS = None


def db():
    global _DB
    if _DB is None:
        _DB = json.load(open(CACHE / "jawiki_infobox.json", encoding="utf-8"))
    return _DB


_ORDER = None


def line_order(line):
    """路線の駅の並び（起点から。cache/japan_railways/geo.pkl の order）と、環状線かどうか。
    {駅名の key: 何番目か}, 環状線なら True。"""
    global _ORDER
    if _ORDER is None:
        import csv
        import pickle
        geo = pickle.load(open(CACHE / "geo.pkl", "rb"))
        rows = [r for r in csv.DictReader([x for x in open(DECK / "lines.tsv", encoding="utf-8")
                                           if not x.startswith("#")], delimiter="\t")]
        _ORDER = {r["id"]: ({_key(n): i for i, n in enumerate(geo.get("order", {}).get(r["id"], []))},
                            r["start"] == r["end"]) for r in rows}
    return _ORDER.get(line, ({}, False))


# 駅名の異体字をそろえる（sign_data.py の VARIANT と同じ。飛騨と飛驒など）
VARIANT = str.maketrans({"驒": "騨", "遙": "遥", "鶯": "鴬", "萊": "莱", "曽": "曾", "祇": "祗", "ヶ": "ケ", "ヵ": "カ",
                         "𠮷": "吉", "髙": "高", "﨑": "崎", "檜": "桧"})


def _key(name):
    n = re.sub(r"\s*\(.*?\)$", "", name or "").strip()
    return n.translate(VARIANT).replace(" ", "")


def signs():
    global _SIGNS
    if _SIGNS is None:
        _SIGNS = json.load(open(CACHE / "signs.json", encoding="utf-8"))
    return _SIGNS


# ── 文字の下ごしらえ ──
def esc(s):
    return html.escape(html.unescape(s or ""))


def clean(s):
    s = re.sub(r"<ref[^>]*/>|<ref.*?</ref>", "", s or "", flags=re.S)
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    return re.sub(r"\{\{[^{}]*\}\}", "", s)


def spaced(name, sep="　"):
    """2文字の駅名は字の間をあける（多くの駅名標でそうなっている）。"""
    return name[0] + sep + name[1] if len(name) == 2 else name


def pick_roma(r, upper):
    """ローマ字の候補（記事に会社ごとに複数あることがある）から、大文字か小文字まじりの方を選ぶ。"""
    if not r:
        return ""
    r = [html.unescape(x) for x in r]
    up = [x for x in r if x.isupper()]
    lo = [x for x in r if not x.isupper()]
    return (up or [r[0].upper()])[0] if upper else (lo or [r[0].title()])[0]


def text_w(text, fs, latin=0.58):
    """文字列のおおよその幅（全角は fs、半角は fs*latin）。札の置き場所を決めるのに使う。"""
    t = html.unescape(text or "")
    return sum(fs if ord(c) > 0x2E7F else fs * (0.3 if c == " " else latin) for c in t)


def fit(text, fs, maxw, latin=0.58):
    """幅 maxw に収まる字の大きさ（収まるなら fs のまま）。"""
    w = text_w(text, fs, latin)
    return fs if w <= maxw else fs * maxw / w


def n2i(n):
    return int(re.sub(r"\D", "", n or "") or 0)


def article_info(article):
    b = (db().get(article) or {}).get("box") or ""
    f = dict(re.findall(r"\n\|\s*(よみがな|ローマ字)\s*=\s*([^\n]*)", b))
    roma = [x.strip() for x in re.split(r"<br\s*/?>", clean(f.get("ローマ字", ""))) if x.strip()]
    return {"kana": clean(f.get("よみがな", "")).strip(), "roma": roma}


def op_of(sign):
    return sign["lines"][0].split("/")[0] if sign.get("lines") else ""


# ── 駅名標に載せるもの ──
def sign_data(sid, line):
    """駅 sid の、路線 line の駅名標に載せるもの。

    name・kana・roma（候補のリスト）・tlc（JR東日本などの3文字の略号）・num（自駅の駅番号）・
    extra（直通する他社線の駅番号）・left・right（隣の駅。駅番号の小さい方が left）。
    駅番号の dict は code・num・color・style（駅番号r の形の番号）・t（テンプレート名）・op（会社）。
    """
    st = signs()[sid]
    cand = [x for x in st["signs"] if line in x["lines"]]
    if not cand:
        return None
    s = min(cand, key=lambda x: len(x["lines"]))   # その路線だけの欄を優先（東京駅の東北線は JT より JU）
    op = line.split("/")[0]
    me = dict(s["num"][0], op=op) if s["num"] else None
    nbs = [dict(x, op=op) for x in (s["prev"], s["next"]) if x]
    shinkansen = "新幹線" in line
    if shinkansen:   # 新幹線には駅番号が無い（在来線の番号を借りない）
        me = None
    if not me and not shinkansen:   # 駅番号の欄が空なら、前後の駅の番号から決める
        ns = [x for x in nbs if x["num"]]
        if len(ns) == 2 and ns[0]["code"] == ns[1]["code"] and abs(n2i(ns[0]["num"]) - n2i(ns[1]["num"])) == 2:
            w = len(ns[0]["num"])
            me = {"code": ns[0]["code"], "num": str((n2i(ns[0]["num"]) + n2i(ns[1]["num"])) // 2).zfill(w),
                  "color": "", "op": op}
    if not me and not shinkansen:   # 支線の起点など: 同じ会社の別の線の駅番号をこの駅の番号として出す（名鉄の太田川 TA09 など）
        for o in st["signs"]:
            if o is not s and o["num"] and op_of(o) in ("", op):
                me = dict(o["num"][0], op=op)
                break
    extra = []
    # 直通する他社線（2026-12-25 に利用者の指示: 赤池駅の鶴舞線のように、この路線の終点で他社線へ直通するとき）:
    # 隣の駅が片側にしか無いときだけ、直通先の線の隣の駅と、その線のこの駅の駅番号を出す。
    # 直通の相手は、同じ注釈を指す欄を先に、次に文に相手の路線名が出てくる欄
    if s.get("through") and not shinkansen and len(nbs) < 2:
        cands = [o for o in st["signs"]
                 if o is not s and o.get("through") and o["num"] and o["num"][0]["code"] != (me or {}).get("code")
                 and op_of(o) not in ("", op) and through_pair(s, o)]   # 同じ会社の別の運転系統は直通先にしない
        cands.sort(key=lambda o: 0 if set(s.get("efn", [])) & set(o.get("efn", [])) else 1)
        for o in cands[:1]:
            extra.append(dict(o["num"][0], op=op_of(o)))
            nbs += [dict(x, op=op_of(o)) for x in (o["prev"], o["next"]) if x]
    for x in nbs:
        x.update(article_info(x["article"]))
    left = right = None
    mynum = n2i(me["num"]) if me else 0
    same = [x for x in nbs if me and x["num"] and x["code"] == me["code"]]
    ks = [n2i(x["num"]) for x in same]
    # 環状線などで番号が一回りする所（JY01 の隣の JY02 と JY30）: 両方が同じ側に来るときだけ、遠い方を反対側にする
    wrap = len(same) == 2 and (ks[0] < mynum) == (ks[1] < mynum)
    for x, k in zip(same, ks):
        if wrap and abs(k - mynum) > 1:
            k = -k if k > mynum else mynum + (mynum - k)
        if k < mynum:
            left = x
        else:
            right = x
    # 駅番号で決まらない隣の駅（駅番号の無い路線など）: 左が起点の方、右が終点の方（路線の駅の並びで。2026-12-25 に
    # 利用者の指示）。環状線は、並びの最初と最後がつながる（一回りする向きに続ける）
    idx, ring = line_order(line)
    mine = idx.get(_key(st["name"]))
    rest = [x for x in nbs if x not in same]
    own = [x for x in rest if x.get("op") == op]
    for x in own:
        k = idx.get(_key(x.get("name", "")))
        if mine is None or k is None:
            continue
        if ring and abs(k - mine) > 1:
            k = mine + 1 if k < mine else mine - 1
        if k < mine and left is None:
            left = x
        elif k > mine and right is None:
            right = x
    # 残り（並びで決まらない駅と、直通する他社線の隣の駅）は、空いている側に
    for x in rest:
        if x is left or x is right:
            continue
        if left is None and right is not None or (left is None and right is None and x.get("op") == op):
            left = x
        elif right is None:
            right = x
    # 駅番号の札の図案を、路線と記号ごとにそろえる（numdesign.py。2026-12-26 に利用者の指示）
    import numdesign
    want = st.get("want", [])
    if me:
        me = numdesign.unify(me, numdesign.owner_line(me["code"], line, want))
    for i, n in enumerate(extra):
        mine_ops = [l for l in want if l.split("/")[0] == n.get("op")]
        extra[i] = numdesign.unify(n, numdesign.owner_line(n["code"], mine_ops[0] if mine_ops else line, want))
    for x in (left, right):   # 隣の駅の札は、同じ記号の駅番号（自駅か直通先）の形と色にする
        if x and x["num"]:
            for n in [me] + extra:
                if n and n["code"] == x["code"]:
                    x["style_of"] = n
            if "style_of" not in x and x["code"]:   # 自駅に同じ記号が無い（直通先の隣の駅など）: その記号の路線の図案
                ol = [l for l in want if l.split("/")[0] == x.get("op")] or sorted(numdesign.code_lines(x["code"], x.get("op", "")))
                if ol:
                    x["style_of"] = numdesign.unify({"code": x["code"], "num": x["num"]}, numdesign.owner_line(x["code"], ol[0], want))
    return {"name": st["name"], "kana": s["kana"], "roma": s["roma"], "tlc": s["tlc"], "num": me,
            "extra": extra, "left": left, "right": right, "line": line}


def through_pair(a, b):
    """情報欄の2つの路線の欄が、互いに直通する相手か。同じ注釈（「両線で相互直通運転実施」の name）を
    指しているか、どちらかの欄の文に相手の路線の記事名が出てくるもの（西船橋駅の東西線と東葉高速線など）。"""
    if set(a.get("efn", [])) & set(b.get("efn", [])):
        return True
    la, lb = (a.get("link") or [""])[0], (b.get("link") or [""])[0]
    return bool(lb and lb in a.get("note", "")) or bool(la and la in b.get("note", ""))


def nb_num(x):
    """隣の駅の駅番号を、num_icon に渡せる dict にする。"""
    b = dict(x.get("style_of") or {"op": x.get("op", "")})
    b.update(code=x["code"], num=x["num"])
    return b


# ── 図案の呼び出し ──
_MODS = None


def modules():
    global _MODS
    if _MODS is None:
        _MODS = {}
        import sys
        sys.path.insert(0, str(DECK))
        sys.modules.setdefault("signs", sys.modules[__name__])
        for p in sorted((DECK / "sign_styles").glob("*.py")):
            if p.name.startswith("_"):
                continue
            spec = importlib.util.spec_from_file_location(f"sign_styles.{p.stem}", p)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            for op in m.OPS:
                _MODS[op] = m
    return _MODS


def num_icon(n, x, y, size):
    """会社の決まりに合わせた駅番号の札（左上 x,y、幅 size）。会社の図案が無ければ汎用の札。
    公式の画像で確かめた形（numdesign.OFFICIAL の shape）があれば、それで描く。"""
    if n.get("shape"):
        return shaped_num(n, x, y, size)
    m = modules().get(n.get("op", ""))
    if m and hasattr(m, "num"):
        return m.num(n, x, y, size)
    return generic_num(n, x, y, size)


# 会社のテンプレートが色を決めている駅番号（ウィキペディアの Template:JR海駅番号 などのとおり）
TEMPLATE_COLOR = {
    "JR海駅番号": {"CA": "#f47920", "CB": "#477543", "CC": "#773c97", "CD": "#6fa3d7", "CE": "#8c5a38",
                   "CF": "#327198", "CG": "#9e1813", "CI": "#c8ba45", "CJ": "#16b68f"},
    "JR九駅番号": {"JA": "#ee3d49", "JB": "#ee3d49", "JC": "#faaf18", "JH": "#faaf18", "JD": "#0095d9",
                   "JE": "#0095d9", "JF": "#0095d9", "JG": "#36b558", "JI": "#b96f30", "JJ": "#8f3e97", "JK": "#8f3e97"},
    "近鉄駅番号": {"A": "#d21644", "G": "#d21644", "B": "#fab202", "H": "#fab202", "I": "#fab202", "C": "#019a66",
                   "D": "#4694d1", "J": "#4694d1", "E": "#153f97", "K": "#153f97", "L": "#153f97", "M": "#00b3c1",
                   "F": "#028e46", "N": "#028e46", "O": "#028e46", "P": "#028e46", "Y": "#dd9966", "Z": "#dd9966"},
    "京阪電気鉄道駅番号": {"KH": "#1d2088", "OT": "#1d2088"},
    "南海泉北駅番号": {"NK": "#000000", "SB": "#0057bf"},
    "西鉄駅番号": {"T": "#1065ab", "D": "#1065ab", "A": "#1065ab", "NK": "#1065ab"},
    "三岐駅番号": {"S": "#009900", "H": "#3366ff"},
}


def split_num(code, num, c, x, y, w):
    """上が色地に白の記号、下が白地に黒の数字の角丸の札（名鉄・JR東海・JR九州などの型）。"""
    h = w * 0.9
    r = w * 0.12
    sw = w * 0.06
    return (f'<g transform="translate({x},{y})"><rect x="{sw/2}" y="{sw/2}" width="{w-sw}" height="{h-sw}" rx="{r}" fill="{c}"/>'
            f'<rect x="{sw*1.6}" y="{h*0.47}" width="{w-sw*3.2}" height="{h*0.53-sw*1.6}" rx="{r*0.5}" fill="#fff"/>'
            f'<text x="{w/2}" y="{h*0.4}" font-size="{w*0.4}" fill="#fff" text-anchor="middle" font-weight="700">{esc(code)}</text>'
            f'<text x="{w/2}" y="{h*0.88}" font-size="{w*0.42}" fill="#111" text-anchor="middle" font-weight="700">{esc(num)}</text></g>')


def shaped_num(n, x, y, w):
    """公式の画像で確かめた形の札（2026-12-26。調べた結果は numdesign.OFFICIAL の注）。
    rect_inline: 路線の色の四角に白の記号と数字を横一列（Osaka Metro・神戸市営地下鉄）
    circle_2row: 路線の色の丸に白の記号（上）と数字（下）（横浜市営地下鉄）
    ring_2row: 白い丸に輪、輪の色の記号（上）と数字（下）、間に横線（アルピコ交通）
    circle_inline: 路線の色の丸に白の記号と数字を横一列、数字の頭に 0 を付けない（嵐電）"""
    c = n.get("color") or "#666"
    code, num = n["code"], n["num"]
    shape = n["shape"]
    if n.get("nopad"):
        num = str(int(num)) if num.isdigit() else num
    if shape == "rect_inline":
        h = w * 0.62
        return (f'<g><rect x="{x}" y="{y+(w-h)/2}" width="{w}" height="{h}" fill="{c}"/>'
                f'<text x="{x+w/2}" y="{y+w/2+h*0.3}" font-size="{h*0.8}" fill="#fff" text-anchor="middle" font-weight="700" '
                f'textLength="{w*0.86}" lengthAdjust="spacingAndGlyphs">{esc(code + num)}</text></g>')
    r = w / 2
    cx, cy = x + r, y + r
    if shape == "circle_2row":
        return (f'<g><circle cx="{cx}" cy="{cy}" r="{r*0.96}" fill="{c}"/>'
                f'<text x="{cx}" y="{cy-r*0.1}" font-size="{r*0.72}" fill="#fff" text-anchor="middle" font-weight="700">{esc(code)}</text>'
                f'<text x="{cx}" y="{cy+r*0.62}" font-size="{r*0.72}" fill="#fff" text-anchor="middle" font-weight="700">{esc(num)}</text></g>')
    if shape == "ring_2row":
        return (f'<g><circle cx="{cx}" cy="{cy}" r="{r*0.9}" fill="#fff" stroke="{c}" stroke-width="{r*0.14}"/>'
                f'<line x1="{cx-r*0.55}" y1="{cy+r*0.04}" x2="{cx+r*0.55}" y2="{cy+r*0.04}" stroke="{c}" stroke-width="{r*0.06}"/>'
                f'<text x="{cx}" y="{cy-r*0.14}" font-size="{r*0.62}" fill="{c}" text-anchor="middle" font-weight="700">{esc(code)}</text>'
                f'<text x="{cx}" y="{cy+r*0.62}" font-size="{r*0.62}" fill="{c}" text-anchor="middle" font-weight="700">{esc(num)}</text></g>')
    if shape == "circle_inline":
        t = code + num
        return (f'<g><circle cx="{cx}" cy="{cy}" r="{r*0.96}" fill="{c}"/>'
                f'<text x="{cx}" y="{cy+r*0.3}" font-size="{r*(0.85 if len(t) <= 2 else 0.72)}" fill="#fff" text-anchor="middle" font-weight="700"'
                + (f' textLength="{w*0.74}" lengthAdjust="spacingAndGlyphs"' if len(t) > 2 else "") + f'>{esc(t)}</text></g>')
    return generic_num(dict(n, shape=None), x, y, w)


def generic_num(n, x, y, size):
    tc = TEMPLATE_COLOR.get(n.get("t", ""), {})
    if n["code"] in tc:
        return split_num(n["code"], n["num"], tc[n["code"]], x, y, size)
    c = n.get("color") or "#666"
    h = size
    if not n["code"]:   # 番号だけ（愛知環状鉄道など）
        return (f'<g><rect x="{x+size*0.06}" y="{y+size*0.06}" width="{size*0.88}" height="{size*0.88}" rx="{size*0.16}" fill="#fff" stroke="{c}" stroke-width="{size*0.1}"/>'
                f'<text x="{x+size/2}" y="{y+size*0.68}" font-size="{size*0.5}" text-anchor="middle" font-weight="700" fill="#111">{esc(n["num"])}</text></g>')
    if n.get("style") == "4":
        r = size / 2
        return (f'<g><circle cx="{x+r}" cy="{y+r}" r="{r*0.92}" fill="#fff" stroke="{c}" stroke-width="{r*0.16}"/>'
                f'<text x="{x+r}" y="{y+r*0.9}" font-size="{r*0.72}" text-anchor="middle" font-weight="700" fill="#111">{esc(n["code"])}</text>'
                f'<text x="{x+r}" y="{y+r*1.6}" font-size="{r*0.72}" text-anchor="middle" font-weight="700" fill="#111">{esc(n["num"])}</text></g>')
    return (f'<g><rect x="{x+size*0.04}" y="{y+size*0.04}" width="{size*0.92}" height="{h*0.92}" rx="{size*0.12}" fill="#fff" stroke="{c}" stroke-width="{size*0.08}"/>'
            f'<text x="{x+size/2}" y="{y+h*0.45}" font-size="{size*0.36}" text-anchor="middle" font-weight="700" fill="#111">{esc(n["code"])}</text>'
            f'<text x="{x+size/2}" y="{y+h*0.84}" font-size="{size*0.38}" text-anchor="middle" font-weight="700" fill="#111">{esc(n["num"])}</text></g>')


def sign_svg(sid, line):
    d = sign_data(sid, line)
    if not d:
        return None
    m = modules().get(line.split("/")[0])
    return m.sign(d, line) if m else None


def num_svg(n, size=120):
    """駅番号の札だけの SVG（裏面に並べる用）。"""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size}" height="{size}" '
            f'font-family="NJP">{num_icon(n, 0, 0, size)}</svg>')


# ── 画像 ──
def data_uri(p):
    p = Path(p)
    mt = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".ttf": "font/ttf"}[p.suffix.lower()]
    return f"data:{mt};base64," + base64.b64encode(p.read_bytes()).decode()


def logo(name):
    """cache/japan_railways/logos/ のロゴを data URI で。無ければ None（そのときは描かない）。"""
    p = LOGOS / name
    return data_uri(p) if p.exists() and p.stat().st_size else None


def render(items, scale=1):
    """items: [(SVG の文字列, 出力する PNG のパス)]。字は Noto Sans JP（OFL）。"""
    import os
    import sys
    from playwright.sync_api import sync_playwright
    sys.path.insert(0, str(ROOT / "tools"))
    from shot import browser_env
    os.environ.update(browser_env())
    face = f"@font-face{{font-family:NJP;src:url('{data_uri(FONT)}');font-weight:100 900}}"
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(device_scale_factor=scale)
        # 字（約 9MB）は最初に1回だけ読む。そのあとは SVG だけを差し替える（1枚ごとに読み直すと遅いため）
        pg.set_content(f"<html><head><style>{face}body{{margin:0;background:transparent}}</style></head>"
                       f"<body><div id=s></div><span style='font-family:NJP;font-weight:400'>駅</span>"
                       f"<span style='font-family:NJP;font-weight:700'>駅</span></body></html>")
        pg.evaluate("document.fonts.ready")
        for svg, out in items:
            w, h = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg).groups()
            pg.set_viewport_size({"width": int(float(w)), "height": int(float(h))})
            pg.evaluate("s => { document.getElementById('s').innerHTML = s; return document.fonts.ready.then(() => 1); }", svg)
            pg.wait_for_timeout(20)
            pg.locator("#s > svg").screenshot(path=str(out), omit_background=True)
        b.close()
