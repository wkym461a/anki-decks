"""第4類の物質の構造式（骨格構造式）を描く。

炭素と、炭素に付く水素は書かない。線の端と折れ目が炭素。酸素・窒素などは文字で書く。
二重結合の2本目の線は、ベンゼン環の図と同じく、となりの結合にくっつける。
原子の位置は、結合の長さを 1 として、30°刻みの向きで手で決めている（外部のライブラリは使わない）。
"""
import math
from pathlib import Path

INK = "#22252a"
COLORS = {"O": "#c0392b", "N": "#2456a6", "S": "#a67c00", "Cl": "#1e8449"}
UNIT_INCH = 0.62        # 結合1本ぶんを何インチで描くか
LINE_WIDTH = 3.2
FONT_SIZE = 19
HALF_CHAR = 0.19        # 文字1つの幅の半分（結合の長さを 1 として）
LABEL_RADIUS = 0.33     # 文字のある原子では、結合の線をこれだけ手前で止める
GAP = 0.17              # 二重結合の2本の線の間隔
MARGIN = 0.42           # 図のまわりの余白（文字の高さの半分より少し大きく）
DPI = 200
CAPTION_SIZE = 14       # 図の下に書く名前の字の大きさ
CAPTION_HALF = 0.2      # その字の高さの半分（結合の長さを 1 として）
JP_FONT = Path(__file__).resolve().parent.parent.parent / "assets" / "fonts" / "NotoSansCJK-Regular.ttc"


class Mol:
    """原子と結合を足していく入れ物。"""

    def __init__(self):
        self.atoms = []   # {"x", "y", "label", "anchor"}
        self.bonds = []   # {"a", "b", "order", "center"}  center は環の中心（環の中の結合だけ）
        self.captions = []  # (x, y, 文字)。いくつか並べた図で、それぞれの下に書く名前

    def atom(self, x, y, label=None, anchor="c"):
        self.atoms.append({"x": x, "y": y, "label": label, "anchor": anchor})
        return len(self.atoms) - 1

    def grow(self, parent, angle, label=None, order=1, anchor="c"):
        """parent から angle（度）の向きに、結合1本ぶん離れた原子を足す。"""
        p = self.atoms[parent]
        i = self.atom(p["x"] + math.cos(math.radians(angle)), p["y"] + math.sin(math.radians(angle)), label, anchor)
        self.bond(parent, i, order)
        return i

    def bond(self, a, b, order=1, center=None):
        self.bonds.append({"a": a, "b": b, "order": order, "center": center})

    def chain(self, start, labels, first_angle=30):
        """start から、上がる・下がるを交互にくり返すジグザグの鎖を伸ばす。labels は足す原子の文字（炭素は None）。"""
        out, at, angle = [], start, first_angle
        for label in labels:
            spec = label if isinstance(label, tuple) else (label, "c")
            at = self.grow(at, angle, spec[0], anchor=spec[1])
            out.append(at)
            angle = -angle
        return out

    def ring(self, cx=0.0, cy=0.0, labels=None):
        """頂点が上を向いた六角形の環（ベンゼン環）。頂点は上から反時計回りに 0〜5。1つおきの辺が二重結合。"""
        labels = labels or {}
        idx = [self.atom(cx + math.cos(math.radians(90 + 60 * k)), cy + math.sin(math.radians(90 + 60 * k)), labels.get(k))
               for k in range(6)]
        for k in range(6):
            self.bond(idx[k], idx[(k + 1) % 6], 2 if k % 2 == 0 else 1, center=(cx, cy))
        return idx


def _zigzag(labels, first_angle=30):
    """左端から始まるジグザグの鎖だけの分子。labels[0] が左端の原子。"""
    m = Mol()
    first = labels[0] if isinstance(labels[0], tuple) else (labels[0], "c")
    start = m.atom(0, 0, first[0], first[1])
    return m, [start] + m.chain(start, labels[1:], first_angle)


OH, HO = ("OH", "l"), ("HO", "r")   # 文字の左端（右端）の原子を、結合の位置に置く


def diethyl_ether():
    return _zigzag([None, None, "O", None, None])[0]


