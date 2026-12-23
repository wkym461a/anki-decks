"""日本の鉄道デッキの地図（地形の地図に鉄道を描く）。

- 路線の図: 問いの路線を赤い太線（白い縁取り）で描き、全駅を描き、起点・終点を大きめの四角で描く。
  ほかの路線は会社の色（白に少し寄せた色）で描く（描き方は市区町村デッキの地図と同じ: ankigen/jpterrain.py）。
  答えの図には、起点・終点の駅名と、その路線の主要駅の駅名を添える。
- 駅の印は、主要駅が少し大きめの四角、それ以外の駅が少し小さめの丸（2026-12-23 に利用者の指示）。
- 主要駅の図: 問いの駅の四角を赤く塗って太い枠で囲み、まわりの駅も描く。答えの図には駅名を添える。
  図の広さは、まわりに主要駅が NEIGHBORS 個以上映るまで VIEW_LADDER の順に引いて決める。
- どちらの図も、狭い図には隅に日本の全体の小さな図を添え、映している範囲を赤い枠で示す。
- 問いの図には、路線名・駅名を出さない。都道府県名は出すが、答えに含まれるもの（駅の都道府県、
  路線名に含まれる県名）は出さない。
"""
import math
from pathlib import Path

import geopandas as gpd
import matplotlib
import pandas as pd
from shapely.geometry import Point, box
from shapely.ops import unary_union

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from ankigen import jpmaps, jpterrain, maps  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
GEO = ROOT / "cache" / "japan_railways" / "geo.pkl"

# ほかの路線の描き方。市区町村デッキより会社の色を残し、太めにする（鉄道が主役の地図のため）
jpterrain.RAIL_MUTE = 0.35
jpterrain.RAIL_WIDTH = 0.8
jpterrain.RAIL_Z = 4.0

RED = maps.TARGET
LINE_MIN = (0.3, 0.22)      # 路線の図の最小の広さ（経度, 緯度）。短い路線も、まわりの路線との位置関係が分かるように
LINE_PAD = 0.12             # 路線の図の余白（路線の大きさに対する割合）
VIEW_LADDER = (0.12, 0.2, 0.35, 0.6, 1.0, 1.6, 2.5)   # 主要駅の図の横幅（度）
NEIGHBORS = 5
LOCATOR_UNDER = 4.0         # 横幅（度）がこれより狭い図に、日本の全体の小さな図を添える
LOCATOR_W = 0.24            # その図の幅（図の幅に対する割合）
JAPAN = (127.5, 146.0, 26.0, 45.6)
RING_PX = 13
CLOSE_PX = 22               # 主要駅の図で、問いの駅の印からこれより近い主要駅（印が重なって見えない）は、隅の拡大図に描く
CLOSE_W = 0.3               # 拡大図の幅（図の幅に対する割合）

_cache = {}


def geo():
    if "geo" not in _cache:
        g = pd.read_pickle(GEO)
        code = {"新幹線": "1", "JR在来線": "2", "地下鉄": "3"}
        rows = []
        for lid, geom in g["lines"].items():
            op, n02 = g["n02"][lid]
            rows.append({"lid": lid, "op": op, "kind": code.get(g["kind"][lid], "4"),
                         "line": jpterrain.re.sub(r"^\d+号線", "", n02[0]), "geometry": geom})
        g["rails"] = gpd.GeoDataFrame(rows, crs="EPSG:4326")
        _cache["geo"] = g
    return _cache["geo"]


def _base():
    if "base" not in _cache:
        pg = jpmaps.prefectures()
        w = maps.world()
        abroad = w[w[maps.CODE_COL].str.lower() != "jp"]
        _cache["base"] = (pg, list(abroad.geometry) + list(pg.geometry))
        jp = unary_union(list(pg.geometry)).simplify(0.03)
        _cache["japan"] = jp
    return _cache["base"]


