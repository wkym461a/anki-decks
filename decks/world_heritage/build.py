"""世界遺産デッキを作る。

    .venv/bin/python decks/world_heritage/build.py            # 足りない画像だけ用意して .apkg を作る
    .venv/bin/python decks/world_heritage/build.py --maps     # 地図をすべて描き直す

生データ: sites.tsv（遺産）、../countries/countries.tsv（国名）、templates/（カードの HTML）。
写真は sites.tsv の photo 列（Wikimedia Commons のファイル名）から取り、credits.tsv に出どころを残す。
"""
import argparse
import sys
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(DECK_DIR))
from ankigen import commons, data, deck, maps  # noqa: E402
import sync  # noqa: E402

PHOTO_WIDTH = 960


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true", help="地図をすべて描き直す")
    args = ap.parse_args()

    config = deck.load_config(DECK_DIR)
    names_ja = {r["code"]: r["name_ja"] for r in data.read_tsv(ROOT / "decks" / "countries" / "countries.tsv")}
    unesco = sync.load_unesco()
    media = commons.Media(DECK_DIR)
    notes = []

    for r in data.read_tsv(DECK_DIR / "sites.tsv"):
        sid = r["id"]
        if not r["name_ja"]:
            print(f"[skip] {sid}: 日本語名が空")
            continue
        files = []

        photo = media.ensure(f"wh_{sid}_photo", r["photo"], PHOTO_WIDTH) if r["photo"] else None
        if photo:
            files.append(media.dir / photo)

        codes = [c for c in r["countries"].split(",") if c]
        map_name = f"wh_{sid}_map.png"
        if args.maps or not (media.dir / map_name).exists():
            points = unesco.get(sid, {}).get("components") or []
            if r["lat"] and r["lon"]:
                points = points or [(float(r["lon"]), float(r["lat"]))]
            if points:
                maps.render_site(points, codes, names_ja, media.dir / map_name)
        if (media.dir / map_name).exists():
            files.append(media.dir / map_name)
        else:
            map_name = ""

        warn = []
        if not r["checked"]:
            warn.append("名前・経緯が未確認")
        if not photo:
            warn.append("写真なし")
        notes.append({
            "id": sid,
            "fields": {
                "ID": sid,
                "Name": r["name_ja"],
                "NameEn": r["name_en"],
                "Country": "・".join(names_ja.get(c, c.upper()) for c in codes),
                "Category": r["category"],
                "Year": r["year"],
                "Criteria": r["criteria"],
                "Danger": "危機遺産" if r["danger"] else "",
                "Summary": r["summary"],
                "Note": r["note"],
                "Photo": deck.img(photo),
                "Map": deck.img(map_name),
                "PhotoCredit": media.credit_line(photo) if photo else "",
                "Source": r["sources"] or f"ユネスコ世界遺産センター whc.unesco.org/en/list/{sid}",
            },
            "tags": [t.replace(" ", "_") for t in [r["category"]] + [names_ja.get(c, c.upper()) for c in codes] if t],
            "media": files,
            "warn": "、".join(warn),
        })

    deck.build(config, notes)


if __name__ == "__main__":
    main()
