"""日本の鉄道デッキの正本（lines.tsv・stations.tsv）と地図用の形（cache/japan_railways/geo.pkl）を作る。

    .venv/bin/python decks/japan_railways/sync.py            # 取ってある記事で作り直す
    .venv/bin/python decks/japan_railways/sync.py --refresh  # ウィキペディアの記事を取り直す

2026-12-23 に利用者と決めたこと:
- 路線は「運営会社＋路線名」（「JR東海 東海道新幹線」「名古屋鉄道 名古屋本線」「札幌市営地下鉄 南北線」）。
  会社・路線の名前は正式名でなく、案内（路線図・駅の案内）で使われる名前（東京メトロ、Osaka Metro、つくばエクスプレス）。
  JR の「本線」はそろえず、一般に使われている方（日本語版ウィキペディアの記事名）。
- 複数の会社にまたがる路線は会社ごとに分ける（JR東日本・JR東海・JR西日本 の東海道線は別。起終点も会社の区間で）。
- 入れるのは普通の鉄道と、モノレール・新交通。路面電車・ケーブルカー・トロリーバスは入れない。
  境目の京阪京津線・石山坂本線、嵐電、東急世田谷線、ガイドウェイバス（ゆとりーとライン）は入れる。貨物専用の線は入れない。
- 駅名は「駅名」（「名古屋駅」）。同じ名前の駅がほかの都道府県にもあれば都道府県を付ける（「伏見駅（愛知県）」。全駅で比べる）。同じ都道府県で重なれば会社名を前に付ける。
- 主要駅（どれか1つ以上）: 起終点（入れる路線の起点・終点）、乗換駅、高速鉄道駅（新幹線の駅）、
  乗降客数TOP100（同じ駅の会社を合算した順位）。
- 乗換駅（2026-12-23 に利用者が決めた）: 日本語版ウィキペディアの駅の記事の情報欄（駅情報）の「乗換」の欄で、
  このデッキに入るほかの駅と乗り換えられるとされている駅（名鉄名古屋と名古屋など、名前の違う駅も）と、
  1つの駅に2路線以上が通る駅（同じ会社の別路線も数える）。
  駅は、同じ名前で 1.2km 以内のものを会社をまたいで1つにまとめるが、別々の記事に書かれている駅
  （同じ名前でも別の駅）はまとめない。記事は、駅名＋「駅」の記事（曖昧さ回避なら、そこに並ぶ記事）のうち、
  座標が近いもの（座標が無ければ会社の名前が出てくるもの）。

データ:
- 路線と駅: 国土数値情報（鉄道）N02 2025年（CC BY 4.0）。
- 乗降客数: 国土数値情報（駅別乗降客数）S12 2025年（CC BY 4.0）。2024年度の1日の乗降客数。
- 起点・終点と JR の路線の呼び名: 日本語版ウィキペディアの路線の記事の情報欄（起点・終点）。
"""
import argparse
import collections
import io
import json
import math
import re
import sys
import urllib.parse
import urllib.request
import warnings
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import MultiLineString, Point
from shapely.ops import linemerge, unary_union

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "decks" / "world_cities"))
from ankigen import data, jpmaps  # noqa: E402
import sync as wc  # noqa: E402  （世界の主要都市デッキの取得の道具を使い回す）

warnings.filterwarnings("ignore", category=UserWarning)

CACHE = ROOT / "cache" / "japan_railways"
KSJ = ROOT / "cache" / "ksj"
N02 = ("https://nlftp.mlit.go.jp/ksj/gml/data/N02/N02-25/N02-25_GML.zip", "N02-25_GML/UTF-8/N02-25_{}.geojson")
S12 = ("https://nlftp.mlit.go.jp/ksj/gml/data/S12/S12-25/S12-25_GML.zip",
       "S12-25_GML/UTF-8/S12-25_NumberOfPassengers.geojson")
PAX_YEAR = 2024          # 乗降客数の年度（S12_061）
PAX_TOP = 100

# 入れる鉄道の区分（N02_001）。11 普通鉄道JR・12 普通鉄道・14 懸垂式・15 跨座式・16 案内軌条式・
# 22〜24 軌道のモノレール・新交通・25 そのほかの軌道（リニモ）。13 ケーブルカー・17 トロリーバスは入れない。
# 21 軌道は路面電車がほとんどなので、普通の電車が走る線と、利用者が入れると決めた線だけ入れる（TRAM_KEEP）
TYPES = {"11", "12", "14", "15", "16", "22", "23", "24", "25"}
TRAM_KEEP_OP = {"大阪市高速電気軌道"}
TRAM_KEEP = {("京阪電気鉄道", "京津線"), ("京阪電気鉄道", "石山坂本線"), ("京福電気鉄道", "嵐山本線"),
             ("京福電気鉄道", "北野線"), ("東急電鉄", "世田谷線"), ("名古屋鉄道", "豊川線"),
             ("近畿日本鉄道", "けいはんな線")}
# 普通鉄道の区分でも、路面電車の網の一部として路面電車の車両が走る線は入れない
DROP = {("北海道旅客鉄道", "留萌線"),   # 2026-03-31 に廃止
        ("富山地方鉄道", "富山港線"), ("広島電鉄", "宮島線"), ("万葉線", "新湊港線"), ("伊予鉄道", "城北線"),
        }