def _figure(extent):
    """地形と都道府県の境と鉄道を描いた図。(fig, ax, extent)。"""
    pg, land_geoms = _base()
    fig, ax, extent = maps._figure(*extent)
    vb = box(extent[0], extent[2], extent[1], extent[3])
    land = unary_union([g.intersection(vb) for g in land_geoms if g is not None and g.intersects(vb)])
    img = jpterrain.relief(extent, land, size=(int(maps.FIG_W * maps.DPI), int(maps.FIG_H * maps.DPI)),
                           shade_strength=0.7)
    ax.imshow(img, extent=extent, aspect=ax.get_aspect(), interpolation="bilinear", zorder=0.5)
    ax.set_xlim(extent[0], extent[1])
    ax.set_ylim(extent[2], extent[3])
    edges = gpd.GeoSeries([g.boundary for g in pg.geometry if g.intersects(vb)], crs="EPSG:4326")
    edges.plot(ax=ax, color="white", linewidth=1.8, alpha=0.8, aspect=None, zorder=1)
    edges.plot(ax=ax, color=maps.T_INK, linewidth=0.7, aspect=None, zorder=1.1)
    rails = geo()["rails"]
    jpterrain._draw_rails(ax, rails[rails.intersects(vb)])
    return fig, ax, extent


def _corner(ax, extent, focus, pts=(), w=LOCATOR_W, h=None, taken=None):
    """隅の小窓（日本の全体の小さな図など）を置く隅（図に対する割合の (左, 下, 幅, 高さ)）。
    focus（地図の座標の形）に重ならず、pts（[(経度, 緯度)]。主要駅）をなるべく隠さない隅。taken の隅は使わない。"""
    x0, x1, y0, y1 = JAPAN
    stretch = maps._lat_stretch(y0, y1)
    fw, fh = maps.FIG_W, maps.FIG_H
    if h is None:
        h = w * fw / fh * (y1 - y0) * stretch / (x1 - x0)
    m = 0.012
    best = None
    for l, b in ((1 - w - m, m), (m, 1 - h - m), (1 - w - m, 1 - h - m), (m, m)):
        if taken and not (l + w < taken[0] or taken[0] + taken[2] < l or b + h < taken[1] or taken[1] + taken[3] < b):
            continue
        (ax0, ay0) = ax.transData.inverted().transform(ax.transAxes.transform((l, b)))
        (ax1, ay1) = ax.transData.inverted().transform(ax.transAxes.transform((l + w, b + h)))
        r = box(ax0, ay0, ax1, ay1)
        hit = focus.intersection(r).length if focus.geom_type not in ("Point", "Polygon", "MultiPolygon") \
            else float(focus.intersects(r)) * 1000
        hit += sum(1 for x, y in pts if r.buffer((ax1 - ax0) * 0.03).contains(Point(x, y)))
        if best is None or hit < best[0]:
            best = (hit, (l, b, w, h))
    return best[1]


