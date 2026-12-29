"""Exercise the isolated historical comparison without sending anything."""

import pytest
from scripts import qwen_audit as a


@pytest.fixture
def audit(monkeypatch, tmp_path):
    monkeypatch.setattr(a, "ROOT", tmp_path)
    monkeypatch.setattr(
        a.judge,
        "config",
        lambda: dict(
            ready=True,
            provider="qwen-beijing",
            model="qwen-plus",
            version="qwen-lines-2",
        ),
    )
    labels = [dict(id="H01", label="FAIL", critical=True)]
    blind = [("H01", ("question", "group", "item"), {"part-1": "document"})]
    replay = [("codex-B", ("question", "group", "item"), {"file": "history"})]
    monkeypatch.setattr(a, "cases", lambda: (labels, blind, replay))
    log = []

    def ask(*args, **kwargs):
        log.append(args)
        return dict(decision="REVIEW", suggestion="FAIL", attempts=["ok"])

    def screen(ref, one, two):
        assert ref == labels and one == two == ["FAIL"]
        return {"passed": False}

    monkeypatch.setattr(a.judge, "ask", ask)
    monkeypatch.setattr(a.calibration, "screen", screen)
    return log


def test_independent_phases_no_labels_and_no_duplicates(audit):
    a.run()
    assert audit == [("question", "group", "item", {"part-1": "document"})] * 2 + [
        ("question", "group", "item", {"file": "history"})
    ]
    assert a.load(a.ROOT / "status.json")["state"] == "finished"
    a.run()
    assert len(audit) == 3
    path = a.ROOT / "round2" / "H01.json"
    a.save(path, dict(a.load(path), input="changed"))
    with pytest.raises(ValueError, match="断点"):
        a.run()
    assert len(audit) == 3


def test_transient_only_retries_outstanding(audit, monkeypatch):
    ask = a.judge.ask
    monkeypatch.setattr(
        a.judge,
        "ask",
        lambda *args, **kw: dict(decision="ERROR", attempts=["HTTP 429"]),
    )
    a.run()
    assert a.load(a.ROOT / "status.json")["state"] == "paused"
    assert not (a.ROOT / "round2").exists()
    monkeypatch.setattr(a.judge, "ask", ask)
    a.run()
    p = a.ROOT / "round1" / "H01.json"
    assert a.load(p)["previous_attempts"] == ["HTTP 429"]
    a.save(
        p, dict(a.load(p), value=dict(decision="ERROR", attempts=["ValueError"] * 2))
    )
    monkeypatch.setattr(a.calibration, "screen", lambda labels, x, y: {"first": x})
    a.run()
    assert a.load(a.ROOT / "screen.json")["first"] == ["ERROR"]
    assert len(audit) == 3


def test_refuse_changed_metadata(audit):
    a.save(a.ROOT / "stamp.json", {})
    with pytest.raises(ValueError, match="配置已变化"):
        a.run()
    assert not audit


def test_retry_status_write_on_windows(tmp_path, monkeypatch):
    replace = a.os.replace
    calls = []

    def locked_once(src, dst):
        calls.append(dst)
        if len(calls) == 1:
            raise PermissionError()
        replace(src, dst)

    monkeypatch.setattr(a.os, "replace", locked_once)
    a.save(tmp_path / "status.json", dict(state="running"))
    assert len(calls) == 2
    assert a.load(tmp_path / "status.json") == dict(state="running")


def test_seven_isolated_from_first_audit(audit, monkeypatch):
    a.run()
    primary = a.load(a.ROOT / "status.json")
    folder = a.ROOT / "seven"
    folder.mkdir()
    sample = {"P01": "codex-B"}
    monkeypatch.setattr(a, "SAMPLE", a.b.digest(sample))
    a.save(folder / "sample.json", sample)
    a.run(seven=True)
    assert a.load(folder / "rounds.json") == dict(
        ids=["P01"], rounds=[["FAIL"], ["FAIL"]]
    )
    assert a.load(folder / "status.json")["state"] == "finished"
    assert a.load(a.ROOT / "status.json") == primary
    assert audit[3:] == [("question", "group", "item", {"file": "history"})] * 2
    a.run(seven=True)
    assert len(audit) == 5
    a.save(folder / "sample.json", {"P15": "codex-B"})
    with pytest.raises(ValueError, match="清单变化"):
        a.run(seven=True)
    assert len(audit) == 5
