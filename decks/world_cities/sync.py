"""世界の主要都市デッキの正本（cities.tsv）を作る・足りない欄を埋める。

    .venv/bin/python decks/world_cities/sync.py

都市の選び方（2026-12-22 に利用者と決めた4つ。どれか1つに当てはまれば入れる）:
- 人口: Natural Earth の「人の住む場所」にある、国連の都市圏人口の推計（POP2025）の上位 POP_TOP 都市。
- 観光: 英語版ウィキペディア「List of cities by international visitors」の、Euromonitor の訪問者数の上位100（2018年）
  と、2024年・2025年の上位の表にある都市。
- 首都: 世界の国デッキに入る国・地域（countries.tsv の scope が territory でないもの）の今の首都
  （Wikidata の P36 のうち終わりの年が無いもの。首都が複数ある国はすべて）。2026-12-22 に足した。
- 古都（歴史上の都）: picks.tsv に手で書いたもの。
- 知名度: 記事のある言語版ウィキペディアの数（Wikidata のサイトリンクのうちウィキペディアのもの）が WIKI_LANGS_MIN 以上の都市。
  候補は Natural Earth の「人の住む場所」（Wikidata の Q番号があるもの）。ほかの理由で入った都市にも、数が基準以上なら付ける。
  2026-12-30 に利用者と決めた（覚えておきたい都市を増やすため。先進国の都市が多く入る）。
- 世界遺産: 世界遺産すべて（ユネスコの公開データ。約1,200件）の登録名（英語）か構成資産の名前（英語・現地語。
  2026-12-24 に足した）に名前が出てくる、今もある都市。
  Wikidata で遺産（P757）の所在地（P131 を2段まで）のうち名前が登録名に出てくるもの（集落か基礎自治体に当たり、
  国・州ではなく、人口1万人以上）と、Natural Earth の「人の住む場所」（人口1万人以上）で同じ国の遺産の登録名に
  名前が出てくるものを合わせ、HERITAGE_SKIP（別の語に当たったもの・地域名・重複）を除く。picks.tsv の「世界遺産」の行も足す。

突き合わせ:
- 都市ごとに Wikidata の項目（Q番号）を決め、それを id にする。同じ都市が2つの理由で選ばれたら1行にまとめる。
- 日本語名は日本語版ウィキペディアの記事名（かっこの補足と、中国・日本・韓国の「市」「特別市」などは外す）。
- 座標・人口（その年）・国は Wikidata。日本の都市は都道府県も（P131 をたどる）。
- cities.tsv は毎回作り直す。名前・国の直しは NAME_FIX・COUNTRY_FIX・LOCATION_FIX・MERGE に書く（表を手で直さない）。
"""
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

DECK_DIR = Path(__file__).resolve().parent
ROOT = DECK_DIR.parent.parent
sys.path.insert(0, str(ROOT))
from ankigen import data  # noqa: E402

TSV = DECK_DIR / "cities.tsv"
PICKS = DECK_DIR / "picks.tsv"
USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"
NE_PLACES = ROOT / "cache" / "ne10" / "ne_10m_populated_places" / "ne_10m_populated_places.shp"
NE_URL = "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_populated_places.zip"
VISITORS = "List_of_cities_by_international_visitors"
POP_TOP = 100
HERITAGE_MIN_POP = 10000
WIKI_LANGS_MIN = 120
# 機械的に決まる日本語名の直し（行政区画の「市」「県」が付いたもの、日本語版に記事が無いもの）
NAME_FIX = {
    "Q31026": "ヤレン", "Q34126": "フナフティ",
    "Q1519": "アブダビ", "Q289693": "シャールジャ", "Q239": "ブリュッセル", "Q3604": "ジブチ",
    "Q10392": "ブカシ", "Q7568": "ジョグジャカルタ", "Q1842": "ルクセンブルク", "Q1711521": "ナスカ",
    "Q1848": "サンマリノ", "Q857618": "ヤルカンド", "Q190165": "ルアンパバーン", "Q182565": "プーケット",
    "Q12478970": "チラチャップ", "Q3320803": "イカレ", "Q141238874": "ハロン", "Q986737": "スコータイ",
    "Q172146": "中壢",
    # 2026-12-24 に構成資産から足した都市（日本語版に記事が無いもの、記事名が別のものに当たったもの。AI が書いた読み）
    "Q18088965": "ベルフ・エン・ダール", "Q10032": "ブンニク", "Q1806732": "ソオレタマ", "Q2429147": "サラヤン",
    "Q9086012": "テペヒ・デル・リオ", "Q85867165": "ダルカウエ", "Q4778099": "安渓", "Q2960445": "カムペーンペット",
    "Q162976": "アルペン", "Q1645056": "イーリャ・コンプリーダ", "Q1020776": "カボ・サン・ルーカス",
}
# 国が1つに決まらない都市（Wikidata に係争や昔の国が並ぶもの）の国
COUNTRY_FIX = {"Q131416": "ru", "Q11739": "pk", "Q220": "it", "Q193722": "ru", "Q25270": "xk",
               "Q1410": "gi", "Q19520": "ru", "Q39420": "ru"}  # ジブラルタル・ポドリスク・ソチ（ソ連やスペインの主張が並ぶ）
