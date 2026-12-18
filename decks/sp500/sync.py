"""S&P 500 に入ったことのある会社の一覧を作る。

    .venv/bin/python decks/sp500/sync.py            # 取り置き（cache/sp500/）があれば使う
    .venv/bin/python decks/sp500/sync.py --fresh    # 取り直す

出どころは英語版ウィキペディアと Wikidata:
1. 「List of S&P 500 companies」（いまの構成銘柄。ティッカー・GICS の分野・本社・採用日・設立年）
2. 「Historical components of the S&P 500」（採用と除外の履歴。日付つき。2000年ごろより前は抜けが多い）
   この表に出てくる会社と、いまの構成銘柄をあわせたものが、このデッキの会社。
   表に無い古い入れ替えで外れた会社は入らない。
3. Wikidata（日本語の名前・説明、設立日、解散日、ロゴ）
"""
import argparse
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data  # noqa: E402

CACHE = ROOT / "cache" / "sp500"
API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"   # 個人を特定する情報は入れない
LIST, HISTORY = "List of S&P 500 companies", "Historical components of the S&P 500"
SECTOR_JA = {
    "Industrials": "資本財", "Health Care": "ヘルスケア", "Information Technology": "情報技術",
    "Utilities": "公益事業", "Financials": "金融", "Materials": "素材", "Consumer Discretionary": "一般消費財",
    "Real Estate": "不動産", "Communication Services": "通信サービス", "Consumer Staples": "生活必需品",
    "Energy": "エネルギー",
}
COLUMNS = ["id", "name", "name_ja", "article", "ticker", "periods", "now", "sector", "sub_industry", "hq",
           "founded", "dissolved", "reason", "logo", "summary", "summary_en", "wikidata", "name_fix",
           "summary_fix", "skip", "memo"]
COMMENT = (
    "S&P 500 に入ったことのある会社。sync.py が作る。機械的に取れる欄は毎回書き直される。\n"
    "id=英語版ウィキペディアの記事名（無ければ表の名前）から作った番号（変えない。カードの ID）。\n"
    "periods=S&P 500 に入っていた期間（「?」は、採用の日付が表に無いもの）。now=いま入っていれば 1。\n"
    "sector・sub_industry・hq=GICS の分野・業種と本社（いまの会社だけ）。reason=外れた理由（英語。表のまま）。\n"
    "手で直してよい欄: name_fix（カードに出す社名）、summary_fix（概要）、skip（1 でデッキに入れない）、memo。"
)


def get(url, params):
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers={"User-Agent": USER_AGENT})
    for attempt in range(8):
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                out = json.loads(res.read())
            time.sleep(1.5)
            return out
        except Exception as e:  # noqa: BLE001
            if attempt == 7:
                raise
            print(f"[wait] {e}")
            time.sleep(60 * (attempt + 1))


def wikitext(title, fresh=False):
    f = CACHE / (re.sub(r"\W+", "_", title) + ".txt")
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.exists() and not fresh:
        return f.read_text(encoding="utf-8")
    d = get(API, {"action": "parse", "page": title, "prop": "wikitext", "format": "json", "formatversion": 2})
    f.write_text(d["parse"]["wikitext"], encoding="utf-8")
    return d["parse"]["wikitext"]


def clean(cell):
    cell = re.sub(r"<ref[^>]*>.*?</ref>|<ref[^>]*/>|<!--.*?-->", "", cell, flags=re.S)
    return cell.strip().strip("|").strip()


def link(cell):
    """「[[記事|表示]]」→ (記事, 表示)。リンクが無ければ ("", 文字)。"""
    cell = clean(cell)
    m = re.search(r"\[\[([^\]|]+)(?:\|([^\]]*))?\]\]", cell)
    if m:
        return m.group(1).strip(), (m.group(2) or m.group(1)).strip()
    return "", re.sub(r"[\[\]']", "", cell)


