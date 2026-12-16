"""製造所等（12の区分）の、構造や設備を説明する図を描く。

図は説明用の模式図で、実物の形や寸法のとおりではない。図の中の数字と決まりは、law_facilities.tsv と同じく
政令・規則の条文と照らしたもの。「図→名称」の問いの面にも出すので、図の中に施設の名前は書かない。

座標は横 0〜100、縦 0〜60。地面は GROUND の高さ。
"""
from pathlib import Path

INK = "#30343a"
STEEL = "#cfd6dd"
WALL = "#efe7d8"
OIL = "#e2a53a"
SOIL = "#d9c8a9"
SKY = "#f4f8fb"
NOTE = "#1f4f82"     # 説明の字と引き出し線
GROUND = 12
JP_FONT = Path(__file__).resolve().parent.parent.parent / "assets" / "fonts" / "NotoSansCJK-Regular.ttc"


class Pic:
    def __init__(self, ground=GROUND):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.font_manager import FontProperties
        self.plt = plt
        self.font = FontProperties(fname=str(JP_FONT))
        self.fig = plt.figure(figsize=(9, 5.4), dpi=130)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, 100)
        self.ax.set_ylim(0, 60)
        self.ax.set_axis_off()
        self.ground = ground
        self.rect(0, ground, 100, 60 - ground, SKY, edge=None, z=0)
        self.rect(0, 0, 100, ground, SOIL, edge=None, z=0)
        self.line([(0, ground), (100, ground)], width=1.6, z=1)

    # ---- 形 ----
    def rect(self, x, y, w, h, color, edge=INK, width=1.4, z=2, hatch=None):
        from matplotlib.patches import Rectangle
        self.ax.add_patch(Rectangle((x, y), w, h, facecolor=color, edgecolor=edge or "none",
                                    linewidth=width if edge else 0, zorder=z, hatch=hatch))

    def poly(self, pts, color, edge=INK, width=1.4, z=2):
        from matplotlib.patches import Polygon
        self.ax.add_patch(Polygon(pts, closed=True, facecolor=color, edgecolor=edge, linewidth=width, zorder=z))

    def oval(self, x, y, w, h, color, edge=INK, width=1.4, z=2):
        from matplotlib.patches import Ellipse
        self.ax.add_patch(Ellipse((x, y), w, h, facecolor=color, edgecolor=edge, linewidth=width, zorder=z))

    def round(self, x, y, w, h, color, z=2, r=None):
        from matplotlib.patches import FancyBboxPatch
        r = r if r is not None else min(w, h) / 2
        self.ax.add_patch(FancyBboxPatch((x + r, y + r), w - 2 * r, h - 2 * r, boxstyle=f"round,pad={r}",
                                         facecolor=color, edgecolor=INK, linewidth=1.4, zorder=z))

    def line(self, pts, color=INK, width=1.4, z=3, style="-"):
        xs, ys = zip(*pts)
        self.ax.plot(xs, ys, color=color, linewidth=width, zorder=z, linestyle=style, solid_capstyle="round")

    def arrow(self, a, b, color=INK, width=1.6, both=False, z=5):
        self.ax.annotate("", xy=b, xytext=a, zorder=z,
                         arrowprops={"arrowstyle": "<->" if both else "->", "color": color, "linewidth": width})

    def drum(self, x, y, w=3.2, h=4.6, color=OIL):
        self.rect(x, y, w, h, color, z=3)
        for k in (1 / 3, 2 / 3):
            self.line([(x, y + h * k), (x + w, y + h * k)], width=0.8, z=4)

    def building(self, x, w, h, roof=3.0, color=WALL, base=None):
        """箱の建物と、ゆるい勾配の屋根。"""
        base = self.ground if base is None else base
        self.rect(x, base, w, h, color, z=2)
        self.poly([(x - 1.5, base + h), (x + w + 1.5, base + h), (x + w / 2, base + h + roof)], "#b9c2cb", z=2)

    def wheel(self, x, y, r=2.6):
        self.oval(x, y, r * 2, r * 2, "#3b3f45", z=6)
        self.oval(x, y, r * 0.9, r * 0.9, "#cfd6dd", z=7)

    # ---- 説明の字 ----
    def text(self, x, y, words, size=12.5, color=INK, ha="center", va="center", bold=False, box=None, z=9):
        self.ax.text(x, y, words, fontproperties=self.font, fontsize=size, color=color, ha=ha, va=va, zorder=z,
                     fontweight="bold" if bold else "normal", linespacing=1.35,
                     bbox={"boxstyle": "round,pad=0.3", "facecolor": box, "edgecolor": NOTE, "linewidth": 0.9} if box else None)

    def note(self, x, y, words, to=None, ha="left"):
        """説明の札。to を渡すと、その点まで引き出し線を引く。"""
        if to:
            self.line([(x, y), to], color=NOTE, width=1.0, z=8)
            self.oval(to[0], to[1], 0.9, 0.9, NOTE, edge=NOTE, z=8)
        self.text(x, y, words, size=12, color=NOTE, ha=ha, box="#ffffff")

    def dim(self, a, b, words, side="left"):
        """寸法の矢印と字。"""
        self.arrow(a, b, color=NOTE, both=True)
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if a[0] == b[0]:
            self.text(mx + (-1.2 if side == "left" else 1.2), my, words, size=12, color=NOTE,
                      ha="right" if side == "left" else "left", box="#ffffff")
        else:
            self.text(mx, my + (2.6 if side == "up" else -2.6), words, size=12, color=NOTE, box="#ffffff")

    def save(self, out_path):
        self.fig.savefig(out_path, facecolor="#ffffff")
        self.plt.close(self.fig)


