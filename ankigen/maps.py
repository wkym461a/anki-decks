"""白地図を描く（Natural Earth 1:50m の国境データから）。

- 遺産用: 国を薄く塗り、位置に点を打つ。隅に世界全体の小さい図を入れる。
- 国用: 広域図（周辺国の日本語ラベル付き）と拡大図の2枚。島国は拡大図だけだと
  周りに何もなく位置が分からないため、広域図は目印が2つ以上入るまで視野を広げる。

経度180度またぎ・海外領土・極小国は、素直に外接する四角を取ると破綻するので個別に扱う。
"""
import math
import urllib.request
import zipfile
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.patheffects as pe  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager as fm  # noqa: E402
from shapely.geometry import MultiPolygon, box  # noqa: E402
from shapely.ops import transform  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
NE_DIR = ROOT / "cache" / "ne50"
NE_URL = "https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_0_countries.zip"
FONT_PATH = ROOT / "assets" / "fonts" / "NotoSansCJK-Regular.ttc"
CODE_COL = "ISO_A2_EH"  # 素の ISO_A2 は係争地域などで "-99" になるため、こちらを使う

SEA, LAND, BORDER = "#eaf2f8", "#f1efe8", "#b0aca0"
TARGET, TARGET_EDGE, TARGET_PALE = "#d1362f", "#7a1f1a", "#f3c9a8"
FIG_W, FIG_H, DPI = 5.0, 4.0, 130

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


def _draw_labels(ax, labels, font):
    if font is None:
        return
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    mx, my = (x1 - x0) * 0.07, (y1 - y0) * 0.05
    for _, text, pt in labels[:LABEL_MAX]:
        if not (x0 + mx < pt.x < x1 - mx and y0 + my < pt.y < y1 - my):
            continue  # 端に近いラベルは文字が切れるので打たない
        ax.text(pt.x, pt.y, text, fontproperties=font, fontsize=8.5, color="#555",
                ha="center", va="center", zorder=4,
                path_effects=[pe.withStroke(linewidth=2.2, foreground="#fff")])


def _inset_world(fig, gdf, lon, lat, extent):
    """隅に世界全体の小さい図を入れ、今の位置に点を打つ。点から遠い隅を選ぶ。"""
    x0, x1, y0, y1 = extent
    fx, fy = (lon - x0) / (x1 - x0), (lat - y0) / (y1 - y0)
    w, h = 0.34, 0.34 * (FIG_W / FIG_H) / 2  # 世界図は横2:縦1
    left = 0.015 if fx > 0.5 else 1 - w - 0.015
    bottom = 0.02 if fy > 0.5 else 1 - h - 0.02
    ax = fig.add_axes([left, bottom, w, h])
    ax.set_xlim(-180, 180)
    ax.set_ylim(-90, 90)
    ax.set_facecolor("#ffffff")
    gdf.plot(ax=ax, facecolor="#cfcbbf", edgecolor="none", aspect=None)
    ax.set_xlim(-180, 180)
    ax.set_ylim(-90, 90)
    wlon = ((lon + 180) % 360) - 180
    ax.plot(wlon, lat, marker="o", markersize=5, markerfacecolor=TARGET,
            markeredgecolor="#fff", markeredgewidth=0.8, zorder=5)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_xlabel("")  # geopandas が軸の説明を付けることがあるので消す
    ax.set_ylabel("")
    for s in ax.spines.values():
        s.set_edgecolor("#888")
        s.set_linewidth(0.8)


def render_site(points, codes, names_ja, out_path):
    """遺産の位置図。points は [(経度, 緯度)]、codes は所在国の ISO コード。"""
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

    fig, ax, extent = _figure(*extent, height=height)
    plot_gdf.plot(ax=ax, facecolor=LAND, edgecolor=BORDER, linewidth=0.4, aspect=None)
    if not countries.empty:
        countries.plot(ax=ax, facecolor=TARGET_PALE, edgecolor="#a0795c", linewidth=0.6, zorder=2, aspect=None)
    _draw_labels(ax, _labels(plot_gdf, set(codes), names_ja, extent), jp_font())
    size = 8 if len(points) == 1 else 5
    for x, y in points:
        ax.plot(x, y, marker="o", markersize=size, markerfacecolor=TARGET,
                markeredgecolor="#fff", markeredgewidth=1.0, zorder=6)
    if extent[1] - extent[0] < 200:
        _inset_world(fig, gdf, lon0, lat0, extent)
    _save(fig, out_path)


def _prepare_country(code):
    gdf = world()
    row = gdf[gdf[CODE_COL].str.upper() == code.upper()]
    if row.empty:
        return None
    zoom, full, shifted, main = zoom_geometry(row.geometry.iloc[0])
    plot_gdf = _shifted_world(gdf, zoom.centroid.x) if shifted else gdf
    return zoom, full, main, plot_gdf


def _draw_country(ax, plot_gdf, full, main, extent, marker_ratio, marker_size):
    plot_gdf.plot(ax=ax, facecolor=LAND, edgecolor=BORDER, linewidth=0.4, aspect=None)
    gpd.GeoSeries([full]).plot(ax=ax, facecolor=TARGET, edgecolor=TARGET_EDGE, linewidth=0.8, zorder=3, aspect=None)
    # 塗っただけでは見えない小さい国にだけ丸印を重ねる（大きい国に打つと国土の邪魔になる）
    x0, x1, y0, y1 = extent
    mx0, my0, mx1, my1 = main.bounds
    if (mx1 - mx0) < (x1 - x0) * marker_ratio and (my1 - my0) < (y1 - y0) * marker_ratio:
        ax.plot(main.centroid.x, main.centroid.y, marker="o", markersize=marker_size,
                markerfacecolor=TARGET, markeredgecolor="#fff", markeredgewidth=1.2, zorder=5)


def render_country_zoom(code, out_path):
    """国の拡大図: 形が分かるところまで寄る。データに国が無ければ False。"""
    prep = _prepare_country(code)
    if prep is None:
        return False
    zoom, full, main, plot_gdf = prep
    fig, ax, extent = _figure(*_extent_with_context(plot_gdf, code, zoom))
    _draw_country(ax, plot_gdf, full, main, extent, 0.05, 10)
    _save(fig, out_path)
    return True


def render_country_wide(code, names_ja, out_path):
    """国の広域図: 周辺国に日本語ラベルを描き、世界のどこにあるかを示す。"""
    prep = _prepare_country(code)
    if prep is None:
        return False
    zoom, full, main, plot_gdf = prep
    base = _extent_with_context(plot_gdf, code, zoom)
    width = WIDE_MIN_DEG
    for _ in range(4):
        x0, x1, y0, y1, _s = _fit(*_widen(*base, min_width=width))
        labels = _labels(plot_gdf, {code.lower()}, names_ja, (x0, x1, y0, y1))
        if len(labels) >= WIDE_MIN_LABELS or width >= WIDE_MAX_DEG:
            break
        width *= 1.8
    fig, ax, extent = _figure(x0, x1, y0, y1)
    _draw_country(ax, plot_gdf, full, main, extent, 0.08, 7)
    _draw_labels(ax, labels, jp_font())
    _save(fig, out_path)
    return True