def rows_of(table):
    """ウィキの表を、行ごとのセルの並びにする（1セルが1行、または || 区切り）。"""
    out = []
    for row in re.split(r"\n\|-[^\n]*", table):
        cells = []
        for line in row.split("\n"):
            if line.startswith("|") and not line.startswith("|}") and not line.startswith("|+"):
                cells += [c for c in re.split(r"\|\|", line[1:])]
        cells = [c for c in cells]
        if cells and cells[0].strip() == "":
            cells = cells[1:]
        if cells:
            out.append(cells)
    return out


def parse_current(text):
    table = text[text.index('id="constituents"'):]
    table = table[:table.index("\n|}")]
    out = []
    for c in rows_of(table):
        c = [x for x in c]
        if len(c) < 8:
            continue
        ticker = re.search(r"\|([A-Z.\-]+)\}\}", c[0])
        article, label = link(c[1])
        out.append({"ticker": ticker.group(1) if ticker else clean(c[0]), "article": article, "label": label,
                    "sector": clean(c[2]), "sub": clean(c[3]),
                    "hq": re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", clean(c[4])),
                    "added": clean(c[5]), "founded": clean(c[7])})
    return out


def parse_history(text):
    table = text[text.index('id="changes"'):]
    table = table[:table.index("\n|}")]
    out = []
    for c in rows_of(table):
        if len(c) < 6:
            continue
        try:
            date = datetime.strptime(clean(c[0]), "%B %d, %Y").date()
        except ValueError:
            continue
        reason = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", clean(c[5]))
        out.append({"date": date, "add_ticker": clean(c[1]), "add": link(c[2]), "rm_ticker": clean(c[3]),
                    "rm": link(c[4]), "reason": reason})
    return sorted(out, key=lambda r: r["date"])


def resolve(titles):
    """記事名 → 転送先の記事名と Wikidata の番号。"""
    f = CACHE / "redirects.json"
    known = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    need = sorted({t for t in titles if t and t not in known})
    for i in range(0, len(need), 50):
        d = get(API, {"action": "query", "titles": "|".join(need[i:i + 50]), "redirects": 1, "prop": "pageprops",
                      "ppprop": "wikibase_item", "format": "json", "formatversion": 2})
        q = d["query"]
        norm = {x["from"]: x["to"] for x in q.get("normalized", [])}
        red = {x["from"]: x["to"] for x in q.get("redirects", [])}
        pages = {p["title"]: p for p in q["pages"]}
        for t in need[i:i + 50]:
            to = norm.get(t, t)
            to = red.get(to, to)
            p = pages.get(to, {})
            known[t] = {"title": "" if p.get("missing") else to, "qid": p.get("pageprops", {}).get("wikibase_item", "")}
        f.write_text(json.dumps(known, ensure_ascii=False, indent=0), encoding="utf-8")
    return known


def wikidata(qids):
    f = CACHE / "wikidata.json"
    known = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    need = sorted({q for q in qids if q and q not in known})
    for i in range(0, len(need), 50):
        d = get("https://www.wikidata.org/w/api.php",
                {"action": "wbgetentities", "ids": "|".join(need[i:i + 50]), "props": "labels|descriptions|claims",
                 "languages": "ja|en", "format": "json"})
        for q in need[i:i + 50]:
            e = d["entities"][q]

            def claim(p):
                for c in e.get("claims", {}).get(p, []):
                    v = c["mainsnak"].get("datavalue", {}).get("value")
                    if v:
                        return v
                return None

            def day(v):
                if not v:
                    return ""
                y, m, dd = v["time"][1:11].split("-")
                return f"{int(y)}年" + (f"{int(m)}月" if v["precision"] >= 10 else "") + \
                    (f"{int(dd)}日" if v["precision"] >= 11 else "")
            known[q] = {"ja": e.get("labels", {}).get("ja", {}).get("value", ""),
                        "desc": e.get("descriptions", {}).get("ja", {}).get("value", ""),
                        "desc_en": e.get("descriptions", {}).get("en", {}).get("value", ""),
                        "founded": day(claim("P571")), "dissolved": day(claim("P576")), "logo": claim("P154") or ""}
        f.write_text(json.dumps(known, ensure_ascii=False, indent=0), encoding="utf-8")
    return known


