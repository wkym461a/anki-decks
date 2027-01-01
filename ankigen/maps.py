"""世界の地図を描く（Natural Earth 1:50m の国境データから）。

- 国の地図（世界の国デッキ）は地形の地図: Natural Earth の地形の画像（Cross Blended Hypso with Shaded Relief and Water、
  パブリックドメイン。乾いた所は茶、湿った所は緑、高い所は白）に、Mapzen Terrain Tiles の標高から作った細かい陰影を軽く重ね、
  国境を黒い線で描く。問いの国は黄色く塗って囲む（2026-12-22 に白地図から替えた。市区町村デッキの日本の地図とそろえる）。
  小さな島国の広域図だけは、島を大きくして描くので地形の画像を使わず、陸を平らな色で塗る。
- 遺産の位置図は白地図のまま。

- 遺産用: 国を薄く塗り、位置に点を打つ。隅に世界全体の小さい図を入れる。
- 国用: 広域図（隅に世界全体の小さい図）と、拡大図（首都の位置の印付き）。広域図は、国名ありと国名なし（問いの面用）の2枚。
  塗っただけでは見えない島や極小国は赤い輪で囲む（広域図に拡大した窓を付ける案は、数が多くて邪魔なのでやめた）。
  小さな島国は、答えの面でまわりの小さい国・地域を点線の輪と名前で示す。
  どちらにも、隣接国（色を少し濃くする）、海・湖・川・山の名前を、重ならない範囲で描き入れる。島国は拡大図だけだと周りに何もなく位置が分からないため、
  広域図は目印が2つ以上入るまで視野を広げる。

経度180度またぎ・海外領土・極小国は、素直に外接する四角を取ると破綻するので個別に扱う。
"""
import io
import math
import urllib.request
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.patheffects as pe  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager as fm  # noqa: E402
from shapely.affinity import scale, translate  # noqa: E402
from shapely.geometry import MultiPolygon, Point, box  # noqa: E402
from shapely.ops import transform, unary_union  # noqa: E402
from shapely.prepared import prep  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
NE_DIR = ROOT / "cache" / "ne50"
NE_URL = "https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_0_countries.zip"
FONT_PATH = ROOT / "assets" / "fonts" / "NotoSansCJK-Regular.ttc"
CODE_COL = "ISO_A2_EH"  # 素の ISO_A2 は係争地域などで "-99" になるため、こちらを使う

SEA, LAND, BORDER = "#eaf2f8", "#f1efe8", "#b0aca0"
LAND_NEAR = "#e2d9c0"       # 隣接国の色（ほかの国より少し濃くして見分ける）
WATER_TEXT, RIVER, PEAK = "#2f6592", "#7fb0d6", "#7a4a1e"
PHYS_URL = "https://naciscdn.org/naturalearth/50m/physical/"
TARGET, TARGET_EDGE, TARGET_PALE = "#d1362f", "#7a1f1a", "#f3c9a8"
# 国の地形の地図の色
T_SEA = "#bad9ed"           # 海と湖（地形の画像の海に近い色）
T_INK = "#262421"           # 国境
T_YELLOW = "#ffd400"        # 問いの国の塗り（半透明で重ねる）
T_RING = "#e0a800"          # 小さい国の輪と、隅の世界図の塗り
T_ISLE_LAND = "#c2d9a4"     # 小さな島国の広域図の陸
HYP_URL = "https://naciscdn.org/naturalearth/50m/raster/HYP_50M_SR_W.zip"
DEM_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
FIG_W, FIG_H, DPI = 5.0, 4.0, 170  # 850×680px。スマホで拡大しても文字が読める細かさ

OUTLIER_DEG = 20.0          # 主要部分からこれ以上離れた部分は飛び地とみなし、視野の計算から外す
LAND_VISIBLE_DEG2 = 0.4     # 周りの陸地がこの面積以上映って初めて「陸地が見える」とみなす
WIDE_MIN_DEG, WIDE_MAX_DEG = 45.0, 150.0
WIDE_MIN_LABELS = 2
LABEL_MIN_RATIO = 0.004     # 視野の面積に対してこの割合以上映る国だけラベルを打つ
LABEL_MAX = 14

_world = None


def world():
    """国境データを読む（無ければ取ってくる）。"""
    global _world
    if _world is None:
        shp = NE_DIR / "ne_50m_admin_0_countries.shp"
        if not shp.exists():
            NE_DIR.mkdir(parents=True, exist_ok=True)
            zpath = NE_DIR.parent / "ne50.zip"
            req = urllib.request.Request(NE_URL, headers={"User-Agent": "anki-deck-builder/0.1"})
            with urllib.request.urlopen(req, timeout=120) as res:
                zpath.write_bytes(res.read())
            zipfile.ZipFile(zpath).extractall(NE_DIR)
        _world = gpd.read_file(shp)
    return _world


_world10 = None
NE10_URL = "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_0_countries.zip"


def world10():
    """縮尺1:1000万の国境データ（寄った図用。形が細かい）。無ければ取ってくる。"""
    global _world10
    if _world10 is None:
        d = ROOT / "cache" / "ne10" / "ne_10m_admin_0_countries"
        shp = d / "ne_10m_admin_0_countries.shp"
        if not shp.exists():
            d.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(NE10_URL, headers={"User-Agent": "anki-deck-builder/0.1 (study deck generator)"})
            with urllib.request.urlopen(req, timeout=300) as res:
                zipfile.ZipFile(io.BytesIO(res.read())).extractall(d)
        _world10 = gpd.read_file(shp)
    return _world10


def jp_font():
    if not FONT_PATH.exists():
        print(f"[warn] 日本語フォントが無いので地図のラベルを省く: {FONT_PATH}（README 参照）")
        return None
    return fm.FontProperties(fname=str(FONT_PATH))


# ---- 視野の計算 ----

def _parts(geom):
    return list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]


def _angular_dx(x1, x2):
    d = abs(x1 - x2) % 360
    return min(d, 360 - d)


def shift_lon(geom, ref_x):
    """ref_x から見て遠回りになる経度を ±360 して、同じ経度の並びにそろえる。"""
    def shift(x, y, z=None):
        if x - ref_x > 180:
            return (x - 360, y)
        if ref_x - x > 180:
            return (x + 360, y)
        return (x, y)
    return transform(shift, geom)


def zoom_geometry(geom):
    """(視野の計算用, 描画用の全部分, 経度をずらしたか, 主要部分) を返す。"""
    parts = _parts(geom)
    if len(parts) == 1:
        return geom, geom, False, geom
    main = max(parts, key=lambda p: p.area)
    mcx = main.centroid.x
    shifted = any(_angular_dx(p.centroid.x, mcx) > 90 for p in parts)
    if shifted:
        parts = [shift_lon(p, mcx) for p in parts]
        main = max(parts, key=lambda p: p.area)
    mcx, mcy = main.centroid.x, main.centroid.y
    close = [p for p in parts
             if abs(p.centroid.x - mcx) < OUTLIER_DEG and abs(p.centroid.y - mcy) < OUTLIER_DEG] or [main]
    zoom = MultiPolygon(close) if len(close) > 1 else close[0]
    full = MultiPolygon(parts) if len(parts) > 1 else parts[0]
    return zoom, full, shifted, main


def _padded(bounds, scale=1.0, min_pad_x=3.0, min_pad_y=2.0):
    minx, miny, maxx, maxy = bounds
    pad_x = max((maxx - minx) * 0.3, min_pad_x) * scale
    pad_y = max((maxy - miny) * 0.3, min_pad_y) * scale
    return minx - pad_x, maxx + pad_x, miny - pad_y, maxy + pad_y


def _extent_with_context(gdf, code, zoom_geom):
    """孤立した島国でも、周りに陸地が映るまで段階的に視野を広げる。"""
    others = gdf[gdf[CODE_COL].str.upper() != code.upper()]
    scale = 1.0
    x0, x1, y0, y1 = _padded(zoom_geom.bounds, scale)
    for _ in range(10):
        view = box(x0, y0, x1, y1)
        near = others[others.geometry.intersects(view)]
        if any(g.intersection(view).area > LAND_VISIBLE_DEG2 for g in near.geometry):
            break
        if (x1 - x0) > 100 or (y1 - y0) > 100:
            break
        scale *= 1.7
        x0, x1, y0, y1 = _padded(zoom_geom.bounds, scale)
    return x0, x1, y0, y1


def _widen(x0, x1, y0, y1, min_width):
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = max(x1 - x0, min_width), max(y1 - y0, min_width * 0.7)
    return cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2


def _lat_stretch(y0, y1):
    """緯度が高いほど横につぶれて見えるのを直す倍率（中心の緯度で決める）。"""
    mid = max(-70.0, min(70.0, (y0 + y1) / 2))
    return 1 / math.cos(math.radians(mid))


def _fit(x0, x1, y0, y1, want=FIG_W / FIG_H):
    """図の縦横比（既定は FIG_W:FIG_H）に合うように、足りない側の視野を広げる。"""
    y0, y1 = max(y0, -89.0), min(y1, 89.0)
    stretch = _lat_stretch(y0, y1)
    w, h = x1 - x0, (y1 - y0) * stretch
    if w / h < want:
        cx, w = (x0 + x1) / 2, h * want
        x0, x1 = cx - w / 2, cx + w / 2
    else:
        cy, h = (y0 + y1) / 2, w / want / stretch
        y0, y1 = cy - h / 2, cy + h / 2
    return x0, x1, y0, y1, stretch


# ---- 描画 ----

def _figure(x0, x1, y0, y1, height=FIG_H):
    x0, x1, y0, y1, stretch = _fit(x0, x1, y0, y1, FIG_W / height)
    fig = plt.figure(figsize=(FIG_W, height), dpi=DPI)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect(stretch, adjustable="box")
    ax.set_autoscale_on(False)  # 国を描き足しても視野が動かないようにする
    ax.set_facecolor(SEA)
    ax.axis("off")
    return fig, ax, (x0, x1, y0, y1)


def _save(fig, out_path):
    if str(out_path).endswith(".webp"):   # 地形の地図は WebP（PNG だと大きい）
        fig.savefig(out_path, facecolor=SEA, pil_kwargs={"quality": 75, "method": 6})
    else:
        fig.savefig(out_path, facecolor=SEA)
    plt.close(fig)


def _shifted_world(gdf, ref_x):
    return gdf.assign(geometry=gdf.geometry.apply(
        lambda g: shift_lon(g, ref_x) if g is not None else g))


def _labels(gdf, skip_codes, names_ja, view_extent):
    """視野に十分な面積が映っていて日本語名が分かる国を、面積の大きい順に返す。"""
    x0, x1, y0, y1 = view_extent
    view = box(x0, y0, x1, y1)
    view_area = (x1 - x0) * (y1 - y0)
    out = []
    for code, geom in zip(gdf[CODE_COL], gdf.geometry):
        code = (code or "").lower()
        if code in skip_codes or geom is None or code not in names_ja:
            continue
        try:
            clipped = geom.intersection(view)
        except Exception:
            continue
        if clipped.is_empty or clipped.area < view_area * LABEL_MIN_RATIO:
            continue
        out.append((clipped.area, names_ja[code], clipped.representative_point()))
    return sorted(out, key=lambda t: -t[0])


def _draw_labels(ax, labels, font, avoid=None):
    """avoid は (左, 下, 幅, 高さ) を図全体に対する割合で表した四角。その中にはラベルを打たない。"""
    if font is None:
        return
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    mx, my = (x1 - x0) * 0.07, (y1 - y0) * 0.05
    for _, text, pt in labels[:LABEL_MAX]:
        if not (x0 + mx < pt.x < x1 - mx and y0 + my < pt.y < y1 - my):
            continue  # 端に近いラベルは文字が切れるので打たない
        fx, fy = (pt.x - x0) / (x1 - x0), (pt.y - y0) / (y1 - y0)
        if avoid and avoid[0] - 0.05 < fx < avoid[0] + avoid[2] + 0.05 \
                and avoid[1] - 0.03 < fy < avoid[1] + avoid[3] + 0.03:
            continue  # 世界図の下に隠れるラベルは打たない
        ax.text(pt.x, pt.y, text, fontproperties=font, fontsize=8.5, color="#555",
                ha="center", va="center", zorder=4,
                path_effects=[pe.withStroke(linewidth=2.2, foreground="#fff")])


def _inset_rect(lon, lat, extent):
    """隅に入れる世界図の場所（図全体に対する割合）。対象から遠い隅を選ぶ。"""
    x0, x1, y0, y1 = extent
    fx, fy = (lon - x0) / (x1 - x0), (lat - y0) / (y1 - y0)
    w, h = 0.40, 0.40 * (FIG_W / FIG_H) / 2  # 世界図は横2:縦1
    left = 0.015 if fx > 0.5 else 1 - w - 0.015
    bottom = 0.02 if fy > 0.5 else 1 - h - 0.02
    return left, bottom, w, h


