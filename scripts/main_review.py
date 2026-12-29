"""Offline blind review of the original Main 05/06 submissions."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import re
import sqlite3

from agenteval import benchmark, scoring
from scripts.main_review_cards import CARDS

MODELS = ("kimi", "deepseek", "qwen")
NAME = {"kimi": "Kimi", "deepseek": "DeepSeek", "qwen": "Qwen"}
ORDER = "CHPALNEW"


def load(path):
    return json.loads(path.read_text("utf-8-sig"))


def packed(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def blinded(text):
    text = re.sub(
        r"(?i)[a-z]:[/\\]users[/\\][^\n)]*?[/\\]workspace[/\\]", "[交付目录]/", text
    )
    if re.search(r"(?i)\b(codex|dsh|deepseek|qwen|kimi)\b|[a-z]:[/\\]users[/\\]", text):
        raise ValueError("材料中仍有身份或本地路径，请先复核")
    return text


def add_context(items, materials, mapping):
    """Attach reader aids only after hashing the frozen review and its original labels."""
    cards = load(Path(__file__).with_name("main_review_context.json"))
    if set(cards) != set(mapping):
        raise ValueError("需要全部 24 项中文对照")
    blinded(packed(cards))
    for item in items:
        uid = item["uid"]
        card = cards[uid]
        if card["id"] != mapping[uid][1] or not card["rows"]:
            raise ValueError(f"{uid} 的对照与评分项不一致")
        material = materials[item["material"]]
        locations = {f: set(ns) for f, ns in item["excerpts"]}
        for ref, zh in card.get("extra", {}).items():
            f, n = map(int, ref.split("."))
            if f < 0 or f >= len(material["files"]) or n <= 0 or not zh.strip():
                raise ValueError(f"{uid} 的补充交付位置无效")
            lines = material["files"][f]["lines"]
            if n > len(lines) or not lines[n - 1].strip():
                raise ValueError(f"{uid} 的补充交付行不存在")
            if material["translations"].setdefault(ref, zh) != zh:
                raise ValueError(f"{uid} 的补充译文冲突")
            locations.setdefault(f, set()).add(n)
        valid = {f"{f}.{n}" for f, ns in locations.items() for n in ns}
        for ref, *cells in card["rows"]:
            if ref not in valid or len(cells) != len(card["columns"]):
                raise ValueError(f"{uid} 的对照行无法定位到译文")
        item["excerpts"] = [(f, sorted(nums)) for f, nums in locations.items()]
        for key in ("title", "question", "context", "focus", "columns", "rows"):
            item[key] = card[key]
    for material in materials:
        for file in material["files"]:
            if file["name"].lower().endswith(".xlsx"):
                file["sheets"] = {
                    i: json.loads(text[6:])
                    for i, text in enumerate(file["lines"], 1)
                    if text.startswith('Sheet "')
                }


def prepare(source, root):
    # Fixed records only. Never call a provider or open the live database for writing.
    all_models = {}
    for judge in MODELS:
        rows = [
            r for r in load(source / (judge + ".json")) if r["state"] == "succeeded"
        ]
        records = {r["task"] + r["agent"][0]: r for r in rows}
        if len(records) != 13 or len(rows) != len(records):
            raise ValueError("需要 Main 05/06 的 13 份已完成交付")
        all_models[judge] = records
    submissions = {}
    tasks = {}
    tuples = {}
    corpus = {}
    with sqlite3.connect(
        (root / "eval.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        for code, r in sorted(all_models["kimi"].items()):
            rid = r["id"]
            task = json.loads(
                db.execute(
                    "SELECT snapshot FROM run WHERE id=? AND exp=?",
                    (rid, r["experiment"]),
                ).fetchone()[0]
            )
            m = load(root / "three-judges" / r["experiment"] / rid / "manifest.json")
            if (
                m.get("triple_protocol")
                or benchmark.digest(task) != m["task"]
                or benchmark.digest(m["docs"]) != m["digest"]
            ):
                raise ValueError("需要原批次冻结的题面和交付")
            for model in MODELS:
                entry = all_models[model][code]
                if (
                    entry["document_hash"] != m["digest"]
                    or entry["id"] != rid
                    or entry["question"] != task["prompt"]
                    or entry["criteria"] != scoring.criteria(task)
                    or set(entry["rows"]) != set(entry["criteria"])
                    or entry["config"].get("triple_protocol")
                ):
                    raise ValueError("三方记录、条件或交付不一致")
            corpus[code] = [rid, m["digest"], m["task"]]
            submissions[code] = [
                dict(name=blinded(Path(n).name), lines=blinded(body).splitlines())
                for n, body in m["docs"].items()
            ]
            tasks[code] = task
            for k in r["criteria"]:
                tuples[code, k] = [
                    all_models[model][code]["rows"][k]["decision"] for model in MODELS
                ]
    if len(tuples) != 425:
        raise ValueError("条件总数错误")
    items, materials, mapping, aliases = [], [], {}, {}
    cards = list(CARDS)
    random.Random(12260506).shuffle(cards)
    if len({row[0] for row in cards}) != 24:
        raise ValueError("重复样本")
    for i, (s, title, question, guide, locations) in enumerate(cards, 1):
        code, key = s[:2], f"{s[0]}.{s[2:4]}.{s[4:]}"
        task = tasks[code]
        if code not in aliases:
            aliases[code] = len(materials)
            materials.append(
                dict(
                    task=task["title"],
                    prompt=blinded(task["prompt"]),
                    files=submissions[code],
                )
            )
        group = next(
            g for g in task["groups"] if any(k["id"] == key for k in g["items"])
        )
        uid = f"R{i:02}"
        mapping[uid] = (code, key)
        for f, locations_in_file in locations.items():
            for n in locations_in_file:
                if n < 1 or not submissions[code][f]["lines"][n - 1].strip():
                    raise ValueError(f"无效证据位置 {uid}")
        items.append(
            dict(
                uid=uid,
                material=aliases[code],
                title=title,
                question=question,
                guide=guide,
                original=scoring.criteria(task)[key]["text"],
                group=group["question"],
                excerpts=list(locations.items()),
            )
        )
    identity = packed([corpus, mapping, items, materials])
    batch = hashlib.sha256(identity.encode()).hexdigest()[:24]
    # Translation is a display layer. Keep existing answer keys and local progress.
    translations = load(Path(__file__).with_name("main_review_zh.json"))
    if translations["batch"] != batch:
        raise ValueError("译文与冻结交付版本不匹配")
    for code, pos in aliases.items():
        zh = translations["texts"][code]
        material = materials[pos]
        required = {
            f"0.{i}"
            for i, line in enumerate(material["files"][0]["lines"], 1)
            if line.strip() and not re.fullmatch(r"[| :\-]+", line)
        }
        required.update(
            f"{f}.{n}"
            for item in items
            if item["material"] == pos
            for f, nums in item["excerpts"]
            for n in nums
        )
        if set(zh) != required or not all(blinded(v).strip() for v in zh.values()):
            raise ValueError(f"交付译文行号不匹配 {code} {set(zh) ^ required}")
        material["translations"] = zh
    add_context(items, materials, mapping)
    return (
        dict(batch=batch, items=items, materials=materials),
        mapping,
        all_models,
        tuples,
    )


def render(payload):
    template = (Path(__file__).parent / "templates" / "main_review.html").read_text(encoding="utf-8")
    data = json.dumps(payload, ensure_ascii=False).replace("<", r"\u003c")
    return template.replace("__DATA__", data)


def validate_labels(answers, payload):
    if answers.get("batch") != payload["batch"] or not isinstance(
        answers.get("answers"), dict
    ):
        raise ValueError("盲评批次不匹配")
    out = {}
    for uid, entry in answers["answers"].items():
        if uid not in {r["uid"] for r in payload["items"]} or not isinstance(
            entry, dict
        ):
            raise ValueError("无效条目")
        if (
            entry.get("label") not in ("PASS", "FAIL", "DISPUTED", "")
            or not isinstance(entry.get("note"), str)
            or len(entry["note"]) > 3000
        ):
            raise ValueError("无效标签或备注")
        if entry["label"]:
            out[uid] = entry["label"]
    return out


def compare(labels, mapping, tuples):
    out = {}
    for j, model in enumerate(MODELS):
        c = Counter()
        for uid, y in labels.items():
            pred = tuples[mapping[uid]][j]
            if y == "DISPUTED":
                c["disputed"] += 1
            elif pred not in ("PASS", "FAIL"):
                c["unresolved"] += 1
            elif pred == y:
                c["agree"] += 1
            else:
                c["false_pass" if pred == "PASS" else "false_fail"] += 1
        n = c["agree"] + c["false_pass"] + c["false_fail"]
        out[model] = {
            k: c[k]
            for k in ("agree", "false_pass", "false_fail", "unresolved", "disputed")
        }
        out[model].update(
            comparable=n, agreement=round(c["agree"] / n, 4) if n else None
        )
    return out


def supplemental_comparison(labels, mapping, tuples, rows):
    updated = {key: list(values) for key, values in tuples.items()}
    idx = MODELS.index("qwen")
    for code, key in mapping.values():
        if updated[code, key][idx] == "ERROR":
            updated[code, key][idx] = rows[key]["decision"]
    return compare(labels, mapping, updated)["qwen"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("--root", type=Path, default=Path("data/local"))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--answers", type=Path)
    ap.add_argument(
        "--with-qwen-supplement",
        action="store_true",
        help="在标注对照中另列补评后的 Qwen 结果",
    )
    args = ap.parse_args()
    if args.with_qwen_supplement and not args.answers:
        ap.error("请先完成盲评并使用 --answers 指定标注文件")
    data, mapping, all_models, tuples = prepare(args.source, args.root)
    args.out.mkdir(exist_ok=True, parents=True)
    if not args.answers:
        target = args.out / "01-人工盲评.html"
        target.write_text(render(data), encoding="utf-8")
        print(target, data["batch"], len(data["items"]))
        return
    answers = load(args.answers)
    labels = validate_labels(answers, data)
    comparisons = compare(labels, mapping, tuples)
    result = dict(batch=data["batch"], labeled=len(labels), models=comparisons, rows=[])
    for uid, y in labels.items():
        code, key = mapping[uid]
        result["rows"].append(
            dict(
                uid=uid,
                task=code[0],
                agent=all_models["kimi"][code]["agent"],
                criterion=key,
                human=y,
                note=answers["answers"][uid]["note"],
                judges={
                    model: all_models[model][code]["rows"][key] for model in MODELS
                },
            )
        )
    if args.with_qwen_supplement:
        from scripts.qwen_supplement import evaluate
        from agenteval.store import home

        if args.root.resolve() != home():
            raise ValueError("需使用补评归档对应的本地目录")
        _, jobs, batch = evaluate(args.source)
        rows = batch["rows"]
        if set(jobs) != set(rows):
            raise ValueError("尚未完成 13 项补评")
        result["qwen_combined"] = supplemental_comparison(labels, mapping, tuples, rows)
        result["supplement_protocol"] = batch["config"]["triple_protocol"]
        for row in result["rows"]:
            if row["judges"]["qwen"]["decision"] == "ERROR":
                row["qwen_supplement"] = rows[row["criterion"]]
    dest = args.out / (
        "人工复核对照-"
        + ("含独立补评-" if args.with_qwen_supplement else "")
        + hashlib.sha256(packed(answers).encode()).hexdigest()[:12]
        + ".json"
    )
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(dest, comparisons)


if __name__ == "__main__":
    main()
