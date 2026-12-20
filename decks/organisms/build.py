"""生物のデッキを作る。

    .venv/bin/python decks/organisms/build.py

1種類が1ノート（organisms.tsv の1行。sync.py が species.tsv から作る）。カードは写真→名前の1枚。
裏面にドメイン・界・門・綱・目・科・属・種を出す。写真が無い行は入れない。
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
SOURCE = "分類・学名・英名・保全状況: 日本語版ウィキペディア、Wikidata（未確認。被子植物の綱は従来の双子葉・単子葉）　特徴: AI の下書き"
CLASS = {"哺乳類": "哺乳綱", "鳥類": "鳥綱", "爬虫類": "爬虫綱", "両生類": "両生綱", "昆虫": "昆虫綱"}
STATUS = {"EX": "絶滅（EX）", "EW": "野生絶滅（EW）", "CR": "深刻な危機（CR）", "EN": "危機（EN）", "VU": "危急（VU）",
          "NT": "準絶滅危惧（NT）", "LC": "低懸念（LC）", "DD": "データ不足（DD）"}


def tidy(v):
    """「偶蹄目/鯨偶蹄目」「エビ目(十脚目)」→ 先頭の呼び方だけ"""
    return re.split(r"[/(（<&]", v)[0].strip()


GROUP_PHYLUM = {"哺乳類": "脊索動物門", "鳥類": "脊索動物門", "爬虫類": "脊索動物門", "両生類": "脊索動物門",
                "魚類": "脊索動物門", "昆虫": "節足動物門"}
PHYLUM_FIX = {"Pseudomonadota門": "シュードモナス門", "プロテオバクテリア門": "シュードモナス門", "フィルミクテス門": "バシラス門",
              "？前関節門": "前関節動物門", "渦鞭毛藻門": "渦鞭毛植物門"}
CLASS_FIX = {"Actinopteri": "条鰭綱", "硬骨魚綱": "条鰭綱", "γプロテオバクテリア綱": "ガンマプロテオバクテリア綱", "バチルス綱": "バシラス綱",
             "哺乳類": "哺乳綱", "鳥類": "鳥綱", "爬虫類": "爬虫綱", "両生類": "両生綱", "昆虫": "昆虫綱", "昆虫類": "昆虫綱",
             "鳥": "鳥綱"}
GYMNO = {"マツ目": "マツ綱", "ヒノキ目": "マツ綱", "ナンヨウスギ目": "マツ綱", "イチイ目": "マツ綱", "球果植物目": "マツ綱",
         "イチョウ目": "イチョウ綱", "ソテツ目": "ソテツ綱", "グネツム目": "グネツム綱", "ウェルウィッチア目": "グネツム綱"}
MONOCOT = {"イネ目", "キジカクシ目", "クサスギカズラ目", "ユリ目", "ヤシ目", "ショウガ目", "オモダカ目", "ツユクサ目",
           "ヤマノイモ目", "タコノキ目", "ショウブ目"}
BROWN = {"オクロ植物門", "不等毛植物門"}   # 褐藻・珪藻など。植物界には入れない


def classify(r):
    """ドメイン→属を、決まった呼び方にそろえる。記事と Wikidata の値はゆれが大きいので、分かるところは決め打ちにする。"""
    cat, group = r["kingdom"], r["group"]
    t = {k: tidy(r[k]).lstrip("†").strip() for k in ("t_kingdom", "t_phylum", "class", "order", "family", "genus")}
    for k in t:
        if "）" in t[k] or "グループ" in t[k]:
            t[k] = ""
    domain = {"細菌": "細菌（バクテリア）", "古細菌": "古細菌（アーキア）"}.get(cat, "真核生物")
    cls = CLASS_FIX.get(t["class"], t["class"]) or CLASS.get(group, "")
    phylum = t["t_phylum"]
    if phylum and not phylum.endswith(("門", "類")) and re.search(r"[ぁ-んァ-ヶ一-龥]", phylum):
        phylum += "門"
    phylum = PHYLUM_FIX.get(phylum, phylum)
    seed = cat == "植物" and group in ("樹木", "草花", "作物")
    if seed:
        cls = GYMNO.get(t["order"]) or cls
        if cls in GYMNO.values():
            phylum = "裸子植物門"
        else:
            phylum = "被子植物門"
            cls = "単子葉植物綱" if t["order"] in MONOCOT else "双子葉植物綱"
    if phylum in ("維管束植物門", "球果植物門", "球果植物", "裸子植物"):
        phylum = "裸子植物門" if cls in GYMNO.values() or "球果" in phylum or "裸子" in phylum else ""
    phylum = phylum or GROUP_PHYLUM.get(group, "")
    if group == "魚類" and not cls and phylum == "脊索動物門":
        cls = "条鰭綱"
    kingdom = t["t_kingdom"]
    if cat == "動物":
        kingdom = "動物界"
    elif cat == "菌類":
        kingdom = "菌界"
    elif cat == "植物":
        kingdom = "" if phylum in BROWN else "植物界"
    elif kingdom in ("動物", "植物"):
        kingdom = ""
    kingdom = {"Pseudomonadati界": "シュードモナス界"}.get(kingdom, kingdom)
    return {"Domain": domain, "Kingdom": kingdom, "Phylum": phylum, "Class": cls, "Order": t["order"],
            "Family": t["family"], "Genus": t["genus"]}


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
        binomial = " " in r["sci"] and r["rank"] in ("", "種", "亜種", "変種")
        tax = classify(r)
        genus = tax["Genus"] or (r["sci"].split(" ")[0] if binomial else "")
        if re.fullmatch(r"[A-Za-z ]+", genus):
            genus = f"<i>{genus}</i>"
        notes.append({
            "id": r["id"],
            "fields": {
                "ID": r["id"], "Name": r["name"], "Sci": r["sci"], "En": deck.listing(deck.listing(r["en"]), ", ") if "、" not in r["en"] else deck.listing(r["en"]), "Group": r["group"],
                "Class": tax["Class"], "Order": tax["Order"], "Family": tax["Family"],
                "Status": STATUS.get(r["status"], ""),
                "Image": deck.img(img), "ImageCredit": media.credit_line(img), "Note": r["note"], "Source": SOURCE,
                "IsAnimal": "", "IsPlant": "",
                "Domain": tax["Domain"], "Kingdom": tax["Kingdom"], "Phylum": tax["Phylum"],
                "Genus": genus, "Species": f'{r["name"]}（<i>{r["sci"]}</i>）' if binomial else "", "Retired": "",
            },
            "media": [media.dir / img],
            "tags": [f'{r["kingdom"]}::{r["group"]}' if r["kingdom"] != r["group"] else r["kingdom"]],
        })
    media.save()
    if none:
        print("写真なしで外した:", "、".join(none))
    deck.build(config, notes)


if __name__ == "__main__":
    main()
