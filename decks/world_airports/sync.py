"""世界の主要空港デッキの正本（airports.tsv）を作る。

    .venv/bin/python decks/world_airports/sync.py            # 取ってある記事で作り直す
    .venv/bin/python decks/world_airports/sync.py --refresh  # 記事を取り直す

空港の選び方（2026-12-23 に利用者と決めた3つ。どれか1つに当てはまれば入れる）:
- 利用者TOP100: 年間の旅客数の世界順位で上位 PAX_TOP。上位50は英語版ウィキペディア「List of busiest airports by
  passenger traffic」の2025年の表（国際空港評議会 ACI の順位）。51位から下は ACI の順位が公開されていないので、
  各空港の英語版の記事の情報欄にある旅客数（2025年、無ければ2024年）で並べる。古い年の数しか無い空港は PAX_FIX で直す。
- ハブ空港: 国際線の定期便の行き先を国連の地理区分（M49。中間区分があればそれ、無ければ小区分の22区分）に分けたとき、
  行き先のある区分の数が多い順に上位 HUB_TOP（同じ区分の数は、国外の行き先の空港の数が多い順）。いろいろな地域に
  直行便を持つ空港を選ぶため（はじめは国外の行き先の数で選んだが、近い国への路線が多いヨーロッパの空港に偏ったので
  2026-12-23 に利用者がこの数え方に替えた）。
  行き先は英語版の各空港の記事の「Airlines and destinations」の旅客便の表から取る。チャーター便は数えない（季節便は数える）。
  行き先が都市で書かれていて、その都市の空港がほかの航空会社の行き先にもあるときは、同じ行き先として1つに数える。
  国外かどうかは Wikidata の国（P17）で決め、香港・マカオは中国本土と別に数える。
- 空の玄関口: 世界の国デッキの国（海外領土を除く）ごとに、旅客数がいちばん多い空港（記事の情報欄の数。年はそろわない）。
  旅客数の分かる空港が無い国は、国外の行き先がいちばん多い空港。国際線のある空港があれば、国際線の無い空港は選ばない
  （新しい空港に移って記事の旅客数だけが残る古い空港を除くため）。決まらない国は GATEWAY_FIX に書く。
  空港の無い国と GATEWAY_SKIP の国は入れない。

候補: Wikidata の空港（IATA コードと英語版の記事があり、閉港していないもの）のうち、国際空港（Q644371）か、
年間旅客数（P3872）が500万人以上の年があるもの、と上の表の空港。
日本語名は日本語版ウィキペディアの記事名（かっこの補足を外す）。無ければ NAME_FIX。座標・国・主な都市（P931）は Wikidata。
"""
import argparse
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "decks" / "world_cities"))
from ankigen import data  # noqa: E402
import sync as wc  # noqa: E402  （世界の主要都市デッキの取得の道具を使い回す）

TSV = DECK_DIR / "airports.tsv"
CACHE = ROOT / "cache" / "world_airports"
BUSIEST = "List_of_busiest_airports_by_passenger_traffic"
PAX_TOP = 100
HUB_TOP = 100
ACI_YEAR = "2025"
# 記事の情報欄の数が古い年（2023年より前）か無い空港の旅客数: IATA → (旅客数, 年, 出典)
PAX_FIX = {
    "CJU": (29619606, 2025, "英語版「List of the busiest airports in South Korea」"),
    "GMP": (22990599, 2025, "英語版「List of the busiest airports in South Korea」"),
    "AGP": (26760549, 2025, "英語版「List of the busiest airports in Spain」"),
}
# 日本語版に記事が無い空港の日本語名
NAME_FIX = {}
# 選ばない候補（同じ空港の別項目など）: IATA
SKIP = {"KBP", "SIP"}   # キーウ: 2022年から旅客便が無い（記事の表は休止中の路線）。シンフェロポリ: クリミア
# 候補の探し方で漏れる、国の玄関口の空港（Wikidata で国際空港になっていないもの）: IATA
EXTRA = ["TLL", "SKP", "TGD", "BZV", "DOM", "TNR", "OUA"]
# 記事の旅客数が古く、ほかの空港が1位と分かっている国の空の玄関口: 国 → IATA
GATEWAY_FIX = {
    "bf": "OUA",   # ワガドゥグー（記事に旅客数が無く、ボボ・ディウラッソの2020年の数だけが残る）
    "so": "MGQ",   # モガディシュ（キスマヨの2013年の数だけが残る）
    "sd": "PZU",   # ポートスーダン（2023年からの戦争でハルツームは使われていない）
    "fm": "PNI",   # ポンペイ（首都。国外の行き先の数がチューク・コスラエと同じ）
    "ir": "IKA",   # エマーム・ホメイニー（テヘランの国際線の空港。マシュハドは2017年の数しか無い）
}
# Wikidata の IATA コードが違う空港: 候補の IATA → 正しい IATA
IATA_FIX = {"BSZ": "FRU"}   # マナス国際空港
# 空の玄関口を選ばない国（旅客便が無い）
GATEWAY_SKIP = {"ua"}
M49_URL = "https://unstats.un.org/unsd/methodology/m49/overview/"
# M49 に載っていない国・地域の区分
M49_FIX = {"tw": "Eastern Asia", "xk": "Southern Europe"}
COLUMNS = ["id", "iata", "name_ja", "name_en", "country", "pref", "city", "lat", "lon",
           "pax", "pax_year", "pax_rank", "pax_source", "intl_dest", "dest_rank", "reasons", "enwiki", "jawiki",
           "regions", "region_rank"]
