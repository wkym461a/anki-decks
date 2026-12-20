"""デッキの設定（deck.toml）とノートの一覧から、.apkg と確認用ページを作る。

学習の記録を保つ決まり:
- ノートの識別子（GUID）は「デッキの key ＋ 行の ID」から作る。ID を変えなければ、
  作り直して取り込み直しても同じノートが上書きされ、学習の記録が残る。
- ノートの型の ID（model_id）とデッキの ID（deck_id）は deck.toml に固定で書く。
- 問い方ごとのサブデッキの ID（templates の deck_id）も固定で書く。
- 欄（fields）と問い方（templates）は、途中に挟まず末尾に足す。順番を変えると、
  Anki が別の型とみなしたり、カードと学習の記録の対応がずれたりする。
"""
import html
import re
import struct
import tomllib
from pathlib import Path

import hashlib

import genanki

ROOT = Path(__file__).resolve().parent.parent
BUILD_DIR = ROOT / "build"
SHARED_CSS = Path(__file__).resolve().parent / "slide.css"


def load_config(deck_dir, name="deck.toml"):
    deck_dir = Path(deck_dir)
    config = tomllib.loads((deck_dir / name).read_text(encoding="utf-8"))
    tdir = deck_dir / "templates"
    config["back_html"] = (tdir / config["back"]).read_text(encoding="utf-8")
    for t in config["templates"]:
        t["front_html"] = (tdir / t["front"]).read_text(encoding="utf-8")
    css = SHARED_CSS.read_text(encoding="utf-8")
    extra = deck_dir / "templates" / "style.css"  # そのデッキだけの見た目（無くてよい）
    if extra.exists():
        css += "\n" + extra.read_text(encoding="utf-8")
    config["css"] = css
    config["dir"] = deck_dir
    return config


def back_html(config, template):
    """その問い方の裏面。中身は共通のスライドで、問いの答えにあたる欄だけ強調する。

    deck.toml の templates に answer = ["name"] のように書くと、スライド全体が
    class="ans-name" の枠に入る。スライドの側で class="a-name" を付けた欄が、
    slide.css の決まりで強調される（どの欄が答えかは問い方ごとに違うため）。
    """
    answer = template.get("answer") or []
    if isinstance(answer, str):
        answer = [answer]
    if not answer:
        return config["back_html"]
    classes = " ".join(f"ans-{a}" for a in answer)
    return f'<div class="{classes}">\n{config["back_html"]}</div>\n'


def listing(text, sep="、"):
    """区切り文字で並べた語を、1つならそのまま、2つ以上なら箇条書きにする（かっこの中の区切りでは分けない）。

    裏面に名前などを2つ以上並べるときは、読点でつながずに箇条書きにする決まり。答えの強調は1行ずつ付く（flag-item）。"""
    items, depth, cur = [], 0, ""
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in "（(「『[<":
            depth += 1
        elif ch in "）)」』]>":
            depth = max(0, depth - 1)
        if depth == 0 and text.startswith(sep, i):
            items.append(cur)
            cur = ""
            i += len(sep)
            continue
        cur += ch
        i += 1
    items = [t.strip() for t in items + [cur] if t.strip()]
    if len(items) <= 1:
        return text
    return '<ul class="flag-list">' + "".join(f'<li><span class="flag-item">{t}</span></li>' for t in items) + "</ul>"


def img(filename, path=None):
    """<img> タグを作る。path（PNG の実ファイル）を渡すと、元の画像の幅と高さを書き込む。

    幅と高さがタグにあると、どの端末でも元の縦横比のまま表示される（国旗など、比が大事な画像用）。
    """
    if not filename:
        return ""
    size = ""
    if path is not None:
        head = Path(path).read_bytes()[:24]
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", head[16:24])
            size = f' width="{w}" height="{h}" style="aspect-ratio: {w} / {h};"'
    return f'<img src="{html.escape(filename)}"{size}>'


class _Note(genanki.Note):
    """カードを、問い方ごとのサブデッキに振り分けるノート（genanki は1ノート1デッキのため）。"""

    card_decks = {}  # {問い方の番号: デッキの ID}

    def write_to_db(self, cursor, timestamp, deck_id, id_gen):
        super().write_to_db(cursor, timestamp, deck_id, id_gen)
        note_id, = cursor.execute("SELECT id FROM notes WHERE guid = ?", (self.guid,)).fetchone()
        for ord_, did in self.card_decks.items():
            cursor.execute("UPDATE cards SET did = ? WHERE nid = ? AND ord = ?", (did, note_id, ord_))


