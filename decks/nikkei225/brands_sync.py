"""日経225 の各社の商品・ブランドの画像を探して brand_images.tsv を作る。

    .venv/bin/python decks/nikkei225/brands_sync.py

brands.tsv（AI が書いた、各社の商品・ブランドと企業間の関係）の brands 列の1つずつについて、日本語版ウィキペディアの
記事を引き、その記事の自由に使える代表画像（page_image_free）か、Wikidata のロゴ（P154）・画像（P18）のうち
Wikimedia Commons にあるものを採る。記事が無い・画像が無いものは画像なしで名前だけ載る。

brand_images.tsv の列:
    id・brand   会社の ID と、商品・ブランドの表示名
    title       引いた記事名（brands.tsv の「表示名=記事名」。無ければ表示名）
    image       見つけた Commons のファイル名（機械的。空なら画像なし）
    image_fix   手で直すとき（Commons のファイル名。「-」なら画像を出さない）
    memo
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
CACHE = ROOT / "cache" / "nikkei225"
COLUMNS = ["id", "brand", "title", "image", "image_fix", "memo"]
COMMENT = ("日経225 の各社の商品・ブランドの画像。brands_sync.py が作る。手で直すのは image_fix（「-」は画像を出さない）と memo だけ。\n"
           "image は日本語版ウィキペディアの記事の代表画像か Wikidata のロゴ・画像（Wikimedia Commons にあるもの）")


def get(url):
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as res:
                return json.load(res)
        except Exception as e:  # noqa: BLE001
            print("[やり直す]", e, flush=True)
            time.sleep(15 * (attempt + 1))
    return None


def parse(cell):
    """brands 列 → [(表示名, 記事名)]"""
    out = []
    for item in cell.split(";"):
        item = item.strip()
        if item:
            show, _, title = item.partition("=")
            out.append((show.strip(), (title or show).strip()))
    return out


def pages(titles):
    path = CACHE / "brand_pages.json"
    out = json.loads(path.read_text()) if path.exists() else {}
    todo = [t for t in dict.fromkeys(titles) if t not in out]
    for i in range(0, len(todo), 20):
        j = get("https://ja.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "titles": "|".join(todo[i:i + 20]), "prop": "pageprops",
            "ppprop": "wikibase_item|disambiguation|page_image_free", "redirects": 1, "format": "json"}))
        if not j:
            continue
        q = j["query"]
        back = {}
        for k in ("normalized", "redirects"):
            for x in q.get(k, []):
                back[x["to"]] = back.get(x["from"], x["from"])
        for p in q["pages"].values():
            pp = p.get("pageprops", {})
            out[back.get(p["title"], p["title"])] = {
                "page": p["title"], "missing": "missing" in p, "dis": "disambiguation" in pp,
                "qid": pp.get("wikibase_item"), "image": pp.get("page_image_free")}
        for t in todo[i:i + 20]:
            out.setdefault(t, {"page": t, "missing": True, "dis": False, "qid": None, "image": None})
        path.write_text(json.dumps(out, ensure_ascii=False, indent=0))
        time.sleep(2)
    return out


def wikidata(qids):
    path = CACHE / "brand_wd.json"
    out = json.loads(path.read_text()) if path.exists() else {}
    todo = sorted(set(q for q in qids if q) - set(out))
    for i in range(0, len(todo), 50):
        j = get("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({
            "action": "wbgetentities", "ids": "|".join(todo[i:i + 50]), "props": "claims", "format": "json"}))
        if not j:
            continue
        for q, e in j["entities"].items():
            o = {}
            for p in ("P154", "P18"):
                for c in e.get("claims", {}).get(p, []):
                    v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
                    if v and c.get("rank") != "deprecated":
                        o.setdefault(p, v)
            out[q] = o
        path.write_text(json.dumps(out, ensure_ascii=False))
        time.sleep(1)
    return out


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    path = DECK_DIR / "brand_images.tsv"
    old = {(r["id"], r["brand"]): r for r in data.read_tsv(path)} if path.exists() else {}
    items = [(r["id"], show, title) for r in data.read_tsv(DECK_DIR / "brands.tsv") for show, title in parse(r["brands"])]
    pg = pages([t for _, _, t in items])
    wd = wikidata(p["qid"] for p in pg.values())
    rows = []
    from collections import Counter
    shared = Counter(t for _, _, t in set(items))   # その記事名を挙げた会社の数
    for cid, show, title in items:
        p = pg.get(title, {})
        image = ""
        if p and not p.get("missing") and not p.get("dis"):
            ent = wd.get(p.get("qid") or "", {})
            if p.get("page", title).replace("_", " ") != title or shared[title] > 1:
                # 別の記事への転送（会社の記事などに飛ぶ）と、何社にも出てくる一般的な語（建築、土木 など）は、ロゴがあるときだけ
                image = ent.get("P154") or ""
            else:
                image = p.get("image") or ent.get("P154") or ent.get("P18") or ""
        o = old.get((cid, show), {})
        rows.append({"id": cid, "brand": show, "title": title, "image": image.replace("_", " "),
                     "image_fix": o.get("image_fix", ""), "memo": o.get("memo", "")})
    data.write_tsv(path, rows, COLUMNS, COMMENT)
    print(len(rows), "件、画像あり", sum(1 for r in rows if r["image"]))


if __name__ == "__main__":
    main()