def seizo(p):
    p.building(22, 56, 26)
    p.rect(22, GROUND, 56, 1.2, "#b9b2a2", z=3)                      # 床
    p.round(30, 17, 11, 14, STEEL, z=3, r=3)                         # 反応がま
    p.line([(35.5, 31), (35.5, 35)], width=2)
    p.rect(33.5, 35, 4, 2.2, "#8b949e", z=4)
    p.rect(49, 15, 5, 20, STEEL, z=3)                                # 蒸留塔
    for k in range(1, 6):
        p.line([(49, 15 + k * 3.3), (54, 15 + k * 3.3)], width=0.8, z=4)
    p.round(61, 16, 11, 8, STEEL, z=3, r=3)                          # 受けタンク
    p.line([(41, 24), (49, 24)], width=2.2)
    p.line([(54, 30), (66.5, 30), (66.5, 24)], width=2.2)
    p.arrow((8, 24), (22, 24), width=2.4)
    p.text(10, 27.5, "原料", size=13)
    p.arrow((78, 20), (93, 20), width=2.4)
    p.text(88, 24.5, "製品\n（危険物）", size=13)
    p.note(3, 54, "危険物を製造する施設", ha="left")
    p.note(38, 54, "屋根は軽い不燃材料", to=(50, 40.5))
    p.note(70, 47, "壁・柱・床は不燃材料", to=(78, 34))
    p.note(2, 40, "窓・出入口は防火設備", to=(22, 30))
    p.rect(21.4, 26, 1.2, 7, "#9fc3e0", z=4)
    p.note(3, 5.5, "床は危険物がしみ込まない造り。傾斜と貯留設備を付ける", to=(45, 12.6))
    p.note(78, 5.5, "地階は設けない", ha="left")


def okunai(p):
    p.building(24, 52, 22)
    for sx in (30, 46, 62):                                           # 棚と容器
        p.line([(sx, GROUND), (sx, 30)], width=1.6)
        p.line([(sx + 9, GROUND), (sx + 9, 30)], width=1.6)
        for sy in (GROUND + 0.2, 21):
            p.line([(sx, sy + 0.0), (sx + 9, sy)], width=1.6)
            p.drum(sx + 0.9, sy + 0.3)
            p.drum(sx + 5.0, sy + 0.3)
    p.dim((19, GROUND), (19, 34), "軒高 6 m 未満")
    p.dim((24, 8), (76, 8), "床面積 1,000 m² 以下", side="down")
    p.note(3, 54, "独立した専用の、平家建ての倉庫", ha="left")
    p.note(52, 54, "屋根は軽い不燃材料。天井は設けない", to=(56, 36))
    p.note(80, 40, "壁・柱・床は\n耐火構造", to=(76, 28))
    p.note(80, 24, "容器に入れて\n貯蔵する", to=(71, 24))
    p.note(80, 3.5, "床は地盤面より上", ha="left")


