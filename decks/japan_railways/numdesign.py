"""駅番号の札の図案を、路線（と記号）ごとにそろえる（2026-12-26 に利用者の指示）。

ウィキペディアの駅の記事の情報欄は、同じ路線でも書き方（テンプレート・色）がばらつく（熱海駅の CA00 が
JR東日本の欄に書かれている、京王線の KO の色が1駅だけ違う、など）。そこで、
- 番号は、その記号を使っている会社の路線にだけ付ける（何社かにまたがる記事の欄で、ほかの会社の番号にしない）
- 図案（テンプレート・色・形）は、路線と記号の組ごとに、その路線の駅でいちばん多いものにそろえる
- 公式の画像（路線図など）で確かめた図案は OFFICIAL で決める（多数決より優先）
裏面の札（icons.py）と駅名標の中の札（signs.py）の両方で使う。
"""
import re
from collections import Counter

import sign_data as sd

# 公式の画像で確かめた図案（2026-12-26 に調べた。公式の路線図・公式サイトの画像と、実物の駅名標の写真）。
# 会社ごと（OFFICIAL_OP）と、路線と記号ごと（OFFICIAL。会社ごとのものより後に当てる）。shape は signs.shaped_num の形
OFFICIAL_OP = {
    # Osaka Metro: 全線同じ型。路線の色の四角（角は丸めない、枠なし）に白で「M16」と横一列（公式観光サイトの9路線の見本画像・全線路線図）
    "大阪市高速電気軌道": {"shape": "rect_inline"},
    # 神戸市営地下鉄: 緑の四角に白で横一列（公式の路線図。北神線の谷上 S01・新神戸 S02 も同じ緑。路線図の線の色だけ北神線は茶色）
    "神戸市": {"shape": "rect_inline"},
    # 横浜市営地下鉄: 路線の色の丸に白で記号が上・数字が下（戸塚駅・センター南駅の駅名標）
    "横浜市": {"shape": "circle_2row"},
    # アルピコ交通上高地線: 白い丸に紺の輪、紺の AK（上）と数字（下）、間に横線（公式の沿線マップ）
    "アルピコ交通": {"shape": "ring_2row", "color": "#1D2088"},
    # 嵐電: 路線の色の丸に白で横一列、数字の頭に 0 を付けない（A1〜A13・B1〜B9。公式の観光マップ）
    "京福電気鉄道": {"shape": "circle_inline", "nopad": True},
}
OFFICIAL = {
    ("大阪市高速電気軌道/御堂筋線", "M"): {"color": "#DC270B"},
    ("大阪市高速電気軌道/中央線", "C"): {"color": "#00A63D"},
    ("大阪市高速電気軌道/四つ橋線", "Y"): {"color": "#0074BE"},
    ("神戸市/西神・山手線", "S"): {"color": "#00A07E"},
    ("神戸市/北神線", "S"): {"color": "#00A07E"},
    ("横浜市/ブルーライン", "B"): {"color": "#0070C0"},
    ("横浜市/グリーンライン", "G"): {"color": "#00B050"},
    ("京福電気鉄道/嵐山本線", "A"): {"color": "#B8183F"},
    ("京福電気鉄道/北野線", "B"): {"color": "#004B8D"},
}

_C2L = _STY = _OWN = None


def _db():
    import signs
    return signs.db()


def links(v):
    return [x.split("|")[0] for x in re.findall(r"\[\[([^\]]+)\]\]", sd.clean(v))]


def lids_of(v):
    return list(dict.fromkeys(l for x in links(v) for l in sd.wiki2line.get(x, []) + sd.ALIAS.get(x, [])))


