"""五度圏の図（主音のカードの裏面）。その調号の長調と短調の位置を塗って示す。

外側の輪が長調、内側の輪が短調（平行調）、いちばん外に調号の数。ハ長調を上に置き、時計回りに ♯ が1つずつ増える。
下の3つの位置は、♯ と ♭ の両方の書き方がある（嬰ヘ長調と変ト長調など）ので、2つ並べて書く。
"""
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Wedge  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from ankigen import maps  # noqa: E402

MARK_FILL, MARK_EDGE = "#ffd84d", "#8a6400"


def circle_image(count, tonic, out):
    """count は調号（♯ の数。♭ は負）、tonic(count, minor) は主音（Note）を返す関数。"""
    font = maps.jp_font()
    fig = plt.figure(figsize=(5.2, 5.2), dpi=130)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(-1.32, 1.32)
    ax.set_ylim(-1.32, 1.32)
    ax.set_aspect(1)
    ax.axis("off")
    here = count % 12
    for p in range(12):
        a = 90 - p * 30
        mine = p == here
        for r0, r1, base in ((0.70, 1.0, "#f3f1ea"), (0.40, 0.70, "#e6e2d6")):
            ax.add_patch(Wedge((0, 0), r1, a - 15, a + 15, width=r1 - r0,
                               facecolor=MARK_FILL if mine else base, edgecolor="white", linewidth=2))
        # 書き方が2つある位置は2行にする（塗った位置では、この調号の書き方を上に）
        counts = sorted((c for c in range(-7, 8) if c % 12 == p), key=lambda c: (c != count, c))
        major = "\n".join(tonic(c, False).name() for c in counts)
        minor = "\n".join(tonic(c, True).name() + "m" for c in counts)
        sign = "/".join("♮" if c == 0 else f"{'♯' if c > 0 else '♭'}{abs(c)}" for c in counts)
        rad = math.radians(a)
        small = len(counts) > 1
        for r, text, size, weight, color in ((0.85, major, 11 if small else 14, "bold", "#222"),
                                             (0.55, minor, 8.5 if small else 11, "normal", "#333"),
                                             (1.15, sign, 13 if sign == "♮" else 8.5, "normal", "#666")):
            ax.text(r * math.cos(rad), r * math.sin(rad), text, fontproperties=font, fontsize=size,
                    fontweight=weight, color=MARK_EDGE if mine and r == 1.15 else color, ha="center", va="center",
                    linespacing=1.0)
    # 塗った位置の縁取り
    a = 90 - here * 30
    ax.add_patch(Wedge((0, 0), 1.0, a - 15, a + 15, width=0.6, facecolor="none", edgecolor=MARK_EDGE, linewidth=2.2))
    # 真ん中には図の名前と読み方（どの調かは塗りで分かるので、主音は書かない。2026-12-22 に利用者の指示で改めた）
    ax.text(0, 0.17, "五度圏", fontproperties=font, fontsize=14, fontweight="bold", color="#222", ha="center", va="center")
    ax.text(0, -0.08, "時計回りに\n♯ が1つ増える\n（完全5度上）", fontproperties=font, fontsize=7.5, color="#555",
            ha="center", va="center", linespacing=1.15)
    ax.text(0, -0.29, "外側は長調、内側は短調", fontproperties=font, fontsize=6.5, color="#555", ha="center", va="center")
    fig.savefig(out, facecolor="white")
    plt.close(fig)
