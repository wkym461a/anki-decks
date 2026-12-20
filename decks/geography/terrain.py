"""日本の地物の形を、標高と海岸線から作る（sync.py が使う）。

標高は Mapzen の Terrain Tiles（AWS のオープンデータ。terrarium 形式、ズーム7＝1画素が約1km）。初回に cache/geography_dem/ へ取ってくる。
海岸線は、市区町村デッキが取ってくる国土数値情報の行政区域（都道府県ごと）をまとめたもの。

    plain(lon, lat, r)     平野: 中心から続く、低くて平らな所（半径 r 度の2倍まで）
    basin(lon, lat, r)     盆地: 中心から続く、中心とあまり高さの変わらない所
    plateau(lon, lat, r)   台地・高原: 中心から続く、中心と高さの近い所
    highland(shape)        山地: 帯（や円）を少し広げた中の、高い所
    land_in(shape)         半島など: 形の中の陸地
    islands_in(shape)      諸島: 形の中の島（北海道・本州・四国・九州を除く）
    sea_in(shape)          湾・灘など: 形の中の海
    island(lon, lat)       その位置の島
"""
import io
import math
import urllib.request
from pathlib import Path

import numpy as np
import shapely
from PIL import Image
from shapely.geometry import Point, box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent.parent
CACHE = ROOT / "cache" / "geography_dem"
URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
Z = 7
STEP = 0.01   # 形を作るときの格子（度）
_tiles = {}
_land = None


def _tile(x, y):
    if (x, y) not in _tiles:
        CACHE.mkdir(parents=True, exist_ok=True)
        path = CACHE / f"{Z}_{x}_{y}.png"
        if not path.exists():
            req = urllib.request.Request(URL.format(z=Z, x=x, y=y), headers={"User-Agent": "anki-deck-builder/0.1"})
            with urllib.request.urlopen(req, timeout=120) as res:
                path.write_bytes(res.read())
        a = np.asarray(Image.open(io.BytesIO(path.read_bytes())).convert("RGB"), dtype=np.float64)
        _tiles[(x, y)] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    return _tiles[(x, y)]


def elevation(lon, lat):
    """経度・緯度の配列の場所の標高（m。いちばん近い画素）。"""
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    n = 2 ** Z
    fx = (lon + 180) / 360 * n
    fy = (1 - np.arcsinh(np.tan(np.radians(lat))) / math.pi) / 2 * n
    tx, ty = np.floor(fx).astype(int), np.floor(fy).astype(int)
    px = np.clip(((fx - tx) * 256).astype(int), 0, 255)
    py = np.clip(((fy - ty) * 256).astype(int), 0, 255)
    out = np.zeros(lon.shape)
    for x, y in set(zip(tx.ravel().tolist(), ty.ravel().tolist())):
        m = (tx == x) & (ty == y)
        out[m] = _tile(x, y)[py[m], px[m]]
    return out


def land():
    """日本の陸地（都道府県をまとめたもの）。"""
    global _land
    if _land is None:
        import geopandas as gpd
        g = gpd.read_file(ROOT / "cache" / "municipalities" / "prefectures.json")
        _land = unary_union([geom.simplify(0.002).buffer(0) for geom in g.geometry])
    return _land


def _grid(x0, y0, x1, y1):
    xs = np.arange(x0, x1 + STEP, STEP)
    ys = np.arange(y0, y1 + STEP, STEP)
    gx, gy = np.meshgrid(xs, ys)
    return xs, ys, gx, gy


def _polygon(mask, xs, ys):
    """格子の真の所を面にする（横の並びごとの四角を合わせて、角を落とす）。"""
    boxes = []
    h = STEP / 2
    for j in range(mask.shape[0]):
        row = mask[j]
        i = 0
        while i < len(row):
            if row[i]:
                k = i
                while k + 1 < len(row) and row[k + 1]:
                    k += 1
                boxes.append(box(xs[i] - h, ys[j] - h, xs[k] + h, ys[j] + h))
                i = k + 1
            else:
                i += 1
    if not boxes:
        return None
    g = unary_union(boxes).buffer(STEP * 1.2).buffer(-STEP * 1.2).simplify(STEP * 0.6)
    return g if not g.is_empty else None


def _connected(mask, j0, i0):
    """(j0, i0) からつながっている所だけ。中心が偽なら、いちばん近い真の所から。"""
    if not mask.any():
        return mask
    if not mask[j0, i0]:
        jj, ii = np.nonzero(mask)
        k = np.argmin((jj - j0) ** 2 + (ii - i0) ** 2)
        j0, i0 = jj[k], ii[k]
    out = np.zeros_like(mask)
    stack = [(j0, i0)]
    out[j0, i0] = True
    H, W = mask.shape
    while stack:
        j, i = stack.pop()
        for dj, di in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            a, b = j + dj, i + di
            if 0 <= a < H and 0 <= b < W and mask[a, b] and not out[a, b]:
                out[a, b] = True
                stack.append((a, b))
    return out


