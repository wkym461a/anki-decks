"""国の中の行政区分（所在地を問うデッキで、いくつかの国は国の中の区分まで答えさせる）。

- アメリカ合衆国: 州（2026-12-23 に利用者の求めで足した）。首都ワシントンD.C.（コロンビア特別区）と、
  プエルトリコなどの海外の領土は、どの州にも属さないが、州と同じく、その行政区分の正式名称を答える
  （州に入っているかではなく、どの行政区分に入っているかが大事なので）。
- 中国: 省・自治区・直轄市・特別行政区（2026-12-23 に利用者の指示。これで全域を覆う）。
  香港・マカオは国境データでは別の地域だが、中国の特別行政区として答える。台湾はこれまでどおり「台湾」。
- イギリス: イングランド・スコットランド・ウェールズ・北アイルランドの4つの国（2026-12-23 に利用者の指示）。
  海外領土（バミューダ諸島など）と王室属領（マン島など）は、これまでどおりそれぞれの地域として答える。
ほかの国は国まで（利用者の指示）。

形は Natural Earth（アメリカと中国は1:5000万の州・県のデータ、イギリスの4つの国は1:1000万の国の区分のデータ、
海外の領土と特別行政区は1:1000万の国境データ）。名前はアメリカの州が decks/countries/us_states.tsv、
中国の省などとイギリスの4つの国は Natural Earth の日本語名。
地図には区分の境を国境より細い破線で描く（市区町村デッキの、政令指定都市の区の境と同じ考え方）。
"""
import html
import urllib.request
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point, box
from shapely.ops import linemerge, unary_union

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache" / "divisions"
ADMIN1 = ROOT / "cache" / "us_states" / "admin1.zip"     # 1:5000万の州・県（アメリカと中国が入っている）
ADMIN1_URL = "https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_1_states_provinces.zip"
UNITS = CACHE / "map_units10.zip"                         # 1:1000万の国の区分（イギリスの4つの国が入っている）
UNITS_URL = "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_0_map_units.zip"
AGENT = "anki-deck-builder/0.1 (study deck generator)"
NEAR_DEG = 0.3        # 区分の形（粗い）から外れた海岸の点は、これより近い区分に入れる
EDGE = "#3d3a36"      # 区分の境の色
EDGE_W = 0.75         # 区分の境の太さ（国境は 0.6 の実線。区分の境は破線にして見分ける。2026-12-23 に 0.35 の実線では見づらいとの指摘で変えた）
EDGE_DASH = (0, (4, 1.6))   # 区分の境の破線の形

# 区分まで答える国（国のコード: 日本語の国名）
COUNTRIES = {"us": "アメリカ合衆国", "cn": "中国", "gb": "イギリス"}

# 国境データでは別の地域だが、上の国の行政区分として答えるもの（国境データの ISO コード: (国, 日本語の正式名称)）
TERRITORIES = {
    "pr": ("us", "プエルトリコ自治連邦区"),
    "gu": ("us", "グアム"),
    "vi": ("us", "アメリカ領ヴァージン諸島"),
    "as": ("us", "アメリカ領サモア"),
    "mp": ("us", "北マリアナ諸島自治連邦区"),
    "hk": ("cn", "香港特別行政区"),
    "mo": ("cn", "マカオ特別行政区"),
}
DC = "コロンビア特別区"
# 国境データの点を地域に入れるときの余裕（度）。香港・マカオは隣の深圳・珠海を取り込まないよう余裕なし
TERRITORY_PAD = {"us": 0.1, "cn": 0.0}

# 正式名称とちがう通称（答えは正式名称。裏面に通称も添える。2026-12-23 に利用者の指示）
COMMON = {
    "コロンビア特別区": "ワシントンD.C.",
    "プエルトリコ自治連邦区": "プエルトリコ",
    "北マリアナ諸島自治連邦区": "北マリアナ諸島",
    "香港特別行政区": "香港",
    "マカオ特別行政区": "マカオ",
}

_shapes = _borders = _dc_geom = _terr = None


def _download(path, url):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": AGENT})
        with urllib.request.urlopen(req, timeout=300) as res:
            path.write_bytes(res.read())


def _admin1():
    _download(ADMIN1, ADMIN1_URL)
    return gpd.read_file(f"zip://{ADMIN1}!ne_50m_admin_1_states_provinces.shp")


def _units():
    _download(UNITS, UNITS_URL)
    g = gpd.read_file(f"zip://{UNITS}!ne_10m_admin_0_map_units.shp")
    g = g[g["ISO_A2_EH"] == "GB"].copy()
    # スコットランドの形に入っている、はるか西の岩礁ロッコール（西経13度）は除く（図がそこまで広がるので）
    g["geometry"] = [unary_union([p for p in getattr(x, "geoms", [x]) if p.bounds[0] > -12]) for x in g.geometry]
    return g


def country_of(code):
    """所在地のコード（国境データの ISO コード、小文字）から、区分まで答える国のコード。区分まで答えないなら空。"""
    code = (code or "").lower()
    if code in TERRITORIES:
        return TERRITORIES[code][0]
    return code if code in COUNTRIES else ""


def with_common(name):
    """裏面に出す名前（HTML）。通称があれば小さく添える。"""
    common = COMMON.get(name)
    return html.escape(name) + (f'<span class="s-small">（通称: {html.escape(common)}）</span>' if common else "")


def us_table():
    """{略号: (日本語名, 英語名)}（アメリカの50州）。"""
    out = {}
    for line in (ROOT / "decks" / "countries" / "us_states.tsv").read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or line.startswith("id\t") or not line.strip():
            continue
        code, ja, en = line.split("\t")[:3]
        out[code] = (ja, en)
    return out


