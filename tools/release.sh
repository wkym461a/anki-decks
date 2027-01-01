#!/usr/bin/env bash
# デッキを作り直し、GitHub の Releases に .apkg を置く。
#
#   tools/release.sh v0.1.0 "日本の27件と、世界の国"
#   tools/release.sh --prerelease v0.1.0 "日本の27件と、世界の国"   # 未確認の内容を含むとき
#
# - .apkg は git の履歴には入れない（大きく、作り直すたびにリポジトリが太るため）。
#   配る・端末へ持っていくための置き場が Releases。
# - 先に生データをコミットして push しておく。タグは今の main の先頭に付く。
# - 要 gh（GitHub CLI）とログイン（gh auth login）。
# - 終わったら、デッキの中身を見るサイト（GitHub Pages）も同じ内容で公開し直す（tools/pages.sh）。
# - 添付するファイル名は英数字にする（GitHub は日本語のファイル名を別の文字に置き換える）。
set -euo pipefail
cd "$(dirname "$0")/.."

pre=()
if [ "${1:-}" = "--prerelease" ]; then
  pre=(--prerelease)
  shift
fi
tag="${1:?タグを指定する（例: v0.1.0）}"
title="${2:-$tag}"

if [ -n "$(git status --porcelain)" ]; then
  echo "コミットしていない変更がある。先にコミットして push する。" >&2
  exit 1
fi
git fetch -q origin main   # main だけ取る（gh-pages を取ると、毎回のサイト一式が .git にたまって数十GBになる）
if [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]; then
  echo "手元と GitHub の main が違う。先に push する。" >&2
  exit 1
fi

export ANKI_RELEASE="$tag"   # サイトのページの「.apkg」のリンク先を、これから作るリリースにする
.venv/bin/python decks/world_heritage/build.py
.venv/bin/python decks/countries/build.py
.venv/bin/python decks/world_cities/build.py
.venv/bin/python decks/world_airports/build.py
.venv/bin/python decks/japan_railways/build.py
.venv/bin/python decks/elements/build.py
.venv/bin/python decks/municipalities/build.py
.venv/bin/python decks/artworks/build.py
.venv/bin/python decks/hazmat/build.py
.venv/bin/python decks/anatomy/build.py
.venv/bin/python decks/geography/build.py
.venv/bin/python decks/music/build.py
.venv/bin/python decks/nikkei225/build.py
.venv/bin/python decks/sp500/build.py
.venv/bin/python decks/organisms/build.py
.venv/bin/python decks/space/build.py
.venv/bin/python decks/currencies/build.py
# デッキの中身の指紋の表。リリースに添えて、次の版のサイトで「更新」の札を付けるのに使う（ankigen/site.py の changes）
.venv/bin/python tools/site.py --digests build/digests.json

