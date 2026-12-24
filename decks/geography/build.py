"""自然地理のデッキを作る（世界と日本）。

    .venv/bin/python decks/geography/build.py               # デッキを作る（無い地図だけ描く）
    .venv/bin/python decks/geography/build.py --maps        # 地図をすべて描き直す
    .venv/bin/python decks/geography/build.py --only id,id  # その ID の地図だけ描き直す

1つの地物が1ノート（features.tsv の1行。一覧は sync.py が作る）。カードは2種類:
    地図    赤で示した地図 → 名称
    所在地  名称 → 地域（東アジア など）。国に属するものは国も、日本のものは都道府県も答える（大陸と大洋には作らない）
"""
import argparse
import multiprocessing
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DECK_DIR))

from ankigen import data, deck, divisions, flags  # noqa: E402

MEDIA = DECK_DIR / "media"
SOURCE = ("衛星画像: NASA Earth Observatory（Blue Marble Next Generation）　地物の形と国境: Natural Earth　"
          "地域と所在国: 国境データと重ねて機械的に出したもの（海などの地域は AI が書いたもの）　"
          "アメリカの州・中国の省など・イギリスの4つの国: 区分の境（Natural Earth）と重ねて機械的に出したもの")
SOURCE_JP = ("衛星画像: NASA Earth Observatory（Blue Marble Next Generation）　位置: 日本語版ウィキペディア・Wikidata　"
             "川の線、湖・湾の面: © OpenStreetMap contributors　海岸線・県境: 国土数値情報（行政区域）　"
             "標高: Mapzen Terrain Tiles（JAXA AW3D30 など）　範囲は機械的に出しためやす　都道府県: AI が書いたもの（未確認）")
_prefs = None
_names = None
DIVISION_COUNTRIES = {v: k for k, v in divisions.COUNTRIES.items()}   # 州・省などまで答える国の日本語名: コード
MAX_STATES = 6   # これより多くの州などにまたがるものは、州などを問わない（日本の地物の都道府県と同じ。7つ以上は空）
# 州の境と重ねて機械的に出した州の手直し（1:5000万の形が粗く、隣の州にはみ出るもの）
STATES_FIX = {
    "ne1159103741": "アリゾナ州",                       # グランド・キャニオン（ユタ州にはかからない）
    "ne1159117183": "ニューヨーク州、ニュージャージー州",  # ハドソン川（下流はニュージャージー州との境）
    "ne1159103479": "グアム",                           # グアム島（州ではないが、どの行政区分かを答える）
    "ne1159103867": "プエルトリコ自治連邦区",             # 大アンティル諸島のアメリカの部分
    # 中国・イギリス（2026-12-23 に足した）
    "ne1159105715": "チベット自治区",                     # エベレスト（国境の上の点で、どの区分の形にも入らない）
    "x-jengish-chokusu": "新疆ウイグル自治区",            # ポベーダ山（同じく国境の上）
    "ne1159114015": "江西省",                             # 鄱陽湖（岸の帯が隣の省にはみ出る）
    "ne1159104601": "イングランド、スコットランド、ウェールズ、北アイルランド",   # ブリテン諸島（アイルランド島の北も）
    "ne1159103569": "山西省、河北省、河南省",               # 太行山脈（内モンゴル自治区にはかからない）
}


def division_countries(row):
    """地物の所在国のうち、州・省などまで答える国（アメリカ・中国・イギリス）のコード。「イギリス（フォークランド諸島）」の
    ような海外領土の書き方は除く。"""
    countries = row["countries_fix"] or row["countries"]
    return [DIVISION_COUNTRIES[c] for c in countries.split("、") if c in DIVISION_COUNTRIES]


def us_states(row):
    """アメリカ・中国・イギリスにある地物の州・省など・4つの国（「、」区切り。2026-12-23 に利用者の求めで足した）。
    区分の境と重ねて機械的に出す。湖は岸の区分、川は流域ではなく流れが通る区分（境を流れる川は両側）。
    MAX_STATES より多ければ空。"""
    from shapely.geometry import Point
    import sync
    if row["id"] in STATES_FIX:
        return STATES_FIX[row["id"]]
    if row["shape"] == "point":
        g = Point(float(row["lon"]), float(row["lat"]))
    else:
        g, _ = sync.geometry(row["layer"], row["ne"].split("|"))
    found = []
    for c in division_countries(row):
        if row["kind"] == "湖":
            found += divisions.within(g.buffer(0.08).difference(g), c, 0.01)
        elif row["shape"] == "line":
            found += divisions.within(g.buffer(0.04), c, 0.02)
        else:
            found += divisions.within(g, c, 0.03)
    return "、".join(found) if len(found) <= MAX_STATES else ""


