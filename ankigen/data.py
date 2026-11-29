"""生データ（TSV）の読み書き。

書式: タブ区切り・UTF-8。先頭の（# で始まらない）行が列名。# で始まる行と空行は無視する。
セルの中でタブと改行は使えない（改行したいときは <br> と書く）。
"""
from pathlib import Path


def read_tsv(path):
    """TSV を [{列名: 値}] で返す。ファイルが無ければ空のリスト。"""
    path = Path(path)
    if not path.exists():
        return []
    columns, rows = None, []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.startswith("#"):
            continue
        cells = [c.strip() for c in raw.split("\t")]
        if columns is None:
            columns = cells
            continue
        cells += [""] * (len(columns) - len(cells))
        rows.append(dict(zip(columns, cells)))
    return rows


def write_tsv(path, rows, columns, comment=None):
    """[{列名: 値}] を TSV に書く。comment は先頭に # 付きで入れる説明（複数行可）。"""
    lines = [f"# {c}" for c in (comment or "").splitlines()]
    lines.append("\t".join(columns))
    for r in rows:
        cells = [str(r.get(c, "") or "").replace("\t", " ").replace("\n", "<br>") for c in columns]
        lines.append("\t".join(cells))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
