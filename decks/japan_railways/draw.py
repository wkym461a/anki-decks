"""日本の鉄道デッキの地図（地形の地図に鉄道を描く）。

- 路線の図: 問いの路線を赤い太線（白い縁取り）で描き、全駅を描き、起点・終点を大きめの四角で描く。
  ほかの路線は会社の色（白に少し寄せた色）で描く（描き方は市区町村デッキの地図と同じ: ankigen/jpterrain.py）。
  答えの図には、起点・終点の駅名と、その路線の主要駅の駅名を添える。
- 駅の印は、主要駅が少し大きめの四角、それ以外の駅が少し小さめの丸（2026-12-23 に利用者の指示）。
- 主要駅の図: 問いの駅の四角を赤く塗って太い枠で囲み、まわりの駅も描く。答えの図には駅名を添える。
  図の広さは、まわりに主要駅が NEIGHBORS 個以上映るまで VIEW_LADDER の順に引いて決める。
- どちらの図も、狭い図には隅に日本の全体の小さな図を添え、映している範囲を赤い枠で示す。
- 答えの図には、映っている路線に路線名（通称。「東海道本線」）を添える。ほかの路線の駅は、図の引き具合（横幅）に
  応じて、主要駅の四角 → 主要駅の駅名 → 普通駅の丸 → 普通駅の駅名、の順に寄るほど足して描く（LOD。2026-12-24 に
  利用者の指示）。路線の図の問いの路線は、どの引き具合でも主要駅の四角と駅名、普通駅の丸まで描く。
- 問いの図には、路線名・駅名を出さない。都道府県名は出すが、答えに含まれるもの（駅の都道府県、
  路線名に含まれる県名）は出さない。
"""
import math
import re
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
LINES_TSV = Path(__file__).resolve().parent / "lines.tsv"

# ほかの路線の駅をどこまで描くかは、図の広さではなく、図の上での込み具合で決める（2026-12-24 に利用者の指示。
# 奥羽本線のような広い図でも地方なら主要駅は描けるし、東京の都心は寄った図でも主要駅名が入りきらないため）:
# - 主要駅の四角は、乗降客数の多い順に、四角どうしが MAJOR_SEP_PX より近くならないものだけ描く
# - 主要駅の名前は、描いた四角について、乗降客数の多い順に、ほかの文字や印と重ならない所にだけ置く
# - 普通駅の丸は、映る普通駅が MINOR_MAX 以下で、すぐ隣（MINOR_GAP_PX 以内）に別の丸がある丸が
#   MINOR_CROWD の割合より少ないときだけ描く
# - 普通駅の名前は出さない（丸だけで足りるとの利用者の指示）
MINOR_MAX = 150
MINOR_GAP_PX = 8
MINOR_CROWD = 0.2
LINE_NAME_PX = 70        # 路線名を添える、図に映る長さ（画素）の下限
# 引いた図で主要駅が込み入るとき（飯田線の図の名古屋のあたりなど）は、ほかの路線の主要駅を、乗降客数の多い順に
# 四角どうしがこれより近くならないものだけ描く（2026-12-24 に利用者の指摘）
MAJOR_SEP_PX = 22
# 主要駅の名前（ほかの路線の主要駅。問いの路線の駅名は必ず書く）: 重要度（選出の理由の数→乗降客数）の高い順に
# NAME_MAX 個まで。まわり NAME_CLEAR_PX 以内にほかの駅の印がある駅は、理由が NAME_KEEP_RANK 個以上の駅だけ書く
NAME_MAX = 22
NAME_CLEAR_PX = 18
NAME_KEEP_RANK = 3
# 文字の描き分け（2026-12-24 に利用者の指摘。駅名・路線名・都道府県名が同じ書き方で煩雑だったため）:
# 駅名は黒の文字、路線名は青みの小さめの文字、都道府県名は薄い灰色で字の間を空けた文字
STATION_TEXT = (7.0, "#222")
LINE_TEXT = (6.3, "#2f5f86")
PREF_TEXT = (8.5, "#9a9a9a")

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
        label = " ".join(name)   # 字の間を空けて、地名の文字と見分ける
        for q in cand:
            if big.contains(q) and lab.put(q.x, q.y, label, *PREF_TEXT):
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