def carbon_disulfide():
    m = Mol()
    s1 = m.atom(0, 0, "S")
    c = m.grow(s1, 0, "C", order=2)
    m.grow(c, 0, "S", order=2)
    return m


def acetaldehyde():
    m, a = _zigzag([None, None])
    m.grow(a[1], 90, "O", order=2)
    return m


def propylene_oxide():
    m = Mol()
    c1 = m.atom(0, 0)
    c2 = m.grow(c1, 0)
    o = m.grow(c1, 60, "O")
    m.bond(c2, o)
    m.grow(c1, 210)
    return m


def benzene():
    m = Mol()
    m.ring()
    return m


def toluene():
    m = Mol()
    r = m.ring()
    m.grow(r[0], 90)
    return m


def n_hexane():
    return _zigzag([None] * 6)[0]


def ethyl_acetate():
    m, a = _zigzag([None, None, "O", None, None])
    m.grow(a[1], 90, "O", order=2)
    return m


def methyl_ethyl_ketone():
    m, a = _zigzag([None] * 4)
    m.grow(a[1], 90, "O", order=2)
    return m


def acetone():
    m, a = _zigzag([None] * 3)
    m.grow(a[1], 90, "O", order=2)
    return m


def pyridine():
    m = Mol()
    m.ring(labels={3: "N"})
    return m


def diethylamine():
    m, a = _zigzag([None, None, "N", None, None])
    n = m.atoms[a[2]]
    m.atom(n["x"], n["y"] - 0.47, "H")   # 窒素に付く水素は、結合の無い下側に書く
    return m


def methyl_acetate():
    m, a = _zigzag([None, None, "O", None])
    m.grow(a[1], 90, "O", order=2)
    return m


def ethyl_formate():
    m, a = _zigzag([None, "O", None, None], first_angle=-30)
    m.grow(a[0], 90, "O", order=2)
    return m


def acrylonitrile():
    m = Mol()
    c1 = m.atom(0, 0)
    c2 = m.grow(c1, 30, order=2)
    c3 = m.grow(c2, -30)
    m.grow(c3, -30, "N", order=3)
    return m


def methanol():
    return _zigzag([None, OH])[0]


def ethanol():
    return _zigzag([None, None, OH])[0]


def n_propanol():
    return _zigzag([None, None, None, OH])[0]


def isopropanol():
    m, a = _zigzag([None] * 3)
    m.grow(a[1], 90, "OH", anchor="l")
    return m


def xylene():
    """キシレンは、メチル基の付く位置が違う3つ（オルト・メタ・パラ）の総称なので、3つ並べる。"""
    m = Mol()
    names = ["オルト体（o-）", "メタ体（m-）", "パラ体（p-）"]
    for n, second in enumerate([30, -30, 270]):   # 2つ目のメチル基が付く頂点の向き
        r = m.ring(cx=n * 3.5)
        m.grow(r[0], 90)
        m.grow(r[{30: 5, -30: 4, 270: 3}[second]], second)
        m.captions.append((n * 3.5, -2.75, names[n]))
    return m


def chlorobenzene():
    m = Mol()
    r = m.ring()
    m.grow(r[0], 90, "Cl", anchor="l")
    return m


def n_butanol():
    return _zigzag([None, None, None, None, OH])[0]


def styrene():
    m = Mol()
    r = m.ring()
    c = m.grow(r[0], 90)
    m.grow(c, 30, order=2)
    return m


def acetic_acid():
    m, a = _zigzag([None, None, OH])
    m.grow(a[1], 90, "O", order=2)
    return m


def acrylic_acid():
    m = Mol()
    c1 = m.atom(0, 0)
    c2 = m.grow(c1, 30, order=2)
    c3 = m.grow(c2, -30)
    m.grow(c3, 30, "OH", anchor="l")
    m.grow(c3, 270, "O", order=2)
    return m


def propionic_acid():
    m, a = _zigzag([None, None, None, OH])
    m.grow(a[2], 270, "O", order=2)
    return m


