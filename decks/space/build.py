"""宇宙デッキの「星座」を作る。

    .venv/bin/python decks/space/build.py             # 足りない星図だけ描いて .apkg を作る
    .venv/bin/python decks/space/build.py --charts    # 星図をすべて描き直す

1星座が1ノート（constellations.tsv。sync.py が作る）。カードは3種類:
    星図                  星図 → 星座の名前
    いちばん明るい星      星座の名前 → いちばん明るい星（1等星と北極星の星座だけ）
    季節                  星座の名前 → 見ごろの季節（春・夏・秋・冬・南天）
"""
import argparse
import html
import sys
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(DECK_DIR))
from ankigen import data, deck  # noqa: E402
import sky  # noqa: E402

SOURCE = (f"{sky.CREDIT}　星座と星の日本語名: 同じデータ　季節: 中心の赤経から決めた目安")
ASK_MAG = 1.5          # いちばん明るい星がこれより明るい（1等星）星座だけ、その星を問う
LABEL_MAG = 3.0        # 答えの星図に名前を添える星の明るさ
LIST_MAG = 3.5         # 「名前のある主な星」に載せる星の明るさ
SEASON_ORDER = ["春", "夏", "秋", "冬", "南天"]


def desig(d):
    """バイエル符号（α、α1）やフラムスティード番号（46）を「α星」「46番星」にする。"""
    if not d:
        return ""
    return f"{d}番星" if d[0].isdigit() else f"{d}星"


def mag_text(m):
    return f"{m:.1f}等".replace("-", "−")


def star_text(name, d, m):
    inner = "・".join(x for x in (desig(d), mag_text(m)) if x)
    return f"{html.escape(name)}（{inner}）" if name else inner


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--charts", action="store_true", help="星図をすべて描き直す")
    args = ap.parse_args()
    config = deck.load_config(DECK_DIR)
    rows = data.read_tsv(DECK_DIR / "constellations.tsv")
    rows.sort(key=lambda r: (SEASON_ORDER.index(r["season_fix"] or r["season"]), r["name"]))
    s = sky.Sky()
    media = DECK_DIR / "media"
    media.mkdir(exist_ok=True)
    notes = []
    for r in rows:
        abbr = r["abbr"]
        stars = s.star_list(abbr)
        named = [x for x in stars if x[1] and x[0] <= LIST_MAG][:8]
        quiz, ans = f"con_{abbr}_q.png", f"con_{abbr}_a.png"
        if args.charts or not (media / quiz).exists() or not (media / ans).exists():
            labels = [(hip, ja) for m, ja, _, _, hip in stars if ja and m <= LABEL_MAG][:8]
            sky.draw(s, abbr, media / quiz)
            sky.draw(s, abbr, media / ans, labels=labels)
        bright = ""
        ask = False
        if stars:
            m, ja, _, d, _ = stars[0]
            name = r["brightest_fix"] or ja
            bright = star_text(name, d, m)
            ask = bool(name) and (m <= ASK_MAG or abbr == "UMi")
        groups = []
        if r["zodiac"]:
            groups.append("黄道12星座")
        if r["ptolemy"] == "1":
            groups.append("トレミーの48星座")
        elif r["ptolemy"] == "argo":
            groups.append("トレミーの48星座（アルゴ座から分かれた）")
        season = r["season_fix"] or r["season"]
        notes.append({
            "id": "CON-" + abbr,
            "fields": {
                "ID": "CON-" + abbr, "Name": r["name"], "Latin": r["latin"], "Abbr": abbr, "Genitive": r["genitive"],
                "ChartQuiz": deck.img(quiz), "Chart": deck.img(ans), "Season": season,
                "Brightest": bright, "AskBright": "1" if ask else "",
                "Stars": deck.listing("、".join(star_text(ja, d, m) for m, ja, _, d, _ in named)),
                "Groups": "".join(f'<span class="tag">{g}</span>' for g in groups),
                "Source": SOURCE, "Retired": "",
            },
            "media": [media / quiz, media / ans],
            "tags": ["星座", f"季節::{season}"] + (["黄道12星座"] if r["zodiac"] else [])
            + (["トレミーの48星座"] if r["ptolemy"] else []),
        })
    deck.build(config, notes)


if __name__ == "__main__":
    main()
