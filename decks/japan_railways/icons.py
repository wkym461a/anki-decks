"""裏面のアイコン（会社・路線・駅番号の札）と駅名標の画像（2026-12-25〜26 に利用者と決めた）。

- 会社アイコン: cache/japan_railways/logos/_company_marks.json（会社のマークだけ。社名の文字は除く）
- 路線アイコン: logos/_line_marks.json
- 駅番号の札: 駅名標と同じデータ（signs.sign_data）に、情報欄から読んだ番号を足す。図案は numdesign.py で路線ごとにそろえる
- 駅番号が無い路線 → その路線の路線アイコン → それも無ければ会社アイコン（同じものが並んでもよい）
- 路線の見出し（会社アイコン＋路線アイコン）は、路線アイコンが無ければ会社アイコンだけ（会社アイコンで代えない）
- 駅の見出しの札は、自分の駅の札に続けて、乗り換え先の駅（stations.tsv の transfer）の札を薄くして並べる
- 乗換の欄の各駅には、その駅自身の札だけ
- 路線のスライドでは、いま見ている路線の番号を先に、その路線の図案で
画像はデッキの media/ に rail_logo_*・rail_num_*・rail_sign_* の名前で置く（中身のハッシュで名前を付け、同じものは描き直さない）。
"""
import hashlib
import html
import json
import re
import shutil
from pathlib import Path

import numdesign as nd
import sign_data as sd
import signs

DECK = Path(__file__).resolve().parent
MEDIA = DECK / "media"
LOGOS = signs.LOGOS
CM = json.loads((LOGOS / "_company_marks.json").read_text(encoding="utf-8"))
CM_ALIAS = {"WILLER　TRAINS": "北近畿タンゴ鉄道", "アイジーアールいわて銀河鉄道": "IGRいわて銀河鉄道"}
LM = json.loads((LOGOS / "_line_marks.json").read_text(encoding="utf-8"))
LICENCE = json.loads((LOGOS / "_licence.json").read_text(encoding="utf-8"))
NUM_PX = 96


def _h(s):
    return hashlib.sha1(s.encode() if isinstance(s, str) else s).hexdigest()[:12]


def company(op):
    f = CM.get(CM_ALIAS.get(op, op))
    return [f] if f else []


def line_marks(lid):
    return list(LM.get(lid, []))


def base_name(title):
    """記事名・駅名 → 比べる形（「駅」と後ろのかっこを除き、異体字をそろえる）。"""
    t = re.sub(r"\s*[（(].*?[）)]\s*$", "", title or "")
    t = re.sub(r"駅$", "", t)
    return t.translate(sd.VARIANT).replace(" ", "")


