import copy
import json
from hashlib import sha256

import pytest
from scripts import judge_ab as ab, judge_holdout
from scripts.report_judge_ab import delta, messages, summary
from scripts.hard_samples import build as development


def test_new_tasks_and_pairs_frozen():
    raw = judge_holdout.raw()
    assert sha256(raw).hexdigest() == judge_holdout.FINGERPRINT
    pack = json.loads(raw)
    dev = development()["cases"]
    assert {s["criterion"][0] for s in pack["cases"]}.isdisjoint(
        s["criterion"][0] for s in dev
    )
    assert sorted(pack["plan"]) == [[i, v] for i in range(10) for v in ["A", "B"]]
    assert sum(v == "A" for i, v in pack["plan"][:10]) == 5
    for s in pack["cases"]:
        base, user = messages(s)
        assert set(json.loads(user)) == {
            "question",
            "group",
            "criterion",
            "criterion_id",
            "submissions",
        }
        assert ab.system(base, "A") == base
        assert ab.system(base, "B").replace(ab.GUIDE + "\n", "") == base
        for ref in s["anchors"]:
            file, line = map(int, ref.split(":"))
            assert list(s["request"]["docs"].values())[file].splitlines()[line - 1]


def test_prompt_isolation_and_request_digests():
    class Sink:
        def post(self, url, **kwargs):
            return kwargs["json"]

    payload = {
        "messages": [
            dict(role="system", content=ab.cli_judge.INSTRUCTIONS),
            dict(role="user", content="unchanged"),
        ],
        "model": "test",
    }
    orig = copy.deepcopy(payload)
    client = ab.Variant(Sink(), "B")
    out = client.post("no-network", json=payload)
    assert out["messages"][0]["content"] != orig["messages"][0]["content"]
    assert out["messages"][1] == orig["messages"][1]
    assert payload == orig
    assert client.requests[0]["user"] == ab.digest("unchanged")
    with pytest.raises(ValueError):
        ab.system("unexpected", "B")


def test_context_ablation_vary_only_background():
    source = judge_holdout.build()
    sample_by_id = {s["id"]: s for s in source["cases"]}
    pack, stamp, jobs = ab.context_plan(source, "test")
    assert len(jobs) == len(pack["cases"]) == 16
    for s in pack["cases"]:
        mode, key = s["id"].split("-")
        a = sample_by_id[key]["request"]
        b = s["request"]
        assert a["item"] == b["item"] and a["docs"] == b["docs"]
        assert bool(b["task"]["prompt"]) == (mode in ("task", "full"))
        assert bool(b["group"]["question"]) == (mode in ("group", "full"))
        assert a["task"]["prompt"] and a["group"]["question"]


def test_fixed_regressed_and_unresolved_do_not_cancel():
    samples = judge_holdout.build()["cases"][:4]

    def rows(*decisions):
        return {
            s["id"]: dict(decision=d, evidence=[]) for s, d in zip(samples, decisions)
        }

    a = rows("FAIL", "FAIL", "PASS", "FAIL")
    b = rows("PASS", "FAIL", "REVIEW", "FAIL")
    diff = delta(samples, a, b)
    assert diff["fixed"] == ["N01"] and diff["regressed"] == ["N03"]
    assert summary(samples, b)["unresolved"] == ["N03"]
    assert summary(samples, b)["pairs"] == 1
    b["N03"]["evidence"] = [
        dict(file="digest.txt", line_start=2, line_end=2, quote="fabricated")
    ]
    with pytest.raises(ValueError, match="invalid evidence"):
        summary(samples, b)
