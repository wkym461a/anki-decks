"""国デッキを作る。

    .venv/bin/python decks/countries/build.py            # 足りない画像だけ用意して .apkg を作る
    .venv/bin/python decks/countries/build.py --maps     # 地図をすべて描き直す
    .venv/bin/python decks/countries/build.py --only jp,nr,fr   # 一部の国だけ（見た目の確認用）

生データ: countries.tsv、templates/（カードの HTML）。scope が territory の行は国のカードにしない。
海外領土などのカードは territories.tsv から作る（territories.py。--only には海外領土のコードも書ける）。
国旗は countries.tsv の flag 列（Wikimedia Commons のファイル名）から取り、credits.tsv に出どころを残す。
"""
import argparse
import sys
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import commons, data, deck, maps  # noqa: E402
import territories  # noqa: E402

FLAG_WIDTH = 500


def population_text(value, year, rank, total):
    """人口を「1億2,337万人 ＋ 順位」の形にする。順位は、デッキに入る国・地域の中での順位。"""
    n = int(value)
    if n >= 100_000_000:
        oku, man = divmod(round(n / 10_000), 10_000)
        text = f"約{oku}億{man:,}万人" if man else f"約{oku}億人"
    elif n >= 100_000:
        text = f"約{round(n / 10_000):,}万人"
    elif n >= 10_000:
        text = f"約{n / 10_000:.1f}万人"
    else:
        text = f"{n:,}人"
    when = f"（{year}年）" if year else ""
    return (f'<span class="num">{text}</span><span class="rank">{total}か国・地域中 {rank}位</span>'
            f'<span class="s-small" style="white-space:nowrap"> {when}</span>')


def bullets(text):
    """<br> 区切りの文を箇条書きにする。"""
    items = [t.strip() for t in text.split("<br>") if t.strip()]
    return "<ul>" + "".join(f"<li>{t}</li>" for t in items) + "</ul>" if items else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true", help="地図をすべて描き直す")
    ap.add_argument("--only", default="", help="この国コードだけ作る（カンマ区切り）")
    args = ap.parse_args()
    only = {c.strip().lower() for c in args.only.split(",") if c.strip()}

    config = deck.load_config(DECK_DIR)
    if only:
        config["output"] = "sample-" + config["output"]
    rows = data.read_tsv(DECK_DIR / "countries.tsv")
    names_ja = {r["code"]: r["name_ja"] for r in rows}
    media = commons.Media(DECK_DIR)
    notes = []
    # 人口の順位は、--only で一部だけ作るときも、デッキに入る全部の国・地域の中で数える
    ranked = sorted((r for r in rows if r["scope"] != "territory" and r.get("population")),
                    key=lambda r: -int(r["population"]))
    pop_rank = {r["code"]: i for i, r in enumerate(ranked, 1)}

    for r in rows:
        code = r["code"]
        if r["scope"] == "territory" or (only and code not in only):
            continue
        flag = media.ensure(f"country_{code}_flag", r["flag"], FLAG_WIDTH) if r["flag"] else None
        if not flag:
            print(f"[skip] {code}: 国旗なし")
            continue
        wide, zoom, quiz = (f"country_{code}_{kind}.webp" for kind in ("wide", "zoom", "quiz"))
        if args.maps or not all((media.dir / f).exists() for f in (wide, zoom, quiz)):
            capital = None
            if r["capital_ja"] and r.get("capital_lat") and r.get("capital_lon"):
                capital = (r["capital_ja"], float(r["capital_lon"]), float(r["capital_lat"]))
            ok = maps.render_country_wide(code, names_ja, media.dir / wide) \
                and maps.render_country_wide(code, names_ja, media.dir / quiz, names=False) \
                and maps.render_country_zoom(code, media.dir / zoom, capital, names_ja)
            if not ok:
                print(f"[warn] {code}: 国境データに無いので地図なし")
        has_maps = all((media.dir / f).exists() for f in (wide, zoom, quiz))
        files = [media.dir / flag] + ([media.dir / f for f in (wide, zoom, quiz)] if has_maps else [])
        notes.append({
            "id": code,
            "fields": {
                "Code": code,
                "Name": r["name_ja"],
                "NameEn": r["name_en"],
                "Capital": r["capital_ja"],
                "Region": r["region"],
                "Currency": r["currency"],
                "Languages": deck.listing(r["languages"]),
                "Flag": deck.img(flag, media.dir / flag),
                "MapWide": deck.img(wide) if has_maps else "",
                "MapZoom": deck.img(zoom) if has_maps else "",
                "Note": r["note"],
                "FlagCredit": media.credit_line(flag),
                "Source": "地図: Natural Earth（陰影は Mapzen Terrain Tiles）　基本情報: ウィキペディア日本語版、世界銀行、Wikidata",
                "NativeName": deck.listing(r.get("name_native", "")),
                "LargestCity": r.get("largest_city", ""),
                "Population": population_text(r["population"], r.get("population_year", ""),
                                              pop_rank[code], len(ranked)) if r.get("population") else "",
                "Features": bullets(r.get("features", "")),
                "MapQuiz": deck.img(quiz) if has_maps else "",
            },
            "media": files,
            "tags": [r["region"].replace(" ", "_")] if r["region"] else [],
            "warn": "" if has_maps else "地図なし",
        })

    # 海外領土など（territories.tsv。型は territories.toml。2027-01-01 に足した）
    t_config = deck.load_config(DECK_DIR, "territories.toml")
    t_notes = territories.notes(DECK_DIR, media, rows, redraw=args.maps, only=only)
    deck.build(config, notes, extra=[(t_config, t_notes)])


if __name__ == "__main__":
    main()
