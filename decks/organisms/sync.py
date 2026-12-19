"""動植物デッキの表（organisms.tsv）を作る。

    .venv/bin/python decks/organisms/sync.py

species.tsv（AI が選んだ一覧）の各行について、日本語版ウィキペディアの記事の「生物分類表」から
綱・目・科・学名・英名・画像・保全状況を、Wikidata から画像（記事に無いとき）と学名を取る。
取ったものは cache/organisms/ に置く。
"""
import hashlib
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

CACHE = ROOT / "cache" / "organisms"
USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"   # 個人を特定する情報は入れない
COLUMNS = ["id", "kingdom", "group", "name", "article", "t_domain", "t_kingdom", "t_phylum", "class", "order", "family",
           "genus", "rank", "sci", "en", "status",
           "image", "wikidata", "note", "image_fix", "skip", "memo"]
COMMENT = ["動植物の表。sync.py が作る。機械的に取れる欄は毎回書き直される。",
           "id=name から作った番号（変えない）。article=日本語版ウィキペディアの記事。class/order/family=綱・目・科。",
           "t_domain/t_kingdom/t_phylum=ドメイン・界・門、genus=属、rank=その項目自体の階級（種、属、科 など。Wikidata）。",
           "分類は記事の「生物分類表」を先に使い、無い階級は Wikidata の親の分類（P171）をたどって埋める。",
           "sci=学名、en=英名、status=IUCN レッドリストの区分、image=Commons のファイル名、note=特徴（species.tsv から）。",
           "手で直してよい欄: image_fix（代わりに使う Commons のファイル名。- で画像なし）、skip、memo。"]


def get(url, **params):
    params.update(format="json", formatversion=2)
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers={"User-Agent": USER_AGENT})
    for attempt in range(8):
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                out = json.loads(res.read())
            time.sleep(2)
            return out
        except Exception as e:  # noqa: BLE001
            if attempt == 7:
                raise
            print(f"[wait] {e}", flush=True)
            time.sleep(60 * (attempt + 1))


def load(name):
    f = CACHE / name
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def save(name, value):
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / name).write_text(json.dumps(value, ensure_ascii=False, indent=0), encoding="utf-8")


def pages(titles):
    """記事名 → {"title": 転送先の記事名, "text": 本文, "qid": Wikidata の番号}"""
    known = load("pages.json")
    need = [t for t in titles if t not in known]
    for i in range(0, len(need), 20):
        part = need[i:i + 20]
        d = get("https://ja.wikipedia.org/w/api.php", action="query", prop="revisions|pageprops", rvprop="content",
                rvslots="main", ppprop="wikibase_item", titles="|".join(part), redirects=1)
        q = d["query"]
        to = {}
        for x in q.get("normalized", []) + q.get("redirects", []):
            to[x["from"]] = x["to"]
        by = {p["title"]: p for p in q["pages"]}
        for t in part:
            end = t
            for _ in range(4):
                end = to.get(end, end)
            p = by.get(end, {})
            known[t] = {"title": "" if p.get("missing") or not p else end,
                        "text": p["revisions"][0]["slots"]["main"]["content"] if p.get("revisions") else "",
                        "qid": p.get("pageprops", {}).get("wikibase_item", "")}
        save("pages.json", known)
        print(f"記事 {min(i + 20, len(need))}/{len(need)}", flush=True)
    return known


def entities(qids):
    known = load("wikidata.json")
    need = [q for q in qids if q and q not in known]
    for i in range(0, len(need), 50):
        d = get("https://www.wikidata.org/w/api.php", action="wbgetentities", ids="|".join(need[i:i + 50]),
                props="claims")
        for q, e in d.get("entities", {}).items():
            def first(p):
                for c in e.get("claims", {}).get(p, []):
                    v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
                    if v:
                        return v
                return ""
            known[q] = {"image": first("P18"), "sci": first("P225")}
        save("wikidata.json", known)
        print(f"Wikidata {min(i + 50, len(need))}/{len(need)}", flush=True)
    return known


RANKS = {"Q146481": "domain", "Q3491997": "domain", "Q36732": "kingdom", "Q38348": "phylum", "Q334460": "phylum",
         "Q37517": "class", "Q36602": "order", "Q35409": "family", "Q34740": "genus", "Q7432": "species",
         "Q68947": "subspecies", "Q767728": "variety"}
RANK_JA = {"domain": "ドメイン", "kingdom": "界", "phylum": "門", "class": "綱", "order": "目", "family": "科",
           "genus": "属", "species": "種", "subspecies": "亜種", "variety": "変種"}


def taxa(qids):
    """Wikidata の番号 → {"parent", "rank", "ja", "la"}。親（P171）を根までたどって取る。"""
    known = load("taxa.json")
    todo = [q for q in dict.fromkeys(qids) if q and q not in known]
    rounds = 0
    while todo and rounds < 80:
        rounds += 1
        for i in range(0, len(todo), 50):
            d = get("https://www.wikidata.org/w/api.php", action="wbgetentities", ids="|".join(todo[i:i + 50]),
                    props="claims|labels", languages="ja")
            for q, e in d.get("entities", {}).items():
                def ids(p):
                    out = []
                    for c in sorted(e.get("claims", {}).get(p, []), key=lambda c: c.get("rank") != "preferred"):
                        v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
                        if c.get("rank") != "deprecated" and isinstance(v, dict) and "id" in v:
                            out.append(v["id"])
                    return out
                names = [c["mainsnak"]["datavalue"]["value"] for c in e.get("claims", {}).get("P225", [])
                         if c.get("mainsnak", {}).get("datavalue")]
                known[q] = {"parent": (ids("P171") or [""])[0], "rank": RANKS.get((ids("P105") or [""])[0], ""),
                            "ja": e.get("labels", {}).get("ja", {}).get("value", ""), "la": names[0] if names else ""}
        save("taxa.json", known)
        todo = [p for p in dict.fromkeys(known[q]["parent"] for q in todo if q in known) if p and p not in known]
        print(f"分類をたどる {rounds} 段め。残り {len(todo)}", flush=True)
    return known


