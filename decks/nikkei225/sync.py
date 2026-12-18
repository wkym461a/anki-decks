"""日経平均株価（日経225）に入ったことのある会社の一覧を作る。

    .venv/bin/python decks/nikkei225/sync.py            # 取り置き（cache/nikkei225/）があれば使う
    .venv/bin/python decks/nikkei225/sync.py --fresh    # 取り直す

出どころは日本語版ウィキペディア:
1. 記事「日経平均株価」の「構成銘柄一覧」（いまの225社と証券コード・業種）と
   「構成銘柄除外および採用の歴史」（1970年からの、年ごとの除外と採用）。
   いまの一覧から年をさかのぼって、会社ごとの「日経225に入っていた期間」を年の単位で出す。
   1970年より前の入れ替えは表に無いので、1970年より前に外れた会社は入らない。
2. それぞれの会社の記事の「基礎情報 会社」（設立・業種・事業内容・市場情報・ロゴ）。
表の社名は当時のものなので、記事へのリンク（転送先）と names.tsv（手で書いた対応）で、いまの記事に結び付ける。
"""
import argparse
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

CACHE = ROOT / "cache" / "nikkei225"
API = "https://ja.wikipedia.org/w/api.php"
USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"   # 個人を特定する情報は入れない
ARTICLE = "日経平均株価"


def api(**params):
    params.update(format="json", formatversion=2)
    req = urllib.request.Request(API + "?" + urllib.parse.urlencode(params), headers={"User-Agent": USER_AGENT})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                out = json.loads(res.read())
            time.sleep(1.5)
            return out
        except Exception as e:  # noqa: BLE001
            if attempt == 4:
                raise
            print(f"[wait] {e}")
            time.sleep(60 * (attempt + 1))


def wikitext(title, fresh=False):
    f = CACHE / "pages" / (title.replace("/", "_") + ".txt")
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.exists() and not fresh:
        return f.read_text(encoding="utf-8")
    d = api(action="query", prop="revisions", rvprop="content", rvslots="main", titles=title, redirects=1)
    page = d["query"]["pages"][0]
    text = "" if page.get("missing") else page["revisions"][0]["slots"]["main"]["content"]
    f.write_text(text, encoding="utf-8")
    return text


