import json
import pytest

from agenteval import benchmark, judge, worker
from agenteval.store import Store


@pytest.fixture
def cli(monkeypatch):
    monkeypatch.delenv("AGENTEVAL_JUDGE_URL", raising=False)
    monkeypatch.setenv("AGENTEVAL_JUDGE_CODEX_MODEL", "test-model")
    monkeypatch.setattr("agenteval.runtime._prefix", lambda name: ["codex"])
    calls = []

    def respond(args, cwd, env, stdin, timeout, cancelled, accept):
        row = json.loads(stdin.decode().split("\n")[-1])
        assert "private-report" not in str(row)
        assert "Trace" not in str(row)
        assert "1|A" in row["submissions"]["file-0"]
        calls.append(row["criterion_id"])
        answer = dict(
            criterion_id=row["criterion_id"],
            decision="PASS",
            reason="原文明确列出了该笔金额",
            refs=["0:2"],
            basis="evidence",
        )
        if cli_mode[0] == "invalid":
            answer["refs"] = ["0:100"]
        if cli_mode[0] == "omission":
            answer.update(decision="FAIL", basis="omission", refs=[])
        if cli_mode[0] == "tool":
            accept(b'{"type":"item.completed","item":{"type":"command_execution"}}')
        accept(
            json.dumps(
                dict(
                    type="item.completed",
                    item=dict(type="agent_message", text=json.dumps(answer)),
                )
            ).encode()
        )
        accept(b'{"type":"turn.completed","usage":{"input_tokens":100}}')
        return 0, ""

    cli_mode = ["ok"]
    monkeypatch.setattr("agenteval._process.run", respond)
    return calls, cli_mode


def rate():
    t = benchmark.catalog()["B"]
    g = t["groups"][0]
    return judge.ask(
        t, g, g["items"][0], {"private-report.md": "A\nBank balance $2441.50"}
    )


def test_historical_gpt_judge_is_disabled(cli, monkeypatch):
    monkeypatch.setenv("AGENTEVAL_JUDGE_CODEX_MODEL", "gpt-6.1-terra")
    assert not judge.settings("auto")["ready"]
    assert rate()["decision"] == "ERROR"
    assert cli[0] == []


def test_resolve_line_ids_locally_without_promoting_to_human(cli):
    row = rate()
    assert row["decision"] == "REVIEW" and row["suggestion"] == "PASS"
    assert row["evidence"] == [
        dict(
            file="private-report.md",
            line_start=2,
            line_end=2,
            quote="Bank balance $2441.50",
        )
    ]
    assert row["usage"]["input_tokens"] == 100


@pytest.mark.parametrize("mode", ["invalid", "tool"])
def test_invalid_ref_or_tool_is_never_an_opinion(cli, mode):
    calls, how = cli
    how[0] = mode
    row = rate()
    assert calls and row["decision"] == "ERROR" and "suggestion" not in row


def test_omission_saves_checked_scope_not_fabricated_proof(cli):
    cli[1][0] = "omission"
    row = rate()
    assert row["suggestion"] == "FAIL" and not row["evidence"]
    assert row["checked"] == {"private-report.md": 2}


def test_end_to_end_cli_regrade_unchanged_archive(tmp_path, cli):
    db = Store(tmp_path)
    eid = db.submit("example", ["B"], ["dsh"], "abc", mode="import")
    rid = db.runs(eid)[0]["id"]
    db.ingest(rid, {"final.txt": "A\nBalance $2441.50"})
    worker.step(db)
    before = db.sheet(rid)
    sid = db.regrade(rid, "judge")
    worker.step(db)
    now = db.sheet(rid, sid)
    assert now["state"] == "finished" and len(now["items"]) == 28
    assert all(
        i.get("suggestion") == "PASS"
        for i in now["items"].values()
        if i["route"] == "Judge"
    )
    assert now["summary"]["score"] is None and db.sheet(rid, before["id"]) == before
    assert len(set(cli[0])) == len(cli[0]) > 0


def test_bounded_grading_retains_input_order_and_limits_inflight(cli):
    import threading
    from agenteval import judge

    barrier = threading.Barrier(3, timeout=5)

    def process(i):
        barrier.wait()
        return i

    with judge.batch() as dispatch:
        assert list(dispatch(process, range(6))) == list(range(6))


