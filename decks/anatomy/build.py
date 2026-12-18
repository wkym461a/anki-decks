"""人体デッキを作る。

    .venv/bin/python decks/anatomy/build.py             # デッキを作る（無い図だけ描く）
    .venv/bin/python decks/anatomy/build.py --figures   # 図をすべて描き直す（約10分）
    .venv/bin/python decks/anatomy/build.py --only femur,liver   # その ID の図だけ描き直す

1つの部位が1ノート（parts.tsv の1行）で、問いは「図→名称」。
図は BodyParts3D の 3D データから描く（meshes.py が読み、render.py が描く。データは初回に cache/anatomy/ へ取ってくる）。

parts.tsv の列:
    parts  3D データの部品の英語名。「|」で区切ると合わせて赤く塗る（左右や、筋肉の頭ごとに分かれているもの）。
           頭に「-」を付けた部品は除く
    view   図の向き（front / back / left / right）
    ctx    まわりの器官に足す部品（腎動脈なら kidney）。無くてよい。種類ごとのまわりの器官は render.py の AROUND
    en     英語名（空なら parts の1つ目）
    sex    その器官がある性（m＝男性だけ、f＝女性だけ、空＝男女とも）。図の左下の記号になる
    body   f なら女性の体のデータ（female.py）の上に描く。空なら sex が f の行だけ女性の体
"""
import argparse
import sys
import multiprocessing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DECK_DIR))

from ankigen import data, deck  # noqa: E402

FLAGS = {"骨": "IsBone", "筋肉": "IsMuscle", "臓器": "IsOrgan", "血管": "IsVessel", "脳・神経": "IsNerve"}
VESSEL = {"動脈": (204, 44, 40), "静脈": (58, 84, 170)}   # 血管は、臓器の部品に含まれるものも血管の色で描く
MEDIA = DECK_DIR / "media"
_body = None
_female = None


def split(text):
    return [p for p in (text or "").split("|") if p]


def on_female(row):
    """女性の体の上に描く行か（body 列が f。無ければ、女性にしかない器官）。"""
    return (row.get("body") or row.get("sex")) == "f"


def reopen():
    """子のプロセスごとに、3D データのファイルを開き直す（同じファイルの読み位置を取り合わないように）。"""
    import numpy as np
    import female
    import meshes
    _body.data = np.load(meshes.build_cache())
    if _female is not None:
        _female.data = np.load(female.build_cache())


def draw(row):
    """1つの部位の図を描く（別のプロセスで動く）。"""
    import render
    out = MEDIA / f'anat_{row["id"]}.jpg'
    if on_female(row):   # 女性にしかない器官と、女性の体のデータにしか無い器官は、女性の体の上に描く
        import female
        render.figure(_female, split(row["parts"]), row["group"], row["view"] or "front",
                      layers=female.AROUND_BONE if row["group"] == "骨" else female.AROUND,
                      related=female.RELATED_BY.get(row["system"], female.RELATED), out=out, sex=row.get("sex", ""))
        return row["id"]
    render.figure(_body, split(row["parts"]), row["group"], row["view"] or "front", extra=split(row.get("ctx")),
                  related=render.RELATED.get(row["system"], ()),
                  color=VESSEL.get(row["system"]) if row["group"] == "血管" else None,
                  out=out, sex=row.get("sex", ""))
    return row["id"]


def main():
    global _body, _female
    ap = argparse.ArgumentParser()
    ap.add_argument("--figures", action="store_true", help="図をすべて描き直す")
    ap.add_argument("--only", default="", help="この ID（カンマ区切り）の図だけ描き直す")
    args = ap.parse_args()

    config = deck.load_config(DECK_DIR)
    rows = data.read_tsv(DECK_DIR / "parts.tsv")
    only = set(split(args.only.replace(",", "|")))
    MEDIA.mkdir(exist_ok=True)
    todo = [r for r in rows if args.figures or r["id"] in only
            or (not only and not (MEDIA / f'anat_{r["id"]}.jpg').exists())]
    if todo:
        import meshes
        import render
        _body = meshes.Body()
        if any(on_female(r) for r in todo):
            import female
            _female = female.Body()
            for names, _ in female.AROUND + female.AROUND_BONE:
                render.gather(_female, _female.fids(names))
            _female.triangles("skin")
        missing = [(r["id"], p) for r in rows for p in split(r["parts"]) + split(r.get("ctx"))
                   if (not on_female(r) and p.lstrip("-").lower() not in _body.by_name)
                   or (on_female(r) and _female is not None and p.lower() not in _female.by_name)]
        if missing:
            raise ValueError(f"3D データに無い部品: {missing}")
        for layers in render.AROUND.values():   # 子のプロセスと共有するため、先に読んでおく
            for names, _ in layers:
                render.gather(_body, _body.fids(names))
        _body.triangles("skin")
        with multiprocessing.get_context("fork").Pool(4, initializer=reopen) as pool:   # fork: 読んだ 3D データを子と共有する
            for i, rid in enumerate(pool.imap_unordered(draw, todo), 1):
                print(f"図 {i}/{len(todo)}: {rid}", flush=True)
    credit = "BodyParts3D © ライフサイエンス統合データベースセンター licensed under CC表示 4.0 国際"
    credit_f = "HuBMAP Human Reference Atlas 3D Reference Organs（CC BY 4.0）"

    view_ja = {"front": "前・横・上から見た図", "back": "後ろ・横・上から見た図", "left": "左・前・上から見た図",
               "right": "右・前・上から見た図"}
    notes = []
    for r in rows:
        name = f'anat_{r["id"]}.jpg'
        fields = {
            "ID": r["id"], "Name": r["name"], "Kana": r["kana"],
            "NameEn": r.get("en") or split(r["parts"])[0].removeprefix("left "),
            "Group": r["group"], "System": r["system"], "Figure": deck.img(name),
            "View": view_ja[r["view"] or "front"], "Credit": credit_f if on_female(r) else credit,
        }
        fields.update({f: "1" if FLAGS[r["group"]] == f else "" for f in FLAGS.values()})
        notes.append({"id": r["id"], "fields": fields, "tags": [f'{r["group"]}::{r["system"]}'],
                      "media": [MEDIA / name], "warn": "名称と読みが未確認"})
    deck.build(config, notes)


if __name__ == "__main__":
    main()
