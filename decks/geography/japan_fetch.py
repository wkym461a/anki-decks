"""日本の地物（japan.tsv）の位置・大きさ・川の線を取ってくる。sync.py の前に動かす（取れたものは取り直さない）。

    .venv/bin/python decks/geography/japan_fetch.py

- 位置（経度・緯度）: 日本語版ウィキペディアの記事の座標。無ければ Wikidata の P625 → cache/geography_jp/pages.json・wikidata.json
- 大きさ: Wikidata の標高（P2044）・長さ（P2043）・面積（P2046）・高さ（P2048。滝の落差）
- 湖・湾・海・海峡の面の形: OpenStreetMap（Nominatim の検索。あるものだけ）→ cache/geography_jp/osm/<名前>.area.json
- 川の線: OpenStreetMap（Nominatim の検索。川1本ごとに1回、間をあけて問い合わせる）→ cache/geography_jp/osm/ に置き、
  粗くして decks/geography/rivers_jp.json にまとめる（© OpenStreetMap contributors、ODbL）。同じ名前の川は、いちばん長いもの
"""
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent

from ankigen import data  # noqa: E402

UA = {"User-Agent": "anki-deck-builder/0.1 (study deck generator)"}
JP_DIR = ROOT / "cache" / "geography_jp"
NOMINATIM = "https://nominatim.openstreetmap.org/search"


def get(url, body=None, timeout=120):
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=UA), timeout=timeout) as res:
                return res.read()
        except Exception as e:  # noqa: BLE001
            print("[やり直す]", e, flush=True)
            # 多すぎると言われた（HTTP 429）ときは、長めに待つ（2026-12-25 に足した）
            time.sleep((60 if getattr(e, "code", None) == 429 else 20) * (attempt + 1))
    return None


def load(path):
    return json.loads(path.read_text()) if path.exists() else {}


def pages(rows):
    path = JP_DIR / "pages.json"
    out = load(path)
    titles = [t for t in dict.fromkeys(r["title"] or r["name"] for r in rows) if t not in out]
    for i in range(0, len(titles), 20):
        raw = get("https://ja.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "titles": "|".join(titles[i:i + 20]), "prop": "coordinates|pageprops",
            "ppprop": "wikibase_item|disambiguation", "redirects": 1, "format": "json", "colimit": 50}))
        if not raw:
            continue
        q = json.loads(raw)["query"]
        back = {}
        for k in ("normalized", "redirects"):
            for x in q.get(k, []):
                back[x["to"]] = back.get(x["from"], x["from"])
        for p in q["pages"].values():
            c = (p.get("coordinates") or [{}])[0]
            out[back.get(p["title"], p["title"])] = {
                "page": p["title"], "missing": "missing" in p, "lon": c.get("lon"), "lat": c.get("lat"),
                "qid": p.get("pageprops", {}).get("wikibase_item"),
                "dis": "disambiguation" in p.get("pageprops", {})}
        path.write_text(json.dumps(out, ensure_ascii=False, indent=0))
        time.sleep(2)
    return out


def wikidata(qids):
    path = JP_DIR / "wikidata.json"
    out = load(path)
    todo = sorted(set(q for q in qids if q) - set(out))
    for i in range(0, len(todo), 50):
        raw = get("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({
            "action": "wbgetentities", "ids": "|".join(todo[i:i + 50]), "props": "claims", "format": "json"}))
        if not raw:
            continue
        for q, e in json.loads(raw)["entities"].items():
            o = {}
            for p in ("P625", "P2044", "P2043", "P2046", "P2048"):
                for c in e.get("claims", {}).get(p, []):
                    v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
                    if v and c.get("rank") != "deprecated":
                        o.setdefault(p, v)
                        if c.get("rank") == "preferred":
                            o[p] = v
            out[q] = o
        path.write_text(json.dumps(out))
        time.sleep(1)
    return out


def rivers(rows):
    from shapely.geometry import shape
    from shapely.ops import linemerge
    (JP_DIR / "osm").mkdir(parents=True, exist_ok=True)
    out = {}
    for r in rows:
        if r["geo"] != "osm":
            continue
        path = JP_DIR / "osm" / f'{r["name"]}.nominatim.json'
        if not path.exists():
            raw = get(NOMINATIM + "?" + urllib.parse.urlencode({
                "q": r["name"], "countrycodes": "jp", "polygon_geojson": 1, "format": "jsonv2", "limit": 20}))
            try:
                json.loads(raw)
            except Exception:  # noqa: BLE001
                print("[取れない]", r["name"], flush=True)
                continue
            path.write_bytes(raw)
            time.sleep(2)
        best = None
        for x in json.loads(path.read_text()):
            if x.get("category") != "waterway" or "LineString" not in x["geojson"]["type"]:
                continue
            g = shape(x["geojson"])
            if best is None or g.length > best.length:
                best = g
        if best is None:
            print("[線なし]", r["name"], flush=True)
            continue
        g = best.simplify(0.002)
        g = linemerge(g) if g.geom_type == "MultiLineString" else g
        parts = list(getattr(g, "geoms", [g]))
        out[r["name"]] = [[[round(x, 4), round(y, 4)] for x, y in p.coords] for p in parts]
        print(r["name"], f"{best.length * 95:.0f} km くらい", flush=True)
    (DECK_DIR / "rivers_jp.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


def areas(rows, pg, wd):
    """湖・湾・海・海峡の面の形（OpenStreetMap にあるものだけ）→ cache/geography_jp/osm/<名前>.area.json"""
    for r in rows:
        if r["kind"] not in ("湖", "湾", "海", "海峡・運河"):
            continue
        path = JP_DIR / "osm" / f'{r["name"]}.area.json'
        if path.exists():
            continue
        raw = get(NOMINATIM + "?" + urllib.parse.urlencode({
            "q": r["title"] or r["name"], "countrycodes": "jp", "polygon_geojson": 1, "polygon_threshold": 0.001,
            "format": "jsonv2", "limit": 20}))
        try:
            found = json.loads(raw)
        except Exception:  # noqa: BLE001
            print("[取れない]", r["name"], flush=True)
            continue
        keep = [x for x in found if x.get("category") in ("natural", "water", "place", "waterway")
                and "Polygon" in x["geojson"]["type"]]
        path.write_text(json.dumps(keep, ensure_ascii=False))
        print(r["name"], len(keep), flush=True)
        time.sleep(2)


def main():
    rows = data.read_tsv(DECK_DIR / "japan.tsv")
    JP_DIR.mkdir(parents=True, exist_ok=True)
    pg = pages(rows)
    wikidata(p["qid"] for p in pg.values())
    for r in rows:
        p = pg.get(r["title"] or r["name"])
        if not p or p["missing"] or p["dis"]:
            print("[記事]", r["name"], p)
    rivers(rows)
    areas(rows, pg, None)


if __name__ == "__main__":
    main()
