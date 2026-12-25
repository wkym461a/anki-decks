"""人が集めた硬貨・紙幣の画像を取り込む。

    .venv/bin/python decks/currencies/collect.py <集めた画像のフォルダ>

自動の取得を断られた公式サイトの画像は、利用者が Claude in Chrome で集めて ZIP で渡す（2026-12-25 から）。
フォルダには <id>_front.<拡張子>・<id>_back.<拡張子>・<id>_both.<拡張子>（1枚に両面）と sources.tsv
（id・面・画像のURL・載っていたページのURL・メモ）がある。これを

  - collected/<id>_front.<拡張子>・collected/<id>_back.<拡張子> に写し（大きい画像は縮める。SVG は中の画像を取り出す）
  - money.tsv の image_url・page_url（表）と back_url・back_page（裏）に出どころを書く（両面が1枚なら back を「=」）

する。collected/ は git に入れない（作り直せないので、消さないこと）。
使わないと決めた画像（EXCLUDE）は取り込まない。
"""
import base64
import csv
import io
import re
import sys
from pathlib import Path

from PIL import Image

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data  # noqa: E402

COLLECTED = DECK_DIR / "collected"
MAX_SIDE = 1000      # これより大きい画像は縮めて写す

# 使わない画像（2026-12-25 に利用者と決めた）。id の先頭で当てる。
EXCLUDE = {
    "mk-n-": "何枚かを扇形に重ねた写真しか無い",
    "ng-n-": "偽造防止の説明図（注釈の線と文字が入っている）",
    "ve-": "小さく（60〜190px）色も薄い",
    "xof-c-": "小さく古い写真",
    "gb-n-5-rbs": "NatWest Group が複製に事前の書面許可を求めている",
    "gb-n-10-rbs": "NatWest Group が複製に事前の書面許可を求めている",
    "gb-n-20-rbs": "NatWest Group が複製に事前の書面許可を求めている",
    "gb-n-50-rbs": "NatWest Group が複製に事前の書面許可を求めている",
    "gb-n-100-rbs": "NatWest Group が複製に事前の書面許可を求めている",
    "mx-c-20": "2026年のワールドカップ記念貨で、表の十二角形の20ペソ貨と図柄が違う",
    "mk-c-1": "旧国名「マケドニア」銘の古い図柄で、表の「北マケドニア」銘の硬貨と違う",
    "mk-c-2": "旧国名「マケドニア」銘の古い図柄で、表の「北マケドニア」銘の硬貨と違う",
    "mk-c-5": "旧国名「マケドニア」銘の古い図柄で、表の「北マケドニア」銘の硬貨と違う",
    # 2回目（2026-12-25）。「<id>:<面>」はその面だけ使わない
    "sz-n-50:back": "旧国名「スワジランド」銘の版（いまはエスワティニ銘）",
    "sz-n-100:back": "旧国名「スワジランド」銘の版（いまはエスワティニ銘）",
    "sz-n-200:back": "旧国名「スワジランド」銘の版で、表（エスワティニ銘）と版が違う",
}
# 画像の一部を切り取る（左, 上, 右, 下 の割合）。ポーランド国立銀行の硬貨の画像は左上に銀行のロゴがある
CROP = {"pl-c-": (0, 0.15, 1, 1)}

COLUMNS = ["id", "code", "kind", "value", "denom", "issuer", "series",
           "image", "image_url", "page_url", "back", "back_url", "back_page", "note"]
COMMENT = """硬貨・紙幣（貨幣のノート。1行が1種類）。現行の（いま発行されている）ものだけ。同じ額面でも発行したところや種類が違えば別の行にする。
id=変えない識別子 / code=通貨（currencies.tsv の code）/ kind=紙幣・硬貨 / value=額面（通貨の単位で。50セントなら 0.5）/ denom=答えに出す額面
issuer=発行したところ / series=券種・シリーズ
表の画像: image=Wikimedia Commons のファイル名 / image_url・page_url=Commons に無いとき、公式サイトの画像とそれが載っているページ
裏の画像: back=Commons のファイル名（「=」なら表の画像に両面が写っている）/ back_url・back_page=公式サイトの画像とページ
collected/<id>_front.*・<id>_back.* があればそれを使う（自動の取得を断られたサイトの画像を、人が集めたもの。collect.py で取り込む）
note=補足 / 選び方と画像は AI が調べたもので未確認"""


