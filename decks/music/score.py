"""五線譜の図を描く（音部記号・調号・全音符の和音や音の並び）。

楽譜の記号は Bravura（Steinberg の楽譜用フォント。SIL Open Font License）で描く。フォントは初回に
cache/music/ へ取ってくる（リポジトリには入れない）。図は自作なので、権利の心配は無い。
"""
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent.parent
FONT = ROOT / "cache" / "music" / "Bravura.otf"
FONT_URL = "https://raw.githubusercontent.com/steinbergmedia/bravura/master/redist/otf/Bravura.otf"
TEXT_FONT = ROOT / "assets" / "fonts" / "NotoSansCJK-Regular.ttc"
USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"   # 個人を特定する情報は入れない

S = 26                 # 線と線の間（ピクセル）
INK = (34, 36, 40)
G_CLEF, WHOLE = "", ""
ACC = {-2: "", -1: "", 0: "", 1: "", 2: ""}   # 重変・変・本位・嬰・重嬰
LETTERS = "CDEFGAB"
SEMI = [0, 2, 4, 5, 7, 9, 11]
# 調号を書く位置（ト音記号。第1線のミを 0 として、線・間を1つずつ数える）
SHARP_STEPS = [8, 5, 9, 6, 3, 7, 4]
FLAT_STEPS = [4, 7, 3, 6, 2, 5, 1]


def _font(size=None):
    if not FONT.exists():
        FONT.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(FONT_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=60) as res:
            FONT.write_bytes(res.read())
    return ImageFont.truetype(str(FONT), size or 4 * S)


def step(letter, octave):
    """五線の上の高さ。第1線（ミ4）が 0、1つ上の間が 1。"""
    return octave * 7 + LETTERS.index(letter) - (4 * 7 + 2)


class Note:
    """1つの音。letter は C〜B、acc は -2〜2（変・嬰の数）、octave は 4 が中央のドのオクターブ。"""

    def __init__(self, letter, acc=0, octave=4):
        self.letter, self.acc, self.octave = letter, acc, octave

    @property
    def step(self):
        return step(self.letter, self.octave)

    @property
    def midi(self):
        return 12 * (self.octave + 1) + SEMI[LETTERS.index(self.letter)] + self.acc

    def name(self, kana=False):
        kana_names = ["ド", "レ", "ミ", "ファ", "ソ", "ラ", "シ"]
        mark = {-2: "♭♭", -1: "♭", 0: "", 1: "♯", 2: "♯♯"}[self.acc]
        return (kana_names[LETTERS.index(self.letter)] if kana else self.letter) + mark


