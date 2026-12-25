"""市区町村デッキ（もとの「日本の市町村」デッキ）を作る。

全国の市町村と東京23区、政令指定都市の区（行政区。「札幌市中央区」のように市の名前から書く）。
区の問いの地図は、その市を映した図に区の境を薄く描いたもの。区は「市区町村名→都道府県」の問いを作らない
（名前に市が入っていて問いにならないため。AskPref の欄を空にする）。

    .venv/bin/python decks/municipalities/build.py             # 足りない地図だけ描いて .apkg を作る
    .venv/bin/python decks/municipalities/build.py --maps      # 地図をすべて描き直す（30分ほどかかる）
    .venv/bin/python decks/municipalities/build.py --terrain   # 地形の地図（問いの面）だけを描き直す
    .venv/bin/python decks/municipalities/build.py --only 112232,131041   # 一部の市町村だけ（見た目の確認用）

生データ: municipalities.tsv、templates/（カードの HTML）。公的な表から取れる欄は sync.py が埋める。
市章は municipalities.tsv の emblem 列（Wikimedia Commons のファイル名）から取り、credits.tsv に出どころを残す
（初回は1,741枚を1秒おきに取るので30分ほどかかる。2回目からは足りないものだけ）。
地図は都道府県ごとに並行して描く。問いの面の都道府県の図は地形の地図（ankigen/jpterrain.py）、
裏面の拡大図は白地図（ankigen/jpmaps.py）。
"""
import argparse
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import commons, data, deck, jpmaps, jpterrain  # noqa: E402

# 地方（タグ「地方::関東」など。都道府県コードの範囲で決める）
REGIONS = [(1, "北海道"), (7, "東北"), (14, "関東"), (23, "中部"), (30, "近畿"), (35, "中国"), (39, "四国"), (47, "九州・沖縄")]
SOURCE = ("名前・読み: 総務省「全国地方公共団体コード」　人口: 総務省「住民基本台帳に基づく人口」　"
          "面積: 国土地理院「全国都道府県市区町村別面積調」　"
          "地図: 「国土数値情報（行政区域データ）」（国土交通省）をスマートニュース メディア研究所が加工したもの（浜松市の区は国土数値情報 2024年）、"
          "「国土数値情報（鉄道データ・空港データ）」（国土交通省）、標高は Mapzen Terrain Tiles、"
          "川・湖・港の乗り場は © OpenStreetMap contributors（ODbL）、港の位置は日本語版ウィキペディア「日本の港湾一覧」を使って作成")


EMBLEM_WIDTH = 250  # Commons が用意している標準の幅。カードでは小さく出す
EMBLEM_NAMES = {"市": "市章", "町": "町章", "村": "村章", "特別区": "区章", "行政区": "区章"}


def region(code):
    return next(name for last, name in REGIONS if int(code[:2]) <= last)


def people(n):
    if n >= 100_000:
        return f"約{round(n / 10_000):,}万人"
    if n >= 10_000:
        return f"約{n / 10_000:.1f}万人"
    return f"{n:,}人"


def ymd(date):
    """2026-01-01 → 2026年1月1日。年だけ・年月だけでもよい。"""
    return "".join(f"{int(n)}{unit}" for n, unit in zip(date.split("-"), "年月日"))


def ranks(rows, key):
    """{コード: (全国での順位, 都道府県の中での順位)}。大きい順。"""
    national = {r["code"]: i for i, r in enumerate(sorted(rows, key=lambda r: -float(r[key])), 1)}
    local, seen = {}, Counter()
    for r in sorted(rows, key=lambda r: -float(r[key])):
        seen[r["pref"]] += 1
        local[r["code"]] = seen[r["pref"]]
    return {c: (national[c], local[c]) for c in national}


def draw(job):
    """1つの都道府県の地図を描く（別のプロセスで動く）。job は (都道府県, [(コード5桁, 都道府県の図, 拡大図)])。"""
    pref, items = job
    t, p = jpterrain.Prefecture(pref), jpmaps.Prefecture(pref)
    for code, wide, zoom in items:
        if wide:
            t.save(code, wide)
        if zoom:
            p.save_zoom(code, zoom)
    t.close()
    p.close()
    return pref, len(items)