def excluded(i):
    return next((why for p, why in EXCLUDE.items() if i == p or (p.endswith("-") and i.startswith(p))), None)


def copy_image(src, dest_stem, crop=None):
    """src を collected/<dest_stem>.<拡張子> に写す。写したファイルの Path を返す。"""
    for old in COLLECTED.glob(dest_stem + ".*"):
        old.unlink()
    if src.suffix.lower() == ".svg":
        # Figma などから書き出した SVG は、中に PNG・JPEG が1枚埋め込まれているだけ。それを取り出す
        m = re.search(r'data:image/(png|jpeg);base64,([A-Za-z0-9+/=\s]+)', src.read_text(errors="ignore"))
        if not m:
            raise ValueError(f"SVG の中に画像が無い: {src.name}")
        im = Image.open(io.BytesIO(base64.b64decode(m[2])))
        ext = "png"
    else:
        im = Image.open(src)
        ext = src.suffix.lower().lstrip(".").replace("jpeg", "jpg")
    if getattr(im, "n_frames", 1) > 1:     # 動く GIF は最初のこまだけ
        im.seek(0)
        im = im.convert("RGBA")
        ext = "png"
    if crop:
        w, h = im.size
        im = im.crop((int(crop[0] * w), int(crop[1] * h), int(crop[2] * w), int(crop[3] * h)))
    changed = crop or ext != src.suffix.lower().lstrip(".").replace("jpeg", "jpg") or max(im.size) > MAX_SIDE
    dest = COLLECTED / f"{dest_stem}.{ext}"
    if not changed:
        dest.write_bytes(src.read_bytes())
        return dest
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    if ext == "jpg" and im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    if ext == "webp":
        dest = dest.with_suffix(".png")
    im.save(dest)
    return dest


def main(folder):
    folder = Path(folder)
    COLLECTED.mkdir(exist_ok=True)
    money = data.read_tsv(DECK_DIR / "money.tsv")
    by_id = {m["id"]: m for m in money}
    with open(folder / "sources.tsv", encoding="utf-8") as f:
        sources = [r for r in csv.DictReader(f, delimiter="\t") if r.get("面")]
    files = {}
    for p in folder.iterdir():
        m = re.match(r"(.+)_(front|back|both)\.\w+$", p.name)
        if m:
            files[(m[1], m[2])] = p
    done, skipped = set(), {}
    for r in sources:
        i, side = r["id"], r["面"]
        if i not in by_id:
            print(f"[warn] money.tsv に無い: {i}")
            continue
        why = excluded(i) or EXCLUDE.get(f"{i}:{side}")
        if why:
            skipped[i if why == excluded(i) else f"{i}:{side}"] = why
            continue
        src = files.get((i, side))
        if not src:
            print(f"[warn] ファイルが無い: {i} {side}")
            continue
        m = by_id[i]
        crop = next((c for p, c in CROP.items() if i.startswith(p)), None)
        url, page = r["画像のURL"], r["載っていたページのURL"]
        if side == "both":
            if (i, "front") in files and (i, "back") in files:
                continue       # 表と裏が別にもあるなら、そちらを使う
            copy_image(src, f"{i}_front", crop)
            m.update(image="", image_url=url or page, page_url=page, back="=", back_url="", back_page="")
        elif side == "front":
            copy_image(src, f"{i}_front", crop)
            m.update(image="", image_url=url or page, page_url=page)
            if m.get("back") == "=":
                m["back"] = ""
        else:
            copy_image(src, f"{i}_back", crop)
            m.update(back="", back_url=url or page, back_page=page)
        if m["note"].startswith("画像なし"):
            m["note"] = ""
        done.add(i)
    data.write_tsv(DECK_DIR / "money.tsv", money, COLUMNS, COMMENT)
    print(f"取り込んだ種類 {len(done)}、使わなかった種類 {len(skipped)}")
    for i, why in sorted(skipped.items()):
        print(f"  使わない {i}: {why}")


if __name__ == "__main__":
    main(sys.argv[1])
