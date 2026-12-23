"""日本の地形の地図を描く（市区町村デッキの地図）。

都道府県の図に、標高の色と陰影、川と湖、市町村の境、鉄道と主な駅、港、空港を描き、
問いの市町村（政令指定都市の区でもよい）を黄色く塗る。下地（問いの市町村より下のもの）と文字は視野ごとに1回だけ描き、
市町村ごとには黄色の塗りだけを替えて保存する。駅・港・空港・路線の名前は出さない（印と線だけ）。

描き方（2026-12-22 に利用者と決めた）:
- 市町村の境は太い黒い線に白い縁取り（区の境は少し細く、問いの縁はさらに太く）。県の外は白っぽく覆う。
- 鉄道は主役ではないので、会社の色を白と灰色に寄せた落ち着いた色にし、破線・点線は使わない
  （JR と新幹線は縁取りつきの線に白い縞、私鉄は枕木のような短い横線、地下鉄は細い線）。
- 港は錨の印だけで、名前は出さない（日本の港湾一覧の港と、航路の端にある乗り場。航路の線そのものは描かない）。
  空港は灰色の敷地に飛行機の印。
- 区の問いの図は、その市の全体をアップで映した図にし、市の外を白っぽく覆う。隅の小窓に、都道府県（北海道は連携地域）の中のその市を示す。
- 東京・沖縄・鹿児島・長崎の離れた島々は、都道府県の陸に重ならないはめ込みの図に描き、本図からの向きと距離を添える（2026-12-23）。

データ:
- 標高: Mapzen Terrain Tiles（AWS のオープンデータ）。cache/geography_dem/ に取り置く。
- 鉄道と駅: 国土数値情報（鉄道データ）N02 2023年（CC BY 4.0 互換の「国土数値情報利用約款」）。cache/ksj/ に取り置く。
- 空港: 国土数値情報（空港データ）C28 2021年（商用可）。
- 川・湖・航路・港: OpenStreetMap（© OpenStreetMap contributors、ODbL）。Geofabrik の日本の抜き出しから取り出す。
  （国土数値情報の河川 W05・港湾 C02・旅客航路 N09 は「非商用」なので使わない）
- 市町村の境: ankigen/jpmaps.py と同じもの。
"""
import io
import json
import math
import re
import urllib.request
import zipfile
from pathlib import Path

import geopandas as gpd
import matplotlib
import numpy as np
import shapely
import shapely.affinity
import shapely.ops

matplotlib.use("Agg")
import matplotlib.patheffects as pe  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, to_rgb  # noqa: E402
from PIL import Image  # noqa: E402
from shapely.geometry import LineString, Point, box  # noqa: E402
from shapely.ops import linemerge, unary_union  # noqa: E402

from ankigen import jpmaps, maps  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
UA = {"User-Agent": "anki-deck-builder/0.1 (study deck generator)"}

W, H, DPI = 1000, 800, 100          # 図の大きさ（ピクセル）
WEBP_QUALITY = 75                   # 地形の色の濃淡が多く JPEG では大きくなるので WebP（JPEG より約3割小さい）

YELLOW, INK = "#ffd400", "#262421"  # 問いの市町村の塗りと、その縁
SEA = (0.73, 0.85, 0.93)
RIVER, LAKE_EDGE = "#3f86c6", "#5d93c4"
FERRY, PORT = "#2f5f8a", "#1f4a70"
SMALL_RATIO = 0.03                  # 塗りが視野のこの割合より小さければ、輪で囲む
WARD_PREFIX = "131"                 # 東京23区。都の図では小さすぎるので、23区を映した図に描く
WARD_PAD = 0.06                     # 政令指定都市の区は、その市を映した図に描く。そのときの余白（市の大きさに対する割合）
                                    # 周りとの位置関係は、隅の小窓（都道府県の中のその市。北海道は連携地域）で示す
                                    # （2026-12-23 に利用者の指示。いったん引いて映したが、市をアップにして小窓を足す形にした）
LOCATOR_MAX = (0.3, 0.38)           # 区の図の小窓の大きさの上限（図の幅・高さに対する割合）
HOKKAIDO_PAD = 0.2                  # 北海道の図は、問いの市町村の連携地域を映す。そのときの余白（地域の大きさに対する割合）
                                    # 2026-12-23 に北海道の全体から替えた（利用者の指示: 隣の地域が見えるくらいに寄せる）
NEAR_DEG = 0.5                      # 本土から（島づたいに）この距離までの島は、ふだんの視野に入れる
FRAGMENT_DEG = 0.35                 # 市町村の本体（いちばん大きい陸）からこれより離れた小島は、視野を決めるときに数えない
                                    # （福岡県宗像市の沖ノ島、石川県輪島市の舳倉島など。視野に入れば描く）
# 離れた島々を、隅の別の図（はめ込みの図）に描く都道府県。囲み（経度・緯度の範囲）の中の陸は、ふだんの視野に入れず、
# はめ込みの図に描く。2026-12-23 に利用者の指示（東京・沖縄で、本土側の線が見えるように大きく映す）。
# 日本の全体の図は描かない（2026-12-23 に利用者の指示: 都道府県の位置は分かるので要らない）
ISLAND_INSETS = {
    "東京都": [(138.95, 140.5, 32.3, 34.85),      # 伊豆諸島
              (141.95, 142.35, 26.45, 27.8)],     # 小笠原諸島（父島・母島など。硫黄島・南鳥島・沖ノ鳥島は描かない）
    "沖縄県": [(126.6, 127.28, 26.28, 26.65),     # 久米島・渡名喜島・粟国島
              (122.85, 125.55, 23.95, 24.98),     # 宮古・八重山
              (131.15, 131.4, 25.75, 26.0)],      # 大東諸島（沖大東島は描かない）
    "鹿児島県": [(129.15, 130.0, 29.0, 30.05),     # トカラ列島
                (128.35, 130.1, 26.95, 28.55)],   # 奄美群島
    "長崎県": [(129.15, 129.55, 34.05, 34.75)],   # 対馬
}
INSET_MAX = (0.36, 0.46)            # はめ込みの図の大きさの上限（図の幅・高さに対する割合）
INSET_TURN = 0.3                    # はめ込みの図は、島のある向き（本図の中心から見て）からこれ以上ずれた所に置かない（1 で真逆）
INSET_MIN = 0.16                    # はめ込みの図の短い辺の下限。これより小さくしないと置けないときは、視野を広げる
# はめ込みの図は、都道府県の陸（本図に映る分）に重ねない（2026-12-23 に利用者の指示）。図の縁に付けて置く
# 境の線（線の太さ, 白い縁取りの太さ）。2026-12-22 に利用者と決めた: 黒い線で、太さは細め
# （いったん問いの縁と同じくらいの太さにしたが、細くした）
MUNI_LINE = (1.6, 3.1)              # 市町村の境
WARD_LINE = (1.0, 2.2)              # 政令指定都市の区の境（市町村の境より細く）
TARGET_LINE = (3.0, 5.4)            # 問いの市区町村の縁（市町村の境より太く）
AREA_WASH = 0.5                     # 北海道の図で、問いの市町村の連携地域の外を白く覆う濃さ
SAPPORO = "01100"
LINE_REF_DEG = 1.0                  # 境の線を MUNI_LINE などの太さのままで描く図の横幅（経度。神奈川県の図くらい）
LINE_POWER, LINE_MIN, LINE_MAX = 0.35, 0.65, 1.5


