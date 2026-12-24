"""世界の通貨のデッキを作る。

    .venv/bin/python decks/currencies/build.py

ノートは2種類（同じノートの型で、IsUnit・IsMoney で作り分ける）:
    単位  通貨（currencies.tsv の1行）  →  円との為替レート（「100大韓民国ウォンはおよそ何円？」→「約11円」）
    貨幣  硬貨・紙幣（money.tsv の1行）の画像  →  額面（「1,000円」）
為替レートは、ビルドのたびに ExchangeRate-API の無料の配信（円が基準）から取る（できるだけ新しい値にするため。
2026-12-24 に利用者の指示）。同じ日のうちは cache/currencies_rates.json を使う。
"""
import html
import json
import math
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import commons, data, deck  # noqa: E402

USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"
RATES_URL = "https://open.er-api.com/v6/latest/JPY"
RATES_CACHE = ROOT / "cache" / "currencies_rates.json"
RATES_MAX_AGE = 6 * 3600       # これより古い配信の値は取り直す
IMAGE_WIDTH = 500           # Commons の標準の幅から（公式サイトの画像もこの幅の2倍までに縮める）
JST = timezone(timedelta(hours=9))
SOURCE = ("為替レート: ExchangeRate-API（https://www.exchangerate-api.com）　通貨の一覧: Wikidata、ウィキペディア日本語版　"
          "硬貨・紙幣の選び方は AI が調べたもの（未確認）")


def rates():
    """{コード: 1単位あたりの円}, 配信の日時（日本時間の文字列）。"""
    cached = json.loads(RATES_CACHE.read_text()) if RATES_CACHE.exists() else None
    if not cached or time.time() - cached.get("_fetched", 0) > RATES_MAX_AGE:
        req = urllib.request.Request(RATES_URL, headers={"User-Agent": USER_AGENT})
        try:
            cached = json.load(urllib.request.urlopen(req, timeout=60)) | {"_fetched": time.time()}
            RATES_CACHE.parent.mkdir(parents=True, exist_ok=True)
            RATES_CACHE.write_text(json.dumps(cached))
        except (urllib.error.URLError, TimeoutError) as e:
            if not cached:
                raise
            print(f"[warn] 為替レートを取り直せなかった（{e}）。前に取った値を使う")
    when = datetime.fromtimestamp(cached["time_last_update_unix"], JST)
    yen = {c: 1 / v for c, v in cached["rates"].items() if v}
    return yen, f"{when:%Y年%-m月%-d日}の値"


def shrink(path, width):
    """公式サイトから取った画像を、幅 width までに縮める（大きな画像でデッキが重くならないように）。"""
    from PIL import Image
    with Image.open(path) as im:
        if im.width <= width:
            return
        im = im.copy()
    im.thumbnail((width, width * 4))
    im.save(path)


def sig(x, digits=2):
    """有効数字 digits 桁の数を、桁区切りのある文字列にする（156.2 → 160、1.06 → 1.1）。"""
    if x == 0:
        return "0"
    e = math.floor(math.log10(abs(x)))
    v = round(x, digits - 1 - e)
    if v >= 10 ** (digits - 1) or digits - 1 - e <= 0:
        return f"{int(round(v)):,}"
    return f"{v:.{digits - 1 - e}f}"


def amount(per_unit):
    """円が1以上になる、10のべき（1・10・100…）の量。"""
    k = 0
    while per_unit * 10 ** k < 1:
        k += 1
    return 10 ** k


