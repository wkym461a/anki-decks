"""世界の自然地理のデッキを作る。

    .venv/bin/python decks/geography/build.py               # デッキを作る（無い地図だけ描く）
    .venv/bin/python decks/geography/build.py --maps        # 地図をすべて描き直す
    .venv/bin/python decks/geography/build.py --only id,id  # その ID の地図だけ描き直す

1つの地物が1ノート（features.tsv の1行。一覧は sync.py が作る）。カードは2種類:
    地図    赤で示した地図 → 名称
    所在地  名称 → 所在国すべて（所在国の欄があるものだけ。海・大陸などには作らない）
"""
import argparse
import multiprocessing
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DECK_DIR))

from ankigen import data, deck, flags  # noqa: E402

MEDIA = DECK_DIR / "media"
SOURCE = "衛星画像: NASA Earth Observatory（Blue Marble Next Generation）　地物の形と国境: Natural Earth　所在国: 国境データと重ねて機械的に出したもの"
_names = None


def files(row):
    return f'geo_{row["id"]}_q.jpg', f'geo_{row["id"]}_a.jpg'


def draw(row):
    import globe
    import sync
    from shapely.geometry import Point
    if row["shape"] == "point":
        geom = Point(float(row["lon"]), float(row["lat"]))
    else:
        geom, _ = sync.geometry(row["layer"], row["ne"].split("|"))
    q, a = files(row)
    globe.draw(geom, row["shape"], row["kind"], MEDIA / q, MEDIA / a, _names)
    return row["id"]


def main():
    global _names
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true")
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    only = {c.strip() for c in args.only.split(",") if c.strip()}
    config = deck.load_config(DECK_DIR)
    rows = [r for r in data.read_tsv(DECK_DIR / "features.tsv") if not r["skip"]]
    _names = {r["code"]: r["name_ja"] for r in data.read_tsv(ROOT / "decks" / "countries" / "countries.tsv")}
    _names["aq"] = "南極"
    codes = {name: code for code, name in _names.items()}
    MEDIA.mkdir(exist_ok=True)
    todo = [r for r in rows if (r["id"] in only if only else
                                args.maps or not all((MEDIA / f).exists() for f in files(r)))]
    if todo:
        print(f"地図を描く: {len(todo)} 件")
        with multiprocessing.get_context("fork").Pool(4) as pool:
            for i, _ in enumerate(pool.imap_unordered(draw, todo), 1):
                if i % 50 == 0:
                    print(f"  {i}/{len(todo)}", flush=True)
    notes = []
    for r in rows:
        q, a = files(r)
        countries = r["countries_fix"] or r["countries"]
        flagged, icons = [], []   # 国旗＋国名（裏面の「所在国」用）。「フランス（仏領ギアナ）」はフランスの国旗
        for c in [c for c in countries.split("、") if c]:
            icon = flags.icon(MEDIA, codes.get(c.split("（")[0], ""), "geo_flag_")
            if icon:
                icons.append(MEDIA / icon)
            flagged.append(flags.item(c, icon))
        notes.append({
            "id": r["id"],
            "fields": {
                "ID": r["id"], "Name": r["name"], "NameEn": r["name_en"], "Kind": r["kind"],
                "MapQuiz": deck.img(q), "MapAnswer": deck.img(a),
                "Countries": countries, "Size": r["size"], "Source": SOURCE,
                "AskCountry": "1" if countries else "",
                "CountryFlags": flags.listing(flagged),
            },
            "media": [MEDIA / q, MEDIA / a] + icons,
            "tags": ["分類::" + r["kind"].replace("・", "_")],
        })
    deck.build(config, notes)


if __name__ == "__main__":
    main()
