"""海外領土など（territories.tsv）のカード。国デッキの build.py から呼ぶ（型は territories.toml）。

地図の下地は、国のカードの Natural Earth 1:5000万の国境（国ごとに1つの形）ではなく、
同じ縮尺の「map units」（フランスの海外県・ヤンマイエン島などを本国と分けてある）を使う。
1:5000万に無いもの（ジブラルタル・ブーベ島・合衆国領有小離島・アクロティリなど）は、1:1000万から足して、
重なる国の形からは切り抜く。
"""
import urllib.request
import zipfile
import io

import geopandas as gpd
import pandas as pd

from ankigen import data, deck, flags, maps

UNITS_DIR = maps.ROOT / "cache" / "ne50_units"
NE_BASE = "https://naciscdn.org/naturalearth/{scale}/cultural/{name}.zip"
USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"
# 1:1000万の map units から足す（1:5000万に無いか、形が足りないもの）。{GEOUNIT: 仮のコード}
FROM_10M = {"Bouvet Island": "BV", "Akrotiri Sovereign Base Area": "XA", "Dhekelia Sovereign Base Area": "XD",
            "Clipperton Island": "XC", "Coral Sea Islands": "XR", "Gibraltar": "GI",
            "Saint Martin": "MF", "Sint Maarten": "SX",  # 1つの島を南北に分ける境が、1:5000万では粗い
            "Saint Helena": "SH"}  # 1:5000万のセントヘレナには、トリスタンダクーニャが無い
RECODE_50M = {"Jan Mayen": "SJ", "Ashmore and Cartier Islands": "XS"}  # 1:5000万の map units で、別の国のコードになっているもの


def _layer(scale, name):
    d = UNITS_DIR / name
    shp = d / f"{name}.shp"
    if not shp.exists():
        d.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(NE_BASE.format(scale=scale, name=name), headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=300) as res:
            zipfile.ZipFile(io.BytesIO(res.read())).extractall(d)
    return gpd.read_file(shp)


_world = None
# 地図: 広域図（答えの面は名前あり・問いの面は名前なし）と拡大図（答えの面は政庁所在地と名前あり・問いの面は無し）。
# 問いの面に拡大図も出すのは、広域図では区別できない所（キプロス島のアクロティリとデケリアなど）があるため
KINDS = ("wide", "zoom", "quiz", "quizzoom")
# 拡大図の範囲（西, 東, 南, 北）。決まった寄り方では区別できない所だけ
ZOOM_VIEW = {"mf": (-63.5, -62.7, 17.75, 18.35), "sx": (-63.5, -62.7, 17.75, 18.35)}
SMALL_DEG = 1.0       # 差し渡しがこれより小さい地域は、拡大図を地域のまわり（SMALL_VIEW_DEG 四方）まで寄せる（アンギラなど）
SMALL_VIEW_DEG = 2.0
WHOLE_ISLAND = {"xa", "xd"}  # 寄せない（島全体が映らないと、アクロティリとデケリアが区別できない）


def zoom_view(code):
    """拡大図の範囲。決まった寄り方でよければ None。"""
    if code in ZOOM_VIEW:
        return ZOOM_VIEW[code]
    if code in WHOLE_ISLAND:
        return None
    g = world()
    geom = g[g[maps.CODE_COL].str.lower() == code].geometry.iloc[0]
    x0, y0, x1, y1 = geom.bounds
    if max(x1 - x0, y1 - y0) >= SMALL_DEG:
        return None
    cx, cy, h = (x0 + x1) / 2, (y0 + y1) / 2, SMALL_VIEW_DEG / 2
    return (cx - h, cx + h, cy - h, cy + h)


def world():
    """海外領土を1つずつ分けた世界（列は maps.CODE_COL と geometry）。"""
    global _world
    if _world is not None:
        return _world
    col = maps.CODE_COL
    units = _layer("50m", "ne_50m_admin_0_map_units")
    units[col] = [RECODE_50M.get(g, c) for g, c in zip(units["GEOUNIT"], units[col])]
    add = []
    u10 = _layer("10m", "ne_10m_admin_0_map_units")
    for g, code in FROM_10M.items():
        add.append((code, u10[u10["GEOUNIT"] == g].geometry.union_all()))
    countries10 = maps.world10()
    add.append(("UM", countries10[countries10[col] == "UM"].geometry.union_all()))
    sub = _layer("50m", "ne_50m_admin_0_map_subunits")
    add.append(("XP", sub[sub["SUBUNIT"] == "Peter I Island"].geometry.union_all()))
    add_codes = {c for c, _ in add}
    units = units[~units[col].isin(add_codes)]
    # -99（係争地など）は1つずつ、ほかはコードごとに1つの形にまとめる（イギリスの4つの地方など）
    keep = units[units[col] == "-99"][[col, "geometry"]]
    merged = units[units[col] != "-99"].dissolve(by=col).reset_index()[[col, "geometry"]]
    gdf = pd.concat([keep, merged], ignore_index=True)
    cut = gpd.GeoSeries([g for _, g in add]).union_all().buffer(0.02)
    gdf["geometry"] = [g.difference(cut) if g.intersects(cut) else g for g in gdf.geometry]
    gdf = pd.concat([gdf, gpd.GeoDataFrame({col: [c for c, _ in add], "geometry": [g for _, g in add]},
                                           crs=gdf.crs)], ignore_index=True)
    gdf = gdf[~gdf.geometry.is_empty]
    _world = gpd.GeoDataFrame(gdf, geometry="geometry", crs=units.crs).reset_index(drop=True)
    return _world


