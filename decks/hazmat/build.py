"""危険物デッキを作る（第1類〜第6類の物質）。

    .venv/bin/python decks/hazmat/build.py

生データ: substances.tsv（第4類の物質）、others.tsv（第1・2・3・5・6類の物質）。どちらも1物質が1ノート。
templates/（カードの HTML）。画像は無い。
"""
import re
import sys
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data, deck  # noqa: E402

# 類の名前（消防法 別表第一）
CLASS_NAMES = {1: "酸化性固体", 2: "可燃性固体", 3: "自然発火性物質及び禁水性物質",
               4: "引火性液体", 5: "自己反応性物質", 6: "酸化性液体"}
# 第4類の指定数量（危険物の規制に関する政令 別表第三）。{(品名, 区分): 数量}
QUANTITY = {
    ("特殊引火物", ""): "50 L",
    ("第1石油類", "非水溶性液体"): "200 L", ("第1石油類", "水溶性液体"): "400 L",
    ("アルコール類", ""): "400 L",
    ("第2石油類", "非水溶性液体"): "1,000 L", ("第2石油類", "水溶性液体"): "2,000 L",
    ("第3石油類", "非水溶性液体"): "2,000 L", ("第3石油類", "水溶性液体"): "4,000 L",
    ("第4石油類", ""): "6,000 L",
    ("動植物油類", ""): "10,000 L",
}
# 第4類の危険等級（危険物の規制に関する規則 39条の2）
GRADE = {"特殊引火物": "I", "第1石油類": "II", "アルコール類": "II"}
# 第4類のほかの類の、指定数量と危険等級（同じ別表第三と規則39条の2）。{(類, 品名): (数量, 等級)}。
# 品名で決まらず、試験で分かる性状（第1種・第2種…）で決まるものは、類ごとの値（品名を "" にした行）を使う。
OTHER_QUANTITY = {
    (1, ""): ("第1種 50 kg／第2種 300 kg／第3種 1,000 kg（性状で決まる）", "I／II／III"),
    (2, "硫化りん"): ("100 kg", "II"), (2, "赤りん"): ("100 kg", "II"), (2, "硫黄"): ("100 kg", "II"),
    (2, "鉄粉"): ("500 kg", "III"),
    (2, "金属粉"): ("第1種 100 kg／第2種 500 kg（性状で決まる）", "II／III"),
    (2, "マグネシウム"): ("第1種 100 kg／第2種 500 kg（性状で決まる）", "II／III"),
    (2, "引火性固体"): ("1,000 kg", "III"),
    (3, "カリウム"): ("10 kg", "I"), (3, "ナトリウム"): ("10 kg", "I"),
    (3, "アルキルアルミニウム"): ("10 kg", "I"), (3, "アルキルリチウム"): ("10 kg", "I"),
    (3, "黄りん"): ("20 kg", "I"),
    (3, ""): ("第1種 10 kg／第2種 50 kg／第3種 300 kg（性状で決まる）", "I／II"),
    (5, ""): ("第1種 10 kg／第2種 100 kg（性状で決まる）", "I／II"),
    (6, ""): ("300 kg", "I"),
}
SOURCE4 = ("品名の定義と指定数量: 消防法 別表第一、危険物の規制に関する政令 別表第三　"
           "数値と「覚えておきたいこと」: AI の下書き（未確認）")
SOURCE = ("品名と指定数量: 消防法 別表第一、危険物の規制に関する政令 別表第一・別表第三　"
          "性質・貯蔵・消火: AI の下書き（未確認）")


def bullets(text):
    items = [t.strip() for t in text.split("<br>") if t.strip()]
    return "<ul>" + "".join(f"<li>{t}</li>" for t in items) + "</ul>" if items else ""


SUB = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")


def marks(text):
    """生データの下付き・上付きの数字（CO₂、10²³）を <sub> <sup> にする（その字が無いフォントでも出るように）。"""
    text = re.sub("[₀-₉]+", lambda m: f"<sub>{m.group().translate(SUB)}</sub>", text)
    return re.sub("[⁰¹²³⁴-⁹]+", lambda m: f"<sup>{m.group().translate(SUP)}</sup>", text)


def tag(text):
    return text.replace(" ", "_").replace("　", "_")


def label(cls):
    return f"第{cls}類"