def line_scale(view):
    """境の線の太さの倍率。引きの図（北海道など、線が多い）は細く、寄りの図（政令指定都市の区など）は太く。"""
    x0, x1 = view[0], view[1]
    return float(np.clip((LINE_REF_DEG / (x1 - x0)) ** LINE_POWER, LINE_MIN, LINE_MAX))


CITY_WASH = 0.4                     # 区の問いの図で、その市の外を白く覆う濃さ
RIVERS_MAX = 14                     # 1枚に描く川の数（長い順）
STATIONS_MAX = 25                   # 名前を出す駅の数
FERRY_MIN_KM = 1.5

# ---- 標高 ----

DEM_DIR = ROOT / "cache" / "geography_dem"
DEM_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
_tiles = {}


def _tile(z, x, y):
    if (z, x, y) not in _tiles:
        path = DEM_DIR / f"{z}_{x}_{y}.png"
        if not path.exists():
            DEM_DIR.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(DEM_URL.format(z=z, x=x, y=y), headers=UA)
            path.write_bytes(urllib.request.urlopen(req, timeout=120).read())
        a = np.asarray(Image.open(path).convert("RGB"), dtype=np.float64)
        _tiles[(z, x, y)] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    return _tiles[(z, x, y)]


def elevation(lon, lat, z):
    n = 2 ** z
    fx = (lon + 180) / 360 * n
    fy = (1 - np.arcsinh(np.tan(np.radians(lat))) / math.pi) / 2 * n
    tx, ty = np.floor(fx).astype(int), np.floor(fy).astype(int)
    px = np.clip(((fx - tx) * 256).astype(int), 0, 255)
    py = np.clip(((fy - ty) * 256).astype(int), 0, 255)
    out = np.zeros(lon.shape)
    for x, y in set(zip(tx.ravel().tolist(), ty.ravel().tolist())):
        m = (tx == x) & (ty == y)
        out[m] = _tile(z, x, y)[py[m], px[m]]
    return out


SHADE_STRENGTH = 0.25               # 陰影の強さ（1 で計算どおり）。2026-12-22 に利用者と決めた（市町村の境と塗りを目立たせる）
LAND_SATURATION = 1.0               # 土地の色の彩度（1 で STOPS のまま）
STOPS = [(0, "#9cc98a"), (50, "#b5d596"), (150, "#d6e2a2"), (400, "#e9dca3"), (800, "#d9bd8b"),
         (1300, "#bf9d7a"), (2000, "#a88c80"), (3000, "#f2f0ee")]
CMAP = LinearSegmentedColormap.from_list("hyps", [(h / STOPS[-1][0], c) for h, c in STOPS])


def relief(extent, land, size=None, shade_strength=None):
    """標高の色と陰影の画像（H×W×3）。海は水色。標高は陸の画素だけ取る（海の上のタイルは取らない）。

    size は (幅, 高さ) のピクセル数（省くと W, H）。shade_strength は陰影の強さ（省くと SHADE_STRENGTH）。
    """
    x0, x1, y0, y1 = extent
    w, h = size or (W, H)
    strength = SHADE_STRENGTH if shade_strength is None else shade_strength
    LO, LA = np.meshgrid(np.linspace(x0, x1, w), np.linspace(y1, y0, h))
    on = shapely.contains_xy(land, LO, LA)
    deg_px = (x1 - x0) / w
    z = int(min(11, max(7, math.ceil(math.log2(360 / (256 * deg_px))))))
    E = np.zeros(LO.shape)
    if on.any():
        # 陸の近くの画素だけ標高を取る（陰影の計算のため、陸から少し外まで）
        near = on.copy()
        for _ in range(3):
            near[1:] |= near[:-1]; near[:-1] |= near[1:]; near[:, 1:] |= near[:, :-1]; near[:, :-1] |= near[:, 1:]
        E[near] = elevation(LO[near], LA[near], z)
    ky = 1 / math.cos(math.radians((y0 + y1) / 2))
    dx = deg_px * 111000 / ky
    dy = (y1 - y0) / h * 111000
    gy, gx = np.gradient(E, dy, dx)
    exag = 1.6 * max(1.0, deg_px / 0.0015) ** 0.5     # 広い図ほど起伏を強めに見せる
    slope = np.arctan(np.hypot(gx, gy) * exag)
    aspect = np.arctan2(-gx, gy)
    az, alt = math.radians(315), math.radians(45)
    shade = np.clip(np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect), 0, 1)
    rgb = CMAP(np.clip(E, 0, STOPS[-1][0]) / STOPS[-1][0])[..., :3]
    if LAND_SATURATION != 1:   # 土地の色の彩度（下げると市町村の境と黄色の塗りが目立つ）
        gray = rgb @ np.array([0.299, 0.587, 0.114])
        rgb = gray[..., None] + LAND_SATURATION * (rgb - gray[..., None])
    rgb = rgb * (1 + strength * (0.62 + 0.45 * shade[..., None] - 1))
    rgb[~on] = SEA
    return np.clip(rgb, 0, 1)


# ---- 国土数値情報（鉄道・空港） ----

KSJ_DIR = ROOT / "cache" / "ksj"
KSJ = {  # 名前: (zip の URL, zip の中のファイル)
    "rail": ("https://nlftp.mlit.go.jp/ksj/gml/data/N02/N02-23/N02-23_GML.zip", "UTF-8/N02-23_RailroadSection.geojson"),
    "station": ("https://nlftp.mlit.go.jp/ksj/gml/data/N02/N02-23/N02-23_GML.zip", "UTF-8/N02-23_Station.geojson"),
    "airport": ("https://nlftp.mlit.go.jp/ksj/gml/data/C28/C28-21/C28-21_GML.zip", "UTF-8/C28-21_Airport.geojson"),
}
_data = {}


def _ksj(name):
    url, member = KSJ[name]
    path = KSJ_DIR / Path(url).stem / member
    if not path.exists():
        zpath = KSJ_DIR / Path(url).name
        if not zpath.exists():
            KSJ_DIR.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(url, headers=UA)
            zpath.write_bytes(urllib.request.urlopen(req, timeout=300).read())
        with zipfile.ZipFile(zpath) as z:
            hit = next(n for n in z.namelist() if n.endswith(member))   # Shift-JIS 版と UTF-8 版があるので、フォルダまで見る
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(z.read(hit))
    return gpd.read_file(path)


def rails():
    if "rail" not in _data:
        r = _ksj("rail").rename(columns={"N02_001": "rtype", "N02_002": "kind", "N02_003": "line", "N02_004": "op"})
        r["line"] = r["line"].map(lambda s: re.sub(r"^\d+号線", "", s))  # 「8号線有楽町線」→「有楽町線」
        _data["rail"] = r
    return _data["rail"]


def stations():
    if "station" not in _data:
        s = _ksj("station").rename(columns={"N02_001": "rtype", "N02_002": "kind", "N02_003": "line",
                                            "N02_004": "op", "N02_005": "name"})
        s["geometry"] = s.geometry.centroid
        _data["station"] = s
    return _data["station"]


def airports():
    if "airport" not in _data:
        a = _ksj("airport")
        a = a[a["C28_004"].astype(str).str.contains("供用")]
        _data["airport"] = a.rename(columns={"C28_005": "name"})[["name", "geometry"]]
    return _data["airport"]


# ---- OpenStreetMap（川・湖・航路・港） ----

OSM_DIR = ROOT / "cache" / "osm_japan"
OSM_URL = "https://download.geofabrik.de/asia/japan-latest.osm.pbf"