def bullets(text):
    items = [t.strip() for t in text.split("<br>") if t.strip()]
    return "<ul>" + "".join(f"<li>{t}</li>" for t in items) + "</ul>" if items else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true", help="地図をすべて描き直す")
    ap.add_argument("--terrain", action="store_true", help="地形の地図（問いの面）だけを描き直す")
    ap.add_argument("--only", default="", help="この団体コードだけ作る（カンマ区切り）")
    args = ap.parse_args()
    only = {c.strip() for c in args.only.split(",") if c.strip()}

    config = deck.load_config(DECK_DIR)
    if only:
        config["output"] = "sample-" + config["output"]
    rows = [r for r in data.read_tsv(DECK_DIR / "municipalities.tsv") if r.get("skip") != "1"]
    media_dir = DECK_DIR / "media"
    media_dir.mkdir(exist_ok=True)
    known = set(jpmaps.shapes().index) | set(jpmaps.wards().index)
    ward_city = jpmaps.wards().city.to_dict()     # 区のコード5桁 → 市のコード5桁
    by_code = {r["code"][:5]: r for r in rows}

    # 地図（無いものだけ。都道府県ごとにまとめて、並行して描く）
    jobs = defaultdict(list)
    for r in rows:
        if only and r["code"] not in only:
            continue
        code = r["code"][:5]
        if code not in known:
            print(f"[warn] {r['code']} {r['name']}: 境界データに無いので地図なし")
            continue
        wide, zoom = media_dir / f"muni_{r['code']}_terrain.webp", media_dir / f"muni_{r['code']}_zoom.png"
        if args.maps or args.terrain or not wide.exists() or not zoom.exists():
            jobs[r["pref"]].append((code, wide if args.maps or args.terrain or not wide.exists() else None,
                                    zoom if args.maps or not zoom.exists() else None))
    if jobs:
        print(f"地図を描く: {sum(len(v) for v in jobs.values())} 件")
        with ProcessPoolExecutor() as pool:
            for pref, n in pool.map(draw, sorted(jobs.items(), key=lambda kv: -len(kv[1]))):
                print(f"  {pref} {n} 件")

    # 市章（無いものだけ取る。先にまとめて Commons に問い合わせておく）
    media = commons.Media(DECK_DIR)
    wanted = [(f"muni_{r['code']}_emblem", r["emblem"]) for r in rows
              if r.get("emblem") and (not only or r["code"] in only)]
    media.prefetch(wanted, EMBLEM_WIDTH)
    emblems = {}
    try:
        for i, (stem, title) in enumerate(wanted, 1):
            emblems[stem] = media.ensure(stem, title, EMBLEM_WIDTH)
            if media.known and i % 100 == 0:
                print(f"  市章 {i}/{len(wanted)}", flush=True)
    finally:
        media.save()

    # 順位と隣の市町村は、--only で一部だけ作るときも、全部の市町村の中で数える
    # 区は市町村と別に、同じ市の区の中で数える
    munis = [r for r in rows if r["kind"] != "行政区"]
    wards = [dict(r, pref=ward_city[r["code"][:5]]) for r in rows if r["kind"] == "行政区"]   # pref の代わりに市で数える
    pop_rank = ranks([r for r in munis if r["population"]], "population")
    area_rank = ranks([r for r in munis if r["area"]], "area")
    ward_pop = {c: v[1] for c, v in ranks([r for r in wards if r["population"]], "population").items()}
    ward_area = {c: v[1] for c, v in ranks([r for r in wards if r["area"]], "area").items()}
    in_pref = Counter(r["pref"] for r in munis)
    in_city = Counter(r["pref"] for r in wards)
    # 同じ名前（表記）と同じ読み（2026-12-25 に利用者の指示）。政令指定都市の区は市の名前を除いた区の名前で比べる
    # （横浜市西区と名古屋市西区、札幌市中央区と東京都中央区は同じ名前。同じ市の区どうしは比べない）
    def own_name(r):
        """(名前, 読み, 区なら市のコード)。区は市の名前と読みを頭から除く。"""
        if r["kind"] != "行政区":
            return r["name"], r["kana"], None
        c = by_code[ward_city[r["code"][:5]]]
        if not (r["name"].startswith(c["name"]) and r["kana"].startswith(c["kana"])):
            print(f"[warn] {r['code']} {r['name']}: 市の名前・読みで始まらない")
            return r["name"], r["kana"], c["code"]
        return r["name"][len(c["name"]):], r["kana"][len(c["kana"]):], c["code"]
    own = {r["code"]: own_name(r) for r in rows}
    same, same_kana, same_quiz = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in rows:
        same[own[r["code"]][0]].append(r)
        same_kana[own[r["code"]][1]].append(r)
        same_quiz[r["name"]].append(r)     # 問いの面（市区町村名→都道府県）の「同じ名前がある」は、書いたとおりの名前で

    def others_of(group, r):
        city = own[r["code"]][2]
        return [x for x in group if x["code"] != r["code"] and not (city and own[x["code"]][2] == city)]
    neighbors, ward_neighbors = jpmaps.neighbors(), jpmaps.neighbors(with_wards=True)
    order = {r["code"][:5]: i for i, r in enumerate(rows)}

    notes = []
    for r in rows:
        if only and r["code"] not in only:
            continue
        code, pref = r["code"], r["pref"]
        wide, zoom = media_dir / f"muni_{code}_terrain.webp", media_dir / f"muni_{code}_zoom.png"
        has_maps = wide.exists() and zoom.exists()
        is_ward = r["kind"] == "行政区"
        if is_ward:
            city = ward_city[code[:5]]
            rank_html = lambda k: f'<span class="rank">{by_code[city]["name"]}の{in_city[city]}区中 {k}位</span>'  # noqa: E731
            pop_html = rank_html(ward_pop[code]) if r["population"] else ""
            area_html = rank_html(ward_area[code]) if r["area"] else ""
        else:
            local = f"{pref}の{in_pref[pref]}市町村中"
            whole = f"全国{len(munis):,}市町村中"
            if r["population"]:
                nat, loc = pop_rank[code]
                pop_html = f'<span class="rank">{whole} {nat:,}位</span><span class="rank">{local} {loc}位</span>'
            if r["area"]:
                nat, loc = area_rank[code]
                area_html = f'<span class="rank">{whole} {nat:,}位</span><span class="rank">{local} {loc}位</span>'

        population = area = density = ""
        if r["population"]:
            n = int(r["population"])
            population = (f'<span class="num">{people(n)}</span>{pop_html}'
                          f'<div class="s-small">{n:,}人（{ymd(r["population_date"])}。住民基本台帳）</div>')
        if r["area"]:
            note = "。境界が決まっていない所があるため参考値" if r.get("area_note") else ""
            area = (f'<span class="num">{float(r["area"]):,.2f} km²</span>{area_html}'
                    f'<div class="s-small">{ymd(r["area_date"])}{note}</div>')
        if r["population"] and r["area"]:
            d = int(r["population"]) / float(r["area"])
            density = f'{d:,.0f}人/km²' if d >= 10 else f'{d:.1f}人/km²'

        near = sorted((c for c in (ward_neighbors if is_ward else neighbors).get(code[:5], []) if c in by_code),
                      key=lambda c: order[c])
        inside = [by_code[c]["name"] for c in near if by_code[c]["pref"] == pref]
        outside = defaultdict(list)
        for c in near:
            if by_code[c]["pref"] != pref:
                outside[by_code[c]["pref"]].append(by_code[c]["name"])
        # 隣の市町村は箇条書き（ほかの都道府県のものは、名前の後ろに県名）
        near_items = inside + [f'{n}<span class="m-other"><span class="m-pref">（{p}）</span></span>'
                               for p, names in outside.items() for n in names]
        if len(near_items) > 1:
            near_html = '<ul class="flag-list m-near">' + "".join(f"<li>{t}</li>" for t in near_items) + "</ul>"
        else:
            near_html = "".join(near_items)
        others = others_of(same[own[code][0]], r)
        others_kana = [x for x in others_of(same_kana[own[code][1]], r) if own[x["code"]][0] != own[code][0]]
        badges = "".join(f'<span class="tag">{t}</span>' for t, on in (
            ("政令指定都市", r["designated"]), ("都道府県庁の所在地", r["capital"])) if on)

        emblem = emblems.get(f"muni_{code}_emblem")
        emblem_name = r.get("emblem_label") or EMBLEM_NAMES[r["kind"]]   # 区は「区のロゴ」などもある
        emblem_row = r
        if is_ward and not emblem:
            # 章の無い区は、代わりに市の市章を出す（2026-12-22 に利用者の指示）
            emblem_row = by_code[city]
            emblem = emblems.get(f"muni_{emblem_row['code']}_emblem")
            emblem_name = f"{emblem_row['name']}の市章"
        if not emblem and not is_ward:
            print(f"[warn] {code} {r['name']}: {emblem_name}なし")

        tags = [f"都道府県::{pref}", f"地方::{region(code)}", f"種別::{r['kind']}"]
        tags += ["政令指定都市"] if r["designated"] else []
        tags += ["都道府県庁の所在地"] if r["capital"] else []
        tags += ["難読"] if r["hard"] == "1" else []
        tags += [f"政令指定都市の区::{by_code[city]['name']}"] if is_ward else []
        short = pref if pref == "北海道" else pref[:-1]   # デッキの名前は「東京」「大阪」（都・府・県を付けない）
        # 「市区町村::地図::関東::東京」。北海道は地方と同じ名前なので1段で、その下を6つの連携地域に分ける
        # （「地図::北海道::道央」。2026-12-22 に利用者と決めた。札幌市とその区は道央）
        under = f"北海道::{jpmaps.hokkaido_area(r['subpref'])}" if pref == "北海道" else f"{region(code)}::{short}"
        tags += [f"北海道の地域::{jpmaps.hokkaido_area(r['subpref'])}"] if pref == "北海道" else []
        notes.append({
            "subdeck": {"地図→名前": under},
            "id": code,
            "fields": {
                "Code": code,
                "Name": r["name"],
                "Kana": r["kana"],
                "Pref": pref,
                "District": "・".join(x for x in (r["subpref"], r["county"]) if x),
                "Kind": r["kind"],
                "Badges": badges,
                "MapWide": deck.img(wide.name) if has_maps else "",
                "MapZoom": deck.img(zoom.name) if has_maps else "",
                "Population": population,
                "Area": area,
                "Density": density,
                "Neighbors": near_html,
                "SameName": deck.listing("、".join(f'{x["pref"]}{x["name"]}（{x["kana"]}）' for x in others)),
                "SameKana": deck.listing("、".join(f'{x["pref"]}{x["name"]}（{x["kana"]}）' for x in others_kana)),
                "SameNameQuiz": "1" if len(same_quiz[r["name"]]) > 1 else "",
                "Hard": "1" if r["hard"] == "1" else "",
                "Points": bullets(r.get("points", "")),
                "Source": SOURCE,
                "Emblem": deck.img(emblem, media.dir / emblem) if emblem else "",
                "EmblemName": emblem_name,
                "EmblemDate": f'{ymd(emblem_row["emblem_date"])}制定' if emblem and emblem_row.get("emblem_date") else "",
                "EmblemCredit": media.credit_line(emblem) if emblem else "",
                "AskPref": "" if is_ward else "1",
            },
            "media": ([wide, zoom] if has_maps else []) + ([media.dir / emblem] if emblem else []),
            "tags": tags,
            "warn": "" if has_maps else "地図なし",
        })
    deck.build(config, notes)


if __name__ == "__main__":
    main()