def build(config, notes, extra=()):
    """notes は [{"id": ..., "fields": {欄名: 値}, "media": [ファイルのパス], "warn": 注意書き}]。

    extra は [(設定, ノートの一覧)]。同じ .apkg に入れる、別のノートの型（1件の単位が違うカード用。
    世界遺産の「構成資産1件が1ノート」など）。親デッキは config のものを使い、サブデッキだけ足す。
    """
    deck = genanki.Deck(config["deck_id"], config["deck_name"])
    subdecks, media, count = [], [], [0, 0]
    per_deck = {}  # {デッキの名前（親::サブ）: カードの数}。サイトに、サブデッキの構成の図を出すために数える
    each = []  # 型ごとの [設定, ノート, ノートの数, カードの数]
    used = {}  # {設定: カードが1枚でもできた問い方の番号}。サイトには、その問い方だけを書く
    for c, ns in [(config, notes)] + list(extra):
        before = list(count)
        _add_notes(c, ns, deck, config["deck_name"], subdecks, media, count, per_deck)
        each.append((c, ns, count[0] - before[0], count[1] - before[1]))
        used[id(c)] = set(c.pop("_used"))
    BUILD_DIR.mkdir(exist_ok=True)
    out = BUILD_DIR / config["output"]
    subdecks = [d for d in subdecks if per_deck.get(d.name)]   # カードの無いサブデッキは入れない（取り込むと空のデッキができる）
    genanki.Package([deck] + subdecks, media_files=sorted(set(media))).write_to_file(out)
    print(f"{count[0]} ノート / {count[1]} カード → {out}")
    preview = write_preview(config, notes, extra)
    print(f"確認用ページ → {preview}")
    # サイト（GitHub Pages）のページ。[site] のあるデッキの、全件のビルドのときだけ作る。
    # extra の型にも [site] があれば、その型のページを別に作る（ノートとカードの数は、その型のぶん。
    # [site] の無い extra のぶんは、親のページの数に足す）。[site] に merge = true があれば、親のページに載せる
    if not config["output"].startswith("sample-"):
        from ankigen import site
        decks = [[k, v] for k, v in per_deck.items() if v]
        for i, (c, ns, n_notes, n_cards) in enumerate(each):
            if not c.get("site") or c["site"].get("merge"):
                continue
            group, parts = [(c, n_notes, n_cards)], []
            if i == 0:  # [site] に merge = true のある型は、親のページに続けて載せる
                group += [(e, a, b) for e, _, a, b in each[1:] if not e.get("site") or e["site"].get("merge")]
                parts = [(e, ns_) for e, ns_, _, _ in each[1:] if e.get("site", {}).get("merge")]
            ways = [t["name"] for g, _, _ in group for j, t in enumerate(g["templates"])
                    if not t.get("retired") and j in used[id(g)]]  # retired = true は、やめた問い方（場所だけ残してカードを作らない）
            page = site.write_deck(c, ns, {"notes": sum(g[1] for g in group), "cards": sum(g[2] for g in group),
                                           "ways": ways, "apkg": out, "decks": decks}, parts)
            print(f"サイトのページ → {page}")
    return out


def _add_notes(config, notes, deck, deck_name, subdecks, media, count, per_deck):
    model = genanki.Model(
        config["model_id"], config["model_name"],
        fields=[{"name": n} for n in config["fields"]],
        templates=[{"name": t["name"], "qfmt": t["front_html"], "afmt": back_html(config, t)}
                   for t in config["templates"]],
        css=config["css"],
    )
    # 問い方に deck（サブデッキ名）と deck_id があれば、そのカードは「親::サブ」に入れる。
    # 親デッキを選べば全部まとめて、サブデッキを選べばその問い方だけ学習できる。
    card_decks, names = {}, {}
    for i, t in enumerate(config["templates"]):
        names[i] = deck_name
        if t.get("deck"):
            names[i] = f'{deck_name}::{t["deck"]}'
            subdecks.append(genanki.Deck(t["deck_id"], names[i]))
            card_decks[i] = t["deck_id"]
        per_deck.setdefault(names[i], 0)
    deeper = {}  # {サブデッキの下のデッキの名前: ID}
    config["_used"] = set()
    for n in notes:
        unknown = set(n["fields"]) - set(config["fields"])
        if unknown:
            raise ValueError(f"deck.toml の fields に無い欄: {sorted(unknown)}")
        note = _Note(
            model=model,
            guid=genanki.guid_for(config["key"], n["id"]),
            fields=[str(n["fields"].get(f, "") or "") for f in config["fields"]],
            tags=n.get("tags", []),
        )
        # ノートに "subdeck": {問い方の名前: "関東::東京"} があれば、その問い方のカードを、サブデッキのさらに下に入れる
        # （「親::地図::関東::東京」）。デッキの ID は、問い方の deck_id と下の名前から決まる（作り直しても変わらない）
        own, own_names = dict(card_decks), dict(names)
        for i, t in enumerate(config["templates"]):
            under = (n.get("subdeck") or {}).get(t["name"])
            if under and t.get("deck"):
                own_names[i] = f"{names[i]}::{under}"
                if own_names[i] not in deeper:
                    digest = hashlib.sha1(f'{t["deck_id"]}:{under}'.encode()).hexdigest()
                    deeper[own_names[i]] = 1 << 30 | int(digest[:7], 16)
                    subdecks.append(genanki.Deck(deeper[own_names[i]], own_names[i]))
                    per_deck.setdefault(own_names[i], 0)
                own[i] = deeper[own_names[i]]
        note.card_decks = own
        deck.add_note(note)
        media += [str(p) for p in n.get("media", [])]
        count[0] += 1
        count[1] += len(note.cards)
        for card in note.cards:
            per_deck[own_names[card.ord]] += 1
            config.setdefault("_used", set()).add(card.ord)


