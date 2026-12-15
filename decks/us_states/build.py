"""アメリカの州デッキを作る。

    .venv/bin/python decks/us_states/build.py           # デッキを作る（無い地図だけ描く）
    .venv/bin/python decks/us_states/build.py --maps    # 地図をすべて描き直す

1州が1ノート（states.tsv の1行）。問いは「地図→州名」。
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent

from ankigen import data, deck, usmaps  # noqa: E402

SOURCE = "地図: Natural Earth（州の境界、1:5000万）"


def bullets(text):
    items = [t.strip() for t in text.split("<br>") if t.strip()]
    return "<ul>" + "".join(f"<li>{t}</li>" for t in items) + "</ul>" if items else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true", help="地図をすべて描き直す")
    args = ap.parse_args()

    config = deck.load_config(DECK_DIR)
    rows = data.read_tsv(DECK_DIR / "states.tsv")
    names = {r["id"]: r["name_ja"] for r in rows}
    missing = set(names) ^ (set(usmaps.states()) - {"DC"})
    if missing:
        raise ValueError(f"states.tsv と地図のデータで州が合わない: {sorted(missing)}")
    media = DECK_DIR / "media"
    media.mkdir(exist_ok=True)
    notes = []
    for r in rows:
        code = r["id"]
        wide, zoom = f"us_{code.lower()}_wide.png", f"us_{code.lower()}_zoom.png"
        if args.maps or not (media / wide).exists():
            usmaps.render_wide(code, media / wide)
            if not usmaps.render_zoom(code, names, media / zoom):
                (media / zoom).unlink(missing_ok=True)
        if not (media / zoom).exists():
            zoom = ""
        files = [media / f for f in (wide, zoom) if f]
        fields = {
            "Code": code, "Name": r["name_ja"], "NameEn": r["name_en"], "Capital": r["capital"],
            "Region": r["region"],
            "MapWide": deck.img(wide, media / wide), "MapZoom": deck.img(zoom, media / zoom) if zoom else "",
            "Points": bullets(r.get("points", "")), "Source": SOURCE,
        }
        notes.append({"id": code, "fields": fields, "tags": [f'地域::{r["region"]}'], "media": files,
                      "warn": "日本語の表記が未確認"})
    deck.build(config, notes)


if __name__ == "__main__":
    main()