# 会社の名前（案内で使われる名前）。無い会社は N02 の名前のまま
OP_NAME = {
    "北海道旅客鉄道": "JR北海道", "東日本旅客鉄道": "JR東日本", "東海旅客鉄道": "JR東海", "西日本旅客鉄道": "JR西日本",
    "四国旅客鉄道": "JR四国", "九州旅客鉄道": "JR九州",
    "東京地下鉄": "東京メトロ", "東京都": "都営地下鉄", "大阪市高速電気軌道": "Osaka Metro",
    "札幌市": "札幌市営地下鉄", "仙台市": "仙台市地下鉄", "横浜市": "横浜市営地下鉄", "名古屋市": "名古屋市営地下鉄",
    "京都市": "京都市営地下鉄", "神戸市": "神戸市営地下鉄", "福岡市": "福岡市地下鉄",
    "WILLER　TRAINS": "京都丹後鉄道", "アイジーアールいわて銀河鉄道": "IGRいわて銀河鉄道",
    "北九州高速鉄道": "北九州モノレール",
}
# 路線の名前（案内で使われる名前）: (N02 の会社, N02 の路線) → 路線名。同じ名前にした線は1つの路線にまとめる
LINE_NAME = {
    ("東京地下鉄", "4号線丸ノ内線分岐線"): "丸ノ内線",
    ("名古屋市", "2号線名城線"): "名城線", ("名古屋市", "4号線名城線"): "名城線",
    ("横浜市", "1号線"): "ブルーライン", ("横浜市", "3号線"): "ブルーライン", ("横浜市", "4号線"): "グリーンライン",
    ("神戸市", "西神線"): "西神・山手線", ("神戸市", "山手線"): "西神・山手線", ("神戸市", "西神延伸線"): "西神・山手線",
    ("三岐鉄道", "近鉄連絡線"): "三岐線",   # 三岐線の旅客列車は近鉄富田駅に乗り入れる
    ("三陸鉄道", "北リアス線"): "リアス線", ("三陸鉄道", "南リアス線"): "リアス線",
    ("首都圏新都市鉄道", "常磐新線"): "つくばエクスプレス",
    ("東京臨海高速鉄道", "臨海副都心線"): "りんかい線",
    ("横浜高速鉄道", "みなとみらい21線"): "みなとみらい線",
    ("沖縄都市モノレール", "沖縄都市モノレール線"): "ゆいレール",
    ("広島高速交通", "広島新交通1号線"): "アストラムライン",
    ("愛知高速交通", "東部丘陵線"): "リニモ",
    ("名古屋ガイドウェイバス", "ガイドウェイバス志段味線"): "ゆとりーとライン",
    ("埼玉新都市交通", "伊奈線"): "ニューシャトル",
    ("神戸新交通", "ポートアイランド線"): "ポートライナー", ("神戸新交通", "六甲アイランド線"): "六甲ライナー",
    ("大阪モノレール", "国際文化公園都市モノレール線(彩都線)"): "彩都線", ("大阪モノレール", "大阪モノレール線"): "本線",
    ("京成電鉄", "本線"): "京成本線", ("京浜急行電鉄", "本線"): "京急本線", ("阪神電気鉄道", "本線"): "阪神本線",
    ("山陽電気鉄道", "本線"): "本線", ("近江鉄道", "本線"): "本線", ("富山地方鉄道", "本線"): "本線",
    ("黒部峡谷鉄道", "本線"): "本線",
    ("ゆりかもめ", "東京臨海新交通臨海線"): "ゆりかもめ", ("大阪市高速電気軌道", "南港ポートタウン線"): "ニュートラム",
    ("多摩都市モノレール", "多摩都市モノレール線"): "多摩モノレール",
    ("横浜シーサイドライン", "金沢シーサイドライン"): "シーサイドライン",
    ("小田急箱根", "鉄道線"): "箱根登山電車", ("遠州鉄道", "鉄道線"): "鉄道線",
}
# 会社の名前を路線ごとに変えるもの: (N02 の会社, N02 の路線) → 会社名
OP_LINE_NAME = {("東京都", "日暮里・舎人ライナー"): "東京都交通局"}
# 地下鉄の「1号線浅草線」「1号線(御堂筋線)」「1号線(空港線)」から番号を外す
NUMBERED = re.compile(r"^\d+号線\(?(.+?)\)?$")
# JR の路線で、ウィキペディアの記事名と別の名前にするもの（記事名が案内と違うとき）
JR_NAME = {"東日本旅客鉄道/東海道線": "東海道線"}   # JR東日本は首都圏の案内で「東海道線」
# 起点・終点を手で決めるもの: 路線の ID → (起点の駅名, 終点の駅名)
ENDS_FIX = {
    "三岐鉄道/三岐線": ("近鉄富田", "西藤原"),
    # 国土数値情報では区間の端の駅がほかの会社の側にまとまるもの、記事の起点・終点が貨物線や乗り入れ先のもの
    "のと鉄道/七尾線": ("七尾", "穴水"),
    "東日本旅客鉄道/中央線": ("東京", "塩尻"),
    "東海旅客鉄道/中央線": ("塩尻", "名古屋"),
    "東日本旅客鉄道/信越線": ("高崎", "新潟"),
    "東日本旅客鉄道/武蔵野線": ("府中本町", "西船橋"),
    "西日本旅客鉄道/紀勢線": ("新宮", "和歌山市"),
    "松浦鉄道/西九州線": ("有田", "佐世保"),
    "東京都/大江戸線": ("都庁前", "光が丘"),
    "山万/ユーカリが丘線": ("ユーカリが丘", "公園"),
    "阿佐海岸鉄道/阿佐東線": ("阿波海南", "甲浦"),
    "西日本旅客鉄道/大阪環状線": ("天王寺", "新今宮"),
    "東日本旅客鉄道/京葉線": ("東京", "蘇我"),   # 記事の起点は東京。西船橋は支線の端
}
# 旅客の列車が止まらない駅（貨物の駅）: (N02 の会社, N02 の路線, 駅名)
STATION_DROP = {("三岐鉄道", "三岐線", "富田"), ("三岐鉄道", "三岐線", "大矢知")}
# 駅名の後ろのかっこ（「諫早（雲仙・島原口）」「西鉄福岡（天神）」）は外す。同じ駅をほかの会社の駅とまとめるため
SUBTITLE = re.compile(r"（[^（）]*）$")

LINES_TSV = DECK_DIR / "lines.tsv"
STATIONS_TSV = DECK_DIR / "stations.tsv"
LINES_HEADER = (
    "日本の鉄道の路線（sync.py が毎回作り直す。直すときは sync.py の OP_NAME・LINE_NAME・ENDS_FIX に書く）。\n"
    "id=会社（N02 の名前）/路線名 / name=表示する名前（会社＋路線名）/ op=会社（案内の名前）/ line=路線名 /"
    " kind=種類（新幹線・JR在来線・地下鉄・私鉄など）/ start・end=起点・終点の駅の id / ends_from=起終点の出どころ /"
    " n02=N02 の路線名（「|」区切り）/ wiki=日本語版ウィキペディアの記事"
)
STATIONS_HEADER = (
    "日本の鉄道の主要駅（sync.py が毎回作り直す）。\n"
    "id=N02 の駅グループコード（いちばん小さいもの）/ name=駅名（「駅」を付けない）/ pref=都道府県 /"
    " label=表示する名前 / lat・lon=位置 / lines=通る路線の id（「|」区切り）/ pax=1日の乗降客数（会社を合算。"
    f"{PAX_YEAR}年度）/ pax_rank=その順位（上位だけ）/ reasons=選んだ理由（起終点・乗換・高速・乗降客数）/"
    " transfer=駅の記事の「乗換」の欄で乗り換えられるとされるほかの駅（表示名。「|」区切り）/ wiki=駅の記事"
)


