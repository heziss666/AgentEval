"""Offline reanalysis of the confirmed B01–B48 batch. No writes to scoring records."""

import argparse
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path

from agenteval import store
from scripts import main_review48 as blind
from scripts.main_review import MODELS, validate_labels

ORDER = ("deepseek", "kimi", "qwen")
INPUTS = {
    "blind": "a4ab019f4cb8abf8cfc867d6416fa3796ccdea8a5c52827b6930dff5c102e9ad",
    "supplement": "48093283766ae8cc4aa4dadbcd20817e0c1fec86a297ff493d70cbc41729d10c",
    "confirmed": "f79b55923a1165affbefdd499418aa72ff7bd63d6c697914cb4cf3efa95642e8",
    "deepseek": "4c012552ab95d0ef689bffcbecdef18374e5c96c20d425eeea6e5a69be24469b",
    "kimi": "84da71810639d61ce31978f8c4bee6ea3a53c273fb9d38225800f779f751ffbd",
    "qwen": "7dbbd1d0082fc44cd62c746d7966f5cab194f34564d0ae000fffdcd64ce538ca",
    "natural": "b573576fd087cfc64d4a0aafe6df76f72c98bd4aa6530473866becc71f9ed581",
    "pairs": "1397b673f68c5a3b667669367b4786069ebeeb631ff5e348432718b61441977f",
}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(path, key):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == INPUTS[key], "快照已改变 " + str(path))
    return json.loads(data.decode("utf-8-sig"))


def metric(gold, prediction, keys):
    counts = Counter()
    wrong = {"false_pass": [], "false_fail": []}
    for uid in keys:
        g, p = gold[uid], prediction[uid]
        if g == "DISPUTED":
            continue
        require(g in ("PASS", "FAIL") and p in ("PASS", "FAIL"), uid)
        counts[g, p] += 1
        if g != p:
            wrong["false_pass" if p == "PASS" else "false_fail"].append(uid)
    tp, tn = counts["PASS", "PASS"], counts["FAIL", "FAIL"]
    fp, fn = counts["FAIL", "PASS"], counts["PASS", "FAIL"]
    n = tp + tn + fp + fn
    return dict(n=n, correct=tp + tn, tp=tp, tn=tn, fp=fp, fn=fn, **wrong)


def score(earned, total):
    return float(
        (Decimal(100) * earned / total).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
    )


def group_key(key):
    task, group, _ = key.split(".")
    return task + group


def effects(index, mapping, gold):
    """Only replace the reviewed bits. Recompute each group once per submission."""
    changes, scores = [], {}
    for code, row in index.items():
        summary = row["summary"]
        before = {k: v["decision"] for k, v in row["rows"].items()}
        local = {key: u for u, (c, key) in mapping.items() if c == code}
        require(len(local) == 3, code)
        after = {k: gold[local[k]] if k in local else v for k, v in before.items()}
        old = new = total = 0
        for g in summary["groups"]:
            keys = [k for k in before if group_key(k) == g["id"]]
            require(
                len(keys) == g["n"]
                and sum(before[k] == "PASS" for k in keys) == g["passed"],
                g["id"],
            )
            prev = all(before[k] == "PASS" for k in keys)
            curr = all(after[k] == "PASS" for k in keys)
            require(prev == (g["state"] == "PASS"), g["id"])
            weight = g["weight"]
            total += weight
            old += weight * prev
            new += weight * curr
            if prev != curr:
                changed = [local[k] for k in keys if before[k] != after[k]]
                changes.append(
                    dict(
                        code=code,
                        group=g["id"],
                        ids=changed,
                        delta=weight * (curr - prev),
                        total=summary["weight"],
                    )
                )
        require(
            total == summary["weight"]
            and old == summary["earned"]
            and score(old, total) == summary["score"],
            code,
        )
        scores[code] = dict(original=score(old, total), simulated=score(new, total))
    return dict(changes=changes, scores=scores)