COMMENT = (
    "世界の主要空港の生データ（正本）。sync.py が毎回作り直す（直すときは sync.py の PAX_FIX・NAME_FIX・SKIP に書く）。\n"
    "id=Wikidata の Q番号 / iata=IATA の空港コード / country=ISO 2文字の国コード / pref=日本の空港の都道府県 / city=主な都市（日本語）\n"
    "pax=年間の旅客数（年は pax_year、出典は pax_source。ACI=国際空港評議会の順位表、記事=英語版の記事の情報欄）/ "
    "pax_rank=その世界順位（上位だけ）\n"
    "intl_dest=国際線の定期便の行き先の数（英語版の記事の就航地の表から数えたもの）/ dest_rank=その順位（上位だけ）\n"
    "regions=国際線の行き先のある国連の地理区分の数 / region_rank=その順位（同じ数は同じ順位）\n"
    "reasons=選んだ理由（利用者・ハブ・玄関口。「,」区切り）"
)
AIRPORT_CLASS = "Q644371"
BAD_TITLE = re.compile(r"Air Base|Air Station|Air Force|[Ss]tation$|Heliport|RAAF|CFB|Joint Base|Reserve")


def candidates():
    """{IATA: {q, en}}。"""
    rows = wc.sparql(f"""SELECT ?a ?iata ?en WHERE {{
      ?a wdt:P238 ?iata.
      ?e schema:about ?a; schema:isPartOf <https://en.wikipedia.org/>; schema:name ?en.
      {{ ?a wdt:P31/wdt:P279* wd:{AIRPORT_CLASS} }} UNION {{ ?a wdt:P3872 ?p. FILTER(?p >= 5000000) }}
      FILTER NOT EXISTS {{ ?a wdt:P3999|wdt:P576 ?closed }} }}""")
    out = {}
    for b in rows:
        iata, en, q = b["iata"]["value"], b["en"]["value"], b["a"]["value"].rsplit("/", 1)[1]
        if BAD_TITLE.search(en) or iata in SKIP:
            continue
        old = out.get(iata)
        if old and re.search(r"Airport|Aeropuerto|Aeroporto|Flughafen|Aéroport", old["en"]):
            continue
        out[iata] = {"q": q, "en": en}
    return out


def by_iata(codes):
    """表にだけ出てくる空港（候補に入らなかったもの）を IATA から足す。"""
    vals = " ".join(f'"{c}"' for c in codes)
    rows = wc.sparql(f"""SELECT ?a ?iata ?en WHERE {{ VALUES ?iata {{ {vals} }} ?a wdt:P238 ?iata.
      ?e schema:about ?a; schema:isPartOf <https://en.wikipedia.org/>; schema:name ?en.
      FILTER NOT EXISTS {{ ?a wdt:P3999|wdt:P576 ?closed }} }}""")
    out = {}
    for b in rows:
        en = b["en"]["value"]
        if not BAD_TITLE.search(en):
            out.setdefault(b["iata"]["value"], {"q": b["a"]["value"].rsplit("/", 1)[1], "en": en})
    return out


