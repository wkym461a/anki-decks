"""列車が実際に走っている区間で、駅と路線を結び付ける（2026-12-25 に利用者の指示）。

国土数値情報（N02）の路線は正式な区間（線路名称）だけなので、山手線の東京駅のように、運転系統としては
その路線の駅で駅番号もあるのに、正式な区間の外にある駅が路線から漏れる。日本語版ウィキペディアの駅の記事の
情報欄（駅情報）の「所属路線」と前後の駅（cache/japan_railways/jawiki_infobox.json。前後の駅をたどって取ったもの）
から、次の2つを作る。

- extra_lines: 駅に足す路線（その駅の情報欄に、その路線の欄があり、その路線の駅番号と前後の駅があるもの）
- order: 路線の駅の並び（前後の駅をつないだ道筋。起点から終点へ。枝は分かれる所の後）

情報欄の路線は、路線の記事へのリンク（lines.tsv の wiki）と、1つの路線だけに当たる運転系統の記事
（sign_data.ALIAS。宇都宮線→東北線 など）で結ぶ。京浜東北線のように2つ以上の路線にまたがる運転系統は使わない。
「（〜直通含む）」のかっこの中のリンクは使わない。
"""
import collections
import json
import re
import time

import sign_data as sd

_DB = None
# 1つの路線だけに当たるが、ほかの路線の区間も走る運転系統（埼京線は山手線・赤羽線・東北線を走る）
MULTI = {"埼京線"}


def db():
    global _DB
    if _DB is None:
        for _ in range(5):   # 前後の駅をたどる取得が書いている最中のことがある
            try:
                _DB = json.load(open(sd.ROOT / "cache/japan_railways/jawiki_infobox.json"))
                break
            except json.JSONDecodeError:
                time.sleep(3)
    return _DB


def key(name, plain=False):
    """駅名をくらべるための形（記事名のかっこ・「駅」を外し、ヶ・ケをそろえる）。
    plain は「駅」の付かない駅名（国土数値情報の名前）: 「福井駅」（福井鉄道）の「駅」は外さない。"""
    n = re.sub(r"\s*\(.*?\)$", "", name or "").strip()
    n = n[:-1] if not plain and n.endswith("駅") and len(n) > 1 else n
    return n.translate(sd.VARIANT).replace(" ", "")


def _ops_text(f):
    return sd.clean(f.get("所属事業者", ""))


def box_names(f):
    """情報欄の「駅名」の欄の駅名の key（「JR西日本 山科駅」「京阪 京阪山科駅*」「山科駅<br/>京阪山科駅」）。"""
    v = sd.clean(f.get("駅名", ""))
    out = set()
    for part in re.split(r"<br\s*/?>", v):
        part = re.sub(r"<[^>]*>|\{\{[^{}]*\}\}|[*＊]", "", part).strip()
        if part:
            out.add(key(part.split()[-1]))
    return out


def box_entries(article, name=None):
    """記事の情報欄の、路線ごとの欄: [(路線の id の候補, 駅番号の有無, 前の駅の記事, 次の駅の記事, 会社の欄の文字)]。
    name を渡すと、「駅名」の欄がその駅の情報欄だけ（山科駅の記事の京阪山科駅の欄などを除く）。"""
    e = db().get(article) or {}
    out = []
    for b in e.get("boxes") or ([e["box"]] if e.get("box") else []):
        f = sd.fields(b)
        if name is not None:
            names = box_names(f)
            if names and key(name, plain=True) not in names:
                continue
        ops = _ops_text(f)
        for i in sorted({re.sub(r"\D", "", k) for k in f if re.match(r"(所属路線|前の駅|次の駅|駅番号)\d*$", k)}):
            ln = sd.clean(f.get("所属路線" + i, ""))
            ln = re.sub(r"（[^（）]*）", "", ln)          # 「（〜直通含む）」は使わない（記事名の半角かっこは残す）
            links = [x.split("|")[0].strip() for x in re.findall(r"\[\[([^\]]+)\]\]", ln)]
            if not links:
                continue
            t = links[0]
            cands = list(sd.wiki2line.get(t, []))
            if len(sd.ALIAS.get(t, [])) == 1 and t not in MULTI:
                cands += sd.ALIAS[t]
            if len(cands) > 1:   # 何社かにまたがる記事（東海道線など）は、会社の欄に出てくる会社のもの
                c2 = [c for c in cands if c.split("/")[0] in ops]
                cands = c2 or cands
            cands = list(dict.fromkeys(cands))
            if not cands:
                continue
            p, n = sd.nb(f.get("前の駅" + i)), sd.nb(f.get("次の駅" + i))
            # 路線ごとの欄が空なら、情報欄に1つだけの「駅番号」（京急蒲田駅の本線・空港線の KK11 など）
            dg = sd.digit_ok(cands)   # 数字だけの番号を振る路線（ゆいレールなど）
            ns = sd.nums(sd.clean(f.get("駅番号" + i, "")), dg) or sd.nums(sd.clean(f.get("駅番号", "")), dg)
            num = next((int(x["num"]) for x in ns if str(x.get("num", "")).isdigit()), None)
            # 駅番号の有無（路線を足すときに使う）は、記号の付いた番号だけで見る。数字だけの番号は、同じ記事にある
            # 別の駅の欄（人吉駅の記事にあるくま川鉄道の人吉温泉駅の欄など）と見分けにくいので数えない
            has = any(x.get("t") != "digits" for x in ns)
            out.append((cands, has, p and p["article"], n and n["article"], ops, num))
    return out


