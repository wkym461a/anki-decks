"""星図のデータ（星・星座線・星座の境界）を読み、星座ごとの星図を描く。

データは d3-celestial（Olaf Frohn、BSD 3-Clause）の data/ にある GeoJSON。初回に cache/constellations/ へ取ってくる。
座標は「経度 = 赤経（度。-180〜180）」「緯度 = 赤緯（度）」。

星図は、星座の中心で接する平面への投影（平射図法）で描く。空を内側から見た向き（東が左）にする。
- 問いの面: 星と星座線だけ（名前は出さない）。
- 答えの面: 同じ図に、星の名前を添える。
"""
import json
import math
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent.parent
CACHE = ROOT / "cache" / "constellations"
BASE = "https://raw.githubusercontent.com/ofrohn/d3-celestial/master/data/"
FILES = ["constellations.json", "constellations.lines.json", "constellations.bounds.json",
         "stars.6.json", "starnames.json"]
CREDIT = "星の位置・星座線・境界: d3-celestial（Olaf Frohn, BSD 3-Clause）"
UA = "anki-deck-builder/0.1 (study deck generator)"

W = H = 640
SS = 2                    # この倍率で描いてから縮める
BG = (10, 14, 30)
INSIDE = (22, 32, 62)     # その星座の境界の中
LINE = (120, 190, 255)
OTHER_LINE = (70, 80, 105)
BOUND = (220, 190, 110)
LIMIT_MAG = 5.5           # これより暗い星は描かない


def load(name):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / name
    if not f.exists():
        req = urllib.request.Request(BASE + name, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=120) as r:
            f.write_bytes(r.read())
    return json.loads(f.read_text(encoding="utf-8"))


class Sky:
    def __init__(self):
        self.info = {}      # 略符 → properties（へび座は2つに分かれているので、最初のもの）
        for f in load("constellations.json")["features"]:
            self.info.setdefault(f["id"], f["properties"])
        self.lines = {}     # 略符 → [[(lon, lat), ...], ...]
        for f in load("constellations.lines.json")["features"]:
            self.lines.setdefault(f["id"], []).extend(f["geometry"]["coordinates"])
        self.bounds = {}    # 略符 → [[(lon, lat), ...], ...]（へび座は2つの輪）
        for f in load("constellations.bounds.json")["features"]:
            g = f["geometry"]
            rings = [g["coordinates"][0]] if g["type"] == "Polygon" else [p[0] for p in g["coordinates"]]
            self.bounds.setdefault(f["id"], []).extend(rings)
        self.stars = [(s["id"], s["geometry"]["coordinates"], s["properties"]["mag"], s["properties"].get("bv"))
                      for s in load("stars.6.json")["features"]]
        self.names = load("starnames.json")   # HIP 番号（文字列）→ 名前と、属する星座（c）

    def star_list(self, abbr):
        """その星座の、名前や記号のある星。[(等級, 日本語名, 英語名, バイエル符号など, HIP)]（明るい順）"""
        mags = {sid: m for sid, _, m, _ in self.stars}
        out = []
        for hip, v in self.names.items():
            if v.get("c") == abbr and int(hip) in mags:
                out.append((mags[int(hip)], v.get("ja", ""), v.get("name", ""), v.get("desig", ""), int(hip)))
        return sorted(out)


def _proj(lon0, lat0):
    """中心 (lon0, lat0) の平射図法。空を内側から見るので、東（赤経が大きい側）を左にする。"""
    l0, p0 = math.radians(lon0), math.radians(lat0)

    def f(lon, lat):
        l, p = math.radians(lon), math.radians(lat)
        c = math.sin(p0) * math.sin(p) + math.cos(p0) * math.cos(p) * math.cos(l - l0)
        if c < -0.5:
            return None
        k = 2 / (1 + c)
        x = k * math.cos(p) * math.sin(l - l0)
        y = k * (math.cos(p0) * math.sin(p) - math.sin(p0) * math.cos(p) * math.cos(l - l0))
        return -x, y
    return f


