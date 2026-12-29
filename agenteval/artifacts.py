"""Bounded, non-executable text ingestion. No contents from input files, scripts or raw logs."""

import hashlib
import json
import os
import stat
from pathlib import Path, PureWindowsPath
import uuid

LIMIT = 2 * 1024**2
SUFFIXES = {".csv", ".md", ".txt", ".tsv", ".markdown", ".json"}


def safe_name(name):
    w = PureWindowsPath(name)
    reserved = (
        os.path.isreserved(name) if hasattr(os.path, "isreserved") else w.is_reserved()
    )
    if (
        not name
        or len(name) > 180
        or w.name != name
        or reserved
        or name.endswith((" ", "."))
        or any(c in name for c in ("/", "\\", ":", "\0"))
    ):
        raise ValueError("文件名不安全")
    return name


def regular(path, limit):
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_size > limit
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("文件链接、非常规文件或文件过大")
    return info


def read_bytes(root, name, limit=LIMIT):
    path = root / safe_name(name)
    info = regular(path, limit)
    with path.open("rb") as handle:
        if not os.path.samestat(info, os.fstat(handle.fileno())):
            raise ValueError("文件在收件时发生变化")
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("文件超限")
    return raw


def read_file(root, name, limit=LIMIT):
    raw = read_bytes(root, name, limit)
    if b"\0" in raw:
        raise ValueError("文件超限或非文本")
    return raw.decode("utf-8-sig")


def collect(cwd, task, final):
    docs = {"final.txt": final}
    warnings = []

    def blocked(p):
        return (
            p.is_symlink()
            or getattr(p, "is_junction", lambda: False)()
            or bool(
                getattr(p.lstat(), "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT
            )
        )

    if blocked(cwd):
        raise ValueError("工作区不安全")
    seen = 0
    for root, dirs, files in os.walk(cwd, followlinks=False):
        d = Path(root)
        if blocked(d):
            dirs.clear()
            warnings.append("unreadable path")
            continue
        dirs[:] = [p for p in dirs if not p.startswith(".") and not blocked(d / p)]
        for name in files:
            seen += 1
            if seen > 250 or len(docs) > 24:
                return docs, warnings + ["文件数超限"]
            rel = (d / name).relative_to(cwd).as_posix()
            if (
                rel == "TASK.md"
                or rel in task["files"]
                or rel in task.get("mirrors", {})
                or name.startswith(".")
            ):
                continue
            if Path(name).suffix.lower() in {
                ".py",
                ".sh",
                ".ps1",
                ".js",
                ".log",
                ".jsonl",
                ".pyc",
            }:
                continue
            if Path(name).suffix.lower() not in SUFFIXES:
                warnings.append(rel)
                continue
            try:
                # The CLI's last response already occupies final.txt in the archive.
                docs["./final.txt" if rel == "final.txt" else rel] = read_file(d, name)
            except (OSError, ValueError):
                warnings.append(rel)
    return docs, warnings


def freeze(base, rid, docs):
    base.mkdir(parents=True, exist_ok=True)
    dest = base / rid
    temp = base / ("." + uuid.uuid4().hex)
    temp.mkdir()
    if len(docs) > 30:
        raise ValueError("文件过多")
    records = []
    for i, (name, text) in enumerate(docs.items()):
        if not isinstance(text, str) or len(text.encode()) > LIMIT or "\0" in text:
            raise ValueError("文件过大或不是文本")
        blob = text.encode("utf-8")
        file = f"{i:03}.txt"
        (temp / file).write_bytes(blob)
        records.append(
            {
                "name": name,
                "file": file,
                "size": len(blob),
                "sha": hashlib.sha256(blob).hexdigest(),
            }
        )
    meta = json.dumps(records, ensure_ascii=False).encode()
    (temp / "manifest.json").write_bytes(meta)
    temp.rename(dest)
    return hashlib.sha256(meta).hexdigest()


def thaw(path, checksum):
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError("归档目录异常")
    meta = read_file(path, "manifest.json")
    if hashlib.sha256(meta.encode()).hexdigest() != checksum:
        raise ValueError("归档元数据不一致")
    docs = {}
    for rec in json.loads(meta):
        text = read_file(path, rec["file"])
        if hashlib.sha256(text.encode()).hexdigest() != rec["sha"]:
            raise ValueError("交付文件已被修改")
        docs[rec["name"]] = text
    return docs
