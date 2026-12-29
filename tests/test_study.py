"""Read-only web data contracts. No database or provider needed."""

from agenteval import study as s
from agenteval.study_cases import brief
from agenteval.reading import glossary


def test_reader_navigation_keeps_tools_and_archives_out_of_main_sections():
    head, sub = s.reader_navigation("")
    assert head.count("data-page=") == 3
    assert all(f'href="#{target}"' in head for target in ("summary", "home"))
    assert 'class="tool-menu"' in head and "人工复审" in head and "评测管理" in head
    assert sub.count("<a ") == 4
    assert 'data-page="cases" href="?audit=insights"' in head
    assert 'href="?audit=insights#cases" class="active"' in sub
    assert not any(word in head + sub for word in ("补评", "早期", "旧版", "五维诊断"))
    for section in ("insights", "rules", "results"):
        main, tabs = s.reader_navigation(section)
        assert 'href="?#home"' in main
        assert f'href="?audit=insights#{section}" class="active"' in tabs
        assert 'aria-current="page"' in main
    main, tabs = s.reader_navigation("", original=True, task=True, audit_ready=False)
    assert 'href="?qwen=original#home"' in main and not tabs
    assert "?audit=review" not in main


def test_library_and_no_history(tmp_path):
    data = s.build(root=tmp_path)
    assert len(data["tasks"]) == 17
    assert sum(t["n"] for t in data["tasks"].values()) == 522
    assert sum(t["level"] == "Main" for t in data["tasks"].values()) == 10
    assert all(t["runs"] == [None, None] for t in data["tasks"].values())
    assert not data["cases"] and not list(tmp_path.iterdir())
    assert set(s.criteria_notes()).issubset(
        {
            i["id"]
            for t in s.b.catalog().values()
            for g in t["groups"]
            for i in g["items"]
        }
    )
    groups = {
        row[0]: row.split("|")[1:]
        for row in (s.CONTENT / "study_groups.txt").read_text("utf8").splitlines()
    }
    for k, t in s.b.catalog().items():
        assert len(t["groups"]) == len(groups[k])
        assert len(t["files"]) == len(s.metadata()[k]["names"])
        assert all(i.get("zh") for g in t["groups"] for i in g["items"])


def test_no_impute_or_compare_different_models():
    t = s.b.catalog()["B"]
    k = "B.01.01"

    def run(m, v):
        a = s.assess(t, {k: dict(decision=v)}, m, "三方实验", "round1", {}, None, False)
        assert a["summary"]["score"] is None
        return dict(scores=[a], formal=[], same=True)

    left = run("Kimi", "PASS")
    for right in (None, run("Kimi", "ERROR"), run("DeepSeek", "FAIL")):
        assert not s.flags([k], [left, right])[k]["between"]
    assert s.flags([k], [left, run("Kimi", "FAIL")])[k]["between"]
    x = run("Qwen", "ERROR")
    x["scores"].append(dict(run("Qwen", "FAIL")["scores"][0], version="extra-abc"))
    assert not s.flags([k], [x, left])[k]["fail"]


def test_link_only_exact_source_and_no_split_on_currency():
    raw = "Adjusted balance $1,881.50 equals $1,881.50"
    assert s.source_text(raw, {})["cn"] == [raw]
    f = "test.xlsx"
    doc = s.source_text(
        'Sheet "Unit Cost Analysis"\n{"A3":"Item","B3":"Unit","C3":"Local $"}\n{"A13":"a","B13":"lb","C13":1.7}',
        glossary(0),
        filename=f,
    )
    assert "C13 当地单价（美元）" in doc["cn"][2]
    ev = dict(file=f, line_start=3, line_end=3, quote=doc["lines"][2])
    v = s.decision(
        dict(evidence=[ev, dict(ev, line_start=2, line_end=2)]), {}, {f: doc}
    )
    assert [e["linked"] for e in v["evidence"]] == [True, False]
    assert "单价分析" in v["evidence"][0]["sheet"]
    manual = s.source_text("\n".join(doc["lines"]), glossary(0), {3: "原有译文"}, f)
    assert "原有译文" in manual["cn"][2] and "C13 当地单价" in manual["cn"][2]


