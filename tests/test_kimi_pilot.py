import json

import pytest

from scripts import kimi_pilot as pilot


def test_each_pair_needs_both_correct():
    expected = [
        "PASS",
        "PASS",
        "PASS",
        "FAIL",
        "FAIL",
        "PASS",
        "FAIL",
        "FAIL",
        "PASS",
        "PASS",
        "PASS",
        "FAIL",
        "PASS",
        "FAIL",
        "FAIL",
        "FAIL",
    ]
    samples = [
        dict(id=f"C{i:02}", criterion="test", change="change", expected=x)
        for i, x in enumerate(expected, 1)
    ]
    rows = {
        str(r) + "-" + s["id"]: dict(decision=s["expected"])
        for r in (1, 2)
        for s in samples
    }
    # Consistency alone could hide two wrong PASS calls, or an unresolved pair.
    rows["1-C05"]["decision"] = rows["1-C07"]["decision"] = "PASS"
    rows["1-C11"]["decision"] = "REVIEW"
    rows["1-C13"]["decision"] = "ERROR"
    table, pairs = pilot.compare(samples, rows)
    assert table[10]["第一轮"] == "REVIEW"
    assert [p["第一轮"] for p in pairs] == ["3/4", "2/4", "1/2", "1/2", "0/3"]
    assert [p["第二轮"] for p in pairs] == ["4/4", "4/4", "2/2", "2/2", "3/3"]


def test_resume_only_unfinished_no_labels_or_gpt(monkeypatch, tmp_path):
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    monkeypatch.setattr(pilot, "INTERVAL_SECONDS", 0)
    monkeypatch.setattr(
        pilot.judge, "config", lambda: dict(provider="moonshot-cn", ready=True)
    )
    monkeypatch.setattr(
        pilot,
        "cases",
        lambda: [
            dict(
                id="C01",
                expected="FAIL",
                change="private",
                request=dict(task={}, group={}, item={"id": "A"}, docs={"a": "body"}),
            )
        ],
    )
    sent = []

    def ask(task, group, item, docs, client, halt):
        sent.append(item["id"])
        if len(sent) == 3:
            halt.set()
            return dict(decision="ERROR", attempts=["HTTP 429"])
        return dict(decision="PASS")

    monkeypatch.setattr(pilot.judge, "ask", ask)

    def report():
        return json.loads((tmp_path / "results.json").read_text("utf8"))

    pilot.run()
    assert report()["state"] == "paused"
    pilot.run()
    pilot.run()
    assert sent == ["TEST.01", "A", "A", "A"]
    assert report()["previous_attempts"]["2-C01"][0]["attempts"] == ["HTTP 429"]
    assert report()["state"] == "finished"
    monkeypatch.setattr(
        pilot.judge, "config", lambda: dict(provider="other", ready=True)
    )
    with pytest.raises(ValueError):
        pilot.run()
    assert len(sent) == 4


def test_reject_changed_samples(monkeypatch, tmp_path):
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    (tmp_path / "cases.json").write_text('{"cases":[]}', encoding="utf8")
    with pytest.raises(ValueError, match="校验"):
        pilot.cases()
