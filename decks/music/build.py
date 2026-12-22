"""音楽理論のデッキを作る。

    .venv/bin/python decks/music/build.py            # デッキを作る（無い図だけ描く）
    .venv/bin/python decks/music/build.py --draw     # 図をすべて描き直す

サブデッキは4つ。どれも五線譜の図を見て、名前を答える:
    和音        重ねた音符 → 和音名（chords.tsv の種類 × 12の根音。いちばん下の音が根音）
                転回形（長三和音・短三和音・7・M7 だけ。答えは C/E の形）と、通称のある変わった和音
                （ブラックアダー・コード、special_chords.tsv）も同じサブデッキに混ぜる
    主音        調号（♯・♭の並び）→ 長調と短調の主音（同じ調号の長調と短調は1枚にまとめ、両方を答える）
    音階        ドから並べた音 → 音階名（scales.tsv）
    コード進行  ハ長調で書いた和音の並びと度数 → 進行名（progressions.tsv）
図は score.py が描く（自作）。
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DECK_DIR))

from ankigen import data, deck  # noqa: E402
import circle  # noqa: E402
import score  # noqa: E402
from score import Note, spell  # noqa: E402

MEDIA = DECK_DIR / "media"
SOURCE = "五線譜の図は自作（記号は Bravura フォント、SIL Open Font License）。内容は AI の下書き"
# 和音の根音（12個。♯ と ♭ のどちらで書くかは、よく使うほう）
ROOTS = [("C", 0), ("D", -1), ("D", 0), ("E", -1), ("E", 0), ("F", 0), ("F", 1), ("G", 0), ("A", -1), ("A", 0),
         ("B", -1), ("B", 0)]
LETTER_READING = {"C": "シー", "D": "ディー", "E": "イー", "F": "エフ", "G": "ジー", "A": "エー", "B": "ビー"}
JA_LETTER = {"C": "ハ", "D": "ニ", "E": "ホ", "F": "ヘ", "G": "ト", "A": "イ", "B": "ロ"}
FIFTHS = ["F", "C", "G", "D", "A", "E", "B"]   # 五度圏の順（♭ 側は同じ並びに ♭ を付けたもの）
MARK = {-2: "♭♭", -1: "♭", 0: "", 1: "♯", 2: "♯♯"}
INVERTIBLE = ("maj", "m", "7", "M7")   # 転回形のカードを作る和音の種類
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7}


def reading(letter, acc):
    return LETTER_READING[letter] + {0: "", 1: "・シャープ", -1: "・フラット"}[acc]


def names(notes, kana):
    return "・".join(n.name(kana) for n in notes)


def both(notes):
    """「ド・ミ・ソ（C・E・G）」の形。"""
    return f"{names(notes, True)}（{names(notes, False)}）"


def tonic(count, minor):
    """調号（♯ の数。♭ は負）から、長調・短調の主音。"""
    i = 1 + count + (3 if minor else 0)   # FIFTHS の中の位置（C が 1）
    return Note(FIFTHS[i % 7], i // 7)


def key_name(n, minor):
    return {1: "嬰", -1: "変", 0: ""}[n.acc] + JA_LETTER[n.letter] + ("短調" if minor else "長調")


def chord_of(token, kinds):
    """度数の書き方（"IVM7" "bII7" "#Idim7"）から、ハ長調での和音（Note の並び）・和音名・図に書く度数。"""
    m = re.fullmatch(r"([b#]?)(VII|VI|IV|V|III|II|I)(.*)", token)
    acc, roman, suffix = m.groups()
    root = spell(Note("C"), f"{acc}{ROMAN[roman]}")[0]
    kind = kinds[suffix]
    mark = {"b": "♭", "#": "♯", "": ""}[acc]
    return spell(root, kind["degrees"]), root.name() + kind["suffix"], f"{mark}{roman}{kind['suffix']}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--draw", action="store_true")
    args = ap.parse_args()
    config = deck.load_config(DECK_DIR)
    MEDIA.mkdir(exist_ok=True)
    notes = []

    def add(nid, kind, flag, image, draw, fields, tags, extra=()):
        out = MEDIA / image
        if args.draw or not out.exists():
            draw(out)
        base = {"ID": nid, "Kind": kind, "Score": deck.img(image), "Source": SOURCE, "Ask": "", "Notes": "",
                "Formula": "", "Related": "", "Memo": "", "Sub": "",
                "IsChord": "", "IsKey": "", "IsScale": "", "IsProg": "", "Feel": "", "Songs": "", "IsInv": "",
                "Circle": ""}
        base.update(fields)
        base[flag] = "1"
        media = [out] + [MEDIA / f for f in extra]
        notes.append({"id": nid, "fields": base, "media": media, "tags": [f"種類::{kind}"] + tags})

    # 和音: 種類 × 根音
    kinds = data.read_tsv(DECK_DIR / "chords.tsv")
    for letter, acc in ROOTS:
        root = Note(letter, acc)
        for k in kinds:
            tones = spell(root, k["degrees"])
            slug = letter + {0: "", 1: "s", -1: "b"}[acc]
            add(f"chord-{slug}-{k['id']}", "和音", "IsChord", f"music_chord_{slug}_{k['id']}.png",
                lambda out, tones=tones: score.chord_image(tones, out),
                {"Name": root.name() + k["suffix"], "Sub": f"{reading(letter, acc)}・{k['reading']}",
                 "Notes": both(tones), "Formula": k["formula"], "Related": k["name_ja"]},
                [f"和音::{k['reading'].replace('・', '')}", f"根音::{root.name()}"])

    # 通称のある変わった和音。ブラックアダー・コードは12の低音で作り（名前に低音を添える。「ブラックアダー・コード（C）」）、
    # ほかは決まった音で1枚ずつ
    for letter, acc in ROOTS:
        bass = Note(letter, acc)
        tones = spell(bass, "1 2 #4 #6")
        slug = letter + {0: "", 1: "s", -1: "b"}[acc]
        add(f"chord-{slug}-blackadder", "和音", "IsChord", f"music_chord_{slug}_blackadder.png",
            lambda out, tones=tones: score.chord_image(tones, out),
            {"Name": f"ブラックアダー・コード（{bass.name()}）", "Sub": f"{tones[1].name()}aug/{bass.name()}（イキスギコードとも呼ばれる）",
             "Notes": both(tones), "Formula": "オーギュメント（増三和音）の下に、その根音より全音低い音を置く",
             "Related": "", "Memo": "低音から見ると、9th・♯11th・短7度にあたる音が乗った形。J-POP やアニメソングで、強い浮遊感を出すのに使われる"},
            ["和音::通称のある和音", f"根音::{bass.name()}"])
    for r in data.read_tsv(DECK_DIR / "special_chords.tsv"):
        tones = [Note(m[0], m[1:-1].count("#") - m[1:-1].count("b"), int(m[-1])) for m in r["notes"].split()]
        add(f"chord-x-{r['id']}", "和音", "IsChord", f"music_chord_x_{r['id']}.png",
            lambda out, tones=tones: score.chord_image(tones, out),
            {"Name": r["name"], "Sub": deck.listing(r["alias"]), "Notes": both(tones), "Formula": r["formula"], "Memo": r["memo"]},
            ["和音::通称のある和音"])

    # 和音の転回形。転回しても名前が1つに決まる種類だけ（6 や m7 は、転回すると別の和音と同じ音になる）
    for letter, acc in ROOTS:
        root = Note(letter, acc)
        slug = letter + {0: "", 1: "s", -1: "b"}[acc]
        for k in [k for k in kinds if k["id"] in INVERTIBLE]:
            tones = spell(root, k["degrees"])
            for i in range(1, len(tones)):
                turned = [Note(n.letter, n.acc, n.octave + (1 if j < i else 0)) for j, n in enumerate(tones)]
                if min(n.midi for n in turned) >= 72:   # 高くなりすぎたら1オクターブ下げる
                    turned = [Note(n.letter, n.acc, n.octave - 1) for n in turned]
                turned.sort(key=lambda n: n.midi)
                name = root.name() + k["suffix"]
                add(f"chord-{slug}-{k['id']}-inv{i}", "和音（転回形）", "IsInv",
                    f"music_chord_{slug}_{k['id']}_inv{i}.png",
                    lambda out, turned=turned: score.chord_image(turned, out),
                    {"Name": f"{name}/{tones[i].name()}", "Sub": f"{reading(letter, acc)}・{k['reading']}の第{i}転回形",
                     "Notes": both(turned), "Related": f"{name}（{both(tones)}）",
                     "Formula": f"第{i}転回形（{['', '第3音', '第5音', '第7音'][i]}がいちばん下）"},
                    [f"和音::{k['reading'].replace('・', '')}", f"根音::{root.name()}", f"転回::第{i}転回形"])

    # 主音: 調号ごとに1枚。同じ調号の長調と短調（平行調）は図が同じなので、まとめて両方の主音を答える
    # （2026-12-22 に利用者の指示で、長調と短調の2枚から1枚にした。ノートの ID は長調のものを使い続ける。
    # 短調の ID「key-…-minor」は使い回さない）。裏面に五度圏の図（circle.py）を添える
    for count in range(-7, 8):
        sign = "調号なし" if not count else f"{'♯' if count > 0 else '♭'} {abs(count)}つ"
        which = [Note(l) for l in (FIFTHS[:count] if count > 0 else FIFTHS[::-1][:-count])]
        if which:
            sign += f"（{'・'.join(n.name(True) for n in which)}）"
        major, minor = tonic(count, False), tonic(count, True)
        slug = f"{'s' if count > 0 else 'f' if count < 0 else 'n'}{abs(count)}"
        wheel = f"music_circle_{slug}.png"
        if args.draw or not (MEDIA / wheel).exists():
            circle.circle_image(count, tonic, MEDIA / wheel)
        # 五度圏のとなり（属調と下属調）。調号の数が ±7 を超える側は書かない
        near = [f"{label}: {key_name(tonic(c, False), False)}・{key_name(tonic(c, True), True)}"
                for label, c in (("♯ 側（属調）", count + 1), ("♭ 側（下属調）", count - 1)) if -7 <= c <= 7]
        add(f"key-{slug}-major", "主音", "IsKey", f"music_key_{slug}.png",
            lambda out, count=count: score.key_image(count, out),
            {"Name": f"{major.name(True)}（長調）・{minor.name(True)}（短調）", "Notes": sign,
             "Sub": f"{key_name(major, False)}（{major.name()} major）・{key_name(minor, True)}（{minor.name()} minor）",
             "Related": deck.listing("、".join(near)), "Circle": deck.img(wheel)},
            [], extra=[wheel])

    # 音階: ドから並べる
    for r in data.read_tsv(DECK_DIR / "scales.tsv"):
        tones = spell(Note("C"), r["degrees"] + " 8")
        gaps = [b.midi - a.midi for a, b in zip(tones, tones[1:])]
        add(f"scale-{r['id']}", "音階", "IsScale", f"music_scale_{r['id']}.png",
            lambda out, tones=tones: score.scale_image(tones, out),
            {"Name": r["name"], "Sub": deck.listing(r["alias"]), "Notes": both(tones[:-1]),
             "Formula": "半音の数で " + "–".join(str(g) for g in gaps) + "（2 が全音、1 が半音）",
             "Memo": r["note"], "Feel": r["feel"], "Songs": deck.listing(r["songs"])},
            [f"音階::{r['group'].replace('・', '_')}"])

    # コード進行: ハ長調で書く
    by_suffix = {k["suffix"].replace("(♭5)", "b5"): k for k in kinds}
    for r in data.read_tsv(DECK_DIR / "progressions.tsv"):
        parts = [chord_of(t, by_suffix) for t in r["degrees"].split()]
        add(f"prog-{r['id']}", "コード進行", "IsProg", f"music_prog_{r['id']}.png",
            lambda out, parts=parts: score.progression_image([p[0] for p in parts], [p[2] for p in parts], out),
            {"Name": r["name"], "Sub": deck.listing(r["alias"]), "Notes": " – ".join(p[2] for p in parts),
             "Formula": " – ".join(p[1] for p in parts), "Memo": r["note"], "Feel": r["feel"], "Songs": deck.listing(r["songs"])},
            [])
    deck.build(config, notes)


if __name__ == "__main__":
    main()
