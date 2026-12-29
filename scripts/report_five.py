"""Local replay and measurement for the 5-pair, 3-provider Main regression."""

import argparse
from collections import Counter
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path

from agenteval import judge_archive, triple
from scripts import five_main as f, five_run as run


def tally(cases, dec):
    keys = list(cases)
    ok = {k: dec[k] == cases[k]["expected"] for k in keys}
    pairs = {}
    for k in keys:
        pairs.setdefault(cases[k]["uid"], []).append(k)
    return dict(
        correct=sum(ok.values()),
        fp=sum(dec[k] == "PASS" and not ok[k] for k in keys),
        fn=sum(dec[k] == "FAIL" and not ok[k] for k in keys),
        pending=sum(dec[k] not in ("PASS", "FAIL") for k in keys),
        both=sum(all(ok[k] for k in ks) for ks in pairs.values()),
        pairs={
            u: [
                dec[k] for k in sorted(ks, key=lambda k: cases[k]["expected"] != "PASS")
            ]
            for u, ks in pairs.items()
        },
    )


def account(meta, body, m):
    t = datetime.fromisoformat(meta["created"]).astimezone(timezone(timedelta(hours=8)))
    f.check(t.date().isoformat() in {"2026-12-26", "2026-12-27"}, "仅适用本次周末实验的冻结价格")
    # Only use the frozen price assumptions for this run, never bill user accounts.
    price = {
        "deepseek": (4.5, 0.15, 13.5),
        "kimi": (13, 1.3, 68),
        "qwen": (0.8, 0.16, 2),
    }[m]
    raw = json.loads(body).get("usage", {})
    f.check(raw and meta["status"] == 200, "需单独核查异常费用")
    i = raw["prompt_tokens"]
    o = raw["completion_tokens"]
    d = raw.get("prompt_tokens_details") or {}
    c = raw.get(
        "prompt_cache_hit_tokens", raw.get("cached_tokens", d.get("cached_tokens"))
    )
    f.check(0 < i and (m != "qwen" or i <= 128000) and 0 <= (c or 0) <= i, "计费范围")
    a, b, v = price
    return dict(
        time=t.isoformat(),
        input=i,
        output=o,
        cache=c or 0,
        missing=c is None,
        write=d.get("cache_write_tokens", 0),
        estimated=((i - (c or 0)) * a + (c or 0) * b + o * v) / 1e6,
        cold=(i * a + o * v) / 1e6,
    )


def evaluate(cases):
    seen = set()
    systems = set()
    out = {}
    for model in f.MODELS:
        cfg = triple.read(f.ROOT / model / "config.json")
        rounds = []
        raw = []
        bills = []
        for n in (1, 2):
            row = {}
            dec = {}
            for sid in run.schedule(cases, n):
                c = cases[sid]
                t = triple.read(run.path(model, n, sid))
                f.check(
                    t
                    and not t["current"]
                    and t["stamp"] == run.STAMP
                    and t["case"] == sid
                    and t["round"] == n
                    and t["model"] == model,
                    "未完成 " + model + " " + sid,
                )
                v = t["value"]
                docs = c["request"]["docs"]
                run.replay(v, c, cfg)
                f.check(v["response_model"] == cfg["model"], "响应模型不同")
                for response in t["history"] + [v]:
                    f.check(
                        len(response["response_ids"])
                        == len(response["attempts"])
                        == len(response["request_hashes"]),
                        "核查未归档重试",
                    )
                    systems.add(response["request_hashes"][0]["system"])
                    for ident, req in zip(
                        response["response_ids"], response["request_hashes"]
                    ):
                        f.check(
                            ident not in seen and c["user"] == req["user"],
                            "重复响应或材料变化",
                        )
                        seen.add(ident)
                        meta, body = judge_archive.read(
                            ident, c["request"]["item"]["id"], docs
                        )
                        bill = account(meta, body, model)
                        bills.append(
                            dict(
                                bill,
                                round=n,
                                id=ident,
                                case=sid,
                                request=meta["request_sha256"],
                            )
                        )
                f.check(
                    (bill["input"], bill["output"], bill["cache"])
                    == (
                        v["usage"]["prompt_tokens"],
                        v["usage"]["completion_tokens"],
                        v["usage"].get("cached_input_tokens", 0),
                    ),
                    "用量不一致",
                )
                cites = []
                for e in v["evidence"]:
                    name = e["file"]
                    lo = e["line_start"]
                    hi = e["line_end"]
                    f.check(
                        "\n".join(docs[name].splitlines()[lo - 1 : hi]) == e["quote"],
                        "引文不一致",
                    )
                    cites.append([list(docs).index(name), lo, hi])
                row[sid] = dict(v, refs=cites)
                dec[sid] = v["decision"]
            rounds.append(tally(cases, dec))
            raw.append(row)
        outcomes = Counter()
        for key, c in cases.items():
            a, b = [r[key]["decision"] for r in raw]
            state = (
                "both_right"
                if a == b == c["expected"]
                else (
                    "both_wrong"
                    if a == b and a in ("PASS", "FAIL")
                    else "changed" if {a, b} == {"PASS", "FAIL"} else "unresolved"
                )
            )
            outcomes[state] += 1
        cost = {
            k: sum(r[k] for r in bills)
            for k in (
                "input",
                "output",
                "cache",
                "write",
                "estimated",
                "cold",
                "missing",
            )
        }
        twice = [
            u for u in f.REFS if all(z["pairs"][u] == ["PASS", "FAIL"] for z in rounds)
        ]
        out[model] = dict(
            model=cfg["model"],
            raw=raw,
            rounds=rounds,
            repeat=outcomes,
            paired_twice=twice,
            requests=bills,
            cost=cost,
            cited=sum(len(r["evidence"]) for n in raw for r in n.values()),
            alerts=sum(bool(r.get("citation_issues")) for n in raw for r in n.values()),
        )
    f.check(len(systems) == 1 and len(seen) >= 60, "基础协议不同或有效请求数不足")
    return dict(
        stamp=run.STAMP,
        system=systems.pop(),
        protocol="files-first-v2",
        n_responses=len(seen),
        standard="助手事前构造并复核，未独立人工盲标。每维一对，不外推。",
        models=out,
        cases={
            k: {
                **{
                    a: s[a]
                    for a in (
                        "uid",
                        "dimension",
                        "expected",
                        "user",
                        "qa",
                        "source",
                        "modified",
                        "delta",
                    )
                },
                "criterion": s["request"]["item"],
                "group": s["request"]["group"]["question"],
                "files": list(s["request"]["docs"]),
            }
            for k, s in cases.items()
        },
    )


