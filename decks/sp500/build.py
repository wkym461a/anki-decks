"""S&P 500 のデッキを作る。

    .venv/bin/python decks/sp500/build.py

いまの構成銘柄の1社が1ノート（companies.tsv の now のある行。一覧は sync.py が作る）。カードは1種類:
    分野  企業名 → 分野
ロゴは裏面に出すだけ（ロゴ → 企業名のカードと、指数から外れた会社は 2026-12-20 にやめた）。
"""
import sys
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent

from ankigen import commons, data, deck  # noqa: E402

LOGO_WIDTH = 330
SOURCE = "構成銘柄と入れ替え: 英語版ウィキペディア　設立・解散・ロゴ: Wikidata　概要の多くは AI が書いたもの（未確認）"


def main():
    config = deck.load_config(DECK_DIR)
    # いまの構成銘柄だけを入れる（外れた会社は companies.tsv に残すが、デッキには入れない）
    rows = [r for r in data.read_tsv(DECK_DIR / "companies.tsv") if not r["skip"] and r["now"]]
    ja = {r["id"]: r for r in data.read_tsv(DECK_DIR / "ja.tsv")}
    media = commons.Media(DECK_DIR)
    media.prefetch([(f'sp_{r["id"]}', r["logo"]) for r in rows if r["logo"]], LOGO_WIDTH)
    notes = []
    for r in rows:
        logo = None
        if r["logo"]:
            try:
                logo = media.ensure(f'sp_{r["id"]}', r["logo"], LOGO_WIDTH)
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    media.save()
                    raise SystemExit(f'{r["name"]}: Commons に断られた（HTTP 429）。時間をおいてやり直す')
                print(f'[warn] {r["name"]}: HTTP {e.code}')
        extra = ja.get(r["id"], {})
        sector = r["sector"] or extra.get("sector", "")
        name = r["name_fix"] or r["name"]
        notes.append({
            "id": r["id"],
            "fields": {
                "ID": r["id"], "Name": name, "NameSub": r["name_ja"] if r["name_ja"] != name else "",
                "Code": r["ticker"], "Sector": sector, "SubSector": r["sub_industry"],
                "Logo": deck.img(logo) if logo else "", "LogoCredit": media.credit_line(logo) if logo else "",
                "Summary": r["summary_fix"] or extra.get("summary", "") or r["summary"],
                "Founded": r["founded"], "Dissolved": r["dissolved"], "Listed": "",
                "Periods": r["periods"].replace("、", "<br>"),
                "Status": "現在の構成銘柄" if r["now"] else "過去の構成銘柄", "HQ": r["hq"], "Source": SOURCE,
                "AskSector": "1" if sector else "", "Retired": "",
            },
            "media": [media.dir / logo] if logo else [],
            "tags": ["現在の構成銘柄" if r["now"] else "過去の構成銘柄"] + ([f"分野::{sector}"] if sector else []),
        })
    media.save()
    deck.build(config, notes)


if __name__ == "__main__":
    main()
