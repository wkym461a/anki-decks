"""検定の形式の問題（questions.txt）を読み、4択のカードのノートにする。

問題は、遺産のスライド（sites.tsv と components.tsv から作る裏面）に書いてあることだけを根拠にする。
そのために、問題ごとに「スライドのどこが根拠か」を M の行に書き、ビルドのときに
その文字列がスライドに実際にあるかを確かめる（無ければ止める）。あった箇所は裏面で強調する。

questions.txt の書式（1問がひとかたまり。# で始まる行と空行は無視）:

    [660-01] 誤
    Q 『法隆寺地域の仏教建造物群』の説明として、正しくないものはどれか。
    - 選択肢
    * 答えの選択肢（「正しくないもの」を選ぶ問題では、正しくない選択肢に * を付ける）
    - 選択肢
    - 選択肢
    E 解説（無くてもよい）
    M スライドにある文字列 | 別の文字列 | @criteria

- [ID] は「遺産の登録番号-連番」。カードは ID で見分けるので、変えると学習の記録が切れる。
- ID の後ろは問い方（TYPES）。
- Q を何行か書くと改行になる。Q の中の {1}〜{4} は「（①選択肢1）」のように選択肢を文中に埋める
  （「文中の語句で正しくないものはどれか」の形。このとき選択肢の並びは混ぜない）。
- M は | 区切り。@name @criteria @year @country @category は、その欄を丸ごと強調する。
"""
import html
import re

TYPES = {
    "正": "正しいもの",
    "誤": "正しくないもの",
    "組": "組み合わせ",
    "推": "説明からの推測",
    "空": "空欄",
    "文": "文中の語句",
}
FIELD_MARKS = {"@name": "Name", "@criteria": "Criteria", "@year": "Year",
               "@country": "Country", "@category": "Category"}
TEXT_FIELDS = ["Summary", "Note", "Points", "Components"]
NUMBERS = "①②③④"
MARK_OPEN = '<mark class="hl">'


def read_questions(path):
    """questions.txt を [{id, site_id, type, stem, choices, answer, explain, marks}] で返す。"""
    questions, q = [], None
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.fullmatch(r"\[(\d+)-(\w+)\]\s*(\S+)", line)
        if m:
            q = {"id": f"{m.group(1)}-{m.group(2)}", "site_id": m.group(1), "type": m.group(3),
                 "stem": [], "choices": [], "answer": None, "explain": [], "marks": [], "line": n}
            questions.append(q)
            continue
        if q is None or len(line) < 2 or line[1] != " " or line[0] not in "Q-*EM":
            raise ValueError(f"questions.txt {n}行目: 読めない行: {line}")
        key, text = line[0], line[2:].strip()
        if key == "Q":
            q["stem"].append(text)
        elif key in "-*":
            if key == "*":
                if q["answer"] is not None:
                    raise ValueError(f'{q["id"]}: 答え（*）が2つある')
                q["answer"] = len(q["choices"])
            q["choices"].append(text)
        elif key == "E":
            q["explain"].append(text)
        else:
            q["marks"] += [t.strip() for t in text.split("|") if t.strip()]
    seen = set()
    for q in questions:
        if q["id"] in seen:
            raise ValueError(f'{q["id"]}: ID が重なっている')
        seen.add(q["id"])
        if q["type"] not in TYPES:
            raise ValueError(f'{q["id"]}: 問い方 {q["type"]} は無い（{"・".join(TYPES)}）')
        if len(q["choices"]) != 4 or q["answer"] is None or not q["stem"]:
            raise ValueError(f'{q["id"]}: 問い（Q）・選択肢4つ・答え（*）1つが要る')
        if not q["marks"]:
            raise ValueError(f'{q["id"]}: 根拠（M）が無い')
    return questions


def _mark_text(source, text):
    """HTML のうちタグの外の文字だけを見て、text を <mark> で囲む。返すのは (結果, 囲んだ数)。"""
    count = 0
    parts = re.split(r"(<[^>]*>)", source)
    for i in range(0, len(parts), 2):
        for needle in dict.fromkeys([text, html.escape(text)]):
            if needle in parts[i]:
                count += parts[i].count(needle)
                parts[i] = parts[i].replace(needle, f"{MARK_OPEN}{needle}</mark>")
                break
    return "".join(parts), count


def highlight(fields, marks):
    """スライドの欄に根拠の強調を入れたものと、見つからなかった文字列の一覧を返す。"""
    out, missing = dict(fields), []
    for m in marks:
        if m in FIELD_MARKS:
            f = FIELD_MARKS[m]
            out[f] = f"{MARK_OPEN}{out[f]}</mark>"
            continue
        found = False
        for f in TEXT_FIELDS:
            out[f], n = _mark_text(out[f], m)
            found = found or n > 0
        if not found:
            missing.append(m)
    if MARK_OPEN in out["Components"]:  # 根拠が構成資産の一覧の中にあるときは、一覧を開いておく
        out["Components"] = out["Components"].replace('<details class="s-comp-fold">',
                                                      '<details class="s-comp-fold" open>')
    return out, missing


def _stem_html(q):
    stem = "<br>".join(q["stem"])
    fixed = "{1}" in stem
    for i, c in enumerate(q["choices"]):
        token = "{%d}" % (i + 1)
        if fixed and token not in stem:
            raise ValueError(f'{q["id"]}: Q に {token} が無い')
        stem = stem.replace(token, f'<span class="x-ph">（{NUMBERS[i]}{c}）</span>')
    return stem, fixed


def notes(questions, sites):
    """sites は {登録番号: {"fields": スライドの欄, "tags": [...], "media": [...]}}。"""
    out, errors = [], []
    for q in questions:
        site = sites.get(q["site_id"])
        if site is None:
            errors.append(f'{q["id"]}: sites.tsv に {q["site_id"]} が無い')
            continue
        fields, missing = highlight(site["fields"], q["marks"])
        errors += [f'{q["id"]}: 根拠がスライドに無い: {m}' for m in missing]
        stem, fixed = _stem_html(q)
        choices = "".join(
            f'<li data-i="{i}"{" data-ok=\"1\"" if i == q["answer"] else ""}>'
            f'<span class="x-no">{NUMBERS[i]}</span><span class="x-t">{c}</span></li>'
            for i, c in enumerate(q["choices"]))
        fields.update({
            "QID": q["id"], "Type": TYPES[q["type"]], "Stem": stem, "Choices": choices,
            "Fixed": "1" if fixed else "", "Explain": "<br>".join(q["explain"]),
        })
        out.append({
            "id": q["id"], "fields": fields, "media": site["media"], "warn": site.get("warn", ""),
            "site": site.get("site", {}),
            "tags": site["tags"] + ["検定2級", "形式::" + TYPES[q["type"]]],
        })
    if errors:
        raise ValueError("questions.txt に直すところがある:\n  " + "\n  ".join(errors))
    return out
