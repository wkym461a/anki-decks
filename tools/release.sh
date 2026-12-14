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
git fetch -q origin
if [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]; then
  echo "手元と GitHub の main が違う。先に push する。" >&2
  exit 1
fi

export ANKI_RELEASE="$tag"   # サイトのページの「.apkg」のリンク先を、これから作るリリースにする
.venv/bin/python decks/world_heritage/build.py
.venv/bin/python decks/countries/build.py
.venv/bin/python decks/elements/build.py
.venv/bin/python decks/municipalities/build.py
.venv/bin/python decks/hazmat/build.py

caution=""
if [ ${#pre[@]} -gt 0 ]; then
  caution="**試作版です。** 名前や説明に、公式の資料と照らし合わせていない内容を含みます。

"
fi
notes="${caution}$(cat <<EOF
Anki で開くと取り込めます（画像も入っています）。

- world-heritage.apkg: 世界遺産（写真→登録名、構成資産→登録名）
- wh-kentei2.apkg: 世界遺産検定2級（検定の形式の4択。裏面は遺産のスライドで、根拠の箇所に色が付く）
- wh-gist.apkg: 世界遺産の要点（試作。日本の26件。登録名→都道府県、穴埋め、手がかり→遺産）
- countries.apkg: 世界の国（国旗→国名、国名→首都、地図→国名）
- elements.apkg: 元素（記号→名前、名前→記号、周期表→名前）
- municipalities.apkg: 日本の市町村（地図→名前、名前→都道府県、難読地名→読み）
- hazmat.apkg: 危険物取扱者（乙種第4類の範囲。法令・物理化学・各類の概要・第4類の一問一答と、第4類の物質32件）

国旗・市町村章と写真の一部は Wikimedia Commons のもので、作者とライセンスは各カードと、
リポジトリの decks/*/credits.tsv にあります。世界遺産の写真の一部はユネスコ世界遺産センターの
ギャラリーのもので、権利は各写真に表示した撮影者・提供団体にあります（学習用。再利用はできません）。
地図は Natural Earth、遺産の登録年・登録基準・座標はユネスコ世界遺産センターの公開データによります。
元素の数値と分類は PubChem の周期表データによります。
市町村の名前・読み・人口は総務省、面積は国土地理院の表、市町村章と制定の日付はウィキペディア日本語版と Wikidata によります。市町村の地図は「国土数値情報（行政区域データ）」
（国土交通省）をスマートニュース メディア研究所が加工したものを使って作成しました。
危険物の品名の定義と指定数量は消防法と危険物の規制に関する政令（e-Gov 法令検索）によります。
EOF
)"

gh release create "$tag" build/world-heritage.apkg build/wh-kentei2.apkg build/wh-gist.apkg build/countries.apkg build/elements.apkg build/municipalities.apkg build/hazmat.apkg \
  --title "$title" --notes "$notes" --target main "${pre[@]}"

tools/pages.sh --no-build