caution=""
if [ ${#pre[@]} -gt 0 ]; then
  caution="**試作版です。** 名前や説明に、公式の資料と照らし合わせていない内容を含みます。

"
fi
notes="${caution}$(cat <<EOF
Anki で開くと取り込めます（画像も入っています）。

- world-heritage.apkg: 世界遺産（所在地: 登録名→所在国。日本の遺産は都道府県、アメリカ・中国・イギリスの遺産は州・省など・4つの国。登録基準: 登録名→登録基準のすべて）
- countries.apkg: 世界の国（国旗→国名、国名→首都、地図→国名。海外領土など55か所は地図→地域の名前）
- world-cities.apkg: 世界の主要都市（都市名→所在国。日本の都市は都道府県、アメリカ・中国・イギリスの都市は州・省など・4つの国。地図の地点→都市名。人口・観光・首都・古都・世界遺産と、120以上の言語版ウィキペディアに記事がある都市の929都市。裏面に街並みの写真と、名前が出てくる世界遺産・構成資産）
- world-airports.apkg: 世界の主要空港（空港名→所在国。日本の空港は都道府県、アメリカ・中国・イギリスの空港は州・省など・4つの国。裏面に空港名の由来。地図の地点→空港名）
- japan-railways.apkg: 日本の鉄道（地図の路線・起点と終点の駅→路線名。地図の地点→主要駅の名前。裏面に駅名標と、会社・路線・駅番号のアイコン）
- elements.apkg: 元素（記号→名前、周期表→名前）
- municipalities.apkg: 市区町村（全国の市町村・東京23区・政令指定都市の区。地形の地図→名前、市区町村名→都道府県）
- hazmat.apkg: 消防法危険物（第4類の52物質の品名と指定数量・7つの品名、法令の類別（番号↔名称）・製造所等（名称・保安距離・保有空地）・保安距離・消火設備・同時貯蔵・掲示板、物理化学の燃焼の種類と消火器）
- artworks.apkg: 美術作品（時代・流派ごとの定番の絵画と彫刻、985件。画像→作品名、画像→作者。画像が無い約270件は作品名→作者）
- anatomy.apkg: 人体（骨・筋肉・臓器・血管・脳と神経の280件。図→名称）
- geography.apkg: 自然地理（世界と日本の山脈・川・湖・島・海など960件。地図→名称、名称→所在地。日本のものは都道府県、アメリカ・中国・イギリスのものは州・省など・4つの国も）
- music-theory.apkg: 音楽理論（五線譜→和音名（転回形と、通称のある変わった和音を含む）、調号→主音、音の並び→音階名、和音の並び→コード進行名）
- nikkei225.apkg: 日経225（いまの225社。企業名→業種。裏面に代表的な商品・ブランドと企業間の関係）
- sp500.apkg: S&P500（いまの構成銘柄499社。企業名→分野）
- organisms.apkg: 生物（一般教養として知っておきたい1,116件。写真→名前。裏面にドメインから種までの分類）
- space-constellations.apkg: 宇宙::星座（88星座。星図→名前、名前→いちばん明るい星、名前→季節）
- currencies.apkg: 世界の通貨（単位: 通貨→円との為替レート。貨幣: 硬貨・紙幣の画像→額面）

国旗・市町村章・美術作品の画像と写真の一部は Wikimedia Commons のもので、作者とライセンスは各カードと、
リポジトリの decks/*/credits.tsv にあります。世界遺産の写真の一部はユネスコ世界遺産センターの
ギャラリーのもので、権利は各写真に表示した撮影者・提供団体にあります（学習用。再利用はできません）。
地図は Natural Earth（世界の国の地図の陰影は Mapzen Terrain Tiles）、自然地理の衛星画像は NASA の Blue Marble Next Generation、日本の川の線は OpenStreetMap（© OpenStreetMap contributors）、遺産の登録年・登録基準・座標はユネスコ世界遺産センターの公開データによります。世界遺産の「登録基準ごとの理由」は、同じ公開データにある「顕著な普遍的価値の言明」（© UNESCO World Heritage Centre、CC BY-SA 4.0）の基準ごとの段落と、その和訳（AI が訳したもので未確認）で、この欄は CC BY-SA 4.0 です。
日経225 の構成銘柄と入れ替え・各社の情報は日本語版ウィキペディア、解散日・概要は Wikidata、ロゴと商品・ブランドの画像は Wikimedia Commons と、Commons に無いものは各社の公式サイトからの引用です（出どころは各カードの下。著作権と商標は各社にあります）。
アメリカの州・中国の省など・イギリスの4つの国の境と日本語名は Natural Earth によります。日本の鉄道の路線・駅・乗降客数は国土数値情報（鉄道データ・駅別乗降客数。国土交通省、CC BY 4.0）、起点・終点・乗換・駅番号はウィキペディア日本語版の各路線・各駅の記事によります。駅名標と駅番号の札は実物の図案をまねた自作の図で、会社・路線のアイコンは Wikimedia Commons と、Commons に無いものは各社の公式サイトなどからの引用です（作者の表示が要るものと引用の出どころは各カードの下。著作権と商標は各社にあります）。
世界の主要空港の名前・座標は Wikidata とウィキペディア日本語版、旅客数と就航地はウィキペディア英語版（上位50の旅客数は国際空港評議会の順位）によります。
世界の主要都市の名前・人口・座標は Wikidata とウィキペディア日本語版、都市圏人口は国連の推計（Natural Earth 経由）、観光の順位は Euromonitor（英語版ウィキペディアの表）、記事のある言語版の数は Wikidata、街並みの写真は Wikimedia Commons（Wikidata にある都市の通り・広場などの写真から選んだもの。撮影者とライセンスは各カードの下）によります。
生物の分類・学名は日本語版ウィキペディアと Wikidata、写真は Wikimedia Commons によります（撮影者とライセンスは各カードの下）。
S&P500 の構成銘柄と入れ替えの履歴は英語版ウィキペディア、設立日・解散日・ロゴは Wikidata と Wikimedia Commons によります。
宇宙の星図は自作で、星の位置・星座線・星座の境界と日本語名は d3-celestial（Olaf Frohn、BSD 3-Clause）のデータによります。
音楽理論の五線譜の図は自作で、記号は Bravura フォント（SIL Open Font License）です。
元素の数値と分類は PubChem の周期表データによります。
世界の通貨の為替レートは ExchangeRate-API（https://www.exchangerate-api.com）の配信のリリースの日の値、通貨の一覧は Wikidata とウィキペディア日本語版、硬貨・紙幣の画像は Wikimedia Commons と、Commons に無いものは各国の中央銀行・造幣局などの公式サイトからの引用です（出どころは各カードの下）。
美術作品の一覧と作品名・作者・年・所蔵先は Wikidata と、ウィキペディア日本語版の「国宝絵画の一覧」「国宝彫刻の一覧」によります。
人体の図は BodyParts3D（© ライフサイエンス統合データベースセンター、CC 表示 4.0 国際）の 3D データから描いたものです。
女性の器官の図は HuBMAP Human Reference Atlas の 3D Reference Organs（CC BY 4.0）から描いたものです。
市区町村の名前・読み・人口は総務省、面積は国土地理院の表、市町村章と制定の日付はウィキペディア日本語版と Wikidata によります。市町村の地図は「国土数値情報（行政区域データ）」
（国土交通省）をスマートニュース メディア研究所が加工したもの、「国土数値情報（鉄道データ・空港データ）」（国土交通省）、
標高は Mapzen Terrain Tiles、川・湖・港の乗り場は OpenStreetMap（© OpenStreetMap contributors、ODbL）、港の位置は日本語版ウィキペディア「日本の港湾一覧」と各記事・Wikidata を使って作成しました。
EOF
)"

gh release create "$tag" build/world-heritage.apkg build/countries.apkg build/world-cities.apkg build/world-airports.apkg build/japan-railways.apkg build/elements.apkg build/municipalities.apkg build/artworks.apkg build/hazmat.apkg build/anatomy.apkg build/geography.apkg build/music-theory.apkg build/nikkei225.apkg build/sp500.apkg build/organisms.apkg build/space-constellations.apkg build/currencies.apkg build/digests.json \
  --title "$title" --notes "$notes" --target main "${pre[@]}"

tools/pages.sh --no-build
