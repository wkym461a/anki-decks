"""美術作品（絵画と彫刻）の一覧を作り、artworks.tsv を作り直す。

    .venv/bin/python decks/artworks/sync.py            # 取り置き（cache/artworks/）があれば使う
    .venv/bin/python decks/artworks/sync.py --fresh    # 取り直す

入れる作品は2つの出どころから:

1. candidates.tsv の作品（Wikidata の番号）。2026-12-18 に Wikidata から次の枠で選んだもの:
   - 世界の絵（絵画・素描・壁画・版画）と彫刻: 記事がある言語版が20以上のもの
   - 日本の作者の作品・日本が原産の作品: 日本語版ウィキペディアに記事がある絵・彫刻
   - 国宝・重要文化財: 日本語版ウィキペディアに記事がある絵・彫刻
   このうち、種類が絵・彫刻でないもの（切手・硬貨・城門・キャラクターなど。GOOD と BAD で決める）は入れない。
   作品名・作者・年・所蔵・様式・材質は Wikidata から取る。
2. 国宝の絵画と彫刻の全件。日本語版ウィキペディアの「国宝絵画の一覧」「国宝彫刻の一覧」の表から、
   名称・読み・作者・時代・技法・所蔵・画像のファイル名を取る（表の説明の文章は写さない）。
   一覧の名称の欄のリンク先が 1. の作品の記事と同じなら、同じ作品として 1. の行にまとめる。

空の欄の埋め方（機械的に決めたものは note 列に書く）:
- 時代: Wikidata の「時代」が無ければ、日本の作品は制作年から時代区分（平安時代など）、ほかは世紀
- 流派・様式: 作品に無ければ、作者の流派

artworks.tsv は、機械的に取れる欄を毎回書き直す。前の表の値を残すのは name_ja・image_fix・image_note・skip・memo と、
*_fix の欄（period_fix・movement_fix・technique_fix。値があれば、機械的な値の代わりに使う）。
"""
import argparse
import hashlib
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
from ankigen import data  # noqa: E402
sys.path.insert(0, str(DECK_DIR))
import canon  # noqa: E402

CACHE = ROOT / "cache" / "artworks"
USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"  # 個人を特定する情報は入れない
LISTS = {"絵画": "国宝絵画の一覧", "彫刻": "国宝彫刻の一覧"}
NATIONAL_TREASURE, IMPORTANT = "Q1139795", "Q1188622"
JAPAN = "Q17"
# Wikidata の「絵」「彫刻」の下位の種類には、切手・硬貨・城門・キャラクターなども入っている。
# 種類の名前に GOOD の言葉があり、BAD の言葉が無い作品だけを入れる
GOOD = {
    "絵画": ("絵画", "版画", "絵巻", "フレスコ", "イコン", "壁画", "トンド", "屏風", "トリプティック", "ポリプティック",
           "素描", "祭壇", "連作画", "曼荼羅", "水墨画", "襖絵", "掛軸", "リトグラフ", "天井画", "paint", "fresco",
           "print", "woodcut", "Hodegetria"),
    "彫刻": ("彫刻作品", "塑像", "巨像", "彫刻群", "大仏", "仏像", "小像", "騎馬像", "銅像", "大理石彫刻", "レリーフ",
           "浮き彫り", "relief", "モニュメント彫刻", "石彫", "石仏", "木彫", "埴輪", "土偶", "statue", "野外彫刻",
           "彫刻のシリーズ", "ローラント"),
}
BAD = ("切手", "stamp", "郵趣", "通貨", "硬貨", "銀貨", "銭貨", "ディナール", "フローリン", "florin", "pataca", "圓",
       "キャラクター", "フィギュア", "彫刻庭園", "美術館", "博物館", "城門", "ゲートタワー", "ミーム", "風刺漫画", "妖怪",
       "ペトログリフ", "岩面美術", "遺跡", "アニメ", "toy", "公園", "遊園地", "賞", "寺院", "一覧", "SETI", "世界地図",
       "古文書", "古典籍", "文学作品", "手紙", "宸翰", "写真", "マンホール", "torture", "碑文", "inscription")
