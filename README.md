# anki-decks

資格試験の暗記用の Anki デッキを、生データから自動で作る。

**手で直すのは生データ、`.apkg` は毎回作り直す出力。** Anki のアプリ内でカードを直さない
（次に取り込み直すと生データの内容で上書きされて消える）。

## デッキ

| デッキ | 生データ | 問い方 | 状態 |
|---|---|---|---|
| 世界遺産 | `decks/world_heritage/sites.tsv` | 写真→名前、名前→国・経緯 | 日本の27件のみ。名前と経緯は公式テキストで未確認 |
| 世界の国 | `decks/countries/countries.tsv` | 国旗→国名、国名→首都 | 199か国・地域。国名の表記の基準は未決定（今は CLDR の表記）。特徴の箇条書きは AI の下書きで未確認 |

1件の対象が1ノート。問い方は同じノートのカードの種類として持ち、裏面はどの問い方でも
共通の「1枚スライド」（写真と地図は画像、文字は文字のまま）。

### デッキの階層とタグ

カードは問い方ごとのサブデッキに入る。Anki で親を選ぶと全部まとめて、サブを選ぶとその問い方だけ学習できる。

```
世界遺産            ← 選ぶと両方まとめて
  写真→名前
  名前→国・経緯
世界の国
  国旗
  首都
```

問い方とは別の切り口は、タグで持つ（Anki の「カスタム学習」やフィルターデッキで絞り込める）。
世界遺産には種別（文化遺産など）と所在国、国には地域（アジアなど）のタグが付く。

## 使い方

```bash
# 初回だけ
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
# 日本語フォント（地図のラベル用。life-server には無いので既存のイメージから借りる）
docker run --rm --entrypoint sh -v "$PWD/assets/fonts:/out" scan-ocr:latest \
  -c "cp /usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc /out/ && chown 1000:1000 /out/*.ttc"

# デッキを作る（足りない画像だけ取ってくる。--maps で地図を描き直す）
.venv/bin/python decks/world_heritage/build.py
.venv/bin/python decks/countries/build.py
```

- `build/world-heritage.apkg` と `build/countries.apkg` を Anki で開くと取り込める（画像も入っている）。
- `build/preview-*.html` は、表と裏の見た目と中身を一覧で確かめるページ。見るだけ。
  未確認の行には赤字で印が付く。

### 配る・端末へ持っていく（GitHub の Releases）

`.apkg` は git の履歴に入れない（大きく、圧縮済みで差分が取れないので、作り直すたびに
リポジトリが丸ごとの大きさで太る。約300件の遺産デッキは GitHub の1ファイル 100MB の上限にも近い）。
区切りごとに、タグを付けて Releases に置く。

```bash
tools/release.sh v0.1.0 "日本の27件と、世界の国"
tools/release.sh --prerelease v0.1.0 "..."   # 未確認の内容を含むときは「プレリリース」の印を付ける
```

生データのコミットと push を済ませてから実行する。要 `gh`（GitHub CLI）とログイン（`gh auth login`）。

### 世界遺産を足す

```bash
.venv/bin/python decks/world_heritage/sync.py --add 668,1223     # ユネスコの登録番号で足す
.venv/bin/python decks/world_heritage/sync.py --add-country it   # その国の遺産をすべて足す
```

`sync.py` は、英語名・所在国・種別・登録年・登録基準・危機遺産・座標をユネスコの公開データから、
写真を Wikidata の代表写真から埋める。**埋めるのは空欄だけ**で、手で入れた値は書き換えない
（ユネスコと違えば報告する）。日本語名と経緯（`summary`）は `sites.tsv` に手で書く。
確かめた行は `checked` 列に日付を入れる。

### 国の機械的に取れる欄を埋める

```bash
.venv/bin/python decks/countries/sync.py
```

`countries.tsv` の空欄を埋める。**埋めるのは空欄だけ**なので、取り直したい欄は空にしてから実行する。

| 欄 | 出どころ |
|---|---|
| 首都の座標（`capital_lat` / `capital_lon`） | Wikidata。拡大図に首都の位置を描くのに使う |
| 現地語の国名、公用語、最大の都市、通貨 | 日本語版ウィキペディアの各国の記事の「基礎情報 国」。記事ごとに書き方がばらつくので、埋めたあと目で見て直す |
| 人口（`population` / `population_year`） | 世界銀行の統計。無い国・地域は手で入れる |

- 首都を書き換えたら、座標を空にしてから実行し、`build.py --maps` で地図を描き直す。
- 人口の順位は表に持たず、ビルドのときにデッキに入る国・地域の中で数える。
- `features`（覚えておきたい特徴）は手で書く欄。`<br>` で区切ると箇条書きになる。
  時事ではなく、地理や歴史の変わりにくい特徴を書く。

### 直し方

| 直したいもの | 直す場所 |
|---|---|
| 名前・経緯・首都などの文字 | 各デッキの TSV（表計算ソフトでも開ける。タブ区切り） |
| 写真・国旗 | TSV の `photo` / `flag` 列を、Wikimedia Commons の別のファイル名に書き換える |
| 全デッキ共通の見た目 | `ankigen/slide.css` |
| カードに出す欄と並び | 各デッキの `templates/*.html` |

直したらビルドし直して、Anki に取り込み直す。