def lineage(q, known):
    out, seen = {}, set()
    own = known.get(q, {}).get("rank", "")
    cur = q
    while cur and cur in known and cur not in seen:
        seen.add(cur)
        t = known[cur]
        if t["rank"] and t["rank"] not in out:
            out[t["rank"]] = t["ja"] if re.search(r"[ぁ-んァ-ヶ一-龥]", t["ja"]) else t["la"] or t["ja"]
        cur = t["parent"]
    return out, own


def box(text):
    """生物分類表の欄 → 値（波かっこの対応を数えて切り出す）"""
    m = re.search(r"\{\{\s*生物分類表", text)
    if not m:
        return {}
    depth, i, start = 0, m.start(), m.start()
    while i < len(text):
        if text.startswith("{{", i):
            depth += 1
            i += 2
        elif text.startswith("}}", i):
            depth -= 1
            i += 2
            if depth == 0:
                break
        else:
            i += 1
    body = text[start + 2:i - 2]
    out, depth, cur, parts = {}, 0, "", []
    j = 0
    while j < len(body):
        two = body[j:j + 2]
        if two in ("{{", "[["):
            depth += 1
            cur += two
            j += 2
        elif two in ("}}", "]]"):
            depth -= 1
            cur += two
            j += 2
        elif body[j] == "|" and depth == 0:
            parts.append(cur)
            cur = ""
            j += 1
        else:
            cur += body[j]
            j += 1
    parts.append(cur)
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            out.setdefault(k.strip(), v.strip())
    return out


def plain(v):
    v = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->", "", v, flags=re.S)
    v = re.sub(r"<br\s*/?>.*", "", v, flags=re.S)
    v = re.sub(r"\{\{(?:Sname|sname|snamei|Snamei)\|\|?[^}]*\}\}", "", v)
    v = re.sub(r"\{\{[^{}]*\}\}", "", v)
    v = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", v)
    v = re.sub(r"'{2,}|</?[a-z]+[^>]*>", "", v)
    return re.sub(r"\s+", " ", v).strip(" :：,、")


def taxon(v):
    """「スズメ目 Passeriformes」→「スズメ目」"""
    v = plain(v)
    m = re.match(r"[^\sA-Za-z]+", v)
    return m.group(0).strip("（(") if m else v


def sci_name(v):
    m = re.search(r"'{2,}\s*(?:\[\[[^\]|]*\|)?\s*([A-Z][a-z]+(?: [a-z×.\-]+){0,3})", v) or \
        re.search(r"\{\{(?:Snamei|snamei|Sname|sname)\|\|?([A-Z][a-z]+(?: [a-z×.\-]+){0,3})", v)
    return m.group(1).strip() if m else ""


def image_name(v):
    m = re.search(r"(?:File|ファイル|画像|Image)\s*:\s*([^|\]]+)", v, flags=re.I)
    return urllib.parse.unquote(m.group(1)).replace("_", " ").strip() if m else ""


def main():
    rows = data.read_tsv(DECK_DIR / "species.tsv")
    old = {r["id"]: r for r in data.read_tsv(DECK_DIR / "organisms.tsv")} if (DECK_DIR / "organisms.tsv").exists() else {}
    got = pages([r["title"] or r["name"] for r in rows])
    wd = entities([p["qid"] for p in got.values()])
    tx = taxa([p["qid"] for p in got.values()])
    out, seen = [], set()
    for r in rows:
        assert r["name"] not in seen, r["name"]
        seen.add(r["name"])
        p = got[r["title"] or r["name"]]
        b = box(p["text"])
        w = wd.get(p["qid"], {})
        line, own = lineage(p["qid"], tx)
        top = {"細菌": "細菌", "古細菌": "古細菌"}.get(r["kingdom"], "真核生物")
        row = {
            "id": "OG-" + hashlib.sha1(r["name"].encode()).hexdigest()[:8],
            "kingdom": r["kingdom"], "group": r["group"], "name": r["name"], "article": p["title"],
            "t_domain": taxon(b.get("ドメイン", "")) or line.get("domain", "") or top,
            "t_kingdom": taxon(b.get("界", "")) or line.get("kingdom", ""),
            "t_phylum": taxon(b.get("門", "")) or line.get("phylum", ""),
            "class": taxon(b.get("綱", "")) or line.get("class", ""),
            "order": taxon(b.get("目", "")) or line.get("order", ""),
            "family": taxon(b.get("科", "")) or line.get("family", ""),
            "genus": taxon(b.get("属", "")) or line.get("genus", ""), "rank": RANK_JA.get(own, ""),
            "sci": sci_name(b.get("学名", "")) or w.get("sci", ""), "en": plain(b.get("英名", "")),
            "status": plain(b.get("status", "")).upper()[:2],
            "image": image_name(b.get("画像", "")) or w.get("image", ""), "wikidata": p["qid"], "note": r["note"],
        }
        for k in ("image_fix", "skip", "memo"):
            row[k] = old.get(row["id"], {}).get(k, "")
        out.append(row)
    data.write_tsv(DECK_DIR / "organisms.tsv", out, COLUMNS, "\n".join(COMMENT))
    print(len(out), "件。記事なし", sum(1 for r in out if not r["article"]), "画像なし", sum(1 for r in out if not r["image"]),
          "科なし", sum(1 for r in out if not r["family"]), "学名なし", sum(1 for r in out if not r["sci"]))


if __name__ == "__main__":
    main()