def line_labels():
    """路線ごとの通称（lines.tsv の line の列。「東海道本線」）。lid → 名前。"""
    if "labels" not in _cache:
        from ankigen import data
        _cache["labels"] = {r["id"]: r["line"] for r in data.read_tsv(LINES_TSV)}
    return _cache["labels"]


def _major_index(majors):
    """主要駅の [(「○○駅」, 経度, 緯度)] を、駅名（「駅」なし）ごとの座標の表にする（_is_major を速くするため）。"""
    idx = {}
    for n, x, y in majors:
        idx.setdefault(n[:-1] if n.endswith("駅") else n, []).append((x, y))
    return idx


def _is_major_ix(name, x, y, idx):
    return any(abs(mx - x) < 0.02 and abs(my - y) < 0.02 for mx, my in idx.get(name, ()))


def _pax_index():
    """主要駅の重要度（stations.tsv）。駅名（「駅」なし）→ [(経度, 緯度, (選出の理由の数, 乗降客数))]。"""
    if "pax" not in _cache:
        from ankigen import data
        out = {}
        for r in data.read_tsv(Path(__file__).resolve().parent / "stations.tsv"):
            rank = (len([x for x in r["reasons"].split(",") if x]), int(r["pax"] or 0))
            out.setdefault(r["name"], []).append((float(r["lon"]), float(r["lat"]), rank))
        _cache["pax"] = out
    return _cache["pax"]


def _pax(name, x, y):
    """主要駅の重要度（選出の理由（タグ）の数が多いほど高く、同じなら乗降客数の多いほうが高い。2026-12-24 に利用者の指示）。"""
    n = name[:-1] if name.endswith("駅") else name
    return max((p for mx, my, p in _pax_index().get(n, ()) if abs(mx - x) < 0.02 and abs(my - y) < 0.02),
               default=(0, 0))


def _neg(rank):
    return (-rank[0], -rank[1])


def _thin_majors(ax, extent, items, taken=()):
    """主要駅を乗降客数の多い順に、四角どうしが MAJOR_SEP_PX より近くならないものだけ残す。
    items は [(駅名, 経度, 緯度, …)]。taken（[(経度, 緯度)]）は先に描く駅（問いの路線など）。"""
    sep = MAJOR_SEP_PX
    tr = ax.transData.transform
    kept, placed = [], [tuple(tr((x, y))) for x, y in taken]
    for it in sorted(items, key=lambda t: _neg(_pax(t[0], t[1], t[2]))):
        px, py = tr((it[1], it[2]))
        if all(math.hypot(px - a, py - b) >= sep for a, b in placed):
            kept.append(it)
            placed.append((px, py))
    return kept


def _other_stations(extent, idx, skip_lid=None, skip_pts=()):
    """図に映る、ほかの路線の駅: [(駅名, 経度, 緯度, 主要駅か)]（同じ名前で近い駅は1つ）。
    skip_pts（[(経度, 緯度)]。問いの路線の駅など）に重なる駅は除く。"""
    seen, out = set(), []
    for lid, pts in geo()["stations"].items():
        if lid == skip_lid:
            continue
        for n, x, y in pts:
            if not (extent[0] < x < extent[1] and extent[2] < y < extent[3]):
                continue
            k = (n, round(x, 2), round(y, 2))
            if k in seen or any(abs(x - a) < 0.002 and abs(y - b) < 0.002 for a, b in skip_pts):
                continue
            seen.add(k)
            out.append((n, x, y, _is_major_ix(n, x, y, idx)))
    return out


def _minor_ok(ax, pts):
    """普通駅の丸を描くか（図の上で込み入っていないとき）。pts は [(経度, 緯度)]。"""
    import numpy as np
    if not pts:
        return False
    if len(pts) > MINOR_MAX:
        return False
    xy = ax.transData.transform(np.array(pts, dtype=float))
    d = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
    np.fill_diagonal(d, 1e9)
    return float((d.min(axis=1) < MINOR_GAP_PX).mean()) < MINOR_CROWD


def _draw_others(ax, extent, others):
    """ほかの路線の駅の印を、図の上での込み具合に応じて描く（主要駅は _thin_majors で間引いたもの）。
    描く普通駅がなければ、others から普通駅を除いた並びを返す。"""
    minor_ok = _minor_ok(ax, [(x, y) for _, x, y, m in others if not m])
    out = []
    for n, x, y, major in others:
        if major:
            _dot(ax, x, y, size=MAJOR_MARK[1], z=7.9, marker=MAJOR_MARK[0])
        elif minor_ok:
            _dot(ax, x, y, size=MINOR_MARK[1], z=7.8, marker=MINOR_MARK[0])
        else:
            continue
        out.append((n, x, y, major))
    return out


