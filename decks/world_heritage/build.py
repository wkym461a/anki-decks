"""世界遺産デッキを作る。

    .venv/bin/python decks/world_heritage/build.py            # 足りない画像だけ用意して .apkg を作る
    .venv/bin/python decks/world_heritage/build.py --maps     # 地図をすべて描き直す

生データ: sites.tsv（遺産）、../countries/countries.tsv（国名）、templates/（カードの HTML）。
検定の形式の問題（questions.txt → build/wh-kentei2.apkg）も一緒に作る。書式は exam.py。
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
from ankigen import commons, data, deck, maps  # noqa: E402
import exam  # noqa: E402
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true", help="地図をすべて描き直す")
    args = ap.parse_args()

    config = deck.load_config(DECK_DIR)
    comp_config = deck.load_config(DECK_DIR, "components.toml")
    gallery = {}
    for p in data.read_tsv(DECK_DIR / "photos.tsv"):
        gallery.setdefault(p["site_id"], []).append(p)
    names_ja = {r["code"]: r["name_ja"] for r in data.read_tsv(ROOT / "decks" / "countries" / "countries.tsv")}
    unesco = sync.load_unesco()
    media = commons.Media(DECK_DIR)
    notes, comp_notes = [], []
    slides = {}  # 検定の形式の問題の裏面に使う、遺産ごとのスライドの欄
    components, sources = {}, {}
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
        map_name = f"wh_{sid}_map.png"
        if args.maps or not (media.dir / map_name).exists():
            points = unesco.get(sid, {}).get("components") or []
            if r["lat"] and r["lon"]:
                points = points or [(float(r["lon"]), float(r["lat"]))]
            if points:
                maps.render_site(points, codes, names_ja, media.dir / map_name)
        if (media.dir / map_name).exists():
            files.append(media.dir / map_name)
        else:
            map_name = ""

        warn = []
        if not r["checked"]:
            warn.append("名前・経緯・要点・構成資産が未確認")
        if not photo:
            warn.append("写真なし")
        fields = {
            "ID": sid,
            "Name": r["name_ja"],
            "NameEn": r["name_en"],
            "Country": "・".join(names_ja.get(c, c.upper()) for c in codes),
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
        }
        tags = [t.replace(" ", "_") for t in [r["category"]] + [names_ja.get(c, c.upper()) for c in codes] if t]
        on_site = {"fields": {"Photos": "".join(public) if len(public) > 1 else ""}}
        notes.append({"id": sid, "fields": fields, "tags": tags, "media": files, "warn": "、".join(warn),
                      "site": on_site})
        slides[sid] = {"fields": fields, "tags": tags, "media": files, "site": on_site,
                       "warn": "" if r["checked"] else "根拠のデータが未確認"}

        # 構成資産1件が1ノートの「構成資産→登録名」。裏面は同じスライドで、一覧を開いてその1件に印を付ける
        for c in components.get(sid, []):
            if c.get("quiz") == "0":
                continue
            comp_notes.append({
                "id": f'{sid}:{c["name"]}',
                "fields": dict(fields, **{
                    "Component": c["name"], "ComponentPlace": c["place"],
                    "Components": components_html(r.get("components_note", ""), components[sid], hit=c["name"]),
                }),
                "tags": tags + ["構成資産"], "media": files, "warn": "",
            })

    deck.build(config, notes, extra=[(comp_config, comp_notes)])

    # 検定の形式の問題（別の .apkg）。裏面は、問いと答えの下に上と同じスライドをつなぐ
    exam_config = deck.load_config(DECK_DIR, "exam.toml")
    exam_config["back_html"] += config["back_html"]
    deck.build(exam_config, exam.notes(exam.read_questions(DECK_DIR / "questions.txt"), slides))

    # 要点の試作（別の .apkg）。問い1つが1ノート（どこ・穴埋め・手がかり）。裏面は答えの枠の下に同じスライド
    gist_config = deck.load_config(DECK_DIR, "gist.toml")
    gist_config["back_html"] += config["back_html"]
    deck.build(gist_config, gist_notes(data.read_tsv(DECK_DIR / "gist.tsv"), slides))


def gist_notes(rows, slides):
    """gist.tsv の1行から、問い1つにつき1ノートを作る（問い方ごとにまとめて並べる）。"""
    by_way = {"どこ": [], "穴埋め": [], "手がかり": []}
    for r in rows:
        sid = r["site_id"]
        if sid not in slides:
            raise ValueError(f"gist.tsv: sites.tsv に無い遺産 {sid}")
        slide = slides[sid]
        name, short = slide["fields"]["Name"], r["short"]
        for k in ("clue1", "clue2", "clue3"):
            if short in r[k]:
                raise ValueError(f"gist.tsv {sid}: 手がかりに答えの語（{short}）が入っている: {r[k]}")
        # 登録名の中の通称に印を付ける（通称が登録名の一部でないときは、名前はそのまま）
        mark = name.replace(short, f'<b class="g-core">{short}</b>', 1)
        keys = "".join(f"<span>{html.escape(k.strip())}</span>" for k in r["keys"].split(";") if k.strip())
        base = dict(slide["fields"], NameMark=mark, Short=short, Place=r["place"], What=r["what"],
                    Why=r["why"], Keys=keys, Clue1=r["clue1"], Clue2=r["clue2"], Clue3=r["clue3"])

        def note(way, flag, nid, **more):
            fields = dict(base, GID=nid, Way=way, **more)
            fields[flag] = "1"
            by_way[way].append({"id": nid, "fields": fields, "tags": slide["tags"] + [way],
                                "media": slide["media"], "site": slide["site"], "warn": "問いの文が未確認"})

        note("どこ", "WhereOn", f"{sid}:where")
        note("手がかり", "ClueOn", f"{sid}:clue")
        # 穴埋め: { } の語句1つにつき1ノート。その語句だけを空欄にし、ほかはそのまま見せる
        parts = re.split(r"\{([^{}]+)\}", r.get("cloze", ""))
        for n in range(1, len(parts), 2):
            if parts[n] in name:
                raise ValueError(f"gist.tsv {sid}: 穴埋めの答え（{parts[n]}）が登録名に入っている")
            ask = "".join('<span class="g-blank">？</span>' if i == n else html.escape(p)
                          for i, p in enumerate(parts))
            done = "".join(f'<b class="g-fill">{html.escape(p)}</b>' if i == n else html.escape(p)
                           for i, p in enumerate(parts))
            # ID は答えの語句から作る（文の中の位置を変えても同じカードのままにする）
            note("穴埋め", "ClozeOn", f"{sid}:cloze:{parts[n]}", ClozeQ=ask, ClozeA=done)
    return [n for way in by_way.values() for n in way]


if __name__ == "__main__":
    main()