def _pbf():
    path = OSM_DIR / "japan-latest.osm.pbf"
    if not path.exists():
        OSM_DIR.mkdir(parents=True, exist_ok=True)
        print(f"OpenStreetMap の日本のデータを取ってくる（約2.6GB）: {OSM_URL}")
        tmp = path.with_suffix(".part")
        req = urllib.request.Request(OSM_URL, headers=UA)
        with urllib.request.urlopen(req, timeout=600) as res, open(tmp, "wb") as f:
            while chunk := res.read(1 << 22):
                f.write(chunk)
        tmp.rename(path)
    return path


def _osm(name):
    """OpenStreetMap から取り出したもの（cache/osm_japan/<name>.geojson）。無ければ日本のデータから取り出す（数十分かかる）。"""
    if name in _data:
        return _data[name]
    path = OSM_DIR / f"{name}.geojson"
    if not path.exists():
        import pyogrio
        pbf = str(_pbf())
        print(f"OpenStreetMap から {name} を取り出す")
        if name == "rivers":
            g = pyogrio.read_dataframe(pbf, layer="lines", where="waterway = 'river' AND name IS NOT NULL",
                                       columns=["name"])
            out = []
            for nm, sub in g.groupby("name"):
                merged = unary_union([g for g in sub.geometry if g is not None])
                if merged.geom_type == "MultiLineString":
                    merged = linemerge(merged)
                for part in getattr(merged, "geoms", [merged]):
                    km = part.length * 100
                    if km >= 3:
                        out.append((nm, round(km, 1), part.simplify(0.0003)))
            g = gpd.GeoDataFrame({"name": [o[0] for o in out], "km": [o[1] for o in out]},
                                 geometry=[o[2] for o in out], crs="EPSG:4326")
        elif name == "lakes":
            g = pyogrio.read_dataframe(pbf, layer="multipolygons", where="natural = 'water'",
                                       columns=["name", "natural", "other_tags"])
            g = g[g["other_tags"].fillna("").str.contains('"water"=>"(lake|reservoir|lagoon)"', regex=True)]
            g = g[g.geometry.area > 0.0002]          # 約2km²より広いものだけ
            g["geometry"] = g.geometry.simplify(0.0003)
            g = g[["name", "geometry"]]
        elif name == "ferries":
            g = pyogrio.read_dataframe(pbf, layer="lines", where="other_tags LIKE '%\"route\"=>\"ferry\"%'",
                                       columns=["name"])
            g["km"] = g.geometry.length * 100
        elif name == "terminals":
            pts = pyogrio.read_dataframe(pbf, layer="points", where="other_tags LIKE '%\"amenity\"=>\"ferry_terminal\"%'",
                                         columns=["name"])
            polys = pyogrio.read_dataframe(pbf, layer="multipolygons", where="amenity = 'ferry_terminal'",
                                           columns=["name"])
            polys["geometry"] = polys.geometry.representative_point()
            g = gpd.GeoDataFrame(gpd.pd.concat([pts, polys], ignore_index=True), crs="EPSG:4326")
        g = g[g.geometry.notna() & ~g.geometry.is_empty]
        g.to_file(path, driver="GeoJSON")
    _data[name] = gpd.read_file(path)
    return _data[name]


# ---- 港の一覧 ----

PORTS_TSV = ROOT / "decks" / "municipalities" / "ports.tsv"


def ports():
    """日本の港湾一覧（decks/municipalities/ports.tsv。ports_sync.py が作る）。"""
    if "ports" not in _data:
        from ankigen import data
        _data["ports"] = data.read_tsv(PORTS_TSV)
    return _data["ports"]


# ---- 鉄道の色と描き方 ----

# 会社と路線の色（AI が知識で当てたもの。未確認）。無い会社は灰色。どれも mute() で落ち着いた色にして描く
COMPANY = {
    "北海道旅客鉄道": "#03c13d", "東日本旅客鉄道": "#2e8b3e", "東海旅客鉄道": "#f77321", "西日本旅客鉄道": "#0072bc",
    "四国旅客鉄道": "#00acd1", "九州旅客鉄道": "#e60012",
    "名古屋鉄道": "#d7001d", "近畿日本鉄道": "#c4002b", "豊橋鉄道": "#e85a8c", "愛知環状鉄道": "#1a9a5a",
    "名古屋臨海高速鉄道": "#1f6fb8", "愛知高速交通": "#8a5cc2", "天竜浜名湖鉄道": "#2e9e3e", "遠州鉄道": "#c8102e",
    "養老鉄道": "#6a8f2f", "三岐鉄道": "#e5a100",
    "東急電鉄": "#da0442", "京浜急行電鉄": "#e5171f", "京王電鉄": "#dd0077", "小田急電鉄": "#1d6fc0",
    "西武鉄道": "#2a5caa", "東武鉄道": "#16418f", "京成電鉄": "#1a3b8f", "東京臨海高速鉄道": "#00418e",
    "ゆりかもめ": "#1a88c9", "東京モノレール": "#00398f", "首都圏新都市鉄道": "#c22c2f", "埼玉高速鉄道": "#1a7a46",
    "相模鉄道": "#1f3e8c", "新京成電鉄": "#e4007f",
    "南海電気鉄道": "#f08300", "阪急電鉄": "#8b1c32", "阪神電気鉄道": "#00a0de", "京阪電気鉄道": "#0e6e3a",
    "山陽電気鉄道": "#c5003e", "神戸電鉄": "#e95504", "西日本鉄道": "#d7000f", "広島電鉄": "#2d7a3c",
}
SUBWAY = {
    "東山線": "#f4b400", "名城線": "#7e59a8", "名港線": "#7e59a8", "鶴舞線": "#1e88d1", "桜通線": "#e73b3c",
    "上飯田線": "#e46ea7",
    "銀座線": "#ff9500", "丸ノ内線": "#f62e36", "日比谷線": "#9a9a90", "東西線": "#009bbf", "千代田線": "#00bb85",
    "有楽町線": "#c1a470", "半蔵門線": "#8f76d6", "南北線": "#00ac9b", "副都心線": "#9c5e31",
    "浅草線": "#e85298", "三田線": "#0079c2", "新宿線": "#6cbb5a", "大江戸線": "#b6007a",
    "御堂筋線": "#e5171f", "谷町線": "#522886", "四つ橋線": "#0078ba", "中央線": "#019a66", "千日前線": "#e44d93",
    "堺筋線": "#814721", "長堀鶴見緑地線": "#a9cc51", "今里筋線": "#ee7b1a",
}
METRO = {"名古屋市", "東京地下鉄", "東京都", "大阪市高速電気軌道", "札幌市", "仙台市", "横浜市", "京都市",
         "神戸市", "福岡市"}
METRO_COLOR = "#5f6f86"


def _mute(c, k=0.45):
    """原色を、白と灰色に寄せて落ち着いた色にする（市町村の地図では鉄道は主役ではないため）。
    寄せ方の強さは RAIL_MUTE（1 でいっぱいに寄せる、0 で会社の色のまま）。"""
    t = float(RAIL_MUTE)
    r, g, b = to_rgb(c)
    m = (r + g + b) / 3
    r, g, b = [x * (1 - 0.3 * t) + m * 0.3 * t for x in (r, g, b)]
    k *= t
    return tuple(x * (1 - k) + 0.92 * k for x in (r, g, b))