def class4_notes():
    notes = []
    for r in data.read_tsv(DECK_DIR / "substances.tsv"):
        key = (r["hinmei"], r["soluble"])
        if key not in QUANTITY:
            raise ValueError(f'substances.tsv {r["id"]}: 品名と区分の組み合わせが無い: {key}')
        room = float(r["flash_c"]) <= 20
        if r["alcohol_foam"] == "1":
            extinguish = "耐アルコール泡（水溶性液体用の泡）、二酸化炭素、粉末、ハロゲン化物。普通の泡は溶けて消えるので使えない"
        else:
            extinguish = "泡、二酸化炭素、粉末、ハロゲン化物、霧状の強化液（窒息・抑制）。棒状の水は使えない"
        heavier = {"軽い": "水より軽い", "重い": "水より重い", "ほぼ同じ": "水とほぼ同じ"}[r["heavier"]]
        notes.append({
            "id": r["id"],
            "fields": {
                "ID": r["id"], "Name": r["name"], "Alias": r["alias"], "Formula": marks(r["formula"]),
                "Class": label(4), "ClassName": CLASS_NAMES[4], "ClassLabel": f"{label(4)}　{CLASS_NAMES[4]}",
                "Hinmei": r["hinmei"], "Soluble": r["soluble"], "Quantity": QUANTITY[key],
                "Grade": GRADE.get(r["hinmei"], "III"),
                "Flash": r["flash"],
                "FlashNote": "常温（20℃）で引火する" if room else "常温（20℃）では引火しない（液温が上がる、霧状になる、布にしみ込むと引火する）",
                "Ignition": r["ignition"], "Boiling": r["boiling"], "Range": r["range"],
                "Water": r["water"], "Gravity": r["gravity"], "Heavier": heavier, "Vapor": r["vapor"],
                "Look": r["look"], "Storage": r["storage"], "Extinguish": extinguish,
                "Points": marks(bullets(r["points"])), "Source": SOURCE4,
                "Is4": "1", "AskStorage": r["store_q"],
            },
            "tags": ["類::第4類", f'品名::{tag(r["hinmei"])}'] + ([tag(r["soluble"])] if r["soluble"] else []),
            "warn": "" if r["checked"] else "未確認",
        })
    return notes


def other_notes():
    notes = []
    for r in data.read_tsv(DECK_DIR / "others.tsv"):
        cls = int(r["class"])
        if cls not in CLASS_NAMES or cls == 4:
            raise ValueError(f'others.tsv {r["id"]}: 類が違う: {r["class"]}')
        short = r["hinmei"].split("（政令")[0]
        if (cls, short) in OTHER_QUANTITY:
            quantity, grade = OTHER_QUANTITY[(cls, short)]
        elif (cls, "") in OTHER_QUANTITY:
            quantity, grade = OTHER_QUANTITY[(cls, "")]
        else:
            raise ValueError(f'others.tsv {r["id"]}: 指定数量が決まらない品名: {r["hinmei"]}')
        if r["store_q"] and not r["storage"]:
            raise ValueError(f'others.tsv {r["id"]}: store_q が 1 なのに storage が空')
        notes.append({
            "id": r["id"],
            "fields": {
                "ID": r["id"], "Name": r["name"], "Alias": r["alias"], "Formula": marks(r["formula"]),
                "Class": label(cls), "ClassName": CLASS_NAMES[cls], "ClassLabel": f"{label(cls)}　{CLASS_NAMES[cls]}",
                "Hinmei": r["hinmei"], "Quantity": quantity, "Grade": grade,
                "Water": r["water"], "Gravity": r["gravity"],
                "Look": r["look"], "Hazard": r["hazard"], "Storage": r["storage"], "Extinguish": r["extinguish"],
                "Points": marks(bullets(r["points"])), "Source": SOURCE,
                "AskExtinguish": "1", "AskStorage": r["store_q"],
            },
            "tags": [f"類::{label(cls)}", f'品名::{tag(short)}'],
            "warn": "" if r["checked"] else "未確認",
        })
    return notes


def main():
    config = deck.load_config(DECK_DIR)
    for t in config["templates"]:  # gate の欄が空でないノートだけ、その問い方のカードにする
        if t.get("gate"):
            t["front_html"] = "{{#%s}}%s{{/%s}}" % (t["gate"], t["front_html"], t["gate"])
    notes = sorted(class4_notes() + other_notes(), key=lambda n: n["fields"]["Class"])  # 類の順。類の中は表の順
    deck.build(config, notes)


if __name__ == "__main__":
    main()