def ja_date(d):
    return f"{d.year}年{d.month}月{d.day}日"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true")
    args = ap.parse_args()
    current = parse_current(wikitext(LIST, args.fresh))
    history = parse_history(wikitext(HISTORY, args.fresh))
    print("いま", len(current), "社、入れ替え", len(history), "件")
    titles = [c["article"] for c in current] + [h[k][0] for h in history for k in ("add", "rm")]
    red = resolve(titles)

    def key(article, label):
        return (red.get(article, {}).get("title") or article or label).strip()

    firms = {}   # 鍵 → 情報

    def firm(article, label, ticker):
        k = key(article, label)
        f = firms.setdefault(k, {"key": k, "label": label, "article": red.get(article, {}).get("title", ""),
                                 "qid": red.get(article, {}).get("qid", ""), "ticker": ticker, "spans": [],
                                 "open": None, "is_open": False, "reason": "", "now": None})
        return f

    for h in history:
        if h["add"][1]:
            f = firm(*h["add"], h["add_ticker"])
            f["open"], f["is_open"] = h["date"], True
        if h["rm"][1]:
            f = firm(*h["rm"], h["rm_ticker"])
            f["spans"].append((f["open"] if f["is_open"] else None, h["date"]))
            f["open"], f["is_open"], f["reason"] = None, False, h["reason"]
    for c in current:
        f = firm(c["article"], c["label"], c["ticker"])
        try:
            added = datetime.strptime(c["added"][:10], "%Y-%m-%d").date()
        except ValueError:
            added = f["open"]
        f.update(now=c, ticker=c["ticker"], label=c["label"])
        f["spans"].append((added, "now"))
    for f in firms.values():   # 表では採用されたまま、いまの一覧に無いもの（表の抜け）
        if f["is_open"] and not f["now"]:
            f["spans"].append((f["open"], "?"))
    info = wikidata([f["qid"] for f in firms.values()])
    old = {r["id"]: r for r in data.read_tsv(DECK_DIR / "companies.tsv")}
    out = []
    for f in firms.values():
        w = info.get(f["qid"], {})
        c = f["now"] or {}
        periods = "、".join(
            (ja_date(a) if a else "?") + "〜" + ("" if b == "now" else "?" if b == "?" else ja_date(b))
            for a, b in f["spans"])
        row = {
            "id": "SP-" + hashlib.sha1(f["key"].encode()).hexdigest()[:8],
            "name": f["label"], "name_ja": w.get("ja", ""), "article": f["article"], "ticker": f["ticker"],
            "periods": periods, "now": "1" if f["now"] else "",
            "sector": SECTOR_JA.get(c.get("sector", ""), c.get("sector", "")), "sub_industry": c.get("sub", ""),
            "hq": c.get("hq", ""), "founded": w.get("founded", "") or (c.get("founded", "") and c["founded"][:4] + "年"),
            "dissolved": w.get("dissolved", ""), "reason": "" if f["now"] else f["reason"], "logo": w.get("logo", ""),
            "summary": w.get("desc", ""), "summary_en": w.get("desc_en", ""), "wikidata": f["qid"],
        }
        before = old.get(row["id"], {})
        for k in ("name_fix", "summary_fix", "skip", "memo"):
            row[k] = before.get(k, "")
        out.append(row)
    out.sort(key=lambda r: (r["now"] != "1", r["name"].lower()))
    data.write_tsv(DECK_DIR / "companies.tsv", out, COLUMNS, COMMENT)
    print(len(out), "社。いま", sum(1 for r in out if r["now"]), "社。記事なし", sum(1 for r in out if not r["article"]),
          "ロゴあり", sum(1 for r in out if r["logo"]), "日本語名あり", sum(1 for r in out if r["name_ja"]),
          "日本語の説明あり", sum(1 for r in out if r["summary"]))


if __name__ == "__main__":
    main()
