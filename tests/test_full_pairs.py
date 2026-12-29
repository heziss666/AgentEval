import json
import pytest
from agenteval import (
    diagnostics as d,
    full_pairs as f,
    full_results as results,
    diagnostic_runs,
)
from scripts.full_review import make_form, card


@pytest.fixture
def cases():
    if not f.PACK.exists():
        pytest.skip("requires local frozen corpus")
    return f.frozen()


def test_one_line_and_blind_evidence(cases):
    assert len(cases) == 30
    for pid in d.PAIRS:
        x, y = diagnostic_runs.pair_ids("完整/" + pid)
        a, b = cases[x], cases[y]
        assert [a["expected"], b["expected"]] == ["PASS", "FAIL"]
        p, q = a["request"], b["request"]
        assert dict(p, docs=None) == dict(q, docs=None)
        assert list(p["docs"]) == list(q["docs"])
        assert [
            (i, n)
            for i, k in enumerate(p["docs"])
            for n, (l1, l2) in enumerate(
                zip(p["docs"][k].splitlines(), q["docs"][k].splitlines(), strict=True),
                1,
            )
            if l1 != l2
        ] == [tuple(a["delta"])]
        cards = [card(t, "test") for t in (a, b)]
        assert cards[0]["question"] == cards[1]["question"]
        assert cards[0]["choices"] == cards[1]["choices"]
        assert len(set(cards[0]["choices"])) == 2
        assert any(cards[0][t] != cards[1][t] for t in ("pieces", "table"))
        for c in cards:
            assert set(c) == {
                "uid",
                "topic",
                "context",
                "choices",
                "pieces",
                "source",
                "question",
                "table",
                "original",
            }
            assert any(
                (entry["file"] - 1, entry["line"]) == tuple(a["delta"])
                for entry in c["original"]
            )


def test_returned_labels(cases, tmp_path, monkeypatch):
    monkeypatch.setattr(f, "ROOT", tmp_path)
    form = tmp_path / "form.html"
    batch = make_form(form)
    raw = form.read_text("utf8")
    payload = json.loads(
        raw.split("id=data type=application/json>")[1].split("</script>")[0]
    )
    assert set(payload) == {"batch", "items"}
    assert len(payload["items"]) == 30
    assert all(
        set(item)
        == {
            "uid",
            "topic",
            "context",
            "choices",
            "pieces",
            "source",
            "question",
            "table",
            "original",
        }
        for item in payload["items"]
    )
    mapping = json.loads((tmp_path / "blind" / (batch + ".json")).read_text("utf8"))[
        "mapping"
    ]
    keys = list(mapping.values())
    assert all(
        abs(keys.index("V" + a) - keys.index("V" + b)) >= 5 for a, b in d.PAIRS.values()
    )
    answers = {
        uid: dict(label=cases[k]["expected"], note="") for uid, k in mapping.items()
    }
    data = dict(batch=batch, answers=answers)
    saved = results.store_labels(data, cases)
    labels = results.labels_for(d.load(saved), cases)
    assert results.select(cases, labels) == (cases, {})
    labels.update(VH01="DISPUTED", VH03="FAIL", VH05="FAIL", VH06="PASS")
    kept, excluded = results.select(cases, labels)
    assert len(kept) == 26 and len(excluded) == 2
    assert kept["VH05"]["expected"] == "FAIL" and cases["VH05"]["expected"] == "PASS"
    answers.pop(next(iter(answers)))
    with pytest.raises(ValueError):
        results.store_labels(data, cases)
    with pytest.raises(ValueError):
        results.labels_for(dict(data, batch="../"), cases)


def test_full_score_inputs(cases):
    for model in f.PROVIDERS:
        if (f.ROOT / (model + ".json")).exists():
            results.verify(cases, model)


def test_resume_partial_without_revealing_key(cases, tmp_path, monkeypatch):
    monkeypatch.setattr(f, "ROOT", tmp_path)
    fresh = tmp_path / "fresh.html"
    batch = make_form(fresh)
    data = json.loads(
        fresh.read_text("utf8")
        .split("id=data type=application/json>")[1]
        .split("</script>")[0]
    )
    answers = {
        data["items"][i]["uid"]: dict(label=value, note="没看懂 </script>")
        for i, value in enumerate(["PASS", "DISPUTED", "FAIL", "DISPUTED"])
    }
    progress = dict(batch=batch, answers=answers)
    form = tmp_path / "resumed.html"
    make_form(form, batch, progress)
    html = form.read_text("utf8")
    assert (
        json.loads(
            html.split("id=seed type=application/json>")[1].split("</script>")[0]
        )
        == answers
    )
    assert (
        json.loads(
            html.split("id=data type=application/json>")[1].split("</script>")[0]
        )
        == data
    )
    assert (
        json.loads(
            fresh.read_text("utf8")
            .split("id=seed type=application/json>")[1]
            .split("</script>")[0]
        )
        == {}
    )
    with pytest.raises(ValueError):
        make_form(form, batch, dict(progress, batch="unknown"))
