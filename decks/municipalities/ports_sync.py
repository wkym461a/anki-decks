"""日本の港湾の一覧（ports.tsv）を作る。市区町村デッキの地形の地図に、港の錨の印を描くのに使う（名前は出さない）。

    .venv/bin/python decks/municipalities/ports_sync.py

- 港の名前・種別（国際戦略港湾・国際拠点港湾・重要港湾・地方港湾・56条港湾）・都道府県:
  日本語版ウィキペディア「日本の港湾一覧」（2023年4月1日現在の993港。国土交通省の港湾管理者一覧表による）。
- 位置: 各港の記事の座標（ウィキペディア）→ 無ければ Wikidata の座標 → 無ければ OpenStreetMap で同じ名前の
  港・港湾地区・乗り場など（その都道府県の中か近く）の位置。どれも無い港は位置が空（地図に描かない）。
  国土数値情報の港湾データ（C02）は「非商用」の条件なので使わない。
取ってきたものは cache/ports/ に置く（2回目からはそれを使う。--fresh で取り直す）。
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data, jpmaps  # noqa: E402

CACHE = ROOT / "cache" / "ports"
UA = {"User-Agent": "anki-deck-builder/0.1 (study deck generator)"}
LIST_PAGE = "日本の港湾一覧"
OUT = DECK_DIR / "ports.tsv"
CLASSES = ["国際戦略港湾", "国際拠点港湾", "重要港湾", "地方港湾", "56条港湾"]
# OpenStreetMap の地物のうち、港そのものらしいもの（バス停などの「〜港」を避ける）
PORTISH = re.compile(r'harbour|seamark:type"=>"harbour|landuse=port|"industrial"=>"port"|ferry_terminal|'
                     r'"leisure"=>"marina"|"waterway"=>"dock"')


def get(url, params, post=False):
    data_ = urllib.parse.urlencode(params).encode()
    for _ in range(8):
        try:
            req = urllib.request.Request(url, data=data_ if post else None, headers=UA) if post else \
                urllib.request.Request(url + "?" + data_.decode(), headers=UA)
            return json.load(urllib.request.urlopen(req, timeout=60))
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            wait = int(e.headers.get("Retry-After") or 20)
            print(f"  混んでいるので {wait + 5} 秒待つ", flush=True)
            time.sleep(wait + 5)
    raise SystemExit("問い合わせを断られ続けたのでやめる")


def parse_list(wikitext):
    """[{pref, cls, name, title}]。見出しが都道府県（北海道と沖縄県は2段目の見出し）、「;」の行が種別。"""
    rows, pref, cls = [], None, None
    for line in wikitext.splitlines():
        m = re.match(r"^===\s*([^=]+?)\s*===$", line)
        if m:
            pref, cls = m.group(1), None
            continue
        m = re.match(r"^==\s*([^=]+?)\s*==$", line)
        if m:
            pref, cls = (m.group(1) if m.group(1) in ("北海道", "沖縄県") else None), None
            continue
        if line.startswith(";"):
            cls = line[1:].strip()
            continue
        m = re.match(r"^\*\s*(?:\[\[([^\]|]+)(?:\|([^\]]+))?\]\]|([^（]+))", line)
        if m and pref and cls in CLASSES:
            title = m.group(1)
            name = re.sub(r"\s*\(.*\)$", "", (m.group(2) or m.group(1) or m.group(3)).strip())
            rows.append({"pref": pref, "cls": cls, "name": name, "title": title or ""})
    return rows


def wiki_coords(titles):
    """{記事名: {"c": {"lat", "lon"} か None, "q": Wikidata の ID}}。転送された記事名でも引けるようにする。"""
    out = {}
    titles = sorted(titles)
    for i in range(0, len(titles), 50):
        d = get("https://ja.wikipedia.org/w/api.php",
                dict(action="query", prop="coordinates|pageprops", ppprop="wikibase_item", titles="|".join(titles[i:i + 50]),
                     redirects=1, format="json", formatversion=2, colimit="max"), post=True)["query"]
        back = {}
        for x in d.get("normalized", []) + d.get("redirects", []):
            back.setdefault(x["to"], []).append(x["from"])
        for p in d["pages"]:
            c = p.get("coordinates")
            names = [p["title"]] + back.get(p["title"], [])
            for n in list(names):
                names += back.get(n, [])
            for n in names:
                out[n] = {"c": {"lat": c[0]["lat"], "lon": c[0]["lon"]} if c else None,
                          "q": p.get("pageprops", {}).get("wikibase_item")}
        time.sleep(4)
    return out


def wikidata_coords(qids):
    out = {}
    qids = sorted(qids)
    for i in range(0, len(qids), 50):
        d = get("https://www.wikidata.org/w/api.php",
                dict(action="wbgetentities", ids="|".join(qids[i:i + 50]), props="claims", format="json"))
        for k, e in d["entities"].items():
            c = e.get("claims", {}).get("P625")
            v = c and c[0]["mainsnak"].get("datavalue", {}).get("value")
            if v:
                out[k] = {"lat": v["latitude"], "lon": v["longitude"]}
        time.sleep(4)
    return out


def osm_named():
    """OpenStreetMap の、名前に「港」を含む地物（点と面の代表点）。日本の抜き出しから取り出す（数分かかる）。"""
    path = CACHE / "osm_named.geojson"
    if not path.exists():
        import geopandas as gpd
        import pandas as pd
        import pyogrio
        from ankigen import jpterrain
        pbf = str(jpterrain._pbf())
        a = pyogrio.read_dataframe(pbf, layer="points", where="name LIKE '%港%'", columns=["name", "other_tags"])
        b = pyogrio.read_dataframe(pbf, layer="multipolygons", where="name LIKE '%港%'",
                                   columns=["name", "landuse", "amenity", "other_tags"])
        b["geometry"] = b.geometry.representative_point()
        g = gpd.GeoDataFrame(pd.concat([a.assign(layer="pt"), b.assign(layer="poly")], ignore_index=True), crs="EPSG:4326")
        g["other_tags"] = g["other_tags"].fillna("") + " landuse=" + g["landuse"].fillna("") + \
            " amenity=" + g["amenity"].fillna("")
        g[["name", "other_tags", "layer", "geometry"]].to_file(path, driver="GeoJSON")
    import geopandas as gpd
    return gpd.read_file(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true", help="ウィキペディアと Wikidata から取り直す")
    args = ap.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)

    list_path = CACHE / "list.json"
    if args.fresh or not list_path.exists():
        d = get("https://ja.wikipedia.org/w/api.php",
                dict(action="parse", page=LIST_PAGE, prop="wikitext", format="json", formatversion=2))
        list_path.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    rows = parse_list(json.loads(list_path.read_text(encoding="utf-8"))["parse"]["wikitext"])

    coord_path = CACHE / "coords.json"
    coords = {} if args.fresh or not coord_path.exists() else json.loads(coord_path.read_text(encoding="utf-8"))
    todo = {r["title"] for r in rows if r["title"]} - set(coords)
    if todo:
        print(f"ウィキペディアの記事の座標を引く: {len(todo)} 件")
        coords.update(wiki_coords(todo))
        coord_path.write_text(json.dumps(coords, ensure_ascii=False), encoding="utf-8")
    qids = {v["q"] for v in coords.values() if v.get("q") and not v.get("c") and "wd" not in v}
    if qids:
        print(f"Wikidata の座標を引く: {len(qids)} 件")
        wd = wikidata_coords(qids)
        for v in coords.values():
            if v.get("q") in qids:
                v["wd"] = wd.get(v["q"])
        coord_path.write_text(json.dumps(coords, ensure_ascii=False), encoding="utf-8")

    prefs = jpmaps.prefectures()
    osm = osm_named()
    osm["portish"] = osm["other_tags"].fillna("").str.contains(PORTISH)
    out = []
    for r in rows:
        area = prefs.geometry[r["pref"]].buffer(0.05)
        c = coords.get(r["title"], {}) if r["title"] else {}
        src, lat, lon = "", "", ""
        for key, label in (("c", "ウィキペディア"), ("wd", "Wikidata")):
            v = c.get(key)
            if v and area.contains(__import__("shapely").geometry.Point(v["lon"], v["lat"])):
                src, lat, lon = label, v["lat"], v["lon"]
                break
        if not src:
            # OpenStreetMap: 同じ名前（「〜港」のあとに続く語があってもよい）で、その都道府県の中か近くのもの
            cand = osm[(osm["name"] == r["name"]) | osm["name"].str.startswith(r["name"] + " ")]
            cand = cand[cand.geometry.within(area)]
            if len(cand):
                best = cand.sort_values(["portish", "layer"], ascending=[False, False]).iloc[0]
                src, lat, lon = "OpenStreetMap", best.geometry.y, best.geometry.x
        out.append({"name": r["name"], "class": r["cls"], "pref": r["pref"], "title": r["title"],
                    "lat": f"{float(lat):.5f}" if lat != "" else "", "lon": f"{float(lon):.5f}" if lon != "" else "",
                    "coord_source": src})
    header = ("# 日本の港湾（ports_sync.py が作る。手で直すときは、直した行の coord_source を「手」にする）。\n"
              "# 名前・種別・都道府県は日本語版ウィキペディア「日本の港湾一覧」（2023年4月1日現在）。\n"
              "# 位置は、港の記事の座標（ウィキペディア）・Wikidata・OpenStreetMap（同じ名前の地物）の順に探したもの。空は見つからなかった港。\n"
              "# coord_source が「手」の行は、どこからも位置が取れなかった重要港湾以上の港に、近くの灯台・港の事務所・乗り場などを手がかりに AI がだいたいの位置を入れたもの（未確認）。\n")
    # 手で直した行は残す
    old = {(o["name"], o["pref"]): o for o in data.read_tsv(OUT) if o.get("coord_source") == "手"}
    out = [old.get((o["name"], o["pref"]), o) for o in out]
    cols = ["name", "class", "pref", "lat", "lon", "coord_source", "title"]
    OUT.write_text(header + "\t".join(cols) + "\n" + "".join("\t".join(str(o[c]) for c in cols) + "\n" for o in out),
                   encoding="utf-8")
    from collections import Counter
    found = Counter((o["class"], bool(o["lat"])) for o in out)
    for cls in CLASSES:
        print(f"{cls}: {found[(cls, True)]} / {found[(cls, True)] + found[(cls, False)]} 件に位置")
    print("位置が見つからない主な港:", [o["name"] for o in out if not o["lat"] and o["class"] in CLASSES[:3]])


if __name__ == "__main__":
    main()
