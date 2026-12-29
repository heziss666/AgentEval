import csv
import io

import pytest

from agenteval import (
    benchmark as b,
    judge,
    reports,
    runtime,
    scoring,
    supplement,
    worker,
)
from agenteval.store import Store
from scripts.check_p1 import check


def test_sources_and_baseline():
    assert list(b.BASELINE) == list("BGIDRM")
    assert [len(b.explore(x)) for x in ("easy", "main")] == [63, 65]
    data = check()
    assert [v["conditions"] for v in data["sources"].values()] == [
        28,
        28,
        27,
        32,
        24,
        27,
        28,
        32,
        41,
        25,
        37,
        44,
        27,
        32,
        27,
        32,
        31,
    ]
    for k, frozen in b.BASELINE.items():
        assert all(data["sources"][k][f] == v for f, v in frozen.items())
    s = data["S"]
    assert [
        s[k]
        for k in (
            "roster",
            "active",
            "left",
            "complete",
            "missing_any",
            "later_submitted_tma03",
            "high_priority",
        )
    ] == [365, 332, 33, 203, 129, 99, 21]
    assert s["blank_late"] and s["outcomes"] == {"Fail": 15, "Withdrawn": 5, "Pass": 1}
    assert s["sample_csv_chars"] < 64000
    assert data["T"]["error_rates"] == {
        "DELETE /store/order/{orderId}": 12.3,
        "POST /pet": 8.7,
        "PUT /pet": 5.5,
    }
    assert data["F"]["defined_events"] == 10 and data["F"]["observed_only"] == {
        "d-90007": "task.due_date_approaching",
        "d-90011": "task.overdue",
    }
    assert len(data["F"]["no_error_docs"]) == 12


def test_no_pooling(tmp_path):
    db = Store(tmp_path)
    with pytest.raises(ValueError, match="Easy 和 Main"):
        db.submit("bad", ["S", "T"], ["codex"], "no")
    assert not db.experiments()


@pytest.mark.parametrize("keys,split,n", [("S", "easy", 56), ("TF", "main", 146)])
def test_new_tasks_offline(tmp_path, monkeypatch, keys, split, n):
    db = Store(tmp_path)

    def run(agent, cwd, prompt, *args):
        task = next(t for t in b.catalog().values() if t["prompt"] == prompt)
        assert {f.name for f in cwd.iterdir()} == {"TASK.md", *task["files"]}
        if task["key"] == "F":
            (cwd / "events.html").write_text(
                "<h1>Events</h1><pre><code>task.overdue</code></pre>"
            )
        (cwd / "output.csv").write_text("example")
        return dict(
            state="succeeded", final="text", trace_status="ready", session_id="mock"
        )

    def assess(t, g, c, docs, **kwargs):
        assert set(docs) == (
            {"final.txt", "output.csv", "events.html"}
            if t["key"] == "F"
            else {"final.txt", "output.csv"}
        )
        return scoring.result(
            "REVIEW",
            "test",
            [scoring.evidence("output.csv", 1, "example")],
            "Judge",
            suggestion="PASS",
            basis="evidence",
        )

    monkeypatch.setattr(runtime, "execute", run)
    monkeypatch.setattr(judge, "ask", assess)
    monkeypatch.setattr(
        judge,
        "config",
        lambda: dict(ready=True, version="test", model="stub", endpoint="mock"),
    )
    eid = db.submit("P1", list(keys), ["codex", "dsh"], "new", engine="auto")
    while worker.step(db):
        pass
    for r in db.runs(eid):
        rid = r["id"]
        assert r["state"] == "succeeded"
        if r["task"] == "F":
            old = db.sheet(rid)
            assert db.unreadable(rid) and old["summary"]["score"] is None
            worker.grade(db, supplement.reserve(db, rid, "auto"))
            assert "task.overdue" in db.docs(rid)["events.html"]
            assert db.unreadable(rid, old["id"]) and not db.unreadable(rid)
        assert db.sheet(rid)["summary"]["score"] == 100
    assert reports.compare(db, eid)["paired"] == len(keys)
    data = list(
        csv.DictReader(io.StringIO(reports.csv_report(db, eid).decode("utf-8-sig")))
    )
    assert len(data) == n and {r["split"] for r in data} == {split}
    assert "JobBench " + split.title() in reports.html_report(db, eid)


def test_too_large_does_not_fail(monkeypatch):
    monkeypatch.setattr(judge, "config", lambda: dict(ready=True))
    assert judge.ask({}, {}, {}, {"table.csv": "x" * 64001})["decision"] == "REVIEW"


def test_p1_ui(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("AGENTEVAL_HOME", str(tmp_path))
    app = AppTest.from_file("app.py", default_timeout=35).run()
    app.button(key="nav1").click().run()
    for pack, keys, n in [
        ("Easy · 全部已接入", ["S"], 56),
        ("Main · P1", ["T", "F"], 146),
    ]:
        app.selectbox(key="task_pack").set_value(pack).run()
        assert app.multiselect[0].value == []
        app.multiselect[0].set_value(keys).run()
        assert not app.exception and not app.error
        assert any(m.label == "计划逐项判定" and int(m.value) == n for m in app.metric)
