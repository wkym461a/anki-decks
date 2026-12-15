"""消防法の危険物デッキを作る。

    .venv/bin/python decks/hazmat/build.py

1物質が1ノート（substances.tsv の1行）。サブデッキは「消防法危険物::第4類::分類」のように、類の下に問い方を置く。
"""
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent

from PIL import Image  # noqa: E402

from ankigen import commons, data, deck  # noqa: E402

PHOTO_WIDTH = 500
SOURCE = "品名の定義と指定数量: 消防法 別表第一、危険物の規制に関する政令 別表第三"
CLASS_NAMES = {"第4類": "引火性液体"}
# 第4類の品名: (定義, {区分: 指定数量})。区分の無い品名は "" が鍵
C4 = {
    "特殊引火物": ("発火点が100℃以下、または引火点が−20℃以下で沸点が40℃以下", {"": "50 L"}),
    "第1石油類": ("引火点が21℃未満", {"非水溶性液体": "200 L", "水溶性液体": "400 L"}),
    "アルコール類": ("炭素数が1〜3の飽和1価アルコール", {"": "400 L"}),
    "第2石油類": ("引火点が21℃以上70℃未満", {"非水溶性液体": "1,000 L", "水溶性液体": "2,000 L"}),
    "第3石油類": ("引火点が70℃以上200℃未満", {"非水溶性液体": "2,000 L", "水溶性液体": "4,000 L"}),
    "第4石油類": ("引火点が200℃以上250℃未満", {"": "6,000 L"}),
    "動植物油類": ("動物の脂肉や植物の種子・果肉から取った油で、引火点が250℃未満", {"": "10,000 L"}),
}


KINDS = {
    "乾性油": "乾性油（ヨウ素価が130以上。空気中で固まりやすく、布などにしみ込むと自然発火しやすい）",
    "半乾性油": "半乾性油（ヨウ素価が100〜130）",
    "不乾性油": "不乾性油（ヨウ素価が100以下。固まりにくい）",
}
VALUES_NOTE = {
    "pubchem": "数値: AI の下書きを PubChem の値と見比べたもの（資料によって少し違う）",
    "memory": "数値: AI が書いた未確認の値",
}


def gravity(text):
    """比重に「水より軽い／重い」を添える。"""
    nums = [float(n) for n in re.findall(r"\d+\.\d+|\d+", text)]
    if not nums:
        return ""
    side = "水より軽い" if max(nums) < 1 else "水より重い" if min(nums) > 1 else "水とほぼ同じ"
    return f'{text}<span class="rank">{side}</span>'


def picture(media, r):
    """裏面の画像を用意し、(ファイル名, 作者などの1行) を返す。無ければ (None, "")。"""
    spec = r.get("photo", "")
    if not spec:
        return None, ""
    if spec.startswith("draw:"):  # 自分で描く図（作者の表示は要らない）
        name = f'hz_{r["id"]}_draw.png'
        DRAWINGS[spec[5:]](media.dir / name)
        return name, ""
    crop = r.get("crop", "")
    # 切り抜くときは、切ったあとも細かく見えるように大きい版を取る
    photo = media.ensure(f'hz_{r["id"]}', spec, 1280 if crop else PHOTO_WIDTH)
    if not photo:
        return None, ""
    credit = media.credit_line(photo) + "（Wikimedia Commons）"
    if crop:
        left, top, right, bottom = (float(v) for v in crop.split(","))
        out = f'hz_{r["id"]}_crop.jpg'
        with Image.open(media.dir / photo) as im:
            w, h = im.size
            part = im.convert("RGB").crop((round(left * w), round(top * h), round(right * w), round(bottom * h)))
            part.thumbnail((PHOTO_WIDTH * 2, PHOTO_WIDTH * 2))
            part.save(media.dir / out, quality=88)
        return out, credit + "。一部を切り抜き"
    return photo, credit