def _closeup(fig, rect, lon, lat, near, minor):
    """隅の拡大図。問いの駅のすぐ近くの主要駅（near。[(駅名, 経度, 緯度)]）を、重ならない縮尺で描く。
    名前を描き足す関数を返す（答えの図だけに名前を出す）。2026-12-23 に利用者の指示（名鉄名古屋・近鉄名古屋など）。"""
    xs = [lon] + [x for _, x, _ in near]
    ys = [lat] + [y for _, _, y in near]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    rw, rh = rect[2] * maps.FIG_W * maps.DPI, rect[3] * maps.FIG_H * maps.DPI
    stretch = maps._lat_stretch(cy, cy)
    span = max(max(xs) - min(xs), (max(ys) - min(ys)) * stretch * rw / rh)
    W = max(0.006, span * 2.6)
    H = W / stretch * rh / rw
    ext = (cx - W / 2, cx + W / 2, cy - H / 2, cy + H / 2)
    ax = fig.add_axes(list(rect))
    pg, land_geoms = _base()
    vb = box(ext[0], ext[2], ext[1], ext[3])
    land = unary_union([g.intersection(vb) for g in land_geoms if g is not None and g.intersects(vb)])
    img = jpterrain.relief(ext, land, size=(int(rw), int(rh)), shade_strength=0.7)
    ax.imshow(img, extent=ext, aspect="auto", interpolation="bilinear", zorder=0.5)
    rails = geo()["rails"]
    jpterrain._draw_rails(ax, rails[rails.intersects(vb)])
    ax.set_xlim(ext[0], ext[1])
    ax.set_ylim(ext[2], ext[3])
    ax.set_aspect("auto")
    for x, y in minor:
        if ext[0] < x < ext[1] and ext[2] < y < ext[3]:
            _dot(ax, x, y, size=MINOR_MARK[1], z=7.9, marker=MINOR_MARK[0])
    for _, x, y in near:
        _dot(ax, x, y, size=MAJOR_MARK[1] + 1, marker=MAJOR_MARK[0])
    ax.plot(lon, lat, marker=MAJOR_MARK[0], markersize=11, markerfacecolor="none", markeredgecolor="white",
            markeredgewidth=4.4, zorder=9)
    ax.plot(lon, lat, marker=MAJOR_MARK[0], markersize=11, markerfacecolor=RED, markeredgecolor=maps.T_INK,
            markeredgewidth=2.2, zorder=9.1)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_xlabel("")
    ax.set_ylabel("")
    for sp in ax.spines.values():
        sp.set_edgecolor("#555")
        sp.set_linewidth(1.0)
    lab = maps._Labeler(fig, ax)
    bb = ax.get_window_extent()
    lab.limit = (bb.x0 + 3, bb.y0 + 3, bb.x1 - 3, bb.y1 - 3)
    lab.block(lon, lat, RING_PX + 3)
    for _, x, y in near:
        lab.block(x, y, 6)
    lab.put(ext[0], ext[3], "拡大図", 7, "#333", ha="left", va="top", dx=5, dy=-4)

    def names():
        for n, x, y in near:
            for gap in (5, 12):
                if lab.put_beside(x, y, n, 7.5, "#222", gap=gap):
                    break
    return names


def _locator(fig, rect, extent):
    _base()
    x0, x1, y0, y1 = JAPAN
    ax = fig.add_axes(rect)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect(maps._lat_stretch(y0, y1), adjustable="box")
    ax.set_facecolor("#eef4f8")
    for s in ax.spines.values():
        s.set_edgecolor("#888")
        s.set_linewidth(0.8)
    ax.set_xticks([])
    ax.set_yticks([])
    gpd.GeoSeries([_cache["japan"]]).plot(ax=ax, color="#cfc8b8", edgecolor="#8a8170", linewidth=0.4, aspect=None)
    ax.set_xlabel("")
    ax.set_ylabel("")
    ex0, ex1, ey0, ey1 = extent
    if (ex1 - ex0) < 0.5:   # 小さすぎて枠が見えないので点にする
        ax.plot((ex0 + ex1) / 2, (ey0 + ey1) / 2, marker="o", markersize=4.5, markerfacecolor=RED,
                markeredgecolor="white", markeredgewidth=0.8)
    else:
        ax.add_patch(plt.Rectangle((ex0, ey0), ex1 - ex0, ey1 - ey0, fill=False, edgecolor=RED, linewidth=1.4))


def _pref_names(ax, lab, extent, hide=()):
    pg, _ = _base()
    vb = box(extent[0], extent[2], extent[1], extent[3])
    for name in pg.index:
        g = pg.loc[name].geometry
        if name in hide or not g.intersects(vb):
            continue
        g = g.intersection(vb)
        if g.is_empty or maps._size_px(ax, g) < 90:
            continue
        big = max(maps._parts(g), key=lambda q: q.area) if g.geom_type == "MultiPolygon" else g
        # 線や隅の小窓に重なって置けなければ、県の中のほかの点を順に試す（中心に近い順）
        p = big.representative_point()
        bx0, by0, bx1, by1 = big.bounds
        cand = [p] + sorted((Point(bx0 + (bx1 - bx0) * i / 6, by0 + (by1 - by0) * j / 6)
                             for i in range(1, 6) for j in range(1, 6)), key=lambda q: q.distance(p))
        for q in cand:
            if big.contains(q) and lab.put(q.x, q.y, name, 8, "#555"):
                break


def _dot(ax, x, y, size=4.0, edge="#333", face="#fff", z=8, marker="o"):
    ax.plot(x, y, marker=marker, markersize=size, markerfacecolor=face, markeredgecolor=edge, markeredgewidth=1.0,
            zorder=z)