_world_wrap = None


def _wrapped(geoms):
    """形を経度方向に3つ並べる（−360・0・+360）。世界図をどの経度で切っても欠けないようにする。"""
    return gpd.GeoSeries([g for dx in (-360, 0, 360) for g in geoms.translate(xoff=dx) if g is not None])


def _inset_world(fig, rect, lon, lat, highlight=None):
    """隅に世界全体の小さい図を重ね、今の位置に点を打つ。

    世界図は、今の位置が左右の中央に来るように切る（ヨーロッパ中心で固定すると、
    太平洋の国が端に寄り、まわりの陸地とのつながりが分からないため）。
    highlight は国コード。渡すと点の代わりにその国を塗り、小さい国は輪で囲む。
    """
    global _world_wrap
    if _world_wrap is None:
        _world_wrap = _wrapped(world().geometry)
    ax = fig.add_axes(list(rect))
    ax.set_facecolor("#ffffff")
    _world_wrap.plot(ax=ax, facecolor="#cfcbbf", edgecolor="none", aspect=None)
    small = True
    if highlight is not None:
        # 経度をずらす前の元の形を使う（3つ並べるので、どこで切っても全部の部分が映る）
        row = world()[world()[CODE_COL].str.upper() == highlight.upper()]
        _wrapped(row.geometry).plot(ax=ax, facecolor=T_RING, edgecolor="none", aspect=None, zorder=3)
        main = max(_parts(row.geometry.iloc[0]), key=lambda g: g.area)
        bx0, by0, bx1, by1 = main.bounds
        small = (bx1 - bx0) < 8 and (by1 - by0) < 8  # 世界図は1度が約1ピクセル
    wlon = ((lon + 180) % 360) - 180
    ax.set_xlim(wlon - 180, wlon + 180)
    ax.set_ylim(-90, 90)
    if highlight is None:
        ax.plot(wlon, lat, marker="o", markersize=5, markerfacecolor=TARGET,
                markeredgecolor="#fff", markeredgewidth=0.8, zorder=5)
    elif small:
        # 小さい国は塗りだけだと見えないので、輪で囲んで場所を示す
        ax.plot(wlon, lat, marker="o", markersize=11, markerfacecolor="none",
                markeredgecolor=T_INK, markeredgewidth=1.3, zorder=5)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_xlabel("")  # geopandas が軸の説明を付けることがあるので消す
    ax.set_ylabel("")
    for sp in ax.spines.values():
        sp.set_edgecolor("#888")
        sp.set_linewidth(0.8)


def _site_view(points, codes):
    """遺産の位置図の視野。(plot_gdf, 所在国の行, 経度をそろえた points, 視野, 図の高さ, 経度の基準) を返す。"""
    gdf = world()
    codes = [c.lower() for c in codes]
    lon0, lat0 = points[0]
    plot_gdf, countries = gdf, gdf[gdf[CODE_COL].str.lower().isin(codes)]

    extent, height = None, FIG_H
    if len(codes) == 1 and not countries.empty:
        zoom, _, shifted, _ = zoom_geometry(countries.geometry.iloc[0])
        if shifted:
            plot_gdf = _shifted_world(gdf, zoom.centroid.x)
            countries = plot_gdf[plot_gdf[CODE_COL].str.lower().isin(codes)]
        ref_x = zoom.centroid.x
        points = [(x - 360 if x - ref_x > 180 else x + 360 if ref_x - x > 180 else x, y)
                  for x, y in points]
        lon0, lat0 = points[0]
        # 本土から遠い点（海外領土の遺産など）は、国の全景ではなく点のまわりを映す
        zx0, zy0, zx1, zy1 = zoom.bounds
        if zx0 - OUTLIER_DEG <= lon0 <= zx1 + OUTLIER_DEG and zy0 - OUTLIER_DEG <= lat0 <= zy1 + OUTLIER_DEG:
            x0, x1, y0, y1 = _extent_with_context(plot_gdf, codes[0], zoom)
            near = [(x, y) for x, y in points
                    if zx0 - OUTLIER_DEG <= x <= zx1 + OUTLIER_DEG and zy0 - OUTLIER_DEG <= y <= zy1 + OUTLIER_DEG]
            xs, ys = [p[0] for p in near], [p[1] for p in near]
            extent = (min(x0, min(xs) - 2), max(x1, max(xs) + 2),
                      min(y0, min(ys) - 2), max(y1, max(ys) + 2))
    if extent is None:
        # 複数の国にまたがる遺産、または本土から離れた遺産: 点の集まりを映す
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        if max(xs) - min(xs) > 180:  # 世界中に散らばる（ル・コルビュジエなど）: 世界全体
            extent, height = (-170, 190, -58, 84), 2.2  # 世界図は横長にする
        else:
            extent = _widen(*_padded((min(xs), min(ys), max(xs), max(ys))), min_width=30)
    ref_x = plot_gdf is not gdf and zoom.centroid.x or None
    return plot_gdf, countries, points, extent, height, ref_x


def render_site(points, codes, names_ja, out_path):
    """遺産の位置図（白地図。2026-12-22 まで使っていたもの）。points は [(経度, 緯度)]、codes は所在国の ISO コード。"""
    codes = [c.lower() for c in codes]
    plot_gdf, countries, points, extent, height, _ = _site_view(points, codes)
    lon0, lat0 = points[0]
    fig, ax, extent = _figure(*extent, height=height)
    plot_gdf.plot(ax=ax, facecolor=LAND, edgecolor=BORDER, linewidth=0.4, aspect=None)
    if not countries.empty:
        countries.plot(ax=ax, facecolor=TARGET_PALE, edgecolor="#a0795c", linewidth=0.6, zorder=2, aspect=None)
    inset = _inset_rect(lon0, lat0, extent) if extent[1] - extent[0] < 200 else None
    _draw_labels(ax, _labels(plot_gdf, set(codes), names_ja, extent), jp_font(), avoid=inset)
    size = 8 if len(points) == 1 else 5
    for x, y in points:
        ax.plot(x, y, marker="o", markersize=size, markerfacecolor=TARGET,
                markeredgecolor="#fff", markeredgewidth=1.0, zorder=6)
    if inset:
        _inset_world(fig, inset, lon0, lat0)
    _save(fig, out_path)


# ---- 地理の注記（隣接国・海・湖・川・山） ----
#
# 載せるものは Natural Earth の「重要さの順位（scalerank。小さいほど重要）」で絞り、
# 文字は重要な順に置いていく。先に置いた文字や印と重なるものは載せない（つぶれるのを防ぐ）。

_layers = {}

# 載せる山。Natural Earth の順位は世界地理での重要さと合わないので、名前で選ぶ。
# PEAKS_MAJOR は世界の最高峰・各大陸の最高峰など（広域図にも載せる）、
# PEAKS_MINOR は地域を代表する山（拡大図と、その国の中にあるときの広域図に載せる）。
PEAKS_MAJOR = {"エベレスト", "K2", "アコンカグア", "デナリ", "キリマンジャロ", "エルブルス山", "モンブラン",
               "コジオスコ", "プンチャック・ジャヤ", "ヴィンソン・マシフ", "富士山"}
PEAKS_MINOR = {"ケニア山", "スタンリー山", "チンボラソ", "キナバル山", "ツブカル山", "ラス・ダシャン山",
               "タバナントレニャナ山", "ボリバル山", "ホイットニー山", "エルバート山", "ベルーハ山",
               "クリュチェフスカヤ山", "イスモイル・ソモニ峰", "ナンダ・デヴィ山", "ミニヤコンカ", "ダウラギリ"}
# Natural Earth の 1:50m に入っていない山（名前, 標高, 経度, 緯度, 主要かどうか）
EXTRA_PEAKS = [
    ("富士山", 3776, 138.7274, 35.3606, True),
    ("カンチェンジュンガ", 8586, 88.1470, 27.7030, False),
    ("アララト山", 5137, 44.2983, 39.7019, False),
    ("ダマーヴァンド山", 5609, 52.1090, 35.9550, False),
    ("ポベーダ山", 7439, 80.1300, 42.0300, False),
    ("アオラキ／クック山", 3724, 170.1420, -43.5950, False),
    ("白頭山", 2744, 128.0550, 41.9930, False),
    ("玉山", 3952, 120.9570, 23.4700, False),
    ("ファンシーパン山", 3147, 103.7750, 22.3030, False),
    ("ローガン山", 5959, -140.4050, 60.5670, False),
    ("オリサバ山", 5636, -97.2680, 19.0300, False),
    ("ワスカラン", 6768, -77.6040, -9.1220, False),
    ("マウナ・ケア", 4207, -155.4680, 19.8210, False),
    ("テイデ山", 3715, -16.6420, 28.2720, False),
    ("オリンポス山", 2917, 22.3500, 40.0900, False),
    ("カメルーン山", 4095, 9.1700, 4.2030, False),
]
# 川の名前のうち、河口の分流など細かすぎるもの
_RIVER_SKIP = ("支流", "プロトカ", "ブランチ", "運河",
               # 大河の上流部だけに付いた別名（本流の名前で十分なので載せない）
               "沱沱河", "通天河", "金沙江", "センゲ川", "マクアン川", "ヤルン川", "カゲラ川", "ウカヤリ川",
               "ルアラバ川", "ザ川", "ンマイ川", "イデル川", "ボルチャ川", "小アバイ川", "アルグン川")


def layer(name):
    """Natural Earth の自然地理のデータを読む（無ければ取ってくる）。列名は小文字にそろえる。"""
    if name not in _layers:
        d = ROOT / "cache" / name
        shp = d / f"{name}.shp"
        if not shp.exists():
            d.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(PHYS_URL + name + ".zip", headers={"User-Agent": "anki-deck-builder/0.1"})
            with urllib.request.urlopen(req, timeout=120) as res:
                (d / "src.zip").write_bytes(res.read())
            zipfile.ZipFile(d / "src.zip").extractall(d)
        g = gpd.read_file(shp)
        g.columns = [c if c == "geometry" else c.lower() for c in g.columns]
        g = g[g.geometry.notna()]
        _layers[name] = g
    return _layers[name]


