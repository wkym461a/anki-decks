"""サイト（GitHub Pages）のトップページを作る。

    .venv/bin/python tools/site.py     → build/site/index.html

デッキのページ（build/site/<slug>/）は、各デッキの build.py が作る。先にデッキをビルドしておく。
公開は tools/pages.sh。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ankigen import site  # noqa: E402

if __name__ == "__main__":
    print(f"トップページ → {site.write_index()}")