def wikitexts(titles, refresh):
    """{記事名: 本文}。cache/world_airports/enwiki.json に取っておく。転送は「#元の名前」→ 先の名前で持つ。"""
    path = CACHE / "enwiki.json"
    pages = {} if refresh or not path.exists() else json.loads(path.read_text())
    need = [t for t in dict.fromkeys(titles) if t not in pages and "#" + t not in pages]
    for i in range(0, len(need), 50):
        chunk = need[i:i + 50]
        res = json.loads(wc.fetch("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main", "format": "json",
             "formatversion": "2", "redirects": "1", "titles": "|".join(chunk)})))["query"]
        for key in ("normalized", "redirects"):
            for r in res.get(key, []):
                pages["#" + r["from"]] = r["to"]
        for p in res["pages"]:
            if "revisions" in p:
                pages[p["title"]] = p["revisions"][0]["slots"]["main"]["content"]
        print(f"  記事 {min(i + 50, len(need))}/{len(need)}", flush=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pages, ensure_ascii=False))
    return pages


def page(pages, title):
    for _ in range(4):
        if "#" + title in pages:
            title = pages["#" + title]
    return pages.get(title, "")


def strip(text):
    return re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", "", text, flags=re.S)


def aci_table():
    """[(IATA, 旅客数)]。ACI の順位表（ACI_YEAR 年）。"""
    text = wc.fetch(f"https://en.wikipedia.org/w/index.php?title={BUSIEST}&action=raw").decode("utf-8")
    sec = re.split(r"\n==\s*", text)
    body = next(s for s in sec if s.startswith(f"{ACI_YEAR} statistics"))
    rows = re.findall(r"\|\|\s*([A-Z]{3})/[A-Z]{4}\s*\|\|[^|]*\|(?:\{\{0\}\})*([\d,]+)", body)
    return [(c, int(p.replace(",", ""))) for c, p in rows]


def infobox_pax(text):
    """(旅客数, 年)。記事の情報欄（Infobox airport）の数。"""
    text = strip(text)
    year = re.search(r"\|\s*stat[-_]year\s*=\s*(\d{4})", text)
    for k in range(1, 9):
        h = re.search(rf"\|\s*stat{k}[-_]header\s*=\s*([^\n|]*)", text)
        if not h or not re.search(r"passenger", h.group(1), re.I) or re.search(
                r"international|domestic|change|transit", h.group(1), re.I):
            continue
        d = re.search(rf"\|\s*stat{k}[-_]data\s*=\s*([^\n]*)", text)
        if not d:
            return None, None
        s = re.sub(r"\{\{[^}]*\}\}", "", d.group(1))
        n = re.search(r"(\d{1,3}(?:[,.]\d{3})+|\d+(?:\.\d+)?)\s*(million)?", s)
        if not n:
            return None, None
        num = n.group(1)
        if n.group(2):
            value = float(num.replace(",", "")) * 1e6
        else:
            value = float(re.sub(r"[,.]", "", num))
        return int(value), int(year.group(1)) if year else None
    return None, None


def _split_top(s):
    parts, depth, cur, i = [], 0, "", 0
    while i < len(s):
        two = s[i:i + 2]
        if two in ("{{", "[["):
            depth, cur, i = depth + 1, cur + two, i + 2
        elif two in ("}}", "]]"):
            depth, cur, i = depth - 1, cur + two, i + 2
        elif s[i] == "|" and depth == 0:
            parts.append(cur)
            cur, i = "", i + 1
        else:
            cur, i = cur + s[i], i + 1
    return parts + [cur]


def _links(cell):
    cell = re.split(r"(?i)charter\s*:", cell)[0]   # チャーター便から後ろは数えない
    return [x.strip() for x in re.findall(r"\[\[([^\]|#]+)", cell)]


def dest_links(text):
    """就航地の表（旅客便）のリンク先の記事名。表が無ければ None。"""
    m = re.search(r"\n==+\s*Airlines and destinations\s*==+\s*\n", text)
    if not m:
        return None
    rest = text[m.end():]
    end = re.search(r"\n==\s*[^=]", rest)
    sec = rest[:end.start()] if end else rest
    cargo = re.search(r"\n===+\s*Cargo", sec)
    sec = strip(sec[:cargo.start()] if cargo else sec)
    links = []
    for m in re.finditer(r"\{\{\s*Airport[- ]dest(?:ination)?[- ]list", sec, re.I):
        i, depth, j = m.start(), 0, m.start()
        while j < len(sec):
            if sec.startswith("{{", j):
                depth, j = depth + 1, j + 2
            elif sec.startswith("}}", j):
                depth, j = depth - 1, j + 2
                if depth == 0:
                    break
            else:
                j += 1
        parts = [p for p in _split_top(sec[i + 2:j - 2])[1:] if not re.match(r"\s*\w+\s*=", p)]
        for k in range(1, len(parts), 2):   # 航空会社・行き先・航空会社・行き先…
            links += _links(parts[k])
    if "{|" in sec:
        for row in sec.split("\n|-"):
            cells = re.split(r"\n\||\|\|", row)
            if len(cells) >= 3:
                links += _links(" ".join(cells[2:]))
    return sorted(set(links))


