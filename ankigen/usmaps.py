"""アメリカの州の白地図を描く（Natural Earth 1:50m の州の境界と国境のデータから）。

- 全体図: 北アメリカを1つの図法で描く。アラスカもハワイも本当の位置で、カナダやメキシコも省かない。
  州の境界だけを描き、名前は入れない。問いの州だけ赤く塗る。小さくて見つけにくい州は輪で囲む。
- 拡大図: 問いの州のまわり。映っている州と国の名前を入れる（答えの面用）。
- 都市の図: 全体図に、州を赤く塗り、都市の位置に点を打つ（「主要都市」の答えの面用）。

枠の中にアラスカとハワイを入れる描き方は、大陸の中での位置が分からないのでやめた（2026-12-15）。
"""
import urllib.request
import zipfile
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.patheffects as pe  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager as fm  # noqa: E402
from matplotlib.patches import Circle  # noqa: E402
from PIL import Image  # noqa: E402
from shapely.geometry import Point, box  # noqa: E402

from ankigen import maps  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache" / "us_states"
URL = "https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_1_states_provinces.zip"
SHP = "ne_50m_admin_1_states_provinces.shp"
LAKES = ROOT / "cache" / "ne_50m_lakes" / "ne_50m_lakes.shp"
AGENT = "anki-deck-builder/0.1 (study deck generator)"
FONT_PATH = ROOT / "assets" / "fonts" / "NotoSansCJK-Regular.ttc"

# ランベルト正積方位図法。中心を本土の西寄りに置くと、アラスカ・ハワイ・本土が1枚に収まりやすい
PROJ = "+proj=laea +lat_0=42 +lon_0=-115 +datum=WGS84 +units=m"
CLIP = box(-180, 3, -45, 85)   # 描く範囲（経度・緯度）。図法の裏側の陸地が紛れ込まないように先に切る
SEA, LAND, BORDER = "#eaf2f8", "#f8f5ec", "#8a8578"
OTHER, OTHER_EDGE = "#dcd8cc", "#b9b4a6"   # アメリカ以外の国
TARGET, TARGET_EDGE = "#d1362f", "#7a1f1a"
CITY = "#1d2b4f"
DPI = 220
VIEW = (-4.75e6, 3.75e6, -1.95e6, 3.8e6)   # 全体図の視野（メートル）
FIG_W = 5.0
SMALL_KM2 = 60000           # これより小さい州は、全体図で輪で囲む
RING_R = 0.17e6
ZOOM_PAD, ZOOM_MIN = 0.75, 0.9e6   # 拡大図の余白（州の大きさに対する割合）と、視野の幅の下限
MAIN_KM2 = 100              # 拡大図の視野は、これより大きい島・陸地だけから決める（ハワイの北西の小島を外す）
COUNTRY_NAMES = {"CA": "カナダ", "MX": "メキシコ", "RU": "ロシア", "CU": "キューバ", "BS": "バハマ"}
COLORS = 64

_cache = {}


