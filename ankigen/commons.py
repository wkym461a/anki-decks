"""Wikimedia Commons から画像を取り、ライセンスと作者を記録する。

画像は ID をファイル名にして各デッキの media/ に置き、出どころは credits.tsv に残す。
credits.tsv に載っている Commons のファイル名と生データの指定が同じなら、取り直さない。
"""
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import data

API = "https://commons.wikimedia.org/w/api.php"
# 個人を特定する情報は入れない（外部サービスへ送られるため）
USER_AGENT = "anki-deck-builder/0.1 (study deck generator)"

CREDIT_COLUMNS = ["file", "commons_title", "author", "license", "license_url", "source_url"]
CREDIT_COMMENT = (
    "画像の出どころ（自動で書かれる。手で直さない）。\n"
    "file=media/ 内のファイル名、commons_title=Wikimedia Commons のファイル名（Commons 以外の画像は、その URL）"
)


def _get(url, retries=5):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as res:
                return res.read()
        except urllib.error.HTTPError as e:
            if attempt == retries - 1 or e.code not in (429, 500, 502, 503, 504):
                raise
            # 「取りすぎ」と言われたら、相手が指定した秒数（無ければ長め）待ってからやり直す
            wait = int(e.headers.get("Retry-After") or 0) or 20 * (attempt + 1)
            print(f"[wait] HTTP {e.code}。{wait} 秒待つ")
            time.sleep(min(wait, 300))
        except Exception:
            if attempt == retries - 1:
                raise
            time.sleep(5 * (attempt + 1))


