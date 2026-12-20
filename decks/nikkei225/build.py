"""日経225 のデッキを作る。

    .venv/bin/python decks/nikkei225/build.py

いまの構成銘柄の1社が1ノート（companies.tsv の now のある行。一覧は sync.py が作る）。カードは1種類:
    業種  企業名 → 業種
ロゴは裏面に出すだけ（ロゴ → 企業名のカードと、指数から外れた会社は 2026-12-20 にやめた）。
"""
import hashlib
import html
import re
import sys
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent

from ankigen import commons, data, deck  # noqa: E402

LOGO_WIDTH = 330
BRAND_WIDTH = 250
SOURCE = ("構成銘柄と入れ替え・設立・業種・上場日: 日本語版ウィキペディア　解散日・ロゴ・概要: Wikidata（未確認。一部の業種と概要は AI が補った）　"
          "商品・ブランドと企業間の関係: AI が書いたもの（未確認）")


# 記事の「業種」は証券コード協議会の番号で書かれていることがある
TSE = {"0050": "水産・農林業", "1050": "鉱業", "2050": "建設業", "3050": "食料品", "3100": "繊維製品", "3150": "パルプ・紙",
       "3200": "化学", "3250": "医薬品", "3300": "石油・石炭製品", "3350": "ゴム製品", "3400": "ガラス・土石製品",
       "3450": "鉄鋼", "3500": "非鉄金属", "3550": "金属製品", "3600": "機械", "3650": "電気機器", "3700": "輸送用機器",
       "3750": "精密機器", "3800": "その他製品", "4050": "電気・ガス業", "5050": "陸運業", "5100": "海運業", "5150": "空運業",
       "5200": "倉庫・運輸関連業", "5250": "情報・通信業", "6050": "卸売業", "6100": "小売業", "7050": "銀行業",
       "7100": "証券、商品先物取引業", "7150": "保険業", "7200": "その他金融業", "8050": "不動産業", "9050": "サービス業"}
# いま入っていない会社の業種（東証の33業種）を、日経の業種の呼び方に寄せる。1対1に決まらないものはそのまま
NIKKEI = {"水産・農林業": "水産", "建設業": "建設", "食料品": "食品", "繊維製品": "繊維", "石油・石炭製品": "石油",
          "ゴム製品": "ゴム", "ガラス・土石製品": "窯業", "非鉄金属": "非鉄金属製品", "金属製品": "非鉄金属製品",
          "その他製品": "その他製造", "陸運業": "陸運", "海運業": "海運", "空運業": "空運", "倉庫・運輸関連業": "倉庫",
          "情報・通信業": "情報・通信", "卸売業": "商社", "銀行業": "銀行", "証券、商品先物取引業": "証券", "証券業": "証券",
          "保険業": "保険", "その他金融業": "その他金融", "不動産業": "不動産", "サービス業": "サービス"}

NO_LOGO = {"株式会社フジタ", "株式会社日本興業銀行", "三洋電機株式会社", "住友大阪セメント株式会社", "三菱UFJニコス株式会社",
           "東北東ソー化学株式会社", "三菱製鋼株式会社", "三菱倉庫株式会社", "みずほ信託銀行株式会社", "みずほ証券株式会社",
           "明治乳業株式会社", "（過去データ）明治製菓株式会社", "新日本石油株式会社",
           "パナソニック エレクトリックワークス株式会社", "株式会社SCREENホールディングス", "ソフトバンクグループ株式会社"}

def brand_stem(b):
    return "nkb_" + b["id"][3:] + "_" + hashlib.sha1(b["brand"].encode()).hexdigest()[:6]


def listing(cell):
    """「;」区切りを、1つならそのまま、2つ以上なら箇条書きにする。"""
    items = [html.escape(t.strip()) for t in cell.split(";") if t.strip()]
    if len(items) <= 1:
        return "".join(items)
    return '<ul class="flag-list">' + "".join(f"<li>{t}</li>" for t in items) + "</ul>"


