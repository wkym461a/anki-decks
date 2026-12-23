"""世界遺産デッキを作る。

    .venv/bin/python decks/world_heritage/build.py            # 足りない画像だけ用意して .apkg を作る
    .venv/bin/python decks/world_heritage/build.py --maps     # 地図をすべて描き直す

生データ: sites.tsv（遺産）、../countries/countries.tsv（国名）、templates/（カードの HTML）。
写真は sites.tsv の photo 列（Wikimedia Commons のファイル名）から取り、credits.tsv に出どころを残す。
"""
import argparse
import html
import re
import sys
import urllib.parse
import zlib
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(DECK_DIR))
from ankigen import commons, data, deck, divisions, flags, maps  # noqa: E402
import sync  # noqa: E402

PHOTO_WIDTH = 960
GALLERY_DIR = ROOT / "cache" / "unesco-gallery"


def bullets(text):
    """<br> 区切りの文を箇条書きにする。"""
    items = [t.strip() for t in text.split("<br>") if t.strip()]
    return "<ul>" + "".join(f"<li>{t}</li>" for t in items) + "</ul>" if items else ""


def components_html(note, rows, hit=None):
    """構成資産の一覧。rows は components.tsv のその遺産の行（並びは TSV の順）。

    hit に構成資産の名前を渡すと、一覧を開いた状態にして、その1件に印を付ける。"""
    if not rows and not note:
        return ""
    out = [f'<div class="s-comp-note">{html.escape(note)}</div>'] if note else []
    if not rows:
        return "".join(out)
    # 一覧は長いので折りたたんでおき、見出しを押すと開く
    out.append(f'<details class="s-comp-fold"{" open" if hit else ""}><summary>一覧を開く（{len(rows)}件）</summary>'
               '<div class="s-comp-body">')
    group, open_ = None, False
    for r in rows:
        if r["group"] != group or not open_:
            if open_:
                out.append("</ul>")
            group = r["group"]
            if group:
                out.append(f'<div class="s-comp-g">{html.escape(group)}</div>')
            out.append("<ul>")
            open_ = True
        place = f'<span class="c-place">{html.escape(r["place"])}</span>' if r["place"] else ""
        desc = f'<span class="c-desc">{html.escape(r["desc"])}</span>' if r["desc"] else ""
        mark = ' class="hit"' if hit and r["name"] == hit else ""
        out.append(f'<li{mark}><span class="c-name">{html.escape(r["name"])}</span>{place}{desc}</li>')
    if open_:
        out.append("</ul>")
    out.append("</div></details>")
    return "".join(out)


def criteria_html(rows):
    """登録基準ごとの、その基準に当てはまる理由（ユネスコの「顕著な普遍的価値の言明」の、基準ごとの段落）。

    rows は criteria_text.tsv のその遺産の行。和訳を並べ、原文は折りたたんでおく。"""
    out = []
    for r in rows:
        out.append(f'<div class="s-crit-item"><div class="s-crit-no">({r["criterion"]})</div><div class="s-crit-body">'
                   f'<div class="s-crit-ja">{html.escape(r["text_ja"])}</div>'
                   f'<details class="s-comp-fold s-crit-fold"><summary>原文</summary>'
                   f'<div class="s-crit-en">{html.escape(r["text_en"])}</div></details></div></div>')
    return "".join(out)


def figure(name, caption, credit):
    """写真の一覧の1枚分。説明と権利者は、選んだときに大きい写真の下に出る。"""
    return (f'<figure>{deck.img(name)}<figcaption>{html.escape(caption)}'
            f'<span class="g-cr">{html.escape(credit)}</span></figcaption></figure>')


def gallery_photo(media_dir, sid, photo_id):
    """ユネスコのギャラリーの写真を、カード用の JPEG にして media/ に置く。返すのはファイル名。

    元の画像は cache/unesco-gallery/<登録番号>/<写真の ID>.webp（git に入れない）。無ければ None。
    """
    name = f"wh_{sid}_u{photo_id.rsplit('_', 1)[-1]}.jpg"
    out = media_dir / name
    if not out.exists():
        src = GALLERY_DIR / sid / f"{photo_id}.webp"
        if not src.exists():
            print(f"[warn] {sid}: ギャラリーの写真が無い {src}")
            return None
        from PIL import Image
        im = Image.open(src).convert("RGB")
        im.thumbnail((PHOTO_WIDTH, PHOTO_WIDTH))
        im.save(out, quality=85)
    return name