def historic(pair_doc, natural):
    ds = pair_doc["sets"]["改后 · 完整交付"]
    paired = {}
    for name in dict.fromkeys(c["dimension"] for c in ds["cases"].values()):
        pairs = {}
        for uid, c in ds["cases"].items():
            if c["dimension"] == name:
                pairs.setdefault(c["pair_id"], []).append(uid)
        require(
            len(pairs) == 3
            and all(
                sorted(ds["cases"][u]["expected"] for u in ids) == ["FAIL", "PASS"]
                for ids in pairs.values()
            ),
            name,
        )
        paired[name] = {}
        for m in ORDER:
            valid = [
                ids
                for ids in pairs.values()
                if all(ds["comparison"][u][m] in ("PASS", "FAIL") for u in ids)
            ]
            both = sum(
                all(ds["comparison"][u][m] == ds["cases"][u]["expected"] for u in ids)
                for ids in valid
            )
            paired[name][m] = [both, len(valid)]
    for m in ORDER:
        for i, k in enumerate(("both", "pairs")):
            require(sum(d[m][i] for d in paired.values()) == ds["metrics"][m][k], m)
    return dict(
        pairs=paired,
        paired_metrics=ds["metrics"],
        natural=natural["metrics"]["全部"],
        screen=natural["metrics"]["最初两题"],
    )


