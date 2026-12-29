"""Six pinned tasks, variable group sizes and two systems on the same inputs."""

import csv
import io
import json
from agenteval import benchmark, scoring, reports, worker, runtime, judge
from agenteval.store import Store


def test_original_conditions_and_staging(tmp_path):
    tasks = benchmark.catalog()
    assert [len(scoring.criteria(tasks[k])) for k in "BGIDRM"] == [
        28,
        28,
        27,
        32,
        24,
        27,
    ]
    assert len(benchmark.LABELS) == 522
    for k, t in tasks.items():
        row = next(
            x for x in benchmark.explore(t["split"]) if x["task_id"] == t["task_id"]
        )
        assert row["prompt"] == t["prompt"]
        gs = json.loads(row["rubric_json"])["rubrics"]
        for raw, g in zip(gs, t["groups"], strict=True):
            assert (g["question"], g["weight"]) == (raw["rubric"], raw["weight"])
            assert raw["criterion"] == [i["text"] for i in g["items"]]
            assert all(i["zh"].strip() for i in g["items"])
        stage = tmp_path / k
        benchmark.stage(t, stage)
        assert {p.name for p in stage.iterdir()} == {"TASK.md", *t["files"]}
        assert (stage / "TASK.md").read_text("utf8") == t["prompt"]
        if k not in {"B", "G"}:
            assert all(
                i["route"] == "Judge"
                for i in scoring.rules(
                    t, {"sample": "Ending book balance: $1,621.50"}
                ).values()
            )


def test_six_tasks_live_pipeline_offline_stubs(tmp_path, monkeypatch):
    db = Store(tmp_path)
    catalog = benchmark.catalog()

    def run(agent, cwd, prompt, timeout, cancelled, emit, model):
        t = next(t for t in catalog.values() if t["prompt"] == prompt)
        assert all(
            (cwd / name).read_bytes() == benchmark.material(name) for name in t["files"]
        )
        return dict(
            state="succeeded", final="sample", trace_status="ready", session_id="mock"
        )

    def ask(t, g, item, docs, **kw):
        assert docs == {"final.txt": "sample"}
        return scoring.result(
            "REVIEW",
            "测试",
            [scoring.evidence("final.txt", 1, "sample")],
            "Judge",
            suggestion="PASS",
            basis="evidence",
        )

    monkeypatch.setattr(runtime, "execute", run)
    monkeypatch.setattr(
        judge,
        "config",
        lambda: dict(ready=True, version="test", model="mock", endpoint="mock"),
    )
    monkeypatch.setattr(judge, "ask", ask)
    e = db.submit(
        "test", list(benchmark.BASELINE), ["codex", "dsh"], "all", engine="auto"
    )
    while worker.step(db):
        pass
    assert len(db.runs(e)) == 12
    assert reports.compare(db, e)["paired"] == 6
    assert reports.compare(db, e)["ngroups"] == 56
    data = list(
        csv.DictReader(io.StringIO(reports.csv_report(db, e).decode("utf-8-sig")))
    )
    assert len(data) == 332
    assert all(i["decision_source"] == "Auto" and i["score"] == "100.0" for i in data)
    assert reports.html_report(db, e).count("自动初判") == 332
    from agenteval.acceptance import audit

    check = audit(db, e)
    assert not check["p0_coverage_ok"]
    assert all(not c["checks"]["trace"] for c in check["cells"])


def test_six_task_ui(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("AGENTEVAL_HOME", str(tmp_path))
    app = AppTest.from_file("app.py", default_timeout=35).run()
    app.button(key="nav1").click().run()
    assert len(app.multiselect[0].options) == 6
    assert app.multiselect[0].value == ["B", "G"]
    app.multiselect[0].set_value(list(benchmark.BASELINE)).run()
    assert not app.exception and not app.error
    assert any(x.label == "计划逐项判定" and str(x.value) == "332" for x in app.metric)
    app.button(key="nav2").click().run()
    assert not app.exception and not app.error
    assert len(app.radio[0].options) == 17