### 国の地図に載る地名

国の地図（広域図と拡大図）には、次のものを自動で描き入れる。調整する場所は `ankigen/maps.py` の `_annotate`。

| もの | 選び方 |
|---|---|
| 隣接国 | 陸で接する国を少し濃い色にし、名前を濃い字で入れる |
| 海・湾・海峡、湖 | Natural Earth の重要さの順位で絞る。対象の国に接するものを優先 |
| 川 | 同上。大河の上流だけに付いた別名や河口の分流は載せない（`_RIVER_SKIP`） |
| 山 | 名前で選ぶ。世界・各大陸の最高峰（`PEAKS_MAJOR`）は広域図にも、地域を代表する山（`PEAKS_MINOR`、`EXTRA_PEAKS`）は拡大図に載せる |
| 山脈 | 重要さの順位で絞る。1枚に2〜3つまで |

文字は重要な順に置き、先に置いた文字や印と重なるものは載せない。そのため、込み合う地域では
載らない地名がある。種類ごとの上限の数も `_annotate` の中にある。

## 学習の記録を保つ決まり

- TSV の ID（遺産はユネスコの登録番号、国は国コード）を変えない。ノートの識別子（GUID）は
  ID から作るので、ID が同じなら取り込み直しても同じカードが上書きされ、学習の記録が残る。
- `deck.toml` の `key`・`deck_id`・`model_id` と、問い方ごとのサブデッキの `deck_id` を変えない。
- `deck.toml` の `fields`（欄）と `templates`（問い方）は、**末尾にだけ足す**。順番を変えたり
  途中に挟んだりしない。

## 構成

```
ankigen/            共通の部品
  slide.css           全デッキ共通の見た目（裏面のスライドと表面の問い）
  deck.py             deck.toml とノートの一覧から .apkg と確認用ページを作る
  maps.py             白地図を描く（遺産は点、国は塗り。広域図には世界全体の小さい図、拡大図には首都の印。
                      国の地図には隣接国・海・湖・川・山の名前も、重ならない範囲で入れる）
  commons.py          Wikimedia Commons から画像を取り、ライセンスと作者を記録する
  data.py             TSV の読み書き
decks/<デッキ>/
  *.tsv               生データ（正本）
  deck.toml           デッキの名前、ID、欄、問い方
  templates/          カードの HTML
  credits.tsv         画像の出どころ（自動で書かれる）
  media/              画像（git 管理外。credits.tsv と生データから取り直せる）
  build.py            デッキを作る
tools/shot.py       確認用ページの画面写真を撮る（PC 幅とスマホ幅の見た目の点検用）
build/              出力（git 管理外）
cache/              取ってきた元データ（git 管理外）
```

新しいデッキは、`decks/` に同じ形のディレクトリを足して作る。

## データの出どころ

| もの | 出どころ |
|---|---|
| 遺産の登録年・登録基準・座標など | ユネスコ世界遺産センターの公開データ（data.unesco.org の `whc001`。登録基準の抜けは whc.unesco.org の一覧で補う） |
| 遺産の写真、国旗 | Wikimedia Commons。画像ごとの作者とライセンスは `credits.tsv` にあり、スライドの下にも出る |
| 遺産の日本語名・経緯 | 手で書く（今の27件は AI が書いた下書き。公式テキストで確かめる） |
| 国名・首都 | 以前の試作の表（CLDR 由来）を引き継いだもの |
| 首都の座標 | Wikidata |
| 現地語の国名・公用語・最大の都市・通貨 | 日本語版ウィキペディア（取ったあと手で整えた） |
| 人口 | 世界銀行（無い4か国・地域は Wikidata） |
| 国の特徴の箇条書き | 手で書く（今の199件は AI が書いた下書き。未確認） |
| 国境、海・湖・川・山脈・山の形と日本語名 | Natural Earth 1:50m（パブリックドメイン） |

- 公式テキストやユネスコのサイトの写真は使わない。
- 台湾・パレスチナ・コソボなどは、国境データが独立した形と国コードを持つのでデッキに含めている。
  政治的な見解を示す意図はない。
- 外務省のサイトは自動での取得を受け付けない（403）ので、機械的には取っていない。

## 国旗の縦横比を確かめる（任意）

```bash
.venv/bin/python tools/check_flags.py
```

確認用ページを4通りの画面幅で開き、表示された国旗の縦横比が元の画像と合っているかを全件測る
（`mismatches: 0` なら合っている）。要 playwright（下の「画面写真を撮る」と同じ準備）。

国旗の画像は、公式の縦横比のものを `countries.tsv` の `flag` 列で指定する。Wikimedia Commons には
同じ国旗の別の比の版（例: イギリスの 3:5 版）もあるので、ファイル名に比が入っているものは確かめる。

## 画面写真を撮る（任意）

```bash
.venv/bin/pip install playwright && .venv/bin/playwright install chromium
.venv/bin/python tools/shot.py build/preview-world_heritage.html --id 688
```

life-server ではブラウザの共有ライブラリが足りない。sudo なしで足すには、`apt-get download` で
取った .deb を `~/.cache/ms-playwright/extra-libs/` に `dpkg -x` で展開する（`tools/shot.py` が
そこを見る）。足りないライブラリは `ldd` で分かる。
