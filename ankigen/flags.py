"""国名の前に置く小さい国旗と、国名の並べ方（1つならそのまま、2つ以上なら箇条書き）。

国旗の絵は、世界の国デッキ（decks/countries/media/）が取ってきたものを小さくして使う。
"""
import html
from pathlib import Path

FLAG_DIR = Path(__file__).resolve().parent.parent / "decks" / "countries" / "media"


def icon(media_dir, code, prefix):
    """小さい国旗を media_dir/<prefix><code>.png に用意して、ファイル名を返す。国旗が無ければ ""。"""
    from PIL import Image
    src = FLAG_DIR / f"country_{code}_flag.png"
    if not src.exists():
        return ""
    name = f"{prefix}{code}.png"
    if not (Path(media_dir) / name).exists():
        im = Image.open(src).convert("RGBA")
        im.thumbnail((120, 48))
        im.save(Path(media_dir) / name)
    return name


def item(name, icon_file):
    """国旗＋国名の1つ分。"""
    img = f'<img class="flag-ico" src="{icon_file}" alt="">' if icon_file else ""
    return f'<span class="flag-item">{img}{html.escape(name)}</span>'


def listing(items):
    """item() の並び。1つならそのまま、2つ以上なら箇条書き。"""
    if len(items) <= 1:
        return "".join(items)
    return '<ul class="flag-list">' + "".join(f"<li>{i}</li>" for i in items) + "</ul>"
