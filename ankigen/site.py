"""デッキの中身をブラウザで見るサイト（GitHub Pages 用）を作る。出力は build/site/。

- デッキのページ（build/site/<slug>/）は、デッキをビルドすると一緒にできる（deck.build が呼ぶ）。
  deck.toml に [site] の表があるデッキだけが対象。
- トップページは tools/site.py が作る。公開は tools/pages.sh。

deck.toml の [site]:
    slug   = "elements"      ページの置き場所（URL になる。変えるとリンクが切れる）
    order  = 4               トップページとメニューでの並び
    lead   = "..."           ひとことの説明
    status = "..."           未確認の内容などの注意書き
    mode   = "slide"         slide: 裏面のスライドを並べる / quiz: 表面（問い）を出し、押すと裏面に替わる
    index  = "{{Name}}"      一覧の1件分の HTML（カードと同じ {{欄}} の書き方）。無ければ group の見出しだけの一覧
    group  = "Region"        この欄の値ごとに見出しを付けてまとめる（無くてよい）
    group_sort = true        見出しの順に並べる（登録年など。無ければ最初に出てきた順）
    search = ["Name"]        絞り込みの対象にする欄
    name   = "..."           ページの名前（無ければデッキの名前）
    layout = "table"         一覧を表の形に置く（ノートの site.style で場所を決める。元素の周期表用）
    section = "物質"         1ページに複数のノートの型を載せるときの、その型のまとまりの見出し
    merge  = true            （同じ .apkg に入る別の型の設定で）自分のページを作らず、親のデッキのページに載せる。
                             group・index・search・section・status はその型のものを使う

ノートの "site"（無くてよい）:
    {"fields": {欄: 値}}     サイトでだけ差し替える欄（サイトに載せない写真を外す、など）
    {"style": "..."}         一覧の1件に付ける style
    {"skip": True}           サイトに載せない（何枚ものカードが同じスライドを裏面に持つとき、1枚だけ載せる）

画像は、ページに実際に出るものだけを <slug>/media/ に写す。

前の版から中身の変わったデッキには、トップページで「更新」（前の版に無かったデッキは「新規」）の札を付ける
（2026-12-23 に利用者の求めで足した）。中身の指紋（digest。カードの文面・タグ・画像・テンプレートのハッシュ）を
デッキのページの meta.json に書き、release.sh がリリースに digests.json として添える。トップページを作るとき、
前のリリースの digests.json と比べる。前のリリースに digests.json が無ければ、そのタグからの git の差分
（decks/<デッキ>/ の変更）で決める。
"""
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

from ankigen import deck

ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = ROOT / "build" / "site"
ASSETS = ["site.css", "site.js"]
SITE_NAME = "暗記用 Anki デッキ"


def repo_url():
    """GitHub のリポジトリの URL（origin から）。"""
    url = subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", "origin"],
                         capture_output=True, text=True).stdout.strip()
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?$", url)
    return f"https://github.com/{m.group(1)}" if m else ""


def release_tag():
    """.apkg を置いてあるリリースのタグ。release.sh は、これから作るタグを ANKI_RELEASE で渡す。"""
    tag = os.environ.get("ANKI_RELEASE", "")
    if not tag:
        try:
            tag = subprocess.run(["gh", "release", "list", "--limit", "1", "--json", "tagName", "-q", ".[0].tagName"],
                                 cwd=ROOT, capture_output=True, text=True, timeout=30).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            tag = ""
    return tag


def apkg_url(output):
    repo, tag = repo_url(), release_tag()
    return f"{repo}/releases/download/{tag}/{output}" if tag else f"{repo}/releases"


def all_sites():
    """[site] のあるデッキの設定を、並び順で返す（メニュー用）。"""
    sites = []
    for path in sorted((ROOT / "decks").glob("*/*.toml")):
        config = tomllib.loads(path.read_text(encoding="utf-8"))
        if "site" in config and not config["site"].get("merge"):
            sites.append(dict(config["site"], name=config.get("site", {}).get("name") or config["deck_name"]))
    return sorted(sites, key=lambda s: s.get("order", 99))