# 駅の印（2026-12-23 に利用者の指示）: 主要駅は少し大きめの四角、それ以外の駅は少し小さめの丸
MAJOR_MARK = ("s", 5.4)
MINOR_MARK = ("o", 3.0)
END_MARK = ("s", 8.5)       # 路線の図の起点・終点


def _is_major(name, x, y, majors):
    """国土数値情報の駅（駅名に「駅」なし）が、主要駅（[(「○○駅」, 経度, 緯度)]）のどれかか。"""
    return any(n == name + "駅" and abs(mx - x) < 0.02 and abs(my - y) < 0.02 for n, mx, my in majors)


def all_stations():
    """全駅（同じ名前で近い駅は1つ）: [(駅名, 経度, 緯度)]。"""
    if "all" not in _cache:
        seen, out = set(), []
        for pts in geo()["stations"].values():
            for n, x, y in pts:
                k = (n, round(x, 2), round(y, 2))
                if k not in seen:
                    seen.add(k)
                    out.append((n, x, y))
        _cache["all"] = out
    return _cache["all"]


def _save_pair(fig, quiz_path, answer_path, add_names):
    """問いの図を保存し、名前を描き足して答えの図を保存する。"""
    if str(quiz_path).endswith(".webp"):
        fig.savefig(quiz_path, facecolor=maps.SEA, pil_kwargs={"quality": 75, "method": 6})
    add_names()
    maps._save(fig, answer_path)


def _hide_prefs(text):
    """text（路線名など）に名前の入っている都道府県（「愛知環状鉄道」の愛知県など）。"""
    pg, _ = _base()
    out = set()
    for name in pg.index:
        stem = name if name == "北海道" else name[:-1]
        if stem in text:
            out.add(name)
    return out


def render_line(lid, start, end, majors, quiz_path, answer_path, answer_name=""):
    """路線の図。start・end は (駅名, 経度, 緯度)。majors はこの路線の主要駅の [(駅名, 経度, 緯度)]。"""
    g = geo()
    geom = g["lines"][lid]
    x0, y0, x1, y1 = geom.bounds
    pad = max(x1 - x0, y1 - y0) * LINE_PAD
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hw = max((x1 - x0) / 2 + pad, LINE_MIN[0] / 2)
    hh = max((y1 - y0) / 2 + pad, LINE_MIN[1] / 2)
    fig, ax, extent = _figure((cx - hw, cx + hw, cy - hh, cy + hh))
    target = gpd.GeoSeries([geom], crs="EPSG:4326")
    target.plot(ax=ax, color="white", linewidth=7.5, aspect=None, zorder=6, capstyle="round")
    target.plot(ax=ax, color=RED, linewidth=3.8, aspect=None, zorder=6.1, capstyle="round")
    for n, x, y in g["stations"][lid]:
        major = _is_major(n, x, y, majors)
        m, size = MAJOR_MARK if major else MINOR_MARK
        _dot(ax, x, y, size=size, edge="#7a1f1a", z=7.2 if major else 7, marker=m)
    for _, x, y in (start, end):
        _dot(ax, x, y, size=END_MARK[1], edge="#7a1f1a", z=7.5, marker=END_MARK[0])
    inset = None
    if extent[1] - extent[0] < LOCATOR_UNDER:
        inset = _corner(ax, extent, geom)
    lab = maps._Labeler(fig, ax, inset)
    for _, x, y in g["stations"][lid]:
        lab.block(x, y, 3)
    for _, x, y in (start, end):
        lab.block(x, y, 6)
    _pref_names(ax, lab, extent, hide=_hide_prefs(answer_name))
    if inset:
        _locator(fig, inset, extent)

    def names():
        for name, x, y in (start, end) if start != end else (start,):
            for gap in (7, 16, 26):   # 起点と終点が隣り合う環状線（大阪環状線）でも出すよう、離して置いてみる
                if lab.put_beside(x, y, name, 10.5, "#111", gap=gap):
                    break
        for name, x, y in majors:
            if (name, x, y) not in (start, end):
                lab.put_beside(x, y, name, 7.5, "#333", gap=4)
    _save_pair(fig, quiz_path, answer_path, names)