def m49():
    """{ISO 2文字（小文字）: 地理区分の名前（英語）}。国連統計部の M49 の表（中間区分があればそれ、無ければ小区分）。"""
    import html as htmlmod
    path = CACHE / "m49.html"
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(wc.fetch(M49_URL))
    text = path.read_text(encoding="utf-8")
    i = text.find('id = "downloadTableEN"')
    table = text[i:text.find("</table>", i)]
    out = {}
    for row in re.findall(r"<tr>(.*?)</tr>", table, re.S)[1:]:
        c = [htmlmod.unescape(re.sub("<.*?>", "", x)).strip() for x in re.findall(r"<td>(.*?)</td>", row, re.S)]
        if len(c) >= 11 and c[10]:
            out[c[10].lower()] = c[7] or c[5]
    return out | M49_FIX


def place_info(qids):
    """{Q番号: {cc, iata, airline, served}}。行き先の国を決めるための Wikidata の情報。
    オランダ（Q55）・オランダ王国・デンマーク王国（ISO の国コードが付いていない項目）は、オランダ・デンマークとして数える。"""
    out = {}
    qids = sorted(set(qids))
    for i in range(0, len(qids), 200):
        vals = " ".join("wd:" + q for q in qids[i:i + 200])
        for b in wc.sparql(f"""SELECT ?i ?cc ?air ?airline ?served ?sar WHERE {{ VALUES ?i {{ {vals} }}
             OPTIONAL {{ ?i wdt:P17 ?ctry. OPTIONAL {{ ?ctry wdt:P297 ?cc0 }}
                        BIND(COALESCE(?cc0, IF(?ctry IN (wd:Q29999, wd:Q55), "NL", IF(?ctry = wd:Q756617, "DK", ""))) AS ?cc) }}
             OPTIONAL {{ ?i wdt:P238 ?air }}
             OPTIONAL {{ ?i wdt:P229 ?airline }} OPTIONAL {{ ?i wdt:P931 ?served }}
             OPTIONAL {{ VALUES ?sar {{ wd:Q8646 wd:Q14773 }} ?i wdt:P131* ?sar }} }}"""):
            q = b["i"]["value"].rsplit("/", 1)[1]
            e = out.setdefault(q, {"cc": set(), "served": set()})
            if b.get("cc", {}).get("value"):
                e["cc"].add(b["cc"]["value"].lower())
            if "air" in b:
                e["iata"] = b["air"]["value"]
            if "airline" in b:
                e["airline"] = True
            if "served" in b:
                e["served"].add(b["served"]["value"].rsplit("/", 1)[1])
            if "sar" in b:   # 香港・マカオ
                e["sar"] = "hk" if b["sar"]["value"].endswith("Q8646") else "mo"
        time.sleep(1)
    return out


