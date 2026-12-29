"""Offline comparison driver. The prompt variation is local to this API client."""

from hashlib import sha256
from threading import Event
import json
import os
import sys
import time
import httpx
from agenteval import judge, kimi_judge, qwen_judge, cli_judge
from scripts.run_hard_judge import ROOT as SOURCE, DIGEST, load_pack
from scripts.qwen_audit import save

ROOT = SOURCE.parent / "judge-ab-v1"
GUIDE = """Apply the following checks before deciding. Keep the output schema unchanged.
1. Translate ONLY the criterion into a test. Preserve its quantifiers and scope. For alternatives accept any one complete path; do not combine incomplete paths. For a minimum count, count distinct qualifying categories and stop requiring more once the threshold is met. For 'each', one counterexample suffices to fail. A common source declaration can cover multiple rows unless per-row attribution is required.
2. Establish which evidence is operative for the requested claim. Separate current conclusions and adopted actions from quotations, rejected options, hypothetical scenarios, superseded versions and excluded analyses. A matching value in an inapplicable context cannot support the claim. Look for a disconfirming line even when you found a match. If a declaration conflicts with an actual formula, instruction or decision, use the operative behavior for behavioral claims.
3. Bind evidence via identifiers, headers, column definitions and links across files. Check direction, period, population and measurement type before comparing values. Normalize units and verify arithmetic. Do not invent date or rounding tolerances. Do not substitute a different metric with a similar magnitude.
4. Verify that the decision follows from this test. Report the decisive fact or missing requirement only. Cite the lines a reviewer needs to verify it, including relevant definitions, version selection or scope and the actual values. Prefer a decisive counterexample over unrelated correct examples. Stay within eight refs."""
MODELS = {"kimi": kimi_judge, "qwen": qwen_judge}


def digest(s):
    return sha256(s.encode("utf8")).hexdigest()


def system(base, version):
    if version == "A":
        return base
    if version != "B":
        raise ValueError("unknown prompt")
    heading = "Echo criterion_id."
    if base.count(heading) != 1:
        raise ValueError("unexpected prompt template")
    return base.replace(heading, GUIDE + "\n" + heading)


class Variant:
    def __init__(self, client, version):
        self.client = client
        self.version = version
        self.requests = []

    def post(self, url, *, json, **kwargs):
        meta, user = json["messages"]
        if meta["role"] != "system" or user["role"] != "user":
            raise ValueError("unexpected Judge protocol")
        modified = system(meta["content"], self.version)
        self.requests.append(
            dict(system=digest(modified), user=digest(user["content"]))
        )
        return self.client.post(
            url,
            json=dict(json, messages=[dict(meta, content=modified), user]),
            **kwargs,
        )


def plan(split):
    if split == "repeat":
        pack = load_pack()
        sample = next(s for s in pack["cases"] if s["id"] == "H12")
        study = dict(cases=[sample], source=DIGEST, plan=[(0, "B"), (0, "A")])
        return study, digest(json.dumps(study, ensure_ascii=False)), study["plan"]
    if split == "dev":
        pack = load_pack()
        return pack, DIGEST, [(i, "B") for i in pack["order"]]
    if split not in {"holdout", "context"}:
        raise ValueError(split)
    from scripts.judge_holdout import frozen

    pack, stamp = frozen()
    if split == "context":
        return context_plan(pack, stamp)
    return pack, stamp, pack["plan"]


def context_plan(pack, stamp):
    """Exploratory Qwen check, both inputs varied separately, including a full repeat."""
    import random
    import copy

    selected = []
    for s in pack["cases"]:
        if s["id"] not in {"N03", "N04", "N09", "N10"}:
            continue
        for mode in ("full", "task", "group", "neither"):
            copy_s = copy.deepcopy(s)
            copy_s["id"] = mode + "-" + s["id"]
            if mode in ("group", "neither"):
                copy_s["request"]["task"]["prompt"] = ""
            if mode in ("task", "neither"):
                copy_s["request"]["group"]["question"] = ""
            selected.append(copy_s)
    jobs = [(i, "A") for i in range(len(selected))]
    random.Random(736).shuffle(jobs)
    p = dict(cases=selected, source=stamp, plan=jobs)
    return p, digest(json.dumps(p, ensure_ascii=False)), jobs


def run(model, split):
    if split == "repeat" and model != "kimi":
        raise ValueError("Repeat scoped to the Kimi development flip")
    if split == "context" and model != "qwen":
        raise ValueError("Context probe is scoped to Qwen")
    module = MODELS[model]
    os.environ.update(
        AGENTEVAL_JUDGE_URL=module.URL,
        AGENTEVAL_JUDGE_MODEL=module.MODEL,
        AGENTEVAL_MAIN_FULL_TEXT="1",
    )
    cfg = judge.config()
    prior = json.loads((SOURCE / (model + ".json")).read_text("utf8"))["stamp"]
    if not cfg["ready"] or prior != dict(
        config=cfg, sample=DIGEST, policy=judge.AUTO_POLICY
    ):
        raise ValueError("Expected the original model configuration")
    pack, sample_hash, jobs = plan(split)
    stamp = dict(
        config=cfg,
        sample=sample_hash,
        policy=judge.AUTO_POLICY,
        base=digest(cli_judge.INSTRUCTIONS),
        guide=digest(GUIDE),
    )
    path = ROOT / (model + "-" + split + ".json")
    r = (
        json.loads(path.read_text("utf8"))
        if path.exists()
        else dict(stamp=stamp, rows={}, history={})
    )
    if r["stamp"] != stamp:
        raise ValueError("Frozen setup changed")

    def update(state):
        r.update(state=state, updated=time.time())
        save(path, r)

    with httpx.Client() as client:
        for i, version in jobs:
            sample = pack["cases"][i]
            key = version + "-" + sample["id"]
            if key in r["rows"] and r["rows"][key]["decision"] != "ERROR":
                continue
            for attempt in range(2):
                delta = 21 if model == "kimi" else 2
                time.sleep(max(0, r.get("last_start", 0) + delta - time.time()))
                if key in r["rows"]:
                    r["history"].setdefault(key, []).append(r["rows"].pop(key))
                start = time.time()
                r.update(current=key, last_start=start)
                update("running")
                p = sample["request"]
                adapter = Variant(client, version)
                v = judge.automatic(
                    judge.ask(**p, client=adapter, halt=Event()), p["docs"]
                )
                v.update(
                    elapsed_s=round(time.time() - start, 2),
                    request_hashes=adapter.requests,
                )
                r["rows"][key] = v
                print(model, split, key, len(r["rows"]), v.get("attempts"), flush=True)
                if v["decision"] != "ERROR":
                    update("running")
                    break
                if attempt == 0 and v.get("attempts") == ["HTTP 429"]:
                    update("cooldown")
                    time.sleep(66)
                    continue
                update("paused")
                return False
    update("finished")
    return True


if __name__ == "__main__":
    import msvcrt

    model, split = sys.argv[1:]
    if model not in MODELS:
        raise SystemExit(2)
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / (model + ".lock")).open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        raise SystemExit(0 if run(model, split) else 1)
