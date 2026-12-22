"""日本の市町村の地図を描く（市町村デッキ用）。

- 都道府県の図: その都道府県の市町村の境界を描き、1つを赤く塗る。隅に日本全体の小さい図を入れる。
  本土から離れた島の市町村（小笠原村など）は、ふだんの視野に入れず、その市町村が問いのときだけ視野を広げる。
- 拡大図: その市町村と周りの市町村を、名前付きで描く。隣の都道府県の市町村は色を変える。

境界は、スマートニュース メディア研究所「市区町村・選挙区 地形データ」（国土交通省 国土数値情報
（行政区域）2021年1月1日時点を軽くしたもの。政令指定都市は区をまとめた版）。cache/municipalities/ に取り置く。
市町村は団体コードの先頭5桁で見分ける。
政令指定都市の区（行政区）は、同じデータの区を分けた版から取る。2021年より後に区を分け直した浜松市
（2024年1月に7区→3区）だけは、国土数値情報（行政区域）2024年1月1日時点の静岡県の版から取る。
"""
import json
import math
import urllib.request
from pathlib import Path

import geopandas as gpd
import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from PIL import Image  # noqa: E402
from shapely.geometry import box  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

from ankigen import maps  # noqa: E402
from ankigen.maps import BORDER, SEA, TARGET  # noqa: E402

# 拡大図の問いの市町村（市区町村デッキの地形の地図にそろえて黄色。2026-12-22 に赤から替えた）
TARGET_PALE, TARGET_EDGE = "#fbe39a", "#6b5200"

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache" / "municipalities"
GEO_URL = "https://raw.githubusercontent.com/smartnews-smri/japan-topography/main/data/municipality/geojson/s0010/"
SHAPES_FILE = "N03-21_210101_designated_city.json"
WARDS_FILE = "N03-21_210101.json"           # 政令指定都市の区を分けた版
WARD_FIX = {  # 2021年より後に区を分け直した市: (市のコード, 国土数値情報の zip の URL, zip の中のファイル)
    "浜松市": ("22130", "https://nlftp.mlit.go.jp/ksj/gml/data/N03/N03-2024/N03-20240101_22_GML.zip",
             "N03-20240101_22.geojson"),
}
WARD_EDGE = "#d8d4ca"       # 拡大図の区の境（市町村の境 BORDER より細く薄く）
PREFS_FILE = "prefectures.json"

OWN = "#f8f5ec"             # その都道府県の市町村
OTHER = "#dcd8cc"           # ほかの都道府県
OTHER_EDGE = "#f3f1ea"
PREF_EDGE = "#8a8578"       # 拡大図の都道府県境
LABEL, LABEL_OTHER = "#33363b", "#7b7f86"
OUTLIER_DEG = 0.4           # 都道府県の最大の陸地からこれ以上離れた市町村は、ふだんの視野に入れない（約40km）
PAD = 0.06                  # 都道府県の図の余白（視野に対する割合）
SMALL_RATIO = 0.035         # 赤く塗った所が視野のこの割合より小さければ、輪で囲む
ZOOM_PAD = 0.7              # 拡大図の余白（市町村の大きさに対する割合）
ZOOM_MIN_DEG = 0.09         # 拡大図の縦の視野の下限（約10km）
ZOOM_CONTEXT = 0.03         # 拡大図に、ほかの市町村がこの割合以上映るようにする
INSET_VIEW = (122.5, 149.0, 24.0, 46.0)   # 隅の日本全体の図の視野
INSET_H = 0.27              # その高さ（図に対する割合）
COLORS = 96                 # 保存するときの色数（色を減らしてファイルを小さくする）

_shapes = _prefs = _wards = _mixed = None
_neighbors = {}


def _fetch(name):
    path = CACHE / name
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(GEO_URL + name, headers={"User-Agent": "anki-decks-build"})
        path.write_bytes(urllib.request.urlopen(req, timeout=180).read())
    return path


def _raw():
    return json.loads(_fetch(SHAPES_FILE).read_text(encoding="utf-8"))["features"]