def ksj(spec, name=None):
    url, inner = spec
    path = KSJ / url.rsplit("/", 1)[1]
    if not path.exists():
        KSJ.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": wc.USER_AGENT})
        with urllib.request.urlopen(req, timeout=300) as res:
            path.write_bytes(res.read())
    with zipfile.ZipFile(path) as z:
        return gpd.read_file(io.BytesIO(z.read(inner.format(name) if name else inner)))


def kind_of(rtype, kind, op):
    if kind == "1":
        return "新幹線"
    if op == "札幌市":
        return "地下鉄"      # 札幌市営地下鉄は案内軌条式だが地下鉄
    if rtype in ("14", "15", "22", "23"):
        return "モノレール"
    if rtype in ("16", "24", "25"):
        return "新交通"
    if kind == "2":
        return "JR在来線"
    if op in OP_NAME and OP_NAME[op].endswith(("地下鉄", "Metro", "メトロ")):
        return "地下鉄"
    if kind == "3":
        return "公営鉄道"
    return "私鉄" if kind == "4" else "第三セクター"


def keep(rtype, op, line, rail=frozenset()):
    """rail: 普通鉄道などの区間を持つ (会社, 路線)。その路線の軌道の区間（北大阪急行の延伸区間など）も入れる。"""
    if (op, line) in DROP:
        return False
    if rtype in TYPES:
        return True
    return rtype == "21" and (op in TRAM_KEEP_OP or (op, line) in TRAM_KEEP or (op, line) in rail)


def line_name(op, line):
    if (op, line) in LINE_NAME:
        return LINE_NAME[(op, line)]
    m = NUMBERED.match(line)
    return m.group(1) if m else line


def load():
    """(路線の表, 駅の表)。路線は (op, name) ごとに形をまとめる。"""
    r = ksj(N02, "RailroadSection").rename(columns={"N02_001": "rtype", "N02_002": "kind", "N02_003": "line",
                                                     "N02_004": "op"})
    s = ksj(N02, "Station").rename(columns={"N02_001": "rtype", "N02_002": "kind", "N02_003": "line", "N02_004": "op",
                                            "N02_005": "name", "N02_005c": "code", "N02_005g": "group"})
    for t in (r, s):   # 会社と路線が入れ替わっている行（えちぜん鉄道 三国芦原線）
        bad = t["op"] == "三国芦原線"
        t.loc[bad, ["op", "line"]] = t.loc[bad, ["line", "op"]].values
    rail = frozenset((o, ln) for a, o, ln in zip(r.rtype, r.op, r.line) if a in TYPES)
    r = r[[keep(a, b, c, rail) for a, b, c in zip(r.rtype, r.op, r.line)]].copy()
    s = s[[keep(a, b, c, rail) for a, b, c in zip(s.rtype, s.op, s.line)]].copy()
    for t in (r, s):
        t["lname"] = [line_name(o, ln) for o, ln in zip(t.op, t.line)]
    s["name"] = [SUBTITLE.sub("", norm(n)) for n in s.name]
    s = s[[(o, ln, n) not in STATION_DROP for o, ln, n in zip(s.op, s.line, s.name)]].copy()
    return r, s


# ---- 日本語版ウィキペディア ----

def wikitexts(titles, refresh):
    """{記事名: 本文}。cache/japan_railways/jawiki.json に取っておく。転送は「#元の名前」→ 先の名前、無い記事は「!名前」。"""
    path = CACHE / "jawiki.json"
    pages = {} if refresh or not path.exists() else json.loads(path.read_text())
    need = [t for t in dict.fromkeys(titles) if t not in pages and "#" + t not in pages and "!" + t not in pages]
    for i in range(0, len(need), 50):
        chunk = need[i:i + 50]
        res = json.loads(wc.fetch("https://ja.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main", "format": "json",
             "formatversion": "2", "redirects": "1", "titles": "|".join(chunk)})))["query"]
        for key in ("normalized", "redirects"):
            for x in res.get(key, []):
                pages["#" + x["from"]] = x["to"]
        for p in res["pages"]:
            if "revisions" in p:
                pages[p["title"]] = p["revisions"][0]["slots"]["main"]["content"]
            elif p.get("missing") is not None:
                pages["!" + p["title"]] = 1
        print(f"  記事 {min(i + 50, len(need))}/{len(need)}", flush=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pages, ensure_ascii=False))
    return pages


STATION_INFO = CACHE / "jawiki_stations.json"
ART_NEAR_DEG = 0.03        # 駅の記事の座標が、駅からこれより近ければ、その駅の記事とみなす（約3km）
ART_SAME_DEG = 0.004       # 駅の記事の座標が、駅からこれより近ければ、かっこの中を見ずにその駅の記事とする（約400m）
AIMAI = re.compile(r"\{\{\s*(Aimai|aimai|曖昧さ回避|駅の曖昧さ回避|地名の曖昧さ回避|人名の曖昧さ回避)")
COORD = re.compile(r"\{\{\s*[Cc]oord\s*\|([^}]*)\}\}")


def _coords(text):
    """記事の中の {{Coord}} の座標 [(経度, 緯度)]（度分秒と十進の両方）。"""
    out = []
    for m in COORD.finditer(text):
        parts = [x.strip() for x in m.group(1).split("|") if "=" not in x]
        try:
            if "N" in parts or "S" in parts:
                i = parts.index("N") if "N" in parts else parts.index("S")
                lat = sum(float(v) / 60 ** k for k, v in enumerate(parts[:i]) if v)
                rest = parts[i + 1:]
                j = rest.index("E") if "E" in rest else rest.index("W")
                lon = sum(float(v) / 60 ** k for k, v in enumerate(rest[:j]) if v)
            else:
                lat, lon = float(parts[0]), float(parts[1])
            out.append((lon, lat))
        except (ValueError, IndexError):
            continue
    return out


def _transfer_targets(text):
    """駅情報の「乗換」の欄にある、リンク先の記事名。"""
    out = []
    for m in re.finditer(r"\|\s*乗換\s*=(.*?)(?=\n\s*\||\n\s*\}\})", text, flags=re.S):
        value = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", "", m.group(1), flags=re.S)
        for target in re.findall(r"\[\[([^\]|#]+)", value):
            t = target.strip()
            if "駅" in t or "停留場" in t:
                out.append(t)
    return out