def okugai_tank(p):
    p.rect(36, GROUND, 28, 30, STEEL, z=3)
    p.poly([(36, 42), (64, 42), (50, 46)], "#b9c2cb", z=3)
    p.rect(36.7, GROUND + 0.6, 26.6, 19, OIL, edge=None, z=4)
    p.line([(58, 45), (58, 49), (61, 49), (61, 47.5)], width=2)       # 通気管
    p.rect(20, GROUND, 2, 7, "#9aa0a6", z=3)                          # 防油堤
    p.rect(78, GROUND, 2, 7, "#9aa0a6", z=3)
    p.line([(22, GROUND + 0.5), (78, GROUND + 0.5)], width=2.4, color="#9aa0a6")
    p.line([(64, 16), (72, 16)], width=2.4)                           # 配管と弁
    p.poly([(68, 14.6), (70, 17.4), (70, 14.6), (68, 17.4)], "#8b949e", z=5)
    p.text(50, 27, "危険物", size=13, z=6)
    p.note(3, 54, "屋外にあるタンクで貯蔵する", ha="left")
    p.note(68, 54, "通気管", to=(61, 49))
    p.note(2, 30, "防油堤\n（漏れた危険物を\n外へ流さない）", to=(21, 18))
    p.dim((84, GROUND), (84, 19), "高さ 0.5 m 以上", side="right")
    p.note(22, 5.5, "防油堤の容量は、タンクの容量の 110% 以上", ha="left")
    p.note(68, 36, "まわりに保有空地", ha="left")


def okunai_tank(p):
    p.building(26, 48, 24)
    p.round(35, 17, 30, 13, STEEL, z=3, r=5)
    p.rect(39, 17.6, 22, 6, OIL, edge=None, z=4)
    p.rect(39, GROUND, 2.4, 5, "#8b949e", z=3)
    p.rect(58.6, GROUND, 2.4, 5, "#8b949e", z=3)
    p.line([(50, 30), (50, 44), (80, 44), (80, 41)], width=2)          # 通気管は屋外へ
    p.arrow((26, 23.5), (35, 23.5), color=NOTE, both=True)
    p.note(3, 54, "屋内にあるタンクで貯蔵する", ha="left")
    p.note(50, 54, "タンク専用室（平家建ての建物の中）", to=(40, 38))
    p.note(82, 36, "通気管は\n屋外へ出す", to=(80, 41))
    p.note(3, 30, "タンクと壁の間\n0.5 m 以上", to=(30.5, 23.5), ha="left")
    p.note(20, 5.5, "容量は指定数量の 40 倍以下（第4石油類・動植物油類以外の第4類は 20,000 L 以下）", ha="left")


def chika_tank(p):
    g = p.ground
    p.rect(22, 6, 56, 22, "#e9e4d6", z=2)                              # タンク室
    p.rect(22, 6, 56, 22, "none", width=2.6, z=3)
    p.round(30, 9, 40, 13, STEEL, z=4, r=5.5)
    p.rect(35, 9.6, 30, 6, OIL, edge=None, z=5)
    p.line([(44, 22), (44, g + 16), (47, g + 16), (47, g + 14.5)], width=2)     # 通気管
    p.line([(58, 22), (58, g + 1.5)], width=2)                           # 注入管
    p.rect(56.6, g, 2.8, 1.6, "#8b949e", z=5)
    p.rect(72.5, 7, 1.6, g - 6.5, "#9fc3e0", z=5)                        # 漏れを検知する設備（管）
    p.dim((27, 22), (27, g), "0.6 m 以上", side="left")
    p.note(3, 55, "地盤面の下に埋めたタンクで貯蔵する", ha="left")
    p.note(52, 55, "通気管", to=(47, g + 16))
    p.note(66, 47, "注入口", to=(58, g + 1.6))
    p.note(82, 44, "漏れを検知する\n設備", to=(73.3, g - 1))
    p.note(80, 18, "タンク室\n（まわりに\n乾燥砂を詰める）", to=(76, 20))
    p.note(2, 20, "タンクの頂部は\n地盤面より下", ha="left")
    p.text(50, g + 1.6, "地盤面", size=11, color="#6b5f45", z=6)


