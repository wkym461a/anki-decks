"""sites.tsv の機械的に決まる欄を、ユネスコの公開データから埋める。

    .venv/bin/python decks/world_heritage/sync.py                 # 空欄を埋め、食い違いを報告
    .venv/bin/python decks/world_heritage/sync.py --add 688,661   # ユネスコの ID で行を足す
    .venv/bin/python decks/world_heritage/sync.py --add-country jp
    .venv/bin/python decks/world_heritage/sync.py --refresh       # ユネスコのデータを取り直す

- 埋めるのは空欄だけ。すでに値がある欄は書き換えず、ユネスコと違えば報告する。
- 英語名・所在国・種別・登録年・登録基準・危機遺産・座標はユネスコから。
- 写真（Commons のファイル名）が空なら、Wikidata に登録された代表写真を入れる。
- 日本語名が空なら Wikidata の日本語名を仮に入れる。**検定の公式テキストの表記とは
  限らない**ので、確かめたら checked 列に日付を入れる。
"""
import re
import argparse
import json
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data  # noqa: E402

SITES = DECK_DIR / "sites.tsv"
CACHE = ROOT / "cache"
UNESCO_JSON = "https://data.unesco.org/api/explore/v2.1/catalog/datasets/whc001/exports/json"
UNESCO_XML = "https://whc.unesco.org/en/list/xml/"
USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"

COLUMNS = ["id", "name_ja", "name_en", "countries", "category", "year", "criteria", "danger",
           "lat", "lon", "summary", "note", "photo", "sources", "checked", "points", "components_note",
           "prefectures", "location", "states"]
COMMENT = (
    "世界遺産の生データ（正本）。直すのはこのファイル。1行が1件、id はユネスコの登録番号。\n"
    "name_ja=検定の公式テキストの表記 / countries=所在国の ISO コード（複数はカンマ区切り）\n"
    "danger=危機遺産なら 1 / photo=Wikimedia Commons のファイル名 / summary・note は <br> で改行\n"
    "checked=名前と経緯を公式テキストで確かめた日付（空は未確認）\n"
    "points=覚えておきたいこと（<br> 区切りで箇条書き）/ components_note=構成資産の数え方の一言\n"
    "prefectures=日本だけにある遺産の都道府県（「・」区切り。北から南の順）。「所在地」の答えになる。複数の国にまたがる遺産は空\n"
    "location=所在国がユネスコのデータに無い遺産の、所在地の書き方（エルサレムだけ。「所在地」の答えになる）\n"
    "states=アメリカ・中国・イギリスだけにある遺産の州・省など・4つの国（「・」区切り。ankigen/divisions.py の名前）。「所在地」の答えになる（2026-12-23 に足した）。複数の国にまたがる遺産は空\n"
    "構成資産の一覧は components.tsv、調べた出どころは sources.tsv\n"
    "name_en〜lon の空欄は sync.py がユネスコのデータから埋める"
)
CATEGORY_JA = {"Cultural": "文化遺産", "Natural": "自然遺産", "Mixed": "複合遺産"}


