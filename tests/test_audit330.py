"""Non-network review contracts. Exercise private snapshots only if present."""

from collections import Counter
import json
import pytest
from scripts import audit330 as a


def test_review_spec():
    cards = a.lines("cards")
    assert len(cards) == len({c[0][:2] for c in cards}) == 26
    facts, exceptions = a.findings()
    assert len(facts) == 79
    assert len(a.lines("rules")) == 48
    assert exceptions["30Fd2"][0] == ":"
    assert exceptions["30Fq1"][0] == "!"
    assert exceptions["29Fq2"][1][0] == "目标偏离"
    assert exceptions["33Fd1"][0] == "?"
    assert all(
        k[:3] in facts and v[0] in a.QUALITY and v[2] for k, v in exceptions.items()
    )


def test_count_reply_once():
    rows = [
        dict(grade="!", tags=["对象", "对象", "计算"], hit=True),
        dict(grade="?", tags=["边界"], hit=False),
    ]
    z = a.statistics(rows)
    assert z["n"] == 2 and z["hit"] == 1 and z["wrong_reason"] == 1
    assert z["tags"]["对象"] == 1 and z["pending"] == 1
    assert a.statistics([])["n"] == 0


def test_evidence_out_of_range():
    docs = {"file": "a\nb"}
    assert list(a.evidence_at(docs, "0.1,2")) == [("0.1", "a"), ("0.2", "b")]
    with pytest.raises(ValueError):
        list(a.evidence_at(docs, "0.0"))


@pytest.mark.skipif(
    not (a.CACHE / "audit330.json").is_file(), reason="需要本机核查导出"
)
def test_audit_archive_and_blind_split():
    d, blind = (
        a.study.read(a.CACHE / name) for name in ("audit330.json", "blind330.json")
    )
    assert blind["version"] == a.b.digest(blind["cards"])
    assert a.statistics(d["rows"]) == d["stats"]["全部"]["全部"]
    assert len({r["id"] for r in d["rows"]}) == 330
    assert Counter(r["source"] for r in d["rows"]) == {"原件": 144, "副本": 186}
    assert len({r["uid"] for r in d["rows"] if r["source"] == "副本"}) == 15
    assert Counter(r["code"] for r in d["rows"])["29F"] == 6
    assert len({r["id"] for r in d["rows"] if r["supplement"]}) == 1
    assert all(len(r["zh"]) > 3 and r["state"] and r["note"] for r in d["rows"])
    assert d["stats"]["全部"]["全部"]["hit"] == 266
    assert d["stats"]["全部"]["全部"]["wrong_reason"] == 8
    assert len({r["key"] for r in d["rows"] if r["id"] in d["review"].values()}) == 26
    assert len(set(d["review"])) == 26
    assert d["review"][blind["cards"][-1]["id"]] == "48Oq"
    assert Counter(v[2] for v in d["review"].values()) == {"O": 18, "F": 6, "P": 2}
    assert Counter(v["status"] for v in d["criteria"].values()) == {
        "具体建议": 3,
        "待澄清": 15,
        "暂无建议": 30,
    }
    assert all(c["id"] in d["review"] and c["excerpt"] for c in blind["cards"])
    assert all(
        not set(c)
        & {
            "grade",
            "tags",
            "note",
            "expected",
            "judge",
            "uid",
            "run",
            "agent",
            "proposal",
            "origin",
            "key",
        }
        for c in blind["cards"]
    )
    assert "021、033、036、040" in json.dumps(blind, ensure_ascii=False)
    assert all(
        d["cases"][r["code"]]["agent"] == "DSH" for r in d["rows"] if r["uid"] == "B44"
    )
    assert len([x for x in d["criteria"].values() if x["dim"]]) == 15
