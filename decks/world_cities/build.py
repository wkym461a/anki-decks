"""世界の主要都市デッキを作る。

    .venv/bin/python decks/world_cities/build.py            # 足りない地図だけ描いて .apkg を作る
    .venv/bin/python decks/world_cities/build.py --maps     # 地図をすべて描き直す
    .venv/bin/python decks/world_cities/build.py --only Q90,Q1490   # 一部の都市だけ（見た目の確認用）

生データ: cities.tsv（都市。sync.py が作る）、heritage_names.tsv（世界遺産の日本語名）、heritage_parts_ja.tsv（構成資産の日本語名）、
../countries/countries.tsv（国名・地域）、templates/（カードの HTML）。
"""
import argparse
import html
import json
import sys
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import commons, data, deck, divisions, flags, maps  # noqa: E402

MEDIA = DECK_DIR / "media"
REASON_ORDER = ["人口", "観光", "首都", "古都", "世界遺産", "知名度"]
# 選んだ理由（選び方のどれに当てはまったか）。スライドの札と、Anki のタグ「選出::…」になる。当てはまるものはすべて付ける
REASON_LABEL = {"人口": "人口TOP100", "観光": "観光地", "首都": "首都", "古都": "古都", "世界遺産": "世界遺産関連", "知名度": "Wiki言語数120以上"}


def people(n):
    """人数を「約1,396万人」の形にする。"""
    n = int(float(n))
    if n >= 100_000_000:
        oku, man = divmod(round(n / 10_000), 10_000)
        return f"約{oku}億{man:,}万人" if man else f"約{oku}億人"
    if n >= 100_000:
        return f"約{round(n / 10_000):,}万人"
    if n >= 10_000:
        return f"約{n / 10_000:.1f}万人"
    return f"{n:,}人"


# 地図の横幅（度）。大陸・国の中での位置が分かるよう、まわりにデッキの都市が NEIGHBORS 個以上映るまで、
# VIEW_LADDER の順に引く（2026-12-23 に利用者の求めで、一律 22 度から変えた。世界の主要空港デッキと同じ決め方）。
# 近すぎて点が重なる都市は、隅の拡大図に描く（maps.render_city の closeup）
VIEW_LADDER = (14.0, 18.0, 24.0, 30.0, 40.0)
NEIGHBORS = 6
JP_VIEW_DEG = 10.0     # 日本の都市（都道府県が答えなので、地方の中の位置が分かる広さに決め打ち）
TINY_VIEW_DEG = 22.0   # 陸がほとんど見えない島国は、これより寄せない（寄せると排他的経済水域しか映らない）


def view_width(lon, lat, pts):
    """まわりにデッキの都市が NEIGHBORS 個以上映る、いちばん狭い横幅（度）。"""
    for w in VIEW_LADDER:
        n = sum(1 for x, y in pts if (x, y) != (lon, lat)
                and abs((x - lon + 540) % 360 - 180) < w * 0.45 and abs(y - lat) < w * 0.36)
        if n >= NEIGHBORS:
            return w
    return VIEW_LADDER[-1]