def _smooth(a, n=2):
    """まわり (2n+1)² の平均。"""
    p = np.pad(a, n, mode="edge")
    out = np.zeros_like(a)
    for dj in range(2 * n + 1):
        for di in range(2 * n + 1):
            out += p[dj:dj + a.shape[0], di:di + a.shape[1]]
    return out / (2 * n + 1) ** 2


def _around(lon, lat, r, k):
    kx = k / max(0.3, math.cos(math.radians(lat)))
    xs, ys, gx, gy = _grid(lon - r * kx, lat - r * k, lon + r * kx, lat + r * k)
    e = elevation(gx, gy)
    inside = ((gx - lon) * math.cos(math.radians(lat))) ** 2 + (gy - lat) ** 2 <= (r * k) ** 2
    on_land = shapely.contains_xy(land(), gx, gy)
    j0, i0 = int(np.argmin(np.abs(ys - lat))), int(np.argmin(np.abs(xs - lon)))
    return xs, ys, e, inside & on_land, j0, i0


def _relief(e):
    """まわり約5kmの中の、高い所と低い所の差（起伏）。"""
    n = 2
    p = np.pad(e, n, mode="edge")
    hi, lo = e.copy(), e.copy()
    for dj in range(2 * n + 1):
        for di in range(2 * n + 1):
            w = p[dj:dj + e.shape[0], di:di + e.shape[1]]
            hi, lo = np.maximum(hi, w), np.minimum(lo, w)
    return hi - lo


def plain(lon, lat, r, rise=80, relief=90):
    xs, ys, e, ok, j0, i0 = _around(lon, lat, r, 2.0)
    base = np.median(e[max(0, j0 - 3):j0 + 4, max(0, i0 - 3):i0 + 4])
    mask = ok & (e < max(base, 0) + rise) & (_relief(e) < relief)
    return _polygon(_connected(mask, j0, i0), xs, ys)


def basin(lon, lat, r, rise=130, relief=160):
    xs, ys, e, ok, j0, i0 = _around(lon, lat, r, 1.8)
    base = np.median(e[max(0, j0 - 3):j0 + 4, max(0, i0 - 3):i0 + 4])
    rel = _relief(e)
    for k in (1.0, 1.5, 2.2):   # 狭い盆地は、ゆるめた条件でもう一度
        mask = _connected(ok & (e < base + rise * k) & (rel < relief * k), j0, i0)
        if mask.sum() >= 40:
            break
    return _polygon(mask, xs, ys)


def plateau(lon, lat, r):
    """台地・高原: 中心から続く、中心と高さの近い所（まわりの低地や、ずっと高い山は入れない）。"""
    xs, ys, e, ok, j0, i0 = _around(lon, lat, r, 1.6)
    base = np.median(e[max(0, j0 - 3):j0 + 4, max(0, i0 - 3):i0 + 4])
    lo, hi = max(base * 0.55, base - 350), min(base * 1.6 + 20, base + 350)
    mask = ok & (e > lo) & (e < hi)
    return _polygon(_connected(mask, j0, i0), xs, ys)


def highland(shape, grow=0.08, q=0.45):
    """形を少し広げた中の、高い所（中の標高の下から q の割合より高い所。なめらかにした標高で）。"""
    big = shape.buffer(grow)
    x0, y0, x1, y1 = big.bounds
    xs, ys, gx, gy = _grid(x0, y0, x1, y1)
    e = _smooth(elevation(gx, gy), 2)
    ok = shapely.contains_xy(big, gx, gy) & shapely.contains_xy(land(), gx, gy)
    if ok.sum() < 20:
        return None
    mask = ok & (e > np.quantile(e[ok], q))
    g = _polygon(mask, xs, ys)
    if g is None:
        return None
    parts = [p for p in getattr(g, "geoms", [g]) if p.area > 0.15 * max(q_.area for q_ in getattr(g, "geoms", [g]))]
    return unary_union(parts)


def land_in(shape, pad=0.0):
    g = land().intersection(shape)
    if pad:
        g = g.buffer(pad)
    return g if not g.is_empty else None


def islands_in(shape, pad=0.0):
    """形の中の島（北海道・本州・四国・九州は入れない）。"""
    parts = [p for p in getattr(land(), "geoms", [land()]) if p.area < 0.6 and p.intersects(shape)]
    if not parts:
        return None
    g = unary_union(parts).intersection(shape)
    if pad:
        g = g.buffer(pad)
    return g if not g.is_empty else None


def sea_in(shape):
    g = shape.difference(land().buffer(0.004))
    parts = [p for p in getattr(g, "geoms", [g]) if not p.is_empty]
    if not parts:
        return None
    top = max(p.area for p in parts)
    return unary_union([p for p in parts if p.area > 0.05 * top])


def island(lon, lat):
    pt = Point(lon, lat)
    parts = [p for p in getattr(land(), "geoms", [land()]) if p.area < 1.5]
    best = min(parts, key=lambda p: p.distance(pt))
    return best if best.distance(pt) < 0.05 else None
