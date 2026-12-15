"""アメリカの州の白地図を描く（Natural Earth 1:50m の州の境界データから）。

- 全体図: 本土48州をアルベルス正積円錐図法で描き、アラスカ（縮小）とハワイを左下の枠に入れる。
  州の境界だけを描き、名前は入れない。問いの州だけ赤く塗る。小さくて見つけにくい州は輪で囲む。
- 拡大図: 問いの州のまわり。映っている州の名前を入れる（答えの面用）。アラスカとハワイには作らない。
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
from matplotlib.patches import Circle, Rectangle  # noqa: E402
from PIL import Image  # noqa: E402
from shapely.affinity import scale, translate  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache" / "us_states"
URL = "https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_1_states_provinces.zip"
SHP = "ne_50m_admin_1_states_provinces.shp"
AGENT = "anki-deck-builder/0.1 (study deck generator)"
FONT_PATH = ROOT / "assets" / "fonts" / "NotoSansCJK-Regular.ttc"

SEA, LAND, BORDER = "#eaf2f8", "#f8f5ec", "#8a8578"
TARGET, TARGET_EDGE = "#d1362f", "#7a1f1a"
FRAME = "#9aa7b3"
DPI = 170
VIEW = (-2.45e6, 2.35e6, -0.08e6, 3.25e6)   # 全体図の視野（EPSG:5070 のメートル）
FIG_W = 5.0
AK_SCALE, AK_AT = 0.35, (-1.85e6, 0.42e6)   # アラスカの縮め方と、置く場所（中心）
HI_AT = (-0.78e6, 0.2e6)
HI_PROJ = "+proj=aea +lat_1=8 +lat_2=18 +lat_0=13 +lon_0=-157 +datum=NAD83 +units=m"
BOXES = [(-2.42e6, -0.05e6, 1.2e6, 0.9e6), (-1.17e6, -0.05e6, 0.7e6, 0.6e6)]  # 枠（x, y, 幅, 高さ）
SMALL_KM2 = 40000           # これより小さい州は、全体図で輪で囲む
RING_R = 0.11e6
ZOOM_PAD, ZOOM_MIN = 0.75, 0.9e6   # 拡大図の余白（州の大きさに対する割合）と、視野の幅の下限
COLORS = 64

_states = None


def states():
    """{略号: 全体図の中での形}。本土は EPSG:5070、アラスカとハワイは枠の中に置いた形。DC も入る。"""
    global _states
    if _states is None:
        if not (CACHE / SHP).exists():
            CACHE.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(URL, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(req) as res:
                (CACHE / "admin1.zip").write_bytes(res.read())
            zipfile.ZipFile(CACHE / "admin1.zip").extractall(CACHE)
        g = gpd.read_file(CACHE / SHP)
        g = g[g["iso_a2"] == "US"].set_index("postal")
        out = dict(g.drop(["AK", "HI"]).to_crs(5070).geometry.items())
        ak = g.loc[["AK"]].to_crs(3338).geometry.iloc[0]
        c = ak.envelope.centroid
        ak = scale(ak, AK_SCALE, AK_SCALE, origin=(c.x, c.y))
        out["AK"] = translate(ak, AK_AT[0] - c.x, AK_AT[1] - c.y)
        hi = g.loc[["HI"]].to_crs(HI_PROJ).geometry.iloc[0]
        c = hi.centroid  # 外接する四角の中心だと、北西の小さな島々に引っぱられる
        out["HI"] = translate(hi, HI_AT[0] - c.x, HI_AT[1] - c.y)
        _states = out
    return _states


def _figure(view):
    x0, x1, y0, y1 = view
    fig = plt.figure(figsize=(FIG_W, FIG_W * (y1 - y0) / (x1 - x0)), dpi=DPI)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_axis_off()
    ax.set_facecolor(SEA)
    return fig, ax


def _draw(ax, target, boxes=True):
    view = ax.get_xlim() + ax.get_ylim()
    shapes = states()
    if not boxes:  # 拡大図には、枠の中のアラスカとハワイを描かない（本当の位置ではないので）
        shapes = {k: s for k, s in shapes.items() if k not in ("AK", "HI")}
    gpd.GeoSeries([s for k, s in shapes.items() if k != target]).plot(
        ax=ax, color=LAND, edgecolor=BORDER, linewidth=0.5, aspect=None)
    gpd.GeoSeries([shapes[target]]).plot(ax=ax, color=TARGET, edgecolor=TARGET_EDGE, linewidth=0.6, aspect=None)
    if boxes:
        for x, y, w, h in BOXES:
            ax.add_patch(Rectangle((x, y), w, h, fill=False, edgecolor=FRAME, linewidth=0.7))
    ax.set_xlim(view[0], view[1])  # geopandas が視野を描いたものに合わせ直すので、戻す
    ax.set_ylim(view[2], view[3])


def _save(fig, out_path):
    fig.savefig(out_path, facecolor=SEA)
    plt.close(fig)
    Image.open(out_path).convert("RGB").quantize(COLORS, dither=Image.Dither.NONE).save(out_path, optimize=True)


def render_wide(code, out_path):
    """全体図。問いの州だけ赤く塗る（名前は入れない）。"""
    fig, ax = _figure(VIEW)
    _draw(ax, code)
    shape = states()[code]
    real = shape.area / (AK_SCALE ** 2 if code == "AK" else 1) / 1e6
    if real < SMALL_KM2 and code != "HI":  # ハワイは枠の中に1つだけなので、輪は要らない
        c = shape.envelope.centroid
        r = max(RING_R, max(shape.bounds[2] - shape.bounds[0], shape.bounds[3] - shape.bounds[1]) * 0.6)
        ax.add_patch(Circle((c.x, c.y), r, fill=False, edgecolor=TARGET, linewidth=1.4))
    _save(fig, out_path)


def render_zoom(code, names, out_path):
    """拡大図。映っている州の名前を入れる。names は {略号: 日本語の名前}。アラスカとハワイは作らない（False を返す）。"""
    if code in ("AK", "HI"):
        return False
    shapes = states()
    x0, y0, x1, y1 = shapes[code].bounds
    w = max((x1 - x0) * (1 + 2 * ZOOM_PAD), ZOOM_MIN)
    h = max((y1 - y0) * (1 + 2 * ZOOM_PAD), w * 0.8)
    w = max(w, h / 0.8)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    view = (cx - w / 2, cx + w / 2, cy - w * 0.4, cy + w * 0.4)
    fig, ax = _figure(view)
    _draw(ax, code, boxes=False)
    font = fm.FontProperties(fname=str(FONT_PATH))
    fig.canvas.draw()
    taken = []  # 置いた名前の場所（重なる名前は、少し上下にずらすか、字を小さくするか、あきらめる）
    order = [code] + sorted((k for k in shapes if k not in (code, "AK", "HI")), key=lambda k: -shapes[k].area)
    for k in order:
        if k not in names:
            continue
        p = shapes[k].representative_point()
        if not (view[0] < p.x < view[1] and view[2] < p.y < view[3]):
            continue
        me = k == code
        for size in ((7.5,) if me else (6, 5)):
            placed = False
            for dy in (0, 0.022, -0.022, 0.044, -0.044):
                t = ax.text(p.x, p.y + dy * w, names[k].removesuffix("州"), fontproperties=font,
                            fontsize=size, color="#fff" if me else "#3a3d42", ha="center", va="center",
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
    return True