def main():
    config = deck.load_config(DECK_DIR)
    # いまの構成銘柄だけを入れる（外れた会社は companies.tsv に残すが、デッキには入れない）
    rows = [r for r in data.read_tsv(DECK_DIR / "companies.tsv") if not r["skip"] and r["now"]]
    # その会社のものでないロゴ（グループや後の会社のロゴ、社屋の写真）は使わない
    for r in rows:
        if r["name"] in NO_LOGO:
            r["logo"] = ""
    media = commons.Media(DECK_DIR)
    extra = {r["name"]: r for r in data.read_tsv(DECK_DIR / "extra.tsv")}
    media.prefetch([(f'nk_{r["id"]}', r["logo"]) for r in rows if r["logo"]], LOGO_WIDTH)
    # 商品・ブランドと企業間の関係（brands.tsv は AI が書いたもの。画像は brands_sync.py が探した brand_images.tsv）
    rel = {r["id"]: r for r in data.read_tsv(DECK_DIR / "brands.tsv")}
    brands = {}
    for b in data.read_tsv(DECK_DIR / "brand_images.tsv"):
        brands.setdefault(b["id"], []).append(b)
    wanted = [(brand_stem(b), b["image_fix"] or b["image"]) for bs in brands.values() for b in bs
              if (b["image_fix"] or b["image"]) not in ("", "-")]
    media.prefetch(wanted, BRAND_WIDTH)
    notes = []
    for r in rows:
        logo = None
        if r["logo"]:
            try:
                logo = media.ensure(f'nk_{r["id"]}', r["logo"], LOGO_WIDTH)
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    media.save()
                    raise SystemExit(f'{r["name"]}: Commons に断られた（HTTP 429）。時間をおいてやり直す')
                print(f'[warn] {r["name"]}: HTTP {e.code}')
        x = extra.get(r["name"], {})
        for k in ("founded", "dissolved", "summary"):
            r[k] = x.get(k) or r[k]
        r["name_fix"] = r["name_fix"] or x.get("show", "")
        r["industry"] = TSE.get(r["industry"], r["industry"])
        sector = r["sector"] or x.get("sector") or NIKKEI.get(r["industry"], r["industry"])
        name = r["name_fix"] or re.sub(r"^（[^）]*）|\[http.*$", "", r["name"].replace("株式会社", "")).strip()
        listed = (r["listed"] + "〜" + r["delisted"]) if r["listed"] else ("〜" + r["delisted"] if r["delisted"] else "")
        summary = r["summary_fix"] or r["summary"]
        if r["successor"] and not x.get("summary"):
            summary = (summary + "。" if summary else "") + f"いまの{r['successor']}につながる会社"
        tiles, credits, files = [], [], []
        for b in brands.get(r["id"], []):
            title = b["image_fix"] or b["image"]
            img = None
            if title and title != "-":
                try:
                    img = media.ensure(brand_stem(b), title, BRAND_WIDTH)
                except urllib.error.HTTPError as e:
                    if e.code == 429:
                        media.save()
                        raise SystemExit(f'{b["brand"]}: Commons に断られた（HTTP 429）。時間をおいてやり直す')
                    print(f'[warn] {b["brand"]}: HTTP {e.code}')
            if img:
                tiles.append(f'<div class="s-brand">{deck.img(img)}{html.escape(b["brand"])}</div>')
                credits.append(f'{html.escape(b["brand"])}: {media.credit_line(img)}')
                files.append(media.dir / img)
            else:
                tiles.append(f'<div class="s-brand noimg">{html.escape(b["brand"])}</div>')
        tiles.sort(key=lambda t: "noimg" in t)   # 画像のあるものを先に
        x2 = rel.get(r["id"], {})
        notes.append({
            "id": r["id"],
            "fields": {
                "ID": r["id"], "Name": name,
                "NameSub": "当時の社名: " + r["old_names"] if r["old_names"] and r["old_names"] != name else "",
                "Code": r["code"], "Sector": sector,
                "SubSector": r["industry"] if r["sector"] and r["industry"] != r["sector"] else "",
                "Logo": deck.img(logo) if logo else "", "LogoCredit": media.credit_line(logo) if logo else "",
                "Summary": summary, "Founded": r["founded"], "Dissolved": r["dissolved"], "Listed": listed,
                "Periods": "<br>".join(("1970年以前" + p if p.startswith("〜") else p) + ("現在" if p.endswith("〜") else "")
                                      for p in r["periods"].split("、")),
                "Status": "現在の構成銘柄" if r["now"] else "過去の構成銘柄", "HQ": "", "Source": SOURCE,
                "AskSector": "1" if sector else "", "Retired": "",
                "Brands": f'<div class="s-brand-list">{"".join(tiles)}</div>' if tiles else "",
                "BrandCredit": "　".join(credits),
                "Group": listing(x2.get("group", "")), "Parent": listing(x2.get("parent", "")),
                "Subsidiaries": listing(x2.get("subsidiaries", "")), "Affiliates": listing(x2.get("affiliates", "")),
                "RelNote": html.escape(x2.get("note", "")),
            },
            "media": ([media.dir / logo] if logo else []) + files,
            "tags": ["現在の構成銘柄" if r["now"] else "過去の構成銘柄"] + ([f"業種::{sector.replace(' ', '_')}"] if sector else []),
        })
    media.save()
    deck.build(config, notes)


if __name__ == "__main__":
    main()