def population_text(value, year):
    n = int(value)
    if n >= 100_000:
        text = f"約{round(n / 10_000):,}万人"
    elif n >= 10_000:
        text = f"約{n / 10_000:.1f}万人"
    else:
        text = f"{n:,}人"
    when = f"（{year}年）" if year else ""
    return f'<span class="num">{text}</span><span class="s-small" style="white-space:nowrap"> {when}</span>'


def notes(deck_dir, media, countries, redraw=False, only=()):
    """海外領土のノート。countries は countries.tsv の行（領有国の名前と、地図のラベルに使う）。"""
    rows = data.read_tsv(deck_dir / "territories.tsv")
    country_name = {r["code"]: r["name_ja"] for r in countries}
    names_ja = dict(country_name)
    names_ja.update({r["code"]: r["name_ja"] for r in rows})
    out = []
    todo = [r for r in rows if not only or r["code"] in only]
    need = [r for r in todo if redraw or not all((media.dir / f"territory_{r['code']}_{k}.webp").exists()
                                                  for k in KINDS)]
    if need:  # 国のカードの地図と同じ描き方で、下地だけ差し替える
        saved, saved_wrap = maps._world, getattr(maps, "_world_wrap", None)
        maps._world, maps._world_wrap = world(), None
        try:
            for r in need:
                code = r["code"]
                wide, zoom, quiz, quiz_zoom = (media.dir / f"territory_{code}_{k}.webp" for k in KINDS)
                capital = None
                if r["capital_ja"] and r["capital_lat"]:
                    capital = (r["capital_ja"], float(r["capital_lon"]), float(r["capital_lat"]))
                ok = maps.render_country_wide(code, names_ja, wide) \
                    and maps.render_country_wide(code, names_ja, quiz, names=False) \
                    and maps.render_country_zoom(code, zoom, capital, names_ja, zoom_view(code)) \
                    and maps.render_country_zoom(code, quiz_zoom, None, {}, zoom_view(code))
                if not ok:
                    print(f"[warn] 海外領土 {code}: 地図のデータに無いので地図なし")
        finally:
            maps._world, maps._world_wrap = saved, saved_wrap
    for r in todo:
        code = r["code"]
        files = {k: f"territory_{code}_{k}.webp" for k in KINDS}
        if not all((media.dir / f).exists() for f in files.values()):
            print(f"[skip] 海外領土 {code}: 地図なし")
            continue
        flag = media.ensure(f"territory_{code}_flag", r["flag"], 500) if r["flag"] else None
        paths = [media.dir / f for f in files.values()] + ([media.dir / flag] if flag else [])
        sov = country_name.get(r["sovereign"], r["sovereign"])
        sov_icon = flags.icon(media.dir, r["sovereign"], "territory_sov_")  # 領有国の名前の前の小さい国旗
        if sov_icon:
            paths.append(media.dir / sov_icon)
        out.append({
            "id": code,
            "fields": {
                "Code": code,
                "Name": r["name_ja"],
                "NameEn": r["name_en"],
                "Sovereign": sov,
                "Kind": r["kind"],
                "Capital": r["capital_ja"],
                "Population": population_text(r["population"], r["population_year"]) if r["population"] else "",
                "Note": r["note"],
                "Flag": deck.img(flag, media.dir / flag) if flag else "",
                "FlagCredit": media.credit_line(flag) if flag else "",
                "MapWide": deck.img(files["wide"]),
                "MapZoom": deck.img(files["zoom"]),
                "MapQuiz": deck.img(files["quiz"]),
                "MapQuizZoom": deck.img(files["quizzoom"]),
                "SovereignFlag": flags.item(sov, sov_icon),
                "Source": "地図: Natural Earth（陰影は Mapzen Terrain Tiles）　基本情報: Wikidata、ウィキペディア日本語版",
            },
            "media": paths,
            "tags": ["海外領土::" + sov],
        })
    return out
