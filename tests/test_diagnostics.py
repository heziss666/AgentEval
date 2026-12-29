"""Offline regression tests for the paired diagnostic workbench."""

import csv
import io
import json
from json import loads, dumps
import zipfile

import httpx
import pytest

from agenteval import diagnostic_runs as runs, diagnostics as d
from scripts import hard_samples, judge_holdout


@pytest.fixture
def corpus(tmp_path, monkeypatch):
    monkeypatch.setattr(d, "ROOT", tmp_path / "diagnostics")
    packs = {"dev": hard_samples.build(), "holdout": judge_holdout.build()}
    monkeypatch.setattr(d, "plan", lambda name: (packs[name], name, []))
    return d.samples()


def test_pairs_and_statistics(corpus):
    assert len(corpus) == 30
    assert len({s["dimension"] for s in corpus.values()}) == 5
    assert {s["criterion"][0] for s in corpus.values()} == set("BGIDRMSTF")
    rows = {k: dict(decision=s["expected"]) for k, s in reversed(corpus.items())}
    full = d.summarize(corpus, rows)
    assert full["pairs"] == full["both"] == 15 and full["correct"] == 30
    rows.update(
        H01=dict(decision="FAIL"),
        H02=dict(decision="PASS"),
        H03=dict(decision="REVIEW"),
        H05=dict(decision="ERROR", attempts=["Timeout", "Timeout"]),
    )
    del rows["N09"]
    c = d.summarize(corpus, rows)
    assert c["positive"] == 13 and c["negative"] == 15 and c["valid"] == 28
    assert (
        c["false_pass"]
        == c["false_fail"]
        == c["error"]
        == c["pending"]
        == c["review"]
        == c["retries"]
        == 1
    )
    assert c["both"] == 11 and c["pairs"] == 13 and c["partial_pairs"] == 2
    assert c["correct"] == 25
    assert not d.summarize({}, {})


def test_reject_bad_material_and_anchor(corpus):
    s = d.plan("dev")[0]["cases"][0]
    original = s["anchors"]
    s["anchors"] = ["0:0"]
    with pytest.raises(ValueError, match="核查行"):
        d.samples()
    s["anchors"] = original
    s["request"]["docs"] = {}
    with pytest.raises(ValueError, match="空白"):
        d.samples()


def test_conflict_quotes_and_ab(corpus):
    s = corpus["N03"]
    docs = s["request"]["docs"]

    def evidence(ref):
        i, n = map(int, ref.split(":"))
        name = list(docs)[i]
        return dict(
            file=name, line_start=n, line_end=n, quote=docs[name].splitlines()[n - 1]
        )

    v = dict(
        decision="FAIL",
        reason="Evidence holds. Hence PASS.",
        evidence=[evidence(x) for x in s["anchors"]],
    )
    state = d.inspect(s, v)
    assert state["conflict"] and state["covered"] and state["decision"] == "FAIL"
    assert not d.inspect(s, dict(v, reason="Does not PASS."))["conflict"]
    v["evidence"][0]["quote"] = "different"
    state = d.inspect(s, v)
    assert "引文无效" in state["flags"] and not state["covered"] and state["missing"]
    test = {k: corpus[k] for k in ("H01", "H02", "H03", "H04")}
    a = {k: dict(decision="PASS") for k in test}
    b = {
        "H01": dict(decision="FAIL"),
        "H02": dict(decision="FAIL"),
        "H04": dict(decision="REVIEW"),
    }
    assert d.changes(test, a, b) == {
        "修复": ["H02"],
        "退步": ["H01"],
        "未决或缺失": ["H03", "H04"],
    }
    text = d.issues(
        {"N03": s}, {"N03": dict(v, reason=" =SUM(A1:A2)")}, "qwen", "A"
    ).decode("utf-8-sig")
    assert "' =SUM" in text and "误拒" in text