class _Labeler:
    """文字を、先に置いたものと重ならない場所にだけ置く。"""

    def __init__(self, fig, ax, avoid=None):
        self.ax, self.font = ax, jp_font()
        ax.apply_aspect()
        self.renderer = fig.canvas.get_renderer()
        w, h = fig.get_size_inches() * fig.dpi
        self.limit = (5, 5, w - 5, h - 5)
        self.boxes = []
        self.dark = None  # 濃い色で塗った範囲（対象の国）
        self.hide = None  # 文字を受け取り、真なら置かない（問いの地図で、答えを含む名前を出さない）
        if avoid:  # 隅の世界図の下には置かない
            l, b, aw, ah = avoid
            self.boxes.append((l * w - 4, b * h - 4, (l + aw) * w + 4, (b + ah) * h + 4))

    def block(self, x, y, r=7):
        """印（首都や山の位置）の上に文字が重ならないよう、場所を取っておく。"""
        px, py = self.ax.transData.transform((x, y))
        self.boxes.append((px - r, py - r, px + r, py + r))

    def unblock(self, x, y, r=7):
        """block で取っておいた場所を空ける。"""
        px, py = self.ax.transData.transform((x, y))
        b = (px - r, py - r, px + r, py + r)
        if b in self.boxes:
            self.boxes.remove(b)

    def put(self, x, y, text, size, color, ha="center", va="center", dx=0, dy=0, fill=None, keep_off=None):
        """fill を渡すと、文字をその色の札に載せる（島の色と同じ色の札にして、どの島の名前かを示す）。

        keep_off（地図の座標の形）を渡すと、それに重なる場所には置かない。
        """
        if self.font is None or (self.hide is not None and self.hide(text)):
            return False
        # 赤く塗った国の上では色文字が読みにくいので、白い文字を色でふち取る
        on_dark = self.dark is not None and self.dark.intersects(box(x - 1e-6, y - 1e-6, x + 1e-6, y + 1e-6))
        fg, edge = ("#fff", color) if on_dark else (color, "#fff")
        t = self.ax.annotate(
            text, (x, y), xytext=(dx, dy), textcoords="offset points", annotation_clip=False,
            fontproperties=self.font, fontsize=size, color=fg, ha=ha, va=va, zorder=9,
            path_effects=[] if fill else [pe.withStroke(linewidth=2.6 if on_dark else 2.4, foreground=edge)])
        if fill:
            t.set_color(color)
            t.set_bbox({"boxstyle": "round,pad=0.18", "facecolor": fill, "edgecolor": "#8f8873", "linewidth": 0.5})
        bb = t.get_window_extent(self.renderer)
        r = (bb.x0 - 3, bb.y0 - 2, bb.x1 + 3, bb.y1 + 2)
        inside = r[0] >= self.limit[0] and r[1] >= self.limit[1] \
            and r[2] <= self.limit[2] and r[3] <= self.limit[3]
        clash = any(r[0] < o[2] and o[0] < r[2] and r[1] < o[3] and o[1] < r[3] for o in self.boxes)
        if inside and not clash and keep_off is not None:
            (ax0, ay0), (ax1, ay1) = self.ax.transData.inverted().transform([(r[0], r[1]), (r[2], r[3])])
            clash = keep_off.intersects(box(ax0, ay0, ax1, ay1))
        if not inside or clash:
            t.remove()
            return False
        self.boxes.append(r)
        self.last = r
        return True

    def put_clear(self, x, y, text, size, color, fill, keep_off):
        """札を、keep_off（島）を隠さない場所のうち、点にいちばん近い所に置く。離れたら、点から細い線を引く。

        どこにも置けなければ、島に重なってもよいことにして点のそばに置く。
        """
        d = 0.71
        for gap in (6, 11, 17, 24, 32, 42):
            for ha, va, dx, dy in (("left", "center", gap, 0), ("right", "center", -gap, 0),
                                   ("center", "bottom", 0, gap), ("center", "top", 0, -gap),
                                   ("left", "bottom", gap * d, gap * d), ("left", "top", gap * d, -gap * d),
                                   ("right", "bottom", -gap * d, gap * d), ("right", "top", -gap * d, -gap * d)):
                if self.put(x, y, text, size, color, ha, va, dx, dy, fill=fill, keep_off=keep_off):
                    if gap > 11:  # 離れた札は、どの島のものか分かるように線でつなぐ
                        inv = self.ax.transData.inverted()
                        r = self.last
                        px, py = self.ax.transData.transform((x, y))
                        ex, ey = inv.transform((min(max(px, r[0]), r[2]), min(max(py, r[1]), r[3])))
                        self.ax.plot([x, ex], [y, ey], color="#6f6a5c", linewidth=0.7, zorder=8.5, solid_capstyle="round")
                    return True
        return self.put_beside(x, y, text, size, color, gap=6, fill=fill)

    def put_beside(self, x, y, text, size, color, gap=6, fill=None):
        """点のまわり（右、左、上、下の順）で、空いている所に置く。"""
        for ha, va, dx, dy in (("left", "center", gap, 0), ("right", "center", -gap, 0),
                               ("center", "bottom", 0, gap), ("center", "top", 0, -gap)):
            if self.put(x, y, text, size, color, ha, va, dx, dy, fill=fill):
                return True
        return False


def _in_view(gdf, view, ref_x=None):
    """視野にかかる行だけを取り出し、視野で切り取った形（clip 列）を付ける。"""
    if ref_x is not None:
        gdf = gdf.assign(geometry=gdf.geometry.apply(lambda g: shift_lon(g, ref_x)))
        # 経度をそろえるときに裂けた形は除く（頂点ごとに動かすので、切れ目をまたぐ川は視野を横切る直線になり、
        # 切れ目をまたぐ海は視野の全体を覆って、関係のない海の名前が対象の国の上に出る）
        gdf = _keep(gdf, [g.bounds[2] - g.bounds[0] <= (180 if "Line" in g.geom_type else 300) for g in gdf.geometry])
    hit = gdf[gdf.geometry.intersects(view)].copy()
    clips = []
    for g in hit.geometry:
        try:
            clips.append(g.intersection(view))
        except Exception:
            clips.append(None)
    hit["clip"] = clips
    return _keep(hit, [c is not None and not c.is_empty for c in clips])


def _keep(df, flags):
    """flags が真の行だけ残す（0行でも列が消えないようにする）。"""
    return df.loc[np.array(list(flags), dtype=bool)]


def _annotate(fig, ax, plot_gdf, code, names_ja, extent, target, ref_x, detail, avoid=None, labeler=None,
              names=True):
    """国の地図に、隣接国・海・湖・川・山を描き入れる。

    detail が False なら広域図（世界的に重要なものだけ）、True なら拡大図（やや細かいものまで）。
    names が False なら、文字は海の名前だけにする（問いの面の地図。国名や山・川の名前は答えの手がかりになる）。
    """
    x0, x1, y0, y1 = extent
    view = box(x0, y0, x1, y1)
    view_area = (x1 - x0) * (y1 - y0)
    lab = labeler or _Labeler(fig, ax, avoid)
    lab.dark = target
    near = target.buffer(0.15)
    seen = set()

    # 隣接国は塗り分けない（地形の地図では、国境の線で見分ける。2026-12-22 に白地図から替えた）。名前を置く順番には使う
    others = plot_gdf[(plot_gdf[CODE_COL].str.lower() != code.lower()) & plot_gdf.geometry.intersects(view)]
    is_neighbor = others.geometry.intersects(near)

    # 湖は海と同じ色で抜く（国の形の上にも重ねる）
    lakes = _in_view(layer("ne_50m_lakes"), view, ref_x)
    lakes = _keep(lakes, [c.area > view_area * 0.0002 for c in lakes["clip"]])
    if not lakes.empty:
        lakes.plot(ax=ax, facecolor=T_SEA, edgecolor=RIVER, linewidth=0.3, aspect=None, zorder=3.5)

    # 川
    rivers = _in_view(layer("ne_50m_rivers_lake_centerlines"), view, ref_x)
    rivers = rivers[rivers["name_ja"].notna() & (rivers["scalerank"] <= (5 if detail else 4))]
    rivers = _keep(rivers, [not any(k in n for k in _RIVER_SKIP) for n in rivers["name_ja"]])
    river_list = []
    for name, grp in rivers.groupby("name_ja"):
        geom = grp["clip"].union_all() if hasattr(grp["clip"], "union_all") else gpd.GeoSeries(list(grp["clip"])).union_all()
        if geom.length < (x1 - x0) * 0.06:
            continue  # 視野の端をかすめるだけの川は載せない
        river_list.append((not geom.intersects(near), int(grp["scalerank"].min()), -geom.length, name, geom))
    river_list.sort(key=lambda t: t[:3])
    river_list = river_list[:5 if detail else 3]
    for _, _, _, _, geom in river_list:
        gpd.GeoSeries([geom]).plot(ax=ax, color=RIVER, linewidth=0.9, aspect=None, zorder=3.6)

    # 山（世界や大陸を代表する山ほど順位が小さい）
    peaks = layer("ne_50m_geography_regions_elevation_points")
    peaks = peaks[(peaks["featurecla"] == "mountain") & peaks["name_ja"].notna()]
    peak_list = [(1 if n in PEAKS_MAJOR else 2, n, float(e), g.x, g.y)
                 for n, e, g in zip(peaks["name_ja"], peaks["elevation"], peaks.geometry)
                 if n in PEAKS_MAJOR or n in PEAKS_MINOR]
    peak_list += [(1 if major else 2, n, e, x, y) for n, e, x, y, major in EXTRA_PEAKS]
    cands = []
    for rank, name, elev, px, py in peak_list:
        if ref_x is not None:
            px = px - 360 if px - ref_x > 180 else px + 360 if ref_x - px > 180 else px
        if not (x0 < px < x1 and y0 < py < y1):
            continue
        inside = near.intersects(box(px - 0.01, py - 0.01, px + 0.01, py + 0.01))
        if rank == 1 or detail or inside:
            cands.append((not inside, rank, -elev, name, elev, px, py))
    cands.sort()
    peak_draw = cands[:2 if not detail else 3]

    # ここから文字。重要な順に置く
    def countries(only_neighbors, size, color, limit, min_ratio):
        rows = others[is_neighbor] if only_neighbors else others[~is_neighbor]
        items = []
        for c, g in zip(rows[CODE_COL], rows.geometry):
            c = (c or "").lower()
            if c not in names_ja or names_ja[c] in seen:
                continue
            clip = g.intersection(view)
            if clip.is_empty or clip.area < view_area * min_ratio:
                continue
            items.append((clip.area, names_ja[c], clip))
        n = 0
        for _, name, clip in sorted(items, key=lambda t: -t[0]):
            if n >= limit:
                break
            pts = [clip.representative_point()]
            biggest = max(_parts(clip), key=lambda q: q.area) if clip.geom_type == "MultiPolygon" else clip
            pts.append(biggest.representative_point())
            placed = any(lab.put(p.x, p.y, name, size, color) for p in pts)
            if not placed and only_neighbors:  # 隣接国は、形の中に置けなければすぐ横に置く
                placed = lab.put_beside(pts[-1].x, pts[-1].y, name, size - 1, color, gap=7)
            if placed:
                seen.add(name)
                n += 1

    def seas():
        marine = _in_view(layer("ne_50m_geography_marine_polys"), view, ref_x)
        marine = marine[marine["name_ja"].notna() & ~marine["featurecla"].isin(["river", "reef"])]
        items = []
        # 問いの面では、答えの国名が入った海の名前（日本海、メキシコ湾、モザンビーク海峡など）を出さない
        answer = "" if names else names_ja.get(code.lower(), names_ja.get(code, ""))
        for name, rank, clip in zip(marine["name_ja"], marine["scalerank"], marine["clip"]):
            if answer and answer in name:
                continue
            touch = clip.intersects(near)
            ok = rank <= (4 if detail else 2) or (touch and rank <= (5 if detail else 3))
            if not ok or clip.area < view_area * 0.004:
                continue
            items.append((not touch, int(rank), -clip.area, name, clip))
        n = 0
        for _, rank, _, name, clip in sorted(items, key=lambda t: t[:3]):
            if n >= (6 if detail else 5) or name in seen:
                continue
            p = clip.representative_point()
            if lab.put(p.x, p.y, name, 9 if rank == 0 else 8, WATER_TEXT):
                seen.add(name)
                n += 1

    def lake_names():
        items = []
        for name, clip in zip(lakes["name_ja"], lakes["clip"]):
            if not isinstance(name, str):
                continue
            touch = clip.intersects(near)
            if clip.area >= view_area * (0.0015 if touch else 0.004):
                items.append((not touch, -clip.area, name, clip))
        n = 0
        for _, _, name, clip in sorted(items, key=lambda t: t[:2]):
            if n >= (4 if detail else 2) or name in seen:
                continue
            p = clip.representative_point()
            if lab.put(p.x, p.y, name, 7, WATER_TEXT):
                seen.add(name)
                n += 1

    def peak_names(major):
        for _, rank, _, name, elev, px, py in peak_draw:
            if (rank == 1) != major or name in seen:
                continue
            if lab.put_beside(px, py, f"{name} {int(elev):,}m", 7.5, PEAK, gap=5):
                ax.plot(px, py, marker="^", markersize=6, markerfacecolor=PEAK,
                        markeredgecolor="#fff", markeredgewidth=0.7, zorder=8)
                lab.block(px, py, 6)
                seen.add(name)

    def range_names():
        regions = _in_view(layer("ne_50m_geography_regions_polys"), view, ref_x)
        regions = regions[(regions["featurecla"] == "Range/mtn") & regions["name_ja"].notna()]
        items = []
        for name, rank, clip in zip(regions["name_ja"], regions["scalerank"], regions["clip"]):
            touch = clip.intersects(near)
            if rank <= (2 if detail else 1) or (touch and rank <= (3 if detail else 2)):
                if clip.area >= view_area * 0.002:
                    items.append((not touch, int(rank), -clip.area, name, clip))
        n = 0
        for _, _, _, name, clip in sorted(items, key=lambda t: t[:3]):
            if n >= (3 if detail else 2) or name in seen:
                continue
            p = clip.representative_point()
            if lab.put(p.x, p.y, name, 7.5, PEAK):
                seen.add(name)
                n += 1

    def river_names():
        for _, _, _, name, geom in river_list:
            line = max(_parts2(geom), key=lambda q: q.length)
            for frac in (0.5, 0.35, 0.65, 0.2, 0.8):
                p = line.interpolate(frac, normalized=True)
                if lab.put(p.x, p.y, name, 7, WATER_TEXT, va="bottom", dy=2):
                    break

    # 世界や大陸の最高峰は場所が1点に決まるので最初に置く（国名は置き場所に融通がきく）
    if not names:
        seas()
        return lab
    peak_names(True)
    countries(True, 9, "#3a3a3a", 14, 0.0)        # 隣接国
    seas()
    peak_names(False)
    countries(False, 7.5, "#8a8a8a", 5 if detail else 9, 0.012 if detail else 0.004)
    range_names()
    lake_names()
    river_names()
    return lab


def _parts2(geom):
    """線の集まりを1本ずつに分ける。"""
    return list(geom.geoms) if hasattr(geom, "geoms") else [geom]