def states():
    """{略号: 図の中での形}。DC も入る。"""
    if "states" not in _cache:
        if not (CACHE / SHP).exists():
            CACHE.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(URL, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(req) as res:
                (CACHE / "admin1.zip").write_bytes(res.read())
            zipfile.ZipFile(CACHE / "admin1.zip").extractall(CACHE)
        g = gpd.read_file(CACHE / SHP)
        g = g[g["iso_a2"] == "US"].set_index("postal")
        _cache["states"] = dict(g.to_crs(PROJ).geometry.items())
    return _cache["states"]


def _others():
    """アメリカ以外の国の形 {ISO コード: 形} と、湖の形の一覧。"""
    if "others" not in _cache:
        w = maps.world()
        w = w[w[maps.CODE_COL] != "US"]
        w = gpd.GeoDataFrame({"code": w[maps.CODE_COL]}, geometry=w.geometry.intersection(CLIP), crs=w.crs)
        w = w[~w.geometry.is_empty].to_crs(PROJ)
        lakes = gpd.read_file(LAKES)
        lakes = lakes.geometry.intersection(CLIP)
        lakes = lakes[~lakes.is_empty].to_crs(PROJ)
        _cache["others"] = (dict(zip(w["code"], w.geometry)), list(lakes))
    return _cache["others"]


def point(lon, lat):
    """経度・緯度を、図の中の位置にする。"""
    p = gpd.GeoSeries([Point(lon, lat)], crs=4326).to_crs(PROJ).iloc[0]
    return p.x, p.y


def _figure(view):
    x0, x1, y0, y1 = view
    fig = plt.figure(figsize=(FIG_W, FIG_W * (y1 - y0) / (x1 - x0)), dpi=DPI)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_axis_off()
    ax.set_facecolor(SEA)
    return fig, ax


def _draw(ax, target):
    view = ax.get_xlim() + ax.get_ylim()
    shapes = states()
    countries, lakes = _others()
    gpd.GeoSeries(list(countries.values())).plot(ax=ax, color=OTHER, edgecolor=OTHER_EDGE, linewidth=0.4, aspect=None)
    gpd.GeoSeries([s for k, s in shapes.items() if k != target]).plot(
        ax=ax, color=LAND, edgecolor=BORDER, linewidth=0.45, aspect=None)
    if target in shapes:
        gpd.GeoSeries([shapes[target]]).plot(ax=ax, color=TARGET, edgecolor=TARGET_EDGE, linewidth=0.5, aspect=None)
    # 国の形には湖が抜かれていない（五大湖のカナダ側が陸になる）ので、湖を上から描く
    gpd.GeoSeries(lakes).plot(ax=ax, color=SEA, edgecolor=OTHER_EDGE, linewidth=0.3, aspect=None)
    ax.set_xlim(view[0], view[1])  # geopandas が視野を描いたものに合わせ直すので、戻す
    ax.set_ylim(view[2], view[3])


def _save(fig, out_path):
    fig.savefig(out_path, facecolor=SEA)
    plt.close(fig)
    Image.open(out_path).convert("RGB").quantize(COLORS, dither=Image.Dither.NONE).save(out_path, optimize=True)


def _main_bounds(shape):
    """大きい島・陸地だけの外接する四角。"""
    parts = [g for g in getattr(shape, "geoms", [shape]) if g.area > MAIN_KM2 * 1e6] or [shape]
    xs0, ys0, xs1, ys1 = zip(*(p.bounds for p in parts))
    return min(xs0), min(ys0), max(xs1), max(ys1)


def _ring(ax, shape):
    x0, y0, x1, y1 = _main_bounds(shape)
    r = max(RING_R, max(x1 - x0, y1 - y0) * 0.62)
    ax.add_patch(Circle(((x0 + x1) / 2, (y0 + y1) / 2), r, fill=False, edgecolor=TARGET, linewidth=1.3))


def render_wide(code, out_path, city=None):
    """全体図。問いの州だけ赤く塗る（名前は入れない）。city は (経度, 緯度) で、その位置に点を打つ。"""
    fig, ax = _figure(VIEW)
    _draw(ax, code)
    shape = states()[code]
    if city:
        x, y = point(*city)
        ax.plot([x], [y], marker="o", markersize=5.5, markerfacecolor=CITY, markeredgecolor="#ffffff", markeredgewidth=1.0)
    if shape.area / 1e6 < SMALL_KM2 and not city:
        _ring(ax, shape)
    _save(fig, out_path)


def render_zoom(code, names, out_path):
    """拡大図。映っている州と国の名前を入れる。names は {略号: 日本語の名前}。"""
    shapes = states()
    countries, _ = _others()
    x0, y0, x1, y1 = _main_bounds(shapes[code])
    w = max((x1 - x0) * (1 + 2 * ZOOM_PAD), ZOOM_MIN)
    w = max(w, (y1 - y0) * (1 + 2 * ZOOM_PAD) / 0.8)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    view = (cx - w / 2, cx + w / 2, cy - w * 0.4, cy + w * 0.4)
    frame = box(view[0], view[2], view[1], view[3])
    fig, ax = _figure(view)
    _draw(ax, code)
    font = fm.FontProperties(fname=str(FONT_PATH))
    fig.canvas.draw()
    taken = []  # 置いた名前の場所（重なる名前は、少し上下にずらすか、字を小さくするか、あきらめる）
    labels = [(names[code].removesuffix("州"), shapes[code].representative_point(), "me")]
    for k in sorted((k for k in shapes if k != code and k in names), key=lambda k: -shapes[k].area):
        labels.append((names[k].removesuffix("州"), shapes[k].representative_point(), "state"))
    for k, name in COUNTRY_NAMES.items():  # 国は、視野に映っている部分の中に名前を置く
        seen = countries[k].intersection(frame) if k in countries else None
        if seen is not None and seen.area > frame.area * 0.02:
            labels.append((name, seen.representative_point(), "country"))
    for name, p, kind in labels:
        if not (view[0] < p.x < view[1] and view[2] < p.y < view[3]):
            continue
        me = kind == "me"
        for size in ((7.5,) if me else (6, 5)):
            placed = False
            for dy in (0, 0.022, -0.022, 0.044, -0.044):
                t = ax.text(p.x, p.y + dy * w, name, fontproperties=font, fontsize=size, ha="center", va="center",
                            color="#fff" if me else "#77736a" if kind == "country" else "#3a3d42",
                            path_effects=[pe.withStroke(linewidth=1.6, foreground=TARGET_EDGE if me else "#ffffff")])
                b = t.get_window_extent(fig.canvas.get_renderer())
                inside = b.x0 > 2 and b.y0 > 2 and b.x1 < fig.bbox.width - 2 and b.y1 < fig.bbox.height - 2
                if me or (inside and not any(b.overlaps(o) for o in taken)):
                    taken.append(b)
                    placed = True
                    break
                t.remove()
            if placed:
                break
    _save(fig, out_path)