def test_blind_roundtrip_and_disputes(corpus):
    batch, blob = d.blind_pack(corpus)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert set(z.namelist()) == {"cases.json", "labels.csv", "README.txt"}
        cases = json.loads(z.read("cases.json"))
        rows = list(csv.reader(io.StringIO(z.read("labels.csv").decode("utf-8-sig"))))
    mapping = d.load(d.ROOT / "blind" / (batch + ".json"))["mapping"]
    assert len(cases) == len(mapping) == 30
    assert all(set(s) == {"blind_id", "task", "group", "item", "docs"} for s in cases)
    assert {s["blind_id"] for s in cases} == set(mapping)
    for s in cases:
        key = s.pop("blind_id")
        assert s == corpus[mapping[key]]["request"]
    assert rows[0] == d.FIELDS
    assert all(row[2:] == ["", ""] for row in rows[1:])
    labels = {
        "H01": "FAIL",
        "H02": "PASS",
        "H03": "DISPUTED",
        "H04": "FAIL",
        "H05": "PASS",
        "H06": "PASS",
        "N09": "PASS",
    }
    for row in rows[1:]:
        key = mapping[row[1]]
        if key in labels:
            row[2:] = [labels[key], "test"]
    version = d.import_labels(corpus, d.csv_file(rows))
    assert version == d.import_labels(corpus, d.csv_file([rows[0]] + rows[:0:-1]))
    [saved] = list(d.label_versions(corpus))
    changed = d.selected(corpus, saved["labels"])
    assert set(changed) == {"H01", "H02"} and changed["H01"]["expected"] == "FAIL"
    assert corpus["H01"]["expected"] == "PASS"
    for invalid in [
        [*rows, rows[1]],
        [rows[0], [""]],
        [rows[0], [batch, rows[1][1], "FAIL", ""]],
    ]:
        with pytest.raises(ValueError):
            d.import_labels(corpus, d.csv_file(invalid))
    corpus["H01"]["rule"] = "new"
    assert not list(d.label_versions(corpus))
    with pytest.raises(ValueError, match="变更"):
        d.import_labels(corpus, d.csv_file(rows))


@pytest.mark.parametrize("model", ["kimi", "qwen"])
def test_launch_offline_partial_resume_and_isolation(corpus, model, monkeypatch):
    monkeypatch.setenv(
        "MOONSHOT_API_KEY" if model == "kimi" else "DASHSCOPE_API_KEY", "fake-only"
    )
    monkeypatch.setattr(runs.subprocess, "Popen", lambda *args, **kw: None)
    monkeypatch.setattr(runs.time, "sleep", lambda n: None)
    calls = []

    def mock_post(client, url, *, json, **kwargs):
        messages = json["messages"]
        user = loads(messages[1]["content"])
        assert set(user) == {
            "question",
            "group",
            "criterion",
            "criterion_id",
            "submissions",
        }
        assert user["criterion_id"] == "D.02.01"
        calls.append(user["submissions"])
        if len(calls) in (2, 3):
            raise httpx.ConnectError("network failure with fake-only")
        content = dict(
            criterion_id="D.02.01",
            decision="PASS" if len(calls) == 1 else "FAIL",
            reason="ok",
            basis="evidence",
            refs=["0:1"],
        )
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json=dict(
                model=json["model"],
                choices=[
                    dict(finish_reason="stop", message=dict(content=dumps(content)))
                ],
            ),
        )

    monkeypatch.setattr(httpx.Client, "post", mock_post)
    rid = runs.submit("D.02.01", model)
    with pytest.raises(ValueError, match="等待"):
        runs.submit("D.02.01", model)
    runs.execute(rid)
    first = runs.get(rid)
    assert first["state"] == "paused" and len(calls) == 3
    assert first["rows"]["N09"]["decision"] == "PASS"
    assert first["rows"]["N10"]["decision"] == "ERROR"
    assert "fake-only" not in json.dumps(first)
    runs.execute(rid)
    assert len(calls) == 3
    assert runs.submit("D.02.01", model, resume=rid) == rid
    runs.execute(rid)
    last = runs.get(rid)
    assert last["state"] == "finished" and len(calls) == 4
    assert calls[0] != calls[1] == calls[2] == calls[3]
    assert last["history"]["N10"] == [first["rows"]["N10"]]
    assert last["rows"]["N09"] == first["rows"]["N09"]
    assert last["rows"]["N10"]["decision"] == "FAIL"
    with pytest.raises(ValueError, match="无需"):
        runs.submit("D.02.01", model, resume=rid)


