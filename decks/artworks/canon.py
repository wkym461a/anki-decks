"""canon.txt（時代・流派ごとの定番の作品）を読む。sync.py が使う。

    .venv/bin/python decks/artworks/canon.py   # 今の artworks.tsv と照らして、見つからない作品を数える
"""
import hashlib
import re
import sys
import unicodedata
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DECK_DIR.parent.parent))


def load():
    """[{id, order, area, era, movement, artist, work, place, kind}]"""
    out, head = [], None
    for raw in (DECK_DIR / "canon.txt").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("## "):
            head = [p.strip() for p in line[3:].split("|")]
        elif line and not line.startswith("#"):
            artist, _, works = line.partition(": ")
            for w in works.split(";"):
                w = w.strip()
                if not w:
                    continue
                kind = "彫刻" if w.startswith("*") else "絵画"
                w = w.lstrip("*")
                m = re.match(r"(.*?)〔(.*)〕$", w)
                work, place = (m.group(1), m.group(2)) if m else (w, "")
                artist_ = "" if artist == "-" else artist
                key = hashlib.sha1(f"{artist_}|{work}|{place}".encode()).hexdigest()[:8]
                out.append({"id": f"CN-{key}", "order": len(out), "area": head[0], "era": head[1],
                            "movement": head[2], "artist": artist_, "work": work, "place": place, "kind": kind})
    return out


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = re.sub(r"[（(].*?[）)]", "", s)
    s = s.replace("ヴァ", "バ").replace("ヴィ", "ビ").replace("ヴェ", "ベ").replace("ヴォ", "ボ").replace("ヴ", "ブ")
    return re.sub(r"[\s・･=＝\-‐―—–ー、,。.「」『』:：!！?？'’\"の]", "", s)


def same_artist(a, b):
    """作者名が同じ人を指していそうか（「ミケランジェロ」と「ミケランジェロ・ブオナローティ」など）。"""
    if not a or not b:
        return not a   # 一覧に作者が無い作品は、作者を見ない
    parts = [norm(p) for p in re.split(r"[・＝=、]", a) if len(norm(p)) >= 2]
    nb = norm(b)
    return norm(a) in nb or nb in norm(a) or any(p in nb for p in parts[-1:]) or (parts and parts[0] in nb)


def match(canon, rows):
    """{一覧の id: artworks.tsv の行} を返す。名前が同じ（片方がもう片方を含む）で、作者が合うもの。"""
    index = {}
    for r in rows:
        index.setdefault(norm(r["name_ja"]), []).append(r)
    out, used = {}, set()

    def find(c, fuzzy):
        n = norm(c["work"])
        cands = list(index.get(n, []))
        if not cands and fuzzy and len(n) >= 4:
            cands = [r for k, rs in index.items() for r in rs if k and (n in k or (len(k) >= 4 and k in n))]
        cands = [r for r in cands if r["id"] not in used and same_artist(c["artist"], r["creator"])
                 and (r["kind"] == c["kind"] or not c["artist"])]
        if c["place"]:
            hit = [r for r in cands if any(norm(p) in norm(r["collection"] + r["location"] + r["name_ja"])
                                           for p in c["place"].split("・") if len(norm(p)) >= 2)]
            cands = hit or ([] if not c["artist"] else cands)
        if cands:
            return min(cands, key=lambda r: (abs(len(norm(r["name_ja"])) - len(n)), -int(r.get("links") or 0)))

    for fuzzy in (False, True):   # 先に名前がぴったり同じものを決め、残りを「含む」で探す
        for c in canon:
            if c["id"] not in out:
                best = find(c, fuzzy)
                if best:
                    out[c["id"]] = best
                    used.add(best["id"])
    return out


if __name__ == "__main__":
    from ankigen import data
    canon = load()
    rows = data.read_tsv(DECK_DIR / "artworks.tsv")
    m = match(canon, rows)
    print(len(canon), "作品のうち", len(m), "件が今の表にある")
    for c in canon:
        r = m.get(c["id"])
        print("\t".join([c["id"], c["artist"], c["work"], c["place"], r["id"] if r else "", r["name_ja"] if r else "",
                         r["creator"] if r else ""]))
