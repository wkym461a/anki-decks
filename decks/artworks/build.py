"""美術作品デッキを作る。

    .venv/bin/python decks/artworks/sync.py              # 一覧（artworks.tsv）を作り直す（選び方は sync.py の先頭）
    .venv/bin/python decks/artworks/build.py             # 足りない画像だけ取って .apkg を作る
    .venv/bin/python decks/artworks/build.py --only Q12418,Q45585   # 一部の作品だけ（見た目の確認用）

生データ: artworks.tsv（sync.py が作る。skip が 1 の行は入れない）、templates/（カードの HTML）。
画像は artworks.tsv の image 列（Wikimedia Commons のファイル名）から取り、credits.tsv に出どころを残す。
画像が無い（取れない）作品は、「作品名→作者」（作者が無ければ「作品名→所蔵」）のカードにする。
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
SOURCES = {
    "wikidata": "作品名・作者・年・所蔵・様式・技法: Wikidata（未確認）",
    "国宝一覧": "名称・作者・時代・技法・所蔵: ウィキペディア日本語版「国宝絵画の一覧」「国宝彫刻の一覧」（未確認）",
    "canon": "作品名・作者・時代・流派: AI が選んで書いたもの（未確認）",
    "wikidata＋国宝一覧": "作品名・作者・年・所蔵・様式: Wikidata、時代・技法: ウィキペディア日本語版の国宝の一覧（未確認）",
}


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
    rows = [r for r in data.read_tsv(DECK_DIR / "artworks.tsv")
            if not r["skip"] and r.get("canon") and (not only or r["id"] in only)]   # canon.txt にある作品だけ
    media = commons.Media(DECK_DIR)
    extra = {r["id"]: r for r in data.read_tsv(DECK_DIR / "images.tsv")}   # Commons 以外の画像
    media.prefetch([(f'art_{r["id"]}', r["image_fix"] or r["image"]) for r in rows if r["id"] not in extra],
                   IMAGE_WIDTH)
    notes, missing = [], 0
    for r in rows:
        title = r["image_fix"] or r["image"]
        try:  # image_fix は、Wikidata の画像が使えないときに手で指定した Commons のファイル名
            if r["id"] in extra:
                x = extra[r["id"]]
                image = media.ensure_url(f'art_{r["id"]}', x["url"], {
                    "author": x["credit"], "license": x["license"], "license_url": x["license_url"],
                    "source_url": x["page"]})
            else:
                image = media.ensure(f'art_{r["id"]}', title, IMAGE_WIDTH) if title else None
        except urllib.error.HTTPError as e:  # 大きすぎる画像は、Commons が縮小版を作れない（HTTP 422）
            if e.code == 429:   # 取りすぎと言われたら、画像なしの扱いにせず、止める（時間をおいてやり直す）
                media.save()
                raise SystemExit(f'{r["id"]} {r["name_ja"]}: Commons に断られた（HTTP 429）。時間をおいてやり直す')
            print(f'[warn] {r["id"]} {r["name_ja"]}: HTTP {e.code}')
            image = None
        if not image:   # 画像が無い作品は、作品名から答えるカードにする
            missing += 1
        name = r["canon_name"]
        creator = r["canon_artist"] or r["creator"]
        period = r["period_fix"] or r["period"] or r["era"]
        movement = r["movement_fix"] or r["school"]   # 流派・様式は canon.txt の区分（Wikidata の値は使わない）
        technique = r["technique_fix"] or r["technique"]
        tags = [f'種類::{r["kind"]}']
        tags += [f"作者::{tag(c)}" for c in creator.split("、") if c]
        tags += [f"所蔵::{tag(c)}" for c in r["collection"].split("、") if c]
        tags += [f"時代::{tag(p)}" for p in period.split("、") if p]
        tags += [f"様式::{tag(m)}" for m in movement.split("、") if m]
        tags += [f'指定::{r["designation"]}'] if r["designation"] else []
        notes.append({
            "id": r["id"],
            "fields": {
                "ID": r["id"], "Name": name, "NameEn": r["name_en"],
                "Creator": deck.listing(creator), "CreatorEn": deck.listing(r["creator_en"], ", ") if r["creator_en"] != creator else "",
                "Year": r["year"], "Type": r["kind"],
                "Collection": deck.listing(r["collection"]),
                "Location": deck.listing(r["location"]) if r["location"] != r["collection"] else "",
                "Country": deck.listing(r["country"]), "Movement": deck.listing(movement),
                "Image": deck.img(image) if image else "", "Fame": "",
                "ImageCredit": (media.credit_line(image) + ("" if r["id"] in extra else "（Wikimedia Commons）"))
                               if image else "",
                "ImageNote": r.get("image_note", "") if image else "",
                "Source": SOURCES.get(r["source"], SOURCES["wikidata"]),
                "Period": deck.listing(period), "Technique": deck.listing(technique), "Designation": r["designation"], "Reading": "",
                "AskCreator": name if not image and creator else "",
                "AskCollection": "",   # 2026-12-18 から使わない（作品名→所蔵の問いをやめた）
            },
            "media": [media.dir / image] if image else [],
            "tags": tags,
            "warn": "",
        })
    print(f"画像なし {missing} 件")
    media.save()
    deck.build(config, notes)


if __name__ == "__main__":
    main()
