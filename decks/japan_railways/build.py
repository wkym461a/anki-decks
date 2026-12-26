"""日本の鉄道デッキを作る。

    .venv/bin/python decks/japan_railways/build.py            # 足りない地図だけ描いて .apkg を作る
    .venv/bin/python decks/japan_railways/build.py --maps     # 地図をすべて描き直す
    .venv/bin/python decks/japan_railways/build.py --only 東海道新幹線,新宿   # 一部だけ（見た目の確認用。路線名・駅名）
    .venv/bin/python decks/japan_railways/build.py --jobs 8   # 地図を描く並列の数

生データ: lines.tsv・stations.tsv（sync.py が作る）、cache/japan_railways/geo.pkl（路線の形と全駅の位置。sync.py が作る）、
templates/（カードの HTML）。路線のノートは deck.toml、主要駅のノートは stations.toml の型。
"""
import argparse
import hashlib
import html
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(DECK_DIR))
from ankigen import data, deck  # noqa: E402

MEDIA = DECK_DIR / "media"
# 選んだ理由。スライドの札と、Anki のタグ「選出::…」になる
REASON_LABEL = {"起終点": "起終点", "乗換": "乗換駅", "高速": "高速鉄道駅", "乗降客数": "乗降客数TOP100"}
REGIONS = {
    "北海道": ["北海道"],
    "東北": ["青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県"],
    "関東": ["茨城県", "栃木県", "群馬県", "埼玉県", "千葉県", "東京都", "神奈川県"],
    "中部": ["新潟県", "富山県", "石川県", "福井県", "山梨県", "長野県", "岐阜県", "静岡県", "愛知県"],
    "近畿": ["三重県", "滋賀県", "京都府", "大阪府", "兵庫県", "奈良県", "和歌山県"],
    "中国": ["鳥取県", "島根県", "岡山県", "広島県", "山口県"],
    "四国": ["徳島県", "香川県", "愛媛県", "高知県"],
    "九州・沖縄": ["福岡県", "佐賀県", "長崎県", "熊本県", "大分県", "宮崎県", "鹿児島県", "沖縄県"],
}
REGION_OF = {p: r for r, ps in REGIONS.items() for p in ps}
SOURCE = ("地図・路線・駅: 国土数値情報（鉄道データ 2025年、行政区域）。陰影は Mapzen Terrain Tiles　"
          "起点・終点: ウィキペディア日本語版の各路線の記事　乗換・駅番号: ウィキペディア日本語版の各駅の記事　乗降客数: 国土数値情報（駅別乗降客数 2024年度）　"
          "駅名標・駅番号の札: 実物の図案をまねて自作　会社・路線のアイコン: Wikimedia Commons ほか（作者の表示が要るもの・引用は下に）")


def bullets(items):
    if len(items) <= 1:
        return "".join(items)
    return '<ul class="flag-list">' + "".join(f'<li><span class="flag-item">{t}</span></li>' for t in items) + "</ul>"


def all_list(names, majors, icon=lambda n: ""):
    """全駅の箇条書き（主要駅は太字）。名前は「○○駅」（会社名・都道府県は付けない。2026-12-25 に利用者の指示）。
    icon(駅名) は名前の後ろに付ける駅番号の札など。"""
    # 名前が「駅」で終わる駅も「駅」を付ける（正式な名前が「湖遊館新駅駅」「福井駅駅」（福井鉄道）のため）
    items = [(f"<b>{html.escape(n)}駅</b>" if n in majors else f"{html.escape(n)}駅") + icon(n + "駅") for n in names]
    if not items:
        return ""
    return '<ul class="station-list">' + "".join(f"<li>{t}</li>" for t in items) + "</ul>"


def people(n):
    n = int(n)
    if n >= 10_000:
        return f"約{n / 10_000:,.1f}万人".replace(".0万", "万")
    return f"{n:,}人"


def file_key(text):
    return hashlib.sha1(text.encode()).hexdigest()[:10]


