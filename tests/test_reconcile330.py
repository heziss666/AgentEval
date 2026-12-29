"""The discussed interpretation is a separate layer, never a score replacement."""

import json
from collections import Counter
from hashlib import sha256

import pytest
from scripts import reconcile330 as rev


def test_changed_source_falls_back_and_blind_stays_separate(tmp_path, monkeypatch):
    monkeypatch.setattr(rev.study, "CACHE", tmp_path)
    initial = tmp_path / "audit330.json"
    initial.write_text('{"version": 1}', "utf8")
    (tmp_path / "blind330.json").write_text('{"cards":[]}', "utf8")
    digest = sha256(initial.read_bytes()).hexdigest()
    (tmp_path / "reconciled330.json").write_text(
        json.dumps({"version": 2, "revision": {"base": digest}}), "utf8"
    )
    assert rev.study.audit_payload("review") == {"cards": []}
    assert rev.study.audit_payload("results")["version"] == 2
    assert rev.study.audit_payload("rules", True)["version"] == 1
    initial.write_text('{"version": 3}', "utf8")
    assert rev.study.audit_payload("results") == {"version": 3}


def test_observation_keys():
    keys = [key for _, ids in rev.lines("causes") for key in ids.split()]
    assert len(set(keys)) == len(keys) == 64
    assert "35Ok" in keys and "35Od" not in keys
    assert len({k for k, *_ in rev.lines("rules")}) == 22


@pytest.mark.skipif(
    not rev.REVIEW.exists() or not rev.BASE.exists(),
    reason="需要本机匿名复审与初核记录",
)
def test_reconciliation_contract():
    # Preserve the preceding review totals as a separate, reproducible snapshot.
    d = rev.build(historical=True)
    original = rev.study.read(rev.BASE)
    rows = d["rows"]
    for r, before in zip(rows, original["rows"], strict=True):
        for k in [
            "id",
            "code",
            "actual",
            "expected",
            "reason",
            "refs",
            "origin",
            "hit",
            "judge",
            "round",
        ]:
            assert r[k] == before[k]
        assert ("cause" in r) == (not r["hit"])
        assert ("human" in r) == (r["id"] in d["review"].values())
    for key, g in original["criteria"].items():
        for field in ("item", "group", "weight", "uid", "key"):
            assert d["criteria"][key][field] == g[field]
    assert Counter(r["coverage"] for r in rows) == {
        "人工看过该判词": 26,
        "同版其他判词": 76,
        "其余判词": 228,
    }
    assert Counter(g["status"] for g in d["criteria"].values()) == {
        "具体建议": 15,
        "待澄清": 5,
        "暂无建议": 28,
    }
    assert Counter(r["reviewGrade"] for r in rows) == {
        "+": 213,
        "!": 29,
        ">": 41,
        "~": 11,
        ":": 13,
        "-": 20,
        "?": 3,
    }
    assert sum(r["prior"] != r["reviewGrade"] for r in rows) == 22
    disputed = [r for r in rows if r["grade"] == "="]
    assert len(disputed) == 19
    assert all(not r["hit"] and r["reviewGrade"] == ">" for r in disputed)
    assert all(r["grade"] == r["reviewGrade"] for r in rows if r["grade"] != "=")
    assert Counter(r["judge"] for r in disputed) == {"DeepSeek": 6, "Kimi": 8, "Qwen": 5}
    assert Counter(r["source"] for r in disputed) == {"原件": 12, "副本": 7}
    assert len({r["key"] for r in disputed}) == 9
    assert rev.measures(rows)["条件解释分歧"] == 19
    assert d["stats"]["全部"]["全部"]["quality"]["="] == 19
    changed = [
        r["human"]["n"]
        for r in rows
        if "human" in r and r["human"]["initial"] != r["human"]["discussed"]
    ]
    assert sorted(changed) == [4, 8, 24]
    assert {r["code"] for r in rows if r["grade"] == "?"} == {"44O"}
    assert all(r["grade"] == "=" for r in rows if r["code"] == "33F")
    assert [r["grade"] for r in rows if r["code"] == "35O"] == ["+", "=", "~"]
    assert [r["grade"] for r in rows if r["code"] == "08O"] == ["+", "=", "!"]
    assert all(r["expected"] == "PASS" for r in rows if r["code"] == "44O")
    assert all(r["expected"] == r["actual"] == "FAIL" for r in rows if r["code"] == "45O")
    assert sum(r["hit"] and r["grade"] == "!" for r in rows) == 8
    assert sum(r["hit"] and r["grade"] not in "+?" for r in rows) == 51
    assert {r["judge"] for r in rows if r["hit"] and r["grade"] == "!"} == {"Qwen"}
    summary = rev.measures(rows)
    assert (
        summary["误放"],
        summary["参考拒绝"],
        summary["误拒"],
        summary["参考通过"],
    ) == (49, 171, 15, 159)
    assert sum(r["hit"] for r in rows) == 266
    assert sum(r["code"] == "29F" for r in rows) == 6
    assert "不作硬性门槛" in d["criteria"]["H.01.03"]["proposal"]
    assert all("," not in t and "、" not in t for r in rows for t in r["tags"])