# 国で答えられない都市の書き方（「所在地」の答え）
LOCATION_FIX = {"Q1218": "イスラエル／パレスチナ（帰属に争いがある）",
                "Q7525": "ウクライナ／ロシア（帰属に争いがある。ロシアが実効支配）"}  # セヴァストポリ
# 同じ都市の別項目は1つにまとめる（左を右へ）。入れないもの（州や県の項目、重複）は None
MERGE = {"Q5368613": "Q986737", "Q1026100": "Q5869", "Q188096": None, "Q240": "Q239", "Q36399": "Q36167", "Q212938": "Q1218",
         "Q131546626": "Q3274"}  # マナグア（首都の欄が記事の無い別項目を指している）

# 都市と遺産の組で、構成資産の名前に当たったが別の場所のもの（都市は残す）
HERITAGE_PAIR_SKIP = {
    ("Q22889", "430"),    # バース（ハドリアヌスの長城の「浴場」）
    ("Q187136", "1561"),  # 洛陽（泉州の洛陽橋）
    ("Q205914", "1248"),  # 麗江（桂林の漓江）
    ("Q16553", "1466"),   # サンノゼ（サン・アントニオのサン・ホセ伝道所）
    ("Q37100", "877"),    # オークランド（オークランド諸島）
    ("Q2907", "1459"),    # スクレ（エクアドルのマリスカル・スクレ）
}
# 世界遺産の登録名との突き合わせで拾うが、都市としては入れないもの（Q番号）。
# 自然の地名・州や地域の名前・別の語に当たったもの（Mesa Verde の Mesa など）・同じ都市の別項目
HERITAGE_SKIP = {
    # 2026-12-24 に構成資産の名前まで広げたときに当たった、別の語・別の場所（AI が目で見て選んだもの）
    "Q2470217",   # サグラダ・ファミリア（聖堂の項目）
    "Q3621",      # ドゥーツ（ケルンの地区）
    "Q428846",    # ブリッツ（ベルリンの地区）
    "Q23660569",  # カストロ（チロエのカストロと重複する別項目）
    "Q189392",    # カルナック（神殿の名前）
    "Q7253",      # パダン（パダン・パンジャン駅）
    "Q11414487",  # 吉野（鹿児島の吉野疏水。奈良の吉野町ではない）
    "Q1062078",   # 長嶺県（景徳鎮の長嶺の磁石の鉱山）
    "Q1851",      # アルハンゲリスク（大天使ミカエルの聖堂）
    "Q334197",    # ヴィラ・ヴェーリャ（パラチーの丘の名前）
    "Q427075",    # テンプル（ユニティ・テンプル）
    "Q165450",    # アラル（ベシュ・アラル自然保護区）
    "Q1030194", "Q1626079", "Q1092797", "Q201007", "Q56135", "Q54118", "Q1020263", "Q504394", "Q3763",
    "Q44241", "Q44215", "Q170688",   # カパック・ニャンの区間の名前に出てくる、同じ名前の別の町
    "Q729562",    # 玉門市（玉門関は敦煌にある）
    "Q942696",    # キングストン（ノーフォーク島）
    "Q2448272",   # アジェンデ（バジェ・デ・アジェンデは別の町）
    "Q288",       # トゥール（tours-observatoires は「見張りの塔」）
    "Q105056",    # ビキン（町ではなく川の谷）
    "Q79848",     # サウサンプトン（バミューダのサウサンプトン砦）
    "Q614072",    # トラスカラ王国
    "Q1819433",   # サンタ・アナ・デル・ヤクマ（チキトスのサンタ・アナ伝道所は別の村）
    "Q27194740",  # サンティアゴ（広場・教会の名前）
    "Q192896",    # カーライル（ポート・カーライルで当たった）
    "Q40747",     # ピア（ピエールの遺跡）
    "Q763015",    # ナヴァーイー（タシュケントのナヴァーイー劇場）
    "Q1350724",   # 屋久島（島の名前）
    "Q453502",    # 奄美（島の名前）
    "Q1010129",   # サン・アグスティン（遺跡公園）
    "Q176592",    # オネガ（湖の名前）
    "Q433861",    # アルタイ（山脈）
    "Q1865092",   # ムランジェ（山）
    "Q33428",     # ヴィン（寺の名の一部）
    "Q6454",      # カレー（ノール＝パ・ド・カレーの地域名）
    "Q173121",    # ケレタロ（シエラ・ゴルダの州名）
    "Q61301",     # カンペチェ（州名）
    "Q251329",    # ガヤー（ブッダガヤと重複）
    "Q611444",    # チャンパーサック（県・地域名）
    "Q3889",      # マプト（国立公園名）
    "Q852577",    # カールズバッド（洞窟の名前）
    "Q675576",    # プエブロ（タオス・プエブロ）
    "Q1393804",   # ヴィクトリア・フォールズ（滝の名前）
    "Q740833",    # サンタ・マリア（布教施設の名前）
    "Q7192944",   # ンゴロンゴロ（保全地域）
    "Q3761",      # アクラ（グレーター・アクラ州）
    "Q24603",     # インディペンデンス（独立記念館）
    "Q49261",     # メサ（メサ・ヴェルデ）
    "Q33690701",  # リスボン（別項目。Q597 を使う）
    "Q1750050",   # カザンラク（別項目）
    "Q56412783",  # クロムニェジーシュ（別項目）
    "Q9899",      # アムステルダム（基礎自治体の項目。Q727 を使う）
    "Q360643",    # 蘇州（別項目）
    "Q3366952",   # アルタ（別項目）
}
COLUMNS = ["id", "name_ja", "name_en", "country", "pref", "location", "lat", "lon",
           "population", "population_year", "metro_pop", "metro_rank", "visitors_rank", "wiki_langs",
           "reasons", "note", "heritage", "heritage_parts", "enwiki", "jawiki"]
