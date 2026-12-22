#!/usr/bin/env bash
# デッキの中身を見るサイトを作り、GitHub Pages（gh-pages ブランチ）に公開する。
#
#   tools/pages.sh              # デッキを作り直してから公開する
#   tools/pages.sh --no-build   # 今の build/site/ をそのまま公開する（release.sh が使う）
#
# - サイトは build/site/（git 管理外）。gh-pages には毎回、履歴のない1コミットで上書きする
#   （画像が約80MBあり、履歴を残すとリポジトリが太るため）。
# - 要 gh（GitHub CLI）とログイン。初回は Pages の設定（gh-pages ブランチから配信）もここで行う。
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "${1:-}" != "--no-build" ]; then
  .venv/bin/python decks/world_heritage/build.py
  .venv/bin/python decks/countries/build.py
  .venv/bin/python decks/world_cities/build.py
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
fi
.venv/bin/python tools/site.py

remote="$(git remote get-url origin)"
head="$(git rev-parse --short HEAD)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cp -r build/site/. "$tmp/"
git -C "$tmp" init -q -b gh-pages
git -C "$tmp" add -A
# 作者は、このリポジトリの設定を引き継ぐ（一時フォルダには設定が無いため）
git -C "$tmp" -c user.name="$(git config user.name)" -c user.email="$(git config user.email)" \
  commit -q -m "サイトを更新（main $head）"
git -C "$tmp" push -q -f "$remote" gh-pages

repo="$(gh repo view --json nameWithOwner -q .nameWithOwner)"
if ! gh api "repos/$repo/pages" >/dev/null 2>&1; then
  gh api -X POST "repos/$repo/pages" -f 'source[branch]=gh-pages' -f 'source[path]=/' >/dev/null
fi
echo "公開した → $(gh api "repos/$repo/pages" -q .html_url)（反映まで1〜2分）"