def test_duplicate_control_and_no_missing_round_credit():
    cases = [
        dict(uid="B29", expected=e, votes={"Kimi": [{"decision": e}, {"decision": e}]})
        for e in ["PASS", "PASS", "FAIL"]
    ]
    t = brief(cases)["Kimi"]
    assert (t["perfect"], t["ok"], t["stable"]) == (1, 6, 3)
    cases[2]["votes"]["Kimi"] = [{"decision": "PASS"}, {}]
    t = brief(cases)["Kimi"]
    assert (t["perfect"], t["fp"], t["n"], t["stable"]) == (0, 1, 5, 2)


def test_change_of_table_within_sheet():
    text = (
        '{"A7":"Parameter","C7":"Value","D7":"Unit"}\n'
        '{"A48":"Ref","C48":"Unit","D48":"Calculation / basis"}\n'
        '{"A73":"19","C73":"LB","D73":"4,006.91 lb"}'
    )
    doc = s.source_text(text, glossary(0), filename="estimate.xlsx")
    assert "C73 单位" in doc["cn"][-1]
    assert "C73 数值" not in doc["cn"][-1]


def test_supplement_is_only_in_bound_report():
    task = s.b.catalog()["H"]
    rows = {k: dict(decision="PASS") for k in s.scoring.criteria(task)}
    key = "H.02.02"
    error = dict(decision="ERROR")
    src = dict(config="v1", rows={**rows, key: error})
    report = dict(
        rubric=task["rubric_hash"],
        document_hash="frozen",
        config="v1",
        rows=rows,
        overrides={key: dict(original=error, config="v2")},
        summary=dict(score=100),
    )
    supplement = dict(config="v2", rows={key: rows[key]})

    def check():
        return s.archived_report(report, task, {"digest": "frozen"}, src, supplement)

    assert check() == {"score": 100, "changes": {key: "PASS"}}
    assert src["rows"][key]["decision"] == "ERROR"
    report["document_hash"] = "other"
    assert check() is None
    report["document_hash"] = "frozen"
    supplement["rows"][key] = dict(decision="FAIL")
    assert check() is None


def test_nine_supplement_requires_exact_side_and_complete_results():
    task = s.b.catalog()["B"]
    rows = {k: dict(decision="PASS") for k in s.scoring.criteria(task)}
    key = "B.01.01"
    rows[key] = dict(decision="ERROR")
    other = {"dsh-" + key: dict(decision="FAIL")}
    assert s.nine_report(task, "codex", rows, other) == (None, {})
    assert s.nine_report(
        task, "codex", rows, {"codex-" + key: dict(decision="ERROR")}
    ) == (None, {})
    batch = {**other, "codex-" + key: dict(decision="PASS")}
    report, sub = s.nine_report(task, "codex", rows, batch)
    assert report == dict(score=100, changes={key: "PASS"})
    assert s.nine_report(task, "dsh", rows, batch)[0]["score"] < 100
    scores = [
        s.assess(task, r, "Qwen", "九题", v, {}, None, False)
        for r, v in [(rows, "nine-v1"), (sub, "extra-1")]
    ]
    (final,) = s.completed_scores(task, scores, report)
    assert final["summary"]["score"] == 100
    assert final["rows"][key]["prior"]["decision"] == "ERROR"
    assert (
        scores[0]["rows"][key]["decision"] == "ERROR"
        and scores[0]["summary"]["score"] is None
    )


def test_missing_supplement_does_not_hide_the_task(monkeypatch, tmp_path):
    import pytest

    task = s.b.catalog()["C"]

    def missing(name, ref):
        raise FileNotFoundError(name)

    monkeypatch.setattr(s.b, "mirror", missing)
    page = s.build("C", root=tmp_path)
    refs = s.b.reference_manifest(task)
    assert len(refs) == 2
    assert all("缺失" in page["sources"][name]["note"] for name in refs)
    assert all(page["sources"][name]["raw"] for name in task["files"])
    with pytest.raises(FileNotFoundError):
        s.b.with_references(task)