def _star_color(bv):
    try:
        bv = float(bv)
    except (TypeError, ValueError):
        return (255, 255, 255)
    if bv < 0:
        return (200, 220, 255)
    if bv < 0.5:
        return (240, 245, 255)
    if bv < 1.0:
        return (255, 245, 220)
    if bv < 1.4:
        return (255, 220, 170)
    return (255, 190, 140)


def _font(size):
    path = ROOT / "assets" / "fonts" / "NotoSansCJK-Regular.ttc"
    return ImageFont.truetype(str(path), size) if path.exists() else ImageFont.load_default()


def draw(sky, abbr, path, labels=()):
    """星座 abbr の星図を path に描く。labels は [(HIP, 表示名)]（答えの面に添える星の名前）。"""
    lon0, lat0 = sky.info[abbr]["display"][:2]
    f = _proj(lon0, lat0)
    pts = [f(lon, lat) for ring in sky.bounds[abbr] for lon, lat in ring]
    pts = [p for p in pts if p]
    half = max(max(abs(x) for x, _ in pts), max(abs(y) for _, y in pts)) * 1.12
    scale = (W * SS / 2) / half

    def xy(lon, lat):
        p = f(lon, lat)
        if p is None:
            return None
        return (W * SS / 2 + p[0] * scale, H * SS / 2 - p[1] * scale)

    def dense(ring):
        """境界の辺は赤経・赤緯に沿う線なので、細かく分けてから投影する（直線で結ぶと曲がり方がずれる）。"""
        out = []
        for (a, b), (c, d) in zip(ring, ring[1:] + ring[:1]):
            if c - a > 180:
                c -= 360
            elif a - c > 180:
                c += 360
            n = max(1, int(max(abs(c - a), abs(d - b)) / 0.5))
            out += [(a + (c - a) * i / n, b + (d - b) * i / n) for i in range(n)]
        return out

    img = Image.new("RGB", (W * SS, H * SS), BG)
    d = ImageDraw.Draw(img)
    for ring in sky.bounds[abbr]:
        poly = [xy(*p) for p in dense(ring)]
        if all(poly):
            d.polygon(poly, fill=INSIDE)
    for other, segs in sky.lines.items():
        if other == abbr:
            continue
        for seg in segs:
            ps = [xy(*p) for p in seg]
            if all(ps):
                d.line(ps, fill=OTHER_LINE, width=1 * SS)
    for ring in sky.bounds[abbr]:
        poly = [xy(*p) for p in dense(ring)]
        if all(poly):
            poly.append(poly[0])
            for i, (a, b) in enumerate(zip(poly, poly[1:])):   # 点線
                if i % 4 < 2:
                    d.line([a, b], fill=BOUND, width=1 * SS)
    for seg in sky.lines.get(abbr, []):
        ps = [xy(*p) for p in seg]
        if all(ps):
            d.line(ps, fill=LINE, width=2 * SS)
    where = {}
    limit = LIMIT_MAG if half < 0.35 else 5.0 if half < 0.6 else 4.5   # 広い星座は暗い星を省く（混みすぎないように）
    for sid, (lon, lat), mag, bv in sky.stars:
        if mag > limit:
            continue
        p = xy(lon, lat)
        if not p or not (-20 <= p[0] <= W * SS + 20 and -20 <= p[1] <= H * SS + 20):
            continue
        where[sid] = p
        r = max(1.0, (limit + 0.8 - mag) * 1.25) * SS
        d.ellipse([p[0] - r - SS, p[1] - r - SS, p[0] + r + SS, p[1] + r + SS], fill=BG)
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=_star_color(bv))
    if labels:
        font = _font(19 * SS)
        for hip, text in labels:
            if hip not in where:
                continue
            x, y = where[hip]
            tx, ty = x + 9 * SS, y - 9 * SS
            box = d.textbbox((tx, ty), text, font=font)
            if box[2] > W * SS - 4:
                tx = x - 9 * SS - (box[2] - box[0])
            d.text((tx, ty), text, font=font, fill=(255, 235, 170), stroke_width=3 * SS, stroke_fill=BG)
    img.resize((W, H), Image.Resampling.LANCZOS).save(path, optimize=True)