def kani_tank(p):
    for k, x in enumerate((14, 38, 62)):
        p.rect(x, GROUND, 12, 2, "#8b949e", z=3)                       # 固定する台
        p.round(x + 1, GROUND + 2, 10, 13, STEEL, z=3, r=2)
        p.rect(x + 1.6, GROUND + 2.6, 8.8, 6 - k, (OIL, "#c96f3b", "#d9c24a")[k], edge=None, z=4)
        p.rect(x + 4.6, GROUND + 15, 2.4, 6, "#8b949e", z=4)           # 手動ポンプ
        p.line([(x + 7, GROUND + 20), (x + 11, GROUND + 20)], width=2.2)
        p.line([(x + 5.8, GROUND + 19), (x + 14, GROUND + 14), (x + 14.5, GROUND + 7)], width=1.4, color="#3b3f45")
        p.text(x + 6, GROUND + 11.5, "600 L\n以下", size=11.5, z=6)
    p.dim((79, GROUND + 3), (93, GROUND + 3), "1 m 以上の空地", side="up")
    p.note(3, 54, "小さなタンクで貯蔵する", ha="left")
    p.note(42, 54, "タンクは 1基 600 L 以下", ha="left")
    p.note(3, 43, "1か所に 3基まで。同じ品質の危険物は 1基だけ", ha="left")
    p.note(62, 43, "手動のポンプと給油ホース", to=(68.5, GROUND + 19))
    p.note(20, 5.5, "動かないように、地盤面や架台に固定する", to=(20, GROUND + 1))


def ido_tank(p):
    y = GROUND + 5
    p.rect(14, y, 62, 2.2, "#6b7280", z=3)                             # 車台
    p.poly([(10, y), (10, y + 13), (17, y + 17), (24, y + 17), (24, y)], "#d05f4a", z=4)   # 運転台
    p.rect(12, y + 9, 7, 5.5, "#cfe6f5", z=5)
    p.round(27, y + 2.2, 50, 16, STEEL, z=4, r=7)                      # タンク
    for x in (38, 48, 58, 68):
        p.line([(x, y + 2.6), (x, y + 17.8)], width=1.2, z=5)
    for x in (32.5, 43, 53, 63, 72.5):
        p.rect(x - 1.3, y + 18.2, 2.6, 1.4, "#8b949e", z=5)            # マンホール
    for x in (20, 60, 68):
        p.wheel(x, GROUND + 2.6)
    p.rect(77.5, y + 3, 5, 5, "#111", z=6)                             # 「危」の標識
    p.text(80, y + 5.5, "危", size=13, color="#f2d21b", bold=True, z=7)
    p.rect(26, y - 1, 3, 4.5, "#c0392b", z=6)                          # 消火器
    p.note(3, 54, "車両に固定したタンクで貯蔵する", ha="left")
    p.note(48, 54, "タンクの容量は 30,000 L 以下", to=(52, y + 18))
    p.note(54, 44, "4,000 L 以下ごとに間仕切り", to=(58, y + 12))
    p.note(84, 36, "「危」の標識\n（黒地に黄色）", to=(80, y + 8))
    p.note(2, 40, "消火器を備える", to=(27.5, y + 2))
    p.note(12, 4.5, "置く場所: 屋外の安全な場所か、耐火構造・不燃材料の建物の1階", ha="left")


def okugai(p):
    for x in (18, 30, 42, 54, 66, 78):                                  # 柵
        p.rect(x, GROUND, 1, 9, "#8b949e", z=6)
    for yy in (GROUND + 3.5, GROUND + 7.5):
        p.line([(18, yy), (79, yy)], width=1.6, color="#8b949e", z=6)
    for sx in (24, 44, 62):                                             # 架台と容器
        p.line([(sx, GROUND), (sx, 33)], width=1.6)
        p.line([(sx + 12, GROUND), (sx + 12, 33)], width=1.6)
        for sy in (GROUND + 0.2, 22):
            p.line([(sx, sy), (sx + 12, sy)], width=1.6)
            for k in range(3):
                p.drum(sx + 0.7 + k * 3.8, sy + 0.3)
    p.dim((86, GROUND), (86, 33), "架台の高さ\n6 m 未満", side="right")
    p.note(3, 54, "屋外の場所で、容器に入れて貯蔵する", ha="left")
    p.note(3, 43, "柵などで区画する", to=(18.5, GROUND + 8))
    p.note(52, 54, "屋根も壁もない", ha="left")
    p.note(40, 43, "貯蔵できる危険物は決まっている\n（硫黄、引火点 0℃ 以上の第1石油類、灯油、重油など）", ha="left")
    p.note(18, 5.5, "湿っておらず、排水のよい場所。まわりに保有空地", ha="left")