def _style(row):
    """(描き方, 色)。描き方は shin（新幹線）・jr・sub（地下鉄）・pri（そのほか）。"""
    if row["kind"] == "1":
        return "shin", "#1d3f99"
    if row["op"] in METRO and row["kind"] == "3" or row["op"] in ("東京地下鉄", "大阪市高速電気軌道"):
        return "sub", next((c for k, c in SUBWAY.items() if k in row["line"]), COMPANY.get(row["op"], METRO_COLOR))
    if row["kind"] == "2":
        return "jr", COMPANY.get(row["op"], "#555555")
    return "pri", COMPANY.get(row["op"], "#6b6b6b")


ORDER = {"shin": 4, "jr": 3, "sub": 2, "pri": 1}


# 鉄道の描き方（2026-12-22 に利用者と決めた: 境の線の下に不透明で、色は灰色に寄せ、細め）
RAIL_MUTE = 0.75                    # 鉄道の会社の色を白と灰色に寄せる強さ（1 でいっぱいに、0 で会社の色のまま）
RAIL_Z = 3.9                        # 鉄道を描く層（境の線 4 と問いの縁 6 の下、川 3 の上）
RAIL_WIDTH = 0.65                   # 鉄道の線の太さの倍率
RAIL_CASING = "#6a6a6a"             # JR・新幹線の線の縁取りの色（黒い境とまぎれないよう灰色）
RAIL_ALPHA = 1.0                    # 鉄道の線の不透明度（下げると下の市町村の境が透けて見える）


def _draw_rails(ax, rail):
    before = set(ax.collections) | set(ax.lines)
    _draw_rails_(ax, rail)
    if RAIL_ALPHA < 1:
        for a in (set(ax.collections) | set(ax.lines)) - before:
            a.set_alpha(RAIL_ALPHA)


def _draw_rails_(ax, rail):
    rail = rail.copy()
    rail["style"], rail["color"] = zip(*rail.apply(_style, axis=1)) if len(rail) else ((), ())
    for (style, color), sub in rail.groupby(["style", "color"]):
        mc = _mute(color)
        z = RAIL_Z + ORDER[style] * 0.01
        k = RAIL_WIDTH
        if style in ("shin", "jr"):
            # 縁取りつきの線に白い縞（線は切れないので道筋は追える）
            w = (3.4 if style == "shin" else 2.6) * k
            sub.plot(ax=ax, color=RAIL_CASING, linewidth=w + 1.2 * k, zorder=z, aspect=None)
            sub.plot(ax=ax, color=mc, linewidth=w, zorder=z + 0.001, aspect=None)
            sub.plot(ax=ax, color="white", linewidth=w * 0.45, linestyle=(0, (3, 3)), zorder=z + 0.002, aspect=None)
        elif style == "pri":
            # 細い線に、枕木のような短い横線
            sub.plot(ax=ax, color=mc, linewidth=1.5 * k, zorder=z, aspect=None,
                     path_effects=[pe.Stroke(linewidth=1.5 * k, foreground=mc),
                                   pe.TickedStroke(spacing=9, length=0.45, angle=90, linewidth=0.9 * k),
                                   pe.TickedStroke(spacing=9, length=0.45, angle=-90, linewidth=0.9 * k)])
        else:
            sub.plot(ax=ax, color=mc, linewidth=1.6 * k, zorder=z, aspect=None)


# ---- 文字の置き場所 ----

class Labels:
    """文字を、先に置いたものと重ならない所にだけ置く。置いた文字は、地図の上の位置と一緒に覚えておく
    （問いの市町村の中にある名前を、市町村ごとに隠すため）。"""

    def __init__(self, fig, ax, avoid=()):
        self.fig, self.ax = fig, ax
        self.renderer = fig.canvas.get_renderer()
        self.boxes = list(avoid)
        self.items = []        # (地図の上の位置, 文字の部品)
        self.font = maps.jp_font()

    def block(self, x, y, r):
        px, py = self.ax.transData.transform((x, y))
        self.boxes.append((px - r, py - r, px + r, py + r))

    def put(self, x, y, text, size, color, anchor=None, rotation=0, dx=0, dy=0, ha="center", va="center",
            halo="white", overlap=False):
        t = self.ax.annotate(text, (x, y), xytext=(dx, dy), textcoords="offset points", annotation_clip=False,
                             fontproperties=self.font, fontsize=size, color=color, ha=ha, va=va, zorder=10,
                             rotation=rotation, rotation_mode="anchor",
                             path_effects=[pe.withStroke(linewidth=2.6, foreground=halo)])
        bb = t.get_window_extent(self.renderer)
        r = (bb.x0 - 2, bb.y0 - 1, bb.x1 + 2, bb.y1 + 1)
        inside = r[0] >= 4 and r[1] >= 4 and r[2] <= W - 4 and r[3] <= H - 4
        if not overlap and (not inside or any(r[0] < o[2] and o[0] < r[2] and r[1] < o[3] and o[1] < r[3]
                                              for o in self.boxes)):
            t.remove()
            return False
        self.boxes.append(r)
        self.items.append((anchor or Point(x, y), t))
        return True

    def beside(self, x, y, text, size, color, gap=5, anchor=None, force=False):
        """点のまわりの空いている所に置く。force なら、空いていなくても（ほかの文字に重なっても）置く。"""
        spots = (("left", "center", gap, 0), ("right", "center", -gap, 0),
                 ("center", "bottom", 0, gap), ("center", "top", 0, -gap),
                 ("left", "bottom", gap * 0.7, gap * 0.7), ("left", "top", gap * 0.7, -gap * 0.7),
                 ("right", "bottom", -gap * 0.7, gap * 0.7), ("right", "top", -gap * 0.7, -gap * 0.7))
        for g in ((1, 2, 3) if force else (1,)):
            for ha, va, dx, dy in spots:
                if self.put(x, y, text, size, color, anchor=anchor, dx=dx * g, dy=dy * g, ha=ha, va=va):
                    return True
        if force:
            ha = "right" if self.ax.transData.transform((x, y))[0] > W * 0.75 else "left"
            return self.put(x, y, text, size, color, anchor=anchor, dx=gap if ha == "left" else -gap, ha=ha,
                            overlap=True)
        return False


# ---- 都道府県の図 ----

def _polygons(geom):
    return [g for g in getattr(geom, "geoms", [geom]) if g.geom_type == "Polygon"]


def _fit(x0, x1, y0, y1):
    """図の縦横比（W:H）に合うように、足りない側の視野を広げる。"""
    ky = 1 / math.cos(math.radians((y0 + y1) / 2))
    w, h = x1 - x0, (y1 - y0) * ky
    if w / h < W / H:
        cx, w = (x0 + x1) / 2, h * W / H
        x0, x1 = cx - w / 2, cx + w / 2
    else:
        cy, h = (y0 + y1) / 2, w * H / W / ky
        y0, y1 = cy - h / 2, cy + h / 2
    return round(x0, 5), round(x1, 5), round(y0, 5), round(y1, 5)


NG_FERRY = ("ディズニー", "Disney", "ジャングル", "Jungle", "Splash", "マークトウェイン", "ゴンドラ", "いかだ", "カヌー")
GENERIC_PORT = re.compile(r"(高速船|水上バス|フェリー)?(のりば|乗り場|乗船場|待合所|ターミナル)")