def spell(root, degrees):
    """根音（Note）と度数の並び（"1 b3 5 b7" や "1 3 5 9"）から、その音の並び（Note）を作る。

    度数の数字が音名の文字を決め、♭・♯ が半音の上げ下げを決める（ド♯ とレ♭ を正しく書き分けるため）。
    """
    major = [0, 2, 4, 5, 7, 9, 11]
    out = []
    for d in degrees.split():
        shift = d.count("#") - d.count("b")
        n = int(d.lstrip("#b")) - 1
        index = LETTERS.index(root.letter) + n
        letter, octave = LETTERS[index % 7], root.octave + index // 7
        want = root.midi + major[n % 7] + 12 * (n // 7) + shift
        plain = Note(letter, 0, octave).midi
        out.append(Note(letter, want - plain, octave))
    return out


class Sheet:
    """五線1段ぶんの図。add_* で左から順に置いていき、save で書き出す。"""

    def __init__(self, width):
        self.w = int(width)
        self.h = 16 * S
        self.im = Image.new("RGB", (self.w, self.h), "white")
        self.d = ImageDraw.Draw(self.im)
        self.font = _font()
        self.bottom = 10 * S           # 第1線の高さ
        self.x = S * 0.6               # 次に置く位置
        self.lo, self.hi = self.bottom - 5 * S, self.bottom + S   # 描いた範囲（切り出し用）
        for i in range(5):
            y = self.bottom - i * S
            self.d.line([(S * 0.3, y), (self.w - S * 0.3, y)], fill=INK, width=2)
        for x in (S * 0.3, self.w - S * 0.3):
            self.d.line([(x, self.bottom - 4 * S), (x, self.bottom)], fill=INK, width=2)

    def y(self, st):
        return self.bottom - st * S / 2

    def glyph(self, ch, x, st):
        self.d.text((x, self.y(st)), ch, font=self.font, fill=INK, anchor="ls")
        box = self.d.textbbox((x, self.y(st)), ch, font=self.font, anchor="ls")
        self.lo, self.hi = min(self.lo, box[1]), max(self.hi, box[3])
        return box

    def width(self, ch):
        return self.font.getlength(ch)

    def clef(self):
        self.glyph(G_CLEF, self.x, 2)
        self.x += self.width(G_CLEF) + S * 0.6

    def key(self, count):
        """調号。count が正なら ♯ の数、負なら ♭ の数。"""
        steps = SHARP_STEPS[:count] if count > 0 else FLAT_STEPS[:-count]
        ch = ACC[1 if count > 0 else -1]
        for st in steps:
            self.glyph(ch, self.x, st)
            self.x += self.width(ch) + S * 0.14
        self.x += S * 0.8

    def chord(self, notes, center):
        """全音符を縦に重ねる（center が符頭の中心）。2度でぶつかる音は右へずらし、変化記号は重ならない列に置く。"""
        notes = sorted(notes, key=lambda n: n.step)
        w = self.width(WHOLE)
        left = center - w / 2
        shifted, prev = set(), None
        for n in notes:   # 下から見て、すぐ下の音と2度なら右へ
            if prev is not None and n.step - prev.step == 1 and id(prev) not in shifted:
                shifted.add(id(n))
            prev = n
        lows = [n.step for n in notes if n.step <= -2]
        highs = [n.step for n in notes if n.step >= 10]
        extra = w * 0.9 if shifted else 0
        for st in range(-2, (min(lows) if lows else 0) - 1, -2):
            self.d.line([(left - S * 0.35, self.y(st)), (left + w + S * 0.35 + extra, self.y(st))], fill=INK, width=2)
        for st in range(10, (max(highs) if highs else 9) + 1, 2):
            self.d.line([(left - S * 0.35, self.y(st)), (left + w + S * 0.35 + extra, self.y(st))], fill=INK, width=2)
        for n in notes:
            self.glyph(WHOLE, left + (w * 0.92 if id(n) in shifted else 0), n.step)
        # 変化記号。上の音から順に、近い高さ（6度より近い）のものと同じ列にならないよう左へ逃がす
        cols = []   # 列ごとの、最後に置いた高さ
        for n in sorted([n for n in notes if n.show], key=lambda n: -n.step):
            for i, last in enumerate(cols):
                if last - n.step >= 6:
                    cols[i] = n.step
                    break
            else:
                cols.append(n.step)
                i = len(cols) - 1
            ch = ACC[n.acc]
            x = left - S * 0.25 - self.width(ch) - i * S * 1.15 - (S * 0.5 if abs(n.acc) == 2 and i else 0)
            self.glyph(ch, x, n.step)

    def label(self, text, center, size=1.0, below=True):
        font = ImageFont.truetype(str(TEXT_FONT), int(S * size))
        y = self.hi + S * 0.5 if below else self.lo - S * 0.4
        self.d.text((center, y), text, font=font, fill=INK, anchor="mt" if below else "mb")

    def bar(self, x):
        self.d.line([(x, self.bottom - 4 * S), (x, self.bottom)], fill=INK, width=2)

    def crop(self, label_rows=0):
        top = max(0, int(self.lo - S * 0.8))
        bottom = min(self.h, int(self.hi + S * 0.8 + label_rows * S * 1.9))
        return self.im.crop((0, top, self.w, bottom))


def marked(notes, in_order=False):
    """それぞれの音に、変化記号を書くか（show）を付ける。

    in_order（左から順に並べる音）のときは、同じ高さに前の変化記号が残っていれば本位記号（♮）も書く。
    """
    last = {}
    for n in notes:
        n.show = n.acc != 0 or (in_order and last.get(n.step, 0) != 0)
        last[n.step] = n.acc
    return notes


def accidental_room(notes):
    """和音の左に要る幅（変化記号の列の数ぶん）。"""
    cols = []
    for n in sorted([n for n in notes if n.show], key=lambda n: -n.step):
        for i, last in enumerate(cols):
            if last - n.step >= 6:
                cols[i] = n.step
                break
        else:
            cols.append(n.step)
    return len(cols) * S * 1.2 + (S * 0.6 if any(abs(n.acc) == 2 for n in notes) else 0)


def stack(rows, gap=0.5):
    """段ごとの図を縦に並べて1枚にする。"""
    w = max(r.width for r in rows)
    h = sum(r.height for r in rows) + int(S * gap) * (len(rows) - 1)
    im = Image.new("RGB", (w, h), "white")
    y = 0
    for r in rows:
        im.paste(r, (0, y))
        y += r.height + int(S * gap)
    return im


def chord_image(notes, out):
    """和音1つ（ト音記号＋全音符の重なり）。"""
    marked(notes)
    room = accidental_room(notes)
    sh = Sheet(S * 9.5 + room)
    sh.clef()
    sh.chord(notes, sh.x + room + S * 1.8)
    sh.crop().save(out)


def key_image(count, out):
    """調号だけ（ト音記号＋♯か♭の並び）。"""
    sh = Sheet(S * 13)
    sh.clef()
    sh.key(count)
    sh.crop().save(out)


def scale_image(notes, out):
    """音の並び（ト音記号＋全音符を左から順に）。"""
    marked(notes, in_order=True)
    pitch = S * 2.9
    sh = Sheet(S * 5.2 + pitch * len(notes))
    sh.clef()
    x = sh.x + S * 1.6
    for n in notes:
        sh.chord([n], x)
        x += pitch
    sh.crop().save(out)


def progression_image(chords, labels, out):
    """和音の並び。chords は [[Note]]、labels はその下に書く度数（IV など）。5個までは1段、それより多ければ4個ごとに段を変える。"""
    per_row = len(chords) if len(chords) <= 5 else 4
    rows = []
    for i in range(0, len(chords), per_row):
        part, names = chords[i:i + per_row], labels[i:i + per_row]
        for c in part:
            marked(c)
        pitch = S * 5.6
        sh = Sheet(S * 4.4 + pitch * per_row)
        sh.clef()
        start = sh.x
        centers = []
        for k, c in enumerate(part):
            x = start + pitch * k + pitch * 0.55
            sh.chord(c, x)
            centers.append(x)
            if k:
                sh.bar(start + pitch * k - S * 0.2)
        for x, name in zip(centers, names):
            sh.label(name, x, 1.15)
        rows.append(sh.crop(label_rows=1))
    stack(rows).save(out)
