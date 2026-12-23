"""世界の主要空港デッキを作る。

    .venv/bin/python decks/world_airports/build.py            # 足りない地図だけ描いて .apkg を作る
    .venv/bin/python decks/world_airports/build.py --maps     # 地図をすべて描き直す
    .venv/bin/python decks/world_airports/build.py --only HND,NRT   # 一部の空港だけ（見た目の確認用。IATA コード）

生データ: airports.tsv（空港。sync.py が作る）、../countries/countries.tsv（国名・地域）、templates/（カードの HTML）。
"""
import argparse
import html
import sys
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data, deck, divisions, flags, maps  # noqa: E402

MEDIA = DECK_DIR / "media"
REASON_ORDER = ["利用者", "ハブ", "首位"]
# 選んだ理由。スライドの札と、Anki のタグ「選出::…」になる。当てはまるものはすべて付ける
REASON_LABEL = {"利用者": "利用者TOP100", "ハブ": "ハブ空港", "首位": "自国首位"}
# 地図の横幅（度）。ほかの空港や大陸・国の中での位置が分かるよう、まわりにデッキの空港が NEIGHBORS 個以上
# 映るまで、VIEW_LADDER の順に引く（2026-12-23 に利用者の求めで、一律 8 度から変えた）。
# 同じ都市の空港どうしのように近すぎて印が重なるものは、隅の拡大図に描く（maps.render_city の closeup）
VIEW_LADDER = (14.0, 18.0, 24.0, 30.0, 40.0)
NEIGHBORS = 4
JP_VIEW_DEG = 10.0     # 日本の空港（日本の空港はデッキに少ないので、本州の中の位置が分かる広さに決め打ち）
TINY_VIEW_DEG = 22.0   # 陸がほとんど見えない島国は、これより寄せない（寄せると排他的経済水域しか映らない）
# 所在地の答えに使う短い名前（世界の国デッキの正式な名前が長いもの）
SHORT = {"hk": "香港", "mo": "マカオ"}


def people(n):
    """人数を「約1億630万人」「約4,320万人」の形にする。"""
    n = int(n)
    if n >= 100_000_000:
        oku, man = divmod(round(n / 10_000), 10_000)
        return f"約{oku}億{man:,}万人" if man else f"約{oku}億人"
    if n >= 100_000:
        return f"約{round(n / 10_000):,}万人"
    if n >= 10_000:
        return f"約{n / 10_000:.1f}万人"
    return f"{n:,}人"


def view_width(lon, lat, pts):
    """まわりにデッキの空港が NEIGHBORS 個以上映る、いちばん狭い横幅（度）。"""
    for w in VIEW_LADDER:
        n = sum(1 for x, y in pts if (x, y) != (lon, lat)
                and abs((x - lon + 540) % 360 - 180) < w * 0.45 and abs(y - lat) < w * 0.36)
        if n >= NEIGHBORS:
            return w
    return VIEW_LADDER[-1]