def _block_others(lab, extent, others):
    for n, x, y, major in others:
        lab.block(x, y, 5 if major else 3)


def _line_names(ax, lab, extent, skip=None):
    """映っている路線に路線名（通称）を添える。図に長く映る路線から置く。skip（lid）の路線と、それと同じ名前の路線
    （路線の図の問いの路線。名前はスライドの見出しにあるので書かない。2026-12-24 に利用者の指示）には書かない。"""
    vb = box(extent[0], extent[2], extent[1], extent[3]).buffer(-(extent[1] - extent[0]) * 0.02)
    names = line_labels()
    ppd = maps._px_per_deg(ax)[0]
    rows = []
    for lid, geom in geo()["lines"].items():
        if lid not in names or not geom.intersects(vb) or (skip and names[lid] == names.get(skip)):
            continue
        part = geom.intersection(vb)
        if part.length * ppd < LINE_NAME_PX:
            continue
        rows.append((-part.length, lid, part))
    done = set()
    for _, lid, part in sorted(rows):
        label = names[lid]
        if (label, round(part.centroid.x, 1), round(part.centroid.y, 1)) in done:
            continue   # 同じ名前の線が重なって走るもの（会社の区間で分けた線）は1つ
        pieces = sorted([q for q in _lparts(part) if q.geom_type == "LineString"], key=lambda q: -q.length)
        for piece in pieces[:2]:
            for f in (0.5, 0.35, 0.65, 0.2, 0.8):
                p = piece.interpolate(f, normalized=True)
                if lab.put(p.x, p.y, label, *LINE_TEXT):
                    done.add((label, round(part.centroid.x, 1), round(part.centroid.y, 1)))
                    break
            else:
                continue
            break


def _put_major_names(ax, lab, items, marks, limit=NAME_MAX):
    """主要駅の名前を、重要度の高い順に置く（地図で見たいのは名前より位置関係なので、全部には書かない。
    2026-12-24 に利用者の指示）。items は [(駅名, 経度, 緯度)]、marks は図に描いた駅の印の [(経度, 緯度)]。
    - 置くのは limit 個まで
    - まわり NAME_CLEAR_PX 以内にほかの駅の印がある駅は、どの印の名前か分かりにくいので、重要度が NAME_KEEP_RANK
      （選出の理由の数）より低ければ書かない
    - ほかの文字や印と重なる所には置かない"""
    tr = ax.transData.transform
    pts = [tuple(tr(p)) for p in marks]
    n_put = 0
    for n, x, y in sorted(items, key=lambda t: _neg(_pax(t[0], t[1], t[2]))):
        if n_put >= limit:
            break
        px, py = tr((x, y))
        crowded = sum(1 for a, b in pts if 0.5 < math.hypot(px - a, py - b) < NAME_CLEAR_PX)
        if crowded and _pax(n, x, y)[0] < NAME_KEEP_RANK:
            continue
        # 重要な駅は、すぐ横が埋まっていても少し離して置く
        gaps = (4, 10, 16) if _pax(n, x, y)[0] >= NAME_KEEP_RANK else (4,)
        if any(lab.put_beside(x, y, n, *STATION_TEXT, gap=g) for g in gaps):
            n_put += 1


def _other_names(ax, lab, others, marks):
    """ほかの路線の主要駅の名前（_put_major_names）。"""
    _put_major_names(ax, lab, [(n + "駅", x, y) for n, x, y, m in others if m], marks)


def _lparts(geom):
    """形を、ばらばらの部分の並びにする（GeometryCollection・Multi… の中身）。"""
    out = []
    for q in getattr(geom, "geoms", [geom]):
        out += _lparts(q) if hasattr(q, "geoms") else [q]
    return out


def _main_path(geom, a, b):
    """線（MultiLineString）の上で、点 a から点 b までの最短の道筋（LineString）。線の切れ目は、つながるまで
    0.003 → 0.01 → 0.03 度と広げてつなぐ。"""
    for tol in (0.003, 0.01, 0.03):
        path = _main_path_(geom, a, b, tol)
        if path is not None:
            return path
    return None