def build(root):
    dest = root / "Main八题双端完整评测"
    archive = store.home().parent / "main48-v1"
    versions = {
        k: read(archive / (k + ".json"), k)
        for k in ("blind", "supplement", "confirmed")
    }
    payload, ids, tuples = blind.prepare(dest, store.home())
    original, interim, gold = [validate_labels(v, payload) for v in versions.values()]
    require({u for u in gold if gold[u] != interim[u]} == {"B29", "B47"}, "改判")
    require(
        {u for u in gold if original[u] != interim[u]} == {"B02", "B35", "B36"}, "补评"
    )
    require(
        all(
            v["answers"][u]["note"] == versions["blind"]["answers"][u]["note"]
            for v in versions.values()
            for u in ids
        ),
        "备注",
    )
    require(
        len(gold) == 48 and Counter(gold.values()) == Counter(PASS=21, FAIL=27),
        "参考标签",
    )
    indexes = {
        m: blind.main_complete.index(
            read(dest / (m + ".json"), m), blind.main_complete.ORDER
        )
        for m in ORDER
    }
    check = blind.evaluate(versions["confirmed"], payload, ids, tuples)
    review = versions["confirmed"]["review"]

    def split(u):
        return len(set(tuples[ids[u]])) > 1

    slices = {
        "全部": list(ids),
        "三方一致": [u for u in ids if not split(u)],
        "三方分歧": [u for u in ids if split(u)],
        "排除三项补评": [u for u in ids if original[u] != "DISPUTED"],
        "原判未变": [u for u in ids if original[u] == gold[u]],
        "原13份": [
            u for u, (c, k) in ids.items() if c not in blind.main_complete.ADDED
        ],
        "新增3份": [u for u, (c, k) in ids.items() if c in blind.main_complete.ADDED],
        "同协议的判定": [
            u for u, (c, k) in ids.items() if k not in indexes["qwen"][c]["overrides"]
        ],
    }
    for agent, j in (("Codex", "c"), ("DSH", "d")):
        slices[agent] = [u for u, (c, k) in ids.items() if c[1] == j]
    for t, (name, _) in blind.CONTEXT.items():
        slices[name] = [u for u, (c, k) in ids.items() if c[0] == t]
    frozen = {}
    population = Counter()
    for c, r in indexes["deepseek"].items():
        path = (
            store.home() / "three-judges" / r["experiment"] / r["id"] / "manifest.json"
        )
        manifest = blind.main_review.load(path)
        frozen[c] = {name: body.splitlines() for name, body in manifest["docs"].items()}
        for k in r["rows"]:
            verdicts = {idx[c]["rows"][k]["decision"] for idx in indexes.values()}
            population[next(iter(verdicts)) if len(verdicts) == 1 else "split"] += 1
    require(sum(population.values()) == 510, "全量记录")
    rows = []
    for item in payload["items"]:
        u = item["uid"]
        c, k = ids[u]
        row = dict(
            uid=u,
            code=c,
            task=blind.CONTEXT[c[0]][0],
            key=k,
            agent="Codex" if c[1] == "c" else "DSH",
            original=original[u],
            reference=gold[u],
            note=versions["blind"]["answers"][u]["note"],
            source=review["label_source"][u],
            split=split(u),
            title=item["title"],
            criterion=item["original"],
            reason=(review["assistant_supplements"] | review["user_confirmed_changes"])
            .get(u, {})
            .get("reason", ""),
            judges={},
        )
        for m, idx in indexes.items():
            record = idx[c]
            j = record["rows"][k]
            require(j["decision"] == tuples[c, k][MODELS.index(m)], u)
            for e in j["evidence"]:
                lines = frozen[c][e["file"]]
                first, last = e["line_start"], e["line_end"]
                require(
                    1 <= first <= last <= len(lines)
                    and "\n".join(lines[first - 1 : last]) == e["quote"],
                    "引文不符 " + u,
                )
            conf = record["overrides"].get(k, record)["config"]
            row["judges"][m] = dict(
                decision=j["decision"],
                reason=j["reason"],
                model=j["response_model"],
                protocol=conf.get("triple_protocol", "v1"),
                replacement=k in record["overrides"],
                issues=j.get("citation_issues", {}),
                basis=j["basis"],
                evidence=j["evidence"],
            )
        rows.append(row)
    summary = {}
    for m in ORDER:
        pred = {r["uid"]: r["judges"][m]["decision"] for r in rows}
        cuts = {k: metric(gold, pred, us) for k, us in slices.items()}
        cuts["初评45项"] = metric(original, pred, ids)
        cuts["补评后改判前"] = metric(interim, pred, ids)
        for key, subset in (
            ("all", "全部"),
            ("split", "三方分歧"),
            ("unanimous", "三方一致"),
            ("followup", "新增3份"),
            ("earlier", "原13份"),
        ):
            v = check[key][m]
            require(
                [v["agree"], v["false_pass"], v["false_fail"]]
                == [cuts[subset][k] for k in ("correct", "fp", "fn")],
                m,
            )
        summary[m] = dict(
            slices=cuts,
            effects=effects(indexes[m], ids, gold),
            verified_quotes=sum(len(r["judges"][m]["evidence"]) for r in rows),
            all_warnings=sum(len(x["warning_ids"]) for x in indexes[m].values()),
            warnings=[r["uid"] for r in rows if r["judges"][m]["issues"]],
            uncited_pass=[
                r["uid"]
                for r in rows
                if r["judges"][m]["decision"] == "PASS"
                and not r["judges"][m]["evidence"]
            ],
        )
    history = historic(
        read(root / "完整交付验证" / "DeepSeek-改前改后60条判定.json", "pairs"),
        read(root / "真实交付51条-双轮评分-v2.json", "natural"),
    )
    return dict(
        batch=payload["batch"],
        sha256=INPUTS,
        scope="抽样复核，分组变化为模拟，未写回正式成绩",
        sampled_groups=len({(c, group_key(k)) for c, k in ids.values()}),
        population=population,
        summary=summary,
        history=history,
        rows=rows,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "root",
        type=Path,
        help="含 Main八题双端完整评测、完整交付验证和历史51条双轮结果的输出根目录",
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    doc = build(args.root)
    args.out.mkdir(exist_ok=True, parents=True)
    raw = json.dumps(doc, ensure_ascii=False, indent=2)
    (args.out / "04-三位Judge逐项核对.json").write_text(raw + "\n", encoding="utf8")
    template = (Path(__file__).parent / "templates" / "report_main48.html").read_text("utf8")
    html = template.replace("__CONFIRMED_48_DATA__", raw.replace("<", r"\u003c"))
    (args.out / "05-三位Judge可靠性分析.html").write_text(html, encoding="utf8")


if __name__ == "__main__":
    main()