def main():
    config = deck.load_config(DECK_DIR)
    yen, date = rates()
    countries = {r["code"]: r for r in data.read_tsv(ROOT / "decks" / "countries" / "countries.tsv")}
    currencies = {r["code"]: r for r in data.read_tsv(DECK_DIR / "currencies.tsv")}

    def country_names(r):
        """使っている国・地域の名前。人口の多い順（アメリカ合衆国ドルならアメリカが先）。"""
        cs = [countries[c] for c in r["countries"].split(",") if c in countries]
        return [c["name_ja"] for c in sorted(cs, key=lambda c: -int(c["population"] or 0))]

    def short(names):
        return "・".join(names[:3]) + ("など" if len(names) > 3 else "")

    notes = []
    for code, r in currencies.items():
        if code == "JPY" or code not in yen:
            continue
        per = yen[code]
        n = amount(per)
        names = country_names(r)
        notes.append({
            "id": "unit-" + code,
            "fields": {
                "ID": "unit-" + code, "Name": html.escape(r["name_ja"]), "Code": code,
                "Countries": deck.listing("、".join(names)), "CountriesShort": html.escape(short(names)),
                "Amount": html.escape(f"{n:,}{r['name_ja']}"), "Rate": f"約{sig(per * n)}円",
                "RateDetail": f"1{html.escape(r['name_ja'])} ＝ {sig(per, 4)}円", "RateDate": date,
                "Source": SOURCE, "IsUnit": "1",
            },
            "tags": ["単位"],
        })

    media = commons.Media(DECK_DIR)
    money = data.read_tsv(DECK_DIR / "money.tsv")
    media.prefetch([(f'cur_{m["id"]}', m["image"]) for m in money if m["image"]], IMAGE_WIDTH)
    no_image = 0
    for m in money:
        if not m["image"] and not m["image_url"]:
            no_image += 1   # 画像の無い種類は、表に残すがカードにしない（あとで画像を探す）
            continue
        r = currencies.get(m["code"])
        if not r:
            print(f'[warn] {m["id"]}: 通貨 {m["code"]} が currencies.tsv に無い')
            continue
        name = None
        try:
            if m["image"]:
                name = media.ensure(f'cur_{m["id"]}', m["image"], IMAGE_WIDTH)
            elif m["image_url"]:
                host = urllib.parse.urlparse(m["page_url"] or m["image_url"]).netloc.removeprefix("www.")
                url = urllib.parse.quote(m["image_url"], safe=":/?&=%#+,;@~")   # 空白や日本語などの入った URL
                name = media.ensure_url(f'cur_{m["id"]}', url,
                                        {"author": m["issuer"], "license": f"公式サイトから引用（{host}）",
                                         "source_url": m["page_url"]})
        except urllib.error.HTTPError as e:
            if e.code == 429 and m["image"]:
                media.save()
                raise SystemExit(f'{m["id"]}: Commons に断られた（HTTP 429）。時間をおいてやり直す')
            print(f'[warn] {m["id"]}: HTTP {e.code}')
        except Exception as e:  # noqa: BLE001  公式サイトがつながらないなど
            print(f'[warn] {m["id"]}: {e}')
        if name and not m["image"]:
            shrink(media.dir / name, IMAGE_WIDTH * 2)
        if not name:
            print(f'[warn] {m["id"]}: 画像が無いので作らない')
            continue
        value = float(m["value"])
        yen_value = "" if m["code"] == "JPY" else f"約{sig(value * yen[m['code']])}円"
        notes.append({
            "id": "money-" + m["id"],
            "fields": {
                "ID": "money-" + m["id"], "Name": html.escape(r["name_ja"]), "Code": m["code"],
                "Countries": deck.listing("、".join(country_names(r))),
                "Image": deck.img(name), "Denom": html.escape(m["denom"]), "MoneyKind": m["kind"],
                "Issuer": html.escape(m["issuer"]), "Series": html.escape(m["series"]),
                "Yen": yen_value, "RateDate": date if yen_value else "",
                "Credit": media.credit_line(name) + ("（Wikimedia Commons）" if m["image"] else ""),
                "Note": html.escape(m["note"]), "Source": SOURCE, "IsMoney": "1",
            },
            "media": [media.dir / name],
            "tags": ["貨幣", f"貨幣::{m['kind']}"],
        })
    media.save()
    print(f"貨幣: 画像が無くてカードにしなかった種類 {no_image}")
    deck.build(config, notes)


if __name__ == "__main__":
    main()