def port_name(name):
    """OpenStreetMap の乗り場の名前を、港の名前に縮める（「香深港フェリーターミナル」→「香深港」、
    「津軽海峡フェリー函館ターミナル」→「函館」）。会社の名前だけのもの・一般的な呼び名だけのものは None（名前を出さない）。
    機械的に縮めるだけなので、正式な港の名前とは限らない。"""
    s = re.sub(r"[（(].*?[)）]", "", name).strip()
    words = s.split()
    s = next((w for w in words if re.search("港|フェリー|ターミナル|桟橋|乗り?場|のりば", w)), words[0] if words else s)
    if "港" in s:
        s = s[:s.rindex("港") + 1]
    else:
        s = re.sub(r"(フェリー|高速船|旅客船|ジェットフォイル|水上バス)?(ターミナル|乗り?場|のりば|乗船場|発着所|待合所)$", "", s)
    rest = re.sub(r"^.*フェリー", "", s)
    if len(rest) >= 2 and not re.match(r"(埠頭|ターミナル|乗り?場)", rest):
        s = rest
    if len(s) < 2 or re.search(r"(汽船|フェリー|海運|観光|旅客船|埠頭)$", s):
        return None
    return s


class Prefecture:
    """1つの都道府県の地形の地図を描く。"""

    def __init__(self, pref):
        self.pref = pref
        self.all = jpmaps.shapes()
        self.own = self.all[self.all.pref == pref]
        self.pref_geom = jpmaps.prefectures().geometry[pref]
        self.insets = [box(x0, y0, x1, y1) for x0, x1, y0, y1 in ISLAND_INSETS.get(pref, [])]
        self.core_bounds = self._core_bounds()
        self.core_view = None                     # はめ込みの図を置ける、ふだんの視野（view で決める）
        self.layouts = {}
        wards = self.own[self.own.index.str.startswith(WARD_PREFIX)] if pref == "東京都" else self.own.iloc[:0]
        self.ward_bounds = tuple(wards.total_bounds) if len(wards) else None
        ws = jpmaps.wards()
        self.wards = ws[ws.pref == pref]          # 政令指定都市の区
        self.mixed = jpmaps.mixed()
        self.subprefs = jpmaps.subprefectures() if pref == "北海道" else {}
        self.outside = {}                         # {連携地域: その外の北海道}
        self.figs = {}

    def _core_bounds(self):
        """ふだんの視野。いちばん大きい陸から、島づたいに NEAR_DEG までの陸（はめ込みの図の島と、
        市町村の本体から FRAGMENT_DEG より離れた小島は除く）。"""
        parts = []
        for code, g in self.own.geometry.items():
            if code.endswith("?"):
                continue
            polys = _polygons(g)
            body = max(polys, key=lambda q: q.area)
            for q in polys:
                if any(i.intersects(q) for i in self.insets):
                    continue
                if q is not body and q.distance(body) > FRAGMENT_DEG:
                    continue
                parts.append(q)
        main = max(parts, key=lambda q: q.area)
        cluster, rest = [main], [q for q in parts if q is not main]
        grown = True
        while grown:
            grown = False
            u = unary_union(cluster).buffer(NEAR_DEG)
            keep = []
            for q in rest:
                if q.intersects(u):
                    cluster.append(q)
                    grown = True
                else:
                    keep.append(q)
            rest = keep
        self.core_geom = unary_union(cluster)
        return tuple(self.core_geom.bounds)

    def close(self):
        for fig, *_ in self.figs.values():
            plt.close(fig)
        self.figs = {}

    def view(self, code):
        if code in self.wards.index:
            city = self.wards.city[code]
            # 市の本体から離れた小島（福岡市の小呂島など）は、視野に数えない
            polys = _polygons(self.own.geometry[city])
            body = max(polys, key=lambda q: q.area)
            x0, y0, x1, y1 = unary_union([q for q in polys if q.distance(body) <= 0.1]).bounds
            px, py = (x1 - x0) * WARD_PAD, (y1 - y0) * WARD_PAD
            return _fit(x0 - px, x1 + px, y0 - py, y1 + py)
        pad = 0.05
        if self.ward_bounds and code.startswith(WARD_PREFIX):
            x0, y0, x1, y1 = self.ward_bounds
        elif self.pref == "北海道" and self._view_area(code):
            x0, y0, x1, y1 = self._area_geom(self._view_area(code)).bounds
            pad = HOKKAIDO_PAD
        else:
            return self._core_view()
        px, py = (x1 - x0) * pad, (y1 - y0) * pad
        return _fit(x0 - px, x1 + px, y0 - py, y1 + py)

    def _core_view(self):
        """ふだんの視野。はめ込みの図が陸に重なって置けないときは、島のある向きへ視野を広げる。"""
        if self.core_view is None:
            x0, y0, x1, y1 = self.core_bounds
            px, py = (x1 - x0) * 0.05, (y1 - y0) * 0.05
            view = _fit(x0 - px, x1 + px, y0 - py, y1 + py)
            for _ in range(12):
                lay = self._layout(view)
                if lay is not None:
                    break
                # 置けなかった島の向きへ広げる
                bad = self._unplaced
                vx0, vx1, vy0, vy1 = view
                gx, gy = bad.centroid.x - (vx0 + vx1) / 2, bad.centroid.y - (vy0 + vy1) / 2
                dx, dy = (vx1 - vx0) * 0.12, (vy1 - vy0) * 0.12
                if abs(gx) * math.cos(math.radians(vy0)) >= abs(gy):
                    vx0, vx1 = (vx0, vx1 + dx) if gx > 0 else (vx0 - dx, vx1)
                else:
                    vy0, vy1 = (vy0, vy1 + dy) if gy > 0 else (vy0 - dy, vy1)
                view = _fit(vx0, vx1, vy0, vy1)
            if lay is None:  # 広げても置けなければ、向きを問わずに置く
                lay = self._layout(view, strict=False)
            self.core_view = view
            self.layouts[view] = lay or []
        return self.core_view

    def _view_area(self, code):
        """北海道の図で映す連携地域（札幌市も道央を映す）。"""
        return jpmaps.hokkaido_area(self.subprefs.get(code, ""))

    def _area_geom(self, area):
        key = ("in", area)
        if key not in self.outside:
            self.outside[key] = unary_union([g for c, g in self.own.geometry.items()
                                             if jpmaps.hokkaido_area(self.subprefs.get(c, "")) == area])
        return self.outside[key]

    # はめ込みの図（離れた島々）
    def _inset_rects(self, view):
        """[(図の中の位置 (left, bottom, w, h), 島の囲み, 添える文)]。ふだんの視野にだけ置く。"""
        if not self.insets or view != self._core_view():
            return []
        return self.layouts.get(view, [])

    def _layout(self, view, strict=True):
        """はめ込みの図を、都道府県の陸に重ならないように図の縁に付けて置く。置けない島があれば None。"""
        x0, x1, y0, y1 = view
        ky = 1 / math.cos(math.radians((y0 + y1) / 2))
        vb = box(x0, y0, x1, y1)

        def frac(g):  # 地図の座標 → 図の中の割合
            return shapely.affinity.affine_transform(g, [1 / (x1 - x0), 0, 0, 1 / (y1 - y0),
                                                         -x0 / (x1 - x0), -y0 / (y1 - y0)])
        # はめ込みの図に描く島々は、本図で隠れてもよい（はめ込みの図に出るので）
        mainland = self.pref_geom.intersection(vb).difference(unary_union(self.insets))
        own = frac(mainland).buffer(0.012)
        other = frac(unary_union(self.all[self.all.pref != self.pref].geometry.intersection(vb).tolist()))
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        per = W / (x1 - x0)
        out, taken = [], []
        for ib in self.insets:
            bx0, by0, bx1, by1 = ib.bounds
            bw, bh = (bx1 - bx0), (by1 - by0) / math.cos(math.radians((by0 + by1) / 2))
            # 縮尺は本図より大きくしない（大東諸島のような小さな島が、本図より大きく映らないように）
            w, h = bw * per / W, bh * per / H
            k = min(1.0, INSET_MAX[0] / w, INSET_MAX[1] / h)
            w, h = max(w * k, 0.12), max(h * k, 0.12)
            gx, gy = (bx0 + bx1) / 2 - cx, ((by0 + by1) / 2 - cy) * ky
            best = None
            while best is None:
                for side in ("left", "right", "bottom", "top"):
                    for t in np.linspace(0, 1, 21):
                        if side in ("left", "right"):
                            left = 0.0 if side == "left" else 1 - w
                            bottom = t * (1 - h)
                        else:
                            bottom = 0.0 if side == "bottom" else 1 - h
                            left = t * (1 - w)
                        r = box(left, bottom, left + w, bottom + h)
                        if r.intersects(own) or any(r.buffer(0.01).intersects(o) for o in taken):
                            continue
                        px, py = left + w / 2 - 0.5, bottom + h / 2 - 0.5
                        ang = math.atan2(gy, gx) - math.atan2(py * H, px * W)
                        turn = abs((ang + math.pi) % (2 * math.pi) - math.pi) / math.pi
                        if strict and turn > INSET_TURN:
                            continue
                        score = turn + other.intersection(r).area / r.area * 0.5
                        if best is None or score < best[0]:
                            best = (score, (left, bottom, w, h))
                if best is None:
                    if min(w, h) * 0.85 < INSET_MIN:
                        self._unplaced = ib
                        return None
                    w, h = w * 0.85, h * 0.85
            left, bottom, w, h = best[1]
            taken.append(box(left, bottom, left + w, bottom + h))
            out.append((best[1], (bx0, bx1, by0, by1), self._direction(ib)))
        return out

    def _direction(self, ib):
        """本図から島々への向きと距離（「南へ約120km」）。"""
        group = self.pref_geom.intersection(ib)
        a, b = shapely.ops.nearest_points(self.core_geom, group)
        lat = math.radians((a.y + b.y) / 2)
        dx, dy = (b.x - a.x) * 111.3 * math.cos(lat), (b.y - a.y) * 111.0
        km = math.hypot(dx, dy)
        c = group.centroid
        p = self.core_geom.centroid
        ang = math.degrees(math.atan2((c.y - p.y) * 111.0, (c.x - p.x) * 111.3 * math.cos(lat)))
        names = ["東", "北東", "北", "北西", "西", "南西", "南", "南東"]
        d = names[int(((ang + 22.5) % 360) // 45)]
        step = 100 if km >= 1000 else 10
        km = max(step, int(round(km / step)) * step)
        return f"本図から\n{d}へ約{km:,}km"

    def _draw_inset(self, fig, rect, ext, note=""):
        """はめ込みの図: 地形、市町村の境。問いの市町村の塗りは save で足す。"""
        left, bottom, w, h = rect
        x0, x1, y0, y1 = ext
        # 図の枠の縦横比に合わせて、囲みを広げる（余白を少し付ける）
        ky = 1 / math.cos(math.radians((y0 + y1) / 2))
        fw, fh = w * W, h * H
        px, py = (x1 - x0) * 0.06, (y1 - y0) * 0.06
        x0, x1, y0, y1 = x0 - px, x1 + px, y0 - py, y1 + py
        gw, gh = x1 - x0, (y1 - y0) * ky
        if gw / gh < fw / fh:
            c, gw = (x0 + x1) / 2, gh * fw / fh
            x0, x1 = c - gw / 2, c + gw / 2
        else:
            c, gh = (y0 + y1) / 2, gw * fh / fw / ky
            y0, y1 = c - gh / 2, c + gh / 2
        view = (x0, x1, y0, y1)
        vbox = box(x0, y0, x1, y1)
        near = self.all[self.all.geometry.intersects(vbox)]
        own = near[near.pref == self.pref]
        land = unary_union(near.geometry.tolist())
        ax = fig.add_axes(list(rect))
        ax.imshow(relief(view, land, size=(int(fw), int(fh))), extent=view, aspect=ky, interpolation="bilinear",
                  zorder=0)
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        ax.set_aspect(ky)
        ax.set_autoscale_on(False)
        ax.set_xticks([])
        ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_edgecolor("#555")
            sp.set_linewidth(1.2)
        own.boundary.plot(ax=ax, color="white", linewidth=1.4, zorder=4, aspect=None)
        own.boundary.plot(ax=ax, color=INK, linewidth=0.6, zorder=4.01, aspect=None)
        ax.set_xlabel("")  # geopandas が軸の説明（経度・緯度）を付けるので消す
        ax.set_ylabel("")
        if note:  # 本土との位置関係（向きと距離）
            font = maps.jp_font()
            ax.text(0.03, 0.97, note, transform=ax.transAxes, ha="left", va="top", fontproperties=font,
                    fontsize=9, color="#333", zorder=10,
                    path_effects=[pe.withStroke(linewidth=2.6, foreground="white")])
        return ax, view

    def _locator_rect(self, view, city):
        """区の図の小窓の置き場所（left, bottom, w, h）と、小窓に映す範囲。市に重ならない図の縁に置く。"""
        x0, x1, y0, y1 = view
        region = self._area_geom(self._view_area(city)) if self.pref == "北海道" else self.pref_geom
        rx0, ry0, rx1, ry1 = region.bounds
        px, py = (rx1 - rx0) * 0.04, (ry1 - ry0) * 0.04
        rx0, rx1, ry0, ry1 = rx0 - px, rx1 + px, ry0 - py, ry1 + py
        bw, bh = rx1 - rx0, (ry1 - ry0) / math.cos(math.radians((ry0 + ry1) / 2))
        k = min(LOCATOR_MAX[0] * W / bw, LOCATOR_MAX[1] * H / bh)
        w, h = bw * k / W, bh * k / H
        cg = shapely.affinity.affine_transform(self.own.geometry[city].intersection(box(x0, y0, x1, y1)),
                                               [1 / (x1 - x0), 0, 0, 1 / (y1 - y0), -x0 / (x1 - x0), -y0 / (y1 - y0)])
        cg = cg.buffer(0.01)
        best = None
        for _ in range(8):  # 市に重ならない隅を探す。どの隅も重なれば小さくする
            cands = []
            for left in (0.0, 1 - w):
                for bottom in (0.0, 1 - h):
                    r = box(left, bottom, left + w, bottom + h)
                    cands.append((r.intersection(cg).area, (left, bottom, w, h)))
            best = min(cands)
            if best[0] == 0:
                break
            w, h = w * 0.85, h * 0.85
        return best[1], (rx0, rx1, ry0, ry1), region

    def _draw_locator(self, fig, rect, ext, region, city):
        """区の図の小窓: 都道府県（北海道は連携地域）の白地図に、その市を色付けする。"""
        x0, x1, y0, y1 = ext
        ky = 1 / math.cos(math.radians((y0 + y1) / 2))
        ax = fig.add_axes(list(rect))
        ax.set_facecolor(SEA)
        vb = box(x0, y0, x1, y1)
        near = self.all[self.all.geometry.intersects(vb)]
        gpd.GeoSeries([unary_union(near.geometry.tolist())]).plot(ax=ax, color="#e4e1da", linewidth=0, aspect=None)
        inside = near[near.geometry.intersects(region.buffer(-0.001))] if region is not self.pref_geom \
            else near[near.pref == self.pref]
        inside.plot(ax=ax, facecolor="#f7f3e6", edgecolor="#a7a296", linewidth=0.35, aspect=None)
        gpd.GeoSeries([region]).boundary.plot(ax=ax, color="#555", linewidth=0.8, aspect=None)
        gpd.GeoSeries([self.own.geometry[city]]).plot(ax=ax, color="#e0a800", edgecolor="#6b5a10", linewidth=0.7,
                                                       aspect=None)
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        ax.set_aspect(ky)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_xlabel("")
        ax.set_ylabel("")
        for sp in ax.spines.values():
            sp.set_edgecolor("#555")
            sp.set_linewidth(1.2)

    def _base(self, view, ward_q=False, city=None):
        """ward_q: 問いが政令指定都市の区のとき。区の境を市町村の境と同じ太さで描く
        （ほかの問いの図では、区の境は細いまま。2026-12-22 に利用者の指示）。"""
        key = (view, ward_q, city)
        if key in self.figs:
            return self.figs[key]
        x0, x1, y0, y1 = view
        ky = 1 / math.cos(math.radians((y0 + y1) / 2))
        vbox = box(x0, y0, x1, y1)
        near = self.all[self.all.geometry.intersects(vbox)]
        own = near[near.pref == self.pref]
        land = unary_union(near.geometry.tolist())
        own_geom = unary_union(own.geometry.tolist())

        fig = plt.figure(figsize=(W / DPI, H / DPI), dpi=DPI)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.imshow(relief(view, land), extent=(x0, x1, y0, y1), aspect=ky, interpolation="bilinear", zorder=0)
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        ax.set_aspect(ky)
        ax.set_autoscale_on(False)
        ax.axis("off")
        rects = self._inset_rects(view)
        locator = self._locator_rect(view, city) if city else None
        avoid = [r for r, _, _ in rects] + ([locator[0]] if locator else [])
        lab = Labels(fig, ax, avoid=[(r[0] * W - 4, r[1] * H - 4, (r[0] + r[2]) * W + 4, (r[1] + r[3]) * H + 4)
                                     for r in avoid])

        # 湖、ほかの都道府県の覆い、川
        lakes = _osm("lakes")
        lakes = lakes[lakes.geometry.intersects(vbox)]
        if len(lakes):
            lakes.plot(ax=ax, facecolor=SEA, edgecolor=LAKE_EDGE, linewidth=0.5, zorder=1, aspect=None)
        other = near[near.pref != self.pref]
        if len(other):
            gpd.GeoSeries([unary_union(other.geometry.tolist())]).plot(
                ax=ax, color="white", alpha=0.45, linewidth=0, zorder=2, aspect=None)
        rivers = _osm("rivers")
        rivers = rivers[rivers.geometry.intersects(vbox)]
        if len(rivers):
            seen = rivers.geometry.intersection(vbox).length
            top = seen.sort_values(ascending=False).index[:RIVERS_MAX]
            rivers.loc[top].plot(ax=ax, color=RIVER, linewidth=1.3, zorder=3, aspect=None)

        # 市町村の境と県境。政令指定都市の区の境は、市町村の境の下に細く薄く
        wl = self.wards[self.wards.geometry.intersects(vbox)]
        if len(other):
            other.boundary.plot(ax=ax, color="#9a968c", linewidth=0.6, zorder=4, aspect=None)
        for lines, (w, halo) in ((wl.boundary if len(wl) else None, MUNI_LINE if ward_q else WARD_LINE),
                                 (own.boundary, MUNI_LINE)):
            if lines is not None:
                f = line_scale(view)
                lines.plot(ax=ax, color="white", linewidth=halo * f, zorder=4, aspect=None)
                lines.plot(ax=ax, color=INK, linewidth=w * f, zorder=4.01, aspect=None)

        # 鉄道
        rail = rails()
        rail = rail[rail.geometry.intersects(vbox)]
        _draw_rails(ax, rail)

        # 空港（敷地と飛行機の印）。名前は駅より先に置く
        ap = airports()
        ap = ap[ap.geometry.intersects(vbox)]
        if len(ap):
            ap.plot(ax=ax, color="#d9d5cf", edgecolor="#6d6a66", linewidth=0.8, zorder=4.5, aspect=None)  # 黄色の塗りの下
        own_buf = own_geom.buffer(0.02)
        for nm, g in ap.groupby("name"):
            c = unary_union(g.geometry.tolist()).centroid
            ax.text(c.x, c.y, "✈", fontfamily="DejaVu Sans", fontsize=13, color="#333", ha="center", va="center",
                    path_effects=[pe.withStroke(linewidth=2.6, foreground="white")], zorder=9.5)
            lab.block(c.x, c.y, 9)   # 空港の名前は出さない（小さくて読めないため。2026-12-22 に利用者の指示）

        # 航路と港
        self._ports(ax, lab, vbox, own_buf)

        # 駅: 3路線以上が通る駅と新幹線の駅のうち、多い順に
        st = stations()
        st = st.cx[x0:x1, y0:y1]
        st = st[st.geometry.within(own_buf)]
        lines_at = st.groupby("name")["line"].nunique()
        shin = set(st[st["kind"] == "1"]["name"])
        cand = [n for n in lines_at.index if lines_at[n] >= 3 or n in shin]
        cand = sorted(cand, key=lambda n: (-(n in shin), -lines_at[n]))
        placed = []
        span = x1 - x0
        for name in cand:
            if len(placed) >= STATIONS_MAX:
                break
            # 同じ名前の駅が離れて2つあることがある（会社ごとに別の場所）: いちばん大きいかたまりの中心
            pts = st[st["name"] == name].geometry
            p = unary_union(pts.tolist()).centroid
            if p.distance(pts.iloc[0]) > 0.05:
                p = pts.iloc[0]
            if any(p.distance(q) < span * 0.025 for q in placed):
                continue
            placed.append(p)
            # 駅の点は問いの市区町村の黄色の塗り（zorder 5）の下に描く（2026-12-22 に利用者の指示）
            ax.plot(p.x, p.y, "o", ms=5.5, mfc="white", mec="#222", mew=1.3, zorder=4.8)
            lab.block(p.x, p.y, 5)   # 駅の名前は出さない（小さくて読めないため。2026-12-22 に利用者の指示）

        # 路線名は出さない（小さくて読めないため。2026-12-22 に利用者の指示）

        insets = [self._draw_inset(fig, r, ext, note) for r, ext, note in rects]
        if locator:
            self._draw_locator(fig, locator[0], locator[1], locator[2], city)
        self.figs[key] = (fig, ax, lab, insets)
        return self.figs[key]

    def _ports(self, ax, lab, vbox, own_buf):
        """港を錨の印で描く。名前は出さない（2026-12-22 に利用者の指示。問いの地図では印だけ）。

        - 「日本の港湾一覧」の港（ports.tsv）: その都道府県の港すべて（位置が分かるもの）。
        - 一覧に無い、航路（OpenStreetMap）の長さ FERRY_MIN_KM 以上の端にある乗り場（OpenStreetMap）。
          一覧の港から2km 以内なら同じ港とみなす。
        """
        area = own_buf.buffer(0.03)
        pts = [Point(float(r["lon"]), float(r["lat"])) for r in ports() if r["lat"]]
        listed = [pt for pt in pts if vbox.contains(pt) and area.contains(pt)]
        # 航路の端の乗り場（航路の線そのものは描かない。2026-12-22 に利用者の指示でやめた）
        fer = _osm("ferries")
        fer = fer[fer.geometry.intersects(vbox) & (fer["km"] >= FERRY_MIN_KM)
                  & ~fer["name"].fillna("").str.contains("|".join(NG_FERRY))]
        ferry = []
        if len(fer):
            terms = _osm("terminals")
            terms = terms[terms.geometry.intersects(vbox.buffer(0.05)) & terms["name"].notna()]
            terms = terms[terms["name"].str.contains(r"[ぁ-んァ-ン一-龥]")
                          & ~terms["name"].str.fullmatch(GENERIC_PORT.pattern)]
            terms = terms[terms["name"].map(port_name).notna()]
            for ln in fer.geometry:
                for line in getattr(ln, "geoms", [ln]):
                    for end in (Point(line.coords[0]), Point(line.coords[-1])):
                        if not vbox.contains(end):
                            continue
                        d = terms.geometry.distance(end)
                        if (d < 0.02).any():
                            ferry.append(terms.geometry[d.idxmin()])
        ferry = [pt for pt in ferry if area.contains(pt) and not any(pt.distance(q) < 0.02 for q in listed)]
        anchors = []
        for p in listed + ferry:
            if any(p.distance(q) < 0.008 for q in anchors):
                continue                      # 同じ港のいくつもの乗り場は印を1つに
            anchors.append(p)
            ax.text(p.x, p.y, "⚓", fontfamily="DejaVu Sans", fontsize=10.5, color=PORT, ha="center", va="center",
                    path_effects=[pe.withStroke(linewidth=2.4, foreground="white")], zorder=9.4)
            lab.block(p.x, p.y, 7)

    def _area(self, code):
        """北海道の市町村なら、その連携地域の名前。札幌市とその区、ほかの都府県は空。"""
        if self.pref != "北海道" or code in self.wards.index or code == SAPPORO:
            return ""
        return jpmaps.hokkaido_area(self.subprefs.get(code, ""))

    def _outside(self, area):
        if area not in self.outside:
            others = [g for c, g in self.own.geometry.items()
                      if jpmaps.hokkaido_area(self.subprefs.get(c, "")) != area]
            self.outside[area] = unary_union(others)
        return self.outside[area]

    def save(self, code, out_path):
        """都道府県の図。code の市町村（政令指定都市の区でもよい）を黄色く塗り、WebP で保存する。"""
        layer = self.mixed if code in self.wards.index else self.all
        target = layer.geometry[code]
        view = self.view(code)
        ward_q = code in self.wards.index
        fig, ax, lab, insets = self._base(view, ward_q=ward_q, city=self.wards.city[code] if ward_q else None)
        x0, x1, y0, y1 = view
        added = []
        tg = gpd.GeoSeries([target])
        n = len(ax.collections)
        tg.plot(ax=ax, color=YELLOW, alpha=0.5, linewidth=0, zorder=5, aspect=None)
        # 陸の境は太く、海岸線は細く（小さな島が多い市町村で、島が黒くつぶれないように）
        others = layer.geometry[layer.geometry.intersects(target.buffer(0.01)) & (layer.index != code)]
        land = unary_union(others.tolist()).buffer(0.0008) if len(others) else Point(0, 0).buffer(1e-9)
        border, coast = target.boundary.intersection(land), target.boundary.difference(land)
        area = self._area(code)
        if area:
            # 北海道: 問いの市町村の連携地域の外を白く覆う（札幌市とその区は覆わない）
            gpd.GeoSeries([self._outside(area)]).plot(ax=ax, color="white", alpha=AREA_WASH, linewidth=0,
                                                     zorder=4.4, aspect=None)
        if layer is self.mixed:
            # 区の問いの図: その市の外を白く覆い、市の全体が分かるようにする
            city = self.own.geometry[self.wards.city[code]]
            wash = box(x0, y0, x1, y1).difference(city)
            gpd.GeoSeries([wash]).plot(ax=ax, color="white", alpha=CITY_WASH, linewidth=0, zorder=4.4, aspect=None)
        f = line_scale(view)
        for geom, halo, w in ((coast, 2.6 * f, 1.2 * f), (border, TARGET_LINE[1] * f, TARGET_LINE[0] * f)):
            if not geom.is_empty:
                g = gpd.GeoSeries([geom])
                g.plot(ax=ax, color="white", linewidth=halo, zorder=6, aspect=None)
                g.plot(ax=ax, color=INK, linewidth=w, zorder=6.1, aspect=None)
        added += ax.collections[n:]
        main = max(_polygons(target), key=lambda g: g.area)
        mx0, my0, mx1, my1 = main.bounds
        if (mx1 - mx0) < (x1 - x0) * SMALL_RATIO and (my1 - my0) < (y1 - y0) * SMALL_RATIO:
            p = main.representative_point()
            added += ax.plot(p.x, p.y, marker="o", markersize=22, markerfacecolor="none",
                             markeredgecolor="white", markeredgewidth=4.5, zorder=6.2)
            added += ax.plot(p.x, p.y, marker="o", markersize=22, markerfacecolor="none",
                             markeredgecolor=INK, markeredgewidth=2.2, zorder=6.3)
        # はめ込みの図にも、問いの市町村を塗る（島の市町村は、はめ込みの図にだけ出る）
        for iax, (ix0, ix1, iy0, iy1) in insets:
            ibox = box(ix0, iy0, ix1, iy1)
            if not target.intersects(ibox):
                continue
            part = target.intersection(ibox)
            n = len(iax.collections)
            gpd.GeoSeries([part]).plot(ax=iax, color=YELLOW, alpha=0.55, linewidth=0, zorder=5, aspect=None)
            gpd.GeoSeries([part.boundary]).plot(ax=iax, color="white", linewidth=1.8, zorder=6, aspect=None)
            gpd.GeoSeries([part.boundary]).plot(ax=iax, color=INK, linewidth=0.9, zorder=6.1, aspect=None)
            iax.set_xlabel("")
            iax.set_ylabel("")
            added += iax.collections[n:]
            polys = _polygons(part)
            if polys:
                big = max(polys, key=lambda g: g.area)
                bx0, by0, bx1, by1 = big.bounds
                if (bx1 - bx0) < (ix1 - ix0) * 0.12 and (by1 - by0) < (iy1 - iy0) * 0.12:
                    p = big.representative_point()
                    added += iax.plot(p.x, p.y, marker="o", markersize=16, markerfacecolor="none",
                                      markeredgecolor="white", markeredgewidth=4, zorder=6.2)
                    added += iax.plot(p.x, p.y, marker="o", markersize=16, markerfacecolor="none",
                                      markeredgecolor=INK, markeredgewidth=2, zorder=6.3)
        hide = target.buffer(0.004)
        hidden = [t for p, t in lab.items if hide.contains(p) and t.get_visible()]
        for t in hidden:
            t.set_visible(False)
        buf = io.BytesIO()
        fig.savefig(buf, dpi=DPI, format="png")
        Image.open(buf).convert("RGB").save(out_path, "WEBP", quality=WEBP_QUALITY, method=6)
        for a in added:
            a.remove()
        for t in hidden:
            t.set_visible(True)
