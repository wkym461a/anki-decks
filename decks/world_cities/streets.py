"""都市の街並みの写真の候補（street_candidates.tsv）を作る。2026-12-30 に利用者の求めで足した。

    .venv/bin/python decks/world_cities/streets.py

利用者の求め: 裏面の写真は、その都市の街並みが分かるもの（メインストリートや建物が並んだ風景）を最優先にする。
Wikidata で、都市の中（P131 を2段まで）にある通り・広場・大通り・旧市街・歴史地区の項目のうち、画像（P18）のあるものを、
記事のある言語版の多い順に最大 PER_CITY 件取る（よく知られた通りほど上）。高速道路・県道などは外す。
候補から1枚を AI が目で見て選び、photos.tsv の fix 列に書く（候補に良いものが無ければ、今の写真のまま）。
"""
import re
import sys
import urllib.parse
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DECK_DIR.parent.parent))
sys.path.insert(0, str(DECK_DIR))
from ankigen import data  # noqa: E402
import sync  # noqa: E402

PER_CITY = 6
TYPES = "wd:Q79007 wd:Q174782 wd:Q54114 wd:Q676050 wd:Q15243209 wd:Q7543083"  # 通り・広場・大通り・旧市街・歴史地区・並木道
ROADS = re.compile(r"route|expressway|highway|motorway|freeway|interstate|prefectural road|national road|"
                   r"bypass|ring road|beltway|tunnel|bridge|autoroute|autobahn|autopista", re.I)
BAD_FILE = re.compile(r"\.(svg|png|tif|tiff|gif)$|map|plan|karte|aerial|luftbild|drone|night|nacht|"
                      r"\b1[5-9]\d\d\b|LCCN|NYPL|postcard|sign\b|schild", re.I)


def main():
    rows = data.read_tsv(DECK_DIR / "cities.tsv")
    out = []
    ids = [r["id"] for r in rows]

    def query(places):
        """places の中（P131 が直接その場所）の通りなど。2段の P131 をまとめてたどると時間切れになる"""
        return sync.sparql("""SELECT ?city ?s ?sLabel ?img ?n WHERE {
          VALUES (?d ?city) { %s } ?s wdt:P131 ?d . ?s wdt:P31 ?type . VALUES ?type { %s }
          ?s wdt:P18 ?img ; wikibase:sitelinks ?n .
          SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul". } }"""
                           % (" ".join(f"(wd:{d} wd:{c})" for d, c in places), TYPES))

    def districts(qs):
        """都市の区（行政区画で、P131 が直接その都市のもの）"""
        res = sync.sparql("""SELECT ?d ?city WHERE { VALUES ?city { %s } ?d wdt:P131 ?city .
          ?d wdt:P31/wdt:P279* wd:Q56061 . }""" % " ".join("wd:" + q for q in qs))
        return [(b["d"]["value"].rsplit("/", 1)[1], b["city"]["value"].rsplit("/", 1)[1]) for b in res]

    step = 10
    for i in range(0, len(ids), step):
        chunk = ids[i:i + step]
        res = query([(q, q) for q in chunk])
        have = {}
        for b in res:
            have[b["city"]["value"].rsplit("/", 1)[1]] = have.get(b["city"]["value"].rsplit("/", 1)[1], 0) + 1
        few = [q for q in chunk if have.get(q, 0) < 3]
        if few:
            try:
                ds = districts(few)
                for j in range(0, len(ds), 100):
                    res += query(ds[j:j + 100])
            except Exception as e:
                print("  区からは取れない:", few, str(e)[:60])
        by = {}
        for b in res:
            label, img = b["sLabel"]["value"], urllib.parse.unquote(b["img"]["value"].rsplit("/", 1)[1])
            if ROADS.search(label) or BAD_FILE.search(img):
                continue
            by.setdefault(b["city"]["value"].rsplit("/", 1)[1], {}).setdefault(img, (int(b["n"]["value"]), label))
        for q in chunk:
            best = sorted(by.get(q, {}).items(), key=lambda t: -t[1][0])[:PER_CITY]
            for img, (n, label) in best:
                out.append({"id": q, "file": img, "place": label, "langs": str(n)})
        print(i, len(out), flush=True)
    data.write_tsv(DECK_DIR / "street_candidates.tsv", out, ["id", "file", "place", "langs"],
                   "街並みの写真の候補（streets.py が作る）。file=Commons のファイル名 / place=写っている通り・広場の項目 / "
                   "langs=その項目のサイトリンクの数")
    print(f"{len({r['id'] for r in out})}都市に候補 → street_candidates.tsv")


if __name__ == "__main__":
    main()