COMMENT = (
    "世界の主要都市の生データ（正本）。直すのはこのファイル（都市を足すときは picks.tsv に書いて sync.py）。\n"
    "id=Wikidata の Q番号 / country=ISO 2文字の国コード / pref=日本の都市の都道府県 / location=国で答えられない都市の書き方\n"
    "population=Wikidata の人口（市域。年は population_year）/ metro_pop・metro_rank=国連の都市圏人口の推計（2025年）とその世界順位"
    "（上位の都市だけ）/ visitors_rank=Euromonitor の外国人訪問者数の順位（2018年。上位100だけ）\n"
    "wiki_langs=記事のある言語版ウィキペディアの数 / reasons=選んだ理由（人口・観光・首都・古都・世界遺産・知名度。「,」区切り）/ note=古都の説明 / heritage=関わる世界遺産の登録番号（「,」区切り）\n"
    "heritage_parts=登録名ではなく構成資産の名前に都市名が出てくる遺産の、その構成資産（JSON。{登録番号: [構成資産の名前]}）"
)
# 日本語版ウィキペディアの記事名から外す接尾辞（中国・日本・韓国・台湾の都市）
SUFFIX = re.compile(r"(特別市|広域市|直轄市|特別自治市|市|都|町)$")
# 都市名をそのまま国名で答えられてしまう都市国家など（所在地の問いを作らない。地図の問いだけ）
_last = [0.0]


def fetch(url):
    wait = 1.0 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=120) as res:
                _last[0] = time.time()
                return res.read()
        except Exception as err:
            if attempt == 4:
                raise
            retry = getattr(err, "headers", None) and err.headers.get("Retry-After")
            time.sleep(int(retry) if retry and retry.isdigit() else 10 * (attempt + 1))


