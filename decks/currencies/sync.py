"""世界の通貨デッキの通貨の一覧（currencies.tsv）を作る。

    .venv/bin/python decks/currencies/sync.py

- 対象: 世界の国デッキの国・地域（countries.tsv。属領も含む）で今使われている通貨（Wikidata の P38 のうち、終わりの
  年が無いもの）で、ISO 4217 のコード（P498）があり、為替レートの配信（build.py の RATES_URL）にあるもの。
- 日本語名は日本語版ウィキペディアの記事名（かっこの補足は外す）。無ければ Wikidata の日本語ラベル。
- 1つの国で使われる通貨が複数あれば、その国はどの通貨の行にも入る（ジンバブエの米ドルなど）。
- currencies.tsv は毎回作り直す。名前の直しは NAME_FIX に書く。
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data  # noqa: E402

USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"
RATES_URL = "https://open.er-api.com/v6/latest/JPY"
COLUMNS = ["code", "name_ja", "name_en", "wikidata", "countries", "jawiki"]
COMMENT = ("世界の通貨（sync.py が毎回作り直す。名前を直すときは sync.py の NAME_FIX に書く）。\n"
           "code=ISO 4217 のコード / name_ja=日本語名（日本語版ウィキペディアの記事名）/ countries=使っている国・地域"
           "（countries.tsv のコード。「,」区切り）/ jawiki=日本語版ウィキペディアの記事")
# 日本語名の直し（記事名が通貨の名前でないもの、記事が無いもの）
NAME_FIX = {}
# 入れない通貨（Wikidata では今の通貨になっているが、出回るお金ではないもの・もう使われていないもの）
EXCLUDE = {"CLF": "チリの計算単位（ウニダ・デ・フォメント）", "ZWL": "2024年にジンバブエ・ゴールドに替わった"}
# 北朝鮮ウォン（KPW）は為替レートの配信に無いので入らない


def sparql(query):
    body = urllib.parse.urlencode({"query": query, "format": "json"}).encode()
    for attempt in range(5):
        try:
            req = urllib.request.Request("https://query.wikidata.org/sparql", data=body,
                                         headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=300) as res:
                return json.load(res)["results"]["bindings"]
        except Exception:  # noqa: BLE001
            if attempt == 4:
                raise
            time.sleep(10 * (attempt + 1))


def main():
    countries = {r["code"]: r for r in data.read_tsv(ROOT / "decks" / "countries" / "countries.tsv")}
    rows = sparql("""SELECT ?iso ?cur ?code ?ja ?en ?jawiki WHERE {
      ?c wdt:P297 ?iso ; p:P38 ?st . ?st ps:P38 ?cur .
      FILTER NOT EXISTS { ?st pq:P582 ?end } FILTER NOT EXISTS { ?st wikibase:rank wikibase:DeprecatedRank }
      ?cur wdt:P498 ?code .
      FILTER NOT EXISTS { ?cur wdt:P576 ?gone }
      OPTIONAL { ?cur rdfs:label ?ja FILTER(LANG(?ja) = "ja") }
      OPTIONAL { ?cur rdfs:label ?en FILTER(LANG(?en) = "en") }
      OPTIONAL { ?a schema:about ?cur ; schema:isPartOf <https://ja.wikipedia.org/> ; schema:name ?jawiki }
    }""")
    req = urllib.request.Request(RATES_URL, headers={"User-Agent": USER_AGENT})
    rates = json.load(urllib.request.urlopen(req, timeout=60))["rates"]
    out = {}
    for b in rows:
        iso = b["iso"]["value"].lower()
        code = b["code"]["value"]
        if iso not in countries or code not in rates or code in EXCLUDE:
            continue
        r = out.setdefault(code, {"code": code, "wikidata": b["cur"]["value"].rsplit("/", 1)[1],
                                  "name_en": b.get("en", {}).get("value", ""), "countries": [],
                                  "jawiki": b.get("jawiki", {}).get("value", ""),
                                  "name_ja": b.get("ja", {}).get("value", "")})
        if iso not in r["countries"]:
            r["countries"].append(iso)
    for r in out.values():
        name = re.sub(r"\s*\(.*\)$", "", r["jawiki"]) or r["name_ja"]
        r["name_ja"] = NAME_FIX.get(r["code"], name)
        # 国の並びは countries.tsv の順
        r["countries"] = ",".join(c for c in countries if c in r["countries"])
        if not r["name_ja"]:
            print(f'[warn] {r["code"]} {r["name_en"]}: 日本語名が無い')
    data.write_tsv(DECK_DIR / "currencies.tsv", sorted(out.values(), key=lambda r: r["code"]), COLUMNS, COMMENT)
    print(f"{len(out)}通貨 → {DECK_DIR / 'currencies.tsv'}")
    missing = sorted(set(rates) - set(out) - {"JPY"})
    print("配信にあるがデッキに入らない通貨:", " ".join(missing))


if __name__ == "__main__":
    main()