def _prepare_country(code):
    gdf = world()
    row = gdf[gdf[CODE_COL].str.upper() == code.upper()]
    if row.empty:
        return None
    zoom, full, shifted, main = zoom_geometry(row.geometry.iloc[0])
    plot_gdf = _shifted_world(gdf, zoom.centroid.x) if shifted else gdf
    return zoom, full, main, plot_gdf, (zoom.centroid.x if shifted else None)


SMALL_PX = 12               # 島や国土の差し渡しがこれより小さいと、塗っただけでは見えないので赤い輪で囲む


def _px_per_deg(ax):
    ax.apply_aspect()
    (ax0, ay0), (ax1, ay1) = ax.transData.transform([(0, 0), (1, 1)])
    return ax1 - ax0, ay1 - ay0


def _size_px(ax, geom):
    dx, dy = _px_per_deg(ax)
    x0, y0, x1, y1 = geom.bounds
    return max((x1 - x0) * dx, (y1 - y0) * dy)


_hyp = None
_dem = {}


def _hyp_image():
    """Natural Earth の地形の画像（10800×5400、経度・緯度そのままの図法）。無ければ取ってくる（約100MB）。"""
    global _hyp
    if _hyp is None:
        d = ROOT / "cache" / "ne_hyp"
        tif = d / "HYP_50M_SR_W.tif"
        if not tif.exists():
            d.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(HYP_URL, headers={"User-Agent": "anki-deck-builder/0.1"})
            with urllib.request.urlopen(req, timeout=600) as res:
                (d / "src.zip").write_bytes(res.read())
            zipfile.ZipFile(d / "src.zip").extractall(d)
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None
        _hyp = np.asarray(Image.open(tif).convert("RGB"), dtype=np.float32) / 255
    return _hyp


def _dem_tile(z, x, y):
    x %= 2 ** z
    if (z, x, y) not in _dem:
        path = ROOT / "cache" / "geography_dem" / f"{z}_{x}_{y}.png"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(DEM_URL.format(z=z, x=x, y=y), headers={"User-Agent": "anki-deck-builder/0.1"})
            for attempt in range(5):
                try:
                    data = urllib.request.urlopen(req, timeout=120).read()
                    break
                except OSError:
                    if attempt == 4:
                        raise
                    import time
                    time.sleep(10 * (attempt + 1))
            path.write_bytes(data)
        from PIL import Image
        a = np.asarray(Image.open(path).convert("RGB"), dtype=np.float64)
        _dem[(z, x, y)] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    return _dem[(z, x, y)]


def _elevation(lon, lat, z):
    n = 2 ** z
    lat = np.clip(lat, -85, 85)
    fx = (lon + 180) / 360 * n
    fy = (1 - np.arcsinh(np.tan(np.radians(lat))) / math.pi) / 2 * n
    tx, ty = np.floor(fx).astype(int), np.clip(np.floor(fy).astype(int), 0, n - 1)
    px = np.clip(((fx - tx) * 256).astype(int), 0, 255)
    py = np.clip(((fy - ty) * 256).astype(int), 0, 255)
    out = np.zeros(lon.shape)
    for x, y in set(zip(tx.ravel().tolist(), ty.ravel().tolist())):
        m = (tx == x) & (ty == y)
        out[m] = _dem_tile(z, x, y)[py[m], px[m]]
    return out