# 北海道の6つの連携地域（地域生活経済圏。北海道総合計画）と、それぞれの振興局
HOKKAIDO_AREAS = {
    "道南": ("渡島", "檜山"),
    "道央": ("石狩", "後志", "空知", "胆振", "日高"),
    "道北": ("上川", "留萌", "宗谷"),
    "オホーツク": ("オホーツク",),
    "十勝": ("十勝",),
    "釧路・根室": ("釧路", "根室"),
}


def hokkaido_area(subpref):
    """振興局の名前（「石狩振興局」「上川総合振興局」）→ 連携地域の名前（「道央」）。"""
    head = subpref.replace("総合振興局", "").replace("振興局", "")
    return next((a for a, subs in HOKKAIDO_AREAS.items() if head in subs), "")


def subprefectures():
    """{団体コードの先頭5桁: 北海道の振興局}。"""
    return {f["properties"]["N03_007"]: f["properties"]["N03_002"] for f in _raw()
            if f["properties"].get("N03_007") and f["properties"].get("N03_002")}


def shapes():
    """市町村の形。索引は団体コードの先頭5桁、列は pref・name・geometry。

    どの市町村でもない土地（所属未定地）は、索引を「都道府県名＋?」にして入れてある（陸地として描くため）。
    """
    global _shapes
    if _shapes is None:
        gdf = gpd.read_file(_fetch(SHAPES_FILE))
        gdf["pref"] = gdf["N03_001"]
        gdf["name"] = gdf["N03_004"].fillna(gdf["N03_003"])
        gdf["code"] = gdf["N03_007"].fillna(gdf["pref"] + "?")
        gdf["geometry"] = gdf.geometry.make_valid()
        _shapes = gdf[["code", "pref", "name", "geometry"]].dissolve(by="code", aggfunc="first")
    return _shapes


def wards():
    """政令指定都市の区（東京23区は含めない。23区は shapes() に市町村として入っている）。

    索引は区の団体コードの先頭5桁、列は pref・name（「札幌市中央区」）・ward（「中央区」）・city（市のコード5桁）・geometry。
    """
    global _wards
    if _wards is None:
        gdf = gpd.read_file(_fetch(WARDS_FILE))
        gdf = gdf[gdf["N03_003"].fillna("").str.endswith("市") & gdf["N03_004"].fillna("").str.endswith("区")]
        gdf = gdf[~gdf["N03_003"].isin(WARD_FIX)]
        parts = [gdf.assign(city_name=gdf["N03_003"], ward=gdf["N03_004"])]
        for city, (_, url, inner) in WARD_FIX.items():
            g = gpd.read_file(_ksj_member(url, inner))
            g = g[(g["N03_004"] == city) & g["N03_005"].fillna("").str.endswith("区")]
            g = g.assign(city_name=g["N03_004"], ward=g["N03_005"])
            # ほかの区と同じくらいに軽くする（約100m）
            g["geometry"] = g.geometry.simplify(0.001, preserve_topology=True)
            parts.append(g)
        gdf = gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), crs=parts[0].crs)
        gdf["pref"] = gdf["N03_001"]
        gdf["name"] = gdf["city_name"] + gdf["ward"]
        gdf["code"] = gdf["N03_007"]
        gdf["geometry"] = gdf.geometry.make_valid()
        cities = shapes()
        gdf["city"] = [cities.index[(cities.pref == p) & (cities.name == c)][0]
                       for p, c in zip(gdf["pref"], gdf["city_name"])]
        _wards = gdf[["code", "pref", "name", "ward", "city", "geometry"]].dissolve(by="code", aggfunc="first")
    return _wards


def mixed():
    """市町村の形のうち、政令指定都市だけを区に分けたもの（区の問いの地図と、区の隣を数えるのに使う）。"""
    global _mixed
    if _mixed is None:
        w = wards()
        cities = shapes()
        _mixed = pd.concat([cities[~cities.index.isin(set(w.city))], w[["pref", "name", "geometry"]]])
    return _mixed


def _ksj_member(url, inner):
    """国土数値情報の zip を取り置き、中の1つのファイルを取り出してパスを返す。"""
    import zipfile
    d = CACHE / Path(url).stem
    path = d / inner
    if not path.exists():
        d.mkdir(parents=True, exist_ok=True)
        z = d / "src.zip"
        if not z.exists():
            req = urllib.request.Request(url, headers={"User-Agent": "anki-decks-build"})
            z.write_bytes(urllib.request.urlopen(req, timeout=300).read())
        zipfile.ZipFile(z).extract(inner, d)
    return path


