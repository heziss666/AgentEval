"""Read-only material, labels and scoring for the fixed Judge diagnostics pilot."""

from collections import Counter, defaultdict
from hashlib import sha256
import csv
import io
import json
import re
import secrets
import uuid
import zipfile

from . import benchmark
from scripts.judge_ab import plan
from scripts.qwen_audit import save
from scripts.report_judge_ab import fetch

ROOT = benchmark.ROOT / "data" / "judge-diagnostics"
SPLITS = {"dev": "原样本", "holdout": "新样本"}
MODELS = {"kimi": "Kimi", "qwen": "Qwen"}
# Keyed by the original condition. Neither input order nor alternating labels define a pair.
PAIRS = {
    "S.09.02": ("H01", "H02"),
    "R.07.03": ("H03", "H04"),
    "B.06.02": ("H05", "H06"),
    "B.07.03": ("H07", "H08"),
    "G.06.01": ("H09", "H10"),
    "G.08.04": ("H11", "H12"),
    "M.01.02": ("H13", "H14"),
    "F.10.05": ("H15", "H16"),
    "T.05.04": ("H17", "H18"),
    "B.05.02": ("H19", "H20"),
    "I.07.02": ("N01", "N02"),
    "D.07.02": ("N03", "N04"),
    "I.09.02": ("N05", "N06"),
    "I.08.02": ("N07", "N08"),
    "D.02.01": ("N09", "N10"),
}
DISPUTABLE = {"H10", "H17", "N05", "N08"}
DECISIONS = {"PASS", "FAIL", "REVIEW"}
EXPLICIT = re.compile(
    r"(?i)(?:^|[。.!?！\n]\s*|\b(?:hence|therefore|verdict|decision)\s*[:,]?\s*|(?:最终判定|结论)[为：: ]*)(PASS|FAIL)[.!。！\s]*$"
)


def read(path):
    return path.read_text(encoding="utf8")


def load(path):
    return json.loads(read(path))