# BAD の言葉に当たるが、作品として入れるもの（日本語の名前で書く）
FORCE = {"ギザの大スフィンクス", "バーミヤン渓谷の仏立像", "楽山大仏", "マダラの騎士像", "メムノンの巨像",
         "アガメムノンのマスク", "ツタンカーメンのマスク", "レスピューグのヴィーナス", "踊る少女", "14才の少女ダンサー",
         "ミーニンとポジャルスキーの像", "破墨山水図", "瓢鮎図", "土蜘蛛草紙", "宝冠弥勒", "清明上河図", "真実の口",
         "Venus of Moravany", "長谷寺銅板法華説相図", "アディヨギ像", "ラ・モレネータ(黒いマリア像)"}
# 彫刻とみなす種類の言葉（candidates.tsv の kind が空の作品を、Wikidata の種類の名前から分ける）
SCULPTURE_WORDS = ("彫刻", "像", "彫像", "塑像", "レリーフ", "記念碑", "モニュメント", "statue", "sculpture")
# Wikidata に日本語の名前が無い「時代」の言い方
PERIOD_JA = {"Early Renaissance": "初期ルネサンス", "High Baroque": "盛期バロック", "High Classical": "盛期クラシック期",
             "Greek late classical period": "後期クラシック期", "ロマン": "ロマン主義"}
# 日本の時代区分（始まりの年, 名前）
ERAS = [(-99999, "縄文時代"), (-300, "弥生時代"), (250, "古墳時代"), (593, "飛鳥時代"), (710, "奈良時代"),
        (794, "平安時代"), (1185, "鎌倉時代"), (1333, "南北朝時代"), (1392, "室町時代"), (1573, "安土桃山時代"),
        (1603, "江戸時代"), (1868, "明治時代"), (1912, "大正時代"), (1926, "昭和時代"), (1989, "平成時代"),
        (2019, "令和時代")]
COLUMNS = ["id", "kind", "links", "name_ja", "name_en", "reading", "creator", "creator_en", "year", "period",
           "movement", "technique", "type", "collection", "location", "country", "designation", "image",
           "image_fix", "period_fix", "movement_fix", "technique_fix", "jawiki", "source", "skip", "note", "memo",
           "canon", "order", "area", "era", "school", "canon_name", "canon_artist", "image_note"]
