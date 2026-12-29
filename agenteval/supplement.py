"""Explicit, one-time recovery for inspected text attachments in a live workspace."""

import argparse
import hashlib
from html.parser import HTMLParser
import io
import json
import os
import stat
from pathlib import Path
import time

from . import artifacts, benchmark, judge, worker
from .store import Store, js


def read_attachment(root, name):
    *parents, filename = [artifacts.safe_name(part) for part in name.split("/")]
    folder = root
    for part in parents:
        folder = folder / part
        info = folder.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or folder.resolve() != folder
        ):
            raise ValueError("附件目录异常")
    return artifacts.read_bytes(folder, filename)


class StaticText(HTMLParser):
    """Text from inspected static reports only. Never open links or run markup."""

    blocks = set(
        "article section header footer p h1 h2 h3 h4 h5 h6 tr li div table aside main br pre dl dt dd nav".split()
    )
    allowed = blocks | set(
        "html head meta title style body a span strong b em i u sub sup small thead tbody tfoot td th caption ul ol hr address time abbr code".split()
    )

    def __init__(self):
        super().__init__()
        self.skip = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag not in self.allowed or any(
            key.startswith("on") or key == "hidden" for key, _ in attrs
        ):
            raise ValueError("需要人工核对非静态或隐藏内容")
        if tag in {"style", "title"}:
            self.skip = tag
        elif tag in self.blocks:
            self.parts.append("\n")
        elif tag == "small":
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag == self.skip:
            self.skip = None
        elif tag in self.blocks:
            self.parts.append("\n")
        elif tag in {"td", "th"}:
            self.parts.append(" | ")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data.replace("\n", " ").replace("\r", " "))

    def text(self):
        if self.skip:
            raise ValueError("HTML 不完整")
        lines = (
            " ".join(line.removesuffix(" | ").split())
            for line in "".join(self.parts).splitlines()
        )
        return "\n".join(line for line in lines if line)


def extract(name, raw):
    if Path(name).suffix.lower() == ".xlsx":
        from .xlsx import inspect

        return inspect(raw).plain()
    if Path(name).suffix.lower() == ".html" and b"\0" not in raw:
        doc = StaticText()
        doc.feed(raw.decode("utf-8-sig"))
        doc.close()
        return doc.text()
    if Path(name).suffix.lower() != ".pdf" or not raw.startswith(b"%PDF-"):
        raise ValueError("只接收已检查的静态 XLSX、文本 PDF 或静态 HTML")
    from pypdf import PdfReader

    doc = PdfReader(io.BytesIO(raw), strict=True)
    if doc.is_encrypted or not 1 <= len(doc.pages) <= 30:
        raise ValueError("加密或页数超限")
    pages = []
    for n, page in enumerate(doc.pages, 1):
        text = page.extract_text(extraction_mode="layout").strip()
        if not text or "\ufffd" in text or "\0" in text:
            raise ValueError("无法完整提取页面")
        pages.append(f"[Page {n}]\n{text}")
    return "\n\n".join(pages)


def reserve(db, rid, engine, exclude=()):
    r = db.run(rid)
    files = json.loads(r["warnings"])
    exclude = set(exclude)
    if not exclude.issubset(files) or any(
        not name.startswith("build/")
        or Path(name).suffix.lower() not in (".html", ".png", ".pdf")
        for name in exclude
    ):
        raise ValueError("仅可显式排除已核实的 build 渲染临时文件")
    if (
        r["mode"] != "live"
        or r["state"] != "succeeded"
        or not 1 <= len(files) - len(exclude) <= 12
        or len(files) > 60
        or db.receipt(rid)
        or engine not in ("auto", "local")
        or (engine == "auto" and not judge.config()["ready"])
    ):
        raise ValueError("该次运行不适合补收")
    base = db.docs(rid)
    cwd = db.workspace(rid)
    if cwd.resolve() != cwd:
        raise ValueError("工作目录异常")
    data = {}
    for name in sorted(files):
        if name in base or name in data or name in db.task(rid)["files"]:
            raise ValueError("文件冲突")
        raw = read_attachment(cwd, name)
        if name in exclude:
            data[name] = dict(
                sha256=hashlib.sha256(raw).hexdigest(), method="excluded-build"
            )
            continue
        text = extract(name, raw)
        if not text.strip() or len(text) > 64000:
            raise ValueError("正文不可用")
        if name.lower().endswith(".xlsx"):
            from .xlsx import VERSION as method
        else:
            method = (
                "static-html-v1"
                if name.lower().endswith(".html")
                else "pypdf-layout-v1"
            )
        data[name] = dict(
            sha256=hashlib.sha256(raw).hexdigest(),
            text=text,
            method=method,
        )
    if sum(len(v) for v in base.values()) + sum(
        len(x.get("text", "")) for x in data.values()
    ) > judge.text_limit(db.task(rid), judge.config() if engine == "auto" else {}):
        raise ValueError("材料超出 Judge 上限")
    with db.tx(True) as conn:
        last = conn.execute(
            "select * from assessment where run=? order by rowid desc limit 1", (rid,)
        ).fetchone()
        if (
            not last
            or last["state"] != "finished"
            or conn.execute("select 1 from supplement where run=?", (rid,)).fetchone()
        ):
            raise ValueError("原版本未完成或已有补收记录")
        sid = db._queue(conn, r, engine)
        conn.execute(
            "insert into supplement values(?,?,?,?)",
            (rid, sid, js(data), benchmark.digest([rid, sid, data])),
        )
        conn.execute(
            "update assessment set state='scoring',started=?,owner=? where id=?",
            (time.time(), os.getpid(), sid),
        )
    return db.one("select * from assessment where id=?", sid)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="经检查后补收本次交付的附件，原始评分保留")
    p.add_argument("run")
    p.add_argument(
        "--exclude-build",
        action="append",
        default=[],
        help="逐个指定已核实的 build/ 下的临时 HTML、PDF 或 PNG 文件，保留摘要",
    )
    p.add_argument("--auto", action="store_true", help="向配置的 Judge 提交并自动评分")
    args = p.parse_args()
    db = Store()
    a = reserve(db, args.run, "auto" if args.auto else "local", args.exclude_build)
    worker.grade(db, a)
    s = db.sheet(args.run, a["id"])
    print(s["id"], s["state"], s["summary"]["done"], s["summary"]["score"])
    if s["state"] != "finished":
        raise SystemExit(s["error"])