def kyuyu(p):
    g = p.ground
    p.rect(22, g + 22, 46, 2.6, "#d8dde3", z=4)                         # 屋根（キャノピー）
    p.rect(30, g, 1.6, 22, "#8b949e", z=3)
    p.rect(60, g, 1.6, 22, "#8b949e", z=3)
    p.rect(42, g, 5, 10, "#d05f4a", z=4)                                # 固定給油設備
    p.rect(42.8, g + 6, 3.4, 2.6, "#fff", z=5)
    p.line([(47, g + 7), (51, g + 9), (53.5, g + 5)], width=1.6, color="#3b3f45", z=6)
    p.round(52, g + 1.8, 22, 6.5, "#5b8fc7", z=4, r=2)                  # 自動車
    p.poly([(57, g + 8.3), (59, g + 12.5), (68, g + 12.5), (70.5, g + 8.3)], "#5b8fc7", z=4)
    p.rect(60, g + 8.8, 7.5, 3, "#cfe6f5", z=5)
    p.wheel(57, g + 1.9, r=1.9)
    p.wheel(69, g + 1.9, r=1.9)
    p.round(30, 2.5, 26, 8, STEEL, z=3, r=3.5)                          # 地下の専用タンク
    p.rect(33, 3.0, 20, 3.4, OIL, edge=None, z=4)
    p.line([(44.5, 10.5), (44.5, g)], width=2)
    p.rect(88, g, 2, 12, "#9aa0a6", z=3)                                # 塀
    p.dim((24, g + 16), (68, g + 16), "給油空地: 間口 10 m 以上・奥行 6 m 以上", side="up")
    p.note(3, 56, "自動車の燃料タンクに、直接給油する", ha="left")
    p.note(3, 30, "固定給油設備", to=(42, g + 8))
    p.note(62, 5, "専用タンクは地盤面の下に埋める", to=(54, 7))
    p.note(84, 34, "まわりに\n高さ 2 m 以上の塀\n（耐火構造か\n不燃材料）", to=(89, g + 12))


def hanbai(p):
    g = p.ground
    p.rect(24, g, 52, 36, WALL, z=2)                                    # 建物（上の階がある）
    p.line([(24, g + 16), (76, g + 16)], width=1.4)
    for x in (30, 43, 56, 66):
        p.rect(x, g + 22, 6, 8, "#cfe6f5", z=3)
    p.rect(24, g + 13, 52, 3, "#c96f3b", z=3)                           # 店の看板のひさし
    p.rect(28, g, 44, 13, "#fbf7ee", z=3)                               # 1階の店
    for sy in (g + 1, g + 6.5):                                         # 棚と容器
        p.line([(30, sy), (52, sy)], width=1.4, z=4)
        for k in range(6):
            p.rect(30.8 + k * 3.5, sy + 0.2, 2.6, 3.6, (OIL, "#c96f3b", "#7fae6b")[k % 3], z=4)
    p.rect(57, g, 12, 5, "#b98f5a", z=4)                                # カウンター
    p.note(3, 56, "店舗で、容器に入ったまま販売する", ha="left")
    p.note(2, 30, "容器入りの\n危険物", to=(31, g + 8.5))
    p.note(80, 44, "建物の 1階に設ける", to=(74, g + 8))
    p.note(80, 26, "上の階は\nほかの用途でもよい", ha="left")
    p.note(10, 5.5, "扱う量で 2 種類:  指定数量の 15 倍以下 ／ 15 倍を超え 40 倍以下", ha="left")


