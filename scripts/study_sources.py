"""Local attachment extraction and vocabulary for the task reader. No scoring."""

import csv
import io
import json
import sqlite3
import sys
import re
from pathlib import Path
from hashlib import sha256
from agenteval import benchmark as b, triple
from agenteval.reading import CACHE, ROOT


def preview(name, raw):
    ext = Path(name).suffix
    if ext == ".pdf":
        import pymupdf

        with pymupdf.open(stream=raw, filetype="pdf") as doc:
            return (
                "\n".join(f"【第 {p.number+1} 页】\n" + p.get_text() for p in doc),
                "PDF 仅提取文字，图像和版面请核对原件。",
            )
    if ext == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(io.BytesIO(raw), read_only=True, keep_links=False)
        out = []
        for ws in book:
            out.append("【工作表】" + ws.title)
            for row in ws:
                cells = {c.coordinate: c.value for c in row if c.value is not None}
                if cells:
                    out.append(json.dumps(cells, ensure_ascii=False, default=str))
        book.close()
        return "\n".join(out), "按工作表和单元格列出非空值。公式未重新计算。"
    if ext == ".docx":
        from zipfile import ZipFile
        from xml.etree import ElementTree as ET

        x = ET.fromstring(ZipFile(io.BytesIO(raw)).read("word/document.xml"))
        return (
            "\n".join(
                "".join(t.text or "" for t in p.iterfind(".//{*}t"))
                for p in x.iterfind(".//{*}p")
            ),
            "仅正文与表格文字，排版请核对原件。",
        )
    if ext == ".db":
        con = sqlite3.connect(":memory:")
        con.deserialize(raw)
        lines = []
        for (t,) in con.execute(
            "select name from sqlite_master where type='table' and name not like 'sqlite_%'"
        ):
            cur = con.execute('select * from "' + t.replace('"', '""') + '"')
            lines.append("【数据表】" + t)
            lines.append(" | ".join(c[0] for c in cur.description))
            lines.extend(
                " | ".join(str(v) if v is not None else "—" for v in row) for row in cur
            )
        con.close()
        return "\n".join(lines), "只读数据库快照，按数据表排列。"
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    return text, ""


def main():
    sys.path.insert(0, str(ROOT / ".local/mt"))
    CACHE.mkdir(parents=True, exist_ok=True)
    seen = set()
    with (CACHE / "additional.txt").open("w", encoding="utf8") as fp:

        def add(text):
            for s in text.splitlines():
                if len(s) < 1300 and s not in seen and re.search("[a-zA-Z]{3}", s):
                    seen.add(s)
                    print(s, file=fp)

        for k, t in b.catalog().items():
            t = b.with_references(t)
            for name, sha in {
                **t["hashes"],
                **{n: v["sha256"] for n, v in t.get("mirrors", {}).items()},
            }.items():
                raw = (
                    b.material(name)
                    if name in t["files"]
                    else b.mirror(name, t["mirrors"][name])
                )
                assert sha256(raw).hexdigest() == sha
                text, note = preview(name, raw)
                (CACHE / (sha + ".json")).write_text(
                    json.dumps([text, note], ensure_ascii=False), "utf8"
                )
                if name.endswith(".csv"):
                    for r in csv.reader(
                        io.StringIO(text),
                        delimiter=";" if name == "student-por.csv" else ",",
                    ):
                        for v in r:
                            if re.search("[a-zA-Z]{3}", v):
                                add(v)
                elif len(text) < 2000000:
                    add(text)
                else:
                    add(text.splitlines()[0])
            print(k, len(seen), flush=True)
        path = ROOT / "data/local/eval.sqlite3"
        if not path.is_file():
            return
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        for (row,) in db.execute("select payload from supplement"):
            for a in json.loads(row).values():
                add(a.get("text", ""))
        for p in (ROOT / "data/judge-diagnostics").glob("main-five*/**/round*/*.json"):
            add(triple.read(p)["value"]["reason"])
        for p in (ROOT / "data/judge-diagnostics/full-v1").glob("*.json"):
            for v in triple.read(p).get("rows", {}).values():
                add(v.get("reason", ""))
        for (v,) in db.execute("select body from decision"):
            a = json.loads(v)
            if not re.search("[一-龥]", a.get("reason", "")):
                add(a.get("reason", ""))
        for p in (ROOT / "data/local/archive").glob("*/*.txt"):
            add(p.read_text("utf8"))
        db.close()


if __name__ == "__main__":
    main()