def page(title, body, up="", css="", current=""):
    """サイトの1ページ。up はトップまでの相対パス（デッキのページなら "../"）。"""
    links = "".join(
        f'<a href="{up}{s["slug"]}/"{" class=\"on\"" if s["slug"] == current else ""}>{html.escape(s["name"])}</a>'
        for s in all_sites())
    style = f"<style>\n{css}\n</style>\n" if css else ""
    return f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
{style}<link rel="stylesheet" href="{up}site.css">
</head><body>
<header class="st-bar"><a class="st-home" href="{up or './'}">{SITE_NAME}</a><nav>{links}</nav></header>
{body}
<footer class="st-foot"><a href="{repo_url()}">GitHub のリポジトリ</a>（生データと作り方）</footer>
<script src="{up}site.js"></script>
</body></html>
"""


def copy_assets():
    SITE_DIR.mkdir(parents=True, exist_ok=True)
    for name in ASSETS:
        shutil.copyfile(Path(__file__).resolve().parent / name, SITE_DIR / name)
    (SITE_DIR / ".nojekyll").write_text("")


def _text(value):
    # 下付き・上付きのタグは、間を空けずに外す（化学式の「CH<sub>3</sub>OH」を「ch3oh」で探せるように）
    value = re.sub(r"</?su[bp]>", "", str(value))
    return html.unescape(re.sub(r"<[^>]*>", " ", value))


def _key(fields, names):
    return html.escape(" ".join(_text(fields.get(f, "")) for f in names).lower(), quote=True)


def deck_tree(name, decks):
    """サブデッキの構成を、段ごとに列をずらした表（カスケード形式）の HTML にする。

    decks は [[デッキの名前（親::サブ）, カードの数], …]。1つのデッキが1行で、名前はその深さの列から右へつなげて書く。
    下の階層の行では、左の列を縦につないだ空のマスにする。末端のサブデッキにはカードの数、途中のデッキにはその下の合計を書く。
    """
    tree = {}  # {名前: [自分に入っているカードの数, 子の木]}
    for full, n in decks:
        parts = full.split("::")
        at = tree
        for i, part in enumerate(parts):
            node = at.setdefault(part, [0, {}])
            if i == len(parts) - 1:
                node[0] += n
            at = node[1]

    def total(node):
        return node[0] + sum(total(c) for c in node[1].values())

    def size(node):  # その下の行の数（自分を含む）
        return 1 + sum(size(c) for c in node[1].values())

    def depth(node):
        return 1 + max((depth(c) for c in node[1].values()), default=0)

    levels = max((depth(n) for n in tree.values()), default=1)
    rows = []

    def walk(label, node, d, lead):
        if node[1]:
            own = f"（直接 {node[0]}）" if node[0] else ""
            count = f'<td class="tr-c tr-sum">計 {total(node)}{own}</td>'
        else:
            count = f'<td class="tr-c tr-n">{node[0]}</td>'
        span = f' colspan="{levels - d}"' if levels - d > 1 else ""
        rows.append(f'<tr>{lead}<th scope="row"{span} class="tr-d{min(d, 3)}">{html.escape(label)}</th>{count}</tr>')
        for k, (kid, sub) in enumerate(node[1].items()):
            # 子の行の左は、縦につないだ空のマス（最初の子の行にだけ書く）
            walk(kid, sub, d + 1, f'<td class="tr-pad" rowspan="{size(node) - 1}"></td>' if k == 0 else "")

    for label, node in tree.items():
        walk(label, node, 0, "")
    # 見出しは、階層の列をまとめた「デッキ」と「カードの数」の2つ。幅の狭い所では短い言い方に替える（site.css）
    span = f' colspan="{levels}"' if levels > 1 else ""
    return (f'<div class="st-treewrap"><table class="st-tree"><thead><tr><th{span}>デッキ</th>'
            f'<th class="tr-c"><span class="tr-full">カードの数</span><span class="tr-short">枚数</span></th>'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


_file_hash = {}


def _hash_file(path):
    path = Path(path)
    if path not in _file_hash:
        _file_hash[path] = hashlib.sha1(path.read_bytes()).digest() if path.exists() else b""
    return _file_hash[path]


def digest(configs_notes):
    """デッキの中身の指紋。[(設定, ノート)] のカードの文面・タグ・画像と、テンプレート・CSS から作る。"""
    h = hashlib.sha1()
    for config, notes in configs_notes:
        tdir = config["dir"] / "templates"
        for f in sorted(tdir.glob("*")) if tdir.exists() else []:
            h.update(f.name.encode() + _hash_file(f))
        h.update(json.dumps([config.get("fields"), config.get("css", "")], ensure_ascii=False).encode())
        for n in sorted(notes, key=lambda n: str(n["id"])):
            h.update(json.dumps([str(n["id"]), n["fields"], sorted(n.get("tags", []))],
                                ensure_ascii=False, sort_keys=True, default=str).encode())
            for m in sorted(str(x) for x in n.get("media", [])):
                h.update(_hash_file(m))
    return h.hexdigest()


def write_deck(config, notes, stats, parts=()):
    """デッキのページを作る。stats は {"notes": 数, "cards": 数, "ways": [問い方の名前], "apkg": .apkg のパス}。

    parts は [(設定, ノート)]。同じページに続けて載せる、別のノートの型（[site] に merge = true のあるもの）。
    """
    site = config.get("site")
    if not site:
        return None
    out_dir = SITE_DIR / site["slug"]
    for d in [out_dir] + [SITE_DIR / c["site"]["slug"] for c, _ in parts if c["site"].get("slug")]:  # まとめた型の、前のページも消す
        if d.exists():
            shutil.rmtree(d)
    (out_dir / "media").mkdir(parents=True)
    copy_assets()

    name = site.get("name") or config["deck_name"]  # 1つのデッキを2ページに分けるときは [site] の name で呼び分ける
    index, entries, g = [], [], 0
    for config_, notes_ in [(config, notes)] + list(parts):
        g = _section(config_, notes_, index, entries, g, titled=bool(parts))
    statuses = [c["site"]["status"] for c, _ in [(config, notes)] + list(parts) if c["site"].get("status")]

    size = f'{stats["apkg"].stat().st_size / 1e6:.0f} MB'
    status = "".join(f'<p class="st-status">{html.escape(s)}</p>' for s in statuses)
    legend = "".join(f'<span><i style="background:{c}"></i>{html.escape(label)}</span>'
                     for label, c in site.get("legend", []))
    body = f"""<main class="st-main">
