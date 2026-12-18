"""自然地理の位置図を描く。1つの地物につき、問いの面（文字なし）と答えの面（国名あり）の2枚。

地物は赤で示す（面は半透明に塗って縁取り、川は太い線、山や海峡のような1点は印）。
視野は地物の外接する四角に余白を足したもの。大陸や大洋のように広いものは世界全体の図にする。
経度180度をまたぐもの（太平洋、ベーリング海、ポリネシアなど）は、東経側に寄せてつなげて描く。
"""
import geopandas as gpd
from PIL import Image
import matplotlib.patheffects as pe
from shapely.affinity import translate
from shapely.geometry import box
from shapely.ops import transform

from ankigen import maps

WORLD_H = 2.5            # 世界全体の図の高さ（横5に対して。経度360度:緯度180度）
GLOBAL_DEG = 150         # 外接する四角がこれより広ければ世界全体の図にする
_world3 = None


def world3():
    """国境データを経度方向に3つ並べたもの（どの経度で切っても欠けない）。"""
    global _world3
    if _world3 is None:
        w = maps.world()[[maps.CODE_COL, "geometry"]]
        _world3 = gpd.GeoDataFrame(
            {maps.CODE_COL: list(w[maps.CODE_COL]) * 3},
            geometry=[g for dx in (-360, 0, 360) for g in w.geometry.translate(xoff=dx)], crs=None)
    return _world3


def _east(geom):
    """西経側を +360 して、東経側につなげる。"""
    return transform(lambda x, y, z=None: (x + 360 if x < 0 else x, y), geom)


def place(geom):
    """(描く形, 世界全体の図にするか) を返す。180度をまたぐ形はつなげる。"""
    x0, y0, x1, y1 = geom.bounds
    if x1 - x0 > 180:
        e = _east(geom)
        ex0, _, ex1, _ = e.bounds
        if ex1 - ex0 < x1 - x0 - 1:
            if "Polygon" in e.geom_type:
                e = e.buffer(0.02)   # 180度の線で分かれていた形をつなぐ
            geom, (x0, y0, x1, y1) = e, e.bounds
    return geom, (x1 - x0 > GLOBAL_DEG or y1 - y0 > 100)


def _layer_in(name, view, x0, x1):
    """層の形のうち視野に入るもの（視野が ±180 度の外に出ていれば、ずらした写しも）。"""
    g = maps.layer(name)
    out = []
    for dx in (-360, 0, 360):
        if x1 < -180 + dx or x0 > 180 + dx:
            continue
        v = translate(view, xoff=-dx)
        hit = g[g.geometry.intersects(v)]
        out.append(hit.assign(geometry=hit.geometry.translate(xoff=dx)) if dx else hit)
    import pandas as pd
    return pd.concat(out) if out else g.iloc[:0]