def _terrain(ax, plot_gdf, fill_sea_color=False):
    """視野いっぱいに地形の画像を敷く。陸は国境データの陸地だけ（海は T_SEA）。

    fill_sea_color: 小さな島国の図のように、島を大きく描いて陸の形が地形の画像とずれるとき。
    陸なのに画像では海の色の所を、低地の色（T_ISLE_LAND）にする。
    """
    import shapely
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    w, h = int(FIG_W * DPI), int(FIG_H * DPI)
    LO, LA = np.meshgrid(np.linspace(x0, x1, w), np.linspace(y1, y0, h))
    lon = ((LO + 180) % 360) - 180
    vb = box(x0, y0, x1, y1)
    land = unary_union([g.intersection(vb) for g in plot_gdf.geometry if g is not None and g.intersects(vb)])
    on = shapely.contains_xy(land, LO, LA)
    # 細かい陰影（Mapzen の標高から。広い図ほど起伏を強めに）
    deg_px = (x1 - x0) / w
    z = int(max(2, min(8, round(math.log2(360 / (256 * deg_px))))))
    E = _elevation(lon, LA, z)
    ky = _lat_stretch(y0, y1)
    gy, gx = np.gradient(E, (y1 - y0) / h * 111000, deg_px * 111000 / ky)
    slope = np.arctan(np.hypot(gx, gy) * (3.0 if (x1 - x0) > 20 else 2.0))
    aspect = np.arctan2(-gx, gy)
    az, alt = math.radians(315), math.radians(45)
    shade = np.clip(np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect), 0, 1)
    A = _hyp_image()
    ah, aw = A.shape[:2]
    fx = (lon + 180) / 360 * aw - 0.5
    fy = (90 - np.clip(LA, -90, 90)) / 180 * ah - 0.5
    ix, iy = np.clip(np.floor(fx).astype(int), 0, aw - 2), np.clip(np.floor(fy).astype(int), 0, ah - 2)
    wx, wy = np.clip(fx - ix, 0, 1)[..., None], np.clip(fy - iy, 0, 1)[..., None]
    rgb = (A[iy, ix] * (1 - wx) * (1 - wy) + A[iy, ix + 1] * wx * (1 - wy)
           + A[iy + 1, ix] * (1 - wx) * wy + A[iy + 1, ix + 1] * wx * wy)
    if fill_sea_color:
        watery = (rgb[..., 2] > rgb[..., 1] + 0.02) & (rgb[..., 2] > rgb[..., 0] + 0.06)
        rgb[on & watery] = [int(T_ISLE_LAND[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = rgb * (0.80 + 0.28 * shade[..., None])
    rgb[~on] = [int(T_SEA[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    ax.imshow(np.clip(rgb, 0, 1), extent=(x0, x1, y0, y1), aspect=ax.get_aspect(), interpolation="bilinear",
              zorder=0.5)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)


def _outline_target(ax, plot_gdf, full, wide=1.8):
    """問いの国を黄色く塗り、陸の国境は太く、海岸線は細く囲む（フィヨルドや島の多い国で、海岸が黒くつぶれないように）。"""
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    vb = box(x0, y0, x1, y1).buffer(1)
    gpd.GeoSeries([full]).plot(ax=ax, facecolor=T_YELLOW, alpha=0.5, edgecolor="none", zorder=3, aspect=None)
    others = [g.intersection(vb) for g in plot_gdf.geometry
              if g is not None and g.intersects(vb) and not g.equals(full)]
    land = unary_union(others).buffer((x1 - x0) / 2000) if others else None
    border = full.boundary.intersection(land) if land is not None else None
    coast = full.boundary.difference(land) if land is not None else full.boundary
    if coast is not None and not coast.is_empty:
        gpd.GeoSeries([coast]).plot(ax=ax, color=T_INK, linewidth=0.9, zorder=3.2, aspect=None)
    if border is not None and not border.is_empty:
        gpd.GeoSeries([border]).plot(ax=ax, color="white", linewidth=wide + 1.6, zorder=3.1, aspect=None)
        gpd.GeoSeries([border]).plot(ax=ax, color=T_INK, linewidth=wide, zorder=3.2, aspect=None)


def _draw_country(ax, plot_gdf, full):
    """国の地図の下地: 地形の画像、国境、黄色く塗った問いの国。"""
    _terrain(ax, plot_gdf)
    plot_gdf.plot(ax=ax, facecolor="none", edgecolor="white", linewidth=1.6, alpha=0.8, aspect=None, zorder=1)
    plot_gdf.plot(ax=ax, facecolor="none", edgecolor=T_INK, linewidth=0.6, aspect=None, zorder=1.1)
    _outline_target(ax, plot_gdf, full)


def _mark_small(ax, full, lab=None):
    """塗っただけでは見えない小さい部分（島や極小国）だけを、輪で囲む。形が見えている部分と、そのすぐそばの小島には付けない。"""
    parts = _parts(full)
    seen = [q for q in parts if _size_px(ax, q) >= SMALL_PX]
    reach = 30 / _px_per_deg(ax)[0]  # 形が見えている部分のすぐそばの小島は、どの国のものか分かるので囲まない
    small = [q for q in parts if _size_px(ax, q) < SMALL_PX
             and not any(q.distance(v) < reach for v in seen)]
    if not small:
        return
    halo = unary_union(small).buffer(9 / _px_per_deg(ax)[0])
    gpd.GeoSeries([halo]).plot(ax=ax, facecolor=T_YELLOW, alpha=0.3, edgecolor="none", aspect=None, zorder=2.5)
    gpd.GeoSeries([halo.boundary]).plot(ax=ax, color="white", linewidth=3.0, aspect=None, zorder=2.6)
    gpd.GeoSeries([halo.boundary]).plot(ax=ax, color=T_INK, linewidth=1.4, aspect=None, zorder=2.7)
    if lab is not None:  # 赤い輪の上には文字を置かない
        for hp in _parts(halo):
            lab.boxes.append(tuple(ax.transData.transform(hp.bounds[:2])) + tuple(ax.transData.transform(hp.bounds[2:])))


def render_country_zoom(code, out_path, capital=None, names_ja=None, view=None):
    """国の拡大図: 形が分かるところまで寄る。データに国が無ければ False。

    capital は (首都の名前, 経度, 緯度)。渡すと首都の位置に印と名前を描く。
    view は (西, 東, 南, 北)。渡すとその範囲を描く（1つの島を2つの地域で分けている所など、もっと寄りたいとき）。
    """
    prep = _prepare_country(code)
    if prep is None:
        return False
    zoom, full, main, plot_gdf, shift_x = prep
    x0, x1, y0, y1 = view or _extent_with_context(plot_gdf, code, zoom)
    if capital:
        name, clon, clat = capital
        ref_x = zoom.centroid.x  # 経度180度またぎの国では、国の形と同じ並びにそろえる
        clon = clon - 360 if clon - ref_x > 180 else clon + 360 if ref_x - clon > 180 else clon
        # 首都が視野の外（離れた島など）なら、入るところまで広げる（view を渡したときは広げない）
        if view is None:
            x0, x1 = min(x0, clon - 1.5), max(x1, clon + 1.5)
            y0, y1 = min(y0, clat - 1.5), max(y1, clat + 1.5)
    fig, ax, extent = _figure(x0, x1, y0, y1)
    _draw_country(ax, plot_gdf, full)
    lab = _Labeler(fig, ax)
    _mark_small(ax, full, lab)
    if capital:
        ax.plot(clon, clat, marker="o", markersize=9, markerfacecolor="#fff",
                markeredgecolor="#222", markeredgewidth=1.4, zorder=10)
        ax.plot(clon, clat, marker="o", markersize=3.2, markerfacecolor="#222",
                markeredgecolor="none", zorder=11)
        lab.block(clon, clat, 8)
        lab.put_beside(clon, clat, name, 11, "#111", gap=8)
    lab.block(main.centroid.x, main.centroid.y, 4)
    _annotate(fig, ax, plot_gdf, code, names_ja or {}, extent, full, shift_x, detail=True, labeler=lab)
    _save(fig, out_path)
    return True


ISLAND_MAX_DEG = 3.0        # 主な島の差し渡しがこれより小さく、陸続きの国が無い国を「小さな島国」として扱う
ISLAND_MIN_DEG = 40.0       # 小さな島国の広域図の、最小の横幅
ISLAND_DENSE_DEG = 24.0     # 同じく、まわりに小さい国・地域が密集している所（カリブ海の東の縁）での最小の横幅
ISLAND_MAX_VIEW_DEG = 85.0  # 同じく、大陸や大きな島が入るまで広げるときの、横幅の上限
ANCHOR_MIN_AREA = 10.0      # これより広い陸地（平方度）を、位置の目印になる「大陸や大きな島」とみなす
ANCHOR_MIN_RATIO = 0.06     # 視野の面積に対して、目印の陸地がこの割合以上映るまで視野を広げる
ISLE_GROUP_PX = 40          # 小さい国の島のかたまりは、差し渡しがここに届くまで大きく描く（形を見せる）
ISLE_JOIN_PX = 12           # 同じ国の島どうしがこれより近ければ、1つのかたまりとして一緒に大きくする
ISLE_MAX_SCALE = 8.0        # かたまりを大きくする倍率の上限
ISLE_SOLO_PX = 10           # 倍率の上限まで大きくしても小さい国（ナウルなど）の、最小の差し渡し
ISLE_MIN_PX = 4             # 1つ1つの島の、最小の差し渡し
ISLE_COLORS = ["#f6c8c0", "#f8dcae", "#e9e6a4", "#cfe6b8", "#b9e3d6", "#bcd9f0", "#cfcff3", "#e7cbee"]


def _island_setup(code):
    """小さな島国なら (全部の島, 経度をそろえた世界, 視野の中央の経度, 視野) を返す。それ以外は None。

    小さな島国は、いちばん大きい島ではなく、全部の島の広がりの中央に視野を置く。
    経度は、島ごとに丸ごと ±360 して中央の近くに寄せる（頂点ごとに動かすと、切れ目をまたぐ形が裂ける）。
    """
    gdf = world()
    row = gdf[gdf[CODE_COL].str.upper() == code.upper()]
    if row.empty:
        return None
    geom = row.geometry.iloc[0]
    main = max(_parts(geom), key=lambda p: p.area)
    bx0, by0, bx1, by1 = main.bounds
    if max(bx1 - bx0, by1 - by0) >= ISLAND_MAX_DEG:
        return None
    others = gdf[gdf[CODE_COL].str.upper() != code.upper()]
    if others.geometry.intersects(geom.buffer(0.15)).any():
        return None

    def whole(g, cx):
        ps = []
        for q in _parts(g):
            d = q.centroid.x - cx
            ps.append(translate(q, xoff=-360 if d > 180 else 360 if d < -180 else 0))
        return MultiPolygon(ps) if len(ps) > 1 else ps[0]

    full = whole(geom, main.centroid.x)
    bx0, by0, bx1, by1 = full.bounds
    cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
    plot_gdf = gdf.assign(geometry=gdf.geometry.apply(lambda g: whole(g, cx) if g is not None else g))
    crowd = sum(1 for g in others.geometry if g is not None and g.area < 1.0 and g.distance(geom) < 8.0)
    min_w = ISLAND_DENSE_DEG if crowd >= 5 else ISLAND_MIN_DEG  # 密集している所は、寄らないと輪が重なる
    w = max((bx1 - bx0) * 1.5, min_w)
    h = max((by1 - by0) * 1.5, min_w * 0.8)
    # 海しか映らないと、どこの島なのか分からない。大陸や大きな島が入るまで視野を広げる
    anchors = [q for g in plot_gdf.geometry if g is not None for q in _parts(g) if q.area >= ANCHOR_MIN_AREA]
    while True:
        x0, x1, y0, y1, _s = _fit(cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2)
        view = box(x0, y0, x1, y1)
        seen = sum(q.intersection(view).area for q in anchors if q.intersects(view))
        if seen >= view.area * ANCHOR_MIN_RATIO or x1 - x0 >= ISLAND_MAX_VIEW_DEG:
            break
        w, h = w * 1.15, h * 1.15
    return full, plot_gdf, cx, (x0, x1, y0, y1)


def _exaggerate(ax, plot_gdf, extent):
    """小さくて形が見えない島を、その場で大きく描いた世界を返す。

    - 小さい国・地域の島は、近くの島どうしをかたまりにして、かたまりごと中心から広げる（島の並びが保たれる）。
    - 大きくした島どうしが重なる所は、重ならなくなるまで少しずつ押し離す（位置が少しずれる。もとの位置へ引き戻す力も掛ける）。
    - 大きい国の離れ小島は、見える最小の大きさにするだけ。形が見えている陸地のすぐそばの小島は、そのまま。
    """
    view = box(*[extent[i] for i in (0, 2, 1, 3)])
    view_area = view.area
    dx, dy = _px_per_deg(ax)
    geoms = list(plot_gdf.geometry)
    allparts = {idx: _parts(g) for idx, g in enumerate(geoms) if g is not None and g.intersects(view)}
    inview = {idx: [q for q in ps if q.intersects(view)] for idx, ps in allparts.items()}
    seen = [q for ps in inview.values() for q in ps if _size_px(ax, q) >= ISLE_GROUP_PX]
    near = prep(unary_union(seen).buffer(10 / dx)) if seen else None
    items = []  # [行の番号, 島, 中心, 倍率, 半径(px), ずれ(px)]
    for idx, ps in inview.items():
        if geoms[idx].area < view_area * 0.004:  # 小さい国・地域
            for grp in _parts(unary_union([q.buffer(ISLE_JOIN_PX / dx) for q in ps])):
                isles = [q for q in ps if q.intersects(grp)]
                whole = MultiPolygon(isles) if len(isles) > 1 else isles[0]
                size = max(_size_px(ax, whole), 0.05)
                f = max(1.0, min(ISLE_MAX_SCALE, ISLE_GROUP_PX / size), ISLE_SOLO_PX / size)
                x0, y0, x1, y1 = whole.bounds
                radius = ((x1 - x0) * dx + (y1 - y0) * dy) / 4 * f
                items.append([idx, isles, whole.envelope.centroid, f, max(radius, ISLE_SOLO_PX / 2), [0.0, 0.0]])
        else:
            for q in ps:
                size = max(_size_px(ax, q), 0.05)
                if size < ISLE_MIN_PX and not (near is not None and near.contains(q.centroid)):
                    items.append([idx, [q], q.centroid, ISLE_MIN_PX / size, ISLE_MIN_PX / 2, [0.0, 0.0]])
    moving = [it for it in items if it[3] > 1.0]
    for _ in range(80):
        for a in moving:
            ax_, ay_ = a[2].x * dx + a[5][0], a[2].y * dy + a[5][1]
            for b in items:
                if b is a:
                    continue
                bx_, by_ = b[2].x * dx + b[5][0], b[2].y * dy + b[5][1]
                d = math.hypot(ax_ - bx_, ay_ - by_) or 0.01
                over = a[4] + b[4] + 3 - d
                if over > 0:
                    share = 0.5 if b[3] > 1.0 else 1.0
                    a[5][0] += (ax_ - bx_) / d * over * share * 0.5
                    a[5][1] += (ay_ - by_) / d * over * share * 0.5
            a[5][0] *= 0.97
            a[5][1] *= 0.97
    changed = {}
    for idx, isles, origin, f, _r, (mx, my) in items:
        if f <= 1.0:
            continue
        for q in isles:
            new = translate(scale(q, f, f, origin=origin), xoff=mx / dx, yoff=my / dy)
            size = _size_px(ax, new)
            if size < ISLE_MIN_PX:  # かたまりを広げても見えない島（環礁など）
                k = ISLE_MIN_PX / max(size, 0.05)
                new = scale(new, k, k, origin=new.centroid)
            changed.setdefault(idx, {})[id(q)] = new
    for idx, repl in changed.items():
        ps = [repl.get(id(q), q) for q in allparts[idx]]
        geoms[idx] = unary_union(ps)
    return plot_gdf.assign(geometry=geoms)


def _draw_islands(ax, lab, plot_gdf, code, full, extent, names_ja):
    """小さな島国: 小さくて見えない島を赤い輪で囲み、答えの面ではまわりの小さい国・地域の名前を島のそばに書く。

    輪では囲まない（島が多い所では、輪だらけになって島が見えない）。

    names_ja が None なら問いの面。対象の国だけを描く。
    ほかの国の離れた島（マルティニークなど）は、国名をかっこに入れて「（フランス）」と書く。
    """
    x0, x1, y0, y1 = extent
    view = box(x0, y0, x1, y1)
    view_area = (x1 - x0) * (y1 - y0)
    inner = box(x0 + (x1 - x0) * 0.01, y0 + (y1 - y0) * 0.01, x1 - (x1 - x0) * 0.01, y1 - (y1 - y0) * 0.01)
    r = (x1 - x0) * 0.013
    # 問いの国は、ほかの国の図と同じ半透明の黄色（下の地形が透ける）
    gpd.GeoSeries([full]).plot(ax=ax, facecolor=T_YELLOW, alpha=0.5, edgecolor="none", zorder=3, aspect=None)
    gpd.GeoSeries([full.boundary]).plot(ax=ax, color=T_INK, linewidth=0.9, zorder=3.2, aspect=None)
    _mark_small(ax, full, lab)
    if names_ja is None:
        return  # 問いの面には、ほかの国の輪を描かない（どこに国があるかが手がかりになる）
    small, clips, tints = [], [], {}
    for c, g in zip(plot_gdf[CODE_COL], plot_gdf.geometry):
        c = (c or "").lower()
        if c == code.lower() or g is None or not g.intersects(view):
            continue
        try:
            clip = g.intersection(view)
        except Exception:
            continue
        if not clip.is_empty:
            clips.append((c, g, clip))
    # 大きく映る国は、ふつうの国名で示す。それと陸続きの小さい国（ベリーズなど）は輪で囲まない
    big = [clip.buffer(0.05) for _, _, clip in clips if clip.area >= view_area * 0.004]
    big_codes = {c for c, _, clip in clips if clip.area >= view_area * 0.004}
    for c, g, clip in clips:
        if clip.area >= view_area * 0.004 or any(clip.intersects(b) for b in big):
            continue
        if c in big_codes:  # 同じ国が別の行にも入っている（オーストラリアの離島など）。国名が2つ出るので書かない
            continue
        if g.area < view_area * 0.004:
            name = names_ja.get(c) if names_ja else ""
        else:  # 大きい国の離れた島。視野の端で切れている部分（本土の端など）は除く
            isles = [q for q in _parts(clip) if q.geom_type == "Polygon" and q.within(inner)]
            if not isles:
                continue
            clip = MultiPolygon(isles) if len(isles) > 1 else isles[0]
            name = f"（{names_ja[c]}）" if names_ja and c in names_ja else ""
        if not name:
            continue
        tints[c + name] = clip
        # 離れた島のかたまりごとに名前を置く（キリバスのように、1つの国が遠く離れた島々に分かれていることがある）
        groups = _parts(unary_union([q.buffer(r * 6) for q in _parts(clip)]))
        groups = sorted(groups, key=lambda q: -q.area)[:3]
        for k, grp in enumerate(groups):
            isles = [q for q in _parts(clip) if q.intersects(grp)]
            spot = max(isles, key=lambda q: q.area).centroid
            small.append((k, spot.distance(full.centroid), name, spot, c + name))
    # 答えの面では、小さい国・地域の島を国ごとに色分けする。近くの国どうしが同じ色にならないように選ぶ
    used, colors = [], {}
    for c, clip in sorted(tints.items(), key=lambda t: t[1].centroid.distance(full.centroid)):
        def gap(col):
            return min((clip.distance(o) for oc, o in used if oc == col), default=1e9)
        col = max(ISLE_COLORS, key=gap)
        used.append((col, clip))
        colors[c] = col
        gpd.GeoSeries([clip]).plot(ax=ax, facecolor=col, edgecolor="#8f8873", linewidth=0.5, aspect=None, zorder=2.2)
    keep_off = unary_union([full] + list(tints.values()))  # 札で隠さないもの: 対象の国と、色を付けた島
    small.sort(key=lambda t: t[:2])  # どの国も1つ目のかたまりを先に。対象の国に近い順
    for _, _, name, spot, key in small:  # 名前は、島と同じ色の札に載せる（どの島の名前かが分かるように）
        lab.put_clear(spot.x, spot.y, name, 8, "#333", colors[key], keep_off)


def render_country_wide(code, names_ja, out_path, names=True):
    """国の広域図: 世界のどこにあるかを示す。

    names が True なら周辺国に日本語の名前を描く（答えの面）。False なら国名を描かない（問いの面）。
    """
    island = _island_setup(code)
    if island is not None:
        full, plot_gdf, cx, base = island
        fig, ax, extent = _figure(*base)
        plot_gdf = _exaggerate(ax, plot_gdf, extent)
        full = plot_gdf[plot_gdf[CODE_COL].str.upper() == code.upper()].geometry.iloc[0]
        ax.set_facecolor(T_SEA)
        # ほかの国と同じ地形の地図にする（2026-12-22 に利用者の指示。前は陸を1色で塗っていた）
        _terrain(ax, plot_gdf, fill_sea_color=True)
        plot_gdf.plot(ax=ax, facecolor="none", edgecolor="white", linewidth=1.6, alpha=0.8, aspect=None, zorder=1)
        plot_gdf.plot(ax=ax, facecolor="none", edgecolor=T_INK, linewidth=0.6, aspect=None, zorder=1.1)
        cy = (extent[2] + extent[3]) / 2
        inset = _inset_rect(cx, cy, extent)
        lab = _Labeler(fig, ax, avoid=inset)
        main = max(_parts(full), key=lambda q: q.area)
        _draw_islands(ax, lab, plot_gdf, code, full, extent, names_ja if names else None)
        lab.block(main.centroid.x, main.centroid.y, 8)
        # 海や川の経度をそろえるのは、視野が経度180度をまたぐときだけ（そろえると、大きな海の形が裂けることがある）
        ref_x = cx if extent[0] < -180 or extent[1] > 180 else None
        _annotate(fig, ax, plot_gdf, code, names_ja, extent, full, ref_x, detail=False, labeler=lab, names=names)
        _inset_world(fig, inset, cx, cy, highlight=code)
        _save(fig, out_path)
        return True
    prep = _prepare_country(code)
    if prep is None:
        return False
    zoom, full, main, plot_gdf, shift_x = prep
    base = _extent_with_context(plot_gdf, code, zoom)
    width = WIDE_MIN_DEG
    for _ in range(4):
        x0, x1, y0, y1, _s = _fit(*_widen(*base, min_width=width))
        labels = _labels(plot_gdf, {code.lower()}, names_ja, (x0, x1, y0, y1))
        if len(labels) >= WIDE_MIN_LABELS or width >= WIDE_MAX_DEG:
            break
        width *= 1.8
    fig, ax, extent = _figure(x0, x1, y0, y1)
    _draw_country(ax, plot_gdf, full)
    inset = _inset_rect(main.centroid.x, main.centroid.y, extent)
    lab = _Labeler(fig, ax, avoid=inset)
    _mark_small(ax, full, lab)
    lab.block(main.centroid.x, main.centroid.y, 6)
    _annotate(fig, ax, plot_gdf, code, names_ja, extent, full, shift_x, detail=False, labeler=lab, names=names)
    _inset_world(fig, inset, main.centroid.x, main.centroid.y, highlight=code)
    _save(fig, out_path)
    return True


SITE_US_MIN_DEG = 9.0       # 区分まで答える国（アメリカ・中国・イギリス）の遺産の図（州などを塗る）の、最小の横幅
SITE_JP_MIN_DEG = 2.2       # 日本の遺産の図（都道府県を塗る）の、最小の横幅
SITE_TERR_MIN_DEG = 0.8     # 特別行政区（マカオ）などの小さい所だけにある遺産の図の、最小の横幅
SITE_NEAR_DEG = 8.0         # 所在国のうち、遺産の点からこれより遠い部分（海外領土など）は塗らない
SITE_JP_NEAR_DEG = 0.6      # 都道府県のうち、遺産の点からこれより遠い部分（小笠原諸島に対する東京の本土など）は塗らない


def _near_parts(geom, points, deg):
    """形のうち、どれかの点から deg 度以内にある部分だけを返す（どれも無ければ形のまま）。"""
    pts = [Point(x, y) for x, y in points]
    keep = [q for q in _parts(geom) if min(q.distance(p) for p in pts) < deg]
    if not keep:
        return geom
    return keep[0] if len(keep) == 1 else MultiPolygon(keep)


SITE_TINY_DEG = 1.0         # 差し渡しがこれより小さい国は、寄った図にする
SITE_SMALL_PX = 30          # 所在の範囲（塗った国や都道府県）の差し渡しがこれより小さいと、全体を輪で囲む


def _site_inset_rect(points, extent):
    """隅の世界図の場所。遺産の点がいちばん少ない隅を選ぶ（同じなら、最初の点から遠い隅）。"""
    x0, x1, y0, y1 = extent
    first = _inset_rect(points[0][0], points[0][1], extent)
    w, h = first[2], first[3]
    cands = [first] + [(l, b, w, h) for l in (0.015, 1 - w - 0.015) for b in (0.02, 1 - h - 0.02)]

    def hits(r):
        l, b = r[0] - 0.03, r[1] - 0.03
        return sum(1 for x, y in points
                   if l < (x - x0) / (x1 - x0) < r[0] + w + 0.03 and b < (y - y0) / (y1 - y0) < r[1] + h + 0.03)
    return min(cands, key=hits)


def _ring_whole(ax, geom, lab):
    """塗っても見えないほど小さい範囲を、まとめて1つの輪で囲む。"""
    halo = geom.convex_hull.buffer(14 / _px_per_deg(ax)[0])
    gpd.GeoSeries([halo]).plot(ax=ax, facecolor=T_YELLOW, alpha=0.3, edgecolor="none", aspect=None, zorder=2.5)
    gpd.GeoSeries([halo.boundary]).plot(ax=ax, color="white", linewidth=3.0, aspect=None, zorder=2.6)
    gpd.GeoSeries([halo.boundary]).plot(ax=ax, color=T_INK, linewidth=1.4, aspect=None, zorder=2.7)
    lab.boxes.append(tuple(ax.transData.transform(halo.bounds[:2])) + tuple(ax.transData.transform(halo.bounds[2:])))


def render_site_terrain(points, codes, names_ja, out_path, prefs=None, states=None):
    """遺産の位置図（地形の地図。世界の国デッキの国の図と同じ下地）。

    points は [(経度, 緯度)]、codes は所在国の ISO コード。所在国を半透明の黄色で塗り、遺産の位置に赤い点を打つ。
    所在国のうち、遺産から遠い部分（海外領土など）は塗らない。
    prefs（都道府県名のリスト）を渡すと（日本だけにある遺産。答えが都道府県なので）、日本全体ではなく、
    その都道府県を塗った寄りの図にする。陸の形と境は都道府県のデータで描く。
    states（州などの区分の名前のリスト。ankigen/divisions.py）を渡すと（アメリカ・中国・イギリスだけにある遺産。
    答えが州・省・イギリスの4つの国なので）、その区分を塗った図にする。
    区分の境は、どの図でも国境より細い破線で描く（2026-12-23 に利用者の求めで足した）。
    """
    codes = [c.lower() for c in codes]
    gdf = world()
    if prefs:
        from ankigen import jpmaps
        pg = jpmaps.prefectures()
        target = _near_parts(unary_union(list(pg.loc[list(prefs)].geometry)), points, SITE_JP_NEAR_DEG)
        xs = [p[0] for p in points] + [target.bounds[0], target.bounds[2]]
        ys = [p[1] for p in points] + [target.bounds[1], target.bounds[3]]
        extent = _widen(*_padded((min(xs), min(ys), max(xs), max(ys)), min_pad_x=0.4, min_pad_y=0.3),
                        min_width=SITE_JP_MIN_DEG)
        abroad = gdf[gdf[CODE_COL].str.lower() != "jp"]
        lines = gpd.GeoDataFrame(geometry=list(abroad.geometry) + list(pg.geometry), crs=gdf.crs)
        rest = gpd.GeoDataFrame(geometry=list(abroad.geometry) + list(pg.drop(index=list(prefs)).geometry),
                                crs=gdf.crs)
        plot_gdf, height, ref_x = gdf, FIG_H, None
    elif states:
        from ankigen import divisions
        sg = divisions.shapes()
        target = unary_union([divisions.shape(n) for n in states])   # 州は飛び地が遠くないので、州全体を塗る
        country = divisions.country_of_name(states[0])
        xs = [p[0] for p in points] + [target.bounds[0], target.bounds[2]]
        ys = [p[1] for p in points] + [target.bounds[1], target.bounds[3]]
        if all(divisions.territory_code(n) for n in states):   # 特別行政区（マカオ）などの小さい所は、寄りの図
            extent = _widen(*_padded((min(xs), min(ys), max(xs), max(ys)), min_pad_x=0.15, min_pad_y=0.12),
                            min_width=SITE_TERR_MIN_DEG)
            gdf = world10()   # 寄った図では 1:5000万の形は粗い（マカオが無い）ので、1:1000万の国境データで描く
        else:
            extent = _widen(*_padded((min(xs), min(ys), max(xs), max(ys)), min_pad_x=1.5, min_pad_y=1.0),
                            min_width=SITE_US_MIN_DEG)
        mine = {country} | {divisions.territory_code(n) for n in states}
        abroad = gdf[~gdf[CODE_COL].str.lower().isin(mine)]
        lines = gdf
        same = sg[sg["country"] == country].drop(index=list(states), errors="ignore")
        rest = gpd.GeoDataFrame(geometry=list(abroad.geometry) + list(same.geometry), crs=gdf.crs)
        plot_gdf, height, ref_x = gdf, FIG_H, None
    else:
        plot_gdf, countries, points, extent, height, ref_x = _site_view(points, codes)
        target = (_near_parts(unary_union(list(countries.geometry)), points, SITE_NEAR_DEG)
                  if not countries.empty else None)
        if target is not None and len(codes) == 1:
            tx0, ty0, tx1, ty1 = target.bounds
            if max(tx1 - tx0, ty1 - ty0) < SITE_TINY_DEG:
                # 小さな国（マルタ、バチカンなど）は、まわりの陸が入るまで広げず、国の形が見えるまで寄る
                xs = [p[0] for p in points] + [tx0, tx1]
                ys = [p[1] for p in points] + [ty0, ty1]
                extent = _widen(*_padded((min(xs), min(ys), max(xs), max(ys)), min_pad_x=0.3, min_pad_y=0.25),
                                min_width=SITE_JP_MIN_DEG)
                # 寄った図では 1:5000万の形は粗いので、1:1000万の国境データで描き直す
                plot_gdf = world10()
                countries = plot_gdf[plot_gdf[CODE_COL].str.lower().isin(codes)]
                if not countries.empty:
                    target = _near_parts(unary_union(list(countries.geometry)), points, SITE_NEAR_DEG)
        lines = plot_gdf
        rest = plot_gdf[~plot_gdf[CODE_COL].str.lower().isin(codes)]  # 所在国どうしの境も太く描く
    fig, ax, extent = _figure(*extent, height=height)
    world_view = extent[1] - extent[0] >= 200
    if prefs:
        # 日本の図は、市区町村デッキと同じ標高の段彩と陰影（Mapzen の標高。陰影は国の図に近い強さ）
        from ankigen import jpterrain
        vb = box(extent[0], extent[2], extent[1], extent[3])
        land = unary_union([g.intersection(vb) for g in lines.geometry if g is not None and g.intersects(vb)])
        img = jpterrain.relief(extent, land, size=(int(FIG_W * DPI), int(FIG_H * DPI)), shade_strength=0.7)
        ax.imshow(img, extent=extent, aspect=ax.get_aspect(), interpolation="bilinear", zorder=0.5)
        ax.set_xlim(extent[0], extent[1])
        ax.set_ylim(extent[2], extent[3])
    else:
        _terrain(ax, lines, fill_sea_color=True)  # 小さな島が画像では海の色になっていても、陸の色で見せる
    lines.plot(ax=ax, facecolor="none", edgecolor="white", linewidth=1.6, alpha=0.8, aspect=None, zorder=1)
    lines.plot(ax=ax, facecolor="none", edgecolor=T_INK, linewidth=0.6, aspect=None, zorder=1.1)
    if not prefs:
        from ankigen import divisions
        divisions.draw(ax, extent, ref_x)
    inset = None if world_view else _site_inset_rect(points, extent)
    lab = _Labeler(fig, ax, inset)
    if target is not None:
        _outline_target(ax, rest, target)
        if _size_px(ax, target) < SITE_SMALL_PX:
            _ring_whole(ax, target, lab)
        elif not world_view:  # 世界図では輪だらけになるので付けない
            _mark_small(ax, target, lab)
    size = 8 if len(points) <= 3 else 5.5
    for x, y in points:
        ax.plot(x, y, marker="o", markersize=size, markerfacecolor=TARGET,
                markeredgecolor="#fff", markeredgewidth=1.0, zorder=9)
        lab.block(x, y, size / 2 + 3)
    if prefs:
        for name in prefs:  # 塗った都道府県の名前（裏面に出す図なので、答えを書いてよい）
            g = _near_parts(pg.loc[name].geometry, points, SITE_JP_NEAR_DEG)
            big = max(_parts(g), key=lambda q: q.area) if g.geom_type == "MultiPolygon" else g
            p = big.representative_point()
            lab.put(p.x, p.y, name, 10, "#3a3a3a") or lab.put_beside(p.x, p.y, name, 9, "#3a3a3a", gap=6)
        _annotate(fig, ax, plot_gdf, "jp", names_ja, extent, target, None, detail=True, labeler=lab)
    elif states:
        for name in states:  # 塗った州の名前（裏面に出す図なので、答えを書いてよい）
            g = divisions.shape(name)
            big = max(_parts(g), key=lambda q: q.area) if g.geom_type == "MultiPolygon" else g
            p = big.representative_point()
            lab.put(p.x, p.y, name, 10, "#3a3a3a") or lab.put_beside(p.x, p.y, name, 9, "#3a3a3a", gap=6)
        _state_names(ax, lab, extent, skip=states)
        # 答えが特別行政区などなら、国境データでのその地域の名前（「中華人民共和国マカオ特別行政区」）は出さない
        _annotate(fig, ax, plot_gdf, divisions.territory_code(states[0]) or country, names_ja, extent, target, None,
                  detail=True, labeler=lab)
    elif target is not None and not world_view:
        wide = extent[1] - extent[0] > 60
        for c in codes:  # 所在国の名前（裏面に出す図なので、答えを書いてよい）
            row = countries[countries[CODE_COL].str.lower() == c]
            if row.empty or c not in names_ja:
                continue
            g = _near_parts(row.geometry.iloc[0], points, SITE_NEAR_DEG)
            vb = box(extent[0], extent[2], extent[1], extent[3])
            g = g.intersection(vb)
            if g.is_empty:
                continue
            big = max(_parts(g), key=lambda q: q.area) if g.geom_type == "MultiPolygon" else g
            p = big.representative_point()
            lab.put(p.x, p.y, names_ja[c], 10, "#3a3a3a") or lab.put_beside(p.x, p.y, names_ja[c], 9, "#3a3a3a", gap=6)
        _annotate(fig, ax, plot_gdf, codes[0], names_ja, extent, target, ref_x, detail=not wide, labeler=lab)
    if inset:
        _inset_world(fig, inset, points[0][0], points[0][1])
    _save(fig, out_path)


def _state_names(ax, lab, extent, skip=(), target=None, size=7.5, color="#777", at=None, gap=20):
    """視野に入る州などの区分の名前（区分を答える図だけ。target の区分は少し大きく濃く）。

    at（経度, 緯度）を渡すと（答えの面の図）、target が小さくて形の中に名前が入らないとき（コロンビア特別区）や、
    州でない行政区分のとき（プエルトリコ自治連邦区など）にも、その地点の横に target の名前を必ず出す。"""
    from ankigen import divisions
    vb = box(extent[0], extent[2], extent[1], extent[3])
    sg = divisions.shapes()
    placed = False
    for name, g in sorted(zip(sg.index, sg.geometry), key=lambda t: t[0] != target):   # 答えの州から置く
        if name in skip or not g.intersects(vb):
            continue
        g = g.intersection(vb)
        if _size_px(ax, g) < 25:
            continue
        big = max(_parts(g), key=lambda q: q.area) if g.geom_type == "MultiPolygon" else g
        p = big.representative_point()
        if name == target:
            placed = lab.put(p.x, p.y, name, 9, "#3a3a3a")
        else:
            lab.put(p.x, p.y, name, size, color)
    if target and at and not placed:
        g = divisions.shape(target).intersection(vb)
        p = g.representative_point() if not g.is_empty and _size_px(ax, g) >= 60 else None
        below = (g.centroid.x, g.bounds[1]) if not g.is_empty else None   # 形のすぐ下
        if not (p and lab.put(p.x, p.y, target, 9, "#3a3a3a")) \
                and not (below and lab.put(below[0], below[1], target, 9, "#3a3a3a", va="top", dy=-3)):
            lab.put_beside(at[0], at[1], target, 9, "#3a3a3a", gap=gap)


# ---- 世界の主要都市（decks/world_cities） ----

CITY_VIEW_DEG = 22.0        # 都市の図の横幅（度）
CITY_JP_VIEW_DEG = 4.5      # 日本の都市の図の横幅（度）
CITY_RING_PX = 13           # 都市の点のまわりの輪の半径（ピクセル）
CITY_TINY_AREA = 0.6        # 陸の面積（度の2乗）がこれより小さく、陸で国境を接しない国は「小さな島国」
EEZ_KM = 370.4              # 排他的経済水域の幅（200海里）

_tiny_cache = {}


def _tiny_island(code):
    """陸がほとんど見えない島国か（ツバル、モルディブなど）。"""
    if code not in _tiny_cache:
        w10 = world10()
        row = w10[w10[CODE_COL].str.lower() == code]
        ok = False
        if not row.empty:
            g = row.geometry.iloc[0]
            if g.area < CITY_TINY_AREA:
                near = w10[(w10[CODE_COL].str.lower() != code) & w10.geometry.intersects(g.buffer(0.05))]
                ok = near.empty
        _tiny_cache[code] = ok
    return _tiny_cache[code]


def _eez_grid(plot_gdf, code, extent, lon0, lat0, n=(300, 240)):
    """およその排他的経済水域（陸から200海里以内で、ほかの国の陸より近い海）を、格子の 0/1 で返す。

    公式の境界ではなく、国境データの陸から機械的に描いたもの（中間線の考え方）。
    """
    import shapely
    x0, x1, y0, y1 = extent
    pad = 6.0
    view = box(x0 - pad, max(-89, y0 - pad), x1 + pad, min(89, y1 + pad))
    rows = [(c.lower() if c else "", g.intersection(view)) for c, g in zip(plot_gdf[CODE_COL], plot_gdf.geometry)
            if g is not None and g.intersects(view)]
    rows = [(c, g) for c, g in rows if not g.is_empty]
    X, Y = np.meshgrid(np.linspace(x0, x1, n[0]), np.linspace(y0, y1, n[1]))
    if not rows:
        return X, Y, np.zeros_like(X)
    # 都市を中心にした正距方位図法（km）で距離を測る
    crs = f"+proj=aeqd +lat_0={lat0} +lon_0={lon0} +units=km"
    land = gpd.GeoSeries([g for _, g in rows], crs=plot_gdf.crs).to_crs(crs)
    pts = gpd.GeoSeries(shapely.points(X.ravel(), Y.ravel()), crs=plot_gdf.crs).to_crs(crs)
    tree = shapely.STRtree(list(land))
    (pi, li), dist = tree.query_nearest(list(pts), return_distance=True, all_matches=False)
    owner = np.array([c for c, _ in rows])[li]
    M = np.zeros(X.size)
    M[pi] = ((owner == code) & (dist <= EEZ_KM)).astype(float)
    return X, Y, M.reshape(X.shape)


def _hint_of(city_name):
    """問いの地図で出さない名前（答えの都市名を含むもの、都市名に含まれるもの）を見分ける関数。"""
    def hide(text):
        t = text.split(" ")[0]
        return bool(city_name) and (city_name in t or (len(t) >= 2 and t in city_name))
    return hide


def _plane(ax, x, y, size=11, color="#333", z=8):
    """飛行機の印（✈）。市区町村デッキの地図と同じ形。"""
    import matplotlib.patheffects as pe
    ax.text(x, y, "✈", fontfamily="DejaVu Sans", fontsize=size, color=color, ha="center", va="center",
            path_effects=[pe.withStroke(linewidth=2.6, foreground="white")], zorder=z)


CLOSE_PX = 60               # 空港の図で、問いの空港からこれより近くに映るほかの空港は、隅の拡大図に描く
CLOSE_DOT_PX = 30           # 都市の図（点の印）では、これより近い都市
CLOSE_W, CLOSE_MIN_DEG = 0.36, 1.2   # 拡大図の横幅（図に対する割合）と、拡大図の最も狭い横幅（度）


def _close_rect(ax, world_rect, pool, lon, lat):
    """隅の拡大図の場所（図全体に対する割合）。世界図と別の隅のうち、ほかの点がいちばん少ない隅。"""
    w, h = CLOSE_W, CLOSE_W * FIG_W / FIG_H
    fw, fh = FIG_W * DPI, FIG_H * DPI
    wl, wb, ww, wh = world_rect
    cands = [(l, b, w, h) for l in (0.015, 1 - w - 0.015) for b in (0.02, 1 - h - 0.02)
             if not (l < wl + ww and wl < l + w and b < wb + wh and wb < b + h)]

    def hits(r):
        n = 0
        for i, (x, y) in enumerate([(lon, lat)] + [(x, y) for _, x, y in pool]):
            px, py = ax.transData.transform((x, y))
            if r[0] * fw - 20 < px < (r[0] + w) * fw + 20 and r[1] * fh - 20 < py < (r[1] + h) * fh + 20:
                n += 1000 if i == 0 else 1
        return n
    return min(cands, key=hits)


def _close_up(fig, rect, lon, lat, near, pool, names, pref, code, ring_px, plane=True, state=None):
    """隅に、問いの空港とすぐ近くの空港（near）を寄せて描いた拡大図を重ねる。

    同じ都市の空港どうし（ニューヨークの3空港など）は、広い図では印が重なって見分けられないため。
    2026-12-23 に地図を引きにしたときに足した。plane が False なら印は点（世界の主要都市デッキ）。
    """
    xs = [lon] + [x for _, x, _ in near]
    ys = [lat] + [y for _, _, y in near]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    stretch = _lat_stretch(cy, cy)
    rw, rh = rect[2] * FIG_W * DPI, rect[3] * FIG_H * DPI
    span = max(max(xs) - min(xs), (max(ys) - min(ys)) * stretch * rw / rh)
    W = max(CLOSE_MIN_DEG, span * 1.8)
    H = W / stretch * rh / rw
    x0, x1, y0, y1 = cx - W / 2, cx + W / 2, cy - H / 2, cy + H / 2
    ax = fig.add_axes(list(rect))
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_autoscale_on(False)
    vb = box(x0, y0, x1, y1)
    if pref:
        from ankigen import jpmaps, jpterrain
        pg = jpmaps.prefectures()
        abroad = world()[world()[CODE_COL].str.lower() != "jp"]
        lines = gpd.GeoDataFrame(geometry=list(abroad.geometry) + list(pg.geometry), crs=abroad.crs)
        land = unary_union([g.intersection(vb) for g in lines.geometry if g is not None and g.intersects(vb)])
        img = jpterrain.relief((x0, x1, y0, y1), land, size=(int(rw), int(rh)), shade_strength=0.7)
        ax.imshow(img, extent=(x0, x1, y0, y1), aspect="auto", interpolation="bilinear", zorder=0.5)
        target = pg.loc[pref].geometry
    else:
        lines = world10()
        _terrain(ax, lines)
        row = lines[lines[CODE_COL].str.lower() == code]
        target = row.geometry.iloc[0] if not row.empty else None
        if state:
            from ankigen import divisions
            target = divisions.shape(state)
    ax.set_aspect("auto")
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    lines = lines[lines.geometry.intersects(vb)]
    lines.plot(ax=ax, facecolor="none", edgecolor="white", linewidth=1.6, alpha=0.8, aspect=None, zorder=1)
    lines.plot(ax=ax, facecolor="none", edgecolor=T_INK, linewidth=0.6, aspect=None, zorder=1.1)
    if not pref:
        from ankigen import divisions
        divisions.draw(ax, (x0, x1, y0, y1))
    if target is not None and target.intersects(vb):
        gpd.GeoSeries([target.intersection(vb)]).plot(ax=ax, facecolor=T_YELLOW, alpha=0.3, edgecolor="none",
                                                      zorder=3, aspect=None)
    if pref:
        ap = jpterrain.airports()
        ap = ap[ap.geometry.intersects(vb)]
        if len(ap):
            ap.plot(ax=ax, color="#d9d5cf", edgecolor="#6d6a66", linewidth=0.8, zorder=4.5, aspect=None)
    lab = _Labeler(fig, ax)
    bb = ax.get_window_extent()
    lab.limit = (bb.x0 + 3, bb.y0 + 3, bb.x1 - 3, bb.y1 - 3)
    inside = [(n, x, y) for n, x, y in pool if (x, y) != (lon, lat) and x0 < x < x1 and y0 < y < y1]
    for _, x, y in inside:
        if plane:
            _plane(ax, x, y)
        else:
            ax.plot(x, y, marker="o", markersize=4.5, markerfacecolor="#fff", markeredgecolor="#333",
                    markeredgewidth=1.0, zorder=8)
        lab.block(x, y, 7 if plane else 4)
    r_deg = ring_px / _px_per_deg(ax)[0]
    ring = Point(lon, lat).buffer(r_deg)
    gpd.GeoSeries([ring.boundary]).plot(ax=ax, color="white", linewidth=3.2, aspect=None, zorder=9)
    gpd.GeoSeries([ring.boundary]).plot(ax=ax, color=T_INK, linewidth=1.6, aspect=None, zorder=9.1)
    if plane:
        _plane(ax, lon, lat, size=15, color=TARGET, z=9.2)
    else:
        ax.plot(lon, lat, marker="o", markersize=8, markerfacecolor=TARGET, markeredgecolor="#fff",
                markeredgewidth=1.2, zorder=9.2)
    lab.block(lon, lat, ring_px + 3)
    font = jp_font()
    t = ax.text(0.04, 0.96, "拡大図", transform=ax.transAxes, fontproperties=font, fontsize=7, color="#333",
                ha="left", va="top", zorder=10, path_effects=[pe.withStroke(linewidth=2.4, foreground="white")])
    tb = t.get_window_extent(lab.renderer)
    lab.boxes.append((tb.x0 - 3, tb.y0 - 2, tb.x1 + 3, tb.y1 + 2))
    def put(x, y, text, size, gap):
        # 拡大図は狭いので、長い名前は印の上か下に置き、図からはみ出さないよう左右にずらしてみる
        tries = [("left", "center", gap, 0), ("right", "center", -gap, 0)]
        tries += [("center", va, dx, dy) for va, dy in (("bottom", gap), ("top", -gap), ("bottom", gap + 16), ("top", -gap - 16))
                  for dx in (0, 25, -25, 50, -50, 75, -75, 100, -100)]
        for ha, va, dx, dy in tries:
            if lab.put(x, y, text, size, "#333", ha, va, dx, dy):
                if abs(dy) > gap or abs(dx) > 25:   # 印から離れた名前は、どの印のものか分かるように線でつなぐ
                    r = lab.last
                    px, py = ax.transData.transform((x, y))
                    ex, ey = ax.transData.inverted().transform((min(max(px, r[0]), r[2]), min(max(py, r[1]), r[3])))
                    ax.plot([x, ex], [y, ey], color="#6f6a5c", linewidth=0.7, zorder=8.5, solid_capstyle="round")
                return
    if names:
        # 問いの空港の名前は本図に出すので、拡大図にはほかの空港の名前だけ出す（狭くて入りきらないため）
        for n, x, y in inside:
            if n:
                put(x, y, n, 7, 8 if plane else 5)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_xlabel("")
    ax.set_ylabel("")
    for sp in ax.spines.values():
        sp.set_edgecolor("#555")
        sp.set_linewidth(1.0)


def render_city(lon, lat, code, names_ja, out_path, names=True, pref=None, city_name="", others=(), view_deg=None,
                dots=(), plane=False, closeup=False, near_pool=(), state=None):
    """都市の位置図（地形の地図）。所在国（日本の都市は都道府県）を薄い黄色で塗り、都市に赤い点と輪を描く。

    names が False なら問いの面の図: 国（日本の都市は都道府県）・海・川・山の名前を出すが、答えの都市名を含む名前
    （クウェート市の問いの「クウェート」など）は出さない。2026-12-22 に利用者の求めで国名を出すようにした
    （島国は点だけでは、どの国か判断できないため）。
    names が True なら答えの面の図: 都市の名前も出す。others（[(名前, 経度, 緯度)]）を渡すと、
    視野に入るほかの都市を小さい点と名前で描く（位置関係を覚えるため）。
    陸がほとんど見えない島国は、1:1000万の国境データで描き、およその排他的経済水域を点線で囲む。
    view_deg は図の横幅（度。省くと都市の図の幅）。dots（[(経度, 緯度)]）は名前を付けない小さい点で描く
    （空港デッキの問いの面で、同じ都市のほかの空港との位置関係を見せるため）。
    plane が True なら、点の代わりに飛行機の印（✈）で描く（空港デッキ。2026-12-23 に利用者の指示）。問いの空港は赤い印。
    日本の図では、空港の敷地（国土数値情報）もグレーで塗る（市区町村デッキと同じ）。
    closeup が True なら、問いの都市のすぐ近く（CLOSE_PX、点の印なら CLOSE_DOT_PX 以内）に映るほかの点を本図には描かず、
    隅の拡大図に描く。near_pool（[(名前, 経度, 緯度)]）は拡大図にだけ描く点（問いの面で、本図にはほかの都市を描かないとき）。
    state（州などの区分の名前。ankigen/divisions.py）を渡すと、国ではなくその区分を塗り、まわりの区分の名前を出す
    （答えが州・省・イギリスの4つの国なので）。区分の境は、どの図でも国境より細い破線で描く（2026-12-23 に利用者の求めで足した）。
    """
    code = (code or "").lower()
    gdf = world()
    tiny = False
    ref_x = None
    if pref:
        from ankigen import jpmaps, jpterrain
        pg = jpmaps.prefectures()
        w = view_deg or CITY_JP_VIEW_DEG
        extent = (lon - w / 2, lon + w / 2, lat - w * 0.4, lat + w * 0.4)
        abroad = gdf[gdf[CODE_COL].str.lower() != "jp"]
        lines = gpd.GeoDataFrame(geometry=list(abroad.geometry) + list(pg.geometry), crs=gdf.crs)
        target = pg.loc[pref].geometry
        plot_gdf = gdf
    else:
        w = view_deg or CITY_VIEW_DEG
        extent = (lon - w / 2, lon + w / 2, lat - w * 0.4, lat + w * 0.4)
        tiny = bool(code) and _tiny_island(code)
        plot_gdf = world10() if tiny else gdf
        if extent[0] < -180 or extent[1] > 180:  # 日付変更線をまたぐ図は、経度をそろえる
            ref_x = lon
            plot_gdf = _shifted_world(plot_gdf, lon)
            plot_gdf = _keep(plot_gdf, [g is not None and g.bounds[2] - g.bounds[0] <= 300 for g in plot_gdf.geometry])
        row = plot_gdf[plot_gdf[CODE_COL].str.lower() == code] if code else plot_gdf.iloc[0:0]
        target = _near_parts(row.geometry.iloc[0], [(lon, lat)], SITE_NEAR_DEG) if not row.empty else None
        if state:
            from ankigen import divisions
            target = divisions.shape(state)
            if ref_x is not None:
                target = shift_lon(target, ref_x)
        lines = plot_gdf
    fig, ax, extent = _figure(*extent)
    if pref:
        vb = box(extent[0], extent[2], extent[1], extent[3])
        land = unary_union([g.intersection(vb) for g in lines.geometry if g is not None and g.intersects(vb)])
        img = jpterrain.relief(extent, land, size=(int(FIG_W * DPI), int(FIG_H * DPI)), shade_strength=0.7)
        ax.imshow(img, extent=extent, aspect=ax.get_aspect(), interpolation="bilinear", zorder=0.5)
        ax.set_xlim(extent[0], extent[1])
        ax.set_ylim(extent[2], extent[3])
    else:
        _terrain(ax, lines, fill_sea_color=True)
    lines.plot(ax=ax, facecolor="none", edgecolor="white", linewidth=1.6, alpha=0.8, aspect=None, zorder=1)
    lines.plot(ax=ax, facecolor="none", edgecolor=T_INK, linewidth=0.6, aspect=None, zorder=1.1)
    if not pref:
        from ankigen import divisions
        divisions.draw(ax, extent, ref_x)
    eez = False
    if tiny:
        X, Y, M = _eez_grid(plot_gdf, code, extent, lon, lat)
        if M.any():
            eez = True
            ax.contourf(X, Y, M, levels=[0.5, 1.5], colors=[T_YELLOW], alpha=0.12, zorder=2.6)
            ax.contour(X, Y, M, levels=[0.5], colors=["#4a4a4a"], linewidths=1.0, linestyles="dashed", zorder=2.7)
    if target is not None:
        gpd.GeoSeries([target]).plot(ax=ax, facecolor=T_YELLOW, alpha=0.3, edgecolor="none", zorder=3, aspect=None)
        if tiny:  # 小さな島は塗っただけでは見えないので、ふちを濃くする
            gpd.GeoSeries([target]).plot(ax=ax, facecolor="none", edgecolor="#6b5a10", linewidth=0.9, zorder=3.1,
                                         aspect=None)
    inset = _site_inset_rect([(lon, lat)], extent)
    lab = _Labeler(fig, ax, inset)
    if not names:
        lab.hide = _hint_of(city_name)
    vb = box(extent[0], extent[2], extent[1], extent[3])
    pool = list(others) + [("", x, y) for x, y in dots] + list(near_pool)
    near, zoom = [], None
    if closeup:
        tx, ty = ax.transData.transform((lon, lat))
        for n, x, y in pool:
            if (x, y) != (lon, lat) and extent[0] < x < extent[1] and extent[2] < y < extent[3]:
                px, py = ax.transData.transform((x, y))
                if math.hypot(px - tx, py - ty) < (CLOSE_PX if plane else CLOSE_DOT_PX):
                    near.append((n, x, y))
        if near:
            zoom = _close_rect(ax, inset, pool, lon, lat)
            fw, fh = FIG_W * DPI, FIG_H * DPI
            lab.boxes.append((zoom[0] * fw - 4, zoom[1] * fh - 4, (zoom[0] + zoom[2]) * fw + 4,
                              (zoom[1] + zoom[3]) * fh + 4))
    hidden = {(x, y) for _, x, y in near}
    if plane and pref:   # 日本の空港の敷地（市区町村デッキと同じ色）
        from ankigen import jpterrain
        ap = jpterrain.airports()
        ap = ap[ap.geometry.intersects(vb)]
        if len(ap):
            ap.plot(ax=ax, color="#d9d5cf", edgecolor="#6d6a66", linewidth=0.8, zorder=4.5, aspect=None)

    def mark(ox, oy):
        if plane:
            _plane(ax, ox, oy)
        else:
            ax.plot(ox, oy, marker="o", markersize=4.5, markerfacecolor="#fff", markeredgecolor="#333",
                    markeredgewidth=1.0, zorder=8)
    if names:
        for name, ox, oy in others:
            if (ox, oy) == (lon, lat) or (ox, oy) in hidden \
                    or not (extent[0] < ox < extent[1] and extent[2] < oy < extent[3]):
                continue
            mark(ox, oy)
    for ox, oy in dots:
        if (ox, oy) != (lon, lat) and (ox, oy) not in hidden \
                and extent[0] < ox < extent[1] and extent[2] < oy < extent[3]:
            mark(ox, oy)
            lab.block(ox, oy, 7 if plane else 4)
    ring_px = CITY_RING_PX + (6 if plane else 0)   # 飛行機の印は点より大きいので、輪も大きくする
    r_deg = ring_px / _px_per_deg(ax)[0]
    ring = Point(lon, lat).buffer(r_deg)
    gpd.GeoSeries([ring.boundary]).plot(ax=ax, color="white", linewidth=3.2, aspect=None, zorder=9)
    gpd.GeoSeries([ring.boundary]).plot(ax=ax, color=T_INK, linewidth=1.6, aspect=None, zorder=9.1)
    if plane:
        _plane(ax, lon, lat, size=15, color=TARGET, z=9.2)
    else:
        ax.plot(lon, lat, marker="o", markersize=8, markerfacecolor=TARGET, markeredgecolor="#fff",
                markeredgewidth=1.2, zorder=9.2)
    lab.block(lon, lat, ring_px + 3)
    if names:
        lab.put_beside(lon, lat, city_name, 12, "#111", gap=ring_px + 2)
    # 所在国（日本の都市は都道府県）の名前。問いの面にも出す（答えの都市名を含むものは除く）
    if pref:
        for name in pg.index:
            g = pg.loc[name].geometry
            if not g.intersects(vb):
                continue
            g = g.intersection(vb)
            big = max(_parts(g), key=lambda q: q.area) if g.geom_type == "MultiPolygon" else g
            p = big.representative_point()
            lab.put(p.x, p.y, name, 9 if name == pref else 7.5, "#3a3a3a" if name == pref else "#777")
    elif state:
        _state_names(ax, lab, extent, target=state, at=(lon, lat) if names else None, gap=ring_px + 20)
    elif target is not None and names_ja.get(code):
        name = names_ja[code]
        g = target.intersection(vb)
        placed = False
        if not g.is_empty and _size_px(ax, g) > 60:
            big = max(_parts(g), key=lambda q: q.area) if g.geom_type == "MultiPolygon" else g
            p = big.representative_point()
            placed = lab.put(p.x, p.y, name, 10, "#222")
        if not placed:
            lab.put_beside(lon, lat, name, 10, "#222", gap=ring_px + 4 + (16 if names else 0))
    if names:
        for name, ox, oy in others:
            if (ox, oy) == (lon, lat) or (ox, oy) in hidden \
                    or not (extent[0] < ox < extent[1] and extent[2] < oy < extent[3]):
                continue
            lab.block(ox, oy, 7 if plane else 4)
            lab.put_beside(ox, oy, name, 7.5, "#333", gap=7 if plane else 4)
    focus = target if target is not None else Point(lon, lat).buffer(0.05)
    # 答えが海外の領土・特別行政区（プエルトリコ自治連邦区、香港特別行政区など）なら、国境データでの名前（「プエルトリコ」）は出さない
    from ankigen import divisions
    terr = divisions.territory_code(state) if state else None
    _annotate(fig, ax, plot_gdf, "jp" if pref else terr or code, names_ja, extent, focus, ref_x, detail=True,
              labeler=lab)
    if eez:
        note = "点線: 排他的経済水域のおよその範囲（200海里と中間線で描いたもの）"
        for x, ha in ((extent[0], "left"), (extent[1], "right")):
            if lab.put(x, extent[2], note, 6.5, "#444", ha=ha, va="bottom", dx=6 if ha == "left" else -6, dy=5):
                break
    _inset_world(fig, inset, lon, lat)
    if zoom:
        _close_up(fig, zoom, lon, lat, near, pool, names, pref, code, ring_px, plane, state)
    _save(fig, out_path)