<div class="st-head">
  <h1>{html.escape(name)}</h1>
  <p class="st-lead">{html.escape(site.get("lead", ""))}</p>
  {status}
  <p class="st-get"><a class="st-btn" href="{apkg_url(config["output"])}">Anki 用のデッキ（.apkg・{size}）</a>
  <span>{stats["notes"]} ノート・{stats["cards"]} カード（{html.escape("、".join(stats["ways"]))}）</span></p>
</div>
<details class="st-treebox" open><summary>.apkg の中のサブデッキ</summary>{deck_tree(config["deck_name"], stats.get("decks", []))}</details>
<div class="st-tools"><input type="search" id="st-q" placeholder="絞り込む" aria-label="絞り込む"><span id="st-n"></span></div>
<nav class="st-index ix-{site["slug"]}{" ix-table" if site.get("layout") == "table" else ""}">{"".join(index)}</nav>
{f'<div class="st-legend">{legend}</div>' if legend else ""}
<div class="st-entries">{"".join(entries)}</div>
</main>
<a class="st-top" href="#" aria-label="上へ">↑</a>"""

    # 画像は、ページに出るものだけを写す。<img> は画面に入るときに読み込む
    # （変数の名前を name にしない。ページの名前を上書きして、<title> が画像のファイル名になる）
    # src の前にほかの属性がある <img>（国旗の <img class="flag-ico" src=…> など）も拾う（2026-12-29 まで拾っておらず、
    # Pages で国旗が出なかった）。http などで始まる外の画像はそのまま
    img_src = re.compile(r'<img\b([^>]*?)\bsrc="(?!https?:|data:|media/)([^"]+)"')
    for image in set(m.group(2) for m in img_src.finditer(body)):
        shutil.copyfile(config["dir"] / "media" / image, out_dir / "media" / image)
    body = img_src.sub(lambda m: f'<img loading="lazy"{m.group(1)} src="media/{m.group(2)}"', body)
    (out_dir / "index.html").write_text(
        page(f'{name} | {SITE_NAME}', body, up="../", css=config["css"], current=site["slug"]),
        encoding="utf-8")
    meta = dict(site, name=name, notes=stats["notes"], cards=stats["cards"],
                ways=stats["ways"], output=config["output"], size=size, status=" ".join(statuses),
                tree=deck_tree(config["deck_name"], stats.get("decks", [])),
                digest=digest([(config, notes)] + list(parts)), dir=config["dir"].name)
    meta.pop("legend", None)
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return out_dir / "index.html"


def _section(config, notes, index, entries, g, titled=False):
    """1つのノートの型のぶんの、一覧（index）とスライド（entries）を足す。g は見出しの通し番号で、次の番号を返す。"""
    site = config["site"]
    quiz = site.get("mode") == "quiz"
    search = site.get("search", [])
    groups = {}  # {見出し: [(ノート, 欄)]}。並びは最初に出てきた順
    for n in notes:
        if n.get("site", {}).get("skip"):
            continue
        fields = dict(n["fields"], **n.get("site", {}).get("fields", {}))
        # 見出しは文字だけで比べる（検定の問題では、欄に根拠の強調のタグが入ることがある）
        group = _text(fields.get(site["group"], "")).strip() if site.get("group") else ""
        groups.setdefault(group, []).append((n, fields))
    if site.get("group_sort"):  # 見出しの順に並べる（登録年など）。既定は最初に出てきた順
        groups = dict(sorted(groups.items()))

    if titled and site.get("section"):  # 1ページに複数の型を載せるときの、まとまりの見出し
        title = f'<h2 class="st-sec">{html.escape(site["section"])}</h2>'
        index.append(title)
        entries.append(title)
    for g, (group, members) in enumerate(groups.items(), g):
        head = f'<h2 class="st-gh" id="g-{g}">{html.escape(group)}<span>{len(members)}</span></h2>' if group else ""
        if site.get("index"):
            items = "".join(
                f'<a class="ix" href="#{html.escape(str(n["id"]))}" data-k="{_key(f, search)}"'
                f'{" style=\"" + n["site"]["style"] + "\"" if n.get("site", {}).get("style") else ""}>'
                f'{deck.render(site["index"], f)}</a>' for n, f in members)
            index.append(f'<div class="st-grp">{head.replace(" id=", " data-id=")}<div class="ix-list">{items}</div></div>')
        else:
            index.append(f'<a class="ix ix-g" href="#g-{g}" data-k="{html.escape(group.lower(), quote=True)}">'
                         f'{html.escape(group)}<span>{len(members)}</span></a>')
        cards = []
        for n, f in members:
            nid = html.escape(str(n["id"]))
            if quiz:
                # 問い方が科目ごとに分かれている型では、そのノートのカードになる問い方を使う
                t = next((t for t in config["templates"] if deck.render(t["front_html"], f).strip()),
                         config["templates"][0])
                f = dict(f, Card=t["name"])
                cards.append(
                    f'<section class="st-entry sq" id="{nid}" data-k="{_key(f, search)}">'
                    f'<div class="sq-id">{nid}</div>'
                    f'<div class="card"><div class="sq-front">{deck.render(t["front_html"], f)}</div></div>'
                    f'<button class="sq-show" type="button">答えを見る</button>'
                    f'<template>{deck.render(deck.back_html(config, t), f)}</template></section>')
            else:
                cards.append(f'<section class="st-entry" id="{nid}" data-k="{_key(f, search)}">'
                             f'<div class="card">{deck.render(config["back_html"], f)}</div></section>')
        entries.append(f'<div class="st-grp">{head}{"".join(cards)}</div>')
    return g + 1 if groups else g


def metas():
    return sorted((json.loads(p.read_text(encoding="utf-8")) for p in SITE_DIR.glob("*/meta.json")),
                  key=lambda m: m.get("order", 99))


def write_digests(path):
    """デッキの中身の指紋の表 {slug: digest}（release.sh がリリースに添える）。"""
    path.write_text(json.dumps({m["slug"]: m.get("digest", "") for m in metas()}, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    return path


def _gh(*args):
    try:
        r = subprocess.run(["gh", *args], cwd=ROOT, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def changes(tag, ms):
    """前の版から変わったデッキ。({slug: "更新" か "新規"}, 前の版のタグ)。前の版が分からなければ ({}, "")。"""
    out = _gh("release", "list", "--limit", "10", "--json", "tagName", "-q", ".[].tagName")
    tags = [t for t in (out or "").split() if t != tag]
    if not tags:
        return {}, ""
    prev = tags[0]
    marks = {}
    old = _gh("release", "download", prev, "-p", "digests.json", "-O", "-")
    if old:
        old = json.loads(old)
        for m in ms:
            if m["slug"] not in old:
                marks[m["slug"]] = "新規"
            elif old[m["slug"]] != m.get("digest"):
                marks[m["slug"]] = "更新"
        return marks, prev
    # 前の版に指紋の表が無い（2026-12-23 より前の版）: そのタグからの decks/<デッキ>/ の git の差分で決める
    git = ["git", "-C", str(ROOT)]
    if subprocess.run(git + ["rev-parse", "-q", "--verify", f"refs/tags/{prev}"], capture_output=True).returncode:
        subprocess.run(git + ["fetch", "-q", "origin", f"refs/tags/{prev}:refs/tags/{prev}"], capture_output=True)
    dirs = {}   # slug → デッキのフォルダ（deck.toml などの [site] から）
    for path in (ROOT / "decks").glob("*/*.toml"):
        slug = tomllib.loads(path.read_text(encoding="utf-8")).get("site", {}).get("slug")
        if slug:
            dirs.setdefault(slug, path.parent.name)
    for m in ms:
        name = m.get("dir") or dirs.get(m["slug"])
        if not name:
            continue
        d = f"decks/{name}"
        existed = subprocess.run(git + ["cat-file", "-e", f"{prev}:{d}"], capture_output=True).returncode == 0
        if not existed:
            marks[m["slug"]] = "新規"
            continue
        diff = subprocess.run(git + ["diff", "--quiet", prev, "HEAD", "--", d], capture_output=True)
        if diff.returncode == 1:
            marks[m["slug"]] = "更新"
    return marks, prev


def write_index():
    """トップページ。デッキの一覧は、できているデッキのページ（meta.json）から作る。"""
    copy_assets()
    ms = metas()
    repo, tag = repo_url(), release_tag()
    marks, prev = changes(tag, ms)
    badge = {s: f' <span class="tp-mark{" new" if k == "新規" else ""}" title="{html.escape(prev)} から'
                f'{"足したデッキ" if k == "新規" else "中身が変わったデッキ"}">{k}</span>' for s, k in marks.items()}
    note = (f'<p class="tp-marks">「<span class="tp-mark">更新</span>」は前の版（{html.escape(prev)}）から中身が変わったデッキ、'
            f'「<span class="tp-mark new">新規</span>」は前の版の後に足したデッキです。</p>') if marks else ""
    cards = "".join(f"""<article class="tp-deck">
  <h2><a href="{m["slug"]}/">{html.escape(m["name"])}</a>{badge.get(m["slug"], "")}</h2>
  <p class="tp-n">{m["notes"]} ノート・{m["cards"]} カード</p>
  <p class="tp-act"><a class="st-btn" href="{m["slug"]}/">中身を見る</a>
  <a class="st-btn sub" href="{apkg_url(m["output"])}">.apkg（{m["size"]}）</a></p>
