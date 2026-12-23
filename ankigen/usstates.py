"""アメリカ合衆国の州（所在地を問うデッキで、アメリカのものは州まで答えさせる。2026-12-23 に利用者の求めで足した）。

州の形は Natural Earth の1:5000万の州・県のデータ、名前は decks/countries/us_states.tsv。
地図には州境を国境より細く薄く描く（市区町村デッキの、政令指定都市の区の境と同じ考え方）。
首都ワシントンD.C.（コロンビア特別区）と、プエルトリコなどの海外の領土は、どの州にも属さないが、
州と同じく、その行政区分の正式名称を答える（2026-12-23 に利用者の指示。州に入っているかではなく、
どの行政区分に入っているかが大事なので）。
"""
import urllib.request
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point, box
from shapely.ops import linemerge, unary_union

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache" / "us_states"
URL = "https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_1_states_provinces.zip"
AGENT = "anki-deck-builder/0.1 (study deck generator)"
NEAR_DEG = 0.3        # 州の形（1:5000万で粗い）から外れた海岸の点は、これより近い州に入れる
EDGE = "#3d3a36"      # 州境の色
EDGE_W = 0.75         # 州境の太さ（国境は 0.6 の実線。州境は破線にして見分ける。2026-12-23 に 0.35 の実線では見づらいとの指摘で変えた）
EDGE_DASH = (0, (4, 1.6))   # 州境の破線の形

# 州でない行政区分の日本語の正式名称（略号は郵便の略号。海外の領土は Natural Earth の国境データの ISO コードと同じ）
DIVISIONS = {
    "DC": "コロンビア特別区",
    "PR": "プエルトリコ自治連邦区",
    "GU": "グアム",
    "VI": "アメリカ領ヴァージン諸島",
    "AS": "アメリカ領サモア",
    "MP": "北マリアナ諸島自治連邦区",
}

# 正式名称とちがう通称（答えは正式名称。裏面に通称も添える。2026-12-23 に利用者の指示）
COMMON = {
    "コロンビア特別区": "ワシントンD.C.",
    "プエルトリコ自治連邦区": "プエルトリコ",
    "北マリアナ諸島自治連邦区": "北マリアナ諸島",
}

_shapes = _borders = _dc_geom = _terr = None


def with_common(name):
    """裏面に出す名前（HTML）。通称があれば小さく添える。"""
    import html
    common = COMMON.get(name)
    return html.escape(name) + (f'<span class="s-small">（通称: {html.escape(common)}）</span>' if common else "")


def table():
    """{略号: (日本語名, 英語名)}（50州）。"""
    out = {}
    for line in (ROOT / "decks" / "countries" / "us_states.tsv").read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or line.startswith("id\t") or not line.strip():
            continue
        code, ja, en = line.split("\t")[:3]
        out[code] = (ja, en)
    return out


def shapes():
    """50州とコロンビア特別区の形。日本語名（「カリフォルニア州」）が索引の GeoDataFrame。"""
    global _shapes
    if _shapes is None:
        z = CACHE / "admin1.zip"
        if not z.exists():
            CACHE.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(URL, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(req, timeout=300) as res:
                z.write_bytes(res.read())
        g = gpd.read_file(f"zip://{z}!ne_50m_admin_1_states_provinces.shp")
        g = g[g["iso_a2"] == "US"]
        names = table()
        names["DC"] = (DIVISIONS["DC"], "District of Columbia")
        g = g[g["postal"].isin(names)]
        _shapes = gpd.GeoDataFrame({"code": list(g["postal"])}, geometry=list(g.geometry), crs=g.crs,
                                   index=[names[c][0] for c in g["postal"]])
    return _shapes


def borders():
    """州どうしの境の線（海岸線は国の形で描くので含めない）。"""
    global _borders
    if _borders is None:
        g = gpd.read_file(f"zip://{CACHE / 'admin1.zip'}!ne_50m_admin_1_states_provinces.shp")
        g = g[g["iso_a2"] == "US"]          # ワシントンD.C. の境も描く
        geoms = list(g.geometry)
        lines = []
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
    if _dc_geom is not None:
        return _dc_geom
    g = gpd.read_file(f"zip://{CACHE / 'admin1.zip'}!ne_50m_admin_1_states_provinces.shp")
    _dc_geom = g[(g["iso_a2"] == "US") & (g["postal"] == "DC")].geometry.iloc[0]
    return _dc_geom


def territories():
    """海外の領土（プエルトリコなど）の形。日本語の正式名称が索引の GeoDataFrame（1:1000万の国境データ）。"""
    global _terr
    if _terr is None:
        from ankigen import maps
        w = maps.world10()
        w = w[w[maps.CODE_COL].isin([c for c in DIVISIONS if c != "DC"])]
        _terr = gpd.GeoDataFrame(geometry=list(w.geometry), crs=w.crs,
                                 index=[DIVISIONS[c] for c in w[maps.CODE_COL]])
    return _terr


def shape(name):
    """州・特別区・海外の領土の形。"""
    g = shapes()
    return g.loc[name].geometry if name in g.index else territories().loc[name].geometry


def state_at(lon, lat):
    """その地点のある州（コロンビア特別区・プエルトリコ自治連邦区などの、州でない行政区分も含む）の日本語の正式名称。
    アメリカのどの行政区分にもなければ空。"""
    g = shapes()
    p = Point(lon, lat)
    if _dc().buffer(0.03).contains(p):   # 1:5000万ではコロンビア特別区がバージニア州と重なるので、先に見る
        return DIVISIONS["DC"]
    for name, s in zip(territories().index, territories().geometry):
        if s.buffer(0.1).contains(p):
            return name
    hit = [n for n, s in zip(g.index, g.geometry) if s.contains(p)]
    if hit:
        return hit[0]
    d, name = min((s.distance(p), n) for n, s in zip(g.index, g.geometry))
    return name if d < NEAR_DEG else ""


def states_in(geom, min_share=0.02):
    """形（面・線・点）が通る州の日本語名（重なりの大きい順）。面は重なりが全体の min_share 未満の州を除く。"""
    g = shapes()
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
    """州境を細く描く（国境より下に重ねる）。extent は (x0, x1, y0, y1)。"""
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
