"""動植物のデッキを作る。

    .venv/bin/python decks/organisms/build.py

1種類が1ノート（organisms.tsv の1行。sync.py が species.tsv から作る）。カードは写真→名前で、
動物はサブデッキ「動物」、植物（きのこ・海藻を含む）は「植物」に入る。写真が無い行は入れない。
"""
import re
import sys
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent

from ankigen import commons, data, deck  # noqa: E402

WIDTH = 500
SOURCE = "分類・学名・英名・保全状況: 日本語版ウィキペディア、Wikidata（未確認）　特徴: AI の下書き"
CLASS = {"哺乳類": "哺乳綱", "鳥類": "鳥綱", "爬虫類": "爬虫綱", "両生類": "両生綱", "昆虫": "昆虫綱"}
STATUS = {"EX": "絶滅（EX）", "EW": "野生絶滅（EW）", "CR": "深刻な危機（CR）", "EN": "危機（EN）", "VU": "危急（VU）",
          "NT": "準絶滅危惧（NT）", "LC": "低懸念（LC）", "DD": "データ不足（DD）"}


def tidy(v):
    """「偶蹄目/鯨偶蹄目」「エビ目(十脚目)」→ 先頭の呼び方だけ"""
    return re.split(r"[/(（<&]", v)[0].strip()


def main():
    config = deck.load_config(DECK_DIR)
    rows = [r for r in data.read_tsv(DECK_DIR / "organisms.tsv") if not r["skip"]]
    for r in rows:
        r["use"] = "" if r["image_fix"] == "-" else (r["image_fix"] or r["image"])
    media = commons.Media(DECK_DIR)
    media.prefetch([(f'og_{r["id"]}', r["use"]) for r in rows if r["use"]], WIDTH)
    notes, none = [], []
    for r in rows:
        img = None
        if r["use"]:
            try:
                img = media.ensure(f'og_{r["id"]}', r["use"], WIDTH)
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    media.save()
                    raise SystemExit(f'{r["name"]}: Commons に断られた（HTTP 429）。時間をおいてやり直す')
                print(f'[warn] {r["name"]}: HTTP {e.code}')
        if not img:
            none.append(r["name"])
            continue
        animal = r["kingdom"] == "動物"
        notes.append({
            "id": r["id"],
            "fields": {
                "ID": r["id"], "Name": r["name"], "Sci": r["sci"], "En": r["en"], "Group": r["group"],
                "Class": tidy(r["class"]) or CLASS.get(r["group"], ""), "Order": tidy(r["order"]),
                "Family": tidy(r["family"]), "Status": STATUS.get(r["status"], ""),
                "Image": deck.img(img), "ImageCredit": media.credit_line(img), "Note": r["note"], "Source": SOURCE,
                "IsAnimal": "1" if animal else "", "IsPlant": "" if animal else "1",
            },
            "media": [media.dir / img],
            "tags": [f'{r["kingdom"]}::{r["group"]}'],
        })
    media.save()
    if none:
        print("写真なしで外した:", "、".join(none))
    deck.build(config, notes)


if __name__ == "__main__":
    main()