</article>""" for m in ms)
    body = f"""<main class="st-main">
<div class="st-head">
  <h1>{SITE_NAME}</h1>
  <p class="st-lead">丸暗記したいものを、生データから自動で <a href="https://apps.ankiweb.net/">Anki</a> のデッキにしています。
  1件が1枚のスライドで、問い方（写真→名前、国旗→国名など）ごとにカードになります。このサイトでは、デッキの中身をそのまま見られます。</p>
  <p class="st-status">どのデッキも試作版です。名前や説明に、公式の資料と照らし合わせていない AI の下書きを含みます。</p>
</div>
{note}<div class="tp-decks">{cards}</div>
<section class="tp-sec">
  <h2>使い方</h2>
  <ul>
    <li>.apkg を Anki（PC・スマホ）で開くと取り込めます。画像も入っています。</li>
    <li>カードは問い方ごとのサブデッキに分かれます。親のデッキを選ぶと全部まとめて、サブデッキを選ぶとその問い方だけ学習できます。</li>
    <li>新しい版を取り込み直しても、同じカードが上書きされ、学習の記録は残ります。</li>
    <li>配っている版: <a href="{repo}/releases">{html.escape(tag) if tag else "Releases"}</a></li>
  </ul>
</section>
<section class="tp-sec">
  <h2>データの出どころと権利</h2>
  <ul>
    <li>遺産の登録年・登録基準・座標: ユネスコ世界遺産センターの公開データ</li>
    <li>遺産の写真・国旗・市町村章・美術作品の画像: Wikimedia Commons。作者とライセンスは各スライドの下と、リポジトリの <code>decks/*/credits.tsv</code> にあります。</li>
    <li>地図: Natural Earth（パブリックドメイン）</li>
    <li>国の基本情報: ウィキペディア日本語版、世界銀行、Wikidata</li>
    <li>元素の数値と分類: PubChem の周期表データ</li>
    <li>美術作品の一覧と作品名・作者・年・所蔵先: Wikidata</li>
    <li>市町村の名前・読み・人口: 総務省。面積: 国土地理院。市町村章と制定の日付: ウィキペディア日本語版、Wikidata。地図: 「国土数値情報（行政区域データ）」（国土交通省）をスマートニュース メディア研究所が加工したものを使って作成</li>
    <li>台湾・パレスチナ・コソボなどは、国境データが独立した形と国コードを持つので含めています。政治的な見解を示す意図はありません。</li>
  </ul>
</section>
</main>"""
    out = SITE_DIR / "index.html"
    out.write_text(page(SITE_NAME, body), encoding="utf-8")
    return out