def _main_path_(geom, a, b, tol):
    import heapq
    from shapely.geometry import LineString
    parts = [q for q in _lparts(geom) if q.geom_type == "LineString"]
    key = lambda c: (round(c[0], 5), round(c[1], 5))
    adj = {}

    def link(u, v):
        d = math.hypot(u[0] - v[0], u[1] - v[1])
        adj.setdefault(u, []).append((v, d))
        adj.setdefault(v, []).append((u, d))
    ends = []
    for q in parts:
        cs = [key(c) for c in q.coords]
        for u, v in zip(cs, cs[1:]):
            link(u, v)
        ends += [cs[0], cs[-1]]
    for i, u in enumerate(ends):
        for v in ends[i + 1:]:
            if u != v and math.hypot(u[0] - v[0], u[1] - v[1]) < tol:
                link(u, v)
    nodes = list(adj)
    src = min(nodes, key=lambda n: math.hypot(n[0] - a[0], n[1] - a[1]))
    dst = min(nodes, key=lambda n: math.hypot(n[0] - b[0], n[1] - b[1]))
    dist, prev, heap = {src: 0.0}, {}, [(0.0, src)]
    while heap:
        d, u = heapq.heappop(heap)
        if u == dst:
            break
        if d > dist.get(u, 1e18):
            continue
        for v, w in adj[u]:
            if d + w < dist.get(v, 1e18):
                dist[v], prev[v] = d + w, u
                heapq.heappush(heap, (d + w, v))
    if dst not in dist or src == dst:
        return None
    path = [dst]
    while path[-1] != src:
        path.append(prev[path[-1]])
    return LineString(path[::-1])


def _order_pieces(merged, pts, start):
    """離れた区間に分かれた線（信越本線・鹿児島本線など）の駅の並び。起点にいちばん近い区間から、
    区間ごとに線に沿って並べ（区間の中の道筋は _main_path）、前の区間の端にいちばん近い区間へ続ける。"""
    from shapely.geometry import MultiLineString
    pieces = [q for q in _lparts(merged) if q.geom_type == "LineString" and q.length > 0]
    if not pieces:
        return [n for n, _, _ in pts]
    # 0.01 度より近い端でつながる線を、1つの区間にまとめる
    parent = list(range(len(pieces)))

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    for a in range(len(pieces)):
        for c in range(a + 1, len(pieces)):
            if pieces[a].distance(pieces[c]) < 0.01:
                parent[find(a)] = find(c)
    groups = {}
    for k, q in enumerate(pieces):
        groups.setdefault(find(k), []).append(q)
    comps = [MultiLineString(v) if len(v) > 1 else v[0] for v in groups.values()]
    own = {k: [] for k in range(len(comps))}
    for n, x, y in pts:
        k = min(range(len(comps)), key=lambda c: comps[c].distance(Point(x, y)))
        own[k].append((n, x, y))
    out, cur, left = [], Point(start), set(range(len(comps)))
    while left:
        k = min(left, key=lambda c: comps[c].distance(cur))
        left.discard(k)
        comp = comps[k]
        ends = [Point(c) for q in _lparts(comp) for c in (q.coords[0], q.coords[-1])]
        a = min(ends, key=lambda e: e.distance(cur))
        b = max(ends, key=lambda e: e.distance(a))
        path = comp if comp.geom_type == "LineString" else (_main_path(comp, (a.x, a.y), (b.x, b.y)) or
                                                              max(_lparts(comp), key=lambda q: q.length))
        d0 = path.project(a)
        L = path.length
        keys = []
        for n, x, y in own[k]:
            p = Point(x, y)
            v = path.project(p)
            off = path.distance(p)
            keys.append(((L - v) if d0 > L / 2 else v) + (off * 1e-3 if off > 0.004 else 0))
        out += [n for _, n in sorted(zip(keys, [n for n, _, _ in own[k]]))]
        cur = b
    return out