def cell_items(cell):
    """表の1マス（「＊[[富士製鉄]]、△[[大映]]」）を [(印, 表の名前, リンク先)] にする。"""
    out = []
    cell = re.sub(r"<ref[^>]*>.*?</ref>|<ref[^>]*/>", "", cell)
    for part in re.split(r"、", cell):
        part = part.strip()
        if not part:
            continue
        mark = "".join(ch for ch in part if ch in "＊△▲↓")
        part = part.strip("＊△▲↓ ")
        m = re.fullmatch(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", part)
        if m:
            out.append((mark, (m.group(2) or m.group(1)).strip(), m.group(1).strip()))
        else:
            out.append((mark, re.sub(r"[\[\]]", "", part), ""))
    return out


def parse_article(text):
    i, j = text.index("== 構成銘柄除外および採用の歴史"), text.index("== 構成銘柄一覧")
    k = text.index("== 各種記録")
    changes = []   # [(年, 除外, 採用)]
    for row in text[i:j].split("|-"):
        m = re.search(r"\|(\d{4})年\|\|(.*?)\|\|(.*)", row, re.S)
        if m:
            changes.append((int(m.group(1)), cell_items(m.group(2).strip()),
                            cell_items(m.group(3).strip().rstrip("|}").strip())))
    current = []   # [(コード, 表の名前, リンク先, 業種)]
    sector = ""
    for line in re.split(r"\n(?==== )|\|-", text[j:k]):
        m = re.match(r"\s*=== (.+?)（", line)
        if m:
            sector = m.group(1)
        m = re.search(r"\|\s*(\d{3}[0-9A-Z])\s*\n?\|\|?\s*\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", line)
        if m:
            current.append((m.group(1), (m.group(3) or m.group(2)).strip(), m.group(2).strip(), sector))
    return changes, current


INOUT = {("日本興業銀行", 2000)}   # 同じ年に採用されて外れた会社（表では採用と除外の両方に出る）
COLUMNS = ["id", "name", "article", "old_names", "periods", "now", "code", "sector", "industry", "founded",
           "dissolved", "listed", "delisted", "logo", "summary", "successor", "wikidata", "name_fix",
           "summary_fix", "skip", "memo"]
COMMENT = (
    "日経平均株価（日経225）に入ったことのある会社。sync.py が作る。機械的に取れる欄は毎回書き直される。\n"
    "id=会社を表す鍵から作った番号（変えない。カードの ID）。article=日本語版ウィキペディアの記事。\n"
    "old_names=入れ替えの表に出てくる当時の社名。periods=日経225に入っていた期間（年の単位。「〜」で始まるものは1970年より前から）。\n"
    "now=いま入っていれば 1。code=証券コード。sector=日経の業種（いまの会社だけ）。industry=記事の「業種」。\n"
    "successor=記事が別の会社（合併先など）の記事に転送される場合の、その記事。\n"
    "手で直してよい欄: name_fix（カードに出す社名）、summary_fix（概要）、skip（1 でデッキに入れない）、memo。"
)


def spans(changes, current, redirects, unlinked, manual):
    """いまの一覧から年をさかのぼり、{鍵: [(入った年, 外れた年)]} と {鍵: 表に出てくる名前} を返す。

    入った年が None のものは、1970年より前から。外れた年が None のものは、いまも入っている。
    """
    linked = {}
    for _, out, inn in changes:
        for _, name, link in out + inn:
            if link:
                linked.setdefault(name, link)

    def resolved(name, link):
        link = link or linked.get(name, "")
        if link:
            return redirects[link]
        t = unlinked.get(name, "MISSING")
        return name if t == "MISSING" or t.startswith("DISAMBIG") else t

    members = {redirects[link] for _, _, link, _ in current}
    end = {k: None for k in members}
    result, seen, fails = {}, {}, []
    for year, out, inn in reversed(changes):
        ad = [(n, [manual[n]] if n in manual else [n, l, resolved(n, l)]) for _, n, l in inn]
        ex = [(n, manual[n] if n in manual else n if "＊" in m else resolved(n, l)) for m, n, l in out]
        same = {k for _, k in ex} & {ks[0] for _, ks in ad if len(ks) == 1}
        for n, keys in ad:
            if (n, year) in INOUT:
                result.setdefault(n, []).append((year, year))
                seen.setdefault(n, set()).add(n)
                continue
            if len(keys) == 1 and keys[0] in same:
                seen.setdefault(keys[0], set()).add(n)
                continue
            hit = [k for k in keys if k and k in members]
            if not hit:
                fails.append(f"{year}年に採用の「{n}」が、後の年の会社に結び付かない")
                continue
            members.remove(hit[0])
            result.setdefault(hit[0], []).append((year, end.pop(hit[0])))
            seen.setdefault(hit[0], set()).add(n)
        done = set()
        for n, k in ex:
            if (n, year) in INOUT or k in same or k in done:
                seen.setdefault(k, set()).add(n)
                continue
            if k in members:
                k = n
            members.add(k)
            end[k] = year
            done.add(k)
            seen.setdefault(k, set()).add(n)
    for k in members:
        result.setdefault(k, []).append((None, end[k]))
    return result, seen, fails


def template(text, name):
    """記事の中の {{name ...}} の、いちばん外側の引数を {引数名: 値} で返す。無ければ {}。"""
    m = re.search(r"\{\{\s*" + name, text)
    if not m:
        return {}
    depth, i, parts, last = 0, m.start(), [], None
    link = 0
    while i < len(text):
        two = text[i:i + 2]
        if two == "{{":
            depth += 1
            i += 2
            if depth == 1:
                last = i
            continue
        if two == "}}":
            depth -= 1
            if depth == 0:
                parts.append(text[last:i])
                break
            i += 2
            continue
        if two == "[[":
            link += 1
        elif two == "]]":
            link -= 1
        if text[i] == "|" and depth == 1 and link == 0:
            parts.append(text[last:i])
            last = i + 1
        i += 1
    out = {}
    for part in parts[1:]:
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def plain(value):
    """ウィキの書き方（リンク・注・テンプレート）を外して、文字だけにする。"""
    value = re.sub(r"<ref[^>]*>.*?</ref>|<ref[^>]*/>|<!--.*?-->", "", value, flags=re.S)
    value = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", value)
    for _ in range(3):
        value = re.sub(r"\{\{(?:[^{}|]*\|)*([^{}|]*)\}\}", r"\1", value)
    value = re.sub(r"<br\s*/?>", "、", value)
    value = re.sub(r"<[^>]+>|'{2,3}", "", value)
    return re.sub(r"\s+", " ", value).strip(" 、")


def a_date(value):
    """「1937年（昭和12年）8月28日」などから、年月日（分かるところまで）を取る。"""
    value = re.sub(r"<ref[^>]*>.*?</ref>|<ref[^>]*/>", "", value, flags=re.S)
    m = re.search(r"(\d{4})\s*[年|]\s*(?:（[^）]*）)?\s*(?:(\d{1,2})\s*[月|]\s*(?:(\d{1,2})\s*日?)?)?", value)
    if not m:
        return ""
    return f"{m.group(1)}年" + (f"{int(m.group(2))}月" if m.group(2) else "") + (f"{int(m.group(3))}日" if m.group(3) else "")


def listing(value):
    """「市場情報」の欄から (証券コード, いちばん早い上場日, 上場廃止日（すべての市場で廃止のとき）)。"""
    entries = re.findall(r"\{\{\s*上場情報\s*\|([^{}]*)\}\}", value)
    codes, starts, ends = [], [], []
    for e in entries:
        cells = [c.strip() for c in e.split("|")]
        if len(cells) > 1 and re.fullmatch(r"\d{3}[0-9A-Z]", cells[1]):
            codes.append(cells[1])
        starts.append(a_date(cells[2]) if len(cells) > 2 else "")
        ends.append(a_date(cells[3]) if len(cells) > 3 else "")

    def key(d):
        return [int(x) for x in re.findall(r"\d+", d)] + [0, 0]
    first = min([s for s in starts if s], key=key, default="")
    last = max(ends, key=key) if entries and all(ends) else ""
    return (codes[0] if codes else ""), first, last


def wikidata(titles):
    """記事名 → Wikidata の番号・説明・設立日・解散日・ロゴ。"""
    f = CACHE / "wikidata.json"
    known = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    need = [t for t in titles if t not in known]
    for i in range(0, len(need), 50):
        d = api(action="query", prop="pageprops", ppprop="wikibase_item", titles="|".join(need[i:i + 50]), redirects=1)
        back = {x["to"]: x["from"] for x in d["query"].get("redirects", []) + d["query"].get("normalized", [])}
        for page in d["query"]["pages"]:
            known[back.get(page["title"], page["title"])] = {"qid": page.get("pageprops", {}).get("wikibase_item", "")}
        f.write_text(json.dumps(known, ensure_ascii=False, indent=0), encoding="utf-8")
    need = [t for t in titles if known.get(t, {}).get("qid") and "desc" not in known[t]]
    for i in range(0, len(need), 50):
        ids = "|".join(known[t]["qid"] for t in need[i:i + 50])
        req = urllib.request.Request(
            "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
                {"action": "wbgetentities", "ids": ids, "props": "descriptions|claims", "languages": "ja",
                 "format": "json"}), headers={"User-Agent": USER_AGENT})
        for attempt in range(8):
            try:
                with urllib.request.urlopen(req, timeout=60) as res:
                    entities = json.loads(res.read())["entities"]
                break
            except Exception as e:  # noqa: BLE001
                if attempt == 7:
                    raise
                print(f"[wait] {e}")
                time.sleep(60 * (attempt + 1))
        time.sleep(3)
        for t in need[i:i + 50]:
            e = entities[known[t]["qid"]]

            def claim(p):
                for c in e.get("claims", {}).get(p, []):
                    v = c["mainsnak"].get("datavalue", {}).get("value")
                    if v:
                        return v
                return None

            def day(v):
                if not v:
                    return ""
                y, m, d = v["time"][1:11].split("-")
                return f"{int(y)}年" + (f"{int(m)}月" if v["precision"] >= 10 else "") + \
                    (f"{int(d)}日" if v["precision"] >= 11 else "")
            known[t].update(desc=e.get("descriptions", {}).get("ja", {}).get("value", ""),
                            founded=day(claim("P571")), dissolved=day(claim("P576")), logo=claim("P154") or "")
        f.write_text(json.dumps(known, ensure_ascii=False, indent=0), encoding="utf-8")
    return known


