"""自然地理の位置図を、衛星画像の地球儀（正射図法）として描く。1つの地物につき、問いの面と答えの面の2枚。

- 画像は NASA の Blue Marble Next Generation（地形と海底地形つき、2004年7月。北半球の雪が少ない月。パブリックドメイン）。
  初回に cache/geography_bm/ へ取ってくる（約30MB）。
- 地物を画面の中心に置いた正射図法で描くので、南極や高緯度の形がゆがまない。広い地物は地球全体が丸く見える。
- 問いの面は衛星画像と地物の印に、国境（日本の地物は県境も）を重ねる（名前は出さない。2026-12-22 に利用者の指示）。
  答えの面には、さらに国名（日本の地物は県名）を重ねる。
"""
import urllib.request
from pathlib import Path

import numpy as np
import shapely
from PIL import Image, ImageDraw, ImageFont

from ankigen import divisions, maps

ROOT = Path(__file__).resolve().parent.parent.parent
CACHE = ROOT / "cache" / "geography_bm"
URL = ("https://assets.science.nasa.gov/content/dam/science/esd/eo/images/bmng/bmng-topography-bathymetry/"
       "july/world.topo.bathy.200407.3x21600x10800.jpg")
CREDIT = "NASA Earth Observatory（Blue Marble Next Generation）"
W, H = 850, 680
INSET = 300                 # 隅の小さい地球の直径（画素）。2026-12-23 に利用者の求めで 150 から 220 に、2026-12-24 に 300 に大きくした
INSET_PAD = 12              # 隅からの余白
SS = 2                      # この倍率で描いてから縮める（線と縁をなめらかにする）
MIN_HALF = {"poly": 7.0, "line": 7.0, "point": 9.0}   # 視野の半径（度）の下限
MIN_HALF_JP = {"poly": 1.5, "line": 2.6, "point": 2.6}   # 日本の地物の視野の半径（度）の下限。面は形が分かるように近くから見る
WHOLE = 36.0                # 視野の半径がこれを超えたら、地球全体を描く
RED = (232, 48, 40)
SPACE = (8, 10, 16)
_levels = None
_areas = None


