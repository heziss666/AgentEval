"""Audit and export matched decisions. Does not call either API."""

from collections import Counter
from pathlib import Path
import json
import sys
from scripts.judge_ab import (
    ROOT,
    SOURCE,
    GUIDE,
    MODELS,
    DIGEST,
    digest,
    plan,
    cli_judge,
    judge,
    system,
)
from agenteval import line_api
import httpx


def verify(ok, detail):
    if not ok:
        raise ValueError(detail)


def load(path):
    data = json.loads(path.read_text("utf8"))
    verify(data["state"] == "finished", path)
    return data


def messages(sample):
    # Capture the public protocol with a local, non-network client and no secret.
    class Capture:
        def post(self, url, *, json, **kwargs):
            self.messages = json["messages"]
            return httpx.Response(
                400, request=httpx.Request("POST", "https://test.invalid")
            )

    c = Capture()
    line_api.ask(
        {"endpoint": "https://test.invalid", "model": "dry"},
        **sample["request"],
        unique=judge.unique,
        client=c,
        halt=None,
        token="",
        params={},
        label="dry",
        prefix="dry",
        archive=False,
    )
    return [m["content"] for m in c.messages]


def anchors(s, v):
    docs = s["request"]["docs"]
    cited = set()
    for e in v.get("evidence", []):
        f = e["file"]
        n = e["line_start"]
        verify(
            n == e["line_end"]
            and 1 <= n <= len(docs[f].splitlines())
            and docs[f].splitlines()[n - 1] == e["quote"],
            s["id"] + " invalid evidence",
        )
        cited.add(f"{list(docs).index(f)}:{n}")
    return set(s["anchors"]) <= cited


def summary(samples, rows):
    hits = {}
    dimensions = {}
    covered = 0
    usage = Counter()
    errors = {"false_pass": [], "false_fail": [], "unresolved": []}
    for s in samples:
        k = s["id"]
        v = rows[k]
        decision = v["decision"]
        ok = decision == s["expected"]
        hits[k] = ok
        if not ok:
            key = {"PASS": "false_pass", "FAIL": "false_fail"}.get(
                decision, "unresolved"
            )
            errors[key].append(k)
        usage.update(v.get("usage", {}))
        covered += int(anchors(s, v))
        record = dimensions.setdefault(s["dimension"], [0, 0])
        record[0] += int(ok)
        record[1] += 1
    pairs = 0
    for a, b in zip(samples[::2], samples[1::2]):
        verify(
            a["criterion"] == b["criterion"]
            and {a["expected"], b["expected"]} == {"PASS", "FAIL"},
            "pair mismatch",
        )
        pairs += int(hits[a["id"]] and hits[b["id"]])
    return dict(
        total=len(samples),
        hits=sum(hits.values()),
        pairs=pairs,
        **errors,
        anchors=covered,
        usage=dict(usage),
        dimensions=dimensions,
    )


def delta(samples, a, b):
    diff = {"fixed": [], "regressed": [], "persistent": [], "unchanged_correct": []}
    for s in samples:
        k = s["id"]
        before = a[k]["decision"] == s["expected"]
        after = b[k]["decision"] == s["expected"]
        diff[
            {
                (0, 0): "persistent",
                (0, 1): "fixed",
                (1, 0): "regressed",
                (1, 1): "unchanged_correct",
            }[before, after]
        ].append(k)
    return diff


def fetch(model, split):
    pack, stamp, todo = plan(split)
    r = load(ROOT / f"{model}-{split}.json")
    baseline = load(SOURCE / f"{model}.json")
    verify(
        baseline["stamp"]["sample"] == DIGEST
        and baseline["stamp"]["policy"] == judge.AUTO_POLICY,
        "baseline mismatch",
    )
    config = baseline["stamp"]["config"]
    verify(
        r["stamp"]
        == dict(
            config=config,
            sample=stamp,
            base=digest(cli_judge.INSTRUCTIONS),
            guide=digest(GUIDE),
            policy=judge.AUTO_POLICY,
        ),
        "stamp mismatch",
    )
    verify(len(r["rows"]) == len(todo), "incomplete")
    variants = {"A": {}, "B": {}}
    if split == "dev":
        variants["A"] = baseline["rows"]
    for i, version in todo:
        s = pack["cases"][i]
        k = s["id"]
        v = r["rows"][version + "-" + k]
        base, user = messages(s)
        verify(
            v["request_hashes"][0]
            == dict(user=digest(user), system=digest(system(base, version))),
            k + " request fingerprint",
        )
        verify(
            v.get("response_model", "").startswith(MODELS[model].MODEL), k + " model"
        )
        variants[version][k] = v
    return dict(
        stamp=r["stamp"],
        variants=variants,
        history=r.get("history", {}),
        order=[x for x in r["rows"]],
    )


def report():
    data = {
        "guide": GUIDE,
        "base": messages(plan("dev")[0]["cases"][0])[0],
        "splits": {},
    }
    for split in ("dev", "holdout"):
        cases = plan(split)[0]["cases"]
        part = dict(samples=cases, models={})
        for m in MODELS:
            model = fetch(m, split)
            ab = model["variants"]
            model["metrics"] = {k: summary(cases, v) for k, v in ab.items()}
            model["delta"] = delta(cases, ab["A"], ab["B"])
            part["models"][m] = model
        data["splits"][split] = part
    data["context"] = fetch("qwen", "context")
    data["repeat"] = fetch("kimi", "repeat")
    return data


def write(destination):
    destination.mkdir(parents=True, exist_ok=True)
    data = report()
    raw = json.dumps(data, ensure_ascii=False)
    (destination / "AgentEval-Judge提示词对照.json").write_text(raw, encoding="utf8")
    template = (Path(__file__).parent / "templates" / "judge_ab_report.html").read_text("utf8")
    html = template.replace("/*PAYLOAD*/", raw.replace("<", "\\u003c"))
    (destination / "AgentEval-Judge提示词对照.html").write_text(html, encoding="utf8")
    for split, part in data["splits"].items():
        for model, out in part["models"].items():
            print(
                split,
                model,
                {
                    k: [v["hits"], v["pairs"], v["anchors"], v["usage"]["total_tokens"]]
                    for k, v in out["metrics"].items()
                },
                {k: v for k, v in out["delta"].items() if k != "unchanged_correct"},
            )


if __name__ == "__main__":
    write(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT)
