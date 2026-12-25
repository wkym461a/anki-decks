"""駅名標の図案の見本を描く（確かめる用）。

  .venv/bin/python tools/sign_samples.py <会社（N02 の名前）> [<出力フォルダ>] [--per-line N]
路線ごとに、デッキの駅から N 駅（既定 2）を選んで PNG にし、一覧の画像 _sheet.png も作る。
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "decks" / "japan_railways"))
import signs  # noqa: E402
from PIL import Image  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
per = int(sys.argv[sys.argv.index("--per-line") + 1]) if "--per-line" in sys.argv else 2
if "--per-line" in sys.argv:
    args.remove(str(per))
op = args[0]
out = Path(args[1] if len(args) > 1 else f"/tmp/sign-samples/{op}")
out.mkdir(parents=True, exist_ok=True)
by_line = {}
for sid, st in signs.signs().items():
    for s in st["signs"]:
        for ln in s["lines"]:
            if ln.split("/")[0] == op:
                by_line.setdefault(ln, []).append(sid)
items = []
for ln in sorted(by_line):
    sids = sorted(set(by_line[ln]), key=lambda k: -len(signs.signs()[k]["signs"]))[:per]
    for sid in sids:
        svg = signs.sign_svg(sid, ln)
        if svg:
            items.append((svg, out / f'{ln.split("/")[1]}_{signs.signs()[sid]["name"]}.png'))
signs.render(items)
ims = [Image.open(p) for _, p in items]
if ims:
    w = 640
    sm = [i.resize((w, int(i.height * w / i.width))) for i in ims]
    H = sum(i.height + 8 for i in sm[::2]) + 400
    sh = Image.new("RGB", (w * 2 + 8, H), "#ccc")
    y = [0, 0]
    for k, i in enumerate(sm):
        c = 0 if y[0] <= y[1] else 1
        sh.paste(i, (c * (w + 8), y[c]))
        y[c] += i.height + 8
    sh.crop((0, 0, w * 2 + 8, max(y))).save(out / "_sheet.png")
print(len(items), out)
