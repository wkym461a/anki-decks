"""territories.tsv（海外領土など）の機械的に取れる欄を埋める。

    .venv/bin/python decks/countries/territories_sync.py

- 埋めるのは空欄だけ。手で入れた値は書き換えない。取り直したい欄は空にしてから実行する。
- 政庁所在地（capital_ja）と座標: Wikidata の P36（首都）。capital_ja が手で書いてあり、
  Wikidata の名前と違うときは座標を埋めない（手で入れる）。
- 人口と年: Wikidata の P1082（いちばん新しい年のもの）。
- 政庁所在地が無い地域（無人島など）は、capital_ja を空のままにしておく。
  空のままにしたい行は note に理由を書く（香港・マカオは都市そのものなので空）。
"""
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data  # noqa: E402

TSV = DECK_DIR / "territories.tsv"
USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"
COLUMNS = ["code", "qid", "name_ja", "name_en", "sovereign", "kind", "flag", "capital_ja",
           "capital_lat", "capital_lon", "population", "population_year", "note"]
COMMENT = (
    "海外領土など（世界の国デッキの「海外領土」のカード。2027-01-01 に作った）。直すのはこのファイル。\n"
    "ISO 3166-1 で国とは別のコードがある49か所と、コードが無い6か所（x で始まる仮のコード: xa アクロティリ、"
    "xd デケリア、xc クリッパートン島、xs アシュモア・カルティエ諸島、xr コーラル・シー諸島、xp ペーター1世島）。\n"
    "sovereign=領有する国（countries.tsv の code）/ kind=区分（日本語版ウィキペディアの呼び方）/ "
    "flag=Wikimedia Commons のファイル名（地域の旗が無ければ領有国の旗）\n"
    "capital_ja=政庁所在地（無ければ空）。capital_lat・capital_lon・population・population_year の空欄は "
    "territories_sync.py が Wikidata から埋める / note=裏面に出す補足（1文）"
)
HIDE_CAPITAL = {"hk", "mo", "xd"}  # 政庁所在地を書かない（都市そのもの・政庁が別の地域にある）
NO_POPULATION = {"hm", "xr", "tf"}  # 人口を書かない（無人で、観測所などの人数が入っている・値がおかしい）


def query(qids):
    q = """SELECT ?item ?capL ?coord ?pop ?when WHERE {
      VALUES ?item { %s }
      OPTIONAL { ?item wdt:P36 ?cap . ?cap rdfs:label ?capL FILTER(lang(?capL) = "ja") OPTIONAL { ?cap wdt:P625 ?coord } }
      OPTIONAL { ?item p:P1082 ?st . ?st ps:P1082 ?pop . OPTIONAL { ?st pq:P585 ?when } }
    }""" % " ".join(f"wd:{q}" for q in qids)
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"format": "json", "query": q})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as res:
        return json.loads(res.read())["results"]["bindings"]


def main():
    rows = data.read_tsv(TSV)
    caps, pops = {}, {}
    for b in query([r["qid"] for r in rows]):
        q = b["item"]["value"].rsplit("/", 1)[-1]
        if "capL" in b:
            coord = b.get("coord", {}).get("value", "")
            if coord:
                lon, lat = coord.removeprefix("Point(").removesuffix(")").split()
                caps.setdefault(q, (b["capL"]["value"], f"{float(lat):.4f}", f"{float(lon):.4f}"))
        if "pop" in b:
            year = b.get("when", {}).get("value", "")[:4]
            year = year if year.isdigit() else ""
            cand = (year, int(float(b["pop"]["value"])))
            if q not in pops or cand > pops[q]:
                pops[q] = cand
    for r in rows:
        q, code = r["qid"], r["code"]
        cap = caps.get(q)
        if code not in HIDE_CAPITAL and cap and not r.get("capital_lat"):
            if not r.get("capital_ja"):
                r["capital_ja"] = cap[0]
            if r["capital_ja"] == cap[0]:
                r["capital_lat"], r["capital_lon"] = cap[1], cap[2]
            else:
                print(f"[確認] {code} {r['name_ja']}: 政庁所在地 {r['capital_ja']} と Wikidata の {cap[0]} が違うので座標を埋めない")
        if code not in NO_POPULATION and not r.get("population") and q in pops and pops[q][1] > 0:
            r["population_year"], r["population"] = pops[q][0], str(pops[q][1])
        if r.get("capital_ja") and not r.get("capital_lat"):
            print(f"[確認] {code} {r['name_ja']}: 政庁所在地の座標が無い")
    data.write_tsv(TSV, rows, COLUMNS, COMMENT)
    print(f"{len(rows)} 件 → {TSV}")


if __name__ == "__main__":
    main()
