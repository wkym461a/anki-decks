"""人体の部品を、体の中での位置が分かる図にする（左に全身、中央に拡大、右に別の2つの向きからの拡大＝三面図）。

    .venv/bin/python decks/anatomy/render.py femur liver:front:臓器   # build/anatomy/ に試しの図を書く

描き方: 三角形の上に点をまき、手前の点を残す（numpy だけで描く。3D の描画ライブラリは使わない）。
- 部品は、骨は象牙色、筋肉は赤茶、動脈は赤、静脈は青、というように、それぞれの色で描く（COLORS）。
- 背景には、体の輪郭（皮膚）と、まわりの器官（骨格と、同じ種類の器官）を淡く描く（前後の重なりは正しく描く）。
- 目当ての部品は、淡くせずにいちばん手前に描き、水色の輪郭線で囲む
  （体の奥にある臓器も見えるように、部品はいつも手前に描く）。
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import meshes  # noqa: E402

# 見る向きごとの、画面の横・奥行きの取り方（x=左右で体の左が＋、y=前後で前が−、z=高さ）
# （横, 縦, 奥行き）。奥行きは小さいほど手前
VIEWS = {
    "front": (lambda p: p[..., 0], lambda p: p[..., 2], lambda p: p[..., 1]),     # 前から（体の左が画面の右）
    "back": (lambda p: -p[..., 0], lambda p: p[..., 2], lambda p: -p[..., 1]),    # 後ろから
    "left": (lambda p: p[..., 1], lambda p: p[..., 2], lambda p: -p[..., 0]),     # 体の左側から（顔は画面の左を向く）
    "right": (lambda p: -p[..., 1], lambda p: p[..., 2], lambda p: p[..., 0]),    # 体の右側から
    "top": (lambda p: p[..., 0], lambda p: p[..., 1], lambda p: -p[..., 2]),      # 上から（体の前が画面の下、体の左が画面の右）
}
VIEW_JA = {"front": "前から", "back": "後ろから", "left": "左から", "right": "右から", "top": "上から"}
FONT = Path(__file__).resolve().parent.parent.parent / "assets" / "fonts" / "NotoSansCJK-Regular.ttc"
LIGHT = np.array([0.35, -0.45, 0.82])
LIGHT = LIGHT / np.linalg.norm(LIGHT)
BG = np.array([250, 249, 246], np.float32)
SKIN = (228, 208, 192)
MARK = (0, 150, 235)      # 目当ての部品を囲む線の色
DEFAULT = (205, 150, 135)

# 部品の色。上から順に当てはめ、下の行が上書きする（大きなまとまり → 個々の器官）。
# 血管を臓器より先に書くのは、肝臓や腎臓の部品に、中を通る血管が含まれているため（臓器の色にする）
COLORS = [
    ("cartilage organ", (196, 212, 220)),
    ("muscle organ", (168, 72, 62)), ("tendon", (225, 215, 200)), ("ligament organ", (225, 215, 200)),
    ("iliotibial tract", (225, 215, 200)), ("calcaneal tendon", (225, 215, 200)),
    ("artery", (204, 44, 40)), ("systemic arterial system", (204, 44, 40)),
    ("systemic venous system", (58, 84, 170)), ("portal venous system", (88, 70, 160)),
    ("alimentary system", (222, 160, 140)), ("tongue", (205, 110, 110)), ("esophagus", (200, 130, 110)),
    ("stomach", (224, 150, 140)), ("small intestine", (226, 170, 150)), ("large intestine", (200, 140, 120)),
    ("liver", (140, 62, 48)), ("gallbladder", (88, 138, 78)), ("biliary tree", (110, 150, 90)),
    ("pancreas", (232, 196, 132)), ("salivary gland", (226, 180, 130)),
    ("spleen", (118, 52, 72)), ("thymus", (226, 190, 170)), ("diaphragm", (176, 84, 72)),
    ("tracheobronchial tree", (180, 205, 222)), ("laryngeal cartilage", (196, 212, 220)), ("epiglottis", (196, 212, 220)),
    ("kidney", (150, 72, 58)), ("ureter", (228, 200, 150)), ("urinary bladder", (232, 204, 150)),
    ("urethra", (228, 200, 150)), ("adrenal gland", (226, 180, 80)),
    ("testis", (232, 212, 196)), ("epididymis", (220, 190, 170)), ("deferent duct", (220, 190, 170)),
    ("seminal vesicle", (226, 196, 160)), ("prostate", (200, 150, 130)),
    ("neuraxis", (232, 196, 186)), ("brain", (232, 196, 186)), ("cerebellum", (222, 176, 166)),
    ("brainstem", (226, 206, 190)), ("nerve", (236, 206, 84)), ("optic nerve", (236, 206, 84)), ("optic chiasm", (236, 206, 84)),
    ("optic tract", (236, 206, 84)), ("pituitary gland", (214, 130, 120)), ("pineal body", (214, 130, 120)),
    ("lateral ventricle", (150, 190, 220)), ("third ventricle", (150, 190, 220)),
    ("fourth ventricle", (150, 190, 220)), ("cerebral aqueduct", (150, 190, 220)),
    ("left eyeball", (240, 238, 232)), ("right eyeball", (240, 238, 232)), ("iris", (96, 70, 50)),
    ("cornea", (200, 222, 236)), ("lens", (214, 226, 236)), ("lacrimal gland", (226, 180, 130)),
    ("heart", (178, 60, 56)), ("coronary artery", (204, 44, 40)), ("cardiac vein", (58, 84, 170)),
    ("pulmonary vein", (204, 44, 40)), ("pulmonary artery", (58, 84, 170)), ("pulmonary trunk", (58, 84, 170)),
    ("superior vena cava", (58, 84, 170)), ("inferior vena cava", (58, 84, 170)), ("coronary sinus tree", (58, 84, 170)),
    ("aortic valve", (236, 222, 200)), ("mitral valve", (236, 222, 200)),
    ("tricuspid valve", (236, 222, 200)), ("pulmonary valve", (236, 222, 200)),
    # 骨と歯は最後に書く（顎の骨や歯が、消化器のまとまりにも入っているため）
    ("bone organ", (226, 214, 188)), ("intervertebral disk", (196, 212, 220)), ("tooth", (245, 242, 232)),
]
BONES = ["bone organ", "skeletal system", "cartilage organ", "intervertebral disk", "tooth"]
ORGANS = ["alimentary system", "liver", "gallbladder", "pancreas", "spleen", "thymus", "heart", "kidney", "ureter",
          "urinary bladder", "adrenal gland", "tracheobronchial tree", "laryngeal cartilage", "testis", "prostate",
          "brain", "left eyeball", "right eyeball", "salivary gland"]
# 種類ごとの、背景に淡く描く「まわりの器官」。[(部品の名前, 濃さ)] を上から順に重ねる
# （1つの層の中では前後の重なりを正しく描く。臓器や脳は、骨に隠れないよう、骨の層の上に重ねる）
AROUND = {
    "骨": [(BONES, 0.5)],
    "筋肉": [(BONES + ["muscle organ", "tendon"], 0.5)],
    "臓器": [(BONES, 0.3), (ORGANS, 0.5)],
    "血管": [(BONES, 0.3), (["systemic arterial system", "systemic venous system", "portal venous system", "heart", "kidney"], 0.5)],
    "脳・神経": [(BONES, 0.25), (["brain", "left eyeball", "right eyeball", "nerve"], 0.55)],
}
# 系統ごとの「つながる器官」。まわりの器官のうち、これだけは濃いめに描く
# （小腸なら胃や大腸とのつながり、神経なら脳や眼球との関係が見えるように）
RELATED = {
    "消化器": ["alimentary system", "liver", "gallbladder", "biliary tree", "pancreas", "salivary gland"],
    "呼吸器": ["tracheobronchial tree", "laryngeal cartilage", "epiglottis", "diaphragm"],
    "循環器": ["heart", "aorta", "superior vena cava", "inferior vena cava", "pulmonary trunk"],
    "リンパ系": ["spleen", "thymus", "stomach", "heart"],
    "泌尿器": ["kidney", "ureter", "urinary bladder", "urethra", "adrenal gland"],
    "生殖器": ["testis", "epididymis", "deferent duct", "seminal vesicle", "prostate", "urinary bladder", "urethra"],
    "内分泌": ["pituitary gland", "pineal body", "adrenal gland", "pancreas", "testis", "thymus", "kidney", "brain"],
    "感覚器": ["left eyeball", "right eyeball", "optic nerve", "optic chiasm", "lacrimal gland", "nerve"],
    "動脈": ["systemic arterial system", "heart"],
    "静脈": ["systemic venous system", "portal venous system", "heart"],
    "脳": ["brain"], "脳室": ["brain", "lateral ventricle", "third ventricle", "fourth ventricle", "cerebral aqueduct"],
    "神経": ["brain", "nerve", "optic chiasm", "optic tract", "left eyeball", "right eyeball"],
}
_colors = {}


def colors(body):
    """{要素の番号: 色}。体ごと（男性の体・女性の体）に作る。色の表は、体が COLORS を持っていればそれを使う。"""
    if id(body) not in _colors:
        table = _colors[id(body)] = {}
        for name, rgb in getattr(body, "COLORS", COLORS):
            if name.lower() in body.by_name:
                for f in body.fids(name):
                    table[f] = rgb
    return _colors[id(body)]


MALE_MARK, FEMALE_MARK, OFF_MARK = (42, 110, 200), (214, 62, 122), (205, 205, 205)


def sex_mark(img, sex, at=(8, 8), r=11):
    """図の隅に、男女の記号（♂♀の形の絵）を描く。その器官がある性は色つき、無い性は薄い灰色。

    sex は "m"（男性だけ）・"f"（女性だけ）・""（男女とも）。
    """
    d = ImageDraw.Draw(img)
    x, y = at
    d.rounded_rectangle([x - 4, y - 4, x + 4 * r + 34, y + 2 * r + 22], radius=6, fill=(255, 255, 255),
                        outline=(200, 200, 200))
    male = MALE_MARK if sex in ("", "m") else OFF_MARK
    female = FEMALE_MARK if sex in ("", "f") else OFF_MARK
    w = 4
    # ♂: 丸と、右上への矢印
    cx, cy = x + r + 2, y + r + 14
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=male, width=w)
    tip = (cx + r + 9, cy - r - 9)
    d.line([cx + r * 0.7, cy - r * 0.7, tip[0], tip[1]], fill=male, width=w)
    d.line([tip[0] - 10, tip[1], tip[0], tip[1]], fill=male, width=w)
    d.line([tip[0], tip[1], tip[0], tip[1] + 10], fill=male, width=w)
    # ♀: 丸と、下への十字
    cx, cy = x + 3 * r + 26, y + r + 1
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=female, width=w)
    d.line([cx, cy + r, cx, cy + r + 17], fill=female, width=w)
    d.line([cx - 8, cy + r + 9, cx + 8, cy + r + 9], fill=female, width=w)
    return img


def gather(body, fids):
    """要素の集まりを、(三角形 (n,3,3), 三角形ごとの色 (n,3)) にする。"""
    table = colors(body)
    tris, cols = [], []
    for f in sorted(fids):
        t = body.element(f)
        if t is not None and len(t):
            tris.append(t)
            cols.append(np.tile(np.asarray(table.get(f, DEFAULT), np.float32), (len(t), 1)))
    if not tris:
        return np.zeros((0, 3, 3), np.float32), np.zeros((0, 3), np.float32)
    return np.concatenate(tris), np.concatenate(cols)


def project(tri, view):
    """三角形 (n,3,3) を、画面の (横, 縦, 奥行き) にする。縦は上が＋。"""
    fx, fy, fd = VIEWS[view]
    return np.stack([fx(tri), fy(tri), fd(tri)], axis=-1)


def splat(tri, col, view, box, size, density=2.5, seed=0):
    """三角形を点にして描く。box=(横の最小, 縦の最小, 横の最大, 縦の最大)（mm）、size=(幅, 高さ)（px）。

    返すのは (色の画像 (h,w,3), 描かれた所のマスク)。すき間は、まわりの点の色でならして埋める。
    """
    w, h = size
    img = np.zeros((h, w, 3), np.float32)
    mask = np.zeros((h, w), bool)
    if len(tri) == 0:
        return img, mask
    p = project(tri.astype(np.float32), view)
    scale = w / (box[2] - box[0])
    lo, hi = p.min(axis=1), p.max(axis=1)                      # 枠の外の三角形は捨てる
    keep = (hi[:, 0] >= box[0]) & (lo[:, 0] <= box[2]) & (hi[:, 1] >= box[1]) & (lo[:, 1] <= box[3])
    p, col = p[keep], col[keep]
    if len(p) == 0:
        return img, mask
    e1, e2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    normal = np.cross(e1, e2)
    area = np.abs(normal[:, 2]) * 0.5 * scale * scale          # 画面の上での面積（px²）
    length = np.linalg.norm(normal, axis=1) + 1e-9
    lam = np.abs(normal @ np.array([LIGHT[0], LIGHT[2], LIGHT[1]])) / length
    shaded = col * (0.5 + 0.5 * lam)[:, None]
    n = np.clip(np.ceil(area * density), 1, 4000).astype(np.int64)
    idx = np.repeat(np.arange(len(p)), n)
    rng = np.random.default_rng(seed)
    a, b = rng.random(len(idx), dtype=np.float32), rng.random(len(idx), dtype=np.float32)
    flip = a + b > 1
    a[flip], b[flip] = 1 - a[flip], 1 - b[flip]
    pts = p[idx, 0] + a[:, None] * e1[idx] + b[:, None] * e2[idx]
    px = ((pts[:, 0] - box[0]) * scale).astype(np.int64)
    py = ((box[3] - pts[:, 1]) * scale).astype(np.int64)
    ok = (px >= 0) & (px < w) & (py >= 0) & (py < h)
    px, py, depth, idx = px[ok], py[ok], pts[ok, 2], idx[ok]
    order = np.argsort(-depth, kind="stable")                   # 奥から順に書いて、手前を残す
    img[py[order], px[order]] = shaded[idx[order]]
    mask[py, px] = True
    # すき間を埋める: マスクを閉じ、空いた画素にはまわり 3×3 の点の平均の色を入れる
    closed = np.asarray(Image.fromarray((mask * 255).astype(np.uint8))
                        .filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))) > 0
    holes = closed & ~mask
    if holes.any():
        pad_i, pad_m = np.pad(img, ((1, 1), (1, 1), (0, 0))), np.pad(mask, 1).astype(np.float32)
        acc, cnt = np.zeros_like(img), np.zeros((h, w), np.float32)
        for dy in range(3):
            for dx in range(3):
                acc += pad_i[dy:dy + h, dx:dx + w]
                cnt += pad_m[dy:dy + h, dx:dx + w]
        img[holes] = (acc / np.maximum(cnt, 1)[..., None])[holes]
    return img, closed


def ring(mask, width):
    """マスクの外側の、幅 width 画素の帯。"""
    m = Image.fromarray((mask * 255).astype(np.uint8))
    return (np.asarray(m.filter(ImageFilter.MaxFilter(2 * width + 1))) > 0) & ~mask


def panel(scene, view, box, size, slab=None, label=True):
    """1枚の図。scene = (皮膚, まわりの器官の層 [(三角形, 色, 濃さ, 色を抜く割合)], 目当ての部品 (三角形, 色))。

    slab=(下, 上) を渡すと、皮膚とまわりの器官を、その高さの範囲にあるものだけにする（上から見た図で、
    頭や肩が重ならないように、目当ての部品の高さで輪切りにする）。
    """
    skin, around, part = scene
    if slab:
        def cut(tri, *rest):
            z = tri[..., 2].mean(axis=1)
            keep = (z >= slab[0]) & (z <= slab[1])
            return (tri[keep],) + tuple(r[keep] if isinstance(r, np.ndarray) else r for r in rest)
        skin, around = cut(skin)[0], [cut(*layer) for layer in around]
    canvas = np.tile(BG, (size[1], size[0], 1))
    _, m = splat(skin, np.zeros((len(skin), 3), np.float32), view, box, size)
    canvas[m] = canvas[m] * 0.45 + np.asarray(SKIN, np.float32) * 0.55
    canvas[ring(m, 1)] = (150, 140, 132)
    for tri, col, alpha, wash in around:
        img, m = splat(tri, col, view, box, size)
        grey = img.mean(axis=2, keepdims=True)
        faded = img * (1 - wash) + grey * wash                  # まわりは、色を少し抜いて淡く
        canvas[m] = canvas[m] * (1 - alpha) + faded[m] * alpha
    img, m = splat(*part, view, box, size)
    canvas[m] = img[m]
    canvas[ring(m, 3)] = MARK                                   # 目当ての部品を、水色の線で囲む
    canvas[ring(m, 1)] = (0, 70, 130)
    if label:
        im = Image.fromarray(canvas.astype(np.uint8))
        d = ImageDraw.Draw(im)
        font = ImageFont.truetype(str(FONT), 17)
        text = VIEW_JA[view]
        w = d.textlength(text, font=font)
        d.rectangle([0, 0, w + 12, 26], fill=(255, 255, 255))
        d.text((6, 1), text, fill=(70, 70, 70), font=font)
        canvas = np.asarray(im).astype(np.float32)
    return canvas


def fit(box, ratio):
    """枠を、縦横の比（幅÷高さ）に合うように広げる。"""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    if w / h < ratio:
        d = (h * ratio - w) / 2
        x0, x1 = x0 - d, x1 + d
    else:
        d = (w / ratio - h) / 2
        y0, y1 = y0 - d, y1 + d
    return x0, y0, x1, y1


def figure(body, parts, group="骨", view="front", extra=(), related=(), color=None, margin=1.0, out=None,
           layers=None, sex=""):
    """部品の図を作る。左に全身（部品の場所）、右に拡大。

    parts は目当ての部品の名前（複数可）、group は種類（まわりに描く器官を決める）、
    extra はまわりに足す部品の名前。related は、まわりの器官の上に濃いめに重ねる「つながる器官」の名前。
    color は目当ての部品の色（無ければ COLORS の色）。margin は、拡大の枠を部品の大きさの何倍ぶん広げるか。
    """
    H, W1, W2, W3 = 640, 250, 430, 300
    H3 = (H - 6) // 2
    skin = body.triangles("skin")
    target = body.fids(parts)
    layers = [(list(names), alpha) for names, alpha in (layers or AROUND[group])]   # layers: 体ごとの「まわりの器官」
    layers[-1][0].extend(extra)
    near = body.fids([n for n in related if n.lower() in body.by_name]) - target
    around = [gather(body, body.fids(names) - target - near) + (alpha, 0.4) for names, alpha in layers]
    if near:
        around.append(gather(body, near) + (0.8, 0.15))
    part, col = gather(body, target)
    if color:
        col = np.tile(np.asarray(color, np.float32), (len(part), 1))
    scene = (skin, around, (part, col))
    wp = project(skin, view)
    wbox = fit((wp[..., 0].min() - 20, wp[..., 1].min() - 20, wp[..., 0].max() + 20, wp[..., 1].max() + 20), W1 / H)

    def zoom_box(tri, v, ratio):
        pp = project(tri, v)
        x0, y0, x1, y1 = pp[..., 0].min(), pp[..., 1].min(), pp[..., 0].max(), pp[..., 1].max()
        pad = max(x1 - x0, y1 - y0) * margin * 0.5 + 25
        pad = max(pad, 75 - (y1 - y0) / 2)   # 小さい部品でも、まわりが分かる広さ（縦 150 mm 以上）を写す
        return fit((x0 - pad, y0 - pad, x1 + pad, y1 + pad), ratio)

    zbox = zoom_box(part, view, W2 / H)
    focus = part
    # 左右に遠く分かれた部品（両腕の骨など）は、両方を写すと全身の図と変わらなくなるので、体の左側だけを拡大する
    # （腎臓のように左右が近いものは、両方を写す）
    side = part[part[..., 0].mean(axis=1) > 0]
    if 0 < len(side) < len(part):
        sbox = zoom_box(side, view, W2 / H)
        if (sbox[3] - sbox[1]) < 0.6 * (zbox[3] - zbox[1]) and (zbox[3] - zbox[1]) > 0.4 * (wbox[3] - wbox[1]):
            zbox, focus = sbox, side
    # 三面図: 指定の向き・それと直角の横（か前）からの向き・上から
    if view in ("front", "back"):
        second = "left" if focus[..., 0].mean() >= -5 else "right"   # 部品がある側から見る（正中のものは左から）
    else:
        second = "front"
    z0, z1 = focus[..., 2].min(), focus[..., 2].max()
    zpad = max(30.0, (z1 - z0) * 0.15)
    slab = (z0 - zpad, z1 + zpad)
    whole = (zbox[3] - zbox[1]) > 0.8 * (wbox[3] - wbox[1])
    gap = 6
    if whole:   # 部品が全身に近い大きさなら、拡大はせず、全身を2つの向きから描く
        wp2 = project(skin, second)
        wbox2 = fit((wp2[..., 0].min() - 20, wp2[..., 1].min() - 20, wp2[..., 0].max() + 20, wp2[..., 1].max() + 20),
                    W3 / H)
        wide = fit(wbox, W3 / H)
        cells = [(panel(scene, view, wide, (W3, H)), (0, 0)),
                 (panel(scene, second, wbox2, (W3, H)), (W3 + gap, 0)),
                 (panel(scene, "top", zoom_box(focus, "top", W3 / H3), (W3, H3), slab=slab), (2 * (W3 + gap), 0))]
        img = Image.new("RGB", (3 * W3 + 2 * gap, H), (255, 255, 255))
        for cell, pos in cells:
            img.paste(Image.fromarray(cell.astype(np.uint8)), pos)
    else:
        x2, x3 = W1 + gap, W1 + gap + W2 + gap
        cells = [(panel(scene, view, wbox, (W1, H), label=False), (0, 0)),
                 (panel(scene, view, zbox, (W2, H)), (x2, 0)),
                 (panel(scene, second, zoom_box(focus, second, W3 / H3), (W3, H3)), (x3, 0)),
                 (panel(scene, "top", zoom_box(focus, "top", W3 / H3), (W3, H3), slab=slab), (x3, H3 + gap))]
        img = Image.new("RGB", (x3 + W3, H), (255, 255, 255))
        for cell, pos in cells:
            img.paste(Image.fromarray(cell.astype(np.uint8)), pos)
        s = W1 / (wbox[2] - wbox[0])                                 # 全身の図に、拡大した範囲の枠を描く
        d = ImageDraw.Draw(img)
        d.rectangle([(zbox[0] - wbox[0]) * s, (wbox[3] - zbox[3]) * s, (zbox[2] - wbox[0]) * s, (wbox[3] - zbox[1]) * s],
                    outline=(90, 90, 90), width=2)
        d.rectangle([x2, 0, x2 + W2 - 1, H - 1], outline=(90, 90, 90), width=2)
        d.rectangle([x3, 0, x3 + W3 - 1, H3 - 1], outline=(150, 150, 150), width=1)
        d.rectangle([x3, H3 + gap, x3 + W3 - 1, H - 1], outline=(150, 150, 150), width=1)
    sex_mark(img, sex, at=(8, img.size[1] - 52))   # 左下の隅（全身の図の足もとの横。頭や部品に重ならない）
    if out:
        img.save(out, quality=88)
    return img


if __name__ == "__main__":
    body = meshes.Body()
    out_dir = meshes.ROOT / "build" / "anatomy"
    out_dir.mkdir(parents=True, exist_ok=True)
    for spec in sys.argv[1:]:
        name, view, group = (spec.split(":") + ["", ""])[:3]
        figure(body, name.split("|"), group or "骨", view or "front",
               out=out_dir / f"{name.replace(' ', '_').replace('|', '+')}_{view or 'front'}.jpg")
        print(name)