def sensitivity(report):
    """Descriptive checks on the frozen run. Never change labels or count new trials."""
    cases = report["cases"]
    result = []
    for omitted in ((), ("B29",), ("B29", "B09")):
        subset = {k: v for k, v in cases.items() if v["uid"] not in omitted}
        counts = Counter((v["uid"], v["expected"]) for v in subset.values())
        expected = {
            (u, y) for u in f.REFS if u not in omitted for y in ("PASS", "FAIL")
        }
        f.check(counts == Counter(expected), "正反例必须完整配对")
        metrics = {}
        for model, data in report["models"].items():
            f.check(len(data["raw"]) == 2, "需要两轮数据")
            rounds = [
                tally(subset, {sid: r[sid]["decision"] for sid in subset})
                for r in data["raw"]
            ]
            consistently = set.intersection(
                *[
                    {u for u, pair in r["pairs"].items() if pair == ["PASS", "FAIL"]}
                    for r in rounds
                ]
            )
            metrics[model] = dict(
                correct=sum(r["correct"] for r in rounds),
                total=len(subset) * 2,
                both_rounds=len(consistently),
                pairs=len(subset) // 2,
                false_pass=sum(r["fp"] for r in rounds),
                false_fail=sum(r["fn"] for r in rounds),
                pending=sum(r["pending"] for r in rounds),
            )
        result.append(dict(omitted=list(omitted), models=metrics))
    return result


def audit_excerpt(cases):
    """Show the unchanged excerpts that affect the interpretation of B29 and B09."""
    excerpts = {}
    for uid, nums in (
        ("B29", [645, 1064, 1068, 1079, 1081, 1082]),
        ("B09", [17, 60, 61, 62, 63, 64, 65, 66]),
    ):
        a, b = [
            list(x["request"]["docs"].values())[1].splitlines()
            for x in cases.values()
            if x["uid"] == uid
        ]
        f.check(all(a[n - 1] == b[n - 1] for n in nums), "共同证据行不一致")
        excerpts[uid] = [[n, a[n - 1]] for n in nums]
    return excerpts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    cases = run.deck()
    report = evaluate(cases)
    args.out.mkdir(exist_ok=True, parents=True)
    f.freeze(args.out / "10份完整交付与核查记录.json", cases)
    f.freeze(args.out / "三位Judge双轮结果.json", report)
    if (
        f.fp(report)
        == "79f0ca6a66ea36be1202aa5ebd4c1a178b2e8bf60b1552a4f23eaadec9e9cfaa"
    ):
        template = (Path(__file__).parent / "templates" / "report_five.html").read_text("utf8")
        page = template.replace(
            "__RESULTS__", f.compact(report).replace("<", r"\u003c")
        )
        checks = dict(coverage=sensitivity(report), excerpts=audit_excerpt(cases))
        page = page.replace("__AUDIT__", f.compact(checks).replace("<", r"\u003c"))
        (args.out / "五维第一阶段-评分与证据.html").write_text(page, encoding="utf8")
    else:
        raise ValueError("当前结果与已复核的分析版本不同")
    print("verified", report["n_responses"])
    for m, t in report["models"].items():
        print(m, t["rounds"], t["repeat"], t["cost"], t["cited"], t["alerts"])


if __name__ == "__main__":
    main()
