"""女性の体の 3D データ（Human Reference Atlas の 3D Reference Organ、女性の全身）を読む。

BodyParts3D は男性の体で、子宮・卵巣などが無い。女性にしかない器官は、こちらの体の上に描く。
データ: HuBMAP Human Reference Atlas「3D Reference Organ Set for United, Female」（CC BY 4.0）。
初回に cache/anatomy_hra/ へ取ってくる（約370MB）。

座標は BodyParts3D と同じ向きに直す（mm、x=左右で体の左が＋、y=前後で前が−、z=高さ）。
meshes.Body と同じ呼び方（fids・element・triangles・by_name）で使える。部品の名前は、データの中の名前から
頭の「VH_F_」を取り、「_」を空白にしたもの（uterus、left ovary、fallopian tube など）。親の名前を渡すと、子の形もすべて入る。
"""
import json
import struct
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
CACHE = ROOT / "cache" / "anatomy_hra"
URL = "https://cdn.humanatlas.io/digital-objects/ref-organ/united-female/latest/assets/3d-vh-f-united.glb"
CREDIT = "女性の体: HuBMAP Human Reference Atlas 3D Reference Organs（CC BY 4.0）"
DTYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}


def fetch():
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / "united-female.glb"
    if not path.exists():
        req = urllib.request.Request(URL, headers={"User-Agent": "anki-deck-builder/0.1 (study deck generator)"})
        with urllib.request.urlopen(req, timeout=600) as res, open(path, "wb") as f:
            while chunk := res.read(1 << 20):
                f.write(chunk)
    return path