def source_line(sid, urls):
    """出典の行。ユネスコのページと、調べた出どころのサイト名（同じサイトは1回）を並べる。"""
    hosts = []
    for u in urls:
        host = urllib.parse.urlsplit(u).hostname or ""
        host = host.removeprefix("www.")
        if host and host != "whc.unesco.org" and host not in hosts:
            hosts.append(host)
    line = f"ユネスコ世界遺産センター whc.unesco.org/en/list/{sid}"
    return line + ("、" + "、".join(hosts) if hosts else "")


def traits(r, codes, u):
    """分類の印。[(Anki のタグ, スライドに出す文字)] を返す。ユネスコの公開データと sites.tsv から機械的に決める。

    スライドでは、種類を表すもの（トランスバウンダリー・サイトなど）は種別と並ぶ札に、
    拡大登録は年があるので「拡大登録」の項目になる。
    """
    out = []
    if len(codes) > 1:
        if not u.get("transboundary"):
            raise ValueError(f"sites.tsv {r['id']}: 国が複数なのに、ユネスコのデータではトランスバウンダリーでない")
        out.append(("トランスバウンダリー・サイト", "トランスバウンダリー・サイト"))
    if u.get("count", 0) > 1:
        out.append(("シリアル・ノミネーション", "シリアル・ノミネーション"))
    later = sorted(y for y in set(u.get("dates", [])) if y > r["year"])
    if later:
        out.append(("拡大登録", "・".join(f"{y}年" for y in later)))
    if str(r["year"]) == "1978":
        out.append(("最初の世界遺産", "最初の世界遺産"))  # 1978年に最初に登録された12件
    # 「基準(vi)のみ」のような印は付けない（登録基準を見れば分かる）
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true", help="地図をすべて描き直す")
    args = ap.parse_args()

    config = deck.load_config(DECK_DIR)
    gallery = {}
    for p in data.read_tsv(DECK_DIR / "photos.tsv"):
        gallery.setdefault(p["site_id"], []).append(p)
    names_ja = {r["code"]: r["name_ja"] for r in data.read_tsv(ROOT / "decks" / "countries" / "countries.tsv")}
    unesco = sync.load_unesco()
    media = commons.Media(DECK_DIR)
    notes = []
    components, sources = {}, {}
    criteria_text = {}
    for c in data.read_tsv(DECK_DIR / "criteria_text.tsv"):
        criteria_text.setdefault(c["site_id"], []).append(c)
    for c in data.read_tsv(DECK_DIR / "components.tsv"):
        components.setdefault(c["site_id"], []).append(c)
    for s in data.read_tsv(DECK_DIR / "sources.tsv"):
        sources.setdefault(s["site_id"], []).append(s["url"])

    for r in data.read_tsv(DECK_DIR / "sites.tsv"):
        sid = r["id"]
        if not r["name_ja"]:
            print(f"[skip] {sid}: 日本語名が空")
            continue
        files = []

        photo = media.ensure(f"wh_{sid}_photo", r["photo"], PHOTO_WIDTH) if r["photo"] else None
        if photo:
            files.append(media.dir / photo)

        # 写真が複数あるときの一覧（Photos 欄）。1枚目は Photo 欄と同じ Commons の写真
        # ユネスコのギャラリーの写真は自由に使えるライセンスではないので、サイト（GitHub Pages）には
        # 載せない。public は Wikimedia Commons の写真だけの一覧
        figures, public = [], []
        if photo and gallery.get(sid):
            figures.append(figure(photo, "", media.credit_line(photo) + "（Wikimedia Commons）"))
            public.append(figures[-1])
            for p in gallery[sid]:
                if p["source"] == "commons":
                    # 同じ遺産の中で重ならない名前にする（Commons のファイル名から決まる）
                    stem = f"wh_{sid}_c{zlib.crc32(p['photo'].encode('utf-8')):08x}"
                    name = media.ensure(stem, p["photo"], PHOTO_WIDTH)
                    credit = media.credit_line(name) + "（Wikimedia Commons）" if name else ""
                else:
                    name = gallery_photo(media.dir, sid, p["photo"])
                    credit = p["copyright"] + "（ユネスコ世界遺産センター）"
                if name:
                    files.append(media.dir / name)
                    figures.append(figure(name, p["caption"], credit))
                    if p["source"] == "commons":
                        public.append(figures[-1])

        codes = [c for c in r["countries"].split(",") if c]
        # 地図は地形の地図（2026-12-22 に白地図から替えた。世界の国デッキの国の図と同じ下地）。
        # 日本だけにある遺産は、答えが都道府県なので、その都道府県を塗った寄りの図
        map_name = f"wh_{sid}_map.webp"
        if args.maps or not (media.dir / map_name).exists():
            points = unesco.get(sid, {}).get("components") or []
            if r["lat"] and r["lon"]:
                points = points or [(float(r["lon"]), float(r["lat"]))]
            if points:
                pref_list = r["prefectures"].split("・") if r.get("prefectures") else None
                state_list = r["states"].split("・") if r.get("states") else None
                maps.render_site_terrain(points, codes, names_ja, media.dir / map_name, prefs=pref_list,
                                         states=state_list)
        if (media.dir / map_name).exists():
            files.append(media.dir / map_name)
        else:
            map_name = ""

        prefs = r.get("prefectures", "")
        if prefs and codes != ["jp"]:
            raise ValueError(f"sites.tsv {sid}: prefectures は日本だけにある遺産に書く")
        if codes == ["jp"] and not prefs:
            raise ValueError(f"sites.tsv {sid}: 日本の遺産なのに prefectures が空")
        # アメリカ・中国・イギリスだけにある遺産は、答えが州・省など・4つの国（2026-12-23 に利用者の求めで足した）
        states = r.get("states", "")
        one = codes[0] if len(codes) == 1 and divisions.country_of(codes[0]) else ""
        if states and not one:
            raise ValueError(f"sites.tsv {sid}: states はアメリカ・中国・イギリスだけにある遺産に書く")
        if one and not states:
            raise ValueError(f"sites.tsv {sid}: {names_ja.get(one, one)}の遺産なのに states が空")
        for n in states.split("・") if states else ():
            if n not in divisions.names() or divisions.country_of_name(n) != one:
                raise ValueError(f"sites.tsv {sid}: states の「{n}」は{names_ja.get(one, one)}の区分の名前ではない")
        count = len((prefs or states).split("・")) if prefs or states else len(codes)
        # 数の単位（か国・都道府県・州）は答えの国の手がかりになるので付けない（2026-12-23 に利用者の指摘）
        places = f"答えは{count}個" if count > 1 else ""

        if not codes and not r.get("location"):
            raise ValueError(f"sites.tsv {sid}: countries が空なら location に所在地の書き方を入れる")
        marks = traits(r, codes, unesco.get(sid, {}))

        warn = []
        if not r["checked"]:
            warn.append("名前・経緯・要点・構成資産が未確認")
        if not photo:
            warn.append("写真なし")
        flagged = []   # 国旗の小さい絵＋国名（裏面の「所在地」用）
        for c in codes:
            icon = flags.icon(media.dir, c, "wh_flag_")
            if icon:
                files.append(media.dir / icon)
            flagged.append(flags.item(names_ja.get(c, c.upper()), icon))
        fields = {
            "ID": sid,
            "Name": r["name_ja"],
            "NameEn": r["name_en"],
            "Country": "・".join(names_ja.get(c, c.upper()) for c in codes) or r.get("location", ""),
            "Category": r["category"],
            "Year": r["year"],
            "Criteria": r["criteria"],
            "Danger": "危機遺産" if r["danger"] else "",
            "Summary": r["summary"],
            "Note": r["note"],
            "Photo": deck.img(photo),
            "Map": deck.img(map_name),
            "PhotoCredit": media.credit_line(photo) if photo else "",
            "Source": r["sources"] or source_line(sid, sources.get(sid, [])),
            "Points": bullets(r.get("points", "")),
            "Components": components_html(r.get("components_note", ""), components.get(sid, [])),
            "Photos": "".join(figures) if len(figures) > 1 else "",
            # 「所在地」の答え。日本だけにある遺産は都道府県、ほかは国（Country）
            "Prefecture": deck.listing(prefs, "・"),
            "Places": places,
            "Traits": "".join(f'<span class="tag">{html.escape(label)}</span>' for t, label in marks if t != "拡大登録"),
            "Extended": deck.listing("".join(label for t, label in marks if t == "拡大登録"), "・"),
            # 国旗＋国名。2か国以上なら箇条書き
            "CountryFlags": flags.listing(flagged) or html.escape(r.get("location", "")),
            "CriteriaText": criteria_html(criteria_text.get(sid, [])),
            "State": deck.listing("・".join(divisions.with_common(x) for x in states.split("・")) if states else "", "・"),   # 州・省など（「所在地」の答え）
        }
        tags = [t.replace(" ", "_") for t in [r["category"]] + [names_ja.get(c, c.upper()) for c in codes] if t]
        tags += [t for t, _ in marks] + ["危機遺産"] * bool(r["danger"]) + [f'{r["year"]}年登録']
        tags += [f"基準{c}" for c in re.findall(r"\([ivx]+\)", r["criteria"])]
        on_site = {"fields": {"Photos": "".join(public) if len(public) > 1 else "",
                              "YearHead": f'{r["year"]}年登録'}}
        notes.append({"id": sid, "fields": fields, "tags": tags, "media": files, "warn": "、".join(warn),
                      "site": on_site})

    deck.build(config, notes)


if __name__ == "__main__":
    main()