def _scan():
    """全駅の情報欄から数える: (記号, 会社) → その記号を使う路線、記号 → 使う会社、(路線, 記号) → 図案の数。"""
    global _C2L, _STY, _OWN
    cnt, sty, own = {}, {}, {}
    for e in _db().values():
        for b in e.get("boxes") or ([e["box"]] if e.get("box") else []):
            f = sd.fields(b)
            for k, v in f.items():
                m = re.match(r"所属路線(\d*)$", k)
                if not m:
                    continue
                ls = lids_of(v)
                ops = {l.split("/")[0] for l in ls}
                if len(ops) != 1:   # 何社かにまたがる欄（「東海道線」など）は数えない。1社の何路線か（「中央・総武線」）は数える
                    continue
                for n in sd.nums(sd.clean(f.get("駅番号" + m.group(1), ""))):
                    if not n["code"]:
                        continue
                    for l in ls:
                        cnt.setdefault((n["code"], l.split("/")[0]), set()).add(l)
                        sty.setdefault((l, n["code"]), Counter())[(n.get("t", ""), n.get("color", ""), n.get("style", ""))] += 1
                    own.setdefault(n["code"], set()).update(ops)
    _C2L, _STY, _OWN = cnt, sty, own


def code_lines(code, op):
    """会社 op で記号 code を使う路線（阪急の HK のように全線で同じ記号の会社もある）。"""
    if _C2L is None:
        _scan()
    return _C2L.get((code, op), set())


def owners(code):
    if _OWN is None:
        _scan()
    return _OWN.get(code)


def owner_line(code, lid, lines=()):
    """図案を合わせる路線: 記号を使っているのがこの路線ならこの路線、同じ駅のほかの路線ならそちら。"""
    if not code or lid in code_lines(code, lid.split("/")[0]):
        return lid
    for l in lines:
        if l in code_lines(code, l.split("/")[0]):
            return l
    return lid


def unify(n, lid):
    """札の dict を、路線 lid の記号の図案にそろえた新しい dict にする（op は lid の会社）。"""
    if _STY is None:
        _scan()
    n = dict(n)
    c = _STY.get((lid, n.get("code", "")))
    if c:
        # 欄の文字から読んだだけの番号（text・digits）は図案が分からないので、テンプレートで書かれたものがあればそちらに
        best = [k for k, _ in c.most_common() if k[0] not in ("text", "digits")] or [c.most_common(1)[0][0]]
        t, col, st = best[0]
        n.update(t=t, color=col)
        if st:
            n["style"] = st
        else:
            n.pop("style", None)
    if n.get("code"):
        n.update(OFFICIAL_OP.get(lid.split("/")[0], {}))
        n.update(OFFICIAL.get((lid, n.get("code", "")), {}))
    n["op"] = lid.split("/")[0]
    return n


def nums_in(articles, lines):
    """記事の情報欄から、路線ごとの駅番号: {路線: [札]}。"""
    out = {l: [] for l in lines}
    for a in articles:
        e = _db().get(a) or {}
        for b in e.get("boxes") or ([e["box"]] if e.get("box") else []):
            f = sd.fields(b)
            for k, v in f.items():
                if not re.match(r"所属路線\d*$", k):
                    continue
                lids = [l for l in lids_of(v) if l in out]
                for l in lids:
                    if "新幹線" in l:   # 新幹線には駅番号が無い
                        continue
                    op = l.split("/")[0]
                    ns = sd.nums(sd.clean(f.get("駅番号" + k[4:], "")), sd.digit_ok([l]))
                    if not ns and k != "所属路線":   # 路線ごとの欄が空: 情報欄に1つだけの「駅番号」のうち、記号がこの路線のもの（国府駅の NH04）
                        ns = [n for n in sd.nums(sd.clean(f.get("駅番号", "")), sd.digit_ok([l]))
                              if l in code_lines(n["code"], op) or (not n["code"] and len(lids) == 1)]
                    # 何社かにまたがる記事の欄（熱海駅の「東海道線」）: 記号を使っている会社の路線にだけ付ける
                    ns = [n for n in ns if not n["code"] or not owners(n["code"]) or op in owners(n["code"])]
                    for n in ns:
                        n = unify(n, l)
                        if (n["code"], n["num"]) not in [(x["code"], x["num"]) for x in out[l]]:
                            out[l].append(n)
    return out