def iso(p):
    g = p.ground
    p.rect(6, g, 13, 14, STEEL, z=3)                                    # 送り出す側のタンク
    p.poly([(6, g + 14), (19, g + 14), (12.5, g + 16.5)], "#b9c2cb", z=3)
    p.rect(24, g, 7, 6, "#d05f4a", z=4)                                 # ポンプ
    p.oval(27.5, g + 3, 4, 4, "#8b949e", z=5)
    p.line([(19, g + 3), (24, g + 3)], width=3, color="#6b7280")
    p.line([(31, g + 3), (36, g + 3), (36, g + 7), (64, g + 7), (64, g + 3), (80, g + 3)], width=3, color="#6b7280")
    for x in (40, 48, 56):
        p.rect(x, g, 1.2, 6.4, "#8b949e", z=3)                         # 配管の支え
    p.rect(46, g - 1.2, 8, 1.2, "#7c8791", z=2)                         # 道路
    p.rect(80, g, 15, 20, WALL, z=3)                                    # 受け取る側の工場
    p.rect(88, g + 20, 3, 8, "#9aa0a6", z=3)
    p.line([(33, g), (33, g + 30)], style="--", color=NOTE, width=1.2)
    p.line([(72, g), (72, g + 30)], style="--", color=NOTE, width=1.2)
    p.arrow((40, g + 12), (60, g + 12), width=2.2)
    p.text(50, g + 15.5, "危険物を送る", size=12.5)
    p.note(3, 56, "配管とポンプで、危険物を離れた場所へ送る", ha="left")
    p.note(18, 44, "ポンプ", to=(27.5, g + 6))
    p.note(36, 44, "配管（敷地の外まで延びる）", to=(38, g + 7))
    p.text(33, g + 33, "敷地の境界", size=11, color=NOTE)
    p.text(72, g + 33, "敷地の境界", size=11, color=NOTE)
    p.note(14, 5, "敷地の中だけで終わる配管は、これに当たらない", ha="left")


def ippan(p):
    g = p.ground
    p.building(8, 30, 20)
    p.round(18, g + 1.5, 16, 11, STEEL, z=3, r=3)                       # ボイラー
    p.poly([(15, g + 5), (18.5, g + 6.5), (15, g + 8)], "#e2572c", z=5)  # バーナーの炎
    p.rect(10.5, g + 4.5, 4.5, 4, "#8b949e", z=4)
    p.line([(26, g + 12.5), (26, g + 24)], width=2.4)                   # 煙突
    p.rect(40, g + 14, 14, 3, "#6b7280", z=3)                           # 充塡の設備（上から詰める）
    p.rect(41, g, 1.6, 14, "#8b949e", z=3)
    p.line([(50, g + 14), (50, g + 9.5)], width=2.4)
    p.rect(46, g + 1.8, 20, 1.6, "#6b7280", z=3)                        # ローリー
    p.round(47, g + 3.2, 16, 6, STEEL, z=4, r=2.6)
    p.poly([(63.5, g + 1.8), (63.5, g + 8), (67, g + 8), (69, g + 5), (69, g + 1.8)], "#d05f4a", z=4)
    p.wheel(51, g + 1.5, r=1.5)
    p.wheel(65, g + 1.5, r=1.5)
    p.rect(76, g, 18, 14, "#fbf7ee", z=2)                               # 塗装
    p.round(81, g + 2, 8, 6, "#5b8fc7", z=4, r=1.5)
    p.line([(78, g + 9), (80.5, g + 7)], width=2.2, color="#3b3f45")
    for k in range(3):
        p.line([(80.7, g + 6.8), (82.5 + k * 0.4, g + 5.2 + k * 0.7)], width=0.8, color="#5b8fc7", style=":")
    p.note(3, 56, "給油・販売・移送のどれにも当たらない、危険物の取扱い", ha="left")
    p.note(3, 44, "ボイラーで\n燃料として使う", to=(20, g + 12))
    p.note(40, 44, "タンクローリーに\n詰める", to=(50, g + 13))
    p.note(76, 44, "吹付けで\n塗装する", to=(84, g + 9))
    p.note(22, 5, "位置・構造・設備の基準は、危険物を製造する施設と同じ", ha="left")


FIGURES = {
    "seizo": seizo, "okunai": okunai, "okugai-tank": okugai_tank, "okunai-tank": okunai_tank,
    "chika-tank": chika_tank, "kani-tank": kani_tank, "ido-tank": ido_tank, "okugai": okugai,
    "kyuyu": kyuyu, "hanbai": hanbai, "iso": iso, "ippan": ippan,
}
HIGH_GROUND = {"chika-tank": 32, "kyuyu": 16}   # 地面の下を広く見せる図の、地面の高さ


def draw(name, out_path):
    p = Pic(ground=HIGH_GROUND.get(name, GROUND))
    FIGURES[name](p)
    p.save(out_path)


if __name__ == "__main__":   # 全部の図を build/facilities/ に描く（見た目の確認用）
    out = Path(__file__).resolve().parent.parent.parent / "build" / "facilities"
    out.mkdir(parents=True, exist_ok=True)
    for name in FIGURES:
        draw(name, out / f"{name}.png")
    print(out)