def prefectures():
    """都道府県の形。索引は都道府県名。"""
    global _prefs
    if _prefs is None:
        gdf = gpd.read_file(_fetch(PREFS_FILE))
        gdf["geometry"] = gdf.geometry.make_valid()
        _prefs = gdf.rename(columns={"N03_001": "pref"}).set_index("pref")
    return _prefs


def neighbors(with_wards=False):
    """{コード: [境界を接する市町村のコード]}。海をはさむだけの市町村は入らない。

    with_wards なら、政令指定都市を区に分けて数える（区の隣は、同じ市のほかの区と、周りの市町村）。
    """
    if with_wards in _neighbors:
        return _neighbors[with_wards]
    gdf = mixed() if with_wards else shapes()
    gdf = gdf[~gdf.index.str.endswith("?")]
    left, right = gdf.sindex.query(gdf.geometry, predicate="intersects")
    out = {c: [] for c in gdf.index}
    geoms, codes = list(gdf.geometry), list(gdf.index)
    for a, b in zip(left, right):
        if a < b and geoms[a].intersection(geoms[b]).length > 1e-4:  # 点で触れるだけのものは除く
            out[codes[a]].append(codes[b])
            out[codes[b]].append(codes[a])
    _neighbors[with_wards] = out
    return out


def _polygons(geom):
    return [g for g in getattr(geom, "geoms", [geom]) if g.geom_type == "Polygon"]


def _save(fig, out_path):
    """色数を減らした PNG で保存する（地図は色の数が少ないので、見た目はほぼ変わらず大きさが1/3ほどになる）。"""
    fig.savefig(out_path, facecolor=SEA)
    img = Image.open(out_path).convert("RGB").quantize(COLORS, dither=Image.Dither.NONE)
    img.save(out_path, optimize=True)