def wd_api(**params):
    params.update(format="json")
    return json.loads(fetch("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(params)))


def ne_places():
    import geopandas as gpd
    import io
    import zipfile
    if not NE_PLACES.exists():
        NE_PLACES.parent.mkdir(parents=True, exist_ok=True)
        zipfile.ZipFile(io.BytesIO(fetch(NE_URL))).extractall(NE_PLACES.parent)
    return gpd.read_file(NE_PLACES)


def population_top():
    """[(Q番号, 都市圏人口, 順位)]。POP2025（国連の推計）が無い場所は POP_MAX で並べる。"""
    g = ne_places()
    g = g[g["WIKIDATAID"].notna() & (g["WIKIDATAID"] != "")]
    # POP2025 は国連の推計で、単位は千人
    g = g.assign(pop=(g["POP2025"] * 1000).where(g["POP2025"] > 0, g["POP_MAX"]))
    g = g.sort_values("pop", ascending=False).drop_duplicates("WIKIDATAID")
    return [(q, int(p), i) for i, (q, p) in enumerate(zip(g["WIKIDATAID"], g["pop"]), 1)][:POP_TOP]


def wiki_langs(e):
    """記事のある言語版ウィキペディアの数（サイトリンクのうち「〜wiki」で、ウィキペディア以外のものを除く）。"""
    return sum(1 for k in e.get("sitelinks", {}) if k.endswith("wiki") and k not in NON_WIKIPEDIA)


NON_WIKIPEDIA = {"commonswiki", "specieswiki", "metawiki", "wikidatawiki", "mediawikiwiki", "sourceswiki",
                 "outreachwiki", "wikimaniawiki", "foundationwiki", "incubatorwiki", "wikifunctionswiki"}


def wiki_langs_candidates():
    """Natural Earth の「人の住む場所」のうち、サイトリンク（ウィキペディア以外も含む）が WIKI_LANGS_MIN 以上のもの。
    ウィキペディアだけの数は、あとで項目を取ってから数え直す。"""
    g = ne_places()
    qs = sorted(set(g["WIKIDATAID"][g["WIKIDATAID"].notna() & (g["WIKIDATAID"] != "")]))
    out = []
    for i in range(0, len(qs), 400):
        vals = " ".join("wd:" + q for q in qs[i:i + 400])
        out += [b["c"]["value"].rsplit("/", 1)[1] for b in sparql(
            "SELECT ?c WHERE { VALUES ?c { %s } ?c wikibase:sitelinks ?n . FILTER(?n >= %d) }" % (vals, WIKI_LANGS_MIN))]
    return out


def visitor_titles():
    """[(英語版の記事名, Euromonitor 2018 の順位 or None)]。2018年の上位100と、2024・2025年の表の都市。"""
    text = fetch(f"https://en.wikipedia.org/w/index.php?title={VISITORS}&action=raw").decode("utf-8")
    out = []
    for head in re.split(r"\n==\s*", text)[1:]:
        title = head.split("==", 1)[0].strip()
        if not re.match(r"(2016/2018|2024|2025)", title):
            continue
        for row in head.split("|-")[1:]:
            cells = [c.strip() for c in re.split(r"\n\|\|?|\|\|", row) if c.strip()]
            link = re.search(r"\[\[([^\]|#]+)", row)
            if not link:
                continue
            rank = None
            if title.startswith("2016/2018") and cells and cells[0].isdigit():
                rank = int(cells[0])
                if rank > 100:
                    continue
            out.append((link.group(1).strip(), rank))
    return out


def sparql(query):
    data_ = urllib.parse.urlencode({"query": query, "format": "json"}).encode()
    for attempt in range(5):
        try:
            req = urllib.request.Request("https://query.wikidata.org/sparql", data=data_,
                                         headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=300) as res:
                return json.loads(res.read())["results"]["bindings"]
        except Exception:
            if attempt == 4:
                raise
            time.sleep(15 * (attempt + 1))


def _norm(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower()


def _named_in(name, title):
    return bool(re.search(r"\b" + re.escape(_norm(name)) + r"\b", _norm(title)))


def _components():
    """{登録番号: [構成資産の名前（ユネスコの公開データの英語・現地語の名前）]}。"""
    out = {}
    for x in json.loads((ROOT / "cache" / "whc001.json").read_text(encoding="utf-8")):
        try:
            cl = json.loads(x.get("components_list") or "[]")
        except ValueError:
            cl = []
        names = [re.sub(r"\s+", " ", html.unescape(c["name"])).strip() for c in cl if c.get("name")]
        out[str(x["id_no"])] = list(dict.fromkeys(n for n in names if n))
    return out


def heritage_cities():
    """{Q番号: {遺産の登録番号: [名前が出てくる構成資産]}}。世界遺産すべての登録名か構成資産の名前に名前が出てくる都市。
    登録名に出てくれば構成資産は [] にする（構成資産の名前を出すのは、登録名に出てこないときだけ）。

    2026-12-24 に構成資産の名前まで広げた（利用者の指示）。
    """
    sys.path.insert(0, str(ROOT / "decks" / "world_heritage"))
    import sync as wh
    sites = wh.load_unesco()
    comps = _components()

    def hits(name, sid):
        """名前が遺産 sid に出てくるなら、出てくる構成資産の [名前]（登録名に出れば []）。出てこなければ None。"""
        if _named_in(name, sites[sid]["name_en"]):
            return []
        parts = [c for c in comps.get(sid, []) if _named_in(name, c)]
        return parts or None

    found = {}

    def note(q, sid, parts):
        d = found.setdefault(q, {})
        if sid in d and d[sid] == []:
            return
        d[sid] = [] if parts == [] else list(dict.fromkeys(d.get(sid, []) + parts))
    # 1. Wikidata: 遺産の所在地（P131 を2段まで）
    rows = sparql("""SELECT DISTINCT ?whs ?loc ?label WHERE { ?item wdt:P757 ?whs .
      { ?item wdt:P131 ?loc . } UNION { ?item wdt:P131/wdt:P131 ?loc . }
      ?loc rdfs:label ?label . FILTER(LANG(?label) = "en") }""")
    cand = {}
    for b in rows:
        sid = re.split(r"[-\s]|bis", b["whs"]["value"])[0]
        if sid not in sites:
            continue
        q = b["loc"]["value"].rsplit("/", 1)[1]
        core = re.sub(r"\s*\(.*\)$", "", re.sub(r",.*$", "", b["label"]["value"]))
        if len(core) >= 3:
            h = hits(core, sid)
            if h is not None:
                cand.setdefault(q, {})[sid] = h
    qs = list(cand)
    for i in range(0, len(qs), 120):
        vals = " ".join("wd:" + q for q in qs[i:i + 120])
        for b in sparql("""SELECT ?loc (MAX(?p) AS ?pop) (SAMPLE(?s) AS ?settle) (SAMPLE(?bad) AS ?big) WHERE {
          VALUES ?loc { %s } OPTIONAL { ?loc wdt:P1082 ?p }
          OPTIONAL { ?loc wdt:P31/wdt:P279* ?s . VALUES ?s { wd:Q486972 wd:Q15284 } }
          OPTIONAL { ?loc wdt:P31/wdt:P279* ?bad .
                     VALUES ?bad { wd:Q6256 wd:Q10864048 wd:Q3624078 wd:Q107390 wd:Q13220204 } }
        } GROUP BY ?loc""" % vals):
            q = b["loc"]["value"].rsplit("/", 1)[1]
            pop = float(b["pop"]["value"]) if "pop" in b else 0
            if "settle" in b and "big" not in b and pop >= HERITAGE_MIN_POP:
                for sid, h in cand[q].items():
                    note(q, sid, h)
    # 2. Natural Earth: 同じ国の遺産の登録名・構成資産に名前が出てくる場所
    g = ne_places()
    g = g[(g["POP_MAX"] >= HERITAGE_MIN_POP) & g["WIKIDATAID"].notna() & (g["WIKIDATAID"] != "")]
    places = list(zip(g["NAME"], g["ISO_A2"].str.lower(), g["WIKIDATAID"]))
    for sid, x in sites.items():
        cs = set(x["countries"].split(","))
        for name, iso, q in places:
            if iso in cs and len(name) >= 4:
                h = hits(name, sid)
                if h is not None:
                    note(q, sid, h)
    out = {}
    for q, v in found.items():
        v = {sid: ps for sid, ps in v.items() if (q, sid) not in HERITAGE_PAIR_SKIP}
        if q not in HERITAGE_SKIP and v:
            out[q] = dict(sorted(v.items(), key=lambda t: int(t[0])))
    return out


def capitals():
    """[Q番号]。世界の国デッキに入る国・地域の今の首都。"""
    scope = {r["code"] for r in data.read_tsv(ROOT / "decks" / "countries" / "countries.tsv")
             if r["scope"] != "territory"}
    rows = sparql("""SELECT DISTINCT ?iso ?cap WHERE { ?c wdt:P297 ?iso ; p:P36 ?st . ?st ps:P36 ?cap .
      FILTER NOT EXISTS { ?st pq:P582 ?end } FILTER NOT EXISTS { ?st wikibase:rank wikibase:DeprecatedRank } }""")
    return [b["cap"]["value"].rsplit("/", 1)[1] for b in rows if b["iso"]["value"].lower() in scope]


JAWIKI_LISTS = ["世界遺産の一覧 (アジア)", "世界遺産の一覧 (ヨーロッパ)", "世界遺産の一覧 (アフリカ)",
                "世界遺産の一覧 (北アメリカ・中央アメリカ)", "世界遺産の一覧 (南アメリカ)", "世界遺産の一覧 (オセアニア)"]
JAWIKI_CACHE = ROOT / "cache" / "world_cities_jawiki_heritage.json"
# 一覧の表の ID の誤り（ヴィスビューは表で 735 になっているが、ユネスコの登録番号は 731）
JAWIKI_ID_FIX = {("735", "ハンザ同盟都市ヴィスビュー"): "731"}


def _wikitext_plain(t):
    """表の1マスの wikitext を文字だけにする（[[記事|表示]] は表示、脚注・テンプレート・タグは外す）。"""
    t = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", t, flags=re.S)
    # {{仮リンク|記事|en|英語の記事|label=表示}} は表示（無ければ記事名）
    t = re.sub(r"\{\{仮リンク\|([^|{}]*)\|[^{}]*?(?:\|label=([^|{}]*))?\}\}", lambda m: m.group(2) or m.group(1), t)
    t = re.sub(r"\{\{[^{}]*\}\}", "", t)
    t = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"<[^>]+>|'{2,}", "", t)
    return re.sub(r"\s+", " ", t).strip()


def jawiki_heritage_names(refresh=False):
    """{登録番号: 日本語の登録名}。日本語版ウィキペディアの地域ごとの「世界遺産の一覧」の表（登録名・ID の列）から。"""
    if JAWIKI_CACHE.exists() and not refresh:
        return json.loads(JAWIKI_CACHE.read_text(encoding="utf-8"))
    out = {}
    for page in JAWIKI_LISTS:
        res = json.loads(fetch("https://ja.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "parse", "page": page, "prop": "wikitext", "format": "json", "formatversion": 2})))
        for row in res["parse"]["wikitext"].split("\n|-"):
            m = re.search(r"whc\.unesco\.org/(?:en/)?list/(\d+)", row)
            if not m:
                continue
            cells = [c for c in re.split(r"\|\||\n\|", row) if c.strip()]
            # 1マス目が画像、2マス目が登録名
            names = [c for c in cells if not re.search(r"\[\[(?:ファイル|画像|File|Image):", c)]
            if names:
                name = _wikitext_plain(names[0].lstrip("|"))
                if name and not re.fullmatch(r"[\d\s年]*", name):
                    out.setdefault(JAWIKI_ID_FIX.get((m.group(1), name), m.group(1)), name)
    JAWIKI_CACHE.parent.mkdir(parents=True, exist_ok=True)
    JAWIKI_CACHE.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    return out


def heritage_names(ids):
    """{登録番号: (日本語の登録名, ユネスコの英語の登録名)}。日本語名は、世界遺産デッキにある遺産はその名前
    （検定の公式テキストの表記）、無い遺産は日本語版ウィキペディアの「世界遺産の一覧」の表の登録名。

    2026-12-22 に Wikidata の日本語ラベルをやめた（遺産を構成する都市の項目の名前まで拾い、都市名が出ていた）。
    2026-12-24 に、デッキに無い遺産を英語のまま出すのをやめた（すべて日本語名で、という利用者の指示）。
    """
    sys.path.insert(0, str(ROOT / "decks" / "world_heritage"))
    import sync as wh
    own = {r["id"]: r["name_ja"] for r in data.read_tsv(ROOT / "decks" / "world_heritage" / "sites.tsv") if r["name_ja"]}
    jw = jawiki_heritage_names()
    unesco = wh.load_unesco()
    out = {}
    for i in ids:
        en = html.unescape(unesco.get(i, {}).get("name_en", ""))
        ja = own.get(i) or jw.get(i, "")
        if not ja:
            print(f"[warn] 登録番号 {i}: 日本語の登録名が見つからない（{en}）")
        if ja or en:
            out[i] = (html.unescape(ja), en)
        else:
            print(f"[warn] 登録番号 {i}: 登録名が見つからない")
    return out


def resolve_titles(titles):
    """{英語版の記事名: Q番号}。英語版ウィキペディアの API で転送をたどり、記事の Wikidata 項目を取る。"""
    out = {}
    titles = list(dict.fromkeys(titles))
    for i in range(0, len(titles), 50):
        chunk = titles[i:i + 50]
        res = json.loads(fetch("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "query", "titles": "|".join(chunk), "redirects": 1, "prop": "pageprops",
             "ppprop": "wikibase_item", "format": "json"})))["query"]
        mapping = {t: t for t in chunk}
        for key in ("normalized", "redirects"):
            for n in res.get(key, []):
                for t, v in mapping.items():
                    if v == n["from"]:
                        mapping[t] = n["to"]
        qid = {p["title"]: p.get("pageprops", {}).get("wikibase_item") for p in res.get("pages", {}).values()}
        for t in chunk:
            if qid.get(mapping[t]):
                out[t] = qid[mapping[t]]
            else:
                print(f"[warn] 記事が見つからない: {t}")
    return out


def entities(qids, props="labels|claims|sitelinks", sitefilter="jawiki|enwiki"):
    out = {}
    qids = list(dict.fromkeys(qids))
    for i in range(0, len(qids), 50):
        res = wd_api(action="wbgetentities", ids="|".join(qids[i:i + 50]), props=props,
                     languages="ja|en", **({"sitefilter": sitefilter} if sitefilter else {}))
        out.update(res.get("entities", {}))
    return out


def claim_ids(e, prop):
    return [c["mainsnak"]["datavalue"]["value"]["id"] for c in e.get("claims", {}).get(prop, [])
            if c["mainsnak"].get("datavalue") and c.get("rank") != "deprecated"]


def best_claims(e, prop):
    cs = [c for c in e.get("claims", {}).get(prop, []) if c["mainsnak"].get("datavalue")]
    pref = [c for c in cs if c.get("rank") == "preferred"]
    return pref or [c for c in cs if c.get("rank") != "deprecated"]


def population(e):
    """(人口, 年)。いちばん新しい年の値。"""
    best = None
    for c in e.get("claims", {}).get("P1082", []):
        if not c["mainsnak"].get("datavalue") or c.get("rank") == "deprecated":
            continue
        amount = int(float(c["mainsnak"]["datavalue"]["value"]["amount"]))
        year = 0
        for q in c.get("qualifiers", {}).get("P585", []):
            if q.get("datavalue"):
                year = int(q["datavalue"]["value"]["time"][1:5])
        if best is None or year > best[1]:
            best = (amount, year)
    return best or ("", "")


def ja_name(e, country):
    title = e.get("sitelinks", {}).get("jawiki", {}).get("title") or e.get("labels", {}).get("ja", {}).get("value", "")
    title = re.sub(r"\s*[（(].*?[)）]$", "", title)
    if country in ("cn", "jp", "kr", "kp", "tw") and len(title) > 2:
        title = SUFFIX.sub("", title)
    return title


def main():
    picks = data.read_tsv(PICKS)
    rows = {}

    def add(q, reason):
        q = MERGE.get(q, q)
        if q is None:
            return {c: "" for c in COLUMNS} | {"reasons": [], "heritage": ""}
        r = rows.setdefault(q, {c: "" for c in COLUMNS} | {"id": q, "reasons": []})
        if reason not in r["reasons"]:
            r["reasons"].append(reason)
        return r

    for q, pop, rank in population_top():
        r = add(q, "人口")
        r["metro_pop"], r["metro_rank"] = str(pop), str(rank)

    for q in capitals():
        add(q, "首都")

    vis = visitor_titles()
    titles = [t for t, _ in vis] + [p["enwiki"] for p in picks]
    qmap = resolve_titles(titles)
    for t, rank in vis:
        if t in qmap:
            r = add(qmap[t], "観光")
            if rank and (not r["visitors_rank"] or rank < int(r["visitors_rank"])):
                r["visitors_rank"] = str(rank)
    for p in picks:
        if p["enwiki"] not in qmap:
            continue
        r = add(qmap[p["enwiki"]], p["reason"])
        if p["note"]:
            r["note"] = p["note"]
        if p["heritage"]:
            ids = [h for h in (r["heritage"].split(",") if r["heritage"] else []) + p["heritage"].split(",") if h]
            r["heritage"] = ",".join(dict.fromkeys(ids))

    for q, found in heritage_cities().items():
        r = add(q, "世界遺産")
        merged = [h for h in (r["heritage"].split(",") if r["heritage"] else []) + list(found) if h]
        r["heritage"] = ",".join(dict.fromkeys(merged))
        parts = {sid: ps for sid, ps in found.items() if ps}
        if parts:
            r["heritage_parts"] = json.dumps(parts, ensure_ascii=False)
    hnames = heritage_names(sorted({h for r in rows.values() for h in r["heritage"].split(",") if h}, key=int))
    data.write_tsv(DECK_DIR / "heritage_names.tsv",
                   [{"id": k, "name": v[0], "name_en": v[1]} for k, v in sorted(hnames.items(), key=lambda t: int(t[0]))],
                   ["id", "name", "name_en"],
                   "都市に関わる世界遺産の登録名（sync.py が作る）。name=日本語名（世界遺産デッキにある遺産はその名前、"
                   "無い遺産は日本語版ウィキペディアの「世界遺産の一覧」の登録名）/ name_en=ユネスコの英語の登録名")

    for q in wiki_langs_candidates():
        add(q, "知名度")

    links = entities(list(rows), props="sitelinks", sitefilter="")
    for q in list(rows):
        n = wiki_langs(links.get(q, {}))
        rows[q]["wiki_langs"] = str(n)
        if n >= WIKI_LANGS_MIN:
            add(q, "知名度")
        elif "知名度" in rows[q]["reasons"]:
            rows[q]["reasons"].remove("知名度")
            if not rows[q]["reasons"]:
                del rows[q]
    ents = entities(list(rows))
    # 国（P17）の ISO コード
    cq = {c for e in ents.values() for c in claim_ids(e, "P17")}
    cents = entities(list(cq), props="claims")
    iso = {q: (cents[q].get("claims", {}).get("P297", [{}])[0].get("mainsnak", {}).get("datavalue", {})
               .get("value", "") or "").lower() for q in cents}
    # 日本の都道府県（P131 を2段までたどる）
    prefs = {}
    jp = [q for q, e in ents.items() if any(iso.get(c) == "jp" for c in claim_ids(e, "P17"))]
    up = {q: claim_ids(ents[q], "P131") for q in jp}
    lv1 = entities([p for ps in up.values() for p in ps], props="labels|claims")
    lv2 = entities([p for q in lv1 for p in claim_ids(lv1[q], "P131")], props="labels")
    for q in jp:
        for p in up[q] + [pp for p in up[q] for pp in claim_ids(lv1.get(p, {}), "P131")]:
            name = (lv1.get(p) or lv2.get(p) or {}).get("labels", {}).get("ja", {}).get("value", "")
            if re.search(r"(都|道|府|県)$", name) and name not in ("北海道庁",):
                prefs[q] = name
                break
        if ents[q].get("labels", {}).get("ja", {}).get("value") == "東京都":
            prefs[q] = "東京都"

    out = []
    for q, r in rows.items():
        e = ents.get(q, {})
        current = [c["mainsnak"]["datavalue"]["value"]["id"] for c in e.get("claims", {}).get("P17", [])
                   if c["mainsnak"].get("datavalue") and c.get("rank") != "deprecated"
                   and "P582" not in c.get("qualifiers", {})]
        countries = list(dict.fromkeys(iso.get(c, "") for c in current))
        countries = [c for c in countries if c]
        country = COUNTRY_FIX.get(q) or (countries[0] if len(countries) == 1 else "")
        coord = best_claims(e, "P625")
        lat = lon = ""
        if coord:
            v = coord[0]["mainsnak"]["datavalue"]["value"]
            lat, lon = f"{v['latitude']:.4f}", f"{v['longitude']:.4f}"
        pop, year = population(e)
        r.update({
            "name_en": e.get("labels", {}).get("en", {}).get("value", ""),
            "country": country, "pref": prefs.get(q, ""), "lat": lat, "lon": lon,
            "population": str(pop), "population_year": str(year or ""),
            "enwiki": e.get("sitelinks", {}).get("enwiki", {}).get("title", ""),
            "jawiki": e.get("sitelinks", {}).get("jawiki", {}).get("title", ""),
        })
        r["name_ja"] = NAME_FIX.get(q) or ja_name(e, country)
        r["location"] = LOCATION_FIX.get(q, "")
        if not country and not r["location"]:
            print(f"[warn] {q} {r['name_ja']}: 国が1つに決まらない {countries}（country か location を手で入れる）")
        if not r["name_ja"]:
            print(f"[warn] {q} {r['name_en']}: 日本語名が無い")
        r["reasons"] = ",".join(x for x in ("人口", "観光", "首都", "古都", "世界遺産", "知名度") if x in r["reasons"])
        out.append(r)
    out.sort(key=lambda r: (r["country"], r["name_en"]))
    data.write_tsv(TSV, out, COLUMNS, COMMENT)
    print(f"{len(out)}都市 → {TSV}")


if __name__ == "__main__":
    main()