def aniline():
    m = Mol()
    r = m.ring()
    m.grow(r[0], 90, "NH_2", anchor="l")
    return m


def nitrobenzene():
    m = Mol()
    r = m.ring()
    m.grow(r[0], 90, "NO_2", anchor="l")
    return m


def ethylene_glycol():
    return _zigzag([HO, None, None, OH])[0]


def glycerin():
    m, a = _zigzag([HO, None, None, None, OH])
    m.grow(a[2], 270, "OH", anchor="l")
    return m


def dioctyl_phthalate():
    """フタル酸ビス(2-エチルヘキシル)。ベンゼン環のとなり合う2か所に、同じエステルの鎖が付く。"""
    m = Mol()
    r = m.ring()
    for vertex, up in ((5, 1), (4, -1)):          # 上の鎖と、それを上下にひっくり返した下の鎖
        c = m.grow(r[vertex], 30 * up)            # エステルの炭素
        m.grow(c, -30 * up, "O", order=2)
        o = m.grow(c, 90 * up, "O")               # 鎖は外側（上と下）へ逃がして、2本が重ならないようにする
        ch2 = m.grow(o, 30 * up)
        ch = m.grow(ch2, -30 * up)                # 枝分かれする炭素
        e = m.grow(ch, -90 * up)                  # エチル基
        m.grow(e, -30 * up)
        at, angle = ch, 30 * up                   # ブチル基
        for _ in range(4):
            at = m.grow(at, angle)
            angle = -angle
    return m


STRUCTURES = {f.__name__.replace("_", "-"): f for f in [
    diethyl_ether, carbon_disulfide, acetaldehyde, propylene_oxide, benzene, toluene, n_hexane, ethyl_acetate,
    methyl_ethyl_ketone, acetone, pyridine, diethylamine, methyl_acetate, ethyl_formate, acrylonitrile,
    methanol, ethanol, n_propanol, isopropanol, xylene, chlorobenzene, n_butanol, styrene, acetic_acid,
    acrylic_acid, propionic_acid, aniline, nitrobenzene, ethylene_glycol, glycerin, dioctyl_phthalate,
]}


def _unit(ax, ay, bx, by):
    length = math.hypot(bx - ax, by - ay)
    return (bx - ax) / length, (by - ay) / length, length


def _touch(mol, atom, other, side, exclude):
    """二重結合の2本目の線の端。atom のとなりの結合（side の側にあるもの）にくっつく点を返す。無ければ None。

    side は、結合 atom→other から見て左なら +1、右なら -1。
    """
    a, b = mol.atoms[atom], mol.atoms[other]
    dx, dy, _ = _unit(a["x"], a["y"], b["x"], b["y"])
    for bond in mol.bonds:
        if bond is exclude or atom not in (bond["a"], bond["b"]):
            continue
        p = mol.atoms[bond["b"] if bond["a"] == atom else bond["a"]]
        ux, uy, _ = _unit(a["x"], a["y"], p["x"], p["y"])
        cross = dx * uy - dy * ux                 # 正なら、となりの結合は左側にある
        if cross * side > 0.2:
            t = GAP / abs(cross)
            return a["x"] + ux * t, a["y"] + uy * t
    return None


