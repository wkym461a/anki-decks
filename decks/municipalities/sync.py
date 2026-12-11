"""市町村の一覧（municipalities.tsv）を、公的な表から作る・埋める。

    .venv/bin/python decks/municipalities/sync.py

出どころ（cache/municipalities/ に取り置く。消せば取り直す）:
- 名前・読み・団体コード・政令指定都市: 総務省「全国地方公共団体コード」の表
- 郡と北海道の振興局、面積: 国土地理院「全国都道府県市区町村別面積調」の表
- 人口: 総務省「住民基本台帳に基づく人口、人口動態及び世帯数」（市区町村別・総計）
- 境界（地図用）: スマートニュース メディア研究所「市区町村・選挙区 地形データ」
  （国土交通省 国土数値情報（行政区域）を軽くしたもの）。build.py が読む。

総務省の表にある市町村は、無ければ行を足す。**埋めるのは空欄だけ**で、手で入れた値は書き換えない
（表と違えば報告する）。取り直したい欄は空にしてから実行する。
表の置き場所（URL）は年ごとに変わる。新しい表に替えるときは、下の URL と日付を書き換える。
"""
import csv
import io
import ssl
import sys
import unicodedata
import urllib.request
from pathlib import Path

import openpyxl

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data, jpmaps  # noqa: E402

CACHE = ROOT / "cache" / "municipalities"
CODES_URL = "https://www.soumu.go.jp/main_content/000925835.xlsx"      # 令和6年1月1日現在の団体
POP_URL = "https://www.soumu.go.jp/main_content/000892952.xlsx"        # 令和8年1月1日の人口（総計）
POP_DATE = "2026-01-01"
AREA_URL = "https://www.gsi.go.jp/KOKUJYOHO/MENCHO/backnumber/R8_07_mencho.csv"  # 令和8年7月1日の面積
AREA_DATE = "2026-07-01"

COLUMNS = ["code", "skip", "pref", "name", "kana", "kind", "county", "subpref", "designated", "capital",
           "population", "population_date", "area", "area_date", "area_note", "hard", "points", "checked"]
COMMENT = """市町村の生データ（正本）。直すのはこのファイル。
code（総務省の団体コード6桁）がカードの ID。変えない。
sync.py が公的な表から埋める欄: pref, name, kana, kind, county（郡）, subpref（北海道の振興局）, designated（政令指定都市は 1）, capital（都道府県庁の所在地は 1）, population, area
skip が 1 の行はデッキに入れない（北方領土の6村は 1 にしてある。入れるなら 0 と書く）
手で書く欄: hard（読みが難しいものに 1。「難読地名」のカードになる）, points（覚えておきたいこと。<br> 区切りの箇条書き）, checked（確かめた日付）"""

# 都道府県庁の所在地（団体コードの先頭5桁）。東京都は新宿区
CAPITALS = {
    "01100", "02201", "03201", "04100", "05201", "06201", "07201", "08201", "09201", "10201", "11100", "12100",
    "13104", "14100", "15100", "16201", "17201", "18201", "19201", "20201", "21201", "22100", "23100", "24201",
    "25201", "26100", "27100", "28100", "29201", "30201", "31201", "32201", "33100", "34100", "35203", "36201",
    "37201", "38201", "39201", "40130", "41201", "42201", "43100", "44201", "45201", "46201", "47201",
}
# 総務省の表の読みは、拗音（ゃ・ゅ・ょ）が大きい字のままのものがある。小さい字に直す
KANA_FIX = {
    "064289": "しょうないまち", "104213": "なかのじょうまち", "112062": "ぎょうだし", "112119": "ほんじょうし",
    "112160": "はにゅうし", "124036": "くじゅうくりまち", "124435": "おんじゅくまち", "124630": "きょなんまち",
    "253847": "りゅうおうちょう", "272299": "しじょうなわてし", "294268": "こうりょうちょう",
    "332089": "そうじゃし", "335860": "しんじょうそん", "473260": "ちゃたんちょう",
}
# 北方領土の6村（色丹・泊・留夜別・留別・紗那・蘂取）。総務省の表にはあるが、住民がいないのでデッキに入れない
NORTHERN = {"016951", "016969", "016977", "016985", "016993", "017001"}


def fetch(url, name):
    path = CACHE / name
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        ctx = ssl.create_default_context()
        ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)  # 国土地理院のサーバーが古いつなぎ方のため
        req = urllib.request.Request(url, headers={"User-Agent": "anki-decks-build"})
        path.write_bytes(urllib.request.urlopen(req, timeout=120, context=ctx).read())
    return path