def test_preview_is_separate_from_score_and_exports_proof(tmp_path, cli):
    from agenteval import reports
    import csv
    import io

    db = Store(tmp_path)
    eid = db.submit("judge", ["B"], ["codex"], "report", mode="import", engine="judge")
    r = db.runs(eid)[0]
    db.ingest(r["id"], {"final.txt": "A\n# proof <img onerror=whoops>"})
    worker.step(db)
    s = db.sheet(r["id"])
    preview = reports.preview(r, s)
    assert preview["score"] == 100 and preview["done"] == 28
    assert s["summary"]["score"] is None and not reports.compare(db, eid)["paired"]
    html = reports.html_report(db, eid)
    assert (
        "试算" in html and "&lt;img onerror=whoops&gt;" in html and "<img" not in html
    )
    assert "test-model" in html and "final.txt" in html
    first = next(
        csv.DictReader(io.StringIO(reports.csv_report(db, eid).decode("utf-8-sig")))
    )
    assert first["score"] == "" and first["suggestion"] == "PASS"
    assert "proof" in first["evidence"] and first["judge_model"] == "test-model"
    db.review(s["id"], "B.01.01", "FAIL", "非余额", "行 2", 0, "Alice")
    s = db.sheet(r["id"])
    assert reports.preview(r, s)["score"] == 86.11
    db.review(s["id"], "B.01.01", "REVIEW", "需再核", "行 2", 1, "Alice")
    s = db.sheet(r["id"])
    assert reports.preview(r, s)["score"] is None
    assert reports.preview(r, dict(s, state="error")) is None


