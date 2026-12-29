"""Build private line translations with a local Argos English-to-Chinese model. Offline."""

import json
import re
import sys
import time
from agenteval import benchmark
from agenteval.reading import CACHE, ROOT, units, glossary, PROTECT


def corpus():
    data = ROOT / "data"
    for task in benchmark.catalog().values():
        for group in task["groups"]:
            yield group["question"]
            for it in group["items"]:
                yield it["text"]
    for path in sorted((data / "local" / "archive").glob("*/*txt")):
        if path.name == "000.txt":
            yield path.read_text("utf8")
    for path in (
        list((data / "local" / "three-judges").glob("*/*/*.json"))
        + list((data / "judge-diagnostics").glob("main-five-v*/**/cases.json"))
        + list((data / "judge-diagnostics").glob("full-v1/cases.json"))
    ):
        d = json.loads(path.read_text("utf8"))
        for v in d.get("rows", {}).values():
            yield v.get("reason", "")
            for e in v.get("evidence", []):
                yield e["quote"]
        for doc in d.get("docs", {}).values():
            yield doc
        if path.name == "cases.json":
            for v in d.values():
                yield from v["request"]["docs"].values()
    for p in (data / "local" / "archive").glob("*/*.txt"):
        yield p.read_text("utf8")
    for p in CACHE.glob("*.txt"):
        yield p.read_text("utf8")


def process():
    import ctranslate2 as ct
    import sentencepiece as sp

    model = ROOT / ".local/mt/translate-en_zh-1_9"
    tokenizer = sp.SentencePieceProcessor(model_file=str(model / "sentencepiece.model"))
    tr = ct.Translator(
        str(model / "model"),
        device="cpu",
        compute_type="int8",
        intra_threads=5,
        inter_threads=3,
    )
    CACHE.mkdir(exist_ok=True)
    done = glossary(0)
    start = time.monotonic()

    def wanted(s):
        return (
            s not in done
            and len(re.findall("[a-zA-Z]", s)) >= 3
            and not re.fullmatch(r"[A-Z]{1,4}[-0-9.]+", s)
        )

    if "--phrases" in sys.argv:

        def phrases():
            for line in (CACHE / "zh.jsonl").read_text("utf8").split("\n"):
                if not line:
                    continue
                k, _ = json.loads(line)
                if k not in done:
                    for piece in PROTECT.split(k):
                        if not PROTECT.fullmatch(piece):
                            yield piece.strip("#* []():,.;")
            for p in (ROOT / "data/local/three-judges").glob("*/*/manifest.json"):
                for name, t in json.loads(p.read_text("utf8"))["docs"].items():
                    if name.endswith(".csv"):
                        import csv

                        for row in csv.reader(t.splitlines()):
                            yield from row
            for filename in ["nine", "small", "natural", "main48"]:
                for reason in re.findall(
                    r'"reason":\s*"((?:[^"\\]|\\.)*)"',
                    (CACHE / (filename + ".json")).read_text("utf8"),
                ):
                    if not re.search("[一-龥]", reason):
                        yield from units(json.loads('"' + reason + '"'))

        texts = list(
            dict.fromkeys(
                s
                for s in phrases()
                if wanted(s) and not re.search("[一-龥]", s) and len(s) < 320
            )
        )
    else:
        texts = list(
            dict.fromkeys(
                s
                for doc in corpus()
                for line in doc.splitlines()
                for s in units(line)
                if wanted(s)
            )
        )
    print(len(texts), sum(map(len, texts)), flush=True)
    with (CACHE / "zh.jsonl").open("a", encoding="utf8") as out:
        for i in range(0, len(texts), 768):
            group = texts[i : i + 768]
            tokens = tokenizer.encode(group, out_type=str)
            results = tr.translate_batch(
                tokens,
                beam_size=1,
                max_batch_size=48,
                max_decoding_length=190,
                repetition_penalty=1.05,
            )
            for s, res in zip(group, results):
                zh = tokenizer.decode(res.hypotheses[0]).strip()
                if zh and re.search("[一-龥]", zh):
                    out.write(json.dumps([s, zh], ensure_ascii=False) + "\n")
            out.flush()
            print(i, len(group), round(time.monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / ".local/mt"))
    process()