def draw_job(job):
    import draw
    kind = job[0]
    if kind == "line":
        _, lid, start, end, majors, quiz, answer, name, all_majors = job
        draw.render_line(lid, start, end, majors, quiz, answer, name, all_majors)
    else:
        _, lon, lat, name, pref, others, quiz, answer = job
        draw.render_station(lon, lat, name, pref, others, quiz, answer)
    return job[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true", help="地図をすべて描き直す")
    ap.add_argument("--only", default="", help="この路線名・駅名だけ作る（カンマ区切り）")
    ap.add_argument("--jobs", type=int, default=10)
    args = ap.parse_args()
    only = {c.strip() for c in args.only.split(",") if c.strip()}

    config = deck.load_config(DECK_DIR)
    sconfig = deck.load_config(DECK_DIR, "stations.toml")
    if only:
        config["output"] = sconfig["output"] = "sample-" + config["output"]
    MEDIA.mkdir(exist_ok=True)
    import pandas as pd
    geo = pd.read_pickle(ROOT / "cache" / "japan_railways" / "geo.pkl")
    lines = data.read_tsv(DECK_DIR / "lines.tsv")
    stations = {r["id"]: r for r in data.read_tsv(DECK_DIR / "stations.tsv")}
    line_name = {r["id"]: r["name"] for r in lines}
    pt = {s: (r["name"] + "駅", float(r["lon"]), float(r["lat"])) for s, r in stations.items()}
    on_line = {}
    for s, r in stations.items():
        for lid in r["lines"].split("|"):
            on_line.setdefault(lid, []).append(s)

    jobs, line_notes, station_notes = [], [], []
    import draw
    import icons as ic
    lines_by_id = {r["id"]: r for r in lines}
    icons = ic.Icons(stations, lines_by_id)
    all_majors = [pt[s] for s in stations]
    major_names = {r["name"] for r in stations.values()}
    for r in lines:
        lid = r["id"]
        if only and r["line"] not in only and r["name"] not in only:
            continue
        start, end = stations[r["start"]], stations[r["end"]]
        k = file_key(lid)
        quiz, answer = f"rail_line_{k}_quiz.webp", f"rail_line_{k}_map.webp"
        sx, sy = pt[r["start"]][1:]
        majors = sorted(on_line.get(lid, []), key=lambda s: math.hypot(pt[s][1] - sx, pt[s][2] - sy))
        if args.maps or not all((MEDIA / f).exists() for f in (quiz, answer)):
            jobs.append(("line", lid, pt[r["start"]], pt[r["end"]], [pt[s] for s in majors],
                         str(MEDIA / quiz), str(MEDIA / answer), r["name"], all_majors))
        loop = r["start"] == r["end"]
        icons.begin()
        n_st = len({n for n, _, _ in geo["stations"].get(lid, [])})
        fields = {
            "ID": lid,
            "Name": html.escape(r["name"]),
            "Kind": r["kind"],
            "Start": html.escape(start["label"]),
            "End": "" if loop else html.escape(end["label"]),
            "Loop": "1" if loop else "",
            "Stations": f"{n_st}駅" if n_st else "",
            "Majors": bullets([html.escape(pt[s][0]) + icons.station_icons(s, cur=lid) for s in majors]),
            "MapQuiz": deck.img(quiz),
            "MapAnswer": deck.img(answer),
            "Region": REGION_OF.get(start["pref"], ""),
            "Source": SOURCE,
            # その路線の全駅（起点から順。主要駅は太字。2026-12-24 に利用者の指示）
            "AllStations": all_list(draw.station_order(lid, pt[r["start"]], pt[r["end"]]), {pt[s][0][:-1] for s in majors},
                                    lambda n: icons.line_station(n, lid)),
            # 裏面のアイコン（2026-12-26 に足した）: 見出しの会社・路線アイコン、起点・終点の駅番号の札、アイコンの出どころ
            "TitleIcons": icons.line_title(lid),
            "StartIcons": icons.station_icons(r["start"], cur=lid),
            "EndIcons": "" if loop else icons.station_icons(r["end"], cur=lid),
        }
        fields["IconCredits"] = icons.credits_text()
        tags = [r["kind"], REGION_OF.get(start["pref"], "").replace("・", "_")]
        line_notes.append({"id": lid, "fields": fields, "tags": tags, "media": [MEDIA / quiz, MEDIA / answer] + list(dict.fromkeys(icons.used))})

    others = [pt[s] for s in stations]
    for s, r in stations.items():
        if only and r["name"] not in only and r["label"] not in only:
            continue
        quiz, answer = f"rail_station_{s}_quiz.webp", f"rail_station_{s}_map.webp"
        if args.maps or not all((MEDIA / f).exists() for f in (quiz, answer)):
            jobs.append(("station", float(r["lon"]), float(r["lat"]), r["name"] + "駅", r["pref"], others,
                         str(MEDIA / quiz), str(MEDIA / answer)))
        reasons = [x for x in REASON_LABEL if x in r["reasons"].split(",")]
        icons.begin()
        def transfer(lab):
            return html.escape(lab) + "".join(icons.station_icons(x, partners=False) for x in icons.by_label.get(lab, []))
        pax = ""
        if r["pax"]:
            rank = f'。全国{r["pax_rank"]}位' if r["pax_rank"] else ""
            pax = f'{people(r["pax"])}<span class="s-small">（1日あたり。乗り入れる会社の合計。2024年度{rank}）</span>'
        fields = {
            "ID": s,
            "Name": html.escape(r["label"]),
            "Reasons": "".join(f'<span class="tag">{REASON_LABEL[x]}</span>' for x in reasons),
            "Lines": bullets([icons.line_title(x) + html.escape(line_name[x]) for x in r["lines"].split("|") if x in line_name]),
            "Passengers": pax,
            "MapQuiz": deck.img(quiz),
            "MapAnswer": deck.img(answer),
            "Region": REGION_OF.get(r["pref"], ""),
            "Source": SOURCE,
            # 駅の記事の「乗換」の欄で乗り換えられるとされる、名前の違うほかの駅など（2026-12-23 に足した）
            "Transfers": bullets([transfer(x) for x in r.get("transfer", "").split("|") if x]),
            # 裏面（2026-12-26 に足した）: 駅名の後ろの駅番号の札（乗り換え先は薄く）、路線ごとの駅名標、アイコンの出どころ
            "NumIcons": icons.station_icons(s),
            "Signs": icons.signs_html(s),
        }
        fields["IconCredits"] = icons.credits_text()
        tags = [f"選出::{REASON_LABEL[x]}" for x in reasons] + [REGION_OF.get(r["pref"], "").replace("・", "_")]
        station_notes.append({"id": s, "fields": fields, "tags": tags, "media": [MEDIA / quiz, MEDIA / answer] + list(dict.fromkeys(icons.used))})

    if jobs:
        print(f"地図 {len(jobs)} 件を描く")
        with ProcessPoolExecutor(max_workers=args.jobs) as ex:
            for i, _ in enumerate(ex.map(draw_job, jobs, chunksize=4), 1):
                if i % 50 == 0:
                    print(f"  {i}/{len(jobs)}", flush=True)
    n = icons.render(jobs=min(args.jobs, 3))
    if n:
        print(f"駅名標・駅番号の札 {n} 枚を描いた")
    order = list(REGIONS)
    line_notes.sort(key=lambda n: order.index(n["fields"]["Region"]) if n["fields"]["Region"] in order else 99)
    station_notes.sort(key=lambda n: order.index(n["fields"]["Region"]) if n["fields"]["Region"] in order else 99)
    deck.build(config, line_notes, [(sconfig, station_notes)])


if __name__ == "__main__":
    main()