# ---- 確認用ページ（Anki に入れる前に、表と裏の見た目と中身を一覧で確かめる） ----

def render(template, fields):
    """Anki のテンプレートのうち、{{欄}} {{#欄}}…{{/欄}} {{^欄}}…{{/欄}} だけを再現する。"""
    def section(m):
        filled = bool(str(fields.get(m.group(2), "")).strip())
        show = filled if m.group(1) == "#" else not filled
        return render(m.group(3), fields) if show else ""
    out = re.sub(r"\{\{([#^])([^}]+)\}\}(.*?)\{\{/\2\}\}", section, template, flags=re.S)
    return re.sub(r"\{\{([^#^/}][^}]*)\}\}", lambda m: str(fields.get(m.group(1), "")), out)


def write_preview(config, notes, extra=()):
    media_rel = "../decks/" + config["dir"].name + "/media/"
    fix = lambda s: s.replace('src="', f'src="{media_rel}')  # noqa: E731
    parts = []
    total = len(notes) + sum(len(ns) for _, ns in extra)
    for config_, n in [(config, n) for n in notes] + [(c, n) for c, ns in extra for n in ns]:
        _preview_note(config_, n, parts, fix)
    return _preview_page(config, total, parts)


def _preview_note(config, n, parts, fix):
    warn = f'<span class="pv-warn">{html.escape(n["warn"])}</span>' if n.get("warn") else ""
    parts.append(f'<h2 class="pv-h" id="n-{html.escape(str(n["id"]))}">{html.escape(str(n["id"]))} {warn}</h2>')
    backs = []  # 裏面は答えの強調だけが問い方ごとに違う。同じものは1回だけ出す
    for t in config["templates"]:
        fields = dict(n["fields"], Card=t["name"])  # {{Card}}（問い方の名前）も Anki と同じに出す
        front = render(t["front_html"], fields)
        if not front.strip():
            continue
        parts.append(f'<div class="pv-cap">表: {html.escape(t["name"])}</div>'
                     f'<div class="card">{fix(front)}</div>')
        back = fix(render(back_html(config, t), fields))
        for b in backs:
            if b[1] == back:
                b[0].append(t["name"])
                break
        else:
            backs.append(([t["name"]], back))
    for names, back in backs:
        parts.append(f'<div class="pv-cap">裏: {html.escape("、".join(names))}</div>'
                     f'<div class="card">{back}</div>')



def _preview_page(config, total, parts):
    page = f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>確認: {html.escape(config["deck_name"])}</title>
<style>
{config["css"]}
body {{ margin: 0; background: #d9d6cf; }}
.pv-top {{ font: 14px system-ui, sans-serif; padding: 12px 16px; background: #fff; }}
.pv-h {{ font: 700 15px system-ui, sans-serif; margin: 28px 16px 4px; }}
.pv-cap {{ font: 12px system-ui, sans-serif; color: #555; margin: 10px 16px 2px; }}
.pv-warn {{ font-weight: 400; color: #b3261e; margin-left: 8px; }}
</style></head><body>
<div class="pv-top">{html.escape(config["deck_name"])} — {total} ノート。
このページは見るだけ。直すのは生データ（TSV）で、ビルドし直すとここも更新される。</div>
{chr(10).join(parts)}
</body></html>
"""
    BUILD_DIR.mkdir(exist_ok=True)
    out = BUILD_DIR / (config.get("preview") or f'preview-{config["dir"].name}.html')
    out.write_text(page, encoding="utf-8")
    return out
