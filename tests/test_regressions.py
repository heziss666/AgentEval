import csv
import io

import pytest
from agenteval import artifacts, benchmark, scoring, worker, reports
from agenteval.store import Store


def test_final_name_collision(tmp_path):
    (tmp_path / "final.txt").write_text("bank reconciliation")
    docs, warnings = artifacts.collect(tmp_path, {"files": []}, "see file")
    assert not warnings and set(docs.values()) == {"see file", "bank reconciliation"}


def test_permission_snapshot(tmp_path, monkeypatch):
    db = Store(tmp_path)
    monkeypatch.setenv("AGENTEVAL_JUDGE_MODEL", "example")
    monkeypatch.setenv("AGENTEVAL_JUDGE_URL", "http://localhost:9001/v1")
    e = db.submit("privacy", ["B"], ["codex"], "token", mode="import", engine="judge")
    monkeypatch.setenv("AGENTEVAL_JUDGE_URL", "http://localhost:9002/v1")
    rid = db.runs(e)[0]["id"]
    db.ingest(rid, {"note.md": "content"})
    assert "9001" in db.sheet(rid)["config"]
    worker.step(db)
    assert db.sheet(rid)["state"] == "error"


def test_markdown_balance_columns():
    doc = """| Balance | Books | Bank |
| :--- | ---: | ---: |
| Ending balance | $1,621.50 | $2,441.50 |
| **Adjusted balance** | **$1,931.50** | **$1,881.50** |"""
    t = benchmark.catalog()["B"]
    items = scoring.rules(t, {"answer.md": doc})
    for k in ["B.01.01", "B.01.02"]:
        assert items[k]["decision"] == "PASS"
    x = items["B.01.03"]
    assert x["decision"] == "FAIL" and "1931.50" in x["reason"]
    assert x["evidence"][0]["line_start"] == 4
    conflicting = {"answer.md": doc, "other.md": doc.replace("1,931.50", "1,881.50")}
    assert scoring.rules(t, conflicting)["B.01.03"]["decision"] == "REVIEW"


def test_no_amount_or_file_confusion():
    tasks = benchmark.catalog()
    for key, cid, docs in [
        (
            "B",
            "B.02.01",
            {"memo.md": "27-Apr | Check 0004 | Marketing | $100.00 | Balance $350.00"},
        ),
        (
            "G",
            "G.01.01",
            {
                "brief.md": "summary",
                "draft.txt": "FY24: 1,492 grants totaling $16,836,720.",
            },
        ),
        (
            "G",
            "G.02.02",
            {
                "memo.md": "Total dollars decreased by $76,863.\nTotal funding increased by 0.46%."
            },
        ),
    ]:
        assert scoring.rules(tasks[key], docs)[cid]["decision"] == "REVIEW"


def test_partial_assessment_export(tmp_path):
    db = Store(tmp_path)
    e = db.submit(
        "Mixed", ["B"], ["codex", "dsh"], "partial", mode="mixed", import_agent="dsh"
    )
    rid = db.runs(e)[1]["id"]
    db.ingest(rid, {"final.txt": "ok"})
    first = db.claim_score()
    db.save_item(first["id"], "B.01.01", scoring.result("PASS", "test"))
    db.complete(first["id"], "interrupted")
    rows = list(
        csv.DictReader(io.StringIO(reports.csv_report(db, e).decode("utf-8-sig")))
    )
    assert len(rows) == 56
    imported = [r for r in rows if r["agent"] == "dsh"]
    assert imported[1]["effective"] == "UNASSESSED"
    assert imported[0]["assessment_state"] == "error"
    text = reports.html_report(db, e)
    assert "import" in text and "live" in text and "B.09.03" in text


def test_resume_preserves_review_and_requires_selected_version(tmp_path):
    db = Store(tmp_path)
    e = db.submit("Review", ["B"], ["codex"], "resume", mode="import")
    rid = db.runs(e)[0]["id"]
    db.ingest(rid, {"final.txt": "answer"})
    a = db.claim_score()
    for key in scoring.criteria(db.task(rid)):
        db.save_item(a["id"], key, scoring.result("ERROR", "unavailable"))
    db.complete(a["id"])
    db.review(a["id"], "B.01.01", "PASS", "confirmed", "line 1", 0)
    db.regrade(rid, "local", True, source=a["id"])
    worker.step(db)
    s = db.sheet(rid)
    assert s["items"]["B.01.01"]["decision"] == "PASS"
    assert s["items"]["B.01.01"]["machine"] == "ERROR"
    assert s["items"]["B.01.01"]["review"]["reason"] == "confirmed"
    assert s["items"]["B.01.02"]["decision"] == "REVIEW"
    with pytest.raises(ValueError):
        db.regrade(rid, "local", True, source=s["id"])