def us_state_shapes(row):
    """答えの面の地図に名前を出す州の (名前, 形)。"""
    names = us_states(row) if division_countries(row) or row["id"] in STATES_FIX else ""
    return [(n, divisions.shape(n)) for n in names.split("、") if n]


# 「山・低地点」のような2つの分類をまとめた分類の、名前の終わりで決まる言葉（問いの文「この山がある地域・国はどこ？」用）
KIND_SUFFIX = {
    "半島・地峡": (("半島", "半島"), ("地峡", "地峡")),
    "平野・低地": (("平野", "平野"), ("平原", "平野"), ("低地", "低地")),
    "盆地・谷": (("盆地", "盆地"), ("谷", "谷"), ("キャニオン", "谷")),
    "高原・台地": (("高原", "高原"), ("高地", "高原"), ("台地", "台地"), ("台", "台地")),
    "海峡・運河": (("海峡", "海峡"), ("水道", "海峡"), ("瀬戸", "海峡"), ("運河", "運河")),
    "岬・海岸": (("岬", "岬"), ("崎", "岬"), ("埼", "岬"), ("碕", "岬"), ("海岸", "海岸"), ("浜", "海岸")),
}


# 名前の終わりで決まらないものを手で（id: 言葉）
KIND_WORD_FIX = {
    "ne1159104239": "半島",       # アフリカの角
    "ne1159104315": "草原",       # カザフステップ
    "ne1159104319": "平原",       # グレートプレーンズ
    "ne1159104207": "草原",       # サヘル
    "ne1159104217": "平原",       # グランチャコ
    "ne1159104219": "草原",       # リャノ
    "ne1159104221": "草原",       # パンパ
    "ne1159104101": "湿原",       # パンタナル
    "ne1159103505": "三角州",     # ナイル川デルタ
    "ne1159103987": "三角州",     # メコンデルタ
    "ne1159103515": "三角州",     # ガンジスデルタ
    "ne1159103975": "三角州",     # ミシシッピデルタ
    "ne1159103977": "三角州",     # ニジェールデルタ
    "ne1159104115": "平野",       # メソポタミア
    "ne1159104161": "盆地",       # グレートベースン
    "ne1159103991": "地溝帯",     # 大地溝帯
    "ne1159103751": "谷",         # セントラルヴァレー
    "ne1159104045": "高原",       # アルティプラーノ
    "ne1159104351": "高原",       # シベリア（中央シベリア高原）
    "ne1159104261": "高原",       # パタゴニア
    "jp-84f88641": "湿原",        # 釧路湿原
    "jp-959ce29a": "扇状地",      # 那須野が原
    "jp-1a174e19": "台地",        # 三方原
    "jp-2e6f5a36": "高原",        # 美ヶ原
    "jp-705598bd": "高原",        # 霧ヶ峰
    "jp-e645fc33": "台地",        # 四国カルスト
    "jp-d199b69a": "台地",        # 笠野原
    "jp-dd5b846a": "海岸",        # 親不知
    "jp-7c9af925": "海岸",        # 東尋坊
    "jp-4f778c91": "砂州",        # 天橋立
    "jp-47026e6e": "砂丘",        # 鳥取砂丘
}


def kind_word(row):
    """問いの文に入れる分類の言葉（2026-12-24 に利用者の指示で、問いを「この〇〇がある地域・国はどこ？」にした）。
    2つの分類をまとめたもの（「山・低地点」）は、その地物に合うほうにする。決まらなければ分類のまま。"""
    kind, name = row["kind"], row["name"]
    if row["id"] in KIND_WORD_FIX:
        return KIND_WORD_FIX[row["id"]]
    if kind == "山・低地点":
        if name.endswith("峠"):
            return "峠"
        return "低地点" if "海面下" in (row.get("size") or "") else "山"
    for suffix, word in KIND_SUFFIX.get(kind, ()):
        if name.endswith(suffix):
            return word
    return kind