class Icons:
    def __init__(self, stations, lines):
        self.st = stations            # id → stations.tsv の行
        self.lines = lines            # id → lines.tsv の行
        self.jobs = {}                # 描く PNG: ファイル名 → SVG
        self.used = []                # いまのノートで使った画像（media に入れるもの）
        self.credit = {}              # いまのノートで使ったロゴ・記号の出どころ: 元のファイル名 → 出どころ
        self._nbl = {}
        self.by_label = {}
        for sid, r in stations.items():
            self.by_label.setdefault(r["label"], []).append(sid)
        self._index = None

    # ── 画像 ──
    def begin(self):
        self.used, self.credit = [], {}

    def logo(self, f, cls, title=""):
        p = LOGOS / f
        if not (p.exists() and p.stat().st_size):
            return ""
        name = f"rail_logo_{_h(p.read_bytes())}{p.suffix.lower()}"
        dst = MEDIA / name
        if not dst.exists():
            shutil.copy(p, dst)
        self.used.append(dst)
        self.credit[f] = LICENCE.get(f, {})
        t = f' title="{html.escape(title)}"' if title else ""
        return f'<img class="{cls}" src="{name}"{t}>'

    def num(self, n, gray=False, title=""):
        svg = signs.num_svg(n, NUM_PX)
        name = f"rail_num_{_h(svg)}.png"
        self.jobs[name] = svg
        self.used.append(MEDIA / name)
        t = f' title="{html.escape(title)}"' if title else ""
        return f'<img class="rl-ico num{" gray" if gray else ""}" src="{name}" alt="{html.escape(n["code"] + n["num"])}"{t}>'

    # ── 駅番号 ──
    def nums_by_line(self, sid):
        """デッキの駅の路線ごとの駅番号: [(路線, [札])]。駅名標の番号に、情報欄から読んだ番号を足す。"""
        if sid in self._nbl:
            return self._nbl[sid]
        st = self.st[sid]
        lines = st["lines"].split("|")
        mine = nd.nums_in(st["wiki"].split("|"), lines)
        out = []
        for lid in lines:
            ns = []
            if "新幹線" not in lid:
                try:
                    d = signs.sign_data(sid, lid)
                except KeyError:
                    d = None
                if d:
                    ns = ([d["num"]] if d.get("num") else []) + list(d.get("extra") or [])
                have = {(x["code"], x["num"]) for x in ns}
                ns += [n for n in mine.get(lid, []) if (n["code"], n["num"]) not in have]
            ns = [n for n in ns if n and n.get("num") not in (None, "")]
            out.append((lid, [nd.unify(n, nd.owner_line(n["code"], lid, lines)) for n in ns]))
        self._nbl[sid] = out
        return out

    def partners(self, sid):
        out = []
        for lab in self.st[sid].get("transfer", "").split("|"):
            for x in self.by_label.get(lab, []):
                if x != sid and x not in out:
                    out.append(x)
        return out

    def station_icons(self, sid, partners=True, cur=None):
        """駅の札: 自分の駅の路線ごとの札（番号が無い路線は路線アイコン → 会社アイコン）、続けて乗り換え先の札を薄く。
        cur（路線のスライドでいま見ている路線）があれば、その路線の番号を先に、その路線の図案で。"""
        own, xf, seen = [], [], set()
        groups = [(False, sid)] + [(True, x) for x in (self.partners(sid) if partners else [])]
        for gray, x in groups:
            nl = self.nums_by_line(x)
            if cur and not gray:
                nl = sorted(nl, key=lambda t: t[0] != cur)
                nl = [(l, [nd.unify(n, cur) if l == cur and n["code"] else n for n in ns]) for l, ns in nl]
            for lid, ns in nl:
                out = xf if gray else own
                name = self.lines[lid]["name"] if lid in self.lines else lid
                if ns:
                    for n in ns:
                        if (n["code"], n["num"]) in seen:
                            continue
                        seen.add((n["code"], n["num"]))
                        out.append(self.num(n, gray, name))
                else:
                    lm = line_marks(lid)
                    for f in (lm[:1] or company(lid.split("/")[0])):
                        out.append(self.logo(f, f'rl-ico num alt{" gray" if gray else ""}', f"{name}（駅番号なし）"))
        return "".join(own) + "".join(xf)

    def line_title(self, lid):
        """路線の見出し: 会社アイコン＋路線アイコン（路線アイコンが無ければ会社アイコンだけ）。"""
        return "".join(self.logo(f, "rl-ico") for f in company(lid.split("/")[0]) + line_marks(lid))

    # ── 路線のスライドの駅（デッキに無い駅も） ──
    def _articles(self):
        """(比べる形の駅名, 路線) → 記事。全記事の情報欄の所属路線から。"""
        if self._index is None:
            idx = {}
            for a, e in signs.db().items():
                for b in e.get("boxes") or ([e["box"]] if e.get("box") else []):
                    for k, v in sd.fields(b).items():
                        if re.match(r"所属路線\d*$", k):
                            for l in nd.lids_of(v):
                                idx.setdefault((base_name(a), l), a)
            self._index = idx
        return self._index

    def line_station(self, name, lid):
        """路線 lid のスライドの駅 name（「○○駅」）の札。"""
        b = base_name(name)
        for sid, r in self.st.items():   # デッキの駅: その路線を通る駅
            if lid in r["lines"].split("|") and base_name(r["name"]) == b:
                return self.station_icons(sid, cur=lid)
        a = self._articles().get((b, lid))
        ns = nd.nums_in([a], [lid])[lid] if a else []
        lname = self.lines[lid]["name"]
        if ns:
            return "".join(self.num(nd.unify(n, lid), False, lname) for n in ns)
        lm = line_marks(lid)
        return "".join(self.logo(f, "rl-ico num alt", f"{lname}（駅番号なし）") for f in (lm[:1] or company(lid.split("/")[0])))

    # ── 駅名標 ──
    def signs_html(self, sid):
        """駅の路線ごとの駅名標（図案のある路線だけ）。見出しは会社アイコン＋路線アイコン＋路線名。"""
        try:
            want = signs.signs()[sid]["want"]
        except KeyError:
            return ""
        rows = []
        for lid in want:
            svg = signs.sign_svg(sid, lid)
            if not svg:
                continue
            name = f"rail_sign_{_h(svg)}.png"
            self.jobs[name] = svg
            self.used.append(MEDIA / name)
            head = f'<div class="rl-head">{self.line_title(lid)}{html.escape(self.lines[lid]["name"])}</div>'
            rows.append(f'<div class="rl-line">{head}<img class="rl-sign" src="{name}"></div>')
        return '<div class="rl-signs">' + "".join(rows) + "</div>" if rows else ""

    def credits_text(self):
        """いまのノートで使ったロゴ・記号のうち、作者の表示が要るもの（CC BY など）と、公式サイトからの引用。"""
        out = []
        for f, c in sorted(self.credit.items()):
            lic = c.get("licence", "")
            if lic.startswith("CC BY"):
                a = c.get("author") or "作者"
                out.append(f"{html.escape(f)}: {html.escape(a)}（{html.escape(lic)}）")
            elif "引用" in lic or "切り出" in lic:
                out.append(f"{html.escape(f)}: {html.escape(c.get('page') or c.get('url', ''))}（引用）")
        return "　".join(out)

    # ── 描く ──
    def render(self, jobs=3):
        todo = [(svg, MEDIA / name) for name, svg in self.jobs.items() if not (MEDIA / name).exists()]
        if not todo:
            return 0
        from concurrent.futures import ProcessPoolExecutor
        chunks = [todo[i::jobs] for i in range(jobs)]
        with ProcessPoolExecutor(max_workers=jobs) as ex:
            list(ex.map(_render_chunk, chunks))
        return len(todo)


def _render_chunk(items):
    signs.render([(svg, str(p)) for svg, p in items])
    return len(items)