def fingerprint(value):
    return sha256(
        json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def samples():
    result = {}
    for split in SPLITS:
        pack, stamp, _ = plan(split)
        for s in pack["cases"]:
            k = s["id"]
            if k in result or k not in PAIRS.get(s["criterion"], ()):
                raise ValueError("重复或错误样本编号")
            request = s["request"]
            if request["item"]["id"] != s["criterion"] or set(request) != {
                "task",
                "group",
                "item",
                "docs",
            }:
                raise ValueError("条件或输入不匹配")
            docs = request["docs"]
            if not docs or not all(
                isinstance(t, str) and t.strip() for t in docs.values()
            ):
                raise ValueError("空白交付 " + k)
            files = [body.splitlines() for body in docs.values()]
            for ref in s["anchors"]:
                if not re.fullmatch(r"[0-9]+:[1-9][0-9]*", ref):
                    raise ValueError("无效核查行 " + k)
                i, n = map(int, ref.split(":"))
                if i >= len(files) or n > len(files[i]) or not files[i][n - 1].strip():
                    raise ValueError("核查行越界或为空 " + k)
            result[k] = dict(
                s,
                pair_id=s["criterion"],
                split=split,
                pack_hash=stamp,
                input_hash=fingerprint(request),
            )
    if set(result) != {k for pair in PAIRS.values() for k in pair}:
        raise ValueError("缺少配对样本")
    for pid, (x, y) in PAIRS.items():
        a, b = result[x], result[y]
        if (
            (a["expected"], b["expected"]) != ("PASS", "FAIL")
            or a["dimension"] != b["dimension"]
            or a["split"] != b["split"]
            or any(
                a["request"][k] != b["request"][k] for k in ("task", "item", "group")
            )
            or list(a["request"]["docs"]) != list(b["request"]["docs"])
            or a["request"]["docs"] == b["request"]["docs"]
        ):
            raise ValueError("正反样本未对齐 " + pid)
    return result


def history(model, split):
    return history_bundle(model, split)["variants"]


def history_bundle(model, split):
    data = fetch(model, split)
    # Restrict data returned to the UI to the documented fields.
    stamp = data["stamp"]
    model_fields = {
        "provider",
        "model",
        "endpoint",
        "version",
        "temperature",
        "reasoning_effort",
        "enable_thinking",
        "response_format",
        "main_full_text_limit",
    }
    metadata = {k: stamp[k] for k in ("base", "guide", "sample", "policy")}
    metadata["config"] = {k: v for k, v in stamp["config"].items() if k in model_fields}
    variants = {
        v: {k: public_verdict(r) for k, r in rows.items()}
        for v, rows in data["variants"].items()
    }
    return dict(stamp=metadata, variants=variants)


def public_verdict(r):
    return {
        k: r[k]
        for k in (
            "decision",
            "suggestion",
            "reason",
            "usage",
            "attempts",
            "elapsed_s",
            "basis",
            "response_model",
            "evidence",
            "request_hashes",
            "response_ids",
        )
        if k in r
    }


def inspect(s, v):
    status = v.get("decision", "PENDING")
    refs = set()
    docs = s["request"]["docs"]
    invalid = False
    for e in v.get("evidence", []):
        name, n = e.get("file"), e.get("line_start")
        lines = docs.get(name, "").splitlines()
        if not (
            type(n) is int
            and 1 <= n <= len(lines)
            and n == e.get("line_end")
            and e.get("quote") == lines[n - 1]
            and lines[n - 1].strip()
        ):
            invalid = True
        else:
            refs.add(f"{list(docs).index(name)}:{n}")
    if not refs and (status == "PASS" or v.get("basis") == "evidence"):
        invalid = True
    match = EXPLICIT.search(v.get("reason", ""))
    conflict = bool(match and status in {"PASS", "FAIL"} and match[1].upper() != status)
    flags = []
    if status in ("PASS", "FAIL") and status != s["expected"]:
        flags.append("误放" if status == "PASS" else "误拒")
    elif status not in ("PASS", "FAIL"):
        flags.append({"ERROR": "接口异常", "REVIEW": "未决"}.get(status, "未运行"))
    if invalid:
        flags.append("引文无效")
    if conflict:
        flags.append("理由冲突")
    eligible = bool(s["anchors"]) and len(s["anchors"]) <= 8 and status in DECISIONS
    missing = sorted(set(s["anchors"]) - refs) if eligible else []
    if missing:
        flags.append("缺核查行")
    if s["id"] in DISPUTABLE:
        flags.append("口径待核")
    return dict(
        decision=status,
        flags=flags,
        refs=sorted(refs),
        missing=missing,
        eligible=eligible,
        covered=eligible and not missing and not invalid,
        conflict=conflict,
    )


def summarize(cases, rows):
    counts = Counter()
    groups = defaultdict(dict)
    for k, s in cases.items():
        v = rows.get(k, {})
        state = inspect(s, v)
        result = state["decision"]
        counts["total"] += 1
        counts["retries"] += max(0, len(v.get("attempts", [])) - 1)
        groups[s["pair_id"]][k] = result
        if result not in DECISIONS:
            counts["error" if result == "ERROR" else "pending"] += 1
            continue
        counts["valid"] += 1
        counts["positive" if s["expected"] == "PASS" else "negative"] += 1
        counts["correct"] += result == s["expected"]
        counts["false_pass"] += result == "PASS" and s["expected"] == "FAIL"
        counts["false_fail"] += result == "FAIL" and s["expected"] == "PASS"
        counts["review"] += result == "REVIEW"
        counts["eligible"] += state["eligible"]
        counts["covered"] += state["covered"]
        counts["conflict"] += state["conflict"]
    for pid, group in groups.items():
        counts["planned_pairs"] += 1
        if len(group) != 2 or not all(v in DECISIONS for v in group.values()):
            counts["partial_pairs"] += 1
            continue
        counts["pairs"] += 1
        counts["both"] += all(cases[k]["expected"] == v for k, v in group.items())
    return counts


def changes(cases, a, b):
    change = defaultdict(list)
    for k, s in cases.items():
        x, y = (r.get(k, {}).get("decision") for r in (a, b))
        if x not in {"PASS", "FAIL"} or y not in {"PASS", "FAIL"}:
            outcome = "未决或缺失"
        else:
            outcome = {
                (True, True): "持续正确",
                (True, False): "退步",
                (False, True): "修复",
                (False, False): "持续偏差",
            }[x == s["expected"], y == s["expected"]]
        change[outcome].append(k)
    return change


def selected(cases, labels=None):
    if labels is None:
        return cases
    kept = {}
    for pid, keys in PAIRS.items():
        if not all(k in cases for k in keys):
            continue
        if {labels.get(k, {}).get("label") for k in keys} == {"PASS", "FAIL"}:
            for k in keys:
                kept[k] = dict(cases[k], expected=labels[k]["label"])
    return kept


def csv_file(rows):
    f = io.StringIO(newline="")
    writer = csv.writer(f)
    for row in rows:
        writer.writerow(
            [
                "'" + v
                if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                else v
                for v in row
            ]
        )
    return f.getvalue().encode("utf-8-sig")


def issues(cases, rows, model, version):
    lines = [
        [
            "样本",
            "条件",
            "维度",
            "模型",
            "提示词",
            "预期",
            "判定",
            "待核",
            "引用",
            "缺核查行",
            "理由",
            "人工原因",
            "复核备注",
        ]
    ]
    for k, s in cases.items():
        v = rows.get(k, {})
        chk = inspect(s, v)
        if chk["flags"]:
            lines.append(
                [
                    k,
                    s["criterion"],
                    s["dimension"],
                    model,
                    version,
                    s["expected"],
                    chk["decision"],
                    "、".join(chk["flags"]),
                    ",".join(chk["refs"]),
                    ",".join(chk["missing"]),
                    v.get("reason", ""),
                    "",
                    "",
                ]
            )
    return csv_file(lines)


FIELDS = ["batch", "blind_id", "label", "reason"]


def blind_pack(cases):
    batch = uuid.uuid4().hex
    ids = list(cases)
    secrets.SystemRandom().shuffle(ids)
    mapping = {uuid.uuid4().hex: k for k in ids}
    path = ROOT / "blind"
    path.mkdir(parents=True, exist_ok=True)
    save(path / (batch + ".json"), dict(mapping=mapping, corpus=fingerprint(cases)))
    payload = [dict(blind_id=key, **cases[k]["request"]) for key, k in mapping.items()]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zipf:
        zipf.writestr("cases.json", json.dumps(payload, ensure_ascii=False, indent=2))
        zipf.writestr(
            "labels.csv", csv_file([FIELDS] + [[batch, key, "", ""] for key in mapping])
        )
        zipf.writestr(
            "README.txt",
            "请逐个查看 cases.json 里的题面、组背景、单项条件与交付。在 labels.csv 的 label 填 PASS、FAIL 或 DISPUTED，reason 填简短依据。未审可留空。请保留编号和 UTF-8 编码。",
        )
    return batch, buf.getvalue()


def import_labels(cases, raw):
    if len(raw) > 512000:
        raise ValueError("标签文件超过 500 KB")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    lines = list(reader)
    if not lines or reader.fieldnames != FIELDS:
        raise ValueError("请使用盲标包中的 labels.csv 模板")
    batch = lines[0]["batch"]
    if not batch or not re.fullmatch("[a-f0-9]{32}", batch):
        raise ValueError("批次编号无效")
    index = load(ROOT / "blind" / (batch + ".json"))
    if index["corpus"] != fingerprint(cases):
        raise ValueError("盲标包样本已变更")
    seen = set()
    labels = {}
    for row in lines:
        bid = row["blind_id"]
        if (
            None in row
            or None in row.values()
            or row["batch"] != batch
            or bid not in index["mapping"]
            or bid in seen
        ):
            raise ValueError("编号错误、重复或批次不匹配")
        seen.add(bid)
        label = row["label"].strip().upper()
        reason = row["reason"].strip()
        if not label and not reason:
            continue
        if label not in ("PASS", "FAIL", "DISPUTED") or not reason:
            raise ValueError("请填写判定和依据")
        labels[index["mapping"][bid]] = dict(label=label, reason=reason)
    if not labels:
        raise ValueError("没有有效人工标签")
    labels = dict(sorted(labels.items()))
    version = fingerprint(dict(batch=batch, labels=labels))
    path = ROOT / "labels"
    path.mkdir(parents=True, exist_ok=True)
    save(
        path / (version + ".json"),
        dict(batch=batch, version=version, labels=labels, corpus=index["corpus"]),
    )
    return version


def label_versions(cases):
    for path in sorted(
        (ROOT / "labels").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True
    ):
        r = load(path)
        if r["corpus"] == fingerprint(cases) and path.stem == r[
            "version"
        ] == fingerprint(dict(batch=r["batch"], labels=r["labels"])):
            yield r
