import json
import pytest
from agenteval import benchmark as bench, scoring as sc, store as st, worker as w
from agenteval import artifacts, reports, judge


@pytest.fixture
def db(tmp_path):
    return st.Store(tmp_path)


def test_concurrent_first_boot(tmp_path):
    import concurrent.futures as f

    with f.ThreadPoolExecutor(4) as pool:
        assert all(
            x.result().experiments() == []
            for x in [pool.submit(st.Store, tmp_path) for _ in range(4)]
        )


def test_snapshot_protected(db):
    eid = db.submit("import", ["G"], ["codex"], token="one", mode="import")
    rid = db.runs(eid)[0]["id"]
    db.ingest(rid, {"memo.md": "anything"})
    (db.root / "archive" / rid / "000.txt").write_text("changed")
    w.step(db)
    assert db.sheet(rid)["state"] == "error"
    assert db.sheet(rid)["summary"]["score"] is None


def test_offline_simulated_cli(tmp_path, monkeypatch):
    from agenteval import runtime

    db = st.Store(tmp_path)

    def cli(agent, cwd, prompt, timeout, cancelled, emit, model):
        assert prompt == bench.catalog()["B"]["prompt"]
        assert len(list(cwd.glob("*.csv"))) == 2 and not list(cwd.glob("*.json"))
        assert not cancelled()
        emit(dict(kind="status", summary="executing"))
        (cwd / "answer.md").write_text("Ending book balance: $1,621.50")
        return dict(
            state="succeeded",
            final="See attached",
            trace_status="ready",
            session_id="test-only",
        )

    monkeypatch.setattr(runtime, "execute", cli)
    e = db.submit("integration", ["B"], ["codex"], token="real-path")
    while w.step(db):
        pass
    rid = db.runs(e)[0]["id"]
    assert db.docs(rid)["final.txt"] == "See attached"
    assert db.sheet(rid)["items"]["B.01.02"]["decision"] == "PASS"


def test_source():
    tasks = bench.catalog()
    for k, n, total in [("B", 9, 72), ("G", 11, 88)]:
        t = tasks[k]
        assert len(t["groups"]) == n
        assert sum(g["weight"] for g in t["groups"]) == total
        assert len(sc.criteria(t)) == 28
        assert set(bench.public_task(t)) == {"task_id", "prompt", "files"}
        assert "top5_pct" not in t["prompt"]
    assert len(bench.explore()) == 63


def test_group_arithmetic():
    task = bench.catalog()["B"]
    ds = {i: "PASS" for i in sc.criteria(task)}
    ds["B.01.02"] = "FAIL"
    assert sc.summary(task, ds)["score"] == 86.11
    assert sc.mean([86.11, 100]) == 93.06
    ds["B.01.01"] = "ERROR"
    assert sc.summary(task, ds)["score"] is None
    assert sc.summary(task, ds)["upper"] == 86.11
    ds.pop("B.01.02")
    assert sc.summary(task, ds)["upper"] == 100
    with pytest.raises(ValueError):
        sc.summary(task, {"B.99.99": "PASS"})


def test_only_explicit_evidence():
    t = bench.catalog()["B"]

    def grade(s):
        return sc.rules(t, {"final.txt": s})

    assert grade("Ending book balance: $1,621.50")["B.01.02"]["decision"] == "PASS"
    assert grade("Ending book balance: $1,620.50")["B.01.02"]["decision"] == "FAIL"
    assert (
        grade("Ending book balance: $1,620.50\nEnding book balance: $1,621.50")[
            "B.01.02"
        ]["decision"]
        == "REVIEW"
    )
    for text in [
        "$1,621.50",
        "Not the ending book balance: $1,621.50",
        "Adjusted book balance: $1,621.50",
        "import os",
    ]:
        assert grade(text)["B.01.02"]["decision"] == "REVIEW"
    assert (
        grade("27-Apr | 0003 | Marketing | $350\n0004")["B.02.01"]["decision"] != "PASS"
    )
    assert grade("")["B.01.01"]["decision"] == "FAIL"


def test_grant_context():
    task = bench.catalog()["G"]

    def rules(s):
        return sc.rules(task, {"memo.md": s})

    assert (
        rules("FY24: 1,492 grants totaling $16,836,720.")["G.01.01"]["decision"]
        == "PASS"
    )
    assert (
        rules("FY25: 1,492 grants totaling $16,836,720.")["G.01.01"]["decision"]
        != "PASS"
    )
    assert (
        rules("Total dollars decreased by $76,863, an increase of 0.46%.")["G.02.02"][
            "decision"
        ]
        == "REVIEW"
    )


def test_refuse_unsafe(tmp_path):
    (tmp_path / "safe.md").write_text("<script>test</script>", encoding="utf-8")
    assert artifacts.read_file(tmp_path, "safe.md", 100) == "<script>test</script>"
    for f in ["../outside", "safe.md:alt", "../../", "C:\\temp\\m.md"]:
        with pytest.raises(ValueError):
            artifacts.read_file(tmp_path, f, 100)
    with pytest.raises(ValueError):
        artifacts.read_file(tmp_path, "safe.md", 3)
    (tmp_path / "second.md").hardlink_to(tmp_path / "safe.md")
    with pytest.raises(ValueError):
        artifacts.read_file(tmp_path, "safe.md", 100)


