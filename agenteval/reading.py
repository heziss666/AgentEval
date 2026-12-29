"""Segment extracted source lines without executing spreadsheets or HTML."""

import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".local" / "reading"
EN = re.compile("[A-Za-z]{2,}")
CUT = re.compile(
    r"(\s*\|\s*|\t+|`[^`]+`|https?://\S+|(?<=[.!?])\s+(?=[A-Z])|[\u3400-\u9fff]+|[\w.+%-]+@[\w.-]+|(?:[\w.-]+/)*[\w.-]+\.(?:xlsx|docx|pdf|csv|txt|md|json|html|yaml|db)\b)",
    re.I,
)


def segments(line):
    for s in CUT.split(line):
        if not s:
            continue
        if CUT.fullmatch(s) or s.startswith("="):
            yield s, False
            continue
        while len(s) > 320:
            i = s.rfind(" ", 0, 320)
            i = i + 1 if i > 60 else 320
            yield s[:i], True
            s = s[i:]
        yield s, True


def fields(line):
    if line.startswith("{") and line.endswith("}"):
        try:
            data = json.loads(line)
            if data and all(re.fullmatch("[A-Z]+[0-9]+", k) for k in data):
                return data
        except ValueError:
            pass
    return {}


def units(line):
    for v in (fields(line) or {"": line}).values():
        if isinstance(v, str):
            for t, ok in segments(v):
                if (
                    ok
                    and EN.search(t)
                    and not re.fullmatch(r"[\W\d_]*[A-Z]{1,3}[\W\d_]*", t)
                ):
                    yield t.strip()


NUMBER = re.compile(r"(?<![a-zA-Z])[-+]?\d(?:[\d,]*\d)?(?:\.\d+)?%?")
PROTECT = re.compile(
    r"(\x60[^\x60]*\x60|https?://\S+|[\w./-]+\.(?:pdf|xlsx|csv|json|docx|txt|html|md|db)|[A-Za-z]{1,8}[-_]\w*\d+\b|[$]?[+-]?\d(?:[\d,]*\d)?(?:\.\d+)?%?|\b[A-Z]{2,}\b)"
)


def numbers(s):
    return [n.replace(",", "") for n in NUMBER.findall(s)]


def render_phrase(t, lookup):
    if not t.strip():
        return t
    plain = t.strip()
    if plain in lookup:
        return t.replace(plain, lookup[plain])
    plain = plain.strip("#* []():")
    if plain and plain in lookup:
        return t.replace(plain, lookup[plain])

    def one(p):
        core = p.strip()
        if not core or PROTECT.fullmatch(core) or re.search("[一-龥]", core):
            return p
        word = core.strip("#* []():,.;")
        return p.replace(word, lookup.get(word, word)) if word else p

    return "".join(one(p) for p in PROTECT.split(t))


def translate(line, lookup):
    if line.startswith('Sheet "'):
        return "工作表　" + render_phrase(line[7:-1], lookup)
    if line.strip() in lookup and not line.startswith(("{", "=")):
        return lookup[line.strip()]

    def trans(v):
        if isinstance(v, dict):
            return str(v.get("formula", v)) + (
                "　计算结果 " + str(v["cache"]) if "cache" in v else ""
            )
        if not isinstance(v, str):
            return str(v)
        return "".join(
            render_phrase(part, lookup) if ok else part for part, ok in segments(v)
        )

    obj = fields(line)
    if obj:
        return "　｜　".join(f"{k}　{trans(v)}" for k, v in obj.items())
    return trans(line)


@lru_cache(maxsize=2)
def glossary(stamp):
    result = {}
    p = CACHE / "zh.jsonl"
    if p.exists():
        for line in p.read_text("utf8").split("\n"):
            if line:
                try:
                    k, v = json.loads(line)
                    v = v.replace("▁", " ").replace("□", "").strip()
                    if (
                        numbers(k) == numbers(v)
                        and re.findall("[0-9]", k) == re.findall("[0-9]", v)
                        and not re.search("[一-龥]", k)
                        and not re.search(r"(.)\1{12}", v)
                        and len(v) <= max(35, 2 * len(k))
                    ):
                        result[k] = v
                except ValueError:
                    continue
    for row in (
        (Path(__file__).parent / "content" / "study_terms.txt").read_text("utf8").splitlines()
    ):
        k, v = row.split("|", 1)
        result[k] = v
    result.update(
        json.loads((Path(__file__).parent / "content" / "study_phrases.json").read_text("utf8"))
    )
    return result