def test_cannot_submit_without_credentials(corpus):
    with pytest.raises(ValueError, match="配置"):
        runs.submit("D.02.01", "qwen")
    assert list(runs.recent()) == []
    with pytest.raises(ValueError):
        runs.get("../test")


def test_historical_metrics_and_navigation_offline(tmp_path, monkeypatch):
    """Local acceptance. Repositories without the private history still run unit tests."""
    from streamlit.testing.v1 import AppTest

    if not (d.ROOT.parent / "judge-ab-v1" / "kimi-dev.json").exists():
        pytest.skip("Local historical verdicts unavailable")
    monkeypatch.setattr(d, "ROOT", tmp_path / "diagnostics")
    monkeypatch.setenv("AGENTEVAL_HOME", str(tmp_path / "formal"))

    def offline(*args, **kwargs):
        pytest.fail("Unexpected network or trial submission")

    monkeypatch.setattr(httpx.Client, "send", offline)
    monkeypatch.setattr(runs, "submit", offline)
    app = AppTest.from_file("app.py", default_timeout=25)
    app.query_params["page"] = "judge"
    app.run()

    def check():
        assert not app.exception and not app.error

    check()
    assert [m.value for m in app.metric][:4] == ["6/10", "1/5", "4/5", "0/5"]
    app.selectbox(key="diag_v").select("B").run()
    app.selectbox(key="diag_flag").select("理由冲突").run()
    check()
    assert app.radio[1].value == "D.07.02"
    assert any("判定字段相反" in i.value for i in app.warning)
    app.button(key="go_replay").click().run()
    check()
    assert app.selectbox(key="trial_pid").value == "D.07.02"
    assert app.selectbox(key="trial_model").value == "qwen"
    assert app.button(key="trial_launch").disabled
    app.radio(key="diag_section").set_value("上下文消融").run()
    check()
    assert app.radio[1].value == "N09"
    app.radio(key="diag_section").set_value("Prompt 回归").run()
    check()
    assert app.selectbox(key="reg_case").value == "H12"
    app.selectbox(key="reg_model").select("qwen").run()
    app.selectbox(key="reg_split").select("holdout").run()
    check()
    app.radio(key="diag_section").set_value("人工复核").run()
    app.button(key="make_blind").click().run()
    check()
    assert len(list((d.ROOT / "blind").glob("*.json"))) == 1
    assert not (tmp_path / "formal").exists()


def test_missing_file_no_fallback(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("AGENTEVAL_HOME", str(tmp_path / "formal"))

    def absent():
        raise FileNotFoundError(2, "missing", "cases.json")

    monkeypatch.setattr(d, "ROOT", tmp_path / "missing")
    monkeypatch.setattr(d, "samples", absent)
    app = AppTest.from_file("app.py", default_timeout=15)
    app.query_params["page"] = "judge"
    app.run()
    assert not app.exception and "cases.json" in app.warning[0].value
    assert not (tmp_path / "formal").exists()


def test_changed_stamp_on_resume_unavailable(corpus, monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "offline")
    monkeypatch.setattr(runs.subprocess, "Popen", lambda *args, **kw: None)
    rid = runs.submit("D.02.01", "qwen")
    r = runs.get(rid)
    r["updated"] -= 60
    d.save(runs.location(rid), r)
    assert runs.get(rid)["state"] == "interrupted"
    with pytest.raises(ValueError, match="配置已变化"):
        runs.submit("D.07.02", "qwen", resume=rid)
    assert runs.get(rid)["state"] == "interrupted"