def _download(url, path):
    print(f"取得: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=180) as res:
        path.write_bytes(res.read())


def load_unesco(refresh=False):
    """ユネスコの一覧を {id: 1件分} で返す。"""
    CACHE.mkdir(exist_ok=True)
    jpath, xpath = CACHE / "whc001.json", CACHE / "unesco.xml"
    if refresh or not jpath.exists():
        _download(UNESCO_JSON, jpath)
    if refresh or not xpath.exists():
        _download(UNESCO_XML, xpath)
    # 新しい公開データ（JSON）は登録基準の (vi) が全件で抜けている（原爆ドームは空になる）。
    # XML の一覧には入っているので、XML にある遺産は XML の値を採り、無い遺産だけ JSON の値を使う
    xml_criteria = {r.findtext("id_number"): (r.findtext("criteria_txt") or "")
                    for r in ET.parse(xpath).getroot().findall("row")}
    out = {}
    for x in json.loads(jpath.read_text(encoding="utf-8")):
        sid = str(x["id_no"])
        point = x.get("geo_point_2d") or {}
        components = []
        try:
            for c in json.loads(x.get("components_list") or "[]"):
                if c.get("longitude") is not None and c.get("latitude") is not None:
                    components.append((float(c["longitude"]), float(c["latitude"])))
        except (ValueError, TypeError):
            pass
        out[sid] = {
            "name_en": x.get("name_en") or "",
            "countries": ",".join(c.lower() for c in (x.get("iso_codes") or [])),
            "category": CATEGORY_JA.get(x.get("category"), ""),
            "year": str(x.get("date_inscribed") or ""),
            "criteria": xml_criteria.get(sid) or x.get("criteria_txt") or "",
            "danger": "1" if str(x.get("danger")).lower() in ("true", "1") else "",
            "lat": f'{point["lat"]:.4f}' if point else "",
            "lon": f'{point["lon"]:.4f}' if point else "",
            "components": components,
            # 分類の印に使う（build.py の traits）
            "transboundary": str(x.get("transboundary")).lower() == "true",
            "count": x.get("components_count") or 0,   # 構成資産の数（0 は不明）
            "dates": re.findall(r"\d{4}", str(x.get("secondary_dates") or "")),  # 登録と拡大の年
        }
    return out


def wikidata_lookup(ids):
    """ユネスコの ID から、Wikidata の日本語名と代表写真を引く。{id: (日本語名, Commons のファイル名)}"""
    out = {}
    ids = list(ids)
    for i in range(0, len(ids), 60):
        values = " ".join(f'"{x}"' for x in ids[i:i + 60])
        query = f"""SELECT ?id ?ja ?img ?links WHERE {{
  VALUES ?id {{ {values} }}
  ?item wdt:P757 ?id ; wikibase:sitelinks ?links .
  OPTIONAL {{ ?item wdt:P18 ?img }}
  OPTIONAL {{ ?item rdfs:label ?ja FILTER(lang(?ja) = "ja") }}
}}"""
        url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"format": "json", "query": query})
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=120) as res:
            bindings = json.loads(res.read())["results"]["bindings"]
        # 同じ ID に構成資産の項目も付いていることがあるので、他言語版の記事が最も多い項目を採る
        best = {}
        for b in bindings:
            sid, links = b["id"]["value"], int(b["links"]["value"])
            if sid not in best or links > best[sid][0]:
                img = b.get("img", {}).get("value", "")
                if img:
                    img = urllib.parse.unquote(img.split("Special:FilePath/")[-1])
                best[sid] = (links, b.get("ja", {}).get("value", ""), img)
        out.update({sid: (ja, img) for sid, (_, ja, img) in best.items()})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--add", default="", help="足すユネスコの ID（カンマ区切り）")
    ap.add_argument("--add-country", default="", help="この ISO コードの国の遺産をすべて足す")
    ap.add_argument("--refresh", action="store_true", help="ユネスコのデータを取り直す")
    args = ap.parse_args()

    unesco = load_unesco(args.refresh)
    rows = data.read_tsv(SITES)
    have = {r["id"] for r in rows}

    wanted = [x.strip() for x in args.add.split(",") if x.strip()]
    if args.add_country:
        code = args.add_country.lower()
        wanted += sorted((sid for sid, u in unesco.items() if code in u["countries"].split(",")),
                         key=lambda s: (unesco[s]["year"], int(s)))
    for sid in wanted:
        if sid not in unesco:
            print(f"[warn] ユネスコの一覧に無い ID: {sid}")
        elif sid not in have:
            rows.append({"id": sid})
            have.add(sid)
            print(f"追加: {sid} {unesco[sid]['name_en']}")

    for r in rows:
        u = unesco.get(r["id"])
        if u is None:
            print(f"[warn] {r['id']}: ユネスコの一覧に無い（登録抹消か、ID の書き間違い）")
            continue
        for col in ["name_en", "countries", "category", "year", "criteria", "danger", "lat", "lon"]:
            if not r.get(col):
                r[col] = u[col]
            elif r[col] != u[col] and col not in ("lat", "lon"):
                print(f"[違い] {r['id']} {col}: 手元={r[col]!r} ユネスコ={u[col]!r}")

    need = [r["id"] for r in rows if not r.get("photo") or not r.get("name_ja")]
    if need:
        found = wikidata_lookup(need)
        for r in rows:
            ja, img = found.get(r["id"], ("", ""))
            if not r.get("photo") and img:
                r["photo"] = img
            if not r.get("name_ja") and ja:
                r["name_ja"] = ja
                print(f"[仮の名前] {r['id']}: {ja}（Wikidata より。公式テキストで確かめる）")

    data.write_tsv(SITES, rows, COLUMNS, COMMENT)
    blank = [r["id"] for r in rows if not r.get("name_ja")]
    print(f"{len(rows)} 件 → {SITES}" + (f" / 日本語名が空: {', '.join(blank)}" if blank else ""))


if __name__ == "__main__":
    main()