def view_width(lon, lat, pts):
    for w in VIEW_LADDER:
        n = sum(1 for x, y in pts if (x, y) != (lon, lat) and abs(x - lon) < w * 0.45 and abs(y - lat) < w * 0.36)
        if n >= NEIGHBORS:
            return w
    return VIEW_LADDER[-1]


def render_station(lon, lat, name, pref, others, quiz_path, answer_path):
    """主要駅の図。others はほかの主要駅の [(駅名, 経度, 緯度)]。"""
    w = view_width(lon, lat, [(x, y) for _, x, y in others])
    fig, ax, extent = _figure((lon - w / 2, lon + w / 2, lat - w * 0.4, lat + w * 0.4))
    inview = [(n, x, y) for n, x, y in others if (x, y) != (lon, lat)
              and extent[0] < x < extent[1] and extent[2] < y < extent[3]]
    # 問いの駅の印に重なるほど近い主要駅（名古屋駅のそばの名鉄名古屋・近鉄名古屋など）は、本図には描かず隅の拡大図に描く
    tx, ty = ax.transData.transform((lon, lat))
    near = [(n, x, y) for n, x, y in inview
            if math.hypot(*(ax.transData.transform((x, y)) - (tx, ty))) < CLOSE_PX]
    inview = [t for t in inview if t not in near]
    minor = []
    for n, x, y in all_stations():
        if extent[0] < x < extent[1] and extent[2] < y < extent[3] and not _is_major(n, x, y, others):
            minor.append((x, y))
            if math.hypot(x - lon, y - lat) > 0.003:
                _dot(ax, x, y, size=MINOR_MARK[1], z=7.9, marker=MINOR_MARK[0])
    for _, x, y in inview:
        _dot(ax, x, y, size=MAJOR_MARK[1], marker=MAJOR_MARK[0])
    # 問いの駅は、その駅の四角の印を赤く塗り、太い枠で囲むだけ（赤い丸と輪は重ねない。2026-12-23 に利用者の指示）
    r = RING_PX / maps._px_per_deg(ax)[0]
    ax.plot(lon, lat, marker=MAJOR_MARK[0], markersize=11, markerfacecolor="none", markeredgecolor="white",
            markeredgewidth=4.4, zorder=9)
    ax.plot(lon, lat, marker=MAJOR_MARK[0], markersize=11, markerfacecolor=RED, markeredgecolor=maps.T_INK,
            markeredgewidth=2.2, zorder=9.1)
    inset = zoom = None
    majors_xy = [(x, y) for _, x, y in inview]
    if extent[1] - extent[0] < LOCATOR_UNDER:   # 日本の全体の小さな図は、主要駅をなるべく隠さない隅に
        inset = _corner(ax, extent, Point(lon, lat).buffer(r * 2), majors_xy)
    if near:
        zw = CLOSE_W
        zoom = _corner(ax, extent, Point(lon, lat).buffer(r * 2), majors_xy, w=zw,
                       h=zw * maps.FIG_W / maps.FIG_H * 0.8, taken=inset)
    lab = maps._Labeler(fig, ax, inset)
    if zoom:
        fw, fh = maps.FIG_W * maps.DPI, maps.FIG_H * maps.DPI
        lab.boxes.append((zoom[0] * fw - 4, zoom[1] * fh - 4, (zoom[0] + zoom[2]) * fw + 4, (zoom[1] + zoom[3]) * fh + 4))
    lab.block(lon, lat, RING_PX + 3)
    for _, x, y in inview:
        lab.block(x, y, 5)
    _pref_names(ax, lab, extent, hide={pref})
    if inset:
        _locator(fig, inset, extent)
    zoom_names = _closeup(fig, zoom, lon, lat, near, minor) if zoom else (lambda: None)

    def names():
        zoom_names()
        # 問いの駅の名前は描かない（スライドの見出しにあり、札がまわりの主要駅を隠すため。2026-12-23 に利用者の指示）。
        # まわりの主要駅の名前は、主要駅の印に重ならない所にだけ置く
        for n, x, y in sorted(inview, key=lambda t: math.hypot(t[1] - lon, t[2] - lat)):
            lab.put_beside(x, y, n, 7.5, "#333", gap=4)
    _save_pair(fig, quiz_path, answer_path, names)