def draw(geom, shape, kind, out_quiz, out_answer, names_ja):
    geom, whole = place(geom)
    bx0, by0, bx1, by1 = geom.bounds
    cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
    if whole:
        extent, height = (cx - 180, cx + 180, -90, 90), WORLD_H
    else:
        min_w = 26 if shape != "point" else 34
        # まわりの陸地が少ししか映らない（大洋の中の島など）なら、場所が分かるまで視野を広げる
        while True:
            extent, height = maps._widen(*maps._padded(geom.bounds, 1.0), min_width=min_w), maps.FIG_H
            v = box(extent[0], extent[2], extent[1], extent[3])
            near = world3()
            near = near[near.geometry.intersects(v)]
            seen = sum(g.intersection(v).area for g in near.geometry)
            if seen > v.area * 0.10 or min_w >= 90:
                break
            min_w *= 1.5
    for out_path, names in ((out_quiz, False), (out_answer, True)):
        fig, ax, ext = maps._figure(*extent, height=height)
        x0, x1, y0, y1 = ext
        view = box(x0, y0, x1, y1)
        land = world3()
        land = land[land.geometry.intersects(view)]
        land.plot(ax=ax, facecolor=maps.LAND, edgecolor=maps.BORDER, linewidth=0.4, aspect=None)
        width = x1 - x0
        lakes = _layer_in("ne_50m_lakes", view, x0, x1)
        lakes = lakes[lakes.geometry.area > (width * (y1 - y0)) * 0.00015]
        if not lakes.empty:
            lakes.plot(ax=ax, facecolor=maps.SEA, edgecolor=maps.RIVER, linewidth=0.3, aspect=None, zorder=2)
        rivers = _layer_in("ne_50m_rivers_lake_centerlines", view, x0, x1)
        rivers = rivers[rivers["scalerank"] <= (3 if width > 120 else 5 if width > 50 else 7)]
        if not rivers.empty:
            rivers.plot(ax=ax, color=maps.RIVER, linewidth=0.6, aspect=None, zorder=2.1)

        rep = geom.representative_point() if shape == "poly" else geom.centroid
        if shape == "poly":
            gpd.GeoSeries([geom]).plot(ax=ax, facecolor=maps.TARGET, edgecolor=maps.TARGET_EDGE, alpha=0.62,
                                       linewidth=0.9, aspect=None, zorder=3)
            if (bx1 - bx0) < width * 0.03 and (by1 - by0) < (y1 - y0) * 0.03:
                # 塗っても見えない小さな島などは輪で囲む
                ax.plot(cx, cy, marker="o", markersize=16, markerfacecolor="none",
                        markeredgecolor=maps.TARGET, markeredgewidth=1.6, zorder=5)
        elif shape == "line":
            s = gpd.GeoSeries([geom])
            s.plot(ax=ax, color="#ffffff", linewidth=4.0, aspect=None, zorder=3)
            s.plot(ax=ax, color=maps.TARGET, linewidth=2.2, aspect=None, zorder=3.1)
        else:
            if kind == "山・低地点":
                ax.plot(geom.x, geom.y, marker="^", markersize=10, markerfacecolor=maps.TARGET,
                        markeredgecolor="#fff", markeredgewidth=1.0, zorder=5)
            else:
                ax.plot(geom.x, geom.y, marker="o", markersize=18, markerfacecolor="none",
                        markeredgecolor=maps.TARGET, markeredgewidth=2.0, zorder=5)
                ax.plot(geom.x, geom.y, marker="o", markersize=3.5, markerfacecolor=maps.TARGET,
                        markeredgecolor="none", zorder=5)
        inset = None if whole else maps._inset_rect(rep.x, rep.y, ext)
        if names:
            maps.LABEL_MAX, keep = (30 if whole else 16), maps.LABEL_MAX
            labels = maps._labels(land, set(), names_ja, ext)
            if whole:
                labels = labels[:30]
            font = maps.jp_font()
            a, b = ax.get_xlim(), ax.get_ylim()
            mx, my = (a[1] - a[0]) * 0.07, (b[1] - b[0]) * 0.05
            n = 0
            for _, text, pt in labels:
                if n >= maps.LABEL_MAX or not (a[0] + mx < pt.x < a[1] - mx and b[0] + my < pt.y < b[1] - my):
                    continue
                fx, fy = (pt.x - a[0]) / (a[1] - a[0]), (pt.y - b[0]) / (b[1] - b[0])
                if inset and inset[0] - 0.05 < fx < inset[0] + inset[2] + 0.05 \
                        and inset[1] - 0.03 < fy < inset[1] + inset[3] + 0.03:
                    continue
                ax.text(pt.x, pt.y, text, fontproperties=font, fontsize=6.5 if whole else 8.5, color="#333",
                        ha="center", va="center", zorder=6,
                        path_effects=[pe.withStroke(linewidth=2.2, foreground="#fff")])
                n += 1
            maps.LABEL_MAX = keep
        if inset:
            maps._inset_world(fig, inset, rep.x, rep.y)
        maps._save(fig, out_path)
        # 色数を減らして軽くする（平らな色の地図なので見た目はほぼ変わらない）
        Image.open(out_path).convert("RGB").quantize(colors=96, dither=Image.Dither.NONE).save(out_path, optimize=True)
