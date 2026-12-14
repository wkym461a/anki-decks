"""周期表の図を描く（元素デッキ用）。1マスを赤く塗って「この元素はどこか」を示す。

図に日本語は入れない（族と周期の番号、元素記号、原子番号だけ）ので、日本語フォントは要らない。
背景は透明で、昼の見た目でも夜間モードでも読める色にしてある。
ランタノイドとアクチノイドは下の2段に分け、本体の第3族のところには行き先の印のマスを置く。
"""
from collections import namedtuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

Pos = namedtuple("Pos", "period group fblock col row")  # col と row は図の中のマス（1始まり。row は下の2段が 8.5 と 9.5）
PERIOD_END = [2, 10, 18, 36, 54, 86, 118]

CELL = "#dedad0"       # ふつうのマス
SAME = "#f3cf9a"       # 同じ分類の元素
TARGET = "#d93025"     # 問いの元素
LABEL = "#8a8e95"      # 族と周期の番号
TEXT = "#22252a"


def position(z):
    """原子番号から、周期・族と、図の中の場所を返す。"""
    period = next(i for i, end in enumerate(PERIOD_END, 1) if z <= end)
    idx = z - (PERIOD_END[period - 2] + 1 if period > 1 else 1)
    if period == 1:
        group = 1 if idx == 0 else 18
    elif period <= 3:
        group = idx + 1 if idx < 2 else idx + 11
    elif period <= 5:
        group = idx + 1
    elif idx < 2:
        group = idx + 1
    elif idx <= 16:  # ランタノイドとアクチノイド（15個ずつ）。下の段の3列目から並べる
        return Pos(period, 3, True, idx + 1, period + 2.5)
    else:
        group = idx - 13
    return Pos(period, group, False, group, period)


class Table:
    """マスを1回だけ描いておき、元素ごとに色だけ変えて保存する。"""

    def __init__(self, symbols, categories=None):
        """symbols は {原子番号: 記号}。categories は {原子番号: 分類}（同じ分類を薄く塗るのに使う）。"""
        self.symbols, self.categories = symbols, categories or {}
        self.fig = plt.figure(figsize=(18.9 * 0.6, 11.1 * 0.6), dpi=100)
        ax = self.ax = self.fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0.1, 19.0)
        ax.set_ylim(10.7, -0.4)
        ax.axis("off")
        self.fig.patch.set_alpha(0)
        self.cells, self.texts, self.numbers = {}, {}, {}
        for z in symbols:
            p = position(z)
            self.cells[z] = self._cell(p.col, p.row)
            self.texts[z] = ax.text(p.col + 0.5, p.row + 0.52, symbols[z], ha="center", va="center",
                                    fontsize=13, color=TEXT)
            self.numbers[z] = ax.text(p.col + 0.5, p.row + 0.52, str(z), ha="center", va="center",
                                      fontsize=12, color=TEXT)
        # 第3族の、下の段へ続くマス（6周期と7周期）
        self.marks = {6: self._cell(3, 6, fill=False), 7: self._cell(3, 7, fill=False)}
        # 問いの図では、そのマスに下の段のどの番号が入るかを書く
        first = {period: min(z for z in symbols if position(z).fblock and position(z).period == period)
                 for period in self.marks}
        self.mark_texts = {period: ax.text(3.5, period + 0.52, f"{first[period]}–{first[period] + 14}",
                                           ha="center", va="center", fontsize=8.5, color=LABEL)
                           for period in self.marks}
        for g in range(1, 19):
            top = 1 if g in (1, 18) else 2 if g in (2, 13, 14, 15, 16, 17) else 4
            ax.text(g + 0.5, top - 0.3, str(g), ha="center", va="center", fontsize=10, color=LABEL)
        for period in range(1, 8):
            ax.text(0.6, period + 0.5, str(period), ha="center", va="center", fontsize=10, color=LABEL)

    def _cell(self, col, row, fill=True):
        r = Rectangle((col + 0.04, row + 0.04), 0.92, 0.92, facecolor=CELL if fill else "none",
                      edgecolor="none" if fill else LABEL, linewidth=1.2, linestyle="--" if not fill else "-")
        self.ax.add_patch(r)
        return r

    def save(self, z, path, show_symbols):
        """z のマスを赤く塗って保存する。show_symbols が偽なら、記号の代わりに原子番号を出す（問いの図）。"""
        target = position(z)
        for n, cell in self.cells.items():
            same = show_symbols and n != z and self.categories.get(n) == self.categories.get(z, "-")
            cell.set_facecolor(TARGET if n == z else SAME if same else CELL)
            t = self.texts[n]
            t.set_visible(show_symbols)
            self.numbers[n].set_visible(not show_symbols)
            for label in (t, self.numbers[n]):
                label.set_color("#ffffff" if n == z else TEXT)
                label.set_fontweight("bold" if n == z else "normal")
        for period, mark in self.marks.items():
            hit = target.fblock and target.period == period
            mark.set_edgecolor(TARGET if hit else LABEL)
            mark.set_linewidth(2.4 if hit else 1.2)
            self.mark_texts[period].set_visible(not show_symbols)
            self.mark_texts[period].set_color(TARGET if hit else LABEL)
        self.fig.savefig(path, transparent=True)

    def close(self):
        plt.close(self.fig)
