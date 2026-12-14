"""有名な美術作品の一覧を Wikidata から取り、artworks.tsv を作り直す。

    .venv/bin/python decks/artworks/sync.py            # 取り置き（cache/artworks/）があれば使う
    .venv/bin/python decks/artworks/sync.py --fresh    # Wikidata から取り直す

選び方: 絵画・彫刻・版画・素描・壁画・モザイク・祭壇画と、その連作・グループのうち、
ウィキペディアなどの記事がある言語版の数（Wikidata のサイトリンクの数）が多い順に、上位 COUNT 件。
画像（Wikidata の P18。Wikimedia Commons にある自由に使える画像）が無い作品は入れない
（作者の没後70年を過ぎていない作品は、たいてい画像が無い）。

artworks.tsv は、機械的に取れる欄を毎回書き直す。前の表の値を残すのは name_ja・image_fix・skip・note だけ
（name_ja は、前の表に値があればそれを使う。Wikidata の名前に合わせ直したいときは、その欄を空にして実行する）。
同じ言語数の作品は、Wikidata の番号の小さい順に並べる。
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data  # noqa: E402

CACHE = ROOT / "cache" / "artworks"
USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"  # 個人を特定する情報は入れない
COUNT = 300
MIN_LINKS = 20   # 候補にする言語数の下限（上位 COUNT 件が埋まる程度に低くしておく）
# 作品の種類の根と、たどる深さ（下位の種類）。彫刻と版画は下位の種類が何万もあるので、直下だけ
ROOTS = [("Q3305213", 3), ("Q93184", 3), ("Q219423", 3), ("Q133067", 3), ("Q15711026", 3), ("Q15727816", 3),
         ("Q860861", 1), ("Q11060274", 1), ("Q179700", 1), ("Q18573970", 1), ("Q2334148", 1), ("Q15709879", 1)]
# 美術作品として覚える対象ではない種類（この種類しか付いていないものは入れない）
EXCLUDE = {
    "Q1930585": "戦勝記念塔", "Q1759852": "彫刻庭園", "Q1066288": "フィギュア", "Q42195": "ペトログリフ",
    "Q37930": "切手", "Q41207": "硬貨", "Q2916094": "風刺漫画", "Q18020205": "写真集", "Q20967773": "tide organ",
    "Q193893": "柱頭", "Q833972": "雪像", "Q2026188": "パノラマ",
}
# 種類の名前が日本語で取れないものの言い方
TYPE_JA = {
    "Q18573970": "絵画（複数の版がある）", "Q16905563": "連作画", "Q16905550": "フレスコ画の連作",
    "Q22022298": "磨崖のレリーフ", "Q12223988": "スフィンクス像", "Q107338575": "彫刻群",
    "Q19573550": "天井画", "Q11815562": "五連祭壇画", "Q29168168": "キリスト像", "Q112711038": "着衣の像",
    "Q1533007": "恵みの像", "Q97584077": "神像",
}
COLUMNS = ["id", "rank", "links", "name_ja", "name_en", "creator", "creator_en", "year", "type",
           "collection", "location", "country", "movement", "image", "image_fix", "jawiki", "skip", "note"]
COMMENT = (
    "有名な美術作品（sync.py が Wikidata から作る。機械的に取れる欄は毎回書き直される）。\n"
    "id=Wikidata の番号。変えない（カードの ID）。links=記事がある言語版の数。rank=その多い順。\n"
    "手で直してよい欄: name_ja（日本語の作品名）、image_fix（image の代わりに使う Commons のファイル名）、\n"
    "skip（1 でデッキに入れない）、note（覚え書き。カードには出ない）。\n"
    "name_ja が空の作品は、Wikidata に日本語名が無い（裏面は英語名になる）。"
)


def _get(url):
    for attempt in range(8):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=90) as res:
                return json.load(res)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504):
                raise
            wait = int(e.headers.get("Retry-After") or 0) or 30 * (attempt + 1)
            print(f"[wait] HTTP {e.code}。{wait} 秒待つ")
            time.sleep(min(wait, 300))
        except Exception:
            time.sleep(10 * (attempt + 1))
    raise SystemExit("Wikidata から取れない")


def sparql(query):
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": query, "format": "json"})
    time.sleep(1)
    return _get(url)["results"]["bindings"]


def entities(ids, props):
    out, ids = {}, sorted(set(ids))
    for i in range(0, len(ids), 50):
        url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({
            "action": "wbgetentities", "ids": "|".join(ids[i:i + 50]), "props": props,
            "languages": "ja|en", "format": "json"})
        out.update(_get(url)["entities"])
        time.sleep(2)
    return out


def qid(binding):
    return binding["value"].rsplit("/", 1)[1]


def values(entity, prop):
    """その性質の値（推奨の値があればそれだけ。非推奨は除く）。"""
    found = []
    for c in entity.get("claims", {}).get(prop, []):
        v = c["mainsnak"].get("datavalue", {}).get("value")
        if c.get("rank") != "deprecated" and v is not None:
            found.append((c.get("rank"), v))
    return [v for rank, v in found if rank == "preferred"] or [v for _, v in found]


def label(entity, lang):
    return entity.get("labels", {}).get(lang, {}).get("value", "")


def fetch():
    """Wikidata から候補と、名前を引くための項目を取る。{"items": {番号: …}, "labels": {番号: {ja, en}}}"""
    types = set()
    for root, depth in ROOTS:
        path = "/".join(["wdt:P279?"] * depth)
        types |= {qid(b["t"]) for b in sparql("SELECT DISTINCT ?t WHERE { ?t %s wd:%s }" % (path, root))}
    types = sorted(types)
    found = {}
    for i in range(0, len(types), 150):
        vals = " ".join("wd:" + t for t in types[i:i + 150])
        for b in sparql("SELECT ?item ?n ?type WHERE { VALUES ?type { %s } ?item wdt:P31 ?type ; "
                        "wikibase:sitelinks ?n . FILTER(?n >= %d) }" % (vals, MIN_LINKS)):
            found.setdefault(qid(b["item"]), [int(b["n"]["value"]), set()])[1].add(qid(b["type"]))
    print(f"候補 {len(found)} 件")
    items, refs = {}, set()
    for q, e in entities(found, "labels|claims|sitelinks").items():
        d = {"links": found[q][0], "types": sorted(found[q][1]), "ja": label(e, "ja"), "en": label(e, "en"),
             "image": (values(e, "P18") or [""])[0], "jawiki": e.get("sitelinks", {}).get("jawiki", {}).get("title", "")}
        for key, prop in [("creator", "P170"), ("collection", "P195"), ("location", "P276"),
                          ("movement", "P135"), ("country", "P17")]:
            d[key] = [v["id"] for v in values(e, prop) if isinstance(v, dict) and "id" in v]
            refs |= set(d[key])
        when = [v for v in values(e, "P571") if isinstance(v, dict) and "time" in v]
        d["inception"] = [when[0]["time"], when[0]["precision"]] if when else None
        refs |= set(d["types"])
        items[q] = d
    labels = {q: {"ja": label(e, "ja"), "en": label(e, "en")} for q, e in entities(refs, "labels").items()}
    return {"items": items, "labels": labels}


def year_text(inception):
    """Wikidata の日付を「1503年」「15世紀」「紀元前130年ごろ」のような文字にする。"""
    if not inception:
        return ""
    time_, precision = inception
    bc = time_.startswith("-")
    y = int(time_[1:].split("-")[0])
    era = "紀元前" if bc else ""
    if precision >= 9:
        return f"{era}{y}年"
    if precision == 8:
        return f"{era}{y // 10 * 10}年代"
    if precision == 7:
        return f"{era}{(y - 1) // 100 + 1}世紀"
    if precision == 6:
        return f"{era}{(y - 1) // 1000 + 1}千年紀"
    return f"{era}{y:,}年ごろ"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true", help="取り置きを使わず、Wikidata から取り直す")
    args = ap.parse_args()
    cache = CACHE / "wikidata.json"
    if args.fresh or not cache.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(fetch(), ensure_ascii=False), encoding="utf-8")
    got = json.loads(cache.read_text(encoding="utf-8"))
    items, labels = got["items"], got["labels"]

    def names(ids, lang="ja"):
        out = []
        for q in ids:
            name = labels.get(q, {}).get(lang) or labels.get(q, {}).get("en", "")
            if name and name not in out:
                out.append(name)
        return "、".join(out) if lang == "ja" else ", ".join(out)

    old = {r["id"]: r for r in data.read_tsv(DECK_DIR / "artworks.tsv")}
    rows, dropped = [], {"画像なし": [], "種類が対象外": []}
    for q, d in sorted(items.items(), key=lambda kv: (-kv[1]["links"], int(kv[0][1:]))):
        kinds = [t for t in d["types"] if t not in EXCLUDE]
        if not kinds:
            dropped["種類が対象外"].append(d["ja"] or d["en"])
            continue
        if not d["image"]:
            dropped["画像なし"].append(d["ja"] or d["en"])
            continue
        before = old.get(q, {})
        rows.append({
            "id": q, "links": d["links"], "name_ja": before.get("name_ja") or d["ja"], "name_en": d["en"],
            "creator": names(d["creator"]), "creator_en": names(d["creator"], "en"),
            "year": year_text(d["inception"]),
            "type": "、".join(dict.fromkeys(TYPE_JA.get(t) or labels.get(t, {}).get("ja") or labels.get(t, {}).get("en", "")
                                          for t in kinds)),
            "collection": names(d["collection"]), "location": names(d["location"]),
            "country": names(d["country"]), "movement": names(d["movement"]),
            "image": d["image"], "jawiki": d["jawiki"],
            "image_fix": before.get("image_fix", ""), "skip": before.get("skip", ""), "note": before.get("note", ""),
        })
    kept = [r for r in rows if not r["skip"]][:COUNT]
    last = kept[-1]["links"] if kept else 0
    keep_ids = {r["id"] for r in kept}  # skip の行も、範囲に入るものは残す（消すと印が失われる）
    rows = [r for r in rows if r["id"] in keep_ids or (r["skip"] and r["links"] >= last)]
    for i, r in enumerate([r for r in rows if not r["skip"]], 1):
        r["rank"] = i
    data.write_tsv(DECK_DIR / "artworks.tsv", rows, COLUMNS, COMMENT)
    print(f"{len([r for r in rows if not r['skip']])} 件 → artworks.tsv（言語数 {rows[0]['links']}〜{last}）")
    print(f"日本語名なし {sum(1 for r in rows if not r['name_ja'])} 件、作者なし {sum(1 for r in rows if not r['creator'])} 件")
    for why, ns in dropped.items():
        top = [n for n in ns][:12]
        print(f"入れなかった（{why}）{len(ns)} 件: {'、'.join(top)}{' …' if len(ns) > 12 else ''}")


if __name__ == "__main__":
    main()
