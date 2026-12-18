"""BodyParts3D の 3D データを読む（人体の部品ごとのメッシュ）。

データは cache/anatomy/ に取り置く（git には入れない）。配布元:
https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/ （isa_… と partof_… の zip と、部品の一覧の txt）
クレジット: BodyParts3D © ライフサイエンス統合データベースセンター licensed under CC表示 4.0 国際

- 部品（concept。FMA の番号）は、いくつかの要素（element。FJ の番号。OBJ ファイル1つ）の集まり。
- 座標は mm。x=左右（体の左が＋）、y=前後（前が−）、z=高さ。
"""
import csv
import io
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
CACHE = ROOT / "cache" / "anatomy"
ZIPS = ["isa_BP3D_4.0_obj_99.zip", "partof_BP3D_4.0_obj_99.zip"]
CREDIT = "BodyParts3D © ライフサイエンス統合データベースセンター licensed under CC表示 4.0 国際"


BASE = "https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/"
LISTS = [f"{k}_{n}.txt" for k in ("isa", "partof") for n in ("element_parts", "parts_list")]


def fetch():
    """配布元から、無いファイルだけ取ってくる（合わせて約200MB）。"""
    import urllib.request
    CACHE.mkdir(parents=True, exist_ok=True)
    for name in ZIPS + LISTS:
        if not (CACHE / name).exists():
            print("取得:", name)
            req = urllib.request.Request(BASE + name, headers={"User-Agent": "anki-deck-builder/0.1 (study deck generator)"})
            with urllib.request.urlopen(req, timeout=600) as r, open(CACHE / (name + ".part"), "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            (CACHE / (name + ".part")).rename(CACHE / name)


def build_cache():
    """全部の要素の頂点と面を、1つの npz にまとめる（1回だけ。数分かかる）。"""
    out = CACHE / "elements.npz"
    if out.exists():
        return out
    fetch()
    arrays = {}
    for name in ZIPS:
        with zipfile.ZipFile(CACHE / name) as z:
            for info in z.infolist():
                fid = Path(info.filename).stem
                if not info.filename.endswith(".obj") or fid + "_v" in arrays:
                    continue
                vs, fs = [], []
                for line in io.TextIOWrapper(z.open(info), encoding="utf-8", errors="replace"):
                    if line.startswith("v "):
                        vs.append(line[2:].split()[:3])
                    elif line.startswith("f "):
                        idx = [int(p.split("/")[0]) for p in line[2:].split()]
                        for k in range(1, len(idx) - 1):  # 多角形は三角形に分ける
                            fs.append((idx[0], idx[k], idx[k + 1]))
                arrays[fid + "_v"] = np.array(vs, dtype=np.float32)
                arrays[fid + "_f"] = np.array(fs, dtype=np.int32) - 1
    np.savez(out, **arrays)
    return out


class Body:
    def __init__(self):
        self.data = np.load(build_cache())
        self.elements = {}   # {FMA の番号: [FJ の番号]}
        self.names = {}      # {FMA の番号: (英語名, 日本語名)}
        self.by_name = {}    # {英語名（小文字）: FMA の番号}
        for kind in ("isa", "partof"):
            with open(CACHE / f"{kind}_element_parts.txt", encoding="utf-8") as f:
                for r in csv.DictReader(f, delimiter="\t"):
                    self.elements.setdefault(r["concept id"], set()).add(r["element file id"])
            with open(CACHE / f"{kind}_parts_list.txt", encoding="utf-8") as f:
                for r in csv.DictReader(f, delimiter="\t"):
                    self.names.setdefault(r["concept id"], (r["en"], r["kanji"]))
                    self.by_name.setdefault(r["en"].lower(), r["concept id"])
        self._tri = {}

    def concept(self, key):
        """FMA の番号か英語名から、FMA の番号を返す。"""
        if key in self.elements:
            return key
        return self.by_name[key.lower()]

    def fids(self, keys):
        """部品（FMA の番号か英語名。複数可）に入る要素の番号の集合。

        名前の頭に「-」を付けると、その部品の要素を除く（総腸骨動脈に足の動脈が紛れている、など
        データの側の混ざりを外すため）。
        """
        if isinstance(keys, str):
            keys = [keys]
        out = set().union(*[self.elements[self.concept(k)] for k in keys if not k.startswith("-")])
        for k in keys:
            if k.startswith("-"):
                out -= self.elements[self.concept(k[1:])]
        return out

    def element(self, fid):
        """要素1つの三角形 (n, 3, 3)。データに無ければ None。"""
        if fid not in self._tri:
            self._tri[fid] = self.data[fid + "_v"][self.data[fid + "_f"]] if fid + "_v" in self.data else None
        return self._tri[fid]

    def triangles(self, keys):
        """部品（FMA の番号か英語名。複数可）の三角形を (n, 3, 3) で返す。"""
        parts = [t for t in (self.element(f) for f in sorted(self.fids(keys))) if t is not None]
        return np.concatenate(parts) if parts else np.zeros((0, 3, 3), np.float32)
