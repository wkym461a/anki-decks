"""確認用ページの画面写真を撮る（PC 幅とスマホ幅で見た目を確かめるための道具）。

    .venv/bin/python tools/shot.py build/preview-world_heritage.html --id 688
    → build/shots/ に desktop と mobile の PNG ができる

要 playwright（.venv/bin/pip install playwright && .venv/bin/playwright install chromium）。
"""
import argparse
import os
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SIZES = {"desktop": (1100, 800), "mobile": (390, 800)}


def browser_env():
    """画面のないサーバーでも撮れるようにする。

    - 日本語フォント: assets/fonts/ を探すように、その場で fontconfig の設定を作る。
    - 足りない共有ライブラリ: ~/.cache/ms-playwright/extra-libs/ に展開してあれば使う（README 参照）。
    """
    env = dict(os.environ)
    conf = Path(tempfile.gettempdir()) / "anki-decks-fonts.conf"
    conf.write_text(f"""<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<fontconfig>
  <include ignore_missing="yes">/etc/fonts/fonts.conf</include>
  <dir>{ROOT / "assets" / "fonts"}</dir>
</fontconfig>
""", encoding="utf-8")
    env["FONTCONFIG_FILE"] = str(conf)
    libs = Path.home() / ".cache/ms-playwright/extra-libs/usr/lib/x86_64-linux-gnu"
    if libs.exists():
        env["LD_LIBRARY_PATH"] = f"{libs}:{env.get('LD_LIBRARY_PATH', '')}"
    return env


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("--id", default="", help="このノートの ID のところだけ撮る")
    ap.add_argument("--night", action="store_true", help="夜間モードの見た目で撮る")
    args = ap.parse_args()
    page_path = Path(args.page).resolve()
    out_dir = page_path.parent / "shots"
    out_dir.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(env=browser_env())
        for name, (w, h) in SIZES.items():
            page = browser.new_page(viewport={"width": w, "height": h})
            page.goto(page_path.as_uri())
            if args.night:
                page.evaluate("document.body.classList.add('nightMode')")
            clip = None
            if args.id:
                # 見出しから次の見出しの手前までを切り出す
                clip = page.evaluate("""(id) => {
                    const h = document.getElementById('n-' + id);
                    let end = h.nextElementSibling;
                    while (end && !end.classList.contains('pv-h')) end = end.nextElementSibling;
                    const top = h.getBoundingClientRect().top + window.scrollY;
                    const bottom = end ? end.getBoundingClientRect().top + window.scrollY
                                       : document.documentElement.scrollHeight;
                    return {x: 0, y: top, width: document.documentElement.clientWidth, height: bottom - top};
                }""", args.id)
            suffix = f"-{args.id}" if args.id else ""
            out = out_dir / f"{page_path.stem}{suffix}-{name}{'-night' if args.night else ''}.png"
            page.screenshot(path=str(out), full_page=True, clip=clip)
            print(out)
        browser.close()


if __name__ == "__main__":
    main()