def origin_html(text):
    """origins.tsv の「種類|名前|説明 || …」を、裏面の「名前の由来」の欄にする（2つ以上なら箇条書き）。"""
    items = []
    for it in text.split("||"):
        kind, name, note = [x.strip() for x in it.split("|")]
        note = html.escape(note)
        if note and not note.startswith("（"):
            note = f"（{note}）"
        items.append(f'<span class="s-small">{kind}:</span>{html.escape(name)}<span class="s-small">{note}</span>')
    if len(items) == 1:
        return items[0]
    return '<ul class="flag-list">' + "".join(f'<li><span class="flag-item">{t}</span></li>' for t in items) + "</ul>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true", help="地図をすべて描き直す")
    ap.add_argument("--only", default="", help="この IATA コードの空港だけ作る（カンマ区切り）")
    args = ap.parse_args()
    only = {c.strip().upper() for c in args.only.split(",") if c.strip()}

    config = deck.load_config(DECK_DIR)
    if only:
        config["output"] = "sample-" + config["output"]
    MEDIA.mkdir(exist_ok=True)
    rows = data.read_tsv(DECK_DIR / "airports.tsv")
    origins = {r["iata"]: r["origins"] for r in data.read_tsv(DECK_DIR / "origins.tsv")}
    countries = {r["code"]: r for r in data.read_tsv(ROOT / "decks" / "countries" / "countries.tsv")}
    names_ja = {c: r["name_ja"] for c, r in countries.items()}
    names_ja.update(SHORT)
    # 答えの地図に描く、まわりの空港（デッキに入る全空港）
    others = [(r["name_ja"], float(r["lon"]), float(r["lat"])) for r in rows if r["lat"] and r["lon"]]
    notes = []
    for r in rows:
        c = r["iata"]
        if only and c not in only:
            continue
        if not (r["lat"] and r["lon"] and r["name_ja"]):
            print(f"[skip] {c} {r['name_en']}: 座標か日本語名が無い")
            continue
        code = r["country"]
        lon, lat = float(r["lon"]), float(r["lat"])
        is_jp = code == "jp" and r["pref"]
        country_name = names_ja.get(code, "")
        # アメリカ・中国・イギリスの空港は州・省・4つの国まで答える（2026-12-23 に利用者の求めで足した。座標から決める）。
        # 香港・マカオは中国の特別行政区として答える（行き先の数え方では、これまでどおり中国と分ける）
        st = divisions.at(lon, lat, code)
        location = r["pref"] if is_jp else st or country_name
        if not location:
            print(f"[skip] {c} {r['name_ja']}: 所在地が無い")
            continue

        quiz, answer = f"airport_{c}_quiz.webp", f"airport_{c}_map.webp"
        if args.maps or not all((MEDIA / f).exists() for f in (quiz, answer)):
            w = JP_VIEW_DEG if is_jp else view_width(lon, lat, [(x, y) for _, x, y in others])
            if not is_jp and maps._tiny_island(code):
                w = max(w, TINY_VIEW_DEG)
            kw = dict(pref=r["pref"] if is_jp else None, state=st or None, city_name=r["name_ja"], plane=True,
                      view_deg=w, closeup=True)
            maps.render_city(lon, lat, code, names_ja, MEDIA / quiz, names=False,
                             dots=[(x, y) for _, x, y in others], **kw)
            maps.render_city(lon, lat, code, names_ja, MEDIA / answer, names=True, others=others, **kw)
        files = [MEDIA / quiz, MEDIA / answer]

        # 区分まで答えるものは、かっこの中に国（香港なら中国）を出す
        fcode = divisions.country_of(code) if st else code
        icon = flags.icon(MEDIA, fcode, "airport_flag_")
        if icon:
            files.append(MEDIA / icon)
        flagged = flags.listing([flags.item(names_ja.get(fcode, ""), icon)])
        if is_jp or st:
            flagged = f'{html.escape(r["pref"]) if is_jp else divisions.with_common(st)}<span class="s-small">（{flagged}）</span>'

        reasons = [x for x in REASON_ORDER if x in r["reasons"].split(",")]
        pax = ""
        if r["pax"]:
            rank = f'。世界{r["pax_rank"]}位' if r["pax_rank"] else ""
            src = "国際空港評議会の順位" if r["pax_source"] == "ACI" else "英語版ウィキペディアの記事"
            pax = f'{people(r["pax"])}<span class="s-small">（{r["pax_year"]}年{rank}。{src}）</span>'
        dest = ""
        if r["intl_dest"]:
            # 行き先のある地域（国連の地理区分。22区分）の数と、行き先の空港の数
            rank = f'。地域の数で{r["region_rank"]}位' if r["region_rank"] else ""
            dest = (f'{r["regions"]}地域・{r["intl_dest"]}空港'
                    f'<span class="s-small">（定期便。地域は国連の22区分{rank}）</span>')
        fields = {
            "ID": r["id"],
            "Name": r["name_ja"],
            "NameEn": r["name_en"],
            "IATA": c,
            "Location": location,
            "LocationFlags": flagged,
            "City": html.escape(r["city"]),
            "Reasons": "".join(f'<span class="tag">{REASON_LABEL[x]}</span>' for x in reasons),
            "Passengers": pax,
            "Destinations": dest,
            "MapQuiz": deck.img(quiz),
            "MapAnswer": deck.img(answer),
            "Source": "地図: Natural Earth（陰影は Mapzen Terrain Tiles。日本の都道府県の境は国土数値情報。アメリカの州・中国の省など・イギリスの4つの国は座標から機械的に決めた）　"
                      "名前・座標: Wikidata、ウィキペディア日本語版　旅客数・就航地: ウィキペディア英語版（上位の旅客数は国際空港評議会の順位）",
            "IsJapan": "1" if is_jp else "",
            "IsDivision": "1" if st else "",
            "Region": countries.get(code, {}).get("region", ""),
            "NameOrigin": origin_html(origins[c]) if origins.get(c) else "",
        }
        tags = [f"選出::{REASON_LABEL[x]}" for x in reasons] + [country_name.replace(" ", "_")]
        notes.append({"id": r["id"], "fields": fields, "tags": tags, "media": files})
    deck.build(config, notes)


if __name__ == "__main__":
    main()