def test_judge_strict():
    item = dict(
        criterion_id="B.02.03",
        decision="PASS",
        reason="confirmed",
        evidence=[dict(file="memo", line_start=2, line_end=2, quote="still open")],
    )

    def valid(x):
        return judge.validate(
            json.dumps(x), "B.02.03", {"memo": "line1\nstill open"}, True
        )

    assert valid(item)["decision"] == "PASS"
    for changes in [
        dict(decision="false"),
        dict(criterion_id="G.01.01"),
        dict(evidence=[]),
        dict(evidence=[dict(item["evidence"][0], line_start=1, line_end=1)]),
        dict(extra=1),
    ]:
        with pytest.raises(ValueError):
            valid(dict(item, **changes))


def test_no_duplicate_launch(db):
    kwargs = dict(
        name="batch",
        keys=["B", "G"],
        agents=["codex", "dsh"],
        token="stable",
        mode="demo",
    )
    e = db.submit(**kwargs)
    assert db.submit(**kwargs) == e
    assert len(db.runs(e)) == 4
    got = [db.claim() for i in range(4)]
    assert len({r["id"] for r in got}) == 4
    assert db.claim() is None


def test_demo_review_trace_isolation_and_export(db):
    e = db.submit("<unsafe>", ["B", "G"], ["codex", "dsh"], token="one", mode="demo")
    while w.step(db):
        pass
    runs = db.runs(e)
    assert len(runs) == 4 and all(r["state"] == "succeeded" for r in runs)
    r = next(r for r in runs if r["agent"] == "dsh" and r["task"] == "B")
    s = db.sheet(r["id"])
    assert len(s["items"]) == 28 and s["summary"]["score"] == 86.11
    ev = db.events(r["id"])
    assert ev
    db.note(s["id"], "B.01.02", [ev[0]["id"]], "Some evidence", "uncertain")
    assert len(db.notes(s["id"])) == 1
    other = next(x for x in runs if x["id"] != r["id"])
    with pytest.raises(ValueError):
        db.note(
            s["id"], "B.01.02", [db.events(other["id"])[0]["id"]], "oops", "uncertain"
        )
    assert db.sheet(r["id"])["summary"] == s["summary"]
    db.review(s["id"], "B.01.02", "PASS", "validated by reviewer", "manual check", 0)
    assert db.sheet(r["id"])["summary"]["score"] == 100
    with pytest.raises(ValueError):
        db.review(s["id"], "B.01.02", "FAIL", "stale", "test", 0)
    assert db.sheet(r["id"])["items"]["B.01.02"]["machine"] == "FAIL"
    db.regrade(r["id"], "local")
    w.step(db)
    assert db.sheet(r["id"])["id"] != s["id"]
    assert len(db.runs(e)) == 4
    assert db.sheet(r["id"], s["id"])["summary"]["score"] == 100
    assert "<unsafe>" not in reports.html_report(db, e)
    assert len(reports.csv_report(db, e).decode("utf-8-sig").splitlines()) >= 113


def test_imports_do_not_need_trace(db):
    e = db.submit("Import", ["B"], ["codex", "dsh"], token="uniq", mode="import")
    a, b = db.runs(e)
    db.ingest(a["id"], {"final.txt": "Ending book balance: $1,621.50"})
    db.ingest(b["id"], {"note.md": "Only partial."})
    while w.step(db):
        pass
    assert db.sheet(a["id"])["items"]["B.01.02"]["decision"] == "PASS"
    assert db.sheet(a["id"])["summary"]["score"] is None
    assert not db.events(a["id"])
    assert reports.compare(db, e)["paired"] == 0
    assert not db.runs(e)[0]["session_id"]
    with pytest.raises(ValueError):
        db.ingest(a["id"], {"x": "replace"})


def test_first_attempt(db):
    e = db.submit("e", ["B"], ["codex", "dsh"], token="e", mode="demo")
    r = db.runs(e)[0]
    db.cancel(r["id"])
    while w.step(db):
        pass
    assert reports.compare(db, e)["paired"] == 0
    db.retry(r["id"])
    while w.step(db):
        pass
    assert len(db.runs(e)) == 3
    assert reports.compare(db, e)["paired"] == 0
    assert reports.compare(db, e)["agents"][r["agent"]]["mean"] is None
    db.delete(e)
    assert not db.experiments()


def test_demo_regression(db):
    aa = [
        db.submit("demo", ["B", "G"], ["codex", "dsh"], token=token, mode="demo")
        for token in ("a", "b")
    ]
    while w.step(db):
        pass
    assert reports.regress(db, *aa, "codex")["paired"] == 2
    assert reports.compare(db, aa[0])["paired"] == 2
    changed = db.submit(
        "different", ["G"], ["codex"], token="c", mode="demo", timeout=601
    )
    while w.step(db):
        pass
    assert reports.regress(db, aa[0], changed, "codex")["differences"]