def station_order(lid, start, end=None):
    """路線の駅を、起点から順に並べた駅名（「駅」なし）の並び（裏面の全駅の欄）。
    線に沿って並べる。枝分かれする線は、起点から終点までの道筋に沿って並べ、枝の駅は分かれる所の後に置く。"""
    from shapely.ops import linemerge
    if geo().get("order", {}).get(lid):   # 前後の駅をつないだ並び（sync.py が running.py で作る）があればそれ
        return list(geo()["order"][lid])
    pts, seen = [], set()
    for n, x, y in geo()["stations"].get(lid, []):
        if n not in seen:
            seen.add(n)
            pts.append((n, x, y))
    if not pts:
        return []
    geom = geo()["lines"][lid]
    merged = linemerge(geom) if geom.geom_type == "MultiLineString" else geom
    sx, sy = start[1], start[2]
    if merged.geom_type == "LineString":
        path = merged
    else:
        path = _main_path(geom, (sx, sy), (end[1], end[2])) if end and end != start else None
        # 道筋が見つからない（離れた区間に分かれた線）か、道筋から遠い駅がある（起点〜終点の外の離れた区間。
        # 鹿児島本線の川内〜鹿児島）ときは、区間ごとに並べる
        if path is None or any(path.distance(Point(x, y)) > 0.03 for _, x, y in pts):
            return _order_pieces(merged, pts, (sx, sy))
    L = path.length
    d0 = path.project(Point(sx, sy))
    keys = []
    for n, x, y in pts:
        p = Point(x, y)
        v = path.project(p)
        if path.is_ring:   # 環状線は起点から一回り
            k = (v - d0) % L
        else:
            k = (L - v) if d0 > L / 2 else v
        off = path.distance(p)
        keys.append((k + (off * 1e-3 if off > 0.004 else 0), n))   # 枝の駅は、分かれる所のすぐ後に、近い順
    return [n for _, n in sorted(keys)]


def _save_pair(fig, quiz_path, answer_path, add_names, quiz_names=None):
    """quiz_names（問いの面にも出す名前）を描いて問いの図を保存し、add_names の名前を描き足して答えの図を保存する。"""
    if quiz_names:
        quiz_names()
    if str(quiz_path).endswith(".webp"):
        fig.savefig(quiz_path, facecolor=maps.SEA, pil_kwargs={"quality": 75, "method": 6})
    add_names()
    maps._save(fig, answer_path)


# 駅名の頭に付く会社の略称（路線の問いの面で、答えの会社が分かってしまう駅名を書かないため）
OP_SHORT = {"名古屋鉄道": "名鉄", "近畿日本鉄道": "近鉄", "京王電鉄": "京王", "西武鉄道": "西武", "東武鉄道": "東武",
            "京成電鉄": "京成", "京浜急行電鉄": "京急", "阪急電鉄": "阪急", "阪神電気鉄道": "阪神", "南海電気鉄道": "南海",
            "京阪電気鉄道": "京阪", "西日本鉄道": "西鉄", "小田急電鉄": "小田急", "東急電鉄": "東急", "相模鉄道": "相鉄",
            "山陽電気鉄道": "山陽", "神戸電鉄": "神鉄", "長野電鉄": "長野", "富山地方鉄道": "富山", "伊豆急行": "伊豆急"}


def _leaks(station, line_label, op):
    """駅名から問いの路線の答え（路線名・会社）が分かってしまうか。成田線の成田空港駅、京王線の京王八王子駅、
    横浜線の横浜駅など。"""
    n = station[:-1] if station.endswith("駅") else station
    core = re.sub(r"(本線|新線|支線|線)$", "", line_label)
    keys = [k for k in (core, op, OP_SHORT.get(op, "")) if len(k) >= 2]
    return any(k in n for k in keys) or (len(n) >= 2 and n in line_label)


def _hide_prefs(text):
    """text（路線名など）に名前の入っている都道府県（「愛知環状鉄道」の愛知県など）。"""
    pg, _ = _base()
    out = set()
    for name in pg.index:
        stem = name if name == "北海道" else name[:-1]
        if stem in text:
            out.add(name)
    return out