def shapes():
    """国境データの中の区分（アメリカの50州とコロンビア特別区、中国の31の省・自治区・直轄市、イギリスの4つの国）の形。
    日本語名（「カリフォルニア州」「広東省」「スコットランド」）が索引で、country 列が国のコードの GeoDataFrame。"""
    global _shapes
    if _shapes is None:
        a = _admin1()
        us = a[a["iso_a2"] == "US"]
        names = us_table()
        names["DC"] = (DC, "District of Columbia")
        us = us[us["postal"].isin(names)]
        cn = a[a["iso_a2"] == "CN"]
        gb = _units()
        idx = [names[c][0] for c in us["postal"]] + list(cn["name_ja"]) + list(gb["NAME_JA"])
        geoms = list(us.geometry) + list(cn.geometry) + list(gb.geometry)
        country = ["us"] * len(us) + ["cn"] * len(cn) + ["gb"] * len(gb)
        _shapes = gpd.GeoDataFrame({"country": country}, geometry=geoms, crs=a.crs, index=idx)
        assert _shapes.index.is_unique and len(cn) == 31 and len(gb) == 4, "区分のデータが思っていたものとちがう"
    return _shapes


def borders():
    """区分どうしの境の線（国境・海岸線は国の形で描くので含めない）。"""
    global _borders
    if _borders is None:
        g = shapes()
        lines = []
        for c in COUNTRIES:
            geoms = list(g[g["country"] == c].geometry)
            for i, a in enumerate(geoms):
                for b in geoms[i + 1:]:
                    if a.intersects(b):
                        s = a.boundary.intersection(b.boundary)
                        if not s.is_empty and s.length > 0:
                            lines.append(s)
        _borders = linemerge(unary_union(lines))   # 細切れの線をつなぐ（破線の模様が切れ目ごとに始めからにならないように）
    return _borders


def _dc():
    global _dc_geom
    if _dc_geom is None:
        _dc_geom = shapes().loc[DC].geometry
    return _dc_geom


def territories():
    """海外の領土・特別行政区の形。日本語の正式名称が索引で、country 列と code 列のある GeoDataFrame（1:1000万の国境データ）。"""
    global _terr
    if _terr is None:
        from ankigen import maps
        w = maps.world10()
        w = w[w[maps.CODE_COL].str.lower().isin(TERRITORIES)]
        codes = list(w[maps.CODE_COL].str.lower())
        _terr = gpd.GeoDataFrame({"country": [TERRITORIES[c][0] for c in codes], "code": codes},
                                 geometry=list(w.geometry), crs=w.crs, index=[TERRITORIES[c][1] for c in codes])
    return _terr


def names():
    """すべての区分の日本語名。"""
    return list(shapes().index) + list(territories().index)


def shape(name):
    """区分の形。"""
    g = shapes()
    return g.loc[name].geometry if name in g.index else territories().loc[name].geometry


def country_of_name(name):
    """区分の国のコード。"""
    g = shapes()
    return g.loc[name, "country"] if name in g.index else territories().loc[name, "country"]


def territory_code(name):
    """海外の領土・特別行政区なら、その国境データのコード（小文字）。ほかは None。"""
    t = territories()
    return t.loc[name, "code"] if name in t.index else None


def at(lon, lat, code):
    """所在地のコードが code（国境データの ISO コード）の、その地点のある区分の日本語の正式名称。
    区分まで答えない国なら空。"""
    code = (code or "").lower()
    country = country_of(code)
    if not country:
        return ""
    if code in TERRITORIES:
        return TERRITORIES[code][1]
    p = Point(lon, lat)
    if country == "us" and _dc().buffer(0.03).contains(p):   # 1:5000万ではコロンビア特別区がバージニア州と重なるので、先に見る
        return DC
    t = territories()
    pad = TERRITORY_PAD.get(country, 0)
    for name, s in zip(t[t["country"] == country].index, t[t["country"] == country].geometry):
        if (s.buffer(pad) if pad else s).contains(p):
            return name
    g = shapes()
    g = g[g["country"] == country]
    hit = [n for n, s in zip(g.index, g.geometry) if s.contains(p)]
    if hit:
        return hit[0]
    d, name = min((s.distance(p), n) for n, s in zip(g.index, g.geometry))
    return name if d < NEAR_DEG else ""


def within(geom, country, min_share=0.02):
    """形（面・線・点）が通る、国 country の区分の日本語名（重なりの大きい順）。面は重なりが全体の min_share 未満の区分を除く。"""
    g = shapes()
    g = g[g["country"] == country]
    out = []
    for name, s in zip(g.index, g.geometry):
        if not s.intersects(geom):
            continue
        part = s.intersection(geom)
        size = part.area if geom.area else part.length if geom.length else 1
        whole = geom.area or geom.length or 1
        if size / whole >= min_share or (not geom.area and not geom.length):
            out.append((size, name))
    return [n for _, n in sorted(out, reverse=True)]


def draw(ax, extent, ref_x=None, zorder=1.05):
    """区分の境を細い破線で描く（国境より下に重ねる）。extent は (x0, x1, y0, y1)。"""
    from ankigen.maps import shift_lon
    x0, x1, y0, y1 = extent
    geom = borders()
    if ref_x is not None:
        geom = shift_lon(geom, ref_x)
    vb = box(x0, y0, x1, y1)
    if not geom.intersects(vb):
        return
    clip = geom.intersection(vb)
    s = gpd.GeoSeries([clip])
    s.plot(ax=ax, color="white", linewidth=1.6, alpha=0.85, aspect=None, zorder=zorder)
    s.plot(ax=ax, color=EDGE, linewidth=EDGE_W, linestyle=EDGE_DASH, aspect=None, zorder=zorder + 0.01)
