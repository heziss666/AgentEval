"""Offline audit and independent review for full-submission pairs."""

import re
import json
from . import diagnostics as d, full_pairs as f
from scripts.report_judge_ab import messages
from scripts.judge_ab import digest


def verify(cases, model):
    return verify_record(cases, model, f.ROOT / (model + ".json"), f.HASH)


def deepseek_fragments():
    from scripts.judge_deepseek import LEGACY, PATHS

    return verify_record(d.samples(), "deepseek", PATHS["fragments"], LEGACY)


def verify_record(cases, model, path, corpus):
    f.require(d.fingerprint(cases) == corpus, "样本版本不符")
    record = d.load(path)
    stamp = record["stamp"]
    f.require(
        (stamp["corpus"], stamp["model"], stamp["version"]) == (corpus, model, "A"),
        "判定版本不符",
    )
    rows = record["rows"]
    f.require(set(rows) <= set(cases), "样本不属于本批次")
    for k, v in rows.items():
        s = cases[k]
        p = s["request"]
        system, user = messages(s)
        payload = json.loads(user)
        f.require(
            set(payload)
            == {"question", "group", "criterion", "criterion_id", "submissions"}
            and payload["submissions"]
            == {
                f"file-{i}": "\n".join(
                    f"{i}:{j}|{line}" for j, line in enumerate(t.splitlines(), 1)
                )
                for i, t in enumerate(p["docs"].values())
            },
            k + " 正文不完整",
        )
        f.require(
            v["input_hash"] == s["input_hash"] == d.fingerprint(p), k + " 输入版本不符"
        )
        if model == "deepseek":
            from . import deepseek_judge as ds

            cfg = stamp["config"]
            f.require(
                cfg["provider"] == "deepseek"
                and cfg["endpoint"] == ds.URL
                and cfg["model"] == ds.MODEL
                and cfg["thinking"] == {"type": "enabled"}
                and cfg["reasoning_effort"] == "high"
                and cfg["version"] == ds.VERSION,
                "DeepSeek 配置不符",
            )
            if v["decision"] in d.DECISIONS:
                f.require(v.get("response_model") == cfg["model"], k + " 返回模型不符")
        hashes = v["request_hashes"]
        f.require(
            hashes
            and hashes[0] == dict(system=digest(system), user=digest(user))
            and all(a["user"] == digest(user) for a in hashes),
            k + " 请求摘要不符",
        )
        f.require("引文无效" not in d.inspect(s, v)["flags"], k + " 证据行不一致")
    return record


def labels_for(data, cases):
    f.require(
        type(data) is dict
        and set(data) == {"batch", "answers"}
        and isinstance(data["batch"], str)
        and re.fullmatch("[0-9a-f]{32}", data["batch"]),
        "盲评批次无效",
    )
    path = f.ROOT / "blind" / (data["batch"] + ".json")
    f.require(path.exists(), "找不到对应的盲评批次")
    info = d.load(path)
    mapping = info["mapping"]
    f.require(
        info["corpus"] == f.HASH
        and set(mapping.values()) == set(cases)
        and len(mapping) == len(cases),
        "材料版本不符",
    )
    answers = data["answers"]
    f.require(
        type(answers) is dict and set(answers) == set(mapping),
        "请导入已完成的整批评审结果",
    )
    labels = {}
    for uid, k in mapping.items():
        a = answers[uid]
        f.require(
            type(a) is dict
            and set(a) == {"label", "note"}
            and a["label"] in ("PASS", "FAIL", "DISPUTED")
            and isinstance(a["note"], str)
            and len(a["note"]) <= 3000,
            "评审内容无效",
        )
        labels[k] = a["label"]
    return labels


def store_labels(data, cases):
    labels_for(data, cases)
    path = f.ROOT / "reviews" / (d.fingerprint(data) + ".json")
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        d.save(path, data, required=True)
    return path


def select(cases, labels):
    kept, excluded = {}, {}
    for pid, (a, b) in d.PAIRS.items():
        keys = ["V" + a, "V" + b]
        values = {labels.get(k) for k in keys}
        if values != {"PASS", "FAIL"}:
            excluded[pid] = "有争议或缺失" if values - {"PASS", "FAIL"} else "两端同判"
        else:
            for k in keys:
                kept[k] = dict(cases[k], expected=labels[k])
    return kept, excluded


def breakdown(cases, rows):
    result = {}
    for field in ("dimension", "split"):
        for v in dict.fromkeys(s[field] for s in cases.values()):
            sub = {k: s for k, s in cases.items() if s[field] == v}
            result[d.SPLITS.get(v, v)] = dict(
                ids=list(sub), metrics=d.summarize(sub, rows)
            )
    return result