def hiragana(halfwidth):
    """半角カタカナの読みを、ひらがなにする。"""
    text = unicodedata.normalize("NFKC", halfwidth or "")
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def sheets(path):
    wb = openpyxl.load_workbook(path, read_only=True)
    return [list(ws.iter_rows(values_only=True)) for ws in wb.worksheets]


def load_codes():
    """{団体コード: 行}。都道府県の行と、政令指定都市の区は入れない。"""
    main, designated = sheets(fetch(CODES_URL, "codes.xlsx"))[:2]
    cities = {str(r[0]) for r in designated[1:] if r[0] and r[2] and not str(r[2]).endswith("区")}
    out = {}
    for code, pref, name, _, kana, *_ in main[1:]:
        if not code or not name:
            continue
        code, name = str(code).zfill(6), str(name).strip()
        kind = "特別区" if name.endswith("区") else name[-1]
        out[code] = {"code": code, "skip": "1" if code in NORTHERN else "", "pref": pref, "name": name,
                     "kana": KANA_FIX.get(code) or hiragana(kana), "kind": kind,
                     "designated": "1" if code in cities else "",
                     "capital": "1" if code[:5] in CAPITALS else ""}
    return out


def load_population():
    """{団体コード: (人口, 郡の名前付きの市町村名)}。"""
    rows = sheets(fetch(POP_URL, "population.xlsx"))[0]
    head = next(i for i, r in enumerate(rows) if r[0] == "団体コード")
    total = next(i for i, c in enumerate(rows[head - 1]) if c == "計")
    return {str(r[0]).zfill(6): (str(r[total]), str(r[2])) for r in rows[head + 1:]
            if r[0] and str(r[0]).isdigit() and isinstance(r[total], int)}


def load_area():
    """{団体コードの先頭5桁: (郡・振興局, 面積, 備考)}。"""
    text = fetch(AREA_URL, "area.csv").read_bytes().decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    head = next(i for i, r in enumerate(rows) if r and r[0] == "標準地域コード")
    out = {}
    for r in rows[head + 1:]:
        if len(r) > 5 and r[0].strip().isdigit() and r[3].strip():
            out[r[0].strip().zfill(5)] = (r[2].strip(), r[4].strip(), r[5].strip())
    return out


def main():
    path = DECK_DIR / "municipalities.tsv"
    rows = {r["code"]: r for r in data.read_tsv(path)}
    codes, population, area = load_codes(), load_population(), load_area()
    subprefs = jpmaps.subprefectures()
    added = filled = 0
    for code, official in codes.items():
        if code not in rows:
            rows[code] = {c: "" for c in COLUMNS}
            added += 1
        r = rows[code]
        values = dict(official)
        district, km2, note = area.get(code[:5], ("", "", ""))
        # 郡は、人口の表の「◯◯郡△△町」から取る。振興局は境界データ、東京都の島の支庁は面積調の表から
        people, long_name = population.get(code, ("", ""))
        if long_name.endswith(official["name"]) and long_name[:-len(official["name"])].endswith("郡"):
            values["county"] = long_name[:-len(official["name"])]
        values["subpref"] = subprefs.get(code[:5], "") or (district if district.endswith("支庁") else "")
        if people:
            values.update(population=people, population_date=POP_DATE)
        if km2:
            values.update(area=km2, area_date=AREA_DATE, area_note=note)
        for k, v in values.items():
            if not r.get(k) and v:
                r[k] = v
                filled += 1
            elif k in ("pref", "name", "kana") and r[k] != v:
                print(f"[違い] {code}: {k} が {r[k]}（表は {v}）")
        for k in ("population", "area"):
            if not r.get(k) and r.get("skip") != "1":
                print(f"[warn] {code} {r['pref']}{r['name']}: {k} が取れない")
    for code in sorted(set(rows) - set(codes)):
        print(f"[warn] {code} {rows[code]['name']}: 総務省の表に無い（合併や改称があれば直す）")
    missing = [c for c in rows if c[:5] not in jpmaps.shapes().index]
    if missing:
        print(f"[warn] 境界データに無い市町村: {missing}")
    ordered = [rows[c] for c in sorted(rows)]
    data.write_tsv(path, ordered, COLUMNS, COMMENT)
    print(f"{added} 行を足し、{filled} 個の欄を埋めた → {path}（{len(ordered)} 件）")


if __name__ == "__main__":
    main()