COMMENT = (
    "美術作品（絵画と彫刻）。sync.py が作る。機械的に取れる欄は毎回書き直される。\n"
    "id=Wikidata の番号か、国宝の一覧から作った番号（NT-…）。変えない（カードの ID）。links=記事がある言語版の数。\n"
    "手で直してよい欄: name_ja、image_fix（image の代わりに使う Commons のファイル名）、\n"
    "period_fix・movement_fix・technique_fix（値があれば period・movement・technique の代わりに使う）、\n"
    "skip（1 でデッキに入れない）、memo（覚え書き。カードには出ない）、\n"
    "image_note（画像が本物そのものでないときの断り書き。「複製」「模写」「部分」など。カードの裏に出る）。\n"
    "Commons に無く、所蔵館などが自由に使えるとしている画像は images.tsv に書く（image・image_fix より先に使う）。\n"
    "note は sync.py が書く（どの欄を機械的に埋めたか）。source は出どころ（wikidata / 国宝一覧 / canon）。\n"
    "canon 以降は canon.txt（時代・流派ごとの定番の作品）と照らした結果。canon が空の行はデッキに入らない。\n"
    "canon_name・canon_artist・era・school が、カードに出す作品名・作者・時代・流派。order は並び順。"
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
    raise SystemExit("取れない: " + url[:120])


def entities(ids, props):
    out, ids = {}, sorted(set(ids))
    for i in range(0, len(ids), 50):
        url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({
            "action": "wbgetentities", "ids": "|".join(ids[i:i + 50]), "props": props,
            "languages": "ja|en", "sitefilter": "jawiki", "format": "json"})
        out.update(_get(url).get("entities", {}))
        print(f"  Wikidata {min(i + 50, len(ids))}/{len(ids)}", flush=True)
        time.sleep(1.5)
    return out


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


def refs_of(entity, prop):
    return [v["id"] for v in values(entity, prop) if isinstance(v, dict) and "id" in v]


def fetch(ids):
    """Wikidata から作品と、名前を引くための項目を取る。"""
    items, refs, creators = {}, set(), set()
    for q, e in entities(ids, "labels|claims|sitelinks").items():
        if "missing" in e:
            continue
        d = {"links": len(e.get("sitelinks", {})), "ja": label(e, "ja"), "en": label(e, "en"),
             "image": (values(e, "P18") or [""])[0],
             "jawiki": e.get("sitelinks", {}).get("jawiki", {}).get("title", "")}
        for key, prop in [("types", "P31"), ("creator", "P170"), ("collection", "P195"), ("location", "P276"),
                          ("movement", "P135"), ("country", "P17"), ("origin", "P495"), ("period", "P2348"),
                          ("material", "P186"), ("method", "P2079"), ("heritage", "P1435")]:
            d[key] = refs_of(e, prop)
            refs |= set(d[key])
        creators |= set(d["creator"])
        when = [v for v in values(e, "P571") if isinstance(v, dict) and "time" in v]
        d["inception"] = [when[0]["time"], when[0]["precision"]] if when else None
        items[q] = d
    people = {}
    for q, e in entities(creators, "claims").items():
        people[q] = {"movement": refs_of(e, "P135"), "citizen": refs_of(e, "P27")}
        refs |= set(people[q]["movement"])
    labels = {q: {"ja": label(e, "ja"), "en": label(e, "en")} for q, e in entities(refs, "labels").items()}
    return {"items": items, "people": people, "labels": labels}


def link_counts(ids):
    """記事がある言語版の数（sitefilter を付けると数えられないので、別に取る）。"""
    out, ids = {}, sorted(ids)
    for i in range(0, len(ids), 50):
        url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({
            "action": "wbgetentities", "ids": "|".join(ids[i:i + 50]), "props": "sitelinks", "format": "json"})
        for q, e in _get(url).get("entities", {}).items():
            out[q] = len([s for s in e.get("sitelinks", {}) if s.endswith("wiki") and s != "commonswiki"])
        print(f"  言語数 {min(i + 50, len(ids))}/{len(ids)}", flush=True)
        time.sleep(1.5)
    return out


def wikitext(title):
    url = "https://ja.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "parse", "page": title, "prop": "wikitext", "format": "json"})
    return _get(url)["parse"]["wikitext"]["*"]


def clean(cell):
    """ウィキの記法を外して、文字だけにする。"""
    s = re.sub(r"<!--.*?-->", "", cell, flags=re.S)
    s = re.sub(r"<ref[^>]*/>", "", s)
    s = re.sub(r"<ref.*?</ref>", "", s, flags=re.S)
    s = re.sub(r'<span style="(?:display:\s*none|color:\s*white)[^"]*">.*?</span>', "", s, flags=re.S)
    s = re.sub(r"\{\{center\|(.*?)\}\}", r"\1", s)
    s = re.sub(r"\{\{仮リンク\|([^|{}]*)[^{}]*\}\}", r"\1", s)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"\[\[(?:File|ファイル|画像|Image):[^\]]*\]\]", "", s, flags=re.I)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"<br\s*/?>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = s.replace("&nbsp;", " ").replace("'''", "").replace("''", "")
    return "\n".join(line.strip() for line in s.split("\n") if line.strip(" 　—"))


def treasures(kind, text):
    """国宝の一覧の表を、行ごとの欄にする。"""
    start = text.index('class="wikitable sortable"', text.index("一覧 ==") if "一覧 ==" in text else text.index("一覧=="))
    table = text[start:text.index("\n|}", start)]
    rows = []
    for block in table.split("\n|-")[1:]:
        cells = []
        for line in block.split("\n"):
            if line.startswith("!"):
                cells = None
                break
            if line.startswith("|"):
                cells.append(line[1:])
            elif cells:
                cells[-1] += "\n" + line
        if not cells or len(cells) < 6:
            continue
        if kind == "絵画":
            name, creator, when, technique, place, image = cells[:6]
        else:
            name, when, technique, _, place, image = cells[:6]
            creator = ""
        link = re.search(r"\[\[([^\]|#]+)", re.sub(r"<ref.*?</ref>", "", name, flags=re.S))
        full = clean(name).replace("\n", "")
        m = re.match(r"^(.*?)[（(]([ぁ-ゖー・、\s]+)[）)]\s*$", full)
        title, reading = (m.group(1).strip(), m.group(2).strip()) if m else (full, "")
        when_lines = clean(when).split("\n")
        first = when_lines[0] if when_lines else ""
        period, _, year = first.partition("、")
        if "時代" not in period and not year:
            period, year = "", period
        files = re.findall(r"\[\[(?:File|ファイル|画像|Image):([^|\]]+)", image, flags=re.I)
        rows.append({
            "kind": kind, "name": title, "reading": reading, "link": link.group(1).strip() if link else "",
            "creator": "、".join(clean(creator).split("\n")) if creator else "",
            "period": period.strip(), "year": year.strip(" 。"),
            "technique": "、".join(clean(technique).split("\n")[:2]) if kind == "絵画" else clean(technique).replace("\n", "、"),
            "collection": " ".join(clean(place).split()), "image": files[0].strip() if files else "",
        })
    return rows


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


def year_number(inception):
    if not inception:
        return None
    time_, precision = inception
    y = int(time_[1:].split("-")[0]) * (-1 if time_.startswith("-") else 1)
    if precision == 7:
        y -= 50   # 世紀は、その世紀の最後の年で入っているので、真ん中あたりにする
    return y if precision >= 7 else None


def era_of(y, japan):
    """制作年から、時代の言い方を決める。日本は時代区分、ほかは世紀。"""
    if y is None:
        return ""
    if japan:
        return [name for start, name in ERAS if start <= y][-1]
    return f"紀元前{(-y) // 100 + 1}世紀" if y < 0 else f"{(y - 1) // 100 + 1}世紀"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true", help="取り置きを使わず、取り直す")
    args = ap.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    cands = {r["id"]: r for r in data.read_tsv(DECK_DIR / "candidates.tsv")}
    works = canon.load()
    canon_q = {r["id"]: r["qid"] for r in data.read_tsv(DECK_DIR / "canon_ids.tsv") if r["qid"]}
    forced = set()
    for c in works:   # canon.txt の作品に当たる項目は、候補に無くても取り、種類の言葉でふるい落とさない
        q = canon_q.get(c["id"])
        if q:
            forced.add(q)
            cands.setdefault(q, {"id": q, "kind": c["kind"], "source": "canon"})
    cache = CACHE / "wikidata2.json"
    if args.fresh or not cache.exists():
        got = fetch(cands)
        got["links"] = link_counts(got["items"])
        cache.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
    got = json.loads(cache.read_text(encoding="utf-8"))
    new = [q for q in cands if q not in got["items"] and q not in got.get("missing", [])]
    if new:   # 足りない分だけ取り足す
        more = fetch(new)
        for key in ("items", "people", "labels"):
            got[key].update(more[key])
        got["links"].update(link_counts(more["items"]))
        got["missing"] = got.get("missing", []) + [q for q in new if q not in more["items"]]
        cache.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
    items, people, labels, links = got["items"], got["people"], got["labels"], got["links"]
    lists = {}
    for kind, title in LISTS.items():
        f = CACHE / f"{title}.txt"
        if args.fresh or not f.exists():
            f.write_text(wikitext(title), encoding="utf-8")
            time.sleep(2)
        lists[kind] = treasures(kind, f.read_text(encoding="utf-8"))

    def names(ids, lang="ja"):
        out = []
        for q in ids:
            name = labels.get(q, {}).get(lang) or labels.get(q, {}).get("en", "")
            if name and name not in out:
                out.append(name)
        return "、".join(out) if lang == "ja" else ", ".join(out)

    old = {r["id"]: r for r in data.read_tsv(DECK_DIR / "artworks.tsv")}

    def carry(row):
        before = old.get(row["id"], {})
        for key in ("image_fix", "image_note", "period_fix", "movement_fix", "technique_fix", "skip", "memo"):
            row[key] = before.get(key, "")
        if before.get("name_ja"):
            row["name_ja"] = before["name_ja"]
        return row

    rows, by_jawiki, dropped = [], {}, []
    for q, d in sorted(items.items(), key=lambda kv: (-links.get(kv[0], 0), int(kv[0][1:]))):
        if q not in cands:   # 取り置きにだけ残っている項目（canon_ids.tsv から外したもの）
            continue
        type_names = names(d["types"])
        hint = cands[q]["kind"]
        ok = [k for k in ("絵画", "彫刻") if (not hint or hint == k) and any(w in type_names for w in GOOD[k])]
        if (not ok or any(w in type_names for w in BAD)) and (d["ja"] or d["en"]) not in FORCE and q not in forced:
            dropped.append(d["ja"] or d["en"])
            continue
        kind = hint or ("彫刻" if any(w in type_names for w in SCULPTURE_WORDS) else "絵画")
        makers = [people.get(c, {}) for c in d["creator"]]
        japan = JAPAN in d["origin"] or any(JAPAN in m.get("citizen", []) for m in makers) \
            or bool({NATIONAL_TREASURE, IMPORTANT} & set(d["heritage"])) \
            or (JAPAN in d["country"] and not d["creator"])
        notes = []
        period = "、".join(PERIOD_JA.get(p, p) for p in names(d["period"]).split("、") if p)
        if not period:
            period = era_of(year_number(d["inception"]), japan)
            notes += ["時代は制作年から"] if period else []
        movement = names(d["movement"])
        if not movement:
            movement = names([m for mk in makers for m in mk.get("movement", [])])
            notes += ["様式は作者の流派"] if movement else []
        heritage = [n for h, n in ((NATIONAL_TREASURE, "国宝"), (IMPORTANT, "重要文化財")) if h in d["heritage"]]
        row = carry({
            "id": q, "kind": kind, "links": links.get(q, 0), "name_ja": d["ja"], "name_en": d["en"], "reading": "",
            "creator": names(d["creator"]), "creator_en": names(d["creator"], "en"),
            "year": year_text(d["inception"]), "period": period, "movement": movement,
            "technique": names(d["material"] + d["method"]), "type": type_names,
            "collection": names(d["collection"]), "location": names(d["location"]),
            "country": names(d["country"]) or names(d["origin"]),
            "designation": heritage[0] if heritage else "", "image": d["image"], "jawiki": d["jawiki"],
            "source": "wikidata", "note": "、".join(notes),
        })
        rows.append(row)
        if d["jawiki"]:
            by_jawiki[d["jawiki"]] = row

    # 国宝の一覧。名称のリンク先が、一覧の中で1回だけで、Wikidata の作品の記事と同じなら、その行にまとめる
    count = {}
    for kind in lists:
        for t in lists[kind]:
            count[t["link"]] = count.get(t["link"], 0) + 1
    merged = added = 0
    for kind in lists:
        for t in lists[kind]:
            row = by_jawiki.get(t["link"]) if t["link"] and count[t["link"]] == 1 else None
            if row is not None and row["source"] == "wikidata":
                merged += 1
                row.update(designation="国宝", source="wikidata＋国宝一覧",   # 読みは指定名称のものなので、写さない
                           period=t["period"] or row["period"], technique=t["technique"] or row["technique"],
                           collection=row["collection"] or t["collection"], image=row["image"] or t["image"],
                           year=row["year"] or t["year"], creator=row["creator"] or t["creator"])
                row["note"] = "、".join(n for n in row["note"].split("、") if n and n != "時代は制作年から" or not t["period"])
                continue
            added += 1
            key = hashlib.sha1(f'{kind}|{t["name"]}|{t["collection"]}'.encode()).hexdigest()[:8]
            rows.append(carry({
                "id": f"NT-{key}", "kind": kind, "links": 0, "name_ja": t["name"], "name_en": "", "reading": t["reading"],
                "creator": t["creator"], "creator_en": "", "year": t["year"], "period": t["period"], "movement": "",
                "technique": t["technique"], "type": "", "collection": t["collection"], "location": "",
                "country": "日本", "designation": "国宝", "image": t["image"], "jawiki": t["link"],
                "source": "国宝一覧", "note": "",
            }))
    # canon.txt と照らす。先に canon_ids.tsv の対応、残りは名前と作者で探す。どちらにも無い作品は、一覧だけから行を作る
    by_id = {r["id"]: r for r in rows}
    taken = {}
    for c in works:
        row = by_id.get(canon_q.get(c["id"], ""))
        if row is not None and row["id"] not in taken:
            taken[row["id"]] = c
    # canon_ids.tsv の label に「（外した: Q…」と書いた項目は、取り違えと分かったもの。名前でも結び付けない
    banned = set(re.findall(r"外した: (Q\d+)", (DECK_DIR / "canon_ids.tsv").read_text(encoding="utf-8")))
    found = canon.match([c for c in works if c["id"] not in {v["id"] for v in taken.values()}],
                        [r for r in rows if r["id"] not in taken and r["id"] not in banned])
    for c in works:
        if c["id"] in found:
            taken[found[c["id"]]["id"]] = c
    placed = {c["id"]: by_id[rid] for rid, c in taken.items()}
    only_canon = 0
    for c in works:
        row = placed.get(c["id"])
        if row is None:
            only_canon += 1
            row = carry({"id": c["id"], "kind": c["kind"], "links": 0, "name_ja": c["work"], "name_en": "",
                         "reading": "", "creator": c["artist"], "creator_en": "", "year": "", "period": "",
                         "movement": "", "technique": "", "type": "", "collection": "", "location": "",
                         "country": "", "designation": "", "image": "", "jawiki": "", "source": "canon", "note": ""})
            rows.append(row)
        row.update(canon=c["id"], order=c["order"], area=c["area"], era=c["era"], school=c["movement"],
                   canon_name=c["work"] + (f'（{c["place"]}）' if c["place"] else ""), canon_artist=c["artist"])
    rows.sort(key=lambda r: (0, int(r["order"])) if r.get("canon") else (1, 0))
    data.write_tsv(DECK_DIR / "artworks.tsv", rows, COLUMNS, COMMENT)
    print(f"canon.txt の {len(works)} 作品: 表にあった {len(works) - only_canon}、一覧だけ（データなし）{only_canon}")
    live = [r for r in rows if not r["skip"] and r.get("canon")]
    print(f"{len(live)} 件 → artworks.tsv（Wikidata {len(items)}、国宝の一覧から足した {added}、まとめた {merged}）")
    for key, what in [("name_ja", "日本語名"), ("creator", "作者"), ("year", "年"), ("period", "時代"),
                      ("movement", "様式"), ("technique", "技法"), ("collection", "所蔵"), ("image", "画像")]:
        print(f"  {what}なし {sum(1 for r in live if not (r.get(key + '_fix') or r[key]))} 件")
    print(f"  種類が対象外で入れなかった {len(dropped)} 件: {'、'.join(dropped[:400])}")
    print("  種類:", {k: sum(1 for r in live if r["kind"] == k) for k in ("絵画", "彫刻")})


if __name__ == "__main__":
    main()
