"""自然地理の一覧（features.tsv）を作る。世界の地物はこのファイルの表から、日本の地物は japan.tsv から。

    .venv/bin/python decks/geography/sync.py            # features.tsv を作り直す（手で直した列は残す）
    .venv/bin/python decks/geography/sync.py --numbers  # 長さ・面積も Wikidata から取り直す

元は Natural Earth 1:50m の自然地理のデータ（パブリックドメイン。日本語名つき）。重要さの順位だけで選ぶと南極の海岸や
無名に近い山脈が多く混ざるので、載せるものはこのファイルの表（PICK）で名前を挙げて選ぶ。データに無いものは EXTRA に
緯度・経度で足す（海峡・運河・山）。

features.tsv の列:
    id         変えない（カードの学習の記録がこれに付く）
    kind       分類（サブデッキではなく、サイトの見出しとタグに使う）
    name       日本語名（Natural Earth の名前を直したものは PICK の「=」の右）
    shape      poly / line / point
    layer・ne  元のデータの層と日本語名（「|」区切りは合わせて1つにする）
    lon・lat   point の位置
    countries  所在国（国境データと重ねて機械的に出したもの）。countries_fix に書くとそちらを使う
    area       地域（東アジア、西ヨーロッパ など。国連の地理区分にならう）。所在国から機械的に出し、国の無い海などは AREA の表から。
               area_fix に書くとそちらを使う
    prefs      日本の地物の都道府県（japan.tsv と JP_PREFS から。7つ以上にまたがるものは空）
    geo        日本の地物の形（japan.tsv の geo。layer が jp の行）
    size       標高・長さ・面積（山は Natural Earth、ほかは Wikidata）
    skip       1 ならデッキに入れない
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent

import shapely  # noqa: E402
from shapely.geometry import Point  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

from ankigen import data, maps  # noqa: E402

REGIONS, MARINE = "ne_50m_geography_regions_polys", "ne_50m_geography_marine_polys"
POINTS, LAKES, RIVERS = "ne_50m_geography_regions_elevation_points", "ne_50m_lakes", "ne_50m_rivers_lake_centerlines"
COLUMNS = ["id", "kind", "name", "name_en", "shape", "layer", "ne", "lon", "lat", "countries", "countries_fix",
           "size", "wikidata", "skip", "memo", "area", "area_fix", "prefs", "geo"]

# 分類 → (層, 名前の並び)。「元の名前=デッキでの名前」。「a|b」は合わせて1つの形にする（デッキでの名前は必ず付ける）
PICK = [
    ("大陸", REGIONS, "アジア ヨーロッパ アフリカ=アフリカ大陸 北アメリカ=北アメリカ大陸 南アメリカ=南アメリカ大陸 "
                      "オーストラリア大陸 南極大陸"),
    ("大洋", MARINE, "太平洋 大西洋 インド洋 北極海 南極海"),
    ("半島・地峡", REGIONS,
     "インド亜大陸=インド半島 スカンディナヴィア=スカンディナヴィア半島 東南アジア本土=インドシナ半島 アラビア半島 南極半島 "
     "タイミル半島 ヤマル半島 カムチャツカ半島 マレー半島 アフリカの角 バルカン半島 イベリア半島 アナトリア半島 ユトランド半島 "
     "ヨーク岬半島 アーネム・ランド=アーネムランド半島 クリミア半島 コラ半島 バハ・カリフォルニア半島=カリフォルニア半島 "
     "ユカタン半島 アラスカ半島 フロリダ州=フロリダ半島 山東半島 朝鮮半島 遼東半島 チュクチ半島 ラブラドール地方=ラブラドル半島 "
     "パナマ地峡 テワンテペク地峡 クラ地峡"),
    ("島", REGIONS,
     "グリーンランド アイスランド=アイスランド島 マダガスカル島 セイロン島 タスマニア島 ニューギニア島 ボルネオ島 スマトラ島 "
     "本州 アイルランド島 グレートブリテン島 南島=ニュージーランド南島 北島=ニュージーランド北島 ティエラ・デル・フエゴ=フエゴ島 "
     "バンクーバー島 ビクトリア島 エルズミーア島 バフィン島 ニューファンドランド島 スラウェシ島 ジャワ島 ミンダナオ=ミンダナオ島 "
     "ルソン=ルソン島 台湾=台湾島 九州 四国 北海道 樺太=サハリン（樺太） サルデーニャ州=サルデーニャ島 コルシカ島 シチリア島 "
     "海南島 キプロス島 キューバ島 イスパニョーラ島 ジャマイカ=ジャマイカ島 ティモール島 ハワイ島 沖縄本島 タヒチ島 グアム=グアム島"),
    ("諸島", REGIONS,
     "メラネシア ミクロネシア ポリネシア マレー諸島 西インド諸島 ハワイ諸島 カロリン諸島 大スンダ列島 フィリピン=フィリピン諸島 "
     "日本=日本列島 北極諸島=カナダ北極諸島 ブリテン諸島 アンダマン諸島 ニコバル諸島 モルッカ諸島 アリューシャン列島 "
     "ソロモン諸島 マーシャル諸島 琉球諸島 ビスマルク諸島 マスカリン諸島 コモロ諸島 セーシェル=セーシェル諸島 フォークランド諸島 "
     "スヴァールバル諸島 ノヴァヤゼムリャ バレアレス諸島 小スンダ列島 南沙諸島 大アンティル諸島 小アンティル諸島 バハマ諸島 "
     "アゾレス諸島 千島列島 フィジー=フィジー諸島 カナリア諸島 カーボベルデ=カーボベルデ諸島 トゥアモトゥ諸島"),
    ("砂漠", REGIONS,
     "サハラ砂漠 ゴビ砂漠 ルブアルハリ砂漠 カラハリ砂漠 ナミブ砂漠 リビア砂漠 ヌビア砂漠 グレートサンディ砂漠=グレートサンディー砂漠 "
     "グレートビクトリア砂漠 ギブソン砂漠 タール砂漠 シリア砂漠 カラクム砂漠 キジルクム砂漠 アタカマ砂漠 タクラマカン砂漠 "
     "ソノラ砂漠 チワワ砂漠 ルート砂漠"),
    ("平野・低地", REGIONS,
     "華北平原 カザフステップ 北ヨーロッパ平野 グレートプレーンズ 東北平原 トゥラン低地 サヘル川=サヘル 大西洋海岸平野 "
     "中央低地=中央平原 グランチャコ リャノ パンパ ヒンドスタン平野 ナラボー平原 西シベリア平原=西シベリア低地 カスピ海沿岸低地 "
     "北シベリア低地 パンタナル ナイル川デルタ メコンデルタ ガンジスデルタ ミシシッピ川三角地帯=ミシシッピデルタ "
     "ニジェール・デルタ=ニジェールデルタ メソポタミア"),
    ("盆地・谷", REGIONS,
     "コンゴ盆地 アマゾン盆地 グレートベースン グレートアーテジアン盆地=大鑽井盆地 マレー・ダーリング盆地 四川盆地 タリム盆地 "
     "ジュンガル盆地 ツァイダム盆地 フェルガナ盆地 大地溝帯 グランド・キャニオン カリフォルニアセントラルヴァレー=セントラルヴァレー"),
    ("高原・台地", REGIONS,
     "チベット高原 ブラジル高原 中央シベリア高原 モンゴル高原 デカン高原 プラナウト・ド・マト・グロッソ=マトグロッソ高原 "
     "西部高原=オーストラリア西部台地 中央ロシア高地 雲貴高原 コーラート台地 シャン丘陵=シャン高原 コロラド高原 "
     "コロンビア川台地=コロンビア高原 アルティプラニシエ・メヒカーナ高原=メキシコ高原 アルティプラーノ ギアナ高地 カタンガ高原 "
     "プトラナ台地 黄土高原 カザフ高地 オザーク高原 アダマワ高地 キンバリー台地 エチオピア高原 パミール高原 "
     "シベリア パタゴニア"),
    ("山脈", REGIONS,
     "グレートディヴァイディング山脈 アルプス山脈 天山山脈 ウラル山脈 コーカサス山脈 ヒマラヤ山脈 アンデス山脈 ロッキー山脈 "
     "南極横断山脈 ザグロス山脈 アルタイ山脈 大興安嶺山脈 スタノヴォイ山脈 アンナン山脈 ヒンドゥークシュ山脈 カラコルム山脈 "
     "崑崙山脈 アトラス山脈 アパラチア山脈 ブルックス山脈 コースト山脈=海岸山脈（カナダ） カスケード山脈 アラスカ山脈 "
     "ドラケンスバーグ山脈 ティベスティ山地 ホガール山地=アハガル山地 シホテアリニ山脈 ベルホヤンスク山脈 祁連山脈 西ガーツ山脈 "
     "東ガーツ山脈 ヴィンディヤ山脈 スカンディナヴィア山脈 カルパティア山脈 アペニン山脈 ピレネー山脈 シエラネバダ山脈 "
     "シエラ・マドレ・オクシデンタル=西シエラマドレ山脈 東シエラマドレ山脈 マッケンジー山脈 南アルプス山脈=サザンアルプス山脈 "
     "小興安嶺山脈 東方サヤン山脈=東サヤン山脈 ヤブロノヴイ山脈 南嶺山脈 アルチン山脈=アルティン山脈 ヒジャーズ山地 "
     "エルブルス山=エルブールズ山脈 秦嶺山脈 太行山脈 アラカン山脈 ポントス山脈 バルカン山脈 ディナル・アルプス山脈 "
     "カンタブリア山脈 チェルスキー山脈 コリマ・レンジ=コリマ山脈 ニューギニア高地 小コーカサス山脈 陰山山脈 ハンガイ山脈 "
     "西サヤン山脈"),
    ("山・低地点", POINTS,
     "エベレスト キリマンジャロ ヴィンソン・マシフ K2 エルブルス山 デナリ ホイットニー山 コジオスコ=コジアスコ山 アコンカグア "
     "モンブラン ケニア山 スタンリー山 クリュチェフスカヤ山 イスモイル・ソモニ峰 キナバル山 プンチャック・ジャヤ チンボラソ "
     "ミニヤコンカ ダウラギリ カイラス山 ベルーハ山 シャスタ山 ツブカル山 ラス・ダシャン山 ナンダ・デヴィ山 エルバート山 "
     "ミッチェル山 カイバル峠 デスヴァレー トルファン盆地 カッターラ低地"),
    ("海", MARINE,
     "地中海 黒海 紅海 カリブ海 アラビア海 南シナ海 東シナ海 日本海 オホーツク海 ベーリング海 フィリピン海 タスマン海 珊瑚海 "
     "ボーフォート海 ラブラドル海 ウェッデル海 ロス海 セレベス海 スールー海 ノルウェー海 グリーンランド海 バンダ海 バルト海 "
     "バレンツ海 北海 アイリッシュ海 ジャワ海 アンダマン海 黄海 チュクチ海 アラフラ海 ティモール海 カラ海 ラプテフ海 "
     "サルガッソ海 ティレニア海 白海 アドリア海 イオニア海 瀬戸内海 エーゲ海 渤海 グレート・バリア・リーフ=グレートバリアリーフ"),
    ("湾", MARINE,
     "ベンガル湾 ハドソン湾 バフィン湾 ビスケー湾 カンペチェ湾 メキシコ湾 アラスカ湾 ペルシア湾 ギニア湾 タイランド湾 "
     "グレートオーストラリア湾 アデン湾 オマーン湾 カーペンタリア湾 カリフォルニア湾 ボスニア湾 フィンランド湾 セントローレンス湾 "
     "トンキン湾 ジェームズ湾"),
    ("海峡・運河", MARINE,
     "モザンビーク海峡 イギリス海峡 デービス海峡 ハドソン海峡 フロリダ海峡 マラッカ海峡 マカッサル海峡 "
     "台湾海峡 ジブラルタル海峡 対馬海峡"),
    ("湖", LAKES,
     "スペリオル湖 ヒューロン湖 ミシガン湖 エリー湖 オンタリオ湖 グレートベア湖 グレートスレーブ湖 ウィニペグ湖 アサバスカ湖 "
     "ヴィクトリア湖 タンガニーカ湖 マラウイ湖 トゥルカナ湖 アルバート湖 チャド湖 ヴォルタ湖 カリバ湖 バイカル湖 バルハシ湖 "
     "イシク・クル=イシク湖 ラドガ湖 オネガ湖 ヴェーネルン湖 チチカカ湖 ニカラグア湖 グレートソルト湖 "
     "エア湖北=エーア湖 青海湖 ハンカ湖 オルーミーイェ湖=ウルミア湖 トンレサップ 死海 ヴァン湖 ナセル湖 レマン湖 "
     "鄱陽湖 トレンズ湖 タウポ湖 バラトン湖 ボーデン湖 琵琶湖 キブ湖=キヴ湖 タナ湖 エドワード湖"),
    ("川", RIVERS,
     "ナイル川|白ナイル川=ナイル川 青ナイル川 アマゾン川 長江|金沙江|通天河|沱沱河=長江 ミシシッピ川 ミズーリ川 レナ川 "
     "エーヤワディー川 ブラマプトラ川|ヤルン川=ブラマプトラ川 コンゴ川|ルアラバ川=コンゴ川 ドナウ川 エルティシ川=イルティシ川 "
     "メコン川|ザ川=メコン川 マッケンジー川 パラナ川 アンガラ川 ユーフラテス川 "
     "アムール川 コロンビア川 ダーリング川 マレー川 ガンジス川 黄河 インダス川|センゲ川=インダス川 マデイラ川 ネグロ川 "
     "ニジェール川 オハイオ川 オリノコ川 ヴォルガ川 ユーコン川 ザンベジ川 チグリス川 ドニエプル川 コリマ川 オビ川 エニセイ川 "
     "オレンジ川 ライン川 リオ・グランデ川=リオグランデ川 サルウィン川 セーヌ川 サン・フランシスコ川=サンフランシスコ川 "
     "セネガル川 ウラル川 トカンチンス川 アーカンザス川 スネーク川 ウバンギ川 カサイ川 マグダレナ川 北ドヴィナ川 ペチョラ川 "
     "オーデル川 エルベ川 ロワール川 ローヌ川 ポー川 テムズ川 ドン川 ヴィスワ川 タホ川 コロラド川@-112,36=コロラド川 アムダリヤ川 シルダリヤ川 "
     "紅河 西江 リンポポ川 ヨルダン川 ハドソン川 タリム川 松花江 遼河 シャリ川 ウルグアイ川 "
     "ガロンヌ川 ドニエストル川 エブロ川"),
]

# データに無いもの（分類, 名前, 英語名, 経度, 緯度, 大きさ）。位置は1点で示す
EXTRA = [(k, n, en, lon, lat, f"標高 {e:,} m") for k, (n, en, e, lon, lat) in [
    ("山・低地点", ("富士山", "Mount Fuji", 3776, 138.7274, 35.3606)),
    ("山・低地点", ("カンチェンジュンガ", "Kangchenjunga", 8586, 88.1470, 27.7030)),
    ("山・低地点", ("アララト山", "Mount Ararat", 5137, 44.2983, 39.7019)),
    ("山・低地点", ("ダマーヴァンド山", "Mount Damavand", 5609, 52.1090, 35.9550)),
    ("山・低地点", ("ポベーダ山", "Jengish Chokusu", 7439, 80.1300, 42.0300)),
    ("山・低地点", ("アオラキ／クック山", "Aoraki / Mount Cook", 3724, 170.1420, -43.5950)),
    ("山・低地点", ("白頭山", "Paektu Mountain", 2744, 128.0550, 41.9930)),
    ("山・低地点", ("玉山", "Yu Shan", 3952, 120.9570, 23.4700)),
    ("山・低地点", ("ローガン山", "Mount Logan", 5959, -140.4050, 60.5670)),
    ("山・低地点", ("オリサバ山", "Pico de Orizaba", 5636, -97.2680, 19.0300)),
    ("山・低地点", ("ワスカラン", "Huascarán", 6768, -77.6040, -9.1220)),
    ("山・低地点", ("マウナ・ケア", "Mauna Kea", 4207, -155.4680, 19.8210)),
    ("山・低地点", ("オリンポス山", "Mount Olympus", 2917, 22.3500, 40.0900)),
    ("山・低地点", ("カメルーン山", "Mount Cameroon", 4095, 9.1700, 4.2030)),
    ("山・低地点", ("マッターホルン", "Matterhorn", 4478, 7.6585, 45.9763)),
    ("山・低地点", ("エトナ山", "Mount Etna", 3357, 14.9934, 37.7510)),
    ("山・低地点", ("ヴェズヴィオ山", "Mount Vesuvius", 1281, 14.4260, 40.8210)),
    ("山・低地点", ("コトパクシ山", "Cotopaxi", 5897, -78.4360, -0.6800)),
    ("山・低地点", ("ポポカテペトル山", "Popocatépetl", 5426, -98.6220, 19.0230)),
    ("山・低地点", ("レーニア山", "Mount Rainier", 4392, -121.7603, 46.8523)),
    ("山・低地点", ("ウルル（エアーズロック）", "Uluru", 863, 131.0369, -25.3444)),
]] + [(k, n, en, lon, lat, "") for k, n, en, lon, lat in [
    ("海峡・運河", "ホルムズ海峡", "Strait of Hormuz", 56.45, 26.57),
    ("海峡・運河", "ボスポラス海峡", "Bosporus", 29.07, 41.12),
    ("海峡・運河", "ダーダネルス海峡", "Dardanelles", 26.40, 40.20),
    ("海峡・運河", "ベーリング海峡", "Bering Strait", -168.97, 65.75),
    ("海峡・運河", "ドーバー海峡", "Strait of Dover", 1.50, 51.00),
    ("海峡・運河", "バブ・エル・マンデブ海峡", "Bab-el-Mandeb", 43.33, 12.58),
    ("海峡・運河", "マゼラン海峡", "Strait of Magellan", -70.80, -53.50),
    ("海峡・運河", "トレス海峡", "Torres Strait", 142.20, -10.00),
    ("海峡・運河", "バス海峡", "Bass Strait", 146.00, -39.80),
    ("海峡・運河", "クック海峡", "Cook Strait", 174.50, -41.25),
    ("海峡・運河", "ロンボク海峡", "Lombok Strait", 115.75, -8.60),
    ("海峡・運河", "スンダ海峡", "Sunda Strait", 105.70, -6.00),
    ("海峡・運河", "宗谷海峡", "La Pérouse Strait", 142.00, 45.75),
    ("海峡・運河", "津軽海峡", "Tsugaru Strait", 140.60, 41.50),
    ("海峡・運河", "間宮海峡", "Strait of Tartary", 141.50, 52.00),
    ("海峡・運河", "デンマーク海峡", "Denmark Strait", -27.00, 67.00),
    ("海峡・運河", "ドレーク海峡", "Drake Passage", -64.00, -59.00),
    ("海峡・運河", "ルソン海峡", "Luzon Strait", 121.50, 20.50),
    ("海峡・運河", "スエズ運河", "Suez Canal", 32.35, 30.60),
    ("海峡・運河", "パナマ運河", "Panama Canal", -79.75, 9.10),
    ("海峡・運河", "キール運河", "Kiel Canal", 9.50, 54.20),
]]

# 所在国を問わない分類（海は「所在国」が無い。大陸は国が多すぎる）
NO_COUNTRY = {"大陸", "大洋", "海", "湾"}
STRAIT_POINTS_NO_COUNTRY = True   # 1点で示す海峡も所在国を問わない（運河は問う）


def geometry(layer, names):
    g = maps.layer(layer)
    hit = g[g["name_ja"].isin([n.partition("@")[0] for n in names])]
    if layer == REGIONS or layer == POINTS:
        # 同じ日本語名の別物（シエラネバダ山脈はアメリカとスペイン、西ガーツ山脈は2つ）は、順位の高いほうだけ
        hit = hit.sort_values("scalerank")
        hit = hit[hit["scalerank"] == hit["scalerank"].iloc[0]].iloc[:1] if len(hit) else hit
    if hit.empty:
        return None, None
    if layer in (RIVERS, LAKES):
        # 同じ名前の別の川（ネグロ川、コロラド川など）は、名前ごとに、いちばん長い（広い）1本だけを使う
        keep, first = [], None
        for n in names:
            n, _, at = n.partition("@")   # 「コロラド川@-112,36」は、その経度・緯度に近いものを選ぶ
            same = hit[hit["name_ja"] == n]
            if same.empty:
                continue
            # いちばん長い（広い）部分から始めて、近く（2度以内）にある部分だけを足していく
            ex = same.explode(index_parts=False)
            geoms = [g for _, _, g in sorted(
                ((r, -(g.length if layer == RIVERS else g.area), g) for r, g in zip(ex["scalerank"], ex.geometry)),
                key=lambda t: t[:2])]   # 順位の高いもの、同じなら長いものから
            if at:
                near = Point(*map(float, at.split(",")))
                geoms.sort(key=lambda g: g.distance(near))
            got, rest = geoms[0], geoms[1:]
            grew = True
            while grew and rest:
                grew = False
                for g in list(rest):
                    if g.distance(got) < 2.0:
                        got, grew = got.union(g), True
                        rest.remove(g)
            keep.append(got)
            first = first if first is not None else same.iloc[0]
        return unary_union(keep), first
    return unary_union(list(hit.geometry)), hit.iloc[0]


def countries_of(geom, shape, names_ja):
    """形と重なる国を、重なりの大きい順に返す。"""
    world = maps.world()
    out = []
    probe = geom.buffer(0.05) if shape != "poly" else geom
    total = geom.length if shape == "line" else geom.area
    for code, cg in zip(world[maps.CODE_COL], world.geometry):
        code = (code or "").lower()
        if cg is None or not cg.intersects(probe):
            continue
        if shape == "point":
            share = 1.0
        elif shape == "line":
            share = geom.intersection(cg.buffer(0.05)).length / total
        else:
            inter = geom.intersection(cg).area
            share = inter / total
            if share < 0.02 and inter / cg.area >= 0.5:
                share = 0.02   # 形の中にほぼ収まる小さな国（アルプス山脈のリヒテンシュタインなど）
        if code == "-99" or (code not in names_ja and code != "aq"):
            continue   # 国境データで国コードの無い地域（ソマリランド、北キプロス、係争地など）
        if share >= (0.02 if shape != "point" else 0):
            out.append((-share, names_ja.get(code, "南極" if code == "aq" else code.upper())))
    return "、".join(dict.fromkeys(n for _, n in sorted(out)))


# ---- 地域 ----
# Natural Earth の SUBREGION（国連の地理区分）→ 日本語。オセアニアは1つにまとめる
REGION_JA = {
    "Eastern Asia": "東アジア", "South-Eastern Asia": "東南アジア", "Southern Asia": "南アジア", "Central Asia": "中央アジア",
    "Western Asia": "西アジア", "Northern Europe": "北ヨーロッパ", "Western Europe": "西ヨーロッパ",
    "Eastern Europe": "東ヨーロッパ", "Southern Europe": "南ヨーロッパ", "Northern Africa": "北アフリカ",
    "Western Africa": "西アフリカ", "Middle Africa": "中部アフリカ", "Eastern Africa": "東アフリカ",
    "Southern Africa": "南部アフリカ", "Northern America": "北アメリカ", "Central America": "中央アメリカ",
    "Caribbean": "カリブ海地域", "South America": "南アメリカ", "Australia and New Zealand": "オセアニア",
    "Melanesia": "オセアニア", "Micronesia": "オセアニア", "Polynesia": "オセアニア", "Antarctica": "南極",
}
REGION_BY_CODE = {"ir": "西アジア"}   # 国連の区分では南アジアだが、日本の地理では西アジアに入れる
URAL_LON = 60.0   # ロシアは、ここより東を北アジア、西を東ヨーロッパとする


def areas_of(geom, shape):
    """形と重なる地域を、重なりの大きい順に返す（重なりが全体の1割に満たない地域は入れない）。"""
    from shapely.geometry import box
    world = maps.world()
    probe = geom.buffer(0.05) if shape != "poly" else geom
    total = (geom.length if shape == "line" else geom.area) or 1
    got = {}

    def share(part):
        if shape == "point":
            return 1.0
        if shape == "line":
            return geom.intersection(part.buffer(0.05)).length / total
        return geom.intersection(part).area / total

    for code, sub, cg in zip(world[maps.CODE_COL], world["SUBREGION"], world.geometry):
        code = (code or "").lower()
        if cg is None or not cg.intersects(probe):
            continue
        if code == "ru":
            parts = [("東ヨーロッパ", cg.intersection(box(-30, -90, URAL_LON, 90))),
                     ("北アジア", cg.difference(box(-30, -90, URAL_LON, 90)))]
        else:
            parts = [(REGION_BY_CODE.get(code) or REGION_JA.get(sub), cg)]
        for name, part in parts:
            if name and not part.is_empty and part.intersects(probe):
                got[name] = got.get(name, 0) + share(part)
    if not got:
        return ""
    top = max(got.values())
    keep = sorted(((-v, k) for k, v in got.items() if v >= 0.1 or v == top))
    return "、".join(k for _, k in keep)


# 国の無いもの（海・湾・海峡など）の地域。まわりの陸地の地域を、AI が書いたもの。大洋と大陸には付けない
AREA = {k: v for line in """
地中海=南ヨーロッパ、北アフリカ、西アジア 黒海=東ヨーロッパ、西アジア 紅海=西アジア、北アフリカ、東アフリカ
カリブ海=カリブ海地域、中央アメリカ、南アメリカ アラビア海=南アジア、西アジア 南シナ海=東南アジア、東アジア 東シナ海=東アジア
日本海=東アジア、北アジア オホーツク海=北アジア、東アジア ベーリング海=北アジア、北アメリカ フィリピン海=東アジア、東南アジア
タスマン海=オセアニア 珊瑚海=オセアニア ボーフォート海=北アメリカ ラブラドル海=北アメリカ ウェッデル海=南極 ロス海=南極
セレベス海=東南アジア スールー海=東南アジア ノルウェー海=北ヨーロッパ グリーンランド海=北ヨーロッパ、北アメリカ バンダ海=東南アジア
バルト海=北ヨーロッパ、東ヨーロッパ、西ヨーロッパ バレンツ海=北ヨーロッパ、東ヨーロッパ 北海=北ヨーロッパ、西ヨーロッパ
アイリッシュ海=北ヨーロッパ ジャワ海=東南アジア アンダマン海=東南アジア、南アジア 黄海=東アジア チュクチ海=北アジア、北アメリカ
アラフラ海=オセアニア、東南アジア ティモール海=東南アジア、オセアニア カラ海=北アジア ラプテフ海=北アジア サルガッソ海=大西洋
ティレニア海=南ヨーロッパ 白海=東ヨーロッパ アドリア海=南ヨーロッパ イオニア海=南ヨーロッパ 瀬戸内海=東アジア
エーゲ海=南ヨーロッパ、西アジア 渤海=東アジア グレートバリアリーフ=オセアニア
ベンガル湾=南アジア、東南アジア ハドソン湾=北アメリカ バフィン湾=北アメリカ ビスケー湾=西ヨーロッパ、南ヨーロッパ
カンペチェ湾=中央アメリカ メキシコ湾=北アメリカ、中央アメリカ、カリブ海地域 アラスカ湾=北アメリカ ペルシア湾=西アジア
ギニア湾=西アフリカ、中部アフリカ タイランド湾=東南アジア グレートオーストラリア湾=オセアニア アデン湾=西アジア、東アフリカ
オマーン湾=西アジア カーペンタリア湾=オセアニア カリフォルニア湾=中央アメリカ ボスニア湾=北ヨーロッパ
フィンランド湾=北ヨーロッパ、東ヨーロッパ セントローレンス湾=北アメリカ トンキン湾=東南アジア、東アジア ジェームズ湾=北アメリカ
モザンビーク海峡=東アフリカ イギリス海峡=北ヨーロッパ、西ヨーロッパ デービス海峡=北アメリカ ハドソン海峡=北アメリカ
フロリダ海峡=北アメリカ、カリブ海地域 マラッカ海峡=東南アジア マカッサル海峡=東南アジア 台湾海峡=東アジア
ジブラルタル海峡=南ヨーロッパ、北アフリカ 対馬海峡=東アジア ホルムズ海峡=西アジア ボスポラス海峡=西アジア ダーダネルス海峡=西アジア
ベーリング海峡=北アジア、北アメリカ ドーバー海峡=北ヨーロッパ、西ヨーロッパ バブ・エル・マンデブ海峡=西アジア、東アフリカ
マゼラン海峡=南アメリカ トレス海峡=オセアニア バス海峡=オセアニア クック海峡=オセアニア ロンボク海峡=東南アジア
スンダ海峡=東南アジア 宗谷海峡=東アジア、北アジア 津軽海峡=東アジア 間宮海峡=北アジア デンマーク海峡=北ヨーロッパ、北アメリカ
ドレーク海峡=南アメリカ、南極 ルソン海峡=東アジア、東南アジア
メラネシア=オセアニア ミクロネシア=オセアニア ポリネシア=オセアニア 西インド諸島=カリブ海地域 小アンティル諸島=カリブ海地域 南沙諸島=東南アジア
""".split() for k, v in [line.split("=")]}
# 機械的に出した地域を直すもの
AREA_FIX = {}
# 国の無い分類でも、1つの国の中にあるもの
COUNTRY_ADD = {"瀬戸内海": "日本", "グレートバリアリーフ": "オーストラリア", "津軽海峡": "日本"}
# 前からある日本の地物の都道府県（7つ以上にまたがるものは書かない）
JP_PREFS = {"北海道": "北海道", "沖縄本島": "沖縄県", "琵琶湖": "滋賀県", "富士山": "静岡県、山梨県",
            "四国": "徳島県、香川県、愛媛県、高知県", "津軽海峡": "北海道、青森県"}


# ---- 日本の地物（japan.tsv） ----
JP_DIR = ROOT / "cache" / "geography_jp"
JP_RIVERS = DECK_DIR / "rivers_jp.json"   # 川の線（OpenStreetMap から取って粗くしたもの。© OpenStreetMap contributors、ODbL）
_land = None


def _land_part(lon, lat):
    """その位置にある島の形（Natural Earth 1:10m の陸地から）。本州などの大きな陸地や、見つからないときは None。"""
    global _land
    if _land is None:
        import geopandas as gpd
        import zipfile
        d = ROOT / "cache" / "ne10" / "ne_10m_land"
        if not (d / "ne_10m_land.shp").exists():
            d.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request("https://naciscdn.org/naturalearth/10m/physical/ne_10m_land.zip",
                                         headers={"User-Agent": "anki-deck-builder/0.1"})
            with urllib.request.urlopen(req, timeout=300) as res:
                (d / "src.zip").write_bytes(res.read())
            zipfile.ZipFile(d / "src.zip").extractall(d)
        from shapely.geometry import box
        g = gpd.read_file(d / "ne_10m_land.shp")
        _land = [p for geom in g.geometry for p in getattr(geom, "geoms", [geom])
                 if p.intersects(box(120, 20, 155, 47)) and p.area < 1.5]
    pt = Point(lon, lat)
    best = min(_land, key=lambda p: p.distance(pt))
    return best if best.distance(pt) < 0.03 else None


JP_SHAPES = DECK_DIR / "shapes_jp.json"   # 日本の地物の形（sync.py が make_jp_geometry で作って書く。build.py はこれを読む）
_shapes = None


def jp_geometry(row):
    """日本の地物の形と shape（poly / line / point）。shapes_jp.json から読む。"""
    global _shapes
    from shapely.geometry import shape as to_shape
    if _shapes is None:
        _shapes = json.loads(JP_SHAPES.read_text()) if JP_SHAPES.exists() else {}
    got = _shapes.get(row["id"])
    if got:
        return to_shape(got["geometry"]), got["shape"]
    return Point(float(row["lon"]), float(row["lat"])), "point"


def _osm_area(name, lon, lat):
    """OpenStreetMap にある面の形（japan_fetch.py が取ったもの）。位置から遠いものは別物なので使わない。"""
    from shapely.geometry import shape as to_shape
    path = JP_DIR / "osm" / f"{name}.area.json"
    if not path.exists():
        return None
    best = None
    for x in json.loads(path.read_text()):
        g = to_shape(x["geojson"]).buffer(0)
        if g.distance(Point(lon, lat)) < 0.3 and (best is None or g.area > best.area):
            best = g
    return best


def _nearest_part(g, lon, lat):
    parts = [p for p in getattr(g, "geoms", [g]) if not p.is_empty]
    return min(parts, key=lambda p: p.distance(Point(lon, lat))) if parts else None


def make_jp_geometry(row):
    """japan.tsv の geo の指定から、海岸線と標高のデータを使って形を作る。(形, shape)"""
    import math
    import terrain
    from shapely.affinity import scale
    from shapely.geometry import LineString, MultiLineString, Polygon
    kind, geo, lon, lat = row["kind"], row["geo"], float(row["lon"]), float(row["lat"])
    point = (Point(lon, lat), "point")
    if geo == "osm":
        rivers = json.loads(JP_RIVERS.read_text()) if JP_RIVERS.exists() else {}
        return (MultiLineString(rivers[row["name"]]), "line") if row["name"] in rivers else point
    if geo == "land":
        g = terrain.island(lon, lat)
        return (g, "poly") if g is not None else point
    cut = None
    if ";cut=" in geo:
        geo, _, cut = geo.partition(";cut=")
    base = r = None
    if "|w=" in geo:
        path, _, w = geo.partition("|w=")
        base = LineString([tuple(map(float, p.split(","))) for p in path.split(";")]).buffer(float(w))
    elif geo.startswith("poly="):
        base = Polygon([tuple(map(float, p.split(","))) for p in geo[5:].split(";")]).buffer(0)
    elif "r=" in geo:
        r = float(geo.rpartition("r=")[2])
        base = scale(Point(lon, lat).buffer(1.0, 32), r / max(0.2, math.cos(math.radians(lat))), r)
    g = None
    if kind in ("湖", "湾", "海", "海峡・運河"):
        g = None if geo.startswith("poly=") else _osm_area(row["name"], lon, lat)
        if g is None and base is not None:
            g = terrain.sea_in(base)
    elif base is None:
        return point
    elif kind == "半島・地峡":
        if cut and r:   # 付け根の線で陸地を切り離して、中心の側に残った所（円は、探す範囲を決めるだけ）
            (ax, ay), (bx, by) = [tuple(map(float, p.split(","))) for p in cut.split("/")]
            n = math.hypot(bx - ax, by - ay)
            ux, uy = (bx - ax) / n * 0.05, (by - ay) / n * 0.05   # 海岸に届くように、両端を少し延ばす
            line = LineString([(ax - ux, ay - uy), (bx + ux, by + uy)]).buffer(0.004)
            wide = scale(Point(lon, lat).buffer(1.0, 32), 2.5 * r / max(0.2, math.cos(math.radians(lat))), 2.5 * r)
            g = terrain.land_in(wide)
            g = g.difference(line) if g is not None else None
        else:
            g = terrain.land_in(base)
        g = _nearest_part(g, lon, lat) if g is not None else None
    elif kind == "平野・低地":
        g = terrain.plain(lon, lat, r) if r else terrain.land_in(base)
    elif kind == "盆地・谷":
        g = terrain.basin(lon, lat, r) if r else terrain.land_in(base)
    elif kind == "高原・台地":
        g = terrain.plateau(lon, lat, r) if r else terrain.land_in(base)
    elif kind == "山脈":
        g = terrain.highland(base)
    elif kind == "諸島":
        g = terrain.islands_in(base, pad=0.02)
    else:   # 海岸など
        g = terrain.land_in(base)
    if g is None or g.is_empty:
        return (base, "poly") if base is not None else point
    return g, "poly"


def jp_rows(names_ja):
    """japan.tsv → features.tsv の行。位置と大きさは cache/geography_jp/（japan_fetch で取る）から。"""
    import hashlib
    pages = json.loads((JP_DIR / "pages.json").read_text())
    wd = json.loads((JP_DIR / "wikidata.json").read_text())
    prefs_geo = None
    out = []
    for r in data.read_tsv(DECK_DIR / "japan.tsv"):
        page = pages.get(r["title"] or r["name"], {})
        ent = wd.get(page.get("qid") or "", {})
        lon, lat = page.get("lon"), page.get("lat")
        if lon is None and "P625" in ent:
            lon, lat = ent["P625"]["longitude"], ent["P625"]["latitude"]
        geo = r["geo"]
        if geo.startswith("@"):
            at, _, geo = geo[1:].partition(";")
            lon, lat = map(float, at.split(","))
        elif "|w=" in geo:
            pts = [tuple(map(float, p.split(","))) for p in geo.partition("|w=")[0].split(";")]
            lon, lat = pts[len(pts) // 2]
        if lon is None:
            print("[位置なし]", r["kind"], r["name"])
            continue

        def num(p):
            v = ent.get(p)
            return float(v["amount"]) * UNITS.get(v["unit"].rsplit("/", 1)[-1], 0) if v else None
        size = ""
        if r["kind"] == "山・低地点" and num("P2044"):
            size = f"標高 {num('P2044'):,.0f} m"
        elif r["kind"] == "川" and num("P2043"):
            size = f"長さ 約{num('P2043') / 1000:,.0f} km"
        elif r["kind"] in ("湖", "島") and num("P2046"):
            km2 = num("P2046") / 1e6
            size = f"面積 約{km2:,.0f} km²" if km2 >= 10 else f"面積 約{km2:,.1f} km²"
        row = {"id": "jp-" + hashlib.sha1(r["name"].encode()).hexdigest()[:8], "kind": r["kind"], "name": r["name"],
               "name_en": "", "layer": "jp", "ne": "", "lon": f"{lon:.4f}", "lat": f"{lat:.4f}", "countries": "日本",
               "area": "東アジア", "prefs": "" if r["prefs"] == "-" else r["prefs"], "geo": geo, "size": size,
               "wikidata": page.get("qid") or ""}
        out.append(row)
    return out


UNITS = {"Q11573": 1, "Q828224": 1000, "Q253276": 1609.344, "Q3710": 0.3048,
         "Q712226": 1e6, "Q25343": 1, "Q35852": 1e4, "Q232291": 2.589988e6}


def numbers(qids):
    """Wikidata から長さ（P2043）と面積（P2046）を取る。{qid: (m, m²)}"""
    out = {}
    qids = sorted(set(q for q in qids if q))
    for i in range(0, len(qids), 50):
        url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({
            "action": "wbgetentities", "ids": "|".join(qids[i:i + 50]), "props": "claims", "format": "json"})
        req = urllib.request.Request(url, headers={"User-Agent": "anki-deck-builder/0.1 (study deck generator)"})
        for attempt in range(5):
            try:
                with urllib.request.urlopen(req, timeout=60) as res:
                    ents = json.load(res).get("entities", {})
                break
            except Exception as e:  # noqa: BLE001
                print("[wikidata]", e)
                time.sleep(10 * (attempt + 1))
        else:
            continue
        for q, ent in ents.items():
            vals = []
            for prop in ("P2043", "P2046"):
                best = None
                for c in ent.get("claims", {}).get(prop, []):
                    v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
                    if not v or c.get("rank") == "deprecated":
                        continue
                    unit = UNITS.get(v["unit"].rsplit("/", 1)[-1])
                    if unit:
                        x = float(v["amount"]) * unit
                        best = x if best is None or c.get("rank") == "preferred" else best
                vals.append(best)
            out[q] = tuple(vals)
        time.sleep(1)
    return out


# 所在国を問わないもの（国や地域が多すぎる）
NO_COUNTRY_NAMES = {"メラネシア", "ミクロネシア", "ポリネシア", "西インド諸島", "小アンティル諸島"}
# 機械的に出した所在国を直すもの（属領は本国の名前で答える。係争地は広く通っている扱いにする）
COUNTRY_FIX = {
    "クリミア半島": "ウクライナ",
    "ヒンドゥークシュ山脈": "アフガニスタン、パキスタン、タジキスタン",
    "ギアナ高地": "ブラジル、ベネズエラ、ガイアナ、スリナム、フランス（仏領ギアナ）",
    "北ヨーロッパ平野": "ロシア、フランス、ポーランド、ドイツ、ベラルーシ、ラトビア、リトアニア、エストニア、オランダ、ベルギー",
    "グリーンランド": "デンマーク（グリーンランド）",
    "タヒチ島": "フランス（仏領ポリネシア）",
    "グアム島": "アメリカ合衆国（グアム）",
    "フォークランド諸島": "イギリス（フォークランド諸島）",
    "マスカリン諸島": "モーリシャス、フランス（レユニオン）",
    "大アンティル諸島": "キューバ、ハイチ、ドミニカ共和国、ジャマイカ、アメリカ合衆国（プエルトリコ）",
    "バハマ諸島": "バハマ、イギリス（タークス・カイコス諸島）",
    "ブリテン諸島": "イギリス、アイルランド",
}
SIZE_FIX = {"ナイル川": "長さ 約6,650 km", "黄河": "長さ 約5,460 km"}
SIZE_KINDS = {"島", "湖", "川"}   # Wikidata の値を載せる分類（ほかは、元データの項目が指すものがずれていて値が合わないことがある）


def size_text(kind, length, area):
    if kind not in SIZE_KINDS:
        return ""
    if kind == "川" and length:
        return f"長さ 約{round(length / 1000, -1):,.0f} km"
    if area and kind not in ("川", "山脈"):
        km2 = area / 1e6
        return f"面積 約{km2 / 10000:,.0f}万 km²" if km2 >= 100000 else f"面積 約{round(km2, -2):,.0f} km²"
    if length and kind == "山脈":
        return f"長さ 約{round(length / 1000, -2):,.0f} km"
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--numbers", action="store_true")
    args = ap.parse_args()
    path = DECK_DIR / "features.tsv"
    old = {r["id"]: r for r in data.read_tsv(path)} if path.exists() else {}
    names_ja = {r["code"]: r["name_ja"] for r in data.read_tsv(ROOT / "decks" / "countries" / "countries.tsv")}
    rows, missing = [], []
    for kind, layer, text in PICK:
        for item in text.split():
            src, _, name = item.partition("=")
            parts = src.split("|")
            name = name or parts[0].partition("@")[0]
            geom, rec = geometry(layer, parts)
            if geom is None:
                missing.append(f"{kind}:{src}")
                continue
            shape = {POINTS: "point", RIVERS: "line"}.get(layer, "poly")
            ne_id = rec.get("ne_id")
            text = lambda v: v if isinstance(v, str) else ""  # noqa: E731（空欄は NaN で来る）
            row = {"id": f"ne{int(ne_id)}", "kind": kind, "name": name,
                   "name_en": text(rec.get("name_en")) or text(rec.get("name")), "shape": shape, "layer": layer,
                   "ne": src, "lon": "", "lat": "", "wikidata": text(rec.get("wikidataid")), "_geom": geom}
            if shape == "point":
                row["lon"], row["lat"] = f"{geom.x:.4f}", f"{geom.y:.4f}"
                e = float(rec["elevation"])
                row["size"] = f"標高 {e:,.0f} m" if e > 0 else f"海面下 {-e:,.0f} m"
            rows.append(row)
    for kind, name, en, lon, lat, size in EXTRA:
        rows.append({"id": "x-" + en.lower().replace(" ", "-").replace("/", "").replace("é", "e").replace("á", "a"),
                     "kind": kind, "name": name, "name_en": en, "shape": "point", "layer": "", "ne": "",
                     "lon": f"{lon:.4f}", "lat": f"{lat:.4f}", "size": size, "wikidata": "",
                     "_geom": Point(lon, lat)})
    if missing:
        print("データに無い:", " ".join(missing))
    jp = jp_rows(names_ja)
    # 日本の地物の形を作って shapes_jp.json に書く（粗くして小さくする）
    from shapely.geometry import mapping
    sys.path.insert(0, str(DECK_DIR))
    shapes = {}
    for r in jp:
        g, r["shape"] = make_jp_geometry(r)
        if r["shape"] != "point":
            if r["shape"] == "poly":   # 粗くして、崩れた所（自分と交わる縁など）を直し、面でないかけらを捨てる
                g = shapely.set_precision(shapely.make_valid(g.simplify(0.003)), 0.0001)
                g = unary_union([p for p in shapely.get_parts(g) if "Polygon" in p.geom_type and p.area > 1e-6])
            shapes[r["id"]] = {"name": r["name"], "shape": r["shape"], "geometry": json.loads(json.dumps(mapping(g)), parse_float=lambda v: round(float(v), 4))}
    JP_SHAPES.write_text(json.dumps(shapes, ensure_ascii=False, separators=(",", ":")))
    have = {r["name"] for r in rows}
    dup = [r["name"] for r in jp if r["name"] in have]
    assert not dup, dup
    rows += jp
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), [i for i in ids if ids.count(i) > 1]

    nums = {}
    cache = ROOT / "cache" / "geography_numbers.json"
    if cache.exists() and not args.numbers:
        nums = {k: tuple(v) for k, v in json.loads(cache.read_text()).items()}
    else:
        nums = numbers(r["wikidata"] for r in rows)
        cache.write_text(json.dumps(nums))
    for r in rows:
        o = old.get(r["id"], {})
        if r["layer"] == "jp":
            for col in ("countries_fix", "skip", "memo", "area_fix"):
                r[col] = o.get(col, "")
            continue
        geom = r["_geom"]
        strait_point = r["kind"] == "海峡・運河" and not r["name"].endswith("運河")
        r["countries"] = "" if r["kind"] in NO_COUNTRY or strait_point else countries_of(r.pop("_geom"), r["shape"], names_ja)
        r.pop("_geom", None)
        if r["name"] in NO_COUNTRY_NAMES:
            r["countries"] = ""
        r["countries"] = COUNTRY_ADD.get(r["name"]) or COUNTRY_FIX.get(r["name"], r["countries"])
        if r["kind"] in ("大陸", "大洋"):
            r["area"] = ""
        else:
            r["area"] = AREA_FIX.get(r["name"]) or AREA.get(r["name"]) or areas_of(geom, r["shape"])
            if not r["area"]:
                print("[地域なし]", r["kind"], r["name"])
        r["prefs"] = JP_PREFS.get(r["name"], "")
        if r["name"] in SIZE_FIX:
            r["size"] = SIZE_FIX[r["name"]]
        if "size" not in r:
            r["size"] = size_text(r["kind"], *nums.get(r["wikidata"], (None, None)))
        for col in ("countries_fix", "skip", "memo", "area_fix"):
            r[col] = o.get(col, "")
    head = ["# 自然地理の一覧。sync.py が作る。手で直すのは countries_fix・area_fix・skip・memo だけ（ほかは sync.py の表と japan.tsv を直す）。"]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(head) + "\n" + "\t".join(COLUMNS) + "\n")
        for r in rows:
            f.write("\t".join(str(r.get(c, "") or "") for c in COLUMNS) + "\n")
    from collections import Counter
    print(len(rows), "件", dict(Counter(r["kind"] for r in rows)))


if __name__ == "__main__":
    main()