def levels():
    """衛星画像を、元の大きさと、縮めたもの（遠くから見る図用）で持つ。[(1度あたりの画素, 配列)]。"""
    global _levels
    if _levels is None:
        CACHE.mkdir(parents=True, exist_ok=True)
        src = CACHE / "bm21600.jpg"
        if not src.exists():
            req = urllib.request.Request(URL, headers={"User-Agent": "anki-deck-builder/0.1 (study deck generator)"})
            with urllib.request.urlopen(req, timeout=900) as r:
                src.write_bytes(r.read())
        _levels = []
        for width in (21600, 7200, 2400):
            path = CACHE / f"bm{width}.npy"
            if not path.exists():
                Image.MAX_IMAGE_PIXELS = None
                im = Image.open(src).convert("RGB")
                if width != 21600:
                    im = im.resize((width, width // 2), Image.Resampling.LANCZOS)
                np.save(path, np.asarray(im))
            _levels.append((width / 360.0, np.load(path, mmap_mode="r")))
    return _levels


def _sample(lon, lat, ppd_out):
    """経度・緯度の配列の場所の色（線形補間）。出す図の細かさに合う大きさの画像から取る。"""
    lv = levels()
    ppd, img = next(((p, a) for p, a in reversed(lv) if p >= ppd_out * 0.9), lv[0])
    h, w = img.shape[:2]
    x = (lon + 180.0) * ppd - 0.5
    y = np.clip((90.0 - lat) * ppd - 0.5, 0, h - 1)
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    y1 = np.minimum(y0 + 1, h - 1)
    xa, xb = x0 % w, (x0 + 1) % w
    # 要る範囲だけを読む（元の画像は大きいので）
    out = (img[y0, xa] * (1 - fx) * (1 - fy) + img[y0, xb] * fx * (1 - fy)
           + img[y1, xa] * (1 - fx) * fy + img[y1, xb] * fx * fy)
    return out


class View:
    """中心（lon0, lat0）と視野の半径（度）で決まる正射図法の画面。"""

    def __init__(self, lon0, lat0, half, w=W, h=H):
        self.lon0, self.lat0, self.half, self.w, self.h = lon0, lat0, half, w, h
        self.whole = half >= WHOLE
        # 画面の短い辺の半分が、地球の半径の k 倍にあたる
        self.k = 1.06 if self.whole else np.sin(np.radians(half))
        self.scale = (min(w, h) / 2) / self.k     # 地球の半径が何画素か
        self.ppd = self.scale * np.pi / 180        # 中心での1度あたりの画素

    def forward(self, lon, lat):
        """経度・緯度 → 画素（x, y）と、手前の半球にあるか。"""
        lam, phi = np.radians(np.asarray(lon, float) - self.lon0), np.radians(np.asarray(lat, float))
        p0 = np.radians(self.lat0)
        cosc = np.sin(p0) * np.sin(phi) + np.cos(p0) * np.cos(phi) * np.cos(lam)
        x = np.cos(phi) * np.sin(lam)
        y = np.cos(p0) * np.sin(phi) - np.sin(p0) * np.cos(phi) * np.cos(lam)
        return self.w / 2 + x * self.scale, self.h / 2 - y * self.scale, cosc > 0.02

    def inverse(self):
        """画素ごとの経度・緯度と、地球の上にあるか。"""
        xs = (np.arange(self.w) + 0.5 - self.w / 2) / self.scale
        ys = (self.h / 2 - np.arange(self.h) - 0.5) / self.scale
        u, v = np.meshgrid(xs, ys)
        rho = np.hypot(u, v)
        on = rho < 1.0
        rho_ = np.where(on, np.maximum(rho, 1e-12), 0.5)
        c = np.arcsin(np.clip(rho_, 0, 1))
        p0 = np.radians(self.lat0)
        lat = np.arcsin(np.clip(np.cos(c) * np.sin(p0) + v * np.sin(c) * np.cos(p0) / rho_, -1, 1))
        lon = self.lon0 + np.degrees(np.arctan2(u * np.sin(c), rho_ * np.cos(p0) * np.cos(c) - v * np.sin(p0) * np.sin(c)))
        lon = (lon + 180.0) % 360.0 - 180.0
        return lon, np.degrees(lat), on, rho


def base(view):
    """衛星画像の地球（地物の印なし）。"""
    lon, lat, on, rho = view.inverse()
    rgb = _sample(lon, lat, view.ppd)
    if view.whole:   # 丸みが分かるように、縁を少し暗くする
        rgb = rgb * (0.72 + 0.28 * np.sqrt(np.clip(1 - rho ** 2, 0, 1)))[..., None] * 1.12
    rgb = np.where(on[..., None], rgb, np.array(SPACE, float))
    return rgb, lon, lat, on


def center_of(geom):
    """地物の中心（経度・緯度）と、中心からいちばん遠い所までの角度（度）。"""
    pts = shapely.get_coordinates(geom.segmentize(2.0) if geom.geom_type != "Point" else geom)
    lam, phi = np.radians(pts[:, 0]), np.radians(pts[:, 1])
    xyz = np.stack([np.cos(phi) * np.cos(lam), np.cos(phi) * np.sin(lam), np.sin(phi)], 1)
    if "Polygon" in geom.geom_type:
        # 面は、面積で重みを付けた中心（頂点の多い海岸線に引っぱられないように、粗い格子の点で）
        x0, y0, x1, y1 = geom.bounds
        step = max((x1 - x0), (y1 - y0)) / 60 or 1
        gx, gy = np.meshgrid(np.arange(x0, x1 + step, step), np.arange(y0, y1 + step, step))
        inside = shapely.contains_xy(geom, gx, gy)
        if inside.sum() >= 5:
            la, ph = np.radians(gx[inside]), np.radians(gy[inside])
            wgt = np.cos(ph)
            m = np.stack([np.cos(ph) * np.cos(la) * wgt, np.cos(ph) * np.sin(la) * wgt, np.sin(ph) * wgt], 1).sum(0)
        else:
            m = xyz.mean(0)
    else:
        m = xyz.mean(0)
    m = m / (np.linalg.norm(m) or 1)
    reach = np.degrees(np.arccos(np.clip(xyz @ m, -1, 1))).max()
    return float(np.degrees(np.arctan2(m[1], m[0]))), float(np.degrees(np.arcsin(m[2]))), float(reach)


def _lines(draw, view, geom, fill, width, s=SS):
    """線（や面の縁）を、手前の半球にある部分だけ描く。"""
    for part in shapely.get_parts(geom.boundary if "Polygon" in geom.geom_type else geom):
        for line in shapely.get_parts(part):
            xy = shapely.get_coordinates(line.segmentize(1.0))
            x, y, vis = view.forward(xy[:, 0], xy[:, 1])
            run = []
            for px, py, ok in zip(x * s, y * s, vis):
                if ok:
                    run.append((px, py))
                else:
                    if len(run) > 1:
                        draw.line(run, fill=fill, width=width, joint="curve")
                    run = []
            if len(run) > 1:
                draw.line(run, fill=fill, width=width, joint="curve")


def _edge(mask, r):
    """面の縁（幅 r 画素）。"""
    grown = mask.copy()
    for dx in range(-r, r + 1):
        for dy in range(-r, r + 1):
            if dx * dx + dy * dy <= r * r and (dx or dy):
                grown |= np.roll(np.roll(mask, dx, 1), dy, 0)
    return grown & ~mask


def draw(geom, shape, kind, out_quiz, out_answer, names_ja, prefs=None, states=()):
    """prefs に都道府県の (名前, 形) の並びを渡すと、日本の地物として、近くから見た図にし、答えの面に県境と県名を入れる。

    アメリカの州境・中国の省境・イギリスの4つの国の境は、どの図でも国境より細く薄く描く。states（その区分の (名前, 形)）を
    渡すと、答えの面にその区分の名前も入れる（2026-12-23 に利用者の求めで足した）。"""
    lon0, lat0, reach = center_of(geom)
    half = max(MIN_HALF_JP[shape] if prefs else MIN_HALF[shape], reach * (2.2 if prefs else 1.75))
    view = View(lon0, lat0, 90.0 if half >= WHOLE else half)
    rgb, lon, lat, on = base(view)

    if shape == "poly":
        mask = shapely.contains_xy(geom, lon, lat) & on
        if mask.sum() > 40:
            tint = np.array(RED, float)
            # 暗い海の上でも塗った所が分かるように、少し明るくしてから色を重ねる
            rgb = np.where(mask[..., None], (rgb * 0.75 + 45) * 0.56 + tint * 0.44, rgb)
            rgb = np.where(_edge(mask, 2)[..., None], np.array((255, 236, 230), float), rgb)
            rgb = np.where((_edge(mask, 1))[..., None], tint, rgb)
            shape_mark = "ring" if mask.sum() < (150 if prefs else 700) else None   # 小さな島などは、塗ったうえで輪でも囲む
        else:
            shape_mark = "ring"   # 塗っても見えない小さな島などは輪で囲む
    else:
        shape_mark = "triangle" if kind == "山・低地点" else "ring" if shape == "point" else None
    img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
    corner = None if view.whole else _corner(view, geom, shape, mask if shape == "poly" else None)

    for out_path, names in ((out_quiz, False), (out_answer, True)):
        big = img.resize((view.w * SS, view.h * SS), Image.Resampling.BICUBIC)
        d = ImageDraw.Draw(big, "RGBA")
        if True:   # 国境と県境は、問いの面にも答えの面にも描く（名前は答えの面だけ）
            world = maps.world()
            for g in world.geometry:
                _lines(d, view, g, (255, 255, 255, 150), 2)
            if not prefs:
                _lines(d, view, divisions.borders(), (255, 255, 255, 115), 2)
            for _, g in prefs or ():
                if g.distance(geom) < view.half * 1.6:
                    _lines(d, view, g, (255, 255, 255, 170), 2)
        if shape == "line":
            _lines(d, view, geom, (255, 255, 255, 255), 5 * SS)
            _lines(d, view, geom, RED + (255,), 3 * SS)
        if shape_mark:
            c = geom.centroid
            x, y, _ = view.forward(c.x, c.y)
            x, y = float(x) * SS, float(y) * SS
            if shape_mark == "triangle":
                r = 11 * SS
                pts = [(x, y - r), (x - r * 0.9, y + r * 0.7), (x + r * 0.9, y + r * 0.7)]
                d.polygon(pts, fill=RED + (255,), outline=(255, 255, 255, 255), width=SS + 1)
            else:
                for r, col, wd in ((17 * SS, (255, 255, 255, 255), 5 * SS), (17 * SS, RED + (255,), 3 * SS)):
                    d.ellipse([x - r, y - r, x + r, y + r], outline=col, width=wd)
                if shape == "point":
                    d.ellipse([x - 3 * SS, y - 3 * SS, x + 3 * SS, y + 3 * SS], fill=RED + (255,))
        out = big.resize((view.w, view.h), Image.Resampling.LANCZOS).convert("RGB")
        if names and prefs:
            _labels_jp(out, view, prefs, corner=corner)
        elif names:
            _labels(out, view, names_ja, _labels_jp(out, view, states, size=14, corner=corner) if states else None,
                    corner=corner)
        if corner:
            _inset(out, lon0, lat0, corner)
        out.save(out_path, quality=84, optimize=True)


def _in_corner(corner, x, y, tw, size):
    """文字（中心 x, y、幅 tw）が隅の小さい地球に重なるか。"""
    if not corner:
        return False
    x0, y0 = corner
    return x + tw / 2 + 4 > x0 and x - tw / 2 - 4 < x0 + INSET and y + size > y0 and y - size < y0 + INSET


def _corner(view, geom, shape, mask):
    """隅の小さい地球を置く隅（左上の画素の位置）。四隅のうち、塗った所や線・印とそのまわりに重ならない隅。
    重ならない隅が無ければ、重なりのいちばん少ない隅（同じなら左下・右下・左上・右上の順）。"""
    if mask is not None and mask.sum() > 40:
        ys, xs = np.nonzero(mask)
    elif shape == "line":
        xy = np.concatenate([shapely.get_coordinates(l.segmentize(0.2)) for l in shapely.get_parts(geom)])
        xs, ys, ok = view.forward(xy[:, 0], xy[:, 1])
        xs, ys = np.asarray(xs)[ok], np.asarray(ys)[ok]
    else:
        c = geom.centroid
        x, y, _ = view.forward(c.x, c.y)
        xs, ys = np.array([float(x)]), np.array([float(y)])
    m = 30   # まわりの余白（印の輪や塗りの縁が隠れないように）
    lo, hi_x, hi_y = INSET_PAD, view.w - INSET - INSET_PAD, view.h - INSET - INSET_PAD
    best = None
    for x0, y0 in ((lo, hi_y), (hi_x, hi_y), (lo, lo), (hi_x, lo)):
        n = int(((xs > x0 - m) & (xs < x0 + INSET + m) & (ys > y0 - m) & (ys < y0 + INSET + m)).sum())
        if best is None or n < best[0]:
            best = (n, (x0, y0))
        if n == 0:
            break
    return best[1]


def _labels(img, view, names_ja, placed=None, corner=None):
    """国名（視野に入る国の、広いものから。重なるものは省く）。"""
    d = ImageDraw.Draw(img)
    size = 15 if view.whole else 18
    font = ImageFont.truetype(maps.jp_font().get_file(), size)
    world = maps.world()
    global _areas
    if _areas is None:   # 国の広さ（緯度で補正した、およその値）。広い国から名前を置く
        _areas = [shapely.area(g) * np.cos(np.radians(g.representative_point().y)) for g in world.geometry]
    rows = sorted(zip(_areas, world[maps.CODE_COL], world.geometry), key=lambda t: -t[0])
    placed = list(placed or [])
    for area, code, g in rows:
        text = names_ja.get(str(code).lower()) or names_ja.get(code)
        if not text or len(placed) >= (22 if view.whole else 16) or (view.whole and area < 12):
            continue
        p = g.representative_point()
        x, y, ok = view.forward(p.x, p.y)
        if view.whole and np.hypot(x - view.w / 2, y - view.h / 2) > view.scale * 0.88:   # 地球の縁は読めない
            continue
        x, y = float(x), float(y)
        tw = d.textlength(text, font=font)
        if not ok or not (tw / 2 + 6 < x < view.w - tw / 2 - 6 and 14 < y < view.h - 14):
            continue
        if _in_corner(corner, x, y, tw, size):   # 隅の小さい地球に重なる
            continue
        if any(abs(x - px) < (tw + pw) / 2 + 8 and abs(y - py) < size + 6 for px, py, pw in placed):
            continue
        d.text((x, y), text, font=font, fill=(255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(20, 24, 30))
        placed.append((x, y, tw))


def _labels_jp(img, view, prefs, size=17, corner=None):
    """県名（視野に入る県。画面の中心に近いものから。重なるものは省く）。アメリカの州名・中国の省名なども、これで書く。置いた場所を返す。"""
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(maps.jp_font().get_file(), size)
    rows = []
    for name, g in prefs:
        p = g.representative_point()
        x, y, ok = view.forward(p.x, p.y)
        if ok:
            rows.append((np.hypot(float(x) - view.w / 2, float(y) - view.h / 2), float(x), float(y), name))
    placed = []
    for _, x, y, text in sorted(rows):
        tw = d.textlength(text, font=font)
        if not (tw / 2 + 6 < x < view.w - tw / 2 - 6 and 14 < y < view.h - 14) or _in_corner(corner, x, y, tw, size):
            continue
        if any(abs(x - px) < (tw + pw) / 2 + 8 and abs(y - py) < size + 6 for px, py, pw in placed):
            continue
        d.text((x, y), text, font=font, fill=(255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(20, 24, 30))
        placed.append((x, y, tw))
    return placed


def _inset(img, lon0, lat0, corner, size=INSET):
    """隅（corner は左上の画素の位置）に、地球全体の中での場所を示す小さい地球を置く。"""
    v = View(lon0, lat0, 90.0, w=size, h=size)
    rgb, _, _, on = base(v)
    small = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).convert("RGBA")
    alpha = Image.new("L", (size * 4, size * 4), 0)
    r = v.scale * 4
    ImageDraw.Draw(alpha).ellipse([size * 2 - r, size * 2 - r, size * 2 + r, size * 2 + r], fill=255)
    small.putalpha(alpha.resize((size, size), Image.Resampling.LANCZOS))
    d = ImageDraw.Draw(small)
    c = size / 2
    d.ellipse([c - 12, c - 12, c + 12, c + 12], outline=(255, 255, 255, 255), width=5)
    d.ellipse([c - 12, c - 12, c + 12, c + 12], outline=RED + (255,), width=3)
    x, y = corner
    ring = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(ring).ellipse([c - v.scale - 1, c - v.scale - 1, c + v.scale + 1, c + v.scale + 1],
                                 outline=(255, 255, 255, 200), width=2)
    img.paste(small, (x, y), small)
    img.paste(ring, (x, y), ring)