def test_show_judge_preview_in_both_pages(tmp_path, cli, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("AGENTEVAL_HOME", str(tmp_path))
    db = Store(tmp_path)
    eid = db.submit(
        "judge", ["B"], ["dsh", "codex"], "report", mode="import", engine="judge"
    )
    for r in db.runs(eid):
        db.ingest(r["id"], {"final.txt": "A\nBalance $2441.50"})
        worker.step(db)
    app = AppTest.from_file("app.py", default_timeout=25).run()
    for num in (4, 5):
        app.button(key=f"nav{num}").click().run()
        assert not app.exception
        assert any("试算" in w.value for w in app.info)
    assert any("建议未通过" in item.options for item in app.selectbox)


def test_blind_packet_is_anonymous_complete_and_no_answer_key(tmp_path):
    from scripts import blind

    db = Store(tmp_path)
    eid = db.submit("holdout", ["B", "G"], ["codex", "dsh"], "holdout", mode="import")
    for i, r in enumerate(db.runs(eid)):
        db.ingest(r["id"], {"id-secret.md": f"content {i} </script><img onerror=foo>"})
    cases = blind.samples(db, eid)
    assert len(cases) == len({r["id"] for r in cases}) == 24
    assert all("label" not in r and "suggestion" not in r for r in cases)
    page = blind.render(cases)
    assert "id-secret" not in page and "<img onerror" not in page
    assert all(
        sum(r["category"] == cat for r in cases) == 8
        for cat in ("numeric", "matching", "semantic")
    )
    assert all(
        len([r for r in cases if f"content {i}" in r["text"]]) == 6 for i in range(4)
    )


def test_quota_stops_remaining_requests_and_preserves_retry(cli, monkeypatch, tmp_path):
    calls = []

    def limited(*args):
        calls.append(1)
        args[-1](
            b'{"type":"turn.failed","error":{"message":"You have hit your usage limit. private details"}}'
        )
        return 1, ""

    db = Store(tmp_path)
    eid = db.submit("quota", ["B"], ["codex"], "limited", mode="import", engine="judge")
    rid = db.runs(eid)[0]["id"]
    db.ingest(rid, {"final.txt": "A\nBalance $2441.50"})
    with monkeypatch.context() as m:
        m.setattr("agenteval._process.run", limited)
        worker.step(db)
    s = db.sheet(rid)
    assert 1 <= len(calls) <= 3
    assert len(s["items"]) == 28
    assert all(
        "额度" in i["reason"]
        and "private" not in i["reason"]
        and i["decision"] == "ERROR"
        for i in s["items"].values()
    )
    sid = db.regrade(rid, "judge", True, s["id"])
    worker.step(db)
    assert all(
        i.get("suggestion") == "PASS" for i in db.sheet(rid, sid)["items"].values()
    )
    assert db.sheet(rid, s["id"]) == s


def test_screen_stops_across_rounds_on_quota(cli, monkeypatch):
    from agenteval.calibration import evaluate
    from pathlib import Path

    def limited(*args):
        args[-1](b'{"type":"error","message":"usage_limit_reached"}')
        return 1, ""

    monkeypatch.setattr("agenteval._process.run", limited)
    cases = [
        json.loads(line)
        for line in Path("tests/fixtures/judge_challenge.jsonl")
        .read_text("utf8")
        .splitlines()
    ]
    report = evaluate(cases)
    assert report["quota_exhausted"] and 1 <= report["requests"] <= 3
    assert not report["passed"] and report["agreement"] == 0
    assert all(row["labels"] == ["ERROR", "ERROR"] for row in report["predictions"])


def test_blind_calibration_preserves_files_and_rejects_changed_text(
    cli, tmp_path, monkeypatch
):
    from scripts import blind
    from agenteval import calibration

    db = Store(tmp_path)
    eid = db.submit("real", ["B", "G"], ["codex", "dsh"], "blind", mode="import")
    for idx, r in enumerate(db.runs(eid)):
        db.ingest(r["id"], {"final.txt": "A", "hidden.md": f"proof {idx}"})
    cases = blind.samples(db, eid)
    for i, case in enumerate(cases):
        case.update(label="FAIL" if i % 2 or case["critical"] else "PASS")
    # Supply balanced mock labels independently of shuffle order.
    for cat in calibration.CATEGORIES:
        peers = [x for x in cases if x["category"] == cat and not x["critical"]]
        peers[0]["label"] = "PASS"
        peers[1]["label"] = "FAIL"

    def ask(task, group, item, docs, **kwargs):
        assert set(docs) == {"part-0", "part-1"} and "A" in docs.values()
        return {"decision": "REVIEW", "suggestion": "PASS", "attempts": ["ok"]}

    monkeypatch.setattr(judge, "ask", ask)
    assert calibration.evaluate(cases)["requests"] == 48
    correct = [x["label"] for x in cases]
    assert not calibration.screen(cases, correct, correct[:-1] + ["ERROR"])["passed"]
    cases[0]["text"] += " altered"
    with pytest.raises(ValueError, match="分件"):
        calibration.evaluate(cases)


def test_auto_score_versions_and_review(tmp_path, cli):
    from agenteval import reports

    db = Store(tmp_path)
    eid = db.submit(
        "auto", ["B"], ["codex", "dsh"], "auto", mode="import", engine="auto"
    )
    for r in db.runs(eid):
        db.ingest(r["id"], {"final.txt": "A\nBalance $2441.50"})
        worker.step(db)
    assert reports.compare(db, eid)["paired"] == 1
    rid = r["id"]
    s = db.sheet(rid)
    assert s["summary"]["score"] == 100 and reports.preview(r, s) is None
    assert s["items"]["B.01.01"]["machine"] == "PASS"
    db.review(s["id"], "B.01.01", "FAIL", "理由", "行2", 0, "reviewer")
    assert db.sheet(rid)["summary"]["score"] == 86.11
    assert "reviewer" in reports.html_report(db, eid)
    db.review(s["id"], "B.01.01", "REVIEW", "理由", "行2", 1, "reviewer")
    assert reports.compare(db, eid)["paired"] == 0
    assert db.sheet(rid)["summary"]["score"] is None
    db.regrade(rid, "judge")
    worker.step(db)
    draft = db.sheet(rid)
    assert draft["fingerprint"] != s["fingerprint"]
    before = len(cli[0])
    sid = db.finalize({rid: draft["id"]})[rid]
    assert db.sheet(rid, sid)["summary"]["score"] == 100
    assert db.sheet(rid, draft["id"]) == draft and len(cli[0]) == before
    assert reports.compare(db, eid)["paired"] == 1
    with pytest.raises(ValueError):
        db.finalize({rid: draft["id"]})


def test_conversion_rolls_back_and_keeps_manual_revision(tmp_path, cli):
    db = Store(tmp_path)
    eid = db.submit("auto", ["B"], ["codex"], "test", mode="import", engine="judge")
    rid = db.runs(eid)[0]["id"]
    db.ingest(rid, {"final.txt": "A\nBalance $2441.50"})
    worker.step(db)
    source = db.sheet(rid)["id"]
    db.review(source, "B.01.01", "REVIEW", "disputed", "L2", 0, "tester")
    c = dict(
        run=rid,
        score=source,
        key="B.01.01",
        decision="FAIL",
        rev=0,
        author="tester",
        reason="confirmed",
        evidence="L2",
    )
    with pytest.raises(ValueError):
        db.finalize({rid: source}, [c])
    assert db.sheet(rid)["id"] == source
    db.finalize({rid: source}, [dict(c, rev=1)])
    s = db.sheet(rid)
    assert len(s["reviews"]) == 2 and s["summary"]["score"] == 86.11
    assert s["items"]["B.01.01"]["machine"] == "PASS"


def test_auto_fail_closed_on_errors_and_ambiguity(cli):
    docs = {"private-report.md": "A\nBank balance $2441.50"}
    item = rate()
    assert (
        judge.automatic(dict(item, suggestion="REVIEW"), docs)["decision"] == "REVIEW"
    )
    assert judge.automatic(dict(item, evidence=[]), docs)["decision"] == "REVIEW"
    with pytest.raises(ValueError):
        judge.automatic(item, {"private-report.md": "tampered"})
    cli[1][0] = "invalid"
    assert judge.automatic(rate(), docs)["decision"] == "ERROR"
    cli[1][0] = "omission"
    assert judge.automatic(rate(), docs)["decision"] == "FAIL"
    assert judge.automatic(rate(), {})["decision"] == "REVIEW"