PHOTO_WIDTH = 500   # 写真の幅（Commons の標準の幅。スマホの裏面で粗く見えない大きさ）


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true", help="地図をすべて描き直す")
    ap.add_argument("--only", default="", help="この Q番号の都市だけ作る（カンマ区切り）")
    args = ap.parse_args()
    only = {c.strip() for c in args.only.split(",") if c.strip()}

    config = deck.load_config(DECK_DIR)
    if only:
        config["output"] = "sample-" + config["output"]
    MEDIA.mkdir(exist_ok=True)
    rows = data.read_tsv(DECK_DIR / "cities.tsv")
    countries = {r["code"]: r for r in data.read_tsv(ROOT / "decks" / "countries" / "countries.tsv")}
    names_ja = {c: r["name_ja"] for c, r in countries.items()}
    hnames = {r["id"]: (r["name"], r["name_en"]) for r in data.read_tsv(DECK_DIR / "heritage_names.tsv")}
    # 構成資産の日本語名（2026-12-29 に利用者の指示）。無いものは元の名前だけ出し、知らせる
    parts_ja = {(r["site_id"], r["name"]): r["ja"] for r in data.read_tsv(DECK_DIR / "heritage_parts_ja.tsv")}
    # 都市の風景写真（photos.py が選ぶ。fix 列が手で決めたもの）。2026-12-29 に利用者の指示
    media = commons.Media(DECK_DIR)
    photos = {}
    for p in data.read_tsv(DECK_DIR / "photos.tsv"):
        title = p["fix"] or p.get("street") or p["auto"]
        if title and title != "-" and (not only or p["id"] in only):
            photos[p["id"]] = title
    media.prefetch([(f"city_{q}_photo", t) for q, t in photos.items()], PHOTO_WIDTH)
    # 答えの地図に描く、まわりの都市（デッキに入る全都市）
    others = [(r["name_ja"], float(r["lon"]), float(r["lat"])) for r in rows if r["lat"] and r["lon"]]
    # 同じ日本語名の都市（コルドバ、クエンカなど）。所在地の問いに「すべて答える」と添え、裏面にほかの所在地を出す
    # アメリカ・中国・イギリスの都市は州・省・4つの国まで答える（2026-12-23 に利用者の求めで足した）。区分は座標から決める。
    # ワシントンD.C. やプエルトリコ、香港の都市は、州と同じく、その行政区分の正式名称（コロンビア特別区など）を答える
    state = {r["id"]: divisions.at(float(r["lon"]), float(r["lat"]), r["country"])
             for r in rows if divisions.country_of(r["country"]) and r["lat"] and r["lon"]}
    same = {}
    for r in rows:
        same.setdefault(r["name_ja"], []).append(r)
    notes = []
    for r in rows:
        q = r["id"]
        if only and q not in only:
            continue
        if not (r["lat"] and r["lon"] and r["name_ja"]):
            print(f"[skip] {q} {r['name_en']}: 座標か日本語名が無い")
            continue
        code = r["country"]
        lon, lat = float(r["lon"]), float(r["lat"])
        is_jp = code == "jp" and r["pref"]
        st = state.get(q, "")
        country_name = names_ja.get(code, "") if code else ""
        location = r["pref"] if is_jp else st or country_name or r["location"]
        if not location:
            print(f"[skip] {q} {r['name_ja']}: 所在地が無い")
            continue

        quiz, answer = f"city_{q}_quiz.webp", f"city_{q}_map.webp"
        if args.maps or not all((MEDIA / f).exists() for f in (quiz, answer)):
            # 国が決まらない都市（エルサレム）は、どの国も塗らずに描く
            w = JP_VIEW_DEG if is_jp else view_width(lon, lat, [(x, y) for _, x, y in others])
            if not is_jp and code and maps._tiny_island(code):
                w = max(w, TINY_VIEW_DEG)
            kw = dict(pref=r["pref"] if is_jp else None, state=st or None, city_name=r["name_ja"], view_deg=w,
                      closeup=True)
            maps.render_city(lon, lat, code, names_ja, MEDIA / quiz, names=False, near_pool=others, **kw)
            maps.render_city(lon, lat, code, names_ja, MEDIA / answer, names=True, others=others, **kw)
        has_maps = all((MEDIA / f).exists() for f in (quiz, answer))
        files = [MEDIA / f for f in (quiz, answer)] if has_maps else []

        # 区分まで答えるものは、かっこの中に国（香港なら中国）を出す
        fcode = divisions.country_of(code) if st else code
        icon = flags.icon(MEDIA, fcode, "city_flag_") if fcode else None
        if icon:
            files.append(MEDIA / icon)
        fname = names_ja.get(fcode, "") if fcode else ""
        flagged = flags.listing([flags.item(fname, icon)]) if fname else html.escape(r["location"])
        if is_jp or st:
            flagged = f'{html.escape(r["pref"]) if is_jp else divisions.with_common(st)}<span class="s-small">（{flagged}）</span>'

        reasons = [x for x in REASON_ORDER if x in r["reasons"].split(",")]
        parts = json.loads(r["heritage_parts"]) if r.get("heritage_parts") else {}
        heritage = [(h,) + hnames[h] + (parts.get(h, []),) for h in r["heritage"].split(",") if h in hnames]
        def part(site, name):
            """構成資産の1行。日本語名のあとに、元の名前（ユネスコの公開データ）を小さく添える"""
            ja = parts_ja.get((site, name))
            if not ja:
                print(f"  構成資産の日本語名が無い（heritage_parts_ja.tsv に足す）: {site} {name}")
                return f'<li>{html.escape(name)}</li>'
            return f'<li>{html.escape(ja)}<span class="s-small">（{html.escape(name)}）</span></li>'

        metro = ""
        if r["metro_pop"] and "人口" in reasons:
            metro = (f'{people(r["metro_pop"])}<span class="s-small">（国連の推計、2025年。世界{r["metro_rank"]}位）</span>')
        pop = ""
        if r["population"]:
            year = f'、{r["population_year"]}年' if r["population_year"] else ""
            pop = f'{people(r["population"])}<span class="s-small">（市域{year}）</span>'
        fields = {
            "ID": q,
            "Name": r["name_ja"],
            "NameEn": r["name_en"],
            "Location": location,
            "LocationFlags": flagged,
            # 都市名と国名が同じ都市国家（シンガポールなど）と、都市名に「市」を付けただけの区分にある都市
            # （中国の直轄市の北京・上海など）は、所在地を問わない
            "AskLocation": "" if r["name_ja"] in (country_name, location.removesuffix("市")) else "1",
            "Reasons": "".join(f'<span class="tag">{REASON_LABEL[x]}</span>' for x in reasons),
            "Population": pop,
            "MetroPop": metro,
            "Visitors": f'Euromonitor の順位で世界{r["visitors_rank"]}位<span class="s-small">（2018年）</span>'
                        if r["visitors_rank"] else "",
            "Capital": html.escape(r["note"]),
            # 遺産の名前には読点が入るものがあるので、区切りには使わない記号で並べる
            # 1件でも箇条書きにする（登録名は長く、読点を含むものもある）
            # 日本語名のあとに、ユネスコの英語の登録名を小さく添える（2026-12-24 に利用者の指示）
            # 登録名ではなく構成資産の名前に都市名が出てくる遺産は、その構成資産の名前（ユネスコの公開データの英語・現地語）を
            # 一段下げて並べる（2026-12-24 に利用者の指示）
            "Heritage": ('<ul class="flag-list">' + "".join(
                f'<li>{html.escape(ja)}' + (f'<span class="s-small">（{html.escape(en)}）</span>' if en else "")
                + (('<ul class="heritage-parts">' + "".join(part(h, c) for c in ps) + "</ul>") if ps else "")
                + "</li>" for h, ja, en, ps in heritage)
                         + "</ul>") if heritage else "",
            "MapQuiz": deck.img(quiz) if has_maps else "",
            "MapAnswer": deck.img(answer) if has_maps else "",
            "Source": "地図: Natural Earth（陰影は Mapzen Terrain Tiles。日本の都道府県の境は国土数値情報。アメリカの州・中国の省など・イギリスの4つの国は座標から機械的に決めた）　"
                      "名前・人口・座標: Wikidata、ウィキペディア日本語版　都市圏人口: 国連の推計（Natural Earth 経由）",
            "IsJapan": "1" if is_jp else "",
            "IsDivision": "1" if st else "",
            "SameName": deck.listing("、".join(
                (o["pref"] if o["country"] == "jp" and o["pref"] else state.get(o["id"])
                 or names_ja.get(o["country"], o["location"]))
                for o in same[r["name_ja"]] if o is not r)),
            "Region": countries.get(code, {}).get("region", "") if code else "",
        }
        photo = media.ensure(f"city_{q}_photo", photos[q], PHOTO_WIDTH) if q in photos else None
        if photo:
            fields["Photo"] = deck.img(photo)
            fields["PhotoCredit"] = html.escape(media.credit_line(photo)) + "（Wikimedia Commons）"
            files.append(MEDIA / photo)
        tags = [f"選出::{REASON_LABEL[x]}" for x in reasons] + ([country_name.replace(" ", "_")] if country_name else [])
        notes.append({"id": q, "fields": fields, "tags": tags, "media": files,
                      "warn": "" if has_maps else "地図なし"})
    media.save()
    deck.build(config, notes)


if __name__ == "__main__":
    main()
