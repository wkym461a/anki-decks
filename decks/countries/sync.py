"""countries.tsv の首都の座標（capital_lat / capital_lon）を、Wikidata から埋める。

    .venv/bin/python decks/countries/sync.py

- 埋めるのは空欄だけ。手で入れた値は書き換えない。
- Wikidata に登録された首都のうち、日本語名が capital_ja と同じものの座標を採る。
  名前が合わないときは、候補が1つならそれを採って報告し、複数なら空のまま報告する
  （その行は手で座標を入れる）。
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

TSV = DECK_DIR / "countries.tsv"
USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"
COLUMNS = ["code", "name_ja", "name_en", "capital_ja", "capital_lat", "capital_lon", "region",
           "currency", "languages", "flag", "scope", "note"]
COMMENT = (
    "国の生データ（正本）。直すのはこのファイル。\n"
    "scope: un=国連加盟国 / other=その他（デッキに入れる） / territory=属領など（デッキに入れない。"
    "地図のラベルと遺産の所在国名には使う）\n"
    "flag: Wikimedia Commons のファイル名。空ならデッキに入らない\n"
    "capital_lat / capital_lon: 首都の緯度・経度（拡大図に首都の位置を描く。空なら描かない）。"
    "空欄は sync.py が Wikidata から埋める"
)
QUERY = """SELECT ?iso ?capLabel ?coord WHERE {
  ?c wdt:P297 ?iso ; wdt:P36 ?cap . ?cap wdt:P625 ?coord .
  SERVICE wikibase:label { bd:serviceParam wikibase:language "ja". } }"""


def wikidata_capitals():
    """{国コード: [(首都の日本語名, 緯度, 経度)]}"""
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"format": "json", "query": QUERY})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as res:
        bindings = json.loads(res.read())["results"]["bindings"]
    out = {}
    for b in bindings:
        lon, lat = b["coord"]["value"].removeprefix("Point(").removesuffix(")").split()
        cand = (b["capLabel"]["value"], f"{float(lat):.4f}", f"{float(lon):.4f}")
        cands = out.setdefault(b["iso"]["value"].lower(), [])
        if cand[0] not in [c[0] for c in cands]:
            cands.append(cand)
    return out


def main():
    rows = data.read_tsv(TSV)
    capitals = None
    for r in rows:
        r.setdefault("capital_lat", "")
        r.setdefault("capital_lon", "")
        if r["scope"] == "territory" or not r["capital_ja"] or (r["capital_lat"] and r["capital_lon"]):
            continue
        if capitals is None:
            capitals = wikidata_capitals()
        cands = capitals.get(r["code"], [])
        same = [c for c in cands if c[0] == r["capital_ja"]]
        if not same and len(cands) == 1:
            same = cands
            print(f"[名前が違う] {r['code']} {r['name_ja']}: 手元={r['capital_ja']} Wikidata={cands[0][0]}（この座標を採った）")
        if same:
            r["capital_lat"], r["capital_lon"] = same[0][1], same[0][2]
        else:
            names = "、".join(c[0] for c in cands) or "なし"
            print(f"[未定] {r['code']} {r['name_ja']}: 手元={r['capital_ja']} Wikidata の候補={names}")
    data.write_tsv(TSV, rows, COLUMNS, COMMENT)
    print(f"{len(rows)} 行 → {TSV}")


if __name__ == "__main__":
    main()