def draw_benzene(out_path):
    """ベンゼン環（ケクレ構造）。二重結合の内側の線は、辺のすぐ内側に沿わせる。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig = plt.figure(figsize=(3, 3), dpi=200)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(-1.3, 1.3)
    ax.set_ylim(-1.3, 1.3)
    ax.set_axis_off()
    pts = [(math.cos(math.radians(90 + 60 * k)), math.sin(math.radians(90 + 60 * k))) for k in range(6)]
    style = dict(color="#22252a", linewidth=5, solid_capstyle="round")
    for k in range(6):
        (x0, y0), (x1, y1) = pts[k], pts[(k + 1) % 6]
        ax.plot([x0, x1], [y0, y1], **style)
        if k % 2 == 0:  # 1つおきの辺が二重結合。内側の線は、中心へ少し寄せ、両端を少し短くする
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            dx, dy = -mx * 0.17, -my * 0.17
            a, b = 0.13, 0.87
            ax.plot([x0 + (x1 - x0) * a + dx, x0 + (x1 - x0) * b + dx],
                    [y0 + (y1 - y0) * a + dy, y0 + (y1 - y0) * b + dy], **style)
    fig.savefig(out_path, facecolor="#ffffff")
    plt.close(fig)


DRAWINGS = {"benzene": draw_benzene}


def formula(text):
    """下付きの数字（₂ など）を <sub> にする。下付きの字が無いフォントの端末で、□ になるのを防ぐ。"""
    return re.sub(r"[₀-₉]+", lambda m: "<sub>" + "".join(str(ord(c) - 0x2080) for c in m.group()) + "</sub>", text)


def bullets(text):
    items = [t.strip() for t in text.split("<br>") if t.strip()]
    return "<ul>" + "".join(f"<li>{t}</li>" for t in items) + "</ul>" if items else ""


def main():
    config = deck.load_config(DECK_DIR)
    media = commons.Media(DECK_DIR)
    notes = []
    for r in data.read_tsv(DECK_DIR / "substances.tsv"):
        if r["class"] != "第4類":
            raise ValueError(f'substances.tsv {r["id"]}: まだ第4類だけ（{r["class"]}）')
        define, quantities = C4[r["hinmei"]]
        if r["soluble"] and r["soluble"] not in quantities:
            raise ValueError(f'substances.tsv {r["id"]}: {r["hinmei"]} に区分 {r["soluble"]} は無い')
        photo, credit = picture(media, r)
        fields = {
            "Photo": deck.img(photo) if photo else "", "PhotoCredit": credit,
            "ID": r["id"], "Class": r["class"], "ClassName": CLASS_NAMES[r["class"]],
            "Name": r["name"], "Alias": r["alias"], "Formula": formula(r["formula"]),
            "Hinmei": r["hinmei"], "Soluble": r["soluble"],
            "Quantity": quantities.get(r["soluble"], ""),  # 区分のある品名で区分が空（未確認）なら、出さない
            "Define": define, "Points": bullets(r.get("points", "")), "Source": SOURCE, "C4": "1",
            "Flash": r["flash"], "Ignition": r["ignition"], "Boiling": r["boiling"], "Gravity": gravity(r["gravity"]),
            "Range": r["range"], "Kind": KINDS.get(r["kind"], ""), "ValuesNote": VALUES_NOTE.get(r["values_from"], ""),
        }
        notes.append({"id": r["id"], "fields": fields, "tags": [r["class"], f'品名::{r["hinmei"]}'],
                      "media": [media.dir / photo] if photo else [], "warn": "" if r["checked"] else "物質の選び方と品名が未確認"})
    media.save()
    deck.build(config, notes)
    build_local(config, notes, media)


def build_local(config, notes, media):
    """local/ に <id>.<拡張子> の画像があれば、それに差し替えた手元用の .apkg も作る。

    local/ は git に入れない。権利の都合で公開できない画像を、自分の Anki でだけ使うためのもの。
    ノートの ID は公開用と同じなので、公開用を入れたあとに読み込むと画像だけ入れ替わる。
    """
    local = {p.stem: p for p in sorted((DECK_DIR / "local").glob("*.*"))} if (DECK_DIR / "local").is_dir() else {}
    if not local:
        return
    unknown = set(local) - {n["id"] for n in notes}
    if unknown:
        raise ValueError(f"local/ に substances.tsv に無い ID の画像がある: {sorted(unknown)}")
    swapped = []
    for n in notes:
        if n["id"] in local:
            name = f'hz_{n["id"]}_local.jpg'
            with Image.open(local[n["id"]]) as im:
                im = im.convert("RGB")
                im.thumbnail((PHOTO_WIDTH * 2, PHOTO_WIDTH * 2))
                im.save(media.dir / name, quality=90)
            n = {**n, "fields": {**n["fields"], "Photo": deck.img(name), "PhotoCredit": ""}, "media": [media.dir / name]}
        swapped.append(n)
    config = {k: v for k, v in config.items() if k != "site"}
    config.update(output="hazmat-local.apkg", preview="preview-hazmat-local.html")
    print(f"手元用（画像 {len(local)} 枚を差し替え。公開しない）:")
    deck.build(config, swapped)


if __name__ == "__main__":
    main()
