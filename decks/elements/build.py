"""元素デッキを作る。

    .venv/bin/python decks/elements/build.py             # 足りない図だけ描いて .apkg を作る
    .venv/bin/python decks/elements/build.py --tables    # 周期表の図をすべて描き直す
    .venv/bin/python decks/elements/build.py --only 1,11,26,58   # 一部の元素だけ（見た目の確認用）

生データ: elements.tsv、templates/（カードの HTML）。機械的に取れる欄は sync.py が埋める。
"""
import argparse
import re
import sys
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data, deck, ptable  # noqa: E402

SHELL_NAMES = "KLMNOPQ"
RANGES = [(1, 20), (21, 36), (37, 56), (57, 86), (87, 118)]  # タグ「範囲::1-20」など。小分けに覚えるため
# サイト（GitHub Pages）の一覧で、分類ごとにマスに付ける色
CATEGORY_COLORS = {
    "アルカリ金属": "#f7c6c1", "アルカリ土類金属": "#f9dcb0", "遷移金属": "#f6eeb0", "その他の金属": "#d3e8c0",
    "半金属": "#bfe6da", "非金属": "#bcdcf2", "ハロゲン": "#cfd0f5", "貴ガス": "#e6cdf0",
    "ランタノイド": "#f5cfe0", "アクチノイド": "#e6d5c3",
}
SOURCE = ("数値と分類: PubChem　原子量: 4桁の原子量表にならった下書き　"
          "由来と「覚えておきたいこと」: AI の下書き（未確認）")


def minus(text):
    """数値の負号を、読みやすい「−」にする。"""
    return text.replace("-", "−")


def temperature(c):
    if not c:
        return ""
    return f"{minus(format(int(c), ',') if '.' not in c else c)} ℃"


def kind(group):
    """典型元素か遷移元素か。第12族は教科書によって扱いが違う。"""
    if group == 12:
        return "典型元素／遷移元素（扱いが分かれる）"
    return "遷移元素" if 3 <= group <= 11 else "典型元素"


def group_period(r):
    extra = f"（{r['category']}）" if r["category"] in ("ランタノイド", "アクチノイド") else ""
    return f"第{r['group']}族{extra}・第{r['period']}周期"


def shells(text):
    """「2,8,1」を「K 2　L 8　M 1」にする。"""
    return "　".join(f'{SHELL_NAMES[i]}<span class="num"> {n}</span>' for i, n in enumerate(text.split(",")))


def config(text):
    """「[Ne] 3s2 3p1」の電子の数を上付きにする。"""
    return re.sub(r"(\d[spdf])(\d+)", r"\1<sup>\2</sup>", text)


def bullets(text):
    items = [t.strip() for t in text.split("<br>") if t.strip()]
    return "<ul>" + "".join(f"<li>{t}</li>" for t in items) + "</ul>" if items else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tables", action="store_true", help="周期表の図をすべて描き直す")
    ap.add_argument("--only", default="", help="この原子番号だけ作る（カンマ区切り）")
    args = ap.parse_args()
    only = {int(c) for c in args.only.split(",") if c.strip()}

    config_ = deck.load_config(DECK_DIR)
    config_["site"]["legend"] = list(CATEGORY_COLORS.items())
    if only:
        config_["output"] = "sample-" + config_["output"]
    rows = data.read_tsv(DECK_DIR / "elements.tsv")
    media_dir = DECK_DIR / "media"
    media_dir.mkdir(exist_ok=True)
    table = None
    notes = []
    for r in rows:
        z = int(r["number"])
        if only and z not in only:
            continue
        front, back = f"element_{z:03d}_q.png", f"element_{z:03d}_a.png"
        if args.tables or not (media_dir / front).exists() or not (media_dir / back).exists():
            if table is None:  # 図は全元素の記号と分類を使うので、--only のときも全行を渡す
                table = ptable.Table({int(x["number"]): x["symbol"] for x in rows},
                                     {int(x["number"]): x["category"] for x in rows})
            table.save(z, media_dir / front, show_symbols=False)
            table.save(z, media_dir / back, show_symbols=True)
        lo, hi = next(rg for rg in RANGES if rg[0] <= z <= rg[1])
        group = int(r["group"])
        pos = ptable.position(z)  # 下の2段（ランタノイドとアクチノイド）は、1行あけて9行目と10行目
        cell = (f"grid-column:{pos.col};grid-row:{int(pos.row + 0.5) if pos.fblock else pos.row};"
                f"background:{CATEGORY_COLORS.get(r['category'], '#dedad0')}")
        notes.append({
            "site": {"style": cell},
            "id": str(z),
            "fields": {
                "Number": str(z),
                "Symbol": r["symbol"],
                "Name": r["name_ja"],
                "NameEn": r["name_en"],
                "Category": r["category"],
                "Kind": kind(group),
                "State": r["state"],
                "GroupPeriod": group_period(r),
                "AtomicWeight": r["atomic_weight"],
                "Shells": shells(r["shells"]) if r["shells"] else "",
                "ElectronConfig": config(r["electron_config"]),
                "Melting": temperature(r["melting_c"]),
                "Boiling": temperature(r["boiling_c"]),
                "Density": r["density"],
                "SymbolFrom": r["symbol_from"],
                "Origin": r["origin"],
                "Points": bullets(r["points"]),
                "TableFront": deck.img(front, media_dir / front),
                "TableBack": deck.img(back, media_dir / back),
                "Source": SOURCE,
            },
            "media": [media_dir / front, media_dir / back],
            "tags": [f"分類::{r['category']}", f"周期::第{r['period']}周期", f"範囲::{lo}-{hi}"],
            "warn": "" if r.get("checked") else "未確認",
        })
    if table is not None:
        table.close()
    deck.build(config_, notes)


if __name__ == "__main__":
    main()
