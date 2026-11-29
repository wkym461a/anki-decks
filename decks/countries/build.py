"""国デッキを作る。

    .venv/bin/python decks/countries/build.py            # 足りない画像だけ用意して .apkg を作る
    .venv/bin/python decks/countries/build.py --maps     # 地図をすべて描き直す
    .venv/bin/python decks/countries/build.py --only jp,nr,fr   # 一部の国だけ（見た目の確認用）

生データ: countries.tsv、templates/（カードの HTML）。scope が territory の行はデッキに入れない。
国旗は countries.tsv の flag 列（Wikimedia Commons のファイル名）から取り、credits.tsv に出どころを残す。
"""
import argparse
import sys
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import commons, data, deck, maps  # noqa: E402

FLAG_WIDTH = 500


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true", help="地図をすべて描き直す")
    ap.add_argument("--only", default="", help="この国コードだけ作る（カンマ区切り）")
    args = ap.parse_args()
    only = {c.strip().lower() for c in args.only.split(",") if c.strip()}

    config = deck.load_config(DECK_DIR)
    if only:
        config["output"] = "sample-" + config["output"]
    rows = data.read_tsv(DECK_DIR / "countries.tsv")
    names_ja = {r["code"]: r["name_ja"] for r in rows}
    media = commons.Media(DECK_DIR)
    notes = []

    for r in rows:
        code = r["code"]
        if r["scope"] == "territory" or (only and code not in only):
            continue
        flag = media.ensure(f"country_{code}_flag", r["flag"], FLAG_WIDTH) if r["flag"] else None
        if not flag:
            print(f"[skip] {code}: 国旗なし")
            continue
        wide, zoom = f"country_{code}_wide.png", f"country_{code}_zoom.png"
        if args.maps or not (media.dir / wide).exists() or not (media.dir / zoom).exists():
            capital = None
            if r["capital_ja"] and r.get("capital_lat") and r.get("capital_lon"):
                capital = (r["capital_ja"], float(r["capital_lon"]), float(r["capital_lat"]))
            ok = maps.render_country_wide(code, names_ja, media.dir / wide) \
                and maps.render_country_zoom(code, media.dir / zoom, capital)
            if not ok:
                print(f"[warn] {code}: 国境データに無いので地図なし")
        has_maps = (media.dir / wide).exists() and (media.dir / zoom).exists()
        files = [media.dir / flag] + ([media.dir / wide, media.dir / zoom] if has_maps else [])
        notes.append({
            "id": code,
            "fields": {
                "Code": code,
                "Name": r["name_ja"],
                "NameEn": r["name_en"],
                "Capital": r["capital_ja"],
                "Region": r["region"],
                "Currency": r["currency"],
                "Languages": r["languages"],
                "Flag": deck.img(flag),
                "MapWide": deck.img(wide) if has_maps else "",
                "MapZoom": deck.img(zoom) if has_maps else "",
                "Note": r["note"],
                "FlagCredit": media.credit_line(flag),
                "Source": "地図: Natural Earth",
            },
            "media": files,
            "tags": [r["region"].replace(" ", "_")] if r["region"] else [],
            "warn": "" if has_maps else "地図なし",
        })

    deck.build(config, notes)


if __name__ == "__main__":
    main()
