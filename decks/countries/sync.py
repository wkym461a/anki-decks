"""countries.tsv の機械的に取れる欄を埋める。

    .venv/bin/python decks/countries/sync.py

- 埋めるのは空欄だけ。手で入れた値は書き換えない。取り直したい欄は空にしてから実行する。
- 首都の座標: Wikidata。
- 現地語の国名・公用語・最大の都市・通貨: 日本語版ウィキペディアの各国の記事の「基礎情報 国」。
  記事ごとに書き方がばらつくので、埋めたあと目で見て直す。
- 人口: 世界銀行の統計（年がそろっている）。世界銀行に無い国・地域は空のままなので手で入れる。
  人口の順位は表には持たず、ビルドのときにデッキに入る国・地域の中で数える。

首都の座標について:
- Wikidata に登録された首都のうち、日本語名が capital_ja と同じものの座標を採る。
  名前が合わないときは、候補が1つならそれを採って報告し、複数なら空のまま報告する
  （その行は手で座標を入れる）。
"""
import json
import re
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
COLUMNS = ["code", "name_ja", "name_en", "name_native", "capital_ja", "capital_lat", "capital_lon",
           "largest_city", "population", "population_year", "region", "currency", "languages",
           "flag", "scope", "note", "features"]
COMMENT = (
    "国の生データ（正本）。直すのはこのファイル。\n"
    "scope: un=国連加盟国 / other=その他（デッキに入れる） / territory=属領など（デッキに入れない。"
    "地図のラベルと遺産の所在国名には使う）\n"
    "flag: Wikimedia Commons のファイル名。空ならデッキに入らない\n"
    "capital_lat / capital_lon: 首都の緯度・経度（拡大図に首都の位置を描く。空なら描かない）。"
    "空欄は sync.py が Wikidata から埋める\n"
    "name_native=現地語の国名 / largest_city=最大の都市 / population=人口（人）/ population_year=その統計の年\n"
    "note=首都などへの補足（1文）/ features=覚えておくとよい地理・歴史の特徴。<br> で区切ると箇条書きになる"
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


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as res:
        return res.read()


# ---- 日本語版ウィキペディアの「基礎情報 国」 ----

# 中身の文字を残すテンプレート（最後の引数が表示される文字）。それ以外のテンプレートは消す
_KEEP_LAST = re.compile(r"^(lang(-[a-z-]+)?|[a-z]{2,3}|nowrap|small|仮リンク|ルビ|unicode|ipa)$", re.I)


def clean_wikitext(text):
    """ウィキの記法を外して、表示される文字だけにする。"""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"<ref[^>]*/>", "", text)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.S)
    for _ in range(8):  # 入れ子のテンプレートを内側から外す
        def one(m):
            parts = m.group(1).split("|")
            name = parts[0].strip()
            args = [a for a in parts[1:] if "=" not in a]
            if name == "仮リンク":
                return args[0] if args else ""
            if name in ("ルビ",):
                return args[0] if args else ""
            return args[-1] if args and _KEEP_LAST.match(name) else ""
        new = re.sub(r"\{\{([^{}]*)\}\}", one, text)
        if new == text:
            break
        text = new
    text = re.sub(r"\[\[(?:ファイル|File|画像|Image):[^\]]*\]\]", "", text, flags=re.I)
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)
    text = re.sub(r"<br\s*/?>", "、", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("'''", "").replace("''", "").replace("&nbsp;", " ")
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(、\s*)+", "、", text)
    return text.strip(" 、,")


def infobox(wikitext):
    """記事の「基礎情報 国」を {項目名: 値（記法つき）} で返す。"""
    start = wikitext.find("{{基礎情報 国")
    if start < 0:
        return {}
    depth, i, end = 0, start, len(wikitext)
    while i < len(wikitext) - 1:
        pair = wikitext[i:i + 2]
        if pair == "{{":
            depth += 1
            i += 2
        elif pair == "}}":
            depth -= 1
            i += 2
            if depth == 0:
                end = i
                break
        else:
            i += 1
    out = {}
    for m in re.finditer(r"^\s*\|\s*([^=|\n]+?)\s*=(.*?)(?=^\s*\|\s*[^=|\n]+?\s*=|\Z)",
                         wikitext[start:end - 2], flags=re.S | re.M):
        out[m.group(1)] = m.group(2).strip()
    return out


def jawiki_infoboxes(codes):
    """{国コード: 基礎情報}。国コードから記事名を Wikidata で引き、記事の本文を取る。"""
    query = ("SELECT ?iso ?title WHERE { ?c wdt:P297 ?iso . ?a schema:about ?c ; "
             "schema:isPartOf <https://ja.wikipedia.org/> ; schema:name ?title . }")
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"format": "json", "query": query})
    titles = {b["iso"]["value"].lower(): b["title"]["value"]
              for b in json.loads(_get(url))["results"]["bindings"]}
    want = {titles[c]: c for c in codes if c in titles}
    out, names = {}, list(want)
    for i in range(0, len(names), 40):
        url = "https://ja.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "format": "json", "prop": "revisions", "rvprop": "content",
            "rvslots": "main", "titles": "|".join(names[i:i + 40])})
        for page in json.loads(_get(url))["query"]["pages"].values():
            if "revisions" in page and page["title"] in want:
                out[want[page["title"]]] = infobox(page["revisions"][0]["slots"]["main"]["*"])
    return out


JAWIKI_FIELDS = {"name_native": "公式国名", "languages": "公用語", "largest_city": "最大都市", "currency": "通貨"}


def worldbank_population():
    """{国コード: (人口, 年)}。各国の、値がある最も新しい年。"""
    url = "https://api.worldbank.org/v2/country/all/indicator/SP.POP.TOTL?format=json&mrnev=1&per_page=400"
    out = {}
    for x in json.loads(_get(url))[1]:
        code = (x["country"]["id"] or "").lower()
        if len(code) == 2 and x["value"]:
            out[code] = (str(int(x["value"])), str(x["date"]))
    return out


def main():
    rows = data.read_tsv(TSV)
    for r in rows:
        for col in COLUMNS:
            r.setdefault(col, "")
    deck_rows = [r for r in rows if r["scope"] != "territory"]

    if any(not r[col] for r in deck_rows for col in JAWIKI_FIELDS):
        boxes = jawiki_infoboxes([r["code"] for r in deck_rows])
        for r in deck_rows:
            box = boxes.get(r["code"], {})
            for col, key in JAWIKI_FIELDS.items():
                if not r[col] and box.get(key):
                    r[col] = clean_wikitext(box[key])

    if any(not r["population"] for r in deck_rows):
        pops = worldbank_population()
        for r in deck_rows:
            if not r["population"] and r["code"] in pops:
                r["population"], r["population_year"] = pops[r["code"]]
            elif not r["population"]:
                print(f"[人口なし] {r['code']} {r['name_ja']}: 世界銀行の統計に無い。手で入れる")

    capitals = None
    for r in rows:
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