def extra_lines(articles, name):
    """駅（記事の並び・駅名）に足す路線の id。その駅の情報欄に、その路線の欄があり、その路線の駅番号があるもの。
    駅番号の無い路線は足さない（貨物線の区間や、BRT になった区間の欄と見分けられないため）。"""
    out = []
    for a in articles:
        for cands, has_num, p, n, _, _ in box_entries(a, name):
            if len(cands) == 1 and has_num and (p or n):
                out.append(cands[0])
    return list(dict.fromkeys(out))


_EDGES = None
NUMS = collections.defaultdict(dict)    # {路線の id: {駅名の key: 駅番号の数}}


def edges():
    """{路線の id: {駅名の key: {隣の駅名の key}}}（取ってある全部の記事から）。NUMS に駅番号の数（並べる向きに使う）。"""
    global _EDGES
    if _EDGES is None:
        g = collections.defaultdict(lambda: collections.defaultdict(set))
        for a in db():
            for cands, _, p, n, _, num in box_entries(a):
                if len(cands) != 1:
                    continue
                if num is not None:
                    NUMS[cands[0]].setdefault(key(a), num)
                for x in (p, n):
                    if x and key(x) != key(a):
                        g[cands[0]][key(a)].add(key(x))
                        g[cands[0]][key(x)].add(key(a))
        _EDGES = g
    return _EDGES


def order(lid, names, start, end, ring=False):
    """路線の駅（names: 駅名）を、前後の駅をつないで起点から並べる。つながらない駅があれば None。
    ring（起点と終点が同じ環状線）は起点から一回り（向きは呼ぶ側でそろえる）。"""
    g = edges().get(lid)
    if not g:
        return None
    want = {key(n, plain=True): n for n in names}
    adj = {k: {x for x in g.get(k, ()) if x in want} for k in want}
    s, t = key(start, plain=True), key(end, plain=True)
    if s not in adj:
        return None
    num = NUMS.get(lid, {})

    def nexts(u):
        """u の隣の駅を、駅番号が u より大きい（番号の順に進む）ものを先に、番号の小さい順に。"""
        cur = num.get(u)
        return sorted(adj[u], key=lambda v: (0 if cur is not None and num.get(v, -1) > cur else 1,
                                             num.get(v, 10 ** 6), v))

    def bfs_path(a, b, banned=frozenset()):
        prev = {a: None}
        q = collections.deque([a])
        while q:
            u = q.popleft()
            if u == b:
                break
            for v in nexts(u):
                if v not in prev and v not in banned:
                    prev[v] = u
                    q.append(v)
        if b not in prev:
            return None
        path = [b]
        while prev[path[-1]] is not None:
            path.append(prev[path[-1]])
        return path[::-1]

    if ring or s == t:
        # 一回り: 起点の隣の駅の1つから、起点に戻る道（起点を通らない）
        best = None
        for nb in nexts(s):   # 駅番号の順に進む向きを先に（同じ長さなら先のもの）
            others = adj[s] - {nb}
            for o in sorted(others):
                p = bfs_path(nb, o, banned={s})
                if p and (best is None or len(p) > len(best)):
                    best = p
        main = [s] + (best or [])
    else:
        main = bfs_path(s, t)
        if not main:
            return None
    out, seen = [], set(main)

    def branch(u):
        for v in nexts(u):
            if v not in seen:
                seen.add(v)
                out.append(v)
                branch(v)
    for u in main:
        out.append(u)
        branch(u)
    if len(seen) < len(want):
        return None
    return [want[k] for k in out]
