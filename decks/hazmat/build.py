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
    """ベンゼン環（ケクレ構造）。二重結合の内側の線は、両端をとなりの辺にくっつける。"""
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
        if k % 2 == 0:  # 1つおきの辺が二重結合。内側の線は辺に平行で、両端をとなりの辺にくっつける
            (xp, yp), (xn, yn) = pts[k - 1], pts[(k + 2) % 6]
            t = 0.2  # となりの辺の上を、頂点からどれだけ進んだ所につけるか
            ax.plot([x0 + (xp - x0) * t, x1 + (xn - x1) * t],
                    [y0 + (yp - y0) * t, y1 + (yn - y1) * t], **style)
    fig.savefig(out_path, facecolor="#ffffff")
    plt.close(fig)


INK, OXYGEN = "#22252a", "#c0392b"
# 原子団の文字と、結合が出る原子（C や O）の中心から見た左右の幅。CH3 などは C を結合の位置に置く
GROUPS = {
    "CH3": (r"$\mathrm{CH_3}$", 0.14, 0.50), "CH2": (r"$\mathrm{CH_2}$", 0.14, 0.50), "CH": (r"$\mathrm{CH}$", 0.14, 0.36),
    "H3C": (r"$\mathrm{H_3C}$", 0.50, 0.14), "C": (r"$\mathrm{C}$", 0.14, 0.14), "H": (r"$\mathrm{H}$", 0.14, 0.14),
    "O": (r"$\mathrm{O}$", 0.16, 0.16),
}


def draw_structure(out_path, atoms, bonds, xlim, ylim):
    """構造式を描く。atoms は (原子団, x, y)、bonds は (原子の番号, 原子の番号, 結合の本数)。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    scale = 1.15  # 1目盛りを何インチにするか
    fig = plt.figure(figsize=((xlim[1] - xlim[0]) * scale, (ylim[1] - ylim[0]) * scale), dpi=200)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_axis_off()
    half_h, pad = 0.2, 0.07

    def edge(i, dx, dy):
        """原子 i の中心から (dx, dy) の向きに、文字の枠を出るまでの距離。"""
        _, left, right = GROUPS[atoms[i][0]]
        reach = []
        if dx:
            reach.append((right if dx > 0 else left) / abs(dx))
        if dy:
            reach.append(half_h / abs(dy))
        return min(reach) + pad

    for i, j, order in bonds:
        (_, x0, y0), (_, x1, y1) = atoms[i], atoms[j]
        length = math.hypot(x1 - x0, y1 - y0)
        dx, dy = (x1 - x0) / length, (y1 - y0) / length
        s0, s1 = edge(i, dx, dy), length - edge(j, -dx, -dy)
        for off in ([0] if order == 1 else [-0.065, 0.065]):  # 二重結合は2本を平行に引く
            ox, oy = -dy * off, dx * off
            ax.plot([x0 + dx * s0 + ox, x0 + dx * s1 + ox], [y0 + dy * s0 + oy, y0 + dy * s1 + oy],
                    color=INK, linewidth=4, solid_capstyle="round")
    for name, x, y in atoms:
        text, left, _ = GROUPS[name]
        ax.text(x - left, y - 0.01, text, ha="left", va="center", fontsize=26, color=OXYGEN if name == "O" else INK)
    fig.savefig(out_path, facecolor="#ffffff")
    plt.close(fig)


def draw_diethyl_ether(out_path):
    """ジエチルエーテル: CH3－CH2－O－CH2－CH3。左のエチル基は H3C と書いて、C を酸素の側に向ける。"""
    atoms = [("H3C", 0, 0), ("CH2", 0.75, 0), ("O", 1.95, 0), ("CH2", 2.75, 0), ("CH3", 3.95, 0)]
    draw_structure(out_path, atoms, [(0, 1, 1), (1, 2, 1), (2, 3, 1), (3, 4, 1)], (-0.75, 4.7), (-0.6, 0.6))


def draw_acetaldehyde(out_path):
    """アセトアルデヒド: CH3－CHO。アルデヒド基の C=O を二重結合で上に出す。"""
    atoms = [("H3C", 0, 0), ("C", 0.8, 0), ("H", 1.6, 0), ("O", 0.8, 0.85)]
    draw_structure(out_path, atoms, [(0, 1, 1), (1, 2, 1), (1, 3, 2)], (-0.75, 2.0), (-0.5, 1.3))


def draw_propylene_oxide(out_path):
    """酸化プロピレン: CH と CH2 と O の三角形の環（エポキシド）に、メチル基が付く。"""
    atoms = [("H3C", 0, 0), ("CH", 0.8, 0), ("CH2", 1.9, 0), ("O", 1.35, 0.9)]
    draw_structure(out_path, atoms, [(0, 1, 1), (1, 2, 1), (1, 3, 1), (2, 3, 1)], (-0.75, 2.65), (-0.5, 1.35))


DRAWINGS = {"benzene": draw_benzene, "diethyl-ether": draw_diethyl_ether, "acetaldehyde": draw_acetaldehyde,
            "propylene-oxide": draw_propylene_oxide}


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


if __name__ == "__main__":
    main()
