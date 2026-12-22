"""88星座の一覧 constellations.tsv を作る。

    .venv/bin/python decks/space/sync.py

名前（日本語・学名・属格）・略符・中心の位置・いちばん明るい星は d3-celestial のデータ（sky.py が取ってくる）から。
季節は、中心の赤経から機械的に決めた目安（夜8時ごろ南の空に来る季節）。中心が赤緯 −50° より南の星座は「南天」。
手で直す欄（season_fix など）は、作り直しても残す。
"""
import sys
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(DECK_DIR))
from ankigen import data  # noqa: E402
import sky  # noqa: E402

ZODIAC = ["Ari", "Tau", "Gem", "Cnc", "Leo", "Vir", "Lib", "Sco", "Sgr", "Cap", "Aqr", "Psc"]
# トレミーの48星座のうち、いまも残る星座（アルゴ座は、りゅうこつ座・とも座・ほ座に分けられた）
PTOLEMY = ["And", "Aqr", "Aql", "Ara", "Ari", "Aur", "Boo", "Cnc", "CMa", "CMi", "Cap", "Cas", "Cen", "Cep", "Cet",
           "CrA", "CrB", "Crv", "Crt", "Cyg", "Del", "Dra", "Equ", "Eri", "Gem", "Her", "Hya", "Leo", "Lep", "Lib",
           "Lup", "Lyr", "Oph", "Ori", "Peg", "Per", "PsA", "Psc", "Sge", "Sgr", "Sco", "Ser", "Tau", "Tri", "UMa",
           "UMi", "Vir"]
ARGO = ["Car", "Pup", "Vel"]
COLUMNS = ["abbr", "name", "latin", "genitive", "ra", "dec", "season", "zodiac", "ptolemy", "brightest",
           "brightest_desig", "brightest_mag", "season_fix", "brightest_fix", "memo"]
COMMENT = ("88星座。sync.py が作る。機械的に取れる欄は毎回書き直される。\n"
           "abbr=略符（カードの ID にも使う。変えない）。ra・dec=星図の中心（赤経は時、赤緯は度）。\n"
           "season=中心の赤経から決めた季節の目安（夜8時ごろ南の空に来るころ）。中心が赤緯 −50° より南なら「南天」。\n"
           "ptolemy=トレミーの48星座（1）か、アルゴ座から分かれた星座（argo）。brightest=いちばん明るい星の日本語の名前（固有名が無ければ空）。\n"
           "手で直してよい欄: season_fix（季節）、brightest_fix（いちばん明るい星の名前）、memo。")


def season(ra, dec):
    if dec < -50:
        return "南天"
    if 3.5 <= ra < 8.3:
        return "冬"
    if 8.3 <= ra < 15:
        return "春"
    if 15 <= ra < 21:
        return "夏"
    return "秋"


def main():
    s = sky.Sky()
    old = {r["abbr"]: r for r in data.read_tsv(DECK_DIR / "constellations.tsv")} \
        if (DECK_DIR / "constellations.tsv").exists() else {}
    rows = []
    for abbr, p in sorted(s.info.items(), key=lambda kv: kv[1]["la"]):
        ra, dec = (p["display"][0] / 15) % 24, p["display"][1]
        stars = s.star_list(abbr)
        mag, ja, en, desig, _ = stars[0] if stars else ("", "", "", "", "")
        row = {"abbr": abbr, "name": p["ja"], "latin": p["la"], "genitive": p["gen"], "ra": f"{ra:.1f}",
               "dec": f"{dec:.0f}", "season": season(ra, dec), "zodiac": "1" if abbr in ZODIAC else "",
               "ptolemy": "1" if abbr in PTOLEMY else "argo" if abbr in ARGO else "",
               "brightest": ja, "brightest_desig": desig, "brightest_mag": f"{mag:.2f}" if mag != "" else ""}
        for k in ("season_fix", "brightest_fix", "memo"):
            row[k] = old.get(abbr, {}).get(k, "")
        rows.append(row)
    data.write_tsv(DECK_DIR / "constellations.tsv", rows, COLUMNS, COMMENT)
    print(len(rows), "星座")


if __name__ == "__main__":
    main()
