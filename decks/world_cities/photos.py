"""世界の主要都市デッキの、裏面に載せる都市の風景写真を選ぶ（photos.tsv を作る）。

    .venv/bin/python decks/world_cities/photos.py

2026-12-29 に利用者の指示: 都市を思い浮かべやすいように、各スライドにその都市の風景（できるだけ引き・外観の写真）を載せる。
写真は Wikimedia Commons のもの。どの写真にするかは、Wikidata の都市の項目に付いている画像から、次の順で選ぶ:
  1. 画像（P18）。ただし、何枚かを組み合わせた画像（ファイル名に montage・collage など）は後回し
  2. パノラマ（P4291 panoramic view）
  3. 夜景（P3451 nighttime view）
  4. 組み合わせた画像（P18）
空撮（P8592 aerial view）と、ファイル名から航空機・ヘリ・人工衛星から撮ったと分かる写真は使わない
（2026-12-29 に利用者の指示: 引きすぎの写真ではなく、街並みや建物の特徴が分かる程度の引きの景色にする）。
photos.tsv の fix 列に Commons のファイル名を書くと、自動で選んだものより優先する（「-」なら載せない）。
fix 列は作り直しても残す。

2026-12-30 に利用者の指示: 街並みが分かる写真（メインストリートや建物が並んだ風景）を最優先にする。
streets.py が Wikidata の通り・広場などの項目の画像を候補（street_candidates.tsv）にし、AI が目で見て選んだものを
street 列に書く（auto より優先、fix より後）。street 列も作り直しても残す。
"""
import re
import sys
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(DECK_DIR))
from ankigen import data  # noqa: E402
import sync  # noqa: E402

TSV = DECK_DIR / "photos.tsv"
COLUMNS = ["id", "name_ja", "auto", "prop", "street", "fix"]
COMMENT = (
    "都市の風景写真（photos.py が作る。fix 列だけ手で直す）。\n"
    "auto=Wikidata から自動で選んだ Commons のファイル名、prop=その出どころ（P18 画像／P4291 パノラマ／P3451 夜景／P18組合せ）\n"
    "street=街並みの写真（streets.py の候補から AI が目で見て選んだ Commons のファイル名。auto より優先）\n"
    "fix=手で決めた Commons のファイル名（street・auto より優先。「-」なら写真を載せない）"
)
# 航空機・ヘリ・人工衛星から撮った、引きすぎの写真（ファイル名で見分ける）。2026-12-29 に利用者の指示で使わない
AERIAL = re.compile(r"aerial|a[eé]rea|a[eé]rienne|luftbild|luftaufnahme|luchtfoto|flygfoto|from (the )?(air|above|plane|airplane|helicopter)|"
                    r"drone|dji|birds?[- ]?eye|helicopter|airplane|ortho|satellite|sentinel|landsat|\bISS\d|iss0|from space|nasa|"
                    r"copernicus|pl[eé]iades|worldview|astronaut|map\b|空撮|航空写真", re.I)
COLLAGE = re.compile(r"montage|collage|collag|mosaic|composite|montaje|montagem|collection|コラージュ", re.I)


def first(e, prop):
    vals = [c["mainsnak"]["datavalue"]["value"] for c in sync.best_claims(e, prop)]
    return [v for v in vals if isinstance(v, str)]


def pick(e):
    p18 = first(e, "P18")
    for f in p18:
        if not COLLAGE.search(f) and not AERIAL.search(f):
            return f, "P18"
    for prop in ("P4291", "P3451"):
        for f in first(e, prop):
            if not AERIAL.search(f):
                return f, prop
    for f in p18:
        if not AERIAL.search(f):
            return f, "P18組合せ"
    return "", ""


def main():
    cities = data.read_tsv(DECK_DIR / "cities.tsv")
    old = {r["id"]: r for r in data.read_tsv(TSV)} if TSV.exists() else {}
    ents = sync.entities([r["id"] for r in cities], props="claims")
    rows = []
    for r in cities:
        e = ents.get(r["id"], {})
        auto, prop = pick(e)
        rows.append({"id": r["id"], "name_ja": r["name_ja"], "auto": auto, "prop": prop,
                     "street": old.get(r["id"], {}).get("street", ""),
                     "fix": old.get(r["id"], {}).get("fix", "")})
    data.write_tsv(TSV, rows, COLUMNS, COMMENT)
    from collections import Counter
    print(f"{len(rows)} 都市 → {TSV}")
    print(Counter(r["prop"] or "なし" for r in rows))


if __name__ == "__main__":
    main()
