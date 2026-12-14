"""危険物取扱者デッキを作る。

    .venv/bin/python decks/hazmat/build.py

生データ: substances.tsv（第4類の物質。1物質が1ノート）、cards.tsv（一問一答。1行が1ノート）、
templates/（カードの HTML）。画像は無い。どちらも同じ hazmat.apkg に入る。
今あるのは乙種第4類の範囲（法令、基礎的な物理学・化学、各類の概要、第4類）。
"""
import re
import sys
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data, deck, site  # noqa: E402

# 指定数量（危険物の規制に関する政令 別表第三）。{(品名, 区分): 数量}
QUANTITY = {
    ("特殊引火物", ""): "50 L",
    ("第1石油類", "非水溶性液体"): "200 L", ("第1石油類", "水溶性液体"): "400 L",
    ("アルコール類", ""): "400 L",
    ("第2石油類", "非水溶性液体"): "1,000 L", ("第2石油類", "水溶性液体"): "2,000 L",
    ("第3石油類", "非水溶性液体"): "2,000 L", ("第3石油類", "水溶性液体"): "4,000 L",
    ("第4石油類", ""): "6,000 L",
    ("動植物油類", ""): "10,000 L",
}
# 危険等級（危険物の規制に関する規則 39条の2）
GRADE = {"特殊引火物": "I", "第1石油類": "II", "アルコール類": "II"}
# 科目（cards.tsv の subject）→ その科目のカードにする印の欄（qa.toml の gate）
GATES = {"法令": "InLaw", "物理化学": "InPhys", "各類の概要": "InClasses", "第4類の共通事項": "InClass4"}
SOURCE = "AI の下書き（試験のテキストでは未確認）"
SUBSTANCE_SOURCE = ("品名の定義と指定数量: 消防法 別表第一、危険物の規制に関する政令 別表第三　"
                    "数値と「覚えておきたいこと」: AI の下書き（未確認）")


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


def substance_notes():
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
                "Hinmei": r["hinmei"], "Soluble": r["soluble"], "Quantity": QUANTITY[key],
                "Grade": GRADE.get(r["hinmei"], "III"),
                "Flash": r["flash"],
                "FlashNote": "常温（20℃）で引火する" if room else "常温（20℃）では引火しない（液温が上がる、霧状になる、布にしみ込むと引火する）",
                "Ignition": r["ignition"], "Boiling": r["boiling"], "Range": r["range"],
                "Water": r["water"], "Gravity": r["gravity"], "Heavier": heavier, "Vapor": r["vapor"],
                "Look": r["look"], "Extinguish": extinguish, "Points": marks(bullets(r["points"])),
                "Source": SUBSTANCE_SOURCE,
            },
            "tags": ["乙4", "科目::性消", f'品名::{tag(r["hinmei"])}'] + ([tag(r["soluble"])] if r["soluble"] else []),
            "warn": "" if r["checked"] else "未確認",
        })
    return notes


def qa_notes():
    notes = []
    for r in data.read_tsv(DECK_DIR / "cards.tsv"):
        if r["subject"] not in GATES:
            raise ValueError(f'cards.tsv {r["id"]}: 科目が無い: {r["subject"]}')
        subject = "性消" if r["subject"] in ("各類の概要", "第4類の共通事項") else r["subject"]
        notes.append({
            "id": r["id"],
            "fields": {
                "ID": r["id"], "Subject": r["subject"], "Topic": r["topic"],
                "Group": f'{r["subject"]}｜{r["topic"]}',
                "Q": marks(r["q"]), "A": marks(r["a"]), "Explain": marks(r["explain"]), "Ref": r["ref"], "Source": SOURCE,
                GATES[r["subject"]]: "1",
            },
            "tags": ["乙4", f"科目::{subject}", f'話題::{tag(r["topic"])}'],
            "warn": "" if r["checked"] else "未確認",
        })
    return notes


def main():
    config = deck.load_config(DECK_DIR)
    qa = deck.load_config(DECK_DIR, "qa.toml")
    for t in qa["templates"]:  # 科目の印の欄が空でないノートだけ、その問い方のカードにする
        t["front_html"] = "{{#%s}}%s{{/%s}}" % (t["gate"], t["front_html"], t["gate"])
    substances, cards = substance_notes(), qa_notes()
    out = deck.build(config, substances, extra=[(qa, cards)])
    # 一問一答のページ（物質のページは deck.build が作る）
    page = site.write_deck(qa, cards, {"notes": len(cards), "cards": len(cards),
                                       "ways": [t["name"] for t in qa["templates"]], "apkg": out})
    print(f"サイトのページ → {page}")


if __name__ == "__main__":
    main()
