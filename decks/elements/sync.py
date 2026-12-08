"""elements.tsv の機械的に取れる欄を埋める。

    .venv/bin/python decks/elements/sync.py

出どころは PubChem の周期表データ（cache/elements/pubchem.csv に取り置く。消せば取り直す）。
**埋めるのは空欄だけ**なので、取り直したい欄は空にしてから実行する。
族と周期は原子番号から決める（ランタノイドとアクチノイドは第3族とする）。
融点と沸点は ℃ に直す。密度は、気体は g/L、それ以外は g/cm³。
"""
import csv
import re
import sys
import urllib.request
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data, ptable  # noqa: E402

URL = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/periodictable/CSV"
CACHE = ROOT / "cache" / "elements" / "pubchem.csv"

CATEGORY = {
    "Nonmetal": "非金属", "Noble gas": "貴ガス", "Alkali metal": "アルカリ金属",
    "Alkaline earth metal": "アルカリ土類金属", "Metalloid": "半金属", "Halogen": "ハロゲン",
    "Post-transition metal": "その他の金属", "Transition metal": "遷移金属",
    "Lanthanide": "ランタノイド", "Actinide": "アクチノイド",
}
STATE = {"Solid": "固体", "Liquid": "液体", "Gas": "気体"}
ORBITALS = "spdf"


def load_pubchem():
    if not CACHE.exists():
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(URL, headers={"User-Agent": "anki-decks-build"})
        CACHE.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    with open(CACHE, encoding="utf-8") as f:
        return {int(r["AtomicNumber"]): r for r in csv.DictReader(f)}


def parse_config(text, by_symbol):
    """'[Ne]3s2 3p1' を {(3, 's'): 2, …}（芯の分も展開したもの）にする。"""
    occ = {}
    core = re.search(r"\[(\w+)\]", text)
    if core:
        occ.update(parse_config(by_symbol[core.group(1)]["ElectronConfiguration"], by_symbol))
    for n, l, e in re.findall(r"(\d)([spdf])(\d+)", text):
        occ[(int(n), l)] = int(e)
    return occ


def config_text(raw, by_symbol):
    """電子配置を、芯＋外側の軌道（主量子数の順）で書く。推定のものには印を付ける。"""
    guess = "（推定）" if "(" in raw else ""
    raw = raw.split("(")[0]
    core = re.search(r"\[(\w+)\]", raw)
    outer = sorted(((int(n), ORBITALS.index(l), l, e) for n, l, e in re.findall(r"(\d)([spdf])(\d+)", raw)))
    parts = ([f"[{core.group(1)}]"] if core else []) + [f"{n}{l}{e}" for n, _, l, e in outer]
    return " ".join(parts) + guess


def shells_text(raw, by_symbol):
    occ = parse_config(raw.split("(")[0], by_symbol)
    top = max(n for n, _ in occ)
    return ",".join(str(sum(e for (n, _), e in occ.items() if n == shell)) for shell in range(1, top + 1))


def celsius(kelvin):
    if not kelvin:
        return ""
    c = float(kelvin) - 273.15
    return f"{c:.0f}" if abs(c) >= 1000 or "." not in kelvin else f"{c:.1f}"


def state_text(raw):
    if raw.startswith("Expected to be a "):
        return STATE[raw.removeprefix("Expected to be a ")] + "（推定）"
    return STATE[raw]


def density_text(raw, state):
    if not raw:
        return ""
    if state == "Gas":
        return f"{float(raw) * 1000:.4g} g/L"
    return f"{raw} g/cm³"


def main():
    path = DECK_DIR / "elements.tsv"
    lines = path.read_text(encoding="utf-8").splitlines()
    comment = "\n".join(l[2:] for l in lines if l.startswith("# "))
    columns = next(l for l in lines if l.strip() and not l.startswith("#")).split("\t")
    rows = data.read_tsv(path)
    pub = load_pubchem()
    by_symbol = {r["Symbol"]: r for r in pub.values()}
    filled = 0
    for r in rows:
        z = int(r["number"])
        p = pub[z]
        pos = ptable.position(z)
        values = {
            "symbol": p["Symbol"],
            "name_en": p["Name"],
            "group": str(pos.group),
            "period": str(pos.period),
            "category": CATEGORY[p["GroupBlock"]],
            "state": state_text(p["StandardState"]),
            "electron_config": config_text(p["ElectronConfiguration"], by_symbol),
            "shells": shells_text(p["ElectronConfiguration"], by_symbol),
            "melting_c": celsius(p["MeltingPoint"]),
            "boiling_c": celsius(p["BoilingPoint"]),
            "density": density_text(p["Density"], p["StandardState"]),
        }
        for k, v in values.items():
            if not r.get(k) and v:
                r[k] = v
                filled += 1
            elif k == "symbol" and r[k] != v:
                print(f"[違い] {z}: symbol が {r[k]}（PubChem は {v}）")
        if sum(int(s) for s in r["shells"].split(",")) != z:
            print(f"[warn] {z}: 電子殻の合計が原子番号と合わない（{r['shells']}）")
    data.write_tsv(path, rows, columns, comment)
    print(f"{filled} 個の欄を埋めた → {path}")


if __name__ == "__main__":
    main()
