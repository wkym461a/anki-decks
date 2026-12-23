"""サイト（GitHub Pages）のトップページを作る。

    .venv/bin/python tools/site.py               → build/site/index.html
    .venv/bin/python tools/site.py --digests F   → デッキの中身の指紋の表を F に書く（release.sh がリリースに添える）

デッキのページ（build/site/<slug>/）は、各デッキの build.py が作る。先にデッキをビルドしておく。
公開は tools/pages.sh。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ankigen import site  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--digests":
        print(f"指紋の表 → {site.write_digests(Path(sys.argv[2]))}")
    else:
        print(f"トップページ → {site.write_index()}")