def _plain(text):
    """extmetadata の値は HTML なので、文字だけにする。"""
    text = re.sub(r"<[^>]+>", "", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _author(meta):
    """作者名。権利を放棄した画像では、作者欄に定型の長い文が入っていることがあるので捨てる。"""
    for key in ("Artist", "Credit"):
        text = _plain(meta.get(key))
        if text and text != "Own work" and "copyright holder of this work" not in text and len(text) <= 200:
            return text
    return ""


STANDARD_WIDTHS = [960, 500, 330, 250, 120]   # Commons が用意している標準の幅（大きい順）


def file_infos(titles, width):
    """Commons のファイルをまとめて調べる（1回の問い合わせで50件まで）。{ファイル名: file_info と同じ dict}。

    無いファイルは結果に入らない。ファイル名は、空白区切り・先頭大文字にそろえたもので引く（normalize）。
    """
    out, small = {}, {}
    titles = sorted({normalize(t) for t in titles})
    for i in range(0, len(titles), 50):
        query = urllib.parse.urlencode({
            "action": "query", "format": "json", "formatversion": 2,
            "titles": "|".join(f"File:{t}" for t in titles[i:i + 50]),
            "prop": "imageinfo", "iiprop": "url|extmetadata|mime|size", "iiurlwidth": width,
        })
        for page in json.loads(_get(f"{API}?{query}"))["query"]["pages"]:
            if "imageinfo" not in page:
                continue
            info = page["imageinfo"][0]
            meta = {k: v.get("value", "") for k, v in info.get("extmetadata", {}).items()}
            name = normalize(page["title"].split(":", 1)[1])
            # 元の画像が頼んだ幅より小さいと、元のファイルそのものの URL が返る。元のファイルを続けて取ると
            # 断られる（HTTP 429）ので、元より小さい標準の幅の縮小版を頼み直す
            if "/thumb/" not in (info.get("thumburl") or "") and info.get("mime", "").startswith("image/"):
                fits = [w for w in STANDARD_WIDTHS if w < width and w <= info.get("width", 0)]
                if fits:
                    small.setdefault(fits[0], []).append(name)
                    continue
            out[normalize(page["title"].split(":", 1)[1])] = {
                "thumb_url": info.get("thumburl") or info["url"],
                "mime": info.get("mime", ""),
                "author": _author(meta),
                "license": _plain(meta.get("LicenseShortName")),
                "license_url": meta.get("LicenseUrl", ""),
                "source_url": info.get("descriptionurl", ""),
            }
        if i + 50 < len(titles):
            time.sleep(1.0)
    for w, names in small.items():
        time.sleep(1.0)
        out.update(file_infos(names, w))
    return out


def normalize(title):
    """Commons のファイル名を、Commons が返す形（空白区切り・先頭大文字）にそろえる。"""
    title = " ".join(title.replace("_", " ").split())
    return title[:1].upper() + title[1:]


def file_info(title, width):
    """Commons のファイル1件について、縮小版の URL とライセンス情報を返す。無ければ None。"""
    return file_infos([title], width).get(normalize(title))


class Media:
    """1つのデッキの media/ と credits.tsv を扱う。"""

    def __init__(self, deck_dir):
        self.dir = Path(deck_dir) / "media"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.credits_path = Path(deck_dir) / "credits.tsv"
        self.credits = {r["file"]: r for r in data.read_tsv(self.credits_path)}
        self.known = {}  # prefetch で先に調べた {ファイル名: 情報}

    def has(self, stem, commons_title):
        """その画像が、指定どおりのものとして media/ にもうあるか。"""
        commons_title = commons_title.replace("_", " ").strip()
        return any(name.rsplit(".", 1)[0] == stem and c["commons_title"] == commons_title
                   and (self.dir / name).exists() for name, c in self.credits.items())

    def prefetch(self, items, width):
        """これから ensure する (stem, Commons のファイル名) を、まとめて Commons に問い合わせておく。

        件数が多いデッキ用。1件ずつ問い合わせるより、相手のサーバーへの問い合わせが 1/50 で済む。
        """
        need = [t for stem, t in items if t.strip() and not self.has(stem, t)]
        if need:
            self.known.update(file_infos(need, width))

    def ensure(self, stem, commons_title, width):
        """Commons の画像を media/<stem>.<拡張子> に用意し、ファイル名を返す。取れなければ None。

        SVG は Commons 側で PNG にした縮小版を取る（Anki の端末によって SVG の表示が不安定なため）。
        width は Commons が用意している標準の幅（250, 330, 500, 960, 1280 など）から選ぶ。
        それ以外の幅は、その場で作らせることになり断られやすい。
        """
        commons_title = commons_title.replace("_", " ").strip()
        if not commons_title:
            return None
        for name, credit in self.credits.items():
            if name.rsplit(".", 1)[0] == stem and credit["commons_title"] == commons_title \
                    and (self.dir / name).exists():
                return name
        info = self.known.get(normalize(commons_title)) or file_info(commons_title, width)
        if info is None:
            print(f"[warn] Commons に見つからない: {commons_title}")
            return None
        ext = urllib.parse.urlparse(info["thumb_url"]).path.rsplit(".", 1)[-1].lower()
        if ext == "jpeg":
            ext = "jpg"
        name = f"{stem}.{ext}"
        for old in [n for n in self.credits if n.rsplit(".", 1)[0] == stem]:
            (self.dir / old).unlink(missing_ok=True)
            del self.credits[old]
        (self.dir / name).write_bytes(_get(info["thumb_url"]))
        self.credits[name] = {
            "file": name, "commons_title": commons_title, "author": info["author"],
            "license": info["license"], "license_url": info["license_url"],
            "source_url": info["source_url"],
        }
        self.fetched = getattr(self, "fetched", 0) + 1
        if self.fetched % 25 == 0 or not self.known:
            self.save()  # 件数が多いときは、毎回は書かない（最後に save() を呼ぶ）
        time.sleep(1.0)  # 相手のサーバーに続けて負荷をかけない
        return name

    def ensure_url(self, stem, url, credit):
        """Commons 以外（所蔵館などが自由に使えるとしている画像）を media/<stem>.<拡張子> に用意する。

        credit は {"author", "license", "license_url", "source_url"}。credits.tsv の commons_title には URL を書く。
        """
        for name, c in self.credits.items():
            if name.rsplit(".", 1)[0] == stem and c["commons_title"] == url and (self.dir / name).exists():
                return name
        body = _get(url)
        ext = {b"\xff\xd8": "jpg", b"\x89P": "png", b"GI": "gif", b"RI": "webp"}.get(body[:2])
        if not ext:
            print(f"[warn] 画像ではない: {url}")
            return None
        name = f"{stem}.{ext}"
        for old in [n for n in self.credits if n.rsplit(".", 1)[0] == stem]:
            (self.dir / old).unlink(missing_ok=True)
            del self.credits[old]
        (self.dir / name).write_bytes(body)
        self.credits[name] = {"file": name, "commons_title": url, "author": credit.get("author", ""),
                              "license": credit.get("license", ""), "license_url": credit.get("license_url", ""),
                              "source_url": credit.get("source_url", "")}
        self.save()
        time.sleep(1.0)
        return name

    def ensure_file(self, stem, path, key, credit):
        """手元にあるファイル（人が集めた画像など）を media/<stem>.<拡張子> に写す。

        key は credits.tsv の commons_title に書く出どころ（元の URL など）。credit は ensure_url と同じ。
        中身が同じなら写し直さない。
        """
        path = Path(path)
        name = f"{stem}.{path.suffix.lstrip('.').lower().replace('jpeg', 'jpg')}"
        body = path.read_bytes()
        dest = self.dir / name
        same = name in self.credits and self.credits[name]["commons_title"] == key \
            and dest.exists() and dest.read_bytes() == body
        if not same:
            for old in [n for n in self.credits if n.rsplit(".", 1)[0] == stem]:
                (self.dir / old).unlink(missing_ok=True)
                del self.credits[old]
            for old in self.dir.glob(f"{stem}.*"):
                old.unlink()
            dest.write_bytes(body)
        self.credits[name] = {"file": name, "commons_title": key, "author": credit.get("author", ""),
                              "license": credit.get("license", ""), "license_url": credit.get("license_url", ""),
                              "source_url": credit.get("source_url", "")}
        return name

    def credit_line(self, name):
        """スライドに出す「作者 / ライセンス」の1行。"""
        c = self.credits.get(name)
        if not c:
            return ""
        author = c["author"] if len(c["author"]) <= 60 else c["author"][:57] + "…"
        return " / ".join(p for p in [author, c["license"]] if p)

    def save(self):
        rows = [self.credits[k] for k in sorted(self.credits)]
        data.write_tsv(self.credits_path, rows, CREDIT_COLUMNS, CREDIT_COMMENT)