def station_infos(titles, vocab, refresh=False):
    """駅の記事の要るところだけ（本文は大きいので取っておかない）。cache/japan_railways/jawiki_stations.json。
    {記事名: {"aimai": [並んだ記事], "coords": [...], "transfer": [...], "ops": [本文に出てくる会社の名前]}}。
    転送は「#元の名前」→ 先の名前、無い記事は「!名前」。"""
    info = {} if refresh or not STATION_INFO.exists() else json.loads(STATION_INFO.read_text())
    need = [t for t in dict.fromkeys(titles) if t not in info and "#" + t not in info and "!" + t not in info]
    for i in range(0, len(need), 50):
        chunk = need[i:i + 50]
        res = json.loads(wc.fetch("https://ja.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main", "format": "json",
             "formatversion": "2", "redirects": "1", "titles": "|".join(chunk)})))["query"]
        for key in ("normalized", "redirects"):
            for x in res.get(key, []):
                info["#" + x["from"]] = x["to"]
        for p in res["pages"]:
            if "revisions" in p:
                text = p["revisions"][0]["slots"]["main"]["content"]
                base = re.sub(r"\s*\(.*?\)$", "", p["title"])
                info[p["title"]] = {
                    "aimai": sorted(set(re.findall(r"\[\[(" + re.escape(base) + r"[^\]|#]*)", text)) - {p["title"]})
                    if AIMAI.search(text) else [],
                    # 同じ名前のほかの駅の記事（冒頭の「〜については〜を参照」などに名前が出てくる）
                    "others": sorted(set(re.findall(re.escape(base) + r" \([^)\]|]+\)", text)) - {p["title"]}),
                    "coords": _coords(text), "transfer": _transfer_targets(text),
                    "ops": sorted(o for o in vocab if o in text)}
            elif p.get("missing") is not None:
                info["!" + p["title"]] = 1
        if (i // 50) % 10 == 9 or i + 50 >= len(need):
            print(f"  駅の記事 {min(i + 50, len(need))}/{len(need)}", flush=True)
            STATION_INFO.parent.mkdir(parents=True, exist_ok=True)
            STATION_INFO.write_text(json.dumps(info, ensure_ascii=False))
    return info


def _qualifier_ok(title, op, pref):
    """記事名のかっこの中（「尼崎駅 (阪神)」「大倉山駅 (神奈川県)」）が、その駅の会社か都道府県に当たるか。"""
    m = re.search(r"\(([^()]*)\)$", title)
    if not m:
        return False
    q = m.group(1)
    names = {op, BRAND.get(op, ""), OP_NAME.get(op, "")} - {""}
    # 都道府県は、かっこの中がそれだけのとき（「京都」は「六地蔵駅 (JR西日本・京都市営地下鉄)」の中にも出てくる）
    if any(n == q or n in q for n in names):
        return "op"
    return "pref" if q in {pref, re.sub(r"[都道府県]$", "", pref or "")} - {""} else None


def _qualifier_other(title, vocab):
    """記事名のかっこの中が、ほかの会社（国鉄など、もう無い会社も）を指すか（「飾磨駅 (国鉄)」）。"""
    m = re.search(r"\(([^()]*)\)$", title)
    return bool(m) and any(o and o in m.group(1) for o in list(vocab) + ["国鉄", "日本国有鉄道", "廃止"])


def _is_station(title):
    """駅の記事の名前か（曖昧さ回避のページに並ぶ「霞が関出入口」などを外す）。"""
    return bool(re.search(r"(駅|停留場|停留所|信号場)( \(.*\))?$", title))


def assign_articles(st, row_prefs, refresh=False):
    """N02 の駅の行ごとの、日本語版ウィキペディアの駅の記事名（見つからなければ None）と、駅の記事の情報。

    選び方: 記事の座標が駅から ART_NEAR_DEG 以内なら近いもの。座標の取れない記事は、記事名のかっこの中が
    その駅の会社か都道府県に当たるもの（「尼崎駅 (阪神)」）、それも無ければ会社名が記事に出てくるもの。"""
    vocab = sorted(set(st.op) | set(BRAND.values()))
    names = sorted(set(st.name))

    def variants(name):
        # 「霞ヶ関」と「霞ケ関」のように、記事では書き方が違うことがある
        return list(dict.fromkeys([name, name.replace("ヶ", "ケ"), name.replace("ケ", "ヶ")]))
    info = station_infos([v + "駅" for n in names for v in variants(n)], vocab, refresh)

    # 名前が曖昧さ回避のページに転送されるもの（「霞ヶ関駅」→「霞が関 (曖昧さ回避)」）は、「霞ケ関駅 (東京都)」のように都道府県を付けた名前も見る
    amb = {n for n in names for v in variants(n) if (resolve(info, v + "駅") or "").endswith("(曖昧さ回避)")}
    info = station_infos([v + f"駅 ({p})" for n, p in zip(st.name, row_prefs) if n in amb and p for v in variants(n)], vocab)

    def cands(name, pref=""):
        out = []
        for v in variants(name):
            for title in [v + "駅"] + ([v + f"駅 ({pref})"] if name in amb and pref else []):
                t = resolve(info, title)
                if t:
                    out += [t] + info[t]["aimai"] + info[t]["others"]
        return [c for c in dict.fromkeys(out) if _is_station(c)]
    more = [c for n, p in dict.fromkeys(zip(st.name, row_prefs)) for c in cands(n, p)]
    info = station_infos(more, vocab)
    # 乗換の欄のリンク先も（転送をたどるため）
    info = station_infos([x for v in list(info.values()) if isinstance(v, dict) for x in v["transfer"]], vocab)
    arts = []
    for name, op, pt, pref in zip(st.name, st.op, st.pt, row_prefs):
        # (順位, 距離, 記事名)。順位 0: 座標がごく近い、1: かっこの中が当たる、2: 座標が近い、3: 会社名が出てくる
        # （隣の会社の駅の記事の座標が 1〜2km 先にあることがあるので、ごく近くなければ、かっこの中を先に見る）
        best = None
        for c in cands(name, pref):
            t = resolve(info, c)
            if not t or info[t]["aimai"]:
                continue
            d = min((math.hypot(x - pt.x, y - pt.y) for x, y in info[t]["coords"]), default=None)
            qok = _qualifier_ok(t, op, pref)
            if d is not None and d >= ART_NEAR_DEG:
                key = None
            elif t.endswith(")") and not qok and _qualifier_other(t, vocab):
                key = None        # かっこの中がほかの会社のもの（「飾磨駅 (国鉄)」「六地蔵駅 (京阪)」を JR の駅に）
            elif qok == "op":
                key = (0, d or 0, t)   # かっこの中がその会社（「浅草駅 (首都圏新都市鉄道)」は、まとめた「浅草駅」より先）
            elif d is not None and d < ART_SAME_DEG and (not t.endswith(")") or qok):
                key = (1, d, t)
            elif qok:
                key = (1.5, d or 0, t)
            elif d is not None:
                key = (2, d, t)
            elif op in info[t]["ops"] or BRAND.get(op, "-") in info[t]["ops"]:
                key = (3, 0, t)
            else:
                key = None
            if key and (best is None or key < best):
                best = key
        arts.append(best[2] if best else None)
    return arts, info


def resolve(pages, title):
    for _ in range(4):
        if "#" + title in pages:
            title = pages["#" + title]
    return title if title in pages else None


def infobox(text):
    """路線の情報欄の {項目: 値}。"""
    m = re.search(r"\{\{\s*Infobox[ _](?:鉄道路線|rail[ _]line)", text, flags=re.I)
    if not m:
        return {}
    depth, i = 0, m.start()
    while i < len(text):
        if text.startswith("{{", i):
            depth += 1
            i += 2
        elif text.startswith("}}", i):
            depth -= 1
            i += 2
            if depth == 0:
                break
        else:
            i += 1
    body = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", "", text[m.start():i], flags=re.S)
    out = {}
    alias = {"start": "起点", "end": "終点", "operator": "運営者", "owner": "所有者"}
    for part in re.split(r"\n\s*\|", body):
        if "=" in part:
            k, v = part.split("=", 1)
            out[alias.get(k.strip(), k.strip())] = v.strip()
    return out


def station_links(value):
    """情報欄の値から、駅の名前を順に取り出す（[[東京駅]] → 東京、[[神戸駅 (兵庫県)|神戸駅]] → 神戸）。"""
    names = []
    for target, label in re.findall(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", value):
        t = re.sub(r"\s*\(.*?\)$", "", (label or target).strip())
        if t.endswith("駅") or t.endswith("停留場") or t.endswith("停留所"):
            names.append(re.sub(r"(駅|停留場|停留所)$", "", t))
    if not names:
        t = re.sub(r"\[\[|\]\]|'''|<[^>]+>", "", value).split("、")[0].split("<")[0].strip()
        t = re.sub(r"\s*\(.*?\)$", "", t)
        if t:
            names.append(re.sub(r"(駅|停留場|停留所)$", "", t))
    return names


BRAND = {"名古屋鉄道": "名鉄", "小田急電鉄": "小田急", "東急電鉄": "東急", "京浜急行電鉄": "京急", "近畿日本鉄道": "近鉄",
         "阪急電鉄": "阪急", "阪神電気鉄道": "阪神", "東武鉄道": "東武", "西武鉄道": "西武", "京成電鉄": "京成",
         "南海電気鉄道": "南海", "京阪電気鉄道": "京阪", "西日本鉄道": "西鉄", "京王電鉄": "京王", "相模鉄道": "相鉄",
         "東京地下鉄": "東京メトロ", "東京都": "都営", "大阪市高速電気軌道": "Osaka Metro", "神戸電鉄": "神戸電鉄",
         "山陽電気鉄道": "山陽電気鉄道", "富山地方鉄道": "富山地方鉄道", "近江鉄道": "近江鉄道", "伊予鉄道": "伊予鉄道",
         "高松琴平電気鉄道": "琴電", "長野電鉄": "長野電鉄", "北陸鉄道": "北陸鉄道", "叡山電鉄": "叡山電鉄",
         "能勢電鉄": "能勢電鉄", "北大阪急行電鉄": "北大阪急行電鉄", "仙台市": "仙台市地下鉄", "札幌市": "札幌市営地下鉄",
         "名古屋市": "名古屋市営地下鉄", "京都市": "京都市営地下鉄", "神戸市": "神戸市営地下鉄", "福岡市": "福岡市地下鉄",
         "横浜市": "横浜市営地下鉄", "京福電気鉄道": "京福電気鉄道", "大井川鐵道": "大井川鐵道", "伊豆箱根鉄道": "伊豆箱根鉄道",
         "関東鉄道": "関東鉄道", "西武": "西武"}


def candidates(op, n02_line, name):
    """路線の記事の名前の候補（先のものほど確か）。"""
    out = []
    jr = op.endswith("旅客鉄道") or op == "JR東海交通事業"
    if jr and name.endswith("線") and not name.endswith("本線") and not name.endswith("新幹線"):
        out.append(name[:-1] + "本線")
    b = BRAND.get(op)
    disp = OP_NAME.get(op, op)
    for t in ([b + name, b + n02_line] if b else []) + [name, f"{name} ({disp})", f"{name} ({op})",
                                                     f"{disp}{name}", f"{op}{name}", n02_line]:
        if t not in out:
            out.append(t)
    return out


def norm(t):
    return t.replace("鐵", "鉄").replace("鐡", "鉄").replace("･", "・")


def pick_article(pages, op, n02_lines, name):
    """路線の記事名（情報欄の運営者に会社の名前があるもの）と、その情報欄。"""
    disp = OP_NAME.get(op, op)
    keys = {op, disp, BRAND.get(op, op)}
    for n02_line in n02_lines:
        for t in candidates(op, n02_line, name):
            title = resolve(pages, t)
            if not title:
                continue
            text = pages[title]
            box = infobox(text)
            if not box:
                continue
            who = norm(" ".join(v for k, v in box.items() if k in ("運営者", "所有者", "事業者", "運行者")))
            if any(k and norm(k) in who for k in keys):
                return title, box
    return None, {}


# ---- 組み立て ----

def ends_of(lid, sids, stations, box):
    """(起点の駅, 終点の駅, 出どころ)。

    - ENDS_FIX にあればそれ。
    - 記事の起点・終点が両方この区間にあり、十分に離れていれば（区間のいちばん長い差し渡しの半分以上）そのまま。
      同じ駅なら環状線（大阪環状線など）。
    - 片方だけ区間にあれば、もう片方は区間の駅のうちその駅からいちばん遠い駅（会社の区間の端）。
    - どちらも無ければ、区間のいちばん離れた2駅を、記事の起点に近い方を起点にして使う。
    - 記事が無ければ、区間のいちばん離れた2駅（向きは南・西の端を起点に）。
    """
    by_name = {stations[s]["name"]: s for s in sids}
    if lid in ENDS_FIX:
        a, b = ENDS_FIX[lid]
        missing = [n for n in (a, b) if n not in by_name]
        if missing:
            raise SystemExit(f"{lid}: 区間に駅が無い {missing}")
        return by_name[a], by_name[b], "手"
    pt = lambda s: stations[s]["pt"]
    pair = max(((x, y) for x in sids for y in sids), key=lambda xy: pt(xy[0]).distance(pt(xy[1])))
    diam = pt(pair[0]).distance(pt(pair[1]))
    a = (station_links(box.get("起点", "")) or [None])[0] if box else None
    b = (station_links(box.get("終点", "")) or [None])[0] if box else None
    sa, sb = by_name.get(a), by_name.get(b)
    if sa and sb:
        if sa == sb:
            return sa, sb, "記事（環状）"
        if pt(sa).distance(pt(sb)) >= diam * 0.5:
            return sa, sb, "記事"
    if sa and not sb:
        return sa, max(sids, key=lambda s: pt(s).distance(pt(sa))), "記事（会社の区間）"
    if sb and not sa:
        return max(sids, key=lambda s: pt(s).distance(pt(sb))), sb, "記事（会社の区間）"
    if a or b:
        places = [v["pt"] for v in stations.values() if v["name"] == a] if a else []
        if places:
            e1, e2 = pair
            d1 = min(q.distance(pt(e1)) for q in places)
            d2 = min(q.distance(pt(e2)) for q in places)
            return (e1, e2, "記事（会社の区間）") if d1 <= d2 else (e2, e1, "記事（会社の区間）")
    e1, e2 = pair
    if pt(e1).x + pt(e1).y > pt(e2).x + pt(e2).y:
        e1, e2 = e2, e1
    return e1, e2, "形"


SPUR_STATION_DEG = 0.004   # 線の端からこれより近くに駅が無く（約400m）
SPUR_TOUCH_DEG = 0.0006    # ほかの路線にもつながっていない（約60m）端は、引き込み線として描かない


def prune_spurs(shapes, own):
    """路線の形から、旅客の駅もほかの路線も無い所で行き止まる枝（車両基地・保守基地への引き込み線など）を除く。

    国土数値情報では、東海道新幹線の名古屋の西の約2km の枝のように、旅客列車の走らない線も路線に入っている。
    地図で駅の無い所で線が途切れて見えるので、2026-12-23 に利用者の指摘で除いた（行き止まりの枝を、端から順に除く）。"""
    from shapely.strtree import STRtree
    out = {}
    others = list(shapes.items())
    tree = STRtree([g for _, g in others])
    for lid, geom in shapes.items():
        merged = linemerge(geom) if geom.geom_type == "MultiLineString" else geom
        parts = list(merged.geoms) if merged.geom_type == "MultiLineString" else [merged]
        pts = own.get(lid, [])
        cut = []
        while len(parts) > 1:
            deg = collections.Counter()
            for q in parts:
                for c in (q.coords[0], q.coords[-1]):
                    deg[(round(c[0], 6), round(c[1], 6))] += 1
            drop = None
            for q in parts:
                for c in (q.coords[0], q.coords[-1]):
                    if deg[(round(c[0], 6), round(c[1], 6))] != 1:
                        continue
                    e = Point(c)
                    if any(e.distance(p) < SPUR_STATION_DEG for p in pts):
                        continue
                    if any(others[i][0] != lid and others[i][1].distance(e) < SPUR_TOUCH_DEG
                           for i in tree.query(e.buffer(SPUR_TOUCH_DEG))):
                        continue
                    if any(q.distance(p) < 1e-4 for p in pts):   # 駅のある線は除かない
                        continue
                    drop = q
                    break
                if drop is not None:
                    break
            if drop is None:
                break
            parts.remove(drop)
            cut.append(drop.length * 91)
            parts = list(linemerge(parts).geoms) if len(parts) > 1 and linemerge(parts).geom_type == "MultiLineString" \
                else ([linemerge(parts)] if len(parts) > 1 else parts)
        if cut:
            print(f"  引き込み線を除く: {lid} {', '.join(f'{x:.1f}km' for x in cut)}")
        out[lid] = MultiLineString(parts) if len(parts) > 1 else parts[0]
    return out


def nearest(points, p):
    return min(points, key=lambda q: (q[0] - p.x) ** 2 + (q[1] - p.y) ** 2)


def borrow_track(lid, order, stations, line_stations, shapes, ring=False):
    """駅の並びで隣り合う2駅のあいだに、この路線の線が無いとき（走っている区間で足した駅）、
    その2駅の近くを通るほかの路線の線から、2駅のあいだの部分を借りる。"""
    from shapely.ops import substring
    own = shapes[lid]
    pts = {}
    for s in line_stations[tuple(lid.split("/", 1))]:
        pts.setdefault(stations[s]["name"], stations[s]["pt"])
    out = []
    for a, b in zip(order, order[1:] + (order[:1] if ring else [])):   # 環状線は最後の駅から起点へも
        pa, pb = pts.get(a), pts.get(b)
        if pa is None or pb is None or (own.distance(pa) < 0.002 and own.distance(pb) < 0.002
                                        and own.distance(Point((pa.x + pb.x) / 2, (pa.y + pb.y) / 2)) < 0.004):
            continue
        best = None
        for other, geom in shapes.items():
            if other == lid or geom.distance(pa) > 0.002 or geom.distance(pb) > 0.002:
                continue
            m = linemerge(geom) if geom.geom_type == "MultiLineString" else geom
            for part in (m.geoms if hasattr(m, "geoms") else [m]):
                if part.distance(pa) > 0.002 or part.distance(pb) > 0.002:
                    continue
                d1, d2 = part.project(pa), part.project(pb)
                seg = substring(part, min(d1, d2), max(d1, d2))
                if best is None or seg.length < best.length:
                    best = seg
        if best is not None and best.length < 3 * pa.distance(pb) + 0.01:
            out.append(best)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="ウィキペディアの記事を取り直す")
    args = ap.parse_args()
    rail, st = load()
    prefs = jpmaps.prefectures()

    # 路線: (会社, 路線名) ごと
    groups = collections.OrderedDict()
    for (op, lname), g in rail.groupby(["op", "lname"], sort=True):
        groups[(op, lname)] = g
    print(f"路線 {len(groups)}")

    # 駅: 同じ名前で 1.2km 以内の駅を、会社をまたいで1つにまとめる（N02 の駅グループコードは、かっこの付いた名前を分けるので使わない）
    st["pt"] = st.geometry.representative_point()
    hit = gpd.sjoin(gpd.GeoDataFrame(geometry=list(st.pt), crs=prefs.crs),
                    gpd.GeoDataFrame(geometry=list(prefs.geometry), index=list(prefs.index), crs=prefs.crs),
                    how="left", predicate="within")
    row_pref = hit[~hit.index.duplicated()].sort_index()["index_right"]
    arts, info = assign_articles(st, [p if isinstance(p, str) else "" for p in row_pref], args.refresh)
    st["article"] = [a or "" for a in arts]   # 空を None のままにすると pandas が NaN にする（NaN は真とみなされる）
    print(f"駅の記事: {sum(1 for a in arts if a)}/{len(arts)} 行で見つかった")
    stations = {}       # sid → dict
    by_code = {}        # N02 の駅コード → sid
    for nm, g in st.groupby("name"):
        rows = list(g.itertuples())
        parent = list(range(len(rows)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                # 別々の記事に書かれている駅は、同じ名前で近くても別の駅（乗り換えられない）
                if rows[i].pt.distance(rows[j].pt) < 0.012 and not (
                        rows[i].article and rows[j].article and rows[i].article != rows[j].article):
                    parent[find(i)] = find(j)
        clusters = collections.defaultdict(list)
        for i, x in enumerate(rows):
            clusters[find(i)].append(x)
        for rows_ in clusters.values():
            sid = min(x.group for x in rows_)
            while sid in stations:
                sid += "+"
            pt = unary_union([x.pt for x in rows_]).centroid
            stations[sid] = {"id": sid, "name": nm, "pt": pt,
                             "lines": sorted({(x.op, x.lname) for x in rows_}),
                             "ops": sorted({x.op for x in rows_}), "codes": sorted({x.code for x in rows_}),
                             "articles": sorted({x.article for x in rows_ if x.article})}
            for x in rows_:
                by_code[x.code] = sid
    # 都道府県
    pts = gpd.GeoDataFrame({"sid": list(stations)}, geometry=[v["pt"] for v in stations.values()], crs=prefs.crs)
    hit = gpd.sjoin(pts, gpd.GeoDataFrame(geometry=list(prefs.geometry), index=list(prefs.index), crs=prefs.crs),
                    how="left", predicate="within")
    for sid, pref in zip(hit.sid, hit.index_right):
        if isinstance(pref, str):
            stations[sid]["pref"] = pref
    for sid, v in stations.items():
        if "pref" not in v:   # 海沿いで陸の形から外れる駅は、いちばん近い都道府県
            v["pref"] = min(prefs.index, key=lambda p: prefs.loc[p].geometry.distance(v["pt"]))
    print(f"駅 {len(stations)}")
    # 列車が実際に走っている区間の駅も、その路線の駅にする（山手線の東京駅など。2026-12-25 に利用者の指示）。
    # 駅の記事の情報欄（その駅の欄）に、その路線の欄があって、その路線の駅番号があるもの（running.py）
    import running
    added = collections.Counter()
    for sid, v in stations.items():
        for lid in running.extra_lines(v["articles"], v["name"]):
            k = tuple(lid.split("/", 1))
            if k in groups and k not in v["lines"]:
                v["lines"] = sorted(v["lines"] + [k])
                v.setdefault("running", []).append(lid)
                added[lid] += 1
    print(f"走っている区間で足した駅: {sum(added.values())}（{len(added)} 路線）")

    # 乗降客数（会社ごとの駅に付いた数を、まとめた駅で合算する。重複コード 1 の行だけに数がある）
    pax = collections.Counter()
    p = ksj(S12)
    for code, dup, has, n in zip(p.S12_001c, p.S12_058, p.S12_059, p.S12_061):
        if str(dup) == "1" and str(has) == "1" and code in by_code and n and not pd.isna(n):
            pax[by_code[code]] += int(n)

    # 記事
    titles = []
    for (op, lname), g in groups.items():
        for n02_line in sorted(set(g.line)):
            titles += candidates(op, n02_line, lname)
    pages = wikitexts(titles, args.refresh)

    line_rows = []
    line_stations = collections.defaultdict(list)    # (op, lname) → [sid]
    for sid, v in stations.items():
        for key in v["lines"]:
            line_stations[key].append(sid)
    ends_count = collections.Counter()
    for (op, lname), g in groups.items():
        lid = f"{op}/{lname}"
        disp_op = OP_LINE_NAME.get((op, sorted(set(g.line))[0]), OP_NAME.get(op, op))
        title, box = pick_article(pages, op, sorted(set(g.line)), lname)
        name = lname
        jr = op.endswith("旅客鉄道")
        if jr and title:
            name = JR_NAME.get(lid, re.sub(r"\s*\(.*?\)$", "", title))
            if not name.endswith("線"):
                name = lname
        sids = line_stations[(op, lname)]
        if not sids:
            print(f"[warn] 駅が無い路線: {lid}")
            continue
        # 手で決めた端の駅が、国土数値情報では同じ会社の別の線の側にだけあるとき（東京〜神田の中央線など）は、
        # その駅をこの線の駅にも足す
        for n in ENDS_FIX.get(lid, ()):
            if n in {stations[s]["name"] for s in sids}:
                continue
            cand = [s for s, v in stations.items() if v["name"] == n and any(o == op for o, _ in v["lines"])]
            if cand:
                s = min(cand, key=lambda c: min(stations[c]["pt"].distance(stations[x]["pt"]) for x in sids))
                sids.append(s)
                stations[s]["lines"].append((op, lname))
        # 起点・終点（会社の区間）。記事の情報欄の起点・終点の駅を手がかりに、区間の端の駅を選ぶ
        start, end, src = ends_of(lid, sids, stations, box)
        ends_count[start] += 1
        ends_count[end] += 1
        line_rows.append({
            "id": lid, "name": disp_op if name == disp_op else f"{disp_op} {name}", "op": disp_op, "line": name,
            "kind": kind_of(g.rtype.iloc[0], g.kind.iloc[0], op),
            "start": start, "end": end, "ends_from": src, "n02": "|".join(sorted(set(g.line))), "wiki": title or "",
        })
    print("起終点の出どころ:", collections.Counter(r["ends_from"] for r in line_rows))

    # 乗換（駅の記事の「乗換」の欄。どちらかの記事に書いてあれば、互いに乗り換えられるとみなす）
    art_sids = collections.defaultdict(set)
    for sid, v in stations.items():
        for a in v["articles"]:
            art_sids[a].add(sid)
    partners = collections.defaultdict(set)
    for a, sids_a in art_sids.items():
        for t in info[a]["transfer"]:
            b = resolve(info, t)
            for x in sids_a:
                for y in art_sids.get(b, ()):
                    if x != y:
                        partners[x].add(y)
                        partners[y].add(x)
    # 1つの記事に名前の違う駅が書かれているもの（富山駅の記事の電鉄富山駅など）も、500m 以内なら乗り換えられるとみなす
    for a, sids_a in art_sids.items():
        for x in sids_a:
            partners[x] |= {y for y in sids_a - {x} if stations[x]["pt"].distance(stations[y]["pt"]) < 0.005}
    print(f"記事の「乗換」の欄などで乗り換えられる駅: {sum(1 for v in partners.values() if v)}")

    # 主要駅
    shin = {(op, ln) for (op, ln), g in groups.items() if (g.kind == "1").any()}
    ranked = sorted(pax, key=lambda s: -pax[s])
    top = {s: i + 1 for i, s in enumerate(ranked[:PAX_TOP])}
    lid_of = {(r["id"].split("/", 1)[0], r["id"].split("/", 1)[1]): r["id"] for r in line_rows}
    out = []
    for sid, v in stations.items():
        reasons = []
        if ends_count[sid]:
            reasons.append("起終点")
        if len(v["lines"]) >= 2 or partners[sid]:
            reasons.append("乗換")
        if any(k in shin for k in v["lines"]):
            reasons.append("高速")
        if sid in top:
            reasons.append("乗降客数")
        if not reasons:
            continue
        out.append({"id": sid, "name": v["name"], "pref": v["pref"], "ops": v["ops"],
                    "lat": f"{v['pt'].y:.5f}", "lon": f"{v['pt'].x:.5f}",
                    "lines": "|".join(lid_of[k] for k in v["lines"] if k in lid_of),
                    "pax": str(pax.get(sid, "")) if sid in pax else "", "pax_rank": str(top.get(sid, "")),
                    "reasons": ",".join(reasons), "transfer": sorted(partners[sid]),
                    "wiki": "|".join(v["articles"])})
    # 表示する名前: 駅名。同じ名前の駅がほかの都道府県にもある（全駅で比べる）ときだけ都道府県を付ける。
    # 同じ都道府県に同じ名前の駅がほかにもある（全駅で比べる）ときは会社名を前に付ける
    allkey = collections.Counter((v["name"], v["pref"]) for v in stations.values())
    name_prefs = collections.defaultdict(set)   # 駅名 → その名前の駅がある都道府県（全駅）
    for v in stations.values():
        name_prefs[v["name"]].add(v["pref"])
    for o in out:
        label = o["name"] + "駅" + (f"（{o['pref']}）" if len(name_prefs[o["name"]]) > 1 else "")  # 「湖遊館新駅駅」「福井駅駅」（福井鉄道）は正式な名前も駅が重なる
        if allkey[(o["name"], o["pref"])] > 1:
            label = "・".join(OP_NAME.get(x, x) for x in o["ops"]) + " " + label
        o["label"] = label
    label_of = {o["id"]: o["label"] for o in out}
    for o in out:   # 乗り換えられるほかの駅（名前の違う駅など）の表示名
        o["transfer"] = "|".join(label_of[x] for x in o["transfer"] if x in label_of)
    dup = collections.Counter(o["label"] for o in out)
    for o in out:
        if dup[o["label"]] > 1:
            print(f"[warn] 名前が重なる: {o['label']} {o['id']}")
    # 起点・終点の駅も主要駅に入っている（起終点）。路線の表の start・end は駅の id
    cols = ["id", "name", "pref", "label", "lat", "lon", "lines", "pax", "pax_rank", "reasons", "transfer", "wiki"]
    data.write_tsv(STATIONS_TSV, out, cols, comment=STATIONS_HEADER)
    data.write_tsv(LINES_TSV, line_rows, ["id", "name", "op", "line", "kind", "start", "end", "ends_from", "n02", "wiki"],
                   comment=LINES_HEADER)
    # 地図用の形
    shapes = {f"{op}/{ln}": unary_union(list(g.geometry)) for (op, ln), g in groups.items()}
    # 駅の並び（前後の駅をつないだ道筋。つながらない路線は draw.station_order が線の形から並べる）と、
    # 走っている区間で足した駅のあいだの線（ほかの路線の線路の形から借りる）
    sname = {s: stations[s]["name"] for s in stations}
    orders = {}
    for r in line_rows:
        lid = r["id"]
        names = {sname[s] for s in line_stations[tuple(lid.split("/", 1))]}
        o = running.order(lid, names, sname[r["start"]], sname[r["end"]], ring=r["start"] == r["end"])
        if o:
            orders[lid] = o
            shapes[lid] = unary_union([shapes[lid]] + borrow_track(lid, o, stations, line_stations, shapes,
                                                                        ring=r["start"] == r["end"]))
    print(f"前後の駅で並べられた路線: {len(orders)}/{len(line_rows)}")
    own = {f"{op}/{ln}": [stations[s]["pt"] for s in line_stations[(op, ln)]] for (op, ln) in groups}
    shapes = prune_spurs(shapes, own)
    geo = {"lines": shapes,
           "kind": {f"{op}/{ln}": kind_of(g.rtype.iloc[0], g.kind.iloc[0], op) for (op, ln), g in groups.items()},
           "n02": {f"{op}/{ln}": (op, sorted(set(g.line))) for (op, ln), g in groups.items()},
           # 路線の全駅（地図に白い点で描く）: [(駅名, 経度, 緯度)]
           "stations": {f"{op}/{ln}": [(stations[s]["name"], stations[s]["pt"].x, stations[s]["pt"].y)
                                       for s in line_stations[(op, ln)]] for (op, ln) in groups},
           # 路線の駅の並び（起点から。前後の駅をつないだもの）: [駅名]
           "order": orders}
    pd.to_pickle(geo, CACHE / "geo.pkl")
    c = collections.Counter(x for o in out for x in o["reasons"].split(","))
    print(f"路線 {len(line_rows)}、主要駅 {len(out)}（{dict(c)}）")


if __name__ == "__main__":
    main()
