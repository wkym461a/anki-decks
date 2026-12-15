"""アメリカの州デッキを作る。

    .venv/bin/python decks/us_states/build.py           # デッキを作る（無い地図・州旗だけ用意する）
    .venv/bin/python decks/us_states/build.py --maps    # 地図をすべて描き直す

1州が1ノート（states.tsv の1行）で、問いは「地図→州名」。
「主要都市→州名」は、都市1つが1ノート（cities.tsv の1行。設定は cities.toml）。
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent

from ankigen import commons, data, deck, usmaps  # noqa: E402

SOURCE = "地図: Natural Earth（州の境界と国境、1:5000万）"
FLAG_WIDTH = 500
# 首都は州ではないが、「主要都市」の答えになるので、州と同じ形の欄を用意する
DC = {"id": "DC", "name_ja": "どの州にも属さない（コロンビア特別区）", "name_en": "District of Columbia",
      "capital": "", "region": "南部", "flag": "Flag of the District of Columbia.svg", "points": ""}


def bullets(text):
    items = [t.strip() for t in text.split("<br>") if t.strip()]
    return "<ul>" + "".join(f"<li>{t}</li>" for t in items) + "</ul>" if items else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true", help="地図をすべて描き直す")
    args = ap.parse_args()

    config = deck.load_config(DECK_DIR)
    city_config = deck.load_config(DECK_DIR, "cities.toml")
    city_config["back_html"] += config["back_html"]
    rows = data.read_tsv(DECK_DIR / "states.tsv")
    names = {r["id"]: r["name_ja"] for r in rows}
    names["DC"] = "ワシントンD.C."
    missing = set(names) ^ set(usmaps.states())
    if missing:
        raise ValueError(f"states.tsv と地図のデータで州が合わない: {sorted(missing)}")
    media = commons.Media(DECK_DIR)
    media.prefetch([(f'us_{r["id"].lower()}_flag', r["flag"]) for r in rows + [DC]], FLAG_WIDTH)
    notes, slides = [], {}
    for r in rows + [DC]:
        code = r["id"]
        wide, zoom = f"us_{code.lower()}_wide.png", f"us_{code.lower()}_zoom.png"
        if args.maps or not all((media.dir / f).exists() for f in (wide, zoom)):
            usmaps.render_wide(code, media.dir / wide)
            usmaps.render_zoom(code, names, media.dir / zoom)
        flag = media.ensure(f"us_{code.lower()}_flag", r["flag"], FLAG_WIDTH)
        files = [media.dir / f for f in (wide, zoom, flag) if f]
        fields = {
            "Code": code, "Name": r["name_ja"], "NameEn": r["name_en"], "Capital": r["capital"],
            "Region": r["region"],
            "MapWide": deck.img(wide, media.dir / wide), "MapZoom": deck.img(zoom, media.dir / zoom),
            "Points": bullets(r.get("points", "")), "Source": SOURCE,
            "Flag": deck.img(flag, media.dir / flag) if flag else "",
            "FlagCredit": media.credit_line(flag) if flag else "",
        }
        tags = [f'地域::{r["region"]}']
        slides[code] = (fields, tags, files)
        if code != "DC":
            notes.append({"id": code, "fields": fields, "tags": tags, "media": files,
                          "warn": "日本語の表記が未確認"})

    city_notes = []
    for c in data.read_tsv(DECK_DIR / "cities.tsv"):
        fields, tags, files = slides[c["state"]]
        cmap = f'us_city_{c["id"]}.png'
        if args.maps or not (media.dir / cmap).exists():
            usmaps.render_wide(c["state"], media.dir / cmap, city=(float(c["lon"]), float(c["lat"])))
        city_notes.append({
            "id": c["id"],
            "fields": dict(fields, CityID=c["id"], City=c["name_ja"], CityEn=c["name_en"], CityRank=c["rank"],
                           CityPop=f'{int(c["population"]):,}', CityMap="",
                           MapWide=deck.img(cmap, media.dir / cmap)),  # 州の全体図の代わりに、都市の位置に点を打った図
            "tags": tags + ["主要都市"], "media": files[1:] + [media.dir / cmap], "warn": "日本語の表記が未確認",
        })
    media.save()
    deck.build(config, notes, extra=[(city_config, city_notes)])


if __name__ == "__main__":
    main()