def render_line(lid, start, end, majors, quiz_path, answer_path, answer_name="", all_majors=()):
    """路線の図。start・end は (駅名, 経度, 緯度)。majors はこの路線の主要駅の [(駅名, 経度, 緯度)]。
    all_majors はデッキのすべての主要駅（ほかの路線の駅を主要駅の四角で描くため）。"""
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
    idx = _major_index(all_majors or majors)
    mine = [(x, y) for _, x, y in g["stations"][lid]]
    others = _other_stations(extent, idx, skip_lid=lid, skip_pts=mine)
    kept = _thin_majors(ax, extent, [o for o in others if o[3]], taken=[(x, y) for _, x, y in majors])
    others = kept + [o for o in others if not o[3]]
    others = _draw_others(ax, extent, others)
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

    lab_name = line_labels().get(lid, "")
    op = lid.split("/", 1)[0]
    leak = lambda n: _leaks(n, lab_name, op)
    late = []   # 問いの面に書くと答えが分かる駅名（答えの面にだけ書く）

    def quiz_names():
        # 問いの面にも主要駅の名前を書く（位置の手がかり。2026-12-24 に利用者の指示）。答えが分かってしまう駅名
        # （成田線の成田空港駅、京王線の京王八王子駅など）は答えの面にだけ書く。
        # 問いの路線の起点・終点と主要駅の名前を先に置く（必ず出すもの）。次にほかの主要駅
        for name, x, y in (start, end) if start != end else (start,):
            if leak(name):
                late.append((name, x, y, 10.5, (7, 16, 26)))
                continue
            for gap in (7, 16, 26):   # 起点と終点が隣り合う環状線（大阪環状線）でも出すよう、離して置いてみる
                if lab.put_beside(x, y, name, 10.5, "#111", gap=gap):
                    break
        for name, x, y in majors:
            if (name, x, y) not in (start, end):
                if leak(name):
                    late.append((name, x, y, 7.8, (4, 10, 16)))
                    continue
                for gap in (4, 10, 16):
                    if lab.put_beside(x, y, name, 7.8, "#111", gap=gap):
                        break
        # 答えの面にだけ書く駅名の場所は空けておく
        for name, x, y, size, gaps in late:
            lab.block(x, y, 6)
        # ほかの路線の駅の印は、問いの路線の名前を置いてから避ける（問いの路線の駅名を必ず出すため）
        _block_others(lab, extent, others)
        marks = [(x, y) for _, x, y, _ in others] + [(x, y) for _, x, y in g["stations"][lid]]
        _other_names(ax, lab, [o for o in others if not leak(o[0] + "駅")], marks)

    def names():
        for name, x, y, size, gaps in late:
            lab.unblock(x, y, 6)
            for gap in gaps:
                if lab.put_beside(x, y, name, size, "#111", gap=gap):
                    break
        marks = [(x, y) for _, x, y, _ in others] + [(x, y) for _, x, y in g["stations"][lid]]
        _other_names(ax, lab, [o for o in others if leak(o[0] + "駅")], marks)
        _line_names(ax, lab, extent, skip=lid)

    _save_pair(fig, quiz_path, answer_path, names, quiz_names)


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
    inview = [t[:3] for t in _thin_majors(ax, extent, inview, taken=[(lon, lat)])]
    minor = []
    idx = _major_index(others)
    minor_names = []
    for n, x, y in all_stations():
        if extent[0] < x < extent[1] and extent[2] < y < extent[3] and not _is_major_ix(n, x, y, idx):
            minor.append((x, y))
            # 普通駅の丸は、寄った図だけ（引き具合に応じて。2026-12-24 に利用者の指示）
            if math.hypot(x - lon, y - lat) > 0.003:
                minor_names.append((n, x, y, False))
    if _minor_ok(ax, [(x, y) for _, x, y, _ in minor_names]):
        for _, x, y, _ in minor_names:
            _dot(ax, x, y, size=MINOR_MARK[1], z=7.9, marker=MINOR_MARK[0])
    else:
        minor_names = []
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
    for _, x, y, _ in minor_names:
        lab.block(x, y, 3)
    _pref_names(ax, lab, extent, hide={pref})
    if inset:
        _locator(fig, inset, extent)
    zoom_names = _closeup(fig, zoom, lon, lat, near, minor) if zoom else (lambda: None)

    def quiz_names():
        # 問いの面にも路線名を書く（2026-12-24 に利用者の指示）
        _line_names(ax, lab, extent)

    def names():
        zoom_names()
        # 問いの駅の名前は描かない（スライドの見出しにあり、札がまわりの主要駅を隠すため。2026-12-23 に利用者の指示）。
        # まわりの主要駅の名前は、主要駅の印に重ならない所にだけ置く
        _put_major_names(ax, lab, inview, [(x, y) for _, x, y in inview] + [(x, y) for _, x, y, _ in minor_names])
    _save_pair(fig, quiz_path, answer_path, names, quiz_names)