def country_of(e):
    if not e:
        return ""
    if e.get("sar"):
        return e["sar"]
    return sorted(e["cc"])[0] if len(e["cc"]) == 1 else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="記事を取り直す")
    args = ap.parse_args()

    aci = aci_table()
    print(f"ACI の順位表（{ACI_YEAR}年）: {len(aci)}空港")
    cands = candidates()
    cands.update({k: v for k, v in by_iata([c for c, _ in aci if c not in cands] + EXTRA).items() if k not in cands})
    for c in SKIP:
        cands.pop(c, None)
    print(f"候補: {len(cands)}空港")
    pages = wikitexts([v["en"] for v in cands.values()], args.refresh)

    # 行き先の数え上げ
    links = {c: dest_links(page(pages, v["en"])) for c, v in cands.items()}
    rpath = CACHE / "resolved.json"   # 行き先の記事名 → Q番号 → 国。取り直しは --refresh
    t2q, own, info = ({}, {}, {}) if args.refresh or not rpath.exists() else json.loads(rpath.read_text())
    for d in (own, info):
        for e in d.values():
            e["cc"], e["served"] = set(e["cc"]), set(e["served"])
    titles = sorted({x for ls in links.values() if ls for x in ls} - set(t2q))   # 取ってないものだけ取る
    if titles:
        t2q.update(wc.resolve_titles(titles))
        t2q.update({t: None for t in titles if t not in t2q})
    own.update(place_info([v["q"] for v in cands.values() if v["q"] not in own]))
    info.update(place_info({q for q in t2q.values() if q and q not in info}))
    plain = lambda d: {q: {**e, "cc": sorted(e["cc"]), "served": sorted(e["served"])} for q, e in d.items()}
    rpath.write_text(json.dumps([t2q, plain(own), plain(info)], ensure_ascii=False))
    intl, intl_cc = {}, {}
    for c, ls in links.items():
        if not ls:
            continue
        home = country_of(own.get(cands[c]["q"]))
        dests = {t2q[x] for x in ls if t2q.get(x)}
        dests = {q for q in dests if not info.get(q, {}).get("airline") and country_of(info.get(q))}
        served = {s for q in dests if info[q].get("iata") for s in info[q]["served"]}
        dests = {q for q in dests if info[q].get("iata") or q not in served}   # 都市と、その都市の空港の重複
        intl[c] = sum(1 for q in dests if country_of(info[q]) != home) if home else 0
        intl_cc[c] = sorted(country_of(info[q]) for q in dests if home and country_of(info[q]) != home)

    # 旅客数の順位
    pax = {}
    for c, v in cands.items():
        n, y = infobox_pax(page(pages, v["en"]))
        if n and y and y >= 2024:
            pax[c] = (n, y, "記事")
    for c, (n, y, src) in PAX_FIX.items():
        pax[c] = (n, y, src)
    for c, n in aci:
        pax[c] = (n, int(ACI_YEAR), "ACI")
    aci_codes = [c for c, _ in aci]
    rest = sorted((c for c in pax if c not in aci_codes and c in cands), key=lambda c: -pax[c][0])
    pax_order = aci_codes + rest
    pax_rank = {c: i for i, c in enumerate(pax_order, 1)}
    dest_order = sorted((c for c in intl if intl[c]), key=lambda c: -intl[c])
    dest_rank = {}
    for i, c in enumerate(dest_order):   # 同じ数は同じ順位
        dest_rank[c] = dest_rank[dest_order[i - 1]] if i and intl[c] == intl[dest_order[i - 1]] else i + 1
    region_of = m49()
    regions = {c: len({region_of[x] for x in cc if region_of.get(x)}) for c, cc in intl_cc.items()}
    for c, cc in intl_cc.items():
        unknown = sorted({x for x in cc if not region_of.get(x)})
        if unknown:
            print(f"[warn] {c}: 地理区分の分からない国 {unknown}")
    hub_order = sorted((c for c in regions if regions[c]), key=lambda c: (-regions[c], -intl[c]))
    region_rank = {}
    for i, c in enumerate(hub_order):
        region_rank[c] = region_rank[hub_order[i - 1]] if i and regions[c] == regions[hub_order[i - 1]] else i + 1

    # 空の玄関口: 国ごとの旅客数1位（旅客数の分かる空港が無ければ、国外の行き先がいちばん多い空港）
    any_pax = {}
    for c, v in cands.items():
        n, y = infobox_pax(page(pages, v["en"]))
        any_pax[c] = (pax[c][0], pax[c][1]) if c in pax else (n, y)
    sovereign = {r["code"] for r in data.read_tsv(ROOT / "decks" / "countries" / "countries.tsv")
                 if r.get("scope") != "territory"}
    gateway = {}
    has_intl = {country_of(own.get(v["q"])) for c, v in cands.items() if intl.get(c)}
    for c, v in cands.items():
        home = country_of(own.get(v["q"]))
        if home not in sovereign or home in GATEWAY_SKIP:
            continue
        if home in has_intl and not intl.get(c):
            continue
        key = (2, 0) if GATEWAY_FIX.get(home) == c else (1, any_pax[c][0]) if any_pax[c][0] else (0, intl.get(c, 0))
        if home not in gateway or key > gateway[home][0]:
            gateway[home] = (key, c)
    print(f"空の玄関口: {len(gateway)}か国（空港の無い国・選ばない国: "
          f"{' '.join(sorted(sovereign - set(gateway)))}）")

    chosen = {}
    for c in pax_order[:PAX_TOP]:
        chosen.setdefault(c, []).append("利用者")
    for c in hub_order[:HUB_TOP]:
        chosen.setdefault(c, []).append("ハブ")
    for _, c in gateway.values():
        chosen.setdefault(c, []).append("玄関口")
    missing = [c for c in chosen if c not in cands]
    if missing:
        print(f"[warn] 候補に無い空港: {missing}")

    ents = wc.entities([cands[c]["q"] for c in chosen if c in cands])
    iso = {}
    for b in wc.sparql("SELECT ?c ?iso WHERE { ?c wdt:P297 ?iso }"):
        iso[b["c"]["value"].rsplit("/", 1)[1]] = b["iso"]["value"].lower()
    served_q = {c: wc.claim_ids(ents[cands[c]["q"]], "P931") for c in chosen if c in cands}
    served_e = wc.entities([q for qs in served_q.values() for q in qs[:1]], props="labels|sitelinks|claims")
    jp = [c for c in chosen if c in cands and country_of(own.get(cands[c]["q"])) == "jp"]
    prefs = {}
    for c in jp:
        e = ents[cands[c]["q"]]
        ups = wc.claim_ids(e, "P131")
        lv = wc.entities(ups, props="labels|claims")
        lv2 = wc.entities([p for q in lv for p in wc.claim_ids(lv[q], "P131")], props="labels")
        for q in ups + [p for q in lv for p in wc.claim_ids(lv[q], "P131")]:
            name = (lv.get(q) or lv2.get(q) or {}).get("labels", {}).get("ja", {}).get("value", "")
            if re.search(r"(都|道|府|県)$", name):
                prefs[c] = name
                break

    out = []
    for c, reasons in chosen.items():
        if c not in cands:
            continue
        q = cands[c]["q"]
        e = ents.get(q, {})
        jt = e.get("sitelinks", {}).get("jawiki", {}).get("title", "")
        name_ja = NAME_FIX.get(c) or re.sub(r"\s*[（(].*?[)）]$", "", jt) or e.get("labels", {}).get("ja", {}).get("value", "")
        coord = wc.best_claims(e, "P625")
        lat = lon = ""
        if coord:
            v = coord[0]["mainsnak"]["datavalue"]["value"]
            lat, lon = f"{v['latitude']:.4f}", f"{v['longitude']:.4f}"
        city = ""
        if served_q.get(c):
            se = served_e.get(served_q[c][0], {})
            city = wc.ja_name(se, country_of(own.get(q)))
        n, y, src = pax.get(c) or (*any_pax.get(c, ("", "")), "記事")
        if not n:
            n, y, src = "", "", ""
        out.append({
            "id": q, "iata": IATA_FIX.get(c, c), "name_ja": name_ja, "name_en": e.get("labels", {}).get("en", {}).get("value", ""),
            "country": country_of(own.get(q)), "pref": prefs.get(c, ""), "city": city, "lat": lat, "lon": lon,
            "pax": str(n), "pax_year": str(y or ""), "pax_rank": str(pax_rank[c]) if c in pax_rank and pax_rank[c] <= 150 else "",
            "pax_source": src, "intl_dest": str(intl.get(c, "")) if intl.get(c) else "",
            "dest_rank": str(dest_rank[c]) if c in dest_rank and dest_rank[c] <= 150 else "",
            "reasons": ",".join(reasons), "enwiki": cands[c]["en"], "jawiki": jt,
            "regions": str(regions.get(c) or ""), "region_rank": str(region_rank[c]) if c in region_rank and region_rank[c] <= 150 else "",
        })
        if not name_ja:
            print(f"[warn] {c} {cands[c]['en']}: 日本語名が無い（NAME_FIX に書く）")
        if not out[-1]["country"]:
            print(f"[warn] {c} {cands[c]['en']}: 国が決まらない")
    # 選び方を比べるための全候補の表（国外の行き先の国、旅客数はどの年でも）
    allp = {}
    for c, v in cands.items():
        n, y = any_pax[c]
        allp[c] = {"q": v["q"], "en": v["en"], "home": country_of(own.get(v["q"])), "pax": n, "pax_year": y,
                   "intl_cc": intl_cc.get(c, [])}
    (CACHE / "candidates.json").write_text(json.dumps(allp, ensure_ascii=False))
    out.sort(key=lambda r: (r["country"], r["iata"]))
    data.write_tsv(TSV, out, COLUMNS, COMMENT)
    print(f"{len(out)}空港 → {TSV}（利用者 {sum('利用者' in r['reasons'] for r in out)}、"
          f"ハブ {sum('ハブ' in r['reasons'] for r in out)}、玄関口 {sum('玄関口' in r['reasons'] for r in out)}）")


if __name__ == "__main__":
    main()