def main():
    import hashlib
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true")
    args = ap.parse_args()
    changes, current = parse_article(wikitext(ARTICLE, args.fresh))
    redirects = json.loads((CACHE / "redirects.json").read_text(encoding="utf-8"))
    unlinked = json.loads((CACHE / "unlinked.json").read_text(encoding="utf-8"))
    manual = {r["name"]: r["key"] for r in data.read_tsv(DECK_DIR / "names.tsv")}
    result, seen, fails = spans(changes, current, redirects, unlinked, manual)
    for f in fails:
        print("[warn]", f)
    now = {redirects[link]: (code, sector) for code, _, link, sector in current}
    old = {r["id"]: r for r in data.read_tsv(DECK_DIR / "companies.tsv")}
    rows = []
    for key, periods in result.items():
        # 鍵が記事名ならその記事。表の名前だけの会社は、同じ名前の記事（転送なら転送先を successor に書く）
        target = unlinked.get(key, "")
        linked = next((l for _, o, i in changes for _, n, l in o + i if n == key and l), "")
        article, successor = key, ""
        known = key in manual.values() or key in {v for v in unlinked.values() if v != "MISSING" and not v.startswith("DISAMBIG")}
        if key not in now and key not in redirects.values() and not known:
            if linked and redirects[linked] != linked:
                article, successor = "", redirects[linked]
            elif linked:
                article = linked
            elif target and not target.startswith("DISAMBIG") and target != "MISSING" and target != key:
                article, successor = "", target
            elif target in ("MISSING", "") or target.startswith("DISAMBIG"):
                article = ""
        rows.append({"key": key, "article": article, "successor": successor,
                     "periods": sorted(periods, key=lambda p: p[0] or 0), "names": seen.get(key, set())})
    info = wikidata([r["article"] for r in rows if r["article"]])
    out = []
    for r in rows:
        key = r["key"]
        text = wikitext(r["article"]) if r["article"] else ""
        box = template(text, "基礎情報 会社")
        code, listed, delisted = listing(box.get("市場情報", ""))
        w = info.get(r["article"], {})
        spans_text = "、".join(
            (f"{a}年" if a else "〜") + ("" if a is None else "〜") + (f"{b}年" if b else "") if a != b or a is None
            else f"{a}年" for a, b in r["periods"])
        row = {
            "id": "NK-" + hashlib.sha1(key.encode()).hexdigest()[:8],
            "name": plain(box.get("社名", "")) or re.sub(r" \(.*\)$", "", key),
            "article": r["article"], "old_names": "、".join(sorted(n for n in r["names"] if n != key)),
            "periods": spans_text, "now": "1" if key in now else "",
            "code": now.get(key, ("", ""))[0] or code, "sector": now.get(key, ("", ""))[1],
            "industry": plain(box.get("業種", "")), "founded": a_date(box.get("設立", "")) or w.get("founded", ""),
            "dissolved": w.get("dissolved", ""), "listed": listed, "delisted": delisted,
            "logo": plain(box.get("ロゴ", "")) and (re.search(r"(?:File|ファイル|画像):([^|\]]+)", box.get("ロゴ", "")) or
                                                  re.search(r"()", "")).group(1).strip() or w.get("logo", ""),
            "summary": w.get("desc", ""), "successor": r["successor"], "wikidata": w.get("qid", ""),
        }
        before = old.get(row["id"], {})
        for k in ("name_fix", "summary_fix", "skip", "memo"):
            row[k] = before.get(k, "")
        out.append(row)
    out.sort(key=lambda r: (r["now"] != "1", r["code"] or "9999", r["name"]))
    data.write_tsv(DECK_DIR / "companies.tsv", out, COLUMNS, COMMENT)
    print(len(out), "社。いま", sum(1 for r in out if r["now"]), "社。記事なし", sum(1 for r in out if not r["article"]))


if __name__ == "__main__":
    main()