class Prefecture:
    """1つの都道府県の地図を描く。図の下地は視野ごとに1回だけ描き、赤く塗る所だけ替えて保存する。"""

    def __init__(self, pref):
        self.pref = pref
        self.all = shapes()
        self.own = self.all[self.all.pref == pref]
        self.pref_geom = prefectures().geometry[pref]
        main = max(_polygons(self.pref_geom), key=lambda g: g.area)
        self.outliers = {c for c, g in self.own.geometry.items() if g.distance(main) > OUTLIER_DEG}
        # どの市町村でもない土地（鳥島など）は、視野の計算に入れない
        core = self.own[~self.own.index.isin(self.outliers) & ~self.own.index.str.endswith("?")]
        self.core_bounds = tuple(core.total_bounds)
        self.figs = {}  # {(視野, 隅): (図, 軸, 視野)}

    def close(self):
        for fig, _, _ in self.figs.values():
            plt.close(fig)
        self.figs = {}

    # ---- 都道府県の図 ----

    def _view(self, code):
        x0, y0, x1, y1 = self.core_bounds
        if code in self.outliers:
            tx0, ty0, tx1, ty1 = self.own.geometry[code].bounds
            x0, y0, x1, y1 = min(x0, tx0), min(y0, ty0), max(x1, tx1), max(y1, ty1)
        px, py = (x1 - x0) * PAD, (y1 - y0) * PAD
        return maps._fit(x0 - px, x1 + px, y0 - py, y1 + py)[:4]

    def _inset_rect(self, corner, view):
        """隅の日本の図の場所（図に対する割合）と、それが隠す範囲（経度・緯度の四角）。"""
        ix0, ix1, iy0, iy1 = INSET_VIEW
        ratio = (ix1 - ix0) * math.cos(math.radians((iy0 + iy1) / 2)) / (iy1 - iy0)
        h = INSET_H
        w = h * ratio * maps.FIG_H / maps.FIG_W
        left = 0.012 if "w" in corner else 1 - w - 0.012
        bottom = 0.015 if "s" in corner else 1 - h - 0.015
        x0, x1, y0, y1 = view
        hidden = box(x0 + left * (x1 - x0), y0 + bottom * (y1 - y0),
                     x0 + (left + w) * (x1 - x0), y0 + (bottom + h) * (y1 - y0))
        return (left, bottom, w, h), hidden

    def _corner(self, view, target):
        """日本の図を置く隅。問いの市町村を隠さず、その都道府県をなるべく隠さない所。"""
        best = None
        for corner in ("se", "nw", "sw", "ne"):
            _, hidden = self._inset_rect(corner, view)
            score = self.pref_geom.intersection(hidden).area + (1e6 if target.intersects(hidden) else 0)
            if best is None or score < best[0]:
                best = (score, corner)
        return best[1]

    def _base(self, view, corner):
        key = (view, corner)
        if key in self.figs:
            return self.figs[key]
        fig, ax, extent = maps._figure(*view)
        vbox = box(extent[0], extent[2], extent[1], extent[3])
        prefs = prefectures()
        others = prefs[(prefs.index != self.pref) & prefs.geometry.intersects(vbox)]
        if len(others):
            others.plot(ax=ax, facecolor=OTHER, edgecolor=OTHER_EDGE, linewidth=0.7, aspect=None)
        own = self.own[self.own.geometry.intersects(vbox)]
        own.plot(ax=ax, facecolor=OWN, edgecolor=BORDER, linewidth=0.45, aspect=None)
        rect, _ = self._inset_rect(corner, extent)
        lab = maps._Labeler(fig, ax, avoid=rect)
        area = vbox.area
        for name, geom in sorted(others.geometry.items(), key=lambda kv: -kv[1].intersection(vbox).area):
            seen = geom.intersection(vbox)
            if seen.area / area < 0.012:
                continue
            p = max(_polygons(seen), key=lambda g: g.area).representative_point()
            lab.put(p.x, p.y, name, 9.5, LABEL_OTHER)
        self._inset(fig, rect)
        self.figs[key] = (fig, ax, extent)
        return self.figs[key]

    def _inset(self, fig, rect):
        ax = fig.add_axes(list(rect))
        ax.set_facecolor("#ffffff")
        prefs = prefectures()
        prefs.plot(ax=ax, facecolor="#cfcbbf", edgecolor="none", aspect=None)
        prefs[prefs.index == self.pref].plot(ax=ax, facecolor=TARGET, edgecolor=TARGET, linewidth=0.6, aspect=None)
        x0, x1, y0, y1 = INSET_VIEW
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        ax.set_aspect(1 / math.cos(math.radians((y0 + y1) / 2)), adjustable="box")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_xlabel("")  # geopandas が軸の説明を付けることがあるので消す
        ax.set_ylabel("")
        for sp in ax.spines.values():
            sp.set_edgecolor("#888")
            sp.set_linewidth(0.8)

    def save_wide(self, code, out_path):
        """都道府県の図。code の市町村を赤く塗る。"""
        target = self.own.geometry[code]
        view = self._view(code)
        fig, ax, extent = self._base(view, self._corner(view, target))
        before = len(ax.collections)
        gpd.GeoSeries([target]).plot(ax=ax, facecolor=TARGET, edgecolor=TARGET_EDGE, linewidth=0.6,
                                     zorder=3, aspect=None)
        added = list(ax.collections[before:])
        # 小さくて見つけにくいときは、輪で囲む（離れた部分があるときは、いちばん大きい部分を囲む）
        main = max(_polygons(target), key=lambda g: g.area)
        mx0, my0, mx1, my1 = main.bounds
        if (mx1 - mx0) < (extent[1] - extent[0]) * SMALL_RATIO and (my1 - my0) < (extent[3] - extent[2]) * SMALL_RATIO:
            p = main.representative_point()
            added += ax.plot(p.x, p.y, marker="o", markersize=17, markerfacecolor="none",
                             markeredgecolor=TARGET, markeredgewidth=1.8, zorder=5)
        _save(fig, out_path)
        for a in added:
            a.remove()

    # ---- 拡大図 ----

    def save_zoom(self, code, out_path, label=None):
        """拡大図。code の市町村と周りの市町村を、名前付きで描く。label は { コード: 図に出す名前 }。

        code が政令指定都市の区なら、政令指定都市を区に分けた形で描く（同じ市のほかの区は「北区」のように区の名前だけ）。
        どちらの図でも、政令指定都市の区の境を、市町村の境より細く薄く描く。
        """
        ws = wards()
        is_ward = code in ws.index
        layer = mixed() if is_ward else self.all
        target = layer.geometry[code]
        if is_ward:
            city = ws.city[code]
            label = {**{c: ws.ward[c] for c in ws.index[ws.city == city] if c != code}, **(label or {})}
        x0, y0, x1, y1 = target.bounds
        px = max((x1 - x0) * ZOOM_PAD, 0.01)
        py = max((y1 - y0) * ZOOM_PAD, 0.01)
        x0, x1, y0, y1 = x0 - px, x1 + px, y0 - py, y1 + py
        if y1 - y0 < ZOOM_MIN_DEG:
            cy = (y0 + y1) / 2
            y0, y1 = cy - ZOOM_MIN_DEG / 2, cy + ZOOM_MIN_DEG / 2
        # 島などで周りに何も映らないときは、ほかの市町村が見えるまで視野を広げる（広げても無ければ元のまま）
        cx, cy, w, h = (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0
        for scale in (1.0, 1.6, 2.5, 4.0, 6.0):
            view = maps._fit(cx - w * scale / 2, cx + w * scale / 2, cy - h * scale / 2, cy + h * scale / 2)[:4]
            vbox = box(view[0], view[2], view[1], view[3])
            seen = layer.geometry[layer.geometry.intersects(vbox) & (layer.index != code)]
            if sum(g.intersection(vbox).area for g in seen) >= vbox.area * ZOOM_CONTEXT:
                x0, x1, y0, y1 = view
                break
        fig, ax, extent = maps._figure(x0, x1, y0, y1)
        vbox = box(extent[0], extent[2], extent[1], extent[3])
        near = layer[layer.geometry.intersects(vbox)]
        own, others = near[near.pref == self.pref], near[near.pref != self.pref]
        if len(others):
            others.plot(ax=ax, facecolor=OTHER, edgecolor=OTHER_EDGE, linewidth=0.7, aspect=None)
        cities = self.all[self.all.geometry.intersects(vbox) & (self.all.pref == self.pref)]
        cities.plot(ax=ax, facecolor=OWN, edgecolor="none", aspect=None)
        w_near = ws[ws.geometry.intersects(vbox) & (ws.pref == self.pref)]
        if len(w_near):
            w_near.boundary.plot(ax=ax, color=WARD_EDGE, linewidth=0.5, zorder=1.5, aspect=None)
        cities.boundary.plot(ax=ax, color=BORDER, linewidth=0.6, zorder=1.6, aspect=None)
        prefs = prefectures()
        lines = [g.boundary.intersection(vbox) for g in prefs.geometry[prefs.geometry.intersects(vbox)]]
        # 都道府県境（海岸線は除く: 2つの都道府県が共有する線だけ）
        shared = unary_union([a.intersection(b) for i, a in enumerate(lines) for b in lines[i + 1:]])
        if not shared.is_empty:
            gpd.GeoSeries([shared]).plot(ax=ax, color=PREF_EDGE, linewidth=1.5, zorder=2, aspect=None)
        gpd.GeoSeries([target]).plot(ax=ax, facecolor=TARGET_PALE, edgecolor=TARGET_EDGE, linewidth=1.1,
                                     zorder=3, aspect=None)
        lab = maps._Labeler(fig, ax)
        label = label or {}

        def spot(geom):
            return max(_polygons(geom.intersection(vbox)), key=lambda g: g.area).representative_point()

        p = spot(target)
        lab.put(p.x, p.y, label.get(code, layer.name[code]), 12.5, TARGET_EDGE)
        rest = [(c, g) for c, g in near.geometry.items() if c != code and not c.endswith("?")]
        for c, geom in sorted(rest, key=lambda cg: -cg[1].intersection(vbox).area):
            seen = geom.intersection(vbox)
            if not _polygons(seen):
                continue
            p = spot(geom)
            is_own = near.pref[c] == self.pref
            lab.put(p.x, p.y, label.get(c, near.name[c]), 9 if is_own else 8.5, LABEL if is_own else LABEL_OTHER)
        _save(fig, out_path)
        plt.close(fig)