def listing(text):
    """「、」区切りを、1つならそのまま、2つ以上なら箇条書きにする。"""
    items = [f'<span class="hl">{t}</span>' for t in text.split("、") if t]
    if len(items) <= 1:
        return "".join(items)
    return '<ul class="flag-list">' + "".join(f"<li>{t}</li>" for t in items) + "</ul>"


def files(row):
    return f'geo_{row["id"]}_q.jpg', f'geo_{row["id"]}_a.jpg'


def draw(row):
    import globe
    import sync
    from shapely.geometry import Point
    q, a = files(row)
    if row["layer"] == "jp":   # 日本の地物は、近くから見た図にして、答えの面に県境と県名を入れる
        geom, _ = sync.jp_geometry(row)
        globe.draw(geom, row["shape"], row["kind"], MEDIA / q, MEDIA / a, _names, prefs=prefectures())
        return row["id"]
    if row["shape"] == "point":
        geom = Point(float(row["lon"]), float(row["lat"]))
    else:
        geom, _ = sync.geometry(row["layer"], row["ne"].split("|"))
    globe.draw(geom, row["shape"], row["kind"], MEDIA / q, MEDIA / a, _names, states=us_state_shapes(row))
    return row["id"]


def prefectures():
    """都道府県の形と名前（市区町村デッキが取ってきた国土数値情報の行政区域を、県ごとにまとめて粗くしたもの）。"""
    global _prefs
    if _prefs is None:
        import geopandas as gpd
        g = gpd.read_file(ROOT / "cache" / "municipalities" / "prefectures.json")
        _prefs = [(n, geom.simplify(0.003)) for n, geom in zip(g["N03_001"], g.geometry)]
    return _prefs


def main():
    global _names
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", action="store_true")
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    only = {c.strip() for c in args.only.split(",") if c.strip()}
    config = deck.load_config(DECK_DIR)
    rows = [r for r in data.read_tsv(DECK_DIR / "features.tsv") if not r["skip"]]
    _names = {r["code"]: r["name_ja"] for r in data.read_tsv(ROOT / "decks" / "countries" / "countries.tsv")}
    _names["aq"] = "南極"
    codes = {name: code for code, name in _names.items()}
    MEDIA.mkdir(exist_ok=True)
    todo = [r for r in rows if (r["id"] in only if only else
                                args.maps or not all((MEDIA / f).exists() for f in files(r)))]
    if todo:
        print(f"地図を描く: {len(todo)} 件")
        with multiprocessing.get_context("fork").Pool(4) as pool:
            for i, _ in enumerate(pool.imap_unordered(draw, todo), 1):
                if i % 50 == 0:
                    print(f"  {i}/{len(todo)}", flush=True)
    notes = []
    for r in rows:
        q, a = files(r)
        countries = r["countries_fix"] or r["countries"]
        area = r["area_fix"] or r["area"]
        states = us_states(r) if division_countries(r) or r["id"] in STATES_FIX else ""
        flagged, icons = [], []   # 国旗＋国名（裏面の「所在国」用）。「フランス（仏領ギアナ）」はフランスの国旗
        for c in [c for c in countries.split("、") if c]:
            icon = flags.icon(MEDIA, codes.get(c.split("（")[0], ""), "geo_flag_")
            if icon:
                icons.append(MEDIA / icon)
            flagged.append(flags.item(c, icon))
        notes.append({
            "id": r["id"],
            "fields": {
                "ID": r["id"], "Name": r["name"], "NameEn": r["name_en"], "Kind": r["kind"],
                "MapQuiz": deck.img(q), "MapAnswer": deck.img(a),
                "Countries": countries, "Size": r["size"], "Source": SOURCE_JP if r["layer"] == "jp" else SOURCE,
                "AskCountry": "1" if countries else "",
                "CountryFlags": flags.listing(flagged),
                "Area": area, "AreaList": listing(area), "Prefectures": r["prefs"], "PrefList": listing(r["prefs"]),
                "AskPlace": "1" if area else "",
                "States": states, "StateList": listing("、".join(divisions.with_common(x) for x in states.split("、") if x)),
                "KindWord": kind_word(r),
            },
            "media": [MEDIA / q, MEDIA / a] + icons,
            "tags": ["分類::" + r["kind"].replace("・", "_")] + (["日本"] if "日本" == countries else [])
                    + ["地域::" + a for a in area.split("、") if a],
        })
    deck.build(config, notes)


if __name__ == "__main__":
    main()
