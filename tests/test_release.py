"""Boundary cases from the Bank / Grants pilot acceptance protocol."""

import csv
import io
import pytest
from agenteval import benchmark, scoring, reports, worker
from agenteval.store import Store


RULE_CASES = [
    ("B.01.01", "Ending bank balance: $2,441.50", "2,441", "2,440"),
    ("B.01.02", "Ending book balance: $1,621.50", "1,621", "1,620"),
    ("B.01.03", "Both adjusted bank and book balances are $1,881.50", "1,881", "1,880"),
    ("B.02.01", "27-Apr | 0004 | Marketing | $350", "0004", "0003"),
    ("G.01.01", "FY24: 1,492 grants totaling $16,836,720.", "1,492", "1,493"),
    ("G.01.02", "FY25: 1,730 grants totaling $16,759,857.", "16,759", "16,758"),
    ("G.02.01", "Grant count increased by 238.", "increased", "decreased"),
    ("G.02.02", "Total dollars decreased by $76,863.", "decreased", "increased"),
    (
        "G.10.01",
        "Top five cities accounted for 68.19% in FY24 and 68.09% in FY25.",
        "68.19",
        "10.47",
    ),
]


@pytest.mark.parametrize("key,line,before,after", RULE_CASES)
def test_rule_isolation(key, line, before, after):
    task = benchmark.catalog()[key[0]]
    rows = [s for k, s, _, _ in RULE_CASES if k[0] == key[0]]
    docs = {"final.txt": "\n".join(rows)}
    initial = scoring.rules(task, docs)
    expected = {k for k, c in scoring.criteria(task).items() if c["route"] == "Rule"}
    assert {k for k, v in initial.items() if v["decision"] == "PASS"} == expected
    assert initial[key]["evidence"][0]["quote"] == line
    revised = scoring.rules(
        task, {"final.txt": docs["final.txt"].replace(before, after)}
    )
    assert {k for k in initial if revised[k] != initial[k]} == {key}
    assert revised[key]["decision"] != "PASS"


def test_check_number_must_belong_to_same_transaction():
    t = benchmark.catalog()["B"]

    def assess(text):
        return scoring.rules(t, {"answer.md": text})["B.02.01"]["decision"]

    assert assess("27-Apr | 0003 | Marketing | $350\n0004") == "FAIL"
    assert assess("27-Apr | 0004 | Marketing | $315.00") == "FAIL"
    assert (
        assess("27-Apr | 0004 | Marketing | $350\n27-Apr | 0004 | Marketing | $315.00")
        == "REVIEW"
    )
    assert assess("27-Apr | 0004 | Marketing | $350 | $370") == "REVIEW"
    assert assess("27-Apr | 0004 | Marketing | $1,350") != "PASS"
    assert (
        assess("27-Apr | 0004 | Marketing | $350\n27-Apr | 0003 | Marketing | $350")
        == "PASS"
    )


def test_retry_does_not_mix_rule_versions(tmp_path, monkeypatch):
    db = Store(tmp_path)
    eid = db.submit("A9", ["B"], ["codex"], "version", mode="import")
    rid = db.runs(eid)[0]["id"]
    db.ingest(rid, {"final.txt": "partial"})
    a = db.claim_score()
    db.complete(a["id"], "interrupted")
    monkeypatch.setattr(scoring, "VERSION", "new-rule")
    with pytest.raises(ValueError):
        db.regrade(rid, "local", only_errors=True, source=a["id"])
    db.regrade(rid, "local")
    worker.step(db)
    assert len(db.versions(rid)) == 2


def test_grader_upgrade_during_queue(tmp_path, monkeypatch):
    db = Store(tmp_path)
    eid = db.submit("upgrade", ["B"], ["codex"], "upgrade", mode="import")
    rid = db.runs(eid)[0]["id"]
    db.ingest(rid, {"final.txt": "Ending bank balance: $2,441.50"})
    monkeypatch.setattr(scoring, "VERSION", "replaced")
    worker.step(db)
    assert db.sheet(rid)["state"] == "error"
    assert not db.sheet(rid)["items"]


def test_partial_pair_and_note_survive_restart(tmp_path):
    db = Store(tmp_path)
    eid = db.submit("A12", ["B", "G"], ["codex", "dsh"], "pair", mode="demo")
    while worker.step(db):
        pass
    for r in db.runs(eid):
        s = db.sheet(r["id"])
        if (r["agent"], r["task"]) == ("dsh", "B"):
            db.review(s["id"], "B.01.02", "PASS", "fixture", "line 3", 0)
        if (r["agent"], r["task"]) == ("codex", "G"):
            db.review(s["id"], "G.08.03", "REVIEW", "fixture", "pending", 0)
            event = db.events(r["id"])[0]["id"]
            sid = s["id"]
            db.note(sid, "G.08.03", [event], "check source", "uncertain")
    db = Store(tmp_path)
    assert not worker.step(db)
    stat = reports.compare(db, eid)
    assert (stat["perfect"], stat["paired"], stat["planned"]) == (1, 1, 2)
    assert stat["keys"] == ["B"] and len(db.notes(sid)) == 1
    assert db.submit("A12", ["B", "G"], ["codex", "dsh"], "pair", mode="demo") == eid
    assert len(db.runs(eid)) == 4 and not worker.step(db)


def test_partial_output_after_bad_terminal_is_unscored(tmp_path):
    db = Store(tmp_path)
    eid = db.submit("A2", ["G"], ["codex", "dsh"], "terminal")
    for state in ("timed_out", "failed"):
        r = db.claim()
        db.finish(
            r, {"state": state}, {"final.txt": "Grant count increased by 238."}, []
        )
    assert not worker.step(db)
    assert all(not db.versions(r["id"]) for r in db.runs(eid))
    assert all(a["success"] == 0 for a in reports.compare(db, eid)["agents"].values())


def test_report_has_labels_and_redacts_local_identifiers(tmp_path):
    db = Store(tmp_path)
    eid = db.submit("demo", ["B"], ["codex"], "export", mode="demo")
    while worker.step(db):
        pass
    sid = db.sheet(db.runs(eid)[0]["id"])["id"]
    db.review(
        sid,
        "B.01.01",
        "FAIL",
        r"=1+2 <script> C:\Users\private\secret.txt Bearer fake_auth_value",
        "line",
        0,
    )
    html = reports.html_report(db, eid)
    csv_text = reports.csv_report(db, eid).decode("utf-8-sig")
    for text in [html, csv_text]:
        assert "2441.50" in text and "B01" in text
        assert "secret.txt" not in text and "fake_auth_value" not in text
    assert "<script>" not in html and "&lt;script&gt;" in html
    row = next(csv.DictReader(io.StringIO(csv_text)))
    assert row["reason"].startswith("'=")
    assert row["group_state"] == "FAIL" and row["group_weight"] == "10"
