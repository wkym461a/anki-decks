"""美術作品デッキを作る。

    .venv/bin/python decks/artworks/sync.py              # Wikidata から一覧（artworks.tsv）を作り直す
    .venv/bin/python decks/artworks/build.py             # 足りない画像だけ取って .apkg を作る
    .venv/bin/python decks/artworks/build.py --only Q12418,Q45585   # 一部の作品だけ（見た目の確認用）

生データ: artworks.tsv（sync.py が作る。skip が 1 の行は入れない）、templates/（カードの HTML）。
画像は artworks.tsv の image 列（Wikimedia Commons のファイル名）から取り、credits.tsv に出どころを残す。
"""
import argparse
import sys
import urllib.error
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import commons, data, deck  # noqa: E402

IMAGE_WIDTH = 960
SOURCE = "作品名・作者・年・所蔵先: Wikidata（未確認）"


def tag(text):
    return text.replace(" ", "_").replace("　", "_")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="この Wikidata の番号だけ作る（カンマ区切り）")
    args = ap.parse_args()
    only = {c.strip().upper() for c in args.only.split(",") if c.strip()}

    config = deck.load_config(DECK_DIR)
    if only:
        config["output"] = "sample-" + config["output"]
    rows = [r for r in data.read_tsv(DECK_DIR / "artworks.tsv") if not r["skip"] and (not only or r["id"] in only)]
    media = commons.Media(DECK_DIR)
    media.prefetch([(f'art_{r["id"]}', r["image_fix"] or r["image"]) for r in rows], IMAGE_WIDTH)
    notes = []
    for r in rows:
        try:  # image_fix は、Wikidata の画像が使えないときに手で指定した Commons のファイル名
            image = media.ensure(f'art_{r["id"]}', r["image_fix"] or r["image"], IMAGE_WIDTH)
        except urllib.error.HTTPError as e:  # 大きすぎる画像は、Commons が縮小版を作れない（HTTP 422）
            print(f'[warn] {r["id"]} {r["name_ja"]}: HTTP {e.code}')
            image = None
        if not image:
            print(f'[skip] {r["id"]} {r["name_ja"]}: 画像が取れない（artworks.tsv の image_fix に別の画像を書く）')
            continue
        tags = [f"種類::{tag(t)}" for t in r["type"].split("、") if t]
        tags += [f"作者::{tag(c)}" for c in r["creator"].split("、") if c]
        tags += [f"所蔵::{tag(c)}" for c in r["collection"].split("、") if c]
        notes.append({
            "id": r["id"],
            "fields": {
                "ID": r["id"], "Name": r["name_ja"] or r["name_en"], "NameEn": r["name_en"] if r["name_ja"] else "",
                "Creator": r["creator"], "CreatorEn": r["creator_en"] if r["creator_en"] != r["creator"] else "",
                "Year": r["year"], "Type": r["type"],
                "Collection": r["collection"], "Location": r["location"] if r["location"] != r["collection"] else "",
                "Country": r["country"], "Movement": r["movement"],
                "Image": deck.img(image),
                "Fame": f'<span class="num">{r["links"]}</span> の言語版に記事がある'
                        f'<span class="rank">{len(rows) if not only else 300}件中 {r["rank"]}位</span>',
                "ImageCredit": media.credit_line(image), "Source": SOURCE,
            },
            "media": [media.dir / image],
            "tags": tags,
            "warn": "" if r["name_ja"] else "日本語名なし",
        })
    media.save()
    deck.build(config, notes)


if __name__ == "__main__":
    main()