def _matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], np.float64).reshape(4, 4).T
    m = np.eye(4)
    if "scale" in node:
        m = np.diag(list(node["scale"]) + [1.0])
    if "rotation" in node:
        x, y, z, w = node["rotation"]
        r = np.eye(4)
        r[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
        m = r @ m
    if "translation" in node:
        t = np.eye(4)
        t[:3, 3] = node["translation"]
        m = t @ m
    return m


def to_body(v):
    """glTF の座標（m、y が上、z が手前）を、BodyParts3D の向き（mm）にする。"""
    return np.stack([v[:, 0], -v[:, 2], v[:, 1]], axis=1) * 1000.0


def build_cache():
    """GLB を読み、形ごとの三角形と、親子の関係を npz と json に書く。"""
    npz, tree = CACHE / "female.npz", CACHE / "female_tree.json"
    if npz.exists() and tree.exists():
        return npz
    with open(fetch(), "rb") as f:
        f.read(12)
        n, _ = struct.unpack("<I4s", f.read(8))
        g = json.loads(f.read(n))
        n, _ = struct.unpack("<I4s", f.read(8))
        blob = f.read(n)

    def accessor(i):
        a = g["accessors"][i]
        bv = g["bufferViews"][a["bufferView"]]
        width = {"SCALAR": 1, "VEC3": 3}[a["type"]]
        dt = np.dtype(DTYPES[a["componentType"]])
        start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride") or dt.itemsize * width
        if stride == dt.itemsize * width:
            arr = np.frombuffer(blob, dt, a["count"] * width, start)
        else:
            arr = np.ndarray((a["count"], width), dt, blob, start, (stride, dt.itemsize))
        return arr.reshape(a["count"], width) if width > 1 else arr

    nodes = g["nodes"]
    arrays, children = {}, {}

    def name_of(i):
        return nodes[i].get("name", f"node{i}").removeprefix("VH_F_").replace("_", " ").strip().lower()

    def walk(i, parent):
        node = nodes[i]
        m = parent @ _matrix(node)
        key = name_of(i)
        children.setdefault(key, [])
        if "mesh" in node:
            tris = []
            for prim in g["meshes"][node["mesh"]]["primitives"]:
                v = accessor(prim["attributes"]["POSITION"]).astype(np.float64)
                v = (np.c_[v, np.ones(len(v))] @ m.T)[:, :3]
                idx = accessor(prim["indices"]).astype(np.int64).reshape(-1, 3)
                tris.append(to_body(v)[idx])
            got = np.concatenate(tris).astype(np.float32)   # 同じ名前の形が2つあれば、合わせる
            arrays[key] = np.concatenate([arrays[key], got]) if key in arrays else got
        for c in node.get("children", []):
            if name_of(c) != key and name_of(c) not in children[key]:
                children[key].append(name_of(c))
            walk(c, m)

    for r in g["scenes"][g.get("scene", 0)]["nodes"]:
        walk(r, np.eye(4))
    np.savez(npz, **arrays)
    tree.write_text(json.dumps(children, ensure_ascii=False), encoding="utf-8")
    return npz


# 部品の色（render.COLORS と同じ決め方。下の行が上書きする）
COLORS = [
    ("skeletal system", (226, 214, 184)), ("lower limb", (226, 214, 184)),
    ("digestive system", (188, 110, 96)), ("liver", (124, 46, 34)), ("small intestine", (214, 150, 138)),
    ("colon", (176, 112, 98)), ("pancreas", (220, 178, 110)), ("urinary system", (150, 70, 52)),
    ("urinary bladder", (224, 196, 120)), ("heart", (158, 42, 44)), ("lungs", (214, 160, 160)),
    ("spleen", (112, 48, 70)), ("uterus", (206, 104, 116)), ("vagina", (214, 132, 138)),
    ("fallopian tube", (226, 150, 120)), ("ovary", (236, 208, 150)),
    ("ligaments of uterus and ovaries", (225, 215, 200)), ("mammary gland", (232, 176, 168)),
]
# まわりに淡く描く器官と、濃いめに描く「つながる器官」（胎盤は体の外に置かれているので入れない）
AROUND = [(["skeletal system", "lower limb"], 0.3),
          (["liver", "small intestine", "colon", "urinary system", "heart", "lungs", "spleen"], 0.5)]
AROUND_BONE = [(["skeletal system", "lower limb"], 0.5)]   # 骨の図は、骨だけをまわりに描く
RELATED = ["uterus", "ovary", "fallopian tube", "vagina", "urinary bladder"]
RELATED_BY = {"呼吸器": ["trachea", "bronchi", "heart"], "下肢": []}   # 系統ごとの「つながる器官」


class Body:
    """meshes.Body と同じ呼び方で使える、女性の体。"""
    COLORS = COLORS

    def __init__(self):
        self.data = np.load(build_cache())
        self.children = json.loads((CACHE / "female_tree.json").read_text(encoding="utf-8"))
        self.by_name = {k: k for k in self.children}
        self._tri = {}

    def _leaves(self, key, seen=None):
        seen = seen if seen is not None else set()
        if key in seen:
            return set()
        seen.add(key)
        out = {key} if key in self.data else set()
        for c in self.children.get(key, []):
            out |= self._leaves(c, seen)
        return out

    def fids(self, keys):
        if isinstance(keys, str):
            keys = [keys]
        out = set().union(*[self._leaves(k.lower()) for k in keys if not k.startswith("-")])
        for k in keys:
            if k.startswith("-"):
                out -= self._leaves(k[1:].lower())
        return out

    def element(self, fid):
        if fid not in self._tri:
            self._tri[fid] = self.data[fid] if fid in self.data else None
        return self._tri[fid]

    def triangles(self, keys):
        parts = [t for t in (self.element(f) for f in sorted(self.fids(keys))) if t is not None]
        return np.concatenate(parts) if parts else np.zeros((0, 3, 3), np.float32)


if __name__ == "__main__":
    b = Body()
    for k in ("skin", "pelvis", "uterus", "left ovary", "right ovary", "heart", "liver", "placenta", "mammary gland l",
              "vagina", "fallopian tube", "urinary bladder", "skeletal system", "lower limb", "allen brain"):
        t = b.triangles(k)
        print(k, len(t), t.reshape(-1, 3).min(axis=0).round(0) if len(t) else "", t.reshape(-1, 3).max(axis=0).round(0) if len(t) else "")
