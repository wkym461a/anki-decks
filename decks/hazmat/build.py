"""消防法の危険物デッキを作る。

    .venv/bin/python decks/hazmat/build.py

1物質が1ノート（substances.tsv の1行）。サブデッキは「消防法危険物::第4類::分類」のように、類の下に問い方を置く。
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DECK_DIR = Path(__file__).resolve().parent

from PIL import Image  # noqa: E402

from ankigen import commons, data, deck  # noqa: E402
import facilities  # noqa: E402  （このフォルダの facilities.py）
import structures  # noqa: E402  （このフォルダの structures.py）

PHOTO_WIDTH = 500
SOURCE = "品名の定義と指定数量: 消防法 別表第一、危険物の規制に関する政令 別表第三"
CLASS_NAMES = {"第4類": "引火性液体"}
# 第4類の品名: (定義, {区分: 指定数量})。区分の無い品名は "" が鍵
C4 = {
    "特殊引火物": ("発火点が100℃以下、または引火点が−20℃以下で沸点が40℃以下", {"": "50 L"}),
    "第1石油類": ("引火点が21℃未満", {"非水溶性液体": "200 L", "水溶性液体": "400 L"}),
    "アルコール類": ("炭素数が1〜3の飽和1価アルコール", {"": "400 L"}),
    "第2石油類": ("引火点が21℃以上70℃未満", {"非水溶性液体": "1,000 L", "水溶性液体": "2,000 L"}),
    "第3石油類": ("引火点が70℃以上200℃未満", {"非水溶性液体": "2,000 L", "水溶性液体": "4,000 L"}),
    "第4石油類": ("引火点が200℃以上250℃未満", {"": "6,000 L"}),
    "動植物油類": ("動物の脂肉や植物の種子・果肉から取った油で、引火点が250℃未満", {"": "10,000 L"}),
}


# 第4類の品名ごとの、ID に使う名前と代表の物質（消防法 別表第一の備考が名前を挙げている物質）
C4_ITEMS = {
    "特殊引火物": ("tokushu", "ジエチルエーテル、二硫化炭素"),
    "第1石油類": ("sekiyu1", "アセトン、ガソリン"),
    "アルコール類": ("alcohol", "メタノール、エタノール（別表第一には物質の名前が無い。AI が書いた）"),
    "第2石油類": ("sekiyu2", "灯油、軽油"),
    "第3石油類": ("sekiyu3", "重油、クレオソート油"),
    "第4石油類": ("sekiyu4", "ギヤー油、シリンダー油"),
    "動植物油類": ("doshokubutsu", ""),
}

# 動植物油類の区分の基準（ヨウ素価）と性質。裏面の「油の種類」の下に小さく出す
OIL_RULES = {
    "乾性油": "ヨウ素価が 130 以上。空気中で固まりやすく、布などにしみ込むと自然発火しやすい",
    "半乾性油": "ヨウ素価が 100〜130",
    "不乾性油": "ヨウ素価が 100 以下。固まりにくい",
}
VALUES_NOTE = {
    "pubchem": "数値: AI の下書きを PubChem の値と見比べたもの（資料によって少し違う）",
    "memory": "数値: AI が書いた未確認の値",
}


def water_side(text, fixed=""):
    """比重から「水より軽い／水より重い」を決める。fixed（表の water 列）があればそれを使う。どちらとも言えなければ ""。"""
    if fixed:
        return f"水より{fixed}"
    nums = [float(n) for n in re.findall(r"\d+\.\d+|\d+", text)]
    if not nums:
        return ""
    return "水より軽い" if max(nums) < 1 else "水より重い" if min(nums) > 1 else ""


def air_side(text):
    """蒸気比重から「空気より重い／軽い」を決める。"""
    nums = [float(n) for n in re.findall(r"\d+\.\d+|\d+", text)]
    if not nums:
        return ""
    return "空気より重い" if min(nums) > 1 else "空気より軽い" if max(nums) < 1 else ""


def picture(media, r):
    """裏面の画像を用意し、(ファイル名, 作者などの1行, 表示する幅) を返す。無ければ (None, "", None)。

    表示する幅は構造式の図だけ（px）。写真は None で、枠に合わせて表示する。
    """
    if r.get("figure"):  # 自分で描く構造式（作者の表示は要らない）。写真より先に使う
        name = f'hz_{r["id"]}_figure.png'
        width = structures.draw(r["figure"], media.dir / name)
        return name, "", width
    spec = r.get("photo", "")
    if not spec:
        return None, "", None
    if spec.startswith("images/"):  # このフォルダに置いた画像（AI で生成したもの）。Commons からは取らない
        name = f'hz_{r["id"]}_own.jpg'
        with Image.open(DECK_DIR / spec) as im:
            im = im.convert("RGB")
            im.thumbnail((PHOTO_WIDTH * 2, PHOTO_WIDTH * 2))
            im.save(media.dir / name, quality=88)
        return name, "AI で生成した画像", None
    crop = r.get("crop", "")
    # 切り抜くときは、切ったあとも細かく見えるように大きい版を取る
    photo = media.ensure(f'hz_{r["id"]}', spec, 1280 if crop else PHOTO_WIDTH)
    if not photo:
        return None, "", None
    credit = media.credit_line(photo) + "（Wikimedia Commons）"
    if crop:
        left, top, right, bottom = (float(v) for v in crop.split(","))
        out = f'hz_{r["id"]}_crop.jpg'
        with Image.open(media.dir / photo) as im:
            w, h = im.size
            part = im.convert("RGB").crop((round(left * w), round(top * h), round(right * w), round(bottom * h)))
            part.thumbnail((PHOTO_WIDTH * 2, PHOTO_WIDTH * 2))
            part.save(media.dir / out, quality=88)
        return out, credit + "。一部を切り抜き", None
    return photo, credit, None


def formula(text):
    """下付きの数字（₂ など）を <sub> にする。下付きの字が無いフォントの端末で、□ になるのを防ぐ。"""
    return re.sub(r"[₀-₉]+", lambda m: "<sub>" + "".join(str(ord(c) - 0x2080) for c in m.group()) + "</sub>", text)


def bullets(text):
    items = [t.strip() for t in text.split("<br>") if t.strip()]
    return "<ul>" + "".join(f"<li>{t}</li>" for t in items) + "</ul>" if items else ""


# 製造所等の裏面の「警報設備」に、どの区分にも付ける注記
ALARM_NOTE = '<div class="hz-need-note">指定数量が10倍以上の製造所等のうち、移動タンク貯蔵所以外の施設は警報設備を設ける必要がある。</div>'
# 注意事項の掲示板の色（規則 第18条第1項第5号）。(地の色, 文字の色, 見本の地の色)
SIGN_COLORS = {"禁水": ("青", "白", "#1f5fae"), "火気注意": ("赤", "白", "#c62828"), "火気厳禁": ("赤", "白", "#c62828")}


# 第4類のふつう（水より軽い・蒸気は空気より重い）と反対の物質の裏面に出す注記
GRAVITY_ODD = "第4類はふつう水より軽いので、第4類の中では特異"
VAPOR_ODD = "第4類の蒸気はふつう空気より重いので、第4類の中では特異"


def supervisor_table(code):
    """危険物保安監督者の選任が要るかの表。code は law_facilities.tsv の supervisor（4文字）。"""
    if len(code) != 4 or set(code) - set("YNn"):
        raise ValueError(f"law_facilities.tsv: supervisor は Y・N・n の4文字（{code}）")
    cell = {"Y": '<td class="yes">必要</td>', "N": '<td class="no">不要</td>', "n": '<td class="no">不要※</td>'}
    notes = ["第4類の危険物だけを扱う場合"]
    if code[0] != code[1] or code[2] != code[3]:   # 引火点で分かれる所は、第4類だけを扱うことが条件
        notes[0] += "。ほかの類の危険物も扱うなら必要"
    if "n" in code:
        notes.append("※ ボイラー・バーナーなどで危険物を消費するものと、容器に詰め替えるものだけ。ほかの一般取扱所は必要")
    return ('<table class="hz-need"><tr><th>倍数 ＼ 引火点</th><th>40℃ 未満</th><th>40℃ 以上</th></tr>'
            f'<tr><th>30倍以下</th>{cell[code[0]]}{cell[code[1]]}</tr>'
            f'<tr><th>30倍を超える</th>{cell[code[2]]}{cell[code[3]]}</tr></table>'
            + "".join(f'<div class="hz-need-note">{n}</div>' for n in notes))


def law_notes(media):
    """法令のノート（類別・製造所等・保安距離）。型は law.toml。"""
    notes = []
    for r in data.read_tsv(DECK_DIR / "law_classes.tsv"):
        notes.append({"id": r["id"], "tags": ["法令::類別"], "fields": {
            "ID": r["id"], "Group": "類別", "Name": r["name"], "Sub": r["number"], "Number": r["number"],
            "State": r["state"], "Burn": r["burn"], "Examples": deck.listing(r["examples"]),
            "Basis": "消防法 別表第一", "IsClass": "1"}})
    for r in data.read_tsv(DECK_DIR / "law_facilities.tsv"):
        if r["safety"] not in ("必要", "不要"):
            raise ValueError(f'law_facilities.tsv {r["id"]}: safety は 必要／不要')
        note = lambda text: re.sub(r"（(.+)）$", r'<div class="hz-need-note">\1</div>', text)  # 後ろの（ ）は小さく出す
        name = f'hzlaw_{r["id"]}.png'
        facilities.draw(r["figure"], media.dir / name)
        notes.append({"id": r["id"], "tags": ["法令::製造所等", f'製造所等::{r["kind"]}'], "media": [media.dir / name], "fields": {
            "ID": r["id"], "Group": "製造所等", "Name": r["name"], "Sub": r["kind"], "Figure": deck.img(name),
            "Define": r["define"], "Safety": r["safety"], "Numbers": bullets(r["numbers"]),
            "Supervisor": supervisor_table(r["supervisor"]), "Guard": note(r["guard"]),
            "Rules": note(r["rules"]), "Inspect": note(r["inspect"]),
            "Together": note(r["together"]), "Alarm": note(r["alarm"]) + ALARM_NOTE, "AutoAlarm": note(r["auto"]),
            "Clearance": note(r["clearance"]),
            "Basis": r["basis"] + "、第7条の3・第8条の5・第21条・第26条・第31条の2・第36条・第37条、規則 第38条" + ("、規則 第60条" if "不要）" in r["guard"] else ""),
            "IsFacility": "1"}})
    for r in data.read_tsv(DECK_DIR / "law_distances.tsv"):
        notes.append({"id": r["id"], "tags": ["法令::保安距離"], "fields": {
            "ID": r["id"], "Group": "保安距離", "Name": r["target"], "Meters": r["meters"], "Detail": r["detail"],
            "Basis": r["basis"], "IsDistance": "1"}})
    for name, (define, quantities) in C4.items():   # 第4類の品名（定義と指定数量は、物質のカードと同じもの）
        slug, examples = C4_ITEMS[name]
        quantity = deck.listing("、".join(f"{k}は {v}" if k else v for k, v in quantities.items()))
        notes.append({"id": f"c4-item-{slug}", "tags": ["第4類：引火性液体", "第4類::品名"], "fields": {
            "ID": f"c4-item-{slug}", "Group": "第4類の品名", "Name": name, "Define": define, "Examples": deck.listing(examples),
            "Quantity": quantity, "Basis": "消防法 別表第一 備考、政令 別表第三", "IsHinmei": "1"}})
    rows = data.read_tsv(DECK_DIR / "law_extinguishers.tsv")
    # カードは設備ごと（名称→第何種）。裏面は「第1種消火設備」のスライドで、その種の設備を並べる（問われた設備は太字）。
    # サイトには、種ごとに1枚だけ載せる（同じスライドが設備の数だけ並ばないように）
    def members(kind, asked=None):
        items = "".join(
            f'<li{" class=\"hz-asked\"" if o is asked else ""}>{o["name"]}'
            f'{"<small>（" + o["note"] + "）</small>" if o["note"] else ""}</li>'
            for o in rows if o["kind"] == kind)
        return f'<ul class="hz-members">{items}</ul>'

    shown = set()
    for r in rows:
        title = f'{r["kind"]}消火設備'
        site = {"skip": True} if r["kind"] in shown else {"fields": {"Name": title, "Members": members(r["kind"])}}
        shown.add(r["kind"])
        notes.append({"id": r["id"], "tags": ["法令::消火設備", f'消火設備::{r["kind"]}'], "site": site, "fields": {
            "ID": r["id"], "Group": "消火設備", "Name": r["name"], "Kind": r["kind"], "Title": title,
            "Members": members(r["kind"], r), "Basis": "政令 別表第五", "IsExtinguisher": "1"}})
    for r in data.read_tsv(DECK_DIR / "law_storage.tsv"):
        notes.append({"id": r["id"], "tags": ["法令::同時貯蔵"], "fields": {
            "ID": r["id"], "Group": "同時貯蔵", "Name": r["name"], "PairA": r["a"], "PairB": r["b"],
            "Reason": r["reason"], "Detail": "屋内貯蔵所・屋外貯蔵所で、類ごとにとりまとめて貯蔵し、相互に 1 m 以上の間隔を置く場合",
            "Basis": "政令 第26条第1項第1号の2、規則 第39条", "IsPair": "1"}})
    # 掲示板: カードは「条件1つ→種類」（条件ごと）と「種類→該当危険物」（種類ごと）。裏面はどちらも種類のスライド。
    # サイトには、種類のノートだけを載せる
    rows = data.read_tsv(DECK_DIR / "law_signs.tsv")

    def sign_fields(kind, asked=None):
        ground, letter, color = SIGN_COLORS[kind]
        items = "".join(f'<li{" class=\"hz-asked\"" if o is asked else ""}>{o["item"]}</li>' for o in rows if o["kind"] == kind)
        return {"Group": "掲示板", "Title": kind, "Kind": kind, "Members": f'<ul class="hz-members">{items}</ul>',
                "Colors": f'<span class="hz-sign" style="background:{color}">{kind}</span>地は{ground}色、文字は{letter}色',
                "Basis": "規則 第18条第1項第4号・第5号"}

    for r in rows:
        notes.append({"id": r["id"], "tags": ["法令::掲示板", f'掲示板::{r["kind"]}'], "site": {"skip": True},
                      "fields": dict(sign_fields(r["kind"], r), ID=r["id"], Name=r["item"], IsSignItem="1")})
    for i, kind in enumerate(SIGN_COLORS, 1):
        notes.append({"id": f"law-sign-{i}", "tags": ["法令::掲示板", f"掲示板::{kind}"],
                      "fields": dict(sign_fields(kind), ID=f"law-sign-{i}", Name=kind, IsSign="1")})
    # 危険物取扱者の免状: 種類（甲・乙・丙）と手続き（交付・書換え・再交付）
    for r in data.read_tsv(DECK_DIR / "law_licenses.tsv"):
        notes.append({"id": r["id"], "tags": ["法令::免状", "免状::種類"], "fields": {
            "ID": r["id"], "Group": "免状の種類", "Name": r["name"], "Sub": f'{r["name"]}危険物取扱者免状',
            "Handle": deck.listing(r["handle"], sep="／"), "Witness": r["witness"],
            "Basis": "消防法 第13条第3項・第13条の2第2項、規則 第49条", "IsLicense": "1"}})
    for r in data.read_tsv(DECK_DIR / "law_procedures.tsv"):
        notes.append({"id": r["id"], "tags": ["法令::免状", "免状::手続き"], "fields": {
            "ID": r["id"], "Group": "免状の手続き", "Name": r["name"], "Sub": f'免状の{r["name"]}',
            "Apply": deck.listing(r["apply"], sep="／"), "When": r["when"],
            "Basis": r["basis"], "IsProcedure": "1"}})
    # 保安講習: 状況 → 受講しなければならないか（対象）／いつまでに受けるか（期限）。
    # 裏面には、同じ問い方の状況と答えを全部並べる（問われた行は太字）。講習を行う人などは補足に出すだけ
    rows = data.read_tsv(DECK_DIR / "law_course.tsv")
    course_note = deck.listing("講習を行うのは都道府県知事／どの都道府県の講習を受けてもよい／"
                               "受けなければならないのに受けないと、免状の返納を命じられることがある", sep="／")
    flags = {"対象": "IsCourseWho", "期限": "IsCourseDue"}
    for r in rows:
        if r["kind"] not in flags:
            raise ValueError(f'law_course.tsv {r["id"]}: kind は 対象／期限')
        items = "".join(f'<li{" class=\"hz-asked\"" if o is r else ""}>{o["situation"]} → <span class="hz-course-item">{o["answer"]}</span></li>'
                        for o in rows if o["kind"] == r["kind"])
        notes.append({"id": r["id"], "tags": ["法令::保安講習", f'保安講習::{r["kind"]}'], "fields": {
            "ID": r["id"], "Group": f'保安講習の{r["kind"]}', "Name": "保安講習", "Sub": "危険物の取扱作業の保安に関する講習",
            "Situation": r["situation"], "Course": r["answer"], "CourseHint": r["note"], "CourseList": f'<ul class="hz-members">{items}</ul>',
            "CourseNote": f'<div class="hz-course-note">{course_note}</div>', "Basis": "消防法 第13条の2第5項・第13条の23、規則 第58条の14", flags[r["kind"]]: "1"}})
    return notes


def chem_notes():
    """物理化学（燃焼・消火）のノート。型は chem.toml。"""
    flags = {"燃焼の三要素": "IsElement", "燃焼の種類": "IsBurn", "消火の要素": "IsExt", "火災区分": "IsFire", "消火器区分": "IsFx"}
    rows = data.read_tsv(DECK_DIR / "chem.tsv")
    items = data.read_tsv(DECK_DIR / "chem_items.tsv")

    def fields(r, asked=None):
        mine = [i for i in items if i["kind"] == r["id"]]  # 燃焼の種類は、例を物質例の一覧から作る（問われた物質は太字）
        examples = "、".join(f'<b>{i["item"]}</b>' if i is asked else i["item"] for i in mine) or r["examples"]
        return {"Group": r["group"], "Name": r["name"], "State": r["state"], "Define": r["define"], "Examples": deck.listing(examples),
                "Target": r["target"], "Fires": deck.listing(r["fires"], "・"), "Effects": deck.listing(r["effects"], "・"),
                "Note": r["note"]}

    notes = []
    for r in rows:
        tags = [f'物理化学::{r["group"]}']
        notes.append({"id": r["id"], "tags": tags, "fields": dict(
            fields(r), ID=r["id"], HasTarget="1" if r["target"] else "", **{flags[r["group"]]: "1"})})
    by_id = {r["id"]: r for r in rows}
    for i in items:   # サイトには載せない（その種類のスライドがもう載っている）
        notes.append({"id": i["id"], "tags": ["物理化学::燃焼の種類"], "site": {"skip": True}, "fields": dict(
            fields(by_id[i["kind"]], i), ID=i["id"], Item=i["item"], IsBurnItem="1")})
    return notes


def main():
    config = deck.load_config(DECK_DIR)
    media = commons.Media(DECK_DIR)
    notes = []
    for r in data.read_tsv(DECK_DIR / "substances.tsv"):
        if r["class"] != "第4類":
            raise ValueError(f'substances.tsv {r["id"]}: まだ第4類だけ（{r["class"]}）')
        define, quantities = C4[r["hinmei"]]
        if r["soluble"] and r["soluble"] not in quantities:
            raise ValueError(f'substances.tsv {r["id"]}: {r["hinmei"]} に区分 {r["soluble"]} は無い')
        photo, credit, width = picture(media, r)
        if width:  # 構造式の図は、決めた幅で出す（どの物質でも結合の長さが同じに見えるように）
            tag = f'<img src="{photo}" class="hz-figure" style="width:{width}px">'
        else:
            tag = deck.img(photo) if photo else ""
        fields = {
            "Photo": tag, "PhotoCredit": credit,
            "ID": r["id"], "Class": r["class"], "ClassName": CLASS_NAMES[r["class"]],
            "Name": r["name"], "Alias": deck.listing(r["alias"]), "Formula": formula(r["formula"]),
            "Hinmei": r["hinmei"], "Soluble": r["soluble"],
            "Quantity": quantities.get(r["soluble"], ""),  # 区分のある品名で区分が空（未確認）なら、出さない
            "Define": define, "Points": bullets(r.get("points", "")), "Source": SOURCE, "C4": "1",
            "Flash": r["flash"], "Ignition": r["ignition"], "Boiling": r["boiling"], "Gravity": r["gravity"],
            "GravitySide": water_side(r["gravity"], r.get("water", "")),
            "Vapor": r.get("vapor", ""), "VaporSide": air_side(r.get("vapor", "")),
            "FlashNote": r.get("flash_note", ""), "IgnitionNote": r.get("ignition_note", ""),
            "BoilingNote": r.get("boiling_note", ""),
            "GravityNote": GRAVITY_ODD if water_side(r["gravity"], r.get("water", "")) == "水より重い" else "",
            "VaporNote": VAPOR_ODD if air_side(r.get("vapor", "")) == "空気より軽い" else "",
            "Iodine": r.get("iodine", ""), "KindRule": OIL_RULES.get(r["kind"], ""),
            "Range": r["range"], "Kind": r["kind"], "ValuesNote": VALUES_NOTE.get(r["values_from"], ""),
        }
        notes.append({"id": r["id"], "fields": fields, "tags": [f'{r["class"]}：{CLASS_NAMES[r["class"]]}', f'品名::{r["hinmei"]}'],
                      "media": [media.dir / photo] if photo else [], "warn": "" if r["checked"] else "物質の選び方と品名が未確認"})
    law = law_notes(media)
    media.save()
    # .apkg は1つ（2026-12-26 に、3つに分けていたものをまとめた）。ページは第4類・法令・物理化学で分ける。
    # 第4類の品名は法令のノートの型だが、サブデッキが「第4類」なので、第4類のページに載せる
    law_config = deck.load_config(DECK_DIR, "law.toml")
    hinmei = [n for n in law if n["fields"].get("IsHinmei")]
    hinmei_config = dict(law_config, site=dict(
        law_config["site"], merge=True, section="品名", slug="hazmat-c4-hinmei",
        status="品名の分類基準と指定数量は、消防法の別表第一と危険物の規制に関する政令の別表第三と照らして確かめました。"))
    deck.build(config, notes, extra=[(hinmei_config, hinmei),
                                     (law_config, [n for n in law if not n["fields"].get("IsHinmei")]),
                                     (deck.load_config(DECK_DIR, "chem.toml"), chem_notes())])


if __name__ == "__main__":
    main()