def draw(name, out_path):
    """STRUCTURES の name の構造式を out_path に描き、カードで表示する幅（px）を返す。

    図は分子の大きさぴったりに切る。表示する幅は画像の半分（細かい画面でもぼやけないよう、倍の細かさで描く）。
    こうすると、どの物質でも結合1本の長さが同じに見える。
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    mol = STRUCTURES[name]()
    xs, ys = [a["x"] for a in mol.atoms], [a["y"] for a in mol.atoms]
    # 文字が右や左にはみ出すぶんを見込んで、図の範囲を決める
    left = min(a["x"] - (HALF_CHAR * 2 * (len(_plain(a["label"])) - 1) if a["anchor"] == "r" else 0) for a in mol.atoms)
    right = max(a["x"] + (HALF_CHAR * 2 * (len(_plain(a["label"])) - 1) if a["anchor"] == "l" else 0) for a in mol.atoms)
    bottom = min(ys + [y - CAPTION_HALF for _, y, _ in mol.captions])
    width = right - left + MARGIN * 2
    height = max(ys) - bottom + MARGIN * 2
    cx, cy = (left + right) / 2, (bottom + max(ys)) / 2
    fig = plt.figure(figsize=(width * UNIT_INCH, height * UNIT_INCH), dpi=DPI)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(cx - width / 2, cx + width / 2)
    ax.set_ylim(cy - height / 2, cy + height / 2)
    ax.set_axis_off()

    def line(x0, y0, x1, y1):
        ax.plot([x0, x1], [y0, y1], color=INK, linewidth=LINE_WIDTH, solid_capstyle="round")

    def trimmed(i, j, off=0.0):
        """結合 i–j の線の両端。文字のある原子の側は手前で止める。off は、結合に直角な向きへのずらし。"""
        a, b = mol.atoms[i], mol.atoms[j]
        dx, dy, length = _unit(a["x"], a["y"], b["x"], b["y"])
        s0 = LABEL_RADIUS if a["label"] else 0.0
        s1 = length - (LABEL_RADIUS if b["label"] else 0.0)
        ox, oy = -dy * off, dx * off
        return a["x"] + dx * s0 + ox, a["y"] + dy * s0 + oy, a["x"] + dx * s1 + ox, a["y"] + dy * s1 + oy

    for bond in mol.bonds:
        i, j, order = bond["a"], bond["b"], bond["order"]
        a, b = mol.atoms[i], mol.atoms[j]
        if order == 3:
            for off in (-GAP, 0, GAP):
                line(*trimmed(i, j, off))
            continue
        if order == 2 and (a["label"] or b["label"]) and bond["center"] is None:
            for off in (-GAP / 2, GAP / 2):       # C=O のように端が文字のときは、2本を同じ長さで並べる
                line(*trimmed(i, j, off))
            continue
        line(*trimmed(i, j))
        if order == 2:
            dx, dy, _ = _unit(a["x"], a["y"], b["x"], b["y"])
            if bond["center"] is not None:        # 環の中の二重結合は、環の内側に2本目を引く
                side = 1 if dx * (bond["center"][1] - a["y"]) - dy * (bond["center"][0] - a["x"]) > 0 else -1
            else:                                 # 鎖の二重結合は、となりの結合がある側に引く
                side = 1 if (_touch(mol, i, j, 1, bond) or _touch(mol, j, i, -1, bond)) else -1
            x0, y0, x1, y1 = trimmed(i, j, GAP * side)
            start = None if a["label"] else _touch(mol, i, j, side, bond)
            end = None if b["label"] else _touch(mol, j, i, -side, bond)
            line(*(start or (x0, y0)), *(end or (x1, y1)))

    for a in mol.atoms:
        if not a["label"]:
            continue
        first = _plain(a["label"])
        symbol = "Cl" if first.startswith("Cl") else next((c for c in first if c != "H"), "H")
        color = COLORS.get(symbol, INK)
        text = r"$\mathrm{" + a["label"] + "}$"
        if a["anchor"] == "l":
            ax.text(a["x"] - HALF_CHAR, a["y"], text, ha="left", va="center_baseline", fontsize=FONT_SIZE, color=color)
        elif a["anchor"] == "r":
            ax.text(a["x"] + HALF_CHAR, a["y"], text, ha="right", va="center_baseline", fontsize=FONT_SIZE, color=color)
        else:
            ax.text(a["x"], a["y"], text, ha="center", va="center_baseline", fontsize=FONT_SIZE, color=color)
    if mol.captions:
        from matplotlib.font_manager import FontProperties
        font = FontProperties(fname=str(JP_FONT), size=CAPTION_SIZE)
        for x, y, words in mol.captions:
            ax.text(x, y, words, ha="center", va="center", fontproperties=font, color=INK)
    fig.savefig(out_path, facecolor="#ffffff")
    plt.close(fig)
    return round(width * UNIT_INCH * DPI / 2)


def _plain(label):
    """文字の数を数えるために、下付きの記号を除く。"""
    return (label or "").replace("_", "")
